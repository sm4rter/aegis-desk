"""Cocoon heuristics and deterministic effort scoring.

Per SPEC §7.5: [[S3-BOT]], [[S3-RECYCLED]], [[S3-EFFORT]].
"""

from typing import Any, overload

from pydantic import BaseModel, ConfigDict, Field

from config import BotFarmConfig, EffortConfig, RecycledConfig
from models.contracts import CheckResult, Reason


class SocialEffortEvidence(BaseModel):
    """Evidence model for deterministic effort scoring."""

    model_config = ConfigDict(extra="forbid")

    domain_verified: bool = False
    profile_banner_present: bool = False
    observed_posts: int | None = None
    observation_window_days: int | None = None
    observed_engagements: int | None = None
    verified_organic_engagements: int | None = None
    copied_engagement_detected: bool = False
    bot_swarm_detected: bool = False


class EffortObservation(BaseModel):
    """Observation inputs for deterministic effort scoring per [[S3-EFFORT]]."""

    model_config = ConfigDict(extra="forbid")

    has_domain: bool = False
    has_profile_banner: bool = False
    observed_posts_in_window: int | None = Field(default=None, ge=0)
    observed_engagements: int | None = Field(default=None, ge=0)
    verified_organic_engagements: int | None = Field(default=None, ge=0)
    copied_engagement_detected: bool = False
    flagged_bot_swarm: bool = False


def check_bot_farm(
    profile: Any,
    token_created_at_ts: int | None,
    config: BotFarmConfig,
    now_ts: int | None = None,
) -> CheckResult:
    """Reject with a non-transient CheckResult(passed=false, reason=bot_farm)

    when account age is strictly below bot_farm.max_age_hours and followers strictly above
    min_followers_exclusive. Compare account creation with pool creation and preserve
    created_after_pool; this fact alone is not proof of fraud.
    """
    account_age_hours = profile.account_age_days * 24.0

    # Preserve created_after_pool and update on profile
    created_after_pool: bool | None = None
    if profile.created_at_ts is not None and token_created_at_ts is not None:
        created_after_pool = profile.created_at_ts > token_created_at_ts
        profile.created_after_pool = created_after_pool
    elif profile.created_after_pool is not None:
        created_after_pool = profile.created_after_pool
    elif now_ts is not None and token_created_at_ts is not None and token_created_at_ts > 0:
        approx_account_created = now_ts - int(profile.account_age_days * 86400)
        created_after_pool = approx_account_created > token_created_at_ts
        profile.created_after_pool = created_after_pool

    metrics: dict[str, Any] = {
        "account_age_hours": account_age_hours,
        "followers_count": profile.followers_count,
    }
    if created_after_pool is not None:
        metrics["created_after_pool"] = created_after_pool

    # Strictly below max_age_hours and strictly above min_followers_exclusive
    if (
        account_age_hours < config.max_age_hours
        and profile.followers_count > config.min_followers_exclusive
    ):
        return CheckResult(
            passed=False,
            reason=Reason.bot_farm,
            transient=False,
            metrics=metrics,
        )

    return CheckResult(passed=True, metrics=metrics)


def check_recycled_account(
    profile: Any,
    config: RecycledConfig,
) -> CheckResult:
    """Reject recycled_account on affirmative malicious/recycled-history evidence,

    or either configured heuristic: account age >= min_age_days, tweets <= max_tweets,
    followers >= min_followers; OR follower/following ratio > max_follow_ratio with
    tweets <= ratio_max_tweets. Use ratio = followers / max(following, 1) only when
    following is actually known. Missing history is unknown, never a negative finding.
    """
    metrics: dict[str, Any] = {
        "account_age_days": profile.account_age_days,
        "tweet_count": profile.tweet_count,
        "followers_count": profile.followers_count,
    }

    # 1. Affirmative malicious / recycled-history evidence
    if profile.has_recycled_history:
        metrics["affirmative_evidence"] = True
        return CheckResult(
            passed=False,
            reason=Reason.recycled_account,
            transient=False,
            metrics=metrics,
        )

    # 2. Heuristic 1: age >= min_age_days, tweets <= max_tweets, followers >= min_followers
    if (
        profile.account_age_days is not None
        and profile.tweet_count is not None
        and profile.followers_count is not None
        and profile.account_age_days >= config.min_age_days
        and profile.tweet_count <= config.max_tweets
        and profile.followers_count >= config.min_followers
    ):
        metrics["heuristic"] = "age_tweets_followers"
        return CheckResult(
            passed=False,
            reason=Reason.recycled_account,
            transient=False,
            metrics=metrics,
        )

    # 3. Heuristic 2: follower/following ratio > max_follow_ratio with tweets <= ratio_max_tweets
    # Only when following is actually known!
    if (
        profile.following_count is not None
        and profile.followers_count is not None
        and profile.tweet_count is not None
    ):
        ratio = float(profile.followers_count) / float(max(profile.following_count, 1))
        metrics["following_count"] = profile.following_count
        metrics["follow_ratio"] = ratio
        if ratio > config.max_follow_ratio and profile.tweet_count <= config.ratio_max_tweets:
            metrics["heuristic"] = "follow_ratio_tweets"
            return CheckResult(
                passed=False,
                reason=Reason.recycled_account,
                transient=False,
                metrics=metrics,
            )

    return CheckResult(passed=True, metrics=metrics)


@overload
def compute_effort_score(
    evidence: SocialEffortEvidence,
    config: EffortConfig,
) -> float: ...


@overload
def compute_effort_score(
    evidence: EffortObservation,
    config: EffortConfig,
) -> tuple[float, dict[str, Any]]: ...


def compute_effort_score(
    evidence: SocialEffortEvidence | EffortObservation,
    config: EffortConfig,
) -> float | tuple[float, dict[str, Any]]:
    """Compute deterministic 0-10 effort score per [[S3-EFFORT]]."""
    if isinstance(evidence, SocialEffortEvidence):
        weights = config.weights

        domain_comp = 1.0 if evidence.domain_verified else 0.0
        profile_comp = 1.0 if evidence.profile_banner_present else 0.0

        cadence_comp = 0.0
        if (
            evidence.observed_posts is not None
            and evidence.observation_window_days is not None
            and evidence.observation_window_days >= config.observation_window_days
        ):
            observed_posts_per_day = (
                evidence.observed_posts / evidence.observation_window_days
            )
            cadence_comp = min(
                1.0,
                max(0.0, observed_posts_per_day / config.cadence_posts_per_day_target),
            )

        engagement_comp = 0.0
        if (
            evidence.observed_engagements is not None
            and evidence.observed_engagements > 0
            and evidence.verified_organic_engagements is not None
        ):
            organic_ratio = (
                evidence.verified_organic_engagements / evidence.observed_engagements
            )
            engagement_comp = min(
                1.0,
                max(0.0, organic_ratio / config.organic_engagement_ratio_target),
            )

        raw_score = (
            weights.get("domain", 2.0) * domain_comp
            + weights.get("profile", 1.0) * profile_comp
            + weights.get("cadence", 3.0) * cadence_comp
            + weights.get("engagement", 4.0) * engagement_comp
        )
        return round(min(10.0, max(0.0, raw_score)), 4)

    obs = evidence
    domain_comp = 1.0 if obs.has_domain else 0.0
    profile_comp = 1.0 if obs.has_profile_banner else 0.0

    cadence_comp = 0.0
    if obs.observed_posts_in_window is not None:
        posts_per_day = obs.observed_posts_in_window / float(config.observation_window_days)
        if config.cadence_posts_per_day_target > 0:
            cadence_comp = max(
                0.0,
                min(1.0, posts_per_day / config.cadence_posts_per_day_target),
            )

    engagement_comp = 0.0
    if (
        obs.observed_engagements is not None
        and obs.observed_engagements > 0
        and obs.verified_organic_engagements is not None
    ):
        observed_ratio = obs.verified_organic_engagements / float(obs.observed_engagements)
        if config.organic_engagement_ratio_target > 0:
            engagement_comp = max(
                0.0,
                min(1.0, observed_ratio / config.organic_engagement_ratio_target),
            )

    w_domain = config.weights.get("domain", 0.0)
    w_profile = config.weights.get("profile", 0.0)
    w_cadence = config.weights.get("cadence", 0.0)
    w_engagement = config.weights.get("engagement", 0.0)

    raw_score = (
        w_domain * domain_comp
        + w_profile * profile_comp
        + w_cadence * cadence_comp
        + w_engagement * engagement_comp
    )
    effort_score = max(0.0, min(10.0, float(raw_score)))

    metrics = {
        "domain_component": domain_comp,
        "profile_component": profile_comp,
        "cadence_component": cadence_comp,
        "engagement_component": engagement_comp,
        "effort_score": effort_score,
        "copied_engagement_detected": obs.copied_engagement_detected,
        "flagged_bot_swarm": obs.flagged_bot_swarm,
    }

    return effort_score, metrics
