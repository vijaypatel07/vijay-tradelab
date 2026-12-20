"""Nifty 500 universe loading, breadth and cross-sectional rank calculations.

All cross-sections use data up to each row's date only. The bundled CSV is a
current-constituent snapshot, so historical use carries survivorship bias.
"""

from __future__ import annotations

import csv
import json
import math
import os
import tempfile
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

import numpy as np
import pandas as pd

from .config import SignalConfig
from .indicators import row_percentile_ranks

UNIVERSE_COLUMNS = ("symbol", "company_name", "industry", "series", "isin")


class UniverseError(ValueError):
    """Raised when the configured universe CSV cannot be used."""


def load_universe_csv(path: str | Path) -> pd.DataFrame:
    file_path = Path(path)
    if not file_path.is_file():
        raise UniverseError(f"Universe CSV not found: {file_path}")
    rows: list[dict[str, str]] = []
    with file_path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if not reader.fieldnames:
            raise UniverseError(f"Universe CSV is empty: {file_path}")
        mapping = {str(name).strip().lower().replace(" ", "_"): name for name in reader.fieldnames}
        if "symbol" not in mapping:
            raise UniverseError(
                f"Universe CSV {file_path} needs a 'symbol' column (found {list(reader.fieldnames)})."
            )
        for row in reader:
            symbol = str(row.get(mapping["symbol"]) or "").strip().upper()
            if not symbol:
                continue
            rows.append(
                {
                    "symbol": symbol,
                    "company_name": str(row.get(mapping.get("company_name", ""), "") or "").strip(),
                    "industry": str(row.get(mapping.get("industry", ""), "") or "").strip(),
                    "series": str(row.get(mapping.get("series", ""), "") or "").strip(),
                    "isin": str(row.get(mapping.get("isin", ""), "") or "").strip(),
                }
            )
    frame = pd.DataFrame(rows, columns=list(UNIVERSE_COLUMNS))
    if frame.empty:
        raise UniverseError(f"Universe CSV {file_path} contains no symbols.")
    frame = frame.drop_duplicates(subset=["symbol"], keep="first").reset_index(drop=True)
    return frame


def default_universe_symbols(config: SignalConfig) -> list[str]:
    from .config import PACKAGE_ROOT

    raw = config.data.universe_csv.strip()
    p = Path(raw)
    if not p.is_absolute():
        p = PACKAGE_ROOT / p
    return load_universe_csv(p)["symbol"].tolist()


# ---------------------------------------------------------------------------
# Cross-section calculations
# ---------------------------------------------------------------------------
def build_close_matrix(
    frames: Mapping[str, pd.DataFrame],
    dates: pd.DatetimeIndex,
) -> pd.DataFrame:
    """Close prices aligned to the benchmark session index; missing bars stay NaN."""
    series: dict[str, pd.Series] = {}
    for symbol, frame in frames.items():
        if frame is None or frame.empty:
            continue
        series[symbol] = frame["close"].astype(float).reindex(dates)
    if not series:
        return pd.DataFrame(index=dates, columns=[], dtype=float)
    return pd.DataFrame(series, index=dates).sort_index()


def compute_breadth(
    closes: pd.DataFrame,
    window: int,
) -> tuple[pd.Series, pd.Series]:
    """Return (% above own N-day MA, coverage % vs universe columns) per row."""
    if closes.empty or closes.shape[1] == 0:
        empty = pd.Series(np.nan, index=closes.index, dtype=float)
        return empty, pd.Series(0.0, index=closes.index, dtype=float)
    ma = closes.rolling(window, min_periods=window).mean()
    valid = closes.notna() & ma.notna()
    above = valid & (closes > ma)
    valid_count = valid.sum(axis=1)
    above_count = above.sum(axis=1)
    breadth = pd.Series(np.nan, index=closes.index, dtype=float)
    mask = valid_count > 0
    breadth.loc[mask] = above_count.loc[mask] / valid_count.loc[mask] * 100.0
    coverage = (valid_count / max(1, closes.shape[1]) * 100.0).astype(float)
    return breadth, coverage


def compute_returns(
    closes: pd.DataFrame,
    nifty_close: pd.Series,
    lookbacks: Sequence[int],
) -> tuple[dict[int, pd.DataFrame], dict[int, pd.DataFrame]]:
    """Total returns and excess-vs-Nifty returns for each lookback."""
    nifty = nifty_close.astype(float).reindex(closes.index)
    returns: dict[int, pd.DataFrame] = {}
    excess: dict[int, pd.DataFrame] = {}
    for lookback in lookbacks:
        ret = closes / closes.shift(lookback) - 1.0
        n_ret = nifty / nifty.shift(lookback) - 1.0
        returns[lookback] = ret
        excess[lookback] = ret.sub(n_ret, axis=0)
    return returns, excess


@dataclass(frozen=True)
class SymbolUniverseMetrics:
    symbol: str
    membership: str
    has_rank: bool
    swing_rs_pct: float | None
    positional_rs_pct: float | None
    fallback_excess_6m: float | None
    breadth_pct: float | None
    breadth_coverage_pct: float | None
    breadth_available: bool
    flags: tuple[str, ...]


@dataclass(frozen=True)
class UniverseCrossSection:
    symbols: tuple[str, ...]
    dates: pd.DatetimeIndex
    breadth_pct: pd.Series
    breadth_coverage_pct: pd.Series
    rank_raw_6m: pd.DataFrame
    rank_pos: pd.DataFrame
    returns_6m: pd.DataFrame
    excess_6m: pd.DataFrame
    min_breadth_pct: float
    min_coverage_pct: float
    flags: tuple[str, ...] = ()

    def breadth_for(self, as_of: pd.Timestamp) -> tuple[float | None, float | None, bool, tuple[str, ...]]:
        if as_of not in self.breadth_pct.index:
            return None, None, False, ("breadth_unavailable", "breadth_date_missing")
        breadth = self.breadth_pct.loc[as_of]
        coverage = self.breadth_coverage_pct.loc[as_of]
        if pd.isna(breadth) or pd.isna(coverage):
            return None, (None if pd.isna(coverage) else float(coverage)), False, ("breadth_unavailable",)
        breadth_f = float(breadth)
        coverage_f = float(coverage)
        if coverage_f < self.min_coverage_pct:
            return breadth_f, coverage_f, False, ("breadth_unavailable", "breadth_low_coverage")
        return breadth_f, coverage_f, True, ()

    def metrics_for(self, symbol: str, as_of: pd.Timestamp) -> SymbolUniverseMetrics:
        as_of = pd.Timestamp(as_of)
        in_universe = symbol in self.symbols
        flags: list[str] = []
        if not in_universe:
            flags.append("outside_universe")
        breadth, coverage, breadth_ok, bflags = self.breadth_for(as_of)
        flags.extend(bflags)
        if not breadth_ok:
            flags.append("breadth_unavailable")

        fallback: float | None = None
        has_rank = False
        swing_pct: float | None = None
        pos_pct: float | None = None

        if as_of in self.excess_6m.index:
            row = self.excess_6m.loc[as_of]
            if symbol in self.excess_6m.columns and pd.notna(row.get(symbol)):
                fallback = float(row[symbol])
        if in_universe and as_of in self.rank_raw_6m.index and symbol in self.rank_raw_6m.columns:
            raw_value = self.rank_raw_6m.at[as_of, symbol]
            if pd.notna(raw_value):
                has_rank = True
                swing_pct = float(raw_value)
        if in_universe and as_of in self.rank_pos.index and symbol in self.rank_pos.columns:
            pos_value = self.rank_pos.at[as_of, symbol]
            if pd.notna(pos_value):
                has_rank = has_rank or True
                pos_pct = float(pos_value)
        if in_universe and not has_rank:
            flags.append("universe_rank_missing")
        if not in_universe:
            membership = "outside"
        elif has_rank:
            membership = "member"
        else:
            membership = "rank_missing"
        deduped = tuple(dict.fromkeys(flags))
        return SymbolUniverseMetrics(
            symbol=symbol,
            membership=membership,
            has_rank=has_rank,
            swing_rs_pct=swing_pct,
            positional_rs_pct=pos_pct,
            fallback_excess_6m=fallback,
            breadth_pct=breadth,
            breadth_coverage_pct=coverage,
            breadth_available=breadth_ok,
            flags=deduped,
        )


def build_universe_cross_section(
    frames: Mapping[str, pd.DataFrame],
    nifty_close: pd.Series,
    universe_symbols: Sequence[str],
    config: SignalConfig,
    *,
    as_of: date | None = None,
) -> UniverseCrossSection:
    """Build point-in-time breadth/rank matrices for backtest or precompute."""
    symbols = tuple(dict.fromkeys(str(s).upper() for s in universe_symbols))
    nifty = nifty_close.astype(float).sort_index()
    if as_of is not None:
        nifty = nifty[nifty.index <= pd.Timestamp(as_of)]
    dates = pd.DatetimeIndex(nifty.index)
    existing = {s: frames[s] for s in symbols if s in frames and frames[s] is not None and not frames[s].empty}
    closes = build_close_matrix(existing, dates)
    # Preserve the full universe column set so coverage reflects missing symbols.
    for symbol in symbols:
        if symbol not in closes.columns:
            closes[symbol] = np.nan
    closes = closes[list(symbols)]
    breadth, coverage = compute_breadth(closes, config.regime.breadth_ma_length)

    swing_lb = int(config.swing.rs_lookback)
    pos_lookbacks = tuple(int(x) for x in config.positional.rs_lookbacks)
    all_lookbacks = sorted(set([swing_lb, *pos_lookbacks, int(config.positional.fallback_rs_lookback)]))
    returns, excess = compute_returns(closes, nifty, all_lookbacks)

    rank_raw = row_percentile_ranks(returns[swing_lb])
    rank_pos_parts = [row_percentile_ranks(excess[lb]) for lb in pos_lookbacks]
    stack = np.stack([part.to_numpy(dtype=float) for part in rank_pos_parts], axis=0)
    finite = np.isfinite(stack)
    counts = finite.sum(axis=0)
    sums = np.where(finite, stack, 0.0).sum(axis=0)
    combined = np.full(closes.shape, np.nan, dtype=float)
    # A positional rank needs every configured lookback (6m and 12m); a young
    # listing missing the 12m window falls back to the flagged Nifty-relative test.
    required = len(rank_pos_parts)
    np.divide(sums, required, out=combined, where=counts == required)
    rank_pos = pd.DataFrame(combined, index=dates, columns=closes.columns)
    fallback_lb = int(config.positional.fallback_rs_lookback)
    flags: list[str] = []
    if closes.dropna(how="all").empty:
        flags.append("universe_missing")
    return UniverseCrossSection(
        symbols=symbols,
        dates=dates,
        breadth_pct=breadth,
        breadth_coverage_pct=coverage,
        rank_raw_6m=rank_raw,
        rank_pos=rank_pos,
        returns_6m=returns[fallback_lb],
        excess_6m=excess[fallback_lb],
        min_breadth_pct=float(config.regime.min_breadth_pct),
        min_coverage_pct=float(config.regime.min_universe_coverage_pct),
        flags=tuple(flags),
    )


# ---------------------------------------------------------------------------
# Precompute snapshot (latest completed session, for live signals)
# ---------------------------------------------------------------------------
def snapshot_payload(
    cross_section: UniverseCrossSection,
    *,
    as_of_session: date,
    universe_path: str | Path,
    universe_size: int,
    generated_at: datetime | None = None,
    symbols_loaded: int | None = None,
) -> dict[str, Any]:
    as_of_ts = pd.Timestamp(as_of_session)
    if as_of_ts not in cross_section.dates:
        # use latest date <= as_of
        eligible = cross_section.dates[cross_section.dates <= as_of_ts]
        if len(eligible) == 0:
            raise UniverseError(f"No cross-section data on/before {as_of_session}.")
        as_of_ts = eligible[-1]
    breadth, coverage, breadth_ok, _ = cross_section.breadth_for(as_of_ts)
    swing = cross_section.rank_raw_6m.loc[as_of_ts].dropna().to_dict()
    pos = cross_section.rank_pos.loc[as_of_ts].dropna().to_dict()
    excess6 = cross_section.excess_6m.loc[as_of_ts].dropna().to_dict()
    loaded_default = len(set(swing) | set(pos) | set(excess6))
    return {
        "generated_at": (generated_at or datetime.now().astimezone()).isoformat(),
        "as_of_session": as_of_ts.date().isoformat(),
        "universe_path": str(universe_path),
        "universe_size": int(universe_size),
        "symbols_loaded": int(symbols_loaded if symbols_loaded is not None else loaded_default),
        "universe_symbols": list(cross_section.symbols),
        "breadth_pct": breadth,
        "breadth_coverage_pct": coverage,
        "breadth_available": bool(breadth_ok),
        "min_breadth_pct": cross_section.min_breadth_pct,
        "min_coverage_pct": cross_section.min_coverage_pct,
        "swing_rs_pct": {k: float(v) for k, v in swing.items()},
        "positional_rs_pct": {k: float(v) for k, v in pos.items()},
        "excess_6m": {k: float(v) for k, v in excess6.items()},
        "flags": list(cross_section.flags),
    }


def save_snapshot_atomic(path: str | Path, payload: Mapping[str, Any]) -> Path:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=target.name + ".", suffix=".tmp", dir=str(target.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, indent=2, sort_keys=True, default=str)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_name, target)
    finally:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
    return target


def load_snapshot(path: str | Path) -> dict[str, Any] | None:
    file_path = Path(path)
    if not file_path.is_file():
        return None
    try:
        data = json.loads(file_path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except Exception:  # noqa: BLE001
        return None


def snapshot_is_fresh(snapshot: Mapping[str, Any] | None, as_of_session: date) -> bool:
    if not snapshot:
        return False
    raw = str(snapshot.get("as_of_session") or "")
    try:
        snap_date = date.fromisoformat(raw)
    except ValueError:
        return False
    return snap_date == as_of_session
