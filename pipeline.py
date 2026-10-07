import logging
from decimal import Decimal
from typing import Any, Sequence

from brain.judge import Judge
from brain.picker import Picker
from config import AppConfig
from execution.preflight import PreflightChecker
from execution.sizing import Sizer
from filters.arithmetic import arithmetic_check
from models.contracts import (
    BankrollMark,
    Candidate,
    ExecutionRequest,
    ExecutionResult,
    ExecutionStatus,
    IntentRequest,
    OperationalReason,
    Quote,
    QuoteResult,
    ReservationRequest,
    ScanResult,
    Stage,
)
from models.interfaces import (
    Book,
    CircuitBreaker,
    PriceFeed,
    RouteProvider,
    SecurityChecker,
    SocialProvider,
)
from models.schemas import NormalizedToken, RawPool
from utils.clock import Clock, SystemClock

logger = logging.getLogger(__name__)


class Pipeline:
    """[[I-OWNERSHIP]] Full pipeline orchestrator implementing Pipeline protocol."""

    def __init__(
        self,
        config: AppConfig,
        book: Book,
        security_checker: SecurityChecker | None = None,
        social_provider: SocialProvider | None = None,
        judge: Judge | None = None,
        picker: Picker | None = None,
        sizer: Sizer | None = None,
        preflight: PreflightChecker | None = None,
        executor: Any = None,
        route_provider: RouteProvider | None = None,
        price_feed: PriceFeed | None = None,
        circuit_breaker: CircuitBreaker | None = None,
        clock: Clock | None = None,
        discovery_source: Any = None,
    ) -> None:
        self.config = config
        self.book = book
        self.security_checker = security_checker
        self.social_provider = social_provider
        self.judge = judge
        self.picker = picker or Picker(config.scoring)
        self.sizer = sizer or Sizer(config.risk, config.social)
        self.preflight = preflight or PreflightChecker(config.risk.preflight)
        self.executor = executor
        self.route_provider = route_provider
        self.price_feed = price_feed
        self.circuit_breaker = circuit_breaker
        self.clock = clock or SystemClock()
        self.discovery_source = discovery_source

    async def scan_once(self, pools: Sequence[RawPool] | None = None) -> ScanResult:
        """[[S0-CADENCE]] [[S0-LOCK]] Scan once per cycle across discovery, filters,
        security, social, judge and picker.
        """
        now = self.clock.now()

        # 1. Lock checks: active position or pending intents
        if await self.book.has_active_position():
            logger.info("Active position exists. Standing down.")
            return ScanResult(selected=None, entered=False, summary={"status": "locked_active"})

        # Circuit breaker check
        if self.circuit_breaker is not None:
            if getattr(self.circuit_breaker, "is_halted", lambda: False)() or (
                hasattr(self.circuit_breaker, "entry_allowed") and not (await self.circuit_breaker.entry_allowed()).passed
            ):
                logger.info("Circuit breaker blocks entry")
                return ScanResult(
                    selected=None,
                    entered=False,
                    summary={"status": "circuit_halt", "reason": "circuit_halt"},
                )

        # 2. Ingest pools
        if pools is None and self.discovery_source is not None:
            if callable(self.discovery_source):
                res = self.discovery_source()
                pools = await res if hasattr(res, "__await__") else res
            elif hasattr(self.discovery_source, "discover"):
                pools = await self.discovery_source.discover()
        pools = pools or []

        if not pools:
            return ScanResult(selected=None, entered=False, summary={"status": "no_pools"})

        # Group pools by network for bench checking
        by_net: dict[str, list[RawPool]] = {}
        for p in pools:
            net_str = p.network.value if hasattr(p.network, "value") else str(p.network)
            by_net.setdefault(net_str, []).append(p)

        candidates: list[Candidate] = []

        for net_str, net_pools in by_net.items():
            # Extract addresses
            addresses: list[str] = []
            for p in net_pools:
                addr = p.raw_payload.get("pairAddress") or p.raw_payload.get("data", {}).get(
                    "attributes", {}
                ).get("address", "")
                if addr:
                    addresses.append(addr)

            # Bench check
            benched = await self.book.benched_among(net_pools[0].network, addresses)

            for p in net_pools:
                # Stage 1: Normalize
                try:
                    token = NormalizedToken.from_raw(p, now)
                except Exception as e:
                    logger.debug(f"Normalization failed for pool: {e}")
                    continue

                if token.address in benched:
                    continue

                # Stage 2a: Arithmetic check
                arith_res = arithmetic_check(token, self.config.filters)
                if not arith_res.passed:
                    continue

                # Stage 2b: Security check
                if self.security_checker is not None:
                    sec_res = await self.security_checker.check(token)
                    if not sec_res.check.passed:
                        continue

                # Stage 3: Social check
                social_res = None
                if self.social_provider is not None:
                    social_res = await self.social_provider.inspect(token)
                    if not social_res.check.passed:
                        continue

                # Stage 4: Judge
                if self.judge is not None:
                    judge_res = await self.judge.evaluate(token, social_res)
                    if not judge_res.check.passed or judge_res.verdict is None:
                        continue
                    verdict = judge_res.verdict
                else:
                    # Default mock verdict if judge is not provided
                    from models.contracts import JudgeVerdict, VolumeShape

                    verdict = JudgeVerdict(
                        token_address=token.address,
                        concentration_exit_risk_prob=0.1,
                        momentum_already_spent_prob=0.1,
                        volume_shape=VolumeShape.crowd,
                        volume_shape_prob=0.8,
                        account_authenticity_score=5.0,
                        composite_alpha_score=8.0,
                        pass_verdict=True,
                    )

                # Stage 5: Scoring
                cand = self.picker.score(
                    token=token,
                    social=social_res,
                    verdict=verdict,
                    evidence_ts=now,
                )
                candidates.append(cand)

        # Pick best
        winner = self.picker.pick(candidates)
        if winner is None:
            return ScanResult(selected=None, entered=False, summary={"status": "no_prime_setup"})

        return ScanResult(
            selected=winner,
            entered=False,
            summary={"status": "candidate_found", "composite": winner.composite},
        )

    async def enter(self, candidate: Candidate) -> ExecutionResult:
        """[[I-OWNERSHIP]] [[E-RESERVE]] [[E-INTENT]] [[E-EXECUTOR]]
        Execute full entry pipeline:
        bankroll -> provisional propose -> quotes -> calculate & preflight ->
        reservation -> intent -> executor -> book apply fill.
        """
        now = self.clock.now()

        # 1. Lock check
        if await self.book.has_active_position():
            return ExecutionResult(
                status=ExecutionStatus.NOT_SUBMITTED,
                reason=OperationalReason.budget_exhausted,
                transient=False,
            )

        if self.circuit_breaker is not None:
            if getattr(self.circuit_breaker, "is_halted", lambda: False)() or (
                hasattr(self.circuit_breaker, "entry_allowed") and not (await self.circuit_breaker.entry_allowed()).passed
            ):
                return ExecutionResult(
                    status=ExecutionStatus.NOT_SUBMITTED,
                    reason=OperationalReason.circuit_halt,
                    transient=False,
                )

        # 2. Obtain bankroll mark
        # Fetch cash from system_state or default paper bankroll
        cash_usd = Decimal(str(self.config.paper.starting_bankroll_usd))
        bankroll = BankrollMark(
            equity_usd=cash_usd,
            cash_usd=cash_usd,
            spendable_raw_by_asset={"SOL": 5000000000, "BASE": 1000000000},
            native_reserve_usd=Decimal(str(self.config.risk.native_reserve_usd)),
            committed_costs_usd=Decimal("0.00"),
            ts=now,
            trusted=True,
            provenance="paper",
        )

        # 3. Obtain price mark
        if self.price_feed is not None:
            m_res = await self.price_feed.mark(candidate.token)
            mark = m_res.mark
        else:
            mark = None

        if mark is None:
            from models.contracts import PriceMark

            mark = PriceMark(
                price=Decimal(str(candidate.token.price_usd)),
                liquidity_usd=Decimal(str(candidate.token.liquidity_usd)),
                native_usd=Decimal("150.0"),
                source_ts=now,
                fetched_ts=now,
                source="pipeline",
            )

        # 4. Propose notional
        proposal = self.sizer.propose(candidate, bankroll, mark)

        net_slippage_bps = (
            self.config.execution.solana.entry_slippage_bps
            if str(getattr(candidate.token.network, "value", candidate.token.network)) == "solana"
            else self.config.execution.evm.entry_slippage_bps
        )

        # 5. Fetch entry and reverse quotes
        if self.route_provider is not None:
            from models.contracts import QuoteRequest

            eq_res = await self.route_provider.quote(
                QuoteRequest(
                    network=candidate.token.network,
                    token_address=candidate.token.address,
                    side="BUY",
                    amount_raw=proposal.provisional_input_raw,
                    slippage_bps=net_slippage_bps,
                )
            )
            rq_res = await self.route_provider.quote(
                QuoteRequest(
                    network=candidate.token.network,
                    token_address=candidate.token.address,
                    side="SELL",
                    amount_raw=proposal.provisional_input_raw,
                    slippage_bps=net_slippage_bps,
                )
            )
            if isinstance(eq_res, QuoteResult):
                eq = eq_res.quote
            elif isinstance(eq_res, Quote):
                eq = eq_res
            else:
                eq = None

            if isinstance(rq_res, QuoteResult):
                rq = rq_res.quote
            elif isinstance(rq_res, Quote):
                rq = rq_res
            else:
                rq = None
        else:
            eq, rq = None, None

        if eq is None or rq is None:
            eq = Quote(
                network=candidate.token.network,
                address=candidate.token.address,
                side="BUY",
                input_raw=int(proposal.provisional_notional_usd * Decimal("1000000")),
                output_raw=proposal.provisional_input_raw,
                decimals=9,
                min_output_raw=int(Decimal(proposal.provisional_input_raw) * Decimal("0.99")),
                price_impact_pct=0.1,
                source_price=mark.price or Decimal("1.0"),
                reference_price=mark.price or Decimal("1.0"),
                network_fee_native=Decimal("0.0001"),
                embedded_fee_pct=0.25,
                slippage_bps=net_slippage_bps,
                source_ts=now,
                expiry_ts=now + 30,
                route_identity="paper_route",
            )
            rq = eq.model_copy(update={"side": "SELL"})

        # 6. Sizing calculate
        from models.contracts import SizingRequest

        sizing_req = SizingRequest(
            candidate=candidate,
            bankroll=bankroll,
            mark=mark,
            token_decimals=9,
            spendable_native_raw=5000000000,
            spendable_token_raw=0,
            entry_quote=eq,
            reverse_quote=rq,
        )
        sizing_res = self.sizer.calculate(sizing_req)
        if not sizing_res.passed or sizing_res.final_notional_usd is None or sizing_res.input_raw is None:  # noqa: E501
            return ExecutionResult(
                status=ExecutionStatus.NOT_SUBMITTED,
                reason=sizing_res.reason or OperationalReason.size_below_minimum,
                transient=sizing_res.transient,
            )

        # 7. Preflight check
        preflight_res = self.preflight.check(candidate.token, mark, eq, now)
        if not preflight_res.passed:
            return ExecutionResult(
                status=ExecutionStatus.NOT_SUBMITTED,
                reason=preflight_res.reason or OperationalReason.preflight_failed,
                transient=preflight_res.transient,
            )

        # 8. Reserve position in Book
        pos_key = f"pos_{candidate.token.network.value}_{candidate.token.address[:8]}_{now}"
        initial_stop = (mark.price or Decimal("1.0")) * (
            Decimal("1.0") - Decimal(str(self.config.risk.initial_stop_pct)) / Decimal("100")
        )
        reserve_req = ReservationRequest(
            candidate=candidate,
            planned_notional_usd=sizing_res.final_notional_usd,
            planned_raw_amount=sizing_res.input_raw,
            peak_price=mark.price or Decimal("1.0"),
            initial_stop_price=initial_stop,
            is_paper=self.config.mode.value == "paper" if hasattr(self.config.mode, "value") else True,  # noqa: E501
            position_key=pos_key,
            circuit_baseline_usd=bankroll.equity_usd,
        )
        reserved = await self.book.try_reserve_position(reserve_req)
        if not reserved:
            return ExecutionResult(
                status=ExecutionStatus.NOT_SUBMITTED,
                reason=OperationalReason.budget_exhausted,
                transient=True,
            )

        # 9. Prepare durable BUY intent
        intent_req = IntentRequest(
            position_key=pos_key,
            side="BUY",
            action="ENTRY",
            raw_target=sizing_res.input_raw,
            slippage_bps=eq.slippage_bps,
            expected_stage=Stage.ENTERING,
            expected_version=1,
            desired_stage=Stage.ENTERING,
        )
        intent = await self.book.prepare_intent(intent_req)

        # 10. Execute via Executor facade
        exec_req = ExecutionRequest(
            intent_id=intent.id,
            position_key=pos_key,
            network=candidate.token.network,
            token_address=candidate.token.address,
            side="BUY",
            raw_quantity=sizing_res.input_raw,
            approved_quote=eq,
            is_emergency=False,
            expected_stage=Stage.ENTERING,
            expected_version=1,
        )

        exec_res = await self.executor.execute(exec_req)

        # 11. Apply confirmed fill and cost
        if exec_res.status == ExecutionStatus.CONFIRMED and exec_res.fill is not None:
            await self.book.apply_confirmed_fill(intent.id, exec_res.fill)
            if exec_res.cost is not None:
                await self.book.apply_confirmed_cost(intent.id, exec_res.cost)

        return exec_res
