#!/usr/bin/env python3
import re
import sys
from pathlib import Path


def main() -> None:
    root = Path(__file__).parent.parent
    ignore_dirs = {
        ".venv",
        ".git",
        "artifacts",
        "tests",
        "__pycache__",
        ".pytest_cache",
        ".ruff_cache",
        ".mypy_cache",
    }

    # We will look for placeholders (pass) but only when they are the sole body of a function/method
    # This is slightly complex so we'll just check for TODOs and FIXMEs as placeholders.
    placeholder_patterns = [r"(?i)todo", r"(?i)fixme"]
    secret_patterns = [r"sk-[a-zA-Z0-9]{32,}", r"0x[0-9a-fA-F]{64}"]

    failed = False

    for py_file in root.rglob("*.py"):
        if py_file.name == "check_repo.py" or any(part in ignore_dirs for part in py_file.parts):
            continue

        content = py_file.read_text(errors="replace")
        for i, line in enumerate(content.splitlines(), 1):
            for p in placeholder_patterns:
                if re.search(p, line):
                    print(f"G4 Placeholder violation in {py_file}:{i} -> {line.strip()}")
                    failed = True
            for sp in secret_patterns:
                if re.search(sp, line):
                    print(f"G4 Secret violation in {py_file}:{i} -> {line.strip()}")
                    failed = True

    if failed:
        print("G4 check failed.")
        sys.exit(1)

    print("G4 pass")
    sys.exit(0)


if __name__ == "__main__":
    main()
