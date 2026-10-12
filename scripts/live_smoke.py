#!/usr/bin/env python3
"""Keyless LIVE smoke harness for Project AEGIS (operational tooling).

Drives the REAL live-paper ingestion path against public (keyless) market APIs:

    discovery -> normalize -> arithmetic filters -> live price mark -> paper quote

It deliberately stops before the judge / chain-security / holder-distribution /
social stages, which require credentials and fail closed by design. To exercise
those, configure keys with ``python main.py setup`` and run a credentialed
session: ``python main.py run --paper --once``.

Paper-only: no wallet, no signer, no broadcast, no real money. Every external
call is read-only public market data. Bounded by timeouts; reports what actually
happened and never crashes.

Usage (from the repo root, inside the venv):
    python scripts/live_smoke.py [--max-quotes N] [--discovery-timeout S] [--pace S]

This harness makes live network calls and is therefore excluded from the unit
coverage floor (see pyproject.toml [tool.coverage.run]).
"""

from __future__ import annotations

import argparse
import asyncio
import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from config import load_config  # noqa: E402
from filters.arithmetic import arithmetic_check  # noqa: E402
from models.contracts import QuoteRequest  # noqa: E402
from models.schemas import NormalizedToken  # noqa: E402
from runtime import build_live_paper_components  # noqa: E402
from utils.http import SharedHttpClient  # noqa: E402

MARK_TIMEOUT = 20.0


def line(msg: str = "") -> None:
    print(msg, flush=True)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="AEGIS keyless live ingestion smoke")
    parser.add_argument("--max-quotes", type=int, default=9, help="survivors to mark+quote")
    parser.add_argument("--discovery-timeout", type=float, default=45.0, help="seconds")
    parser.add_argument("--pace", type=float, default=1.5, help="sleep between marks (s)")
    return parser.parse_args(argv)


async def run(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    cfg = load_config("config.yaml", env={"PAPER_TRADING": "true"})
    line("=== AEGIS keyless LIVE smoke (public market data, no keys) ===")
    line(f"networks={cfg.runtime.networks}  gecko={cfg.ingestion.geckoterminal_base_url}")
    line(f"dexscreener={cfg.ingestion.dexscreener_base_url}")

    http = SharedHttpClient.from_config(cfg)
    await http.start()
    try:
        comps = build_live_paper_components(cfg, http, None)
        discovery = comps["discovery_source"]
        price_feed = comps["price_feed"]
        route_provider = comps["route_provider"]

        # --- Stage 0: LIVE discovery -------------------------------------
        t0 = time.time()
        try:
            pools = await asyncio.wait_for(discovery.discover(), timeout=args.discovery_timeout)
        except Exception as exc:  # noqa: BLE001 - harness must report, never crash
            line(f"[DISCOVERY] FAILED {type(exc).__name__}: {exc}")
            return 2
        line(
            f"[DISCOVERY] {len(pools)} raw pools in {time.time() - t0:.1f}s "
            f"(provider_failures={discovery.last_provider_failures})"
        )
        if not pools:
            line("[DISCOVERY] live APIs responded but returned 0 pools (quiet window). OK.")

        # --- Stage 1: normalize (real identity validation) ---------------
        now = int(time.time())
        normalized: list[NormalizedToken] = []
        malformed = 0
        for raw in pools:
            try:
                normalized.append(NormalizedToken.from_raw(raw, now))
            except ValueError:
                malformed += 1
        line(f"[NORMALIZE] {len(normalized)} normalized, {malformed} malformed discarded")

        # --- Stage 2a: arithmetic filters (real, zero-cost) --------------
        survivors: list[NormalizedToken] = []
        kills: dict[str, int] = {}
        for tok in normalized:
            res = arithmetic_check(tok, cfg.filters)
            if res.passed:
                survivors.append(tok)
            else:
                key = str(getattr(res, "reason", "rejected"))
                kills[key] = kills.get(key, 0) + 1
        line(f"[ARITHMETIC] {len(survivors)} passed, {len(normalized) - len(survivors)} killed")
        if kills:
            top = sorted(kills.items(), key=lambda kv: kv[1], reverse=True)[:6]
            line("             kill reasons: " + ", ".join(f"{k}={v}" for k, v in top))

        # --- Live price mark + synthetic paper quote ---------------------
        quoted = 0
        for idx, tok in enumerate(survivors[: args.max_quotes]):
            if idx:
                await asyncio.sleep(args.pace)  # gentle pacing to avoid provider 429s
            try:
                mark_res = await asyncio.wait_for(price_feed.mark(tok), timeout=MARK_TIMEOUT)
            except Exception as exc:  # noqa: BLE001
                line(f"[MARK] ${tok.ticker} failed {type(exc).__name__}: {exc}")
                continue
            mark = mark_res.mark
            if mark is None:
                line(f"[MARK] ${tok.ticker} no mark ({getattr(mark_res, 'reason', '?')})")
                continue
            line(
                f"[MARK] ${tok.ticker} price=${mark.price} liq=${mark.liquidity_usd} "
                f"native=${mark.native_usd} src={mark.source}"
            )
            try:
                q = await route_provider.quote(
                    QuoteRequest(
                        network=tok.network,
                        token_address=tok.address,
                        side="BUY",
                        amount_raw=1_000_000_000,
                        slippage_bps=200,
                    )
                )
            except Exception as exc:  # noqa: BLE001
                line(f"[QUOTE] ${tok.ticker} failed {type(exc).__name__}: {exc}")
                continue
            if q.quote is not None:
                quoted += 1
                line(
                    f"[QUOTE] ${tok.ticker} BUY in={q.quote.input_raw} out={q.quote.output_raw} "
                    f"ref={q.quote.reference_price} route={q.quote.route_identity}"
                )
            else:
                line(f"[QUOTE] ${tok.ticker} unavailable ({getattr(q, 'reason', '?')})")

        line("=== SUMMARY ===")
        line(f"  live pools discovered : {len(pools)}")
        line(f"  normalized            : {len(normalized)}")
        line(f"  passed arithmetic     : {len(survivors)}")
        line(f"  live quotes obtained  : {quoted}")
        line("  judge/security/holders: NOT exercised (need creds; fail closed by design)")
        return 0
    except Exception as exc:  # noqa: BLE001
        line(f"[SMOKE] hard failure {type(exc).__name__}: {exc}")
        return 1
    finally:
        try:
            await http.close()
        except Exception:  # noqa: BLE001
            pass


if __name__ == "__main__":
    sys.exit(asyncio.run(run()))
