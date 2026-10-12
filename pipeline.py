import asyncio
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
    Network,
    OperationalReason,
    PriceMark,
    Quote,
    QuoteResult,
    ReservationRequest,
    ScanResult,
    Stage,
)
from models.interfaces import (
    Book,
    CircuitBreaker,
    Executor,
    PriceFeed,
    RouteProvider,
    SecurityChecker,
    SocialProvider,
)
from models.schemas import NormalizedToken, RawPool
from utils.address import normalize_address
from utils.clock import Clock, SystemClock

logger = logging.getLogger(__name__)


def _budget_rank(token: NormalizedToken) -> tuple[float, float, str, str]:
    """Descending volume/liquidity, then liquidity, then (network, address)."""
    volume_ratio = token.volume_5m_usd / token.liquidity_usd if token.liquidity_usd > 0 else 0.0
    return (-volume_ratio, -token.liquidity_usd, token.network.value, token.address)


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
        executor: Executor | None = None,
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
        self._transient_failures: dict[tuple[str, str], int] = {}
        self._transient_bench_count = max(1, int(config.runtime.transient_failure_bench_count))

    async def scan_once(self, pools: Sequence[RawPool] | None = None) -> ScanResult:
        """[[S0-CADENCE]] [[S0-LOCK]] [[S0-BENCH]] [[S0-DEDUP]] [[S0-BUDGET]] Scan once across
        discovery, filters, security, social, judge and picker.
        """
        now = self.clock.now()

        # 1. Lock checks: active position or pending intents
        if await self.book.has_active_position():
            logger.info("Active position exists. Standing down.")
            return ScanResult(selected=None, entered=False, summary={"status": "locked_active"})

        # Circuit breaker check
        if self.circuit_breaker is not None:
            if getattr(self.circuit_breaker, "is_halted", lambda: False)() or (
                hasattr(self.circuit_breaker, "entry_allowed")
                and not (await self.circuit_breaker.entry_allowed()).passed
            ):
                logger.info("Circuit breaker blocks entry")
                return ScanResult(
                    selected=None,
                    entered=False,
                    summary={"status": "circuit_halt", "reason": "circuit_halt"},
                )

        # Fail closed: without a judge or security checker no candidate can pass.
        judge = self.judge
        if judge is None:
            logger.warning("No judge configured; entry scan refused.")
            return ScanResult(selected=None, entered=False, summary={"status": "judge_unavailable"})
        security_checker = self.security_checker
        if security_checker is None:
            logger.warning("No security checker configured; entry scan refused.")
            return ScanResult(
                selected=None,
                entered=False,
                summary={"status": "security_unavailable"},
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

        # Stage 1: normalize. Invalid identities are discarded, never repaired.
        tokens_by_network: dict[Network, list[NormalizedToken]] = {}
        for raw in pools:
            try:
                token = NormalizedToken.from_raw(raw, now)
                address = normalize_address(token.network, token.address)
                pool_address = normalize_address(token.network, token.pool_address)
            except ValueError as exc:
                logger.debug("Discarding pool during normalization: %s", exc)
                continue
            token = token.model_copy(update={"address": address, "pool_address": pool_address})
            tokens_by_network.setdefault(token.network, []).append(token)

        # Stage 0: one bench lookup per network, using token addresses, before enrichment
        survivors: list[NormalizedToken] = []
        for network, network_tokens in tokens_by_network.items():
            benched = await self.book.benched_among(network, [t.address for t in network_tokens])
            survivors.extend(t for t in network_tokens if t.address not in benched)

        # Stage 2a: zero-cost arithmetic filters
        survivors = [t for t in survivors if arithmetic_check(t, self.config.filters).passed]

        # [[S0-DEDUP]] one observation per (network, token): greatest liquidity, then pool address
        best: dict[tuple[Network, str], NormalizedToken] = {}
        for token in survivors:
            key = (token.network, token.address)
            current = best.get(key)
            if (
                current is None
                or token.liquidity_usd > current.liquidity_usd
                or (
                    token.liquidity_usd == current.liquidity_usd
                    and token.pool_address < current.pool_address
                )
            ):
                best[key] = token

        # [[S0-BUDGET]] rank cheap survivors, then cap the expensive security and judge work
        ranked = sorted(best.values(), key=_budget_rank)
        ranked = ranked[: self.config.runtime.max_candidates_per_cycle]

        candidates: list[Candidate] = []
        sem = asyncio.Semaphore(max(1, int(self.config.runtime.rpc_concurrency)))

        async def process(token: NormalizedToken) -> Candidate | None:
            key = (token.network.value, token.address)
            async with sem:
                # Stage 2b: on-chain and provider security; the checker may enrich the token
                sec_res = await security_checker.check(token)
                if not sec_res.check.passed or sec_res.token is None:
                    await self._record_transient(key, sec_res.transient, token, now)
                    return None
                token = sec_res.token

                # Stage 3: social. An absent provider is unverified, not a failure.
                social_res = None
                if self.social_provider is not None:
                    social_res = await self.social_provider.inspect(token)
                    if not social_res.check.passed:
                        await self._record_transient(
                            key, getattr(social_res, "transient", False), token, now
                        )
                        return None

                # Stage 4: judge
                judge_res = await judge.evaluate(token, social_res)
                if not judge_res.check.passed or judge_res.verdict is None:
                    await self._record_transient(
                        key, getattr(judge_res, "transient", False), token, now
                    )
                    return None

                # Success resets the transient counter
                self._transient_failures.pop(key, None)

                # Stage 5: scoring
                return self.picker.score(
                    token=token,
                    social=social_res,
                    verdict=judge_res.verdict,
                    evidence_ts=now,
                )

        results = await asyncio.gather(*(process(t) for t in ranked))
        candidates = [c for c in results if c is not None]

        # Pick best
        winner = self.picker.pick(candidates)
        if winner is None:
            return ScanResult(selected=None, entered=False, summary={"status": "no_prime_setup"})

        return ScanResult(
            selected=winner,
            entered=False,
            summary={"status": "candidate_found", "composite": winner.composite},
        )

    async def _record_transient(
        self,
        key: tuple[str, str],
        transient: bool,
        token: NormalizedToken,
        now: int,
    ) -> None:
        """[[C-TRANSIENT]] Count transient failures and bench after configured threshold."""
        if not transient:
            self._transient_failures.pop(key, None)
            return
        count = self._transient_failures.get(key, 0) + 1
        self._transient_failures[key] = count
        if count >= self._transient_bench_count:
            await self.book.bench_token(
                address=token.address,
                ticker=token.ticker,
                network=token.network,
                reason="data_unavailable",
                now=now,
            )
            self._transient_failures.pop(key, None)
            logger.info(
                "Benched %s %s after %d consecutive transient failures",
                token.network.value,
                token.address,
                count,
            )

    async def enter(self, candidate: Candidate) -> ExecutionResult:
        """[[I-OWNERSHIP]] [[E-RESERVE]] [[E-INTENT]] [[E-EXECUTOR]]
        Execute full entry pipeline:
        bankroll -> provisional propose -> quotes -> calculate & preflight ->
        reservation -> intent -> executor -> book apply fill.
        """
        now = self.clock.now()

        # Live balances are not wired until Phase 3; only simulated paper balances are trusted.
        if not self.config.mode.paper_trading:
            return ExecutionResult(
                status=ExecutionStatus.NOT_SUBMITTED,
                reason=OperationalReason.untrusted_bankroll,
                transient=False,
            )

        # 1. Lock check
        if await self.book.has_active_position():
            return ExecutionResult(
                status=ExecutionStatus.NOT_SUBMITTED,
                reason=OperationalReason.budget_exhausted,
                transient=False,
            )

        if self.circuit_breaker is not None:
            if getattr(self.circuit_breaker, "is_halted", lambda: False)() or (
                hasattr(self.circuit_breaker, "entry_allowed")
                and not (await self.circuit_breaker.entry_allowed()).passed
            ):
                return ExecutionResult(
                    status=ExecutionStatus.NOT_SUBMITTED,
                    reason=OperationalReason.circuit_halt,
                    transient=False,
                )

        # 2. Obtain bankroll mark from the simulated paper bankroll
        cash_usd = Decimal(str(self.config.paper.starting_bankroll_usd))
        bankroll = BankrollMark(
            equity_usd=cash_usd,
            cash_usd=cash_usd,
            spendable_raw_by_asset=dict(self.config.paper.simulated_spendable_raw_by_asset),
            native_reserve_usd=Decimal(str(self.config.risk.native_reserve_usd)),
            committed_costs_usd=Decimal("0.00"),
            ts=now,
            trusted=True,
            provenance="paper",
        )

        # 3. Obtain price mark; entries cannot be priced without one
        mark: PriceMark | None = None
        if self.price_feed is not None:
            m_res = await self.price_feed.mark(candidate.token)
            mark = m_res.mark
        if mark is None:
            return ExecutionResult(
                status=ExecutionStatus.NOT_SUBMITTED,
                reason=OperationalReason.stale_price,
                transient=True,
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
            return ExecutionResult(
                status=ExecutionStatus.NOT_SUBMITTED,
                reason=OperationalReason.route_unavailable,
                transient=True,
            )

        # 6. Sizing calculate
        from models.contracts import SizingRequest

        sizing_req = SizingRequest(
            candidate=candidate,
            bankroll=bankroll,
            mark=mark,
            token_decimals=eq.decimals,
            spendable_native_raw=self.config.paper.simulated_spendable_native_raw,
            spendable_token_raw=0,
            entry_quote=eq,
            reverse_quote=rq,
        )
        sizing_res = self.sizer.calculate(sizing_req)
        if (
            not sizing_res.passed
            or sizing_res.final_notional_usd is None
            or sizing_res.input_raw is None
        ):  # noqa: E501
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
            is_paper=self.config.mode.paper_trading,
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

        if self.executor is not None:
            exec_res = await self.executor.execute(exec_req)
        else:
            return ExecutionResult(
                status=ExecutionStatus.NOT_SUBMITTED,
                reason=OperationalReason.route_unavailable,
                transient=False,
            )

        # 11. Apply confirmed fill and cost
        if exec_res.status == ExecutionStatus.CONFIRMED and exec_res.fill is not None:
            await self.book.apply_confirmed_fill(intent.id, exec_res.fill)
            if exec_res.cost is not None:
                await self.book.apply_confirmed_cost(intent.id, exec_res.cost)

        return exec_res
