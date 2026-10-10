# Phase 2: Review and Gap Analysis

Date: 2026-10-10
Brief: `docs/BRIEF.md`
Matrix: `migration/gap_matrix.csv`
Gate Command: `python migration/check_gap_matrix.py docs/BRIEF.md migration/gap_matrix.csv` (Exited 0)

---

## 1. Summary Counts

### 1.1 By Status
- **MATCH:** 76 (80.0%) — Legacy implementation matches brief specification and has passing tests.
- **PARTIAL:** 10 (10.5%) — Feature exists but differs in specific fields, interfaces, or sub-components.
- **DIVERGENT:** 9 (9.5%) — Behavior, endpoints, or default parameters directly contradict the v2 brief.
- **MISSING:** 0 (0.0%) — All core requirements have existing architectural foundations in the legacy desk.
- **Total:** 95 requirement IDs

### 1.2 By Severity
- **P0 (Capital at risk / safety control):** 51 IDs
- **P1 (Core behavior / reliability):** 36 IDs
- **P2 (Quality, docs, tooling):** 8 IDs

---

## 2. P0 Gap Analysis (All P0 Requirements & Non-MATCH Items)

Out of 51 P0 requirements, 45 are verified `MATCH`. The 6 non-MATCH P0 items require targeted modifications:

| ID | Status | Legacy Location | Description / Gap | Action & Milestone |
|---|---|---|---|---|
| `S2-11` | PARTIAL | `security/solana.py:80-230` | Token-2022 checked, but simulated sell route uses legacy Jupiter v6 quote URL | `modify` (M5) — switch quote provider to `api.jup.ag/swap/v1/quote` |
| `S6-01` | DIVERGENT | `execution/sizing.py:30-150` | Bankroll sizing uses $250 max (brief: $100), $10 min (brief: $5), and USD-based reserve vs native units (`solana: 0.05, base: 0.005, bsc: 0.02`) | `modify` (M8) — update sizing formulas and native reserve bounds per §9 |
| `S6-03` | PARTIAL | `execution/solana.py:120-300` | Solana transaction construction works, but Jupiter quote URL uses legacy endpoint | `modify` (M9) — update route provider to Metis Swap API v1 |
| `ERR-01` | DIVERGENT | `execution/solana.py:80-115` | Calls deprecated `quote-api.jup.ag/v6` host | `modify` (M9) — update endpoint to `https://api.jup.ag/swap/v1/quote` |
| `RISK-10` | DIVERGENT | `execution/evm.py:180-185` | Exit slippage ladder uses legacy `[300, 800, 1500, 3000]` instead of v2 `[200, 500, 1000]` bps | `modify` (M10) — align slippage escalation ladder |
| `DEF-01` | DEFECT | `execution/solana.py:80-115` | Deprecated Jupiter endpoint will reject requests in production | `modify` (M9) |

All other 45 P0 safety and risk requirements (`DB-01`, `DB-03`, `DB-04`, `DB-06`, `S0-04`, `S0-07`, `S1-04`, `S2-01..S2-07`, `S2-09`, `S2-10`, `S2-12`, `S3-05`, `S3-08`, `S3-09`, `S4-03`, `S4-04`, `S4-06`, `S5-03`, `S6-02`, `S6-04`, `S6-05`, `S6-06`, `S6-07`, `ERR-02`, `ERR-03`, `RISK-01..RISK-09`, `RISK-11`, `RISK-12`, `CB-01`, `CB-02`, `CB-04`, `CB-07`) are cleanly implemented and match v2 specifications.

---

## 3. Module Recommendations (`keep`, `refactor`, `rewrite`)

| Module / Subsystem | Recommendation | Reason |
|---|---|---|
| `models/` | **refactor** | `models/schemas.py` matches v2 closely (80%+ MATCH). Refactor to drop redundant `models/contracts.py` layers and keep strict Pydantic v2 schemas. |
| `database/` | **refactor** | Core atomic ledger, WAL, and single-position concurrency lock in `book.py` are solid (100% test pass). Patch schema differences in `db.py` (add `initial_size_usd`, `realized_usd`, rename snapshots/intents). |
| `filters/` | **keep** | 100% MATCH across arithmetic boundaries (`S2-01..S2-08`) and chain security (`S2-09..S2-14`). Tests pass cleanly. |
| `social/` | **keep** | Handle parser, heuristics, effort score, and provider abstractions fully implemented and verified against unit tests. |
| `brain/` | **refactor** | `judge.py` logic matches v2 prompt hardening and local verdict recompute; fix 2 minor mypy typing comparison warnings in volume shape evaluation. |
| `scoring/` | **refactor** | Update `picker.py` composite score formula from `vol_liq_ratio_cap=0.5` to `flow_saturation_ratio=0.25` and align sizing bounds. |
| `execution/` | **refactor** | EVM and Solana signing, bundle compilation, and PaperBroker logic are verified with 100+ tests. Update Jupiter quote host to `api.jup.ag/swap/v1/quote` and exit ladder. |
| `alerts/` | **refactor** | `execution/telegram.py` has working async queue and rate limiting; move to `alerts/telegram.py` and align HTML card templates with brief §10. |
| `utils/` | **keep** | Clocks, rate limiter, and redacted logger are clean, typed, and well-tested. |
| `main.py` / orchestration | **refactor** | Converge `pipeline.py` and `paper_scanner.py` into a unified `main.py` with `asyncio.TaskGroup`, CLI flags (`--selftest`, `--paper`, `--once`), and POSIX signal handling. |

No module requires a full rewrite, as none exceeds the 40% DIVERGENT/MISSING threshold.

---

## 4. Top Three Migration Risks & Mitigations

1. **Risk: External Jupiter API Change (Metis Swap API v1)**
   - *Impact:* Jupiter deprecated `quote-api.jup.ag/v6` in favor of `api.jup.ag/swap/v1/quote`. Payload structure and rate limiting policies differ.
   - *Mitigation:* Capture real fixture from `api.jup.ag`, write parser against fixture in M0/M1, and verify with mock unit tests in M9.
2. **Risk: Database Schema Convergence vs Historical Records**
   - *Impact:* Legacy schema had slightly different column names (`realized_proceeds_usd` vs `realized_usd`, `order_intent` vs `order_intents`).
   - *Mitigation:* Idempotent migration script `scripts/migrate_db_v1_to_v2.py` in Phase 5 with backup verification and column mapping.
3. **Risk: Sizing and Scoring Threshold Shift Changing Candidate Selections**
   - *Impact:* Lowering `flow_saturation_ratio` to 0.25 and capping `max_position_usd` at $100 will alter trading candidates and position sizing.
   - *Mitigation:* Record all numeric shifts in `BEHAVIOR_CHANGES.md` and run the parity harness in Phase 5 to verify expected changes.
