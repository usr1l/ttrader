# GME round 2: additional parameters and methods

Data through November 5, 2026. All results are exploratory replays of already inspected history. The first study remains unchanged. No new untouched test or validated live signal is claimed.

## Findings

The most useful parameter changes in this round were stronger regularization and longer fitting windows. Adding more indicators generally worsened probability forecasts. The matched feature comparisons found no added family that improved pooled Brier loss across both tested windows for any target. This concerns the tested models and data, not every possible use of those inputs.

A simple RSI(2) reversal rule warrants a separate prospective hypothesis, but its recent performance and cost sensitivity weaken the historical result. It generated a 53.8% win rate, far from near-perfect prediction. No method is promoted for live trading.

## What was added

Downloaded four additional histories: the XRT retail ETF, IWM small-cap ETF, VIX9D and VIX3M. Each contains 1,973 source observations and aligns with the GME dates. The feature matrix expanded from 24 to 64 columns, with complete coverage across the 1,507-session six-year window after indicator warmup. Sources, timestamps, raw bytes and hashes are archived under `round2/data`.

The 40 additions form six groups:

- Overnight versus intraday returns, their recent sums, and gap-reversal frequency.
- Wilder RSI(2)/RSI(5), return streaks and today's return percentile against the preceding 100 sessions.
- Candle bodies/wicks, range compression, short/long volatility, Parkinson range volatility and downside variation.
- Volume acceleration, relative dollar volume, an Amihud-style liquidity proxy and signed relative volume.
- Prior-estimated SPY beta/intercept and market-adjusted GME residual shocks.
- XRT/IWM returns and VIX9D/VIX/VIX3M term-structure ratios.

Published research motivates these hypotheses. It does not demonstrate a transferable GME edge. The overnight/intraday study uses a different opening-price convention; the residual-momentum paper studies longer-horizon portfolios. Parkinson volatility omits overnight jumps. Our Amihud proxy inherits the unresolved historical price/volume adjustment caveat. [Lou, Polk and Skouras](https://personal.lse.ac.uk/polk/research/TugOfWar.pdf), [Amihud](https://archive.nyu.edu/jspui/bitstream/2451/27420/2/S-AM-00-10.pdf), [residual momentum](https://repub.eur.nl/pub/22252/ResidualMomentum-2011.pdf), [source notes and archived papers](../SOURCES.md).

Tomorrow's gap never enters today's prediction. Final Cboe term-index readings are evening inputs for next-open decisions. Existing range_location already represents internal bar strength; it was not duplicated under a different name.

## Experiments and timing

The finite search contains 42 classifier configurations, two selection objectives, five targets and 16 quarterly outer periods during 2023-2026. It logged 10,080 purged inner evaluations and 3,360 outer candidate evaluations. Logistic, histogram-boosting and nearest-neighbor models vary fitting windows, regularization, feature groups and recency weighting. Accuracy-based selection is compared directly with Brier-loss selection. Baselines include recent class frequencies rather than only a static 50/50 prediction.

The extra target asks whether a +2 ATR target executes before a -1 ATR stop within five sessions, entering at the next open. Daily bars crossing both barriers use stop-first treatment; opening gaps follow the same rules as the tested simulator. The complete five-session end date governs purging even when a barrier exits earlier. This event is distinct from a generic +10% high touch or a positive closing return.

Within each chronological replay, all fitting, transformations and parameter selection use earlier outcomes only. Historical design choices were informed by the earlier study, including 2026. Mechanical leakage checks cannot remove that broader research-selection bias. The quarterly-updated models also differ from the first study's fixed 2026 model, and cross-year forecast windows are now retained with correct purging. Use the paired, same-date feature comparisons to assess additions, rather than attributing every first-to-second-study difference to new features. [Protocol](../PROTOCOL.md), [candidate registry](../candidate_registry.json).

## Which extra inputs helped?

Gap decomposition gave the clearest limited hint for event targets with a 252-observation training window. Adding that group reduced +10% touch Brier loss from 0.1924 to 0.1873, and target-before-stop loss from 0.2063 to 0.2006. Both descriptive block-bootstrap intervals include zero. Both effects reversed with the 504-observation window. The pop improvement was positive in 2023 and 2025, negative in 2024 and 2026.

Fast-reversal inputs slightly improved next-close direction probability loss at the 504 window, by 0.0011, with an interval spanning zero. The benefit concentrated in 2024 and failed to persist across the shorter window. This does not establish a reliable RSI/streak forecasting feature.

The added liquidity, residual and external-market groups failed to improve pooled Brier loss in the matched comparisons. Combining every new input worsened loss for all five targets at both fitting windows. It also worsened all five at the stronger C=0.01 setting when comparing baseline versus all inputs at 504 observations. More variables did not supply more demonstrated forecasting information in these tests.

![Paired feature comparisons](figures/paired_feature_ablations.png)

## Parameters that mattered more consistently

For the original feature set with logistic C=0.1, expanding the training window from 252 to 504 observations reduced pooled Brier loss for all five targets. Five-session directional loss fell from 0.2947 to 0.2634. These are comparisons across the same forecast dates; a lower Brier value is better.

With 504 observations, reducing C from 0.1 to 0.01, which increases regularization, improved loss for all five targets again. Five-session directional loss became 0.2533, still slightly worse than the recent-frequency baseline's 0.2524. The fixed C=0.01 model's five-session direction accuracy was 53.9%, versus 52.6% for that baseline. Its pop probability loss improved relative to prevalence, but its 77.5% classification accuracy still did not exceed the 77.7% prevalence classifier.

These findings favor controlling model flexibility. They do not establish that 504 observations or C=0.01 will remain optimal. Those fixed-model comparisons were inspected after the replay and do not create a new selected strategy.

Fitting windows count eligible labeled observations. Excluded corporate-action windows can therefore make them span slightly more trading sessions than the numeric window length.

## Selected-model and rule results

Across 963 one-session forecasts, accuracy-selected next-open-to-close direction scored 50.3%. Across 955 five-session forecasts, Brier-selected direction scored 53.3%, compared with 52.6% for recent prevalence. Selecting directly for accuracy reduced five-session accuracy to 49.4%, illustrating selection instability.

The Brier-selected pop model scored 77.6% accuracy against 77.7% for recent prevalence. It identified only 9 of 213 positive windows at threshold0.5. The target-before-stop prevalence baseline scored 80.1% while making no positive calls; its accuracy therefore does not establish useful target timing.

Execution enters at the next regular open, permits one long position, and marks equity daily. At the primary assumed cost of 10 basis points per side, both next-session model selectors lost money, as did both five-session directional selectors. Their forecast accuracy did not translate into a profitable rule. The added target-before-stop accuracy selector gained only 1.3% with 33.2% drawdown; its Brier selector lost 19.8%. These results cover the full replay, not annual returns.

Forty fixed RSI, Bollinger-deviation, completed-gap and breakout rules were evaluated. Choosing among them each quarter using only earlier execution results produced **-3.5% over 60 trades**, with **25.0% drawdown**. All earlier training gates and rejected cases remain saved. The adaptive rule begins each quarter flat and skips entries whose planned holding period cannot finish in that quarter.

## Follow-up: RSI(2) below10, three-session hold

The fixed RSI(2)<10 rule looked more promising in the retrospective rule comparison, so an explicitly post-hoc diagnostic examined it continuously across 2023-2026. This choice already used inspected outcomes. It is a hypothesis for future paper observation, not a newly validated winner.

The center rule observes RSI after the close, enters at the next open, and exits at the third session's close. It uses no trend filter and no protective stop in this fixed-hold version. At 10 basis points per side it produced **+44.1% over 78 trades**, **53.8% wins**, **23.5% maximum drawdown**, and **24.2% session exposure**. The comparison buy-and-hold returned +48.7% with 62.9% drawdown, using the disclosed warrant-boundary cash/reentry convention. Interest and distributions are excluded.

The recent years were weaker: **-7.2% in 2025** and **-2.0% in 2026 through November5**, after +21.6% in 2023 and +30.4% in 2024. Increasing assumed costs to 25 basis points per side leaves +14.0%; at 50 basis points it loses 22.8%. These are modeled cost scenarios, not measured historical spreads.

Twelve of 18 nearby settings were profitable at the primary cost, but returns ranged from -29.0% to +100.8%. No neighboring winner was selected. Omitting the largest winning trade from the recorded return product leaves +18.1%; omitting the five largest leaves -25.1%. This measures concentration while holding the other trades fixed; it is not a new simulated path or proof that profitable tail trades are illegitimate.

Continuous execution yielded 78 trades, whereas the earlier quarter-reset version had77. The two simulations should not be silently combined. [Follow-up protocol](RSI_FOLLOWUP_PROTOCOL.md), [full neighborhood and ledgers](rsi_followup/summary.json), [follow-up PDF](rsi_followup/rsi_followup_charts.pdf).

![RSI follow-up](rsi_followup/center_robustness.png)

## What remains worth investigating

RSI(2), gap/intraday decomposition, fitting-window length and regularization are concrete candidates for a fixed prospective experiment. The evidence supports monitoring their behavior and measuring execution quality, not assuming a dependable pop signal. The broad external indicators and larger feature sets currently lack consistent incremental benefit in these tests.

Publication-timed SEC filings, earnings catalysts, actual short-interest releases, options IV/skew/open-interest changes, and intraday order/volume information could add information beyond daily prices. Their historical availability must be established first. FTD balances dated by settlement and current option snapshots cannot simply be inserted as if traders already knew them. These remain documented candidates, not tested causal explanations. [SEC APIs](https://www.sec.gov/search-filings/edgar-application-programming-interfaces), [FINRA publication calendar](https://www.finra.org/filing-reporting/regulatory-filing-systems/short-interest), [SEC FTD specification](https://www.sec.gov/data-research/sec-markets-data/fails-deliver-data).

## Verification and artifacts

All **74 focused round-two tests passed**. Independent recalculation verified all source hashes, 10,080 purged training windows, 160 selector choices, every target label, and 1,797 trade fills in the primary-cost model ledgers. The audit documented one CSV floating-point tie issue: original per-block values and exact integer correct counts reproduce the stored winner. No model selection or replay output was changed to resolve it.

The first study's frozen data, source and model hashes remain unchanged. This round retains the extra sources, 64-feature definitions, parameter registry, failed trials, selected/all-candidate predictions, 420 paired ablation rows, trade ledgers, eight main figures, two RSI figures and both PDFs. No live strategy, API, or frontend behavior was changed.

A separate RSI audit reconstructed all78 trades and daily equity directly from raw prices, including yearly returns, all five cost scenarios, concentration calculations and the warrant-aware benchmark. It confirmed one trade crosses a year boundary, explaining the continuous-versus-quarter-reset distinction.

[Main charts PDF](round2_charts.pdf), [assessment JSON](assessment.json), [independent audit](independent_audit.json), [RSI independent audit](rsi_followup/independent_audit.json), [progress log](../PROGRESS.md), [reproduction notes](../README.md).
