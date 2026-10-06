import asyncio
import time

import pytest

from models.interfaces import Clock
from utils.clock import FakeClock, SystemClock


def test_system_clock_now_and_monotonic() -> None:
    clock = SystemClock()
    assert isinstance(clock, Clock)
    now = clock.now()
    real_time = int(time.time())
    assert abs(now - real_time) <= 1
    m1 = clock.monotonic()
    assert m1 > 0


@pytest.mark.asyncio
async def test_system_clock_sleep() -> None:
    clock = SystemClock()
    t0 = time.monotonic()
    await clock.sleep(0.01)
    t1 = time.monotonic()
    assert t1 - t0 >= 0.005


@pytest.mark.asyncio
async def test_fake_clock_advancement_and_sleepers() -> None:
    clock = FakeClock(initial_time=1700000000, initial_monotonic=10.0)
    assert clock.now() == 1700000000
    assert clock.monotonic() == 10.0

    slept = False

    async def sleeper() -> None:
        nonlocal slept
        await clock.sleep(5.0)
        slept = True

    task = asyncio.create_task(sleeper())
    await asyncio.sleep(0)  # Yield to sleeper task
    assert not slept
    assert not task.done()

    # Advance partially (3 seconds)
    clock.advance(3.0)
    await asyncio.sleep(0)
    assert not slept
    assert clock.now() == 1700000003
    assert clock.monotonic() == 13.0

    # Advance remaining (2 seconds)
    clock.advance(2.0)
    await asyncio.sleep(0)
    assert slept
    assert task.done()
    assert clock.now() == 1700000005
    assert clock.monotonic() == 15.0
