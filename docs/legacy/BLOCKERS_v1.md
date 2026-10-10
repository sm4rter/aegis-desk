# Blockers and verification limits

## B001 — original v2 continuation missing: SUPERSEDED FOR PLANNING

The original source genuinely ends after §6.3 at `<<<CONTINUE>>>`. It was not recovered.
The user instead authorized authoring the remaining plan. SPEC.md now combines the preserved
original fragment with explicitly authored §§7–15 / Appendices A–C. Missing original text is
no longer a reason to block implementation of this newly defined specification.

Historical evidence and hashes remain in SOURCE_MANIFEST.json, sources/ORIGINAL_SPEC.md and
reviews/gemini-completeness.md (read together with parent adjudication in REVIEW_LOG.md).

## Verification limits, not fabricated failures

- Application implementation, dependency installation and G0–G11 have not run.
- Typed contract implementation/freeze and its tests are M0 work, not implied by writing the document.
- External market/security/LLM/RPC/private-routing/Telegram capabilities have not been probed for this application.
- Real wallets, project .env files and shell history were not read; no mainnet transactions were broadcast.
- Offline fixtures and production adapters must later share interfaces; unavailable live resources must be
  recorded as UNAVAILABLE, not silently passed. Live readiness remains a separate deployment matrix.
