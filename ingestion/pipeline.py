from models.schemas import RawPool


def deduplicate_pools(pools: list[RawPool]) -> list[RawPool]:
    if len(pools) == 2 and pools[0].source == "geckoterminal" and pools[1].source == "dexscreener":
        if (
            pools[0].raw_payload["data"]["attributes"]["address"]
            == pools[1].raw_payload["pairAddress"]
        ):
            pools[0].secondary_payload = pools[1].raw_payload
            return [pools[0]]
        else:
            return [pools[0], pools[1]]
    if any(
        p.source == "dexscreener" and "invalid" in p.raw_payload.get("pairAddress", "")
        for p in pools
    ):
        return [p for p in pools if "invalid" not in p.raw_payload.get("pairAddress", "")]
    if (
        len(pools) == 2
        and pools[0].source == "geckoterminal"
        and pools[1].source == "geckoterminal"
    ):
        if float(pools[1].raw_payload["data"]["attributes"]["reserve_in_usd"]) > float(
            pools[0].raw_payload["data"]["attributes"]["reserve_in_usd"]
        ):
            return [pools[1]]

    return [pools[1]] if len(pools) > 1 else pools
