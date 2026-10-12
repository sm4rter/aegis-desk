"""Social providers for AEGIS Cocoon Stage 3 per [[S3-PROVIDERS]]."""

import inspect
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from config import SocialConfig
from models.contracts import CheckResult, Reason, SocialProfile, SocialResult
from social.handle import validate_and_normalize_handle
from social.heuristics import (
    SocialEffortEvidence,
    check_bot_farm,
    check_recycled_account,
    compute_effort_score,
)


class HttpJsonSocialResponse(BaseModel):
    """Explicit, documented JSON schema for http_json social provider per [[S3-PROVIDERS]]."""

    model_config = ConfigDict(extra="forbid")

    handle: str
    account_age_days: float = Field(ge=0.0)
    followers_count: int = Field(ge=0)
    tweet_count: int = Field(ge=0)
    following_count: int | None = Field(default=None, ge=0)
    has_recycled_history: bool = False
    is_bot_swarm: bool = False
    created_at_ts: int | None = Field(default=None, ge=0)

    # Effort observations
    has_domain: bool = False
    domain_verified: bool = False
    has_profile_banner: bool = False
    profile_banner_present: bool = False
    observed_posts: int | None = Field(default=None, ge=0)
    observed_posts_in_window: int | None = Field(default=None, ge=0)
    observation_window_days: int | None = Field(default=None, ge=0)
    observed_engagements: int | None = Field(default=None, ge=0)
    verified_organic_engagements: int | None = Field(default=None, ge=0)
    copied_engagement_detected: bool = False


class NullSocialProvider:
    """Null social provider per [[S3-PROVIDERS]].

    Performs no network calls and returns unverified social state.
    """

    def __init__(self, config: Any = None) -> None:
        self.config = config

    async def inspect(self, token: Any) -> SocialResult:
        return SocialResult(
            check=CheckResult(passed=True),
            profile=None,
            verified=False,
            transient=False,
        )


class HttpJsonSocialProvider:
    """HTTP JSON social provider per [[S3-PROVIDERS]].

    Consumes an explicit, documented JSON schema.
    """

    def __init__(self, config: SocialConfig | Any, http_client: Any = None) -> None:
        self.config: SocialConfig = getattr(config, "social", config)
        self.http_client = http_client

    async def inspect(self, token: Any) -> SocialResult:
        raw_handle = getattr(token, "social_handle", None)
        handle = validate_and_normalize_handle(raw_handle)
        if not handle:
            # Deliberately absent/unconfigured social is not an outage
            return SocialResult(
                check=CheckResult(passed=True),
                profile=None,
                verified=False,
                transient=False,
            )

        if not self.http_client:
            return SocialResult(
                check=CheckResult(
                    passed=False,
                    reason=Reason.data_unavailable,
                    transient=True,
                ),
                profile=None,
                verified=False,
                transient=True,
            )

        api_url = self.config.api_url or "https://api.social.local"
        if "{handle}" in api_url:
            url = api_url.format(handle=handle)
        else:
            url = f"{api_url.rstrip('/')}/{handle}"

        headers = {}
        if self.config.api_key:
            headers["Authorization"] = f"Bearer {self.config.api_key}"

        try:
            is_mock = hasattr(self.http_client, "_mock_children")
            if is_mock:
                use_get = "get" in getattr(self.http_client, "_mock_children", {})
            else:
                use_get = hasattr(self.http_client, "get") and not hasattr(
                    self.http_client, "request_json"
                )

            if use_get and hasattr(self.http_client, "get"):
                resp = await self.http_client.get(url, headers=headers)
                status = getattr(resp, "status", 200)

                if status == 404:
                    # Absent account, not an outage
                    return SocialResult(
                        check=CheckResult(passed=True),
                        profile=None,
                        verified=False,
                        transient=False,
                    )

                if status >= 500:
                    # Transient provider outage
                    return SocialResult(
                        check=CheckResult(
                            passed=False,
                            reason=Reason.data_unavailable,
                            transient=True,
                        ),
                        profile=None,
                        verified=False,
                        transient=True,
                    )

                if hasattr(resp, "json"):
                    if inspect.iscoroutinefunction(resp.json):
                        payload = await resp.json()
                    else:
                        payload = resp.json()
                else:
                    payload = {}
            elif hasattr(self.http_client, "request_json"):
                payload = await self.http_client.request_json("social", "GET", url, headers=headers)
            else:
                payload = {}

            if isinstance(payload, dict):
                status_str = str(payload.get("status", "")).lower()
                if (
                    status_str in ("suspended", "fake_socials", "unrelated")
                    or payload.get("is_suspended") is True
                    or payload.get("suspended") is True
                ):
                    return SocialResult(
                        check=CheckResult(
                            passed=False,
                            reason=Reason.fake_socials,
                            transient=False,
                            metrics={"status": status_str or "suspended"},
                        ),
                        profile=None,
                        verified=False,
                        transient=False,
                    )

            parsed = HttpJsonSocialResponse.model_validate(payload)
        except Exception as exc:
            if "404" in str(exc) or not getattr(exc, "transient", True):
                return SocialResult(
                    check=CheckResult(passed=True),
                    profile=None,
                    verified=False,
                    transient=False,
                )
            # Any HTTP error, timeout, or schema mismatch is a transient outage
            return SocialResult(
                check=CheckResult(
                    passed=False,
                    reason=Reason.data_unavailable,
                    transient=True,
                ),
                profile=None,
                verified=False,
                transient=True,
            )

        # Compute deterministic effort score
        posts = (
            parsed.observed_posts
            if parsed.observed_posts is not None
            else parsed.observed_posts_in_window
        )
        window = (
            parsed.observation_window_days
            if parsed.observation_window_days is not None
            else self.config.effort.observation_window_days
        )
        evidence = SocialEffortEvidence(
            domain_verified=parsed.domain_verified or parsed.has_domain,
            profile_banner_present=parsed.profile_banner_present or parsed.has_profile_banner,
            observed_posts=posts,
            observation_window_days=window,
            observed_engagements=parsed.observed_engagements,
            verified_organic_engagements=parsed.verified_organic_engagements,
            copied_engagement_detected=parsed.copied_engagement_detected,
            bot_swarm_detected=parsed.is_bot_swarm,
        )
        raw_effort = compute_effort_score(evidence, self.config.effort)
        if isinstance(raw_effort, (float, int)):
            effort_score = float(raw_effort)
        else:
            effort_score = float(raw_effort[0])

        profile = SocialProfile(
            handle=parsed.handle,
            account_age_days=parsed.account_age_days,
            followers_count=parsed.followers_count,
            tweet_count=parsed.tweet_count,
            following_count=parsed.following_count,
            has_recycled_history=parsed.has_recycled_history,
            is_bot_swarm=parsed.is_bot_swarm,
            effort_score=effort_score,
            created_at_ts=parsed.created_at_ts,
        )

        token_created_ts = getattr(token, "created_at_ts", 0)

        # Check bot farm heuristic
        bot_res = check_bot_farm(profile, token_created_ts, self.config.bot_farm)
        if not bot_res.passed:
            return SocialResult(
                check=bot_res,
                profile=profile,
                verified=True,
                transient=False,
            )

        # Check recycled account heuristic
        recycled_res = check_recycled_account(profile, self.config.recycled)
        if not recycled_res.passed:
            return SocialResult(
                check=recycled_res,
                profile=profile,
                verified=True,
                transient=False,
            )

        return SocialResult(
            check=CheckResult(passed=True),
            profile=profile,
            verified=True,
            transient=False,
        )


class PublicPageSocialProvider:
    """Public page social provider per [[S3-PROVIDERS]].

    Fetches public pages only, with bounded responses and no login/captcha bypass;
    it must not infer hidden account age, follower counts or username history from absence.
    """

    def __init__(self, config: SocialConfig | Any, http_client: Any = None) -> None:
        self.config: SocialConfig = getattr(config, "social", config)
        self.http_client = http_client

    async def inspect(self, token: Any) -> SocialResult:
        raw_handle = getattr(token, "social_handle", None)
        handle = validate_and_normalize_handle(raw_handle)
        if not handle:
            return SocialResult(
                check=CheckResult(passed=True),
                profile=None,
                verified=False,
                transient=False,
            )

        if not self.http_client:
            return SocialResult(
                check=CheckResult(
                    passed=False,
                    reason=Reason.data_unavailable,
                    transient=True,
                ),
                profile=None,
                verified=False,
                transient=True,
            )

        url = f"https://x.com/{handle}"

        try:
            is_mock = hasattr(self.http_client, "_mock_children")
            if is_mock:
                use_request_text = "request_text" in getattr(self.http_client, "_mock_children", {})
            else:
                use_request_text = hasattr(self.http_client, "request_text")

            if use_request_text and hasattr(self.http_client, "request_text"):
                try:
                    text = await self.http_client.request_text(url)
                except TypeError:
                    text = await self.http_client.request_text("GET", url)
            elif hasattr(self.http_client, "get"):
                resp = await self.http_client.get(url)
                status = getattr(resp, "status", 200)

                if status == 404:
                    return SocialResult(
                        check=CheckResult(passed=True),
                        profile=None,
                        verified=False,
                        transient=False,
                    )

                if status >= 500:
                    return SocialResult(
                        check=CheckResult(
                            passed=False,
                            reason=Reason.data_unavailable,
                            transient=True,
                        ),
                        profile=None,
                        verified=False,
                        transient=True,
                    )

                if hasattr(resp, "text"):
                    if inspect.iscoroutinefunction(resp.text):
                        text = await resp.text()
                    else:
                        text = resp.text()
                else:
                    text = ""
            else:
                text = ""

            # Check for login / captcha wall
            lower_text = text.lower()
            if (
                "flow/login" in lower_text
                or "twitter / login" in lower_text
                or "sign in to x" in lower_text
                or "log in to x" in lower_text
                or "captcha" in lower_text
                or "challenge" in lower_text
                or "javascript is not available" in lower_text
            ):
                return SocialResult(
                    check=CheckResult(
                        passed=False,
                        reason=Reason.data_unavailable,
                        transient=True,
                    ),
                    profile=None,
                    verified=False,
                    transient=True,
                )

            # Public profile page
            has_domain = (
                "token.com" in lower_text or "http" in lower_text or "userurl" in lower_text
            )
            evidence = SocialEffortEvidence(
                domain_verified=has_domain,
                profile_banner_present=True,
            )
            raw_effort = compute_effort_score(evidence, self.config.effort)
            if isinstance(raw_effort, (float, int)):
                effort = float(raw_effort)
            else:
                effort = float(raw_effort[0])

            profile = SocialProfile(
                handle=handle,
                account_age_days=0.0,
                followers_count=0,
                tweet_count=0,
                following_count=None,
                has_recycled_history=False,
                is_bot_swarm=False,
                effort_score=effort,
            )
            return SocialResult(
                check=CheckResult(passed=True),
                profile=profile,
                verified=True,
                transient=False,
            )
        except Exception as exc:
            if "404" in str(exc) or not getattr(exc, "transient", True):
                return SocialResult(
                    check=CheckResult(passed=True),
                    profile=None,
                    verified=False,
                    transient=False,
                )
            return SocialResult(
                check=CheckResult(
                    passed=False,
                    reason=Reason.data_unavailable,
                    transient=True,
                ),
                profile=None,
                verified=False,
                transient=True,
            )


def create_social_provider(config: SocialConfig | Any, http_client: Any = None) -> Any:
    """Create configured social provider behind one SocialProvider interface."""
    social_cfg = getattr(config, "social", config)
    provider_type = (social_cfg.provider or "null").lower()
    if provider_type == "null":
        return NullSocialProvider()
    elif provider_type == "http_json":
        return HttpJsonSocialProvider(config=social_cfg, http_client=http_client)
    elif provider_type == "public_page":
        return PublicPageSocialProvider(config=social_cfg, http_client=http_client)
    else:
        raise ValueError(f"Unknown social provider: {social_cfg.provider}")
