"""Historical backtesting, Strategy Lab, and quantitative analytics schemas."""

from datetime import date, datetime
from decimal import Decimal
from typing import Any, Optional
from pydantic import Field, model_validator

from app.schemas.common import ChargeProfile, Exchange, StrictBaseModel


class BacktestRunRequest(StrictBaseModel):
    run_name: str = Field(min_length=2, max_length=80)
    strategy_id: Optional[str] = None
    strategy_template: str = Field(
        pattern="^(EMA_CROSS|SMA_CROSS|RSI_MEAN_REVERSION|MACD_TREND|BREAKOUT_20D|BOLLINGER_MEAN_REVERSION)$"
    )
    symbols: list[str] = Field(min_length=1, max_length=15)
    exchange: Exchange = Exchange.NSE
    timeframe: str = "1d"
    start_date: date
    end_date: date
    in_sample_ratio: Decimal = Field(gt=0, le=1, default=Decimal("0.70"))
    initial_capital: Decimal = Field(gt=0, le=Decimal("1000000000.00"), default=Decimal("100000.00"))
    position_size_pct: Decimal = Field(gt=1, le=100, default=Decimal("20.00"))
    stop_loss_pct: Decimal = Field(gt=0, le=50, default=Decimal("3.00"))
    target_pct: Decimal = Field(gt=0, le=100, default=Decimal("6.00"))
    slippage_bps: Decimal = Field(ge=0, le=200, default=Decimal("5.00"))
    charge_profile: ChargeProfile = ChargeProfile.NSE_CNC
    params: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _validate_dates(self) -> "BacktestRunRequest":
        if self.end_date < self.start_date:
            raise ValueError("end_date must be on or after start_date.")
        if (self.end_date - self.start_date).days > 3660:
            raise ValueError("Backtest date range cannot exceed 10 years (3660 days).")
        return self


class BacktestTradeRecord(StrictBaseModel):
    symbol: str
    side: str = "BUY"
    entry_ts: datetime
    exit_ts: datetime
    quantity: Decimal
    entry_price: Decimal
    exit_price: Decimal
    gross_pnl: Decimal
    total_costs: Decimal
    net_pnl: Decimal
    r_multiple: Decimal
    sample_split: str
    regime_label: str
    exit_reason: str


class EquityPoint(StrictBaseModel):
    ts: datetime
    equity: Decimal
    drawdown_pct: Decimal


class RegimeBreakdown(StrictBaseModel):
    regime: str
    trades: int
    win_rate_pct: Decimal
    net_pnl: Decimal


class BacktestMetricsSummary(StrictBaseModel):
    total_trades: int
    winning_trades: int
    losing_trades: int
    win_rate_pct: Decimal
    avg_win: Decimal
    avg_loss: Decimal
    profit_factor: Optional[Decimal] = None
    expectancy: Decimal
    sharpe_ratio: Decimal
    sortino_ratio: Decimal
    max_drawdown_pct: Decimal
    max_drawdown_inr: Decimal
    net_return_pct: Decimal
    final_equity: Decimal
    total_costs: Decimal


class BacktestRunResult(StrictBaseModel):
    id: str
    run_name: str
    strategy_template: str
    symbols: list[str]
    timeframe: str
    start_date: date
    end_date: date
    in_sample_cutoff: Optional[date] = None
    initial_capital: Decimal
    slippage_bps: Decimal
    charge_profile: ChargeProfile
    metrics: BacktestMetricsSummary
    in_sample_metrics: BacktestMetricsSummary
    out_of_sample_metrics: BacktestMetricsSummary
    regime_breakdown: list[RegimeBreakdown]
    equity_curve: list[EquityPoint]
    trades: list[BacktestTradeRecord]
    universe_caveat: str
    data_source: str
    created_at: datetime


class PortfolioAnalyticsResponse(StrictBaseModel):
    portfolio_id: str
    metrics: BacktestMetricsSummary
    equity_curve: list[EquityPoint]
    sector_exposure: dict[str, Decimal]
    asset_allocation: dict[str, Decimal] = Field(default_factory=dict)
    consecutive_losses: int
    max_consecutive_losses: int
    strategy_attribution: list[dict[str, Any]]
    stock_attribution: list[dict[str, Any]] = Field(default_factory=list)
    day_of_week_attribution: list[dict[str, Any]] = Field(default_factory=list)
    mistake_cost_breakdown: list[dict[str, Any]]
    ai_insights: list[str]
