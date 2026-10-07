from unittest.mock import AsyncMock, MagicMock

import pytest

from config import AppConfig, load_config
from models.contracts import CheckResult, Network, Reason, SocialProfile, SocialResult
from models.schemas import NormalizedToken
from social.cocoon import Cocoon
from social.providers import (
    HttpJsonSocialProvider,
    NullSocialProvider,
    PublicPageSocialProvider,
)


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
        social_handle="test_project",
    )


@pytest.fixture
def app_config() -> AppConfig:
    return load_config("config.yaml")


# --- Null Provider Tests ---


@pytest.mark.asyncio
async def test_null_provider_returns_unverified_social(
    base_token: NormalizedToken,
) -> None:
    provider = NullSocialProvider()
    result = await provider.inspect(base_token)

    assert result.check.passed
    assert not result.verified
    assert result.profile is None
    assert not result.transient


@pytest.mark.asyncio
async def test_null_provider_no_social_handle(base_token: NormalizedToken) -> None:
    token_no_social = base_token.model_copy(update={"social_handle": None})
    provider = NullSocialProvider()
    result = await provider.inspect(token_no_social)

    assert result.check.passed
    assert not result.verified
    assert result.profile is None
    assert not result.transient


# --- HttpJson Provider Tests ---


@pytest.mark.asyncio
async def test_http_json_provider_deliberately_absent_social(
    app_config: AppConfig, base_token: NormalizedToken
) -> None:
    token_no_social = base_token.model_copy(update={"social_handle": None})
    mock_http = AsyncMock()
    provider = HttpJsonSocialProvider(
        config=app_config.social, http_client=mock_http
    )

    result = await provider.inspect(token_no_social)
    assert result.check.passed
    assert not result.verified
    assert result.profile is None
    assert not result.transient
    mock_http.get.assert_not_called()


@pytest.mark.asyncio
async def test_http_json_provider_success(
    app_config: AppConfig, base_token: NormalizedToken
) -> None:
    mock_http = AsyncMock()
    mock_resp = MagicMock()
    mock_resp.status = 200
    mock_resp.json = AsyncMock(
        return_value={
            "handle": "test_project",
            "account_age_days": 180.0,
            "followers_count": 8000,
            "tweet_count": 350,
            "following_count": 120,
            "has_recycled_history": False,
            "is_bot_swarm": False,
            "created_at_ts": 1680000000,
            "has_domain": True,
            "has_profile_banner": True,
            "observed_posts_in_window": 14,
            "observed_engagements": 100,
            "verified_organic_engagements": 60,
            "copied_engagement_detected": False,
        }
    )
    mock_http.get.return_value = mock_resp

    provider = HttpJsonSocialProvider(
        config=app_config.social, http_client=mock_http
    )
    result = await provider.inspect(base_token)

    assert result.check.passed
    assert result.verified
    assert not result.transient
    assert result.profile is not None
    assert result.profile.handle == "test_project"
    assert result.profile.followers_count == 8000
    assert result.profile.effort_score == pytest.approx(10.0)


@pytest.mark.asyncio
async def test_http_json_provider_bot_farm_rejection(
    app_config: AppConfig, base_token: NormalizedToken
) -> None:
    mock_http = AsyncMock()
    mock_resp = MagicMock()
    mock_resp.status = 200
    mock_resp.json = AsyncMock(
        return_value={
            "handle": "test_project",
            "account_age_days": 0.5,  # 12 hours (< 48)
            "followers_count": 15000,  # > 10000
            "tweet_count": 5,
            "following_count": 10,
            "has_recycled_history": False,
            "is_bot_swarm": False,
            "created_at_ts": 1700000500,
            "has_domain": False,
            "has_profile_banner": False,
            "observed_posts_in_window": 1,
            "observed_engagements": 0,
            "verified_organic_engagements": 0,
            "copied_engagement_detected": False,
        }
    )
    mock_http.get.return_value = mock_resp

    provider = HttpJsonSocialProvider(
        config=app_config.social, http_client=mock_http
    )
    result = await provider.inspect(base_token)

    assert not result.check.passed
    assert result.check.reason == Reason.bot_farm
    assert not result.transient


@pytest.mark.asyncio
async def test_http_json_provider_recycled_account_rejection(
    app_config: AppConfig, base_token: NormalizedToken
) -> None:
    mock_http = AsyncMock()
    mock_resp = MagicMock()
    mock_resp.status = 200
    mock_resp.json = AsyncMock(
        return_value={
            "handle": "test_project",
            "account_age_days": 400.0,  # >= 365
            "followers_count": 6000,  # >= 5000
            "tweet_count": 10,  # <= 20
            "following_count": 10,
            "has_recycled_history": False,
            "is_bot_swarm": False,
            "created_at_ts": 1600000000,
            "has_domain": False,
            "has_profile_banner": False,
            "observed_posts_in_window": 0,
            "observed_engagements": 0,
            "verified_organic_engagements": 0,
            "copied_engagement_detected": False,
        }
    )
    mock_http.get.return_value = mock_resp

    provider = HttpJsonSocialProvider(
        config=app_config.social, http_client=mock_http
    )
    result = await provider.inspect(base_token)

    assert not result.check.passed
    assert result.check.reason == Reason.recycled_account
    assert not result.transient


@pytest.mark.asyncio
async def test_http_json_provider_transient_outage(
    app_config: AppConfig, base_token: NormalizedToken
) -> None:
    mock_http = AsyncMock()
    mock_resp = MagicMock()
    mock_resp.status = 503
    mock_http.get.return_value = mock_resp

    provider = HttpJsonSocialProvider(
        config=app_config.social, http_client=mock_http
    )
    result = await provider.inspect(base_token)

    assert not result.check.passed
    assert result.check.reason == Reason.data_unavailable
    assert result.transient
    assert not result.verified


@pytest.mark.asyncio
async def test_http_json_provider_not_found_is_unverified_not_outage(
    app_config: AppConfig, base_token: NormalizedToken
) -> None:
    mock_http = AsyncMock()
    mock_resp = MagicMock()
    mock_resp.status = 404
    mock_http.get.return_value = mock_resp

    provider = HttpJsonSocialProvider(
        config=app_config.social, http_client=mock_http
    )
    result = await provider.inspect(base_token)

    assert result.check.passed
    assert not result.verified
    assert not result.transient
    assert result.profile is None


# --- Public Page Provider Tests ---


@pytest.mark.asyncio
async def test_public_page_provider_login_wall_does_not_bypass_and_returns_unverified(
    app_config: AppConfig, base_token: NormalizedToken
) -> None:
    mock_http = AsyncMock()
    mock_resp = MagicMock()
    mock_resp.status = 200
    mock_resp.text = AsyncMock(
        return_value=(
            "<html><head><title>Log in to X / X</title></head>"
            "<body>Sign in to X</body></html>"
        )
    )
    mock_http.get.return_value = mock_resp

    provider = PublicPageSocialProvider(
        config=app_config.social, http_client=mock_http
    )
    result = await provider.inspect(base_token)

    assert not result.check.passed
    assert result.check.reason == Reason.data_unavailable
    assert result.transient
    assert not result.verified
    assert result.profile is None


@pytest.mark.asyncio
async def test_public_page_provider_transient_outage(
    app_config: AppConfig, base_token: NormalizedToken
) -> None:
    mock_http = AsyncMock()
    mock_resp = MagicMock()
    mock_resp.status = 500
    mock_http.get.return_value = mock_resp

    provider = PublicPageSocialProvider(
        config=app_config.social, http_client=mock_http
    )
    result = await provider.inspect(base_token)

    assert not result.check.passed
    assert result.check.reason == Reason.data_unavailable
    assert result.transient


# --- Cocoon Orchestration and Caching Tests ---


@pytest.mark.asyncio
async def test_cocoon_caches_verified_profile(
    app_config: AppConfig, base_token: NormalizedToken
) -> None:
    mock_provider = AsyncMock()
    mock_provider.inspect = AsyncMock(
        return_value=SocialResult(
            check=CheckResult(passed=True),
            profile=SocialProfile(
                handle="test_project",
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
    )

    cocoon = Cocoon(config=app_config.social, provider=mock_provider)

    res1 = await cocoon.inspect(base_token)
    assert res1.verified
    assert mock_provider.inspect.call_count == 1

    # Second call should hit the cache within cache_seconds
    res2 = await cocoon.inspect(base_token)
    assert res2.verified
    assert mock_provider.inspect.call_count == 1


@pytest.mark.asyncio
async def test_cocoon_does_not_cache_unverified_profile(
    app_config: AppConfig, base_token: NormalizedToken
) -> None:
    mock_provider = AsyncMock()
    mock_provider.inspect = AsyncMock(
        return_value=SocialResult(
            check=CheckResult(passed=True),
            profile=None,
            verified=False,
            transient=False,
        )
    )

    cocoon = Cocoon(config=app_config.social, provider=mock_provider)

    res1 = await cocoon.inspect(base_token)
    assert not res1.verified
    assert mock_provider.inspect.call_count == 1

    res2 = await cocoon.inspect(base_token)
    assert not res2.verified
    # Not cached because unverified
    assert mock_provider.inspect.call_count == 2
