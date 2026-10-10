# DECISIONS (v2 migration)

Format: decision | reason | alternative rejected

- Baseline = HEAD of `fix/m14-findings` plus all uncommitted working-tree changes, committed as `a62d6c9` | operator chose current HEAD; uncommitted M14 work is part of the legacy as it exists | stashing would make the baseline differ from what was running
- Added `.DS_Store` to `.gitignore` in the baseline commit | OS junk, no behavior | committing it
- Legacy PROGRESS/DECISIONS/BLOCKERS moved to `docs/legacy/*_v1.md` | v2 needs these filenames for resumability; history preserved | overwriting them
- v2 brief copied verbatim to `docs/BRIEF.md` | BRIEF_PATH default | renaming the original file
