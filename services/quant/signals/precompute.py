"""Nightly universe snapshot: breadth and point-in-time percentile ranks.

Run from ``services/quant``:
    python -m signals.precompute --universe nifty500
"""

from __future__ import annotations

import argparse
import sys
import time
from datetime import date, datetime
from pathlib import Path
from typing import Any, Sequence

from .backtest import load_historical_data
from .calendar import load_exchange_calendar
from .config import (
    SignalConfig,
    load_config,
    resolve_precompute_snapshot_path,
)
from .data import DataUnavailableError
from .logging import configure_logging, get_logger, log_event
from .universe import (
    UniverseError,
    build_universe_cross_section,
    save_snapshot_atomic,
    snapshot_payload,
)

logger = get_logger("precompute")


def compute_snapshot(
    config: SignalConfig,
    *,
    universe_arg: str | None = None,
    offline: bool = False,
    refresh: bool = False,
    as_of: date | None = None,
    progress=None,
) -> dict[str, Any]:
    """Compute the latest-completed-session universe snapshot entirely in memory."""
    calendar = load_exchange_calendar(config, "NSE")
    session = as_of or calendar.last_completed_session()
    if session > calendar.last_completed_session():
        session = calendar.last_completed_session()
    # load_historical_data fetches warmup before ``start``; with start=session
    # this gives the configured warmup years of daily history for 200-DMA/RS.
    history = load_historical_data(
        config,
        universe_arg,
        start=session,
        end=session,
        offline=offline,
        refresh=refresh,
        calendar=calendar,
        progress=progress,
    )
    cross = build_universe_cross_section(
        history.frames,
        history.nifty["close"],
        history.requested,
        config,
    )
    payload = snapshot_payload(
        cross,
        as_of_session=session,
        universe_path=str(history.universe_path),
        universe_size=len(history.requested),
        generated_at=datetime.now().astimezone(),
        symbols_loaded=len(history.loaded),
    )
    payload["symbols_failed"] = len(history.failed)
    payload["warmup_fetch_start"] = history.fetched_from.isoformat()
    return payload


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m signals.precompute",
        description="Precompute Nifty-universe breadth and percentile ranks for live signals.",
    )
    parser.add_argument("--universe", default=None, help="'nifty500' (config CSV) or a CSV path")
    parser.add_argument("--config", default=None, help="Path to config.toml")
    parser.add_argument("--offline", action="store_true", help="Use cached data only; never hit the network")
    parser.add_argument("--refresh", action="store_true", help="Refetch history instead of using cache coverage")
    parser.add_argument("--as-of", default=None, help="Optional YYYY-MM-DD completed session (default: latest)")
    parser.add_argument("--out", default=None, help="Snapshot JSON path (default from config)")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    config = load_config(args.config)
    configure_logging(config.general.log_level)
    as_of = date.fromisoformat(args.as_of) if args.as_of else None
    started = time.perf_counter()
    try:
        payload = compute_snapshot(
            config,
            universe_arg=args.universe,
            offline=args.offline,
            refresh=args.refresh,
            as_of=as_of,
            progress=lambda done, total, loaded: print(f"[fetch] {done}/{total} tickers checked, {loaded} ready", flush=True),
        )
    except (UniverseError, DataUnavailableError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    out_path = Path(args.out) if args.out else resolve_precompute_snapshot_path(config)
    saved = save_snapshot_atomic(out_path, payload)
    breadth = payload.get("breadth_pct")
    coverage = payload.get("breadth_coverage_pct")
    print(
        f"Precompute snapshot as_of {payload.get('as_of_session')}: "
        f"breadth={breadth if breadth is not None else 'N/A'}% "
        f"(coverage {coverage if coverage is not None else 'N/A'}%), "
        f"symbols_loaded={payload.get('symbols_loaded')}/{payload.get('universe_size')}, "
        f"swing_ranks={len(payload.get('swing_rs_pct', {}))}, "
        f"positional_ranks={len(payload.get('positional_rs_pct', {}))}, "
        f"flags={payload.get('flags', [])}",
        flush=True,
    )
    print(f"Snapshot written: {saved}", flush=True)
    log_event(
        logger,
        "precompute complete",
        as_of_session=payload.get("as_of_session"),
        symbols_loaded=payload.get("symbols_loaded"),
        universe_size=payload.get("universe_size"),
        symbols_failed=payload.get("symbols_failed", 0),
        breadth_pct=breadth,
        breadth_coverage_pct=coverage,
        flags=payload.get("flags", []),
        elapsed_seconds=round(time.perf_counter() - started, 2),
    )
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
