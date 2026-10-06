# aegis_desk — completed build specification

**Specification ready; trading software has not been implemented or tested.**

`SPEC.md` combines the original v2 §§0–6.3 with a newly authored §§7–15 and Appendices A–C,
requested by the user. Original text is archived in `sources/ORIGINAL_SPEC.md`; the lighter
prompt remains `LIGHT_SPEC.txt`. SOURCE_MANIFEST.json records provenance.

Deliverables in the parent directory:
- `AEGIS_SECTIONS_7_TO_15.md`: standalone authored continuation.
- `AEGIS_BUILD_PROMPT_COMPLETED.md`: complete combined build prompt, identical to SPEC.md.

The plan defines the pipeline, sizing/execution, risk/recovery, interfaces, additive configuration,
15 milestones and 12 acceptance gates. Independent document reviews and their parent adjudication
are in `reviews/REVIEW_LOG.md`. Document checks pass; that is not application-test or live-readiness proof.

Begin implementation at M0 in PROGRESS.md. No real wallets, project secrets or mainnet transactions
were used. Production/live deployment is explicitly separate from an offline-tested build.
