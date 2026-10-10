"""Re-export TelegramAlerts from alerts/telegram.py for backwards compatibility."""

from alerts.telegram import (
    TelegramAlerter,
    TelegramAlerts,
    get_dexscreener_url,
    get_explorer_tx_url,
)

__all__ = [
    "TelegramAlerter",
    "TelegramAlerts",
    "get_dexscreener_url",
    "get_explorer_tx_url",
]
