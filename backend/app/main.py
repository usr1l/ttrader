from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

import asyncio

from app.api.routes import api_router
from app.common.http import close_http_client
from app.common.logging import configure_logging, get_logger
from app.common.migrations import upgrade_to_head
from app.config import get_settings
from app.llm.errors import (
    BudgetExceededError,
    LLMProviderError,
    NoLLMProviderConfigured,
)
from app.models import db as _db_models  # noqa: F401
from app.scheduler.jobs import start_scheduler, stop_scheduler

settings = get_settings()
configure_logging(debug=settings.debug)
log = get_logger("app.main")


async def _warm_sentiment() -> None:
    """Preload BERT pipelines on a background thread so the first real
    sentiment call is fast. Never blocks lifespan or /health.
    """
    try:
        from app.sentiment import get_sentiment_scorer

        scorer = get_sentiment_scorer()
        log.info("sentiment.warmup.start")
        await asyncio.to_thread(scorer.warmup)
        log.info("sentiment.warmup.done")
    except Exception as exc:  # pragma: no cover — background best-effort
        log.warning("sentiment.warmup.error", error=str(exc))


@asynccontextmanager
async def lifespan(_: FastAPI):
    # Apply pending migrations so existing local databases keep working.
    upgrade_to_head()
    start_scheduler()
    warmup_task: asyncio.Task | None = None
    if settings.sentiment_warmup_enabled:
        warmup_task = asyncio.create_task(_warm_sentiment())
    try:
        yield
    finally:
        if warmup_task is not None:
            if not warmup_task.done():
                warmup_task.cancel()
            with suppress(asyncio.CancelledError):
                await warmup_task
        stop_scheduler()
        await close_http_client()


app = FastAPI(title=settings.app_name, debug=settings.debug, lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_origin_regex=settings.cors_origin_regex,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(api_router, prefix=settings.api_prefix)


@app.exception_handler(BudgetExceededError)
async def _budget_exceeded(_: Request, exc: BudgetExceededError) -> JSONResponse:
    return JSONResponse(
        status_code=402,
        content={
            "error": "budget_exceeded",
            "budget_kind": exc.kind,
            "spent_usd": exc.spent_usd,
            "limit_usd": exc.limit_usd,
            "incremental_usd": exc.incremental_usd,
        },
    )


@app.exception_handler(NoLLMProviderConfigured)
async def _no_provider(_: Request, exc: NoLLMProviderConfigured) -> JSONResponse:
    return JSONResponse(
        status_code=503,
        content={"error": "no_llm_provider_configured", "detail": str(exc)},
    )


@app.exception_handler(LLMProviderError)
async def _provider_fault(_: Request, exc: LLMProviderError) -> JSONResponse:
    return JSONResponse(
        status_code=502,
        content={
            "error": "llm_provider_error",
            "model": exc.model,
            "detail": str(exc),
        },
    )


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}
