#!/usr/bin/env python3
"""Database migration script from Aegis v1 to v2.

Performs additive schema updates, bench PK migration, equity snapshot backfilling,
atomic transaction execution, integrity verification, and rollback capabilities.
"""

from __future__ import annotations

import argparse
import shutil
import sqlite3
import sys
from pathlib import Path


def get_column_names(conn: sqlite3.Connection, table_name: str) -> set[str]:
    """Retrieve column names for a SQLite table."""
    cursor = conn.execute(f"PRAGMA table_info({table_name})")
    return {row[1] for row in cursor.fetchall()}


def get_pk_columns(conn: sqlite3.Connection, table_name: str) -> list[str]:
    """Retrieve primary key columns for a SQLite table."""
    cursor = conn.execute(f"PRAGMA table_info({table_name})")
    return [row[1] for row in cursor.fetchall() if row[5] > 0]


def table_exists(conn: sqlite3.Connection, table_name: str) -> bool:
    """Check if a table exists in SQLite database."""
    cursor = conn.execute(
        "SELECT count(*) FROM sqlite_master WHERE type='table' AND name=?",
        (table_name,),
    )
    row = cursor.fetchone()
    return bool(row and row[0] > 0)


def migrate_database(
    db_path: Path,
    dry_run: bool = False,
    backup: bool = True,
    backup_path: Path | None = None,
    force: bool = False,
) -> int:
    """Migrate SQLite database from v1 schema to v2 (user_version = 3)."""
    if not db_path.exists():
        print(f"Error: Database file does not exist: {db_path}", file=sys.stderr)
        return 1

    if backup_path is None:
        backup_path = db_path.with_name(f"{db_path.name}.v1.bak")

    # Connect read-only first to inspect state
    conn_ro = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        # 1. Integrity check
        cursor = conn_ro.execute("PRAGMA integrity_check")
        row = cursor.fetchone()
        if not row or row[0] != "ok":
            print(
                f"Error: Database failed integrity check before migration: {row}", file=sys.stderr
            )
            return 1

        # 2. Check user_version
        cursor = conn_ro.execute("PRAGMA user_version")
        version_row = cursor.fetchone()
        current_version = version_row[0] if version_row else 0
        if current_version >= 3:
            print(
                f"Database {db_path} is already at version {current_version} >= 3. Nothing to do."
            )
            return 0

        # 3. Check for open active positions
        if table_exists(conn_ro, "active_position"):
            cursor = conn_ro.execute("SELECT count(*) FROM active_position")
            active_count = cursor.fetchone()[0]
            if active_count > 0 and not force:
                print(
                    "Error: Migration refused: active_position table contains an open position. "
                    "Close or flatten position before migrating.",
                    file=sys.stderr,
                )
                return 2

        # 4. Measure initial row counts
        bench_count_before = 0
        if table_exists(conn_ro, "bench"):
            cursor = conn_ro.execute("SELECT count(*) FROM bench")
            bench_count_before = cursor.fetchone()[0]

        trade_count_before = 0
        if table_exists(conn_ro, "trade_history"):
            cursor = conn_ro.execute("SELECT count(*) FROM trade_history")
            trade_count_before = cursor.fetchone()[0]
    finally:
        conn_ro.close()

    if dry_run:
        print(f"[DRY-RUN] Would migrate {db_path} from version {current_version} to version 3:")
        print("  - Add columns initial_size_usd, realized_usd to active_position")
        print("  - Create table equity_snapshots and backfill from bankroll_snapshot")
        print("  - Create table order_intents")
        print(f"  - Migrate bench table ({bench_count_before} rows) to token_address PK")
        print(f"  - Preserve trade_history ({trade_count_before} rows)")
        print(f"  - Backup target: {backup_path}")
        print("  - Set PRAGMA user_version = 3")
        return 0

    # Create backup before modification
    if backup:
        # Checkpoint WAL first before copying
        conn_chk = sqlite3.connect(str(db_path))
        try:
            conn_chk.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        finally:
            conn_chk.close()
        shutil.copy2(db_path, backup_path)
        print(f"Created backup at {backup_path}")

    # Perform atomic migration
    conn = sqlite3.connect(str(db_path), isolation_level=None)
    try:
        conn.execute("PRAGMA foreign_keys = OFF")
        conn.execute("BEGIN IMMEDIATE")

        # 1. active_position additive columns
        if table_exists(conn, "active_position"):
            cols = get_column_names(conn, "active_position")
            if "initial_size_usd" not in cols:
                conn.execute(
                    "ALTER TABLE active_position ADD COLUMN "
                    "initial_size_usd REAL NOT NULL DEFAULT 0.0"
                )
            if "realized_usd" not in cols:
                conn.execute(
                    "ALTER TABLE active_position ADD COLUMN realized_usd REAL NOT NULL DEFAULT 0.0"
                )
            conn.execute(
                "UPDATE active_position SET initial_size_usd = size_usd "
                "WHERE initial_size_usd = 0.0 AND size_usd > 0.0"
            )
            if "realized_proceeds_usd" in cols:
                conn.execute(
                    "UPDATE active_position SET realized_usd = "
                    "COALESCE(realized_proceeds_usd, 0.0) WHERE realized_usd = 0.0"
                )

        # 2. Additive tables: equity_snapshots and order_intents
        conn.execute("""
            CREATE TABLE IF NOT EXISTS equity_snapshots (
                ts INTEGER PRIMARY KEY,
                equity_usd REAL NOT NULL
            );
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS order_intents (
                intent_id TEXT PRIMARY KEY,
                kind TEXT NOT NULL,
                token_address TEXT NOT NULL,
                status TEXT NOT NULL,
                created_at INTEGER NOT NULL,
                tx_ref TEXT,
                detail TEXT
            );
        """)

        # Backfill equity_snapshots from bankroll_snapshot if present
        if table_exists(conn, "bankroll_snapshot"):
            conn.execute("""
                INSERT OR IGNORE INTO equity_snapshots (ts, equity_usd)
                SELECT ts, bankroll_usd FROM bankroll_snapshot
            """)

        # 3. bench primary key migration
        if table_exists(conn, "bench"):
            pk_cols = get_pk_columns(conn, "bench")
            if pk_cols != ["token_address"]:
                conn.execute("""
                    CREATE TABLE IF NOT EXISTS bench_v3 (
                        token_address TEXT PRIMARY KEY,
                        ticker TEXT,
                        network TEXT,
                        reason TEXT NOT NULL,
                        category TEXT,
                        benched_at INTEGER NOT NULL,
                        until_timestamp INTEGER NOT NULL
                    );
                """)
                conn.execute("""
                    INSERT OR REPLACE INTO bench_v3 (
                        token_address, ticker, network, reason,
                        category, benched_at, until_timestamp
                    )
                    SELECT
                        token_address, ticker, network, reason,
                        category, benched_at, MAX(until_timestamp)
                    FROM bench GROUP BY token_address;
                """)
                conn.execute("DROP TABLE bench")
                conn.execute("ALTER TABLE bench_v3 RENAME TO bench")
                conn.execute("""
                    CREATE INDEX IF NOT EXISTS idx_bench_lookup
                    ON bench (token_address, until_timestamp);
                """)

        conn.execute("PRAGMA user_version = 3")
        conn.execute("COMMIT")
        print("Migration completed successfully. Set PRAGMA user_version = 3.")
    except Exception as exc:
        conn.execute("ROLLBACK")
        print(f"Error during migration, rolled back: {exc}", file=sys.stderr)
        return 1
    finally:
        conn.close()

    # Post-migration verification
    conn_verify = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        cursor = conn_verify.execute("PRAGMA integrity_check")
        row = cursor.fetchone()
        if not row or row[0] != "ok":
            print(f"Error: Post-migration integrity check failed: {row}", file=sys.stderr)
            return 1

        if table_exists(conn_verify, "bench"):
            cursor = conn_verify.execute("SELECT count(*) FROM bench")
            bench_count_after = cursor.fetchone()[0]
            print(f"Bench row count: before={bench_count_before}, after={bench_count_after}")

        if table_exists(conn_verify, "trade_history"):
            cursor = conn_verify.execute("SELECT count(*) FROM trade_history")
            trade_count_after = cursor.fetchone()[0]
            if trade_count_after != trade_count_before:
                print(
                    f"Error: trade count mismatch: {trade_count_before} vs {trade_count_after}",
                    file=sys.stderr,
                )
                return 1
            print(f"trade_history row count preserved: {trade_count_after}")
    finally:
        conn_verify.close()

    return 0


def rollback_database(db_path: Path, backup_path: Path | None = None) -> int:
    """Restore database from backup file."""
    if backup_path is None:
        backup_path = db_path.with_name(f"{db_path.name}.v1.bak")

    if not backup_path.exists():
        print(f"Error: Backup file does not exist: {backup_path}", file=sys.stderr)
        return 1

    shutil.copy2(backup_path, db_path)
    # Remove WAL/SHM if they exist
    wal_path = Path(f"{db_path}-wal")
    shm_path = Path(f"{db_path}-shm")
    if wal_path.exists():
        wal_path.unlink()
    if shm_path.exists():
        shm_path.unlink()

    print(f"Successfully rolled back {db_path} from {backup_path}")
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(description="Migrate Aegis SQLite database from v1 to v2.")
    parser.add_argument("--db", type=Path, default=Path("data/aegis.db"), help="Path to database")
    parser.add_argument(
        "--dry-run", action="store_true", help="Preview migration without modifying"
    )
    parser.add_argument(
        "--backup", action="store_true", default=True, help="Create backup copy before migration"
    )
    parser.add_argument(
        "--no-backup", dest="backup", action="store_false", help="Skip backup creation"
    )
    parser.add_argument(
        "--backup-path", type=Path, default=None, help="Custom backup destination path"
    )
    parser.add_argument("--rollback", action="store_true", help="Restore database from backup")
    parser.add_argument(
        "--force", action="store_true", help="Force migration even if open position exists"
    )

    args = parser.parse_args()

    if args.rollback:
        sys.exit(rollback_database(args.db, args.backup_path))

    sys.exit(
        migrate_database(
            args.db,
            dry_run=args.dry_run,
            backup=args.backup,
            backup_path=args.backup_path,
            force=args.force,
        )
    )


if __name__ == "__main__":
    main()
