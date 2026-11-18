# Engineering handoff for the TTrader research workspace

Prepared November 17, 2026, New York time. Start with the [implementation plan](PLAN.md). This handoff and the plan are the deliverables from this session. The feature remains to be implemented. Parts of the research UI and backend already exist as independent work in the user's checkout.

## Implementation update, November 17

The first observation round trip and its storage protections now exist in this checkout. The preparation notes below describe the starting state. The [research journal](../../frontend/src/components/research/ObservationWorkspace.tsx) opens by default. The [API](../../backend/app/api/routes/journal.py) saves immutable bar versions, attachments, chart settings and note revisions. The [browser regression](../../frontend/tests/journal.browser.test.mjs) uses a temporary database, restarts the backend and compares saved evidence with a fixture correction. Run it from `frontend` with `npm run test:journal`. Set `CHROME_BIN` to a local Chrome executable when using a system browser.

The archive now verifies partition writes and checks the precise hot rows before cleanup. The options paths retain missing-count provenance. FINRA and SEC imports retain normalized revisions and source-scoped withdrawals. Journal, chart and public-report reads support historical cutoffs with conservative availability bounds. Verified with 95 targeted backend tests, six frontend tests, the browser regression, the frontend build and lint. These checks used fixtures. Live historical coverage remains unverified.

The next implementation area is the durable collection queue in milestone 3. The tracked list persists, but enrollment does not yet schedule historical backfill. The existing configured scheduler and watchlist consumers continue to operate separately. Broader corporate-action handling, source coverage, the inbox, investigations and exports remain open in the [plan](PLAN.md).

## Instructions for the receiving agent

Work in `/home/tkny/projects/ttrader` on the user's machine. Read `AGENTS.md`, inspect `git status --short --branch`, and compare the actual files with the snapshot below. At handoff the branch was `main`, HEAD `656da88aedb92370e6e00154d707b24a79e44213`. The working tree contains extensive modified and untracked files. A clone or worktree made from HEAD alone omits research routes, models, tests, migrations, datasets and components the plan builds on. If working on another machine, establish that the relevant local source files are available before choosing an implementation baseline. Keep unrelated changes and personal market data out of commits.

Start with **one complete observation round trip plus its storage protections**. Use a fixture ticker and bar to exercise chart selection, save with an attachment, restart, reopen the entry, revise the source, and compare old and new. This establishes the data model through the actual user flow before building more collectors. The user chose a research-first experience for all tracked US stocks and ETFs, an explicit tracked list, public sources and manual imports, a review inbox and a local backend. GME is a case, not a program default for collection.

## Current entry points

- [App shell](../../frontend/src/App.tsx) and [research workspace](../../frontend/src/components/research/ResearchWorkspace.tsx). The shell mounts forecast, signal and training hooks and renders a permanent decision panel. Reuse the existing chart and workspace. The repo guide's older StockViewer description does not describe this checkout.
- [Price chart](../../frontend/src/components/PriceChart.tsx), [interval definitions](../../frontend/src/lib/candleIntervals.ts) and [research helpers](../../frontend/src/lib/research.ts). Existing overview statistics use daily candles. The chart already handles zoom, candle/area switching, volume and extended sessions. Lightweight Charts v5 supports synchronized panes and markers without a second chart library.
- [Research API](../../backend/app/api/routes/research.py), [import service](../../backend/app/market_structure/service.py), [store](../../backend/app/market_structure/store.py), [parsers](../../backend/app/market_structure/parsers.py) and [models](../../backend/app/models/market_structure.py). Preserve old read endpoints as latest-value views. The refresh endpoint's in-process guard does not coordinate scheduler work. Current request limits do not implement a backfill to 2019.
- [Scheduler](../../backend/app/scheduler/jobs.py), [startup](../../backend/app/main.py), [SQLite configuration](../../backend/app/database.py), [history cache](../../backend/app/data/history_cache.py), [history store](../../backend/app/data/history_store.py) and [options snapshotter](../../backend/app/options/snapshotter.py). The research cron reads a configured ticker list. Nightly options collection already serves a watchlist. Route overlapping research work through the durable queue without dropping prior consumers.
- [Security lookup](../../backend/app/data/security_identifiers.py) resolves current identities. Add dated aliases for historical joins. [Wilder calculations](../../backend/app/research/gme/features.py) can be reused independently of GME-specific study rules. [Training service](../../backend/app/training/service.py) passes a current options snapshot into historical bar parsing. Keep that path out of point-in-time research.
- [Existing public-research migration](../../backend/migrations/versions/b72e4d0396a1_add_public_research.py) and its parent are untracked in the handoff checkout. Check the actual Alembic heads before adding a migration. FastAPI applies migrations and starts scheduled jobs at startup. Use an isolated database, archive and controlled scheduler for verification.

## Audit findings to turn into regression tests

1. **Archive replacement.** A prior isolated reproduction passed an unreadable temporary Parquet partition and one incoming row to `_write_partition`. It logged a read failure and replaced the bytes with a one-row file. Compaction subsequently deletes by a broad cutoff. Abort on an unreadable input, verify staged output, serialize conflicting partition writers, and condition cleanup on the exact row versions successfully archived. Test a crash between publish and cleanup and a row updated while compacting.
2. **Option nulls.** Passing a contract with missing volume and open interest through `_chain_to_rows` produced `(0, 0)`. The ORM currently also defines non-null integer columns with zero defaults. Update schema, readers, archive handling and anomaly calculations together. Preserve confirmed zeros and label ambiguous legacy observations.
3. **Chart evidence.** Code inspection found fabricated zero hover volume and OHLC equal to the close in area mode. Resolve the original selected bar and version by identity and time. The stock history route also supplies fallback values for absent fields. Validate research inputs before saving them as evidence.
4. **Revisions.** The current store retains checksum-addressed raw files but updates normalized rows in place. A replacement FTD import deletes matching rows across its coverage range. Preserve normalized revisions and withdrawals, scope replacements to the appropriate source, and test overlapping files. Do not create a raw SEC zero record when the absence rule supports only a derived zero. A download error cannot establish that a balance cleared.
5. **Historical leakage.** Current fail percentiles use the full loaded sample. A retrospective view can use them if labeled. Public-by-time comparisons need release-aware inputs, past-only baselines and explicit warm-up. Keep post-event evidence and a later analyst note distinguishable from what was available on the event date.

## Coverage snapshot

The audited [local price manifest](../../research/gme/data/audit.json) reports 1,973 GME daily rows from 2019-01-02 to 2026-11-05. The earlier read-only database check returned 212 GME short-interest rows from 2017-12-29 to 2026-10-15, 20 short-volume rows from 2026-10-09 to 2026-11-05, and 80 FTD rows from 2026-04-15 to 2026-10-14. These are checkout-specific counts. They do not establish continuous coverage, absence of events or what today's upstream sources will return. Preserve older local evidence and verify its provenance. Do not infer seven years of intraday or options data from daily-price coverage.

## Verification commands

Run against fixtures or disposable storage. Inspect [the existing research tests](../../backend/tests/test_public_research.py) and extend them for the failures above. From the repository root:

```bash
(cd backend && .venv/bin/python -m pytest -q tests/test_public_research.py tests/test_options_backfill.py tests/test_market_sessions.py)
(
  cd frontend
  source ~/.nvm/nvm.sh
  node --experimental-strip-types --test tests/research.test.ts
  npm run build
  npm run lint
)
```

These are starting checks for implementation. The prior audit exercised the unreadable-partition and null-option cases in isolation. This document-preparation turn did not run the application test suites, migrate the user's database, start collectors, change application code, commit or push. Add browser coverage for save/reopen, revision replay, ticker switches, polling and mobile selection. Report live-source checks separately from deterministic test results.
