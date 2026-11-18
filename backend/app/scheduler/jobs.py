import asyncio
from datetime import datetime

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from dateutil import tz

from app.api.routes.ws import manager
from app.common.logging import get_logger
from app.config import get_settings
from app.core.engine import scanner
from app.database import SessionLocal

settings = get_settings()
log = get_logger("scheduler.jobs")
_scheduler = BackgroundScheduler(timezone=settings.market_timezone)
_watchlist_catchup_day = None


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


def _sentiment_scrape_reddit_job() -> None:
    """Pull newer Reddit submissions into `raw_mentions`.

    Wrapped in an error boundary — a failure here must not kill the scheduler
    or affect other jobs. The ingestion service itself persists error state
    into `scraper_cursor` for later inspection.
    """
    from app.sentiment.scrapers import run_reddit_scrape

    db = SessionLocal()
    try:
        result = run_reddit_scrape(db)
        log.info(
            "scheduler.reddit_scrape.done",
            ok=result.ok,
            fetched=result.fetched,
            inserted=result.inserted,
            skipped=result.skipped_duplicate,
            cursor_after=result.cursor_after,
        )
    except Exception as exc:  # pragma: no cover — belt & braces
        log.warning("scheduler.reddit_scrape.exception", error=str(exc))
    finally:
        db.close()


def _sentiment_score_unscored_job() -> None:
    """Score newly-ingested raw_mentions via BERT (+ optional LLM escalation)."""
    from app.sentiment.pipeline import score_new_mentions

    db = SessionLocal()
    try:
        result = asyncio.run(score_new_mentions(db))
        log.info(
            "scheduler.pipeline.done",
            fetched=result.fetched,
            scored=result.scored,
            escalated=result.escalated,
            budget_blocked=result.budget_blocked,
            errors=result.errors,
        )
    except Exception as exc:  # pragma: no cover
        log.warning("scheduler.pipeline.exception", error=str(exc))
    finally:
        db.close()


def _run_rollup(windows: list[str]) -> None:
    from app.sentiment.aggregator import rollup_all

    db = SessionLocal()
    try:
        result = rollup_all(db, windows)
        log.info(
            "scheduler.rollup.done",
            windows=windows,
            tickers=result.tickers_rolled,
            inserted=result.inserted,
            updated=result.updated,
        )
    except Exception as exc:  # pragma: no cover
        log.warning("scheduler.rollup.exception", windows=windows, error=str(exc))
    finally:
        db.close()


def _sentiment_rollup_short_job() -> None:
    _run_rollup(["5m", "1h"])


def _sentiment_rollup_medium_job() -> None:
    _run_rollup(["24h"])


def _sentiment_rollup_long_job() -> None:
    _run_rollup(["7d"])


def _options_snapshot_job() -> None:
    """Schedule a capture for every existing consumer, including untracked watchlist pins."""
    from app.options.snapshotter import _resolve_universe
    from app.research.collection_planner import manual_refresh
    from app.research.collection_queue import WATCHLIST

    with SessionLocal() as db:
        tickers = _resolve_universe(db)
        for ticker in tickers:
            manual_refresh(db, ticker, {"options"}, consumer=WATCHLIST)
        db.commit()
        log.info("scheduler.options_snapshot.queued", tickers=len(tickers))


def _history_compaction_job() -> None:
    """Nightly SQLite → Parquet roll-out for retention-expired rows."""
    from app.data.history_cache import compact_all

    db = SessionLocal()
    try:
        results = compact_all(db)
        log.info(
            "scheduler.compaction.done",
            results=[{"kind": r.kind, "partitions": r.partitions_written, "rows": r.rows_moved} for r in results],
        )
    except Exception as exc:  # pragma: no cover
        log.warning("scheduler.compaction.exception", error=str(exc))
    finally:
        db.close()


def _research_refresh_job() -> None:
    from app.market_structure.parsers import symbol
    from app.models.research_schemas import RefreshRequest
    from sqlalchemy import select
    from app.models.journal import JournalListing
    from app.research.collection_planner import legacy_refresh, manual_refresh
    from app.research.collection_queue import CONFIGURED, TRACKING
    from app.research.collection_types import DATASETS

    with SessionLocal() as db:
        for ticker in db.scalars(select(JournalListing.ticker).where(JournalListing.tracked.is_(True))):
            manual_refresh(db, ticker, set(DATASETS), consumer=TRACKING)
        db.commit()

    for raw in settings.research_tickers.split(","):
        if not raw.strip():
            continue
        with SessionLocal() as db:
            try:
                legacy_refresh(db, symbol(raw), RefreshRequest(), consumer=CONFIGURED)
                db.commit()
            except Exception as exc:
                log.warning("research.refresh.schedule_error", ticker=raw, error=str(exc))


def _collection_tick() -> None:
    from app.options.snapshotter import _resolve_universe
    from app.research.collection_planner import catch_up_watchlist, plan_due
    from app.research.collection_worker import drain

    global _watchlist_catchup_day
    now = datetime.now(tz.gettz(settings.market_timezone))
    trigger = CronTrigger.from_crontab(settings.options_snapshot_cron, timezone=settings.market_timezone)
    scheduled = trigger.get_next_fire_time(None, now.replace(hour=0, minute=0, second=0, microsecond=0))
    with SessionLocal() as db:
        catch_up = scheduled and scheduled <= now and _watchlist_catchup_day != now.date()
        if catch_up:
            catch_up_watchlist(db, _resolve_universe(db), scheduled, now)
        plan_due(db)
        if catch_up:
            _watchlist_catchup_day = now.date()
    asyncio.run(drain())


def start_scheduler() -> None:
    if _scheduler.running:
        return

    _scheduler.add_job(
        _collection_tick, trigger="interval", seconds=15, id="research_collection",
        next_run_time=datetime.now(tz.gettz(settings.market_timezone)),
        replace_existing=True, max_instances=1, coalesce=True,
    )
    _scheduler.add_job(
        _research_refresh_job,
        trigger=CronTrigger.from_crontab(settings.research_refresh_cron, timezone=settings.market_timezone),
        id="research_refresh", replace_existing=True, max_instances=1, coalesce=True,
    )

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
    _scheduler.add_job(
        _sentiment_scrape_reddit_job,
        trigger=CronTrigger.from_crontab(
            settings.sentiment_scrape_reddit_cron, timezone=settings.market_timezone
        ),
        id="sentiment_scrape_reddit",
        replace_existing=True,
        max_instances=1,
        coalesce=True,
    )
    _scheduler.add_job(
        _sentiment_score_unscored_job,
        trigger=CronTrigger.from_crontab(
            settings.sentiment_pipeline_cron, timezone=settings.market_timezone
        ),
        id="sentiment_score_unscored",
        replace_existing=True,
        max_instances=1,
        coalesce=True,
    )
    _scheduler.add_job(
        _sentiment_rollup_short_job,
        trigger=CronTrigger.from_crontab(
            settings.sentiment_rollup_short_cron, timezone=settings.market_timezone
        ),
        id="sentiment_rollup_short",
        replace_existing=True,
        max_instances=1,
        coalesce=True,
    )
    _scheduler.add_job(
        _sentiment_rollup_medium_job,
        trigger=CronTrigger.from_crontab(
            settings.sentiment_rollup_medium_cron, timezone=settings.market_timezone
        ),
        id="sentiment_rollup_medium",
        replace_existing=True,
        max_instances=1,
        coalesce=True,
    )
    _scheduler.add_job(
        _sentiment_rollup_long_job,
        trigger=CronTrigger.from_crontab(
            settings.sentiment_rollup_long_cron, timezone=settings.market_timezone
        ),
        id="sentiment_rollup_long",
        replace_existing=True,
        max_instances=1,
        coalesce=True,
    )
    _scheduler.add_job(
        _options_snapshot_job,
        trigger=CronTrigger.from_crontab(
            settings.options_snapshot_cron, timezone=settings.market_timezone
        ),
        id="options_snapshot",
        replace_existing=True,
        max_instances=1,
        coalesce=True,
    )
    _scheduler.add_job(
        _history_compaction_job,
        trigger=CronTrigger.from_crontab(
            settings.options_compaction_cron, timezone=settings.market_timezone
        ),
        id="history_compaction",
        replace_existing=True,
        max_instances=1,
        coalesce=True,
    )
    _scheduler.start()


def stop_scheduler() -> None:
    if _scheduler.running:
        _scheduler.shutdown(wait=False)
