"""Paper-market adapters for live discovery without broker credentials.

These components keep the desk fail-closed while making paper mode complete:
- price marks come from public DEX Screener pair data;
- route quotes are synthetic market-order estimates derived from those marks;
- no wallet, signer, broadcast, or paid routing credential is required.
"""

from __future__ import annotations

import time
from decimal import Decimal
from typing import Any

from ingestion.clients import DexScreenerClient, MarketDataResponseError
from models.contracts import (
    MarketResult,
    Network,
    OperationalReason,
    PriceMark,
    Quote,
    QuoteRequest,
    QuoteResult,
)
from utils.http import PermanentError, TransientError

CHAIN_IDS: dict[str, str] = {
    Network.solana.value: "solana",
    Network.base.value: "base",
    Network.bsc.value: "bsc",
}

# Quote.decimals is used by sizing and fills as the tradable-token decimal scale.
# The existing paper accounting path is calibrated for 9-decimal raw units.
PAPER_TOKEN_DECIMALS = 9

STABLE_QUOTE_SYMBOLS = {"USD", "USDC", "USDT", "DAI", "FDUSD", "PYUSD"}


def _network_value(network: Any) -> str:
    if isinstance(network, Network):
        return network.value
    return str(getattr(network, "value", network)).lower()


def _decimal(value: Any) -> Decimal | None:
    if value is None:
        return None
    try:
        dec = Decimal(str(value))
    except Exception:
        return None
    return dec if dec.is_finite() and dec > Decimal("0") else None


class DexScreenerPaperPriceFeed:
    """Public price feed for paper trading."""

    def __init__(self, client: DexScreenerClient) -> None:
        self.client = client

    async def mark(self, position_or_token: Any) -> MarketResult:
        network = _network_value(getattr(position_or_token, "network", ""))
        address = getattr(position_or_token, "token_address", None) or getattr(
            position_or_token, "address", None
        )
        chain_id = CHAIN_IDS.get(network)
        if not chain_id or not address:
            return MarketResult(reason=OperationalReason.stale_price, transient=True)

        try:
            pairs = await self.client.get_token_pairs(chain_id, [str(address)])
        except (MarketDataResponseError, PermanentError, TransientError, ValueError):
            return MarketResult(reason=OperationalReason.stale_price, transient=True)

        best: dict[str, Any] | None = None
        best_liq = Decimal("-1")
        for pair in pairs:
            if not isinstance(pair, dict):
                continue
            liquidity = _decimal((pair.get("liquidity") or {}).get("usd"))
            price = _decimal(pair.get("priceUsd"))
            if liquidity is None or price is None:
                continue
            if liquidity > best_liq:
                best = pair
                best_liq = liquidity

        if best is None:
            return MarketResult(reason=OperationalReason.stale_price, transient=True)

        price = _decimal(best.get("priceUsd"))
        liquidity = _decimal((best.get("liquidity") or {}).get("usd"))
        quote_token = best.get("quoteToken") or {}
        quote_symbol = str(quote_token.get("symbol") or "").upper()
        native_usd: Decimal | None
        if quote_symbol in STABLE_QUOTE_SYMBOLS:
            native_usd = Decimal("1")
        else:
            native_usd = _decimal(best.get("quoteTokenPriceUsd"))
            if native_usd is None:
                # DexScreener token-pairs omits quoteTokenPriceUsd for native-quoted
                # pools (TOKEN/SOL, TOKEN/WETH, TOKEN/BNB). Derive the quote asset's
                # USD price from the pair itself: priceUsd / priceNative.
                price_native = _decimal(best.get("priceNative"))
                if price is not None and price_native is not None and price_native > 0:
                    native_usd = price / price_native
        if price is None or liquidity is None or native_usd is None:
            return MarketResult(reason=OperationalReason.stale_price, transient=True)

        now = int(time.time())
        return MarketResult(
            mark=PriceMark(
                price=price,
                liquidity_usd=liquidity,
                native_usd=native_usd,
                source_ts=now,
                fetched_ts=now,
                source="dexscreener-paper",
                executable_sell_estimate=liquidity / Decimal("10"),
            )
        )


class PaperRouteProvider:
    """Synthetic route provider for paper execution."""

    def __init__(self, price_feed: DexScreenerPaperPriceFeed, config: Any) -> None:
        self.price_feed = price_feed
        self.config = config

    async def quote(self, request: QuoteRequest) -> QuoteResult:
        mark_res = await self.price_feed.mark(
            type(
                "QuoteTarget",
                (),
                {"network": request.network, "token_address": request.token_address},
            )()
        )
        mark = mark_res.mark
        if mark is None or mark.price is None or mark.native_usd is None:
            return QuoteResult(reason=OperationalReason.route_unavailable, transient=True)

        scale = Decimal(10**PAPER_TOKEN_DECIMALS)
        price = mark.price
        native_usd = mark.native_usd
        amount_raw = Decimal(int(request.amount_raw))
        simulated_slippage = Decimal(str(self.config.paper.simulated_slippage_pct)) / Decimal("100")
        network_fee_native = Decimal("0.000005")

        if request.side == "BUY":
            output_raw = int(amount_raw)
            execution_price = price * (Decimal("1") + simulated_slippage)
            usd = Decimal(output_raw) / scale * execution_price
            input_raw = int(usd / native_usd * scale)
        else:
            input_raw = int(amount_raw)
            execution_price = price * (Decimal("1") - simulated_slippage)
            usd = Decimal(input_raw) / scale * execution_price
            output_raw = int(usd / native_usd * scale)

        min_output_raw = int(
            Decimal(output_raw)
            * (Decimal("10000") - Decimal(int(request.slippage_bps)))
            / Decimal("10000")
        )
        now = int(time.time())
        return QuoteResult(
            quote=Quote(
                network=request.network,
                address=request.token_address,
                side=request.side,
                input_raw=max(0, input_raw),
                output_raw=max(0, output_raw),
                decimals=PAPER_TOKEN_DECIMALS,
                min_output_raw=max(0, min_output_raw),
                price_impact_pct=0.25,
                source_price=price,
                reference_price=price,
                network_fee_native=network_fee_native,
                embedded_fee_pct=0.0,
                slippage_bps=request.slippage_bps,
                source_ts=now,
                expiry_ts=now + int(self.config.execution.quote_max_age_seconds),
                route_identity="paper-dexscreener-synthetic",
            )
        )
