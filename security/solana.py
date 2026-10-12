"""Solana on-chain security adapters per SPEC §§7.4."""

import struct
from typing import Any

from solders.pubkey import Pubkey

from config import AppConfig
from models.contracts import CheckResult, Reason

SPL_TOKEN_PROGRAM_ID = Pubkey.from_string("TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA")
TOKEN_2022_PROGRAM_ID = Pubkey.from_string("TokenzQdBNbLqP5VEhdkAS6EPFLC1PHnBqCXEpPxuEb")

# Extension type constants for Token-2022
EXT_UNINITIALIZED = 0
EXT_TRANSFER_FEE_CONFIG = 1
EXT_TRANSFER_FEE_AMOUNT = 2
EXT_MINT_CLOSE_AUTHORITY = 3
EXT_CONFIDENTIAL_TRANSFER_MINT = 4
EXT_DEFAULT_ACCOUNT_STATE = 5
EXT_IMMUTABLE_OWNER = 6
EXT_MEMO_TRANSFER = 7
EXT_NON_TRANSFERABLE = 8
EXT_INTEREST_BEARING_CONFIG = 9
EXT_CPI_GUARD = 10
EXT_PERMANENT_DELEGATE = 11
EXT_TRANSFER_HOOK = 12
EXT_CONFIDENTIAL_TRANSFER_FEE = 13
EXT_METADATA_POINTER = 18
EXT_TOKEN_METADATA = 19

# Denied extensions per [[S2-TOKEN2022]]
DENIED_EXTENSIONS: set[int] = {
    EXT_TRANSFER_HOOK,
    EXT_PERMANENT_DELEGATE,
    EXT_NON_TRANSFERABLE,
    EXT_DEFAULT_ACCOUNT_STATE,
    EXT_CONFIDENTIAL_TRANSFER_MINT,
    EXT_CONFIDENTIAL_TRANSFER_FEE,
}

KNOWN_EXTENSIONS: set[int] = {
    EXT_UNINITIALIZED,
    EXT_TRANSFER_FEE_CONFIG,
    EXT_TRANSFER_FEE_AMOUNT,
    EXT_MINT_CLOSE_AUTHORITY,
    EXT_CONFIDENTIAL_TRANSFER_MINT,
    EXT_DEFAULT_ACCOUNT_STATE,
    EXT_IMMUTABLE_OWNER,
    EXT_MEMO_TRANSFER,
    EXT_NON_TRANSFERABLE,
    EXT_INTEREST_BEARING_CONFIG,
    EXT_CPI_GUARD,
    EXT_PERMANENT_DELEGATE,
    EXT_TRANSFER_HOOK,
    EXT_CONFIDENTIAL_TRANSFER_FEE,
    EXT_METADATA_POINTER,
    EXT_TOKEN_METADATA,
}


# Known AMM program authorities for Solana safety checks [[S2-SOL-KNOWN-AMM]]
KNOWN_AMM_AUTHORITIES: set[str] = {
    "675kPX9MHTjS2zt1qfr1NYHuzeLXfQM9H24wFSUt1Mp8",  # Raydium AMM
    "whirLbMiicVdio4qvUfM5KAg6Ct8VwpYzGff3uctyCc",  # Orca Whirlpool
    "CAMMCzo5YL8w4VFF8KVHrK22GGUsp5VTaW7grrKgrWqK",  # Raydium CLMM
    "Eo7WjKq67rjJQSZxS6z3YkapzY3eMj6Xy8X5EQVn5UaB",  # Meteora pools
    "LBUZKhRxPF3XUpBCjp4YzTKgLccjZhTSDM9YuVaPwxo",  # Meteora DLMM
    "JUP6LkbZbjS1jKKwapdHNy74zcZ3tLUZoi5QNyVTaV4",  # Jupiter v6
    "6FJon3QE27qgPVggARueB22hLvoh22VzJpXv4rBEoSLF",  # Pump.fun
    "pAMMBay6oceH9fJKBRHGP5D4bD4sWpmSwMn52FMfXEA",  # PumpSwap
}


def decode_mint_account(
    data: bytes,
    owner_program: Pubkey,
    config: AppConfig,
) -> CheckResult:
    """Decode an SPL or Token-2022 mint account per [[S2-SOL-MINT]] and [[S2-TOKEN2022]]."""
    if owner_program not in (SPL_TOKEN_PROGRAM_ID, TOKEN_2022_PROGRAM_ID):
        return CheckResult(
            passed=False,
            reason=Reason.data_unavailable,
            metrics={"owner_program": str(owner_program)},
        )

    if len(data) < 82:
        return CheckResult(
            passed=False,
            reason=Reason.data_unavailable,
            metrics={"data_len": len(data), "expected_min": 82},
        )

    # Unpack 82-byte base mint layout
    mint_auth_opt = struct.unpack_from("<I", data, 0)[0]
    supply, decimals, is_initialized = struct.unpack_from("<Q B ?", data, 36)
    freeze_auth_opt = struct.unpack_from("<I", data, 46)[0]

    if not is_initialized:
        return CheckResult(
            passed=False,
            reason=Reason.data_unavailable,
            metrics={"is_initialized": False},
        )

    # [[S2-SOL-MINT]] Require both mint and freeze authorities to be absent
    if mint_auth_opt != 0 or freeze_auth_opt != 0:
        return CheckResult(
            passed=False,
            reason=Reason.authority_not_renounced,
            metrics={
                "mint_authority_present": mint_auth_opt != 0,
                "freeze_authority_present": freeze_auth_opt != 0,
            },
        )

    # [[S2-TOKEN2022]]
    if owner_program == TOKEN_2022_PROGRAM_ID and len(data) > 82:
        # TLV extensions begin after base mint (82 bytes) or optional padding
        ext_res = decode_token_2022_extensions(data[82:], config)
        if not ext_res.passed:
            return ext_res

    program_name = "token_2022" if owner_program == TOKEN_2022_PROGRAM_ID else "spl_token"
    return CheckResult(
        passed=True,
        metrics={
            "supply": supply,
            "decimals": decimals,
            "token_program": program_name,
        },
    )


def decode_token_2022_extensions(ext_data: bytes, config: AppConfig) -> CheckResult:
    """Decode and validate Token-2022 extensions per [[S2-TOKEN2022]]."""
    # Token-2022 mints pad the base layout to 165 bytes, then an account-type byte (1 = mint),
    # then TLV entries. Unpadded data is read from the start.
    offset = 0
    if len(ext_data) >= 84 and ext_data[:83] == bytes(83) and ext_data[83] == 1:
        offset = 84

    while offset + 4 <= len(ext_data):
        ext_type, ext_len = struct.unpack_from("<H H", ext_data, offset)
        offset += 4

        if offset + ext_len > len(ext_data):
            return CheckResult(
                passed=False,
                reason=Reason.token_2022_risk,
                metrics={"malformed_tlv_length": ext_len},
            )

        payload = ext_data[offset : offset + ext_len]
        offset += ext_len

        # Denied extensions
        if ext_type in DENIED_EXTENSIONS:
            return CheckResult(
                passed=False,
                reason=Reason.token_2022_risk,
                metrics={"denied_extension_type": ext_type},
            )

        # Unknown extensions reject per [[S2-TOKEN2022]]
        if ext_type not in KNOWN_EXTENSIONS:
            return CheckResult(
                passed=False,
                reason=Reason.token_2022_risk,
                metrics={"unknown_extension_type": ext_type},
            )

        # TransferFeeConfig
        if ext_type == EXT_TRANSFER_FEE_CONFIG:
            # Layout of TransferFeeConfig:
            # transfer_fee_config_authority: Optional NonZero Pubkey (32 bytes)
            # withdraw_withheld_authority: 32 bytes Pubkey
            # withheld_amount: u64 (8 bytes)
            # older_transfer_fee: (epoch: u64, max_fee: u64, fee_bps: u16)
            # newer_transfer_fee: (epoch: u64, max_fee: u64, fee_bps: u16)
            fee_res = _validate_transfer_fee_config(payload, config)
            if not fee_res.passed:
                return fee_res

    return CheckResult(passed=True)


def _validate_transfer_fee_config(payload: bytes, config: AppConfig) -> CheckResult:
    """Validate TransferFeeConfig extension per [[S2-TOKEN2022]]."""
    # TransferFeeConfig structure in SPL Token-2022:
    # 0..32: transfer_fee_config_authority (Pubkey: 32 bytes, all zeros means None)
    # 32..64: withdraw_withheld_authority (Pubkey: 32 bytes, all zeros means None)
    # 64..72: withheld_amount (u64)
    # 72..88: older_transfer_fee (epoch: u64, max_fee: u64, fee_bps: u16)
    # 88..104: newer_transfer_fee (epoch: u64, max_fee: u64, fee_bps: u16)
    if len(payload) < 104:
        return CheckResult(passed=False, reason=Reason.token_2022_risk)

    transfer_fee_auth = payload[:32]
    # If transfer fee authority is retained (not zero/renounced), authority can raise fees:
    if transfer_fee_auth != bytes(32):
        return CheckResult(
            passed=False,
            reason=Reason.token_2022_risk,
            metrics={"retained_transfer_fee_authority": True},
        )

    # Older fee_bps at offset 72 + 8 + 8 = 88; newer fee_bps at offset 88 + 8 + 8 = 104:
    older_fee_bps = struct.unpack_from("<H", payload, 88)[0]
    newer_fee_bps = struct.unpack_from("<H", payload, 104)[0]

    max_allowed = config.filters.token2022.max_transfer_fee_bps
    if older_fee_bps > max_allowed or newer_fee_bps > max_allowed:
        return CheckResult(
            passed=False,
            reason=Reason.token_2022_risk,
            metrics={
                "older_fee_bps": older_fee_bps,
                "newer_fee_bps": newer_fee_bps,
                "max_allowed": max_allowed,
            },
        )

    return CheckResult(passed=True)


class SolanaSecurityChecker:
    """Solana on-chain token security checker."""

    def __init__(self, rpc_client: Any, config: AppConfig) -> None:
        self.rpc = rpc_client
        self.config = config

    def known_amm_authorities(self) -> set[str]:
        configured = getattr(self.config.execution.solana, "known_amm_authorities", [])
        return KNOWN_AMM_AUTHORITIES.union(configured)

    def is_known_amm(self, authority: str) -> bool:
        return authority in self.known_amm_authorities()

    async def check_mint(self, mint_pubkey: str) -> CheckResult:
        """Fetch and decode mint account on-chain."""
        try:
            account_info = await self.rpc.get_account_info(mint_pubkey)
        except Exception:
            return CheckResult(passed=False, reason=Reason.data_unavailable, transient=True)
        if not account_info or "data" not in account_info:
            return CheckResult(passed=False, reason=Reason.data_unavailable, transient=True)

        data = account_info["data"]
        owner_program = Pubkey.from_string(account_info["owner"])
        return decode_mint_account(data, owner_program, self.config)
