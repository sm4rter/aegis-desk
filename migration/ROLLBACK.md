# Aegis v2 → v1 Rollback Runbook

This runbook guides the human operator through reverting Project Aegis from v2 back to the v1 legacy baseline in the event of an unexpected issue during deployment or paper soak.

---

## 1. Stop Aegis v2 Process

Immediately terminate any active running instances:
```bash
pkill -f "python.*main.py" || true
```

---

## 2. Restore Database from v1 Backup

Restore the SQLite database from the backup copy generated during the cutover:

### Option A: Using the Migration Script
```bash
python scripts/migrate_db_v1_to_v2.py --db data/aegis.db --rollback
```

### Option B: Manual Restoration
```bash
cp data/aegis.db.v1.bak data/aegis.db
rm -f data/aegis.db-wal data/aegis.db-shm
```

Verify database schema version and integrity:
```bash
sqlite3 data/aegis.db "PRAGMA user_version; PRAGMA integrity_check;"
```
*Expected output: version <= 2 and `ok`*.

---

## 3. Revert Codebase to Baseline

Check out the pre-v2 git tag created during Phase 0:
```bash
git checkout pre-v2-baseline
```
Or check out the legacy maintenance branch:
```bash
git checkout fix/m14-findings
```

---

## 4. Revert Environment Variables

Revert the live trading confirmation token if previously modified:
```bash
export AEGIS_LIVE_CONFIRM="I_ACCEPT_REAL_FUND_RISK"
unset LIVE_TRADING_CONFIRM
```

---

## 5. Verify Legacy Desk Operation

Run the legacy test suite or single-cycle scanner to confirm operational readiness:
```bash
pytest -q
python main.py --selfcheck
```
