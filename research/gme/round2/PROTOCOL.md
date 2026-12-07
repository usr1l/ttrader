# Round 2: additional inputs and parameter experiments

Recorded before fitting this round, November 6, 2026 UTC. The first study and its frozen inputs/models remain unchanged.

All historical results, including 2026, have now been inspected. This is an exploratory chronological replay, not a new untouched test. Within each replay fold, training and parameter selection still use only earlier completed outcomes. This prevents mechanical look-ahead but does not erase analyst selection bias across research rounds. No result is promoted to a validated trading signal.

## Inputs

Reuse the archived 2019-2026 GME/SPY/VIX prices with the same split/distribution convention, 2025 warrant-boundary exclusions, and study signal start 2020-11-05. Download XRT, IWM, VIX9D and VIX3M separately into this round's directory. Archive retrieval URLs/times/hashes and verify the first study's hashes remain unchanged. All new inputs must be available after the signal session; no tomorrow-opening-gap feature in tonight's forecast.

Compare the existing 24-feature market baseline with six additional groups separately and together: overnight/intraday decomposition; fast RSI/streak/return-percentile reversals; candle ranges/volatility compression/Parkinson/downside variation; volume/liquidity proxies; prior-estimated market beta and residual returns; retail/small-cap returns and implied-volatility term structure. The registry records exact definitions. These transforms are often correlated, not independent discoveries. Existing range_location already equals internal bar strength.

## Targets and search

Retain four existing targets: next-open to next-close direction, next-open to fifth-close direction, next-close versus signal-close direction, and +10% intraday touch within five sessions relative to next open. Add a target-before-stop label: target +2 signal-day ATR, stop -1 ATR from next open, maximum five sessions, stop first on ambiguous daily bars. Incomplete or warrant-crossing windows are excluded. The full five-session label end is used for purging even when a barrier exits earlier.

Model registry: baseline prevalence over 63/252/504 observations; logistic C=0.1 for every feature set with 252/504-observation windows; additional C=0.01/1 for baseline/all with 126/504 windows; histogram boosting for baseline/all with leaves20/50 and 252/504 windows; nearest-neighbor classifiers with 25/75 neighbors for baseline/all with 504 windows; three recency-weighted variants with a half-life of126 eligible training observations. Registry order breaks exact ties.

Replay quarterly from 2023-01-01 through 2026-11-05. Each outer block uses three earlier 63-observation inner validation blocks. Purge by actual label end date. Imputation/scaling fit only on training. Compare two predeclared selection objectives: minimum Brier loss and maximum direction/event accuracy (tie by Brier, then registry order). Balanced accuracy, positive precision/recall and class frequencies expose misleading rare-event accuracy. Score every candidate on the identical eligible observations and retain all trials, including failures.

Fixed ablation comparisons use logistic C=0.1 at 252 and 504 observations, with each extra feature group added individually to the same baseline. Report changes by year and against baseline, including loss/accuracy uncertainty from 20-observation moving-block bootstrap. These intervals are descriptive and are not a correction for repeated research selection.

## Execution and trading methods

Use the existing tested next-open, single-position, long-only simulator. Primary assumed cost is10 basis points per side; repeat at0/5/25/50. Directional models trade at p>=0.5; +10% touch diagnostics at p>=0.3; target-before-stop at p>=0.35 with the same ATR exits as its label. These thresholds are fixed before results, not optimized on the replay's outer outcomes.

Compare exactly40 predeclared rule variants spanning fast RSI reversals, Bollinger deviation, completed-day failed gaps, and volume-confirmed breakouts, with fixed holding periods and ATR exits. Each quarter chooses a rule using only the preceding252 sessions of execution: require12 completed trades, positive mean net return, and drawdown<=30%, then choose highest daily Sharpe. If none qualifies, hold cash. Separately show all fixed-rule results so sparse high-win-rate cases remain visible. At quarter boundaries, the adaptive rule evaluation skips planned trades that cannot finish inside that block; report this conservative execution convention.

Do not add SEC fails, short interest, insider purchases, earnings schedules or historical option positioning unless original publication/availability and contract histories can be supported. Preserve them as a documented future-data checklist. No causal swap/settlement explanation follows from a successful fit.

## Artifacts and stopping point

Write raw-source audit, feature dictionary, finite candidate registry, checkpointed fold trials, selected and all-candidate predictions, feature-group ablations, trading ledgers/cost sensitivity, rule diagnostics, charts and an interpretation. Test causality, timing, purging, label barriers and original-snapshot integrity. Independently check results. Report any apparent improvement with sample counts and the already-inspected-history limitation. A new live/paper period is required for genuine prospective validation.
