import asyncio
import time
from typing import Any, Coroutine, Dict, List, Optional


class Supervisor:
    def __init__(self) -> None:
        self.tasks: List[Coroutine[Any, Any, Any]] = []
        self.heartbeats: Dict[str, float] = {}
        self.benches: Dict[str, float] = {}
        self.is_shutting_down = False

    def spawn(self, coro: Coroutine[Any, Any, Any]) -> None:
        self.tasks.append(coro)

    async def run_all(self) -> List[Any]:
        results = await asyncio.gather(*self.tasks, return_exceptions=True)
        return list(results)

    def heartbeat(self, task_id: str) -> None:
        self.heartbeats[task_id] = time.time()

    def is_alive(self, task_id: str, timeout: float = 5.0) -> bool:
        if task_id not in self.heartbeats:
            return False
        return (time.time() - self.heartbeats[task_id]) <= timeout

    def add_bench(self, name: str, expiry: float) -> None:
        self.benches[name] = expiry

    def housekeeping(self, now: Optional[float] = None) -> None:
        if now is None:
            now = time.time()
        expired = [k for k, v in self.benches.items() if v < now]
        for k in expired:
            del self.benches[k]

    def request_shutdown(self) -> None:
        self.is_shutting_down = True
