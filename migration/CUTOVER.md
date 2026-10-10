# Aegis v1 → v2 Cutover Runbook

This runbook guides the human operator through the deployment and cutover of Project Aegis from v1 to v2.

> [!IMPORTANT]
> **Operator Autonomous Policy:** Antigravity does not execute live migration on production databases autonomously. This runbook is intended for the human desk operator.

---

## 1. Pre-Cutover Checklist

Before executing the cutover:
1. Ensure the trading desk is stopped or halted:
   ```bash
   pkill -f "python.*main.py" || true
   ```
2. Verify there are no open positions:
   ```bash
   sqlite3 data/aegis.db "SELECT count(*) FROM active_position;"
   ```
   *Expected output: `0`*. If an open position exists, either let the legacy engine close it naturally or manually flatten before cutover.
3. Checkpoint the SQLite WAL journal:
   ```bash
   sqlite3 data/aegis.db "PRAGMA wal_checkpoint(TRUNCATE);"
   ```

---

## 2. Database Migration Steps

1. **Dry-Run Preview:**
   Execute the migration script in dry-run mode to verify table schemas without modifying disk:
   ```bash
   python scripts/migrate_db_v1_to_v2.py --db data/aegis.db --dry-run
   ```
2. **Execute Live Migration:**
   Run the migration. A backup `data/aegis.db.v1.bak` will be created automatically before modifications are written:
   ```bash
   python scripts/migrate_db_v1_to_v2.py --db data/aegis.db
   ```
3. **Verify Integrity & Schema Version:**
   ```bash
   sqlite3 data/aegis.db "PRAGMA user_version; PRAGMA integrity_check;"
   ```
   *Expected output: `3` and `ok`*.

---

## 3. Environment & Configuration Updates

1. **Review `config.yaml`:**
   Ensure default values align with your risk tolerances (`max_position_usd: 100.0`, `min_position_usd: 5.0`).
2. **Update Environment Variables:**
   If preparing for live trading in the future, note that the live opt-in token has been updated to:
   ```bash
   export LIVE_TRADING_CONFIRM="I_ACCEPT_REAL_FUNDS_RISK"
   ```
   *(Note plural `FUNDS`)*.
3. **Execute System Self-Test:**
   Verify RPC connectivity, model latency, and Telegram credentials:
   ```bash
   python main.py --selftest
   ```
   *Must exit code `0`*.

---

## 4. Paper Soak Period

1. **Launch Single-Cycle Paper Verification:**
   ```bash
   python main.py --paper --once
   ```
2. **Launch Continuous Paper Soak:**
   Per `docs/GO_LIVE_CHECKLIST.md`, run in paper trading mode for at least 48 continuous hours (or minimum 100 discovery cycles):
   ```bash
   python main.py --paper
   ```
3. Review alert formatting on Telegram to ensure cards render with `[PAPER]` tag and valid transaction explorer links.

---

## 5. Live Trading Promotion

Only proceed after completing all checklist items in `docs/GO_LIVE_CHECKLIST.md`:
1. Start with minimum position size ($5.00 - $10.00).
2. Monitor first 3 round-trip trades.
3. Validate stop ratchets and slippage escalation ladder in live telemetry.
