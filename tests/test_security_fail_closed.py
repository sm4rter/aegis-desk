import base64
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock

import pytest

from config import load_config
from models.contracts import CheckResult, Network, Reason
from models.schemas import NormalizedToken
from security.checker import DefaultSecurityChecker
from security.evm import EvmSecurityChecker
from security.solana import SolanaSecurityChecker
from security.solana_rpc import SolanaJsonRpc
from utils.http import TransientError

CONTRACT = "0x0e09fabb73bd3ade0a17ecc321fd13a19e81ce82"
MINT = "7xKXtg2CW87d97TXJSDpbD5jBkheTqA83TZRuJosgAsU"
SPL_TOKEN_PROGRAM = "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA"


def _config() -> Any:
    return load_config(
        Path(__file__).resolve().parents[1] / "config.yaml",
        env={"PAPER_TRADING": "true"},
    )


def _token(network: Network, address: str) -> NormalizedToken:
    return NormalizedToken(
        network=network,
        address=address,
        ticker="TEST",
        name="Test",
        pool_address=address,
        dex_id="raydium",
        quote_token_address=address,
        source="geckoterminal",
        created_at_ts=1000,
        age_minutes=60.0,
        liquidity_usd=25000.0,
        market_cap_usd=100000.0,
        volume_24h_usd=50000.0,
        volume_5m_usd=500.0,
        price_usd=1.25,
        price_change_5m=1.0,
        price_change_1h=2.0,
        price_change_24h=3.0,
        buys_5m=20,
        sells_5m=10,
        buys_1h=80,
        sells_1h=40,
        buys_24h=120,
        sells_24h=50,
        tx_count_24h=170,
        buy_sell_imbalance_5m=0.33,
        buy_sell_imbalance_1h=0.33,
        buy_sell_imbalance_24h=0.41,
    )


@pytest.mark.asyncio
async def test_honeypot_error_payload_fails_closed_not_clean() -> None:
    http = AsyncMock()
    http.request_json.return_value = {"code": 429, "message": "rate limited"}
    checker = EvmSecurityChecker(http_client=http, config=_config())

    res = await checker.check_honeypot_is(Network.bsc, CONTRACT)

    assert res.passed is False
    assert res.reason == Reason.data_unavailable
    assert res.transient is True


@pytest.mark.asyncio
async def test_default_checker_without_providers_fails_closed() -> None:
    config = _config()
    token = _token(Network.bsc, CONTRACT)

    no_evm = DefaultSecurityChecker(config=config)
    res_evm = await no_evm.check(token)
    assert res_evm.check.passed is False
    assert res_evm.check.reason == Reason.data_unavailable
    assert res_evm.check.transient is True

    evm_ok = AsyncMock()
    evm_ok.check.return_value = CheckResult(passed=True)
    no_holders = DefaultSecurityChecker(config=config, evm_checker=evm_ok)
    res_holders = await no_holders.check(token)
    assert res_holders.check.passed is False
    assert res_holders.check.reason == Reason.data_unavailable
    assert res_holders.check.metrics == {"provider": "not_configured"}

    sol_token = _token(Network.solana, MINT)
    no_solana = DefaultSecurityChecker(config=config)
    res_sol = await no_solana.check(sol_token)
    assert res_sol.check.passed is False
    assert res_sol.check.reason == Reason.data_unavailable


@pytest.mark.asyncio
async def test_solana_rpc_failure_is_transient_not_pass() -> None:
    rpc = AsyncMock()
    rpc.get_account_info.side_effect = TransientError("rpc down")
    checker = SolanaSecurityChecker(rpc_client=rpc, config=_config())

    res = await checker.check_mint(MINT)

    assert res.passed is False
    assert res.reason == Reason.data_unavailable
    assert res.transient is True


@pytest.mark.asyncio
async def test_solana_rpc_decodes_base64_account_data() -> None:
    http = AsyncMock()
    encoded = base64.b64encode(b"\x01\x02\x03").decode("ascii")
    http.request_json.return_value = {
        "jsonrpc": "2.0",
        "id": 1,
        "result": {"value": {"data": [encoded, "base64"], "owner": SPL_TOKEN_PROGRAM}},
    }
    rpc = SolanaJsonRpc(http, "https://rpc.example.test")

    account = await rpc.get_account_info(MINT)

    assert account == {"data": b"\x01\x02\x03", "owner": SPL_TOKEN_PROGRAM}
    provider, method, url = http.request_json.await_args.args[:3]
    assert (provider, method, url) == ("solana_rpc", "POST", "https://rpc.example.test")
    assert http.request_json.await_args.kwargs["json"]["method"] == "getAccountInfo"


@pytest.mark.asyncio
async def test_solana_rpc_missing_account_and_bad_payloads() -> None:
    http = AsyncMock()
    rpc = SolanaJsonRpc(http, "https://rpc.example.test")

    http.request_json.return_value = {"result": {"value": None}}
    assert await rpc.get_account_info(MINT) is None

    http.request_json.return_value = {"error": {"code": -32600, "message": "bad"}}
    with pytest.raises(ValueError):
        await rpc.get_account_info(MINT)

    http.request_json.return_value = {
        "result": {"value": {"data": ["!!not-base64!!", "base64"], "owner": SPL_TOKEN_PROGRAM}}
    }
    with pytest.raises(ValueError):
        await rpc.get_account_info(MINT)
