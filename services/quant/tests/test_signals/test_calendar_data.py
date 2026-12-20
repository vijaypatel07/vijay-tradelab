from __future__ import annotations

import math
from datetime import date, datetime

import numpy as np
import pandas as pd
import pytest

from signals.calendar import (
    IST,
    ExchangeCalendar,
    build_exchange_calendar,
    load_exchange_calendar,
)
from signals.config import load_config
from signals.data import (
    BarCache,
    CachedMarketData,
    DataUnavailableError,
    UnknownEarningsCalendar,
    YFinanceEarningsCalendar,
    YFinanceProvider,
    normalize_daily_frame,
    to_weekly,
    to_yahoo_ticker,
)
from signals.models import EARNINGS_KNOWN, EARNINGS_UNKNOWN
from signals.prepared import prepare_symbol


def _daily_frame(dates: pd.DatetimeIndex, start: float = 100.0) -> pd.DataFrame:
    n = len(dates)
    close = np.arange(n, dtype=float) + start
    frame = pd.DataFrame(
        {
            "open": close - 0.5,
            "high": close + 1.0,
            "low": close - 1.0,
            "close": close,
            "volume": 1000.0 + np.arange(n),
        },
        index=dates,
    )
    frame.index.name = "date"
    return frame


def test_to_yahoo_ticker_and_symbol_clean() -> None:
    assert to_yahoo_ticker("RELIANCE") == "RELIANCE.NS"
    assert to_yahoo_ticker("RELIANCE", "BSE") == "RELIANCE.BO"
    assert to_yahoo_ticker("^NSEI") == "^NSEI"


def test_normalize_daily_frame_handles_multiindex_tz_and_bad_rows() -> None:
    idx = pd.date_range("2025-01-06", periods=5, freq="B", tz="Asia/Kolkata")
    raw = pd.DataFrame(
        {
            "Open": [10.0, 11.0, np.nan, 13.0, -1.0],
            "High": [11.0, 12.0, 13.0, 14.0, 15.0],
            "Low": [9.0, 10.0, 11.0, 12.0, 13.0],
            "Close": [10.5, 11.5, 12.5, 13.5, 14.5],
            "Volume": [100.0, np.nan, 300.0, 400.0, 500.0],
            "Adj Close": [10.4, 11.4, 12.4, 13.4, 14.4],
        },
        index=idx,
    )
    raw.columns = pd.MultiIndex.from_product([raw.columns, ["TEST.NS"]])
    out = normalize_daily_frame(raw)
    assert list(out.columns) == ["open", "high", "low", "close", "volume"]
    assert out.index.tz is None
    # NaN open row and negative open row dropped; a NaN volume becomes 0
    assert len(out) == 3
    assert out.iloc[0]["close"] == pytest.approx(10.5)
    assert out.iloc[0]["volume"] == 100.0
    assert out.iloc[1]["volume"] == 0.0


def test_calendar_holiday_and_session_completion() -> None:
    cal = ExchangeCalendar(
        "NSE",
        holidays=frozenset({date(2025, 1, 10)}),
        covered_years=frozenset({2025}),
        close_grace_minutes=15,
    )
    assert not cal.is_trading_day(date(2025, 1, 10))  # Friday holiday
    assert cal.last_trading_day_of_week(date(2025, 1, 8)) == date(2025, 1, 9)
    assert cal.last_trading_day_of_week(date(2025, 11, 8))  # normal week -> Friday
    # 15:40 IST is before close + 15 min grace -> previous session (Friday Jan 3)
    before = datetime(2025, 1, 6, 15, 40, tzinfo=IST)
    after = datetime(2025, 1, 6, 15, 46, tzinfo=IST)
    assert cal.last_completed_session(before) == date(2025, 1, 3)
    assert cal.last_completed_session(after) == date(2025, 1, 6)
    assert cal.is_session_complete(date(2025, 1, 6), before) is False
    assert cal.is_session_complete(date(2025, 1, 6), after) is True


def test_calendar_partial_coverage_flags_and_week_fallback() -> None:
    cal = ExchangeCalendar("NSE", holidays=frozenset(), covered_years=frozenset({2025}))
    assert not cal.is_partial_for(date(2025, 6, 2))
    assert cal.is_partial_for(date(2026, 1, 5))
    assert cal.flags_for(date(2026, 1, 5)) == ("holiday_calendar_partial",)
    assert cal.last_trading_day_of_week(date(2026, 1, 5)) == date(2026, 1, 9)


def test_build_exchange_calendar_from_csv(tmp_path) -> None:
    csv = tmp_path / "holidays.csv"
    csv.write_text(
        "exchange,date,name\nNSE,2025-01-10,Test Holiday\nBSE,2025-01-10,Test Holiday\n",
        encoding="utf-8",
    )
    nse = build_exchange_calendar("NSE", holidays_csv=csv)
    bse = build_exchange_calendar("BSE", holidays_csv=csv)
    assert date(2025, 1, 10) in nse.holidays
    assert date(2025, 1, 10) in bse.holidays
    assert nse.is_trading_day(date(2025, 1, 9))
    assert "holiday_calendar_partial" not in load_exchange_calendar(load_config()).flags_for(date(2025, 1, 6))


def test_weekly_resampling_uses_only_completed_weeks() -> None:
    cfg = load_config()
    cal = ExchangeCalendar(
        "NSE",
        holidays=frozenset({date(2025, 1, 10)}),
        covered_years=frozenset({2025}),
    )
    dates = pd.DatetimeIndex(
        [d for d in pd.bdate_range("2025-01-06", "2025-01-17") if d.date() != date(2025, 1, 10)]
    )
    frame = _daily_frame(dates)
    weekly = to_weekly(frame, cal)
    assert len(weekly) == 2
    first = weekly.iloc[0]
    assert first["available_from"] == date(2025, 1, 9)  # Thursday
    assert first["close"] == pytest.approx(frame.loc["2025-01-09", "close"])
    assert weekly.iloc[1]["available_from"] == date(2025, 1, 17)

    prepared = prepare_symbol("TEST", frame, "swing", cfg, cal)
    assert prepared.weekly_pos_for(date(2025, 1, 8)) is None       # before week completes
    assert prepared.weekly_pos_for(date(2025, 1, 9)) == 0         # Thursday close completes week
    assert prepared.weekly_pos_for(date(2025, 1, 16)) == 0        # current week still forming
    assert prepared.weekly_pos_for(date(2025, 1, 17)) == 1


class _FakeProvider:
    def __init__(self, frames: dict[str, pd.DataFrame]) -> None:
        self.frames = frames
        self.calls: list[tuple[str, date, date]] = []

    def get_daily(self, ticker: str, start: date, end: date) -> pd.DataFrame:
        self.calls.append((ticker, start, end))
        frame = self.frames[ticker]
        mask = (frame.index >= pd.Timestamp(start)) & (frame.index <= pd.Timestamp(end))
        return frame.loc[mask].copy()


def test_bar_cache_and_incremental_cached_provider(tmp_path) -> None:
    dates = pd.bdate_range("2025-01-06", periods=10)
    full = _daily_frame(dates)
    cache = BarCache(tmp_path / "cache.sqlite")
    cache.write("TEST.NS", full.iloc[:5])
    provider = _FakeProvider({"TEST.NS": full})
    cached = CachedMarketData(provider, cache)
    out = cached.get_daily("TEST.NS", dates[0].date(), dates[9].date())
    assert len(out) == 10
    assert len(provider.calls) == 1
    assert provider.calls[0][1] == date(2025, 1, 11)  # fetched only the missing tail
    assert provider.calls[0][2] == dates[9].date()

    offline = cached.get_daily("TEST.NS", dates[0].date(), dates[9].date(), offline=True)
    assert len(offline) == 10
    with pytest.raises(DataUnavailableError):
        cached.get_daily("MISSING.NS", dates[0].date(), dates[9].date(), offline=True)
    cache.close()


def test_cached_provider_degrades_to_cached_on_fetch_failure(tmp_path) -> None:
    dates = pd.bdate_range("2025-01-06", periods=8)
    cached_frame = _daily_frame(dates)[:6]

    class FailingProvider:
        def get_daily(self, ticker: str, start: date, end: date) -> pd.DataFrame:
            raise RuntimeError("network down")

    cache = BarCache(tmp_path / "cache.sqlite")
    cache.write("TEST.NS", cached_frame)
    cached = CachedMarketData(FailingProvider(), cache)
    out = cached.get_daily("TEST.NS", dates[0].date(), dates[7].date())
    assert len(out) == 6
    cache.close()


class _FakeTicker:
    def __init__(self, raw: pd.DataFrame | None = None, earnings: pd.DataFrame | None = None, fail: bool = False) -> None:
        self.raw = raw
        self.earnings = earnings
        self.fail = fail
        self.calls: list[dict] = []
        self.earnings_calls = 0

    def history(self, **kwargs):
        self.calls.append(kwargs)
        if self.fail:
            raise RuntimeError("upstream failed")
        return self.raw

    def get_earnings_dates(self, limit: int = 60):
        self.earnings_calls += 1
        if self.fail:
            raise RuntimeError("upstream failed")
        return self.earnings


def test_yfinance_provider_requests_adjusted_daily_history() -> None:
    dates = pd.bdate_range("2025-02-03", periods=4)
    raw = _daily_frame(dates, start=500.0)
    ticker = _FakeTicker(raw=raw)
    provider = YFinanceProvider(ticker_factory=lambda _: ticker, retries=1)
    out = provider.get_daily("TEST.NS", date(2025, 2, 3), date(2025, 2, 6))
    assert len(out) == 4
    assert ticker.calls[0]["auto_adjust"] is True
    assert ticker.calls[0]["interval"] == "1d"
    assert ticker.calls[0]["start"] == "2025-02-03"
    assert ticker.calls[0]["end"] == "2025-02-07"


def test_earnings_calendar_known_unknown_and_cache() -> None:
    idx = pd.to_datetime(["2025-06-01", "2025-09-01"]).tz_localize("Asia/Kolkata")
    ticker = _FakeTicker(earnings=pd.DataFrame({"EPS Estimate": [1.0, 2.0]}, index=idx))
    cal = YFinanceEarningsCalendar(ticker_factory=lambda _: ticker, cache_ttl_seconds=999.0)
    first = cal.get_earnings_info("TEST", "TEST.NS")
    second = cal.get_earnings_info("TEST", "TEST.NS")
    assert first.status == EARNINGS_KNOWN
    assert first.dates == (date(2025, 6, 1), date(2025, 9, 1))
    assert ticker.earnings_calls == 1
    assert second == first
    failing = YFinanceEarningsCalendar(ticker_factory=lambda _: _FakeTicker(fail=True))
    info = failing.get_earnings_info("TEST", "TEST.NS")
    assert info.status == EARNINGS_UNKNOWN
    assert "results_calendar_unknown" in info.flags
    unknown = UnknownEarningsCalendar().get_earnings_info("TEST", "TEST.NS")
    assert unknown.status == EARNINGS_UNKNOWN


def test_prepare_symbol_drops_non_session_placeholder_bars() -> None:
    cfg = load_config()
    dates = pd.bdate_range("2024-01-01", periods=5)
    frame = _daily_frame(dates)
    # Simulate a Yahoo flat, zero-volume placeholder row landing on a holiday.
    holiday = date(2024, 1, 3)
    ts = pd.Timestamp(holiday)
    frame.loc[ts, ["open", "high", "low"]] = frame.at[ts, "close"]
    frame.at[ts, "volume"] = 0.0
    cal = ExchangeCalendar(
        exchange="NSE",
        holidays=frozenset({holiday}),
        covered_years=frozenset({2024}),
    )
    prep = prepare_symbol("TEST", frame, "swing", cfg, cal)
    kept = [d.date() for d in prep.d.dates]
    assert holiday not in kept
    assert kept == [date(2024, 1, 1), date(2024, 1, 2), date(2024, 1, 4), date(2024, 1, 5)]
    # Weekly bar aggregates only the four real sessions and completes on Friday.
    assert len(prep.w.close) == 1
    assert prep.w.available_from[0] == date(2024, 1, 5)


def test_shipped_holiday_csv_excludes_known_index_data_gap_days() -> None:
    # These were trading sessions in the stock data; ^NSEI simply lacked rows.
    cfg = load_config()
    cal = load_exchange_calendar(cfg, "NSE")
    for day in (date(2016, 1, 1), date(2016, 8, 12), date(2018, 1, 1), date(2019, 1, 1)):
        assert cal.is_trading_day(day), day
    assert not cal.is_trading_day(date(2026, 1, 15))
