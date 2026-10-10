import asyncio
import time
from typing import Protocol, runtime_checkable


@runtime_checkable
class Clock(Protocol):
    """Injectable clock interface per [[F-CLOCK]]. All timestamps are UTC epoch seconds."""

    def now(self) -> int:
        """UTC epoch seconds."""
        ...

    def monotonic(self) -> float:
        """Monotonic clock in seconds."""
        ...

    async def sleep(self, seconds: float) -> None:
        """Asynchronous sleep."""
        ...


class SystemClock:
    """Production system clock using real system time and asyncio sleep."""

    def now(self) -> int:
        return int(time.time())

    @property
    def now_utc_ts(self) -> int:
        return self.now()

    def monotonic(self) -> float:
        return time.monotonic()

    async def sleep(self, seconds: float) -> None:
        await asyncio.sleep(seconds)


class FakeClock:
    """Test clock with deterministic manual advancement and explicit sleeper resolution."""

    def __init__(self, initial_time: int = 1700000000, initial_monotonic: float = 0.0) -> None:
        self._now = initial_time
        self._monotonic = initial_monotonic
        self._sleepers: list[tuple[float, asyncio.Future[None]]] = []

    def now(self) -> int:
        return self._now

    @property
    def now_utc_ts(self) -> int:
        return self.now()

    def monotonic(self) -> float:
        return self._monotonic

    async def sleep(self, seconds: float) -> None:
        """Sleep registers a future without advancing time itself."""
        loop = asyncio.get_running_loop()
        fut: asyncio.Future[None] = loop.create_future()
        wake_at = self._monotonic + seconds
        self._sleepers.append((wake_at, fut))
        await fut

    def advance(self, seconds: float) -> None:
        """Advance time and resolve any due sleepers."""
        self._monotonic += seconds
        self._now += int(seconds)
        due = [fut for wake_at, fut in self._sleepers if wake_at <= self._monotonic]
        self._sleepers = [
            (wake_at, fut) for wake_at, fut in self._sleepers if wake_at > self._monotonic
        ]
        for fut in due:
            if not fut.done():
                fut.set_result(None)
