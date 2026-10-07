from decimal import Decimal

import pytest

from config import PreflightConfig
from execution.preflight import PreflightChecker
from models.contracts import Network, OperationalReason, PriceMark, Quote
from models.schemas import NormalizedToken


@pytest.fixture
def preflight_config() -> PreflightConfig:
    return PreflightConfig(
        max_price_move_pct=5.0,
        max_price_impact_pct=3.0,
        max_liquidity_drop_pct=20.0,
    )


@pytest.fixture
def base_token() -> NormalizedToken:
    return NormalizedToken(
        network=Network.solana,
        address="So11111111111111111111111111111111111111112",
        ticker="SOL",
        name="Solana",
        pool_address="pool1",
        dex_id="raydium",
        quote_token_address="USDC",
        source="jupiter",
        created_at_ts=1000,
        age_minutes=60.0,
        liquidity_usd=10000.0,
        market_cap_usd=50000.0,
        volume_24h_usd=20000.0,
        volume_5m_usd=500.0,
        price_usd=10.0,
        price_change_5m=0.01,
        price_change_1h=0.05,
        price_change_24h=0.10,
        buys_5m=10,
        sells_5m=5,
        buys_1h=50,
        sells_1h=25,
        buys_24h=200,
        sells_24h=100,
        tx_count_24h=300,
        buy_sell_imbalance_5m=0.33,
        buy_sell_imbalance_1h=0.33,
        buy_sell_imbalance_24h=0.33,
    )


@pytest.fixture
def base_mark() -> PriceMark:
    return PriceMark(
        price=Decimal("10.0"),
        liquidity_usd=Decimal("10000.0"),
        native_usd=Decimal("150.0"),
        source_ts=1000,
        fetched_ts=1000,
        source="test",
    )


@pytest.fixture
def base_quote() -> Quote:
    return Quote(
        network=Network.solana,
        address="So11111111111111111111111111111111111111112",
        side="BUY",
        input_raw=30000000,
        output_raw=3000000000,
        decimals=9,
        min_output_raw=2970000000,
        price_impact_pct=2.0,
        source_price=Decimal("10.0"),
        reference_price=Decimal("10.0"),
        network_fee_native=Decimal("0.0001"),
        embedded_fee_pct=0.25,
        slippage_bps=100,
        source_ts=1000,
        expiry_ts=1030,
        route_identity="jupiter_v6_route",
    )


def test_preflight_clean_passes(
    preflight_config: PreflightConfig,
    base_token: NormalizedToken,
    base_mark: PriceMark,
    base_quote: Quote,
) -> None:
    checker = PreflightChecker(preflight_config, quote_max_age_seconds=15)
    result = checker.check(token=base_token, fresh_mark=base_mark, quote=base_quote, now=1005)
    assert result.passed is True
    assert result.reason is None
    assert result.transient is False


def test_preflight_quote_expired(
    preflight_config: PreflightConfig,
    base_token: NormalizedToken,
    base_mark: PriceMark,
    base_quote: Quote,
) -> None:
    """[[E-PREFLIGHT]] Quotes expire after quote_max_age_seconds (15s) or expiry_ts."""
    checker = PreflightChecker(preflight_config, quote_max_age_seconds=15)
    # now = 1016 -> age is 16s > 15s
    res_age = checker.check(token=base_token, fresh_mark=base_mark, quote=base_quote, now=1016)
    assert res_age.passed is False
    assert res_age.reason == OperationalReason.quote_expired
    assert res_age.transient is True

    # now >= quote.expiry_ts (1030)
    quote_exp = base_quote.model_copy(update={"source_ts": 1025, "expiry_ts": 1030})
    res_exp = checker.check(token=base_token, fresh_mark=base_mark, quote=quote_exp, now=1030)
    assert res_exp.passed is False
    assert res_exp.reason == OperationalReason.quote_expired
    assert res_exp.transient is True


def test_preflight_price_move_boundary_and_rejection(
    preflight_config: PreflightConfig,
    base_token: NormalizedToken,
    base_mark: PriceMark,
    base_quote: Quote,
) -> None:
    """[[E-PREFLIGHT]] Reject if absolute price movement > max_price_move_pct (5%).
    Equality is allowed.
    """
    checker = PreflightChecker(preflight_config, quote_max_age_seconds=15)

    # 1. Price moved exactly 5.0% ($10.0 -> $10.50): equality is allowed, passes!
    mark_eq = base_mark.model_copy(update={"price": Decimal("10.50")})
    res_eq = checker.check(token=base_token, fresh_mark=mark_eq, quote=base_quote, now=1005)
    assert res_eq.passed is True

    # 2. Price moved 5.1% ($10.0 -> $10.51): > 5.0%, rejected!
    mark_up = base_mark.model_copy(update={"price": Decimal("10.51")})
    res_up = checker.check(token=base_token, fresh_mark=mark_up, quote=base_quote, now=1005)
    assert res_up.passed is False
    assert res_up.reason == OperationalReason.preflight_failed

    # 3. Price moved down 5.1% ($10.0 -> $9.49): > 5.0%, rejected!
    mark_down = base_mark.model_copy(update={"price": Decimal("9.49")})
    res_down = checker.check(token=base_token, fresh_mark=mark_down, quote=base_quote, now=1005)
    assert res_down.passed is False
    assert res_down.reason == OperationalReason.preflight_failed


def test_preflight_price_impact_boundary_and_rejection(
    preflight_config: PreflightConfig,
    base_token: NormalizedToken,
    base_mark: PriceMark,
    base_quote: Quote,
) -> None:
    """[[E-PREFLIGHT]] Reject if price impact > max_price_impact_pct (3%). Equality is allowed."""
    checker = PreflightChecker(preflight_config, quote_max_age_seconds=15)

    # 1. Price impact == 3.0%: equality is allowed, passes!
    quote_eq = base_quote.model_copy(update={"price_impact_pct": 3.0})
    res_eq = checker.check(token=base_token, fresh_mark=base_mark, quote=quote_eq, now=1005)
    assert res_eq.passed is True

    # 2. Price impact == 3.01%: rejected!
    quote_high = base_quote.model_copy(update={"price_impact_pct": 3.01})
    res_high = checker.check(token=base_token, fresh_mark=base_mark, quote=quote_high, now=1005)
    assert res_high.passed is False
    assert res_high.reason == OperationalReason.preflight_failed


def test_preflight_liquidity_drop_boundary_and_rejection(
    preflight_config: PreflightConfig,
    base_token: NormalizedToken,
    base_mark: PriceMark,
    base_quote: Quote,
) -> None:
    """[[E-PREFLIGHT]] Reject if liquidity drop > max_liquidity_drop_pct (20%).
    Equality is allowed.
    """
    checker = PreflightChecker(preflight_config, quote_max_age_seconds=15)

    # 1. Liquidity dropped exactly 20% (10000 -> 8000): passes!
    mark_eq = base_mark.model_copy(update={"liquidity_usd": Decimal("8000.0")})
    res_eq = checker.check(token=base_token, fresh_mark=mark_eq, quote=base_quote, now=1005)
    assert res_eq.passed is True

    # 2. Liquidity dropped 20.1% (10000 -> 7990): rejected!
    mark_drop = base_mark.model_copy(update={"liquidity_usd": Decimal("7990.0")})
    res_drop = checker.check(token=base_token, fresh_mark=mark_drop, quote=base_quote, now=1005)
    assert res_drop.passed is False
    assert res_drop.reason == OperationalReason.preflight_failed
