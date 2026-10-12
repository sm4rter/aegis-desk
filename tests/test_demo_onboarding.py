from pathlib import Path

import pytest

from config import AppConfig, load_config
from demo import T_GEM, run_demo
from execution.paper_market import PaperRouteProvider
from main import parse_args
from models.contracts import Network, QuoteRequest, QuoteResult
from onboarding import load_env_file, run_setup


@pytest.fixture
def paper_config() -> AppConfig:
    return load_config(
        Path(__file__).resolve().parents[1] / "config.yaml",
        env={"PAPER_TRADING": "true"},
    )


@pytest.mark.asyncio
async def test_demo_runs_full_decision_lifecycle(paper_config: AppConfig) -> None:
    report = await run_demo(paper_config, trace=False)

    assert report.winner == T_GEM
    assert report.winner_ticker == "GEM"
    assert report.composite is not None and report.composite >= paper_config.scoring.min_composite
    assert report.entered is True
    assert report.kills["THIN"] == "low_liquidity"
    assert report.kills["DUST"] == "age_too_old"
    assert report.kills["TRAP"] == "honeypot"
    assert any(decision.startswith("tp2") for decision in report.exit_decisions)
    assert any(decision.startswith("stop") for decision in report.exit_decisions)
    assert report.trade_pnl_usd is not None and report.trade_pnl_usd > 0


@pytest.mark.asyncio
async def test_paper_route_provider_quotes_both_sides(paper_config: AppConfig) -> None:
    class StubFeed:
        async def mark(self, _target: object) -> object:
            from decimal import Decimal

            from models.contracts import MarketResult, PriceMark

            now = 1_791_414_000
            return MarketResult(
                mark=PriceMark(
                    price=Decimal("2.0"),
                    liquidity_usd=Decimal("50000"),
                    native_usd=Decimal("100"),
                    source_ts=now,
                    fetched_ts=now,
                    source="stub",
                )
            )

    provider = PaperRouteProvider(StubFeed(), paper_config)  # type: ignore[arg-type]
    buy = await provider.quote(
        QuoteRequest(
            network=Network.solana,
            token_address=T_GEM,
            side="BUY",
            amount_raw=1_000_000_000,
            slippage_bps=200,
        )
    )
    sell = await provider.quote(
        QuoteRequest(
            network=Network.solana,
            token_address=T_GEM,
            side="SELL",
            amount_raw=1_000_000_000,
            slippage_bps=200,
        )
    )

    assert isinstance(buy, QuoteResult) and buy.quote is not None
    assert isinstance(sell, QuoteResult) and sell.quote is not None
    assert buy.quote.output_raw == 1_000_000_000
    assert sell.quote.input_raw == 1_000_000_000
    assert buy.quote.reference_price == sell.quote.reference_price == buy.quote.source_price


def test_setup_wizard_writes_masked_env_without_echoing_secret(tmp_path: Path) -> None:
    env_path = tmp_path / ".env"
    inputs = iter(["1", "", "", "", "n", "n", "n"])
    secrets = iter(["test-secret-key"])

    result = run_setup(
        env_path,
        input_fn=lambda _: next(inputs),
        secret_fn=lambda _: next(secrets),
        validate=False,
    )
    values = load_env_file(env_path)

    assert result["llm_ready"] is True
    assert values["OPENAI_API_KEY"] == "test-secret-key"
    assert values["LLM_MODEL"] == "gpt-4o-mini"
    assert values["PAPER_TRADING"] == "true"
    assert (env_path.stat().st_mode & 0o077) == 0


def test_cli_exposes_setup_and_demo() -> None:
    assert parse_args(["setup"]).command == "setup"
    assert parse_args(["demo"]).command == "demo"
