# Post-hoc RSI neighborhood follow-up

Recorded 2026-11-06 04:49 UTC, before computing the additional outcomes below.

This follow-up was requested after examining round-two results. The center was chosen because `rsi2_below10_trend0_fixed3` appeared favorable in previously inspected history. Every result is exploratory. Neither 2026 nor any other part of this history is an untouched test for this follow-up. No neighboring winner will be selected or promoted.

The fixed center is Wilder RSI(2) below 10 at the completed regular close, no trend filter, entry at the following regular open, and exit at the close of the third held session. Use the existing tested long-only simulator, one position at a time, full-capital compounding and its corporate-boundary exclusion. All indicators use the full round-two source history before clipping execution to January 1, 2023 through November 5, 2026.

Run the entire neighborhood: RSI periods 2 and 3, thresholds 5, 10 and 20, and fixed holding periods 1, 3 and 5 sessions. This yields 18 configurations, all at 10 basis points per side. Report every configuration, trade count, win rate, return and drawdown. Keep the center fixed regardless of which neighboring result looks best.

For the center only, test costs of 0, 5, 10, 25 and 50 basis points per side. Save every center trade and daily-equity ledger. This is one continuous simulation over the entire period, with positions allowed to carry across quarter and year boundaries. The main round-two rule replay restarted at quarterly boundaries, so its trade count and return may differ.

Report yearly center returns from the continuous daily marked-equity curve and trade-entry/exit counts. Measure concentration by omitting the largest percentage-return winning trade from the product of the recorded net trade returns while holding all other trades fixed. This is an arithmetic concentration diagnostic, not a rerun of the strategy, a new counterfactual path, or a reallocation to other signals. Save the five largest winning trades and also show the product with those five removed as a secondary concentration diagnostic.

Compare the same-period buy-and-hold convention from the existing benchmark helper at 10 basis points per side, including its explicit warrant-boundary cash/reentry treatment. It is price-only and excludes distributions and cash interest.

Create a neighborhood heatmap and center equity/cost/year/concentration figure, with a standalone PDF. Independently verify ledger products, terminal equity, next-open entry timing, fixed holding endpoints and raw exit fills. Hash the already completed v1 and round-two research source/data artifacts before and after. Do not change their code, models, selections or reported outcomes.
