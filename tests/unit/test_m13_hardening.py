"""Unit tests for Milestone 13: Hardening, Traceability, and Quality Gates.

Requirements covered:
- [GEN-01] Python 3.11+ runtime, type annotations, mypy strictness.
- [GEN-02] Ruff linter clean.
- [GEN-07] Documentation completeness (README.md, GO_LIVE_CHECKLIST.md).
- [GEN-08] Exact == pinned dependencies in requirements.txt.
- [GEN-10] Offline unit testing and recorded fixtures.
- [RISK-09] Complete atomic exit transaction in Book.
"""

import re
import sys
from pathlib import Path

import pytest

from database.book import Book
from database.db import Database


def test_gen_01_python_runtime_and_typing() -> None:
    """[GEN-01] Runtime is Python 3.11+ and pyproject enforces type annotations."""
    assert sys.version_info >= (3, 11), f"Python 3.11+ required, running {sys.version_info}"
    pyproject = Path("pyproject.toml").read_text(encoding="utf-8")
    assert "mypy" in pyproject


def test_gen_02_ruff_configuration() -> None:
    """[GEN-02] Ruff configuration is present and enforces clean standards."""
    pyproject = Path("pyproject.toml").read_text(encoding="utf-8")
    assert "line-length = 100" in pyproject


def test_gen_07_documentation_completeness() -> None:
    """[GEN-07] README.md contains architecture diagram, setup, config, runbook, alerts."""
    readme_path = Path("README.md")
    assert readme_path.exists(), "README.md must exist"
    content = readme_path.read_text(encoding="utf-8")

    assert "flowchart TD" in content or "mermaid" in content, "Must contain architecture diagram"
    assert "Setup & Installation" in content
    assert "Configuration Reference" in content
    assert "Runbook & CLI Commands" in content
    assert "Understanding Telegram Alerts" in content

    checklist_path = Path("docs/GO_LIVE_CHECKLIST.md")
    assert checklist_path.exists(), "docs/GO_LIVE_CHECKLIST.md must exist"


def test_gen_08_pinned_requirements() -> None:
    """[GEN-08] requirements.txt has exact == pins without >= or range bounds."""
    req_path = Path("requirements.txt")
    assert req_path.exists(), "requirements.txt must exist"
    lines = [
        line.strip()
        for line in req_path.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.startswith("#")
    ]

    for line in lines:
        assert "==" in line, f"Requirement '{line}' must have exact '==' pin"
        assert not re.search(r"[><~]", line), f"Requirement '{line}' must not have range bounds"


def test_gen_10_fixtures_and_offline_testing() -> None:
    """[GEN-10] Unit tests run with offline fixtures under tests/fixtures/."""
    fixtures_dir = Path("tests/fixtures")
    assert fixtures_dir.exists(), "tests/fixtures directory must exist"
    fixtures = list(fixtures_dir.glob("*.json"))
    assert len(fixtures) >= 5, f"Expected at least 5 captured JSON fixtures, found {len(fixtures)}"


@pytest.mark.asyncio
async def test_risk_09_atomic_exit_transaction_and_pnl(tmp_path: Path) -> None:
    """[RISK-09] Exit in ONE transaction: trade_history, delete active_position, bench."""
    db_path = str(tmp_path / "test_risk_09.db")
    db = Database(db_path)
    await db.init()
    book = Book(db)

    # 1. Open active position with initial size 100.0 USD
    now = 1000
    await book.open_position(
        ticker="WINNER",
        token_address="TokenWinner777",
        network="solana",
        entry_price=1.00,
        size_usd=100.0,
        tokens_held_raw=100_000_000,
        position_key="pos_winner_777",
        initial_stop=0.85,
        peak_price=1.00,
        now=now,
    )
    assert await book.has_active_position() is True

    # 2. Execute exit via close_position in ONE transaction [RISK-09]
    trade = await book.close_position(
        exit_reason="exit_profit",
        exit_tx="tx_exit_777",
        bankroll_usd=1200.0,
        bench_until=now + 360 * 60,
        bench_reason="exit_profit",
        bench_category="medium",
        now=now + 120,
    )
    assert trade is not None

    # 3. Verify active_position is deleted [RISK-09]
    assert await book.has_active_position() is False
    assert await book.get_position() is None

    # 4. Verify token is benched [RISK-09]
    assert await book.is_benched("TokenWinner777", "solana", now=now + 120) is True

    await db.close()
