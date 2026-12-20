"""Pydantic response contract for deterministic Swing/Positional signals."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal, Optional

from pydantic import Field, model_validator

from app.schemas.common import Exchange, StrictBaseModel

SignalStatus = Literal["BUY", "WAIT", "AVOID"]
SignalMode = Literal["swing", "positional"]
RuleAction = Literal["WAIT", "AVOID"]

DISCLAIMER = "Personal use, not investment advice"


class SignalChecklistItem(StrictBaseModel):
    key: str
    category: str
    label: str
    passed: bool = True
    detail: str = ""
    mandatory: bool = True
    weight: float = 1.0


class SignalRegime(StrictBaseModel):
    as_of: Optional[date] = None
    allow_new_buy: bool
    nifty_close: Optional[float] = None
    nifty_sma: Optional[float] = None
    nifty_ma_length: int
    nifty_above_sma: Optional[bool] = None
    breadth_pct: Optional[float] = None
    breadth_min_pct: float
    breadth_available: bool
    breadth_coverage_pct: Optional[float] = None
    breadth_ma_length: int
    flags: list[str] = Field(default_factory=list)
    explanation: str = ""


class SignalTradePlan(StrictBaseModel):
    mode: str
    setup: Optional[str] = None
    entry: Decimal
    stop_loss: Decimal
    target_1: Decimal
    target_2: Decimal
    quantity: int = Field(ge=1)
    risk_per_share: Decimal
    risk_amount: Decimal
    position_value: Decimal
    reward_risk_t1: Decimal
    reward_risk_t2: Decimal
    capital: Decimal
    tick_size: Decimal
    resistance: Optional[Decimal] = None
    atr: Decimal
    binding_cap: str
    entry_type: str = "NEXT_OPEN_REFERENCE"


class BacktestHeadline(StrictBaseModel):
    sample_size: int = 0
    trade_count: int = 0
    win_rate_pct: float = 0.0
    avg_r: float = 0.0
    expectancy_r: float = 0.0
    profit_factor: Optional[float] = None
    max_drawdown_r: float = 0.0
    total_r: float = 0.0
    total_net_pnl: float = 0.0
    avg_holding_days: float = 0.0
    top5_profit_share_pct: Optional[float] = None


class BacktestPeriod(StrictBaseModel):
    start: str
    end: str
    split_date: str
    split_fraction: float


class SignedBacktestStats(StrictBaseModel):
    sample_size: int
    period: BacktestPeriod
    all: BacktestHeadline
    in_sample: BacktestHeadline
    out_of_sample: BacktestHeadline
    caveats: list[str] = Field(default_factory=list)
    generated_at: Optional[str] = None
    config_hash: str = ""


class ContextSourceStatus(StrictBaseModel):
    name: str
    status: str
    detail: str = ""
    as_of: Optional[str] = None
    url: Optional[str] = None


class ContextRule(StrictBaseModel):
    rule_id: str
    action: RuleAction
    reason: str
    detail: str = ""
    source: str = ""


class ContextDecision(StrictBaseModel):
    core_status: SignalStatus
    final_status: SignalStatus
    downgraded: bool = False
    downgrade_reason: Optional[str] = None
    reasons: list[str] = Field(default_factory=list)
    rules: list[ContextRule] = Field(default_factory=list)
    flags: list[str] = Field(default_factory=list)


class ContextNewsItem(StrictBaseModel):
    title: str
    url: str = ""
    published_at: Optional[datetime] = None
    source: str = ""
    publisher: str = ""
    raw_text: str = ""
    event_type: str = "OTHER"
    direction: str = "NEUTRAL"
    severity: str = "LOW"
    summary: str = ""
    classification: str = ""
    severe: bool = False


class ContextNewsSection(StrictBaseModel):
    enabled: bool
    status: str
    items: list[ContextNewsItem] = Field(default_factory=list)
    severe_count: int = 0
    sources: list[ContextSourceStatus] = Field(default_factory=list)


class ShareholdingRow(StrictBaseModel):
    quarter_end: str
    as_of: Optional[str] = None
    fii_pct: Optional[float] = None
    dii_pct: Optional[float] = None
    mf_pct: Optional[float] = None
    promoter_pct: Optional[float] = None
    promoter_pledged_pct: Optional[float] = None
    institutional_total_pct: Optional[float] = None
    source: str = ""


class DeliveryRow(StrictBaseModel):
    date: str
    pct: Optional[float] = None


class DealRow(StrictBaseModel):
    date: str
    deal_type: str = "BULK"
    side: str = ""
    quantity: Optional[float] = None
    price: Optional[float] = None
    client: str = ""


class FnoRow(StrictBaseModel):
    as_of: str
    pcr: Optional[float] = None
    oi_change_pct: Optional[float] = None
    price_change_pct: Optional[float] = None
    build_up: str = "UNKNOWN"


class FlowRow(StrictBaseModel):
    as_of: str
    fii_net: Optional[float] = None
    dii_net: Optional[float] = None


class ContextInstitutionsSection(StrictBaseModel):
    enabled: bool
    status: str
    as_of: Optional[str] = None
    shareholding_lag_days: Optional[int] = None
    shareholding: list[ShareholdingRow] = Field(default_factory=list)
    delivery_latest_pct: Optional[float] = None
    delivery_avg_pct: Optional[float] = None
    deals: list[DealRow] = Field(default_factory=list)
    fno: Optional[FnoRow] = None
    flows: Optional[FlowRow] = None
    sources: list[ContextSourceStatus] = Field(default_factory=list)


class MentionMetricsSchema(StrictBaseModel):
    source: str
    as_of: Optional[str] = None
    latest_date: Optional[str] = None
    latest_value: Optional[float] = None
    baseline_mean: Optional[float] = None
    spike_ratio: Optional[float] = None
    zscore: Optional[float] = None
    spike: bool = False
    samples: int = 0
    negative_score: Optional[float] = None
    negative_spike: bool = False
    cadence_limited: bool = False


class ContextSocialSection(StrictBaseModel):
    enabled: bool
    status: str
    spike: bool = False
    euphoria: bool = False
    euphoria_detail: str = ""
    trends: Optional[MentionMetricsSchema] = None
    reddit: Optional[MentionMetricsSchema] = None
    sources: list[ContextSourceStatus] = Field(default_factory=list)


class SignalContext(StrictBaseModel):
    enabled: bool
    decision: ContextDecision
    flags: list[str] = Field(default_factory=list)
    downgrade_reason: Optional[str] = None
    rules: list[ContextRule] = Field(default_factory=list)
    sources: list[ContextSourceStatus] = Field(default_factory=list)
    news: ContextNewsSection
    institutions: ContextInstitutionsSection
    social: ContextSocialSection


class SignalResponse(StrictBaseModel):
    symbol: str
    exchange: Exchange
    company_name: str
    mode: SignalMode
    status: SignalStatus
    confidence: int = Field(ge=0, le=100)
    confidence_note: str
    summary: str
    reasons_passed: list[SignalChecklistItem] = Field(default_factory=list)
    reasons_failed: list[SignalChecklistItem] = Field(default_factory=list)
    regime: SignalRegime
    setup: Optional[str] = None
    plan: Optional[SignalTradePlan] = None
    backtest_stats: Optional[SignedBacktestStats] = None
    reference_close: Optional[float] = None
    price_basis: str = "adjusted"
    data_source: str = "YFINANCE"
    data_timestamp: str = ""
    weekly_completed_through: Optional[date] = None
    flags: list[str] = Field(default_factory=list)
    context: SignalContext
    disclaimer: str = DISCLAIMER

    @model_validator(mode="after")
    def _plan_only_for_buy(self) -> "SignalResponse":
        if self.status != "BUY" and self.plan is not None:
            raise ValueError("Trade plan is only permitted when status is BUY.")
        return self
