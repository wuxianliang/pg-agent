# v26 Offline Integration Observation Spike — Independent Implementation Review

日期： 2026-12-07

Reviewed run: `integration-20261207T134656Z-99523x792372`

**Verdict: FAIL**

This is the independent implementation review required by the amended v26 integration observation-spike plan. I did not implement Lane A or Lane C. The review was read-only except for writing this file. I did not rerun the authoritative gate, the W6 gate, builds/tests, provider/network/PostgreSQL/DuckDB/dependency commands, or any evidence-producing command. I did not stage or commit anything.

## Reviewed object identities

Independently recomputed from current bytes:

| object | SHA-256 |
|---|---|
| `docs/plans/v26-integration-observation-spike-plan-2026-12-07.md` | `5317eb3b8d4f74935262a21fbadc526455556ab88eaaada7fd641c4de6028c7e` |
| `docs/reviews/v26-integration-observation-spike-amended-plan-review-2026-12-07.md` | `93806f4492cc453d5189dfe79c735cf83382a916a6c7c6165798585dfd703230` |
| `docs/investigations/v26-integration-seams-2026-12-07.md` | `1c907e85deb5580a8e3fd8c5bcec57333c9c3fe75a9e052efe2f0eba7f83b3f1` |
| `v26/integration/host/src/adapter.rs` | `ca6e2e1926e0aac954774a24db7915a33615c549778c2614440af1be414dddc1` |
| `v26/integration/host/tests/freshness.rs` | `3811f48abd651eb97824cecb80727fdd66edaec8d7439d24db8ad67c1c3438d3` |
| `v26/integration/run_checks.py` | `b5c885cb2fe78f777d71a2cb2773b2e229d75c3d5fdc8ae0aa8698d6bbefde3a` |
| `v26/integration/vectors/matrix.json` | `1178e2fc4472c8715b872a0833cd3a51af05b8e154741f7a935885ecccbdeeb6` |
| `v26/integration/fixtures/registry.json` | `aa07c01553e88c486197a94c0236255266887cd0854a551cb585ae61b0d59ceb` |
| run `summary.json` | `a609de9a1be2751184af8af956ac44c6affe62cfa165ffe2753a171c175bd018` |
| run `harness-log.json` | `0fbdfbadfd37f4afaf782b961bd27055044d16cf64bbf5f5799ec7894449c24e` |
| run `harness-config.json` | `40b6f74837d909f278ecea352a8ce384c25db2134a46ee50eb137f9b2d6f567d` |
| run `batch-response.json` | `3be09b52c992a560fea2008bb953b7cb18ed6e9896eb4ca25c97a9d12bcd9db1` |
| run `observations.jsonl` | `3161c6e1237a893d41706a0b7a768d939865ad52d44d04ff571f0bd982ed305e` |
| run `protected-inputs.json` | `71b86dba00ea0a6809f23a84d8199b9f2eb24c364cb57573a5b5b1cbbf8da7b7` |
| run handoff | `b9591e806ea7d9fc578912a67d0bca10ec14dac0e5f3ecc6022cb58ab831fe77` |
| preserved red summary, comparison only | `4a3af73a88ae0e77426a1ecb08cdd0440a9321b3e4393d9592d91bce38687662` |

The run summary's 21-entry `integration_source_hashes` inventory matches the current reviewed bytes exactly. All 150 protected-input entries have identical before/after records and still match current bytes.

## Scope and non-goals

Reviewed scope is the amended offline observation-spike implementation and the exact run named above: request/response shape, 13-field budget shape, empty capability non-authority, zero-fuel choice, epoch-off claims, expected-ABI binding and W6 byte/ABI/cwasm order, limiter/fuel/trap/host classification, bounded complete output, freshness probes and surviving known-reuse controls, no-receipt behavior, gate independence and inventory, harness provenance, CLI/registry/writer controls, append-only evidence, open gaps, protected inputs, path exclusivity, and absence of network/provider/PostgreSQL/DuckDB/dependency installation.

This review does not adjudicate C1, C4, production semantics, production readiness, W7, PostgreSQL integration, P1 host imports, release readiness, or the owner gates in plan §15.2. A PASS here would not have authorized any of those things; this FAIL certainly does not.

## Evidence inspected

- The amended plan, its independent ACCEPT review, and the pinned integration-seam investigation.
- Integration source: `v26/integration/host/src/{adapter.rs,model.rs,budget.rs,harness.rs,lib.rs,bin/v26_integration_observe.rs}`, `host/tests/{freshness.rs,request_matrix.rs}`, `run_checks.py`, `vectors/matrix.json`, base request vectors, `fixtures/registry.json`, and `fixtures/bodies/freshness.c`.
- Load-bearing W6 source: `v26/w6/host/src/runtime.rs` preflight ordering and `v26/w6/host/src/cli_support.rs` expected-ABI binding.
- The exact run's summary, handoff, harness log/config, batch response, observations, protected inputs, fixture manifest, and selected case records across positive, admission, load, budget, freshness, registry, CLI, writer, ENG01, B12, S01, P18, and KR01–KR03 families. I also mechanically parsed all 142 case records and all 142 observation rows for inventory, shape, receipt, output-hash, request-hash, field-error, lifecycle, and count reconciliation checks.
- The preserved red run summary `integration-20261207T124521Z-12980x423223/summary.json` only for comparison/immutability context. Its hash remains the previously recorded `4a3af73a88ae0e77426a1ecb08cdd0440a9321b3e4393d9592d91bce38687662`; it was not modified.

## Positive verification summary

The following parts of the implementation and exact run were independently corroborated and are not themselves the cause of failure:

1. **Object/count/gap reconciliation.** The green run has exactly 142 case files and 142 observation rows, with no duplicates or missing IDs. Summary counts are `cargo_unit_control=3`, `expanded_total=142`, `outside_primary_batch=30`, `primary_batch=112`, `passed=141`, `failed=0`, `missing=0`, `not_applicable=1`. Matrix-derived scope counts match those exact values. `V26-INT-KR01..KR03` are the only cargo unit controls; KR04–KR06 are absent. Summary and handoff both carry `V26-INT-MISS-01..05` and unchanged `W6-MISS-02..09`; `production_authorized=false` and `w7_created=false` are present. The handoff summary hash matches the actual summary bytes.
2. **Corrected field errors.** The matrix now has 33 `field_errors_include` assertions, none with a null path. The 32 formerly red assertions use fixed local codes plus JSON paths in the amended direction, and `V26-INT-N10-01` remains the correctly shaped unknown-field control. Exact comparison against all corresponding run responses found zero mismatches. The red summary still records the historical 32 failures and was not rewritten.
3. **Closed request model and capability non-authority.** `model.rs` implements duplicate rejection at all object nesting levels, exact top-level keys, exact 13 budget fields, lowercase hex input, canonical UUID text, positive SQL-i32 attempt, u64/u32 range checks without truncation, signed integer deadline validation, and a closed exactly empty capability set. Response records have the expected closed top-level shape across the batch, and no `business_error`, `budget_exhausted`, SQLSTATE, production receipt, or production trust enum mapping appears.
4. **Expected ABI and W6 order.** The adapter reads the expected-ABI bytes, hashes them, calls `verify_expected_abi_binding(..., false, false)`, and uses `DecodeMode::CwasmBound` (`adapter.rs:1528-1562`, `:1653-1668`). W6 `preflight_component` performs identity verification, byte parse, core inspection, same-Engine fresh precompile, fresh-digest/approved-coordinate comparison, supplied/fresh byte comparison, and only then unsafe deserialization (`v26/w6/host/src/runtime.rs:200-481`). Dynamic lifecycle evidence in L02/L03/L05/L09/L11 is consistent with that order, including no premature deserialize.
5. **One-Engine batch evidence.** `batch-response.json` has `case_count=112`, `engine_new_count=1`, and one top-level runtime identity `w6eng-p1674-bmachmono40a54bb871`/pid 1674/start token `machmono40a54bb871`. Every nested primary response carries the same engine id/pid/start token. Store and instance IDs observed in the batch are unique. CLI/KR/unit controls are outside the primary batch and separately inventoried.
6. **Complete bounded output and no receipts.** Every emitted output object in the batch has hex length exactly twice the decoded byte length and a matching length/hash. Output-cap and serialization-cap cases suppress bytes while retaining raw output length/hash. Every response has exactly `{status:"not_applicable_offline_observation",persistent_receipt_written:false,projection_emitted:false}`. P03 records the intended complete 512-byte output rather than W6's 256-byte preview.
7. **Freshness and surviving reuse controls.** P11–P15 and the response-serialization post-call host-error branch are present in the batch with initial-state fresh outputs on the subsequent attempts and distinct instance IDs. `freshness.rs` implements KR01/KR02 as raw one-Instance inherited-memory controls and KR03 as the amended post-trap re-entry-refusal control; KR03 asserts `cannot enter component instance` after a trap (`freshness.rs:325-364`). WebAssembly-global/table-content freshness and deallocation/RSS remain open gaps rather than passes.
8. **Evidence writer and controls.** Evidence root is mode 0700; regular evidence files and the handoff are mode 0600. CLI malformed/invalid-UTF8/unreadable/duplicate/raw-option controls exited 2 without stdout; injected runtime initialization exited 3. Fifteen writer controls are recorded as pass, including preservation, distinct synthetic green roots/handoffs, and pre-write secret rejection. Harness log commands are limited to offline Cargo commands, the batch binary, CLI control processes, and filtered offline Cargo tests; no provider, PostgreSQL, DuckDB, network, or dependency-installation command appears.
9. **Protected inputs and unrelated paths.** All 150 protected inputs are stable. Current tracked `v26/contracts`, `v26/designs`, `v26/w2`, `v26/w4`, and `v26/w5` paths have no modifications. W6 has only preexisting-style untracked probe/build artifacts; no tracked W6 modification is present. Existing unrelated dirty `.gitignore`, `uv.lock`, and W3 files remain outside the integration lane, although see the non-blocking note about baseline evidence below.

These positive facts do not cure the blocking implementation defects below.

## Blocking findings

### B1 — The guest-call zero-fuel branch falsifies `raw_guest_outcome`

The frozen response contract says `raw_guest_outcome` is `not_attempted`, `ok`, `guest_err`, or `trap` and “preserves the pre-classification result” when local-budget classification wins (plan §5, line 251). The invocation order separately says the raw result is first classified as `Ok`, `Err(String)`, or trap; trap remains trap unless typed out-of-fuel proves `local_budget` (plan §6 step 10, line 282). Zero fuel is explicitly allowed to exhaust either during `instance_create` with `guest_call_attempted=false` or during `guest_call` with `guest_call_attempted=true` (plan §7, line 295), and the matrix notes that P06's raw outcome is stage-dependent.

`adapter.rs` initially preserves the correct raw outcome: an error from `TypedFunc::call` becomes `RawCall::Trap` (`adapter.rs:1897-1909`), and `state.raw_guest_outcome` is then set to `"trap"` through `raw_outcome_name` (`adapter.rs:1913-1919`). But the out-of-fuel branch in `finish_post_call_raw_result` overwrites it with `"not_attempted"` before returning `local_budget` (`adapter.rs:1146-1161`). Thus, in the explicitly allowed `guest_call` exhaustion stage, the response would simultaneously say the host attempted the call and that the raw guest outcome was not attempted, erasing the observed pre-classification trap evidence. `request_matrix.rs:258-276` calcifies the same incorrect unconditional expectation.

The reviewed run happened to exhaust during `instance_create`, where `not_attempted` is truthful (`cases/V26-INT-P06.json`: stage `instance_create`, `guest_call_attempted=false`). That accident does not validate the other plan-authorized branch. This is a material local-observation semantics defect in the reconstructed adapter, not a C4/production adjudication. It requires source correction, a fresh gate, and fresh review.

### B2 — Harness configs do not record the required before/after override hashes

Plan §3.3 requires the harness config to record every override **and before/after hash** (plan line 167). The generated harness cases contain only `case_id`, `request_path`, `base_fixture_id`, `harness_only`, optional `overrides`, and optional `faults` (`run_checks.py:1396-1405`); the harness config written at `run_checks.py:1408-1415` adds only schema/run ID/registry path/override root/case list. No before/after hash fields are generated.

The exact run confirms the absence rather than filling the gap. For example:

- `harness-config.json` case `V26-INT-L02` has only a replacement `component_path`, with no base-component hash and no mutated-component hash fields;
- `V26-INT-L04` and `V26-INT-L09` embed replacement identity records and override paths but no labelled before/after hash record;
- `V26-INT-REG04` records only the symlink mutation kind/path, not the symlink target hash or a manifest entry;
- fault-only cases such as `V26-INT-P15-01` and `V26-INT-B04` carry fault keys but no provenance hashes.

Mechanical inspection found 24 harness cases with overrides and/or faults and no top-level hash metadata. Some hashes can be partially reconstructed elsewhere: `protected-inputs.json` covers immutable base inputs, `fixtures/manifest.json` covers writer-created override files, and selected case `facts` record a few explicit before/after values. That dispersed evidence is not the required harness-config record, is incomplete across override kinds, and omits the REG04 symlink from the fixture manifest because the symlink is created directly with `os.symlink` rather than through the writer (`run_checks.py:1174-1183`). Harness-only mutation/fault provenance is therefore not compliant with the amended plan even though the visible mutations themselves are run-scoped.

### B3 — The “current run” override-root rule is not enforced

Plan §3.3 requires run-scoped overrides to be anchored beneath the **current** `v26/integration/evidence/<run-id>/fixtures` root. The harness parser knows the config `run_id`, but `valid_override_root` accepts any nonempty fourth path segment (`harness.rs:149-157`), and `parse_harness_config_bytes` checks only that shape (`harness.rs:415-423`) without requiring the segment to equal the config's `run_id`. The adapter repeats the same shape-only test in `valid_override_root_parts` (`adapter.rs:472-483`) and likewise never compares it with `ExecutionControls.run_id`.

Consequently, a harness config for one run can legally designate and consume override files under another run's evidence directory. That violates the explicit current-run anchoring rule and weakens the immutability/provenance separation between runs. The reviewed run's generated config does use the correct root, so this is a latent implementation violation rather than a claimed wrong outcome in the batch evidence; it is still blocking because registry override confinement is part of the reviewed acceptance surface.

### B4 — The B12 pre-guest audit does not assert the required lifecycle closure

Plan §8.3 requires every rejection before guest entry to show `guest_call_attempted=false`, no manufactured output/result, no real/projected receipt, `deserialize_performed=false` for failures before deserialization, and stage-specific later lifecycle flags false. Plan §9.4 makes B12 the cross-case audit for exactly those pre-entry cases.

The actual `evaluate_pre_guest_audit` checks only three things for each pre-guest primary case: `guest_call_attempted` false, output null, and the two receipt flags false (`run_checks.py:825-843`). It does not check `deserialize_performed` for pre-deserialization failures or any stage-specific later lifecycle flags. The per-case matrix assertions are also incomplete for this purpose: for example `V26-INT-L02` checks only `store_created`, `instance_created`, `step_export_bound`, and `guest_call_attempted` false; it does not assert that `deserialize_performed` or the intermediate post-deserialization surface/descriptor flags remain false after an `identity_verify` failure. `V26-INT-L01` and `V26-INT-REG01..04` have even thinner lifecycle assertions.

My independent inspection of the exact evidence did not find an actual lifecycle inversion: the recorded responses correctly show, for example, no deserialize after identity/byte/core failures, deserialize true but surface false after surface rejection, and descriptor false after descriptor rejection. Nevertheless, the authoritative comparator did not enforce the full required assertion set. Since the green claim relies on that comparator, the gate evidence is incomplete even though the particular preserved responses happen to be coherent. This is a gate/matrix defect requiring correction and a fresh run; it is not merely a documentation nit.

## Non-blocking observations

1. `adapter.rs` infers some preflight lifecycle booleans from W6 failure class/detail strings (`adapter.rs:811-828`). The current cases produce coherent evidence, but structured lifecycle data from W6 would be less brittle if W6 is ever allowed to evolve. This does not excuse modifying W6 in this milestone.
2. The REG04 symlink is an intentional escape probe and the adapter correctly rejects it before reading the target. Its presence is not itself evidence of a symlink-following write, but it should be represented explicitly in fixture/provenance metadata in the corrected implementation.
3. `v26/integration/fixtures/bodies/freshness.c` and `build_fixtures.py` are not themselves in `protected-inputs.json`; the consumed prebuilt component/cwasm and provenance files are protected. Because the gate does not compile the C source this is not a current correctness failure, but protecting the source/provenance inputs directly would make artifact drift easier to detect.
4. The current worktree still has unrelated modified `.gitignore`, `uv.lock`, and W3 files and untracked W6 probe/build artifacts. No evidence in this run shows integration writes to them, and no tracked protected-path modification exists now. However, the run evidence itself does not contain a spike-start git-status baseline, so final closeout still needs the planned exact path audit rather than inferring preservation solely from this review.
5. `V26-INT-S01` is appropriately `not_applicable` as a source-only defense-in-depth inspection; it is not counted as a pass. The source inspection result supports the required precompile/compare/deserialize order.
6. The preserved red run remains byte-identical at the previously recorded hash. The green run's corrected field-error assertions do not rewrite history.

## Decision

**FAIL.** The exact green run is extensive and much of it is internally corroborated, but green evidence is not proof of correctness for the reconstructed adapter. The guest-call zero-fuel branch misreports the frozen raw-outcome field, harness override provenance is incomplete in the required harness config, current-run override anchoring is not enforced, and the B12 comparator does not assert the full pre-guest lifecycle/no-receipt contract. These are source-backed blocking defects against the amended plan.

Closeout must not proceed on `integration-20261207T134656Z-99523x792372`. Any correction requires a fresh full authoritative gate and a fresh independent implementation review of the new exact source/run. This verdict grants no production, PostgreSQL, C1/C4, P1, W7, or release authorization.
