# AEGIS: Public Provider and Chain-Adapter Contracts Discovery

**Document Version:** 1.0.0  
**Date of Observation:** 2026-10-06  
**Author:** AEGIS Protocol & Adapter Discovery Lane  
**Authoritative Reference:** `/Users/johan/Documents/moneybot/aegis_desk/SPEC.md`  
**Delivered Artifacts:** `reviews/provider_contracts_corrections.md`, `reviews/provider_contracts_corrections.json`

---

## 1. Executive Summary & Scope

This report provides independent, bounded provider and protocol contract discovery for the AEGIS build (specifically addressing milestones M4, M5, M9, M10). All investigations were conducted using public official documentation, OpenAPI/Swagger specifications, and public read-only HTTP probes without API keys or private credentials.

### Critical Findings Summary
1. **Jupiter Legacy Endpoint Sunset:** The configured default URL `https://quote-api.jup.ag/v6` is **UNAVAILABLE** (DNS NXDOMAIN / lookup failure). Jupiter has consolidated its APIs under `https://lite-api.jup.ag/swap/v1` (free public tier) and `https://api.jup.ag/swap/v1` (paid tier requiring `x-api-key`). In accordance with SPEC §8.4 `[[E-SOL-QUOTE]]`, the default configuration must not be silently mutated; self-check routines must detect this endpoint failure honestly and block entry until an operational endpoint or fixture is supplied.
2. **Solana Public RPC Throttling:** The public cluster `https://api.mainnet-beta.solana.com` returns immediate `HTTP 429 Too Many Requests` to unauthenticated traffic. Build-time tests must use isolated fakes and fixtures.
3. **Solana Owner-Level Holder Rug Detection:** Solana's native RPC `getTokenLargestAccounts` returns at most the top 20 token accounts—not wallet owners.[2] Because a single owner can distribute balances across arbitrary accounts, sampling the top 20 accounts does not guarantee complete owner concentration. In accordance with `[[S2-HOLDERS-COVERAGE]]`, complete RPC account enumeration or an indexed provider (e.g. Helius/Birdeye) is required for complete distribution; when completeness cannot be established, the system must return transient `data_unavailable`.
4. **DexScreener Ingestion Characteristics:** DexScreener's `/token-profiles/latest/v1` returns community metadata only; pool metrics, creation timestamps (`pairCreatedAt`), liquidity, and volume require secondary resolution via `/tokens/v1/{chainId}/{addresses}` (max 30 addresses per batch). `pairCreatedAt` is encoded as integer milliseconds since epoch and must be converted to seconds or timezone-aware UTC datetime.
5. **EVM Security Tax Normalization:** GoPlus returns buy/sell taxes as decimal ratio strings in `[0, 1]` (e.g. `"0.05"` for 5%), whereas Honeypot.is returns taxes as numeric percentages in `[0, 100]` (e.g. `5.0` for 5%). The M5 security adapter must normalize both to Decimal ratios before applying `max_buy_tax` / `max_sell_tax` thresholds.
6. **Jito Block Engine Tip Discovery:** Public JSON-RPC `getTipAccounts` at `https://mainnet.block-engine.jito.wtf/api/v1/bundles` operates without authentication and returns 8 active tip accounts.

---

## 2. Detailed Contract Analysis

### 2.1 GeckoTerminal API v2

* **Official Documentation:** `https://api.geckoterminal.com/docs/index.html`
* **OpenAPI/Swagger Spec:** `https://api.geckoterminal.com/docs/v2/swagger.json`
* **Base URL:** `https://api.geckoterminal.com/api/v2`
* **Authentication:** None required for public tier. (CoinGecko Demo/Pro API keys supported via `x-cg-demo-api-key` / `x-cg-pro-api-key` headers).
* **Rate Limits:** Public API docs state ~10-30 requests/minute (HTTP 429 on exhaustion). Configured in AEGIS at `geckoterminal: 25` req/min.
* **Network Identifiers:**
  * Solana: `solana`
  * Base: `base`
  * BSC: `bsc`
* **Tested Endpoints & Observed Status (2026-10-06):**
  * `GET /networks/{network}/new_pools?page={page}`: HTTP 200 (returns 20 pools per page).
  * `GET /networks/{network}/trending_pools`: HTTP 200 (returns 20 pools per page).
  * `GET /networks/{network}/pools?sort=h24_volume_usd_desc`: HTTP 200 (returns top-volume pools).
* **Schema & Attribute Contracts:**
  * Response envelope: JSON:API standard format (`data: list[Resource]`, `included: list[Resource]`).
  * `id`: Pool ID in format `{network}_{pool_address}`.
  * `relationships.base_token.data.id`: Token ID formatted as `{network}_{token_address}` (e.g. `solana_7wur...`). M4 parser must strip `{network}_` prefix to extract canonical token address.
  * `attributes.pool_created_at`: ISO 8601 UTC string (e.g. `"2026-10-06T21:50:05Z"`). Parser must validate timezone and reject future timestamps (`[[S1-UNITS]]`).
  * `attributes.base_token_price_usd`: String representation of decimal number or `null`.
  * `attributes.reserve_in_usd`: String representation of decimal liquidity or `null`.
  * `attributes.volume_usd`: Dictionary with keys `['m5', 'm15', 'm30', 'h1', 'h6', 'h24']` mapped to string decimals or `null`.
  * `attributes.transactions`: Dictionary with keys `['m5', 'm15', 'm30', 'h1', 'h6', 'h24']` mapped to nested objects `{ 'buys': int, 'sells': int, 'buyers': int, 'sellers': int }`.
* **Failure Modes:**
  * `429 Too Many Requests`: Trigger rate limit backoff.
  * `404 Not Found`: Network or pool does not exist.
  * Incomplete attributes: When `base_token_price_usd` or `reserve_in_usd` is null, record `data_unavailable`.
* **SPEC Markers:** `[[S0-SOURCES]]`, `[[S1-PROVENANCE]]`, `[[S1-UNITS]]`, `[[S1-REQUIRED]]`.

---

### 2.2 DexScreener API

* **Official Documentation:** `https://docs.dexscreener.com`
* **Base URL:** `https://api.dexscreener.com`
* **Authentication:** None. Completely free public read-only service.
* **Rate Limits:**
  * Profiles/Boosts: 60 requests/minute.
  * Token/Pair lookups: 300 requests/minute.
  * AEGIS config: `dexscreener_profiles: 50`, `dexscreener_tokens: 240`.
* **Tested Endpoints & Observed Status (2026-10-06):**
  * `GET /token-profiles/latest/v1`: HTTP 200 (returns list of 30 token profile objects).
  * `GET /tokens/v1/{chainId}/{tokenAddresses}`: HTTP 200 (batch query of up to 30 addresses; returns list of pair objects).
  * `GET /latest/dex/tokens/{tokenAddresses}`: HTTP 200 (multi-chain fallback; returns `{ "schemaVersion": "...", "pairs": [...] }`).
* **Schema & Attribute Contracts:**
  * Profiles endpoint returns: `[{ "url": str, "chainId": str, "tokenAddress": str, "icon": str, "header": str, "description": str, "links": [{ "type": str, "url": str }] }]`.
  * *Critical:* Profiles contain NO pricing, liquidity, volume, or creation timestamps. M4 must batch discovered addresses and query token endpoints.
  * Pairs response fields:
    * `pairCreatedAt`: **Integer milliseconds** since unix epoch (e.g. `1750324683000`). M4 must divide by 1000 to convert to seconds before computing pool age.
    * `priceUsd`: String decimal (e.g. `"0.000123"`).
    * `liquidity`: Object `{ "usd": float, "base": float, "quote": float }`.
    * `volume`: Object `{ "m5": float, "h1": float, "h6": float, "h24": float }`.
    * `txns`: Object `{ "m5": { "buys": int, "sells": int }, "h1": ..., "h24": ... }`.
    * `priceChange`: Object `{ "m5": float, "h1": float, "h6": float, "h24": float }` representing percentage changes.
* **Failure Modes:**
  * Empty `pairs` list: Token not found or no indexed liquidity.
  * Mixed response envelopes: `/tokens/v1/...` returns a bare list, while `/latest/dex/tokens/...` wraps in a dictionary with key `pairs`. M4 must normalize both forms.
* **SPEC Markers:** `[[S0-SOURCES]]`, `[[S1-PROVENANCE]]`, `[[S1-UNITS]]`, `[[S1-REQUIRED]]`.

---

### 2.3 GoPlus Security API & Honeypot.is API

#### A. GoPlus Security API
* **Official Documentation:** `https://docs.gopluslabs.io/reference/tokensecurityusingget_1`
* **Base URL:** `https://api.gopluslabs.io/api/v1`
* **Authentication:** Public tier functions without authentication; optional Bearer token supported.
* **Rate Limits:** SPEC config: 30 requests/minute.
* **Supported Chains in AEGIS:** Base (`8453`), BSC (`56`).
* **Endpoint:** `GET /token_security/{chain_id}?contract_addresses={contract_addresses}`
* **Observed Probe (2026-10-06):** HTTP 200 on BSC token `0x0E09FaBB73BD3Ade0a17ECC321fD13a19e81cE82`.
* **Schema & Value Semantics:**
  * Envelope: `{ "code": 1, "message": "OK", "result": { "<lowercase_address>": { ... } } }`.
  * Address keys in `result` are **lowercase**.
  * Flags: Strings `"0"` (false), `"1"` (true), or `null` (absent).
  * Taxes: `buy_tax` and `sell_tax` are strings representing decimal ratios in `[0, 1]` (e.g. `"0.05"` = 5%, `"1"` = 100%).
* **Fatal Flags Contract (`filters.evm.fatal_goplus_flags`):**
  * `is_honeypot`: Rejects as `honeypot`.
  * `cannot_buy`: Rejects as `transfer_restriction`.
  * `cannot_sell_all`: Rejects as `transfer_restriction`.
  * `is_blacklisted`: Rejects as `transfer_restriction`.
  * `is_whitelisted`: Rejects as `transfer_restriction`.
  * `transfer_pausable`: Rejects as `transfer_restriction`.
  * `trading_cooldown`: Rejects as `transfer_restriction`.
  * `slippage_modifiable`: Rejects as `transfer_restriction`.
  * `personal_slippage_modifiable`: Rejects as `transfer_restriction`.
  * `hidden_owner`: Rejects as `transfer_restriction`.
  * `owner_change_balance`: Rejects as `transfer_restriction`.
  * `selfdestruct`: Rejects as `transfer_restriction`.
  * `can_take_back_ownership`: Rejects as `transfer_restriction`.
  * `is_open_source`: Must equal `"1"` when `require_open_source` is enabled.

#### B. Honeypot.is API v2
* **Official Documentation:** `https://docs.honeypot.is/ishoneypot`
* **Base URL:** `https://api.honeypot.is`
* **Authentication:** Public free calls operate without header; commercial tier uses `X-API-KEY`.
* **Supported Chains:** Base (`8453`), BSC (`56`), Ethereum (`1`).
* **Endpoint:** `GET /v2/IsHoneypot?address={address}&chainID={chainID}`
* **Observed Probe (2026-10-06):** HTTP 200 on BSC token `0x0E09FaBB73BD3Ade0a17ECC321fD13a19e81cE82`.
* **Schema & Value Semantics:**
  * `simulationSuccess`: Boolean. If false, indicates execution simulation failure.
  * `honeypotResult`: `{ "isHoneypot": bool, "honeypotReason": str | null }`. If `isHoneypot == true`, reject as `honeypot`.
  * `simulationResult`:
    * `buyTax`: Number representing **percentage** (0 to 100), e.g. `1.0` = 1%.
    * `sellTax`: Number representing **percentage** (0 to 100), e.g. `9.4` = 9.4%.
    * Must divide by 100 to convert to ratio before comparing with `filters.evm.max_buy_tax` / `max_sell_tax`.
  * `contractCode`: `{ "openSource": bool, "rootOpenSource": bool, "isProxy": bool, "hasProxyCalls": bool }`.
* **Discrepancy Resolution:** If GoPlus and Honeypot.is contradict each other (e.g. one reports tax 0% and the other reports 10%), SPEC §7.4 mandates applying the most restrictive completed finding and recording the disagreement in candidate evidence.
* **SPEC Markers:** `[[S2-EVM-SECURITY]]`, `[[S2-API-LIMITS]]`.

---

### 2.4 Solana Owner/Holder Concentration Coverage & RPC Limitations

* **RPC Method:** `getTokenLargestAccounts(mint)`
* **Official Documentation:** `https://solana.com/docs/rpc/http/gettokenlargestaccounts`
* **Identified Protocol Constraints:**
  1. **Token Accounts vs Owners:** `getTokenLargestAccounts` returns up to 20 SPL token accounts. SPL token accounts are distinct addresses whose balance is controlled by an underlying wallet owner (`owner` field in account data).
  2. **Wallet Splitting:** A malicious deployer can distribute supply across 100 separate token accounts, each holding 0.5% (total 50%). `getTokenLargestAccounts` will not detect this concentration.
  3. **RPC State Scanning (`getProgramAccounts`):** Enumerating all token accounts for a mint via `getProgramAccounts` requires filtering by mint. On public and shared RPC nodes, this method is severely rate-limited or disabled due to high compute/memory costs. Furthermore, Token-2022 extensions result in variable account sizes, preventing simple 165-byte filters.
  4. **Public RPC Availability:** During discovery probes on 2026-10-06, public `api.mainnet-beta.solana.com` returned HTTP 429. This is an observation of current capacity limits under unauthenticated traffic, not universal permanent behavior.
* **Contract Specification Enforcement:**
  * Under SPEC §7.4 `[[S2-HOLDERS-COVERAGE]]`:
    * "getTokenLargestAccounts alone is not proof of owner-level concentration: one owner may split across many accounts."
    * "If completeness/aggregation cannot be established within the cycle budget, return transient `data_unavailable`."
    * "Never label a sampled distribution complete."
  * For production live trading, complete RPC account enumeration or an indexed distribution API (e.g. Helius, Shyft, Birdeye) configured via `security.holders_api_url` is required.
  * For test environments, offline test fixtures with known aggregated owner distributions must be used.
* **SPEC Markers:** `[[S2-HOLDERS]]`, `[[S2-HOLDERS-COVERAGE]]`.

---

### 2.5 Jupiter Aggregator API

* **Official Documentation:** `https://developers.jup.ag/docs/api-reference/swap/v1/quote`
* **Developer Changelog:** `https://developers.jup.ag/changelog/developer-platform`
* **OpenAPI Spec:** `https://raw.githubusercontent.com/jup-ag/docs/02873a0f/openapi/swap.yaml`
* **Endpoint Status Verification (Observed 2026-10-06):**
  * `quote-api.jup.ag/v6`: **UNAVAILABLE** (Hostname is decommissioned; DNS returns `NXDOMAIN` / `nodename nor servname provided, or not known`).
  * `lite-api.jup.ag/swap/v1`: **OPERATIONAL** (Public rate-limited tier; returned HTTP 200 for SOL->USDC quote probe).
  * `api.jup.ag/swap/v1`: **OPERATIONAL** (Primary API gateway; requires `x-api-key` header for production throughput).
* **Compliance Directive:**
  * In accordance with SPEC §8.4 `[[E-SOL-QUOTE]]` and task directives: "Do not silently repair config literals or assert old endpoint availability. The legacy default URL is not proof of present availability; online selfcheck must discover incompatibility without silently changing endpoints."
  * M9 adapter must be built against the documented Swap V1 / V6 schemas, accepting configurable base URLs. When the legacy URL is used in live mode, self-check must detect DNS failure and report the endpoint unavailable.
* **Schema Contract:**
  * **Quote Endpoint:** `GET /swap/v1/quote` (or `/v6/quote`)
    * Query Parameters:
      * `inputMint`: Base58 mint address.
      * `outputMint`: Base58 mint address.
      * `amount`: Integer raw atomic units (lamports/base units).
      * `slippageBps`: Integer basis points (e.g. `200` = 2.0%).
      * `swapMode`: `"ExactIn"` | `"ExactOut"` (default `"ExactIn"`).
      * `onlyDirectRoutes`: Boolean.
    * Response Body:
      * `inputMint`: str
      * `inAmount`: str (raw integer)
      * `outputMint`: str
      * `outAmount`: str (raw integer)
      * `otherAmountThreshold`: str (minimum received after slippage)
      * `priceImpactPct`: str (decimal percentage)
      * `routePlan`: list of hop steps with `ammKey`, `label`, `feeAmount`, `feeMint`
  * **Swap Endpoint:** `POST /swap/v1/swap` (or `/v6/swap`)
    * Request Body:
      * `userPublicKey`: Base58 string (must match signer).
      * `quoteResponse`: Object received from quote endpoint.
      * `wrapAndUnwrapSol`: Boolean (default `true`).
      * `dynamicComputeUnitLimit`: Boolean (default `false`, but `true` is recommended).
      * `prioritizationFeeLamports`: Optional integer or priority fee specification.
    * Response Body:
      * `swapTransaction`: Base64-encoded serialized `VersionedTransaction`.
      * `lastValidBlockHeight`: Integer uint64 block height threshold for transaction validity.
* **SPEC Markers:** `[[E-SOL-QUOTE]]`, `[[E-SOL-SIGN]]`.

---

### 2.6 Jito Block Engine JSON-RPC API

* **Official Documentation:** `https://docs.jito.wtf/lowlatencytxnsend/`
* **Base URL:** `https://mainnet.block-engine.jito.wtf/api/v1/bundles`
* **Authentication:** None required for public JSON-RPC bundle submission and tip account lookup.
* **Rate Limits:** SPEC config: 50 requests/minute.
* **Tested Methods & Observed Status (2026-10-06):**
  * `getTipAccounts`: HTTP 200. Returns the official active tip accounts:
    1. `HFqU5x63VTqvQss8hp11i4wVV8bD44PvwucfZ2bU7gRe`
    2. `96gYZGLnJYVFmbjzopPSU6QiEV5fGqZNyN9nmNhvrZU5`
    3. `Cw8CFyM9FkoMi7K7Crf6HNQqf4uEMzpKw6QNghXLvLkY`
    4. `DfXygSm4jCyNCybVYYK6DwvWqjKee8pbDmJGcLWNDXjh`
    5. `DttWaMuVvTiduZRnguLF7jNxTgiMBZ1hyAumKUiL2KRL`
    6. `3AVi9Tg9Uo68tJfuvoKvqKNWKkC5wPdSSdeBnizKZ6jT`
    7. `ADaUMid9yfUytqMBgopwjb2DTLSokTSzL1zt6iGPaS49`
    8. `ADuUkR4vqLUMWXxW9gh6D6L8pMSawimctcNZ5pGwDcEt`
  * `sendBundle`:
    * Request: `params: [[ \"<base64_encoded_tx_1>\", ... ], { \"encoding\": \"base64\" }]` (maximum 5 transactions per bundle). The `encoding: base64` option must be explicitly declared as the default is `base58`.[3]
    * Response: Returns `bundle_id` string.
  * `getBundleStatuses`:
    * Request: `params: [[ "<bundle_id_1>", ... ]]`.
    * Response: `{ "context": { "slot": int }, "value": [{ "bundle_id": str, "transactions": list[str], "slot": int, "confirmation_status": "processed" | "confirmed" | "finalized", "err": { "Ok": null } }] }`.
* **Safety Invariants:**
  * Jito bundle submission receipt (`bundle_id`) is NOT on-chain confirmation.
  * Transactions must be confirmed at `execution.solana.commitment` (`confirmed`) via Solana RPC.
  * The tip transfer instruction must pay to one of the verified tip accounts from `getTipAccounts`, with lamports bounded by `[jito_tip_sol.min, jito_tip_sol.max]`.
* **SPEC Markers:** `[[E-SOL-FEES]]`, `[[E-SOL-PRIVATE]]`.

---

### 2.7 Solana Transaction Construction, Deserialization & Confirmation

* **Underlying Libraries:** `solders` (Rust-backed core types) and `solana-py` (async RPC client).
* **Transaction Architecture:**
  * Type: `VersionedTransaction` (v0 message with Address Lookup Tables).
  * Deserialization: `solders.transaction.VersionedTransaction.from_bytes(bytes)`.
  * Inspection prior to signing:
    * Message header: `num_required_signatures`, `num_readonly_signed_accounts`, `num_readonly_unsigned_accounts`.
    * Account keys: List of `Pubkey` instances.
    * Instructions: List of `CompiledInstruction(program_id_index, accounts, data)`.
* **Pre-Signing Invariants (`[[E-SOL-SIGN]]`):**
  * Signer public key must match the local wallet key.
  * Payer must match the local wallet key.
  * Instructions must reference only permitted programs:
    * System Program (`11111111111111111111111111111111`)
    * SPL Token Program (`TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA`)
    * SPL Token-2022 Program (`TokenzQdBNbLqP5VEhdkAS6EPFLC1PHnBqCXEpPxuEb`)
    * Associated Token Account Program (`ATokenGPvbdGVxr1b2hvZbsiqW5xWH25efTNsLJA8knL`)
    * Compute Budget Program (`ComputeBudget111111111111111111111111111111`)
    * Jupiter Router Program (`JUP6LkbZbjS1jKKwapdHNy74zcZ3tLUZoi5QNyVTaV4`)
    * Tip payment instruction targeting a verified Jito tip account.
  * Explicitly reject any unexpected token approval, delegate assignment, authority transfer, or account close.
* **Confirmation & Expiration Lifecycle (`[[E-SOL-RETRIES]]`):**
  1. Retrieve `lastValidBlockHeight` from blockhash metadata.
  2. Poll signature status via `getSignatureStatuses`.
  3. If status reaches `confirmed`, call `getTransaction(signature, max_supported_transaction_version=0)` to inspect `meta.err` and balance deltas (`meta.preTokenBalances` vs `meta.postTokenBalances`).
  4. If status is unknown and `currentBlockHeight > lastValidBlockHeight`, the transaction can no longer land in a new block. However, an expired blockhash alone does not prove the transaction NEVER executed historically.
  5. The outcome is `SUBMITTED_UNKNOWN`. The system must preserve the ambiguous lock until adequate history (e.g., canonical transaction records or balance evidence) establishes disposition, and restart tests are needed to reconcile.
* **SPEC Markers:** `[[E-SOL-SIGN]]`, `[[E-SOL-PRIVATE]]`, `[[E-SOL-RETRIES]]`.

---

### 2.8 Web3 v7 EVM V2 Router, Fee-on-Transfer & Replacement Interfaces

* **Underlying Library:** `web3.py` v7 (`AsyncWeb3`, `AsyncHTTPProvider`).
* **Networks & Configured Contract Bindings:**
  * **Base (Chain ID 8453):**
    * Router: `0x4752ba5DBc23f44D87826276BF6Fd6b1C372aD24`
    * Factory: `0x8909Dc15e40173Ff4699343b6eB8132c65e18eC6`
    * Wrapped Native (WETH): `0x4200000000000000000000000000000000000006`
  * **BSC (Chain ID 56):**
    * Router: `0x10ED43C718714eb63d5aA57B78B54704E256024E` (PancakeSwap V2 Router)
    * Factory: `0xcA143Ce32Fe78f1f7019d7d551a6402fC5350c73`
    * Wrapped Native (WBNB): `0xbb4CdB9CBd36B01bD1cBaEBF2De08d9173bc095c`
    * POA Middleware: BSC requires Web3 v7 `ExtraDataToPOAMiddleware` injected into `w3.middleware_onion` at `layer=0`.[1]
* **Read-Only Verification Handshake (`[[E-EVM-VERIFY]]`):**
  * Checksum conversion occurs only at the RPC boundary (`Web3.to_checksum_address`).
  * Verify `router.functions.WETH().call() == wrapped_native`.
  * Verify `router.functions.factory().call() == factory`.
  * Verify `factory.functions.getPair(token, wrapped_native).call() != 0x0000...0000`.
* **Approval & Execution Contract:**
  * ERC-20 Approval: `IERC20.approve(router, exact_raw_amount)`. Strictly bounded allowance; never unlimited `uint256.max`.
  * Swaps:
    * BUY: `swapExactETHForTokensSupportingFeeOnTransferTokens(amountOutMin, [WETH, token], recipient, deadline)`.
    * SELL: `swapExactTokensForETHSupportingFeeOnTransferTokens(amountIn, amountOutMin, [token, WETH], recipient, deadline)`.
    * Deadline: `latest_block_timestamp + execution.evm.deadline_seconds`.
* **Nonce Serialization & Replacement Contract (`[[E-EVM-NONCE]]`):**
  * An asynchronous lock per network serializes nonces to prevent non-sequential broadcast gaps.
  * Transaction replacement:
    * Triggered if transaction is unconfirmed after `execution.evm.receipt_timeout_seconds`.
    * Retains the identical `nonce` and recipient.
    * Gas fee bumped by at least `stuck_tx_fee_bump_pct` (25%) on both `maxFeePerGas` and `maxPriorityFeePerGas`.
    * Maximum replacement attempts capped at `execution.evm.max_replacements` (3).
    * Both transaction hashes tracked in intent hash chain; receipt on either confirms the intent.
* **Confirmation Contract (`[[E-EVM-EXIT]]`):**
  * Poll `w3.eth.get_transaction_receipt(tx_hash)`.
  * Status must be `1` (success).
  * Inclusion depth requires `latest_block - receipt.blockNumber + 1 >= execution.evm.receipt_confirmations` (3 blocks).
* **SPEC Markers:** `[[E-EVM-VERIFY]]`, `[[E-EVM-PRIVATE]]`, `[[E-EVM-TX]]`, `[[E-EVM-NONCE]]`, `[[E-EVM-EXIT]]`.

---

## 3. Provider Contract Matrix

| Provider / Protocol | Official Endpoint / Method | Auth Required | Unit / Data Representation | Key Failure Mode | SPEC Markers |
|---|---|---|---|---|---|
| **GeckoTerminal** | `/networks/{network}/new_pools` | None (Free) | Timestamps: ISO 8601 UTC<br>Reserve/Price: String Decimals | HTTP 429 Rate Limit<br>Null attributes | `[[S0-SOURCES]]`<br>`[[S1-UNITS]]` |
| **DexScreener** | `/tokens/v1/{chainId}/{addresses}` | None (Free) | `pairCreatedAt`: Milliseconds Epoch<br>Prices: String Decimals | Empty pairs list<br>Batch size > 30 rejected | `[[S0-SOURCES]]`<br>`[[S1-UNITS]]` |
| **GoPlus** | `/token_security/{chain_id}` | Optional Bearer | Taxes: Decimal String ratio `[0, 1]`<br>Flags: Strings `"0"`, `"1"` | Code is not 1 (success)<br>Lowercase address keys | `[[S2-EVM-SECURITY]]`<br>`[[S2-API-LIMITS]]` |
| **Honeypot.is** | `/v2/IsHoneypot` | Optional Key | Taxes: Floats percentage `[0, 100]`<br>Flags: List of string names | `simulationSuccess=false`<br>Unsupported chain | `[[S2-EVM-SECURITY]]`<br>`[[S2-API-LIMITS]]` |
| **Solana RPC (Holders)** | `getTokenLargestAccounts` | None / Paid | Top 20 Token Accounts only<br>Not aggregated owners | Incomplete coverage rug risk<br>Public RPC 429 | `[[S2-HOLDERS]]`<br>`[[S2-HOLDERS-COVERAGE]]` |
| **Jupiter** | `/swap/v1/quote` & `/swap` | Key for prod<br>Free on lite | `otherAmountThreshold`: raw units<br>`swapTransaction`: Base64 v0 | `quote-api.jup.ag` DNS failure<br>No route found | `[[E-SOL-QUOTE]]`<br>`[[E-SOL-SIGN]]` |
| **Jito Block Engine** | `getTipAccounts` & `sendBundle` | None (JSON-RPC) | Lamports integer tips<br>Array of base64 txs (max 5) | Bundle drop (not landed)<br>Tip below auction bid | `[[E-SOL-FEES]]`<br>`[[E-SOL-PRIVATE]]` |
| **Web3 v7 EVM** | V2 Router & `eth_sendRawTransaction` | Node RPC URL | Wei integer amounts<br>Exact allowance approve | Nonce desync<br>Revert / fee-on-transfer fail | `[[E-EVM-VERIFY]]`<br>`[[E-EVM-NONCE]]` |

---

## 4. Test Fixtures Recommended for Milestones M4–M10

To ensure strict test-driven development without depending on live network conditions, the following fixtures should be placed in `tests/fixtures/`:

1. **Ingestion & Discovery (M4):**
   * `geckoterminal_solana_new_pools.json`: Valid 20-pool response from GeckoTerminal v2.
   * `geckoterminal_null_attributes.json`: Edge-case response containing null reserves and null prices.
   * `dexscreener_profiles_latest.json`: Valid 30-item profile batch with twitter/website links.
   * `dexscreener_tokens_solana_batch.json`: Valid list of pool objects with millisecond timestamps.
   * `dexscreener_tokens_envelope_pairs.json`: Valid dictionary envelope `{ "pairs": [...] }`.
2. **Security & Holders (M5):**
   * `goplus_clean_token.json`: All fatal flags `"0"`, taxes `"0.00"`, `is_open_source: "1"`.
   * `goplus_honeypot_flags.json`: `cannot_buy: "1"`, `is_honeypot: "1"`.
   * `goplus_high_tax.json`: `buy_tax: "0.15"`, `sell_tax: "0.20"`.
   * `honeypot_is_clean.json`: `simulationSuccess: true`, `isHoneypot: false`, `buyTax: 0`, `sellTax: 0`.
   * `honeypot_is_detected.json`: `isHoneypot: true`, `honeypotReason: "TRANSFER_FROM_FAILED"`.
   * `solana_mint_renounced.bin` & `solana_mint_not_renounced.bin`: Decoded Mint layouts with/without freeze and mint authorities.
   * `solana_holders_complete.json`: Indexed holder distribution showing top 1 < 5% and top 10 < 60%.
3. **Solana & Jito Execution (M9):**
   * `jupiter_quote_success.json`: Valid quote response for SOL -> USDC.
   * `jupiter_swap_versioned_tx.json`: Valid `swapTransaction` base64 string.
   * `jito_tip_accounts.json`: Exact array of 8 active Jito tip accounts.
   * `solana_tx_meta_fill.json`: Simulated `getTransaction` response with balance deltas.
4. **EVM V2 Execution (M10):**
   * `uniswap_v2_router_abi.json`: Standard V2 Router ABI containing swap and supportingFee methods.
   * `evm_receipt_confirmed.json`: Receipt with `status: 1` and 3 block confirmations.
   * `evm_stuck_tx_replacement.json`: Traced replacement hash chain with same nonce and bumped gas.

---

## 5. Written Artifacts

In compliance with task directives, the following two files have been authored and verified:
1. `reviews/provider_contracts_corrections.md` (this report)
2. `reviews/provider_contracts_corrections.json` (machine-readable contract definitions)

No application source files, configuration files, specifications, progress records, or git tracking state have been modified. This discovery document is submitted as an independent advisory artifact for downstream milestones M4–M13.

## Sources

[1] https://web3py.readthedocs.io/en/stable/middleware.html — Web3.py Middleware
[2] https://solana.com/docs/rpc/http/gettokenlargestaccounts — Solana RPC getTokenLargestAccounts
[3] https://docs.jito.wtf/lowlatencytxnsend — Jito Block Engine
