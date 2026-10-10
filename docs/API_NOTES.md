# API Notes and Endpoint Specifications

Verified external API specifications, host boundaries, rate limits, and payload schemas for Project Aegis (v2).
Captured Date: 2026-10-10
All fixtures saved under `tests/fixtures/`.

---

## 1. GeckoTerminal API (v2)

- **Documentation:** `https://www.geckoterminal.com/dex-api`
- **Base URL:** `https://api.geckoterminal.com/api/v2`
- **Endpoints Used:**
  - `GET /networks/{network}/new_pools?include=base_token`
- **Rate Limits:** Public tier ~10-30 req/min. Aegis config enforces `8 calls/minute` to guarantee no HTTP 429 throttling.
- **Key Response Fields:**
  - `data[].attributes.address`: Pool address
  - `data[].attributes.name`: Pool display name (e.g. `TOKEN / SOL`)
  - `data[].attributes.pool_created_at`: ISO timestamp of pool creation
  - `data[].attributes.reserve_in_usd`: Liquidity in USD
  - `data[].attributes.volume_usd.m5`, `.h1`, `.h24`: Multi-timeframe volume
  - `data[].attributes.transactions.m5.buys`, `.sells`: 5-minute transaction breakdown
  - `data[].relationships.base_token.data.id`: Base token contract identifier
- **Fixture:** `tests/fixtures/geckoterminal_new_pools.json`

---

## 2. DexScreener API

- **Documentation:** `https://docs.dexscreener.com/api/reference`
- **Base URL:** `https://api.dexscreener.com`
- **Endpoints Used:**
  - `GET /token-profiles/latest/v1`: Returns array of recently updated token profiles (socials, descriptions). *Note: Does not contain pool liquidity or volume.*
  - `GET /tokens/v1/{chainId}/{tokenAddresses}`: Batch pair lookup (up to 30 addresses comma-separated).
  - `GET /latest/dex/pairs/{chainId}/{pairAddresses}`: Direct pair price and liquidity queries.
- **Rate Limits:** 30 profile calls/min; 120 pair calls/min.
- **Key Response Fields:**
  - `pairs[].pairAddress`: Pool address
  - `pairs[].baseToken.address`: Token address
  - `pairs[].priceUsd`: Current USD price
  - `pairs[].liquidity.usd`: Pool liquidity in USD
  - `pairs[].txns.h1.buys`, `.sells`: 1-hour transaction counts
  - `pairs[].info.socials`: Array of social profiles (`type`, `url`)
  - `pairs[].pairCreatedAt`: Epoch milliseconds of pair creation
- **Fixtures:** `tests/fixtures/dexscreener_profiles.json`, `tests/fixtures/dexscreener_pairs.json`, `tests/fixtures/dexscreener_tokens_batch.json`

---

## 3. Jupiter Swap API (v1 / Metis)

- **Documentation:** `https://station.jup.ag/docs/apis/swap-api`
- **Base URL:** `https://api.jup.ag/swap/v1`
- **Status:** **MIGRATED from legacy.** `quote-api.jup.ag/v6` is deprecated. Metis Swap API v1 on `api.jup.ag` is the current standard.
- **Endpoints Used:**
  - `GET /quote`: Fetch swap quote with route plan, slippage, and price impact.
  - `POST /swap`: Build versioned serialized transaction from quote response.
- **Query Parameters (`/quote`):**
  - `inputMint`: Source token mint
  - `outputMint`: Destination token mint
  - `amount`: Integer amount in base units (lamports / atomic units)
  - `slippageBps`: Slippage tolerance in basis points (e.g. `200` for 2.0%)
- **Key Response Fields:**
  - `outAmount`: Expected output atomic units
  - `otherAmountThreshold`: Minimum output units honoring slippage
  - `priceImpactPct`: Estimated price impact percentage
  - `routePlan`: Executing AMM route steps
- **Fixture:** `tests/fixtures/jupiter_quote_v1.json`

---

## 4. Jito Block Engine

- **Documentation:** `https://docs.jito.wtf/`
- **Base URL:** `https://mainnet.block-engine.jito.wtf`
- **Status:** Active. Provides MEV-resistant private bundle submission to Solana validators.
- **Endpoints Used:**
  - `POST /api/v1/bundles` (JSON-RPC method `sendBundle`)
- **Key Parameters:**
  - `params`: Array containing list of base58-encoded signed versioned transactions.
- **Verification Rule:** Buy transactions must always be submitted via Jito bundle and never fall back to public RPC broadcast (`ERR-02`).
- **Fixture:** `tests/fixtures/jito_bundle_response.json`

---

## 5. GoPlus Token Security API

- **Documentation:** `https://docs.gopluslabs.io/`
- **Base URL:** `https://api.gopluslabs.io/api/v1`
- **Endpoints Used:**
  - `GET /token_security/{chainId}?contract_addresses={address}` (Chains: `8453` for Base, `56` for BSC)
- **Key Fatal Flags Checked:**
  - `is_honeypot == "1"`
  - `cannot_buy == "1"`, `cannot_sell_all == "1"`
  - `buy_tax > 0.05`, `sell_tax > 0.05`
  - `transfer_pausable == "1"`
  - `is_open_source == "0"`
- **Fixture:** `tests/fixtures/goplus_token_security.json`

---

## 6. Honeypot.is API

- **Documentation:** `https://honeypot.is/`
- **Base URL:** `https://api.honeypot.is`
- **Endpoints Used:**
  - `GET /v2/IsHoneypot?address={address}&chainID={chainId}`
- **Key Response Fields:**
  - `honeypotResult.isHoneypot`: Boolean simulation result
  - `simulationResult.buyTax`, `.sellTax`: Simulated real transaction tax rates
- **Fixture:** `tests/fixtures/honeypot_response.json`

---

## 7. Telegram Bot API

- **Documentation:** `https://core.telegram.org/bots/api`
- **Base URL:** `https://api.telegram.org/bot{token}`
- **Endpoints Used:**
  - `GET /getMe`: Verify bot credentials and connectivity.
  - `POST /sendMessage`: Asynchronous alert delivery with `parse_mode="HTML"`.
- **Formatting Requirement:** All dynamic user/market strings must be escaped with `html.escape` to prevent tag injection (`TG-01`).
- **Fixture:** `tests/fixtures/telegram_getme.json`

---

## 8. X / Twitter API (v2)

- **Documentation:** `https://developer.x.com/en/docs/x-api`
- **Base URL:** `https://api.x.com/2`
- **Endpoints Used:**
  - `GET /users/by/username/{username}?user.fields=created_at,public_metrics,entities,verified`
- **Key Response Fields:**
  - `data.created_at`: Account registration timestamp
  - `data.public_metrics.followers_count`, `following_count`, `tweet_count`: Account activity metrics
  - `data.entities.url.urls`: Pinned or linked homepage domain
- **Fixture:** `tests/fixtures/x_user_profile.json`

---

## 9. LLM Model (OpenAI API)

- **Documentation:** `https://platform.openai.com/docs/api-reference`
- **Target Model:** `gpt-4o-mini` (or user-specified via `LLM_MODEL`)
- **Key Parameters:**
  - `temperature: 0.0`
  - `max_tokens: 200`
  - `timeout: 1.2` seconds (enforced via client timeout)
- **Local Verification:** The LLM's own `pass_verdict` is never trusted; `JudgeVerdict` is recalculated locally from the numeric probabilities (`S4-04`).
