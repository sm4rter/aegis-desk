# AEGIS Trading Desk v2

Project Aegis is a high-conviction automated trading desk designed for decentralized liquidity pools across Solana, Base, and BSC, emphasizing capital protection, fail-closed safety, deterministic state machines, and rigorous circuit breakers.

---

## 1. Architecture Overview

```mermaid
flowchart TD
    subgraph Ingestion ["Stage 0: Ingestion & Deduplication"]
        GT[GeckoTerminal API] --> Ingest[Concurrent Ingestion]
        DS[DexScreener API] --> Ingest
        Ingest --> Merge[Pool Merge & Discrepancy Check]
        Merge --> Dedup[Bench Lookup & Dedup]
    end

    subgraph Filters ["Stage 1 & 2: Gatekeeping"]
        Dedup --> Arith[Arithmetic Filters<br/>Age, Liq, Vol, MCap, Sells]
        Arith --> Security[Chain Security<br/>Mint/Freeze, Holders, Honeypot]
    end

    subgraph SocialCocoon ["Stage 3: Social Cocoon"]
        Security --> Cocoon[Cocoon Heuristics<br/>Handles, Age, Effort Score]
    end

    subgraph Brain ["Stage 4 & 5: Brain & Scoring"]
        Cocoon --> Judge[LLM Judge<br/>Hard Rubric, Injection Defense]
        Judge --> Picker[Composite Scoring<br/>Weights 0.35/0.35/0.30]
    end

    subgraph Execution ["Stage 6: Sizing & Broker"]
        Picker --> Sizer[Sizing & Preflight<br/>1.5% Bankroll, $100 Cap]
        Sizer --> Reserve[Atomic Book Reservation]
        Reserve --> Broker[Broker / PaperBroker<br/>Jupiter Swap v1 / UniswapV2]
    end

    subgraph Monitoring ["Resilience & Exit"]
        Broker --> RiskEngine[Risk Engine & Breakers<br/>Stops, TP2 Moonbag, Ladder]
        RiskEngine --> Alerts[Telegram Alerts<br/>5 HTML Card Types]
        RiskEngine --> Supervisor[Supervisor<br/>Bounded Restarts, Signals]
    end
```

---

## 2. Setup & Installation

### Requirements
- Python 3.11+
- Virtual environment (`.venv`)
- SQLite 3.35+ with WAL mode support

### Quickstart
```bash
# 1. Clone & activate virtual environment
python3 -m venv .venv
source .venv/bin/activate

# 2. Install pinned dependencies
pip install -r requirements.txt
pip install -r requirements-dev.txt

# 3. Interactive credential onboarding
python main.py setup

# 4. See the full agent decision path without API keys
python main.py demo

# 5. Verify system readiness
python main.py selfcheck
```

`setup` writes a local `.env` with restrictive permissions. Secrets are masked during input and are not echoed back. If no LLM key is provided, `python main.py --paper` automatically runs demo mode instead of looping on `No judge configured`.

For the full decision map, see [`docs/WALKTHROUGH.md`](docs/WALKTHROUGH.md).

---

## 3. Configuration Reference (`config.yaml`)

| Section | Parameter | Default | Description |
|---|---|---|---|
| `mode` | `paper_trading` | `true` | When true, simulates fills at market +/- 1% without private keys |
| `mode` | `live_confirm_value` | `I_ACCEPT_REAL_FUNDS_RISK` | Required phrase in `LIVE_TRADING_CONFIRM` env var for live mode |
| `runtime` | `networks` | `[solana, base, bsc]` | Active trading networks |
| `runtime` | `scan_interval_seconds` | `30` | Cadence between discovery scanning cycles |
| `runtime` | `db_path` | `desk.db` | Path to persistent SQLite book and history |
| `filters` | `min_liquidity_usd` | `12000` | Minimum pool liquidity threshold |
| `filters` | `min_volume_24h_usd` | `40000` | Minimum 24h trading volume threshold |
| `risk` | `position_size_pct_of_bankroll` | `1.5` | Sizing fraction of current bankroll |
| `risk` | `max_position_usd` | `100.0` | Maximum single position size in USD |
| `risk` | `min_position_usd` | `5.0` | Minimum allocation floor |
| `risk` | `initial_stop_pct` | `15.0` | Initial hard stop-loss threshold |
| `risk` | `breakeven_trigger_pct` | `20.0` | Profit trigger to ratchet stop to +2% breakeven |
| `risk` | `tp2_trigger_pct` | `100.0` | Profit trigger to sell 50% and engage moonbag |

---

## 4. Runbook & CLI Commands

### Interactive Onboarding
```bash
python main.py setup
```

Configures:
- OpenAI/OpenRouter/custom OpenAI-compatible judge credentials;
- optional Telegram alerts;
- optional private Solana/Base/BSC RPC endpoints.

### Decision Walkthrough / Demo Mode
```bash
python main.py demo
```

Runs the real pipeline, sizing, book, paper broker, and risk engine against deterministic scripted data. It narrates every rejection, pick, entry, stop ratchet, TP2 partial exit, moonbag trail, and final trade close.

### Web Observability Dashboard
Launch the real-time dark dashboard:
```bash
python main.py dashboard
```
Open **http://127.0.0.1:8765** in any browser.
- **Read-Only SQLite (`file:desk.db?mode=ro`):** Polling the UI will never lock the active database or conflict with trading operations.
- **Real-Time Desk Heartbeat:** Live running status, cycle count, and active position telemetry.
- **Manual Scan Trigger:** Run on-demand pool discovery against GeckoTerminal and DexScreener via the "Run Scan" button (`/api/scan`).
- **Accounting & Funnel:** Visualizes closed trades, win/loss rates, net PnL, equity curves, and rejection funnels.

### Paper Trading Mode (Default)
Run single scan cycle:
```bash
python main.py --paper --once
```

Run bounded scan cycles:
```bash
python main.py --paper --max-cycles 10
```

Run continuous desk process:
```bash
python main.py --paper
```

### Readiness Selftest
Run comprehensive component diagnostic:
```bash
python main.py --selftest
```
Outputs status of Configuration, Database integrity, API connectivity, RPC health, LLM model reachability, and Telegram bot verification.

### Circuit Breaker Reset
If rolling 24h drawdown hits >= 10%, desk enters persistent freeze (`[CB-02]`). Clear freeze with:
```bash
python main.py --reset-freeze
# When prompted, enter: I_CONFIRM_RESET_FREEZE
```

### Graceful Teardown & Flatten
Shut down gracefully while liquidating open positions:
```bash
python main.py --flatten-on-exit
```

---

## 5. Understanding Telegram Alerts (`alerts/telegram.py`)

All paper messages are prefixed with `[PAPER]` (`[TG-03]`).

1. 🎯 **CANDIDATE IDENTIFIED**:
   Sent when a discovered token passes arithmetic filters, chain security, social cocoon, and LLM judge with composite score >= 8.0. Includes token address, liquidity, volume, market cap, and DexScreener chart link.
2. 🚀 **BUY EXECUTED**:
   Sent upon entry fill confirmation. Displays entry price, position size, tokens acquired, and blockchain transaction explorer link.
3. 📈 **TRAILING STOP UPDATED**:
   Sent whenever dynamic risk engine ratchets stop-loss (initial -15% → +2% breakeven → +40% peak trail → +100% moonbag trail).
4. 💰 **TAKE PROFIT / EXIT**:
   Sent upon closing position (stop loss, time stop, trailing stop, TP2, liquidity collapse). Summarizes duration, net PnL ($ and %), and updated bankroll.
5. 🚨 **EMERGENCY ALERT**:
   Sent immediately on consecutive RPC failures, circuit breaker activation, supervisor task restarts, or execution rejections.
