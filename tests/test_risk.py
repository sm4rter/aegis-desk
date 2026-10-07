from decimal import Decimal
from unittest.mock import AsyncMock

import pytest

from config import CircuitBreakerConfig, PreflightConfig, RiskConfig
from execution.risk import DefaultRiskEngine
from models.contracts import MarketResult, Network, PriceMark, Stage
from models.schemas import Position
from utils.clock import FakeClock


@pytest.fixture
def risk_config() -> RiskConfig:
    return RiskConfig(
        position_size_pct_of_bankroll=10.0,
        max_position_usd=100.0,
        min_position_usd=10.0,
        max_pool_fraction=0.01,
        native_reserve_usd=50.0,
        max_round_trip_cost_pct=10.0,
        assumed_lp_fee_pct=0.3,
        heartbeat_seconds=5,
        max_price_age_seconds=30,
        blind_exit_after_seconds=300,
        initial_stop_pct=30.0,
        breakeven_trigger_pct=20.0,
        breakeven_stop_pct=5.0,
        trail_trigger_pct=50.0,
        trail_pct=15.0,
        tp2_trigger_pct=100.0,
        tp2_sell_fraction=0.5,
        moonbag_trail_pct=25.0,
        time_stop_minutes=60,
        time_stop_band_pct=5.0,
        liquidity_collapse_pct=50.0,
        circuit_breaker=CircuitBreakerConfig(
            consecutive_losses=3,
            halt_seconds=3600,
            drawdown_pct=10.0,
            drawdown_window_seconds=86400,
        ),
        preflight=PreflightConfig(
            max_price_move_pct=5.0, max_price_impact_pct=5.0, max_liquidity_drop_pct=5.0
        ),
    )


@pytest.mark.asyncio
async def test_risk_initial(risk_config: RiskConfig) -> None:
    # [[R-INITIAL]]
    book = AsyncMock()
    feed = AsyncMock()
    clock = FakeClock(1000)

    engine = DefaultRiskEngine(book, feed, clock, risk_config)

    # Provide an existing RUNNING position with no stop_policy yet (i.e. fresh entry)
    pos = Position(
        id=1,
        ticker="TST",
        token_address="0x123",
        network=Network.solana,
        opened_at=900,
        entry_price=10.0,
        peak_price=10.0,  # Will be set to actual entry_price
        size_usd=100.0,
        tokens_held=10.0,
        trailing_stop_price=0.0,
        stage=Stage.RUNNING,
        stop_policy=None,
    )
    book.get_position.return_value = pos

    # Mark price at 10.0, recent
    mark = PriceMark(
        price=Decimal("10.0"),
        liquidity_usd=Decimal("1000.0"),
        native_usd=Decimal("1.0"),
        source_ts=1000,
        fetched_ts=1000,
        source="test",
    )
    feed.mark.return_value = MarketResult(mark=mark)

    res = await engine.tick()
    assert res.evaluated

    # Engine should CAS update the initial stop and peak
    book.cas_position.assert_called_once()
    args, kwargs = book.cas_position.call_args
    assert args[3].trailing_stop_price == 7.0  # 10.0 * (1 - 0.30)
    assert args[3].stop_policy == "INITIAL"


@pytest.mark.asyncio
async def test_risk_stale_mark(risk_config: RiskConfig) -> None:
    # [[R-STALE]] Stale mark shouldn't raise stops, triggers blind exit if past limit
    book = AsyncMock()
    feed = AsyncMock()
    clock = FakeClock(1000)
    engine = DefaultRiskEngine(book, feed, clock, risk_config)

    pos = Position(
        id=1,
        ticker="TST",
        token_address="0x123",
        network=Network.solana,
        opened_at=900,
        entry_price=10.0,
        peak_price=10.0,
        size_usd=100.0,
        tokens_held=10.0,
        trailing_stop_price=7.0,
        stage=Stage.RUNNING,
        stop_policy="INITIAL",
    )
    book.get_position.return_value = pos

    # 1. Stale mark (age 40 > 30 max_price_age_seconds), blind timer not exceeded
    # The last valid mark was at 960 (so age = 40)
    mark = PriceMark(
        price=Decimal("20.0"),
        liquidity_usd=Decimal("1000.0"),
        native_usd=Decimal("1.0"),
        source_ts=960,
        fetched_ts=960,
        source="test",
    )
    feed.mark.return_value = MarketResult(mark=mark)

    res = await engine.tick()
    assert res.transient
    book.cas_position.assert_not_called()
    book.close_position.assert_not_called()

    # 2. Stale mark (age 310 > 30), blind timer exceeded
    # The blind timer starts from the last valid mark exceeding blind_exit_after_seconds
    mark2 = PriceMark(
        price=Decimal("20.0"),
        liquidity_usd=Decimal("1000.0"),
        native_usd=Decimal("1.0"),
        source_ts=690,
        fetched_ts=690,
        source="test",
    )
    feed.mark.return_value = MarketResult(mark=mark2)

    # Simulate a full protective exit submission via intent
    res2 = await engine.tick()
    assert res2.action_taken == "blind_exit"


@pytest.mark.asyncio
async def test_risk_breakeven(risk_config: RiskConfig) -> None:
    book = AsyncMock()
    feed = AsyncMock()
    clock = FakeClock(1000)
    engine = DefaultRiskEngine(book, feed, clock, risk_config)

    pos = Position(
        id=1,
        ticker="TST",
        token_address="0x123",
        network=Network.solana,
        opened_at=900,
        entry_price=10.0,
        peak_price=10.0,
        size_usd=100.0,
        tokens_held=10.0,
        trailing_stop_price=7.0,
        stage=Stage.RUNNING,
        stop_policy="INITIAL",
    )
    book.get_position.return_value = pos

    # price = 12.0 (20% gain) -> triggers breakeven
    mark = PriceMark(
        price=Decimal("12.0"),
        liquidity_usd=Decimal("1000.0"),
        native_usd=Decimal("1.0"),
        source_ts=1000,
        fetched_ts=1000,
        source="test",
    )
    feed.mark.return_value = MarketResult(mark=mark)

    res = await engine.tick()
    assert res.evaluated

    book.cas_position.assert_called_once()
    args, kwargs = book.cas_position.call_args
    assert args[3].trailing_stop_price == 10.5  # 10.0 * 1.05
    assert args[3].stop_policy == "BREAKEVEN"


@pytest.mark.asyncio
async def test_risk_trail(risk_config: RiskConfig) -> None:
    book = AsyncMock()
    feed = AsyncMock()
    clock = FakeClock(1000)
    engine = DefaultRiskEngine(book, feed, clock, risk_config)

    pos = Position(
        id=1,
        ticker="TST",
        token_address="0x123",
        network=Network.solana,
        opened_at=900,
        entry_price=10.0,
        peak_price=10.5,
        size_usd=100.0,
        tokens_held=10.0,
        trailing_stop_price=10.5,
        stage=Stage.TP1_HIT,
        stop_policy="BREAKEVEN",
    )
    book.get_position.return_value = pos

    # price = 15.0 (50% gain) -> triggers trail
    mark = PriceMark(
        price=Decimal("15.0"),
        liquidity_usd=Decimal("1000.0"),
        native_usd=Decimal("1.0"),
        source_ts=1000,
        fetched_ts=1000,
        source="test",
    )
    feed.mark.return_value = MarketResult(mark=mark)

    res = await engine.tick()
    assert res.evaluated

    book.cas_position.assert_called_once()
    args, kwargs = book.cas_position.call_args
    assert args[3].trailing_stop_price == 12.75  # 15.0 * 0.85 (15% trail)
    assert args[3].stop_policy == "TRAIL"
    assert args[3].peak_price == 15.0


@pytest.mark.asyncio
async def test_risk_tp2_and_moonbag(risk_config: RiskConfig) -> None:
    book = AsyncMock()
    feed = AsyncMock()
    clock = FakeClock(1000)
    engine = DefaultRiskEngine(book, feed, clock, risk_config)

    pos = Position(
        id=1,
        ticker="TST",
        token_address="0x123",
        network=Network.solana,
        opened_at=900,
        entry_price=10.0,
        peak_price=15.0,
        size_usd=100.0,
        tokens_held=10.0,
        tokens_held_raw="10",
        initial_tokens_raw="10",
        trailing_stop_price=12.75,
        stage=Stage.TP1_HIT,
        stop_policy="TRAIL",
        tp2_completed=False,
        entry_liquidity_usd=1000.0,
    )
    book.get_position.return_value = pos

    # price = 20.0 (100% gain) -> triggers tp2
    mark = PriceMark(
        price=Decimal("20.0"),
        liquidity_usd=Decimal("1000.0"),
        native_usd=Decimal("1.0"),
        source_ts=1000,
        fetched_ts=1000,
        source="test",
    )
    feed.mark.return_value = MarketResult(mark=mark)

    res = await engine.tick()
    assert res.evaluated
    assert res.action_taken == "tp2"

    # should prep intent and exit
    book.prepare_intent.assert_called_once()
    req = book.prepare_intent.call_args[0][0]
    assert req.action == "PARTIAL_TP"
    assert req.raw_target == 5  # 10 * 0.5

    book.cas_position.assert_called_once()

    # Now simulate pos after TP2 completed
    pos.tp2_completed = True
    pos.stage = Stage.TP2_HIT
    pos.stop_policy = "MOONBAG"
    pos.tokens_held_raw = "5"
    pos.peak_price = 20.0
    pos.trailing_stop_price = (
        15.0  # From before it dropped to 16, let's say it hit 20 and trailing stop went to 15.
    )
    book.get_position.return_value = pos
    book.cas_position.reset_mock()
    book.prepare_intent.reset_mock()

    # Moonbag trailing stop (25%)
    # peak was 20.0, price jumps to 24.0
    mark = PriceMark(
        price=Decimal("24.0"),
        liquidity_usd=Decimal("1000.0"),
        native_usd=Decimal("1.0"),
        source_ts=1000,
        fetched_ts=1000,
        source="test",
    )
    feed.mark.return_value = MarketResult(mark=mark)

    res2 = await engine.tick()
    assert res2.evaluated
    book.cas_position.assert_called_once()
    args, kwargs = book.cas_position.call_args
    assert args[3].trailing_stop_price == 18.0  # 24.0 * 0.75


@pytest.mark.asyncio
async def test_risk_stop_hit(risk_config: RiskConfig) -> None:
    book = AsyncMock()
    feed = AsyncMock()
    clock = FakeClock(1000)
    engine = DefaultRiskEngine(book, feed, clock, risk_config)

    pos = Position(
        id=1,
        ticker="TST",
        token_address="0x123",
        network=Network.solana,
        opened_at=900,
        entry_price=10.0,
        peak_price=15.0,
        size_usd=100.0,
        tokens_held=10.0,
        tokens_held_raw="10",
        trailing_stop_price=12.75,
        stage=Stage.TP1_HIT,
        stop_policy="TRAIL",
        entry_liquidity_usd=1000.0,
    )
    book.get_position.return_value = pos

    # price drops to 12.0 (< 12.75 trailing stop)
    mark = PriceMark(
        price=Decimal("12.0"),
        liquidity_usd=Decimal("1000.0"),
        native_usd=Decimal("1.0"),
        source_ts=1000,
        fetched_ts=1000,
        source="test",
    )
    feed.mark.return_value = MarketResult(mark=mark)

    res = await engine.tick()
    assert res.evaluated
    assert res.action_taken == "stop"


@pytest.mark.asyncio
async def test_risk_time_stop(risk_config: RiskConfig) -> None:
    book = AsyncMock()
    feed = AsyncMock()
    clock = FakeClock(4600)  # opened_at = 900. 4600 - 900 = 3700 > 3600 (60 mins)
    engine = DefaultRiskEngine(book, feed, clock, risk_config)

    pos = Position(
        id=1,
        ticker="TST",
        token_address="0x123",
        network=Network.solana,
        opened_at=900,
        entry_price=10.0,
        peak_price=10.0,
        size_usd=100.0,
        tokens_held=10.0,
        tokens_held_raw="10",
        trailing_stop_price=7.0,
        stage=Stage.RUNNING,
        stop_policy="INITIAL",
        entry_liquidity_usd=1000.0,
    )
    book.get_position.return_value = pos

    # price = 10.2 (2% gain < 5% band)
    mark = PriceMark(
        price=Decimal("10.2"),
        liquidity_usd=Decimal("1000.0"),
        native_usd=Decimal("1.0"),
        source_ts=4600,
        fetched_ts=4600,
        source="test",
    )
    feed.mark.return_value = MarketResult(mark=mark)

    res = await engine.tick()
    assert res.evaluated
    assert res.action_taken == "time_stop"


@pytest.mark.asyncio
async def test_risk_liquidity_collapse(risk_config: RiskConfig) -> None:
    book = AsyncMock()
    feed = AsyncMock()
    clock = FakeClock(1000)
    engine = DefaultRiskEngine(book, feed, clock, risk_config)

    pos = Position(
        id=1,
        ticker="TST",
        token_address="0x123",
        network=Network.solana,
        opened_at=900,
        entry_price=10.0,
        peak_price=10.0,
        size_usd=100.0,
        tokens_held=10.0,
        tokens_held_raw="10",
        trailing_stop_price=7.0,
        stage=Stage.RUNNING,
        stop_policy="INITIAL",
        entry_liquidity_usd=1000.0,
    )
    book.get_position.return_value = pos

    # price = 10.0, liq = 400 (< 50% of 1000)
    mark = PriceMark(
        price=Decimal("10.0"),
        liquidity_usd=Decimal("400.0"),
        native_usd=Decimal("1.0"),
        source_ts=1000,
        fetched_ts=1000,
        source="test",
    )
    feed.mark.return_value = MarketResult(mark=mark)

    res = await engine.tick()
    assert res.evaluated
    assert res.action_taken == "liquidity_collapse"
