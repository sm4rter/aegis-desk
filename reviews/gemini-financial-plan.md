# gemini-financial-plan

Model initialization: `gemini-3.8-flash`; CLI provider: `gemini`; session: `20261006_233041_10221f`.

**Scope:** specification review only; raw reviewer findings require parent adjudication.

**1. Material Contradictions**

* `[[E-RESERVE]]` vs `[[E-INTENT]]` / `[[I-OWNERSHIP]]`  
  * *Contradiction*: `[[E-RESERVE]]` states `Book.try_reserve_position()` creates `id=1` with planned exposure and entry evidence, while `[[E-INTENT]]` and `[[I-OWNERSHIP]]` require persisting a durable `OrderIntent` before signing. `Book.prepare_intent()` is a separate subsequent call. If reservation sets `id=1`, intent ID generation and position ID assignment are conflated, and signing occurs without a bound intent row.  
  * *Correction*: Redefine `Book.try_reserve_position(request)` to create a `Position` in `ENTERING` with a unique `position_key`. Explicitly specify that `Book.prepare_intent()` generates and persists the initial `OrderIntent` (with its own discrete `intent_id`) referencing that `position_key` prior to invoking the adapter's sign phase.

* `[[R-INITIAL]]` vs System Constraints (Ticket & Capital Sizing)  
  * *Contradiction*: System constraints mandate a strict \$1000 bankroll, 1.5% ticket (\$15), 0.6 no-social multiplier (\$9 ticket), and \$10 minimum position. `[[E-SIZING]]` requires applying the 0.6 multiplier after caps and standing down if `< min_position_usd`. Consequently, no unsponsored/no-social candidate can ever trade ($15 \times 0.6 = \$9 < \$10$). `[[R-INITIAL]]` states RUNNING occurs after confirmed BUY, but sizing guarantees rejection.  
  * *Correction*: Amend `[[E-SIZING]]` to clarify whether base ticket sizing uses unpenalized bankroll fraction or adjust `min_position_usd` / no-social multiplier so valid non-social candidates are mathematically executable.

---

**2. Unsafe Underspecification**

* `[[E-ACCOUNTING]]` & `[[R-DUST]]` vs `[[R-CLOSE]]` (Partial Sells & Fees)  
  * *Issue*: `[[R-CLOSE]]` takes a single `fill: Fill` to close a position and compute net PnL. On multi-stage exits (e.g., TP2 partial sell followed by trailing stop close), passing only the final fill ignores previously accumulated proceeds, fees, and raw units tracked under `[[E-ACCOUNTING]]`.  
  * *Correction*: In `[[R-CLOSE]]` and `Book.close_position()`, require closing reconciliation to aggregate all prior confirmed partial fills for `position_key` from SQLite, combining cumulative proceeds and explicit fees with the final fill.

* `[[C-LOSS-HALT]]` (Undefined Nonnegative Streak Reset Trigger)  
  * *Issue*: `[[C-LOSS-HALT]]` states "nonnegative PnL resets the streak", but does not define whether partial fills (such as a profitable TP2) qualify as trade close events that reset the loss streak, or if resets only occur upon full position termination.  
  * *Correction*: Explicitly state that loss-streak increments and resets evaluate strictly upon terminal `close_position()` using finalized trade net PnL, never on intermediate partial execution fills.

---

**3. Missing Producer/Consumer Contracts & Interface Gaps**

* `[[I-OWNERSHIP]]` vs `Executor.execute()`  
  * *Gap*: `[[I-OWNERSHIP]]` dictates: *"Implement prepare/sign and submit as separate adapter operations under Executor.execute so the pre-send durability ordering is enforceable."* However, `11.2` exposes only a monolithic `async Executor.execute(request: ExecutionRequest) -> ExecutionResult`. An external caller cannot enforce `Book.persist_signed_identity()` between sign and submit without splitting the interface.  
  * *Correction*: Split `Executor` into explicit staged methods in `11.2`:  
    `async Executor.prepare_and_sign(request: ExecutionRequest) -> SignedPayload`  
    `async Executor.submit_signed(payload: SignedPayload) -> ExecutionResult`  
    Alternatively, pass `Book` as an injected dependency into `Executor` to persist signed identity internally before network transmission.

* `[[R-CAS]]` / `[[R-TP2]]` vs `Book.cas_position`  
  * *Gap*: `[[R-TP2]]` tracks cumulative confirmed raw fills against a raw target, but `Book.cas_position(position_key, expected_stage, expected_version, changes: PositionUpdate)` has no parameter or defined payload contract in `PositionUpdate` for updating remaining balance, target quantities, or child intent IDs atomically during CAS state transitions.  
  * *Correction*: Define `PositionUpdate` schema in `11.1` to include `remaining_raw: int`, `locked_raw: int`, `peak: Decimal`, `stop: Decimal`, and `active_intent_id: int | None`.
