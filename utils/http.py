import asyncio
import json
from typing import Any, Optional

import aiohttp

from utils.ratelimit import TokenBucket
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
    """Provider-aware HTTP client with per-provider token-bucket rate limiting."""

    def __init__(
        self,
        *,
        user_agent: str = "aegis-desk/0.1",
        max_response_bytes: int = 2_097_152,
        rate_limits_per_minute: dict[str, int] | None = None,
        timeout_total_seconds: int = 10,
        timeout_connect_seconds: int = 3,
        max_retries: int = 4,
        max_backoff_seconds: float = 30.0,
        initial_backoff_seconds: float = 2.0,
    ) -> None:
        self.user_agent = user_agent
        self.max_response_bytes = max_response_bytes
        self.session: Optional[aiohttp.ClientSession] = None
        self.timeout = aiohttp.ClientTimeout(
            total=timeout_total_seconds, connect=timeout_connect_seconds
        )
        self.rate_limits_per_minute = rate_limits_per_minute or {}
        self.max_retries = max_retries
        self.max_backoff_seconds = max_backoff_seconds
        self.initial_backoff_seconds = initial_backoff_seconds
        self._buckets: dict[str, TokenBucket] = {}

    @classmethod
    def from_config(cls, config: Any) -> "SharedHttpClient":
        http_cfg = getattr(config, "http", config)
        retry = getattr(http_cfg, "retry", None)
        return cls(
            user_agent=getattr(http_cfg, "user_agent", "aegis-desk/0.1"),
            max_response_bytes=getattr(http_cfg, "max_response_bytes", 2_097_152),
            rate_limits_per_minute=dict(getattr(http_cfg, "rate_limits_per_minute", {})),
            timeout_total_seconds=getattr(http_cfg, "timeout_total_seconds", 10),
            timeout_connect_seconds=getattr(http_cfg, "timeout_connect_seconds", 3),
            max_retries=getattr(retry, "max_retries", 4),
            max_backoff_seconds=getattr(retry, "max_backoff_seconds", 30.0),
            initial_backoff_seconds=getattr(retry, "initial_backoff_seconds", 2.0),
        )

    def bucket(self, provider: str) -> TokenBucket | None:
        rate = self.rate_limits_per_minute.get(provider)
        if not rate or rate <= 0:
            return None
        existing = self._buckets.get(provider)
        if existing is None:
            existing = TokenBucket(rate_per_minute=rate)
            self._buckets[provider] = existing
        return existing

    async def start(self) -> None:
        if not self.session:
            self.session = aiohttp.ClientSession(timeout=self.timeout)

    async def close(self) -> None:
        if self.session:
            await self.session.close()
            self.session = None

    def _request_kwargs(self, kwargs: dict[str, Any]) -> dict[str, Any]:
        request_kwargs = dict(kwargs)
        body = request_kwargs.pop("body", None)
        if body is not None and "json" not in request_kwargs:
            request_kwargs["json"] = body
        headers = dict(request_kwargs.get("headers") or {})
        headers.setdefault("User-Agent", self.user_agent)
        request_kwargs["headers"] = headers
        request_kwargs.pop("provider", None)
        return request_kwargs

    async def request_json(
        self,
        provider: str,
        method: str,
        url: str,
        *,
        backoff_initial: float | None = None,
        **kwargs: Any,
    ) -> Any:
        """Provider-aware JSON request with per-provider rate limiting and retry."""
        limiter = self.bucket(provider)
        if limiter is not None:
            await limiter.acquire()

        if not self.session:
            raise RuntimeError("Client not started")

        initial = (
            backoff_initial
            if backoff_initial is not None
            else kwargs.pop("backoff_initial", self.initial_backoff_seconds)
        )
        request_kwargs = self._request_kwargs(kwargs)
        for attempt in range(self.max_retries + 1):
            try:
                async with self.session.request(method, url, **request_kwargs) as resp:
                    if int(resp.headers.get("Content-Length") or 0) > self.max_response_bytes:
                        raise PermanentError(
                            f"HTTP response exceeds max_response_bytes={self.max_response_bytes}"
                        )
                    body = await resp.read()
                    if len(body) > self.max_response_bytes:
                        raise PermanentError(
                            f"HTTP response exceeds max_response_bytes={self.max_response_bytes}"
                        )
                    if resp.status in (429, 500, 502, 503, 504):
                        if attempt == self.max_retries:
                            raise TransientError(
                                f"HTTP {resp.status} after {self.max_retries} retries"
                            )
                        retry_after = resp.headers.get("Retry-After")
                        if retry_after and retry_after.isdigit():
                            sleep_time = min(self.max_backoff_seconds, float(retry_after))
                        else:
                            sleep_time = calculate_backoff(
                                attempt, initial=initial, cap=self.max_backoff_seconds
                            )
                        await asyncio.sleep(sleep_time)
                        continue

                    if 400 <= resp.status < 500:
                        raise PermanentError(f"HTTP {resp.status}")
                    return json.loads(body)
            except (aiohttp.ClientError, asyncio.TimeoutError) as e:
                if attempt == self.max_retries:
                    raise TransientError(f"Request failed: {str(e)}")
                await asyncio.sleep(
                    calculate_backoff(attempt, initial=initial, cap=self.max_backoff_seconds)
                )


HttpClient = SharedHttpClient
