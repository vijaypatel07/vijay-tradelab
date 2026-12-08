"""Shared domain enums and strict financial Decimal serialization types."""

from datetime import datetime
from decimal import Decimal
from enum import Enum
from typing import Optional
from pydantic import BaseModel, ConfigDict


class Exchange(str, Enum):
    NSE = "NSE"
    BSE = "BSE"


class Segment(str, Enum):
    CNC = "CNC"  # Equity Delivery
    MIS = "MIS"  # Equity Intraday
    RAW = "RAW"  # Zero-fee mathematical comparison


class ChargeProfile(str, Enum):
    NSE_CNC = "NSE_CNC"
    NSE_MIS = "NSE_MIS"
    RAW = "RAW"


class OrderSide(str, Enum):
    BUY = "BUY"
    SELL = "SELL"


class OrderType(str, Enum):
    MARKET = "MARKET"
    LIMIT = "LIMIT"
    STOP = "STOP"
    STOP_LIMIT = "STOP_LIMIT"


class OrderStatus(str, Enum):
    OPEN = "OPEN"
    PARTIAL = "PARTIAL"
    FILLED = "FILLED"
    CANCELLED = "CANCELLED"
    REJECTED = "REJECTED"


class FreshnessTier(str, Enum):
    LIVE = "LIVE"
    DELAYED = "DELAYED"
    EOD_HISTORICAL = "EOD_HISTORICAL"


class EmotionalState(str, Enum):
    CALM = "CALM"
    CONFIDENT = "CONFIDENT"
    FOMO = "FOMO"
    FEARFUL = "FEARFUL"
    REVENGE = "REVENGE"
    HESITANT = "HESITANT"


class StrictBaseModel(BaseModel):
    """Base schema serializing Decimal cleanly as float/string only at JSON boundary."""

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)


class HealthStatus(StrictBaseModel):
    status: str
    db_mode: str
    db_healthy: bool = True
    latency_ms: Optional[float] = None
    auth_mode: str
    active_quote_provider: str
    available_providers: list[str]
    timestamp: datetime
    disclaimer: str = "Virtual paper trading & research only. Zero real-money routing."


class ChargeBreakdownModel(StrictBaseModel):
    brokerage: Decimal
    stt: Decimal
    exchange_fee: Decimal
    sebi_fee: Decimal
    stamp_duty: Decimal
    gst: Decimal
    slippage_cost: Decimal = Decimal("0.00")
    total: Decimal
    charge_profile: ChargeProfile
    explanation: Optional[str] = None
