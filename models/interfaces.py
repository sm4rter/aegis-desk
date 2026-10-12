from collections.abc import Mapping, Sequence
from contextlib import AbstractAsyncContextManager
from typing import Any, Protocol, runtime_checkable

from models.contracts import (
    AlertEvent,
    BankrollMark,
    BenchTier,
    Candidate,
    CandidateDecision,
    CheckResult,
    DiscoveryResult,
    ExecutionCost,
    ExecutionRequest,
    ExecutionResult,
    ExitReason,
    Fill,
    IntentRequest,
    JudgeResult,
    JudgeVerdict,
    MarketResult,
    Network,
    OrderIntent,
    PositionUpdate,
    PriceMark,
    QuoteRequest,
    QuoteResult,
    RawPoolResult,
    Reason,
    ReconcileResult,
    ReservationRequest,
    RiskTickResult,
    ScanResult,
    SecurityResult,
    SignedIdentity,
    SignedPayload,
    SizingProposal,
    SizingRequest,
    SizingResult,
    SocialResult,
    Stage,
)
from utils.clock import Clock as Clock
from utils.clock import FakeClock as FakeClock
from utils.clock import SystemClock as SystemClock


@runtime_checkable
class HttpClient(Protocol):
    async def request_json(
        self,
        provider: str,
        method: str,
        url: str,
        *,
        params: Mapping[str, Any] | None = None,
        body: Any = None,
        headers: Mapping[str, str] | None = None,
    ) -> Any: ...


@runtime_checkable
class Database(Protocol):
    async def init(self) -> None: ...
    async def close(self) -> None: ...
    def transaction(self) -> AbstractAsyncContextManager[Any]: ...
    async def fetch_one(self, sql: str, params: Sequence[Any] = ()) -> Any | None: ...
    async def fetch_all(self, sql: str, params: Sequence[Any] = ()) -> list[Any]: ...


@runtime_checkable
class OrderJournal(Protocol):
    async def persist_signed_identity(self, intent_id: int, signed: SignedIdentity) -> None: ...
    async def mark_submitted(self, intent_id: int, identity: SignedIdentity) -> None: ...


@runtime_checkable
class Book(OrderJournal, Protocol):
    async def has_active_position(self) -> bool: ...
    async def get_position(self) -> Any | None: ...
    async def is_benched(self, address: str, network: Network | None = None) -> bool: ...
    async def benched_among(self, network: Network, addresses: Sequence[str]) -> set[str]: ...
    async def bench_token(
        self,
        address: str,
        ticker: str,
        network: Network | str,
        reason: Reason | str,
        category: BenchTier | str | None = None,
        minutes_override: int | None = None,
        now: int | None = None,
    ) -> None: ...
    async def try_reserve_position(self, request: ReservationRequest) -> bool: ...
    async def prepare_intent(self, request: IntentRequest) -> OrderIntent: ...
    async def apply_confirmed_cost(self, intent_id: int, cost: ExecutionCost) -> bool: ...
    async def apply_confirmed_fill(self, intent_id: int, fill: Fill) -> bool: ...
    async def cas_position(
        self,
        position_key: str,
        expected_stage: Stage,
        expected_version: int,
        changes: PositionUpdate,
    ) -> bool: ...
    async def close_position(
        self,
        position_key: str,
        intent_id: int,
        fill: Fill,
        reason: ExitReason,
        mark: BankrollMark,
    ) -> Any | None: ...
    async def journal(self, entry: CandidateDecision) -> None: ...


@runtime_checkable
class UniverseProvider(Protocol):
    async def discover(self, network: Network, cycle: int) -> DiscoveryResult: ...
    async def enrich(self, raw: Any) -> RawPoolResult: ...


@runtime_checkable
class SecurityChecker(Protocol):
    async def check(self, token: Any, *, refresh: bool = False) -> SecurityResult: ...


@runtime_checkable
class SocialProvider(Protocol):
    async def inspect(self, token: Any) -> SocialResult: ...


@runtime_checkable
class Judge(Protocol):
    async def evaluate(self, token: Any, social: SocialResult) -> JudgeResult: ...


@runtime_checkable
class Picker(Protocol):
    def score(self, token: Any, social: SocialResult, verdict: JudgeVerdict) -> Candidate: ...
    def pick(self, candidates: Sequence[Candidate]) -> Candidate | None: ...


@runtime_checkable
class PriceFeed(Protocol):
    async def mark(self, position_or_token: Any) -> MarketResult: ...


@runtime_checkable
class RouteProvider(Protocol):
    async def quote(self, request: QuoteRequest) -> QuoteResult: ...


@runtime_checkable
class SigningAdapter(Protocol):
    async def prepare_and_sign(self, request: ExecutionRequest) -> SignedPayload: ...


@runtime_checkable
class SubmissionAdapter(Protocol):
    async def submit_signed(self, payload: SignedPayload) -> ExecutionResult: ...


@runtime_checkable
class ExecutionAdapters(Protocol):
    async def prepare_and_sign(self, request: ExecutionRequest) -> SignedPayload: ...
    async def submit_signed(self, payload: SignedPayload) -> ExecutionResult: ...


@runtime_checkable
class Executor(Protocol):
    async def execute(self, request: ExecutionRequest) -> ExecutionResult: ...
    async def reconcile(self, intent: OrderIntent) -> ReconcileResult: ...


@runtime_checkable
class Sizer(Protocol):
    def propose(
        self, candidate: Candidate, bankroll: BankrollMark, mark: PriceMark
    ) -> SizingProposal: ...
    def calculate(self, request: SizingRequest) -> SizingResult: ...


@runtime_checkable
class RiskEngine(Protocol):
    async def tick(self) -> RiskTickResult: ...


@runtime_checkable
class CircuitBreaker(Protocol):
    async def entry_allowed(self) -> CheckResult: ...
    async def evaluate(self, mark: BankrollMark) -> CheckResult: ...


@runtime_checkable
class AlertSink(Protocol):
    def enqueue(self, event: AlertEvent) -> bool: ...


@runtime_checkable
class Pipeline(Protocol):
    async def scan_once(self) -> ScanResult: ...
    async def enter(self, candidate: Candidate) -> ExecutionResult: ...
