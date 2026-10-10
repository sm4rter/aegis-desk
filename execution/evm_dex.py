"""EVM UniswapV2-compatible router and execution adapter per brief §9 [S6-05, ERR-03]."""

from execution.evm import (
    ROUTER_ABI,
    EvmAdapter,
    EvmRouteProvider,
)

__all__ = [
    "EvmAdapter",
    "EvmRouteProvider",
    "ROUTER_ABI",
]


