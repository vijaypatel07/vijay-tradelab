"""Typed loader for the single signals configuration file.

All strategy thresholds, costs, weights and paths come from ``config.toml``.
Tests can construct a config with ``load_config()`` and use
``dataclasses.replace`` on any section.
"""

from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Mapping, Sequence

PACKAGE_ROOT = Path(__file__).resolve().parent
SERVICE_ROOT = PACKAGE_ROOT.parent
DEFAULT_CONFIG_PATH = PACKAGE_ROOT / "config.toml"
DEFAULT_DATA_DIR = SERVICE_ROOT / "data" / "signals"


class ConfigError(ValueError):
    """Raised when config.toml is missing, malformed or fails validation."""


@dataclass(frozen=True)
class GeneralConfig:
    timezone: str = "Asia/Kolkata"
    capital_inr: float = 500000.0
    tick_size: float = 0.05
    warmup_years: float = 3.0
    log_level: str = "INFO"
    market_open: str = "09:15"
    market_close: str = "15:30"
    close_grace_minutes: int = 15


@dataclass(frozen=True)
class RegimeConfig:
    nifty_ma_length: int = 200
    breadth_ma_length: int = 50
    min_breadth_pct: float = 40.0
    min_universe_coverage_pct: float = 60.0
    breadth_strong_pct: float = 50.0


@dataclass(frozen=True)
class SwingConfig:
    weekly_ema_length: int = 30
    fast_ema_length: int = 20
    slow_ema_length: int = 50
    adx_period: int = 14
    adx_min: float = 20.0
    rs_lookback: int = 126
    rs_top_pct: float = 30.0
    fallback_rs_lookback: int = 126
    high_lookback: int = 252
    pullback_lookback: int = 5
    pullback_atr_band: float = 1.0
    rsi_period: int = 14
    rsi_dip_level: float = 50.0
    rsi_dip_lookback: int = 5
    volume_avg_days: int = 20
    pullback_volume_factor: float = 1.0
    breakout_lookback: int = 20
    breakout_volume_factor: float = 1.5
    atr_period: int = 14
    stop_lookback: int = 10
    stop_atr_buffer: float = 0.25
    max_risk_atr: float = 2.5
    t1_r: float = 1.5
    t2_r: float = 3.0
    book_fraction: float = 0.5
    time_stop_days: int = 10
    results_blackout_days: int = 5
    results_blackout_enabled: bool = True
    entry_trigger_mode: str = "close_confirmed_next_open"
    adx_strong_min: float = 25.0
    rs_strong_top_pct: float = 15.0
    volume_strong_factor: float = 2.0
    pullback_volume_strong_factor: float = 0.7


@dataclass(frozen=True)
class PositionalConfig:
    weekly_fast_ema_length: int = 10
    weekly_slow_ema_length: int = 30
    weekly_slope_lookback_weeks: int = 4
    weekly_atr_period: int = 14
    fast_ema_length: int = 20
    slow_ema_length: int = 50
    atr_period: int = 14
    adx_period: int = 14
    rsi_period: int = 14
    pullback_lookback: int = 5
    pullback_atr_band: float = 1.0
    volume_avg_days: int = 20
    breakout_lookback: int = 55
    breakout_volume_factor: float = 1.5
    rs_lookbacks: tuple[int, ...] = (126, 252)
    rs_top_pct: float = 25.0
    fallback_rs_lookback: int = 126
    high_lookback: int = 252
    high_proximity_pct: float = 15.0
    stop_low_weeks: int = 8
    stop_atr_buffer: float = 0.5
    max_risk_atr: float = 3.5
    t1_r: float = 2.0
    t2_r: float = 4.0
    book_fraction: float = 0.5
    trail_ema_weeks: int = 10
    chandelier_atr_mult: float = 3.0
    results_blackout_days: int = 5
    results_blackout_enabled: bool = False
    entry_trigger_mode: str = "close_confirmed_next_open"
    adx_strong_min: float = 25.0
    rs_strong_top_pct: float = 10.0
    volume_strong_factor: float = 2.0
    pullback_atr_strong_band: float = 0.5


@dataclass(frozen=True)
class TradePlanConfig:
    risk_pct: float = 1.0
    max_position_pct: float = 20.0
    adv_pct: float = 1.0
    adv_lookback: int = 20
    pivot_left: int = 5
    pivot_right: int = 5
    pivot_lookback: int = 252


@dataclass(frozen=True)
class ConfidenceConfig:
    trend_weight_each: float = 1.0
    strength_weight_each: float = 1.0
    setup_weight: float = 2.0
    regime_weight: float = 1.0
    plan_weight: float = 1.0
    results_weight: float = 0.5
    quality_weight_each: float = 0.25
    data_universe_weight: float = 0.5
    data_breadth_weight: float = 0.25
    data_calendar_weight: float = 0.25
    data_results_weight: float = 0.25


@dataclass(frozen=True)
class CostConfig:
    brokerage_flat: float = 0.0
    brokerage_pct: float = 0.0
    brokerage_cap: float = 20.0
    stt_buy_pct: float = 0.1
    stt_sell_pct: float = 0.1
    exchange_fee_pct: float = 0.00297
    sebi_fee_pct: float = 0.0001
    stamp_duty_buy_pct: float = 0.015
    gst_pct: float = 18.0
    dp_charge_per_sell: float = 15.93
    slippage_bps: float = 10.0


@dataclass(frozen=True)
class SensitivityConfig:
    enabled: bool = True
    swing_fast_ema: tuple[int, ...] = (15, 25)
    swing_slow_ema: tuple[int, ...] = (40, 60)
    swing_stop_atr_buffer: tuple[float, ...] = (0.5,)
    swing_max_risk_atr: tuple[float, ...] = (2.0, 3.0)
    positional_weekly_fast_ema: tuple[int, ...] = (8, 12)
    positional_weekly_slow_ema: tuple[int, ...] = (25, 35)
    positional_stop_atr_buffer: tuple[float, ...] = (0.75,)
    positional_max_risk_atr: tuple[float, ...] = (3.0, 4.0)


@dataclass(frozen=True)
class BacktestConfig:
    default_start: str = "2016-01-01"
    default_end: str = ""
    split_fraction: float = 0.70
    universe_default: str = "nifty500"
    fetch_chunk_size: int = 25
    request_pause_seconds: float = 0.5
    costs: CostConfig = field(default_factory=CostConfig)
    sensitivity: SensitivityConfig = field(default_factory=SensitivityConfig)


@dataclass(frozen=True)
class DataConfig:
    provider: str = "yfinance"
    cache_path: str = ""
    universe_csv: str = "assets/nifty500.csv"
    results_calendar: str = "unknown"
    precompute_snapshot: str = ""


@dataclass(frozen=True)
class NewsContextConfig:
    enabled: bool = True
    bse_announcements_enabled: bool = True
    nse_announcements_enabled: bool = True
    google_news_enabled: bool = True
    lookback_days: int = 7
    max_items: int = 40
    llm_enabled: bool = True
    keyword_fallback_enabled: bool = True
    severe_negative_action: str = "AVOID"
    other_negative_action: str = "WAIT"
    severe_event_types: tuple[str, ...] = (
        "FRAUD",
        "SEBI_ACTION",
        "AUDITOR_RESIGNATION",
        "DEFAULT",
        "MAJOR_DOWNGRADE",
    )


@dataclass(frozen=True)
class InstitutionsContextConfig:
    enabled: bool = True
    bulk_block_deals_enabled: bool = True
    shareholding_enabled: bool = True
    delivery_enabled: bool = True
    fno_enabled: bool = True
    flows_enabled: bool = True
    shareholding_quarters: int = 4
    shareholding_decline_quarters: int = 2
    delivery_avg_days: int = 20
    bulk_deal_lookback_days: int = 7
    delivery_missing_policy: str = "downgrade_wait"
    shareholding_missing_policy: str = "flag_only"
    partial_shareholding_policy: str = "flag_only"
    deals_missing_policy: str = "flag_only"
    fno_missing_policy: str = "flag_only"
    flows_missing_policy: str = "flag_only"


@dataclass(frozen=True)
class SocialContextConfig:
    enabled: bool = True
    trends_enabled: bool = True
    reddit_enabled: bool = True
    baseline_days: int = 30
    min_baseline_samples: int = 10
    spike_ratio: float = 2.0
    spike_zscore: float = 2.0
    spike_mode: str = "ratio_or_zscore"
    trends_missing_policy: str = "flag_only"
    reddit_missing_policy: str = "flag_only"
    negative_buzz_ratio: float = 1.5
    negative_buzz_score: float = -0.3
    euphoria_ema_length: int = 20
    euphoria_atr_period: int = 14
    euphoria_atr_mult: float = 2.5
    euphoria_rsi_period: int = 14
    euphoria_rsi_level: float = 75.0
    reddit_subreddits: tuple[str, ...] = ("IndiaInvestments", "IndianStockMarket")


@dataclass(frozen=True)
class ContextConfig:
    enabled: bool = True
    provider_timeout_seconds: float = 6.0
    provider_cache_ttl_seconds: int = 900
    response_cache_ttl_seconds: int = 120
    classification_cache_ttl_seconds: int = 86400
    price_mismatch_tolerance_pct: float = 5.0
    news: NewsContextConfig = field(default_factory=NewsContextConfig)
    institutions: InstitutionsContextConfig = field(default_factory=InstitutionsContextConfig)
    social: SocialContextConfig = field(default_factory=SocialContextConfig)


@dataclass(frozen=True)
class SignalConfig:
    general: GeneralConfig = field(default_factory=GeneralConfig)
    regime: RegimeConfig = field(default_factory=RegimeConfig)
    trade_plan: TradePlanConfig = field(default_factory=TradePlanConfig)
    swing: SwingConfig = field(default_factory=SwingConfig)
    positional: PositionalConfig = field(default_factory=PositionalConfig)
    confidence: ConfidenceConfig = field(default_factory=ConfidenceConfig)
    backtest: BacktestConfig = field(default_factory=BacktestConfig)
    data: DataConfig = field(default_factory=DataConfig)
    context: ContextConfig = field(default_factory=ContextConfig)

    def replace_section(self, name: str, **changes: Any) -> "SignalConfig":
        section = getattr(self, name)
        return replace(self, **{name: replace(section, **changes)})


# ---------------------------------------------------------------------------
# Loading
# ---------------------------------------------------------------------------
def _expect_keys(section: str, raw: Mapping[str, Any], allowed: Sequence[str]) -> None:
    unknown = sorted(set(raw) - set(allowed))
    if unknown:
        raise ConfigError(
            f"Unknown key(s) in [{section}]: {', '.join(unknown)}. "
            "Add them to config.py or remove the typo."
        )
    missing = sorted(set(allowed) - set(raw))
    if missing:
        raise ConfigError(
            f"Missing key(s) in [{section}]: {', '.join(missing)}."
        )


def _section(raw: Mapping[str, Any], name: str) -> Mapping[str, Any]:
    value = raw.get(name, {})
    if not isinstance(value, dict):
        raise ConfigError(f"[{name}] must be a TOML table.")
    return value


def _to_dataclass(section_name: str, data: Mapping[str, Any], cls: type) -> Any:
    """Build a dataclass from a TOML table with strict key checking."""
    fields = list(getattr(cls, "__dataclass_fields__").keys())
    _expect_keys(section_name, data, fields)
    return cls(**data)


def _tuple_fields(raw: Mapping[str, Any], fields: Sequence[str]) -> dict[str, Any]:
    out = dict(raw)
    for key in fields:
        if key in out:
            out[key] = tuple(out[key])
    return out


def load_config(path: str | os.PathLike[str] | None = None) -> SignalConfig:
    """Load and validate signals/config.toml (or a custom path/SIGNALS_CONFIG)."""
    config_path = Path(path or os.environ.get("SIGNALS_CONFIG") or DEFAULT_CONFIG_PATH)
    if not config_path.is_file():
        raise ConfigError(f"Signals config not found: {config_path}")
    try:
        raw = tomllib.loads(config_path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"Invalid TOML in {config_path}: {exc}") from exc

    # [context] is reserved for the Phase 3 context layer and ignored here.
    allowed_top = {
        "general", "regime", "trade_plan", "swing", "positional",
        "confidence", "data", "backtest", "context",
    }
    unknown_top = sorted(set(raw) - allowed_top)
    if unknown_top:
        raise ConfigError(f"Unknown top-level table(s): {', '.join(unknown_top)}")

    general = _to_dataclass("general", _section(raw, "general"), GeneralConfig)
    regime = _to_dataclass("regime", _section(raw, "regime"), RegimeConfig)
    trade_plan = _to_dataclass("trade_plan", _section(raw, "trade_plan"), TradePlanConfig)
    swing_raw = _section(raw, "swing")
    swing = _to_dataclass("swing", swing_raw, SwingConfig)
    positional_raw = _section(raw, "positional")
    positional = _to_dataclass(
        "positional",
        _tuple_fields(positional_raw, ["rs_lookbacks"]),
        PositionalConfig,
    )
    confidence = _to_dataclass("confidence", _section(raw, "confidence"), ConfidenceConfig)

    backtest_raw = dict(_section(raw, "backtest"))
    costs_raw = backtest_raw.pop("costs", None)
    sensitivity_raw = backtest_raw.pop("sensitivity", None)
    if costs_raw is None or sensitivity_raw is None:
        raise ConfigError("[backtest.costs] and [backtest.sensitivity] are required.")
    costs = _to_dataclass("backtest.costs", costs_raw, CostConfig)
    sens_data = _tuple_fields(
        sensitivity_raw,
        [
            "swing_fast_ema", "swing_slow_ema", "swing_stop_atr_buffer",
            "swing_max_risk_atr", "positional_weekly_fast_ema",
            "positional_weekly_slow_ema", "positional_stop_atr_buffer",
            "positional_max_risk_atr",
        ],
    )
    sensitivity = _to_dataclass("backtest.sensitivity", sens_data, SensitivityConfig)
    backtest = _to_dataclass(
        "backtest", {**backtest_raw, "costs": costs, "sensitivity": sensitivity}, BacktestConfig
    )
    data = _to_dataclass("data", _section(raw, "data"), DataConfig)
    context_raw = dict(_section(raw, "context")) if "context" in raw else {}
    news_raw = context_raw.pop("news", {}) or {}
    inst_raw = context_raw.pop("institutions", {}) or {}
    social_raw = context_raw.pop("social", {}) or {}
    news = _to_dataclass(
        "context.news",
        _tuple_fields(news_raw, ["severe_event_types"]),
        NewsContextConfig,
    )
    institutions = _to_dataclass("context.institutions", inst_raw, InstitutionsContextConfig)
    social = _to_dataclass(
        "context.social",
        _tuple_fields(social_raw, ["reddit_subreddits"]),
        SocialContextConfig,
    )
    context = _to_dataclass(
        "context",
        {**context_raw, "news": news, "institutions": institutions, "social": social},
        ContextConfig,
    )

    cfg = SignalConfig(
        general=general,
        regime=regime,
        trade_plan=trade_plan,
        swing=swing,
        positional=positional,
        confidence=confidence,
        backtest=backtest,
        data=data,
        context=context,
    )
    validate_config(cfg)
    return cfg


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------
def _positive(name: str, value: float) -> None:
    if not isinstance(value, (int, float)) or isinstance(value, bool) or value <= 0:
        raise ConfigError(f"{name} must be > 0 (got {value!r}).")


def _ratio(name: str, value: float) -> None:
    if not isinstance(value, (int, float)) or value <= 0 or value > 100:
        raise ConfigError(f"{name} must be in (0, 100] (got {value!r}).")


def validate_config(cfg: SignalConfig) -> None:
    g = cfg.general
    _positive("general.capital_inr", g.capital_inr)
    _positive("general.tick_size", g.tick_size)
    _positive("general.close_grace_minutes", g.close_grace_minutes)
    _positive("general.warmup_years", g.warmup_years)

    r = cfg.regime
    _positive("regime.nifty_ma_length", r.nifty_ma_length)
    _positive("regime.breadth_ma_length", r.breadth_ma_length)
    _ratio("regime.min_breadth_pct", r.min_breadth_pct)
    _ratio("regime.min_universe_coverage_pct", r.min_universe_coverage_pct)
    _ratio("regime.breadth_strong_pct", r.breadth_strong_pct)

    t = cfg.trade_plan
    _ratio("trade_plan.risk_pct", t.risk_pct)
    _ratio("trade_plan.max_position_pct", t.max_position_pct)
    _ratio("trade_plan.adv_pct", t.adv_pct)
    _positive("trade_plan.adv_lookback", t.adv_lookback)
    _positive("trade_plan.pivot_lookback", t.pivot_lookback)
    if t.pivot_left < 1 or t.pivot_right < 1:
        raise ConfigError("trade_plan pivot windows must be >= 1.")

    s = cfg.swing
    for name in (
        "weekly_ema_length", "fast_ema_length", "slow_ema_length", "adx_period",
        "rs_lookback", "fallback_rs_lookback", "high_lookback", "pullback_lookback",
        "rsi_period", "rsi_dip_lookback", "volume_avg_days",
        "breakout_lookback", "atr_period", "stop_lookback", "time_stop_days",
    ):
        _positive(f"swing.{name}", getattr(s, name))
    for name in (
        "adx_min", "pullback_atr_band", "rsi_dip_level",
        "pullback_volume_factor", "breakout_volume_factor",
        "stop_atr_buffer", "max_risk_atr", "t1_r", "t2_r",
        "adx_strong_min", "volume_strong_factor", "pullback_volume_strong_factor",
    ):
        _positive(f"swing.{name}", getattr(s, name))
    _ratio("swing.rs_top_pct", s.rs_top_pct)
    _ratio("swing.rs_strong_top_pct", s.rs_strong_top_pct)
    _ratio("swing.book_fraction", s.book_fraction * 100.0)
    if s.fast_ema_length >= s.slow_ema_length:
        raise ConfigError("swing.fast_ema_length must be < slow_ema_length.")
    if s.t2_r <= s.t1_r:
        raise ConfigError("swing.t2_r must be > t1_r.")
    if s.entry_trigger_mode != "close_confirmed_next_open":
        raise ConfigError("Only entry_trigger_mode='close_confirmed_next_open' is implemented.")

    p = cfg.positional
    for name in (
        "weekly_fast_ema_length", "weekly_slow_ema_length",
        "weekly_slope_lookback_weeks", "weekly_atr_period",
        "fast_ema_length", "slow_ema_length", "atr_period", "adx_period",
        "rsi_period", "pullback_lookback", "volume_avg_days",
        "breakout_lookback", "fallback_rs_lookback", "high_lookback",
        "stop_low_weeks", "trail_ema_weeks",
    ):
        _positive(f"positional.{name}", getattr(p, name))
    for name in (
        "pullback_atr_band", "breakout_volume_factor", "high_proximity_pct",
        "stop_atr_buffer", "max_risk_atr", "t1_r", "t2_r",
        "chandelier_atr_mult", "adx_strong_min",
        "volume_strong_factor", "pullback_atr_strong_band",
    ):
        _positive(f"positional.{name}", getattr(p, name))
    if len(p.rs_lookbacks) < 1:
        raise ConfigError("positional.rs_lookbacks must not be empty.")
    for lookback in p.rs_lookbacks:
        _positive("positional.rs_lookbacks[]", lookback)
    _ratio("positional.rs_top_pct", p.rs_top_pct)
    _ratio("positional.rs_strong_top_pct", p.rs_strong_top_pct)
    _ratio("positional.book_fraction", p.book_fraction * 100.0)
    if p.weekly_fast_ema_length >= p.weekly_slow_ema_length:
        raise ConfigError("positional.weekly_fast_ema_length must be < weekly_slow_ema_length.")
    if p.fast_ema_length >= p.slow_ema_length:
        raise ConfigError("positional.fast_ema_length must be < slow_ema_length.")
    if p.t2_r <= p.t1_r:
        raise ConfigError("positional.t2_r must be > t1_r.")
    if p.entry_trigger_mode != "close_confirmed_next_open":
        raise ConfigError("Only entry_trigger_mode='close_confirmed_next_open' is implemented.")

    c = cfg.confidence
    for name in (
        "trend_weight_each", "strength_weight_each", "setup_weight",
        "regime_weight", "plan_weight", "results_weight",
        "quality_weight_each", "data_universe_weight",
        "data_breadth_weight", "data_calendar_weight", "data_results_weight",
    ):
        _positive(f"confidence.{name}", getattr(c, name))

    b = cfg.backtest
    if not (0.0 < b.split_fraction < 1.0):
        raise ConfigError("backtest.split_fraction must be between 0 and 1.")
    _positive("backtest.fetch_chunk_size", b.fetch_chunk_size)
    if b.request_pause_seconds < 0:
        raise ConfigError("backtest.request_pause_seconds must be >= 0.")
    costs = b.costs
    for name in (
        "brokerage_pct", "stt_buy_pct", "stt_sell_pct", "exchange_fee_pct",
        "sebi_fee_pct", "stamp_duty_buy_pct", "gst_pct", "dp_charge_per_sell",
        "slippage_bps",
    ):
        value = getattr(costs, name)
        if value < 0:
            raise ConfigError(f"backtest.costs.{name} must be >= 0.")
    if costs.brokerage_flat < 0 or costs.brokerage_cap < 0:
        raise ConfigError("brokerage flat/cap must be >= 0.")
    if cfg.data.provider != "yfinance":
        raise ConfigError("Only data.provider='yfinance' is implemented.")
    if cfg.data.results_calendar not in {"unknown", "yfinance"}:
        raise ConfigError("data.results_calendar must be 'unknown' or 'yfinance'.")

    ctx = cfg.context
    _positive("context.provider_timeout_seconds", ctx.provider_timeout_seconds)
    _positive("context.provider_cache_ttl_seconds", ctx.provider_cache_ttl_seconds)
    _positive("context.response_cache_ttl_seconds", ctx.response_cache_ttl_seconds)
    _positive("context.classification_cache_ttl_seconds", ctx.classification_cache_ttl_seconds)
    if ctx.price_mismatch_tolerance_pct < 0:
        raise ConfigError("context.price_mismatch_tolerance_pct must be >= 0.")
    n = ctx.news
    for name in ("lookback_days", "max_items"):
        _positive(f"context.news.{name}", getattr(n, name))
    for name in ("severe_negative_action", "other_negative_action"):
        value = getattr(n, name)
        if value not in {"WAIT", "AVOID"}:
            raise ConfigError(f"context.news.{name} must be 'WAIT' or 'AVOID'.")
    if not n.severe_event_types:
        raise ConfigError("context.news.severe_event_types must not be empty.")
    ins = ctx.institutions
    for name in (
        "shareholding_quarters",
        "shareholding_decline_quarters",
        "delivery_avg_days",
        "bulk_deal_lookback_days",
    ):
        _positive(f"context.institutions.{name}", getattr(ins, name))
    if ins.shareholding_decline_quarters < 2:
        raise ConfigError("context.institutions.shareholding_decline_quarters must be >= 2.")
    for name in (
        "delivery_missing_policy",
        "shareholding_missing_policy",
        "partial_shareholding_policy",
        "deals_missing_policy",
        "fno_missing_policy",
        "flows_missing_policy",
    ):
        if getattr(ins, name) not in {"flag_only", "downgrade_wait"}:
            raise ConfigError(
                f"context.institutions.{name} must be 'flag_only' or 'downgrade_wait'."
            )
    soc = ctx.social
    for name in (
        "baseline_days",
        "min_baseline_samples",
        "euphoria_ema_length",
        "euphoria_atr_period",
        "euphoria_rsi_period",
    ):
        _positive(f"context.social.{name}", getattr(soc, name))
    for name in (
        "spike_ratio",
        "spike_zscore",
        "negative_buzz_ratio",
        "euphoria_atr_mult",
        "euphoria_rsi_level",
    ):
        _positive(f"context.social.{name}", getattr(soc, name))
    if soc.spike_mode not in {"ratio_or_zscore", "ratio_and_zscore"}:
        raise ConfigError("context.social.spike_mode must be 'ratio_or_zscore' or 'ratio_and_zscore'.")
    for name in ("trends_missing_policy", "reddit_missing_policy"):
        if getattr(soc, name) not in {"flag_only", "downgrade_wait"}:
            raise ConfigError(
                f"context.social.{name} must be 'flag_only' or 'downgrade_wait'."
            )


# ---------------------------------------------------------------------------
# Path resolution
# ---------------------------------------------------------------------------
def resolve_cache_path(cfg: SignalConfig) -> Path:
    override = os.environ.get("SIGNALS_CACHE_PATH", "").strip()
    raw = override or cfg.data.cache_path.strip()
    if not raw:
        return DEFAULT_DATA_DIR / "signals_cache.sqlite"
    p = Path(raw)
    return p if p.is_absolute() else (SERVICE_ROOT / p)


def resolve_universe_path(cfg: SignalConfig, value: str | None = None) -> Path:
    raw = (value or cfg.data.universe_csv).strip()
    if raw.lower() == cfg.backtest.universe_default.lower():
        raw = cfg.data.universe_csv.strip()
    p = Path(raw)
    if not p.is_absolute():
        p = PACKAGE_ROOT / p if not p.exists() else p
    return p


def resolve_precompute_snapshot_path(cfg: SignalConfig) -> Path:
    raw = cfg.data.precompute_snapshot.strip()
    if not raw:
        return DEFAULT_DATA_DIR / "precomputed_universe.json"
    p = Path(raw)
    return p if p.is_absolute() else (SERVICE_ROOT / p)


def resolve_reports_dir(cfg: SignalConfig) -> Path:
    return PACKAGE_ROOT / "reports"
