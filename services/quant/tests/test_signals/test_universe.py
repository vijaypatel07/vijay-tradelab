from __future__ import annotations

import math
from datetime import date

import numpy as np
import pandas as pd
import pytest

from signals.config import load_config
from signals.indicators import percentile_rank
from signals.universe import (
    UniverseError,
    build_universe_cross_section,
    compute_breadth,
    default_universe_symbols,
    load_snapshot,
    load_universe_csv,
    save_snapshot_atomic,
    snapshot_is_fresh,
    snapshot_payload,
)


@pytest.fixture(scope="module")
def cfg():
    return load_config()


def _frame(dates: pd.DatetimeIndex, daily_return: float, noise_amp: float = 0.0) -> pd.DataFrame:
    n = len(dates)
    wave = noise_amp * np.sin(np.arange(n) / 3.0)
    close = 100.0 * np.cumprod(np.full(n, 1.0 + daily_return)) * (1.0 + wave)
    return pd.DataFrame(
        {
            "open": close * 0.999,
            "high": close * 1.005,
            "low": close * 0.995,
            "close": close,
            "volume": 1_000_000.0,
        },
        index=dates,
    )


def _universe_frames(n: int = 170) -> tuple[dict[str, pd.DataFrame], pd.Series]:
    dates = pd.bdate_range("2024-01-01", periods=n)
    frames = {
        "AAA": _frame(dates, 0.0020, 0.002),
        "BBB": _frame(dates, 0.0008, 0.003),
        "CCC": _frame(dates, -0.0005, 0.004),
        "DDD": _frame(dates, 0.0012, 0.001),
    }
    nifty = pd.Series(np.linspace(10_000.0, 11_000.0, n), index=dates)
    return frames, nifty


def test_load_universe_csv_validates_and_dedupes(tmp_path) -> None:
    good = tmp_path / "u.csv"
    good.write_text(
        "\ufeffSymbol,Company Name,Industry,Series,ISIN Code\n"
        "aaa,AAA Ltd,IT,EQ,INE1\n"
        "BBB,BBB Ltd,Banks,EQ,INE2\n"
        "AAA,AAA duplicate,IT,EQ,INE1\n",
        encoding="utf-8",
    )
    df = load_universe_csv(good)
    assert df["symbol"].tolist() == ["AAA", "BBB"]
    assert df["company_name"].tolist()[0] == "AAA Ltd"
    with pytest.raises(UniverseError):
        load_universe_csv(tmp_path / "missing.csv")
    bad = tmp_path / "bad.csv"
    bad.write_text("name,industry\nA,IT\n", encoding="utf-8")
    with pytest.raises(UniverseError):
        load_universe_csv(bad)
    assert "RELIANCE" in default_universe_symbols(load_config())
    assert len(default_universe_symbols(load_config())) == 500


def test_breadth_and_percentile_ranks_match_definitions(cfg) -> None:
    frames, nifty = _universe_frames()
    symbols = ["AAA", "BBB", "CCC", "DDD"]
    cs = build_universe_cross_section(frames, nifty, symbols, cfg)
    dates = list(frames["AAA"].index)
    last = dates[-1]

    closes = pd.DataFrame({s: frames[s]["close"] for s in symbols})
    ma50 = closes.rolling(50, min_periods=50).mean()
    valid = closes.notna() & ma50.notna()
    above = valid & (closes > ma50)
    expected_breadth = above.sum(axis=1) / valid.sum(axis=1) * 100.0
    expected_coverage = valid.sum(axis=1) / len(symbols) * 100.0
    assert cs.breadth_pct.iloc[-1] == pytest.approx(expected_breadth.iloc[-1])
    assert cs.breadth_coverage_pct.iloc[-1] == pytest.approx(expected_coverage.iloc[-1])
    assert cs.breadth_pct.iloc[48] != cs.breadth_pct.iloc[48]  # NaN before 50 sessions
    # Breadth uses only data through the row (mutating future leaves earlier row unchanged)
    mutated = {s: f.copy() for s, f in frames.items()}
    for f in mutated.values():
        f.iloc[-1, f.columns.get_loc("close")] *= 10.0
    cs_mutated = build_universe_cross_section(mutated, nifty, symbols, cfg)
    assert cs_mutated.breadth_pct.iloc[-2] == pytest.approx(cs.breadth_pct.iloc[-2])

    lookback = cfg.swing.rs_lookback
    expected_returns = {
        s: closes[s].iloc[-1] / closes[s].iloc[-(lookback + 1)] - 1.0 for s in symbols
    }
    expected_rank = {
        s: percentile_rank(expected_returns[s], expected_returns.values()) for s in symbols
    }
    for s in symbols:
        assert cs.rank_raw_6m.loc[last, s] == pytest.approx(expected_rank[s])
    # Positional 252-session ranks need more history than this fixture provides.
    assert cs.rank_pos.loc[last].isna().all()

    metrics = cs.metrics_for("AAA", last)
    assert metrics.membership == "member"
    assert metrics.has_rank is True
    assert metrics.swing_rs_pct == pytest.approx(expected_rank["AAA"])
    assert metrics.breadth_available is True
    assert not metrics.flags
    assert metrics.fallback_excess_6m is not None and math.isfinite(metrics.fallback_excess_6m)

    outside = cs.metrics_for("ZZZ", last)
    assert outside.membership == "outside"
    assert outside.has_rank is False
    assert "outside_universe" in outside.flags
    assert outside.swing_rs_pct is None and outside.positional_rs_pct is None


def test_breadth_marks_unavailable_on_low_coverage(cfg) -> None:
    frames, nifty = _universe_frames()
    # Only one symbol has data for a 4-name universe => 25% coverage < 60%
    cs = build_universe_cross_section({"AAA": frames["AAA"]}, nifty, ["AAA", "BBB", "CCC", "DDD"], cfg)
    last = frames["AAA"].index[-1]
    metrics = cs.metrics_for("AAA", last)
    assert metrics.breadth_available is False
    assert "breadth_unavailable" in metrics.flags
    breadth, coverage, ok, flags = cs.breadth_for(last)
    assert not ok and "breadth_low_coverage" in flags


def test_compute_breadth_handles_empty_frame() -> None:
    empty = pd.DataFrame(index=pd.DatetimeIndex([]))
    breadth, coverage = compute_breadth(empty, 50)
    assert breadth.empty and coverage.empty


def test_snapshot_roundtrip_and_freshness(cfg, tmp_path) -> None:
    frames, nifty = _universe_frames()
    symbols = ["AAA", "BBB", "CCC", "DDD"]
    cs = build_universe_cross_section(frames, nifty, symbols, cfg)
    last = frames["AAA"].index[-1].date()
    payload = snapshot_payload(
        cs,
        as_of_session=last,
        universe_path="assets/nifty500.csv",
        universe_size=500,
        symbols_loaded=4,
    )
    assert payload["as_of_session"] == last.isoformat()
    assert payload["symbols_loaded"] == 4
    assert "AAA" in payload["swing_rs_pct"]
    assert payload["breadth_available"] is True
    path = save_snapshot_atomic(tmp_path / "snap.json", payload)
    loaded = load_snapshot(path)
    assert loaded is not None and loaded["as_of_session"] == last.isoformat()
    assert snapshot_is_fresh(loaded, last) is True
    assert snapshot_is_fresh(loaded, date(2099, 1, 1)) is False
    assert snapshot_is_fresh(None, last) is False
    assert load_snapshot(tmp_path / "absent.json") is None
