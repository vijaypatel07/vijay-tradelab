from __future__ import annotations

from datetime import date
from decimal import Decimal

import httpx
import pytest

from app.market_data.providers import MarketDataUnavailableError, NSEIndiaProvider
from app.schemas.common import Exchange, FreshnessTier


def _client(payloads: dict[str, dict]) -> httpx.Client:
    def handle(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/":
            return httpx.Response(200, json={})
        return httpx.Response(200, json=payloads[request.url.path])

    return httpx.Client(transport=httpx.MockTransport(handle))


def test_nse_quote_uses_public_quote_payload() -> None:
    provider = NSEIndiaProvider(
        client=_client(
            {
                "/api/quote-equity": {
                    "info": {"companyName": "Reliance Industries"},
                    "metadata": {"lastUpdateTime": "13-Jun-2025 15:30:00"},
                    "priceInfo": {
                        "lastPrice": 1450.0,
                        "previousClose": 1440.0,
                        "open": 1445.0,
                        "intraDayHighLow": {"max": 1460.0, "min": 1435.0},
                        "weekHighLow": {"max": 1600.0, "min": 1200.0},
                    },
                    "marketDeptOrderBook": {
                        "tradeInfo": {"totalTradedVolume": "12345"}
                    },
                }
            }
        )
    )

    quote = provider.get_quote("RELIANCE")

    assert quote.source == "NSE_INDIA"
    assert quote.exchange == Exchange.NSE
    assert quote.last_price == Decimal("1450.00")
    assert quote.prev_close == Decimal("1440.00")
    assert quote.volume == 12345
    assert quote.week52_high == Decimal("1600.00")
    assert quote.freshness_tier == FreshnessTier.EOD_HISTORICAL


def test_nse_daily_history_parses_rows_and_rejects_intraday() -> None:
    provider = NSEIndiaProvider(
        client=_client(
            {
                "/api/historical/cm/equity": {
                    "data": [
                        {
                            "CH_TIMESTAMP": "12-Jun-2025",
                            "CH_OPENING_PRICE": 1400,
                            "CH_TRADE_HIGH_PRICE": 1430,
                            "CH_TRADE_LOW_PRICE": 1390,
                            "CH_CLOSING_PRICE": 1420,
                            "CH_TOT_TRADED_QTY": 700,
                        },
                        {
                            "CH_TIMESTAMP": "13-Jun-2025",
                            "CH_OPENING_PRICE": 1420,
                            "CH_TRADE_HIGH_PRICE": 1460,
                            "CH_TRADE_LOW_PRICE": 1410,
                            "CH_CLOSING_PRICE": 1450,
                            "CH_TOT_TRADED_QTY": 800,
                        },
                    ]
                }
            }
        )
    )

    bars = provider.get_candles(
        "RELIANCE",
        start_date=date(2025, 6, 13),
        end_date=date(2025, 6, 13),
        limit=10,
    )

    assert len(bars) == 1
    assert bars[0].close == Decimal("1450.00")
    assert bars[0].volume == 800
    with pytest.raises(MarketDataUnavailableError, match="daily candles only"):
        provider.get_candles("RELIANCE", timeframe="5m")


def test_nse_public_feed_reports_exchange_scope() -> None:
    provider = NSEIndiaProvider(client=_client({}))

    with pytest.raises(MarketDataUnavailableError, match="does not provide BSE"):
        provider.get_quote("RELIANCE", Exchange.BSE)


def test_nse_public_feed_supports_nse_index_quotes() -> None:
    provider = NSEIndiaProvider(
        client=_client(
            {
                "/api/allIndices": {
                    "data": [
                        {
                            "index": "NIFTY 50",
                            "last": 25000,
                            "previousClose": 24900,
                            "open": 24950,
                            "high": 25100,
                            "low": 24800,
                        }
                    ]
                }
            }
        )
    )

    quote = provider.get_quote("^NSEI")

    assert quote.company_name == "NIFTY 50"
    assert quote.last_price == Decimal("25000.00")
    assert quote.source == "NSE_INDIA"


def test_nse_public_feed_refreshes_session_on_403() -> None:
    calls = {"root": 0, "quote": 0}

    def handle(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/":
            calls["root"] += 1
            return httpx.Response(200, json={})
        calls["quote"] += 1
        if calls["quote"] == 1:
            return httpx.Response(403, json={})
        return httpx.Response(
            200,
            json={
                "info": {"companyName": "BSE Limited"},
                "metadata": {"lastUpdateTime": "13-Jun-2025 15:30:00"},
                "priceInfo": {"lastPrice": 2500.0, "previousClose": 2480.0, "open": 2490.0},
            },
        )

    provider = NSEIndiaProvider(client=httpx.Client(transport=httpx.MockTransport(handle)))
    quote = provider.get_quote("BSE")

    assert quote.last_price == Decimal("2500.00")
    assert calls["root"] == 2
    assert calls["quote"] == 2


def test_nse_weekly_history_resamples_daily_bars() -> None:
    provider = NSEIndiaProvider(
        client=_client(
            {
                "/api/historical/cm/equity": {
                    "data": [
                        {
                            "CH_TIMESTAMP": "09-Jun-2025",
                            "CH_OPENING_PRICE": 100,
                            "CH_TRADE_HIGH_PRICE": 110,
                            "CH_TRADE_LOW_PRICE": 95,
                            "CH_CLOSING_PRICE": 105,
                            "CH_TOT_TRADED_QTY": 100,
                        },
                        {
                            "CH_TIMESTAMP": "13-Jun-2025",
                            "CH_OPENING_PRICE": 106,
                            "CH_TRADE_HIGH_PRICE": 120,
                            "CH_TRADE_LOW_PRICE": 90,
                            "CH_CLOSING_PRICE": 115,
                            "CH_TOT_TRADED_QTY": 250,
                        },
                        {
                            "CH_TIMESTAMP": "16-Jun-2025",
                            "CH_OPENING_PRICE": 116,
                            "CH_TRADE_HIGH_PRICE": 125,
                            "CH_TRADE_LOW_PRICE": 112,
                            "CH_CLOSING_PRICE": 122,
                            "CH_TOT_TRADED_QTY": 300,
                        },
                    ]
                }
            }
        )
    )

    bars = provider.get_candles("VBL", timeframe="1wk")

    assert len(bars) == 2
    assert bars[0].open == Decimal("100.00")
    assert bars[0].high == Decimal("120.00")
    assert bars[0].low == Decimal("90.00")
    assert bars[0].close == Decimal("115.00")
    assert bars[0].volume == 350
    assert bars[1].close == Decimal("122.00")
