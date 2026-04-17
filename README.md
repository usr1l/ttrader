# TTrader

TTrader is a local-first personal trading workbench.

The goal is simple: help identify when a trade may be worth taking, estimate potential upside and downside, and improve that decision process over time through repeated scans, backtests, calibration, and trial-driven iteration.

This repo is for personal local use. It does not assume a hosted product, multi-user collaboration, SaaS workflows, public dashboards, or broker automation. The working model is a private analysis tool that runs on a local machine, stores its own data locally, and evolves as more factors, experiments, and review loops are added.

## Current Status

The repo is in foundation stage.

What currently exists in code:

- A FastAPI backend with:
  - quote, history, ticker search, and options-chain endpoints
  - a market scanner with scheduled and manual scan runs
  - four implemented signal strategies
  - weighted signal aggregation
  - simple position sizing based on confidence and backtest stats
  - SQLite persistence for signals, scan results, strategy config, cached history, backtest runs, and backtest trades
  - a websocket broadcast endpoint for scan events
- A React frontend with:
  - ticker search
  - quote display
  - candlestick chart
  - recent stored signal display for a selected ticker

What does not yet exist in a complete form:

- a full decision dashboard
- strategy configuration UI
- backtest UI
- aggregated signal UI
- experiment tracking UI
- trade journal
- alerting layer
- broker integration
- meaningful automated test coverage

The current code already supports a useful backend foundation. The frontend still exposes only a small slice of it.

## Product Direction

This project is being shaped as a personal trading analysis app for:

- identifying possible trade setups
- estimating trade potential based on multiple factors
- combining short-term and long-term context
- comparing strategy output across repeated runs
- adjusting weights, thresholds, and logic based on evidence from scans and backtests
- keeping the whole workflow local and under direct user control

The intended end state is a practical research and decision tool, not a social product and not a generic market viewer.

## Working Principles

- Local-first. Data and decisions stay on the machine unless a market-data provider requires network access.
- Personal use. The app serves one operator and does not need account systems, tenant boundaries, or public sharing features.
- Evidence over narrative. Strategies, weights, and factor combinations should be evaluated through scans, backtests, and trial runs.
- Layered signal construction. Short-term signals should eventually sit inside broader context such as regime, longer trend, volatility state, and relative strength.
- Iteration over premature architecture. The codebase should keep room for trial-and-error without turning into a pile of one-off scripts.

## What The App Can Do Today

### Market Data

The backend currently uses `yfinance` as its default provider.

It can fetch:

- ticker search results by direct symbol lookup
- latest quote data
- OHLCV history for a ticker and interval
- option expirations
- option chains for a selected expiration

Notes:

- ticker search is minimal and symbol-oriented; it is not a rich discovery engine
- stock details are placeholder-level right now
- options data is available through the API, but the active strategies do not yet use it

### Scanner

The backend scanner can:

- load tickers from the `watchlist` table if populated
- otherwise fall back to a default set:
  - `SPY`
  - `QQQ`
  - `AAPL`
  - `TSLA`
  - `NVDA`
  - `MSFT`
  - `AMZN`
- fetch a quote for each ticker
- mark likely movers when price gap or activity is large enough to survive the current gate
- pull one month of `15m` history
- run each registered strategy against that history
- persist each generated signal
- aggregate same-direction signals with strategy weights
- estimate position sizing and estimated success rate
- persist scan results
- broadcast scan completion over websocket

There are two scan paths:

- manual scan via API
- scheduled scan via APScheduler when the backend process is running

Default scheduled behavior:

- premarket scan at `7:00 AM` America/New_York on weekdays
- intraday scan every 15 minutes during market hours, with an additional market-window guard from `9:30 AM` to `4:00 PM` America/New_York

### Strategies

Four strategies are currently implemented:

1. `vwap_cross`
   - short-term
   - detects price crossing VWAP with basic confirmation
2. `rsi_divergence`
   - short-term
   - uses oversold and overbought RSI reversal logic
3. `moving_average`
   - long-term
   - uses EMA 9, EMA 21, and SMA 50 alignment
4. `volume_surge`
   - short-term
   - looks for a large volume spike and directional candle confirmation

These strategies are a starting point. They form an initial signal library, not a finished model.

### Aggregation And Position Sizing

The scanner currently:

- groups generated signals by direction
- selects the direction with the strongest weighted confidence
- produces an aggregated recommendation such as `BUY`, `STRONG_BUY`, `SELL`, or `STRONG_SELL`
- estimates success percentage from confidence plus backtest win-rate fallback data
- computes recommended share count using fixed-risk and capped Kelly-style logic

This is useful as an initial scoring layer. It is still simple. It does not yet model regime shifts, correlation, market breadth, macro context, or execution quality.

### Backtesting

The backend can already run backtests and persist their results.

Current backtest behavior:

- fetches or reuses cached history from the local SQLite-backed store
- replays bar-by-bar data
- opens a simulated position when a strategy produces a `LONG` or `SHORT` signal
- exits on target, stop, or timeout
- computes:
  - total trades
  - wins and losses
  - win rate
  - profit factor
  - average return
  - average win
  - average loss
  - max drawdown
  - Sharpe ratio
  - total return
- stores both run-level metrics and trade-level records

The backend also supports:

- running one strategy on one ticker
- running all enabled strategies across multiple tickers
- calibrating strategy weights from backtest results

### Frontend

The frontend currently exposes one page:

- watchlist entry and removal
- manual scan trigger
- latest scan summary with movers and top ideas
- ticker search
- quote card
- price chart
- recent signal badges for the selected ticker

The frontend polls the backend on intervals, but it does not yet consume the websocket stream. The frontend also does not yet expose scanner execution, strategy editing, options inspection, backtest views, or aggregated recommendations.

## What The Repo Looks Like Right Now

### Backend

Important backend areas:

- `backend/app/main.py`
  - app startup
  - table creation
  - scheduler startup and shutdown
- `backend/app/api/routes/`
  - REST and websocket endpoints
- `backend/app/core/`
  - scanner
  - aggregation
  - position sizing
- `backend/app/strategies/`
  - current strategy implementations
- `backend/app/backtesting/`
  - backtest engine
- `backend/app/data/`
  - data provider
  - in-memory TTL caches
  - SQLite-backed history store
- `backend/app/models/`
  - SQLAlchemy models
  - Pydantic schemas

Current persisted entities include:

- `watchlist`
- `price_history`
- `signals`
- `strategy_config`
- `scan_results`
- `backtest_runs`
- `backtest_trades`

### Frontend

Important frontend areas:

- `frontend/src/pages/StockViewer.tsx`
  - current main page
- `frontend/src/components/StockSearch.tsx`
  - symbol input and selection
- `frontend/src/components/QuoteCard.tsx`
  - current quote display
- `frontend/src/components/Chart.tsx`
  - candlestick chart
- `frontend/src/components/SignalBadge.tsx`
  - recent signal view
- `frontend/src/hooks/useStockData.ts`
  - React Query data hooks
- `frontend/src/services/api.ts`
  - API client for currently exposed frontend features

### Data Flow Today

The current data flow is:

1. frontend requests quote, history, and stored signals for a ticker
2. backend fetches live market data from `yfinance` when needed
3. backend caches recent quote and history responses in memory
4. backend can persist OHLCV history into SQLite through the history store
5. scanner and backtester reuse stored history when available
6. scanner persists signals and scan results
7. backtester persists backtest runs and trades
8. frontend polls for the latest quote, history, and signal data

## Current Gaps

These are the main gaps between the current repo and the intended personal trading app:

- No end-to-end signal review workflow in the UI.
- No strategy configuration screen yet.
- No backtest screen yet.
- No way in the UI to compare scan snapshots over time.
- No way in the UI to run, inspect, or compare backtests.
- No experiment ledger for tracking factor changes, parameter changes, or trial outcomes over time.
- No trade review or journal layer.
- No portfolio state or paper-trading state.
- No factor engine beyond the currently hardcoded strategies and their weights.
- No regime layer that changes how factors are interpreted.
- No alerting for newly generated signals.
- No broker or order execution integration, which is acceptable for the current local-first personal-use phase.
- Search quality is limited because the provider path is symbol-based.
- Option chains are fetchable but not integrated into signal generation.
- Stock details are placeholders.
- Websocket support exists in the backend, but the frontend does not subscribe to it.
- Test coverage is effectively absent.

## Local Setup

This project is intended to run locally.

### Prerequisites

- Python 3
- Node.js with `nvm`
- Internet access for market data from `yfinance`

### Backend Setup

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
uvicorn app.main:app --reload
```

Backend URLs:

- API base: `http://localhost:8000/api`
- docs: `http://localhost:8000/docs`
- health: `http://localhost:8000/health`

### Frontend Setup

```bash
cd frontend
source ~/.nvm/nvm.sh
npm install
npm run dev
```

Frontend URL:

- `http://localhost:5173`

### Environment Variables

The backend currently supports:

```env
APP_NAME=TTrader API
ENV=dev
DEBUG=true
API_PREFIX=/api
CORS_ORIGINS=http://localhost:5173
DATABASE_URL=sqlite:///./ttrader.db
DEFAULT_DATA_PROVIDER=yfinance
SCANNER_PREMARKET_CRON=0 7 * * 1-5
SCANNER_INTRADAY_CRON=*/15 9-16 * * 1-5
MARKET_TIMEZONE=America/New_York
```

## How To Use The Current Build

### 1. Start The Backend

Run the FastAPI server from `backend/`.

This gives you:

- live quote and history endpoints
- options endpoints
- signal history endpoints
- strategy config endpoints
- scanner endpoints
- backtest endpoints
- scheduler startup

### 2. Start The Frontend

Run the Vite app from `frontend/`.

The current screen lets you:

- type or select a ticker
- view the latest quote
- switch chart intervals
- see recent stored signals for that ticker

### 3. Run A Manual Scan

Use the API docs or `curl`.

```bash
curl -X POST http://localhost:8000/api/scanner/run
```

This will:

- run the scanner over the watchlist or default tickers
- create signals
- create a scan result record
- broadcast a websocket event

### 4. Inspect Signals

```bash
curl http://localhost:8000/api/signals
curl http://localhost:8000/api/signals/SPY
```

### 5. Inspect Strategy Config

```bash
curl http://localhost:8000/api/strategies
```

Update a strategy:

```bash
curl -X PUT http://localhost:8000/api/strategies/vwap_cross \
  -H "Content-Type: application/json" \
  -d '{"weight":1.2,"enabled":true,"parameters":{}}'
```

### 6. Manage The Watchlist

```bash
curl http://localhost:8000/api/watchlist
```

Add or reactivate a symbol:

```bash
curl -X POST http://localhost:8000/api/watchlist \
  -H "Content-Type: application/json" \
  -d '{"ticker":"MSFT","name":"Platform trend","active":true}'
```

Soft-remove a symbol:

```bash
curl -X DELETE http://localhost:8000/api/watchlist/1
```

### 7. Run A Backtest

```bash
curl -X POST http://localhost:8000/api/backtest/run \
  -H "Content-Type: application/json" \
  -d '{"strategy_name":"moving_average","ticker":"SPY","period":"6mo","interval":"1d"}'
```

Run all enabled strategies:

```bash
curl -X POST http://localhost:8000/api/backtest/run-all \
  -H "Content-Type: application/json" \
  -d '{"tickers":["SPY","QQQ","AAPL"],"period":"6mo","interval":"1d"}'
```

List results:

```bash
curl "http://localhost:8000/api/backtest/results?limit=20"
```

Inspect trade records for a run:

```bash
curl http://localhost:8000/api/backtest/results/1/trades
```

Calibrate weights:

```bash
curl -X POST http://localhost:8000/api/backtest/calibrate \
  -H "Content-Type: application/json" \
  -d '{"tickers":["SPY","QQQ","AAPL"],"period":"6mo","interval":"1d"}'
```

### 8. Explore Options Data

```bash
curl http://localhost:8000/api/options/SPY/expirations
curl "http://localhost:8000/api/options/SPY/chain?expiration=2026-06-19"
```

## Development Reality Check

The repo contains useful infrastructure already. It also contains some obvious placeholders and unfinished surfaces.

Current reality:

- the root README used to describe only a minimal foundation
- the frontend README is still the default Vite template
- the frontend UI still exposes only a fraction of backend capability
- watchlist CRUD now exists and the frontend has a basic control rail for it
- the backend websocket exists, but the frontend does not use it
- backtesting exists, but there is no visual analysis layer for it
- strategy parameters can be stored, but current strategies do not yet consume parameter payloads in a meaningful configurable way
- the app is usable for local experimentation, but it is not yet a complete decision platform

## Recommended Near-Term Buildout

These steps would move the repo from foundation to practical daily-use tool.

### Phase 1: Expose Existing Backend Capability In The Frontend

- add a scanner control panel
- add scan-results history view
- add aggregated recommendation view
- add strategy configuration screen
- add backtest run screen
- add backtest result comparison screen
- add options-chain inspection panel
- add websocket consumption for live scan updates

This phase is partly underway. The immediate milestone now has a basic watchlist rail, manual scan trigger, latest scan summary, and simplified market workspace. The remaining work is mostly about exposing the rest of the backend already in place.

### Phase 2: Add Watchlist And Review Workflow

- expand watchlist editing with metadata, ordering, and reactivation controls
- allow scan targets to be chosen from the UI
- add signal review states such as reviewed, ignored, taken, or rejected
- add notes attached to signals and backtest runs

This phase turns raw output into a usable workflow.

### Phase 3: Build A Real Factor Engine

The current strategy set is a seed. A fuller factor engine could combine:

- short-term momentum
- longer-term trend alignment
- relative strength versus index
- volatility compression and expansion
- ATR-based movement context
- support and resistance proximity
- gap behavior
- volume profile and abnormal participation
- market regime filters
- higher-timeframe agreement
- sector alignment
- options-derived sentiment or structure
- event filters such as earnings or high-risk dates

Each factor should eventually have:

- a clearly defined input set
- a scoring function
- configurable thresholds
- historical evaluation
- contribution visibility inside the final recommendation

### Phase 4: Experiment And Trial Infrastructure

This project will likely live or die on iteration quality.

A practical experiment layer should eventually track:

- factor set version
- strategy version
- parameter set
- ticker universe
- interval and period
- run timestamp
- resulting performance metrics
- notes on why a change was made
- whether a change improved or degraded results

This can start as a simple local experiment log in SQLite or Markdown and grow later if needed.

### Phase 5: Decision Support Layer

The final local app likely needs a more opinionated decision surface:

- top setups today
- strongest short-term opportunities
- strongest longer-term setups
- factor agreement score
- confidence score
- expected reward-to-risk
- suggested sizing
- reasons for the signal
- reasons to avoid the trade
- recent backtest context
- related option chain context if used

This is where the app stops being a collection of endpoints and becomes a real personal tool.

## Future Factor Families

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
- unusual options activity, if a richer provider is added later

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

## Known Limitations

- Data quality depends on `yfinance`.
- The current search path is limited.
- Current strategies are simple and hand-tuned.
- Stored strategy parameters are not yet a mature parameterization system.
- Aggregation logic is basic.
- Position sizing is simplistic.
- No transaction costs or slippage modeling are present in backtests.
- No portfolio-level exposure logic exists.
- No local desktop packaging exists yet.
- No automated tests currently protect behavior.

## Suggested Immediate Next Steps

If the goal is to turn this into a strong personal daily-use trading app, the most efficient next steps are:

1. Build a frontend screen for scanner results and aggregated signals.
2. Build a frontend screen for backtest runs and trade inspection.
3. Expand watchlist management with richer editing and scan-target controls.
4. Add an experiment log for strategy and factor changes.
5. Expand the factor library and start combining factors explicitly instead of relying only on isolated strategies.
6. Add local alerting for newly generated high-confidence setups.
7. Add a review and journal loop so observed trade quality can feed back into tuning.

## Summary

This repo already contains a credible backend base for a local personal trading-analysis app.

It can fetch market data, run scans, generate signals, backtest strategies, calibrate weights, and persist results locally. The frontend currently exposes only quote, chart, search, and signal history. The next stage is to turn the existing backend capability into a usable local decision workflow, then expand factor coverage and experiment discipline until the app becomes a reliable personal trading tool.
