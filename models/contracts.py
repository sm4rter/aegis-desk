from decimal import Decimal
from enum import Enum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Network(str, Enum):
    solana = "solana"
    base = "base"
    bsc = "bsc"


class BenchTier(str, Enum):
    permanent = "permanent"
    medium = "medium"
    floating = "floating"


class Reason(str, Enum):
    # permanent
    honeypot = "honeypot"
    authority_not_renounced = "authority_not_renounced"
    top_wallet_rug = "top_wallet_rug"
    dev_dump_history = "dev_dump_history"
    sell_tax_detected = "sell_tax_detected"
    buy_tax_high = "buy_tax_high"
    transfer_restriction = "transfer_restriction"
    token_2022_risk = "token_2022_risk"
    age_too_old = "age_too_old"
    exit_loss = "exit_loss"
    # medium
    recycled_account = "recycled_account"
    fake_socials = "fake_socials"
    bot_farm = "bot_farm"
    wash_trading = "wash_trading"
    sell_side_risk = "sell_side_risk"
    unsupported_dex = "unsupported_dex"
    exit_profit = "exit_profit"
    # floating
    shape_weak = "shape_weak"
    momentum_spent = "momentum_spent"
    low_liquidity = "low_liquidity"
    age_out_of_bounds = "age_out_of_bounds"
    llm_reject = "llm_reject"
    low_volume = "low_volume"
    mcap_out_of_bounds = "mcap_out_of_bounds"
    low_activity = "low_activity"
    data_unavailable = "data_unavailable"


REASON_TIER: dict[Reason, BenchTier] = {
    Reason.honeypot: BenchTier.permanent,
    Reason.authority_not_renounced: BenchTier.permanent,
    Reason.top_wallet_rug: BenchTier.permanent,
    Reason.dev_dump_history: BenchTier.permanent,
    Reason.sell_tax_detected: BenchTier.permanent,
    Reason.buy_tax_high: BenchTier.permanent,
    Reason.transfer_restriction: BenchTier.permanent,
    Reason.token_2022_risk: BenchTier.permanent,
    Reason.age_too_old: BenchTier.permanent,
    Reason.exit_loss: BenchTier.permanent,
    Reason.recycled_account: BenchTier.medium,
    Reason.fake_socials: BenchTier.medium,
    Reason.bot_farm: BenchTier.medium,
    Reason.wash_trading: BenchTier.medium,
    Reason.exit_profit: BenchTier.medium,
    Reason.shape_weak: BenchTier.floating,
    Reason.momentum_spent: BenchTier.floating,
    Reason.low_liquidity: BenchTier.floating,
    Reason.age_out_of_bounds: BenchTier.floating,
    Reason.llm_reject: BenchTier.floating,
    Reason.low_volume: BenchTier.floating,
    Reason.mcap_out_of_bounds: BenchTier.floating,
    Reason.low_activity: BenchTier.floating,
    Reason.sell_side_risk: BenchTier.floating,
    Reason.unsupported_dex: BenchTier.floating,
    Reason.data_unavailable: BenchTier.floating,
}


class OperationalReason(str, Enum):
    shutdown = "shutdown"
    stale_price = "stale_price"
    ambiguous_submission = "ambiguous_submission"
    route_unavailable = "route_unavailable"
    circuit_halt = "circuit_halt"
    entry_frozen = "entry_frozen"
    reservation_lost = "reservation_lost"
    size_below_minimum = "size_below_minimum"
    cost_budget_exceeded = "cost_budget_exceeded"
    preflight_failed = "preflight_failed"
    quote_expired = "quote_expired"
    untrusted_bankroll = "untrusted_bankroll"
    insufficient_funds = "insufficient_funds"
    persistence_failed = "persistence_failed"
    unhandled_exception = "unhandled_exception"
    provider_outage = "provider_outage"
    budget_exhausted = "budget_exhausted"


class ExitReason(str, Enum):
    stop_loss = "stop_loss"
    initial_stop = "initial_stop"
    breakeven_stop = "breakeven_stop"
    trailing_stop = "trailing_stop"
    moonbag_stop = "moonbag_stop"
    take_profit_2 = "take_profit_2"
    time_stop = "time_stop"
    liquidity_collapse = "liquidity_collapse"
    emergency_security = "emergency_security"
    blind_exit = "blind_exit"
    manual_exit = "manual_exit"


class Stage(str, Enum):
    ENTERING = "ENTERING"
    RUNNING = "RUNNING"
    TP1_HIT = "TP1_HIT"
    TP2_HIT = "TP2_HIT"
    EXITING = "EXITING"


class ExecutionStatus(str, Enum):
    NOT_SUBMITTED = "NOT_SUBMITTED"
    SUBMITTED_UNKNOWN = "SUBMITTED_UNKNOWN"
    CONFIRMED = "CONFIRMED"
    FAILED_FINAL = "FAILED_FINAL"


class CostKind(str, Enum):
    GAS = "GAS"
    PRIORITY_TIP = "PRIORITY_TIP"
    APPROVAL_FEE = "APPROVAL_FEE"
    LP_FEE = "LP_FEE"
    TRANSFER_TAX = "TRANSFER_TAX"


class VolumeShape(str, Enum):
    crowd = "crowd"
    one_buyer = "one_buyer"
    fading = "fading"
    wash = "wash"


class CheckResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    passed: bool
    reason: Reason | OperationalReason | None = None
    transient: bool = False
    metrics: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_invariants(self) -> "CheckResult":
        if self.passed:
            if self.reason is not None:
                raise ValueError("CheckResult with passed=True cannot have a reason")
            if self.transient:
                raise ValueError("CheckResult with passed=True cannot have transient=True")
        return self


class SecurityEvidence(BaseModel):
    model_config = ConfigDict(extra="forbid")
    sources: list[str] = Field(default_factory=list)
    flags_found: list[str] = Field(default_factory=list)
    raw_data: dict[str, Any] = Field(default_factory=dict)


class SecurityResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    check: CheckResult
    token: Any | None = None
    evidence: SecurityEvidence | None = None
    transient: bool = False

    @model_validator(mode="after")
    def validate_transient(self) -> "SecurityResult":
        if self.transient != self.check.transient:
            raise ValueError(
                "SecurityResult transient flag must be consistent with check.transient"
            )
        return self


class SocialProfile(BaseModel):
    model_config = ConfigDict(extra="forbid")
    handle: str
    account_age_days: float = Field(ge=0)
    followers_count: int = Field(ge=0)
    tweet_count: int = Field(ge=0)
    has_recycled_history: bool
    is_bot_swarm: bool
    effort_score: float = Field(ge=0, le=10)
    following_count: int | None = None
    created_after_pool: bool | None = None
    created_at_ts: int | None = None


class SocialResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    check: CheckResult
    profile: SocialProfile | None = None
    verified: bool = False
    transient: bool = False


class JudgeVerdict(BaseModel):
    model_config = ConfigDict(extra="forbid")
    token_address: str
    concentration_exit_risk_prob: float = Field(ge=0.0, le=1.0)
    momentum_already_spent_prob: float = Field(ge=0.0, le=1.0)
    volume_shape: VolumeShape
    volume_shape_prob: float = Field(ge=0.0, le=1.0)
    account_authenticity_score: float = Field(ge=0.0, le=10.0)
    composite_alpha_score: float = Field(ge=0.0, le=10.0)
    pass_verdict: bool
    veto_reason: str | None = None


class JudgeResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    check: CheckResult
    verdict: JudgeVerdict | None = None
    transient: bool = False

    @model_validator(mode="after")
    def validate_verdict(self) -> "JudgeResult":
        if self.check.passed and self.verdict is None:
            raise ValueError("Passed JudgeResult must contain a valid JudgeVerdict")
        return self


class Candidate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    token: Any
    social: SocialProfile | None = None
    social_verified: bool = False
    verdict: JudgeVerdict
    momentum_score: float = Field(ge=0.0, le=10.0)
    safety_score: float = Field(ge=0.0, le=10.0)
    social_score: float = Field(ge=0.0, le=10.0)
    composite: float = Field(ge=0.0, le=10.0)
    evidence_ts: int = Field(ge=0)


class Quote(BaseModel):
    model_config = ConfigDict(extra="forbid", validate_assignment=True)
    network: Network
    address: str
    side: str
    input_raw: int = Field(ge=0)
    output_raw: int = Field(ge=0)
    decimals: int = Field(ge=0, le=255)
    min_output_raw: int = Field(ge=0)
    price_impact_pct: float = Field(ge=0.0)
    source_price: Decimal = Field(gt=Decimal("0"))
    reference_price: Decimal = Field(gt=Decimal("0"))
    network_fee_native: Decimal = Field(ge=Decimal("0"))
    embedded_fee_pct: float = Field(ge=0.0)
    slippage_bps: int = Field(ge=0, le=10000)
    source_ts: int = Field(ge=0)
    expiry_ts: int = Field(ge=0)
    route_identity: str
    unsigned_payload: str | None = None


class QuoteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    network: Network
    token_address: str
    side: str
    amount_raw: int = Field(gt=0)
    slippage_bps: int = Field(ge=0, le=10000)


class QuoteResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    quote: Quote | None = None
    reason: OperationalReason | Reason | None = None
    transient: bool = False


class PriceMark(BaseModel):
    model_config = ConfigDict(extra="forbid")
    price: Decimal | None = None
    liquidity_usd: Decimal | None = None
    native_usd: Decimal | None = None
    source_ts: int = Field(ge=0)
    fetched_ts: int = Field(ge=0)
    source: str
    executable_sell_estimate: Decimal | None = None


class MarketResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mark: PriceMark | None = None
    quote: Quote | None = None
    reason: OperationalReason | Reason | None = None
    transient: bool = False


class ExecutionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    intent_id: int
    position_key: str
    network: Network
    token_address: str
    side: str
    raw_quantity: int = Field(gt=0)
    approved_quote: Quote
    is_emergency: bool = False
    expected_stage: Stage | None = None
    expected_version: int = 1


class Fill(BaseModel):
    model_config = ConfigDict(extra="forbid")
    side: str
    network: Network
    token_address: str
    tokens: float = Field(ge=0.0)
    tokens_raw: int = Field(ge=0)
    price_usd: float = Field(ge=0.0)
    usd_value: float = Field(ge=0.0)
    fees_usd: float = Field(ge=0.0)
    tx_id: str | None = None
    is_paper: bool = True
    ts: int = Field(ge=0)
    position_key: str | None = None


class ExecutionCost(BaseModel):
    model_config = ConfigDict(extra="forbid")
    intent_id: int
    position_key: str
    native_amount: Decimal = Field(ge=Decimal("0"))
    usd_charge: Decimal = Field(ge=Decimal("0"))
    conversion_evidence: dict[str, Any] = Field(default_factory=dict)
    tx_identity: str | None = None
    confirmed_ts: int = Field(ge=0)
    cost_kind: CostKind
    is_paper: bool = True


class ExecutionResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: ExecutionStatus
    fill: Fill | None = None
    signature: str | None = None
    cost: ExecutionCost | None = None
    reason: OperationalReason | Reason | None = None
    transient: bool = False

    @model_validator(mode="after")
    def validate_fill_status(self) -> "ExecutionResult":
        if self.fill is not None and self.status != ExecutionStatus.CONFIRMED:
            raise ValueError("Only CONFIRMED ExecutionResult can carry a Fill")
        return self


class ReconcileResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: ExecutionStatus
    chain_evidence: dict[str, Any] = Field(default_factory=dict)
    fill: Fill | None = None
    cost: ExecutionCost | None = None
    reason: OperationalReason | Reason | None = None
    transient: bool = False


class ScanResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    selected: Candidate | None = None
    entered: bool = False
    summary: dict[str, Any] = Field(default_factory=dict)
    transient: bool = False


class ReservationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    candidate: Candidate
    planned_notional_usd: Decimal = Field(gt=Decimal("0"))
    planned_raw_amount: int = Field(gt=0)
    peak_price: Decimal = Field(gt=Decimal("0"))
    initial_stop_price: Decimal = Field(gt=Decimal("0"))
    is_paper: bool
    position_key: str
    circuit_baseline_usd: Decimal = Field(ge=Decimal("0"))


class SellPlan(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: ExitReason
    target_raw_quantity: int = Field(gt=0)
    is_partial: bool
    prior_stage: Stage
    target_stage: Stage
    position_key: str
    version: int = Field(ge=1)


class BankrollMark(BaseModel):
    model_config = ConfigDict(extra="forbid")
    equity_usd: Decimal = Field(ge=Decimal("0"))
    cash_usd: Decimal = Field(ge=Decimal("0"))
    spendable_raw_by_asset: dict[str, int] = Field(default_factory=dict)
    native_reserve_usd: Decimal = Field(ge=Decimal("0"))
    committed_costs_usd: Decimal = Field(ge=Decimal("0"))
    ts: int = Field(ge=0)
    trusted: bool
    provenance: str


class SizingProposal(BaseModel):
    model_config = ConfigDict(extra="forbid")
    provisional_notional_usd: Decimal = Field(ge=Decimal("0"))
    provisional_input_raw: int = Field(ge=0)
    source_ts: int = Field(ge=0)


class SizingRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    candidate: Candidate
    bankroll: BankrollMark
    mark: PriceMark
    token_decimals: int = Field(ge=0, le=255)
    spendable_native_raw: int = Field(ge=0)
    spendable_token_raw: int = Field(ge=0)
    entry_quote: Quote
    reverse_quote: Quote


class SizingResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    passed: bool
    final_notional_usd: Decimal | None = None
    input_raw: int | None = None
    token_decimals: int | None = None
    reserve_usd: Decimal | None = None
    max_round_trip_cost_usd: Decimal | None = None
    effective_entry_slippage_bps: int | None = None
    reason: OperationalReason | Reason | None = None
    transient: bool = False

    @model_validator(mode="after")
    def validate_passed(self) -> "SizingResult":
        if self.passed:
            if (
                self.final_notional_usd is None
                or self.input_raw is None
                or self.token_decimals is None
                or self.reserve_usd is None
                or self.max_round_trip_cost_usd is None
                or self.effective_entry_slippage_bps is None
            ):
                raise ValueError("Passed SizingResult requires all final sizing values")
            if self.reason is not None or self.transient:
                raise ValueError("Passed SizingResult cannot carry reason or transient flag")
        return self


class PositionUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    stage: Stage | None = None
    peak_price: float | None = None
    trailing_stop_price: float | None = None
    stop_policy: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class IntentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    position_key: str
    side: str
    action: str
    raw_target: int = Field(ge=0)
    slippage_bps: int = Field(ge=0, le=10000)
    expected_stage: Stage
    expected_version: int = Field(ge=1)
    desired_stage: Stage
    cost_evidence: dict[str, Any] = Field(default_factory=dict)
    parent_intent_id: int | None = None


class OrderIntent(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: int
    side: str
    network: Network
    token_address: str
    state: str = "CREATED"
    signature: str | None = None
    size_usd: float | None = None
    tokens: float | None = None
    slippage_bps: int | None = None
    created_at: int = Field(ge=0)
    updated_at: int = Field(ge=0)
    detail_json: str | None = None
    position_key: str | None = None
    action: str | None = None
    parent_intent_id: int | None = None
    expected_version: int | None = None


class SignedPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")
    intent_id: int
    network: Network
    tx_hash: str
    signed_bytes: bytes
    fingerprint: str
    nonce_or_blockhash: str
    blockhash_or_nonce_valid: bool
    verified_recipients: list[str] = Field(default_factory=list)
    route_identity: str


class SignedIdentity(BaseModel):
    model_config = ConfigDict(extra="forbid")
    intent_id: int
    tx_hash: str
    fingerprint: str
    nonce_or_blockhash: str
    expiry_ts: int = Field(ge=0)
    parent_intent_id: int | None = None


class DiscoveryResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tokens: list[Any] = Field(default_factory=list)
    count: int = Field(ge=0, default=0)
    transient: bool = False
    reason: OperationalReason | None = None


class RawPoolResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    pool: Any | None = None
    transient: bool = False
    reason: OperationalReason | None = None


class RiskTickResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    evaluated: bool = False
    action_taken: str = "none"
    reason: ExitReason | OperationalReason | None = None
    transient: bool = False


class AlertEvent(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: str
    message: str
    ts: int = Field(ge=0)
    data: dict[str, Any] = Field(default_factory=dict)


class CandidateDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    stage: str
    outcome: str
    token_address: str
    network: Network
    ticker: str | None = None
    reason: str | None = None
    metrics: dict[str, Any] = Field(default_factory=dict)
    ts: int = Field(ge=0, default=0)
