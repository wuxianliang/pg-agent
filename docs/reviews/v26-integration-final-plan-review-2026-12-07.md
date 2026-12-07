# v26 Offline Integration Observation Spike — Final Plan Acceptance Review

日期：2026-12-07
对象：`docs/plans/v26-integration-observation-spike-plan-2026-12-07.md`
**Verdict: ACCEPT**

## Context and scope

The reviewed plan bytes have the required identity:

```text
SHA-256 = 794fdaa697a27f5a0a0e920b0aba9e727f69f44e1511ea65ab3411c95ef87dc2
```

The pinned investigation was also rehashed and matches the plan:

```text
SHA-256(docs/investigations/v26-integration-seams-2026-12-07.md)
= 1c907e85deb5580a8e3fd8c5bcec57333c9c3fe75a9e052efe2f0eba7f83b3f1
```

This review covered the final plan, the completed investigation, the historical FAIL critique, and load-bearing current W6/contract/design sources. It is an independent source review, not an implementation or executable acceptance review. No gate, provider, network, PostgreSQL, DuckDB, build, dependency installation, or implementation command was run. No W2–W6, contract, design, V25/W3, or W7 path was created or modified. Context Builder/Oracle supplied no analysis or adjudication; C1/C4/P1 and production semantics remain owner-gated.

## Disposition of the six prior findings

| prior finding | final-plan disposition | source-backed result |
|---|---|---|
| 1. Fixed `O_EXCL` handoff prevented repeated green runs | **Resolved.** `handoff/<run-id>.json` is immutable and run-scoped; WR02 exercises two successive green runs; closeout names the exact independently reviewed run, and any integration source/fixture/gate change after review requires both a fresh run and fresh review (plan §§9.5, 10.1–10.2, 13.2–13.3). | The previous fixed-path contradiction is gone. A pending handoff remains non-authoritative after any later writer failure, and failed run IDs cannot be reused. |
| 2. One-request CLI could not preserve one Engine per run | **Resolved.** The authoritative coordinator invokes one batch process; it constructs one `HostRuntime`, returns one batch response with `engine_new_count=1` and common Engine/PID/start identity, and ENG01 checks fresh Store/Instance IDs. One-request processes are explicitly non-primary controls (plan §§3.3, 6, 9.5, 10.1). | This matches W6's public `HostRuntime.engine`, identity fields, static engine counter, and public `PreparedLoad.component` (`v26/w6/host/src/runtime.rs:43-110`, `:121-143`). Fresh preflight and invocation per attempt remain compatible with immutable Engine reuse. |
| 3. Mutations/faults lacked a lawful authoritative seam | **Resolved.** A closed, trusted, batch-only harness configuration carries run-scoped overrides and typed clock/duration/limiter/store/bind/instantiation/accounting/serialization faults. Cases still traverse the same adapter state machine; no injection enters the production-shaped request and no raw mode or environment backdoor is added (plan §§3.3, 9.3–9.5). | The override root is now expressly allowed and anchored beneath the current run's `evidence/<run-id>/fixtures/**` with no-follow resolution. REG01–REG04 remain opaque registry data until adapter validation, so they test the real registry failure path rather than harness-parser rejection. |
| 4. Post-call `host_error` freshness was omitted | **Resolved.** P15/B13 require a mutating raw `Ok`, a typed post-call accounting/serialization fault, retained raw outcome, and a following fault-free attempt returning byte-identical initial-state output; known-reuse controls are retained (plan §§8.2, 9.1, 9.4). | This covers the locally reachable post-call branch without claiming PostgreSQL host/SQL, cancellation, FATAL, abort, or crash semantics. It follows the freshness obligation in `v26/designs/pgwasm-1.0-engine-2026-12-03.md:43-58` while preserving those owner gates. |
| 5. Zero-fuel stage was asserted without source evidence | **Resolved.** P06 no longer presupposes startup fuel behavior. It accepts only typed out-of-fuel evidence at either `instance_create` or `guest_call`, with matching lifecycle flags and no unlimited/invalid-shape interpretation (plan §§7, 9.1). | W6 installs fuel before `linker.instantiate`, and its error inspection recognizes typed `Trap::OutOfFuel` (`v26/w6/host/src/runtime.rs:485-498`, `:601-628`). The two-stage expectation is therefore source-faithful; production zero-limit classification remains C4-open. |
| 6. CLI/registry/writer controls were incomplete | **Resolved.** CLI01–CLI03 cover malformed input, duplicate members, and pre-response initialization failure; REG01–REG04 cover duplicate digests and path escapes; WR01–WR03 cover inter-file writer faults, repeated green runs, and pre-write secret scanning. Crash-complete evidence is explicitly not claimed and is registered as `V26-INT-MISS-04` (plan §§9.5, 10.1–10.2, 15.1). | This also preserves W6's open crash-time hardening limitation rather than silently treating it as completed (`docs/reviews/v26-w6-deviation-ledger-2026-12-06.md:25-29`). |

## Material requirement checks

- **Request/response and admission:** The plan requires exactly the contract's 13 budget fields, with missing fields invalid and zero locally meaningful rather than unlimited (`v26/contracts/schema/logical-schemas-v2.md:146-190`). UUID/attempt and digest restrictions agree with `:44-55`. Duplicate JSON members, unknown fields, invalid capability data, and malformed document/field failures have distinct CLI/structured-response behavior. The local `kind + grants:[]` capability shape is explicitly non-authoritative; it does not pretend to implement the contract's opaque handle, execution identity, or audit attribution (`:250-275`).
- **Preflight and invocation:** The expected-ABI digest helper is called before W6 preflight with both mutation flags false, matching `v26/w6/host/src/cli_support.rs:148-178`. W6's actual identity → byte parse → core inspect → decode/deserialize → surface → descriptor order is preserved (`v26/w6/host/src/runtime.rs:200-481`). Same-Engine fresh precompile, fresh/supplied cwasm equality, and deserialization only afterward match `:287-367`. Integration-owned Store/Instance invocation is necessary because W6's public `invoke_prepared` fixes fuel/memory/table and truncates output (`:586-668`).
- **Budgets and outcome planes:** The local deadline rule accurately records epoch-off/non-preemptive limitations rather than claiming the contract's production coarse-epoch behavior or a hard deadline (`v26/contracts/schema/logical-schemas-v2.md:193-249`). Input/output, compile, instantiation, serialization, memory/table, fuel, zero-import SQL, and nesting fields each have an explicit local rule. Raw `ok`/`guest_err`/trap evidence is not renamed into production `business_error`, `budget_exhausted`, SQLSTATE, or another closed production enum.
- **Freshness and no receipt:** Fresh attempts cover ok, guest error, trap, post-entry local budget, and post-call host error with known-reuse controls. Wasm-global/table-content and independent deallocation/RSS remain open rather than being inferred from constructors. Every branch sets `persistent_receipt_written=false` and `projection_emitted=false`; pre-guest cases additionally assert no guest/output/receipt and stage-correct later flags. This respects the contract's receipt eligibility and cancellation/error propagation boundaries (`v26/contracts/schema/logical-schemas-v2.md:89-123`, `:278-310`).
- **Evidence and closeout:** Evidence is run-scoped, append-only, secret-scanned before immutable writes, exactly inventoried, and reconciled to one reviewed final run. Open gaps do not count as passes. The final token follows the durable pending handoff; partial/crashed runs are INCOMPLETE and cannot close out. Writer self-tests use disposable build directories and cannot select a self-test for real closeout.
- **Non-production boundary:** The adapter does not create SQL/catalog/receipt/capability/production fingerprint machinery, W7, host imports, or provider/network/PG/DuckDB paths. `W6-MISS-02..09` is propagated unchanged and matches the W6 ledger (`docs/reviews/v26-w6-deviation-ledger-2026-12-06.md:7-54`). C1/C4/P0-real-PG/P1/release gates remain explicit; this ACCEPT approves only the offline plan's local choices.

## Small non-blocking fidelity correction

At plan line 432, **“Every file is canonical UTF-8 JSON/JSONL created with `O_EXCL`”** is too broad for the same evidence layout's `fixtures/` directory (line 424), which stores run-scoped component/cwasm overrides under §3.3. Cwasm and component bytes are opaque binary artifacts and need not be valid UTF-8 JSON.

The wording should distinguish the two without changing the design: **metadata/document files are canonical UTF-8 JSON/JSONL; fixture overrides are exact opaque bytes; every file is mode 0600 and created with `O_EXCL` without overwrite/truncate/unlink/follow-symlink; each serialized document or binary payload is scanned in memory before its immutable write.** This is a localized evidence-description correction, not a remaining architecture or verification blocker.

## Final decision

**ACCEPT.** All six historical findings are resolved in the reviewed bytes, and no source-backed remaining blocker was found. This verdict does not execute or pre-approve the future implementation gate, independent implementation review, production integration, C1/C4/P1 decisions, W7, or any production claim.
