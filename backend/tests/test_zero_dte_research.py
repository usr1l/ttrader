from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

import numpy as np
import pandas as pd

from app.research.zero_dte import (
    _prepare_daily_with_features,
    _score_vector,
    build_decision_markdown,
    build_decision_payload,
    build_intraday_open_window_backtest,
    build_open_backtest,
    build_rolling_contract_audit,
    build_walk_forward_selector,
    candidate_from_chain,
    candidate_from_chain_with_audit,
    choose_shadow_result,
    choose_best_result,
    calendar_note_for_target,
    is_regular_equity_session,
    run_research,
)


def _daily_history(rows: int = 180) -> pd.DataFrame:
    base = datetime(2025, 1, 1)
    prices = 100 + np.cumsum(np.sin(np.arange(rows) / 9.0) * 0.8 + 0.22)
    return pd.DataFrame(
        {
            "timestamp": [base + timedelta(days=i) for i in range(rows)],
            "open": prices - 0.3,
            "high": prices + 1.4,
            "low": prices - 1.2,
            "close": prices,
            "volume": [1_000_000 + (i % 11) * 50_000 for i in range(rows)],
        }
    )


def _intraday_history(daily: pd.DataFrame, *, start: int = 90, days: int = 50, bars: int = 8) -> pd.DataFrame:
    records: list[dict[str, float | datetime]] = []
    for day_idx in range(start, start + days):
        session_start = pd.Timestamp(daily.iloc[day_idx]["timestamp"]).replace(hour=9, minute=30)
        base_price = float(daily.iloc[day_idx]["open"])
        drift = 0.0018 if day_idx % 3 else -0.0012
        for bar_idx in range(bars):
            timestamp = session_start + timedelta(minutes=15 * bar_idx)
            open_price = base_price * (1.0 + (bar_idx * drift * 0.35))
            close_price = open_price * (1.0 + drift)
            high_price = max(open_price, close_price) * 1.001
            low_price = min(open_price, close_price) * 0.999
            records.append(
                {
                    "timestamp": timestamp.to_pydatetime(),
                    "open": open_price,
                    "high": high_price,
                    "low": low_price,
                    "close": close_price,
                    "volume": 100_000 + bar_idx * 1_000,
                }
            )
    return pd.DataFrame(records)


@dataclass
class _Chain:
    calls: pd.DataFrame
    puts: pd.DataFrame


def test_open_backtest_produces_out_of_sample_trades() -> None:
    result, trades = build_open_backtest(_daily_history(), threshold=0.05, strike_offset_pct=0.0)

    assert result.name.startswith("prior-close-open-0dte")
    assert result.metrics.trades == len(trades)
    assert result.latest_signal["last_close"] > 0
    assert result.latest_signal["recent_window_bars"] == 252
    assert result.latest_signal["recent_trades"] <= result.metrics.trades
    assert "recent_expectancy" in result.latest_signal
    assert result.metrics.position_fraction == 0.01
    assert np.isfinite(result.metrics.position_sized_total_return_pct)
    assert np.isfinite(result.metrics.positive_expectancy_confidence)
    assert set(trades["direction"]).issubset({"CALL", "PUT"})
    assert trades["timestamp"].min() > _daily_history().iloc[60]["timestamp"]


def test_choose_best_result_requires_positive_open_edge() -> None:
    result, _ = build_open_backtest(_daily_history(), threshold=0.05, strike_offset_pct=0.0)
    result.metrics.expectancy = 0.02
    result.metrics.profit_factor = 1.2
    result.metrics.win_rate = 0.45
    result.metrics.trades = 25
    result.direction = "CALL"

    assert choose_best_result([result]) is result

    result.metrics.expectancy = -0.01
    assert choose_best_result([result]) is None


def test_choose_shadow_result_requires_recent_position_sized_edge() -> None:
    result, _ = build_open_backtest(
        _daily_history(),
        threshold=0.05,
        strike_offset_pct=0.0,
        score_name="trend_consensus",
        exit_profile="target150_hold",
        target_return=1.50,
    )
    result.direction = "CALL"
    result.metrics.trades = 80
    result.metrics.win_rate = 0.42
    result.metrics.expectancy = 0.03
    result.metrics.profit_factor = 1.08
    result.metrics.position_sized_total_return_pct = 4.0
    result.metrics.position_sized_max_drawdown_pct = 12.0
    result.latest_signal["recent_trades"] = 24
    result.latest_signal["recent_win_rate"] = 0.46
    result.latest_signal["recent_expectancy"] = 0.08
    result.latest_signal["recent_profit_factor"] = 1.2

    assert choose_shadow_result([result]) is result

    result.metrics.position_sized_total_return_pct = -1.0
    assert choose_shadow_result([result]) is None


def test_gap_model_requires_open_print_for_active_direction() -> None:
    result, trades = build_open_backtest(
        _daily_history(),
        threshold=0.05,
        strike_offset_pct=0.0,
        score_name="gap_reversion",
    )

    assert result.direction == "NO_TRADE"
    assert result.latest_signal["requires_open_print"] is True
    assert result.metrics.trades == len(trades)


def test_hybrid_score_models_are_opening_bell_eligible() -> None:
    for score_name in [
        "trend_volume",
        "trend_vwap",
        "reversal_volume",
        "volatility_breakout",
        "trend_consensus",
        "breakout_consensus",
        "reversal_consensus",
    ]:
        result, trades = build_open_backtest(
            _daily_history(),
            threshold=0.05,
            strike_offset_pct=0.0,
            score_name=score_name,
        )

        assert f"0dte-{score_name}-" in result.name
        assert result.latest_signal["requires_open_print"] is False
        assert result.metrics.trades == len(trades)


def test_open_backtest_reuses_cached_score_vector() -> None:
    daily = _daily_history()
    prepared = _prepare_daily_with_features(daily)
    scores = _score_vector("trend_volume", prepared)

    cached, cached_trades = build_open_backtest(
        daily,
        threshold=0.05,
        strike_offset_pct=0.0,
        score_name="trend_volume",
        prepared_daily=prepared,
        score_values=scores,
    )
    uncached, uncached_trades = build_open_backtest(
        daily,
        threshold=0.05,
        strike_offset_pct=0.0,
        score_name="trend_volume",
        prepared_daily=prepared,
    )

    assert cached.score == uncached.score
    assert cached.metrics == uncached.metrics
    assert cached_trades["option_return"].tolist() == uncached_trades["option_return"].tolist()


def test_intraday_open_window_backtest_uses_prior_daily_signal() -> None:
    daily = _daily_history()
    intraday = _intraday_history(daily)
    prepared = _prepare_daily_with_features(daily)
    scores = _score_vector("trend", prepared)

    result = build_intraday_open_window_backtest(
        daily,
        intraday,
        threshold=0.0,
        score_name="trend",
        window_minutes=30,
        prepared_daily=prepared,
        score_values=scores,
    )

    assert result.name.startswith("intraday-open-0dte-trend")
    assert result.direction in {"CALL", "PUT"}
    assert result.metrics.trades == 50
    assert result.metrics.position_fraction == 0.01
    assert np.isfinite(result.metrics.position_sized_max_drawdown_pct)
    assert result.latest_signal["window_minutes"] == 30
    assert result.latest_signal["source"] == "recent_intraday_15m_open_window"


def test_managed_exit_profile_records_targets_and_stops() -> None:
    result, trades = build_open_backtest(
        _daily_history(),
        threshold=0.05,
        strike_offset_pct=0.0,
        exit_profile="target50_stop50",
        target_return=0.50,
        stop_return=-0.50,
    )

    assert result.latest_signal["exit_profile"] == "target50_stop50"
    assert result.latest_signal["target_return"] == 0.50
    assert result.latest_signal["stop_return"] == -0.50
    assert result.metrics.trades == len(trades)
    if not trades.empty:
        assert set(trades["exit_reason"]).issubset({"target", "stop", "close"})


def test_walk_forward_selector_uses_prior_training_window() -> None:
    result, trades = build_walk_forward_selector(
        _daily_history(260),
        thresholds=[0.05],
        score_names=["trend", "opening_range"],
        train_window_bars=80,
        min_train_trades=1,
        min_train_win_rate=0.0,
        min_train_profit_factor=0.0,
    )

    assert result.name == "walk-forward-open-0dte-selector"
    assert result.metrics.trades == len(trades)
    assert result.latest_signal["evaluated_variants"] > 0
    assert "latest_rejection_counts" in result.latest_signal
    assert result.latest_signal["latest_passed_training_filter"] >= 0
    if not trades.empty:
        assert trades["train_trades"].min() >= 1
        assert trades["trade_idx"].min() >= 140


def test_candidate_from_chain_prefers_liquid_near_money_contract() -> None:
    calls = pd.DataFrame(
        [
            {
                "contractSymbol": "SPY260522C00740000",
                "strike": 740.0,
                "bid": 3.0,
                "ask": 3.2,
                "volume": 1000,
                "openInterest": 5000,
                "impliedVolatility": 0.18,
            },
            {
                "contractSymbol": "SPY260522C00760000",
                "strike": 760.0,
                "bid": 0.5,
                "ask": 1.2,
                "volume": 2000,
                "openInterest": 10000,
                "impliedVolatility": 0.20,
            },
        ]
    )
    chain = _Chain(calls=calls, puts=pd.DataFrame())

    candidate = candidate_from_chain(
        ticker="SPY",
        chain=chain,
        side="CALL",
        spot=741.0,
        expiration="2026-05-22",
    )

    assert candidate is not None
    assert candidate.contract_symbol == "SPY260522C00740000"
    assert candidate.mid == 3.1


def test_candidate_from_chain_rejects_zero_quote_contracts() -> None:
    calls = pd.DataFrame(
        [
            {
                "contractSymbol": "AMZN260526C00270000",
                "strike": 270.0,
                "bid": 0.0,
                "ask": 0.0,
                "volume": 0,
                "openInterest": 0,
                "impliedVolatility": 0.0,
            }
        ]
    )
    chain = _Chain(calls=calls, puts=pd.DataFrame())

    candidate = candidate_from_chain(
        ticker="AMZN",
        chain=chain,
        side="CALL",
        spot=270.0,
        expiration="2026-05-26",
    )

    assert candidate is None


def test_candidate_from_chain_audit_explains_zero_quote_rejection() -> None:
    calls = pd.DataFrame(
        [
            {
                "contractSymbol": "AMZN260526C00270000",
                "strike": 270.0,
                "bid": 0.0,
                "ask": 0.0,
                "volume": 0,
                "openInterest": 0,
                "impliedVolatility": 0.0,
            }
        ]
    )
    chain = _Chain(calls=calls, puts=pd.DataFrame())

    candidate, audit = candidate_from_chain_with_audit(
        ticker="AMZN",
        chain=chain,
        side="CALL",
        spot=270.0,
        expiration="2026-05-26",
    )

    assert candidate is None
    assert audit["status"] == "FAIL"
    assert audit["reason"] == "no_viable_quote_after_spread_filters"
    assert audit["rows"] == 1
    assert audit["viable_rows"] == 0
    assert audit["closest_rejected"]["contract_symbol"] == "AMZN260526C00270000"


def test_rolling_contract_audit_quotes_latest_training_candidate() -> None:
    calls = pd.DataFrame(
        [
            {
                "contractSymbol": "AAPL260526C00312500",
                "strike": 312.5,
                "bid": 0.79,
                "ask": 0.81,
                "volume": 3488,
                "openInterest": 757,
                "impliedVolatility": 0.10,
            }
        ]
    )
    chain = _Chain(calls=calls, puts=pd.DataFrame())
    result, _ = build_open_backtest(
        _daily_history(),
        threshold=0.05,
        strike_offset_pct=0.0,
        score_name="trend_consensus",
    )
    result.direction = "CALL"
    result.latest_signal.update(
        {
            "selected_variant": result.name,
            "latest_passed_training_filter": 1,
            "selected_train_trades": 80,
            "selected_train_win_rate": 0.42,
            "selected_train_expectancy": 0.06,
            "selected_train_profit_factor": 1.2,
        }
    )

    candidate, audit = build_rolling_contract_audit(
        ticker="AAPL",
        walk_result=result,
        chain=chain,
        expiration="2026-05-26",
        target_expiration="2026-05-26",
        spot=311.1,
        errors=[],
    )

    assert candidate is not None
    assert candidate.contract_symbol == "AAPL260526C00312500"
    assert audit["rolling_edge_passed"] is True
    assert audit["setup"] == result.name


def test_calendar_blocks_weekend_target_date() -> None:
    target = datetime(2026, 5, 23).date()

    assert is_regular_equity_session(target) is False
    market_open, note, trade_date = calendar_note_for_target(target)
    report = run_research(["SPY"], target_date=target)

    assert market_open is False
    assert trade_date is None
    assert "weekend" in note
    assert report.market_open_available is False
    assert report.target_trade_date is None
    assert report.tickers == []


def test_calendar_blocks_memorial_day_2026() -> None:
    target = datetime(2026, 5, 25).date()

    assert is_regular_equity_session(target) is False
    market_open, note, trade_date = calendar_note_for_target(target)

    assert market_open is False
    assert trade_date is None
    assert "holiday" in note


def test_decision_markdown_summarizes_calendar_block() -> None:
    report = run_research(["SPY"], target_date=datetime(2026, 5, 23).date())

    markdown = build_decision_markdown(
        {
            "generated_at": report.generated_at,
            "requested_target_date": report.requested_target_date,
            "target_trade_date": report.target_trade_date,
            "market_open_available": report.market_open_available,
            "calendar_note": report.calendar_note,
            "target_expiration": report.target_expiration,
            "tickers": [],
        },
        source="unit-test",
    )

    assert "Decision: NO_TRADE" in markdown
    assert "Opening-bell variants: 0" in markdown
    assert "Contract gate audit:" in markdown
    assert "- Calendar: FAIL" in markdown
    assert "Indicator family aggregate:" in markdown
    assert "Latest factor pressure:" in markdown
    assert "weekend" in markdown


def test_decision_payload_is_machine_readable_no_trade() -> None:
    report = run_research(["SPY"], target_date=datetime(2026, 5, 23).date())
    payload = build_decision_payload(
        {
            "generated_at": report.generated_at,
            "requested_target_date": report.requested_target_date,
            "target_trade_date": report.target_trade_date,
            "market_open_available": report.market_open_available,
            "calendar_note": report.calendar_note,
            "target_expiration": report.target_expiration,
            "tickers": [],
        },
        source="unit-test",
    )

    assert payload["decision"] == "NO_TRADE"
    assert payload["contract"] is None
    assert payload["counts"]["opening_bell_variants"] == 0
    assert payload["counts"]["recent_robust_variants"] == 0
    assert payload["walk_forward_diagnostics"]["evaluated_variants"] == 0
    assert payload["gates"][0]["name"] == "Calendar"
    assert payload["gates"][0]["status"] == "FAIL"


def test_decision_payload_consolidates_duplicate_setups() -> None:
    def _result(threshold: float) -> dict:
        return {
            "name": f"prior-close-open-0dte-trend-th{threshold:.2f}-otm0.000-exittarget150_hold",
            "direction": "CALL",
            "score": 0.8,
            "metrics": {
                "trades": 120,
                "win_rate": 0.42,
                "expectancy": 0.03,
                "profit_factor": 1.08,
                "return_std": 1.2,
                "expectancy_std_error": 0.09,
                "expectancy_zscore": 0.33,
                "positive_expectancy_confidence": 0.63,
                "position_fraction": 0.01,
                "position_sized_expectancy": 0.0003,
                "position_sized_total_return_pct": 8.0,
                "position_sized_max_drawdown_pct": 12.0,
                "position_sized_p95_loss": 0.01,
            },
            "latest_signal": {
                "score_name": "trend",
                "exit_profile": "target150_hold",
                "threshold": threshold,
                "strike_offset_pct": 0.0,
                "recent_trades": 35,
                "recent_win_rate": 0.49,
                "recent_expectancy": 0.12,
                "recent_profit_factor": 1.25,
            },
        }

    intraday_result = {
        "name": "intraday-open-0dte-trend-th0.10-otm0.000-win60m",
        "direction": "CALL",
        "score": 0.7,
        "metrics": {
            "trades": 20,
            "win_rate": 0.55,
            "expectancy": 0.08,
            "profit_factor": 1.4,
            "return_std": 1.0,
            "expectancy_std_error": 0.2,
            "expectancy_zscore": 0.4,
            "positive_expectancy_confidence": 0.66,
            "median_return": 0.03,
            "p95_loss": 0.6,
            "total_return_pct": 120.0,
            "position_fraction": 0.01,
            "position_sized_expectancy": 0.0008,
            "position_sized_total_return_pct": 5.0,
            "position_sized_max_drawdown_pct": 9.0,
            "position_sized_p95_loss": 0.006,
        },
        "latest_signal": {
            "score_name": "trend",
            "threshold": 0.10,
            "strike_offset_pct": 0.0,
            "window_minutes": 60,
            "source": "recent_intraday_15m_open_window",
        },
    }

    payload = build_decision_payload(
        {
            "generated_at": "unit-test",
            "requested_target_date": "2026-05-26",
            "target_trade_date": "2026-05-26",
            "market_open_available": True,
            "calendar_note": "regular session",
            "target_expiration": "2026-05-26",
            "tickers": [
                {
                    "ticker": "AAPL",
                    "results": [_result(0.35), _result(0.40), intraday_result],
                    "factors": [],
                    "shadow_contract_audit": {
                        "ticker": "AAPL",
                        "status": "PASS",
                        "reason": "valid_contract_candidate",
                        "shadow": True,
                        "shadow_edge_passed": True,
                        "side": "CALL",
                        "setup": "prior-close-open-0dte-trend-th0.35-otm0.000-exittarget150_hold",
                        "setup_score": 0.8,
                        "setup_trades": 120,
                        "setup_win_rate": 0.42,
                        "setup_expectancy": 0.03,
                        "setup_profit_factor": 1.08,
                        "setup_position_sized_total_return_pct": 8.0,
                        "setup_position_sized_max_drawdown_pct": 12.0,
                        "setup_recent_trades": 35,
                        "setup_recent_win_rate": 0.49,
                        "setup_recent_expectancy": 0.12,
                        "setup_recent_profit_factor": 1.25,
                        "target_expiration": "2026-05-26",
                        "expiration": "2026-05-26",
                        "spot": 310.0,
                        "rows": 20,
                        "preferred_rows": 4,
                        "viable_rows": 2,
                        "candidate": {
                            "ticker": "AAPL",
                            "expiration": "2026-05-26",
                            "side": "CALL",
                            "contract_symbol": "AAPL260526C00310000",
                            "strike": 310.0,
                        },
                    },
                    "rolling_contract_audit": {
                        "ticker": "AAPL",
                        "status": "PASS",
                        "reason": "valid_contract_candidate",
                        "rolling": True,
                        "rolling_edge_passed": True,
                        "side": "CALL",
                        "setup": "prior-close-open-0dte-trend-th0.35-otm0.000-exittarget150_hold",
                        "setup_score": 0.8,
                        "latest_passed_training_filter": 2,
                        "selected_train_trades": 80,
                        "selected_train_win_rate": 0.42,
                        "selected_train_expectancy": 0.06,
                        "selected_train_profit_factor": 1.2,
                        "walk_forward_trades": 120,
                        "walk_forward_win_rate": 0.35,
                        "walk_forward_expectancy": -0.03,
                        "walk_forward_profit_factor": 0.94,
                        "walk_forward_position_sized_total_return_pct": -4.0,
                        "walk_forward_position_sized_max_drawdown_pct": 18.0,
                        "target_expiration": "2026-05-26",
                        "expiration": "2026-05-26",
                        "spot": 310.0,
                        "rows": 20,
                        "preferred_rows": 4,
                        "viable_rows": 2,
                        "candidate": {
                            "ticker": "AAPL",
                            "expiration": "2026-05-26",
                            "side": "CALL",
                            "contract_symbol": "AAPL260526C00310000",
                            "strike": 310.0,
                        },
                    },
                }
            ],
        },
        source="unit-test",
    )

    assert payload["counts"]["recent_robust_variants"] == 2
    assert payload["counts"]["unique_recent_robust_setups"] == 1
    assert payload["counts"]["position_sized_robust_variants"] == 2
    assert payload["counts"]["unique_position_sized_robust_setups"] == 1
    assert payload["counts"]["stability_gated_robust_variants"] == 2
    assert payload["counts"]["unique_stability_gated_setups"] == 1
    assert payload["counts"]["intraday_open_window_variants"] == 1
    assert payload["counts"]["intraday_positive_variants"] == 1
    assert payload["counts"]["intraday_position_sized_variants"] == 1
    assert payload["counts"]["intraday_stability_gated_variants"] == 1
    assert payload["counts"]["shadow_contract_candidates"] == 1
    assert payload["counts"]["rolling_contract_candidates"] == 1
    assert payload["top_unique_recent_robust_setups"][0]["duplicate_variants"] == 2
    assert payload["top_unique_recent_robust_setups"][0]["thresholds"] == [0.35, 0.4]
    assert payload["top_unique_position_sized_robust_setups"][0]["position_sized_total_return_pct"] == 8.0
    assert payload["top_unique_stability_gated_setups"][0]["positive_expectancy_confidence"] == 0.63
    assert payload["top_intraday_open_window_variants"][0]["window_minutes"] == 60
    assert payload["top_intraday_position_sized_variants"][0]["window_minutes"] == 60
    assert payload["shadow_contract"]["contract_symbol"] == "AAPL260526C00310000"
    assert payload["top_shadow_contract_candidates"][0]["setup_recent_expectancy"] == 0.12
    assert payload["rolling_contract"]["contract_symbol"] == "AAPL260526C00310000"
    assert payload["top_rolling_contract_candidates"][0]["selected_train_expectancy"] == 0.06
