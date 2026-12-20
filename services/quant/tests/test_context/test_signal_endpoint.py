"""Endpoint contract tests for /api/v1/signal/{symbol} and /api/signal/{symbol}."""

from __future__ import annotations

import sys
import uuid
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_signal_service import (  # noqa: E402
    FakeContextService,
    FakeProvider,
    _frames_for,
    _make_service,
    _write_report,
    _write_snapshot,
)

import signals_test_helpers as helpers  # noqa: E402

from app.core.config import Settings  # noqa: E402
from app.main import create_app  # noqa: E402
from app.schemas.signal import DISCLAIMER, SignalResponse  # noqa: E402
from context.models import (  # noqa: E402
    ClassifiedNewsItem,
    ContextSnapshot,
    InstitutionsData,
    NewsItem,
    SocialData,
    SourceStatus,
)
from signals.calendar import IST  # noqa: E402
from signals.config import load_config  # noqa: E402
from signals.data import DataUnavailableError  # noqa: E402

USER_ID = "77777777-7777-4777-8777-777777777777"
HEADERS = {"X-Dev-User-Id": USER_ID}


@pytest.fixture(scope="module")
def cfg():
    return load_config()


def _app_for(
    cfg,
    dev_settings,
    sqlite_repo,
    fake_market_service,
    frame,
    tmp_path,
    *,
    snapshot_path: Path | None = None,
    reports_dir: Path | None = None,
    context=None,
    provider=None,
    known=None,
    settings=None,
):
    snapshot = snapshot_path if snapshot_path is not None else _write_snapshot(tmp_path, frame.index[-1].date())
    service, _provider = _make_service(
        cfg,
        dev_settings,
        sqlite_repo,
        frame,
        provider=provider,
        context=context,
        snapshot_path=snapshot,
        reports_dir=reports_dir,
        known=known,
    )
    return create_app(
        settings=settings or dev_settings,
        repo=sqlite_repo,
        market_service=fake_market_service,
        signal_service=service,
    )


def test_signal_endpoint_buy_plan_stats_and_disclaimer(
    cfg, dev_settings, sqlite_repo, fake_market_service, tmp_path
) -> None:
    frame = helpers.swing_breakout_frame(seed=3)
    reports = tmp_path / "reports"
    _write_report(reports, "swing", sample=263)
    app = _app_for(
        cfg, dev_settings, sqlite_repo, fake_market_service, frame, tmp_path, reports_dir=reports
    )
    with TestClient(app) as client:
        resp = client.get("/api/v1/signal/TEST?mode=swing", headers=HEADERS)
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["symbol"] == "TEST"
        assert body["exchange"] == "NSE"
        assert body["mode"] == "swing"
        assert body["status"] == "BUY"
        assert body["confidence"] == 94
        assert body["disclaimer"] == DISCLAIMER == "Personal use, not investment advice"
        assert body["confidence_note"]
        assert body["plan"] is not None
        assert Decimal(str(body["plan"]["entry"])) == Decimal("198.60")
        assert Decimal(str(body["plan"]["stop_loss"])) == Decimal("194.05")
        assert Decimal(str(body["plan"]["target_1"])) == Decimal("205.45")
        assert Decimal(str(body["plan"]["target_2"])) == Decimal("212.25")
        assert body["plan"]["entry_type"] == "NEXT_OPEN_REFERENCE"
        assert body["backtest_stats"]["sample_size"] == 263
        assert body["backtest_stats"]["in_sample"]["sample_size"] == 184
        assert body["backtest_stats"]["out_of_sample"]["sample_size"] == 78
        assert body["backtest_stats"]["period"]["split_date"] == "2023-09-01"
        assert isinstance(body["reasons_passed"], list)
        assert isinstance(body["reasons_failed"], list)
        assert all(
            {"key", "category", "label", "passed", "detail", "mandatory", "weight"}
            <= set(item.keys())
            for item in body["reasons_passed"] + body["reasons_failed"]
        )
        assert body["regime"]["allow_new_buy"] is True
        assert body["price_basis"] == "adjusted"
        assert body["reference_close"] > 0
        assert body["data_source"] == "TEST_FIXTURE"
        assert body["context"]["enabled"] is False
        assert body["context"]["decision"]["core_status"] == "BUY"
        assert body["context"]["news"]["status"] == "DISABLED"
        assert "results_calendar_unknown" in body["flags"]

        # Forward log row persisted by the request.
        rows = sqlite_repo.list_signal_snapshots(symbol="TEST")
        assert len(rows) == 1
        assert rows[0]["final_status"] == "BUY"

        # Alias route exists and returns the same canonical payload.
        alias = client.get("/api/signal/TEST?mode=swing", headers=HEADERS)
        assert alias.status_code == 200, alias.text
        assert alias.json()["status"] == "BUY"
        assert alias.json()["plan"] is not None


def test_signal_endpoint_wait_and_avoid_plan_null(
    cfg, dev_settings, sqlite_repo, fake_market_service, tmp_path
) -> None:
    frame = helpers.swing_breakout_frame(seed=3)
    snap_wait = _write_snapshot(tmp_path, frame.index[-1].date(), breadth_pct=5.0)
    app = _app_for(
        cfg, dev_settings, sqlite_repo, fake_market_service, frame, tmp_path, snapshot_path=snap_wait
    )
    with TestClient(app) as client:
        wait = client.get("/api/v1/signal/TEST?mode=swing", headers=HEADERS)
        assert wait.status_code == 200
        body = wait.json()
        assert body["status"] == "WAIT"
        assert body["plan"] is None
        assert "plan" in body and body["plan"] is None

    down = helpers.base_uptrend(seed=2, n=420, drift=-0.002, noise=0.004)
    snap_avoid = _write_snapshot(tmp_path, down.index[-1].date())
    app2 = _app_for(
        cfg, dev_settings, sqlite_repo, fake_market_service, down, tmp_path, snapshot_path=snap_avoid
    )
    with TestClient(app2) as client:
        avoid = client.get("/api/signal/TEST?mode=swing", headers=HEADERS)
        assert avoid.status_code == 200
        body2 = avoid.json()
        assert body2["status"] == "AVOID"
        assert body2["plan"] is None


def test_signal_endpoint_context_downgrade_returns_no_plan(
    cfg, dev_settings, sqlite_repo, fake_market_service, tmp_path
) -> None:
    frame = helpers.swing_breakout_frame(seed=3)
    last_date = frame.index[-1].date()
    now = datetime.combine(last_date, time(16, 0), tzinfo=IST)
    news = ClassifiedNewsItem(
        item=NewsItem(
            title="SEBI bars promoter for accounting fraud",
            url="https://example.com/news",
            published_at=now.astimezone(timezone.utc),
            source="GOOGLE_NEWS",
            raw_text="SEBI bars promoter for accounting fraud",
        ),
        event_type="SEBI_ACTION",
        direction="NEGATIVE",
        severity="SEVERE",
        summary="SEBI bars promoter.",
        classification="KEYWORD",
        severe=True,
    )
    snapshot = ContextSnapshot(
        enabled=True,
        news_enabled=True,
        institutions_enabled=False,
        social_enabled=False,
        news=(news,),
        news_sources=(SourceStatus("Google News RSS", "OK", "1 item", url="https://example.com/news"),),
        institutions=InstitutionsData(),
        social=SocialData(),
    )
    context = FakeContextService(cfg, snapshot=snapshot)
    app = _app_for(
        cfg, dev_settings, sqlite_repo, fake_market_service, frame, tmp_path, context=context
    )
    with TestClient(app) as client:
        resp = client.get("/api/v1/signal/TEST?mode=swing", headers=HEADERS)
        assert resp.status_code == 200
        body = resp.json()
        assert body["status"] == "AVOID"
        assert body["plan"] is None
        assert body["context"]["enabled"] is True
        assert body["context"]["decision"]["core_status"] == "BUY"
        assert body["context"]["decision"]["final_status"] == "AVOID"
        assert body["context"]["decision"]["downgraded"] is True
        assert body["context"]["decision"]["downgrade_reason"]
        assert body["context"]["news"]["items"][0]["url"] == "https://example.com/news"
        assert "context_downgraded_avoid" in body["flags"]


def test_signal_endpoint_validation_index_symbol_and_provider_errors(
    cfg, dev_settings, sqlite_repo, fake_market_service, tmp_path
) -> None:
    frame = helpers.swing_breakout_frame(seed=3)
    app = _app_for(cfg, dev_settings, sqlite_repo, fake_market_service, frame, tmp_path)
    with TestClient(app) as client:
        invalid_mode = client.get("/api/v1/signal/TEST?mode=intraday", headers=HEADERS)
        assert invalid_mode.status_code == 422

        invalid_exchange = client.get("/api/v1/signal/TEST?exchange=NASDAQ", headers=HEADERS)
        assert invalid_exchange.status_code == 422

        unknown = client.get("/api/v1/signal/NOSUCH?mode=swing", headers=HEADERS)
        assert unknown.status_code == 400
        assert unknown.json()["code"] == "SYMBOL_NOT_FOUND"
        assert "NOSUCH" in unknown.json()["detail"]

        index_resp = client.get("/api/v1/signal/%5ENSEI?mode=swing", headers=HEADERS)
        assert index_resp.status_code == 400
        assert index_resp.json()["code"] == "INDEX_NOT_SUPPORTED"

        index_alias = client.get("/api/signal/NIFTY_FIN_SERVICE?mode=swing", headers=HEADERS)
        assert index_alias.status_code == 400
        assert index_alias.json()["code"] == "INDEX_NOT_SUPPORTED"

    failing = FakeProvider(
        {}, error_map={"TEST.NS": DataUnavailableError("network down", ticker="TEST.NS")}
    )
    app_fail = _app_for(
        cfg, dev_settings, sqlite_repo, fake_market_service, frame, tmp_path, provider=failing
    )
    with TestClient(app_fail) as client:
        unavailable = client.get("/api/v1/signal/TEST?mode=swing", headers=HEADERS)
        assert unavailable.status_code == 503
        assert unavailable.json()["code"] == "MARKET_DATA_UNAVAILABLE"


def test_signal_endpoint_requires_authentication(
    cfg, dev_settings, sqlite_repo, fake_market_service, tmp_path
) -> None:
    frame = helpers.swing_breakout_frame(seed=3)
    auth_settings = Settings(
        app_env="development",
        database_url="",
        supabase_url="",
        supabase_jwt_secret="",
        allow_local_dev_store=False,
        local_sqlite_path=str(tmp_path / "auth.db"),
        _env_file=None,
    )
    app = _app_for(
        cfg, auth_settings, sqlite_repo, fake_market_service, frame, tmp_path, settings=auth_settings
    )
    with TestClient(app) as client:
        resp = client.get("/api/v1/signal/TEST?mode=swing")
        assert resp.status_code == 401
        alias = client.get("/api/signal/TEST?mode=swing")
        assert alias.status_code == 401


def test_signal_endpoint_rate_limit(
    cfg, dev_settings, sqlite_repo, fake_market_service, tmp_path
) -> None:
    frame = helpers.swing_breakout_frame(seed=3)
    app = _app_for(cfg, dev_settings, sqlite_repo, fake_market_service, frame, tmp_path)
    user_id = "88888888-8888-4888-8888-888888888888"
    headers = {"X-Dev-User-Id": user_id}
    with TestClient(app) as client:
        statuses = [
            client.get("/api/v1/signal/TEST?mode=swing", headers=headers).status_code
            for _ in range(31)
        ]
    assert statuses[:30] == [200] * 30
    assert statuses[30] == 429


def test_signal_schema_rejects_plan_for_non_buy_status() -> None:
    from app.schemas.signal import (
        ContextDecision,
        ContextInstitutionsSection,
        ContextNewsSection,
        ContextSocialSection,
        SignalContext,
        SignalRegime,
        SignalTradePlan,
    )

    context = SignalContext(
        enabled=False,
        decision=ContextDecision(core_status="WAIT", final_status="WAIT"),
        news=ContextNewsSection(enabled=False, status="DISABLED"),
        institutions=ContextInstitutionsSection(enabled=False, status="DISABLED"),
        social=ContextSocialSection(enabled=False, status="DISABLED"),
    )
    base = dict(
        symbol="TEST",
        exchange="NSE",
        company_name="Test Ltd",
        mode="swing",
        status="WAIT",
        confidence=40,
        confidence_note="Rule confidence deterministic.",
        summary="WAIT summary",
        regime=SignalRegime(
            allow_new_buy=False,
            nifty_ma_length=200,
            breadth_min_pct=40.0,
            breadth_available=False,
            breadth_ma_length=50,
        ),
        context=context,
    )
    # Valid WAIT without plan.
    SignalResponse(**base)
    plan = SignalTradePlan(
        mode="swing",
        entry=Decimal("100"),
        stop_loss=Decimal("95"),
        target_1=Decimal("107"),
        target_2=Decimal("115"),
        quantity=10,
        risk_per_share=Decimal("5"),
        risk_amount=Decimal("50"),
        position_value=Decimal("1000"),
        reward_risk_t1=Decimal("1.5"),
        reward_risk_t2=Decimal("3"),
        capital=Decimal("500000"),
        tick_size=Decimal("0.05"),
        atr=Decimal("2"),
        binding_cap="RISK",
    )
    with pytest.raises(ValidationError):
        SignalResponse(**base, plan=plan)
    with pytest.raises(ValidationError):
        SignalResponse(**{**base, "status": "AVOID"}, plan=plan)
