"""Schemas for the daily swing & positional screens, morning brief and compare tools."""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import Field

from app.schemas.analysis import Sp1UniverseId
from app.schemas.common import Exchange, StrictBaseModel

ScreenId = Literal[
    "stage2",
    "swing_pullback",
    "breakout_55d",
    "vcp_base",
    "high_52w",
    "volume_shockers",
    "rs_leaders",
    "rsi_screen",
    "supertrend",
    "macd_cross",
    "ma_cross",
    "breakdown",
    "convergence",
]


class ScreenStock(StrictBaseModel):
    symbol: str
    company_name: str = ""
    industry: str = ""
    cap_tier: str = "Nifty 500"
    exchange: Exchange = Exchange.NSE
    as_of_session: Optional[str] = None
    last_price: float
    day_change_pct: Optional[float] = None

    # Cross-sectional & stage metrics
    stage: Optional[int] = None
    stage_label: str = ""
    stage2: bool = False
    stage2_since: Optional[str] = None
    rs_rating: Optional[float] = None

    # Returns
    return_1m_pct: Optional[float] = None
    return_3m_pct: Optional[float] = None
    return_6m_pct: Optional[float] = None
    return_9m_pct: Optional[float] = None
    return_12m_pct: Optional[float] = None

    # Trend & momentum
    rsi14: Optional[float] = None
    rsi_state: Optional[str] = None
    ema20: Optional[float] = None
    ema50: Optional[float] = None
    ema200: Optional[float] = None
    dist_from_ema20_pct: Optional[float] = None
    dist_from_ema50_pct: Optional[float] = None
    atr_pct: Optional[float] = None
    adr20_pct: Optional[float] = None
    macd: Optional[float] = None
    macd_hist: Optional[float] = None
    macd_cross_recent: bool = False
    supertrend_dir: Optional[int] = None
    supertrend_flip_recent: bool = False
    ma_cross_signal: Optional[str] = None

    # Range / 52-week
    high52: Optional[float] = None
    low52: Optional[float] = None
    dist_from_52w_high_pct: Optional[float] = None
    dist_from_52w_low_pct: Optional[float] = None
    touched_52w_high: bool = False
    closed_above_old_high: bool = False
    near_52w_high: bool = False

    # Volume & liquidity
    rel_volume_50d: Optional[float] = None
    traded_value_cr: Optional[float] = None
    avg_turnover_20d_cr: Optional[float] = None
    vol_surge_2d: bool = False
    volume_dryup: bool = False

    # 55-day breakout & pullback
    breakout_55d: bool = False
    breakout_high: Optional[float] = None
    breakout_above_pct: Optional[float] = None
    breakout_strong_volume: bool = False
    swing_low_10d: Optional[float] = None

    # VCP / base
    vcp_contractions: int = 0
    vcp_last_fall_pct: Optional[float] = None
    vcp_pivot: Optional[float] = None
    dist_from_pivot_pct: Optional[float] = None
    base_quality_score: Optional[float] = None

    # Risk / convergence
    failed_breakout: bool = False
    matched_screens: list[str] = Field(default_factory=list)
    screen_reason: str = ""


class ScreenMeta(StrictBaseModel):
    id: str
    title: str
    tagline: str = ""
    description: str = ""
    rules: list[str] = Field(default_factory=list)


class ScreenSummary(StrictBaseModel):
    id: str
    title: str
    tagline: str = ""
    description: str = ""
    rules: list[str] = Field(default_factory=list)
    count: int = 0
    top_symbols: list[str] = Field(default_factory=list)


class ScreensOverviewResponse(StrictBaseModel):
    as_of_session: Optional[str] = None
    universe: Sp1UniverseId = "nifty500"
    universe_label: str = "Nifty 500"
    universe_size: int = 0
    scanned_count: int = 0
    data_source: str = "LOCAL_OHLCV_CACHE"
    cache_available: bool = True
    note: str = ""
    screens: list[ScreenSummary] = Field(default_factory=list)
    disclaimer: str = (
        "Educational research only — not SEBI-registered investment advice. "
        "Screens are deterministic OHLCV outputs from the latest completed session."
    )


class ScreenResultResponse(StrictBaseModel):
    screen: ScreenMeta
    as_of_session: Optional[str] = None
    universe: Sp1UniverseId = "nifty500"
    universe_label: str = "Nifty 500"
    universe_size: int = 0
    scanned_count: int = 0
    match_count: int = 0
    data_source: str = "LOCAL_OHLCV_CACHE"
    cache_available: bool = True
    note: str = ""
    items: list[ScreenStock] = Field(default_factory=list)


class NiftyWeekPoint(StrictBaseModel):
    week_start: str
    open: float
    close: float
    change_pct: float
    up: bool


class SectorLeader(StrictBaseModel):
    industry: str
    count: int = 0
    avg_change_1m_pct: Optional[float] = None
    stage2_count: int = 0
    stage2_share_pct: float = 0.0


class MorningBriefResponse(StrictBaseModel):
    as_of_session: Optional[str] = None
    universe: Sp1UniverseId = "nifty500"
    universe_label: str = "Nifty 500"
    universe_size: int = 0
    scanned_count: int = 0
    cache_available: bool = True
    data_source: str = "LOCAL_OHLCV_CACHE"
    note: str = ""

    nifty_close: Optional[float] = None
    nifty_change_pct: Optional[float] = None
    nifty_sma50: Optional[float] = None
    nifty_sma200: Optional[float] = None
    nifty_above_sma50: Optional[bool] = None
    nifty_above_sma200: Optional[bool] = None
    nifty_dist_from_52w_high_pct: Optional[float] = None
    regime_label: str = ""
    regime_note: str = ""

    pct_above_sma200: float = 0.0
    pct_above_sma50: float = 0.0
    stage2_count: int = 0
    new_stage2_count: int = 0
    breakouts_55d_count: int = 0
    high_52w_count: int = 0
    volume_shockers_count: int = 0
    vcp_count: int = 0
    swing_pullback_count: int = 0
    rs_leaders_count: int = 0

    new_stage2: list[ScreenStock] = Field(default_factory=list)
    breakouts: list[ScreenStock] = Field(default_factory=list)
    leading_sectors: list[SectorLeader] = Field(default_factory=list)
    weekly_timeline: list[NiftyWeekPoint] = Field(default_factory=list)


class CompareStock(StrictBaseModel):
    symbol: str
    company_name: str = ""
    industry: str = ""
    cap_tier: str = "Nifty 500"
    as_of_session: Optional[str] = None
    last_price: Optional[float] = None
    day_change_pct: Optional[float] = None
    return_1m_pct: Optional[float] = None
    return_3m_pct: Optional[float] = None
    return_6m_pct: Optional[float] = None
    return_12m_pct: Optional[float] = None
    rsi14: Optional[float] = None
    rs_rating: Optional[float] = None
    stage: Optional[int] = None
    stage_label: str = ""
    dist_from_52w_high_pct: Optional[float] = None
    rel_volume_50d: Optional[float] = None
    atr_pct: Optional[float] = None
    matched_screens: list[str] = Field(default_factory=list)
    sparkline: list[float] = Field(default_factory=list)


class CompareResponse(StrictBaseModel):
    as_of_session: Optional[str] = None
    scanned_count: int = 0
    cache_available: bool = True
    note: str = ""
    benchmark_symbol: str = "^NSEI"
    benchmark_sparkline: list[float] = Field(default_factory=list)
    benchmark_return_1y_pct: Optional[float] = None
    stocks: list[CompareStock] = Field(default_factory=list)


class StockMetricsResponse(StrictBaseModel):
    found: bool = False
    symbol: str
    company_name: str = ""
    industry: str = ""
    cap_tier: str = ""
    as_of_session: Optional[str] = None
    last_price: Optional[float] = None
    day_change_pct: Optional[float] = None
    rs_rating: Optional[float] = None
    stage: Optional[int] = None
    stage_label: str = ""
    stage2_since: Optional[str] = None
    rsi14: Optional[float] = None
    vcp_contractions: int = 0
    base_quality_score: Optional[float] = None
    dist_from_52w_high_pct: Optional[float] = None
    dist_from_pivot_pct: Optional[float] = None
    volume_dryup: bool = False
    rel_volume_50d: Optional[float] = None
    matched_screens: list[str] = Field(default_factory=list)
