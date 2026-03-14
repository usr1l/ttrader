# TTrader Foundation

Local-first foundation for a stock + options signal platform:

- FastAPI backend with strategy framework, weighted aggregator, scanner, and scheduled jobs
- SQLite persistence for strategy config, signals, and scan results
- React + TypeScript stock viewer with TradingView Lightweight Charts

## Backend

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
uvicorn app.main:app --reload
```

Backend docs: `http://localhost:8000/docs`

## Frontend

```bash
cd frontend
npm install
npm run dev
```

Frontend URL: `http://localhost:5173`

## Key Endpoints

- `GET /api/stocks/search?q=SPY`
- `GET /api/stocks/{ticker}/quote`
- `GET /api/stocks/{ticker}/history?period=1mo&interval=15m`
- `GET /api/options/{ticker}/expirations`
- `GET /api/options/{ticker}/chain?expiration=YYYY-MM-DD`
- `GET /api/signals`
- `GET /api/signals/{ticker}`
- `GET /api/strategies`
- `PUT /api/strategies/{name}`
- `POST /api/scanner/run`
- `GET /api/scanner/results`
- `WS /api/ws/signals`
