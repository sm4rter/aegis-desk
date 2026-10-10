# Project Aegis: Security Findings & Credential Rotation Guide

## 1. Static Secrets Audit
A complete scan across all files, git history, test fixtures, and documentation was conducted using `scripts/check_secrets.sh` and regex auditing for base58/hex keys and auth tokens:
- **Result:** **PASSED (0 leaks).**
- No live private keys, production RPC endpoints, or active Telegram tokens are checked into the repository tree.
- All unit tests run strictly offline using mock credentials and fake addresses.

---

## 2. Operator Credential Rotation Runbook

Before deploying Project Aegis to live trading, the operator must provision and rotate the following credentials:

### A. Dedicated Trading Wallets
1. **Solana Hot Wallet (`WALLET_PRIVATE_KEY`):**
   - **Action:** Generate a fresh, isolated keypair specifically for Aegis trading.
   - **Warning:** NEVER use an existing multi-sig, treasury, or cold wallet.
   - **Bankroll Limit:** Fund with no more than the designated initial bankroll ($100 - $1,000 equivalent in SOL/USDC) plus gas reserve (minimum 0.05 SOL).
2. **EVM Hot Wallet (`EVM_WALLET_PRIVATE_KEY`):**
   - **Action:** Generate a dedicated private key for Base/BSC execution.
   - **Bankroll Limit:** Minimal initial allocation plus gas reserves (0.005 ETH for Base, 0.02 BNB for BSC).

### B. API Credentials & RPC Endpoints
3. **OpenAI API Key (`OPENAI_API_KEY`):**
   - **Action:** Create a dedicated project-scoped API key within the OpenAI console.
   - **Guardrail:** Configure monthly hard spending limits ($20 - $50) to prevent unexpected usage spikes.
4. **Telegram Bot Token (`TELEGRAM_BOT_TOKEN`):**
   - **Action:** Generate a new bot via `@BotFather`.
   - **Guardrail:** Ensure the bot does not have group admin privileges and only posts into your private chat / channel (`TELEGRAM_CHAT_ID`).
5. **Private RPC Endpoints (`SOLANA_RPC_URL`, `BASE_PRIVATE_RPC_URL`, etc.):**
   - **Action:** Provision dedicated authenticated RPC endpoints (e.g. Helius, QuickNode, Alchemy) with private transaction submission (Flashbots / Jito MEV protection).

### C. Live Mode Guardrail
6. **Confirmation Phrase:**
   - Enforce `LIVE_TRADING_CONFIRM="I_ACCEPT_REAL_FUNDS_RISK"` in production environment.
   - Default remains `PAPER_TRADING=true`.
