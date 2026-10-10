import logging
import time
from typing import Any, Sequence

from config import ScoringConfig
from database.book import Book
from models.contracts import Candidate, JudgeVerdict, SocialProfile, SocialResult
from models.schemas import NormalizedToken

logger = logging.getLogger(__name__)


def _compute_scores(
    token: NormalizedToken,
    verdict: JudgeVerdict,
    social_profile: SocialProfile | None,
    social_verified: bool,
    config: ScoringConfig,
) -> tuple[float, float, float, float]:
    """[[S5-SCALE]] Correct the v1 mixed-units formula. All three components are 0–10:
    momentum = 10 * clamp((volume_5m_usd / liquidity_usd) / scoring.vol_liq_ratio_cap, 0, 1)
    safety   = 10 * (1 - verdict.concentration_exit_risk_prob)
    social   = verified_social.effort_score, or 0 when unverified
    composite = weights.momentum*momentum + weights.safety*safety + weights.social*social
    """
    vol_liq_ratio = token.volume_5m_usd / token.liquidity_usd if token.liquidity_usd > 0 else 0.0
    momentum_raw = vol_liq_ratio / config.vol_liq_ratio_cap
    momentum_score = 10.0 * max(0.0, min(1.0, momentum_raw))

    safety_score = 10.0 * max(0.0, min(1.0, (1.0 - verdict.concentration_exit_risk_prob)))

    if social_verified and social_profile is not None:
        social_score = max(0.0, min(10.0, float(social_profile.effort_score)))
    else:
        # No-social candidates retain their zero component; weights are never renormalized
        social_score = 0.0

    weights = config.weights
    composite = (
        weights.momentum * momentum_score
        + weights.safety * safety_score
        + weights.social * social_score
    )
    composite = max(0.0, min(10.0, composite))

    return (
        round(momentum_score, 4),
        round(safety_score, 4),
        round(social_score, 4),
        round(composite, 4),
    )


class Picker:
    def __init__(self, config: ScoringConfig):
        self.config = config
        if config.vol_liq_ratio_cap <= 0:
            raise ValueError("vol_liq_ratio_cap must be strictly positive")

    def score(
        self,
        token: NormalizedToken,
        social: SocialResult | SocialProfile | None,
        verdict: JudgeVerdict,
        evidence_ts: int | None = None,
    ) -> Candidate:
        if evidence_ts is None:
            evidence_ts = int(time.time())

        social_verified = False
        profile: SocialProfile | None = None
        if isinstance(social, SocialResult):
            social_verified = social.verified and social.check.passed and social.profile is not None
            profile = social.profile
        elif isinstance(social, SocialProfile):
            social_verified = social.effort_score > 0
            profile = social

        mom, safe, soc, comp = _compute_scores(
            token=token,
            verdict=verdict,
            social_profile=profile,
            social_verified=social_verified,
            config=self.config,
        )

        return Candidate(
            token=token,
            social=profile,
            social_verified=social_verified,
            verdict=verdict,
            momentum_score=mom,
            safety_score=safe,
            social_score=soc,
            composite=comp,
            evidence_ts=evidence_ts,
        )

    def pick(self, candidates: Sequence[Candidate]) -> Candidate | None:
        valid = [c for c in candidates if c.composite >= self.config.min_composite]
        if not valid:
            print("NO PRIME SETUP. STANDING DOWN.")
            logger.info("NO PRIME SETUP. STANDING DOWN.")
            return None

        # [[S5-PICK]] Ties: lower concentration risk, then greater liquidity,
        # then (network, address).
        def sort_key(c: Candidate) -> tuple[float, float, float, str, str]:
            return (
                -c.composite,
                c.verdict.concentration_exit_risk_prob,
                -c.token.liquidity_usd,
                c.token.network.value,
                c.token.address,
            )

        valid_sorted = sorted(valid, key=sort_key)
        return valid_sorted[0]


def score_candidates(
    token: NormalizedToken,
    verdict: JudgeVerdict,
    social: SocialProfile | None,
    social_verified: bool,
    config: ScoringConfig,
    evidence_ts: int,
) -> Candidate:
    mom, safe, soc, comp = _compute_scores(
        token=token,
        verdict=verdict,
        social_profile=social,
        social_verified=social_verified,
        config=config,
    )
    return Candidate(
        token=token,
        social=social,
        social_verified=social_verified,
        verdict=verdict,
        momentum_score=mom,
        safety_score=safe,
        social_score=soc,
        composite=comp,
        evidence_ts=evidence_ts,
    )


def pick_candidate(candidates: Sequence[Candidate], config: ScoringConfig) -> Candidate | None:
    picker = Picker(config)
    return picker.pick(candidates)


async def recheck_and_reserve(
    candidate: Candidate,
    book: Book,
    circuit_breaker: Any,
    position_key: str,
    entry_price: float,
    size_usd: float,
    trailing_stop_price: float,
    now: int | None = None,
) -> bool:
    """[[S5-RECHECK]] Before entry, recheck bench, circuit/reconciliation state and position lock
    and acquire the durable reservation (§8). Do not queue runners-up for later automatic entry."""
    # 1. Recheck bench
    if await book.is_benched(candidate.token.network.value, candidate.token.address):
        logger.info(f"Token {candidate.token.address} is benched; standing down.")
        return False

    # 2. Recheck circuit breaker
    cb_check = await circuit_breaker.entry_allowed()
    if not cb_check.passed:
        logger.info(f"Circuit breaker prevents entry: {cb_check.reason}")
        return False

    # 3. Recheck active position lock
    if await book.has_active_position():
        logger.info("Active position lock already held; standing down.")
        return False

    # 4. Acquire durable reservation
    reserved = await book.try_reserve_position(
        position_key=position_key,
        ticker=candidate.token.ticker,
        token_address=candidate.token.address,
        network=candidate.token.network.value,
        entry_price=entry_price,
        size_usd=size_usd,
        trailing_stop_price=trailing_stop_price,
        now=now,
    )
    if not reserved:
        logger.info(f"Reservation failed for {candidate.token.address}.")
        return False

    return True
