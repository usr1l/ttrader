# 0DTE Decision Summary

- Source: reports/zero_dte_2026-05-23_stability_tomorrow.json
- Generated: 2026-05-22T11:47:57
- Requested target date: 2026-05-23
- Target trade date: None
- Market open available: False
- Target expiration: None
- Calendar note: 2026-05-23 is a weekend; no regular U.S. equity market open exists for a 0DTE entry. The next regular session is 2026-05-26.

Decision: NO_TRADE

2026-05-23 is a weekend; no regular U.S. equity market open exists for a 0DTE entry. The next regular session is 2026-05-26.

Evidence counts:
- Tickers: 0
- Opening-bell variants: 0
- Active directional variants: 0
- Positive expectancy variants: 0
- Accuracy-gated variants: 0
- Recent-robust variants: 0
- Unique recent-robust setups: 0
- Position-sized robust setups: 0
- Stability-gated robust setups: 0
- Intraday open-window variants: 0
- Intraday positive variants: 0
- Intraday position-sized variants: 0
- Valid contract candidates: 0
- Shadow contract candidates: 0
- Rolling-training contract candidates: 0

Contract gate audit:
- Calendar: FAIL - 2026-05-23 is a weekend; no regular U.S. equity market open exists for a 0DTE entry. The next regular session is 2026-05-26.
- Walk-forward edge: FAIL - 0 ticker setup(s) cleared full walk-forward validation. 0 latest variant(s) passed the rolling training filter.
- Live 0DTE quote: FAIL - 0 setup(s) had a valid same-day option chain quote after spread and zero-quote filters.
- Final contract: FAIL - A contract requires all previous gates to pass.

Top walk-forward results:
- None

Walk-forward rejection diagnostics:
- evaluated=0 active=0 passed=0 no_active=0 insufficient_trades=0 negative_expectancy=0 low_pf=0 low_win_rate=0

Intraday open-window variants:
- None

Contract audit by ticker:
- None

Shadow contract audit:
- None

Latest rolling-training contract audit:
- None

Most useful in-sample variants:
- None

Indicator family aggregate:
- None

Exit profile aggregate:
- None

Latest factor pressure:
- None

Recent-robust variants:
- None

Consolidated robust setups:
- None

Position-sized robust setups:
- None

Stability-gated robust setups:
- None

Accuracy-gated in-sample variants:
- None
