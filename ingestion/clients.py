from collections.abc import Sequence
from typing import Any, Protocol, cast

# pyrefly: ignore [missing-import]
from models.contracts import Network


class JsonRequester(Protocol):
    async def request_json(self, provider: str, method: str, url: str, **kwargs: Any) -> Any: ...


class MarketDataResponseError(ValueError):
    """Raised when a provider response does not match its documented shape."""


class GeckoTerminalClient:
    def __init__(
        self,
        http_client: JsonRequester,
        base_url: str = "https://api.geckoterminal.com/api/v2",
        user_agent: str = "aegis-desk/0.1",
    ) -> None:
        self.http_client = http_client
        self.base_url = base_url.rstrip("/")
        self.user_agent = user_agent

    async def get_pools(
        self, network: Network, page: int = 1, include: str | None = "base_token"
    ) -> list[dict[str, Any]]:
        if page < 1:
            raise ValueError("page must be greater than or equal to 1")

        params: dict[str, Any] = {"page": page}
        if include:
            params["include"] = include

        payload = await self.http_client.request_json(
            "geckoterminal",
            "GET",
            f"{self.base_url}/networks/{network.value}/new_pools",
            params=params,
            headers={"Accept": "application/json", "User-Agent": self.user_agent},
        )
        if not isinstance(payload, dict) or not isinstance(payload.get("data"), list):
            raise MarketDataResponseError(
                "GeckoTerminal new-pools response must contain a data list"
            )

        pools = payload["data"]
        if any(not isinstance(pool, dict) for pool in pools):
            raise MarketDataResponseError("GeckoTerminal new-pools data contains a non-object item")
        return cast(list[dict[str, Any]], pools)

    async def get_trending_pools(
        self, network: Network, page: int = 1, include: str | None = "base_token"
    ) -> list[dict[str, Any]]:
        if page < 1:
            raise ValueError("page must be greater than or equal to 1")
        params: dict[str, Any] = {"page": page}
        if include:
            params["include"] = include
        payload = await self.http_client.request_json(
            "geckoterminal",
            "GET",
            f"{self.base_url}/networks/{network.value}/trending_pools",
            params=params,
            headers={"Accept": "application/json", "User-Agent": self.user_agent},
        )
        if not isinstance(payload, dict) or not isinstance(payload.get("data"), list):
            raise MarketDataResponseError(
                "GeckoTerminal trending-pools response must contain a data list"
            )
        pools = payload["data"]
        if any(not isinstance(pool, dict) for pool in pools):
            raise MarketDataResponseError(
                "GeckoTerminal trending-pools data contains a non-object item"
            )
        return cast(list[dict[str, Any]], pools)

    async def get_top_volume_pools(
        self, network: Network, page: int = 1, include: str | None = "base_token"
    ) -> list[dict[str, Any]]:
        if page < 1:
            raise ValueError("page must be greater than or equal to 1")
        params: dict[str, Any] = {"page": page}
        if include:
            params["include"] = include
        payload = await self.http_client.request_json(
            "geckoterminal",
            "GET",
            f"{self.base_url}/networks/{network.value}/pools",
            params=params,
            headers={"Accept": "application/json", "User-Agent": self.user_agent},
        )
        if not isinstance(payload, dict) or not isinstance(payload.get("data"), list):
            raise MarketDataResponseError(
                "GeckoTerminal top-volume-pools response must contain a data list"
            )
        pools = payload["data"]
        if any(not isinstance(pool, dict) for pool in pools):
            raise MarketDataResponseError(
                "GeckoTerminal top-volume-pools data contains a non-object item"
            )
        return cast(list[dict[str, Any]], pools)
        if not isinstance(payload, dict) or not isinstance(payload.get("data"), list):
            raise MarketDataResponseError(
                "GeckoTerminal new-pools response must contain a data list"
            )

        pools = payload["data"]
        if any(not isinstance(pool, dict) for pool in pools):
            raise MarketDataResponseError("GeckoTerminal new-pools data contains a non-object item")
        return cast(list[dict[str, Any]], pools)


class DexScreenerClient:
    """Public DEX Screener client: latest token profiles and batched token pair lookups."""

    def __init__(
        self,
        http_client: JsonRequester,
        base_url: str = "https://api.dexscreener.com",
        user_agent: str = "aegis-desk/0.1",
        batch_size: int = 30,
    ) -> None:
        if batch_size < 1:
            raise ValueError("DEX Screener batch_size must be at least 1")
        self.http_client = http_client
        self.base_url = base_url.rstrip("/")
        self.user_agent = user_agent
        self.batch_size = batch_size

    async def get_latest_profiles(self) -> list[dict[str, Any]]:
        payload = await self.http_client.request_json(
            "dexscreener_profiles",
            "GET",
            f"{self.base_url}/token-profiles/latest/v1",
            headers=self._headers(),
        )
        return _object_list(payload, "DEX Screener token-profiles response must be a list")

    async def get_token_pairs(
        self, chain_id: str, token_addresses: Sequence[str]
    ) -> list[dict[str, Any]]:
        if not token_addresses:
            return []
        if len(token_addresses) > self.batch_size:
            raise ValueError(
                f"DEX Screener batch of {len(token_addresses)} exceeds {self.batch_size}"
            )
        joined = ",".join(token_addresses)
        payload = await self.http_client.request_json(
            "dexscreener_tokens",
            "GET",
            f"{self.base_url}/tokens/v1/{chain_id}/{joined}",
            headers=self._headers(),
        )
        return _object_list(payload, "DEX Screener token-pairs response must be a list")

    def _headers(self) -> dict[str, str]:
        return {"Accept": "application/json", "User-Agent": self.user_agent}


def _object_list(payload: object, message: str) -> list[dict[str, Any]]:
    if not isinstance(payload, list) or any(not isinstance(item, dict) for item in payload):
        raise MarketDataResponseError(message)
    return payload
