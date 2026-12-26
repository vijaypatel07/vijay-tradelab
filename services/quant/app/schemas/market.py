"""Market data schemas with strict provenance & freshness tagging."""

from datetime import datetime
from decimal import Decimal
from typing import Literal, Optional
from pydantic import Field

from app.schemas.common import Exchange, FreshnessTier, StrictBaseModel


class QuoteSnapshot(StrictBaseModel):
    symbol: str
    exchange: Exchange = Exchange.NSE
    company_name: str
    sector: str
    last_price: Decimal
    prev_close: Decimal
    change: Decimal
    change_pct: Decimal
    day_open: Decimal
    day_high: Decimal
    day_low: Decimal
    volume: int = 0
    week52_high: Optional[Decimal] = None
    week52_low: Optional[Decimal] = None
    bid_price: Optional[Decimal] = None
    ask_price: Optional[Decimal] = None
    upper_circuit: Optional[Decimal] = None
    lower_circuit: Optional[Decimal] = None
    source: str
    freshness_tier: FreshnessTier
    quote_ts: datetime
    cached: bool = False


class DepthLevel(StrictBaseModel):
    price: Decimal
    quantity: int
    orders: int = 1


class MarketDepthResponse(StrictBaseModel):
    symbol: str
    exchange: Exchange = Exchange.NSE
    last_price: Decimal
    best_bid: Decimal
    best_ask: Decimal
    spread: Decimal
    spread_pct: Decimal
    total_bid_qty: int
    total_ask_qty: int
    upper_circuit: Decimal
    lower_circuit: Decimal
    bids: list[DepthLevel]
    asks: list[DepthLevel]
    depth_mode: str = "SIMULATED_L2_FROM_LTP"
    source: str
    freshness_tier: FreshnessTier
    quote_ts: datetime
    disclaimer: str = (
        "Simulated 5-level bid/ask market depth anchored to verified LTP. "
        "Unless live broker Level-2 websocket depth is connected, queue quantities are synthetic."
    )


class CandleBar(StrictBaseModel):
    ts: datetime
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: int = 0


class IndicatorPoint(StrictBaseModel):
    ts: datetime
    ema20: Optional[Decimal] = None
    ema50: Optional[Decimal] = None
    ema100: Optional[Decimal] = None
    ema200: Optional[Decimal] = None
    sma20: Optional[Decimal] = None
    sma50: Optional[Decimal] = None
    sma200: Optional[Decimal] = None
    rsi14: Optional[Decimal] = None
    macd: Optional[Decimal] = None
    macd_signal: Optional[Decimal] = None
    macd_hist: Optional[Decimal] = None
    bb_upper: Optional[Decimal] = None
    bb_middle: Optional[Decimal] = None
    bb_lower: Optional[Decimal] = None
    vwap: Optional[Decimal] = None
    supertrend: Optional[Decimal] = None
    supertrend_dir: Optional[int] = None


class CandleSeriesResponse(StrictBaseModel):
    symbol: str
    exchange: Exchange
    timeframe: str
    source: str
    freshness_tier: FreshnessTier
    market_status: Optional[str] = None
    last_updated: Optional[datetime] = None
    bars: list[CandleBar]
    indicators: list[IndicatorPoint]


class SymbolSearchItem(StrictBaseModel):
    symbol: str
    exchange: Exchange
    company_name: str
    sector: str
    index_universe: str = "NSE"
    last_price: Optional[Decimal] = None
    change_pct: Optional[Decimal] = None
    freshness_tier: Optional[FreshnessTier] = None


class MarketStatusInfo(StrictBaseModel):
    exchange: Exchange = Exchange.NSE
    status: str  # OPEN | PRE_OPEN | POST_CLOSE | CLOSED
    is_open: bool
    reason: str
    ist_time: datetime
    session_window: str = "09:15 – 15:30 IST"


class MarketIndexSnapshot(StrictBaseModel):
    symbol: str
    name: str
    exchange: Exchange = Exchange.NSE
    last_price: Optional[Decimal] = None
    prev_close: Optional[Decimal] = None
    change: Optional[Decimal] = None
    change_pct: Optional[Decimal] = None
    source: str = "UNAVAILABLE"
    freshness_tier: Optional[FreshnessTier] = None
    quote_ts: Optional[datetime] = None
    available: bool = True
    error: Optional[str] = None


class MarketOverviewResponse(StrictBaseModel):
    market_status: MarketStatusInfo
    indices: list[MarketIndexSnapshot]
    movers: list[QuoteSnapshot] = Field(default_factory=list)
    generated_at: datetime


class ProviderHealthItem(StrictBaseModel):
    provider_id: str
    label: str
    tier: FreshnessTier
    configured: bool
    cost_label: str
    notes: str


class ScannerRequest(StrictBaseModel):
    symbols: list[str] = Field(default_factory=list, max_length=60)
    exchange: Exchange = Exchange.NSE
    timeframe: str = "1d"
    rsi_below: Optional[Decimal] = Field(default=None, ge=0, le=100)
    rsi_above: Optional[Decimal] = Field(default=None, ge=0, le=100)
    above_ema20: Optional[bool] = None
    min_rel_volume: Optional[Decimal] = Field(default=None, ge=0, le=50)
    macd_bullish_only: bool = False


class ScannerHit(StrictBaseModel):
    symbol: str
    exchange: Exchange = Exchange.NSE
    company_name: str
    sector: str
    last_price: Decimal
    change_pct: Decimal
    rsi14: Optional[Decimal] = None
    ema20: Optional[Decimal] = None
    ema50: Optional[Decimal] = None
    rel_volume: Optional[Decimal] = None
    macd_signal_state: str
    trend_label: str
    source: str
    freshness_tier: FreshnessTier
    as_of: datetime


FlowTimeframe = Literal["daily", "weekly", "monthly"]
FlowStatus = Literal["OK", "INSUFFICIENT_HISTORY", "UNAVAILABLE"]


class FlowSectorItem(StrictBaseModel):
    sector: str
    avg_pct: float
    inflow_cr: float
    outflow_cr: float
    net_flow_cr: float
    total_cr: float
    rel_volume: float = 1.0
    surge: bool = False
    line_density: int = 1
    stock_count: int = 0
    up_count: int = 0
    down_count: int = 0
    leader_symbol: str = ""
    leader_name: str = ""
    leader_pct: float = 0.0
    leader_turnover_cr: float = 0.0


class FlowStockItem(StrictBaseModel):
    symbol: str
    name: str
    sector: str
    exchange: Exchange = Exchange.NSE
    price: float
    pct_change: float
    inflow_cr: float
    outflow_cr: float
    net_flow_cr: float
    turnover_cr: float
    rel_volume: float = 1.0
    surge: bool = False
    line_density: int = 1
    bubble_size: float = 0.5


class MarketFlowResponse(StrictBaseModel):
    timeframe: FlowTimeframe
    status: FlowStatus
    period_label: str
    footer_period_phrase: str
    as_of_date: Optional[str] = None
    window_start: Optional[str] = None
    window_end: Optional[str] = None
    sessions_available: int = 0
    sessions_required: int = 1
    total_stocks: int = 0
    up_count: int = 0
    down_count: int = 0
    inflow_total_cr: float = 0.0
    outflow_total_cr: float = 0.0
    sectors: list[FlowSectorItem] = Field(default_factory=list)
    inflows: list[FlowStockItem] = Field(default_factory=list)
    outflows: list[FlowStockItem] = Field(default_factory=list)
    source: str = "FLOW_DAILY"
    generated_at: datetime
    note: Optional[str] = None
