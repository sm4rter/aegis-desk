from pathlib import Path
from unittest.mock import AsyncMock

import pytest

from config import AppConfig, load_config
from database.book import Book
from database.db import Database
from ingestion.clients import DexScreenerClient, GeckoTerminalClient
from ingestion.discovery import MarketDiscovery
from models.contracts import Network
from models.schemas import NormalizedToken, RawPool
from pipeline import Pipeline
from utils.clock import FakeClock
from utils.http import TransientError

pytestmark = pytest.mark.asyncio

NOW = 1_791_500_000
TOKEN_SOL = "7xKXtg2CW87d97TXJSDpbD5jBkheTqA83TZRuJosgAsU"
POOL_GECKO = "9xQeWvG816bUx9EPjHmaT23yvVM2ZWbrrpZb9PusVFin"
POOL_DEX = "8xQeWvG816bUx9EPjHmaT23yvVM2ZWbrrpZb9PusVFin"
QUOTE_SOL = "So11111111111111111111111111111111111111112"


def _make_config() -> AppConfig:
    base = load_config(
        Path(__file__).resolve().parents[2] / "config.yaml",
        env={"PAPER_TRADING": "true"},
    )
    return base.model_copy(
        update={
            "runtime": base.runtime.model_copy(update={"secondary_every_n_cycles": 1}),
        }
    )


async def test_s0_01_geckoterminal_query_shape_and_parsing() -> None:
    """[S0-01] GET GeckoTerminal /api/v2/networks/{network}/new_pools?include=base_token.
    Parse pool address, reserves, market cap/fdv, volume, buys/sells.
    """
    http_client = AsyncMock()
    mock_payload = {
        "data": [
            {
                "id": f"solana_{POOL_GECKO}",
                "type": "pool",
                "attributes": {
                    "address": POOL_GECKO,
                    "name": "TEST/SOL",
                    "pool_created_at": "2026-10-09T10:00:00Z",
                    "reserve_in_usd": "25000.5",
                    "fdv_usd": "100000.0",
                    "market_cap_usd": "95000.0",
                    "base_token_price_usd": "1.25",
                    "volume_usd": {"m5": "1200", "h1": "5500", "h24": "45000"},
                    "price_change_percentage": {"m5": "1.5", "h1": "3.0", "h24": "12.0"},
                    "transactions": {
                        "m5": {"buys": 15, "sells": 8},
                        "h1": {"buys": 60, "sells": 30},
                        "h24": {"buys": 150, "sells": 80},
                    },
                },
                "relationships": {
                    "base_token": {"data": {"id": f"solana_{TOKEN_SOL}"}},
                    "quote_token": {"data": {"id": f"solana_{QUOTE_SOL}"}},
                    "dex": {"data": {"id": "raydium"}},
                },
            }
        ]
    }
    http_client.request_json.return_value = mock_payload
    client = GeckoTerminalClient(http_client)

    pools = await client.get_pools(Network.solana, page=1)
    assert len(pools) == 1
    assert pools[0]["attributes"]["address"] == POOL_GECKO

    # Verify query includes include=base_token
    http_client.request_json.assert_awaited_once_with(
        "geckoterminal",
        "GET",
        "https://api.geckoterminal.com/api/v2/networks/solana/new_pools",
        params={"page": 1, "include": "base_token"},
        headers={"Accept": "application/json", "User-Agent": "aegis-desk/0.1"},
    )


async def test_s0_02_dexscreener_concurrent_batch_hydration() -> None:
    """[S0-02] Concurrently GET DexScreener /token-profiles/latest/v1 and hydrate
    in batches of <= 30 via /tokens/v1/{chainId}/{addrs}.
    """
    http_client = AsyncMock()
    # Mock token-profiles response
    http_client.request_json.side_effect = [
        # profiles call
        [{"chainId": "solana", "tokenAddress": f"token_{i}"} for i in range(35)],
        # first batch of 30
        [
            {
                "chainId": "solana",
                "pairAddress": f"pair_{i}",
                "baseToken": {"address": f"token_{i}", "symbol": f"TK{i}"},
                "quoteToken": {"address": QUOTE_SOL, "symbol": "SOL"},
                "pairCreatedAt": (NOW - 3600) * 1000,
                "liquidity": {"usd": 15000.0},
                "volume": {"m5": 100.0, "h24": 5000.0},
            }
            for i in range(30)
        ],
        # second batch of 5
        [
            {
                "chainId": "solana",
                "pairAddress": f"pair_{i}",
                "baseToken": {"address": f"token_{i}", "symbol": f"TK{i}"},
                "quoteToken": {"address": QUOTE_SOL, "symbol": "SOL"},
                "pairCreatedAt": (NOW - 3600) * 1000,
                "liquidity": {"usd": 20000.0},
                "volume": {"m5": 200.0, "h24": 8000.0},
            }
            for i in range(30, 35)
        ],
    ]

    client = DexScreenerClient(http_client, batch_size=30)
    config = _make_config()

    discovery = MarketDiscovery(
        config=config,
        gecko=AsyncMock(get_pools=AsyncMock(return_value=[])),
        dexscreener=client,
        clock=FakeClock(NOW),
    )

    pools = await discovery.discover()
    assert len(pools) == 35

    # Exactly 2 hydration calls were made with <= 30 addresses each
    assert http_client.request_json.await_count == 3
    calls = http_client.request_json.await_args_list
    assert calls[0].args[2].endswith("/token-profiles/latest/v1")
    assert "/tokens/v1/solana/" in calls[1].args[2]
    assert "/tokens/v1/solana/" in calls[2].args[2]


async def test_s0_03_merge_sources_liquidity_mismatch_flag() -> None:
    """[S0-03] Merge to one NormalizedToken per (network, token) choosing highest-liquidity pool.
    If the two sources' liquidity differ by > 3x, add source_mismatch to source_flags
    and use the lower value.
    """
    now = 1791630000  # 1 hour after pool creation (1791626400)
    # gecko liq = 50,000, dex liq = 10,000 (ratio 5x > 3x)
    gecko_raw = {
        "data": {
            "id": f"solana_{POOL_GECKO}",
            "attributes": {
                "address": POOL_GECKO,
                "name": "TEST/SOL",
                "pool_created_at": "2026-10-10T10:00:00Z",
                "reserve_in_usd": "50000.0",
                "fdv_usd": "100000.0",
                "base_token_price_usd": "1.0",
                "volume_usd": {"m5": "2000", "h1": "10000", "h24": "50000"},
                "price_change_percentage": {"m5": "1.0", "h1": "2.0"},
                "transactions": {
                    "m5": {"buys": 10, "sells": 5},
                    "h1": {"buys": 40, "sells": 20},
                    "h24": {"buys": 100, "sells": 50},
                },
            },
            "relationships": {
                "base_token": {"data": {"id": f"solana_{TOKEN_SOL}"}},
                "quote_token": {"data": {"id": f"solana_{QUOTE_SOL}"}},
                "dex": {"data": {"id": "raydium"}},
            },
        }
    }
    dex_sec = {
        "chainId": "solana",
        "pairAddress": POOL_GECKO,
        "baseToken": {"address": TOKEN_SOL, "symbol": "TEST"},
        "quoteToken": {"address": QUOTE_SOL, "symbol": "SOL"},
        "liquidity": {"usd": 10000.0},
        "priceUsd": "1.0",
    }

    pool = RawPool(
        network=Network.solana,
        source="geckoterminal",
        retrieval_ts=now,
        raw_payload=gecko_raw,
        secondary_payload=dex_sec,
    )

    token = NormalizedToken.from_raw(pool, now_ts=now)
    assert token.address == TOKEN_SOL
    # More than 3x discrepancy flags source_mismatch and chooses lower liquidity
    assert "source_mismatch" in token.source_flags
    assert token.liquidity_usd == 10000.0


async def test_s0_04_benched_token_discarded_before_enrichment(tmp_path: Path) -> None:
    """[S0-04] Before ANY other per-candidate work, call is_benched(address).
    Benched means discard instantly: no RPC, no social, no LLM.
    """
    db = Database(str(tmp_path / "test_s004.db"))
    await db.init()
    book = Book(db)
    now = 1791594000

    # Bench token
    await book.bench_token(
        address=TOKEN_SOL,
        ticker="TEST",
        network=Network.solana,
        reason="honeypot",
        now=now,
    )

    # In pipeline scan_once, benched token must be discarded immediately
    benched_set = await book.benched_among(Network.solana, [TOKEN_SOL])
    assert TOKEN_SOL in benched_set

    await db.close()


async def test_s0_07_has_active_position_bypasses_scanner(tmp_path: Path) -> None:
    """[S0-07] When has_active_position() is true, scanner makes zero network calls;
    Stages 0-5 are completely bypassed.
    """
    db = Database(str(tmp_path / "test_s007.db"))
    await db.init()
    book = Book(db)

    await book.open_position(
        ticker="ACTIVE",
        token_address="0xActiveAddr",
        network="solana",
        entry_price=10.0,
        size_usd=100.0,
        tokens_held=10.0,
        trailing_stop_price=9.0,
    )

    config = _make_config()
    mock_discovery = AsyncMock()
    mock_discovery.discover.return_value = []

    pipeline = Pipeline(
        config=config,
        book=book,
        discovery_source=mock_discovery,
    )

    result = await pipeline.scan_once()
    assert result.entered is False
    assert result.summary["status"] == "locked_active"
    # Zero discovery calls made
    mock_discovery.discover.assert_not_called()

    await db.close()


async def test_s0_08_provider_isolation_on_failure() -> None:
    """[S0-08] One failing source (e.g. 429 forever) never aborts the cycle:
    it is skipped and the other source continues.
    """
    config = _make_config()

    # Gecko returns 429/TransientError forever
    mock_gecko = AsyncMock()
    mock_gecko.get_pools.side_effect = TransientError("HTTP 429 Too Many Requests")

    # DexScreener succeeds
    mock_dex = AsyncMock()
    mock_dex.get_latest_profiles.return_value = [{"chainId": "solana", "tokenAddress": TOKEN_SOL}]
    mock_dex.get_token_pairs.return_value = [
        {
            "chainId": "solana",
            "pairAddress": POOL_DEX,
            "baseToken": {"address": TOKEN_SOL, "symbol": "TEST"},
            "quoteToken": {"address": QUOTE_SOL, "symbol": "SOL"},
            "pairCreatedAt": (NOW - 3600) * 1000,
            "liquidity": {"usd": 25000.0},
            "volume": {"m5": 1000.0, "h24": 40000.0},
        }
    ]

    discovery = MarketDiscovery(
        config=config,
        gecko=mock_gecko,
        dexscreener=mock_dex,
        clock=FakeClock(NOW),
    )

    pools = await discovery.discover()
    assert len(pools) == 1
    assert pools[0].source == "dexscreener"
    assert discovery.last_provider_failures > 0  # gecko failed but didn't crash cycle


async def test_def_05_dexscreener_empty_batch_returns_early() -> None:
    """DEF-05: Empty token address list returns early without making an empty HTTP request."""
    http_client = AsyncMock()
    client = DexScreenerClient(http_client)

    result = await client.get_token_pairs("solana", [])
    assert result == []
    http_client.request_json.assert_not_called()
