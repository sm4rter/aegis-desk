#!/usr/bin/env bash
set -euo pipefail

QUICK=0
for arg in "$@"; do
    if [ "$arg" == "--quick" ]; then
        QUICK=1
    fi
done

if [ -d ".venv" ]; then
    export PATH="$(pwd)/.venv/bin:$PATH"
fi

echo "=== AEGIS DESK VERIFICATION (QUICK=$QUICK) ==="

# 1. Placeholders
echo "--- Checking placeholders ---"
bash scripts/check_placeholders.sh

# 2. Ruff check
echo "--- Running ruff check ---"
ruff check .

if [ "$QUICK" -eq 1 ]; then
    # Quick mode: ruff + pytest -x -q + placeholders
    echo "--- Running pytest (quick) ---"
    pytest -x -q
    echo "=== Quick verification passed! ==="
    exit 0
fi

# Full mode
echo "--- Running ruff format check ---"
ruff format --check .

echo "--- Running mypy strict (non-test code) ---"
mypy --strict $(find . -maxdepth 2 -name "*.py" -not -path "*/tests/*" -not -path "*/scripts/*" -not -path "*/migration/*" -not -path "*/.venv/*" -not -path "*/logs/*")

echo "--- Checking secrets ---"
bash scripts/check_secrets.sh

echo "--- Checking requirement traceability ---"
python3 scripts/check_traceability.py

echo "--- Compiling python files ---"
python3 -m compileall -q -f $(find . -name "*.py" -not -path "*/.venv/*")

echo "--- Running pytest with coverage ---"
pytest -q --cov=. --cov-report=term-missing tests/

echo "=== Full verification passed! ==="
exit 0
