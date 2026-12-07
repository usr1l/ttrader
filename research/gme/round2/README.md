# Additional GME parameters and methods

Read the [report](report/REPORT.md), [eight-page chart PDF](report/round2_charts.pdf), and [RSI neighborhood PDF](report/rsi_followup/rsi_followup_charts.pdf). The [protocol](PROTOCOL.md), [primary-source notes](SOURCES.md) and [progress log](PROGRESS.md) document choices and timing.

This is an exploratory replay of previously inspected history, including2026. It does not supply a second untouched holdout. V1 remains frozen and unchanged. New files are isolated under `backend/app/research/gme/round2/` and this artifact directory.

## Reproduction

The experiment is complete and refuses overwrite. Reproduce in a separate checkout using local copies matching the [input inventory](../local-inputs.json) for the base and extra source snapshots, the original v1 freeze/model artifacts, and the exact source versions. Keep the completed round-two outputs as evidence; start a separate output copy without its completed-run markers/metadata. Do not delete or overwrite the archived original. An updated download can contain revisions and is a different data snapshot.

From backend, the fitting command for a fresh, explicitly versioned experiment is:

```bash
OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 .venv/bin/python -m app.research.gme.round2.experiments --root ..
```

The command checks v1 hashes, records new raw/processed/provenance/source hashes, writes quarterly checkpoints, selects only from earlier completed labels and verifies input hashes again at completion. `run_metadata.json` fingerprints use absolute paths; a separate checkout needs newly recorded metadata rather than resuming copied metadata from another path. Exact package versions are recorded in `environment.json`.

Postprocessing, which never fits models:

```bash
OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 .venv/bin/python -m app.research.gme.round2.assessment --root ..
OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 .venv/bin/python -m app.research.gme.round2.plots --root ..
```

The post-hoc RSI script and independent audits are preserved under `report/` with their own protocols/output guards. They must not be represented as pre-test model selection. Inspect their command-line interfaces before reproducing in a separate destination. The main study uses quarter-flat rule execution; the RSI follow-up explicitly uses continuous execution across quarters.

Checks from backend:

```bash
OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 .venv/bin/python -m pytest tests/test_gme_round2_*.py -q
```

Recorded outcome:74 tests passed in102.05 seconds. Full proof records include `final_tests.log`, `report/independent_audit.json` and `report/rsi_followup/independent_audit.json`. Work remains local and uncommitted. No live orders were placed.
