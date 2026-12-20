"""IST trading calendar, NSE/BSE holidays and completed-week helpers."""

from __future__ import annotations

import csv
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from functools import lru_cache
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

try:
    IST: ZoneInfo | timezone = ZoneInfo("Asia/Kolkata")  # type: ignore[name-defined]
except ZoneInfoNotFoundError:  # pragma: no cover - minimal Windows fallback
    from datetime import timezone as _tz

    IST = _tz(timedelta(hours=5, minutes=30), name="IST")

ASSETS_DIR = Path(__file__).resolve().parent / "assets"
DEFAULT_HOLIDAYS_CSV = ASSETS_DIR / "exchange_holidays.csv"


def _parse_hhmm(value: str) -> time:
    hour, minute = str(value).strip().split(":")
    return time(int(hour), int(minute))


@dataclass(frozen=True)
class ExchangeCalendar:
    exchange: str
    holidays: frozenset[date]
    covered_years: frozenset[int]
    market_open: time = time(9, 15)
    market_close: time = time(15, 30)
    close_grace_minutes: int = 15

    # -- coverage -----------------------------------------------------------
    def covers_year(self, year: int) -> bool:
        return year in self.covered_years

    def is_covered(self, day: date) -> bool:
        return self.covers_year(day.year)

    def is_partial_for(self, day: date) -> bool:
        return not self.is_covered(day)

    # -- sessions -----------------------------------------------------------
    def is_trading_day(self, day: date) -> bool:
        if day.weekday() >= 5:
            return False
        if self.covers_year(day.year):
            return day not in self.holidays
        # Unknown year: weekdays-only fallback (callers flag partial coverage).
        return True

    def session_close(self, day: date) -> datetime:
        return datetime.combine(day, self.market_close, tzinfo=IST)

    def session_close_with_grace(self, day: date) -> datetime:
        return self.session_close(day) + timedelta(minutes=self.close_grace_minutes)

    def is_session_complete(self, day: date, now: datetime) -> bool:
        if not self.is_trading_day(day):
            return False
        now_ist = now.astimezone(IST) if now.tzinfo else now.replace(tzinfo=IST)
        return now_ist >= self.session_close_with_grace(day)

    def last_completed_session(self, now: datetime | None = None) -> date:
        """Latest session whose bar is complete as of ``now`` in IST."""
        now_ist = (
            now.astimezone(IST)
            if now is not None and now.tzinfo is not None
            else (now.replace(tzinfo=IST) if now is not None else datetime.now(IST))
        )
        cursor = now_ist.date()
        if self.is_trading_day(cursor) and now_ist >= self.session_close_with_grace(cursor):
            return cursor
        cursor -= timedelta(days=1)
        for _ in range(40):
            if self.is_trading_day(cursor):
                return cursor
            cursor -= timedelta(days=1)
        raise RuntimeError("No trading session found in the last 40 days.")

    @lru_cache(maxsize=16384)
    def last_trading_day_of_week(self, anchor: date) -> date | None:
        """Last scheduled session (Mon-Fri) of the ISO week containing anchor."""
        monday = anchor - timedelta(days=anchor.weekday())
        for offset in range(4, -1, -1):
            candidate = monday + timedelta(days=offset)
            if self.is_trading_day(candidate):
                return candidate
        return None

    def sessions_between(self, start: date, end: date) -> list[date]:
        """Trading sessions in [start, end] (weekday fallback for uncovered years)."""
        if end < start:
            start, end = end, start
        out: list[date] = []
        cursor = start
        while cursor <= end:
            if self.is_trading_day(cursor):
                out.append(cursor)
            cursor += timedelta(days=1)
        return out

    def sessions_distance(self, first: date, second: date) -> int:
        """Absolute number of sessions between two dates (inclusive of later date)."""
        if first == second:
            return 0
        lo, hi = (first, second) if first < second else (second, first)
        # Count sessions strictly after lo up to and including hi.
        count = 0
        cursor = lo + timedelta(days=1)
        while cursor <= hi:
            if self.is_trading_day(cursor):
                count += 1
            cursor += timedelta(days=1)
        return count

    def flags_for(self, day: date) -> tuple[str, ...]:
        return () if self.is_covered(day) else ("holiday_calendar_partial",)


def read_holiday_rows(path: str | Path = DEFAULT_HOLIDAYS_CSV) -> dict[str, list[tuple[date, str]]]:
    rows: dict[str, list[tuple[date, str]]] = {}
    with Path(path).open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        for row in reader:
            exchange = str(row.get("exchange") or "").strip().upper()
            raw_date = str(row.get("date") or "").strip()
            if not exchange or not raw_date:
                continue
            day = date.fromisoformat(raw_date)
            rows.setdefault(exchange, []).append((day, str(row.get("name") or "").strip()))
    return rows


def build_exchange_calendar(
    exchange: str = "NSE",
    *,
    holidays_csv: str | Path = DEFAULT_HOLIDAYS_CSV,
    market_open: str | time = "09:15",
    market_close: str | time = "15:30",
    close_grace_minutes: int = 15,
) -> ExchangeCalendar:
    exch = str(exchange).strip().upper() or "NSE"
    rows = read_holiday_rows(holidays_csv)
    exchange_rows = rows.get(exch, [])
    if not exchange_rows and exch != "NSE":
        # BSE sessions mirror NSE on the overwhelming majority of days; the CSV
        # carries explicit BSE rows, so only fall back when they were not supplied.
        exchange_rows = rows.get("NSE", [])
    holidays = frozenset(day for day, _ in exchange_rows)
    years = frozenset(day.year for day, _ in exchange_rows)
    return ExchangeCalendar(
        exchange=exch,
        holidays=holidays,
        covered_years=years,
        market_open=_parse_hhmm(market_open) if isinstance(market_open, str) else market_open,
        market_close=_parse_hhmm(market_close) if isinstance(market_close, str) else market_close,
        close_grace_minutes=int(close_grace_minutes),
    )


def load_exchange_calendar(
    config,
    exchange: str = "NSE",
) -> ExchangeCalendar:
    """Build a calendar from config, resolving the holidays CSV from the package."""
    path = ASSETS_DIR / "exchange_holidays.csv"
    return build_exchange_calendar(
        exchange,
        holidays_csv=path,
        market_open=config.general.market_open,
        market_close=config.general.market_close,
        close_grace_minutes=config.general.close_grace_minutes,
    )
