# Trading Behavior Changes (v1 → v2)

This document details every change between Aegis v1 and v2 that alters automated trading behavior, candidate selection, sizing, or risk management. The operator should review this before authorizing cutover.

---

## 1. Candidate Scoring & Flow Component (`scoring/picker.py`)

### Change: `flow_saturation_ratio` lowered from `0.50` to `0.25`
- **Legacy Behavior:** `vol_liq_ratio_cap = 0.5`. Flow score reached 10.0 only when 5-minute volume equaled 50% of the pool's entire liquidity.
- **v2 Behavior:** `flow_saturation_ratio = 0.25`. Flow score reaches 10.0 when 5-minute volume equals 25% of pool liquidity (`min(10.0, (vol_5m / liq) / 0.25 * 10)`).
- **Trading Impact:** Early microcap breakouts with rapid 5-minute volume spikes will score higher on flow momentum, enabling earlier detection of true breakout candidates.

---

## 2. Bankroll Sizing & Reserve Floors (`execution/sizing.py` / `scoring/picker.py`)

### Change 1: `max_position_usd` lowered from `$250.00` to `$100.00`
- **Legacy Behavior:** Maximum allowed trade size was $250.
- **v2 Behavior:** Maximum allowed trade size is capped at $100.
- **Trading Impact:** Harder ceiling on dollar exposure per trade; protects bankroll in early stages.

### Change 2: `min_trade_usd` lowered from `$10.00` to `$5.00`
- **Legacy Behavior:** Sizing tickets below $10 were rejected.
- **v2 Behavior:** Sizing tickets down to $5 are permitted.
- **Trading Impact:** Allows smaller sizing for unverified social candidates (0.6x multiplier) or after reserve deductions without outright rejection.

### Change 3: Native Gas Reserve shifted from USD-based to exact Native Units
- **Legacy Behavior:** Checked `native_reserve_usd: $5.00`.
- **v2 Behavior:** Checked by chain: `solana: 0.05 SOL`, `base: 0.005 ETH`, `bsc: 0.02 BNB`.
- **Trading Impact:** Immune to short-term native token price volatility; guarantees that sufficient gas/lamports remain for emergency exits.

---

## 3. Exit Slippage Escalation Ladder (`execution/evm.py`, `execution/solana.py`)

### Change: Escalation Ladder tightened from `[300, 800, 1500, 3000]` bps to `[200, 500, 1000]` bps
- **Legacy Behavior:** After repeated failed exits, slippage widened up to 30% (3000 bps).
- **v2 Behavior:** Escalation uses 3 tiers: 200 bps (2%), 500 bps (5%), and 1000 bps (10%).
- **Trading Impact:** Dramatically reduces MEV sandwiching and excessive slippage loss on volatile exits. If an exit fails 3 times, public fallback or emergency breaker engages rather than donating 30% slippage to predatory searchers.

---

## 4. Solana Route Provider & Jupiter Endpoint (`execution/solana.py`)

### Change: Migration from legacy `quote-api.jup.ag/v6` to `api.jup.ag/swap/v1/quote`
- **Legacy Behavior:** Called deprecated v6 endpoint host on `quote-api.jup.ag`.
- **v2 Behavior:** Calls official Jupiter Swap API v1 on `api.jup.ag`.
- **Trading Impact:** Prevents impending silent API breakage; ensures reliable route quotes with proper response schema validation.

---

## 5. Candidate Scan Concurrency & Cycle Limits (`config.yaml`, `main.py`)

### Change 1: `max_candidates_per_cycle` increased from `12` to `40`
- **Legacy Behavior:** Evaluated at most 12 candidates per cycle.
- **v2 Behavior:** Processes up to 40 candidates across GeckoTerminal and DexScreener.
- **Trading Impact:** Wider screening funnel; fewer breakout pairs dropped due to cycle truncation.

### Change 2: `max_llm_calls_per_cycle` capped at `8` (was concurrency limit `5`)
- **Legacy Behavior:** No cycle-level call budget; concurrency was limited to 5.
- **v2 Behavior:** Candidates reaching Stage 4 are ranked by `volume_5m / liquidity` and capped at the top 8.
- **Trading Impact:** Predictable LLM token spend and bounded cycle execution duration (<30s).

---

## 6. Live Confirmation Opt-In Token (`config.py`)

### Change: Env Token updated to `LIVE_TRADING_CONFIRM=I_ACCEPT_REAL_FUNDS_RISK`
- **Legacy Behavior:** Looked for `AEGIS_LIVE_CONFIRM=I_ACCEPT_REAL_FUND_RISK` (singular "FUND").
- **v2 Behavior:** Enforces exact brief string `LIVE_TRADING_CONFIRM=I_ACCEPT_REAL_FUNDS_RISK` (plural "FUNDS").
- **Trading Impact:** Process will refuse to start in live mode unless the updated variable is configured. Paper mode continues to be the default.
