"""Offline tests for the AI stock analyst (sentiment, research, engine, endpoint)."""

from __future__ import annotations

import json
import math
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any, Optional

import httpx
import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app
from app.market_data.providers import IST
from app.market_data.research import (
    StockResearchService,
    extract_fundamentals,
    merge_and_score_news,
    parse_google_news_rss,
)
from app.quant.news_sentiment import (
    aggregate_sentiment,
    detect_high_severity_negative,
    score_headline,
)
from app.quant.stock_analysis import analyze_stock, verdict_from_score
from app.schemas.analysis import StockAnalysisRequest
from app.schemas.common import Exchange, FreshnessTier
from app.schemas.market import CandleBar, QuoteSnapshot
from app.services.stock_analyst import StockAnalysisService

USER_ID = "77777777-7777-4777-8777-777777777777"
HEADERS = {"X-Dev-User-Id": USER_ID}
NOW = datetime(2026, 12, 19, tzinfo=timezone.utc)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _wavy_bars(
    *,
    n: int = 260,
    start: float = 100.0,
    slope: float = 0.35,
    amp: float = 6.0,
    period: int = 18,
) -> list[CandleBar]:
    bars: list[CandleBar] = []
    day = datetime(2025, 1, 1, 15, 30, tzinfo=IST)
    prev = start
    for i in range(n):
        while day.weekday() >= 5:
            day += timedelta(days=1)
        level = start + slope * i + amp * math.sin(2 * math.pi * i / period)
        close = round(max(1.0, level), 2)
        open_p = round(prev + (close - prev) * 0.3, 2)
        high = round(max(open_p, close) + 0.8, 2)
        low = round(max(0.01, min(open_p, close) - 0.8), 2)
        bars.append(
            CandleBar(
                ts=day,
                open=Decimal(str(open_p)),
                high=Decimal(str(high)),
                low=Decimal(str(low)),
                close=Decimal(str(close)),
                volume=1_000_000 + (i % 7) * 120_000,
            )
        )
        prev = close
        day += timedelta(days=1)
    return bars


def _quote(bars: list[CandleBar], symbol: str = "TEST") -> QuoteSnapshot:
    last = bars[-1]
    prev = bars[-2]
    return QuoteSnapshot(
        symbol=symbol,
        exchange=Exchange.NSE,
        company_name="Test Industries",
        sector="Industrials",
        last_price=last.close,
        prev_close=prev.close,
        change=last.close - prev.close,
        change_pct=Decimal("1.00"),
        day_open=last.open,
        day_high=last.high,
        day_low=last.low,
        volume=last.volume,
        week52_high=max(b.high for b in bars),
        week52_low=min(b.low for b in bars),
        source="TEST_FIXTURE",
        freshness_tier=FreshnessTier.EOD_HISTORICAL,
        quote_ts=last.ts,
    )


STRONG_FUNDAMENTALS: dict[str, Any] = {
    "available": True,
    "source": "YAHOO_FINANCE",
    "as_of": "2026-12-19T00:00:00+00:00",
    "company_name": "Test Industries",
    "sector": "Industrials",
    "industry": "Capital Goods",
    "business_summary": "Makes industrial equipment.",
    "market_cap": 250000000000.0,
    "trailing_pe": 18.0,
    "forward_pe": 15.0,
    "price_to_book": 2.5,
    "roe_pct": 18.0,
    "debt_to_equity": 35.0,
    "revenue_growth_pct": 14.0,
    "earnings_growth_pct": 20.0,
    "profit_margin_pct": 12.0,
    "operating_margin_pct": 16.0,
    "dividend_yield_pct": 1.2,
    "beta": 1.0,
    "trailing_eps": 60.0,
    "book_value": 400.0,
    "target_mean_price": 230.0,
    "recommendation_key": "buy",
    "analyst_count": 20,
}

WEAK_FUNDAMENTALS: dict[str, Any] = {
    "available": True,
    "source": "YAHOO_FINANCE",
    "as_of": "2026-12-19T00:00:00+00:00",
    "trailing_pe": 90.0,
    "forward_pe": 95.0,
    "price_to_book": 12.0,
    "roe_pct": 2.0,
    "debt_to_equity": 260.0,
    "revenue_growth_pct": -5.0,
    "earnings_growth_pct": -12.0,
    "profit_margin_pct": -2.0,
    "operating_margin_pct": 1.0,
    "recommendation_key": "sell",
    "target_mean_price": 150.0,
    "analyst_count": 12,
}

POSITIVE_NEWS: list[dict[str, Any]] = [
    {
        "title": "Test Industries beats estimates, profit jumps 20%",
        "publisher": "ET Markets",
        "url": "https://example.com/news/1",
        "published_at": "2026-12-18T10:00:00+00:00",
        "source": "GOOGLE_NEWS",
        "sentiment_label": "BULLISH",
        "sentiment_score": 0.62,
        "high_severity_negative": False,
    },
    {
        "title": "Brokerage upgrades Test Industries to buy",
        "publisher": "Moneycontrol",
        "url": "https://example.com/news/2",
        "published_at": "2026-12-16T09:00:00+00:00",
        "source": "YAHOO_FINANCE",
        "sentiment_label": "BULLISH",
        "sentiment_score": 0.45,
        "high_severity_negative": False,
    },
]

NEGATIVE_NEWS: list[dict[str, Any]] = [
    {
        "title": "Test Industries shares plunge after fraud probe",
        "publisher": "ET Markets",
        "url": "https://example.com/news/3",
        "published_at": "2026-12-18T10:00:00+00:00",
        "source": "GOOGLE_NEWS",
        "sentiment_label": "BEARISH",
        "sentiment_score": -0.68,
        "high_severity_negative": True,
    },
]


def _run_analysis(
    *,
    bars: list[CandleBar],
    fundamentals: Optional[dict[str, Any]],
    news: Optional[list[dict[str, Any]]],
):
    return analyze_stock(
        symbol="TEST",
        exchange=Exchange.NSE,
        company_name="Test Industries",
        sector="Industrials",
        quote=_quote(bars),
        bars=bars,
        fundamentals=fundamentals,
        news=news or [],
        now=NOW,
    )


class FakeResearchService:
    """Deterministic offline stand-in for StockResearchService."""

    def __init__(
        self,
        *,
        fundamentals: Optional[dict[str, Any]] = None,
        news: Optional[list[dict[str, Any]]] = None,
    ) -> None:
        self.fundamentals = fundamentals
        self.news = news or []
        self.calls = 0

    def get_research(
        self,
        symbol: str,
        exchange: Exchange | str = Exchange.NSE,
        *,
        refresh: bool = False,
        price_hint: Optional[float] = None,
    ) -> dict[str, Any]:
        self.calls += 1
        fund = self.fundamentals or {
            "available": False,
            "source": "YAHOO_FINANCE",
            "error": "Fundamentals source unavailable in test.",
        }
        return {
            "symbol": symbol,
            "exchange": exchange,
            "company_name": "Test Industries",
            "fundamentals": fund,
            "news": self.news,
            "news_sources": [
                {
                    "name": "Yahoo Finance news",
                    "status": "OK" if self.news else "UNAVAILABLE",
                    "detail": f"{len(self.news)} headline(s)",
                }
            ],
            "news_fetched_at": "2026-12-19T00:00:00+00:00",
        }


# ---------------------------------------------------------------------------
# Sentiment tests
# ---------------------------------------------------------------------------
def test_sentiment_lexicon_handles_polarity_and_negation() -> None:
    score, label = score_headline("Company beats estimates, profit jumps 20%")
    assert score > 0.3 and label == "BULLISH"

    score, label = score_headline("Shares plunge after fraud probe")
    assert score < -0.3 and label == "BEARISH"

    assert score_headline("Company reports steady quarterly results") == (0.0, "NEUTRAL")

    neg_score, _ = score_headline("Company is not profitable and no growth expected")
    assert neg_score < 0.0

    assert detect_high_severity_negative("Shares plunge after fraud probe") is True
    assert detect_high_severity_negative("No fraud found in audit") is False
    assert detect_high_severity_negative("Company wins large order") is False


def test_aggregate_sentiment_weights_recent_news_more() -> None:
    items = [
        {
            "sentiment_score": -0.8,
            "sentiment_label": "BEARISH",
            "published_at": (NOW - timedelta(days=40)).isoformat(),
        },
        {
            "sentiment_score": 0.6,
            "sentiment_label": "BULLISH",
            "published_at": (NOW - timedelta(days=1)).isoformat(),
        },
    ]
    agg = aggregate_sentiment(items, now=NOW)
    assert agg["count"] == 2
    assert agg["score"] is not None and agg["score"] > 0.0
    assert agg["label"] == "BULLISH"

    stale = aggregate_sentiment(
        [
            {
                "sentiment_score": 0.5,
                "published_at": (NOW - timedelta(days=90)).isoformat(),
            }
        ],
        now=NOW,
    )
    assert stale["count"] == 0 and stale["score"] is None
    assert stale["bearish"] == 0 and stale["bullish"] == 0

    empty = aggregate_sentiment([], now=NOW)
    assert empty["label"] == "UNAVAILABLE"


# ---------------------------------------------------------------------------
# Scoring engine tests
# ---------------------------------------------------------------------------
def test_verdict_threshold_boundaries() -> None:
    assert verdict_from_score(70.0) == "FAVORABLE"
    assert verdict_from_score(69.99) == "WAIT"
    assert verdict_from_score(55.0) == "WAIT"
    assert verdict_from_score(40.0) == "WAIT"
    assert verdict_from_score(39.99) == "NOT_FAVORABLE"


def test_bullish_setup_is_favorable_for_both_horizons() -> None:
    bars = _wavy_bars(n=260, start=100.0, slope=0.35, amp=6.0, period=18)
    report = _run_analysis(
        bars=bars, fundamentals=STRONG_FUNDAMENTALS, news=POSITIVE_NEWS
    )

    assert report.swing.verdict == "FAVORABLE"
    assert report.swing.favorable_to_buy is True
    assert report.positional.verdict == "FAVORABLE"
    assert report.positional.favorable_to_buy is True
    assert report.swing.confidence >= 60
    assert report.positional.confidence >= 60
    assert report.analysis_mode == "DETERMINISTIC"
    assert len(report.factors) == 4
    assert all(f.available for f in report.factors)
    assert all(f.score is not None for f in report.factors)
    assert report.swing.reasons and report.swing.risks
    assert report.positional.reasons and report.positional.risks
    assert report.news_summary.startswith("2 headline(s)")
    assert report.disclaimer and "not SEBI" in report.disclaimer
    assert "3–15 trading days" in report.swing.horizon_label
    assert "3–12 months" in report.positional.horizon_label

    # Level invariants + arithmetic consistency for both horizons.
    for suggestion in (report.swing, report.positional):
        mid = (suggestion.entry_low + suggestion.entry_high) / Decimal("2")
        assert suggestion.stop_loss < suggestion.entry_low <= suggestion.entry_high
        assert suggestion.entry_high < suggestion.target_1 < suggestion.target_2
        expected_rr = (suggestion.target_1 - mid) / (mid - suggestion.stop_loss)
        assert abs(float(suggestion.risk_reward) - float(expected_rr)) <= 0.02
        expected_risk_pct = (mid - suggestion.stop_loss) / mid * Decimal("100")
        expected_reward_pct = (suggestion.target_1 - mid) / mid * Decimal("100")
        assert abs(float(suggestion.risk_pct) - float(expected_risk_pct)) <= 0.05
        assert abs(float(suggestion.reward_pct) - float(expected_reward_pct)) <= 0.05
        assert Decimal("1.5") <= suggestion.risk_reward <= Decimal("6.0")


def test_bearish_setup_is_not_favorable_and_flags_severe_news() -> None:
    bars = _wavy_bars(n=260, start=300.0, slope=-0.45, amp=5.0, period=16)
    report = _run_analysis(
        bars=bars, fundamentals=WEAK_FUNDAMENTALS, news=NEGATIVE_NEWS
    )
    assert report.swing.verdict == "NOT_FAVORABLE"
    assert report.swing.favorable_to_buy is False
    assert report.positional.verdict == "NOT_FAVORABLE"
    assert report.positional.favorable_to_buy is False
    assert any("fraud probe" in risk for risk in report.swing.risks)
    assert any(
        "Long-term trend is bearish" in risk for risk in report.positional.risks
    )


def test_missing_fundamentals_and_news_degrades_gracefully() -> None:
    bars = _wavy_bars(n=260, start=100.0, slope=0.35, amp=6.0, period=18)
    full = _run_analysis(
        bars=bars, fundamentals=STRONG_FUNDAMENTALS, news=POSITIVE_NEWS
    )
    degraded = _run_analysis(bars=bars, fundamentals=None, news=[])

    assert degraded.swing.score is not None
    assert degraded.positional.verdict in ("WAIT", "NOT_FAVORABLE")
    assert degraded.positional.favorable_to_buy is False
    assert degraded.positional.score <= Decimal("54.00")
    assert degraded.positional.confidence <= 35
    assert degraded.swing.confidence <= 75
    assert degraded.swing.confidence < full.swing.confidence
    assert degraded.positional.confidence < full.positional.confidence

    by_key = {factor.key: factor for factor in degraded.factors}
    assert by_key["fundamental"].available is False
    assert by_key["fundamental"].score is None
    assert by_key["news_internet"].available is False
    assert by_key["news_internet"].score is None
    assert by_key["technical"].available is True
    assert any("Fundamental data unavailable" in risk for risk in degraded.positional.risks)
    assert any("News sentiment unavailable" in risk for risk in degraded.swing.risks)
    assert degraded.fundamentals.available is False
    assert degraded.news == []
    assert "No recent news headlines" in degraded.news_summary


def test_overbought_rsi_caps_swing_at_wait_but_not_positional() -> None:
    bars = _wavy_bars(n=260, start=80.0, slope=1.4, amp=0.4, period=40)
    report = _run_analysis(
        bars=bars, fundamentals=STRONG_FUNDAMENTALS, news=POSITIVE_NEWS
    )
    assert report.swing.verdict == "WAIT"
    assert report.swing.score <= Decimal("54.00")
    assert any("overbought" in risk.lower() for risk in report.swing.risks)
    # Positional is not subject to the swing overbought cap.
    assert report.positional.score > Decimal("54.00")


def test_insufficient_bars_raises_clear_error() -> None:
    bars = _wavy_bars(n=20)
    with pytest.raises(ValueError, match="At least 60 daily candles"):
        _run_analysis(bars=bars, fundamentals=STRONG_FUNDAMENTALS, news=POSITIVE_NEWS)


# ---------------------------------------------------------------------------
# Research service tests (no network)
# ---------------------------------------------------------------------------
GOOGLE_RSS_XML = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel>
  <title>Test query - Google News</title>
  <item>
    <title>Test Industries beats estimates, profit jumps 20% - ET Markets</title>
    <link>https://news.google.com/rss/articles/abc</link>
    <pubDate>Thu, 18 Dec 2026 10:00:00 GMT</pubDate>
    <source url="https://economictimes.indiatimes.com">ET Markets</source>
  </item>
  <item>
    <title>Test Industries announces dividend - Moneycontrol</title>
    <link>https://news.google.com/rss/articles/def</link>
    <pubDate>Wed, 17 Dec 2026 08:00:00 GMT</pubDate>
    <source url="https://moneycontrol.com">Moneycontrol</source>
  </item>
  <item>
    <title>Unsafe link article - Publisher</title>
    <link>javascript:alert(1)</link>
    <pubDate>Wed, 17 Dec 2026 08:00:00 GMT</pubDate>
    <source>Publisher</source>
  </item>
</channel></rss>
"""


class _FakeTicker:
    def __init__(self, info: dict[str, Any], news: list[dict[str, Any]]) -> None:
        self._info = info
        self.news = news

    def get_info(self) -> dict[str, Any]:
        return self._info


def test_extract_fundamentals_normalizes_and_keeps_missing_as_none() -> None:
    raw = {
        "longName": "Reliance Industries",
        "sector": "Energy",
        "longBusinessSummary": "<b>Energy</b> conglomerate " + "x" * 1000,
        "marketCap": 19000000000000,
        "trailingPE": 24.5,
        "forwardPE": 21.0,
        "priceToBook": 2.1,
        "returnOnEquity": 0.085,
        "debtToEquity": 42.3,
        "revenueGrowth": 0.112,
        "earningsGrowth": -0.05,
        "profitMargins": 0.096,
        "operatingMargins": 0.13,
        "dividendRate": 10.0,
        "recommendationKey": "Buy",
        "numberOfAnalystOpinions": 24,
        "targetMeanPrice": 1600.0,
    }
    payload = extract_fundamentals(raw, price_hint=1000.0)
    assert payload["available"] is True
    assert payload["company_name"] == "Reliance Industries"
    assert payload["trailing_pe"] == 24.5
    assert payload["roe_pct"] == 8.5
    assert payload["revenue_growth_pct"] == 11.2
    assert payload["earnings_growth_pct"] == -5.0
    assert payload["profit_margin_pct"] == 9.6
    assert payload["dividend_yield_pct"] == 1.0
    assert payload["recommendation_key"] == "buy"
    assert payload["analyst_count"] == 24
    assert payload["forward_pe"] == 21.0
    assert payload["beta"] is None
    assert len(payload["business_summary"]) <= 600
    assert "<b>" not in payload["business_summary"]

    empty = extract_fundamentals({})
    assert empty["available"] is False
    assert empty["trailing_pe"] is None


def test_parse_google_rss_and_merge_news_dedupes_and_scores() -> None:
    parsed = parse_google_news_rss(GOOGLE_RSS_XML, symbol="RELIANCE")
    assert len(parsed) == 3
    assert parsed[0]["publisher"] == "ET Markets"
    assert parsed[0]["title"] == "Test Industries beats estimates, profit jumps 20%"
    assert parsed[0]["published_at"].startswith("2026-12-18T10:00:00")
    assert parsed[2]["url"] == ""  # javascript: URI stripped

    merged = merge_and_score_news(
        [
            {"title": "Test Industries beats estimates", "published_at": "2026-12-18T10:00:00+00:00", "source": "A"},
            {"title": "Test Industries beats estimates", "published_at": "2026-12-19T10:00:00+00:00", "source": "B"},
            {"title": "Test Industries shares plunge after fraud probe", "published_at": "2026-12-17T10:00:00+00:00", "source": "C"},
            {"title": "Test Industries Share Price - Live NSE: TEST Stock Price & Chart", "published_at": "2026-12-19T10:00:00+00:00", "source": "D"},
        ]
    )
    assert len(merged) == 2
    assert merged[0]["sentiment_label"] == "BULLISH"
    assert merged[1]["sentiment_label"] == "BEARISH"
    assert merged[1]["high_severity_negative"] is True
    # Newest first.
    assert merged[0]["published_at"].startswith("2026-12-18")


def test_research_service_combines_sources_and_caches() -> None:
    info = {
        "longName": "Test Industries",
        "returnOnEquity": 0.18,
        "trailingPE": 20.0,
        "revenueGrowth": 0.12,
        "recommendationKey": "buy",
    }
    yahoo_news = [
        {
            "content": {
                "title": "Test Industries wins large order",
                "provider": {"displayName": "Yahoo Finance"},
                "canonicalUrl": {"url": "https://finance.yahoo.com/news/1"},
                "pubDate": "2026-12-18T09:00:00Z",
            }
        },
        {
            "title": "Legacy article about Test Industries",
            "publisher": "Legacy Pub",
            "link": "https://example.com/legacy",
            "providerPublishTime": 1766000000,
        },
    ]
    ticker_calls: list[str] = []

    def ticker_factory(sym: str) -> _FakeTicker:
        ticker_calls.append(sym)
        return _FakeTicker(info, yahoo_news)

    def handler(request: httpx.Request) -> httpx.Response:
        assert "news.google.com" in str(request.url)
        return httpx.Response(200, text=GOOGLE_RSS_XML)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    service = StockResearchService(
        ticker_factory=ticker_factory,
        client=client,
        fundamentals_ttl_seconds=3600,
        news_ttl_seconds=600,
    )
    research = service.get_research("RELIANCE", Exchange.NSE, price_hint=1000.0)
    assert research["symbol"] == "RELIANCE"
    assert research["fundamentals"]["available"] is True
    assert research["fundamentals"]["roe_pct"] == 18.0
    titles = [item["title"] for item in research["news"]]
    assert "Test Industries wins large order" in titles
    assert "Legacy article about Test Industries" in titles
    assert any("beats estimates" in title for title in titles)
    assert all(item["url"].startswith("https://") for item in research["news"] if item["url"])
    # One ticker is created for fundamentals and one for Yahoo news.
    assert ticker_calls == ["RELIANCE.NS", "RELIANCE.NS"]

    # Cached second call must not hit the ticker or RSS again.
    service.get_research("RELIANCE", Exchange.NSE, price_hint=1000.0)
    assert len(ticker_calls) == 2

    # Refresh bypasses the cache.
    service.get_research("RELIANCE", Exchange.NSE, refresh=True, price_hint=1000.0)
    assert len(ticker_calls) == 4


def test_research_service_degrades_when_all_sources_fail() -> None:
    def ticker_factory(sym: str) -> Any:
        raise RuntimeError("Yahoo blocked request")

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503, text="blocked")

    client = httpx.Client(transport=httpx.MockTransport(handler))
    service = StockResearchService(ticker_factory=ticker_factory, client=client)
    research = service.get_research("TCS", Exchange.NSE, price_hint=3800.0)
    assert research["fundamentals"]["available"] is False
    assert "Yahoo blocked request" in research["fundamentals"]["error"]
    assert research["news"] == []
    statuses = {src["name"]: src["status"] for src in research["news_sources"]}
    assert statuses["Yahoo Finance news"] == "UNAVAILABLE"
    assert statuses["Google News RSS"] == "UNAVAILABLE"


# ---------------------------------------------------------------------------
# Endpoint tests
# ---------------------------------------------------------------------------
def test_stock_analysis_endpoint_returns_two_suggestions(
    dev_settings: Settings,
    sqlite_repo,
    fake_market_service,
) -> None:
    research = FakeResearchService(
        fundamentals=STRONG_FUNDAMENTALS, news=POSITIVE_NEWS
    )
    analyst = StockAnalysisService(
        fake_market_service, dev_settings, research_service=research
    )
    app = create_app(
        settings=dev_settings,
        repo=sqlite_repo,
        market_service=fake_market_service,
        stock_analyst=analyst,
    )
    with TestClient(app) as client:
        resp = client.post(
            "/api/v1/ai/stock-analysis",
            json={"symbol": "RELIANCE", "exchange": "NSE"},
            headers=HEADERS,
        )
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["symbol"] == "RELIANCE"
        assert body["analysis_mode"] == "DETERMINISTIC"
        assert body["swing"]["horizon"] == "SWING"
        assert body["positional"]["horizon"] == "POSITIONAL"
        assert body["swing"]["verdict"] in ("FAVORABLE", "WAIT", "NOT_FAVORABLE")
        assert body["positional"]["verdict"] in ("FAVORABLE", "WAIT", "NOT_FAVORABLE")
        assert len(body["factors"]) == 4
        assert body["fundamentals"]["available"] is True
        assert len(body["news"]) == 2
        source_names = {src["name"] for src in body["sources"]}
        assert "Price & daily candles" in source_names
        assert "Fundamentals (Yahoo Finance)" in source_names
        assert research.calls == 1

        # Index symbols are rejected with a clear 400.
        idx_resp = client.post(
            "/api/v1/ai/stock-analysis",
            json={"symbol": "^NSEI", "exchange": "NSE"},
            headers=HEADERS,
        )
        assert idx_resp.status_code == 400
        assert "individual NSE/BSE stocks only" in idx_resp.json()["detail"]

        # Refresh flag is forwarded to the research service.
        refresh_resp = client.post(
            "/api/v1/ai/stock-analysis",
            json={"symbol": "RELIANCE", "exchange": "NSE", "refresh": True},
            headers=HEADERS,
        )
        assert refresh_resp.status_code == 200
        assert research.calls == 2


def test_stock_analysis_endpoint_degrades_when_research_missing(
    dev_settings: Settings,
    sqlite_repo,
    fake_market_service,
) -> None:
    analyst = StockAnalysisService(
        fake_market_service, dev_settings, research_service=FakeResearchService()
    )
    app = create_app(
        settings=dev_settings,
        repo=sqlite_repo,
        market_service=fake_market_service,
        stock_analyst=analyst,
    )
    with TestClient(app) as client:
        resp = client.post(
            "/api/v1/ai/stock-analysis",
            json={"symbol": "RELIANCE"},
            headers=HEADERS,
        )
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["fundamentals"]["available"] is False
        assert body["positional"]["verdict"] in ("WAIT", "NOT_FAVORABLE")
        assert body["positional"]["favorable_to_buy"] is False
        factors = {f["key"]: f for f in body["factors"]}
        assert factors["fundamental"]["available"] is False
        assert factors["news_internet"]["available"] is False


def test_stock_analysis_endpoint_requires_bearer_when_jwt_configured(
    tmp_path,
    sqlite_repo,
    fake_market_service,
) -> None:
    jwt_settings = Settings(
        app_env="development",
        database_url="",
        supabase_jwt_secret="unit-test-supabase-jwt-secret-32-bytes-long!",
        allow_local_dev_store=True,
        local_sqlite_path=str(tmp_path / "jwt_test.db"),
        _env_file=None,
    )
    app = create_app(
        settings=jwt_settings,
        repo=sqlite_repo,
        market_service=fake_market_service,
        stock_analyst=StockAnalysisService(
            fake_market_service, jwt_settings, research_service=FakeResearchService()
        ),
    )
    with TestClient(app) as client:
        resp = client.post(
            "/api/v1/ai/stock-analysis",
            json={"symbol": "RELIANCE"},
            headers={"X-Dev-User-Id": USER_ID},
        )
        assert resp.status_code == 401


def test_stock_analysis_request_validation() -> None:
    req = StockAnalysisRequest(symbol="  reliance  ", exchange=Exchange.NSE)
    assert req.symbol == "RELIANCE"
    with pytest.raises(ValueError):
        StockAnalysisRequest(symbol="   ")


def test_optional_gemini_polish_only_changes_narratives(monkeypatch) -> None:
    from tests.conftest import FakeMarketDataService

    base_settings = Settings(
        app_env="development",
        database_url="",
        allow_local_dev_store=True,
        local_sqlite_path=":memory:",
        _env_file=None,
    )
    research = FakeResearchService(
        fundamentals=STRONG_FUNDAMENTALS, news=POSITIVE_NEWS
    )
    base_service = StockAnalysisService(
        FakeMarketDataService(settings=base_settings),
        base_settings,
        research_service=research,
    )
    base = base_service.analyze(StockAnalysisRequest(symbol="RELIANCE"))
    assert base.analysis_mode == "DETERMINISTIC"
    assert base.swing.llm_summary is None

    keyed_settings = base_settings.model_copy(update={"gemini_api_key": "test-key"})
    keyed_service = StockAnalysisService(
        FakeMarketDataService(settings=keyed_settings),
        keyed_settings,
        research_service=research,
    )
    captured: dict[str, Any] = {}

    def fake_gemini(**kwargs: Any) -> str:
        captured.update(kwargs)
        return json.dumps(
            {
                "swing_summary": "Grounded swing narrative.",
                "positional_summary": "Grounded positional narrative.",
            }
        )

    monkeypatch.setattr("app.services.stock_analyst.call_gemini_grounded", fake_gemini)
    polished = keyed_service.analyze(StockAnalysisRequest(symbol="RELIANCE"))
    assert polished.analysis_mode == "GEMINI_GROUNDED"
    assert polished.swing.llm_summary == "Grounded swing narrative."
    assert polished.positional.llm_summary == "Grounded positional narrative."
    # Verdicts, scores and levels remain engine-authoritative.
    assert polished.swing.verdict == base.swing.verdict
    assert polished.swing.score == base.swing.score
    assert polished.swing.confidence == base.swing.confidence
    assert polished.swing.entry_low == base.swing.entry_low
    assert polished.swing.stop_loss == base.swing.stop_loss
    assert polished.swing.target_1 == base.swing.target_1
    assert polished.positional.verdict == base.positional.verdict
    assert polished.positional.score == base.positional.score
    assert polished.positional.stop_loss == base.positional.stop_loss
    assert captured["response_mime_type"] == "application/json"
    assert "VERIFIED_ANALYSIS" in captured["payload"]

    # Invalid model output falls back to the deterministic report (no narrative).
    monkeypatch.setattr(
        "app.services.stock_analyst.call_gemini_grounded", lambda **kw: "not json"
    )
    fallback = keyed_service.analyze(StockAnalysisRequest(symbol="RELIANCE"))
    assert fallback.analysis_mode == "DETERMINISTIC"
    assert fallback.swing.llm_summary is None
    assert fallback.swing.verdict == base.swing.verdict
    assert fallback.swing.score == base.swing.score
