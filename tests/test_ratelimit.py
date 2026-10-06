import time

import pytest

from utils.ratelimit import TokenBucket


@pytest.mark.asyncio
async def test_token_bucket() -> None:
    bucket = TokenBucket(rate_per_minute=120)
    assert bucket.capacity == 2

    await bucket.acquire()
    await bucket.acquire()
    assert bucket.tokens < 0.1

    # Next acquire should block
    start = time.time()
    await bucket.acquire()
    elapsed = time.time() - start
    assert 0.4 <= elapsed <= 0.7
