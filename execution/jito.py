"""Jito block engine client and tip bundle utilities per brief §9 [S6-04, ERR-02, GEN-11].
Verified against https://docs.jito.wtf and https://mainnet.block-engine.jito.wtf.
Note: Bundles reduce exposure to sandwiching; they do not guarantee immunity [GEN-11].
"""

import logging

from utils.http import HttpClient

logger = logging.getLogger(__name__)

# Official Jito Block Engine tip accounts verified from provider discovery
JITO_TIP_ACCOUNTS: tuple[str, ...] = (
    "HFqU5x63VTqvQss8hp11i4wVV8bD44PvwucfZ2bU7gRe",
    "96gYZGLnJYVFmbjzopPSU6QiEV5fGqZNyN9nmNhvrZU5",
    "Cw8CFyM9FkoMi7K7Crf6HNQqf4uEMzpKw6QNghXLvLkY",
    "DfXygSm4jCyNCybVYYK6DwvWqjKee8pbDmJGcLWNDXjh",
    "DttWaMuVvTiduZRnguLF7jNxTgiMBZ1hyAumKUiL2KRL",
    "3AVi9Tg9Uo68tJfuvoKvqKNWKkC5wPdSSdeBnizKZ6jT",
    "ADaUMid9yfUytqMBgopwjb2DTLSokTSzL1zt6iGPaS49",
    "ADuUkR4vqLUMWXxW9gh6D6L8pMSawimctcNZ5pGwDcEt",
)

JITO_REGIONAL_ENDPOINTS: tuple[str, ...] = (
    "https://mainnet.block-engine.jito.wtf/api/v1/bundles",
    "https://amsterdam.mainnet.block-engine.jito.wtf/api/v1/bundles",
    "https://frankfurt.mainnet.block-engine.jito.wtf/api/v1/bundles",
    "https://ny.mainnet.block-engine.jito.wtf/api/v1/bundles",
    "https://tokyo.mainnet.block-engine.jito.wtf/api/v1/bundles",
)


class JitoClient:
    """Client for Jito Block Engine JSON-RPC bundle submission."""

    def __init__(
        self,
        block_engine_url: str = "https://mainnet.block-engine.jito.wtf",
        http_client: HttpClient | None = None,
    ) -> None:
        self.block_engine_url = block_engine_url.rstrip("/")
        self.http_client = http_client or HttpClient()
        self._endpoint_index = 0

    @property
    def bundles_url(self) -> str:
        if "/api/v1/bundles" in self.block_engine_url:
            return self.block_engine_url
        return f"{self.block_engine_url}/api/v1/bundles"

    def rotate_endpoint(self) -> str:
        """Rotates to next regional endpoint on rate limit per [S6-04]."""
        self._endpoint_index = (self._endpoint_index + 1) % len(JITO_REGIONAL_ENDPOINTS)
        self.block_engine_url = JITO_REGIONAL_ENDPOINTS[self._endpoint_index]
        return self.block_engine_url

    async def send_bundle(
        self,
        b64_transactions: list[str],
        endpoint: str | None = None,
    ) -> str | None:
        """Submits bundle to Jito block engine (at most 5 transactions per bundle).
        Private inclusion reduces exposure to sandwiching [GEN-11].
        """
        if len(b64_transactions) > 5:
            raise ValueError(f"Jito bundle exceeds maximum 5 transactions: {len(b64_transactions)}")

        payload = {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "sendBundle",
            "params": [b64_transactions],
        }

        try:
            resp = await self.http_client.request_json(
                provider="jito",
                method="POST",
                url=endpoint or self.bundles_url,
                json=payload,
            )
            res = resp.get("result") if isinstance(resp, dict) else None
            return str(res) if res is not None else None
        except Exception as e:
            logger.warning("Jito sendBundle failed via %s: %s", self.bundles_url, e)
            raise
