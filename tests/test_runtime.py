from pathlib import Path
from unittest.mock import AsyncMock

import pytest

from brain.judge import Judge
from config import AppConfig, load_config
from ingestion.discovery import MarketDiscovery
from pipeline import Pipeline
from runtime import build_judge, build_market_pipeline
from security.checker import DefaultSecurityChecker
from security.evm import EvmSecurityChecker
from utils.clock import FakeClock

CONFIG_PATH = Path(__file__).resolve().parents[1] / "config.yaml"


def _config(api_key: str = "") -> AppConfig:
    base = load_config(CONFIG_PATH, env={"PAPER_TRADING": "true"})
    llm = base.llm.model_copy(update={"api_key": api_key})
    return base.model_copy(update={"llm": llm})


def test_build_judge_requires_credentials() -> None:
    assert build_judge(_config(api_key="")) is None
    assert isinstance(build_judge(_config(api_key="test-key")), Judge)


@pytest.mark.asyncio
async def test_composed_pipeline_refuses_scan_without_judge_and_makes_no_calls() -> None:
    http = AsyncMock()
    book = AsyncMock()
    book.has_active_position.return_value = False

    pipe = build_market_pipeline(_config(api_key=""), http, book, FakeClock(initial_time=1))

    assert isinstance(pipe, Pipeline)
    assert isinstance(pipe.discovery_source, MarketDiscovery)
    assert isinstance(pipe.security_checker, DefaultSecurityChecker)
    assert isinstance(pipe.security_checker.evm_checker, EvmSecurityChecker)
    assert pipe.security_checker.holders_checker is None
    assert pipe.judge is None

    res = await pipe.scan_once()

    assert res.summary == {"status": "judge_unavailable"}
    http.request_json.assert_not_called()
