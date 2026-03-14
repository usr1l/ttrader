from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.db import StrategyConfig
from app.models.schemas import StrategyConfigRead, StrategyConfigUpdate
from app.strategies.registry import registry

router = APIRouter()


@router.get("", response_model=list[StrategyConfigRead])
def list_strategies(db: Session = Depends(get_db)) -> list[StrategyConfigRead]:
    registry.ensure_defaults(db)
    return db.query(StrategyConfig).order_by(StrategyConfig.name.asc()).all()


@router.put("/{name}", response_model=StrategyConfigRead)
def update_strategy(name: str, payload: StrategyConfigUpdate, db: Session = Depends(get_db)) -> StrategyConfigRead:
    strategy = db.query(StrategyConfig).filter(StrategyConfig.name == name).first()
    if not strategy:
        raise HTTPException(status_code=404, detail="Strategy not found")
    if payload.weight is not None:
        strategy.weight = payload.weight
    if payload.enabled is not None:
        strategy.enabled = payload.enabled
    if payload.parameters is not None:
        strategy.parameters = payload.parameters
    db.add(strategy)
    db.commit()
    db.refresh(strategy)
    return strategy
