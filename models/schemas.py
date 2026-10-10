import math
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from models.contracts import (
    Network,
    Reason,
    Stage,
    VolumeShape,
)


class NormalizationError(ValueError):
    """Raised when raw market data cannot be normalized into a valid token."""

    def __init__(
        self,
        message: str,
        reason: Reason = Reason.data_unavailable,
        transient: bool = False,
    ) -> None:
        super().__init__(message)
        self.reason = reason
        self.transient = transient


class RawPool(BaseModel):
    model_config = ConfigDict(extra="forbid")

    network: Network
    source: str
    retrieval_ts: int = Field(ge=0)
    raw_payload: dict[str, Any]
    secondary_payload: dict[str, Any] | None = None


class NormalizedToken(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # Identity
    network: Network
    address: str
    ticker: str
    name: str
    pool_address: str
    dex_id: str
    quote_token_address: str
    source: str

    # Time
    created_at_ts: int = Field(ge=0)
    age_minutes: float = Field(ge=0.0)

    # Market
    liquidity_usd: float = Field(ge=0.0)
    market_cap_usd: float = Field(ge=0.0)
    volume_24h_usd: float = Field(ge=0.0)
    volume_5m_usd: float = Field(ge=0.0)
    price_usd: float = Field(gt=0.0)
    price_change_5m: float
    price_change_1h: float
    price_change_24h: float | None = None

    # Flow
    buys_5m: int = Field(ge=0)
    sells_5m: int = Field(ge=0)
    buys_1h: int = Field(ge=0)
    sells_1h: int = Field(ge=0)
    buys_24h: int = Field(ge=0)
    sells_24h: int = Field(ge=0)
    tx_count_24h: int = Field(ge=0)
    buyers_5m: int | None = Field(default=None, ge=0)
    sellers_5m: int | None = Field(default=None, ge=0)
    buyers_1h: int | None = Field(default=None, ge=0)
    sellers_1h: int | None = Field(default=None, ge=0)

    # Derived
    buy_sell_imbalance_5m: float = Field(ge=-1.0, le=1.0)
    buy_sell_imbalance_1h: float = Field(ge=-1.0, le=1.0)
    buy_sell_imbalance_24h: float = Field(ge=-1.0, le=1.0)

    # Security (Optional, None until Stage 2 fills them)
    top_10_holder_percent: float | None = Field(default=None, ge=0.0, le=100.0)
    top_1_holder_percent: float | None = Field(default=None, ge=0.0, le=100.0)
    top_holders_pct: list[float] | None = None
    mint_authority_renounced: bool | None = None
    freeze_authority_renounced: bool | None = None
    is_honeypot: bool | None = None
    token_program: str | None = None

    # Social
    social_handle: str | None = None

    # Source flags [[S0-03]] [[S1-04]]
    source_flags: list[str] = Field(default_factory=list)

    # Field-level source provenance
    source_provenance: dict[str, str] = Field(default_factory=dict)

    @classmethod
    def from_raw(
        cls, raw: RawPool, now: int | None = None, now_ts: int | None = None
    ) -> "NormalizedToken":
        """Stage 1 normalization: parses primary payload and fills gaps from secondary."""
        current_now = now_ts if now_ts is not None else (now if now is not None else 0)
        source = raw.source.lower()
        prov: dict[str, str] = {}

        def _to_float(val: Any) -> float | None:
            if val is None:
                return None
            try:
                f = float(val)
                return f if math.isfinite(f) else None
            except (ValueError, TypeError):
                return None

        def _to_int(val: Any) -> int | None:
            if val is None:
                return None
            try:
                return int(val)
            except (ValueError, TypeError):
                return None

        # Extract from primary
        data = _extract_provider_fields(raw.network, source, raw.raw_payload)
        for k, v in data.items():
            if v is not None:
                prov[k] = source

        # Secondary fallback if present
        if raw.secondary_payload:
            sec_source = "dexscreener" if source == "geckoterminal" else "geckoterminal"
            sec_data = _extract_provider_fields(raw.network, sec_source, raw.secondary_payload)
            for k, v in sec_data.items():
                if data.get(k) is None and v is not None:
                    data[k] = v
                    prov[k] = sec_source

        # Parse creation timestamp
        created_at_ts = data.get("created_at_ts")
        if created_at_ts is None:
            raise NormalizationError("Missing created_at_ts", reason=Reason.data_unavailable)
        if created_at_ts > current_now:
            raise NormalizationError(
                f"Future creation timestamp: {created_at_ts} > {current_now}",
                reason=Reason.data_unavailable,
            )

        age_minutes = (current_now - created_at_ts) / 60.0

        # Validate required numerical fields
        price_usd = _to_float(data.get("price_usd"))
        if price_usd is None or price_usd <= 0.0:
            raise NormalizationError(
                "Missing or nonpositive price_usd", reason=Reason.data_unavailable
            )

        source_flags: list[str] = []
        liquidity_usd = _to_float(data.get("liquidity_usd"))
        if raw.secondary_payload:
            sec_source = "dexscreener" if source == "geckoterminal" else "geckoterminal"
            sec_data = _extract_provider_fields(raw.network, sec_source, raw.secondary_payload)
            sec_liq = _to_float(sec_data.get("liquidity_usd"))
            if (
                liquidity_usd is not None
                and sec_liq is not None
                and liquidity_usd > 0
                and sec_liq > 0
            ):
                ratio = max(liquidity_usd, sec_liq) / min(liquidity_usd, sec_liq)
                if ratio > 3.0:
                    source_flags.append("source_mismatch")
                    liquidity_usd = min(liquidity_usd, sec_liq)

        if liquidity_usd is None or liquidity_usd < 0.0:
            raise NormalizationError(
                "Missing or negative liquidity_usd", reason=Reason.data_unavailable
            )

        market_cap_usd = _to_float(data.get("market_cap_usd"))
        if market_cap_usd is not None and market_cap_usd > 0.0:
            source_flags.append("market_cap")
        else:
            market_cap_usd = _to_float(data.get("fdv_usd"))
            if market_cap_usd is not None and market_cap_usd > 0.0:
                source_flags.append("fdv")

        if market_cap_usd is None or market_cap_usd < 0.0:
            raise NormalizationError(
                "Missing market_cap_usd and fdv_usd", reason=Reason.data_unavailable
            )

        volume_5m_usd = _to_float(data.get("volume_5m_usd"))
        if volume_5m_usd is None or volume_5m_usd < 0.0:
            raise NormalizationError("Missing volume_5m_usd", reason=Reason.data_unavailable)

        volume_24h_usd = _to_float(data.get("volume_24h_usd"))
        if volume_24h_usd is None or volume_24h_usd < 0.0:
            raise NormalizationError("Missing volume_24h_usd", reason=Reason.data_unavailable)

        price_change_5m = _to_float(data.get("price_change_5m"))
        if price_change_5m is None:
            raise NormalizationError("Missing price_change_5m", reason=Reason.data_unavailable)

        price_change_1h = _to_float(data.get("price_change_1h"))
        if price_change_1h is None:
            raise NormalizationError("Missing price_change_1h", reason=Reason.data_unavailable)

        price_change_24h = _to_float(data.get("price_change_24h"))

        # Flow counters
        buys_5m = _to_int(data.get("buys_5m"))
        sells_5m = _to_int(data.get("sells_5m"))
        buys_1h = _to_int(data.get("buys_1h"))
        sells_1h = _to_int(data.get("sells_1h"))
        buys_24h = _to_int(data.get("buys_24h"))
        sells_24h = _to_int(data.get("sells_24h"))

        counts = (buys_5m, sells_5m, buys_1h, sells_1h, buys_24h, sells_24h)
        if any(x is None or x < 0 for x in counts):
            raise NormalizationError(
                "Missing or negative transaction counters", reason=Reason.data_unavailable
            )

        # Assert not None for mypy
        assert buys_5m is not None and sells_5m is not None
        assert buys_1h is not None and sells_1h is not None
        assert buys_24h is not None and sells_24h is not None

        tx_count_24h = buys_24h + sells_24h

        # Imbalances [[M-IMBALANCE]]
        def _calc_imbalance(b: int, s: int) -> float:
            total = b + s
            return (b - s) / total if total > 0 else 0.0

        imb_5m = _calc_imbalance(buys_5m, sells_5m)
        imb_1h = _calc_imbalance(buys_1h, sells_1h)
        imb_24h = _calc_imbalance(buys_24h, sells_24h)

        address = str(data.get("address") or "")
        pool_address = str(data.get("pool_address") or "")
        ticker = str(data.get("ticker") or "")
        name = str(data.get("name") or "")
        dex_id = str(data.get("dex_id") or "")
        quote_token_address = str(data.get("quote_token_address") or "")

        if not address or not pool_address:
            raise NormalizationError(
                "Missing token address or pool address", reason=Reason.data_unavailable
            )

        return cls(
            network=raw.network,
            address=address,
            ticker=ticker,
            name=name,
            pool_address=pool_address,
            dex_id=dex_id,
            quote_token_address=quote_token_address,
            source=source,
            created_at_ts=created_at_ts,
            age_minutes=age_minutes,
            liquidity_usd=liquidity_usd,
            market_cap_usd=market_cap_usd,
            volume_24h_usd=volume_24h_usd,
            volume_5m_usd=volume_5m_usd,
            price_usd=price_usd,
            price_change_5m=price_change_5m,
            price_change_1h=price_change_1h,
            price_change_24h=price_change_24h,
            buys_5m=buys_5m,
            sells_5m=sells_5m,
            buys_1h=buys_1h,
            sells_1h=sells_1h,
            buys_24h=buys_24h,
            sells_24h=sells_24h,
            tx_count_24h=tx_count_24h,
            buyers_5m=_to_int(data.get("buyers_5m")),
            sellers_5m=_to_int(data.get("sellers_5m")),
            buyers_1h=_to_int(data.get("buyers_1h")),
            sellers_1h=_to_int(data.get("sellers_1h")),
            buy_sell_imbalance_5m=imb_5m,
            buy_sell_imbalance_1h=imb_1h,
            buy_sell_imbalance_24h=imb_24h,
            social_handle=data.get("social_handle"),
            source_flags=source_flags,
            source_provenance=prov,
        )


def _extract_provider_fields(
    network: Network, source: str, payload: dict[str, Any]
) -> dict[str, Any]:
    out: dict[str, Any] = {}
    if source == "geckoterminal":
        pool_obj = payload.get("data", payload)
        attrs = pool_obj.get("attributes", {})
        rels = pool_obj.get("relationships", {})

        # Address
        base_tok = rels.get("base_token", {}).get("data", {}).get("id", "")
        if "_" in base_tok:
            base_tok = base_tok.split("_", 1)[1]
        out["address"] = base_tok

        quote_tok = rels.get("quote_token", {}).get("data", {}).get("id", "")
        if "_" in quote_tok:
            quote_tok = quote_tok.split("_", 1)[1]
        out["quote_token_address"] = quote_tok

        out["pool_address"] = attrs.get("address") or pool_obj.get("id", "").split("_", 1)[-1]
        out["name"] = attrs.get("name")
        out["ticker"] = attrs.get("name", "").split("/")[0].strip() if attrs.get("name") else ""
        out["dex_id"] = rels.get("dex", {}).get("data", {}).get("id", "")

        # Pool created at (ISO 8601)
        created_str = attrs.get("pool_created_at")
        if created_str:
            try:
                dt = datetime.fromisoformat(created_str.replace("Z", "+00:00"))
                out["created_at_ts"] = int(dt.timestamp())
            except Exception:
                out["created_at_ts"] = None

        out["price_usd"] = attrs.get("base_token_price_usd")
        out["liquidity_usd"] = attrs.get("reserve_in_usd")
        out["market_cap_usd"] = attrs.get("market_cap_usd")
        out["fdv_usd"] = attrs.get("fdv_usd")

        vols = attrs.get("volume_usd", {})
        if isinstance(vols, dict):
            out["volume_5m_usd"] = vols.get("m5")
            out["volume_24h_usd"] = vols.get("h24")

        pcts = attrs.get("price_change_percentage", {})
        if isinstance(pcts, dict):
            out["price_change_5m"] = pcts.get("m5")
            out["price_change_1h"] = pcts.get("h1")
            out["price_change_24h"] = pcts.get("h24")

        txns = attrs.get("transactions", {})
        if isinstance(txns, dict):
            m5 = txns.get("m5", {})
            h1 = txns.get("h1", {})
            h24 = txns.get("h24", {})
            out["buys_5m"] = m5.get("buys")
            out["sells_5m"] = m5.get("sells")
            out["buyers_5m"] = m5.get("buyers")
            out["sellers_5m"] = m5.get("sellers")

            out["buys_1h"] = h1.get("buys")
            out["sells_1h"] = h1.get("sells")
            out["buyers_1h"] = h1.get("buyers")
            out["sellers_1h"] = h1.get("sellers")

            out["buys_24h"] = h24.get("buys")
            out["sells_24h"] = h24.get("sells")

    elif source == "dexscreener":
        pair = payload.get("pairs", [payload])[0] if "pairs" in payload else payload
        base = pair.get("baseToken", {})
        quote = pair.get("quoteToken", {})

        out["address"] = base.get("address")
        out["ticker"] = base.get("symbol")
        out["name"] = base.get("name")
        out["pool_address"] = pair.get("pairAddress")
        out["quote_token_address"] = quote.get("address")
        out["dex_id"] = pair.get("dexId")

        # pairCreatedAt in milliseconds
        created_ms = pair.get("pairCreatedAt")
        if created_ms is not None:
            out["created_at_ts"] = int(created_ms) // 1000

        out["price_usd"] = pair.get("priceUsd")
        liq = pair.get("liquidity", {})
        out["liquidity_usd"] = liq.get("usd") if isinstance(liq, dict) else None
        out["market_cap_usd"] = pair.get("marketCap")
        out["fdv_usd"] = pair.get("fdv")

        vol = pair.get("volume", {})
        if isinstance(vol, dict):
            out["volume_5m_usd"] = vol.get("m5")
            out["volume_24h_usd"] = vol.get("h24")

        pct = pair.get("priceChange", {})
        if isinstance(pct, dict):
            out["price_change_5m"] = pct.get("m5")
            out["price_change_1h"] = pct.get("h1")
            out["price_change_24h"] = pct.get("h24")

        txns = pair.get("txns", {})
        if isinstance(txns, dict):
            m5 = txns.get("m5", {})
            h1 = txns.get("h1", {})
            h24 = txns.get("h24", {})
            out["buys_5m"] = m5.get("buys")
            out["sells_5m"] = m5.get("sells")
            out["buys_1h"] = h1.get("buys")
            out["sells_1h"] = h1.get("sells")
            out["buys_24h"] = h24.get("buys")
            out["sells_24h"] = h24.get("sells")

        # Socials
        info = pair.get("info", {})
        if isinstance(info, dict):
            for s in info.get("socials", []):
                if s.get("type") in ("twitter", "x"):
                    url = s.get("url", "")
                    from social.handle import validate_and_normalize_handle

                    handle = validate_and_normalize_handle(url)
                    if handle is not None:
                        out["social_handle"] = handle
                        break

    return out


class SocialProfile(BaseModel):
    model_config = ConfigDict(extra="forbid")

    handle: str
    account_age_days: float = Field(ge=0.0)
    followers_count: int = Field(ge=0)
    tweet_count: int = Field(ge=0)
    has_recycled_history: bool
    is_bot_swarm: bool
    effort_score: float = Field(ge=0.0, le=10.0)
    following_count: int | None = Field(default=None, ge=0)
    verified: bool = False
    created_after_pool: bool | None = None
    created_at_ts: int | None = Field(default=None, ge=0)

    @property
    def account_created_ts(self) -> int | None:
        return self.created_at_ts


class JudgeCard(BaseModel):
    """The exact payload sent to the LLM built only from validated numbers per §5."""

    model_config = ConfigDict(extra="forbid")

    ticker: str
    mcap: float = Field(ge=0.0)
    liq: float = Field(ge=0.0)
    vol_5m: float = Field(ge=0.0)
    tx_5m: int = Field(ge=0)
    top_holders: float = Field(ge=0.0, le=100.0)
    social: str = ""


class JudgeVerdict(BaseModel):
    model_config = ConfigDict(extra="forbid")

    token_address: str
    concentration_exit_risk_prob: float = Field(ge=0.0, le=1.0)
    momentum_already_spent_prob: float = Field(ge=0.0, le=1.0)
    volume_shape: VolumeShape | Literal["crowd", "one_buyer", "fading", "wash"]
    volume_shape_prob: float = Field(ge=0.0, le=1.0)
    account_authenticity_score: float = Field(ge=0.0, le=10.0)
    composite_alpha_score: float = Field(ge=0.0, le=10.0)
    pass_verdict: bool
    veto_reason: str | None = None


class Candidate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    token: NormalizedToken | Any
    social: SocialProfile | None = None
    social_verified: bool = False
    verdict: JudgeVerdict
    momentum_score: float = Field(ge=0.0, le=10.0)
    safety_score: float = Field(ge=0.0, le=10.0)
    social_score: float = Field(ge=0.0, le=10.0)
    composite: float = Field(ge=0.0, le=10.0)
    evidence_ts: int = Field(ge=0)


class Position(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: int = Field(1, ge=1, le=1)  # CHECK (id = 1)
    ticker: str
    token_address: str
    network: Network
    opened_at: int = Field(ge=0)
    entry_price: float = Field(gt=0.0)
    peak_price: float = Field(gt=0.0)
    size_usd: float = Field(ge=0.0)
    tokens_held: float = Field(ge=0.0)
    trailing_stop_price: float = Field(ge=0.0)
    stage: Stage | Literal["ENTERING", "RUNNING", "TP1_HIT", "TP2_HIT", "EXITING"] = Stage.RUNNING
    initial_tokens: float = Field(ge=0.0, default=0.0)
    initial_size_usd: float = Field(ge=0.0, default=0.0)
    realized_usd: float = Field(ge=0.0, default=0.0)
    realized_proceeds_usd: float = Field(ge=0.0, default=0.0)
    fees_usd: float = Field(ge=0.0, default=0.0)
    entry_liquidity_usd: float = Field(ge=0.0, default=0.0)
    entry_tx: str | None = None
    is_paper: bool = True

    # Migration / ledger recovery fields (§12.2)
    position_key: str | None = None
    version: int = Field(default=1, ge=1)
    tokens_held_raw: str | None = None
    initial_tokens_raw: str | None = None
    token_decimals: int | None = Field(default=None, ge=0, le=255)
    tp2_completed: bool = False
    tp2_target_raw: str | None = None
    tp2_sold_raw: str | None = None
    pending_intent_id: int | None = None
    stop_policy: str | None = None
    updated_at: int = Field(ge=0, default=0)


class Fill(BaseModel):
    model_config = ConfigDict(extra="forbid")

    side: Literal["BUY", "SELL"] | str
    network: Network
    token_address: str
    tokens: float = Field(ge=0.0)
    tokens_raw: int = Field(ge=0)
    price_usd: float = Field(ge=0.0)
    usd_value: float = Field(ge=0.0)
    fees_usd: float = Field(ge=0.0)
    tx_id: str | None = None
    is_paper: bool = True
    ts: int = Field(ge=0)
    position_key: str | None = None


class Trade(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: int | None = None
    token_address: str
    ticker: str
    network: Network
    opened_at: int = Field(ge=0)
    closed_at: int = Field(ge=0)
    entry_price: float = Field(gt=0.0)
    exit_price: float = Field(ge=0.0)
    size_usd: float = Field(ge=0.0)
    pnl_usd: float
    pnl_percent: float
    exit_reason: str
    fees_usd: float = Field(ge=0.0, default=0.0)
    holding_seconds: int = Field(ge=0, default=0)
    entry_tx: str | None = None
    exit_tx: str | None = None
    is_paper: bool = True
    position_key: str | None = None
    intent_id: int | None = None
