import logging
from decimal import Decimal
from typing import Any

from config import RiskConfig, SocialConfig
from models.contracts import (
    BankrollMark,
    Candidate,
    OperationalReason,
    PriceMark,
    SizingProposal,
    SizingRequest,
    SizingResult,
)

logger = logging.getLogger(__name__)


class Sizer:
    def __init__(
        self,
        risk_config: RiskConfig | None = None,
        social_config: SocialConfig | None = None,
    ) -> None:
        self.risk_config = risk_config or self._default_risk_config()
        self.social_config = social_config or self._default_social_config()

    @staticmethod
    def _default_risk_config() -> Any:
        class DummyRisk:
            position_size_pct_of_bankroll = 5.0
            max_position_usd = 100.0
            min_position_usd = 10.0
            max_pool_fraction = 0.05
            native_reserve_usd = 50.0
            max_round_trip_cost_pct = 5.0
            assumed_lp_fee_pct = 0.3

        return DummyRisk()

    @staticmethod
    def _default_social_config() -> Any:
        class DummySocial:
            no_social_size_multiplier = 0.6

        return DummySocial()

    def propose(
        self,
        candidate: Candidate,
        bankroll: BankrollMark,
        mark: PriceMark,
    ) -> SizingProposal:
        """[[E-SIZING]] Calculate provisional notional based on position_size_pct_of_bankroll
        capped by max_position_usd, liquidity fraction, spendable funds (minus native_reserve_usd).
        Apply no-social multiplier after caps.
        """
        base_notional = (
            bankroll.equity_usd
            * Decimal(str(self.risk_config.position_size_pct_of_bankroll))
            / Decimal("100")
        )
        cap_max = Decimal(str(self.risk_config.max_position_usd))
        liq_usd = mark.liquidity_usd if mark.liquidity_usd is not None else Decimal("0")
        cap_pool = liq_usd * Decimal(str(self.risk_config.max_pool_fraction))

        spendable_cash = max(
            Decimal("0"),
            bankroll.cash_usd - bankroll.native_reserve_usd - bankroll.committed_costs_usd,
        )

        provisional = min(base_notional, cap_max, cap_pool, spendable_cash)

        if not candidate.social_verified:
            multiplier = Decimal(str(self.social_config.no_social_size_multiplier))
            provisional = provisional * multiplier

        # Floor provisional raw units
        raw_units = 0
        if mark.price is not None and mark.price > Decimal("0"):
            decimals = 9
            token_units = provisional / mark.price
            raw_units = int(token_units * Decimal(10**decimals))

        return SizingProposal(
            provisional_notional_usd=provisional,
            provisional_input_raw=raw_units,
            source_ts=mark.source_ts,
        )

    def calculate(self, request: SizingRequest) -> SizingResult:
        """[[E-BANKROLL]] [[E-SIZING]] [[E-COST]] Final execution sizing calculation."""
        # Missing or untrusted bankroll blocks entry
        if not request.bankroll.trusted:
            return SizingResult(
                passed=False,
                reason=OperationalReason.untrusted_bankroll,
                transient=True,
            )

        # Missing or invalid native-USD conversion blocks entry
        if request.mark.native_usd is None or request.mark.native_usd <= Decimal("0"):
            return SizingResult(
                passed=False,
                reason=OperationalReason.untrusted_bankroll,
                transient=True,
            )

        if request.mark.price is None or request.mark.price <= Decimal("0"):
            return SizingResult(
                passed=False,
                reason=OperationalReason.size_below_minimum,
                transient=False,
            )

        proposal = self.propose(request.candidate, request.bankroll, request.mark)
        provisional_notional = proposal.provisional_notional_usd

        # Cost budgeting
        eq = request.entry_quote
        rq = request.reverse_quote

        if (
            eq.price_impact_pct < 0.0
            or rq.price_impact_pct < 0.0
            or eq.network_fee_native < Decimal("0")
            or rq.network_fee_native < Decimal("0")
            or eq.embedded_fee_pct < 0.0
            or rq.embedded_fee_pct < 0.0
        ):
            return SizingResult(
                passed=False,
                reason=OperationalReason.cost_budget_exceeded,
                transient=False,
            )

        # Cap by spendable funds after native reserve and maximum network costs
        native_usd = request.mark.native_usd or Decimal("0")
        net_fee_native = eq.network_fee_native + rq.network_fee_native
        net_fee_usd = net_fee_native * native_usd

        spendable_after_costs = max(
            Decimal("0"),
            request.bankroll.cash_usd
            - request.bankroll.native_reserve_usd
            - request.bankroll.committed_costs_usd
            - net_fee_usd,
        )
        provisional_notional = min(provisional_notional, spendable_after_costs)

        # Calculate exact integer base units (round DOWN)
        token_units = provisional_notional / request.mark.price
        scale = Decimal(10**request.token_decimals)
        input_raw = int(token_units * scale)

        # Floor notional
        final_notional = (Decimal(input_raw) / scale) * request.mark.price

        # Check minimum position requirement
        min_position = Decimal(str(self.risk_config.min_position_usd))
        if final_notional < min_position:
            return SizingResult(
                passed=False,
                reason=OperationalReason.size_below_minimum,
                transient=False,
            )

        entry_lp_fee = (
            eq.embedded_fee_pct
            if eq.embedded_fee_pct > 0.0
            else float(self.risk_config.assumed_lp_fee_pct)
        )
        exit_lp_fee = (
            rq.embedded_fee_pct
            if rq.embedded_fee_pct > 0.0
            else float(self.risk_config.assumed_lp_fee_pct)
        )

        impact_pct = eq.price_impact_pct + rq.price_impact_pct
        native_usd = request.mark.native_usd or Decimal("0")
        net_fee_native = eq.network_fee_native + rq.network_fee_native
        net_fee_usd = net_fee_native * native_usd
        net_fee_pct = (
            float((net_fee_usd / final_notional) * Decimal("100")) if final_notional > 0 else 0.0
        )

        entry_slip_pct = eq.slippage_bps / 100.0
        exit_slip_pct = rq.slippage_bps / 100.0
        total_cost_pct = (
            impact_pct + entry_lp_fee + exit_lp_fee + net_fee_pct + entry_slip_pct + exit_slip_pct
        )

        max_cost_pct = float(self.risk_config.max_round_trip_cost_pct)
        effective_entry_slippage_bps = eq.slippage_bps

        if total_cost_pct > max_cost_pct:
            excess_pct = total_cost_pct - max_cost_pct
            if entry_slip_pct > excess_pct:
                tightened_slip_pct = entry_slip_pct - excess_pct
                effective_entry_slippage_bps = max(0, int(tightened_slip_pct * 100))
                total_cost_pct = max_cost_pct
            else:
                return SizingResult(
                    passed=False,
                    reason=OperationalReason.cost_budget_exceeded,
                    transient=False,
                )

        max_round_trip_cost_usd = final_notional * Decimal(str(total_cost_pct)) / Decimal("100")

        return SizingResult(
            passed=True,
            final_notional_usd=final_notional,
            input_raw=input_raw,
            token_decimals=request.token_decimals,
            reserve_usd=request.bankroll.native_reserve_usd,
            max_round_trip_cost_usd=max_round_trip_cost_usd,
            effective_entry_slippage_bps=effective_entry_slippage_bps,
            reason=None,
            transient=False,
        )
