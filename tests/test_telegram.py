import pytest

from execution.telegram import TelegramAlerts

pytestmark = pytest.mark.operational


@pytest.mark.asyncio
async def test_queue_saturation() -> None:
    # [[A-QUEUE]]
    t = TelegramAlerts(max_queue=2)
    await t.enqueue("msg1")
    await t.enqueue("msg2")
    # 3rd should drop or handle saturation
    dropped = await t.enqueue("msg3")
    assert dropped


def test_html_cards() -> None:
    # [[A-CARDS]]
    t = TelegramAlerts()
    html = t.format_card("Title", "Body")
    assert "<b>Title</b>" in html
    assert "Body" in html


@pytest.mark.asyncio
async def test_rate_limiting() -> None:
    # [[A-RATE]]
    t = TelegramAlerts(rate_limit=0.1)
    # Fast dispatch, should be delayed
    import time

    start = time.time()
    await t.dispatch_sync("msg1")
    await t.dispatch_sync("msg2")
    assert time.time() - start >= 0.1
