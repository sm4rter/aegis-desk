import struct
from pathlib import Path

from config import load_config
from models.contracts import Reason
from security.solana import TOKEN_2022_PROGRAM_ID, decode_mint_account

CONFIG_PATH = Path(__file__).resolve().parents[1] / "config.yaml"


def _padded_token2022_mint(extensions: bytes) -> bytes:
    """Real Token-2022 mint layout: 82-byte base, zero padding to 165 bytes,
    one account-type byte (1 = mint), then TLV entries from byte 166.
    """
    base = (
        struct.pack("<I", 0)
        + bytes(32)
        + struct.pack("<Q", 1_000_000)
        + struct.pack("<B", 6)
        + struct.pack("<?", True)
        + struct.pack("<I", 0)
        + bytes(32)
    )
    return base + bytes(83) + bytes([1]) + extensions


def test_padded_token2022_layout_reads_benign_extension_correctly() -> None:
    config = load_config(CONFIG_PATH, env={"PAPER_TRADING": "true"})
    metadata_pointer = struct.pack("<H H", 18, 64) + bytes(64)

    res = decode_mint_account(
        _padded_token2022_mint(metadata_pointer),
        owner_program=TOKEN_2022_PROGRAM_ID,
        config=config,
    )

    assert res.passed is True
    assert res.reason is None


def test_padded_token2022_layout_still_rejects_denied_extension() -> None:
    config = load_config(CONFIG_PATH, env={"PAPER_TRADING": "true"})
    transfer_hook = struct.pack("<H H", 12, 32) + bytes(32)

    res = decode_mint_account(
        _padded_token2022_mint(transfer_hook),
        owner_program=TOKEN_2022_PROGRAM_ID,
        config=config,
    )

    assert res.passed is False
    assert res.reason == Reason.token_2022_risk
