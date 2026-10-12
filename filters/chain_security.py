"""Chain security checker and RPC adapters per SPEC §§7.4."""

import time
from typing import Any

from config import AppConfig, FiltersConfig
from models.contracts import (
    CheckResult,
    Network,
    Reason,
    SecurityEvidence,
    SecurityResult,
)
from models.schemas import NormalizedToken
from security.evm import EvmSecurityChecker
from security.holders import HoldersSecurityChecker
from security.holders_provider import create_holders_provider
from security.solana import SolanaSecurityChecker


class GoPlusSecurityClient:
    """Convenience alias for GoPlus security checking."""

    def __init__(
        self, http_client: Any, base_url: str = "https://api.gopluslabs.io/api/v1"
    ) -> None:
        self.http = http_client
        self.base_url = base_url


class HoneypotIsSecurityClient:
    """Convenience alias for Honeypot.is security checking."""

    def __init__(self, http_client: Any, base_url: str = "https://api.honeypot.is") -> None:
        self.http = http_client
        self.base_url = base_url


class ChainSecurityChecker:
    """Unified Stage 2b on-chain security checker per [[S2-SECURITY-COMPLETE]].

    Implements models.interfaces.SecurityChecker protocol.
    """

    def __init__(
        self,
        config: AppConfig | FiltersConfig,
        solana_checker: Any | None = None,
        evm_checker: Any | None = None,
        holders_checker: Any | None = None,
        http_client: Any | None = None,
    ) -> None:
        self.config = config
        self._filters: FiltersConfig = config.filters if isinstance(config, AppConfig) else config

        self.solana_checker = solana_checker or (
            SolanaSecurityChecker(rpc_client=None, config=config)
            if isinstance(config, AppConfig)
            else None
        )
        self.evm_checker = evm_checker or (
            EvmSecurityChecker(http_client=http_client, config=config)
            if isinstance(config, AppConfig)
            else None
        )
        self.holders_checker = holders_checker or (
            HoldersSecurityChecker(
                provider=create_holders_provider(config, http_client),
                config=config,
            )
            if isinstance(config, AppConfig)
            else None
        )
        self._cache: dict[tuple[Network, str], SecurityResult] = {}
        self._cache_ts: dict[tuple[Network, str], float] = {}

    async def check(
        self,
        token: NormalizedToken,
        *,
        refresh: bool = False,
    ) -> SecurityResult:
        """Run all required chain-specific checks with affirmative evidence."""
        cache_key = (token.network, token.address.lower())
        now = time.time()
        ttl = self._filters.holders.cache_seconds

        if not refresh and cache_key in self._cache:
            cached_time = self._cache_ts.get(cache_key, 0.0)
            if now - cached_time <= ttl:
                return self._cache[cache_key]

        if token.network == Network.solana:
            result = await self._check_solana(token)
        elif token.network in (Network.base, Network.bsc):
            result = await self._check_evm(token)
        else:
            check_res = CheckResult(
                passed=False,
                reason=Reason.data_unavailable,
                transient=False,
                metrics={"unsupported_network": token.network.value},
            )
            result = SecurityResult(
                check=check_res,
                token=token,
                evidence=SecurityEvidence(sources=["chain_dispatch"]),
                transient=False,
            )

        self._cache[cache_key] = result
        self._cache_ts[cache_key] = now
        return result

    async def _check_solana(self, token: NormalizedToken) -> SecurityResult:
        sources = ["solana_mint"]
        flags_found: list[str] = []
        raw_evidence: dict[str, Any] = {}

        if self.solana_checker is None:
            check_fail = CheckResult(
                passed=False,
                reason=Reason.data_unavailable,
                transient=True,
                metrics={"missing_checker": "solana"},
            )
            return SecurityResult(
                check=check_fail,
                token=token,
                evidence=SecurityEvidence(sources=sources),
                transient=True,
            )

        # 0. Known AMM authority check [[S2-SOL-KNOWN-AMM]]
        if hasattr(self.solana_checker, "is_known_amm"):
            amm_ok = self.solana_checker.is_known_amm(token.dex_id or "")
            if not amm_ok:
                check_fail = CheckResult(
                    passed=False,
                    reason=Reason.unsupported_dex,
                    transient=False,
                    metrics={"dex_id": token.dex_id},
                )
                return SecurityResult(
                    check=check_fail,
                    token=token,
                    evidence=SecurityEvidence(sources=sources, flags_found=["unknown_amm"]),
                    transient=False,
                )

        # 1. Mint & Token-2022 check
        mint_res = await self.solana_checker.check_mint(token.address)
        raw_evidence["mint_check"] = mint_res.metrics

        if not mint_res.passed:
            if mint_res.reason:
                flags_found.append(str(mint_res.reason.value))
            return SecurityResult(
                check=mint_res,
                token=token,
                evidence=SecurityEvidence(
                    sources=sources,
                    flags_found=flags_found,
                    raw_data=raw_evidence,
                ),
                transient=mint_res.transient,
            )

        # Update token security fields
        token.mint_authority_renounced = True
        token.freeze_authority_renounced = True

        # 2. Holder concentration check
        if self.holders_checker is not None:
            sources.append("holders")
            supply = int(mint_res.metrics.get("supply", 1_000_000_000))
            holders_res = await self.holders_checker.check_holders(
                network=token.network,
                token_address=token.address,
                total_supply=supply,
            )
            raw_evidence["holders_check"] = holders_res.metrics

            if not holders_res.passed:
                if holders_res.reason:
                    flags_found.append(str(holders_res.reason.value))
                return SecurityResult(
                    check=holders_res,
                    token=token,
                    evidence=SecurityEvidence(
                        sources=sources,
                        flags_found=flags_found,
                        raw_data=raw_evidence,
                    ),
                    transient=holders_res.transient,
                )

            token.top_1_holder_percent = float(holders_res.metrics.get("top1_pct", 0.0))
            token.top_10_holder_percent = float(holders_res.metrics.get("top10_pct", 0.0))

        check_passed = CheckResult(passed=True)
        return SecurityResult(
            check=check_passed,
            token=token,
            evidence=SecurityEvidence(
                sources=sources,
                flags_found=flags_found,
                raw_data=raw_evidence,
            ),
            transient=False,
        )

    async def _check_evm(self, token: NormalizedToken) -> SecurityResult:
        sources = ["evm_security"]
        flags_found: list[str] = []
        raw_evidence: dict[str, Any] = {}

        if self.evm_checker is None:
            check_fail = CheckResult(
                passed=False,
                reason=Reason.data_unavailable,
                transient=True,
                metrics={"missing_checker": "evm"},
            )
            return SecurityResult(
                check=check_fail,
                token=token,
                evidence=SecurityEvidence(sources=sources),
                transient=True,
            )

        # 1. GoPlus & Honeypot.is check
        evm_res = await self.evm_checker.check(
            network=token.network,
            contract_address=token.address,
            dex_id=token.dex_id,
            router_address=getattr(token, "router_address", None),
        )
        raw_evidence["evm_check"] = evm_res.metrics

        if not evm_res.passed:
            if evm_res.reason:
                flags_found.append(str(evm_res.reason.value))
            return SecurityResult(
                check=evm_res,
                token=token,
                evidence=SecurityEvidence(
                    sources=sources,
                    flags_found=flags_found,
                    raw_data=raw_evidence,
                ),
                transient=evm_res.transient,
            )

        token.is_honeypot = False

        # 2. Holder concentration check
        if self.holders_checker is not None:
            sources.append("holders")
            holders_res = await self.holders_checker.check_holders(
                network=token.network,
                token_address=token.address,
                total_supply=1_000_000_000,
            )
            raw_evidence["holders_check"] = holders_res.metrics

            if not holders_res.passed:
                if holders_res.reason:
                    flags_found.append(str(holders_res.reason.value))
                return SecurityResult(
                    check=holders_res,
                    token=token,
                    evidence=SecurityEvidence(
                        sources=sources,
                        flags_found=flags_found,
                        raw_data=raw_evidence,
                    ),
                    transient=holders_res.transient,
                )

            token.top_1_holder_percent = float(holders_res.metrics.get("top1_pct", 0.0))
            token.top_10_holder_percent = float(holders_res.metrics.get("top10_pct", 0.0))

        check_passed = CheckResult(passed=True)
        return SecurityResult(
            check=check_passed,
            token=token,
            evidence=SecurityEvidence(
                sources=sources,
                flags_found=flags_found,
                raw_data=raw_evidence,
            ),
            transient=False,
        )
