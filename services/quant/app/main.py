"""FastAPI application factory and runtime wiring for NSE QuantLab."""

from __future__ import annotations

import logging
import sys
from contextlib import asynccontextmanager
from pathlib import Path
from typing import AsyncIterator, Optional

_SERVICE_ROOT = Path(__file__).resolve().parents[1]
if str(_SERVICE_ROOT) not in sys.path:
    sys.path.insert(0, str(_SERVICE_ROOT))

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.routes import router, signal_alias_router
from app.core.auth import redact_secrets
from app.core.config import Settings, get_settings
from app.db.repository import (
    ConflictError,
    DomainValidationError,
    NotFoundError,
    TradingRepository,
)
from app.market_data.providers import MarketDataUnavailableError
from app.market_data.service import MarketDataService
from app.services.assistant import GroundedAIAssistant
from app.services.execution import PaperExecutionService
from app.services.signal_service import SignalService, SignalServiceError
from app.services.stock_analyst import StockAnalysisService


def _configure_logging(level_name: str) -> None:
    lvl = getattr(logging, str(level_name or "INFO").strip().upper(), logging.INFO)
    logging.basicConfig(
        level=lvl,
        format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
    )


def create_app(
    settings: Optional[Settings] = None,
    repo: Optional[TradingRepository] = None,
    market_service: Optional[MarketDataService] = None,
    stock_analyst: Optional[StockAnalysisService] = None,
    signal_service: Optional[SignalService] = None,
) -> FastAPI:
    """Create and configure a FastAPI app instance with isolated dependencies."""
    effective_settings = settings or get_settings()
    _configure_logging(effective_settings.log_level)
    owns_repo = repo is None
    effective_repo = repo or TradingRepository.from_settings(effective_settings)
    effective_market = market_service or MarketDataService(
        settings=effective_settings,
        bar_cache_store=effective_repo,
    )
    execution_service = PaperExecutionService(effective_repo, effective_market)
    assistant = GroundedAIAssistant(effective_repo, effective_settings)
    effective_stock_analyst = stock_analyst or StockAnalysisService(
        effective_market, effective_settings
    )
    effective_signal_service = signal_service or SignalService(
        settings=effective_settings,
        repo=effective_repo,
        market_service=effective_market,
    )

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        try:
            yield
        finally:
            if owns_repo:
                effective_repo.close()

    fastapi_app = FastAPI(
        title="Vijay TradeLab Quantitative & Execution API",
        version="1.0.0",
        description=(
            "Virtual NSE/BSE paper trading simulator, historical backtester, "
            "and grounded trade research API. Zero real-money routing."
        ),
        lifespan=lifespan,
    )

    fastapi_app.state.settings = effective_settings
    fastapi_app.state.repo = effective_repo
    fastapi_app.state.market_service = effective_market
    fastapi_app.state.execution_service = execution_service
    fastapi_app.state.assistant = assistant
    fastapi_app.state.stock_analyst = effective_stock_analyst
    fastapi_app.state.signal_service = effective_signal_service

    if settings is not None:
        fastapi_app.dependency_overrides[get_settings] = lambda: effective_settings

    cors_origins = effective_settings.cors_origin_list or [
        "http://127.0.0.1:3000",
        "http://localhost:3000",
    ]
    fastapi_app.add_middleware(
        CORSMiddleware,
        allow_origins=cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @fastapi_app.middleware("http")
    async def _security_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault(
            "Permissions-Policy", "camera=(), microphone=(), geolocation=()"
        )
        return response

    from decimal import InvalidOperation

    @fastapi_app.exception_handler(MarketDataUnavailableError)
    async def _handle_market_unavailable(
        _request: Request, exc: MarketDataUnavailableError
    ) -> JSONResponse:
        return JSONResponse(
            status_code=503,
            content={"detail": redact_secrets(str(exc)), "code": "MARKET_DATA_UNAVAILABLE"},
        )

    @fastapi_app.exception_handler(NotFoundError)
    async def _handle_not_found(
        _request: Request, exc: NotFoundError
    ) -> JSONResponse:
        return JSONResponse(status_code=404, content={"detail": str(exc)})

    @fastapi_app.exception_handler(ConflictError)
    async def _handle_conflict(
        _request: Request, exc: ConflictError
    ) -> JSONResponse:
        return JSONResponse(status_code=409, content={"detail": str(exc)})

    @fastapi_app.exception_handler(DomainValidationError)
    async def _handle_domain_validation(
        _request: Request, exc: DomainValidationError
    ) -> JSONResponse:
        return JSONResponse(status_code=400, content={"detail": redact_secrets(str(exc))})

    @fastapi_app.exception_handler(InvalidOperation)
    async def _handle_invalid_decimal(
        _request: Request, _exc: InvalidOperation
    ) -> JSONResponse:
        return JSONResponse(status_code=400, content={"detail": "Invalid numeric parameter value."})

    @fastapi_app.exception_handler(ValueError)
    async def _handle_value_error(
        _request: Request, exc: ValueError
    ) -> JSONResponse:
        return JSONResponse(status_code=400, content={"detail": redact_secrets(str(exc))})

    @fastapi_app.exception_handler(SignalServiceError)
    async def _handle_signal_error(
        _request: Request, exc: SignalServiceError
    ) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={"detail": redact_secrets(exc.detail), "code": exc.code},
        )

    fastapi_app.include_router(router)
    fastapi_app.include_router(signal_alias_router)
    return fastapi_app


app = create_app()
