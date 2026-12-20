"""Offline tests for the downgrade-only context transition matrix and rules."""

from __future__ import annotations

from dataclasses import replace
from datetime import date, datetime, timezone
from typing import Optional

import pytest

from context.apply import apply_context, context_to_dict, evaluate_rules
from context.models import (
    ClassifiedNewsItem,
    ContextSnapshot,
    DealRecord,
    DeliveryPoint,
    EuphoriaInputs,
    FnoSnapshot,
    FlowSnapshot,
    InstitutionsData,
    MentionMetrics,
    NewsItem,
    ShareholdingQuarter,
    SocialData,
    SourceStatus,
)
from signals.config import load_config
from signals.models import ChecklistItem, CoreSignal, RegimeState
from signals.trade_plan import trade_plan


@pytest.fixture(scope="module")
def cfg():
    return load_config()


def _plan(cfg):
    result = trade_plan(
        mode="swing",
        entry_ref=100.0,
        stop_raw=96.0,
        atr=2.0,
        avg_volume=500_000.0,
        resistance=None,
        capital=cfg.general.capital_inr,
        config=cfg,
        setup="A",
    )
    assert result.plan is not None
    return result.plan


def _core(cfg, status: str = "BUY", *, mode: str = "swing", setup: str = "A") -> CoreSignal:
    regime = RegimeState(
        as_of=date(2026, 12, 18),
        allow_new_buy=True,
        nifty_close=25_000.0,
        nifty_sma=24_000.0,
        nifty_ma_length=200,
        nifty_above_sma=True,
        breadth_pct=62.0,
        breadth_min_pct=40.0,
        breadth_available=True,
        breadth_coverage_pct=95.0,
        breadth_ma_length=50,
        flags=(),
        explanation="OK",
    )
    plan = _plan(cfg) if status == "BUY" else None
    if mode == "positional" and plan is not None:
        result = trade_plan(
            mode="positional",
            entry_ref=100.0,
            stop_raw=94.0,
            atr=2.0,
            avg_volume=500_000.0,
            resistance=None,
            capital=cfg.general.capital_inr,
            config=cfg,
            setup=setup,
        )
        plan = result.plan
    return CoreSignal(
        symbol="TEST",
        exchange="NSE",
        mode=mode,  # type: ignore[arg-type]
        status=status,  # type: ignore[arg-type]
        confidence=80 if status == "BUY" else 40,
        summary=f"Core {status} summary.",
        checklist=(
            ChecklistItem("t", "trend", "Trend", status == "BUY", "detail", True, 1.0),
        ),
        regime=regime,
        plan=plan,
        setup=setup,
        flags=("core_flag",),
        as_of_session=date(2026, 12, 18),
        data_timestamp="2026-12-18T15:30:00+05:30",
        weekly_completed_through=date(2026, 12, 18),
        last_close=100.0,
        trigger_level=99.0,
        stop_raw=96.0,
        resistance=None,
        atr_value=2.0,
        avg_volume=500_000.0,
    )


def _news_item(
    title: str,
    *,
    event_type: str = "OTHER",
    direction: str = "NEGATIVE",
    severity: str = "SEVERE",
    severe: bool = True,
) -> ClassifiedNewsItem:
    return ClassifiedNewsItem(
        item=NewsItem(
            title=title,
            url="https://example.com/news",
            published_at=datetime(2026, 12, 18, 10, 0, tzinfo=timezone.utc),
            source="GOOGLE_NEWS",
            raw_text=title,
        ),
        event_type=event_type,
        direction=direction,
        severity=severity,
        summary=title,
        classification="KEYWORD",
        severe=severe,
    )


def _snapshot(**overrides) -> ContextSnapshot:
    base = ContextSnapshot(
        enabled=False,
        news_enabled=False,
        institutions_enabled=False,
        social_enabled=False,
        news=(),
        news_sources=(SourceStatus("Google News RSS", "DISABLED", "Disabled"),),
        institutions=InstitutionsData(
            source_statuses=(SourceStatus("Shareholding", "DISABLED", "Disabled"),)
        ),
        social=SocialData(
            source_statuses=(SourceStatus("Reddit mentions", "DISABLED", "Disabled"),)
        ),
    )
    return replace(base, **overrides)


def _weeks(n: int) -> list[ShareholdingQuarter]:
    out = []
    base = [12.0, 13.0, 14.0, 15.0][:n]
    quarter_ends = (date(2025, 12, 31), date(2026, 3, 31), date(2026, 6, 30), date(2026, 9, 30))
    for idx, value in enumerate(base):
        q = quarter_ends[idx]
        out.append(
            ShareholdingQuarter(
                quarter_end=q,
                as_of=q,
                fii_pct=value,
                dii_pct=value,
                mf_pct=value,
                promoter_pct=50.0,
                source="TEST",
            )
        )
    return out


def test_severe_news_downgrades_buy_to_avoid_and_drops_plan(cfg) -> None:
    core = _core(cfg, "BUY")
    snap = _snapshot(
        enabled=True,
        news_enabled=True,
        news=(_news_item("SEBI bars promoter for accounting fraud", event_type="SEBI_ACTION"),),
        news_sources=(SourceStatus("Google News RSS", "OK", "1 item"),),
    )
    app = apply_context(core, snap, cfg)
    assert app.core_status == "BUY"
    assert app.final_status == "AVOID"
    assert app.downgraded is True
    assert app.signal.plan is None
    assert "context_downgraded_avoid" in app.signal.flags
    assert "severe_negative_event" in app.flags
    assert "context downgraded core BUY" in app.signal.summary
    assert app.downgrade_reason and "SEBI" in app.downgrade_reason
    assert app.signal.confidence == core.confidence  # confidence unchanged


def test_other_negative_news_downgrades_buy_to_wait(cfg) -> None:
    core = _core(cfg, "BUY")
    snap = _snapshot(
        enabled=True,
        news_enabled=True,
        news=(
            _news_item(
                "Company faces regulatory probe",
                event_type="REGULATORY_PROBE",
                direction="NEGATIVE",
                severity="HIGH",
                severe=False,
            ),
        ),
    )
    app = apply_context(core, snap, cfg)
    assert app.final_status == "WAIT"
    assert app.signal.plan is None
    assert "negative_news_event" in app.flags
    assert "context_downgraded_wait" in app.signal.flags


def test_low_negative_news_is_flag_only(cfg) -> None:
    core = _core(cfg, "BUY")
    snap = _snapshot(
        enabled=True,
        news_enabled=True,
        news=(
            _news_item(
                "Minor management note",
                event_type="MANAGEMENT_CHANGE",
                direction="NEGATIVE",
                severity="LOW",
                severe=False,
            ),
        ),
    )
    app = apply_context(core, snap, cfg)
    assert app.final_status == "BUY"
    assert app.signal.plan is not None
    assert "negative_news_low" in app.flags
    assert app.downgraded is False


@pytest.mark.parametrize("core_status", ["BUY", "WAIT", "AVOID"])
def test_no_trigger_never_upgrades(cfg, core_status) -> None:
    core = _core(cfg, core_status)
    app = apply_context(core, _snapshot(enabled=True), cfg)
    assert app.final_status == core_status
    assert app.downgraded is False
    if core_status == "BUY":
        assert app.signal.plan is not None
    else:
        assert app.signal.plan is None


@pytest.mark.parametrize("core_status,expected", [("BUY", "AVOID"), ("WAIT", "AVOID"), ("AVOID", "AVOID")])
def test_severe_event_transition_matrix(cfg, core_status, expected) -> None:
    core = _core(cfg, core_status)
    snap = _snapshot(
        enabled=True,
        news_enabled=True,
        news=(_news_item("Fraud found", event_type="FRAUD"),),
    )
    app = apply_context(core, snap, cfg)
    assert app.final_status == expected
    assert app.signal.plan is None


def test_multi_rule_conflict_prefers_avoid_and_lists_all_rules(cfg) -> None:
    core = _core(cfg, "BUY", mode="positional", setup="A")
    quarters = _weeks(4)
    declining = (
        replace(quarters[0], fii_pct=15.0, dii_pct=15.0, mf_pct=15.0),
        replace(quarters[1], fii_pct=14.0, dii_pct=14.0, mf_pct=14.0),
        replace(quarters[2], fii_pct=13.0, dii_pct=13.0, mf_pct=13.0),
        replace(quarters[3], fii_pct=12.0, dii_pct=12.0, mf_pct=12.0),
    )
    snap = _snapshot(
        enabled=True,
        news_enabled=True,
        institutions_enabled=True,
        news=(_news_item("Auditor resigns", event_type="AUDITOR_RESIGNATION"),),
        institutions=InstitutionsData(shareholding=declining),
    )
    app = apply_context(core, snap, cfg)
    assert app.final_status == "AVOID"
    rule_ids = {t.rule_id for t in app.triggers}
    assert "news_severe_auditor_resignation" in rule_ids
    assert "institutional_holdings_declining" in rule_ids
    decision = app.decision_dict()
    assert len(decision["rules"]) == 2
    assert len(decision["reasons"]) == 2


def test_positional_shareholding_two_quarter_decline_waits(cfg) -> None:
    core = _core(cfg, "BUY", mode="positional")
    declining = (
        replace(_weeks(3)[0], fii_pct=12.0, dii_pct=12.0, mf_pct=12.0),
        replace(_weeks(3)[1], fii_pct=11.0, dii_pct=11.0, mf_pct=11.0),
        replace(_weeks(3)[2], fii_pct=10.0, dii_pct=10.0, mf_pct=10.0),
    )
    snap = _snapshot(
        enabled=True,
        institutions_enabled=True,
        institutions=InstitutionsData(shareholding=declining),
    )
    app = apply_context(core, snap, cfg)
    assert app.final_status == "WAIT"
    assert any(t.rule_id == "institutional_holdings_declining" for t in app.triggers)
    assert "institutional_holdings_declining" in app.flags


def test_positional_shareholding_increase_no_downgrade(cfg) -> None:
    core = _core(cfg, "BUY", mode="positional")
    rising = (
        replace(_weeks(3)[0], fii_pct=10.0, dii_pct=10.0, mf_pct=10.0),
        replace(_weeks(3)[1], fii_pct=11.0, dii_pct=11.0, mf_pct=11.0),
        replace(_weeks(3)[2], fii_pct=12.0, dii_pct=12.0, mf_pct=12.0),
    )
    snap = _snapshot(
        enabled=True,
        institutions_enabled=True,
        institutions=InstitutionsData(shareholding=rising),
    )
    app = apply_context(core, snap, cfg)
    assert app.final_status == "BUY"
    assert app.signal.plan is not None


def test_positional_partial_quarters_flag_only_by_default(cfg) -> None:
    core = _core(cfg, "BUY", mode="positional")
    partial = (
        replace(_weeks(1)[0], fii_pct=10.0, dii_pct=10.0, mf_pct=10.0),
        ShareholdingQuarter(
            quarter_end=date(2026, 6, 30),
            as_of=date(2026, 6, 30),
            fii_pct=11.0,
            dii_pct=None,
            mf_pct=9.0,
            promoter_pct=50.0,
            source="TEST",
        ),
    )
    snap = _snapshot(
        enabled=True,
        institutions_enabled=True,
        institutions=InstitutionsData(shareholding=partial),
    )
    app = apply_context(core, snap, cfg)
    assert app.final_status == "BUY"
    assert "shareholding_partial" in app.flags


def test_partial_quarters_downgrade_when_configured(cfg) -> None:
    from dataclasses import replace as dc_replace

    strict = dc_replace(
        cfg,
        context=dc_replace(
            cfg.context,
            institutions=dc_replace(
                cfg.context.institutions, partial_shareholding_policy="downgrade_wait"
            ),
        ),
    )
    core = _core(strict, "BUY", mode="positional")
    snap = _snapshot(
        enabled=True,
        institutions_enabled=True,
        institutions=InstitutionsData(shareholding=_weeks(1)),
    )
    app = apply_context(core, snap, strict)
    assert app.final_status == "WAIT"
    assert any(t.rule_id == "shareholding_missing" for t in app.triggers)


def test_swing_setup_b_delivery_missing_downgrades_by_default(cfg) -> None:
    core = _core(cfg, "BUY", mode="swing", setup="B")
    snap = _snapshot(
        enabled=True,
        institutions_enabled=True,
        institutions=InstitutionsData(delivery=()),
    )
    app = apply_context(core, snap, cfg)
    assert app.final_status == "WAIT"
    assert "delivery_data_missing" in app.flags
    assert any(t.rule_id == "delivery_missing" for t in app.triggers)


def test_swing_setup_b_delivery_confirmation_passes_or_fails(cfg) -> None:
    core = _core(cfg, "BUY", mode="swing", setup="B")
    avg_days = cfg.context.institutions.delivery_avg_days
    base_day = date(2026, 11, 1)
    points = [
        DeliveryPoint(date=base_day.fromordinal(base_day.toordinal() + i), pct=40.0)
        for i in range(avg_days)
    ]
    above = _snapshot(
        enabled=True,
        institutions_enabled=True,
        institutions=InstitutionsData(
            delivery=(*points, DeliveryPoint(date=date(2027, 1, 1), pct=65.0))
        ),
    )
    app_above = apply_context(core, above, cfg)
    assert app_above.final_status == "BUY"
    assert app_above.signal.plan is not None

    below = _snapshot(
        enabled=True,
        institutions_enabled=True,
        institutions=InstitutionsData(
            delivery=(*points, DeliveryPoint(date=date(2027, 1, 1), pct=30.0))
        ),
    )
    app_below = apply_context(core, below, cfg)
    assert app_below.final_status == "WAIT"
    assert "delivery_confirmation_failed" in app_below.flags


def test_swing_setup_a_ignores_delivery_and_disabled_sources(cfg) -> None:
    core = _core(cfg, "BUY", mode="swing", setup="A")
    snap = _snapshot(
        enabled=True,
        institutions_enabled=True,
        institutions=InstitutionsData(
            delivery=(),
            deals=(DealRecord(date=date(2026, 12, 17), side="BUY"),),
            fno=FnoSnapshot(as_of=date(2026, 12, 18), pcr=1.1),
            flows=FlowSnapshot(as_of=date(2026, 12, 18), fii_net=100.0, dii_net=50.0),
        ),
    )
    app = apply_context(core, snap, cfg)
    assert app.final_status == "BUY"
    assert "bulk_block_deal_recent" in app.flags
    assert "delivery_data_missing" not in app.flags


def test_missing_institution_data_flag_only_no_downgrade(cfg) -> None:
    core = _core(cfg, "BUY", mode="swing", setup="A")
    snap = _snapshot(
        enabled=True,
        institutions_enabled=True,
        institutions=InstitutionsData(),
    )
    app = apply_context(core, snap, cfg)
    assert app.final_status == "BUY"
    assert "deals_data_missing" in app.flags
    assert "fno_data_missing" in app.flags
    assert "flows_data_missing" in app.flags


def test_missing_policy_downgrade_wait_is_honored(cfg) -> None:
    from dataclasses import replace as dc_replace

    strict = dc_replace(
        cfg,
        context=dc_replace(
            cfg.context,
            institutions=dc_replace(
                cfg.context.institutions,
                fno_missing_policy="downgrade_wait",
                flows_missing_policy="downgrade_wait",
                deals_missing_policy="downgrade_wait",
            ),
        ),
    )
    core = _core(strict, "BUY", mode="swing", setup="A")
    app = apply_context(core, _snapshot(enabled=True, institutions_enabled=True), strict)
    assert app.final_status == "WAIT"
    ids = {t.rule_id for t in app.triggers}
    assert {"deals_missing", "fno_missing", "flows_missing"} <= ids


def test_disabled_institutions_section_is_not_evaluated(cfg) -> None:
    core = _core(cfg, "BUY", mode="swing", setup="B")
    snap = _snapshot(enabled=True, institutions_enabled=False)
    app = apply_context(core, snap, cfg)
    assert app.final_status == "BUY"
    assert "delivery_data_missing" not in app.flags


def test_social_spike_plus_euphoria_downgrades_buy(cfg) -> None:
    core = _core(cfg, "BUY")
    spike = MentionMetrics(
        source="REDDIT",
        as_of=date(2026, 12, 18),
        latest_date=date(2026, 12, 18),
        latest_value=12,
        baseline_mean=2,
        spike_ratio=6.0,
        zscore=3.0,
        spike=True,
        samples=20,
    )
    snap = _snapshot(
        enabled=True,
        social_enabled=True,
        social=SocialData(reddit=spike),
    )
    euphoric = EuphoriaInputs(close=120.0, ema=100.0, atr=2.0, rsi=78.0)
    app = apply_context(core, snap, cfg, euphoria=euphoric)
    assert app.final_status == "WAIT"
    assert "social_attention_spike" in app.flags
    assert "social_euphoria_spike" in app.flags

    calm = EuphoriaInputs(close=102.0, ema=100.0, atr=2.0, rsi=55.0)
    app_calm = apply_context(core, snap, cfg, euphoria=calm)
    assert app_calm.final_status == "BUY"


def test_social_negative_buzz_is_warning_only(cfg) -> None:
    core = _core(cfg, "BUY")
    neg = MentionMetrics(
        source="REDDIT",
        as_of=date(2026, 12, 18),
        latest_date=date(2026, 12, 18),
        latest_value=10,
        baseline_mean=2,
        spike_ratio=5.0,
        zscore=2.5,
        spike=True,
        samples=20,
        negative_score=-0.8,
        negative_spike=True,
    )
    snap = _snapshot(enabled=True, social_enabled=True, social=SocialData(reddit=neg))
    calm = EuphoriaInputs(close=101.0, ema=100.0, atr=2.0, rsi=50.0)
    app = apply_context(core, snap, cfg, euphoria=calm)
    assert app.final_status == "BUY"
    assert "social_negative_buzz" in app.flags


def test_social_missing_data_never_downgrades(cfg) -> None:
    core = _core(cfg, "BUY")
    snap = _snapshot(enabled=True, social_enabled=True, social=SocialData())
    app = apply_context(core, snap, cfg, euphoria=EuphoriaInputs(close=120, ema=100, atr=2, rsi=80))
    assert app.final_status == "BUY"
    assert "social_data_missing" in app.flags
    assert "trends_data_missing" in app.flags
    assert "reddit_data_missing" in app.flags


def test_context_disabled_returns_no_triggers_and_explicit_sources(cfg) -> None:
    core = _core(cfg, "BUY")
    snap = _snapshot(
        enabled=False,
        news_sources=(SourceStatus("Google News RSS", "DISABLED", "Context disabled"),),
    )
    triggers, flags = evaluate_rules(core, snap, cfg)
    assert triggers == []
    assert flags == []
    payload = context_to_dict(snap, apply_context(core, snap, cfg), cfg)
    assert payload["enabled"] is False
    assert payload["news"]["status"] == "DISABLED"
    assert payload["institutions"]["status"] == "DISABLED"
    assert payload["social"]["status"] == "DISABLED"
    assert all(s["status"] == "DISABLED" for s in payload["sources"])


def test_context_payload_includes_links_and_no_data_details(cfg) -> None:
    core = _core(cfg, "BUY")
    snap = _snapshot(
        enabled=True,
        news_enabled=True,
        news=(_news_item("Fraud found", event_type="FRAUD"),),
        news_sources=(SourceStatus("Google News RSS", "OK", "1 item", url="https://example.com/news"),),
        institutions=InstitutionsData(
            source_statuses=(
                SourceStatus("Shareholding", "OK", "latest 2026-09-30"),
                SourceStatus("Delivery percentage", "NO_DATA", "No data (provider error)"),
            ),
            shareholding=_weeks(2),
            shareholding_lag_days=45,
        ),
    )
    app = apply_context(core, snap, cfg)
    payload = context_to_dict(snap, app, cfg)
    assert payload["decision"]["downgraded"] is True
    assert payload["decision"]["final_status"] == "AVOID"
    assert payload["downgrade_reason"]
    assert payload["news"]["severe_count"] == 1
    assert payload["news"]["items"][0]["url"].startswith("https://")
    assert payload["institutions"]["shareholding_lag_days"] == 45
    detail = {s["name"]: s for s in payload["institutions"]["sources"]}
    assert detail["Delivery percentage"]["status"] == "NO_DATA"
    assert "No data" in detail["Delivery percentage"]["detail"]
    assert payload["social"]["sources"][0]["status"] == "DISABLED"
