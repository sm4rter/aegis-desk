from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock

import pytest

from config import AppConfig, load_config
from ingestion.clients import DexScreenerClient, MarketDataResponseError
from ingestion.discovery import MarketDiscovery
from models.contracts import Network
from utils.clock import FakeClock
from utils.http import TransientError

NOW = 1_791_414_000
TOKEN_A = "7xKXtg2CW87d97TXJSDpbD5jBkheTqA83TZRuJosgAsU"
TOKEN_C = "6M6Gg2wU1K7kTgMZy5MCnKp4Y9x2kFJfS5fT5v5D5T2a"
POOL_A = "9xQeWvG816bUx9EPjHmaT23yvVM2ZWbrrpZb9PusVFin"
POOL_B = "8xQeWvG816bUx9EPjHmaT23yvVM2ZWbrrpZb9PusVFin"
QUOTE = "So11111111111111111111111111111111111111112"


def _gecko(token: str, pool: str) -> dict[str, Any]:
    created = datetime.fromtimestamp(NOW - 3600, tz=timezone.utc).isoformat()
    return {
        "id": f"solana_{pool}",
        "type": "pool",
        "attributes": {
            "address": pool,
            "name": "TEST/SOL",
            "pool_created_at": created.replace("+00:00", "Z"),
            "base_token_price_usd": "1.25",
            "reserve_in_usd": "25000",
            "market_cap_usd": "100000",
            "fdv_usd": "100000",
            "volume_usd": {"m5": "500", "h24": "50000"},
            "price_change_percentage": {"m5": "1.0", "h1": "2.0", "h24": "3.0"},
            "transactions": {
                "m5": {"buys": 20, "sells": 10},
                "h1": {"buys": 80, "sells": 40},
                "h24": {"buys": 120, "sells": 50},
            },
        },
        "relationships": {
            "base_token": {"data": {"id": f"solana_{token}"}},
            "quote_token": {"data": {"id": f"solana_{QUOTE}"}},
            "dex": {"data": {"id": "raydium"}},
        },
    }


def _dex(
    token: str,
    pool: str,
    *,
    chain: str = "solana",
    created_ms: int | None = (NOW - 3600) * 1000,
) -> dict[str, Any]:
    pair: dict[str, Any] = {
        "chainId": chain,
        "pairAddress": pool,
        "baseToken": {"address": token, "symbol": "TEST", "name": "Test Token"},
        "quoteToken": {"address": QUOTE, "symbol": "SOL"},
        "dexId": "raydium",
        "priceUsd": "1.25",
        "liquidity": {"usd": 25000},
        "marketCap": 100000,
        "fdv": 100000,
        "volume": {"m5": 500, "h24": 50000},
        "priceChange": {"m5": 1.0, "h1": 2.0, "h24": 3.0},
        "txns": {
            "m5": {"buys": 20, "sells": 10},
            "h1": {"buys": 80, "sells": 40},
            "h24": {"buys": 120, "sells": 50},
        },
    }
    if created_ms is not None:
        pair["pairCreatedAt"] = created_ms
    return pair


def _config(networks: tuple[str, ...] = ("solana",), batch: int = 30, pages: int = 1) -> AppConfig:
    base = load_config(
        Path(__file__).resolve().parents[1] / "config.yaml",
        env={"PAPER_TRADING": "true"},
    )
    return base.model_copy(
        update={
            "runtime": base.runtime.model_copy(
                update={"networks": list(networks), "secondary_every_n_cycles": 1}
            ),
            "ingestion": base.ingestion.model_copy(
                update={
                    "new_pools_pages": {name: pages for name in networks},
                    "dexscreener_batch_size": batch,
                    "dexscreener_max_pool_age_hours": 72,
                }
            ),
        }
    )


class FakeGecko:
    def __init__(self, pages: dict[int, list[dict[str, Any]]], fail_page: int | None = None):
        self.pages = pages
        self.fail_page = fail_page

    async def get_pools(self, network: Network, page: int = 1) -> list[dict[str, Any]]:
        if page == self.fail_page:
            raise TransientError("gecko unavailable")
        return self.pages.get(page, [])


class FakeDex:
    def __init__(
        self,
        profiles: list[dict[str, Any]],
        pairs_by_chain: dict[str, list[dict[str, Any]]],
        fail_profiles: bool = False,
    ) -> None:
        self.profiles = profiles
        self.pairs_by_chain = pairs_by_chain
        self.fail_profiles = fail_profiles
        self.calls: list[tuple[str, list[str]]] = []

    async def get_latest_profiles(self) -> list[dict[str, Any]]:
        if self.fail_profiles:
            raise TransientError("dexscreener unavailable")
        return self.profiles

    async def get_token_pairs(self, chain_id: str, token_addresses: Any) -> list[dict[str, Any]]:
        self.calls.append((chain_id, list(token_addresses)))
        pairs = self.pairs_by_chain.get(chain_id, [])
        return [p for p in pairs if p["baseToken"]["address"] in token_addresses]


@pytest.mark.asyncio
async def test_discovery_merges_both_providers_and_maps_chains() -> None:
    gecko = FakeGecko({1: [_gecko(TOKEN_A, POOL_A)]})
    dex = FakeDex(
        profiles=[
            {"chainId": "solana", "tokenAddress": TOKEN_C},
            {"chainId": "ethereum", "tokenAddress": "0x" + "a" * 40},
        ],
        pairs_by_chain={"solana": [_dex(TOKEN_C, POOL_B)]},
    )
    discovery = MarketDiscovery(_config(), gecko, dex, FakeClock(initial_time=NOW))

    pools = await discovery.discover()

    assert sorted(p.source for p in pools) == ["dexscreener", "geckoterminal"]
    assert {p.network for p in pools} == {Network.solana}
    assert dex.calls == [("solana", [TOKEN_C])]
    assert discovery.last_provider_failures == 0


@pytest.mark.asyncio
async def test_discovery_isolates_provider_failures() -> None:
    gecko = FakeGecko({2: [_gecko(TOKEN_A, POOL_A)]}, fail_page=1)
    dex = FakeDex(
        profiles=[{"chainId": "solana", "tokenAddress": TOKEN_C}],
        pairs_by_chain={"solana": [_dex(TOKEN_C, POOL_B)]},
    )
    discovery = MarketDiscovery(_config(pages=2), gecko, dex, FakeClock(initial_time=NOW))

    pools = await discovery.discover()

    assert [p.source for p in pools] == ["geckoterminal", "dexscreener"]
    assert discovery.last_provider_failures == 1

    dex_down = FakeDex(profiles=[], pairs_by_chain={}, fail_profiles=True)
    discovery_down = MarketDiscovery(
        _config(), FakeGecko({1: [_gecko(TOKEN_A, POOL_A)]}), dex_down, FakeClock(initial_time=NOW)
    )
    pools_down = await discovery_down.discover()

    assert [p.source for p in pools_down] == ["geckoterminal"]
    assert discovery_down.last_provider_failures == 1


@pytest.mark.asyncio
async def test_discovery_drops_stale_undated_and_mismatched_pairs() -> None:
    stale_ms = (NOW - 100 * 3600) * 1000
    pairs = [
        _dex(TOKEN_A, POOL_A),
        _dex(TOKEN_A, POOL_B, created_ms=stale_ms),
        _dex(TOKEN_A, POOL_B, created_ms=None),
        _dex(TOKEN_A, POOL_B, chain="base"),
    ]
    dex = FakeDex(
        profiles=[{"chainId": "solana", "tokenAddress": TOKEN_A}],
        pairs_by_chain={"solana": pairs},
    )
    discovery = MarketDiscovery(_config(), FakeGecko({}), dex, FakeClock(initial_time=NOW))

    pools = await discovery.discover()

    assert len(pools) == 1
    assert pools[0].raw_payload["pairAddress"] == POOL_A


@pytest.mark.asyncio
async def test_discovery_batches_profile_lookups() -> None:
    profiles = [{"chainId": "solana", "tokenAddress": t} for t in (TOKEN_A, TOKEN_C, QUOTE)]
    dex = FakeDex(profiles=profiles, pairs_by_chain={})
    discovery = MarketDiscovery(_config(batch=2), FakeGecko({}), dex, FakeClock(initial_time=NOW))

    await discovery.discover()

    assert [len(addresses) for _, addresses in dex.calls] == [2, 1]


@pytest.mark.asyncio
async def test_dexscreener_client_rejects_oversized_batch_and_bad_shape() -> None:
    http_client = AsyncMock()
    client = DexScreenerClient(http_client, batch_size=2)

    with pytest.raises(ValueError, match="exceeds 2"):
        await client.get_token_pairs("solana", [TOKEN_A, TOKEN_C, QUOTE])
    http_client.request_json.assert_not_called()

    http_client.request_json.return_value = {"not": "a list"}
    with pytest.raises(MarketDataResponseError):
        await client.get_latest_profiles()


@pytest.mark.asyncio
async def test_dexscreener_client_builds_token_pair_url() -> None:
    http_client = AsyncMock()
    http_client.request_json.return_value = []
    client = DexScreenerClient(http_client)

    await client.get_token_pairs("base", [TOKEN_A])

    assert (
        http_client.request_json.await_args.args[2]
        == f"https://api.dexscreener.com/tokens/v1/base/{TOKEN_A}"
    )
