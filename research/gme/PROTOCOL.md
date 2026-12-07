# GME direction and price-target research protocol, version 1

Recorded before fitting or inspecting new model results on 2026-11-06 UTC.

## Question and standard of evidence

Can completed daily price, volume, Wilder RSI, volatility, and market-relative features improve forecasts of GME direction and large upward moves? Measure training fit separately from chronological out-of-sample performance. Do not promise 100% forecasting accuracy. Show prediction coverage, uncertainty, class balance, costs, failed trials, and regime dependence.

Prior conversations already examined GME's 2026 prices. The final historical test is therefore a newly locked evaluation period, not a claim that the analyst has never seen these market outcomes. A truly prospective test begins after this research is frozen.

## Data and timing

Download fresh daily GME and SPY bars from Yahoo's chart feed and VIX from Cboe. Archive exact bytes, source URLs, retrieval times, and hashes in this repository. Use 2019 onward for indicator warmup; scored signal dates begin 2020-11-05 and end at the last completed session, at most 2026-11-05 for this snapshot. Retain split-adjusted share-price OHLC. Do not silently convert price returns to total returns using adjusted-close ratios. Exclude incomplete bars. Verify split and warrant corporate actions against issuer/OCC sources and flag the 2025-10-03 warrant adjustment boundary.

Features use information available after the signal day's regular close. No later opening price, future market return, revised regulatory record, or future option chain is an input. Yahoo and Cboe history downloaded today is not a historical revision archive; record this limitation. Historical VIX close can settle after equity close; signal generation is after all daily source closes, with entry at the next regular open.

All target windows spanning the warrant boundary are excluded from the primary price-only study. No synthetic warrant return is inserted. Results exclude distributions and cash interest. Historical SEC fails, short interest, insider filings, options positioning, and settlement-cycle theories remain a separate evidence track until publication/availability times and matching coverage are established. No contemporaneous use of a later-published balance.

## Targets fixed before fitting

1. `direction_1`: next regular close above next regular open, predicted after today's close.
2. `direction_5`: fifth following regular close above next regular open.
3. `close_direction_1`: next regular close above today's close. This includes an overnight move that a next-open entry cannot capture.
4. `pop_5`: at least one regular-session high in the next five sessions reaches 110% of the next session's opening price. Touch and closing outcomes remain distinct.

Exactly flat outcomes count as not-up, with their frequency reported. Five-session windows overlap for forecast scoring; block-bootstrap uncertainty and separate non-overlapping execution prevent treating them as independent trades. Daily OHLC cannot determine the within-bar order of touches.

Price forecasts predict the next and fifth following closing return relative to today's close, plus 10th/50th/90th percentile bounds. Evaluate absolute error, pinball loss, interval coverage and width against trailing empirical and zero-return baselines. A forecast interval is not a guaranteed trading range. Separately document realized future highs/lows and the +10% touch event.

## Chronological fitting and selection

- Initial fitting history: signal dates 2020-11-05 through 2022-12-30.
- Development walk-forward: 2023, 2024, and 2025, with quarterly expanding outer test blocks.
- Inner parameter selection: three chronological splits within each available training period. Purge every training row whose label end is on or after the next test block's first signal date. Scaling and all fitted transforms use training rows only.
- Candidate families: a training-prevalence baseline, regularized logistic regression, shallow histogram gradient boosting, and constrained random forests. Two feature sets compare GME-only information against GME plus SPY/VIX. Include finite parameter and trailing-window variations, all recorded in the candidate registry and trial log.
- Primary candidate selection: smallest mean inner-validation Brier loss. Report accuracy, balanced accuracy, log loss, precision/recall and calibration alongside it. Ties favor simpler configurations. Report always-up, always-down, previous-move and reversal baselines independently.
- Fixed confidence thresholds for coverage diagnostics: 0.50, 0.55, 0.60, 0.65, 0.70, 0.80, 0.90. No threshold selection on the final test. Any trading threshold must be selected using development predictions and frozen before final evaluation.
- Final test: 2026-01-01 through the completed snapshot, after configuration/threshold freeze. Fit once using pre-2026 information; no 2026 label informs that frozen model. Separately report the quarterly development walk-forward results.
- If another research round follows final-test inspection, label it exploratory and require a new prospective test. Do not rename a reused test set as unseen.

A deliberately unconstrained decision tree will demonstrate training memorization. It is an educational control, not a selected trading model. A shuffled-label negative control will check whether the validation pipeline manufactures an apparent edge.

## Execution and hypotheses

Backtest shares with next-session-open entries, one long position at a time, fixed one- or five-session holding periods, and daily marked equity. Short predictions are scored for direction but do not imply borrow availability. Primary execution assumes 10 basis points cost per side; show 0, 5, 10, 25 and 50 basis points per side sensitivity. These are assumptions, not measured historical spreads.

Three simple comparison hypotheses are fixed before tests: prior-20-session breakout with volume confirmation; pullback within an EMA uptrend; reversal after a large decline with oversold RSI. Tune only a small declared grid in development, record every attempted combination, and freeze before final testing. When using ATR stops/targets, fill gaps through stops at the opening price and use stop-first when a daily bar crosses both barriers. Report ambiguous-bar counts. No options P&L is inferred from share-price movements.

Trade metrics: trade count, net return, win rate, average net trade, profit factor, daily-equity drawdown, exposure and daily Sharpe, with no overlapping capital. Compare buy-and-hold and simple rules on matching periods and corporate-action treatment. A profitable selected backtest alone is insufficient evidence of predictive skill.

## Evidence checks and artifacts

Test feature invariance to appended/altered future rows, label alignment, complete windows, Wilder smoothing, prior-volume denominators, date/price validation, purged splits, final-period isolation, and execution corner cases. Retain every trial and out-of-sample prediction. Produce an event catalogue, yearly/regime summaries, data audit, calibration/coverage plots, training-versus-test charts, price-target coverage, equity/cost sensitivity, a readable report, and a continuation log.

Report 95% block-bootstrap intervals as descriptive uncertainty, not a correction for all model-selection bias. Examine sensitivity excluding 2021 and 2024 separately, without deleting those episodes from the main historical record. Check class frequency and performance by year. A model must beat appropriate baselines and show stable later-period performance before being described as useful. Research may conclude that no deployable edge was established.

Concrete sensitivity specification, recorded before development fitting: use the fixed market-feature logistic model with C=0.1 in quarterly walk-forward fits, compare full training history against fits excluding 2021 or 2024 (including labels ending in the excluded year), and retain all development test outcomes. This diagnostic does not select a new model. The execution search uses 16 rule configurations and fixed probability grids, requires at least 30 trades, at least five trades per represented calendar year, positive mean net trade return and drawdown no worse than 30%, then ranks eligible policies by daily-equity Sharpe. If no policy passes, freeze a cash/no-trade policy. These gates are research choices, not a guarantee of live performance.

The positive-pop trading grid is 0.10, 0.20, 0.30, 0.40 and 0.50 because the event base rate differs from directional classes. Directional long-entry grids use 0.50, 0.55, 0.60, 0.65, 0.70, 0.80 and 0.90. These positive-entry thresholds differ from two-sided confidence/abstention diagnostics, which also include confident negative predictions.

## Sources

- [Scikit-learn TimeSeriesSplit](https://scikit-learn.org/stable/modules/generated/sklearn.model_selection.TimeSeriesSplit.html): chronological folds and train/test gaps.
- [Bailey et al., The Probability of Backtest Overfitting](https://www.davidhbailey.com/dhbpapers/backtest-prob.pdf): selection bias from repeated backtest searches.
- [SEC fails-to-deliver data](https://www.sec.gov/data-research/sec-markets-data/fails-deliver-data): balance interpretation and publication constraints.
- [FINRA equity short interest](https://www.finra.org/finra-data/browse-catalog/equity-short-interest): reporting and publication timing.
- [Cboe VIX historical data](https://www.cboe.com/tradable_products/vix/vix_historical_data/): market-volatility context.

