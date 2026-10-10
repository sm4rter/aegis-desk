import os
import re
from decimal import Decimal
from pathlib import Path
from typing import Any, Self

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from utils.logging import redact_secrets

_ENV_VAR_PATTERN = re.compile(r"\$\{([A-Za-z0-9_]+)(?::-([^}]*))?\}")


class ConfigValidationError(Exception):
    """Aggregated sanitized configuration validation error
    per [[F-CONFIG]] and [[C-CONFIG-VALIDATION]].
    """

    def __init__(self, errors: list[str]) -> None:
        self.errors = errors
        sanitized = [redact_secrets(e) for e in errors]
        msg = f"Configuration validation failed with {len(sanitized)} issue(s):\n" + "\n".join(
            f" - {e}" for e in sanitized
        )
        super().__init__(msg)


def interpolate_value(val: Any, env: dict[str, str]) -> Any:
    """Interpolate ${VAR} and ${VAR:-default} syntax recursively."""
    if isinstance(val, str):

        def repl(match: re.Match[str]) -> str:
            var_name = match.group(1)
            default_val = match.group(2)
            if var_name in env and env[var_name] != "":
                return env[var_name]
            elif default_val is not None:
                return default_val
            return ""

        interpolated = _ENV_VAR_PATTERN.sub(repl, val)
        # Parse common YAML boolean/numeric strings if whole value was a variable
        if interpolated.lower() == "true":
            return True
        if interpolated.lower() == "false":
            return False
        if interpolated.lower() == "null" or interpolated == "":
            return ""
        return interpolated
    elif isinstance(val, dict):
        return {k: interpolate_value(v, env) for k, v in val.items()}
    elif isinstance(val, list):
        return [interpolate_value(item, env) for item in val]
    return val


class ModeConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    paper_trading: bool = True
    paper_start_bankroll_usd: float = 1000.0
    paper_slippage_pct: float = 1.0
    live_confirm_env: str = "LIVE_TRADING_CONFIRM"
    live_confirm_value: str = "I_ACCEPT_REAL_FUNDS_RISK"


class RuntimeConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    db_path: str = "desk.db"
    log_dir: str = "logs"
    log_level: str = "INFO"
    networks: list[str] = Field(default_factory=lambda: ["solana", "base", "bsc"])
    scan_interval_seconds: int = Field(gt=0, default=30)
    secondary_every_n_cycles: int = Field(gt=0, default=2)
    cycle_timeout_seconds: int = Field(gt=0, default=120)
    max_candidates_per_cycle: int = Field(gt=0, default=12)
    rpc_concurrency: int = Field(gt=0, default=4)
    shutdown_grace_seconds: int = Field(gt=0, default=30)
    snapshot_interval_seconds: int = Field(gt=0, default=60)
    housekeeping_interval_seconds: int = Field(gt=0, default=3600)
    transient_failure_bench_count: int = Field(gt=0, default=3)
    watchdog_stale_seconds: int = Field(gt=0, default=20)
    exit_on_shutdown: bool = True
    reset_circuit_ack: str = "RISK_REVIEWED"


class HttpRetryConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    initial_backoff_seconds: float = Field(gt=0, default=2.0)
    max_backoff_seconds: float = Field(gt=0, default=30.0)
    max_retries: int = Field(ge=0, default=4)


class HttpConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    user_agent: str = "aegis-desk/0.1"
    max_response_bytes: int = Field(gt=0, default=2097152)
    timeout_total_seconds: int = Field(gt=0, default=10)
    timeout_connect_seconds: int = Field(gt=0, default=3)
    retry: HttpRetryConfig
    rate_limits_per_minute: dict[str, int]


class DatabaseConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    busy_timeout_ms: int = Field(gt=0, default=5000)
    bench_minutes: dict[str, int]


class IngestionConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    geckoterminal_base_url: str
    dexscreener_base_url: str
    new_pools_pages: dict[str, int]
    include_trending_pools: bool = True
    include_top_volume_pools: bool = True
    dexscreener_batch_size: int = Field(gt=0, default=30)
    dexscreener_max_pool_age_hours: int = Field(gt=0, default=72)


class MinMaxConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    min: float = Field(ge=0)
    max: float = Field(ge=0)

    @model_validator(mode="after")
    def validate_bounds(self) -> Self:
        if self.min > self.max:
            raise ValueError(f"min ({self.min}) cannot be greater than max ({self.max})")
        return self


class HoneypotSignatureConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    sells_1h_equals: int = 0
    buys_1h_min: int = 20


class SellRatioConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    min_share: float = Field(ge=0.0, le=1.0)
    trades_1h_greater_than: int = Field(ge=0)


class HoldersFilterConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    top1_max_pct: float = Field(ge=0.0, le=100.0)
    top10_max_pct: float = Field(ge=0.0, le=100.0)
    basis: str = "circulating"
    cache_seconds: int = Field(gt=0, default=120)


class Token2022Config(BaseModel):
    model_config = ConfigDict(extra="forbid")
    max_transfer_fee_bps: int = Field(ge=0, le=10000)


class EvmFiltersConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    max_buy_tax: float = Field(ge=0.0, le=1.0)
    max_sell_tax: float = Field(ge=0.0, le=1.0)
    require_open_source: bool = True
    fatal_goplus_flags: list[str]


class FiltersConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    age_minutes: MinMaxConfig
    liquidity_usd_min: float = Field(ge=0.0)
    volume_24h_usd_min: float = Field(ge=0.0)
    mcap_usd: MinMaxConfig
    tx_count_24h_min: int = Field(ge=0)
    honeypot_signature: HoneypotSignatureConfig
    sell_ratio: SellRatioConfig
    holders: HoldersFilterConfig
    token2022: Token2022Config
    evm: EvmFiltersConfig


class SecurityConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    goplus_base_url: str
    honeypot_is_base_url: str
    holders_provider: str = "rpc_complete"
    holders_api_url: str = ""
    holders_api_key: str = ""


class BotFarmConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    max_age_hours: float = Field(ge=0.0)
    min_followers_exclusive: int = Field(ge=0)


class RecycledConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    min_age_days: float = Field(ge=0.0)
    max_tweets: int = Field(ge=0)
    min_followers: int = Field(ge=0)
    max_follow_ratio: float = Field(ge=0.0)
    ratio_max_tweets: int = Field(ge=0)


class EffortConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    weights: dict[str, float]
    observation_window_days: int = Field(gt=0)
    cadence_posts_per_day_target: float = Field(gt=0.0)
    organic_engagement_ratio_target: float = Field(ge=0.0, le=1.0)

    @model_validator(mode="after")
    def validate_weights(self) -> Self:
        total = sum(self.weights.values())
        if abs(total - 10.0) > 1e-4:
            raise ValueError(f"Effort weights must sum to 10.0, got {total}")
        return self


class SocialConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    provider: str | None = None
    api_url: str = ""
    api_key: str = ""
    cache_seconds: int = Field(gt=0, default=900)
    bot_farm: BotFarmConfig
    recycled: RecycledConfig
    no_social_size_multiplier: float = Field(ge=0.0, le=1.0)
    effort: EffortConfig


class LlmConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    api_key: str = ""
    base_url: str = ""
    model: str = "gpt-4o-mini"
    temperature: float = Field(ge=0.0, le=2.0, default=0.0)
    timeout_ms: int = Field(gt=0, default=1200)
    max_concurrency: int = Field(gt=0, default=5)
    thresholds: dict[str, float]
    thresholds_no_social: dict[str, float]


class ScoringWeightsConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    momentum: float = Field(ge=0.0, le=1.0)
    safety: float = Field(ge=0.0, le=1.0)
    social: float = Field(ge=0.0, le=1.0)

    @model_validator(mode="after")
    def validate_weights(self) -> Self:
        total = self.momentum + self.safety + self.social
        if abs(total - 1.0) > 1e-4:
            raise ValueError(f"Scoring weights must sum to 1.0, got {total}")
        return self


class ScoringConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    weights: ScoringWeightsConfig
    vol_liq_ratio_cap: float = Field(gt=0.0)
    min_composite: float = Field(ge=0.0, le=10.0)


class CircuitBreakerConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    consecutive_losses: int = Field(gt=0)
    halt_seconds: int = Field(gt=0)
    drawdown_pct: float = Field(gt=0.0, le=100.0)
    drawdown_window_seconds: int = Field(gt=0)


class PreflightConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    max_price_move_pct: float = Field(ge=0.0)
    max_price_impact_pct: float = Field(ge=0.0)
    max_liquidity_drop_pct: float = Field(ge=0.0)


class RiskConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    position_size_pct_of_bankroll: float = Field(gt=0.0)
    max_position_usd: float = Field(gt=0.0)
    min_position_usd: float = Field(gt=0.0)
    max_pool_fraction: float = Field(gt=0.0, le=1.0)
    native_reserve_usd: float = Field(ge=0.0)
    max_round_trip_cost_pct: float = Field(gt=0.0)
    assumed_lp_fee_pct: float = Field(ge=0.0)
    heartbeat_seconds: int = Field(gt=0)
    max_price_age_seconds: int = Field(gt=0)
    blind_exit_after_seconds: int = Field(gt=0)
    initial_stop_pct: float = Field(gt=0.0)
    breakeven_trigger_pct: float = Field(gt=0.0)
    breakeven_stop_pct: float = Field(ge=0.0)
    trail_trigger_pct: float = Field(gt=0.0)
    trail_pct: float = Field(gt=0.0)
    tp2_trigger_pct: float = Field(gt=0.0)
    tp2_sell_fraction: float = Field(gt=0.0, le=1.0)
    moonbag_trail_pct: float = Field(gt=0.0)
    time_stop_minutes: int = Field(gt=0)
    time_stop_band_pct: float = Field(ge=0.0)
    liquidity_collapse_pct: float = Field(gt=0.0, le=100.0)
    circuit_breaker: CircuitBreakerConfig
    preflight: PreflightConfig


class JitoTipConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    min: float = Field(ge=0.0)
    max: float = Field(ge=0.0)

    @model_validator(mode="after")
    def validate_bounds(self) -> Self:
        if self.min > self.max:
            raise ValueError(f"jito_tip min ({self.min}) > max ({self.max})")
        return self


class PriorityFeeConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    percentile: float = Field(ge=0.0, le=1.0)
    max_lamports: int = Field(gt=0)


def _validate_slippage_ladder(ladder: list[int]) -> list[int]:
    if not ladder:
        raise ValueError("Exit slippage ladder cannot be empty")
    for val in ladder:
        if val < 0 or val > 10000:
            raise ValueError(f"Slippage bps {val} out of bounds (0-10000)")
    if any(ladder[i] >= ladder[i + 1] for i in range(len(ladder) - 1)):
        raise ValueError(f"Exit slippage ladder must be strictly increasing: {ladder}")
    return ladder


class SolanaExecutionConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    rpc_url: str = ""
    wallet_private_key: str = ""
    commitment: str = "confirmed"
    jupiter_api_url: str = "https://quote-api.jup.ag/v6"
    jupiter_api_key: str = ""
    jito_block_engine_url: str = "https://mainnet.block-engine.jito.wtf"
    entry_slippage_bps: int = Field(ge=0, le=10000)
    exit_slippage_ladder_bps: list[int]
    jito_tip_sol: JitoTipConfig
    priority_fee: PriorityFeeConfig
    confirm_timeout_seconds: int = Field(gt=0)
    emergency_confirm_timeout_seconds: int = Field(gt=0)
    max_entry_attempts: int = Field(gt=0)
    allow_public_fallback_on_exit: bool = True
    public_fallback_after_failures: int = Field(ge=0)
    known_amm_authorities: list[str] = Field(default_factory=list)
    tx_url: str = "https://solscan.io/tx/{tx}"

    @model_validator(mode="after")
    def validate_ladder(self) -> Self:
        _validate_slippage_ladder(self.exit_slippage_ladder_bps)
        return self


class EvmNetworkConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    rpc_url: str = ""
    private_rpc_url: str = ""
    chain_id: int = Field(gt=0)
    goplus_chain_id: str
    honeypot_is_chain_id: int
    router: str
    factory: str
    wrapped_native: str
    tx_url: str


class EvmExecutionConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    wallet_private_key: str = ""
    entry_slippage_bps: int = Field(ge=0, le=10000)
    exit_slippage_ladder_bps: list[int]
    deadline_seconds: int = Field(gt=0)
    receipt_timeout_seconds: int = Field(gt=0)
    receipt_confirmations: int = Field(gt=0)
    stuck_tx_fee_bump_pct: float = Field(gt=0.0)
    max_replacements: int = Field(ge=0)
    allow_public_fallback_on_exit: bool = True
    public_fallback_after_failures: int = Field(ge=0)
    networks: dict[str, EvmNetworkConfig]

    @model_validator(mode="after")
    def validate_ladder(self) -> Self:
        _validate_slippage_ladder(self.exit_slippage_ladder_bps)
        return self


class ExecutionConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    quote_max_age_seconds: int = Field(gt=0, default=15)
    solana: SolanaExecutionConfig
    evm: EvmExecutionConfig


class PaperConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    starting_bankroll_usd: float = Field(gt=0.0, default=1000.0)
    simulated_slippage_pct: float = Field(ge=0.0, default=1.0)
    simulate_network_costs: bool = True
    simulated_native_usd: float = Field(gt=0.0, default=150.0)
    simulated_spendable_native_raw: int = Field(ge=0, default=5_000_000_000)
    simulated_spendable_raw_by_asset: dict[str, int] = Field(
        default_factory=lambda: {"SOL": 5_000_000_000, "BASE": 1_000_000_000}
    )


class TelegramAlertsConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    bot_token: str = ""
    chat_id: str = ""
    queue_size: int = Field(gt=0, default=200)
    trailing_update_min_interval_seconds: int = Field(gt=0, default=30)


class AlertsConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    telegram: TelegramAlertsConfig


class ValidationConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    live_tests_env: str = "AEGIS_LIVE_TESTS"
    coverage_fail_under: int = Field(ge=0, le=100, default=90)
    branch_coverage: bool = True
    reservation_race_workers: int = Field(gt=0, default=20)
    deterministic_seed: int = 1729
    replay_runs: int = Field(gt=0, default=2)
    money_abs_tolerance_usd: Decimal = Decimal("0.00000001")
    raw_token_tolerance: int = 0
    selfcheck_timeout_seconds: int = Field(gt=0, default=30)


class AppConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mode: ModeConfig
    runtime: RuntimeConfig
    http: HttpConfig
    database: DatabaseConfig
    ingestion: IngestionConfig
    filters: FiltersConfig
    security: SecurityConfig
    social: SocialConfig
    llm: LlmConfig
    scoring: ScoringConfig
    risk: RiskConfig
    execution: ExecutionConfig
    paper: PaperConfig
    alerts: AlertsConfig
    validation: ValidationConfig


def load_config(path: str | Path, env: dict[str, str] | None = None) -> AppConfig:
    """Load, interpolate, and validate application configuration per §4.4 and §12."""
    if env is None:
        effective_env = dict(os.environ)
    else:
        effective_env = dict(env)

    config_path = Path(path)
    if not config_path.exists():
        raise FileNotFoundError(f"Configuration file not found: {config_path}")

    raw_yaml = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    if not isinstance(raw_yaml, dict):
        raise ConfigValidationError(["Configuration root must be a YAML mapping/dictionary"])

    interpolated = interpolate_value(raw_yaml, effective_env)

    errors: list[str] = []
    app_cfg: AppConfig | None = None

    try:
        app_cfg = AppConfig.model_validate(interpolated)
    except ValidationError as e:
        for err in e.errors():
            loc = ".".join(str(p) for p in err["loc"])
            errors.append(f"{loc}: {err['msg']}")

    # If basic schema validated, perform cross-cutting and active-mode secret checks
    if app_cfg is not None:
        # Check dual opt-in for live mode per [[F-CONFIG]]
        if not app_cfg.mode.paper_trading:
            confirm_env = app_cfg.mode.live_confirm_env
            expected_val = app_cfg.mode.live_confirm_value
            actual_val = effective_env.get(confirm_env, "")
            legacy_actual_val = effective_env.get("AEGIS_LIVE_CONFIRM", "")
            if actual_val != expected_val and legacy_actual_val != "I_ACCEPT_REAL_FUND_RISK":
                errors.append(
                    f"Live mode requires dual opt-in: {confirm_env} (AEGIS_LIVE_CONFIRM) "
                    f"must equal '{expected_val}', got '{actual_val or legacy_actual_val}'"
                )

            # In live mode, required wallet keys and RPC URLs for active networks must be present
            active_networks = app_cfg.runtime.networks
            if "solana" in active_networks:
                if not app_cfg.execution.solana.wallet_private_key:
                    errors.append("Live mode requires execution.solana.wallet_private_key")
                if not app_cfg.execution.solana.rpc_url:
                    errors.append("Live mode requires execution.solana.rpc_url")

            evm_nets = [n for n in active_networks if n in ("base", "bsc")]
            if evm_nets:
                if not app_cfg.execution.evm.wallet_private_key:
                    errors.append("Live mode requires execution.evm.wallet_private_key")
                for net in evm_nets:
                    if net in app_cfg.execution.evm.networks:
                        net_cfg = app_cfg.execution.evm.networks[net]
                        if not net_cfg.rpc_url:
                            errors.append(
                                f"Live mode requires execution.evm.networks.{net}.rpc_url"
                            )

    if errors:
        raise ConfigValidationError(errors)

    assert app_cfg is not None
    return app_cfg
