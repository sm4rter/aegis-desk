from unittest.mock import AsyncMock

import pytest

from execution.executor import Executor
from models.contracts import ExecutionStatus, Network


@pytest.mark.asyncio
async def test_live_executor_blocks_paper_mode() -> None:
    cfg = AsyncMock()
    cfg.mode = "paper"
    adapters = AsyncMock()
    journal = AsyncMock()

    executor = Executor(adapters=adapters, journal=journal, config=cfg)

    req = AsyncMock()
    req.intent_id = 1
    req.position_key = "test"
    req.network = Network.solana
    req.token_address = "test"
    req.side = "BUY"
    req.raw_quantity = 100
    req.approved_quote = AsyncMock()

    res = await executor.execute(req)

    assert res.status == ExecutionStatus.FAILED_FINAL
    adapters.prepare_and_sign.assert_not_called()
    adapters.submit_signed.assert_not_called()
