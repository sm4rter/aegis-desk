"""Jupiter Swap API adapter for Solana route quotation and execution.
Isolates Jupiter Swap API v1 (/swap/v1) behind a single adapter class [ERR-01, S6-03].
"""

import logging
import os
from decimal import Decimal

from models.contracts import Network, OperationalReason, Quote, QuoteRequest, QuoteResult
from utils.http import HttpClient

logger = logging.getLogger(__name__)

DEFAULT_JUPITER_API_URL = "https://api.jup.ag/swap/v1"
WSOL_MINT = "So11111111111111111111111111111111111111112"


class JupiterAdapter:
    """Jupiter Swap API v1 client adapter.
    Base URL defaults to api.jup.ag/swap/v1 per brief §9 [ERR-01].
    """

    def __init__(
        self,
        base_url: str = DEFAULT_JUPITER_API_URL,
        api_key: str | None = None,
        http_client: HttpClient | None = None,
        max_price_impact_pct: float = 3.0,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        # If full quote endpoint was passed in env, strip it for clean base url
        if self.base_url.endswith("/quote"):
            self.base_url = self.base_url[:-6]
        self.api_key = api_key or os.getenv("JUPITER_API_KEY", "")
        self.http_client = http_client or HttpClient()
        self.max_price_impact_pct = max_price_impact_pct

    @property
    def quote_url(self) -> str:
        return f"{self.base_url}/quote"

    @property
    def swap_url(self) -> str:
        return f"{self.base_url}/swap"

    def _get_headers(self) -> dict[str, str]:
        headers = {"Accept": "application/json"}
        if self.api_key:
            headers["x-api-key"] = self.api_key
        return headers

    async def get_quote(
        self,
        request: QuoteRequest,
        native_usd: Decimal,
        token_decimals: int = 9,
    ) -> QuoteResult:
        """Fetch swap quote from Jupiter Swap API v1."""
        if request.side.upper() == "BUY":
            input_mint = WSOL_MINT
            output_mint = request.token_address
        else:
            input_mint = request.token_address
            output_mint = WSOL_MINT

        effective_slippage = (
            min(request.slippage_bps, 200)
            if request.side.upper() == "BUY"
            else request.slippage_bps
        )
        params = {
            "inputMint": input_mint,
            "outputMint": output_mint,
            "amount": str(request.amount_raw),
            "slippageBps": str(effective_slippage),
            "swapMode": "ExactIn",
        }

        try:
            data = await self.http_client.request_json(
                provider="jupiter",
                method="GET",
                url=self.quote_url,
                params=params,
                headers=self._get_headers(),
            )
        except Exception as e:
            logger.warning(f"Jupiter quote failed via {self.quote_url}: {e}")
            return QuoteResult(
                quote=None,
                reason=OperationalReason.route_unavailable,
                transient=True,
            )

        route_plan = data.get("routePlan", [])
        if not route_plan:
            return QuoteResult(
                quote=None,
                reason=OperationalReason.route_unavailable,
                transient=True,
            )

        price_impact_pct = float(data.get("priceImpactPct", 0.0))
        if round(price_impact_pct, 4) > round(self.max_price_impact_pct, 4):
            return QuoteResult(
                quote=None,
                reason=OperationalReason.preflight_failed,
                transient=True,
            )

        labels = [
            step.get("swapInfo", {}).get("label", "Unknown")
            for step in route_plan
            if isinstance(step, dict)
        ]
        route_identity = "_".join(labels) if labels else "jupiter_v1_direct"

        import time

        now = int(time.time())
        quote = Quote(
            network=Network.solana,
            address=request.token_address,
            side=request.side.upper(),
            input_raw=int(data.get("inAmount", request.amount_raw)),
            output_raw=int(data.get("outAmount", 0)),
            decimals=token_decimals,
            min_output_raw=int(data.get("otherAmountThreshold", 0)),
            price_impact_pct=price_impact_pct,
            source_price=native_usd,
            reference_price=native_usd,
            network_fee_native=Decimal("0.00005"),
            embedded_fee_pct=0.0,
            slippage_bps=int(data.get("slippageBps", request.slippage_bps)),
            source_ts=now,
            expiry_ts=now + 15,
            route_identity=route_identity,
        )

        return QuoteResult(quote=quote, reason=None, transient=False)
