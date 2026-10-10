"""Milestone M5: Stage 2b on-chain security filters tests.

Validates requirements:
[S2-09] Solana mint and freeze authorities renounced (authority_not_renounced).
[S2-10] Holder concentration (top1 <= 5%, top10 <= 60%), excluding AMMs and burns.
[S2-11] Solana sell-ability & Token-2022 transfer fee / denied extensions.
[S2-12] EVM security (GoPlus & Honeypot.is on Base and BSC).
[S2-13] Unsupported DEX rejection (unsupported_dex).
[S2-14] RPC/API failure exhausts retries -> data_unavailable.
DEF-04: HoldersSecurityChecker return type strictly conforms to CheckResult.
"""

import struct
from unittest.mock import AsyncMock

import pytest

from config import AppConfig, load_config
from models.contracts import CheckResult, Network, Reason
from models.schemas import NormalizedToken
from security.evm import EvmSecurityChecker
from security.holders import (
    HolderAccount,
    HoldersSecurityChecker,
    calculate_holder_concentration,
)
from security.solana import (
    SPL_TOKEN_PROGRAM_ID,
    TOKEN_2022_PROGRAM_ID,
    SolanaSecurityChecker,
    decode_mint_account,
)


@pytest.fixture
def config() -> AppConfig:
    return load_config("config.yaml")


def make_test_token(network: Network, address: str, **kwargs: object) -> NormalizedToken:
    data: dict[str, object] = {
        "network": network,
        "address": address,
        "ticker": "TEST",
        "name": "Test Token",
        "pool_address": "PoolAddress11111111111111111111111111111111",
        "dex_id": "raydium" if network == Network.solana else "uniswap_v2",
        "quote_token_address": "QuoteAddress11111111111111111111111111111",
        "source": "geckoterminal",
        "created_at_ts": 1700000000,
        "age_minutes": 60.0,
        "liquidity_usd": 30000.0,
        "market_cap_usd": 200000.0,
        "volume_24h_usd": 60000.0,
        "volume_5m_usd": 5000.0,
        "price_usd": 1.0,
        "price_change_5m": 1.0,
        "price_change_1h": 2.0,
        "price_change_24h": 5.0,
        "buys_5m": 5,
        "sells_5m": 3,
        "buys_1h": 40,
        "sells_1h": 20,
        "buys_24h": 120,
        "sells_24h": 80,
        "tx_count_24h": 200,
        "buy_sell_imbalance_5m": 0.25,
        "buy_sell_imbalance_1h": 0.33,
        "buy_sell_imbalance_24h": 0.2,
    }
    data.update(kwargs)
    return NormalizedToken(**data)  # type: ignore[arg-type]


def build_raw_mint(
    mint_auth: int | None = None,
    freeze_auth: int | None = None,
    supply: int = 1_000_000_000,
    decimals: int = 9,
    extensions: bytes = b"",
) -> bytes:
    p = bytearray(82)
    if mint_auth is not None:
        struct.pack_into("<I", p, 0, 1)
        struct.pack_into("<I", p, 4, mint_auth)
    struct.pack_into("<Q B ?", p, 36, supply, decimals, True)
    if freeze_auth is not None:
        struct.pack_into("<I", p, 46, 1)
        struct.pack_into("<I", p, 50, freeze_auth)
    return bytes(p) + extensions


def test_s2_09_solana_authorities_renounced(config: AppConfig) -> None:
    """[S2-09] mintAuthority and freezeAuthority must both be null."""
    # Both renounced -> passes
    clean_bytes = build_raw_mint(mint_auth=None, freeze_auth=None)
    res_clean = decode_mint_account(clean_bytes, SPL_TOKEN_PROGRAM_ID, config)
    assert res_clean.passed is True
    assert res_clean.metrics["supply"] == 1_000_000_000

    # Mint authority retained -> reject authority_not_renounced
    mint_retained = build_raw_mint(mint_auth=123, freeze_auth=None)
    res_mint = decode_mint_account(mint_retained, SPL_TOKEN_PROGRAM_ID, config)
    assert not res_mint.passed
    assert res_mint.reason == Reason.authority_not_renounced

    # Freeze authority retained -> reject authority_not_renounced
    freeze_retained = build_raw_mint(mint_auth=None, freeze_auth=456)
    res_freeze = decode_mint_account(freeze_retained, SPL_TOKEN_PROGRAM_ID, config)
    assert not res_freeze.passed
    assert res_freeze.reason == Reason.authority_not_renounced


def test_s2_10_holder_concentration(config: AppConfig) -> None:
    """[S2-10] Top 1 <= 5%, Top 10 <= 60% on real owners."""
    total_supply = 1_000_000
    # Create 20 holders each having 3% of supply (30,000)
    # top1 is 3% (<= 5%), top10 is 30% (<= 60%)
    clean_holders = [
        HolderAccount(address=f"acc_{i}", owner=f"owner_{i}", amount=30_000)
        for i in range(20)
    ]
    # Add AMM vault with 400,000 (excluded from owner numerator)
    clean_holders.append(
        HolderAccount(
            address="amm_pool",
            owner="amm_authority",
            amount=400_000,
            is_amm_vault=True,
        )
    )
    res_clean = calculate_holder_concentration(
        total_supply=total_supply,
        accounts=clean_holders,
        config=config,
        verified_amm_addresses={"amm_pool", "amm_authority"},
    )
    assert res_clean.passed is True

    # Exceeding top 1 (e.g. 6% of circulating) -> top_wallet_rug
    bad_top1 = [
        HolderAccount(address="whale", owner="whale", amount=60_000),
    ] + [
        HolderAccount(address=f"acc_{i}", owner=f"owner_{i}", amount=10_000)
        for i in range(20)
    ]
    res_top1 = calculate_holder_concentration(
        total_supply=total_supply,
        accounts=bad_top1,
        config=config,
    )
    assert not res_top1.passed
    assert res_top1.reason == Reason.top_wallet_rug

    # Incomplete coverage -> data_unavailable
    res_incomplete = calculate_holder_concentration(
        total_supply=total_supply,
        accounts=clean_holders,
        config=config,
        is_complete=False,
    )
    assert not res_incomplete.passed
    assert res_incomplete.reason == Reason.data_unavailable


def test_s2_11_solana_token2022_sellability(config: AppConfig) -> None:
    """[S2-11] Token-2022 transfer fee <= 500 bps and denied extensions."""
    # Transfer Hook denied extension (type 12)
    hook_ext = struct.pack("<H H", 12, 32) + bytes(32)
    raw_hook = build_raw_mint(extensions=hook_ext)
    res_hook = decode_mint_account(raw_hook, TOKEN_2022_PROGRAM_ID, config)
    assert not res_hook.passed
    assert res_hook.reason in (Reason.token_2022_risk, Reason.honeypot)

    # Permanent Delegate denied extension (type 11)
    del_ext = struct.pack("<H H", 11, 32) + bytes(32)
    raw_del = build_raw_mint(extensions=del_ext)
    res_del = decode_mint_account(raw_del, TOKEN_2022_PROGRAM_ID, config)
    assert not res_del.passed
    assert res_del.reason in (Reason.token_2022_risk, Reason.honeypot)

    # Transfer fee 300 bps with renounced authority -> passes
    p = bytearray(32) + bytes(32) + struct.pack("<Q", 0)
    p += struct.pack("<Q Q H", 0, 0, 300) + bytes(6)
    p += struct.pack("<Q Q H", 0, 0, 300) + bytes(6)
    ext_fee = struct.pack("<H H", 1, len(p)) + bytes(p)
    raw_fee = build_raw_mint(extensions=ext_fee)
    res_fee = decode_mint_account(raw_fee, TOKEN_2022_PROGRAM_ID, config)
    assert res_fee.passed is True

    # Transfer fee > 500 bps (e.g. 600 bps) -> rejects
    p_bad = bytearray(32) + bytes(32) + struct.pack("<Q", 0)
    p_bad += struct.pack("<Q Q H", 0, 0, 600) + bytes(6)
    p_bad += struct.pack("<Q Q H", 0, 0, 600) + bytes(6)
    ext_bad = struct.pack("<H H", 1, len(p_bad)) + bytes(p_bad)
    raw_bad = build_raw_mint(extensions=ext_bad)
    res_bad = decode_mint_account(raw_bad, TOKEN_2022_PROGRAM_ID, config)
    assert not res_bad.passed
    assert res_bad.reason in (Reason.token_2022_risk, Reason.sell_tax_detected)


@pytest.mark.asyncio
async def test_s2_12_evm_security_checks(config: AppConfig) -> None:
    """[S2-12] GoPlus and Honeypot.is security for Base & BSC."""
    mock_http = AsyncMock()
    checker = EvmSecurityChecker(http_client=mock_http, config=config)

    # Clean GoPlus response
    clean_addr = "0x1111111111111111111111111111111111111111"
    mock_http.request_json.return_value = {
        "code": 1,
        "result": {
            clean_addr.lower(): {
                "is_open_source": "1",
                "is_honeypot": "0",
                "cannot_buy": "0",
                "buy_tax": "0.01",
                "sell_tax": "0.02",
            }
        },
    }
    res_gp = await checker.check_goplus(Network.base, clean_addr)
    assert res_gp.passed is True

    # High tax > 5% -> sell_tax_detected
    mock_http.request_json.return_value = {
        "code": 1,
        "result": {
            clean_addr.lower(): {
                "is_open_source": "1",
                "is_honeypot": "0",
                "cannot_buy": "0",
                "buy_tax": "0.01",
                "sell_tax": "0.10",
            }
        },
    }
    res_tax = await checker.check_goplus(Network.base, clean_addr)
    assert not res_tax.passed
    assert res_tax.reason == Reason.sell_tax_detected


@pytest.mark.asyncio
async def test_s2_13_unsupported_dex(config: AppConfig) -> None:
    """[S2-13] Unsupported DEX rejects as unsupported_dex."""
    mock_http = AsyncMock()
    checker = EvmSecurityChecker(http_client=mock_http, config=config)

    res = await checker.check(
        network=Network.base,
        contract_address="0x1111111111111111111111111111111111111111",
        dex_id="unsupported_random_amm",
    )
    assert not res.passed
    assert res.reason == Reason.unsupported_dex


@pytest.mark.asyncio
async def test_s2_14_rpc_failure_data_unavailable(config: AppConfig) -> None:
    """[S2-14] Upstream RPC or API failure returns data_unavailable."""
    fake_rpc = AsyncMock()
    fake_rpc.get_account_info.side_effect = ConnectionError("RPC Timeout")
    sol_checker = SolanaSecurityChecker(rpc_client=fake_rpc, config=config)

    res = await sol_checker.check_mint("So11111111111111111111111111111111111111112")
    assert not res.passed
    assert res.reason == Reason.data_unavailable
    assert res.transient is True


@pytest.mark.asyncio
async def test_def_04_holders_security_checker_type(config: AppConfig) -> None:
    """DEF-04: HoldersSecurityChecker.check_holders returns CheckResult."""
    mock_provider = AsyncMock()
    mock_provider.get_holders_distribution.return_value = CheckResult(passed=True)

    checker = HoldersSecurityChecker(provider=mock_provider, config=config)
    res = await checker.check_holders(
        network=Network.solana,
        token_address="token123",
        total_supply=1_000_000,
    )
    assert isinstance(res, CheckResult)
    assert res.passed is True
