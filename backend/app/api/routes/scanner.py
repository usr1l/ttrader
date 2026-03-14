from datetime import datetime

from fastapi import APIRouter, Depends
from sqlalchemy import desc
from sqlalchemy.orm import Session

from app.api.routes.ws import manager
from app.core.engine import scanner
from app.database import get_db
from app.models.db import ScanResult
from app.models.schemas import ScanResultRead, ScannerRunResponse

router = APIRouter()


@router.post("/run", response_model=ScannerRunResponse)
async def run_manual_scan(db: Session = Depends(get_db)) -> ScannerRunResponse:
    result = await scanner.run_scan(db, scan_type="manual")
    await manager.broadcast(
        {
            "event": "scan_completed",
            "scan_type": result.scan_type,
            "scanned_count": result.scanned_count,
            "generated_signals": result.generated_signals,
            "movers": result.movers,
            "timestamp": datetime.utcnow().isoformat(),
        }
    )
    return result


@router.get("/results", response_model=list[ScanResultRead])
def list_scan_results(db: Session = Depends(get_db), limit: int = 50) -> list[ScanResultRead]:
    rows = db.query(ScanResult).order_by(desc(ScanResult.scan_time)).limit(limit).all()
    return rows
