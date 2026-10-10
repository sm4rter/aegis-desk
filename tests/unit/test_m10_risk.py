"""Unit test suite for Milestone M10: Risk Engine & Circuit Breakers.

Covers [RISK-01]..[RISK-12], [CB-01]..[CB-04], and brief §8 required scenarios a-h.
"""

from decimal import Decimal
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest

from breakers import DefaultBreaker
from config import CircuitBreakerConfig, PreflightConfig, RiskConfig
from database.book import Book
from database.db import Database
from execution.risk_engine import (
    EXIT_SLIPPAGE_LADDER_BPS,
    RiskEngine,
    execute_exit_with_escalation,
)
from models.contracts import (
    ExecutionRequest,
    ExecutionResult,
    ExecutionStatus,
    ExitReason,
    MarketResult,
    Network,
    PriceMark,
    Quote,
    Stage,
)
from models.schemas import Position
from utils.clock import FakeClock


@pytest.fixture
def v2_risk_config() -> RiskConfig:
    return RiskConfig(
        position_size_pct_of_bankroll=1.5,
        max_position_usd=100.0,
        min_position_usd=5.0,
        max_pool_fraction=0.01,
        native_reserve_usd=5.0,
        max_round_trip_cost_pct=4.0,
        assumed_lp_fee_pct=0.3,
        heartbeat_seconds=5,
        max_price_age_seconds=15,
        blind_exit_after_seconds=60,
        initial_stop_pct=15.0,
        breakeven_trigger_pct=20.0,
        breakeven_stop_pct=2.0,
        trail_trigger_pct=40.0,
        trail_pct=15.0,
        tp2_trigger_pct=100.0,
        tp2_sell_fraction=0.5,
        moonbag_trail_pct=20.0,
        time_stop_minutes=45,
        time_stop_band_pct=5.0,
        liquidity_collapse_pct=50.0,
        circuit_breaker=CircuitBreakerConfig(
            consecutive_losses=3,
            halt_seconds=7200,
            drawdown_pct=10.0,
            drawdown_window_seconds=86400,
        ),
        preflight=PreflightConfig(
            max_price_move_pct=5.0,
            max_price_impact_pct=3.0,
            max_liquidity_drop_pct=20.0,
        ),
    )


@pytest.fixture
def base_position() -> Position:
    return Position(
        id=1,
        ticker="SOLA",
        token_address="7xKXtg2CW87d97TXJSDpbD5jBkheTqA83TZRuJosgAsU",
        network=Network.solana,
        opened_at=1000,
        entry_price=1.0,
        peak_price=1.0,
        size_usd=100.0,
        tokens_held=100.0,
        tokens_held_raw="100000000000",
        initial_tokens_raw="100000000000",
        trailing_stop_price=0.85,
        stage=Stage.RUNNING,
        stop_policy="INITIAL",
        tp2_completed=False,
        entry_liquidity_usd=50000.0,
        position_key="pos_key_m10",
        initial_size_usd=100.0,
        realized_usd=0.0,
        version=1,
    )


def make_mark(price: float, ts: int = 1000, liq: float = 50000.0) -> MarketResult:
    return MarketResult(
        mark=PriceMark(
            price=Decimal(str(price)),
            liquidity_usd=Decimal(str(liq)),
            native_usd=Decimal("150.0"),
            source_ts=ts,
            fetched_ts=ts,
            source="dexscreener",
        )
    )


@pytest.mark.asyncio
async def test_scenario_a_initial_stop_and_bench(
    v2_risk_config: RiskConfig, base_position: Position
) -> None:
    """[RISK-02] [RISK-07] Scenario a: Falls to 0.85 -> stop_loss exit."""
    book = AsyncMock()
    feed = AsyncMock()
    clock = FakeClock(1005)
    engine = RiskEngine(book, feed, clock, v2_risk_config)

    book.get_position.return_value = base_position
    feed.mark.return_value = make_mark(0.85, ts=1005)

    res = await engine.tick()
    assert res.evaluated is True
    assert res.action_taken == "stop"
    assert res.reason == ExitReason.stop_loss

    book.prepare_intent.assert_called_once()
    book.cas_position.assert_called_once()
    assert book.cas_position.call_args[0][3].stage == Stage.EXITING


@pytest.mark.asyncio
async def test_scenario_b_breakeven_stop_ratchet(
    v2_risk_config: RiskConfig, base_position: Position
) -> None:
    """[RISK-03] [RISK-06] Scenario b: Rises to 1.21, falls to 1.02 -> breakeven_stop."""
    book = AsyncMock()
    feed = AsyncMock()
    clock = FakeClock(1010)
    engine = RiskEngine(book, feed, clock, v2_risk_config)

    # 1. Price rises to 1.21 (+21% >= 20% breakeven trigger)
    book.get_position.return_value = base_position
    feed.mark.return_value = make_mark(1.21, ts=1010)

    res1 = await engine.tick()
    assert res1.evaluated is True
    book.cas_position.assert_called_once()
    update = book.cas_position.call_args[0][3]
    # Stop ratchets to entry * 1.02 = 1.02
    assert update.trailing_stop_price == pytest.approx(1.02, rel=1e-4)
    assert update.stage == Stage.TP1_HIT
    assert update.stop_policy == "BREAKEVEN"

    # 2. Update position state and simulate price drop to 1.02
    base_position.stage = Stage.TP1_HIT
    base_position.stop_policy = "BREAKEVEN"
    base_position.trailing_stop_price = 1.02
    base_position.peak_price = 1.21

    feed.mark.return_value = make_mark(1.02, ts=1015)
    clock.advance(5)
    book.cas_position.reset_mock()

    res2 = await engine.tick()
    assert res2.evaluated is True
    assert res2.action_taken == "stop"
    assert res2.reason == ExitReason.breakeven_stop


@pytest.mark.asyncio
async def test_scenario_c_trailing_stop_ratchet(
    v2_risk_config: RiskConfig, base_position: Position
) -> None:
    """[RISK-04] [RISK-06] Scenario c: Rises to 1.45, falls to 1.2325 -> trailing_stop."""
    book = AsyncMock()
    feed = AsyncMock()
    clock = FakeClock(1020)
    engine = RiskEngine(book, feed, clock, v2_risk_config)

    # 1. Price rises to 1.45 (+45% >= 40% trail trigger)
    base_position.stage = Stage.TP1_HIT
    base_position.stop_policy = "BREAKEVEN"
    base_position.trailing_stop_price = 1.02
    book.get_position.return_value = base_position
    feed.mark.return_value = make_mark(1.45, ts=1020)

    res1 = await engine.tick()
    assert res1.evaluated is True
    book.cas_position.assert_called_once()
    update = book.cas_position.call_args[0][3]
    # 1.45 * (1 - 0.15) = 1.2325
    assert update.trailing_stop_price == pytest.approx(1.2325, rel=1e-4)
    assert update.stop_policy == "TRAIL"
    assert update.peak_price == 1.45

    # 2. Price drops to 1.2325 -> trailing_stop triggers
    base_position.stop_policy = "TRAIL"
    base_position.trailing_stop_price = 1.2325
    base_position.peak_price = 1.45
    book.cas_position.reset_mock()
    feed.mark.return_value = make_mark(1.2325, ts=1025)

    res2 = await engine.tick()
    assert res2.evaluated is True
    assert res2.action_taken == "stop"
    assert res2.reason == ExitReason.trailing_stop


@pytest.mark.asyncio
async def test_scenario_d_tp2_half_sale_and_moonbag(
    v2_risk_config: RiskConfig, base_position: Position
) -> None:
    """[RISK-05] [RISK-11] Scenario d: Rises to 2.0 -> half sold once; peak 2.5, drops to 2.0."""
    book = AsyncMock()
    feed = AsyncMock()
    clock = FakeClock(1030)
    engine = RiskEngine(book, feed, clock, v2_risk_config)

    # 1. Price hits 2.0 (100% gain >= 100% TP2 trigger)
    base_position.stage = Stage.TP1_HIT
    base_position.stop_policy = "TRAIL"
    base_position.trailing_stop_price = 1.4
    base_position.peak_price = 1.8
    base_position.tp2_completed = False
    book.get_position.return_value = base_position
    feed.mark.return_value = make_mark(2.0, ts=1030)

    res1 = await engine.tick()
    assert res1.evaluated is True
    assert res1.action_taken == "tp2"

    book.prepare_intent.assert_called_once()
    intent_req = book.prepare_intent.call_args[0][0]
    assert intent_req.action == "PARTIAL_TP"
    assert intent_req.raw_target == 50000000000  # 50% of 100000000000

    # 2. Idempotency: Price sits at 2.0 on multiple heartbeats with tp2_completed=True
    base_position.tp2_completed = True
    base_position.stage = Stage.TP2_HIT
    base_position.stop_policy = "MOONBAG"
    base_position.tokens_held_raw = "50000000000"
    base_position.peak_price = 2.0
    # Moonbag stop = 2.0 * (1 - 0.20) = 1.60
    base_position.trailing_stop_price = 1.60

    book.prepare_intent.reset_mock()
    res_repeat = await engine.tick()
    assert res_repeat.action_taken in (None, "none")
    book.prepare_intent.assert_not_called()

    # 3. Price peaks at 2.5: moonbag stop becomes 2.5 * 0.80 = 2.0
    feed.mark.return_value = make_mark(2.5, ts=1040)
    book.cas_position.reset_mock()
    await engine.tick()
    update = book.cas_position.call_args[0][3]
    assert update.peak_price == 2.5
    assert update.trailing_stop_price == pytest.approx(2.0, rel=1e-4)

    # 4. Price falls to 2.0 -> moonbag exits
    base_position.peak_price = 2.5
    base_position.trailing_stop_price = 2.0
    feed.mark.return_value = make_mark(2.0, ts=1045)
    res_exit = await engine.tick()
    assert res_exit.action_taken == "stop"
    assert res_exit.reason == ExitReason.moonbag_stop


@pytest.mark.asyncio
async def test_scenario_e_time_stop(
    v2_risk_config: RiskConfig, base_position: Position
) -> None:
    """[RISK-08] Scenario e: Flat between 0.97 and 1.03 for 46 min -> time_stop exit."""
    book = AsyncMock()
    feed = AsyncMock()
    # 46 minutes = 2760 seconds after opened_at (1000)
    clock = FakeClock(1000 + 2760)
    engine = RiskEngine(book, feed, clock, v2_risk_config)

    book.get_position.return_value = base_position
    # Price 1.01 (+1% within [-5%, +5%])
    feed.mark.return_value = make_mark(1.01, ts=clock.now())

    res = await engine.tick()
    assert res.evaluated is True
    assert res.action_taken == "time_stop"
    assert res.reason == ExitReason.time_stop


@pytest.mark.asyncio
async def test_scenario_f_restart_mid_position(
    v2_risk_config: RiskConfig, base_position: Position
) -> None:
    """[RISK-06] [RISK-11] Scenario f: Restart mid-position restores state without duplicate TP2."""
    base_position.stage = Stage.TP2_HIT
    base_position.stop_policy = "MOONBAG"
    base_position.tp2_completed = True
    base_position.peak_price = 2.2
    base_position.trailing_stop_price = 1.76

    book = AsyncMock()
    feed = AsyncMock()
    clock = FakeClock(2000)
    engine = RiskEngine(book, feed, clock, v2_risk_config)

    book.get_position.return_value = base_position
    feed.mark.return_value = make_mark(2.1, ts=2000)

    res = await engine.tick()
    assert res.evaluated is True
    assert res.action_taken in (None, "none")
    # No duplicate partial sale prepared
    book.prepare_intent.assert_not_called()


@pytest.mark.asyncio
async def test_scenario_g_liquidity_collapse(
    v2_risk_config: RiskConfig, base_position: Position
) -> None:
    """[RISK-12] Scenario g: Liquidity drops >= 50% -> emergency exit."""
    book = AsyncMock()
    feed = AsyncMock()
    clock = FakeClock(1020)
    engine = RiskEngine(book, feed, clock, v2_risk_config)

    book.get_position.return_value = base_position
    # Entry liq was 50,000; drops to 24,000 (>50% drop)
    feed.mark.return_value = make_mark(1.10, ts=1020, liq=24000.0)

    res = await engine.tick()
    assert res.evaluated is True
    assert res.action_taken == "liquidity_collapse"
    assert res.reason == ExitReason.liquidity_collapse


@pytest.mark.asyncio
async def test_scenario_h_exit_slippage_escalation_ladder() -> None:
    """[RISK-10] Scenario h: Sell fails at 200 bps, retries at 500 then 1000 and succeeds."""
    mock_quote = Quote(
        network=Network.solana,
        address="7xKXtg2CW87d97TXJSDpbD5jBkheTqA83TZRuJosgAsU",
        side="SELL",
        input_raw=100_000_000,
        output_raw=100_000_000,
        decimals=6,
        min_output_raw=98_000_000,
        price_impact_pct=0.1,
        source_price=Decimal("1.0"),
        reference_price=Decimal("1.0"),
        network_fee_native=Decimal("0.00005"),
        embedded_fee_pct=0.0,
        slippage_bps=200,
        source_ts=1000,
        expiry_ts=1030,
        route_identity="jupiter_direct",
    )
    request = ExecutionRequest(
        intent_id=99,
        position_key="pos_key_99",
        network=Network.solana,
        token_address="7xKXtg2CW87d97TXJSDpbD5jBkheTqA83TZRuJosgAsU",
        side="SELL",
        raw_quantity=100_000_000,
        approved_quote=mock_quote,
    )

    calls: list[int] = []

    async def mock_execute(req: ExecutionRequest) -> ExecutionResult:
        slippage = req.approved_quote.slippage_bps
        calls.append(slippage)
        if slippage == 200:
            return ExecutionResult(status=ExecutionStatus.NOT_SUBMITTED, transient=True)
        elif slippage == 500:
            return ExecutionResult(status=ExecutionStatus.NOT_SUBMITTED, transient=True)
        else:
            return ExecutionResult(status=ExecutionStatus.CONFIRMED, signature="sig_1000")

    mock_executor = MagicMock()
    mock_executor.execute = AsyncMock(side_effect=mock_execute)

    res = await execute_exit_with_escalation(
        mock_executor, request, ladder=EXIT_SLIPPAGE_LADDER_BPS
    )

    assert res.status == ExecutionStatus.CONFIRMED
    assert calls == [200, 500, 1000]


@pytest.mark.asyncio
async def test_cb_01_consecutive_losses_and_recovery() -> None:
    """[CB-01] 3 consecutive losses halt for 7200s (2h); positive PnL resets streak."""
    breaker = DefaultBreaker(max_loss=3)
    assert breaker.is_halted() is False

    breaker.record_trade(-10.0, now=1000)
    assert breaker.consecutive_losses == 1
    assert breaker.is_halted() is False

    breaker.record_trade(-5.0, now=1010)
    assert breaker.consecutive_losses == 2
    assert breaker.is_halted() is False

    # Third consecutive loss triggers halt
    breaker.record_trade(-8.0, now=1020)
    assert breaker.consecutive_losses == 3
    assert breaker.is_halted(now=1020) is True
    assert breaker.halted_until == 1020 + 7200

    # Win resets streak
    breaker.record_trade(15.0, now=1030)
    assert breaker.consecutive_losses == 0


@pytest.mark.asyncio
async def test_cb_02_drawdown_breaker_and_reset() -> None:
    """[CB-02] Rolling drawdown >= 10% freezes desk until manual reset."""
    breaker = DefaultBreaker(max_drawdown=10.0, peak=1000.0)
    assert breaker.is_frozen() is False

    # $50 loss on $1000 = 5% drawdown -> no freeze
    breaker.record_trade(-50.0)
    assert breaker.is_frozen() is False

    # Additional $60 loss -> total $110 / $1000 = 11% drawdown -> freeze
    breaker.record_trade(-60.0)
    assert breaker.is_frozen() is True
    assert breaker.is_halted() is True

    # Reset freeze
    breaker.reset_freeze()
    assert breaker.is_frozen() is False


@pytest.mark.asyncio
async def test_cb_04_halt_blocks_entries_only_exits_always_run() -> None:
    """[CB-04] Halt and freeze block ENTRIES only. Exits and monitoring always run."""
    breaker = DefaultBreaker()
    breaker.halted = True
    breaker.frozen = True

    # Exits must never be blocked
    assert breaker.can_exit() is True

    # Entries are blocked
    check = await breaker.entry_allowed()
    assert check.passed is False


@pytest.mark.asyncio
async def test_book_persisted_breakers_and_drawdown(tmp_path: Path) -> None:
    """[CB-01] [CB-02] [CB-03] Database Book persists halt and evaluates 24h rolling drawdown."""
    db_path = str(tmp_path / "test_book_breakers.db")
    db = Database(db_path)
    await db.init()
    book = Book(db)

    # 1. Record snapshots in 24h window
    now = 100_000
    await book.record_equity_snapshot(1000.0, ts=now - 3600)
    await book.record_equity_snapshot(890.0, ts=now)  # 11% drawdown from peak 1000

    frozen = await book.evaluate_drawdown_breaker(
        current_equity=890.0, now=now, drawdown_threshold_pct=10.0
    )
    assert frozen is True
    assert await book.is_frozen() is True

    # Reset freeze
    await book.reset_freeze()
    assert await book.is_frozen() is False
    await db.close()
