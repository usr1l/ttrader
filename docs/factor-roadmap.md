# Candidate factor families

This section is intentionally expansive. It describes the kinds of input that can be added over time.

### Trend Factors

- moving-average alignment across multiple windows
- slope of key averages
- price relative to anchored VWAP
- higher highs and higher lows
- lower highs and lower lows
- trend persistence over rolling windows

### Momentum Factors

- RSI state and reversals
- MACD state
- rate of change
- momentum acceleration and deceleration
- breakout follow-through
- failed breakout behavior

### Volatility Factors

- ATR expansion
- ATR compression
- realized volatility regime
- intraday range expansion
- range contraction before breakout

### Participation Factors

- raw volume spike
- relative volume versus recent average
- opening drive participation
- time-of-day volume behavior
- abnormal turnover compared with normal session behavior

### Market Context Factors

- index trend state
- index momentum
- sector strength
- correlation to major benchmarks
- risk-on and risk-off regime
- broad market breadth

### Structure Factors

- support and resistance distance
- recent swing high and swing low context
- gap fill behavior
- consolidation quality
- breakout base depth
- retest quality

### Options Factors

- call and put skew
- open-interest concentrations
- near-expiration pin zones
- implied-volatility regime
- term structure
- unusual options activity from cached snapshots

### Risk Factors

- stop distance normalized by ATR
- expected reward-to-risk
- liquidity quality
- spread quality, if a data source supports it
- position-size stability
- historical drawdown profile by setup class

## Suggested System Evolution

A sensible long-run architecture could evolve toward these layers:

1. Market data layer
2. Feature extraction layer
3. Factor scoring layer
4. Multi-timeframe context layer
5. Aggregation and ranking layer
6. Backtest and trial layer
7. Decision support UI
8. Optional local alerting

That progression fits the current foundation and does not require a major rewrite if it is done carefully.
