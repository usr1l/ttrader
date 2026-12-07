# TTrader

TTrader is a local stock and options research workbench. Select a historical candle, record what the available data showed, and revisit the observation after a source publishes a correction. A separate trading workspace shows quotes, signals, options activity and model forecasts. Trade execution happens outside the app.

## Run locally

The backend uses FastAPI and SQLite. The frontend uses React, TypeScript and Vite. Install Python with virtual environment support and Node.js 22.12 or later. Market-data refreshes require internet access.

Start the API from the repository root in one terminal. The example configuration works for the local app. Set the optional provider credentials for the sources you use.

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp -n .env.example .env
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Start the frontend from the repository root in a second terminal. On an nvm installation, load `~/.nvm/nvm.sh` first.

```bash
cd frontend
npm ci
npm run dev
```

Open [the workspace](http://localhost:3000). Vite proxies requests under `/api` to the local backend. The API exposes [interactive documentation](http://localhost:8000/docs) and a [health endpoint](http://localhost:8000/health).

## First observation

1. In **Research**, select a ticker. **Track security** queues current capture and historical collection. **Collection** shows coverage, gaps and pending jobs. Collection continues while the backend runs.
2. Select a chart bar and save an observation. TTrader records the price, volume, factor inputs and source versions available for that entry. Notes and supporting attachments stay in the local journal.
3. Reopen the entry to compare the saved view with later corrections. Use **Inbox** to review automatically detected episodes and **Investigations** to pin findings for CSV or JSON export.

Switch to **Trading** for the ticker's quotes, chart, recent signals and strategy controls. The scanner includes VWAP cross, RSI divergence, moving average, volume surge with OBV, opening range breakout, volatility expansion and Donchian breakout with EMA confirmation. The API also exposes manual scans, backtests and calibration.

[Workspace guide](frontend/README.md) · [Research and scanner API examples](docs/research-workspace/API.md) · [Candidate factor roadmap](docs/factor-roadmap.md)

## Data and storage

By default, TTrader stores the database in `backend/ttrader.db` when started from the backend directory. `DATABASE_URL` and `HISTORY_DATA_DIR` select other locations. Local credentials belong in `backend/.env`. The API applies database migrations when it starts. [Configuration template](backend/.env.example)

Coverage depends on the provider and the instrument. FINRA short-sale volume measures reported transactions at covered facilities. SEC fails data reports outstanding balances on settlement dates. Free options snapshots often lack a reliable quote timestamp or open-interest reference date. The app records retrieval times, available revisions and gaps so an observation can be interpreted using the evidence available at the time. [Source coverage](docs/research-workspace/SOURCES.md)

## Historical studies

The GME study archives a predeclared protocol, walk-forward predictions, frozen model choices, simulated trades, and held-out comparisons. Its second round tests additional features and trading rules. The reports record the datasets, dates and validation methods used. [GME study](research/gme/README.md) · [Second-round findings](research/gme/round2/report/REPORT.md)

The same-day options study compares opening signals, contract selection, exits and sizing. The archived files contain simulated results. Large JSON reports use lossless gzip compression. To read them with a tool that expects JSON, run `gzip -dk path/to/report.json.gz` or stream one with `gzip -dc`. [Options study code](backend/app/research/zero_dte.py) · [Decision reports](backend/reports)

## Development checks

The test suite uses disposable storage. From the root, run the backend suite and the frontend checks in their respective environments.

```bash
(cd backend && .venv/bin/python -m pytest -q)
(cd frontend && npm run lint && npm run build)
```

The release guide also covers migrations, browser checks and replay with an isolated database. [Verification commands](docs/research-workspace/HANDOFF.md#verification)
