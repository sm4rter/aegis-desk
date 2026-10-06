# openai-consistency

Model initialization: `gpt-6-astra`; CLI provider: `openai-api`; session: `20261006_231849_f18197`.

**Scope:** specification review only; raw reviewer findings require parent adjudication.

Decision: Do not build directly from LIGHT_SPEC.txt. Material scoring, accounting and recovery contracts remain unresolved. Apply explicit protective v2 rules where available; missing rules need decisions, not invented requirements. No implementation or tests approved.

Scope: Read both files, including LIGHT’s long lines. SPEC.md ends at §6.3 / <<<CONTINUE>>> (line 483); §11, §15, milestones and Appendix C are unavailable. Only read-only local inspection and numeric/format calculations were performed.

Verified arithmetic and format

1. Scoring units are inconsistent.
Evidence: LIGHT Stage 5 (line 113) combines volume/liquidity × 0.35, probability complement × 0.35, and social effort (0–10) × 0.30, then requires ≥6.5. V2 §4.3 supplies vol_liq_ratio_cap: 0.5 and the same threshold, but no normalization formula.
Verified: Applying that cap directly gives maximum 3.525. Without the cap, even perfect safety/social require volume_5m/liquidity ≥9.
Decision: Block scoring approval until component scaling, cap application and absent-social scoring are explicit. A normalized 0–10 formula would be a proposed design, not recovered v2 text.

2. Monitoring cadence conflicts with its label.
Evidence: LIGHT §1 risk_engine comment and execution §6.3 say “5-minute”; the latter explicitly says every 5 seconds. V2 §1 and §4.3 heartbeat_seconds specify 5 seconds.
Verified: Five minutes is 60 heartbeat intervals.
Decision: Follow 5 seconds; remove the misleading label. A sampling interval does not guarantee execution latency.

3. TP and “breakeven” do not guarantee principal protection.
Evidence: LIGHT execution §6.3 sells 50% at +100% “to secure principal” and calls entry ×1.02 “+2% net of fees.” V2 §4.3 permits round-trip cost up to 4%.
Verified: Half the original quantity at twice entry recovers exactly original notional before costs. An illustrative 1% execution haircut recovers only 99%. A +2% gross exit minus costs equal to 4% of initial notional loses 2%.
Decision: Define gross/net cost conventions, confirmed fill quantities, partial-fill handling and one-shot TP persistence. Repeatedly selling “50% of held tokens” must not retrigger each heartbeat. Initial versus remaining quantity is unresolved. Include partial proceeds and fees under v2 §5 and §6.1’s PnL formula without double-counting embedded costs.

4. Contract address formats pass.
Evidence: V2 §4.3, lines 282–284 and 292–294.
Verified: All six Base/BSC router, factory and wrapped-native literals contain exactly 40 hexadecimal digits after 0x, satisfying §4.4 [[F-ADDR]].
Decision: No repair needed. Format does not establish checksum correctness, deployment, chain identity or router compatibility; no chain calls were made.

Design and safety concerns

5. Guarantees exceed controls.
Evidence: LIGHT execution §6.2 and closing claims promise sandwich immunity; §6.3 calls −15% “max risk”; line 119 says the row constraint makes duplicate fills impossible.
Decision: Treat routing and stops as mitigations, not guarantees. Gaps, failed transactions and missing liquidity can exceed stops. A database row constraint cannot prevent multiple broadcasts. Adopt v2 §6.2 reservation-before-entry, CAS and atomic close, plus §6.1 pre-sign/send order intents. Recovery remains underspecified: referenced [[C-RECONCILE]] is not supplied. CAS alone does not guarantee exactly-once external execution.

6. “Every limit in config” is not satisfied by the supplied YAML.
Evidence: V2 §0.7 versus §4.3; §4.4 [[F-TRANSIENT]] hardcodes three failures; §6.3 [[B-TIERS]] specifies 100000/360/25 minutes absent from YAML; §6.2 specifies busy_timeout=5000 without a YAML key.
Decision: Approve explicit schema additions rather than silently hardcoding or claiming the exact YAML is complete. Sizing order also needs definition: the configured $1,000 paper bankroll yields $15 at 1.5%, then $9 after the no-social multiplier, below the $10 minimum. Recommend skipping, not increasing exposure to meet the minimum.

7. Live opt-in has conflicting failure semantics.
Evidence: V2 §3 [[C-LIVE-OPTIN]] explicitly forces paper with warning unless both opt-ins hold; §4.4 [[F-CONFIG]] requires live credentials and fails fast.
Decision: Apply §3’s explicit fallback for incomplete opt-in, clearly announce effective paper mode; validate credentials for the resulting active mode. Fully opted-in live with invalid credentials must fail fast. Reject malformed configuration rather than treating it as consent.

8. Transient failures and circuit breakers need scope.
Evidence: LIGHT Stage 2 benches any failed check; v2 [[F-TRANSIENT]] says “never bench,” then benches after three consecutive failures; [[S1-MISSING]] immediately benches missing required inputs.
Decision: Distinguish unavailable checks from completed-but-incomplete data. Follow the explicit three-failure floating-bench exception, never a token-fault permanent bench; reset/count semantics remain unknown. LIGHT resilience §6’s “freeze all execution” must not disable protective exits: v2 §0 requires exits fail open.

9. Interfaces and bookkeeping cannot be copied unchanged.
Evidence: LIGHT §2.2 requires security fields before enrichment, omits required flow counters, and mixes JudgeCard/JudgeVerdict; its bench key omits network.
Decision: Follow v2 §5 staged optional fields/counters and JudgeVerdict, and §6.3 network/address keys. Use v2’s serialized writer and atomic close, not LIGHT’s clear-then-record sequence.
