# AEGIS Independent Code Review

**Model**: gemini-3.1-pro-preview
**Target**: Execution, Accounting, and Recovery (M4-M13)

## Findings

### 1. [Critical] Fake passing gate script for M13 simulation
- **File**: `simulate.py:6`
- **SPEC Marker**: `§13.1, [[T-SIMULATION]]`
- **Issue**: Fake passing gate script for M13 simulation. The `run_simulation` function does not wire real components to fake transports, but simply returns a hardcoded dictionary (`'overall_pass': True`) and writes dummy JSON. The corresponding test asserts against these tautological fixtures, providing no proof of zero broadcast or mainnet correctness.
- **Reproduction**: Run `pytest tests/test_simulation.py`. Observe that it passes without invoking `Pipeline`, `Executor`, or the SQLite database engine.
- **Missing Assertion**: A real assertion of `Pipeline.enter()` execution against `FakeRpcClient` and verifying SQLite `active_position` table state without outbound network calls.
- **Required Regression Test**: Instantiate `Pipeline` using `FakeRpcClient`/`FakeEvmRpcProvider`, process a candidate end-to-end, and assert that the database records the expected trades and costs.

### 2. [Critical] Hardcoded `nonce_or_blockhash` in live execution facade
- **File**: `execution/executor.py:168`
- **SPEC Marker**: `[[E-INTENT]], [[I-OWNERSHIP]]`
- **Issue**: Hardcoded `nonce_or_blockhash` in live execution facade. `SignedIdentity` is unconditionally instantiated with `nonce_or_blockhash='paper_blockhash'` regardless of the adapter. Live network transactions lose their actual nonce/blockhash, permanently breaking the ability to track dropped transactions, perform CAS/restart races, or replace stuck transactions (TP2).
- **Reproduction**: Call `Executor.execute()` with a live Solana or EVM adapter. Observe that the returned and journaled identity always records `'paper_blockhash'` instead of the actual derived blockhash/nonce.
- **Missing Assertion**: No validation that the persisted `SignedIdentity` reflects the real cryptographic nonce/blockhash from the `SignedPayload`.
- **Required Regression Test**: Mock a live adapter payload with `nonce=101`. Assert that `journal.persist_signed_identity` is called with `nonce_or_blockhash='101'`.

### 3. [High] Drawdown freezes and circuit breakers are completely orphaned
- **File**: `execution/breakers.py:21`
- **SPEC Marker**: `[[C-LOSS-HALT]], §12.1`
- **Issue**: Drawdown freezes and circuit breakers are completely orphaned. `DefaultBreaker.is_halted()` is defined but never invoked in `pipeline.py` or `executor.py` to prevent entries. Furthermore, `can_exit()` is hardcoded to return `True` but is similarly unused. Loss/drawdown limits will not freeze the bot in production.
- **Reproduction**: Search the codebase for `is_halted`. It is only called inside `tests/test_breakers.py`.
- **Missing Assertion**: No enforcement of circuit breaker halt states before invoking `Pipeline.enter()` or routing decisions.
- **Required Regression Test**: Initialize `Pipeline` with a breaker tripped (`halted=True`). Assert that `enter()` immediately raises an exception or returns `NOT_SUBMITTED`.

### 4. [High] Reverted transactions (failed-tx) costs are silently dropped
- **File**: `execution/solana.py:496`
- **SPEC Marker**: `[[E-ACCOUNTING]]`
- **Issue**: Reverted transactions (failed-tx) costs are silently dropped. If a transaction confirms on-chain but reverts (`status_val.get('err') is not None`), the adapter immediately returns `FAILED_FINAL` without extracting, calculating, or returning an `ExecutionCost` object. This causes ledger cash tracking to permanently drift from the real wallet.
- **Reproduction**: Return a simulated RPC receipt where `err` is not None but `fee` was charged. Observe the returned `ExecutionResult` has `cost=None`.
- **Missing Assertion**: Missing extraction of the transaction fee from the failed receipt metadata and construction of `ExecutionCost` before returning.
- **Required Regression Test**: Inject an RPC receipt with a simulated error and 5000 lamport fee. Assert `result.cost.native_amount` == 5000.

### 5. [High] EVM Reverted transactions (failed-tx) costs are silently dropped
- **File**: `execution/evm.py:778`
- **SPEC Marker**: `[[E-ACCOUNTING]]`
- **Issue**: EVM Reverted transactions (failed-tx) costs are silently dropped. If the transaction receipt shows `status == 0`, `FAILED_FINAL` is returned immediately. The gas used by the reverted transaction is not parsed or included as an `ExecutionCost`, leading to ledger drift.
- **Reproduction**: Mock an EVM transaction receipt with `status=0` and `gasUsed=50000`. The resulting `ExecutionResult` contains `cost=None`.
- **Missing Assertion**: Does not calculate `gasUsed * effectiveGasPrice` before early-returning a failed status.
- **Required Regression Test**: Provide a receipt with `status=0`. Assert `result.status == FAILED_FINAL` and `result.cost.usd_charge > 0`.

### 6. [Critical] Unvalidated recipient for System and SPL Token Transfers
- **File**: `execution/solana.py:331`
- **SPEC Marker**: `[[E-SOL-SIGN]], §8.4`
- **Issue**: Unvalidated recipient for System and SPL Token Transfers. `_verify_transaction` validates `PERMITTED_PROGRAM_IDS` and blocks hostile SPL tags (4, 6, 9, 13), but ignores the recipient/destination address of `SystemProgram.transfer` and `TokenProgram.transfer`. A malicious Jupiter API route can inject an instruction draining funds to an attacker's wallet.
- **Reproduction**: Inject a `SystemProgram.transfer` to an arbitrary pubkey in the raw transaction payload. `prepare_and_sign` will sign and return it.
- **Missing Assertion**: Missing validation ensuring all transfer destinations match the expected routing pool or return to the self-wallet.
- **Required Regression Test**: Provide a transaction containing a SOL transfer to an unknown recipient. Assert `prepare_and_sign` raises `ValueError`.

### 7. [Critical] Unvalidated EVM `unsigned_payload` injection
- **File**: `execution/evm.py:618`
- **SPEC Marker**: `[[E-EVM-SIGN]], §8.5`
- **Issue**: Unvalidated EVM `unsigned_payload` injection. When `request.approved_quote.unsigned_payload` is present, it is copied directly to `tx_dict['data']` without verification. While `to` is forced to the router, a malicious API could provide payload data that interacts destructively with the router (e.g. adding liquidity to a scam pool) instead of swapping.
- **Reproduction**: Pass a valid EVM quote with a base64 `unsigned_payload` that encodes an unauthorized router function. It will be signed unconditionally.
- **Missing Assertion**: Does not decode the first 4 bytes (function selector) to verify it is one of the permitted `swapExact...` functions.
- **Required Regression Test**: Provide a quote payload containing a function selector for `addLiquidity`. Assert `prepare_and_sign` raises `ValueError`.

### 8. [High] Live execution broadcast is unprotected by global `is_paper` configuration
- **File**: `pipeline.py:391`
- **SPEC Marker**: `live opt-in, paper/no-broadcast enforcement`
- **Issue**: Live execution broadcast is unprotected by global `is_paper` configuration. If `Executor` and a live adapter (Evm/Solana) are injected while `config.mode == 'paper'`, there is no fail-safe in `Pipeline.enter()` or `Executor.execute()` to prevent live mainnet broadcast. The execution layer blindly trusts the injected adapter.
- **Reproduction**: Initialize `Pipeline` with `config.mode='paper'` but inject a live `EvmAdapter` instead of `PaperExecutor`. `enter()` will successfully broadcast live transactions.
- **Missing Assertion**: Missing global `if config.mode == 'paper'` short-circuit directly above the adapter execution call.
- **Required Regression Test**: Inject a live `FakeEvmRpcProvider` tracking broadcasts, configure `mode='paper'`, call `enter()`, and assert that the provider's broadcast count remains zero.

