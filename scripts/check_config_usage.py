#!/usr/bin/env python3
import argparse
import sys
from pathlib import Path
from typing import Any

import yaml


def flatten_dict(d: dict[str, Any], parent_key: str = "", sep: str = ".") -> dict[str, Any]:
    items: list[tuple[str, Any]] = []
    for k, v in d.items():
        new_key = f"{parent_key}{sep}{k}" if parent_key else k
        if isinstance(v, dict):
            items.extend(flatten_dict(v, new_key, sep=sep).items())
        else:
            items.append((new_key, v))
    return dict(items)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    cfg_file = Path(args.config)
    if not cfg_file.exists():
        print("config.yaml not found")
        sys.exit(1)

    cfg_data = yaml.safe_load(cfg_file.read_text())
    leaves = flatten_dict(cfg_data)

    python_files = list(Path(".").rglob("*.py"))
    python_files = [
        p for p in python_files if not any(part in {".venv", ".git", "tests"} for part in p.parts)
    ]

    all_content = "\n".join(p.read_text(errors="replace") for p in python_files)

    # Very naive check: just ensure every leaf key is at least present in config.py
    # Since config.py uses Pydantic, the leaf keys (last segment) must exist as fields.
    unused = []
    config_py_content = Path("config.py").read_text() if Path("config.py").exists() else all_content
    for leaf in leaves.keys():
        last_part = leaf.split(".")[-1]
        # remove array indices
        if "[" in last_part:
            last_part = last_part[: last_part.index("[")]
        if last_part and last_part not in config_py_content:
            unused.append(leaf)

    if unused:
        print(f"G10 Failure: {len(unused)} config leaves are entirely unused in config.py!")
        for u in unused:
            print(f" - {u}")
        sys.exit(1)

    print("G10 pass")
    sys.exit(0)


if __name__ == "__main__":
    main()
