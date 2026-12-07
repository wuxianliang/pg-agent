# v26 Offline Integration Observation Spike — Amended Plan Phase 2 Independent Review

日期： 2026-12-07

对象： `docs/plans/v26-integration-observation-spike-plan-2026-12-07.md`

Reviewed object identity, independently recomputed from the current bytes:

```text
SHA-256 = 5317eb3b8d4f74935262a21fbadc526455556ab88eaaada7fd641c4de6028c7e
line count = 682
```

**Verdict: ACCEPT**

## Scope and non-goals

This is an independent Phase 2 review of the exact amended plan bytes identified above. It is not an implementation review, not executable acceptance, not a gate result, and not production, PostgreSQL, P1, W7, C1, C4, release, provider, or network authorization.

The review was read-only except for writing this review file. No gate, build, test, provider, network, PostgreSQL, DuckDB, dependency, or implementation command was run. No code, vector, evidence, handoff, `.gitignore`, `uv.lock`, V25, W2-W6, contract, or design path was edited. Nothing was staged or committed.

## Evidence inspected

- The amended plan at the object path, including the owner amendment §0 and the unchanged downstream sections.
- `docs/investigations/v26-integration-seams-2026-12-07.md`; independently recomputed SHA-256 is `1c907e85deb5580a8e3fd8c5bcec57333c9c3fe75a9e052efe2f0eba7f83b3f1`, matching the plan.
- `docs/reviews/v26-integration-final-plan-review-2026-12-07.md`.
- `docs/reviews/v26-integration-observation-spike-plan-critique-2026-12-07.md`.
- `AGENTS.md`.
- Read-only `git` inspection: the pre-amendment HEAD bytes of the plan hash to `5e981370b78547e9af95f535a2c55bd9edf4bd8e0ff1cae7dd0c28ccfe9c7b8b` and have 626 lines; the working-tree diff is confined to the owner amendment and the corresponding KR/freshness/gap wording.
- Current pre-amendment vector matrix `v26/integration/vectors/matrix.json`, SHA-256 `719a227d65206af35ddac6918cbd1183e4c6a5c18f1ffaeda33ff1313a853f60`.
- Red run summary `v26/integration/evidence/integration-20261207T124521Z-12980x423223/summary.json`, SHA-256 `4a3af73a88ae0e77426a1ecb08cdd0440a9321b3e4393d9592d91bce38687662`, plus selected read-only per-case records needed to classify the 32 red `field_errors` assertions.
- Read-only runner/source inspection only where needed for count and contract implementability: `v26/integration/run_checks.py`, `v26/integration/host/src/model.rs`, and `v26/integration/host/tests/freshness.rs`.
- Local pinned crate cache and Cargo lock entries for wasmtime 44.0.0. The cached crate hashes match `v26/integration/host/Cargo.lock`: wasmtime `fca3f777dfb4db45915f95eeb25cac7f2eeb268797a27e5eb78b072618135c7f`; wasmtime-environ `7c5ca1af838cec374931242d07af5d354aedf63f297f95b3625ac863e516ef67`.

## Findings

No blocking findings.

### 1. Object identity

The current object bytes exactly match the required review identity: SHA-256 `5317eb3b8d4f74935262a21fbadc526455556ab88eaaada7fd641c4de6028c7e`, 682 lines. The automatic rejection condition therefore is not triggered.

### 2. Wasmtime 44.0.0 post-trap re-entry evidence is source-backed

The amendment's central engine claim is confirmed by local pinned sources, without network use:

- `/Users/wxl/.cargo/registry/src/rsproxy.cn-e3de039b2554c837/wasmtime-environ-44.0.0/src/trap_encoding.rs:117-121` defines `CannotEnterComponent = "cannot enter component instance"`.
- `/Users/wxl/.cargo/registry/src/rsproxy.cn-e3de039b2554c837/wasmtime-44.0.0/src/runtime/component/func.rs:599-604` checks `store.0.may_enter(instance)?`, bails with `crate::Trap::CannotEnterComponent` when entry is disallowed, and only then enters the guest call path. The core export invocation occurs later at `:640-649`.
- `/Users/wxl/.cargo/registry/src/rsproxy.cn-e3de039b2554c837/wasmtime-44.0.0/src/runtime/component/concurrent.rs:1596-1606` documents that `may_enter` is true only when, among other conditions, the store “has not been poisoned due to a trap,” and immediately returns false when `self.trapped()`.
- The integration feature set does not enable `component-model-async`: `v26/integration/host/Cargo.toml:12` and `v26/w6/host/Cargo.toml:11` use `default-features = false` with `runtime`, `cranelift`, and `component-model`. In that configuration `/Users/wxl/.cargo/registry/src/rsproxy.cn-e3de039b2554c837/wasmtime-44.0.0/src/runtime/component/mod.rs:760-764` selects `concurrent_disabled` as `concurrent`, and `concurrent_disabled.rs:194-195` implements `may_enter` as `Ok(!self.trapped())`.
- `/Users/wxl/.cargo/registry/src/rsproxy.cn-e3de039b2554c837/wasmtime-44.0.0/src/runtime/component/store.rs:282-287` exposes the store-wide trapped flag and sets it. `/Users/wxl/.cargo/registry/src/rsproxy.cn-e3de039b2554c837/wasmtime-44.0.0/src/runtime/func.rs:1436-1461` routes raw wasm entry through `catch_traps` and, with `component-model` enabled, calls `set_trapped()` when the result is an error (`:1454-1458`). `runtime/func.rs:1008-1017` is the raw call path used by the component export.

Accordingly, after a guest trap in the pinned configuration, a subsequent public component-export call on the same store/instance is refused before guest execution with the named `CannotEnterComponent` trap. The plan's concise statement is accurate. If anything, the source behavior is broader than the plan needs because the poison flag is store-wide rather than instance-specific; that does not weaken the amendment.

### 3. KR01/KR02/KR03 semantics and exact names are coherent

KR01 and KR02 are coherent raw one-Instance negative controls. A component-level `result<list<u8>,string>` error value is ordinary returned data, not a wasm trap; it does not itself trigger the trap-poison path described above. Reusing the instance after raw `ok` or raw `guest_err` is therefore meaningful, and the current `freshness.rs` control structure uses exactly that distinction.

KR03's amended semantics are also coherent. The control cannot observe post-trap inherited memory through the public component export because wasmtime refuses re-entry first. Requiring it instead to assert post-trap re-entry refusal is the only implementable raw-control semantics consistent with the pinned engine. P13 remains the adapter-freshness half: it uses a fresh adapter attempt and must return initial state after the trap.

The retained KR03 cargo test name, `known_reuse_control_negative_control_not_execution_authorization_detects_inherited_memory_after_trap`, is admittedly stale. This is acceptably explicit rather than a defect because §0.2 directly names the stale wording, states that the identifier is retained only as a stable control ID/name in this docs phase, and requires executable assertions of the amended post-trap-refusal semantics. The exact pinned names in §0.2 match the current matrix entries for KR01-KR03.

### 4. Removing KR04/KR05/KR06 does not weaken P11-P15 as written

The removal rationale is sound. Post-entry `local_budget`, post-call fuel-accounting `host_error`, and post-call response-serialization `host_error` are adapter classifications or harness-only faults, not raw guest outcomes. A probe deliberately bypassing the adapter cannot faithfully reproduce those adapter-level branches as raw outcomes. Indeed, the current pre-amendment KR04-KR06 test bodies are duplicates of the raw-ok inheritance check rather than distinct branch reproductions, which confirms that the old inventory did not provide the branch evidence its names implied.

The removal does not waive the underlying branches:

- P14 remains mandatory for mutating raw `Ok` reclassified as post-entry `local_budget` by output cap, followed by a fresh initial-state attempt.
- P15/B13 remain mandatory for mutating raw `Ok` converted to post-call `host_error`, followed by a fresh initial-state attempt.
- KR01 still validates detector sensitivity for the shared underlying raw outcome, because both P14 and P15 begin from raw `Ok`; the adapter-only classification cannot change guest memory after the guest has returned.

The current vector matrix already implements the two post-call host-error subclasses separately: fuel accounting in `V26-INT-P15-01/02` and response serialization in `V26-INT-B13-03/04`. Since the amendment removes only KR04-KR06 and otherwise preserves the matrix, that branch evidence is preserved. This should not be collapsed during implementation; see the non-blocking observations below.

### 5. The `field_errors` correction is sufficiently determinate for all 32 red assertions

The red summary has exactly 32 failed cases, all with failures of the form `missing field error {'code': '<json-path>', 'path': None}`. The matrix contains 33 `field_errors_include` assertions in total; the additional already-passing `V26-INT-N10-01` assertion is correctly shaped as `{code:"unknown_field", path:"$.unexpected_key"}`. This independently confirms the intended direction of the contract.

The actual red-run responses consistently emit one correctly directed field error. Grouped by the 32 failed IDs, the unambiguous corrections are:

- `V26-INT-N02-01..02`: `{code:"unsupported_abi_version", path:"$.abi_version"}`
- `V26-INT-N03-01..02`: `{code:"invalid_execution_id", path:"$.execution_id"}`
- `V26-INT-N03-03..06`: `{code:"invalid_attempt", path:"$.attempt"}`
- `V26-INT-N04-01..13`: `{code:"invalid_budget_context", path:"$.budget_context.<field>"}` for `wall_clock_deadline`, `fuel_limit`, `guest_memory_limit`, `table_limit`, `host_sql_time_limit`, `host_sql_row_limit`, `host_sql_bytes_limit`, `input_bytes_limit`, `output_bytes_limit`, `compile_time_limit`, `instantiation_time_limit`, `serialization_bytes_limit`, and `max_nesting_depth`
- `V26-INT-N05-01`: `{code:"unknown_field", path:"$.budget_context.extra"}`
- `V26-INT-N05-02..04`: `{code:"invalid_budget_context", path:"$.budget_context.fuel_limit"}`
- `V26-INT-N05-05`: `{code:"invalid_budget_context", path:"$.budget_context.max_nesting_depth"}`
- `V26-INT-N06-01..04`: `{code:"invalid_budget_context", path:"$.budget_context.wall_clock_deadline"}`
- `V26-INT-N10-02`: `{code:"invalid_schema_version", path:"$.schema_version"}`
- `V26-INT-N11-01`: `{code:"unknown_field", path:"$.raw"}`

This reading is corroborated by the implementation's fixed validation mapping in `v26/integration/host/src/model.rs:618-642`, `:644-732`, `:825-904`, and its admission-class derivation at `:958-978`. No red vector case remains materially ambiguous beyond the five examples. The only family not literally shown in §0.3 is `invalid_attempt` (`N03-03..06`), but the matrix already freezes those cases' expected class as `invalid_attempt`, the host validation code uses that fixed code at `$.attempt`, and the red responses agree. Adding one explicit example would be clearer but is not blocking.

### 6. Count reconciliation is arithmetically correct; one derived field deserves attention

The current matrix values are:

- `expected_counts.by_scope.cargo_unit_control = 6`
- `expected_counts.expanded_total = 145`
- `expected_counts.primary_batch = 112`
- `expected_counts.outside_primary_batch = 33`
- the six cargo controls are exactly `V26-INT-KR01..KR06`

Removing exactly KR04-KR06 yields `cargo_unit_control = 3` and `expanded_total = 142`; all other `by_scope` counts remain unchanged. Because all three removed cases are outside the primary batch, the same removal also forces `outside_primary_batch = 30`. This latter value is not named in §0.4, but it is a direct arithmetic consequence, not an independent recalculation or a contradiction.

Read-only runner inspection found no hardcoded competing 6/145 inventory in `run_checks.py`. The runner derives total and primary counts from the matrix at `run_checks.py:455-458` and copies `expected_counts.by_scope` into its inventory at `:1549-1552`; cargo controls are dispatched dynamically from each matrix case's `control.test_name` at `:1506-1511`. Thus the amendment's count reconciliation is implementable. No surviving plan text contradicts exactly three cargo controls or a 142-case expanded total.

### 7. `V26-INT-MISS-05` is consistent and does not weaken existing gaps

Adding `V26-INT-MISS-05` is consistent with the investigation's demand for explicit semantic-freshness probes. The amendment leaves a real test-oracle limitation: the trap branch's positive inherited-memory control cannot be executed through the public component export because the engine refuses re-entry. Recording that limitation explicitly is conservative and preferable to silently treating the corrected KR03 as proof of impossible memory inheritance.

The new identifier is also consistent with the plan's evidence model. §15.1 now includes it among integration-local gaps; §10.2 requires integration gaps in summary/handoff arrays; §13.3 requires the deviation ledger; §0.5 explicitly says it must appear in every gate summary/handoff `integration_open_gaps` array. It does not close, renumber, or downgrade `V26-INT-MISS-01..04` or `W6-MISS-02..09`: §0.5, §0.7, and §15.1 all preserve those arrays and dispositions unchanged.

### 8. The final-plan-review hash correction is accurate and sufficient

The final-plan review records reviewed plan hash `794fdaa697a27f5a0a0e920b0aba9e727f69f44e1511ea65ab3411c95ef87dc2` at lines 9-13. Read-only inspection of the pre-amendment HEAD bytes shows SHA-256 `5e981370b78547e9af95f535a2c55bd9edf4bd8e0ff1cae7dd0c28ccfe9c7b8b` and 626 lines. The amended bytes now hash to `5317eb3b8d4f74935262a21fbadc526455556ab88eaaada7fd641c4de6028c7e` and have 682 lines.

The amendment's note is therefore accurate. It is also sufficient for its narrow consequence: the prior ACCEPT cannot be treated as review of the amended bytes, and this fresh independent review is required before relying on the amendment or treating later implementation evidence as reviewed under it. The note does not need to explain how the earlier hash arose to support that conclusion.

### 9. Other requirements are preserved

The working-tree diff against the pre-amendment HEAD bytes shows only the owner amendment and corresponding updates to the freshness/KR/count/gap wording. The hard non-goals in §1.1 remain intact: no contract/design/W2-W6 modification, no W7, no PostgreSQL/DuckDB/provider/network/dependency installation, no host import or capability authority, no production fingerprint/receipt/typed-error/trust-chain claim, and no reuse of W6's gate.

P11-P15 remain required; ENG01 remains strict; P18 is still the named cargo test `post_call_empty_output_zero_cap_retains_ok_without_suppression_or_receipt`; run-scoped immutable handoffs and the one-batch-one-Engine topology remain unchanged; every `W6-MISS-02..09` item remains open; `V26-INT-MISS-01..04` remain open. The amendment grants no production or W7 authorization.

## Non-blocking observations

1. §0.4 does not explicitly mention `expected_counts.outside_primary_batch`. When the matrix is corrected, that field must move from 33 to 30 as a direct consequence of deleting the three non-primary KR cases. This is forced arithmetic, not a silent independent recount. It would also be prudent for the runner to validate `by_scope` and `outside_primary_batch` against the actual case inventory rather than only copy/check the top-level total and primary count.
2. The reconciliation language should not be read as permission to rewrite the immutable pre-amendment red run summary. That historical INCOMPLETE evidence must remain byte-identical; the reconciliation applies to mutable vectors/source/docs and to fresh run-scoped summaries.
3. The `invalid_attempt` correction is determinate in context, but adding one explicit §0.3 example for `$.attempt` would make the correction table self-evident without reference to implementation behavior. If future vectors admit unknown keys outside the current simple identifier alphabet, the exact JSON-path escaping dialect should also be stated; the current 32 corrections use only simple dotted field names and are not affected.
4. Do not collapse the two distinct post-call host-error expansions while deleting KR05/KR06: fuel accounting and response serialization should both remain represented, as they currently are through `V26-INT-P15-01/02` and `V26-INT-B13-03/04` or equivalent expanded cases.
5. Retaining the stale KR03 identifier is acceptable because the amendment is explicit, but reviewers of the eventual implementation should judge the executable assertion, not the identifier text.

## Decision

**ACCEPT.** The exact amended plan bytes are source-backed and internally consistent for the owner-authorized correction. No blocking defect was found. This verdict approves only the amended offline observation-spike plan as a planning basis; it does not execute or pre-approve the implementation gate, the independent implementation review, any existing evidence run, production integration, C1/C4/P1 decisions, W7, or any production claim.
