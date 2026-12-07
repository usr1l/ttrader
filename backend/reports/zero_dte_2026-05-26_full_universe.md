# 0DTE Decision Summary

- Source: reports/zero_dte_2026-05-26_full_universe.json
- Generated: 2026-05-22T09:29:25
- Requested target date: 2026-05-26
- Target trade date: 2026-05-26
- Market open available: True
- Target expiration: 2026-05-26
- Calendar note: 2026-05-26 is a regular U.S. equity session date in the local calendar.

Decision: NO_TRADE

No walk-forward contract candidate with a valid live option quote cleared the gate.

Evidence counts:
- Tickers: 23
- Opening-bell variants: 46368
- Active directional variants: 14588
- Positive expectancy variants: 54
- Accuracy-gated variants: 5
- Valid contract candidates: 0

Contract gate audit:
- Calendar: PASS - 2026-05-26 is a regular U.S. equity session date in the local calendar.
- Walk-forward edge: FAIL - 0 ticker setup(s) cleared trades, win rate, expectancy, and profit factor thresholds.
- Live 0DTE quote: FAIL - 0 setup(s) had a valid same-day option chain quote after spread and zero-quote filters.
- Final contract: FAIL - A contract requires all previous gates to pass.

Top walk-forward results:
- UBER NO_TRADE trades=260 win_rate=35.8% expectancy=1.75% pf=1.03 selected=none
- QQQ NO_TRADE trades=79 win_rate=29.1% expectancy=-1.78% pf=0.97 selected=none
- AMD CALL trades=304 win_rate=32.2% expectancy=-3.17% pf=0.95 selected=prior-close-open-0dte-composite-th0.30-otm0.000-exittarget150_hold
- AMZN PUT trades=295 win_rate=38.3% expectancy=-4.23% pf=0.92 selected=prior-close-open-0dte-rsi_reversal-th0.15-otm0.000-exittarget150_hold
- TSLA NO_TRADE trades=149 win_rate=34.9% expectancy=-4.52% pf=0.92 selected=none
- SHOP NO_TRADE trades=191 win_rate=34.0% expectancy=-4.94% pf=0.92 selected=none
- MU NO_TRADE trades=432 win_rate=35.2% expectancy=-5.01% pf=0.91 selected=none
- PLTR NO_TRADE trades=296 win_rate=37.8% expectancy=-6.02% pf=0.89 selected=none
- BA NO_TRADE trades=397 win_rate=33.5% expectancy=-6.88% pf=0.88 selected=none
- MSFT NO_TRADE trades=111 win_rate=32.4% expectancy=-7.95% pf=0.86 selected=none

Most useful in-sample variants:
- AMD CALL composite close trades=398 win_rate=34.7% expectancy=10.12% pf=1.18
- COIN CALL volatility close trades=431 win_rate=33.4% expectancy=7.79% pf=1.14
- AMD PUT volatility close trades=498 win_rate=32.9% expectancy=7.61% pf=1.13
- PLTR PUT volatility close trades=555 win_rate=34.4% expectancy=6.71% pf=1.12
- AMD PUT volatility close trades=595 win_rate=33.3% expectancy=6.02% pf=1.10
- COIN CALL volatility close trades=509 win_rate=33.4% expectancy=5.52% pf=1.10
- AAPL CALL trend close trades=178 win_rate=32.6% expectancy=5.03% pf=1.09
- AAPL CALL trend close trades=178 win_rate=32.6% expectancy=5.03% pf=1.09
- AMD PUT volatility close trades=698 win_rate=33.0% expectancy=4.62% pf=1.08
- AVGO CALL volatility close trades=515 win_rate=32.4% expectancy=4.34% pf=1.07

Indicator family aggregate:
- volume_obv variants=2352 positive=154 accurate=97 avg_expectancy=-37.94% avg_win_rate=19.2% avg_pf=0.35
- gap_reversion variants=5152 positive=204 accurate=72 avg_expectancy=-39.33% avg_win_rate=18.4% avg_pf=0.32
- gap_continuation variants=5152 positive=131 accurate=44 avg_expectancy=-40.83% avg_win_rate=18.0% avg_pf=0.30
- trend variants=5152 positive=39 accurate=17 avg_expectancy=-42.61% avg_win_rate=17.2% avg_pf=0.28
- rsi_reversal variants=5152 positive=64 accurate=13 avg_expectancy=-42.66% avg_win_rate=17.1% avg_pf=0.28
- composite variants=5152 positive=52 accurate=7 avg_expectancy=-42.01% avg_win_rate=17.4% avg_pf=0.29
- vwap variants=4844 positive=36 accurate=4 avg_expectancy=-41.33% avg_win_rate=17.7% avg_pf=0.29
- volatility variants=5152 positive=46 accurate=2 avg_expectancy=-42.40% avg_win_rate=17.2% avg_pf=0.28
- opening_range variants=5152 positive=17 accurate=0 avg_expectancy=-42.79% avg_win_rate=17.1% avg_pf=0.28

Exit profile aggregate:
- target150_hold variants=6180 positive=156 accurate=156 avg_expectancy=-31.01% avg_win_rate=28.3% avg_pf=0.56
- target100_hold variants=6180 positive=63 accurate=63 avg_expectancy=-33.69% avg_win_rate=31.9% avg_pf=0.50
- close variants=6180 positive=521 accurate=34 avg_expectancy=-26.87% avg_win_rate=24.6% avg_pf=0.64
- target50_hold variants=6180 positive=3 accurate=3 avg_expectancy=-39.21% avg_win_rate=38.2% avg_pf=0.36
- target50_stop50 variants=6180 positive=0 accurate=0 avg_expectancy=-50.00% avg_win_rate=0.0% avg_pf=0.00
- target100_stop50 variants=6180 positive=0 accurate=0 avg_expectancy=-50.00% avg_win_rate=0.0% avg_pf=0.00
- target150_stop60 variants=6180 positive=0 accurate=0 avg_expectancy=-60.00% avg_win_rate=0.0% avg_pf=0.00

Latest factor pressure:
- AAPL Donchian/EMA trend breakout LONG score=0.94 value=0.8116
- DIA Donchian/EMA trend breakout LONG score=0.77 value=0.2475
- AAPL Opening range breakout LONG score=0.72 value=0.7159
- SHOP ATR/Bollinger volatility expansion LONG score=0.70 value=0.3879
- AAPL ATR/Bollinger volatility expansion LONG score=0.66 value=0.1696
- MU ATR/Bollinger volatility expansion SHORT score=-0.64 value=0.6451
- DIA Opening range breakout LONG score=0.60 value=0.5982
- AMZN ATR/Bollinger volatility expansion SHORT score=-0.59 value=0.06638
- AVGO ATR/Bollinger volatility expansion LONG score=0.58 value=0.08256
- DIA ATR/Bollinger volatility expansion SHORT score=-0.56 value=0.02954
- NFLX ATR/Bollinger volatility expansion SHORT score=-0.56 value=0.1002
- MSFT ATR/Bollinger volatility expansion SHORT score=-0.52 value=0.06345

Accuracy-gated in-sample variants:
- AAPL CALL trend target150_hold trades=178 win_rate=41.0% expectancy=3.19% pf=1.06
- AAPL CALL trend target150_hold trades=178 win_rate=41.0% expectancy=3.19% pf=1.06
- AMZN PUT rsi_reversal target150_hold trades=558 win_rate=42.7% expectancy=2.07% pf=1.04
- AMZN PUT rsi_reversal target150_hold trades=510 win_rate=42.2% expectancy=1.15% pf=1.02
- AMZN PUT rsi_reversal target150_hold trades=605 win_rate=42.0% expectancy=0.56% pf=1.01
