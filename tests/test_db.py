import asyncio
from pathlib import Path

import pytest

from database.db import Database

pytestmark = [pytest.mark.asyncio, pytest.mark.recovery]



async def test_database_init_creates_tables(tmp_path: Path) -> None:
    db_path = tmp_path / "test.db"
    db = Database(str(db_path))
    await db.init()
    assert db.read_conn is not None

    async with db.read_conn.execute("SELECT name FROM sqlite_master WHERE type='table'") as cursor:
        tables = [row[0] for row in await cursor.fetchall()]

    assert "active_position" in tables
    assert "bench" in tables
    assert "trade_history" in tables
    assert "position_event" in tables
    assert "order_intent" in tables
    assert "system_state" in tables
    assert "bankroll_snapshot" in tables
    assert "candidate_log" in tables
    assert "execution_fill" in tables
    assert "execution_cost" in tables

    # PRAGMAs check
    async with db.read_conn.execute("PRAGMA journal_mode") as cursor:
        row = await cursor.fetchone()
        assert row is not None and row[0].lower() == "wal"
    async with db.read_conn.execute("PRAGMA synchronous") as cursor:
        row = await cursor.fetchone()
        assert row is not None and row[0] == 1  # NORMAL is 1

    await db.close()


async def test_database_idempotent_init(tmp_path: Path) -> None:
    db_path = tmp_path / "test.db"
    db = Database(str(db_path))
    await db.init()
    await db.init()  # Should not raise
    await db.close()


async def test_database_write_lock(tmp_path: Path) -> None:
    db_path = tmp_path / "test.db"
    db = Database(str(db_path))
    await db.init()
    assert db.read_conn is not None

    # Test that write_lock is used
    assert isinstance(db.write_lock, asyncio.Lock)

    # Simple write operation
    async with db.write_lock:
        if db.write_conn:
            await db.write_conn.execute("BEGIN IMMEDIATE")
            await db.write_conn.execute(
                "INSERT INTO system_state (key, value, updated_at) VALUES ('test', 'val', 1)"
            )
            await db.write_conn.execute("COMMIT")

    async with db.read_conn.execute("SELECT value FROM system_state WHERE key='test'") as cursor:
        row = await cursor.fetchone()
        assert row is not None and row[0] == "val"

    await db.close()
