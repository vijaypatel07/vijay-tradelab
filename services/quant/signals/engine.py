"""Strategy evaluation dispatch."""

from __future__ import annotations

from .config import SignalConfig
from .models import CoreSignal, EvaluationContext
from .prepared import PreparedSymbol
from .strategies.positional import evaluate_positional
from .strategies.swing import evaluate_swing


def evaluate_position(
    prep: PreparedSymbol,
    pos: int,
    context: EvaluationContext,
    config: SignalConfig,
) -> CoreSignal:
    if prep.mode == "swing":
        return evaluate_swing(prep, pos, context, config)
    if prep.mode == "positional":
        return evaluate_positional(prep, pos, context, config)
    raise ValueError(f"Unknown mode: {prep.mode!r}")


def evaluate_latest(
    prep: PreparedSymbol,
    context: EvaluationContext,
    config: SignalConfig,
) -> CoreSignal:
    if len(prep.d.close) == 0:
        raise ValueError(f"No daily bars prepared for {prep.symbol}.")
    return evaluate_position(prep, len(prep.d.close) - 1, context, config)
