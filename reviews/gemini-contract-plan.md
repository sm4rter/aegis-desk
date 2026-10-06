# gemini-contract-plan

Model initialization: `gemini-3.8-flash`; CLI provider: `gemini`; session: `20261006_233041_e6da93`.

**Scope:** specification review only; raw reviewer findings require parent adjudication.

1. [[S3-BOT]] vs [[S3-NO-SOCIAL]] / §11.1 (Material Contradiction)
- Contradiction: `[[S3-BOT]]` instructs to flag `bot_farm`, but does not define whether this yields token rejection, unverified state, or a score penalty. In §11.1 and `[[S3-RECYCLED]]`, specific rejection reasons map to `Reason` enums (e.g. `recycled_account`), but `bot_farm` has no mapped outcome or failure contract in `SocialResult`.
- Correction: Specify explicitly in `[[S3-BOT]]` that a `bot_farm` finding either rejects the token (`SocialResult(check=CheckResult(passed=False, reason=Reason.BOT_FARM))`) or forces `verified=False` with the no-social penalty route.

2. §11.2 `Book.try_reserve_position` vs `ReservationRequest` (Missing Producer/Consumer Contract)
- Underspecification: `ReservationRequest` requires `candidate`, `planned notional/raw amount`, `peak/stop initialization`, `mode`, `unique position_key`, and `current circuit baseline`. However, `Pipeline.scan_once()` only outputs `ScanResult`, and `Picker.pick()` produces `Candidate`. Sizing occurs in `Sizer.calculate(request: SizingRequest) -> SizingResult`.
- Correction: Add an explicit signature contract in §11.2 or define the caller workflow in `Pipeline.enter`: `Sizer.calculate` must be invoked before `Book.try_reserve_position`, and `ReservationRequest` must take `SizingResult` values (raw/notional entry size) rather than computing sizing inside Book.

3. §11.2 `Sizer.calculate` / `SizingRequest` Contract Missing (Missing Producer/Consumer Contract)
- Contract omission: §11.2 exposes `Sizer.calculate(request: SizingRequest) -> SizingResult`, but `SizingRequest` and `SizingResult` field contracts are completely omitted from the §11.1 Shared Result and Value Types table.
- Correction: Define `SizingRequest` (bankroll, candidate composite/scores, no-social multiplier, token price/decimals, circuit limits) and `SizingResult` (raw_amount, notional_usd, adjusted_fraction, transient, reason) in §11.1.

4. `[[S5-SCALE]]` vs §11.1 `Candidate` Scoring Domain (Material Contradiction)
- Contradiction: `[[S5-SCALE]]` mandates that `momentum`, `safety`, and `social` are strictly 0–10, and composite is the weighted sum (weights sum to 1.0, so composite is 0–10). In `[[S3-EFFORT]]`, effort score is 0–10. In `[[S4-RUBRIC]]`, `composite_alpha_score` is an LLM advisory output. However, §11.1 table defines `Candidate` with `verdict: JudgeVerdict|None`, but `Picker.score` takes `JudgeVerdict` which produces safety prob, while `[[S5-SCALE]]` directly references `concentration_exit_risk_prob`.
- Correction: Define in `[[S5-SCALE]]` and §11.1 whether `concentration_exit_risk_prob` originates from `JudgeVerdict` or `SecurityEvidence`, ensuring `Picker.score` signature and inputs have an unambiguous producer contract.

5. `[[C-CONFIG-USAGE]]` vs Gate G10 (Impossible Acceptance Criteria)
- Impossible Criterion: `[[C-CONFIG-USAGE]]` states: "Merely parsing a field, listing it in documentation or reading it into an unused variable is not consumption. Consumption means a behavioral test changes the value and observes the relevant effect..." Leaf keys like `execution.solana.tx_url` ("https://solscan.io/tx/{tx}") and `http.user_agent` are passive formatting/display strings. Proving behavioral mutation effects for diagnostic/display URL format strings in standard unit test suites without network broadcast creates an impossible pass condition for automated AST/behavior checkers.
- Correction: Change `[[C-CONFIG-USAGE]]` to explicitly distinguish operational policy thresholds (which require behavioral mutation assertions) from static formatting templates / diagnostic URL templates / metadata strings (which require contract/schema binding assertions).

6. §15 Table Gate G3 vs `artifacts/tests.xml` (Unsafe Ordering / Missing Producer Contract)
- Underspecification: Gate G3 command in the table is `python -m pytest -q -x --cov=. ...`. Section 15 text subsequently states "The runner also emits `artifacts/tests.xml` from the G3 pytest invocation", and Gate G9 consumes `artifacts/tests.xml`. But the G3 command in the table omits `--junitxml=artifacts/tests.xml`.
- Correction: Update the G3 table command to: `python -m pytest -q -x --junitxml=artifacts/tests.xml --cov=. --cov-report=term-missing --cov-report=json:artifacts/coverage.json`.
