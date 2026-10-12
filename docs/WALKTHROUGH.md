# AEGIS Decision Walkthrough

This walkthrough shows **where the agent decides what** during a complete paper-trading cycle.

The fastest way to see it live is:

```bash
python main.py demo
```

Demo mode uses scripted market data, security results, social results, judge verdicts, and prices, but it executes the **real pipeline, book, sizing, paper broker, and risk-engine code**. No API keys or network access are required.

For credential onboarding:

```bash
python main.py setup
```

If no LLM key is configured, `python main.py --paper` now automatically starts demo mode instead of looping with `No judge configured`.

---

## 1. Startup And Safety Posture

| Decision | What the agent checks | Code |
|---|---|---|
| Python compatibility | Automatically re-executes under `.venv/bin/python` when invoked with Python < 3.11. | `main.py:22-31` |
| Credentials | Loads `.env`, then interpolates `config.yaml`. | `main.py:704`, `config.py:458-523` |
| Paper mode | `--paper` forces `PAPER_TRADING=true`. Live mode requires dual opt-in and wallet credentials. | `main.py:716-722`, `config.py:488-517` |
| Judge availability | Without `OPENAI_API_KEY`, no judge is constructed and entry scanning is refused. | `runtime.py:17-21`, `pipeline.py:108-113` |
| Demo fallback | If no command is given and no LLM key exists, the CLI runs demo mode rather than an unusable live scan loop. | `main.py:801-812` |

---

## 2. Scan Cycle: Candidate Selection

### 2.1 Position Lock

Before evaluating anything, the desk checks whether it already has an open position. AEGIS enforces a single-position model.

- **Decision:** stand down when a position is active.
- **Code:** `pipeline.py:90-93`
- **Database lock:** `database/book.py:45-120`

Demo output:

```text
Active position exists. Standing down.
```

### 2.2 Circuit Breaker

The breaker blocks entries after repeated losses or drawdown breach.

- **Decision:** refuse scan when halted.
- **Code:** `pipeline.py:95-106`
- **Breaker implementation:** `execution/breakers.py`

### 2.3 Fail-Closed Judge / Security Requirement

The agent does **not** infer safety from market data alone. If the judge or security checker is unavailable, entry scanning stops.

- **No judge:** `pipeline.py:108-113`
- **No security checker:** `pipeline.py:114-120`

This is the message you saw previously:

```text
No judge configured; entry scan refused.
```

### 2.4 Discovery

In live paper mode, the desk now builds:

- GeckoTerminal + DexScreener discovery;
- public DEX Screener paper price feed;
- synthetic paper route provider;
- chain-security checker;
- configured social provider.

Composition:

- `runtime.py:37-61` — market pipeline
- `runtime.py:64-95` — live paper components
- `main.py:237-282` — desk wiring

Demo mode substitutes deterministic pools:

- `demo.py:126-197`

### 2.5 Normalization And Identity Validation

Each raw pool is converted into a `NormalizedToken`. Invalid identities are discarded, never repaired.

- **Decision:** discard malformed pool identity.
- **Code:** `pipeline.py:134-145`
- **Normalization:** `models/schemas.py:103+`
- **Address validation:** `utils/address.py:10-43`

Demo examples:

```text
$THIN normalized
malformed pool identity discarded
```

### 2.6 Bench Lookup

Previously rejected or exited tokens can be benched. A benched token is skipped before expensive checks.

- **Decision:** skip benched address.
- **Code:** `pipeline.py:147-151`
- **Bench query:** `database/book.py:742-803`

### 2.7 Zero-Cost Arithmetic Filters

These filters are synchronous and free. They remove weak candidates before RPC, social, or LLM work.

- **Decision point:** `pipeline.py:153-154`
- **Filter logic:** `filters/arithmetic.py:8-145`

Current thresholds from `config.yaml`:

| Check | Threshold | Config |
|---|---:|---|
| Age | 15–4320 minutes | `filters.age_minutes` |
| Liquidity | >= $12,000 | `filters.liquidity_usd_min` |
| 24h volume | >= $40,000 | `filters.volume_24h_usd_min` |
| Market cap | $60,000–$8,000,000 | `filters.mcap_usd` |
| 24h transactions | >= 150 | `filters.tx_count_24h_min` |
| Honeypot signature | 0 sells in 1h with >= 20 buys | `filters.honeypot_signature` |
| Sell participation | >= 15% of trades when 1h trades > 50 | `filters.sell_ratio` |

Demo examples:

```text
$THIN  low_liquidity
$DUST  age_too_old
$TRAP  honeypot
```

### 2.8 Deduplication And Candidate Budget

When the same token appears in multiple pools, the observation with greatest liquidity wins. Expensive checks are then capped by `runtime.max_candidates_per_cycle`.

- **Dedup:** `pipeline.py:156-169`
- **Budget ranking:** `pipeline.py:42-45`, `pipeline.py:171-173`

Ranking prefers:

1. Higher 5m volume / liquidity ratio.
2. Higher absolute liquidity.
3. Deterministic `(network, address)` tie-break.

### 2.9 Chain Security

For survivors, the agent performs chain-specific security checks.

- **Decision point:** `pipeline.py:177-181`
- **Coordinator:** `security/checker.py:34+`
- **EVM:** `security/evm.py`
- **Solana:** `security/solana.py`, `security/solana_rpc.py`

Checks include mint/freeze authority, transfer restrictions, honeypot indicators, tax, holder concentration, and unsupported DEX rules.

Demo example:

```text
$MAL freeze authority ACTIVE, top-10 hold 92% → fatal flag
```

Important live-mode caveat: holder-distribution provider configuration is still required for complete holder checks. Until then, the runtime intentionally fails closed rather than pretending the check passed (`runtime.py:24-34`).

### 2.10 Social Cocoon

Social evidence is inspected when a provider is configured. Absence of a provider means **unverified**, not automatically failed.

- **Decision point:** `pipeline.py:183-188`
- **Providers:** `social/providers.py:418-429`
- **Heuristics:** `social/`

The social score later affects both composite score and position size.

### 2.11 LLM Judge

The judge is the qualitative gate: volume shape, authenticity, momentum exhaustion, and concentrated-exit risk.

- **Decision point:** `pipeline.py:190-193`
- **Judge:** `brain/judge.py`
- **Configuration:** `config.yaml:104-110`

The judge returns a structured `JudgeVerdict`. If the provider is missing, slow, malformed, or vetoes the candidate, the candidate is rejected.

Demo examples:

```text
$HYPE judge VETO — authenticity 3.2/10, one_buyer volume shape
$GEM  judge PASS — authenticity 9.1/10, crowd volume shape
```

### 2.12 Composite Scoring

Each surviving candidate receives:

```text
composite =
  0.35 × momentum +
  0.35 × safety +
  0.30 × social
```

- **Score construction:** `picker.py:13-50`
- **Candidate construction:** `picker.py:54-98`
- **Minimum composite:** `config.yaml:124-127` (`6.5`)

Demo winner:

```text
PICKED $GEM — composite 9.12
momentum 10.0 · safety 9.2 · social 8.0
```

### 2.13 Final Pick

The picker keeps only candidates above `min_composite`, then selects the best by:

1. Highest composite.
2. Lower concentrated-exit risk.
3. Greater liquidity.
4. Deterministic network/address tie-break.

- **Decision:** `picker.py:99-118`
- **No prime setup:** `picker.py:100-104`

---

## 3. Entry Decision

Entry is not performed merely because a candidate scored well. It passes through bankroll, pricing, routing, sizing, preflight, reservation, intent, and execution checks.

Main flow:

- `pipeline.py:216-429`

### 3.1 Paper-Mode Bankroll Trust

Live bankroll wiring is intentionally not trusted yet. Paper mode uses simulated bankroll.

- **Decision:** refuse live entry when bankroll is untrusted.
- **Code:** `pipeline.py:222-229`
- **Paper bankroll:** `pipeline.py:250-261`

### 3.2 Lock And Breaker Re-check

The active-position lock and breaker are checked again immediately before entry.

- **Code:** `pipeline.py:231-248`

### 3.3 Price Mark

Without a fresh executable mark, the agent does not enter.

- **Decision:** refuse on stale or absent price.
- **Code:** `pipeline.py:263-274`
- **Live paper feed:** `execution/paper_market.py:59-119`
- **Demo feed:** `demo.py:262-291`

### 3.4 Provisional Sizing

Initial sizing uses bankroll percentage, max position, liquidity fraction, spendable cash, native reserve, and social-verification multiplier.

- **Code:** `execution/sizing.py:48-90`
- **Pipeline call:** `pipeline.py:276-277`

Current paper defaults:

- Bankroll: `$1,000`
- Position fraction: `1.5%`
- Max position: `$100`
- Min position: `$5`
- Max pool fraction: `1%`
- Native reserve: `$5`
- No-social multiplier: `0.6`

Demo entry:

```text
BUY CONFIRMED — $15.15 notional @ 0.004293
```

### 3.5 Entry And Reverse Quotes

The agent requests both BUY and reverse SELL quotes so round-trip cost can be evaluated before entry.

- **Code:** `pipeline.py:285-333`
- **Live paper routes:** `execution/paper_market.py:122-193`
- **Demo routes:** `demo.py:294-344`

### 3.6 Final Size And Cost Budget

Final integer sizing is recalculated from quotes and the mark. The agent rejects entries whose estimated round-trip costs exceed the configured budget.

- **Code:** `execution/sizing.py:91-221`
- **Pipeline call:** `pipeline.py:335-353`
- **Max round-trip cost:** `config.yaml:136` (`4.0%`)

### 3.7 Preflight

Just before execution, the agent rechecks price movement, impact, and liquidity deterioration.

- **Code:** `pipeline.py:355-363`
- **Preflight implementation:** `execution/preflight.py`

### 3.8 Atomic Reservation

A durable reservation is attempted before any order intent. This enforces the one-position rule under concurrency.

- **Code:** `pipeline.py:365-388`
- **Book reservation:** `database/book.py`

### 3.9 Durable Intent And Paper Fill

Only after reservation does the agent create a BUY intent and invoke the executor.

- **Intent:** `pipeline.py:390-401`
- **Execution:** `pipeline.py:403-421`
- **Paper broker:** `execution/executor.py:29-130`
- **Fill application:** `database/book.py:423-580`

The paper broker simulates fill price using configured slippage. It does not sign or broadcast a live transaction.

---

## 4. Exit Decision Ladder

The risk engine runs independently from discovery. It updates stops, takes partial profit, exits on blind price feed, and responds to liquidity collapse.

- **Engine:** `execution/risk.py:24-330`
- **Desk task:** `main.py:341-357`
- **Exit executor:** `main.py:384-473`

### 4.1 Blind Exit

If no mark exists, or the mark is too old, the agent starts a protective exit rather than holding blind.

- **Decision:** blind exit.
- **Code:** `execution/risk.py:38-72`
- **Config:** `risk.blind_exit_after_seconds = 60`

### 4.2 Initial Stop

At entry, the initial stop is:

```text
entry × (1 − initial_stop_pct / 100)
```

- **Config:** `risk.initial_stop_pct = 15`
- **Entry reservation:** `pipeline.py:367-374`
- **Stop evaluation:** `execution/risk.py:145-180`

### 4.3 Breakeven Ratchet

When profit reaches `breakeven_trigger_pct`, the stop moves to entry plus `breakeven_stop_pct`.

- **Trigger:** +20%
- **New stop:** entry +2%
- **Code:** `execution/risk.py:91-100`

Demo:

```text
+25% → stop ratchets to entry+2% (risk-free trade)
```

### 4.4 Trailing Stop

When profit reaches `trail_trigger_pct`, the policy switches to TRAIL:

```text
stop = max(existing_stop, peak × (1 − trail_pct / 100))
```

- **Trigger:** +40%
- **Trail:** 15% from peak
- **Code:** `execution/risk.py:101-112`

Demo:

```text
+50% → TRAIL mode: stop = peak × 85%
```

### 4.5 Time Stop

If the position is older than `time_stop_minutes` and still inside the neutral band, the agent exits instead of waiting indefinitely.

- **Config:** 45 minutes, ±5%
- **Code:** `execution/risk.py:117-144`

### 4.6 TP2 Partial Take-Profit

At +100%, the agent sells 50% and leaves a moonbag.

- **Trigger:** `risk.tp2_trigger_pct = 100`
- **Sell fraction:** `risk.tp2_sell_fraction = 0.5`
- **Decision:** `execution/risk.py:181-219`
- **Partial fill accounting:** `database/book.py:512-580`
- **Exit executor:** `main.py:384-473`

Demo:

```text
+110% → TP2
TP2 fill executed — sold 50%
```

### 4.7 Moonbag Trail

After TP2, the remaining position trails from peak using `moonbag_trail_pct`.

- **Trail:** 20% from peak
- **Code:** `execution/risk.py:113-116`
- **Stop trigger:** `execution/risk.py:145-180`

Demo:

```text
+120% → moonbag stop ratchets
pullback → moonbag_stop
final realized PnL written to trade ledger
```

### 4.8 Liquidity Collapse

If liquidity falls by the configured percentage from entry, the agent exits even if price has not yet hit the stop.

- **Config:** `risk.liquidity_collapse_pct = 50`
- **Code:** `execution/risk.py:221-260`

---

## 5. Accounting And Audit Trail

The agent records:

- candidate decisions;
- durable order intents;
- fills and costs;
- position events;
- closed trades;
- bench entries;
- equity snapshots.

Important locations:

- `database/book.py:423-580` — fills
- `database/book.py:582-680` — intent retrieval and decision journal
- `database/book.py:804+` — atomic close and trade history
- `main.py:341-473` — risk and exit execution
- `dashboard.py` — read-only observability

The demo closes its position and produces a deterministic trade record:

```text
Closed: realized PnL $+13.06 (+86.2%)
```

---

## 6. What Is Real In Demo Mode?

Real production logic:

- `Pipeline.scan_once`
- `Pipeline.enter`
- arithmetic filters
- bench/dedup/budget ordering
- picker scoring
- sizer proposal and final sizing
- preflight
- SQLite Book reservation/intent/fill/close semantics
- PaperBroker fill accounting
- DefaultRiskEngine stop ladder
- exit-intent execution flow

Scripted stand-ins:

- market discovery pools
- chain-security responses
- social provider responses
- LLM judge verdicts
- price marks
- route quotes

This means demo mode is safe, deterministic, and useful for understanding decisions, but it is **not** evidence that live external APIs are currently reachable. Use:

```bash
python main.py selfcheck
```

for live readiness.

---

## 7. Current Completeness Gaps

1. **Holder-data provider:** runtime still sets `holders_checker=None`, so full holder-concentration assurance is not yet live. See `docs/HOLDER_DATA_SETUP.md`.
2. **Live exchange execution:** adapters and signing paths are implemented behind interfaces, but the default operator workflow should remain paper-only until independent live audits and controlled funding tests are complete.
3. **Social provider credentials:** without a configured provider, social score remains unverified and position sizing is reduced.
4. **Telegram alerts:** optional. Without token/chat ID, alerts are disabled but trading logic continues.

---

## 8. Recommended Operator Flow

```bash
# 1. Configure credentials
python main.py setup

# 2. Watch the full decision path without spending tokens
python main.py demo

# 3. Validate live readiness
python main.py selfcheck

# 4. Run paper desk
python main.py --paper

# 5. Optional dashboard
python main.py dashboard
```

If no LLM key is present, step 4 automatically falls back to demo mode and tells the operator to run `setup`.
