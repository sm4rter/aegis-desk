from decimal import Decimal
from unittest.mock import AsyncMock

import pytest

from config import AppConfig
from execution.executor import Executor, PaperExecutor
from models.contracts import (
    ExecutionRequest,
    ExecutionResult,
    ExecutionStatus,
    Network,
    OperationalReason,
    Quote,
    SignedIdentity,
    SignedPayload,
    Stage,
)
from models.interfaces import ExecutionAdapters
from models.interfaces import Executor as ExecutorProtocol

pytestmark = pytest.mark.execution_contract


@pytest.fixture
def test_app_config() -> AppConfig:
    from config import load_config

    return load_config("config.yaml")


@pytest.fixture
def dummy_quote() -> Quote:
    return Quote(
        network=Network.solana,
        address="So11111111111111111111111111111111111111112",
        side="BUY",
        input_raw=30000000,
        output_raw=3000000000,  # 3 tokens
        decimals=9,
        min_output_raw=2970000000,
        price_impact_pct=0.2,
        source_price=Decimal("10.0"),
        reference_price=Decimal("10.0"),
        network_fee_native=Decimal("0.0001"),
        embedded_fee_pct=0.25,
        slippage_bps=100,
        source_ts=1000,
        expiry_ts=1030,
        route_identity="jupiter_v6_route",
    )


@pytest.fixture
def dummy_request(dummy_quote: Quote) -> ExecutionRequest:
    return ExecutionRequest(
        intent_id=42,
        position_key="pos_exec_test",
        network=Network.solana,
        token_address=dummy_quote.address,
        side="BUY",
        raw_quantity=3000000000,
        approved_quote=dummy_quote,
        is_emergency=False,
        expected_stage=Stage.ENTERING,
        expected_version=1,
    )


def _live_mode(config: AppConfig) -> AppConfig:
    """Facade ordering tests exercise the live submission path with mocked adapters."""
    mode = config.mode.model_copy(update={"paper_trading": False})
    return config.model_copy(update={"mode": mode})


def test_paper_executor_conforms_to_protocol(test_app_config: AppConfig) -> None:
    pe = PaperExecutor(test_app_config)
    assert isinstance(pe, ExecutionAdapters)


def test_executor_facade_conforms_to_protocol(test_app_config: AppConfig) -> None:
    pe = PaperExecutor(test_app_config)
    mock_journal = AsyncMock()
    executor = Executor(adapters=pe, journal=mock_journal, config=test_app_config)
    assert isinstance(executor, ExecutorProtocol)


@pytest.mark.asyncio
async def test_paper_executor_prepare_and_sign_synthetic_identity_E_PAPER(
    test_app_config: AppConfig, dummy_request: ExecutionRequest
) -> None:
    """[[E-PAPER]] Derives stable synthetic tx identity without invoking
    a broadcast transport or signer.
    """
    pe = PaperExecutor(test_app_config)
    signed = await pe.prepare_and_sign(dummy_request)

    assert isinstance(signed, SignedPayload)
    assert signed.intent_id == 42
    assert signed.network == Network.solana
    assert "paper_tx_42" in signed.tx_hash
    assert signed.blockhash_or_nonce_valid is True
    assert signed.route_identity == "jupiter_v6_route"


@pytest.mark.asyncio
async def test_paper_executor_buy_and_sell_slippage_and_pricing_E_PAPER(
    test_app_config: AppConfig, dummy_request: ExecutionRequest, dummy_quote: Quote
) -> None:
    """[[E-PAPER]] BUY fill price = reference * (1 + simulated_slippage_pct/100).
    SELL fill price = reference * (1 - simulated_slippage_pct/100).
    usd_value = quantity * fill price; slippage is embedded, not booked as fee.
    """
    pe = PaperExecutor(test_app_config)

    # 1. BUY execution with 1.0% simulated slippage:
    # reference price = 10.0 -> BUY fill price = 10.0 * 1.01 = 10.10
    signed_buy = await pe.prepare_and_sign(dummy_request)
    result_buy = await pe.submit_signed(signed_buy)

    assert result_buy.status == ExecutionStatus.CONFIRMED
    assert result_buy.fill is not None
    assert result_buy.fill.price_usd == pytest.approx(10.10, rel=1e-4)
    assert result_buy.fill.tokens == 3.0
    assert result_buy.fill.tokens_raw == 3000000000
    assert result_buy.fill.usd_value == pytest.approx(30.30, rel=1e-4)
    assert result_buy.fill.is_paper is True

    # 2. SELL execution:
    # reference price = 10.0 -> SELL fill price = 10.0 * 0.99 = 9.90
    sell_quote = dummy_quote.model_copy(update={"side": "SELL"})
    sell_req = dummy_request.model_copy(
        update={"intent_id": 43, "side": "SELL", "approved_quote": sell_quote}
    )

    signed_sell = await pe.prepare_and_sign(sell_req)
    result_sell = await pe.submit_signed(signed_sell)

    assert result_sell.status == ExecutionStatus.CONFIRMED
    assert result_sell.fill is not None
    assert result_sell.fill.price_usd == pytest.approx(9.90, rel=1e-4)
    assert result_sell.fill.usd_value == pytest.approx(29.70, rel=1e-4)


@pytest.mark.asyncio
async def test_executor_facade_mandatory_ordering_I_OWNERSHIP(
    test_app_config: AppConfig, dummy_request: ExecutionRequest
) -> None:
    """[[I-OWNERSHIP]] Mandatory ordering:
    prepare_and_sign -> persist_signed_identity -> mark_submitted -> submit_signed.
    """
    call_log: list[str] = []

    mock_adapters = AsyncMock()
    mock_journal = AsyncMock()

    async def mock_prepare_and_sign(req: ExecutionRequest) -> SignedPayload:
        call_log.append("prepare_and_sign")
        return SignedPayload(
            intent_id=req.intent_id,
            network=req.network,
            tx_hash="fake_hash",
            signed_bytes=b"fake_bytes",
            fingerprint="fake_fp",
            nonce_or_blockhash="101",
            blockhash_or_nonce_valid=True,
            verified_recipients=[],
            route_identity="jupiter",
        )

    async def mock_persist(intent_id: int, signed: SignedIdentity) -> None:
        call_log.append("persist_signed_identity")

    async def mock_mark_submitted(intent_id: int, identity: SignedIdentity) -> None:
        call_log.append("mark_submitted")

    async def mock_submit_signed(payload: SignedPayload) -> ExecutionResult:
        call_log.append("submit_signed")
        return ExecutionResult(status=ExecutionStatus.CONFIRMED, signature="tx_test")

    mock_adapters.prepare_and_sign.side_effect = mock_prepare_and_sign
    mock_adapters.submit_signed.side_effect = mock_submit_signed
    mock_journal.persist_signed_identity.side_effect = mock_persist
    mock_journal.mark_submitted.side_effect = mock_mark_submitted

    executor = Executor(
        adapters=mock_adapters, journal=mock_journal, config=_live_mode(test_app_config)
    )
    result = await executor.execute(dummy_request)

    assert result.status == ExecutionStatus.CONFIRMED
    assert call_log == [
        "prepare_and_sign",
        "persist_signed_identity",
        "mark_submitted",
        "submit_signed",
    ]


@pytest.mark.asyncio
async def test_executor_facade_persistence_failure_blocks_submission_I_OWNERSHIP(
    test_app_config: AppConfig, dummy_request: ExecutionRequest
) -> None:
    """[[I-OWNERSHIP]] A persistence failure prevents submission."""
    mock_adapters = AsyncMock()
    mock_journal = AsyncMock()

    mock_adapters.prepare_and_sign.return_value = SignedPayload(
        intent_id=dummy_request.intent_id,
        network=dummy_request.network,
        tx_hash="fake_hash",
        signed_bytes=b"fake_bytes",
        fingerprint="fake_fp",
        nonce_or_blockhash="101",
        blockhash_or_nonce_valid=True,
        verified_recipients=[],
        route_identity="test_route",
    )
    mock_journal.persist_signed_identity.side_effect = RuntimeError("Disk full / DB locked")

    executor = Executor(
        adapters=mock_adapters, journal=mock_journal, config=_live_mode(test_app_config)
    )
    result = await executor.execute(dummy_request)

    assert result.status == ExecutionStatus.NOT_SUBMITTED
    assert result.reason == OperationalReason.persistence_failed
    # Crucial: submit_signed must NEVER have been called!
    mock_adapters.submit_signed.assert_not_called()
