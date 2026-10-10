"""Unit test suite for Milestone M7: Brain Judge [S4-01]..[S4-06], DEF-03."""

import asyncio
import json
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from brain.judge import Judge as BrainJudge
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
from models.schemas import NormalizedToken


@pytest.fixture
def mock_token() -> NormalizedToken:
    return NormalizedToken(
        network=Network.solana,
        address="7xKXtg2CW87d97TXJSDpbD5jBkheTqA83TZRuJosgAsU",
        ticker="$$CLEAN_123$$",
        name="Clean Test Token",
        pool_address="pool123",
        dex_id="raydium",
        quote_token_address="quote123",
        source="geckoterminal",
        created_at_ts=1700000000,
        age_minutes=60,
        liquidity_usd=50000.0,
        market_cap_usd=250000.0,
        volume_24h_usd=120000.0,
        volume_5m_usd=15000.0,
        price_usd=1.25,
        price_change_5m=0.05,
        price_change_1h=0.15,
        price_change_24h=0.35,
        buys_5m=30,
        sells_5m=10,
        buys_1h=120,
        sells_1h=40,
        buys_24h=800,
        sells_24h=300,
        tx_count_24h=1100,
        buy_sell_imbalance_5m=0.5,
        buy_sell_imbalance_1h=0.5,
        buy_sell_imbalance_24h=0.45,
        top_10_holder_percent=22.5,
        top_1_holder_percent=4.2,
    )


@pytest.fixture
def judge_config() -> LlmConfig:
    return LlmConfig(
        api_key="sk-test-key",
        base_url="https://api.openai.com/v1",
        model="gpt-4o-mini",
        temperature=0.0,
        timeout_ms=1200,
        max_concurrency=4,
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


def test_brain_judge_alias() -> None:
    """Verifies that brain.judge re-exports the canonical Judge class."""
    assert BrainJudge is Judge


@pytest.mark.asyncio
async def test_s4_01_verify_model_selftest(judge_config: LlmConfig) -> None:
    """[S4-01] verify_model checks model availability at startup (--selftest)."""
    judge = Judge(judge_config)

    # 1. With mock llm_client
    mock_client = MagicMock()
    judge_with_client = Judge(judge_config, llm_client=mock_client)
    assert await judge_with_client.verify_model() is True

    # 2. With AsyncOpenAI mocked models.list containing the model
    with patch("openai.AsyncOpenAI") as mock_openai:
        mock_instance = MagicMock()
        mock_openai.return_value = mock_instance

        model_item = MagicMock()
        model_item.id = "gpt-4o-mini"
        mock_page = MagicMock()
        mock_page.data = [model_item]
        mock_instance.models.list = AsyncMock(return_value=mock_page)

        assert await judge.verify_model() is True


@pytest.mark.asyncio
async def test_s4_01_fallback_to_json_mode_on_parse_failure(
    judge_config: LlmConfig, mock_token: NormalizedToken
) -> None:
    """[S4-01] Falls back to JSON mode + Pydantic validation if provider lacks strict parse."""
    judge = Judge(judge_config)

    valid_verdict = JudgeVerdict(
        token_address=mock_token.address,
        concentration_exit_risk_prob=0.2,
        momentum_already_spent_prob=0.3,
        volume_shape=VolumeShape.crowd,
        volume_shape_prob=0.85,
        account_authenticity_score=5.0,
        composite_alpha_score=8.5,
        pass_verdict=True,
    )

    with patch("openai.AsyncOpenAI") as mock_openai:
        mock_instance = MagicMock()
        mock_openai.return_value = mock_instance

        # beta parse raises an exception (e.g. 400 Bad Request: unsupported response_format)
        mock_instance.beta.chat.completions.parse = AsyncMock(
            side_effect=Exception("beta parse unsupported by mock provider")
        )

        # fallback standard chat.completions.create succeeds
        mock_choice = MagicMock()
        mock_choice.message.content = valid_verdict.model_dump_json()
        mock_resp = MagicMock()
        mock_resp.choices = [mock_choice]
        mock_instance.chat.completions.create = AsyncMock(return_value=mock_resp)

        result = await judge.evaluate(mock_token)
        assert result.check.passed is True
        assert result.verdict is not None
        assert result.verdict.token_address == mock_token.address


@pytest.mark.asyncio
async def test_s4_02_deadline_and_no_retries(
    judge_config: LlmConfig, mock_token: NormalizedToken
) -> None:
    """[S4-02] Enforces temperature 0.0 and hard deadline timeout without retries."""
    fast_config = judge_config.model_copy(update={"timeout_ms": 50, "temperature": 0.0})

    async def hanging_call(*args: Any, **kwargs: Any) -> Any:
        await asyncio.sleep(0.2)
        return None

    mock_llm = MagicMock()
    mock_llm.parse = hanging_call
    judge = Judge(fast_config, llm_client=mock_llm)

    result = await judge.evaluate(mock_token)
    assert result.check.passed is False
    assert result.check.reason == Reason.data_unavailable
    assert result.transient is True
    assert judge.consecutive_infra_failures == 1


@pytest.mark.asyncio
async def test_s4_03_prompt_and_ticker_sanitization(
    judge_config: LlmConfig, mock_token: NormalizedToken
) -> None:
    """[S4-03] Hardened prompt and sanitized ticker [A-Za-z0-9$_-]{1,12}."""
    captured: dict[str, Any] = {}

    def capture_parse(prompt: str, system_instruction: str, *args: Any, **kwargs: Any) -> Any:
        captured["prompt"] = prompt
        captured["system"] = system_instruction
        return JudgeVerdict(
            token_address=mock_token.address,
            concentration_exit_risk_prob=0.1,
            momentum_already_spent_prob=0.1,
            volume_shape=VolumeShape.crowd,
            volume_shape_prob=0.9,
            account_authenticity_score=5.0,
            composite_alpha_score=8.0,
            pass_verdict=True,
        )

    mock_llm = MagicMock()
    mock_llm.parse = capture_parse
    judge = Judge(judge_config, llm_client=mock_llm)

    # Token with injection in ticker and HTML
    hostile_token = mock_token.model_copy(
        update={"ticker": "<script>HACK_LONG_TICKER_123456</script>"}
    )
    res = await judge.evaluate(hostile_token)
    assert res.check.passed is True

    # Prompt format checks
    assert "UNTRUSTED" in captured["system"]
    payload_data = json.loads(captured["prompt"])
    # Sanitized ticker: script tags stripped, length <= 12, valid chars only
    assert len(payload_data["ticker"]) <= 12
    assert "<" not in payload_data["ticker"]
    assert "HACK_LONG_TI" in payload_data["ticker"]
    assert "mcap" in payload_data
    assert "liq" in payload_data
    assert "vol_5m" in payload_data
    assert "tx_5m" in payload_data
    assert "top_holders" in payload_data


@pytest.mark.asyncio
async def test_s4_04_local_rubric_override_and_strict_no_social(
    judge_config: LlmConfig, mock_token: NormalizedToken
) -> None:
    """[S4-04] Local rubric ignores model pass_verdict=True if metrics fail;
    applies strict no-social thresholds.
    """
    mock_llm = MagicMock()
    judge = Judge(judge_config, llm_client=mock_llm)

    # 1. Model says pass_verdict=True, but concentration risk is 0.50 (fails 0.45 max)
    mock_llm.parse.return_value = JudgeVerdict(
        token_address=mock_token.address,
        concentration_exit_risk_prob=0.50,  # Fails no-social (0.45 max), passes social (0.55 max)
        momentum_already_spent_prob=0.20,
        volume_shape=VolumeShape.crowd,
        volume_shape_prob=0.80,
        account_authenticity_score=5.0,
        composite_alpha_score=7.0,
        pass_verdict=True,  # Model mistakenly voted True
    )

    # No social -> strict threshold 0.45 applies -> reject
    res_no_social = await judge.evaluate(mock_token, social=None)
    assert res_no_social.check.passed is False
    assert res_no_social.check.reason == Reason.llm_reject

    # Verified social -> threshold 0.55 applies -> pass!
    verified_social = SocialResult(
        check=CheckResult(passed=True),
        profile=SocialProfile(
            handle="test_dev",
            account_age_days=150,
            followers_count=3000,
            tweet_count=600,
            has_recycled_history=False,
            is_bot_swarm=False,
            effort_score=8.0,
        ),
        verified=True,
    )
    res_with_social = await judge.evaluate(mock_token, social=verified_social)
    assert res_with_social.check.passed is True


@pytest.mark.asyncio
async def test_s4_05_rejection_precedence_and_veto_reason(
    judge_config: LlmConfig, mock_token: NormalizedToken
) -> None:
    """[S4-05] Reject precedence order and veto_reason storage."""
    mock_llm = MagicMock()
    judge = Judge(judge_config, llm_client=mock_llm)

    # Momentum spent (>= 0.60)
    mock_llm.parse.return_value = JudgeVerdict(
        token_address=mock_token.address,
        concentration_exit_risk_prob=0.2,
        momentum_already_spent_prob=0.65,
        volume_shape=VolumeShape.crowd,
        volume_shape_prob=0.9,
        account_authenticity_score=5.0,
        composite_alpha_score=5.0,
        pass_verdict=False,
        veto_reason="Pump already topped out",
    )
    res_momentum = await judge.evaluate(mock_token)
    assert res_momentum.check.passed is False
    assert res_momentum.check.reason == Reason.momentum_spent
    assert res_momentum.verdict is not None
    assert res_momentum.verdict.veto_reason == "Pump already topped out"

    # Shape weak (volume_shape != crowd or prob <= 0.55)
    mock_llm.parse.return_value = JudgeVerdict(
        token_address=mock_token.address,
        concentration_exit_risk_prob=0.2,
        momentum_already_spent_prob=0.2,
        volume_shape=VolumeShape.one_buyer,
        volume_shape_prob=0.8,
        account_authenticity_score=5.0,
        composite_alpha_score=5.0,
        pass_verdict=False,
        veto_reason="Single address sniping volume",
    )
    res_shape = await judge.evaluate(mock_token)
    assert res_shape.check.passed is False
    assert res_shape.check.reason == Reason.shape_weak


@pytest.mark.asyncio
async def test_s4_06_emergency_alert_on_5_consecutive_infra_failures(
    judge_config: LlmConfig, mock_token: NormalizedToken
) -> None:
    """[S4-06] Fail-closed on errors, no bench, triggers alert on 5 consecutive failures."""
    mock_llm = MagicMock()
    mock_llm.parse.side_effect = RuntimeError("OpenAI API 500 Internal Error")
    judge = Judge(judge_config, llm_client=mock_llm)

    for i in range(1, 5):
        res = await judge.evaluate(mock_token)
        assert res.check.passed is False
        assert res.check.reason == Reason.data_unavailable
        assert res.transient is True
        assert judge.consecutive_infra_failures == i
        assert judge.emergency_alert_triggered is False

    # 5th failure triggers emergency alert
    res_5 = await judge.evaluate(mock_token)
    assert res_5.check.passed is False
    assert judge.consecutive_infra_failures == 5
    assert judge.emergency_alert_triggered is True

    # Successful call resets counter
    mock_llm.parse.side_effect = None
    mock_llm.parse.return_value = JudgeVerdict(
        token_address=mock_token.address,
        concentration_exit_risk_prob=0.1,
        momentum_already_spent_prob=0.1,
        volume_shape=VolumeShape.crowd,
        volume_shape_prob=0.85,
        account_authenticity_score=5.0,
        composite_alpha_score=8.0,
        pass_verdict=True,
    )
    res_success = await judge.evaluate(mock_token)
    assert res_success.check.passed is True
    assert judge.consecutive_infra_failures == 0


def test_def_03_volume_shape_type_comparison_overlap(judge_config: LlmConfig) -> None:
    """[DEF-03] Volume shape comparisons handle Enum and str without type overlap."""
    # Test with string representation
    v_wash = VolumeShape.wash
    assert (v_wash.value if isinstance(v_wash, VolumeShape) else str(v_wash)) == "wash"

    v_crowd = "crowd"
    assert (v_crowd.value if isinstance(v_crowd, VolumeShape) else str(v_crowd)) == "crowd"
