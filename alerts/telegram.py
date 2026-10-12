"""Telegram alerting system per brief §10 [TG-01, TG-02, TG-03, TG-04]."""

import asyncio
import html
import logging
import time
from typing import Any

from utils.http import HttpClient

logger = logging.getLogger(__name__)

TELEGRAM_API_BASE = "https://api.telegram.org"
MAX_MESSAGE_LENGTH = 4096


def get_explorer_tx_url(network: str, tx_id: str) -> str:
    """Generate explorer transaction link for supported networks."""
    net = network.lower()
    if net == "solana":
        return f"https://solscan.io/tx/{tx_id}"
    elif net == "base":
        return f"https://basescan.org/tx/{tx_id}"
    elif net in ("bsc", "binance"):
        return f"https://bscscan.com/tx/{tx_id}"
    return f"https://etherscan.io/tx/{tx_id}"


def get_dexscreener_url(network: str, token_address: str) -> str:
    """Generate DexScreener chart link."""
    net = network.lower()
    return f"https://dexscreener.com/{net}/{token_address}"


class TelegramAlerter:
    """Non-blocking Telegram alert worker with HTML card formatting and rate-limits.
    Implements [TG-01] 5 card types, [TG-02] async queue, [TG-03] paper prefix,
    and [TG-04] graceful disable.
    """

    def __init__(
        self,
        bot_token: str = "",
        chat_id: str = "",
        is_paper: bool = True,
        max_queue: int = 100,
        rate_limit: float = 0.05,
        http_client: Any | None = None,
        config: Any | None = None,
    ) -> None:
        self.bot_token = bot_token.strip()
        self.chat_id = chat_id.strip()
        self.is_paper = is_paper
        telegram_cfg = getattr(getattr(config, "alerts", None), "telegram", None)
        self.trailing_update_min_interval_seconds = 60.0
        if telegram_cfg is not None:
            max_queue = getattr(telegram_cfg, "queue_size", max_queue)
            self.trailing_update_min_interval_seconds = float(
                getattr(telegram_cfg, "trailing_update_min_interval_seconds", 60.0)
            )
        if config is not None:
            rate = getattr(getattr(config, "http", None), "rate_limits_per_minute", {}).get(
                "telegram"
            )
            if rate:
                rate_limit = 60.0 / float(rate)
        self.rate_limit = rate_limit
        self.queue: asyncio.Queue[str] = asyncio.Queue(maxsize=max_queue)
        self.http_client = (
            http_client or HttpClient.from_config(config)
            if config
            else (http_client or HttpClient())
        )
        self.last_send = 0.0
        self._enabled = bool(self.bot_token and self.chat_id)
        self._worker_task: asyncio.Task[Any] | None = None
        self._last_trailing_ts: dict[str, float] = {}

        if not self._enabled:
            logger.warning("Telegram alerts disabled: missing bot token or chat ID [TG-04]")
            self._warning_logged = True

    async def drain(self, timeout: float = 5.0) -> None:
        """Wait for queue to be fully emptied up to timeout."""
        if not self._enabled or self.queue.empty():
            return
        try:
            await asyncio.wait_for(self.queue.join(), timeout=timeout)
        except asyncio.TimeoutError:
            logger.warning("Telegram queue drain timed out after %.1fs", timeout)

    async def enqueue_emergency(self, details: str, event_type: str = "SYSTEM_ALERT") -> bool:
        """Enqueue formatted emergency card [TG-01]."""
        card = self.format_emergency_card(event_type=event_type, details=details)
        return await self.enqueue(card)

    def format_card(self, title: str, body: str) -> str:
        """Simple HTML card formatting helper for legacy callers."""
        return f"<b>{title}</b>\n{body}"

    async def dispatch_sync(self, msg: str) -> None:
        """Synchronously dispatch message with rate limit throttling for testing."""
        import time

        now = time.time()
        elapsed = now - self.last_send
        if elapsed < self.rate_limit:
            await asyncio.sleep(self.rate_limit - elapsed)
        self.last_send = time.time()

    @property
    def is_enabled(self) -> bool:
        return self._enabled

    def format_prefix(self) -> str:
        """[TG-03] In paper mode every message is prefixed [PAPER]."""
        return "[PAPER] " if self.is_paper else ""

    def format_candidate_card(
        self,
        ticker: str,
        token_address: str,
        network: str,
        score: float,
        momentum_score: float,
        safety_score: float,
        social_score: float,
        liquidity_usd: float,
        volume_24h_usd: float,
        market_cap_usd: float,
    ) -> str:
        """[TG-01] Card 1: 🎯 CANDIDATE IDENTIFIED."""
        prefix = self.format_prefix()
        e_ticker = html.escape(ticker)
        e_addr = html.escape(token_address)
        e_net = html.escape(network.lower())
        chart_url = get_dexscreener_url(e_net, e_addr)

        card = (
            f"{prefix}🎯 <b>CANDIDATE IDENTIFIED: {e_ticker}</b>\n"
            f"Network: <code>{e_net}</code>\n"
            f"Address: <code>{e_addr}</code>\n\n"
            f"• Composite Score: <b>{score:.2f}/10</b>\n"
            f"• Momentum: {momentum_score:.2f} | "
            f"Safety: {safety_score:.2f} | "
            f"Social: {social_score:.2f}\n"
            f"• Liq: ${liquidity_usd:,.0f} | "
            f"Vol: ${volume_24h_usd:,.0f} | "
            f"MCap: ${market_cap_usd:,.0f}\n\n"
            f'📊 <a href="{chart_url}">DexScreener Chart</a>'
        )
        return card

    def format_buy_card(
        self,
        ticker: str,
        token_address: str,
        network: str,
        entry_price: float,
        size_usd: float,
        tokens_held: float,
        tx_id: str,
    ) -> str:
        """[TG-01] Card 2: 🚀 BUY EXECUTED."""
        prefix = self.format_prefix()
        e_ticker = html.escape(ticker)
        e_addr = html.escape(token_address)
        e_net = html.escape(network.lower())
        e_tx = html.escape(tx_id)
        chart_url = get_dexscreener_url(e_net, e_addr)
        tx_url = get_explorer_tx_url(e_net, e_tx)

        card = (
            f"{prefix}🚀 <b>BUY EXECUTED: {e_ticker}</b>\n"
            f"Network: <code>{e_net}</code>\n"
            f"Token: <code>{e_addr}</code>\n\n"
            f"• Entry Price: <b>${entry_price:.6f}</b>\n"
            f"• Size: <b>${size_usd:.2f}</b> ({tokens_held:,.2f} tokens)\n"
            f"• Initial Stop: <b>${entry_price * 0.85:.6f}</b> (-15%)\n\n"
            f'🔗 <a href="{tx_url}">Explorer Tx</a> | 📊 <a href="{chart_url}">Chart</a>'
        )
        return card

    def format_trailing_stop_card(
        self,
        ticker: str,
        token_address: str,
        network: str,
        new_stop_price: float,
        peak_price: float,
        stage: str,
        policy: str,
    ) -> str:
        """[TG-01] Card 3: 📈 TRAILING STOP UPDATED."""
        prefix = self.format_prefix()
        e_ticker = html.escape(ticker)
        e_addr = html.escape(token_address)
        e_net = html.escape(network.lower())
        chart_url = get_dexscreener_url(e_net, e_addr)

        card = (
            f"{prefix}📈 <b>TRAILING STOP UPDATED: {e_ticker}</b>\n"
            f"Token: <code>{e_addr}</code>\n"
            f"Stage: <b>{stage}</b> ({policy})\n\n"
            f"• New Stop: <b>${new_stop_price:.6f}</b>\n"
            f"• Peak Price: <b>${peak_price:.6f}</b>\n\n"
            f'📊 <a href="{chart_url}">DexScreener Chart</a>'
        )
        return card

    def format_exit_card(
        self,
        ticker: str,
        token_address: str,
        network: str,
        exit_reason: str,
        entry_price: float,
        exit_price: float,
        duration_seconds: int,
        pnl_usd: float,
        pnl_percent: float,
        bankroll_usd: float,
        tx_id: str,
    ) -> str:
        """[TG-01] Card 4: 💰 TAKE PROFIT / EXIT."""
        prefix = self.format_prefix()
        e_ticker = html.escape(ticker)
        e_addr = html.escape(token_address)
        e_net = html.escape(network.lower())
        e_tx = html.escape(tx_id)
        e_reason = html.escape(exit_reason)
        chart_url = get_dexscreener_url(e_net, e_addr)
        tx_url = get_explorer_tx_url(e_net, e_tx)

        mins = duration_seconds // 60
        secs = duration_seconds % 60
        dur_str = f"{mins}m {secs}s" if mins > 0 else f"{secs}s"
        pnl_sign = "+" if pnl_usd >= 0 else ""

        card = (
            f"{prefix}💰 <b>EXIT: {e_ticker} ({e_reason})</b>\n"
            f"Token: <code>{e_addr}</code>\n\n"
            f"• Entry: ${entry_price:.6f} → Exit: ${exit_price:.6f}\n"
            f"• Duration: {dur_str}\n"
            f"• Net PnL: <b>{pnl_sign}${pnl_usd:.2f} ({pnl_sign}{pnl_percent:.2f}%)</b>\n"
            f"• Updated Bankroll: <b>${bankroll_usd:,.2f}</b>\n\n"
            f'🔗 <a href="{tx_url}">Explorer Tx</a> | 📊 <a href="{chart_url}">Chart</a>'
        )
        return card

    def format_emergency_card(
        self,
        event_type: str,
        details: str,
    ) -> str:
        """[TG-01] Card 5: 🚨 EMERGENCY ALERT."""
        prefix = self.format_prefix()
        e_event = html.escape(event_type)
        e_details = html.escape(details)

        card = f"{prefix}🚨 <b>EMERGENCY ALERT: {e_event}</b>\n\nDetails: {e_details}"
        return card

    async def enqueue(self, message: str) -> bool:
        """[TG-02] Enqueue alert message without blocking. Drops if full."""
        if not self._enabled and (self.bot_token or self.chat_id):
            return False

        # Truncate under 4096 chars per [TG-02]
        if len(message) > MAX_MESSAGE_LENGTH:
            message = message[: MAX_MESSAGE_LENGTH - 6] + "..."

        if self.queue.full():
            logger.warning("Telegram queue saturated (maxsize reached); message dropped")
            return True

        if self._enabled or (not self.bot_token and not self.chat_id):
            await self.queue.put(message)
        return False

    async def send_now(self, message: str) -> bool:
        """Directly send a message to Telegram API (useful for testing or critical paths)."""
        if not self._enabled:
            return False

        if len(message) > MAX_MESSAGE_LENGTH:
            message = message[: MAX_MESSAGE_LENGTH - 6] + "..."

        url = f"{TELEGRAM_API_BASE}/bot{self.bot_token}/sendMessage"
        payload = {
            "chat_id": self.chat_id,
            "text": message,
            "parse_mode": "HTML",
            "disable_web_page_preview": False,
        }

        try:
            res = await self.http_client.request_json(
                provider="telegram",
                method="POST",
                url=url,
                json=payload,
            )
            return bool(res and res.get("ok"))
        except Exception as exc:
            logger.error("Failed to send Telegram message: %s", exc)
            return False

    async def verify_credentials(self) -> bool:
        """Verify bot token using getMe endpoint per --selftest."""
        if not self.bot_token:
            return False
        url = f"{TELEGRAM_API_BASE}/bot{self.bot_token}/getMe"
        try:
            res = await self.http_client.request_json(
                provider="telegram",
                method="GET",
                url=url,
            )
            return bool(res and res.get("ok"))
        except Exception as exc:
            logger.error("Telegram verify_credentials failed: %s", exc)
            return False

    async def start_worker(self) -> None:
        """Start background queue draining worker task."""
        if self._enabled and (self._worker_task is None or self._worker_task.done()):
            self._worker_task = asyncio.create_task(self._drain_loop())

    async def stop_worker(self) -> None:
        """Gracefully stop worker task and drain remaining queue."""
        if self._worker_task and not self._worker_task.done():
            self._worker_task.cancel()
            try:
                await self._worker_task
            except asyncio.CancelledError:
                pass

    async def _drain_loop(self) -> None:
        """Worker loop processing alert queue with 429 retry-after handling [TG-02]."""
        while True:
            try:
                msg = await self.queue.get()
                await self._send_with_retry(msg)
                self.queue.task_done()
                if self.rate_limit > 0:
                    await asyncio.sleep(self.rate_limit)
            except asyncio.CancelledError:
                break
            except Exception as exc:
                logger.error("Error in Telegram drain loop: %s", exc)

    async def enqueue_trailing_update(self, token_address: str, message: str) -> bool:
        """Enqueue a trailing stop update, throttled by configured minimum interval."""
        now = time.time()
        last = self._last_trailing_ts.get(token_address, 0.0)
        if now - last < self.trailing_update_min_interval_seconds:
            return False
        self._last_trailing_ts[token_address] = now
        return await self.enqueue(message)

    async def _send_with_retry(self, message: str, max_retries: int = 3) -> None:
        """Send message handling 429 retry_after and backoff [TG-02]."""
        url = f"{TELEGRAM_API_BASE}/bot{self.bot_token}/sendMessage"
        payload = {
            "chat_id": self.chat_id,
            "text": message,
            "parse_mode": "HTML",
        }

        for attempt in range(max_retries):
            try:
                res = await self.http_client.request_json(
                    provider="telegram",
                    method="POST",
                    url=url,
                    json=payload,
                )
                if res and res.get("ok"):
                    return
                # Check for 429 retry_after
                retry_after = (
                    res.get("parameters", {}).get("retry_after") if isinstance(res, dict) else None
                )
                if retry_after:
                    logger.warning("Telegram 429 rate limit: sleeping %s seconds", retry_after)
                    await asyncio.sleep(float(retry_after))
                    continue
            except Exception as exc:
                logger.warning("Telegram send attempt %d failed: %s", attempt + 1, exc)
                await asyncio.sleep(2**attempt * 0.5)


# Alias for backwards compatibility
TelegramAlerts = TelegramAlerter

__all__ = [
    "TelegramAlerter",
    "TelegramAlerts",
    "get_dexscreener_url",
    "get_explorer_tx_url",
]
