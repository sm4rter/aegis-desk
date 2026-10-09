#!/usr/bin/env python3
import argparse
import sys
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--json", action="store_true")
    _ = parser.parse_args()

    # Check that alignment and code reviews exist
    if not Path("reviews/alignment_review.md").exists():
        print("G11 Failure: Missing reviews/alignment_review.md")
        sys.exit(1)
    if not Path("reviews/code_review.md").exists():
        print("G11 Failure: Missing reviews/code_review.md")
        sys.exit(1)

    print("G11 pass")
    sys.exit(0)


if __name__ == "__main__":
    main()
