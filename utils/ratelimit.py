import asyncio
import time


class TokenBucket:
    def __init__(self, rate_per_minute: int):
        self.rate_per_second = rate_per_minute / 60.0
        self.capacity = max(1, int(self.rate_per_second))
        self.tokens = float(self.capacity)
        self.last_update = time.monotonic()
        self.lock = asyncio.Lock()

    async def acquire(self) -> None:
        async with self.lock:
            while True:
                now = time.monotonic()
                elapsed = now - self.last_update
                self.tokens = min(
                    float(self.capacity),
                    self.tokens + elapsed * self.rate_per_second
                )
                self.last_update = now

                if self.tokens >= 1.0:
                    self.tokens -= 1.0
                    return

                wait_time = (1.0 - self.tokens) / self.rate_per_second
                await asyncio.sleep(wait_time)
