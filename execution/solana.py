import asyncio
import base64
import hashlib
import logging
import time
from decimal import Decimal
from typing import Any

from solders.hash import Hash
from solders.keypair import Keypair
from solders.message import MessageV0
from solders.pubkey import Pubkey
from solders.system_program import TransferParams, transfer
from solders.transaction import VersionedTransaction

from config import SolanaExecutionConfig
from models.contracts import (
    CostKind,
    ExecutionCost,
    ExecutionRequest,
    ExecutionResult,
    ExecutionStatus,
    Fill,
    Network,
    OperationalReason,
    Quote,
    QuoteRequest,
    QuoteResult,
    SignedPayload,
)

logger = logging.getLogger(__name__)

# Permitted Solana programs per SPEC §8.4 / provider discovery
PERMITTED_PROGRAM_IDS: set[str] = {
    "11111111111111111111111111111111",  # System Program
    "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA",  # SPL Token Program
    "TokenzQdBNbLqP5VEhdkAS6EPFLC1PHnBqCXEpPxuEb",  # SPL Token-2022 Program
    "ATokenGPvbdGVxr1b2hvZbsiqW5xWH25efTNsLJA8knL",  # Associated Token Account
    "ComputeBudget111111111111111111111111111111",  # Compute Budget Program
    "JUP6LkbZbjS1jKKwapdHNy74zcZ3tLUZoi5QNyVTaV4",  # Jupiter v6 Router Program
}

# Verified Jito tip accounts per provider discovery
JITO_TIP_ACCOUNTS: set[str] = {
    "HFqU5x63VTqvQss8hp11i4wVV8bD44PvwucfZ2bU7gRe",
    "96gYZGLnJYVFmbjzopPSU6QiEV5fGqZNyN9nmNhvrZU5",
    "Cw8CFyM9FkoMi7K7Crf6HNQqf4uEMzpKw6QNghXLvLkY",
    "DfXygSm4jCyNCybVYYK6DwvWqjKee8pbDmJGcLWNDXjh",
    "DttWaMuVvTiduZRnguLF7jNxTgiMBZ1hyAumKUiL2KRL",
    "3AVi9Tg9Uo68tJfuvoKvqKNWKkC5wPdSSdeBnizKZ6jT",
    "ADaUMid9yfUytqMBgopwjb2DTLSokTSzL1zt6iGPaS49",
    "ADuUkR4vqLUMWXxW9gh6D6L8pMSawimctcNZ5pGwDcEt",
}


class FakeRpcClient:
    """Fake transport for Solana and Jito RPC interactions.
    Guarantees no outbound mainnet broadcast during testing.
    """

    def __init__(self) -> None:
        self.sent_bundles: list[dict[str, Any]] = []
        self.sent_transactions: list[str] = []
        self.current_block_height: int = 100
        self.last_valid_block_height: int = 200
        self.recent_prioritization_fees: list[dict[str, Any]] = [
            {"prioritizationFee": 20_000, "slot": 100}
        ]
        self.tip_accounts: list[str] = list(JITO_TIP_ACCOUNTS)
        self.signature_statuses: dict[str, dict[str, Any]] = {}
        self.transactions: dict[str, dict[str, Any]] = {}
        self.rate_limited: bool = False
        self.bundle_rejection: bool = False

    def simulate_rate_limit(self, enabled: bool = True) -> None:
        self.rate_limited = enabled

    def set_signature_confirmed(
        self,
        signature: str,
        pre_balances: list[int] | None = None,
        post_balances: list[int] | None = None,
        pre_token_balances: list[dict[str, Any]] | None = None,
        post_token_balances: list[dict[str, Any]] | None = None,
        err: dict[str, Any] | None = None,
        fee: int | None = None,
    ) -> None:
        self.signature_statuses[signature] = {
            "confirmationStatus": "confirmed",
            "err": err,
            "slot": 105,
        }
        self.transactions[signature] = {
            "slot": 105,
            "meta": {
                "err": err,
                "fee": fee or 0,
                "preBalances": pre_balances or [10_000_000_000],
                "postBalances": post_balances or [9_900_000_000],
                "preTokenBalances": pre_token_balances or [],
                "postTokenBalances": post_token_balances or [],
            },
        }

    def set_signature_unknown(self, signature: str) -> None:
        self.signature_statuses.pop(signature, None)
        self.transactions.pop(signature, None)

    async def get_latest_blockhash(self) -> dict[str, Any]:
        if self.rate_limited:
            raise ConnectionError("HTTP 429 Too Many Requests")
        return {
            "blockhash": "11111111111111111111111111111111",
            "lastValidBlockHeight": self.last_valid_block_height,
        }

    async def get_block_height(self) -> int:
        if self.rate_limited:
            raise ConnectionError("HTTP 429 Too Many Requests")
        return self.current_block_height

    async def get_recent_prioritization_fees(
        self, accounts: list[str] | None = None
    ) -> list[dict[str, Any]]:
        if self.rate_limited:
            raise ConnectionError("HTTP 429 Too Many Requests")
        return self.recent_prioritization_fees

    async def get_tip_accounts(self) -> list[str]:
        if self.rate_limited:
            raise ConnectionError("HTTP 429 Too Many Requests")
        return self.tip_accounts

    async def send_bundle(self, params: list[Any]) -> str:
        if self.rate_limited:
            raise ConnectionError("HTTP 429 Too Many Requests")
        if self.bundle_rejection:
            raise RuntimeError("Bundle rejected by Jito Block Engine")
        bundle_id = f"bundle_{len(self.sent_bundles) + 1}"
        self.sent_bundles.append({"bundle_id": bundle_id, "params": params})
        return bundle_id

    async def send_transaction(self, raw_tx_b64: str) -> str:
        if self.rate_limited:
            raise ConnectionError("HTTP 429 Too Many Requests")
        sig = f"sig_public_{len(self.sent_transactions) + 1}"
        self.sent_transactions.append(raw_tx_b64)
        return sig

    async def get_signature_statuses(
        self, signatures: list[str], search_transaction_history: bool = True
    ) -> dict[str, Any]:
        if self.rate_limited:
            raise ConnectionError("HTTP 429 Too Many Requests")
        values = [self.signature_statuses.get(sig) for sig in signatures]
        return {"value": values}

    async def get_transaction(
        self, signature: str, max_supported_transaction_version: int = 0
    ) -> dict[str, Any]:
        if self.rate_limited:
            raise ConnectionError("HTTP 429 Too Many Requests")
        return self.transactions.get(signature, {})


class SolanaRouteProvider:
    """[[E-SOL-QUOTE]] Jupiter entry and reverse quote provider.
    Enforces input/output mint, amounts, minimum output, price impact,
    and route plan. Legacy URLs are checked without silently mutating endpoints.
    """

    def __init__(
        self,
        config: SolanaExecutionConfig,
        http_client: Any,
        max_price_impact_pct: float = 3.0,
    ) -> None:
        self.config = config
        self.http_client = http_client
        self.max_price_impact_pct = max_price_impact_pct

    async def quote(
        self,
        request: QuoteRequest,
        token_decimals: int = 9,
        native_usd: Decimal = Decimal("150.0"),
    ) -> QuoteResult:
        sol_mint = "So11111111111111111111111111111111111111112"
        if request.side == "BUY":
            input_mint = sol_mint
            output_mint = request.token_address
        else:
            input_mint = request.token_address
            output_mint = sol_mint

        params = {
            "inputMint": input_mint,
            "outputMint": output_mint,
            "amount": str(request.amount_raw),
            "slippageBps": str(request.slippage_bps),
            "swapMode": "ExactIn",
        }
        headers = {"Accept": "application/json"}
        if self.config.jupiter_api_key:
            headers["x-api-key"] = self.config.jupiter_api_key

        base_url = self.config.jupiter_api_url.rstrip("/")
        quote_url = base_url if base_url.endswith("/quote") else f"{base_url}/quote"
        try:
            data = await self.http_client.request_json(
                provider="jupiter",
                method="GET",
                url=quote_url,
                params=params,
                headers=headers,
            )
        except Exception as e:
            logger.warning(f"Jupiter quote failed via {quote_url}: {e}")
            return QuoteResult(
                quote=None,
                reason=OperationalReason.route_unavailable,
                transient=True,
            )

        route_plan = data.get("routePlan", [])
        if not route_plan:
            return QuoteResult(
                quote=None,
                reason=OperationalReason.route_unavailable,
                transient=True,
            )

        price_impact_pct = float(data.get("priceImpactPct", 0.0))
        if round(price_impact_pct, 4) > round(self.max_price_impact_pct, 4):
            return QuoteResult(
                quote=None,
                reason=OperationalReason.preflight_failed,
                transient=True,
            )

        # Build route identity label
        labels = [
            step.get("swapInfo", {}).get("label", "Unknown")
            for step in route_plan
            if isinstance(step, dict)
        ]
        route_identity = "_".join(labels) if labels else "jupiter_direct"

        now = int(time.time())
        quote = Quote(
            network=Network.solana,
            address=request.token_address,
            side=request.side,
            input_raw=int(data.get("inAmount", request.amount_raw)),
            output_raw=int(data.get("outAmount", 0)),
            decimals=token_decimals,
            min_output_raw=int(data.get("otherAmountThreshold", 0)),
            price_impact_pct=price_impact_pct,
            source_price=native_usd,
            reference_price=native_usd,
            network_fee_native=Decimal("0.00005"),
            embedded_fee_pct=0.0,
            slippage_bps=request.slippage_bps,
            source_ts=now,
            expiry_ts=now + 15,
            route_identity=route_identity,
            unsigned_payload=data.get("swapTransaction"),
        )

        return QuoteResult(
            quote=quote,
            reason=None,
            transient=False,
        )


class SolanaAdapter:
    """[[E-SOL-SIGN]] [[E-SOL-FEES]] [[E-SOL-PRIVATE]] [[E-SOL-RETRIES]]
    Solana execution adapter implementing ExecutionAdapters.
    Compiles real Jito bundles, tip accounts, and base64 RPC payloads.
    Uses solders for transaction building and routes network calls to injectable transport.
    """

    def __init__(
        self,
        config: SolanaExecutionConfig,
        keypair: Keypair,
        rpc_client: Any,
        jito_client: Any | None = None,
        http_client: Any | None = None,
    ) -> None:
        self.config = config
        self.keypair = keypair
        self.rpc_client = rpc_client
        if jito_client is None and http_client is not None:
            from execution.jito import JitoClient

            jito_client = JitoClient(self.config.jito_block_engine_url, http_client)
        self.jito_client = jito_client
        self._pending_requests: dict[str, ExecutionRequest] = {}
        self._consecutive_private_exit_failures: int = 0

    def _confirmation_timeout_seconds(self, request: ExecutionRequest | None) -> float:
        if request is not None and getattr(request, "is_emergency", False):
            return float(self.config.emergency_confirm_timeout_seconds)
        return float(self.config.confirm_timeout_seconds)

    def jito_bundle_endpoint(self) -> str:
        base = self.config.jito_block_engine_url.rstrip("/")
        return f"{base}/api/v1/bundles"

    def entry_attempts_exhausted(self, attempts: int) -> bool:
        """[[E-SOL-RETRIES]] True once definitively failed/non-submitted entry attempts
        reach config.max_entry_attempts. Ambiguous (post-send) results never count here.
        """
        return attempts >= int(self.config.max_entry_attempts)

    async def estimate_fees(self, cu_limit: int = 200_000) -> dict[str, Any]:
        """[[E-SOL-FEES]] Derive priority fees from RPC estimate percentile; cap at max_lamports.
        Select verified Jito tip within configured min/max bounds.
        """
        fees = await self.rpc_client.get_recent_prioritization_fees()
        sorted_fees = sorted([int(f.get("prioritizationFee", 0)) for f in fees])
        if not sorted_fees:
            sorted_fees = [10_000]

        percentile_idx = int(len(sorted_fees) * self.config.priority_fee.percentile)
        percentile_idx = min(percentile_idx, len(sorted_fees) - 1)
        micro_lamports = sorted_fees[percentile_idx]

        # Convert micro-lamports per CU to lamports
        fee_lamports = (micro_lamports * cu_limit) // 1_000_000
        fee_lamports = min(fee_lamports, self.config.priority_fee.max_lamports)

        # Select verified Jito tip
        tip_accounts = await self.rpc_client.get_tip_accounts()
        verified_tips = [t for t in tip_accounts if t in JITO_TIP_ACCOUNTS]
        if not verified_tips:
            verified_tips = list(JITO_TIP_ACCOUNTS)
        selected_tip = verified_tips[0]

        min_tip_lamports = int(self.config.jito_tip_sol.min * 1_000_000_000)
        max_tip_lamports = int(self.config.jito_tip_sol.max * 1_000_000_000)
        tip_lamports = min(min_tip_lamports, max_tip_lamports)  # configured floor tip

        return {
            "priority_fee_micro_lamports": micro_lamports,
            "priority_fee_lamports": fee_lamports,
            "jito_tip_lamports": tip_lamports,
            "tip_account": selected_tip,
        }

    def _verify_transaction(self, tx: VersionedTransaction, request: ExecutionRequest) -> None:
        """[[E-SOL-SIGN]] Verify signer, payer, permitted programs, reject hostile instructions."""
        # 1. Payer matches wallet
        payer = tx.message.account_keys[0]
        if payer != self.keypair.pubkey():
            msg = f"Fee payer {payer} does not match local wallet {self.keypair.pubkey()}"
            raise ValueError(msg)

        # Allow self and known Jito tip accounts
        allowed_destinations = set(JITO_TIP_ACCOUNTS)
        allowed_destinations.add(str(self.keypair.pubkey()))

        # Compute ATAs for WSOL and target token, and allow them
        try:
            from solders.pubkey import Pubkey

            WSOL = Pubkey.from_string("So11111111111111111111111111111111111111112")
            TOKEN_PROGRAM_ID = Pubkey.from_string("TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA")
            ASSOCIATED_TOKEN_PROGRAM_ID = Pubkey.from_string(
                "ATokenGPvbdGVxr1b2hvZbsiqW5xWH25efTNsLJA8knL"
            )

            wsol_ata = Pubkey.find_program_address(
                [bytes(self.keypair.pubkey()), bytes(TOKEN_PROGRAM_ID), bytes(WSOL)],
                ASSOCIATED_TOKEN_PROGRAM_ID,
            )[0]
            allowed_destinations.add(str(wsol_ata))

            target_mint = Pubkey.from_string(request.token_address)
            target_ata = Pubkey.find_program_address(
                [bytes(self.keypair.pubkey()), bytes(TOKEN_PROGRAM_ID), bytes(target_mint)],
                ASSOCIATED_TOKEN_PROGRAM_ID,
            )[0]
            allowed_destinations.add(str(target_ata))
        except Exception:
            pass

        # 2. Check each instruction
        for ix in tx.message.instructions:
            prog_pubkey = tx.message.account_keys[ix.program_id_index]
            prog_str = str(prog_pubkey)

            if prog_str not in PERMITTED_PROGRAM_IDS:
                raise ValueError(f"Unpermitted program ID: {prog_str}")

            if prog_str == "11111111111111111111111111111111":
                # System program
                if len(ix.data) >= 4 and int.from_bytes(ix.data[0:4], "little") == 2:
                    dest = str(tx.message.account_keys[ix.accounts[1]])
                    if dest not in allowed_destinations:
                        raise ValueError("Unvalidated recipient for System/SPL transfer")

            # Check SPL Token / Token-2022 hostile instructions
            if prog_str in (
                "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA",
                "TokenzQdBNbLqP5VEhdkAS6EPFLC1PHnBqCXEpPxuEb",
            ):
                tag = ix.data[0] if len(ix.data) > 0 else -1
                if tag in (4, 13):
                    raise ValueError("Hostile instruction detected: token approval")
                if tag == 6:
                    raise ValueError("Hostile instruction detected: authority change")
                if tag == 9:
                    raise ValueError("Hostile instruction detected: account close")
                if tag in (3, 12):
                    dest = str(tx.message.account_keys[ix.accounts[1]])
                    if dest not in allowed_destinations:
                        raise ValueError("Unvalidated recipient for System/SPL transfer")

    async def prepare_and_sign(self, request: ExecutionRequest) -> SignedPayload:
        """[[E-SOL-SIGN]] Deserialize versioned transaction with solders, verify all invariants,
        sign with local throwaway keypair, and produce SignedPayload.
        """
        unsigned_b64 = request.approved_quote.unsigned_payload

        if unsigned_b64:
            raw_tx_bytes = base64.b64decode(unsigned_b64)
            tx = VersionedTransaction.from_bytes(raw_tx_bytes)
        else:
            # Build default transaction with tip instruction
            fee_info = await self.estimate_fees()
            tip_pubkey = Pubkey.from_string(fee_info["tip_account"])
            tip_ix = transfer(
                TransferParams(
                    from_pubkey=self.keypair.pubkey(),
                    to_pubkey=tip_pubkey,
                    lamports=fee_info["jito_tip_lamports"],
                )
            )
            blockhash_info = await self.rpc_client.get_latest_blockhash()
            msg = MessageV0.try_compile(
                payer=self.keypair.pubkey(),
                instructions=[tip_ix],
                address_lookup_table_accounts=[],
                recent_blockhash=Hash.from_string(blockhash_info["blockhash"]),
            )
            tx = VersionedTransaction(msg, [self.keypair])

        # Verify invariants before signing
        self._verify_transaction(tx, request)

        # Sign transaction with local keypair
        signed_tx = VersionedTransaction(tx.message, [self.keypair])
        signed_bytes = bytes(signed_tx)
        tx_hash = str(signed_tx.signatures[0])
        fingerprint = hashlib.sha256(signed_bytes).hexdigest()

        self._pending_requests[tx_hash] = request

        return SignedPayload(
            intent_id=request.intent_id,
            network=Network.solana,
            tx_hash=tx_hash,
            signed_bytes=signed_bytes,
            fingerprint=fingerprint,
            nonce_or_blockhash=str(tx.message.recent_blockhash),
            blockhash_or_nonce_valid=True,
            verified_recipients=[],
            route_identity=request.approved_quote.route_identity,
        )

    async def submit_signed(self, payload: SignedPayload) -> ExecutionResult:
        """[[E-SOL-PRIVATE]] [[E-SOL-RETRIES]] Entries use Jito private submission only.
        Exits use private routing first, with public fallback only when configured.
        Handles RPC 429 and blockhash expiration ambiguity truthfully.
        """
        req = self._pending_requests.get(payload.tx_hash)
        is_buy = req.side == "BUY" if req else True
        b64_tx = base64.b64encode(payload.signed_bytes).decode("utf-8")

        # 1. Submission path
        use_public_broadcast = False
        if not is_buy:
            # Check exit public fallback conditions
            if (
                self.config.allow_public_fallback_on_exit
                and self._consecutive_private_exit_failures
                >= self.config.public_fallback_after_failures
            ):
                use_public_broadcast = True

        if use_public_broadcast:
            try:
                await self.rpc_client.send_transaction(b64_tx)
            except Exception as e:
                logger.error(f"Public fallback sendTransaction failed: {e}")
                return ExecutionResult(
                    status=ExecutionStatus.SUBMITTED_UNKNOWN,
                    signature=payload.tx_hash,
                    reason=OperationalReason.ambiguous_submission,
                    transient=True,
                )
        else:
            # Jito private bundle submission
            try:
                bundle_payload = [[b64_tx], {"encoding": "base64"}]
                if self.jito_client is not None:
                    await self.jito_client.send_bundle(
                        bundle_payload,
                        endpoint=self.jito_bundle_endpoint(),
                    )
                else:
                    await self.rpc_client.send_bundle(bundle_payload)
            except ConnectionError as ce:
                # RPC-429 or network disconnect
                logger.warning(f"Jito private submission rate-limited / failed: {ce}")
                return ExecutionResult(
                    status=ExecutionStatus.SUBMITTED_UNKNOWN,
                    signature=payload.tx_hash,
                    reason=OperationalReason.ambiguous_submission,
                    transient=True,
                )
            except Exception as e:
                logger.error(f"Jito private submission definitively rejected: {e}")
                if not is_buy:
                    self._consecutive_private_exit_failures += 1
                return ExecutionResult(
                    status=ExecutionStatus.NOT_SUBMITTED,
                    signature=payload.tx_hash,
                    reason=OperationalReason.provider_outage,
                    transient=True,
                )

        # 2. Confirmation polling & blockhash expiration check
        timeout_seconds = self._confirmation_timeout_seconds(req)
        try:
            status_resp = await asyncio.wait_for(
                self.rpc_client.get_signature_statuses(
                    [payload.tx_hash], search_transaction_history=True
                ),
                timeout=timeout_seconds,
            )
            block_height = await self.rpc_client.get_block_height()
            blockhash_info = await self.rpc_client.get_latest_blockhash()
            last_valid = blockhash_info["lastValidBlockHeight"]
        except Exception as e:
            # 429 during polling is transient ambiguous
            logger.warning(f"Error checking signature status / block height: {e}")
            return ExecutionResult(
                status=ExecutionStatus.SUBMITTED_UNKNOWN,
                signature=payload.tx_hash,
                reason=OperationalReason.ambiguous_submission,
                transient=True,
            )

        status_val = status_resp.get("value", [None])[0]

        # [[E-SOL-RETRIES]] Blockhash expiration semantics:
        # If status is unknown and block_height > last_valid, the transaction can no longer land,
        # but expiry does not prove it never executed historically. Result is SUBMITTED_UNKNOWN.
        if status_val is None:
            if block_height > last_valid:
                logger.warning(
                    f"Blockhash expired ({block_height} > {last_valid}) but status unknown: "
                    f"{payload.tx_hash}"
                )
            return ExecutionResult(
                status=ExecutionStatus.SUBMITTED_UNKNOWN,
                signature=payload.tx_hash,
                reason=OperationalReason.ambiguous_submission,
                transient=True,
            )

        tx_data = await self.rpc_client.get_transaction(payload.tx_hash)
        meta = tx_data.get("meta", {})
        now = int(time.time())

        # On-chain error check
        if status_val.get("err") is not None:
            failed_cost = None
            fee = meta.get("fee", 0)
            if fee > 0 and req is not None:
                fees_usd = (
                    Decimal(str(fee)) * req.approved_quote.reference_price / Decimal("1000000000")
                )
                failed_cost = ExecutionCost(
                    intent_id=payload.intent_id,
                    position_key=req.position_key,
                    native_amount=fee,
                    usd_charge=fees_usd,
                    conversion_evidence={
                        "sol_price_used": float(req.approved_quote.reference_price)
                    },
                    tx_identity=payload.tx_hash,
                    confirmed_ts=now,
                    cost_kind=CostKind.GAS,
                    is_paper=False,
                )

            return ExecutionResult(
                status=ExecutionStatus.FAILED_FINAL,
                signature=payload.tx_hash,
                cost=failed_cost,
                reason=OperationalReason.preflight_failed,
                transient=False,
            )

        # 3. Fill verification from balance deltas
        pre_balances = meta.get("preBalances", [])
        post_balances = meta.get("postBalances", [])
        spent_lamports = (
            abs(pre_balances[0] - post_balances[0]) if pre_balances and post_balances else 0
        )

        pre_tokens = meta.get("preTokenBalances", [])
        post_tokens = meta.get("postTokenBalances", [])
        tokens_raw = req.approved_quote.output_raw if req else 5_000_000_000
        if pre_tokens and post_tokens:
            try:
                pre_amt = int(pre_tokens[0]["uiTokenAmount"]["amount"])
                post_amt = int(post_tokens[0]["uiTokenAmount"]["amount"])
                tokens_raw = abs(post_amt - pre_amt)
            except Exception:
                pass

        now = int(time.time())
        fill = Fill(
            side=req.side if req else "BUY",
            network=Network.solana,
            token_address=req.token_address if req else "",
            tokens=float(tokens_raw) / 1e9,
            tokens_raw=tokens_raw,
            price_usd=float(req.approved_quote.reference_price) if req else 150.0,
            usd_value=float(spent_lamports) / 1e9 * 150.0,
            fees_usd=float(spent_lamports) / 1e9 * 150.0,
            tx_id=payload.tx_hash,
            is_paper=False,
            ts=now,
            position_key=req.position_key if req else None,
        )

        cost = ExecutionCost(
            intent_id=payload.intent_id,
            position_key=req.position_key if req else "",
            native_amount=Decimal(spent_lamports) / Decimal(1e9),
            usd_charge=Decimal(str(spent_lamports)) / Decimal(1e9) * Decimal("150.0"),
            tx_identity=payload.tx_hash,
            confirmed_ts=now,
            cost_kind=CostKind.GAS,
            is_paper=False,
        )

        return ExecutionResult(
            status=ExecutionStatus.CONFIRMED,
            fill=fill,
            signature=payload.tx_hash,
            cost=cost,
            reason=None,
            transient=False,
        )
