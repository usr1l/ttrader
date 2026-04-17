from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.routes import api_router
from app.common.http import close_http_client
from app.common.logging import configure_logging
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


@asynccontextmanager
async def lifespan(_: FastAPI):
    # Schema is managed by Alembic — run `alembic upgrade head` before booting.
    start_scheduler()
    try:
        yield
    finally:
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
