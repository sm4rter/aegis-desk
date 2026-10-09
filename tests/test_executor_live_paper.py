from pathlib import Path
from unittest.mock import AsyncMock

import pytest

from config import AppConfig, load_config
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


def _real_config(paper_trading: bool) -> AppConfig:
    base = load_config(
        Path(__file__).resolve().parents[1] / "config.yaml",
        env={"PAPER_TRADING": "true"},
    )
    mode = base.mode.model_copy(update={"paper_trading": paper_trading})
    return base.model_copy(update={"mode": mode})


@pytest.mark.asyncio
async def test_guard_blocks_submission_with_real_paper_config() -> None:
    adapters = AsyncMock()
    journal = AsyncMock()
    executor = Executor(adapters=adapters, journal=journal, config=_real_config(True))

    res = await executor.execute(AsyncMock())

    assert res.status == ExecutionStatus.FAILED_FINAL
    adapters.prepare_and_sign.assert_not_called()
    journal.persist_signed_identity.assert_not_called()


@pytest.mark.asyncio
async def test_guard_releases_only_explicit_live_mode() -> None:
    adapters = AsyncMock()
    adapters.prepare_and_sign.side_effect = RuntimeError("reached signing adapter")
    executor = Executor(adapters=adapters, journal=AsyncMock(), config=_real_config(False))

    with pytest.raises(RuntimeError, match="reached signing adapter"):
        await executor.execute(AsyncMock())
