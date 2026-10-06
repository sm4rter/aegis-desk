import pytest

from ingestion.clients import DexScreenerClient, GeckoTerminalClient
from ingestion.normalization import Stage0, Stage1
from models.contracts import Network


@pytest.mark.asyncio
async def test_geckoterminal_stub() -> None:
    client = GeckoTerminalClient()
    assert client.base_url == "https://api.geckoterminal.com/api/v2"
    res = await client.get_pools(Network.solana)
    assert isinstance(res, list)


@pytest.mark.asyncio
async def test_dexscreener_stub() -> None:
    client = DexScreenerClient()
    assert client.base_url == "https://api.dexscreener.com/latest/dex"
    res = await client.get_pools(Network.solana)
    assert isinstance(res, list)


def test_stage0_dedup() -> None:
    stage0 = Stage0()
    raw_data = [
        {"network": "base", "normalized_token_address": "0x123", "price": 10},
        {"network": "base", "normalized_token_address": "0x123", "price": 11},
        {"network": "solana", "normalized_token_address": "abc", "price": 5},
    ]
    deduped = stage0.dedup(raw_data)
    assert len(deduped) == 2


def test_stage1_normalization() -> None:
    stage1 = Stage1()
    raw = {
        "network": "solana",
        "normalized_token_address": "abc",
        "ticker": "SOL",
        "name": "Solana",
        "pool_address": "def",
        "dex_id": "raydium",
        "quote_token_address": "ghi",
        "source": "geckoterminal",
        "created_at_ts": 123456,
        "age_minutes": 1.0,
        "liquidity_usd": 1000.0,
        "market_cap_usd": 2000.0,
        "volume_24h_usd": 500.0,
        "volume_5m_usd": 10.0,
        "price_usd": 20.0,
        "price_change_5m": 1.0,
        "price_change_1h": 2.0,
        "buys_5m": 1,
        "sells_5m": 1,
        "buys_1h": 1,
        "sells_1h": 1,
        "buys_24h": 1,
        "sells_24h": 1,
        "tx_count_24h": 2,
        "buy_sell_imbalance_5m": 0.0,
        "buy_sell_imbalance_1h": 0.0,
        "buy_sell_imbalance_24h": 0.0,
    }
    token = stage1.normalize(raw)
    assert token.address == "abc"
    assert token.network == Network.solana
