import pytest

"""Tests for M9 Solana live adapter against fakes (SPEC §8.4).

Markers:
- [[E-SOL-QUOTE]]
- [[E-SOL-SIGN]]
- [[E-SOL-FEES]]
- [[E-SOL-PRIVATE]]
- [[E-SOL-RETRIES]]
"""

import base64
from decimal import Decimal
from unittest.mock import AsyncMock

from solders.hash import Hash
from solders.instruction import AccountMeta, Instruction
from solders.keypair import Keypair
from solders.message import MessageV0
from solders.pubkey import Pubkey
from solders.system_program import TransferParams, transfer
from solders.transaction import VersionedTransaction

from config import AppConfig, load_config
from execution.solana import (
    JITO_TIP_ACCOUNTS,
    FakeRpcClient,
    SolanaAdapter,
    SolanaRouteProvider,
)
from models.contracts import (
    ExecutionRequest,
    ExecutionResult,
    ExecutionStatus,
    Network,
    OperationalReason,
    Quote,
    QuoteRequest,
    QuoteResult,
    SignedPayload,
    Stage,
)
from models.interfaces import ExecutionAdapters, RouteProvider

pytestmark = pytest.mark.execution_contract


@pytest.fixture
def test_config() -> AppConfig:
    return load_config("config.yaml")


@pytest.fixture
def test_keypair() -> Keypair:
    return Keypair()


@pytest.fixture
def fake_rpc() -> FakeRpcClient:
    return FakeRpcClient()


@pytest.fixture
def dummy_sol_quote(test_keypair: Keypair) -> Quote:
    # Build a valid unsigned transaction payload with a transfer to a verified tip account
    tip_pubkey = Pubkey.from_string(next(iter(JITO_TIP_ACCOUNTS)))
    ix = transfer(
        TransferParams(
            from_pubkey=test_keypair.pubkey(),
            to_pubkey=tip_pubkey,
            lamports=1_000_000,
        )
    )
    msg = MessageV0.try_compile(
        payer=test_keypair.pubkey(),
        instructions=[ix],
        address_lookup_table_accounts=[],
        recent_blockhash=Hash.default(),
    )
    raw_tx = bytes(VersionedTransaction(msg, [test_keypair]))
    b64_payload = base64.b64encode(raw_tx).decode("utf-8")

    return Quote(
        network=Network.solana,
        address="4k3Dyjzvzp8eMZWUXbBCjEvwSkkk59S5iCNLY3QrkX6R",
        side="BUY",
        input_raw=100_000_000,  # 0.1 SOL
        output_raw=5_000_000_000,
        decimals=9,
        min_output_raw=4_900_000_000,
        price_impact_pct=0.15,
        source_price=Decimal("150.0"),
        reference_price=Decimal("150.0"),
        network_fee_native=Decimal("0.001"),
        embedded_fee_pct=0.0,
        slippage_bps=200,
        source_ts=1000,
        expiry_ts=1030,
        route_identity="jupiter_route_raydium",
        unsigned_payload=b64_payload,
    )


@pytest.fixture
def dummy_sol_request(dummy_sol_quote: Quote) -> ExecutionRequest:
    return ExecutionRequest(
        intent_id=101,
        position_key="pos_sol_test_101",
        network=Network.solana,
        token_address=dummy_sol_quote.address,
        side="BUY",
        raw_quantity=5_000_000_000,
        approved_quote=dummy_sol_quote,
        is_emergency=False,
        expected_stage=Stage.ENTERING,
        expected_version=1,
    )


# -------------------------------------------------------------------------
# 1. [[E-SOL-QUOTE]] Route Provider & Jupiter Endpoint Tests
# -------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_solana_route_provider_conforms_to_protocol(test_config: AppConfig) -> None:
    """Verify SolanaRouteProvider implements RouteProvider interface."""
    mock_http = AsyncMock()
    provider = SolanaRouteProvider(config=test_config.execution.solana, http_client=mock_http)
    assert isinstance(provider, RouteProvider)


@pytest.mark.asyncio
async def test_solana_quote_success_E_SOL_QUOTE(test_config: AppConfig) -> None:
    """[[E-SOL-QUOTE]] Fetch Jupiter entry quote, enforcing input/output mint,
    amount, minimum output, price impact, and allowed route identity.
    """
    mock_http = AsyncMock()
    sol_mint = "So11111111111111111111111111111111111111112"
    token_mint = "4k3Dyjzvzp8eMZWUXbBCjEvwSkkk59S5iCNLY3QrkX6R"

    mock_http.request_json.return_value = {
        "inputMint": sol_mint,
        "inAmount": "100000000",
        "outputMint": token_mint,
        "outAmount": "5000000000",
        "otherAmountThreshold": "4900000000",
        "priceImpactPct": "0.15",
        "routePlan": [
            {
                "swapInfo": {
                    "ammKey": "RaydiumPoolKey11111111111111111111111111111",
                    "label": "Raydium",
                    "inputMint": sol_mint,
                    "outputMint": token_mint,
                    "feeAmount": "250000",
                    "feeMint": sol_mint,
                },
                "percent": 100,
            }
        ],
    }

    provider = SolanaRouteProvider(config=test_config.execution.solana, http_client=mock_http)
    req = QuoteRequest(
        network=Network.solana,
        token_address=token_mint,
        side="BUY",
        amount_raw=100000000,
        slippage_bps=200,
    )

    res: QuoteResult = await provider.quote(req, token_decimals=9, native_usd=Decimal("150.0"))

    assert res.quote is not None
    assert res.reason is None
    assert res.transient is False
    assert res.quote.input_raw == 100000000
    assert res.quote.output_raw == 5000000000
    assert res.quote.min_output_raw == 4900000000
    assert res.quote.price_impact_pct == 0.15
    assert "Raydium" in res.quote.route_identity
    assert res.quote.slippage_bps == 200
    assert res.quote.network == Network.solana
    assert res.quote.address == token_mint


@pytest.mark.asyncio
async def test_solana_quote_missing_route_blocks_entry_E_SOL_QUOTE(test_config: AppConfig) -> None:
    """[[E-SOL-QUOTE]] A missing route blocks entry with route_unavailable."""
    mock_http = AsyncMock()
    token_mint = "4k3Dyjzvzp8eMZWUXbBCjEvwSkkk59S5iCNLY3QrkX6R"

    mock_http.request_json.return_value = {
        "inputMint": "So11111111111111111111111111111111111111112",
        "inAmount": "100000000",
        "outputMint": token_mint,
        "outAmount": "0",
        "otherAmountThreshold": "0",
        "priceImpactPct": "0",
        "routePlan": [],
    }

    provider = SolanaRouteProvider(config=test_config.execution.solana, http_client=mock_http)
    req = QuoteRequest(
        network=Network.solana,
        token_address=token_mint,
        side="BUY",
        amount_raw=100000000,
        slippage_bps=200,
    )

    res = await provider.quote(req)
    assert res.quote is None
    assert res.reason == OperationalReason.route_unavailable
    assert res.transient is True


@pytest.mark.asyncio
async def test_solana_quote_excessive_price_impact_blocks_entry_E_SOL_QUOTE(
    test_config: AppConfig,
) -> None:
    """[[E-SOL-QUOTE]] Enforce price-impact cap; excessive price impact blocks entry."""
    mock_http = AsyncMock()
    sol_mint = "So11111111111111111111111111111111111111112"
    token_mint = "4k3Dyjzvzp8eMZWUXbBCjEvwSkkk59S5iCNLY3QrkX6R"

    mock_http.request_json.return_value = {
        "inputMint": sol_mint,
        "inAmount": "100000000",
        "outputMint": token_mint,
        "outAmount": "5000000000",
        "otherAmountThreshold": "4900000000",
        "priceImpactPct": "5.5",
        "routePlan": [{"swapInfo": {"label": "Raydium"}}],
    }

    provider = SolanaRouteProvider(
        config=test_config.execution.solana,
        http_client=mock_http,
        max_price_impact_pct=3.0,
    )
    req = QuoteRequest(
        network=Network.solana,
        token_address=token_mint,
        side="BUY",
        amount_raw=100000000,
        slippage_bps=200,
    )

    res = await provider.quote(req)
    assert res.quote is None
    assert res.reason == OperationalReason.preflight_failed
    assert res.transient is True


@pytest.mark.asyncio
async def test_solana_quote_endpoint_failure_reported_truthfully_E_SOL_QUOTE(
    test_config: AppConfig,
) -> None:
    """[[E-SOL-QUOTE]] The legacy default URL is not proof of present availability;
    endpoint failure must be reported honestly without silently mutating URLs.
    """
    mock_http = AsyncMock()
    token_mint = "4k3Dyjzvzp8eMZWUXbBCjEvwSkkk59S5iCNLY3QrkX6R"
    mock_http.request_json.side_effect = ConnectionError("DNS NXDOMAIN: quote-api.jup.ag")

    provider = SolanaRouteProvider(config=test_config.execution.solana, http_client=mock_http)
    req = QuoteRequest(
        network=Network.solana,
        token_address=token_mint,
        side="BUY",
        amount_raw=100000000,
        slippage_bps=200,
    )

    res = await provider.quote(req)
    assert res.quote is None
    assert res.reason == OperationalReason.route_unavailable
    assert res.transient is True
    assert provider.config.jupiter_api_url == test_config.execution.solana.jupiter_api_url


# -------------------------------------------------------------------------
# 2. [[E-SOL-SIGN]] Transaction Building, Verification & Signing Tests
# -------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_solana_adapter_conforms_to_protocol_and_signs_E_SOL_SIGN(
    test_config: AppConfig,
    test_keypair: Keypair,
    fake_rpc: FakeRpcClient,
    dummy_sol_request: ExecutionRequest,
) -> None:
    """[[E-SOL-SIGN]] Real SDK signing with solders, verifies payer, blockhash,
    permitted programs, and produces valid SignedPayload with real signature.
    """
    adapter = SolanaAdapter(
        config=test_config.execution.solana,
        keypair=test_keypair,
        rpc_client=fake_rpc,
    )
    assert isinstance(adapter, ExecutionAdapters)

    payload = await adapter.prepare_and_sign(dummy_sol_request)
    assert isinstance(payload, SignedPayload)
    assert payload.intent_id == 101
    assert payload.network == Network.solana
    assert payload.blockhash_or_nonce_valid is True
    assert len(payload.signed_bytes) > 0

    # Verify signature with solders SDK
    deserialized = VersionedTransaction.from_bytes(payload.signed_bytes)
    assert str(deserialized.signatures[0]) == payload.tx_hash


@pytest.mark.asyncio
async def test_solana_adapter_rejects_unknown_program_E_SOL_SIGN(
    test_config: AppConfig,
    test_keypair: Keypair,
    fake_rpc: FakeRpcClient,
    dummy_sol_request: ExecutionRequest,
) -> None:
    """[[E-SOL-SIGN]] Reject transactions containing unpermitted program IDs."""
    unknown_prog = Pubkey.new_unique()
    ix = Instruction(
        unknown_prog,
        b"\x01\x02\x03",
        [AccountMeta(test_keypair.pubkey(), True, True)],
    )
    msg = MessageV0.try_compile(
        payer=test_keypair.pubkey(),
        instructions=[ix],
        address_lookup_table_accounts=[],
        recent_blockhash=Hash.default(),
    )
    tx = VersionedTransaction(msg, [test_keypair])
    b64_payload = base64.b64encode(bytes(tx)).decode("utf-8")

    bad_quote = dummy_sol_request.approved_quote.model_copy(
        update={"unsigned_payload": b64_payload}
    )
    bad_req = dummy_sol_request.model_copy(update={"approved_quote": bad_quote})

    adapter = SolanaAdapter(
        config=test_config.execution.solana,
        keypair=test_keypair,
        rpc_client=fake_rpc,
    )
    with pytest.raises(ValueError, match="Unpermitted program ID"):
        await adapter.prepare_and_sign(bad_req)


@pytest.mark.asyncio
async def test_solana_adapter_rejects_token_approval_or_authority_change_E_SOL_SIGN(
    test_config: AppConfig,
    test_keypair: Keypair,
    fake_rpc: FakeRpcClient,
    dummy_sol_request: ExecutionRequest,
) -> None:
    """[[E-SOL-SIGN]] Reject transactions with token approvals, delegate assignments,
    or authority changes.
    """
    token_prog = Pubkey.from_string("TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA")
    # Instruction tag 4 is SPL Token Approve
    ix_approve = Instruction(
        token_prog,
        b"\x04\x00\x00\x00\x00\x00\x00\x00",
        [AccountMeta(test_keypair.pubkey(), True, True)],
    )
    msg = MessageV0.try_compile(
        payer=test_keypair.pubkey(),
        instructions=[ix_approve],
        address_lookup_table_accounts=[],
        recent_blockhash=Hash.default(),
    )
    tx = VersionedTransaction(msg, [test_keypair])
    b64_payload = base64.b64encode(bytes(tx)).decode("utf-8")

    bad_quote = dummy_sol_request.approved_quote.model_copy(
        update={"unsigned_payload": b64_payload}
    )
    bad_req = dummy_sol_request.model_copy(update={"approved_quote": bad_quote})

    adapter = SolanaAdapter(
        config=test_config.execution.solana,
        keypair=test_keypair,
        rpc_client=fake_rpc,
    )
    with pytest.raises(ValueError, match="Hostile instruction detected: token approval"):
        await adapter.prepare_and_sign(bad_req)


# -------------------------------------------------------------------------
# 3. [[E-SOL-FEES]] Priority Fees & Verified Jito Tip Tests
# -------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_solana_adapter_fees_and_tip_calculation_E_SOL_FEES(
    test_config: AppConfig,
    test_keypair: Keypair,
    fake_rpc: FakeRpcClient,
) -> None:
    """[[E-SOL-FEES]] Derive priority fees from RPC percentile capped at max_lamports,
    and include a verified Jito tip strictly within configured min/max bounds.
    """
    # Configure fake priority fees
    fake_rpc.recent_prioritization_fees = [
        {"prioritizationFee": 10_000, "slot": 100},
        {"prioritizationFee": 20_000, "slot": 101},
        {"prioritizationFee": 50_000, "slot": 102},
        {"prioritizationFee": 100_000, "slot": 103},
    ]

    adapter = SolanaAdapter(
        config=test_config.execution.solana,
        keypair=test_keypair,
        rpc_client=fake_rpc,
    )

    fee_info = await adapter.estimate_fees(cu_limit=200_000)
    sol_cfg = test_config.execution.solana
    assert fee_info["priority_fee_micro_lamports"] > 0
    assert fee_info["priority_fee_lamports"] <= sol_cfg.priority_fee.max_lamports
    min_lamports = int(sol_cfg.jito_tip_sol.min * 1_000_000_000)
    max_lamports = int(sol_cfg.jito_tip_sol.max * 1_000_000_000)
    assert fee_info["jito_tip_lamports"] >= min_lamports
    assert fee_info["jito_tip_lamports"] <= max_lamports
    assert fee_info["tip_account"] in JITO_TIP_ACCOUNTS


# -------------------------------------------------------------------------
# 4. [[E-SOL-PRIVATE]] Private Jito Bundle Submission & Confirmation Tests
# -------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_solana_adapter_private_bundle_submission_and_fill_E_SOL_PRIVATE(
    test_config: AppConfig,
    test_keypair: Keypair,
    fake_rpc: FakeRpcClient,
    dummy_sol_request: ExecutionRequest,
) -> None:
    """[[E-SOL-PRIVATE]] Entries use Jito private submission only; tracks signature
    and bundle_id; verifies confirmation and derives exact fill from balance deltas.
    """
    adapter = SolanaAdapter(
        config=test_config.execution.solana,
        keypair=test_keypair,
        rpc_client=fake_rpc,
    )

    payload = await adapter.prepare_and_sign(dummy_sol_request)

    # Configure fake RPC confirmation and balance deltas
    tok_addr = dummy_sol_request.token_address
    fake_rpc.set_signature_confirmed(
        payload.tx_hash,
        pre_balances=[10_000_000_000],  # 10 SOL
        post_balances=[9_899_000_000],  # spent 0.101 SOL
        pre_token_balances=[
            {
                "accountIndex": 1,
                "mint": tok_addr,
                "uiTokenAmount": {"amount": "0", "decimals": 9},
            }
        ],
        post_token_balances=[
            {
                "accountIndex": 1,
                "mint": tok_addr,
                "uiTokenAmount": {"amount": "5000000000", "decimals": 9},
            }
        ],
    )

    res: ExecutionResult = await adapter.submit_signed(payload)
    assert res.status == ExecutionStatus.CONFIRMED
    assert res.signature == payload.tx_hash
    assert res.fill is not None
    assert res.fill.tokens_raw == 5_000_000_000
    assert res.fill.is_paper is False
    assert len(fake_rpc.sent_bundles) == 1  # Verified sent via Jito bundle!
    assert len(fake_rpc.sent_transactions) == 0  # No public broadcast for entries!


# -------------------------------------------------------------------------
# 5. [[E-SOL-RETRIES]] RPC-429 & Blockhash Expiration Ambiguity Tests
# -------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_solana_adapter_rpc_429_returns_transient_unknown_E_SOL_RETRIES(
    test_config: AppConfig,
    test_keypair: Keypair,
    fake_rpc: FakeRpcClient,
    dummy_sol_request: ExecutionRequest,
) -> None:
    """[[E-SOL-RETRIES]] HTTP 429 must be handled as transient backoff and MUST NOT
    claim the transaction failed.
    """
    adapter = SolanaAdapter(
        config=test_config.execution.solana,
        keypair=test_keypair,
        rpc_client=fake_rpc,
    )
    payload = await adapter.prepare_and_sign(dummy_sol_request)

    # Set rate limit on confirmation lookup
    fake_rpc.simulate_rate_limit(True)

    res = await adapter.submit_signed(payload)
    assert res.status == ExecutionStatus.SUBMITTED_UNKNOWN
    assert res.transient is True
    assert res.reason == OperationalReason.ambiguous_submission


@pytest.mark.asyncio
async def test_solana_adapter_blockhash_expired_semantics_submitted_unknown_E_SOL_RETRIES(
    test_config: AppConfig,
    test_keypair: Keypair,
    fake_rpc: FakeRpcClient,
    dummy_sol_request: ExecutionRequest,
) -> None:
    """[[E-SOL-RETRIES]] If status is unknown and block height > lastValidBlockHeight,
    the transaction cannot land in future blocks, but expiry does not prove it never
    executed historically. Outcome MUST be SUBMITTED_UNKNOWN, not FAILED_FINAL.
    """
    adapter = SolanaAdapter(
        config=test_config.execution.solana,
        keypair=test_keypair,
        rpc_client=fake_rpc,
    )
    payload = await adapter.prepare_and_sign(dummy_sol_request)

    # Set expired block height and unknown signature status
    fake_rpc.current_block_height = 500
    fake_rpc.last_valid_block_height = 400
    fake_rpc.set_signature_unknown(payload.tx_hash)

    res = await adapter.submit_signed(payload)
    assert res.status == ExecutionStatus.SUBMITTED_UNKNOWN
    assert res.transient is True
    assert res.reason == OperationalReason.ambiguous_submission


@pytest.mark.asyncio
async def test_solana_adapter_exit_public_fallback_rules_E_SOL_RETRIES(
    test_config: AppConfig,
    test_keypair: Keypair,
    fake_rpc: FakeRpcClient,
    dummy_sol_request: ExecutionRequest,
) -> None:
    """[[E-SOL-RETRIES]] Public fallback is permitted ONLY on exits, after configured
    failures, and NEVER on entries or while earlier signature might still execute.
    """
    adapter = SolanaAdapter(
        config=test_config.execution.solana,
        keypair=test_keypair,
        rpc_client=fake_rpc,
    )

    # BUY (entry) should never use public fallback even after bundle failures
    entry_req = dummy_sol_request.model_copy(update={"side": "BUY"})
    entry_payload = await adapter.prepare_and_sign(entry_req)

    fake_rpc.bundle_rejection = True
    res_entry = await adapter.submit_signed(entry_payload)
    # Never falls back to public sendTransaction for entries
    assert len(fake_rpc.sent_transactions) == 0
    assert res_entry.status in (ExecutionStatus.NOT_SUBMITTED, ExecutionStatus.SUBMITTED_UNKNOWN)

    # SELL (exit) with allow_public_fallback_on_exit
    exit_req = dummy_sol_request.model_copy(update={"side": "SELL"})
    exit_payload = await adapter.prepare_and_sign(exit_req)

    # Configure definitive private failure and public fallback allowed
    sol_cfg = test_config.execution.solana
    adapter._consecutive_private_exit_failures = sol_cfg.public_fallback_after_failures
    fake_rpc.set_signature_confirmed(
        exit_payload.tx_hash,
        pre_balances=[9_899_000_000],
        post_balances=[10_000_000_000],
        pre_token_balances=[
            {
                "accountIndex": 1,
                "mint": exit_req.token_address,
                "uiTokenAmount": {"amount": "5000000000", "decimals": 9},
            }
        ],
        post_token_balances=[
            {
                "accountIndex": 1,
                "mint": exit_req.token_address,
                "uiTokenAmount": {"amount": "0", "decimals": 9},
            }
        ],
    )

    res_exit = await adapter.submit_signed(exit_payload)
    assert res_exit.status == ExecutionStatus.CONFIRMED
    assert len(fake_rpc.sent_transactions) == 1  # Used public broadcast on exit fallback!


@pytest.mark.asyncio
async def test_solana_reverted_tx_cost_extracted_E_ACCOUNTING(
    test_config: AppConfig,
    test_keypair: Keypair,
    fake_rpc: FakeRpcClient,
    dummy_sol_request: ExecutionRequest,
) -> None:
    """[[E-ACCOUNTING]] Failed-tx costs must be extracted when transaction reverts."""
    adapter = SolanaAdapter(
        config=test_config.execution.solana,
        keypair=test_keypair,
        rpc_client=fake_rpc,
    )
    payload = await adapter.prepare_and_sign(dummy_sol_request)

    # Set confirmation with an error and a fee
    fake_rpc.set_signature_confirmed(
        payload.tx_hash,
        pre_balances=[10000000],
        post_balances=[9995000],
        pre_token_balances=[],
        post_token_balances=[],
        err={"InstructionError": [0, "Custom"]},
        fee=5000,
    )

    res = await adapter.submit_signed(payload)
    assert res.status == ExecutionStatus.FAILED_FINAL
    assert res.cost is not None
    assert res.cost.native_amount == 5000


@pytest.mark.asyncio
async def test_solana_adapter_rejects_unknown_system_transfer_E_SOL_SIGN(
    test_config: AppConfig,
    test_keypair: Keypair,
    fake_rpc: FakeRpcClient,
    dummy_sol_request: ExecutionRequest,
) -> None:
    """[[E-SOL-SIGN]] Reject SOL transfers to unknown accounts."""
    unknown_recipient = Pubkey.new_unique()
    ix_transfer = transfer(
        TransferParams(
            from_pubkey=test_keypair.pubkey(), to_pubkey=unknown_recipient, lamports=1000000
        )
    )
    msg = MessageV0.try_compile(
        payer=test_keypair.pubkey(),
        instructions=[ix_transfer],
        address_lookup_table_accounts=[],
        recent_blockhash=Hash.default(),
    )
    tx = VersionedTransaction(msg, [test_keypair])
    b64_payload = base64.b64encode(bytes(tx)).decode("utf-8")

    bad_quote = dummy_sol_request.approved_quote.model_copy(
        update={"unsigned_payload": b64_payload}
    )
    bad_req = dummy_sol_request.model_copy(update={"approved_quote": bad_quote})

    adapter = SolanaAdapter(
        config=test_config.execution.solana,
        keypair=test_keypair,
        rpc_client=fake_rpc,
    )
    with pytest.raises(ValueError, match="Unvalidated recipient for System/SPL transfer"):
        await adapter.prepare_and_sign(bad_req)
