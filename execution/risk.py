import logging
from typing import Any

from config import RiskConfig
from models.contracts import (
    ExitReason,
    IntentRequest,
    MarketResult,
    PositionUpdate,
    RiskTickResult,
    Stage,
)
from models.interfaces import Book, PriceFeed
from utils.clock import Clock

logger = logging.getLogger(__name__)


class DefaultPriceFeed(PriceFeed):
    async def mark(self, position_or_token: Any) -> MarketResult:
        return MarketResult(transient=False)


class DefaultRiskEngine:
    def __init__(self, book: Book, price_feed: PriceFeed, clock: Clock, config: RiskConfig) -> None:
        self.book = book
        self.price_feed = price_feed
        self.clock = clock
        self.config = config

    async def tick(self) -> RiskTickResult:
        position = await self.book.get_position()
        if not position:
            return RiskTickResult(evaluated=True, transient=False)

        mark_res = await self.price_feed.mark(position)
        now = self.clock.now()

        # Check blind exit condition first
        if not mark_res.mark or (
            now - mark_res.mark.source_ts > self.config.blind_exit_after_seconds
        ):
            if position.stage != Stage.EXITING and not position.pending_intent_id:
                req = IntentRequest(
                    position_key=position.position_key or "",
                    side="SELL",
                    action="EXIT",
                    raw_target=int(
                        float(position.tokens_held_raw or 0) if position.tokens_held_raw else 0
                    ),
                    slippage_bps=1000,
                    expected_stage=position.stage,
                    expected_version=position.version,
                    desired_stage=Stage.EXITING,
                )
                await self.book.prepare_intent(req)
                update = PositionUpdate(stage=Stage.EXITING)
                await self.book.cas_position(
                    position.position_key or "", position.stage, position.version, update
                )
                return RiskTickResult(
                    evaluated=True,
                    transient=False,
                    action_taken="blind_exit",
                    reason=ExitReason.blind_exit,
                )
            return RiskTickResult(evaluated=True, transient=True)

        if now - mark_res.mark.source_ts > self.config.max_price_age_seconds:
            return RiskTickResult(evaluated=True, transient=True)

        mark = mark_res.mark
        price = mark.price
        if not price:
            return RiskTickResult(evaluated=True, transient=True)

        current_price = float(price)

        # update peak if needed
        peak = max(current_price, position.peak_price)
        trailing_stop = position.trailing_stop_price
        stage = position.stage
        stop_policy = position.stop_policy

        entry = position.entry_price
        gain_pct = ((current_price - entry) / entry) * 100.0 if entry > 0 else 0.0

        # evaluate ratchets in order: TP2 -> Trail -> Breakeven -> Initial
        if stage == Stage.RUNNING:
            if not stop_policy:
                stop_policy = "INITIAL"
                trailing_stop = entry * (1.0 - self.config.initial_stop_pct / 100.0)

            if gain_pct >= self.config.breakeven_trigger_pct:
                candidate = entry * (1.0 + self.config.breakeven_stop_pct / 100.0)
                if candidate > trailing_stop:
                    trailing_stop = candidate
                    stage = Stage.TP1_HIT
                    stop_policy = "BREAKEVEN"

        # Trailing Stop: activates once trail_trigger_pct is hit
        if stop_policy in ("INITIAL", "BREAKEVEN") and gain_pct >= self.config.trail_trigger_pct:
            stop_policy = "TRAIL"

        if stop_policy == "TRAIL" and not position.tp2_completed:
            candidate = peak * (1.0 - self.config.trail_pct / 100.0)
            trailing_stop = max(trailing_stop, candidate)

        if stop_policy == "MOONBAG" or position.tp2_completed:
            stop_policy = "MOONBAG"
            candidate = peak * (1.0 - self.config.moonbag_trail_pct / 100.0)
            trailing_stop = max(trailing_stop, candidate)

        changed = False
        update = PositionUpdate()

        # check time stop [[R-TIME]]
        if now - position.opened_at > (self.config.time_stop_minutes * 60):
            if abs(gain_pct) <= self.config.time_stop_band_pct:
                if position.stage != Stage.EXITING and not position.pending_intent_id:
                    req = IntentRequest(
                        position_key=position.position_key or "",
                        side="SELL",
                        action="EXIT",
                        raw_target=int(
                            float(position.tokens_held_raw or 0) if position.tokens_held_raw else 0
                        ),
                        slippage_bps=1000,
                        expected_stage=stage,
                        expected_version=position.version,
                        desired_stage=Stage.EXITING,
                    )
                    await self.book.prepare_intent(req)
                    update.stage = Stage.EXITING
                    await self.book.cas_position(
                        position.position_key or "", position.stage, position.version, update
                    )
                    return RiskTickResult(
                        evaluated=True,
                        transient=False,
                        action_taken="time_stop",
                        reason=ExitReason.time_stop,
                    )

        # check stop [[R-STOP]]
        if current_price <= trailing_stop:
            if position.stage != Stage.EXITING and not position.pending_intent_id:
                req = IntentRequest(
                    position_key=position.position_key or "",
                    side="SELL",
                    action="EXIT",
                    raw_target=int(
                        float(position.tokens_held_raw or 0) if position.tokens_held_raw else 0
                    ),
                    slippage_bps=1000,
                    expected_stage=stage,
                    expected_version=position.version,
                    desired_stage=Stage.EXITING,
                )
                await self.book.prepare_intent(req)
                update.stage = Stage.EXITING
                await self.book.cas_position(
                    position.position_key or "", position.stage, position.version, update
                )
                if stop_policy == "INITIAL" or trailing_stop < entry:
                    exit_reason = ExitReason.stop_loss
                elif stop_policy == "BREAKEVEN":
                    exit_reason = ExitReason.breakeven_stop
                elif stop_policy == "MOONBAG":
                    exit_reason = ExitReason.moonbag_stop
                else:
                    exit_reason = ExitReason.trailing_stop

                return RiskTickResult(
                    evaluated=True,
                    transient=False,
                    action_taken="stop",
                    reason=exit_reason,
                )

        # check TP2 [[R-TP2]]
        if not position.tp2_completed and gain_pct >= self.config.tp2_trigger_pct:
            if (
                position.stage not in (Stage.TP2_HIT, Stage.EXITING)
                and not position.pending_intent_id
            ):
                raw_target = int(
                    float(position.initial_tokens_raw or 0) * self.config.tp2_sell_fraction
                )
                current_raw = int(
                    float(position.tokens_held_raw or 0) if position.tokens_held_raw else 0
                )
                raw_target = min(raw_target, current_raw)

                req = IntentRequest(
                    position_key=position.position_key or "",
                    side="SELL",
                    action="PARTIAL_TP",
                    raw_target=raw_target,
                    slippage_bps=1000,
                    expected_stage=stage,
                    expected_version=position.version,
                    desired_stage=Stage.EXITING,
                )
                await self.book.prepare_intent(req)
                update.stage = Stage.EXITING
                await self.book.cas_position(
                    position.position_key or "", position.stage, position.version, update
                )
                return RiskTickResult(
                    evaluated=True,
                    transient=False,
                    action_taken="tp2",
                    reason=ExitReason.manual_exit,
                )  # or tp2 reason if it existed

        # check liquidity [[R-LIQUIDITY]]
        liq = mark.liquidity_usd
        if liq is not None and position.entry_liquidity_usd > 0:
            drop_pct = (
                (position.entry_liquidity_usd - float(liq)) / position.entry_liquidity_usd
            ) * 100.0
            if drop_pct >= self.config.liquidity_collapse_pct:
                if position.stage != Stage.EXITING and not position.pending_intent_id:
                    req = IntentRequest(
                        position_key=position.position_key or "",
                        side="SELL",
                        action="EXIT",
                        raw_target=int(
                            float(position.tokens_held_raw or 0) if position.tokens_held_raw else 0
                        ),
                        slippage_bps=1000,
                        expected_stage=stage,
                        expected_version=position.version,
                        desired_stage=Stage.EXITING,
                    )
                    await self.book.prepare_intent(req)
                    update.stage = Stage.EXITING
                    await self.book.cas_position(
                        position.position_key or "", position.stage, position.version, update
                    )
                    return RiskTickResult(
                        evaluated=True,
                        transient=False,
                        action_taken="liquidity_collapse",
                        reason=ExitReason.liquidity_collapse,
                    )

        if peak > position.peak_price:
            changed = True
            update.peak_price = peak
        if trailing_stop > position.trailing_stop_price:
            changed = True
            update.trailing_stop_price = trailing_stop
        if stage != position.stage:
            changed = True
            update.stage = stage
        if stop_policy != position.stop_policy:
            changed = True
            update.stop_policy = stop_policy

        if changed:
            await self.book.cas_position(
                position.position_key or "", position.stage, position.version, update
            )

        return RiskTickResult(evaluated=True, transient=False)
