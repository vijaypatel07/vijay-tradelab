"""Trading journal, strategy playbook, watchlist, alert, and grounded AI schemas."""

from datetime import datetime
from decimal import Decimal
from typing import Optional
from pydantic import Field

from app.schemas.common import EmotionalState, Exchange, OrderSide, StrictBaseModel


class StrategyCreateRequest(StrictBaseModel):
    name: str = Field(min_length=2, max_length=60)
    category: str = Field(
        default="SWING",
        pattern="^(INTRADAY|SWING|POSITIONAL|MEAN_REVERSION|MOMENTUM)$",
    )
    rules_markdown: str = ""
    target_rr: Decimal = Field(gt=0, le=20, default=Decimal("2.00"))
    default_timeframe: str = "1d"


class StrategyRecord(StrategyCreateRequest):
    id: str
    updated_at: datetime


class JournalEntryCreateRequest(StrictBaseModel):
    portfolio_id: str
    order_id: Optional[str] = None
    strategy_id: Optional[str] = None
    symbol: str
    side: OrderSide
    entry_price: Optional[Decimal] = None
    exit_price: Optional[Decimal] = None
    planned_sl: Optional[Decimal] = None
    planned_target: Optional[Decimal] = None
    realized_net_pnl: Optional[Decimal] = None
    intended_holding_months: Optional[int] = Field(default=None, ge=1, le=120)
    conviction: int = Field(ge=1, le=5, default=3)
    thesis: str = ""
    entry_reason: str = ""
    exit_reason: str = ""
    risk_factors: str = ""
    market_conditions: str = ""
    exit_reflection: str = ""
    emotional_state: EmotionalState = EmotionalState.CALM
    mistake_tags: list[str] = Field(default_factory=list)
    screenshot_paths: list[str] = Field(default_factory=list)


class JournalEntryUpdateRequest(StrictBaseModel):
    strategy_id: Optional[str] = None
    thesis: Optional[str] = None
    entry_reason: Optional[str] = None
    exit_reason: Optional[str] = None
    risk_factors: Optional[str] = None
    market_conditions: Optional[str] = None
    intended_holding_months: Optional[int] = Field(default=None, ge=1, le=120)
    planned_sl: Optional[Decimal] = None
    planned_target: Optional[Decimal] = None
    exit_reflection: Optional[str] = None
    emotional_state: Optional[EmotionalState] = None
    mistake_tags: Optional[list[str]] = None
    conviction: Optional[int] = Field(default=None, ge=1, le=5)
    screenshot_paths: Optional[list[str]] = None


class JournalEntryRecord(JournalEntryCreateRequest):
    id: str
    r_multiple: Optional[Decimal] = None
    created_at: datetime
    updated_at: datetime


class WatchlistCreateRequest(StrictBaseModel):
    name: str = Field(min_length=1, max_length=50)


class WatchlistUpdateRequest(StrictBaseModel):
    name: str = Field(min_length=1, max_length=50)


class WatchlistAddItemRequest(StrictBaseModel):
    symbol: str
    exchange: Exchange = Exchange.NSE
    notes: str = ""


class WatchlistReorderRequest(StrictBaseModel):
    symbols: list[str] = Field(min_length=1, max_length=100)


class AlertCreateRequest(StrictBaseModel):
    symbol: str
    exchange: Exchange = Exchange.NSE
    condition: str = Field(pattern="^(ABOVE|BELOW|RSI_BELOW|RSI_ABOVE)$")
    threshold: Decimal


class AIAssistantQueryRequest(StrictBaseModel):
    portfolio_id: str
    question: str = Field(min_length=3, max_length=500)


class AIAssistantQueryResponse(StrictBaseModel):
    answer_markdown: str
    cited_order_ids: list[str]
    cited_journal_ids: list[str]
    grounded_mode: str
