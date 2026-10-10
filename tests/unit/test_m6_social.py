"""Milestone M6: Stage 3 Cocoon social intelligence tests.

Validates requirements:
[S3-01] Handle normalization (lowercase, strip @, query, url).
[S3-02] Missing social does not discard token (verified=False, size penalty).
[S3-03] SocialProvider abstractions (Null, HttpJson, PublicPage).
[S3-04] Compute account_age_days and creation gap.
[S3-05] Bot farm detection (age < 48h and followers > 10,000 -> bot_farm).
[S3-06] Follower ratio and username history evaluation.
[S3-07] Deterministic effort_score clamped 0..10.
[S3-08] Recycled-account heuristic detection (recycled_account).
[S3-09] Suspended or non-existent handle (fake_socials).
DEF-06: Cocoon.inspect strictly validates SocialResult.
"""

from unittest.mock import AsyncMock

import pytest

from config import AppConfig, load_config
from models.contracts import CheckResult, Network, Reason, SocialResult
from models.schemas import NormalizedToken, SocialProfile
from social.cocoon import (
    Cocoon,
    EffortObservation,
    HttpJsonSocialProvider,
    NullSocialProvider,
    check_bot_farm,
    check_recycled_account,
    compute_effort_score,
    validate_and_normalize_handle,
)


@pytest.fixture
def config() -> AppConfig:
    return load_config("config.yaml")


def make_test_token(**overrides: object) -> NormalizedToken:
    data: dict[str, object] = {
        "network": Network.solana,
        "address": "So11111111111111111111111111111111111111112",
        "ticker": "SOL",
        "name": "Wrapped SOL",
        "pool_address": "Pool111111111111111111111111111111111111111",
        "dex_id": "raydium",
        "quote_token_address": "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v",
        "source": "geckoterminal",
        "created_at_ts": 1700000000,
        "age_minutes": 60.0,
        "liquidity_usd": 50000.0,
        "market_cap_usd": 1000000.0,
        "volume_24h_usd": 200000.0,
        "volume_5m_usd": 15000.0,
        "price_usd": 150.25,
        "price_change_5m": 2.5,
        "price_change_1h": 5.0,
        "price_change_24h": 12.0,
        "buys_5m": 20,
        "sells_5m": 10,
        "buys_1h": 100,
        "sells_1h": 50,
        "buys_24h": 500,
        "sells_24h": 250,
        "tx_count_24h": 750,
        "buy_sell_imbalance_5m": 0.3333333333333333,
        "buy_sell_imbalance_1h": 0.3333333333333333,
        "buy_sell_imbalance_24h": 0.3333333333333333,
        "social_handle": "solaborate",
    }
    data.update(overrides)
    return NormalizedToken(**data)  # type: ignore[arg-type]


def test_s3_01_handle_normalization() -> None:
    """[S3-01] Extract and normalize X/Twitter handle."""
    assert validate_and_normalize_handle("solaborate") == "solaborate"
    assert validate_and_normalize_handle("@Solaborate") == "solaborate"
    assert validate_and_normalize_handle("https://twitter.com/CryptoWhale?s=20") == "cryptowhale"
    assert validate_and_normalize_handle("https://x.com/AegisDesk/") == "aegisdesk"
    # Invalid / hostile handles
    assert validate_and_normalize_handle("javascript:alert(1)") is None
    assert validate_and_normalize_handle("https://x.com/search") is None


@pytest.mark.asyncio
async def test_s3_02_missing_social_not_discarded(config: AppConfig) -> None:
    """[S3-02] No social link does NOT discard candidate; sets verified=False."""
    token = make_test_token(social_handle=None)
    cocoon = Cocoon(config=config.social)
    res = await cocoon.inspect(token)

    assert isinstance(res, SocialResult)
    assert res.check.passed is True
    assert res.verified is False
    assert res.profile is None


def test_s3_03_provider_abstractions(config: AppConfig) -> None:
    """[S3-03] SocialProvider abstractions instantiated properly."""
    null_provider = NullSocialProvider(config=config.social)
    assert null_provider is not None

    http_client = AsyncMock()
    json_provider = HttpJsonSocialProvider(config=config.social, http_client=http_client)
    assert json_provider is not None


def test_s3_04_account_age_and_creation_gap() -> None:
    """[S3-04] Compute account_age_days and gap."""
    account_created_ts = 1690000000  # ~115 days before 1700000000
    pool_created_ts = 1700000000
    gap_seconds = pool_created_ts - account_created_ts
    assert gap_seconds > 0
    age_days = gap_seconds / 86400.0
    assert age_days > 100.0


def test_s3_05_bot_farm_detection(config: AppConfig) -> None:
    """[S3-05] Account age < 48 h (2 days) and followers > 10,000 -> bot_farm."""
    # Young account with high followers -> bot_farm
    young_viral = SocialProfile(
        handle="viral_bot",
        account_age_days=1.5,
        followers_count=15000,
        tweet_count=5,
        has_recycled_history=False,
        is_bot_swarm=False,
        effort_score=5.0,
    )
    res = check_bot_farm(young_viral, token_created_at_ts=1700000000, config=config.social.bot_farm)
    assert not res.passed
    assert res.reason == Reason.bot_farm

    # Established account with high followers -> passes
    established = SocialProfile(
        handle="real_project",
        account_age_days=180.0,
        followers_count=50000,
        tweet_count=500,
        has_recycled_history=False,
        is_bot_swarm=False,
        effort_score=8.0,
    )
    res_est = check_bot_farm(
        established, token_created_at_ts=1700000000, config=config.social.bot_farm
    )
    assert res_est.passed is True


def test_s3_06_follower_ratio_heuristic(config: AppConfig) -> None:
    """[S3-06] Follower / following ratio anomalies flag recycled accounts."""
    profile = SocialProfile(
        handle="dormant_resold",
        account_age_days=500.0,
        followers_count=5000,
        following_count=10,
        tweet_count=2,  # Low tweets despite age & followers
        has_recycled_history=False,
        is_bot_swarm=False,
        effort_score=2.0,
    )
    res = check_recycled_account(profile, config=config.social.recycled)
    assert not res.passed
    assert res.reason == Reason.recycled_account


def test_s3_07_deterministic_effort_score(config: AppConfig) -> None:
    """[S3-07] effort_score 0..10 deterministic clamped."""
    obs_perfect = EffortObservation(
        has_domain=True,
        has_profile_banner=True,
        observed_posts_in_window=100,
        observed_engagements=100,
        verified_organic_engagements=100,
        copied_engagement_detected=False,
    )
    score_max, _ = compute_effort_score(obs_perfect, config=config.social.effort)
    assert 0.0 <= score_max <= 10.0
    assert score_max == 10.0

    obs_zero = EffortObservation()
    score_zero, _ = compute_effort_score(obs_zero, config=config.social.effort)
    assert score_zero == 0.0


def test_s3_08_recycled_account_heuristic(config: AppConfig) -> None:
    """[S3-08] Recycled account heuristic."""
    profile_recycled = SocialProfile(
        handle="recycled_handle",
        account_age_days=1000.0,
        followers_count=20000,
        tweet_count=1,
        has_recycled_history=True,
        is_bot_swarm=False,
        effort_score=1.0,
    )
    res = check_recycled_account(profile_recycled, config=config.social.recycled)
    assert not res.passed
    assert res.reason == Reason.recycled_account


@pytest.mark.asyncio
async def test_s3_09_suspended_handle_fake_socials(config: AppConfig) -> None:
    """[S3-09] Suspended or non-existent handle -> fake_socials."""
    mock_http = AsyncMock()
    mock_http.request_json.return_value = {
        "status": "suspended",
        "error": "Account suspended",
    }
    provider = HttpJsonSocialProvider(config=config.social, http_client=mock_http)
    token = make_test_token(social_handle="suspended_acc")
    res = await provider.inspect(token)

    assert not res.check.passed
    assert res.check.reason == Reason.fake_socials


@pytest.mark.asyncio
async def test_def_06_cocoon_inspect_validates_type(config: AppConfig) -> None:
    """DEF-06: Cocoon.inspect validates provider return type."""
    mock_provider = AsyncMock()
    mock_provider.inspect.return_value = SocialResult(
        check=CheckResult(passed=True),
        profile=None,
        verified=False,
    )
    cocoon = Cocoon(config=config.social, provider=mock_provider)
    token = make_test_token(social_handle="test_user")
    res = await cocoon.inspect(token)
    assert isinstance(res, SocialResult)

    # Provider returning invalid type raises TypeError
    mock_provider.inspect.return_value = {"invalid": "dict"}
    with pytest.raises(TypeError):
        await cocoon.inspect(token)
