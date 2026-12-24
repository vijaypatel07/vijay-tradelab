"""Unit tests for the daily swing & positional screens engine."""

from __future__ import annotations

from datetime import date, timedelta

import numpy as np
import pandas as pd

from app.quant import screens


def _make_frame(
    closes: list[float],
    *,
    highs: list[float] | None = None,
    lows: list[float] | None = None,
    volumes: list[float] | None = None,
) -> pd.DataFrame:
    n = len(closes)
    start = date(2025, 1, 1)
    dates: list[str] = []
    d = start
    while len(dates) < n:
        if d.weekday() < 5:
            dates.append(d.isoformat())
        d += timedelta(days=1)
    c = np.array(closes, dtype=float)
    h = np.array(highs, dtype=float) if highs is not None else c + 0.1
    l = np.array(lows, dtype=float) if lows is not None else c - 0.1
    v = np.array(volumes, dtype=float) if volumes is not None else np.full(n, 1_000_000.0)
    return pd.DataFrame(
        {"open": c, "high": h, "low": l, "close": c, "volume": v},
        index=dates,
    )


def _uptrend_frame(n: int = 320, start: float = 100.0, step: float = 0.6) -> pd.DataFrame:
    closes = [start + i * step for i in range(n)]
    return _make_frame(closes)


def test_compute_stock_metrics_detects_stage2_breakout_and_highs() -> None:
    df = _uptrend_frame()
    m = screens.compute_stock_metrics(
        "UPCO", df, company_name="Up Co", industry="Industrials", cap_tier="Nifty 500"
    )
    assert m is not None
    assert m["stage"] == 2
    assert m["stage2"] is True
    assert m["stage2_since"] is not None
    assert m["breakout_55d"] is True
    assert m["touched_52w_high"] is True
    assert m["near_52w_high"] is True
    assert m["return_3m_pct"] is not None and m["return_3m_pct"] > 0
    assert m["vcp_contractions"] >= 0
    assert m["high52"] >= m["last_price"]


def test_vcp_contractions_detects_descending_falls() -> None:
    # Build three descending swing legs: 100→80 (20%), 96→89 (7.3%), 95→91 (4.2%).
    highs = [
        90, 94, 98, 100, 97, 94, 90, 86, 82, 80,
        84, 88, 92, 96, 95, 93, 91, 90, 89, 89,
        91, 93, 95, 95, 94, 93, 92, 91, 91, 92,
        93, 94, 95, 96, 95, 94, 93, 92, 92, 93,
        94, 95, 95, 94, 93, 93, 94, 95, 95, 96,
    ]
    lows = [h - 1.2 for h in highs]
    low_map = {3: 88, 8: 82, 15: 91, 24: 91, 33: 90}
    for i, val in low_map.items():
        lows[i] = float(val)
    seq, pivot = screens._vcp_contractions(np.array(highs), np.array(lows), 50, 3, 0.5)
    assert len(seq) >= 2
    assert seq[-1] < seq[-2]
    assert pivot is not None and pivot >= 95


def test_build_screen_payload_assigns_rs_and_matches() -> None:
    strong = _uptrend_frame(320, 100, 0.8)
    flat = _make_frame([100.0] * 320)
    falling = _make_frame([200.0 - i * 0.4 for i in range(320)])
    nifty = _uptrend_frame(320, 20000, 8)
    meta = {
        "company_map": {"UPCO": "Up Co", "FLAT": "Flat Co", "DOWN": "Down Co"},
        "industry_map": {"UPCO": "Industrials", "FLAT": "Industrials", "DOWN": "Financials"},
        "cap_tier": {"UPCO": "Nifty 500", "FLAT": "Nifty 500", "DOWN": "Nifty 500"},
    }
    payload = screens.build_screen_payload(
        {"UPCO": strong, "FLAT": flat, "DOWN": falling},
        nifty_df=nifty,
        meta=meta,
        universe_size=3,
    )
    stocks = payload["by_symbol"]
    assert set(stocks) == {"UPCO", "FLAT", "DOWN"}
    assert stocks["UPCO"]["stage"] == 2
    assert stocks["UPCO"]["rs_rating"] is not None
    assert stocks["UPCO"]["rs_rating"] > stocks["DOWN"]["rs_rating"]
    assert "stage2" in stocks["UPCO"]["matched_screens"]
    assert "breakout_55d" in stocks["UPCO"]["matched_screens"]
    assert "breakdown" in stocks["DOWN"]["matched_screens"] or stocks["DOWN"]["stage"] == 4
    assert payload["as_of_session"] is not None


def test_morning_brief_compare_and_metrics(monkeypatch) -> None:
    strong = _uptrend_frame(320, 100, 0.8)
    down = _make_frame([220.0 - i * 0.4 for i in range(320)])
    nifty = _uptrend_frame(320, 20000, 8)
    meta = {
        "company_map": {"UPCO": "Up Co", "DOWN": "Down Co"},
        "industry_map": {"UPCO": "Industrials", "DOWN": "Financials"},
        "cap_tier": {"UPCO": "Nifty 500", "DOWN": "Nifty 500"},
    }
    payload = screens.build_screen_payload(
        {"UPCO": strong, "DOWN": down},
        nifty_df=nifty,
        meta=meta,
        universe_size=2,
    )
    monkeypatch.setattr(
        screens, "get_universe_payload", lambda universe="nifty500", cache_path=None: payload
    )

    brief = screens.get_morning_brief("nifty500")
    assert brief.cache_available is True
    assert brief.nifty_close is not None
    assert brief.nifty_above_sma50 is True
    assert brief.nifty_above_sma200 is True
    assert brief.regime_label == "Uptrend"
    assert brief.stage2_count >= 1
    assert len(brief.weekly_timeline) > 0
    assert brief.weekly_timeline[-1].up in (True, False)

    result = screens.get_screen_result("stage2", "nifty500", limit=10)
    assert result.screen.id == "stage2"
    assert result.match_count >= 1
    assert result.items[0].symbol == "UPCO"
    assert result.items[0].stage == 2

    cmp_res = screens.compare_stocks(["UPCO", "DOWN"], universe="nifty500")
    by_sym = {c.symbol: c for c in cmp_res.stocks}
    assert by_sym["UPCO"].stage == 2
    assert len(by_sym["UPCO"].sparkline) > 0
    assert len(cmp_res.benchmark_sparkline) > 0

    metrics = screens.get_stock_metrics("UPCO", universe="nifty500")
    assert metrics.found is True
    assert metrics.stage == 2
    assert metrics.rs_rating is not None
    missing = screens.get_stock_metrics("NOPE", universe="nifty500")
    assert missing.found is False


def test_unknown_screen_raises() -> None:
    try:
        screens.get_screen_result("does_not_exist", "nifty500")
    except KeyError:
        return
    raise AssertionError("expected KeyError for unknown screen")
