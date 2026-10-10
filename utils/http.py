import asyncio
from typing import Any, Optional

import aiohttp

from utils.retry import calculate_backoff


class TransientError(Exception):
    def __init__(self, message: str):
        super().__init__(message)
        self.transient = True


class PermanentError(Exception):
    def __init__(self, message: str):
        super().__init__(message)
        self.transient = False


class SharedHttpClient:
    def __init__(self) -> None:
        self.session: Optional[aiohttp.ClientSession] = None
        self.timeout = aiohttp.ClientTimeout(total=10, connect=3)

    async def start(self) -> None:
        if not self.session:
            self.session = aiohttp.ClientSession(timeout=self.timeout)

    async def close(self) -> None:
        if self.session:
            await self.session.close()
            self.session = None

    async def request_json(
        self, method: str, url: str, backoff_initial: float = 2.0, **kwargs: Any
    ) -> Any:
        if not self.session:
            raise RuntimeError("Client not started")

        max_retries = 4
        for attempt in range(max_retries + 1):
            try:
                async with self.session.request(method, url, **kwargs) as resp:
                    if resp.status in (429, 500, 502, 503, 504):
                        if attempt == max_retries:
                            raise TransientError(f"HTTP {resp.status} after {max_retries} retries")
                        retry_after = resp.headers.get("Retry-After")
                        if retry_after and retry_after.isdigit():
                            sleep_time = min(30.0, float(retry_after))
                        else:
                            sleep_time = calculate_backoff(attempt, initial=backoff_initial)
                        await asyncio.sleep(sleep_time)
                        continue

                    if 400 <= resp.status < 500:
                        raise PermanentError(f"HTTP {resp.status}")

                    return await resp.json()
            except (aiohttp.ClientError, asyncio.TimeoutError) as e:
                if attempt == max_retries:
                    raise TransientError(f"Request failed: {str(e)}")
                await asyncio.sleep(calculate_backoff(attempt, initial=backoff_initial))


HttpClient = SharedHttpClient

