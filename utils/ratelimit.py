import asyncio

from utils.clock import Clock, SystemClock


class TokenBucket:
    def __init__(
        self,
        rate_per_minute: int,
        capacity: float | None = None,
        clock: Clock | None = None,
    ) -> None:
        self.rate_per_second = rate_per_minute / 60.0
        if capacity is not None:
            self.capacity = float(capacity)
        else:
            self.capacity = float(max(1, int(self.rate_per_second)))
        self.tokens = self.capacity
        self.clock = clock or SystemClock()
        self.last_update = self.clock.monotonic()
        self.lock = asyncio.Lock()

    async def acquire(self, timeout_seconds: float | None = None) -> bool:
        start_mono = self.clock.monotonic()
        async with self.lock:
            while True:
                now = self.clock.monotonic()
                elapsed = now - self.last_update
                self.tokens = min(
                    self.capacity,
                    self.tokens + elapsed * self.rate_per_second,
                )
                self.last_update = now

                if self.tokens >= 1.0:
                    self.tokens -= 1.0
                    return True

                wait_time = (1.0 - self.tokens) / self.rate_per_second
                if timeout_seconds is not None:
                    remaining = timeout_seconds - (self.clock.monotonic() - start_mono)
                    if remaining < wait_time or remaining <= 0:
                        return False
                    wait_time = min(wait_time, remaining)

                if wait_time > 0:
                    await self.clock.sleep(wait_time)
