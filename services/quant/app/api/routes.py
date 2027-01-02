"""FastAPI v1 REST routes for NSE QuantLab market data, trading, analytics, and AI research."""

from __future__ import annotations

import threading
import time
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Any, Literal, Optional

from fastapi import APIRouter, Body, Depends, HTTPException, Query, Request, Response, status
from pydantic import Field

from app.core.auth import (
    AuthenticatedUser,
    describe_auth_mode,
    get_client_ip,
    get_current_user,
    is_local_multiuser_enabled,
    issue_local_account_jwt,
    issue_password_reset_token,
    rate_limiter,
    verify_password,
    verify_password_reset_token,
)
from app.core.config import Settings, get_settings
from app.db.repository import DomainValidationError, TradingRepository
from app.market_data.catalog import (
    NSE_STOCK_CATALOG,
    get_catalog_entry,
    get_sector,
    normalize_symbol,
    resolve_exchange,
    search_catalog,
    search_symbols,
)
from app.market_data.flow_service import MarketFlowService
from app.market_data.providers import MarketDataUnavailableError
from app.market_data.service import MarketDataService
from app.quant.backtester import run_backtest
from app.quant.scanner import scan_universe
from app.quant.screens import (
    compare_stocks,
    get_morning_brief,
    get_screen_result,
    get_screens_overview,
    get_stock_metrics,
)
from app.quant.sp1_screener import run_sp1_screener
from app.schemas.analysis import (
    Sp1ScreenerRequest,
    Sp1ScreenerResponse,
    Sp1UniverseId,
    StockAnalysisRequest,
    StockAnalysisResponse,
)
from app.schemas.screens import (
    CompareResponse,
    MorningBriefResponse,
    ScreenResultResponse,
    ScreensOverviewResponse,
    StockMetricsResponse,
)
from app.schemas.backtest import (
    BacktestRunRequest,
    BacktestRunResult,
    PortfolioAnalyticsResponse,
)
from app.schemas.common import (
    EmotionalState,
    Exchange,
    HealthStatus,
    OrderSide,
    OrderStatus,
    StrictBaseModel,
)
from app.schemas.journal import (
    AIAssistantQueryRequest,
    AIAssistantQueryResponse,
    AlertCreateRequest,
    JournalEntryCreateRequest,
    JournalEntryRecord,
    JournalEntryUpdateRequest,
    StrategyCreateRequest,
    StrategyRecord,
    StrategyUpdateRequest,
    WatchlistAddItemRequest,
    WatchlistCreateRequest,
    WatchlistReorderRequest,
    WatchlistUpdateRequest,
)
from app.schemas.market import (
    CandleSeriesResponse,
    FlowTimeframe,
    MarketDepthResponse,
    MarketFlowResponse,
    MarketOverviewResponse,
    MarketStatusInfo,
    ProviderHealthItem,
    QuoteSnapshot,
    ScannerHit,
    ScannerRequest,
    SymbolSearchItem,
)
from app.schemas.signal import SignalResponse
from app.schemas.telemetry import SystemTelemetryResponse
from app.schemas.profile import (
    AccountAuthResponse,
    AccountLoginRequest,
    AccountRegisterRequest,
    ForgotPasswordRequest,
    ForgotPasswordResponse,
    PasswordChangeRequest,
    PublicAccountSummary,
    ResetPasswordRequest,
    UserProfileSettingsResponse,
    UserProfileSettingsUpdateRequest,
)
from app.schemas.trading import (
    FundsAdjustmentRequest,
    FundsLedgerItem,
    OrderModifyRequest,
    OrderPlaceRequest,
    OrderPreviewRequest,
    OrderPreviewResponse,
    OrderRecord,
    PortfolioCreateRequest,
    PortfolioResetRequest,
    PortfolioResetResponse,
    PortfolioSummary,
    PortfolioWorkspaceResponse,
    PositionUpdateRequest,
    PositionView,
    TradeHistoryResponse,
)
from app.services.assistant import GroundedAIAssistant
from app.services.execution import PaperExecutionService
from app.services.signal_service import SignalService
from app.services.stock_analyst import StockAnalysisService

router = APIRouter(prefix="/api/v1")
signal_alias_router = APIRouter(prefix="/api")

_DEFAULT_SCANNER_SYMBOLS: tuple[str, ...] = tuple(list(NSE_STOCK_CATALOG.keys())[:15])


class ProcessRestingOrdersRequest(StrictBaseModel):
    portfolio_id: Optional[str] = None


class WatchlistItemResponse(StrictBaseModel):
    id: str
    watchlist_id: str
    symbol: str
    exchange: Exchange
    notes: str = ""
    sort_order: int = 0
    company_name: str = ""
    sector: str = ""
    last_price: Optional[Decimal] = None
    prev_close: Optional[Decimal] = None
    change_pct: Optional[Decimal] = None
    freshness_tier: Optional[str] = None
    data_source: Optional[str] = None
    added_at: datetime


class WatchlistResponse(StrictBaseModel):
    id: str
    name: str
    created_at: datetime
    items: list[WatchlistItemResponse] = Field(default_factory=list)


class PriceAlertResponse(StrictBaseModel):
    id: str
    user_id: str
    symbol: str
    exchange: Exchange
    condition: str
    threshold: Decimal
    is_active: bool
    triggered: bool = False
    status: str = "ACTIVE"
    message: str = ""
    triggered_at: Optional[datetime] = None
    created_at: datetime


class AlertEvaluationResponse(StrictBaseModel):
    evaluated_count: int
    triggered_count: int
    triggered_alerts: list[PriceAlertResponse] = Field(default_factory=list)


def get_repo(request: Request) -> TradingRepository:
    return request.app.state.repo


def get_market_service(request: Request) -> MarketDataService:
    return request.app.state.market_service


def get_execution_service(request: Request) -> PaperExecutionService:
    return request.app.state.execution_service


def get_assistant(request: Request) -> GroundedAIAssistant:
    return request.app.state.assistant


def get_stock_analyst(request: Request) -> StockAnalysisService:
    return request.app.state.stock_analyst


def get_signal_service(request: Request) -> SignalService:
    return request.app.state.signal_service


# ------------------------------------------------------------------
# Health
# ------------------------------------------------------------------
@router.get("/health", response_model=HealthStatus, tags=["Health"])
def get_health(
    settings: Settings = Depends(get_settings),
    repo: TradingRepository = Depends(get_repo),
    market_service: MarketDataService = Depends(get_market_service),
) -> HealthStatus:
    db_ok, latency_ms = repo.probe_database()
    return HealthStatus(
        status="ok" if db_ok else "degraded",
        db_mode=repo.db_mode,
        db_healthy=db_ok,
        latency_ms=latency_ms,
        auth_mode=describe_auth_mode(settings),
        active_quote_provider=market_service.get_active_quote_provider_name(),
        available_providers=market_service.get_available_provider_ids(),
        timestamp=datetime.now(timezone.utc),
    )


@router.get("/system/telemetry", response_model=SystemTelemetryResponse, tags=["Health"])
def get_system_telemetry(
    user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
    repo: TradingRepository = Depends(get_repo),
    market_service: MarketDataService = Depends(get_market_service),
) -> SystemTelemetryResponse:
    db_ok, latency_ms = repo.probe_database()
    telemetry = repo.get_platform_telemetry(user.id)
    return SystemTelemetryResponse(
        status="ok" if db_ok else "degraded",
        db_mode=repo.db_mode,
        db_healthy=db_ok,
        db_latency_ms=latency_ms,
        auth_mode=describe_auth_mode(settings),
        active_quote_provider=market_service.get_active_quote_provider_name(),
        environment=settings.app_env,
        is_vercel=settings.is_vercel,
        stats=telemetry["stats"],
        recent_audit_events=telemetry["recent_audit_events"],
        leaderboard=telemetry["leaderboard"],
        timestamp=datetime.now(timezone.utc),
    )


# ------------------------------------------------------------------
# Market Data
# ------------------------------------------------------------------
@router.get("/market/quote/{symbol}", response_model=QuoteSnapshot, tags=["Market Data"])
def get_market_quote(
    symbol: str,
    response: Response,
    exchange: Exchange = Exchange.NSE,
    market_service: MarketDataService = Depends(get_market_service),
) -> QuoteSnapshot:
    response.headers["Cache-Control"] = "public, s-maxage=30, stale-while-revalidate=120"
    return market_service.get_quote(symbol, exchange=exchange)


@router.get("/market/depth/{symbol}", response_model=MarketDepthResponse, tags=["Market Data"])
def get_market_depth(
    symbol: str,
    exchange: Exchange = Exchange.NSE,
    _user: AuthenticatedUser = Depends(get_current_user),
    market_service: MarketDataService = Depends(get_market_service),
) -> MarketDepthResponse:
    return market_service.get_market_depth(symbol, exchange=exchange)


@router.get("/market/candles/{symbol}", response_model=CandleSeriesResponse, tags=["Market Data"])
def get_market_candles(
    symbol: str,
    response: Response,
    exchange: Exchange = Exchange.NSE,
    timeframe: str = "1d",
    bars: int = Query(default=120, ge=1, le=2000),
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    market_service: MarketDataService = Depends(get_market_service),
) -> CandleSeriesResponse:
    response.headers["Cache-Control"] = "public, s-maxage=300, stale-while-revalidate=1800"
    return market_service.get_candles(
        symbol,
        exchange=exchange,
        timeframe=timeframe,
        bars=bars,
        start_date=start_date,
        end_date=end_date,
    )


@router.get("/market/search", response_model=list[SymbolSearchItem], tags=["Market Data"])
def search_market_symbols(
    q: str = "",
    sector: Optional[str] = None,
    exchange: Exchange = Exchange.NSE,
    limit: int = Query(default=25, ge=1, le=100),
    include_quotes: bool = False,
    market_service: MarketDataService = Depends(get_market_service),
) -> list[SymbolSearchItem]:
    if sector and sector.strip():
        sec_needle = sector.strip().lower()
        items = [
            SymbolSearchItem(
                symbol=entry.symbol,
                exchange=exchange,
                company_name=entry.company_name,
                sector=entry.sector,
                index_universe=entry.index_universe,
            )
            for entry in NSE_STOCK_CATALOG.values()
            if entry.sector.lower() == sec_needle
            and (not q.strip() or q.strip().upper() in entry.symbol or q.strip().lower() in entry.company_name.lower())
        ][:limit]
    else:
        items = search_symbols(q, exchange=exchange, limit=limit)
    if not include_quotes or not items:
        return items
    batch = market_service.get_quotes_batch([(it.symbol, it.exchange) for it in items[:15]])
    enriched: list[SymbolSearchItem] = []
    for it in items:
        quote = batch.get((it.symbol, it.exchange.value))
        if quote is not None:
            enriched.append(
                it.model_copy(
                    update={
                        "last_price": quote.last_price,
                        "change_pct": quote.change_pct,
                        "freshness_tier": quote.freshness_tier,
                    }
                )
            )
        else:
            enriched.append(it)
    return enriched


@router.get("/market/status", response_model=MarketStatusInfo, tags=["Market Data"])
def get_market_status(
    response: Response,
    exchange: Exchange = Exchange.NSE,
    market_service: MarketDataService = Depends(get_market_service),
) -> MarketStatusInfo:
    response.headers["Cache-Control"] = "public, s-maxage=60, stale-while-revalidate=120"
    return market_service.get_market_status(exchange=exchange)


@router.get("/market/overview", response_model=MarketOverviewResponse, tags=["Market Data"])
def get_market_overview(
    response: Response,
    market_service: MarketDataService = Depends(get_market_service),
) -> MarketOverviewResponse:
    response.headers["Cache-Control"] = "public, s-maxage=60, stale-while-revalidate=300"
    return market_service.get_market_overview()


@router.get("/market/flow", response_model=MarketFlowResponse, tags=["Market Data"])
def get_market_flow(
    response: Response,
    timeframe: FlowTimeframe = Query(default="daily"),
    market_service: MarketDataService = Depends(get_market_service),
    settings: Settings = Depends(get_settings),
) -> MarketFlowResponse:
    response.headers["Cache-Control"] = "public, s-maxage=60, stale-while-revalidate=300"
    flow_service = MarketFlowService(
        market_service=market_service,
        database_url=settings.database_url,
    )
    return flow_service.get_flow(timeframe)


@router.get("/market/delivery", tags=["Market Data"])
def get_market_delivery_scan(
    response: Response,
    timeframe: FlowTimeframe = Query(default="daily"),
    limit: int = Query(default=120, ge=1, le=500),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    from app.market_data.delivery_service import DeliveryScannerService

    response.headers["Cache-Control"] = "public, s-maxage=300, stale-while-revalidate=900"
    svc = DeliveryScannerService(database_url=settings.database_url)
    return svc.get_delivery_scan(timeframe=timeframe, limit=limit)


@router.get("/funner-scan/config", tags=["Market Data"])
def get_funner_scan_config() -> dict[str, Any]:
    from app.market_data.funner_scan_service import load_funner_config

    return load_funner_config()


@router.post("/funner-scan/run", tags=["Market Data"])
def post_funner_scan_run(
    payload: dict[str, Any],
    market_service: MarketDataService = Depends(get_market_service),
) -> dict[str, Any]:
    from app.market_data.funner_scan_service import run_funner_scan

    mode = payload.get("mode", "strict")
    if mode not in ("strict", "weighted"):
        mode = "strict"
    filters = payload.get("filters") if isinstance(payload.get("filters"), dict) else {}
    universe = payload.get("universe", "nifty500")
    if not isinstance(universe, str) or not universe.strip():
        universe = "nifty500"
    up_to_stage = payload.get("up_to_stage", 5)
    max_results = payload.get("max_results", 200)
    result = run_funner_scan(
        market_service=market_service,
        filters=filters,
        mode=mode,
        universe=universe.strip(),
        up_to_stage=int(up_to_stage) if isinstance(up_to_stage, (int, float)) else 5,
        max_results=int(max_results) if isinstance(max_results, (int, float)) else 200,
    )
    return result


@router.get("/market/quotes", response_model=list[QuoteSnapshot], tags=["Market Data"])
def get_market_quotes_batch(
    symbols: str = Query(..., min_length=1),
    exchange: Exchange = Exchange.NSE,
    market_service: MarketDataService = Depends(get_market_service),
) -> list[QuoteSnapshot]:
    raw_list = [s.strip().upper() for s in symbols.split(",") if s.strip()][:50]
    req_items: list[tuple[str, Exchange]] = []
    for sym in raw_list:
        clean_sym, _, _ = normalize_symbol(sym, exchange)
        eff_exch = resolve_exchange(sym, exchange)
        req_items.append((clean_sym, eff_exch))
    quote_map = market_service.get_quotes_batch(req_items)
    return [quote_map[(s, ex.value)] for s, ex in req_items if (s, ex.value) in quote_map]


@router.get(
    "/market/provider-status",
    response_model=list[ProviderHealthItem],
    tags=["Market Data"],
)
def get_market_provider_status(
    _user: AuthenticatedUser = Depends(get_current_user),
    market_service: MarketDataService = Depends(get_market_service),
) -> list[ProviderHealthItem]:
    return market_service.get_provider_statuses()


# ------------------------------------------------------------------
# Portfolios & Virtual Funds
# ------------------------------------------------------------------
@router.get("/portfolios", response_model=list[PortfolioSummary], tags=["Portfolios"])
def list_portfolios(
    user: AuthenticatedUser = Depends(get_current_user),
    execution_service: PaperExecutionService = Depends(get_execution_service),
) -> list[PortfolioSummary]:
    return execution_service.list_portfolio_summaries(user.id)


@router.post(
    "/portfolios",
    response_model=PortfolioSummary,
    status_code=status.HTTP_201_CREATED,
    tags=["Portfolios"],
)
def create_portfolio(
    req: PortfolioCreateRequest,
    user: AuthenticatedUser = Depends(get_current_user),
    repo: TradingRepository = Depends(get_repo),
    execution_service: PaperExecutionService = Depends(get_execution_service),
) -> PortfolioSummary:
    created = repo.create_portfolio(user.id, req)
    summary, _, _ = execution_service.build_portfolio_summary(user.id, created["id"])
    return summary


@router.get(
    "/portfolios/{portfolio_id}/summary",
    response_model=PortfolioWorkspaceResponse,
    tags=["Portfolios"],
)
def get_portfolio_summary(
    portfolio_id: str,
    user: AuthenticatedUser = Depends(get_current_user),
    execution_service: PaperExecutionService = Depends(get_execution_service),
) -> PortfolioWorkspaceResponse:
    return execution_service.get_workspace(user.id, portfolio_id)


@router.get(
    "/portfolios/{portfolio_id}/funds",
    response_model=list[FundsLedgerItem],
    tags=["Portfolios"],
)
def get_portfolio_funds_ledger(
    portfolio_id: str,
    limit: int = Query(default=200, ge=1, le=1000),
    user: AuthenticatedUser = Depends(get_current_user),
    repo: TradingRepository = Depends(get_repo),
) -> list[FundsLedgerItem]:
    return repo.list_funds_ledger(user.id, portfolio_id, limit=limit)


@router.post(
    "/portfolios/{portfolio_id}/funds",
    response_model=FundsLedgerItem,
    tags=["Portfolios"],
)
def adjust_portfolio_funds(
    portfolio_id: str,
    req: FundsAdjustmentRequest,
    user: AuthenticatedUser = Depends(get_current_user),
    repo: TradingRepository = Depends(get_repo),
) -> FundsLedgerItem:
    return repo.adjust_funds(user.id, portfolio_id, req)


@router.post(
    "/portfolios/{portfolio_id}/reset",
    response_model=PortfolioResetResponse,
    tags=["Portfolios"],
)
def reset_portfolio(
    portfolio_id: str,
    req: PortfolioResetRequest,
    request: Request,
    user: AuthenticatedUser = Depends(get_current_user),
    repo: TradingRepository = Depends(get_repo),
    execution_service: PaperExecutionService = Depends(get_execution_service),
) -> PortfolioResetResponse:
    res = execution_service.reset_portfolio(user.id, portfolio_id, req)
    repo.record_audit_log(
        user_id=user.id,
        event_type="PORTFOLIO_RESET",
        actor_mode=user.auth_mode,
        target_id=portfolio_id,
        ip_address=get_client_ip(request),
        metadata={
            "archived_positions": res.archived_positions,
            "cancelled_orders": res.cancelled_orders,
            "new_initial_capital": str(res.portfolio.initial_capital),
        },
    )
    return res


# ------------------------------------------------------------------
# Permanent Trade History
# ------------------------------------------------------------------
@router.get("/trades", response_model=TradeHistoryResponse, tags=["Trade History"])
def list_trade_history(
    portfolio_id: str,
    symbol: Optional[str] = None,
    side: Optional[OrderSide] = None,
    date_from: Optional[datetime] = None,
    date_to: Optional[datetime] = None,
    sort_by: str = Query(
        default="executed_at",
        pattern="^(executed_at|realized_net_pnl|pnl_pct|holding_days|execution_price|quantity|symbol)$",
    ),
    sort_dir: str = Query(default="desc", pattern="^(asc|desc)$"),
    user: AuthenticatedUser = Depends(get_current_user),
    execution_service: PaperExecutionService = Depends(get_execution_service),
) -> TradeHistoryResponse:
    return execution_service.get_trade_history(
        user.id,
        portfolio_id,
        symbol=symbol,
        exact_symbol=False,
        side=side,
        date_from=date_from,
        date_to=date_to,
        sort_by=sort_by,
        sort_dir=sort_dir,
    )


@router.get(
    "/trades/symbol/{symbol}",
    response_model=TradeHistoryResponse,
    tags=["Trade History"],
)
def list_symbol_trade_history(
    symbol: str,
    portfolio_id: str,
    user: AuthenticatedUser = Depends(get_current_user),
    execution_service: PaperExecutionService = Depends(get_execution_service),
) -> TradeHistoryResponse:
    return execution_service.get_trade_history(
        user.id,
        portfolio_id,
        symbol=symbol,
        exact_symbol=True,
    )


# ------------------------------------------------------------------
# Orders & Simulated Execution
# ------------------------------------------------------------------
@router.post("/orders/preview", response_model=OrderPreviewResponse, tags=["Orders"])
def preview_order(
    req: OrderPreviewRequest,
    user: AuthenticatedUser = Depends(get_current_user),
    execution_service: PaperExecutionService = Depends(get_execution_service),
) -> OrderPreviewResponse:
    return execution_service.preview_order(user.id, req)


@router.get("/orders", response_model=list[OrderRecord], tags=["Orders"])
def list_orders(
    portfolio_id: Optional[str] = None,
    status_filter: Optional[OrderStatus] = Query(default=None, alias="status"),
    user: AuthenticatedUser = Depends(get_current_user),
    repo: TradingRepository = Depends(get_repo),
) -> list[OrderRecord]:
    return repo.list_orders(user.id, portfolio_id=portfolio_id, status=status_filter)


@router.post("/orders", response_model=OrderRecord, tags=["Orders"])
def place_order(
    req: OrderPlaceRequest,
    user: AuthenticatedUser = Depends(get_current_user),
    execution_service: PaperExecutionService = Depends(get_execution_service),
) -> OrderRecord:
    return execution_service.place_order(user.id, req)


@router.post("/orders/{order_id}/cancel", response_model=OrderRecord, tags=["Orders"])
def cancel_order(
    order_id: str,
    user: AuthenticatedUser = Depends(get_current_user),
    execution_service: PaperExecutionService = Depends(get_execution_service),
) -> OrderRecord:
    return execution_service.cancel_order(user.id, order_id)


@router.patch("/orders/{order_id}", response_model=OrderRecord, tags=["Orders"])
def modify_order(
    order_id: str,
    req: OrderModifyRequest,
    user: AuthenticatedUser = Depends(get_current_user),
    execution_service: PaperExecutionService = Depends(get_execution_service),
) -> OrderRecord:
    return execution_service.modify_order(user.id, order_id, req)


@router.patch(
    "/portfolios/{portfolio_id}/positions/{position_id}",
    response_model=PositionView,
    tags=["Portfolios"],
)
def update_position_metadata(
    portfolio_id: str,
    position_id: str,
    req: PositionUpdateRequest,
    user: AuthenticatedUser = Depends(get_current_user),
    execution_service: PaperExecutionService = Depends(get_execution_service),
) -> PositionView:
    return execution_service.update_position_meta(user.id, portfolio_id, position_id, req)


@router.post(
    "/orders/process-resting",
    response_model=list[OrderRecord],
    tags=["Orders"],
)
def process_resting_orders(
    portfolio_id: Optional[str] = Query(default=None),
    body: Optional[ProcessRestingOrdersRequest] = Body(default=None),
    user: AuthenticatedUser = Depends(get_current_user),
    execution_service: PaperExecutionService = Depends(get_execution_service),
) -> list[OrderRecord]:
    target_pid = portfolio_id or (body.portfolio_id if body is not None else None)
    return execution_service.process_resting_orders(user.id, portfolio_id=target_pid)


# ------------------------------------------------------------------
# Strategies & Journal
# ------------------------------------------------------------------
@router.get("/strategies", response_model=list[StrategyRecord], tags=["Strategies"])
def list_strategies(
    user: AuthenticatedUser = Depends(get_current_user),
    repo: TradingRepository = Depends(get_repo),
) -> list[StrategyRecord]:
    return repo.list_strategies(user.id)


@router.post(
    "/strategies",
    response_model=StrategyRecord,
    status_code=status.HTTP_201_CREATED,
    tags=["Strategies"],
)
def create_strategy(
    req: StrategyCreateRequest,
    user: AuthenticatedUser = Depends(get_current_user),
    repo: TradingRepository = Depends(get_repo),
) -> StrategyRecord:
    return repo.create_strategy(user.id, req)


@router.patch("/strategies/{strategy_id}", response_model=StrategyRecord, tags=["Strategies"])
def update_strategy(
    strategy_id: str,
    req: StrategyUpdateRequest,
    user: AuthenticatedUser = Depends(get_current_user),
    repo: TradingRepository = Depends(get_repo),
) -> StrategyRecord:
    return repo.update_strategy(user.id, strategy_id, req)


@router.delete("/strategies/{strategy_id}", tags=["Strategies"])
def delete_strategy(
    strategy_id: str,
    user: AuthenticatedUser = Depends(get_current_user),
    repo: TradingRepository = Depends(get_repo),
) -> dict[str, Any]:
    return repo.delete_strategy(user.id, strategy_id)


@router.get("/journal", response_model=list[JournalEntryRecord], tags=["Journal"])
def list_journal_entries(
    portfolio_id: Optional[str] = None,
    symbol: Optional[str] = None,
    emotional_state: Optional[EmotionalState] = None,
    user: AuthenticatedUser = Depends(get_current_user),
    repo: TradingRepository = Depends(get_repo),
) -> list[JournalEntryRecord]:
    return repo.list_journal_entries(
        user.id,
        portfolio_id=portfolio_id,
        symbol=symbol,
        emotional_state=emotional_state,
    )


@router.post(
    "/journal",
    response_model=JournalEntryRecord,
    status_code=status.HTTP_201_CREATED,
    tags=["Journal"],
)
def create_journal_entry(
    req: JournalEntryCreateRequest,
    user: AuthenticatedUser = Depends(get_current_user),
    repo: TradingRepository = Depends(get_repo),
) -> JournalEntryRecord:
    return repo.create_journal_entry(user.id, req)


@router.patch(
    "/journal/{entry_id}",
    response_model=JournalEntryRecord,
    tags=["Journal"],
)
def update_journal_entry(
    entry_id: str,
    req: JournalEntryUpdateRequest,
    user: AuthenticatedUser = Depends(get_current_user),
    repo: TradingRepository = Depends(get_repo),
) -> JournalEntryRecord:
    return repo.update_journal_entry(user.id, entry_id, req)


@router.delete("/journal/{entry_id}", tags=["Journal"])
def delete_journal_entry(
    entry_id: str,
    user: AuthenticatedUser = Depends(get_current_user),
    repo: TradingRepository = Depends(get_repo),
) -> dict[str, Any]:
    return repo.delete_journal_entry(user.id, entry_id)


# ------------------------------------------------------------------
# Quantitative Analytics
# ------------------------------------------------------------------
@router.get(
    "/analytics/{portfolio_id}",
    response_model=PortfolioAnalyticsResponse,
    tags=["Analytics"],
)
def get_portfolio_analytics(
    portfolio_id: str,
    user: AuthenticatedUser = Depends(get_current_user),
    execution_service: PaperExecutionService = Depends(get_execution_service),
    assistant: GroundedAIAssistant = Depends(get_assistant),
) -> PortfolioAnalyticsResponse:
    insights = assistant.build_portfolio_insights(user.id, portfolio_id)
    return execution_service.build_portfolio_analytics(
        user.id, portfolio_id, ai_insights=insights
    )


# ------------------------------------------------------------------
# Historical Backtesting (Strictly Isolated from Paper Portfolios)
# ------------------------------------------------------------------
@router.post("/backtests/run", response_model=BacktestRunResult, tags=["Backtests"])
def run_historical_backtest(
    req: BacktestRunRequest,
    user: AuthenticatedUser = Depends(get_current_user),
    repo: TradingRepository = Depends(get_repo),
    market_service: MarketDataService = Depends(get_market_service),
) -> BacktestRunResult:
    if req.start_date > req.end_date:
        raise DomainValidationError("start_date must be on or before end_date.")

    seen_syms: set[str] = set()
    clean_req_symbols: list[str] = []
    bars_by_symbol: dict[str, list[Any]] = {}
    for raw_sym in req.symbols:
        sym_key = raw_sym.strip().upper()
        if not sym_key:
            continue
        clean_sym, _, _ = normalize_symbol(sym_key, req.exchange)
        eff_exch = resolve_exchange(sym_key, req.exchange)
        if clean_sym in seen_syms:
            continue
        seen_syms.add(clean_sym)
        clean_req_symbols.append(clean_sym)
        bars_by_symbol[clean_sym] = market_service.get_historical_bars(
            clean_sym,
            exchange=eff_exch,
            timeframe=req.timeframe,
            start_date=req.start_date,
            end_date=req.end_date,
        )

    if not bars_by_symbol:
        raise DomainValidationError("At least one valid symbol is required for backtest.")

    normalized_req = req.model_copy(update={"symbols": clean_req_symbols})
    data_source = market_service.get_active_quote_provider_name()
    result = run_backtest(normalized_req, bars_by_symbol, data_source=data_source)

    params_payload = {
        **req.params,
        "exchange": req.exchange.value,
        "position_size_pct": str(req.position_size_pct),
        "stop_loss_pct": str(req.stop_loss_pct),
        "target_pct": str(req.target_pct),
        "in_sample_ratio": str(req.in_sample_ratio),
    }
    strategy_id = (
        req.strategy_id.strip()
        if req.strategy_id and req.strategy_id.strip()
        else None
    )
    return repo.save_backtest_run(user.id, strategy_id, result, params_payload)


@router.get("/backtests", response_model=list[BacktestRunResult], tags=["Backtests"])
def list_backtests(
    user: AuthenticatedUser = Depends(get_current_user),
    repo: TradingRepository = Depends(get_repo),
) -> list[BacktestRunResult]:
    return repo.list_backtest_runs(user.id)


@router.get("/backtests/{run_id}", response_model=BacktestRunResult, tags=["Backtests"])
def get_backtest_detail(
    run_id: str,
    user: AuthenticatedUser = Depends(get_current_user),
    repo: TradingRepository = Depends(get_repo),
) -> BacktestRunResult:
    return repo.get_backtest_run(user.id, run_id)


@router.delete("/backtests/{run_id}", tags=["Backtests"])
def delete_backtest(
    run_id: str,
    user: AuthenticatedUser = Depends(get_current_user),
    repo: TradingRepository = Depends(get_repo),
) -> dict[str, Any]:
    return repo.delete_backtest_run(user.id, run_id)


# ------------------------------------------------------------------
# Market Scanner
# ------------------------------------------------------------------
@router.post("/scanner/run", response_model=list[ScannerHit], tags=["Scanner"])
def run_market_scanner(
    req: ScannerRequest,
    _user: AuthenticatedUser = Depends(get_current_user),
    market_service: MarketDataService = Depends(get_market_service),
) -> list[ScannerHit]:
    raw_symbols = req.symbols if req.symbols else list(_DEFAULT_SCANNER_SYMBOLS)
    if req.rsi_above is not None and req.rsi_below is not None and req.rsi_above >= req.rsi_below:
        raise DomainValidationError("rsi_above must be less than rsi_below when both filters are set.")
    bars_by_symbol: dict[str, tuple[QuoteSnapshot, list[Any]]] = {}
    last_error: Optional[MarketDataUnavailableError] = None

    resolved_targets: list[tuple[str, Exchange]] = []
    seen_scan: set[tuple[str, str]] = set()
    for raw_sym in raw_symbols:
        sym = raw_sym.strip().upper()
        if not sym:
            continue
        clean_sym, _, _ = normalize_symbol(sym, req.exchange)
        eff_exch = resolve_exchange(sym, req.exchange)
        tkey = (clean_sym, eff_exch.value)
        if tkey not in seen_scan:
            seen_scan.add(tkey)
            resolved_targets.append((clean_sym, eff_exch))

    batch_quotes = market_service.get_quotes_batch(resolved_targets)

    for clean_sym, eff_exch in resolved_targets:
        try:
            quote = batch_quotes.get((clean_sym, eff_exch.value)) or market_service.get_quote(
                clean_sym, exchange=eff_exch
            )
            bars = market_service.get_historical_bars(
                clean_sym,
                exchange=eff_exch,
                timeframe=req.timeframe,
                limit=120,
            )
            bars_by_symbol[clean_sym] = (quote, bars)
        except MarketDataUnavailableError as exc:
            last_error = exc
            continue

    if not bars_by_symbol and last_error is not None:
        raise last_error

    scan_req = req.model_copy(update={"symbols": list(bars_by_symbol.keys())})
    return scan_universe(scan_req, bars_by_symbol)


# ------------------------------------------------------------------
# Watchlists & Alerts
# ------------------------------------------------------------------
def _enrich_watchlist(
    wl: dict[str, Any],
    quote_map: Optional[dict[tuple[str, str], QuoteSnapshot]] = None,
) -> WatchlistResponse:
    items: list[WatchlistItemResponse] = []
    for item in wl.get("items", []):
        sym = str(item["symbol"])
        exch = Exchange(str(item["exchange"]))
        entry_meta = get_catalog_entry(sym)
        quote = quote_map.get((sym, exch.value)) if quote_map else None
        items.append(
            WatchlistItemResponse(
                id=str(item["id"]),
                watchlist_id=str(item["watchlist_id"]),
                symbol=sym,
                exchange=exch,
                notes=str(item.get("notes") or ""),
                sort_order=int(item.get("sort_order") or 0),
                company_name=entry_meta.company_name if entry_meta else sym,
                sector=get_sector(sym),
                last_price=quote.last_price if quote else None,
                prev_close=quote.prev_close if quote else None,
                change_pct=quote.change_pct if quote else None,
                freshness_tier=quote.freshness_tier.value if quote else None,
                data_source=quote.source if quote else None,
                added_at=item["added_at"],
            )
        )
    return WatchlistResponse(
        id=str(wl["id"]),
        name=str(wl["name"]),
        created_at=wl["created_at"],
        items=items,
    )


@router.get("/watchlists", response_model=list[WatchlistResponse], tags=["Watchlists"])
def list_watchlists(
    include_quotes: bool = False,
    user: AuthenticatedUser = Depends(get_current_user),
    repo: TradingRepository = Depends(get_repo),
    market_service: MarketDataService = Depends(get_market_service),
) -> list[WatchlistResponse]:
    wls = repo.list_watchlists(user.id)
    quote_map: dict[tuple[str, str], QuoteSnapshot] = {}
    if include_quotes:
        targets = [
            (str(it["symbol"]), Exchange(str(it["exchange"])))
            for wl in wls
            for it in wl.get("items", [])
        ]
        if targets:
            quote_map = market_service.get_quotes_batch(targets)
    return [_enrich_watchlist(wl, quote_map) for wl in wls]


@router.post(
    "/watchlists",
    response_model=WatchlistResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["Watchlists"],
)
def create_watchlist(
    req: WatchlistCreateRequest,
    user: AuthenticatedUser = Depends(get_current_user),
    repo: TradingRepository = Depends(get_repo),
) -> WatchlistResponse:
    return _enrich_watchlist(repo.create_watchlist(user.id, req))


@router.patch(
    "/watchlists/{watchlist_id}",
    response_model=WatchlistResponse,
    tags=["Watchlists"],
)
def rename_watchlist(
    watchlist_id: str,
    req: WatchlistUpdateRequest,
    user: AuthenticatedUser = Depends(get_current_user),
    repo: TradingRepository = Depends(get_repo),
) -> WatchlistResponse:
    return _enrich_watchlist(repo.rename_watchlist(user.id, watchlist_id, req))


@router.delete("/watchlists/{watchlist_id}", tags=["Watchlists"])
def delete_watchlist(
    watchlist_id: str,
    user: AuthenticatedUser = Depends(get_current_user),
    repo: TradingRepository = Depends(get_repo),
) -> dict[str, Any]:
    return repo.delete_watchlist(user.id, watchlist_id)


@router.put(
    "/watchlists/{watchlist_id}/reorder",
    response_model=WatchlistResponse,
    tags=["Watchlists"],
)
def reorder_watchlist(
    watchlist_id: str,
    req: WatchlistReorderRequest,
    user: AuthenticatedUser = Depends(get_current_user),
    repo: TradingRepository = Depends(get_repo),
) -> WatchlistResponse:
    return _enrich_watchlist(repo.reorder_watchlist_items(user.id, watchlist_id, req))


@router.post(
    "/watchlists/{watchlist_id}/items",
    response_model=WatchlistItemResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["Watchlists"],
)
def add_watchlist_item(
    watchlist_id: str,
    req: WatchlistAddItemRequest,
    user: AuthenticatedUser = Depends(get_current_user),
    repo: TradingRepository = Depends(get_repo),
) -> WatchlistItemResponse:
    item = repo.add_watchlist_item(user.id, watchlist_id, req)
    sym = str(item["symbol"])
    entry_meta = get_catalog_entry(sym)
    return WatchlistItemResponse(
        id=str(item["id"]),
        watchlist_id=str(item["watchlist_id"]),
        symbol=sym,
        exchange=Exchange(str(item["exchange"])),
        notes=str(item.get("notes") or ""),
        sort_order=int(item.get("sort_order") or 0),
        company_name=entry_meta.company_name if entry_meta else sym,
        sector=get_sector(sym),
        added_at=item["added_at"],
    )


@router.delete("/watchlists/{watchlist_id}/items", tags=["Watchlists"])
def delete_watchlist_item(
    watchlist_id: str,
    symbol: Optional[str] = Query(default=None),
    item_id: Optional[str] = Query(default=None),
    user: AuthenticatedUser = Depends(get_current_user),
    repo: TradingRepository = Depends(get_repo),
) -> dict[str, Any]:
    return repo.remove_watchlist_item(
        user.id, watchlist_id, symbol=symbol, item_id=item_id
    )


@router.delete("/watchlists/{watchlist_id}/items/{symbol}", tags=["Watchlists"])
def delete_watchlist_item_by_symbol(
    watchlist_id: str,
    symbol: str,
    user: AuthenticatedUser = Depends(get_current_user),
    repo: TradingRepository = Depends(get_repo),
) -> dict[str, Any]:
    return repo.remove_watchlist_item(user.id, watchlist_id, symbol=symbol)


def _to_alert_response(a: dict[str, Any]) -> PriceAlertResponse:
    is_active = bool(a.get("is_active", True))
    triggered = not is_active or a.get("triggered_at") is not None
    cond = str(a.get("condition") or "ABOVE")
    sym = str(a.get("symbol") or "")
    thresh = a.get("threshold")
    msg = f"{sym} {cond.replace('_', ' ')} {thresh}"
    return PriceAlertResponse(
        **a,
        triggered=triggered,
        status="TRIGGERED" if triggered else "ACTIVE",
        message=f"Triggered: {msg}" if triggered else f"Watching {msg}",
    )


@router.get("/alerts", response_model=list[PriceAlertResponse], tags=["Alerts"])
def list_alerts(
    user: AuthenticatedUser = Depends(get_current_user),
    repo: TradingRepository = Depends(get_repo),
) -> list[PriceAlertResponse]:
    return [_to_alert_response(a) for a in repo.list_alerts(user.id)]


@router.post(
    "/alerts",
    response_model=PriceAlertResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["Alerts"],
)
def create_alert(
    req: AlertCreateRequest,
    user: AuthenticatedUser = Depends(get_current_user),
    repo: TradingRepository = Depends(get_repo),
) -> PriceAlertResponse:
    return _to_alert_response(repo.create_alert(user.id, req))


@router.delete("/alerts/{alert_id}", tags=["Alerts"])
def delete_alert(
    alert_id: str,
    user: AuthenticatedUser = Depends(get_current_user),
    repo: TradingRepository = Depends(get_repo),
) -> dict[str, Any]:
    return repo.delete_alert(user.id, alert_id)


@router.post(
    "/alerts/evaluate",
    response_model=AlertEvaluationResponse,
    tags=["Alerts"],
)
def evaluate_alerts(
    user: AuthenticatedUser = Depends(get_current_user),
    repo: TradingRepository = Depends(get_repo),
    market_service: MarketDataService = Depends(get_market_service),
) -> AlertEvaluationResponse:
    active_alerts = repo.list_alerts(user.id, active_only=True)
    if not active_alerts:
        return AlertEvaluationResponse(
            evaluated_count=0, triggered_count=0, triggered_alerts=[]
        )

    quote_cache: dict[tuple[str, str], QuoteSnapshot] = {}
    rsi_cache: dict[tuple[str, str], Optional[Decimal]] = {}
    triggered_ids: list[str] = []

    for alert in active_alerts:
        sym = alert["symbol"]
        exch = Exchange(alert["exchange"])
        key = (sym, exch.value)
        cond = alert["condition"]
        threshold = alert["threshold"]

        try:
            if cond in ("ABOVE", "BELOW"):
                if key not in quote_cache:
                    quote_cache[key] = market_service.get_quote(sym, exchange=exch)
                price = quote_cache[key].last_price
                if cond == "ABOVE" and price >= threshold:
                    triggered_ids.append(alert["id"])
                elif cond == "BELOW" and price <= threshold:
                    triggered_ids.append(alert["id"])
            else:
                if key not in rsi_cache:
                    series = market_service.get_candles(
                        sym, exchange=exch, timeframe="1d", bars=60
                    )
                    latest_rsi = series.indicators[-1].rsi14 if series.indicators else None
                    rsi_cache[key] = latest_rsi
                rsi_val = rsi_cache[key]
                if rsi_val is not None:
                    if cond == "RSI_ABOVE" and rsi_val >= threshold:
                        triggered_ids.append(alert["id"])
                    elif cond == "RSI_BELOW" and rsi_val <= threshold:
                        triggered_ids.append(alert["id"])
        except MarketDataUnavailableError:
            continue

    triggered_models: list[PriceAlertResponse] = []
    if triggered_ids:
        now_utc = datetime.now(timezone.utc)
        rows = repo.mark_alerts_triggered(user.id, triggered_ids, now_utc)
        triggered_models = [_to_alert_response(r) for r in rows]

    return AlertEvaluationResponse(
        evaluated_count=len(active_alerts),
        triggered_count=len(triggered_models),
        triggered_alerts=triggered_models,
    )


# ------------------------------------------------------------------
# Grounded AI Research Assistant
# ------------------------------------------------------------------
@router.post(
    "/ai-assistant/query",
    response_model=AIAssistantQueryResponse,
    tags=["AI Research"],
)
def query_ai_assistant(
    req: AIAssistantQueryRequest,
    request: Request,
    user: AuthenticatedUser = Depends(get_current_user),
    assistant: GroundedAIAssistant = Depends(get_assistant),
) -> AIAssistantQueryResponse:
    rate_limiter.check(f"ai:{user.id}:{get_client_ip(request)}", limit=20, window_seconds=60)
    return assistant.query(user.id, req)


@router.post(
    "/ai/stock-analysis",
    response_model=StockAnalysisResponse,
    tags=["AI Research"],
)
def analyze_stock_with_ai(
    req: StockAnalysisRequest,
    request: Request,
    user: AuthenticatedUser = Depends(get_current_user),
    analyst: StockAnalysisService = Depends(get_stock_analyst),
) -> StockAnalysisResponse:
    rate_limiter.check(
        f"ai-stock:{user.id}:{get_client_ip(request)}", limit=10, window_seconds=60
    )
    return analyst.analyze(req)


_SP1_CACHE_LOCK = threading.Lock()
_SP1_CACHE: dict[tuple[Any, ...], tuple[float, Sp1ScreenerResponse]] = {}
_SP1_CACHE_TTL_SEC = 1800.0  # 30 minutes


@router.post(
    "/ai/sp1-screener",
    response_model=Sp1ScreenerResponse,
    tags=["AI Research"],
)
def sp1_screener(
    req: Sp1ScreenerRequest,
    request: Request,
    response: Response,
    repo: TradingRepository = Depends(get_repo),
) -> Sp1ScreenerResponse:
    rate_limiter.check(
        f"sp1-screener:{get_client_ip(request)}", limit=60, window_seconds=60
    )

    # Fast Postgres snapshot cache path (populated daily by GitHub Actions EOD cron).
    if req.universe == "nifty500" and req.offset == 0 and not req.batch_size:
        try:
            snap = repo.get_latest_universe_snapshot()
            if (
                isinstance(snap, dict)
                and snap.get("universe") == "nifty500"
                and isinstance(snap.get("items"), list)
                and snap.get("items")
            ):
                raw_items = snap["items"]
                filtered: list[dict[str, Any]] = []
                swing_c = 0
                pos_c = 0
                both_c = 0
                for item in raw_items:
                    if not isinstance(item, dict):
                        continue
                    score = float(item.get("best_score") or 0)
                    if score < req.min_score:
                        continue
                    ph = str(item.get("primary_horizon") or "")
                    if req.mode == "swing" and not item.get("swing_buy"):
                        continue
                    if req.mode == "positional" and not item.get("positional_buy"):
                        continue
                    if ph == "BOTH":
                        both_c += 1
                    elif ph == "POSITIONAL":
                        pos_c += 1
                    else:
                        swing_c += 1
                    filtered.append(item)

                response.headers["X-VTL-Cache"] = "POSTGRES_SNAPSHOT"
                return Sp1ScreenerResponse.model_validate(
                    {
                        **snap,
                        "mode": req.mode,
                        "min_score": req.min_score,
                        "buy_count": len(filtered),
                        "swing_buy_count": swing_c,
                        "positional_buy_count": pos_c,
                        "both_buy_count": both_c,
                        "data_source": f"{snap.get('data_source', 'EOD')} (cached)",
                        "items": filtered[: req.limit],
                    }
                )
        except Exception:  # noqa: BLE001
            pass

    sp1_key = (
        req.mode,
        req.universe,
        req.min_score,
        req.limit,
        req.min_turnover_cr,
        req.min_price,
        req.exclude_circuit_locked,
        req.offset,
        req.batch_size,
    )
    now_sp1 = time.monotonic()
    with _SP1_CACHE_LOCK:
        sp1_hit = _SP1_CACHE.get(sp1_key)
        if sp1_hit and sp1_hit[0] > now_sp1:
            response.headers["X-VTL-Cache"] = "MEMORY_CACHE"
            return sp1_hit[1]

    response.headers["X-VTL-Cache"] = "LIVE_SCAN"
    result = run_sp1_screener(
        mode=req.mode,
        universe=req.universe,
        min_score=req.min_score,
        limit=req.limit,
        min_turnover_cr=req.min_turnover_cr,
        min_price=req.min_price,
        exclude_circuit_locked=req.exclude_circuit_locked,
        offset=req.offset,
        batch_size=req.batch_size,
    )
    with _SP1_CACHE_LOCK:
        _SP1_CACHE[sp1_key] = (now_sp1 + _SP1_CACHE_TTL_SEC, result)
    return result


# ------------------------------------------------------------------
# Daily Swing & Positional Screens (Tier 1: cached daily OHLCV only)
# ------------------------------------------------------------------
_SCREENS_TAG = "Swing & Positional Screens"


@router.get(
    "/screens",
    response_model=ScreensOverviewResponse,
    tags=[_SCREENS_TAG],
    summary="All daily swing & positional screen counts",
)
def screens_overview(
    request: Request,
    universe: Sp1UniverseId = Query(default="nifty500"),
) -> ScreensOverviewResponse:
    rate_limiter.check(
        f"screens:{get_client_ip(request)}", limit=120, window_seconds=60
    )
    return get_screens_overview(universe=universe)


@router.get(
    "/screens/brief",
    response_model=MorningBriefResponse,
    tags=[_SCREENS_TAG],
    summary="Morning Brief: Nifty regime, market health and new screen entries",
)
def screens_morning_brief(
    request: Request,
    universe: Sp1UniverseId = Query(default="nifty500"),
) -> MorningBriefResponse:
    rate_limiter.check(
        f"screens-brief:{get_client_ip(request)}", limit=120, window_seconds=60
    )
    return get_morning_brief(universe=universe)


@router.get(
    "/screens/{screen_id}",
    response_model=ScreenResultResponse,
    tags=[_SCREENS_TAG],
    summary="One daily swing & positional screen",
)
def screen_detail(
    screen_id: str,
    request: Request,
    universe: Sp1UniverseId = Query(default="nifty500"),
    limit: int = Query(default=150, ge=1, le=500),
) -> ScreenResultResponse:
    rate_limiter.check(
        f"screens-detail:{get_client_ip(request)}", limit=120, window_seconds=60
    )
    try:
        return get_screen_result(screen_id, universe=universe, limit=limit)
    except KeyError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Unknown screen: {screen_id}",
        ) from exc


@router.get(
    "/stocks/compare",
    response_model=CompareResponse,
    tags=[_SCREENS_TAG],
    summary="Side-by-side comparison of up to 4 NSE stocks",
)
def stocks_compare(
    request: Request,
    symbols: str = Query(..., min_length=1, max_length=120),
    universe: Sp1UniverseId = Query(default="nifty500"),
) -> CompareResponse:
    rate_limiter.check(
        f"stocks-compare:{get_client_ip(request)}", limit=120, window_seconds=60
    )
    raw = [s for s in symbols.replace(" ", ",").split(",") if s.strip()][:4]
    if not raw:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Provide at least one symbol (comma separated, up to 4).",
        )
    return compare_stocks(raw, universe=universe)


@router.get(
    "/stocks/{symbol}/metrics",
    response_model=StockMetricsResponse,
    tags=[_SCREENS_TAG],
    summary="Swing/positional metrics badges for one stock",
)
def stock_metrics(
    symbol: str,
    request: Request,
    universe: Sp1UniverseId = Query(default="nifty500"),
) -> StockMetricsResponse:
    rate_limiter.check(
        f"stock-metrics:{get_client_ip(request)}", limit=120, window_seconds=60
    )
    return get_stock_metrics(symbol, universe=universe)


# ------------------------------------------------------------------
# Deterministic Swing & Positional Signals (core + downgrade-only context)
# ------------------------------------------------------------------
_SIGNAL_ENDPOINT_DOC = (
    "Deterministic swing (2-15 sessions) or positional (weeks-months) BUY/WAIT/AVOID "
    "signal with rule-based checklist confidence, regime gate, optional backtest stats and "
    "a downgrade-only context layer. Trade-plan levels are returned only for BUY."
)


def _evaluate_signal(
    symbol: str,
    mode: str,
    exchange: Optional[Exchange],
    refresh: bool,
    request: Request,
    user: AuthenticatedUser,
    service: SignalService,
) -> SignalResponse:
    rate_limiter.check(
        f"signal:{user.id}:{get_client_ip(request)}", limit=30, window_seconds=60
    )
    evaluation = service.evaluate(
        symbol,
        mode=mode,
        exchange=exchange,
        refresh=bool(refresh),
    )
    return evaluation.response


@router.get(
    "/signal/{symbol}",
    response_model=SignalResponse,
    tags=["Signals"],
    summary="Deterministic swing/positional signal",
    description=_SIGNAL_ENDPOINT_DOC,
)
def get_signal(
    symbol: str,
    request: Request,
    mode: Literal["swing", "positional"] = Query(default="swing"),
    exchange: Optional[Exchange] = Query(default=None),
    refresh: bool = Query(default=False),
    user: AuthenticatedUser = Depends(get_current_user),
    service: SignalService = Depends(get_signal_service),
) -> SignalResponse:
    return _evaluate_signal(symbol, mode, exchange, refresh, request, user, service)


@signal_alias_router.get(
    "/signal/{symbol}",
    response_model=SignalResponse,
    tags=["Signals"],
    summary="Deterministic swing/positional signal (alias)",
    description=_SIGNAL_ENDPOINT_DOC,
)
def get_signal_alias(
    symbol: str,
    request: Request,
    mode: Literal["swing", "positional"] = Query(default="swing"),
    exchange: Optional[Exchange] = Query(default=None),
    refresh: bool = Query(default=False),
    user: AuthenticatedUser = Depends(get_current_user),
    service: SignalService = Depends(get_signal_service),
) -> SignalResponse:
    return _evaluate_signal(symbol, mode, exchange, refresh, request, user, service)


# ------------------------------------------------------------------
# Multi-User Dedicated Accounts & Per-User Saved Workspace Settings
# ------------------------------------------------------------------
def _ensure_builtin_accounts_ready(settings: Settings, repo: TradingRepository) -> None:
    if not is_local_multiuser_enabled(settings):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Dedicated built-in account signup is disabled when Supabase Auth is active; please sign in via Supabase Auth.",
        )
    if settings.is_vercel and repo.db_mode != "POSTGRES":
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                "Cloud PostgreSQL (DATABASE_URL) is not connected on Vercel yet. "
                "Add Neon Postgres (Vercel Storage -> Create Database) or set DATABASE_URL in Vercel Environment Variables so trader accounts persist."
            ),
        )


@router.post(
    "/auth/register",
    response_model=AccountAuthResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["Accounts & Preferences"],
)
def register_local_account(
    req: AccountRegisterRequest,
    request: Request,
    settings: Settings = Depends(get_settings),
    repo: TradingRepository = Depends(get_repo),
) -> AccountAuthResponse:
    rate_limiter.check(f"register:{get_client_ip(request)}", limit=10, window_seconds=60)
    _ensure_builtin_accounts_ready(settings, repo)
    profile = repo.create_local_account(req)
    creds = repo.get_local_account_credentials(profile.user_id)
    token = issue_local_account_jwt(
        user_id=profile.user_id,
        username=profile.username or req.username.strip(),
        display_name=profile.display_name,
        email=profile.email,
        settings=settings,
        repo=repo,
        token_version=int(creds.get("token_version") or 0) if creds else 0,
    )
    repo.record_audit_log(
        user_id=profile.user_id,
        event_type="AUTH_REGISTER",
        actor_mode="LOCAL_MULTIUSER_JWT",
        target_id=profile.username,
        ip_address=get_client_ip(request),
    )
    return AccountAuthResponse(access_token=token, user=profile)


@router.post(
    "/auth/login",
    response_model=AccountAuthResponse,
    tags=["Accounts & Preferences"],
)
def login_local_account(
    req: AccountLoginRequest,
    request: Request,
    settings: Settings = Depends(get_settings),
    repo: TradingRepository = Depends(get_repo),
) -> AccountAuthResponse:
    ip = get_client_ip(request)
    rate_limiter.check(f"login:{ip}", limit=15, window_seconds=60)
    _ensure_builtin_accounts_ready(settings, repo)
    profile = repo.authenticate_local_account(req.identifier, req.password)
    if profile is None:
        repo.record_audit_log(
            user_id=None,
            event_type="AUTH_LOGIN_FAILED",
            actor_mode="LOCAL_MULTIUSER_JWT",
            target_id=req.identifier.strip()[:60],
            ip_address=ip,
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username/email or password.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    creds = repo.get_local_account_credentials(profile.user_id)
    token = issue_local_account_jwt(
        user_id=profile.user_id,
        username=profile.username or req.identifier.strip(),
        display_name=profile.display_name,
        email=profile.email,
        settings=settings,
        repo=repo,
        token_version=int(creds.get("token_version") or 0) if creds else 0,
    )
    repo.record_audit_log(
        user_id=profile.user_id,
        event_type="AUTH_LOGIN_SUCCESS",
        actor_mode="LOCAL_MULTIUSER_JWT",
        target_id=profile.username,
        ip_address=ip,
    )
    return AccountAuthResponse(access_token=token, user=profile)


@router.post(
    "/auth/change-password",
    response_model=AccountAuthResponse,
    tags=["Accounts & Preferences"],
)
def change_local_password(
    req: PasswordChangeRequest,
    request: Request,
    user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
    repo: TradingRepository = Depends(get_repo),
) -> AccountAuthResponse:
    _ensure_builtin_accounts_ready(settings, repo)
    creds = repo.get_local_account_credentials(user.id)
    if creds is None:
        raise DomainValidationError("Password change is only available for signed-in TradeLab accounts.")
    if not verify_password(req.current_password, str(creds["password_hash"])):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Current password is incorrect.",
        )
    next_ver = repo.update_local_password(user.id, req.new_password)
    profile = repo.get_profile_settings(
        user.id,
        default_email=str(creds["email"]) if creds.get("email") else None,
        default_username=str(creds["username"]),
        auth_mode="LOCAL_MULTIUSER_JWT",
    )
    token = issue_local_account_jwt(
        user_id=profile.user_id,
        username=profile.username or "",
        display_name=profile.display_name,
        email=profile.email,
        settings=settings,
        repo=repo,
        token_version=next_ver,
    )
    repo.record_audit_log(
        user_id=user.id,
        event_type="AUTH_PASSWORD_CHANGED",
        actor_mode=user.auth_mode,
        ip_address=get_client_ip(request),
    )
    return AccountAuthResponse(access_token=token, user=profile)


@router.post(
    "/auth/forgot-password",
    response_model=ForgotPasswordResponse,
    tags=["Accounts & Preferences"],
)
def forgot_local_password(
    req: ForgotPasswordRequest,
    request: Request,
    settings: Settings = Depends(get_settings),
    repo: TradingRepository = Depends(get_repo),
) -> ForgotPasswordResponse:
    ip = get_client_ip(request)
    rate_limiter.check(f"forgot:{ip}", limit=8, window_seconds=60)
    _ensure_builtin_accounts_ready(settings, repo)
    acct = repo.find_local_account_by_identifier(req.identifier)
    if acct is not None:
        repo.record_audit_log(
            user_id=str(acct["id"]),
            event_type="AUTH_PASSWORD_RESET_REQUESTED",
            actor_mode="LOCAL_MULTIUSER_JWT",
            ip_address=ip,
        )
    # Only expose one-click in-app preview token in local SQLite dev mode; never return reset tokens in production.
    if not settings.is_production and repo.db_mode == "LOCAL_SQLITE" and acct is not None:
        token = issue_password_reset_token(
            user_id=str(acct["id"]),
            password_hash=str(acct["password_hash"]),
            settings=settings,
            repo=repo,
        )
        return ForgotPasswordResponse(
            message="Local sandbox reset token issued (15-minute expiry).",
            reset_token=token,
            expires_in_minutes=15,
            delivery_mode="LOCAL_SANDBOX_PREVIEW",
        )
    return ForgotPasswordResponse(
        message="If a matching account exists, recovery instructions apply via your configured auth provider or local sandbox.",
        reset_token=None,
        expires_in_minutes=15,
        delivery_mode="REDACTED_FOR_PRODUCTION",
    )


@router.post(
    "/auth/reset-password",
    response_model=AccountAuthResponse,
    tags=["Accounts & Preferences"],
)
def reset_local_password(
    req: ResetPasswordRequest,
    request: Request,
    settings: Settings = Depends(get_settings),
    repo: TradingRepository = Depends(get_repo),
) -> AccountAuthResponse:
    _ensure_builtin_accounts_ready(settings, repo)
    acct = verify_password_reset_token(token=req.reset_token, settings=settings, repo=repo)
    uid = str(acct["id"])
    next_ver = repo.update_local_password(uid, req.new_password)
    profile = repo.get_profile_settings(
        uid,
        default_email=str(acct["email"]) if acct.get("email") else None,
        default_username=str(acct["username"]),
        auth_mode="LOCAL_MULTIUSER_JWT",
    )
    token = issue_local_account_jwt(
        user_id=profile.user_id,
        username=profile.username or "",
        display_name=profile.display_name,
        email=profile.email,
        settings=settings,
        repo=repo,
        token_version=next_ver,
    )
    repo.record_audit_log(
        user_id=uid,
        event_type="AUTH_PASSWORD_RESET_COMPLETED",
        actor_mode="LOCAL_MULTIUSER_JWT",
        ip_address=get_client_ip(request),
    )
    return AccountAuthResponse(access_token=token, user=profile)


@router.get(
    "/auth/me",
    response_model=UserProfileSettingsResponse,
    tags=["Accounts & Preferences"],
)
def get_authenticated_me(
    user: AuthenticatedUser = Depends(get_current_user),
    repo: TradingRepository = Depends(get_repo),
) -> UserProfileSettingsResponse:
    return repo.get_profile_settings(
        user.id,
        default_email=user.email,
        default_username=user.username,
        auth_mode=user.auth_mode,
    )


@router.get(
    "/auth/accounts",
    response_model=list[PublicAccountSummary],
    tags=["Accounts & Preferences"],
)
def list_local_accounts(
    settings: Settings = Depends(get_settings),
    repo: TradingRepository = Depends(get_repo),
) -> list[PublicAccountSummary]:
    if not is_local_multiuser_enabled(settings) or settings.is_production or repo.db_mode != "LOCAL_SQLITE":
        return []
    return repo.list_public_local_accounts()


@router.get(
    "/profile/settings",
    response_model=UserProfileSettingsResponse,
    tags=["Accounts & Preferences"],
)
def get_user_profile_settings(
    user: AuthenticatedUser = Depends(get_current_user),
    repo: TradingRepository = Depends(get_repo),
) -> UserProfileSettingsResponse:
    return repo.get_profile_settings(
        user.id,
        default_email=user.email,
        default_username=user.username,
        auth_mode=user.auth_mode,
    )


@router.patch(
    "/profile/settings",
    response_model=UserProfileSettingsResponse,
    tags=["Accounts & Preferences"],
)
def update_user_profile_settings(
    req: UserProfileSettingsUpdateRequest,
    user: AuthenticatedUser = Depends(get_current_user),
    repo: TradingRepository = Depends(get_repo),
) -> UserProfileSettingsResponse:
    return repo.update_profile_settings(
        user.id,
        req,
        default_email=user.email,
        default_username=user.username,
        auth_mode=user.auth_mode,
    )


@router.get("/account/export", tags=["Accounts & Preferences"])
def export_account_data(
    request: Request,
    user: AuthenticatedUser = Depends(get_current_user),
    repo: TradingRepository = Depends(get_repo),
) -> dict[str, Any]:
    profile = repo.get_profile_settings(
        user.id,
        default_email=user.email,
        default_username=user.username,
        auth_mode=user.auth_mode,
    )
    bundle = repo.export_user_data(user.id)
    repo.record_audit_log(
        user_id=user.id,
        event_type="ACCOUNT_EXPORT",
        actor_mode=user.auth_mode,
        ip_address=get_client_ip(request),
    )
    return {
        "profile": profile,
        **bundle,
    }


# ---------------------------------------------------------------------------
# Free-Tier Market Intelligence (Global/Macro, FII/DII, Market News)
# ---------------------------------------------------------------------------
@router.get("/market/global-macro", tags=["Market Intelligence"])
def market_global_macro(response: Response, refresh: bool = False) -> dict[str, Any]:
    from app.market_data.intelligence import get_global_macro

    response.headers["Cache-Control"] = (
        "no-store" if refresh else "public, s-maxage=300, stale-while-revalidate=900"
    )
    return get_global_macro(refresh=refresh)


@router.get("/market/fii-dii", tags=["Market Intelligence"])
def market_fii_dii(response: Response, refresh: bool = False) -> dict[str, Any]:
    from app.market_data.intelligence import get_fii_dii_flows

    response.headers["Cache-Control"] = (
        "no-store" if refresh else "public, s-maxage=900, stale-while-revalidate=3600"
    )
    return get_fii_dii_flows(refresh=refresh)


@router.get("/market/news", tags=["Market Intelligence"])
def market_news(
    response: Response,
    q: str = "",
    limit: int = Query(default=18, ge=1, le=50),
    refresh: bool = False,
) -> dict[str, Any]:
    from app.market_data.intelligence import get_market_news

    response.headers["Cache-Control"] = (
        "no-store" if refresh else "public, s-maxage=300, stale-while-revalidate=900"
    )
    return get_market_news(query=q, limit=limit, refresh=refresh)
