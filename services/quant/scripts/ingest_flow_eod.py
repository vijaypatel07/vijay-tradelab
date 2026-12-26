"""Daily EOD Market Flow Ingestion Job (runs after 15:30 IST).

Pulls daily NSE equity OHLCV data, maps sector-stock pairs, computes the
public data flow proxy, and upserts into `public.flow_daily`,
`public.sector_stock_map`, and `public.ingestion_runs`.

Usage:
  python scripts/ingest_flow_eod.py                # default 10-day rolling upsert
  python scripts/ingest_flow_eod.py --backfill 90  # backfill ~60+ trading sessions
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

_QUANT_ROOT = Path(__file__).resolve().parents[1]
if str(_QUANT_ROOT) not in sys.path:
    sys.path.insert(0, str(_QUANT_ROOT))

from app.market_data.flow_service import ingest_flow_eod_to_db
from app.market_data.service import get_market_service


def main() -> int:
    parser = argparse.ArgumentParser(description="Ingest EOD market flow into Supabase.")
    parser.add_argument(
        "--backfill",
        type=int,
        default=10,
        help="Calendar lookback days to fetch and upsert (use 95+ for 60 trading sessions).",
    )
    args = parser.parse_args()

    db_url = os.environ.get("DATABASE_URL", "").strip()
    if not db_url:
        print("ERROR: DATABASE_URL secret is not set.", file=sys.stderr)
        return 1

    market_service = get_market_service()
    rows_upserted, status = ingest_flow_eod_to_db(
        market_service=market_service,
        database_url=db_url,
        lookback_days=max(5, args.backfill),
    )
    print(f"Flow EOD ingestion finished: status={status} rows_upserted={rows_upserted}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
