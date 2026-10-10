"""Stage 2a zero-cost arithmetic kills per SPEC §7.3."""

from config import AppConfig, FiltersConfig
from models.contracts import CheckResult, Reason
from models.schemas import NormalizedToken


def arithmetic_check(
    token: NormalizedToken,
    config: AppConfig | FiltersConfig,
) -> CheckResult:
    """Synchronous pure zero-cost arithmetic checks per SPEC §7.3."""
    filters = config.filters if isinstance(config, AppConfig) else config

    # [[S1-04]] Fail-closed on missing required metrics
    if (
        token.age_minutes is None
        or token.liquidity_usd is None
        or token.volume_24h_usd is None
        or token.market_cap_usd is None
        or token.price_usd is None
        or token.tx_count_24h is None
    ):
        return CheckResult(
            passed=False,
            reason=Reason.data_unavailable,
            metrics={"error": "missing_required_metrics"},
        )

    # [[S2-AGE]]
    if token.age_minutes < filters.age_minutes.min:
        return CheckResult(
            passed=False,
            reason=Reason.age_out_of_bounds,
            metrics={"age_minutes": token.age_minutes, "min": filters.age_minutes.min},
        )
    if token.age_minutes > filters.age_minutes.max:
        return CheckResult(
            passed=False,
            reason=Reason.age_too_old,
            metrics={
                "age_minutes": token.age_minutes,
                "max": filters.age_minutes.max,
                "minutes_override": 100000,
            },
        )

    # [[S2-LIQ]]
    if token.liquidity_usd < float(filters.liquidity_usd_min):
        return CheckResult(
            passed=False,
            reason=Reason.low_liquidity,
            metrics={
                "liquidity_usd": token.liquidity_usd,
                "min": float(filters.liquidity_usd_min),
            },
        )

    # [[S2-VOLUME]]
    if token.volume_24h_usd < float(filters.volume_24h_usd_min):
        return CheckResult(
            passed=False,
            reason=Reason.low_volume,
            metrics={
                "volume_24h_usd": token.volume_24h_usd,
                "min": float(filters.volume_24h_usd_min),
            },
        )

    # [[S2-MCAP]]
    if token.market_cap_usd < filters.mcap_usd.min or token.market_cap_usd > filters.mcap_usd.max:
        return CheckResult(
            passed=False,
            reason=Reason.mcap_out_of_bounds,
            metrics={
                "market_cap_usd": token.market_cap_usd,
                "min": filters.mcap_usd.min,
                "max": filters.mcap_usd.max,
            },
        )

    # [[S2-ACTIVITY]]
    if token.tx_count_24h < filters.tx_count_24h_min:
        return CheckResult(
            passed=False,
            reason=Reason.low_activity,
            metrics={"tx_count_24h": token.tx_count_24h, "min": filters.tx_count_24h_min},
        )

    # [[S2-HONEYPOT-FLOW]]
    sells_1h = token.sells_1h if token.sells_1h is not None else 0
    buys_1h = token.buys_1h if token.buys_1h is not None else 0
    if (
        sells_1h == filters.honeypot_signature.sells_1h_equals
        and buys_1h >= filters.honeypot_signature.buys_1h_min
    ):
        return CheckResult(
            passed=False,
            reason=Reason.honeypot,
            metrics={
                "sells_1h": sells_1h,
                "buys_1h": buys_1h,
                "sells_1h_equals": filters.honeypot_signature.sells_1h_equals,
                "buys_1h_min": filters.honeypot_signature.buys_1h_min,
            },
        )

    # [[S2-SELL-RATIO]]
    trades_1h = buys_1h + sells_1h
    if trades_1h > filters.sell_ratio.trades_1h_greater_than:
        ratio = sells_1h / trades_1h if trades_1h > 0 else 0.0
        if ratio < filters.sell_ratio.min_share:
            return CheckResult(
                passed=False,
                reason=Reason.sell_side_risk,
                metrics={
                    "trades_1h": trades_1h,
                    "sells_1h": sells_1h,
                    "sell_ratio": ratio,
                    "min_share": filters.sell_ratio.min_share,
                },
            )

    return CheckResult(
        passed=True,
        metrics={
            "age_minutes": token.age_minutes,
            "liquidity_usd": token.liquidity_usd,
            "volume_24h_usd": token.volume_24h_usd,
            "market_cap_usd": token.market_cap_usd,
            "tx_count_24h": token.tx_count_24h,
            "sells_1h": sells_1h,
            "buys_1h": buys_1h,
        },
    )
