#!/usr/bin/env python3
"""Fail unless every requirement ID in the v2 brief has exactly one valid row in the gap matrix."""
from __future__ import annotations

import csv
import re
import sys
from collections import Counter
from pathlib import Path

ID_RE = re.compile(r"\[((?:GEN|DB|S[0-6]|RISK|CB|TG|ERR)-\d{2})\]")
COLUMNS = [
    "id", "status", "severity", "legacy_file", "legacy_lines", "evidence",
    "action", "v2_target", "milestone", "closed_by", "notes",
]
STATUS = {"MATCH", "PARTIAL", "DIVERGENT", "MISSING"}
SEVERITY = {"P0", "P1", "P2"}
ALLOWED_ACTIONS = {
    "MATCH": {"keep"},
    "PARTIAL": {"modify", "rewrite"},
    "DIVERGENT": {"modify", "rewrite"},
    "MISSING": {"add"},
}
MILESTONE_RE = re.compile(r"^M(?:[0-9]|1[0-3])$")


def check(brief_path: str, matrix_path: str, final: bool) -> int:
    brief_ids = set(ID_RE.findall(Path(brief_path).read_text(encoding="utf-8")))
    with open(matrix_path, encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        absent = [c for c in COLUMNS if c not in (reader.fieldnames or [])]
        if absent:
            print(f"ERROR: missing columns: {absent}")
            return 1
        rows = list(reader)

    errors: list[str] = []
    counts = Counter(r["id"].strip() for r in rows)
    for rid in sorted(brief_ids - counts.keys()):
        errors.append(f"{rid}: no row in the matrix")
    for rid in sorted(counts.keys() - brief_ids):
        errors.append(f"{rid}: not a requirement ID in the brief")
    for rid, n in sorted(counts.items()):
        if n > 1:
            errors.append(f"{rid}: {n} rows (exactly one required)")

    for r in rows:
        rid = r["id"].strip()
        status = r["status"].strip()
        if status not in STATUS:
            errors.append(f"{rid}: status {status!r} not in {sorted(STATUS)}")
            continue
        if r["severity"].strip() not in SEVERITY:
            errors.append(f"{rid}: severity must be one of {sorted(SEVERITY)}")
        if r["action"].strip() not in ALLOWED_ACTIONS[status]:
            errors.append(f"{rid}: action {r['action']!r} invalid for status {status}")
        if not MILESTONE_RE.match(r["milestone"].strip()):
            errors.append(f"{rid}: milestone must be M0..M13")
        if not r["evidence"].strip():
            errors.append(f"{rid}: evidence is empty")
        if status != "MISSING" and not (r["legacy_file"].strip() and r["legacy_lines"].strip()):
            errors.append(f"{rid}: legacy_file and legacy_lines are required unless MISSING")
        if final and status != "MATCH":
            closed = r["closed_by"].strip()
            if not closed:
                errors.append(f"{rid}: closed_by is empty (--final)")
            elif not Path(closed.split("::")[0]).exists():
                errors.append(f"{rid}: closed_by path does not exist: {closed}")

    by_status = Counter(r["status"].strip() for r in rows)
    by_sev = Counter(r["severity"].strip() for r in rows)
    print(f"IDs in brief: {len(brief_ids)} | rows: {len(rows)}")
    print("status:", dict(by_status), "| severity:", dict(by_sev))
    for e in errors:
        print("ERROR:", e)
    return 1 if errors else 0


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if a != "--final"]
    if len(args) != 2:
        print("usage: check_gap_matrix.py BRIEF.md gap_matrix.csv [--final]")
        sys.exit(2)
    sys.exit(check(args[0], args[1], "--final" in sys.argv))
