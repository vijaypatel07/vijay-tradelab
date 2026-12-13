from __future__ import annotations

import pandas as pd

from core import market_data


def test_nse_public_daily_history_converts_rows(monkeypatch) -> None:
    def fake_get_json(path: str, params: dict[str, str]) -> dict:
        assert path == "/api/historical/cm/equity"
        assert params["symbol"] == "RELIANCE"
        return {
            "data": [
                {
                    "CH_TIMESTAMP": "12-Jun-2025",
                    "CH_OPENING_PRICE": 1400,
                    "CH_TRADE_HIGH_PRICE": 1430,
                    "CH_TRADE_LOW_PRICE": 1390,
                    "CH_CLOSING_PRICE": 1420,
                    "CH_TOT_TRADED_QTY": 700,
                }
            ]
        }

    monkeypatch.setattr(market_data, "_nse_get_json", fake_get_json)

    candles, meta = market_data.fetch_ohlcv(
        "RELIANCE",
        period="1mo",
        interval="1d",
        max_retries=0,
    )

    assert not candles.empty
    assert candles["Close"].iloc[0] == 1420
    assert candles["Volume"].iloc[0] == 700
    assert meta["source"] == "NSE_INDIA"
    assert meta["error"] == ""


def test_nse_quote_prefers_public_ltp_and_daily_stats(monkeypatch) -> None:
    daily = pd.DataFrame(
        {
            "Open": [1400, 1420],
            "High": [1430, 1460],
            "Low": [1390, 1410],
            "Close": [1420, 1450],
            "Volume": [700, 800],
        },
        index=pd.DatetimeIndex(["2025-06-12", "2025-06-13"]),
    )
    monkeypatch.setattr(
        market_data,
        "fetch_ohlcv",
        lambda *args, **kwargs: (daily, {"latency_ms": 8, "error": ""}),
    )
    monkeypatch.setattr(
        market_data,
        "_nse_get_json",
        lambda *args, **kwargs: {
            "priceInfo": {
                "lastPrice": 1455,
                "previousClose": 1440,
                "intraDayHighLow": {"max": 1460, "min": 1435},
            },
            "marketDeptOrderBook": {"tradeInfo": {"totalTradedVolume": "12345"}},
        },
    )

    quote = market_data.fetch_quote_snapshot("RELIANCE")

    assert quote["ltp"] == 1455
    assert quote["change"] == 15
    assert quote["volume"] == 12345
    assert quote["source"] == "NSE_INDIA"
    assert quote["error"] == ""


def test_nse_feed_explicitly_rejects_intraday_history() -> None:
    candles, meta = market_data.fetch_ohlcv(
        "RELIANCE",
        period="5d",
        interval="5m",
    )

    assert candles.empty
    assert meta["source"] == "NSE_INDIA"
    assert "daily only" in meta["error"]
