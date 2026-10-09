"""Composition root that wires real providers into the market pipeline."""

from typing import Any

from brain.judge import Judge
from config import AppConfig
from ingestion.clients import DexScreenerClient, GeckoTerminalClient
from ingestion.discovery import MarketDiscovery
from pipeline import Pipeline
from security.checker import DefaultSecurityChecker
from security.evm import EvmSecurityChecker
from security.solana import SolanaSecurityChecker
from security.solana_rpc import SolanaJsonRpc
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
            SolanaJsonRpc(http_client, config.execution.solana.rpc_url), config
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
