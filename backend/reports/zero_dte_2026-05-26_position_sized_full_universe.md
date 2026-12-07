# 0DTE Decision Summary

- Source: reports/zero_dte_2026-05-26_position_sized_full_universe.json
- Generated: 2026-05-22T10:51:36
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
- Active directional variants: 25340
- Positive expectancy variants: 119
- Accuracy-gated variants: 17
- Recent-robust variants: 13
- Unique recent-robust setups: 4
- Position-sized robust setups: 3
- Intraday open-window variants: 6831
- Intraday positive variants: 27
- Intraday position-sized variants: 24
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
- SHOP NO_TRADE trades=201 win_rate=34.3% expectancy=-4.49% pf=0.92 selected=none
- MU CALL trades=440 win_rate=35.5% expectancy=-5.04% pf=0.91 selected=prior-close-open-0dte-composite-th0.30-otm0.000-exittarget150_hold
- MSFT NO_TRADE trades=142 win_rate=32.4% expectancy=-5.32% pf=0.91 selected=none
- AMD PUT trades=315 win_rate=31.4% expectancy=-5.71% pf=0.90 selected=prior-close-open-0dte-reversal_volume-th0.20-otm0.000-exitclose
- PLTR NO_TRADE trades=361 win_rate=37.1% expectancy=-5.77% pf=0.90 selected=none
- AMZN PUT trades=314 win_rate=37.3% expectancy=-6.60% pf=0.88 selected=prior-close-open-0dte-rsi_reversal-th0.15-otm0.000-exittarget150_hold

Walk-forward rejection diagnostics:
- evaluated=63532 active=25340 passed=29 no_active=38192 insufficient_trades=28 negative_expectancy=24919 low_pf=133 low_win_rate=231
- PLTR PUT low_train_win_rate prior-close-open-0dte-volatility-th0.35-otm0.000-exitclose train_trades=204 train_win_rate=34.3% train_expectancy=19.27% train_pf=1.33
- PLTR PUT low_train_win_rate prior-close-open-0dte-volatility_breakout-th0.15-otm0.000-exitclose train_trades=269 train_win_rate=34.9% train_expectancy=17.27% train_pf=1.31
- PLTR PUT low_train_win_rate prior-close-open-0dte-volatility_breakout-th0.20-otm0.000-exitclose train_trades=214 train_win_rate=35.5% train_expectancy=17.01% train_pf=1.30
- QQQ PUT low_train_win_rate prior-close-open-0dte-rsi_reversal-th0.25-otm0.000-exitclose train_trades=188 train_win_rate=35.6% train_expectancy=16.36% train_pf=1.29
- QQQ PUT low_train_win_rate prior-close-open-0dte-rsi_reversal-th0.15-otm0.000-exitclose train_trades=237 train_win_rate=34.2% train_expectancy=14.94% train_pf=1.26
- INTC CALL low_train_win_rate prior-close-open-0dte-volatility_breakout-th0.20-otm0.000-exitclose train_trades=240 train_win_rate=34.6% train_expectancy=14.88% train_pf=1.26
- QQQ PUT low_train_win_rate prior-close-open-0dte-reversal_volume-th0.10-otm0.000-exitclose train_trades=245 train_win_rate=34.3% train_expectancy=14.61% train_pf=1.26
- PLTR PUT low_train_win_rate prior-close-open-0dte-volatility-th0.30-otm0.000-exitclose train_trades=236 train_win_rate=32.2% train_expectancy=14.60% train_pf=1.25

Intraday open-window variants:
- TSLA CALL opening_range window=120m trades=31 win_rate=45.2% expectancy=32.60% pf=1.68
- TSLA CALL opening_range window=120m trades=36 win_rate=44.4% expectancy=28.82% pf=1.58
- TSLA CALL opening_range window=120m trades=29 win_rate=44.8% expectancy=28.64% pf=1.57
- TSLA CALL opening_range window=120m trades=40 win_rate=42.5% expectancy=23.46% pf=1.46
- AVGO CALL volatility window=120m trades=26 win_rate=38.5% expectancy=17.90% pf=1.36
- TSLA CALL opening_range window=120m trades=46 win_rate=41.3% expectancy=17.53% pf=1.36
- TSLA CALL volatility window=120m trades=57 win_rate=38.6% expectancy=12.18% pf=1.23
- TSLA CALL volatility window=120m trades=55 win_rate=38.2% expectancy=12.15% pf=1.23
- PLTR PUT reversal_volume window=60m trades=20 win_rate=45.0% expectancy=7.01% pf=1.17
- MU CALL trend_vwap window=30m trades=25 win_rate=40.0% expectancy=5.75% pf=1.10

Contract audit by ticker:
- AAPL FAIL reason=no_walk_forward_edge model_edge=False expiration=2026-05-26 viable_quotes=0
- DIA FAIL reason=no_walk_forward_edge model_edge=False expiration=none viable_quotes=0
- AMD FAIL reason=no_walk_forward_edge model_edge=False expiration=none viable_quotes=0
- MU FAIL reason=no_walk_forward_edge model_edge=False expiration=none viable_quotes=0
- INTC FAIL reason=no_walk_forward_edge model_edge=False expiration=none viable_quotes=0
- SMCI FAIL reason=no_walk_forward_edge model_edge=False expiration=none viable_quotes=0
- QQQ FAIL reason=no_walk_forward_edge model_edge=False expiration=2026-05-26 viable_quotes=0
- AVGO FAIL reason=no_walk_forward_edge model_edge=False expiration=2026-05-26 viable_quotes=0
- PLTR FAIL reason=no_walk_forward_edge model_edge=False expiration=none viable_quotes=0
- GOOGL FAIL reason=no_walk_forward_edge model_edge=False expiration=2026-05-26 viable_quotes=0
- AMZN FAIL reason=no_walk_forward_edge model_edge=False expiration=2026-05-26 viable_quotes=0
- TSLA FAIL reason=no_walk_forward_edge model_edge=False expiration=2026-05-26 viable_quotes=0

Most useful in-sample variants:
- TSLA CALL volatility_breakout close trades=319 win_rate=35.7% expectancy=20.84% pf=1.36
- TSLA CALL volatility_breakout close trades=402 win_rate=33.8% expectancy=11.67% pf=1.20
- TSLA CALL volatility_breakout close trades=319 win_rate=32.3% expectancy=10.21% pf=1.17
- AMD CALL composite close trades=399 win_rate=34.6% expectancy=9.85% pf=1.17
- AMD CALL composite close trades=307 win_rate=35.5% expectancy=9.60% pf=1.17
- AVGO CALL volatility close trades=324 win_rate=33.0% expectancy=8.87% pf=1.15
- AMD CALL volatility_breakout close trades=250 win_rate=33.2% expectancy=8.80% pf=1.16
- COIN CALL volatility close trades=432 win_rate=33.3% expectancy=7.55% pf=1.13
- AMD CALL volatility close trades=499 win_rate=32.9% expectancy=7.42% pf=1.12
- PLTR PUT volatility close trades=556 win_rate=34.5% expectancy=6.91% pf=1.12

Indicator family aggregate:
- gap_reversion variants=5796 positive=273 accurate=110 recent_robust=67 avg_expectancy=-38.78% avg_recent_expectancy=-39.97% avg_win_rate=18.6% avg_pf=0.33
- gap_continuation variants=5796 positive=180 accurate=69 recent_robust=38 avg_expectancy=-40.44% avg_recent_expectancy=-40.36% avg_win_rate=18.2% avg_pf=0.31
- trend_volume variants=5796 positive=97 accurate=44 recent_robust=17 avg_expectancy=-41.97% avg_recent_expectancy=-44.59% avg_win_rate=17.5% avg_pf=0.29
- trend variants=5796 positive=58 accurate=25 recent_robust=10 avg_expectancy=-42.45% avg_recent_expectancy=-44.59% avg_win_rate=17.3% avg_pf=0.28
- volume_obv variants=2352 positive=154 accurate=97 recent_robust=9 avg_expectancy=-37.94% avg_recent_expectancy=-29.30% avg_win_rate=19.2% avg_pf=0.35
- trend_vwap variants=5796 positive=79 accurate=24 recent_robust=6 avg_expectancy=-41.76% avg_recent_expectancy=-44.45% avg_win_rate=17.5% avg_pf=0.29
- rsi_reversal variants=5796 positive=80 accurate=17 recent_robust=4 avg_expectancy=-42.74% avg_recent_expectancy=-42.28% avg_win_rate=17.0% avg_pf=0.28
- volatility_breakout variants=5796 positive=89 accurate=13 recent_robust=3 avg_expectancy=-41.71% avg_recent_expectancy=-42.52% avg_win_rate=17.4% avg_pf=0.29
- reversal_volume variants=5460 positive=80 accurate=16 recent_robust=2 avg_expectancy=-43.10% avg_recent_expectancy=-42.61% avg_win_rate=16.8% avg_pf=0.28
- composite variants=5796 positive=70 accurate=13 recent_robust=2 avg_expectancy=-41.93% avg_recent_expectancy=-44.10% avg_win_rate=17.4% avg_pf=0.29

Exit profile aggregate:
- target150_hold variants=10152 positive=283 accurate=283 recent_robust=106 avg_expectancy=-31.14% avg_recent_expectancy=-32.98% avg_win_rate=28.3% avg_pf=0.56
- target100_hold variants=10152 positive=103 accurate=103 recent_robust=31 avg_expectancy=-33.77% avg_recent_expectancy=-35.57% avg_win_rate=31.8% avg_pf=0.50
- close variants=10152 positive=898 accurate=50 recent_robust=21 avg_expectancy=-27.12% avg_recent_expectancy=-28.99% avg_win_rate=24.5% avg_pf=0.64
- target50_hold variants=10152 positive=4 accurate=4 recent_robust=2 avg_expectancy=-39.22% avg_recent_expectancy=-40.72% avg_win_rate=38.2% avg_pf=0.36
- target50_stop50 variants=10152 positive=0 accurate=0 recent_robust=0 avg_expectancy=-50.00% avg_recent_expectancy=-49.72% avg_win_rate=0.0% avg_pf=0.00
- target100_stop50 variants=10152 positive=0 accurate=0 recent_robust=0 avg_expectancy=-50.00% avg_recent_expectancy=-49.72% avg_win_rate=0.0% avg_pf=0.00
- target150_stop60 variants=10152 positive=0 accurate=0 recent_robust=0 avg_expectancy=-60.00% avg_recent_expectancy=-59.67% avg_win_rate=0.0% avg_pf=0.00

Latest factor pressure:
- AAPL Donchian/EMA trend breakout LONG score=0.95 value=0.8407
- AAPL Opening range breakout LONG score=0.87 value=0.8716
- AMD Opening range breakout LONG score=0.81 value=0.806
- DIA Donchian/EMA trend breakout LONG score=0.78 value=0.2614
- SMCI Opening range breakout LONG score=0.77 value=0.7684
- AAPL RSI reversal/divergence SHORT score=-0.73 value=90.64
- DIA Opening range breakout LONG score=0.70 value=0.7046
- AAPL ATR/Bollinger volatility expansion LONG score=0.67 value=0.1724
- SHOP ATR/Bollinger volatility expansion LONG score=0.62 value=0.3724
- SPY Opening range breakout LONG score=0.60 value=0.6042
- QQQ Opening range breakout LONG score=0.59 value=0.5937
- AMZN ATR/Bollinger volatility expansion SHORT score=-0.59 value=0.0657

Recent-robust variants:
- AAPL CALL trend target150_hold trades=179 recent_trades=32 recent_win_rate=50.0% recent_expectancy=17.08% recent_pf=1.35
- AAPL CALL trend target150_hold trades=179 recent_trades=32 recent_win_rate=50.0% recent_expectancy=17.08% recent_pf=1.35
- AAPL CALL trend target150_hold trades=179 recent_trades=32 recent_win_rate=50.0% recent_expectancy=17.08% recent_pf=1.35
- AAPL CALL trend_volume target150_hold trades=179 recent_trades=32 recent_win_rate=50.0% recent_expectancy=17.08% recent_pf=1.35
- AAPL CALL trend_volume target150_hold trades=179 recent_trades=32 recent_win_rate=50.0% recent_expectancy=17.08% recent_pf=1.35
- AAPL CALL trend_vwap target150_hold trades=179 recent_trades=32 recent_win_rate=50.0% recent_expectancy=17.08% recent_pf=1.35
- AAPL CALL trend_vwap target150_hold trades=183 recent_trades=32 recent_win_rate=50.0% recent_expectancy=17.08% recent_pf=1.35
- AAPL CALL trend_vwap target150_hold trades=178 recent_trades=32 recent_win_rate=50.0% recent_expectancy=17.08% recent_pf=1.35
- AAPL CALL trend_volume target150_hold trades=181 recent_trades=32 recent_win_rate=50.0% recent_expectancy=17.08% recent_pf=1.35
- AAPL CALL trend_volume target150_hold trades=176 recent_trades=32 recent_win_rate=50.0% recent_expectancy=17.08% recent_pf=1.35

Consolidated robust setups:
- AAPL CALL trend target150_hold otm=0.000 duplicates=3 threshold=0.35 recent_trades=32 recent_win_rate=50.0% recent_expectancy=17.08% recent_pf=1.35
- AAPL CALL trend_volume target150_hold otm=0.000 duplicates=5 threshold=0.30 recent_trades=32 recent_win_rate=50.0% recent_expectancy=17.08% recent_pf=1.35
- AAPL CALL trend_vwap target150_hold otm=0.000 duplicates=4 threshold=0.40 recent_trades=32 recent_win_rate=50.0% recent_expectancy=17.08% recent_pf=1.35
- AMZN PUT rsi_reversal target150_hold otm=0.000 duplicates=1 threshold=0.05 recent_trades=124 recent_win_rate=40.3% recent_expectancy=0.74% recent_pf=1.01

Position-sized robust setups:
- AAPL CALL trend target150_hold otm=0.000 duplicates=3 threshold=0.35 recent_trades=32 recent_expectancy=17.08% sized_total=5.8% sized_max_dd=13.6%
- AAPL CALL trend_volume target150_hold otm=0.000 duplicates=4 threshold=0.30 recent_trades=32 recent_expectancy=17.08% sized_total=5.8% sized_max_dd=13.6%
- AAPL CALL trend_vwap target150_hold otm=0.000 duplicates=4 threshold=0.40 recent_trades=32 recent_expectancy=17.08% sized_total=5.8% sized_max_dd=13.6%

Accuracy-gated in-sample variants:
- AAPL CALL trend target150_hold trades=179 win_rate=41.3% expectancy=3.79% pf=1.08
- AAPL CALL trend target150_hold trades=179 win_rate=41.3% expectancy=3.79% pf=1.08
- AAPL CALL trend target150_hold trades=179 win_rate=41.3% expectancy=3.79% pf=1.08
- AAPL CALL trend_volume target150_hold trades=179 win_rate=41.3% expectancy=3.79% pf=1.08
- AAPL CALL trend_volume target150_hold trades=179 win_rate=41.3% expectancy=3.79% pf=1.08
- AAPL CALL trend_vwap target150_hold trades=179 win_rate=41.3% expectancy=3.79% pf=1.08
- AAPL CALL trend_vwap target150_hold trades=183 win_rate=41.0% expectancy=3.26% pf=1.06
- AAPL CALL trend_vwap target150_hold trades=178 win_rate=41.0% expectancy=2.97% pf=1.06
- AAPL CALL trend_volume target150_hold trades=181 win_rate=40.9% expectancy=2.65% pf=1.05
- TSLA CALL volatility_breakout target150_hold trades=319 win_rate=41.7% expectancy=2.08% pf=1.04
