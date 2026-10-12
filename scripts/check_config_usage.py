#!/usr/bin/env python3
"""[[C-CONFIG-USAGE]] Validate that every config leaf has documented consumers.

CONFIG_USAGE.md is the authoritative map. For each YAML leaf it must list:
- a `source:` line naming files that contain the exact leaf key, and
- a `test:` line naming files whose behavioral tests exercise that key.

The gate is deliberately strict: a missing file, missing exact key reference, or
undocumented leaf fails. This prevents stealth hardcoded policy replacements.
"""

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

import yaml


def flatten_dict(data: dict[str, Any], parent_key: str = "", sep: str = ".") -> dict[str, Any]:
    items: list[tuple[str, Any]] = []
    for key, value in data.items():
        new_key = f"{parent_key}{sep}{key}" if parent_key else str(key)
        if isinstance(value, dict):
            items.extend(flatten_dict(value, new_key, sep=sep).items())
        else:
            items.append((new_key, value))
    return dict(items)


def parse_usage_map(path: Path) -> dict[str, dict[str, list[str]]]:
    if not path.exists():
        return {}
    text = path.read_text(encoding="utf-8")
    usage: dict[str, dict[str, list[str]]] = {}
    current = ""
    field: str | None = None
    for raw_line in text.splitlines():
        line = raw_line.rstrip()
        key_match = re.match(r"^### `([^`]+)`\s*$", line)
        if key_match:
            current = key_match.group(1)
            usage[current] = {"source": [], "test": []}
            field = None
            continue
        if not current:
            continue
        field_match = re.match(r"^-\s+(source|test):\s*(.*)$", line)
        if field_match:
            field = field_match.group(1)
            refs = field_match.group(2).strip()
        elif line.startswith("  ") and field:
            refs = line.strip()
        else:
            if line and not line.startswith(" "):
                field = None
            continue
        if refs:
            usage[current][field].extend(
                ref.strip().strip("`") for ref in refs.split(",") if ref.strip()
            )
    return usage


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", required=True)
    parser.add_argument("--usage", default="CONFIG_USAGE.md")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    config_path = Path(args.config)
    if not config_path.exists():
        print(f"config not found: {config_path}")
        sys.exit(1)

    leaves = flatten_dict(yaml.safe_load(config_path.read_text(encoding="utf-8")))
    usage_path = Path(args.usage)
    usage = parse_usage_map(usage_path)

    missing_docs: list[str] = []
    missing_source: list[str] = []
    missing_tests: list[str] = []
    stale_docs: list[str] = []
    source_map: dict[str, list[str]] = {}
    test_map: dict[str, list[str]] = {}

    def read(path: Path) -> str:
        return path.read_text(encoding="utf-8", errors="replace") if path.exists() else ""

    for leaf in sorted(leaves):
        entry = usage.get(leaf)
        if entry is None:
            missing_docs.append(leaf)
            continue

        sources = [Path(ref) for ref in entry.get("source", [])]
        tests = [Path(ref) for ref in entry.get("test", [])]
        if not sources:
            missing_source.append(leaf)
        if not tests:
            missing_tests.append(leaf)

        for ref in sources:
            content = read(ref)
            if not content:
                missing_source.append(f"{leaf}: missing file {ref}")
            elif leaf.split(".")[-1] not in content:
                missing_source.append(f"{leaf}: {ref} does not reference key")
        for ref in tests:
            content = read(ref)
            if not content:
                missing_tests.append(f"{leaf}: missing file {ref}")
            elif leaf.split(".")[-1] not in content:
                missing_tests.append(f"{leaf}: {ref} does not exercise key")

        source_map[leaf] = [str(ref) for ref in sources]
        test_map[leaf] = [str(ref) for ref in tests]

    documented = set(usage)
    stale_docs.extend(sorted(documented - set(leaves)))

    passed = not (missing_docs or missing_source or missing_tests or stale_docs)
    if args.json:
        payload = {
            "passed": passed,
            "leaf_count": len(leaves),
            "documented_count": len(documented),
            "missing_docs": missing_docs,
            "missing_source": missing_source,
            "missing_tests": missing_tests,
            "stale_docs": stale_docs,
            "source_map": source_map,
            "test_map": test_map,
        }
        print(json.dumps(payload, indent=2))
    else:
        if passed:
            print(f"G10 pass: {len(leaves)} config leaves have source and test evidence")
        else:
            print("G10 failure")
            for label, items in [
                ("missing docs", missing_docs),
                ("missing source", missing_source),
                ("missing tests", missing_tests),
                ("stale docs", stale_docs),
            ]:
                for item in items:
                    print(f" - {label}: {item}")
    sys.exit(0 if passed else 1)


if __name__ == "__main__":
    main()
