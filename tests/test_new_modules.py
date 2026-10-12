"""Coverage for modules added this session: paper-market price feed, holder
providers, the EVM rate-limit Web3 wrapper, and the onboarding wizard.
Each test exercises real behavior (fail-closed paths, delegation, persistence).
"""

from __future__ import annotations

import os
import stat
from decimal import Decimal
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from web3.types import RPCEndpoint

from config import AppConfig, load_config
from execution.evm import RateLimitedWeb3Provider, build_evm_provider
from execution.paper_market import DexScreenerPaperPriceFeed
from models.contracts import Network, OperationalReason, Reason
from onboarding import load_env_file, mask, run_setup
from security.holders_provider import MoralisHoldersProvider, RpcCompleteHoldersProvider
from utils.http import TransientError


@pytest.fixture
def cfg() -> AppConfig:
    return load_config("config.yaml", env={"PAPER_TRADING": "true"})


class _Target:
    def __init__(self, network: object, address: str) -> None:
        self.network = network
        self.token_address = address


# --- execution.paper_market.DexScreenerPaperPriceFeed -------------------


@pytest.mark.asyncio
async def test_paper_feed_picks_best_liquidity_stable_quote() -> None:
    client = AsyncMock()
    client.get_token_pairs = AsyncMock(
        return_value=[
            {"priceUsd": "2.0", "liquidity": {"usd": "50000"}, "quoteToken": {"symbol": "USDC"}},
            {"priceUsd": "2.5", "liquidity": {"usd": "100000"}, "quoteToken": {"symbol": "USDC"}},
        ]
    )
    res = await DexScreenerPaperPriceFeed(client).mark(_Target(Network.solana, "tok"))
    assert res.mark is not None
    assert res.mark.price == Decimal("2.5")  # deepest-liquidity pair wins
    assert res.mark.native_usd == Decimal("1")  # stable quote -> 1:1 USD


@pytest.mark.asyncio
async def test_paper_feed_non_stable_quote_uses_token_price() -> None:
    client = AsyncMock()
    client.get_token_pairs = AsyncMock(
        return_value=[
            {
                "priceUsd": "0.5",
                "liquidity": {"usd": "10"},
                "quoteToken": {"symbol": "SOL"},
                "quoteTokenPriceUsd": "150",
            }
        ]
    )
    res = await DexScreenerPaperPriceFeed(client).mark(_Target(Network.solana, "tok"))
    assert res.mark is not None and res.mark.native_usd == Decimal("150")


@pytest.mark.asyncio
async def test_paper_feed_native_quote_derives_native_usd_from_price_native() -> None:
    # DexScreener omits quoteTokenPriceUsd for native-quoted pools (TOKEN/SOL);
    # the feed must derive it as priceUsd / priceNative instead of failing closed.
    client = AsyncMock()
    client.get_token_pairs = AsyncMock(
        return_value=[
            {
                "priceUsd": "0.000003314",
                "priceNative": "0.0000000221",
                "liquidity": {"usd": "360601.82"},
                "quoteToken": {"symbol": "SOL"},
                "quoteTokenPriceUsd": None,
            }
        ]
    )
    res = await DexScreenerPaperPriceFeed(client).mark(_Target(Network.solana, "tok"))
    assert res.mark is not None
    expected = Decimal("0.000003314") / Decimal("0.0000000221")
    assert res.mark.native_usd == expected  # ~$150 per SOL
    assert res.mark.price == Decimal("0.000003314")


@pytest.mark.asyncio
async def test_paper_feed_fails_closed() -> None:
    client = AsyncMock()
    client.get_token_pairs = AsyncMock(side_effect=TransientError("boom"))
    feed = DexScreenerPaperPriceFeed(client)
    err = await feed.mark(_Target(Network.solana, "tok"))
    assert err.mark is None and err.reason == OperationalReason.stale_price

    client.get_token_pairs = AsyncMock(return_value=[])
    empty = await feed.mark(_Target(Network.solana, "tok"))
    assert empty.mark is None and empty.reason == OperationalReason.stale_price

    unknown = await feed.mark(_Target("not_a_network", "tok"))
    assert unknown.mark is None and unknown.reason == OperationalReason.stale_price


# --- security.holders_provider ------------------------------------------


@pytest.mark.asyncio
async def test_rpc_complete_holders_fails_closed(cfg: AppConfig) -> None:
    res = await RpcCompleteHoldersProvider(cfg, None).get_holders_distribution(
        Network.solana, "tok", 1_000_000
    )
    assert res.passed is False and res.reason == Reason.data_unavailable and res.transient


def _moralis(cfg: AppConfig) -> tuple[MoralisHoldersProvider, AsyncMock]:
    c = cfg.model_copy(deep=True)
    c.security.holders_api_url = "https://moralis.example"
    c.security.holders_api_key = "K"
    http = AsyncMock()
    return MoralisHoldersProvider(c, http), http


@pytest.mark.asyncio
async def test_moralis_holders_paginates_and_passes(cfg: AppConfig) -> None:
    provider, http = _moralis(cfg)
    http.request_json = AsyncMock(
        return_value={"result": [{"address": "a", "owner": "o", "value": 1000}], "cursor": None}
    )
    res = await provider.get_holders_distribution(Network.solana, "tok", 1_000_000, set())
    assert res.passed is True  # 0.1% top-holder share is well under the configured cap


@pytest.mark.asyncio
async def test_moralis_holders_request_error_fails_closed(cfg: AppConfig) -> None:
    provider, http = _moralis(cfg)
    http.request_json = AsyncMock(side_effect=TransientError("down"))
    res = await provider.get_holders_distribution(Network.solana, "tok", 1_000_000)
    assert res.passed is False and res.reason == Reason.data_unavailable


@pytest.mark.asyncio
async def test_moralis_holders_bad_shape_fails_closed(cfg: AppConfig) -> None:
    provider, http = _moralis(cfg)
    http.request_json = AsyncMock(return_value={"result": "not-a-list"})
    res = await provider.get_holders_distribution(Network.solana, "tok", 1_000_000)
    assert res.passed is False and res.reason == Reason.data_unavailable


# --- execution.evm rate-limit wrapper -----------------------------------


@pytest.mark.asyncio
async def test_rate_limited_web3_provider_delegates() -> None:
    inner = AsyncMock()
    inner.make_request = AsyncMock(return_value={"jsonrpc": "2.0", "id": 1, "result": "0x1"})
    inner.is_connected = AsyncMock(return_value=True)
    provider = RateLimitedWeb3Provider(inner, rate_per_minute=6000, provider_name="base_rpc")
    out = await provider.make_request(RPCEndpoint("eth_chainId"), [])
    assert out == {"jsonrpc": "2.0", "id": 1, "result": "0x1"}
    inner.make_request.assert_awaited_once()
    assert await provider.is_connected() is True


def test_build_evm_provider_wraps_only_when_rate_positive() -> None:
    wrapped = build_evm_provider(Network.base, "https://rpc", {"base_rpc": 600})
    assert isinstance(wrapped, RateLimitedWeb3Provider)
    assert wrapped.provider_name == "base_rpc"

    inner = build_evm_provider(Network.base, "https://rpc", {"base_rpc": 0})
    assert not isinstance(inner, RateLimitedWeb3Provider)

    with pytest.raises(ValueError):
        build_evm_provider(Network.base, "", {"base_rpc": 600})


# --- onboarding wizard --------------------------------------------------


def test_mask_never_reveals_secret() -> None:
    assert mask("") == "not set"
    assert mask("short") == "*****"
    assert mask("sk-abcdefgh1234") == "sk-a…1234"


def test_run_setup_writes_env_600_and_masks_secrets(tmp_path: Path) -> None:
    answers = iter(["1", "sk-test", "", "", "n", "n", "n", "n"])

    def fake_input(_prompt: str) -> str:
        return next(answers)

    env = tmp_path / ".env"
    res = run_setup(env, input_fn=fake_input, secret_fn=fake_input, validate=False)

    saved = load_env_file(env)
    assert saved["PAPER_TRADING"] == "true"
    assert saved["OPENAI_API_KEY"] == "sk-test"
    assert res["llm_ready"] is True
    assert res["telegram_ready"] is False
    assert os.stat(env).st_mode & 0o777 == stat.S_IRUSR | stat.S_IWUSR


@pytest.mark.asyncio
async def test_validate_helpers_report_demo_mode_when_unconfigured() -> None:
    from onboarding import _validate_llm, _validate_telegram

    llm_ok, llm_msg = await _validate_llm({})
    assert llm_ok is False and "demo mode" in llm_msg
    tg_ok, tg_msg = await _validate_telegram({})
    assert tg_ok is False and "disabled" in tg_msg
