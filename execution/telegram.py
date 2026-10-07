import asyncio
import time


class TelegramAlerts:
    def __init__(self, max_queue: int = 100, rate_limit: float = 1.0) -> None:
        self.queue: asyncio.Queue[str] = asyncio.Queue(maxsize=max_queue)
        self.rate_limit = rate_limit
        self.last_send = 0.0

    async def enqueue(self, msg: str) -> bool:
        if self.queue.full():
            return True
        await self.queue.put(msg)
        return False

    def format_card(self, title: str, body: str) -> str:
        return f"<b>{title}</b>\n{body}"

    async def dispatch_sync(self, msg: str) -> None:
        now = time.time()
        elapsed = now - self.last_send
        if elapsed < self.rate_limit:
            await asyncio.sleep(self.rate_limit - elapsed)
        self.last_send = time.time()
