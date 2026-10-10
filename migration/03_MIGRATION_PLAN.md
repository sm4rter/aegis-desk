# Phase 3: Migration Plan (v1 → v2)

Date: 2026-10-10
Target Brief: `docs/BRIEF.md`
Gap Matrix: `migration/gap_matrix.csv` (95 IDs, validated clean)
Mode: AUTONOMOUS

---

## 1. Strategy per Module

Per migration rule 1 ("Rewrite when more than 40% of a module's IDs are DIVERGENT or MISSING, or when it has a P0 defect that cannot be patched locally. Otherwise refactor."):

| Module / Subsystem | DIVERGENT / MISSING % | P0 Unpatchable? | Strategy | Rationale |
|---|---|---|---|---|
| `config.py` / `config.yaml` | 15% (2 of 13) | No | **refactor** | Pydantic loader is robust; update schema to match v2 brief §4 defaults and variable names. |
| `models/schemas.py` | 0% (0 of 8) | No | **refactor** | Additive fields already exist; streamline contracts and standardize type exports. |
| `database/` (`db.py`, `book.py`) | 12% (1 of 8) | No | **refactor** | Single-position lock, WAL, and atomic transactions are 100% verified. Additive columns and bench key alignment can be applied cleanly in place. |
| `ingestion/` | 0% (0 of 8) | No | **refactor** | GeckoTerminal and DexScreener parsers, rate limiters, and retries work; rename/organize into v2 file structure (`ingestion/geckoterminal.py`, `dexscreener.py`). |
| `filters/` (`arithmetic.py`, `chain_security.py`) | 0% (0 of 14) | No | **keep & refactor** | 100% MATCH on boundary tests and chain security logic; update Jupiter quote URL call in `chain_security.py`. |
| `social/` (`cocoon.py`, `heuristics.py`, `providers.py`) | 0% (0 of 9) | No | **keep** | 100% MATCH; clean heuristics and handle parsing. |
| `brain/` (`judge.py`) | 0% (0 of 6) | No | **refactor** | Fix 2 minor typing comparison overlap warnings (`DEF-03`) and verify prompt string against brief §7. |
| `scoring/` (`picker.py`) | 20% (1 of 5) | No | **refactor** | Update composite score formula (`flow_saturation_ratio=0.25`) and integrate v2 sizing thresholds. |
| `execution/` (`solana.py`, `evm.py`, `executor.py`) | 18% (3 of 17) | No | **refactor** | EVM and Solana signing and bundle logic are mature (100+ tests); update Jupiter Swap v1 endpoint, align slippage ladder to `[200, 500, 1000]`, and adapt to `Broker` protocol (`broker.py`, `paper.py`, `jupiter.py`, `jito.py`, `evm_dex.py`). |
| `alerts/` (`telegram.py`) | 0% (0 of 4) | No | **refactor** | Move to `alerts/telegram.py` and align HTML card templates with brief §10. |
| `main.py` / orchestration | 33% (2 of 6) | No | **refactor** | Converge `pipeline.py` and `paper_scanner.py` into a unified `main.py` supervisor using `asyncio.TaskGroup` and POSIX signal handlers. |

All modules fall well below the 40% threshold and will be **refactored in place** rather than rewritten.

---

## 2. Milestone Mapping

Milestones execute in strict brief order M1 to M13:

- **M0:** Install v2 verification scripts (`verify_all.sh`, `check_placeholders.sh`, `check_secrets.sh`, `check_traceability.py`), capture official API specs & fixtures in `docs/API_NOTES.md` and `tests/fixtures/`.
- **M1:** Configuration, schemas, and utilities:
  - Closes: `GEN-04`, `GEN-05`, `GEN-09`, `S1-01`, `S1-02`, `S1-03`, `S1-04`, `S0-05`, `S0-06`.
  - Closes Defects: `DEF-07`, `DEF-12`.
- **M2:** Database engine, atomic book, and schema migration:
  - Closes: `DB-01`, `DB-02`, `DB-03`, `DB-04`, `DB-05`, `DB-06`.
- **M3:** Market ingestion:
  - Closes: `S0-01`, `S0-02`, `S0-03`, `S0-04`, `S0-07`, `S0-08`.
  - Closes Defects: `DEF-05`.
- **M4:** Arithmetic filters:
  - Closes: `S2-01`, `S2-02`, `S2-03`, `S2-04`, `S2-05`, `S2-06`, `S2-07`, `S2-08`.
- **M5:** Chain security and on-chain checks:
  - Closes: `S2-09`, `S2-10`, `S2-11`, `S2-12`, `S2-13`, `S2-14`.
  - Closes Defects: `DEF-04`.
- **M6:** Social cocoon & heuristics:
  - Closes: `S3-01`, `S3-02`, `S3-03`, `S3-04`, `S3-05`, `S3-06`, `S3-07`, `S3-08`, `S3-09`.
  - Closes Defects: `DEF-06`.
- **M7:** LLM Judge:
  - Closes: `S4-01`, `S4-02`, `S4-03`, `S4-04`, `S4-05`, `S4-06`.
  - Closes Defects: `DEF-03`.
- **M8:** Composite scoring & sizing:
  - Closes: `S5-01`, `S5-02`, `S5-03`, `S5-04`, `S6-01`.
- **M9:** Execution adapters & Broker:
  - Closes: `S6-02`, `S6-03`, `S6-04`, `S6-05`, `S6-06`, `S6-07`, `ERR-01`, `ERR-02`, `ERR-03`, `GEN-11`.
  - Closes Defects: `DEF-01`.
- **M10:** Risk engine & Circuit breakers:
  - Closes: `RISK-01` through `RISK-12`, `CB-01`, `CB-02`, `CB-03`, `CB-04`.
- **M11:** Telegram alerts:
  - Closes: `TG-01`, `TG-02`, `TG-03`, `TG-04`.
- **M12:** Orchestration, supervisor, and CLI:
  - Closes: `CB-05`, `CB-06`, `CB-07`, `GEN-03`, `GEN-06`.
  - Closes Defects: `DEF-02`, `DEF-08`.
- **M13:** Hardening, type cleanliness, and documentation:
  - Closes: `GEN-01`, `GEN-02`, `GEN-07`, `GEN-08`, `GEN-10`.
  - Closes Defects: `DEF-09`, `DEF-10`, `DEF-11`, `DEF-13`.

---

## 3. Database Migration Design (`scripts/migrate_db_v1_to_v2.py`)

### 3.1 Schema Diff
- `active_position`:
  - Add additive columns: `initial_size_usd REAL NOT NULL DEFAULT 0.0`, `realized_usd REAL NOT NULL DEFAULT 0.0`.
  - Backfill if open position exists: `initial_size_usd = size_usd`, `realized_usd = COALESCE(realized_proceeds_usd, 0.0)`.
- `bench`:
  - Primary key in v2 is `token_address TEXT PRIMARY KEY` (legacy was compound `(network, token_address)`).
  - Migrate records keeping the max `until_timestamp` per `token_address`.
- `equity_snapshots`:
  - Create table: `CREATE TABLE IF NOT EXISTS equity_snapshots (ts INTEGER PRIMARY KEY, equity_usd REAL NOT NULL);`.
  - Backfill from legacy `bankroll_snapshot`: `INSERT OR IGNORE INTO equity_snapshots (ts, equity_usd) SELECT ts, bankroll_usd FROM bankroll_snapshot;`.
- `order_intents`:
  - Create table:
    ```sql
    CREATE TABLE IF NOT EXISTS order_intents (
        intent_id TEXT PRIMARY KEY,
        kind TEXT NOT NULL,
        token_address TEXT NOT NULL,
        status TEXT NOT NULL,
        created_at INTEGER NOT NULL,
        tx_ref TEXT,
        detail TEXT
    );
    ```
  - Backfill from legacy `order_intent`: Map `side` to `kind`, cast `id` to string `intent_id`, map states (`CREATED` -> `PENDING`, `CONFIRMED` -> `CONFIRMED`, `FAILED` -> `FAILED`).
- `system_state`:
  - Ensure table exists: `CREATE TABLE IF NOT EXISTS system_state (key TEXT PRIMARY KEY, value TEXT NOT NULL, updated_at INTEGER NOT NULL);`.

### 3.2 Migration Rules & Safeguards
1. **Keyed on `PRAGMA user_version = 3`**: Idempotent; skips execution if version is already >= 3.
2. **Atomic Transaction**: Enclosed within `BEGIN IMMEDIATE ... COMMIT`. Rolls back on any error.
3. **Automatic Backup**: Backs up source DB to `<db_path>.backup.<timestamp>` prior to touching any byte.
4. **`--dry-run` Flag**: Executes migration on an in-memory or temporary copy and verifies integrity without writing to the source file.
5. **Open Position Gate**: Refuses to migrate if `active_position` has any row unless `--allow-open-position` flag is explicitly passed.
6. **Integrity Check**: Requires `PRAGMA integrity_check` to return `ok`.

---

## 4. Config & Behavior Mappings
- Detailed configuration mappings recorded in `migration/CONFIG_MAP.md`.
- Detailed trading decision changes recorded in `migration/BEHAVIOR_CHANGES.md`.

---

## 5. Risks and Mitigations

| Risk | Scenario | Mitigation |
|---|---|---|
| Open Position During Cutover | Legacy desk shut down with active position in `desk.db`. | Migration script refuses to run without `--allow-open-position`. Operator runbook mandates checking `SELECT count(*) FROM active_position` before cutover. If allowed, backfills `initial_size_usd = size_usd` and resumes position monitoring seamlessly. |
| Incompatible Jupiter Quote Response | Jupiter Swap API v1 response schema differs from v6. | Save official fixture in `tests/fixtures/jupiter_quote_v1.json`. Implement Pydantic parser with unit test before switching execution callers. |
| Database Lock Contention | Scanner coroutines attempting to write during risk engine updates. | Single write lock via `asyncio.Lock` with `BEGIN IMMEDIATE` and 5000ms busy timeout ensures no `busy` errors. |
| Flaky Network Tests | Third-party services timing out during build verification. | Unit tests run strictly offline with sockets disabled (`pytest-socket`); all external responses mocked via fixtures. |
