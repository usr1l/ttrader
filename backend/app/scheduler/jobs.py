import asyncio
from datetime import datetime

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from dateutil import tz

from app.api.routes.ws import manager
from app.config import get_settings
from app.core.engine import scanner
from app.database import SessionLocal

settings = get_settings()
_scheduler = BackgroundScheduler(timezone=settings.market_timezone)


def _is_market_window(now_local: datetime) -> bool:
    if now_local.weekday() > 4:
        return False
    start = now_local.replace(hour=9, minute=30, second=0, microsecond=0)
    end = now_local.replace(hour=16, minute=0, second=0, microsecond=0)
    return start <= now_local <= end


def _run_scan_job(scan_type: str) -> None:
    db = SessionLocal()
    try:
        result = asyncio.run(scanner.run_scan(db, scan_type=scan_type))
        asyncio.run(
            manager.broadcast(
                {
                    "event": "scheduled_scan_completed",
                    "scan_type": result.scan_type,
                    "scanned_count": result.scanned_count,
                    "generated_signals": result.generated_signals,
                    "movers": result.movers,
                }
            )
        )
    finally:
        db.close()


def _premarket_scan() -> None:
    _run_scan_job("premarket")


def _intraday_scan() -> None:
    now_local = datetime.now(tz.gettz(settings.market_timezone))
    if not _is_market_window(now_local):
        return
    _run_scan_job("intraday")


def start_scheduler() -> None:
    if _scheduler.running:
        return

    _scheduler.add_job(
        _premarket_scan,
        trigger=CronTrigger.from_crontab(settings.scanner_premarket_cron, timezone=settings.market_timezone),
        id="premarket_scan",
        replace_existing=True,
    )
    _scheduler.add_job(
        _intraday_scan,
        trigger=CronTrigger.from_crontab(settings.scanner_intraday_cron, timezone=settings.market_timezone),
        id="intraday_scan",
        replace_existing=True,
    )
    _scheduler.start()


def stop_scheduler() -> None:
    if _scheduler.running:
        _scheduler.shutdown(wait=False)
