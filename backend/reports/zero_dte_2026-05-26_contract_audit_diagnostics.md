# 0DTE Decision Summary

- Source: reports/zero_dte_2026-05-26_contract_audit_diagnostics.json
- Generated: 2026-05-22T10:17:14
- Requested target date: 2026-05-26
- Target trade date: 2026-05-26
- Market open available: True
- Target expiration: 2026-05-26
- Calendar note: 2026-05-26 is a regular U.S. equity session date in the local calendar.

Decision: NO_TRADE

No walk-forward contract candidate with a valid live option quote cleared the gate.

Evidence counts:
- Tickers: 8
- Opening-bell variants: 26208
- Active directional variants: 10948
- Positive expectancy variants: 74
- Accuracy-gated variants: 15
- Recent-robust variants: 12
- Unique recent-robust setups: 4
- Valid contract candidates: 0

Contract gate audit:
- Calendar: PASS - 2026-05-26 is a regular U.S. equity session date in the local calendar.
- Walk-forward edge: FAIL - 0 ticker setup(s) cleared full walk-forward validation. 29 latest variant(s) passed the rolling training filter.
- Live 0DTE quote: FAIL - 0 setup(s) had a valid same-day option chain quote after spread and zero-quote filters.
- Final contract: FAIL - A contract requires all previous gates to pass.

Top walk-forward results:
- UBER NO_TRADE trades=296 win_rate=35.8% expectancy=1.81% pf=1.03 selected=none
- QQQ NO_TRADE trades=84 win_rate=29.8% expectancy=-3.29% pf=0.95 selected=none
- BA NO_TRADE trades=453 win_rate=34.2% expectancy=-3.65% pf=0.94 selected=none
- TSLA NO_TRADE trades=221 win_rate=33.5% expectancy=-3.91% pf=0.93 selected=none
- MU CALL trades=440 win_rate=35.5% expectancy=-5.25% pf=0.91 selected=prior-close-open-0dte-composite-th0.30-otm0.000-exittarget150_hold
- AMD PUT trades=315 win_rate=31.4% expectancy=-5.71% pf=0.90 selected=prior-close-open-0dte-reversal_volume-th0.20-otm0.000-exitclose
- AMZN PUT trades=314 win_rate=37.3% expectancy=-6.46% pf=0.88 selected=prior-close-open-0dte-rsi_reversal-th0.15-otm0.000-exittarget150_hold
- AAPL CALL trades=191 win_rate=34.6% expectancy=-15.68% pf=0.74 selected=prior-close-open-0dte-volatility_breakout-th0.15-otm0.000-exitclose

Walk-forward rejection diagnostics:
- evaluated=22064 active=10948 passed=29 no_active=11116 insufficient_trades=28 negative_expectancy=10654 low_pf=86 low_win_rate=151
- QQQ PUT low_train_win_rate prior-close-open-0dte-rsi_reversal-th0.25-otm0.000-exitclose train_trades=188 train_win_rate=35.6% train_expectancy=16.36% train_pf=1.29
- QQQ PUT low_train_win_rate prior-close-open-0dte-rsi_reversal-th0.15-otm0.000-exitclose train_trades=237 train_win_rate=34.2% train_expectancy=14.94% train_pf=1.26
- QQQ PUT low_train_win_rate prior-close-open-0dte-reversal_volume-th0.10-otm0.000-exitclose train_trades=245 train_win_rate=34.3% train_expectancy=14.61% train_pf=1.26
- QQQ PUT low_train_win_rate prior-close-open-0dte-rsi_reversal-th0.20-otm0.000-exitclose train_trades=207 train_win_rate=34.8% train_expectancy=14.39% train_pf=1.25
- QQQ PUT low_train_win_rate prior-close-open-0dte-reversal_volume-th0.15-otm0.000-exitclose train_trades=207 train_win_rate=34.8% train_expectancy=14.39% train_pf=1.25
- QQQ PUT low_train_win_rate prior-close-open-0dte-rsi_reversal-th0.10-otm0.000-exitclose train_trades=256 train_win_rate=33.2% train_expectancy=10.46% train_pf=1.18
- QQQ PUT low_train_win_rate prior-close-open-0dte-reversal_volume-th0.05-otm0.000-exitclose train_trades=267 train_win_rate=33.3% train_expectancy=8.86% train_pf=1.15
- QQQ PUT low_train_win_rate prior-close-open-0dte-rsi_reversal-th0.05-otm0.000-exitclose train_trades=270 train_win_rate=33.3% train_expectancy=8.39% train_pf=1.14

Contract audit by ticker:
- AAPL FAIL reason=no_walk_forward_edge model_edge=False expiration=2026-05-26 viable_quotes=0
- AMD FAIL reason=no_walk_forward_edge model_edge=False expiration=none viable_quotes=0
- MU FAIL reason=no_walk_forward_edge model_edge=False expiration=none viable_quotes=0
- QQQ FAIL reason=no_walk_forward_edge model_edge=False expiration=2026-05-26 viable_quotes=0
- AMZN FAIL reason=no_walk_forward_edge model_edge=False expiration=2026-05-26 viable_quotes=0
- TSLA FAIL reason=no_walk_forward_edge model_edge=False expiration=2026-05-26 viable_quotes=0
- BA FAIL reason=no_walk_forward_edge model_edge=False expiration=none viable_quotes=0
- UBER FAIL reason=no_walk_forward_edge model_edge=False expiration=none viable_quotes=0

Most useful in-sample variants:
- TSLA CALL volatility_breakout close trades=402 win_rate=33.8% expectancy=11.67% pf=1.20
- AMD CALL composite close trades=399 win_rate=34.6% expectancy=9.85% pf=1.17
- AMD CALL composite close trades=307 win_rate=35.5% expectancy=9.60% pf=1.17
- AMD CALL volatility_breakout close trades=250 win_rate=33.2% expectancy=8.80% pf=1.16
- AMD CALL volatility close trades=596 win_rate=33.2% expectancy=5.98% pf=1.10
- AMD CALL trend_vwap close trades=205 win_rate=34.1% expectancy=5.57% pf=1.10
- AMD CALL trend_vwap close trades=337 win_rate=34.1% expectancy=5.48% pf=1.09
- AAPL CALL trend close trades=179 win_rate=33.0% expectancy=5.35% pf=1.09
- AAPL CALL trend close trades=179 win_rate=33.0% expectancy=5.35% pf=1.09
- AAPL CALL trend close trades=179 win_rate=33.0% expectancy=5.35% pf=1.09

Indicator family aggregate:
- gap_reversion variants=2016 positive=88 accurate=32 recent_robust=22 avg_expectancy=-38.76% avg_recent_expectancy=-38.94% avg_win_rate=18.6% avg_pf=0.33
- gap_continuation variants=2016 positive=63 accurate=30 recent_robust=19 avg_expectancy=-39.86% avg_recent_expectancy=-38.84% avg_win_rate=18.6% avg_pf=0.31
- volume_obv variants=784 positive=50 accurate=32 recent_robust=4 avg_expectancy=-38.13% avg_recent_expectancy=-21.04% avg_win_rate=19.3% avg_pf=0.34
- trend_volume variants=2016 positive=39 accurate=13 recent_robust=4 avg_expectancy=-41.99% avg_recent_expectancy=-43.47% avg_win_rate=17.5% avg_pf=0.29
- trend_vwap variants=2016 positive=38 accurate=9 recent_robust=4 avg_expectancy=-41.40% avg_recent_expectancy=-43.42% avg_win_rate=17.7% avg_pf=0.29
- rsi_reversal variants=2016 positive=23 accurate=11 recent_robust=3 avg_expectancy=-42.91% avg_recent_expectancy=-44.70% avg_win_rate=17.1% avg_pf=0.28
- trend variants=2016 positive=26 accurate=9 recent_robust=3 avg_expectancy=-42.20% avg_recent_expectancy=-43.29% avg_win_rate=17.4% avg_pf=0.28
- volatility_breakout variants=2016 positive=35 accurate=5 recent_robust=1 avg_expectancy=-41.35% avg_recent_expectancy=-42.28% avg_win_rate=17.6% avg_pf=0.29
- reversal_volume variants=1904 positive=19 accurate=5 recent_robust=0 avg_expectancy=-43.47% avg_recent_expectancy=-45.18% avg_win_rate=16.8% avg_pf=0.27
- vwap variants=1876 positive=16 accurate=5 recent_robust=0 avg_expectancy=-40.28% avg_recent_expectancy=-42.89% avg_win_rate=18.2% avg_pf=0.30

Exit profile aggregate:
- target150_hold variants=3532 positive=96 accurate=96 recent_robust=44 avg_expectancy=-30.88% avg_recent_expectancy=-31.96% avg_win_rate=28.4% avg_pf=0.56
- target100_hold variants=3532 positive=43 accurate=43 recent_robust=9 avg_expectancy=-33.09% avg_recent_expectancy=-34.48% avg_win_rate=32.2% avg_pf=0.51
- close variants=3532 positive=306 accurate=15 recent_robust=7 avg_expectancy=-27.13% avg_recent_expectancy=-28.25% avg_win_rate=24.7% avg_pf=0.63
- target50_hold variants=3532 positive=0 accurate=0 recent_robust=0 avg_expectancy=-38.73% avg_recent_expectancy=-39.91% avg_win_rate=38.6% avg_pf=0.36
- target50_stop50 variants=3532 positive=0 accurate=0 recent_robust=0 avg_expectancy=-50.00% avg_recent_expectancy=-49.72% avg_win_rate=0.0% avg_pf=0.00
- target100_stop50 variants=3532 positive=0 accurate=0 recent_robust=0 avg_expectancy=-50.00% avg_recent_expectancy=-49.72% avg_win_rate=0.0% avg_pf=0.00
- target150_stop60 variants=3532 positive=0 accurate=0 recent_robust=0 avg_expectancy=-60.00% avg_recent_expectancy=-59.66% avg_win_rate=0.0% avg_pf=0.00

Latest factor pressure:
- AAPL Donchian/EMA trend breakout LONG score=0.95 value=0.8399
- AAPL Opening range breakout LONG score=0.79 value=0.7944
- AAPL RSI reversal/divergence SHORT score=-0.73 value=90.45
- AMD Opening range breakout LONG score=0.73 value=0.7255
- AAPL ATR/Bollinger volatility expansion LONG score=0.66 value=0.1716
- AMZN ATR/Bollinger volatility expansion SHORT score=-0.59 value=0.06557
- QQQ Opening range breakout LONG score=0.56 value=0.5586
- MU ATR/Bollinger volatility expansion LONG score=0.51 value=0.6055
- TSLA ATR/Bollinger volatility expansion LONG score=0.43 value=0.224
- MU Opening range breakout LONG score=0.42 value=0.4181
- AMZN Opening range breakout LONG score=0.39 value=0.3867
- AMD ATR/Bollinger volatility expansion LONG score=0.35 value=0.4753

Recent-robust variants:
- AAPL CALL trend target150_hold trades=179 recent_trades=32 recent_win_rate=50.0% recent_expectancy=15.50% recent_pf=1.32
- AAPL CALL trend target150_hold trades=179 recent_trades=32 recent_win_rate=50.0% recent_expectancy=15.50% recent_pf=1.32
- AAPL CALL trend target150_hold trades=179 recent_trades=32 recent_win_rate=50.0% recent_expectancy=15.50% recent_pf=1.32
- AAPL CALL trend_volume target150_hold trades=179 recent_trades=32 recent_win_rate=50.0% recent_expectancy=15.50% recent_pf=1.32
- AAPL CALL trend_volume target150_hold trades=179 recent_trades=32 recent_win_rate=50.0% recent_expectancy=15.50% recent_pf=1.32
- AAPL CALL trend_vwap target150_hold trades=179 recent_trades=32 recent_win_rate=50.0% recent_expectancy=15.50% recent_pf=1.32
- AAPL CALL trend_vwap target150_hold trades=183 recent_trades=32 recent_win_rate=50.0% recent_expectancy=15.50% recent_pf=1.32
- AAPL CALL trend_vwap target150_hold trades=178 recent_trades=32 recent_win_rate=50.0% recent_expectancy=15.50% recent_pf=1.32
- AAPL CALL trend_volume target150_hold trades=181 recent_trades=32 recent_win_rate=50.0% recent_expectancy=15.50% recent_pf=1.32
- AAPL CALL trend_volume target150_hold trades=176 recent_trades=32 recent_win_rate=50.0% recent_expectancy=15.50% recent_pf=1.32

Consolidated robust setups:
- AAPL CALL trend target150_hold otm=0.000 duplicates=3 threshold=0.35 recent_trades=32 recent_win_rate=50.0% recent_expectancy=15.50% recent_pf=1.32
- AAPL CALL trend_volume target150_hold otm=0.000 duplicates=4 threshold=0.30 recent_trades=32 recent_win_rate=50.0% recent_expectancy=15.50% recent_pf=1.32
- AAPL CALL trend_vwap target150_hold otm=0.000 duplicates=4 threshold=0.40 recent_trades=32 recent_win_rate=50.0% recent_expectancy=15.50% recent_pf=1.32
- AMZN PUT rsi_reversal target150_hold otm=0.000 duplicates=1 threshold=0.05 recent_trades=124 recent_win_rate=40.3% recent_expectancy=1.10% recent_pf=1.02

Accuracy-gated in-sample variants:
- AAPL CALL trend target150_hold trades=179 win_rate=41.3% expectancy=3.51% pf=1.07
- AAPL CALL trend target150_hold trades=179 win_rate=41.3% expectancy=3.51% pf=1.07
- AAPL CALL trend target150_hold trades=179 win_rate=41.3% expectancy=3.51% pf=1.07
- AAPL CALL trend_volume target150_hold trades=179 win_rate=41.3% expectancy=3.51% pf=1.07
- AAPL CALL trend_volume target150_hold trades=179 win_rate=41.3% expectancy=3.51% pf=1.07
- AAPL CALL trend_vwap target150_hold trades=179 win_rate=41.3% expectancy=3.51% pf=1.07
- AAPL CALL trend_vwap target150_hold trades=183 win_rate=41.0% expectancy=2.98% pf=1.06
- AAPL CALL trend_vwap target150_hold trades=178 win_rate=41.0% expectancy=2.69% pf=1.05
- AAPL CALL trend_volume target150_hold trades=181 win_rate=40.9% expectancy=2.37% pf=1.05
- AMZN PUT rsi_reversal target150_hold trades=559 win_rate=42.6% expectancy=1.97% pf=1.04
