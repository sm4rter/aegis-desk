"""Read-only Solana JSON-RPC access for on-chain security checks per SPEC §7.4."""

import base64
from typing import Any, Protocol


class JsonRequester(Protocol):
    async def request_json(self, provider: str, method: str, url: str, **kwargs: Any) -> Any: ...


class SolanaJsonRpc:
    """Reads account data with getAccountInfo. It never signs or sends transactions."""

    def __init__(
        self,
        http_client: JsonRequester,
        rpc_url: str,
        commitment: str = "confirmed",
    ) -> None:
        self.http_client = http_client
        self.rpc_url = rpc_url
        self.commitment = commitment

    async def get_account_info(self, pubkey: str) -> dict[str, Any] | None:
        body = {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "getAccountInfo",
            "params": [pubkey, {"encoding": "base64", "commitment": self.commitment}],
        }
        response = await self.http_client.request_json(
            "solana_rpc",
            "POST",
            self.rpc_url,
            json=body,
            headers={"Accept": "application/json"},
        )
        if not isinstance(response, dict) or "error" in response:
            raise ValueError("Solana RPC getAccountInfo returned an error")

        result = response.get("result")
        if not isinstance(result, dict):
            raise ValueError("Solana RPC getAccountInfo result is malformed")

        value = result.get("value")
        if value is None:
            return None
        if not isinstance(value, dict):
            raise ValueError("Solana RPC account value is malformed")

        encoded = value.get("data")
        owner = value.get("owner")
        if (
            not isinstance(encoded, list)
            or len(encoded) != 2
            or encoded[1] != "base64"
            or not isinstance(owner, str)
        ):
            raise ValueError("Solana RPC account data is not base64 encoded")

        try:
            data = base64.b64decode(encoded[0], validate=True)
        except (ValueError, TypeError) as exc:
            raise ValueError("Solana RPC account data is not valid base64") from exc
        return {"data": data, "owner": owner}
