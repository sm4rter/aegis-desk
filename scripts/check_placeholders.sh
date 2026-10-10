#!/usr/bin/env bash
set -euo pipefail

# Find all python files outside tests, scripts, migration, .venv, .mypy_cache
PY_FILES=$(find . -name "*.py" -not -path "*/tests/*" -not -path "*/scripts/*" -not -path "*/migration/*" -not -path "*/.venv/*" -not -path "*/.mypy_cache/*" -not -path "*/logs/*")

FORBIDDEN_WORDS=("TODO" "FIXME" "XXX" "simplified" "for brevity" "in production you would" "stub" "rest of the code" "left as an exercise")

ERRORS=0

for word in "${FORBIDDEN_WORDS[@]}"; do
    MATCHES=$(grep -rn "$word" $PY_FILES 2>/dev/null || true)
    if [ -n "$MATCHES" ]; then
        echo "ERROR: Found forbidden term '$word':"
        echo "$MATCHES"
        ERRORS=$((ERRORS + 1))
    fi
done

if [ "$ERRORS" -gt 0 ]; then
    echo "Placeholder check FAILED with $ERRORS violation(s)."
    exit 1
fi

echo "Placeholder check PASSED."
exit 0
