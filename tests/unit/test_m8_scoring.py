"""Unit test suite for Milestone M8: Scoring & Sizing [S5-01]..[S5-04], [S6-01]."""

from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock

import pytest

from config import RiskConfig, ScoringConfig, ScoringWeightsConfig
from models.contracts import (
    BankrollMark,
    Candidate,
    CheckResult,
    JudgeVerdict,
    Network,
    OperationalReason,
    PriceMark,
    Quote,
    SizingRequest,
    SocialProfile,
    VolumeShape,
)
from models.schemas import NormalizedToken
from scoring.picker import Picker, _compute_scores, recheck_and_reserve
from sizing import Sizer


@pytest.fixture
def v2_scoring_config() -> ScoringConfig:
    return ScoringConfig(
        weights=ScoringWeightsConfig(momentum=0.35, safety=0.35, social=0.30),
        vol_liq_ratio_cap=0.25,  # [S5-01] flow_saturation_ratio = 0.25
        min_composite=6.5,
    )


@pytest.fixture
def v2_risk_config() -> RiskConfig:
    from config import CircuitBreakerConfig, PreflightConfig

    return RiskConfig(
        position_size_pct_of_bankroll=1.5,
        max_position_usd=100.0,
        min_position_usd=5.0,
        max_pool_fraction=0.01,
        native_reserve_usd=5.0,
        max_round_trip_cost_pct=4.0,
        assumed_lp_fee_pct=0.3,
        heartbeat_seconds=5,
        max_price_age_seconds=15,
        blind_exit_after_seconds=60,
        initial_stop_pct=15.0,
        breakeven_trigger_pct=20.0,
        breakeven_stop_pct=2.0,
        trail_trigger_pct=40.0,
        trail_pct=15.0,
        tp2_trigger_pct=100.0,
        tp2_sell_fraction=0.5,
        moonbag_trail_pct=20.0,
        time_stop_minutes=45,
        time_stop_band_pct=5.0,
        liquidity_collapse_pct=50.0,
        circuit_breaker=CircuitBreakerConfig(
            consecutive_losses=3,
            halt_seconds=7200,
            drawdown_pct=10.0,
            drawdown_window_seconds=86400,
        ),
        preflight=PreflightConfig(
            max_price_move_pct=5.0,
            max_price_impact_pct=3.0,
            max_liquidity_drop_pct=20.0,
        ),
    )


def make_token(liquidity: float, vol_5m: float, address: str = "token_addr") -> NormalizedToken:
    return NormalizedToken(
        network=Network.solana,
        address=address,
        ticker="SOL_MOON",
        name="Sol Moon",
        pool_address="pool_addr",
        dex_id="raydium",
        quote_token_address="USDC",
        source="geckoterminal",
        created_at_ts=1700000000,
        age_minutes=60,
        liquidity_usd=liquidity,
        market_cap_usd=500000.0,
        volume_24h_usd=200000.0,
        volume_5m_usd=vol_5m,
        price_usd=1.0,
        price_change_5m=0.1,
        price_change_1h=0.2,
        price_change_24h=0.5,
        buys_5m=25,
        sells_5m=10,
        buys_1h=100,
        sells_1h=40,
        buys_24h=600,
        sells_24h=200,
        tx_count_24h=800,
        buy_sell_imbalance_5m=0.3,
        buy_sell_imbalance_1h=0.3,
        buy_sell_imbalance_24h=0.3,
    )


def test_s5_01_worked_examples_reproduced(v2_scoring_config: ScoringConfig) -> None:
    """[S5-01] Reproduce the exact worked examples from brief §8 Stage 5."""
    # Worked example 1:
    # volume_5m 8200, liquidity 28000, concentration risk 0.2, effort 7.5
    # gives flow 10, safety 8, social 7.5, composite 8.55 (passes 6.5)
    token1 = make_token(liquidity=28000.0, vol_5m=8200.0)
    verdict1 = JudgeVerdict(
        token_address=token1.address,
        concentration_exit_risk_prob=0.2,
        momentum_already_spent_prob=0.1,
        volume_shape=VolumeShape.crowd,
        volume_shape_prob=0.85,
        account_authenticity_score=5.0,
        composite_alpha_score=8.5,
        pass_verdict=True,
    )
    social1 = SocialProfile(
        handle="sol_moon",
        account_age_days=200,
        followers_count=5000,
        tweet_count=800,
        has_recycled_history=False,
        is_bot_swarm=False,
        effort_score=7.5,
    )

    mom1, safe1, soc1, comp1 = _compute_scores(
        token=token1,
        verdict=verdict1,
        social_profile=social1,
        social_verified=True,
        config=v2_scoring_config,
    )

    assert mom1 == 10.0
    assert safe1 == 8.0
    assert soc1 == 7.5
    assert comp1 == 8.55
    assert comp1 >= v2_scoring_config.min_composite  # Proves strong candidate reaches threshold

    # Worked example 2:
    # flow 4, safety 5, social 3 scores 4.05 (fails 6.5)
    # With flow_saturation_ratio=0.25, flow=4 means (vol_5m / liq) / 0.25 * 10 = 4 -> vol/liq = 0.10
    token2 = make_token(liquidity=100000.0, vol_5m=10000.0)
    verdict2 = JudgeVerdict(
        token_address=token2.address,
        concentration_exit_risk_prob=0.5,  # safety = (1 - 0.5) * 10 = 5.0
        momentum_already_spent_prob=0.1,
        volume_shape=VolumeShape.crowd,
        volume_shape_prob=0.85,
        account_authenticity_score=3.0,
        composite_alpha_score=4.0,
        pass_verdict=True,
    )
    social2 = SocialProfile(
        handle="weak_candidate",
        account_age_days=30,
        followers_count=300,
        tweet_count=50,
        has_recycled_history=False,
        is_bot_swarm=False,
        effort_score=3.0,
    )

    mom2, safe2, soc2, comp2 = _compute_scores(
        token=token2,
        verdict=verdict2,
        social_profile=social2,
        social_verified=True,
        config=v2_scoring_config,
    )

    assert mom2 == 4.0
    assert safe2 == 5.0
    assert soc2 == 3.0
    assert comp2 == 4.05
    assert comp2 < v2_scoring_config.min_composite


def test_s5_01_unverified_social_scores_zero_no_renormalization(
    v2_scoring_config: ScoringConfig,
) -> None:
    """[S5-01] Missing or unverified social contributes 0 without weight renormalization."""
    token = make_token(liquidity=28000.0, vol_5m=8200.0)
    verdict = JudgeVerdict(
        token_address=token.address,
        concentration_exit_risk_prob=0.2,
        momentum_already_spent_prob=0.1,
        volume_shape=VolumeShape.crowd,
        volume_shape_prob=0.85,
        account_authenticity_score=0.0,
        composite_alpha_score=6.0,
        pass_verdict=True,
    )

    mom, safe, soc, comp = _compute_scores(
        token=token,
        verdict=verdict,
        social_profile=None,
        social_verified=False,
        config=v2_scoring_config,
    )

    assert mom == 10.0
    assert safe == 8.0
    assert soc == 0.0
    # 0.35 * 10 + 0.35 * 8 + 0.30 * 0 = 3.5 + 2.8 = 6.3
    assert comp == 6.3


def test_s5_02_standing_down_and_highest_score_pick(
    v2_scoring_config: ScoringConfig, capsys: pytest.CaptureFixture[str]
) -> None:
    """[S5-02] Emits 'NO PRIME SETUP. STANDING DOWN.' when none >= 6.5; otherwise picks highest."""
    picker = Picker(v2_scoring_config)

    # 1. Below threshold: stands down
    token_weak = make_token(liquidity=100000.0, vol_5m=5000.0)
    c_weak = Candidate(
        token=token_weak,
        social=None,
        social_verified=False,
        verdict=JudgeVerdict(
            token_address=token_weak.address,
            concentration_exit_risk_prob=0.6,
            momentum_already_spent_prob=0.2,
            volume_shape=VolumeShape.crowd,
            volume_shape_prob=0.7,
            account_authenticity_score=0.0,
            composite_alpha_score=3.0,
            pass_verdict=False,
        ),
        momentum_score=2.0,
        safety_score=4.0,
        social_score=0.0,
        composite=2.1,
        evidence_ts=1000,
    )

    assert picker.pick([c_weak]) is None
    captured = capsys.readouterr()
    assert "NO PRIME SETUP. STANDING DOWN." in captured.out

    # 2. Picks highest candidate
    c_good = c_weak.model_copy(update={"composite": 7.2})
    c_best = c_weak.model_copy(update={"composite": 8.5})
    assert picker.pick([c_good, c_best]) == c_best


@pytest.mark.asyncio
async def test_s5_03_position_gate_and_recheck() -> None:
    """[S5-03] Re-checks has_active_position() and circuit breakers immediately before execution."""
    token = make_token(liquidity=50000.0, vol_5m=15000.0)
    candidate = Candidate(
        token=token,
        social=None,
        social_verified=False,
        verdict=JudgeVerdict(
            token_address=token.address,
            concentration_exit_risk_prob=0.1,
            momentum_already_spent_prob=0.1,
            volume_shape=VolumeShape.crowd,
            volume_shape_prob=0.85,
            account_authenticity_score=5.0,
            composite_alpha_score=8.0,
            pass_verdict=True,
        ),
        momentum_score=8.0,
        safety_score=9.0,
        social_score=5.0,
        composite=7.5,
        evidence_ts=1000,
    )

    mock_book = MagicMock()
    mock_book.is_benched = AsyncMock(return_value=False)
    mock_book.has_active_position = AsyncMock(return_value=True)  # Existing position!
    mock_cb = MagicMock()
    mock_cb.entry_allowed = AsyncMock(return_value=CheckResult(passed=True))

    reserved = await recheck_and_reserve(
        candidate=candidate,
        book=mock_book,
        circuit_breaker=mock_cb,
        position_key="test_pos_1",
        entry_price=1.0,
        size_usd=50.0,
        trailing_stop_price=0.85,
    )
    # Active position blocks reservation
    assert reserved is False


def test_s5_04_candidate_data_contract() -> None:
    """[S5-04] Candidate schema provides complete alert payload fields."""
    token = make_token(liquidity=50000.0, vol_5m=15000.0)
    c = Candidate(
        token=token,
        social=None,
        social_verified=False,
        verdict=JudgeVerdict(
            token_address=token.address,
            concentration_exit_risk_prob=0.1,
            momentum_already_spent_prob=0.1,
            volume_shape=VolumeShape.crowd,
            volume_shape_prob=0.85,
            account_authenticity_score=5.0,
            composite_alpha_score=8.0,
            pass_verdict=True,
        ),
        momentum_score=8.0,
        safety_score=9.0,
        social_score=5.0,
        composite=7.5,
        evidence_ts=1000,
    )
    # Ticker, address, liquidity, volume, composite scores present
    assert c.token.ticker == "SOL_MOON"
    assert c.token.address == token.address
    assert c.token.liquidity_usd == 50000.0
    assert c.token.volume_5m_usd == 15000.0
    assert c.composite == 7.5


def test_s6_01_sizing_propose_and_caps(v2_risk_config: RiskConfig) -> None:
    """[S6-01] Sizing: 1.5% bankroll, capped at max_position_usd ($100), 0.6x unverified social,
    capped at 1% liquidity, rounded down, min trade $5.
    """
    social_cfg = MagicMock()
    social_cfg.no_social_size_multiplier = 0.60
    sizer = Sizer(risk_config=v2_risk_config, social_config=social_cfg)

    token = make_token(liquidity=50000.0, vol_5m=10000.0)
    candidate_unverified = Candidate(
        token=token,
        social=None,
        social_verified=False,
        verdict=JudgeVerdict(
            token_address=token.address,
            concentration_exit_risk_prob=0.1,
            momentum_already_spent_prob=0.1,
            volume_shape=VolumeShape.crowd,
            volume_shape_prob=0.85,
            account_authenticity_score=5.0,
            composite_alpha_score=8.0,
            pass_verdict=True,
        ),
        momentum_score=8.0,
        safety_score=9.0,
        social_score=0.0,
        composite=7.0,
        evidence_ts=1000,
    )

    # 1. Bankroll $4,000 * 1.5% = $60.
    # Liquidity $50,000 * 1% (0.01 max_pool_fraction) = $500.
    # Spendable cash $4000 - $5 reserve = $3995.
    # Base notional = min(60, 100, 500, 3995) = $60.
    # Unverified social: $60 * 0.60 = $36.00.
    bankroll = BankrollMark(
        equity_usd=Decimal("4000.00"),
        cash_usd=Decimal("4000.00"),
        spendable_raw_by_asset={"SOL": 5000000000},
        native_reserve_usd=Decimal("5.00"),
        committed_costs_usd=Decimal("0.00"),
        ts=1000,
        trusted=True,
        provenance="db",
    )
    mark = PriceMark(
        price=Decimal("2.0"),
        liquidity_usd=Decimal("50000.0"),
        native_usd=Decimal("150.0"),
        source_ts=1000,
        source="test",
        fetched_ts=1000,
    )

    proposal = sizer.propose(candidate_unverified, bankroll, mark)
    assert proposal.provisional_notional_usd == Decimal("36.00")

    # 2. Large bankroll ($20,000 * 1.5% = $300) -> capped at max_position_usd $100.
    # Unverified social: $100 * 0.60 = $60.00.
    large_bankroll = bankroll.model_copy(
        update={"equity_usd": Decimal("20000.00"), "cash_usd": Decimal("20000.00")}
    )
    proposal_large = sizer.propose(candidate_unverified, large_bankroll, mark)
    assert proposal_large.provisional_notional_usd == Decimal("60.00")

    # 3. Micro liquidity ($2,000 * 1% = $20) -> capped by 1% of pool liquidity ($20 * 0.60 = $12).
    micro_liq_mark = mark.model_copy(update={"liquidity_usd": Decimal("2000.0")})
    proposal_micro = sizer.propose(candidate_unverified, bankroll, micro_liq_mark)
    assert proposal_micro.provisional_notional_usd == Decimal("12.00")

    # 4. Tiny size below min_position_usd ($5.0) rejected
    tiny_bankroll = bankroll.model_copy(
        update={"equity_usd": Decimal("100.00"), "cash_usd": Decimal("100.00")}
    )
    dummy_quote = Quote(
        network=Network.solana,
        address=token.address,
        side="BUY",
        input_raw=100,
        output_raw=100,
        decimals=9,
        min_output_raw=98,
        price_impact_pct=0.1,
        source_price=Decimal("1.0"),
        reference_price=Decimal("1.0"),
        network_fee_native=Decimal("0.0001"),
        embedded_fee_pct=0.0,
        slippage_bps=100,
        source_ts=1000,
        expiry_ts=1030,
        route_identity="jupiter_route",
    )
    req = SizingRequest(
        candidate=candidate_unverified,
        bankroll=tiny_bankroll,
        mark=mark,
        token_decimals=9,
        spendable_native_raw=5000000000,
        spendable_token_raw=0,
        entry_quote=dummy_quote,
        reverse_quote=dummy_quote,
    )
    res_tiny = sizer.calculate(req)
    assert res_tiny.passed is False
    assert res_tiny.reason == OperationalReason.size_below_minimum
