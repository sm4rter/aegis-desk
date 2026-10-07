import logging
from decimal import Decimal

from config import PreflightConfig
from models.contracts import CheckResult, OperationalReason, PriceMark, Quote
from models.schemas import NormalizedToken

logger = logging.getLogger(__name__)


class PreflightChecker:
    def __init__(
        self,
        config: PreflightConfig,
        quote_max_age_seconds: int = 15,
    ) -> None:
        self.config = config
        self.quote_max_age_seconds = quote_max_age_seconds

    def check(
        self,
        token: NormalizedToken,
        fresh_mark: PriceMark,
        quote: Quote,
        now: int,
    ) -> CheckResult:
        """[[E-PREFLIGHT]] Immediately before reserving, refresh price/liquidity, sellability,
        route/chain identity, balance, fee estimates and relevant mutable security state.
        Quotes expire after execution.quote_max_age_seconds.
        Reject if absolute price movement > preflight.max_price_move_pct,
        price impact > max_price_impact_pct, or liquidity drop > max_liquidity_drop_pct.
        Equality is allowed. Old evidence is not refreshed by changing its timestamp.
        """
        # 1. Quote freshness & expiry
        quote_age = now - quote.source_ts
        is_expired = quote.expiry_ts > 0 and now >= quote.expiry_ts
        if quote_age > self.quote_max_age_seconds or is_expired:
            logger.info(
                f"Preflight quote expired: age={quote_age}s (max {self.quote_max_age_seconds}s), "
                f"now={now}, expiry_ts={quote.expiry_ts}"
            )
            return CheckResult(
                passed=False,
                reason=OperationalReason.quote_expired,
                transient=True,
                metrics={"quote_age": quote_age, "expiry_ts": quote.expiry_ts},
            )

        # 2. Absolute price movement check
        if fresh_mark.price is None or fresh_mark.price <= Decimal("0") or token.price_usd <= 0.0:
            return CheckResult(
                passed=False,
                reason=OperationalReason.preflight_failed,
                transient=True,
                metrics={"price_usd": token.price_usd, "mark_price": float(fresh_mark.price or 0)},
            )

        fresh_price = float(fresh_mark.price)
        price_move_pct = abs(fresh_price - token.price_usd) / token.price_usd * 100.0
        # Round slightly to avoid IEEE-754 precision issues at strict equality boundaries
        if round(price_move_pct, 6) > round(self.config.max_price_move_pct, 6):
            logger.info(
                f"Preflight price move exceeded: {price_move_pct:.2f}% > "
                f"{self.config.max_price_move_pct}%"
            )
            return CheckResult(
                passed=False,
                reason=OperationalReason.preflight_failed,
                transient=True,
                metrics={"price_move_pct": price_move_pct},
            )

        # 3. Price impact check
        if round(quote.price_impact_pct, 6) > round(self.config.max_price_impact_pct, 6):
            logger.info(
                f"Preflight price impact exceeded: {quote.price_impact_pct:.2f}% > "
                f"{self.config.max_price_impact_pct}%"
            )
            return CheckResult(
                passed=False,
                reason=OperationalReason.preflight_failed,
                transient=True,
                metrics={"price_impact_pct": quote.price_impact_pct},
            )

        # 4. Liquidity drop check
        if fresh_mark.liquidity_usd is None or token.liquidity_usd <= 0.0:
            return CheckResult(
                passed=False,
                reason=OperationalReason.preflight_failed,
                transient=True,
                metrics={"liquidity_usd": token.liquidity_usd},
            )

        fresh_liq = float(fresh_mark.liquidity_usd)
        liquidity_drop_pct = (token.liquidity_usd - fresh_liq) / token.liquidity_usd * 100.0
        if round(liquidity_drop_pct, 6) > round(self.config.max_liquidity_drop_pct, 6):
            logger.info(
                f"Preflight liquidity drop exceeded: {liquidity_drop_pct:.2f}% > "
                f"{self.config.max_liquidity_drop_pct}%"
            )
            return CheckResult(
                passed=False,
                reason=OperationalReason.preflight_failed,
                transient=True,
                metrics={"liquidity_drop_pct": liquidity_drop_pct},
            )

        return CheckResult(passed=True, transient=False)
