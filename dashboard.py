import asyncio
import logging
import signal
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from aiohttp import web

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
    app.router.add_post("/api/scan", _scan)
    app.router.add_static("/assets/", str(WEB_ROOT / "assets"), name="assets")
    return app


async def run_dashboard(host: str = "127.0.0.1", port: int = 8765) -> None:
    config = load_paper_config()
    configure_paper_logging(config)

    http_client = SharedHttpClient()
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
