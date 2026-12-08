"""Trading simulator, portfolio, ledger, and risk engine schemas."""

from datetime import datetime
from decimal import Decimal
from typing import Literal, Optional
from pydantic import Field, field_validator

from app.schemas.common import (
    ChargeBreakdownModel,
    ChargeProfile,
    EmotionalState,
    Exchange,
    FreshnessTier,
    OrderSide,
    OrderStatus,
    OrderType,
    Segment,
    StrictBaseModel,
)


def _strip_required_text(val: str, field_name: str, min_len: int = 1) -> str:
    cleaned = str(val or "").strip()
    if len(cleaned) < min_len:
        raise ValueError(f"{field_name} must contain at least {min_len} non-space characters.")
    return cleaned


class PortfolioCreateRequest(StrictBaseModel):
    name: str = Field(min_length=2, max_length=60)
    market: Exchange = Exchange.NSE
    initial_capital: Decimal = Field(gt=0, le=Decimal("1000000000.00"), default=Decimal("100000.00"))
    charge_profile: ChargeProfile = ChargeProfile.NSE_CNC
    max_trade_risk_pct: Decimal = Field(gt=0, le=25, default=Decimal("1.00"))
    daily_loss_limit_pct: Decimal = Field(gt=0, le=50, default=Decimal("3.00"))
    max_sector_exposure_pct: Decimal = Field(gt=0, le=100, default=Decimal("35.00"))

    @field_validator("name", mode="before")
    @classmethod
    def _clean_name(cls, v: str) -> str:
        return _strip_required_text(v, "Portfolio name", min_len=2)


class PortfolioSummary(StrictBaseModel):
    id: str
    name: str
    market: Exchange
    currency: str
    charge_profile: ChargeProfile
    initial_capital: Decimal
    cash_balance: Decimal
    reserved_cash: Decimal = Decimal("0.00")
    available_cash: Decimal = Decimal("0.00")
    invested_cost: Decimal
    market_value: Decimal
    unrealized_pnl: Decimal
    realized_pnl: Decimal
    total_fees_paid: Decimal
    net_equity: Decimal
    net_return_pct: Decimal
    today_realized_pnl: Decimal
    daily_loss_limit_pct: Decimal
    daily_loss_breached: bool
    max_trade_risk_pct: Decimal
    max_sector_exposure_pct: Decimal
    created_at: datetime


class FundsAdjustmentRequest(StrictBaseModel):
    entry_type: str = Field(pattern="^(DEPOSIT|WITHDRAW)$")
    amount: Decimal = Field(gt=0, le=Decimal("1000000000.00"))
    note: str = Field(default="", max_length=250)


class FundsLedgerItem(StrictBaseModel):
    id: str
    portfolio_id: str
    entry_type: str
    amount: Decimal
    balance_after: Decimal
    note: str
    created_at: datetime


class OrderPreviewRequest(StrictBaseModel):
    portfolio_id: str
    symbol: str
    exchange: Exchange = Exchange.NSE
    segment: Segment = Segment.CNC
    side: OrderSide
    order_type: OrderType = OrderType.MARKET
    quantity: Decimal = Field(gt=0, le=Decimal("100000000.00"))
    limit_price: Optional[Decimal] = Field(default=None, gt=0, le=Decimal("100000000.00"))
    stop_price: Optional[Decimal] = Field(default=None, gt=0, le=Decimal("100000000.00"))
    planned_sl: Optional[Decimal] = Field(default=None, gt=0, le=Decimal("100000000.00"))
    planned_target: Optional[Decimal] = Field(default=None, gt=0, le=Decimal("100000000.00"))
    slippage_bps: Decimal = Field(ge=0, le=200, default=Decimal("5.00"))
    order_mode: Literal["REGULAR", "BRACKET", "COVER"] = "REGULAR"
    validity: Literal["DAY", "GTC", "IOC"] = "DAY"


class OrderPreviewResponse(StrictBaseModel):
    symbol: str
    reference_price: Decimal
    estimated_fill_price: Decimal
    gross_value: Decimal
    charges: ChargeBreakdownModel
    net_cash_impact: Decimal
    risk_amount_inr: Optional[Decimal] = None
    risk_pct_of_equity: Optional[Decimal] = None
    reward_risk_ratio: Optional[Decimal] = None
    warnings: list[str]
    can_execute: bool
    data_source: str
    data_freshness: FreshnessTier


class OrderPlaceRequest(OrderPreviewRequest):
    idempotency_key: str = Field(min_length=8, max_length=120)
    max_fill_pct: Decimal = Field(gt=0, le=100, default=Decimal("100.00"))
    strategy_id: Optional[str] = None
    thesis: str = Field(default="", max_length=2000)
    entry_reason: str = Field(default="", max_length=1000)
    exit_reason: str = Field(default="", max_length=1000)
    risk_factors: str = Field(default="", max_length=1000)
    market_conditions: str = Field(default="", max_length=1000)
    intended_holding_months: Optional[int] = Field(default=None, ge=1, le=120)
    conviction: int = Field(ge=1, le=5, default=3)
    emotional_state: EmotionalState = EmotionalState.CALM
    mistake_tags: list[str] = Field(default_factory=list, max_length=20)

    @field_validator("idempotency_key", mode="before")
    @classmethod
    def _clean_idempotency(cls, v: str) -> str:
        return _strip_required_text(v, "idempotency_key", min_len=8)


class OrderModifyRequest(StrictBaseModel):
    quantity: Optional[Decimal] = Field(default=None, gt=0, le=Decimal("100000000.00"))
    limit_price: Optional[Decimal] = Field(default=None, gt=0, le=Decimal("100000000.00"))
    stop_price: Optional[Decimal] = Field(default=None, gt=0, le=Decimal("100000000.00"))
    planned_sl: Optional[Decimal] = Field(default=None, gt=0, le=Decimal("100000000.00"))
    planned_target: Optional[Decimal] = Field(default=None, gt=0, le=Decimal("100000000.00"))


class PositionUpdateRequest(StrictBaseModel):
    planned_sl: Optional[Decimal] = Field(default=None, gt=0, le=Decimal("100000000.00"))
    planned_target: Optional[Decimal] = Field(default=None, gt=0, le=Decimal("100000000.00"))
    intended_holding_months: Optional[int] = Field(default=None, ge=1, le=120)
    investment_thesis: Optional[str] = Field(default=None, max_length=2000)
    strategy_id: Optional[str] = None


class ExecutionRecord(StrictBaseModel):
    id: str
    order_id: str
    symbol: str
    side: OrderSide
    fill_qty: Decimal
    reference_price: Decimal
    fill_price: Decimal
    slippage_cost: Decimal
    total_charges: Decimal
    realized_gross_pnl: Decimal
    realized_net_pnl: Decimal
    data_source: str
    data_freshness: FreshnessTier
    executed_at: datetime


class OrderRecord(StrictBaseModel):
    id: str
    portfolio_id: str
    strategy_id: Optional[str] = None
    idempotency_key: str
    symbol: str
    exchange: Exchange
    segment: Segment
    side: OrderSide
    order_type: OrderType
    quantity: Decimal
    filled_quantity: Decimal
    limit_price: Optional[Decimal] = None
    stop_price: Optional[Decimal] = None
    planned_sl: Optional[Decimal] = None
    planned_target: Optional[Decimal] = None
    intended_holding_months: Optional[int] = None
    slippage_bps: Decimal = Decimal("5.00")
    max_fill_pct: Decimal = Decimal("100.00")
    triggered: bool = False
    validity: str = "DAY"
    order_mode: str = "REGULAR"
    status: OrderStatus
    rejection_reason: str = ""
    data_source: str
    data_freshness: FreshnessTier
    created_at: datetime
    updated_at: Optional[datetime] = None
    executions: list[ExecutionRecord] = Field(default_factory=list)


class PositionView(StrictBaseModel):
    id: str
    portfolio_id: str
    symbol: str
    company_name: str = ""
    exchange: Exchange
    segment: Segment
    sector: str
    quantity: Decimal
    avg_entry_price: Decimal
    open_buy_fees: Decimal
    current_price: Decimal
    market_value: Decimal
    unrealized_pnl: Decimal
    unrealized_pct: Decimal
    planned_sl: Optional[Decimal] = None
    planned_target: Optional[Decimal] = None
    opened_at: Optional[datetime] = None
    days_held: int = 0
    intended_holding_months: Optional[int] = None
    investment_thesis: str = ""
    strategy_id: Optional[str] = None
    strategy_name: Optional[str] = None
    data_source: str
    data_freshness: FreshnessTier


class PortfolioWorkspaceResponse(StrictBaseModel):
    summary: PortfolioSummary
    positions: list[PositionView]
    orders: list[OrderRecord]
    ledger: list[FundsLedgerItem]
    risk_warnings: list[str]


class TradeHistoryItem(StrictBaseModel):
    trade_id: str
    order_id: str
    portfolio_id: str
    stock_name: str
    symbol: str
    exchange: Exchange
    segment: Segment
    side: OrderSide
    order_type: OrderType
    quantity: Decimal
    execution_price: Decimal
    reference_price: Decimal
    entry_price: Optional[Decimal] = None
    exit_price: Optional[Decimal] = None
    invested_value: Decimal = Decimal("0.00")
    exit_value: Decimal = Decimal("0.00")
    slippage_cost: Decimal
    charges: Decimal
    realized_gross_pnl: Decimal
    realized_net_pnl: Decimal
    pnl_pct: Optional[Decimal] = None
    entry_at: Optional[datetime] = None
    holding_days: Optional[int] = None
    holding_period_label: str = ""
    strategy_id: Optional[str] = None
    strategy_name: Optional[str] = None
    journal_id: Optional[str] = None
    notes: str = ""
    intended_holding_months: Optional[int] = None
    data_source: str
    data_freshness: FreshnessTier
    simulation_label: str = "PAPER TRADE"
    executed_at: datetime


class PeriodPnlSummary(StrictBaseModel):
    period: str
    trades: int
    buy_trades: int
    sell_trades: int
    winning_exits: int
    losing_exits: int
    total_turnover: Decimal
    total_charges: Decimal
    realized_net_pnl: Decimal


class TradeHistoryResponse(StrictBaseModel):
    portfolio_id: str
    total_count: int
    closed_trades_count: int = 0
    winning_trades_count: int = 0
    losing_trades_count: int = 0
    win_rate_pct: Decimal = Decimal("0.00")
    avg_holding_days: Decimal = Decimal("0.0")
    total_gain_inr: Decimal = Decimal("0.00")
    total_loss_inr: Decimal = Decimal("0.00")
    total_realized_pnl: Decimal
    overall_return_pct: Decimal = Decimal("0.00")
    total_charges: Decimal
    trades: list[TradeHistoryItem]
    monthly_summaries: list[PeriodPnlSummary] = Field(default_factory=list)
    yearly_summaries: list[PeriodPnlSummary] = Field(default_factory=list)


class PortfolioResetRequest(StrictBaseModel):
    confirm_text: str = Field(min_length=5, max_length=20)
    new_initial_capital: Optional[Decimal] = Field(default=None, gt=0)
    clear_open_positions: bool = True


class PortfolioResetResponse(StrictBaseModel):
    portfolio: PortfolioSummary
    archived_positions: int
    cancelled_orders: int
    preserved_trade_count: int
    message: str
