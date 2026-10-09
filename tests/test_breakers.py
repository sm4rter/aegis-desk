import pytest

from execution.breakers import DefaultBreaker

pytestmark = pytest.mark.operational


def test_transient_failure() -> None:
    # [[C-TRANSIENT]]
    b = DefaultBreaker(max_transient=3)
    b.record_failure()
    assert not b.is_halted()
    b.record_failure()
    b.record_failure()
    assert b.is_halted()


def test_consecutive_loss_halt() -> None:
    # [[C-LOSS-HALT]]
    b = DefaultBreaker(max_loss=2)
    b.record_trade(-10)
    assert not b.is_halted()
    b.record_trade(-10)
    assert b.is_halted()


def test_drawdown_limit() -> None:
    # [[C-DRAWDOWN]]
    b = DefaultBreaker(max_drawdown=20.0, peak=100.0)
    b.record_trade(-10.0)
    assert not b.is_halted()
    b.record_trade(-15.0)  # peak 100, current 75, drawdown 25
    assert b.is_halted()


def test_exit_priority() -> None:
    # [[C-EXIT-PRIORITY]]
    b = DefaultBreaker(max_transient=1)
    b.record_failure()
    assert b.is_halted()
    assert b.can_exit()  # Halts block entry, not exit
