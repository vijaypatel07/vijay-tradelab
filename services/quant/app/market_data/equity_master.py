"""NSE equity master list (all listed symbols) with bundled snapshot + periodic refresh.

The bundled CSV is a snapshot of NSE's public ``EQUITY_L.csv`` file so search works
offline and on first request without waiting for the exchange. A background refresh
updates the in-memory list when the snapshot is older than the TTL.
"""

from __future__ import annotations

import csv
import io
import logging
import os
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)

NSE_EQUITY_MASTER_URL = "https://archives.nseindia.com/content/equities/EQUITY_L.csv"
_BUNDLED_PATH = Path(__file__).with_name("nse_equity_master.csv")
_REFRESH_TTL_SECONDS = 24 * 3600
_RETRY_AFTER_FAILURE_SECONDS = 3600
_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "text/csv,application/octet-stream,*/*",
    "Referer": "https://www.nseindia.com/",
}


@dataclass(frozen=True, slots=True)
class EquityMasterEntry:
    symbol: str
    company_name: str
    series: str = "EQ"
    isin: str = ""


_lock = threading.RLock()
_entries: Optional[tuple[EquityMasterEntry, ...]] = None
_next_refresh_at: float = 0.0
_refreshing = False


def parse_equity_master_csv(text: str) -> tuple[EquityMasterEntry, ...]:
    """Parse NSE's EQUITY_L.csv into deduplicated entries (tolerant to header spacing)."""
    cleaned_text = text.lstrip("\ufeff")
    reader = csv.DictReader(io.StringIO(cleaned_text))
    entries: list[EquityMasterEntry] = []
    seen: set[str] = set()
    for row in reader:
        normalized = {
            (key or "").strip().upper(): (value or "").strip()
            for key, value in row.items()
        }
        symbol = normalized.get("SYMBOL", "").upper()
        company_name = normalized.get("NAME OF COMPANY", "")
        if not symbol or not company_name or symbol in seen:
            continue
        seen.add(symbol)
        entries.append(
            EquityMasterEntry(
                symbol=symbol,
                company_name=company_name,
                series=normalized.get("SERIES", "EQ") or "EQ",
                isin=normalized.get("ISIN NUMBER", ""),
            )
        )
    return tuple(entries)


def _read_bundled() -> tuple[EquityMasterEntry, ...]:
    try:
        return parse_equity_master_csv(_BUNDLED_PATH.read_text(encoding="utf-8-sig"))
    except OSError as exc:
        logger.warning("Bundled NSE equity master unavailable: %s", exc)
        return ()


def _refresh_now() -> None:
    """Fetch the live NSE master list and swap it in if it looks sane."""
    global _entries, _next_refresh_at, _refreshing
    try:
        import httpx

        with httpx.Client(
            timeout=10.0, headers=_HEADERS, follow_redirects=True
        ) as client:
            response = client.get(NSE_EQUITY_MASTER_URL)
            response.raise_for_status()
            parsed = parse_equity_master_csv(response.text)
        if len(parsed) < 500:
            raise ValueError(f"unexpectedly short CSV ({len(parsed)} rows)")
        with _lock:
            _entries = parsed
            _next_refresh_at = time.monotonic() + _REFRESH_TTL_SECONDS
        logger.info("Refreshed NSE equity master: %d symbols", len(parsed))
    except Exception as exc:  # network/parse errors must never break search
        logger.debug("NSE equity master refresh skipped: %s", exc)
        with _lock:
            _next_refresh_at = time.monotonic() + _RETRY_AFTER_FAILURE_SECONDS
    finally:
        with _lock:
            _refreshing = False


def _maybe_schedule_refresh() -> None:
    global _refreshing
    if os.environ.get("VTL_DISABLE_EQUITY_MASTER_REFRESH") == "1":
        return
    with _lock:
        if _refreshing or time.monotonic() < _next_refresh_at:
            return
        _refreshing = True
    threading.Thread(
        target=_refresh_now, name="nse-equity-master-refresh", daemon=True
    ).start()


def get_equity_master() -> tuple[EquityMasterEntry, ...]:
    """Return all NSE-listed equities from the bundled snapshot (refresh in background)."""
    global _entries, _next_refresh_at
    with _lock:
        if _entries is None:
            _entries = _read_bundled()
            _next_refresh_at = time.monotonic() + _REFRESH_TTL_SECONDS
        entries = _entries
    _maybe_schedule_refresh()
    return entries
