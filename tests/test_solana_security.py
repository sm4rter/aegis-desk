import struct
from unittest.mock import AsyncMock

import pytest
from solders.pubkey import Pubkey

from config import AppConfig, load_config
from models.contracts import Reason
from security.solana import (
    SPL_TOKEN_PROGRAM_ID,
    TOKEN_2022_PROGRAM_ID,
    SolanaSecurityChecker,
    decode_mint_account,
)


@pytest.fixture
def config() -> AppConfig:
    return load_config("config.yaml")


def build_raw_mint(
    mint_auth: Pubkey | None = None,
    freeze_auth: Pubkey | None = None,
    supply: int = 1_000_000_000,
    decimals: int = 9,
    is_initialized: bool = True,
    extensions: bytes = b"",
) -> bytes:
    """Pack an 82-byte SPL Mint account plus optional Token-2022 extensions."""
    data = bytearray()
    # mint_authority
    if mint_auth is None:
        data += struct.pack("<I", 0) + bytes(32)
    else:
        data += struct.pack("<I", 1) + bytes(mint_auth)

    # supply, decimals, is_initialized
    data += struct.pack("<Q", supply)
    data += struct.pack("<B", decimals)
    data += struct.pack("<?", is_initialized)

    # freeze_authority
    if freeze_auth is None:
        data += struct.pack("<I", 0) + bytes(32)
    else:
        data += struct.pack("<I", 1) + bytes(freeze_auth)

    if extensions:
        data += extensions

    return bytes(data)


def test_solana_mint_renounced_passes_S2_SOL_MINT(config: AppConfig) -> None:
    """[[S2-SOL-MINT]] Mint with both mint and freeze authorities renounced (absent) passes."""
    raw = build_raw_mint(mint_auth=None, freeze_auth=None)
    res = decode_mint_account(raw, owner_program=SPL_TOKEN_PROGRAM_ID, config=config)
    assert res.passed is True
    assert res.reason is None


def test_solana_mint_authorities_not_renounced_reject_S2_SOL_MINT(config: AppConfig) -> None:
    """[[S2-SOL-MINT]] Presence of mint or freeze authority rejects as authority_not_renounced."""
    dummy_auth = Pubkey.from_string("11111111111111111111111111111111")

    # Mint authority present
    raw_mint_auth = build_raw_mint(mint_auth=dummy_auth, freeze_auth=None)
    res_mint = decode_mint_account(raw_mint_auth, owner_program=SPL_TOKEN_PROGRAM_ID, config=config)
    assert res_mint.passed is False
    assert res_mint.reason == Reason.authority_not_renounced

    # Freeze authority present
    raw_freeze_auth = build_raw_mint(mint_auth=None, freeze_auth=dummy_auth)
    res_freeze = decode_mint_account(
        raw_freeze_auth, owner_program=SPL_TOKEN_PROGRAM_ID, config=config
    )
    assert res_freeze.passed is False
    assert res_freeze.reason == Reason.authority_not_renounced


def test_solana_mint_malformed_layout_rejects_S2_SOL_MINT(config: AppConfig) -> None:
    """[[S2-SOL-MINT]] Malformed layout, invalid program owner or uninitialized mint
    rejects as data_unavailable.
    """
    # Shorter than 82 bytes
    short_data = bytes(50)
    res_short = decode_mint_account(short_data, owner_program=SPL_TOKEN_PROGRAM_ID, config=config)
    assert res_short.passed is False
    assert res_short.reason == Reason.data_unavailable

    # Uninitialized
    uninit_raw = build_raw_mint(is_initialized=False)
    res_uninit = decode_mint_account(uninit_raw, owner_program=SPL_TOKEN_PROGRAM_ID, config=config)
    assert res_uninit.passed is False
    assert res_uninit.reason == Reason.data_unavailable

    # Invalid program owner
    other_prog = Pubkey.from_string("11111111111111111111111111111111")
    res_prog = decode_mint_account(build_raw_mint(), owner_program=other_prog, config=config)
    assert res_prog.passed is False
    assert res_prog.reason == Reason.data_unavailable


def test_solana_token2022_denied_and_unknown_extensions_reject_S2_TOKEN2022(
    config: AppConfig,
) -> None:
    """[[S2-TOKEN2022]] Transfer hooks, permanent delegates, non-transferability
    or unknown extensions reject as token_2022_risk.
    """
    # Transfer Hook (ext type 12)
    hook_ext = struct.pack("<H H", 12, 32) + bytes(32)
    raw_hook = build_raw_mint(extensions=hook_ext)
    res_hook = decode_mint_account(raw_hook, owner_program=TOKEN_2022_PROGRAM_ID, config=config)
    assert res_hook.passed is False
    assert res_hook.reason == Reason.token_2022_risk

    # Permanent Delegate (ext type 11)
    delegate_ext = struct.pack("<H H", 11, 32) + bytes(32)
    raw_del = build_raw_mint(extensions=delegate_ext)
    res_del = decode_mint_account(raw_del, owner_program=TOKEN_2022_PROGRAM_ID, config=config)
    assert res_del.passed is False
    assert res_del.reason == Reason.token_2022_risk

    # Unknown extension (e.g. 99)
    unknown_ext = struct.pack("<H H", 99, 16) + bytes(16)
    raw_unk = build_raw_mint(extensions=unknown_ext)
    res_unk = decode_mint_account(raw_unk, owner_program=TOKEN_2022_PROGRAM_ID, config=config)
    assert res_unk.passed is False
    assert res_unk.reason == Reason.token_2022_risk


def test_solana_token2022_transfer_fee_rules_S2_TOKEN2022(config: AppConfig) -> None:
    """[[S2-TOKEN2022]] Transfer fee within limits passes;
    exceeding fee or retained authority rejects as token_2022_risk.
    """
    # Build transfer fee extension payload:
    # 0..32: authority (all zeros = None)
    # 32..64: withdraw authority (all zeros = None)
    # 64..72: withheld amount (0)
    # 72..88: older fee (epoch 0, max_fee 0, fee_bps)
    # 88..104: newer fee (epoch 0, max_fee 0, fee_bps)
    def build_fee_payload(fee_auth: bytes, fee_bps: int) -> bytes:
        p = bytearray()
        p += fee_auth  # 32 bytes
        p += bytes(32)  # 32 bytes
        p += struct.pack("<Q", 0)  # 8 bytes
        p += struct.pack("<Q Q H", 0, 0, fee_bps) + bytes(6)  # 24 bytes
        p += struct.pack("<Q Q H", 0, 0, fee_bps) + bytes(6)  # 24 bytes
        return bytes(p)

    # 1. Permitted fee <= 500 bps (e.g. 300 bps) and renounced authority -> passes
    clean_fee_payload = build_fee_payload(fee_auth=bytes(32), fee_bps=300)
    ext_clean = struct.pack("<H H", 1, len(clean_fee_payload)) + clean_fee_payload
    raw_clean = build_raw_mint(extensions=ext_clean)
    res_clean = decode_mint_account(raw_clean, owner_program=TOKEN_2022_PROGRAM_ID, config=config)
    assert res_clean.passed is True

    # 2. Exceeding fee > 500 bps (e.g. 600 bps) -> rejects
    high_fee_payload = build_fee_payload(fee_auth=bytes(32), fee_bps=600)
    ext_high = struct.pack("<H H", 1, len(high_fee_payload)) + high_fee_payload
    raw_high = build_raw_mint(extensions=ext_high)
    res_high = decode_mint_account(raw_high, owner_program=TOKEN_2022_PROGRAM_ID, config=config)
    assert res_high.passed is False
    assert res_high.reason == Reason.token_2022_risk

    # 3. Retained authority capable of changing fee -> rejects
    retained_auth = bytes(SPL_TOKEN_PROGRAM_ID)
    retained_payload = build_fee_payload(fee_auth=retained_auth, fee_bps=200)
    ext_retained = struct.pack("<H H", 1, len(retained_payload)) + retained_payload
    raw_retained = build_raw_mint(extensions=ext_retained)
    res_retained = decode_mint_account(
        raw_retained, owner_program=TOKEN_2022_PROGRAM_ID, config=config
    )
    assert res_retained.passed is False
    assert res_retained.reason == Reason.token_2022_risk


@pytest.mark.asyncio
async def test_solana_security_checker_rpc_fake_S2_SOL_MINT(config: AppConfig) -> None:
    """[[S2-SOL-MINT]] SolanaSecurityChecker queries RPC fake and decodes mint."""
    fake_rpc = AsyncMock()
    mint_bytes = build_raw_mint(mint_auth=None, freeze_auth=None)
    fake_rpc.get_account_info.return_value = {
        "data": mint_bytes,
        "owner": str(SPL_TOKEN_PROGRAM_ID),
    }

    checker = SolanaSecurityChecker(rpc_client=fake_rpc, config=config)
    res = await checker.check_mint("So11111111111111111111111111111111111111112")
    assert res.passed is True
    assert res.metrics["token_program"] == "spl_token"



