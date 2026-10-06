import pytest

from config import AppConfig, load_config
from models.contracts import CheckResult, Network, Reason
from security.holders import (
    HolderAccount,
    HoldersSecurityChecker,
    calculate_holder_concentration,
)


@pytest.fixture
def config() -> AppConfig:
    return load_config("config.yaml")


def test_holders_distribution_clean_passes_S2_HOLDERS(config: AppConfig) -> None:
    """[[S2-HOLDERS]] Fair distribution strictly below
    top1_max_pct (5.0%) and top10_max_pct (60.0%) passes.
    """
    # Total supply: 1,000,000
    # 20 holders, each owning 40,000 (4%) -> top1 is 4.0% < 5.0%, top10 is 40.0% < 60.0%
    total_supply = 1_000_000
    accounts = [
        HolderAccount(address=f"acc_{i}", owner=f"owner_{i}", amount=40_000)
        for i in range(25)
    ]
    res = calculate_holder_concentration(
        total_supply=total_supply,
        accounts=accounts,
        config=config,
    )
    assert res.passed is True
    assert res.reason is None
    assert res.metrics["top1_pct"] == 4.0
    assert res.metrics["top10_pct"] == 40.0


def test_holders_top1_rug_boundary_and_rejection_S2_HOLDERS(config: AppConfig) -> None:
    """[[S2-HOLDERS]] Top 1 owner strictly < top1_max_pct (5.0%).
    Equality rejects as top_wallet_rug.
    """
    total_supply = 1_000_000

    # 1. Exact equality (50,000 / 1,000,000 = 5.0%) -> REJECTS
    accounts_exact = [
        HolderAccount(address="acc_0", owner="owner_top", amount=50_000),
        HolderAccount(address="acc_1", owner="owner_rest", amount=950_000),
    ]
    res_exact = calculate_holder_concentration(
        total_supply=total_supply, accounts=accounts_exact, config=config
    )
    assert res_exact.passed is False
    assert res_exact.reason == Reason.top_wallet_rug

    # 2. Strictly below (49,999 / 1,000,000 = 4.9999%) and top 10 below -> passes
    accounts_below = [
        HolderAccount(address="acc_0", owner="owner_top", amount=49_999),
    ] + [
        HolderAccount(address=f"acc_{i}", owner=f"owner_{i}", amount=45_000)
        for i in range(1, 22)
    ]
    res_below = calculate_holder_concentration(
        total_supply=total_supply, accounts=accounts_below, config=config
    )
    assert res_below.passed is True


def test_holders_wallet_splitting_aggregated_by_owner_S2_HOLDERS(config: AppConfig) -> None:
    """[[S2-HOLDERS]] Accounts owned by same address are aggregated;
    split balances cannot bypass check.
    """
    total_supply = 1_000_000
    # Malicious deployer splits 100,000 (10%) across 10 token accounts, each having 10,000 (1%)
    # Under getTokenLargestAccounts, each account is only 1%, but owner has 10% > 5% max
    accounts = [
        HolderAccount(address=f"split_acc_{i}", owner="deployer_wallet", amount=10_000)
        for i in range(10)
    ] + [
        HolderAccount(address=f"other_acc_{i}", owner=f"other_{i}", amount=30_000)
        for i in range(30)
    ]

    res = calculate_holder_concentration(
        total_supply=total_supply, accounts=accounts, config=config
    )
    assert res.passed is False
    assert res.reason == Reason.top_wallet_rug
    assert res.metrics["top1_pct"] == 10.0


def test_holders_amm_and_burn_exclusion_S2_HOLDERS(config: AppConfig) -> None:
    """[[S2-HOLDERS]] Burn is excluded from circulating denominator;
    AMM is excluded from holder numerators.
    """
    total_supply = 1_000_000
    amm_vault = "amm_pool_vault"
    burned_acc = "11111111111111111111111111111111"

    # Burned: 200,000 -> Circulating supply is 800,000
    # AMM vault: 400,000 -> Excluded from holder numerators, but in circulating supply
    # Top holder: 30,000 -> 30,000 / 800,000 = 3.75% < 5.0%
    accounts = [
        HolderAccount(address="burn_acc", owner=burned_acc, amount=200_000),
        HolderAccount(address=amm_vault, owner="amm_authority", amount=400_000, is_amm_vault=True),
        HolderAccount(address="user_top", owner="user_top_owner", amount=30_000),
    ] + [
        HolderAccount(address=f"acc_{i}", owner=f"user_{i}", amount=18_500)
        for i in range(20)
    ]

    res = calculate_holder_concentration(
        total_supply=total_supply,
        accounts=accounts,
        config=config,
        verified_amm_addresses={amm_vault},
    )
    assert res.passed is True
    assert res.metrics["circulating_supply"] == 800_000
    assert pytest.approx(res.metrics["top1_pct"], 0.01) == 3.75


def test_holders_coverage_incomplete_transient_data_unavailable_S2_HOLDERS_COVERAGE(
    config: AppConfig,
) -> None:
    """[[S2-HOLDERS-COVERAGE]] Incomplete holder distribution returns transient data_unavailable."""
    res = calculate_holder_concentration(
        total_supply=1_000_000,
        accounts=[],
        config=config,
        is_complete=False,
    )
    assert res.passed is False
    assert res.reason == Reason.data_unavailable
    assert res.transient is True


@pytest.mark.asyncio
async def test_holders_cache_ttl_and_refresh_S2_HOLDERS_COVERAGE(config: AppConfig) -> None:
    """[[S2-HOLDERS-COVERAGE]] Cache verified results up to holders.cache_seconds."""
    from unittest.mock import AsyncMock

    mock_provider = AsyncMock()
    mock_provider.get_holders_distribution.return_value = CheckResult(
        passed=True, metrics={"top1_pct": 2.0}
    )

    checker = HoldersSecurityChecker(provider=mock_provider, config=config)

    # 1. First call queries provider
    res1 = await checker.check_holders(
        network=Network.solana, token_address="TokenA", total_supply=1_000_000
    )
    assert res1.passed is True
    assert mock_provider.get_holders_distribution.call_count == 1

    # 2. Second call within TTL hits cache
    res2 = await checker.check_holders(
        network=Network.solana, token_address="TokenA", total_supply=1_000_000
    )
    assert res2.passed is True
    assert mock_provider.get_holders_distribution.call_count == 1

    # 3. Refresh=True bypasses cache
    res3 = await checker.check_holders(
        network=Network.solana, token_address="TokenA", total_supply=1_000_000, refresh=True
    )
    assert res3.passed is True
    assert mock_provider.get_holders_distribution.call_count == 2

