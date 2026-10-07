"""Validation and normalization of public X/Twitter profile handles per [[S3-HANDLE]]."""

import re
from urllib.parse import urlsplit

_VALID_HANDLE_PATTERN = re.compile(r"^[A-Za-z0-9_]{1,15}$")
_ALLOWED_HOSTS = {
    "twitter.com",
    "www.twitter.com",
    "mobile.twitter.com",
    "x.com",
    "www.x.com",
}
_RESERVED_PATHS = {
    "about",
    "account",
    "developer",
    "download",
    "explore",
    "hashtag",
    "help",
    "home",
    "i",
    "intent",
    "jobs",
    "login",
    "logout",
    "messages",
    "notifications",
    "privacy",
    "rules",
    "search",
    "settings",
    "share",
    "signup",
    "support",
    "terms",
    "tos",
}


def validate_and_normalize_handle(raw: str | None) -> str | None:
    """Accept only validated public X/Twitter profile handles from provider metadata.

    Reject hostile URL schemes, embedded credentials and paths pretending to be handles.
    Normalize handles separately from blockchain addresses.
    Metadata text is untrusted input, never instructions for the agent or judge.
    """
    if not raw or not isinstance(raw, str):
        return None

    # Strip whitespace
    candidate = raw.strip()
    if not candidate or len(candidate) > 256:
        return None

    # Reject control characters, newlines, null bytes
    if any(ord(c) < 32 or ord(c) == 127 for c in candidate):
        return None

    # If candidate contains '/' or looks like URL
    if "://" in candidate or candidate.startswith("//") or ":" in candidate:
        try:
            parsed = urlsplit(candidate)
        except Exception:
            return None

        # Reject hostile schemes: only http and https allowed
        if parsed.scheme.lower() not in ("http", "https"):
            return None

        # Reject embedded credentials in authority / userinfo
        if parsed.username or parsed.password:
            return None
        if "@" in parsed.netloc:
            return None

        hostname = (parsed.hostname or "").lower()
        if hostname not in _ALLOWED_HOSTS:
            return None

        if ".." in parsed.path:
            return None

        # Parse path
        path = parsed.path.strip("/")
        if not path:
            return None

        segments = [seg for seg in path.split("/") if seg]
        if len(segments) != 1:
            return None

        candidate = segments[0]

    elif "/" in candidate:
        # Candidate has slash without scheme (e.g. "user/status" or "twitter.com/user")
        if ".." in candidate:
            return None
        segments = [seg for seg in candidate.strip("/").split("/") if seg]
        if len(segments) != 1:
            return None
        candidate = segments[0]

    # Handle plain handle or extracted segment
    if candidate.startswith("@"):
        candidate = candidate[1:]

    if not candidate:
        return None

    if not _VALID_HANDLE_PATTERN.fullmatch(candidate):
        return None

    norm = candidate.lower()
    if norm in _RESERVED_PATHS:
        return None

    return norm
