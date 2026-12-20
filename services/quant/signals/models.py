"""Serializable value objects shared by strategies, trade plans and backtests."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Any, Literal, Optional

SignalStatus = Literal["BUY", "WAIT", "AVOID"]
SignalMode = Literal["swing", "positional"]

CONFIDENCE_NOTE = (
    "Rule confidence: deterministic weighted checklist score (0-100), "
    "not a calibrated probability."
)
PRICE_BASIS = "adjusted"
DISCLAIMER = "Personal use, not investment advice"

EARNINGS_KNOWN = "KNOWN"
EARNINGS_NONE = "NO_EVENT"
EARNINGS_UNKNOWN = "UNKNOWN"


def _money(value: Optional[Decimal]) -> Optional[str]:
    if value is None:
        return None
    return format(value.quantize(Decimal("0.01")), "f")


@dataclass(frozen=True)
class ChecklistItem:
    key: str
    category: str
    label: str
    passed: bool
    detail: str
    mandatory: bool = True
    weight: float = 1.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "key": self.key,
            "category": self.category,
            "label": self.label,
            "passed": bool(self.passed),
            "detail": self.detail,
            "mandatory": bool(self.mandatory),
            "weight": float(self.weight),
        }


@dataclass(frozen=True)
class TradePlan:
    mode: SignalMode
    setup: Optional[str]
    entry: Decimal
    stop_loss: Decimal
    target_1: Decimal
    target_2: Decimal
    quantity: int
    risk_per_share: Decimal
    risk_amount: Decimal
    position_value: Decimal
    reward_risk_t1: Decimal
    reward_risk_t2: Decimal
    capital: Decimal
    tick_size: Decimal
    resistance: Optional[Decimal]
    atr: Decimal
    binding_cap: str
    entry_type: str = "NEXT_OPEN_REFERENCE"

    def to_dict(self) -> dict[str, Any]:
        return {
            "mode": self.mode,
            "setup": self.setup,
            "entry": _money(self.entry),
            "stop_loss": _money(self.stop_loss),
            "target_1": _money(self.target_1),
            "target_2": _money(self.target_2),
            "quantity": int(self.quantity),
            "risk_per_share": _money(self.risk_per_share),
            "risk_amount": _money(self.risk_amount),
            "position_value": _money(self.position_value),
            "reward_risk_t1": _money(self.reward_risk_t1),
            "reward_risk_t2": _money(self.reward_risk_t2),
            "capital": _money(self.capital),
            "tick_size": _money(self.tick_size),
            "resistance": _money(self.resistance),
            "atr": _money(self.atr),
            "binding_cap": self.binding_cap,
            "entry_type": self.entry_type,
        }


@dataclass(frozen=True)
class RegimeState:
    as_of: Optional[date]
    allow_new_buy: bool
    nifty_close: Optional[float]
    nifty_sma: Optional[float]
    nifty_ma_length: int
    nifty_above_sma: Optional[bool]
    breadth_pct: Optional[float]
    breadth_min_pct: float
    breadth_available: bool
    breadth_coverage_pct: Optional[float]
    breadth_ma_length: int
    flags: tuple[str, ...] = ()
    explanation: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "as_of": self.as_of.isoformat() if self.as_of else None,
            "allow_new_buy": bool(self.allow_new_buy),
            "nifty_close": self.nifty_close,
            "nifty_sma": self.nifty_sma,
            "nifty_ma_length": int(self.nifty_ma_length),
            "nifty_above_sma": self.nifty_above_sma,
            "breadth_pct": self.breadth_pct,
            "breadth_min_pct": self.breadth_min_pct,
            "breadth_available": bool(self.breadth_available),
            "breadth_coverage_pct": self.breadth_coverage_pct,
            "breadth_ma_length": int(self.breadth_ma_length),
            "flags": list(self.flags),
            "explanation": self.explanation,
        }


@dataclass(frozen=True)
class EarningsInfo:
    """Result of the earnings calendar for one symbol/date window."""

    status: str = EARNINGS_UNKNOWN  # KNOWN | NO_EVENT | UNKNOWN
    dates: tuple[date, ...] = ()
    source: str = "none"
    flags: tuple[str, ...] = ()

    @property
    def known(self) -> bool:
        return self.status in (EARNINGS_KNOWN, EARNINGS_NONE)


@dataclass(frozen=True)
class EvaluationContext:
    """Point-in-time, symbol-specific inputs that are not in the price frame."""

    as_of: date
    exchange: str = "NSE"
    regime: Optional[RegimeState] = None
    universe_status: str = "unavailable"  # member|outside|unavailable|stale|rank_missing
    universe_has_rank: bool = False
    swing_rs_pct: Optional[float] = None
    positional_rs_pct: Optional[float] = None
    fallback_excess_6m: Optional[float] = None
    earnings: EarningsInfo = field(default_factory=EarningsInfo)
    flags: tuple[str, ...] = ()
    holiday_calendar_partial: bool = False
    bse_only: bool = False
    data_source: str = "YFINANCE"
    reference_close: Optional[float] = None

    def all_flags(self) -> tuple[str, ...]:
        flags: list[str] = []
        for source in (self.flags, self.earnings.flags, self.regime.flags if self.regime else ()):
            for flag in source:
                if flag and flag not in flags:
                    flags.append(flag)
        return tuple(flags)


@dataclass(frozen=True)
class CoreSignal:
    symbol: str
    exchange: str
    mode: SignalMode
    status: SignalStatus
    confidence: int
    summary: str
    checklist: tuple[ChecklistItem, ...]
    regime: RegimeState
    plan: Optional[TradePlan]
    setup: Optional[str]
    flags: tuple[str, ...]
    as_of_session: date
    data_timestamp: str
    weekly_completed_through: Optional[date]
    last_close: float
    trigger_level: Optional[float]
    stop_raw: Optional[float]
    resistance: Optional[float]
    atr_value: Optional[float]
    avg_volume: Optional[float]
    entry_qualified: bool = False
    confidence_note: str = CONFIDENCE_NOTE
    price_basis: str = PRICE_BASIS
    disclaimer: str = DISCLAIMER

    @property
    def reasons_passed(self) -> tuple[ChecklistItem, ...]:
        return tuple(item for item in self.checklist if item.passed)

    @property
    def reasons_failed(self) -> tuple[ChecklistItem, ...]:
        return tuple(item for item in self.checklist if not item.passed)

    def to_dict(self) -> dict[str, Any]:
        return {
            "symbol": self.symbol,
            "exchange": self.exchange,
            "mode": self.mode,
            "status": self.status,
            "confidence": int(self.confidence),
            "confidence_note": self.confidence_note,
            "summary": self.summary,
            "reasons_passed": [item.to_dict() for item in self.reasons_passed],
            "reasons_failed": [item.to_dict() for item in self.reasons_failed],
            "regime": self.regime.to_dict(),
            "setup": self.setup,
            "plan": self.plan.to_dict() if (self.plan is not None and self.status == "BUY") else None,
            "flags": list(self.flags),
            "data_timestamp": self.data_timestamp,
            "weekly_completed_through": (
                self.weekly_completed_through.isoformat()
                if self.weekly_completed_through
                else None
            ),
            "price_basis": self.price_basis,
            "disclaimer": self.disclaimer,
        }
