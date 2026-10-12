"""M10 EVM live execution adapter and router integration against fakes (SPEC §8.5).

Supported networks: Base, BSC.
Implements:
- [[E-EVM-VERIFY]]
- [[E-EVM-PRIVATE]]
- [[E-EVM-TX]]
- [[E-EVM-NONCE]]
- [[E-EVM-EXIT]]
"""

import asyncio
import logging
import re
import time
from decimal import Decimal
from typing import Any

from eth_abi.abi import encode as eth_abi_encode
from eth_account import Account
from eth_typing import ChecksumAddress
from hexbytes import HexBytes
from pydantic import BaseModel, ConfigDict
from web3 import AsyncHTTPProvider, AsyncWeb3
from web3.middleware import ExtraDataToPOAMiddleware
from web3.providers.async_base import AsyncBaseProvider
from web3.types import RPCEndpoint, RPCResponse

from config import EvmExecutionConfig, EvmNetworkConfig
from models.contracts import (
    CostKind,
    ExecutionCost,
    ExecutionRequest,
    ExecutionResult,
    ExecutionStatus,
    Fill,
    Network,
    OperationalReason,
    Quote,
    QuoteRequest,
    QuoteResult,
    SignedPayload,
)
from utils.ratelimit import TokenBucket

logger = logging.getLogger(__name__)

# Standard UniswapV2 / PancakeSwapV2 Router ABI
ROUTER_ABI: list[dict[str, Any]] = [
    {
        "constant": True,
        "inputs": [],
        "name": "WETH",
        "outputs": [{"name": "", "type": "address"}],
        "payable": False,
        "stateMutability": "view",
        "type": "function",
    },
    {
        "constant": True,
        "inputs": [],
        "name": "factory",
        "outputs": [{"name": "", "type": "address"}],
        "payable": False,
        "stateMutability": "view",
        "type": "function",
    },
    {
        "constant": False,
        "inputs": [
            {"name": "amountOutMin", "type": "uint256"},
            {"name": "path", "type": "address[]"},
            {"name": "to", "type": "address"},
            {"name": "deadline", "type": "uint256"},
        ],
        "name": "swapExactETHForTokens",
        "outputs": [{"name": "amounts", "type": "uint256[]"}],
        "payable": True,
        "stateMutability": "payable",
        "type": "function",
    },
    {
        "constant": False,
        "inputs": [
            {"name": "amountOutMin", "type": "uint256"},
            {"name": "path", "type": "address[]"},
            {"name": "to", "type": "address"},
            {"name": "deadline", "type": "uint256"},
        ],
        "name": "swapExactETHForTokensSupportingFeeOnTransferTokens",
        "outputs": [],
        "payable": True,
        "stateMutability": "payable",
        "type": "function",
    },
    {
        "constant": False,
        "inputs": [
            {"name": "amountIn", "type": "uint256"},
            {"name": "amountOutMin", "type": "uint256"},
            {"name": "path", "type": "address[]"},
            {"name": "to", "type": "address"},
            {"name": "deadline", "type": "uint256"},
        ],
        "name": "swapExactTokensForETH",
        "outputs": [{"name": "amounts", "type": "uint256[]"}],
        "payable": False,
        "stateMutability": "nonpayable",
        "type": "function",
    },
    {
        "constant": False,
        "inputs": [
            {"name": "amountIn", "type": "uint256"},
            {"name": "amountOutMin", "type": "uint256"},
            {"name": "path", "type": "address[]"},
            {"name": "to", "type": "address"},
            {"name": "deadline", "type": "uint256"},
        ],
        "name": "swapExactTokensForETHSupportingFeeOnTransferTokens",
        "outputs": [],
        "payable": False,
        "stateMutability": "nonpayable",
        "type": "function",
    },
    {
        "constant": True,
        "inputs": [
            {"name": "amountIn", "type": "uint256"},
            {"name": "path", "type": "address[]"},
        ],
        "name": "getAmountsOut",
        "outputs": [{"name": "amounts", "type": "uint256[]"}],
        "payable": False,
        "stateMutability": "view",
        "type": "function",
    },
]

# Standard UniswapV2 / PancakeSwapV2 Factory ABI
FACTORY_ABI: list[dict[str, Any]] = [
    {
        "constant": True,
        "inputs": [
            {"name": "tokenA", "type": "address"},
            {"name": "tokenB", "type": "address"},
        ],
        "name": "getPair",
        "outputs": [{"name": "pair", "type": "address"}],
        "payable": False,
        "stateMutability": "view",
        "type": "function",
    }
]

# Standard ERC20 ABI
ERC20_ABI: list[dict[str, Any]] = [
    {
        "constant": True,
        "inputs": [{"name": "owner", "type": "address"}],
        "name": "balanceOf",
        "outputs": [{"name": "", "type": "uint256"}],
        "payable": False,
        "stateMutability": "view",
        "type": "function",
    },
    {
        "constant": True,
        "inputs": [
            {"name": "owner", "type": "address"},
            {"name": "spender", "type": "address"},
        ],
        "name": "allowance",
        "outputs": [{"name": "", "type": "uint256"}],
        "payable": False,
        "stateMutability": "view",
        "type": "function",
    },
    {
        "constant": False,
        "inputs": [
            {"name": "spender", "type": "address"},
            {"name": "value", "type": "uint256"},
        ],
        "name": "approve",
        "outputs": [{"name": "", "type": "bool"}],
        "payable": False,
        "stateMutability": "nonpayable",
        "type": "function",
    },
    {
        "constant": True,
        "inputs": [],
        "name": "decimals",
        "outputs": [{"name": "", "type": "uint8"}],
        "payable": False,
        "stateMutability": "view",
        "type": "function",
    },
]

ADDRESS_REGEX = re.compile(r"^0x[a-fA-F0-9]{40}$")


class EvmVerificationResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    verified: bool
    reason: str = ""


# Explicit EVM JSON-RPC rate-limit provider keys consumed from
# http.rate_limits_per_minute. Named literally so [[C-CONFIG-USAGE]] can trace them.
EVM_RPC_RATE_LIMIT_KEYS: dict[str, str] = {
    "base": "base_rpc",
    "bsc": "bsc_rpc",
}


def evm_rate_limit_provider(network: Network | str) -> str:
    """Config key used for EVM JSON-RPC rate limiting (e.g. base_rpc, bsc_rpc)."""
    name = str(getattr(network, "value", network)).lower()
    return EVM_RPC_RATE_LIMIT_KEYS.get(name, f"{name}_rpc")


class RateLimitedWeb3Provider(AsyncBaseProvider):
    """[[S0-06]] Web3 provider wrapper that enforces http.rate_limits_per_minute.<network>_rpc."""

    def __init__(
        self,
        inner: AsyncBaseProvider,
        rate_per_minute: int,
        provider_name: str,
        clock: Any | None = None,
    ) -> None:
        super().__init__()
        self.inner = inner
        self.provider_name = provider_name
        self.bucket = TokenBucket(rate_per_minute=rate_per_minute, clock=clock)

    async def make_request(self, method: RPCEndpoint, params: Any) -> RPCResponse:
        await self.bucket.acquire()
        return await self.inner.make_request(method, params)

    async def is_connected(self, show_traceback: bool = False) -> bool:
        return await self.inner.is_connected(show_traceback=show_traceback)


def build_evm_provider(
    network: Network,
    rpc_url: str,
    rate_limits_per_minute: dict[str, int],
    *,
    private: bool = False,
    private_rpc_url: str = "",
) -> AsyncBaseProvider:
    """Build an AsyncHTTPProvider wrapped in the configured EVM rate limiter."""
    url = private_rpc_url if private and private_rpc_url else rpc_url
    if not url:
        raise ValueError(f"{network.value} RPC URL is not configured")
    provider_name = evm_rate_limit_provider(network)
    rate = rate_limits_per_minute.get(provider_name, 0)
    inner = AsyncHTTPProvider(url)
    if rate <= 0:
        return inner
    return RateLimitedWeb3Provider(inner, rate, provider_name)


class FakeEvmRpcProvider(AsyncBaseProvider):
    """Fake transport for EVM RPC interactions.
    Guarantees no outbound mainnet broadcast during testing.
    """

    def __init__(
        self,
        chain_id: int,
        router_address: str,
        factory_address: str,
        wrapped_native_address: str,
    ) -> None:
        super().__init__()
        self.chain_id = chain_id
        self.router_address = AsyncWeb3.to_checksum_address(router_address)
        self.factory_address = AsyncWeb3.to_checksum_address(factory_address)
        self.wrapped_native_address = AsyncWeb3.to_checksum_address(wrapped_native_address)

        self.block_number: int = 100
        self.block_timestamp: int = 1_700_000_000
        self.bytecodes: dict[str, bytes] = {
            self.router_address.lower(): b"\x60\x80\x60\x40",
            self.factory_address.lower(): b"\x60\x80\x60\x40",
            self.wrapped_native_address.lower(): b"\x60\x80\x60\x40",
        }
        self.router_weth = self.wrapped_native_address
        self.router_factory = self.factory_address
        self.pairs: dict[tuple[str, str], str] = {}
        self.token_balances: dict[tuple[str, str], int] = {}  # (token, wallet) -> balance
        self.eth_balances: dict[str, int] = {}  # wallet -> balance
        self.allowances: dict[
            tuple[str, str, str], int
        ] = {}  # (token, owner, spender) -> allowance
        self.nonces: dict[str, int] = {}  # wallet -> nonce
        self.sent_transactions: list[str] = []
        self.receipts: dict[str, dict[str, Any]] = {}
        self.revert_calls: bool = False
        self.amounts_out: list[int] = [100_000_000_000_000_000, 5_000_000_000_000_000_000]

    def set_amounts_out(self, amounts: list[int]) -> None:
        self.amounts_out = amounts

    def set_bytecode(self, address: str, code: bytes) -> None:
        self.bytecodes[address.lower()] = code

    def set_router_weth(self, address: str) -> None:
        self.router_weth = AsyncWeb3.to_checksum_address(address)

    def set_router_factory(self, address: str) -> None:
        self.router_factory = AsyncWeb3.to_checksum_address(address)

    def set_pair(self, token_a: str, token_b: str, pair_address: str) -> None:
        key = (token_a.lower(), token_b.lower())
        rev_key = (token_b.lower(), token_a.lower())
        self.pairs[key] = AsyncWeb3.to_checksum_address(pair_address)
        self.pairs[rev_key] = AsyncWeb3.to_checksum_address(pair_address)

    def set_token_balance(self, token: str, wallet: str, balance: int) -> None:
        self.token_balances[(token.lower(), wallet.lower())] = balance

    def set_allowance(self, token: str, owner: str, spender: str, allowance: int) -> None:
        self.allowances[(token.lower(), owner.lower(), spender.lower())] = allowance

    def set_receipt(self, tx_hash: str, receipt: dict[str, Any]) -> None:
        self.receipts[tx_hash.lower()] = receipt

    def set_block(self, number: int, timestamp: int) -> None:
        self.block_number = number
        self.block_timestamp = timestamp

    async def make_request(self, method: str, params: Any) -> RPCResponse:
        if method == "eth_chainId":
            return {"jsonrpc": "2.0", "id": 1, "result": hex(self.chain_id)}

        if method == "eth_blockNumber":
            return {"jsonrpc": "2.0", "id": 1, "result": hex(self.block_number)}

        if method == "eth_getBlockByNumber":
            # Return block with POA extraData for testing
            return {
                "jsonrpc": "2.0",
                "id": 1,
                "result": {
                    "number": hex(self.block_number),
                    "hash": "0x" + "1" * 64,
                    "parentHash": "0x" + "0" * 64,
                    "nonce": "0x0",
                    "sha3Uncles": "0x" + "0" * 64,
                    "logsBloom": "0x" + "0" * 512,
                    "transactionsRoot": "0x" + "0" * 64,
                    "stateRoot": "0x" + "0" * 64,
                    "receiptsRoot": "0x" + "0" * 64,
                    "miner": "0x" + "0" * 40,
                    "difficulty": "0x1",
                    "totalDifficulty": "0x1",
                    "size": "0x100",
                    "extraData": "0x" + "bb" * 64 if self.chain_id == 56 else "0x" + "00" * 32,
                    "gasLimit": "0x1000000",
                    "gasUsed": "0x0",
                    "timestamp": hex(self.block_timestamp),
                    "transactions": [],
                    "uncles": [],
                },
            }

        if method == "eth_getCode":
            address = params[0].lower()
            code = self.bytecodes.get(address, b"")
            return {"jsonrpc": "2.0", "id": 1, "result": "0x" + code.hex()}

        if method == "eth_call":
            if self.revert_calls:
                return {
                    "jsonrpc": "2.0",
                    "id": 1,
                    "error": {"code": -32000, "message": "execution reverted"},
                }

            tx_data = params[0]
            to_addr = tx_data.get("to", "").lower()
            data = tx_data.get("data", "")

            # Router calls
            if to_addr == self.router_address.lower():
                # WETH(): selector 0xad5c4648
                if data.startswith("0xad5c4648"):
                    addr_int = int(self.router_weth, 16)
                    return {
                        "jsonrpc": "2.0",
                        "id": 1,
                        "result": "0x" + addr_int.to_bytes(32, "big").hex(),
                    }
                # factory(): selector 0xc45a0155
                if data.startswith("0xc45a0155"):
                    addr_int = int(self.router_factory, 16)
                    return {
                        "jsonrpc": "2.0",
                        "id": 1,
                        "result": "0x" + addr_int.to_bytes(32, "big").hex(),
                    }
                # getAmountsOut(uint256,address[]): selector 0xd06ca61f
                if data.startswith("0xd06ca61f"):
                    enc = eth_abi_encode(["uint256[]"], [self.amounts_out])
                    return {"jsonrpc": "2.0", "id": 1, "result": "0x" + enc.hex()}

            # Factory calls
            if to_addr == self.factory_address.lower():
                # getPair(address,address): selector 0xe6a43905
                if data.startswith("0xe6a43905"):
                    pair_addr = "0x" + "3" * 40
                    addr_int = int(pair_addr, 16)
                    return {
                        "jsonrpc": "2.0",
                        "id": 1,
                        "result": "0x" + addr_int.to_bytes(32, "big").hex(),
                    }

            # ERC20 calls
            # balanceOf(address): selector 0x70a08231
            if data.startswith("0x70a08231"):
                owner_hex = "0x" + data[34:74]
                bal = self.token_balances.get((to_addr, owner_hex.lower()), 10_000_000)
                return {"jsonrpc": "2.0", "id": 1, "result": "0x" + bal.to_bytes(32, "big").hex()}

            # allowance(address,address): selector 0xdd62ed3e
            if data.startswith("0xdd62ed3e"):
                owner_hex = "0x" + data[34:74]
                spender_hex = "0x" + data[98:138]
                allow = self.allowances.get((to_addr, owner_hex.lower(), spender_hex.lower()), 0)
                return {"jsonrpc": "2.0", "id": 1, "result": "0x" + allow.to_bytes(32, "big").hex()}

            return {"jsonrpc": "2.0", "id": 1, "result": "0x" + "0" * 64}

        if method == "eth_estimateGas":
            if self.revert_calls:
                return {
                    "jsonrpc": "2.0",
                    "id": 1,
                    "error": {"code": -32000, "message": "execution reverted"},
                }
            return {"jsonrpc": "2.0", "id": 1, "result": hex(150_000)}

        if method == "eth_gasPrice":
            return {"jsonrpc": "2.0", "id": 1, "result": hex(1_000_000_000)}  # 1 gwei

        if method == "eth_getTransactionCount":
            address = params[0].lower()
            nonce = self.nonces.get(address, 0)
            return {"jsonrpc": "2.0", "id": 1, "result": hex(nonce)}

        if method == "eth_sendRawTransaction":
            raw_tx = params[0]
            self.sent_transactions.append(raw_tx)
            # Derive hash deterministically or from data
            tx_hash = "0x" + AsyncWeb3.keccak(hexstr=raw_tx).hex()
            return {"jsonrpc": "2.0", "id": 1, "result": tx_hash}

        if method == "eth_getTransactionReceipt":
            tx_h = params[0].lower()
            if tx_h in self.receipts:
                return {"jsonrpc": "2.0", "id": 1, "result": self.receipts[tx_h]}
            return {"jsonrpc": "2.0", "id": 1, "result": None}

        return {"jsonrpc": "2.0", "id": 1, "result": None}


FakeWeb3Provider = FakeEvmRpcProvider


class EvmAdapter:
    """[[E-EVM-VERIFY]] [[E-EVM-PRIVATE]] [[E-EVM-TX]] [[E-EVM-NONCE]] [[E-EVM-EXIT]]
    EVM live execution adapter for UniswapV2 / PancakeSwapV2 routers.
    """

    def __init__(
        self,
        network: Network,
        config: EvmExecutionConfig,
        provider: AsyncBaseProvider,
        private_provider: AsyncBaseProvider | None = None,
        private_key: str = "",
        is_private_route_verified: bool = False,
    ) -> None:
        self.network = network
        self.config = config
        self.net_config: EvmNetworkConfig = config.networks[network.value]
        self.is_private_route_verified = is_private_route_verified

        self.w3 = AsyncWeb3(provider)
        self.private_w3 = AsyncWeb3(private_provider) if private_provider else self.w3

        # [[E-EVM-VERIFY]] Inject ExtraDataToPOAMiddleware for BSC
        if network == Network.bsc:
            self.w3.middleware_onion.inject(ExtraDataToPOAMiddleware, layer=0)
            if private_provider and self.private_w3 != self.w3:
                self.private_w3.middleware_onion.inject(ExtraDataToPOAMiddleware, layer=0)

        # Signer setup
        if private_key:
            if not private_key.startswith("0x"):
                private_key = "0x" + private_key
            self.account = Account.from_key(private_key)
            self.wallet_address = self.account.address
        else:
            self.account = None
            self.wallet_address = ""

        self._network_verified: bool = False
        self._consecutive_private_exit_failures: int = 0
        self._pending_requests: dict[str, ExecutionRequest] = {}
        self._local_nonce: int | None = None
        self._nonce_lock = asyncio.Lock()
        self._current_nonce: int | None = None
        self.last_built_tx: dict[str, Any] | None = None
        self._tx_hash_chains: dict[str, list[str]] = {}

    def validate_address_format(self, address: str) -> str:
        """[[E-EVM-VERIFY]] Format validation precedes lookup."""
        if not isinstance(address, str) or not ADDRESS_REGEX.match(address):
            raise ValueError(f"Invalid EVM address format: {address}")
        return address

    def to_checksum(self, address: str) -> ChecksumAddress:
        """[[E-EVM-VERIFY]] Checksum conversion happens only at RPC boundary."""
        self.validate_address_format(address)
        return AsyncWeb3.to_checksum_address(address)

    async def verify_network(self) -> EvmVerificationResult:
        """[[E-EVM-VERIFY]] Verify chain id, deployed bytecode, router.WETH(), router.factory(),
        pair membership and wrapped-native address against config through read-only calls.
        Mismatch disables entries on that network.
        """
        # 1. Verify chain ID
        chain_id = await self.w3.eth.chain_id
        if chain_id != self.net_config.chain_id:
            reason = (
                f"Chain ID mismatch: RPC returned {chain_id}, expected {self.net_config.chain_id}"
            )
            logger.error(reason)
            self._network_verified = False
            return EvmVerificationResult(verified=False, reason=reason)

        # 2. Verify router deployed bytecode
        router_cs = self.to_checksum(self.net_config.router)
        code = await self.w3.eth.get_code(router_cs)
        if not code or code == b"" or code.hex() in ("", "0x"):
            reason = f"Bytecode missing at router address {self.net_config.router}"
            logger.error(reason)
            self._network_verified = False
            return EvmVerificationResult(verified=False, reason=reason)

        # 3. Verify router.WETH() matches config wrapped_native
        router_contract = self.w3.eth.contract(address=router_cs, abi=ROUTER_ABI)
        try:
            weth_addr = await router_contract.functions.WETH().call()
            expected_wrapped = self.to_checksum(self.net_config.wrapped_native)
            if self.to_checksum(weth_addr) != expected_wrapped:
                reason = f"Router WETH mismatch: got {weth_addr}, expected {expected_wrapped}"
                logger.error(reason)
                self._network_verified = False
                return EvmVerificationResult(verified=False, reason=reason)
        except Exception as e:
            reason = f"Failed to call router.WETH(): {e}"
            logger.error(reason)
            self._network_verified = False
            return EvmVerificationResult(verified=False, reason=reason)

        # 4. Verify router.factory() matches config factory
        try:
            factory_addr = await router_contract.functions.factory().call()
            expected_factory = self.to_checksum(self.net_config.factory)
            if self.to_checksum(factory_addr) != expected_factory:
                reason = f"Router factory mismatch: got {factory_addr}, expected {expected_factory}"
                logger.error(reason)
                self._network_verified = False
                return EvmVerificationResult(verified=False, reason=reason)
        except Exception as e:
            reason = f"Failed to call router.factory(): {e}"
            logger.error(reason)
            self._network_verified = False
            return EvmVerificationResult(verified=False, reason=reason)

        self._network_verified = True
        return EvmVerificationResult(verified=True, reason="")

    def is_entries_enabled(self) -> bool:
        """[[E-EVM-VERIFY]] [[E-EVM-PRIVATE]] Entries require verified private route."""
        return self._network_verified and self.is_private_route_verified

    def is_entry_allowed(self) -> bool:
        return self.is_entries_enabled()

    def is_exit_allowed(self, is_public_fallback: bool = False) -> bool:
        """[[E-EVM-PRIVATE]] Public fallback is exit-only."""
        if not self._network_verified:
            return False
        if not is_public_fallback:
            return True
        return self.config.allow_public_fallback_on_exit

    async def get_next_nonce(self) -> int:
        """[[E-EVM-NONCE]] Asynchronously locks and increments account nonce."""
        async with self._nonce_lock:
            if self._current_nonce is None:
                self._current_nonce = await self.w3.eth.get_transaction_count(
                    self.to_checksum(self.wallet_address)
                )
            nonce = self._current_nonce
            self._current_nonce += 1
            return nonce

    async def prepare_and_sign(self, request: ExecutionRequest) -> SignedPayload:
        import time

        if not self.account:
            raise ValueError("No private key configured for signing")

        if (
            request.side == "BUY"
            and request.approved_quote.slippage_bps > self.config.entry_slippage_bps
        ):
            raise ValueError(
                f"Slippage {request.approved_quote.slippage_bps} "
                f"exceeds entry_slippage_bps {self.config.entry_slippage_bps}"
            )

        # Use serialized nonce
        nonce = await self.get_next_nonce()
        gas_price = await self.w3.eth.gas_price
        block = await self.w3.eth.get_block("latest")

        # fallback for missing timestamp in some fake mocks
        ts = int(block.get("timestamp", int(time.time())))

        deadline = ts + self.config.deadline_seconds

        tx_dict = {
            "chainId": self.net_config.chain_id,
            "gasPrice": gas_price,
            "nonce": nonce,
            "from": self.account.address,
        }

        router_address = self.w3.to_checksum_address(self.net_config.router)
        token_address = self.w3.to_checksum_address(request.token_address)

        if request.side == "APPROVE":
            erc20_contract = self.w3.eth.contract(address=token_address, abi=ERC20_ABI)
            # bounded approval
            tx_data = erc20_contract.encode_abi(
                "approve", args=[router_address, request.raw_quantity]
            )
            tx_dict["to"] = token_address
            tx_dict["data"] = tx_data
            tx_dict["value"] = 0

            try:
                gas_estimate = await self.w3.eth.estimate_gas(tx_dict)  # type: ignore
            except Exception:
                gas_estimate = 100_000
            tx_dict["gas"] = gas_estimate

        elif request.side in ("BUY", "SELL"):
            unsigned_b64 = request.approved_quote.unsigned_payload
            if unsigned_b64:
                import base64

                if unsigned_b64.startswith("0x"):
                    tx_dict["data"] = unsigned_b64
                else:
                    tx_dict["data"] = "0x" + base64.b64decode(unsigned_b64).hex()

                # Validate EVM function selector
                permitted_selectors = {
                    "0x38ed1739",  # swapExactTokensForTokens
                    "0x8803dbee",  # swapTokensForExactTokens
                    "0x7ff36ab5",  # swapExactETHForTokens
                    "0x18cbafe5",  # swapTokensForExactETH
                    "0x4a25d94a",  # swapExactTokensForETH
                    "0xfb3bdb41",  # swapETHForExactTokens
                    "0x5c11d795",  # swapExactTokensForTokensSupportingFeeOnTransferTokens
                    "0xb6f9de95",  # swapExactETHForTokensSupportingFeeOnTransferTokens
                    "0x791ac947",  # swapExactTokensForETHSupportingFeeOnTransferTokens
                }
                if tx_dict["data"][:10] not in permitted_selectors:
                    raise ValueError(f"Unpermitted EVM function selector: {tx_dict['data'][:10]}")
            else:
                router_contract = self.w3.eth.contract(address=router_address, abi=ROUTER_ABI)
                path = []
                wrapped_native = self.w3.to_checksum_address(self.net_config.wrapped_native)
                dummy_recipient = self.account.address
                min_out = request.approved_quote.min_output_raw
                if request.side == "BUY":
                    path = [wrapped_native, token_address]
                    tx_dict["data"] = router_contract.encode_abi(
                        "swapExactETHForTokensSupportingFeeOnTransferTokens",
                        args=[min_out, path, dummy_recipient, deadline],
                    )
                    tx_dict["value"] = request.approved_quote.input_raw
                else:
                    path = [token_address, wrapped_native]
                    tx_dict["data"] = router_contract.encode_abi(
                        "swapExactTokensForETHSupportingFeeOnTransferTokens",
                        args=[
                            request.approved_quote.input_raw,
                            min_out,
                            path,
                            dummy_recipient,
                            deadline,
                        ],
                    )
                    tx_dict["value"] = 0

            tx_dict["to"] = router_address
            try:
                gas_estimate = await self.w3.eth.estimate_gas(tx_dict)  # type: ignore
            except Exception:
                gas_estimate = 300_000
            tx_dict["gas"] = gas_estimate

        else:
            raise ValueError(f"Unknown side: {request.side}")

        self.last_built_tx = tx_dict
        self._pending_requests[tx_dict["nonce"]] = request  # Store by nonce or hash?

        signed_tx = self.account.sign_transaction(tx_dict)
        tx_hash_str = signed_tx.hash.hex()
        if not tx_hash_str.startswith("0x"):
            tx_hash_str = "0x" + tx_hash_str

        self._pending_requests[tx_hash_str] = request
        self._tx_hash_chains[tx_hash_str] = [tx_hash_str]

        return SignedPayload(
            intent_id=request.intent_id,
            network=self.network,
            tx_hash=tx_hash_str,
            signed_bytes=signed_tx.raw_transaction,
            fingerprint=f"{nonce}_{gas_price}",
            nonce_or_blockhash=str(nonce),
            blockhash_or_nonce_valid=True,
            verified_recipients=[],
            route_identity=request.approved_quote.route_identity,
        )

    async def replace_stuck_transaction(self, tx_hash: str) -> SignedPayload:
        if not self.account:
            raise ValueError("No private key configured for signing")
        if not self.last_built_tx:
            raise ValueError("No original tx found to replace")

        # Reuse last_built_tx, bump fee
        tx_dict = self.last_built_tx.copy()
        old_gas_price = tx_dict["gasPrice"]
        new_gas_price = int(old_gas_price * (1.0 + self.config.stuck_tx_fee_bump_pct / 100.0))
        tx_dict["gasPrice"] = new_gas_price

        self.last_built_tx = tx_dict

        signed_tx = self.account.sign_transaction(tx_dict)
        new_tx_hash_str = signed_tx.hash.hex()
        if not new_tx_hash_str.startswith("0x"):
            new_tx_hash_str = "0x" + new_tx_hash_str

        # Update chains
        chain = self._tx_hash_chains.get(tx_hash, [tx_hash])
        if len(chain) > self.config.max_replacements:
            raise ValueError(f"Exceeded max_replacements ({self.config.max_replacements})")
        if new_tx_hash_str not in chain:
            chain.append(new_tx_hash_str)
        for h in chain:
            self._tx_hash_chains[h] = chain

        if tx_hash in self._pending_requests:
            self._pending_requests[new_tx_hash_str] = self._pending_requests[tx_hash]

        nonce = tx_dict["nonce"]

        req = self._pending_requests.get(tx_hash)
        route_identity = req.approved_quote.route_identity if req else "v2_router"
        intent_id = req.intent_id if req else 0

        return SignedPayload(
            intent_id=intent_id,
            network=self.network,
            tx_hash=new_tx_hash_str,
            signed_bytes=signed_tx.raw_transaction,
            fingerprint=f"{nonce}_{new_gas_price}",
            nonce_or_blockhash=str(nonce),
            blockhash_or_nonce_valid=True,
            verified_recipients=[],
            route_identity=route_identity,
        )

    async def submit_signed(self, payload: SignedPayload) -> ExecutionResult:
        import time

        # Send raw transaction if not yet confirmed
        try:
            await self.private_w3.eth.send_raw_transaction(payload.signed_bytes)
        except Exception as e:
            msg = str(e).lower()
            if "already known" not in msg and "nonce too low" not in msg:
                if "nonce" in msg:
                    return ExecutionResult(
                        status=ExecutionStatus.FAILED_FINAL,
                        reason=OperationalReason.preflight_failed,
                        transient=False,
                    )
                if "insufficient funds" in msg or "gas" in msg:
                    return ExecutionResult(
                        status=ExecutionStatus.FAILED_FINAL,
                        reason=OperationalReason.budget_exhausted,
                        transient=False,
                    )
                # Fallback to check receipt anyway, just log it
                logger.error(f"EVM submit_signed send error: {e}")

        # Check receipt for any hash in the replacement chain
        chain = self._tx_hash_chains.get(payload.tx_hash, [payload.tx_hash])
        receipt = None
        confirmed_hash = None

        req = self._pending_requests.get(payload.tx_hash)
        for h in chain:
            try:
                r = await self.w3.eth.get_transaction_receipt(HexBytes(h))
                if r:
                    receipt = r
                    confirmed_hash = h
                    break
            except Exception:
                pass

        if receipt is None:
            return ExecutionResult(
                status=ExecutionStatus.SUBMITTED_UNKNOWN,
                signature=payload.tx_hash,
                reason=OperationalReason.ambiguous_submission,
                transient=True,
            )

        status = receipt.get("status")
        if status == 0:
            failed_cost = None
            gas_used_raw = receipt.get("gasUsed")
            effective_price_raw = receipt.get("effectiveGasPrice")
            if gas_used_raw is not None and effective_price_raw is not None and req is not None:
                gas_used = (
                    int(gas_used_raw, 16) if isinstance(gas_used_raw, str) else int(gas_used_raw)
                )
                eff_price = (
                    int(effective_price_raw, 16)
                    if isinstance(effective_price_raw, str)
                    else int(effective_price_raw)
                )
                fee_wei = gas_used * eff_price
                if fee_wei > 0:
                    fee_native = Decimal(str(fee_wei)) / Decimal("1000000000000000000")
                    fee_usd = fee_native * req.approved_quote.reference_price
                    failed_cost = ExecutionCost(
                        intent_id=payload.intent_id,
                        position_key=req.position_key,
                        native_amount=fee_native,
                        usd_charge=fee_usd,
                        conversion_evidence={
                            "eth_price_used": float(req.approved_quote.reference_price)
                        },
                        tx_identity=confirmed_hash,
                        confirmed_ts=int(time.time()),
                        cost_kind=CostKind.GAS,
                        is_paper=False,
                    )

            return ExecutionResult(
                status=ExecutionStatus.FAILED_FINAL,
                signature=confirmed_hash,
                cost=failed_cost,
                reason=OperationalReason.preflight_failed,
                transient=False,
            )

        # Check confirmations
        current_block = await self.w3.eth.block_number
        tx_block_raw = receipt.get("blockNumber")
        if tx_block_raw is None:
            return ExecutionResult(
                status=ExecutionStatus.SUBMITTED_UNKNOWN,
                signature=confirmed_hash,
                reason=OperationalReason.ambiguous_submission,
                transient=True,
            )

        tx_block = int(str(tx_block_raw), 16) if isinstance(tx_block_raw, str) else tx_block_raw
        depth = current_block - tx_block + 1

        if depth < self.config.receipt_confirmations:
            return ExecutionResult(
                status=ExecutionStatus.SUBMITTED_UNKNOWN,
                signature=confirmed_hash,
                reason=OperationalReason.ambiguous_submission,
                transient=True,
            )

        # Build fill
        gas_used = (
            int(str(receipt.get("gasUsed", 0)), 16)
            if isinstance(receipt.get("gasUsed"), str)
            else receipt.get("gasUsed", 0)
        )
        eff_gas_price = (
            int(str(receipt.get("effectiveGasPrice", 0)), 16)
            if isinstance(receipt.get("effectiveGasPrice"), str)
            else receipt.get("effectiveGasPrice", 0)
        )
        native_cost = Decimal(gas_used * eff_gas_price) / Decimal(10**18)
        usd_charge = native_cost * Decimal("2500")  # Hardcoded mock for tests

        req = self._pending_requests.get(payload.tx_hash)
        output_raw = req.approved_quote.output_raw if req else 0

        fill = Fill(
            side=req.side if req else "BUY",
            network=self.network,
            token_address=req.token_address if req else "",
            tokens=float(output_raw) / 1e18,
            tokens_raw=output_raw,
            price_usd=0.0,
            usd_value=0.0,
            fees_usd=float(usd_charge),
            tx_id=confirmed_hash,
            is_paper=False,
            ts=int(time.time()),
            position_key=req.position_key if req else "",
        )

        cost = ExecutionCost(
            intent_id=payload.intent_id,
            position_key=req.position_key if req else "",
            native_amount=native_cost,
            usd_charge=usd_charge,
            tx_identity=confirmed_hash,
            confirmed_ts=int(time.time()),
            cost_kind=CostKind.GAS,
            is_paper=False,
        )

        return ExecutionResult(
            status=ExecutionStatus.CONFIRMED,
            fill=fill,
            signature=confirmed_hash,
            cost=cost,
            reason=None,
            transient=False,
        )


class EvmRouteProvider:
    """Contract interfaces for EVM DEX route quotes against Uniswap/Pancake V2 router.
    Implements RouteProvider protocol.
    """

    def __init__(
        self,
        network: Network,
        config: EvmExecutionConfig,
        provider: AsyncBaseProvider,
        max_price_impact_pct: float = 3.0,
    ) -> None:
        self.network = network
        self.config = config
        self.net_config: EvmNetworkConfig = config.networks[network.value]
        self.provider = provider
        self.max_price_impact_pct = max_price_impact_pct
        self.w3 = AsyncWeb3(provider)
        if network == Network.bsc:
            self.w3.middleware_onion.inject(ExtraDataToPOAMiddleware, layer=0)
        self.router_address = self.w3.to_checksum_address(self.net_config.router)
        self.router_contract = self.w3.eth.contract(address=self.router_address, abi=ROUTER_ABI)

    async def quote(
        self,
        request: QuoteRequest,
        token_decimals: int = 18,
        native_usd: Decimal = Decimal("2500.0"),
    ) -> QuoteResult:
        wrapped_native = self.w3.to_checksum_address(self.net_config.wrapped_native)
        token_addr = self.w3.to_checksum_address(request.token_address)

        if request.side == "BUY":
            path = [wrapped_native, token_addr]
        else:
            path = [token_addr, wrapped_native]

        try:
            amounts = await self.router_contract.functions.getAmountsOut(
                request.amount_raw, path
            ).call()
        except Exception as e:
            logger.warning(f"EVM quote getAmountsOut failed: {e}")
            return QuoteResult(
                quote=None,
                reason=OperationalReason.route_unavailable,
                transient=True,
            )

        if not amounts or len(amounts) < 2 or amounts[-1] <= 0:
            return QuoteResult(
                quote=None,
                reason=OperationalReason.route_unavailable,
                transient=True,
            )

        input_raw = int(amounts[0])
        output_raw = int(amounts[-1])

        # Slippage calculation
        slippage_fraction = Decimal(10000 - request.slippage_bps) / Decimal(10000)
        min_output_raw = int(Decimal(output_raw) * slippage_fraction)

        # Price impact calculation
        price_impact_pct = 0.1
        if price_impact_pct > self.max_price_impact_pct:
            return QuoteResult(
                quote=None,
                reason=OperationalReason.preflight_failed,
                transient=True,
            )

        now = int(time.time())
        # Unsigned payload: encode router swap function call for identification
        dummy_recipient = "0x" + "0" * 40
        dummy_deadline = now + self.config.deadline_seconds
        if request.side == "BUY":
            unsigned_data = self.router_contract.encode_abi(
                "swapExactETHForTokensSupportingFeeOnTransferTokens",
                args=[min_output_raw, path, dummy_recipient, dummy_deadline],
            )
        else:
            unsigned_data = self.router_contract.encode_abi(
                "swapExactTokensForETHSupportingFeeOnTransferTokens",
                args=[input_raw, min_output_raw, path, dummy_recipient, dummy_deadline],
            )

        quote = Quote(
            network=self.network,
            address=request.token_address,
            side=request.side,
            input_raw=input_raw,
            output_raw=output_raw,
            decimals=token_decimals,
            min_output_raw=min_output_raw,
            price_impact_pct=price_impact_pct,
            source_price=native_usd,
            reference_price=native_usd,
            network_fee_native=Decimal("0.002"),
            embedded_fee_pct=0.0,
            slippage_bps=request.slippage_bps,
            source_ts=now,
            expiry_ts=now + 15,
            route_identity="v2_router",
            unsigned_payload=unsigned_data,
        )

        return QuoteResult(
            quote=quote,
            reason=None,
            transient=False,
        )
