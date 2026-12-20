"""Persist the nightly precompute snapshot into the configured database.

Run from ``services/quant`` after ``signals.precompute``:
    python -m context.snapshot_store
    python -m context.snapshot_store --snapshot path/to/precomputed_universe.json
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any, Optional, Sequence

from signals.config import load_config, resolve_precompute_snapshot_path
from signals.logging import configure_logging, get_logger, log_event
from signals.universe import load_snapshot

logger = get_logger("context.snapshot_store")


def persist_snapshot_file(snapshot_path: str | Path, repo: Any) -> Optional[dict[str, Any]]:
    """Read a precompute snapshot JSON file and upsert it; returns payload or None."""
    payload = load_snapshot(snapshot_path)
    if not payload:
        return None
    upsert = getattr(repo, "upsert_universe_snapshot", None)
    if not callable(upsert):
        return None
    upsert(payload)
    return payload


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m context.snapshot_store",
        description="Persist the precompute universe snapshot into signal_universe_snapshots.",
    )
    parser.add_argument(
        "--snapshot",
        default=None,
        help="Path to precomputed_universe.json (default from config)",
    )
    parser.add_argument("--config", default=None, help="Path to config.toml")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    config = load_config(args.config)
    configure_logging(config.general.log_level)
    path = Path(args.snapshot) if args.snapshot else resolve_precompute_snapshot_path(config)

    from app.core.config import get_settings
    from app.db.repository import TradingRepository

    settings = get_settings()
    repo = TradingRepository.from_settings(settings)
    try:
        payload = persist_snapshot_file(path, repo)
    except Exception as exc:  # noqa: BLE001
        print(f"ERROR: failed to persist snapshot: {exc}", file=sys.stderr)
        repo.close()
        return 2
    finally:
        try:
            repo.close()
        except Exception:  # noqa: BLE001
            pass
    if payload is None:
        print(f"ERROR: snapshot not found or unreadable: {path}", file=sys.stderr)
        return 2
    print(
        f"Snapshot persisted for as_of_session={payload.get('as_of_session')} "
        f"symbols={len(payload.get('universe_symbols') or [])} "
        f"breadth={payload.get('breadth_pct')}%",
        flush=True,
    )
    log_event(
        logger,
        "universe snapshot persisted",
        as_of_session=payload.get("as_of_session"),
        generated_at=payload.get("generated_at"),
        snapshot_path=str(path),
    )
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
