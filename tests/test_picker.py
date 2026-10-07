# mypy: ignore-errors
import logging
from typing import Any

import pytest

from config import ScoringConfig, ScoringWeightsConfig
from models.contracts import Candidate, JudgeVerdict, Network, SocialProfile, VolumeShape
from models.schemas import NormalizedToken
from picker import pick_candidate, score_candidates


@pytest.fixture
def scoring_config() -> Any:  # type: ignore
    return ScoringConfig(
        weights=ScoringWeightsConfig(momentum=0.35, safety=0.35, social=0.30),
        vol_liq_ratio_cap=0.5,
        min_composite=6.5,
    )


def create_mock_token(address, liquidity, vol_5m) -> Any:  # type: ignore
    return NormalizedToken(
        network=Network.solana,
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


def test_score_candidates_calculates_components(scoring_config) -> None:  # type: ignore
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


def test_score_candidates_unverified_social_is_zero(scoring_config) -> None:  # type: ignore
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
    # comp: 3.5 + 3.5 = 7.0
    assert candidate.momentum_score == 10.0
    assert candidate.safety_score == 10.0
    assert candidate.social_score == 0.0
    assert candidate.composite == 7.0


def test_pick_candidate(scoring_config, caplog) -> None:  # type: ignore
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


def test_pick_candidate_ties(scoring_config) -> None:  # type: ignore
    # Tie composite. Tie-breaker: lower concentration risk.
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
        token=create_mock_token("t2", 2000.0, 250.0),
        verdict=JudgeVerdict(
            token_address="t2",
            concentration_exit_risk_prob=0.05,  # better concentration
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

    picked = pick_candidate([c1, c2], scoring_config)
    assert picked == c2


def test_pick_candidate_all_below_threshold(scoring_config, caplog) -> None:  # type: ignore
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
