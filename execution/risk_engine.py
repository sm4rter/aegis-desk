"""Risk engine and monitoring loop per brief §8 [RISK-01..RISK-12]."""

import logging
from typing import Any, cast

from execution.breakers import CircuitBreaker, DefaultBreaker
from execution.risk import DefaultPriceFeed, DefaultRiskEngine
from models.contracts import ExecutionResult, ExecutionStatus

logger = logging.getLogger(__name__)

# [RISK-10] Exit slippage escalation ladder: retry [200, 500, 1000] bps before aborting
EXIT_SLIPPAGE_LADDER_BPS: list[int] = [200, 500, 1000]

RiskEngine = DefaultRiskEngine

__all__ = [
    "CircuitBreaker",
    "DefaultBreaker",
    "DefaultPriceFeed",
    "DefaultRiskEngine",
    "EXIT_SLIPPAGE_LADDER_BPS",
    "RiskEngine",
    "execute_exit_with_escalation",
]


async def execute_exit_with_escalation(
    executor: Any,
    request: Any,
    ladder: list[int] | None = None,
) -> ExecutionResult:
    """[RISK-10] Exit reliability: a failed exit is never abandoned.
    Retry with escalating slippage ladder [200, 500, 1000] bps.
    """
    if ladder is None:
        ladder = EXIT_SLIPPAGE_LADDER_BPS

    last_result = None
    for attempt_idx, slippage_bps in enumerate(ladder, start=1):
        if hasattr(request, "approved_quote") and request.approved_quote:
            request.approved_quote.slippage_bps = slippage_bps

        logger.info(
            "Exit attempt %d/%d with slippage %d bps for %s",
            attempt_idx,
            len(ladder),
            slippage_bps,
            getattr(request, "token_address", "unknown"),
        )

        try:
            res = await executor.execute(request)
            if getattr(res, "status", None) == ExecutionStatus.CONFIRMED:
                logger.info("Exit confirmed at %d bps", slippage_bps)
                return cast(ExecutionResult, res)
            last_result = res
        except Exception as exc:
            logger.warning("Exit attempt at %d bps failed: %s", slippage_bps, exc)

    logger.error("All exit ladder attempts exhausted for %s", getattr(request, "token_address", ""))
    if last_result is not None:
        return cast(ExecutionResult, last_result)
    return ExecutionResult(
        status=ExecutionStatus.FAILED_FINAL,
        signature="",
        reason=None,
        transient=False,
    )
