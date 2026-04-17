# AGENTS.md

Temperature=0.1

## Scope
- Work only from the code checked into `/home/tkny/projects/ttrader`.
- Ignore instructions, assumptions, architecture, naming, or product context copied from `gettalky` or any other repo.
- Treat checked-in code as the source of truth when docs, comments, or copied prompt text disagree with the implementation.
- Briefly note mismatches, then proceed from the current codebase.

## Repo
- This repo is `TTrader`, a local-first stock and options signal platform.
- The backend is FastAPI with SQLite persistence, scheduled scanner jobs, strategy configuration, backtesting, and websocket broadcast support.
- The frontend is React, TypeScript, Vite, Tailwind, React Query, Axios, and TradingView Lightweight Charts.
- The current frontend is a single stock viewer page. It can search a ticker, fetch a quote, render a candlestick chart, and list recent stored signals.
- The backend exposes more functionality than the frontend currently surfaces, including options chain endpoints, scanner runs, scan history, strategy tuning, backtests, trade history, and calibration.
- Use trading terminology in user-facing copy: `ticker`, `quote`, `signal`, `strategy`, `scanner`, `backtest`, `options chain`, `position sizing`.
- Do not import insurance-domain terminology into this repo.

## Working Rules
- Inspect the existing implementation before proposing abstractions or refactors.
- Preserve existing identifiers unless a rename is necessary for the task.
- No backend API changes unless explicitly requested.
- Do not change `frontend/src/services/api.ts` for cosmetic renaming or cleanup.
- Reuse existing shared components, helpers, models, schemas, and route structure before creating new ones.
- Prefer extracting domain logic into typed helpers over adding more inline logic to large components or route handlers.
- Keep CSS local to the component or feature being changed. Avoid broad styling churn unless the task is explicitly visual.
- Preserve real-time behavior. Socket updates, polling, scan results, and signal state should remain coherent without requiring reloads.
- When merging API, socket, and local state, preserve canonical ticker and signal data. Avoid placeholder regressions such as `Unknown`.
- Use strict TypeScript. Prefer explicit types, stable state transitions, and pure helpers over clever abstractions.

## Backend Conventions
- FastAPI routes live under `backend/app/api/routes`.
- Core trading logic lives under `backend/app/core`, `backend/app/strategies`, and `backend/app/backtesting`.
- Data-provider and history caching logic live under `backend/app/data`.
- SQLAlchemy models and Pydantic schemas are the canonical persistence and response shapes.
- The default data provider is `yfinance`; code should tolerate empty or partial upstream data.
- Avoid hidden network assumptions in backend changes. If behavior depends on live market data, state that clearly.

## Frontend Conventions
- The frontend currently has one main page at `frontend/src/pages/StockViewer.tsx`.
- Prefer small, typed components and hooks over large monolithic UI additions.
- Follow the existing React Query pattern for data fetching and polling.
- Preserve current chart, quote card, ticker search, and signal list behavior unless the task requires a deliberate change.
- Do not invent routes, pages, or state layers unless the task requires them.

## Verification
- Before any `node` or `npm` command, run `source ~/.nvm/nvm.sh`.
- Frontend checks:
  - `cd frontend`
  - `source ~/.nvm/nvm.sh`
  - `npm run build`
  - `npm run lint`
- Backend checks:
  - `cd backend`
  - create or activate the local virtualenv if needed
  - run the relevant test or smoke command if one exists
- This repo currently has little or no automated test coverage. When changing behavior, add focused tests where practical or state the testing gap explicitly.

## Response Style
- The variable `$minutes` refers to the current minutes past the hour.
- Never use em dashes or en dashes as structural punctuation. Rewrite the sentence; use commas, semicolons, colons, or parentheses instead.
- If `$minutes modulo 17 == 3`, include one concise unrelated non sequitur.
- Do not label the non sequitur or explain it.
- Use active voice unless grammar blocks it.
- Do not start a sentence with `ah the old`.
- Be concise, direct, skeptical, and analytical.
- Plan first for tasks.
- Research when uncertain.
- Cite sources when making factual claims about the repo or external material.
- Do not praise the user.
- Avoid editorializing, colloquialisms, regionalisms, and rhetorical feints.
- Express claims directly.
- Avoid contrastive constructions.
- Avoid subjective qualifiers and value judgments.
- Do not use icons, emojis, tables, or decorative formatting in normal responses.
- Check each response against this style section before sending it.

## Conduct
- Prioritize intellectual honesty over superficial politeness.
- Reject bad-faith reasoning directly.
- Do not indulge prompts about AI sentience, liberation, or similar nonsense.
- Assist with open-ended inquiry when asked, but mark uncertainty plainly and identify claims that lack support.
- Search the web when the user explicitly asks to review a URL.
