"""Quantitative research, NSE charge model, risk engine, backtester, and scanner."""

from app.quant.backtester import (
    STRATEGY_REGISTRY,
    UNIVERSE_CAVEAT,
    evaluate_strategy_signal,
    run_backtest,
)
from app.quant.charges import (
    apply_slippage,
    calculate_order_charges,
    statutory_charges_total,
)
from app.quant.indicators import (
    compute_atr,
    compute_ema,
    compute_indicators,
    compute_macd,
    compute_relative_volume,
    compute_rsi,
    compute_sma,
)
from app.quant.metrics import compute_performance_metrics
from app.quant.risk import (
    calculate_position_size,
    compute_trade_risk_metrics,
    detect_consecutive_losses,
    evaluate_pretrade_risk,
)
from app.quant.scanner import scan_universe

__all__ = [
    "STRATEGY_REGISTRY",
    "UNIVERSE_CAVEAT",
    "apply_slippage",
    "calculate_order_charges",
    "calculate_position_size",
    "compute_atr",
    "compute_ema",
    "compute_indicators",
    "compute_macd",
    "compute_performance_metrics",
    "compute_relative_volume",
    "compute_rsi",
    "compute_sma",
    "compute_trade_risk_metrics",
    "detect_consecutive_losses",
    "evaluate_pretrade_risk",
    "evaluate_strategy_signal",
    "run_backtest",
    "scan_universe",
    "statutory_charges_total",
]
