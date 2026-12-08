"""Trading journal, strategy playbook, watchlist, alert, and grounded AI schemas."""

from datetime import datetime
from decimal import Decimal
import re
from typing import Literal, Optional
from pydantic import Field, field_validator

from app.schemas.common import EmotionalState, Exchange, OrderSide, StrictBaseModel

_ALLOWED_TF = Literal["1m", "5m", "15m", "30m", "1h", "1d", "1wk", "1mo"]
_UNSAFE_URI_RE = re.compile(r"^\s*(javascript|data|vbscript):", re.IGNORECASE)


def _clean_text(val: str, field_name: str, min_len: int = 1) -> str:
    cleaned = str(val or "").strip()
    if len(cleaned) < min_len:
        raise ValueError(f"{field_name} cannot be blank.")
    return cleaned


def _clean_screenshot_paths(paths: list[str]) -> list[str]:
    out: list[str] = []
    for raw in paths[:20]:
        s = str(raw or "").strip()
        if not s:
            continue
        if _UNSAFE_URI_RE.match(s):
            raise ValueError("Unsafe URI scheme in screenshot_paths.")
        if len(s) > 500:
            raise ValueError("Screenshot path exceeds 500 characters.")
        out.append(s)
    return out


class StrategyCreateRequest(StrictBaseModel):
    name: str = Field(min_length=2, max_length=60)
    category: str = Field(
        default="SWING",
        pattern="^(INTRADAY|SWING|POSITIONAL|MEAN_REVERSION|MOMENTUM)$",
    )
    rules_markdown: str = Field(default="", max_length=10000)
    target_rr: Decimal = Field(gt=0, le=20, default=Decimal("2.00"))
    default_timeframe: _ALLOWED_TF = "1d"

    @field_validator("name", mode="before")
    @classmethod
    def _clean_strategy_name(cls, v: str) -> str:
        return _clean_text(v, "Strategy name", min_len=2)


class StrategyUpdateRequest(StrictBaseModel):
    name: Optional[str] = Field(default=None, min_length=2, max_length=60)
    category: Optional[str] = Field(
        default=None,
        pattern="^(INTRADAY|SWING|POSITIONAL|MEAN_REVERSION|MOMENTUM)$",
    )
    rules_markdown: Optional[str] = Field(default=None, max_length=10000)
    target_rr: Optional[Decimal] = Field(default=None, gt=0, le=20)
    default_timeframe: Optional[_ALLOWED_TF] = None

    @field_validator("name", mode="before")
    @classmethod
    def _clean_update_strategy_name(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        return _clean_text(v, "Strategy name", min_len=2)


class StrategyRecord(StrategyCreateRequest):
    id: str
    updated_at: datetime


class JournalEntryCreateRequest(StrictBaseModel):
    portfolio_id: str
    order_id: Optional[str] = None
    strategy_id: Optional[str] = None
    symbol: str
    side: OrderSide
    entry_price: Optional[Decimal] = Field(default=None, gt=0, le=Decimal("100000000.00"))
    exit_price: Optional[Decimal] = Field(default=None, gt=0, le=Decimal("100000000.00"))
    planned_sl: Optional[Decimal] = Field(default=None, gt=0, le=Decimal("100000000.00"))
    planned_target: Optional[Decimal] = Field(default=None, gt=0, le=Decimal("100000000.00"))
    realized_net_pnl: Optional[Decimal] = Field(default=None, ge=Decimal("-1000000000.00"), le=Decimal("1000000000.00"))
    intended_holding_months: Optional[int] = Field(default=None, ge=1, le=120)
    conviction: int = Field(ge=1, le=5, default=3)
    thesis: str = Field(default="", max_length=2000)
    entry_reason: str = Field(default="", max_length=1000)
    exit_reason: str = Field(default="", max_length=1000)
    risk_factors: str = Field(default="", max_length=1000)
    market_conditions: str = Field(default="", max_length=1000)
    exit_reflection: str = Field(default="", max_length=2000)
    emotional_state: EmotionalState = EmotionalState.CALM
    mistake_tags: list[str] = Field(default_factory=list, max_length=20)
    screenshot_paths: list[str] = Field(default_factory=list, max_length=20)

    @field_validator("screenshot_paths", mode="before")
    @classmethod
    def _validate_screenshots(cls, v: Optional[list[str]]) -> list[str]:
        return _clean_screenshot_paths(v or [])


class JournalEntryUpdateRequest(StrictBaseModel):
    strategy_id: Optional[str] = None
    thesis: Optional[str] = Field(default=None, max_length=2000)
    entry_reason: Optional[str] = Field(default=None, max_length=1000)
    exit_reason: Optional[str] = Field(default=None, max_length=1000)
    risk_factors: Optional[str] = Field(default=None, max_length=1000)
    market_conditions: Optional[str] = Field(default=None, max_length=1000)
    intended_holding_months: Optional[int] = Field(default=None, ge=1, le=120)
    planned_sl: Optional[Decimal] = Field(default=None, gt=0, le=Decimal("100000000.00"))
    planned_target: Optional[Decimal] = Field(default=None, gt=0, le=Decimal("100000000.00"))
    exit_reflection: Optional[str] = Field(default=None, max_length=2000)
    emotional_state: Optional[EmotionalState] = None
    mistake_tags: Optional[list[str]] = Field(default=None, max_length=20)
    conviction: Optional[int] = Field(default=None, ge=1, le=5)
    screenshot_paths: Optional[list[str]] = Field(default=None, max_length=20)

    @field_validator("screenshot_paths", mode="before")
    @classmethod
    def _validate_update_screenshots(cls, v: Optional[list[str]]) -> Optional[list[str]]:
        if v is None:
            return None
        return _clean_screenshot_paths(v)


class JournalEntryRecord(JournalEntryCreateRequest):
    id: str
    r_multiple: Optional[Decimal] = None
    created_at: datetime
    updated_at: datetime


class WatchlistCreateRequest(StrictBaseModel):
    name: str = Field(min_length=1, max_length=50)

    @field_validator("name", mode="before")
    @classmethod
    def _clean_wl_create_name(cls, v: str) -> str:
        return _clean_text(v, "Watchlist name", min_len=1)


class WatchlistUpdateRequest(StrictBaseModel):
    name: str = Field(min_length=1, max_length=50)

    @field_validator("name", mode="before")
    @classmethod
    def _clean_wl_update_name(cls, v: str) -> str:
        return _clean_text(v, "Watchlist name", min_len=1)


class WatchlistAddItemRequest(StrictBaseModel):
    symbol: str
    exchange: Exchange = Exchange.NSE
    notes: str = Field(default="", max_length=500)


class WatchlistReorderRequest(StrictBaseModel):
    symbols: list[str] = Field(min_length=1, max_length=100)


class AlertCreateRequest(StrictBaseModel):
    symbol: str
    exchange: Exchange = Exchange.NSE
    condition: str = Field(pattern="^(ABOVE|BELOW|RSI_BELOW|RSI_ABOVE)$")
    threshold: Decimal = Field(gt=0, le=Decimal("10000000.00"))


class AIAssistantQueryRequest(StrictBaseModel):
    portfolio_id: str
    question: str = Field(min_length=3, max_length=500)

    @field_validator("question", mode="before")
    @classmethod
    def _clean_question(cls, v: str) -> str:
        return _clean_text(v, "Question", min_len=3)


class AIAssistantQueryResponse(StrictBaseModel):
    answer_markdown: str
    cited_order_ids: list[str]
    cited_journal_ids: list[str]
    grounded_mode: str
