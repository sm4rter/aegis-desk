from decimal import Decimal

import pytest

from execution.sizing import Sizer
from models.contracts import (
    BankrollMark,
    Candidate,
    JudgeVerdict,
    Network,
    OperationalReason,
    PriceMark,
    Quote,
    SizingProposal,
    SizingRequest,
    VolumeShape,
)
from models.interfaces import Sizer as SizerProtocol
from models.schemas import NormalizedToken


@pytest.fixture
def dummy_token() -> NormalizedToken:
    return NormalizedToken(
        network=Network.solana,
        address="So11111111111111111111111111111111111111112",
        ticker="SOL",
        name="Solana",
        pool_address="pool1",
        dex_id="raydium",
        quote_token_address="USDC",
        source="jupiter",
        created_at_ts=1000,
        age_minutes=60.0,
        liquidity_usd=10000.0,
        market_cap_usd=50000.0,
        volume_24h_usd=20000.0,
        volume_5m_usd=500.0,
        price_usd=10.0,
        price_change_5m=0.01,
        price_change_1h=0.05,
        price_change_24h=0.10,
        buys_5m=10,
        sells_5m=5,
        buys_1h=50,
        sells_1h=25,
        buys_24h=200,
        sells_24h=100,
        tx_count_24h=300,
        buy_sell_imbalance_5m=0.33,
        buy_sell_imbalance_1h=0.33,
        buy_sell_imbalance_24h=0.33,
    )


@pytest.fixture
def dummy_candidate(dummy_token: NormalizedToken) -> Candidate:
    return Candidate(
        token=dummy_token,
        social=None,
        social_verified=False,
        verdict=JudgeVerdict(
            token_address=dummy_token.address,
            concentration_exit_risk_prob=0.1,
            momentum_already_spent_prob=0.1,
            volume_shape=VolumeShape.crowd,
            volume_shape_prob=0.8,
            account_authenticity_score=5.0,
            composite_alpha_score=8.0,
            pass_verdict=True,
        ),
        momentum_score=5.0,
        safety_score=9.0,
        social_score=0.0,
        composite=7.0,
        evidence_ts=1000,
    )


@pytest.fixture
def dummy_bankroll() -> BankrollMark:
    return BankrollMark(
        equity_usd=Decimal("1000.00"),
        cash_usd=Decimal("1000.00"),
        spendable_raw_by_asset={"SOL": 5000000000},
        native_reserve_usd=Decimal("50.00"),
        committed_costs_usd=Decimal("0.00"),
        ts=1000,
        trusted=True,
        provenance="db",
    )


@pytest.fixture
def dummy_mark() -> PriceMark:
    return PriceMark(
        price=Decimal("10.0"),
        liquidity_usd=Decimal("1000.0"),  # max_pool_fraction=0.05 -> cap $50
        native_usd=Decimal("150.0"),
        source_ts=1000,
        fetched_ts=1000,
        source="test",
    )


@pytest.fixture
def dummy_entry_quote() -> Quote:
    return Quote(
        network=Network.solana,
        address="So11111111111111111111111111111111111111112",
        side="BUY",
        input_raw=30000000,  # 30 USDC with 6 decimals = $30.00
        output_raw=3000000000,  # 3 SOL with 9 decimals @ $10.0 = $30.00
        decimals=9,
        min_output_raw=2970000000,
        price_impact_pct=0.2,
        source_price=Decimal("10.0"),
        reference_price=Decimal("10.0"),
        network_fee_native=Decimal("0.0001"),  # 0.0001 SOL
        embedded_fee_pct=0.25,
        slippage_bps=100,  # 1%
        source_ts=1000,
        expiry_ts=1030,
        route_identity="jupiter_v6_route",
    )


@pytest.fixture
def dummy_reverse_quote() -> Quote:
    return Quote(
        network=Network.solana,
        address="So11111111111111111111111111111111111111112",
        side="SELL",
        input_raw=3000000000,
        output_raw=29700000,
        decimals=6,
        min_output_raw=29400000,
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


def test_sizer_conforms_to_protocol() -> None:
    sizer = Sizer()
    assert isinstance(sizer, SizerProtocol)


def test_sizer_propose_caps_and_social_multiplier(
    dummy_candidate: Candidate, dummy_bankroll: BankrollMark, dummy_mark: PriceMark
) -> None:
    """[[E-SIZING]] Provisional notional calculation.
    position_size_pct_of_bankroll capped by max_position_usd, liquidity * max_pool_fraction,
    and spendable cash after native reserve. Apply no-social multiplier after caps.
    """
    sizer = Sizer()
    proposal = sizer.propose(dummy_candidate, dummy_bankroll, dummy_mark)

    assert isinstance(proposal, SizingProposal)
    # Bankroll * 5% = $50. Liquidity $1000 * 5% = $50.
    # Unverified social multiplier = 0.6.
    # Provisional after caps = $50 * 0.6 = $30.00.
    assert proposal.provisional_notional_usd == Decimal("30.00")


def test_sizer_calculate_happy_path(
    dummy_candidate: Candidate,
    dummy_bankroll: BankrollMark,
    dummy_mark: PriceMark,
    dummy_entry_quote: Quote,
    dummy_reverse_quote: Quote,
) -> None:
    """[[E-SIZING]] [[E-COST]] Successful calculation returns valid base units
    and all required values.
    """
    sizer = Sizer()
    request = SizingRequest(
        candidate=dummy_candidate,
        bankroll=dummy_bankroll,
        mark=dummy_mark,
        token_decimals=9,
        spendable_native_raw=5000000000,
        spendable_token_raw=0,
        entry_quote=dummy_entry_quote,
        reverse_quote=dummy_reverse_quote,
    )

    result = sizer.calculate(request)
    assert result.passed is True
    assert result.final_notional_usd == Decimal("30.00")
    # 3 SOL = 3 * 10^9 = 3_000_000_000 raw units
    assert result.input_raw == 3_000_000_000
    assert result.token_decimals == 9
    assert result.reserve_usd == dummy_bankroll.native_reserve_usd
    assert result.max_round_trip_cost_usd is not None
    assert result.effective_entry_slippage_bps == 100
    assert result.reason is None
    assert result.transient is False


def test_sizer_calculate_untrusted_bankroll_fails_closed(
    dummy_candidate: Candidate,
    dummy_bankroll: BankrollMark,
    dummy_mark: PriceMark,
    dummy_entry_quote: Quote,
    dummy_reverse_quote: Quote,
) -> None:
    """[[E-BANKROLL]] Missing/untrusted bankroll blocks entry."""
    untrusted_bankroll = dummy_bankroll.model_copy(update={"trusted": False})
    sizer = Sizer()
    request = SizingRequest(
        candidate=dummy_candidate,
        bankroll=untrusted_bankroll,
        mark=dummy_mark,
        token_decimals=9,
        spendable_native_raw=5000000000,
        spendable_token_raw=0,
        entry_quote=dummy_entry_quote,
        reverse_quote=dummy_reverse_quote,
    )

    result = sizer.calculate(request)
    assert result.passed is False
    assert result.reason == OperationalReason.untrusted_bankroll
    assert result.transient is True


def test_sizer_calculate_rounds_down_never_up_and_rejects_below_minimum(
    dummy_candidate: Candidate,
    dummy_bankroll: BankrollMark,
    dummy_entry_quote: Quote,
    dummy_reverse_quote: Quote,
) -> None:
    """[[E-SIZING]] Round DOWN to valid base units. If below min_position_usd ($10),
    stand down; never round up or waive social penalty.
    """
    # Liquidity is very low ($150), so 5% pool fraction = $7.50
    # Social penalty 0.6 -> $4.50, which is strictly below min_position_usd ($10.00)
    low_liq_mark = PriceMark(
        price=Decimal("10.0"),
        liquidity_usd=Decimal("150.0"),
        native_usd=Decimal("150.0"),
        source_ts=1000,
        fetched_ts=1000,
        source="test",
    )
    sizer = Sizer()
    request = SizingRequest(
        candidate=dummy_candidate,
        bankroll=dummy_bankroll,
        mark=low_liq_mark,
        token_decimals=9,
        spendable_native_raw=5000000000,
        spendable_token_raw=0,
        entry_quote=dummy_entry_quote,
        reverse_quote=dummy_reverse_quote,
    )

    result = sizer.calculate(request)
    assert result.passed is False
    assert result.reason == OperationalReason.size_below_minimum


def test_sizer_calculate_tightens_slippage_or_rejects_excess_cost(
    dummy_candidate: Candidate,
    dummy_bankroll: BankrollMark,
    dummy_mark: PriceMark,
    dummy_entry_quote: Quote,
    dummy_reverse_quote: Quote,
) -> None:
    """[[E-COST]] Tighten entry slippage if possible, or reject if cost budget exceeded."""
    # Custom config with max_round_trip_cost_pct = 2.5%
    # If quote has large price impact (3% each = 6% roundtrip), it exceeds 2.5%
    high_impact_entry = dummy_entry_quote.model_copy(update={"price_impact_pct": 2.0})
    high_impact_reverse = dummy_reverse_quote.model_copy(update={"price_impact_pct": 2.0})
    sizer = Sizer()
    request = SizingRequest(
        candidate=dummy_candidate,
        bankroll=dummy_bankroll,
        mark=dummy_mark,
        token_decimals=9,
        spendable_native_raw=5000000000,
        spendable_token_raw=0,
        entry_quote=high_impact_entry,
        reverse_quote=high_impact_reverse,
    )

    result = sizer.calculate(request)
    assert result.passed is False
    assert result.reason == OperationalReason.cost_budget_exceeded


def test_sizer_calculate_missing_native_usd_blocks_entry(
    dummy_candidate: Candidate,
    dummy_bankroll: BankrollMark,
    dummy_mark: PriceMark,
    dummy_entry_quote: Quote,
    dummy_reverse_quote: Quote,
) -> None:
    """[[E-BANKROLL]] Missing native-USD conversion blocks entry."""
    missing_native_mark = dummy_mark.model_copy(update={"native_usd": None})
    sizer = Sizer()
    request = SizingRequest(
        candidate=dummy_candidate,
        bankroll=dummy_bankroll,
        mark=missing_native_mark,
        token_decimals=9,
        spendable_native_raw=5000000000,
        spendable_token_raw=0,
        entry_quote=dummy_entry_quote,
        reverse_quote=dummy_reverse_quote,
    )

    result = sizer.calculate(request)
    assert result.passed is False
    assert result.reason == OperationalReason.untrusted_bankroll
    assert result.transient is True


def test_sizer_calculate_unknown_fee_semantics_blocks_entry(
    dummy_candidate: Candidate,
    dummy_bankroll: BankrollMark,
    dummy_mark: PriceMark,
    dummy_entry_quote: Quote,
    dummy_reverse_quote: Quote,
) -> None:
    """[[E-COST]] Unknown fee semantics (e.g. negative fee) blocks entry."""
    bad_quote = dummy_entry_quote.model_copy(update={"network_fee_native": Decimal("-0.01")})
    sizer = Sizer()
    request = SizingRequest(
        candidate=dummy_candidate,
        bankroll=dummy_bankroll,
        mark=dummy_mark,
        token_decimals=9,
        spendable_native_raw=5000000000,
        spendable_token_raw=0,
        entry_quote=bad_quote,
        reverse_quote=dummy_reverse_quote,
    )

    result = sizer.calculate(request)
    assert result.passed is False
    assert result.reason == OperationalReason.cost_budget_exceeded


def test_sizer_calculate_caps_by_spendable_cash_after_reserve_and_network_costs(
    dummy_candidate: Candidate,
    dummy_bankroll: BankrollMark,
    dummy_mark: PriceMark,
    dummy_entry_quote: Quote,
    dummy_reverse_quote: Quote,
) -> None:
    """[[E-SIZING]] Provisional notional capped by spendable cash minus native_reserve
    plus maximum anticipated entry/exit network costs.
    """
    # Candidate is social_verified so no 0.6 multiplier
    verified_candidate = dummy_candidate.model_copy(update={"social_verified": True})
    # 0.001 SOL * 2 quotes @ $150 = $0.30 network costs
    entry_q = dummy_entry_quote.model_copy(update={"network_fee_native": Decimal("0.001")})
    reverse_q = dummy_reverse_quote.model_copy(update={"network_fee_native": Decimal("0.001")})

    # Cash is $30.30, native_reserve is $0, network fees are 0.002 SOL * $150 = $0.30
    # Available for notional is $30.30 - $0.30 = $30.00
    tight_cash_bankroll = dummy_bankroll.model_copy(
        update={"cash_usd": Decimal("30.30"), "native_reserve_usd": Decimal("0.00")}
    )
    sizer = Sizer()
    request = SizingRequest(
        candidate=verified_candidate,
        bankroll=tight_cash_bankroll,
        mark=dummy_mark,
        token_decimals=9,
        spendable_native_raw=5000000000,
        spendable_token_raw=0,
        entry_quote=entry_q,
        reverse_quote=reverse_q,
    )
    result = sizer.calculate(request)
    assert result.passed is True
    # 30.00 max notional fits after $0.30 network cost
    assert result.final_notional_usd == Decimal("30.00")

    # Now if cash is only $29.80, available after $0.30 fee is $29.50.
    tighter_cash_bankroll = dummy_bankroll.model_copy(
        update={"cash_usd": Decimal("29.80"), "native_reserve_usd": Decimal("0.00")}
    )
    request2 = request.model_copy(update={"bankroll": tighter_cash_bankroll})
    result2 = sizer.calculate(request2)
    assert result2.passed is True
    assert result2.final_notional_usd == Decimal("29.50")
