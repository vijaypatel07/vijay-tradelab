from __future__ import annotations

from datetime import datetime

import pandas as pd

from core import market_data


def test_ohlcv_uses_angel_one_and_reports_source(monkeypatch) -> None:
    expected = pd.DataFrame(
        {
            "Open": [1400],
            "High": [1430],
            "Low": [1390],
            "Close": [1420],
            "Volume": [700],
        },
        index=pd.DatetimeIndex(["2025-06-12"], tz=market_data.IST),
    )
    calls = []

    def fake_candles(symbol, interval, start_dt, end_dt):
        calls.append((symbol, interval, start_dt, end_dt))
        return expected

    monkeypatch.setattr(market_data, "_angel_candle_frame", fake_candles)
    monkeypatch.setattr(
        market_data,
        "_nse_get_json",
        lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("NSE must not be used")),
    )

    candles, meta = market_data.fetch_ohlcv(
        "RELIANCE",
        period="1mo",
        interval="1d",
        max_retries=0,
    )

    assert candles["Close"].iloc[0] == 1420
    assert candles["Volume"].iloc[0] == 700
    assert meta["source"] == "ANGEL_SMARTAPI"
    assert meta["error"] == ""
    assert calls[0][0:2] == ("RELIANCE.NS", "1d")


def test_quote_uses_angel_one_payload_and_candle_stats(monkeypatch) -> None:
    daily = pd.DataFrame(
        {
            "Open": [1400, 1420],
            "High": [1430, 1460],
            "Low": [1390, 1410],
            "Close": [1420, 1450],
            "Volume": [700, 800],
        },
        index=pd.DatetimeIndex(["2025-06-12", "2025-06-13"], tz=market_data.IST),
    )
    monkeypatch.setattr(
        market_data,
        "fetch_ohlcv",
        lambda *args, **kwargs: (daily, {"latency_ms": 8, "error": ""}),
    )
    class FakeAngelClient:
        def searchScrip(self, exchange, symbol):
            assert (exchange, symbol) == ("NSE", "RELIANCE")
            return {
                "status": True,
                "data": [{"tradingsymbol": "RELIANCE-EQ", "symboltoken": "2885"}],
            }

        def getMarketData(self, mode, exchange_tokens):
            assert mode == "FULL"
            assert exchange_tokens == {"NSE": ["2885"]}
            return {
                "status": True,
                "data": {
                    "fetched": [
                        {
                            "ltp": 1455,
                            "close": 1440,
                            "high": 1460,
                            "low": 1435,
                            "tradeVolume": "12345",
                        }
                    ]
                },
            }

    client = FakeAngelClient()
    market_data._ANGEL_TOKEN_CACHE.clear()
    monkeypatch.setattr(market_data, "_angel_session", lambda **kwargs: client)
    monkeypatch.setattr(
        market_data,
        "_nse_get_json",
        lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("NSE must not be used")),
    )

    quote = market_data.fetch_quote_snapshot("RELIANCE")

    assert quote["ltp"] == 1455
    assert quote["change"] == 15
    assert quote["volume"] == 12345
    assert quote["source"] == "ANGEL_SMARTAPI"
    assert quote["error"] == ""


def test_angel_one_candle_request_resolves_symbol_and_maps_ohlcv(monkeypatch) -> None:
    class FakeAngelClient:
        def searchScrip(self, exchange, symbol):
            assert (exchange, symbol) == ("NSE", "RELIANCE")
            return {
                "status": True,
                "data": [{"tradingsymbol": "RELIANCE-EQ", "symboltoken": "2885"}],
            }

        def getCandleData(self, params):
            assert params["exchange"] == "NSE"
            assert params["symboltoken"] == "2885"
            assert params["interval"] == "ONE_DAY"
            return {
                "status": True,
                "data": [["2025-06-12T09:15:00+05:30", 1400, 1430, 1390, 1420, 700]],
            }

    client = FakeAngelClient()
    market_data._ANGEL_TOKEN_CACHE.clear()
    monkeypatch.setattr(market_data, "_angel_session", lambda **kwargs: client)

    frame = market_data._angel_candle_frame(
        "RELIANCE",
        "1d",
        datetime(2025, 6, 12, 9, 15, tzinfo=market_data.IST),
        datetime(2025, 6, 12, 15, 30, tzinfo=market_data.IST),
    )

    assert frame.iloc[0].to_dict() == {
        "Open": 1400,
        "High": 1430,
        "Low": 1390,
        "Close": 1420,
        "Volume": 700,
    }


def test_ohlcv_does_not_fall_back_when_angel_one_fails(monkeypatch) -> None:
    monkeypatch.setattr(
        market_data,
        "_angel_candle_frame",
        lambda *args, **kwargs: (_ for _ in ()).throw(RuntimeError("Angel credentials missing")),
    )
    monkeypatch.setattr(
        market_data,
        "_nse_get_json",
        lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("NSE must not be used")),
    )

    candles, meta = market_data.fetch_ohlcv(
        "RELIANCE",
        period="5d",
        interval="5m",
    )

    assert candles.empty
    assert meta["source"] == "ANGEL_SMARTAPI"
    assert meta["period"] == "5d"
    assert "Angel credentials missing" in meta["error"]
