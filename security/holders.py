"""Holder concentration and distribution coverage calculation per SPEC §§7.4."""

import time
from collections import defaultdict
from collections.abc import Sequence
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from config import AppConfig
from models.contracts import CheckResult, Network, Reason

BURN_ADDRESSES: set[str] = {
    # Solana burn addresses
    "11111111111111111111111111111111",
    "1111111111111111111111111111111111111111111",
    # EVM burn addresses (lowercase)
    "0x0000000000000000000000000000000000000000",
    "0x000000000000000000000000000000000000dead",
}


class HolderAccount(BaseModel):
    model_config = ConfigDict(extra="forbid")
    address: str
    owner: str
    amount: int = Field(ge=0)
    is_amm_vault: bool = False
    is_burned: bool = False


def calculate_holder_concentration(
    total_supply: int,
    accounts: Sequence[HolderAccount],
    config: AppConfig,
    verified_amm_addresses: set[str] | None = None,
    is_complete: bool = True,
) -> CheckResult:
    """Compute holder percentages by OWNER per [[S2-HOLDERS]] and [[S2-HOLDERS-COVERAGE]]."""
    # [[S2-HOLDERS-COVERAGE]] Incomplete coverage cannot establish distribution
    if not is_complete:
        return CheckResult(
            passed=False,
            reason=Reason.data_unavailable,
            transient=True,
            metrics={"coverage_incomplete": True},
        )

    amm_set = {a.lower() for a in (verified_amm_addresses or set())}
    burned_supply = 0
    owner_balances: dict[str, int] = defaultdict(int)

    for acc in accounts:
        addr_lower = acc.address.lower()
        owner_lower = acc.owner.lower()

        # Provably burned balances
        if acc.is_burned or addr_lower in BURN_ADDRESSES or owner_lower in BURN_ADDRESSES:
            burned_supply += acc.amount
            continue

        # Verified AMM vaults/authorities excluded from numerators
        if acc.is_amm_vault or addr_lower in amm_set or owner_lower in amm_set:
            continue

        # Aggregate by OWNER address
        owner_balances[acc.owner] += acc.amount

    # Circulating supply: issued supply minus provably burned
    circulating_supply = total_supply - burned_supply
    if circulating_supply <= 0:
        return CheckResult(
            passed=False,
            reason=Reason.data_unavailable,
            metrics={"circulating_supply": circulating_supply},
        )

    # Top 1 owner
    top1_amount = max(owner_balances.values(), default=0)
    top1_pct = (top1_amount / circulating_supply) * 100.0

    # Top 10 owners sum
    sorted_balances = sorted(owner_balances.values(), reverse=True)
    top10_amount = sum(sorted_balances[:10])
    top10_pct = (top10_amount / circulating_supply) * 100.0

    holders_cfg = config.filters.holders
    top1_max = holders_cfg.top1_max_pct
    top10_max = holders_cfg.top10_max_pct
    basis = holders_cfg.basis

    # [[S2-HOLDERS]] strictly < top1_max_pct and < top10_max_pct; equality rejects
    if top1_pct >= top1_max:
        return CheckResult(
            passed=False,
            reason=Reason.top_wallet_rug,
            metrics={
                "top1_pct": top1_pct,
                "top1_max_pct": top1_max,
                "circulating_supply": circulating_supply,
            },
        )

    if top10_pct >= top10_max:
        return CheckResult(
            passed=False,
            reason=Reason.top_wallet_rug,
            metrics={
                "top10_pct": top10_pct,
                "top10_max_pct": top10_max,
                "circulating_supply": circulating_supply,
            },
        )

    return CheckResult(
        passed=True,
        metrics={
            "top1_pct": top1_pct,
            "top10_pct": top10_pct,
            "circulating_supply": circulating_supply,
            "holders_count": len(owner_balances),
            "basis": basis,
        },
    )


class CachedHoldersResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    result: CheckResult
    cached_at: float


class HoldersSecurityChecker:
    """Holders security checker with caching per [[S2-HOLDERS-COVERAGE]]."""

    def __init__(self, provider: Any, config: AppConfig) -> None:
        self.provider = provider
        self.config = config
        holders_cfg = config.filters.holders
        self.top1_max_pct = holders_cfg.top1_max_pct
        self.top10_max_pct = holders_cfg.top10_max_pct
        self.basis = holders_cfg.basis
        self._cache: dict[tuple[Network, str], CachedHoldersResult] = {}

    async def check_holders(
        self,
        network: Network,
        token_address: str,
        total_supply: int,
        verified_amm_addresses: set[str] | None = None,
        refresh: bool = False,
    ) -> CheckResult:
        """Query holder distribution with TTL caching."""
        cache_key = (network, token_address.lower())
        now = time.time()
        ttl = self.config.filters.holders.cache_seconds

        if not refresh and cache_key in self._cache:
            entry = self._cache[cache_key]
            if now - entry.cached_at <= ttl:
                return entry.result

        # Query provider
        res = await self.provider.get_holders_distribution(
            network=network,
            token_address=token_address,
            total_supply=total_supply,
            verified_amm_addresses=verified_amm_addresses,
            basis=self.basis,
        )
        if not isinstance(res, CheckResult):
            raise TypeError(f"Provider returned {type(res)}, expected CheckResult")

        self._cache[cache_key] = CachedHoldersResult(result=res, cached_at=now)
        return res
