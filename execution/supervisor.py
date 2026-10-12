import asyncio
import logging
from typing import Any, Callable, Coroutine, Dict, List, Optional

from utils.clock import Clock, SystemClock

logger = logging.getLogger(__name__)


class Supervisor:
    """[[CB-05]] Task supervisor for long-running desk processes.

    Restarts long-running tasks with capped backoff, sends emergency alerts on unexpected
    exceptions, and ensures asyncio.CancelledError always propagates.
    Injects Clock to respect domain trap T2 (closing DEF-02).
    """

    def __init__(
        self,
        clock: Optional[Clock] = None,
        alerter: Optional[Any] = None,
        config: Any | None = None,
    ) -> None:
        self.clock: Clock = clock or SystemClock()
        self.alerter = alerter
        self.config = config
        runtime_cfg = getattr(config, "runtime", None) if config is not None else None
        self.watchdog_stale_seconds = float(getattr(runtime_cfg, "watchdog_stale_seconds", 20.0))
        self.housekeeping_interval_seconds = float(
            getattr(runtime_cfg, "housekeeping_interval_seconds", 3600.0)
        )
        self.snapshot_interval_seconds = float(
            getattr(runtime_cfg, "snapshot_interval_seconds", 60.0)
        )
        self.shutdown_grace_seconds = float(getattr(runtime_cfg, "shutdown_grace_seconds", 30.0))
        self.exit_on_shutdown = bool(getattr(runtime_cfg, "exit_on_shutdown", True))
        self.transient_failure_bench_count = int(
            getattr(runtime_cfg, "transient_failure_bench_count", 3)
        )
        self.reset_circuit_ack = str(getattr(runtime_cfg, "reset_circuit_ack", "RISK_REVIEWED"))
        self.tasks: List[Coroutine[Any, Any, Any]] = []
        self.heartbeats: Dict[str, float] = {}
        self.benches: Dict[str, float] = {}
        self.restart_counts: Dict[str, int] = {}
        self.is_shutting_down = False

    def spawn(self, coro: Coroutine[Any, Any, Any]) -> None:
        self.tasks.append(coro)

    async def run_all(self) -> List[Any]:
        results = await asyncio.gather(*self.tasks, return_exceptions=True)
        return list(results)

    def heartbeat(self, task_id: str) -> None:
        """Record heartbeat using injected clock."""
        self.heartbeats[task_id] = self.clock.monotonic()

    def is_alive(self, task_id: str, timeout: float | None = None) -> bool:
        """Check liveness against timeout using injected clock."""
        effective_timeout = self.watchdog_stale_seconds if timeout is None else timeout
        if task_id not in self.heartbeats:
            return False
        return (self.clock.monotonic() - self.heartbeats[task_id]) <= effective_timeout

    def add_bench(self, name: str, expiry: float) -> None:
        self.benches[name] = expiry

    def housekeeping(self, now: Optional[float] = None) -> None:
        """Clean expired benches using injected clock."""
        if now is None:
            now = self.clock.now()
        expired = [k for k, v in self.benches.items() if v < now]
        for k in expired:
            del self.benches[k]

    def request_shutdown(self) -> None:
        self.is_shutting_down = True

    async def notify_alert(
        self, task_name: str, exc: Exception, attempt: int, max_restarts: int
    ) -> None:
        """Send emergency alert on unexpected task failure [TG-01]."""
        msg = (
            f"🚨 Supervisor restart on '{task_name}': {type(exc).__name__}: {exc} "
            f"(attempt {attempt}/{max_restarts})"
        )
        logger.error(msg)
        if self.alerter is None:
            return

        try:
            if hasattr(self.alerter, "send_emergency"):
                await self.alerter.send_emergency(
                    reason="supervisor_task_crash",
                    details=msg,
                )
            elif hasattr(self.alerter, "enqueue_emergency"):
                await self.alerter.enqueue_emergency(msg)
            elif callable(self.alerter):
                res = self.alerter(msg)
                if asyncio.iscoroutine(res):
                    await res
        except Exception as alert_err:
            logger.warning("Failed to send supervisor emergency alert: %s", alert_err)

    async def run_supervised(
        self,
        name: str,
        task_fn: Callable[[], Coroutine[Any, Any, Any]],
        *,
        max_restarts: int = 3,
        initial_backoff: float = 1.0,
        max_backoff: float = 30.0,
        backoff_factor: float = 2.0,
    ) -> None:
        """Run a task under supervision with bounded retries and capped backoff.

        CancelledError ALWAYS propagates immediately.
        """
        self.restart_counts[name] = 0

        while not self.is_shutting_down:
            try:
                self.heartbeat(name)
                await task_fn()
                # If normal exit without exception, task completed its loop
                break
            except asyncio.CancelledError:
                logger.info("Supervisor task '%s' received CancelledError; propagating.", name)
                raise
            except Exception as exc:
                if self.is_shutting_down:
                    logger.info(
                        "Supervisor shutting down; ignoring exception in '%s': %s", name, exc
                    )
                    break

                self.restart_counts[name] += 1
                attempt = self.restart_counts[name]
                await self.notify_alert(name, exc, attempt, max_restarts)

                if attempt > max_restarts:
                    logger.critical(
                        "Supervisor task '%s' exceeded max restart attempts (%d). Aborting.",
                        name,
                        max_restarts,
                    )
                    raise RuntimeError(
                        f"Task '{name}' exceeded max restarts ({max_restarts}): {exc}"
                    ) from exc

                backoff = min(max_backoff, initial_backoff * (backoff_factor ** (attempt - 1)))
                logger.warning(
                    "Supervisor restarting '%s' in %.1fs (attempt %d/%d)...",
                    name,
                    backoff,
                    attempt,
                    max_restarts,
                )
                await self.clock.sleep(backoff)
