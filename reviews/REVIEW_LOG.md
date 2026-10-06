# Specification review log

Scope: document/requirements review, not approval of code, runtime security or build gates.
Model selection was pinned per Hermes CLI process; initialization events and successful result events were inspected. No global model configuration changed. Two focused Gemini 3.8 Flash reviews used self-contained packets and no tool calls were requested. The parent GPT-6 Astra adjudicated their claims and used deterministic document/arithmetic checks.

| Review | Provider requested | Model initialized | Result |
|---|---|---|---|
| gemini-completeness | gemini | gemini-3.8-flash | returned; adjudicated below |
| openai-consistency | openai-api | gpt-6-astra | returned; adjudicated below |
| gemini-financial-plan | gemini | gemini-3.8-flash | returned; adjudicated below |
| gemini-contract-plan | gemini | gemini-3.8-flash | returned; adjudicated below |

## Adjudication and corrections

- Confirmed original truncation and missing interfaces/gates. Subsequent user instruction explicitly authorized authoring a new continuation; it is labeled as such.
- Rejected the initial completeness review's claim that LIGHT_SPEC itself truncates at line 113: its very long line was truncated by display, not by the original file. The provided lighter source includes the risk/circuit sections.
- Fixed the real score-scale mismatch by normalizing components to 0–10, not reducing the required threshold.
- Retained the intentional no-social default ticket rejection: $1,000 × 1.5% × 0.6 = $9, below the $10 minimum. A reviewer proposed loosening these numbers; this was rejected as contrary to capital-protective source requirements.
- Rejected the claim that position id=1 inherently conflates order-intent ids; they were separate. Added explicit identifier separation and orphan-reservation recovery to remove ambiguity.
- Made prepare/sign → durable signed identity → durable may-have-sent state → submit an explicit injected-journal/adapter contract; a persistence failure prevents send.
- Defined sizing proposal/final result, entry sequencing, PositionUpdate restrictions and coordinated intent CAS, rather than allowing arbitrary raw-balance mutation through CAS.
- Required final close to aggregate all prior durable fills/costs; loss-streak events occur only on terminal trade close.
- Added exact, idempotent approval/failed-transaction costs and canonical-receipt/reorganization handling.
- Clarified bot-farm rejection and the verdict source of safety probability. The review's claim that Candidate required an optional verdict was inaccurate; the field is now explicitly typed as required.
- Rejected the claim that User-Agent/explorer-template consumption tests require network/broadcast. Documented captured-request/rendered-output assertions and retained strict config-consumption evidence.
- Added the explicit JUnit output argument to G3, consumed by G9.
- Parent review clarified multi-threshold jumps, monotonic stop updates, one-time TP2 target completion, no TP2 stage downgrade and switching to the moonbag policy only after confirmed target completion.

## Verification scope

Document structure, YAML merge preservation, marker coverage inventory, source hashes, and selected arithmetic are checked programmatically. Those checks are not G0–G11, which require the actual future software. Full implementation, live API compatibility and every application acceptance test remain unverified. USD inference cost was not supplied by the runtime; no price is invented. Raw reported token fields are preserved in review_metadata.json without summing potentially overlapping cache/input counters.
