# Phase 1: Legacy Codebase Inventory

Date: 2026-10-10
Baseline Commit: `a62d6c9` (`tag: pre-v2-baseline`)
Worktree Copy: `../aegis_legacy`

---

## 1. Structure

### 1.1 Source Code Tree & Lines of Code (LOC)
The repository contains 67 non-test Python files (10,500 LOC) and 54 test files (10,074 LOC).

| Directory / Module | Files | Lines of Code | Primary Responsibilities |
|---|---|---|---|
| `models/` | 4 | 1,281 | Pydantic v2 domain schemas (`schemas.py`), contract definitions (`contracts.py`), protocol interfaces (`interfaces.py`) |
| `execution/` | 10 | 2,897 | Adapters for Solana (`solana.py`: 624) and EVM (`evm.py`: 1,019), bankroll sizing (`sizing.py`: 221), preflight checks (`preflight.py`: 109), risk loop (`risk.py`: 258), executor facade (`executor.py`: 217), circuit breakers (`breakers.py`: 69), alerts (`telegram.py`: 25), supervisor (`supervisor.py`: 39), recovery (`recovery.py`: 11) |
| `social/` | 5 | 909 | Social profile ingestion (`providers.py`: 409), handle parsing (`handle.py`: 119), bot/recycled heuristics (`heuristics.py`: 263), facade (`cocoon.py`: 91) |
| `security/` | 8 | 1,043 | Chain security checks: Solana authority/mint/token-2022 (`solana.py`: 234, `solana_rpc.py`: 55), EVM GoPlus/Honeypot (`evm.py`: 211), Holder analysis (`holders.py`: 165), coordinator (`checker.py`: 159), arithmetic checks (`arithmetic.py`: 103), test fakes (`fakes.py`: 55) |
| `filters/` | 3 | 392 | Filters facade (`__init__.py`: 6), Stage 2a arithmetic bounds (`arithmetic.py`: 114), Stage 2b on-chain security bridge (`chain_security.py`: 272) |
| `database/` | 3 | 1,139 | SQLite connection manager (`db.py`: 242), atomic ledger and benching Book (`book.py`: 893) |
| `ingestion/` | 7 | 569 | Market data HTTP clients (`clients.py`: 96), pair discovery (`discovery.py`: 147), normalization (`normalization.py`: 49), paper runner (`paper_scanner.py`: 242), pipeline bridge (`pipeline.py`: 29), arithmetic checks (`arithmetic.py`: 3) |
| `utils/` | 6 | 337 | Injected clock (`clock.py`: 68), token bucket rate limiter (`ratelimit.py`: 40), redacted logging (`logging.py`: 118), shared HTTP session (`http.py`: 68), address helpers (`address.py`: 42) |
| `brain/` | 3 | 10 | Thin proxy re-exports (`judge.py`: 3, `picker.py`: 3) forwarding to top-level files |
| Root core modules | 8 | 1,607 | `config.py` (520), `main.py` (72), `pipeline.py` (421), `judge.py` (306), `picker.py` (196), `dashboard.py` (185), `simulate.py` (101), `runtime.py` (61) |
| `scripts/` | 5 | 288 | Utility checkers: `run_gates.py` (99), `check_config_usage.py` (65), `check_repo.py` (51), `check_traceability.py` (48), `check_handoff.py` (25) |
| Root child scripts | 4 | 108 | Legacy debugging/sub-process scripts: `run_child.py` (40), `logs/build/launch_child*.py` (68) |

### 1.2 Entry Points & Execution Modes
1. **`main.py`** (Primary CLI):
   - `python main.py run [--once]`: Runs market scanner and execution loop (`ingestion.paper_scanner.run_paper_scanner`).
   - `python main.py selfcheck [--offline] [--json]`: Runs system selfcheck.
   - `python main.py reset`: Resets state.
   - `python main.py dashboard`: Launches terminal/web dashboard (`dashboard.py:run_dashboard`).
   - Options: `--halt`, `--watchdog-halt`.
2. **`dashboard.py`**:
   - HTTP server on port 8080 rendering HTML/JSON status.
3. **`simulate.py`**:
   - Deterministic offline market simulation and backtesting runner.
4. **`pipeline.py`**:
   - Monolithic scanner pipeline (`run_pipeline_cycle`).

### 1.3 Configuration Mechanism
- Configuration root is `config.yaml`.
- Loaded via `config.py:load_config(path, env=None)`.
- Uses Pydantic v2 models with `extra="forbid"`.
- Environment variable interpolation using `${VAR}` and `${VAR:-default}` syntax.
- Dual opt-in enforcement for live mode: requires `PAPER_TRADING=false` and `AEGIS_LIVE_CONFIRM=I_ACCEPT_REAL_FUND_RISK` along with non-empty wallet keys and RPC URLs.

---

## 2. Dependencies

### 2.1 Declared Runtime Dependencies (`requirements.txt`)
| Package | Declared Constraint | Actually Imported? | Usage in Code |
|---|---|---|---|
| `aiohttp` | `>=3.9.5,<4` | Yes | `utils/http.py`, `ingestion/clients.py`, `social/providers.py` |
| `aiosqlite` | `>=0.20.0,<1` | Yes | `database/db.py`, `database/book.py` |
| `pydantic` | `>=2.7.0,<3` | Yes | `config.py`, `models/schemas.py`, `models/contracts.py` |
| `solana` | `>=0.34.0,<1` | No (Indirect) | Not directly imported; underlying `solders` is imported |
| `solders` | `>=0.21.0,<1` | Yes | `execution/solana.py`, `security/solana.py` |
| `web3` | `>=7.0,<8` | Yes | `execution/evm.py`, `security/evm.py` |
| `openai` | `>=1.40.0,<3` | Yes | `judge.py` |
| `pyyaml` | `>=6.0.1,<7` | Yes (`yaml`) | `config.py` |
| `tenacity` | `>=8.3.0,<10` | **No (Unused)** | Never imported across the entire codebase |
| `python-dotenv` | `>=1.0.1,<2` | Yes (`dotenv`) | Env loading |

### 2.2 Dev Dependencies (`requirements-dev.txt`)
- `pytest>=8`, `pytest-asyncio>=0.23`, `pytest-cov`, `aioresponses>=0.7.6`, `ruff`, `mypy`, `types-PyYAML`.

---

## 3. Configuration Inventory

All keys from `config.yaml` and their schema definitions in `config.py`:

| Section | Key | Default in `config.yaml` | Target / Usage in Code |
|---|---|---|---|
| `mode` | `paper_trading` | `"${PAPER_TRADING:-true}"` | `config.py:ModeConfig`, controls paper vs live broker |
| `mode` | `live_confirm_env` | `"AEGIS_LIVE_CONFIRM"` | Env var name required for live mode |
| `mode` | `live_confirm_value` | `"I_ACCEPT_REAL_FUND_RISK"` | Required string value (Note: v2 brief specifies `I_ACCEPT_REAL_FUNDS_RISK`) |
| `runtime` | `db_path` | `"desk.db"` | SQLite database file path |
| `runtime` | `log_dir` | `"logs"` | Directory for log files |
| `runtime` | `log_level` | `"INFO"` | Root log level |
| `runtime` | `networks` | `[solana, base, bsc]` | Active enabled networks list |
| `runtime` | `scan_interval_seconds` | `30` | Cycle loop sleep interval |
| `runtime` | `secondary_every_n_cycles` | `2` | DexScreener fetch cadence |
| `runtime` | `cycle_timeout_seconds` | `120` | Max duration per scan cycle |
| `runtime` | `max_candidates_per_cycle` | `12` | Max candidates processed per cycle (v2 brief uses 40) |
| `runtime` | `rpc_concurrency` | `4` | Concurrency limit for RPC calls |
| `runtime` | `shutdown_grace_seconds` | `30` | Grace period on SIGINT/SIGTERM |
| `runtime` | `snapshot_interval_seconds`| `60` | Equity snapshot interval |
| `runtime` | `housekeeping_interval_seconds`| `3600` | Expired bench cleanup interval |
| `runtime` | `transient_failure_bench_count`| `3` | Failure count triggering bench |
| `runtime` | `watchdog_stale_seconds` | `20` | Watchdog timeout |
| `runtime` | `exit_on_shutdown` | `true` | Exit process after graceful shutdown |
| `runtime` | `reset_circuit_ack` | `"RISK_REVIEWED"` | Ack token for manual breaker reset |
| `http.retry` | `initial_backoff_seconds` | `2` | Initial backoff |
| `http.retry` | `max_backoff_seconds` | `30` | Max backoff cap |
| `http.retry` | `max_retries` | `4` | Retry attempt count |
| `http` | `rate_limits_per_minute` | Host-based dictionary | Token bucket limits per host |
| `database` | `busy_timeout_ms` | `5000` | SQLite busy timeout |
| `database` | `bench_minutes` | `permanent: 100000, medium: 360, floating: 25` | Bench duration tiers |
| `ingestion` | `geckoterminal_base_url` | `"https://api.geckoterminal.com/api/v2"` | GeckoTerminal API URL |
| `ingestion` | `dexscreener_base_url` | `"https://api.dexscreener.com"` | DexScreener API URL |
| `ingestion` | `new_pools_pages` | `{solana: 3, base: 1, bsc: 1}` | Pagination limit per chain |
| `filters` | `age_minutes` | `{min: 15, max: 4320}` | Minimum 15 min, max 72 h (4320 min) |
| `filters` | `liquidity_usd_min` | `12000` | Minimum pool liquidity USD |
| `filters` | `volume_24h_usd_min` | `40000` | Minimum 24h volume USD |
| `filters` | `mcap_usd` | `{min: 60000, max: 8000000}` | Mcap range [60k, 8M] USD |
| `filters` | `tx_count_24h_min` | `150` | Minimum 24h trade count |
| `filters` | `honeypot_signature` | `{sells_1h_equals: 0, buys_1h_min: 20}` | Honeypot heuristic |
| `filters` | `sell_ratio` | `{min_share: 0.15, trades_1h_greater_than: 50}` | Minimum sell share |
| `filters` | `holders` | `{top1_max_pct: 5.0, top10_max_pct: 60.0}` | Holder concentration caps |
| `filters` | `token2022` | `{max_transfer_fee_bps: 500}` | Solana Token-2022 transfer fee cap |
| `filters.evm`| `max_buy_tax`, `max_sell_tax` | `0.05, 0.05` | Max 5% buy/sell tax |
| `filters.evm`| `fatal_goplus_flags` | List of 13 strings | Fatal GoPlus security flags |
| `security` | `goplus_base_url` | `"https://api.gopluslabs.io/api/v1"` | GoPlus security API |
| `security` | `honeypot_is_base_url` | `"https://api.honeypot.is"` | Honeypot.is API |
| `social` | `bot_farm` | `{max_age_hours: 48, min_followers_exclusive: 10000}` | Bot farm detection |
| `social` | `recycled` | `{min_age_days: 365, max_tweets: 20, min_followers: 5000, ...}` | Recycled account detection |
| `social` | `no_social_size_multiplier` | `0.6` | Sizing multiplier when social is missing |
| `llm` | `model` | `"${LLM_MODEL:-gpt-4o-mini}"` | LLM model name |
| `llm` | `timeout_ms` | `1200` | LLM API timeout |
| `scoring` | `weights` | `{momentum: 0.35, safety: 0.35, social: 0.30}` | Scoring component weights |
| `scoring` | `vol_liq_ratio_cap` | `0.5` | Flow saturation cap (v2 brief uses 0.25) |
| `scoring` | `min_composite` | `6.5` | Composite hurdle threshold |
| `risk` | `position_size_pct_of_bankroll` | `1.5` | 1.5% bankroll sizing |
| `risk` | `max_position_usd` | `250` | Max position size (v2 brief uses 100.0) |
| `risk` | `min_position_usd` | `10` | Min position size (v2 brief uses 5.0) |
| `risk` | `initial_stop_pct` | `15` | -15% initial stop loss |
| `risk` | `breakeven_trigger_pct` | `20` | +20% breakeven trigger |
| `risk` | `breakeven_stop_pct` | `2` | +2% breakeven stop level |
| `risk` | `trail_trigger_pct` | `40` | +40% trailing trigger |
| `risk` | `trail_pct` | `15` | 15% trailing distance |
| `risk` | `tp2_trigger_pct` | `100` | +100% take profit trigger |
| `risk` | `tp2_sell_fraction` | `0.5` | Sell 50% at TP2 |
| `risk` | `moonbag_trail_pct` | `20` | 20% moonbag trailing distance |
| `execution.solana` | `jupiter_api_url` | `"${JUPITER_API_URL:-https://quote-api.jup.ag/v6}"` | **DEPRECATED** v6 quote API (v2 brief: `https://api.jup.ag/swap/v1/quote`) |
| `execution.solana` | `jito_block_engine_url` | `"${JITO_BLOCK_ENGINE_URL:-https://mainnet.block-engine.jito.wtf}"` | Jito block engine endpoint |
| `paper` | `starting_bankroll_usd` | `1000` | Starting bankroll for paper mode |

---

## 4. Database Baseline

### 4.1 Schema Definition
The legacy schema is managed in `database/db.py` via `aiosqlite`:
- `PRAGMA user_version`: `2` (migrated through `SCHEMA_V1` and `SCHEMA_V2`).
- PRAGMAs: `WAL`, `synchronous=NORMAL`, `foreign_keys=ON`, `busy_timeout=5000`.
- Tables defined in code:
  1. `active_position`: Tracks the single active open position (`CHECK (id = 1)`).
  2. `bench`: Benched token registry with `permanent`, `medium`, `floating` categories.
  3. `trade_history`: Closed trade records with entry/exit prices, PnL, exit reasons.
  4. `position_event`: Audit event log for state transitions.
  5. `order_intent`: Order intent state machine (`CREATED`, `SUBMITTED`, `CONFIRMED`, `FAILED`, `ABANDONED`).
  6. `system_state`: Key-value state storage (halt timestamps, frozen flags).
  7. `bankroll_snapshot`: Equity snapshots over time.
  8. `candidate_log`: Log of candidate evaluations through stages.
  9. `execution_fill`: Fill accounting records.
  10. `execution_cost`: Fee and gas cost records.

### 4.2 Database File State
- Existing `.db` files: **None** (no production SQLite DB existed in the repository or backup archive).
- `active_position` row count: `0`
- `trade_history` row count: `0` (Baseline Win Rate: N/A, Total PnL: $0.00).

---

## 5. External Services & Endpoints

| Service | Legacy URL / Host | Status / Flag | Brief Target (v2) |
|---|---|---|---|
| GeckoTerminal | `https://api.geckoterminal.com/api/v2` | Active | `https://api.geckoterminal.com/api/v2` |
| DexScreener | `https://api.dexscreener.com` | Active | `https://api.dexscreener.com` |
| GoPlus Security | `https://api.gopluslabs.io/api/v1` | Active | `https://api.gopluslabs.io/api/v1` |
| Honeypot.is | `https://api.honeypot.is` | Active | `https://api.honeypot.is` |
| Jupiter Quote | `https://quote-api.jup.ag/v6` | **FLAGGED: DEPRECATED** | `https://api.jup.ag/swap/v1/quote` |
| Jito Block Engine | `https://mainnet.block-engine.jito.wtf` | Active | `https://mainnet.block-engine.jito.wtf` |
| Solana Public RPC | `https://api.mainnet-beta.solana.com` | Rate-limited default | Configured via env |
| Base Public RPC | `https://mainnet.base.org` | Configurable | Configured via env |
| BSC Public RPC | `https://bsc-dataseed.binance.org` | Configurable | Configured via env |
| OpenAI API | `https://api.openai.com/v1` | Active | Configured via env |
| Telegram Bot API | `https://api.telegram.org` | Active | Configured via env |

---

## 6. Tests & Tooling Baseline

Outputs captured in `migration/baseline/`:

1. **Pytest Suite (`pytest.txt`)**:
   - `300 passed, 5 warnings in 5.86s`
   - Exit code: `0`
   - Warnings: Deprecation warnings from `web3` and `websockets` regarding legacy websocket clients.

2. **Type Checking (`mypy.txt`)**:
   - `Found 8 errors in 7 files (checked 64 source files)`
   - Exit code: `1`
   - Failing files:
     - `security/holders.py:165`: `[no-any-return]`
     - `ingestion/clients.py:44`: `[no-any-return]`
     - `social/cocoon.py:75`: `[no-any-return]`
     - `utils/http.py:23`: `[no-any-return]`
     - `judge.py:254, 271`: `[comparison-overlap]`
     - `pipeline.py:421`: `[no-any-return]`
     - `simulate.py:18`: `[type-arg]`
     - `pyproject.toml`: unused override section note.

3. **Linter (`ruff.txt`)**:
   - `Found 21 errors`
   - Exit code: `1`
   - Violations: `E402` (Module level import not at top of file) in `tests/test_evm_adapter.py` (7 violations) and `tests/test_solana_adapter.py` (14 violations).
   - Deprecation warning on top-level ruff configuration in `pyproject.toml`.

4. **CLI Startup & Help Check (`help.txt`)**:
   - `python main.py --help`: Exits `0` with standard arguments (`selfcheck`, `run`, `reset`, `dashboard`).
   - `python main.py --selfcheck`: Exits `0` (`Selfcheck passed.`).

---

## 7. Secrets Scan

Conducted via `migration/probes/secret_scan.py` and git history analysis:
- `.env` is properly listed in `.gitignore` and was **never** committed.
- Git history contains only `.env.example` with empty placeholder assignments.
- Scanned repository files: No active private keys, RPC keys, or bearer tokens found.
- References in documentation (`docs/HOLDER_DATA_SETUP.md:33`) contain generic instruction strings (`export HOLDERS_API_KEY="your-key-here"`).
- Test fixtures (`tests/test_logging.py`, `tests/test_evm_adapter.py`) use synthetic/mock keys exclusively.

---

## 8. Legacy Extras Seed

Features present in legacy that are not part of the v2 brief:

1. **`dashboard.py`**:
   - Live HTTP/HTML dashboard rendering current desk stats, active position, bankroll history, and recent logs.
   - Seed Decision: **flag** (keep optional behind `--dashboard` CLI flag; do not break or impede core v2 engine).
2. **`simulate.py`**:
   - Deterministic offline market simulation generating synthetic candle feeds for pipeline testing.
   - Seed Decision: **keep** (valuable for offline characterization and integration testing).
3. **`pipeline.py`**:
   - Monolithic pipeline abstraction.
   - Seed Decision: **refactor / converge** into `main.py` orchestrator per brief §7.
4. **Extra Database Tables (`position_event`, `bankroll_snapshot`, `candidate_log`, `execution_fill`, `execution_cost`)**:
   - Additional audit and forensic tracking tables created in legacy V1/V2 schema.
   - Seed Decision: **keep** during schema migration to prevent data loss; map core v2 queries to standard tables (`active_position`, `bench`, `trade_history`, `system_state`, `equity_snapshots`, `order_intents`).
5. **Contract / Interface Abstractions (`models/contracts.py`, `models/interfaces.py`)**:
   - Highly abstract typed messaging protocol.
   - Seed Decision: **refactor / simplify** towards the unified `Broker` protocol and concrete Pydantic schemas in `models/schemas.py`.
