import pytest
from utils.http import calculate_backoff

def test_calculate_backoff_F_RETRY():
    # Initial 2s, cap 30s. d = min(cap, initial * 2**attempt)
    # attempt 0: d = 2. backoff = 1 + U(0, 1) -> between 1 and 2
    b0 = calculate_backoff(0, initial=2, cap=30)
    assert 1.0 <= b0 <= 2.0
    
    # attempt 4: d = min(30, 2 * 16) = 30. backoff = 15 + U(0, 15) -> between 15 and 30
    b4 = calculate_backoff(4, initial=2, cap=30)
    assert 15.0 <= b4 <= 30.0
import asyncio
from aiohttp import web
import aiohttp
from utils.http import SharedHttpClient, TransientError, PermanentError

@pytest.mark.asyncio
async def test_http_retry_5xx():
    # Setup a dummy server that fails 3 times then succeeds
    call_count = 0
    async def handler(request):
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
        # Override initial for fast tests
        res = await client.request_json("GET", "http://localhost:8080/", backoff_initial=0.01)
        assert res["ok"] is True
        assert call_count == 4
    finally:
        await client.close()
        await runner.cleanup()
