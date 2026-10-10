import logging
import time
from decimal import Decimal
from typing import Any

from models.contracts import (
    CostKind,
    ExecutionCost,
    ExecutionRequest,
    ExecutionResult,
    ExecutionStatus,
    Fill,
    OperationalReason,
    OrderIntent,
    ReconcileResult,
    SignedIdentity,
    SignedPayload,
)
from models.interfaces import ExecutionAdapters, OrderJournal

logger = logging.getLogger(__name__)


def _live_submission_allowed(config: Any) -> bool:
    """Only an explicit paper_trading=False mode may reach signing and submission adapters."""
    return getattr(getattr(config, "mode", None), "paper_trading", True) is False


class PaperExecutor:
    """[[E-PAPER]] Adapter for paper execution.
    Synthetic identities derived from intent id.
    Does not invoke a broadcast transport or instantiate a signer.
    BUY fill price = reference * (1 + paper.simulated_slippage_pct/100).
    SELL fill price = reference * (1 - paper.simulated_slippage_pct/100).
    """

    def __init__(self, config: Any) -> None:
        self.config = config
        self._pending_requests: dict[int, ExecutionRequest] = {}

    async def prepare_and_sign(self, request: ExecutionRequest) -> SignedPayload:
        """[[E-PAPER]] Derive stable synthetic tx identity without broadcast or signer."""
        tx_hash = f"paper_tx_{request.intent_id}_{request.token_address[:8]}"
        fingerprint = f"paper_fp_{request.intent_id}"
        self._pending_requests[request.intent_id] = request

        return SignedPayload(
            intent_id=request.intent_id,
            network=request.network,
            tx_hash=tx_hash,
            signed_bytes=tx_hash.encode("utf-8"),
            fingerprint=fingerprint,
            nonce_or_blockhash="paper_blockhash",
            blockhash_or_nonce_valid=True,
            verified_recipients=[],
            route_identity=request.approved_quote.route_identity,
        )

    async def execute(self, request: ExecutionRequest) -> ExecutionResult:
        """Execute trade by preparing synthetic signed payload and submitting."""
        payload = await self.prepare_and_sign(request)
        return await self.submit_signed(payload)

    async def submit_signed(self, payload: SignedPayload) -> ExecutionResult:
        """[[E-PAPER]] Simulate confirmed fill with simulated slippage and exact units."""
        req = self._pending_requests.pop(payload.intent_id, None)
        if req is None:
            return ExecutionResult(
                status=ExecutionStatus.FAILED_FINAL,
                signature=payload.tx_hash,
                reason=OperationalReason.ambiguous_submission,
                transient=False,
            )

        now = int(time.time())
        slippage_fraction = Decimal(str(self.config.paper.simulated_slippage_pct)) / Decimal("100")
        ref_price = req.approved_quote.reference_price

        if req.side == "BUY":
            fill_price_dec = ref_price * (Decimal("1") + slippage_fraction)
            tokens_raw = req.approved_quote.output_raw
        else:
            fill_price_dec = ref_price * (Decimal("1") - slippage_fraction)
            tokens_raw = req.raw_quantity

        decimals = req.approved_quote.decimals
        scale = Decimal(10**decimals)
        tokens_dec = Decimal(tokens_raw) / scale
        usd_val_dec = tokens_dec * fill_price_dec

        # Network fees
        fees_usd = 0.0
        cost = None
        if self.config.paper.simulate_network_costs:
            net_native = req.approved_quote.network_fee_native
            native_rate = Decimal(str(self.config.paper.simulated_native_usd))
            fees_usd = float(net_native * native_rate)
            if fees_usd > 0.0:
                cost = ExecutionCost(
                    intent_id=payload.intent_id,
                    position_key=req.position_key,
                    native_amount=net_native,
                    usd_charge=Decimal(str(fees_usd)),
                    conversion_evidence={"paper_rate": float(native_rate)},
                    tx_identity=payload.tx_hash,
                    confirmed_ts=now,
                    cost_kind=CostKind.GAS,
                    is_paper=True,
                )

        fill = Fill(
            side=req.side,
            network=req.network,
            token_address=req.token_address,
            tokens=float(tokens_dec),
            tokens_raw=tokens_raw,
            price_usd=float(fill_price_dec),
            usd_value=float(usd_val_dec),
            fees_usd=fees_usd,
            tx_id=payload.tx_hash,
            is_paper=True,
            ts=now,
            position_key=req.position_key,
        )

        return ExecutionResult(
            status=ExecutionStatus.CONFIRMED,
            fill=fill,
            signature=payload.tx_hash,
            cost=cost,
            reason=None,
            transient=False,
        )

    async def reconcile(self, intent: OrderIntent) -> ReconcileResult:
        """[[E-PAPER]] Reconcile paper order intent."""
        status = (
            ExecutionStatus.CONFIRMED
            if intent.state == "CONFIRMED"
            else ExecutionStatus.FAILED_FINAL
        )
        return ReconcileResult(
            status=status,
            chain_evidence={"intent_id": intent.id},
            transient=False,
        )


class Executor:
    """[[I-OWNERSHIP]] Executor facade receiving an OrderJournal and ExecutionAdapters.
    Mandatory ordering:
    1. verify existing durable intent
    2. SigningAdapter.prepare_and_sign
    3. await journal.persist_signed_identity
    4. await journal.mark_submitted
    5. SubmissionAdapter.submit_signed
    6. return observed result.
    A persistence failure prevents submission.
    """

    def __init__(
        self,
        adapters: ExecutionAdapters,
        journal: OrderJournal,
        config: Any,
    ) -> None:
        self.adapters = adapters
        self.journal = journal
        self.config = config

    async def execute(self, request: ExecutionRequest) -> ExecutionResult:
        if not _live_submission_allowed(self.config):
            return ExecutionResult(
                status=ExecutionStatus.FAILED_FINAL,
                reason=OperationalReason.circuit_halt,
                transient=False,
            )

        # 1. Prepare and sign
        payload = await self.adapters.prepare_and_sign(request)

        # 2. Build SignedIdentity
        identity = SignedIdentity(
            intent_id=request.intent_id,
            tx_hash=payload.tx_hash,
            fingerprint=payload.fingerprint,
            nonce_or_blockhash=payload.nonce_or_blockhash,
            expiry_ts=request.approved_quote.expiry_ts,
        )

        # 3. Persist signed identity BEFORE first submission
        try:
            await self.journal.persist_signed_identity(request.intent_id, identity)
        except Exception as e:
            logger.error(f"Failed to persist signed identity for intent {request.intent_id}: {e}")
            return ExecutionResult(
                status=ExecutionStatus.NOT_SUBMITTED,
                reason=OperationalReason.persistence_failed,
                transient=True,
            )

        # 4. Persist SUBMITTED as write-ahead send-attempt state
        try:
            await self.journal.mark_submitted(request.intent_id, identity)
        except Exception as e:
            logger.error(f"Failed to mark submitted for intent {request.intent_id}: {e}")
            return ExecutionResult(
                status=ExecutionStatus.NOT_SUBMITTED,
                reason=OperationalReason.persistence_failed,
                transient=True,
            )

        # 5. Outbound submission
        return await self.adapters.submit_signed(payload)

    async def reconcile(self, intent: OrderIntent) -> ReconcileResult:
        """Reconcile durable intent status."""
        if intent.state == "CONFIRMED":
            return ReconcileResult(
                status=ExecutionStatus.CONFIRMED,
                chain_evidence={"intent_id": intent.id},
                transient=False,
            )
        elif intent.state in ("FAILED", "ABANDONED"):
            return ReconcileResult(
                status=ExecutionStatus.FAILED_FINAL,
                chain_evidence={"intent_id": intent.id},
                transient=False,
            )
        else:
            return ReconcileResult(
                status=ExecutionStatus.SUBMITTED_UNKNOWN,
                chain_evidence={"intent_id": intent.id},
                transient=True,
            )
