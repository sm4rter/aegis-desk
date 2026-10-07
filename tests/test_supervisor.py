import asyncio

import pytest

from execution.supervisor import Supervisor


@pytest.mark.asyncio
async def test_supervisor_isolation() -> None:
    # [[C-SUPERVISOR]]
    s = Supervisor()

    async def crash_task() -> None:
        raise ValueError("crash")

    async def good_task() -> str:
        return "ok"

    s.spawn(crash_task())
    s.spawn(good_task())

    results = await s.run_all()
    assert results[1] == "ok"
    assert isinstance(results[0], ValueError)


@pytest.mark.asyncio
async def test_watchdog() -> None:
    # [[C-WATCHDOG]]
    s = Supervisor()
    s.heartbeat("task1")
    assert s.is_alive("task1")
    await asyncio.sleep(0.2)
    assert not s.is_alive("task1", timeout=0.1)


def test_housekeeping() -> None:
    # [[C-HOUSEKEEPING]]
    s = Supervisor()
    s.add_bench("expired", -100)
    s.add_bench("active", 100)
    s.housekeeping(now=0)
    assert "expired" not in s.benches
    assert "active" in s.benches


@pytest.mark.asyncio
async def test_shutdown() -> None:
    # [[C-SHUTDOWN]]
    s = Supervisor()
    s.request_shutdown()
    assert s.is_shutting_down
