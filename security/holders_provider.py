"""Holder-distribution provider adapters per SPEC §§7.4 and [[S2-HOLDERS-COVERAGE]].

Providers must return COMPLETE holder coverage. Incomplete coverage fails closed
(data_unavailable) rather than guessing the distribution.
"""

import logging
from typing import Any

from config import AppConfig
from models.contracts import CheckResult, Network, Reason
from security.holders import HolderAccount, calculate_holder_concentration

logger = logging.getLogger(__name__)


class RpcCompleteHoldersProvider:
    """Fail-closed placeholder provider.

    Plain RPC only exposes the top-N accounts, which cannot prove the full
    distribution. This provider therefore returns incomplete coverage so the
    holder check fails closed until a complete data source is configured.
    """

    def __init__(self, config: AppConfig, rpc_client: Any | None = None) -> None:
        self.config = config
        self.rpc_client = rpc_client

    async def get_holders_distribution(
        self,
        network: Network,
        token_address: str,
        total_supply: int,
        verified_amm_addresses: set[str] | None = None,
        basis: str = "circulating",
    ) -> CheckResult:
        logger.warning(
            "Holder coverage incomplete for %s %s: rpc_complete provider cannot "
            "prove the full distribution. Configure HOLDERS_PROVIDER/HOLDERS_API_URL "
            "with a complete data source.",
            network.value,
            token_address,
        )
        return CheckResult(
            passed=False,
            reason=Reason.data_unavailable,
            transient=True,
            metrics={
                "coverage_incomplete": True,
                "basis": basis,
                "provider": "rpc_complete",
            },
        )


class MoralisHoldersProvider:
    """Moralis holder provider (paginated, complete coverage).

    Requires HOLDERS_API_URL and HOLDERS_API_KEY. Paginates until the full
    holder set is retrieved; incomplete coverage fails closed.
    """

    def __init__(self, config: AppConfig, http_client: Any) -> None:
        self.config = config
        self.http = http_client
        self.base_url = config.security.holders_api_url.rstrip("/")
        self.api_key = config.security.holders_api_key

    def _chain_param(self, network: Network) -> str:
        return {
            Network.base: "0x2105",  # 8453
            Network.bsc: "0x38",  # 56
        }.get(network, network.value)

    async def get_holders_distribution(
        self,
        network: Network,
        token_address: str,
        total_supply: int,
        verified_amm_addresses: set[str] | None = None,
        basis: str = "circulating",
    ) -> CheckResult:
        if not self.base_url or not self.api_key:
            return CheckResult(
                passed=False,
                reason=Reason.data_unavailable,
                transient=True,
                metrics={"coverage_incomplete": True, "provider": "moralis"},
            )

        chain = self._chain_param(network)
        accounts: list[HolderAccount] = []
        cursor: str | None = None
        page = 0
        max_pages = 200

        while page < max_pages:
            if network == Network.solana:
                url = f"{self.base_url}/solana/v1/metadata/{token_address}/holders"
            else:
                url = f"{self.base_url}/v2/{chain}/erc20/{token_address}/holders"
            params: dict[str, Any] = {"limit": 100}
            if cursor:
                params["cursor"] = cursor
            try:
                resp = await self.http.request_json(
                    "moralis",
                    "GET",
                    url,
                    params=params,
                    headers={"x-api-key": self.api_key, "accept": "application/json"},
                )
            except Exception as exc:
                logger.warning("Moralis holders request failed: %s", exc)
                return CheckResult(passed=False, reason=Reason.data_unavailable, transient=True)

            result = resp.get("result") if isinstance(resp, dict) else None
            if not isinstance(result, list):
                return CheckResult(passed=False, reason=Reason.data_unavailable, transient=True)

            for row in result:
                if not isinstance(row, dict):
                    continue
                address = str(row.get("address", ""))
                owner = str(row.get("owner", address))
                amount = int(row.get("value", 0) or 0)
                accounts.append(HolderAccount(address=address, owner=owner, amount=amount))

            cursor = resp.get("cursor") if isinstance(resp, dict) else None
            page += 1
            if not cursor:
                break
        else:
            # Hit max_pages without exhausting cursor -> incomplete coverage
            return CheckResult(
                passed=False,
                reason=Reason.data_unavailable,
                transient=True,
                metrics={"coverage_incomplete": True, "provider": "moralis"},
            )

        return calculate_holder_concentration(
            total_supply=total_supply,
            accounts=accounts,
            config=self.config,
            verified_amm_addresses=verified_amm_addresses,
            is_complete=True,
        )


def create_holders_provider(
    config: AppConfig,
    http_client: Any,
    rpc_client: Any | None = None,
) -> Any:
    """Factory for holder-distribution providers based on config.security.holders_provider."""
    provider_name = (config.security.holders_provider or "rpc_complete").lower()
    if provider_name == "moralis":
        return MoralisHoldersProvider(config, http_client)
    return RpcCompleteHoldersProvider(config, rpc_client)


__all__ = [
    "RpcCompleteHoldersProvider",
    "MoralisHoldersProvider",
    "create_holders_provider",
]
