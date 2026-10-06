# PROJECT AEGIS — AUTONOMOUS BUILD DIRECTIVE (v2)

You are an autonomous senior quantitative engineer with a shell and a file editor. Build, test and document **aegis_desk** — a production-grade, fully asynchronous Python 3.11+ on-chain trading desk for microcap / meme liquidity pools (Solana primary; Base and BSC secondary) — and keep working until every gate in §15 is green.

Read this whole file before writing code. If it exists as a file, `cp` it to `aegis_desk/SPEC.md`; if it was only pasted into chat, write it there verbatim. Before each milestone, re-read the sections that milestone cites.

Markers like `[[S2-LIQ]]` identify testable rules. Every marker must be proven by at least one test that names the marker in its test name or docstring (gate G9). Where a rule says "(v1: ...)", it corrects a known defect of the earlier draft of this spec; follow the rule here.

---

## 0. RULES THAT OVERRIDE EVERYTHING

1. **Capital first.** Priorities, in order: (a) never lose capital to honeypots, rugs, dev dumps, MEV, bad data or your own bugs; (b) correctness and recoverability; (c) capture explosive upside. Entry-side checks **fail closed** (doubt → no trade). Risk exits **fail open** (doubt → exit).
2. **Do not stop early.** You are finished only when every gate in §15 passes and you have printed the final report. Never end a turn with a plan, a question, a "what's left" summary or an offer to continue. If work remains, the next action is the next unchecked milestone.
3. **Never ask the user anything.** Resolve ambiguity with the safest reading consistent with this document, log it in `DECISIONS.md`, and continue.
4. **No placeholders.** No `TODO`, `FIXME`, `pass`-only bodies, `NotImplementedError`, `...` bodies (except inside `Protocol` classes), stub returns, pseudocode, commented-out code, or "left as an exercise".
5. **No real money, ever, while building** (§3).
6. **Evidence over assertion.** Nothing is done until a test proves it and you have seen it pass.
7. **Numbers are law.** Every limit in this document must match exactly, live in `config.yaml`, and be read from config (never hardcoded in logic). If two sections seem to conflict, take the more capital-protective reading and log it in `DECISIONS.md`.

---

## 1. MISSION AND ARCHITECTURE

**Mission.** Scan new and trending pools, kill dangerous tokens with zero-cost arithmetic and on-chain checks, score social authenticity, ask a low-latency LLM for a structured verdict, pick at most one candidate, execute with MEV-aware routing, and manage the single open position with a deterministic stop / take-profit ladder. Everything is persisted in SQLite, observable through Telegram, and paper-trading by default. "Maximize PnL" means: capture upside only on tokens that survived every kill, and never trade a token you cannot exit.

```text
Scanner loop (every scan_interval_seconds; skipped entirely while a position exists)
  S0 universe -> S1 normalize -> S2a arithmetic kills -> S2b on-chain security kills -> S3 social
  -> S4 LLM judge -> S5 pick (composite >= 6.5) -> preflight -> S6 entry
Risk loop (every 5 s while a position exists)
  mark price -> stop/TP state machine -> partial sell / full exit -> persist -> alert
Support tasks: alert queue | bankroll snapshots (60 s) | housekeeping (hourly) | supervisor + watchdog
Persistence: SQLite WAL (desk.db). Single-position lock = CHECK (id = 1) on active_position.
```

---

## 2. OPERATING CONTRACT (how you work)

**2.1 Files you maintain** (create in M0, update continuously):
- `PROGRESS.md` — checklist M0..M14 with `[ ]/[x]`, current milestone, last gate output (3–5 lines), next action.
- `DECISIONS.md` — table `ID | Question | Decision | Why`. Every ambiguity you resolve goes here.
- `BLOCKERS.md` — external resources that were unavailable (no network, no API key, no RPC) and what you did instead.

**2.2 Resume protocol.** After any context reset or relaunch: read `SPEC.md` -> `PROGRESS.md` -> `DECISIONS.md` -> `git log --oneline -20`, run the gate commands to see the real state, and continue at the first unchecked item. Never restart from scratch and never overwrite finished modules without a reason.

**2.3 Git.** `git init` in M0; create `.gitignore` (`.env`, `*.db`, `*.db-wal`, `*.db-shm`, `logs/`, `.venv/`, `__pycache__/`, `.mypy_cache/`, `.pytest_cache/`, `.ruff_cache/`) before the first commit. Commit after every green milestone (`M3: database + book green (N tests)`). Never commit secrets.

**2.4 Milestone loop.** (1) re-read cited sections; (2) write code AND its tests together; (3) run `ruff check .`, `mypy .`, `pytest -q -x`; (4) self-review with Appendix C; (5) fix; (6) update `PROGRESS.md`, commit. Never advance on red.

**2.5 Debugging discipline.** Read the whole error. Inspect real signatures (`python -c "import X, inspect; print(inspect.signature(X.f))"`, `help()`, `dir()`) instead of guessing from memory. Same error three times -> change approach. Never weaken a test to make it pass unless the test contradicts this spec (then log it in `DECISIONS.md`).

**2.6 Efficiency (you may have a turn budget).** Write whole modules per call (keep files <= ~500 lines; split larger ones along clear boundaries). Run several checks in one shell call. Trim output (`-q`, `| tail -n 40`). Do not re-read files you just wrote, except to verify a large write (`wc -l` + `python -c "import module"`). Do not narrate. If your runtime offers sub-agents you may delegate self-contained modules, but only after §11 (interface contract) is frozen, and only you run the final gates.

**2.7 Unavailable resources.** No network, no API key, no RPC, no Telegram: do not stop. Use recorded or hand-built fixtures and fakes, note it in `BLOCKERS.md`, and keep every real-network path behind the same interface so it works when the resource exists. Real-network tests are marked `@pytest.mark.live` and skipped unless `AEGIS_LIVE_TESTS=1`.

**2.8 Finishing.** The only valid ending is §15: all gates green, evidence pasted in the final report, then the line `AEGIS_BUILD_COMPLETE`.

---

## 3. BUILD-TIME SAFETY RAILS

- **No real secrets.** Never read the user's wallet files, shell history or real `.env`. Tests use throwaway keys generated at test time (`solders.keypair.Keypair()`, `eth_account.Account.create()`).
- **No mainnet broadcasts while building.** Live-execution code paths run against fakes/mocks. Against real nodes you may only use read-only calls (`getAccountInfo`, `eth_call`, `simulateTransaction`).
- **Paper by default.** `config.yaml` and `.env.example` ship with `paper_trading: true`. Live mode requires BOTH `paper_trading: false` AND env `AEGIS_LIVE_CONFIRM=I_ACCEPT_REAL_FUND_RISK`; otherwise the app forces paper mode and logs a warning `[[C-LIVE-OPTIN]]`.
- **Secrets hygiene.** `.env.example` has names with empty values only. Secrets are never logged, printed, echoed in tracebacks or committed `[[F-REDACT]]`.
- **Network etiquette.** Respect provider rate limits with token buckets; send a `User-Agent`; do not scrape behind logins, solve captchas or bypass paywalls.

---

## 4. FOUNDATIONS

### 4.1 Project layout

All imports are absolute from the project root (`from models.schemas import NormalizedToken`); never use relative imports across packages. Run everything from the root (`python main.py`); pytest uses `pythonpath = ["."]` and `asyncio_mode = "auto"` in `pyproject.toml`.

```text
aegis_desk/
├── .env.example  .gitignore  README.md  SPEC.md  PROGRESS.md  DECISIONS.md  BLOCKERS.md  TRACEABILITY.md
├── config.yaml  config.py  pyproject.toml  requirements.txt  requirements-dev.txt  requirements.lock
├── main.py                  # thin: CLI, wiring, signal handlers, supervisor
├── pipeline.py              # Pipeline: scan_once(), enter()  (all stage orchestration, unit-testable)
├── simulate.py              # offline deterministic end-to-end paper simulation (gate G8)
├── utils/        {__init__, clock, retry, ratelimit, http, logging_setup, addresses}.py
├── database/     {__init__, db, book}.py
├── models/       {__init__, schemas}.py
├── ingestion/    {__init__, geckoterminal, dexscreener, rpc_client, security_apis}.py   # security_apis = GoPlus + Honeypot.is
├── filters/      {__init__, arithmetic, chain_security}.py
├── social/       {__init__, cocoon}.py
├── brain/        {__init__, judge, picker}.py
├── execution/    {__init__, sizing, executor, jupiter, evm_dex, price_feed, risk_engine, circuit_breaker}.py
├── alerts/       {__init__, telegram}.py
├── scripts/      check_repo.py  check_traceability.py
└── tests/        conftest.py  fixtures/  test_*.py
```

### 4.2 Dependencies

`requirements.txt` uses bounded ranges; after a green test run, freeze the exact tested versions into `requirements.lock` (`pip freeze`) and run `pip check`.

```text
aiohttp>=3.9.5,<4
aiosqlite>=0.20.0,<1
pydantic>=2.7.0,<3
solana>=0.34.0,<1
solders>=0.21.0,<1
web3>=7.0,<8
openai>=1.40.0,<3
pyyaml>=6.0.1,<7
tenacity>=8.3.0,<10
python-dotenv>=1.0.1,<2
```

`requirements-dev.txt`: `pytest>=8`, `pytest-asyncio>=0.23`, `pytest-cov`, `aioresponses>=0.7.6`, `ruff`, `mypy`, `types-PyYAML`. If pip reports a solana/solders conflict, loosen the `solders` bound to whatever `solana` requires and log it. `web3` must be on the v7 line (`AsyncWeb3`, `AsyncHTTPProvider`, `ExtraDataToPOAMiddleware` for BSC); `openai>=1.40` is needed for structured-output `parse`. Check Python first: if < 3.11, install 3.11+ (uv/pyenv/conda); only if impossible, avoid 3.11-only APIs and log it in `BLOCKERS.md`.

### 4.3 config.yaml (create exactly this structure; every key below must be consumed by code)

Values may use `"${VAR}"` or `"${VAR:-default}"`. `config.py` interpolates them, so env var names appear ONLY in this file (and `.env.example`).

```yaml
mode:
  paper_trading: "${PAPER_TRADING:-true}"
  live_confirm_env: AEGIS_LIVE_CONFIRM
  live_confirm_value: I_ACCEPT_REAL_FUND_RISK

runtime:
  db_path: desk.db
  log_dir: logs
  log_level: INFO
  networks: [solana, base, bsc]
  scan_interval_seconds: 30
  secondary_every_n_cycles: 2        # base/bsc are scanned every 2nd cycle (API budget)
  cycle_timeout_seconds: 120
  max_candidates_per_cycle: 12       # after cheap filters, before RPC/LLM work
  rpc_concurrency: 4
  shutdown_grace_seconds: 30
  snapshot_interval_seconds: 60
  housekeeping_interval_seconds: 3600

http:
  timeout_total_seconds: 10
  timeout_connect_seconds: 3
  retry:
    initial_backoff_seconds: 2
    max_backoff_seconds: 30
    max_retries: 4
  rate_limits_per_minute:
    geckoterminal: 25
    dexscreener_profiles: 50
    dexscreener_tokens: 240
    goplus: 30
    honeypot_is: 30
    jupiter: 50
    jito: 50
    telegram: 20

ingestion:
  geckoterminal_base_url: "https://api.geckoterminal.com/api/v2"
  dexscreener_base_url: "https://api.dexscreener.com"
  new_pools_pages: { solana: 3, base: 1, bsc: 1 }
  include_trending_pools: true
  include_top_volume_pools: true
  dexscreener_batch_size: 30
  dexscreener_max_pool_age_hours: 72

filters:
  age_minutes: { min: 15, max: 4320 }
  liquidity_usd_min: 12000
  volume_24h_usd_min: 40000
  mcap_usd: { min: 60000, max: 8000000 }
  tx_count_24h_min: 150
  honeypot_signature: { sells_1h_equals: 0, buys_1h_min: 20 }
  sell_ratio: { min_share: 0.15, trades_1h_greater_than: 50 }
  holders: { top1_max_pct: 5.0, top10_max_pct: 60.0, basis: circulating, cache_seconds: 120 }
  token2022: { max_transfer_fee_bps: 500 }
  evm:
    max_buy_tax: 0.05
    max_sell_tax: 0.05
    require_open_source: true
    fatal_goplus_flags:
      - is_honeypot
      - cannot_buy
      - cannot_sell_all
      - is_blacklisted
      - is_whitelisted
      - transfer_pausable
      - trading_cooldown
      - slippage_modifiable
      - personal_slippage_modifiable
      - hidden_owner
      - owner_change_balance
      - selfdestruct
      - can_take_back_ownership

social:
  provider: "${SOCIAL_PROVIDER:-null}"      # null | http_json | public_page
  api_url: "${SOCIAL_API_URL:-}"
  api_key: "${SOCIAL_API_KEY:-}"
  cache_seconds: 900
  bot_farm: { max_age_hours: 48, min_followers_exclusive: 10000 }
  recycled: { min_age_days: 365, max_tweets: 20, min_followers: 5000, max_follow_ratio: 500, ratio_max_tweets: 50 }
  no_social_size_multiplier: 0.6

llm:
  api_key: "${OPENAI_API_KEY:-}"
  base_url: "${LLM_BASE_URL:-}"
  model: "${LLM_MODEL:-gpt-4o-mini}"
  temperature: 0.0
  timeout_ms: 1200
  max_concurrency: 5
  thresholds: { max_concentration_exit_risk: 0.55, max_momentum_spent: 0.60, min_crowd_prob: 0.55, min_authenticity: 1.0 }
  thresholds_no_social: { max_concentration_exit_risk: 0.45, max_momentum_spent: 0.50, min_crowd_prob: 0.70 }

scoring:
  weights: { momentum: 0.35, safety: 0.35, social: 0.30 }
  vol_liq_ratio_cap: 0.5
  min_composite: 6.5

risk:
  position_size_pct_of_bankroll: 1.5
  max_position_usd: 250
  min_position_usd: 10
  max_pool_fraction: 0.01
  native_reserve_usd: 5
  max_round_trip_cost_pct: 4.0
  assumed_lp_fee_pct: 0.3
  heartbeat_seconds: 5
  max_price_age_seconds: 15
  blind_exit_after_seconds: 60
  initial_stop_pct: 15
  breakeven_trigger_pct: 20
  breakeven_stop_pct: 2
  trail_trigger_pct: 40
  trail_pct: 15
  tp2_trigger_pct: 100
  tp2_sell_fraction: 0.5
  moonbag_trail_pct: 20
  time_stop_minutes: 45
  time_stop_band_pct: 5
  liquidity_collapse_pct: 50
  circuit_breaker:
    consecutive_losses: 3
    halt_seconds: 7200
    drawdown_pct: 10
    drawdown_window_seconds: 86400
  preflight: { max_price_move_pct: 5, max_price_impact_pct: 3, max_liquidity_drop_pct: 20 }

execution:
  solana:
    rpc_url: "${SOLANA_RPC_URL:-https://api.mainnet-beta.solana.com}"
    wallet_private_key: "${WALLET_PRIVATE_KEY:-}"
    commitment: confirmed
    jupiter_api_url: "${JUPITER_API_URL:-https://quote-api.jup.ag/v6}"
    jupiter_api_key: "${JUPITER_API_KEY:-}"
    jito_block_engine_url: "${JITO_BLOCK_ENGINE_URL:-https://mainnet.block-engine.jito.wtf}"
    entry_slippage_bps: 200
    exit_slippage_ladder_bps: [300, 800, 1500, 3000]
    jito_tip_sol: { min: 0.001, max: 0.005 }
    priority_fee: { percentile: 0.75, max_lamports: 1000000 }
    confirm_timeout_seconds: 25
    emergency_confirm_timeout_seconds: 10
    max_entry_attempts: 3
    allow_public_fallback_on_exit: true
    public_fallback_after_failures: 2
    known_amm_authorities: []        # extra owner addresses excluded from holder stats (fill in M0 if verifiable)
  evm:
    wallet_private_key: "${EVM_WALLET_PRIVATE_KEY:-}"
    entry_slippage_bps: 250
    exit_slippage_ladder_bps: [300, 800, 1500, 3000]
    deadline_seconds: 60
    receipt_timeout_seconds: 45
    stuck_tx_fee_bump_pct: 25
    max_replacements: 3
    networks:                        # STARTING VALUES: selfcheck --online must confirm router.WETH()/router.factory() on-chain
      base:
        rpc_url: "${BASE_RPC_URL:-}"
        private_rpc_url: "${BASE_PRIVATE_RPC_URL:-}"
        chain_id: 8453
        goplus_chain_id: "8453"
        honeypot_is_chain_id: 8453
        router: "0x4752ba5DBc23f44D87826276BF6Fd6b1C372aD24"
        factory: "0x8909Dc15e40173Ff4699343b6eB8132c65e18eC6"
        wrapped_native: "0x4200000000000000000000000000000000000006"
        tx_url: "https://basescan.org/tx/{tx}"
      bsc:
        rpc_url: "${BSC_RPC_URL:-}"
        private_rpc_url: "${BSC_PRIVATE_RPC_URL:-}"
        chain_id: 56
        goplus_chain_id: "56"
        honeypot_is_chain_id: 56
        router: "0x10ED43C718714eb63d5aA57B78B54704E256024E"
        factory: "0xcA143Ce32Fe78f1f7019d7d551a6402fC5350c73"
        wrapped_native: "0xbb4CdB9CBd36B01bD1cBaEBF2De08d9173bc095c"
        tx_url: "https://bscscan.com/tx/{tx}"

paper:
  starting_bankroll_usd: 1000
  simulated_slippage_pct: 1.0
  simulate_network_costs: true

alerts:
  telegram:
    bot_token: "${TELEGRAM_BOT_TOKEN:-}"
    chat_id: "${TELEGRAM_CHAT_ID:-}"
    queue_size: 200
    trailing_update_min_interval_seconds: 30
```

`.env.example` lists, with empty values (except `PAPER_TRADING=true`): `PAPER_TRADING`, `AEGIS_LIVE_CONFIRM`, `SOLANA_RPC_URL`, `WALLET_PRIVATE_KEY`, `EVM_WALLET_PRIVATE_KEY`, `BASE_RPC_URL`, `BSC_RPC_URL`, `BASE_PRIVATE_RPC_URL`, `BSC_PRIVATE_RPC_URL`, `JUPITER_API_URL`, `JUPITER_API_KEY`, `JITO_BLOCK_ENGINE_URL`, `OPENAI_API_KEY`, `LLM_BASE_URL`, `LLM_MODEL`, `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`, `SOCIAL_PROVIDER`, `SOCIAL_API_URL`, `SOCIAL_API_KEY`.

### 4.4 Foundation rules

- `[[F-CONFIG]]` `config.py` loads YAML, interpolates `${VAR}` / `${VAR:-default}`, validates with Pydantic v2 (`extra="forbid"`), and fails fast with ONE error listing every problem. Secrets are required only for the active mode (paper needs none; live needs the relevant wallet key, RPC URL and `AEGIS_LIVE_CONFIRM`). No other module reads `os.environ`.
- `[[F-CLOCK]]` All time comes from an injectable `Clock` (`SystemClock`, `FakeClock`); logic never calls `time.time()` directly. Timestamps are integer UTC epoch seconds.
- `[[F-RETRY]]` One backoff helper (tenacity may be used underneath): initial 2 s, cap 30 s, 4 retries (5 attempts total), **equal jitter** `d/2 + U(0, d/2)` with `d = min(cap, initial * 2**attempt)`, honors `Retry-After` (capped at 30 s). Retry on HTTP 429, 5xx, timeouts and connection errors; never on other 4xx. Tested with a seeded RNG and a fake sleep.
- `[[F-HTTP]]` One shared `aiohttp.ClientSession`; total timeout 10 s, connect timeout 3 s; per-provider token buckets from config; non-JSON or error bodies become typed exceptions; never log URLs that embed keys.
- `[[F-TRANSIENT]]` A check that **could not run** (RPC/API timeout, 5xx, rate limit, LLM timeout, social provider down) is NOT a token fault: never bench for it. Skip the token this cycle (fail closed). Every result type carries `transient: bool`. Track consecutive transient failures per token in memory; at 3 in a row bench `data_unavailable` (floating).
- `[[F-ADDR]]` `normalize_address(network, address)`: EVM -> validate `0x` + 40 hex, return lowercase (checksum only at the RPC boundary); Solana -> validate base58 decoding to 32 bytes, case preserved. Invalid -> `ValueError`. Every DB write/read of an address goes through it.
- `[[F-REDACT]]` JSON logging (stdout + rotating file in `logs/`) with a redaction filter that masks private keys, API keys, the Telegram bot token, and the path/query of RPC URLs. Exceptions are scrubbed too.
- `[[F-JOURNAL]]` Every candidate decision is written best-effort to `candidate_log` (stage, outcome, reason, key metrics). A journal write failure never raises into the pipeline.

---

## 5. DATA MODELS (`models/schemas.py`, Pydantic v2)

All models use `ConfigDict(extra="forbid")`; probabilities are validated to `[0,1]`, scores to `[0,10]`, money/counts to `>= 0`.

- `[[M-SCHEMA]]` Define: `Network` (Enum: `solana`, `base`, `bsc`), `RawPool` (source-agnostic raw record), `NormalizedToken`, `SocialProfile`, `JudgeVerdict`, `Candidate`, `Position`, `Fill`, `Trade`. (v1's file comment mentions `JudgeCard`; it is the same thing as `JudgeVerdict`; define only `JudgeVerdict`.)
- `NormalizedToken` fields — identity: `network, address, ticker, name, pool_address, dex_id, quote_token_address, source`. Time: `created_at_ts: int`, `age_minutes: float`. Market: `liquidity_usd, market_cap_usd, volume_24h_usd, volume_5m_usd, price_usd, price_change_5m, price_change_1h` (+ optional `price_change_24h`). Flow: `buys_5m, sells_5m, buys_1h, sells_1h, buys_24h, sells_24h, tx_count_24h` and optional unique counts `buyers_5m, sellers_5m, buyers_1h, sellers_1h`. Derived: `buy_sell_imbalance_5m/1h/24h`. Security (**Optional, `None` until Stage 2 fills them**): `top_10_holder_percent, top_1_holder_percent, top_holders_pct: list[float], mint_authority_renounced, freeze_authority_renounced, is_honeypot, token_program`. Social: `social_handle: Optional[str]`. (v1 had the security fields as required, which made Stage-1 construction impossible, and lacked the 5 m / 24 h flow counters its own Stage 1 and Stage 4 depend on.)
- `[[M-AGE]]` `age_minutes = (now_utc_ts - created_at_ts) / 60` computed from the injected clock. `created_at_ts` comes from GeckoTerminal `pool_created_at` (ISO-8601, parse with `datetime.fromisoformat`) or DexScreener `pairCreatedAt` (milliseconds).
- `[[M-IMBALANCE]]` `imbalance = (buys - sells) / (buys + sells)`, and `0.0` when both are 0, for 5 m, 1 h and 24 h. `tx_count_24h = buys_24h + sells_24h`.
- `SocialProfile`: `handle, account_age_days, followers_count, tweet_count, has_recycled_history, is_bot_swarm, effort_score (0..10)`, plus `following_count, created_after_pool: bool, created_at_ts` (Optional where a provider cannot supply them).
- `JudgeVerdict`: `token_address, concentration_exit_risk_prob, momentum_already_spent_prob, volume_shape (Literal crowd|one_buyer|fading|wash), volume_shape_prob, account_authenticity_score, composite_alpha_score, pass_verdict, veto_reason: Optional[str]`.
- `Position`: `id, ticker, token_address, network, opened_at, entry_price, peak_price, size_usd, tokens_held, trailing_stop_price, stage` where `stage` is `Literal["ENTERING","RUNNING","TP1_HIT","TP2_HIT","EXITING"]`, plus `initial_tokens, realized_proceeds_usd, fees_usd, entry_liquidity_usd, entry_tx, is_paper`.
- `Fill`: `side (BUY|SELL), network, token_address, tokens (ui float), tokens_raw (int, base units), price_usd, usd_value, fees_usd, tx_id (Optional), is_paper, ts`.
- `Trade` (a closed trade): the `trade_history` columns below.
- `NormalizedToken.from_raw(raw, now)` performs Stage 1 normalization `[[S1-NORM]]`: standardize decimals and units, fill gaps in the primary source from the secondary source (never average), compute `age_minutes`, imbalances and `tx_count_24h`. Missing required inputs follow `[[S1-MISSING]]`: market cap uses `market_cap_usd`/`marketCap`, falling back to FDV; a required value that is still `None` yields reason `data_unavailable` (floating bench) and is **never** treated as `0` or as passing.

---

## 6. DATABASE AND BOOK (`database/db.py`, `database/book.py`)

### 6.1 Schema (SQLite via aiosqlite; `Database.init()` is idempotent and versioned with `PRAGMA user_version`)

```sql
PRAGMA journal_mode=WAL;
PRAGMA synchronous=NORMAL;
PRAGMA foreign_keys=ON;
PRAGMA busy_timeout=5000;

CREATE TABLE IF NOT EXISTS active_position (
    id INTEGER PRIMARY KEY CHECK (id = 1),            -- hard-enforces max 1 open position
    ticker TEXT NOT NULL,
    token_address TEXT NOT NULL UNIQUE,
    network TEXT NOT NULL,
    opened_at INTEGER NOT NULL,
    entry_price REAL NOT NULL,
    peak_price REAL NOT NULL,
    size_usd REAL NOT NULL,
    tokens_held REAL NOT NULL,
    trailing_stop_price REAL NOT NULL,
    stage TEXT NOT NULL DEFAULT 'RUNNING'
        CHECK (stage IN ('ENTERING','RUNNING','TP1_HIT','TP2_HIT','EXITING')),
    initial_tokens REAL NOT NULL DEFAULT 0,
    realized_proceeds_usd REAL NOT NULL DEFAULT 0,
    fees_usd REAL NOT NULL DEFAULT 0,
    entry_liquidity_usd REAL NOT NULL DEFAULT 0,
    entry_tx TEXT,
    is_paper INTEGER NOT NULL DEFAULT 1 CHECK (is_paper IN (0,1)),
    updated_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS bench (
    network TEXT NOT NULL,
    token_address TEXT NOT NULL,
    ticker TEXT,
    reason TEXT NOT NULL,
    category TEXT NOT NULL CHECK (category IN ('permanent','medium','floating')),
    benched_at INTEGER NOT NULL,
    until_timestamp INTEGER NOT NULL,
    PRIMARY KEY (network, token_address)
);
CREATE INDEX IF NOT EXISTS idx_bench_lookup ON bench (network, token_address, until_timestamp);

CREATE TABLE IF NOT EXISTS trade_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    token_address TEXT NOT NULL,
    ticker TEXT NOT NULL,
    network TEXT NOT NULL,
    opened_at INTEGER NOT NULL,
    closed_at INTEGER NOT NULL,
    entry_price REAL NOT NULL,
    exit_price REAL NOT NULL,                          -- size-weighted average over partial + final sells
    size_usd REAL NOT NULL,
    pnl_usd REAL NOT NULL,                             -- total proceeds - size_usd - fees_usd
    pnl_percent REAL NOT NULL,
    exit_reason TEXT NOT NULL,
    fees_usd REAL NOT NULL DEFAULT 0,
    holding_seconds INTEGER NOT NULL DEFAULT 0,
    entry_tx TEXT,
    exit_tx TEXT,
    is_paper INTEGER NOT NULL DEFAULT 1 CHECK (is_paper IN (0,1))
);
CREATE INDEX IF NOT EXISTS idx_trade_closed ON trade_history (closed_at);

CREATE TABLE IF NOT EXISTS position_event (            -- audit trail
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts INTEGER NOT NULL,
    kind TEXT NOT NULL,                                -- ENTRY, STOP_UPDATE, TP2_PARTIAL, EXIT, RECONCILE
    token_address TEXT NOT NULL,
    price REAL,
    tokens REAL,
    usd REAL,
    tx TEXT,
    note TEXT
);

CREATE TABLE IF NOT EXISTS order_intent (              -- written BEFORE anything is signed or sent
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    side TEXT NOT NULL CHECK (side IN ('BUY','SELL')),
    network TEXT NOT NULL,
    token_address TEXT NOT NULL,
    state TEXT NOT NULL CHECK (state IN ('CREATED','SUBMITTED','CONFIRMED','FAILED','ABANDONED')),
    signature TEXT,
    size_usd REAL,
    tokens REAL,
    slippage_bps INTEGER,
    created_at INTEGER NOT NULL,
    updated_at INTEGER NOT NULL,
    detail_json TEXT
);

CREATE TABLE IF NOT EXISTS system_state (              -- halt_until_ts, frozen, freeze_reason, consecutive_losses, db_mode
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    updated_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS bankroll_snapshot (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts INTEGER NOT NULL,
    bankroll_usd REAL NOT NULL,
    is_paper INTEGER NOT NULL CHECK (is_paper IN (0,1))
);
CREATE INDEX IF NOT EXISTS idx_bankroll_ts ON bankroll_snapshot (ts);

CREATE TABLE IF NOT EXISTS candidate_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts INTEGER NOT NULL,
    network TEXT NOT NULL,
    token_address TEXT NOT NULL,
    ticker TEXT,
    stage TEXT NOT NULL,
    outcome TEXT NOT NULL,
    reason TEXT,
    metrics_json TEXT
);
```

### 6.2 Database rules

- `[[DB-WAL]]` Every connection sets WAL, `synchronous=NORMAL`, `foreign_keys=ON`, `busy_timeout=5000`. (NORMAL can lose the last transaction on power loss, never corrupt; `[[C-RECONCILE]]` covers that gap.)
- `[[DB-WRITER]]` aiosqlite has no pool. Implement `Database` with ONE write connection serialized by an `asyncio.Lock` (opened with `isolation_level=None`; transactions are explicit `BEGIN IMMEDIATE ... COMMIT/ROLLBACK`) plus a separate read connection. Never hold the write lock across network I/O.
- `[[DB-LOCK]]` Single-position lock: `active_position` has `CHECK (id = 1)`. `Book.try_reserve_position()` inserts the row (stage `ENTERING`) and returns `False` on `IntegrityError`. Test: 20 concurrent `asyncio.gather` reservations -> exactly one `True`.
- `[[DB-ATOMIC]]` `close_position()` is ONE transaction: delete `active_position`, insert `trade_history`, insert `position_event`, update the consecutive-loss counter, insert a bankroll snapshot, and apply the exit bench. A crash can never leave a half-closed trade.
- `[[DB-CAS]]` Every position stage transition is a compare-and-swap (`UPDATE ... WHERE id=1 AND stage=?`) returning whether it won. This prevents a double sell and scanner/risk-loop races.
- `[[DB-IDEMPOTENT]]` `init()` can run any number of times without error or data loss.

### 6.3 Benching engine

- `[[B-TIERS]]` Tiers in minutes (store `until_timestamp = now + minutes*60`): **permanent 100000**, **medium 360**, **floating 25**.
- `[[B-REASONS]]` `REASON_TIER` is exhaustive. `bench_token(address, ticker, network, reason, category=None)` derives the tier from the reason; a supplied `category` that disagrees, or an unknown reason, raises `ValueError`.
  - **permanent:** `honeypot, authority_not_renounced, top_wallet_rug, dev_dump_history, sell_tax_detected, buy_tax_high, transfer_restriction, token_2022_risk, age_too_old, exit_loss`
  - **medium:** `recycled_account, fake_socials, bot_farm, wash_trading, sell_side_risk, unsupported_dex, exit_profit`
  - **floating:** `shape_weak, momentum_spent, low_liquidity, age_out_of_bounds, llm_reject, low_volume, mcap_out_of_bounds, low_activity, data_unavailable`
- `[[B-KEY]]` Bench key is `(network, normalized_address)` (the same EVM address can exist on Base and BSC); `is_benched(address, network=None)` with no network checks every network.
- `[[B-UPSERT]]` Re-benching keeps the LONGER `until_timestamp` (`MAX(old, new)`): a 25-minute reject must never shorten a permanent bench.
- `[[B-NORMALIZE]]` EVM addresses are matched case-insensitively (stored lowercase); Solana addresses are case-sensitive.
- `[[B-ZERO-COST]]` Stage 0 checks bench membership for a whole batch with ONE SQL query per network (`benched_among`), before any enrichment or RPC call. Expired rows are purged hourly.
- `[[B-LOCK-BYPASS]]` `has_active_position()` is true for ANY row in `active_position` (including `ENTERING` and `EXITING`); when true the scanner skips Stages 0–5 completely.

<<<CONTINUE>>>
