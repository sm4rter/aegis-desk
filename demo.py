"""AEGIS demo mode — narrated, decision-by-decision walkthrough of the desk.

Runs the REAL production code paths (Pipeline.scan_once, arithmetic filters,
Picker, Sizer, PreflightChecker, Book, PaperExecutor, DefaultRiskEngine)
against deterministic fakes for every EXTERNAL dependency (market discovery,
chain-RPC security, social API, LLM judge, price feed).

Zero API keys. Zero network calls. Zero writes to desk.db (uses a throwaway
temp database). Every decision printed below is computed by the same code
that runs in live paper trading — see docs/WALKTHROUGH.md for the map.

Usage:
    python main.py demo
"""

from __future__ import annotations

import asyncio
import os
import sys
import tempfile
from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any, Sequence, cast

from brain.judge import Judge
from config import AppConfig, load_config
from database.book import Book
from database.db import Database
from execution.breakers import DefaultBreaker
from execution.paper import PaperBroker
from execution.risk import DefaultRiskEngine
from filters.arithmetic import arithmetic_check
from models.contracts import (
    CheckResult,
    ExecutionRequest,
    ExecutionStatus,
    JudgeResult,
    JudgeVerdict,
    MarketResult,
    Network,
    PriceMark,
    Quote,
    QuoteRequest,
    QuoteResult,
    Reason,
    SecurityResult,
    SocialProfile,
    SocialResult,
    Stage,
    VolumeShape,
)
from models.schemas import NormalizedToken, RawPool
from pipeline import Pipeline
from utils.clock import FakeClock

DEMO_NOW = 1_791_414_000
SOL_USD = Decimal("148.50")
QUOTE_SOL = "So11111111111111111111111111111111111111112"

# Token addresses (valid base58-shaped, distinct)
T_THIN = "ACEuAjAkVfsXEBmYXp7enJRXcVpRRxALJAUFJnA9FPmR"  # dies: liquidity
T_DUST = "CXKwWYAAFRcFnHK9WhNqqDkmFLwuifyd1pmnV4AfusYL"  # dies: age
T_TRAP = "A7RhZj9XAzAmL7xJiWBjCj4iGbe3aCRrBeerxCgZd9yD"  # dies: honeypot signature
T_MAL = "4K9BAe6MxvxquJLzZckqhVZPotFArGNaLxSKcYLt12nB"  # dies: chain security
T_HYPE = "D28QnHWCgAT3KEuN3g4Zdu1amowzsY6GSz16gpc2wFbM"  # dies: LLM judge veto
T_GEM = "BFKdidA9UdwrPN4aimCbrzEuRomAqj6Wfsm1j7potgrX"  # WINNER

P_THIN = "4EhS4sRVVZxMeWG2FqsVWiiahLednfHcPVvtUVxz3wkr"
P_DUST = "3JqcNLr5vVhEZSWcUnoecbHwiuTQCWbo71i1RqqkxtbL"
P_TRAP = "HrVqM8SEF7cC8bX3SAeDEd1Q4EBuwbkvbzmePxp6eBMh"
P_MAL = "DvYaMvXNDzrVC8EyGm5ejk4HXjP3QioiMHPAkXnbCyXb"
P_HYPE = "7ekhyL1CfTRK5h1WYKLXHB1gTxm5xcyVuiw9UB3wDjJG"
P_GEM = "CUJ87zAhDb7FdWAAH1NktD5cfbwZLPNUiMzKP1f3pdqq"

GEM_ENTRY_PRICE = Decimal("0.00425")


# ---------------------------------------------------------------- narration


def _c(code: str, text: str) -> str:
    if not sys.stdout.isatty() or os.environ.get("NO_COLOR"):
        return text
    return f"\033[{code}m{text}\033[0m"


def banner(text: str) -> None:
    line = "═" * 78
    print(_c("1;36", f"\n╔{line}╗"))
    for t in text.splitlines():
        print(_c("1;36", "║ ") + _c("1", t.ljust(76)) + _c("1;36", "║"))
    print(_c("1;36", f"╚{line}╝"))


def stage(title: str, ref: str) -> None:
    print()
    print(
        _c("1;33", f"── {title} ") + _c("2", f"{'─' * max(2, 62 - len(title))} ") + _c("2;90", ref)
    )


def decision(mark: str, text: str, ref: str = "") -> None:
    color = {"KILL": "1;31", "PASS": "1;32", "ACT": "1;35", "INFO": "1;34"}[mark]
    tag = _c(color, f"[{mark}]".ljust(6))
    suffix = _c("2;90", f"   ← {ref}") if ref else ""
    print(f"  {tag} {text}{suffix}")


def note(text: str) -> None:
    print(_c("2", f"       {text}"))


# ------------------------------------------------------------ demo fixtures


def _pool(
    token: str,
    pool: str,
    ticker: str,
    *,
    created_offset_s: int = 5_400,
    price: str = "1.00",
    liquidity: str = "50000",
    mcap: str = "1500000",
    vol_m5: str = "9000",
    vol_h24: str = "300000",
    tx_m5: tuple[int, int] = (30, 12),
    tx_h1: tuple[int, int] = (95, 40),
    tx_h24: tuple[int, int] = (540, 260),
) -> RawPool:
    created = datetime.fromtimestamp(DEMO_NOW - created_offset_s, tz=timezone.utc)
    payload = {
        "data": {
            "id": f"solana_{pool}",
            "type": "pool",
            "attributes": {
                "address": pool,
                "name": f"{ticker} / SOL",
                "pool_created_at": created.isoformat().replace("+00:00", "Z"),
                "base_token_price_usd": price,
                "quote_token_price_usd": str(SOL_USD),
                "reserve_in_usd": liquidity,
                "market_cap_usd": mcap,
                "fdv_usd": mcap,
                "volume_usd": {"m5": vol_m5, "h1": str(int(float(vol_m5) * 6)), "h24": vol_h24},
                "price_change_percentage": {"m5": "8.0", "h1": "22.0", "h24": "65.0"},
                "transactions": {
                    "m5": {"buys": tx_m5[0], "sells": tx_m5[1]},
                    "h1": {"buys": tx_h1[0], "sells": tx_h1[1]},
                    "h24": {"buys": tx_h24[0], "sells": tx_h24[1]},
                },
            },
            "relationships": {
                "base_token": {"data": {"id": f"solana_{token}"}},
                "quote_token": {"data": {"id": f"solana_{QUOTE_SOL}"}},
                "dex": {"data": {"id": "raydium"}},
            },
        }
    }
    return RawPool(
        network=Network.solana,
        source="geckoterminal",
        retrieval_ts=DEMO_NOW,
        raw_payload=payload,
    )


def demo_pools() -> list[RawPool]:
    pools = [
        # $THIN — liquidity far below the $12k floor
        _pool(T_THIN, P_THIN, "THIN", liquidity="4200", vol_m5="800", vol_h24="31000"),
        # $DUST — created 6 days ago (max age is 3 days = 4320 min)
        _pool(T_DUST, P_DUST, "DUST", created_offset_s=6 * 86_400),
        # $TRAP — 95 buys in 1h, ZERO sells: classic honeypot signature
        _pool(T_TRAP, P_TRAP, "TRAP", liquidity="38000", vol_h24="250000", tx_h1=(95, 0)),
        # $MAL — clean market numbers, dirty chain (freeze authority, 92% top-10)
        _pool(T_MAL, P_MAL, "MAL", liquidity="55000", vol_h24="410000"),
        # $HYPE — passes chain security, but the judge sees through the story
        _pool(T_HYPE, P_HYPE, "HYPE", liquidity="61000", vol_h24="520000"),
        # $GEM — the prime setup
        _pool(
            T_GEM,
            P_GEM,
            "GEM",
            created_offset_s=5_400,
            price=str(GEM_ENTRY_PRICE),
            liquidity="48000",
            mcap="4250000",
            vol_m5="18500",
            vol_h24="345000",
            tx_m5=(32, 14),
            tx_h1=(180, 75),
            tx_h24=(520, 210),
        ),
        # Malformed identity — discarded at normalization, never repaired
        RawPool(
            network=Network.solana,
            source="geckoterminal",
            retrieval_ts=DEMO_NOW,
            raw_payload={
                "data": {
                    "id": "solana_badpool",
                    "type": "pool",
                    "attributes": {"address": "bad"},
                    "relationships": {
                        "base_token": {"data": {"id": "moonshot_NotAValidNetworkToken"}},
                    },
                }
            },
        ),
    ]
    return pools


class DemoSecurityChecker:
    """Deterministic stand-in for the Stage-2b chain-security probe."""

    def __init__(self, trace: bool = True) -> None:
        self.trace = trace

    async def check(self, token: NormalizedToken, **_: Any) -> SecurityResult:
        if token.address == T_MAL:
            if self.trace:
                decision(
                    "KILL",
                    f"${token.ticker:<5} freeze authority ACTIVE, top-10 hold 92% → fatal flag",
                    "security/checker.py · Reason.authority_not_renounced",
                )
            return SecurityResult(
                check=CheckResult(
                    passed=False,
                    reason=Reason.authority_not_renounced,
                    metrics={"freeze_authority": True, "top10_pct": 92.0},
                ),
                token=token,
            )
        if self.trace:
            decision(
                "PASS",
                f"${token.ticker:<5} mint renounced, no freeze authority, LP locked, top-10 = 21%",
                "security/checker.py",
            )
        return SecurityResult(check=CheckResult(passed=True), token=token)


class DemoSocialProvider:
    """Deterministic stand-in for the Stage-3 social investigation."""

    async def inspect(self, token: NormalizedToken) -> SocialResult:
        profile = SocialProfile(
            handle=f"@{token.ticker.lower()}_sol",
            account_age_days=210.0,
            followers_count=14_200,
            tweet_count=3_100,
            has_recycled_history=False,
            is_bot_swarm=False,
            effort_score=8.0 if token.address == T_GEM else 5.5,
        )
        return SocialResult(check=CheckResult(passed=True), profile=profile, verified=True)


class DemoJudge:
    """Deterministic stand-in for the Stage-4 structured LLM judge."""

    def __init__(self, trace: bool = True) -> None:
        self.trace = trace

    async def evaluate(
        self, token: NormalizedToken, social: SocialResult | SocialProfile | None = None
    ) -> JudgeResult:
        if token.address == T_HYPE:
            verdict = JudgeVerdict(
                token_address=token.address,
                concentration_exit_risk_prob=0.71,
                momentum_already_spent_prob=0.66,
                volume_shape=VolumeShape.one_buyer,
                volume_shape_prob=0.74,
                account_authenticity_score=3.2,
                composite_alpha_score=3.0,
                pass_verdict=False,
                veto_reason="volume driven by 2 wallets; momentum already spent",
            )
            if self.trace:
                decision(
                    "KILL",
                    f"${token.ticker:<5} judge VETO — authenticity 3.2/10, "
                    "one_buyer volume shape (p=0.74), exit-risk 0.71",
                    "brain/judge.py · Reason.llm_reject",
                )
            return JudgeResult(
                check=CheckResult(passed=False, reason=Reason.llm_reject), verdict=verdict
            )
        verdict = JudgeVerdict(
            token_address=token.address,
            concentration_exit_risk_prob=0.08,
            momentum_already_spent_prob=0.15,
            volume_shape=VolumeShape.crowd,
            volume_shape_prob=0.86,
            account_authenticity_score=9.1,
            composite_alpha_score=8.9,
            pass_verdict=True,
        )
        if self.trace:
            decision(
                "PASS",
                f"${token.ticker:<5} judge PASS — authenticity 9.1/10, crowd volume "
                "shape (p=0.86), exit-risk 0.08",
                "brain/judge.py",
            )
        return JudgeResult(check=CheckResult(passed=True), verdict=verdict)


class ScriptedPriceFeed:
    """Returns scripted marks for the demo token; drives entry pricing AND exit ladder."""

    def __init__(self, clock: FakeClock, script: Sequence[Decimal] | None = None) -> None:
        self.clock = clock
        self.script = list(script) if script else []
        self.current = GEM_ENTRY_PRICE
        self.liquidity = Decimal("48000")

    async def mark(self, position_or_token: Any) -> MarketResult:
        if self.script:
            self.current = self.script.pop(0)
        now = self.clock.now()
        return MarketResult(
            mark=PriceMark(
                price=self.current,
                liquidity_usd=self.liquidity,
                native_usd=SOL_USD,
                source_ts=now,
                fetched_ts=now,
                source="demo-script",
                executable_sell_estimate=self.liquidity / Decimal(10),
            )
        )


class DemoRouteProvider:
    """Simulated Jupiter-style quotes at market ±1% (same model as PaperBroker fills)."""

    def __init__(self, feed: ScriptedPriceFeed, clock: FakeClock) -> None:
        self.feed = feed
        self.clock = clock

    async def quote(self, request: Any) -> QuoteResult:
        price = self.feed.current
        now = self.clock.now()
        decimals = 9
        if request.side == "BUY":
            out_raw = request.amount_raw
            usd = Decimal(out_raw) / Decimal(10**decimals) * price * Decimal("1.01")
            in_raw = int(usd / SOL_USD * Decimal(10**decimals))
        else:
            in_raw = request.amount_raw
            usd = Decimal(in_raw) / Decimal(10**decimals) * price * Decimal("0.99")
            out_raw = int(usd / SOL_USD * Decimal(10**decimals))
        slip = request.slippage_bps
        q = Quote(
            network=request.network,
            address=request.token_address,
            side=request.side,
            input_raw=in_raw if request.side == "BUY" else in_raw,
            output_raw=out_raw,
            decimals=decimals,
            min_output_raw=int(out_raw * (10_000 - slip) // 10_000),
            price_impact_pct=0.15,
            source_price=price,
            reference_price=price,
            network_fee_native=Decimal("0.000005"),
            embedded_fee_pct=0.30,
            slippage_bps=slip,
            source_ts=now,
            expiry_ts=now + 30,
            route_identity="demo-paper-route",
        )
        return QuoteResult(quote=q)


# ------------------------------------------------------------------- report


@dataclass
class DemoReport:
    winner: str | None = None
    winner_ticker: str | None = None
    composite: float | None = None
    entered: bool = False
    notional_usd: str | None = None
    exit_decisions: list[str] = field(default_factory=list)
    kills: dict[str, str] = field(default_factory=dict)
    trade_pnl_usd: float | None = None
    trade_exit_reason: str | None = None


# --------------------------------------------------------------------- demo


async def run_demo(config: AppConfig | None = None, *, trace: bool = True) -> DemoReport:
    report = DemoReport()
    cfg = config or load_config(Path("config.yaml"), env={"PAPER_TRADING": "true"})
    clock = FakeClock(initial_time=DEMO_NOW)

    tmpdir = tempfile.mkdtemp(prefix="aegis_demo_")
    db_path = os.path.join(tmpdir, "demo.db")
    db = Database(db_path, cfg.database.busy_timeout_ms)
    await db.init()
    book = Book(db, cfg.database.bench_minutes)

    try:
        banner(
            "PROJECT AEGIS · DEMO MODE\n"
            "Full decision walkthrough on scripted market data — no keys, no network.\n"
            "Every decision below is made by the REAL pipeline code (see refs)."
        )

        pools = demo_pools()

        # ---------------- Phase 1: narrated scan ----------------
        stage("STAGE 1 · NORMALIZE + IDENTITY VALIDATION", "models/schemas.py: from_raw")
        normalized: list[NormalizedToken] = []
        for raw in pools:
            try:
                tok = NormalizedToken.from_raw(raw, DEMO_NOW)
                normalized.append(tok)
                decision(
                    "INFO",
                    f"${tok.ticker:<5} normalized · age {tok.age_minutes:.0f}m · "
                    f"liq ${tok.liquidity_usd:,.0f} · mcap ${tok.market_cap_usd:,.0f}",
                    "models/schemas.py",
                )
            except ValueError as exc:
                decision(
                    "KILL",
                    f"malformed pool identity discarded (never repaired): {exc}",
                    "pipeline.py: scan_once · Stage 1",
                )
        report.kills["malformed"] = "discarded at normalization"

        stage("STAGE 2a · ZERO-COST ARITHMETIC FILTERS", "filters/arithmetic.py: arithmetic_check")
        survivors: list[NormalizedToken] = []
        for tok in normalized:
            res = arithmetic_check(tok, cfg.filters)
            if res.passed:
                decision(
                    "PASS",
                    f"${tok.ticker:<5} liquidity/age/mcap/volume/tx-count/honeypot-signature OK",
                    "filters/arithmetic.py",
                )
                survivors.append(tok)
            else:
                reason = res.reason.value if res.reason else "unknown"
                metrics = ", ".join(f"{k}={v}" for k, v in list(res.metrics.items())[:3])
                decision("KILL", f"${tok.ticker:<5} {reason} ({metrics})", "filters/arithmetic.py")
                report.kills[tok.ticker] = reason

        # ---------------- Phase 2: full pipeline scan (real code, end to end) --------
        stage(
            "STAGES 2b–5 · SECURITY → SOCIAL → JUDGE → PICK (real Pipeline.scan_once)",
            "pipeline.py: scan_once",
        )
        feed = ScriptedPriceFeed(clock)
        security = DemoSecurityChecker(trace=trace)
        judge = DemoJudge(trace=trace)
        breaker = DefaultBreaker(
            max_loss=cfg.risk.circuit_breaker.consecutive_losses,
            max_drawdown=cfg.risk.circuit_breaker.drawdown_pct,
            book=book,
            config=cfg.risk.circuit_breaker,
        )
        broker = PaperBroker(cfg)
        route_provider = DemoRouteProvider(feed, clock)
        pipeline = Pipeline(
            config=cfg,
            book=book,
            security_checker=security,
            social_provider=DemoSocialProvider(),
            judge=cast(Judge, judge),
            executor=broker,
            route_provider=route_provider,
            price_feed=feed,
            circuit_breaker=breaker,
            clock=clock,
            discovery_source=lambda: pools,
        )

        async def execute_pending_exit() -> str | None:
            pos = await book.get_position()
            if pos is None or not pos.pending_intent_id:
                return None
            intent = await book.get_intent(pos.pending_intent_id)
            if intent is None or intent.state != "CREATED":
                return None
            held_raw = int(float(pos.tokens_held_raw or 0))
            if intent.action == "PARTIAL_TP":
                initial_raw = int(float(pos.initial_tokens_raw or 0))
                sell_raw = min(held_raw, int(initial_raw * cfg.risk.tp2_sell_fraction))
            else:
                sell_raw = held_raw
            if sell_raw <= 0:
                return None
            qres = await route_provider.quote(
                QuoteRequest(
                    network=pos.network,
                    token_address=pos.token_address,
                    side="SELL",
                    amount_raw=sell_raw,
                    slippage_bps=intent.slippage_bps or 1000,
                )
            )
            quote = qres.quote if isinstance(qres, QuoteResult) else qres
            if quote is None:
                return None
            exec_res = await broker.execute(
                ExecutionRequest(
                    intent_id=intent.id,
                    position_key=pos.position_key or "",
                    network=pos.network,
                    token_address=pos.token_address,
                    side="SELL",
                    raw_quantity=sell_raw,
                    approved_quote=quote,
                    is_emergency=intent.action == "EXIT",
                    expected_stage=Stage(str(getattr(pos.stage, "value", pos.stage))),
                    expected_version=pos.version,
                )
            )
            if exec_res.status != ExecutionStatus.CONFIRMED or exec_res.fill is None:
                return None
            await book.apply_confirmed_fill(intent.id, exec_res.fill)
            if exec_res.cost is not None:
                await book.apply_confirmed_cost(intent.id, exec_res.cost)
            if intent.action == "PARTIAL_TP":
                decision(
                    "ACT",
                    f"TP2 fill executed — sold {exec_res.fill.tokens:,.0f} tokens for "
                    f"${exec_res.fill.usd_value:.2f}; moonbag now trails at −"
                    f"{cfg.risk.moonbag_trail_pct}% from peak",
                    "main.py: exit_task → database/book.py: apply_confirmed_fill",
                )
                return "partial_tp_filled"
            trade = await book.close_position(
                exit_reason="risk_exit",
                exit_tx=exec_res.fill.tx_id,
                bankroll_usd=float(cfg.paper.starting_bankroll_usd),
                now=int(clock.now()),
            )
            if trade is not None:
                report.trade_pnl_usd = trade.pnl_usd
                report.trade_exit_reason = trade.exit_reason
                decision(
                    "ACT",
                    f"FINAL EXIT filled and position closed — realized PnL "
                    f"${trade.pnl_usd:+.2f} ({trade.pnl_percent * 100:+.1f}%) · "
                    f"fees ${trade.fees_usd:.2f} · trade written to ledger",
                    "main.py: exit_task → database/book.py: close_position",
                )
                return "final_exit_filled"
            return None

        scan = await pipeline.scan_once()
        note(f"scan summary: {scan.summary}")
        if scan.selected is None:
            decision(
                "INFO", "no candidate survived — desk stands down (fail-closed)", "pipeline.py"
            )
            return report

        winner = scan.selected
        report.winner = winner.token.address
        report.winner_ticker = winner.token.ticker
        report.composite = winner.composite
        decision(
            "ACT",
            f"PICKED ${winner.token.ticker} — composite {winner.composite:.2f} "
            f"(min {cfg.scoring.min_composite}) · momentum {winner.momentum_score:.1f} "
            f"· safety {winner.safety_score:.1f} · social {winner.social_score:.1f}",
            "brain/picker.py: score+pick",
        )

        # ---------------- Phase 3: entry ----------------
        stage(
            "ENTRY · SIZE → QUOTE → PREFLIGHT → RESERVE → INTENT → PAPER FILL", "pipeline.py: enter"
        )
        note(
            f"bankroll ${cfg.paper.starting_bankroll_usd:,.0f} paper · "
            f"size {cfg.risk.position_size_pct_of_bankroll}% capped at "
            f"${cfg.risk.max_position_usd:.0f}"
        )
        exec_res = await pipeline.enter(winner)
        pos = await book.get_position()
        if exec_res.status.value == "CONFIRMED" and pos is not None:
            report.entered = True
            report.notional_usd = f"{pos.size_usd:.2f}"
            stage_val = getattr(pos.stage, "value", pos.stage)
            decision(
                "ACT",
                f"BUY CONFIRMED (paper) — ${pos.size_usd:.2f} notional @ "
                f"{pos.entry_price:.6f} · initial stop {pos.trailing_stop_price:.6f} "
                f"(−{cfg.risk.initial_stop_pct}%) · stage={stage_val} · "
                "single-position lock engaged",
                "pipeline.py: enter → execution/paper.py",
            )
        else:
            decision(
                "KILL",
                f"entry refused: {exec_res.reason} (transient={exec_res.transient})",
                "pipeline.py: enter",
            )
            return report

        # ---------------- Phase 4: exit ladder ----------------
        stage("EXIT LADDER · REAL RISK ENGINE ON A SCRIPTED PRICE WALK", "execution/risk.py: tick")
        risk = DefaultRiskEngine(book=book, price_feed=feed, clock=clock, config=cfg.risk)
        entry = float(GEM_ENTRY_PRICE)
        ladder = [
            (1.05, "hold", "+5% — above initial stop, no ratchet yet"),
            (0.97, "hold", "−3% dip — initial stop (−15%) intact, no panic exit"),
            (
                1.25,
                "ratchet",
                f"+25% ≥ breakeven trigger {cfg.risk.breakeven_trigger_pct}% → "
                f"stop ratchets to entry+{cfg.risk.breakeven_stop_pct}% (risk-free trade)",
            ),
            (
                1.50,
                "ratchet",
                f"+50% ≥ trail trigger {cfg.risk.trail_trigger_pct}% → TRAIL mode: "
                f"stop = peak × (1−{cfg.risk.trail_pct}%)",
            ),
            (
                2.10,
                "tp2",
                f"+110% ≥ TP2 trigger {cfg.risk.tp2_trigger_pct}% → sell "
                f"{int(cfg.risk.tp2_sell_fraction * 100)}% of position, lock profits",
            ),
            (
                2.20,
                "moonbag",
                f"+120% — moonbag trails at −{cfg.risk.moonbag_trail_pct}% from the "
                "new peak; stop only ever moves up",
            ),
            (
                1.70,
                "stop",
                "pullback below the trailing stop → MOONBAG STOP fires, remaining "
                "bag exits, position closed and booked to the trade ledger",
            ),
        ]
        for mult, kind, text in ladder:
            clock.advance(300)
            feed.script = [GEM_ENTRY_PRICE * Decimal(str(mult))]
            tick = await risk.tick()
            pos = await book.get_position()
            price_now = entry * mult
            state = ""
            if pos:
                stage_now = getattr(pos.stage, "value", pos.stage)
                state = f"stage={stage_now} stop={pos.trailing_stop_price:.6f}"
            label = tick.action_taken if tick.action_taken != "none" else "hold"
            report.exit_decisions.append(f"{label}:{mult}")
            mark_icon = {
                "hold": "PASS",
                "ratchet": "ACT",
                "tp2": "ACT",
                "moonbag": "ACT",
                "stop": "ACT",
            }.get(kind, "INFO")
            decision(
                mark_icon,
                f"price ${price_now:.5f} ({(mult - 1) * 100:+.0f}%) → {label.upper()} · {text}",
                "execution/risk.py",
            )
            note(f"action_taken={tick.action_taken} reason={tick.reason} {state}")
            # The desk's exit executor (main.py: exit_task) runs the pending SELL intent.
            await execute_pending_exit()

        if report.trade_pnl_usd is None:
            decision(
                "INFO",
                "exit intents persisted; in the live desk exit_task fills them via "
                "PaperBroker and books the trade",
                "main.py: exit_task · database/book.py",
            )

        # ---------------- summary ----------------
        banner("DECISION LEDGER")
        print("  Rejected:")
        for ticker, why in report.kills.items():
            print(f"    ✗ ${ticker:<8} {why}")
        print(f"  Picked:   ✓ ${report.winner_ticker} (composite {report.composite:.2f})")
        if report.entered:
            print(f"  Entered:  ✓ paper BUY ${report.notional_usd}")
        print("  Exits:    " + " → ".join(d.split(":")[0] for d in report.exit_decisions))
        if report.trade_pnl_usd is not None:
            print(
                f"  Closed:   ✓ realized PnL ${report.trade_pnl_usd:+.2f} "
                f"({report.trade_exit_reason})"
            )
        print()
        print(
            _c(
                "2",
                "  Real code: Pipeline, arithmetic filters, Picker, Sizer, Preflight, Book,"
                " PaperExecutor, DefaultRiskEngine.",
            )
        )
        print(_c("2", "  Scripted:  market data, chain security, social, LLM judge, prices."))
        print()
        print("  Decision map with file:line refs → docs/WALKTHROUGH.md")
        print("  Live keys onboarding          → python main.py setup")
        return report
    finally:
        await db.close()
        for suffix in ("", "-wal", "-shm"):
            p = Path(db_path + suffix)
            if p.exists():
                p.unlink()
        try:
            os.rmdir(tmpdir)
        except OSError:
            pass


def run_demo_sync(config: AppConfig | None = None) -> int:
    asyncio.run(run_demo(config))
    return 0


if __name__ == "__main__":
    sys.exit(run_demo_sync())
