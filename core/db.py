"""SQLite persistence, multi-user authentication, strategy playbook, and journal storage."""

from __future__ import annotations

import hashlib
import hmac
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterator

from core.charges import VALID_CHARGE_MODES

IST = timezone(timedelta(hours=5, minutes=30))
DEFAULT_DB_PATH = Path(__file__).resolve().parent.parent / "data" / "paper_trader.db"
DEFAULT_WATCHLIST = [
    "RELIANCE.NS",
    "TCS.NS",
    "HDFCBANK.NS",
    "INFY.NS",
    "ICICIBANK.NS",
    "SBIN.NS",
]
DEFAULT_STRATEGY_PLAYBOOK: list[dict[str, str]] = [
    {
        "name": "Breakout",
        "timeframe": "15m / Daily",
        "target_rr": "1:2.5",
        "playbook_notes": (
            "Enter on strong volume expansion above multi-day resistance or opening range high. "
            "Place stop-loss below the breakout candle low or base."
        ),
    },
    {
        "name": "EMA Crossover",
        "timeframe": "15m / 1h",
        "target_rr": "1:2.0",
        "playbook_notes": (
            "Enter when 20 EMA crosses above 50 EMA with price holding above VWAP/20 EMA. "
            "Avoid choppy sideways days."
        ),
    },
    {
        "name": "Support Bounce",
        "timeframe": "1h / Daily",
        "target_rr": "1:2.0",
        "playbook_notes": (
            "Look for rejection wick / bullish engulfing off key daily support zone. "
            "Stop-loss just below swing low."
        ),
    },
    {
        "name": "RSI Oversold",
        "timeframe": "15m / Daily",
        "target_rr": "1:1.8",
        "playbook_notes": (
            "Mean-reversion entry in quality large-caps when RSI recovers above 30 after exhaustion."
        ),
    },
    {
        "name": "Swing",
        "timeframe": "Daily / Weekly",
        "target_rr": "1:3.0",
        "playbook_notes": (
            "Multi-day positional trade aligned with sector strength and higher-high structure."
        ),
    },
    {
        "name": "Discretionary",
        "timeframe": "Flexible",
        "target_rr": "1:2.0",
        "playbook_notes": (
            "Event, news, or price-action setup — always document clear invalidation and thesis before buying."
        ),
    },
]
PBKDF2_ITERATIONS = 200_000


def get_default_db_path() -> Path:
    """Return configured SQLite database path."""
    env_path = os.environ.get("PAPER_TRADER_DB_PATH", "").strip()
    return Path(env_path) if env_path else DEFAULT_DB_PATH


def now_ist_iso() -> str:
    """Return current IST timestamp formatted as ISO-8601."""
    return datetime.now(IST).isoformat(timespec="seconds")


def _connect(db_path: str | Path) -> sqlite3.Connection:
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=15.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


@contextmanager
def transaction(db_path: str | Path) -> Iterator[sqlite3.Connection]:
    """Yield an atomic SQLite transaction connection."""
    conn = _connect(db_path)
    try:
        conn.execute("BEGIN IMMEDIATE;")
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _column_exists(conn: sqlite3.Connection, table: str, column: str) -> bool:
    rows = conn.execute(f"PRAGMA table_info({table});").fetchall()
    return any(str(r["name"]) == column for r in rows)


def _seed_strategies_for_user(conn: sqlite3.Connection, user_id: int, ts: str) -> None:
    for strat in DEFAULT_STRATEGY_PLAYBOOK:
        conn.execute(
            """
            INSERT OR IGNORE INTO strategies (user_id, name, playbook_notes, target_rr, timeframe, updated_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                user_id,
                strat["name"],
                strat["playbook_notes"],
                strat["target_rr"],
                strat["timeframe"],
                ts,
            ),
        )


def init_db(db_path: str | Path) -> None:
    """Create schema tables, indexes, and run safe incremental column migrations."""
    ts = now_ist_iso()
    with transaction(db_path) as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                starting_capital REAL NOT NULL CHECK (starting_capital > 0),
                charge_mode TEXT NOT NULL DEFAULT 'delivery',
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS wallets (
                user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
                cash_balance REAL NOT NULL CHECK (cash_balance >= 0),
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS positions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                symbol TEXT NOT NULL,
                quantity INTEGER NOT NULL CHECK (quantity > 0),
                avg_entry_price REAL NOT NULL CHECK (avg_entry_price > 0),
                total_buy_charges REAL NOT NULL DEFAULT 0.0,
                stop_loss REAL,
                target_price REAL,
                strategy_tag TEXT NOT NULL,
                trade_notes TEXT NOT NULL DEFAULT '',
                conviction INTEGER NOT NULL DEFAULT 3,
                opened_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                UNIQUE(user_id, symbol)
            );

            CREATE TABLE IF NOT EXISTS trade_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                symbol TEXT NOT NULL,
                side TEXT NOT NULL CHECK (side IN ('BUY', 'SELL')),
                quantity INTEGER NOT NULL CHECK (quantity > 0),
                price REAL NOT NULL CHECK (price > 0),
                entry_price REAL,
                gross_pnl REAL NOT NULL DEFAULT 0.0,
                charges REAL NOT NULL DEFAULT 0.0,
                net_pnl REAL NOT NULL DEFAULT 0.0,
                stop_loss REAL,
                target_price REAL,
                strategy_tag TEXT NOT NULL,
                notes TEXT NOT NULL DEFAULT '',
                lesson_notes TEXT NOT NULL DEFAULT '',
                setup_tag TEXT NOT NULL DEFAULT '',
                conviction INTEGER NOT NULL DEFAULT 3,
                exit_reason TEXT NOT NULL DEFAULT 'MANUAL',
                entry_timestamp TEXT,
                executed_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS watchlist (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                symbol TEXT NOT NULL,
                added_at TEXT NOT NULL,
                UNIQUE(user_id, symbol)
            );

            CREATE TABLE IF NOT EXISTS strategies (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                name TEXT NOT NULL,
                playbook_notes TEXT NOT NULL DEFAULT '',
                target_rr TEXT NOT NULL DEFAULT '1:2',
                timeframe TEXT NOT NULL DEFAULT 'Swing',
                updated_at TEXT NOT NULL,
                UNIQUE(user_id, name)
            );

            CREATE TABLE IF NOT EXISTS pending_orders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                symbol TEXT NOT NULL,
                side TEXT NOT NULL CHECK (side IN ('BUY', 'SELL')),
                quantity INTEGER NOT NULL CHECK (quantity > 0),
                limit_price REAL NOT NULL CHECK (limit_price > 0),
                stop_loss REAL,
                target_price REAL,
                strategy_tag TEXT NOT NULL,
                notes TEXT NOT NULL DEFAULT '',
                conviction INTEGER NOT NULL DEFAULT 3,
                charge_mode TEXT NOT NULL DEFAULT 'delivery',
                status TEXT NOT NULL DEFAULT 'OPEN' CHECK (status IN ('OPEN', 'FILLED', 'CANCELLED')),
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS funds_ledger (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                entry_type TEXT NOT NULL CHECK (entry_type IN ('DEPOSIT', 'WITHDRAW', 'INITIAL', 'RESET')),
                amount REAL NOT NULL,
                balance_after REAL NOT NULL,
                note TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_positions_user ON positions(user_id);
            CREATE INDEX IF NOT EXISTS idx_trade_log_user_time ON trade_log(user_id, executed_at);
            CREATE INDEX IF NOT EXISTS idx_watchlist_user ON watchlist(user_id);
            CREATE INDEX IF NOT EXISTS idx_strategies_user ON strategies(user_id);
            CREATE INDEX IF NOT EXISTS idx_pending_orders_user_status ON pending_orders(user_id, status);
            CREATE INDEX IF NOT EXISTS idx_funds_ledger_user ON funds_ledger(user_id, created_at);
            """
        )

        # Safe incremental migrations for existing databases created by v1/v2
        if not _column_exists(conn, "positions", "conviction"):
            conn.execute("ALTER TABLE positions ADD COLUMN conviction INTEGER NOT NULL DEFAULT 3;")
        if not _column_exists(conn, "trade_log", "lesson_notes"):
            conn.execute("ALTER TABLE trade_log ADD COLUMN lesson_notes TEXT NOT NULL DEFAULT '';")
        if not _column_exists(conn, "trade_log", "setup_tag"):
            conn.execute("ALTER TABLE trade_log ADD COLUMN setup_tag TEXT NOT NULL DEFAULT '';")
        if not _column_exists(conn, "trade_log", "conviction"):
            conn.execute("ALTER TABLE trade_log ADD COLUMN conviction INTEGER NOT NULL DEFAULT 3;")

        # Backfill starter strategies & initial ledger rows for existing users
        existing_users = conn.execute("SELECT id, starting_capital FROM users").fetchall()
        for row in existing_users:
            uid = int(row["id"])
            count_row = conn.execute(
                "SELECT COUNT(*) AS cnt FROM strategies WHERE user_id = ?", (uid,)
            ).fetchone()
            if count_row is not None and int(count_row["cnt"]) == 0:
                _seed_strategies_for_user(conn, uid, ts)

            ledger_cnt = conn.execute(
                "SELECT COUNT(*) AS cnt FROM funds_ledger WHERE user_id = ?", (uid,)
            ).fetchone()
            if ledger_cnt is not None and int(ledger_cnt["cnt"]) == 0:
                cap = float(row["starting_capital"])
                conn.execute(
                    """
                    INSERT INTO funds_ledger (user_id, entry_type, amount, balance_after, note, created_at)
                    VALUES (?, 'INITIAL', ?, ?, 'Opening virtual capital', ?)
                    """,
                    (uid, cap, cap, ts),
                )


def hash_password(password: str, salt: bytes | None = None) -> str:
    """Hash a password using PBKDF2-HMAC-SHA256 with a random 16-byte salt."""
    if not password or len(password) < 4:
        raise ValueError("Password must be at least 4 characters long.")
    salt_bytes = salt if salt is not None else os.urandom(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt_bytes,
        PBKDF2_ITERATIONS,
    )
    return f"pbkdf2_sha256${PBKDF2_ITERATIONS}${salt_bytes.hex()}${digest.hex()}"


def verify_password(password: str, encoded_hash: str) -> bool:
    """Verify a password against a stored PBKDF2 hash string."""
    try:
        algo, iterations_str, salt_hex, digest_hex = encoded_hash.split("$")
        if algo != "pbkdf2_sha256":
            return False
        iterations = int(iterations_str)
        salt_bytes = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(digest_hex)
    except (ValueError, TypeError):
        return False

    candidate = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt_bytes,
        iterations,
    )
    return hmac.compare_digest(candidate, expected)


def create_user(
    db_path: str | Path,
    username: str,
    password: str,
    starting_capital: float = 500_000.0,
    charge_mode: str = "delivery",
) -> dict[str, Any]:
    """Register a new user with an isolated wallet, starter watchlist, and strategy playbook."""
    clean_user = username.strip().lower()
    if len(clean_user) < 3:
        raise ValueError("Username must be at least 3 characters long.")
    if len(clean_user) > 32:
        raise ValueError("Username must be 32 characters or fewer.")
    if not clean_user.replace("_", "").replace("-", "").isalnum():
        raise ValueError("Username may only contain letters, numbers, '-' and '_'.")
    if len(password) < 4:
        raise ValueError("Password must be at least 4 characters long.")
    if starting_capital <= 0:
        raise ValueError("Starting capital must be greater than zero.")
    if charge_mode not in VALID_CHARGE_MODES:
        raise ValueError(f"Unsupported charge mode: {charge_mode}")

    pw_hash = hash_password(password)
    ts = now_ist_iso()

    try:
        with transaction(db_path) as conn:
            cur = conn.execute(
                """
                INSERT INTO users (username, password_hash, starting_capital, charge_mode, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (clean_user, pw_hash, float(starting_capital), charge_mode, ts),
            )
            user_id = int(cur.lastrowid)
            conn.execute(
                "INSERT INTO wallets (user_id, cash_balance, updated_at) VALUES (?, ?, ?)",
                (user_id, float(starting_capital), ts),
            )
            conn.execute(
                """
                INSERT INTO funds_ledger (user_id, entry_type, amount, balance_after, note, created_at)
                VALUES (?, 'INITIAL', ?, ?, 'Opening virtual capital', ?)
                """,
                (user_id, float(starting_capital), float(starting_capital), ts),
            )
            for sym in DEFAULT_WATCHLIST:
                conn.execute(
                    "INSERT INTO watchlist (user_id, symbol, added_at) VALUES (?, ?, ?)",
                    (user_id, sym, ts),
                )
            _seed_strategies_for_user(conn, user_id, ts)
    except sqlite3.IntegrityError as exc:
        raise ValueError(f"Username '{clean_user}' already exists.") from exc

    user = get_user(db_path, user_id)
    assert user is not None
    return user


def authenticate_user(
    db_path: str | Path,
    username: str,
    password: str,
) -> dict[str, Any] | None:
    """Authenticate a user by username and password."""
    clean_user = username.strip().lower()
    if not clean_user or not password:
        return None
    conn = _connect(db_path)
    try:
        row = conn.execute(
            """
            SELECT id, username, password_hash, starting_capital, charge_mode, created_at
            FROM users
            WHERE username = ?
            """,
            (clean_user,),
        ).fetchone()
    finally:
        conn.close()

    if row is None or not verify_password(password, row["password_hash"]):
        return None

    return {
        "id": int(row["id"]),
        "username": str(row["username"]),
        "starting_capital": float(row["starting_capital"]),
        "charge_mode": str(row["charge_mode"]),
        "created_at": str(row["created_at"]),
    }


def get_user(db_path: str | Path, user_id: int) -> dict[str, Any] | None:
    """Fetch public user profile fields by user ID."""
    conn = _connect(db_path)
    try:
        row = conn.execute(
            """
            SELECT id, username, starting_capital, charge_mode, created_at
            FROM users
            WHERE id = ?
            """,
            (user_id,),
        ).fetchone()
    finally:
        conn.close()
    if row is None:
        return None
    return dict(row)


def update_user_charge_mode(
    db_path: str | Path,
    user_id: int,
    charge_mode: str,
) -> None:
    """Update preferred simulated brokerage mode for a user."""
    if charge_mode not in VALID_CHARGE_MODES:
        raise ValueError(f"Invalid charge mode: {charge_mode}")
    with transaction(db_path) as conn:
        conn.execute(
            "UPDATE users SET charge_mode = ? WHERE id = ?",
            (charge_mode, user_id),
        )


def reset_user_account(
    db_path: str | Path,
    user_id: int,
    new_starting_capital: float | None = None,
) -> float:
    """Clear a user's positions and trade history and reset wallet cash."""
    ts = now_ist_iso()
    with transaction(db_path) as conn:
        row = conn.execute(
            "SELECT starting_capital FROM users WHERE id = ?",
            (user_id,),
        ).fetchone()
        if row is None:
            raise ValueError(f"User {user_id} not found.")
        capital = (
            float(new_starting_capital)
            if new_starting_capital is not None
            else float(row["starting_capital"])
        )
        if capital <= 0:
            raise ValueError("Starting capital must be greater than zero.")
        conn.execute(
            "UPDATE users SET starting_capital = ? WHERE id = ?",
            (capital, user_id),
        )
        conn.execute("DELETE FROM positions WHERE user_id = ?", (user_id,))
        conn.execute("DELETE FROM trade_log WHERE user_id = ?", (user_id,))
        conn.execute("DELETE FROM pending_orders WHERE user_id = ?", (user_id,))
        conn.execute("DELETE FROM funds_ledger WHERE user_id = ?", (user_id,))
        conn.execute(
            "UPDATE wallets SET cash_balance = ?, updated_at = ? WHERE user_id = ?",
            (capital, ts, user_id),
        )
        conn.execute(
            """
            INSERT INTO funds_ledger (user_id, entry_type, amount, balance_after, note, created_at)
            VALUES (?, 'RESET', ?, ?, 'Account reset', ?)
            """,
            (user_id, capital, capital, ts),
        )
    return capital


def get_wallet_balance(db_path: str | Path, user_id: int) -> float:
    """Return available virtual cash balance for a user."""
    conn = _connect(db_path)
    try:
        row = conn.execute(
            "SELECT cash_balance FROM wallets WHERE user_id = ?",
            (user_id,),
        ).fetchone()
    finally:
        conn.close()
    if row is None:
        raise ValueError(f"Wallet not found for user {user_id}.")
    return float(row["cash_balance"])


def get_positions(db_path: str | Path, user_id: int) -> list[dict[str, Any]]:
    """Return all open positions belonging to a user."""
    conn = _connect(db_path)
    try:
        rows = conn.execute(
            """
            SELECT id, user_id, symbol, quantity, avg_entry_price, total_buy_charges,
                   stop_loss, target_price, strategy_tag, trade_notes, conviction,
                   opened_at, updated_at
            FROM positions
            WHERE user_id = ?
            ORDER BY opened_at DESC, symbol ASC
            """,
            (user_id,),
        ).fetchall()
    finally:
        conn.close()
    return [dict(r) for r in rows]


def update_position_risk_levels(
    db_path: str | Path,
    user_id: int,
    symbol: str,
    stop_loss: float | None,
    target_price: float | None,
) -> None:
    """Update planned stop-loss and target levels on an open position."""
    ts = now_ist_iso()
    with transaction(db_path) as conn:
        cur = conn.execute(
            """
            UPDATE positions
            SET stop_loss = ?, target_price = ?, updated_at = ?
            WHERE user_id = ? AND symbol = ?
            """,
            (stop_loss, target_price, ts, user_id, symbol),
        )
        if cur.rowcount == 0:
            raise ValueError(f"No open position found for {symbol}.")


def update_position_journal(
    db_path: str | Path,
    user_id: int,
    symbol: str,
    stop_loss: float | None,
    target_price: float | None,
    strategy_tag: str,
    trade_notes: str,
    conviction: int = 3,
) -> None:
    """Update risk levels, strategy, conviction, and live thesis notes for an open position."""
    ts = now_ist_iso()
    clean_strat = strategy_tag.strip() or "Discretionary"
    clean_conv = max(1, min(5, int(conviction)))
    with transaction(db_path) as conn:
        cur = conn.execute(
            """
            UPDATE positions
            SET stop_loss = ?, target_price = ?, strategy_tag = ?,
                trade_notes = ?, conviction = ?, updated_at = ?
            WHERE user_id = ? AND symbol = ?
            """,
            (stop_loss, target_price, clean_strat, trade_notes.strip(), clean_conv, ts, user_id, symbol),
        )
        if cur.rowcount == 0:
            raise ValueError(f"No open position found for {symbol}.")


def get_trade_log(
    db_path: str | Path,
    user_id: int,
    side: str | None = None,
) -> list[dict[str, Any]]:
    """Return chronological trade history rows for a user."""
    conn = _connect(db_path)
    try:
        if side in ("BUY", "SELL"):
            rows = conn.execute(
                """
                SELECT * FROM trade_log
                WHERE user_id = ? AND side = ?
                ORDER BY executed_at ASC, id ASC
                """,
                (user_id, side),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT * FROM trade_log
                WHERE user_id = ?
                ORDER BY executed_at ASC, id ASC
                """,
                (user_id,),
            ).fetchall()
    finally:
        conn.close()
    return [dict(r) for r in rows]


def update_trade_journal(
    db_path: str | Path,
    user_id: int,
    trade_id: int,
    strategy_tag: str,
    notes: str,
    lesson_notes: str,
    setup_tag: str,
    conviction: int = 3,
) -> None:
    """Edit journal thesis, post-trade reflection, setup tag, and conviction for a logged trade."""
    clean_strat = strategy_tag.strip() or "Discretionary"
    clean_conv = max(1, min(5, int(conviction)))
    with transaction(db_path) as conn:
        cur = conn.execute(
            """
            UPDATE trade_log
            SET strategy_tag = ?, notes = ?, lesson_notes = ?, setup_tag = ?, conviction = ?
            WHERE id = ? AND user_id = ?
            """,
            (
                clean_strat,
                notes.strip(),
                lesson_notes.strip(),
                setup_tag.strip(),
                clean_conv,
                int(trade_id),
                int(user_id),
            ),
        )
        if cur.rowcount == 0:
            raise ValueError(f"Trade #{trade_id} not found for current user.")


def get_watchlist(db_path: str | Path, user_id: int) -> list[str]:
    """Return a user's saved watchlist symbols."""
    conn = _connect(db_path)
    try:
        rows = conn.execute(
            "SELECT symbol FROM watchlist WHERE user_id = ? ORDER BY id ASC",
            (user_id,),
        ).fetchall()
    finally:
        conn.close()
    return [str(r["symbol"]) for r in rows]


def add_to_watchlist(db_path: str | Path, user_id: int, symbol: str) -> bool:
    """Add a symbol to the user's watchlist. Returns True if inserted, False if duplicate."""
    ts = now_ist_iso()
    try:
        with transaction(db_path) as conn:
            conn.execute(
                "INSERT INTO watchlist (user_id, symbol, added_at) VALUES (?, ?, ?)",
                (user_id, symbol.strip().upper(), ts),
            )
        return True
    except sqlite3.IntegrityError:
        return False


def remove_from_watchlist(db_path: str | Path, user_id: int, symbol: str) -> None:
    """Remove a symbol from the user's watchlist."""
    with transaction(db_path) as conn:
        conn.execute(
            "DELETE FROM watchlist WHERE user_id = ? AND symbol = ?",
            (user_id, symbol.strip().upper()),
        )


def get_strategies(db_path: str | Path, user_id: int) -> list[dict[str, Any]]:
    """Return all user-defined trading strategies and their playbook notes."""
    conn = _connect(db_path)
    try:
        rows = conn.execute(
            """
            SELECT id, user_id, name, playbook_notes, target_rr, timeframe, updated_at
            FROM strategies
            WHERE user_id = ?
            ORDER BY name ASC
            """,
            (user_id,),
        ).fetchall()
    finally:
        conn.close()
    return [dict(r) for r in rows]


def upsert_strategy(
    db_path: str | Path,
    user_id: int,
    name: str,
    playbook_notes: str,
    target_rr: str = "1:2",
    timeframe: str = "Swing",
) -> dict[str, Any]:
    """Create or update a strategy and its playbook notes for a user."""
    clean_name = name.strip()
    if len(clean_name) < 2:
        raise ValueError("Strategy name must be at least 2 characters.")
    ts = now_ist_iso()
    with transaction(db_path) as conn:
        existing = conn.execute(
            "SELECT id FROM strategies WHERE user_id = ? AND LOWER(name) = LOWER(?)",
            (user_id, clean_name),
        ).fetchone()
        if existing is None:
            cur = conn.execute(
                """
                INSERT INTO strategies (user_id, name, playbook_notes, target_rr, timeframe, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (user_id, clean_name, playbook_notes.strip(), target_rr.strip() or "1:2", timeframe.strip() or "Swing", ts),
            )
            strat_id = int(cur.lastrowid)
        else:
            strat_id = int(existing["id"])
            conn.execute(
                """
                UPDATE strategies
                SET name = ?, playbook_notes = ?, target_rr = ?, timeframe = ?, updated_at = ?
                WHERE id = ?
                """,
                (clean_name, playbook_notes.strip(), target_rr.strip() or "1:2", timeframe.strip() or "Swing", ts, strat_id),
            )

        row = conn.execute("SELECT * FROM strategies WHERE id = ?", (strat_id,)).fetchone()
        assert row is not None
        return dict(row)


def delete_strategy(db_path: str | Path, user_id: int, strategy_id: int) -> None:
    """Delete a strategy from the user's playbook."""
    with transaction(db_path) as conn:
        conn.execute(
            "DELETE FROM strategies WHERE id = ? AND user_id = ?",
            (int(strategy_id), int(user_id)),
        )


def get_pending_orders(
    db_path: str | Path,
    user_id: int,
    status: str | None = "OPEN",
) -> list[dict[str, Any]]:
    """Return limit/GTT orders for a user, optionally filtered by status."""
    conn = _connect(db_path)
    try:
        if status is not None:
            rows = conn.execute(
                """
                SELECT * FROM pending_orders
                WHERE user_id = ? AND status = ?
                ORDER BY created_at DESC, id DESC
                """,
                (user_id, status),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT * FROM pending_orders
                WHERE user_id = ?
                ORDER BY created_at DESC, id DESC
                """,
                (user_id,),
            ).fetchall()
    finally:
        conn.close()
    return [dict(r) for r in rows]


def get_funds_ledger(db_path: str | Path, user_id: int) -> list[dict[str, Any]]:
    """Return virtual deposit/withdrawal ledger entries for a user."""
    conn = _connect(db_path)
    try:
        rows = conn.execute(
            """
            SELECT * FROM funds_ledger
            WHERE user_id = ?
            ORDER BY created_at DESC, id DESC
            """,
            (user_id,),
        ).fetchall()
    finally:
        conn.close()
    return [dict(r) for r in rows]


def get_net_deposits(db_path: str | Path, user_id: int) -> float:
    """Return net deposits minus withdrawals since account creation/reset."""
    conn = _connect(db_path)
    try:
        row = conn.execute(
            """
            SELECT COALESCE(SUM(
                CASE
                    WHEN entry_type = 'DEPOSIT' THEN amount
                    WHEN entry_type = 'WITHDRAW' THEN -amount
                    ELSE 0.0
                END
            ), 0.0) AS net_flow
            FROM funds_ledger
            WHERE user_id = ?
            """,
            (user_id,),
        ).fetchone()
    finally:
        conn.close()
    return round(float(row["net_flow"]) if row is not None else 0.0, 2)


def adjust_wallet_funds(
    db_path: str | Path,
    user_id: int,
    entry_type: str,
    amount: float,
    note: str = "",
) -> float:
    """Deposit or withdraw virtual capital atomically and record in funds_ledger."""
    if entry_type not in ("DEPOSIT", "WITHDRAW"):
        raise ValueError("entry_type must be DEPOSIT or WITHDRAW.")
    if amount <= 0:
        raise ValueError("Amount must be greater than zero.")

    ts = now_ist_iso()
    clean_amount = round(float(amount), 2)
    with transaction(db_path) as conn:
        wallet = conn.execute(
            "SELECT cash_balance FROM wallets WHERE user_id = ?",
            (user_id,),
        ).fetchone()
        if wallet is None:
            raise ValueError(f"Wallet not found for user {user_id}.")
        current_cash = float(wallet["cash_balance"])
        if entry_type == "WITHDRAW":
            if current_cash < clean_amount:
                raise ValueError(
                    f"Cannot withdraw ₹{clean_amount:,.2f}; only ₹{current_cash:,.2f} free cash available."
                )
            new_cash = round(current_cash - clean_amount, 2)
        else:
            new_cash = round(current_cash + clean_amount, 2)

        conn.execute(
            "UPDATE wallets SET cash_balance = ?, updated_at = ? WHERE user_id = ?",
            (new_cash, ts, user_id),
        )
        conn.execute(
            """
            INSERT INTO funds_ledger (user_id, entry_type, amount, balance_after, note, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (user_id, entry_type, clean_amount, new_cash, note.strip() or entry_type.title(), ts),
        )
    return new_cash
