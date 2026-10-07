import pytest

from config import BotFarmConfig, EffortConfig, RecycledConfig
from models.contracts import Reason, SocialProfile
from social.heuristics import (
    EffortObservation,
    check_bot_farm,
    check_recycled_account,
    compute_effort_score,
)


@pytest.fixture
def bot_farm_config() -> BotFarmConfig:
    return BotFarmConfig(max_age_hours=48.0, min_followers_exclusive=10000)


@pytest.fixture
def recycled_config() -> RecycledConfig:
    return RecycledConfig(
        min_age_days=365.0,
        max_tweets=20,
        min_followers=5000,
        max_follow_ratio=500.0,
        ratio_max_tweets=50,
    )


@pytest.fixture
def effort_config() -> EffortConfig:
    return EffortConfig(
        weights={"domain": 2.0, "profile": 1.0, "cadence": 3.0, "engagement": 4.0},
        observation_window_days=7,
        cadence_posts_per_day_target=2.0,
        organic_engagement_ratio_target=0.5,
    )


# --- [[S3-BOT]] Tests ---


def test_bot_farm_detects_young_account_with_high_followers(
    bot_farm_config: BotFarmConfig,
) -> None:
    # 24 hours old (< 48), 15000 followers (> 10000)
    profile = SocialProfile(
        handle="botfarm1",
        account_age_days=1.0,  # 24 hours
        followers_count=15000,
        tweet_count=5,
        has_recycled_history=False,
        is_bot_swarm=False,
        effort_score=1.0,
    )
    result = check_bot_farm(profile, token_created_at_ts=1700000000, config=bot_farm_config)
    assert not result.passed
    assert result.reason == Reason.bot_farm
    assert not result.transient


def test_bot_farm_passes_established_account_with_high_followers(
    bot_farm_config: BotFarmConfig,
) -> None:
    # 3 days old (72 hours >= 48)
    profile = SocialProfile(
        handle="legit1",
        account_age_days=3.0,
        followers_count=15000,
        tweet_count=50,
        has_recycled_history=False,
        is_bot_swarm=False,
        effort_score=5.0,
    )
    result = check_bot_farm(profile, token_created_at_ts=1700000000, config=bot_farm_config)
    assert result.passed


def test_bot_farm_passes_young_account_with_low_followers(
    bot_farm_config: BotFarmConfig,
) -> None:
    # 12 hours old, but only 500 followers (<= 10000)
    profile = SocialProfile(
        handle="newuser",
        account_age_days=0.5,
        followers_count=500,
        tweet_count=2,
        has_recycled_history=False,
        is_bot_swarm=False,
        effort_score=1.0,
    )
    result = check_bot_farm(profile, token_created_at_ts=1700000000, config=bot_farm_config)
    assert result.passed


def test_bot_farm_boundary_conditions(bot_farm_config: BotFarmConfig) -> None:
    # Exactly max_age_hours (48 hours = 2.0 days): strict inequality `<` means 48.0 is NOT bot farm
    profile_boundary_age = SocialProfile(
        handle="boundary_age",
        account_age_days=2.0,
        followers_count=10001,
        tweet_count=10,
        has_recycled_history=False,
        is_bot_swarm=False,
        effort_score=2.0,
    )
    res_age = check_bot_farm(
        profile_boundary_age, token_created_at_ts=1700000000, config=bot_farm_config
    )
    assert res_age.passed

    # Exactly min_followers_exclusive (10000): strict inequality `>` means 10000 is NOT bot farm
    profile_boundary_followers = SocialProfile(
        handle="boundary_foll",
        account_age_days=1.0,
        followers_count=10000,
        tweet_count=10,
        has_recycled_history=False,
        is_bot_swarm=False,
        effort_score=2.0,
    )
    res_foll = check_bot_farm(
        profile_boundary_followers, token_created_at_ts=1700000000, config=bot_farm_config
    )
    assert res_foll.passed


def test_bot_farm_preserves_created_after_pool_flag(
    bot_farm_config: BotFarmConfig,
) -> None:
    # Account created at 1700005000, pool created at 1700000000
    profile = SocialProfile(
        handle="youngaccount",
        account_age_days=0.1,
        followers_count=50,
        tweet_count=1,
        has_recycled_history=False,
        is_bot_swarm=False,
        effort_score=0.5,
        created_at_ts=1700005000,
    )
    result = check_bot_farm(profile, token_created_at_ts=1700000000, config=bot_farm_config)
    # created_after_pool must be preserved in metrics/profile and must NOT reject by itself
    assert result.passed
    assert result.metrics.get("created_after_pool") is True


# --- [[S3-RECYCLED]] Tests ---


def test_recycled_affirmative_history(recycled_config: RecycledConfig) -> None:
    profile = SocialProfile(
        handle="recycled1",
        account_age_days=50.0,
        followers_count=100,
        tweet_count=50,
        has_recycled_history=True,  # affirmative malicious evidence
        is_bot_swarm=False,
        effort_score=0.0,
    )
    result = check_recycled_account(profile, config=recycled_config)
    assert not result.passed
    assert result.reason == Reason.recycled_account
    assert not result.transient


def test_recycled_heuristic_1_old_dormant_high_follower(
    recycled_config: RecycledConfig,
) -> None:
    # age >= 365, tweets <= 20, followers >= 5000
    profile = SocialProfile(
        handle="dormant_whale",
        account_age_days=400.0,
        followers_count=6000,
        tweet_count=10,
        has_recycled_history=False,
        is_bot_swarm=False,
        effort_score=0.0,
    )
    result = check_recycled_account(profile, config=recycled_config)
    assert not result.passed
    assert result.reason == Reason.recycled_account


def test_recycled_heuristic_2_ratio_anomaly(
    recycled_config: RecycledConfig,
) -> None:
    # follow ratio > 500, tweets <= 50
    # followers = 2000, following = 2 -> ratio = 1000 > 500, tweets = 15 <= 50
    profile = SocialProfile(
        handle="ratio_anomaly",
        account_age_days=100.0,
        followers_count=2000,
        following_count=2,
        tweet_count=15,
        has_recycled_history=False,
        is_bot_swarm=False,
        effort_score=1.0,
    )
    result = check_recycled_account(profile, config=recycled_config)
    assert not result.passed
    assert result.reason == Reason.recycled_account


def test_recycled_unknown_following_does_not_trigger_ratio_heuristic(
    recycled_config: RecycledConfig,
) -> None:
    # following_count is None: missing history is unknown, never a negative finding
    profile = SocialProfile(
        handle="unknown_following",
        account_age_days=100.0,
        followers_count=2000,
        following_count=None,
        tweet_count=15,
        has_recycled_history=False,
        is_bot_swarm=False,
        effort_score=1.0,
    )
    result = check_recycled_account(profile, config=recycled_config)
    assert result.passed


# --- [[S3-EFFORT]] Tests ---


def test_effort_score_full_marks(effort_config: EffortConfig) -> None:
    # 7 day observation window, 14 posts (2.0/day >= target 2.0 -> cadence 1.0)
    # 100 engagements, 50 organic (ratio 0.5 >= target 0.5 -> engagement 1.0)
    # domain=True (2.0), profile=True (1.0)
    # Total = 2.0 + 1.0 + 3.0 + 4.0 = 10.0
    obs = EffortObservation(
        has_domain=True,
        has_profile_banner=True,
        observed_posts_in_window=14,
        observed_engagements=100,
        verified_organic_engagements=50,
    )
    score, metrics = compute_effort_score(obs, config=effort_config)
    assert score == pytest.approx(10.0)
    assert metrics["domain_component"] == 1.0
    assert metrics["profile_component"] == 1.0
    assert metrics["cadence_component"] == 1.0
    assert metrics["engagement_component"] == 1.0


def test_effort_score_zero_for_unknown_or_empty(effort_config: EffortConfig) -> None:
    obs = EffortObservation()
    score, metrics = compute_effort_score(obs, config=effort_config)
    assert score == pytest.approx(0.0)
    assert metrics["cadence_component"] == 0.0
    assert metrics["engagement_component"] == 0.0


def test_effort_score_partial_and_clamped(effort_config: EffortConfig) -> None:
    # domain=False (0), profile=True (1.0 * 1.0 = 1.0)
    # cadence: 7 posts in 7 days = 1.0/day / target 2.0 = 0.5 (0.5 * 3.0 = 1.5)
    # engagement: 10 organic / 100 observed = 0.1 / target 0.5 = 0.2 (0.2 * 4.0 = 0.8)
    # Total = 1.0 + 1.5 + 0.8 = 3.3
    obs = EffortObservation(
        has_domain=False,
        has_profile_banner=True,
        observed_posts_in_window=7,
        observed_engagements=100,
        verified_organic_engagements=10,
    )
    score, metrics = compute_effort_score(obs, config=effort_config)
    assert score == pytest.approx(3.3)


def test_effort_score_retains_bot_swarm_and_copied_engagement(
    effort_config: EffortConfig,
) -> None:
    obs = EffortObservation(
        has_domain=True,
        has_profile_banner=True,
        copied_engagement_detected=True,
        flagged_bot_swarm=True,
    )
    score, metrics = compute_effort_score(obs, config=effort_config)
    assert metrics["copied_engagement_detected"] is True
    assert metrics["flagged_bot_swarm"] is True
