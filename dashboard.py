import asyncio
import json
import logging
import os
import signal
import sqlite3
import time
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from aiohttp import web

from config import AppConfig
from ingestion.paper_scanner import (
    PaperScanner,
    PaperScanReport,
    configure_paper_logging,
    create_paper_scanner,
    load_paper_config,
)
from models.schemas import NormalizedToken
from utils.http import SharedHttpClient

logger = logging.getLogger(__name__)
WEB_ROOT = Path(__file__).resolve().parent / "web"
DESK_STALE_SECONDS = 120


def _json_state(raw: str | None) -> dict[str, Any] | None:
    if not raw:
        return None
    try:
        value = json.loads(raw)
    except (TypeError, ValueError):
        return None
    return value if isinstance(value, dict) else None


def _rows(conn: sqlite3.Connection, sql: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
    cur = conn.execute(sql, params)
    names = [d[0] for d in cur.description]
    return [dict(zip(names, row)) for row in cur.fetchall()]


def read_desk_overview(db_path: str, now: int | None = None) -> dict[str, Any]:
    """Read-only snapshot of everything the trading desk persisted.

    Opens the SQLite file read-only so the dashboard can never alter desk state.
    """
    ts_now = int(time.time()) if now is None else now
    path = Path(db_path)
    if not path.exists():
        return {"db_exists": False, "db_path": db_path, "now": ts_now}

    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=5)
    try:
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        state: dict[str, str] = {}
        if "system_state" in tables:
            state = {k: v for k, v in conn.execute("SELECT key, value FROM system_state")}

        desk_status = _json_state(state.get("desk_status"))
        last_scan = _json_state(state.get("last_scan"))
        last_scan_ts = int(last_scan["ts"]) if last_scan and "ts" in last_scan else None
        desk_running = last_scan_ts is not None and ts_now - last_scan_ts <= DESK_STALE_SECONDS

        frozen_raw = state.get("frozen_at")
        frozen = bool(frozen_raw and str(frozen_raw).isdigit() and int(frozen_raw) > 0)

        position = None
        if "active_position" in tables:
            found = _rows(conn, "SELECT * FROM active_position WHERE id = 1")
            position = found[0] if found else None

        trades: list[dict[str, Any]] = []
        trade_stats: dict[str, Any] = {"count": 0, "wins": 0, "losses": 0, "pnl_usd": 0.0}
        if "trade_history" in tables:
            trades = _rows(
                conn,
                "SELECT id, ticker, network, token_address, opened_at, closed_at, entry_price, "
                "exit_price, size_usd, pnl_usd, pnl_percent, exit_reason, fees_usd, "
                "holding_seconds, is_paper FROM trade_history ORDER BY closed_at DESC LIMIT 50",
            )
            agg = _rows(
                conn,
                "SELECT COUNT(*) AS n, COALESCE(SUM(pnl_usd > 0), 0) AS wins, "
                "COALESCE(SUM(pnl_usd < 0), 0) AS losses, COALESCE(SUM(pnl_usd), 0) AS pnl "
                "FROM trade_history",
            )[0]
            trade_stats = {
                "count": int(agg["n"]),
                "wins": int(agg["wins"]),
                "losses": int(agg["losses"]),
                "pnl_usd": float(agg["pnl"]),
            }

        equity: list[dict[str, Any]] = []
        if "equity_snapshots" in tables:
            equity = list(
                reversed(
                    _rows(
                        conn,
                        "SELECT ts, equity_usd FROM equity_snapshots ORDER BY ts DESC LIMIT 240",
                    )
                )
            )

        bench_counts: dict[str, int] = {}
        bench_recent: list[dict[str, Any]] = []
        if "bench" in tables:
            bench_counts = {
                str(r["category"]): int(r["n"])
                for r in _rows(
                    conn,
                    "SELECT category, COUNT(*) AS n FROM bench WHERE until_timestamp > ? "
                    "GROUP BY category",
                    (ts_now,),
                )
            }
            bench_recent = _rows(
                conn,
                "SELECT ticker, network, token_address, reason, category, benched_at, "
                "until_timestamp FROM bench WHERE until_timestamp > ? "
                "ORDER BY benched_at DESC LIMIT 25",
                (ts_now,),
            )

        funnel: list[dict[str, Any]] = []
        decisions: list[dict[str, Any]] = []
        if "candidate_log" in tables:
            funnel = _rows(
                conn,
                "SELECT stage, outcome, COUNT(*) AS n FROM candidate_log WHERE ts >= ? "
                "GROUP BY stage, outcome ORDER BY n DESC",
                (ts_now - 86400,),
            )
            decisions = _rows(
                conn,
                "SELECT ts, network, ticker, token_address, stage, outcome, reason "
                "FROM candidate_log ORDER BY id DESC LIMIT 40",
            )

        return {
            "db_exists": True,
            "db_path": db_path,
            "now": ts_now,
            "schema_version": conn.execute("PRAGMA user_version").fetchone()[0],
            "desk": {
                "running": desk_running,
                "status": desk_status,
                "last_scan": last_scan,
                "last_scan_age_seconds": (ts_now - last_scan_ts) if last_scan_ts else None,
            },
            "breaker": {
                "frozen": frozen,
                "frozen_at": int(frozen_raw) if frozen and frozen_raw else None,
                "reason": state.get("freeze_reason") if frozen else None,
            },
            "position": position,
            "trades": trades,
            "trade_stats": trade_stats,
            "equity": equity,
            "bench": {"counts": bench_counts, "recent": bench_recent},
            "funnel": funnel,
            "decisions": decisions,
        }
    finally:
        conn.close()


def describe_readiness(config: AppConfig) -> list[dict[str, str]]:
    """Which capabilities are configured. Reports presence only, never secret values."""
    default_sol_rpc = "api.mainnet-beta.solana.com"
    sol_rpc = config.execution.solana.rpc_url or ""
    evm_ready = all(n.rpc_url for n in config.execution.evm.networks.values())
    tg_ready = bool(config.alerts.telegram.bot_token and config.alerts.telegram.chat_id)
    social_on = config.social.provider not in ("null", "", None)
    has_wallet = bool(
        os.environ.get("WALLET_PRIVATE_KEY") or os.environ.get("EVM_WALLET_PRIVATE_KEY")
    )
    if config.mode.paper_trading:
        wallet = ("ok", "not required in paper mode")
    else:
        wallet = ("ok", "loaded") if has_wallet else ("missing", "no wallet key in environment")

    checks = [
        (
            "Trading mode",
            "ok" if config.mode.paper_trading else "warn",
            "PAPER - simulated fills, no real funds"
            if config.mode.paper_trading
            else "LIVE - real funds at risk",
        ),
        (
            "LLM judge",
            "ok" if config.llm.api_key else "missing",
            f"model {config.llm.model}"
            if config.llm.api_key
            else "OPENAI_API_KEY not set - no candidate can pass Stage 4",
        ),
        (
            "Solana RPC",
            "warn" if default_sol_rpc in sol_rpc else "ok",
            "public endpoint (rate-limited)" if default_sol_rpc in sol_rpc else "custom endpoint",
        ),
        (
            "Base / BSC RPC",
            "ok" if evm_ready else "missing",
            "configured" if evm_ready else "BASE_RPC_URL / BSC_RPC_URL not set - EVM entries off",
        ),
        (
            "Telegram alerts",
            "ok" if tg_ready else "missing",
            "configured" if tg_ready else "disabled (no bot token / chat id)",
        ),
        (
            "Social provider",
            "ok" if social_on else "warn",
            str(config.social.provider)
            if social_on
            else "none - candidates sized at the 0.6x unverified multiplier",
        ),
        ("Wallet keys", wallet[0], wallet[1]),
    ]
    return [{"name": n, "state": s, "detail": d} for n, s, d in checks]


def describe_limits(config: AppConfig) -> dict[str, Any]:
    risk = config.risk
    return {
        "paper_trading": config.mode.paper_trading,
        "networks": list(config.runtime.networks),
        "scan_interval_seconds": config.runtime.scan_interval_seconds,
        "starting_bankroll_usd": float(config.paper.starting_bankroll_usd),
        "position_size_pct": risk.position_size_pct_of_bankroll,
        "max_position_usd": risk.max_position_usd,
        "min_position_usd": risk.min_position_usd,
        "initial_stop_pct": risk.initial_stop_pct,
        "time_stop_minutes": risk.time_stop_minutes,
        "min_composite": config.scoring.min_composite,
        "breaker_consecutive_losses": risk.circuit_breaker.consecutive_losses,
        "breaker_drawdown_pct": risk.circuit_breaker.drawdown_pct,
        "filters": {
            "liquidity_usd_min": config.filters.liquidity_usd_min,
            "volume_24h_usd_min": config.filters.volume_24h_usd_min,
            "tx_count_24h_min": config.filters.tx_count_24h_min,
        },
    }


@dataclass
class DashboardState:
    scanner: PaperScanner
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    scanning: bool = False
    last_scan_at: str | None = None
    last_report: PaperScanReport | None = None
    last_error: str | None = None
    history: deque[dict[str, object]] = field(default_factory=lambda: deque(maxlen=12))


STATE_KEY = web.AppKey("dashboard_state", DashboardState)


def _serialize_candidate(token: NormalizedToken) -> dict[str, object]:
    return {
        "network": token.network.value,
        "ticker": token.ticker,
        "name": token.name,
        "address": token.address,
        "pool_address": token.pool_address,
        "dex": token.dex_id,
        "age_minutes": token.age_minutes,
        "price_usd": token.price_usd,
        "price_change_1h": token.price_change_1h,
        "liquidity_usd": token.liquidity_usd,
        "volume_24h_usd": token.volume_24h_usd,
    }


def _serialize_report(report: PaperScanReport | None) -> dict[str, object] | None:
    if report is None:
        return None
    return {
        "fetched_pool_count": report.fetched_pool_count,
        "normalized_pool_count": report.normalized_pool_count,
        "market_filter_pass_count": report.market_filter_pass_count,
        "reported_count": len(report.candidates),
        "provider_failure_count": report.provider_failure_count,
        "rejected_counts": report.rejected_counts,
        "candidates": [_serialize_candidate(token) for token in report.candidates],
    }


def _serialize_state(state: DashboardState) -> dict[str, object]:
    return {
        "scanning": state.scanning,
        "last_scan_at": state.last_scan_at,
        "last_error": state.last_error,
        "report": _serialize_report(state.last_report),
        "history": list(state.history),
    }


async def _index(request: web.Request) -> web.StreamResponse:
    del request
    return web.FileResponse(WEB_ROOT / "index.html")


async def _status(request: web.Request) -> web.Response:
    state = request.app[STATE_KEY]
    return web.json_response(
        _serialize_state(state),
        headers={"Cache-Control": "no-store"},
    )


async def _overview(request: web.Request) -> web.Response:
    config = request.app[STATE_KEY].scanner.config
    try:
        desk = await asyncio.to_thread(read_desk_overview, config.runtime.db_path)
    except sqlite3.Error as exc:
        logger.error("Dashboard could not read desk DB: %s", exc)
        desk = {"db_exists": False, "db_path": config.runtime.db_path, "error": str(exc)}
    return web.json_response(
        {
            "desk": desk,
            "readiness": describe_readiness(config),
            "limits": describe_limits(config),
        },
        headers={"Cache-Control": "no-store"},
    )


async def _scan(request: web.Request) -> web.Response:
    state = request.app[STATE_KEY]
    if state.lock.locked():
        return web.json_response(
            {"error": "A scan is already running."},
            status=409,
            headers={"Cache-Control": "no-store"},
        )

    async with state.lock:
        state.scanning = True
        state.last_error = None
        try:
            async with asyncio.timeout(state.scanner.config.runtime.cycle_timeout_seconds):
                report = await state.scanner.scan_once()
        except (TimeoutError, ValueError, RuntimeError) as exc:
            state.last_error = str(exc)
            logger.error("Dashboard scan failed: %s", exc)
            return web.json_response(
                {"error": state.last_error},
                status=503,
                headers={"Cache-Control": "no-store"},
            )
        finally:
            state.scanning = False

        state.last_report = report
        state.last_scan_at = (
            datetime.fromtimestamp(state.scanner.clock.now(), tz=timezone.utc)
            .isoformat()
            .replace("+00:00", "Z")
        )
        state.history.append(
            {
                "scanned_at": state.last_scan_at,
                "fetched_pool_count": report.fetched_pool_count,
                "market_filter_pass_count": report.market_filter_pass_count,
                "reported_count": len(report.candidates),
                "provider_failure_count": report.provider_failure_count,
            }
        )

    return web.json_response(
        _serialize_state(state),
        headers={"Cache-Control": "no-store"},
    )


def create_dashboard_app(scanner: PaperScanner) -> web.Application:
    app = web.Application(client_max_size=16 * 1024)
    app[STATE_KEY] = DashboardState(scanner)
    app.router.add_get("/", _index)
    app.router.add_get("/api/status", _status)
    app.router.add_get("/api/overview", _overview)
    app.router.add_post("/api/scan", _scan)
    app.router.add_static("/assets/", str(WEB_ROOT / "assets"), name="assets")
    return app


async def run_dashboard(host: str = "127.0.0.1", port: int = 8765) -> None:
    config = load_paper_config()
    configure_paper_logging(config)

    http_client = SharedHttpClient.from_config(config)
    await http_client.start()
    runner: web.AppRunner | None = None
    loop = asyncio.get_running_loop()
    stop_event = asyncio.Event()
    registered_signals: list[signal.Signals] = []

    try:
        scanner = create_paper_scanner(config, http_client)
        app = create_dashboard_app(scanner)
        runner = web.AppRunner(app, access_log=None)
        await runner.setup()
        site = web.TCPSite(runner, host=host, port=port)
        await site.start()
        logger.info("AEGIS dashboard is ready at http://%s:%d", host, port)

        for signum in (signal.SIGINT, signal.SIGTERM):
            try:
                loop.add_signal_handler(signum, stop_event.set)
            except (NotImplementedError, RuntimeError):
                continue
            registered_signals.append(signum)

        await stop_event.wait()
    finally:
        for signum in registered_signals:
            loop.remove_signal_handler(signum)
        try:
            if runner is not None:
                await runner.cleanup()
        finally:
            await http_client.close()
