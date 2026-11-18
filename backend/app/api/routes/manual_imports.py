from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.manual_import import ConfirmFile, ManualFile
from app.research.manual_imports import process

router = APIRouter()


def _run(db, request):
    try:
        return process(db, request)
    except ValueError as exc:
        db.rollback()
        raise HTTPException(422, str(exc)) from exc


@router.post("/imports/preview")
def preview(request: ManualFile, db: Session = Depends(get_db)):
    return _run(db, request)


@router.post("/imports/confirm")
def confirm(request: ConfirmFile, db: Session = Depends(get_db)):
    return _run(db, request)
