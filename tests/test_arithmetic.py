from typing import Any

import pytest

from config import AppConfig, load_config
from models.contracts import Network, Reason
from models.schemas import NormalizedToken
from security.arithmetic import arithmetic_check


def make_valid_token(**overrides: Any) -> NormalizedToken:

    data: dict[str, Any] = {
        "network": Network.solana,
        "address": "So11111111111111111111111111111111111111112",
        "ticker": "SOL",
        "name": "Wrapped SOL",
        "pool_address": "Pool111111111111111111111111111111111111111",
        "dex_id": "raydium",
        "quote_token_address": "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v",
        "source": "geckoterminal",
        "created_at_ts": 1700000000,
        "age_minutes": 60.0,
        "liquidity_usd": 50000.0,
        "market_cap_usd": 1000000.0,
        "volume_24h_usd": 200000.0,
        "volume_5m_usd": 15000.0,
        "price_usd": 150.25,
        "price_change_5m": 2.5,
        "price_change_1h": 5.0,
        "price_change_24h": 12.0,
        "buys_5m": 20,
        "sells_5m": 10,
        "buys_1h": 100,
        "sells_1h": 50,
        "buys_24h": 500,
        "sells_24h": 250,
        "tx_count_24h": 750,
        "buyers_5m": 15,
        "sellers_5m": 8,
        "buyers_1h": 80,
        "sellers_1h": 40,
        "buy_sell_imbalance_5m": 0.3333333333333333,
        "buy_sell_imbalance_1h": 0.3333333333333333,
        "buy_sell_imbalance_24h": 0.3333333333333333,
        "social_handle": "solaborate",
    }
    data.update(overrides)
    return NormalizedToken(**data)


@pytest.fixture
def config() -> AppConfig:
    return load_config("config.yaml")


def test_arithmetic_check_age_bounds_S2_AGE(config: AppConfig) -> None:
    """[[S2-AGE]] age below min rejects as age_out_of_bounds; above max rejects as age_too_old.

    Boundary equality (min and max) passes.
    """
    # Below min (min is 15.0)
    young_token = make_valid_token(age_minutes=14.9)
    res = arithmetic_check(young_token, config)
    assert res.passed is False
    assert res.reason == Reason.age_out_of_bounds

    # Above max (max is 4320.0)
    old_token = make_valid_token(age_minutes=4320.1)
    res = arithmetic_check(old_token, config)
    assert res.passed is False
    assert res.reason == Reason.age_too_old

    # Exact min boundary
    min_token = make_valid_token(age_minutes=15.0)
    res_min = arithmetic_check(min_token, config)
    assert res_min.passed is True

    # Exact max boundary
    max_token = make_valid_token(age_minutes=4320.0)
    res_max = arithmetic_check(max_token, config)
    assert res_max.passed is True


def test_arithmetic_liquidity_S2_LIQ(config: AppConfig) -> None:
    """[[S2-LIQ]] liquidity >= liquidity_usd_min.

    Below min rejects as low_liquidity; equal to min passes.
    """
    min_liq = float(config.filters.liquidity_usd_min)
    low_liq_token = make_valid_token(liquidity_usd=min_liq - 0.1)
    res = arithmetic_check(low_liq_token, config)
    assert res.passed is False
    assert res.reason == Reason.low_liquidity

    # Exact min boundary
    exact_liq_token = make_valid_token(liquidity_usd=min_liq)
    res_exact = arithmetic_check(exact_liq_token, config)
    assert res_exact.passed is True

    # Above min
    high_liq_token = make_valid_token(liquidity_usd=min_liq + 0.1)
    res_high = arithmetic_check(high_liq_token, config)
    assert res_high.passed is True


def test_arithmetic_volume_S2_VOLUME(config: AppConfig) -> None:
    """[[S2-VOLUME]] 24h volume >= volume_24h_usd_min.

    Below min rejects as low_volume; equal to min passes.
    """
    min_vol = float(config.filters.volume_24h_usd_min)
    low_vol_token = make_valid_token(volume_24h_usd=min_vol - 0.1)
    res = arithmetic_check(low_vol_token, config)
    assert res.passed is False
    assert res.reason == Reason.low_volume

    # Exact min boundary
    exact_vol_token = make_valid_token(volume_24h_usd=min_vol)
    res_exact = arithmetic_check(exact_vol_token, config)
    assert res_exact.passed is True

    # Above min
    high_vol_token = make_valid_token(volume_24h_usd=min_vol + 10.0)
    res_high = arithmetic_check(high_vol_token, config)
    assert res_high.passed is True


def test_arithmetic_mcap_bounds_S2_MCAP(config: AppConfig) -> None:
    """[[S2-MCAP]] market cap within the inclusive configured range.

    Outside inclusive range rejects as mcap_out_of_bounds; boundary equality passes.
    """
    min_mcap = float(config.filters.mcap_usd.min)
    max_mcap = float(config.filters.mcap_usd.max)

    # Below min
    low_mcap = make_valid_token(market_cap_usd=min_mcap - 1.0)
    res_low = arithmetic_check(low_mcap, config)
    assert res_low.passed is False
    assert res_low.reason == Reason.mcap_out_of_bounds

    # Above max
    high_mcap = make_valid_token(market_cap_usd=max_mcap + 1.0)
    res_high = arithmetic_check(high_mcap, config)
    assert res_high.passed is False
    assert res_high.reason == Reason.mcap_out_of_bounds


def test_arithmetic_activity_S2_ACTIVITY(config: AppConfig) -> None:
    """[[S2-ACTIVITY]] 24h transactions >= tx_count_24h_min.

    Below min rejects as low_activity; equal to min passes.
    """
    min_tx = config.filters.tx_count_24h_min

    # Below min
    low_tx = make_valid_token(tx_count_24h=min_tx - 1)
    res = arithmetic_check(low_tx, config)
    assert res.passed is False
    assert res.reason == Reason.low_activity

    # Exact min
    exact_tx = make_valid_token(tx_count_24h=min_tx)
    assert arithmetic_check(exact_tx, config).passed is True

    # Above min
    high_tx = make_valid_token(tx_count_24h=min_tx + 50)
    assert arithmetic_check(high_tx, config).passed is True


def test_arithmetic_honeypot_flow_S2_HONEYPOT_FLOW(config: AppConfig) -> None:
    """[[S2-HONEYPOT-FLOW]] reject when sells equal sells_1h_equals AND buys >= buys_1h_min.

    Precedes sell-ratio evaluation. Reject reason is honeypot.
    """
    sells_eq = config.filters.honeypot_signature.sells_1h_equals
    buys_min = config.filters.honeypot_signature.buys_1h_min

    # Exact trigger: sells == sells_eq and buys == buys_min
    hp_exact = make_valid_token(sells_1h=sells_eq, buys_1h=buys_min)
    res_exact = arithmetic_check(hp_exact, config)
    assert res_exact.passed is False
    assert res_exact.reason == Reason.honeypot

    # Sells == sells_eq and buys > buys_min
    hp_above = make_valid_token(sells_1h=sells_eq, buys_1h=buys_min + 10)
    res_above = arithmetic_check(hp_above, config)
    assert res_above.passed is False
    assert res_above.reason == Reason.honeypot

    # Sells == sells_eq but buys < buys_min (not honeypot flow)
    hp_below_buys = make_valid_token(sells_1h=sells_eq, buys_1h=buys_min - 1)
    res_below = arithmetic_check(hp_below_buys, config)
    assert res_below.reason != Reason.honeypot

    # Sells != sells_eq even if buys >= buys_min
    not_hp_sells = make_valid_token(sells_1h=sells_eq + 1, buys_1h=buys_min)
    res_sells = arithmetic_check(not_hp_sells, config)
    assert res_sells.reason != Reason.honeypot



def test_arithmetic_sell_ratio_S2_SELL_RATIO(config: AppConfig) -> None:
    """[[S2-SELL-RATIO]] require sells / trades >= min_share when 1h trades > threshold.

    Rejects as sell_side_risk. Zero denominator handled explicitly.
    Honeypot flow precedes sell ratio.
    """

    # 1. Total trades <= threshold (e.g., 50 total): rule does not trigger
    # e.g., 48 buys, 2 sells = 50 trades. 2/50 = 0.04 < 0.15, but trades is not > 50!
    below_thresh_token = make_valid_token(buys_1h=48, sells_1h=2)
    assert arithmetic_check(below_thresh_token, config).passed is True

    # 2. Total trades > threshold (e.g., 100 trades) and ratio < min_share
    # e.g. 90 buys, 10 sells = 100 trades. 10/100 = 0.10 < 0.15
    low_ratio_token = make_valid_token(buys_1h=90, sells_1h=10)
    res_low = arithmetic_check(low_ratio_token, config)
    assert res_low.passed is False
    assert res_low.reason == Reason.sell_side_risk

    # 3. Exact boundary: ratio == min_share
    # e.g. 85 buys, 15 sells = 100 trades. 15/100 = 0.15 == min_share
    exact_ratio_token = make_valid_token(buys_1h=85, sells_1h=15)
    assert arithmetic_check(exact_ratio_token, config).passed is True

    # 4. Ratio > min_share passes
    high_ratio_token = make_valid_token(buys_1h=80, sells_1h=20)
    assert arithmetic_check(high_ratio_token, config).passed is True

    # 5. Precedence: honeypot flow precedes sell ratio
    # e.g. 60 buys, 0 sells -> 60 trades > 50, but honeypot triggers
    hp_token = make_valid_token(buys_1h=60, sells_1h=0)
    res_hp = arithmetic_check(hp_token, config)
    assert res_hp.passed is False
    assert res_hp.reason == Reason.honeypot


def test_arithmetic_zero_trades_and_missing_security_not_rejected(config: AppConfig) -> None:
    """Zero denominator is handled; missing security metadata before Stage 2b is not rejected."""
    # 0 buys and 0 sells
    tok_zero_trades = make_valid_token(buys_1h=0, sells_1h=0)
    res = arithmetic_check(tok_zero_trades, config)
    assert res.passed is True

    # Security fields missing (all None)
    assert tok_zero_trades.mint_authority_renounced is None
    assert tok_zero_trades.is_honeypot is None
    assert tok_zero_trades.top_10_holder_percent is None


def test_arithmetic_order_precedence(config: AppConfig) -> None:
    """The first failed check in the ordered table supplies the reason."""
    # Fails age AND liquidity -> age_out_of_bounds
    tok_age_and_liq = make_valid_token(age_minutes=5.0, liquidity_usd=100.0)
    res = arithmetic_check(tok_age_and_liq, config)
    assert res.passed is False
    assert res.reason == Reason.age_out_of_bounds

    # Passes age, fails liquidity AND volume -> low_liquidity
    tok_liq_and_vol = make_valid_token(liquidity_usd=100.0, volume_24h_usd=100.0)
    res = arithmetic_check(tok_liq_and_vol, config)
    assert res.passed is False
    assert res.reason == Reason.low_liquidity





