import asyncio
from pathlib import Path

import pytest

from database.book import Book
from database.db import Database

pytestmark = pytest.mark.asyncio


async def test_db_01_pragmas_and_integrity_check(tmp_path: Path) -> None:
    """[DB-01] aiosqlite, WAL journal mode, synchronous=NORMAL, foreign_keys=ON, busy_timeout=5000,
    one writer serialized by write_lock; PRAGMA integrity_check must return ok.
    """
    db_file = tmp_path / "test_db01.db"
    db = Database(str(db_file))
    await db.init()

    assert db.read_conn is not None
    assert db.write_conn is not None

    async with db.read_conn.execute("PRAGMA journal_mode") as cur:
        row = await cur.fetchone()
        assert row is not None and row[0].lower() == "wal"

    async with db.read_conn.execute("PRAGMA synchronous") as cur:
        row = await cur.fetchone()
        assert row is not None and row[0] == 1  # 1 == NORMAL

    async with db.read_conn.execute("PRAGMA foreign_keys") as cur:
        row = await cur.fetchone()
        assert row is not None and row[0] == 1

    async with db.read_conn.execute("PRAGMA busy_timeout") as cur:
        row = await cur.fetchone()
        assert row is not None and row[0] == 5000

    assert isinstance(db.write_lock, asyncio.Lock)
    assert await db.integrity_check() is True

    await db.close()


async def test_db_02_schema_tables_and_columns(tmp_path: Path) -> None:
    """[DB-02] Schema tables and additive columns:
    active_position (initial_size_usd, realized_usd), bench (token_address PK),
    equity_snapshots, order_intents, system_state, trade_history.
    """
    db_file = tmp_path / "test_db02.db"
    db = Database(str(db_file))
    await db.init()
    book = Book(db)

    assert db.read_conn is not None

    # Verify table existence
    async with db.read_conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table'"
    ) as cur:
        tables = {row[0] for row in await cur.fetchall()}

    required_tables = {
        "active_position",
        "bench",
        "trade_history",
        "system_state",
        "equity_snapshots",
        "order_intents",
    }
    for t in required_tables:
        assert t in tables, f"Missing table {t}"

    # Verify active_position columns
    async with db.read_conn.execute("PRAGMA table_info(active_position)") as cur:
        ap_cols = {row[1] for row in await cur.fetchall()}
    assert "initial_size_usd" in ap_cols
    assert "realized_usd" in ap_cols

    # Verify bench primary key is token_address
    async with db.read_conn.execute("PRAGMA table_info(bench)") as cur:
        bench_cols = await cur.fetchall()
        pk_cols = [r[1] for r in bench_cols if r[5] > 0]
    assert pk_cols == ["token_address"]

    # Verify order_intents recording
    await book.record_order_intent(
        intent_id="intent_001",
        kind="BUY",
        token_address="TokenA",
        status="CONFIRMED",
        tx_ref="tx_hash_1",
        detail="initial buy",
    )
    async with db.read_conn.execute(
        "SELECT * FROM order_intents WHERE intent_id = 'intent_001'"
    ) as cur:
        row = await cur.fetchone()
        assert row is not None
        assert row["kind"] == "BUY"
        assert row["status"] == "CONFIRMED"

    # Verify equity_snapshots recording
    await book.record_equity_snapshot(equity_usd=1250.50, ts=1700000100)
    async with db.read_conn.execute(
        "SELECT * FROM equity_snapshots WHERE ts = 1700000100"
    ) as cur:
        row = await cur.fetchone()
        assert row is not None
        assert float(row["equity_usd"]) == 1250.50

    assert await db.integrity_check() is True
    await db.close()


async def test_db_03_has_active_position(tmp_path: Path) -> None:
    """[DB-03] has_active_position() -> bool:
    true when active_position has a row, false when empty.
    """
    db_file = tmp_path / "test_db03.db"
    db = Database(str(db_file))
    await db.init()
    book = Book(db)

    # Empty initially
    assert await book.has_active_position() is False

    # Open position
    opened = await book.open_position(
        ticker="SOL_MEME",
        token_address="SolToken111",
        network="solana",
        entry_price=2.5,
        size_usd=100.0,
        tokens_held=40.0,
        trailing_stop_price=2.0,
    )
    assert opened is True
    assert await book.has_active_position() is True

    # Close position
    await book.close_position(
        exit_reason="TP2",
        exit_tx="tx_close",
        bankroll_usd=1100.0,
        now=1700000200,
    )
    assert await book.has_active_position() is False

    await db.close()


async def test_db_04_single_position_lock_50_concurrent(tmp_path: Path) -> None:
    """[DB-04] Single-position lock: open_position() inserts id=1 inside BEGIN IMMEDIATE,
    catches IntegrityError, and returns False.
    Test: 50 concurrent open_position calls leave exactly one row and exactly one success.
    """
    db_file = tmp_path / "test_db04.db"
    db = Database(str(db_file))
    await db.init()
    book = Book(db)

    async def attempt_open(idx: int) -> bool:
        return await book.open_position(
            ticker=f"TOKEN_{idx}",
            token_address=f"0xAddr_{idx}",
            network="solana",
            entry_price=1.0 + idx * 0.1,
            size_usd=50.0,
            tokens_held=50.0,
            trailing_stop_price=0.9,
            position_key=f"pos_key_{idx}",
        )

    # Launch 50 concurrent open_position attempts
    results = await asyncio.gather(*(attempt_open(i) for i in range(50)))

    # Exactly one True
    assert sum(results) == 1
    assert results.count(True) == 1
    assert results.count(False) == 49

    # Verify database contains exactly one row
    assert db.read_conn is not None
    async with db.read_conn.execute("SELECT count(*) FROM active_position") as cur:
        row = await cur.fetchone()
        assert row is not None and row[0] == 1

    assert await db.integrity_check() is True
    await db.close()


async def test_db_05_benching_tiers_and_overrides(tmp_path: Path) -> None:
    """[DB-05] Benching: is_benched(address) -> bool is true when until_timestamp > now.
    bench_token derives tier from reason, never shortens bench, unknown defaults to floating.
    minutes_override works for too-old override. purge_expired_bench removes expired rows.
    """
    db_file = tmp_path / "test_db05.db"
    db = Database(str(db_file))
    await db.init()
    book = Book(db)
    now = 1700000000

    # 1. Permanent tier: honeypot (100000 min)
    await book.bench_token(
        address="0xHoneypotToken",
        ticker="HPOT",
        network="base",
        reason="honeypot",
        now=now,
    )
    assert await book.is_benched("0xHoneypotToken", now=now) is True
    # EVM address matched case-insensitively
    assert await book.is_benched("0xhoneypottoken", now=now) is True
    assert await book.is_benched("0xHoneypotToken", now=now + (100000 * 60) - 1) is True
    assert await book.is_benched("0xHoneypotToken", now=now + (100000 * 60) + 1) is False

    # 2. Medium tier: bot_farm (360 min)
    await book.bench_token(
        address="BotToken123",
        ticker="BOT",
        network="solana",
        reason="bot_farm",
        now=now,
    )
    assert await book.is_benched("BotToken123", now=now + (360 * 60) - 1) is True
    assert await book.is_benched("BotToken123", now=now + (360 * 60) + 1) is False

    # 3. Floating tier: shape_weak (25 min)
    await book.bench_token(
        address="WeakToken",
        ticker="WEAK",
        network="solana",
        reason="shape_weak",
        now=now,
    )
    assert await book.is_benched("WeakToken", now=now + (25 * 60) - 1) is True
    assert await book.is_benched("WeakToken", now=now + (25 * 60) + 1) is False

    # 4. Unknown reason defaults to floating without raising
    await book.bench_token(
        address="MysteryToken",
        ticker="MYST",
        network="solana",
        reason="unforeseen_custom_anomaly",
        now=now,
    )
    assert await book.is_benched("MysteryToken", now=now + (25 * 60) - 1) is True
    assert await book.is_benched("MysteryToken", now=now + (25 * 60) + 1) is False

    # 5. minutes_override: age_out_of_bounds with 100000m override for token > 72h
    await book.bench_token(
        address="OldToken",
        ticker="OLD",
        network="solana",
        reason="age_out_of_bounds",
        minutes_override=100000,
        now=now,
    )
    assert await book.is_benched("OldToken", now=now + (99999 * 60)) is True

    # 6. Upsert never shortens an existing bench:
    # Benched for permanent (100000m); a subsequent floating check (25m) must not shorten it
    await book.bench_token(
        address="OldToken",
        ticker="OLD",
        network="solana",
        reason="shape_weak",
        now=now + 60,
    )
    assert await book.is_benched("OldToken", now=now + (99999 * 60)) is True

    # 7. Housekeeping purge: purge rows expired at now + 50m
    purged = await book.purge_expired_bench(now=now + (50 * 60))
    # WeakToken and MysteryToken had 25m, so expired at +25m; should be purged
    assert purged >= 2
    assert await book.is_benched("WeakToken", now=now) is False

    assert await db.integrity_check() is True
    await db.close()


async def test_db_06_compound_state_atomic_transactions(tmp_path: Path) -> None:
    """[DB-06] Every compound state change is ONE transaction:
    open, partial sell, close. A crash or failure leaves no half-applied state.
    """
    db_file = tmp_path / "test_db06.db"
    db = Database(str(db_file))
    await db.init()
    book = Book(db)
    now = 1700000000

    # 1. Atomic open
    success = await book.open_position(
        ticker="ALPHA",
        token_address="0xAlpha",
        network="base",
        entry_price=10.0,
        size_usd=100.0,
        tokens_held=10.0,
        trailing_stop_price=9.0,
        initial_size_usd=100.0,
        realized_usd=0.0,
        stage="RUNNING",
        opened_at=now,
    )
    assert success is True

    # 2. Atomic partial sell (take profit)
    sold = await book.partial_sell(
        tokens_sold=5.0,
        realized_usd=100.0,
        new_size_usd=100.0,
        new_stage="TP2_HIT",
        now=now + 300,
    )
    assert sold is True

    pos = await book.get_position()
    assert pos is not None
    assert pos.tokens_held == 5.0
    assert pos.realized_usd == 100.0
    assert pos.stage.value == "TP2_HIT"

    # 3. Simulated failure during partial sell rolls back completely
    # Passing an impossible negative subtraction or invalid table shouldn't corrupt state
    async with db.write_lock:
        assert db.write_conn is not None
        # Verify rollback on unhandled query failure inside transaction
        try:
            await db.write_conn.execute("BEGIN IMMEDIATE")
            await db.write_conn.execute(
                "UPDATE active_position SET tokens_held = 999 WHERE id = 1"
            )
            # Intentionally induce error
            await db.write_conn.execute("INSERT INTO non_existent_table VALUES (1)")
            await db.write_conn.execute("COMMIT")
        except Exception:
            await db.write_conn.execute("ROLLBACK")

    pos_after_rollback = await book.get_position()
    assert pos_after_rollback is not None
    # tokens_held must still be 5.0, not 999
    assert pos_after_rollback.tokens_held == 5.0

    # 4. Atomic close
    trade = await book.close_position(
        exit_reason="trailing_stop",
        exit_tx="tx_exit_hash",
        bankroll_usd=1150.0,
        bench_reason="exit_loss",
        now=now + 600,
    )
    assert trade is not None
    assert await book.has_active_position() is False

    # Position is deleted and bench is added in ONE transaction
    assert await book.is_benched("0xAlpha", now=now + 600) is True

    assert await db.integrity_check() is True
    await db.close()
