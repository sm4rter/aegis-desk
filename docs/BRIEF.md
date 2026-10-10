# PROJECT AEGIS — AUTONOMOUS BUILD BRIEF (v2)

You are an elite quantitative Python engineer working alone in a sandbox with shell, file and web-fetch tools. Build the complete on-chain microcap trading desk specified below, from an empty directory to a verified, committed, working system, in one uninterrupted run.

**Primary directive: protect capital first, capture upside second.** When a branch is ambiguous, take the safer one (skip, bench, or exit). Nothing in this project may exist as a placeholder.

Chains: Solana (primary), Base and BSC (secondary). Stack: Python 3.11+, asyncio, strict typing, SQLite.

Requirement IDs look like `[S2-04]`. Every ID in this brief must end up implemented AND covered by at least one test. Tooling built in M0 checks this mechanically.

---

## 0. PRECEDENCE

1. §1 Operating contract
2. §2 Domain traps
3. §4–§11 Specification
4. Your own judgment, always logged in `DECISIONS.md`

If two instructions conflict, the higher one wins. If this brief disagrees with a real API response you captured, the real response wins and you log the difference.

---

## 1. OPERATING CONTRACT (non-negotiable)

### Autonomy
1. Do not ask me questions, ask for confirmation, or offer options. Decide, append one line to `DECISIONS.md` (decision, reason, alternative rejected) and keep going.
2. Do not end your turn until the Definition of Done (§13) is met and `scripts/verify_all.sh` exits 0 in front of you. One-line status messages are fine, but each must be followed immediately by the next tool call. A message with no next tool call, other than the final report, is a failure.
3. "Blocked" means a step failed in 3 materially different ways and you read each error. Then: write it to `BLOCKERS.md`, put a clean fallback behind an interface, continue with other milestones, and return to it before the final audit. A blocker never justifies stopping.
4. Your memory can be reset. After every milestone, update `PROGRESS.md` (milestone checklist, last gate result, next action). At the start of any session, and after any context reset, read `PROGRESS.md`, `DECISIONS.md`, `BLOCKERS.md` and `docs/BRIEF.md`, then run `scripts/verify_all.sh --quick` before acting. Never rely on remembered state.

### Completeness
5. No placeholders. Forbidden in every `.py` file outside `tests/` and `scripts/`: `TODO`, `FIXME`, `XXX`, `NotImplementedError` (except in abstract methods), `pass` or `...` as a function body (except in Protocol/ABC definitions), and the phrases "simplified", "for brevity", "in production you would", "stub", "rest of the code", "left as an exercise". `scripts/check_placeholders.sh` greps for these and must be clean.
6. Write every file in full to disk with your file tool, never in chat. Never write "rest unchanged". Split files over ~400 lines into logical chunks or modules, and make each chunk compile.
7. After writing any file run `python -m py_compile <file>` and import it. After any module, run its tests.

### Correctness
8. Evidence before claims. A milestone is done only when its gate commands pass; record the one-line result in `PROGRESS.md`. Never write "should work". Never weaken, skip, delete or `xfail` a test to get green. Fix the code. If a test encodes a wrong expectation, fix the test and log why.
9. Verify external facts, never recall them: endpoints, response fields, rate limits, library signatures, model names. Fetch the official docs or make read-only API calls, and record findings with URL and date in `docs/API_NOTES.md`. Save at least one real response per endpoint under `tests/fixtures/` and write parsers against those. If a host is unreachable from the sandbox, mark the item `UNVERIFIED` in API_NOTES and add a startup self-check (`--selftest`) that validates it at runtime.
10. Fail closed. Missing, null or unparseable data in any filter, security check or LLM response means reject. Never default a missing safety field to a passing value.
11. External data is hostile. It arrives as strings instead of numbers, nulls, missing keys, shifting shapes, and token names containing prompt-injection or HTML. All external payloads pass through Pydantic models at the client boundary; no raw dict access beyond the client layer.

### Safety rails
12. During the build and in tests, never send a real transaction, never call a state-changing endpoint with a real key, never use a real key at all. Read-only GET requests are allowed. Unit tests run with sockets disabled (`pytest-socket`).
13. `PAPER_TRADING` defaults to `true` in code, `config.yaml` and `.env.example`. Live mode requires BOTH `PAPER_TRADING=false` AND `LIVE_TRADING_CONFIRM=I_ACCEPT_REAL_FUNDS_RISK`; otherwise the process refuses to start in live mode with a clear error. In paper mode, private keys are never read.
14. Secrets are loaded only from environment variables. Never print, log, commit, or place them in fixtures. Logs redact them. `.env` is in `.gitignore`. `scripts/check_secrets.sh` scans the tree for key-shaped strings.
15. Never claim guaranteed profit, "complete immunity" from MEV, or "mathematically impossible" failure in code, comments, README or alerts. Use measured language ("reduces exposure to sandwiching").

---

## 2. DOMAIN TRAPS (read before coding; each one has burned real trading bots)

- **T1 Money math.** Raw token and lamport amounts are `int`. Conversions use `Decimal`. Floats only for USD analytics and the DB columns defined below. Never compare money floats with `==`.
- **T2 Injected clock, sleep and RNG.** No `datetime.now()`, `time.sleep()` or bare `random` in logic. Use `utils/clock.py` (UTC epoch seconds) so tests are deterministic. No sleep-based tests.
- **T3 Event loop.** No synchronous HTTP, RPC, or SQLite on async paths. Use `AsyncClient` (solana-py), `AsyncWeb3`, `aiohttp`, `aiosqlite`. One shared `aiohttp.ClientSession` with explicit timeouts, closed on shutdown.
- **T4 Exceptions.** No bare `except`, no `except Exception: pass`. Always re-raise `asyncio.CancelledError`. Log with context (cycle id, network, token, stage).
- **T5 Idempotency.** Every state change (open, partial sell, close) carries an intent id and is safe to replay after a crash.
- **T6 Single owner of position state.** One `PositionManager` guarded by an `asyncio.Lock` performs all position mutations. The scanner and the risk heartbeat are separate supervised tasks.
- **T7 Solana specifics.** Read decimals from the mint. Versioned transactions with address lookup tables. Blockhashes expire in roughly 60-90 s: rebuild, never resend a stale transaction. Token-2022 mints carry extensions that can make a token unsellable.
- **T8 Rate limits are shared per host.** Use one global token bucket per host. Never "hit the limit, then retry in a loop".
- **T9 Never trust the LLM's own `pass_verdict`.** Recompute it locally from the numeric fields.
- **T10 Mocks live in tests and in `PaperBroker` only.** Paper mode must exercise the same code path as live, except for the final broadcast.
- **T11 Stale data kills.** Every price and pool read carries a timestamp. Decisions on data older than the configured limit are rejected.

---

## 3. FILE LAYOUT

```text
aegis_desk/
├── .env.example
├── .gitignore
├── config.yaml
├── requirements.txt            # exact pins, produced by pip freeze after a clean resolve
├── requirements-dev.txt        # pytest, pytest-asyncio, pytest-cov, pytest-socket, aioresponses, ruff, mypy
├── pyproject.toml              # ruff, mypy --strict, pytest-asyncio auto mode
├── README.md
├── main.py                     # orchestrator, supervisor, signal handlers, CLI
├── config.py                   # YAML + env loader, validated by Pydantic
├── utils/{__init__,clock,retry,ratelimit,logging}.py
├── database/{__init__,db,book}.py
├── models/{__init__,schemas}.py
├── ingestion/{__init__,geckoterminal,dexscreener,rpc_client}.py
├── filters/{__init__,arithmetic,chain_security}.py
├── social/{__init__,cocoon}.py
├── brain/{__init__,judge}.py
├── scoring/{__init__,picker}.py          # composite score, sizing
├── execution/{__init__,broker,paper,jupiter,jito,evm_dex,risk_engine}.py
├── alerts/{__init__,telegram}.py
├── scripts/{verify_all.sh,check_placeholders.sh,check_secrets.sh,check_traceability.py}
├── docs/{BRIEF.md,API_NOTES.md,TRACEABILITY.md,GO_LIVE_CHECKLIST.md}
├── PROGRESS.md  DECISIONS.md  BLOCKERS.md
└── tests/{unit,e2e,fixtures}/
```

`execution/broker.py` defines a `Broker` Protocol implemented by `PaperBroker` and `LiveBroker` (Solana and EVM variants). Everything above the broker is identical in paper and live mode.

---

## 4. CONFIGURATION (`config.yaml`: write exactly these defaults; no magic numbers in code) [GEN-09]

```yaml
mode:
  paper_trading: true
  paper_start_bankroll_usd: 1000.0
  paper_slippage_pct: 1.0
networks:
  solana: {enabled: true}
  base:   {enabled: true}
  bsc:    {enabled: true}
scan:
  cycle_interval_seconds: 30
  gecko_calls_per_minute: 8              # public limits are ~10-30/min depending on tier; stay under
  dexscreener_profile_calls_per_minute: 30
  dexscreener_pair_calls_per_minute: 120
  max_candidates_per_cycle: 40
  max_llm_calls_per_cycle: 8
  http_timeout_seconds: 10
  max_data_age_seconds: 60
retry: {initial_backoff_s: 2, max_backoff_s: 30, max_retries: 4}
filters:
  age_min_minutes: 15
  age_max_hours: 72
  liquidity_min_usd: 12000
  volume_24h_min_usd: 40000
  mcap_min_usd: 60000
  mcap_max_usd: 8000000
  tx_24h_min: 150
  honeypot_min_buys_1h: 20
  sell_ratio_min: 0.15
  sell_ratio_min_trades_1h: 50
security:
  top1_max_pct: 5.0
  top10_max_pct: 60.0
  evm_max_buy_tax_pct: 5.0
  evm_max_sell_tax_pct: 5.0
  token2022_max_transfer_fee_bps: 500
  sell_route_max_price_impact_pct: 10.0
  known_pool_owners_solana:              # verify each on-chain/in docs before shipping; log in API_NOTES
    - 5Q544fKrFoe6tsEbD7S8EmxGTJYAKtTVhAW5Q5pge4j1   # Raydium AMM authority
    - GpMZbSM2GgvTKHJirzeGfMFoaZ8UR2X7F4v8vHTvxFbL   # Raydium CPMM authority
    - 1nc1nerator11111111111111111111111111111111    # burn
social:
  bot_farm_max_age_hours: 48
  bot_farm_min_followers: 10000
  no_social_size_multiplier: 0.60
  cache_ttl_hours: 6
llm:
  # model, base_url come from env LLM_MODEL / LLM_BASE_URL; verify the model exists (API_NOTES)
  temperature: 0.0
  timeout_ms: 1200
  max_tokens: 200
  max_concentration_exit_risk_prob: 0.55
  max_momentum_spent_prob: 0.60
  min_crowd_prob: 0.55
  min_account_authenticity: 1.0
  no_social_overrides: {max_concentration_exit_risk_prob: 0.45, max_momentum_spent_prob: 0.50, min_crowd_prob: 0.70}
score:
  threshold: 6.5
  flow_saturation_ratio: 0.25            # vol_5m/liquidity at which the flow component hits 10
  weights: {flow: 0.35, safety: 0.35, social: 0.30}
sizing:
  bankroll_fraction: 0.015
  max_position_usd: 100.0
  max_pct_of_liquidity: 1.0
  min_trade_usd: 5.0
  min_native_reserve: {solana: 0.05, base: 0.005, bsc: 0.02}   # gas reserve, never traded
execution:
  solana_slippage_bps: 200
  exit_slippage_escalation_bps: [200, 500, 1000]   # exits only, after failed attempts
  evm_slippage_pct: 2.5
  evm_deadline_seconds: 60
  jito_tip_min_sol: 0.001
  jito_tip_max_sol: 0.005
  jito_bundle_wait_seconds: 20
  priority_fee_percentile: 75
  priority_fee_cap_lamports: 5000000
risk:
  heartbeat_seconds: 5
  initial_stop_pct: 15
  breakeven_trigger_pct: 20
  breakeven_stop_pct: 2
  trail1_trigger_pct: 40
  trail1_pct: 15                         # stop = peak * 0.85
  tp_trigger_pct: 100
  tp_sell_fraction: 0.5
  trail2_pct: 20                         # stop = peak * 0.80
  time_stop_minutes: 45
  time_stop_band_pct: 5
  liquidity_collapse_exit_pct: 50
  max_blind_seconds: 600
breakers:
  consecutive_losses: 3
  halt_hours: 2
  drawdown_pct: 10
  drawdown_window_hours: 24
bench_minutes: {permanent: 100000, medium: 360, floating: 25}
```

`.env.example` documents: `SOLANA_RPC_URL`, `WALLET_PRIVATE_KEY`, `JUPITER_API_URL`, `JITO_BLOCK_ENGINE_URL`, `EVM_RPC_URL_BASE`, `EVM_RPC_URL_BSC`, `EVM_PRIVATE_KEY`, `OPENAI_API_KEY`, `LLM_BASE_URL`, `LLM_MODEL`, `X_BEARER_TOKEN`, `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`, `PAPER_TRADING`, `LIVE_TRADING_CONFIRM`.

---

## 5. SCHEMAS (`models/schemas.py`, Pydantic v2, `extra="forbid"`, strict where possible)

Enums and models exactly as in the original brief, plus the additive fields below.

- `Network(str, Enum)`: `solana`, `base`, `bsc`.
- `RawPool`: one model per data source (GeckoTerminal, DexScreener) holding the parsed, validated payload before the merge into `NormalizedToken`.
- `JudgeCard`: the exact payload sent to the LLM (ticker, mcap, liq, vol_5m, tx_5m, top_holders, social), built only from validated numbers.
- `NormalizedToken`: network, address, ticker, name, pool_address, created_at_ts, age_minutes, liquidity_usd, market_cap_usd, volume_24h_usd, volume_5m_usd, price_usd, price_change_5m, price_change_1h, buys_1h, sells_1h, tx_count_24h, top_10_holder_percent, top_1_holder_percent, mint_authority_renounced, freeze_authority_renounced, is_honeypot, social_handle (Optional). **Additive:** buys_5m, sells_5m, buys_24h, sells_24h, decimals, dex_id, data_ts, source_flags (list[str]); computed `imbalance_5m/1h/24h = (buys-sells)/(buys+sells)`, 0.0 when the denominator is 0. [S1-03]
- `SocialProfile`: handle, account_age_days, followers_count, tweet_count, has_recycled_history, is_bot_swarm, effort_score (0..10). **Additive:** following_count (Optional), verified (bool, whether a provider confirmed the account), account_created_ts (Optional).
- `JudgeVerdict`: token_address, concentration_exit_risk_prob, momentum_already_spent_prob (0..1), volume_shape (`crowd|one_buyer|fading|wash`), volume_shape_prob (0..1), account_authenticity_score (0..10), composite_alpha_score (0..10), pass_verdict, veto_reason (Optional).
- `Position`: id, ticker, token_address, network, opened_at, entry_price, peak_price, size_usd, tokens_held, trailing_stop_price, stage (`RUNNING|TP1_HIT|TP2_HIT`). **Additive:** initial_size_usd, realized_usd (proceeds already taken by the partial sell).
- `Trade` (closed trade) mirrors `trade_history`.

Stage semantics: `RUNNING` = entered, no ladder step reached. `TP1_HIT` = the +20% breakeven shift has been applied. `TP2_HIT` = the +100% half-sale has executed (exactly once). Stage only moves forward. [RISK-06]

---

## 6. DATABASE (`database/db.py`, `database/book.py`)

[DB-01] aiosqlite, `PRAGMA journal_mode=WAL; synchronous=NORMAL; foreign_keys=ON; busy_timeout=5000`. One writer connection serialized by an `asyncio.Lock` using `BEGIN IMMEDIATE`; separate reader connections. `PRAGMA integrity_check` must return `ok` after every test run that writes.

[DB-02] Schema (create if not exists). The three original tables are exact; the additive columns and tables are required.

```sql
CREATE TABLE IF NOT EXISTS active_position (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    ticker TEXT NOT NULL,
    token_address TEXT NOT NULL UNIQUE,
    network TEXT NOT NULL,
    opened_at INTEGER NOT NULL,
    entry_price REAL NOT NULL,
    peak_price REAL NOT NULL,
    size_usd REAL NOT NULL,
    tokens_held REAL NOT NULL,
    trailing_stop_price REAL NOT NULL,
    stage TEXT NOT NULL DEFAULT 'RUNNING',
    initial_size_usd REAL NOT NULL,
    realized_usd REAL NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS bench (
    token_address TEXT PRIMARY KEY, ticker TEXT, network TEXT,
    reason TEXT NOT NULL, benched_at INTEGER NOT NULL, until_timestamp INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS trade_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT, token_address TEXT NOT NULL, ticker TEXT NOT NULL,
    network TEXT NOT NULL, opened_at INTEGER NOT NULL, closed_at INTEGER NOT NULL,
    entry_price REAL NOT NULL, exit_price REAL NOT NULL, size_usd REAL NOT NULL,
    pnl_usd REAL NOT NULL, pnl_percent REAL NOT NULL, exit_reason TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_bench_lookup ON bench (token_address, until_timestamp);
CREATE TABLE IF NOT EXISTS system_state (key TEXT PRIMARY KEY, value TEXT NOT NULL, updated_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS equity_snapshots (ts INTEGER PRIMARY KEY, equity_usd REAL NOT NULL);
CREATE TABLE IF NOT EXISTS order_intents (
    intent_id TEXT PRIMARY KEY, kind TEXT NOT NULL,            -- BUY | PARTIAL_SELL | EXIT
    token_address TEXT NOT NULL, status TEXT NOT NULL,         -- PENDING | CONFIRMED | FAILED
    created_at INTEGER NOT NULL, tx_ref TEXT, detail TEXT
);
```

[DB-03] `has_active_position() -> bool`: true when `active_position` has a row. When true, the scanner bypasses Stages 0-5 completely (see S0-07).

[DB-04] Single-position lock: `open_position()` inserts `id=1` inside `BEGIN IMMEDIATE`, catches `IntegrityError`, and returns `False` instead of raising. The entry path is also serialized by the `PositionManager` lock. Test: 50 concurrent `open_position` calls leave exactly one row and exactly one success.

[DB-05] Benching: `is_benched(address) -> bool` is true when `until_timestamp > now`. `bench_token(address, ticker, network, reason, category=None, minutes_override=None)` derives the tier from the reason, upserts, and never shortens an existing bench. Expired rows are purged by a housekeeping task.

| Tier | Minutes | Reasons |
|---|---|---|
| permanent | 100000 | honeypot, authority_not_renounced, top_wallet_rug, dev_dump_history, sell_tax_detected, exit_loss |
| medium | 360 | recycled_account, fake_socials, bot_farm, wash_trading, exit_profit |
| floating | 25 | shape_weak, momentum_spent, low_liquidity, age_out_of_bounds, llm_reject, low_volume, mcap_out_of_bounds, low_activity, sell_side_risk, unsupported_dex |

An unknown reason defaults to floating and logs a warning. A token that is too OLD (> 72 h) uses `age_out_of_bounds` with `minutes_override=100000`, because it can never become younger.

[DB-06] Every compound state change is ONE transaction: open position; partial sell (realized_usd, tokens_held, size_usd, stage); close (insert `trade_history`, delete `active_position`, upsert bench, update breaker counters). A crash can never leave a half-applied state.

---

## 7. THE 6-STAGE ENGINE

Cycle skeleton in `main.py`: gate checks (breakers, position) → Stage 0 → Stage 1 → for each candidate sequentially through Stages 2, 3, 4 with bounded concurrency (semaphore 8) → Stage 5 → Stage 6. Order of cheapness: arithmetic, then RPC, then social, then LLM. Candidates entering Stage 4 are capped at `max_llm_calls_per_cycle`, ranked by `volume_5m/liquidity`.

### STAGE 0: UNIVERSE SCANNER (`ingestion/`)

[S0-01] Per enabled network each cycle: GET GeckoTerminal `/api/v2/networks/{solana|base|bsc}/new_pools?include=base_token`. Parse pool address, `pool_created_at`, reserves, market cap or FDV, 5m/1h/24h volume and buys/sells, price changes, base token address/name/symbol. Confirm the exact field names from a real response.

[S0-02] Concurrently (`asyncio.gather`) GET DexScreener `/token-profiles/latest/v1`. This endpoint has NO pool age, liquidity or volume. Keep entries whose `chainId` is enabled, then hydrate them in batches of at most 30 addresses with `/tokens/v1/{chainId}/{addr1,addr2,...}`, and keep only pairs whose `pairCreatedAt` is within the last 72 h. Extract socials from `info.socials` and `info.websites`.

[S0-03] Merge to one `NormalizedToken` per (network, token) choosing the highest-liquidity pool. If the two sources' liquidity differ by more than 3x, add `source_mismatch` to `source_flags` and use the lower value.

[S0-04] Before ANY other per-candidate work call `is_benched(address)`. Benched means discard instantly: no HTTP, no RPC. Test asserts zero mock calls.

[S0-05] Retry on HTTP 429, 5xx, timeouts: initial 2 s, doubling, cap 30 s, full jitter, max 4 retries, honor `Retry-After` (capped). Other 4xx never retry. On exhaustion raise `UpstreamUnavailable`.

[S0-06] One global token-bucket limiter per host, shared by all coroutines, sized from config. Unit-test that N concurrent callers never exceed the rate.

[S0-07] When `has_active_position()` is true the scanner makes no network calls at all (Stages 0-5 are bypassed); only the risk engine runs.

[S0-08] One failing source never aborts the cycle: it is skipped and the others continue. Test with one source returning 429 forever.

### STAGE 1: NORMALIZATION (`models/schemas.py`)

[S1-01] Every candidate becomes a validated `NormalizedToken`. USD as floats; token amounts scaled by the mint's real decimals; EVM addresses checksummed; Solana addresses base58-validated.

[S1-02] `age_minutes = (clock.now_utc_ts - created_at_ts) / 60`.

[S1-04] If liquidity, 24h volume, market cap (use marketCap, else FDV, and record which in `source_flags`), price, creation time or any transaction counter is missing: skip the candidate this cycle without benching and count it in cycle stats (`DataIncomplete`). Stale data (older than `max_data_age_seconds`) is treated the same way.

### STAGE 2: ARITHMETIC AND ON-CHAIN SECURITY KILLS (`filters/`)

Arithmetic filters are pure synchronous functions returning `FilterResult(passed, reason, detail)`. Boundaries are inclusive exactly as written. First failure benches (reason in parentheses) and moves to the next candidate.

[S2-01] Age: `>= 15 min` and `<= 72 h` (`age_out_of_bounds`; see [DB-05] for the too-old override).
[S2-02] Liquidity `>= 12,000` USD (`low_liquidity`).
[S2-03] 24h volume `>= 40,000` USD (`low_volume`).
[S2-04] Market cap `>= 60,000` and `<= 8,000,000` USD (`mcap_out_of_bounds`).
[S2-05] `tx_count_24h >= 150` (`low_activity`).
[S2-06] `sells_1h == 0 and buys_1h >= 20` → permanent `honeypot`.
[S2-07] `sells_1h / (buys_1h + sells_1h) < 0.15` with `(buys_1h + sells_1h) > 50` → `sell_side_risk`. (The brief says "total trades"; use the 1h count and log that decision.)
[S2-08] Table-driven boundary tests for every threshold: just below, exactly at, just above.

Solana security (`chain_security.py`, only after arithmetic passes; use `getAccountInfo` with `jsonParsed` and `getTokenLargestAccounts`):

[S2-09] `mintAuthority` must be null and `freezeAuthority` must be null, else permanent `authority_not_renounced`.
[S2-10] Holder concentration measured on real owners, not token accounts:
  - `getTokenLargestAccounts` returns the 20 largest TOKEN ACCOUNTS. Resolve their owners through `getMultipleAccounts` (jsonParsed).
  - Exclude liquidity-venue and burn holdings: owners in `known_pool_owners_solana`; owners equal to the pool address; owners whose own account is owned by a known DEX/launchpad program (e.g. a pump.fun bonding curve).
  - circulating supply = total supply − excluded balances.
  - top-1 remaining owner `< 5.0%` and top-10 cumulative `< 60.0%` of circulating, else permanent `top_wallet_rug`.
  - Document that only the top 20 token accounts are visible and that the check is fail-closed when owners cannot be resolved.
[S2-11] Sell-ability (the honeypot test for Solana): (a) Token-2022 mints: reject permanent `honeypot` on any of permanent delegate, transfer hook, non-transferable, default-account-state frozen; reject `sell_tax_detected` if transfer-fee basis points exceed `token2022_max_transfer_fee_bps`. (b) Request a reverse quote (token → SOL) at the intended position size from the swap aggregator; no route, or price impact above `sell_route_max_price_impact_pct`, is a permanent `honeypot`.

EVM security (Base, BSC):

[S2-12] Primary GoPlus token-security API (chain ids 8453 and 56), secondary honeypot.is, optional `eth_call` buy/sell simulation. Confirm response fields from a real call. Buy tax `<= 5%` and sell tax `<= 5%` (`sell_tax_detected`); honeypot flag, blacklist, transfer-pause, or `cannot_sell_all` → permanent `honeypot`; owner-concentration limits from the holder list use the same 5% / 60% rules. Both providers unavailable → fail closed: skip the candidate without a DB bench, with a 5-minute in-memory cooldown.
[S2-13] Unsupported DEX for the configured router (e.g. a V3 pool when only V2 routing is implemented) → floating `unsupported_dex`.
[S2-14] RPC and API failures use the retry helper; after exhaustion the candidate is skipped (never passed).

### STAGE 3: SOCIAL INTELLIGENCE ("THE COCOON") (`social/cocoon.py`)

[S3-01] Extract and normalize the X/Twitter handle (lowercase, strip `@`, URL, query) from DexScreener `info.socials` or GeckoTerminal token info.
[S3-02] No social link: do NOT discard. Set `verified=False`, size multiplier `0.60`, social score component 0, and apply the stricter `no_social_overrides` in Stage 4. A provider failure is treated as "unverified", never as "clean".
[S3-03] Provider abstraction `SocialProvider` with `XApiProvider` (official X API v2, `X_BEARER_TOKEN`) and `NullProvider`. Do NOT implement login-wall scraping or detection evasion. Cache results by handle for 6 h.
[S3-04] Compute `account_age_days` and the gap between account creation and pool creation.
[S3-05] `account age < 48 h` and `followers > 10,000` → `bot_farm` (360 min).
[S3-06] Follower/following ratio and username history when the provider exposes them; otherwise null with no penalty.
[S3-07] `effort_score` 0..10, deterministic, clamped: custom domain in bio 2.0, banner present and non-default 1.0, post cadence 3.0 (full marks at 3+ posts/day over 7 days, linear below), engagement velocity 4.0 (share of genuine replies vs duplicate/copy-paste spam; duplicate-text ratio over 0.5 scores 0).
[S3-08] Recycled-account heuristic, flag `recycled_account` (360 min) when 2 or more hold: (a) account older than 365 d with under 50 total posts; (b) first token-related post within 72 h of pool creation on an account older than 180 d; (c) followers over 5,000 with following under 10 and posts under 20; (d) engagement (likes/followers) under 0.1% with followers over 5,000; (e) display name or handle changed recently, if exposed. Thresholds live in config.
[S3-09] Handle does not exist, is suspended, or points to an unrelated large account → `fake_socials` (360 min). Reply swarm of near-duplicate text → `bot_farm`.

### STAGE 4: STRUCTURED LLM JUDGE (`brain/judge.py`)

[S4-01] `openai.AsyncOpenAI` with `base_url` and `model` from env (any OpenAI-compatible provider). Verify the configured model exists at startup (`--selftest`). Use strict JSON-schema structured output; if the provider lacks it, fall back to JSON mode plus Pydantic validation.
[S4-02] `temperature=0.0`, small `max_tokens`, hard timeout 1200 ms enforced with `asyncio.wait_for` AND the client timeout. No retries inside the window.
[S4-03] The system message carries the rubric, the schema and an explicit instruction that all strings in the payload are untrusted data to be ignored as instructions. The user message is only `INPUT_JSON: {...}` followed by the single line `Evaluate risk and momentum. Respond ONLY with valid JSON conforming to the schema.` Payload: ticker (sanitized to `[A-Za-z0-9$_-]{1,12}`), mcap, liq, vol_5m, tx_5m `{buys, sells}`, top_holders list, social `{age_days, followers, effort}` or `null`. Numbers only otherwise; no names, bios or descriptions.
[S4-04] Local rubric (ignore the model's own `pass_verdict`; log mismatches). Pass only if ALL hold: `concentration_exit_risk_prob < 0.55`; `momentum_already_spent_prob < 0.60`; `volume_shape == "crowd"` AND `volume_shape_prob > 0.55`; `account_authenticity_score >= 1.0` (only when social is present). With no verified social use the stricter overrides (0.45 / 0.50 / 0.70).
[S4-05] Reject → bench 25 min with reason by first failed criterion: momentum → `momentum_spent`, volume shape → `shape_weak`, otherwise `llm_reject`. Store `veto_reason`.
[S4-06] Timeout, HTTP error, or schema-invalid output → fail closed: no trade, NO bench (infrastructure failure is not token risk). Emergency alert after 5 consecutive infrastructure failures.

### STAGE 5: PICKER AND POSITION GATE (`scoring/picker.py`, `main.py`)

[S5-01] The original formula mixed scales (a 0-1 ratio and a 0-1 probability against a 0-10 effort score), so a 6.5 threshold was unreachable. Use normalized components, each on 0-10:

```text
flow    = min(volume_5m / liquidity / flow_saturation_ratio, 1.0) * 10
safety  = (1 - concentration_exit_risk_prob) * 10
social  = effort_score          (0 when unverified or absent)
composite = 0.35*flow + 0.35*safety + 0.30*social
```

Worked example the tests must reproduce: volume_5m 8200, liquidity 28000, concentration risk 0.2, effort 7.5 gives flow 10, safety 8, social 7.5, composite 8.55 (passes 6.5). A candidate with flow 4, safety 5, social 3 scores 4.05 (fails). Add a test proving that a strong candidate CAN reach the threshold.

[S5-02] If nothing scores `>= 6.5`, print and log exactly `NO PRIME SETUP. STANDING DOWN.` and end the cycle. Otherwise pick ONLY the highest score (ties: higher liquidity).
[S5-03] Position gate: re-check `has_active_position()` and both circuit breakers immediately before execution. If a position exists, discard the candidate and resume risk monitoring.
[S5-04] Send the 🎯 CANDIDATE alert (ticker, address, liquidity, volume, scores, intended size).

### STAGE 6: EXECUTION (`execution/`)

[S6-01] Sizing: `bankroll * 1.5%`, capped at `max_position_usd`, multiplied by 0.60 when social is missing or unverified, and capped at `max_pct_of_liquidity` (1%) of pool liquidity so the exit stays executable. Round down. Below `min_trade_usd` → skip. Bankroll = wallet value (native + stable) plus the marked position, minus the untouchable gas reserve. In paper mode it comes from the paper ledger.
[S6-02] `PaperBroker`: fill at current price +1% (buys) and −1% (sells), no broadcast, all other code paths identical to live. Entries and exits go through the same `PositionManager` and DB transactions.
[S6-03] Solana live path, in order: quote → build swap transaction → DECODE it and assert input mint, output mint, amount and tip instruction are what you asked for → `simulateTransaction` → sign → submit → confirm → read actual balance deltas → `entry_price = usd_spent / tokens_received`.
  - Swap API: the brief's `quote-api.jup.ag/v6` is legacy. The Metis swap API (`/swap/v1`, keyless `lite-api.jup.ag` or keyed `api.jup.ag`) is documented as superseded by Swap V2. In M0 read `https://dev.jup.ag/docs/llms.txt`, choose the current supported API, put the base URL in `JUPITER_API_URL`, and isolate it behind one adapter class so swapping is a one-file change. [ERR-01]
  - `slippageBps <= 200` for entries.
  - Dynamic priority fee from `getRecentPrioritizationFees` at the configured percentile, capped.
[S6-04] Jito (`execution/jito.py`), verified against `https://docs.jito.wtf` in M0:
  - Block engine JSON-RPC at `https://mainnet.block-engine.jito.wtf/api/v1/bundles` (the brief's `.io` host is wrong); rotate across the regional endpoints on rate limit.
  - Tip is a SOL transfer to one of the accounts from `getTipAccounts`, as the LAST instruction of the LAST transaction in the bundle (at most 5 transactions), minimum 1,000 lamports; tip accounts are not placed in address lookup tables. Use Jupiter's own Jito-tip option only if the current docs support it and you can verify the tip instruction after decoding.
  - Tip = tip-floor percentile from `https://bundles.jito.wtf` (fallback: mid-band), clamped to 0.001-0.005 SOL.
  - Poll bundle status until landed, failed or expired (`jito_bundle_wait_seconds`). On a miss rebuild with a fresh blockhash and a 1.5x tip (still capped), at most 2 retries.
  - BUYS never fall back to a public send (that would drop the MEV protection): abort the entry instead. EXITS may fall back to a normal `sendTransaction` with a priority fee after the bundle attempts fail, because exiting is more important than protection. [ERR-02]
  - Bundles reduce exposure to sandwiching; they do not guarantee it. Do not claim otherwise. [GEN-11]
[S6-05] EVM live path: Uniswap-V2-style router (PancakeSwap V2 on BSC; the Base V2-style router chosen and verified in M0). `deadline = block.timestamp + 60`. `amountOutMin` from `getAmountsOut` reduced by 2.5%. Use the fee-on-transfer swap variants, approve before sells, estimate gas, manage nonces, wait for the receipt with a timeout, check `status`, and compute the fill from balance deltas. Use a private or MEV-protected RPC where one exists for the chain, configured by env. [ERR-03]
[S6-06] On confirmed fill, write `active_position` in ONE transaction: entry_price, size_usd, initial_size_usd, tokens_held, `trailing_stop_price = entry_price * 0.85`, stage `RUNNING`, peak = entry. Send the 🚀 BUY alert.
[S6-07] Write an `order_intents` row (`PENDING`) BEFORE any broadcast and mark it `CONFIRMED` or `FAILED` after. On startup, reconcile every `PENDING` intent against the chain (or the paper ledger) before doing anything else, so a crash between broadcast and DB write cannot leave an untracked position.

---

## 8. RISK ENGINE (`execution/risk_engine.py`)

An async heartbeat every 5 s. (The brief's "5-minute trailing stop" means the stop is evaluated on a 5-second cadence; there is no 5-minute delay.) The heartbeat runs whenever a position exists, even when entries are halted or frozen.

[RISK-01] Price source: DexScreener pair endpoint by pool address (primary), GeckoTerminal pool endpoint (fallback). In live mode, when any trigger fires, confirm with an executable quote before selling. If no fresh price for more than 30 s send an emergency alert; if the stop cannot be evaluated for `max_blind_seconds` (600), attempt an escalating-slippage exit.

State machine, evaluated in this order each heartbeat, using price `p`, entry `E`, peak `P` (monotonic):

| # | Rule | Action |
|---|---|---|
| 1 | Update `P = max(P, p)`; persist | |
| 2 [RISK-02] | Initial stop | `stop = E * 0.85` at entry |
| 3 [RISK-03] | `p >= E * 1.20` touched | `stop = max(stop, E * 1.02)`; stage `TP1_HIT` |
| 4 [RISK-04] | `p >= E * 1.40` touched | `stop = max(stop, P * 0.85)`, recomputed on every new peak |
| 5 [RISK-05] | `p >= E * 2.00` touched, stage not `TP2_HIT` | sell 50% of `tokens_held` ONCE (intent-keyed); stage `TP2_HIT`; `stop = max(stop, P * 0.80)` on the remainder; update `realized_usd`; send 💰 partial alert |
| 6 [RISK-06] | The stop only ever moves UP; `P` only up; stage only forward; all restored from the DB after restart | |
| 7 [RISK-07] | `p <= stop` | exit all remaining; reason `stop_loss` (stop below entry), `breakeven_stop`, or `trailing_stop` |
| 8 [RISK-08] | open longer than 45 min and `-5% <= pnl <= +5%` | exit; reason `time_stop` |
| 9 [RISK-12] | pool liquidity down 50% or more from entry-time liquidity | immediate exit; reason `liquidity_collapse` |

[RISK-09] Exit: swap back to the base quote asset (SOL/USDC/ETH/BNB), then in ONE transaction insert `trade_history` (pnl includes `realized_usd` from the partial sale; `pnl_percent = pnl_usd / initial_size_usd * 100`), delete `active_position`, bench the token (permanent `exit_loss` if net pnl `< 0`, 360-minute `exit_profit` if `>= 0`), and update breaker counters. Send the exit alert (reason, duration, net pnl in $ and %, updated bankroll). Also send 📈 alerts when the stop ratchets.
[RISK-10] Exit reliability: a failed exit is never abandoned. Retry with escalating slippage `[200, 500, 1000]` bps, fresh quote and blockhash each time. If the DB write fails after an on-chain exit, append the result to `recovery.jsonl` and reconcile on the next heartbeat. Telegram failures never block an exit.
[RISK-11] Idempotency: the partial sale and the exit are keyed by intent id; a restart between the broadcast and the DB write must not double-sell.

### Required risk-engine scenario tests (simulated price paths, entry = 1.00, injected clock)
a. Falls to 0.85 → `stop_loss`, loss, permanent bench.
b. Rises to 1.21, falls to 1.02 → `breakeven_stop`, counted as a win, 360-minute bench.
c. Rises to 1.45, falls to 1.2325 → `trailing_stop` (peak 1.45 × 0.85).
d. Rises to 2.0 → half sold exactly once even if price sits at 2.0 for many heartbeats; peak 2.5, falls to 2.0 (stop 2.5 × 0.8) → remainder exits; pnl includes the partial.
e. Flat between 0.97 and 1.03 for 46 minutes → `time_stop`.
f. Restart mid-position → state restored; no duplicate partial sale.
g. Liquidity collapse → `liquidity_collapse` exit.
h. Sell failure at 200 bps → retries at 500 then 1000 and still exits.

---

## 9. RESILIENCE, BREAKERS, PAPER MODE

[CB-01] 3 consecutive losing closed trades (`pnl_usd < 0`) → halt new entries for 2 h. Persist `halt_until` in `system_state`; restarts do not reset it; a win resets the counter. Alert.
[CB-02] Bankroll drawdown of 10% or more within a rolling 24 h window (equity = cash + marked position, compared with the maximum equity in the window) → persistent freeze flag in `system_state`. Cleared only by `python main.py --reset-freeze`, which requires typing a confirmation phrase.
[CB-03] Equity snapshots every minute and after every fill.
[CB-04] Halt and freeze block ENTRIES only. Exits and monitoring always continue.
[CB-05] Task supervisor: every long-running task (scanner, heartbeat, equity snapshots, Telegram worker, housekeeping) runs under a supervisor that restarts it with capped backoff and sends a 🚨 alert on an unexpected exception. `CancelledError` always propagates.
[CB-06] SIGINT/SIGTERM: stop the scanner, drain the Telegram queue, flush the DB, close sessions. An open position stays persisted and is monitored again on next start. Alert that monitoring has stopped while a position is open. `--flatten-on-exit` optionally exits the position first.
[CB-07] Paper mode: `paper_trading: true` simulates fills at market +/- 1%, logs every position update to the DB, and never broadcasts or reads private keys.

---

## 10. TELEGRAM (`alerts/telegram.py`)

[TG-01] Five alert types, HTML parse mode, `html.escape` on every dynamic field, explorer links (solscan.io/tx, basescan.org/tx, bscscan.com/tx) and a DexScreener chart link: 🎯 CANDIDATE IDENTIFIED, 🚀 BUY EXECUTED, 📈 TRAILING STOP UPDATED, 💰 TAKE PROFIT / EXIT, 🚨 EMERGENCY ALERT (RPC failure streaks, breaker activations, execution rejections, supervisor restarts).
[TG-02] Async queue with a single worker, retry with backoff, honor `retry_after` on 429, truncate under 4096 characters. Never blocks trading.
[TG-03] In paper mode every message is prefixed `[PAPER]`.
[TG-04] Missing token or chat id disables alerts gracefully with one warning.

---

## 11. GENERAL REQUIREMENTS

[GEN-01] Python 3.11+, full type annotations, `mypy --strict` clean on all non-test code, run from the project root (targeted `# type: ignore[...]` with a reason only for untyped third-party imports).
[GEN-02] `ruff check` and `ruff format --check` clean.
[GEN-03] `asyncio.TaskGroup`-based structure; signal handlers via `loop.add_signal_handler`.
[GEN-04] JSON logging with a redaction filter for secrets.
[GEN-05] Config loader: YAML plus env overrides, validated by Pydantic; invalid config exits non-zero with a clear message.
[GEN-06] CLI: `--once` (single cycle), `--paper`, `--selftest` (validate config, DB, read-only API reachability, RPC health, LLM model and a test call, Telegram `getMe`), `--reset-freeze`, `--max-cycles N`, `--flatten-on-exit`.
[GEN-07] `README.md`: architecture diagram, setup, config reference, runbook, how to read alerts.
[GEN-08] `requirements.txt` has exact `==` pins from a clean resolve (the solana, solders and web3 versions must be mutually compatible; the starting set is aiohttp, aiosqlite, pydantic>=2.7, solana, solders, web3, openai, pyyaml, tenacity, python-dotenv, plus base58 if needed; the original `>=` floors are minimums, not the pins). `requirements-dev.txt` for tooling.
[GEN-09] All thresholds come from `config.yaml`.
[GEN-10] Unit tests run with network sockets disabled; fixtures are real captured responses.
[GEN-11] No overclaiming language (see §1.15).

---

## 12. MILESTONES AND GATES

Run the loop for each milestone: re-read its section and IDs → write code and tests together → run the gate until green → `git commit -m "M<n>: <summary>"` → update `PROGRESS.md` → start the next milestone. From M3 on, run `scripts/verify_all.sh --quick` after every milestone; regressions are fixed before moving on.

| M | Scope | Gate |
|---|---|---|
| M0 | Create tree, `git init`, venv, save this brief verbatim to `docs/BRIEF.md`; write `scripts/` (below), `PROGRESS.md`, `DECISIONS.md`, `BLOCKERS.md`; read and record in `API_NOTES.md` the real specs and sample responses for GeckoTerminal new_pools, DexScreener (profiles, tokens batch, pairs), Jupiter swap API, Jito, Solana RPC methods used, GoPlus, honeypot.is, Telegram Bot API, the X API and the chosen LLM model | `verify_all.sh --quick` runs; API_NOTES has an entry per service; fixtures saved |
| M1 | `config.py`, `models/schemas.py`, `utils/*` | schema, config and retry/ratelimit/clock tests pass |
| M2 | `database/*` | includes the 50-way concurrency test, bench-tier tests, transaction-atomicity tests |
| M3 | `ingestion/*` | HTTP mocked from fixtures; 429/backoff/jitter tests; benched ⇒ zero calls |
| M4 | `filters/arithmetic.py` | all boundary tests |
| M5 | `filters/chain_security.py` | Solana owner resolution, pool-owner exclusion, Token-2022, sell-route and EVM fixtures |
| M6 | `social/cocoon.py` | heuristics, effort score, provider failure ⇒ unverified |
| M7 | `brain/judge.py` | timeout, malformed JSON, injection payload, local verdict recompute, stricter no-social rubric |
| M8 | `scoring/picker.py` | the worked score example, reachability, stand-down message, sizing caps |
| M9 | `execution/{broker,paper,jupiter,jito,evm_dex}.py` | transaction-decoding assertions, tip placement, bundle retry, buy-never-falls-back, intent log; PaperBroker end to end |
| M10 | `execution/risk_engine.py`, breakers | scenarios a-h; CB tests; restart-recovery tests |
| M11 | `alerts/telegram.py` | escaping, queue, 429 handling, non-blocking |
| M12 | `main.py`, supervisor, signals, CLI | e2e test: fixtures → candidate → paper buy → ladder → exit → bench → breaker, all in an in-memory run; SIGTERM test |
| M13 | Hardening: README, `docs/GO_LIVE_CHECKLIST.md`, `docs/TRACEABILITY.md`, final audit | `verify_all.sh` (full) exits 0 |

`scripts/`:
- `verify_all.sh`: full = `ruff check`, `ruff format --check`, `mypy --strict` (non-test code), `pytest -q --cov` (coverage at least 85% overall and at least 95% on `database/book.py`, `filters/`, `execution/risk_engine.py`), `check_placeholders.sh`, `check_secrets.sh`, `check_traceability.py`, `python -m compileall`. `--quick` = ruff, `pytest -x -q`, placeholders.
- `check_traceability.py`: extracts every `[XXX-NN]` ID from `docs/BRIEF.md`, fails if any ID does not appear in a test file (in a docstring or `# req:` comment) and is not listed with a justification in `docs/WAIVERS.md`. Generates `docs/TRACEABILITY.md` (ID → implementing file/function → test).

`docs/GO_LIVE_CHECKLIST.md` (for the operator): at least 14 days of paper trading reviewed, a dedicated wallet holding only money you can lose, `--selftest` green, paid or private RPC, tiny live size first (`max_position_usd` $5-10), confirm Jito bundles actually land, review the first live fills against the paper model, keep the freeze flag and breakers enabled.

---

## 13. DEFINITION OF DONE

All must be true, with command output as evidence:
1. `scripts/verify_all.sh` exits 0.
2. `python main.py --paper --once` completes one full cycle against live read-only APIs (or against recorded fixtures if the sandbox blocks the network) and exits 0.
3. A paper soak (`--paper --max-cycles 5`, or at least 10 minutes) ends with no unhandled exception; SIGTERM shuts down within 10 s; `PRAGMA integrity_check` returns `ok`.
4. No unverified endpoint remains unflagged: every `UNVERIFIED` item is in `API_NOTES.md` and covered by `--selftest`.
5. Docs exist: README, GO_LIVE_CHECKLIST, API_NOTES, DECISIONS, TRACEABILITY. Git tree clean, tagged `v1.0.0-paper`.

Final message (under 25 lines): what was built, the actual verification results, open `BLOCKERS.md` or `UNVERIFIED` items, how to run paper mode, and the go-live gate. Do not claim profitability.

---

## 14. FAILURE PLAYBOOK

- Dependency conflict between solana, solders and web3: try compatible version sets, freeze the one that resolves, log it.
- API response differs from this brief: trust the captured fixture, adapt the parser, log it in `DECISIONS.md`.
- Host blocked or timing out in the sandbox: build from the official docs, mark `UNVERIFIED`, cover with `--selftest`; do not stop.
- Flaky test: find the nondeterminism (clock, jitter, ordering) and inject it. Do not add sleeps or retries to tests.
- Context getting long: write `PROGRESS.md`, then continue by re-reading it; do not summarize and stop.
- Two reasonable designs: pick the one that fails safer, log it, move on.
- You catch your own mistake: fix it, add a regression test, note it in `DECISIONS.md`. Do not hide it.

BEGIN NOW. First actions: create the project root, `git init`, save this brief to `docs/BRIEF.md`, write `PROGRESS.md`, then start M0.
