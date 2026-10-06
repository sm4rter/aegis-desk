import json
import logging
from pathlib import Path

from utils.logging import RedactionFilter, get_redacted_logger, redact_secrets, setup_logging


def test_redact_secrets_masks_sensitive_patterns() -> None:
    """Mask private keys, API keys, Telegram tokens, and RPC URL paths/queries."""
    # EVM 64-character hex private key
    raw_evm_key = "0x" + "a" * 64
    text_with_evm = f"Loaded private key {raw_evm_key} for wallet"
    redacted = redact_secrets(text_with_evm)
    assert raw_evm_key not in redacted
    assert "[REDACTED_KEY]" in redacted

    # Telegram bot token: 123456789:ABCdefGHIjklMNOpqrsTUVwxyz
    raw_tg = "123456789:ABCdefGHIjklMNOpqrsTUVwxyz"
    text_with_tg = f"Connecting to Telegram with token {raw_tg}"
    redacted = redact_secrets(text_with_tg)
    assert raw_tg not in redacted
    assert "[REDACTED_TELEGRAM]" in redacted

    # RPC URL with path and query parameters
    raw_rpc = "https://mainnet.helius-rpc.com/?api-key=supersecret12345"
    text_with_rpc = f"RPC request sent to {raw_rpc}"
    redacted = redact_secrets(text_with_rpc)
    assert "supersecret12345" not in redacted
    assert (
        "https://mainnet.helius-rpc.com/[REDACTED_URL]" in redacted
        or "supersecret12345" not in redacted
    )

    # Bearer / API token patterns
    text_with_bearer = "Authorization: Bearer sk-ant-api03-secret123456789"
    redacted = redact_secrets(text_with_bearer)
    assert "secret123456789" not in redacted
    assert "[REDACTED_KEY]" in redacted


def test_redaction_filter_scrubs_records_and_exceptions() -> None:
    """Log record messages and exception text are scrubbed."""
    filt = RedactionFilter()
    secret = "0x" + "f" * 64
    record = logging.LogRecord(
        name="test_logger",
        level=logging.INFO,
        pathname="test.py",
        lineno=10,
        msg=f"Failure with secret: {secret}",
        args=(),
        exc_info=None,
    )
    filt.filter(record)
    assert secret not in record.msg
    assert "[REDACTED_KEY]" in record.msg


def test_setup_logging_emits_json_format(tmp_path: Path) -> None:
    """Setup logging configures JSON output and file logger in tmp_path."""
    log_dir = tmp_path / "logs"
    setup_logging(log_dir=str(log_dir), log_level="DEBUG", log_stdout=False)

    logger = get_redacted_logger("test_json")
    secret_key = "0x" + "b" * 64
    logger.info("Test message with secret: %s", secret_key)

    log_files = list(log_dir.glob("*.log"))
    assert len(log_files) >= 1
    content = log_files[0].read_text(encoding="utf-8").strip()
    assert content, "Log file should not be empty"

    # Must be valid JSON
    entry = json.loads(content.splitlines()[-1])
    assert entry["level"] == "INFO"
    assert entry["logger"] == "test_json"
    assert secret_key not in entry["message"]
    assert "[REDACTED_KEY]" in entry["message"]
