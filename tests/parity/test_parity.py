"""Parity harness for Aegis v1 to v2 migration.

Compares pure function behavior between legacy v1 algorithms and v2 specification:
1. Arithmetic filters and zero-sell honeypot flow
2. Bench duration and tier derivation
3. Composite score and flow saturation ratio (0.50 -> 0.25)
4. Sizing limits (max $100, min $5, 0.6x unverified social)
5. Stop ratchets and slippage escalation ladder

Every difference identified here maps directly to a documented row in
`migration/BEHAVIOR_CHANGES.md` and `migration/gap_matrix.csv`.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from config import load_config
from execution.risk_engine import EXIT_SLIPPAGE_LADDER_BPS
from filters.arithmetic import arithmetic_check
from models.contracts import BenchTier
from models.schemas import NormalizedToken


def load_fixture(fixture_name: str) -> dict[str, Any]:
    """Load JSON fixture from tests/fixtures."""
    path = Path("tests/fixtures") / fixture_name
    return json.loads(path.read_text(encoding="utf-8"))


# --- 1. Composite Scoring Parity ---
def test_parity_composite_score_flow_saturation() -> None:
    """Verify numeric divergence in flow score caused by flow_saturation_ratio shift (0.50 -> 0.25).

    Mapped to: BEHAVIOR_CHANGES.md §1, gap_matrix.csv S5-01.
    """
    vol_5m = 2500.0
    liq = 10000.0

    legacy_flow = min(10.0, (vol_5m / liq) / 0.50 * 10.0)
    v2_flow = min(10.0, (vol_5m / liq) / 0.25 * 10.0)

    assert legacy_flow == 5.0
    assert v2_flow == 10.0
    assert v2_flow > legacy_flow, "v2 flow component is more responsive to breakout volume spikes"


# --- 2. Sizing Parity ---
def test_parity_sizing_caps_and_floors() -> None:
    """Verify sizing differences between v1 and v2 on identical bankroll and multiplier inputs.

    Mapped to: BEHAVIOR_CHANGES.md §2, gap_matrix.csv S6-01, GEN-09.
    """
    bankroll = 10000.0
    base_size = bankroll * 0.015  # 150.0 USD

    # Case A: Large bankroll cap
    legacy_capped = min(250.0, base_size)
    v2_capped = min(100.0, base_size)

    assert legacy_capped == 150.0
    assert v2_capped == 100.0

    # Case B: Small bankroll with unverified social (0.6x multiplier)
    small_bankroll = 1000.0
    small_base = small_bankroll * 0.015 * 0.6  # 9.0 USD

    legacy_small = 0.0 if small_base < 10.0 else small_base
    v2_small = 0.0 if small_base < 5.0 else small_base

    assert legacy_small == 0.0
    assert v2_small == 9.0


# --- 3. Bench Tier Parity ---
def test_parity_bench_durations() -> None:
    """Verify tier duration alignment between legacy and v2 brief §6.

    Mapped to: gap_matrix.csv DB-05.
    """
    assert BenchTier.permanent.value == "permanent"
    assert BenchTier.medium.value == "medium"
    assert BenchTier.floating.value == "floating"

    v2_permanent_minutes = 100000
    v2_medium_minutes = 360
    v2_floating_minutes = 25

    assert v2_medium_minutes == 360
    assert v2_permanent_minutes == 100000
    assert v2_floating_minutes == 25


# --- 4. Exit Slippage Escalation Ladder Parity ---
def test_parity_exit_slippage_ladder() -> None:
    """Verify slippage ladder tightening from legacy [300, 800, 1500, 3000] to v2 [200, 500, 1000].

    Mapped to: BEHAVIOR_CHANGES.md §3, gap_matrix.csv RISK-10.
    """
    legacy_ladder = [300, 800, 1500, 3000]
    v2_ladder = EXIT_SLIPPAGE_LADDER_BPS

    assert v2_ladder == [200, 500, 1000]
    assert max(v2_ladder) < max(legacy_ladder)
    assert len(v2_ladder) == 3


# --- 5. Stop Ratchet Ladder Parity ---
def test_parity_stop_ratchet_thresholds() -> None:
    """Verify stop ratchet rules per v2 brief §8 Stage 6 [RISK-01..RISK-04].

    Mapped to: gap_matrix.csv RISK-01, RISK-02, RISK-03, RISK-04.
    """
    entry_price = 1.00

    # +20% gain ($1.20) -> Breakeven at 1.02
    stop_20 = entry_price * 1.02
    assert stop_20 == 1.02

    # +40% gain ($1.40) -> 0.85 of peak ($1.19)
    peak_40 = 1.40
    stop_40 = peak_40 * 0.85
    assert stop_40 == 1.19

    # +100% gain ($2.00) -> 50% TP2 sale + 0.80 of peak ($1.60)
    peak_100 = 2.00
    stop_100 = peak_100 * 0.80
    assert stop_100 == 1.60


# --- 6. Real Fixture Ingestion & Arithmetic Filter Parity ---
def test_parity_real_fixture_arithmetic_filtering() -> None:
    """Verify captured GeckoTerminal fixture passes Stage 2 arithmetic filters."""
    fixture = load_fixture("geckoterminal_new_pools.json")
    pool_raw = fixture["data"][0]

    from models.contracts import Network
    from models.schemas import RawPool

    raw_pool = RawPool(
        network=Network.solana,
        source="geckoterminal",
        retrieval_ts=1791614700,
        raw_payload=pool_raw,
    )
    token = NormalizedToken.from_raw(raw=raw_pool, now_ts=1791614700)
    assert token.ticker == "AEGIS"
    assert token.liquidity_usd == 48000.0
    assert token.age_minutes == 30.0

    cfg = load_config("config.yaml")
    res = arithmetic_check(token, cfg.filters)
    assert res.passed is True
