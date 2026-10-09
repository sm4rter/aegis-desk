from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest

from config import AppConfig, load_config
from models.contracts import (
    Candidate,
    CheckResult,
    JudgeResult,
    JudgeVerdict,
    Network,
    SecurityResult,
    VolumeShape,
)
from models.schemas import RawPool
from pipeline import Pipeline
from utils.clock import FakeClock

NOW = 1_791_414_000
TOKEN_A = "7xKXtg2CW87d97TXJSDpbD5jBkheTqA83TZRuJosgAsU"
TOKEN_C = "6M6Gg2wU1K7kTgMZy5MCnKp4Y9x2kFJfS5fT5v5D5T2a"
POOL_A = "9xQeWvG816bUx9EPjHmaT23yvVM2ZWbrrpZb9PusVFin"
POOL_B = "8xQeWvG816bUx9EPjHmaT23yvVM2ZWbrrpZb9PusVFin"
QUOTE = "So11111111111111111111111111111111111111112"


def _gecko(token: str, pool: str, *, liquidity: int = 25_000) -> Any:
    created = datetime.fromtimestamp(NOW - 3600, tz=timezone.utc).isoformat()
    payload = {
        "data": {
            "id": f"solana_{pool}",
            "type": "pool",
            "attributes": {
                "address": pool,
                "name": "TEST/SOL",
                "pool_created_at": created.replace("+00:00", "Z"),
                "base_token_price_usd": "1.25",
                "reserve_in_usd": str(liquidity),
                "market_cap_usd": "100000",
                "fdv_usd": "100000",
                "volume_usd": {"m5": "500", "h24": "50000"},
                "price_change_percentage": {"m5": "1.0", "h1": "2.0", "h24": "3.0"},
                "transactions": {
                    "m5": {"buys": 20, "sells": 10},
                    "h1": {"buys": 80, "sells": 40},
                    "h24": {"buys": 120, "sells": 50},
                },
            },
            "relationships": {
                "base_token": {"data": {"id": f"solana_{token}"}},
                "quote_token": {"data": {"id": f"solana_{QUOTE}"}},
                "dex": {"data": {"id": "raydium"}},
            },
        }
    }
    return RawPool(
        network=Network.solana,
        source="geckoterminal",
        retrieval_ts=NOW,
        raw_payload=payload,
    )


def _config(**runtime_updates: Any) -> AppConfig:
    base = load_config(
        Path(__file__).resolve().parents[1] / "config.yaml",
        env={"PAPER_TRADING": "true"},
    )
    runtime = base.runtime.model_copy(update={"networks": ["solana"], **runtime_updates})
    return base.model_copy(update={"runtime": runtime})


def _judge_result() -> JudgeResult:
    verdict = JudgeVerdict(
        token_address=TOKEN_A,
        concentration_exit_risk_prob=0.1,
        momentum_already_spent_prob=0.1,
        volume_shape=VolumeShape.crowd,
        volume_shape_prob=0.8,
        account_authenticity_score=9.0,
        composite_alpha_score=9.0,
        pass_verdict=True,
    )
    return JudgeResult(check=CheckResult(passed=True), transient=False, verdict=verdict)


def _security(token_updates: dict[str, Any] | None = None, passed: bool = True) -> AsyncMock:
    security = AsyncMock()

    async def check(token: Any, **_: Any) -> SecurityResult:
        updated = token.model_copy(update=token_updates or {})
        return SecurityResult(check=CheckResult(passed=passed), token=updated, transient=False)

    security.check.side_effect = check
    return security


def _score(**kwargs: Any) -> Candidate:
    return Candidate(
        token=kwargs["token"],
        social=None,
        social_verified=False,
        verdict=kwargs["verdict"],
        momentum_score=5.0,
        safety_score=9.0,
        social_score=0.0,
        composite=9.0,
        evidence_ts=kwargs["evidence_ts"],
    )


def _pipeline(
    *,
    config: AppConfig | None = None,
    security: Any = None,
    judge: Any = None,
) -> tuple[Pipeline, AsyncMock, AsyncMock, MagicMock]:
    book = AsyncMock()
    book.has_active_position.return_value = False
    book.benched_among.return_value = set()
    judge = judge if judge is not None else AsyncMock()
    judge.evaluate.return_value = _judge_result()

    picker = MagicMock()
    picker.score.side_effect = _score
    picker.pick.side_effect = lambda candidates: candidates[0] if candidates else None

    pipe = Pipeline(
        config=config or _config(),
        book=book,
        security_checker=security if security is not None else _security(),
        judge=judge,
        picker=picker,
        clock=FakeClock(initial_time=NOW),
    )
    return pipe, book, judge, picker


@pytest.mark.asyncio
async def test_scan_keeps_best_liquidity_pool_per_token() -> None:
    pipe, _, judge, picker = _pipeline()
    pools = [_gecko(TOKEN_A, POOL_A, liquidity=25_000), _gecko(TOKEN_A, POOL_B, liquidity=35_000)]

    await pipe.scan_once(pools)

    assert judge.evaluate.await_count == 1
    assert picker.score.call_args.kwargs["token"].pool_address == POOL_B


@pytest.mark.asyncio
async def test_scan_bench_lookup_uses_token_addresses() -> None:
    pipe, book, judge, _ = _pipeline()
    book.benched_among.return_value = {TOKEN_A}
    pools = [_gecko(TOKEN_A, POOL_A), _gecko(TOKEN_C, POOL_B)]

    await pipe.scan_once(pools)

    network, addresses = book.benched_among.await_args.args
    assert network == Network.solana
    assert addresses == [TOKEN_A, TOKEN_C]
    assert judge.evaluate.await_count == 1
    assert judge.evaluate.await_args.args[0].address == TOKEN_C


@pytest.mark.asyncio
async def test_scan_passes_security_enriched_token_downstream() -> None:
    pipe, _, judge, _ = _pipeline(security=_security({"top_10_holder_percent": 12.0}))

    await pipe.scan_once([_gecko(TOKEN_A, POOL_A)])

    assert judge.evaluate.await_args.args[0].top_10_holder_percent == 12.0


@pytest.mark.asyncio
async def test_scan_budget_caps_work_by_volume_to_liquidity_rank() -> None:
    pipe, _, judge, _ = _pipeline(config=_config(max_candidates_per_cycle=1))
    pools = [_gecko(TOKEN_C, POOL_B, liquidity=40_000), _gecko(TOKEN_A, POOL_A, liquidity=25_000)]

    await pipe.scan_once(pools)

    assert judge.evaluate.await_count == 1
    assert judge.evaluate.await_args.args[0].address == TOKEN_A


@pytest.mark.asyncio
async def test_scan_stops_candidate_on_security_failure() -> None:
    pipe, _, judge, _ = _pipeline(security=_security(passed=False))

    res = await pipe.scan_once([_gecko(TOKEN_A, POOL_A)])

    assert res.selected is None
    judge.evaluate.assert_not_called()


@pytest.mark.asyncio
async def test_scan_refuses_without_security_checker() -> None:
    pipe, _, judge, _ = _pipeline(security=None)
    pipe.security_checker = None

    res = await pipe.scan_once([_gecko(TOKEN_A, POOL_A)])

    assert res.summary == {"status": "security_unavailable"}
    judge.evaluate.assert_not_called()


@pytest.mark.asyncio
async def test_scan_discards_invalid_identities_without_repair() -> None:
    pipe, _, judge, _ = _pipeline()

    res = await pipe.scan_once([_gecko("not-a-solana-address", POOL_A)])

    assert res.selected is None
    judge.evaluate.assert_not_called()
