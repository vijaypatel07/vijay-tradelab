"""Free, key-less stock research: fundamentals and news with TTL caching.

Sources (all ₹0, no login):
- Yahoo Finance via ``yfinance`` for fundamentals + company news
- Google News RSS for recent Indian-market headlines

Every source failure degrades gracefully into an ``UNAVAILABLE`` status; this
module never invents values.
"""

from __future__ import annotations

import logging
import math
import re
import threading
import time as time_mod
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any, Callable, Optional

import httpx

try:
    import yfinance as yf
except ImportError:  # pragma: no cover - optional runtime fallback
    yf = None  # type: ignore[assignment]

from app.core.auth import redact_secrets
from app.market_data.catalog import normalize_symbol, resolve_exchange
from app.quant.news_sentiment import (
    detect_high_severity_negative,
    score_headline,
)
from app.schemas.common import Exchange

logger = logging.getLogger(__name__)

_GOOGLE_NEWS_RSS_URL = "https://news.google.com/rss/search"
_GOOGLE_NEWS_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "application/rss+xml, application/xml, text/xml, */*",
}
_CONTROL_CHARS_RE = re.compile(r"[\x00-\x1f\x7f]+")
_TAGS_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")
_TITLE_DEDUPE_RE = re.compile(r"[^a-z0-9]+")
_MAX_NEWS_ITEMS = 20
_MAX_GOOGLE_ITEMS = 15
_MAX_TITLE_CHARS = 240
_MAX_SUMMARY_CHARS = 600


def _round2(value: float) -> float:
    return round(value, 2)


def _safe_float(value: Any) -> Optional[float]:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        num = float(value)
    elif isinstance(value, str):
        cleaned = value.strip().replace(",", "").replace("%", "")
        if not cleaned:
            return None
        try:
            num = float(cleaned)
        except ValueError:
            return None
    else:
        return None
    if not math.isfinite(num):
        return None
    return num


def _safe_int(value: Any) -> Optional[int]:
    num = _safe_float(value)
    if num is None:
        return None
    return int(num)


def _clean_text(value: Any, *, max_chars: int) -> str:
    if value is None:
        return ""
    text = _CONTROL_CHARS_RE.sub(" ", str(value))
    text = _TAGS_RE.sub(" ", text)
    text = _WS_RE.sub(" ", text).strip()
    return text[:max_chars]


def _safe_url(value: Any) -> str:
    if not value:
        return ""
    raw = str(value).strip()
    if len(raw) > 1000:
        return ""
    lower = raw.lower()
    if lower.startswith("http://") or lower.startswith("https://"):
        return raw
    return ""


def _parse_pub_date(value: Any) -> Optional[datetime]:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, datetime):
        return value.astimezone(timezone.utc) if value.tzinfo else value.replace(tzinfo=timezone.utc)
    if isinstance(value, (int, float)):
        try:
            return datetime.fromtimestamp(float(value), tz=timezone.utc)
        except (OverflowError, OSError, ValueError):
            return None
    raw = str(value).strip()
    if not raw:
        return None
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except ValueError:
        pass
    try:
        dt = parsedate_to_datetime(raw)
        if dt is not None:
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt.astimezone(timezone.utc)
    except (TypeError, ValueError, IndexError):
        pass
    return None


def _iso(dt: Optional[datetime]) -> Optional[str]:
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).isoformat()


def _pct(value: Any) -> Optional[float]:
    """Convert a Yahoo Finance fractional ratio (0.15 = 15%) to percent."""
    num = _safe_float(value)
    if num is None:
        return None
    return _round2(num * 100.0)


def _empty_fundamentals(as_of: datetime, error: str = "") -> dict[str, Any]:
    return {
        "available": False,
        "source": "YAHOO_FINANCE",
        "as_of": _iso(as_of),
        "error": error,
        "company_name": "",
        "sector": "",
        "industry": "",
        "business_summary": "",
        "market_cap": None,
        "trailing_pe": None,
        "forward_pe": None,
        "price_to_book": None,
        "roe_pct": None,
        "debt_to_equity": None,
        "revenue_growth_pct": None,
        "earnings_growth_pct": None,
        "profit_margin_pct": None,
        "operating_margin_pct": None,
        "dividend_yield_pct": None,
        "beta": None,
        "trailing_eps": None,
        "book_value": None,
        "target_mean_price": None,
        "recommendation_key": "",
        "analyst_count": None,
    }


def extract_fundamentals(
    info: dict[str, Any], *, price_hint: Optional[float] = None
) -> dict[str, Any]:
    """Normalize a Yahoo Finance ``info`` dict into a compact, sanitized payload."""
    now = datetime.now(timezone.utc)
    payload = _empty_fundamentals(now)
    if not isinstance(info, dict) or not info:
        payload["error"] = "Yahoo Finance returned no fundamental data."
        return payload

    clustered_name = _clean_text(
        info.get("longName") or info.get("shortName") or "", max_chars=120
    )
    payload["company_name"] = clustered_name
    payload["sector"] = _clean_text(info.get("sector") or "", max_chars=80)
    payload["industry"] = _clean_text(info.get("industry") or "", max_chars=80)
    payload["business_summary"] = _clean_text(
        info.get("longBusinessSummary") or "", max_chars=_MAX_SUMMARY_CHARS
    )
    payload["market_cap"] = _safe_float(info.get("marketCap"))
    payload["trailing_pe"] = _safe_float(info.get("trailingPE"))
    payload["forward_pe"] = _safe_float(info.get("forwardPE"))
    payload["price_to_book"] = _safe_float(info.get("priceToBook"))
    payload["roe_pct"] = _pct(info.get("returnOnEquity"))
    # Yahoo reports debtToEquity directly in percent (e.g. 42.5 = 42.5%).
    payload["debt_to_equity"] = _safe_float(info.get("debtToEquity"))
    payload["revenue_growth_pct"] = _pct(info.get("revenueGrowth"))
    payload["earnings_growth_pct"] = _pct(info.get("earningsGrowth"))
    payload["profit_margin_pct"] = _pct(info.get("profitMargins"))
    payload["operating_margin_pct"] = _pct(info.get("operatingMargins"))
    payload["beta"] = _safe_float(info.get("beta"))
    payload["trailing_eps"] = _safe_float(info.get("trailingEps"))
    payload["book_value"] = _safe_float(info.get("bookValue"))
    payload["target_mean_price"] = _safe_float(info.get("targetMeanPrice"))
    payload["recommendation_key"] = _clean_text(
        str(info.get("recommendationKey") or "").lower(), max_chars=32
    )
    payload["analyst_count"] = _safe_int(info.get("numberOfAnalystOpinions"))

    # Compute dividend yield from dividendRate / price when possible; the raw
    # Yahoo `dividendYield` field has changed units across releases.
    dividend_rate = _safe_float(info.get("dividendRate"))
    if dividend_rate is not None and price_hint is not None and price_hint > 0:
        payload["dividend_yield_pct"] = _round2((dividend_rate / price_hint) * 100.0)
    else:
        raw_yield = _safe_float(info.get("dividendYield"))
        if raw_yield is not None and raw_yield > 0:
            # yfinance >= 0.2.50 returns percent points (e.g. 0.35 = 0.35%);
            # older releases returned a fraction (0.0035). Treat tiny values
            # as fractions and everything else as percent points.
            payload["dividend_yield_pct"] = _round2(
                raw_yield * 100.0 if raw_yield < 0.05 else raw_yield
            )

    core_fields = (
        "trailing_pe",
        "forward_pe",
        "price_to_book",
        "roe_pct",
        "debt_to_equity",
        "revenue_growth_pct",
        "earnings_growth_pct",
        "profit_margin_pct",
        "operating_margin_pct",
    )
    payload["available"] = any(payload.get(k) is not None for k in core_fields)
    if not payload["available"]:
        payload["error"] = "Yahoo Finance returned no usable fundamental metrics."
    return payload


def _title_dedupe_key(title: str) -> str:
    return _TITLE_DEDUPE_RE.sub(" ", title.lower()).strip()[:90]


def _parse_yahoo_news(raw_news: Any, symbol: str) -> list[dict[str, Any]]:
    if not isinstance(raw_news, list):
        return []
    items: list[dict[str, Any]] = []
    for entry in raw_news:
        if not isinstance(entry, dict):
            continue
        content = entry.get("content") if isinstance(entry.get("content"), dict) else None
        if content is not None:
            title_raw = content.get("title")
            provider = content.get("provider")
            publisher_raw = provider.get("displayName") if isinstance(provider, dict) else ""
            canonical = content.get("canonicalUrl")
            click = content.get("clickThroughUrl")
            url_raw = ""
            if isinstance(canonical, dict):
                url_raw = canonical.get("url") or ""
            if not url_raw and isinstance(click, dict):
                url_raw = click.get("url") or ""
            published_raw = (
                content.get("pubDate")
                or content.get("displayTime")
                or content.get("providerPublishTime")
            )
        else:
            title_raw = entry.get("title")
            publisher_raw = entry.get("publisher") or ""
            url_raw = entry.get("link") or entry.get("url") or ""
            published_raw = entry.get("providerPublishTime") or entry.get("published_at")

        title = _clean_text(title_raw, max_chars=_MAX_TITLE_CHARS)
        if not title:
            continue
        items.append(
            {
                "title": title,
                "publisher": _clean_text(publisher_raw, max_chars=60) or "Yahoo Finance",
                "url": _safe_url(url_raw),
                "published_at": _iso(_parse_pub_date(published_raw)),
                "source": "YAHOO_FINANCE",
                "symbol": symbol,
            }
        )
    return items


def parse_google_news_rss(xml_text: str, symbol: str = "") -> list[dict[str, Any]]:
    """Parse Google News RSS XML into normalized news items (no network calls)."""
    if not xml_text or not xml_text.strip():
        return []
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return []
    items: list[dict[str, Any]] = []
    for node in root.iter():
        tag = node.tag.split("}")[-1] if isinstance(node.tag, str) else ""
        if tag != "item":
            continue
        children: dict[str, ET.Element] = {}
        for child in node:
            child_tag = child.tag.split("}")[-1] if isinstance(child.tag, str) else ""
            children[child_tag] = child
        title = _clean_text(children["title"].text if "title" in children else "", max_chars=_MAX_TITLE_CHARS)
        publisher = _clean_text(
            children["source"].text if "source" in children else "", max_chars=60
        )
        if title and publisher and title.endswith(f" - {publisher}"):
            title = title[: -(len(publisher) + 3)].strip()
        if not title:
            continue
        link = children["link"].text if "link" in children else ""
        pub_date = children["pubDate"].text if "pubDate" in children else ""
        items.append(
            {
                "title": title,
                "publisher": publisher or "Google News",
                "url": _safe_url(link),
                "published_at": _iso(_parse_pub_date(pub_date)),
                "source": "GOOGLE_NEWS",
                "symbol": symbol,
            }
        )
        if len(items) >= _MAX_GOOGLE_ITEMS:
            break
    return items


_LOW_VALUE_TITLE_MARKERS: tuple[str, ...] = (
    "share price - live",
    "stock price & chart",
    "stock price & live",
    "share price today",
    "stock price live",
    "live nse:",
)


def _is_low_value_headline(title: str) -> bool:
    lower = title.lower()
    return any(marker in lower for marker in _LOW_VALUE_TITLE_MARKERS)


def merge_and_score_news(
    raw_items: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Dedupe, sort newest-first, cap, and attach deterministic sentiment scores."""
    seen: set[str] = set()
    merged: list[dict[str, Any]] = []
    for item in raw_items:
        if not isinstance(item, dict):
            continue
        title = _clean_text(item.get("title") or "", max_chars=_MAX_TITLE_CHARS)
        if not title or _is_low_value_headline(title):
            continue
        key = _title_dedupe_key(title)
        if not key or key in seen:
            continue
        seen.add(key)
        score, label = score_headline(title)
        merged.append(
            {
                "title": title,
                "publisher": _clean_text(item.get("publisher") or "", max_chars=60),
                "url": _safe_url(item.get("url")),
                "published_at": _iso(_parse_pub_date(item.get("published_at"))),
                "source": str(item.get("source") or ""),
                "sentiment_label": label,
                "sentiment_score": score,
                "high_severity_negative": detect_high_severity_negative(title),
            }
        )

    def _sort_key(item: dict[str, Any]) -> tuple[int, float]:
        dt = _parse_pub_date(item.get("published_at"))
        if dt is None:
            return (1, 0.0)
        return (0, -dt.timestamp())

    merged.sort(key=_sort_key)
    return merged[:_MAX_NEWS_ITEMS]


class StockResearchService:
    """Fetch and cache free fundamentals + news for an Indian equity."""

    def __init__(
        self,
        *,
        ticker_factory: Optional[Callable[[str], Any]] = None,
        client: Optional[httpx.Client] = None,
        timeout: float = 8.0,
        fundamentals_ttl_seconds: float = 21600.0,
        news_ttl_seconds: float = 900.0,
        failure_ttl_seconds: float = 120.0,
        max_cache_entries: int = 256,
    ) -> None:
        self._ticker_factory = ticker_factory
        self._client = client or httpx.Client(
            timeout=timeout,
            follow_redirects=True,
            headers=_GOOGLE_NEWS_HEADERS,
        )
        self._timeout = timeout
        self._fundamentals_ttl = max(0.0, fundamentals_ttl_seconds)
        self._news_ttl = max(0.0, news_ttl_seconds)
        self._failure_ttl = max(0.0, failure_ttl_seconds)
        self._max_cache_entries = max(16, max_cache_entries)
        self._lock = threading.RLock()
        self._fund_cache: dict[tuple[str, str, str], tuple[float, dict[str, Any]]] = {}
        self._news_cache: dict[tuple[str, str, str], tuple[float, dict[str, Any]]] = {}

    # ------------------------------------------------------------------ cache
    def _cache_get(
        self, store: dict[Any, tuple[float, dict[str, Any]]], key: Any
    ) -> Optional[dict[str, Any]]:
        now = time_mod.monotonic()
        with self._lock:
            entry = store.get(key)
            if entry is None:
                return None
            expires_at, payload = entry
            if now > expires_at:
                return None
            # Return a defensive shallow copy so callers cannot mutate the cache.
            return {**payload}

    def _cache_put(
        self,
        store: dict[Any, tuple[float, dict[str, Any]]],
        key: Any,
        payload: dict[str, Any],
        ttl_seconds: float,
    ) -> None:
        with self._lock:
            store[key] = (time_mod.monotonic() + max(0.0, ttl_seconds), {**payload})
            while len(store) > self._max_cache_entries:
                oldest_key = next(iter(store))
                store.pop(oldest_key, None)

    def clear_cache(self) -> None:
        with self._lock:
            self._fund_cache.clear()
            self._news_cache.clear()

    # ---------------------------------------------------------------- tickers
    def _ticker(self, yahoo_symbol: str) -> Any:
        if self._ticker_factory is not None:
            return self._ticker_factory(yahoo_symbol)
        if yf is None:
            raise RuntimeError("yfinance is not installed.")
        return yf.Ticker(yahoo_symbol)

    def _read_info(self, ticker: Any) -> dict[str, Any]:
        get_info = getattr(ticker, "get_info", None)
        if callable(get_info):
            info = get_info()
            if isinstance(info, dict):
                return info
        info_attr = getattr(ticker, "info", None)
        if callable(info_attr):
            info_attr = info_attr()
        return info_attr if isinstance(info_attr, dict) else {}

    # ----------------------------------------------------------- fundamentals
    def get_research(
        self,
        symbol: str,
        exchange: Exchange | str = Exchange.NSE,
        *,
        refresh: bool = False,
        price_hint: Optional[float] = None,
    ) -> dict[str, Any]:
        """Return fundamentals + news + per-source status for an Indian equity."""
        exch = exchange if isinstance(exchange, Exchange) else Exchange(str(exchange).upper())
        clean_symbol, yahoo_symbol, company_name = normalize_symbol(symbol, exch)
        effective_exchange = resolve_exchange(symbol, exch)

        fundamentals = self.get_fundamentals(
            clean_symbol,
            yahoo_symbol,
            effective_exchange,
            refresh=refresh,
            price_hint=price_hint,
        )
        news_payload = self.get_news(
            clean_symbol,
            yahoo_symbol,
            company_name,
            effective_exchange,
            refresh=refresh,
        )
        return {
            "symbol": clean_symbol,
            "exchange": effective_exchange,
            "company_name": company_name,
            "fundamentals": fundamentals,
            "news": news_payload["items"],
            "news_sources": news_payload["sources"],
            "news_fetched_at": news_payload["fetched_at"],
        }

    def get_fundamentals(
        self,
        clean_symbol: str,
        yahoo_symbol: str,
        exchange: Exchange,
        *,
        refresh: bool = False,
        price_hint: Optional[float] = None,
    ) -> dict[str, Any]:
        key = ("fund", clean_symbol, exchange.value)
        if not refresh:
            cached = self._cache_get(self._fund_cache, key)
            if cached is not None:
                return cached

        started = datetime.now(timezone.utc)
        try:
            ticker = self._ticker(yahoo_symbol)
            info = self._read_info(ticker)
            payload = extract_fundamentals(info, price_hint=price_hint)
            payload["as_of"] = _iso(started)
            ttl = self._fundamentals_ttl if payload.get("available") else self._failure_ttl
        except Exception as exc:  # noqa: BLE001 - third-party network/parsing failures
            logger.warning(
                "Fundamentals fetch failed for %s: %s",
                clean_symbol,
                redact_secrets(str(exc)),
            )
            payload = _empty_fundamentals(started, redact_secrets(str(exc))[:240])
            ttl = self._failure_ttl
        self._cache_put(self._fund_cache, key, payload, ttl)
        return {**payload}

    # ------------------------------------------------------------------- news
    def _fetch_google_news_items(
        self, clean_symbol: str, company_name: str
    ) -> list[dict[str, Any]]:
        query = (
            f'"{company_name}" NSE stock'
            if company_name and company_name.upper() != clean_symbol
            else f"{clean_symbol} NSE stock"
        )
        params = {"q": query, "hl": "en-IN", "gl": "IN", "ceid": "IN:en"}
        resp = self._client.get(_GOOGLE_NEWS_RSS_URL, params=params)
        resp.raise_for_status()
        return parse_google_news_rss(resp.text, symbol=clean_symbol)

    def _fetch_yahoo_news_items(
        self, clean_symbol: str, yahoo_symbol: str
    ) -> list[dict[str, Any]]:
        ticker = self._ticker(yahoo_symbol)
        raw_news = getattr(ticker, "news", None)
        if callable(raw_news):
            raw_news = raw_news()
        return _parse_yahoo_news(raw_news, clean_symbol)

    def get_news(
        self,
        clean_symbol: str,
        yahoo_symbol: str,
        company_name: str,
        exchange: Exchange,
        *,
        refresh: bool = False,
    ) -> dict[str, Any]:
        key = ("news", clean_symbol, exchange.value)
        if not refresh:
            cached = self._cache_get(self._news_cache, key)
            if cached is not None:
                return cached

        raw_items: list[dict[str, Any]] = []
        sources: list[dict[str, str]] = []

        try:
            yahoo_items = self._fetch_yahoo_news_items(clean_symbol, yahoo_symbol)
            raw_items.extend(yahoo_items)
            sources.append(
                {
                    "name": "Yahoo Finance news",
                    "status": "OK" if yahoo_items else "UNAVAILABLE",
                    "detail": f"{len(yahoo_items)} headline(s)"
                    if yahoo_items
                    else "No recent articles returned.",
                }
            )
        except Exception as exc:  # noqa: BLE001 - third-party network/parsing failures
            logger.warning(
                "Yahoo news fetch failed for %s: %s",
                clean_symbol,
                redact_secrets(str(exc)),
            )
            sources.append(
                {
                    "name": "Yahoo Finance news",
                    "status": "UNAVAILABLE",
                    "detail": redact_secrets(str(exc))[:160],
                }
            )

        try:
            google_items = self._fetch_google_news_items(clean_symbol, company_name)
            raw_items.extend(google_items)
            sources.append(
                {
                    "name": "Google News RSS",
                    "status": "OK" if google_items else "UNAVAILABLE",
                    "detail": f"{len(google_items)} headline(s)"
                    if google_items
                    else "No recent articles returned.",
                }
            )
        except Exception as exc:  # noqa: BLE001 - third-party network/parsing failures
            logger.warning(
                "Google News RSS fetch failed for %s: %s",
                clean_symbol,
                redact_secrets(str(exc)),
            )
            sources.append(
                {
                    "name": "Google News RSS",
                    "status": "UNAVAILABLE",
                    "detail": redact_secrets(str(exc))[:160],
                }
            )

        items = merge_and_score_news(raw_items)
        if not items:
            for src in sources:
                src["status"] = "UNAVAILABLE"
        payload = {
            "items": items,
            "sources": sources,
            "fetched_at": _iso(datetime.now(timezone.utc)),
        }
        ttl = self._news_ttl if items else self._failure_ttl
        self._cache_put(self._news_cache, key, payload, ttl)
        return {**payload}
