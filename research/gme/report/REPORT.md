# GME direction and price-target study

Completed-session data through November 5, 2026. Research performed November 6 UTC. Frozen historical test: 2026. Status: no deployable forecasting edge established.

## Finding

The models could memorize training outcomes, but they did not predict later directional moves reliably. The frozen test produced 50.5% next-open-to-close accuracy, 53.4% five-session entry-to-close accuracy, and 49.1% next-close-versus-current-close accuracy. Simple constant-direction predictions scored 53.8%, 52.9%, and 50.5%, respectively, when always predicting up. These constant strategies were recorded before evaluation; this comparison does not select their favorable direction after the fact for deployment.

The five-session model improved accuracy by only one observation over always-up (111 correct versus 110, out of 208). Its probability loss was worse than a trailing historical-frequency forecast. No direction model demonstrated a stable improvement in probability quality. No tested trading policy passed the development requirements. The frozen policy remains **NO_TRADE**.

An unrestricted decision tree achieved **100% training accuracy** on every target. Its later directional accuracy was 49.2% to 53.5%. That establishes how easily perfect backfitting can coexist with weak forecasting in this dataset. It does not establish that all possible GME forecasting methods must fail.

![Training and test accuracy](figures/accuracy_stages.png)

## Data and verified observations

The fresh source snapshot contains 1,973 complete GME/SPY sessions from January 2, 2019 through November 5, 2026. The requested six-year study contains 1,507 signal dates starting November 5, 2020. Earlier data supplies indicator warmup. All 24 market-feature inputs have coverage in the study period. Original downloads, retrieval times, URLs, SHA-256 hashes, processed prices, actions and exclusions are retained in [the data audit](../data/audit.json).

Prices use Yahoo's split-adjusted OHLC and exclude distributions. The issuer confirms split-adjusted trading from July 22, 2022. The warrant ex-date was October 3, 2025; distribution on October 7 is a different event. The primary study excludes one one-session label and five five-session labels spanning that boundary. It does not invent a warrant value. Historical volume stays exactly as supplied by Yahoo; independent primary confirmation of its volume-adjustment convention was unavailable. [GameStop split announcement](https://investor.gamestop.com/news-releases/news-details/2022/GameStop-Announces-Four-for-One-Stock-Split-07-06-2022/default.aspx), [issuer warrant FAQ](https://s205.q4cdn.com/272884106/files/doc_downloads/2025/09/Warrant-Dividend-FAQs.pdf).

Across 1,497 complete five-session windows, 430 touched 10% above the next opening price, but only 224 finished at least 10% above it. In 206 windows, the price touched the target and subsequently finished below it. These are overlapping forecast windows. A retrospective greedy selection produces 128 disjoint pop windows, which are not claimed to be independent economic events. The full catalogue retains both successes and failures. [Full-history catalogue and charts](../final/descriptive/descriptive_charts.pdf).

## Method and evaluation

Signals use completed daily information, including Wilder RSI(14), Wilder ATR, volume divided by the preceding 20-session average, short- and medium-term returns, EMA distances, prior-range breakouts, volatility, SPY-relative returns/correlation, and VIX. Same-day final VIX is available for an evening decision followed by next-open execution. No later opening price is an input.

Initial fitting starts with November 2020 through 2022. Development evaluates 12 expanding quarterly blocks during 2023 through 2025. Every inner split excludes training labels whose outcome ends on or after the next validation block begins. Imputation and scaling fit on training rows only. This protects multi-session targets from crossing train/test boundaries. [Scikit-learn chronological splitting documentation](https://scikit-learn.org/stable/modules/generated/sklearn.model_selection.TimeSeriesSplit.html).

The finite search compared 15 classification configurations for each of four targets: historical prevalence, regularized logistic regression, constrained random forests, and shallow histogram gradient boosting. It compared GME-only features with GME plus market features and included two trailing-window variants. There are 2,160 logged inner classification evaluations, 720 outer candidate evaluations and 216 quantile-selection fold evaluations, plus separately recorded final pre-test selection. These are repeated comparisons on shared observations, not independent experiments. The primary selection criterion is Brier loss; accuracy is reported separately. All failed configurations remain in the logs.

The models and trade gates were frozen at 03:46:27 UTC on November 6. All final training labels end on or before December 31, 2025. The 2026 model remains fixed throughout its final test; development refits quarterly. The final period tests that frozen model, not a retrospectively updated 2026 strategy. Source/data/model fingerprints remain unchanged. [Protocol](../PROTOCOL.md), [freeze record](../freeze.json).

The analyst had previously discussed 2026 prices. This test was isolated from this experiment's parameter selection, but it is not a claim of an entirely unfamiliar historical period. A prospective test is still required. Repeatedly redesigning a model after inspecting a test makes that period part of development. [Bailey et al., backtest overfitting](https://www.davidhbailey.com/dhbpapers/backtest-prob.pdf).

## Direction and pop results

Next-open-to-next-close direction: 107 of 212 forecasts correct, or **50.5%**. The descriptive 95% moving-block interval is 45.3% to 57.1%. Always-up scored 53.8%. The selected model's Brier loss was 0.2588; trailing-252 training prevalence scored 0.2507, where lower is better.

Next-open-to-fifth-close direction: 111 of 208 correct, or **53.4%**. The descriptive interval is 46.6% to 67.8%. Always-up and the trailing-prevalence classifier scored 52.9%. Selected-model Brier loss was 0.2583 versus 0.2492 for trailing prevalence. Five nonoverlapping starting-offset samples contain only 41 or 42 observations each and yield 45.2% to 58.5% accuracy.

Next-close-versus-current-close direction: 104 of 212 correct, or **49.1%**. The descriptive interval is 43.9% to 55.7%. Always-up scored 50.5%. This target includes an overnight move that the next-open backtest cannot capture.

The +10% touch classifier scored **87.5%**, while always predicting no pop scored **88.5%**. At the standard 0.5 threshold it predicted two pops, both false, and missed all 24 positive windows. Balanced accuracy was 49.5%. Its Brier loss was 0.1444 versus 0.1040 for trailing prevalence. Its headline accuracy therefore provides no evidence of useful pop detection.

Confidence filtering did not rescue a general directional edge. The next-close model's predeclared 0.60 confidence slice scored 60.5% across 38 forecasts, covering 17.9% of the test. This is a diagnostic slice, not a newly validated trading rule selected from the final test. All thresholds, counts, positive-call precision and abstentions are retained in [coverage.csv](coverage.csv).

The intervals use 2,000 moving-block bootstrap resamples of 20 sequential observations. They are descriptive and do not correct every form of model-selection bias or nonstationarity. Small selected samples can give degenerate empirical intervals; counts must accompany them. They are not forward guarantees.

## Price targets

The one-session median closing-price forecast had mean absolute error of **1.87% of signal-day price**, approximately **$0.43** per forecast. Simply forecasting no price change scored 1.83% error. Its estimated 80% interval covered 83.5% of closes, with average width 6.48% of price.

The five-session selected method was the trailing empirical distribution. Its median forecast error was **4.24%**, approximately **$0.96**, effectively matching the unchanged-price baseline. Its estimated 80% interval covered 84.1% of closes, with average width 15.74% of price. These wide bounds describe future closing prices, not intraday highs/lows or guaranteed target execution.

The price-target models did not improve median accuracy over the simple baseline. Reasonable interval coverage alone does not establish a profitable direction or a precise price target. [Price-target metrics](price_targets.csv).

![Closing-price forecasts](figures/price_forecasts.png)

## Trading backtests and costs

The execution model enters at the next regular open, holds one long position at a time, marks equity daily, and charges an assumed cost per side. Five-session forecasts are not compounded as overlapping independent positions. ATR exits fill opening gaps through stops at the open and choose the stop first when a daily bar crosses both barriers. Borrow, options execution, interest and distributions are not modeled. Full-capital exposure is a simulation assumption, not a position-sizing recommendation.

All 16 predefined breakout, pullback and reversal configurations failed the development gates: at least 30 trades, at least five per year, positive mean net trade, and drawdown no greater than 30%. Some looked profitable but had few trades or substantial drawdowns. For example, the RSI-40 reversal produced 75% wins over 16 development trades, while a stricter reversal produced 100% over one trade. Those counts do not establish predictive reliability.

All four model-based trade policies also failed the gates. Five-session direction at threshold 0.5 returned approximately 103% in development, but produced only 22 trades and lacked the required yearly coverage. The study retained this result and rejected it under the rules fixed before testing. The gates are research choices, not universally established trading requirements.

A separate diagnostic specification was recorded before opening the final test. It forces the rejected policies at fixed thresholds, without changing the frozen NO_TRADE decision. At 10 basis points per side, the next-session policy lost **4.2%** over 87 trades; five-session direction gained **8.0%** over 21; next-close direction lost **22.8%** over 93; the pop policy at threshold 0.3 gained **12.8%** over 26. Buy-and-hold gained **16.8%** with 32.6% drawdown on the matching final period. Exposure differs, so these returns alone do not establish relative risk-adjusted skill.

Costs materially change the result. The next-session diagnostic gained 14.0% with zero assumed costs but lost 4.2% at 10 basis points per side. At 50 basis points, all four diagnostics lost money. Cost scenarios are assumptions, not measured historical opening spreads. The pop diagnostic exits after five sessions; it is not a take-profit-at-10% strategy. [Fixed diagnostic protocol](../DIAGNOSTICS_PROTOCOL.json), [trade/cost records](../final/rejected_policy_diagnostics/diagnostic_costs.csv).

![Rejected-policy counterfactuals](figures/rejected_policy_counterfactuals.png)

## Robustness, limits, and next method

Adding SPY/VIX produced mixed effects across model families and targets. Excluding 2021 or 2024 from fixed-logistic training changed outcomes without establishing consistent improvement in probability loss. Shuffled-label controls and the memorizing tree show why high fitted accuracy needs later-period evidence. Results do not support treating GME as an automatically predictable inverse-market trade.

This study did not test a causal swap, settlement or short-squeeze mechanism. SEC FTD files report delayed outstanding balances, not a timestamped list of new fails or their ages. FINRA short interest is also delayed, and current downloads can include revisions. The existing local normalized tables do not reconstruct historical publication vintages. These data therefore stay outside the validated feature set. Free current option snapshots cannot reconstruct historical executable option returns. [SEC FTD specification](https://www.sec.gov/data-research/sec-markets-data/fails-deliver-data), [FINRA short-interest publication calendar](https://www.finra.org/filing-reporting/regulatory-filing-systems/short-interest).

Unmeasured news, positioning or changing trading regimes are possible explanations for model failure; this experiment does not establish their causal importance. Chart coincidences and recurring calendar offsets remain hypotheses. Verified OCC contract processing described in [SOURCES.md](../SOURCES.md) does not prove a swap cycle or a price catalyst.

The next evidence-building step is prospective paper logging with frozen rules and timestamps, while archiving intraday quotes, options snapshots, and regulatory releases as they become available. Test any new feature against the same simple baselines in a new later period. Treat 2026 as an already inspected test. The current evidence supports a monitoring/research dashboard, not promotion of these forecasts to a validated trading signal.

## Artifacts and scope

[Nine-page research charts PDF](research_charts.pdf), [four-page full-history charts PDF](../final/descriptive/descriptive_charts.pdf), [complete machine-readable assessment](assessment.json), [independent audit](independent_audit.json), [continuation log](../PROGRESS.md), and [reproduction instructions](../README.md) accompany this report. The source snapshot, targets, failed trials, model hashes, predictions and trade ledgers remain in the repository.

Verification completed: **95 tests passed** in 136.16 seconds. A separate direct pandas/NumPy and SHA-256 audit passed **171 checks** without loading or rerunning the models. It reproduced every eligible final label and confirmed no omitted forecast observations, correct trade calculations, and unchanged frozen fingerprints. The one-session direction definitions disagreed on 29 of 212 dates, demonstrating why entry timing must remain explicit.

Implementation is isolated under `backend/app/research/gme/`. Existing application forecasts and APIs were not replaced. Earlier production-trainer limitations are documented in the continuation log. No live orders, commits, pushes or deployments were performed for this research.
