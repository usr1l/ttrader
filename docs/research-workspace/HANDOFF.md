# Engineering handoff for the TTrader research workspace

## Implemented checkpoints

Read this handoff before the [original plan](PLAN.md). The implementation lives in the existing local TTrader checkout. The original audit below records the starting state.

1. **Observation journal.** Research is the default workspace. Selecting a chart bar pins its OHLCV, source, factor inputs and view. Dated events support attachments, multiple securities and retrospective notes. The browser regression exercises four tickers, a restart, narrow screens, source correction and offline replay. [Journal routes](../../backend/app/api/routes/journal.py) · [Browser journeys](../../frontend/tests/journal.browser.test.mjs)
2. **Historical evidence.** Dated listing assignments separate ticker reuse. Normalized versions, original bytes and conservative availability times support latest and historical views. Daily and intraday factors use exchange sessions and restart across missing inputs. SEC withdrawals and derived zero balances have distinct records. Unresolved option counts and terms retain their provenance. [Bar versions](../../backend/app/research/journal_bars.py) · [Evidence ledger](../../backend/app/research/source_evidence.py) · [Source definitions](SOURCES.md)
3. **Collection and imports.** Enrollment queues public history from January 2019 or a supplied later listing date and schedules new captures. SQLite persists jobs, independent expiration retries, shared-file checkpoints, provider limits and per-ticker progress. Collection shows actual stored observations, gaps and retry status. Manual imports preview mappings, dates, duplicate IDs and revisions before archiving the original bytes. [Planner](../../backend/app/research/collection_planner.py) · [Worker](../../backend/app/research/collection_worker.py) · [Manual imports](../../backend/app/research/manual_imports.py)
4. **Review and investigations.** Editable rules produce inbox episodes with pinned triggers. Accept, annotate and dismiss actions retain the original inputs. Investigations distinguish documented examples from measurable frequency and pin comparison data, conflicting sources and exclusions. Reopening an older pin or exporting it again replays that version. [Review API](../../backend/app/api/routes/review.py) · [Comparisons](../../backend/app/research/investigations.py) · [Workspace guide](../../frontend/README.md)

The two reported GME prints motivate the example in the plan. The browser acceptance test uses synthetic evidence. It verifies two records on one date, a scoped coverage declaration, a correction and replay of the original comparison. The actual screenshots and independent tape coverage must be supplied to establish a real investigation.

## Live source checks on November 17, 2026

The checks used disposable storage and sampled specific dates and instruments. SPY returned a daily bar, 390 one-minute bars and 78 five-minute bars for a completed session. Chain discovery returned 30 expirations, with 198 contracts in the sampled expiration. AAPL returned 294 OCC FLEX open-interest rows and 316 price rows for November 5. A special-settlement report supplied two components for ABTC. [OCC open-interest report](https://marketdata.theocc.com/flex-reports?reportType=OI&optionType=E&reportDate=20261105) · [OCC price report](https://marketdata.theocc.com/flex-reports?reportType=PR&optionType=E&reportDate=20261105)

FINRA short-interest and short-volume requests returned observations. The October 2026 first-half SEC archive contained 51,410 records over nine settlement dates. Five balances matched GME. A GME issuer query returned 28 filing records and 43 selected financial facts in the sampled window. The March 2019 Fed statement and its implementation note were reachable. ALFRED vintage handling was fixture-tested. Authenticated live retrieval requires a FRED API key. [SEC original file](https://www.sec.gov/files/data/fails-deliver-data/cnsfails202610a.zip) · [Fed statement](https://www.federalreserve.gov/newsevents/pressreleases/monetary20190320a.htm) · [Data coverage and definitions](SOURCES.md)

## Verification

The checkpoint runs covered 127 distinct backend cases across the journal, public sources, queue, imports, investigations, sessions, identifiers, options and cache suites. Six frontend tests and two Playwright journeys passed. The browser journeys used the production build from an isolated Git export. A separate startup check ran the real scheduler without opening a browser and applied one shared report to two securities. Disposable SQLite checks preserved an existing watchlist entry across the upgrade from `b72e4d0396a1` to `0118e9150de4`, passed integrity and schema checks, and exercised a downgrade and re-upgrade of the review migration.

The release audit ran against committed source files and disposable databases. All 262 backend tests, six frontend tests and two browser journeys passed. The app ran without the local GME study, optional strategy code or generated reports. SQLite retained the seeded watchlist through the audit migrations to `0119a0010003` and a downgrade and re-upgrade. Polygon authentication and pagination used a simulated provider. Live account entitlements remain unverified.

Run these commands from the repository root. The backend reads database and archive settings during import. Set them before starting Python.

```bash
test_dir=$(mktemp -d)
export DATABASE_URL="sqlite:///$test_dir/guard.db"
export HISTORY_DATA_DIR="$test_dir/archive"
export SENTIMENT_WARMUP_ENABLED=false
(
  cd backend
  .venv/bin/python -m pytest -q
  .venv/bin/python -m alembic upgrade head
  .venv/bin/python -m alembic check
)
(
  cd frontend
  source ~/.nvm/nvm.sh
  npm run lint
  node --experimental-strip-types --test tests/research.test.ts tests/research-cutoff.test.mjs
  npm run test:journal
)
```

Set `CHROME_BIN` for a system Chromium executable. The browser command builds the production frontend and starts the application with a fixture provider and a private database. The queue tests use a controlled worker clock and responses. See the [source notes](SOURCES.md) for live coverage and provider constraints.

## Original engineering handoff

Work in `/home/tkny/projects/ttrader` on the user's machine. Read `AGENTS.md`, inspect `git status --short --branch`, and compare the actual files with the snapshot below. At handoff the branch was `main`, HEAD `656da88aedb92370e6e00154d707b24a79e44213`. The working tree contains extensive modified and untracked files. A clone or worktree made from HEAD alone omits research routes, models, tests, migrations, datasets and components the plan builds on. If working on another machine, establish that the relevant local source files are available before choosing an implementation baseline. Keep unrelated changes and personal market data out of commits.

Start with **one complete observation round trip plus its storage protections**. Use a fixture ticker and bar to exercise chart selection, save with an attachment, restart, reopen the entry, revise the source, and compare old and new. This establishes the data model through the actual user flow before building more collectors. The user chose a research-first experience for all tracked US stocks and ETFs, an explicit tracked list, public sources and manual imports, a review inbox and a local backend. GME is a case, not a program default for collection.

## Entry points at the initial audit

- [App shell](../../frontend/src/App.tsx) and [research workspace](../../frontend/src/components/research/ResearchWorkspace.tsx). The shell mounts forecast, signal and training hooks and renders a permanent decision panel. Reuse the existing chart and workspace. The repo guide's older StockViewer description does not describe this checkout.
- [Price chart](../../frontend/src/components/PriceChart.tsx), [interval definitions](../../frontend/src/lib/candleIntervals.ts) and [research helpers](../../frontend/src/lib/research.ts). Existing overview statistics use daily candles. The chart already handles zoom, candle/area switching, volume and extended sessions. Lightweight Charts v5 supports synchronized panes and markers without a second chart library.
- [Research API](../../backend/app/api/routes/research.py), [import service](../../backend/app/market_structure/service.py), [store](../../backend/app/market_structure/store.py), [parsers](../../backend/app/market_structure/parsers.py) and [models](../../backend/app/models/market_structure.py). Preserve old read endpoints as latest-value views. The refresh endpoint's in-process guard does not coordinate scheduler work. Current request limits do not implement a backfill to 2019.
- [Scheduler](../../backend/app/scheduler/jobs.py), [startup](../../backend/app/main.py), [SQLite configuration](../../backend/app/database.py), [history cache](../../backend/app/data/history_cache.py), [history store](../../backend/app/data/history_store.py) and [options snapshotter](../../backend/app/options/snapshotter.py). The research cron reads a configured ticker list. Nightly options collection already serves a watchlist. Route overlapping research work through the durable queue without dropping prior consumers.
- [Security lookup](../../backend/app/data/security_identifiers.py) resolves current identities. Add dated aliases for historical joins. The original checkout contained Wilder calculations in the optional local file `backend/app/research/gme/features.py`. The shipped [journal factors](../../backend/app/research/journal_factors.py) implement the calculations for any ticker. The original training path copied current option snapshots onto historical bars. The audited [training service](../../backend/app/training/service.py) now stores historical aggregates with unknown open interest, implied volatility and Greeks.
- [Existing public-research migration](../../backend/migrations/versions/b72e4d0396a1_add_public_research.py) and its parent are untracked in the handoff checkout. Check the actual Alembic heads before adding a migration. FastAPI applies migrations and starts scheduled jobs at startup. Use an isolated database, archive and controlled scheduler for verification.

## Original regression targets

1. **Archive replacement.** A prior isolated reproduction passed an unreadable temporary Parquet partition and one incoming row to `_write_partition`. It logged a read failure and replaced the bytes with a one-row file. Compaction subsequently deletes by a broad cutoff. Abort on an unreadable input, verify staged output, serialize conflicting partition writers, and condition cleanup on the exact row versions successfully archived. Test a crash between publish and cleanup and a row updated while compacting.
2. **Option nulls.** Passing a contract with missing volume and open interest through `_chain_to_rows` produced `(0, 0)`. The ORM currently also defines non-null integer columns with zero defaults. Update schema, readers, archive handling and anomaly calculations together. Preserve confirmed zeros and label ambiguous legacy observations.
3. **Chart evidence.** Code inspection found fabricated zero hover volume and OHLC equal to the close in area mode. Resolve the original selected bar and version by identity and time. The stock history route also supplies fallback values for absent fields. Validate research inputs before saving them as evidence.
4. **Revisions.** The current store retains checksum-addressed raw files but updates normalized rows in place. A replacement FTD import deletes matching rows across its coverage range. Preserve normalized revisions and withdrawals, scope replacements to the appropriate source, and test overlapping files. Do not create a raw SEC zero record when the absence rule supports only a derived zero. A download error cannot establish that a balance cleared.
5. **Historical leakage.** Current fail percentiles use the full loaded sample. A retrospective view can use them if labeled. Public-by-time comparisons need release-aware inputs, past-only baselines and explicit warm-up. Keep post-event evidence and a later analyst note distinguishable from what was available on the event date.

## Coverage at the initial audit

The original checkout’s optional local price manifest (`research/gme/data/audit.json`) reports 1,973 GME daily rows from 2019-01-02 to 2026-11-05. The earlier read-only database check returned 212 GME short-interest rows from 2017-12-29 to 2026-10-15, 20 short-volume rows from 2026-10-09 to 2026-11-05, and 80 FTD rows from 2026-04-15 to 2026-10-14. These are checkout-specific counts. They do not establish continuous coverage, absence of events or what today's upstream sources will return. Preserve older local evidence and verify its provenance. Do not infer seven years of intraday or options data from daily-price coverage.
