"""Keep researched listings separate during symbol changes and ticker reuse.

Without dated evidence, price data belongs only to the provider symbol stream.
An alias establishes a local, source-attributed assignment for the supplied
inclusive dates. Recording one cannot retroactively relabel a pinned bar.
"""
from datetime import UTC, date, datetime

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.orm import Session

from app.common.time import utc_now
from app.data.market_sessions import EASTERN
from app.models.journal import JournalListing, ListingAlias
from app.models.journal_schemas import AliasEvidence


def ensure_listing(db: Session, ticker: str) -> JournalListing:
    # Acquire SQLite's writer lock before inspecting current aliases/revisions.
    key = f"symbol:{ticker}"
    db.execute(insert(JournalListing).values(ticker=ticker, stream_key=key, tracked=False, series_retrieved={})
               .on_conflict_do_nothing(index_elements=["stream_key"]))
    return db.scalars(select(JournalListing).where(JournalListing.stream_key == key)
                      .execution_options(populate_existing=True)).one()


def aliases_for(db: Session, ticker: str, as_of: datetime | None = None) -> list[ListingAlias]:
    query = select(ListingAlias).where(ListingAlias.ticker == ticker)
    if as_of is not None:
        query = query.where(ListingAlias.recorded_at <= as_of.astimezone(UTC).replace(tzinfo=None))
    return list(db.scalars(query.order_by(ListingAlias.start)))


def alias_on(aliases: list[ListingAlias], day: date) -> ListingAlias | None:
    return next((alias for alias in aliases if alias.start <= day <= alias.end), None)


def observation_day(stamp: str) -> date:
    return datetime.fromisoformat(stamp).astimezone(EASTERN).date()


def assign(db: Session, ticker: str, evidence: AliasEvidence) -> ListingAlias:
    ensure_listing(db, ticker)
    key = f"listing:{evidence.listing_key}"
    listing = db.scalar(select(JournalListing).where(JournalListing.stream_key == key))
    identity = {"security_key": evidence.security_key, "exchange": evidence.exchange,
                "share_class": evidence.share_class}
    if listing and any(getattr(listing, k) != v for k, v in identity.items()):
        raise HTTPException(409, "Listing key already refers to different security details")
    origin = str(evidence.source_url)
    for existing in aliases_for(db, ticker):
        if existing.start <= evidence.end and evidence.start <= existing.end:
            if (listing and existing.listing_id == listing.id and existing.start == evidence.start
                    and existing.end == evidence.end and existing.source_url == origin):
                return existing
            raise HTTPException(409, "Dated ticker assignment overlaps an existing assignment")
    if listing is None:
        listing = JournalListing(ticker=ticker, stream_key=key, **identity)
        db.add(listing)
        db.flush()
    alias = ListingAlias(ticker=ticker, listing_id=listing.id, start=evidence.start, end=evidence.end,
                         source_url=origin, recorded_at=utc_now())
    db.add(alias)
    db.flush()
    return alias
