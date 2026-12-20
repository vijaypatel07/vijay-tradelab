"""Offline tests for ContextService snapshot cache, refresh and disabled mode."""

from __future__ import annotations

from dataclasses import replace
from datetime import date, datetime, timezone

import pytest

from context.forward_log import _load_symbols, _build_parser
from context.models import (
    ClassifiedNewsItem,
    DeliveryPoint,
    InstitutionsData,
    MentionMetrics,
    NewsItem,
    SocialData,
    SourceStatus,
)
from context.service import ContextService
from signals.config import load_config
from signals.models import ChecklistItem, CoreSignal, RegimeState
from signals.universe import UniverseError

COMPLETED = date(2026, 12, 18)
NOW = datetime(2026, 12, 18, 16, 0, tzinfo=timezone.utc)


@pytest.fixture(scope="module")
def cfg():
    return load_config()


class _FakeNews:
    def __init__(self):
        self.calls = 0

    def fetch(self, symbol, exchange, company_name, *, refresh=False):
        self.calls += 1
        item = ClassifiedNewsItem(
            item=NewsItem(
                title="Company faces probe",
                url="https://example.com/news",
                published_at=NOW,
                source="GOOGLE_NEWS",
                raw_text="probe",
            ),
            event_type="REGULATORY_PROBE",
            direction="NEGATIVE",
            severity="HIGH",
            summary="Probe.",
            classification="KEYWORD",
            severe=False,
        )
        return [item], [SourceStatus("Google News RSS", "OK", "1 item")], ["llm_unavailable"]


class _FakeInstitutions:
    def __init__(self):
        self.calls = 0

    def fetch(self, symbol, exchange, *, as_of, refresh=False):
        self.calls += 1
        return InstitutionsData(
            delivery=(DeliveryPoint(date=COMPLETED, pct=52.0),),
            source_statuses=(
                SourceStatus("Delivery percentage", "OK", "1 session"),
                SourceStatus("F&O open interest / PCR", "NO_DATA", "No data"),
            ),
            shareholding_lag_days=45,
            flags=("institution_flag",),
        )


class _FakeSocial:
    def __init__(self):
        self.calls = 0

    def fetch(self, symbol, exchange, company_name, *, completed_session, refresh=False):
        self.calls += 1
        return SocialData(
            trends=MentionMetrics(
                source="GOOGLE_TRENDS",
                as_of=COMPLETED,
                latest_date=COMPLETED,
                latest_value=80.0,
                baseline_mean=20.0,
                spike_ratio=4.0,
                spike=True,
                samples=30,
                cadence_limited=True,
            ),
            source_statuses=(
                SourceStatus("Google Trends interest", "OK", "spike"),
                SourceStatus("Reddit mentions", "DISABLED", "Disabled in config."),
            ),
            flags=("trends_cadence_limited",),
        )


def _service(cfg):
    news = _FakeNews()
    inst = _FakeInstitutions()
    social = _FakeSocial()
    service = ContextService(
        cfg,
        news_fetcher=news,  # type: ignore[arg-type]
        institutions_service=inst,  # type: ignore[arg-type]
        social_service=social,  # type: ignore[arg-type]
        now_fn=lambda: NOW,
    )
    return service, news, inst, social


def test_context_service_builds_snapshot_and_caches(cfg) -> None:
    service, news, inst, social = _service(cfg)
    snapshot = service.build_snapshot("TEST", "NSE", "Test Ltd", completed_session=COMPLETED)
    assert snapshot.enabled is True
    assert len(snapshot.news) == 1
    assert snapshot.institutions.delivery[0].pct == 52.0
    assert snapshot.social.trends is not None and snapshot.social.trends.spike is True
    flags = set(snapshot.flags)
    assert {"llm_unavailable", "institution_flag", "trends_cadence_limited"} <= flags
    assert news.calls == 1 and inst.calls == 1 and social.calls == 1

    cached = service.build_snapshot("TEST", "NSE", "Test Ltd", completed_session=COMPLETED)
    assert cached is snapshot
    assert news.calls == 1 and inst.calls == 1 and social.calls == 1

    fresh = service.build_snapshot(
        "TEST", "NSE", "Test Ltd", completed_session=COMPLETED, refresh=True
    )
    assert fresh is not snapshot
    assert news.calls == 2 and inst.calls == 2 and social.calls == 2

    service.clear_cache()
    again = service.build_snapshot("TEST", "NSE", "Test Ltd", completed_session=COMPLETED)
    assert again is not fresh
    assert news.calls == 3 and inst.calls == 3 and social.calls == 3


def test_context_service_disabled_returns_explicit_statuses_without_fetching(cfg) -> None:
    disabled_cfg = replace(cfg, context=replace(cfg.context, enabled=False))
    news = _FakeNews()
    inst = _FakeInstitutions()
    social = _FakeSocial()
    service = ContextService(
        disabled_cfg,
        news_fetcher=news,  # type: ignore[arg-type]
        institutions_service=inst,  # type: ignore[arg-type]
        social_service=social,  # type: ignore[arg-type]
        now_fn=lambda: NOW,
    )
    snapshot = service.build_snapshot("TEST", "NSE", "Test Ltd", completed_session=COMPLETED)
    assert snapshot.enabled is False
    assert news.calls == 0 and inst.calls == 0 and social.calls == 0
    assert snapshot.news_sources and all(s.status == "DISABLED" for s in snapshot.news_sources)
    assert snapshot.institutions.source_statuses
    assert all(s.status == "DISABLED" for s in snapshot.institutions.source_statuses)
    assert snapshot.social.source_statuses
    assert all(s.status == "DISABLED" for s in snapshot.social.source_statuses)
    assert snapshot.flags == ()


def test_context_service_apply_and_payload_flow(cfg) -> None:
    service, _news, _inst, _social = _service(cfg)
    core = CoreSignal(
        symbol="TEST",
        exchange="NSE",
        mode="swing",
        status="BUY",
        confidence=90,
        summary="Core BUY",
        checklist=(ChecklistItem("t", "trend", "Trend", True, "ok", True, 1.0),),
        regime=RegimeState(
            as_of=COMPLETED,
            allow_new_buy=True,
            nifty_close=25000.0,
            nifty_sma=24000.0,
            nifty_ma_length=200,
            nifty_above_sma=True,
            breadth_pct=60.0,
            breadth_min_pct=40.0,
            breadth_available=True,
            breadth_coverage_pct=90.0,
            breadth_ma_length=50,
            explanation="ok",
        ),
        plan=None,
        setup="B",
        flags=(),
        as_of_session=COMPLETED,
        data_timestamp="2026-12-18T15:30:00+05:30",
        weekly_completed_through=COMPLETED,
        last_close=100.0,
        trigger_level=99.0,
        stop_raw=96.0,
        resistance=None,
        atr_value=2.0,
        avg_volume=500_000.0,
    )
    snapshot = service.build_snapshot("TEST", "NSE", "Test Ltd", completed_session=COMPLETED)
    app = service.apply(core, snapshot)
    assert app.core_status == "BUY"
    assert app.final_status == "WAIT"  # regulatory probe is HIGH negative -> WAIT
    payload = service.payload(snapshot, app)
    assert payload["enabled"] is True
    assert payload["decision"]["final_status"] == "WAIT"
    assert payload["news"]["items"][0]["url"] == "https://example.com/news"
    assert any(s["status"] == "NO_DATA" for s in payload["institutions"]["sources"])
    assert any(s["status"] == "DISABLED" for s in payload["social"]["sources"])


def test_forward_log_cli_symbol_loading_and_parser(cfg) -> None:
    parser = _build_parser()
    args = parser.parse_args(["--mode", "positional", "--max-symbols", "5"])
    assert args.mode == "positional"
    assert args.max_symbols == 5
    assert args.universe == "nifty500"
    assert _load_symbols("nifty500", "aaa, BBB ,aaa", cfg) == ["AAA", "BBB"]
    with pytest.raises(UniverseError):
        _load_symbols("does_not_exist.csv", None, cfg)
