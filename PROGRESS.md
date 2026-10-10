# PROGRESS — Aegis v1 → v2 migration

Brief: `docs/BRIEF.md` (copy of `hermes_aegis_prompt-latest v2.md`). Migration rules: `aegis_v1_to_v2_migration_prompt.md`.
Mode: AUTONOMOUS. Legacy v1 docs moved to `docs/legacy/{PROGRESS,DECISIONS,BLOCKERS}_v1.md`.

## Phase checklist
- [x] Phase 0 — preflight & snapshot
  - baseline commit `a62d6c9` on `fix/m14-findings`, tag `pre-v2-baseline`
  - backup `../aegis_legacy_backup_20261009_231452.tar.gz`
  - branch `v2-migration`; read-only worktree `../aegis_legacy` at `pre-v2-baseline`
  - legacy venv: existing `.venv` (Python 3.11.15)
- [x] Phase 1 — inventory (`migration/01_INVENTORY.md`)
  - Full codebase analysis: 67 non-test Python files (10,500 LOC), 54 test files (10,074 LOC)
  - Baseline test run: 300 passed, 5 warnings; mypy: 8 errors; ruff: 21 errors
  - Dependencies, database schema, external URLs, and secrets audited
- [x] Phase 2 — gap analysis (`gap_matrix.csv`, `defects.csv`, `legacy_extras.csv`, `02_GAP_ANALYSIS.md`)
  - 95 requirement IDs: 76 MATCH, 10 PARTIAL, 9 DIVERGENT, 0 MISSING; 51 P0, 36 P1, 8 P2
  - Defect review: 13 defects logged; Legacy extras: 7 features classified
  - Gate: `python migration/check_gap_matrix.py docs/BRIEF.md migration/gap_matrix.csv` exits 0
- [x] Phase 3 — plan (`03_MIGRATION_PLAN.md`, `CONFIG_MAP.md`, `BEHAVIOR_CHANGES.md`), v2 tooling, API_NOTES
  - Module strategy: all modules refactored in place (all below 40% threshold)
  - Database migration design specified with user_version=3, atomic transaction, rollback
  - Config & behavior mappings detailed in `CONFIG_MAP.md` and `BEHAVIOR_CHANGES.md`
  - v2 tooling installed: `verify_all.sh`, `check_placeholders.sh`, `check_secrets.sh`, `check_traceability.py`
  - M0 API verification complete: `docs/API_NOTES.md` and 10 fixtures in `tests/fixtures/`
  - Baseline tool runs recorded:
    - `check_placeholders.sh`: 0 violations (PASSED)
    - `check_secrets.sh`: 0 violations (PASSED)
    - `check_traceability.py`: 95 requirements untagged in legacy tests
    - `ruff check`: 23 errors in tests/code
    - `mypy`: 8 errors in 7 files
- [ ] Phase 4 — implementation M1..M13
  - [x] M1: Foundations — config, schemas, retry, rate limit, clock (`utils/retry.py`, `utils/http.py`, `utils/clock.py`, `utils/ratelimit.py`, `models/schemas.py`, `config.py`, `tests/unit/test_m1_contracts.py`).
  - [x] M2: Database & book (`database/db.py`, `database/book.py`, `tests/unit/test_m2_database.py`).
  - [x] M3: Ingestion (`geckoterminal.py`, `dexscreener.py`, `ingestion/pipeline.py`, `tests/unit/test_m3_ingestion.py`).
  - [x] M4: Arithmetic filters (`filters/arithmetic.py`, `tests/unit/test_m4_filters.py`).
  - [x] M5: Chain security (`filters/chain_security.py`, `security/holders.py`, `security/solana.py`, `security/evm.py`, `tests/unit/test_m5_chain_security.py`).
  - [x] M6: Social cocoon (`social/cocoon.py`, `social/providers.py`, `tests/unit/test_m6_social.py`).
  - [x] M7: Brain judge (`brain/judge.py`, `judge.py`, `tests/unit/test_m7_judge.py`).
  - [x] M8: Scoring & sizing (`scoring/picker.py`, `sizing.py`, `tests/unit/test_m8_scoring.py`).
  - [x] M9: Execution (`execution/broker.py`, `execution/paper.py`, `execution/jupiter.py`, `execution/jito.py`, `execution/evm_dex.py`, `tests/unit/test_m9_execution.py`).
  - [x] M10: Risk engine & breakers (`execution/risk_engine.py`, `breakers.py`, `database/book.py`, `tests/unit/test_m10_risk.py`).
  - [x] M11: Alerts (`alerts/telegram.py`, `execution/telegram.py`, `tests/unit/test_m11_alerts.py`).
  - [x] M12: Supervisor & CLI (`main.py`, `execution/supervisor.py`, `tests/unit/test_m12_orchestration.py`).
  - [x] M13: Hardening (`check_traceability.py`, pinned deps, clean lints, documentation, type cleanliness).
- [x] Phase 5 — DB migration + parity (`scripts/migrate_db_v1_to_v2.py`, `tests/parity/test_parity.py`, `migration/05_PARITY_REPORT.md`, `migration/CUTOVER.md`, `migration/ROLLBACK.md`, `SECURITY_FINDINGS.md`).
- [ ] Phase 6 — handover

## Last gate result
Phase 5 passed: DB migration tested on synthetic and workspace DBs (preservation, idempotency, integrity check ok, rollback verified); parity suite passed (6 tests) with zero unexplained differences. Total tests: 413 passing, 0 ruff errors, 0 mypy strict errors in 72 files.

## Next action
Phase 6 — Definition of Done & Handover:
1. Run full `./scripts/verify_all.sh` (placeholders, ruff, format, mypy strict, secrets, traceability, compileall, pytest with coverage).
2. Run `python migration/check_gap_matrix.py docs/BRIEF.md migration/gap_matrix.csv --final`.
3. Validate operational entry points: `python main.py --paper --once` and `python main.py --selftest`.
4. Tag commit `v2.0.0-paper`.
5. Render final handover report.



