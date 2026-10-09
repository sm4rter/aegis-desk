# PROJECT AEGIS — v1 → v2 MIGRATION BRIEF

For Google Antigravity running Claude Sonnet 5.5. Edit the three lines below, then paste this whole file as the first message. Put the v2 brief (`hermes_aegis_prompt.md`) in the workspace first.

```text
LEGACY_PATH = .                 # where the earlier version lives (default: current workspace root)
BRIEF_PATH  = docs/BRIEF.md     # the v2 brief. Copy hermes_aegis_prompt.md here if it is not there yet
MODE        = AUTONOMOUS        # AUTONOMOUS: carry on after the plan is written
                                # REVIEW_GATE: stop after Phase 3 and wait for me to reply "approved"
```

---

## 0. MISSION

You are a senior engineer migrating an existing earlier version of the Aegis trading desk (the "legacy" code) to the v2 specification in `BRIEF_PATH`. The v2 brief is the target. The legacy code is the starting point and may not match the layout, naming or behavior the brief describes, so assume nothing.

Work in this order and never skip a phase: **understand, review, gap-analyse, plan, migrate, prove parity, hand over.** No legacy code is changed until the gap analysis is complete and `check_gap_matrix.py` (Appendix A) exits 0.

The v2 brief's operating contract (§1), domain traps (§2) and requirement IDs (like `[S2-04]`) apply to this migration unchanged: no placeholders, evidence before claims, fail closed, paper trading by default, secrets never printed. This document adds migration rules. If the two conflict, the safer rule wins. The brief's milestones M0 to M13 and their gates still apply, with these remaps: **M0 = Phases 0 to 3 below**, and "write" in M1 to M13 means "keep, modify or rewrite according to the gap matrix".

If your workspace offers a planning mode and artifacts (task list, implementation plan, walkthrough), use them to mirror the files below. The files under `migration/` stay the source of truth because they survive a context reset.

---

## 1. MIGRATION RULES (non-negotiable)

1. **Autonomy.** Do not ask questions or request confirmation. Decide, log one line in `DECISIONS.md`, continue. The only exceptions: (a) the v2 brief cannot be found anywhere in the workspace, ask once; (b) `MODE = REVIEW_GATE`, stop only after Phase 3.
2. **Never touch real money or real data.** No real keys, no broadcasting, no writes to the production database. Work on copies. Open any live DB read-only (`file:<path>?mode=ro`) or copy it first (checkpoint the WAL before copying).
3. **Read before judging.** Read every legacy source file in full. A verdict based on a file name, a docstring or a comment is invalid.
4. **Evidence for every verdict.** Cite `file:line` plus either a passing test or the output of a command you ran. "Looks right" is not evidence. If you cannot tell, resolve it by running the code or writing a probe. `UNVERIFIED` is not an allowed final status.
5. **Scope discipline.** Every changed hunk must trace to a gap-matrix row, a defect row, or a test. A new finding gets a row first, then a fix. No drive-by refactors.
6. **Brief wins on numbers, safer wins on structure.** For numeric thresholds, the brief's default wins and the legacy value is recorded in `migration/CONFIG_MAP.md` so the operator can restore it. For logic and structure, if the legacy behavior is demonstrably safer than the brief, keep it, log it in `DECISIONS.md`, and list it as a deviation in the final report.
7. **Secrets.** If you find keys, tokens or private keys in legacy code, config, the DB or git history, record the location (never the value) in `migration/SECURITY_FINDINGS.md`, remove them from the v2 tree, and tell the operator to rotate them. Redact secrets in every report.
8. **Rollback must always work.** Tag and back up before the first change. Never rewrite git history.
9. **Resumability.** Your memory can be reset. After every phase or milestone update `PROGRESS.md`. At the start of any session read `PROGRESS.md`, `DECISIONS.md`, `BLOCKERS.md`, `migration/*` and the brief, then continue from the recorded next action.
10. **Do not stop early.** Status lines are fine, but each must be followed immediately by the next tool call. Finish only when §10 (Definition of Done) is met with command output as evidence.

---

## 2. PHASE MAP

| Phase | Name | Output files (under `migration/`) | Gate to leave the phase |
|---|---|---|---|
| 0 | Preflight and snapshot | `PROGRESS.md` updated | tag, backup and branch exist; brief located |
| 1 | Inventory (read-only) | `01_INVENTORY.md` | baseline results recorded |
| 2 | Review and gap analysis | `gap_matrix.csv`, `defects.csv`, `legacy_extras.csv`, `02_GAP_ANALYSIS.md` | `check_gap_matrix.py` exits 0 |
| 3 | Migration plan | `03_MIGRATION_PLAN.md`, `CONFIG_MAP.md`, `BEHAVIOR_CHANGES.md` | plan covers every non-MATCH row; v2 tooling installed |
| 4 | Implementation | code, tests, `gap_matrix.csv` `closed_by` column | brief gates M1 to M13 green |
| 5 | Data migration and parity | `scripts/migrate_db_v1_to_v2.py`, `05_PARITY_REPORT.md` | zero unexplained differences |
| 6 | Handover | `CUTOVER.md`, `ROLLBACK.md`, final report | §10 met |

---

## 3. PHASE 0: PREFLIGHT AND SNAPSHOT

1. Locate the legacy tree (`LEGACY_PATH`) and the v2 brief (`BRIEF_PATH`). If the brief is missing, search the workspace for `hermes_aegis_prompt.md` or a file titled "PROJECT AEGIS — AUTONOMOUS BUILD BRIEF"; copy it to `docs/BRIEF.md`.
2. Snapshot: if there is no git repo, `git init` and commit everything as the baseline. Then `git tag pre-v2-baseline`, and make a compressed backup one level above the project (`aegis_legacy_backup_<timestamp>.tar.gz`). Exclude `.env` and any `*.db` from the commit; include them in the tarball only if they are already inside the project.
3. Create the branch `v2-migration` from the tag. Create `migration/`, `PROGRESS.md`, `DECISIONS.md`, `BLOCKERS.md`.
4. Create a clean virtualenv for the legacy code and install its declared dependencies. Record any failure; a legacy tree that does not install is itself a finding.
5. Make a read-only copy of the legacy source for parity testing later: `git worktree add ../aegis_legacy pre-v2-baseline` (or a plain copy).

---

## 4. PHASE 1: INVENTORY (read-only, no code changes)

Write `migration/01_INVENTORY.md` containing:

- **Structure:** file tree with lines of code per module, entry points, how the system is started, how it is configured.
- **Dependencies:** declared versus actually imported; version pins or floors.
- **Configuration:** every config key and environment variable, with its default and where it is read.
- **Database:** the real schema (from the code and, if a DB copy exists, from `sqlite3 .schema`), `PRAGMA user_version`, journal mode, row counts per table, whether an `active_position` row exists, and for `trade_history` the count, win rate and total PnL as a before-state baseline.
- **External services:** every URL, host and API the legacy code calls. Flag any that the v2 brief lists as wrong or legacy (the Jupiter v6 quote host, the Jito `.io` host) and any deprecated endpoint you can confirm from the official docs.
- **Tests and tooling baseline:** run the existing tests and record pass, fail and skip counts. Record `ruff` and `mypy` error counts if they run. Record whether the legacy starts in paper mode (`--help`, a dry run).
- **Secrets scan:** locations only, per rule 7.
- **Legacy extras seed:** features that exist in legacy but are not in the brief.

---

## 5. PHASE 2: REVIEW AND GAP ANALYSIS

### 5.1 The gap matrix (`migration/gap_matrix.csv`)

One row per requirement ID in the brief, in brief order, exactly one row per ID. Columns:

```text
id,status,severity,legacy_file,legacy_lines,evidence,action,v2_target,milestone,closed_by,notes
```

| Field | Allowed values and meaning |
|---|---|
| status | `MATCH` legacy behavior already satisfies the ID, verified. `PARTIAL` exists but differs; say how in notes. `DIVERGENT` contradicts the brief. `MISSING` not present; `evidence` states what you searched for. |
| severity | `P0` capital at risk or safety control missing or fail-open. `P1` wrong or unreliable behavior. `P2` quality, docs or tooling. |
| action | `keep` (MATCH only), `modify` (PARTIAL or DIVERGENT), `rewrite` (PARTIAL or DIVERGENT where patching is unsafe), `add` (MISSING only). |
| milestone | The brief milestone that closes it, `M0` to `M13`. |
| closed_by | Left empty in Phase 2. In Phase 4, the test path or commit that closed a non-MATCH row. |

Method: go ID by ID. Do not judge from reading alone where a probe is cheap. Write throwaway probes under `migration/probes/` and keep them, because they become characterization tests. Examples: feed boundary values to the legacy filters (just below, at, just above each threshold); run 50 concurrent position inserts on a DB copy; replay the price paths in brief §8 through the legacy stop logic; call the legacy composite score with a strong candidate and check whether it can ever reach the threshold; feed the LLM judge a malformed or injected payload using a stub client.

### 5.2 Defect review (`migration/defects.csv`)

Columns: `id,severity,file,lines,description,fix_milestone,status`. Review the legacy code for problems the brief does not name by ID. Check at least:

- filters or security checks that fail open (a missing or null field passing)
- float equality or float money math
- blocking calls inside async code (sync HTTP, sync SQLite, `time.sleep`)
- naive or local-time datetimes
- bare `except`, swallowed exceptions, `CancelledError` not re-raised
- unbounded retries, retry without jitter, no per-host rate limiting
- position or state changes not in one transaction; races around the single-position lock
- partial sells or exits that could run twice after a restart
- an exit path that gives up after one failed attempt
- trusting the LLM's own `pass_verdict`; untrusted token text placed in prompts
- secrets in logs, config or git
- hard-coded thresholds
- a composite score formula that mixes scales so the threshold is unreachable
- deprecated or wrong endpoints and hosts
- code paths that behave differently in paper and live beyond the final broadcast

### 5.3 Legacy extras (`migration/legacy_extras.csv`)

Columns: `feature,location,decision,reason`. For every legacy feature not in the brief, decide `keep` (safe and compatible), `drop` (conflicts with the brief or adds risk) or `flag` (keep behind a config flag, off by default). Nothing is dropped silently.

### 5.4 Summary (`migration/02_GAP_ANALYSIS.md`)

Counts by status and severity, the full P0 list, a recommendation per module (`keep`, `refactor`, `rewrite`) with the reason, and the three biggest risks of migrating.

**Gate:** `python migration/check_gap_matrix.py <BRIEF_PATH> migration/gap_matrix.csv` exits 0 (Appendix A). Do not proceed otherwise.

---

## 6. PHASE 3: MIGRATION PLAN

Write `migration/03_MIGRATION_PLAN.md`:

1. **Strategy per module.** Rewrite when more than 40% of a module's IDs are `DIVERGENT` or `MISSING`, or when it has a P0 defect that cannot be patched locally. Otherwise refactor. State the reason for each.
2. **Milestone mapping.** Each gap and defect row assigned to one of the brief's milestones M1 to M13, in brief order.
3. **Database migration design.** A schema diff from the legacy schema to brief §6 (the additive columns `initial_size_usd` and `realized_usd`, and the new tables `system_state`, `equity_snapshots`, `order_intents`). Mapping of legacy bench reasons to the v2 tiers. Rules: idempotent; keyed on `PRAGMA user_version`; one transaction; automatic backup first; `--dry-run`; never shorten an existing bench; permanent reasons get at least 100000 minutes; unknown reasons become `floating` and are logged; refuse to run if `active_position` has a row unless `--allow-open-position` is passed, in which case `initial_size_usd` is backfilled from `size_usd` and `realized_usd` from 0.
4. **Config and environment mapping** in `migration/CONFIG_MAP.md`: legacy key or variable, v2 key or variable, the legacy value, the v2 default, and who wins (rule 6). Include renamed environment variables.
5. **Behavior changes** in `migration/BEHAVIOR_CHANGES.md`: every change that alters trading decisions, with before and after numbers (thresholds, score formula, bench tiers, stop ladder, sizing, exit handling). This is what the operator reads before cutover.
6. **Risks and mitigations,** including what happens if the legacy DB holds an open position.

Then install the v2 tooling on the migration branch without touching behavior: `scripts/verify_all.sh`, `check_placeholders.sh`, `check_secrets.sh`, `check_traceability.py`, the `pyproject.toml` lint and type settings, `requirements-dev.txt`. Run them once in baseline mode and record the failure counts in `PROGRESS.md`. Also complete the brief's M0 API verification: write `docs/API_NOTES.md` from the official docs and save fixtures.

**If `MODE = REVIEW_GATE`:** stop here. Reply with a summary of at most 20 lines (counts, P0 items, rewrite versus refactor list, behavior changes) and the file paths. Resume only when I reply "approved". If `MODE = AUTONOMOUS`, continue.

---

## 7. PHASE 4: IMPLEMENTATION

1. **Characterization first.** Before changing any module, turn the relevant probes into tests that pass against the legacy behavior you intend to keep, and run them green on the baseline. When a change is intentional, update the test and cite the gap row ID in the test docstring.
2. **Follow the brief's milestone order** M1 to M13 with its gates. For `MATCH` modules, still add the missing tests and ID tags so the traceability check passes. For `refactor` modules, edit in place. For `rewrite` modules, build the new module beside the old one, switch callers over, then delete the old one in the same milestone.
3. **One commit per milestone,** message `M<n>: <summary> (closes <IDs>)`.
4. **Keep the matrix honest.** As each non-MATCH row closes, fill `closed_by` with the test path. Never edit `status`, which records the original assessment. New findings become new rows first.
5. **Run `scripts/verify_all.sh --quick` after every milestone.** A regression is fixed before moving on. Never weaken, skip or delete a test to get green.
6. **No money, no keys,** in any test or run. Paper mode only.

---

## 8. PHASE 5: DATA MIGRATION AND PARITY

1. **Migration script** `scripts/migrate_db_v1_to_v2.py` per Phase 3 item 3. Tests build a synthetic legacy DB from the legacy schema (use the real DB copy too if one exists). Prove: row counts preserved for `bench` and `trade_history`; `PRAGMA integrity_check` returns `ok`; a second run changes nothing; `--dry-run` writes nothing; the open-position refusal works; and the backup file is restorable.
2. **Parity harness** under `tests/parity/`: run the same recorded fixtures through the legacy pure functions (read from the worktree or copy) and the v2 pure functions: arithmetic filters, bench decisions, composite score, sizing, stop-ladder price paths. Write `migration/05_PARITY_REPORT.md` listing every difference. Each difference must map to a row in `BEHAVIOR_CHANGES.md` and the gap matrix. Any unexplained difference is a bug in your migration: fix it or document it with a reason.

---

## 9. PHASE 6: HANDOVER

- `migration/CUTOVER.md` for the operator (you never run it yourself): stop the legacy process; make sure no position is open; back up the DB (checkpoint the WAL); run the migration script with `--dry-run`, then for real; run `python main.py --selftest`; run paper mode for the period in `docs/GO_LIVE_CHECKLIST.md`; only then consider live with a tiny size.
- `migration/ROLLBACK.md`: restore the DB backup, check out `pre-v2-baseline`, restore the old config and environment variables.
- Run the brief's full `scripts/verify_all.sh`, the traceability check, and `python migration/check_gap_matrix.py --final` (Appendix A).
- Tag `v2.0.0-paper` when everything is green.

---

## 10. DEFINITION OF DONE

All must be true, with command output as evidence:

1. `check_gap_matrix.py --final` exits 0: every non-MATCH row has a `closed_by` that points to an existing test.
2. The brief's full `scripts/verify_all.sh` exits 0.
3. The DB migration passes on a copy: dry run, real run, integrity check, row counts preserved, idempotent second run.
4. The parity report has zero unexplained differences.
5. No secrets in the tree or in any report (`check_secrets.sh` clean); `SECURITY_FINDINGS.md` lists anything the operator must rotate.
6. Docs exist: `01_INVENTORY`, `02_GAP_ANALYSIS`, `03_MIGRATION_PLAN`, `CONFIG_MAP`, `BEHAVIOR_CHANGES`, `05_PARITY_REPORT`, `CUTOVER`, `ROLLBACK`. Branch clean, tag `v2.0.0-paper` created.

Final message (under 30 lines): gap counts by status and severity, P0 items found and how each was closed, the behavior changes that most affect trading, deviations where legacy was kept because it was safer, remaining `BLOCKERS.md` items, the cutover and rollback commands, and where to find the files. Do not claim profitability.

---

## 11. FAILURE PLAYBOOK

- **Legacy does not install or run:** record it, fall back to static review plus probes that import single modules; mark affected rows `MISSING` or `DIVERGENT` unless a probe proves otherwise. Never mark `MATCH` on code you could not execute or test.
- **Legacy layout differs from the brief:** map by behavior, not by file name. Record the mapping in `01_INVENTORY.md`.
- **No legacy DB available:** build a synthetic one from the legacy schema and say so in the parity report.
- **A probe or test is flaky:** find the nondeterminism (clock, jitter, ordering) and inject it. No sleeps.
- **Legacy and brief disagree on a number:** apply rule 6.
- **Two sound options:** pick the one that fails safer, log it in `DECISIONS.md`, move on.
- **Context getting long:** update `PROGRESS.md` and continue by re-reading it. Do not summarise and stop.
- **You catch your own mistake:** fix it, add a regression test, log it. Do not hide it.

BEGIN NOW. First actions: Phase 0 (locate the legacy tree and the brief, tag, back up, branch), then Phase 1.

---

## APPENDIX A: `migration/check_gap_matrix.py`

Create this file verbatim in Phase 2. Run it with `python migration/check_gap_matrix.py <BRIEF_PATH> migration/gap_matrix.csv` (add `--final` in Phase 6).

```python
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
```
