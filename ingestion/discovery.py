"""Stage 0 market discovery from GeckoTerminal and DEX Screener per SPEC §7.1."""

import asyncio
import logging
from collections.abc import Sequence
from typing import Any, Protocol

# pyrefly: ignore [missing-import]
from config import AppConfig

# pyrefly: ignore [missing-import]
from ingestion.clients import MarketDataResponseError

# pyrefly: ignore [missing-import]
from ingestion.paper_scanner import PoolSource

# pyrefly: ignore [missing-import]
from models.contracts import Network

# pyrefly: ignore [missing-import]
from models.schemas import RawPool

# pyrefly: ignore [missing-import]
from utils.clock import Clock, SystemClock

# pyrefly: ignore [missing-import]
from utils.http import PermanentError, TransientError

logger = logging.getLogger(__name__)

DEX_CHAIN_IDS: dict[Network, str] = {
    Network.solana: "solana",
    Network.base: "base",
    Network.bsc: "bsc",
}
DEX_NETWORKS: dict[str, Network] = {chain: network for network, chain in DEX_CHAIN_IDS.items()}
PROVIDER_ERRORS = (TransientError, PermanentError, MarketDataResponseError)


class DexScreenerSource(Protocol):
    async def get_latest_profiles(self) -> list[dict[str, Any]]: ...

    async def get_token_pairs(
        self, chain_id: str, token_addresses: Sequence[str]
    ) -> list[dict[str, Any]]: ...


class MarketDiscovery:
    """Collects pool observations from both providers.

    A failing provider is counted and skipped; it never discards records from the other one.
    """

    def __init__(
        self,
        config: AppConfig,
        gecko: PoolSource,
        dexscreener: DexScreenerSource,
        clock: Clock | None = None,
    ) -> None:
        self.config = config
        self.gecko = gecko
        self.dexscreener = dexscreener
        self.clock = clock or SystemClock()
        self.networks = tuple(dict.fromkeys(Network(name) for name in config.runtime.networks))
        self.secondary_every_n_cycles = max(1, int(config.runtime.secondary_every_n_cycles))
        self._cycle_count = 0
        self.last_provider_failures = 0

    async def _discover_gecko(self, now: int) -> tuple[list[RawPool], int]:
        pools: list[RawPool] = []
        failures = 0
        include_trending = self.config.ingestion.include_trending_pools
        include_top_volume = self.config.ingestion.include_top_volume_pools
        for network in self.networks:
            pages = self.config.ingestion.new_pools_pages.get(network.value, 0)
            fetchers: list[tuple[str, Any]] = [("new_pools", self.gecko.get_pools)]
            if include_trending and hasattr(self.gecko, "get_trending_pools"):
                fetchers.append(("trending_pools", self.gecko.get_trending_pools))
            if include_top_volume and hasattr(self.gecko, "get_top_volume_pools"):
                fetchers.append(("top_volume_pools", self.gecko.get_top_volume_pools))
            for source_tag, fetcher in fetchers:
                for page in range(1, pages + 1):
                    try:
                        records = await fetcher(network, page)
                    except PROVIDER_ERRORS as exc:
                        failures += 1
                        logger.error(
                            "GeckoTerminal %s request failed for network=%s page=%s: %s",
                            source_tag,
                            network.value,
                            page,
                            exc,
                        )
                        continue
                    pools.extend(
                        RawPool(
                            network=network,
                            source="geckoterminal",
                            retrieval_ts=now,
                            raw_payload={"data": record, "source_tag": source_tag},
                        )
                        for record in records
                    )
        return pools, failures

    async def discover(self) -> list[RawPool]:
        now = self.clock.now()
        self._cycle_count += 1

        tasks = [self._discover_gecko(now)]
        # [[S0-CADENCE]] secondary networks (DexScreener) only every N cycles
        include_secondary = self._cycle_count % self.secondary_every_n_cycles == 0
        if include_secondary:
            tasks.append(self._discover_dexscreener(now))

        results = await asyncio.gather(*tasks)
        gecko_pools, gecko_failures = results[0]
        if include_secondary:
            dex_pools, dex_failures = results[1]
        else:
            dex_pools, dex_failures = [], 0

        self.last_provider_failures = gecko_failures + dex_failures
        return gecko_pools + dex_pools

    async def _discover_dexscreener(self, now: int) -> tuple[list[RawPool], int]:
        try:
            profiles = await self.dexscreener.get_latest_profiles()
        except PROVIDER_ERRORS as exc:
            logger.error("DEX Screener profile request failed: %s", exc)
            return [], 1

        tokens_by_network: dict[Network, list[str]] = {}
        for profile in profiles:
            chain = profile.get("chainId")
            token = profile.get("tokenAddress")
            if not isinstance(chain, str) or chain not in DEX_NETWORKS:
                continue
            if not isinstance(token, str) or not token:
                continue
            bucket = tokens_by_network.setdefault(DEX_NETWORKS[chain], [])
            if token not in bucket:
                bucket.append(token)

        batch_size = self.config.ingestion.dexscreener_batch_size
        max_age_seconds = self.config.ingestion.dexscreener_max_pool_age_hours * 3600
        pools: list[RawPool] = []
        failures = 0

        for network in self.networks:
            chain_id = DEX_CHAIN_IDS[network]
            tokens = tokens_by_network.get(network, [])
            for start in range(0, len(tokens), batch_size):
                batch = tokens[start : start + batch_size]
                try:
                    pairs = await self.dexscreener.get_token_pairs(chain_id, batch)
                except PROVIDER_ERRORS as exc:
                    failures += 1
                    logger.error("DEX Screener pair request failed for %s: %s", chain_id, exc)
                    continue
                for pair in pairs:
                    if pair.get("chainId") != chain_id:
                        continue
                    if not _created_within(pair, now, max_age_seconds):
                        continue
                    pools.append(
                        RawPool(
                            network=network,
                            source="dexscreener",
                            retrieval_ts=now,
                            raw_payload=pair,
                        )
                    )
        return pools, failures


def _created_within(pair: dict[str, Any], now: int, max_age_seconds: int) -> bool:
    """Pool age is checked only from the resolved creation time; missing time fails closed."""
    created_ms = pair.get("pairCreatedAt")
    if not isinstance(created_ms, (int, float)) or isinstance(created_ms, bool):
        return False
    age_seconds = now - created_ms / 1000
    return 0 <= age_seconds <= max_age_seconds
