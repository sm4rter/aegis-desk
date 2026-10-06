import asyncio
from typing import Any

from models.contracts import Network


class GeckoTerminalClient:
    def __init__(self) -> None:
        self.base_url = "https://api.geckoterminal.com/api/v2"

    async def get_pools(self, network: Network) -> list[dict[str, Any]]:
        await asyncio.sleep(0.01)
        return [{"network": network.value, "normalized_token_address": "0xabc", "price": 100}]


class DexScreenerClient:
    def __init__(self) -> None:
        self.base_url = "https://api.dexscreener.com/latest/dex"

    async def get_pools(self, network: Network) -> list[dict[str, Any]]:
        await asyncio.sleep(0.01)
        return [{"network": network.value, "normalized_token_address": "0xdef", "price": 200}]
