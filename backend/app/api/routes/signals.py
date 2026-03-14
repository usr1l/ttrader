from fastapi import APIRouter, Depends
from sqlalchemy import desc
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.db import Signal
from app.models.schemas import SignalRead

router = APIRouter()


@router.get("", response_model=list[SignalRead])
def list_signals(db: Session = Depends(get_db), limit: int = 100) -> list[SignalRead]:
    rows = db.query(Signal).order_by(desc(Signal.created_at)).limit(limit).all()
    return [
        SignalRead(
            id=row.id,
            ticker=row.ticker,
            strategy_name=row.strategy_name,
            direction=row.direction,  # type: ignore[arg-type]
            confidence=row.confidence,
            entry_price=row.entry_price,
            target_price=row.target_price,
            stop_loss=row.stop_loss,
            timeframe=row.timeframe,  # type: ignore[arg-type]
            metadata=row.metadata_json or {},
            created_at=row.created_at,
        )
        for row in rows
    ]


@router.get("/{ticker}", response_model=list[SignalRead])
def list_ticker_signals(ticker: str, db: Session = Depends(get_db), limit: int = 100) -> list[SignalRead]:
    rows = (
        db.query(Signal)
        .filter(Signal.ticker == ticker.upper())
        .order_by(desc(Signal.created_at))
        .limit(limit)
        .all()
    )
    return [
        SignalRead(
            id=row.id,
            ticker=row.ticker,
            strategy_name=row.strategy_name,
            direction=row.direction,  # type: ignore[arg-type]
            confidence=row.confidence,
            entry_price=row.entry_price,
            target_price=row.target_price,
            stop_loss=row.stop_loss,
            timeframe=row.timeframe,  # type: ignore[arg-type]
            metadata=row.metadata_json or {},
            created_at=row.created_at,
        )
        for row in rows
    ]
