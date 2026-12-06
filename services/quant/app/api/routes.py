"""FastAPI v1 REST routes for NSE QuantLab market data, trading, analytics, and AI research."""

from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any, Optional

from fastapi import APIRouter, Body, Depends, HTTPException, Query, Request, status
from pydantic import Field

from app.core.auth import (
    AuthenticatedUser,
    describe_auth_mode,
    get_current_user,
    is_local_multiuser_enabled,
    issue_local_account_jwt,
)
from app.core.config import Settings, get_settings
from app.db.repository import DomainValidationError, TradingRepository
from app.market_data.catalog import (
    NSE_STOCK_CATALOG,
    normalize_symbol,
    resolve_exchange,
    search_catalog,
)
from app.market_data.providers import MarketDataUnavailableError
from app.market_data.service import MarketDataService
from app.quant.backtester import run_backtest
from app.quant.scanner import scan_universe
from app.schemas.backtest import (
    BacktestRunRequest,
    BacktestRunResult,
    PortfolioAnalyticsResponse,
)
from app.schemas.common import (
    EmotionalState,
    Exchange,
    HealthStatus,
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
    WatchlistAddItemRequest,
    WatchlistCreateRequest,
)
from app.schemas.market import (
    CandleSeriesResponse,
    ProviderHealthItem,
    QuoteSnapshot,
    ScannerHit,
    ScannerRequest,
    SymbolSearchItem,
)
from app.schemas.profile import (
    AccountAuthResponse,
    AccountLoginRequest,
    AccountRegisterRequest,
    PublicAccountSummary,
    UserProfileSettingsResponse,
    UserProfileSettingsUpdateRequest,
)
from app.schemas.trading import (
    FundsAdjustmentRequest,
    FundsLedgerItem,
    OrderPlaceRequest,
    OrderPreviewRequest,
    OrderPreviewResponse,
    OrderRecord,
    PortfolioCreateRequest,
    PortfolioSummary,
    PortfolioWorkspaceResponse,
)
from app.services.assistant import GroundedAIAssistant
from app.services.execution import PaperExecutionService

router = APIRouter(prefix="/api/v1")

_DEFAULT_SCANNER_SYMBOLS: tuple[str, ...] = tuple(list(NSE_STOCK_CATALOG.keys())[:15])


class ProcessRestingOrdersRequest(StrictBaseModel):
    portfolio_id: Optional[str] = None


class WatchlistItemResponse(StrictBaseModel):
    id: str
    watchlist_id: str
    symbol: str
    exchange: Exchange
    notes: str = ""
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


# ------------------------------------------------------------------
# Health
# ------------------------------------------------------------------
@router.get("/health", response_model=HealthStatus, tags=["Health"])
def get_health(
    settings: Settings = Depends(get_settings),
    repo: TradingRepository = Depends(get_repo),
    market_service: MarketDataService = Depends(get_market_service),
) -> HealthStatus:
    return HealthStatus(
        status="ok",
        db_mode=repo.db_mode,
        auth_mode=describe_auth_mode(settings),
        active_quote_provider=market_service.get_active_quote_provider_name(),
        available_providers=market_service.get_available_provider_ids(),
        timestamp=datetime.now(timezone.utc),
    )


# ------------------------------------------------------------------
# Market Data
# ------------------------------------------------------------------
@router.get("/market/quote/{symbol}", response_model=QuoteSnapshot, tags=["Market Data"])
def get_market_quote(
    symbol: str,
    exchange: Exchange = Exchange.NSE,
    _user: AuthenticatedUser = Depends(get_current_user),
    market_service: MarketDataService = Depends(get_market_service),
) -> QuoteSnapshot:
    return market_service.get_quote(symbol, exchange=exchange)


@router.get("/market/candles/{symbol}", response_model=CandleSeriesResponse, tags=["Market Data"])
def get_market_candles(
    symbol: str,
    exchange: Exchange = Exchange.NSE,
    timeframe: str = "1d",
    bars: int = Query(default=120, ge=1, le=2000),
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    _user: AuthenticatedUser = Depends(get_current_user),
    market_service: MarketDataService = Depends(get_market_service),
) -> CandleSeriesResponse:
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
    exchange: Exchange = Exchange.NSE,
    limit: int = Query(default=25, ge=1, le=100),
    _user: AuthenticatedUser = Depends(get_current_user),
) -> list[SymbolSearchItem]:
    return search_catalog(q, exchange=exchange, limit=limit)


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

    bars_by_symbol: dict[str, list[Any]] = {}
    for raw_sym in req.symbols:
        sym_key = raw_sym.strip().upper()
        if not sym_key:
            continue
        clean_sym, _, _ = normalize_symbol(sym_key, req.exchange)
        eff_exch = resolve_exchange(sym_key, req.exchange)
        bars_by_symbol[sym_key] = market_service.get_historical_bars(
            clean_sym,
            exchange=eff_exch,
            timeframe=req.timeframe,
            start_date=req.start_date,
            end_date=req.end_date,
        )

    if not bars_by_symbol:
        raise DomainValidationError("At least one valid symbol is required for backtest.")

    data_source = market_service.get_active_quote_provider_name()
    result = run_backtest(req, bars_by_symbol, data_source=data_source)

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
    bars_by_symbol: dict[str, tuple[QuoteSnapshot, list[Any]]] = {}
    last_error: Optional[MarketDataUnavailableError] = None

    for raw_sym in raw_symbols:
        sym = raw_sym.strip().upper()
        if not sym:
            continue
        try:
            clean_sym, _, _ = normalize_symbol(sym)
            eff_exch = resolve_exchange(sym)
            quote = market_service.get_quote(clean_sym, exchange=eff_exch)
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
@router.get("/watchlists", response_model=list[WatchlistResponse], tags=["Watchlists"])
def list_watchlists(
    user: AuthenticatedUser = Depends(get_current_user),
    repo: TradingRepository = Depends(get_repo),
) -> list[WatchlistResponse]:
    return [WatchlistResponse(**wl) for wl in repo.list_watchlists(user.id)]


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
    return WatchlistResponse(**repo.create_watchlist(user.id, req))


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
    return WatchlistItemResponse(
        **repo.add_watchlist_item(user.id, watchlist_id, req)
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


@router.get("/alerts", response_model=list[PriceAlertResponse], tags=["Alerts"])
def list_alerts(
    user: AuthenticatedUser = Depends(get_current_user),
    repo: TradingRepository = Depends(get_repo),
) -> list[PriceAlertResponse]:
    return [PriceAlertResponse(**a) for a in repo.list_alerts(user.id)]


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
    return PriceAlertResponse(**repo.create_alert(user.id, req))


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

    triggered_models: list[PriceAlertResponse] = []
    if triggered_ids:
        now_utc = datetime.now(timezone.utc)
        rows = repo.mark_alerts_triggered(user.id, triggered_ids, now_utc)
        triggered_models = [PriceAlertResponse(**r) for r in rows]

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
    user: AuthenticatedUser = Depends(get_current_user),
    assistant: GroundedAIAssistant = Depends(get_assistant),
) -> AIAssistantQueryResponse:
    return assistant.query(user.id, req)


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
    settings: Settings = Depends(get_settings),
    repo: TradingRepository = Depends(get_repo),
) -> AccountAuthResponse:
    _ensure_builtin_accounts_ready(settings, repo)
    profile = repo.create_local_account(req)
    token = issue_local_account_jwt(
        user_id=profile.user_id,
        username=profile.username or req.username.strip(),
        display_name=profile.display_name,
        email=profile.email,
        settings=settings,
        repo=repo,
    )
    return AccountAuthResponse(access_token=token, user=profile)


@router.post(
    "/auth/login",
    response_model=AccountAuthResponse,
    tags=["Accounts & Preferences"],
)
def login_local_account(
    req: AccountLoginRequest,
    settings: Settings = Depends(get_settings),
    repo: TradingRepository = Depends(get_repo),
) -> AccountAuthResponse:
    _ensure_builtin_accounts_ready(settings, repo)
    profile = repo.authenticate_local_account(req.identifier, req.password)
    if profile is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username/email or password.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    token = issue_local_account_jwt(
        user_id=profile.user_id,
        username=profile.username or req.identifier.strip(),
        display_name=profile.display_name,
        email=profile.email,
        settings=settings,
        repo=repo,
    )
    return AccountAuthResponse(access_token=token, user=profile)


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
