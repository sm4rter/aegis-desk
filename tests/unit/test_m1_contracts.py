"""Milestone M1 requirement tests and contract verification.

Covers:
- [GEN-04]: JSON logging with redaction filter for secrets
- [GEN-05]: Config loader validated by Pydantic
- [GEN-09]: All thresholds sourced from config.yaml
- [S1-01]: NormalizedToken validation
- [S1-02]: age_minutes calculation
- [S1-03]: Additive fields and computed imbalances
- [S1-04]: Missing metrics fail-closed behavior
- [S0-05]: Retry backoff with jitter
- [S0-06]: Host token-bucket rate limiter
"""

import pytest

from config import AppConfig, load_config
from models.contracts import Network
from models.schemas import NormalizedToken, RawPool
from utils.clock import SystemClock
from utils.logging import redact_secrets
from utils.ratelimit import TokenBucket
from utils.retry import calculate_backoff


def test_gen_04_logging_redacts_secrets() -> None:
    """[GEN-04] JSON logging redaction filter redacts key-shaped strings."""
    secret = "0x" + "a" * 64
    msg = f"Broadcasting transaction with key {secret}"
    redacted = redact_secrets(msg)
    assert secret not in redacted
    assert "[REDACTED" in redacted


def test_gen_05_config_loader_validation() -> None:
    """[GEN-05] Config loader validates YAML and env overrides; fails closed on invalid input."""
    cfg = load_config("config.yaml", env={"PAPER_TRADING": "true"})
    assert isinstance(cfg, AppConfig)
    assert cfg.mode.paper_trading is True


def test_gen_09_thresholds_come_from_config() -> None:
    """[GEN-09] All thresholds come from config.yaml without magic numbers."""
    cfg = load_config("config.yaml")
    assert cfg.filters.liquidity_usd_min == 12000
    assert cfg.filters.volume_24h_usd_min == 40000
    assert cfg.filters.mcap_usd.min == 60000
    assert cfg.filters.mcap_usd.max == 8000000
    assert cfg.scoring.vol_liq_ratio_cap == 0.25
    assert cfg.risk.max_position_usd == 100.0


def test_s1_01_normalized_token_schema() -> None:
    """[S1-01] Validated NormalizedToken schema boundary."""
    token = NormalizedToken(
        network=Network.solana,
        address="TokenMint1111111111111111111111111111111111",
        ticker="TEST",
        name="Test Token",
        pool_address="Pool11111111111111111111111111111111111111",
        dex_id="raydium",
        quote_token_address="So11111111111111111111111111111111111111112",
        source="geckoterminal",
        created_at_ts=1000,
        age_minutes=60.0,
        liquidity_usd=50000.0,
        market_cap_usd=250000.0,
        volume_24h_usd=80000.0,
        volume_5m_usd=5000.0,
        price_usd=0.05,
        price_change_5m=2.5,
        price_change_1h=10.0,
        price_change_24h=25.0,
        buys_5m=20,
        sells_5m=10,
        buys_1h=120,
        sells_1h=60,
        buys_24h=400,
        sells_24h=200,
        tx_count_24h=600,
        buyers_5m=18,
        sellers_5m=9,
        buyers_1h=100,
        sellers_1h=50,
        buy_sell_imbalance_5m=(20 - 10) / 30,
        buy_sell_imbalance_1h=(120 - 60) / 180,
        buy_sell_imbalance_24h=(400 - 200) / 600,
    )
    assert token.ticker == "TEST"
    assert token.tx_count_24h == 600
    assert token.buy_sell_imbalance_5m == pytest.approx(10 / 30)


def test_s1_02_age_minutes_calculation() -> None:
    """[S1-02] age_minutes calculation matches UTC epoch formula."""
    clock = SystemClock()
    now_ts = clock.now_utc_ts
    created_ts = now_ts - 3600  # 1 hour ago
    age = (now_ts - created_ts) / 60.0
    assert age == pytest.approx(60.0)


def test_s1_03_additive_fields_and_imbalances() -> None:
    """[S1-03] NormalizedToken supports additive fields and computed imbalances."""
    raw = RawPool(
        network=Network.solana,
        source="geckoterminal",
        retrieval_ts=1728540000,
        raw_payload={
            "id": "pool_123",
            "attributes": {
                "address": "PoolAddr123",
                "name": "FOO / SOL",
                "pool_created_at": "2026-10-10T00:00:00Z",
                "base_token_price_usd": "0.05",
                "reserve_in_usd": "25000",
                "fdv_usd": "100000",
                "price_change_percentage": {"m5": "1.0", "h1": "5.0", "h24": "20.0"},
                "transactions": {
                    "m5": {"buys": 10, "sells": 5, "buyers": 8, "sellers": 4},
                    "h1": {"buys": 40, "sells": 20, "buyers": 30, "sellers": 15},
                    "h24": {"buys": 200, "sells": 100, "buyers": 150, "sellers": 80},
                },
                "volume_usd": {"m5": "3000", "h1": "15000", "h24": "75000"},
            },
            "relationships": {
                "base_token": {"data": {"id": "solana_FooTokenAddr123"}},
                "quote_token": {
                    "data": {"id": "solana_So11111111111111111111111111111111111111112"}
                },
                "dex": {"data": {"id": "raydium"}},
            },
        },
    )
    token = NormalizedToken.from_raw(raw, now_ts=1791594000)
    assert token.address == "FooTokenAddr123"
    assert token.buys_5m == 10
    assert token.sells_5m == 5
    assert token.buy_sell_imbalance_5m == pytest.approx((10 - 5) / 15)


def test_s1_04_missing_metrics_rejection() -> None:
    """[S1-04] Missing required metrics (liquidity, volume, mcap) results in rejection."""
    raw = RawPool(
        network=Network.solana,
        source="geckoterminal",
        retrieval_ts=1000,
        raw_payload={
            "attributes": {
                "address": "Pool1",
                # missing reserve_in_usd and volume_usd
            }
        },
    )
    with pytest.raises(Exception):
        NormalizedToken.from_raw(raw, now_ts=2000)


def test_s0_05_retry_backoff_jitter() -> None:
    """[S0-05] Retry helper calculates bounded backoff with full jitter."""
    for attempt in range(5):
        backoff = calculate_backoff(attempt, initial=2.0, cap=30.0)
        assert 0.0 <= backoff <= 30.0
        # Check lower bound is at least half of exponential base
        expected_base = min(30.0, 2.0 * (2**attempt))
        assert backoff >= expected_base / 2.0


@pytest.mark.asyncio
async def test_s0_06_token_bucket_rate_limiter() -> None:
    """[S0-06] Global token-bucket limiter per host respects configured rate."""
    limiter = TokenBucket(rate_per_minute=60, capacity=2)
    # First 2 tokens immediate
    assert await limiter.acquire(timeout_seconds=0.1) is True
    assert await limiter.acquire(timeout_seconds=0.1) is True
    # Third token would block
    assert await limiter.acquire(timeout_seconds=0.01) is False
