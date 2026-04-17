from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.db import Watchlist
from app.models.schemas import WatchlistCreate, WatchlistRead, WatchlistUpdate

router = APIRouter()


@router.get("", response_model=list[WatchlistRead])
def list_watchlist(
    active_only: bool = Query(default=True),
    db: Session = Depends(get_db),
) -> list[Watchlist]:
    query = db.query(Watchlist)
    if active_only:
        query = query.filter(Watchlist.active.is_(True))
    return query.order_by(Watchlist.ticker.asc()).all()


@router.post("", response_model=WatchlistRead)
def create_watchlist_entry(payload: WatchlistCreate, db: Session = Depends(get_db)) -> Watchlist:
    existing = db.query(Watchlist).filter(Watchlist.ticker == payload.ticker).first()
    if existing:
        existing.name = payload.name or existing.name
        existing.sector = payload.sector or existing.sector
        existing.active = payload.active
        db.add(existing)
        db.commit()
        db.refresh(existing)
        return existing

    entry = Watchlist(
        ticker=payload.ticker,
        name=payload.name,
        sector=payload.sector,
        active=payload.active,
    )
    db.add(entry)
    db.commit()
    db.refresh(entry)
    return entry


@router.put("/{watchlist_id}", response_model=WatchlistRead)
def update_watchlist_entry(
    watchlist_id: int,
    payload: WatchlistUpdate,
    db: Session = Depends(get_db),
) -> Watchlist:
    entry = db.query(Watchlist).filter(Watchlist.id == watchlist_id).first()
    if not entry:
        raise HTTPException(status_code=404, detail="Watchlist entry not found")

    if payload.name is not None:
        entry.name = payload.name.strip()
    if payload.sector is not None:
        entry.sector = payload.sector.strip()
    if payload.active is not None:
        entry.active = payload.active

    db.add(entry)
    db.commit()
    db.refresh(entry)
    return entry


@router.delete("/{watchlist_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_watchlist_entry(watchlist_id: int, db: Session = Depends(get_db)) -> Response:
    entry = db.query(Watchlist).filter(Watchlist.id == watchlist_id).first()
    if not entry:
        raise HTTPException(status_code=404, detail="Watchlist entry not found")

    entry.active = False
    db.add(entry)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
