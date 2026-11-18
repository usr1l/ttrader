"""Queue adapters for public research sources."""
from app.research.public_sources.requests import artifact_key, artifact_ttl, fetch_batch


def apply_batch(db, batch, artifact, ticker):
    if batch.dataset in ("daily_prices", "minute_prices", "options", "flex"):
        from app.research.public_sources import market
        apply = {"daily_prices": market.prices, "minute_prices": market.prices,
                 "options": market.options, "flex": market.flex}[batch.dataset]
    else:
        from app.research.public_sources import disclosures
        apply = {"short_interest": disclosures.finra, "short_volume": disclosures.finra,
                 "fails": disclosures.fails, "filings": disclosures.filings,
                 "fed": disclosures.fed, "macro": disclosures.macro}[batch.dataset]
    return apply(db, batch, artifact, ticker)
