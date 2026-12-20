"""Deterministic, display-only rule confidence (weighted checklist score)."""

from __future__ import annotations

import math
from typing import Mapping, Sequence

from .config import SignalConfig
from .models import ChecklistItem


def _passed_weight(items: Sequence[ChecklistItem]) -> tuple[float, float]:
    passed = sum(float(i.weight) for i in items if i.passed)
    total = sum(float(i.weight) for i in items)
    return passed, total


def compute_confidence(
    *,
    trend_checks: Sequence[ChecklistItem],
    strength_checks: Sequence[ChecklistItem],
    setup_variants: Mapping[str, Sequence[ChecklistItem]],
    chosen_setup: str | None,
    regime_passed: bool,
    plan_valid: bool,
    results_enabled: bool,
    results_score: float,
    quality_checks: Sequence[ChecklistItem],
    data_checks: Sequence[ChecklistItem],
    config: SignalConfig,
) -> int:
    """Weighted pass fraction with a fixed denominator per mode.

    - trend/strength/quality/data items contribute their configured weights.
    - Setup A and B are each normalised to the single ``setup_weight``; the
      chosen variant's pass ratio is used (0 if no variant is chosen).
    - Regime, plan and (when enabled) results each have fixed category weights.
    - Missing/unknown inputs are constructed by strategies as failed items, so
      they contribute zero.
    """
    c = config.confidence
    trend_pass, trend_total = _passed_weight(trend_checks)
    strength_pass, strength_total = _passed_weight(strength_checks)
    quality_pass, quality_total = _passed_weight(quality_checks)
    data_pass, data_total = _passed_weight(data_checks)

    setup_ratio = 0.0
    if chosen_setup and chosen_setup in setup_variants:
        variant = setup_variants[chosen_setup]
        v_pass, v_total = _passed_weight(variant)
        setup_ratio = (v_pass / v_total) if v_total > 0 else 0.0
        setup_ratio = max(0.0, min(1.0, setup_ratio))

    numerator = trend_pass + strength_pass + quality_pass + data_pass
    denominator = trend_total + strength_total + quality_total + data_total
    numerator += setup_ratio * float(c.setup_weight)
    denominator += float(c.setup_weight)
    numerator += float(c.regime_weight) if regime_passed else 0.0
    denominator += float(c.regime_weight)
    numerator += float(c.plan_weight) if plan_valid else 0.0
    denominator += float(c.plan_weight)
    if results_enabled:
        numerator += max(0.0, min(1.0, float(results_score))) * float(c.results_weight)
        denominator += float(c.results_weight)
    if denominator <= 0:
        return 0
    score = int(math.floor(100.0 * numerator / denominator + 0.5))
    return max(0, min(100, score))
