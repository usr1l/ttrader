# 0DTE Decision Summary

- Source: reports/zero_dte_2026-05-26_next_session_probe.json
- Generated: 2026-05-22T09:18:39
- Requested target date: 2026-05-26
- Target trade date: 2026-05-26
- Market open available: True
- Target expiration: 2026-05-26
- Calendar note: 2026-05-26 is a regular U.S. equity session date in the local calendar.

Decision: NO_TRADE

No walk-forward contract candidate with a valid live option quote cleared the gate.

Evidence counts:
- Tickers: 5
- Opening-bell variants: 1680
- Active directional variants: 1120
- Positive expectancy variants: 7
- Accuracy-gated variants: 1
- Valid contract candidates: 0

Top walk-forward results:
- AMD CALL trades=225 win_rate=33.8% expectancy=7.37% pf=1.13 selected=prior-close-open-0dte-composite-th0.30-otm0.000-exittarget150_hold
- AMZN PUT trades=205 win_rate=40.5% expectancy=1.49% pf=1.03 selected=prior-close-open-0dte-rsi_reversal-th0.10-otm0.000-exittarget150_hold
- QQQ NO_TRADE trades=31 win_rate=29.0% expectancy=-2.38% pf=0.96 selected=none
- AAPL CALL trades=15 win_rate=26.7% expectancy=-34.55% pf=0.49 selected=prior-close-open-0dte-composite-th0.10-otm0.000-exittarget150_hold
- SPY NO_TRADE trades=5 win_rate=0.0% expectancy=-99.58% pf=0.00 selected=none

Most useful in-sample variants:
- AMD CALL composite close trades=398 win_rate=34.7% expectancy=10.12% pf=1.18
- AMD PUT volatility close trades=595 win_rate=33.3% expectancy=6.02% pf=1.10
- AMD PUT volatility close trades=780 win_rate=32.3% expectancy=2.62% pf=1.04
- AMZN PUT rsi_reversal close trades=558 win_rate=37.3% expectancy=2.56% pf=1.05
- AMZN PUT rsi_reversal target150_hold trades=558 win_rate=42.7% expectancy=2.07% pf=1.04
- AMD CALL composite close trades=962 win_rate=32.4% expectancy=1.11% pf=1.02
- AMD PUT volatility close trades=984 win_rate=32.2% expectancy=0.06% pf=1.00

Accuracy-gated in-sample variants:
- AMZN PUT rsi_reversal target150_hold trades=558 win_rate=42.7% expectancy=2.07% pf=1.04
