"""Milestone M4: Stage 2a arithmetic filters tests.

Validates requirements:
[S2-01] Age bounds >= 15 min and <= 72 h.
[S2-02] Liquidity >= 12,000 USD.
[S2-03] 24h volume >= 40,000 USD.
[S2-04] Market cap >= 60,000 USD and <= 8,000,000 USD.
[S2-05] 24h transaction count >= 150.
[S2-06] Honeypot flow signature: sells_1h == 0 and buys_1h >= 20.
[S2-07] Sell ratio: sells_1h / (buys_1h + sells_1h) < 0.15 with trades > 50 -> sell_side_risk.
[S2-08] Table-driven boundary tests for every filter threshold (below, at, above).
[S1-04] Missing required metrics result in fail-closed data_unavailable rejection.
"""

from typing import Any

import pytest

from config import AppConfig, load_config
from filters.arithmetic import arithmetic_check
from models.contracts import Network, Reason
from models.schemas import NormalizedToken


def make_test_token(**overrides: Any) -> NormalizedToken:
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


def test_s2_01_age_bounds(config: AppConfig) -> None:
    """[S2-01] Age filter: age >= 15 min and <= 72 h (4320 min)."""
    # Just below min (14.9 min) -> reject age_out_of_bounds
    t_young = make_test_token(age_minutes=14.9)
    res = arithmetic_check(t_young, config)
    assert not res.passed
    assert res.reason == Reason.age_out_of_bounds

    # Exact min (15.0 min) -> pass
    t_min = make_test_token(age_minutes=15.0)
    assert arithmetic_check(t_min, config).passed

    # Inside range (360 min) -> pass
    t_mid = make_test_token(age_minutes=360.0)
    assert arithmetic_check(t_mid, config).passed

    # Exact max (4320.0 min = 72h) -> pass
    t_max = make_test_token(age_minutes=4320.0)
    assert arithmetic_check(t_max, config).passed

    # Just above max (4320.1 min) -> reject age_too_old / minutes_override 100000
    t_old = make_test_token(age_minutes=4320.1)
    res_old = arithmetic_check(t_old, config)
    assert not res_old.passed
    assert res_old.reason in (Reason.age_too_old, Reason.age_out_of_bounds)
    assert res_old.metrics.get("minutes_override") == 100000 or res_old.reason == Reason.age_too_old


def test_s2_02_liquidity_threshold(config: AppConfig) -> None:
    """[S2-02] Liquidity >= 12,000 USD (low_liquidity)."""
    min_liq = float(config.filters.liquidity_usd_min)
    assert min_liq == 12000.0

    # Below (11,999.99) -> reject
    t_low = make_test_token(liquidity_usd=min_liq - 0.01)
    res = arithmetic_check(t_low, config)
    assert not res.passed
    assert res.reason == Reason.low_liquidity

    # Exact (12,000.00) -> pass
    t_exact = make_test_token(liquidity_usd=min_liq)
    assert arithmetic_check(t_exact, config).passed

    # Above (12,000.01) -> pass
    t_above = make_test_token(liquidity_usd=min_liq + 0.01)
    assert arithmetic_check(t_above, config).passed


def test_s2_03_volume_threshold(config: AppConfig) -> None:
    """[S2-03] 24h volume >= 40,000 USD (low_volume)."""
    min_vol = float(config.filters.volume_24h_usd_min)
    assert min_vol == 40000.0

    # Below (39,999.99) -> reject
    t_low = make_test_token(volume_24h_usd=min_vol - 0.01)
    res = arithmetic_check(t_low, config)
    assert not res.passed
    assert res.reason == Reason.low_volume

    # Exact (40,000.00) -> pass
    t_exact = make_test_token(volume_24h_usd=min_vol)
    assert arithmetic_check(t_exact, config).passed

    # Above (40,000.01) -> pass
    t_above = make_test_token(volume_24h_usd=min_vol + 0.01)
    assert arithmetic_check(t_above, config).passed


def test_s2_04_market_cap_bounds(config: AppConfig) -> None:
    """[S2-04] Market cap >= 60,000 USD and <= 8,000,000 USD (mcap_out_of_bounds)."""
    min_mcap = float(config.filters.mcap_usd.min)
    max_mcap = float(config.filters.mcap_usd.max)
    assert min_mcap == 60000.0
    assert max_mcap == 8000000.0

    # Below min (59,999.99) -> reject
    t_low = make_test_token(market_cap_usd=min_mcap - 0.01)
    res_low = arithmetic_check(t_low, config)
    assert not res_low.passed
    assert res_low.reason == Reason.mcap_out_of_bounds

    # Exact min (60,000.00) -> pass
    t_min = make_test_token(market_cap_usd=min_mcap)
    assert arithmetic_check(t_min, config).passed

    # Exact max (8,000,000.00) -> pass
    t_max = make_test_token(market_cap_usd=max_mcap)
    assert arithmetic_check(t_max, config).passed

    # Above max (8,000,000.01) -> reject
    t_high = make_test_token(market_cap_usd=max_mcap + 0.01)
    res_high = arithmetic_check(t_high, config)
    assert not res_high.passed
    assert res_high.reason == Reason.mcap_out_of_bounds


def test_s2_05_tx_count_threshold(config: AppConfig) -> None:
    """[S2-05] 24h transaction count >= 150 (low_activity)."""
    min_tx = config.filters.tx_count_24h_min
    assert min_tx == 150

    # Below (149) -> reject
    t_low = make_test_token(tx_count_24h=min_tx - 1)
    res = arithmetic_check(t_low, config)
    assert not res.passed
    assert res.reason == Reason.low_activity

    # Exact (150) -> pass
    t_exact = make_test_token(tx_count_24h=min_tx)
    assert arithmetic_check(t_exact, config).passed

    # Above (151) -> pass
    t_above = make_test_token(tx_count_24h=min_tx + 1)
    assert arithmetic_check(t_above, config).passed


def test_s2_06_honeypot_flow_signature(config: AppConfig) -> None:
    """[S2-06] Honeypot flow signature: sells_1h == 0 and buys_1h >= 20 -> permanent honeypot."""
    sells_eq = config.filters.honeypot_signature.sells_1h_equals
    buys_min = config.filters.honeypot_signature.buys_1h_min
    assert sells_eq == 0
    assert buys_min == 20

    # Exact trigger: sells == 0, buys == 20
    t_hp = make_test_token(sells_1h=0, buys_1h=20)
    res = arithmetic_check(t_hp, config)
    assert not res.passed
    assert res.reason == Reason.honeypot

    # Sells == 0, buys == 25
    t_hp_more = make_test_token(sells_1h=0, buys_1h=25)
    res_more = arithmetic_check(t_hp_more, config)
    assert not res_more.passed
    assert res_more.reason == Reason.honeypot

    # Sells == 0, buys == 19 (< 20, not honeypot signature)
    t_not_hp = make_test_token(sells_1h=0, buys_1h=19)
    res_not_hp = arithmetic_check(t_not_hp, config)
    assert res_not_hp.reason != Reason.honeypot

    # Sells == 1, buys == 20 (sells != 0, not zero-sell honeypot)
    t_has_sells = make_test_token(sells_1h=1, buys_1h=20)
    res_has_sells = arithmetic_check(t_has_sells, config)
    assert res_has_sells.reason != Reason.honeypot


def test_s2_07_sell_side_risk(config: AppConfig) -> None:
    """[S2-07] sells_1h / (buys_1h + sells_1h) < 0.15 with trades > 50 -> sell_side_risk."""
    # trades <= 50 (e.g. 48 buys, 2 sells = 50 total trades): rule does not trigger
    t_50 = make_test_token(buys_1h=48, sells_1h=2)
    assert arithmetic_check(t_50, config).passed

    # trades > 50 (e.g. 51 trades: 45 buys, 6 sells -> 6/51 = 0.1176 < 0.15) -> reject
    t_51 = make_test_token(buys_1h=45, sells_1h=6)
    res = arithmetic_check(t_51, config)
    assert not res.passed
    assert res.reason == Reason.sell_side_risk

    # Exact boundary: 100 trades, 15 sells (15/100 = 0.15 == min_share) -> pass
    t_exact = make_test_token(buys_1h=85, sells_1h=15)
    assert arithmetic_check(t_exact, config).passed

    # Above boundary: 100 trades, 16 sells (16/100 = 0.16 > 0.15) -> pass
    t_above = make_test_token(buys_1h=84, sells_1h=16)
    assert arithmetic_check(t_above, config).passed


def test_s2_08_table_driven_boundaries(config: AppConfig) -> None:
    """[S2-08] Table-driven boundary tests for every arithmetic filter threshold."""
    table = [
        # (field, test_value, expected_passed, expected_reason)
        # Age min (15)
        ("age_minutes", 14.99, False, Reason.age_out_of_bounds),
        ("age_minutes", 15.00, True, None),
        ("age_minutes", 15.01, True, None),
        # Age max (4320)
        ("age_minutes", 4319.99, True, None),
        ("age_minutes", 4320.00, True, None),
        ("age_minutes", 4320.01, False, Reason.age_too_old),
        # Liquidity min (12000)
        ("liquidity_usd", 11999.9, False, Reason.low_liquidity),
        ("liquidity_usd", 12000.0, True, None),
        ("liquidity_usd", 12000.1, True, None),
        # Volume 24h min (40000)
        ("volume_24h_usd", 39999.9, False, Reason.low_volume),
        ("volume_24h_usd", 40000.0, True, None),
        ("volume_24h_usd", 40000.1, True, None),
        # Mcap min (60000)
        ("market_cap_usd", 59999.9, False, Reason.mcap_out_of_bounds),
        ("market_cap_usd", 60000.0, True, None),
        ("market_cap_usd", 60000.1, True, None),
        # Mcap max (8000000)
        ("market_cap_usd", 7999999.9, True, None),
        ("market_cap_usd", 8000000.0, True, None),
        ("market_cap_usd", 8000000.1, False, Reason.mcap_out_of_bounds),
        # Tx count min (150)
        ("tx_count_24h", 149, False, Reason.low_activity),
        ("tx_count_24h", 150, True, None),
        ("tx_count_24h", 151, True, None),
    ]

    for field, val, expected_passed, expected_reason in table:
        tok = make_test_token(**{field: val})
        res = arithmetic_check(tok, config)
        assert res.passed == expected_passed, f"Failed for {field}={val}: got {res}"
        if expected_reason is not None:
            assert res.reason == expected_reason, f"Failed reason for {field}={val}"


def test_s1_04_missing_required_metrics_fail_closed(config: AppConfig) -> None:
    """[S1-04] Missing required metrics results in fail-closed data_unavailable rejection."""
    # Test each critical metric being None
    critical_fields = (
        "age_minutes",
        "liquidity_usd",
        "volume_24h_usd",
        "market_cap_usd",
        "price_usd",
        "tx_count_24h",
    )
    for field in critical_fields:
        tok = make_test_token()
        # Use object.__setattr__ to bypass Pydantic frozen or type constraints if any
        object.__setattr__(tok, field, None)
        res = arithmetic_check(tok, config)
        assert not res.passed, f"Expected fail-closed for {field}=None"
        assert res.reason == Reason.data_unavailable
