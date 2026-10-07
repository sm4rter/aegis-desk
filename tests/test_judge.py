# mypy: ignore-errors
from typing import Any
from unittest.mock import MagicMock

import pytest

from config import LlmConfig
from judge import Judge
from models.contracts import JudgeVerdict, Network, Reason, VolumeShape
from models.schemas import NormalizedToken


@pytest.fixture
def base_token() -> Any:  # type: ignore
    return NormalizedToken(
        network=Network.solana,
        address="token123",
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
    )


@pytest.fixture
def config() -> Any:  # type: ignore
    return LlmConfig(
        api_key="test",
        base_url="test",
        model="test",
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


def test_judge_returns_pass(base_token, config) -> None:  # type: ignore
    mock_llm = MagicMock()
    mock_llm.parse.return_value = JudgeVerdict(
        token_address="token123",
        concentration_exit_risk_prob=0.1,
        momentum_already_spent_prob=0.1,
        volume_shape=VolumeShape.crowd,
        volume_shape_prob=0.8,
        account_authenticity_score=5.0,
        composite_alpha_score=8.0,
        pass_verdict=True,
    )
    judge = Judge(config, llm_client=mock_llm)
    result = judge.evaluate(base_token)

    assert result.check.passed is True
    assert result.verdict is not None
    assert result.verdict.token_address == "token123"


def test_judge_applies_rubric(base_token, config) -> None:  # type: ignore
    mock_llm = MagicMock()
    mock_llm.parse.return_value = JudgeVerdict(
        token_address="token123",
        concentration_exit_risk_prob=0.9,  # failing concentration
        momentum_already_spent_prob=0.1,
        volume_shape=VolumeShape.crowd,
        volume_shape_prob=0.8,
        account_authenticity_score=5.0,
        composite_alpha_score=8.0,
        pass_verdict=True,
    )
    judge = Judge(config, llm_client=mock_llm)
    result = judge.evaluate(base_token)

    assert result.check.passed is False
    assert result.check.reason == Reason.llm_reject


def test_judge_rejects_wash_trading(base_token, config) -> None:  # type: ignore
    mock_llm = MagicMock()
    mock_llm.parse.return_value = JudgeVerdict(
        token_address="token123",
        concentration_exit_risk_prob=0.1,
        momentum_already_spent_prob=0.1,
        volume_shape=VolumeShape.wash,
        volume_shape_prob=0.8,
        account_authenticity_score=5.0,
        composite_alpha_score=8.0,
        pass_verdict=True,
    )
    judge = Judge(config, llm_client=mock_llm)
    result = judge.evaluate(base_token)

    assert result.check.passed is False
    assert result.check.reason == Reason.wash_trading


def test_judge_rejects_momentum_spent(base_token, config) -> None:  # type: ignore
    mock_llm = MagicMock()
    mock_llm.parse.return_value = JudgeVerdict(
        token_address="token123",
        concentration_exit_risk_prob=0.1,
        momentum_already_spent_prob=0.9,  # fails
        volume_shape=VolumeShape.crowd,
        volume_shape_prob=0.8,
        account_authenticity_score=5.0,
        composite_alpha_score=8.0,
        pass_verdict=True,
    )
    judge = Judge(config, llm_client=mock_llm)
    result = judge.evaluate(base_token)

    assert result.check.passed is False
    assert result.check.reason == Reason.momentum_spent


def test_judge_rejects_shape_weak(base_token, config) -> None:  # type: ignore
    mock_llm = MagicMock()
    mock_llm.parse.return_value = JudgeVerdict(
        token_address="token123",
        concentration_exit_risk_prob=0.1,
        momentum_already_spent_prob=0.1,
        volume_shape=VolumeShape.crowd,
        volume_shape_prob=0.1,  # fails min_crowd_prob
        account_authenticity_score=5.0,
        composite_alpha_score=8.0,
        pass_verdict=True,
    )
    judge = Judge(config, llm_client=mock_llm)
    result = judge.evaluate(base_token)

    assert result.check.passed is False
    assert result.check.reason == Reason.shape_weak


def test_judge_transient_on_address_mismatch(base_token, config) -> None:  # type: ignore
    mock_llm = MagicMock()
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
    result = judge.evaluate(base_token)

    assert result.check.passed is False
    assert result.check.reason == Reason.data_unavailable
    assert result.transient is True
