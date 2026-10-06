import re

from solders.pubkey import Pubkey

from models.contracts import Network

_EVM_HEX_PATTERN = re.compile(r"^0x[0-9a-fA-F]{40}$")


def normalize_address(network: Network | str, address: str) -> str:
    """Normalize and validate blockchain addresses per [[F-ADDR]].

    EVM (Base, BSC): Validate '0x' + 40 hex chars, return lowercase.
    Solana: Validate Base58 decoding to 32 bytes, case preserved.
    Raises ValueError on any invalid address.
    """
    net_str = network.value if isinstance(network, Network) else str(network).lower()

    if net_str in (Network.base.value, Network.bsc.value, "base", "bsc"):
        if not address.startswith("0x"):
            raise ValueError(f"EVM address must start with '0x', got: {address}")
        if len(address) != 42:
            raise ValueError(f"EVM address must be 42 characters, got length {len(address)}")
        if not _EVM_HEX_PATTERN.match(address):
            raise ValueError(f"Invalid hex characters in EVM address: {address}")
        return address.lower()

    elif net_str in (Network.solana.value, "solana"):
        try:
            pubkey = Pubkey.from_string(address)
            raw_bytes = bytes(pubkey)
            if len(raw_bytes) != 32:
                raise ValueError(f"Solana address must decode to 32 bytes, got {len(raw_bytes)}")
            # Preserve original case
            return address
        except Exception as e:
            raise ValueError(
                f"Invalid Solana address (must decode to 32 bytes Base58): {address}"
            ) from e

    else:
        raise ValueError(f"Unsupported network for address normalization: {network}")
