"""Schemas for the AI stock analyst (swing + positional suggestions)."""

from datetime import datetime
from decimal import Decimal
from typing import Literal, Optional

from pydantic import Field, field_validator

from app.schemas.common import Exchange, StrictBaseModel

AnalysisVerdict = Literal["FAVORABLE", "WAIT", "NOT_FAVORABLE"]
AnalysisHorizon = Literal["SWING", "POSITIONAL"]
AnalysisMode = Literal["DETERMINISTIC", "GEMINI_GROUNDED"]


class StockAnalysisRequest(StrictBaseModel):
    symbol: str = Field(min_length=1, max_length=30)
    exchange: Exchange = Exchange.NSE
    refresh: bool = False

    @field_validator("symbol", mode="before")
    @classmethod
    def _clean_symbol(cls, value: str) -> str:
        cleaned = str(value or "").strip().upper()
        if not cleaned:
            raise ValueError("Symbol cannot be blank.")
        if len(cleaned) > 30:
            raise ValueError("Symbol exceeds 30 characters.")
        return cleaned


class FactorScore(StrictBaseModel):
    key: str
    label: str
    score: Optional[Decimal] = None
    label_text: str
    available: bool
    detail: str = ""
    metrics: list[str] = Field(default_factory=list)


class HorizonSuggestion(StrictBaseModel):
    horizon: AnalysisHorizon
    horizon_label: str
    verdict: AnalysisVerdict
    favorable_to_buy: bool
    score: Decimal
    confidence: int = Field(ge=0, le=100)
    summary: str
    entry_low: Decimal
    entry_high: Decimal
    stop_loss: Decimal
    target_1: Decimal
    target_2: Decimal
    risk_reward: Decimal
    risk_pct: Decimal
    reward_pct: Decimal
    reasons: list[str] = Field(default_factory=list)
    risks: list[str] = Field(default_factory=list)
    llm_summary: Optional[str] = None


class NewsItemSchema(StrictBaseModel):
    title: str
    publisher: str = ""
    url: str = ""
    published_at: Optional[datetime] = None
    source: str = ""
    sentiment_label: str = "NEUTRAL"
    sentiment_score: Decimal = Decimal("0")
    high_severity_negative: bool = False


class FundamentalsSnapshot(StrictBaseModel):
    available: bool = False
    source: str = "YAHOO_FINANCE"
    as_of: Optional[datetime] = None
    error: str = ""
    company_name: str = ""
    sector: str = ""
    industry: str = ""
    business_summary: str = ""
    market_cap: Optional[Decimal] = None
    trailing_pe: Optional[Decimal] = None
    forward_pe: Optional[Decimal] = None
    price_to_book: Optional[Decimal] = None
    roe_pct: Optional[Decimal] = None
    debt_to_equity: Optional[Decimal] = None
    revenue_growth_pct: Optional[Decimal] = None
    earnings_growth_pct: Optional[Decimal] = None
    profit_margin_pct: Optional[Decimal] = None
    operating_margin_pct: Optional[Decimal] = None
    dividend_yield_pct: Optional[Decimal] = None
    beta: Optional[Decimal] = None
    trailing_eps: Optional[Decimal] = None
    book_value: Optional[Decimal] = None
    target_mean_price: Optional[Decimal] = None
    recommendation_key: str = ""
    analyst_count: Optional[int] = None


class SourceStatus(StrictBaseModel):
    name: str
    status: str
    detail: str = ""


class StockAnalysisResponse(StrictBaseModel):
    symbol: str
    exchange: Exchange
    company_name: str
    sector: str
    generated_at: datetime
    last_price: Decimal
    change_pct: Optional[Decimal] = None
    price_source: str = ""
    price_freshness_tier: Optional[str] = None
    analysis_mode: AnalysisMode = "DETERMINISTIC"
    factors: list[FactorScore] = Field(default_factory=list)
    swing: HorizonSuggestion
    positional: HorizonSuggestion
    news: list[NewsItemSchema] = Field(default_factory=list)
    news_summary: str = ""
    fundamentals: FundamentalsSnapshot = Field(default_factory=FundamentalsSnapshot)
    sources: list[SourceStatus] = Field(default_factory=list)
    disclaimer: str = (
        "Educational research only — not SEBI-registered investment advice. "
        "Markets are subject to risk; always use a stop-loss and position sizing."
    )


# ------------------------------------------------------------------
# S&P1 AI Stock Analyst Screener (OHLCV Technical + Stock Mood scan)
# ------------------------------------------------------------------
Sp1ScreenerMode = Literal["both", "swing", "positional"]
Sp1UniverseId = Literal[
    "nifty500",
    "total_market_750",
    "smallcap_250",
    "smallcap_500",
    "microcap_250",
    "all_nse_eq",
]


class Sp1ScreenerRequest(StrictBaseModel):
    mode: Sp1ScreenerMode = "both"
    universe: Sp1UniverseId = "nifty500"
    min_score: float = Field(default=70.0, ge=50.0, le=100.0)
    limit: int = Field(default=150, ge=1, le=500)
    min_turnover_cr: Optional[float] = Field(default=2.0, ge=0.0, le=10000.0)
    min_price: Optional[float] = Field(default=20.0, ge=0.0, le=1000000.0)
    exclude_circuit_locked: bool = True
    offset: int = Field(default=0, ge=0)
    batch_size: Optional[int] = Field(default=None, ge=1, le=500)


class Sp1ScreenerHit(StrictBaseModel):
    symbol: str
    company_name: str
    industry: str = ""
    cap_tier: str = "Nifty 500"
    exchange: Exchange = Exchange.NSE
    as_of_session: str
    last_price: float
    primary_horizon: Literal["SWING", "POSITIONAL", "BOTH"]
    best_score: float
    swing_score: float
    positional_score: float
    tech_score: float
    mood_score: float
    swing_buy: bool
    positional_buy: bool
    entry_low: float
    entry_high: float
    stop_loss: float
    target_1: float
    target_2: float
    risk_reward: float
    risk_pct: float
    reward_pct: float
    rsi14: Optional[float] = None
    return_20d_pct: Optional[float] = None
    return_50d_pct: Optional[float] = None
    rel_volume: Optional[float] = None
    avg_turnover_20d_cr: Optional[float] = None
    rs_vs_nifty_50d_pct: Optional[float] = None
    drawdown_from_52w_high_pct: Optional[float] = None


class Sp1ScreenerResponse(StrictBaseModel):
    as_of_session: Optional[str] = None
    mode: Sp1ScreenerMode
    universe: Sp1UniverseId = "nifty500"
    universe_label: str = "Nifty 500"
    min_score: float
    universe_size: int
    scanned_count: int
    offset: int = 0
    batch_scanned: int = 0
    total_symbols: int = 0
    has_more: bool = False
    prefilter_passed: int = 0
    filtered_out_price: int = 0
    filtered_out_turnover: int = 0
    filtered_out_circuit: int = 0
    buy_count: int
    swing_buy_count: int
    positional_buy_count: int
    both_buy_count: int
    data_source: str = "LOCAL_OHLCV_CACHE"
    cache_available: bool = True
    note: str = ""
    disclaimer: str = (
        "Personal use, not investment advice. Screener ranks stocks using S&P1 "
        "deterministic OHLCV Technical + Stock Mood scores; click any stock to "
        "load live fundamentals, news, and the full AI Stock Analyst report."
    )
    items: list[Sp1ScreenerHit] = Field(default_factory=list)
