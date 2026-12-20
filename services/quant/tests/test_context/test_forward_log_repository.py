"""Forward-log repository, schema and runner tests (SQLite path + PG schema checks)."""

from __future__ import annotations

import json
from datetime import date, datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.db.repository import (
    _POSTGRES_SCHEMA_STATEMENTS,
    _SQLITE_SCHEMA_SQL,
    TradingRepository,
    _signal_snapshot_row,
)
from context.apply import apply_context
from context.forward_log import ForwardLogRunner, build_forward_record
from context.models import ContextSnapshot, InstitutionsData, SocialData, SourceStatus
from signals.config import load_config
from signals.models import ChecklistItem, CoreSignal, RegimeState


@pytest.fixture(scope="module")
def cfg():
    return load_config()


def _record(**overrides):
    base = {
        "snapshot_date": date(2026, 12, 18),
        "symbol": "TEST",
        "exchange": "NSE",
        "mode": "swing",
        "core_status": "BUY",
        "core_confidence": 88,
        "final_status": "BUY",
        "plan_json": {"entry": "100.00", "target_1": "105.00"},
        "regime_json": {"allow_new_buy": True, "breadth_pct": 62.0},
        "events_json": {"news": {"status": "OK"}},
        "institution_json": {"shareholding": []},
        "mention_counts_json": {"spike": False},
        "context_decision_json": {"decision": {"downgraded": False}},
        "context_veto": None,
        "flags_json": ["results_calendar_unknown"],
        "data_timestamp": "2026-12-18T15:30:00+05:30",
        "config_hash": "abc123",
        "created_at": datetime(2026, 12, 18, 16, 0, tzinfo=timezone.utc),
    }
    base.update(overrides)
    return base


def test_sqlite_forward_log_upsert_get_list(sqlite_repo: TradingRepository) -> None:
    inserted = sqlite_repo.upsert_signal_snapshot(_record())
    assert inserted["id"]
    assert inserted["snapshot_date"] == date(2026, 12, 18)
    assert inserted["plan_json"]["entry"] == "100.00"
    assert inserted["flags_json"] == ["results_calendar_unknown"]
    assert inserted["core_confidence"] == 88

    # Upsert same date+symbol+exchange+mode updates in place, keeps same row id.
    updated = sqlite_repo.upsert_signal_snapshot(
        _record(
            final_status="WAIT",
            context_veto="Severe negative event",
            plan_json={},
            flags_json=["context_downgraded_wait", "severe_negative_event"],
        )
    )
    assert updated["final_status"] == "WAIT"
    assert updated["plan_json"] == {}
    assert updated["context_veto"] == "Severe negative event"
    assert updated["flags_json"] == ["context_downgraded_wait", "severe_negative_event"]

    fetched = sqlite_repo.get_signal_snapshot(date(2026, 12, 18), "test", "swing", "nse")
    assert fetched is not None
    assert fetched["symbol"] == "TEST"
    assert fetched["final_status"] == "WAIT"

    # Different mode/exchange/date create distinct rows.
    sqlite_repo.upsert_signal_snapshot(_record(mode="positional", core_status="WAIT", final_status="WAIT"))
    sqlite_repo.upsert_signal_snapshot(_record(symbol="OTHER", exchange="BSE", final_status="AVOID"))
    sqlite_repo.upsert_signal_snapshot(_record(snapshot_date=date(2026, 12, 17)))
    rows = sqlite_repo.list_signal_snapshots(symbol="TEST", mode="swing")
    assert [r["snapshot_date"] for r in rows] == [date(2026, 12, 18), date(2026, 12, 17)]
    assert len(sqlite_repo.list_signal_snapshots(symbol="TEST")) == 3
    assert len(sqlite_repo.list_signal_snapshots()) == 4
    assert len(sqlite_repo.list_signal_snapshots(start_date=date(2026, 12, 18), limit=2)) == 2
    assert sqlite_repo.get_signal_snapshot(date(2026, 12, 18), "MISSING", "swing") is None


def test_sqlite_forward_log_validation(sqlite_repo: TradingRepository) -> None:
    with pytest.raises(ValueError):
        sqlite_repo.upsert_signal_snapshot(_record(symbol=""))
    with pytest.raises(ValueError):
        sqlite_repo.upsert_signal_snapshot(_record(mode="intraday"))
    with pytest.raises(ValueError):
        sqlite_repo.upsert_signal_snapshot(_record(exchange="NASDAQ"))
    with pytest.raises(ValueError):
        sqlite_repo.upsert_signal_snapshot(_record(core_status="HOLD"))
    with pytest.raises(ValueError):
        sqlite_repo.upsert_signal_snapshot(_record(core_confidence=150))


def test_schema_constants_and_migration_cover_signal_snapshots() -> None:
    assert "CREATE TABLE IF NOT EXISTS signal_snapshots" in _SQLITE_SCHEMA_SQL
    assert "UNIQUE (snapshot_date, symbol, exchange, mode)" in _SQLITE_SCHEMA_SQL
    pg_sql = "\n".join(_POSTGRES_SCHEMA_STATEMENTS)
    assert "CREATE TABLE IF NOT EXISTS signal_snapshots" in pg_sql
    assert "ALTER TABLE signal_snapshots ENABLE ROW LEVEL SECURITY" in _POSTGRES_SCHEMA_STATEMENTS
    assert "plan_json JSONB" in pg_sql
    assert "UNIQUE (snapshot_date, symbol, exchange, mode)" in pg_sql
    assert "idx_signal_snapshots_symbol" in pg_sql
    assert "idx_signal_snapshots_date" in pg_sql

    migration = Path(__file__).resolve().parents[4] / "supabase" / "migrations" / "005_signal_forward_log.sql"
    sql = migration.read_text(encoding="utf-8")
    for token in (
        "CREATE TABLE IF NOT EXISTS public.signal_snapshots",
        "snapshot_date DATE NOT NULL",
        "core_status TEXT NOT NULL",
        "core_confidence INTEGER NOT NULL",
        "final_status TEXT NOT NULL",
        "plan_json JSONB",
        "regime_json JSONB",
        "events_json JSONB",
        "institution_json JSONB",
        "mention_counts_json JSONB",
        "context_decision_json JSONB",
        "context_veto TEXT",
        "flags_json JSONB",
        "data_timestamp TEXT",
        "config_hash TEXT",
        "UNIQUE (snapshot_date, symbol, exchange, mode)",
        "ENABLE ROW LEVEL SECURITY",
        "CREATE TABLE IF NOT EXISTS public.signal_universe_snapshots",
        "as_of_session DATE PRIMARY KEY",
        "payload_json JSONB",
    ):
        assert token in sql
    assert "signal_universe_snapshots" in _SQLITE_SCHEMA_SQL
    assert any(
        "signal_universe_snapshots" in stmt and "ENABLE ROW LEVEL SECURITY" in stmt
        for stmt in _POSTGRES_SCHEMA_STATEMENTS
    )


def test_postgres_row_mapping_handles_native_json_and_dates() -> None:
    row = {
        "id": "x",
        "snapshot_date": date(2026, 12, 18),
        "symbol": "TEST",
        "exchange": "NSE",
        "mode": "swing",
        "core_status": "BUY",
        "core_confidence": 90,
        "final_status": "BUY",
        "plan_json": {"entry": "10"},
        "regime_json": {"allow_new_buy": True},
        "events_json": {},
        "institution_json": {},
        "mention_counts_json": {},
        "context_decision_json": {"decision": {}},
        "context_veto": None,
        "flags_json": ["a", "b"],
        "data_timestamp": "t",
        "config_hash": "h",
        "created_at": datetime(2026, 12, 18, 16, 0, tzinfo=timezone.utc),
    }
    mapped = _signal_snapshot_row(row)
    assert mapped["snapshot_date"] == date(2026, 12, 18)
    assert mapped["plan_json"] == {"entry": "10"}
    assert mapped["flags_json"] == ["a", "b"]
    assert mapped["created_at"].startswith("2026-12-18T16:00:00")
    # SQLite-style string JSON also maps.
    sqlite_row = dict(row)
    for key in (
        "plan_json",
        "regime_json",
        "events_json",
        "institution_json",
        "mention_counts_json",
        "context_decision_json",
        "flags_json",
    ):
        sqlite_row[key] = json.dumps(row[key])
    sqlite_row["snapshot_date"] = "2026-12-18"
    sqlite_row["created_at"] = "2026-12-18T16:00:00+00:00"
    mapped2 = _signal_snapshot_row(sqlite_row)
    assert mapped2["plan_json"] == row["plan_json"]
    assert mapped2["snapshot_date"] == date(2026, 12, 18)


class _FakeResponse:
    def __init__(self, payload):
        self.payload = payload
        self.flags = list(payload.get("flags") or [])

    def model_dump(self, mode="json"):
        return dict(self.payload)


class _FakeSignalService:
    def __init__(self, evaluation, fail_symbols=()):
        self.evaluation = evaluation
        self.fail_symbols = set(fail_symbols)
        self.calls = []

    def evaluate(self, symbol, mode="swing", exchange=None, refresh=False):
        self.calls.append((symbol, mode, refresh))
        if symbol in self.fail_symbols:
            raise RuntimeError("boom")
        payload = dict(self.evaluation.response.model_dump(mode="json"))
        payload["symbol"] = symbol.upper()
        payload["mode"] = mode
        response = _FakeResponse(payload)
        return SimpleNamespace(
            response=response,
            core_signal=self.evaluation.core_signal,
            application=self.evaluation.application,
            context_payload=self.evaluation.context_payload,
            snapshot_date=self.evaluation.snapshot_date,
            cache_hit=False,
        )


def _core_signal(cfg):
    regime = RegimeState(
        as_of=date(2026, 12, 18),
        allow_new_buy=True,
        nifty_close=25000.0,
        nifty_sma=24000.0,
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
    return CoreSignal(
        symbol="TEST",
        exchange="NSE",
        mode="swing",
        status="BUY",
        confidence=91,
        summary="Swing BUY summary.",
        checklist=(ChecklistItem("t", "trend", "Trend", True, "detail", True, 1.0),),
        regime=regime,
        plan=None,
        setup="B",
        flags=("results_calendar_unknown",),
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


def _evaluation(cfg):
    core = _core_signal(cfg)
    snap = ContextSnapshot(
        enabled=False,
        news_enabled=False,
        institutions_enabled=False,
        social_enabled=False,
        news_sources=(SourceStatus("Google News RSS", "DISABLED", "Disabled"),),
        institutions=InstitutionsData(),
        social=SocialData(),
    )
    app = apply_context(core, snap, cfg)
    payload = {
        "symbol": "TEST",
        "exchange": "NSE",
        "mode": "swing",
        "status": "BUY",
        "confidence": 91,
        "plan": {"entry": "100.00", "stop_loss": "96.00", "target_1": "106.00", "target_2": "112.00"},
        "regime": core.regime.to_dict(),
        "data_timestamp": core.data_timestamp,
        "flags": ["results_calendar_unknown"],
    }
    context_payload = {
        "enabled": False,
        "decision": app.decision_dict(),
        "rules": [],
        "flags": [],
        "downgrade_reason": None,
        "sources": [SourceStatus("Google News RSS", "DISABLED", "Disabled").to_dict()],
        "news": {"enabled": False, "status": "DISABLED", "items": [], "severe_count": 0, "sources": []},
        "institutions": {"enabled": False, "status": "DISABLED", "shareholding": [], "sources": []},
        "social": {"enabled": False, "status": "DISABLED", "sources": []},
    }
    return SimpleNamespace(
        response=_FakeResponse(payload),
        core_signal=core,
        application=app,
        context_payload=context_payload,
        snapshot_date=date(2026, 12, 18),
        cache_hit=False,
    )


def test_build_forward_record_and_runner_integration(cfg, sqlite_repo: TradingRepository) -> None:
    evaluation = _evaluation(cfg)
    record = build_forward_record(
        response=evaluation.response.model_dump(mode="json"),
        core=evaluation.core_signal,
        application=evaluation.application,
        context_payload=evaluation.context_payload,
        snapshot_date=evaluation.snapshot_date,
        config_hash="cfg-hash",
        flags=["results_calendar_unknown"],
    )
    assert record["core_status"] == "BUY"
    assert record["final_status"] == "BUY"
    assert record["plan_json"]["entry"] == "100.00"
    assert record["context_veto"] is None
    assert record["events_json"]["news"]["status"] == "DISABLED"

    fake = _FakeSignalService(evaluation, fail_symbols={"FAIL"})
    runner = ForwardLogRunner(fake, sqlite_repo, cfg, config_hash="cfg-hash", modes=("swing", "positional"))
    counts = runner.run(["TEST", "FAIL"], refresh=True)
    assert counts["symbols"] == 2
    assert counts["attempted"] == 4
    assert counts["written"] == 2
    assert counts["failed"] == 2
    assert fake.calls[0] == ("TEST", "swing", True)
    rows = sqlite_repo.list_signal_snapshots(symbol="TEST")
    assert len(rows) == 2  # one per mode; same fake evaluation but different mode key
    modes = {r["mode"] for r in rows}
    assert modes == {"swing", "positional"}
    assert rows[0]["plan_json"]["entry"] == "100.00"


def test_universe_snapshot_upsert_and_latest_fetch(cfg, sqlite_repo: TradingRepository) -> None:
    older = {"as_of_session": "2026-12-17", "universe_symbols": ["A"], "breadth_pct": 55.0}
    newer = {
        "as_of_session": "2026-12-18",
        "generated_at": "2026-12-18T16:00:00+05:30",
        "universe_symbols": ["A", "B"],
        "breadth_pct": 62.0,
    }
    assert sqlite_repo.upsert_universe_snapshot(older) == older
    assert sqlite_repo.upsert_universe_snapshot(newer) == newer
    assert sqlite_repo.get_latest_universe_snapshot() == newer  # newest as_of_session
    assert sqlite_repo.get_universe_snapshot(date(2026, 12, 17)) == older
    assert sqlite_repo.get_universe_snapshot("2026-12-18") == newer
    assert sqlite_repo.get_universe_snapshot(date(2026, 1, 1)) is None
    updated = {"as_of_session": "2026-12-18", "universe_symbols": ["A"], "breadth_pct": 41.0}
    sqlite_repo.upsert_universe_snapshot(updated)
    assert sqlite_repo.get_universe_snapshot("2026-12-18") == updated
    with pytest.raises(ValueError):
        sqlite_repo.upsert_universe_snapshot({"breadth_pct": 50.0})

    from context.snapshot_store import persist_snapshot_file

    path = Path(__file__).with_name("_tmp_universe_snapshot.json")
    try:
        import json as _json

        path.write_text(_json.dumps(older), encoding="utf-8")
        assert persist_snapshot_file(path, sqlite_repo) == older
        assert persist_snapshot_file(Path(__file__).with_name("missing.json"), sqlite_repo) is None
    finally:
        if path.exists():
            path.unlink()


def test_forward_log_runner_truncation_is_reported(cfg, sqlite_repo: TradingRepository) -> None:
    evaluation = _evaluation(cfg)
    fake = _FakeSignalService(evaluation)
    runner = ForwardLogRunner(fake, sqlite_repo, cfg, modes=("swing",))
    counts = runner.run([f"SYM{i}" for i in range(5)], max_symbols=2)
    assert counts["symbols"] == 2
    assert counts["truncated"] == 3
    assert counts["written"] == 2
    assert len(fake.calls) == 2
