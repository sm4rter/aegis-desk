import json
from pathlib import Path

import pytest

from simulate import run_simulation


@pytest.mark.asyncio
async def test_simulation_e2e_scenarios_T_SIMULATION_S_SCENARIOS(tmp_path: Path) -> None:
    """[[T-SIMULATION]] [[S-SCENARIOS]] Wires real components end-to-end to fake transports.
    Executes all scenarios defined in §13.1 including:
    1. Clean entry / TP2 / Stop
    2. Circuit breaker triggered
    3. Blind exit triggered
    Generates simulation_summary.json, events.jsonl, SQLite database and reconciliation report.
    Zero broadcast proof and exact ledger reconciliation.
    """
    output_dir = tmp_path / "sim_output"
    summary = await run_simulation(output_dir=output_dir, seed=1729)

    assert summary["overall_pass"] is True
    assert summary["mode"] == "paper"
    assert summary["zero_broadcast_proof"]["mainnet_broadcasts_attempted"] == 0
    assert summary["zero_broadcast_proof"]["fake_rpc_client_used"] is True
    assert summary["zero_broadcast_proof"]["fake_web3_provider_used"] is True

    # Check scenarios passed
    scenarios = summary["scenarios"]
    scenario_names = [s["name"] for s in scenarios]
    assert any("clean_entry_tp2_stop" in s.lower() for s in scenario_names)
    assert any("circuit_breaker" in s.lower() for s in scenario_names)
    assert any("blind_exit" in s.lower() for s in scenario_names)

    for sc in scenarios:
        assert sc["passed"] is True, f"Scenario {sc['name']} failed: {sc.get('error')}"

    # Verify output files
    assert (output_dir / "simulation_summary.json").exists()
    assert (output_dir / "events.jsonl").exists()
    assert (output_dir / "simulation.db").exists()
    assert (output_dir / "reconciliation_report.txt").exists()

    # Verify ledger reconciliation
    rec = summary["ledger_reconciliation"]
    assert rec["raw_tokens_remaining"] == 0
    assert abs(rec["calculated_final_cash"] - rec["actual_final_cash"]) < 1e-6


@pytest.mark.asyncio
async def test_simulation_determinism_S_DETERMINISM(tmp_path: Path) -> None:
    """[[S-DETERMINISM]] Replay runs with the same seed yield identical
    canonical economic events and ledgers.
    """
    dir1 = tmp_path / "run_1"
    dir2 = tmp_path / "run_2"

    sum1 = await run_simulation(output_dir=dir1, seed=1729)
    sum2 = await run_simulation(output_dir=dir2, seed=1729)

    assert sum1["overall_pass"] is True
    assert sum2["overall_pass"] is True

    # Compare ledger reconciliation
    assert sum1["ledger_reconciliation"] == sum2["ledger_reconciliation"]

    # Compare events JSONL line-by-line (excluding transient timestamp differences if any,
    # or exact canonical event structure)
    events1 = [
        json.loads(line) for line in (dir1 / "events.jsonl").read_text().splitlines() if line
    ]
    events2 = [
        json.loads(line) for line in (dir2 / "events.jsonl").read_text().splitlines() if line
    ]

    assert len(events1) == len(events2)
    for e1, e2 in zip(events1, events2, strict=False):
        assert e1["event"] == e2["event"]
        assert e1.get("stage") == e2.get("stage")
        assert e1.get("side") == e2.get("side")
        assert e1.get("tokens_raw") == e2.get("tokens_raw")
        assert e1.get("price") == e2.get("price")
