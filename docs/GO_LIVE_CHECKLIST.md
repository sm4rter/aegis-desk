# AEGIS Trading Desk - Go-Live Operator Checklist

Per Project Aegis v2 Brief §12 and §13: Before switching from paper mode (`paper_trading: true`) to live execution (`paper_trading: false`), the operator MUST systematically verify each criterion below.

## 1. Paper Trading Verification
- [ ] **14-Day Paper Soak**: At least 14 days of continuous paper trading reviewed with zero unhandled supervisor crashes.
- [ ] **Slippage Alignment**: Reviewed real pool execution against simulated fills at market +/- 1% to ensure paper models reflect reality.
- [ ] **Integrity Checks**: Confirmed `sqlite3 desk.db "PRAGMA integrity_check;"` consistently returns `ok`.
- [ ] **Database Snapshots**: Verified that equity snapshots run every minute and after every fill, recording accurate bankroll history.

## 2. Infrastructure & Credentials
- [ ] **Dedicated Wallet**: Dedicated hot wallet holding ONLY funds allocated to Project Aegis that the operator is willing to lose entirely.
- [ ] **Never Reused Keys**: Private keys are dedicated to this desk and never used for personal accounts or cold storage.
- [ ] **Paid / Private RPCs**: Solana and EVM (Base/BSC) nodes configured with dedicated, low-latency, private RPC providers (never public rate-limited endpoints).
- [ ] **Jito Bundle Verification**: Verified on Solana devnet/small test transactions that Jito bundles land and tips are processed properly.
- [ ] **Telegram Bot & Channel**: Dedicated Telegram bot token and chat ID configured; verified with `python main.py --selftest`.

## 3. Risk Controls & Circuit Breakers
- [ ] **Dual Opt-In Confirmation**: Confirmed that `LIVE_TRADING_CONFIRM` environment variable matches `I_ACCEPT_REAL_FUNDS_RISK`.
- [ ] **Micro Initial Sizing**: For initial live rollout, set `max_position_usd: 5.0` to `10.0` to verify live fill mechanics before scaling up.
- [ ] **Consecutive Loss Halts**: Breaker configured to halt for 2 hours upon 3 consecutive losses (`[CB-01]`).
- [ ] **Rolling Drawdown Freeze**: 10% 24h bankroll drawdown freeze enabled (`[CB-02]`), cleared only via `python main.py --reset-freeze`.
- [ ] **Native Reserves**: Native gas reserves preserved ($150 native gas floor) so exit transactions are never blocked by gas exhaustion.

## 4. Operational Readiness Runbook
- [ ] **Full Selftest Green**: `python main.py --selftest` returns exit code 0 across config, DB, APIs, RPCs, LLM, and Telegram.
- [ ] **Shutdown Drill**: Operator has tested `Ctrl+C` (SIGINT/SIGTERM) to confirm open position persistence and alert delivery.
- [ ] **Emergency Flatten Drill**: Operator knows how to use `python main.py --flatten-on-exit` to liquidate open positions upon shutdown.
- [ ] **Emergency Freeze Reset Drill**: Operator knows the confirmation phrase `I_CONFIRM_RESET_FREEZE` to reset persistent freezes.
