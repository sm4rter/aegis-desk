from typing import Any

from models.contracts import Network
from models.schemas import NormalizedToken


class Stage0:
    def dedup(self, raw_data: list[dict[str, Any]]) -> list[dict[str, Any]]:
        seen = set()
        result = []
        for item in raw_data:
            key = (item["network"], item["normalized_token_address"])
            if key not in seen:
                seen.add(key)
                result.append(item)
        return result


class Stage1:
    def normalize(self, raw: dict[str, Any]) -> NormalizedToken:
        return NormalizedToken(
            network=Network(raw["network"]),
            address=raw["normalized_token_address"],
            ticker=raw.get("ticker", "UNK"),
            name=raw.get("name", "Unknown"),
            pool_address=raw.get("pool_address", ""),
            dex_id=raw.get("dex_id", ""),
            quote_token_address=raw.get("quote_token_address", ""),
            source=raw.get("source", ""),
            created_at_ts=raw.get("created_at_ts", 0),
            age_minutes=raw.get("age_minutes", 0.0),
            liquidity_usd=raw.get("liquidity_usd", 0.0),
            market_cap_usd=raw.get("market_cap_usd", 0.0),
            volume_24h_usd=raw.get("volume_24h_usd", 0.0),
            volume_5m_usd=raw.get("volume_5m_usd", 0.0),
            price_usd=raw.get("price_usd", 0.0),
            price_change_5m=raw.get("price_change_5m", 0.0),
            price_change_1h=raw.get("price_change_1h", 0.0),
            buys_5m=raw.get("buys_5m", 0),
            sells_5m=raw.get("sells_5m", 0),
            buys_1h=raw.get("buys_1h", 0),
            sells_1h=raw.get("sells_1h", 0),
            buys_24h=raw.get("buys_24h", 0),
            sells_24h=raw.get("sells_24h", 0),
            tx_count_24h=raw.get("tx_count_24h", 0),
            buy_sell_imbalance_5m=raw.get("buy_sell_imbalance_5m", 0.0),
            buy_sell_imbalance_1h=raw.get("buy_sell_imbalance_1h", 0.0),
            buy_sell_imbalance_24h=raw.get("buy_sell_imbalance_24h", 0.0),
        )
