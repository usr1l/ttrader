# GME study source register

Verified on 2026-11-06 UTC. Observations, modeling assumptions, and unestablished explanations remain separate. Download provenance and exact response hashes live in [data/manifest.json](data/manifest.json); data validation and corporate-action observations live in [data/audit.json](data/audit.json).

## Daily market data

GME and SPY daily OHLCV come from Yahoo Finance's chart feed, with source URLs and unmodified responses archived by the downloader. This is a secondary price source, not an exchange-certified or historical-vintage archive. The study retains vendor quote OHLC, treats prices as split-adjusted and distribution-unadjusted, and preserves adjusted close separately. It does not substitute quote metadata for an incomplete daily bar. Historical source revisions remain possible. Yahoo's volume adjustment convention has not been independently verified; retain supplied volume units without an inferred additional split adjustment. Audit the split neighborhood and report sensitivity if a discontinuity is found.

- [GME history](https://finance.yahoo.com/quote/GME/history/)
- [SPY history](https://finance.yahoo.com/quote/SPY/history/)
- [Yahoo chart endpoint, GME](https://query1.finance.yahoo.com/v8/finance/chart/GME)
- [Yahoo chart endpoint, SPY](https://query1.finance.yahoo.com/v8/finance/chart/SPY)

Cboe's primary [VIX historical-data page](https://www.cboe.com/tradable-products/vix/vix-historical-data) links the [daily VIX CSV](https://cdn-api.cboe.com/api/global/us_indices/daily_prices/VIX_History.csv), containing date, open, high, low, and close. VIX measures SPX option-implied volatility, not GME implied volatility. Its daily endpoint is updated daily. [Cboe's FAQ](https://www.cboe.com/tradable-products/vix/faqs/) specifies calculation beyond the equity close. The study assumes an evening decision after daily data availability and next-session-open entry. A strategy executed at the 16:00 equity close could not safely use that day's final VIX value. Historical CSV publication timestamps are not supplied.

## Corporate actions and comparable returns

GameStop's [July 6, 2022 issuer announcement](https://investor.gamestop.com/news-releases/news-details/2022/GameStop-Announces-Four-for-One-Stock-Split-07-06-2022/default.aspx) states that its four-for-one stock split was distributed after July 21 trading, with split-adjusted trading beginning July 22. Consistent split-adjusted prices should not produce a mechanical 75% loss at that boundary. Split adjustment and dividend/total-return adjustment are different operations.

GameStop's [warrant distribution FAQ, page 4](https://s205.q4cdn.com/272884106/files/doc_downloads/2025/09/Warrant-Dividend-FAQs.pdf) identifies October 3, 2025 as the expected ex-dividend date. Purchases by October 2 generally qualified; purchases from October 3 did not. The [October 7 issuer announcement](https://investor.gamestop.com/news-releases/news-details/2025/GameStop-Announces-the-Distribution-of-Warrants-to-Shareholders/default.aspx) confirms the distribution: one warrant per ten common shares, rounded down, with a $32 initial exercise price. Distribution date and ex-dividend date are distinct.

[OCC memo 57391](https://infomemo.theocc.com/infomemos?number=57391) confirms adjusted-option treatment effective October 3, 2025 and warrant trading beginning October 8. Adjusted GME1 contracts then delivered 100 common shares plus ten warrants; OCC specified `GME1 = GME + 0.10 * GME WS` for underlying pricing. Ordinary GME and adjusted GME1 series must not be pooled without preserving deliverables.

Study treatment: mark the October 3 price-only accounting boundary and exclude target windows crossing it. Do not fabricate a warrant value. Price-return comparisons exclude SPY dividends and the GME warrant distribution, so they are not total shareholder returns. Share issuance, earnings announcements, and other economic news are not stock splits and should not be mechanically removed from price history.

The [issuer's October 19, 2026 expiration notice](https://www.sec.gov/Archives/edgar/data/1326380/000132638026000064/pressrelease-warrantexpira.htm) specifies October 30 at 17:00 Eastern as the warrant deadline and suspension of warrant trading before the October 30 open. [OCC memo 60120](https://infomemo.theocc.com/infomemos?number=60120), dated November 2, confirms warrant removal from GME1 deliverables on November 2 and consolidation into ordinary GME before the November 3 open. The memo describes expiration as October 31, conflicting with the issuer's October 30 deadline; retain the discrepancy rather than silently rewriting either source. This documents a contract-processing event. It does not establish a swap cycle, forced common-share buying, or the cause of a price movement.

## Short activity and fails: publication timing limits

[FINRA's equity short-interest catalogue](https://www.finra.org/finra-data/browse-catalog/equity-short-interest) describes twice-monthly reported positions, publication seven business days after settlement, and five rolling years in its interactive grid. Actual downloaded coverage must be checked instead of inferred from the catalogue. The [official publication calendar](https://www.finra.org/filing-reporting/regulatory-filing-systems/short-interest) distinguishes settlement, submission, and public-release dates. For example, October 15, 2026 positions were scheduled for publication October 26; October 30 positions are scheduled for November 10. Settlement-date alignment would leak information.

FINRA's [data glossary](https://www.finra.org/finra-data/browse-catalog/equity-short-interest/glossary) defines reported short quantities, average daily volume, and days to cover. Its displayed days-to-cover convention floors ratios at 1.00 when the average volume meets or exceeds short interest, so the published field is not an unrestricted continuous raw ratio. [Notice 21-19, footnote 10](https://www.finra.org/rules-guidance/notices/21-19) explains that the revision flag concerns the previous cycle's short-interest position. A current historical download does not recover what was originally published at every prior date.

[FINRA Information Notice 5/10/19](https://www.finra.org/rules-guidance/notices/information-notice-051019) explains why daily short-sale volume differs from positions remaining open. FINRA daily files cover reported off-exchange activity, not a consolidated all-market position census. Use the same file's total volume as a denominator. The dataset does not supply a complete inventory of investors' short positions, swaps, or synthetic exposure.

The SEC's primary [fails-to-deliver data page](https://www.sec.gov/data-research/sec-markets-data/fails-deliver-data) provides the archive and interpretation. Files report outstanding net CNS balances on settlement dates; consecutive balances must not be added as new failures. They cannot identify individual fail ages or prove naked shorting. The price field is a previous-day reference close, not a current executable quote. First-half files generally arrive at month-end; second-half files arrive around the next month's fifteenth. SEC explicitly does not guarantee a posting date. The current page links October 2026's first half even though its heading still ends at September.

After September 16, 2008, an absent security within a verified complete daily file indicates no outstanding balance. Missing files, incomplete coverage, identity mismatches, and failed downloads remain missing information. Any zero-filling in a separate study must establish those distinctions first.

Study treatment: keep regulatory records outside the validated first predictive model until historical availability dates and revisions can be supported. A fixed reporting lag can be explored as an explicitly assumed sensitivity analysis, not certified point-in-time evidence. The application archives raw source versions, while normalized tables can be overwritten by revisions and do not currently establish historical public-release times. A C+35 offset is a calendar hypothesis, not a universal legal settlement deadline.

## Validation references and inference limits

[Scikit-learn TimeSeriesSplit documentation](https://scikit-learn.org/stable/modules/generated/sklearn.model_selection.TimeSeriesSplit.html) describes chronological splits and a train/test gap. The installed study implementation must purge rows by their target end dates, because next-five-session labels can cross an adjacent training boundary. Preprocessing and parameter selection belong inside the training folds.

[Bailey, Borwein, Lopez de Prado, and Zhu, The Probability of Backtest Overfitting](https://www.davidhbailey.com/dhbpapers/backtest-prob.pdf) analyzes selection bias from repeated backtest searches. A high backfit score is not evidence of later predictive skill. The study records attempted configurations, uses chronological development tests, freezes choices before final evaluation, and reports prediction coverage and baseline performance.

Observed chart association does not establish causation. Short-interest balances, FTD timing, OCC contract processing, and possible multiyear swaps remain different mechanisms. This source review establishes no recurring four-year or six-year GME swap cycle and no causal settlement explanation for a particular jump.
