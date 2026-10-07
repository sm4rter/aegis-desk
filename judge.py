import json
from typing import Any

from config import LlmConfig
from models.contracts import CheckResult, JudgeResult, JudgeVerdict, Reason, VolumeShape
from models.schemas import NormalizedToken, SocialProfile


class Judge:
    def __init__(self, config: LlmConfig, llm_client: Any = None):
        self.config = config
        self.llm_client = llm_client

    def _prepare_payload(self, token: NormalizedToken, social: SocialProfile | None) -> str:
        payload: dict[str, Any] = {
            "network": token.network.value,
            "address": token.address,
            "liquidity_usd": token.liquidity_usd,
            "volume_5m_usd": token.volume_5m_usd,
            "volume_24h_usd": token.volume_24h_usd,
            "market_cap_usd": token.market_cap_usd,
            "buys_5m": token.buys_5m,
            "sells_5m": token.sells_5m,
            "buys_1h": token.buys_1h,
            "sells_1h": token.sells_1h,
            "price_change_5m": token.price_change_5m,
            "price_change_1h": token.price_change_1h,
            "top_10_holder_percent": token.top_10_holder_percent
            if token.top_10_holder_percent is not None
            else "unknown",
            "top_1_holder_percent": token.top_1_holder_percent
            if token.top_1_holder_percent is not None
            else "unknown",
        }
        if social:
            payload["social"] = {
                "effort_score": social.effort_score,
                "account_age_days": social.account_age_days,
                "followers_count": social.followers_count,
            }
        else:
            payload["social"] = "unknown"

        return json.dumps(payload)

    def evaluate(self, token: NormalizedToken, social: SocialProfile | None = None) -> JudgeResult:
        payload = self._prepare_payload(token, social)

        try:
            verdict: JudgeVerdict = self.llm_client.parse(
                prompt=payload, schema=JudgeVerdict, timeout=self.config.timeout_ms
            )
        except Exception:
            return JudgeResult(
                check=CheckResult(passed=False, reason=Reason.data_unavailable, transient=True),
                transient=True,
            )

        if verdict.token_address != token.address:
            return JudgeResult(
                check=CheckResult(passed=False, reason=Reason.data_unavailable, transient=True),
                transient=True,
            )

        if social and social.effort_score > 0:  # simplified verified check for now
            thresholds = self.config.thresholds
        else:
            thresholds = self.config.thresholds_no_social

        if verdict.volume_shape == VolumeShape.wash:
            return JudgeResult(
                check=CheckResult(passed=False, reason=Reason.wash_trading, transient=False),
                transient=False,
                verdict=verdict,
            )

        if verdict.momentum_already_spent_prob >= thresholds["max_momentum_spent"]:
            return JudgeResult(
                check=CheckResult(passed=False, reason=Reason.momentum_spent, transient=False),
                transient=False,
                verdict=verdict,
            )

        if (
            verdict.volume_shape != VolumeShape.crowd
            or verdict.volume_shape_prob <= thresholds["min_crowd_prob"]
        ):
            return JudgeResult(
                check=CheckResult(passed=False, reason=Reason.shape_weak, transient=False),
                transient=False,
                verdict=verdict,
            )

        if verdict.concentration_exit_risk_prob >= thresholds["max_concentration_exit_risk"]:
            return JudgeResult(
                check=CheckResult(passed=False, reason=Reason.llm_reject, transient=False),
                transient=False,
                verdict=verdict,
            )

        min_auth = thresholds.get("min_authenticity")
        if min_auth is not None and verdict.account_authenticity_score < min_auth:
            return JudgeResult(
                check=CheckResult(passed=False, reason=Reason.llm_reject, transient=False),
                transient=False,
                verdict=verdict,
            )

        if not verdict.pass_verdict:
            return JudgeResult(
                check=CheckResult(passed=False, reason=Reason.llm_reject, transient=False),
                transient=False,
                verdict=verdict,
            )

        return JudgeResult(check=CheckResult(passed=True), verdict=verdict, transient=False)
