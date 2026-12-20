"""Offline tests for social mention-spike metrics and optional adapters."""

from __future__ import annotations

import builtins
from dataclasses import replace
from datetime import date, datetime, time, timedelta, timezone

import pytest

from context.models import SourceStatus
from context.social import (
    GoogleTrendsProvider,
    OptionalDependencyMissing,
    RedditNotConfigured,
    RedditPost,
    RedditProviderAdapter,
    SocialService,
    calculate_mention_metrics,
    keyword_social_sentiment,
)
from signals.calendar import IST
from signals.config import load_config

COMPLETED = date(2026, 12, 18)
NOW = datetime(2026, 12, 19, 12, 0, tzinfo=timezone.utc)  # 17:30 IST next day


@pytest.fixture(scope="module")
def cfg():
    return load_config()


def _baseline_points(days: int = 30, latest: float = 50.0, base: float = 10.0):
    points = []
    for i in range(days):
        points.append((COMPLETED - timedelta(days=days - i), base))
    points.append((COMPLETED, latest))
    return points


class _Trends:
    name = "GOOGLE_TRENDS"

    def __init__(self, points=None, error=None):
        self.points = points or []
        self.error = error
        self.calls = 0

    def fetch(self, symbol, company_name, baseline_days):
        self.calls += 1
        if self.error:
            raise self.error
        return list(self.points)


class _Reddit:
    name = "REDDIT"

    def __init__(self, posts=None, error=None):
        self.posts = posts or []
        self.error = error
        self.calls = 0

    def fetch(self, symbol, company_name, baseline_days):
        self.calls += 1
        if self.error:
            raise self.error
        return list(self.posts)


def _reddit_posts(latest_titles: list[str] | None = None):
    posts: list[RedditPost] = []
    for i in range(30):
        day = COMPLETED - timedelta(days=30 - i)
        created = datetime.combine(day, time(10, 0), tzinfo=IST)
        posts.append(RedditPost(created_at=created, title="Company update"))
    created = datetime.combine(COMPLETED, time(11, 0), tzinfo=IST)
    for title in latest_titles or ["Bullish breakout", "Profit growth"]:
        posts.append(RedditPost(created_at=created, title=title))
    return posts


def test_mention_spike_ratio_and_zscore_modes(cfg) -> None:
    metrics = calculate_mention_metrics(
        "REDDIT",
        _baseline_points(latest=50.0, base=10.0),
        completed_session=COMPLETED,
        now=NOW,
        config=cfg,
    )
    assert metrics is not None
    assert metrics.latest_date == COMPLETED
    assert metrics.latest_value == 50.0
    assert metrics.samples == 30
    assert metrics.spike_ratio == pytest.approx(5.0)
    assert metrics.zscore is None  # zero variance baseline
    assert metrics.spike is True
    assert metrics.cadence_limited is False

    # Alternating baseline -> ratio passes (2.18) but z-score (1.21) fails.
    varied = []
    for i in range(30):
        varied.append((COMPLETED - timedelta(days=30 - i), 1.0 if i % 2 == 0 else 100.0))
    varied.append((COMPLETED, 110.0))
    or_metrics = calculate_mention_metrics(
        "REDDIT", varied, completed_session=COMPLETED, now=NOW, config=cfg
    )
    assert or_metrics is not None
    assert or_metrics.spike_ratio >= 2.0
    assert or_metrics.zscore < 2.0
    assert or_metrics.spike is True

    and_cfg = replace(
        cfg,
        context=replace(cfg.context, social=replace(cfg.context.social, spike_mode="ratio_and_zscore")),
    )
    and_metrics = calculate_mention_metrics(
        "REDDIT", varied, completed_session=COMPLETED, now=NOW, config=and_cfg
    )
    assert and_metrics is not None and and_metrics.spike is False


def test_mention_metrics_excludes_incomplete_day_and_handles_short_baseline(cfg) -> None:
    points = _baseline_points(latest=50.0, base=10.0)
    # Noisy next day (today in IST) must be excluded.
    points.append((COMPLETED + timedelta(days=1), 999.0))
    metrics = calculate_mention_metrics(
        "REDDIT", points, completed_session=COMPLETED, now=NOW, config=cfg
    )
    assert metrics is not None
    assert metrics.latest_date == COMPLETED
    assert metrics.latest_value == 50.0

    short = [(COMPLETED - timedelta(days=2), 5.0), (COMPLETED, 100.0)]
    short_metrics = calculate_mention_metrics(
        "GOOGLE_TRENDS", short, completed_session=COMPLETED, now=NOW, config=cfg
    )
    assert short_metrics is not None
    assert short_metrics.samples == 1
    assert short_metrics.spike is False
    assert short_metrics.spike_ratio is None
    assert short_metrics.cadence_limited is True
    assert calculate_mention_metrics("REDDIT", [], completed_session=COMPLETED, now=NOW, config=cfg) is None


def test_negative_buzz_requires_spike_and_negative_score(cfg) -> None:
    points = _baseline_points(latest=50.0, base=10.0)
    negative = [(COMPLETED, -0.8)]
    metrics = calculate_mention_metrics(
        "REDDIT",
        points,
        completed_session=COMPLETED,
        now=NOW,
        config=cfg,
        negative_points=negative,
    )
    assert metrics is not None
    assert metrics.negative_score == -0.8
    assert metrics.negative_spike is True

    mild = _baseline_points(latest=12.0, base=10.0)
    metrics2 = calculate_mention_metrics(
        "REDDIT", mild, completed_session=COMPLETED, now=NOW, config=cfg, negative_points=negative
    )
    assert metrics2 is not None
    assert metrics2.negative_spike is False

    positive = calculate_mention_metrics(
        "REDDIT",
        points,
        completed_session=COMPLETED,
        now=NOW,
        config=cfg,
        negative_points=[(COMPLETED, 0.4)],
    )
    assert positive is not None and positive.negative_spike is False


def test_social_service_computes_metrics_and_flags_cadence(cfg) -> None:
    trends = _Trends(_baseline_points(latest=70.0, base=10.0))
    reddit = _Reddit(_reddit_posts(["Fraud probe and selloff", "Bearish crash"]))
    service = SocialService(
        cfg,
        trends_provider=trends,
        reddit_provider=reddit,
        now_fn=lambda: NOW,
    )
    data = service.fetch("TEST", "NSE", "Test Ltd", completed_session=COMPLETED)
    assert data.trends is not None and data.trends.spike is True
    assert data.trends.cadence_limited is True
    assert data.reddit is not None and data.reddit.spike is True
    assert data.reddit.negative_spike is True
    assert "trends_cadence_limited" in data.flags
    assert len(data.source_statuses) == 2
    assert all(s.status == "OK" for s in data.source_statuses)


def test_social_service_disabled_toggles_not_called(cfg) -> None:
    disabled_soc = replace(
        cfg.context.social, trends_enabled=False, reddit_enabled=False
    )
    disabled = replace(cfg, context=replace(cfg.context, social=disabled_soc))
    trends = _Trends(_baseline_points())
    reddit = _Reddit(_reddit_posts())
    service = SocialService(
        disabled, trends_provider=trends, reddit_provider=reddit, now_fn=lambda: NOW
    )
    data = service.fetch("TEST", "NSE", "Test Ltd", completed_session=COMPLETED)
    assert all(s.status == "DISABLED" for s in data.source_statuses)
    assert trends.calls == 0 and reddit.calls == 0
    assert data.trends is None and data.reddit is None


def test_social_service_global_disabled(cfg) -> None:
    disabled = replace(cfg, context=replace(cfg.context, enabled=False))
    service = SocialService(disabled, now_fn=lambda: NOW)
    data = service.fetch("TEST", "NSE", "Test Ltd", completed_session=COMPLETED)
    assert all(s.status == "DISABLED" for s in data.source_statuses)


def test_social_service_optional_dependency_and_credentials_errors(cfg) -> None:
    service = SocialService(
        cfg,
        trends_provider=_Trends(error=OptionalDependencyMissing("pytrends")),
        reddit_provider=_Reddit(error=RedditNotConfigured("missing")),
        now_fn=lambda: NOW,
    )
    data = service.fetch("TEST", "NSE", "Test Ltd", completed_session=COMPLETED)
    by_name = {s.name: s for s in data.source_statuses}
    assert by_name["Google Trends interest"].status == "NO_DATA"
    assert "pytrends not installed" in by_name["Google Trends interest"].detail
    assert by_name["Reddit mentions"].status == "NO_DATA"
    assert "No data" in by_name["Reddit mentions"].detail
    assert "trends_library_missing" in data.flags
    assert "reddit_not_configured" in data.flags
    assert data.trends is None and data.reddit is None


def test_social_service_provider_errors_and_empty_data(cfg) -> None:
    failing = SocialService(
        cfg,
        trends_provider=_Trends(error=RuntimeError("rate limited")),
        reddit_provider=_Reddit(error=RuntimeError("403")),
        now_fn=lambda: NOW,
    )
    data = failing.fetch("TEST", "NSE", "Test Ltd", completed_session=COMPLETED)
    for status in data.source_statuses:
        assert status.status == "NO_DATA"
        assert status.detail.startswith("No data")

    empty = SocialService(
        cfg,
        trends_provider=_Trends([]),
        reddit_provider=_Reddit([]),
        now_fn=lambda: NOW,
    )
    data2 = empty.fetch("TEST", "NSE", "Test Ltd", completed_session=COMPLETED)
    assert all(s.status == "NO_DATA" for s in data2.source_statuses)
    assert data2.trends is None and data2.reddit is None


def test_keyword_social_sentiment_bounds() -> None:
    assert keyword_social_sentiment("Strong profit growth breakout") > 0
    assert keyword_social_sentiment("Fraud probe selloff crash") < 0
    assert keyword_social_sentiment("Board meeting on Monday") == 0.0


def test_lazy_optional_library_imports_raise_typed_errors(monkeypatch) -> None:
    real_import = builtins.__import__

    def fake_import(name, *args, **kwargs):
        if name.startswith("pytrends") or name.startswith("praw"):
            raise ImportError(f"blocked {name}")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", fake_import)
    with pytest.raises(OptionalDependencyMissing) as exc:
        GoogleTrendsProvider().fetch("TEST", "Test Ltd", 30)
    assert exc.value.package == "pytrends"

    adapter = RedditProviderAdapter(client_id="id", client_secret="secret")
    with pytest.raises(OptionalDependencyMissing) as exc2:
        adapter.fetch("TEST", "Test Ltd", 30)
    assert exc2.value.package == "praw"

    unconfigured = RedditProviderAdapter()
    with pytest.raises(RedditNotConfigured):
        unconfigured.fetch("TEST", "Test Ltd", 30)
