from decimal import Decimal
from unittest.mock import AsyncMock

import pytest

from config import load_config
from models.contracts import (
    Candidate,
    ExecutionResult,
    ExecutionStatus,
    JudgeVerdict,
    MarketResult,
    Network,
    OperationalReason,
    PriceMark,
    Quote,
    VolumeShape,
)
from models.interfaces import Pipeline as PipelineProtocol
from models.schemas import NormalizedToken
from pipeline import Pipeline


@pytest.fixture
def dummy_token() -> NormalizedToken:
    return NormalizedToken(
        network=Network.solana,
        address="So11111111111111111111111111111111111111112",
        ticker="SOL",
        name="Solana",
        pool_address="pool1",
        dex_id="raydium",
        quote_token_address="USDC",
        source="geckoterminal",
        created_at_ts=1000,
        age_minutes=60.0,
        liquidity_usd=10000.0,
        market_cap_usd=50000.0,
        volume_24h_usd=20000.0,
        volume_5m_usd=500.0,
        price_usd=10.0,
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


@pytest.fixture
def dummy_candidate(dummy_token: NormalizedToken) -> Candidate:
    return Candidate(
        token=dummy_token,
        social=None,
        social_verified=True,
        verdict=JudgeVerdict(
            token_address=dummy_token.address,
            concentration_exit_risk_prob=0.1,
            momentum_already_spent_prob=0.1,
            volume_shape=VolumeShape.crowd,
            volume_shape_prob=0.8,
            account_authenticity_score=5.0,
            composite_alpha_score=8.0,
            pass_verdict=True,
        ),
        momentum_score=5.0,
        safety_score=9.0,
        social_score=0.0,
        composite=7.0,
        evidence_ts=1000,
    )


@pytest.mark.asyncio
async def test_pipeline_conforms_to_protocol() -> None:
    config = load_config("config.yaml")
    book = AsyncMock()
    pipe = Pipeline(config=config, book=book)
    assert isinstance(pipe, PipelineProtocol)


@pytest.mark.asyncio
async def test_pipeline_scan_and_enter(dummy_candidate: Candidate) -> None:
    config = load_config("config.yaml")
    book = AsyncMock()
    book.has_active_position.return_value = False
    book.benched_among.return_value = set()
    book.try_reserve_position.return_value = True

    # Intent mock
    intent = AsyncMock()
    intent.id = 101
    book.prepare_intent.return_value = intent

    route_provider = AsyncMock()
    quote = Quote(
        network=Network.solana,
        address=dummy_candidate.token.address,
        side="BUY",
        input_raw=30000000,
        output_raw=3000000000,
        decimals=9,
        min_output_raw=2970000000,
        price_impact_pct=0.1,
        source_price=Decimal("10.0"),
        reference_price=Decimal("10.0"),
        network_fee_native=Decimal("0.0001"),
        embedded_fee_pct=0.25,
        slippage_bps=100,
        source_ts=1000,
        expiry_ts=int(1e12),
        route_identity="jupiter",
    )
    rev_quote = quote.model_copy(update={"side": "SELL"})
    route_provider.quote.side_effect = [quote, rev_quote]

    from unittest.mock import MagicMock

    from models.contracts import SizingProposal, SizingResult

    sizer = MagicMock()
    sizer.propose.return_value = SizingProposal(
        provisional_notional_usd=Decimal("30.0"),
        provisional_input_raw=30000000,
        source_ts=1000,
    )
    sizer.calculate.return_value = SizingResult(
        passed=True,
        final_notional_usd=Decimal("150.0"),
        input_raw=30000000,
        token_decimals=9,
        reserve_usd=Decimal("150.0"),
        max_round_trip_cost_usd=Decimal("5.0"),
        effective_entry_slippage_bps=100,
    )

    price_feed = AsyncMock()
    price_feed.mark.return_value = AsyncMock(
        mark=PriceMark(
            price=Decimal("10.0"),
            liquidity_usd=Decimal("10000.0"),
            native_usd=Decimal("150.0"),
            source_ts=1000,
            fetched_ts=1000,
            source="test",
        )
    )

    executor = AsyncMock()
    exec_res = ExecutionResult(
        status=ExecutionStatus.CONFIRMED,
        signature="paper_tx_101",
    )
    executor.execute.return_value = exec_res

    pipe = Pipeline(
        config=config,
        book=book,
        route_provider=route_provider,
        price_feed=price_feed,
        executor=executor,
        sizer=sizer,
    )
    from unittest.mock import MagicMock

    pipe.clock = MagicMock()
    pipe.clock.now.return_value = 1000

    res = await pipe.enter(dummy_candidate)
    assert res.status == ExecutionStatus.CONFIRMED
    book.try_reserve_position.assert_called_once()
    book.prepare_intent.assert_called_once()
    executor.execute.assert_called_once()


@pytest.mark.asyncio
async def test_scan_refuses_to_run_without_judge() -> None:
    book = AsyncMock()
    book.has_active_position.return_value = False
    discovery = AsyncMock(return_value=[])
    pipe = Pipeline(config=load_config("config.yaml"), book=book, discovery_source=discovery)

    res = await pipe.scan_once()

    assert res.selected is None
    assert res.summary == {"status": "judge_unavailable"}
    discovery.assert_not_called()


@pytest.mark.asyncio
async def test_enter_refuses_live_mode_until_real_balances_exist(
    dummy_candidate: Candidate,
) -> None:
    config = load_config("config.yaml")
    mode = config.mode.model_copy(update={"paper_trading": False})
    book = AsyncMock()
    executor = AsyncMock()
    pipe = Pipeline(config=config.model_copy(update={"mode": mode}), book=book, executor=executor)

    res = await pipe.enter(dummy_candidate)

    assert res.status == ExecutionStatus.NOT_SUBMITTED
    assert res.reason == OperationalReason.untrusted_bankroll
    book.try_reserve_position.assert_not_called()
    executor.execute.assert_not_called()


@pytest.mark.asyncio
async def test_enter_refuses_without_real_price_mark(dummy_candidate: Candidate) -> None:
    book = AsyncMock()
    book.has_active_position.return_value = False
    price_feed = AsyncMock()
    price_feed.mark.return_value = MarketResult(transient=True)
    route_provider = AsyncMock()
    executor = AsyncMock()
    pipe = Pipeline(
        config=load_config("config.yaml"),
        book=book,
        price_feed=price_feed,
        route_provider=route_provider,
        executor=executor,
    )

    res = await pipe.enter(dummy_candidate)

    assert res.status == ExecutionStatus.NOT_SUBMITTED
    assert res.reason == OperationalReason.stale_price
    route_provider.quote.assert_not_called()
    book.try_reserve_position.assert_not_called()
    executor.execute.assert_not_called()


@pytest.mark.asyncio
async def test_enter_refuses_without_route_quotes(dummy_candidate: Candidate) -> None:
    book = AsyncMock()
    book.has_active_position.return_value = False
    price_feed = AsyncMock()
    price_feed.mark.return_value = MarketResult(
        mark=PriceMark(
            price=Decimal("10.0"),
            liquidity_usd=Decimal("10000.0"),
            native_usd=Decimal("150.0"),
            source_ts=1000,
            fetched_ts=1000,
            source="test",
        )
    )
    executor = AsyncMock()
    pipe = Pipeline(
        config=load_config("config.yaml"),
        book=book,
        price_feed=price_feed,
        executor=executor,
    )

    res = await pipe.enter(dummy_candidate)

    assert res.status == ExecutionStatus.NOT_SUBMITTED
    assert res.reason == OperationalReason.route_unavailable
    book.try_reserve_position.assert_not_called()
    executor.execute.assert_not_called()
