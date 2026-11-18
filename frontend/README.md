# TTrader Frontend

The frontend is a React, TypeScript, Vite, Tailwind, React Query, Axios, and TradingView Lightweight Charts app for the local TTrader workspace.

## Current Surface

- `src/App.tsx` opens Research and remembers the last selected ticker. Trading mounts the existing quote, signal, forecast and training panels.
- `src/components/SearchCommand.tsx` handles ticker search, recent tickers, and trending shortcuts.
- `src/components/TickerHeader.tsx` shows the active ticker, quote, pin state, and quote metadata.
- `src/components/PriceChart.tsx` renders price, volume and optional synchronized RSI and MACD panes. Clicking a bar or using the arrow keys selects its original OHLCV in either chart style.
- `src/components/SignalsList.tsx` shows recent stored signals for the selected ticker.
- `src/components/WatchlistRail.tsx` shows local pinned tickers.
- `src/components/DevPanel.tsx` exposes debug-only backfill, snapshot, compaction, Reddit scrape, sentiment scoring, rollup, and unusual options tools.
- `src/hooks/useTickerData.ts` contains the React Query quote, history, signal, and search hooks.
- `src/lib/api.ts` contains the frontend API client.
- `src/components/research/` contains GME/SPY context, FINRA short activity, SEC fails/import/event analysis, and options snapshots.
- `src/components/ResizableSplit.tsx` provides persisted chart/research and Decision-panel sizes. Drag the dividers or use arrow keys; double-click or Enter resets.
- `src/lib/researchApi.ts` and `src/hooks/useResearch.ts` connect research and extended-hours data.

Research starts with GME on first use. Use **Track security** to add a ticker to the server-side tracked list. Tracking and watchlist pins are independent. Enrollment queues public history from January 2019 or a documented later listing date. Keep the backend running for collection. The browser can close.

Select a bar, choose **Add observation**, and save the note with any source URLs or files. **Add dated event** also accepts a calendar date or a timestamp with a UTC offset. Reopening an entry restores its chart selection, shows its saved inputs and compares available corrections. On the Research chart, pan left to load older bars. **All history** fits the available history for the current candle size and session, and **Recent bars** returns to the latest 120 bars. Older intraday coverage depends on provider retention and previously captured bars. **Range and data cutoff** restricts candles, factors, timeline entries and public market reports. A cutoff before the first verified collection can produce an empty result.

In the panel below the chart, **Collection** shows observed coverage, internal gaps and jobs for the selected ticker. Inspect an individual source or expiration, retry a failure or pause a job. A dated ticker assignment requires a security identifier, listing identifier, exchange, inclusive dates and a supporting URL.

**Import evidence** accepts UTF-8 CSV/TSV or a single-sheet XLSX. Specify the source, unit and evidence class. Preview the column mapping and prior versions, then confirm. Use stable external IDs for corrections. A complete population declaration applies only to the specified source, ticker, venue, condition and dates. Confirming it withdraws omitted records for that population. **Evidence** shows the normalized fields, original file and earlier versions.

**Inbox** lists triggers under the rule version and inputs that produced them. A rescan places older episodes under Historical backfill. Accept an episode to add a journal entry, or annotate or dismiss it. **Investigations** pins the event definition, security universe, benchmark, matching rules, exclusions, outcomes and source versions. A few reported prints can establish examples. Measuring frequency requires documented coverage of matching and nonmatching days. Export a saved comparison as CSV or JSON. **Weekly digest** shows local review and journal activity.

## Development

```bash
source ~/.nvm/nvm.sh
npm install
npm run dev
```

The configured Vite dev URL is `http://localhost:3000`.

## Checks

```bash
source ~/.nvm/nvm.sh
npm run build
npm run lint
node --experimental-strip-types --test tests/research.test.ts tests/research-cutoff.test.mjs
npm run test:journal
```

The browser test starts a fixture provider and a disposable backend on loopback. It requires the backend virtual environment and Playwright Chromium, or a Chrome executable supplied through `CHROME_BIN`.
