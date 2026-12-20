"""Forward-log snapshot builder and nightly CLI.

Run from ``services/quant``:
    python -m context.forward_log --universe nifty500
"""

from __future__ import annotations

import argparse
import sys
import time
from datetime import date, datetime, timezone
from typing import Any, Mapping, Optional, Sequence

from signals.config import (
    SignalConfig,
    load_config,
    resolve_precompute_snapshot_path,
    resolve_universe_path,
)
from signals.logging import configure_logging, get_logger, log_event
from signals.models import CoreSignal
from signals.universe import UniverseError, load_universe_csv

from .models import ContextApplication

logger = get_logger("context.forward_log")


def build_forward_record(
    *,
    response: Mapping[str, Any],
    core: CoreSignal,
    application: ContextApplication,
    context_payload: Mapping[str, Any],
    snapshot_date: date,
    config_hash: str,
    flags: Optional[Sequence[str]] = None,
    created_at: Optional[datetime] = None,
) -> dict[str, Any]:
    """Build the ``signal_snapshots`` row for one core/context decision."""
    context_decision = {
        "decision": context_payload.get("decision", application.decision_dict()),
        "rules": context_payload.get("rules", []),
        "flags": context_payload.get("flags", list(application.flags)),
        "downgrade_reason": context_payload.get(
            "downgrade_reason", application.downgrade_reason
        ),
        "sources": context_payload.get("sources", []),
        "enabled": bool(context_payload.get("enabled", False)),
    }
    events_json = {
        "news": context_payload.get("news", {}),
        "rules": context_payload.get("rules", []),
    }
    plan = response.get("plan")
    final_status = str(
        response.get("status") or application.final_status or core.status
    ).upper()
    core_status = str(application.core_status or core.status).upper()
    final_flags = list(flags) if flags is not None else list(response.get("flags") or [])
    return {
        "snapshot_date": snapshot_date,
        "symbol": str(response.get("symbol") or core.symbol).upper(),
        "exchange": str(response.get("exchange") or core.exchange or "NSE").upper(),
        "mode": str(response.get("mode") or core.mode).lower(),
        "core_status": core_status,
        "core_confidence": int(core.confidence),
        "final_status": final_status,
        "plan_json": plan if isinstance(plan, dict) else (plan or {}),
        "regime_json": response.get("regime") or core.regime.to_dict(),
        "events_json": events_json,
        "institution_json": context_payload.get("institutions", {}),
        "mention_counts_json": context_payload.get("social", {}),
        "context_decision_json": context_decision,
        "context_veto": (
            application.downgrade_reason if application.downgraded else None
        ),
        "flags_json": final_flags,
        "data_timestamp": str(
            response.get("data_timestamp") or core.data_timestamp or ""
        ),
        "config_hash": str(config_hash or ""),
        "created_at": created_at or datetime.now(timezone.utc),
    }


class ForwardLogRunner:
    """Evaluates symbols through the signal service and upserts forward-log rows."""

    def __init__(
        self,
        signal_service: Any,
        repo: Any,
        config: SignalConfig,
        *,
        config_hash: Optional[str] = None,
        modes: Sequence[str] = ("swing", "positional"),
    ) -> None:
        self._service = signal_service
        self._repo = repo
        self._config = config
        if config_hash is None:
            from signals.backtest import config_fingerprint

            config_hash = config_fingerprint(config)
        self._config_hash = config_hash
        self._modes = tuple(modes)

    def run(
        self,
        symbols: Sequence[str],
        *,
        refresh: bool = False,
        max_symbols: Optional[int] = None,
    ) -> dict[str, int]:
        items = [str(s).strip().upper() for s in symbols if str(s).strip()]
        truncated = 0
        if max_symbols is not None and max_symbols > 0 and len(items) > max_symbols:
            truncated = len(items) - max_symbols
            items = items[:max_symbols]
            log_event(
                logger,
                "forward log truncated by --max-symbols",
                requested=len(items) + truncated,
                processed=len(items),
                dropped=truncated,
            )
        counts = {
            "symbols": len(items),
            "attempted": 0,
            "written": 0,
            "failed": 0,
            "truncated": truncated,
        }
        for idx, symbol in enumerate(items, start=1):
            for mode in self._modes:
                counts["attempted"] += 1
                try:
                    evaluation = self._service.evaluate(
                        symbol, mode=mode, refresh=refresh
                    )
                    record = build_forward_record(
                        response=evaluation.response.model_dump(mode="json"),
                        core=evaluation.core_signal,
                        application=evaluation.application,
                        context_payload=evaluation.context_payload,
                        snapshot_date=evaluation.snapshot_date,
                        config_hash=self._config_hash,
                        flags=list(evaluation.response.flags),
                    )
                    self._repo.upsert_signal_snapshot(record)
                    counts["written"] += 1
                except Exception as exc:  # noqa: BLE001 - continue other symbols
                    counts["failed"] += 1
                    log_event(
                        logger,
                        "forward log symbol failed",
                        symbol=symbol,
                        mode=mode,
                        error=str(exc)[:240],
                    )
            if idx % 25 == 0 or idx == len(items):
                log_event(
                    logger,
                    "forward log progress",
                    processed_symbols=idx,
                    total_symbols=len(items),
                    written=counts["written"],
                    failed=counts["failed"],
                )
        return counts


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m context.forward_log",
        description=(
            "Snapshot deterministic swing/positional signals (core + context) "
            "into the signal_snapshots forward-log table."
        ),
    )
    parser.add_argument(
        "--universe",
        default="nifty500",
        help="'nifty500' (config CSV) or a CSV path",
    )
    parser.add_argument(
        "--symbols",
        default=None,
        help="Optional comma-separated symbol list (overrides --universe symbols)",
    )
    parser.add_argument(
        "--mode",
        choices=("both", "swing", "positional"),
        default="both",
        help="Signal mode(s) to snapshot",
    )
    parser.add_argument("--config", default=None, help="Path to config.toml")
    parser.add_argument(
        "--refresh",
        action="store_true",
        help="Bypass caches and refetch provider data",
    )
    parser.add_argument(
        "--max-symbols",
        type=int,
        default=None,
        help="Optional cap on symbols processed (truncation is logged)",
    )
    return parser


def _load_symbols(universe_arg: str, symbols_arg: Optional[str], config: SignalConfig) -> list[str]:
    if symbols_arg:
        return list(
            dict.fromkeys(
                s.strip().upper() for s in symbols_arg.split(",") if s.strip()
            )
        )
    path = resolve_universe_path(config, universe_arg)
    try:
        return load_universe_csv(path)["symbol"].astype(str).str.upper().tolist()
    except UniverseError as exc:
        raise UniverseError(str(exc)) from exc


def main(argv: Sequence[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    config = load_config(args.config)
    configure_logging(config.general.log_level)

    from app.core.config import get_settings
    from app.db.repository import TradingRepository
    from app.services.signal_service import SignalService

    settings = get_settings()
    repo = TradingRepository.from_settings(settings)
    started = time.perf_counter()
    modes = ("swing", "positional") if args.mode == "both" else (args.mode,)
    try:
        symbols = _load_symbols(args.universe, args.symbols, config)
    except UniverseError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        repo.close()
        return 2
    if not symbols:
        print("ERROR: No symbols to process.", file=sys.stderr)
        repo.close()
        return 2

    try:
        try:
            from .snapshot_store import persist_snapshot_file

            persisted_snapshot = persist_snapshot_file(
                resolve_precompute_snapshot_path(config), repo
            )
            if persisted_snapshot:
                log_event(
                    logger,
                    "universe snapshot persisted with forward log",
                    as_of_session=persisted_snapshot.get("as_of_session"),
                )
        except Exception as exc:  # noqa: BLE001 - snapshot persistence is best effort
            log_event(
                logger,
                "universe snapshot persistence skipped",
                error=str(exc)[:200],
            )
        service = SignalService(settings=settings, config=config, repo=repo)
        runner = ForwardLogRunner(
            service, repo, config, modes=modes
        )
        counts = runner.run(
            symbols,
            refresh=args.refresh,
            max_symbols=args.max_symbols,
        )
    except Exception as exc:  # noqa: BLE001
        print(f"ERROR: {exc}", file=sys.stderr)
        repo.close()
        return 2

    elapsed = round(time.perf_counter() - started, 2)
    print(
        f"Forward log complete: symbols={counts['symbols']} attempted={counts['attempted']} "
        f"written={counts['written']} failed={counts['failed']} "
        f"truncated={counts['truncated']} elapsed={elapsed}s",
        flush=True,
    )
    if counts["truncated"]:
        print(
            f"WARNING: --max-symbols dropped {counts['truncated']} symbol(s); "
            "results are partial.",
            file=sys.stderr,
        )
    log_event(
        logger,
        "forward log complete",
        modes=list(modes),
        elapsed_seconds=elapsed,
        **counts,
    )
    repo.close()
    return 0 if counts["failed"] == 0 else 1


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
