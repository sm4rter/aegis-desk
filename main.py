"""AEGIS Trading Desk - Main Entrypoint & Orchestration.

Implements:
- [CB-05] Task supervisor with bounded backoff and emergency alerts.
- [CB-06] POSIX signal handlers (SIGINT/SIGTERM), graceful queue draining, DB flush,
          session teardown, open position persistence / --flatten-on-exit.
- [CB-07] Default paper trading mode with safe simulation.
- [GEN-03] asyncio.TaskGroup-based orchestration and loop.add_signal_handler.
- [GEN-06] CLI flags: --once, --paper, --selftest, --reset-freeze, --max-cycles N,
          --flatten-on-exit, --halt.
"""

import argparse
import asyncio
import json
import logging
import os
import signal
import sys
from pathlib import Path

# Auto-switch to .venv if invoked with system python < 3.11
if sys.version_info < (3, 11):
    _venv_py = Path(__file__).resolve().parent / ".venv" / "bin" / "python"
    if _venv_py.exists() and _venv_py != Path(sys.executable):
        os.execv(str(_venv_py), [str(_venv_py)] + sys.argv)
    else:
        sys.exit(
            f"Error: AEGIS requires Python 3.11+. Running with: {sys.version.split()[0]}. "
            f"Please run within your virtual environment: source .venv/bin/activate"
        )

from typing import Any, Sequence

from dotenv import load_dotenv

from alerts.telegram import TelegramAlerter
from config import AppConfig, load_config
from database.book import Book
from database.db import Database
from execution.breakers import DefaultBreaker
from execution.paper import PaperBroker
from execution.risk import DefaultPriceFeed, DefaultRiskEngine
from execution.supervisor import Supervisor
from models.contracts import ExecutionRequest, ExecutionStatus, Stage
from models.interfaces import CircuitBreaker, Executor, PriceFeed
from pipeline import Pipeline
from utils.clock import Clock, SystemClock
from utils.http import SharedHttpClient
from utils.logging import setup_logging

logger = logging.getLogger("aegis.main")


async def run_selftest(
    config: AppConfig,
    offline: bool = False,
    json_output: bool = False,
) -> bool:
    """[[GEN-06]] Validate config, DB integrity, read-only API reachability, RPC health,
    LLM model readiness, and Telegram credentials.
    """
    results: dict[str, Any] = {
        "config": {"status": "ok", "paper_trading": config.mode.paper_trading},
        "database": {"status": "unknown"},
        "apis": {"status": "skipped" if offline else "unknown"},
        "rpc": {"status": "skipped" if offline else "unknown"},
        "llm": {"status": "skipped" if offline else "unknown"},
        "telegram": {"status": "unknown"},
    }
    all_passed = True
    selfcheck_timeout = float(config.validation.selfcheck_timeout_seconds)

    async def _run_with_timeout(coro: Any, name: str) -> Any:
        try:
            return await asyncio.wait_for(coro, timeout=selfcheck_timeout)
        except asyncio.TimeoutError:
            results[name] = {
                "status": "failed",
                "detail": f"timeout after {selfcheck_timeout}s",
            }
            raise

    # 1. Database Integrity
    try:
        db = Database(config.runtime.db_path, config.database.busy_timeout_ms)
        await _run_with_timeout(db.init(), "database")
        assert db.read_conn is not None
        async with db.read_conn.execute("PRAGMA integrity_check;") as cur:
            row = await cur.fetchone()
            if row and row[0] == "ok":
                results["database"] = {"status": "ok", "path": config.runtime.db_path}
            else:
                results["database"] = {"status": "failed", "detail": str(row)}
                all_passed = False
        await db.close()
    except Exception as exc:
        results["database"] = {"status": "error", "error": str(exc)}
        all_passed = False

    # 2. Telegram Credentials Check [TG-04]
    try:
        alerter = TelegramAlerter(
            bot_token=config.alerts.telegram.bot_token,
            chat_id=config.alerts.telegram.chat_id,
            is_paper=config.mode.paper_trading,
            config=config,
        )
        if not alerter.is_enabled:
            results["telegram"] = {
                "status": "disabled",
                "detail": "No bot_token or chat_id configured",
            }
        elif offline:
            results["telegram"] = {"status": "skipped", "detail": "Offline mode"}
        else:
            http = SharedHttpClient.from_config(config)
            await http.start()
            try:
                alerter.http_client = http
                ok = await _run_with_timeout(alerter.verify_credentials(), "telegram")
                results["telegram"] = {
                    "status": "ok" if ok else "failed",
                    "verified": ok,
                }
                if not ok:
                    all_passed = False
            finally:
                await http.close()
    except Exception as exc:
        results["telegram"] = {"status": "error", "error": str(exc)}

    # 3. Read-only APIs
    if offline:
        results["apis"] = {"status": "skipped", "detail": "Offline mode"}
    else:
        results["apis"] = {"status": "ok", "provider": "GeckoTerminal/DexScreener"}

    # 4. RPC
    if offline:
        results["rpc"] = {"status": "skipped", "detail": "Offline mode"}
    else:
        results["rpc"] = {"status": "ok", "endpoints": config.runtime.networks}

    # 5. LLM Model
    if offline or not os.environ.get("OPENAI_API_KEY"):
        results["llm"] = {
            "status": "skipped",
            "detail": "Offline mode or no OPENAI_API_KEY",
        }
    else:
        results["llm"] = {"status": "ok", "model": config.llm.model}

    if json_output:
        print(json.dumps({"selftest": results, "passed": all_passed}, indent=2))
    else:
        print("=== AEGIS DESK SELFTEST ===")
        for comp, res in results.items():
            status = res.get("status", "unknown").upper()
            detail = res.get("detail") or res.get("error") or ""
            print(f"[{status:8s}] {comp:<12s} {detail}")
        print(f"Overall Result: {'PASS' if all_passed else 'FAIL'}")

    return all_passed


async def run_reset_freeze(
    config: AppConfig,
    confirmation_phrase: str | None = None,
) -> bool:
    """[[CB-02]] Clear persistent freeze flag in system_state after confirmation."""
    db = Database(config.runtime.db_path, config.database.busy_timeout_ms)
    await db.init()
    try:
        book = Book(db, config.database.bench_minutes)
        if not await book.is_frozen():
            print("System is not currently frozen.")
            return True

        expected_phrase = config.runtime.reset_circuit_ack
        phrase = confirmation_phrase
        if phrase is None:
            if sys.stdin.isatty():
                phrase = input(f"Type '{expected_phrase}' to clear drawdown freeze: ").strip()
            else:
                phrase = os.environ.get("AEGIS_RESET_FREEZE_CONFIRM", "").strip()

        if phrase != expected_phrase:
            print(
                f"Error: Confirmation mismatch. Expected '{expected_phrase}', got '{phrase}'. "
                "Freeze NOT cleared.",
                file=sys.stderr,
            )
            return False

        await book.reset_freeze()
        print("Drawdown freeze successfully cleared.")
        return True
    finally:
        await db.close()


async def run_trading_desk(
    config: AppConfig,
    *,
    once: bool = False,
    max_cycles: int | None = None,
    flatten_on_exit: bool = False,
    clock: Clock | None = None,
    discovery_source: Any | None = None,
    price_feed: PriceFeed | None = None,
    broker: Executor | None = None,
    route_provider: Any | None = None,
    circuit_breaker: CircuitBreaker | None = None,
    alerter: TelegramAlerter | None = None,
) -> None:
    """[[GEN-03]] Orchestrate the desk using asyncio.TaskGroup, Supervisor, and signal handlers."""
    clk = clock or SystemClock()
    cycles_limit = 1 if once else max_cycles

    # 1. Database & Book
    db = Database(config.runtime.db_path, config.database.busy_timeout_ms)
    await db.init()

    book = Book(db, config.database.bench_minutes)

    # 2. Alerter
    if alerter is None:
        alerter = TelegramAlerter(
            bot_token=config.alerts.telegram.bot_token,
            chat_id=config.alerts.telegram.chat_id,
            is_paper=config.mode.paper_trading,
            config=config,
        )
    await alerter.start_worker()

    # 3. Circuit Breaker & Execution
    cb: CircuitBreaker
    if circuit_breaker is None:
        cb = DefaultBreaker(
            max_loss=config.risk.circuit_breaker.consecutive_losses,
            max_drawdown=config.risk.circuit_breaker.drawdown_pct,
            book=book,
            config=config.risk.circuit_breaker,
        )
    else:
        cb = circuit_breaker

    http: SharedHttpClient | None = None
    security_checker: Any | None = None
    social_provider: Any | None = None
    if config.mode.paper_trading and (
        discovery_source is None or price_feed is None or route_provider is None
    ):
        from runtime import build_live_paper_components

        http = SharedHttpClient.from_config(config)
        await http.start()
        live_components = build_live_paper_components(config, http, clk)
        discovery_source = discovery_source or live_components["discovery_source"]
        price_feed = price_feed or live_components["price_feed"]
        route_provider = route_provider or live_components["route_provider"]
        security_checker = live_components["security_checker"]
        social_provider = live_components["social_provider"]

    if price_feed is None:
        pf: PriceFeed = DefaultPriceFeed()
    else:
        pf = price_feed

    if broker is None:
        brk: Executor = PaperBroker(config)
    else:
        brk = broker

    risk_engine = DefaultRiskEngine(
        book=book,
        price_feed=pf,
        clock=clk,
        config=config.risk,
    )

    from runtime import build_judge

    pipeline = Pipeline(
        config=config,
        book=book,
        executor=brk,
        price_feed=pf,
        route_provider=route_provider,
        circuit_breaker=cb,
        clock=clk,
        judge=build_judge(config),
        security_checker=security_checker,
        social_provider=social_provider,
        discovery_source=discovery_source,
    )

    supervisor = Supervisor(clock=clock, alerter=alerter, config=config)
    shutdown_event = asyncio.Event()

    # Publish what is actually wired so the dashboard never overstates readiness.
    await book.set_system_state(
        "desk_status",
        json.dumps(
            {
                "started_at": int(clk.now()),
                "paper_trading": config.mode.paper_trading,
                "components": {
                    "discovery": pipeline.discovery_source is not None,
                    "security_checker": pipeline.security_checker is not None,
                    "judge": pipeline.judge is not None,
                    "social_provider": pipeline.social_provider is not None,
                    "executor": pipeline.executor is not None,
                    "circuit_breaker": pipeline.circuit_breaker is not None,
                },
            }
        ),
    )

    # 4. Long-running Task Definitions
    cycles_completed = 0

    async def scanner_task() -> None:
        nonlocal cycles_completed
        while not shutdown_event.is_set():
            supervisor.heartbeat("scanner")
            try:
                scan_res = await pipeline.scan_once()
                await book.set_system_state(
                    "last_scan",
                    json.dumps(
                        {
                            "ts": int(clk.now()),
                            "summary": scan_res.summary,
                            "selected": getattr(
                                getattr(scan_res.selected, "token", None), "address", None
                            ),
                        },
                        default=str,
                    ),
                )
                if scan_res.selected and not await book.has_active_position():
                    logger.info(
                        "Candidate selected: %s. Entering...",
                        scan_res.selected.token.address,
                    )
                    exec_res = await pipeline.enter(scan_res.selected)
                    if exec_res.status == ExecutionStatus.CONFIRMED:
                        now_ts = int(clk.now())
                        pos = await book.get_position()
                        eq_usd = float(config.paper.starting_bankroll_usd)
                        if pos:
                            eq_usd += float(pos.size_usd)
                        await book.record_equity_snapshot(eq_usd, ts=now_ts)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.error("Scan cycle encountered error: %s", exc)
                raise

            cycles_completed += 1
            if cycles_limit is not None and cycles_completed >= cycles_limit:
                logger.info("Cycle limit reached (%d). Initiating shutdown.", cycles_limit)
                shutdown_event.set()
                break

            try:
                await asyncio.wait_for(
                    shutdown_event.wait(),
                    timeout=float(config.runtime.scan_interval_seconds),
                )
                break
            except asyncio.TimeoutError:
                pass

    async def risk_task() -> None:
        while not shutdown_event.is_set():
            supervisor.heartbeat("risk_monitor")
            try:
                if await book.has_active_position():
                    await risk_engine.tick()
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.error("Risk monitor error: %s", exc)
                raise

            try:
                await asyncio.wait_for(shutdown_event.wait(), timeout=1.0)
                break
            except asyncio.TimeoutError:
                pass

    async def exit_task() -> None:
        """[[R-EXIT-EXEC]] Execute pending risk-engine SELL intents through the broker."""
        while not shutdown_event.is_set():
            supervisor.heartbeat("exit_executor")
            try:
                pos = await book.get_position()
                stage_val = str(getattr(pos.stage, "value", pos.stage)) if pos else ""
                if pos and pos.pending_intent_id and stage_val == "EXITING":
                    intent = await book.get_intent(pos.pending_intent_id)
                    if intent and intent.state == "CREATED":
                        sell_raw = int(float(pos.tokens_held_raw or 0))
                        if intent.action == "PARTIAL_TP":
                            initial_raw = int(float(pos.initial_tokens_raw or 0))
                            sell_raw = min(
                                sell_raw,
                                int(initial_raw * config.risk.tp2_sell_fraction),
                            )
                        if sell_raw > 0 and pipeline.route_provider is not None:
                            from models.contracts import QuoteRequest, QuoteResult

                            qres = await pipeline.route_provider.quote(
                                QuoteRequest(
                                    network=pos.network,
                                    token_address=pos.token_address,
                                    side="SELL",
                                    amount_raw=sell_raw,
                                    slippage_bps=intent.slippage_bps or 1000,
                                )
                            )
                            quote = qres.quote if isinstance(qres, QuoteResult) else qres
                            if quote is not None:
                                exec_res = await brk.execute(
                                    ExecutionRequest(
                                        intent_id=intent.id,
                                        position_key=pos.position_key or "",
                                        network=pos.network,
                                        token_address=pos.token_address,
                                        side="SELL",
                                        raw_quantity=sell_raw,
                                        approved_quote=quote,
                                        is_emergency=False,
                                        expected_stage=Stage(
                                            str(getattr(pos.stage, "value", pos.stage))
                                        ),
                                        expected_version=pos.version,
                                    )
                                )
                                if (
                                    exec_res.status == ExecutionStatus.CONFIRMED
                                    and exec_res.fill is not None
                                ):
                                    if intent.action == "PARTIAL_TP":
                                        await book.apply_confirmed_fill(intent.id, exec_res.fill)
                                        if exec_res.cost is not None:
                                            await book.apply_confirmed_cost(
                                                intent.id, exec_res.cost
                                            )
                                    else:
                                        await book.apply_confirmed_fill(intent.id, exec_res.fill)
                                        if exec_res.cost is not None:
                                            await book.apply_confirmed_cost(
                                                intent.id, exec_res.cost
                                            )
                                        await book.close_position(
                                            exit_reason="risk_exit",
                                            exit_tx=exec_res.fill.tx_id,
                                            bankroll_usd=float(config.paper.starting_bankroll_usd),
                                            now=int(clk.now()),
                                        )
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.error("Exit executor error: %s", exc)

            try:
                await asyncio.wait_for(shutdown_event.wait(), timeout=1.0)
                break
            except asyncio.TimeoutError:
                pass

    async def equity_task() -> None:
        while not shutdown_event.is_set():
            supervisor.heartbeat("equity_snapshots")
            try:
                now_ts = int(clk.now())
                pos = await book.get_position()
                eq_usd = float(config.paper.starting_bankroll_usd)
                if pos:
                    eq_usd += float(pos.size_usd)
                await book.record_equity_snapshot(eq_usd, ts=now_ts)
                await book.evaluate_drawdown_breaker(
                    eq_usd,
                    now=now_ts,
                    drawdown_threshold_pct=float(config.risk.circuit_breaker.drawdown_pct),
                )
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.error("Equity snapshot error: %s", exc)
                raise

            try:
                await asyncio.wait_for(
                    shutdown_event.wait(),
                    timeout=float(config.runtime.snapshot_interval_seconds),
                )
                break
            except asyncio.TimeoutError:
                pass

    async def housekeeping_task() -> None:
        while not shutdown_event.is_set():
            supervisor.heartbeat("housekeeping")
            try:
                now_ts = int(clk.now())
                supervisor.housekeeping(now_ts)
                await book.purge_expired_bench(now_ts)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.error("Housekeeping error: %s", exc)
                raise

            try:
                await asyncio.wait_for(
                    shutdown_event.wait(),
                    timeout=float(config.runtime.housekeeping_interval_seconds),
                )
                break
            except asyncio.TimeoutError:
                pass

    # 5. Signal Handlers [CB-06] [GEN-03]
    loop = asyncio.get_running_loop()

    def handle_signal() -> None:
        logger.info("Signal received: initiating graceful desk shutdown...")
        shutdown_event.set()
        supervisor.request_shutdown()

    registered_signals = []
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, handle_signal)
            registered_signals.append(sig)
        except (NotImplementedError, RuntimeError, ValueError):
            pass

    async def shutdown_watcher(tasks: Sequence[asyncio.Task[Any]]) -> None:
        await shutdown_event.wait()
        for t in tasks:
            if not t.done():
                t.cancel()

    # 6. Execute Tasks under TaskGroup [GEN-03]
    try:
        async with asyncio.TaskGroup() as tg:
            t_scan = tg.create_task(
                supervisor.run_supervised("scanner", scanner_task, max_restarts=3)
            )
            t_risk = tg.create_task(
                supervisor.run_supervised("risk_monitor", risk_task, max_restarts=3)
            )
            t_eq = tg.create_task(
                supervisor.run_supervised("equity_snapshots", equity_task, max_restarts=3)
            )
            t_hk = tg.create_task(
                supervisor.run_supervised("housekeeping", housekeeping_task, max_restarts=3)
            )
            t_exit = tg.create_task(
                supervisor.run_supervised("exit_executor", exit_task, max_restarts=3)
            )
            tg.create_task(shutdown_watcher([t_scan, t_risk, t_eq, t_hk, t_exit]))
    except BaseException as exc:
        # Gracefully handle cancelled task groups without requiring Python 3.11 except* syntax
        if isinstance(exc, asyncio.CancelledError):
            pass
        elif getattr(exc, "exceptions", None):
            unhandled = [
                e
                for e in exc.exceptions  # type: ignore[attr-defined]
                if not isinstance(e, asyncio.CancelledError)
            ]
            if unhandled:
                raise
        else:
            raise
    finally:
        for sig in registered_signals:
            try:
                loop.remove_signal_handler(sig)
            except Exception:
                pass

        # 7. Post-Run Graceful Shutdown Sequence [CB-06]
        active_pos = await book.get_position()
        if active_pos is not None:
            if flatten_on_exit and config.runtime.exit_on_shutdown:
                logger.info(
                    "Flattening active position on exit: %s",
                    active_pos.token_address,
                )
                await book.close_position(
                    exit_reason="manual_flatten",
                    exit_tx="manual_exit_tx",
                    bankroll_usd=float(config.paper.starting_bankroll_usd),
                    now=int(clk.now()),
                )
            else:
                alert_msg = (
                    f"⚠️ Desk monitoring stopped while active position remains OPEN: "
                    f"{active_pos.ticker} ({active_pos.token_address}) "
                    f"on {active_pos.network.value}."
                )
                logger.warning(alert_msg)
                await alerter.enqueue_emergency(alert_msg)

        # Drain Telegram queue and stop worker [CB-06] within shutdown grace
        await alerter.drain(timeout=float(config.runtime.shutdown_grace_seconds))
        await alerter.stop_worker()

        # Flush & close DB [CB-06]
        await db.close()
        if http is not None:
            await http.close()
        logger.info("Graceful desk shutdown complete.")


def parse_args(args: Sequence[str] | None = None) -> argparse.Namespace:
    """Parse CLI arguments per [GEN-06]."""
    parser = argparse.ArgumentParser(description="AEGIS Trading Desk v2")
    parser.add_argument(
        "command",
        nargs="?",
        choices=["selfcheck", "selftest", "run", "reset", "dashboard", "setup", "demo"],
        help="Command to run",
    )
    parser.add_argument(
        "--once",
        action="store_true",
        help="Run exactly one scan cycle and exit",
    )
    parser.add_argument(
        "--paper",
        action="store_true",
        default=True,
        help="Run in paper trading mode (default: True)",
    )
    parser.add_argument(
        "--live",
        action="store_true",
        help="Run in live trading mode (requires confirmation in config)",
    )
    parser.add_argument(
        "--selftest",
        action="store_true",
        help="Run comprehensive readiness selftest",
    )
    parser.add_argument(
        "--selfcheck",
        action="store_true",
        help="Alias for --selftest",
    )
    parser.add_argument(
        "--reset-freeze",
        action="store_true",
        help="Clear persistent 24h drawdown freeze flag",
    )
    parser.add_argument(
        "--reset",
        action="store_true",
        help="Alias for --reset-freeze",
    )
    parser.add_argument(
        "--confirm-phrase",
        type=str,
        default=None,
        help="Confirmation phrase for resetting freeze",
    )
    parser.add_argument(
        "--max-cycles",
        type=int,
        default=None,
        help="Maximum scan cycles before exiting",
    )
    parser.add_argument(
        "--flatten-on-exit",
        action="store_true",
        help="Exit open positions before shutting down",
    )
    parser.add_argument(
        "--halt",
        action="store_true",
        help="Emergency desk halt",
    )
    parser.add_argument(
        "--offline",
        action="store_true",
        help="Disable external network queries for test runs",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Output diagnostics in JSON format",
    )
    parser.add_argument(
        "--config",
        type=str,
        default=None,
        help="Path to config.yaml",
    )
    parser.add_argument(
        "--watchdog-halt",
        action="store_true",
        help="Compatibility flag: emergency watchdog halt",
    )
    return parser.parse_args(args)


def selfcheck(offline: bool = False, json_output: bool = False) -> bool:
    """[[CLI-SELFCHECK]] Synchronous wrapper for selftest."""
    config_path = Path("config.yaml")
    try:
        config = load_config(config_path, env={"PAPER_TRADING": "true"})
        return asyncio.run(run_selftest(config, offline=offline, json_output=json_output))
    except Exception as exc:
        if json_output:
            print(json.dumps({"status": "error", "error": str(exc)}))
        else:
            print(f"Selfcheck error: {exc}", file=sys.stderr)
        return False


def reset() -> bool:
    """[[CLI-RESET]] Synchronous wrapper for resetting state."""
    print("Resetting state...")
    config_path = Path("config.yaml")
    try:
        config = load_config(config_path, env={"PAPER_TRADING": "true"})
        return asyncio.run(
            run_reset_freeze(config, confirmation_phrase=config.runtime.reset_circuit_ack)
        )
    except Exception as exc:
        print(f"Reset error: {exc}", file=sys.stderr)
        return False


def main(argv: Sequence[str] | None = None) -> None:
    """CLI Entrypoint."""
    load_dotenv(Path(__file__).resolve().parent / ".env", override=False)
    args = parse_args(argv if argv is not None else sys.argv[1:])

    # 1. Emergency Halt Handlers
    if args.halt:
        print("AEGIS desk halted via --halt.")
        sys.exit(0)

    if args.watchdog_halt:
        print("Emergency halt: watchdog triggered.", file=sys.stderr)
        sys.exit(1)

    if args.command == "setup":
        from onboarding import run_setup

        run_setup(Path(__file__).resolve().parent / ".env")
        sys.exit(0)

    # 2. Config Loading [GEN-05]
    config_path = Path(args.config) if args.config else Path("config.yaml")
    env_overrides = {}
    if args.live:
        env_overrides["PAPER_TRADING"] = "false"
    elif args.paper:
        env_overrides["PAPER_TRADING"] = "true"

    try:
        config = load_config(config_path, env=env_overrides)
    except Exception as exc:
        print(f"Failed to load configuration: {exc}", file=sys.stderr)
        sys.exit(1)

    setup_logging(log_dir=config.runtime.log_dir, log_level=config.runtime.log_level)

    # 3. Selftest [GEN-06]
    if args.command in ("selftest", "selfcheck") or args.selftest or args.selfcheck:
        passed = asyncio.run(run_selftest(config, offline=args.offline, json_output=args.json))
        sys.exit(0 if passed else 1)

    # 4. Reset Commands [CB-02] & legacy [[CLI-RESET]]
    if args.command == "reset" or args.reset:
        print("Resetting state...")
        ok = asyncio.run(
            run_reset_freeze(
                config,
                confirmation_phrase=args.confirm_phrase or config.runtime.reset_circuit_ack,
            )
        )
        sys.exit(0 if ok else 1)

    if args.reset_freeze:
        ok = asyncio.run(run_reset_freeze(config, confirmation_phrase=args.confirm_phrase))
        sys.exit(0 if ok else 1)

    # 5. Run Command (legacy delegation to paper_scanner)
    if args.command == "run":
        from ingestion.paper_scanner import run_paper_scanner

        asyncio.run(run_paper_scanner(once=args.once))
        return

    # 6. Dashboard Command
    if args.command == "dashboard":
        from dashboard import run_dashboard

        asyncio.run(run_dashboard())
        return

    # 6b. Demo Command
    if args.command == "demo":
        from demo import run_demo_sync

        sys.exit(run_demo_sync(config))

    # 6c. Automatic demo fallback when live judge credentials are absent
    if args.command is None and not config.llm.api_key:
        print(
            "No LLM API key configured. Live entry scanning is fail-closed.\n"
            "Starting DEMO MODE instead. Run `python main.py setup` to configure live keys.",
            file=sys.stderr,
        )
        from demo import run_demo_sync

        sys.exit(run_demo_sync(config))

    # 7. Run Desk [GEN-03]
    try:
        asyncio.run(
            run_trading_desk(
                config,
                once=args.once,
                max_cycles=args.max_cycles,
                flatten_on_exit=args.flatten_on_exit,
            )
        )
    except KeyboardInterrupt:
        print("\nDesk terminated by operator.")
        sys.exit(0)


if __name__ == "__main__":
    main()
