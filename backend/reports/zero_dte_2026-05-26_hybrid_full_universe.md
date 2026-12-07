# 0DTE Decision Summary

- Source: reports/zero_dte_2026-05-26_hybrid_full_universe.json
- Generated: 2026-05-22T09:49:55
- Requested target date: 2026-05-26
- Target trade date: 2026-05-26
- Market open available: True
- Target expiration: 2026-05-26
- Calendar note: 2026-05-26 is a regular U.S. equity session date in the local calendar.

Decision: NO_TRADE

No walk-forward contract candidate with a valid live option quote cleared the gate.

Evidence counts:
- Tickers: 23
- Opening-bell variants: 75348
- Active directional variants: 24220
- Positive expectancy variants: 106
- Accuracy-gated variants: 15
- Valid contract candidates: 0

Contract gate audit:
- Calendar: PASS - 2026-05-26 is a regular U.S. equity session date in the local calendar.
- Walk-forward edge: FAIL - 0 ticker setup(s) cleared trades, win rate, expectancy, and profit factor thresholds.
- Live 0DTE quote: FAIL - 0 setup(s) had a valid same-day option chain quote after spread and zero-quote filters.
- Final contract: FAIL - A contract requires all previous gates to pass.

Top walk-forward results:
- UBER NO_TRADE trades=296 win_rate=35.8% expectancy=1.81% pf=1.03 selected=none
- QQQ NO_TRADE trades=84 win_rate=29.8% expectancy=-3.29% pf=0.95 selected=none
- BA NO_TRADE trades=453 win_rate=34.2% expectancy=-3.65% pf=0.94 selected=none
- TSLA NO_TRADE trades=221 win_rate=33.5% expectancy=-3.91% pf=0.93 selected=none
- SHOP NO_TRADE trades=201 win_rate=34.3% expectancy=-4.49% pf=0.92 selected=none
- MU CALL trades=440 win_rate=35.5% expectancy=-5.25% pf=0.91 selected=prior-close-open-0dte-composite-th0.30-otm0.000-exittarget150_hold
- MSFT NO_TRADE trades=142 win_rate=32.4% expectancy=-5.32% pf=0.91 selected=none
- AMD PUT trades=315 win_rate=31.4% expectancy=-5.71% pf=0.90 selected=prior-close-open-0dte-reversal_volume-th0.20-otm0.000-exitclose
- PLTR NO_TRADE trades=361 win_rate=37.1% expectancy=-5.77% pf=0.90 selected=none
- AMZN PUT trades=314 win_rate=37.3% expectancy=-6.61% pf=0.88 selected=prior-close-open-0dte-rsi_reversal-th0.15-otm0.000-exittarget150_hold

Most useful in-sample variants:
- TSLA CALL volatility_breakout close trades=402 win_rate=33.8% expectancy=11.67% pf=1.20
- AMD CALL composite close trades=399 win_rate=34.6% expectancy=9.85% pf=1.17
- AMD CALL composite close trades=307 win_rate=35.5% expectancy=9.60% pf=1.17
- AVGO CALL volatility close trades=324 win_rate=33.0% expectancy=8.98% pf=1.15
- AMD CALL volatility_breakout close trades=250 win_rate=33.2% expectancy=8.80% pf=1.16
- COIN CALL volatility close trades=432 win_rate=33.3% expectancy=7.55% pf=1.13
- AMD CALL volatility close trades=499 win_rate=32.9% expectancy=7.44% pf=1.13
- PLTR PUT volatility close trades=556 win_rate=34.4% expectancy=6.52% pf=1.11
- PLTR PUT volatility close trades=444 win_rate=34.2% expectancy=6.45% pf=1.11
- AVGO CALL volatility_breakout close trades=316 win_rate=32.6% expectancy=6.35% pf=1.11

Indicator family aggregate:
- gap_reversion variants=5796 positive=273 accurate=110 avg_expectancy=-38.74% avg_win_rate=18.6% avg_pf=0.33
- volume_obv variants=2352 positive=154 accurate=97 avg_expectancy=-37.94% avg_win_rate=19.2% avg_pf=0.35
- gap_continuation variants=5796 positive=180 accurate=69 avg_expectancy=-40.44% avg_win_rate=18.2% avg_pf=0.31
- trend_volume variants=5796 positive=96 accurate=43 avg_expectancy=-41.94% avg_win_rate=17.5% avg_pf=0.29
- trend variants=5796 positive=58 accurate=25 avg_expectancy=-42.41% avg_win_rate=17.3% avg_pf=0.28
- trend_vwap variants=5796 positive=79 accurate=24 avg_expectancy=-41.73% avg_win_rate=17.5% avg_pf=0.29
- rsi_reversal variants=5796 positive=80 accurate=17 avg_expectancy=-42.74% avg_win_rate=17.0% avg_pf=0.28
- reversal_volume variants=5460 positive=81 accurate=16 avg_expectancy=-43.10% avg_win_rate=16.8% avg_pf=0.28
- volatility_breakout variants=5796 positive=88 accurate=13 avg_expectancy=-41.71% avg_win_rate=17.4% avg_pf=0.29
- composite variants=5796 positive=70 accurate=13 avg_expectancy=-41.91% avg_win_rate=17.4% avg_pf=0.29

Exit profile aggregate:
- target150_hold variants=10152 positive=282 accurate=282 avg_expectancy=-31.12% avg_win_rate=28.3% avg_pf=0.56
- target100_hold variants=10152 positive=103 accurate=103 avg_expectancy=-33.77% avg_win_rate=31.8% avg_pf=0.50
- close variants=10152 positive=894 accurate=50 avg_expectancy=-27.09% avg_win_rate=24.5% avg_pf=0.64
- target50_hold variants=10152 positive=4 accurate=4 avg_expectancy=-39.22% avg_win_rate=38.3% avg_pf=0.36
- target100_stop50 variants=10152 positive=0 accurate=0 avg_expectancy=-49.98% avg_win_rate=0.0% avg_pf=0.00
- target50_stop50 variants=10152 positive=0 accurate=0 avg_expectancy=-49.99% avg_win_rate=0.0% avg_pf=0.00
- target150_stop60 variants=10152 positive=0 accurate=0 avg_expectancy=-59.98% avg_win_rate=0.0% avg_pf=0.00

Latest factor pressure:
- AAPL Donchian/EMA trend breakout LONG score=0.95 value=0.8392
- AMD Opening range breakout LONG score=0.79 value=0.7931
- DIA Donchian/EMA trend breakout LONG score=0.78 value=0.261
- SPY Opening range breakout LONG score=0.74 value=0.7376
- AAPL Opening range breakout LONG score=0.72 value=0.7239
- AAPL RSI reversal/divergence SHORT score=-0.72 value=90.26
- DIA Opening range breakout LONG score=0.68 value=0.6825
- QQQ Opening range breakout LONG score=0.66 value=0.655
- AAPL ATR/Bollinger volatility expansion LONG score=0.65 value=0.1708
- SHOP ATR/Bollinger volatility expansion LONG score=0.62 value=0.3709
- SMCI Opening range breakout LONG score=0.61 value=0.6058
- AMZN ATR/Bollinger volatility expansion SHORT score=-0.59 value=0.06587

Accuracy-gated in-sample variants:
- AAPL CALL trend target150_hold trades=179 win_rate=41.3% expectancy=3.25% pf=1.06
- AAPL CALL trend target150_hold trades=179 win_rate=41.3% expectancy=3.25% pf=1.06
- AAPL CALL trend target150_hold trades=179 win_rate=41.3% expectancy=3.25% pf=1.06
- AAPL CALL trend_volume target150_hold trades=179 win_rate=41.3% expectancy=3.25% pf=1.06
- AAPL CALL trend_volume target150_hold trades=179 win_rate=41.3% expectancy=3.25% pf=1.06
- AAPL CALL trend_vwap target150_hold trades=179 win_rate=41.3% expectancy=3.25% pf=1.06
- AAPL CALL trend_vwap target150_hold trades=183 win_rate=41.0% expectancy=2.73% pf=1.05
- AAPL CALL trend_vwap target150_hold trades=178 win_rate=41.0% expectancy=2.43% pf=1.05
- AAPL CALL trend_volume target150_hold trades=181 win_rate=40.9% expectancy=2.11% pf=1.04
- AMZN PUT rsi_reversal target150_hold trades=559 win_rate=42.6% expectancy=1.88% pf=1.04
