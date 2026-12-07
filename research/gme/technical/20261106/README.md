# GME trend lines, November 6, 2026

This is a descriptive chart study using refreshed data through the November 5 regular session. The drawings do not inherit any forecasting validity from the earlier model experiments. Two points always define a line; visually selected anchors and their intersections do not establish a trading edge.

## Observations and quote timing

GME closed November 5 at $24.17, down 3.86%, after reaching $25.40. Both November 4 and 5 had daily highs rounding to $25.40. Yahoo's separately labeled BOATS overnight quote was $24.04 at November 6, 00:35 EST, retrieved at 00:43:30 EST. Yahoo's last after-hours observation was also $24.04 at November 5, 19:56:35 EST. These are separate session observations, not a new regular-session close. [Yahoo quote](https://finance.yahoo.com/quote/GME/), [Yahoo history](https://finance.yahoo.com/quote/GME/history/).

Other refreshed providers showed different extended-session observations: Stock Analysis reported $23.99 at 19:59 EST; Cboe's delayed snapshot contained current_price $23.98 and close $24.17, with inconsistent session/time metadata. The analysis uses the symbol-verified Yahoo overnight field for its overnight marker and daily OHLC for all anchors. Retrieval time is distinct from quote time. [Stock Analysis](https://stockanalysis.com/stocks/gme/), [Cboe snapshot](https://cdn.cboe.com/api/global/delayed_quotes/options/GME.json).

## Recent triangle candidate

Upper line: October 15 high $28.30 to November 5 high $25.40. Lower line: September 25 low $23.06 to October 30 low $23.07. The lower boundary is effectively flat, so this is a tentative descending triangle. November 4/5 are equal right-edge highs without subsequent bars confirming the second swing peak. No future data were supplied to confirm it.

On a calendar-day, linear-price chart, those lines intersect late November 21 near $23.08. A log-price fit using the same points gives November 23. Trading-session spacing gives November 23/24. Using November 4 instead of November 5 for the equal high broadens the complete sensitivity range to approximately November 19 through 24. These dates describe where extended lines meet, not a predicted trade, price target, market catalyst or statistical confidence interval. The calendar-axis apex may fall on a weekend.

The upper line is $25.40 on November 5 and projects to about $25.26 on November 6. Together with the repeated $25.40 high, this gives a descriptive resistance area around $25.25 to $25.40. From the $24.04 overnight quote, reaching the projected line requires about 5.1%; reaching $25.40 requires about 5.7%. GME is below that area. The November 5 high tested resistance; the close did not break it.

A regular-session close above $25.40 followed by continued trading above the area would supply stronger evidence than a brief touch. A move below the approximately $23.06/$23.07 floor would violate the lower boundary. These are monitoring conditions, not a backtested trading rule or a promised direction. More generally, Fidelity describes a trend-line break as a warning requiring additional confirmation. [Fidelity trend-line guidance](https://www.fidelity.com/learning-center/trading-investing/technical-analysis/basic-concepts-trend).

An alternative support line from August 20 ($17.79) to October 30 ($23.07) would bring the apex forward to November 13 near $24.18. It is excluded from the main chart because it runs more than five cents above the actual lows on nine historical sessions. Retaining that earlier intersection as a strong timing claim would ignore those violations. Its calculation remains in `analysis.json` for auditability.

## Six-year construction

Upper line: January 28, 2021 high $120.75 to May 14, 2024 high $64.83. Lower line: April 16, 2024 low $9.95 to August 20, 2026 low $17.79. Both use daily intraday extremes. The overview draws weekly candles for legibility while preserving the exact daily anchor dates and prices.

Arithmetic-price geometry gives an intersection around January 20, 2027 near $19.19. Its upper boundary was about $22.73 on November 5. The first later daily close above the line occurred September 24, 2026. GME already sits above this selected upper line, so the January intersection is not an intact triangle's upcoming breakout deadline.

The same anchors on a logarithmic price scale give an upper boundary around $40.59 on November 5 and an intersection in August 2028 near $29.06. A different plausible peak pair, May 2025 and October 2026, gives resistance around $27.99 on November 5. Those differences demonstrate dependence on chart scale and peak selection. The six-year upper line has only two selected high contacts, not repeated tests proving resistance.

Prices reflect stock splits but exclude distributions. The long-term construction spans the 2025 warrant distribution and describes quoted stock-price geometry, not total shareholder return. The same anchors in raw pre-split dollars would be inconsistent. No settlement or swap mechanism is inferred.

## Volume, momentum and market context

From the refreshed Yahoo daily series, November 5 GME Wilder RSI(14) is 47.4 and volume is 0.77 times the preceding 20-session average. SPY fell 4.41%, with RSI 33.5 and relative volume 3.06 times. Each volume denominator excludes the current session. These observations do not supply evidence of an upside breakout on November 5. Source volume differs slightly across vendors, so the plots keep one consistent series.

## Artifacts and reproduction

- [Main annotated chart](gme_triangles.png)
- [Same-anchor log-scale comparison](gme_log_sensitivity.png)
- [Volume and RSI context](gme_context.png)
- [Three-page PDF](gme_trendlines.pdf)
- [Machine-readable calculations](analysis.json), [geometry CSV](geometry.csv)
- [Source manifest](manifest.json) and [local input hashes](../../local-inputs.json) for the quote and daily histories

From the repository root, run `backend/.venv/bin/python research/gme/technical/20261106/analyze.py` to reproduce the figures from the saved snapshot. `refresh.py` obtains a new snapshot for this dated analysis and replaces its local manifest/CSV files; it never overwrites the frozen earlier studies. Reproduction should normally use the saved snapshot rather than refresh it.

Checks validate OHLC envelopes, source hashes, anchor reconstruction and equality at each intersection. The short session-axis sensitivity uses observed historical sessions and future weekdays through November 25, before the November 26 NYSE Thanksgiving holiday. Fractional session intersections are geometrical coordinates, not intraday timestamps. [NYSE calendar](https://www.nyse.com/trade/hours-calendars).

All changes are local research artifacts. Production app behavior and previous backtest inputs remain unchanged.
