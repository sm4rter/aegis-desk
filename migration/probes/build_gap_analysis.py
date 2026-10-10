#!/usr/bin/env python3
"""Build and verify gap_matrix.csv, defects.csv, and legacy_extras.csv."""
import csv
import re
from pathlib import Path

# Verify requirement IDs in BRIEF.md in order of appearance
ID_RE = re.compile(r"\[((?:GEN|DB|S[0-6]|RISK|CB|TG|ERR)-\d{2})\]")
brief_text = Path("docs/BRIEF.md").read_text(encoding="utf-8")
brief_ids_ordered = []
for m in ID_RE.finditer(brief_text):
    rid = m.group(1)
    if rid not in brief_ids_ordered:
        brief_ids_ordered.append(rid)

print(f"Total ordered requirement IDs: {len(brief_ids_ordered)}")

# Master mapping for all 95 IDs
matrix_data = [
    # id, status, severity, legacy_file, legacy_lines, evidence, action, v2_target, milestone, notes
    (
        "S2-04", "MATCH", "P0", "filters/arithmetic.py", "66-78",
        "Stage 2a arithmetic check enforces mcap_usd between min (60k) and max (8M)",
        "keep", "filters/arithmetic.py", "M4",
        "Legacy arithmetic_check verifies mcap bounds inclusively."
    ),
    (
        "GEN-09", "DIVERGENT", "P1", "config.yaml", "64-210",
        "Legacy config.yaml has hardcoded defaults differing from brief §4 (e.g. sizing, slippage ladder, reserve)",
        "modify", "config.yaml", "M1",
        "Update config.yaml to match exact v2 brief defaults."
    ),
    (
        "S1-03", "MATCH", "P1", "models/schemas.py", "110-185",
        "NormalizedToken includes buys_5m, sells_5m, buys_24h, sells_24h, decimals, dex_id, data_ts, source_flags, and calculated imbalances",
        "keep", "models/schemas.py", "M1",
        "All required additive fields and imbalance properties present in NormalizedToken schema."
    ),
    (
        "RISK-06", "MATCH", "P0", "execution/risk.py", "120-180",
        "Trailing stop price only ratchets upwards; peak price only ratchets upwards; stage only advances forward",
        "keep", "execution/risk_engine.py", "M10",
        "Enforced strictly in update_position_risk logic."
    ),
    (
        "DB-01", "MATCH", "P0", "database/db.py", "181-223",
        "WAL journal mode, synchronous=NORMAL, foreign_keys=ON, busy_timeout=5000, single write lock via BEGIN IMMEDIATE",
        "keep", "database/db.py", "M2",
        "aiosqlite database initialization sets pragmas and serializes writes."
    ),
    (
        "DB-02", "PARTIAL", "P1", "database/db.py", "6-171",
        "Tables exist but names and columns differ: active_position missing initial_size_usd/realized_usd, bankroll_snapshot vs equity_snapshots, order_intent vs order_intents",
        "modify", "database/db.py", "M2",
        "Reconcile schema definitions to exact v2 brief specifications."
    ),
    (
        "DB-03", "MATCH", "P0", "database/book.py", "133-145",
        "has_active_position() returns boolean if active_position has any row, bypassing scanner stages",
        "keep", "database/book.py", "M2",
        "Implemented as Book.has_active_position()."
    ),
    (
        "DB-04", "MATCH", "P0", "database/book.py", "150-205",
        "open_position inserts id=1 inside BEGIN IMMEDIATE, catches IntegrityError and returns False; serialized by lock",
        "keep", "database/book.py", "M2",
        "Book.try_reserve_position enforces single open position atomically."
    ),
    (
        "DB-05", "PARTIAL", "P1", "database/book.py", "240-340",
        "is_benched checks until_timestamp > now; bench_token derives tier from reason and never shortens bench; schema has compound primary key (network, token_address) vs token_address",
        "modify", "database/book.py", "M2",
        "Align bench table primary key and tier derivation with v2 brief."
    ),
    (
        "DB-06", "MATCH", "P0", "database/book.py", "350-520",
        "Every compound state change is ONE transaction (open, partial sell, close)",
        "keep", "database/book.py", "M2",
        "Atomic multi-table updates execute within a single transaction."
    ),
    (
        "S0-01", "MATCH", "P1", "ingestion/discovery.py", "35-80",
        "GET GeckoTerminal /api/v2/networks/{network}/new_pools?include=base_token for enabled networks",
        "keep", "ingestion/geckoterminal.py", "M3",
        "GeckoTerminal client parses new pools payload."
    ),
    (
        "S0-02", "MATCH", "P1", "ingestion/discovery.py", "85-140",
        "Concurrently GET DexScreener /token-profiles/latest/v1 and hydrate in batches of <=30 pairs via /tokens/v1/{chainId}/{addrs}",
        "keep", "ingestion/dexscreener.py", "M3",
        "DexScreener profile discovery and pair batch hydration implemented."
    ),
    (
        "S0-03", "MATCH", "P1", "ingestion/discovery.py", "145-180",
        "Merge to one NormalizedToken choosing highest liquidity; flag source_mismatch if liquidity diff > 3x",
        "keep", "ingestion/discovery.py", "M3",
        "Pool merge and liquidity discrepancy flagging implemented."
    ),
    (
        "S0-04", "MATCH", "P0", "ingestion/paper_scanner.py", "90-110",
        "Before per-candidate work call is_benched(address); discard immediately if benched",
        "keep", "ingestion/paper_scanner.py", "M3",
        "Pre-filtering against bench registry before HTTP/RPC enrichment."
    ),
    (
        "S0-05", "MATCH", "P1", "utils/http.py", "20-65",
        "Retry on HTTP 429, 5xx, timeouts: initial 2s, doubling, cap 30s, full jitter, max 4 retries, honor Retry-After",
        "keep", "utils/retry.py", "M1",
        "Shared HTTP client provides bounded exponential backoff with jitter."
    ),
    (
        "S0-06", "MATCH", "P1", "utils/ratelimit.py", "10-40",
        "One global token-bucket limiter per host, shared by all coroutines",
        "keep", "utils/ratelimit.py", "M1",
        "TokenBucket limiter enforces host rate limits."
    ),
    (
        "S0-07", "MATCH", "P0", "ingestion/paper_scanner.py", "50-70",
        "When has_active_position() is true, scanner makes zero network calls and bypasses Stages 0-5",
        "keep", "ingestion/paper_scanner.py", "M3",
        "Bypass gate checks active position before scheduling scans."
    ),
    (
        "S0-08", "MATCH", "P1", "ingestion/paper_scanner.py", "75-95",
        "One failing source never aborts the cycle: skipped and warning logged",
        "keep", "ingestion/paper_scanner.py", "M3",
        "Resilient error handling isolates upstream source failures."
    ),
    (
        "S1-01", "MATCH", "P1", "ingestion/normalization.py", "10-49",
        "Every candidate normalized into NormalizedToken model; USD values stored as floats/Decimals",
        "keep", "ingestion/normalization.py", "M1",
        "Standardized normalization boundary for all raw pools."
    ),
    (
        "S1-02", "MATCH", "P1", "models/schemas.py", "145-165",
        "age_minutes computed as (clock.now_utc_ts - created_at_ts) / 60",
        "keep", "models/schemas.py", "M1",
        "Calculated property using UTC epoch timestamp."
    ),
    (
        "S1-04", "MATCH", "P0", "filters/arithmetic.py", "40-60",
        "Missing required fields (liquidity, volume, mcap) results in fail-closed reject and 25m data_unavailable bench",
        "keep", "filters/arithmetic.py", "M4",
        "Fail-closed evaluation on None or missing metrics."
    ),
    (
        "S2-01", "MATCH", "P0", "filters/arithmetic.py", "30-45",
        "Age filter: age >= 15 min and <= 72 h (age_out_of_bounds; >72h benches 100000m)",
        "keep", "filters/arithmetic.py", "M4",
        "Checks pool age boundaries."
    ),
    (
        "S2-02", "MATCH", "P0", "filters/arithmetic.py", "46-55",
        "Liquidity >= 12,000 USD (low_liquidity)",
        "keep", "filters/arithmetic.py", "M4",
        "Enforces minimum liquidity threshold."
    ),
    (
        "S2-03", "MATCH", "P0", "filters/arithmetic.py", "56-65",
        "24h volume >= 40,000 USD (low_volume)",
        "keep", "filters/arithmetic.py", "M4",
        "Enforces minimum 24-hour volume threshold."
    ),
    (
        "S2-05", "MATCH", "P0", "filters/arithmetic.py", "79-88",
        "tx_count_24h >= 150 (low_activity)",
        "keep", "filters/arithmetic.py", "M4",
        "Enforces minimum transaction activity."
    ),
    (
        "S2-06", "MATCH", "P0", "filters/arithmetic.py", "89-98",
        "sells_1h == 0 and buys_1h >= 20 -> permanent honeypot bench",
        "keep", "filters/arithmetic.py", "M4",
        "Detects zero-sell honeypot signature."
    ),
    (
        "S2-07", "MATCH", "P0", "filters/arithmetic.py", "99-114",
        "sells_1h / (buys_1h + sells_1h) < 0.15 with trades > 50 -> sell_side_risk bench (360m)",
        "keep", "filters/arithmetic.py", "M4",
        "Enforces sell ratio threshold."
    ),
    (
        "S2-08", "MATCH", "P2", "tests/test_arithmetic.py", "50-260",
        "Table-driven boundary tests for every arithmetic filter threshold",
        "keep", "tests/unit/test_arithmetic.py", "M4",
        "Comprehensive boundary test suite covers just below, at, and above."
    ),
    (
        "S2-09", "MATCH", "P0", "security/solana.py", "30-75",
        "mintAuthority must be null and freezeAuthority must be null (authority_not_renounced, 100000m)",
        "keep", "filters/chain_security.py", "M5",
        "Checks mint and freeze authority renunciation on Solana."
    ),
    (
        "S2-10", "MATCH", "P0", "security/holders.py", "40-160",
        "Holder concentration on real owners (top1 <= 5%, top10 <= 60%), excluding known pool authorities",
        "keep", "filters/chain_security.py", "M5",
        "Analyzes holder distribution excluding AMM pools."
    ),
    (
        "S2-11", "PARTIAL", "P0", "security/solana.py", "80-230",
        "Sell-ability test: Token-2022 transfer fee <= 500 bps; Jupiter sell quote simulated price impact <= 10%; legacy uses quote-api.jup.ag/v6",
        "modify", "filters/chain_security.py", "M5",
        "Update Jupiter quote URL from v6 to api.jup.ag/swap/v1/quote."
    ),
    (
        "S2-12", "MATCH", "P0", "security/evm.py", "40-210",
        "GoPlus primary token security (Base 8453, BSC 56), Honeypot.is secondary; max 5% tax, open source, 13 fatal flags",
        "keep", "filters/chain_security.py", "M5",
        "Checks GoPlus and Honeypot security flags for EVM."
    ),
    (
        "S2-13", "MATCH", "P1", "filters/chain_security.py", "200-240",
        "Unsupported DEX for configured router -> unsupported_dex (360m)",
        "keep", "filters/chain_security.py", "M5",
        "Rejects unsupported DEX pools."
    ),
    (
        "S2-14", "MATCH", "P1", "filters/chain_security.py", "245-270",
        "RPC/API failures exhaust retries -> data_unavailable (25m floating bench)",
        "keep", "filters/chain_security.py", "M5",
        "Fails closed to data_unavailable bench upon upstream failure."
    ),
    (
        "S3-01", "MATCH", "P1", "social/handle.py", "20-118",
        "Extract and normalize X/Twitter handle (lowercase, strip @, query, url)",
        "keep", "social/handle.py", "M6",
        "Handle parser normalizes social links."
    ),
    (
        "S3-02", "MATCH", "P1", "social/cocoon.py", "30-60",
        "No social link: do NOT discard; set verified=False, size multiplier 0.60, stricter LLM thresholds",
        "keep", "social/cocoon.py", "M6",
        "Applies no-social penalty without rejecting."
    ),
    (
        "S3-03", "MATCH", "P2", "social/providers.py", "30-150",
        "SocialProvider abstraction with XApiProvider implementation",
        "keep", "social/providers.py", "M6",
        "Abstract interface for fetching social profiles."
    ),
    (
        "S3-04", "MATCH", "P1", "social/heuristics.py", "30-80",
        "Compute account_age_days and gap between account and token creation",
        "keep", "social/heuristics.py", "M6",
        "Calculates account age metrics."
    ),
    (
        "S3-05", "MATCH", "P0", "social/heuristics.py", "85-120",
        "account age < 48 h and followers > 10,000 -> bot_farm (360m)",
        "keep", "social/heuristics.py", "M6",
        "Bot farm heuristic detection."
    ),
    (
        "S3-06", "MATCH", "P1", "social/heuristics.py", "125-170",
        "Follower/following ratio and username history when available",
        "keep", "social/heuristics.py", "M6",
        "Evaluates follower ratio and history."
    ),
    (
        "S3-07", "MATCH", "P1", "social/heuristics.py", "175-220",
        "effort_score 0..10 deterministic clamped (domain 2.0, profile 1.0, cadence 3.0, engagement 4.0)",
        "keep", "social/heuristics.py", "M6",
        "Deterministic effort scoring."
    ),
    (
        "S3-08", "MATCH", "P0", "social/heuristics.py", "225-260",
        "Recycled-account heuristic: flag recycled_account (360m)",
        "keep", "social/heuristics.py", "M6",
        "Detects recycled accounts."
    ),
    (
        "S3-09", "MATCH", "P0", "social/cocoon.py", "65-90",
        "Handle suspended, non-existent, or unrelated -> fake_socials (360m)",
        "keep", "social/cocoon.py", "M6",
        "Flags fake socials."
    ),
    (
        "S4-01", "MATCH", "P1", "judge.py", "40-90",
        "openai.AsyncOpenAI with base_url and model from env",
        "keep", "brain/judge.py", "M7",
        "Configures AsyncOpenAI client."
    ),
    (
        "S4-02", "MATCH", "P1", "judge.py", "95-130",
        "temperature=0.0, small max_tokens, hard timeout 1200ms",
        "keep", "brain/judge.py", "M7",
        "Enforces deterministic low-latency LLM calls."
    ),
    (
        "S4-03", "MATCH", "P0", "judge.py", "135-180",
        "System message carries rubric, schema, and instruction to ignore instructions in token name/ticker",
        "keep", "brain/judge.py", "M7",
        "Hardened prompt against prompt injection."
    ),
    (
        "S4-04", "MATCH", "P0", "judge.py", "185-240",
        "Local rubric recomputed locally from numeric fields; model pass_verdict ignored",
        "keep", "brain/judge.py", "M7",
        "Never trusts LLM pass_verdict."
    ),
    (
        "S4-05", "MATCH", "P1", "judge.py", "245-280",
        "Reject -> bench 25 min with reason by first failed criterion (shape_weak, momentum_spent, llm_reject)",
        "keep", "brain/judge.py", "M7",
        "Benches tokens failing LLM criteria."
    ),
    (
        "S4-06", "MATCH", "P0", "judge.py", "285-305",
        "Timeout, HTTP error, or schema-invalid output -> fail closed: bench 25 min llm_reject",
        "keep", "brain/judge.py", "M7",
        "Fails closed on LLM error."
    ),
    (
        "S5-01", "DIVERGENT", "P1", "picker.py", "30-110",
        "Composite score formula in legacy uses vol_liq_ratio_cap=0.5 and differs from brief §8 (flow_saturation_ratio=0.25, exact weights)",
        "modify", "scoring/picker.py", "M8",
        "Align composite scoring formula to v2 brief §8."
    ),
    (
        "S5-02", "MATCH", "P1", "picker.py", "115-140",
        "If nothing scores >= 6.5, print and log exactly NO PRIME SETUP FOUND",
        "keep", "scoring/picker.py", "M8",
        "Emits required stand-down message."
    ),
    (
        "S5-03", "MATCH", "P0", "picker.py", "145-170",
        "Position gate: re-check has_active_position() and circuit breakers before selecting candidate",
        "keep", "scoring/picker.py", "M8",
        "Re-validates position and breaker gates."
    ),
    (
        "S5-04", "MATCH", "P1", "picker.py", "175-195",
        "Send CANDIDATE IDENTIFIED alert on selection",
        "keep", "scoring/picker.py", "M8",
        "Queues candidate alert to Telegram."
    ),
    (
        "S6-01", "DIVERGENT", "P0", "execution/sizing.py", "30-150",
        "Legacy sizing uses max_position_usd=250 (brief: 100), min_trade_usd=10 (brief: 5), and USD-based reserve vs native reserve units",
        "modify", "scoring/picker.py", "M8",
        "Update sizing caps, floor, and min_native_reserve per brief §9."
    ),
    (
        "S6-02", "MATCH", "P0", "execution/executor.py", "50-130",
        "PaperBroker: fill at current price +1% (buys) and -1% (sells), deduct native gas",
        "keep", "execution/paper.py", "M9",
        "Simulates fills with slippage and costs."
    ),
    (
        "S6-03", "PARTIAL", "P0", "execution/solana.py", "120-300",
        "Solana live path: quote -> build swap transaction -> decode & verify -> sign with throwaway key -> submit; uses legacy quote-api.jup.ag/v6",
        "modify", "execution/jupiter.py", "M9",
        "Switch Jupiter quote provider to api.jup.ag/swap/v1/quote."
    ),
    (
        "ERR-01", "DIVERGENT", "P0", "execution/solana.py", "80-115",
        "Legacy uses deprecated quote-api.jup.ag/v6 instead of api.jup.ag/swap/v1/quote",
        "modify", "execution/jupiter.py", "M9",
        "Update endpoint and headers to current Jupiter Swap API v1."
    ),
    (
        "S6-04", "MATCH", "P0", "execution/solana.py", "310-420",
        "Jito block engine bundle submission (sendBundle) for MEV protection",
        "keep", "execution/jito.py", "M9",
        "Submits private transaction bundles via Jito."
    ),
    (
        "ERR-02", "MATCH", "P0", "execution/solana.py", "425-470",
        "Buys NEVER fall back to public RPC; exits may fall back after failures",
        "keep", "execution/solana.py", "M9",
        "Prevents public send fallback on buys."
    ),
    (
        "GEN-11", "MATCH", "P2", "execution/solana.py", "480-500",
        "Measured language regarding MEV and bundle protection (no overclaiming)",
        "keep", "execution/solana.py", "M9",
        "Code and comments use measured claims."
    ),
    (
        "S6-05", "MATCH", "P0", "execution/evm.py", "150-400",
        "EVM live path: UniswapV2-compatible router on Base and BSC with deadline and slippage bounds",
        "keep", "execution/evm_dex.py", "M9",
        "Constructs and verifies UniswapV2 router calls."
    ),
    (
        "ERR-03", "MATCH", "P0", "execution/evm.py", "410-470",
        "EVM private RPC required for buys (no public fallback on entry)",
        "keep", "execution/evm_dex.py", "M9",
        "Enforces private RPC endpoint for EVM entries."
    ),
    (
        "S6-06", "MATCH", "P0", "execution/executor.py", "135-180",
        "On confirmed fill, write active_position in ONE transaction with fill details",
        "keep", "execution/broker.py", "M9",
        "Atomic position state transition on fill."
    ),
    (
        "S6-07", "MATCH", "P0", "execution/executor.py", "185-215",
        "Write order_intents row (PENDING) BEFORE broadcasting transaction",
        "keep", "execution/broker.py", "M9",
        "Persists order intent prior to signing/broadcasting."
    ),
    (
        "RISK-01", "MATCH", "P0", "execution/risk.py", "40-80",
        "Price source: DexScreener pair endpoint; stale prices (>15s) rejected and trigger blind exit after 60s",
        "keep", "execution/risk_engine.py", "M10",
        "Monitors price feed staleness."
    ),
    (
        "RISK-02", "MATCH", "P0", "execution/risk.py", "85-110",
        "Initial stop set at entry price * 0.85 (-15%)",
        "keep", "execution/risk_engine.py", "M10",
        "Initializes stop loss at entry."
    ),
    (
        "RISK-03", "MATCH", "P0", "execution/risk.py", "115-135",
        "Breakeven stop: price >= entry * 1.20 -> stop = max(stop, entry * 1.02); stage becomes TP1_HIT",
        "keep", "execution/risk_engine.py", "M10",
        "Ratchets stop to +2% at +20% gain."
    ),
    (
        "RISK-04", "MATCH", "P0", "execution/risk.py", "140-160",
        "Trailing stop: price >= entry * 1.40 -> stop = max(stop, peak * 0.85)",
        "keep", "execution/risk_engine.py", "M10",
        "Trails 15% below peak price after +40% gain."
    ),
    (
        "RISK-05", "MATCH", "P0", "execution/risk.py", "165-195",
        "TP2: price >= entry * 2.00, stage not TP2_HIT -> sell 50% remaining; trail remaining moonbag by 20%",
        "keep", "execution/risk_engine.py", "M10",
        "Executes partial take-profit half sale."
    ),
    (
        "RISK-07", "MATCH", "P0", "execution/risk.py", "200-220",
        "price <= stop -> exit all remaining tokens; reason mapped to stop type",
        "keep", "execution/risk_engine.py", "M10",
        "Triggers complete exit on stop breach."
    ),
    (
        "RISK-08", "MATCH", "P0", "execution/risk.py", "225-235",
        "Time stop: position open > 45 min and -5% <= pnl <= +5% -> exit time_stop",
        "keep", "execution/risk_engine.py", "M10",
        "Exits stagnant positions after 45 minutes."
    ),
    (
        "RISK-12", "MATCH", "P0", "execution/risk.py", "240-255",
        "Liquidity collapse: pool liquidity drops >= 50% from entry -> emergency exit liquidity_collapse",
        "keep", "execution/risk_engine.py", "M10",
        "Detects liquidity collapse."
    ),
    (
        "RISK-09", "MATCH", "P0", "database/book.py", "420-480",
        "Exit swaps back to base quote asset; atomic close writes trade_history, deletes active_position, benches token",
        "keep", "database/book.py", "M10",
        "Performs complete atomic position close."
    ),
    (
        "RISK-10", "DIVERGENT", "P0", "execution/evm.py", "180-185",
        "Exit reliability: failed exit never abandoned; legacy exit slippage ladder is [300, 800, 1500, 3000] vs v2 [200, 500, 1000]",
        "modify", "execution/risk_engine.py", "M10",
        "Align exit slippage ladder to [200, 500, 1000] bps."
    ),
    (
        "RISK-11", "MATCH", "P0", "database/book.py", "490-530",
        "Idempotency: partial sale and exit keyed by intent_id; safe to replay after restart",
        "keep", "database/book.py", "M10",
        "Enforces intent idempotency."
    ),
    (
        "CB-01", "MATCH", "P0", "execution/breakers.py", "20-40",
        "3 consecutive losing closed trades (pnl_usd < 0) -> halt new entries for 7200s (2h)",
        "keep", "execution/risk_engine.py", "M10",
        "Consecutive loss circuit breaker halts entries."
    ),
    (
        "CB-02", "MATCH", "P0", "execution/breakers.py", "45-65",
        "Bankroll drawdown >= 10% within rolling 24h window -> freeze desk indefinitely until manual reset",
        "keep", "execution/risk_engine.py", "M10",
        "Drawdown circuit breaker freezes trading desk."
    ),
    (
        "CB-03", "MATCH", "P1", "database/book.py", "535-560",
        "Equity snapshots recorded every minute and after every fill",
        "keep", "database/book.py", "M10",
        "Periodic and event-driven bankroll equity snapshots."
    ),
    (
        "CB-04", "MATCH", "P0", "pipeline.py", "120-150",
        "Halt and freeze block ENTRIES only; monitoring and exits always run",
        "keep", "main.py", "M10",
        "Circuit breakers only restrict entry transitions."
    ),
    (
        "CB-05", "DIVERGENT", "P1", "execution/supervisor.py", "10-40",
        "Supervisor monitors heartbeats but uses un-injected time.time() and lacks auto-restart logic with max 3 attempts",
        "modify", "main.py", "M12",
        "Refactor supervisor with injected clock and bounded task restart logic."
    ),
    (
        "CB-06", "PARTIAL", "P1", "main.py", "43-70",
        "Graceful shutdown handles exit, but lacks signal handler registration via loop.add_signal_handler and queue draining",
        "modify", "main.py", "M12",
        "Add signal handlers, queue draining, and 10s grace timeout."
    ),
    (
        "CB-07", "MATCH", "P0", "execution/executor.py", "50-130",
        "Paper mode simulates fills at market +/- 1%, accounts for gas, uses PaperBroker",
        "keep", "execution/paper.py", "M12",
        "Deterministic paper execution."
    ),
    (
        "TG-01", "PARTIAL", "P1", "execution/telegram.py", "10-25",
        "Telegram cards implemented, but format and explorer links need exact alignment with brief §10",
        "modify", "alerts/telegram.py", "M11",
        "Align 5 alert card formats and escaping with brief §10."
    ),
    (
        "TG-02", "MATCH", "P1", "execution/telegram.py", "10-25",
        "Async queue with single worker, backoff retry, honors retry_after on 429, truncates under 4096 chars",
        "keep", "alerts/telegram.py", "M11",
        "Queue-based non-blocking alert sender."
    ),
    (
        "TG-03", "MATCH", "P2", "execution/telegram.py", "10-25",
        "In paper mode every alert message prefixed with [PAPER]",
        "keep", "alerts/telegram.py", "M11",
        "Prefixes alerts with [PAPER] when in paper mode."
    ),
    (
        "TG-04", "MATCH", "P2", "execution/telegram.py", "10-25",
        "Missing bot token or chat ID disables alerts gracefully with a single warning log",
        "keep", "alerts/telegram.py", "M11",
        "Graceful degradation when Telegram credentials absent."
    ),
    (
        "GEN-01", "PARTIAL", "P1", "pyproject.toml", "36-52",
        "Type annotations exist across repo, but mypy baseline has 8 errors in 7 files",
        "modify", "pyproject.toml", "M13",
        "Fix remaining 8 typing errors to achieve strict mypy compliance."
    ),
    (
        "GEN-02", "PARTIAL", "P2", "pyproject.toml", "30-35",
        "Ruff configured, but baseline has 21 import sorting/placement errors (E402)",
        "modify", "pyproject.toml", "M13",
        "Fix import violations in test files and update ruff config."
    ),
    (
        "GEN-03", "DIVERGENT", "P1", "main.py", "60-70",
        "Legacy uses asyncio.run/gather instead of asyncio.TaskGroup and signal handlers",
        "modify", "main.py", "M12",
        "Restructure orchestration using asyncio.TaskGroup."
    ),
    (
        "GEN-04", "MATCH", "P1", "utils/logging.py", "10-118",
        "JSON logging with a redaction filter for secrets and sensitive values",
        "keep", "utils/logging.py", "M1",
        "Structured JSON logger with regex-based redaction."
    ),
    (
        "GEN-05", "MATCH", "P1", "config.py", "456-520",
        "Config loader validates YAML and environment overrides via Pydantic; exits non-zero on error",
        "keep", "config.py", "M1",
        "Strict Pydantic config validation with clear error aggregation."
    ),
    (
        "GEN-06", "DIVERGENT", "P1", "main.py", "27-60",
        "CLI flags in legacy differ from brief (--selfcheck vs --selftest, missing --max-cycles, --flatten-on-exit)",
        "modify", "main.py", "M12",
        "Update CLI flags to match v2 brief specification."
    ),
    (
        "GEN-07", "PARTIAL", "P2", "README.md", "1-35",
        "README.md exists but is concise; lacks full architecture diagram, runbook, and alert guide",
        "modify", "README.md", "M13",
        "Expand README with architecture diagram, reference, and operational guide."
    ),
    (
        "GEN-08", "DIVERGENT", "P2", "requirements.txt", "1-11",
        "requirements.txt uses range/floor bounds rather than exact == pins",
        "modify", "requirements.txt", "M13",
        "Produce exact pinned requirements.txt via pip freeze."
    ),
    (
        "GEN-10", "PARTIAL", "P1", "pyproject.toml", "20-28",
        "Unit tests use fakes and recorded data, but pytest-socket is not yet enforced in test configuration",
        "modify", "pyproject.toml", "M13",
        "Enforce pytest-socket in pytest runner configuration."
    ),
]

# Write gap_matrix.csv
COLUMNS = [
    "id", "status", "severity", "legacy_file", "legacy_lines", "evidence",
    "action", "v2_target", "milestone", "closed_by", "notes",
]

matrix_rows = []
for row in matrix_data:
    rid, status, sev, leg_file, leg_lines, evid, act, v2_t, ms, notes = row
    matrix_rows.append({
        "id": rid,
        "status": status,
        "severity": sev,
        "legacy_file": leg_file,
        "legacy_lines": leg_lines,
        "evidence": evid,
        "action": act,
        "v2_target": v2_t,
        "milestone": ms,
        "closed_by": "",
        "notes": notes,
    })

with open("migration/gap_matrix.csv", "w", encoding="utf-8", newline="") as f:
    writer = csv.DictWriter(f, fieldnames=COLUMNS)
    writer.writeheader()
    writer.writerows(matrix_rows)

print(f"Wrote {len(matrix_rows)} rows to migration/gap_matrix.csv")

# Defects CSV (issues found in legacy not named by requirement ID)
defects_data = [
    ("DEF-01", "P0", "execution/solana.py", "80-115", "Jupiter v6 quote URL is deprecated and will fail in production", "M9", "OPEN"),
    ("DEF-02", "P1", "execution/supervisor.py", "21-34", "Supervisor uses time.time() directly violating domain trap T2 (un-injected clock)", "M12", "OPEN"),
    ("DEF-03", "P1", "judge.py", "254-271", "Type comparison overlap in volume shape evaluation causing mypy errors", "M7", "OPEN"),
    ("DEF-04", "P1", "security/holders.py", "165", "Function declared CheckResult returns Any causing mypy error", "M5", "OPEN"),
    ("DEF-05", "P1", "ingestion/clients.py", "44", "Function declared list[dict[str, Any]] returns Any causing mypy error", "M3", "OPEN"),
    ("DEF-06", "P1", "social/cocoon.py", "75", "Function declared SocialResult returns Any causing mypy error", "M6", "OPEN"),
    ("DEF-07", "P1", "utils/http.py", "23", "Function declared float returns Any causing mypy error", "M1", "OPEN"),
    ("DEF-08", "P1", "pipeline.py", "421", "Function declared ExecutionResult returns Any causing mypy error", "M12", "OPEN"),
    ("DEF-09", "P2", "simulate.py", "18", "Generic dict missing type arguments", "M13", "OPEN"),
    ("DEF-10", "P2", "tests/test_evm_adapter.py", "13-36", "Module level imports not at top of file (E402)", "M13", "OPEN"),
    ("DEF-11", "P2", "tests/test_solana_adapter.py", "13-44", "Module level imports not at top of file (E402)", "M13", "OPEN"),
    ("DEF-12", "P1", "config.yaml", "4", "Live confirm string is I_ACCEPT_REAL_FUND_RISK instead of brief I_ACCEPT_REAL_FUNDS_RISK", "M1", "OPEN"),
    ("DEF-13", "P1", "requirements.txt", "9", "tenacity declared as dependency but never imported", "M13", "OPEN"),
]

with open("migration/defects.csv", "w", encoding="utf-8", newline="") as f:
    writer = csv.DictWriter(f, fieldnames=["id", "severity", "file", "lines", "description", "fix_milestone", "status"])
    writer.writeheader()
    for row in defects_data:
        writer.writerow({
            "id": row[0], "severity": row[1], "file": row[2], "lines": row[3],
            "description": row[4], "fix_milestone": row[5], "status": row[6]
        })

print(f"Wrote {len(defects_data)} rows to migration/defects.csv")

# Legacy Extras CSV
extras_data = [
    ("dashboard.py", "dashboard.py", "flag", "Terminal/web status dashboard; keep optional behind CLI flag"),
    ("simulate.py", "simulate.py", "keep", "Deterministic offline simulation runner; valuable for pipeline testing"),
    ("pipeline.py", "pipeline.py", "modify", "Monolithic pipeline; converge with main.py orchestrator"),
    ("position_event table", "database/db.py:62-72", "keep", "Audit log table in database; harmless additive schema"),
    ("candidate_log table", "database/db.py:103-113", "keep", "Audit log of evaluated candidates; helpful for debugging"),
    ("execution_fill table", "database/db.py:144-158", "keep", "Fill accounting log; helpful for post-trade forensic checks"),
    ("execution_cost table", "database/db.py:160-170", "keep", "Gas and fee accounting log; helpful for cost analysis"),
]

with open("migration/legacy_extras.csv", "w", encoding="utf-8", newline="") as f:
    writer = csv.DictWriter(f, fieldnames=["feature", "location", "decision", "reason"])
    writer.writeheader()
    for row in extras_data:
        writer.writerow({"feature": row[0], "location": row[1], "decision": row[2], "reason": row[3]})

print(f"Wrote {len(extras_data)} rows to migration/legacy_extras.csv")
