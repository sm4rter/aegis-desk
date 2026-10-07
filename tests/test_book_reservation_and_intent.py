from collections.abc import AsyncGenerator
from decimal import Decimal
from pathlib import Path

import pytest

from database.book import Book
from database.db import Database
from models.contracts import (
    Candidate,
    Fill,
    IntentRequest,
    JudgeVerdict,
    Network,
    ReservationRequest,
    SignedIdentity,
    Stage,
    VolumeShape,
)
from models.interfaces import Book as BookProtocol
from models.schemas import NormalizedToken


@pytest.fixture
async def test_db(tmp_path: Path) -> AsyncGenerator[Database, None]:
    db_file = tmp_path / "test_book.db"
    db = Database(str(db_file))
    await db.init()
    yield db
    await db.close()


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
        source="jupiter",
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
        social_verified=False,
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
async def test_book_conforms_to_protocol(test_db: Database) -> None:
    book = Book(test_db)
    assert isinstance(book, BookProtocol)


@pytest.mark.asyncio
async def test_book_try_reserve_position_with_reservation_request_E_RESERVE(
    test_db: Database, dummy_candidate: Candidate
) -> None:
    """[[E-RESERVE]] Book.try_reserve_position() creates id=1 in ENTERING
    with a unique position_key.
    """
    book = Book(test_db)
    req = ReservationRequest(
        candidate=dummy_candidate,
        planned_notional_usd=Decimal("30.00"),
        planned_raw_amount=3000000000,
        peak_price=Decimal("10.00"),
        initial_stop_price=Decimal("8.50"),
        is_paper=True,
        position_key="pos_test_1",
        circuit_baseline_usd=Decimal("1000.00"),
    )

    success = await book.try_reserve_position(req)
    assert success is True

    # Check active_position has id=1, stage=ENTERING, position_key=pos_test_1
    query = "SELECT id, stage, position_key, is_paper FROM active_position WHERE id = 1"
    row = await test_db.fetch_one(query)
    assert row is not None
    assert row["id"] == 1
    assert row["stage"] == "ENTERING"
    assert row["position_key"] == "pos_test_1"
    assert row["is_paper"] == 1

    # Competing reservation loses cleanly
    req_competing = ReservationRequest(
        candidate=dummy_candidate,
        planned_notional_usd=Decimal("50.00"),
        planned_raw_amount=5000000000,
        peak_price=Decimal("10.00"),
        initial_stop_price=Decimal("8.50"),
        is_paper=True,
        position_key="pos_test_2",
        circuit_baseline_usd=Decimal("1000.00"),
    )
    lost = await book.try_reserve_position(req_competing)
    assert lost is False


@pytest.mark.asyncio
async def test_book_intent_lifecycle_and_idempotency_E_INTENT_E_IDEMPOTENCY(
    test_db: Database, dummy_candidate: Candidate
) -> None:
    """[[E-INTENT]] [[E-IDEMPOTENCY]] CREATED -> SUBMITTED -> CONFIRMED,
    exactly one fill applied.
    """
    book = Book(test_db)
    req = ReservationRequest(
        candidate=dummy_candidate,
        planned_notional_usd=Decimal("30.00"),
        planned_raw_amount=3000000000,
        peak_price=Decimal("10.00"),
        initial_stop_price=Decimal("8.50"),
        is_paper=True,
        position_key="pos_intent_test",
        circuit_baseline_usd=Decimal("1000.00"),
    )
    await book.try_reserve_position(req)

    # 1. prepare_intent creates CREATED state
    intent_req = IntentRequest(
        position_key="pos_intent_test",
        side="BUY",
        action="ENTER",
        raw_target=3000000000,
        slippage_bps=100,
        expected_stage=Stage.ENTERING,
        expected_version=1,
        desired_stage=Stage.ENTERING,
    )
    intent = await book.prepare_intent(intent_req)
    assert intent.id is not None
    assert intent.state == "CREATED"
    assert intent.position_key == "pos_intent_test"

    # 2. persist_signed_identity stores signature
    signed_identity = SignedIdentity(
        intent_id=intent.id,
        tx_hash="paper_sig_123",
        fingerprint="fp_123",
        nonce_or_blockhash="bh_123",
        expiry_ts=1030,
    )
    await book.persist_signed_identity(intent.id, signed_identity)

    sql_intent = "SELECT state, signature FROM order_intent WHERE id = ?"
    intent_row = await test_db.fetch_one(sql_intent, (intent.id,))
    assert intent_row is not None
    assert intent_row["signature"] == "paper_sig_123"
    assert intent_row["state"] == "CREATED"

    # 3. mark_submitted transitions state to SUBMITTED
    await book.mark_submitted(intent.id, signed_identity)
    sql_state = "SELECT state FROM order_intent WHERE id = ?"
    intent_row = await test_db.fetch_one(sql_state, (intent.id,))
    assert intent_row is not None
    assert intent_row["state"] == "SUBMITTED"

    # 4. apply_confirmed_fill transitions position to RUNNING and intent to CONFIRMED
    fill = Fill(
        side="BUY",
        network=Network.solana,
        token_address=dummy_candidate.token.address,
        tokens=3.0,
        tokens_raw=3000000000,
        price_usd=10.0,
        usd_value=30.0,
        fees_usd=0.015,
        tx_id="paper_sig_123",
        is_paper=True,
        ts=1005,
        position_key="pos_intent_test",
    )
    applied = await book.apply_confirmed_fill(intent.id, fill)
    assert applied is True

    sql_pos = "SELECT stage, entry_price, size_usd, tokens_held FROM active_position WHERE id = 1"
    pos_row = await test_db.fetch_one(sql_pos)
    assert pos_row is not None
    assert pos_row["stage"] == "RUNNING"
    assert pos_row["entry_price"] == 10.0
    assert pos_row["size_usd"] == 30.0
    assert pos_row["tokens_held"] == 3.0

    # 5. Idempotent: re-applying same intent fill returns False and does not duplicate
    reapplied = await book.apply_confirmed_fill(intent.id, fill)
    assert reapplied is False
