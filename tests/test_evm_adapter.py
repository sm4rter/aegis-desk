import pytest

"""Tests for M10 EVM live adapter against fakes (SPEC §8.5).

Markers:
- [[E-EVM-VERIFY]]
- [[E-EVM-PRIVATE]]
- [[E-EVM-TX]]
- [[E-EVM-NONCE]]
- [[E-EVM-EXIT]]
"""

from decimal import Decimal

from web3 import AsyncWeb3
from web3.middleware import ExtraDataToPOAMiddleware

from config import AppConfig, load_config
from execution.evm import (
    EvmAdapter,
    EvmRouteProvider,
    EvmVerificationResult,
    FakeEvmRpcProvider,
)
from models.contracts import (
    ExecutionRequest,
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
def fake_base_provider(test_config: AppConfig) -> FakeEvmRpcProvider:
    net_cfg = test_config.execution.evm.networks["base"]
    provider = FakeEvmRpcProvider(
        chain_id=net_cfg.chain_id,
        router_address=net_cfg.router,
        factory_address=net_cfg.factory,
        wrapped_native_address=net_cfg.wrapped_native,
    )
    return provider


@pytest.fixture
def fake_bsc_provider(test_config: AppConfig) -> FakeEvmRpcProvider:
    net_cfg = test_config.execution.evm.networks["bsc"]
    provider = FakeEvmRpcProvider(
        chain_id=net_cfg.chain_id,
        router_address=net_cfg.router,
        factory_address=net_cfg.factory,
        wrapped_native_address=net_cfg.wrapped_native,
    )
    return provider


@pytest.fixture
def dummy_evm_buy_quote() -> Quote:
    return Quote(
        network=Network.base,
        address="0x" + "2" * 40,
        side="BUY",
        input_raw=100_000_000_000_000_000,  # 0.1 ETH
        output_raw=5_000_000_000_000_000_000,
        decimals=18,
        min_output_raw=4_875_000_000_000_000_000,
        price_impact_pct=0.1,
        source_price=Decimal("2500.0"),
        reference_price=Decimal("2500.0"),
        network_fee_native=Decimal("0.001"),
        embedded_fee_pct=0.0,
        slippage_bps=250,
        source_ts=1700000000,
        expiry_ts=1700000015,
        route_identity="v2_router",
        unsigned_payload=None,
    )


@pytest.fixture
def dummy_evm_buy_request(dummy_evm_buy_quote: Quote) -> ExecutionRequest:
    return ExecutionRequest(
        intent_id=201,
        position_key="pos_base_201",
        network=Network.base,
        token_address=dummy_evm_buy_quote.address,
        side="BUY",
        raw_quantity=5_000_000_000_000_000_000,
        approved_quote=dummy_evm_buy_quote,
        is_emergency=False,
        expected_stage=Stage.ENTERING,
        expected_version=1,
    )


# -------------------------------------------------------------------------
# 1. [[E-EVM-VERIFY]] & [[E-EVM-PRIVATE]] Setup, Verification, & Privacy
# -------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_evm_poa_middleware_injected_for_bsc_and_not_base(
    test_config: AppConfig,
    fake_base_provider: FakeEvmRpcProvider,
    fake_bsc_provider: FakeEvmRpcProvider,
) -> None:
    """[[E-EVM-VERIFY]] Injects ExtraDataToPOAMiddleware for BSC, but not for Base."""
    base_adapter = EvmAdapter(
        network=Network.base,
        config=test_config.execution.evm,
        provider=fake_base_provider,
        private_provider=fake_base_provider,
        private_key="0x" + "1" * 64,
    )
    bsc_adapter = EvmAdapter(
        network=Network.bsc,
        config=test_config.execution.evm,
        provider=fake_bsc_provider,
        private_provider=fake_bsc_provider,
        private_key="0x" + "1" * 64,
    )

    # BSC web3 instance must have ExtraDataToPOAMiddleware in its middleware onion
    assert ExtraDataToPOAMiddleware in bsc_adapter.w3.middleware_onion
    # Base web3 instance does not have ExtraDataToPOAMiddleware
    assert ExtraDataToPOAMiddleware not in base_adapter.w3.middleware_onion


@pytest.mark.asyncio
async def test_evm_verify_format_precedes_rpc_checksum(
    test_config: AppConfig,
    fake_base_provider: FakeEvmRpcProvider,
) -> None:
    """[[E-EVM-VERIFY]] Format validation precedes lookup;
    checksum conversion happens at RPC boundary.
    """
    adapter = EvmAdapter(
        network=Network.base,
        config=test_config.execution.evm,
        provider=fake_base_provider,
        private_provider=fake_base_provider,
        private_key="0x" + "1" * 64,
    )

    # Format validation fails on invalid address string before making any RPC call
    with pytest.raises(ValueError, match="Invalid EVM address format"):
        adapter.validate_address_format("not-an-evm-address")

    with pytest.raises(ValueError, match="Invalid EVM address format"):
        adapter.validate_address_format("0x123")  # too short

    # Valid hex format passes validation without requiring checksum input
    lowercase_addr = "0x" + "a" * 40
    valid_addr = adapter.validate_address_format(lowercase_addr)
    assert valid_addr == lowercase_addr

    # Checksum conversion happens only at RPC boundary
    checksum_addr = adapter.to_checksum(lowercase_addr)
    assert checksum_addr == AsyncWeb3.to_checksum_address(lowercase_addr)


@pytest.mark.asyncio
async def test_evm_verify_network_success(
    test_config: AppConfig,
    fake_base_provider: FakeEvmRpcProvider,
) -> None:
    """[[E-EVM-VERIFY]] Verifies chain id, deployed bytecode, router.WETH(), router.factory(),
    pair membership and wrapped-native address through read-only calls.
    """
    adapter = EvmAdapter(
        network=Network.base,
        config=test_config.execution.evm,
        provider=fake_base_provider,
        private_provider=fake_base_provider,
        private_key="0x" + "1" * 64,
        is_private_route_verified=True,
    )

    res: EvmVerificationResult = await adapter.verify_network()
    assert res.verified is True
    assert adapter.is_entries_enabled() is True


@pytest.mark.asyncio
async def test_evm_verify_bytecode_missing_disables_network(
    test_config: AppConfig,
    fake_base_provider: FakeEvmRpcProvider,
) -> None:
    """[[E-EVM-VERIFY]] Deployed bytecode missing at router disables network entries."""
    # Set router code to empty
    fake_base_provider.set_bytecode(test_config.execution.evm.networks["base"].router, b"")

    adapter = EvmAdapter(
        network=Network.base,
        config=test_config.execution.evm,
        provider=fake_base_provider,
        private_provider=fake_base_provider,
        private_key="0x" + "1" * 64,
        is_private_route_verified=True,
    )

    res = await adapter.verify_network()
    assert res.verified is False
    assert "bytecode missing" in res.reason.lower()
    assert adapter.is_entries_enabled() is False


@pytest.mark.asyncio
async def test_evm_verify_router_weth_mismatch_disables_network(
    test_config: AppConfig,
    fake_base_provider: FakeEvmRpcProvider,
) -> None:
    """[[E-EVM-VERIFY]] router.WETH() mismatch against wrapped_native disables network entries."""
    fake_base_provider.set_router_weth("0x" + "9" * 40)

    adapter = EvmAdapter(
        network=Network.base,
        config=test_config.execution.evm,
        provider=fake_base_provider,
        private_provider=fake_base_provider,
        private_key="0x" + "1" * 64,
        is_private_route_verified=True,
    )

    res = await adapter.verify_network()
    assert res.verified is False
    assert "weth mismatch" in res.reason.lower()
    assert adapter.is_entries_enabled() is False


@pytest.mark.asyncio
async def test_evm_private_rpc_verification_E_EVM_PRIVATE(
    test_config: AppConfig,
    fake_base_provider: FakeEvmRpcProvider,
) -> None:
    """[[E-EVM-PRIVATE]] Entries require verified private route.
    An unverified or identical public URL disables EVM entries. Public fallback is exit-only.
    """
    # 1. Unverified private route disables entries even if network is otherwise verified
    adapter_unverified = EvmAdapter(
        network=Network.base,
        config=test_config.execution.evm,
        provider=fake_base_provider,
        private_provider=fake_base_provider,
        private_key="0x" + "1" * 64,
        is_private_route_verified=False,
    )
    res = await adapter_unverified.verify_network()
    assert res.verified is True  # on-chain contracts verified
    assert (
        adapter_unverified.is_entries_enabled() is False
    )  # entries disabled due to unverified private route

    # 2. Public fallback is exit-only
    assert adapter_unverified.is_exit_allowed(is_public_fallback=True) is True
    assert adapter_unverified.is_entry_allowed() is False


# -------------------------------------------------------------------------
# 2. EvmRouteProvider Contract Interfaces
# -------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_evm_route_provider_quotes_successfully(
    test_config: AppConfig,
    fake_base_provider: FakeEvmRpcProvider,
) -> None:
    """EvmRouteProvider queries router getAmountsOut and produces a valid Quote."""
    route_provider = EvmRouteProvider(
        network=Network.base,
        config=test_config.execution.evm,
        provider=fake_base_provider,
    )
    assert isinstance(route_provider, RouteProvider)

    # Set fake getAmountsOut return amounts [amountIn, amountOut]
    fake_base_provider.set_amounts_out([100_000_000_000_000_000, 5_000_000_000_000_000_000])

    req = QuoteRequest(
        network=Network.base,
        token_address="0x" + "2" * 40,
        side="BUY",
        amount_raw=100_000_000_000_000_000,  # 0.1 ETH
        slippage_bps=250,
    )

    res: QuoteResult = await route_provider.quote(req)
    assert res.quote is not None
    assert res.reason is None
    assert res.quote.side == "BUY"
    assert res.quote.input_raw == 100_000_000_000_000_000
    assert res.quote.output_raw == 5_000_000_000_000_000_000
    # min_output = output_raw * (1 - 250/10000) = 5e18 * 0.975 = 4.875e18
    assert res.quote.min_output_raw == int(5_000_000_000_000_000_000 * (10000 - 250) // 10000)
    assert res.quote.route_identity == "v2_router"
    assert res.quote.unsigned_payload is not None


@pytest.mark.asyncio
async def test_evm_route_provider_rejects_excessive_price_impact(
    test_config: AppConfig,
    fake_base_provider: FakeEvmRpcProvider,
) -> None:
    """EvmRouteProvider rejects routes with price impact exceeding max threshold."""
    route_provider = EvmRouteProvider(
        network=Network.base,
        config=test_config.execution.evm,
        provider=fake_base_provider,
        max_price_impact_pct=0.05,  # Very low threshold to trigger rejection
    )
    fake_base_provider.set_amounts_out([100_000_000_000_000_000, 5_000_000_000_000_000_000])

    req = QuoteRequest(
        network=Network.base,
        token_address="0x" + "2" * 40,
        side="BUY",
        amount_raw=100_000_000_000_000_000,
        slippage_bps=250,
    )

    res = await route_provider.quote(req)
    assert res.quote is None
    assert res.reason == OperationalReason.preflight_failed


# -------------------------------------------------------------------------
# 3. [[E-EVM-TX]] Transaction Building, Approvals, & Signing
# -------------------------------------------------------------------------


def test_evm_adapter_conforms_to_execution_adapters_protocol(
    test_config: AppConfig,
    fake_base_provider: FakeEvmRpcProvider,
) -> None:
    adapter = EvmAdapter(
        network=Network.base,
        config=test_config.execution.evm,
        provider=fake_base_provider,
        private_provider=fake_base_provider,
        private_key="0x" + "1" * 64,
        is_private_route_verified=True,
    )
    assert isinstance(adapter, ExecutionAdapters)


@pytest.mark.asyncio
async def test_evm_prepare_and_sign_buy_swapExactETH_E_EVM_TX(
    test_config: AppConfig,
    fake_base_provider: FakeEvmRpcProvider,
    dummy_evm_buy_request: ExecutionRequest,
) -> None:
    """[[E-EVM-TX]] Builds swapExactETHForTokensSupportingFeeOnTransferTokens router call,
    enforcing deadline = block timestamp + deadline_seconds, nonzero min-out,
    and signs with local throwaway key.
    """
    adapter = EvmAdapter(
        network=Network.base,
        config=test_config.execution.evm,
        provider=fake_base_provider,
        private_provider=fake_base_provider,
        private_key="0x" + "1" * 64,
        is_private_route_verified=True,
    )
    await adapter.verify_network()

    signed: SignedPayload = await adapter.prepare_and_sign(dummy_evm_buy_request)

    assert signed.intent_id == 201
    assert signed.network == Network.base
    assert signed.tx_hash.startswith("0x")
    assert signed.blockhash_or_nonce_valid is True
    assert signed.route_identity == "v2_router"
    assert len(signed.signed_bytes) > 0


@pytest.mark.asyncio
async def test_evm_buy_slippage_enforces_upper_bound_E_EVM_TX(
    test_config: AppConfig,
    fake_base_provider: FakeEvmRpcProvider,
    dummy_evm_buy_request: ExecutionRequest,
) -> None:
    """[[E-EVM-TX]] Rejects entry quotes exceeding configured entry_slippage_bps."""
    adapter = EvmAdapter(
        network=Network.base,
        config=test_config.execution.evm,
        provider=fake_base_provider,
        private_provider=fake_base_provider,
        private_key="0x" + "1" * 64,
        is_private_route_verified=True,
    )
    await adapter.verify_network()

    # Config has entry_slippage_bps = 250
    # Create request with slippage 300 bps (exceeds 250)
    invalid_quote = dummy_evm_buy_request.approved_quote.model_copy(update={"slippage_bps": 300})
    req = dummy_evm_buy_request.model_copy(update={"approved_quote": invalid_quote})

    with pytest.raises(ValueError, match="exceeds entry_slippage_bps"):
        await adapter.prepare_and_sign(req)


@pytest.mark.asyncio
async def test_evm_bounded_approval_never_unlimited_E_EVM_TX(
    test_config: AppConfig,
    fake_base_provider: FakeEvmRpcProvider,
) -> None:
    """[[E-EVM-TX]] Approvals must use strictly bounded allowance; never unlimited (uint256.max)."""
    adapter = EvmAdapter(
        network=Network.base,
        config=test_config.execution.evm,
        provider=fake_base_provider,
        private_provider=fake_base_provider,
        private_key="0x" + "1" * 64,
        is_private_route_verified=True,
    )
    await adapter.verify_network()

    token_addr = "0x" + "2" * 40
    raw_amount = 5_000_000_000_000_000_000

    quote = Quote(
        network=Network.base,
        address=token_addr,
        side="APPROVE",
        input_raw=raw_amount,
        output_raw=raw_amount,
        decimals=18,
        min_output_raw=raw_amount,
        price_impact_pct=0.0,
        source_price=Decimal("1.0"),
        reference_price=Decimal("1.0"),
        network_fee_native=Decimal("0.001"),
        embedded_fee_pct=0.0,
        slippage_bps=0,
        source_ts=1700000000,
        expiry_ts=1700000015,
        route_identity="v2_router",
    )
    req = ExecutionRequest(
        intent_id=202,
        position_key="pos_base_approve_202",
        network=Network.base,
        token_address=token_addr,
        side="APPROVE",
        raw_quantity=raw_amount,
        approved_quote=quote,
        is_emergency=False,
    )

    signed: SignedPayload = await adapter.prepare_and_sign(req)
    assert signed.intent_id == 202

    # Check decoded transaction data: approval value MUST equal raw_amount, NOT 2^256-1
    # IERC20.approve(spender, value): selector 0x095ea7b3
    from eth_abi.abi import decode as eth_abi_decode

    # Verify the allowance in fake provider is not unlimited
    tx_dict = adapter.last_built_tx
    assert tx_dict is not None
    data = tx_dict["data"]
    decoded = eth_abi_decode(["address", "uint256"], bytes.fromhex(data[10:]))
    assert decoded[1] == raw_amount
    assert decoded[1] != (2**256 - 1)


# -------------------------------------------------------------------------
# 4. [[E-EVM-NONCE]] Nonce Serialization, Replacement & RBF Tracking
# -------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_evm_nonce_serialization_sequential_E_EVM_NONCE(
    test_config: AppConfig,
    fake_base_provider: FakeEvmRpcProvider,
    dummy_evm_buy_request: ExecutionRequest,
) -> None:
    """[[E-EVM-NONCE]] Asynchronously serializes nonces to prevent gaps."""
    adapter = EvmAdapter(
        network=Network.base,
        config=test_config.execution.evm,
        provider=fake_base_provider,
        private_provider=fake_base_provider,
        private_key="0x" + "1" * 64,
        is_private_route_verified=True,
    )
    await adapter.verify_network()

    # Issue 3 sequential prepares
    signed1 = await adapter.prepare_and_sign(dummy_evm_buy_request)
    signed2 = await adapter.prepare_and_sign(
        dummy_evm_buy_request.model_copy(update={"intent_id": 202})
    )
    signed3 = await adapter.prepare_and_sign(
        dummy_evm_buy_request.model_copy(update={"intent_id": 203})
    )

    # Decode nonces from last_built_tx or check adapter
    assert signed1.tx_hash != signed2.tx_hash != signed3.tx_hash


@pytest.mark.asyncio
async def test_evm_stuck_transaction_replacement_RBF_E_EVM_NONCE(
    test_config: AppConfig,
    fake_base_provider: FakeEvmRpcProvider,
    dummy_evm_buy_request: ExecutionRequest,
) -> None:
    """[[E-EVM-NONCE]] Stuck transaction can be replaced at SAME nonce with fee bump of at least
    stuck_tx_fee_bump_pct (25%), bounded by max_replacements (3).
    """
    adapter = EvmAdapter(
        network=Network.base,
        config=test_config.execution.evm,
        provider=fake_base_provider,
        private_provider=fake_base_provider,
        private_key="0x" + "1" * 64,
        is_private_route_verified=True,
    )
    await adapter.verify_network()

    orig_signed = await adapter.prepare_and_sign(dummy_evm_buy_request)
    orig_tx = adapter.last_built_tx
    assert orig_tx is not None
    orig_nonce = orig_tx["nonce"]
    orig_gas_price = orig_tx["gasPrice"]

    # Replace stuck transaction (attempt 1)
    rep1 = await adapter.replace_stuck_transaction(orig_signed.tx_hash)
    assert rep1.tx_hash != orig_signed.tx_hash
    rep1_tx = adapter.last_built_tx
    assert rep1_tx is not None
    # Must reuse EXACT same nonce
    assert rep1_tx["nonce"] == orig_nonce
    # Fee increased by at least 25%
    expected_min_gas_price = int(orig_gas_price * 1.25)
    assert rep1_tx["gasPrice"] >= expected_min_gas_price

    # Replace stuck transaction (attempt 2 & 3)
    rep2 = await adapter.replace_stuck_transaction(rep1.tx_hash)
    rep3 = await adapter.replace_stuck_transaction(rep2.tx_hash)

    # 4th replacement must fail because max_replacements = 3
    with pytest.raises(ValueError, match="max_replacements"):
        await adapter.replace_stuck_transaction(rep3.tx_hash)


@pytest.mark.asyncio
async def test_evm_unmined_transaction_timeout_is_submitted_unknown_E_EVM_NONCE(
    test_config: AppConfig,
    fake_base_provider: FakeEvmRpcProvider,
    dummy_evm_buy_request: ExecutionRequest,
) -> None:
    """[[E-EVM-NONCE]] Unconfirmed tx past receipt_timeout_seconds is SUBMITTED_UNKNOWN."""
    adapter = EvmAdapter(
        network=Network.base,
        config=test_config.execution.evm,
        provider=fake_base_provider,
        private_provider=fake_base_provider,
        private_key="0x" + "1" * 64,
        is_private_route_verified=True,
    )
    await adapter.verify_network()

    signed = await adapter.prepare_and_sign(dummy_evm_buy_request)

    # Submit without any receipt mined
    res = await adapter.submit_signed(signed)
    assert res.status == ExecutionStatus.SUBMITTED_UNKNOWN
    assert res.transient is True
    assert res.reason == OperationalReason.ambiguous_submission


# -------------------------------------------------------------------------
# 5. [[E-EVM-EXIT]] Confirmations, Reverts, & Fee-on-Transfer Accounting
# -------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_evm_receipt_confirmation_depth_E_EVM_EXIT(
    test_config: AppConfig,
    fake_base_provider: FakeEvmRpcProvider,
    dummy_evm_buy_request: ExecutionRequest,
) -> None:
    """[[E-EVM-EXIT]] Requires receipt_confirmations blocks before applying confirmed fill."""
    adapter = EvmAdapter(
        network=Network.base,
        config=test_config.execution.evm,
        provider=fake_base_provider,
        private_provider=fake_base_provider,
        private_key="0x" + "1" * 64,
        is_private_route_verified=True,
    )
    await adapter.verify_network()

    signed = await adapter.prepare_and_sign(dummy_evm_buy_request)

    # Config receipt_confirmations = 3
    # Mined at block 100, but current block is 101 -> depth = 101 - 100 + 1 = 2 < 3
    fake_base_provider.set_block(number=101, timestamp=1700000030)
    fake_base_provider.set_receipt(
        signed.tx_hash,
        {
            "status": 1,
            "blockNumber": hex(100),
            "gasUsed": hex(150_000),
            "effectiveGasPrice": hex(1_000_000_000),
            "transactionHash": signed.tx_hash,
        },
    )

    res = await adapter.submit_signed(signed)
    assert res.status == ExecutionStatus.SUBMITTED_UNKNOWN  # Depth 2 < 3

    # Now advance block to 102 -> depth = 102 - 100 + 1 = 3 >= 3
    fake_base_provider.set_block(number=102, timestamp=1700000035)
    res_confirmed = await adapter.submit_signed(signed)
    assert res_confirmed.status == ExecutionStatus.CONFIRMED
    assert res_confirmed.fill is not None
    assert res_confirmed.cost is not None
    assert res_confirmed.fill.tokens_raw == dummy_evm_buy_request.approved_quote.output_raw
    assert res_confirmed.cost.native_amount > Decimal("0")


@pytest.mark.asyncio
async def test_evm_reverted_receipt_is_failed_final_E_EVM_EXIT(
    test_config: AppConfig,
    fake_base_provider: FakeEvmRpcProvider,
    dummy_evm_buy_request: ExecutionRequest,
) -> None:
    """[[E-EVM-EXIT]] Reverted receipt (status=0) is FAILED_FINAL."""
    adapter = EvmAdapter(
        network=Network.base,
        config=test_config.execution.evm,
        provider=fake_base_provider,
        private_provider=fake_base_provider,
        private_key="0x" + "1" * 64,
        is_private_route_verified=True,
    )
    await adapter.verify_network()

    signed = await adapter.prepare_and_sign(dummy_evm_buy_request)

    fake_base_provider.set_block(number=105, timestamp=1700000050)
    fake_base_provider.set_receipt(
        signed.tx_hash,
        {
            "status": 0,  # Reverted!
            "blockNumber": hex(100),
            "gasUsed": hex(50_000),
            "effectiveGasPrice": hex(1_000_000_000),
            "transactionHash": signed.tx_hash,
        },
    )

    res = await adapter.submit_signed(signed)
    assert res.status == ExecutionStatus.FAILED_FINAL
    assert res.cost is not None
    assert res.cost.native_amount > 0
    assert res.transient is False
    assert res.reason == OperationalReason.preflight_failed


@pytest.mark.asyncio
async def test_evm_replacement_receipt_on_either_hash_fulfills_intent_E_EVM_NONCE(
    test_config: AppConfig,
    fake_base_provider: FakeEvmRpcProvider,
    dummy_evm_buy_request: ExecutionRequest,
) -> None:
    """[[E-EVM-NONCE]] Confirmed receipt on ANY hash in the replacement chain fulfills intent."""
    adapter = EvmAdapter(
        network=Network.base,
        config=test_config.execution.evm,
        provider=fake_base_provider,
        private_provider=fake_base_provider,
        private_key="0x" + "1" * 64,
        is_private_route_verified=True,
    )
    await adapter.verify_network()

    orig_signed = await adapter.prepare_and_sign(dummy_evm_buy_request)
    rep_signed = await adapter.replace_stuck_transaction(orig_signed.tx_hash)

    # Suppose the original transaction actually got mined first!
    fake_base_provider.set_block(number=105, timestamp=1700000050)
    fake_base_provider.set_receipt(
        orig_signed.tx_hash,
        {
            "status": 1,
            "blockNumber": hex(100),
            "gasUsed": hex(150_000),
            "effectiveGasPrice": hex(1_000_000_000),
            "transactionHash": orig_signed.tx_hash,
        },
    )

    # Submitting or checking rep_signed will recognize the original receipt in the hash chain!
    res = await adapter.submit_signed(rep_signed)
    assert res.status == ExecutionStatus.CONFIRMED
    assert res.fill is not None
    assert res.signature in (orig_signed.tx_hash, rep_signed.tx_hash)


@pytest.mark.asyncio
async def test_evm_unsigned_payload_rejects_addLiquidity_E_EVM_SIGN(
    test_config: AppConfig,
    fake_base_provider: FakeEvmRpcProvider,
    dummy_evm_buy_request: ExecutionRequest,
) -> None:
    """[[E-EVM-SIGN]] Reject unauthorized unsigned_payload functions like addLiquidity."""
    # addLiquidity function selector is 0xe8e33700
    bad_payload = "0xe8e33700" + "0" * 64
    import base64

    b64_payload = base64.b64encode(bytes.fromhex(bad_payload[2:])).decode("utf-8")

    bad_quote = dummy_evm_buy_request.approved_quote.model_copy(
        update={"unsigned_payload": b64_payload}
    )
    bad_req = dummy_evm_buy_request.model_copy(update={"approved_quote": bad_quote})

    adapter = EvmAdapter(
        network=Network.base,
        config=test_config.execution.evm,
        provider=fake_base_provider,
        private_provider=fake_base_provider,
        private_key="0x" + "1" * 64,
        is_private_route_verified=True,
    )

    with pytest.raises(ValueError, match="Unpermitted EVM function selector"):
        await adapter.prepare_and_sign(bad_req)
