"""Downgrade-only context application and response payload construction.

Status ordering is strict: BUY > WAIT > AVOID. Context rules may leave the core
status unchanged or lower it, never upgrade or create a BUY.
"""

from __future__ import annotations

import math
from dataclasses import replace
from datetime import date
from typing import Any, Optional

from signals.config import SignalConfig
from signals.models import CoreSignal

from .models import (
    ContextApplication,
    ContextSnapshot,
    EuphoriaInputs,
    RuleTrigger,
    ShareholdingQuarter,
    SourceStatus,
)

STATUS_ORDER = {"AVOID": 0, "WAIT": 1, "BUY": 2}


def _dedupe(values: list[str]) -> tuple[str, ...]:
    return tuple(dict.fromkeys(v for v in values if v))


def _finite(value: Optional[float]) -> bool:
    return value is not None and isinstance(value, (int, float)) and math.isfinite(float(value))


def _lower_status(core_status: str, target: Optional[str]) -> str:
    if target is None:
        return core_status
    if core_status not in STATUS_ORDER or target not in STATUS_ORDER:
        return core_status
    return core_status if STATUS_ORDER[core_status] <= STATUS_ORDER[target] else target


def _euphoria_condition(
    euphoria: Optional[EuphoriaInputs],
    config: SignalConfig,
) -> tuple[bool, str]:
    if euphoria is None:
        return False, "Daily indicators unavailable."
    soc = config.context.social
    close = euphoria.close
    ema = euphoria.ema
    atr = euphoria.atr
    rsi = euphoria.rsi
    if not _finite(close):
        return False, "Close unavailable."
    ema_condition = (
        _finite(ema)
        and _finite(atr)
        and float(atr) > 0  # type: ignore[arg-type]
        and float(close) > float(ema) + float(soc.euphoria_atr_mult) * float(atr)  # type: ignore[arg-type]
    )
    rsi_condition = _finite(rsi) and float(rsi) > float(soc.euphoria_rsi_level)  # type: ignore[arg-type]
    parts: list[str] = []
    if _finite(ema) and _finite(atr):
        parts.append(
            f"close {float(close):,.2f} vs EMA+{soc.euphoria_atr_mult:g}×ATR "
            f"{float(ema) + float(soc.euphoria_atr_mult) * float(atr):,.2f}"
        )
    if _finite(rsi):
        parts.append(f"RSI {float(rsi):.1f} vs > {soc.euphoria_rsi_level:g}")
    triggered = bool(ema_condition or rsi_condition)
    return triggered, "; ".join(parts) if parts else "Daily indicators partially unavailable."


def _shareholding_sorted(data) -> list[ShareholdingQuarter]:
    by_quarter: dict[date, ShareholdingQuarter] = {}
    for q in data.shareholding:
        by_quarter[q.quarter_end] = q
    return [by_quarter[d] for d in sorted(by_quarter)]


def evaluate_rules(
    core: CoreSignal,
    snapshot: ContextSnapshot,
    config: SignalConfig,
    *,
    euphoria: Optional[EuphoriaInputs] = None,
) -> tuple[list[RuleTrigger], list[str]]:
    """Evaluate all context rules independently of the core status."""
    triggers: list[RuleTrigger] = []
    flags: list[str] = list(snapshot.flags)
    ctx = config.context
    if not (ctx.enabled and snapshot.enabled):
        return triggers, flags

    # ---------------- News / events ----------------
    news_cfg = ctx.news
    if news_cfg.enabled and snapshot.news_enabled:
        severe_types = {str(t).upper() for t in news_cfg.severe_event_types}
        for item in snapshot.news:
            event_type = str(item.event_type or "OTHER").upper()
            direction = str(item.direction or "NEUTRAL").upper()
            severity = str(item.severity or "LOW").upper()
            severe = (
                (direction == "NEGATIVE" and severity == "SEVERE")
                or (event_type in severe_types and direction != "POSITIVE")
            )
            if severe:
                flags.append("severe_negative_event")
                triggers.append(
                    RuleTrigger(
                        rule_id=f"news_severe_{event_type.lower()}",
                        action=news_cfg.severe_negative_action,
                        reason=(
                            f"Severe negative event ({event_type}): {item.item.title}"
                        ),
                        detail=item.summary,
                        source=item.item.source,
                    )
                )
            elif direction == "NEGATIVE" and severity in {"MEDIUM", "HIGH"}:
                flags.append("negative_news_event")
                triggers.append(
                    RuleTrigger(
                        rule_id=f"news_negative_{event_type.lower()}",
                        action=news_cfg.other_negative_action,
                        reason=f"Negative news ({event_type}): {item.item.title}",
                        detail=item.summary,
                        source=item.item.source,
                    )
                )
            elif direction == "NEGATIVE":
                flags.append("negative_news_low")

    # ---------------- Institutions ----------------
    ins_cfg = ctx.institutions
    if ins_cfg.enabled and snapshot.institutions_enabled:
        data = snapshot.institutions
        flags.extend(data.flags)

        if ins_cfg.shareholding_enabled and core.mode == "positional":
            quarters = _shareholding_sorted(data)
            valid = [q for q in quarters if q.institutional_total() is not None]
            needed = int(ins_cfg.shareholding_decline_quarters) + 1
            if len(valid) < needed:
                is_partial = bool(quarters)
                flag_name = "shareholding_partial" if is_partial else "shareholding_unavailable"
                flags.append(flag_name)
                policy = (
                    ins_cfg.partial_shareholding_policy
                    if is_partial
                    else ins_cfg.shareholding_missing_policy
                )
                if policy == "downgrade_wait":
                    triggers.append(
                        RuleTrigger(
                            rule_id="shareholding_missing",
                            action="WAIT",
                            reason=(
                                "Institutional shareholding history is incomplete "
                                "(need FII+DII+MF for at least "
                                f"{needed} quarters)."
                            ),
                            detail=f"{len(valid)} complete quarter(s) available.",
                            source="SHAREHOLDING",
                        )
                    )
            else:
                window = valid[-needed:]
                totals = [float(q.institutional_total()) for q in window]  # type: ignore[arg-type]
                declines = [totals[i] < totals[i - 1] for i in range(1, len(totals))]
                if all(declines[-int(ins_cfg.shareholding_decline_quarters) :]):
                    flags.append("institutional_holdings_declining")
                    first = window[-needed]
                    last = window[-1]
                    triggers.append(
                        RuleTrigger(
                            rule_id="institutional_holdings_declining",
                            action="WAIT",
                            reason=(
                                "Aggregate institutional holding (FII+DII+MF) fell for "
                                f"{int(ins_cfg.shareholding_decline_quarters)} consecutive "
                                "quarter-over-quarter changes."
                            ),
                            detail=(
                                f"{first.quarter_end.isoformat()}: {totals[-needed]:.2f}% -> "
                                f"{last.quarter_end.isoformat()}: {totals[-1]:.2f}%."
                            ),
                            source="SHAREHOLDING",
                        )
                    )

        if ins_cfg.delivery_enabled and core.mode == "swing" and core.setup == "B":
            avg_days = int(ins_cfg.delivery_avg_days)
            points = sorted(data.delivery, key=lambda p: p.date)
            complete = (
                len(points) >= avg_days + 1
                and all(p.pct is not None and _finite(p.pct) for p in points[-(avg_days + 1) :])
            )
            if not complete:
                flags.append("delivery_data_missing")
                if ins_cfg.delivery_missing_policy == "downgrade_wait":
                    triggers.append(
                        RuleTrigger(
                            rule_id="delivery_missing",
                            action="WAIT",
                            reason="No delivery data to confirm swing breakout (Setup B).",
                            detail=(
                                f"Need {avg_days + 1} completed sessions with delivery %; "
                                f"found {len(points)}."
                            ),
                            source="DELIVERY",
                        )
                    )
            else:
                latest = float(points[-1].pct)  # type: ignore[arg-type]
                prior = [float(p.pct) for p in points[-(avg_days + 1) : -1]]  # type: ignore[arg-type]
                avg = sum(prior) / len(prior)
                if latest <= avg:
                    flags.append("delivery_confirmation_failed")
                    triggers.append(
                        RuleTrigger(
                            rule_id="delivery_confirmation",
                            action="WAIT",
                            reason=(
                                "Delivery percentage is not above its 20-day average; "
                                "swing breakout (Setup B) is not confirmed."
                            ),
                            detail=(
                                f"Delivery {latest:.2f}% vs {avg_days}-day average "
                                f"{avg:.2f}% on {points[-1].date.isoformat()}."
                            ),
                            source="DELIVERY",
                        )
                    )

        if ins_cfg.bulk_block_deals_enabled:
            if data.deals:
                flags.append("bulk_block_deal_recent")
            else:
                flags.append("deals_data_missing")
                if ins_cfg.deals_missing_policy == "downgrade_wait":
                    triggers.append(
                        RuleTrigger(
                            rule_id="deals_missing",
                            action="WAIT",
                            reason="Bulk/block deal data unavailable.",
                            source="DEALS",
                        )
                    )
        if ins_cfg.fno_enabled and data.fno is None:
            flags.append("fno_data_missing")
            if ins_cfg.fno_missing_policy == "downgrade_wait":
                triggers.append(
                    RuleTrigger(
                        rule_id="fno_missing",
                        action="WAIT",
                        reason="F&O open-interest data unavailable.",
                        source="FNO",
                    )
                )
        if ins_cfg.flows_enabled and data.flows is None:
            flags.append("flows_data_missing")
            if ins_cfg.flows_missing_policy == "downgrade_wait":
                triggers.append(
                    RuleTrigger(
                        rule_id="flows_missing",
                        action="WAIT",
                        reason="Market FII/DII flow data unavailable.",
                        source="FLOWS",
                    )
                )

    # ---------------- Social / euphoria ----------------
    soc_cfg = ctx.social
    if soc_cfg.enabled and snapshot.social_enabled:
        data = snapshot.social
        flags.extend(data.flags)
        trend_missing = soc_cfg.trends_enabled and data.trends is None
        reddit_missing = soc_cfg.reddit_enabled and data.reddit is None
        if trend_missing:
            flags.append("trends_data_missing")
        if reddit_missing:
            flags.append("reddit_data_missing")
        if trend_missing and reddit_missing:
            flags.append("social_data_missing")
        spike = bool(
            (data.trends is not None and data.trends.spike)
            or (data.reddit is not None and data.reddit.spike)
        )
        if spike:
            flags.append("social_attention_spike")
        negative_buzz = bool(data.reddit is not None and data.reddit.negative_spike)
        if negative_buzz:
            flags.append("social_negative_buzz")
        euphoria_active, euphoria_detail = _euphoria_condition(euphoria, config)
        if spike and euphoria_active:
            flags.append("social_euphoria_spike")
            triggers.append(
                RuleTrigger(
                    rule_id="social_euphoria",
                    action="WAIT",
                    reason=(
                        "Social attention spike plus euphoric completed-daily "
                        "indicators (price extension or RSI > 75)."
                    ),
                    detail=euphoria_detail,
                    source="SOCIAL",
                )
            )

    return triggers, list(_dedupe(flags))


def apply_context(
    core: CoreSignal,
    snapshot: ContextSnapshot,
    config: SignalConfig,
    *,
    euphoria: Optional[EuphoriaInputs] = None,
) -> ContextApplication:
    """Apply downgrade-only context rules to an immutable core signal."""
    triggers, context_flags = evaluate_rules(core, snapshot, config, euphoria=euphoria)

    if any(t.action == "AVOID" for t in triggers):
        target: Optional[str] = "AVOID"
    elif any(t.action == "WAIT" for t in triggers):
        target = "WAIT"
    else:
        target = None
    final_status = _lower_status(core.status, target)
    downgraded = final_status != core.status

    extra_flags = list(context_flags)
    if downgraded:
        extra_flags.append(f"context_downgraded_{final_status.lower()}")
    # Context flags are included alongside core flags on the final signal.
    merged_flags = _dedupe([*core.flags, *extra_flags])

    downgrade_reason: Optional[str] = None
    summary = core.summary
    if downgraded:
        dominant_action = "AVOID" if final_status == "AVOID" else "WAIT"
        dominant = [t for t in triggers if t.action == dominant_action] or triggers
        downgrade_reason = dominant[0].reason if dominant else "Context rules lowered the core status."
        reasons = [t.reason for t in dominant[:2]]
        label = "Swing" if core.mode == "swing" else "Positional"
        summary = (
            f"{label} {final_status} — context downgraded core {core.status}: "
            + "; ".join(reasons)
        )[:340]

    final_plan = core.plan if final_status == "BUY" else None
    final_signal = replace(
        core,
        status=final_status,  # type: ignore[arg-type]
        plan=final_plan,
        flags=merged_flags,
        summary=summary,
    )
    return ContextApplication(
        core=core,
        signal=final_signal,
        core_status=core.status,
        final_status=final_status,
        downgraded=downgraded,
        triggers=tuple(triggers),
        flags=_dedupe(extra_flags),
        downgrade_reason=downgrade_reason,
    )


def _section_status(statuses: tuple[SourceStatus, ...], *, enabled: bool) -> str:
    if not enabled:
        return "DISABLED"
    if any(s.status == "OK" for s in statuses):
        return "OK"
    if statuses and all(s.status == "DISABLED" for s in statuses):
        return "DISABLED"
    if any(s.status == "ERROR" for s in statuses):
        return "ERROR"
    return "NO_DATA"


def _latest_date(candidates: list[Optional[date]]) -> Optional[date]:
    dates = [d for d in candidates if d is not None]
    return max(dates) if dates else None


def _delivery_summary(data, avg_days: int) -> tuple[Optional[float], Optional[float]]:
    points = sorted(data.delivery, key=lambda p: p.date)
    if not points or points[-1].pct is None:
        return None, None
    latest = float(points[-1].pct)
    prior = points[-(avg_days + 1) : -1] if len(points) >= avg_days + 1 else points[:-1]
    values = [float(p.pct) for p in prior if p.pct is not None and _finite(p.pct)]
    if not values:
        return latest, None
    return latest, sum(values) / len(values)


def context_to_dict(
    snapshot: ContextSnapshot,
    application: ContextApplication,
    config: SignalConfig,
    *,
    euphoria: Optional[EuphoriaInputs] = None,
) -> dict[str, Any]:
    """Build the serializable `context` response block."""
    ctx = config.context
    overall_enabled = bool(ctx.enabled and snapshot.enabled)
    news_enabled = bool(overall_enabled and ctx.news.enabled and snapshot.news_enabled)
    ins_enabled = bool(
        overall_enabled and ctx.institutions.enabled and snapshot.institutions_enabled
    )
    soc_enabled = bool(overall_enabled and ctx.social.enabled and snapshot.social_enabled)

    ins_data = snapshot.institutions
    shares = _shareholding_sorted(ins_data)
    latest_delivery, avg_delivery = _delivery_summary(
        ins_data, int(ctx.institutions.delivery_avg_days)
    )
    inst_as_of = _latest_date(
        [
            *(q.as_of or q.quarter_end for q in shares),
            *(p.date for p in ins_data.delivery[-1:]),
            *(d.date for d in ins_data.deals),
            ins_data.fno.as_of if ins_data.fno else None,
            ins_data.flows.as_of if ins_data.flows else None,
        ]
    )
    euphoria_active, euphoria_detail = _euphoria_condition(euphoria, config)
    social_spike = bool(
        (snapshot.social.trends is not None and snapshot.social.trends.spike)
        or (snapshot.social.reddit is not None and snapshot.social.reddit.spike)
    )

    return {
        "enabled": overall_enabled,
        "decision": application.decision_dict(),
        "flags": list(application.flags),
        "downgrade_reason": application.downgrade_reason,
        "rules": [t.to_dict() for t in application.triggers],
        "sources": [s.to_dict() for s in snapshot.all_sources()],
        "news": {
            "enabled": news_enabled,
            "status": _section_status(snapshot.news_sources, enabled=news_enabled),
            "items": [item.to_dict() for item in snapshot.news],
            "severe_count": sum(1 for item in snapshot.news if item.severe),
            "sources": [s.to_dict() for s in snapshot.news_sources],
        },
        "institutions": {
            "enabled": ins_enabled,
            "status": _section_status(ins_data.source_statuses, enabled=ins_enabled),
            "as_of": inst_as_of.isoformat() if inst_as_of else None,
            "shareholding_lag_days": ins_data.shareholding_lag_days,
            "shareholding": [q.to_dict() for q in shares],
            "delivery_latest_pct": latest_delivery,
            "delivery_avg_pct": avg_delivery,
            "deals": [d.to_dict() for d in ins_data.deals],
            "fno": ins_data.fno.to_dict() if ins_data.fno else None,
            "flows": ins_data.flows.to_dict() if ins_data.flows else None,
            "sources": [s.to_dict() for s in ins_data.source_statuses],
        },
        "social": {
            "enabled": soc_enabled,
            "status": _section_status(snapshot.social.source_statuses, enabled=soc_enabled),
            "spike": social_spike,
            "euphoria": euphoria_active,
            "euphoria_detail": euphoria_detail,
            "trends": snapshot.social.trends.to_dict() if snapshot.social.trends else None,
            "reddit": snapshot.social.reddit.to_dict() if snapshot.social.reddit else None,
            "sources": [s.to_dict() for s in snapshot.social.source_statuses],
        },
    }
