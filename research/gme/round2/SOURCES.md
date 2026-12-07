# Round 2 source review and feature timing

Reviewed November 6, 2026 UTC. These sources motivate hypotheses and definitions. They do not establish a GME forecasting edge. The historical period has already been inspected; round two remains exploratory, as specified in [PROTOCOL.md](PROTOCOL.md). Parameter selection within chronological folds cannot remove researcher selection across rounds.

The implemented registry contains 24 baseline features and 40 additional features in six groups. Exact calculations live in [features.py](../../../backend/app/research/gme/round2/features.py), with the generated inventory in [feature_audit.json](data/feature_audit.json). Below, `t` means a completed signal session; `O,H,L,C,V` mean its daily open, high, low, close and volume. Ordinary returns are decimal close-to-close returns unless marked logarithmic. All features support an evening decision and a later executable entry. Tomorrow's opening price is never a predictor for tonight's forecast.

## 1. Overnight and intraday components

[Lou, Polk and Skouras (2019)](https://personal.lse.ac.uk/polk/research/TugOfWar.pdf) study persistence and reversal in separate overnight and intraday components across stocks. This supports examining components separately from their combined daily return, without assuming their portfolio findings transfer to GME.

Implemented: `O_t/C_(t-1)-1`, `C_t/O_t-1`, sums of their log equivalents over 5/20 sessions, the five-session log-component difference, and the latest 20 completed sessions' fraction with opposite-signed gap and intraday returns. The last measure treats either reversal direction alike. The paper uses an opening measure based on first-half-hour trading; our daily-open approximation is an adaptation.

Timing: both components of session `t` are complete only after its close. A strategy conditioning on tomorrow's observed gap needs a separately modeled later entry; it cannot also claim an execution at that same opening price.

## 2. Fast reversal and return extremes

[Connors' original rule description](https://tradingmarkets.com/recent/how_to_enter_and_exit_a_position_on_the_close-677551) uses two-period RSI and a 200-day moving-average filter. It also acknowledges that final closing RSI cannot be known before the last tick. [Nagel's original working paper](https://www.nber.org/papers/w17653) studies short-term reversal as liquidity provision with time-varying returns, motivating regime interactions. Neither source verifies an executable GME rule.

Implemented: Wilder RSI(2) and RSI(5), two-session return, signed consecutive-return streak, and today's return percentile against the preceding 100 returns, excluding today from the comparison sample. A flat return resets the streak. These are deliberately related transforms; adding indicators does not add independent observations. Our RSI(5) choice and fixed holding-period rules are study choices, not a replication of Connors' published strategy. Final closing signals enter at the following open, with costs.

## 3. Candle shape, compression and volatility

[Parkinson (1980)](https://www.cmegroup.com/trading/fx/files/michael_parkinson.pdf) derives a high-low volatility estimator under diffusion assumptions. [Bollinger's Method IV](https://www.bollingerbands.com/_files/ugd/58be43_d09c50b6e8ea4afd9af0523ef94de876.pdf) combines historical bandwidth compression with price confirmation and a regime indicator. Low volatility alone supplies no upward direction. Our range/volatility ratios and rule variants do not reproduce that complete method.

Implemented: daily range divided by prior ATR(14); signed candle body and upper/lower wick fractions of range; five-session/20-session mean range and return-volatility ratios; distance from the preceding 20-session low; daily Parkinson volatility `sqrt(mean_n(log(H/L)^2)/(4*log(2)))` for `n=5,20`; and 20-session squared-negative-return share of total squared returns. The last statistic is an uncentered semivariance share. Parkinson values omit overnight gaps and do not model jump risk. Undefined ratios stay missing. Existing baseline `range_location=(C-L)/(H-L)` already measures internal bar strength, so that name would not create a new feature.

## 4. Volume and liquidity proxies

[Amihud's original working paper](https://archive.nyu.edu/jspui/bitstream/2451/27420/2/S-AM-00-10.pdf) motivates absolute return divided by dollar volume as a liquidity proxy. [NYU V-Lab](https://vlab.stern.nyu.edu/docs/liquidity/ILLIQ-HIST) documents the operational formula and its limitations. The original research concerns broader asset-pricing relationships, not next-day GME direction.

Implemented: `mean_20(abs(r)/(C*V))*1e6`, expressed as absolute decimal return per USD million; log volume change; five-session mean volume/dollar volume divided by the preceding 20-session mean; and return-sign times relative volume. Numerator and denominator windows overlap. The denominator excludes the current session, but the five-session numerator includes it.

These measures do not observe spreads, trade aggressor side, institution flows, short positions or execution costs. Dollar volume also inherits Yahoo's independently unverified historical volume-adjustment convention. Split-adjusted prices and volume must have compatible share bases; results near split boundaries need that limitation retained. Current-day total volume becomes final after the session.

## 5. Market beta and residual behavior

[Blitz, Huij and Martens (2011)](https://repub.eur.nl/pub/22252/ResidualMomentum-2011.pdf) study residual momentum in cross-sectional portfolios. Their multifactor model and longer investment horizon differ from this daily, single-stock adaptation.

Implemented: SPY beta and intercept from the 60 sessions ending at `t-1`; `e_t=r_GME,t-alpha_(t-1)-beta_(t-1)*r_SPY,t`; five-session residual sum; and 20-session residual standard deviation. Prior estimation makes the residual a forecast error against an earlier fitted relationship. Both same-day returns must be complete. A residual is unexplained variation under this model, not evidence of manipulation, swaps or settlement activity.

## 6. Sector, small-cap and implied-volatility context

[State Street's XRT description](https://www.ssga.com/us/en/institutional/etfs/state-street-spdr-sp-retail-etf-xrt) identifies a modified equal-weight retail-industry benchmark. [BlackRock's IWM description](https://www.ishares.com/us/products/239710/ishares-russell-2000-etf) identifies Russell 2000 small-cap exposure. Implemented: their one/five-session price returns and GME minus XRT five-session return. Fund holdings change; no present holding or weight is projected backward. Shared exposures and any historical GME inclusion would limit causal interpretation.

[Cboe's official term-index methodology](https://cdn.cboe.com/api/global/us_indices/governance/Volatility_Index_Methodology_Selected_SPX_Target_Expected_Volatility_Term_Indices.pdf) specifies SPX-option-based VIX9D and VIX3M target maturities of 9 and 93 days. Implemented: VIX9D/VIX and VIX/VIX3M. These ratios describe equity-index implied-volatility horizons; they are neither GME option IV nor a VIX-futures curve. The methodology lists regular-session dissemination through 4:15 p.m. Eastern, subject to shortened sessions. Closing values therefore enter an evening decision, not a 4:00 p.m. stock-close execution. This archived current methodology does not establish an unchanged historical rulebook.

The [data manifest](data/manifest.json) records the Yahoo XRT/IWM and official Cboe VIX9D/VIX3M downloads. Each processed series contains 1,973 sessions from January 2, 2019 through November 5, 2026, with no missing aligned GME dates in this snapshot. ETF features use split-adjusted, distribution-unadjusted exchange prices; they exclude dividend total returns. These downloads are present-day histories, not original daily publication vintages. No interpolation or forward filling supplies unavailable observations.

## Future work requiring publication provenance

These inputs are excluded from this round. Backtests need historical availability timestamps and original or revision-aware snapshots before adding them.

SEC insider/catalyst features should use actual filing acceptance/dissemination or original public-announcement time, not the underlying transaction date. The [SEC's API documentation](https://www.sec.gov/search-filings/edgar-application-programming-interfaces) describes submissions updates as filings are disseminated. A subsequently revised earnings calendar cannot establish what a trader knew earlier.

[FINRA's short-interest calendar](https://www.finra.org/filing-reporting/regulatory-filing-systems/short-interest) separates settlement, reporting and publication dates. Short-interest changes and days-to-cover become predictors only after publication. [FINRA's volume-data notice](https://www.finra.org/sites/default/files/2019-07/information-notice-051019.pdf) explains why daily short-sale volume cannot stand in for outstanding short positions.

[SEC fails-to-deliver documentation](https://www.sec.gov/data-research/sec-markets-data/fails-deliver-data) describes twice-monthly releases and aggregate outstanding balances. Balances do not reveal new daily fails, individual fail ages or whether a particular fail arose from a short sale. Record actual availability; settlement dates do not authorize backdating a signal or treating a calendar offset as a forced-buying deadline.

Historical options features require contract identifiers, expiry/strike/right, corporate-action deliverables, quote and underlying timestamps, volume and open-interest availability. [OCC's Options Industry Council](https://www.optionseducation.org/referencelibrary/faq/general-information) explains that open interest follows clearing of opening/closing trades and exercises. Volume alone does not establish net bullish positions or dealer exposure. Today's delayed option snapshot cannot recreate six years of synchronized historical features.

## Archived references

[references/manifest.json](references/manifest.json) records source/resolved URLs, retrieval UTC, byte size and SHA-256 for the three openly available academic papers and Cboe methodology. All four downloads succeeded. The archive supports auditability; the papers motivate tests rather than certify GME predictability. No first-study file was changed by this source-archiving task.
