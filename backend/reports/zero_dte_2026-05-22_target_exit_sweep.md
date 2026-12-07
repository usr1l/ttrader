# 0DTE Decision Summary

- Source: reports/zero_dte_2026-05-22_target_exit_sweep.json
- Generated: 2026-05-22T09:10:26
- Requested target date: 
- Target trade date: 
- Market open available: 
- Target expiration: 2026-05-22
- Calendar note: 

Decision: NO_TRADE

No walk-forward contract candidate with a valid live option quote cleared the gate.

Evidence counts:
- Tickers: 23
- Opening-bell variants: 46368
- Active directional variants: 13104
- Positive expectancy variants: 52
- Accuracy-gated variants: 5
- Valid contract candidates: 0

Top walk-forward results:
- BA NO_TRADE trades=0 win_rate=0.0% expectancy=0.00% pf=0.00 selected=none
- UBER NO_TRADE trades=0 win_rate=0.0% expectancy=0.00% pf=0.00 selected=none
- SHOP NO_TRADE trades=0 win_rate=0.0% expectancy=0.00% pf=0.00 selected=none
- QQQ NO_TRADE trades=79 win_rate=29.1% expectancy=-1.78% pf=0.97 selected=none
- AMD CALL trades=304 win_rate=32.2% expectancy=-3.17% pf=0.95 selected=prior-close-open-0dte-composite-th0.30-otm0.000-exittarget150_hold
- AMZN PUT trades=295 win_rate=38.3% expectancy=-4.23% pf=0.92 selected=prior-close-open-0dte-rsi_reversal-th0.15-otm0.000-exittarget150_hold
- TSLA NO_TRADE trades=149 win_rate=34.9% expectancy=-4.52% pf=0.92 selected=none
- MU NO_TRADE trades=432 win_rate=35.2% expectancy=-5.01% pf=0.91 selected=none
- PLTR NO_TRADE trades=296 win_rate=37.8% expectancy=-6.02% pf=0.89 selected=none
- MSFT NO_TRADE trades=111 win_rate=32.4% expectancy=-7.95% pf=0.86 selected=none

Most useful in-sample variants:
- AMD CALL composite close trades=398 win_rate=34.7% expectancy=10.12% pf=1.18
- COIN CALL volatility close trades=431 win_rate=33.4% expectancy=7.80% pf=1.14
- AMD PUT volatility close trades=498 win_rate=32.9% expectancy=7.61% pf=1.13
- PLTR PUT volatility close trades=555 win_rate=34.4% expectancy=6.71% pf=1.12
- AMD PUT volatility close trades=595 win_rate=33.3% expectancy=6.02% pf=1.10
- COIN CALL volatility close trades=509 win_rate=33.4% expectancy=5.52% pf=1.10
- AAPL CALL trend close trades=178 win_rate=32.6% expectancy=5.03% pf=1.09
- AAPL CALL trend close trades=178 win_rate=32.6% expectancy=5.03% pf=1.09
- AMD PUT volatility close trades=698 win_rate=33.0% expectancy=4.62% pf=1.08
- AVGO CALL volatility close trades=515 win_rate=32.4% expectancy=4.34% pf=1.07

Accuracy-gated in-sample variants:
- AAPL CALL trend target150_hold trades=178 win_rate=41.0% expectancy=3.19% pf=1.06
- AAPL CALL trend target150_hold trades=178 win_rate=41.0% expectancy=3.19% pf=1.06
- AMZN PUT rsi_reversal target150_hold trades=558 win_rate=42.7% expectancy=2.07% pf=1.04
- AMZN PUT rsi_reversal target150_hold trades=510 win_rate=42.2% expectancy=1.15% pf=1.02
- AMZN PUT rsi_reversal target150_hold trades=605 win_rate=42.0% expectancy=0.56% pf=1.01
