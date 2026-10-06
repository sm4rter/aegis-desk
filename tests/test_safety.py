import hashlib
import json
from pathlib import Path

import pytest
from eth_account import Account
from solders.keypair import Keypair


def test_socket_guard_blocks_external_connection() -> None:
    """Verify default-deny socket guard blocks non-local network access."""
    import socket

    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    with pytest.raises(RuntimeError, match="Build-time tests are offline"):
        s.connect(("8.8.8.8", 53))


def test_throwaway_keys_generation() -> None:
    """Verify test-time keys are generated via throwaway generators and never real files."""
    sol_kp = Keypair()
    assert len(bytes(sol_kp.pubkey())) == 32

    evm_acct = Account.create()
    assert evm_acct.address.startswith("0x")
    assert len(evm_acct.address) == 42


def test_env_example_has_no_secrets() -> None:
    """Verify .env.example contains only empty values,
    with the sole exception of PAPER_TRADING=true.
    """
    env_example = Path(".env.example").read_text(encoding="utf-8")
    for line in env_example.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        assert "=" in line, f"Malformed line: {line}"
        k, v = line.split("=", 1)
        if k == "PAPER_TRADING":
            assert v == "true"
        else:
            assert v == "", f"Secret/value leaked in .env.example for key {k}: {v}"


def test_source_manifest_hashes_match() -> None:
    """Verify original and canonical sources match recorded SHA256 hashes byte-for-byte."""
    manifest = json.loads(Path("SOURCE_MANIFEST.json").read_text(encoding="utf-8"))
    for src in manifest.get("sources", []):
        copy_path = Path(src["copy"])
        assert copy_path.exists(), f"Source file missing: {copy_path}"
        actual_hash = hashlib.sha256(copy_path.read_bytes()).hexdigest()
        assert actual_hash == src["sha256"], f"Hash mismatch for {copy_path}"

    canonical_path = Path(manifest["canonical_spec"])
    assert canonical_path.exists()
    actual_canonical = hashlib.sha256(canonical_path.read_bytes()).hexdigest()
    assert actual_canonical == manifest["canonical_sha256"]
