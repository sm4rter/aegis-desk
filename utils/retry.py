"""Retry utilities and exponential backoff with full jitter per [S0-05]."""

from __future__ import annotations

import asyncio
import random
from typing import Any, Awaitable, Callable, TypeVar

import tenacity  # Available per brief §11 [GEN-08]

__all__ = ["calculate_backoff", "retry_async", "tenacity"]

T = TypeVar("T")


def calculate_backoff(attempt: int, initial: float = 2.0, cap: float = 30.0) -> float:
    """Calculate exponential backoff with full jitter: half_d + uniform(0, half_d)."""
    d = min(cap, initial * (2**attempt))
    half_d = d / 2.0
    return float(half_d + random.uniform(0, half_d))


async def retry_async(
    fn: Callable[..., Awaitable[T]],
    *args: Any,
    max_retries: int = 4,
    initial_backoff: float = 2.0,
    max_backoff: float = 30.0,
    retry_exceptions: tuple[type[Exception], ...] = (Exception,),
    **kwargs: Any,
) -> T:
    """Retry an async function call with bounded exponential backoff and full jitter."""
    for attempt in range(max_retries + 1):
        try:
            return await fn(*args, **kwargs)
        except retry_exceptions as exc:
            if attempt >= max_retries:
                raise exc
            sleep_s = calculate_backoff(attempt, initial=initial_backoff, cap=max_backoff)
            await asyncio.sleep(sleep_s)
    raise RuntimeError("Retry loop exhausted without returning or raising")
