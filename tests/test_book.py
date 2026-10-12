import asyncio
from pathlib import Path

import pytest

from config import load_config
from database.book import Book
from database.db import Database

pytestmark = [pytest.mark.asyncio, pytest.mark.recovery]


async def test_book_try_reserve_position(tmp_path: Path) -> None:
    cfg = load_config("config.yaml", env={"PAPER_TRADING": "true"})
    workers = cfg.validation.reservation_race_workers
    db = Database(str(tmp_path / "test.db"), cfg.database.busy_timeout_ms)
    await db.init()
    book = Book(db, cfg.database.bench_minutes)

    async def try_reserve() -> bool:
        return await book.try_reserve_position(
            position_key="test_key",
            ticker="MEME",
            token_address="0x123",
            network="base",
            entry_price=10.0,
            size_usd=100.0,
            trailing_stop_price=9.0,
        )

    # Race validation.reservation_race_workers concurrent reservations -> exactly one True
    results = await asyncio.gather(*(try_reserve() for _ in range(workers)))
    assert sum(results) == 1

    await db.close()


async def test_book_cas_stage_transition(tmp_path: Path) -> None:
    db = Database(str(tmp_path / "test.db"))
    await db.init()
    book = Book(db)

    res = await book.try_reserve_position(
        position_key="key",
        ticker="T",
        token_address="0x1",
        network="base",
        entry_price=1.0,
        size_usd=10.0,
        trailing_stop_price=0.9,
    )
    assert res is True

    # CAS from ENTERING to RUNNING
    won = await book.cas_stage("ENTERING", "RUNNING")
    assert won is True

    # Another CAS from ENTERING to RUNNING should fail
    won2 = await book.cas_stage("ENTERING", "RUNNING")
    assert won2 is False

    await db.close()
