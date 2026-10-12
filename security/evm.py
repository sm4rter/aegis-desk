"""EVM security check adapters (GoPlus, Honeypot.is, Route) per SPEC §§7.4."""

import asyncio
from typing import Any

from config import AppConfig
from models.contracts import CheckResult, Network, Reason

# Supported EVM chain IDs for GoPlus and Honeypot.is
CHAIN_IDS: dict[Network, int] = {
    Network.base: 8453,
    Network.bsc: 56,
}

# Known AMM router authorities for EVM safety checks [[S2-EVM-ROUTE]]
KNOWN_AMM_AUTHORITIES: dict[Network, set[str]] = {
    Network.base: {
        "0x4752ba5dbc23f44d87826276bf6fd6b1c372ad24",
        "0xbe6d8f0d05cc4ba1a6dd1ec14c26dca9dcaf8d52",
        "0xcf77a3ba9c5c33c72e567d316643719b9aee44a5",
    },
    Network.bsc: {
        "0x10ed43c718714eb63d5aa57b78b54704e256024e",
        "0x13f4ea83d0bd40e75c8222255bc855a974568dd4",
    },
}

SUPPORTED_EVM_DEXES: set[str] = {
    "uniswap_v2",
    "uniswap",
    "pancakeswap",
    "pancakeswap_v2",
    "sushiswap",
    "aerodrome",
    "aerodrome-v2",
    "baseswap",
}


# Strict severity ranking for contradiction resolution per [[S2-API-LIMITS]]
REASON_SEVERITY: dict[Reason, int] = {
    Reason.honeypot: 100,
    Reason.transfer_restriction: 90,
    Reason.buy_tax_high: 80,
    Reason.sell_tax_detected: 80,
    Reason.unsupported_dex: 70,
    Reason.data_unavailable: 10,
}


class EvmSecurityChecker:
    """Security verification for EVM tokens (GoPlus, Honeypot.is, V2 router)."""

    def __init__(self, http_client: Any, config: AppConfig) -> None:
        self.http = http_client
        self.config = config

    async def check_goplus(self, network: Network, contract_address: str) -> CheckResult:
        """Query and parse GoPlus token security API per [[S2-EVM-SECURITY]]."""
        chain_id = CHAIN_IDS.get(network)
        if chain_id is None:
            return CheckResult(passed=False, reason=Reason.data_unavailable)

        addr = contract_address.lower()
        base_url = getattr(
            self.config.security, "goplus_base_url", "https://api.gopluslabs.io/api/v1"
        ).rstrip("/")
        url = f"{base_url}/token_security/{chain_id}?contract_addresses={addr}"

        try:
            resp = await self.http.request_json("goplus", "GET", url)
        except Exception:
            return CheckResult(passed=False, reason=Reason.data_unavailable, transient=True)

        if not isinstance(resp, dict) or resp.get("code") != 1:
            return CheckResult(passed=False, reason=Reason.data_unavailable)

        result_map = resp.get("result", {})
        if not isinstance(result_map, dict) or addr not in result_map:
            return CheckResult(passed=False, reason=Reason.data_unavailable)

        data = result_map[addr]
        if not isinstance(data, dict):
            return CheckResult(passed=False, reason=Reason.data_unavailable)

        # Fatal flags: is_honeypot, cannot_buy
        if data.get("is_honeypot") == "1" or data.get("cannot_buy") == "1":
            return CheckResult(passed=False, reason=Reason.honeypot)

        # Configured fatal flags -> transfer_restriction
        for flag in self.config.filters.evm.fatal_goplus_flags:
            if flag in ("is_honeypot", "cannot_buy"):
                continue
            if data.get(flag) == "1":
                return CheckResult(passed=False, reason=Reason.transfer_restriction)

        # Open source requirement
        if self.config.filters.evm.require_open_source:
            if data.get("is_open_source") != "1":
                return CheckResult(passed=False, reason=Reason.transfer_restriction)

        # Buy / sell tax
        try:
            buy_tax = float(data.get("buy_tax") or 0.0)
            sell_tax = float(data.get("sell_tax") or 0.0)
        except (ValueError, TypeError):
            return CheckResult(passed=False, reason=Reason.data_unavailable)

        if buy_tax > self.config.filters.evm.max_buy_tax:
            return CheckResult(passed=False, reason=Reason.buy_tax_high)

        if sell_tax > self.config.filters.evm.max_sell_tax:
            return CheckResult(passed=False, reason=Reason.sell_tax_detected)

        return CheckResult(passed=True)

    async def check_honeypot_is(self, network: Network, contract_address: str) -> CheckResult:
        """Query and parse Honeypot.is API v2 per [[S2-EVM-SECURITY]]."""
        chain_id = CHAIN_IDS.get(network)
        if chain_id is None:
            return CheckResult(passed=False, reason=Reason.data_unavailable)

        addr = contract_address.lower()
        base_url = getattr(
            self.config.security, "honeypot_is_base_url", "https://api.honeypot.is"
        ).rstrip("/")
        url = f"{base_url}/v2/IsHoneypot?address={addr}&chainID={chain_id}"

        try:
            resp = await self.http.request_json("honeypot_is", "GET", url)
        except Exception:
            return CheckResult(passed=False, reason=Reason.data_unavailable, transient=True)

        if not isinstance(resp, dict):
            return CheckResult(passed=False, reason=Reason.data_unavailable)

        # Error payloads carry none of the simulation fields and must never read as clean.
        if not any(
            key in resp
            for key in ("simulationSuccess", "honeypotResult", "simulationResult", "contractCode")
        ):
            return CheckResult(passed=False, reason=Reason.data_unavailable, transient=True)

        # Simulation success check
        if resp.get("simulationSuccess") is False:
            return CheckResult(passed=False, reason=Reason.honeypot)

        # Honeypot detection
        hp_res = resp.get("honeypotResult", {})
        if isinstance(hp_res, dict) and hp_res.get("isHoneypot") is True:
            return CheckResult(passed=False, reason=Reason.honeypot)

        # Contract code / open source
        if self.config.filters.evm.require_open_source:
            cc = resp.get("contractCode", {})
            if isinstance(cc, dict) and cc.get("openSource") is False:
                return CheckResult(passed=False, reason=Reason.transfer_restriction)

        # Tax normalization: Honeypot.is returns percentages (0-100), convert to ratio / 100
        sim_res = resp.get("simulationResult", {})
        if isinstance(sim_res, dict):
            try:
                buy_tax_pct = float(sim_res.get("buyTax") or 0.0)
                sell_tax_pct = float(sim_res.get("sellTax") or 0.0)
                buy_tax = buy_tax_pct / 100.0
                sell_tax = sell_tax_pct / 100.0
            except (ValueError, TypeError):
                return CheckResult(passed=False, reason=Reason.data_unavailable)

            if buy_tax > self.config.filters.evm.max_buy_tax:
                return CheckResult(passed=False, reason=Reason.buy_tax_high)

            if sell_tax > self.config.filters.evm.max_sell_tax:
                return CheckResult(passed=False, reason=Reason.sell_tax_detected)

        return CheckResult(passed=True)

    async def check(
        self,
        network: Network,
        contract_address: str,
        dex_id: str | None = None,
        router_address: str | None = None,
    ) -> CheckResult:
        """Run full EVM security check: DEX support, known AMM, GoPlus, Honeypot.is."""
        # [[S2-EVM-ROUTE]]
        if dex_id is not None and dex_id.lower() not in SUPPORTED_EVM_DEXES:
            return CheckResult(
                passed=False,
                reason=Reason.unsupported_dex,
                metrics={"dex_id": dex_id},
            )

        known = KNOWN_AMM_AUTHORITIES.get(network, set())
        if router_address is not None and router_address.lower() not in known:
            return CheckResult(
                passed=False,
                reason=Reason.unsupported_dex,
                metrics={"router_address": router_address},
            )

        goplus_res, hp_res = await asyncio.gather(
            self.check_goplus(network, contract_address),
            self.check_honeypot_is(network, contract_address),
        )

        if goplus_res.passed and hp_res.passed:
            return CheckResult(passed=True)

        # Contradiction or failure: use most restrictive completed finding per [[S2-API-LIMITS]]
        reasons: list[Reason] = []
        if not goplus_res.passed and isinstance(goplus_res.reason, Reason):
            reasons.append(goplus_res.reason)
        if not hp_res.passed and isinstance(hp_res.reason, Reason):
            reasons.append(hp_res.reason)

        if not reasons:
            transient = goplus_res.transient or hp_res.transient
            return CheckResult(passed=False, reason=Reason.data_unavailable, transient=transient)

        # Pick reason with highest severity
        chosen_reason = max(reasons, key=lambda r: REASON_SEVERITY.get(r, 0))
        disagreement = goplus_res.reason != hp_res.reason
        transient = goplus_res.transient and hp_res.transient

        return CheckResult(
            passed=False,
            reason=chosen_reason,
            transient=transient,
            metrics={
                "goplus_passed": goplus_res.passed,
                "goplus_reason": str(goplus_res.reason) if goplus_res.reason else None,
                "honeypot_is_passed": hp_res.passed,
                "honeypot_is_reason": str(hp_res.reason) if hp_res.reason else None,
                "disagreement": disagreement,
            },
        )
