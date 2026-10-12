from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pytest

from config import AppConfig, load_config
from ingestion.clients import GeckoTerminalClient
from ingestion.paper_scanner import PaperScanner, load_paper_config
from models.contracts import Network
from utils.clock import FakeClock

NOW = 1_791_414_000
TOKEN_A = "7xKXtg2CW87d97TXJSDpbD5jBkheTqA83TZRuJosgAsU"
TOKEN_B = "So11111111111111111111111111111111111111112"
POOL_A = "9xQeWvG816bUx9EPjHmaT23yvVM2ZWbrrpZb9PusVFin"
POOL_B = "8xQeWvG816bUx9EPjHmaT23yvVM2ZWbrrpZb9PusVFin"
QUOTE = "So11111111111111111111111111111111111111112"


def _pool_payload(
    token_address: str,
    pool_address: str,
    *,
    liquidity_usd: int = 25_000,
    volume_24h_usd: int = 50_000,
) -> dict[str, Any]:
    created_at = (
        datetime.fromtimestamp(NOW - 3600, tz=timezone.utc).isoformat().replace("+00:00", "Z")
    )
    return {
        "id": f"solana_{pool_address}",
        "type": "pool",
        "attributes": {
            "address": pool_address,
            "name": "TEST/SOL",
            "pool_created_at": created_at,
            "base_token_price_usd": "1.25",
            "reserve_in_usd": str(liquidity_usd),
            "market_cap_usd": "100000",
            "fdv_usd": "100000",
            "volume_usd": {"m5": "500", "h24": str(volume_24h_usd)},
            "price_change_percentage": {"m5": "1.0", "h1": "2.0", "h24": "3.0"},
            "transactions": {
                "m5": {"buys": 20, "sells": 10},
                "h1": {"buys": 80, "sells": 40},
                "h24": {"buys": 120, "sells": 50},
            },
        },
        "relationships": {
            "base_token": {"data": {"id": f"solana_{token_address}"}},
            "quote_token": {"data": {"id": f"solana_{QUOTE}"}},
            "dex": {"data": {"id": "raydium"}},
        },
    }


class FakePoolSource:
    def __init__(self, pages: dict[int, list[dict[str, Any]]]) -> None:
        self.pages = pages
        self.calls: list[tuple[Network, int]] = []

    async def get_pools(self, network: Network, page: int = 1) -> list[dict[str, Any]]:
        self.calls.append((network, page))
        return self.pages.get(page, [])


def _solana_config() -> AppConfig:
    config = load_config(
        Path(__file__).resolve().parents[1] / "config.yaml",
        env={"PAPER_TRADING": "true"},
    )
    return config.model_copy(
        update={
            "runtime": config.runtime.model_copy(update={"networks": ["solana"]}),
            "ingestion": config.ingestion.model_copy(update={"new_pools_pages": {"solana": 2}}),
        }
    )


def test_load_paper_config_ignores_process_credentials(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PAPER_TRADING", "false")
    monkeypatch.setenv("WALLET_PRIVATE_KEY", "must-not-load")
    monkeypatch.setenv("OPENAI_API_KEY", "must-not-load")

    config = load_paper_config()

    assert config.mode.paper_trading is True
    assert config.execution.solana.wallet_private_key == ""
    assert config.execution.evm.wallet_private_key == ""
    assert config.llm.api_key == ""


@pytest.mark.asyncio
async def test_paper_scanner_normalizes_filters_and_deduplicates() -> None:
    source = FakePoolSource(
        {
            1: [
                _pool_payload(TOKEN_A, POOL_A, liquidity_usd=25_000),
                _pool_payload(TOKEN_A, POOL_B, liquidity_usd=35_000),
            ],
            2: [
                _pool_payload(
                    TOKEN_B,
                    "6M6Gg2wU1K7kTgMZy5MCnKp4Y9x2kFJfS5fT5v5D5T2a",
                    liquidity_usd=5_000,
                )
            ],
        }
    )
    scanner = PaperScanner(
        _solana_config(),
        source,
        clock=FakeClock(initial_time=NOW),
    )

    report = await scanner.scan_once()

    assert source.calls == [(Network.solana, 1), (Network.solana, 2)]
    assert report.fetched_pool_count == 3
    assert report.normalized_pool_count == 3
    assert report.market_filter_pass_count == 2
    assert len(report.candidates) == 1
    assert report.candidates[0].address == TOKEN_A
    assert report.candidates[0].pool_address == POOL_B
    assert report.candidates[0].liquidity_usd == 35_000
    assert report.rejected_counts == {"low_liquidity": 1}
    assert report.provider_failure_count == 0


@pytest.mark.asyncio
async def test_geckoterminal_response_shape_is_validated() -> None:
    class BadHttpClient:
        async def request_json(self, provider: str, method: str, url: str, **kwargs: Any) -> Any:
            return {"data": {"id": "not-a-list"}}

    client = GeckoTerminalClient(BadHttpClient())
    with pytest.raises(ValueError, match="data list"):
        await client.get_pools(Network.solana)
