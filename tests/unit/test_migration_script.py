"""Unit tests for SQLite database migration script (scripts/migrate_db_v1_to_v2.py).

Verifies Phase 5 requirements:
- Row counts preserved for bench and trade_history
- PRAGMA integrity_check returns ok
- Idempotent: second run changes nothing
- --dry-run writes nothing
- Refusal when active_position is open
- Backup file creation and rollback restoration
"""

from __future__ import annotations

import sqlite3
import subprocess
import sys
from pathlib import Path

LEGACY_V1_SCHEMA = """
PRAGMA user_version = 1;

CREATE TABLE active_position (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    ticker TEXT NOT NULL,
    token_address TEXT NOT NULL UNIQUE,
    network TEXT NOT NULL,
    opened_at INTEGER NOT NULL,
    entry_price REAL NOT NULL,
    peak_price REAL NOT NULL,
    size_usd REAL NOT NULL,
    tokens_held REAL NOT NULL,
    trailing_stop_price REAL NOT NULL,
    stage TEXT NOT NULL DEFAULT 'RUNNING',
    initial_tokens REAL NOT NULL DEFAULT 0,
    realized_proceeds_usd REAL NOT NULL DEFAULT 0,
    fees_usd REAL NOT NULL DEFAULT 0,
    entry_liquidity_usd REAL NOT NULL DEFAULT 0,
    entry_tx TEXT,
    is_paper INTEGER NOT NULL DEFAULT 1,
    updated_at INTEGER NOT NULL
);

CREATE TABLE bench (
    network TEXT NOT NULL,
    token_address TEXT NOT NULL,
    ticker TEXT,
    reason TEXT NOT NULL,
    category TEXT NOT NULL,
    benched_at INTEGER NOT NULL,
    until_timestamp INTEGER NOT NULL,
    PRIMARY KEY (network, token_address)
);

CREATE TABLE trade_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    token_address TEXT NOT NULL,
    ticker TEXT NOT NULL,
    network TEXT NOT NULL,
    opened_at INTEGER NOT NULL,
    closed_at INTEGER NOT NULL,
    entry_price REAL NOT NULL,
    exit_price REAL NOT NULL,
    size_usd REAL NOT NULL,
    pnl_usd REAL NOT NULL,
    pnl_percent REAL NOT NULL,
    exit_reason TEXT NOT NULL,
    fees_usd REAL NOT NULL DEFAULT 0,
    holding_seconds INTEGER NOT NULL DEFAULT 0,
    entry_tx TEXT,
    exit_tx TEXT,
    is_paper INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE bankroll_snapshot (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts INTEGER NOT NULL,
    bankroll_usd REAL NOT NULL,
    is_paper INTEGER NOT NULL CHECK (is_paper IN (0,1))
);
"""


def create_synthetic_v1_db(db_path: Path, populate_active: bool = False) -> None:
    """Create a synthetic legacy v1 database populated with sample data."""
    conn = sqlite3.connect(str(db_path))
    conn.executescript(LEGACY_V1_SCHEMA)

    # Insert sample bench records (including duplicate token on another network)
    conn.execute(
        "INSERT INTO bench VALUES ('solana', 'TokenA1', 'A1', 'honeypot', 'permanent', 1000, 2000)"
    )
    conn.execute(
        "INSERT INTO bench VALUES ('base', 'TokenB2', 'B2', 'fake_socials', 'medium', 1000, 1500)"
    )
    conn.execute(
        "INSERT INTO bench VALUES "
        "('solana', 'TokenC3', 'C3', 'low_liquidity', 'floating', 1000, 1100)"
    )

    # Insert sample trade history
    conn.execute(
        "INSERT INTO trade_history (token_address, ticker, network, opened_at, closed_at, "
        "entry_price, exit_price, size_usd, pnl_usd, pnl_percent, exit_reason) "
        "VALUES ('TokenOld', 'OLD', 'solana', 500, 600, 1.0, 1.2, 50.0, 10.0, 0.20, 'tp1_hit')"
    )
    conn.execute(
        "INSERT INTO trade_history (token_address, ticker, network, opened_at, closed_at, "
        "entry_price, exit_price, size_usd, pnl_usd, pnl_percent, exit_reason) "
        "VALUES ('TokenLoss', 'LOSS', 'base', 700, 750, 2.0, 1.7, 40.0, -6.0, -0.15, 'stop_loss')"
    )

    # Insert sample bankroll snapshot
    conn.execute(
        "INSERT INTO bankroll_snapshot (ts, bankroll_usd, is_paper) VALUES (1000, 1000.0, 1)"
    )
    conn.execute(
        "INSERT INTO bankroll_snapshot (ts, bankroll_usd, is_paper) VALUES (1060, 1010.0, 1)"
    )

    if populate_active:
        conn.execute(
            "INSERT INTO active_position (id, ticker, token_address, network, opened_at, "
            "entry_price, peak_price, size_usd, tokens_held, trailing_stop_price, updated_at) "
            "VALUES (1, 'OPEN', 'TokenOpen1', 'solana', 1000, 1.0, 1.05, 50.0, 50.0, 0.95, 1010)"
        )

    conn.commit()
    conn.close()


def test_dry_run_writes_nothing(tmp_path: Path) -> None:
    """--dry-run previews migration without modifying the database on disk."""
    db_file = tmp_path / "test_dry_run.db"
    create_synthetic_v1_db(db_file)
    initial_bytes = db_file.read_bytes()

    res = subprocess.run(
        [sys.executable, "scripts/migrate_db_v1_to_v2.py", "--db", str(db_file), "--dry-run"],
        capture_output=True,
        text=True,
    )
    assert res.returncode == 0
    assert "[DRY-RUN]" in res.stdout
    assert db_file.read_bytes() == initial_bytes


def test_refuse_when_active_position_open(tmp_path: Path) -> None:
    """Migration is strictly refused when active_position is occupied."""
    db_file = tmp_path / "test_open_refusal.db"
    create_synthetic_v1_db(db_file, populate_active=True)

    res = subprocess.run(
        [sys.executable, "scripts/migrate_db_v1_to_v2.py", "--db", str(db_file)],
        capture_output=True,
        text=True,
    )
    assert res.returncode == 2
    assert "active_position table contains an open position" in res.stderr


def test_migration_lifecycle_and_idempotency(tmp_path: Path) -> None:
    """Migrate synthetic v1 DB: verify preservation, integrity, idempotency, and rollback."""
    db_file = tmp_path / "test_migration.db"
    backup_file = tmp_path / "test_migration.db.v1.bak"
    create_synthetic_v1_db(db_file, populate_active=False)

    # 1. Run migration
    res = subprocess.run(
        [
            sys.executable,
            "scripts/migrate_db_v1_to_v2.py",
            "--db",
            str(db_file),
            "--backup-path",
            str(backup_file),
        ],
        capture_output=True,
        text=True,
    )
    assert res.returncode == 0
    assert "Migration completed successfully" in res.stdout
    assert backup_file.exists()

    # 2. Inspect post-migration DB state
    conn = sqlite3.connect(str(db_file))
    cur = conn.execute("PRAGMA user_version")
    assert cur.fetchone()[0] == 3

    cur = conn.execute("PRAGMA integrity_check")
    assert cur.fetchone()[0] == "ok"

    # Row count preservation
    cur = conn.execute("SELECT count(*) FROM bench")
    assert cur.fetchone()[0] == 3

    cur = conn.execute("SELECT count(*) FROM trade_history")
    assert cur.fetchone()[0] == 2

    # Additive columns exist
    cur = conn.execute("PRAGMA table_info(active_position)")
    active_cols = {row[1] for row in cur.fetchall()}
    assert "initial_size_usd" in active_cols
    assert "realized_usd" in active_cols

    # Bench PK is token_address
    cur = conn.execute("PRAGMA table_info(bench)")
    bench_pks = [row[1] for row in cur.fetchall() if row[5] > 0]
    assert bench_pks == ["token_address"]

    # Equity snapshots backfilled
    cur = conn.execute("SELECT count(*) FROM equity_snapshots")
    assert cur.fetchone()[0] == 2

    conn.close()

    # 3. Second run changes nothing (idempotent)
    res2 = subprocess.run(
        [sys.executable, "scripts/migrate_db_v1_to_v2.py", "--db", str(db_file)],
        capture_output=True,
        text=True,
    )
    assert res2.returncode == 0
    assert "already at version 3" in res2.stdout

    # 4. Rollback restores database
    res_rollback = subprocess.run(
        [
            sys.executable,
            "scripts/migrate_db_v1_to_v2.py",
            "--db",
            str(db_file),
            "--backup-path",
            str(backup_file),
            "--rollback",
        ],
        capture_output=True,
        text=True,
    )
    assert res_rollback.returncode == 0
    assert "Successfully rolled back" in res_rollback.stdout

    conn_rolled = sqlite3.connect(str(db_file))
    cur = conn_rolled.execute("PRAGMA user_version")
    assert cur.fetchone()[0] == 1
    conn_rolled.close()
