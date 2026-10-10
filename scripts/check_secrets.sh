#!/usr/bin/env bash
set -euo pipefail

# Scans git tree for potential committed keys or secrets
# Excludes .venv, .git, .mypy_cache, .pytest_cache

ERRORS=0

# Pattern 1: Raw 64-char hex private keys assigned in code
HEX_KEYS=$(grep -rE "0x[a-fA-F0-9]{64}" --exclude-dir=".git" --exclude-dir=".venv" --exclude-dir=".mypy_cache" --exclude-dir="__pycache__" --exclude-dir="tests" --exclude="*.log" . 2>/dev/null || true)
if [ -n "$HEX_KEYS" ]; then
    echo "ERROR: Potential 64-char hex private key found in non-test code:"
    echo "$HEX_KEYS"
    ERRORS=$((ERRORS + 1))
fi

# Pattern 2: Explicit assignment of API keys or private keys with non-dummy strings
SECRET_ASSIGNMENTS=$(grep -rEi "(api[_-]?key|private[_-]?key|secret)\s*=\s*['\"][0-9a-zA-Z]{32,}['\"]" \
    --exclude-dir=".git" --exclude-dir=".venv" --exclude-dir=".mypy_cache" --exclude-dir="__pycache__" --exclude-dir="tests" \
    --exclude="*.log" --exclude="*.example" . 2>/dev/null || true)
if [ -n "$SECRET_ASSIGNMENTS" ]; then
    echo "ERROR: Hardcoded secret assignment found:"
    echo "$SECRET_ASSIGNMENTS"
    ERRORS=$((ERRORS + 1))
fi

if [ "$ERRORS" -gt 0 ]; then
    echo "Secrets check FAILED with $ERRORS violation(s)."
    exit 1
fi

echo "Secrets check PASSED."
exit 0
