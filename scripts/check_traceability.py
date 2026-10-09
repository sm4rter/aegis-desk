#!/usr/bin/env python3
import argparse
import re
import sys
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--spec")
    parser.add_argument("--junit")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    spec_path = Path(args.spec)
    if not spec_path.exists():
        print("SPEC.md not found")
        sys.exit(1)

    spec_text = spec_path.read_text(errors="replace")
    markers = set(re.findall(r"\[\[([A-Z0-9-]+)\]\]", spec_text))

    if not markers:
        print("No markers found in SPEC.md")
        sys.exit(1)

    # parse test files
    tests_dir = Path("tests")
    covered = set()
    for tf in tests_dir.rglob("test_*.py"):
        content = tf.read_text(errors="replace")
        for m in markers:
            if f"[[{m}]]" in content:
                covered.add(m)

    missing = markers - covered
    if missing:
        print(f"G9 Traceability Failure: {len(missing)} markers not covered in tests.")
        for m in sorted(missing):
            print(f" - {m}")
        sys.exit(1)

    print(f"G9 pass: All {len(markers)} markers traced.")
    sys.exit(0)


if __name__ == "__main__":
    main()
