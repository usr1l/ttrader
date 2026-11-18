# TTrader research workspace implementation plan

The user wants to document a stock's price, volume, indicators, reported market activity and real-world events, then revisit hypotheses over time. Build for US stocks and ETFs. GME is the first case. Support research back to January 2019 and ongoing observation. The archive must preserve counterexamples, revisions and gaps so that an interesting coincidence can be investigated fairly.

## Product decisions

- Tracking is explicit, server-side and independent of watchlist pins. Enrollment starts current capture and backfill to January 2019 or the listing date, whichever is later. Show unresolved listing history or identity explicitly. Pausing preserves all collected data.
- Use the existing local Python backend, SQLite, archive directory, scheduler and React app. Closing the browser permits continued collection while the backend is running. Account for laptop sleep and shutdown.
- Begin with existing public sources, official feeds and manual evidence. Each source has its own scope, history, lag and resolution. Show licensed or unavailable history as a gap. No provider purchase is part of the initial release.
- Route automatic candidates through a review inbox. Users control which observations enter their journal. Keep the source observations and dismissed candidates available for comparison.

## Milestone 1. Save and revisit an observation

Make Research the default workspace. Remember the last security. Desktop has a tracked list, a central price-and-volume chart and a timeline immediately below. Open the details inspector on selection. On narrow screens, Chart, Timeline and Details retain the same selection. Keep the existing trading tools accessible in a secondary view and load their forecasts and training queries when needed.

Search and track a security, select a date range and interval, optionally show aligned Wilder RSI(14) and MACD(12,26,9) panes, and switch the supported session. A bar click or keyboard selection opens the actual timestamp, OHLCV, interval, session, indicator values and data basis. A chart-style change preserves the observation. Keep historical zoom and selection stable during background updates.

“Add observation” prepopulates the selected bar. Allow an independent date-only entry, an exact timestamp with timezone, categories, source URLs, screenshots, documents and notes. Support company, multi-security and market-wide events. Keep an after-hours announcement at its actual time. Store note creation and edit times separately from the event date. Clicking a timeline entry restores the security, chart window, interval, session, selected bar and evidence. Show the saved values next to any later correction. Missing archive coverage must still allow the saved observation to open.

**Acceptance.** Save and reopen entries after switching tickers and restarting. Cover GME, a second stock, a punctuated share class and an ETF. Verify a date-only event, after-hours event, attachment, keyboard navigation and narrow-screen layout. Bar volume and OHLC must agree in line and candlestick views.

## Milestone 2. Protect historical evidence

Deliver these protections with the first usable journal and before enabling unattended backfill.

- Use stable security and listing IDs with dated symbol aliases. Preserve share class, exchange, identifier scope, option deliverable and corporate-action history. A reused ticker or issuer-level CIK alone cannot identify a historical security.
- Keep source artifacts by checksum. Record source, unit, measurement time, publication precision/timezone, first-seen time, retrieval time and revision. Store versioned normalized observations, including withdrawals. Link saved notes to immutable input versions, indicator parameters, chart selection and view settings.
- Record price and volume adjustment basis. Handle splits, distributions and amended filings explicitly. Calculate factors with session boundaries, warm-up rules and only eligible inputs. A bar-based approximation of VWAP must be identified as an estimate.
- Fix archive compaction, missing option fields, chart hover data and FTD replacement handling described in the [handoff](HANDOFF.md). Preserve legacy readers during migration. Treat legacy zero values of unknown provenance explicitly.
- Offer “Latest corrected” and “Public by this time.” Use the established availability of each specific revision. First seen can establish a conservative bound. An unknown publication hour cannot establish morning availability. Keep a note written later visibly retrospective. Apply the cutoff to underlying data, factors and evidence together.

**Acceptance.** Use an isolated database and file archive. Simulate an unreadable partition, interrupted write, concurrent update, retry, duplicate import, revision and withdrawn row. Verify the original note remains reproducible. Distinguish a confirmed zero, an inferred zero, an absent input and a failed download.

## Milestone 3. Collect and expose coverage

Use persistent jobs for enrollment, backfill and refresh. Manual requests and scheduled requests share job identity, checkpoints and expiring worker leases. Prioritize current capture. Bound downloads by provider, honor rate limits and keep database writes short. Fetch shared reports once and apply them to every applicable tracked security. Retry transient failures and allow pause, resume and cancellation between batches. After restart, recheck gaps against provider retention. Record irrecoverable gaps. Keep existing scanner and watchlist behavior intact.

- **Prices and factors.** Start with daily prices and corporate actions. Capture available minute history and completed bars going forward. Add EMA, ATR, returns, drawdowns, realized volatility and relative volume. Use exchange calendars for holidays, early closes and daylight-saving transitions. Compare intraday volume against the same session time using prior observations.
- **Short activity and settlement.** Collect FINRA short-interest snapshots and daily short-sale volume as distinct measures. Use the covered venue volume as the denominator of a FINRA short-volume ratio. Ingest SEC FTD files as outstanding CNS balances. Infer zero only from verified complete coverage of the exact settlement day and unambiguous security identity. Preserve the basis for the inference. [FINRA short interest](https://www.finra.org/finra-data/browse-catalog/equity-short-interest) · [FINRA daily files](https://www.finra.org/finra-data/browse-catalog/short-sale-volume-data/daily-short-sale-volume-files) · [SEC FTD definitions](https://www.sec.gov/data-research/sec-markets-data/fails-deliver-data)
- **Options and FLEX.** Keep dated chain snapshots, per-expiration coverage, contract terms, open interest and OCC FLEX report versions. Distinguish publication, retrieval, last trade and OI reference dates. A snapshot acquired today cannot establish historical Greeks or OI. Matching size alone cannot identify counterparties, trade direction or a linked transaction. [OCC FLEX batch documentation](https://www.theocc.com/market-data/market-data-reports/other-market-data-info/batch-processing/flex-reports-batch-processing)
- **Company and macro events.** Collect SEC filing metadata and dated financial facts, Fed decisions, and selected FRED/ALFRED series for rates, yields, inflation and employment. Preserve announcement, effective date and revision. Link one shared event to multiple securities. Show setup status for feeds requiring a key. [SEC EDGAR APIs](https://www.sec.gov/search-filings/edgar-application-programming-interfaces) · [Fed calendar](https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm) · [FRED vintage semantics](https://fred.stlouisfed.org/docs/api/fred/realtime_period.html)
- **Manual imports.** Support trade prints, public swap records, tariffs, news, social claims and spreadsheets. Preview identity matches, field mapping, units, dates, duplicates and revisions. Distinguish source observations, attributed claims and hypotheses. Public swap transaction evidence supports specific observations. Complete swap-position reconstruction is outside the initial release.

Display coverage by security, dataset, interval and date range. Show first/last observation, internal gaps, last successful import, pending publication, failures and next retry. Show historical availability separately from collection progress.

**Acceptance.** Enroll two securities sharing a bulk source, interrupt and restart collection, duplicate a request and fail one expiration. Demonstrate progress for healthy sources, explicit gaps for failed ones and continued current capture during backfill.

## Milestone 4. Review unusual events and test hypotheses

Group related triggers from the same episode while retaining each trigger, rule version and input. Initial editable defaults can include a 5% daily move, a 2% five-minute move, daily volume at twice its prior 20-session mean, RSI crossing 30/70 and MACD crossing its signal. Historical backfill is searchable separately from newly observed inbox candidates. Accept, annotate or dismiss candidates without altering the underlying data.

An investigation stores its question, event definition, security universe, benchmark, comparison window, evidence and exclusions. Show eligible observations, matches, ordinary outcomes, comparable moves without the event, and observations excluded for missing coverage. Report the denominator only when the source can establish both presence and absence. Preserve conflicting evidence and pin a reproducible version of each comparison.

**Example.** Link the two reported 1,677,000-share GME prints to their screenshots, surrounding prices and dated FLEX reports. If screenshots are the only trade source, display “two documented examples, frequency unknown.” A link to a contemporaneous options report records a hypothesis. To count comparable days, first establish a tape or import with defined trade-condition and venue coverage.

Add a local weekly digest and CSV/JSON exports carrying filters, observation versions, source references and coverage. Verify that the exported comparison can be reproduced after a later revision.

## Delivery and verification

Ship milestones 1 and 2 together, enable automated sources incrementally, then deliver the inbox and investigations. Extend the current research routes with tracked-security settings, bounded candles/factors/context/coverage, journal revisions and evidence, import preview/confirm, job status, and investigation/review/export operations. Keep existing API contracts. Cache keys must include security, window, interval, session, adjustment basis and data cutoff where applicable.

Use deterministic source fixtures for parser, job, migration and UI tests. Test live provider availability separately. Report the milestone actually delivered, checks run, data coverage verified and any outstanding limitations. The [engineering handoff](HANDOFF.md) identifies current code and test entry points.
