from unittest.mock import AsyncMock

import pytest

from config import load_config
from execution.breakers import DefaultBreaker
from models.contracts import ExecutionStatus
from pipeline import Pipeline
from utils.clock import SystemClock

pytestmark = pytest.mark.operational


@pytest.mark.asyncio
async def test_pipeline_breaker_halt() -> None:
    cfg = load_config("config.yaml")
    book = AsyncMock()
    book.has_active_position.return_value = False

    breaker = DefaultBreaker(max_loss=1)
    breaker.halted = True  # trip it

    pipe = Pipeline(config=cfg, book=book, circuit_breaker=breaker, clock=SystemClock())
    dummy_candidate = AsyncMock()

    res = await pipe.enter(dummy_candidate)

    assert res.status == ExecutionStatus.NOT_SUBMITTED
    assert res.reason is not None and res.reason.name == "circuit_halt"
