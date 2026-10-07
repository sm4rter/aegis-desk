import logging
from typing import Sequence

from config import ScoringConfig
from models.contracts import Candidate, JudgeVerdict, SocialProfile
from models.schemas import NormalizedToken

logger = logging.getLogger(__name__)


def score_candidates(
    token: NormalizedToken,
    verdict: JudgeVerdict,
    social: SocialProfile | None,
    social_verified: bool,
    config: ScoringConfig,
    evidence_ts: int,
) -> Candidate:

    vol_liq_ratio = token.volume_5m_usd / token.liquidity_usd if token.liquidity_usd > 0 else 0.0
    momentum_raw = vol_liq_ratio / config.vol_liq_ratio_cap
    momentum_score = 10.0 * max(0.0, min(1.0, momentum_raw))

    safety_score = 10.0 * (1.0 - verdict.concentration_exit_risk_prob)

    if social_verified and social is not None:
        social_score = social.effort_score
    else:
        social_score = 0.0

    weights = config.weights
    composite = (
        weights.momentum * momentum_score
        + weights.safety * safety_score
        + weights.social * social_score
    )

    return Candidate(
        token=token,
        social=social,
        social_verified=social_verified,
        verdict=verdict,
        momentum_score=round(momentum_score, 4),
        safety_score=round(safety_score, 4),
        social_score=round(social_score, 4),
        composite=round(composite, 4),
        evidence_ts=evidence_ts,
    )


def pick_candidate(candidates: Sequence[Candidate], config: ScoringConfig) -> Candidate | None:
    valid = [c for c in candidates if c.composite >= config.min_composite]
    if not valid:
        logger.info("NO PRIME SETUP. STANDING DOWN.")
        return None

    def sort_key(c: Candidate) -> tuple[float, float, float, str, str]:
        return (
            c.composite,
            -c.verdict.concentration_exit_risk_prob,
            c.token.liquidity_usd,
            c.token.network.value,
            c.token.address,
        )

    valid_sorted = sorted(valid, key=sort_key, reverse=True)
    return valid_sorted[0]
