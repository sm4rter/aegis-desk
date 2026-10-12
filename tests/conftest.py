import os
import socket

import pytest

from config import load_config


def _live_tests_enabled() -> bool:
    """Resolve the live-tests opt-in from config.validation.live_tests_env."""
    try:
        cfg = load_config("config.yaml", env={"PAPER_TRADING": "true"})
        env_name = cfg.validation.live_tests_env
    except Exception:
        env_name = "AEGIS_LIVE_TESTS"
    return os.environ.get(env_name, "") == "1"


@pytest.fixture(autouse=True)
def guard_network_sockets(monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest) -> None:
    """Default-deny network guard ensuring build-time tests never make external connections."""
    if "live" in request.keywords:
        if not _live_tests_enabled():
            pytest.skip("live tests disabled (set the configured live_tests_env var to 1)")
        return

    orig_connect = socket.socket.connect

    def blocked_connect(self: socket.socket, *args: object, **kwargs: object) -> None:
        # Allow loopback sockets (e.g. inter-process or test servers if any)
        if args and isinstance(args[0], tuple) and len(args[0]) >= 2:
            host = args[0][0]
            if host in ("127.0.0.1", "localhost", "::1"):
                orig_connect(self, *args, **kwargs)  # type: ignore[arg-type]
                return
        raise RuntimeError(
            "Build-time tests are offline: network access is prohibited by [[I-NETWORK-BOUNDARY]]."
        )

    monkeypatch.setattr(socket.socket, "connect", blocked_connect)
