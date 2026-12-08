"""Simulated F&O Option Chain, Black-Scholes Greeks, and Multi-Leg Payoff schemas."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Literal, Optional
from pydantic import Field

from app.schemas.common import Exchange, FreshnessTier, StrictBaseModel


class OptionSideContract(StrictBaseModel):
    ltp: Decimal
    iv_pct: Decimal
    delta: Decimal
    gamma: Decimal
    theta: Decimal
    vega: Decimal
    oi: int
    change_in_oi: int
    volume: int
    intrinsic_value: Decimal
    time_value: Decimal


class OptionChainStrikeRow(StrictBaseModel):
    strike: Decimal
    is_atm: bool = False
    call: OptionSideContract
    put: OptionSideContract


class OptionChainResponse(StrictBaseModel):
    symbol: str
    exchange: Exchange = Exchange.NSE
    spot_price: Decimal
    spot_source: str
    spot_freshness: FreshnessTier
    lot_size: int
    step_size: Decimal
    risk_free_rate_pct: Decimal = Decimal("6.75")
    base_iv_pct: Decimal
    pcr_oi: Decimal
    max_pain_strike: Decimal
    selected_expiry: date
    expiry_dates: list[date]
    days_to_expiry: int
    rows: list[OptionChainStrikeRow]
    simulation_mode: str = "SIMULATED_BLACK_SCHOLES_CHAIN"
    disclaimer: str = (
        "Spot price comes from live/delayed NSE feeds; Option premiums, Greeks, "
        "IV skew, and Open Interest are Black-Scholes simulations for paper strategy training."
    )
    generated_at: datetime


class OptionStrategyLeg(StrictBaseModel):
    instrument_type: Literal["CE", "PE", "FUT"] = "CE"
    side: Literal["BUY", "SELL"] = "BUY"
    strike: Decimal = Field(gt=0)
    lots: int = Field(ge=1, le=500, default=1)
    premium: Optional[Decimal] = Field(default=None, ge=0)
    iv_pct: Optional[Decimal] = Field(default=None, gt=1, le=200)


class OptionPayoffRequest(StrictBaseModel):
    symbol: str
    spot_price: Decimal = Field(gt=0)
    lot_size: int = Field(ge=1, le=10000, default=75)
    days_to_expiry: int = Field(ge=0, le=365, default=7)
    legs: list[OptionStrategyLeg] = Field(min_length=1, max_length=12)
    template_name: Optional[str] = None


class PayoffCurvePoint(StrictBaseModel):
    spot: Decimal
    expiry_pnl: Decimal
    t0_pnl: Decimal


class OptionPayoffResponse(StrictBaseModel):
    symbol: str
    spot_price: Decimal
    lot_size: int
    days_to_expiry: int
    net_premium_inr: Decimal
    max_profit_inr: Optional[Decimal] = None
    max_loss_inr: Optional[Decimal] = None
    unlimited_profit: bool = False
    unlimited_loss: bool = False
    breakevens: list[Decimal] = Field(default_factory=list)
    estimated_margin_inr: Decimal
    net_delta: Decimal
    net_gamma: Decimal
    net_theta: Decimal
    net_vega: Decimal
    curve: list[PayoffCurvePoint]
    disclaimer: str = (
        "Simulated theoretical Black-Scholes payoff & SPAN/exposure margin estimate."
    )


class SystemLeaderboardEntry(StrictBaseModel):
    rank: int
    trader_handle: str
    portfolio_name: str
    return_pct: Decimal
    net_equity: Decimal
    realized_pnl: Decimal
    trades_count: int


class SystemTelemetryResponse(StrictBaseModel):
    status: str
    db_mode: str
    db_healthy: bool
    db_latency_ms: Optional[float] = None
    auth_mode: str
    active_quote_provider: str
    environment: str
    is_vercel: bool
    stats: dict[str, int]
    recent_audit_events: list[dict[str, str]]
    leaderboard: list[SystemLeaderboardEntry]
    timestamp: datetime
    disclaimer: str = "Paper simulation telemetry & sandbox leaderboard."
