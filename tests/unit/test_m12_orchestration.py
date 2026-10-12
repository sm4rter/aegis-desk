"""Unit tests for Milestone 12: Orchestration, Supervisor, and CLI.

Requirements covered:
- [CB-05] Task supervisor with capped backoff, emergency alerts, and CancelledError propagation.
- [CB-06] SIGINT/SIGTERM shutdown, Telegram queue draining, DB flush, session teardown,
          position persistence vs --flatten-on-exit.
- [CB-07] Paper mode defaults.
- [GEN-03] asyncio.TaskGroup-based orchestration.
- [GEN-06] CLI flags: --once, --paper, --selftest, --reset-freeze, --max-cycles N,
          --flatten-on-exit, --halt.
Defects verified:
- DEF-02 Supervisor un-injected clock fixed.
- DEF-08 Pipeline enter() typed ExecutionResult fixed.
"""

import asyncio
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest

from config import AppConfig, load_config
from database.book import Book
from database.db import Database
from execution.supervisor import Supervisor
from main import main, parse_args, run_reset_freeze, run_selftest, run_trading_desk
from models.contracts import (
    Candidate,
    ExecutionResult,
    ExecutionStatus,
    Network,
)
from models.schemas import NormalizedToken
from pipeline import Pipeline
from utils.clock import FakeClock


@pytest.fixture
def test_config(tmp_path: Path) -> AppConfig:
    cfg = load_config(
        "config.yaml",
        env={
            "PAPER_TRADING": "true",
            "DATABASE_PATH": str(tmp_path / "test_m12.db"),
        },
    )
    return cfg


# ============================================================================
# [CB-05] & DEF-02: Supervisor Unit Tests
# ============================================================================


class ImmediateClock:
    def __init__(self, start: int = 1000) -> None:
        self._now = start

    def now(self) -> int:
        return self._now

    def monotonic(self) -> float:
        return float(self._now)

    async def sleep(self, seconds: float) -> None:
        self._now += int(seconds)


@pytest.mark.asyncio
async def test_supervisor_clock_injection_def_02() -> None:
    """[CB-05] DEF-02 Supervisor uses injected Clock, not time.time()."""
    clock = FakeClock(1_000, initial_monotonic=1_000.0)
    supervisor = Supervisor(clock=clock)

    # 1. Heartbeat uses clock
    supervisor.heartbeat("task_alpha")
    assert supervisor.heartbeats["task_alpha"] == 1_000.0
    assert supervisor.is_alive("task_alpha", timeout=5.0)

    # 2. Advance clock past timeout
    clock.advance(10.0)
    assert not supervisor.is_alive("task_alpha", timeout=5.0)

    # 3. Housekeeping uses clock
    supervisor.add_bench("token_xyz", 1_005.0)  # expires at 1005 (now is 1010)
    supervisor.add_bench("token_abc", 1_050.0)  # expires at 1050
    supervisor.housekeeping()
    assert "token_xyz" not in supervisor.benches
    assert "token_abc" in supervisor.benches


@pytest.mark.asyncio
async def test_supervisor_cancelled_error_always_propagates() -> None:
    """[CB-05] CancelledError ALWAYS propagates immediately from supervised task."""
    clock = ImmediateClock(1000)
    supervisor = Supervisor(clock=clock)

    async def cancelling_task() -> None:
        raise asyncio.CancelledError()

    with pytest.raises(asyncio.CancelledError):
        await supervisor.run_supervised("canceller", cancelling_task)


@pytest.mark.asyncio
async def test_supervisor_bounded_restart_and_emergency_alert() -> None:
    """[CB-05] Supervisor restarts with capped backoff, sends alerts, and enforces max restarts."""
    clock = ImmediateClock(1000)
    alerts_sent: list[str] = []

    async def mock_alerter(msg: str) -> None:
        alerts_sent.append(msg)

    supervisor = Supervisor(clock=clock, alerter=mock_alerter)

    runs = 0

    async def failing_task() -> None:
        nonlocal runs
        runs += 1
        raise ValueError(f"Crash number {runs}")

    # Should attempt up to max_restarts=3, then abort
    with pytest.raises(RuntimeError) as exc_info:
        await supervisor.run_supervised(
            "flaky_task",
            failing_task,
            max_restarts=3,
            initial_backoff=1.0,
            max_backoff=5.0,
            backoff_factor=2.0,
        )

    assert "exceeded max restarts" in str(exc_info.value)
    # Task executed initial + 3 restarts = 4 runs total
    assert runs == 4
    # Alerts were emitted on each failure
    assert len(alerts_sent) == 4
    assert any("flaky_task" in a for a in alerts_sent)


@pytest.mark.asyncio
async def test_supervisor_successful_task_after_restart() -> None:
    """[CB-05] Supervisor successfully continues if task recovers within max restarts."""
    clock = ImmediateClock(1000)
    supervisor = Supervisor(clock=clock)

    attempts = 0

    async def recovering_task() -> None:
        nonlocal attempts
        attempts += 1
        if attempts < 2:
            raise ConnectionResetError("Transient network blip")

    await supervisor.run_supervised("recovering_task", recovering_task, max_restarts=3)
    assert attempts == 2
    assert supervisor.restart_counts["recovering_task"] == 1


# ============================================================================
# [DEF-08]: Pipeline Execution Result Typing
# ============================================================================


@pytest.mark.asyncio
async def test_pipeline_enter_returns_typed_execution_result_def_08(tmp_path: Path) -> None:
    """DEF-08 Pipeline.enter() returns typed ExecutionResult with no Any-return error."""
    cfg = load_config("config.yaml", env={"PAPER_TRADING": "true"})
    db = Database(str(tmp_path / "def08.db"))
    await db.init()
    book = Book(db)

    pipeline = Pipeline(
        config=cfg,
        book=book,
        executor=None,  # No executor configured
    )

    token = NormalizedToken(
        network=Network.solana,
        address="TokenABC11111111111111111111111111111111111",
        ticker="ABC",
        name="Token ABC",
        pool_address="pool1",
        dex_id="raydium",
        quote_token_address="USDC",
        source="geckoterminal",
        created_at_ts=1000,
        age_minutes=60.0,
        liquidity_usd=50000.0,
        market_cap_usd=100000.0,
        volume_24h_usd=20000.0,
        volume_5m_usd=500.0,
        price_usd=1.0,
        price_change_5m=0.01,
        price_change_1h=0.05,
        price_change_24h=0.10,
        buys_5m=10,
        sells_5m=5,
        buys_1h=50,
        sells_1h=25,
        buys_24h=200,
        sells_24h=100,
        tx_count_24h=300,
        buy_sell_imbalance_5m=0.33,
        buy_sell_imbalance_1h=0.33,
        buy_sell_imbalance_24h=0.33,
    )
    from models.contracts import JudgeVerdict, VolumeShape

    candidate = Candidate(
        token=token,
        social=None,
        social_verified=True,
        verdict=JudgeVerdict(
            token_address=token.address,
            concentration_exit_risk_prob=0.1,
            momentum_already_spent_prob=0.1,
            volume_shape=VolumeShape.crowd,
            volume_shape_prob=0.8,
            account_authenticity_score=5.0,
            composite_alpha_score=8.0,
            pass_verdict=True,
        ),
        momentum_score=8.0,
        safety_score=9.0,
        social_score=8.5,
        composite=8.5,
        evidence_ts=1000,
    )

    result = await pipeline.enter(candidate)
    assert isinstance(result, ExecutionResult)
    assert result.status == ExecutionStatus.NOT_SUBMITTED
    await db.close()


# ============================================================================
# [CB-06] & [GEN-03]: Signal Handling, Shutdown & Flatten
# ============================================================================


@pytest.mark.asyncio
async def test_desk_runs_once_and_exits_cleanly(tmp_path: Path) -> None:
    """[GEN-06] [GEN-03] Desk completes exactly 1 cycle with --once and exits cleanly."""
    db_path = str(tmp_path / "desk_once.db")
    cfg = load_config(
        "config.yaml",
        env={
            "PAPER_TRADING": "true",
            "DATABASE_PATH": db_path,
        },
    )

    fake_discovery = MagicMock()
    fake_discovery.get_pools = AsyncMock(return_value=[])

    # Run with once=True
    await run_trading_desk(
        cfg,
        once=True,
        discovery_source=fake_discovery,
    )

    # Verify DB closed cleanly and is valid
    db = Database(db_path)
    await db.init()
    assert db.read_conn is not None
    async with db.read_conn.execute("PRAGMA integrity_check;") as cur:
        row = await cur.fetchone()
        assert row is not None and row[0] == "ok"
    await db.close()


@pytest.mark.asyncio
async def test_cb_06_open_position_persisted_and_alerted_on_shutdown(tmp_path: Path) -> None:
    """[CB-06] Shutdown with open position keeps position in DB and sends warning alert."""
    db_path = str(tmp_path / "persist_pos.db")
    cfg = load_config("config.yaml", env={"DATABASE_PATH": db_path})
    cfg.runtime.db_path = db_path

    db = Database(db_path)
    await db.init()
    book = Book(db)

    # Open an active position
    await book.open_position(
        ticker="TEST",
        token_address="TokenPos123",
        network="solana",
        entry_price=1.25,
        size_usd=50.0,
        tokens_held_raw=40_000_000_000,
        position_key="pos_test_123",
        initial_stop=1.10,
        peak_price=1.25,
        now=1000,
    )
    await db.close()

    mock_alerter = MagicMock()
    mock_alerter.start_worker = AsyncMock()
    mock_alerter.stop_worker = AsyncMock()
    mock_alerter.drain = AsyncMock()
    mock_alerter.enqueue_emergency = AsyncMock()

    # Run 1 cycle without flatten_on_exit
    await run_trading_desk(
        cfg,
        once=True,
        flatten_on_exit=False,
        alerter=mock_alerter,
    )

    # 1. Position remains persisted in DB [CB-06]
    db2 = Database(db_path)
    await db2.init()
    book2 = Book(db2)
    pos = await book2.get_position()
    assert pos is not None
    assert pos.ticker == "TEST"
    await db2.close()

    # 2. Alert emitted that monitoring stopped while position is open [CB-06]
    mock_alerter.enqueue_emergency.assert_called_once()
    alert_text = mock_alerter.enqueue_emergency.call_args[0][0]
    assert "remains OPEN" in alert_text
    assert "TEST" in alert_text


@pytest.mark.asyncio
async def test_cb_06_flatten_on_exit_closes_active_position(tmp_path: Path) -> None:
    """[CB-06] Shutdown with --flatten-on-exit exits open position before stopping."""
    db_path = str(tmp_path / "flatten_pos.db")
    cfg = load_config("config.yaml", env={"DATABASE_PATH": db_path})
    cfg.runtime.db_path = db_path

    db = Database(db_path)
    await db.init()
    book = Book(db)

    # Open an active position
    await book.open_position(
        ticker="FLATTEN_ME",
        token_address="TokenFlatten456",
        network="solana",
        entry_price=2.00,
        size_usd=100.0,
        tokens_held_raw=50_000_000_000,
        position_key="pos_flatten_456",
        initial_stop=1.80,
        peak_price=2.00,
        now=2000,
    )
    await db.close()

    # Run with flatten_on_exit=True
    await run_trading_desk(
        cfg,
        once=True,
        flatten_on_exit=True,
    )

    # Position should now be closed in DB
    db2 = Database(db_path)
    await db2.init()
    book2 = Book(db2)
    assert not await book2.has_active_position()
    assert await book2.get_position() is None
    await db2.close()


# ============================================================================
# [GEN-06] & [CB-02]: CLI Flags, Selftest, and Reset Freeze
# ============================================================================


@pytest.mark.asyncio
async def test_cli_selftest_offline_passes(tmp_path: Path) -> None:
    """[GEN-06] --selftest in offline mode validates config and database integrity."""
    db_path = str(tmp_path / "selftest.db")
    cfg = load_config("config.yaml", env={"DATABASE_PATH": db_path})
    cfg.runtime.db_path = db_path

    # Run selftest offline
    passed = await run_selftest(cfg, offline=True, json_output=False)
    assert passed is True


@pytest.mark.asyncio
async def test_cb_02_reset_freeze_requires_confirmation_phrase(tmp_path: Path) -> None:
    """[CB-02] --reset-freeze requires exact confirmation phrase 'I_CONFIRM_RESET_FREEZE'."""
    db_path = str(tmp_path / "freeze_test.db")
    cfg = load_config("config.yaml", env={"DATABASE_PATH": db_path})
    cfg.runtime.db_path = db_path

    db = Database(db_path)
    await db.init()
    book = Book(db)

    # Artificially freeze the book
    now = 100_000
    await book.record_equity_snapshot(1000.0, ts=now - 3600)
    await book.record_equity_snapshot(850.0, ts=now)  # 15% drawdown
    frozen = await book.evaluate_drawdown_breaker(850.0, now=now, drawdown_threshold_pct=10.0)
    assert frozen is True
    assert await book.is_frozen() is True
    await db.close()

    # 1. Invalid confirmation phrase fails
    res_fail = await run_reset_freeze(cfg, confirmation_phrase="WRONG_PHRASE")
    assert res_fail is False

    # Verify still frozen
    db_check = Database(db_path)
    await db_check.init()
    book_check = Book(db_check)
    assert await book_check.is_frozen() is True
    await db_check.close()

    # 2. Correct confirmation phrase clears freeze
    res_ok = await run_reset_freeze(cfg, confirmation_phrase=cfg.runtime.reset_circuit_ack)
    assert res_ok is True

    # Verify freeze cleared
    db_check2 = Database(db_path)
    await db_check2.init()
    book_check2 = Book(db_check2)
    assert await book_check2.is_frozen() is False
    await db_check2.close()


def test_cli_args_parsing() -> None:
    """[GEN-06] CLI argument parser supports all required flags."""
    args = parse_args(["--once", "--paper", "--max-cycles", "5", "--flatten-on-exit"])
    assert args.once is True
    assert args.paper is True
    assert args.max_cycles == 5
    assert args.flatten_on_exit is True

    args_test = parse_args(["--selftest", "--json", "--offline"])
    assert args_test.selftest is True
    assert args_test.json is True
    assert args_test.offline is True

    args_freeze = parse_args(["--reset-freeze", "--confirm-phrase", "I_CONFIRM_RESET_FREEZE"])
    assert args_freeze.reset_freeze is True
    assert args_freeze.confirm_phrase == "I_CONFIRM_RESET_FREEZE"

    args_halt = parse_args(["--halt"])
    assert args_halt.halt is True


def test_cli_halt_flag_exits_cleanly() -> None:
    """[GEN-06] --halt exits immediately with code 0."""
    with pytest.raises(SystemExit) as exc:
        main(["--halt"])
    assert exc.value.code == 0
