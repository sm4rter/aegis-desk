import json
import logging
import re
import sys
import time
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any

# Regex patterns for sensitive credentials
_HEX_KEY_PATTERN = re.compile(r"0x[0-9a-fA-F]{64}\b")
_TELEGRAM_TOKEN_PATTERN = re.compile(r"\b\d{8,12}:[A-Za-z0-9_-]{20,}\b")
_BEARER_OR_KEY_PATTERN = re.compile(
    r"(?i)\b(bearer\s+|api[_-]?key[\s=:]+|secret[\s=:]+|token[\s=:]+)([a-zA-Z0-9_\-\.]{12,})"
)
_URL_PATH_QUERY_PATTERN = re.compile(
    r"(https?://[a-zA-Z0-9.\-]+)(/[a-zA-Z0-9_.\-~%!$&'()*+,;=:@/?]*\?[a-zA-Z0-9_.\-~%!$&'()*+,;=:@/?]*|/[a-zA-Z0-9_.\-~%!$&'()*+,;=:@/]+)"
)


def redact_secrets(text: str) -> str:
    """Mask private keys, API keys, Telegram tokens, and RPC URL paths/queries per [[F-REDACT]]."""
    if not isinstance(text, str):
        return text

    # Redact EVM 64-hex private keys
    text = _HEX_KEY_PATTERN.sub("[REDACTED_KEY]", text)

    # Redact Telegram bot tokens
    text = _TELEGRAM_TOKEN_PATTERN.sub("[REDACTED_TELEGRAM]", text)

    # Redact Bearer / API keys
    text = _BEARER_OR_KEY_PATTERN.sub(r"\1[REDACTED_KEY]", text)

    # Redact RPC URLs that have paths or query parameters
    text = _URL_PATH_QUERY_PATTERN.sub(r"\1/[REDACTED_URL]", text)

    return text


class RedactionFilter(logging.Filter):
    """Filter that scrubs secrets from log record messages and exception information."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = redact_secrets(record.msg)
        if record.args:
            if isinstance(record.args, dict):
                record.args = {
                    k: redact_secrets(v) if isinstance(v, str) else v
                    for k, v in record.args.items()
                }
            elif isinstance(record.args, tuple):
                record.args = tuple(
                    redact_secrets(a) if isinstance(a, str) else a for a in record.args
                )
        if record.exc_text:
            record.exc_text = redact_secrets(record.exc_text)
        return True


class JSONFormatter(logging.Formatter):
    """Formats log records as JSON lines."""

    def format(self, record: logging.LogRecord) -> str:
        record_dict: dict[str, Any] = {
            "timestamp": int(record.created) if hasattr(record, "created") else int(time.time()),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "module": record.module,
            "lineno": record.lineno,
        }
        if record.exc_info:
            record_dict["exc_info"] = redact_secrets(self.formatException(record.exc_info))
        return json.dumps(record_dict)


def setup_logging(
    log_dir: str = "logs",
    log_level: str = "INFO",
    log_stdout: bool = True,
    max_bytes: int = 10 * 1024 * 1024,
    backup_count: int = 5,
) -> logging.Logger:
    """Setup root/aegis logger with JSON formatting, rotation and secret redaction."""
    log_path = Path(log_dir)
    log_path.mkdir(parents=True, exist_ok=True)

    root = logging.getLogger()
    root.setLevel(getattr(logging, log_level.upper(), logging.INFO))
    root.handlers.clear()

    redaction_filter = RedactionFilter()
    formatter = JSONFormatter()

    if log_stdout:
        stdout_handler = logging.StreamHandler(sys.stdout)
        stdout_handler.addFilter(redaction_filter)
        stdout_handler.setFormatter(formatter)
        root.addHandler(stdout_handler)

    file_handler = RotatingFileHandler(
        log_path / "aegis.log",
        maxBytes=max_bytes,
        backupCount=backup_count,
        encoding="utf-8",
    )
    file_handler.addFilter(redaction_filter)
    file_handler.setFormatter(formatter)
    root.addHandler(file_handler)

    return root


def get_redacted_logger(name: str) -> logging.Logger:
    """Get a named logger."""
    return logging.getLogger(name)
