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
async def test_risk_full_sm(risk_config: RiskConfig) -> None:
    book = AsyncMock()
    feed = AsyncMock()
    clock = FakeClock(1000)
    engine = DefaultRiskEngine(book, feed, clock, risk_config)

    # test breakeven
    pos = Position(
        id=1,
        ticker="TST",
        token_address="0x123",
        network=Network.solana,
        opened_at=900,
        entry_price=10.0,
        peak_price=11.0,
        size_usd=100.0,
        tokens_held=10.0,
        trailing_stop_price=7.0,
        stage=Stage.RUNNING,
        stop_policy="INITIAL",
    )
    book.get_position.return_value = pos
    # price is at 12.0 (+20% -> breakeven trigger)
    feed.mark.return_value = MarketResult(
        mark=PriceMark(
            price=Decimal("12.0"),
            liquidity_usd=Decimal("1000.0"),
            native_usd=Decimal("1.0"),
            source_ts=1000,
            fetched_ts=1000,
            source="test",
        )
    )

    await engine.tick()
    book.cas_position.assert_called()
    update = book.cas_position.call_args[0][3]
    assert update.stage == Stage.TP1_HIT
    assert update.trailing_stop_price >= 10.5  # 10.0 * 1.05
    assert update.stop_policy == "BREAKEVEN"

    # Next, we'll write the full execution code!
