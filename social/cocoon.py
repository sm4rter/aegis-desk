"""Stage 3 Cocoon orchestrator and caching per SPEC §7.5."""

import time
from typing import Any

from config import SocialConfig
from models.contracts import CheckResult, SocialResult
from social.handle import validate_and_normalize_handle
from social.heuristics import (
    EffortObservation,
    SocialEffortEvidence,
    check_bot_farm,
    check_recycled_account,
    compute_effort_score,
)
from social.providers import (
    HttpJsonSocialProvider,
    HttpJsonSocialResponse,
    NullSocialProvider,
    PublicPageSocialProvider,
    create_social_provider,
)


class Cocoon:
    """Stage 3 Cocoon social inspection orchestrator with caching per §7.5."""

    def __init__(
        self,
        config: SocialConfig | Any,
        provider: Any = None,
        http_client: Any = None,
        clock: Any = None,
    ) -> None:
        self.config: SocialConfig = getattr(config, "social", config)
        self.clock = clock
        self.provider = (
            provider if provider is not None else create_social_provider(self.config, http_client)
        )
        self._cache: dict[str, tuple[float, SocialResult]] = {}

    async def inspect(self, token: Any) -> SocialResult:
        """Inspect token social authenticity and profile metrics.

        Caches verified profile metadata for at most social.cache_seconds per [[S3-NO-SOCIAL]].
        Deliberately absent or unverified social does not cause token rejection.
        """
        raw_handle = getattr(token, "social_handle", None)
        handle = validate_and_normalize_handle(raw_handle)
        if not handle:
            return SocialResult(
                check=CheckResult(passed=True),
                profile=None,
                verified=False,
                transient=False,
            )

        now = float(self.clock.now()) if self.clock is not None else time.monotonic()

        # Check cache for verified profile
        if handle in self._cache:
            expiry, cached_res = self._cache[handle]
            if now < expiry:
                return cached_res
            else:
                del self._cache[handle]

        # Call provider
        result = await self.provider.inspect(token)
        if not isinstance(result, SocialResult):
            raise TypeError(f"Provider returned {type(result)}, expected SocialResult")

        # Cache verified profile metadata for at most cache_seconds
        if result.verified and result.profile is not None and not result.transient:
            self._cache[handle] = (now + float(self.config.cache_seconds), result)

        return result


__all__ = [
    "Cocoon",
    "EffortObservation",
    "HttpJsonSocialProvider",
    "HttpJsonSocialResponse",
    "NullSocialProvider",
    "PublicPageSocialProvider",
    "SocialEffortEvidence",
    "check_bot_farm",
    "check_recycled_account",
    "compute_effort_score",
    "create_social_provider",
    "validate_and_normalize_handle",
]
