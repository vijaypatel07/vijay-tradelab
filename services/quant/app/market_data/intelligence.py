"""Free-tier market intelligence fetchers (Global/Macro, FII/DII, News).

Design guarantees:
- Zero fabricated numbers: unreachable feeds return explicit ``UNAVAILABLE`` status.
- Honest freshness labels: ``DELAYED`` / ``PROVISIONAL_EOD`` / ``UNAVAILABLE``.
- Thread-safe in-memory TTL caching to respect upstream free-tier rate limits.
"""

from __future__ import annotations

import logging
import threading
import time as time_mod
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any, Optional
from urllib.parse import quote_plus

import httpx

logger = logging.getLogger(__name__)

_CACHE_LOCK = threading.Lock()
_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}

_TROY_OZ_TO_GRAMS = 31.1034768

_NSE_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json,text/plain,*/*",
    "Accept-Language": "en-IN,en;q=0.9",
    "Referer": "https://www.nseindia.com/",
}

_GLOBAL_SPEC: tuple[tuple[str, str, str], ...] = (
    # (group, symbol, display_name)
    ("Americas", "^GSPC", "S&P 500"),
    ("Americas", "^IXIC", "NASDAQ Composite"),
    ("Americas", "^DJI", "Dow Jones"),
    ("Europe", "^FTSE", "FTSE 100"),
    ("Europe", "^GDAXI", "DAX"),
    ("Asia", "^N225", "Nikkei 225"),
    ("Asia", "^HSI", "Hang Seng"),
    ("Asia", "^NSEI", "NIFTY 50"),
    ("Macro", "DX-Y.NYB", "US Dollar Index (DXY)"),
    ("Macro", "USDINR=X", "USD / INR"),
    ("Macro", "GC=F", "Gold (USD/oz)"),
    ("Macro", "CL=F", "Crude Oil (WTI)"),
    ("Macro", "^TNX", "US 10Y Yield"),
    ("Macro", "^INDIAVIX", "India VIX"),
)


def _cache_get(key: str) -> Optional[dict[str, Any]]:
    now = time_mod.monotonic()
    with _CACHE_LOCK:
        entry = _CACHE.get(key)
        if entry is None:
            return None
        expires_at, payload = entry
        if now >= expires_at:
            _CACHE.pop(key, None)
            return None
        return payload


def _cache_set(key: str, value: dict[str, Any], ttl_seconds: float) -> None:
    with _CACHE_LOCK:
        _CACHE[key] = (time_mod.monotonic() + ttl_seconds, value)


def _fetch_yf_snapshot(group: str, symbol: str, name: str) -> dict[str, Any]:
    now_iso = datetime.now(timezone.utc).isoformat()
    base = {
        "group": group,
        "symbol": symbol,
        "name": name,
        "price": None,
        "prev_close": None,
        "change": None,
        "change_pct": None,
        "freshness": "UNAVAILABLE",
        "source": "Yahoo Finance",
        "updated_at": now_iso,
    }
    try:
        import os
        import tempfile
        import yfinance as yf

        cache_dir = os.path.join(tempfile.gettempdir(), "py-yfinance")
        os.makedirs(cache_dir, exist_ok=True)
        try:
            yf.set_tz_cache_location(cache_dir)
        except Exception:  # noqa: BLE001
            pass

        hist = yf.Ticker(symbol).history(period="5d", interval="1d", auto_adjust=False)
        if hist is None or hist.empty or "Close" not in hist.columns:
            return base
        closes = hist["Close"].dropna()
        if closes.empty:
            return base
        last = float(closes.iloc[-1])
        prev = float(closes.iloc[-2]) if len(closes) >= 2 else last
        chg = last - prev
        chg_pct = (chg / prev * 100.0) if prev else 0.0
        return {
            **base,
            "price": round(last, 4 if symbol == "USDINR=X" else 2),
            "prev_close": round(prev, 4 if symbol == "USDINR=X" else 2),
            "change": round(chg, 4 if symbol == "USDINR=X" else 2),
            "change_pct": round(chg_pct, 2),
            "freshness": "DELAYED",
        }
    except Exception as exc:  # noqa: BLE001
        logger.debug("Global quote fetch failed for %s: %s", symbol, exc)
        return base


def get_global_macro(*, refresh: bool = False, ttl_seconds: int = 900) -> dict[str, Any]:
    """Fetch delayed global equity indices and macro indicators."""
    cache_key = "global_macro"
    if not refresh:
        cached = _cache_get(cache_key)
        if cached is not None:
            return cached

    results: list[dict[str, Any]] = []
    with ThreadPoolExecutor(max_workers=6) as pool:
        futures = {
            pool.submit(_fetch_yf_snapshot, grp, sym, name): (grp, sym, name)
            for grp, sym, name in _GLOBAL_SPEC
        }
        for fut in as_completed(futures):
            results.append(fut.result())

    order = {sym: idx for idx, (_g, sym, _n) in enumerate(_GLOBAL_SPEC)}
    results.sort(key=lambda r: order.get(str(r["symbol"]), 999))

    # Derive Gold INR / 10g transparently when both GC=F and USDINR=X succeeded.
    by_sym = {r["symbol"]: r for r in results}
    gold_usd = by_sym.get("GC=F")
    usdinr = by_sym.get("USDINR=X")
    if (
        gold_usd
        and usdinr
        and gold_usd["price"] is not None
        and usdinr["price"] is not None
    ):
        g_price = (float(gold_usd["price"]) * float(usdinr["price"]) / _TROY_OZ_TO_GRAMS) * 10.0
        g_prev = (
            (float(gold_usd["prev_close"]) * float(usdinr["prev_close"]) / _TROY_OZ_TO_GRAMS) * 10.0
            if gold_usd["prev_close"] and usdinr["prev_close"]
            else g_price
        )
        g_chg = g_price - g_prev
        g_pct = (g_chg / g_prev * 100.0) if g_prev else 0.0
        results.append(
            {
                "group": "Macro",
                "symbol": "GOLD_INR_10G",
                "name": "Gold INR (per 10g, est.)",
                "price": round(g_price, 2),
                "prev_close": round(g_prev, 2),
                "change": round(g_chg, 2),
                "change_pct": round(g_pct, 2),
                "freshness": "DELAYED",
                "source": "Derived (GC=F × USDINR)",
                "updated_at": datetime.now(timezone.utc).isoformat(),
            }
        )

    groups: dict[str, list[dict[str, Any]]] = {
        "Americas": [],
        "Europe": [],
        "Asia": [],
        "Macro": [],
    }
    for row in results:
        groups.setdefault(str(row["group"]), []).append(row)

    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "freshness": "DELAYED" if any(r["price"] is not None for r in results) else "UNAVAILABLE",
        "disclaimer": (
            "Global indices and macro quotes are delayed (Yahoo Finance). "
            "Gold INR is estimated from international spot Gold USD/oz × USD/INR (excluding local duties/GST)."
        ),
        "groups": groups,
        "items": results,
    }
    _cache_set(cache_key, payload, ttl_seconds)
    return payload


def _parse_num(val: Any) -> Optional[float]:
    if val is None:
        return None
    try:
        cleaned = str(val).replace(",", "").strip()
        if not cleaned:
            return None
        return float(cleaned)
    except (TypeError, ValueError):
        return None


def get_fii_dii_flows(*, refresh: bool = False, ttl_seconds: int = 1800) -> dict[str, Any]:
    """Best-effort provisional EOD FII/DII cash-market activity from NSE public endpoint."""
    cache_key = "fii_dii"
    if not refresh:
        cached = _cache_get(cache_key)
        if cached is not None:
            return cached

    now_iso = datetime.now(timezone.utc).isoformat()
    unavailable = {
        "status": "UNAVAILABLE",
        "freshness": "UNAVAILABLE",
        "source": "NSE India (provisional EOD cash market)",
        "reporting_date": None,
        "fii": None,
        "dii": None,
        "raw": [],
        "note": (
            "NSE provisional FII/DII feed is temporarily unreachable or rate-limited from this host. "
            "No placeholder figures are shown."
        ),
        "fetched_at": now_iso,
    }

    try:
        with httpx.Client(timeout=8.0, follow_redirects=True, headers=_NSE_HEADERS) as client:
            try:
                client.get("https://www.nseindia.in/", headers=_NSE_HEADERS)
            except Exception:  # noqa: BLE001
                pass
            resp = client.get(
                "https://www.nseindia.in/api/fiidiiTradeReact",
                headers=_NSE_HEADERS,
            )
            if resp.status_code != 200:
                _cache_set(cache_key, unavailable, 300)
                return unavailable
            rows = resp.json()
            if not isinstance(rows, list) or not rows:
                _cache_set(cache_key, unavailable, 300)
                return unavailable

        fii_row: Optional[dict[str, Any]] = None
        dii_row: Optional[dict[str, Any]] = None
        rep_date: Optional[str] = None
        parsed_rows: list[dict[str, Any]] = []

        for row in rows:
            if not isinstance(row, dict):
                continue
            cat = str(row.get("category") or "").upper()
            d = str(row.get("date") or "").strip() or None
            if d and rep_date is None:
                rep_date = d
            entry = {
                "category": str(row.get("category") or "").strip(),
                "date": d,
                "buy_value": _parse_num(row.get("buyValue")),
                "sell_value": _parse_num(row.get("sellValue")),
                "net_value": _parse_num(row.get("netValue")),
            }
            parsed_rows.append(entry)
            if "FII" in cat or "FPI" in cat:
                fii_row = entry
            elif "DII" in cat:
                dii_row = entry

        if not fii_row and not dii_row:
            _cache_set(cache_key, unavailable, 300)
            return unavailable

        payload = {
            "status": "OK",
            "freshness": "PROVISIONAL_EOD",
            "source": "NSE India (provisional EOD cash market, ₹ Cr)",
            "reporting_date": rep_date,
            "fii": fii_row,
            "dii": dii_row,
            "raw": parsed_rows,
            "note": (
                "Provisional NSE cash-market figures reported in ₹ Crore. "
                "Not real-time intraday flow data."
            ),
            "fetched_at": now_iso,
        }
        _cache_set(cache_key, payload, ttl_seconds)
        return payload
    except Exception as exc:  # noqa: BLE001
        logger.debug("NSE FII/DII fetch failed: %s", exc)
        _cache_set(cache_key, unavailable, 300)
        return unavailable


def parse_google_news_rss(xml_text: str, limit: int = 20) -> list[dict[str, Any]]:
    """Parse Google News RSS XML safely into normalized news headline dicts."""
    items: list[dict[str, Any]] = []
    if not xml_text or not xml_text.strip():
        return items
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return items

    for node in root.findall(".//item")[: max(1, min(limit, 50))]:
        raw_title = (node.findtext("title") or "").strip()
        link = (node.findtext("link") or "").strip()
        pub_raw = (node.findtext("pubDate") or "").strip()
        source_el = node.find("source")
        publisher = (source_el.text or "").strip() if source_el is not None else ""
        if not raw_title or not link.startswith(("http://", "https://")):
            continue

        # Trim trailing " - Publisher" suffix when present
        title = raw_title
        if publisher and title.endswith(f" - {publisher}"):
            title = title[: -(len(publisher) + 3)].strip()

        pub_iso: Optional[str] = None
        if pub_raw:
            try:
                dt = parsedate_to_datetime(pub_raw)
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
                pub_iso = dt.astimezone(timezone.utc).isoformat()
            except Exception:  # noqa: BLE001
                pub_iso = None

        items.append(
            {
                "title": title[:260],
                "publisher": publisher[:80] or "Google News",
                "url": link,
                "published_at": pub_iso,
                "source": "GOOGLE_NEWS_RSS",
            }
        )
    return items


def get_market_news(
    *,
    query: str = "",
    limit: int = 18,
    refresh: bool = False,
    ttl_seconds: int = 900,
) -> dict[str, Any]:
    """Fetch permitted headline links via Google News RSS (India stocks / NSE)."""
    cleaned_q = query.strip()[:60]
    search_term = (
        f"{cleaned_q} NSE stock India"
        if cleaned_q
        else "NIFTY 500 OR NSE stock market India"
    )
    cache_key = f"news:{search_term.lower()}:{limit}"
    if not refresh:
        cached = _cache_get(cache_key)
        if cached is not None:
            return cached

    url = (
        "https://news.google.com/rss/search?"
        f"q={quote_plus(search_term)}&hl=en-IN&gl=IN&ceid=IN:en"
    )
    now_iso = datetime.now(timezone.utc).isoformat()
    try:
        with httpx.Client(timeout=8.0, follow_redirects=True) as client:
            resp = client.get(
                url,
                headers={"User-Agent": "VijayTradeLab/1.0 (+educational market research)"},
            )
            resp.raise_for_status()
            parsed = parse_google_news_rss(resp.text, limit=limit)
        payload = {
            "status": "OK" if parsed else "EMPTY",
            "query": cleaned_q or "NIFTY 500 / India Market",
            "source": "Google News RSS (links to original publishers)",
            "fetched_at": now_iso,
            "items": parsed,
        }
        _cache_set(cache_key, payload, ttl_seconds)
        return payload
    except Exception as exc:  # noqa: BLE001
        logger.debug("Market news RSS fetch failed: %s", exc)
        return {
            "status": "UNAVAILABLE",
            "query": cleaned_q or "NIFTY 500 / India Market",
            "source": "Google News RSS",
            "fetched_at": now_iso,
            "items": [],
            "note": "News feed is temporarily unreachable.",
        }
