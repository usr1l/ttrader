# 0DTE Decision Summary

- Source: reports/zero_dte_2026-05-26_aapl_hybrid_smoke.json
- Generated: 2026-05-22T09:52:04
- Requested target date: 2026-05-26
- Target trade date: 2026-05-26
- Market open available: True
- Target expiration: 2026-05-26
- Calendar note: 2026-05-26 is a regular U.S. equity session date in the local calendar.

Decision: NO_TRADE

No walk-forward contract candidate with a valid live option quote cleared the gate.

Evidence counts:
- Tickers: 1
- Opening-bell variants: 56
- Active directional variants: 56
- Positive expectancy variants: 4
- Accuracy-gated variants: 2
- Valid contract candidates: 0

Contract gate audit:
- Calendar: PASS - 2026-05-26 is a regular U.S. equity session date in the local calendar.
- Walk-forward edge: FAIL - 0 ticker setup(s) cleared trades, win rate, expectancy, and profit factor thresholds.
- Live 0DTE quote: FAIL - 0 setup(s) had a valid same-day option chain quote after spread and zero-quote filters.
- Final contract: FAIL - A contract requires all previous gates to pass.

Top walk-forward results:
- AAPL CALL trades=34 win_rate=29.4% expectancy=-29.30% pf=0.56 selected=prior-close-open-0dte-trend_vwap-th0.35-otm0.000-exittarget150_hold

Most useful in-sample variants:
- AAPL CALL trend_volume close trades=179 win_rate=33.0% expectancy=5.19% pf=1.09
- AAPL CALL trend_vwap close trades=183 win_rate=32.8% expectancy=4.63% pf=1.08
- AAPL CALL trend_volume target150_hold trades=179 win_rate=41.3% expectancy=3.36% pf=1.07
- AAPL CALL trend_vwap target150_hold trades=183 win_rate=41.0% expectancy=2.83% pf=1.06

Indicator family aggregate:
- trend_volume variants=28 positive=2 accurate=1 avg_expectancy=-42.32% avg_win_rate=17.0% avg_pf=0.29
- trend_vwap variants=28 positive=2 accurate=1 avg_expectancy=-42.47% avg_win_rate=16.9% avg_pf=0.29

Exit profile aggregate:
- target150_hold variants=8 positive=2 accurate=2 avg_expectancy=-32.06% avg_win_rate=28.2% avg_pf=0.57
- close variants=8 positive=2 accurate=0 avg_expectancy=-27.52% avg_win_rate=23.3% avg_pf=0.65
- target100_hold variants=8 positive=0 accurate=0 avg_expectancy=-35.19% avg_win_rate=31.1% avg_pf=0.50
- target50_hold variants=8 positive=0 accurate=0 avg_expectancy=-42.02% avg_win_rate=35.9% avg_pf=0.34
- target50_stop50 variants=8 positive=0 accurate=0 avg_expectancy=-50.00% avg_win_rate=0.0% avg_pf=0.00
- target100_stop50 variants=8 positive=0 accurate=0 avg_expectancy=-50.00% avg_win_rate=0.0% avg_pf=0.00
- target150_stop60 variants=8 positive=0 accurate=0 avg_expectancy=-60.00% avg_win_rate=0.0% avg_pf=0.00

Latest factor pressure:
- AAPL Donchian/EMA trend breakout LONG score=0.95 value=0.8395
- AAPL Opening range breakout LONG score=0.75 value=0.7521
- AAPL RSI reversal/divergence SHORT score=-0.72 value=90.34
- AAPL ATR/Bollinger volatility expansion LONG score=0.66 value=0.1711
- AAPL VWAP reclaim/reject LONG score=0.07 value=0.06814
- AAPL Volume surge plus OBV NEUTRAL score=0.03 value=0.09827

Accuracy-gated in-sample variants:
- AAPL CALL trend_volume target150_hold trades=179 win_rate=41.3% expectancy=3.36% pf=1.07
- AAPL CALL trend_vwap target150_hold trades=183 win_rate=41.0% expectancy=2.83% pf=1.06
