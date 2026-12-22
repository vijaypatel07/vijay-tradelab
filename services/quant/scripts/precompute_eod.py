"""Daily EOD precompute job for Vijay TradeLab (₹0 GitHub Actions cron).

Runs after NSE close (16:00 IST, Mon–Fri):
1. Scans Nifty 500 with S&P1 rules (uses Yahoo Finance daily bars).
2. Upserts the JSON snapshot into Supabase Postgres `public.signal_universe_snapshots`.
3. Keeps Supabase Free Tier active (prevents 7-day inactivity auto-pause).

Environment:
  DATABASE_URL — Supabase PostgreSQL connection string (from GitHub Secrets).
"""

from __future__ import annotations

import json
import os
import sys
from datetime import date, datetime, timezone
from pathlib import Path

_QUANT_ROOT = Path(__file__).resolve().parents[1]
if str(_QUANT_ROOT) not in sys.path:
    sys.path.insert(0, str(_QUANT_ROOT))

import psycopg

from app.quant.sp1_screener import run_sp1_screener


def main() -> int:
    db_url = os.environ.get("DATABASE_URL", "").strip()
    if not db_url:
        print("ERROR: DATABASE_URL secret is not set.", file=sys.stderr)
        return 1

    print("Starting daily S&P1 Nifty 500 EOD precompute...")
    result = run_sp1_screener(
        mode="both",
        universe="nifty500",
        min_score=50.0,
        limit=250,
    )
    payload = result.model_dump(mode="json")
    session_str = payload.get("as_of_session") or date.today().isoformat()
    as_of_date = date.fromisoformat(str(session_str)[:10])
    generated_at = datetime.now(timezone.utc)

    print(
        f"Scan complete: session={as_of_date.isoformat()} "
        f"scanned={payload.get('scanned_count')} buy={payload.get('buy_count')} "
        f"source={payload.get('data_source')}"
    )

    with psycopg.connect(db_url, autocommit=True) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO public.signal_universe_snapshots
                    (as_of_session, payload_json, generated_at)
                VALUES (%s, %s::jsonb, %s)
                ON CONFLICT (as_of_session) DO UPDATE
                    SET payload_json = EXCLUDED.payload_json,
                        generated_at = EXCLUDED.generated_at;
                """,
                (as_of_date, json.dumps(payload), generated_at),
            )
    print(f"Upserted snapshot into public.signal_universe_snapshots for {as_of_date.isoformat()}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
