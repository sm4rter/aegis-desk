# DECISIONS (v2 migration)

Format: decision | reason | alternative rejected

- Baseline = HEAD of `fix/m14-findings` plus all uncommitted working-tree changes, committed as `a62d6c9` | operator chose current HEAD; uncommitted M14 work is part of the legacy as it exists | stashing would make the baseline differ from what was running
- Added `.DS_Store` to `.gitignore` in the baseline commit | OS junk, no behavior | committing it
- Legacy PROGRESS/DECISIONS/BLOCKERS moved to `docs/legacy/*_v1.md` | v2 needs these filenames for resumability; history preserved | overwriting them
- v2 brief copied verbatim to `docs/BRIEF.md` | BRIEF_PATH default | renaming the original file
- Recorded complete Phase 1 inventory in `migration/01_INVENTORY.md` | Required baseline before any code modification | Starting migration directly without baseline
- Built gap matrix (95 IDs: 76 MATCH, 10 PARTIAL, 9 DIVERGENT, 0 MISSING; 51 P0, 36 P1, 8 P2), defects (13 items), legacy extras (7 items); validated with check_gap_matrix.py (exit 0) | Comprehensive requirement-level tracking mandated by brief | Ad-hoc or informal diffing
- M1 contract updates: added `utils/retry.py` with `calculate_backoff` & `retry_async`; refactored `utils/http.py`; added `now_utc_ts` to `utils/clock.py`; added `timeout_seconds` to `utils/ratelimit.py`; updated `models/schemas.py` (`JudgeCard`, `SocialProfile`, `Position`, `NormalizedToken.from_raw(now_ts=)`); updated `config.py` and `config.yaml` (`LIVE_TRADING_CONFIRM=I_ACCEPT_REAL_FUNDS_RISK`, `vol_liq_ratio_cap=0.25`, `max_position_usd=100.0`, `min_position_usd=5.0`, Jupiter Swap API v1, slippage escalation ladder `[200, 500, 1000]`). Tested in `tests/unit/test_m1_contracts.py` (309 passing tests, 0 ruff errors). | Meets requirements [GEN-04], [GEN-05], [GEN-09], [S1-01], [S1-02], [S1-03], [S1-04], [S0-05], [S0-06] | Delaying foundational contracts to late phases
