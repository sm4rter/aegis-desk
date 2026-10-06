import pytest

from database.book import Book
from database.db import Database

pytestmark = pytest.mark.asyncio

async def test_book_close_position_atomic(tmp_path):
    db = Database(str(tmp_path / "test.db"))
    await db.init()
    book = Book(db)

    await book.try_reserve_position(
        position_key="key2", ticker="BOB", token_address="0xBOB", network="solana",
        entry_price=1.0, size_usd=100.0, trailing_stop_price=0.9
    )

    await book.close_position(
        exit_price=1.5,
        pnl_usd=50.0,
        pnl_percent=0.5,
        exit_reason="TP2",
        fees_usd=1.0,
        holding_seconds=60,
        exit_tx="tx1",
        bankroll_usd=1050.0,
        bench_until=2000000000,
        bench_reason="exit_profit",
        bench_category="medium"
    )

    # Check that position is gone
    async with db.read_conn.execute("SELECT * FROM active_position") as cursor:
        assert not await cursor.fetchall()

    # Check trade_history
    async with db.read_conn.execute("SELECT * FROM trade_history WHERE token_address = '0xBOB'") as cursor:
        trades = await cursor.fetchall()
        assert len(trades) == 1
        assert trades[0]["exit_reason"] == "TP2"
        assert trades[0]["pnl_usd"] == 50.0

    # Check bench
    async with db.read_conn.execute("SELECT * FROM bench WHERE token_address = '0xBOB'") as cursor:
        benches = await cursor.fetchall()
        assert len(benches) == 1
        assert benches[0]["reason"] == "exit_profit"

    # Check system_state
    async with db.read_conn.execute("SELECT * FROM system_state WHERE key = 'consecutive_losses'") as cursor:
        losses = await cursor.fetchone()
        assert losses["value"] == "0"

    await db.close()

async def test_book_close_position_loss(tmp_path):
    db = Database(str(tmp_path / "test.db"))
    await db.init()
    book = Book(db)

    await book.try_reserve_position(
        position_key="key3", ticker="ALICE", token_address="0xALICE", network="solana",
        entry_price=1.0, size_usd=100.0, trailing_stop_price=0.9
    )

    await book.close_position(
        exit_price=0.5,
        pnl_usd=-50.0,
        pnl_percent=-0.5,
        exit_reason="STOP",
        fees_usd=1.0,
        holding_seconds=60,
        exit_tx="tx2",
        bankroll_usd=950.0,
        bench_until=2000000000,
        bench_reason="exit_loss",
        bench_category="permanent"
    )

    # Check system_state for consecutive_losses
    async with db.read_conn.execute("SELECT * FROM system_state WHERE key = 'consecutive_losses'") as cursor:
        losses = await cursor.fetchone()
        assert losses["value"] == "1"

    await db.close()
