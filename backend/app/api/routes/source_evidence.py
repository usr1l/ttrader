from datetime import date, datetime
from pathlib import Path
import hashlib

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from pydantic import AwareDatetime
from app.config import get_settings
from sqlalchemy.orm import Session

from app.api.routes.research import _ticker
from app.database import get_db
from app.research.source_evidence import source_versions

router = APIRouter()


@router.get("/{ticker}/source-evidence")
def evidence(ticker: str, dataset: str | None = None, start: date | None = None, end: date | None = None,
             as_of: AwareDatetime | None = None, history: bool = False, limit: int = Query(100, ge=1, le=500),
             offset: int = Query(0, ge=0), db: Session = Depends(get_db)):
    if start and end and end < start:
        raise HTTPException(422, "End precedes start")
    return source_versions(db, ticker=_ticker(ticker), dataset=dataset, start=start, end=end,
                           as_of=as_of, history=history, limit=limit, offset=offset)


@router.get("/source-evidence/version/{version_id}")
def version(version_id: int, as_of: AwareDatetime | None = None, db: Session = Depends(get_db)):
    rows = source_versions(db, version_id=version_id, as_of=as_of)
    if not rows:
        raise HTTPException(404, "Source version unavailable")
    return rows[0]


@router.get("/source-evidence/version/{version_id}/artifact")
def artifact(version_id: int, as_of: AwareDatetime | None = None, db: Session = Depends(get_db)):
    row = version(version_id, as_of, db)
    if as_of and datetime.fromisoformat(row["retrieved_at"]) > as_of:
        raise HTTPException(404, "The raw artifact was retrieved after this cutoff")
    checksum = row["sha256"]
    try:
        data = (Path(get_settings().history_data_path) / "research_sources" / checksum).read_bytes()
    except OSError as exc:
        raise HTTPException(404, "Archived source unavailable") from exc
    if hashlib.sha256(data).hexdigest() != checksum:
        raise HTTPException(409, "Archived source failed checksum verification")
    return Response(data, media_type="application/octet-stream",
                    headers={"Content-Disposition": f'attachment; filename="{checksum}.bin"',
                             "X-Content-Type-Options": "nosniff"})
