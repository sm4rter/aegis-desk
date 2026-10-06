from decimal import Decimal

import pytest
from pydantic import ValidationError

from models.contracts import (
    REASON_TIER,
    BankrollMark,
    BenchTier,
    CheckResult,
    Network,
    Quote,
    Reason,
)
from models.interfaces import Clock, FakeClock


def test_check_result_success_invariants() -> None:
    """CheckResult with passed=True requires reason=None and transient=False."""
    cr = CheckResult(passed=True)
    assert cr.passed is True
    assert cr.reason is None
    assert cr.transient is False

    with pytest.raises(ValidationError):
        CheckResult(passed=True, reason=Reason.honeypot)

    with pytest.raises(ValidationError):
        CheckResult(passed=True, transient=True)


def test_check_result_extra_forbidden() -> None:
    """ConfigDict(extra='forbid') prevents arbitrary undeclared fields."""
    with pytest.raises(ValidationError):
        CheckResult(passed=False, reason=Reason.honeypot, unknown_field="unexpected")  # type: ignore[call-arg]


def test_reason_tier_completeness() -> None:
    """REASON_TIER exhaustive map correctly maps every token rejection reason."""
    for r in Reason:
        assert r in REASON_TIER
        tier = REASON_TIER[r]
        assert tier in (BenchTier.permanent, BenchTier.medium, BenchTier.floating)


def test_quote_finite_and_raw_precision() -> None:
    """Quote validates exact raw quantities as positive integers and finite Decimal prices."""
    q = Quote(
        network=Network.solana,
        address="So11111111111111111111111111111111111111112",
        side="BUY",
        input_raw=1000000000,
        output_raw=50000000,
        decimals=9,
        min_output_raw=49000000,
        price_impact_pct=0.5,
        source_price=Decimal("150.25"),
        reference_price=Decimal("150.20"),
        network_fee_native=Decimal("0.0005"),
        embedded_fee_pct=0.3,
        slippage_bps=200,
        source_ts=1700000000,
        expiry_ts=1700000015,
        route_identity="jup_v6_exact_in",
    )
    assert q.input_raw == 1000000000
    assert q.output_raw == 50000000

    # Negative raw quantities rejected
    with pytest.raises(ValidationError):
        q.input_raw = -100


def test_bankroll_mark_precision() -> None:
    """BankrollMark requires exact Decimal representations."""
    bm = BankrollMark(
        equity_usd=Decimal("1000.50"),
        cash_usd=Decimal("950.00"),
        spendable_raw_by_asset={"SOL": 5000000000},
        native_reserve_usd=Decimal("5.00"),
        committed_costs_usd=Decimal("0.50"),
        ts=1700000000,
        trusted=True,
        provenance="local_db_reconciled",
    )
    assert bm.cash_usd == Decimal("950.00")
    assert bm.trusted is True


def test_interfaces_protocols() -> None:
    """Interface protocols are importable and FakeClock adheres to Clock protocol."""
    fake = FakeClock(initial_time=1000)
    assert isinstance(fake, Clock)
    assert fake.now() == 1000
    fake.advance(50)
    assert fake.now() == 1050
