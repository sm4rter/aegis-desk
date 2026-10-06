from unittest.mock import AsyncMock

import pytest

from config import AppConfig, load_config
from models.contracts import CheckResult, Network, Reason
from models.interfaces import SecurityChecker
from models.schemas import NormalizedToken
from security.checker import DefaultSecurityChecker
from security.fakes import FakeSecurityChecker


@pytest.fixture
def config() -> AppConfig:
    return load_config("config.yaml")


def make_token(network: Network, address: str) -> NormalizedToken:
    return NormalizedToken(
        network=network,
        address=address,
        ticker="TOK",
        name="Token",
        pool_address="Pool123",
        dex_id="raydium" if network == Network.solana else "pancakeswap_v2",
        quote_token_address="Quote123",
        source="geckoterminal",
        created_at_ts=1700000000,
        age_minutes=60.0,
        liquidity_usd=50000.0,
        market_cap_usd=500000.0,
        volume_24h_usd=100000.0,
        volume_5m_usd=5000.0,
        price_usd=1.0,
        price_change_5m=1.0,
        price_change_1h=2.0,
        buys_5m=10,
        sells_5m=5,
        buys_1h=50,
        sells_1h=25,
        buys_24h=500,
        sells_24h=250,
        tx_count_24h=750,
        buy_sell_imbalance_5m=0.33,
        buy_sell_imbalance_1h=0.33,
        buy_sell_imbalance_24h=0.33,
    )


@pytest.mark.asyncio
async def test_security_complete_solana_passes_S2_SECURITY_COMPLETE(config: AppConfig) -> None:
    """[[S2-SECURITY-COMPLETE]] Solana token passes when both mint and holders complete
    affirmatively."""
    mock_evm = AsyncMock()
    mock_solana = AsyncMock()
    mock_solana.check_mint.return_value = CheckResult(
        passed=True, metrics={"supply": 1000000, "token_program": "spl_token"}
    )
    mock_holders = AsyncMock()
    mock_holders.check_holders.return_value = CheckResult(
        passed=True, metrics={"top1_pct": 3.0, "top10_pct": 30.0}
    )

    checker = DefaultSecurityChecker(
        config=config,
        evm_checker=mock_evm,
        solana_checker=mock_solana,
        holders_checker=mock_holders,
    )
    assert isinstance(checker, SecurityChecker)

    token = make_token(Network.solana, "So11111111111111111111111111111111111111112")
    res = await checker.check(token)

    assert res.check.passed is True
    assert res.transient is False
    assert res.evidence is not None
    assert "solana_rpc" in res.evidence.sources
    assert "holders" in res.evidence.sources



@pytest.mark.asyncio
async def test_security_complete_evm_passes_S2_SECURITY_COMPLETE(config: AppConfig) -> None:
    """[[S2-SECURITY-COMPLETE]] EVM token passes when both EVM security and holders
    complete affirmatively."""
    mock_evm = AsyncMock()
    mock_evm.check.return_value = CheckResult(
        passed=True, metrics={"goplus_passed": True, "honeypot_is_passed": True}
    )
    mock_solana = AsyncMock()
    mock_holders = AsyncMock()
    mock_holders.check_holders.return_value = CheckResult(
        passed=True, metrics={"top1_pct": 3.0, "top10_pct": 30.0}
    )

    checker = DefaultSecurityChecker(
        config=config,
        evm_checker=mock_evm,
        solana_checker=mock_solana,
        holders_checker=mock_holders,
    )

    token = make_token(Network.bsc, "0x0e09fabb73bd3ade0a17ecc321fd13a19e81ce82")
    res = await checker.check(token)

    assert res.check.passed is True
    assert res.evidence is not None
    assert "goplus" in res.evidence.sources
    assert "honeypot_is" in res.evidence.sources



@pytest.mark.asyncio
async def test_security_complete_fails_closed_on_failure_S2_SECURITY_COMPLETE(
    config: AppConfig,
) -> None:
    """[[S2-SECURITY-COMPLETE]] Any failing check causes SecurityResult to fail closed
    and preserve evidence."""
    mock_evm = AsyncMock()
    mock_evm.check.return_value = CheckResult(passed=False, reason=Reason.honeypot)
    mock_solana = AsyncMock()
    mock_holders = AsyncMock()

    checker = DefaultSecurityChecker(
        config=config,
        evm_checker=mock_evm,
        solana_checker=mock_solana,
        holders_checker=mock_holders,
    )

    token = make_token(Network.bsc, "0x0e09fabb73bd3ade0a17ecc321fd13a19e81ce82")
    res = await checker.check(token)

    assert res.check.passed is False
    assert res.check.reason == Reason.honeypot
    assert res.evidence is not None


@pytest.mark.asyncio
async def test_fake_security_checker_protocol_and_configurable() -> None:
    """FakeSecurityChecker satisfies SecurityChecker protocol and can be configured for
    passing/rejection."""
    fake = FakeSecurityChecker(should_pass=True)
    assert isinstance(fake, SecurityChecker)

    token = make_token(Network.solana, "So11111111111111111111111111111111111111112")
    res_pass = await fake.check(token)
    assert res_pass.check.passed is True

    fake_fail = FakeSecurityChecker(should_pass=False, reject_reason=Reason.top_wallet_rug)
    res_fail = await fake_fail.check(token)
    assert res_fail.check.passed is False
    assert res_fail.check.reason == Reason.top_wallet_rug
