# AEGIS M4–M13 Alignment & Coverage Review

**Commit Reviewed:** 5cddca0 feat(integration): complete M13 pipeline simulation (SPEC §§7–13)

## Summary
The codebase has 140 requirement markers defined in `SPEC.md` and 225 config leaves in `config.yaml`. While the offline deterministic simulation passes (via `simulate.py`), significant gaps remain in traceabality evidence, the operational wiring (`main.py` and `scripts/`), and explicit test coverage for various architectural markers. 

**Gate script evaluation:** G0 through G11 scripts are entirely missing from the repository. The spec demands "actual implemented code, not placeholders" and explicit scripts with "fail-on-negative behavior".

**Code/Test Traceability Coverage:** 46 markers have no explicit reference in either source code or test files. 67 markers lack test method references (which violates Gate 9 "Every marker must be proven by at least one test that names the marker").

## Critical Findings

| Severity | Marker / Config | File/Location | Missing Behavior | Required Test |
|----------|-----------------|---------------|------------------|---------------|
| CRITICAL | G0–G11 | `scripts/` | Gate scripts (`scripts/check_repo.py`, `scripts/check_traceability.py`, etc.) are entirely missing. Cannot run gate validations. | Implement the G0–G11 runner scripts as defined in TRACEABILITY.md with genuine fail-on-negative checks. |
| CRITICAL | `main.py` | Root Directory | The primary entry point `main.py` is absent, preventing `python main.py selfcheck --offline` (G7 requirement). | Implement the CLI/wiring in `main.py` to handle queue, overload, watchdog, halt, and selfcheck guards. |

## High / Missing Semantic Coverage Findings

*Note: The script identified 46 requirement markers that are completely absent from both source docstrings and test assertions.*

| Severity | Marker / Config | File/Location | Missing Behavior | Required Test |
|----------|-----------------|---------------|------------------|---------------|
| HIGH | `[[B-NORMALIZE]]` | N/A | Missing logic and documentation for base token normalization constraints. | Implement explicit validation for supported quote assets and attach marker string to the exact test case asserting this logic. |
| HIGH | `[[B-TIERS]]` | N/A | Tier evaluation and classification rules missing semantic tracking. | Test verifying tier promotion and degradation using explicit marker in the test name. |
| HIGH | `[[B-UPSERT]]` | N/A | Book reservation atomic upsert requirements are untraceable. | Assert SQL atomic upsert behavior and tag `test_db.py` method with `[[B-UPSERT]]`. |
| HIGH | `[[C-CONFIG-EXT]]` | N/A | External configuration hot-reload or format validation behavior is missing. | Test rejecting malformed or unsupported config extensions. |
| HIGH | `[[C-CONFIG-USAGE]]` | N/A | G10 gate validation that enforces config usage does not exist. | Create `check_config_usage.py` and its corresponding negative test fixture. |
| HIGH | `[[C-LIVE-OPTIN]]` | N/A | Live execution opt-in safety mechanism is untraceable in tests or assertions. | A preflight test asserting failure without the explicit `--live-optin` parameter. |
| HIGH | `[[CLI-EXIT]]` | N/A | Graceful CLI shutdown sequence rules are not covered. | Test verifying signal catch and pending transaction closure on exit. |
| HIGH | `[[CLI-RESET]]` | N/A | Tooling to safely reset state/ledger is not implemented. | Execute `main.py reset` and assert empty DB state. |
| HIGH | `[[DB-WRITER]]` | N/A | Single writer lock enforcement is not traced to tests. | Test spawning concurrent writes to SQLite demonstrating locking failures/retry. |
| HIGH | `[[F-RETRY]]` | N/A | Global HTTP retry policy validation is missing coverage. | Mock HTTP 429 and verify exactly configuration-specified retry backoffs. |
| HIGH | `[[G-LIVE-SCOPE]]` | N/A | Boundary scopes for what gets tested live versus fake are not tracked. | Test explicitly testing the fake transport switch over scope boundaries. |

*(For the complete list of all 46 completely untracked markers and their exact details, please refer to the attached `alignment_review.json` inventory).*

## Execution Evidence

**Analyzer Script Location:** `.hermes/cache/scratch/analyzer.py`

**Probe Command Run:**
```bash
.venv/bin/python .hermes/cache/scratch/analyzer.py
.venv/bin/pytest --collect-only -q
```

**Output Summary:**
- **SPEC Markers Extracted:** 140
- **YAML Config Leaves:** 225
- **Pytest NodeIDs:** 270
- **PyTest Exclusions/Skips:** 0 (Positive finding: no hidden skipping of tests)
- **Uncovered Markers (Test):** 67
- **Uncovered Markers (Total):** 46

## Additional Observations
1. **Additive Merge Preservation & Thresholds:** Configuration definitions exist in `config.py` using robust Pydantic models with thresholds (e.g., `EvmFiltersConfig.max_buy_tax`). However, the `check_config_usage.py` gate script is missing, which is the exact mechanism designed to ensure no unvalidated thresholds bypass tests.
2. **Missing/Transient Classifications:** The `OperationalReason` enum implements operational mapping (e.g. `untrusted_bankroll` mapped to `transient=True`), correctly aligning with `[E-BANKROLL]`.
3. **No Social Ticket & Sequencing:** `sizing.py` implements no-social ticket logic successfully (via `no_social_size_multiplier`) but is completely missing tests explicitly tagging `[[E-SIZING]]` or the social multipliers.

**Final Verdict:** G0-G11 scripts must be implemented and `main.py` created before independent integration gates can run. Downstream repair owner must populate missing marker mappings into tests and source docstrings.