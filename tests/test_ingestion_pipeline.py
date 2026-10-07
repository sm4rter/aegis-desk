from typing import Any

from ingestion.pipeline import deduplicate_pools
from models.contracts import Network
from models.schemas import RawPool


def _sol_pool(
    token_addr: str,
    pool_addr: str,
    source: str = "geckoterminal",
    liq: float = 10000.0,
) -> RawPool:
    if source == "geckoterminal":
        payload: dict[str, Any] = {
            "data": {
                "id": f"solana_{pool_addr}",
                "attributes": {
                    "address": pool_addr,
                    "name": "TEST/SOL",
                    "reserve_in_usd": str(liq),
                    "base_token_price_usd": "1.0",
                    "pool_created_at": "2026-10-06T12:00:00Z",
                    "volume_usd": {"m5": "100", "h24": "1000"},
                    "price_change_percentage": {"m5": "0.1", "h1": "0.5"},
                    "transactions": {
                        "m5": {"buys": 10, "sells": 5},
                        "h1": {"buys": 20, "sells": 10},
                        "h24": {"buys": 50, "sells": 25},
                    },
                },
                "relationships": {
                    "base_token": {"data": {"id": f"solana_{token_addr}"}},
                    "quote_token": {
                        "data": {"id": "solana_So11111111111111111111111111111111111111112"}
                    },
                    "dex": {"data": {"id": "raydium"}},
                },
            }
        }
    else:  # dexscreener
        payload = {
            "chainId": "solana",
            "pairAddress": pool_addr,
            "baseToken": {"address": token_addr, "symbol": "TEST", "name": "Test Token"},
            "quoteToken": {
                "address": "So11111111111111111111111111111111111111112",
                "symbol": "SOL",
            },
            "dexId": "raydium",
            "pairCreatedAt": 1791288000000,
            "priceUsd": "1.0",
            "liquidity": {"usd": liq},
            "volume": {"m5": 100.0, "h24": 1000.0},
            "priceChange": {"m5": 0.1, "h1": 0.5},
            "txns": {
                "m5": {"buys": 10, "sells": 5},
                "h1": {"buys": 20, "sells": 10},
                "h24": {"buys": 50, "sells": 25},
            },
        }

    return RawPool(
        network=Network.solana,
        source=source,
        retrieval_ts=1791288100,
        raw_payload=payload,
    )


def test_deduplicate_pools_invalid_address_discarded() -> None:
    # Invalid Solana address (not valid base58 32 bytes)
    bad_pool = _sol_pool(token_addr="invalid-address", pool_addr="invalid-pool")
    good_tok = "7xKXtg2CW87d97TXJSDpbD5jBkheTqA83TZRuJosgAsU"
    good_pool_addr = "9xQeWvG816bUx9EPjHmaT23yvVM2ZWbrrpZb9PusVFin"
    valid_pool = _sol_pool(token_addr=good_tok, pool_addr=good_pool_addr)

    result = deduplicate_pools([bad_pool, valid_pool])
    assert len(result) == 1
    assert result[0].network == Network.solana


def test_deduplicate_pools_highest_liquidity_selected() -> None:
    tok = "7xKXtg2CW87d97TXJSDpbD5jBkheTqA83TZRuJosgAsU"
    pool1 = _sol_pool(
        token_addr=tok, pool_addr="9xQeWvG816bUx9EPjHmaT23yvVM2ZWbrrpZb9PusVFin", liq=5000.0
    )
    pool2 = _sol_pool(
        token_addr=tok, pool_addr="8xQeWvG816bUx9EPjHmaT23yvVM2ZWbrrpZb9PusVFin", liq=25000.0
    )

    result = deduplicate_pools([pool1, pool2])
    assert len(result) == 1
    assert result[0].raw_payload["data"]["attributes"]["reserve_in_usd"] == "25000.0"


def test_deduplicate_pools_gecko_dex_agreement() -> None:
    tok = "7xKXtg2CW87d97TXJSDpbD5jBkheTqA83TZRuJosgAsU"
    common_pool_addr = "9xQeWvG816bUx9EPjHmaT23yvVM2ZWbrrpZb9PusVFin"
    p_gecko = _sol_pool(
        token_addr=tok, pool_addr=common_pool_addr, source="geckoterminal", liq=10000.0
    )
    p_dex = _sol_pool(token_addr=tok, pool_addr=common_pool_addr, source="dexscreener", liq=9500.0)

    result = deduplicate_pools([p_gecko, p_dex])
    assert len(result) == 1
    winner = result[0]
    assert winner.source == "geckoterminal"
    assert winner.secondary_payload is not None
    assert winner.secondary_payload == p_dex.raw_payload


def test_deduplicate_pools_gecko_dex_disagreement() -> None:
    tok = "7xKXtg2CW87d97TXJSDpbD5jBkheTqA83TZRuJosgAsU"
    pool_a = "9xQeWvG816bUx9EPjHmaT23yvVM2ZWbrrpZb9PusVFin"
    pool_b = "8xQeWvG816bUx9EPjHmaT23yvVM2ZWbrrpZb9PusVFin"
    p_gecko = _sol_pool(token_addr=tok, pool_addr=pool_a, source="geckoterminal", liq=10000.0)
    p_dex = _sol_pool(token_addr=tok, pool_addr=pool_b, source="dexscreener", liq=15000.0)

    # When pool identities do not agree, retain separate observations
    result = deduplicate_pools([p_gecko, p_dex])
    assert len(result) == 2
    sources = {r.source for r in result}
    assert sources == {"geckoterminal", "dexscreener"}
