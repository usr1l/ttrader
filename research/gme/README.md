# GME reproducible research

This directory contains the source manifests, research protocol, experiment records, and reports for the GME direction/price-target study. It does not replace the application's existing trainer or place trades.

Start with the completed [report](report/REPORT.md), [research charts PDF](report/research_charts.pdf), [full-history charts](final/descriptive/descriptive_charts.pdf), and [independent audit](report/independent_audit.json). The [protocol](PROTOCOL.md), [progress log](PROGRESS.md), and [sources](SOURCES.md) preserve the research process.

Provider data and downloaded papers stay local. The [input inventory](local-inputs.json) lists paths, original URLs where available, byte counts and SHA-256 hashes for the archived inputs. The study source registers link to the original providers and authors. Provider downloads can change after an experiment. [Yahoo Finance data sources](https://help.yahoo.com/kb/SLN2310.html) · [Cboe terms](https://www.cboe.com/terms/)

## Reproduce and inspect

Use the existing backend environment. The archived experiment is complete and frozen. **Do not run its download or fitting commands in place.** The sequence below describes a fresh experiment in a separate checkout containing the source code and protocol; it starts from that checkout's repository root. For an exact reproduction, supply matching processed source files from the input inventory and skip the download command. A fresh download can contain revisions and constitutes a different source snapshot.

```bash
backend/.venv/bin/pip install -r research/gme/requirements.txt
cd backend
OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 .venv/bin/python -m app.research.gme.data --root ..
OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 .venv/bin/python -m app.research.gme.descriptive --root ..
OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 .venv/bin/python -m app.research.gme.study develop --root ..
OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 .venv/bin/python -m app.research.gme.study freeze --root ..
OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 .venv/bin/python -m app.research.gme.study final --root ..
OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 .venv/bin/python -m app.research.gme.assessment --root ..
OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 .venv/bin/python -m app.research.gme.benchmarks --root ..
OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 .venv/bin/python -m app.research.gme.diagnostics --root ..
OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 .venv/bin/python -m app.research.gme.plots --root ..
```

The archived experiment is intentionally protected against replacement. Do not refresh its processed data after freezing, overwrite its final evaluation, or change parameters and call the same test unseen. To repeat exactly, copy the archived raw/processed data and protocol into a separate checkout or explicitly versioned study directory preserving the `research/gme` layout. Do not download fresh data into that reproduction. A new download is a new source snapshot and may contain revisions.

Development writes one checkpoint per quarter and resumes only with matching data/source fingerprints. Final evaluation verifies source, data and serialized-model hashes, uses already fitted models, and refuses an existing `final/` directory. Only load the locally generated `frozen_models.pkl`; it is a Python pickle, not an interchange format for untrusted models.

## Artifacts

In a local run, `data/raw/` holds downloaded bytes alongside the tracked retrieval manifests. `data/processed/` holds validated prices; `data/audit.json` records coverage, exclusions and corporate actions. `data/processed/features_targets.csv` is a transparent derived table; the pipeline recomputes it from processed prices instead of trusting it as an input.

`development/blocks/` records all inner tuning trials, outer predictions, training/test metrics and quantile forecasts. Aggregated CSVs, controls, year-exclusion sensitivities, rule tests and trading-threshold trials remain available alongside failed configurations. `freeze.json` records the pre-final choices and hashes. `final/` holds the subsequently opened test and cost-adjusted trade/equity ledgers. `report/` contains aggregate metrics, uncertainty summaries, charts, and the interpretation.

The study predicts completed regular-session outcomes from information available after the preceding session. It uses split-adjusted share prices, excludes distributions, and removes windows spanning the warrant ex-date. A next-session closing price forecast includes overnight changes; a next-open trade cannot capture those changes. The distinct targets remain separately labeled.

SEC FTD balances, short interest, insider transactions and options positioning are not validated model inputs in this experiment. Historical publication times, revisions, contract adjustments and paid-data coverage require separate work. Current free option snapshots cannot reconstruct six years of executable historical option quotes.

The final historical period was previously discussed in the investigation. The code protects it from this experiment's fitting and tuning; it does not erase prior analyst familiarity. Prospective paper observations remain necessary before any live-trading claim.

The diagnostic protocol was recorded before final opening. A fresh experiment must similarly record its diagnostic specification before running `study final`; the diagnostics command checks that timestamp. It cannot be added later and represented as predeclared. The archived diagnostic results are explicitly rejected-policy counterfactuals, not enabled trading policies.

Verification from `backend`:

```bash
OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 .venv/bin/python -m pytest tests/test_gme_*.py -q
```

Recorded completion: 95 tests passed; 171 independent raw-data, target, metric, execution and fingerprint audit checks passed. All work remains local and uncommitted.
