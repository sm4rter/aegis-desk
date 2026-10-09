"""Unified security checker orchestrating Stage 2b checks per SPEC §7.4."""

from typing import Any

from config import AppConfig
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
from security.solana import SolanaSecurityChecker


class DefaultSecurityChecker:
    """Orchestrates Stage 2b on-chain and provider security verification."""

    def __init__(
        self,
        config: AppConfig,
        evm_checker: EvmSecurityChecker | Any = None,
        solana_checker: SolanaSecurityChecker | Any = None,
        holders_checker: HoldersSecurityChecker | Any = None,
    ) -> None:
        self.config = config
        self.evm_checker = evm_checker
        self.solana_checker = solana_checker
        self.holders_checker = holders_checker

    async def check(self, token: Any, *, refresh: bool = False) -> SecurityResult:
        """Run complete chain-specific security checks per [[S2-SECURITY-COMPLETE]]."""
        if not isinstance(token, NormalizedToken):
            res = CheckResult(passed=False, reason=Reason.data_unavailable)
            return SecurityResult(check=res, token=token, transient=False)

        sources: list[str] = []
        flags: list[str] = []
        raw: dict[str, Any] = {}
        updates: dict[str, Any] = {}

        if token.network in (Network.base, Network.bsc):
            # EVM security checks: GoPlus & Honeypot.is & EVM router
            if self.evm_checker is not None:
                evm_res = await self.evm_checker.check(
                    network=token.network,
                    contract_address=token.address,
                    dex_id=token.dex_id,
                )
            else:
                evm_res = CheckResult(
                    passed=False,
                    reason=Reason.data_unavailable,
                    transient=True,
                    metrics={"provider": "not_configured"},
                )

            sources.extend(["evm_security", "goplus", "honeypot_is"])
            raw["evm_security"] = evm_res.metrics

            if not evm_res.passed:
                if evm_res.reason:
                    flags.append(str(evm_res.reason))
                evidence = SecurityEvidence(sources=sources, flags_found=flags, raw_data=raw)
                return SecurityResult(
                    check=evm_res,
                    token=token,
                    evidence=evidence,
                    transient=evm_res.transient,
                )

            updates["is_honeypot"] = False

        elif token.network == Network.solana:
            # Solana mint & Token-2022 checks
            if self.solana_checker is not None:
                sol_res = await self.solana_checker.check_mint(mint_pubkey=token.address)
            else:
                sol_res = CheckResult(
                    passed=False,
                    reason=Reason.data_unavailable,
                    transient=True,
                    metrics={"provider": "not_configured"},
                )

            sources.extend(["solana_mint", "solana_rpc"])
            raw["solana_mint"] = sol_res.metrics

            if not sol_res.passed:
                if sol_res.reason:
                    flags.append(str(sol_res.reason))
                evidence = SecurityEvidence(sources=sources, flags_found=flags, raw_data=raw)
                return SecurityResult(
                    check=sol_res,
                    token=token,
                    evidence=evidence,
                    transient=sol_res.transient,
                )

            updates["mint_authority_renounced"] = True
            updates["freeze_authority_renounced"] = True

        else:
            res = CheckResult(passed=False, reason=Reason.data_unavailable)
            return SecurityResult(check=res, token=token, transient=False)

        # Holders concentration check
        if self.holders_checker is not None:
            holders_res = await self.holders_checker.check_holders(
                network=token.network,
                token_address=token.address,
                total_supply=int(token.market_cap_usd / token.price_usd)
                if token.price_usd > 0
                else 0,
                refresh=refresh,
            )
        else:
            holders_res = CheckResult(
                passed=False,
                reason=Reason.data_unavailable,
                transient=True,
                metrics={"provider": "not_configured"},
            )

        sources.append("holders")
        raw["holders"] = holders_res.metrics

        if not holders_res.passed:
            if holders_res.reason:
                flags.append(str(holders_res.reason))
            evidence = SecurityEvidence(sources=sources, flags_found=flags, raw_data=raw)
            return SecurityResult(
                check=holders_res,
                token=token,
                evidence=evidence,
                transient=holders_res.transient,
            )

        if "top1_pct" in holders_res.metrics:
            updates["top_1_holder_percent"] = float(holders_res.metrics["top1_pct"])
        if "top10_pct" in holders_res.metrics:
            updates["top_10_holder_percent"] = float(holders_res.metrics["top10_pct"])

        # Affirmative evidence complete
        evidence = SecurityEvidence(sources=sources, flags_found=flags, raw_data=raw)
        updated_token = token.model_copy(update=updates)

        return SecurityResult(
            check=CheckResult(passed=True),
            token=updated_token,
            evidence=evidence,
            transient=False,
        )


ChainSecurityChecker = DefaultSecurityChecker
