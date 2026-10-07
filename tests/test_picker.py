import logging
from unittest.mock import AsyncMock

import pytest

from config import ScoringConfig, ScoringWeightsConfig
from models.contracts import (
    Candidate,
    CheckResult,
    JudgeVerdict,
    Network,
    OperationalReason,
    SocialProfile,
    SocialResult,
    VolumeShape,
)
from models.interfaces import Picker as PickerProtocol
from models.schemas import NormalizedToken
from picker import Picker, pick_candidate, recheck_and_reserve, score_candidates


@pytest.fixture
def scoring_config() -> ScoringConfig:
    return ScoringConfig(
        weights=ScoringWeightsConfig(momentum=0.35, safety=0.35, social=0.30),
        vol_liq_ratio_cap=0.5,
        min_composite=6.5,
    )


def create_mock_token(
    address: str, liquidity: float, vol_5m: float, network: Network = Network.solana
) -> NormalizedToken:
    return NormalizedToken(
        network=network,
        address=address,
        ticker="T",
        name="Token",
        pool_address="p",
        dex_id="d",
        quote_token_address="q",
        source="test",
        created_at_ts=1000,
        age_minutes=10,
        liquidity_usd=liquidity,
        market_cap_usd=50000,
        volume_24h_usd=20000,
        volume_5m_usd=vol_5m,
        price_usd=1.0,
        price_change_5m=0.1,
        price_change_1h=0.2,
        price_change_24h=0.5,
        buys_5m=10,
        sells_5m=5,
        buys_1h=20,
        sells_1h=10,
        buys_24h=100,
        sells_24h=50,
        tx_count_24h=150,
        buy_sell_imbalance_5m=0.2,
        buy_sell_imbalance_1h=0.2,
        buy_sell_imbalance_24h=0.2,
    )


def test_picker_conforms_to_protocol(scoring_config: ScoringConfig) -> None:
    picker = Picker(scoring_config)
    assert isinstance(picker, PickerProtocol)


def test_score_candidates_calculates_components(scoring_config: ScoringConfig) -> None:
    token = create_mock_token("t1", 1000.0, 250.0)
    verdict = JudgeVerdict(
        token_address="t1",
        concentration_exit_risk_prob=0.1,
        momentum_already_spent_prob=0.1,
        volume_shape=VolumeShape.crowd,
        volume_shape_prob=0.8,
        account_authenticity_score=5.0,
        composite_alpha_score=8.0,
        pass_verdict=True,
    )
    social = SocialProfile(
        handle="x",
        account_age_days=10,
        followers_count=100,
        tweet_count=50,
        has_recycled_history=False,
        is_bot_swarm=False,
        effort_score=8.0,
    )

    candidate = score_candidates(token, verdict, social, True, scoring_config, 1000)

    # momentum: clamp((250/1000)/0.5, 0, 1) * 10 = clamp(0.5, 0, 1)*10 = 5.0
    # safety: (1 - 0.1)*10 = 9.0
    # social: 8.0
    # comp: 0.35*5 + 0.35*9 + 0.30*8 = 1.75 + 3.15 + 2.4 = 7.3
    assert candidate.momentum_score == 5.0
    assert candidate.safety_score == 9.0
    assert candidate.social_score == 8.0
    assert candidate.composite == 7.3


def test_score_candidates_unverified_social_is_zero_no_renormalization_S5_SCALE(
    scoring_config: ScoringConfig,
) -> None:
    """[[S5-SCALE]] No-social candidates retain their zero component;
    weights are never renormalized."""
    token = create_mock_token("t1", 1000.0, 500.0)
    verdict = JudgeVerdict(
        token_address="t1",
        concentration_exit_risk_prob=0.0,
        momentum_already_spent_prob=0.1,
        volume_shape=VolumeShape.crowd,
        volume_shape_prob=0.8,
        account_authenticity_score=5.0,
        composite_alpha_score=8.0,
        pass_verdict=True,
    )
    social = SocialProfile(
        handle="x",
        account_age_days=10,
        followers_count=100,
        tweet_count=50,
        has_recycled_history=False,
        is_bot_swarm=False,
        effort_score=8.0,
    )

    candidate = score_candidates(token, verdict, social, False, scoring_config, 1000)

    # momentum: 10.0
    # safety: 10.0
    # social: 0.0 (unverified)
    # comp: 0.35*10 + 0.35*10 + 0.30*0 = 7.0 (weights NOT renormalized)
    assert candidate.momentum_score == 10.0
    assert candidate.safety_score == 10.0
    assert candidate.social_score == 0.0
    assert candidate.composite == 7.0


def test_picker_class_score_with_social_result(scoring_config: ScoringConfig) -> None:
    picker = Picker(scoring_config)
    token = create_mock_token("t1", 1000.0, 250.0)
    verdict = JudgeVerdict(
        token_address="t1",
        concentration_exit_risk_prob=0.2,
        momentum_already_spent_prob=0.1,
        volume_shape=VolumeShape.crowd,
        volume_shape_prob=0.8,
        account_authenticity_score=5.0,
        composite_alpha_score=8.0,
        pass_verdict=True,
    )
    social_res = SocialResult(
        check=CheckResult(passed=True),
        profile=SocialProfile(
            handle="x",
            account_age_days=10,
            followers_count=100,
            tweet_count=50,
            has_recycled_history=False,
            is_bot_swarm=False,
            effort_score=6.0,
        ),
        verified=True,
    )

    candidate = picker.score(token, social_res, verdict)
    # momentum: clamp((250/1000)/0.5, 0, 1)*10 = 5.0
    # safety: 10*(1 - 0.2) = 8.0
    # social: 6.0
    # composite: 0.35*5.0 + 0.35*8.0 + 0.30*6.0 = 1.75 + 2.80 + 1.80 = 6.35
    assert candidate.momentum_score == 5.0
    assert candidate.safety_score == 8.0
    assert candidate.social_score == 6.0
    assert candidate.composite == 6.35


def test_pick_candidate_highest_score(scoring_config: ScoringConfig) -> None:
    c1 = Candidate(
        token=create_mock_token("t1", 1000.0, 250.0),
        verdict=JudgeVerdict(
            token_address="t1",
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
        social_score=8.0,
        composite=7.3,
        evidence_ts=1000,
    )
    c2 = Candidate(
        token=create_mock_token("t2", 1000.0, 250.0),
        verdict=JudgeVerdict(
            token_address="t2",
            concentration_exit_risk_prob=0.0,
            momentum_already_spent_prob=0.1,
            volume_shape=VolumeShape.crowd,
            volume_shape_prob=0.8,
            account_authenticity_score=5.0,
            composite_alpha_score=8.0,
            pass_verdict=True,
        ),
        momentum_score=5.0,
        safety_score=10.0,
        social_score=8.0,
        composite=7.65,
        evidence_ts=1000,
    )

    picked = pick_candidate([c1, c2], scoring_config)
    assert picked == c2


def test_pick_candidate_complete_tie_breaking_ladder_S5_PICK(
    scoring_config: ScoringConfig,
) -> None:
    """[[S5-PICK]] Ties: lower concentration risk, then greater liquidity,
    then (network,address)."""
    # 1. Composite tie broken by lower concentration risk
    c_higher_risk = Candidate(
        token=create_mock_token("t1", 1000.0, 250.0),
        verdict=JudgeVerdict(
            token_address="t1",
            concentration_exit_risk_prob=0.10,
            momentum_already_spent_prob=0.1,
            volume_shape=VolumeShape.crowd,
            volume_shape_prob=0.8,
            account_authenticity_score=5.0,
            composite_alpha_score=8.0,
            pass_verdict=True,
        ),
        momentum_score=5.0,
        safety_score=9.0,
        social_score=8.0,
        composite=7.5,
        evidence_ts=1000,
    )
    c_lower_risk = Candidate(
        token=create_mock_token("t2", 500.0, 250.0),
        verdict=JudgeVerdict(
            token_address="t2",
            concentration_exit_risk_prob=0.05,
            momentum_already_spent_prob=0.1,
            volume_shape=VolumeShape.crowd,
            volume_shape_prob=0.8,
            account_authenticity_score=5.0,
            composite_alpha_score=8.0,
            pass_verdict=True,
        ),
        momentum_score=5.0,
        safety_score=9.0,
        social_score=8.0,
        composite=7.5,
        evidence_ts=1000,
    )
    assert pick_candidate([c_higher_risk, c_lower_risk], scoring_config) == c_lower_risk

    # 2. Risk tie broken by greater liquidity
    c_low_liq = Candidate(
        token=create_mock_token("t3", 1000.0, 250.0),
        verdict=JudgeVerdict(
            token_address="t3",
            concentration_exit_risk_prob=0.05,
            momentum_already_spent_prob=0.1,
            volume_shape=VolumeShape.crowd,
            volume_shape_prob=0.8,
            account_authenticity_score=5.0,
            composite_alpha_score=8.0,
            pass_verdict=True,
        ),
        momentum_score=5.0,
        safety_score=9.0,
        social_score=8.0,
        composite=7.5,
        evidence_ts=1000,
    )
    c_high_liq = Candidate(
        token=create_mock_token("t4", 5000.0, 250.0),
        verdict=JudgeVerdict(
            token_address="t4",
            concentration_exit_risk_prob=0.05,
            momentum_already_spent_prob=0.1,
            volume_shape=VolumeShape.crowd,
            volume_shape_prob=0.8,
            account_authenticity_score=5.0,
            composite_alpha_score=8.0,
            pass_verdict=True,
        ),
        momentum_score=5.0,
        safety_score=9.0,
        social_score=8.0,
        composite=7.5,
        evidence_ts=1000,
    )
    assert pick_candidate([c_low_liq, c_high_liq], scoring_config) == c_high_liq

    # 3. Liquidity tie broken by (network, address)
    c_solana = Candidate(
        token=create_mock_token("addr_b", 5000.0, 250.0, network=Network.solana),
        verdict=JudgeVerdict(
            token_address="addr_b",
            concentration_exit_risk_prob=0.05,
            momentum_already_spent_prob=0.1,
            volume_shape=VolumeShape.crowd,
            volume_shape_prob=0.8,
            account_authenticity_score=5.0,
            composite_alpha_score=8.0,
            pass_verdict=True,
        ),
        momentum_score=5.0,
        safety_score=9.0,
        social_score=8.0,
        composite=7.5,
        evidence_ts=1000,
    )
    c_base = Candidate(
        token=create_mock_token("addr_a", 5000.0, 250.0, network=Network.base),
        verdict=JudgeVerdict(
            token_address="addr_a",
            concentration_exit_risk_prob=0.05,
            momentum_already_spent_prob=0.1,
            volume_shape=VolumeShape.crowd,
            volume_shape_prob=0.8,
            account_authenticity_score=5.0,
            composite_alpha_score=8.0,
            pass_verdict=True,
        ),
        momentum_score=5.0,
        safety_score=9.0,
        social_score=8.0,
        composite=7.5,
        evidence_ts=1000,
    )
    # 'base' comes before 'solana'
    assert pick_candidate([c_solana, c_base], scoring_config) == c_base


def test_pick_candidate_all_below_threshold_logs_standing_down_S5_PICK(
    scoring_config: ScoringConfig, caplog: pytest.LogCaptureFixture
) -> None:
    """[[S5-PICK]] Otherwise journal/emit exactly NO PRIME SETUP. STANDING DOWN.
    No bench is applied solely for losing the ranking competition or falling below threshold."""
    c1 = Candidate(
        token=create_mock_token("t1", 1000.0, 250.0),
        verdict=JudgeVerdict(
            token_address="t1",
            concentration_exit_risk_prob=0.1,
            momentum_already_spent_prob=0.1,
            volume_shape=VolumeShape.crowd,
            volume_shape_prob=0.8,
            account_authenticity_score=5.0,
            composite_alpha_score=8.0,
            pass_verdict=True,
        ),
        momentum_score=0.0,
        safety_score=0.0,
        social_score=0.0,
        composite=2.0,
        evidence_ts=1000,
    )

    with caplog.at_level(logging.INFO):
        picked = pick_candidate([c1], scoring_config)
    assert picked is None
    assert "NO PRIME SETUP. STANDING DOWN." in caplog.text


@pytest.mark.asyncio
async def test_recheck_and_reserve_S5_RECHECK(scoring_config: ScoringConfig) -> None:
    """[[S5-RECHECK]] Before entry, recheck bench, circuit/reconciliation state and position lock
    and acquire the durable reservation (§8). Do not queue runners-up."""
    candidate = Candidate(
        token=create_mock_token("t1", 1000.0, 250.0),
        verdict=JudgeVerdict(
            token_address="t1",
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
        social_score=8.0,
        composite=7.5,
        evidence_ts=1000,
    )

    mock_book = AsyncMock()
    mock_circuit = AsyncMock()

    # 1. Benched token fails recheck
    mock_book.is_benched.return_value = True
    ok = await recheck_and_reserve(
        candidate=candidate,
        book=mock_book,
        circuit_breaker=mock_circuit,
        position_key="pos_1",
        entry_price=1.0,
        size_usd=100.0,
        trailing_stop_price=0.85,
    )
    assert ok is False

    # 2. Circuit breaker triggered fails recheck
    mock_book.is_benched.return_value = False
    mock_circuit.entry_allowed.return_value = CheckResult(
        passed=False, reason=OperationalReason.circuit_halt
    )
    ok = await recheck_and_reserve(
        candidate=candidate,
        book=mock_book,
        circuit_breaker=mock_circuit,
        position_key="pos_1",
        entry_price=1.0,
        size_usd=100.0,
        trailing_stop_price=0.85,
    )
    assert ok is False

    # 3. Existing active position fails recheck
    mock_circuit.entry_allowed.return_value = CheckResult(passed=True)
    mock_book.has_active_position.return_value = True
    ok = await recheck_and_reserve(
        candidate=candidate,
        book=mock_book,
        circuit_breaker=mock_circuit,
        position_key="pos_1",
        entry_price=1.0,
        size_usd=100.0,
        trailing_stop_price=0.85,
    )
    assert ok is False

    # 4. Clean state acquires reservation in book
    mock_book.has_active_position.return_value = False
    mock_book.try_reserve_position.return_value = True
    ok = await recheck_and_reserve(
        candidate=candidate,
        book=mock_book,
        circuit_breaker=mock_circuit,
        position_key="pos_1",
        entry_price=1.0,
        size_usd=100.0,
        trailing_stop_price=0.85,
    )
    assert ok is True
    mock_book.try_reserve_position.assert_called_once()
