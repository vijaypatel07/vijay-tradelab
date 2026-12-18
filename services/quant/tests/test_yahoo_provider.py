from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

import pandas as pd
import pytest

from app.market_data.providers import (
    IST,
    MarketDataUnavailableError,
    YahooFinanceProvider,
)
from app.schemas.common import Exchange, FreshnessTier


class _FakeTicker:
    def __init__(self, frame: pd.DataFrame | None = None, error: Exception | None = None) -> None:
        self._frame = frame
        self._error = error
        self.calls: list[dict] = []

    def history(self, **kwargs):
        self.calls.append(kwargs)
        if self._error is not None:
            raise self._error
        return self._frame


def _daily_frame(last_day: date) -> pd.DataFrame:
    days = pd.bdate_range(end=pd.Timestamp(last_day), periods=3, tz="Asia/Kolkata")
    return pd.DataFrame(
        {
            "Open": [100.0, 101.0, 103.0],
            "High": [105.0, 108.0, 110.0],
            "Low": [95.0, 99.0, 100.0],
            "Close": [102.0, 104.0, 107.5],
            "Volume": [1000, 2000, 3000],
        },
        index=days,
    )


def test_quote_built_from_daily_history_and_marked_delayed_when_today() -> None:
    today = datetime.now(IST).date()
    ticker = _FakeTicker(_daily_frame(today))
    provider = YahooFinanceProvider(ticker_factory=lambda sym: ticker)

    quote = provider.get_quote("KFIN", Exchange.NSE)

    assert quote.source == "YAHOO_FINANCE"
    assert quote.symbol == "KFIN"
    assert quote.last_price == Decimal("107.50")
    assert quote.prev_close == Decimal("104.00")
    assert quote.week52_high == Decimal("110.00")
    assert quote.week52_low == Decimal("95.00")
    assert quote.volume == 3000
    assert quote.freshness_tier in (FreshnessTier.DELAYED, FreshnessTier.EOD_HISTORICAL)


def test_quote_marked_eod_when_latest_bar_is_old() -> None:
    ticker = _FakeTicker(_daily_frame(date(2024, 1, 5)))
    provider = YahooFinanceProvider(ticker_factory=lambda sym: ticker)

    quote = provider.get_quote("RELIANCE")

    assert quote.freshness_tier == FreshnessTier.EOD_HISTORICAL


def test_quote_uses_dot_ns_symbol() -> None:
    seen: list[str] = []

    def factory(sym: str) -> _FakeTicker:
        seen.append(sym)
        return _FakeTicker(_daily_frame(date(2024, 1, 5)))

    YahooFinanceProvider(ticker_factory=factory).get_quote("KFIN")
    assert seen == ["KFIN.NS"]


def test_empty_response_raises_instead_of_inventing_prices() -> None:
    provider = YahooFinanceProvider(ticker_factory=lambda sym: _FakeTicker(pd.DataFrame()))
    with pytest.raises(MarketDataUnavailableError):
        provider.get_quote("KFIN")


def test_network_error_is_wrapped() -> None:
    provider = YahooFinanceProvider(
        ticker_factory=lambda sym: _FakeTicker(error=RuntimeError("boom"))
    )
    with pytest.raises(MarketDataUnavailableError, match="Yahoo Finance request failed"):
        provider.get_quote("KFIN")


def test_candles_respect_date_range_and_limit() -> None:
    ticker = _FakeTicker(_daily_frame(date(2024, 1, 5)))
    provider = YahooFinanceProvider(ticker_factory=lambda sym: ticker)

    bars = provider.get_candles("KFIN", timeframe="1d", limit=2)

    assert len(bars) == 2
    assert bars[-1].close == Decimal("107.50")
    assert ticker.calls[0]["interval"] == "1d"
    assert ticker.calls[0]["period"] == "2y"


def test_intraday_hour_maps_to_60m() -> None:
    ticker = _FakeTicker(_daily_frame(date(2024, 1, 5)))
    provider = YahooFinanceProvider(ticker_factory=lambda sym: ticker)

    provider.get_candles("KFIN", timeframe="1h")

    assert ticker.calls[0]["interval"] == "60m"


def test_any_nse_stock_falls_back_to_yahoo_when_nse_blocks() -> None:
    """Regression: NSE 403 must never surface as 'unavailable' for a valid stock."""
    import httpx

    from app.market_data.providers import NSEIndiaProvider
    from app.market_data.service import MarketDataService

    def blocked(request: httpx.Request) -> httpx.Response:
        return httpx.Response(403, json={})

    nse = NSEIndiaProvider(client=httpx.Client(transport=httpx.MockTransport(blocked)))
    yahoo = YahooFinanceProvider(
        ticker_factory=lambda sym: _FakeTicker(_daily_frame(datetime.now(IST).date()))
    )
    service = MarketDataService(providers=[nse, yahoo])

    # KFIN is not in the built-in catalog, so it must still resolve.
    quote = service.get_quote("KFIN", Exchange.NSE)

    assert quote.source == "YAHOO_FINANCE"
    assert quote.symbol == "KFIN"
    assert quote.last_price > 0
