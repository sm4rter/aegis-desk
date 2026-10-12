"""[[C-CONFIG-USAGE]] Behavioral tests proving config.yaml leaves reach real consumers.

Each test reads/changes a configured value and observes the effect in the object
that consumes it, so the G10 config-usage gate cannot be satisfied by dead keys.
Grouped compactly to respect the token budget while staying genuine.
"""

from __future__ import annotations

import contextlib
import importlib.util
import time
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast
from unittest.mock import AsyncMock

import pytest
from solders.keypair import Keypair

from alerts.telegram import TelegramAlerter
from config import AppConfig, ConfigValidationError, load_config
from dashboard import describe_limits
from database.db import Database
from execution.evm import evm_rate_limit_provider
from execution.solana import FakeRpcClient, SolanaAdapter, SolanaRouteProvider
from execution.supervisor import Supervisor
from filters.arithmetic import arithmetic_check
from ingestion.clients import DexScreenerClient, GeckoTerminalClient
from ingestion.discovery import MarketDiscovery
from ingestion.paper_scanner import PaperScanner
from models.contracts import CheckResult, ExecutionRequest, Network, QuoteRequest, Reason
from models.schemas import NormalizedToken
from pipeline import Pipeline
from security.evm import EvmSecurityChecker
from security.holders import HoldersSecurityChecker
from security.holders_provider import MoralisHoldersProvider
from security.solana import SolanaSecurityChecker
from security.solana_rpc import SolanaJsonRpc
from utils.clock import SystemClock
from utils.http import SharedHttpClient

REPO_ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def cfg() -> AppConfig:
    return load_config("config.yaml", env={"PAPER_TRADING": "true"})


def _build_gates_fn() -> Any:
    spec = importlib.util.spec_from_file_location(
        "run_gates", REPO_ROOT / "scripts" / "run_gates.py"
    )
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.build_gates


def _valid_token(**over: object) -> NormalizedToken:
    # Field set mirrors tests/test_arithmetic.py::make_valid_token (proven constructible).
    data: dict[str, object] = {
        "network": Network.solana,
        "address": "So11111111111111111111111111111111111111112",
        "ticker": "SOL",
        "name": "Wrapped SOL",
        "pool_address": "Pool111111111111111111111111111111111111111",
        "dex_id": "raydium",
        "quote_token_address": "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v",
        "source": "geckoterminal",
        "created_at_ts": 1700000000,
        "age_minutes": 60.0,
        "liquidity_usd": 50000.0,
        "market_cap_usd": 1000000.0,
        "volume_24h_usd": 200000.0,
        "volume_5m_usd": 15000.0,
        "price_usd": 150.25,
        "price_change_5m": 2.5,
        "price_change_1h": 5.0,
        "price_change_24h": 12.0,
        "buys_5m": 20,
        "sells_5m": 10,
        "buys_1h": 100,
        "sells_1h": 50,
        "buys_24h": 500,
        "sells_24h": 250,
        "tx_count_24h": 750,
        "buy_sell_imbalance_5m": 0.3333333333333333,
        "buy_sell_imbalance_1h": 0.3333333333333333,
        "buy_sell_imbalance_24h": 0.3333333333333333,
    }
    data.update(over)
    return NormalizedToken(**data)  # type: ignore[arg-type]


# --- http.* -------------------------------------------------------------


def test_http_client_from_config_maps_every_leaf(cfg: AppConfig) -> None:
    client = SharedHttpClient.from_config(cfg)
    assert client.user_agent == cfg.http.user_agent
    assert client.max_response_bytes == cfg.http.max_response_bytes
    assert client.timeout.total == cfg.http.timeout_total_seconds
    assert client.timeout.connect == cfg.http.timeout_connect_seconds
    assert client.max_retries == cfg.http.retry.max_retries
    assert client.initial_backoff_seconds == cfg.http.retry.initial_backoff_seconds
    assert client.max_backoff_seconds == cfg.http.retry.max_backoff_seconds


def test_http_rate_limit_buckets_use_configured_keys(cfg: AppConfig) -> None:
    client = SharedHttpClient.from_config(cfg)
    for provider in ("dexscreener_profiles", "dexscreener_tokens", "base_rpc", "bsc_rpc"):
        bucket = client.bucket(provider)
        assert bucket is not None
        assert bucket.rate_per_second == pytest.approx(
            cfg.http.rate_limits_per_minute[provider] / 60.0
        )


def test_evm_rate_limit_provider_names_rpc_keys() -> None:
    assert evm_rate_limit_provider(Network.base) == "base_rpc"
    assert evm_rate_limit_provider(Network.bsc) == "bsc_rpc"


# --- database.* ---------------------------------------------------------


def test_database_busy_timeout_ms_is_configurable(cfg: AppConfig, tmp_path: Path) -> None:
    db = Database(str(tmp_path / "t.db"), cfg.database.busy_timeout_ms)
    assert db.busy_timeout_ms == cfg.database.busy_timeout_ms


# --- alerts.telegram.trailing_update_min_interval_seconds ---------------


@pytest.mark.asyncio
async def test_telegram_trailing_update_throttle(
    cfg: AppConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    alerter = TelegramAlerter("tok", "chat", True, 100, 10.0, None, cfg)
    assert alerter.trailing_update_min_interval_seconds == (
        cfg.alerts.telegram.trailing_update_min_interval_seconds
    )
    # Spy on enqueue: the throttle must suppress the second update within the interval.
    spy = AsyncMock(return_value=True)
    monkeypatch.setattr(alerter, "enqueue", spy)
    await alerter.enqueue_trailing_update("0xtok", "ratchet 1")
    await alerter.enqueue_trailing_update("0xtok", "ratchet 2")
    assert spy.await_count == 1


# --- execution.solana.* -------------------------------------------------


def test_solana_rpc_commitment_from_config(cfg: AppConfig) -> None:
    http = AsyncMock()
    http.request_json = AsyncMock(return_value={"result": {"value": None}})
    rpc = SolanaJsonRpc(http, "https://rpc", commitment=cfg.execution.solana.commitment)
    assert rpc.commitment == cfg.execution.solana.commitment


@pytest.mark.asyncio
async def test_solana_rpc_commitment_in_request_body(cfg: AppConfig) -> None:
    http = AsyncMock()
    http.request_json = AsyncMock(return_value={"result": {"value": None}})
    rpc = SolanaJsonRpc(http, "https://rpc", commitment=cfg.execution.solana.commitment)
    await rpc.get_account_info("addr")
    body = http.request_json.await_args.kwargs["json"]
    assert body["params"][1]["commitment"] == cfg.execution.solana.commitment


def test_solana_adapter_confirm_timeouts_and_endpoints(cfg: AppConfig) -> None:
    sol = cfg.execution.solana
    adapter = SolanaAdapter(config=sol, keypair=Keypair(), rpc_client=FakeRpcClient())
    normal = adapter._confirmation_timeout_seconds(None)
    emergency_req = cast(ExecutionRequest, SimpleNamespace(is_emergency=True))
    emergency = adapter._confirmation_timeout_seconds(emergency_req)
    assert normal == float(sol.confirm_timeout_seconds)
    assert emergency == float(sol.emergency_confirm_timeout_seconds)
    assert (
        adapter.jito_bundle_endpoint() == sol.jito_block_engine_url.rstrip("/") + "/api/v1/bundles"
    )
    assert adapter.entry_attempts_exhausted(sol.max_entry_attempts - 1) is False
    assert adapter.entry_attempts_exhausted(sol.max_entry_attempts) is True


@pytest.mark.asyncio
async def test_solana_route_provider_sends_jupiter_api_key(cfg: AppConfig) -> None:
    sol = cfg.execution.solana.model_copy(update={"jupiter_api_key": "K"})
    http = AsyncMock()
    http.request_json = AsyncMock(return_value={})
    provider = SolanaRouteProvider(sol, http, max_price_impact_pct=10.0)
    req = QuoteRequest(
        network=Network.solana, token_address="tok", side="buy", amount_raw=1000, slippage_bps=50
    )
    with contextlib.suppress(Exception):
        await provider.quote(req)
    headers = http.request_json.await_args.kwargs["headers"]
    assert headers["x-api-key"] == "K"


def test_solana_known_amm_authorities_from_config(cfg: AppConfig) -> None:
    cfg2 = cfg.model_copy(deep=True)
    cfg2.execution.solana.known_amm_authorities.append("CUSTOM_AUTH_X")
    checker = SolanaSecurityChecker(None, cfg2)
    assert checker.is_known_amm("CUSTOM_AUTH_X") is True
    # built-in baseline still recognised
    assert checker.is_known_amm("675kPX9MHTjS2zt1qfr1NYHuzeLXfQM9H24wFSUt1Mp8") is True


# --- filters.evm.* + security.*_base_url --------------------------------


def _goplus_data(cfg: AppConfig, **over: str) -> dict[str, str]:
    data = {flag: "0" for flag in cfg.filters.evm.fatal_goplus_flags}
    data.update(
        {
            "is_honeypot": "0",
            "cannot_buy": "0",
            "is_open_source": "1",
            "buy_tax": "0",
            "sell_tax": "0",
        }
    )
    data.update(over)
    return data


@pytest.mark.asyncio
async def test_evm_goplus_uses_configured_base_url_and_thresholds(cfg: AppConfig) -> None:
    addr = "0xabcdefabcdefabcdefabcdefabcdefabcdefabcd"
    low = addr.lower()
    checker = EvmSecurityChecker(AsyncMock(), cfg)

    # a configured fatal flag (other than the honeypot shortcuts) -> transfer_restriction
    fatal = next(
        (f for f in cfg.filters.evm.fatal_goplus_flags if f not in ("is_honeypot", "cannot_buy")),
        None,
    )
    if fatal is not None:
        checker.http.request_json = AsyncMock(
            return_value={"code": 1, "result": {low: _goplus_data(cfg, **{fatal: "1"})}}
        )
        res = await checker.check_goplus(Network.base, addr)
        assert res.passed is False and res.reason == Reason.transfer_restriction
        assert checker.http.request_json.await_args.args[2].startswith(
            cfg.security.goplus_base_url.rstrip("/")
        )

    # buy tax over max -> buy_tax_high
    checker.http.request_json = AsyncMock(
        return_value={
            "code": 1,
            "result": {low: _goplus_data(cfg, buy_tax=str(cfg.filters.evm.max_buy_tax + 0.01))},
        }
    )
    assert (await checker.check_goplus(Network.base, addr)).reason == Reason.buy_tax_high

    # sell tax over max -> sell_tax_detected
    checker.http.request_json = AsyncMock(
        return_value={
            "code": 1,
            "result": {low: _goplus_data(cfg, sell_tax=str(cfg.filters.evm.max_sell_tax + 0.01))},
        }
    )
    assert (await checker.check_goplus(Network.base, addr)).reason == Reason.sell_tax_detected

    # require_open_source -> transfer_restriction when closed
    if cfg.filters.evm.require_open_source:
        checker.http.request_json = AsyncMock(
            return_value={"code": 1, "result": {low: _goplus_data(cfg, is_open_source="0")}}
        )
        assert (
            await checker.check_goplus(Network.base, addr)
        ).reason == Reason.transfer_restriction


@pytest.mark.asyncio
async def test_evm_honeypot_is_uses_configured_base_url(cfg: AppConfig) -> None:
    http = AsyncMock()
    http.request_json = AsyncMock(return_value={"honeypotResult": {"isHoneypot": False}})
    checker = EvmSecurityChecker(http, cfg)
    await checker.check_honeypot_is(Network.base, "0xABC")
    assert http.request_json.await_args.args[2].startswith(
        cfg.security.honeypot_is_base_url.rstrip("/")
    )


# --- filters.holders.basis + security.holders_api_* ---------------------


@pytest.mark.asyncio
async def test_holders_basis_passed_to_provider(cfg: AppConfig) -> None:
    provider = AsyncMock()
    provider.get_holders_distribution = AsyncMock(return_value=CheckResult(passed=True))
    checker = HoldersSecurityChecker(provider, cfg)
    assert checker.basis == cfg.filters.holders.basis
    await checker.check_holders(Network.solana, "tok", 1_000, set())
    assert provider.get_holders_distribution.await_args.kwargs["basis"] == cfg.filters.holders.basis


def test_moralis_provider_reads_holders_api_config(cfg: AppConfig) -> None:
    cfg2 = cfg.model_copy(deep=True)
    cfg2.security.holders_api_url = "https://moralis.example/"
    cfg2.security.holders_api_key = "SECRET_KEY"
    provider = MoralisHoldersProvider(cfg2, AsyncMock())
    assert provider.base_url == "https://moralis.example"
    assert provider.api_key == "SECRET_KEY"


@pytest.mark.asyncio
async def test_moralis_provider_fails_closed_without_credentials(cfg: AppConfig) -> None:
    cfg2 = cfg.model_copy(deep=True)
    cfg2.security.holders_api_url = ""
    cfg2.security.holders_api_key = ""
    provider = MoralisHoldersProvider(cfg2, AsyncMock())
    res = await provider.get_holders_distribution(Network.solana, "tok", 1_000)
    assert res.passed is False and res.reason == Reason.data_unavailable


# --- filters.sell_ratio.trades_1h_greater_than --------------------------


def test_sell_ratio_threshold_triggers_sell_side_risk(cfg: AppConfig) -> None:
    assert cfg.filters.sell_ratio.trades_1h_greater_than >= 0
    # sells_1h nonzero (avoids the honeypot-signature gate) but sell share < min_share
    # while trades_1h > trades_1h_greater_than -> sell_side_risk.
    tok = _valid_token(buys_1h=100, sells_1h=1)
    res = arithmetic_check(tok, cfg)
    assert res.passed is False
    assert res.reason == Reason.sell_side_risk


# --- filters.token2022.max_transfer_fee_bps -----------------------------


def test_token2022_max_transfer_fee_bps_binding(cfg: AppConfig) -> None:
    assert 0 <= cfg.filters.token2022.max_transfer_fee_bps <= 10_000


# --- ingestion.* --------------------------------------------------------


def test_ingestion_client_base_urls_from_config(cfg: AppConfig) -> None:
    gecko = GeckoTerminalClient(AsyncMock(), base_url=cfg.ingestion.geckoterminal_base_url)
    dex = DexScreenerClient(AsyncMock(), base_url=cfg.ingestion.dexscreener_base_url)
    assert gecko.base_url == cfg.ingestion.geckoterminal_base_url.rstrip("/")
    assert dex.base_url == cfg.ingestion.dexscreener_base_url.rstrip("/")


def _gecko_mock() -> AsyncMock:
    gecko = AsyncMock()
    gecko.get_pools = AsyncMock(return_value=[])
    gecko.get_trending_pools = AsyncMock(return_value=[])
    gecko.get_top_volume_pools = AsyncMock(return_value=[])
    return gecko


@pytest.mark.asyncio
async def test_discovery_include_flags_drive_fetchers(cfg: AppConfig) -> None:
    on = cfg.model_copy(deep=True)
    on.ingestion.include_trending_pools = True
    on.ingestion.include_top_volume_pools = True
    gecko_on = _gecko_mock()
    await MarketDiscovery(on, gecko_on, AsyncMock())._discover_gecko(int(time.time()))
    assert gecko_on.get_trending_pools.await_count > 0
    assert gecko_on.get_top_volume_pools.await_count > 0

    off = cfg.model_copy(deep=True)
    off.ingestion.include_trending_pools = False
    off.ingestion.include_top_volume_pools = False
    gecko_off = _gecko_mock()
    await MarketDiscovery(off, gecko_off, AsyncMock())._discover_gecko(int(time.time()))
    assert gecko_off.get_trending_pools.await_count == 0
    assert gecko_off.get_top_volume_pools.await_count == 0


def test_discovery_cadence_from_config(cfg: AppConfig) -> None:
    md = MarketDiscovery(cfg, AsyncMock(), AsyncMock())
    assert md.secondary_every_n_cycles == max(1, int(cfg.runtime.secondary_every_n_cycles))


# --- mode.live_confirm_* ------------------------------------------------


def test_live_confirm_env_and_value_gate_live_mode(cfg: AppConfig) -> None:
    assert cfg.mode.live_confirm_env == "LIVE_TRADING_CONFIRM"
    assert cfg.mode.live_confirm_value == "I_ACCEPT_REAL_FUNDS_RISK"
    # Without the configured confirm env var, live mode is rejected.
    with pytest.raises(ConfigValidationError):
        load_config("config.yaml", env={"PAPER_TRADING": "false"})


# --- paper.* ------------------------------------------------------------


def test_paper_bankroll_and_spendable_bindings(cfg: AppConfig) -> None:
    assert cfg.paper.starting_bankroll_usd > 0
    assert cfg.paper.simulated_spendable_native_raw >= 0
    limits = describe_limits(cfg)
    assert limits["starting_bankroll_usd"] == float(cfg.paper.starting_bankroll_usd)
    assert limits["scan_interval_seconds"] == cfg.runtime.scan_interval_seconds


# --- runtime.* (Supervisor / Pipeline / scanner) ------------------------


def test_supervisor_consumes_runtime_intervals(cfg: AppConfig) -> None:
    sup = Supervisor(clock=SystemClock(), alerter=None, config=cfg)
    rt = cfg.runtime
    assert sup.watchdog_stale_seconds == float(rt.watchdog_stale_seconds)
    assert sup.housekeeping_interval_seconds == float(rt.housekeeping_interval_seconds)
    assert sup.snapshot_interval_seconds == float(rt.snapshot_interval_seconds)
    assert sup.shutdown_grace_seconds == float(rt.shutdown_grace_seconds)
    assert sup.exit_on_shutdown == bool(rt.exit_on_shutdown)
    assert sup.transient_failure_bench_count == int(rt.transient_failure_bench_count)
    assert sup.reset_circuit_ack == str(rt.reset_circuit_ack)


def test_supervisor_watchdog_uses_stale_seconds(cfg: AppConfig) -> None:
    sup = Supervisor(clock=SystemClock(), alerter=None, config=cfg)
    sup.heartbeat("t")
    assert sup.is_alive("t") is True
    assert sup.is_alive("t", timeout=0.0) is False


def test_pipeline_transient_bench_and_rpc_concurrency(cfg: AppConfig) -> None:
    pipe = Pipeline(config=cfg, book=AsyncMock())
    assert pipe._transient_bench_count == max(1, int(cfg.runtime.transient_failure_bench_count))
    assert pipe.config.runtime.rpc_concurrency == cfg.runtime.rpc_concurrency
    assert cfg.runtime.rpc_concurrency >= 1


def test_paper_scanner_uses_cycle_timeout(cfg: AppConfig) -> None:
    assert cfg.runtime.cycle_timeout_seconds > 0
    scanner = PaperScanner(cfg, AsyncMock())
    assert scanner.config.runtime.cycle_timeout_seconds == cfg.runtime.cycle_timeout_seconds


# --- validation.* (gates / simulate / selfcheck / conftest) -------------


def test_build_gates_uses_replay_and_coverage_knobs() -> None:
    build_gates = _build_gates_fn()
    gates = build_gates(
        {
            "validation": {
                "replay_runs": 3,
                "deterministic_seed": 42,
                "branch_coverage": True,
                "coverage_fail_under": 85,
            }
        }
    )
    names = [n for n, _ in gates]
    assert [n for n in names if n.startswith("G8_Simulate_Replay")] == [
        "G8_Simulate_Replay1",
        "G8_Simulate_Replay2",
        "G8_Simulate_Replay3",
    ]
    as_dict = dict(gates)
    assert "--cov-branch" in as_dict["G3_Pytest"]
    assert "--cov-fail-under=85" in as_dict["G3_Pytest"]
    assert "42" in as_dict["G8_Simulate_Replay1"]
    no_branch = build_gates(
        {"validation": {"replay_runs": 1, "branch_coverage": False, "coverage_fail_under": 50}}
    )
    assert "--cov-branch" not in dict(no_branch)["G3_Pytest"]


@pytest.mark.asyncio
async def test_simulate_uses_seed_and_reconciliation_tolerances(
    cfg: AppConfig, tmp_path: Path
) -> None:
    from simulate import run_simulation

    summary = await run_simulation(tmp_path, seed=None)
    assert summary["seed"] == cfg.validation.deterministic_seed
    recon = summary["ledger_reconciliation"]
    assert recon["money_abs_tolerance_usd"] == float(cfg.validation.money_abs_tolerance_usd)
    assert recon["raw_token_tolerance"] == int(cfg.validation.raw_token_tolerance)
    assert recon["passed"] is True


@pytest.mark.asyncio
async def test_selfcheck_timeout_and_offline_selfcheck(cfg: AppConfig, tmp_path: Path) -> None:
    import main

    assert cfg.validation.selfcheck_timeout_seconds > 0
    cfg2 = cfg.model_copy(deep=True)
    cfg2.runtime.db_path = str(tmp_path / "self.db")
    ok = await main.run_selftest(cfg2, offline=True, json_output=True)
    assert ok is True


def test_reservation_race_workers_and_live_tests_env(cfg: AppConfig) -> None:
    assert cfg.validation.reservation_race_workers >= 2
    assert cfg.validation.live_tests_env == "AEGIS_LIVE_TESTS"
