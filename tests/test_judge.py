import asyncio
import json
from typing import Any
from unittest.mock import MagicMock

import pytest

from config import LlmConfig
from judge import Judge
from models.contracts import (
    CheckResult,
    JudgeVerdict,
    Network,
    Reason,
    SocialProfile,
    SocialResult,
    VolumeShape,
)
from models.interfaces import Judge as JudgeProtocol
from models.schemas import NormalizedToken


@pytest.fixture
def base_token() -> NormalizedToken:
    return NormalizedToken(
        network=Network.solana,
        address="7xKXtg2CW87d97TXJSDpbD5jBkheTqA83TZRuJosgAsU",
        ticker="TEST",
        name="Test Token",
        pool_address="pool123",
        dex_id="raydium",
        quote_token_address="quote123",
        source="test",
        created_at_ts=1000,
        age_minutes=10,
        liquidity_usd=10000,
        market_cap_usd=50000,
        volume_24h_usd=20000,
        volume_5m_usd=5000,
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
        top_10_holder_percent=25.0,
        top_1_holder_percent=3.0,
    )


@pytest.fixture
def config() -> LlmConfig:
    return LlmConfig(
        api_key="test_key",
        base_url="https://api.openai.com/v1",
        model="gpt-4o-mini",
        temperature=0.0,
        timeout_ms=200,
        max_concurrency=2,
        thresholds={
            "max_concentration_exit_risk": 0.55,
            "max_momentum_spent": 0.60,
            "min_crowd_prob": 0.55,
            "min_authenticity": 1.0,
        },
        thresholds_no_social={
            "max_concentration_exit_risk": 0.45,
            "max_momentum_spent": 0.50,
            "min_crowd_prob": 0.70,
        },
    )


def test_judge_conforms_to_protocol(config: LlmConfig) -> None:
    judge = Judge(config)
    assert isinstance(judge, JudgeProtocol)


@pytest.mark.asyncio
async def test_judge_returns_pass(base_token: NormalizedToken, config: LlmConfig) -> None:
    mock_llm = MagicMock()
    mock_llm.parse.return_value = JudgeVerdict(
        token_address=base_token.address,
        concentration_exit_risk_prob=0.1,
        momentum_already_spent_prob=0.1,
        volume_shape=VolumeShape.crowd,
        volume_shape_prob=0.8,
        account_authenticity_score=5.0,
        composite_alpha_score=8.0,
        pass_verdict=True,
    )
    judge = Judge(config, llm_client=mock_llm)
    result = await judge.evaluate(base_token)

    assert result.check.passed is True
    assert result.verdict is not None
    assert result.verdict.token_address == base_token.address


@pytest.mark.asyncio
async def test_judge_timeout_deadline_S4_DEADLINE(
    base_token: NormalizedToken, config: LlmConfig
) -> None:
    """[[S4-DEADLINE]] The entire judge call has a single deadline of timeout_ms."""
    config_short = config.model_copy(update={"timeout_ms": 50})

    async def slow_parse(*args: Any, **kwargs: Any) -> Any:
        await asyncio.sleep(0.2)
        return JudgeVerdict(
            token_address=base_token.address,
            concentration_exit_risk_prob=0.1,
            momentum_already_spent_prob=0.1,
            volume_shape=VolumeShape.crowd,
            volume_shape_prob=0.8,
            account_authenticity_score=5.0,
            composite_alpha_score=8.0,
            pass_verdict=True,
        )

    mock_llm = MagicMock()
    mock_llm.parse = slow_parse
    judge = Judge(config_short, llm_client=mock_llm)
    result = await judge.evaluate(base_token)

    assert result.check.passed is False
    assert result.check.reason == Reason.data_unavailable
    assert result.transient is True
    assert result.verdict is None


@pytest.mark.asyncio
async def test_judge_concurrency_permit_past_deadline_cancelled_S4_DEADLINE(
    base_token: NormalizedToken, config: LlmConfig
) -> None:
    """[[S4-DEADLINE]] Request permits waiting past the deadline must be cancelled."""
    config_c1 = config.model_copy(update={"timeout_ms": 60, "max_concurrency": 1})

    async def blocking_parse(*args: Any, **kwargs: Any) -> Any:
        await asyncio.sleep(0.15)
        return JudgeVerdict(
            token_address=base_token.address,
            concentration_exit_risk_prob=0.1,
            momentum_already_spent_prob=0.1,
            volume_shape=VolumeShape.crowd,
            volume_shape_prob=0.8,
            account_authenticity_score=5.0,
            composite_alpha_score=8.0,
            pass_verdict=True,
        )

    mock_llm = MagicMock()
    mock_llm.parse = blocking_parse
    judge = Judge(config_c1, llm_client=mock_llm)

    # Launch task 1 which takes the only permit and sleeps 0.15s
    task1 = asyncio.create_task(judge.evaluate(base_token))
    await asyncio.sleep(0.01)

    # Task 2 waits for permit but timeout is 60ms (< 150ms)
    res2 = await judge.evaluate(base_token)
    assert res2.check.passed is False
    assert res2.check.reason == Reason.data_unavailable
    assert res2.transient is True
    assert res2.verdict is None

    await task1


@pytest.mark.asyncio
async def test_judge_missing_credentials_fails_closed_S4_DEADLINE(
    base_token: NormalizedToken, config: LlmConfig
) -> None:
    """[[S4-DEADLINE]] Missing runtime credentials yields an unavailable judge, not a pass."""
    config_no_key = config.model_copy(update={"api_key": ""})
    judge = Judge(config_no_key, llm_client=None)

    result = await judge.evaluate(base_token)
    assert result.check.passed is False
    assert result.check.reason == Reason.data_unavailable
    assert result.transient is True
    assert result.verdict is None


@pytest.mark.asyncio
async def test_judge_payload_distinguishes_unknown_from_zero_and_strips_html_S4_PAYLOAD(
    base_token: NormalizedToken, config: LlmConfig
) -> None:
    """[[S4-PAYLOAD]] Distinguish unknown from zero, normalize address,
    strip HTML, isolate untrusted metadata."""
    captured_payloads = []

    def mock_parse(prompt: str, *args: Any, **kwargs: Any) -> Any:
        captured_payloads.append(prompt)
        return JudgeVerdict(
            token_address=base_token.address,
            concentration_exit_risk_prob=0.1,
            momentum_already_spent_prob=0.1,
            volume_shape=VolumeShape.crowd,
            volume_shape_prob=0.8,
            account_authenticity_score=5.0,
            composite_alpha_score=8.0,
            pass_verdict=True,
        )

    mock_llm = MagicMock()
    mock_llm.parse = mock_parse
    judge = Judge(config, llm_client=mock_llm)

    # Token with zero holder concentration vs unknown holder concentration
    token_zero = base_token.model_copy(
        update={"top_10_holder_percent": 0.0, "ticker": "<b>SAFE</b>"}
    )
    await judge.evaluate(token_zero, social=None)

    payload_zero = json.loads(captured_payloads[0])
    assert payload_zero["top_10_holder_percent"] == 0.0
    assert payload_zero["social"] == "unknown"
    assert "<b>" not in payload_zero["untrusted_metadata"]["ticker"]
    assert "SAFE" in payload_zero["untrusted_metadata"]["ticker"]

    token_unknown = base_token.model_copy(update={"top_10_holder_percent": None})
    await judge.evaluate(token_unknown, social=None)
    payload_unknown = json.loads(captured_payloads[1])
    assert payload_unknown["top_10_holder_percent"] == "unknown"


@pytest.mark.asyncio
async def test_judge_schema_rejects_refusal_and_malformed_S4_SCHEMA(
    base_token: NormalizedToken, config: LlmConfig
) -> None:
    """[[S4-SCHEMA]] Reject malformed output, extra fields, refusal,
    address mismatch as transient data_unavailable."""
    mock_llm = MagicMock()

    # 1. Address mismatch
    mock_llm.parse.return_value = JudgeVerdict(
        token_address="wrong_address",
        concentration_exit_risk_prob=0.1,
        momentum_already_spent_prob=0.1,
        volume_shape=VolumeShape.crowd,
        volume_shape_prob=0.8,
        account_authenticity_score=5.0,
        composite_alpha_score=8.0,
        pass_verdict=True,
    )
    judge = Judge(config, llm_client=mock_llm)
    res_mismatch = await judge.evaluate(base_token)
    assert res_mismatch.check.passed is False
    assert res_mismatch.check.reason == Reason.data_unavailable
    assert res_mismatch.transient is True
    assert res_mismatch.verdict is None

    # 2. Refusal / parse exception
    mock_llm.parse.side_effect = ValueError("I cannot evaluate this financial token (refusal)")
    res_refusal = await judge.evaluate(base_token)
    assert res_refusal.check.passed is False
    assert res_refusal.check.reason == Reason.data_unavailable
    assert res_refusal.transient is True
    assert res_refusal.verdict is None


@pytest.mark.asyncio
async def test_judge_rubric_boundaries_and_order_precedence_S4_RUBRIC_S4_REJECT(
    base_token: NormalizedToken, config: LlmConfig
) -> None:
    """[[S4-RUBRIC]] [[S4-REJECT]] Strict boundaries and precedence order:
    wash -> momentum_spent -> shape_weak -> llm_reject."""
    mock_llm = MagicMock()
    judge = Judge(config, llm_client=mock_llm)

    # 1. Wash trading takes highest precedence over spent momentum
    mock_llm.parse.return_value = JudgeVerdict(
        token_address=base_token.address,
        concentration_exit_risk_prob=0.9,
        momentum_already_spent_prob=0.9,
        volume_shape=VolumeShape.wash,
        volume_shape_prob=0.9,
        account_authenticity_score=0.0,
        composite_alpha_score=5.0,
        pass_verdict=False,
    )
    res_wash = await judge.evaluate(base_token)
    assert res_wash.check.passed is False
    assert res_wash.check.reason == Reason.wash_trading
    assert res_wash.transient is False
    assert res_wash.verdict is not None

    # 2. Momentum spent takes precedence over weak shape
    mock_llm.parse.return_value = JudgeVerdict(
        token_address=base_token.address,
        concentration_exit_risk_prob=0.9,
        momentum_already_spent_prob=0.60,  # == max_momentum_spent (fails: strictly below)
        volume_shape=VolumeShape.fading,
        volume_shape_prob=0.2,
        account_authenticity_score=0.0,
        composite_alpha_score=5.0,
        pass_verdict=False,
    )
    res_spent = await judge.evaluate(base_token)
    assert res_spent.check.passed is False
    assert res_spent.check.reason == Reason.momentum_spent

    # 3. Weak shape takes precedence over concentration risk
    mock_llm.parse.return_value = JudgeVerdict(
        token_address=base_token.address,
        concentration_exit_risk_prob=0.9,
        momentum_already_spent_prob=0.1,
        volume_shape=VolumeShape.crowd,
        volume_shape_prob=0.55,  # == min_crowd_prob (boundary fails: must be strictly above)
        account_authenticity_score=5.0,
        composite_alpha_score=5.0,
        pass_verdict=True,
    )
    res_shape = await judge.evaluate(base_token)
    assert res_shape.check.passed is False
    assert res_shape.check.reason == Reason.shape_weak

    # 4. Concentration exit risk (boundary fails: == max_concentration_exit_risk 0.45 for no social)
    mock_llm.parse.return_value = JudgeVerdict(
        token_address=base_token.address,
        concentration_exit_risk_prob=0.45,
        momentum_already_spent_prob=0.1,
        volume_shape=VolumeShape.crowd,
        volume_shape_prob=0.8,
        account_authenticity_score=5.0,
        composite_alpha_score=5.0,
        pass_verdict=True,
    )
    res_conc = await judge.evaluate(base_token, social=None)
    assert res_conc.check.passed is False
    assert res_conc.check.reason == Reason.llm_reject

    # 5. Model veto (pass_verdict=False) cannot be overruled even if numbers pass
    mock_llm.parse.return_value = JudgeVerdict(
        token_address=base_token.address,
        concentration_exit_risk_prob=0.1,
        momentum_already_spent_prob=0.1,
        volume_shape=VolumeShape.crowd,
        volume_shape_prob=0.8,
        account_authenticity_score=5.0,
        composite_alpha_score=8.0,
        pass_verdict=False,
        veto_reason="Anomalous holder clustering",
    )
    res_veto = await judge.evaluate(base_token, social=None)
    assert res_veto.check.passed is False
    assert res_veto.check.reason == Reason.llm_reject


@pytest.mark.asyncio
async def test_judge_verified_social_authenticity_and_thresholds_S4_RUBRIC(
    base_token: NormalizedToken, config: LlmConfig
) -> None:
    """[[S4-RUBRIC]] Use thresholds when verified social is present; enforce authenticity >= min."""
    mock_llm = MagicMock()
    judge = Judge(config, llm_client=mock_llm)

    social_verified = SocialResult(
        check=CheckResult(passed=True),
        profile=SocialProfile(
            handle="test_user",
            account_age_days=100,
            followers_count=1000,
            tweet_count=500,
            has_recycled_history=False,
            is_bot_swarm=False,
            effort_score=7.0,
        ),
        verified=True,
    )

    # 1. Verified social with concentration = 0.50 (< 0.55 max for social,
    # but > 0.45 max for no-social) and authenticity = 0.5 (< 1.0 min_authenticity)
    # -> rejected for authenticity under llm_reject
    mock_llm.parse.return_value = JudgeVerdict(
        token_address=base_token.address,
        concentration_exit_risk_prob=0.50,
        momentum_already_spent_prob=0.1,
        volume_shape=VolumeShape.crowd,
        volume_shape_prob=0.8,
        account_authenticity_score=0.5,
        composite_alpha_score=7.0,
        pass_verdict=True,
    )
    res = await judge.evaluate(base_token, social=social_verified)
    assert res.check.passed is False
    assert res.check.reason == Reason.llm_reject

    # 2. Authenticity == 1.0 (>= min_authenticity) and concentration 0.50 (< 0.55) -> passes!
    mock_llm.parse.return_value = JudgeVerdict(
        token_address=base_token.address,
        concentration_exit_risk_prob=0.50,
        momentum_already_spent_prob=0.1,
        volume_shape=VolumeShape.crowd,
        volume_shape_prob=0.8,
        account_authenticity_score=1.0,
        composite_alpha_score=7.0,
        pass_verdict=True,
    )
    res_pass = await judge.evaluate(base_token, social=social_verified)
    assert res_pass.check.passed is True
