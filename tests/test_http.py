import asyncio

import pytest
from aiohttp import web

from utils.http import SharedHttpClient, calculate_backoff


def test_calculate_backoff_F_RETRY() -> None:
    b0 = calculate_backoff(0, initial=2, cap=30)
    assert 1.0 <= b0 <= 2.0

    b4 = calculate_backoff(4, initial=2, cap=30)
    assert 15.0 <= b4 <= 30.0


@pytest.mark.asyncio
async def test_http_retry_5xx() -> None:
    call_count = 0

    async def handler(request: web.Request) -> web.Response:
        nonlocal call_count
        call_count += 1
        if call_count <= 3:
            return web.Response(status=503)
        return web.json_response({"ok": True})

    app = web.Application()
    app.router.add_get("/", handler)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "localhost", 8080)
    await site.start()

    try:
        client = SharedHttpClient()
        await client.start()
        res = await client.request_json(
            "test", "GET", "http://localhost:8080/", backoff_initial=0.01
        )
        assert res["ok"] is True
        assert call_count == 4
    finally:
        await client.close()
        await runner.cleanup()


@pytest.mark.asyncio
async def test_token_bucket_with_fake_clock() -> None:
    from utils.clock import FakeClock
    from utils.ratelimit import TokenBucket

    clock = FakeClock(initial_monotonic=0.0)
    # 60 per minute = 1 per second, capacity = 1
    bucket = TokenBucket(rate_per_minute=60, capacity=1.0, clock=clock)

    # First acquire should succeed immediately (takes 1 initial token)
    task1 = asyncio.create_task(bucket.acquire())
    await asyncio.sleep(0)  # yield to loop
    assert task1.done()
    await task1

    # Second acquire should wait because tokens = 0
    task2 = asyncio.create_task(bucket.acquire())
    await asyncio.sleep(0)
    assert not task2.done()

    # Advance clock by 0.5s -> still not enough (needs 1.0s)
    clock.advance(0.5)
    await asyncio.sleep(0)
    assert not task2.done()

    # Advance clock by another 0.5s (total 1.0s elapsed) -> now task2 should complete
    clock.advance(0.5)
    await asyncio.sleep(0)
    assert task2.done()
    await task2
