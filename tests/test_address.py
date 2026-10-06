import pytest

from models.contracts import Network
from utils.address import normalize_address


def test_normalize_evm_address_valid_and_lowercased() -> None:
    """EVM addresses must be 0x + 40 hex chars and normalized to lowercase."""
    addr = "0x4752ba5DBc23f44D87826276BF6Fd6b1C372aD24"
    norm_base = normalize_address(Network.base, addr)
    assert norm_base == "0x4752ba5dbc23f44d87826276bf6fd6b1c372ad24"

    norm_bsc = normalize_address(Network.bsc, addr)
    assert norm_bsc == "0x4752ba5dbc23f44d87826276bf6fd6b1c372ad24"

    # Also accepts string network name
    assert normalize_address("base", addr) == "0x4752ba5dbc23f44d87826276bf6fd6b1c372ad24"


def test_normalize_evm_address_invalid_raises_value_error() -> None:
    """Invalid EVM addresses raise ValueError."""
    # Missing 0x prefix
    with pytest.raises(ValueError, match="EVM address must start with '0x'"):
        normalize_address(Network.base, "4752ba5DBc23f44D87826276BF6Fd6b1C372aD24")

    # Wrong length
    with pytest.raises(ValueError, match="EVM address must be 42 characters"):
        normalize_address(Network.base, "0x4752ba5DBc23f44D87826276BF6Fd6b1C372aD2")

    # Non-hex characters
    with pytest.raises(ValueError, match="Invalid hex"):
        normalize_address(Network.base, "0x4752ba5DBc23f44D87826276BF6Fd6b1C372aDZZ")


def test_normalize_solana_address_valid_case_preserved() -> None:
    """Solana addresses decode to 32 bytes via base58 with case preserved."""
    sol_addr = "So11111111111111111111111111111111111111112"
    norm_sol = normalize_address(Network.solana, sol_addr)
    assert norm_sol == sol_addr

    # Also accepts string network name
    assert normalize_address("solana", sol_addr) == sol_addr


def test_normalize_solana_address_invalid_raises_value_error() -> None:
    """Invalid Solana addresses raise ValueError."""
    # Invalid characters (e.g., 0, O, I, l are not in base58)
    with pytest.raises(ValueError):
        normalize_address(Network.solana, "0oIl111111111111111111111111111111111111112")

    # Too short / too long (not 32 bytes)
    with pytest.raises(ValueError, match="32 bytes"):
        normalize_address(Network.solana, "111111")
