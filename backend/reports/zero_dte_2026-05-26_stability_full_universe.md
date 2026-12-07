# 0DTE Decision Summary

- Source: reports/zero_dte_2026-05-26_stability_full_universe.json
- Generated: 2026-05-22T12:02:09
- Requested target date: 2026-05-26
- Target trade date: 2026-05-26
- Market open available: True
- Target expiration: 2026-05-26
- Calendar note: 2026-05-26 is a regular U.S. equity session date in the local calendar.

Decision: NO_TRADE

No walk-forward contract candidate with a valid live option quote cleared the gate.

Evidence counts:
- Tickers: 23
- Opening-bell variants: 92736
- Active directional variants: 32508
- Positive expectancy variants: 165
- Accuracy-gated variants: 27
- Recent-robust variants: 22
- Unique recent-robust setups: 7
- Position-sized robust setups: 5
- Stability-gated robust setups: 5
- Intraday open-window variants: 8694
- Intraday positive variants: 34
- Intraday position-sized variants: 31
- Valid contract candidates: 0
- Shadow contract candidates: 1
- Rolling-training contract candidates: 2

Contract gate audit:
- Calendar: PASS - 2026-05-26 is a regular U.S. equity session date in the local calendar.
- Walk-forward edge: FAIL - 0 ticker setup(s) cleared full walk-forward validation. 55 latest variant(s) passed the rolling training filter.
- Live 0DTE quote: FAIL - 0 setup(s) had a valid same-day option chain quote after spread and zero-quote filters.
- Final contract: FAIL - A contract requires all previous gates to pass.

Top walk-forward results:
- UBER NO_TRADE trades=301 win_rate=35.9% expectancy=1.78% pf=1.03 selected=none
- MSFT NO_TRADE trades=187 win_rate=32.6% expectancy=-0.49% pf=0.99 selected=none
- AMZN PUT trades=341 win_rate=37.8% expectancy=-2.85% pf=0.95 selected=prior-close-open-0dte-reversal_consensus-th0.20-otm0.000-exittarget150_hold
- TSLA NO_TRADE trades=237 win_rate=34.2% expectancy=-3.14% pf=0.95 selected=none
- BA NO_TRADE trades=476 win_rate=34.0% expectancy=-5.05% pf=0.91 selected=none
- AMD PUT trades=329 win_rate=31.6% expectancy=-5.51% pf=0.91 selected=prior-close-open-0dte-rsi_reversal-th0.30-otm0.000-exitclose
- QQQ NO_TRADE trades=87 win_rate=28.7% expectancy=-5.52% pf=0.91 selected=none
- MU CALL trades=451 win_rate=35.5% expectancy=-5.75% pf=0.90 selected=prior-close-open-0dte-composite-th0.30-otm0.000-exittarget150_hold
- SHOP CALL trades=226 win_rate=34.1% expectancy=-6.74% pf=0.88 selected=prior-close-open-0dte-reversal_consensus-th0.15-otm0.000-exitclose
- GOOGL NO_TRADE trades=356 win_rate=37.1% expectancy=-7.08% pf=0.87 selected=none

Walk-forward rejection diagnostics:
- evaluated=80920 active=32508 passed=55 no_active=48412 insufficient_trades=28 negative_expectancy=31945 low_pf=166 low_win_rate=314
- PLTR PUT low_train_win_rate prior-close-open-0dte-volatility-th0.35-otm0.000-exitclose train_trades=204 train_win_rate=33.8% train_expectancy=18.66% train_pf=1.32
- PLTR PUT low_train_win_rate prior-close-open-0dte-volatility_breakout-th0.15-otm0.000-exitclose train_trades=269 train_win_rate=34.9% train_expectancy=17.27% train_pf=1.31
- PLTR PUT low_train_win_rate prior-close-open-0dte-volatility_breakout-th0.20-otm0.000-exitclose train_trades=214 train_win_rate=35.5% train_expectancy=17.01% train_pf=1.30
- QQQ PUT low_train_win_rate prior-close-open-0dte-rsi_reversal-th0.25-otm0.000-exitclose train_trades=188 train_win_rate=35.6% train_expectancy=16.36% train_pf=1.29
- INTC CALL low_train_win_rate prior-close-open-0dte-breakout_consensus-th0.30-otm0.000-exitclose train_trades=133 train_win_rate=33.1% train_expectancy=15.90% train_pf=1.28
- QQQ PUT low_train_win_rate prior-close-open-0dte-rsi_reversal-th0.15-otm0.000-exitclose train_trades=237 train_win_rate=34.2% train_expectancy=14.94% train_pf=1.26
- INTC CALL low_train_win_rate prior-close-open-0dte-volatility_breakout-th0.20-otm0.000-exitclose train_trades=240 train_win_rate=34.6% train_expectancy=14.76% train_pf=1.26
- QQQ PUT low_train_win_rate prior-close-open-0dte-reversal_volume-th0.10-otm0.000-exitclose train_trades=245 train_win_rate=34.3% train_expectancy=14.61% train_pf=1.26

Intraday open-window variants:
- TSLA CALL opening_range window=120m trades=31 win_rate=45.2% expectancy=32.60% pf=1.68
- TSLA CALL opening_range window=120m trades=36 win_rate=44.4% expectancy=28.82% pf=1.58
- TSLA CALL opening_range window=120m trades=29 win_rate=44.8% expectancy=28.64% pf=1.57
- TSLA CALL breakout_consensus window=120m trades=30 win_rate=40.0% expectancy=25.24% pf=1.48
- TSLA CALL opening_range window=120m trades=40 win_rate=42.5% expectancy=23.46% pf=1.46
- TSLA CALL opening_range window=120m trades=46 win_rate=41.3% expectancy=17.53% pf=1.36
- AAPL CALL volatility window=120m trades=26 win_rate=38.5% expectancy=15.76% pf=1.36
- AAPL CALL volatility window=120m trades=18 win_rate=38.9% expectancy=12.57% pf=1.29
- TSLA CALL breakout_consensus window=120m trades=22 win_rate=40.9% expectancy=12.15% pf=1.22
- AAPL CALL volatility window=120m trades=12 win_rate=50.0% expectancy=9.55% pf=1.25

Contract audit by ticker:
- AMD FAIL reason=no_walk_forward_edge model_edge=False expiration=none viable_quotes=0
- AAPL FAIL reason=no_walk_forward_edge model_edge=False expiration=2026-05-26 viable_quotes=0
- DIA FAIL reason=no_walk_forward_edge model_edge=False expiration=none viable_quotes=0
- MU FAIL reason=no_walk_forward_edge model_edge=False expiration=none viable_quotes=0
- INTC FAIL reason=no_walk_forward_edge model_edge=False expiration=none viable_quotes=0
- SMCI FAIL reason=no_walk_forward_edge model_edge=False expiration=none viable_quotes=0
- QQQ FAIL reason=no_walk_forward_edge model_edge=False expiration=2026-05-26 viable_quotes=0
- AVGO FAIL reason=no_walk_forward_edge model_edge=False expiration=2026-05-26 viable_quotes=0
- AMZN FAIL reason=no_walk_forward_edge model_edge=False expiration=2026-05-26 viable_quotes=0
- GOOGL FAIL reason=no_walk_forward_edge model_edge=False expiration=2026-05-26 viable_quotes=0
- TSLA FAIL reason=no_walk_forward_edge model_edge=False expiration=2026-05-26 viable_quotes=0
- PLTR FAIL reason=no_walk_forward_edge model_edge=False expiration=none viable_quotes=0

Shadow contract audit:
- AAPL CALL PASS reason=valid_contract_candidate setup=prior-close-open-0dte-trend-th0.35-otm0.000-exittarget150_hold expiration=2026-05-26 contract=AAPL260526C00310000
- AMD FAIL reason=no_position_sized_robust_setup setup=none expiration=none
- DIA FAIL reason=no_position_sized_robust_setup setup=none expiration=none
- MU FAIL reason=no_position_sized_robust_setup setup=none expiration=none
- INTC FAIL reason=no_position_sized_robust_setup setup=none expiration=none
- SMCI FAIL reason=no_position_sized_robust_setup setup=none expiration=none
- QQQ FAIL reason=no_position_sized_robust_setup setup=none expiration=2026-05-26
- AVGO FAIL reason=no_position_sized_robust_setup setup=none expiration=2026-05-26
- AMZN FAIL reason=no_position_sized_robust_setup setup=none expiration=2026-05-26
- GOOGL FAIL reason=no_position_sized_robust_setup setup=none expiration=2026-05-26

Latest rolling-training contract audit:
- AAPL CALL PASS reason=valid_contract_candidate setup=prior-close-open-0dte-volatility_breakout-th0.15-otm0.000-exitclose train_trades=247 train_expectancy=20.87% train_pf=1.39 contract=AAPL260526C00310000
- AMZN PUT PASS reason=valid_contract_candidate setup=prior-close-open-0dte-reversal_consensus-th0.20-otm0.000-exittarget150_hold train_trades=141 train_expectancy=5.63% train_pf=1.12 contract=AMZN260526P00267500
- DIA PUT FAIL reason=no_matching_0dte_expiration setup=prior-close-open-0dte-reversal_consensus-th0.30-otm0.000-exitclose train_trades=63 train_expectancy=48.43% train_pf=1.97
- AMD PUT FAIL reason=no_matching_0dte_expiration setup=prior-close-open-0dte-rsi_reversal-th0.30-otm0.000-exitclose train_trades=100 train_expectancy=29.47% train_pf=1.56
- SHOP CALL FAIL reason=no_matching_0dte_expiration setup=prior-close-open-0dte-reversal_consensus-th0.15-otm0.000-exitclose train_trades=194 train_expectancy=20.25% train_pf=1.37
- MU CALL FAIL reason=no_matching_0dte_expiration setup=prior-close-open-0dte-composite-th0.30-otm0.000-exittarget150_hold train_trades=192 train_expectancy=8.21% train_pf=1.17
- INTC FAIL reason=no_latest_rolling_training_edge setup=none train_trades=0 train_expectancy=0.00% train_pf=0.00
- SMCI FAIL reason=no_latest_rolling_training_edge setup=none train_trades=0 train_expectancy=0.00% train_pf=0.00
- QQQ FAIL reason=no_latest_rolling_training_edge setup=none train_trades=0 train_expectancy=0.00% train_pf=0.00
- AVGO FAIL reason=no_latest_rolling_training_edge setup=none train_trades=0 train_expectancy=0.00% train_pf=0.00

Most useful in-sample variants:
- TSLA CALL volatility_breakout close trades=319 win_rate=35.7% expectancy=20.84% pf=1.36
- AAPL PUT reversal_consensus close trades=86 win_rate=36.0% expectancy=15.36% pf=1.28
- AMD CALL volatility_breakout close trades=164 win_rate=34.8% expectancy=14.44% pf=1.26
- TSLA CALL breakout_consensus close trades=412 win_rate=34.0% expectancy=13.84% pf=1.23
- TSLA CALL volatility_breakout close trades=402 win_rate=33.8% expectancy=11.67% pf=1.20
- TSLA CALL volatility_breakout close trades=319 win_rate=32.3% expectancy=10.21% pf=1.17
- AMD CALL trend close trades=180 win_rate=35.6% expectancy=9.95% pf=1.18
- AMD CALL composite close trades=399 win_rate=34.6% expectancy=9.87% pf=1.17
- AMD CALL composite close trades=307 win_rate=35.5% expectancy=9.63% pf=1.17
- AMD CALL trend_consensus close trades=181 win_rate=35.4% expectancy=9.34% pf=1.16

Indicator family aggregate:
- gap_reversion variants=5796 positive=273 accurate=110 recent_robust=67 avg_expectancy=-38.78% avg_recent_expectancy=-39.97% avg_win_rate=18.6% avg_pf=0.33
- gap_continuation variants=5796 positive=180 accurate=69 recent_robust=38 avg_expectancy=-40.44% avg_recent_expectancy=-40.35% avg_win_rate=18.2% avg_pf=0.31
- trend_volume variants=5796 positive=97 accurate=44 recent_robust=17 avg_expectancy=-41.97% avg_recent_expectancy=-44.57% avg_win_rate=17.5% avg_pf=0.29
- trend variants=5796 positive=58 accurate=25 recent_robust=10 avg_expectancy=-42.45% avg_recent_expectancy=-44.57% avg_win_rate=17.3% avg_pf=0.28
- volume_obv variants=2352 positive=154 accurate=97 recent_robust=9 avg_expectancy=-37.94% avg_recent_expectancy=-29.30% avg_win_rate=19.2% avg_pf=0.35
- trend_consensus variants=5796 positive=85 accurate=32 recent_robust=9 avg_expectancy=-42.01% avg_recent_expectancy=-44.62% avg_win_rate=17.4% avg_pf=0.29
- reversal_consensus variants=5796 positive=90 accurate=22 recent_robust=9 avg_expectancy=-42.44% avg_recent_expectancy=-41.87% avg_win_rate=17.1% avg_pf=0.28
- trend_vwap variants=5796 positive=79 accurate=24 recent_robust=6 avg_expectancy=-41.76% avg_recent_expectancy=-44.43% avg_win_rate=17.5% avg_pf=0.29
- breakout_consensus variants=5796 positive=62 accurate=23 recent_robust=5 avg_expectancy=-42.08% avg_recent_expectancy=-44.13% avg_win_rate=17.4% avg_pf=0.29
- rsi_reversal variants=5796 positive=80 accurate=17 recent_robust=4 avg_expectancy=-42.74% avg_recent_expectancy=-42.28% avg_win_rate=17.0% avg_pf=0.28

Exit profile aggregate:
- target150_hold variants=12636 positive=339 accurate=339 recent_robust=128 avg_expectancy=-31.33% avg_recent_expectancy=-33.27% avg_win_rate=28.2% avg_pf=0.56
- target100_hold variants=12636 positive=118 accurate=118 recent_robust=32 avg_expectancy=-33.94% avg_recent_expectancy=-35.82% avg_win_rate=31.8% avg_pf=0.50
- close variants=12636 positive=1062 accurate=57 recent_robust=22 avg_expectancy=-27.44% avg_recent_expectancy=-29.48% avg_win_rate=24.4% avg_pf=0.63
- target50_hold variants=12636 positive=4 accurate=4 recent_robust=2 avg_expectancy=-39.32% avg_recent_expectancy=-40.94% avg_win_rate=38.2% avg_pf=0.36
- target50_stop50 variants=12636 positive=0 accurate=0 recent_robust=0 avg_expectancy=-50.00% avg_recent_expectancy=-49.78% avg_win_rate=0.0% avg_pf=0.00
- target100_stop50 variants=12636 positive=0 accurate=0 recent_robust=0 avg_expectancy=-50.00% avg_recent_expectancy=-49.78% avg_win_rate=0.0% avg_pf=0.00
- target150_stop60 variants=12636 positive=0 accurate=0 recent_robust=0 avg_expectancy=-60.00% avg_recent_expectancy=-59.73% avg_win_rate=0.0% avg_pf=0.00

Latest factor pressure:
- AMD Donchian/EMA trend breakout LONG score=1.00 value=1
- AAPL Donchian/EMA trend breakout LONG score=0.95 value=0.8412
- AAPL Opening range breakout LONG score=0.93 value=0.9318
- AMD Opening range breakout LONG score=0.83 value=0.8345
- DIA Opening range breakout LONG score=0.78 value=0.7833
- DIA Donchian/EMA trend breakout LONG score=0.78 value=0.263
- SMCI Opening range breakout LONG score=0.74 value=0.745
- AAPL RSI reversal/divergence SHORT score=-0.74 value=90.79
- SPY Opening range breakout LONG score=0.70 value=0.7039
- AAPL ATR/Bollinger volatility expansion LONG score=0.68 value=0.1731
- QQQ Opening range breakout LONG score=0.65 value=0.6488
- SHOP ATR/Bollinger volatility expansion LONG score=0.62 value=0.3725

Recent-robust variants:
- AAPL CALL trend target150_hold trades=179 recent_trades=32 recent_win_rate=50.0% recent_expectancy=18.27% recent_pf=1.37
- AAPL CALL trend target150_hold trades=179 recent_trades=32 recent_win_rate=50.0% recent_expectancy=18.27% recent_pf=1.37
- AAPL CALL trend target150_hold trades=179 recent_trades=32 recent_win_rate=50.0% recent_expectancy=18.27% recent_pf=1.37
- AAPL CALL trend_volume target150_hold trades=179 recent_trades=32 recent_win_rate=50.0% recent_expectancy=18.27% recent_pf=1.37
- AAPL CALL trend_volume target150_hold trades=179 recent_trades=32 recent_win_rate=50.0% recent_expectancy=18.27% recent_pf=1.37
- AAPL CALL trend_vwap target150_hold trades=179 recent_trades=32 recent_win_rate=50.0% recent_expectancy=18.27% recent_pf=1.37
- AAPL CALL trend_consensus target150_hold trades=179 recent_trades=32 recent_win_rate=50.0% recent_expectancy=18.27% recent_pf=1.37
- AAPL CALL trend_consensus target150_hold trades=179 recent_trades=32 recent_win_rate=50.0% recent_expectancy=18.27% recent_pf=1.37
- AAPL CALL trend_vwap target150_hold trades=183 recent_trades=32 recent_win_rate=50.0% recent_expectancy=18.27% recent_pf=1.37
- AAPL CALL trend_vwap target150_hold trades=178 recent_trades=32 recent_win_rate=50.0% recent_expectancy=18.27% recent_pf=1.37

Consolidated robust setups:
- AAPL CALL trend target150_hold otm=0.000 duplicates=3 threshold=0.35 recent_trades=32 recent_win_rate=50.0% recent_expectancy=18.27% recent_pf=1.37
- AAPL CALL trend_volume target150_hold otm=0.000 duplicates=5 threshold=0.30 recent_trades=32 recent_win_rate=50.0% recent_expectancy=18.27% recent_pf=1.37
- AAPL CALL trend_vwap target150_hold otm=0.000 duplicates=4 threshold=0.40 recent_trades=32 recent_win_rate=50.0% recent_expectancy=18.27% recent_pf=1.37
- AAPL CALL trend_consensus target150_hold otm=0.000 duplicates=4 threshold=0.35 recent_trades=32 recent_win_rate=50.0% recent_expectancy=18.27% recent_pf=1.37
- AAPL CALL composite target150_hold otm=0.000 duplicates=1 threshold=0.25 recent_trades=67 recent_win_rate=49.3% recent_expectancy=14.92% recent_pf=1.30
- AAPL CALL breakout_consensus target150_hold otm=0.000 duplicates=4 threshold=0.45 recent_trades=34 recent_win_rate=47.1% recent_expectancy=14.19% recent_pf=1.29
- AMZN PUT rsi_reversal target150_hold otm=0.000 duplicates=1 threshold=0.05 recent_trades=124 recent_win_rate=40.3% recent_expectancy=0.73% recent_pf=1.01

Position-sized robust setups:
- AAPL CALL trend target150_hold otm=0.000 duplicates=3 threshold=0.35 recent_trades=32 recent_expectancy=18.27% sized_total=6.2% sized_max_dd=13.6%
- AAPL CALL trend_volume target150_hold otm=0.000 duplicates=4 threshold=0.30 recent_trades=32 recent_expectancy=18.27% sized_total=6.2% sized_max_dd=13.6%
- AAPL CALL trend_vwap target150_hold otm=0.000 duplicates=4 threshold=0.40 recent_trades=32 recent_expectancy=18.27% sized_total=6.2% sized_max_dd=13.6%
- AAPL CALL trend_consensus target150_hold otm=0.000 duplicates=4 threshold=0.35 recent_trades=32 recent_expectancy=18.27% sized_total=6.2% sized_max_dd=13.6%
- AAPL CALL breakout_consensus target150_hold otm=0.000 duplicates=3 threshold=0.45 recent_trades=34 recent_expectancy=14.19% sized_total=3.2% sized_max_dd=15.3%

Stability-gated robust setups:
- AAPL CALL trend target150_hold otm=0.000 duplicates=3 confidence=68.4% z=0.48 recent_expectancy=18.27% sized_total=6.2%
- AAPL CALL trend_volume target150_hold otm=0.000 duplicates=3 confidence=68.4% z=0.48 recent_expectancy=18.27% sized_total=6.2%
- AAPL CALL trend_vwap target150_hold otm=0.000 duplicates=4 confidence=68.4% z=0.48 recent_expectancy=18.27% sized_total=6.2%
- AAPL CALL trend_consensus target150_hold otm=0.000 duplicates=4 confidence=68.4% z=0.48 recent_expectancy=18.27% sized_total=6.2%
- AAPL CALL breakout_consensus target150_hold otm=0.000 duplicates=3 confidence=61.1% z=0.28 recent_expectancy=14.19% sized_total=3.2%

Accuracy-gated in-sample variants:
- AAPL CALL trend target150_hold trades=179 win_rate=41.3% expectancy=4.01% pf=1.08
- AAPL CALL trend target150_hold trades=179 win_rate=41.3% expectancy=4.01% pf=1.08
- AAPL CALL trend target150_hold trades=179 win_rate=41.3% expectancy=4.01% pf=1.08
- AAPL CALL trend_volume target150_hold trades=179 win_rate=41.3% expectancy=4.01% pf=1.08
- AAPL CALL trend_volume target150_hold trades=179 win_rate=41.3% expectancy=4.01% pf=1.08
- AAPL CALL trend_vwap target150_hold trades=179 win_rate=41.3% expectancy=4.01% pf=1.08
- AAPL CALL trend_consensus target150_hold trades=179 win_rate=41.3% expectancy=4.01% pf=1.08
- AAPL CALL trend_consensus target150_hold trades=179 win_rate=41.3% expectancy=4.01% pf=1.08
- AAPL CALL trend_vwap target150_hold trades=183 win_rate=41.0% expectancy=3.47% pf=1.07
- AAPL CALL trend_vwap target150_hold trades=178 win_rate=41.0% expectancy=3.19% pf=1.06
