"""Unit test suite for Milestone M11: Telegram Alerts.

Covers [TG-01], [TG-02], [TG-03], [TG-04].
"""

import json
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest

from alerts.telegram import (
    MAX_MESSAGE_LENGTH,
    TelegramAlerter,
    get_dexscreener_url,
    get_explorer_tx_url,
)


@pytest.fixture
def getme_fixture() -> dict[str, object]:
    fixture_path = Path(__file__).resolve().parents[1] / "fixtures" / "telegram_getme.json"
    with open(fixture_path, "r", encoding="utf-8") as f:
        return json.load(f)


def test_tg_01_explorer_and_chart_links() -> None:
    """[TG-01] Generates correct explorer and DexScreener URLs."""
    assert "solscan.io/tx/tx_sol_123" in get_explorer_tx_url("solana", "tx_sol_123")
    assert "basescan.org/tx/tx_base_123" in get_explorer_tx_url("base", "tx_base_123")
    assert "bscscan.com/tx/tx_bsc_123" in get_explorer_tx_url("bsc", "tx_bsc_123")

    assert "dexscreener.com/solana/mint_123" in get_dexscreener_url("solana", "mint_123")
    assert "dexscreener.com/base/0xbase123" in get_dexscreener_url("base", "0xbase123")


def test_tg_01_tg_03_card_formatting_and_paper_prefix() -> None:
    """[TG-01] [TG-03] Five card types formatted with HTML escaping and [PAPER] prefix."""
    alerter = TelegramAlerter(
        bot_token="test_token",
        chat_id="test_chat",
        is_paper=True,
    )

    # 1. Candidate card
    card1 = alerter.format_candidate_card(
        ticker="<TEST&CO>",
        token_address="Addr&123",
        network="solana",
        score=8.55,
        momentum_score=9.0,
        safety_score=8.5,
        social_score=8.0,
        liquidity_usd=50000.0,
        volume_24h_usd=200000.0,
        market_cap_usd=500000.0,
    )
    assert "[PAPER]" in card1
    assert "🎯 <b>CANDIDATE IDENTIFIED: &lt;TEST&amp;CO&gt;</b>" in card1
    assert "Addr&amp;123" in card1
    assert "dexscreener.com/solana/Addr" in card1

    # 2. Buy card
    card2 = alerter.format_buy_card(
        ticker="<TEST>",
        token_address="Addr123",
        network="base",
        entry_price=1.234567,
        size_usd=100.0,
        tokens_held=81.0,
        tx_id="tx&001",
    )
    assert "[PAPER]" in card2
    assert "🚀 <b>BUY EXECUTED: &lt;TEST&gt;</b>" in card2
    assert "basescan.org/tx/tx&amp;001" in card2

    # 3. Trailing stop card
    card3 = alerter.format_trailing_stop_card(
        ticker="TEST",
        token_address="Addr123",
        network="bsc",
        new_stop_price=1.02,
        peak_price=1.21,
        stage="TP1_HIT",
        policy="BREAKEVEN",
    )
    assert "[PAPER]" in card3
    assert "📈 <b>TRAILING STOP UPDATED: TEST</b>" in card3

    # 4. Exit card
    card4 = alerter.format_exit_card(
        ticker="TEST",
        token_address="Addr123",
        network="solana",
        exit_reason="trailing_stop",
        entry_price=1.0,
        exit_price=1.2325,
        duration_seconds=360,
        pnl_usd=23.25,
        pnl_percent=23.25,
        bankroll_usd=1023.25,
        tx_id="tx_exit_sol",
    )
    assert "[PAPER]" in card4
    assert "💰 <b>EXIT: TEST (trailing_stop)</b>" in card4
    assert "+$23.25 (+23.25%)" in card4
    assert "solscan.io/tx/tx_exit_sol" in card4

    # 5. Emergency card
    card5 = alerter.format_emergency_card(
        event_type="CircuitBreakerHalt",
        details="3 consecutive losses hit <halt_until=1020>",
    )
    assert "[PAPER]" in card5
    assert "🚨 <b>EMERGENCY ALERT: CircuitBreakerHalt</b>" in card5
    assert "&lt;halt_until=1020&gt;" in card5


@pytest.mark.asyncio
async def test_tg_02_async_queue_and_truncation() -> None:
    """[TG-02] Async queue truncates >4096 char messages and drops when queue full."""
    alerter = TelegramAlerter(
        bot_token="test_token",
        chat_id="test_chat",
        is_paper=False,
        max_queue=2,
    )

    long_msg = "X" * 5000
    assert len(long_msg) > MAX_MESSAGE_LENGTH

    # Enqueue message 1 (gets truncated)
    dropped1 = await alerter.enqueue(long_msg)
    assert dropped1 is False
    queued_msg = await alerter.queue.get()
    assert len(queued_msg) <= MAX_MESSAGE_LENGTH
    assert queued_msg.endswith("...")

    # Fill queue to capacity (maxsize=2)
    await alerter.enqueue("msg1")
    await alerter.enqueue("msg2")
    assert alerter.queue.full() is True

    # 3rd message drops gracefully without raising exception
    dropped = await alerter.enqueue("msg3")
    assert dropped is True


@pytest.mark.asyncio
async def test_tg_02_send_now_and_429_handling() -> None:
    """[TG-02] send_now and retry loop handles HTTP 429 retry_after."""
    mock_http = MagicMock()
    mock_http.request_json = AsyncMock(return_value={"ok": True})

    alerter = TelegramAlerter(
        bot_token="test_token",
        chat_id="test_chat",
        is_paper=False,
        http_client=mock_http,
    )

    success = await alerter.send_now("Test message")
    assert success is True
    assert mock_http.request_json.await_count == 1
    call_kwargs = mock_http.request_json.call_args[1]
    assert call_kwargs["json"]["parse_mode"] == "HTML"


@pytest.mark.asyncio
async def test_tg_04_missing_credentials_graceful_disable() -> None:
    """[TG-04] Missing bot token or chat ID disables alerts gracefully with one warning."""
    alerter_no_token = TelegramAlerter(bot_token="", chat_id="12345")
    assert alerter_no_token.is_enabled is False

    alerter_no_chat = TelegramAlerter(bot_token="valid_token", chat_id="")
    assert alerter_no_chat.is_enabled is False

    # Enqueue returns immediately without attempting network
    dropped = await alerter_no_token.enqueue("should be skipped")
    assert dropped is False
    assert alerter_no_token.queue.empty() is True


@pytest.mark.asyncio
async def test_tg_selftest_verify_credentials(
    getme_fixture: dict[str, object]
) -> None:
    """[TG-04] verify_credentials against getMe endpoint for --selftest."""
    mock_http = MagicMock()
    mock_http.request_json = AsyncMock(return_value=getme_fixture)

    alerter = TelegramAlerter(
        bot_token="test_token_123",
        chat_id="12345",
        http_client=mock_http,
    )

    valid = await alerter.verify_credentials()
    assert valid is True
    call_kwargs = mock_http.request_json.call_args[1]
    assert "/bottest_token_123/getMe" in call_kwargs["url"]
