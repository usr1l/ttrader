"""Evaluate the completed November 6 session against the prior fixed drawings."""
from __future__ import annotations

import hashlib
import importlib.util
import json
from pathlib import Path
import re
import sys

import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
from matplotlib.backends.backend_pdf import PdfPages

DEST = Path(__file__).resolve().parent
PRIOR = DEST.parent / "20261106"
ROOT = DEST.parents[3]
sys.path.insert(0, str(ROOT / "backend"))
from app.research.gme.data import validate_bars
from app.research.gme.features import wilder_rsi

spec = importlib.util.spec_from_file_location("gme_prior_technical", PRIOR / "analyze.py")
base = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = base
spec.loader.exec_module(base)
ASOF = pd.Timestamp("2026-11-06")
NEXT = pd.Timestamp("2026-11-09")
RED, GREEN, BLUE = base.RED, base.GREEN, base.BLUE


def read_quote(source, ticker):
    """Read only the requested symbol and preserve each session's own timestamp."""
    page = (DEST / source["path"]).read_text()
    selected = None
    for script in re.findall(r"<script[^>]*>(.*?)</script>", page, flags=re.S):
        try:
            body = json.loads(json.loads(script).get("body", "{}"))
        except (ValueError, TypeError, AttributeError):
            continue
        for q in body.get("quoteResponse", {}).get("result", []):
            if q.get("symbol") == ticker:
                selected = q
    if selected is None:
        raise ValueError(f"No symbol-verified quote for {ticker}")
    def raw(key):
        item = selected.get(key)
        return item.get("raw") if isinstance(item, dict) else item
    result = {"symbol": ticker, "market_state": selected.get("marketState"),
              "quote_source": selected.get("quoteSourceName"), "url": source["url"],
              "retrieved_at_utc": source["retrieved_at_utc"]}
    for label, prefix in [("regular", "regular"), ("after_hours", "post"), ("overnight", "overnight")]:
        price, epoch = raw(prefix + "MarketPrice"), raw(prefix + "MarketTime")
        result[label] = None if price is None or epoch is None else {
            "price": price, "time_eastern": pd.Timestamp(epoch, unit="s", tz="UTC").tz_convert("America/New_York").isoformat()}
    return result


def fixed_lines(prior):
    result = {}
    for name, geometry in prior["geometry"].items():
        result[name] = tuple(base.Line(tuple(geometry[side]["dates"]), tuple(geometry[side]["prices"]), geometry[side]["log_price"])
                             for side in ("upper", "lower"))
    return result


def main():
    prior_files = {str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest()
                   for p in PRIOR.rglob("*") if p.is_file() and "__pycache__" not in p.parts}
    prior = json.loads((PRIOR / "analysis.json").read_text())
    manifest = json.loads((DEST / "manifest.json").read_text())
    sources = {s["name"]: s for s in manifest["sources"]}
    for s in manifest["sources"]:
        if "path" in s:
            assert hashlib.sha256((DEST / s["path"]).read_bytes()).hexdigest() == s["sha256"]
    bars, quotes, stats, revisions = {}, {}, {}, {}
    for ticker in ("GME", "SPY"):
        frame = pd.read_csv(DEST / f"{ticker}.csv", index_col="date", parse_dates=True)
        validate_bars(frame, name=ticker)
        assert frame.index[-1] == ASOF
        bars[ticker] = frame
        quotes[ticker] = read_quote(sources[ticker + "_quote"], ticker)
        assert abs(quotes[ticker]["regular"]["price"] - frame.close.iloc[-1]) < 1e-4
        assert pd.Timestamp(quotes[ticker]["regular"]["time_eastern"]).date() == ASOF.date()
        old = pd.read_csv(PRIOR / f"{ticker}.csv", index_col="date", parse_dates=True)
        shared = old.index.intersection(frame.index)
        difference = (frame.loc[shared, ["open", "high", "low", "close", "volume"]] - old.loc[shared, ["open", "high", "low", "close", "volume"]]).abs()
        revisions[ticker] = {"max_absolute_difference": difference.max().to_dict(),
                             "changed_dates_over_tolerance": difference.index[(difference.iloc[:, :4] > 1e-5).any(axis=1) | (difference.volume > .5)].strftime("%Y-%m-%d").tolist()}
        rsi = wilder_rsi(frame.close)
        stats[ticker] = {"date": str(ASOF.date()), **{k: float(frame[k].iloc[-1]) for k in ["open", "high", "low", "close", "volume"]},
                         "prior_close": float(frame.close.iloc[-2]), "return_pct": float(100 * frame.close.pct_change(fill_method=None).iloc[-1]),
                         "rsi_14": float(rsi.iloc[-1]), "previous_rsi_14": float(rsi.iloc[-2]),
                         "volume_prior20_average": float(frame.volume.iloc[-21:-1].mean()),
                         "relative_volume": float(frame.volume.iloc[-1]/frame.volume.iloc[-21:-1].mean()),
                         "close_location_in_range": float((frame.close.iloc[-1]-frame.low.iloc[-1])/(frame.high.iloc[-1]-frame.low.iloc[-1]))}
    cboe = json.loads((DEST / sources["GME_cboe"]["path"]).read_text())
    assert cboe["symbol"] == "GME" and abs(cboe["data"]["close"]-stats["GME"]["close"]) < 1e-4
    lines = fixed_lines(prior)
    geometry = {}
    for name, (upper, lower) in lines.items():
        apex, price = base.intersect(upper, lower)
        assert abs((apex-pd.Timestamp(prior["geometry"][name]["apex_calendar"])).total_seconds()) < .01
        geometry[name] = {"upper_anchor_dates": upper.dates, "upper_anchor_prices": upper.prices,
                          "lower_anchor_dates": lower.dates, "lower_anchor_prices": lower.prices,
                          "log_price": upper.log, "resistance_today": float(upper.value(ASOF)),
                          "support_today": float(lower.value(ASOF)), "resistance_next_session_calendar_axis": float(upper.value(NEXT)),
                          "apex_calendar": apex.isoformat(), "apex_price": price,
                          "today_high_above_resistance": bool(stats["GME"]["high"] > upper.value(ASOF)),
                          "today_close_above_resistance": bool(stats["GME"]["close"] > upper.value(ASOF))}
    # Trading-session spacing is a separate sensitivity, preserving the same anchors.
    trading_axis = {}
    index = bars["GME"].index
    for name in ("recent_linear", "recent_prior_day_anchor_linear"):
        line = lines[name][0]
        ia, ib = [index.get_loc(pd.Timestamp(d)) for d in line.dates]
        slope = (line.prices[1]-line.prices[0])/(ib-ia)
        level = float(line.prices[0] + slope*(len(index)-1-ia))
        trading_axis[name] = {"resistance_today": level, "resistance_next_session": float(level+slope),
                              "today_close_above_resistance": bool(stats["GME"]["close"]>level)}
    returns = pd.concat([bars[t].close.pct_change(fill_method=None).rename(t) for t in ("GME", "SPY")], axis=1).dropna()
    comparison = {"daily_outperformance_percentage_points": stats["GME"]["return_pct"]-stats["SPY"]["return_pct"],
                  "correlation_20": float(returns.tail(20).GME.corr(returns.tail(20).SPY)),
                  "correlation_60": float(returns.tail(60).GME.corr(returns.tail(60).SPY))}
    for n in (5, 20, 60):
        comparison[f"return_{n}_sessions_pct"] = {ticker: float(100*(bars[ticker].close.iloc[-1]/bars[ticker].close.iloc[-n-1]-1)) for ticker in ("GME", "SPY")}
    results = {"as_of_completed_session": str(ASOF.date()), "next_regular_session": str(NEXT.date()), "quotes": quotes,
               "daily_data_basis": "Yahoo split-adjusted, distribution-unadjusted OHLC; Cboe close cross-check; no metadata substituted into bars",
               "vendor_discrepancy": {"selected_gme_close": 25.12, "cboe_close": cboe["data"]["close"],
                                      "stockanalysis_gme_close": 25.14, "stockanalysis_spy_close": 735.34,
                                      "source": "https://stockanalysis.com/stocks/gme/history/", "impact": "Different vendors report small closing differences. Neither GME close exceeds $25.40 or the main calendar-axis trend line."},
               "indicators": stats, "comparison": comparison, "fixed_geometry": geometry, "trading_axis_sensitivity": trading_axis,
               "prior_source_revisions": revisions,
               "earlier_25_question_outcome": {"regular_session_traded_above_25": stats["GME"]["high"]>25,
                                               "regular_session_closed_above_25": stats["GME"]["close"]>25,
                                               "single_outcome_calibrates_probability": False},
               "prior_files_sha256": prior_files,
               "method": "Prior anchor dates and prices held fixed. No new swing selected to accommodate today's outcome. Apex dates unchanged. Descriptive geometry, not a probability model."}
    (DEST / "analysis.json").write_text(json.dumps(results, indent=2)+"\n")
    (DEST / "quote.json").write_text(json.dumps(quotes, indent=2)+"\n")

    plt.rcParams.update({"font.size": 10, "figure.facecolor": "white", "text.parse_math": False})
    gme = bars["GME"]
    recent = gme.loc["2026-09-14":]
    figures = []
    fig, axes = plt.subplots(3, 1, figsize=(14, 12), sharex=True, gridspec_kw={"height_ratios": [3.4, 1, 1]})
    ax = axes[0]
    base.candles(ax, recent)
    upper, lower = lines["recent_linear"]
    apex, apex_price = base.intersect(upper, lower)
    base.draw_line(ax, upper, apex, RED, "Fixed Oct 15 / Nov 5 upper line")
    base.draw_line(ax, lower, apex, GREEN, "Fixed Sep 25 / Oct 30 support")
    alt = lines["recent_prior_day_anchor_linear"][0]
    alt_apex = pd.Timestamp(geometry["recent_prior_day_anchor_linear"]["apex_calendar"])
    dates = pd.date_range(alt.dates[0], alt_apex).union(pd.DatetimeIndex([alt_apex]))
    ax.plot(dates, alt.value(dates), color="#888888", linestyle=":", linewidth=1.2, label="Earlier equal-high anchor (Nov 4)")
    ax.axhline(25.40, color=RED, linestyle="--", linewidth=1, alpha=.6, label="$25.40 repeated high")
    ax.axvline(ASOF, color=BLUE, alpha=.15)
    ax.scatter([ASOF], [gme.close.iloc[-1]], color=BLUE, s=42, zorder=8)
    ax.annotate(f"Nov 6 close ${gme.close.iloc[-1]:.2f}\nHigh ${gme.high.iloc[-1]:.3f}; line ${upper.value(ASOF):.3f}",
                (ASOF, gme.close.iloc[-1]), xytext=(20, 48), textcoords="offset points", color=BLUE,
                arrowprops={"arrowstyle": "->", "color": BLUE}, bbox={"facecolor": "white", "alpha": .9, "edgecolor": "none"})
    post = quotes["GME"]["after_hours"]
    if post:
        # Separate marker on the calendar-day axis, labeled with its actual quote time.
        post_date = pd.Timestamp(post["time_eastern"]).tz_localize(None)
        ax.scatter([post_date], [post["price"]], marker="D", facecolor="white", edgecolor=BLUE, s=35, zorder=9)
        ax.annotate(f"After hours ${post['price']:.2f}\n{pd.Timestamp(post['time_eastern']).strftime('%I:%M %p')} EST", (post_date, post["price"]),
                    xytext=(35, -60), textcoords="offset points", color=BLUE, arrowprops={"arrowstyle": "->", "color": BLUE})
    ax.scatter([apex], [apex_price], marker="x", color=BLUE, s=65)
    ax.annotate("Apex unchanged\nNov 21/22, ~$23.08", (apex, apex_price), xytext=(-100, -40), textcoords="offset points", color=BLUE,
                arrowprops={"arrowstyle": "->", "color": BLUE})
    ax.set_ylim(21.3, 29.4)
    ax.set_ylabel("GME price ($)")
    ax.set_title("GME recovered above $25; main descending resistance remains overhead", loc="left", fontsize=14)
    ax.legend(loc="upper left", fontsize=9)
    colors = np.where(recent.close >= recent.open, GREEN, RED)
    axes[1].bar(recent.index, recent.volume/1e6, color=colors, width=.8)
    axes[1].plot(recent.index, gme.volume.shift(1).rolling(20).mean().loc[recent.index]/1e6, color=BLUE, label="Prior 20-session mean")
    axes[1].set_ylabel("Volume (millions)")
    axes[1].set_title(f"Nov 6: {stats['GME']['volume']/1e6:.2f} million shares; {stats['GME']['relative_volume']:.2f}x prior average", loc="left", fontsize=11)
    axes[1].legend(loc="upper right", fontsize=9)
    for ticker, color in [("GME", BLUE), ("SPY", "#976a37")]:
        series = wilder_rsi(bars[ticker].close).loc[recent.index]
        axes[2].plot(recent.index, series, color=color, label=f"{ticker}: {series.iloc[-1]:.1f}")
    axes[2].axhline(50, color="#999999", linestyle=":")
    axes[2].set_ylim(0, 100)
    axes[2].set_ylabel("Wilder RSI(14)")
    axes[2].legend(loc="upper right", fontsize=9)
    axes[2].xaxis.set_major_locator(mdates.WeekdayLocator(byweekday=mdates.MO, interval=2))
    axes[2].xaxis.set_major_formatter(mdates.DateFormatter("%b %d"))
    axes[2].set_xlim(pd.Timestamp("2026-09-13"), pd.Timestamp("2026-11-30"))
    for ax in axes:
        ax.grid(alpha=.17)
        ax.spines[["top", "right"]].set_visible(False)
    fig.suptitle("GME close update | November 6, 2026 | prior trend-line anchors preserved", fontsize=16, y=.995)
    fig.text(.02, .012, "Daily OHLC: Yahoo; $25.12 close also reported by Cboe. Stock Analysis reports $25.14. Current-day volume excluded from average.\nCalendar-day axis. After-hours marker is separate from the regular close. Apex is geometry, not a breakout deadline or price forecast.", fontsize=9, color="#555555")
    fig.tight_layout(rect=(0, .055, 1, .976), h_pad=1.9)
    fig.savefig(DEST / "gme_close_update.png", dpi=160)
    figures.append(fig)

    fig, axes = plt.subplots(2, 1, figsize=(14, 10))
    weekly = gme.loc["2020-11-05":].resample("W-FRI").agg({"open": "first", "high": "max", "low": "min", "close": "last"}).dropna()
    for ax, name, end in [(axes[0], "six_year_linear", "2027-06-01"), (axes[1], "six_year_log", "2029-01-01")]:
        base.candles(ax, weekly, width=4)
        up, low = lines[name]
        tip, tip_price = base.intersect(up, low)
        base.draw_line(ax, up, tip, RED, "Fixed 2021 / 2024 highs")
        base.draw_line(ax, low, tip, GREEN, "Fixed 2024 / 2026 lows")
        ax.scatter([ASOF], [gme.close.iloc[-1]], color=BLUE, s=35, zorder=8)
        ax.scatter([tip], [tip_price], color=BLUE, marker="x", s=65)
        ax.annotate(f"Apex {tip.strftime('%b %d, %Y')}\n${tip_price:.2f}", (tip, tip_price), xytext=(-180, 60), textcoords="offset points",
                    arrowprops={"arrowstyle": "->", "color": BLUE}, color=BLUE)
        ax.set_title(f"{'Log' if up.log else 'Linear'} price: Nov 6 close ${gme.close.iloc[-1]:.2f}; upper line ${up.value(ASOF):.2f}", loc="left", fontsize=12)
        if up.log:
            ax.set_yscale("log")
            ax.set_ylim(4, 140)
            ax.set_yticks([5, 10, 20, 40, 80, 120], labels=["5", "10", "20", "40", "80", "120"])
        else:
            ax.set_ylim(0, 130)
        ax.set_xlim(pd.Timestamp("2020-11-01"), pd.Timestamp(end))
        ax.set_ylabel("GME price ($)")
        ax.legend(loc="upper right", fontsize=9)
        ax.xaxis.set_major_locator(mdates.YearLocator())
        ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
        ax.grid(alpha=.17)
        ax.spines[["top", "right"]].set_visible(False)
    fig.suptitle("Long-term lines unchanged | chart-scale sensitivity remains material", fontsize=16)
    fig.text(.02, .012, "Split-adjusted stock prices, distributions excluded. Same selected anchors produce different geometry on different price scales.\nThe linear upper boundary was already crossed in September. Neither apex establishes a future event date.", fontsize=9)
    fig.tight_layout(rect=(0, .055, 1, .97), h_pad=2)
    fig.savefig(DEST / "gme_long_term_update.png", dpi=150)
    figures.append(fig)
    with PdfPages(DEST / "gme_close_update.pdf") as pdf:
        for fig in figures:
            pdf.savefig(fig)
            plt.close(fig)
    assert all(hashlib.sha256((ROOT / name).read_bytes()).hexdigest() == digest for name, digest in prior_files.items())
    print(json.dumps({"indicators": stats, "quotes": quotes, "comparison": comparison,
                      "main_geometry": geometry["recent_linear"], "alternative_geometry": geometry["recent_prior_day_anchor_linear"],
                      "trading_axis": trading_axis, "source_revisions": revisions}, indent=2))


if __name__ == "__main__":
    main()
