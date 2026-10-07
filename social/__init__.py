"""Cocoon social scoring and providers for AEGIS Stage 3 per SPEC §7.5."""

from social.cocoon import (
    Cocoon,
    HttpJsonSocialProvider,
    HttpJsonSocialResponse,
    NullSocialProvider,
    PublicPageSocialProvider,
    check_bot_farm,
    check_recycled_account,
    compute_effort_score,
    create_social_provider,
    validate_and_normalize_handle,
)

__all__ = [
    "Cocoon",
    "HttpJsonSocialProvider",
    "HttpJsonSocialResponse",
    "NullSocialProvider",
    "PublicPageSocialProvider",
    "check_bot_farm",
    "check_recycled_account",
    "compute_effort_score",
    "create_social_provider",
    "validate_and_normalize_handle",
]
