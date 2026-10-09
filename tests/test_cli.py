import subprocess
import sys

import pytest

pytestmark = pytest.mark.operational


def test_cli_selfcheck_offline_json_flag() -> None:
    """[[CLI-SELFCHECK]] Test selfcheck --offline --json prints JSON output."""
    result = subprocess.run(
        [sys.executable, "main.py", "selfcheck", "--offline", "--json"],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0
    assert "{" in result.stdout
    assert "status" in result.stdout


def test_cli_reset() -> None:
    """[[CLI-RESET]] Test reset clears internal state."""
    result = subprocess.run([sys.executable, "main.py", "reset"], capture_output=True, text=True)
    assert result.returncode == 0
    assert "Resetting state" in result.stdout


def test_cli_exit_watchdog() -> None:
    """[[CLI-EXIT]] Test graceful exit on overload/halt."""
    result = subprocess.run(
        [sys.executable, "main.py", "run", "--watchdog-halt"], capture_output=True, text=True
    )
    assert result.returncode == 1
    assert "Emergency halt" in result.stderr
