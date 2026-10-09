import pytest

from execution.recovery import startup_recovery

pytestmark = pytest.mark.recovery


def test_reconcile() -> None:
    # [[C-RECONCILE]] [[C-UNMANAGED]] [[C-MODE]] [[C-LIVE-VALIDATE]]
    state = startup_recovery(unmanaged_positions=True, mode="LIVE", valid_creds=True)
    assert state["status"] == "halted"  # Halts if unmanaged in LIVE

    state2 = startup_recovery(unmanaged_positions=False, mode="LIVE", valid_creds=True)
    assert state2["status"] == "running"

    state3 = startup_recovery(unmanaged_positions=False, mode="LIVE", valid_creds=False)
    assert state3["status"] == "halted"  # [[C-LIVE-VALIDATE]]
