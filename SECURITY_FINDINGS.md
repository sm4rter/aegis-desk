# Project Aegis: Security Findings & Credential Rotation Guide

See full details in [migration/SECURITY_FINDINGS.md](file:///Users/johan/Documents/moneybot/aegis_desk/migration/SECURITY_FINDINGS.md).

## Summary
- **Secrets Audit:** Clean (`scripts/check_secrets.sh` verified 0 leaks).
- **Offline Fixtures:** Enforced across all unit and parity tests.
- **Operator Rotation Actions:**
  1. Rotate / generate dedicated Solana & EVM trading wallet private keys.
  2. Provision scoped OpenAI API key with monthly budget limits.
  3. Create dedicated Telegram bot for private alerts.
  4. Ensure private RPC endpoints with MEV bundle protection (Jito / Flashbots).
  5. Enforce `LIVE_TRADING_CONFIRM="I_ACCEPT_REAL_FUNDS_RISK"` when activating live mode.
