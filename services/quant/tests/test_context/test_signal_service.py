"""Offline tests for the live SignalService (no network, injected data/context)."""

from __future__ import annotations

import json
import sys
from datetime import date, datetime, time, timezone
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from typing import Optional

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "test_signals"))

import signals_test_helpers as helpers  # noqa: E402

from app.db.repository import TradingRepository  # noqa: E402
from app.market_data.providers import MarketDataUnavailableError  # noqa: E402
from app.schemas.common import Exchange  # noqa: E402
from app.schemas.signal import DISCLAIMER  # noqa: E402
from app.services.signal_service import (  # noqa: E402
    IndexNotSupportedError,
    InvalidSymbolError,
    SignalService,
)
from context.apply import apply_context, context_to_dict  # noqa: E402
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
from signals.data import (  # noqa: E402
    BarCache,
    DataUnavailableError,
    UnknownEarningsCalendar,
)


@pytest.fixture(scope="module")
def cfg():
    return load_config()


class FakeProvider:
    provider_id = "TEST_FIXTURE"

    def __init__(self, frames: dict[str, pd.DataFrame], error_map: Optional[dict[str, Exception]] = None):
        self.frames = frames
        self.error_map = error_map or {}
        self.calls: list[str] = []

    def get_daily(self, ticker: str, start: date, end: date) -> pd.DataFrame:
        self.calls.append(ticker)
        if ticker in self.error_map:
            raise self.error_map[ticker]
        frame = self.frames.get(ticker)
        if frame is None:
            raise DataUnavailableError(f"No data for {ticker}", ticker=ticker)
        mask = (frame.index >= pd.Timestamp(start)) & (frame.index <= pd.Timestamp(end))
        return frame.loc[mask].copy()


def _nifty_frame(dates) -> pd.DataFrame:
    values = np.asarray(helpers.nifty_for(pd.DatetimeIndex(dates)), dtype=float)
    open_ = np.r_[values[0], values[:-1]]
    high = np.maximum(open_, values) * 1.003
    low = np.minimum(open_, values) * 0.997
    frame = pd.DataFrame(
        {"open": open_, "high": high, "low": low, "close": values, "volume": 500_000_000.0},
        index=pd.DatetimeIndex(dates),
    )
    frame.index.name = "date"
    return frame


def _frames_for(frame: pd.DataFrame, ticker: str = "TEST.NS") -> dict[str, pd.DataFrame]:
    return {ticker: frame, "^NSEI": _nifty_frame(frame.index)}


class FakeContextService:
    def __init__(self, config, snapshot: Optional[ContextSnapshot] = None):
        self.config = config
        self.snapshot = snapshot
        self.calls: list[tuple] = []
        self.clear_calls = 0

    def clear_cache(self) -> None:
        self.clear_calls += 1

    def _disabled_snapshot(self) -> ContextSnapshot:
        detail = "Context layer disabled in config."
        return ContextSnapshot(
            enabled=False,
            news_enabled=False,
            institutions_enabled=False,
            social_enabled=False,
            news=(),
            news_sources=(
                SourceStatus("Google News RSS", "DISABLED", detail),
                SourceStatus("NSE corporate announcements", "DISABLED", detail),
                SourceStatus("BSE corporate announcements", "DISABLED", detail),
            ),
            institutions=InstitutionsData(
                source_statuses=(
                    SourceStatus("Shareholding (FII/DII/MF & promoter pledge)", "DISABLED", detail),
                    SourceStatus("Delivery percentage", "DISABLED", detail),
                    SourceStatus("Bulk/block deals", "DISABLED", detail),
                    SourceStatus("F&O open interest / PCR", "DISABLED", detail),
                    SourceStatus("Market FII/DII flows", "DISABLED", detail),
                )
            ),
            social=SocialData(
                source_statuses=(
                    SourceStatus("Google Trends interest", "DISABLED", detail),
                    SourceStatus("Reddit mentions", "DISABLED", detail),
                )
            ),
            flags=(),
        )

    def build_snapshot(self, symbol, exchange, company_name, *, completed_session, refresh=False):
        self.calls.append((symbol, exchange, completed_session, refresh))
        return self.snapshot or self._disabled_snapshot()

    def apply(self, core, snapshot, *, euphoria=None):
        return apply_context(core, snapshot, self.config, euphoria=euphoria)

    def payload(self, snapshot, application, *, euphoria=None):
        return context_to_dict(snapshot, application, self.config, euphoria=euphoria)


def _write_snapshot(
    tmp_path: Path,
    as_of: date,
    *,
    symbols=("TEST",),
    swing=None,
    pos=None,
    excess=None,
    breadth_pct: float = 62.0,
    breadth_available: bool = True,
) -> Path:
    payload = {
        "generated_at": datetime(2025, 1, 1, tzinfo=timezone.utc).isoformat(),
        "as_of_session": as_of.isoformat(),
        "universe_path": "assets/nifty500.csv",
        "universe_size": len(symbols),
        "symbols_loaded": len(symbols),
        "universe_symbols": list(symbols),
        "breadth_pct": breadth_pct,
        "breadth_coverage_pct": 90.0,
        "breadth_available": breadth_available,
        "min_breadth_pct": 40.0,
        "min_coverage_pct": 60.0,
        "swing_rs_pct": swing if swing is not None else {s: 88.0 for s in symbols},
        "positional_rs_pct": pos if pos is not None else {s: 88.0 for s in symbols},
        "excess_6m": excess if excess is not None else {s: 0.15 for s in symbols},
        "flags": [],
    }
    path = tmp_path / "snapshot.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def _write_report(reports_dir: Path, mode: str = "swing", sample: int = 263) -> Path:
    reports_dir.mkdir(parents=True, exist_ok=True)

    def block(sample_size: int, avg_r: float, pf: Optional[float]) -> dict:
        return {
            "sample_size": sample_size,
            "trade_count": sample_size,
            "win_rate_pct": 45.5,
            "avg_r": avg_r,
            "expectancy_r": avg_r,
            "profit_factor": pf,
            "max_drawdown_r": 8.5,
            "total_r": avg_r * sample_size,
            "total_net_pnl": -5000.0,
            "avg_holding_days": 7.5,
            "top5_profit_share_pct": 120.0 if avg_r > 0 else None,
        }

    payload = {
        "mode": mode,
        "start": "2016-01-01",
        "end": "2026-12-18",
        "split_date": "2023-09-01",
        "split_fraction": 0.70,
        "config_hash": "hash123",
        "generated_at": "2026-12-20T08:00:00+05:30",
        "caveats": ["Survivorship bias warning."],
        "warnings": ["Adjusted prices are retroactively adjusted."],
        "metadata": {"sample_size_all": sample},
        "metrics": {
            "all": block(sample, 0.25 if mode == "positional" else -0.16, 1.75 if mode == "positional" else 0.69),
            "in_sample": block(int(sample * 0.7), 0.3, 1.9),
            "out_of_sample": block(int(sample * 0.3), 0.1, 1.1),
        },
    }
    path = reports_dir / f"backtest_{mode}_latest.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def _make_service(
    cfg,
    dev_settings,
    repo,
    frame: pd.DataFrame,
    *,
    provider: Optional[FakeProvider] = None,
    context: Optional[FakeContextService] = None,
    reports_dir: Optional[Path] = None,
    snapshot_path: Optional[Path] = None,
    now: Optional[datetime] = None,
    known: Optional[set[str]] = None,
    market_service=None,
    persist: bool = True,
    frames: Optional[dict[str, pd.DataFrame]] = None,
):
    if provider is None:
        provider = FakeProvider(frames or _frames_for(frame))
    if now is None:
        now = datetime.combine(frame.index[-1].date(), time(16, 0), tzinfo=IST)
    if context is None:
        context = FakeContextService(cfg)
    service = SignalService(
        dev_settings,
        config=cfg,
        repo=repo,
        market_service=market_service,
        data_provider=provider,
        cache=BarCache(None),
        context_service=context,
        earnings_calendar=UnknownEarningsCalendar(),
        now_fn=lambda: now,
        calendar_for=lambda _exchange: helpers.clean_calendar(),
        snapshot_path=snapshot_path,
        reports_dir=reports_dir,
        known_nse_symbols=known if known is not None else {"TEST"},
        persist_forward_log=persist,
    )
    return service, provider


def test_swing_buy_response_plan_stats_forward_log_and_cache(
    cfg, dev_settings, sqlite_repo: TradingRepository, tmp_path: Path
) -> None:
    frame = helpers.swing_breakout_frame(seed=3)
    last_date = frame.index[-1].date()
    snapshot = _write_snapshot(tmp_path, last_date)
    reports = tmp_path / "reports"
    _write_report(reports, "swing", sample=263)
    service, provider = _make_service(
        cfg,
        dev_settings,
        sqlite_repo,
        frame,
        snapshot_path=snapshot,
        reports_dir=reports,
    )

    evaluation = service.evaluate("TEST", "swing")
    response = evaluation.response
    assert response.symbol == "TEST"
    assert response.exchange == Exchange.NSE
    assert response.mode == "swing"
    assert response.status == "BUY"
    assert response.confidence == 94
    assert "deterministic" in response.confidence_note.lower()
    assert response.confidence_note == evaluation.core_signal.confidence_note
    assert response.setup == "B"
    assert response.plan is not None
    assert response.plan.entry == Decimal("198.60")
    assert response.plan.stop_loss == Decimal("194.05")
    assert response.plan.target_1 == Decimal("205.45")
    assert response.plan.target_2 == Decimal("212.25")
    assert response.plan.quantity >= 1
    assert response.plan.entry_type == "NEXT_OPEN_REFERENCE"
    assert response.plan.risk_per_share > 0
    assert response.reference_close == pytest.approx(198.58637072238747)
    assert response.price_basis == "adjusted"
    assert response.data_source == "TEST_FIXTURE"
    assert response.weekly_completed_through is not None
    assert response.data_timestamp.endswith("+05:30")
    assert response.disclaimer == DISCLAIMER
    assert "results_calendar_unknown" in response.flags
    assert "price_scale_mismatch" not in response.flags
    passed = {item.key for item in response.reasons_passed}
    failed = {item.key for item in response.reasons_failed}
    assert {"setup_b_breakout", "setup_b_volume", "regime_gate", "plan_valid"} <= passed
    assert "data_results_known" in failed
    assert all(item.mandatory for item in response.reasons_passed if item.category == "setup")
    assert response.regime.allow_new_buy is True
    assert response.regime.breadth_pct == 62.0
    assert response.regime.nifty_close is not None
    # Backtest stats mapped with sample size + IS/OOS.
    stats = response.backtest_stats
    assert stats is not None
    assert stats.sample_size == 263
    assert stats.period.start == "2016-01-01"
    assert stats.period.split_date == "2023-09-01"
    assert stats.all.avg_r == -0.16
    assert stats.in_sample.sample_size == 184
    assert stats.out_of_sample.sample_size == 78
    assert stats.caveats[0] == "Survivorship bias warning."
    assert "Adjusted prices are retroactively adjusted." in stats.caveats
    # Context disabled yields explicit DISABLED statuses, no downgrade.
    assert response.context.enabled is False
    assert response.context.decision.core_status == "BUY"
    assert response.context.decision.final_status == "BUY"
    assert response.context.decision.downgraded is False
    assert response.context.news.status == "DISABLED"
    assert response.context.institutions.status == "DISABLED"
    assert response.context.social.status == "DISABLED"
    assert all(s.status == "DISABLED" for s in response.context.sources)

    # Forward-log row written by the API request path.
    row = sqlite_repo.get_signal_snapshot(last_date, "TEST", "swing")
    assert row is not None
    assert row["core_status"] == "BUY"
    assert row["final_status"] == "BUY"
    assert row["core_confidence"] == 94
    assert row["plan_json"]["entry"] == "198.60"
    assert row["data_timestamp"] == response.data_timestamp
    assert row["config_hash"]
    assert "results_calendar_unknown" in row["flags_json"]

    # Second request hits the in-memory response cache; no provider calls.
    calls_after_first = len(provider.calls)
    second = service.evaluate("TEST", "swing")
    assert second.cache_hit is True
    assert len(provider.calls) == calls_after_first
    assert second.response.status == "BUY"
    assert len(sqlite_repo.list_signal_snapshots(symbol="TEST")) == 1

    # refresh=True bypasses caches and refetches; upsert keeps one row.
    refreshed = service.evaluate("TEST", "swing", refresh=True)
    assert refreshed.cache_hit is False
    assert len(provider.calls) > calls_after_first
    assert len(sqlite_repo.list_signal_snapshots(symbol="TEST")) == 1


def test_positional_buy_and_missing_backtest_report(
    cfg, dev_settings, sqlite_repo: TradingRepository, tmp_path: Path
) -> None:
    frame = helpers.positional_breakout_frame(seed=1)
    last_date = frame.index[-1].date()
    snapshot = _write_snapshot(tmp_path, last_date)
    service, _provider = _make_service(
        cfg,
        dev_settings,
        sqlite_repo,
        frame,
        snapshot_path=snapshot,
        reports_dir=tmp_path / "no_reports",
    )
    response = service.evaluate("TEST", "positional").response
    assert response.status == "BUY"
    assert response.mode == "positional"
    assert response.confidence == 96
    assert response.plan is not None
    assert response.plan.mode == "positional"
    assert response.plan.target_1 == Decimal("244.05")
    assert response.plan.target_2 == Decimal("261.75")
    assert response.backtest_stats is None


def test_wait_and_avoid_responses_never_include_plan_levels(
    cfg, dev_settings, sqlite_repo: TradingRepository, tmp_path: Path
) -> None:
    # Regime veto -> WAIT, no plan/levels.
    frame = helpers.swing_breakout_frame(seed=3)
    snapshot = _write_snapshot(tmp_path, frame.index[-1].date(), breadth_pct=10.0)
    service, _ = _make_service(
        cfg, dev_settings, sqlite_repo, frame, snapshot_path=snapshot
    )
    wait = service.evaluate("TEST", "swing").response
    assert wait.status == "WAIT"
    assert wait.plan is None
    assert "regime_gate" in {item.key for item in wait.reasons_failed}
    wait_json = wait.model_dump(mode="json")
    assert wait_json["plan"] is None
    text = json.dumps(wait_json)
    assert "target_1" not in text
    assert "stop_loss" not in text
    assert "risk_per_share" not in text

    # Broken primary trend -> AVOID, no plan/levels.
    down = helpers.base_uptrend(seed=2, n=420, drift=-0.002, noise=0.004)
    snap_down = _write_snapshot(tmp_path, down.index[-1].date())
    service_down, _ = _make_service(
        cfg, dev_settings, sqlite_repo, down, snapshot_path=snap_down
    )
    avoid = service_down.evaluate("TEST", "swing").response
    assert avoid.status == "AVOID"
    assert avoid.plan is None
    assert "AVOID" in avoid.summary
    avoid_text = json.dumps(avoid.model_dump(mode="json"))
    assert "target_1" not in avoid_text
    assert "stop_loss" not in avoid_text


def test_context_severe_event_downgrades_buy_to_avoid_end_to_end(
    cfg, dev_settings, sqlite_repo: TradingRepository, tmp_path: Path
) -> None:
    frame = helpers.swing_breakout_frame(seed=3)
    last_date = frame.index[-1].date()
    snapshot = _write_snapshot(tmp_path, last_date)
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
    context_snapshot = ContextSnapshot(
        enabled=True,
        news_enabled=True,
        institutions_enabled=False,
        social_enabled=False,
        news=(news,),
        news_sources=(SourceStatus("Google News RSS", "OK", "1 item", url="https://example.com/news"),),
        institutions=InstitutionsData(),
        social=SocialData(),
    )
    context = FakeContextService(cfg, snapshot=context_snapshot)
    service, _ = _make_service(
        cfg,
        dev_settings,
        sqlite_repo,
        frame,
        context=context,
        snapshot_path=snapshot,
    )
    response = service.evaluate("TEST", "swing").response
    assert response.status == "AVOID"
    assert response.plan is None
    assert response.context.enabled is True
    assert response.context.decision.core_status == "BUY"
    assert response.context.decision.final_status == "AVOID"
    assert response.context.decision.downgraded is True
    assert response.context.decision.downgrade_reason
    assert "SEBI" in response.context.decision.downgrade_reason
    assert response.context.news.status == "OK"
    assert response.context.news.severe_count == 1
    assert response.context.news.items[0].url == "https://example.com/news"
    assert "context_downgraded_avoid" in response.flags
    assert "severe_negative_event" in response.flags
    assert "downgraded" in response.summary

    row = sqlite_repo.get_signal_snapshot(last_date, "TEST", "swing")
    assert row is not None
    assert row["core_status"] == "BUY"
    assert row["final_status"] == "AVOID"
    assert row["plan_json"] == {}
    assert row["context_veto"] and "SEBI" in row["context_veto"]
    assert row["context_decision_json"]["decision"]["downgraded"] is True


def test_missing_and_stale_snapshot_use_nifty_relative_fallback(
    cfg, dev_settings, sqlite_repo: TradingRepository, tmp_path: Path
) -> None:
    frame = helpers.swing_breakout_frame(seed=3)
    last_date = frame.index[-1].date()
    service, _ = _make_service(
        cfg,
        dev_settings,
        sqlite_repo,
        frame,
        snapshot_path=tmp_path / "missing_snapshot.json",
        persist=False,
    )
    missing = service.evaluate("TEST", "swing").response
    assert "universe_missing" in missing.flags
    assert "universe_fallback" in missing.flags
    assert missing.regime.breadth_available is False
    assert "breadth_unavailable" in missing.flags
    assert missing.status == "BUY"

    stale_path = _write_snapshot(tmp_path, last_date - pd.Timedelta(days=5).to_pytimedelta())
    service_stale, _ = _make_service(
        cfg,
        dev_settings,
        sqlite_repo,
        frame,
        snapshot_path=stale_path,
        persist=False,
    )
    stale = service_stale.evaluate("TEST", "swing").response
    assert "precompute_stale" in stale.flags
    assert "universe_fallback" in stale.flags
    assert stale.regime.breadth_available is False
    assert stale.status == "BUY"


def test_insufficient_history_returns_wait_with_flags(
    cfg, dev_settings, sqlite_repo: TradingRepository, tmp_path: Path
) -> None:
    frame = helpers.base_uptrend(seed=1, n=30, start="2024-01-01")
    snapshot = _write_snapshot(tmp_path, frame.index[-1].date())
    service, _ = _make_service(
        cfg, dev_settings, sqlite_repo, frame, snapshot_path=snapshot
    )
    response = service.evaluate("TEST", "swing").response
    assert response.status == "WAIT"
    assert response.plan is None
    assert "insufficient_history" in response.flags
    assert response.reasons_failed


def test_symbol_resolution_nse_dual_listed_bse_only_and_errors(
    cfg, dev_settings, sqlite_repo: TradingRepository, tmp_path: Path
) -> None:
    frame = helpers.swing_breakout_frame(seed=3)
    last_date = frame.index[-1].date()
    snapshot = _write_snapshot(tmp_path, last_date)

    # NSE request.
    service, provider = _make_service(
        cfg, dev_settings, sqlite_repo, frame, snapshot_path=snapshot, persist=False
    )
    nse = service.evaluate("TEST", "swing").response
    assert nse.exchange == Exchange.NSE
    assert "TEST.NS" in provider.calls

    # Dual-listed BSE request canonicalizes to NSE .NS.
    provider.calls.clear()
    dual = service.evaluate("TEST", "swing", exchange=Exchange.BSE, refresh=True).response
    assert dual.exchange == Exchange.NSE
    assert "TEST.NS" in provider.calls
    assert "bse_only_data" not in dual.flags

    # BSE-only symbol uses .BO and is flagged.
    frames = _frames_for(frame, ticker="ONLYBSE.BO")
    bse_service, bse_provider = _make_service(
        cfg,
        dev_settings,
        sqlite_repo,
        frame,
        frames=frames,
        snapshot_path=snapshot,
        persist=False,
    )
    bse = bse_service.evaluate("ONLYBSE", "swing", exchange="BSE").response
    assert bse.exchange == Exchange.BSE
    assert bse.symbol == "ONLYBSE"
    assert "ONLYBSE.BO" in bse_provider.calls
    assert "bse_only_data" in bse.flags
    assert "universe_fallback" in bse.flags

    # Unknown NSE symbol -> typed 400 error, no data fetch.
    provider.calls.clear()
    with pytest.raises(InvalidSymbolError) as exc:
        service.evaluate("NOSUCH", "swing")
    assert exc.value.code == "SYMBOL_NOT_FOUND"
    assert exc.value.status_code == 400
    assert provider.calls == []

    # Indices are rejected.
    for index_symbol in ("^NSEI", "NIFTY_FIN_SERVICE", "SENSEX"):
        with pytest.raises(IndexNotSupportedError) as exc2:
            service.evaluate(index_symbol, "swing")
        assert exc2.value.code == "INDEX_NOT_SUPPORTED"
        assert exc2.value.status_code == 400

    # Invalid mode.
    with pytest.raises(Exception) as exc3:
        service.evaluate("TEST", "intraday")
    assert getattr(exc3.value, "code", "") == "INVALID_MODE"
    assert getattr(exc3.value, "status_code", 0) == 422


def test_market_data_provider_failure_maps_to_unavailable(
    cfg, dev_settings, sqlite_repo: TradingRepository, tmp_path: Path
) -> None:
    frame = helpers.swing_breakout_frame(seed=3)
    snapshot = _write_snapshot(tmp_path, frame.index[-1].date())
    failing = FakeProvider(
        {}, error_map={"TEST.NS": DataUnavailableError("network down", ticker="TEST.NS")}
    )
    service, _ = _make_service(
        cfg,
        dev_settings,
        sqlite_repo,
        frame,
        provider=failing,
        snapshot_path=snapshot,
        persist=False,
    )
    with pytest.raises(MarketDataUnavailableError):
        service.evaluate("TEST", "swing")

    nifty_failing = FakeProvider(
        {"TEST.NS": frame},
        error_map={"^NSEI": DataUnavailableError("benchmark down", ticker="^NSEI")},
    )
    service2, _ = _make_service(
        cfg,
        dev_settings,
        sqlite_repo,
        frame,
        provider=nifty_failing,
        snapshot_path=snapshot,
        persist=False,
    )
    with pytest.raises(MarketDataUnavailableError):
        service2.evaluate("TEST", "swing")


def test_price_scale_mismatch_warning_and_quote_company_name(
    cfg, dev_settings, sqlite_repo: TradingRepository, tmp_path: Path
) -> None:
    frame = helpers.swing_breakout_frame(seed=3)
    snapshot = _write_snapshot(tmp_path, frame.index[-1].date())
    last_close = float(frame["close"].iloc[-1])

    class QuoteMarket:
        def __init__(self, price: float):
            self.price = price

        def get_quote(self, symbol, exchange=None):
            return SimpleNamespace(
                last_price=Decimal(str(self.price)), company_name="Test Quote Ltd"
            )

    far_service, _ = _make_service(
        cfg,
        dev_settings,
        sqlite_repo,
        frame,
        snapshot_path=snapshot,
        market_service=QuoteMarket(last_close * 2.0),
        persist=False,
    )
    far = far_service.evaluate("TEST", "swing").response
    assert "price_scale_mismatch" in far.flags
    assert far.company_name == "Test Quote Ltd"

    near_service, _ = _make_service(
        cfg,
        dev_settings,
        sqlite_repo,
        frame,
        snapshot_path=snapshot,
        market_service=QuoteMarket(last_close * 1.001),
        persist=False,
    )
    near = near_service.evaluate("TEST", "swing").response
    assert "price_scale_mismatch" not in near.flags
    assert near.company_name == "Test Quote Ltd"


def test_malformed_backtest_report_degrades_to_none(
    cfg, dev_settings, sqlite_repo: TradingRepository, tmp_path: Path
) -> None:
    frame = helpers.swing_breakout_frame(seed=3)
    snapshot = _write_snapshot(tmp_path, frame.index[-1].date())
    reports = tmp_path / "bad_reports"
    reports.mkdir()
    (reports / "backtest_swing_latest.json").write_text("{not valid json", encoding="utf-8")
    service, _ = _make_service(
        cfg,
        dev_settings,
        sqlite_repo,
        frame,
        snapshot_path=snapshot,
        reports_dir=reports,
        persist=False,
    )
    response = service.evaluate("TEST", "swing").response
    assert response.status == "BUY"
    assert response.backtest_stats is None


def test_forward_log_write_failure_is_non_fatal(
    cfg, dev_settings, tmp_path: Path
) -> None:
    frame = helpers.swing_breakout_frame(seed=3)
    snapshot = _write_snapshot(tmp_path, frame.index[-1].date())

    class BrokenRepo:
        def upsert_signal_snapshot(self, record):
            raise RuntimeError("database unavailable")

    provider = FakeProvider(_frames_for(frame))
    service = SignalService(
        dev_settings,
        config=cfg,
        repo=BrokenRepo(),  # type: ignore[arg-type]
        data_provider=provider,
        cache=BarCache(None),
        context_service=FakeContextService(cfg),
        earnings_calendar=UnknownEarningsCalendar(),
        now_fn=lambda: datetime.combine(frame.index[-1].date(), time(16, 0), tzinfo=IST),
        calendar_for=lambda _exchange: helpers.clean_calendar(),
        snapshot_path=snapshot,
        reports_dir=tmp_path / "none",
        known_nse_symbols={"TEST"},
    )
    response = service.evaluate("TEST", "swing").response
    assert response.status == "BUY"
    assert response.plan is not None


def test_snapshot_falls_back_to_persisted_database_snapshot(
    cfg, dev_settings, sqlite_repo: TradingRepository, tmp_path: Path
) -> None:
    frame = helpers.swing_breakout_frame(seed=3)
    last_date = frame.index[-1].date()
    payload = {
        "as_of_session": last_date.isoformat(),
        "universe_symbols": ["TEST"],
        "breadth_pct": 62.0,
        "breadth_coverage_pct": 90.0,
        "breadth_available": True,
        "swing_rs_pct": {"TEST": 88.0},
        "positional_rs_pct": {"TEST": 88.0},
        "excess_6m": {"TEST": 0.15},
        "flags": [],
    }
    sqlite_repo.upsert_universe_snapshot(payload)
    service, _ = _make_service(
        cfg,
        dev_settings,
        sqlite_repo,
        frame,
        snapshot_path=tmp_path / "missing_file.json",
        persist=False,
    )
    response = service.evaluate("TEST", "swing").response
    assert "universe_missing" not in response.flags
    assert "precompute_stale" not in response.flags
    assert "universe_fallback" not in response.flags
    assert response.regime.breadth_available is True
    assert response.regime.breadth_pct == 62.0


def test_snapshot_db_prefers_newer_session_over_file(
    cfg, dev_settings, sqlite_repo: TradingRepository, tmp_path: Path
) -> None:
    frame = helpers.swing_breakout_frame(seed=3)
    last_date = frame.index[-1].date()
    file_path = _write_snapshot(tmp_path, last_date - pd.Timedelta(days=5).to_pytimedelta(), breadth_pct=10.0)
    sqlite_repo.upsert_universe_snapshot(
        {
            "as_of_session": last_date.isoformat(),
            "universe_symbols": ["TEST"],
            "breadth_pct": 62.0,
            "breadth_coverage_pct": 90.0,
            "breadth_available": True,
            "swing_rs_pct": {"TEST": 88.0},
            "positional_rs_pct": {"TEST": 88.0},
            "excess_6m": {"TEST": 0.15},
            "flags": [],
        }
    )
    service, _ = _make_service(
        cfg,
        dev_settings,
        sqlite_repo,
        frame,
        snapshot_path=file_path,
        persist=False,
    )
    response = service.evaluate("TEST", "swing").response
    assert response.status == "BUY"
    assert "precompute_stale" not in response.flags
    assert response.regime.allow_new_buy is True


def test_clear_caches_invalidates_response_and_context(
    cfg, dev_settings, sqlite_repo: TradingRepository, tmp_path: Path
) -> None:
    frame = helpers.swing_breakout_frame(seed=3)
    snapshot = _write_snapshot(tmp_path, frame.index[-1].date())
    context = FakeContextService(cfg)
    service, provider = _make_service(
        cfg,
        dev_settings,
        sqlite_repo,
        frame,
        context=context,
        snapshot_path=snapshot,
        persist=False,
    )
    first = service.evaluate("TEST", "swing")
    assert first.cache_hit is False
    calls = len(provider.calls)
    assert service.evaluate("TEST", "swing").cache_hit is True
    service.clear_caches()
    assert context.clear_calls == 1
    after = service.evaluate("TEST", "swing")
    assert after.cache_hit is False
    assert len(provider.calls) > calls
