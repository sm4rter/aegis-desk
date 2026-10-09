from pathlib import Path
from typing import Any

import pytest

from database.book import Book
from database.db import Database

pytestmark = pytest.mark.asyncio



async def test_book_close_position_atomic(tmp_path: Path) -> None:
    db = Database(str(tmp_path / "test.db"))
    await db.init()
    book = Book(db)

    now = 1700000000
    pos_key = "key2"

    await book.try_reserve_position(
        position_key=pos_key,
        ticker="BOB",
        token_address="0xBOB",
        network="solana",
        entry_price=1.0,
        size_usd=100.0,
        trailing_stop_price=0.9,
        now=now,
    )

    # Mocking confirmed fills and costs
    async with db.write_lock:
        assert db.write_conn is not None
        await db.write_conn.execute(
            "INSERT INTO order_intent "
            "(id, position_key, side, network, token_address, state, created_at, updated_at) "
            "VALUES (1, 'key2', 'BUY', 'solana', '0xBOB', 'CONFIRMED', 1, 1)"
        )
        await db.write_conn.execute(
            "INSERT INTO order_intent "
            "(id, position_key, side, network, token_address, state, created_at, updated_at) "
            "VALUES (2, 'key2', 'SELL', 'solana', '0xBOB', 'CONFIRMED', 2, 2)"
        )
        await db.write_conn.execute(
            "INSERT INTO execution_fill "
            "(intent_id, network, token_address, side, tokens_raw, decimals, "
            "price_usd, usd_value, fees_usd, tx_id, ts, is_paper) "
            "VALUES (1, 'solana', '0xBOB', 'BUY', '100000000', 6, "
            "'1.0', '100.0', '0.5', 'tx1', 10, 1)"
        )
        await db.write_conn.execute(
            "INSERT INTO execution_fill "
            "(intent_id, network, token_address, side, tokens_raw, decimals, "
            "price_usd, usd_value, fees_usd, tx_id, ts, is_paper) "
            "VALUES (2, 'solana', '0xBOB', 'SELL', '100000000', 6, "
            "'1.5', '150.0', '0.5', 'tx2', 20, 1)"
        )
        await db.write_conn.execute(
            "INSERT INTO execution_cost "
            "(intent_id, position_key, cost_kind, amount_native, amount_usd, ts) "
            "VALUES (1, 'key2', 'network_fee', '0.001', '0.2', 10)"
        )

    await book.close_position(
        exit_reason="TP2",
        exit_tx="tx2",
        bankroll_usd=1050.0,
        bench_until=2000000000,
        bench_reason="exit_profit",
        bench_category="medium",
        now=now + 60,
    )

    assert db.read_conn is not None

    # Check that position is gone
    async with db.read_conn.execute("SELECT * FROM active_position") as cursor:
        active = await cursor.fetchall()
        assert not active

    # Check trade_history
    async with db.read_conn.execute(
        "SELECT * FROM trade_history WHERE token_address = '0xBOB'"
    ) as cursor:
        trades: list[Any] = list(await cursor.fetchall())
        assert len(trades) == 1
        assert trades[0]["exit_reason"] == "TP2"
        # Total sell proceeds: 150.0
        # Entry notional: 100.0
        # Fees: fill1(0.5) + fill2(0.5) + cost1(0.2) = 1.2
        # PnL = 150.0 - 100.0 - 1.2 = 48.8
        assert float(trades[0]["pnl_usd"]) == 48.8

    # Check bench
    async with db.read_conn.execute("SELECT * FROM bench WHERE token_address = '0xBOB'") as cursor:
        benches: list[Any] = list(await cursor.fetchall())
        assert len(benches) == 1
        assert benches[0]["reason"] == "exit_profit"

    # Check system_state
    async with db.read_conn.execute(
        "SELECT * FROM system_state WHERE key = 'consecutive_losses'"
    ) as cursor:
        losses = await cursor.fetchone()
        assert losses is not None
        assert losses["value"] == "0"

    await db.close()


async def test_book_close_position_loss(tmp_path: Path) -> None:
    db = Database(str(tmp_path / "test.db"))
    await db.init()
    book = Book(db)
    now = 1700000000
    pos_key = "key3"

    await book.try_reserve_position(
        position_key=pos_key,
        ticker="ALICE",
        token_address="0xALICE",
        network="solana",
        entry_price=1.0,
        size_usd=100.0,
        trailing_stop_price=0.9,
        now=now,
    )

    # Mocking confirmed fills and costs
    async with db.write_lock:
        assert db.write_conn is not None
        await db.write_conn.execute(
            "INSERT INTO order_intent "
            "(id, position_key, side, network, token_address, state, created_at, updated_at) "
            "VALUES (1, 'key3', 'BUY', 'solana', '0xALICE', 'CONFIRMED', 1, 1)"
        )
        await db.write_conn.execute(
            "INSERT INTO order_intent "
            "(id, position_key, side, network, token_address, state, created_at, updated_at) "
            "VALUES (2, 'key3', 'SELL', 'solana', '0xALICE', 'CONFIRMED', 2, 2)"
        )
        await db.write_conn.execute(
            "INSERT INTO execution_fill "
            "(intent_id, network, token_address, side, tokens_raw, decimals, "
            "price_usd, usd_value, fees_usd, tx_id, ts, is_paper) "
            "VALUES (1, 'solana', '0xALICE', 'BUY', '100', 0, '1.0', '100.0', '0.0', 'tx1', 10, 1)"
        )
        await db.write_conn.execute(
            "INSERT INTO execution_fill "
            "(intent_id, network, token_address, side, tokens_raw, decimals, "
            "price_usd, usd_value, fees_usd, tx_id, ts, is_paper) "
            "VALUES (2, 'solana', '0xALICE', 'SELL', '100', 0, '0.5', '50.0', '0.0', 'tx2', 20, 1)"
        )

    await book.close_position(
        exit_reason="STOP",
        exit_tx="tx2",
        bankroll_usd=950.0,
        bench_until=2000000000,
        bench_reason="exit_loss",
        bench_category="permanent",
        now=now + 60,
    )

    assert db.read_conn is not None

    # Check system_state for consecutive_losses
    async with db.read_conn.execute(
        "SELECT * FROM system_state WHERE key = 'consecutive_losses'"
    ) as cursor:
        losses = await cursor.fetchone()
        assert losses is not None
        assert losses["value"] == "1"

    await db.close()
