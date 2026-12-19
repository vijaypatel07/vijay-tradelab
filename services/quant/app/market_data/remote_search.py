"""Yahoo Finance symbol-search fallback for stocks outside the NSE snapshot / BSE listings."""

from __future__ import annotations

import logging
import threading
import time
from typing import Any, Optional

from app.schemas.common import Exchange
from app.schemas.market import SymbolSearchItem

logger = logging.getLogger(__name__)

_YAHOO_SEARCH_URL = "https://query1.finance.yahoo.com/v1/finance/search"
_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json, text/plain, */*",
}
_TIMEOUT_SECONDS = 3.0
_CACHE_TTL_SECONDS = 300.0
_EMPTY_CACHE_TTL_SECONDS = 60.0
_CACHE_MAX_ENTRIES = 256
_ALLOWED_TYPES = {"EQUITY", "ETF", "INDEX"}

_lock = threading.RLock()
_cache: dict[str, tuple[float, list[SymbolSearchItem]]] = {}


def parse_yahoo_search_payload(
    payload: dict[str, Any],
    *,
    exchange: Exchange = Exchange.NSE,
    limit: int = 20,
) -> list[SymbolSearchItem]:
    """Convert Yahoo Finance search quotes into normalized NSE/BSE search items."""
    quotes = payload.get("quotes")
    if not isinstance(quotes, list):
        return []

    parsed: list[SymbolSearchItem] = []
    for raw in quotes:
        if not isinstance(raw, dict):
            continue
        quote_type = str(raw.get("quoteType") or "").upper()
        if quote_type not in _ALLOWED_TYPES:
            continue
        yahoo_symbol = str(raw.get("symbol") or "").strip().upper()
        if not yahoo_symbol or "=" in yahoo_symbol or " " in yahoo_symbol:
            continue

        if yahoo_symbol.endswith(".NS"):
            symbol = yahoo_symbol[:-3]
            item_exchange = Exchange.NSE
        elif yahoo_symbol.endswith(".BO"):
            symbol = yahoo_symbol[:-3]
            item_exchange = Exchange.BSE
        elif yahoo_symbol.startswith("^") or quote_type == "INDEX":
            symbol = yahoo_symbol
            item_exchange = (
                Exchange.BSE
                if "SENSEX" in symbol or symbol == "^BSESN"
                else Exchange.NSE
            )
        else:
            # Skip foreign listings; the app trades Indian equities/indices.
            continue

        if not symbol:
            continue
        company_name = str(
            raw.get("longname") or raw.get("shortname") or symbol
        ).strip() or symbol
        sector = str(
            raw.get("industryDisp")
            or raw.get("industry")
            or raw.get("sectorDisp")
            or raw.get("sector")
            or "Equity"
        ).strip()
        parsed.append(
            SymbolSearchItem(
                symbol=symbol,
                exchange=item_exchange,
                company_name=company_name,
                sector=sector,
                index_universe="",
            )
        )

    # Keep requested-exchange listings first, then deduplicate by ticker.
    parsed.sort(key=lambda item: 0 if item.exchange == exchange else 1)
    seen: set[str] = set()
    unique: list[SymbolSearchItem] = []
    for item in parsed:
        if item.symbol in seen:
            continue
        seen.add(item.symbol)
        unique.append(item)
        if len(unique) >= max(1, limit):
            break
    return unique


def _fetch_yahoo(query: str, exchange: Exchange, limit: int) -> list[SymbolSearchItem]:
    try:
        import httpx

        params = {
            "q": query,
            "quotesCount": str(min(max(limit * 2, 10), 30)),
            "newsCount": "0",
            "listsCount": "0",
            "enableFuzzyQuery": "true",
        }
        with httpx.Client(
            timeout=_TIMEOUT_SECONDS, headers=_HEADERS, follow_redirects=True
        ) as client:
            response = client.get(_YAHOO_SEARCH_URL, params=params)
            response.raise_for_status()
            payload = response.json()
        return parse_yahoo_search_payload(
            payload if isinstance(payload, dict) else {},
            exchange=exchange,
            limit=limit,
        )
    except Exception as exc:  # network/parse failures fall back to local results
        logger.debug("Yahoo symbol search failed for %r: %s", query, exc)
        return []


def search_yahoo_symbols(
    query: str,
    exchange: Exchange = Exchange.NSE,
    limit: int = 20,
) -> list[SymbolSearchItem]:
    """Search Yahoo Finance (cached) for Indian stocks/indices."""
    trimmed = query.strip()
    if not trimmed:
        return []
    cache_key = f"{exchange.value}|{trimmed.lower()}"
    now = time.monotonic()
    with _lock:
        cached = _cache.get(cache_key)
        if cached is not None and now <= cached[0]:
            return list(cached[1][:limit])

    items = _fetch_yahoo(trimmed, exchange, limit)
    ttl = _CACHE_TTL_SECONDS if items else _EMPTY_CACHE_TTL_SECONDS
    with _lock:
        if len(_cache) >= _CACHE_MAX_ENTRIES:
            _cache.clear()
        _cache[cache_key] = (now + ttl, list(items))
    return items
