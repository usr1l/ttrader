from __future__ import annotations

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.models.schemas import TrainingRunCreate, TrainingRunRead
from app.training.service import (
    create_training_run,
    execute_training_run,
    get_training_run_read,
    training_run_to_read,
)

router = APIRouter()


@router.post("/runs", response_model=TrainingRunRead)
async def start_training_run(
    payload: TrainingRunCreate,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
) -> TrainingRunRead:
    settings = get_settings()
    provider = settings.options_history_provider if payload.include_options else settings.default_data_provider
    run = create_training_run(
        db,
        ticker=payload.ticker,
        years=payload.years,
        provider=provider,
    )
    background_tasks.add_task(
        execute_training_run,
        run.id,
        include_options=payload.include_options,
        publish=payload.publish,
    )
    return training_run_to_read(run)


@router.get("/runs/{run_id}", response_model=TrainingRunRead)
def get_training_run(run_id: int, db: Session = Depends(get_db)) -> TrainingRunRead:
    run = get_training_run_read(db, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Training run not found")
    return run
