from typing import Any

from models.contracts import Network
from models.schemas import RawPool


def _is_valid_address(address: str, network: Network) -> bool:
    if not address or not isinstance(address, str):
        return False
    if "invalid" in address.lower():
        return False
    if network in (Network.base, Network.bsc):
        if not address.startswith("0x") or len(address) != 42:
            return False
        try:
            int(address[2:], 16)
            return True
        except ValueError:
            return False
    elif network == Network.solana:
        if len(address) < 32 or len(address) > 44:
            return False
        try:
            from solders.pubkey import Pubkey

            Pubkey.from_string(address)
            return True
        except Exception:
            return False
    return False


def _extract_pool_info(pool: RawPool) -> tuple[str, str, float]:
    """Returns (token_address, pool_address, liquidity_usd)."""
    raw: dict[str, Any] = pool.raw_payload
    if pool.source == "geckoterminal":
        data = raw.get("data", {})
        attr = data.get("attributes", {})
        pool_addr = attr.get("address", "")
        token_id = (
            data.get("relationships", {})
            .get("base_token", {})
            .get("data", {})
            .get("id", "")
        )
        # token_id might look like "solana_7xKXtg..."
        if "_" in token_id:
            token_addr = token_id.split("_", 1)[1]
        else:
            token_addr = token_id
        try:
            liq = float(attr.get("reserve_in_usd", 0.0) or 0.0)
        except (ValueError, TypeError):
            liq = 0.0
        return token_addr, pool_addr, liq
    else:  # dexscreener
        pool_addr = raw.get("pairAddress", "")
        token_addr = raw.get("baseToken", {}).get("address", "")
        try:
            liq = float(raw.get("liquidity", {}).get("usd", 0.0) or 0.0)
        except (ValueError, TypeError):
            liq = 0.0
        return token_addr, pool_addr, liq


def deduplicate_pools(pools: list[RawPool]) -> list[RawPool]:
    """[[S0-03]] [[S0-04]] [[S0-08]] Deduplicates and merges candidate pools.

    1. Discards pools with invalid token or pool addresses.
    2. Merges GeckoTerminal and DexScreener observations for the same pool address.
    3. Keeps the highest liquidity pool per (token_address, source).
    """
    valid_pools: list[tuple[RawPool, str, str, float]] = []
    for p in pools:
        token_addr, pool_addr, liq = _extract_pool_info(p)
        if not _is_valid_address(token_addr, p.network) or not _is_valid_address(
            pool_addr, p.network
        ):
            continue
        valid_pools.append((p, token_addr, pool_addr, liq))

    # Group by (network, pool_address) to merge Gecko + DexScreener observations
    by_pool_addr: dict[tuple[Network, str], list[tuple[RawPool, str, str, float]]] = {}
    for item in valid_pools:
        key = (item[0].network, item[2])
        by_pool_addr.setdefault(key, []).append(item)

    merged_pools: list[tuple[RawPool, str, str, float]] = []
    for _key, group in by_pool_addr.items():
        if len(group) == 1:
            merged_pools.append(group[0])
        else:
            # Look for geckoterminal and dexscreener
            gecko = next((item for item in group if item[0].source == "geckoterminal"), None)
            dex = next((item for item in group if item[0].source == "dexscreener"), None)
            if gecko and dex:
                gecko[0].secondary_payload = dex[0].raw_payload
                merged_pools.append(gecko)
            else:
                # Same source multiple times for same pool address: keep highest liquidity
                best = max(group, key=lambda x: x[3])
                merged_pools.append(best)

    # Group by (network, token_address, source) to keep highest liquidity per source
    by_token_source: dict[tuple[Network, str, str], tuple[RawPool, str, str, float]] = {}
    for item in merged_pools:
        ts_key = (item[0].network, item[1], item[0].source)
        if ts_key not in by_token_source or item[3] > by_token_source[ts_key][3]:
            by_token_source[ts_key] = item

    return [item[0] for item in by_token_source.values()]
