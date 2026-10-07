from unittest.mock import AsyncMock, patch

import pytest

from config import AppConfig, load_config
from models.contracts import CheckResult, Network, SocialProfile, SocialResult
from models.schemas import NormalizedToken
from social.cocoon import Cocoon
from social.providers import NullSocialProvider


@pytest.fixture
def base_token() -> NormalizedToken:
    return NormalizedToken(
        network=Network.solana,
        address="So11111111111111111111111111111111111111112",
        ticker="TEST",
        name="TestToken",
        pool_address="Pool111111111111111111111111111111111111111",
        dex_id="raydium",
        quote_token_address="So11111111111111111111111111111111111111112",
        source="dexscreener",
        created_at_ts=1700000000,
        age_minutes=60.0,
        liquidity_usd=50000.0,
        market_cap_usd=100000.0,
        volume_24h_usd=20000.0,
        volume_5m_usd=1000.0,
        price_usd=1.0,
        price_change_5m=0.5,
        price_change_1h=1.2,
        buys_5m=10,
        sells_5m=5,
        buys_1h=50,
        sells_1h=20,
        buys_24h=200,
        sells_24h=100,
        tx_count_24h=300,
        buy_sell_imbalance_5m=0.33,
        buy_sell_imbalance_1h=0.42,
        buy_sell_imbalance_24h=0.33,
        social_handle=None,
    )


@pytest.fixture
def app_config() -> AppConfig:
    return load_config("config.yaml")


@pytest.mark.asyncio
async def test_missing_social_does_not_reject_token(
    app_config: AppConfig, base_token: NormalizedToken
) -> None:
    cocoon = Cocoon(config=app_config.social)
    result = await cocoon.inspect(base_token)

    assert result.check.passed
    assert not result.verified
    assert result.profile is None
    assert not result.transient


@pytest.mark.asyncio
async def test_invalid_hostile_handle_falls_back_to_unverified(
    app_config: AppConfig, base_token: NormalizedToken
) -> None:
    token_hostile = base_token.model_copy(
        update={"social_handle": "javascript:alert(1)"}
    )
    cocoon = Cocoon(config=app_config.social)
    result = await cocoon.inspect(token_hostile)

    assert result.check.passed
    assert not result.verified
    assert result.profile is None
    assert not result.transient


@pytest.mark.asyncio
async def test_reported_handle_with_null_provider_remains_unverified(
    app_config: AppConfig, base_token: NormalizedToken
) -> None:
    token_with_handle = base_token.model_copy(
        update={"social_handle": "legit_handle"}
    )
    cocoon = Cocoon(config=app_config.social, provider=NullSocialProvider())
    result = await cocoon.inspect(token_with_handle)

    assert result.check.passed
    assert not result.verified
    assert result.profile is None
    assert not result.transient


@pytest.mark.asyncio
async def test_cache_ttl_expiry(
    app_config: AppConfig, base_token: NormalizedToken
) -> None:
    token_with_handle = base_token.model_copy(
        update={"social_handle": "cached_handle"}
    )
    mock_provider = AsyncMock()
    verified_result = SocialResult(
        check=CheckResult(passed=True),
        profile=SocialProfile(
            handle="cached_handle",
            account_age_days=100.0,
            followers_count=5000,
            tweet_count=200,
            has_recycled_history=False,
            is_bot_swarm=False,
            effort_score=8.0,
            following_count=100,
            created_after_pool=False,
            created_at_ts=1690000000,
        ),
        verified=True,
        transient=False,
    )
    mock_provider.inspect = AsyncMock(return_value=verified_result)

    cocoon = Cocoon(config=app_config.social, provider=mock_provider)

    with patch("time.monotonic", return_value=1000.0):
        res1 = await cocoon.inspect(token_with_handle)
        assert res1.verified
        assert mock_provider.inspect.call_count == 1

    # Within TTL (900s) -> should hit cache
    with patch("time.monotonic", return_value=1500.0):
        res2 = await cocoon.inspect(token_with_handle)
        assert res2.verified
        assert mock_provider.inspect.call_count == 1

    # After TTL (1000 + 900 = 1900, so at 1901 expired) -> should call provider again
    with patch("time.monotonic", return_value=1901.0):
        res3 = await cocoon.inspect(token_with_handle)
        assert res3.verified
        assert mock_provider.inspect.call_count == 2
