# CONFIG_USAGE.md

Every `config.yaml` leaf key mapped to source consumers and behavioral test evidence for `[[C-CONFIG-USAGE]]` / gate G10.

### `alerts.telegram.bot_token`

- default: `'${TELEGRAM_BOT_TOKEN:-}'`
- source: `alerts/telegram.py`, `config.py`, `dashboard.py`, `main.py`
- test: `tests/unit/test_m11_alerts.py`

### `alerts.telegram.chat_id`

- default: `'${TELEGRAM_CHAT_ID:-}'`
- source: `alerts/telegram.py`, `config.py`, `dashboard.py`, `main.py`
- test: `tests/unit/test_m11_alerts.py`

### `alerts.telegram.queue_size`

- default: `200`
- source: `alerts/telegram.py`, `config.py`
- test: `tests/test_config.py`

### `alerts.telegram.trailing_update_min_interval_seconds`

- default: `30`
- source: `alerts/telegram.py`, `config.py`
- test: `tests/test_config_consumers.py`

### `database.bench_minutes.floating`

- default: `25`
- source: `database/book.py`, `database/db.py`, `models/contracts.py`
- test: `tests/parity/test_parity.py`, `tests/test_contracts.py`, `tests/unit/test_m2_database.py`, `tests/unit/test_migration_script.py`

### `database.bench_minutes.medium`

- default: `360`
- source: `database/book.py`, `database/db.py`, `models/contracts.py`
- test: `tests/parity/test_parity.py`, `tests/test_book_close.py`, `tests/test_contracts.py`, `tests/unit/test_m13_hardening.py`, `tests/unit/test_migration_script.py`

### `database.bench_minutes.permanent`

- default: `100000`
- source: `database/book.py`, `database/db.py`, `models/contracts.py`
- test: `tests/parity/test_parity.py`, `tests/test_book_close.py`, `tests/test_contracts.py`, `tests/test_solana_security.py`, `tests/unit/test_m2_database.py`, `tests/unit/test_m4_filters.py`, `tests/unit/test_migration_script.py`

### `database.busy_timeout_ms`

- default: `5000`
- source: `config.py`, `database/db.py`, `demo.py`, `main.py`, `simulate.py`
- test: `tests/test_book.py`, `tests/test_config_consumers.py`

### `execution.evm.allow_public_fallback_on_exit`

- default: `True`
- source: `config.py`, `execution/evm.py`, `execution/solana.py`
- test: `tests/test_solana_adapter.py`, `tests/unit/test_m9_execution.py`

### `execution.evm.deadline_seconds`

- default: `60`
- source: `config.py`, `execution/evm.py`
- test: `tests/test_evm_adapter.py`, `tests/unit/test_m9_execution.py`

### `execution.evm.entry_slippage_bps`

- default: `250`
- source: `config.py`, `execution/evm.py`, `execution/sizing.py`, `models/contracts.py`, `pipeline.py`
- test: `tests/test_evm_adapter.py`, `tests/test_pipeline.py`, `tests/test_sizing.py`, `tests/unit/test_m9_execution.py`

### `execution.evm.exit_slippage_ladder_bps`

- default: `[200, 500, 1000]`
- source: `config.py`
- test: `tests/test_config.py`, `tests/unit/test_m9_execution.py`

### `execution.evm.max_replacements`

- default: `3`
- source: `config.py`, `execution/evm.py`
- test: `tests/test_evm_adapter.py`, `tests/unit/test_m9_execution.py`

### `execution.evm.networks.base.chain_id`

- default: `8453`
- source: `config.py`, `execution/evm.py`, `execution/paper_market.py`, `ingestion/clients.py`, `ingestion/discovery.py`, `security/evm.py`
- test: `tests/test_discovery.py`, `tests/test_evm_adapter.py`, `tests/unit/test_m9_execution.py`

### `execution.evm.networks.base.factory`

- default: `'0x8909Dc15e40173Ff4699343b6eB8132c65e18eC6'`
- source: `config.py`, `dashboard.py`, `database/db.py`, `demo.py`, `execution/evm.py`, `models/contracts.py`, `models/schemas.py`
- test: `tests/test_evm_adapter.py`, `tests/unit/test_m9_execution.py`

### `execution.evm.networks.base.goplus_chain_id`

- default: `'8453'`
- source: `config.py`
- test: `tests/unit/test_m9_execution.py`

### `execution.evm.networks.base.honeypot_is_chain_id`

- default: `8453`
- source: `config.py`
- test: `tests/unit/test_m9_execution.py`

### `execution.evm.networks.base.private_rpc_url`

- default: `'${BASE_PRIVATE_RPC_URL:-}'`
- source: `config.py`, `execution/evm.py`, `runtime.py`
- test: `tests/unit/test_m9_execution.py`

### `execution.evm.networks.base.router`

- default: `'0x4752ba5DBc23f44D87826276BF6Fd6b1C372aD24'`
- source: `config.py`, `dashboard.py`, `execution/evm.py`, `execution/evm_dex.py`, `filters/chain_security.py`, `onboarding.py`, `security/checker.py`, `security/evm.py`
- test: `tests/test_evm_adapter.py`, `tests/test_http.py`, `tests/unit/test_m9_execution.py`

### `execution.evm.networks.base.rpc_url`

- default: `'${BASE_RPC_URL:-}'`
- source: `config.py`, `dashboard.py`, `execution/evm.py`, `runtime.py`, `security/solana_rpc.py`
- test: `tests/unit/test_m9_execution.py`

### `execution.evm.networks.base.tx_url`

- default: `'https://basescan.org/tx/{tx}'`
- source: `alerts/telegram.py`, `config.py`, `execution/telegram.py`
- test: `tests/unit/test_m11_alerts.py`, `tests/unit/test_m9_execution.py`

### `execution.evm.networks.base.wrapped_native`

- default: `'0x4200000000000000000000000000000000000006'`
- source: `config.py`, `execution/evm.py`
- test: `tests/test_evm_adapter.py`, `tests/unit/test_m9_execution.py`

### `execution.evm.networks.bsc.chain_id`

- default: `56`
- source: `config.py`, `execution/evm.py`, `execution/paper_market.py`, `ingestion/clients.py`, `ingestion/discovery.py`, `security/evm.py`
- test: `tests/test_discovery.py`, `tests/test_evm_adapter.py`, `tests/unit/test_m9_execution.py`

### `execution.evm.networks.bsc.factory`

- default: `'0xcA143Ce32Fe78f1f7019d7d551a6402fC5350c73'`
- source: `config.py`, `dashboard.py`, `database/db.py`, `demo.py`, `execution/evm.py`, `models/contracts.py`, `models/schemas.py`
- test: `tests/test_evm_adapter.py`, `tests/unit/test_m9_execution.py`

### `execution.evm.networks.bsc.goplus_chain_id`

- default: `'56'`
- source: `config.py`
- test: `tests/unit/test_m9_execution.py`

### `execution.evm.networks.bsc.honeypot_is_chain_id`

- default: `56`
- source: `config.py`
- test: `tests/unit/test_m9_execution.py`

### `execution.evm.networks.bsc.private_rpc_url`

- default: `'${BSC_PRIVATE_RPC_URL:-}'`
- source: `config.py`, `execution/evm.py`, `runtime.py`
- test: `tests/unit/test_m9_execution.py`

### `execution.evm.networks.bsc.router`

- default: `'0x10ED43C718714eb63d5aA57B78B54704E256024E'`
- source: `config.py`, `dashboard.py`, `execution/evm.py`, `execution/evm_dex.py`, `filters/chain_security.py`, `onboarding.py`, `security/checker.py`, `security/evm.py`
- test: `tests/test_evm_adapter.py`, `tests/test_http.py`, `tests/unit/test_m9_execution.py`

### `execution.evm.networks.bsc.rpc_url`

- default: `'${BSC_RPC_URL:-}'`
- source: `config.py`, `dashboard.py`, `execution/evm.py`, `runtime.py`, `security/solana_rpc.py`
- test: `tests/unit/test_m9_execution.py`

### `execution.evm.networks.bsc.tx_url`

- default: `'https://bscscan.com/tx/{tx}'`
- source: `alerts/telegram.py`, `config.py`, `execution/telegram.py`
- test: `tests/unit/test_m11_alerts.py`, `tests/unit/test_m9_execution.py`

### `execution.evm.networks.bsc.wrapped_native`

- default: `'0xbb4CdB9CBd36B01bD1cBaEBF2De08d9173bc095c'`
- source: `config.py`, `execution/evm.py`
- test: `tests/test_evm_adapter.py`, `tests/unit/test_m9_execution.py`

### `execution.evm.public_fallback_after_failures`

- default: `2`
- source: `config.py`, `execution/solana.py`
- test: `tests/test_solana_adapter.py`, `tests/unit/test_m9_execution.py`

### `execution.evm.receipt_confirmations`

- default: `3`
- source: `config.py`, `execution/evm.py`
- test: `tests/test_evm_adapter.py`, `tests/unit/test_m9_execution.py`

### `execution.evm.receipt_timeout_seconds`

- default: `45`
- source: `config.py`
- test: `tests/test_evm_adapter.py`, `tests/unit/test_m9_execution.py`

### `execution.evm.stuck_tx_fee_bump_pct`

- default: `25`
- source: `config.py`, `execution/evm.py`
- test: `tests/test_evm_adapter.py`, `tests/unit/test_m9_execution.py`

### `execution.evm.wallet_private_key`

- default: `'${EVM_WALLET_PRIVATE_KEY:-}'`
- source: `config.py`, `runtime.py`
- test: `tests/test_config.py`, `tests/test_paper_scanner.py`

### `execution.quote_max_age_seconds`

- default: `15`
- source: `config.py`, `execution/paper_market.py`, `execution/preflight.py`
- test: `tests/test_preflight.py`

### `execution.solana.allow_public_fallback_on_exit`

- default: `True`
- source: `config.py`, `execution/evm.py`, `execution/solana.py`
- test: `tests/test_solana_adapter.py`, `tests/unit/test_m9_execution.py`

### `execution.solana.commitment`

- default: `'confirmed'`
- source: `config.py`, `runtime.py`, `security/solana_rpc.py`
- test: `tests/test_config_consumers.py`

### `execution.solana.confirm_timeout_seconds`

- default: `25`
- source: `config.py`, `execution/solana.py`
- test: `tests/test_config_consumers.py`

### `execution.solana.emergency_confirm_timeout_seconds`

- default: `10`
- source: `config.py`, `execution/solana.py`
- test: `tests/test_config_consumers.py`

### `execution.solana.entry_slippage_bps`

- default: `200`
- source: `config.py`, `execution/evm.py`, `execution/sizing.py`, `models/contracts.py`, `pipeline.py`
- test: `tests/test_evm_adapter.py`, `tests/test_pipeline.py`, `tests/test_sizing.py`, `tests/unit/test_m9_execution.py`

### `execution.solana.exit_slippage_ladder_bps`

- default: `[200, 500, 1000]`
- source: `config.py`
- test: `tests/test_config.py`, `tests/unit/test_m9_execution.py`

### `execution.solana.jito_block_engine_url`

- default: `'${JITO_BLOCK_ENGINE_URL:-https://mainnet.block-engine.jito.wtf}'`
- source: `config.py`, `execution/solana.py`
- test: `tests/test_config_consumers.py`

### `execution.solana.jito_tip_sol.max`

- default: `0.005`
- source: `alerts/telegram.py`, `config.py`, `dashboard.py`, `database/book.py`, `demo.py`, `execution/breakers.py`, `execution/evm.py`, `execution/jito.py`, `execution/jupiter.py`, `execution/paper_market.py`, `execution/preflight.py`, `execution/risk.py`, `execution/sizing.py`, `execution/solana.py`, `execution/supervisor.py`, `filters/arithmetic.py`, `ingestion/discovery.py`, `ingestion/paper_scanner.py`, `ingestion/pipeline.py`, `judge.py`, `main.py`, `models/contracts.py`, `models/schemas.py`, `onboarding.py`, `picker.py`, `pipeline.py`, `scripts/run_gates.py`, `security/evm.py`, `security/holders.py`, `security/holders_provider.py`, `security/solana.py`, `social/heuristics.py`, `utils/http.py`, `utils/logging.py`, `utils/ratelimit.py`, `utils/retry.py`
- test: `tests/parity/test_parity.py`, `tests/test_arithmetic.py`, `tests/test_breakers.py`, `tests/test_breakers_pipeline.py`, `tests/test_cocoon.py`, `tests/test_config.py`, `tests/test_config_consumers.py`, `tests/test_discovery.py`, `tests/test_evm_adapter.py`, `tests/test_evm_security.py`, `tests/test_holders_security.py`, `tests/test_judge.py`, `tests/test_pipeline.py`, `tests/test_preflight.py`, `tests/test_risk.py`, `tests/test_risk_full.py`, `tests/test_scan_pipeline.py`, `tests/test_sizing.py`, `tests/test_social_handle.py`, `tests/test_social_heuristics.py`, `tests/test_solana_adapter.py`, `tests/test_solana_security.py`, `tests/test_telegram.py`, `tests/unit/test_m10_risk.py`, `tests/unit/test_m11_alerts.py`, `tests/unit/test_m12_orchestration.py`, `tests/unit/test_m1_contracts.py`, `tests/unit/test_m4_filters.py`, `tests/unit/test_m6_social.py`, `tests/unit/test_m7_judge.py`, `tests/unit/test_m8_scoring.py`, `tests/unit/test_m9_execution.py`

### `execution.solana.jito_tip_sol.min`

- default: `0.001`
- source: `alerts/telegram.py`, `config.py`, `dashboard.py`, `database/book.py`, `demo.py`, `execution/evm.py`, `execution/jupiter.py`, `execution/paper_market.py`, `execution/risk.py`, `execution/sizing.py`, `execution/solana.py`, `execution/supervisor.py`, `filters/arithmetic.py`, `filters/chain_security.py`, `ingestion/clients.py`, `ingestion/discovery.py`, `ingestion/normalization.py`, `ingestion/paper_scanner.py`, `ingestion/pipeline.py`, `judge.py`, `main.py`, `models/contracts.py`, `models/interfaces.py`, `models/schemas.py`, `onboarding.py`, `picker.py`, `pipeline.py`, `runtime.py`, `scripts/check_config_usage.py`, `scripts/run_gates.py`, `security/checker.py`, `security/holders.py`, `security/solana.py`, `simulate.py`, `social/heuristics.py`, `social/providers.py`, `utils/clock.py`, `utils/http.py`, `utils/ratelimit.py`, `utils/retry.py`
- test: `tests/parity/test_parity.py`, `tests/test_arithmetic.py`, `tests/test_book.py`, `tests/test_book_reservation_and_intent.py`, `tests/test_chain_security.py`, `tests/test_cocoon.py`, `tests/test_config.py`, `tests/test_config_consumers.py`, `tests/test_contracts.py`, `tests/test_demo_onboarding.py`, `tests/test_discovery.py`, `tests/test_evm_adapter.py`, `tests/test_executor.py`, `tests/test_holders_security.py`, `tests/test_http.py`, `tests/test_ingestion.py`, `tests/test_ingestion_pipeline.py`, `tests/test_judge.py`, `tests/test_new_modules.py`, `tests/test_no_social.py`, `tests/test_paper_scanner.py`, `tests/test_picker.py`, `tests/test_pipeline.py`, `tests/test_preflight.py`, `tests/test_ratelimit.py`, `tests/test_risk.py`, `tests/test_risk_full.py`, `tests/test_scan_pipeline.py`, `tests/test_schemas.py`, `tests/test_security_checker.py`, `tests/test_security_fail_closed.py`, `tests/test_simulation.py`, `tests/test_sizing.py`, `tests/test_social_handle.py`, `tests/test_social_heuristics.py`, `tests/test_social_providers.py`, `tests/test_solana_adapter.py`, `tests/test_solana_security.py`, `tests/test_solana_token2022_layout.py`, `tests/unit/test_m10_risk.py`, `tests/unit/test_m11_alerts.py`, `tests/unit/test_m12_orchestration.py`, `tests/unit/test_m1_contracts.py`, `tests/unit/test_m2_database.py`, `tests/unit/test_m3_ingestion.py`, `tests/unit/test_m4_filters.py`, `tests/unit/test_m5_chain_security.py`, `tests/unit/test_m6_social.py`, `tests/unit/test_m7_judge.py`, `tests/unit/test_m8_scoring.py`, `tests/unit/test_m9_execution.py`

### `execution.solana.jupiter_api_key`

- default: `'${JUPITER_API_KEY:-}'`
- source: `config.py`, `execution/solana.py`
- test: `tests/test_config_consumers.py`

### `execution.solana.jupiter_api_url`

- default: `'${JUPITER_API_URL:-https://api.jup.ag/swap/v1/quote}'`
- source: `config.py`, `execution/solana.py`
- test: `tests/test_solana_adapter.py`

### `execution.solana.known_amm_authorities`

- default: `['5Q544fKrFoe6tsEbD7S8EmxGTJYAKtTVhAW5Q5pge4j1', 'GpMZbSM2GgvTKHJirzeGfMFoaZ8UR2X7F4v8vHTvxFbL', '1nc1nerator11111111111111111111111111111111']`
- source: `config.py`, `security/solana.py`
- test: `tests/test_config_consumers.py`

### `execution.solana.max_entry_attempts`

- default: `3`
- source: `config.py`, `execution/solana.py`
- test: `tests/test_config_consumers.py`

### `execution.solana.priority_fee.max_lamports`

- default: `1000000`
- source: `config.py`, `execution/solana.py`
- test: `tests/test_solana_adapter.py`

### `execution.solana.priority_fee.percentile`

- default: `0.75`
- source: `config.py`, `execution/solana.py`
- test: `tests/test_solana_adapter.py`

### `execution.solana.public_fallback_after_failures`

- default: `2`
- source: `config.py`, `execution/solana.py`
- test: `tests/test_solana_adapter.py`, `tests/unit/test_m9_execution.py`

### `execution.solana.rpc_url`

- default: `'${SOLANA_RPC_URL:-https://api.mainnet-beta.solana.com}'`
- source: `config.py`, `dashboard.py`, `execution/evm.py`, `runtime.py`, `security/solana_rpc.py`
- test: `tests/unit/test_m9_execution.py`

### `execution.solana.tx_url`

- default: `'https://solscan.io/tx/{tx}'`
- source: `alerts/telegram.py`, `config.py`, `execution/telegram.py`
- test: `tests/unit/test_m11_alerts.py`, `tests/unit/test_m9_execution.py`

### `execution.solana.wallet_private_key`

- default: `'${WALLET_PRIVATE_KEY:-}'`
- source: `config.py`, `runtime.py`
- test: `tests/test_config.py`, `tests/test_paper_scanner.py`

### `filters.age_minutes.max`

- default: `4320`
- source: `alerts/telegram.py`, `config.py`, `dashboard.py`, `database/book.py`, `demo.py`, `execution/breakers.py`, `execution/evm.py`, `execution/jito.py`, `execution/jupiter.py`, `execution/paper_market.py`, `execution/preflight.py`, `execution/risk.py`, `execution/sizing.py`, `execution/solana.py`, `execution/supervisor.py`, `filters/arithmetic.py`, `ingestion/discovery.py`, `ingestion/paper_scanner.py`, `ingestion/pipeline.py`, `judge.py`, `main.py`, `models/contracts.py`, `models/schemas.py`, `onboarding.py`, `picker.py`, `pipeline.py`, `scripts/run_gates.py`, `security/evm.py`, `security/holders.py`, `security/holders_provider.py`, `security/solana.py`, `social/heuristics.py`, `utils/http.py`, `utils/logging.py`, `utils/ratelimit.py`, `utils/retry.py`
- test: `tests/parity/test_parity.py`, `tests/test_arithmetic.py`, `tests/test_breakers.py`, `tests/test_breakers_pipeline.py`, `tests/test_cocoon.py`, `tests/test_config.py`, `tests/test_config_consumers.py`, `tests/test_discovery.py`, `tests/test_evm_adapter.py`, `tests/test_evm_security.py`, `tests/test_holders_security.py`, `tests/test_judge.py`, `tests/test_pipeline.py`, `tests/test_preflight.py`, `tests/test_risk.py`, `tests/test_risk_full.py`, `tests/test_scan_pipeline.py`, `tests/test_sizing.py`, `tests/test_social_handle.py`, `tests/test_social_heuristics.py`, `tests/test_solana_adapter.py`, `tests/test_solana_security.py`, `tests/test_telegram.py`, `tests/unit/test_m10_risk.py`, `tests/unit/test_m11_alerts.py`, `tests/unit/test_m12_orchestration.py`, `tests/unit/test_m1_contracts.py`, `tests/unit/test_m4_filters.py`, `tests/unit/test_m6_social.py`, `tests/unit/test_m7_judge.py`, `tests/unit/test_m8_scoring.py`, `tests/unit/test_m9_execution.py`

### `filters.age_minutes.min`

- default: `15`
- source: `alerts/telegram.py`, `config.py`, `dashboard.py`, `database/book.py`, `demo.py`, `execution/evm.py`, `execution/jupiter.py`, `execution/paper_market.py`, `execution/risk.py`, `execution/sizing.py`, `execution/solana.py`, `execution/supervisor.py`, `filters/arithmetic.py`, `filters/chain_security.py`, `ingestion/clients.py`, `ingestion/discovery.py`, `ingestion/normalization.py`, `ingestion/paper_scanner.py`, `ingestion/pipeline.py`, `judge.py`, `main.py`, `models/contracts.py`, `models/interfaces.py`, `models/schemas.py`, `onboarding.py`, `picker.py`, `pipeline.py`, `runtime.py`, `scripts/check_config_usage.py`, `scripts/run_gates.py`, `security/checker.py`, `security/holders.py`, `security/solana.py`, `simulate.py`, `social/heuristics.py`, `social/providers.py`, `utils/clock.py`, `utils/http.py`, `utils/ratelimit.py`, `utils/retry.py`
- test: `tests/parity/test_parity.py`, `tests/test_arithmetic.py`, `tests/test_book.py`, `tests/test_book_reservation_and_intent.py`, `tests/test_chain_security.py`, `tests/test_cocoon.py`, `tests/test_config.py`, `tests/test_config_consumers.py`, `tests/test_contracts.py`, `tests/test_demo_onboarding.py`, `tests/test_discovery.py`, `tests/test_evm_adapter.py`, `tests/test_executor.py`, `tests/test_holders_security.py`, `tests/test_http.py`, `tests/test_ingestion.py`, `tests/test_ingestion_pipeline.py`, `tests/test_judge.py`, `tests/test_new_modules.py`, `tests/test_no_social.py`, `tests/test_paper_scanner.py`, `tests/test_picker.py`, `tests/test_pipeline.py`, `tests/test_preflight.py`, `tests/test_ratelimit.py`, `tests/test_risk.py`, `tests/test_risk_full.py`, `tests/test_scan_pipeline.py`, `tests/test_schemas.py`, `tests/test_security_checker.py`, `tests/test_security_fail_closed.py`, `tests/test_simulation.py`, `tests/test_sizing.py`, `tests/test_social_handle.py`, `tests/test_social_heuristics.py`, `tests/test_social_providers.py`, `tests/test_solana_adapter.py`, `tests/test_solana_security.py`, `tests/test_solana_token2022_layout.py`, `tests/unit/test_m10_risk.py`, `tests/unit/test_m11_alerts.py`, `tests/unit/test_m12_orchestration.py`, `tests/unit/test_m1_contracts.py`, `tests/unit/test_m2_database.py`, `tests/unit/test_m3_ingestion.py`, `tests/unit/test_m4_filters.py`, `tests/unit/test_m5_chain_security.py`, `tests/unit/test_m6_social.py`, `tests/unit/test_m7_judge.py`, `tests/unit/test_m8_scoring.py`, `tests/unit/test_m9_execution.py`

### `filters.evm.fatal_goplus_flags`

- default: `['is_honeypot', 'cannot_buy', 'cannot_sell_all', 'is_blacklisted', 'is_whitelisted', 'transfer_pausable', 'trading_cooldown', 'slippage_modifiable', 'personal_slippage_modifiable', 'hidden_owner', 'owner_change_balance', 'selfdestruct', 'can_take_back_ownership']`
- source: `config.py`, `security/evm.py`
- test: `tests/test_config_consumers.py`

### `filters.evm.max_buy_tax`

- default: `0.05`
- source: `config.py`, `security/evm.py`
- test: `tests/test_config_consumers.py`

### `filters.evm.max_sell_tax`

- default: `0.05`
- source: `config.py`, `security/evm.py`
- test: `tests/test_config_consumers.py`

### `filters.evm.require_open_source`

- default: `True`
- source: `config.py`, `security/evm.py`
- test: `tests/test_config_consumers.py`

### `filters.holders.basis`

- default: `'circulating'`
- source: `config.py`, `security/holders.py`, `security/holders_provider.py`
- test: `tests/test_config_consumers.py`

### `filters.holders.cache_seconds`

- default: `120`
- source: `config.py`, `filters/chain_security.py`, `security/holders.py`, `social/cocoon.py`
- test: `tests/test_cocoon.py`, `tests/test_holders_security.py`, `tests/test_social_providers.py`

### `filters.holders.top10_max_pct`

- default: `60.0`
- source: `config.py`, `security/holders.py`
- test: `tests/test_holders_security.py`

### `filters.holders.top1_max_pct`

- default: `5.0`
- source: `config.py`, `security/holders.py`
- test: `tests/test_holders_security.py`

### `filters.honeypot_signature.buys_1h_min`

- default: `20`
- source: `config.py`, `filters/arithmetic.py`
- test: `tests/test_arithmetic.py`, `tests/unit/test_m4_filters.py`

### `filters.honeypot_signature.sells_1h_equals`

- default: `0`
- source: `config.py`, `filters/arithmetic.py`
- test: `tests/test_arithmetic.py`, `tests/unit/test_m4_filters.py`

### `filters.liquidity_usd_min`

- default: `12000`
- source: `config.py`, `dashboard.py`, `filters/arithmetic.py`
- test: `tests/test_arithmetic.py`, `tests/unit/test_m1_contracts.py`, `tests/unit/test_m4_filters.py`

### `filters.mcap_usd.max`

- default: `8000000`
- source: `alerts/telegram.py`, `config.py`, `dashboard.py`, `database/book.py`, `demo.py`, `execution/breakers.py`, `execution/evm.py`, `execution/jito.py`, `execution/jupiter.py`, `execution/paper_market.py`, `execution/preflight.py`, `execution/risk.py`, `execution/sizing.py`, `execution/solana.py`, `execution/supervisor.py`, `filters/arithmetic.py`, `ingestion/discovery.py`, `ingestion/paper_scanner.py`, `ingestion/pipeline.py`, `judge.py`, `main.py`, `models/contracts.py`, `models/schemas.py`, `onboarding.py`, `picker.py`, `pipeline.py`, `scripts/run_gates.py`, `security/evm.py`, `security/holders.py`, `security/holders_provider.py`, `security/solana.py`, `social/heuristics.py`, `utils/http.py`, `utils/logging.py`, `utils/ratelimit.py`, `utils/retry.py`
- test: `tests/parity/test_parity.py`, `tests/test_arithmetic.py`, `tests/test_breakers.py`, `tests/test_breakers_pipeline.py`, `tests/test_cocoon.py`, `tests/test_config.py`, `tests/test_config_consumers.py`, `tests/test_discovery.py`, `tests/test_evm_adapter.py`, `tests/test_evm_security.py`, `tests/test_holders_security.py`, `tests/test_judge.py`, `tests/test_pipeline.py`, `tests/test_preflight.py`, `tests/test_risk.py`, `tests/test_risk_full.py`, `tests/test_scan_pipeline.py`, `tests/test_sizing.py`, `tests/test_social_handle.py`, `tests/test_social_heuristics.py`, `tests/test_solana_adapter.py`, `tests/test_solana_security.py`, `tests/test_telegram.py`, `tests/unit/test_m10_risk.py`, `tests/unit/test_m11_alerts.py`, `tests/unit/test_m12_orchestration.py`, `tests/unit/test_m1_contracts.py`, `tests/unit/test_m4_filters.py`, `tests/unit/test_m6_social.py`, `tests/unit/test_m7_judge.py`, `tests/unit/test_m8_scoring.py`, `tests/unit/test_m9_execution.py`

### `filters.mcap_usd.min`

- default: `60000`
- source: `alerts/telegram.py`, `config.py`, `dashboard.py`, `database/book.py`, `demo.py`, `execution/evm.py`, `execution/jupiter.py`, `execution/paper_market.py`, `execution/risk.py`, `execution/sizing.py`, `execution/solana.py`, `execution/supervisor.py`, `filters/arithmetic.py`, `filters/chain_security.py`, `ingestion/clients.py`, `ingestion/discovery.py`, `ingestion/normalization.py`, `ingestion/paper_scanner.py`, `ingestion/pipeline.py`, `judge.py`, `main.py`, `models/contracts.py`, `models/interfaces.py`, `models/schemas.py`, `onboarding.py`, `picker.py`, `pipeline.py`, `runtime.py`, `scripts/check_config_usage.py`, `scripts/run_gates.py`, `security/checker.py`, `security/holders.py`, `security/solana.py`, `simulate.py`, `social/heuristics.py`, `social/providers.py`, `utils/clock.py`, `utils/http.py`, `utils/ratelimit.py`, `utils/retry.py`
- test: `tests/parity/test_parity.py`, `tests/test_arithmetic.py`, `tests/test_book.py`, `tests/test_book_reservation_and_intent.py`, `tests/test_chain_security.py`, `tests/test_cocoon.py`, `tests/test_config.py`, `tests/test_config_consumers.py`, `tests/test_contracts.py`, `tests/test_demo_onboarding.py`, `tests/test_discovery.py`, `tests/test_evm_adapter.py`, `tests/test_executor.py`, `tests/test_holders_security.py`, `tests/test_http.py`, `tests/test_ingestion.py`, `tests/test_ingestion_pipeline.py`, `tests/test_judge.py`, `tests/test_new_modules.py`, `tests/test_no_social.py`, `tests/test_paper_scanner.py`, `tests/test_picker.py`, `tests/test_pipeline.py`, `tests/test_preflight.py`, `tests/test_ratelimit.py`, `tests/test_risk.py`, `tests/test_risk_full.py`, `tests/test_scan_pipeline.py`, `tests/test_schemas.py`, `tests/test_security_checker.py`, `tests/test_security_fail_closed.py`, `tests/test_simulation.py`, `tests/test_sizing.py`, `tests/test_social_handle.py`, `tests/test_social_heuristics.py`, `tests/test_social_providers.py`, `tests/test_solana_adapter.py`, `tests/test_solana_security.py`, `tests/test_solana_token2022_layout.py`, `tests/unit/test_m10_risk.py`, `tests/unit/test_m11_alerts.py`, `tests/unit/test_m12_orchestration.py`, `tests/unit/test_m1_contracts.py`, `tests/unit/test_m2_database.py`, `tests/unit/test_m3_ingestion.py`, `tests/unit/test_m4_filters.py`, `tests/unit/test_m5_chain_security.py`, `tests/unit/test_m6_social.py`, `tests/unit/test_m7_judge.py`, `tests/unit/test_m8_scoring.py`, `tests/unit/test_m9_execution.py`

### `filters.sell_ratio.min_share`

- default: `0.15`
- source: `config.py`, `filters/arithmetic.py`
- test: `tests/test_arithmetic.py`, `tests/test_config_consumers.py`, `tests/unit/test_m4_filters.py`

### `filters.sell_ratio.trades_1h_greater_than`

- default: `50`
- source: `config.py`, `filters/arithmetic.py`
- test: `tests/test_config_consumers.py`

### `filters.token2022.max_transfer_fee_bps`

- default: `500`
- source: `config.py`, `security/solana.py`
- test: `tests/test_config_consumers.py`

### `filters.tx_count_24h_min`

- default: `150`
- source: `config.py`, `dashboard.py`, `filters/arithmetic.py`
- test: `tests/test_arithmetic.py`, `tests/unit/test_m4_filters.py`

### `filters.volume_24h_usd_min`

- default: `40000`
- source: `config.py`, `dashboard.py`, `filters/arithmetic.py`
- test: `tests/test_arithmetic.py`, `tests/unit/test_m1_contracts.py`, `tests/unit/test_m4_filters.py`

### `http.max_response_bytes`

- default: `2097152`
- source: `config.py`, `utils/http.py`
- test: `tests/test_config_consumers.py`

### `http.rate_limits_per_minute.base_rpc`

- default: `60`
- source: `execution/evm.py`
- test: `tests/test_config_consumers.py`, `tests/test_new_modules.py`

### `http.rate_limits_per_minute.bsc_rpc`

- default: `60`
- source: `execution/evm.py`
- test: `tests/test_config_consumers.py`

### `http.rate_limits_per_minute.dexscreener_profiles`

- default: `50`
- source: `ingestion/clients.py`
- test: `tests/test_config_consumers.py`

### `http.rate_limits_per_minute.dexscreener_tokens`

- default: `240`
- source: `ingestion/clients.py`
- test: `tests/test_config_consumers.py`

### `http.rate_limits_per_minute.geckoterminal`

- default: `25`
- source: `config.py`, `demo.py`, `ingestion/clients.py`, `ingestion/discovery.py`, `ingestion/paper_scanner.py`, `ingestion/pipeline.py`, `models/schemas.py`, `runtime.py`
- test: `tests/parity/test_parity.py`, `tests/test_arithmetic.py`, `tests/test_chain_security.py`, `tests/test_cocoon.py`, `tests/test_config_consumers.py`, `tests/test_discovery.py`, `tests/test_ingestion.py`, `tests/test_ingestion_pipeline.py`, `tests/test_paper_scanner.py`, `tests/test_pipeline.py`, `tests/test_scan_pipeline.py`, `tests/test_schemas.py`, `tests/test_security_checker.py`, `tests/test_security_fail_closed.py`, `tests/unit/test_m12_orchestration.py`, `tests/unit/test_m1_contracts.py`, `tests/unit/test_m3_ingestion.py`, `tests/unit/test_m4_filters.py`, `tests/unit/test_m5_chain_security.py`, `tests/unit/test_m6_social.py`, `tests/unit/test_m7_judge.py`, `tests/unit/test_m8_scoring.py`

### `http.rate_limits_per_minute.goplus`

- default: `30`
- source: `config.py`, `filters/chain_security.py`, `security/checker.py`, `security/evm.py`
- test: `tests/test_config_consumers.py`, `tests/test_evm_security.py`, `tests/test_security_checker.py`, `tests/unit/test_m5_chain_security.py`, `tests/unit/test_m9_execution.py`

### `http.rate_limits_per_minute.holders`

- default: `30`
- source: `config.py`, `database/book.py`, `filters/chain_security.py`, `judge.py`, `models/schemas.py`, `runtime.py`, `scripts/check_repo.py`, `security/checker.py`, `security/holders.py`, `security/holders_provider.py`
- test: `tests/test_chain_security.py`, `tests/test_config.py`, `tests/test_config_consumers.py`, `tests/test_holders_security.py`, `tests/test_new_modules.py`, `tests/test_runtime.py`, `tests/test_security_checker.py`, `tests/test_security_fail_closed.py`, `tests/unit/test_m5_chain_security.py`, `tests/unit/test_m7_judge.py`

### `http.rate_limits_per_minute.honeypot_is`

- default: `30`
- source: `config.py`, `security/checker.py`, `security/evm.py`
- test: `tests/test_chain_security.py`, `tests/test_config_consumers.py`, `tests/test_evm_security.py`, `tests/test_security_checker.py`, `tests/test_security_fail_closed.py`, `tests/unit/test_m9_execution.py`

### `http.rate_limits_per_minute.jito`

- default: `50`
- source: `config.py`, `execution/jito.py`, `execution/solana.py`
- test: `tests/test_config_consumers.py`, `tests/test_solana_adapter.py`, `tests/unit/test_m9_execution.py`

### `http.rate_limits_per_minute.jupiter`

- default: `50`
- source: `config.py`, `execution/jupiter.py`, `execution/solana.py`
- test: `tests/test_book_reservation_and_intent.py`, `tests/test_config_consumers.py`, `tests/test_executor.py`, `tests/test_pipeline.py`, `tests/test_preflight.py`, `tests/test_sizing.py`, `tests/test_solana_adapter.py`, `tests/unit/test_m10_risk.py`, `tests/unit/test_m8_scoring.py`, `tests/unit/test_m9_execution.py`

### `http.rate_limits_per_minute.social`

- default: `30`
- source: `alerts/telegram.py`, `config.py`, `dashboard.py`, `database/book.py`, `demo.py`, `execution/sizing.py`, `ingestion/paper_scanner.py`, `judge.py`, `main.py`, `models/contracts.py`, `models/interfaces.py`, `models/schemas.py`, `onboarding.py`, `picker.py`, `pipeline.py`, `runtime.py`, `scripts/check_traceability.py`, `simulate.py`, `social/cocoon.py`, `social/providers.py`
- test: `tests/parity/test_parity.py`, `tests/test_arithmetic.py`, `tests/test_book_reservation_and_intent.py`, `tests/test_cocoon.py`, `tests/test_config.py`, `tests/test_judge.py`, `tests/test_no_social.py`, `tests/test_picker.py`, `tests/test_pipeline.py`, `tests/test_scan_pipeline.py`, `tests/test_schemas.py`, `tests/test_sizing.py`, `tests/test_social_handle.py`, `tests/test_social_heuristics.py`, `tests/test_social_providers.py`, `tests/unit/test_m11_alerts.py`, `tests/unit/test_m12_orchestration.py`, `tests/unit/test_m3_ingestion.py`, `tests/unit/test_m4_filters.py`, `tests/unit/test_m6_social.py`, `tests/unit/test_m7_judge.py`, `tests/unit/test_m8_scoring.py`, `tests/unit/test_migration_script.py`

### `http.rate_limits_per_minute.solana_rpc`

- default: `60`
- source: `runtime.py`, `security/checker.py`, `security/solana_rpc.py`
- test: `tests/test_config_consumers.py`, `tests/test_security_checker.py`, `tests/test_security_fail_closed.py`

### `http.rate_limits_per_minute.telegram`

- default: `20`
- source: `alerts/telegram.py`, `config.py`, `dashboard.py`, `execution/telegram.py`, `main.py`, `onboarding.py`
- test: `tests/test_config.py`, `tests/test_config_consumers.py`, `tests/test_new_modules.py`, `tests/test_telegram.py`, `tests/unit/test_m11_alerts.py`

### `http.retry.initial_backoff_seconds`

- default: `2`
- source: `config.py`, `utils/http.py`
- test: `tests/test_config_consumers.py`

### `http.retry.max_backoff_seconds`

- default: `30`
- source: `config.py`, `utils/http.py`
- test: `tests/test_config_consumers.py`

### `http.retry.max_retries`

- default: `4`
- source: `alerts/telegram.py`, `config.py`, `judge.py`, `onboarding.py`, `utils/http.py`, `utils/retry.py`
- test: `tests/test_config_consumers.py`

### `http.timeout_connect_seconds`

- default: `3`
- source: `config.py`, `utils/http.py`
- test: `tests/test_config_consumers.py`

### `http.timeout_total_seconds`

- default: `10`
- source: `config.py`, `utils/http.py`
- test: `tests/test_config_consumers.py`

### `http.user_agent`

- default: `'aegis-desk/0.1'`
- source: `config.py`, `ingestion/clients.py`, `ingestion/paper_scanner.py`, `runtime.py`, `utils/http.py`
- test: `tests/test_config_consumers.py`

### `ingestion.dexscreener_base_url`

- default: `'https://api.dexscreener.com'`
- source: `config.py`, `runtime.py`
- test: `tests/test_config_consumers.py`

### `ingestion.dexscreener_batch_size`

- default: `30`
- source: `config.py`, `ingestion/discovery.py`, `runtime.py`
- test: `tests/test_discovery.py`

### `ingestion.dexscreener_max_pool_age_hours`

- default: `72`
- source: `config.py`, `ingestion/discovery.py`
- test: `tests/test_discovery.py`

### `ingestion.geckoterminal_base_url`

- default: `'https://api.geckoterminal.com/api/v2'`
- source: `config.py`, `ingestion/paper_scanner.py`, `runtime.py`
- test: `tests/test_config_consumers.py`

### `ingestion.include_top_volume_pools`

- default: `True`
- source: `config.py`, `ingestion/discovery.py`
- test: `tests/test_config_consumers.py`

### `ingestion.include_trending_pools`

- default: `True`
- source: `config.py`, `ingestion/discovery.py`
- test: `tests/test_config_consumers.py`

### `ingestion.new_pools_pages.base`

- default: `1`
- source: `alerts/telegram.py`, `config.py`, `database/book.py`, `database/db.py`, `demo.py`, `execution/broker.py`, `execution/evm.py`, `execution/jupiter.py`, `execution/paper_market.py`, `execution/sizing.py`, `execution/solana.py`, `filters/chain_security.py`, `ingestion/clients.py`, `ingestion/discovery.py`, `ingestion/paper_scanner.py`, `ingestion/pipeline.py`, `judge.py`, `main.py`, `models/contracts.py`, `models/interfaces.py`, `models/schemas.py`, `onboarding.py`, `picker.py`, `pipeline.py`, `runtime.py`, `scripts/check_traceability.py`, `scripts/migrate_db_v1_to_v2.py`, `security/checker.py`, `security/evm.py`, `security/holders_provider.py`, `security/solana.py`, `security/solana_rpc.py`, `simulate.py`, `utils/address.py`
- test: `tests/parity/test_parity.py`, `tests/test_address.py`, `tests/test_book.py`, `tests/test_book_close.py`, `tests/test_book_reservation_and_intent.py`, `tests/test_chain_security.py`, `tests/test_cocoon.py`, `tests/test_config.py`, `tests/test_config_consumers.py`, `tests/test_dashboard.py`, `tests/test_db.py`, `tests/test_discovery.py`, `tests/test_evm_adapter.py`, `tests/test_evm_security.py`, `tests/test_executor_live_paper.py`, `tests/test_ingestion.py`, `tests/test_ingestion_pipeline.py`, `tests/test_judge.py`, `tests/test_new_modules.py`, `tests/test_no_social.py`, `tests/test_paper_scanner.py`, `tests/test_picker.py`, `tests/test_preflight.py`, `tests/test_runtime.py`, `tests/test_scan_pipeline.py`, `tests/test_schemas.py`, `tests/test_security_fail_closed.py`, `tests/test_simulation.py`, `tests/test_sizing.py`, `tests/test_social_handle.py`, `tests/test_social_providers.py`, `tests/test_solana_adapter.py`, `tests/test_solana_token2022_layout.py`, `tests/unit/test_m10_risk.py`, `tests/unit/test_m11_alerts.py`, `tests/unit/test_m12_orchestration.py`, `tests/unit/test_m13_hardening.py`, `tests/unit/test_m1_contracts.py`, `tests/unit/test_m2_database.py`, `tests/unit/test_m3_ingestion.py`, `tests/unit/test_m5_chain_security.py`, `tests/unit/test_m7_judge.py`, `tests/unit/test_m9_execution.py`, `tests/unit/test_migration_script.py`

### `ingestion.new_pools_pages.bsc`

- default: `1`
- source: `alerts/telegram.py`, `config.py`, `database/book.py`, `execution/evm.py`, `execution/paper_market.py`, `filters/chain_security.py`, `ingestion/discovery.py`, `ingestion/pipeline.py`, `models/contracts.py`, `security/checker.py`, `security/evm.py`, `security/holders_provider.py`, `utils/address.py`
- test: `tests/test_address.py`, `tests/test_config.py`, `tests/test_config_consumers.py`, `tests/test_evm_adapter.py`, `tests/test_evm_security.py`, `tests/test_security_checker.py`, `tests/test_security_fail_closed.py`, `tests/unit/test_m11_alerts.py`

### `ingestion.new_pools_pages.solana`

- default: `3`
- source: `alerts/telegram.py`, `config.py`, `dashboard.py`, `database/book.py`, `demo.py`, `execution/jupiter.py`, `execution/paper_market.py`, `execution/solana.py`, `filters/chain_security.py`, `ingestion/discovery.py`, `ingestion/pipeline.py`, `models/contracts.py`, `onboarding.py`, `pipeline.py`, `runtime.py`, `security/checker.py`, `security/holders_provider.py`, `security/solana.py`, `security/solana_rpc.py`, `simulate.py`, `utils/address.py`
- test: `tests/parity/test_parity.py`, `tests/test_address.py`, `tests/test_arithmetic.py`, `tests/test_book_close.py`, `tests/test_book_reservation_and_intent.py`, `tests/test_chain_security.py`, `tests/test_cocoon.py`, `tests/test_config.py`, `tests/test_config_consumers.py`, `tests/test_contracts.py`, `tests/test_dashboard.py`, `tests/test_demo_onboarding.py`, `tests/test_discovery.py`, `tests/test_executor.py`, `tests/test_executor_live_paper.py`, `tests/test_holders_security.py`, `tests/test_ingestion.py`, `tests/test_ingestion_pipeline.py`, `tests/test_judge.py`, `tests/test_new_modules.py`, `tests/test_no_social.py`, `tests/test_paper_scanner.py`, `tests/test_picker.py`, `tests/test_pipeline.py`, `tests/test_preflight.py`, `tests/test_risk.py`, `tests/test_risk_full.py`, `tests/test_scan_pipeline.py`, `tests/test_schemas.py`, `tests/test_security_checker.py`, `tests/test_security_fail_closed.py`, `tests/test_sizing.py`, `tests/test_social_handle.py`, `tests/test_social_providers.py`, `tests/test_solana_adapter.py`, `tests/test_solana_security.py`, `tests/test_solana_token2022_layout.py`, `tests/unit/test_m10_risk.py`, `tests/unit/test_m11_alerts.py`, `tests/unit/test_m12_orchestration.py`, `tests/unit/test_m13_hardening.py`, `tests/unit/test_m1_contracts.py`, `tests/unit/test_m2_database.py`, `tests/unit/test_m3_ingestion.py`, `tests/unit/test_m4_filters.py`, `tests/unit/test_m5_chain_security.py`, `tests/unit/test_m6_social.py`, `tests/unit/test_m7_judge.py`, `tests/unit/test_m8_scoring.py`, `tests/unit/test_m9_execution.py`, `tests/unit/test_migration_script.py`

### `llm.api_key`

- default: `'${OPENAI_API_KEY:-}'`
- source: `config.py`, `dashboard.py`, `execution/jupiter.py`, `execution/solana.py`, `judge.py`, `main.py`, `onboarding.py`, `runtime.py`, `security/holders_provider.py`, `social/providers.py`
- test: `tests/test_config_consumers.py`, `tests/test_judge.py`, `tests/test_new_modules.py`, `tests/test_paper_scanner.py`, `tests/test_runtime.py`, `tests/unit/test_m7_judge.py`, `tests/unit/test_m9_execution.py`

### `llm.base_url`

- default: `'${LLM_BASE_URL:-}'`
- source: `config.py`, `execution/jupiter.py`, `execution/solana.py`, `filters/chain_security.py`, `ingestion/clients.py`, `ingestion/paper_scanner.py`, `judge.py`, `onboarding.py`, `runtime.py`, `security/evm.py`, `security/holders_provider.py`
- test: `tests/test_config_consumers.py`, `tests/test_ingestion.py`, `tests/test_judge.py`, `tests/unit/test_m7_judge.py`, `tests/unit/test_m9_execution.py`

### `llm.max_concurrency`

- default: `5`
- source: `config.py`, `judge.py`
- test: `tests/test_judge.py`, `tests/unit/test_m7_judge.py`

### `llm.model`

- default: `'${LLM_MODEL:-gpt-4o-mini}'`
- source: `config.py`, `dashboard.py`, `database/book.py`, `demo.py`, `execution/breakers.py`, `execution/broker.py`, `execution/evm.py`, `execution/executor.py`, `execution/jupiter.py`, `execution/paper_market.py`, `execution/preflight.py`, `execution/risk.py`, `execution/risk_engine.py`, `execution/sizing.py`, `execution/solana.py`, `filters/arithmetic.py`, `filters/chain_security.py`, `ingestion/clients.py`, `ingestion/discovery.py`, `ingestion/normalization.py`, `ingestion/paper_scanner.py`, `ingestion/pipeline.py`, `judge.py`, `main.py`, `models/contracts.py`, `models/interfaces.py`, `models/schemas.py`, `onboarding.py`, `picker.py`, `pipeline.py`, `runtime.py`, `scripts/check_traceability.py`, `security/checker.py`, `security/evm.py`, `security/fakes.py`, `security/holders.py`, `security/holders_provider.py`, `security/solana.py`, `simulate.py`, `social/cocoon.py`, `social/heuristics.py`, `social/providers.py`, `utils/address.py`
- test: `tests/parity/test_parity.py`, `tests/test_address.py`, `tests/test_arithmetic.py`, `tests/test_book_reservation_and_intent.py`, `tests/test_breakers_pipeline.py`, `tests/test_chain_security.py`, `tests/test_clock.py`, `tests/test_cocoon.py`, `tests/test_config_consumers.py`, `tests/test_contracts.py`, `tests/test_dashboard.py`, `tests/test_demo_onboarding.py`, `tests/test_discovery.py`, `tests/test_evm_adapter.py`, `tests/test_evm_security.py`, `tests/test_executor.py`, `tests/test_executor_live_paper.py`, `tests/test_holders_security.py`, `tests/test_ingestion.py`, `tests/test_ingestion_pipeline.py`, `tests/test_judge.py`, `tests/test_new_modules.py`, `tests/test_no_social.py`, `tests/test_paper_scanner.py`, `tests/test_picker.py`, `tests/test_pipeline.py`, `tests/test_preflight.py`, `tests/test_risk.py`, `tests/test_risk_full.py`, `tests/test_runtime.py`, `tests/test_scan_pipeline.py`, `tests/test_schemas.py`, `tests/test_security_checker.py`, `tests/test_security_fail_closed.py`, `tests/test_sizing.py`, `tests/test_social_heuristics.py`, `tests/test_social_providers.py`, `tests/test_solana_adapter.py`, `tests/test_solana_security.py`, `tests/test_solana_token2022_layout.py`, `tests/unit/test_m10_risk.py`, `tests/unit/test_m12_orchestration.py`, `tests/unit/test_m1_contracts.py`, `tests/unit/test_m3_ingestion.py`, `tests/unit/test_m4_filters.py`, `tests/unit/test_m5_chain_security.py`, `tests/unit/test_m6_social.py`, `tests/unit/test_m7_judge.py`, `tests/unit/test_m8_scoring.py`, `tests/unit/test_m9_execution.py`

### `llm.temperature`

- default: `0.0`
- source: `config.py`, `judge.py`
- test: `tests/test_judge.py`, `tests/unit/test_m7_judge.py`

### `llm.thresholds.max_concentration_exit_risk`

- default: `0.55`
- source: `judge.py`
- test: `tests/test_judge.py`, `tests/unit/test_m7_judge.py`

### `llm.thresholds.max_momentum_spent`

- default: `0.6`
- source: `judge.py`
- test: `tests/test_judge.py`, `tests/unit/test_m7_judge.py`

### `llm.thresholds.min_authenticity`

- default: `1.0`
- source: `judge.py`
- test: `tests/test_judge.py`, `tests/unit/test_m7_judge.py`

### `llm.thresholds.min_crowd_prob`

- default: `0.55`
- source: `judge.py`
- test: `tests/test_judge.py`, `tests/unit/test_m7_judge.py`

### `llm.thresholds_no_social.max_concentration_exit_risk`

- default: `0.45`
- source: `judge.py`
- test: `tests/test_judge.py`, `tests/unit/test_m7_judge.py`

### `llm.thresholds_no_social.max_momentum_spent`

- default: `0.5`
- source: `judge.py`
- test: `tests/test_judge.py`, `tests/unit/test_m7_judge.py`

### `llm.thresholds_no_social.min_crowd_prob`

- default: `0.7`
- source: `judge.py`
- test: `tests/test_judge.py`, `tests/unit/test_m7_judge.py`

### `llm.timeout_ms`

- default: `1200`
- source: `config.py`, `database/db.py`, `demo.py`, `judge.py`, `main.py`, `simulate.py`
- test: `tests/test_book.py`, `tests/test_config_consumers.py`, `tests/test_judge.py`, `tests/unit/test_m7_judge.py`

### `mode.live_confirm_env`

- default: `'LIVE_TRADING_CONFIRM'`
- source: `config.py`
- test: `tests/test_config_consumers.py`

### `mode.live_confirm_value`

- default: `'I_ACCEPT_REAL_FUNDS_RISK'`
- source: `config.py`
- test: `tests/test_config_consumers.py`

### `mode.paper_trading`

- default: `'${PAPER_TRADING:-true}'`
- source: `config.py`, `dashboard.py`, `execution/executor.py`, `ingestion/paper_scanner.py`, `main.py`, `pipeline.py`
- test: `tests/test_config.py`, `tests/test_executor.py`, `tests/test_executor_live_paper.py`, `tests/test_paper_scanner.py`, `tests/test_pipeline.py`, `tests/unit/test_m1_contracts.py`

### `paper.simulate_network_costs`

- default: `True`
- source: `config.py`, `execution/executor.py`
- test: `tests/unit/test_m9_execution.py`

### `paper.simulated_native_usd`

- default: `150`
- source: `config.py`, `execution/executor.py`
- test: `tests/unit/test_m9_execution.py`

### `paper.simulated_slippage_pct`

- default: `1.0`
- source: `config.py`, `execution/executor.py`, `execution/paper_market.py`
- test: `tests/test_executor.py`, `tests/unit/test_m9_execution.py`

### `paper.simulated_spendable_native_raw`

- default: `5000000000`
- source: `config.py`, `pipeline.py`
- test: `tests/test_config_consumers.py`

### `paper.simulated_spendable_raw_by_asset.BASE`

- default: `1000000000`
- source: `alerts/telegram.py`, `config.py`, `dashboard.py`, `onboarding.py`
- test: `tests/test_config.py`, `tests/unit/test_m12_orchestration.py`

### `paper.simulated_spendable_raw_by_asset.SOL`

- default: `5000000000`
- source: `config.py`, `demo.py`, `execution/jupiter.py`, `execution/solana.py`, `filters/chain_security.py`, `onboarding.py`, `security/solana.py`
- test: `tests/test_arithmetic.py`, `tests/test_book_reservation_and_intent.py`, `tests/test_config.py`, `tests/test_config_consumers.py`, `tests/test_contracts.py`, `tests/test_discovery.py`, `tests/test_ingestion.py`, `tests/test_ingestion_pipeline.py`, `tests/test_new_modules.py`, `tests/test_paper_scanner.py`, `tests/test_pipeline.py`, `tests/test_preflight.py`, `tests/test_scan_pipeline.py`, `tests/test_schemas.py`, `tests/test_sizing.py`, `tests/test_solana_adapter.py`, `tests/test_solana_security.py`, `tests/unit/test_m10_risk.py`, `tests/unit/test_m1_contracts.py`, `tests/unit/test_m2_database.py`, `tests/unit/test_m3_ingestion.py`, `tests/unit/test_m4_filters.py`, `tests/unit/test_m6_social.py`, `tests/unit/test_m8_scoring.py`

### `paper.starting_bankroll_usd`

- default: `1000`
- source: `config.py`, `dashboard.py`, `demo.py`, `main.py`, `pipeline.py`
- test: `tests/test_config_consumers.py`

### `risk.assumed_lp_fee_pct`

- default: `0.3`
- source: `config.py`, `execution/sizing.py`
- test: `tests/test_risk.py`, `tests/test_risk_full.py`, `tests/unit/test_m10_risk.py`, `tests/unit/test_m8_scoring.py`

### `risk.blind_exit_after_seconds`

- default: `60`
- source: `config.py`, `execution/risk.py`
- test: `tests/test_risk.py`, `tests/test_risk_full.py`, `tests/unit/test_m10_risk.py`, `tests/unit/test_m8_scoring.py`

### `risk.breakeven_stop_pct`

- default: `2`
- source: `config.py`, `demo.py`, `execution/risk.py`
- test: `tests/test_risk.py`, `tests/test_risk_full.py`, `tests/unit/test_m10_risk.py`, `tests/unit/test_m8_scoring.py`

### `risk.breakeven_trigger_pct`

- default: `20`
- source: `config.py`, `demo.py`, `execution/risk.py`
- test: `tests/test_risk.py`, `tests/test_risk_full.py`, `tests/unit/test_m10_risk.py`, `tests/unit/test_m8_scoring.py`

### `risk.circuit_breaker.consecutive_losses`

- default: `3`
- source: `config.py`, `dashboard.py`, `database/book.py`, `demo.py`, `execution/breakers.py`, `main.py`
- test: `tests/test_book_close.py`, `tests/test_risk.py`, `tests/test_risk_full.py`, `tests/unit/test_m10_risk.py`, `tests/unit/test_m8_scoring.py`

### `risk.circuit_breaker.drawdown_pct`

- default: `10`
- source: `config.py`, `dashboard.py`, `database/book.py`, `demo.py`, `execution/breakers.py`, `main.py`
- test: `tests/test_risk.py`, `tests/test_risk_full.py`, `tests/unit/test_m10_risk.py`, `tests/unit/test_m8_scoring.py`

### `risk.circuit_breaker.drawdown_window_seconds`

- default: `86400`
- source: `config.py`
- test: `tests/test_risk.py`, `tests/test_risk_full.py`, `tests/unit/test_m10_risk.py`, `tests/unit/test_m8_scoring.py`

### `risk.circuit_breaker.halt_seconds`

- default: `7200`
- source: `config.py`
- test: `tests/test_risk.py`, `tests/test_risk_full.py`, `tests/unit/test_m10_risk.py`, `tests/unit/test_m8_scoring.py`

### `risk.heartbeat_seconds`

- default: `5`
- source: `config.py`
- test: `tests/test_risk.py`, `tests/test_risk_full.py`, `tests/unit/test_m10_risk.py`, `tests/unit/test_m8_scoring.py`

### `risk.initial_stop_pct`

- default: `15`
- source: `config.py`, `dashboard.py`, `demo.py`, `execution/risk.py`, `pipeline.py`
- test: `tests/test_risk.py`, `tests/test_risk_full.py`, `tests/unit/test_m10_risk.py`, `tests/unit/test_m8_scoring.py`

### `risk.liquidity_collapse_pct`

- default: `50`
- source: `config.py`, `execution/risk.py`
- test: `tests/test_risk.py`, `tests/test_risk_full.py`, `tests/unit/test_m10_risk.py`, `tests/unit/test_m8_scoring.py`

### `risk.max_pool_fraction`

- default: `0.01`
- source: `config.py`, `execution/sizing.py`
- test: `tests/test_risk.py`, `tests/test_risk_full.py`, `tests/test_sizing.py`, `tests/unit/test_m10_risk.py`, `tests/unit/test_m8_scoring.py`

### `risk.max_position_usd`

- default: `100.0`
- source: `config.py`, `dashboard.py`, `demo.py`, `execution/sizing.py`
- test: `tests/test_risk.py`, `tests/test_risk_full.py`, `tests/test_sizing.py`, `tests/unit/test_m10_risk.py`, `tests/unit/test_m1_contracts.py`, `tests/unit/test_m8_scoring.py`

### `risk.max_price_age_seconds`

- default: `15`
- source: `config.py`, `execution/risk.py`
- test: `tests/test_risk.py`, `tests/test_risk_full.py`, `tests/unit/test_m10_risk.py`, `tests/unit/test_m8_scoring.py`

### `risk.max_round_trip_cost_pct`

- default: `4.0`
- source: `config.py`, `execution/sizing.py`
- test: `tests/test_risk.py`, `tests/test_risk_full.py`, `tests/test_sizing.py`, `tests/unit/test_m10_risk.py`, `tests/unit/test_m8_scoring.py`

### `risk.min_position_usd`

- default: `5.0`
- source: `config.py`, `dashboard.py`, `execution/sizing.py`
- test: `tests/test_risk.py`, `tests/test_risk_full.py`, `tests/test_sizing.py`, `tests/unit/test_m10_risk.py`, `tests/unit/test_m8_scoring.py`

### `risk.moonbag_trail_pct`

- default: `20`
- source: `config.py`, `demo.py`, `execution/risk.py`
- test: `tests/test_risk.py`, `tests/test_risk_full.py`, `tests/unit/test_m10_risk.py`, `tests/unit/test_m8_scoring.py`

### `risk.native_reserve_usd`

- default: `5`
- source: `config.py`, `execution/sizing.py`, `models/contracts.py`, `pipeline.py`
- test: `tests/test_contracts.py`, `tests/test_risk.py`, `tests/test_risk_full.py`, `tests/test_sizing.py`, `tests/unit/test_m10_risk.py`, `tests/unit/test_m8_scoring.py`

### `risk.position_size_pct_of_bankroll`

- default: `1.5`
- source: `config.py`, `dashboard.py`, `demo.py`, `execution/sizing.py`
- test: `tests/test_risk.py`, `tests/test_risk_full.py`, `tests/test_sizing.py`, `tests/unit/test_m10_risk.py`, `tests/unit/test_m8_scoring.py`

### `risk.preflight.max_liquidity_drop_pct`

- default: `20`
- source: `config.py`, `execution/preflight.py`
- test: `tests/test_preflight.py`, `tests/test_risk.py`, `tests/test_risk_full.py`, `tests/unit/test_m10_risk.py`, `tests/unit/test_m8_scoring.py`

### `risk.preflight.max_price_impact_pct`

- default: `3`
- source: `config.py`, `execution/evm.py`, `execution/jupiter.py`, `execution/preflight.py`, `execution/solana.py`
- test: `tests/test_config_consumers.py`, `tests/test_evm_adapter.py`, `tests/test_preflight.py`, `tests/test_risk.py`, `tests/test_risk_full.py`, `tests/test_solana_adapter.py`, `tests/unit/test_m10_risk.py`, `tests/unit/test_m8_scoring.py`

### `risk.preflight.max_price_move_pct`

- default: `5`
- source: `config.py`, `execution/preflight.py`
- test: `tests/test_preflight.py`, `tests/test_risk.py`, `tests/test_risk_full.py`, `tests/unit/test_m10_risk.py`, `tests/unit/test_m8_scoring.py`

### `risk.time_stop_band_pct`

- default: `5`
- source: `config.py`, `execution/risk.py`
- test: `tests/test_risk.py`, `tests/test_risk_full.py`, `tests/unit/test_m10_risk.py`, `tests/unit/test_m8_scoring.py`

### `risk.time_stop_minutes`

- default: `45`
- source: `config.py`, `dashboard.py`, `execution/risk.py`
- test: `tests/test_risk.py`, `tests/test_risk_full.py`, `tests/unit/test_m10_risk.py`, `tests/unit/test_m8_scoring.py`

### `risk.tp2_sell_fraction`

- default: `0.5`
- source: `config.py`, `demo.py`, `execution/risk.py`, `main.py`
- test: `tests/test_risk.py`, `tests/test_risk_full.py`, `tests/unit/test_m10_risk.py`, `tests/unit/test_m8_scoring.py`

### `risk.tp2_trigger_pct`

- default: `100`
- source: `config.py`, `demo.py`, `execution/risk.py`
- test: `tests/test_risk.py`, `tests/test_risk_full.py`, `tests/unit/test_m10_risk.py`, `tests/unit/test_m8_scoring.py`

### `risk.trail_pct`

- default: `15`
- source: `config.py`, `demo.py`, `execution/risk.py`
- test: `tests/test_risk.py`, `tests/test_risk_full.py`, `tests/unit/test_m10_risk.py`, `tests/unit/test_m8_scoring.py`

### `risk.trail_trigger_pct`

- default: `40`
- source: `config.py`, `demo.py`, `execution/risk.py`
- test: `tests/test_risk.py`, `tests/test_risk_full.py`, `tests/unit/test_m10_risk.py`, `tests/unit/test_m8_scoring.py`

### `runtime.cycle_timeout_seconds`

- default: `120`
- source: `config.py`, `dashboard.py`, `ingestion/paper_scanner.py`
- test: `tests/test_config_consumers.py`

### `runtime.db_path`

- default: `'${DATABASE_PATH:-desk.db}'`
- source: `config.py`, `dashboard.py`, `database/db.py`, `demo.py`, `main.py`, `scripts/migrate_db_v1_to_v2.py`, `simulate.py`
- test: `tests/test_config.py`, `tests/test_config_consumers.py`, `tests/test_db.py`, `tests/unit/test_m10_risk.py`, `tests/unit/test_m12_orchestration.py`, `tests/unit/test_m13_hardening.py`, `tests/unit/test_migration_script.py`

### `runtime.exit_on_shutdown`

- default: `True`
- source: `config.py`, `execution/supervisor.py`, `main.py`
- test: `tests/test_config_consumers.py`

### `runtime.housekeeping_interval_seconds`

- default: `3600`
- source: `config.py`, `execution/supervisor.py`, `main.py`
- test: `tests/test_config_consumers.py`

### `runtime.log_dir`

- default: `'logs'`
- source: `config.py`, `main.py`, `utils/logging.py`
- test: `tests/test_logging.py`

### `runtime.log_level`

- default: `'INFO'`
- source: `config.py`, `ingestion/paper_scanner.py`, `main.py`, `utils/logging.py`
- test: `tests/test_logging.py`

### `runtime.max_candidates_per_cycle`

- default: `12`
- source: `config.py`, `ingestion/paper_scanner.py`, `pipeline.py`
- test: `tests/test_scan_pipeline.py`

### `runtime.networks`

- default: `['solana', 'base', 'bsc']`
- source: `alerts/telegram.py`, `config.py`, `dashboard.py`, `execution/evm.py`, `ingestion/clients.py`, `ingestion/discovery.py`, `ingestion/paper_scanner.py`, `main.py`, `runtime.py`, `security/fakes.py`
- test: `tests/test_config.py`, `tests/test_dashboard.py`, `tests/test_discovery.py`, `tests/test_evm_adapter.py`, `tests/test_ingestion.py`, `tests/test_paper_scanner.py`, `tests/test_scan_pipeline.py`, `tests/unit/test_m3_ingestion.py`, `tests/unit/test_m9_execution.py`

### `runtime.reset_circuit_ack`

- default: `'RISK_REVIEWED'`
- source: `config.py`, `execution/supervisor.py`, `main.py`
- test: `tests/test_config_consumers.py`, `tests/unit/test_m12_orchestration.py`

### `runtime.rpc_concurrency`

- default: `4`
- source: `config.py`, `pipeline.py`
- test: `tests/test_config_consumers.py`

### `runtime.scan_interval_seconds`

- default: `30`
- source: `config.py`, `dashboard.py`, `ingestion/paper_scanner.py`, `main.py`
- test: `tests/test_config_consumers.py`

### `runtime.secondary_every_n_cycles`

- default: `2`
- source: `config.py`, `ingestion/discovery.py`
- test: `tests/test_config_consumers.py`, `tests/test_discovery.py`, `tests/unit/test_m3_ingestion.py`

### `runtime.shutdown_grace_seconds`

- default: `30`
- source: `config.py`, `execution/supervisor.py`, `main.py`
- test: `tests/test_config_consumers.py`

### `runtime.snapshot_interval_seconds`

- default: `60`
- source: `config.py`, `execution/supervisor.py`, `main.py`
- test: `tests/test_config_consumers.py`

### `runtime.transient_failure_bench_count`

- default: `3`
- source: `config.py`, `execution/supervisor.py`, `pipeline.py`
- test: `tests/test_config_consumers.py`

### `runtime.watchdog_stale_seconds`

- default: `20`
- source: `config.py`, `execution/supervisor.py`
- test: `tests/test_config_consumers.py`

### `scoring.min_composite`

- default: `6.5`
- source: `config.py`, `dashboard.py`, `demo.py`, `picker.py`
- test: `tests/test_demo_onboarding.py`, `tests/test_picker.py`, `tests/unit/test_m8_scoring.py`

### `scoring.vol_liq_ratio_cap`

- default: `0.25`
- source: `config.py`, `picker.py`
- test: `tests/test_picker.py`, `tests/unit/test_m1_contracts.py`, `tests/unit/test_m8_scoring.py`

### `scoring.weights.momentum`

- default: `0.35`
- source: `alerts/telegram.py`, `config.py`, `database/book.py`, `demo.py`, `judge.py`, `models/contracts.py`, `models/schemas.py`, `picker.py`, `simulate.py`
- test: `tests/test_book_reservation_and_intent.py`, `tests/test_config.py`, `tests/test_judge.py`, `tests/test_picker.py`, `tests/test_pipeline.py`, `tests/test_scan_pipeline.py`, `tests/test_schemas.py`, `tests/test_sizing.py`, `tests/unit/test_m11_alerts.py`, `tests/unit/test_m12_orchestration.py`, `tests/unit/test_m7_judge.py`, `tests/unit/test_m8_scoring.py`

### `scoring.weights.safety`

- default: `0.35`
- source: `alerts/telegram.py`, `config.py`, `demo.py`, `ingestion/paper_scanner.py`, `models/contracts.py`, `models/schemas.py`, `picker.py`, `security/evm.py`, `security/solana.py`, `simulate.py`
- test: `tests/test_book_reservation_and_intent.py`, `tests/test_config.py`, `tests/test_picker.py`, `tests/test_pipeline.py`, `tests/test_scan_pipeline.py`, `tests/test_sizing.py`, `tests/unit/test_m11_alerts.py`, `tests/unit/test_m12_orchestration.py`, `tests/unit/test_m8_scoring.py`

### `scoring.weights.social`

- default: `0.3`
- source: `alerts/telegram.py`, `config.py`, `dashboard.py`, `database/book.py`, `demo.py`, `execution/sizing.py`, `ingestion/paper_scanner.py`, `judge.py`, `main.py`, `models/contracts.py`, `models/interfaces.py`, `models/schemas.py`, `onboarding.py`, `picker.py`, `pipeline.py`, `runtime.py`, `scripts/check_traceability.py`, `simulate.py`, `social/cocoon.py`, `social/providers.py`
- test: `tests/parity/test_parity.py`, `tests/test_arithmetic.py`, `tests/test_book_reservation_and_intent.py`, `tests/test_cocoon.py`, `tests/test_config.py`, `tests/test_judge.py`, `tests/test_no_social.py`, `tests/test_picker.py`, `tests/test_pipeline.py`, `tests/test_scan_pipeline.py`, `tests/test_schemas.py`, `tests/test_sizing.py`, `tests/test_social_handle.py`, `tests/test_social_heuristics.py`, `tests/test_social_providers.py`, `tests/unit/test_m11_alerts.py`, `tests/unit/test_m12_orchestration.py`, `tests/unit/test_m3_ingestion.py`, `tests/unit/test_m4_filters.py`, `tests/unit/test_m6_social.py`, `tests/unit/test_m7_judge.py`, `tests/unit/test_m8_scoring.py`, `tests/unit/test_migration_script.py`

### `security.goplus_base_url`

- default: `'https://api.gopluslabs.io/api/v1'`
- source: `config.py`, `security/evm.py`
- test: `tests/test_config_consumers.py`

### `security.holders_api_key`

- default: `'${HOLDERS_API_KEY:-}'`
- source: `config.py`, `security/holders_provider.py`
- test: `tests/test_config_consumers.py`, `tests/test_new_modules.py`

### `security.holders_api_url`

- default: `'${HOLDERS_API_URL:-}'`
- source: `config.py`, `security/holders_provider.py`
- test: `tests/test_config_consumers.py`, `tests/test_new_modules.py`

### `security.holders_provider`

- default: `'${HOLDERS_PROVIDER:-rpc_complete}'`
- source: `config.py`, `filters/chain_security.py`, `security/holders_provider.py`
- test: `tests/test_config.py`, `tests/test_config_consumers.py`, `tests/test_new_modules.py`

### `security.honeypot_is_base_url`

- default: `'https://api.honeypot.is'`
- source: `config.py`, `security/evm.py`
- test: `tests/test_config_consumers.py`

### `social.api_key`

- default: `'${SOCIAL_API_KEY:-}'`
- source: `config.py`, `dashboard.py`, `execution/jupiter.py`, `execution/solana.py`, `judge.py`, `main.py`, `onboarding.py`, `runtime.py`, `security/holders_provider.py`, `social/providers.py`
- test: `tests/test_config_consumers.py`, `tests/test_judge.py`, `tests/test_new_modules.py`, `tests/test_paper_scanner.py`, `tests/test_runtime.py`, `tests/unit/test_m7_judge.py`, `tests/unit/test_m9_execution.py`

### `social.api_url`

- default: `'${SOCIAL_API_URL:-}'`
- source: `config.py`, `execution/solana.py`, `security/holders_provider.py`, `social/providers.py`
- test: `tests/test_cocoon.py`, `tests/test_config_consumers.py`, `tests/test_new_modules.py`, `tests/test_solana_adapter.py`

### `social.bot_farm.max_age_hours`

- default: `48`
- source: `config.py`, `social/heuristics.py`
- test: `tests/test_social_heuristics.py`

### `social.bot_farm.min_followers_exclusive`

- default: `10000`
- source: `config.py`, `social/heuristics.py`
- test: `tests/test_social_heuristics.py`

### `social.cache_seconds`

- default: `900`
- source: `config.py`, `filters/chain_security.py`, `security/holders.py`, `social/cocoon.py`
- test: `tests/test_cocoon.py`, `tests/test_holders_security.py`, `tests/test_social_providers.py`

### `social.effort.cadence_posts_per_day_target`

- default: `2.0`
- source: `config.py`, `social/heuristics.py`
- test: `tests/test_social_heuristics.py`

### `social.effort.observation_window_days`

- default: `7`
- source: `config.py`, `social/heuristics.py`, `social/providers.py`
- test: `tests/test_cocoon.py`, `tests/test_social_heuristics.py`

### `social.effort.organic_engagement_ratio_target`

- default: `0.5`
- source: `config.py`, `social/heuristics.py`
- test: `tests/test_social_heuristics.py`

### `social.effort.weights.cadence`

- default: `3.0`
- source: `config.py`, `social/heuristics.py`
- test: `tests/test_cocoon.py`, `tests/test_config_consumers.py`, `tests/test_social_heuristics.py`

### `social.effort.weights.domain`

- default: `2.0`
- source: `execution/supervisor.py`, `social/heuristics.py`, `social/providers.py`
- test: `tests/test_cocoon.py`, `tests/test_config.py`, `tests/test_social_handle.py`, `tests/test_social_heuristics.py`, `tests/test_social_providers.py`, `tests/unit/test_m6_social.py`

### `social.effort.weights.engagement`

- default: `4.0`
- source: `config.py`, `social/heuristics.py`, `social/providers.py`
- test: `tests/test_cocoon.py`, `tests/test_social_heuristics.py`, `tests/test_social_providers.py`, `tests/unit/test_m6_social.py`

### `social.effort.weights.profile`

- default: `1.0`
- source: `demo.py`, `ingestion/clients.py`, `ingestion/discovery.py`, `judge.py`, `models/contracts.py`, `picker.py`, `social/cocoon.py`, `social/handle.py`, `social/heuristics.py`, `social/providers.py`
- test: `tests/test_cocoon.py`, `tests/test_config_consumers.py`, `tests/test_discovery.py`, `tests/test_ingestion.py`, `tests/test_judge.py`, `tests/test_no_social.py`, `tests/test_picker.py`, `tests/test_social_handle.py`, `tests/test_social_heuristics.py`, `tests/test_social_providers.py`, `tests/unit/test_m3_ingestion.py`, `tests/unit/test_m6_social.py`, `tests/unit/test_m7_judge.py`, `tests/unit/test_m8_scoring.py`

### `social.no_social_size_multiplier`

- default: `0.6`
- source: `config.py`, `execution/sizing.py`
- test: `tests/unit/test_m8_scoring.py`

### `social.provider`

- default: `'${SOCIAL_PROVIDER:-null}'`
- source: `alerts/telegram.py`, `config.py`, `dashboard.py`, `demo.py`, `execution/evm.py`, `execution/jito.py`, `execution/jupiter.py`, `execution/paper_market.py`, `execution/solana.py`, `filters/chain_security.py`, `ingestion/clients.py`, `ingestion/discovery.py`, `ingestion/paper_scanner.py`, `judge.py`, `main.py`, `models/contracts.py`, `models/interfaces.py`, `models/schemas.py`, `onboarding.py`, `pipeline.py`, `runtime.py`, `security/checker.py`, `security/holders.py`, `security/holders_provider.py`, `security/solana_rpc.py`, `simulate.py`, `social/cocoon.py`, `social/handle.py`, `social/providers.py`, `utils/http.py`
- test: `tests/test_cocoon.py`, `tests/test_config.py`, `tests/test_config_consumers.py`, `tests/test_demo_onboarding.py`, `tests/test_discovery.py`, `tests/test_evm_adapter.py`, `tests/test_evm_security.py`, `tests/test_holders_security.py`, `tests/test_new_modules.py`, `tests/test_no_social.py`, `tests/test_paper_scanner.py`, `tests/test_pipeline.py`, `tests/test_security_fail_closed.py`, `tests/test_simulation.py`, `tests/test_social_providers.py`, `tests/test_solana_adapter.py`, `tests/unit/test_m3_ingestion.py`, `tests/unit/test_m5_chain_security.py`, `tests/unit/test_m6_social.py`, `tests/unit/test_m7_judge.py`, `tests/unit/test_m9_execution.py`

### `social.recycled.max_follow_ratio`

- default: `500`
- source: `config.py`, `social/heuristics.py`
- test: `tests/test_cocoon.py`, `tests/test_social_heuristics.py`

### `social.recycled.max_tweets`

- default: `20`
- source: `config.py`, `social/heuristics.py`
- test: `tests/test_cocoon.py`, `tests/test_social_heuristics.py`

### `social.recycled.min_age_days`

- default: `365`
- source: `config.py`, `social/heuristics.py`
- test: `tests/test_social_heuristics.py`

### `social.recycled.min_followers`

- default: `5000`
- source: `config.py`, `social/heuristics.py`
- test: `tests/test_social_heuristics.py`

### `social.recycled.ratio_max_tweets`

- default: `50`
- source: `config.py`, `social/heuristics.py`
- test: `tests/test_cocoon.py`, `tests/test_social_heuristics.py`

### `validation.branch_coverage`

- default: `True`
- source: `config.py`, `scripts/run_gates.py`
- test: `tests/test_config_consumers.py`

### `validation.coverage_fail_under`

- default: `90`
- source: `config.py`, `scripts/run_gates.py`
- test: `tests/test_config_consumers.py`

### `validation.deterministic_seed`

- default: `1729`
- source: `config.py`, `scripts/run_gates.py`, `simulate.py`
- test: `tests/test_config_consumers.py`

### `validation.live_tests_env`

- default: `'AEGIS_LIVE_TESTS'`
- source: `config.py`
- test: `tests/test_config_consumers.py`

### `validation.money_abs_tolerance_usd`

- default: `1e-08`
- source: `config.py`, `simulate.py`
- test: `tests/test_config_consumers.py`

### `validation.raw_token_tolerance`

- default: `0`
- source: `config.py`, `simulate.py`
- test: `tests/test_config_consumers.py`

### `validation.replay_runs`

- default: `2`
- source: `config.py`, `scripts/run_gates.py`
- test: `tests/test_config_consumers.py`

### `validation.reservation_race_workers`

- default: `20`
- source: `config.py`
- test: `tests/test_book.py`, `tests/test_config_consumers.py`

### `validation.selfcheck_timeout_seconds`

- default: `30`
- source: `config.py`, `main.py`
- test: `tests/test_config_consumers.py`
