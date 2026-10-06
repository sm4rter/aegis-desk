from typing import Any

import pytest
from pydantic import ValidationError

from models.contracts import Network, Reason
from models.schemas import (
    Fill,
    JudgeVerdict,
    NormalizationError,
    NormalizedToken,
    Position,
    RawPool,
    SocialProfile,
    Trade,
)


def test_raw_pool_validation_and_extra_forbidden() -> None:
    """RawPool requires valid fields, extra fields are forbidden."""
    pool = RawPool(
        network=Network.solana,
        source="geckoterminal",
        retrieval_ts=1700000000,
        raw_payload={"id": "solana_pool1"},
    )
    assert pool.network == Network.solana
    assert pool.source == "geckoterminal"
    assert pool.retrieval_ts == 1700000000
    assert pool.raw_payload == {"id": "solana_pool1"}
    assert pool.secondary_payload is None

    # Negative retrieval_ts is invalid
    with pytest.raises(ValidationError):
        RawPool(
            network=Network.solana,
            source="geckoterminal",
            retrieval_ts=-1,
            raw_payload={},
        )

    # Extra fields are forbidden
    with pytest.raises(ValidationError):
        RawPool(
            network=Network.solana,
            source="geckoterminal",
            retrieval_ts=1700000000,
            raw_payload={},
            extra_field="disallowed",  # type: ignore[call-arg]
        )


def test_normalized_token_schema_and_boundaries() -> None:
    """NormalizedToken enforces strict types, nonpositive price rejection, and bounds."""
    token_data: dict[str, Any] = {
        "network": Network.solana,
        "address": "So11111111111111111111111111111111111111112",
        "ticker": "SOL",
        "name": "Wrapped SOL",
        "pool_address": "Pool111111111111111111111111111111111111111",
        "dex_id": "raydium",
        "quote_token_address": "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v",
        "source": "geckoterminal",
        "created_at_ts": 1700000000,
        "age_minutes": 10.5,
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
    tok = NormalizedToken(**token_data)
    assert tok.ticker == "SOL"
    assert tok.price_usd == 150.25
    assert tok.top_10_holder_percent is None  # Optional security fields default to None

    # Nonpositive price rejected
    bad_price_data = dict(token_data)
    bad_price_data["price_usd"] = 0.0
    with pytest.raises(ValidationError):
        NormalizedToken(**bad_price_data)

    # Negative counts rejected
    bad_count_data = dict(token_data)
    bad_count_data["buys_5m"] = -1
    with pytest.raises(ValidationError):
        NormalizedToken(**bad_count_data)

    # Imbalance out of [-1.0, 1.0] rejected
    bad_imb_data = dict(token_data)
    bad_imb_data["buy_sell_imbalance_5m"] = 1.5
    with pytest.raises(ValidationError):
        NormalizedToken(**bad_imb_data)

    # Extra fields forbidden
    with pytest.raises(ValidationError):
        NormalizedToken(**token_data, forbidden_field="foo")  # type: ignore[call-arg]


def test_all_core_schemas_definitions_and_invariants() -> None:
    """All M2 required models validate bounds, probabilities [0,1], and forbid extras."""
    # SocialProfile
    sp = SocialProfile(
        handle="aegis_token",
        account_age_days=120.5,
        followers_count=5000,
        tweet_count=120,
        has_recycled_history=False,
        is_bot_swarm=False,
        effort_score=8.5,
        following_count=150,
        created_after_pool=False,
        created_at_ts=1690000000,
    )
    assert sp.effort_score == 8.5
    with pytest.raises(ValidationError):
        SocialProfile(
            handle="bad",
            account_age_days=-1,
            followers_count=1,
            tweet_count=1,
            has_recycled_history=False,
            is_bot_swarm=False,
            effort_score=11.0,  # > 10 invalid
        )

    # JudgeVerdict
    jv = JudgeVerdict(
        token_address="So11111111111111111111111111111111111111112",
        concentration_exit_risk_prob=0.15,
        momentum_already_spent_prob=0.10,
        volume_shape="crowd",
        volume_shape_prob=0.85,
        account_authenticity_score=9.0,
        composite_alpha_score=8.0,
        pass_verdict=True,
        veto_reason=None,
    )
    assert jv.pass_verdict is True
    with pytest.raises(ValidationError):
        JudgeVerdict(
            token_address="So11111111111111111111111111111111111111112",
            concentration_exit_risk_prob=1.5,  # > 1.0 invalid
            momentum_already_spent_prob=0.10,
            volume_shape="crowd",
            volume_shape_prob=0.85,
            account_authenticity_score=9.0,
            composite_alpha_score=8.0,
            pass_verdict=True,
        )

    # Position
    pos = Position(
        id=1,
        ticker="AEGIS",
        token_address="So11111111111111111111111111111111111111112",
        network=Network.solana,
        opened_at=1700000000,
        entry_price=10.0,
        peak_price=12.0,
        size_usd=100.0,
        tokens_held=10.0,
        trailing_stop_price=8.5,
        stage="RUNNING",
        initial_tokens=10.0,
        realized_proceeds_usd=0.0,
        fees_usd=0.5,
        entry_liquidity_usd=50000.0,
        entry_tx="tx1",
        is_paper=True,
    )
    assert pos.stage == "RUNNING"
    assert pos.id == 1
    with pytest.raises(ValidationError):
        Position(
            id=2,  # id must be 1 per check (id = 1)
            ticker="AEGIS",
            token_address="So11111111111111111111111111111111111111112",
            network=Network.solana,
            opened_at=1700000000,
            entry_price=10.0,
            peak_price=12.0,
            size_usd=100.0,
            tokens_held=10.0,
            trailing_stop_price=8.5,
            stage="RUNNING",
        )

    # Fill
    fill = Fill(
        side="BUY",
        network=Network.solana,
        token_address="So11111111111111111111111111111111111111112",
        tokens=10.0,
        tokens_raw=10000000000,
        price_usd=10.0,
        usd_value=100.0,
        fees_usd=0.25,
        tx_id="tx_fill_1",
        is_paper=True,
        ts=1700000000,
    )
    assert fill.tokens_raw == 10000000000

    # Trade
    trade = Trade(
        token_address="So11111111111111111111111111111111111111112",
        ticker="AEGIS",
        network=Network.solana,
        opened_at=1700000000,
        closed_at=1700003600,
        entry_price=10.0,
        exit_price=15.0,
        size_usd=100.0,
        pnl_usd=49.5,
        pnl_percent=49.5,
        exit_reason="tp2_trailing_stop",
        fees_usd=0.5,
        holding_seconds=3600,
        entry_tx="tx_in",
        exit_tx="tx_out",
        is_paper=True,
    )
    assert trade.pnl_usd == 49.5


def test_from_raw_geckoterminal_success() -> None:
    """[[S1-NORM]] [[M-AGE]] [[M-IMBALANCE]] [[S1-PROVENANCE]]
    GeckoTerminal normalization parses timestamps, flows, and provenance.
    """
    raw = RawPool(
        network=Network.solana,
        source="geckoterminal",
        retrieval_ts=1700001000,
        raw_payload={
            "id": "solana_PoolAddr111111111111111111111111111111111",
            "attributes": {
                "name": "Aegis / SOL",
                "address": "PoolAddr111111111111111111111111111111111",
                "pool_created_at": "2023-11-14T21:40:00Z",  # ts = 1699998000
                "base_token_price_usd": "1.25",
                "reserve_in_usd": "45000.50",
                "market_cap_usd": "250000.0",
                "fdv_usd": "300000.0",
                "volume_usd": {"m5": "1200.0", "h1": "15000.0", "h24": "80000.0"},
                "price_change_percentage": {"m5": "1.5", "h1": "4.2", "h24": "15.0"},
                "transactions": {
                    "m5": {"buys": 15, "sells": 5, "buyers": 12, "sellers": 4},
                    "h1": {"buys": 80, "sells": 20, "buyers": 60, "sellers": 15},
                    "h24": {"buys": 400, "sells": 100, "buyers": 250, "sellers": 80},
                },
            },
            "relationships": {
                "base_token": {"data": {"id": "solana_TokenMint1111111111111111111111111111111"}},
                "quote_token": {
                    "data": {"id": "solana_So11111111111111111111111111111111111111112"}
                },
                "dex": {"data": {"id": "raydium"}},
            },
        },
    )
    now = 1700001000
    token = NormalizedToken.from_raw(raw, now=now)
    assert token.network == Network.solana
    assert token.address == "TokenMint1111111111111111111111111111111"
    assert token.pool_address == "PoolAddr111111111111111111111111111111111"
    assert token.created_at_ts == 1699998000
    assert token.age_minutes == pytest.approx(50.0)
    assert token.liquidity_usd == 45000.50
    assert token.market_cap_usd == 250000.0
    assert token.volume_5m_usd == 1200.0
    assert token.volume_24h_usd == 80000.0
    assert token.price_usd == 1.25
    assert token.price_change_5m == 1.5
    assert token.price_change_1h == 4.2
    assert token.price_change_24h == 15.0
    assert token.buys_5m == 15
    assert token.sells_5m == 5
    assert token.buy_sell_imbalance_5m == pytest.approx((15 - 5) / (15 + 5))
    assert token.buys_1h == 80
    assert token.sells_1h == 20
    assert token.buy_sell_imbalance_1h == pytest.approx((80 - 20) / (80 + 20))
    assert token.buys_24h == 400
    assert token.sells_24h == 100
    assert token.tx_count_24h == 500
    assert token.buy_sell_imbalance_24h == pytest.approx((400 - 100) / (400 + 100))
    assert token.source_provenance["liquidity_usd"] == "geckoterminal"


def test_from_raw_dexscreener_success() -> None:
    """[[S1-NORM]] DexScreener timestamps (ms) converted to seconds and imbalances computed."""
    raw = RawPool(
        network=Network.base,
        source="dexscreener",
        retrieval_ts=1700001000,
        raw_payload={
            "chainId": "base",
            "dexId": "uniswap",
            "pairAddress": "0x4752ba5DBc23f44D87826276BF6Fd6b1C372aD24",
            "baseToken": {
                "address": "0x8909Dc15e40173Ff4699343b6eB8132c65e18eC6",
                "name": "BaseToken",
                "symbol": "BTK",
            },
            "quoteToken": {
                "address": "0x4200000000000000000000000000000000000006",
                "name": "WETH",
                "symbol": "WETH",
            },
            "priceUsd": "0.045",
            "pairCreatedAt": 1700000400000,  # in milliseconds!
            "liquidity": {"usd": 65000.0, "base": 1000000.0, "quote": 20.0},
            "marketCap": 450000.0,
            "volume": {"m5": 2500.0, "h1": 30000.0, "h24": 120000.0},
            "priceChange": {"m5": -0.5, "h1": 2.1, "h24": 8.4},
            "txns": {
                "m5": {"buys": 10, "sells": 10},
                "h1": {"buys": 50, "sells": 50},
                "h24": {"buys": 200, "sells": 200},
            },
            "info": {
                "socials": [{"type": "twitter", "url": "https://twitter.com/base_token"}],
            },
        },
    )
    now = 1700001000
    token = NormalizedToken.from_raw(raw, now=now)
    assert token.network == Network.base
    assert token.created_at_ts == 1700000400
    assert token.age_minutes == pytest.approx(10.0)
    assert token.price_usd == 0.045
    assert token.buy_sell_imbalance_5m == 0.0  # (10-10)/(10+10) = 0.0
    assert token.social_handle == "base_token"
    assert token.source_provenance["price_usd"] == "dexscreener"


def test_from_raw_secondary_fallback_fills_gaps_without_overwriting() -> None:
    """[[S1-PROVENANCE]] Secondary payload fills gaps in primary, but does not overwrite."""
    raw = RawPool(
        network=Network.solana,
        source="geckoterminal",
        retrieval_ts=1700001000,
        raw_payload={
            "id": "solana_Pool1",
            "attributes": {
                "name": "Token / SOL",
                "address": "Pool1",
                "pool_created_at": "2023-11-14T21:40:00Z",
                "base_token_price_usd": "2.0",
                "reserve_in_usd": "50000.0",
                "market_cap_usd": None,  # Missing in primary
                "fdv_usd": None,  # Missing in primary
                "volume_usd": {"m5": "100.0", "h1": "1000.0", "h24": "10000.0"},
                "price_change_percentage": {"m5": "0.0", "h1": "1.0", "h24": "5.0"},
                "transactions": {
                    "m5": {"buys": 5, "sells": 5},
                    "h1": {"buys": 20, "sells": 20},
                    "h24": {"buys": 100, "sells": 100},
                },
            },
            "relationships": {
                "base_token": {"data": {"id": "solana_Tok1"}},
                "quote_token": {"data": {"id": "solana_Quote1"}},
                "dex": {"data": {"id": "raydium"}},
            },
        },
        secondary_payload={
            "marketCap": 200000.0,  # Secondary provides marketCap
            "priceUsd": "999.0",  # Conflicting price in secondary
        },
    )
    token = NormalizedToken.from_raw(raw, now=1700001000)
    # Primary price is retained (2.0, NOT 999.0)
    assert token.price_usd == 2.0
    assert token.source_provenance["price_usd"] == "geckoterminal"
    # Secondary filled market_cap_usd
    assert token.market_cap_usd == 200000.0
    assert token.source_provenance["market_cap_usd"] == "dexscreener"


def test_from_raw_missing_required_field_raises_normalization_error() -> None:
    """[[S1-MISSING]]
    Missing required market fields raise typed NormalizationError with data_unavailable.
    """
    raw = RawPool(
        network=Network.solana,
        source="geckoterminal",
        retrieval_ts=1700001000,
        raw_payload={
            "id": "solana_Pool1",
            "attributes": {
                "name": "Token / SOL",
                "address": "Pool1",
                "pool_created_at": "2023-11-14T21:40:00Z",
                "base_token_price_usd": "2.0",
                "reserve_in_usd": None,  # Missing liquidity
                "market_cap_usd": "100000.0",
                "volume_usd": {"m5": "100.0", "h1": "1000.0", "h24": "10000.0"},
                "price_change_percentage": {"m5": "0.0", "h1": "1.0", "h24": "5.0"},
                "transactions": {
                    "m5": {"buys": 5, "sells": 5},
                    "h1": {"buys": 20, "sells": 20},
                    "h24": {"buys": 100, "sells": 100},
                },
            },
            "relationships": {
                "base_token": {"data": {"id": "solana_Tok1"}},
                "quote_token": {"data": {"id": "solana_Quote1"}},
                "dex": {"data": {"id": "raydium"}},
            },
        },
    )
    with pytest.raises(NormalizationError) as exc_info:
        NormalizedToken.from_raw(raw, now=1700001000)
    assert exc_info.value.reason == Reason.data_unavailable


def test_from_raw_future_creation_timestamp_raises() -> None:
    """[[S1-UNITS]] Future pool creation timestamp raises NormalizationError."""
    raw = RawPool(
        network=Network.solana,
        source="dexscreener",
        retrieval_ts=1700000000,
        raw_payload={
            "pairAddress": "Pool1",
            "baseToken": {"address": "Tok1", "name": "T", "symbol": "T"},
            "quoteToken": {"address": "Q1", "name": "Q", "symbol": "Q"},
            "dexId": "raydium",
            "pairCreatedAt": 1700005000000,  # Future creation! (now=1700000000)
            "priceUsd": "1.0",
            "liquidity": {"usd": 50000.0},
            "marketCap": 100000.0,
            "volume": {"m5": 100.0, "h1": 1000.0, "h24": 10000.0},
            "priceChange": {"m5": 0.0, "h1": 0.0, "h24": 0.0},
            "txns": {
                "m5": {"buys": 1, "sells": 1},
                "h1": {"buys": 1, "sells": 1},
                "h24": {"buys": 1, "sells": 1},
            },
        },
    )
    with pytest.raises(NormalizationError):
        NormalizedToken.from_raw(raw, now=1700000000)
