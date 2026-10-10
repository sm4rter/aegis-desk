# Configuration and Environment Variable Mapping

This document maps all configuration keys and environment variables between the legacy v1 desk and the target v2 specification.
Per Rule 6: **Brief wins on numbers, safer wins on structure.** Numeric thresholds use the v2 brief defaults, while legacy values are recorded below for reference.

---

## 1. Environment Variables

| Legacy Environment Variable | v2 Environment Variable | Legacy Default / Purpose | v2 Default / Requirement | Resolution / Notes |
|---|---|---|---|---|
| `PAPER_TRADING` | `PAPER_TRADING` | `true` | `true` | MATCH |
| `AEGIS_LIVE_CONFIRM` | `LIVE_TRADING_CONFIRM` | `I_ACCEPT_REAL_FUND_RISK` | `I_ACCEPT_REAL_FUNDS_RISK` | Brief wins (`LIVE_TRADING_CONFIRM=I_ACCEPT_REAL_FUNDS_RISK`) |
| `WALLET_PRIVATE_KEY` | `WALLET_PRIVATE_KEY` | Solana keypair string | Solana keypair string | MATCH |
| `EVM_WALLET_PRIVATE_KEY` | `EVM_PRIVATE_KEY` | Hex private key | Hex private key | Brief wins name: `EVM_PRIVATE_KEY` (fallback to `EVM_WALLET_PRIVATE_KEY` supported) |
| `SOLANA_RPC_URL` | `SOLANA_RPC_URL` | Solana RPC URL | Solana RPC URL | MATCH |
| `BASE_RPC_URL` | `EVM_RPC_URL_BASE` | Base RPC URL | Base RPC URL | Brief wins name: `EVM_RPC_URL_BASE` |
| `BSC_RPC_URL` | `EVM_RPC_URL_BSC` | BSC RPC URL | BSC RPC URL | Brief wins name: `EVM_RPC_URL_BSC` |
| `BASE_PRIVATE_RPC_URL` | *(optional via config)* | Base MEV-protected RPC | Base MEV-protected RPC | Kept for EVM private submission |
| `BSC_PRIVATE_RPC_URL` | *(optional via config)* | BSC MEV-protected RPC | BSC MEV-protected RPC | Kept for EVM private submission |
| `JUPITER_API_URL` | `JUPITER_API_URL` | `https://quote-api.jup.ag/v6` | `https://api.jup.ag/swap/v1/quote` | Brief wins: Metis swap API v1 |
| `JUPITER_API_KEY` | `JUPITER_API_KEY` | Optional API key | Optional API key | Kept |
| `JITO_BLOCK_ENGINE_URL` | `JITO_BLOCK_ENGINE_URL`| `https://mainnet.block-engine.jito.wtf` | `https://mainnet.block-engine.jito.wtf` | MATCH |
| `OPENAI_API_KEY` | `OPENAI_API_KEY` | LLM API key | LLM API key | MATCH |
| `LLM_BASE_URL` | `LLM_BASE_URL` | Optional custom base URL | Optional custom base URL | MATCH |
| `LLM_MODEL` | `LLM_MODEL` | `gpt-4o-mini` | Verified target model | MATCH |
| `TELEGRAM_BOT_TOKEN` | `TELEGRAM_BOT_TOKEN` | Bot token | Bot token | MATCH |
| `TELEGRAM_CHAT_ID` | `TELEGRAM_CHAT_ID` | Channel/chat ID | Channel/chat ID | MATCH |
| `SOCIAL_API_KEY` | `X_BEARER_TOKEN` | Twitter bearer token | Twitter bearer token | Brief wins name: `X_BEARER_TOKEN` |
| `HOLDERS_PROVIDER` | `HOLDERS_PROVIDER` | `rpc_complete` | `rpc_complete` | MATCH |
| `AEGIS_LIVE_TESTS` | *(removed in v2)* | Used for live test suite | Forbidden in v2 (no live keys) | Dropped |

---

## 2. Configuration Keys (`config.yaml`)

| Section / Legacy Key | v2 Config Path | Legacy Value | v2 Default Value | Winner / Rationale |
|---|---|---|---|---|
| `mode.paper_trading` | `mode.paper_trading` | `true` | `true` | MATCH |
| `paper.starting_bankroll_usd` | `mode.paper_start_bankroll_usd` | `1000` | `1000.0` | Brief wins layout |
| `paper.simulated_slippage_pct` | `mode.paper_slippage_pct` | `1.0` | `1.0` | MATCH |
| `runtime.networks` | `networks.{solana,base,bsc}.enabled`| `[solana, base, bsc]` | `true, true, true` | Brief wins mapping |
| `runtime.scan_interval_seconds` | `scan.cycle_interval_seconds` | `30` | `30` | MATCH |
| `http.rate_limits_per_minute.geckoterminal` | `scan.gecko_calls_per_minute` | `25` | `8` | Brief wins (8/min to avoid public 429) |
| `http.rate_limits_per_minute.dexscreener_profiles` | `scan.dexscreener_profile_calls_per_minute` | `50` | `30` | Brief wins (30/min) |
| `http.rate_limits_per_minute.dexscreener_tokens` | `scan.dexscreener_pair_calls_per_minute` | `240` | `120` | Brief wins (120/min) |
| `runtime.max_candidates_per_cycle` | `scan.max_candidates_per_cycle` | `12` | `40` | Brief wins (40 candidates) |
| `llm.max_concurrency` | `scan.max_llm_calls_per_cycle` | `5` | `8` | Brief wins (8 LLM calls max) |
| `http.timeout_total_seconds` | `scan.http_timeout_seconds` | `10` | `10` | MATCH |
| `risk.max_price_age_seconds` | `scan.max_data_age_seconds` | `15` | `60` | Brief wins |
| `http.retry.*` | `retry.*` | `{initial: 2, max: 30, retries: 4}` | `{initial_backoff_s: 2, max_backoff_s: 30, max_retries: 4}` | MATCH |
| `filters.age_minutes.min` | `filters.age_min_minutes` | `15` | `15` | MATCH |
| `filters.age_minutes.max` | `filters.age_max_hours` | `4320` min (72 h) | `72` h | MATCH |
| `filters.liquidity_usd_min` | `filters.liquidity_min_usd` | `12000` | `12000` | MATCH |
| `filters.volume_24h_usd_min` | `filters.volume_24h_min_usd` | `40000` | `40000` | MATCH |
| `filters.mcap_usd.min` | `filters.mcap_min_usd` | `60000` | `60000` | MATCH |
| `filters.mcap_usd.max` | `filters.mcap_max_usd` | `8000000` | `8000000` | MATCH |
| `filters.tx_count_24h_min` | `filters.tx_24h_min` | `150` | `150` | MATCH |
| `filters.honeypot_signature.buys_1h_min` | `filters.honeypot_min_buys_1h` | `20` | `20` | MATCH |
| `filters.sell_ratio.min_share` | `filters.sell_ratio_min` | `0.15` | `0.15` | MATCH |
| `filters.sell_ratio.trades_1h_greater_than` | `filters.sell_ratio_min_trades_1h` | `50` | `50` | MATCH |
| `filters.holders.top1_max_pct` | `security.top1_max_pct` | `5.0` | `5.0` | MATCH |
| `filters.holders.top10_max_pct` | `security.top10_max_pct` | `60.0` | `60.0` | MATCH |
| `filters.evm.max_buy_tax` | `security.evm_max_buy_tax_pct` | `0.05` (5%) | `5.0` (%) | MATCH |
| `filters.evm.max_sell_tax` | `security.evm_max_sell_tax_pct` | `0.05` (5%) | `5.0` (%) | MATCH |
| `filters.token2022.max_transfer_fee_bps` | `security.token2022_max_transfer_fee_bps` | `500` | `500` | MATCH |
| *(new in v2)* | `security.sell_route_max_price_impact_pct` | `3` (in preflight) | `10.0` | Brief wins (10% sell route check) |
| `execution.solana.known_amm_authorities` | `security.known_pool_owners_solana` | `[]` | Raydium authorities + burn | Brief wins populated list |
| `social.bot_farm.max_age_hours` | `social.bot_farm_max_age_hours` | `48` | `48` | MATCH |
| `social.bot_farm.min_followers_exclusive` | `social.bot_farm_min_followers` | `10000` | `10000` | MATCH |
| `social.no_social_size_multiplier` | `social.no_social_size_multiplier` | `0.6` | `0.60` | MATCH |
| `social.cache_seconds` | `social.cache_ttl_hours` | `900` s (15 min) | `6` h | Brief wins |
| `llm.temperature` | `llm.temperature` | `0.0` | `0.0` | MATCH |
| `llm.timeout_ms` | `llm.timeout_ms` | `1200` | `1200` | MATCH |
| `scoring.min_composite` | `score.threshold` | `6.5` | `6.5` | MATCH |
| `scoring.vol_liq_ratio_cap` | `score.flow_saturation_ratio` | `0.5` | `0.25` | Brief wins (0.25) |
| `scoring.weights` | `score.weights` | `{momentum: 0.35, safety: 0.35, social: 0.30}` | `{flow: 0.35, safety: 0.35, social: 0.30}` | Brief wins (`flow`) |
| `risk.position_size_pct_of_bankroll` | `sizing.bankroll_fraction` | `1.5` (%) | `0.015` | MATCH |
| `risk.max_position_usd` | `sizing.max_position_usd` | `250` | `100.0` | Brief wins ($100 max) |
| `risk.max_pool_fraction` | `sizing.max_pct_of_liquidity` | `0.01` (1%) | `1.0` (%) | MATCH |
| `risk.min_position_usd` | `sizing.min_trade_usd` | `10` | `5.0` | Brief wins ($5 min) |
| `risk.native_reserve_usd` | `sizing.min_native_reserve` | `$5.0` | `{solana: 0.05, base: 0.005, bsc: 0.02}` | Brief wins (exact native amounts) |
| `execution.solana.entry_slippage_bps` | `execution.solana_slippage_bps` | `200` | `200` | MATCH |
| `execution.solana.exit_slippage_ladder_bps` | `execution.exit_slippage_escalation_bps` | `[300, 800, 1500, 3000]` | `[200, 500, 1000]` | Brief wins (`[200, 500, 1000]`) |
| `execution.evm.entry_slippage_bps` | `execution.evm_slippage_pct` | `250` bps | `2.5` (%) | MATCH |
| `risk.initial_stop_pct` | `risk.initial_stop_pct` | `15` | `15` | MATCH |
| `risk.breakeven_trigger_pct` | `risk.breakeven_trigger_pct` | `20` | `20` | MATCH |
| `risk.breakeven_stop_pct` | `risk.breakeven_stop_pct` | `2` | `2` | MATCH |
| `risk.trail_trigger_pct` | `risk.trail_trigger_pct` | `40` | `40` | MATCH |
| `risk.trail_pct` | `risk.trail_pct` | `15` | `15` | MATCH |
| `risk.tp2_trigger_pct` | `risk.tp2_trigger_pct` | `100` | `100` | MATCH |
| `risk.tp2_sell_fraction` | `risk.tp2_sell_fraction` | `0.5` | `0.5` | MATCH |
| `risk.moonbag_trail_pct` | `risk.moonbag_trail_pct` | `20` | `20` | MATCH |
| `risk.time_stop_minutes` | `risk.time_stop_minutes` | `45` | `45` | MATCH |
| `risk.time_stop_band_pct` | `risk.time_stop_band_pct` | `5` | `5` | MATCH |
| `risk.liquidity_collapse_pct` | `risk.liquidity_collapse_pct` | `50` | `50` | MATCH |
| `risk.circuit_breaker.consecutive_losses` | `risk.circuit_breaker.consecutive_losses` | `3` | `3` | MATCH |
| `risk.circuit_breaker.halt_seconds` | `risk.circuit_breaker.consecutive_loss_halt_hours` | `7200` s | `2` h | MATCH |
| `risk.circuit_breaker.drawdown_pct` | `risk.circuit_breaker.drawdown_pct` | `10` | `10` | MATCH |
| `risk.circuit_breaker.drawdown_window_seconds`| `risk.circuit_breaker.drawdown_window_hours` | `86400` s | `24` h | MATCH |
| `database.bench_minutes` | `bench_minutes` | `{permanent: 100000, medium: 360, floating: 25}` | `{permanent: 100000, medium: 360, floating: 25}` | MATCH |
