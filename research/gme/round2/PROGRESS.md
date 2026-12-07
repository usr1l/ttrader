# Round 2 continuation log

Status: completed. Read `report/REPORT.md` for the findings. User requested more online research, trading methods, parameter experiments, and additional useful inputs. All first-study artifacts are preserved. Do not rerun its final test or relabel 2026 as unseen.

Plan: primary-source research; extra-source download and causal feature groups; explicit finite parameter/target registry; chronological inner/outer replay; evaluate feature additions and methods; preserve negative results; charts/report; independent audit.

Research supports testing return decomposition, fast reversal, liquidity proxies, volatility structure and market-adjusted residuals, with applicability caveats. Added XRT/IWM/VIX9D/VIX3M source downloads to test genuinely different market information. SEC/FINRA/options/catalyst features remain conditional on historical publication provenance.

Work ownership: root owns models/experiment orchestration and final assessment; round2_data_features owns new data/features; round2_rules owns barrier labels and rule registry; round2_sources owns primary-source notes/downloads and later figures. All new modules live under `backend/app/research/gme/round2/`; all outputs under this directory. Original data/model/source hashes must continue to match.

Protocol recorded before fitting. Next finish focused tests and run the replay. Context continuation should inspect checkpoint completion markers before restarting a long run.

Preflight completed:73 tests passed in114.49s; an additional orchestration mutation case was added after that collection and the full13-case orchestration file passed separately. Unique new cases now total74. Original frozen hashes still match. Audit caught and fixed the study-start slice (2019 is indicator warmup only) and added raw/provenance fingerprints plus end-of-run integrity verification before any real fit.

Extra-data snapshot20261106T042749726333Z contains XRT/IWM/VIX9D/VIX3M, each1,973 rows throughNov5 with no missing GME dates. There are64 features, eight feature sets,42 classifier configurations, two inner selection objectives, five targets,40 rule configurations and16 outer quarters. All observations are previously inspected historical data. Primary-source papers and Cboe methodology are archived with hashes in references/.

Next launch `OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 .venv/bin/python -u -m app.research.gme.round2.experiments --root ..` from backend. Output goes to replay.log. Quarter checkpoints under blocks/ permit resumption only with identical inputs. Expected classification inner evaluations:10,080; outer candidate evaluations:3,360. No new untouched-test claim is permitted.

## Completed replay

Replay completed at 2026-11-06 04:44:28 UTC. All 16 quarters, 10,080 inner evaluations, 3,360 outer candidate evaluations and 160 objective-specific selections are saved. The original freeze and all 21 new input fingerprints match. Source code under round2 is now part of the completed experiment; do not silently alter it and reuse its metrics.

Assessment shows no added feature family improved pooled Brier loss at both 252- and 504-observation windows for any target. Gap decomposition improved pop/barrier probability loss at252 only, with intervals spanning zero and reversals at504. All-input and external-data additions worsened matched pooled losses. Baseline logistic models benefited more consistently from504 observations and stronger regularization (C=0.01); they still do not establish a deployable edge over class-frequency baselines.

Selected next-session accuracy:50.26% across963 observations. Brier-selected five-session direction:53.30% across955. Pop Brier-selection:77.59% accuracy versus77.70% prior252, with9 true positives out of213 positive windows. Adaptive earlier-data rule selection returned-3.48% over60 trades with25.05% drawdown. All outcomes are exploratory inspected history, not a new holdout.

## Explicit post-hoc RSI follow-up

Recorded `report/RSI_FOLLOWUP_PROTOCOL.md` before an18-configuration neighborhood check. The center was chosen after viewing main rule results: RSI(2)<10, no trend filter, next-open entry, fixed three-session exit. Follow-up continuous execution differs from the main quarter-flat convention. No neighboring winner was selected.

Center at10bps per side: +44.08%,78 trades,53.85% win rate,23.51% drawdown,24.25% exposure. Year returns:2023 +21.55%,2024 +30.41%,2025 -7.24%,2026 throughNov5 -2.02%. Costs0/5/10/25/50bps give +68.40/+55.76/+44.08/+14.02/-22.80%. Omitting the largest winner while other returns remain fixed leaves+18.07%; omitting the largest five leaves-25.10%. Twelve of18 neighbors were profitable at10bps, with a wide return range. No prospective validation is claimed.

## Artifacts and verification

`report/REPORT.md` is the main entry. Eight figures and an eight-page PDF are in `report/`; two RSI figures and a two-page PDF are in `report/rsi_followup/`. Source references, raw/processed data, definitions, every trial/prediction, execution ledgers, paired ablations and controls remain saved, approximately70MB for this round.

`final_tests.log`:74 tests passed in102.05 seconds. Independent main audit reconstructed hashes, all target labels/ATR, all10,080 purged windows,160 selections and1,797 cost-10 model trade fills. It documented a CSV floating-point tie rereading caveat; original per-block round-trip values and exact integer correct counts reproduce every stored winner. No fitted result changed. Separate RSI audit reconstructed all78 trades, daily equity, yearly returns, costs, concentration and warrant-aware benchmark directly from raw prices. Both audit JSONs report success.

No original frozen artifacts, production APIs, frontend, existing model integration, orders, commits or deployment were changed. Work is local and uncommitted. Research round completed; any next model study must acknowledge prior inspection of these outcomes and seek new prospective evidence.
