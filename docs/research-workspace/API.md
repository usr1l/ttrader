# Research data and API

Use **Short activity → Refresh FINRA** or **Fails → Refresh SEC** to populate the
local cache. The scheduler also refreshes optional `RESEARCH_TICKERS` (empty by default) at
`RESEARCH_REFRESH_CRON` (default `15 19 * * 1-5`, America/New_York). No market-data
subscription is needed for these public datasets. FINRA short interest is a
delayed, twice-monthly position report. FINRA short-sale volume covers its
off-exchange reporting facilities, not every venue and not positions remaining
open. Short-exempt volume is already included in short volume.

The SEC importer discovers actual archive links, derives coverage from file
contents, and preserves exact ticker/CUSIP identity. Archives can overlap at
midmonth. Refresh requests check six months of archives by default; the API
accepts `fails_months` up to 72 and `short_volume_days` up to 90. If SEC access
fails, **Import SEC ZIP** accepts the original `cnsfailsYYYYMMa.zip` or
`cnsfailsYYYYMMb.zip` (or the corresponding `.txt`), up to 20 MB. Manual imports
are identified as manual in source history. Set `SEC_USER_AGENT` to an identifying
application name and contact address for automated SEC access.

Fail balances are outstanding observations, not additive daily failures.
Missing observations remain missing. Sources retain checksums, archived raw
responses under `HISTORY_DATA_DIR/research_sources`, actual coverage, retrieval
and first-seen timestamps, revisions, and errors. Publication time stays null
when the source does not provide it. Existing cached data remains available
after refresh failures. These research datasets do not feed model training.

The Fails tab's event study compares five-session price returns against SPY
after a configurable calendar-day or actual shared-session offset from
top-decile loaded balances. It excludes incomplete forward windows and compares
with all eligible anchors in the same date window. Calendar offsets roll to the
next observed shared session; trading-session counts exclude the settlement
date. This is descriptive analysis with overlapping events and retrospective
sample selection. It does not establish a settlement deadline, fail age,
causation, or a predictive trading edge.

Options activity covers the selected expiration. Free-provider snapshots show
retrieval and available last-trade times, while quote delay and open-interest
reference dates remain explicitly unknown. Totals preserve missing-volume
coverage. Volume/OI is labelled as a ratio, not evidence of sweeps. A paid feed
is needed before offering reliable live options streaming.

Select **Extended hours** on the chart to view five days of observed intraday
bars. Blue candles identify premarket/after-hours observations; purple identifies
overnight observations if supplied. Intraday labels use Eastern time, including
DST, and supplied provider trading windows determine early closes. No bars are
fabricated across missing periods. The free source does not guarantee overnight
coverage; the chart displays that limitation and keeps the regular quote separate.

Research API endpoints:

```text
GET  /api/research/tracked
PUT  /api/research/tracked/{ticker}
GET  /api/research/{ticker}/candles?period=1y&interval=1d&session=regular
GET  /api/research/{ticker}/listing-aliases
POST /api/research/{ticker}/listing-aliases
GET  /api/research/journal?ticker=SPY
POST /api/research/journal
GET  /api/research/journal/{id}
PUT  /api/research/journal/{id}
GET  /api/research/journal/{id}/attachments/{sha256}?revision=1
GET  /api/research/{ticker}/coverage
GET  /api/research/{ticker}/collection/jobs
POST /api/research/{ticker}/collection/refresh
POST /api/research/{ticker}/collection/jobs/{job_id}/{pause|resume|cancel}
GET  /api/research/{ticker}/source-evidence
GET  /api/research/source-evidence/version/{version_id}/artifact
POST /api/research/imports/preview
POST /api/research/imports/confirm
GET  /api/research/review/rules
PUT  /api/research/review/rules
GET  /api/research/review/candidates
PATCH /api/research/review/candidates/{candidate_id}
POST /api/research/review/rescan
GET  /api/research/review/digest
GET  /api/research/investigations
POST /api/research/investigations
POST /api/research/investigations/{id}/pins
GET  /api/research/investigations/{id}/pins/{pin_id}/export?format=json
GET  /api/research/{ticker}/short-activity
GET  /api/research/{ticker}/fails?cusip=...
GET  /api/research/{ticker}/fails/balance?settlement_date=YYYY-MM-DD&cusip=...
GET  /api/research/{ticker}/versions?dataset=fails&measurement_date=YYYY-MM-DD
POST /api/research/{ticker}/refresh
POST /api/research/{ticker}/fails/import?filename=cnsfailsYYYYMMa.zip
GET  /api/research/{ticker}/fail-events?offset=35&counting=calendar&horizon=5
GET  /api/options/{ticker}/activity?expiration=YYYY-MM-DD
GET  /api/stocks/{ticker}/sessions?period=5d&interval=5m
```

The journal stores notes, original attachment bytes and normalized bar versions
in SQLite. A latest candle request captures available provider revisions. A
request with an offset-qualified `as_of` timestamp uses local versions first seen
by that time. Optional `start` and `end` select inclusive New York dates.
Saving a returned `bar_version_id` pins the OHLCV, factor inputs and indicator
parameters. Creation retries can send the same UUID `request_id`. Note edits
take `expected_revision`. Entry reads accept `revision`
and `as_of`. The attachment URL carries the selected note revision.

Listings begin as unresolved provider symbols. To record a dated identity,
POST a listing-scoped `listing_key`, issue-scoped `security_key`, `exchange`,
optional `share_class`, inclusive `start` and `end` dates, and the supporting
`source_url`. The same listing key can follow a documented rename. Overlapping
assignments for a ticker return HTTP 409. Use the saved `listing_id` on candle
reads to replay a listing after ticker reuse. The chart reports ambiguous zero
volume when the provider adapter has replaced missing volume with zero.

Public refresh returns persistent job receipts. It takes a JSON body such as `{"datasets":["short_interest","short_volume","fails"]}`.
File import takes the raw ZIP/text bytes as `application/octet-stream`. Short
activity and fails reads use the stored observations from refresh and import. Session
history and options activity retrieve/cache provider data. Session history
supports `1d`, `5d`, and `1mo`, with one-minute bars restricted to `1d`/`5d`.

Short activity, fails, balance and version reads accept an optional `public_by`
timestamp with a UTC offset. The cutoff uses the first time this backend could
establish each source revision. Migration pins surviving legacy rows at the time
of upgrade. The versions endpoint returns the raw artifact checksum and identifies
withdrawals. Latest fails percentiles use the full sample. A cutoff compares
each balance with earlier dates available when that revision was observed.
The fail-events study uses the latest price history.

The balance endpoint distinguishes a reported quantity, an inferred zero and
unknown coverage. An inference requires a complete official archive covering
that exact day and a prior official record identifying the ticker and CUSIP on
the same day. It includes the archive checksum and the identity version used.
Manual files and failed downloads establish no absence.

Primary source definitions: [FINRA short interest](https://www.finra.org/finra-data/browse-catalog/equity-short-interest),
[FINRA short-sale volume](https://www.finra.org/rules-guidance/notices/information-notice-051019),
[SEC fails data](https://www.sec.gov/data-research/sec-markets-data/fails-deliver-data),
[yfinance history](https://ranaroussi.github.io/yfinance/reference/yfinance.price_history.html).

Run the [isolated verification commands](HANDOFF.md#verification) to exercise research flows against disposable storage.

## Run A Manual Scan

Use the API docs or `curl`.

```bash
curl -X POST http://localhost:8000/api/scanner/run
```

This will:

- run the scanner over the watchlist or default tickers
- create signals
- create a scan result record
- broadcast a websocket event

## Inspect Signals

```bash
curl http://localhost:8000/api/signals
curl http://localhost:8000/api/signals/SPY
```

## Inspect Strategy Config

```bash
curl http://localhost:8000/api/strategies
```

Update a strategy:

```bash
curl -X PUT http://localhost:8000/api/strategies/vwap_cross \
  -H "Content-Type: application/json" \
  -d '{"weight":1.2,"enabled":true,"parameters":{}}'
```

## Manage The Watchlist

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

## Run A Backtest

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

## Explore Options Data

```bash
curl http://localhost:8000/api/options/SPY/expirations
curl "http://localhost:8000/api/options/SPY/chain?expiration=2026-06-19"
curl "http://localhost:8000/api/options/SPY/unusual?since_days=7&limit=20"
curl "http://localhost:8000/api/options/SPY/history?limit=100"
```

The history and unusual-options endpoints return nullable `volume` and
`open_interest`. Each field has a corresponding `_status` of `reported`,
`missing`, or `legacy_ambiguous_zero`. A reported zero remains zero.
Older snapshots combined missing values and reported zeros. Those counts
return null with the legacy status in both SQLite and Parquet history.

In debug mode, Phase 5a maintenance triggers are also available:

```bash
curl -X POST http://localhost:8000/api/options/snapshot/run
curl -X POST http://localhost:8000/api/options/compact/run
curl -X POST http://localhost:8000/api/options/backfill/run \
  -H "Content-Type: application/json" \
  -d '{"tickers":["SPY"],"years":1,"options":true}'
```
