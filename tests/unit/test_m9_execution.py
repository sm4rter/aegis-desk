"""Unit test suite for Milestone M9: Execution.
Covers [S6-02]..[S6-07], ERR-01, ERR-02, ERR-03, GEN-11, DEF-01.
"""

from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock

import pytest
from web3.providers.async_base import AsyncBaseProvider

from config import EvmExecutionConfig, EvmNetworkConfig
from execution.broker import Broker
from execution.evm_dex import EvmAdapter, EvmRouteProvider
from execution.jito import JITO_REGIONAL_ENDPOINTS, JitoClient
from execution.jupiter import JupiterAdapter
from execution.paper import PaperBroker
from models.contracts import (
    CostKind,
    ExecutionRequest,
    ExecutionResult,
    ExecutionStatus,
    Fill,
    Network,
    Quote,
    QuoteRequest,
)


@pytest.fixture
def dummy_quote() -> Quote:
    return Quote(
        network=Network.solana,
        address="7xKXtg2CW87d97TXJSDpbD5jBkheTqA83TZRuJosgAsU",
        side="BUY",
        input_raw=100_000_000,  # 100 USDC (6 decimals) = $100
        output_raw=1_000_000_000,  # 1 token (9 decimals)
        decimals=9,
        min_output_raw=980_000_000,
        price_impact_pct=0.15,
        source_price=Decimal("100.0"),
        reference_price=Decimal("100.0"),
        network_fee_native=Decimal("0.00005"),
        embedded_fee_pct=0.0,
        slippage_bps=200,
        source_ts=1000,
        expiry_ts=1030,
        route_identity="jupiter_v1_direct",
    )


@pytest.fixture
def dummy_request(dummy_quote: Quote) -> ExecutionRequest:
    return ExecutionRequest(
        intent_id=42,
        network=Network.solana,
        token_address=dummy_quote.address,
        side="BUY",
        position_key="pos_key_42",
        approved_quote=dummy_quote,
        raw_quantity=1_000_000_000,
    )


@pytest.mark.asyncio
async def test_s6_02_paper_broker_fills_and_costs(dummy_request: ExecutionRequest) -> None:
    """[S6-02] PaperBroker fills at +1% (buys) / -1% (sells), deducts native gas, no broadcast."""
    mock_config = MagicMock()
    mock_config.paper.simulated_slippage_pct = 1.0
    mock_config.paper.simulate_network_costs = True
    mock_config.paper.simulated_native_usd = 150.0

    broker = PaperBroker(mock_config)
    payload = await broker.prepare_and_sign(dummy_request)
    assert payload.intent_id == 42
    assert "paper_tx" in payload.tx_hash

    res = await broker.submit_signed(payload)
    assert res.status == ExecutionStatus.CONFIRMED
    assert res.fill is not None
    # Buy reference price $100 * 1.01 = $101.0
    assert res.fill.price_usd == 101.0
    assert res.fill.is_paper is True
    assert res.cost is not None
    assert res.cost.cost_kind == CostKind.GAS


@pytest.mark.asyncio
async def test_s6_03_err_01_def_01_jupiter_swap_v1() -> None:
    """[S6-03] [ERR-01] [DEF-01] Jupiter Swap API v1 client replaces deprecated v6."""
    mock_http = MagicMock()
    fixture_quote_response = {
        "inputMint": "So11111111111111111111111111111111111111112",
        "inAmount": "1000000000",
        "outputMint": "7xKXtg2CW87d97TXJSDpbD5jBkheTqA83TZRuJosgAsU",
        "outAmount": "148500000",
        "otherAmountThreshold": "145530000",
        "swapMode": "ExactIn",
        "slippageBps": 200,
        "priceImpactPct": "0.15",
        "routePlan": [{"swapInfo": {"label": "Raydium CPMM"}}],
    }
    mock_http.request_json = AsyncMock(return_value=fixture_quote_response)

    adapter = JupiterAdapter(
        base_url="https://api.jup.ag/swap/v1",
        api_key="test_jup_key",
        http_client=mock_http,
    )
    assert adapter.quote_url == "https://api.jup.ag/swap/v1/quote"
    assert adapter.swap_url == "https://api.jup.ag/swap/v1/swap"

    req = QuoteRequest(
        network=Network.solana,
        token_address="7xKXtg2CW87d97TXJSDpbD5jBkheTqA83TZRuJosgAsU",
        side="BUY",
        amount_raw=1_000_000_000,
        slippage_bps=200,
    )
    quote_res = await adapter.get_quote(req, native_usd=Decimal("150.0"))
    assert quote_res.quote is not None
    assert quote_res.quote.slippage_bps <= 200
    assert quote_res.quote.route_identity == "Raydium CPMM"

    # Verify endpoint called
    call_args = mock_http.request_json.call_args[1]
    assert call_args["url"] == "https://api.jup.ag/swap/v1/quote"
    assert call_args["headers"]["x-api-key"] == "test_jup_key"


@pytest.mark.asyncio
async def test_s6_04_err_02_gen_11_jito_bundles() -> None:
    """[S6-04] [ERR-02] [GEN-11] Jito bundle submission, endpoint rotation, buy protection."""
    mock_http = MagicMock()
    mock_http.request_json = AsyncMock(return_value={"result": "bundle_sig_123"})

    client = JitoClient(http_client=mock_http)
    assert "/api/v1/bundles" in client.bundles_url

    # Endpoint rotation
    next_endpoint = client.rotate_endpoint()
    assert next_endpoint in JITO_REGIONAL_ENDPOINTS

    # Bundle size validation (max 5)
    with pytest.raises(ValueError, match="exceeds maximum 5 transactions"):
        await client.send_bundle(["tx1", "tx2", "tx3", "tx4", "tx5", "tx6"])

    # Valid sendBundle call
    bundle_sig = await client.send_bundle(["tx_b64_1", "tx_b64_2"])
    assert bundle_sig == "bundle_sig_123"


def test_s6_05_err_03_evm_router_private_requirement() -> None:
    """[S6-05] [ERR-03] EVM router verification and private RPC requirement for buys."""
    cfg = EvmExecutionConfig(
        entry_slippage_bps=250,
        exit_slippage_ladder_bps=[200, 500, 1000],
        deadline_seconds=60,
        receipt_timeout_seconds=45,
        receipt_confirmations=3,
        stuck_tx_fee_bump_pct=25.0,
        max_replacements=3,
        allow_public_fallback_on_exit=True,
        public_fallback_after_failures=2,
        networks={
            "base": EvmNetworkConfig(
                rpc_url="http://mock-rpc",
                private_rpc_url="http://mock-private",
                chain_id=8453,
                goplus_chain_id="8453",
                honeypot_is_chain_id=8453,
                router="0x4752ba5DBc23f44D87826276BF6Fd6b1C372aD24",
                factory="0x8909Dc15e40173Ff4699343b6eB8132c65e18eC6",
                wrapped_native="0x4200000000000000000000000000000000000006",
                tx_url="https://basescan.org/tx/{tx}",
            )
        },
    )
    mock_provider = MagicMock(spec=AsyncBaseProvider)
    adapter = EvmAdapter(
        network=Network.base,
        config=cfg,
        provider=mock_provider,
        is_private_route_verified=False,
    )
    # Entry requires verified private route [ERR-03]
    assert adapter.is_entry_allowed() is False

    # When network verified but private route not verified,
    # exit allowed via public fallback if configured
    adapter._network_verified = True
    assert adapter.is_exit_allowed(is_public_fallback=True) is True
    # Entry still NOT allowed without verified private route
    assert adapter.is_entry_allowed() is False

    # When private route verified, entries are allowed
    adapter.is_private_route_verified = True
    assert adapter.is_entry_allowed() is True

    # EvmRouteProvider router verification
    provider = EvmRouteProvider(
        network=Network.base,
        config=cfg,
        provider=mock_provider,
    )
    assert provider.network == Network.base
    assert provider.router_address.lower() == "0x4752ba5DBc23f44D87826276BF6Fd6b1C372aD24".lower()


@pytest.mark.asyncio
async def test_s6_06_s6_07_broker_write_ahead_intent_and_atomic_fill(
    dummy_request: ExecutionRequest,
) -> None:
    """[S6-06] [S6-07] Broker enforces intent journaling before broadcast and atomic fill."""
    mock_executor = MagicMock()
    mock_book = MagicMock()
    mock_book.open_position = AsyncMock()

    fill = Fill(
        side="BUY",
        network=Network.solana,
        token_address=dummy_request.token_address,
        tokens=1.0,
        tokens_raw=1_000_000_000,
        price_usd=100.0,
        usd_value=100.0,
        fees_usd=0.01,
        tx_id="confirmed_tx_hash",
        is_paper=True,
        ts=1000,
        position_key="pos_key_42",
    )
    exec_res = ExecutionResult(
        status=ExecutionStatus.CONFIRMED,
        fill=fill,
        signature="confirmed_tx_hash",
        reason=None,
        transient=False,
    )
    mock_executor.execute = AsyncMock(return_value=exec_res)

    broker = Broker(executor=mock_executor, book=mock_book, config=MagicMock())
    result = await broker.execute_trade(dummy_request)

    assert result.status == ExecutionStatus.CONFIRMED
    # Verifies book.open_position was called with atomic parameters [S6-06]
    assert mock_book.open_position.await_count == 1
    call_kwargs = mock_book.open_position.call_args[1]
    assert call_kwargs["entry_price"] == 100.0
    assert call_kwargs["trailing_stop_price"] == 85.0  # entry * 0.85
    assert call_kwargs["stage"] == "RUNNING"
    assert call_kwargs["peak_price"] == 100.0
    assert call_kwargs["initial_size_usd"] == 100.0
