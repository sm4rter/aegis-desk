from pathlib import Path

import pytest
import yaml

from config import ConfigValidationError, load_config


def test_load_config_default_paper_mode() -> None:
    """Default configuration loads in paper trading mode with no secrets required."""
    cfg = load_config("config.yaml", env={})
    assert cfg.mode.paper_trading is True
    assert cfg.runtime.db_path == "desk.db"
    assert cfg.runtime.networks == ["solana", "base", "bsc"]
    assert (
        cfg.scoring.weights.momentum + cfg.scoring.weights.safety + cfg.scoring.weights.social
        == pytest.approx(1.0)
    )
    assert sum(cfg.social.effort.weights.values()) == pytest.approx(10.0)


def test_env_interpolation() -> None:
    """Interpolate ${VAR} and ${VAR:-default} correctly."""
    cfg = load_config(
        "config.yaml", env={"HOLDERS_PROVIDER": "custom_provider", "PAPER_TRADING": "true"}
    )
    assert cfg.security.holders_provider == "custom_provider"
    assert cfg.mode.paper_trading is True


def test_dual_opt_in_live_mode_fails_without_confirm() -> None:
    """Live mode requested without AEGIS_LIVE_CONFIRM raises ConfigValidationError."""
    with pytest.raises(ConfigValidationError) as exc_info:
        load_config("config.yaml", env={"PAPER_TRADING": "false"})
    err = str(exc_info.value)
    assert "AEGIS_LIVE_CONFIRM" in err or "live_confirm" in err


def test_live_mode_requires_secrets() -> None:
    """Live mode with valid confirmation requires wallet private keys and RPC URLs."""
    env = {
        "PAPER_TRADING": "false",
        "AEGIS_LIVE_CONFIRM": "I_ACCEPT_REAL_FUND_RISK",
    }
    with pytest.raises(ConfigValidationError) as exc_info:
        load_config("config.yaml", env=env)
    err = str(exc_info.value)
    assert "wallet_private_key" in err or "RPC" in err or "secret" in err.lower()


def test_live_mode_valid_with_keys_and_confirm() -> None:
    """Live mode succeeds when confirmation and required keys/RPCs are present."""
    env = {
        "PAPER_TRADING": "false",
        "AEGIS_LIVE_CONFIRM": "I_ACCEPT_REAL_FUND_RISK",
        "WALLET_PRIVATE_KEY": "dummy_sol_key",
        "EVM_WALLET_PRIVATE_KEY": "0x" + "1" * 64,
        "SOLANA_RPC_URL": "https://mainnet.helius-rpc.com",
        "BASE_RPC_URL": "https://base-mainnet.g.alchemy.com",
        "BSC_RPC_URL": "https://bsc-dataseed.binance.org",
    }
    cfg = load_config("config.yaml", env=env)
    assert cfg.mode.paper_trading is False


def test_aggregated_validation_errors(tmp_path: Path) -> None:
    """Multiple errors are aggregated into ONE exception listing all issues."""
    raw = yaml.safe_load(Path("config.yaml").read_text(encoding="utf-8"))
    # Introduce multiple deliberate errors
    raw["filters"]["age_minutes"]["min"] = 5000
    raw["filters"]["age_minutes"]["max"] = 100  # min > max
    raw["scoring"]["weights"]["momentum"] = 0.9  # sum > 1.0
    raw["social"]["effort"]["weights"]["domain"] = 20.0  # sum > 10.0
    raw["execution"]["solana"]["exit_slippage_ladder_bps"] = [500, 200]  # not increasing

    bad_config_file = tmp_path / "bad_config.yaml"
    bad_config_file.write_text(yaml.dump(raw), encoding="utf-8")

    with pytest.raises(ConfigValidationError) as exc_info:
        load_config(bad_config_file, env={})

    err_msg = str(exc_info.value)
    # Check that multiple errors are present in ONE aggregated exception
    assert "age_minutes" in err_msg or "min" in err_msg
    assert "scoring" in err_msg or "weights" in err_msg
    assert "ladder" in err_msg or "slippage" in err_msg


def test_no_secret_leakage_in_validation_error(tmp_path: Path) -> None:
    """Secret values are never echoed in error messages."""
    raw = yaml.safe_load(Path("config.yaml").read_text(encoding="utf-8"))
    secret_token = "SUPER_SECRET_TOKEN_DO_NOT_LEAK_123456789"
    # Put secret in an invalid field
    raw["alerts"]["telegram"]["queue_size"] = -5  # invalid negative

    bad_config_file = tmp_path / "secret_config.yaml"
    bad_config_file.write_text(yaml.dump(raw), encoding="utf-8")

    with pytest.raises(ConfigValidationError) as exc_info:
        load_config(bad_config_file, env={"TELEGRAM_BOT_TOKEN": secret_token})

    err_msg = str(exc_info.value)
    assert secret_token not in err_msg
