import pytest
from unittest.mock import AsyncMock
from pipeline import Pipeline
from execution.breakers import DefaultBreaker
from models.contracts import ExecutionStatus, Candidate, OrderIntent
from config import load_config
from utils.clock import SystemClock

@pytest.mark.asyncio
async def test_pipeline_breaker_halt():
    cfg = load_config('config.yaml')
    book = AsyncMock()
    book.has_active_position.return_value = False
    
    breaker = DefaultBreaker(max_loss=1)
    breaker.halted = True # trip it

    pipe = Pipeline(config=cfg, book=book, circuit_breaker=breaker, clock=SystemClock())
    dummy_candidate = AsyncMock()
    
    res = await pipe.enter(dummy_candidate)
    
    assert res.status == ExecutionStatus.NOT_SUBMITTED
    assert res.reason.name == "circuit_halt"
