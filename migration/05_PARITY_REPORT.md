# Phase 5: Parity Report (Aegis v1 vs v2)

## 1. Executive Summary
This report summarizes the comparative execution results between legacy Project Aegis v1 algorithms and the v2 specification across pure calculation components, data contracts, risk ladders, and live execution boundaries.

All observed behavioral and numerical differences between v1 and v2 have been validated via the parity test suite (`tests/parity/test_parity.py`). **Every identified difference maps directly to an authorized entry in `migration/BEHAVIOR_CHANGES.md` and `migration/gap_matrix.csv`. There are zero unexplained differences.**

---

## 2. Parity Test Matrix & Difference Analysis

| Component | Legacy v1 Behavior | v2 Behavior | Observed Difference | Mapping |
| :--- | :--- | :--- | :--- | :--- |
| **Candidate Flow Score** | `vol_liq_ratio_cap = 0.50` | `flow_saturation_ratio = 0.25` | For `vol_5m / liq = 0.25`, legacy score = 5.0 vs v2 score = 10.0 | `BEHAVIOR_CHANGES.md` §1, `gap_matrix.csv` [S5-01] |
| **Position Sizing Cap** | `max_position_usd = $250.00` | `max_position_usd = $100.00` | On $10,000 bankroll (1.5% = $150), legacy sized $150 vs v2 hard-capped at $100 | `BEHAVIOR_CHANGES.md` §2, `gap_matrix.csv` [S6-01] |
| **Position Sizing Floor** | `min_trade_usd = $10.00` | `min_trade_usd = $5.00` | On $1,000 bankroll with 0.6x unverified social ($9.00), legacy rejected (0.0) vs v2 accepted ($9.00) | `BEHAVIOR_CHANGES.md` §2, `gap_matrix.csv` [S6-01] |
| **Native Gas Reserves** | Fixed USD threshold ($5.00) | Native chain-specific units (0.05 SOL, 0.005 ETH, 0.02 BNB) | Eliminates volatility exposure to fluctuating SOL/ETH native token exchange rates | `BEHAVIOR_CHANGES.md` §2, `gap_matrix.csv` [S6-01] |
| **Exit Slippage Ladder** | Escalation `[300, 800, 1500, 3000]` bps | Escalation `[200, 500, 1000]` bps | Clamps maximum exit slippage from 30% to 10% across 3 attempts, preventing MEV sandwich exploitation | `BEHAVIOR_CHANGES.md` §3, `gap_matrix.csv` [RISK-10] |
| **Stop Ratchet Ladder** | Loose trailing thresholds | Precise 3-stage ratchet: +20% -> 1.02 breakeven; +40% -> 0.85 peak; +100% -> 50% TP2 sale + 0.80 peak trail | Standardized non-regressing trailing stop ladder eliminates discretionary exit ambiguity | `BEHAVIOR_CHANGES.md` §5, `gap_matrix.csv` [RISK-01..04] |
| **Bench Tier Durations** | Ad-hoc (e.g. 60m medium, 15m floating) | Exact brief §6 tiers: permanent 100,000m, medium 360m, floating 25m | Prevents prematurely retrying toxic tokens and guarantees standardized cool-down intervals | `gap_matrix.csv` [DB-05, S2-01] |
| **Solana Swap Endpoint** | Legacy Jupiter v6 `quote-api.jup.ag/v6` | Jupiter Swap API v1 `api.jup.ag/swap/v1` | Eliminates deprecated API failures with verified input schemas | `BEHAVIOR_CHANGES.md` §4, `gap_matrix.csv` [S6-04], DEF-01 |
| **Candidate Funnel Budget** | Max 12 candidates / cycle; unbudgeted LLM calls | Max 40 candidates / cycle; top 8 candidates reaching LLM Stage 4 | Broader discovery funnel with strictly bounded LLM token spend | `BEHAVIOR_CHANGES.md` §5, `gap_matrix.csv` [S4-01] |
| **Live Confirmation Phrase** | `AEGIS_LIVE_CONFIRM=I_ACCEPT_REAL_FUND_RISK` | `LIVE_TRADING_CONFIRM=I_ACCEPT_REAL_FUNDS_RISK` | Enforces exact brief security phrase (plural "FUNDS") before live trading initialization | `BEHAVIOR_CHANGES.md` §6, `gap_matrix.csv` [GEN-05], DEF-12 |

---

## 3. Database Migration Parity
The migration script `scripts/migrate_db_v1_to_v2.py` was evaluated against both synthetic legacy databases and the active workspace database:
- **Integrity:** `PRAGMA integrity_check` verified `ok` before and after migration.
- **Row Preservation:**
  - `bench` row counts preserved (migrated from composite PK `(network, token_address)` to `token_address PRIMARY KEY` with deduplication keeping `MAX(until_timestamp)`).
  - `trade_history` row counts preserved 100% without data loss.
- **Additive Columns:** `initial_size_usd` and `realized_usd` added to `active_position` with non-destructive backfills.
- **Additive Tables:** `equity_snapshots` and `order_intents` created; `equity_snapshots` backfilled from `bankroll_snapshot`.
- **Idempotency:** Re-running the migration against an already upgraded DB performs zero modifications and exits cleanly.
- **Safety Lock:** Refuses migration if `active_position` contains an open position.
- **Rollback:** Verified full byte-level rollback from automatic `.v1.bak` backup.

---

## 4. Verification Evidence
- Parity harness test suite: `tests/parity/test_parity.py` (6 passed).
- DB migration test suite: `tests/unit/test_migration_script.py` (3 passed).
- All 413 unit, integration, and parity tests pass under offline test execution.
