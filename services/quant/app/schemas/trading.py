"""Trading simulator, portfolio, ledger, and risk engine schemas."""

from datetime import datetime
from decimal import Decimal
from typing import Optional
from pydantic import Field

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


class PortfolioCreateRequest(StrictBaseModel):
    name: str = Field(min_length=2, max_length=60)
    market: Exchange = Exchange.NSE
    initial_capital: Decimal = Field(gt=0, default=Decimal("100000.00"))
    charge_profile: ChargeProfile = ChargeProfile.NSE_CNC
    max_trade_risk_pct: Decimal = Field(gt=0, le=25, default=Decimal("1.00"))
    daily_loss_limit_pct: Decimal = Field(gt=0, le=50, default=Decimal("3.00"))
    max_sector_exposure_pct: Decimal = Field(gt=0, le=100, default=Decimal("35.00"))


class PortfolioSummary(StrictBaseModel):
    id: str
    name: str
    market: Exchange
    currency: str
    charge_profile: ChargeProfile
    initial_capital: Decimal
    cash_balance: Decimal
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
    amount: Decimal = Field(gt=0)
    note: str = ""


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
    quantity: Decimal = Field(gt=0)
    limit_price: Optional[Decimal] = Field(default=None, gt=0)
    stop_price: Optional[Decimal] = Field(default=None, gt=0)
    planned_sl: Optional[Decimal] = Field(default=None, gt=0)
    planned_target: Optional[Decimal] = Field(default=None, gt=0)
    slippage_bps: Decimal = Field(ge=0, le=200, default=Decimal("5.00"))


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
    thesis: str = ""
    conviction: int = Field(ge=1, le=5, default=3)
    emotional_state: EmotionalState = EmotionalState.CALM
    mistake_tags: list[str] = Field(default_factory=list)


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
    status: OrderStatus
    rejection_reason: str = ""
    data_source: str
    data_freshness: FreshnessTier
    created_at: datetime
    executions: list[ExecutionRecord] = Field(default_factory=list)


class PositionView(StrictBaseModel):
    id: str
    portfolio_id: str
    symbol: str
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
    data_source: str
    data_freshness: FreshnessTier


class PortfolioWorkspaceResponse(StrictBaseModel):
    summary: PortfolioSummary
    positions: list[PositionView]
    orders: list[OrderRecord]
    ledger: list[FundsLedgerItem]
    risk_warnings: list[str]
