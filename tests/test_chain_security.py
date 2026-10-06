from unittest.mock import AsyncMock

import pytest

from config import AppConfig, load_config
from filters.chain_security import ChainSecurityChecker
from models.contracts import CheckResult, Network, Reason, SecurityResult
from models.interfaces import SecurityChecker
from models.schemas import NormalizedToken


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


def test_chain_security_checker_adheres_to_protocol(config: AppConfig) -> None:
    """ChainSecurityChecker is an instance of the frozen SecurityChecker Protocol."""
    checker = ChainSecurityChecker(config=config)
    assert isinstance(checker, SecurityChecker)


@pytest.mark.asyncio
async def test_chain_security_solana_clean_passes(config: AppConfig) -> None:
    """Solana candidate passes with affirmative evidence and populates security fields."""
    mock_solana = AsyncMock()
    mock_holders = AsyncMock()

    mock_solana.check_mint.return_value = CheckResult(
        passed=True,
        metrics={"decimals": 9, "supply": 1000000000, "token_program": "spl_token"},
    )
    mock_holders.check_holders.return_value = CheckResult(
        passed=True,
        metrics={"top1_pct": 3.5, "top10_pct": 35.0, "circulating_supply": 1000000000},
    )

    checker = ChainSecurityChecker(
        config=config,
        solana_checker=mock_solana,
        holders_checker=mock_holders,
    )

    token = make_test_token(Network.solana, "So11111111111111111111111111111111111111112")
    res = await checker.check(token)

    assert isinstance(res, SecurityResult)
    assert res.check.passed is True
    assert res.token is not None
    assert res.token.mint_authority_renounced is True
    assert res.token.freeze_authority_renounced is True
    assert res.token.top_1_holder_percent == 3.5
    assert res.token.top_10_holder_percent == 35.0
    assert res.evidence is not None
    assert "solana_mint" in res.evidence.sources
    assert "holders" in res.evidence.sources


@pytest.mark.asyncio
async def test_chain_security_evm_clean_passes(config: AppConfig) -> None:
    """EVM candidate passes with GoPlus & Honeypot.is evidence and populates security fields."""
    mock_evm = AsyncMock()
    mock_holders = AsyncMock()

    mock_evm.check.return_value = CheckResult(passed=True)
    mock_holders.check_holders.return_value = CheckResult(
        passed=True,
        metrics={"top1_pct": 2.0, "top10_pct": 25.0, "circulating_supply": 1000000},
    )

    checker = ChainSecurityChecker(
        config=config,
        evm_checker=mock_evm,
        holders_checker=mock_holders,
    )

    token = make_test_token(Network.base, "0x1234567890123456789012345678901234567890")
    res = await checker.check(token)

    assert isinstance(res, SecurityResult)
    assert res.check.passed is True
    assert res.token is not None
    assert res.token.is_honeypot is False
    assert res.token.top_1_holder_percent == 2.0
    assert res.token.top_10_holder_percent == 25.0
    assert res.evidence is not None
    assert "evm_security" in res.evidence.sources


@pytest.mark.asyncio
async def test_chain_security_fails_closed_on_rejection(config: AppConfig) -> None:
    """When a required security check fails, candidate rejects per [[S2-SECURITY-COMPLETE]]."""
    mock_evm = AsyncMock()
    mock_holders = AsyncMock()

    mock_evm.check.return_value = CheckResult(
        passed=False,
        reason=Reason.honeypot,
        metrics={"honeypot_is_passed": False},
    )
    mock_holders.check_holders.return_value = CheckResult(passed=True)

    checker = ChainSecurityChecker(
        config=config,
        evm_checker=mock_evm,
        holders_checker=mock_holders,
    )

    token = make_test_token(Network.base, "0x1234567890123456789012345678901234567890")
    res = await checker.check(token)

    assert res.check.passed is False
    assert res.check.reason == Reason.honeypot
    assert res.transient is False


@pytest.mark.asyncio
async def test_chain_security_caching_and_refresh(config: AppConfig) -> None:
    """ChainSecurityChecker caches results within TTL; refresh=True forces fresh check."""
    mock_evm = AsyncMock()
    mock_holders = AsyncMock()

    mock_evm.check.return_value = CheckResult(passed=True)
    mock_holders.check_holders.return_value = CheckResult(
        passed=True, metrics={"top1_pct": 1.0, "top10_pct": 10.0}
    )

    checker = ChainSecurityChecker(
        config=config,
        evm_checker=mock_evm,
        holders_checker=mock_holders,
    )

    token = make_test_token(Network.base, "0x1234567890123456789012345678901234567890")

    # 1. First check queries checker
    res1 = await checker.check(token)
    assert res1.check.passed is True
    assert mock_evm.check.call_count == 1

    # 2. Second check within TTL hits cache
    res2 = await checker.check(token)
    assert res2.check.passed is True
    assert mock_evm.check.call_count == 1

    # 3. Third check with refresh=True queries checker
    res3 = await checker.check(token, refresh=True)
    assert res3.check.passed is True
    assert mock_evm.check.call_count == 2
