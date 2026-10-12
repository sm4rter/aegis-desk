"""Composition root that wires real providers into the market pipeline."""

from typing import Any

from brain.judge import Judge
from config import AppConfig
from execution.evm import EvmAdapter, build_evm_provider
from execution.paper_market import DexScreenerPaperPriceFeed, PaperRouteProvider
from ingestion.clients import DexScreenerClient, GeckoTerminalClient
from ingestion.discovery import MarketDiscovery
from models.contracts import Network
from pipeline import Pipeline
from security.checker import DefaultSecurityChecker
from security.evm import EvmSecurityChecker
from security.solana import SolanaSecurityChecker
from security.solana_rpc import SolanaJsonRpc
from social.providers import create_social_provider
from utils.clock import Clock


def build_judge(config: AppConfig) -> Judge | None:
    """The judge runs only with credentials; without them no candidate can pass Stage 4."""
    if not config.llm.api_key:
        return None
    return Judge(config.llm)


def build_security_checker(config: AppConfig, http_client: Any) -> DefaultSecurityChecker:
    # No complete holder-distribution source is configured yet. Without one the holder
    # check fails closed, so no token can pass Stage 2b until a provider is added.
    return DefaultSecurityChecker(
        config=config,
        evm_checker=EvmSecurityChecker(http_client, config),
        solana_checker=SolanaSecurityChecker(
            SolanaJsonRpc(
                http_client,
                config.execution.solana.rpc_url,
                commitment=config.execution.solana.commitment,
            ),
            config,
        ),
        holders_checker=None,
    )


def build_market_pipeline(
    config: AppConfig,
    http_client: Any,
    book: Any,
    clock: Clock | None = None,
) -> Pipeline:
    gecko = GeckoTerminalClient(
        http_client,
        base_url=config.ingestion.geckoterminal_base_url,
        user_agent=config.http.user_agent,
    )
    dexscreener = DexScreenerClient(
        http_client,
        base_url=config.ingestion.dexscreener_base_url,
        user_agent=config.http.user_agent,
        batch_size=config.ingestion.dexscreener_batch_size,
    )
    return Pipeline(
        config=config,
        book=book,
        security_checker=build_security_checker(config, http_client),
        judge=build_judge(config),
        discovery_source=MarketDiscovery(config, gecko, dexscreener, clock),
        clock=clock,
    )


def build_evm_adapter(
    config: AppConfig,
    network: Network,
    *,
    private_key: str = "",
    is_private_route_verified: bool = False,
) -> EvmAdapter | None:
    """Build the live EVM adapter only when RPC endpoints are configured."""
    net_cfg = config.execution.evm.networks.get(network.value)
    if net_cfg is None or not net_cfg.rpc_url:
        return None
    provider = build_evm_provider(
        network,
        net_cfg.rpc_url,
        config.http.rate_limits_per_minute,
        private=bool(net_cfg.private_rpc_url),
        private_rpc_url=net_cfg.private_rpc_url,
    )
    private_provider = (
        build_evm_provider(
            network,
            net_cfg.rpc_url,
            config.http.rate_limits_per_minute,
            private=True,
            private_rpc_url=net_cfg.private_rpc_url,
        )
        if net_cfg.private_rpc_url
        else None
    )
    return EvmAdapter(
        network=network,
        config=config.execution.evm,
        provider=provider,
        private_provider=private_provider,
        private_key=private_key or config.execution.evm.wallet_private_key,
        is_private_route_verified=is_private_route_verified,
    )


def build_live_paper_components(
    config: AppConfig,
    http_client: Any,
    clock: Clock | None = None,
) -> dict[str, Any]:
    """Build public-data components needed for a complete paper desk."""
    gecko = GeckoTerminalClient(
        http_client,
        base_url=config.ingestion.geckoterminal_base_url,
        user_agent=config.http.user_agent,
    )
    dexscreener = DexScreenerClient(
        http_client,
        base_url=config.ingestion.dexscreener_base_url,
        user_agent=config.http.user_agent,
        batch_size=config.ingestion.dexscreener_batch_size,
    )
    price_feed = DexScreenerPaperPriceFeed(dexscreener)
    return {
        "discovery_source": MarketDiscovery(config, gecko, dexscreener, clock),
        "security_checker": build_security_checker(config, http_client),
        "social_provider": create_social_provider(config, http_client),
        "price_feed": price_feed,
        "route_provider": PaperRouteProvider(price_feed, config),
    }
