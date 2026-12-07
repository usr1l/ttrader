# GME research continuation log

Status: completed. Read `report/REPORT.md` for findings and phase 4 below for the final checkpoint. The final test has been opened and must not be reused as an unseen test.

## 2026-11-06 UTC, phase 1: audit and protocol

User authorized downloads into this repo, iterative fitting and backtests, and charts. Active goal: find and honestly validate a GME direction/target method. Preserve existing application changes. No live orders, API changes, commits or deployment are part of this research.

Read repository instructions and inspected current training/features/backtesting code. Existing trainer has no purging gap for overlapping labels, uses selection folds as reported validation, compounds overlapping hypothetical trades without costs, and understates initial-loss drawdown. Existing RSI is not Wilder RSI; its volume ratio includes current volume. Existing strategy execution uses completed-bar signal prices and does not fill gap-through stops at opening prices. These findings concern existing code, not yet repaired production behavior. New research uses focused modules under `backend/app/research/gme/` and artifacts under `research/gme/`.

Saved `PROTOCOL.md` before any new model fitting. Historical 2026 prices have been discussed before; reserve them from this study's parameter selection while acknowledging analyst familiarity. Initial study tests completed daily features and executable shares; published-later regulatory features and incomplete free options history cannot be treated as contemporaneous training data.

Work ownership: root owns protocol, validation/study/report; data agent owns data/features and their tests; execution agent owns execution and its tests; source agent verifies primary sources. Raw data refresh and corporate-action audit are underway. Plotting dependency will be recorded separately from application dependencies.

Next: finish data validation, build causal features and target labels, verify focused tests, run development walk-forward experiments, freeze parameters, open final test once, generate report and charts, audit results and state limitations.

## Phase 2: data, features, and leakage/execution checks

Fresh raw snapshot `20261106T032650590609Z` downloaded into `data/raw/`; 1,973 GME/SPY sessions from 2019-01-02 through 2026-11-05, 1,507 study sessions from 2020-11-05. GME/SPY dates match and all 24 feature inputs have coverage after warmup. Original source responses, URLs, SHA256 hashes, processed CSVs, actions and audit are retained. Yahoo historical volume convention remains unverified against an independent primary source; no extra split adjustment applied. Current download is not a historical-vintage archive.

Primary sources establish split-adjusted trading from 2022-07-22 and warrant ex-date 2025-10-03. One one-session and five five-session labels spanning the warrant boundary are excluded. SEC FTD and FINRA histories lack sufficient point-in-time publication/vintage provenance for the first predictive model. `SOURCES.md` documents these constraints and the November 2026 OCC warrant consolidation, which proves no swap or price mechanism.

Implemented causal Wilder RSI/ATR, prior-20-session volume ratio, returns, trends, volatility, relative strength and market context. Targets use exact next-open/future-close windows and retain missing future outcomes. Execution models costs per side, next-open fills, one position at a time, daily marked equity, gap stops and stop-first ambiguous daily bars. Existing production trainer remains unchanged.

Focused tests passed in their component runs: data/features 14, validation 13, execution 25, strategies 14, study isolation/guards 5. A combined preflight is next. Tests caught and fixed constant-class logistic handling, reused quantile-fit state, and a pandas test-fixture dtype issue before research execution.

Created development-only descriptive charts and catalogues. All chart source data and target ends precede 2026. Full five-session development sample: 1,284 windows, 406 touch +10%, 214 finish +10%, 192 touch but finish below +10%; greedily selected disjoint pop windows 119, not claimed statistically independent. Outputs in `development/descriptive/`.

Model design fixed: 15 classifier candidates per target, 4 targets, 12 quarterly outer blocks with 3 purged inner folds; 3 quantile methods per horizon; 16 rule configurations; declared thresholds and cost sensitivity. Added fixed-logit training-year sensitivity, memorization and shuffled-label controls. No fitted result has been inspected yet. Next execute `study develop`, inspect development, `study freeze`, then `study final` exactly once with unchanged fingerprints. CLI output and checkpoints persist in the repo. Final command refuses altered sources/data/models and refuses overwrite.

## Phase 3: development complete and models frozen

Combined preflight passed all 71 tests in 94.25 seconds (`preflight_tests.log`). Subsequent assessment and buy-and-hold benchmark tests each passed nine cases. No frontend or production API changes.

Development completed successfully (`development_run.log`): 2,160 inner classification trial rows, 720 outer candidate evaluations, 216 quantile-selection fold rows, 12 quarterly blocks. Selected-model development accuracy: next-open-to-close one-session 49.47% versus prevalence 50.40%; five-session 54.85% versus 52.16%; next-close-versus-current-close 51.87% versus 52.93%; +10% touch 72.10% versus no-pop prevalence 74.53%. The five-session paired accuracy-improvement block interval spans zero. Probability losses do not establish improvement. All metrics and negative controls are retained. Unrestricted trees achieved 100% training accuracy and only 49.2% to 53.5% on later directional outcomes.

Frozen at 2026-11-06 03:46:27 UTC, before opening the final period. Selected models: direction_1 hist_market_leaf50; direction_5 logit_market_C1; close_direction_1 hist_market_leaf20; pop_5 hist_market_leaf50_504. Last training label end is 2025-12-31. All four trading-threshold policies and all 16 rules failed the declared development gates; frozen action is NO_TRADE. Source/data hashes and model hash are in `freeze.json`. Do not alter the six frozen pipeline files or processed CSVs.

Additional descriptive comparison fixed before final opening in `DIAGNOSTICS_PROTOCOL.json` at 03:49:05 UTC: show explicitly rejected fixed-threshold policies (0.5 directions, 0.3 pop) at the declared costs, and a trailing-252-label class-frequency baseline. These are diagnostics only, do not change frozen selections, and will not be optimized on final outcomes. Buy-and-hold comparison code handles the warrant boundary with cash/reentry and explicit costs. Both modules leave model selection untouched.

Next: run final evaluation once, then assessment, plots, full descriptive catalogue, benchmarks and fixed diagnostics; independently audit outputs and write the final report. The root goal remains active. Context continuation should begin here and inspect actual completion markers/logs before rerunning anything.

## Phase 4: completed research and verification

Final evaluation completed once, using the frozen models and unchanged fingerprints. Final accuracy: direction_1 107/212 (50.47%), direction_5 111/208 (53.37%), close_direction_1 104/212 (49.06%). Pop accuracy 182/208 (87.50%) is below the always-no-pop baseline 184/208 (88.46%); at threshold 0.5 there were zero true positives, two false positives and 24 missed positive windows. Five-session positive windows overlap. Probability losses do not establish skill over trailing training-frequency forecasts.

One-session price median MAE: 1.8739% (USD 0.4318), versus unchanged-price 1.8263%; interval coverage 83.49% at mean width 6.48%. Five-session median MAE: 4.2388% (USD 0.9611), effectively matching unchanged-price 4.2371%; selected quantiles exactly equal trailing empirical quantiles, coverage 84.13%, width 15.74%. These are terminal-close intervals, not path extrema.

Every frozen trading gate remains NO_TRADE. Separately predeclared rejected-policy diagnostics at 10 bps per side: direction_1 -4.21% over 87 trades, direction_5 +7.99% over 21, close_direction_1 -22.76% over 93, pop_5 +12.83% over 26. Buy-and-hold price-only comparison: +16.81%, drawdown 32.64%. At 50 bps per side all four diagnostics lose money. None was promoted based on final performance. No parameter/model changes followed final inspection.

The full descriptive catalogue contains 1,497 eligible five-session anchors, 430 touches of +10%, 224 closing outcomes of at least +10%, and 128 greedily disjoint pop windows. Generated and visually reviewed nine report figures with a nine-page PDF, plus four full-history figures with a four-page PDF. `report/REPORT.md` interprets all outcomes and limits. `report/assessment.json` and CSVs expose metrics, uncertainty, coverage, regimes, ablations and controls. All archives, trials, models, predictions and trade ledgers stay in this repo, approximately 38 MB total.

Verification: `final_tests.log` records 95 passed in 136.16 seconds. `report/independent_audit.json` records 171 passing direct pandas/NumPy/SHA-256 checks, including raw/processed consistency, all eligible test dates, exact target alignment, training label cutoff, probabilities/accuracy, price bands, execution and gates. Frozen data/code/model hashes still match. No production API, frontend, existing trainer, database schema or live-trading integration was changed. Work is local/uncommitted; no commit/push/deployment was requested or performed.

Research objective completed: finite methods were fitted, tuned, backtested and independently audited. No deployable edge was established. This is a negative empirical result, not a proof that every possible GME signal must fail. A future research round must treat 2026 as already inspected and use new prospective evidence. Do not rerun or overwrite final evaluation. The completion marker is `final/complete.json`; completed-report entry is `report/REPORT.md`.

