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
    site = web.TCPSite(runner, 'localhost', 8080)
    await site.start()

    try:
        client = SharedHttpClient()
        await client.start()
        res = await client.request_json("GET", "http://localhost:8080/", backoff_initial=0.01)
        assert res["ok"] is True
        assert call_count == 4
    finally:
        await client.close()
        await runner.cleanup()
