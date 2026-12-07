# v26 Offline Integration Observation Spike — Remediation Independent Implementation Review

日期： 2026-12-07

Reviewed run: `integration-20261207T152704Z-34454x617822`

This is the independent implementation review required after the prior FAIL review of `integration-20261207T134656Z-99523x792372`. I did not implement Lane A or Lane C. My review was read-only except for writing this file. I did not rerun the authoritative gate, the W6 gate, builds/tests, provider/network/PostgreSQL/DuckDB/dependency commands, or any evidence-producing command. I did not stage, commit, or push anything.

The coordinator-reported authoritative gate outcome for the reviewed run was exit 0, `RESULT PASS`, and token `pass_offline_observation_spike_only_not_production`. I did not treat that report as proof by itself; I inspected the preserved source and exact run-scoped evidence mechanically.

## Reviewed object identities

Independently recomputed from current bytes:

| object | SHA-256 |
|---|---|
| `docs/plans/v26-integration-observation-spike-plan-2026-12-07.md` | `5317eb3b8d4f74935262a21fbadc526455556ab88eaaada7fd641c4de6028c7e` |
| `docs/reviews/v26-integration-observation-spike-amended-plan-review-2026-12-07.md` | `93806f4492cc453d5189dfe79c735cf83382a916a6c7c6165798585dfd703230` |
| `docs/reviews/v26-integration-observation-spike-review-2026-12-07.md` | `2d5d9ae28815ca3254f9a5272f330b9f73e2563ac498cb0874a4d493744869f4` |
| `docs/investigations/v26-integration-seams-2026-12-07.md` | `1c907e85deb5580a8e3fd8c5bcec57333c9c3fe75a9e052efe2f0eba7f83b3f1` |
| `v26/integration/host/src/adapter.rs` | `5e2fec0b751032c3ff6b041892e10b04d1425fdbe0c0047429ea17156ac1dcc4` |
| `v26/integration/host/src/harness.rs` | `070c6ff9bf3979979aaf0f29865228bf7273316b9dcd6ce0b147b9cd8408689b` |
| `v26/integration/host/tests/request_matrix.rs` | `a7d6dfd7c82a69c26d49659728de7e6c585c9e64e8be1347e31db74a70db39f8` |
| `v26/integration/run_checks.py` | `163f84cd99aa69f7ff169ec6a5b0682ca95b48dceeb9dfe1565ac7318f250a6b` |
| `v26/integration/vectors/matrix.json` | `c073447f7340c4b9c98ac5617ea87fb3e38e0543a1e551c50a3559c317bb5f28` |
| `v26/integration/fixtures/registry.json` | `aa07c01553e88c486197a94c0236255266887cd0854a551cb585ae61b0d59ceb` |
| `v26/integration/host/src/model.rs` | `10bebc2aec221f71f9beefc4aa3a77f7993e213b5f64328a0c282ceff12e2135` |
| `v26/integration/host/src/budget.rs` | `d85e7287aea9e35a802dc68e57e6087c081897885d18c0c555738a21d7766c0a` |
| `v26/integration/host/src/lib.rs` | `699bc8cf992dde5aa25f09ec22d01907f92b5e13015204926340fa00eec6ba80` |
| `v26/integration/host/src/bin/v26_integration_observe.rs` | `536f7a312c4c3cc389e35609c77f9f5c8a2702c576856b7e14c2dbde5182f648` |
| `v26/integration/host/tests/freshness.rs` | `3811f48abd651eb97824cecb80727fdd66edaec8d7439d24db8ad67c1c3438d3` |
| `v26/w6/host/src/runtime.rs` | `481202c8b644ab96944289845c501efa6d3efdee4e8dba2fa2796a2b75012c99` |
| `v26/w6/host/src/cli_support.rs` | `5b647f6423d5a6b6805e0504029a813d99921fa3908bde62100073678da83d83` |
| run `summary.json` | `5607e0a401376473b475251bd0961a32a623fbedcdfb33a77e2814d8e28f278d` |
| run `harness-log.json` | `a52b8b39a63c0ffddbface2627caa5cf224caede680b7d84689035fa45124ffd` |
| run `harness-config.json` | `2eda38072d493ccda0fa57489bd06befe44341460cc6c78298e392df078c4af9` |
| run `batch-response.json` | `fc29eb7fb8e9ae305ccb6fe8cb542098dd59aabf46262d2951f33201da1183de` |
| run `observations.jsonl` | `f226273c72be4781c0475ca7aab93419f45d867f2762f0f06035caa7ec30b75e` |
| run `protected-inputs.json` | `e6dbaf6736ba88816806f119cca318e6d2559dc501597a74b351cdaea18d5f7f` |
| run handoff | `9574e85e0a79a0a1239c8355485ec80fe25fd632d1b0571ba4435f61c537183b` |

The summary's 21-entry `integration_source_hashes` inventory matches the current reviewed bytes exactly; my comparison found zero drift. The 150 protected-input before/after records are pairwise identical and also match the current bytes.

## Scope and non-goals

The reviewed scope is the exact remediated offline observation-spike source and the exact new run: request/response shape, 13-field budget shape, empty capability non-authority, zero-fuel choice, epoch-off claims, expected-ABI binding and W6 byte/ABI/cwasm order, limiter/fuel/trap/host classification, bounded complete output, freshness and surviving known-reuse controls, no-receipt behavior, one-Engine batch accounting, harness provenance, current-run override confinement, pre-guest lifecycle closure, CLI/registry/writer controls, append-only evidence, exact counts/open gaps, protected inputs, immutable prior runs, and absence of network/provider/PostgreSQL/DuckDB/dependency installation.

This review does not adjudicate C1, C4, production semantics, production readiness, W7, PostgreSQL integration, P1 host imports, release readiness, or owner gates in plan §15.2. A PASS here is only for this offline observation-spike exact source/run.

## Evidence inspected

- The amended plan, its independent ACCEPT review, the prior FAIL implementation review, and the pinned integration-seam investigation.
- Current integration source: `v26/integration/host/src/{adapter.rs,model.rs,budget.rs,harness.rs,lib.rs,bin/v26_integration_observe.rs}`, `host/tests/{freshness.rs,request_matrix.rs}`, `run_checks.py`, `vectors/matrix.json`, base request vectors, and `fixtures/registry.json`.
- Load-bearing W6 source: `v26/w6/host/src/runtime.rs` preflight ordering and `v26/w6/host/src/cli_support.rs` expected-ABI binding.
- The exact run's summary, handoff, harness log/config, batch response, observations, protected inputs, fixture manifest, override files, symlink fixture, and case records. I mechanically parsed all 142 case records, all 142 observation rows, all 112 primary batch responses, the 24 override/fault harness cases, and the 84 primary cases marked `pre_guest`.
- The two prior evidence runs only for immutability comparison: `integration-20261207T124521Z-12980x423223` and `integration-20261207T134656Z-99523x792372`.

## Positive verification summary

1. **Inventory/counts/gaps.** Matrix and summary agree exactly: `expanded_total=142`, `primary_batch=112`, `outside_primary_batch=30`, `passed=141`, `failed=0`, `missing=0`, `not_applicable=1`; scope counts are `cargo_unit_control=3`, `cli_control=8`, `derived_audit=2`, `source_control=1`, `unit_control=1`, `writer_control=15`. There are exactly 142 case files and 142 unique observation rows. KR01–KR03 are the only cargo unit controls; KR04–KR06 are absent. P18 is present as the `post_call_empty_output_zero_cap_retains_ok_without_suppression_or_receipt` unit control. Summary and handoff carry exactly `V26-INT-MISS-01..05` and `W6-MISS-02..09`; both have `production_authorized=false` and `w7_created=false`. No `v26/w7` directory exists.
2. **Corrected field errors.** The matrix contains 33 `field_errors_include` assertions. None has a null path, and exact comparison against the run responses found zero mismatches. The fixed codes observed are `invalid_attempt`, `invalid_budget_context`, `invalid_execution_id`, `invalid_schema_version`, `unknown_field`, and `unsupported_abi_version` paired with JSON paths. `model.rs:612-904` implements fixed local codes plus paths, exact 13-field budget validation, closed capability validation, UUID/attempt/hex validation, and duplicate-aware closed request validation.
3. **Capability non-authority and response boundary.** `model.rs:783-823` accepts only `kind=offline_empty_capability_set_v1` and exactly empty `grants`; extra handles/roles/tokens/identity-like keys are rejected. All 112 primary responses have constant receipt observation `{status:"not_applicable_offline_observation",persistent_receipt_written:false,projection_emitted:false}`. Mechanical scans found no `business_error`, `budget_exhausted`, SQLSTATE, `step_receipt`, or `nonpersistent_observation_projection` in responses.
4. **Expected ABI and W6 order.** The adapter hashes the exact expected-ABI bytes and calls `verify_expected_abi_binding(runtime, &expected_sha256, false, false)` before parsing/preflight (`adapter.rs:1559-1593`); the W6 helper rejects digest mismatch when mutation is not allowed (`cli_support.rs:148-164`). W6 `preflight_component` performs identity verification, byte parse, core inspection, same-Engine fresh precompile, fresh-digest/approved comparison, supplied/fresh byte comparison, and only then unsafe deserialization (`runtime.rs:200-389`), followed by surface and descriptor checks (`runtime.rs:392-481`). The adapter invokes it in `DecodeMode::CwasmBound` (`adapter.rs:1684-1699`).
5. **ENG01 one-Engine evidence.** `batch-response.json` has schema `v26-integration-batch-response-v1`, `case_count=112`, and `engine_new_count=1`; the single runtime identity is `w6eng-p38719-bmachmono62531db842`, pid 38719, start token `machmono62531db842`. All 112 nested responses carry the same identity. Store IDs and instance IDs present in the batch are unique (35/35 stores, 29/29 instances among cases that created them).
6. **Complete bounded output and freshness.** Every emitted output object has hex length exactly twice its decoded byte length plus matching length/hash; P03 returns 512 bytes, not W6's 256-byte preview. P11–P15 preserve initial freshness output `4652533100000000577ec151010100006d` on subsequent fresh attempts across ok, guest error, trap, post-entry output-cap local-budget, and post-call fuel-accounting host-error sequences, with distinct instance IDs. `freshness.rs:325-364` implements KR01/KR02 inherited-memory positive detector controls and KR03 post-trap re-entry refusal using `cannot enter component instance`.
7. **Writer/CLI controls and evidence hygiene.** All 8 CLI controls pass with the expected exit-2/exit-3 behavior; all 15 writer controls pass; comparator self-test P17 passes. Evidence root mode is 0700 and inspected evidence/handoff files are 0600. `RunWriter` uses path confinement, secret scanning before write, `O_EXCL`, optional `O_NOFOLLOW`, mode 0600, fsync, and explicit symlink manifest records (`run_checks.py:345-514`). The run's fixture manifest has 129 entries and no duplicate paths.
8. **Protected inputs and prohibited activity.** All 150 protected inputs are stable before/after and match current bytes. `sanitize_environment` strips key/token/secret/auth/pass/PG-like variables and sets `CARGO_NET_OFFLINE=true` (`run_checks.py:522-532`). The 15 harness-log commands are offline Cargo commands, the batch binary, CLI control processes, and filtered offline Cargo tests; my scan found no network/provider/PostgreSQL/DuckDB/dependency-installation command evidence.
9. **Immutable prior runs.** The first red run remains present with summary hash `4a3af73a88ae0e77426a1ecb08cdd0440a9321b3e4393d9592d91bce38687662` and no handoff. The prior green-but-FAIL-reviewed run retains the exact hashes recorded in the prior review: summary `a609de9a1be2751184af8af956ac44c6affe62cfa165ffe2753a171c175bd018`, harness log `0fbdfbadfd37f4afaf782b961bd27055044d16cf64bbf5f5799ec7894449c24e`, harness config `40b6f74837d909f278ecea352a8ce384c25db2134a46ee50eb137f9b2d6f567d`, batch `3be09b52c992a560fea2008bb953b7cb18ed6e9896eb4ca25c97a9d12bcd9db1`, observations `3161c6e1237a893d41706a0b7a768d939865ad52d44d04ff571f0bd982ed305e`, protected inputs `71b86dba00ea0a6809f23a84d8199b9f2eb24c364cb57573a5b5b1cbbf8da7b7`, and handoff `b9591e806ea7d9fc578912a67d0bca10ec14dac0e5f3ecc6022cb58ab831fe77`. The new handoff is a distinct run-scoped file with status `gate_green_pending_independent_review` and the correct summary hash.

## Disposition of prior blocking findings

### B1 — fixed: post-call out-of-fuel now preserves raw `trap`

The prior defect was that `finish_post_call_raw_result` overwrote the pre-classification raw outcome with `not_attempted` when a typed out-of-fuel trap was reclassified as `local_budget`. The current bytes do not do that. `RawCall` still represents `Ok`, `GuestErr`, and `Trap` distinctly (`adapter.rs:1068-1072`). After `TypedFunc::call`, the adapter constructs the raw call variant, records trap evidence, then derives `raw_outcome_name` directly from that variant and stores it in `state.raw_guest_outcome` before fuel accounting and final classification (`adapter.rs:1923-1966`). Fuel-accounting failure returns after that assignment and therefore retains the raw outcome (`adapter.rs:1967-1985`). In `finish_post_call_raw_result`, the `RawCall::Trap { out_of_fuel: true }` branch returns `local_budget` at `guest_call` without mutating `state.raw_guest_outcome` (`adapter.rs:1074-1193`, especially 1166-1181).

The stage semantics remain stage-dependent rather than incorrectly universal. The matrix entry for P06 explicitly allows `instance_create` or `guest_call`, leaves expected raw outcome unset, and notes that the value is stage-dependent. In the exact run, P06 lawfully exhausted during `instance_create`: `guest_call_attempted=false`, `instance_created=false`, `raw_guest_outcome=not_attempted`, `fuel_accounting_status=not_attempted`, and no output or receipt. P07 then succeeds with a distinct store/instance and independent fuel accounting.

The guest-call branch is genuinely covered in current test source. `request_matrix.rs:315-337` contains `fuel_two_exhausts_during_guest_call_and_retains_trap_raw_outcome`, which uses `fuel_limit=2`, requires stage exactly `guest_call`, requires instance/binding/call lifecycle true, requires `raw_guest_outcome="trap"`, fuel accounting ok with zero remaining fuel, and no output. `adapter.rs:2088-2119` additionally directly covers the post-call branch with `RawCall::Trap{out_of_fuel:true}` and asserts raw outcome `trap`. The authoritative run's unfiltered `cargo test --offline --locked` command exited 0, and the harness-log preview explicitly records the direct adapter test `post_call_out_of_fuel_trap_retains_trap_raw_outcome ... ok`.

Mechanical comparison of the new run found no case in which `guest_call_attempted=true` paired with `raw_guest_outcome=not_attempted` for a typed post-call out-of-fuel response. B1 is fixed in the reviewed bytes and exact run.

### B2 — fixed: harness override/fault provenance is closed, exactly covering, and reproducible

The runner now constructs provenance records for overrides and faults. `run_checks.py:142-250` defines closed six-field records and generators for file substitution, absent override, missing file, canonical JSON, registry mutation, and fault provenance; `materialize_override` returns per-key provenance for each override kind (`run_checks.py:1382-1563`); harness generation inserts provenance whenever overrides or faults exist and validates exact coverage (`run_checks.py:1768-1802`). The schema remains `v26-integration-harness-config-v1` (`run_checks.py:28`; harness config top level).

The host parser enforces the closed shape rather than merely ignoring the metadata. `harness.rs:312-361` rejects unknown provenance record keys, requires nonempty before/after states, requires path fields to be string/null, and requires hashes to be null or exactly 64 lowercase hex characters. `harness.rs:363-401` requires exactly `overrides` and `faults` objects and exact key coverage with the case's override/fault keys; `harness.rs:493-574` enforces the closed harness schema/case shape and invokes that validation. `request_matrix.rs:566-659` tests missing provenance, unknown/missing sides, coverage gaps, record extra keys, malformed hashes/state/path types, and registry-mutation coverage.

In the exact run there are 24 harness cases with overrides and/or faults and 28 provenance records; none lacks provenance. My independent mechanical recomputation found zero substantive mismatches for:

- file-byte before/after hashes, including component, cwasm, identities, expected-ABI, and descriptor substitutions;
- canonical JSON before/after hashes for identity-record overrides;
- absent and missing-file states, including `cwasm_path` absent/supplied-for-null and missing component cases;
- canonical JSON hashes for all ten fault-injection records;
- duplicate digest text hash;
- absolute-path and parent-escape path-text hashes;
- REG04 symlink target file bytes.

The state families in the run are exactly appropriate to the mutations: `file_bytes->file_bytes`, `canonical_json->canonical_json`, `file_bytes->absent`, `absent->file_bytes`, `file_bytes->missing_file`, `absent->canonical_json`, `text->duplicate_digest`, `file_bytes->path_text`, and `file_bytes->symlink_target_file_bytes`.

REG04 is now explicit in the fixture manifest. Exactly one manifest entry names `fixtures/overrides/reg04/component-link.wasm` with `file_type:"symlink"`, link target `/Users/wxl/Projects/pg-agent/v26/w6/artifacts/positive/c17/c17.component.wasm`, target SHA-256 `707b3ea6037e7e4593694dd7820cc259c35bc76687dfa9663c23df7f980357a0`, and target length 2383. I independently verified that the evidence path is a symlink with that target and that the target file has that hash/length. All other manifest regular-file hash/length records I checked mechanically were accurate. B2 is fixed in the reviewed bytes and exact run.

### B3 — fixed: current-run override-root equality is enforced before override reads

The harness parser now binds the root to the config run ID. `valid_override_root` requires exactly `v26/integration/evidence/<run-id>/fixtures` with the fourth segment equal to the supplied run ID (`harness.rs:149-157`), and `parse_harness_config_bytes` rejects the config before case execution when that check fails (`harness.rs:493-522`). `harness_config_rejects_foreign_override_root_before_batch` mutates the root to a foreign run and asserts parser rejection (`request_matrix.rs:547-563`).

The adapter independently enforces the same rule. `validate_override_root_run_binding` requires a nonempty `ExecutionControls.run_id` and equality with the run-id segment (`adapter.rs:486-504`). `execute_validated_document` calls it before constructing the effective registry entry, applying overrides, validating paths, or reading any override file (`adapter.rs:1370-1381`). Direct override paths must additionally lie under the authorized run-scoped override root (`adapter.rs:1411-1433`), while all effective registry paths must pass repo-relative, no-parent/no-absolute, declared-root, and no-symlink-component validation before reads (`adapter.rs:439-575`, especially 560-575 and 587-594).

The foreign-run negative test is meaningful: `adapter_rejects_foreign_or_missing_run_override_root_before_override_read` covers both foreign run ID and missing run ID, asserts `host_error/registry_integrity` at `registry_resolve`, checks the detailed run-binding error text, and confirms identities/component hashes remain absent (`request_matrix.rs:508-545`). That absence is evidence the rejection happened before override file reads.

The exact run confirms no regression in escape confinement. REG01 duplicate digest, REG02 absolute path, REG03 parent escape, and REG04 symlink escape all produce `host_error` at `registry_resolve` with class `registry_integrity`, raw outcome `not_attempted`, no true lifecycle flags, and all identities/component/cwasm/descriptor/expected-ABI hashes absent. REG04's detail reports symlink traversal; it did not read the target as component bytes. B3 is fixed in the reviewed bytes and exact run.

### B4 — fixed: pre-guest audit and matrix enforce full lifecycle/no-result/no-receipt closure

The runner now has an explicit ordered lifecycle model. `LIFECYCLE_ORDER` contains the 14 required booleans in order (`run_checks.py:62-78`), and `PRE_DESERIALIZATION_STAGES` covers admission, registry, fixture-read/binding, compile admission, identity, byte-parse, and core-inspection stages (`run_checks.py:79-90`). `pre_guest_lifecycle_false` maps stage/class/resource to the first lifecycle flag that must be false and returns the whole suffix (`run_checks.py:613-657`). `validate_pre_guest_matrix_assertions` requires each primary pre-guest matrix case's `lifecycle_false` assertion list to equal that required suffix exactly (`run_checks.py:660-665`), and matrix loading invokes this validation (`run_checks.py:681-686`).

`evaluate_pre_guest_audit` now checks, for every primary case marked `pre_guest`: `guest_call_attempted=false`; no output; no manufactured guest error; no manufactured trap observation; raw outcome exactly `not_attempted`; both receipt flags false; boolean monotone lifecycle closure with no false→true inversion; every stage-specific required suffix flag false; and `deserialize_performed=false` for pre-deserialization failures (`run_checks.py:1056-1111`). The runner also executes positive/negative self-checks for deserialize inversion, wrong raw outcome, and manufactured guest error before the gate (`run_checks.py:1114-1151`).

I assessed the stage/class/resource mapping against the actual implementation order rather than treating the mapping as self-proving. The adapter order is registry/override validation, identities/descriptor/expected-ABI reads and binding, component/cwasm reads, W6 preflight, post-preflight compile budget, instantiation-time admission, Store creation/fuel configuration, instantiation, export bind, then guest call (`adapter.rs:1216-1764`). W6's internal order is identity → byte parse → core inspect → fresh precompile/fresh digest → supplied bytes → deserialize → surface → descriptor (`runtime.rs:200-481`). The special `cross_cwasm_cpp20` mapping is semantically correct for the exact case: W6 compares the fresh precompile digest before comparing supplied bytes (`runtime.rs:288-364`), and the cross-cwasm override is constructed to fail at that fresh-digest point, so `fresh_cwasm_digest_matched` and later flags must be false. The non-cross supplied-byte branch starts one flag later. This is narrow, but it is not circular for the current matrix because it matches the documented failure construction and W6 order.

Mechanically, my independent audit of all 84 primary `pre_guest` cases in the exact run found zero errors for guest-call false, output/guest-error/trap absence, raw outcome `not_attempted`, receipt flags false, monotone closure, stage-specific suffix closure, and pre-deserialization `deserialize_performed=false`. Comparing matrix `lifecycle_false` assertions against independent actual-stage requirements produced zero mismatches. Examples corroborated directly include: L02 identity failure with only `expected_abi_bound` true and all identity/later flags false; L03 byte-parse failure with identity true but parse/later false; L05 surface failure with deserialize true but surface/later false; L11 descriptor failure with surface true but descriptor/later false; B04/B05 post-preflight budget failures with no Store; B06 post-instantiation timing failure with instance created but no bind/call; and REG01–REG04 with all lifecycle flags false. B4 is fixed in the reviewed bytes and exact run.

## Blocking findings

None.

## Non-blocking observations

1. `apply_preflight_lifecycle` still infers some preflight lifecycle booleans from W6 failure class/detail strings, including the `fresh cwasm digest` prefix (`adapter.rs:805-870`). The current exact cases produce coherent evidence and the B12 comparator now enforces it, but structured lifecycle data from W6 would be less brittle if W6 evolves in a future authorized milestone. This review does not authorize editing W6.
2. The `cargo-test-offline` harness-log preview is only the first 240 bytes and therefore does not display every test suite/test name. The command itself is unfiltered and exited 0; P18/KR controls also have separately filtered command records. This is an evidence-presentation limitation, not a correctness failure.
3. The current checkout has preexisting-style untracked W6 probe/build artifacts and the integration lane is untracked pending closeout. I saw no tracked modification under `v26/contracts`, `v26/designs`, `v26/w2`, `v26/w4`, `v26/w5`, or `v26/w6` in read-only status output. This review is not the final spike-start baseline/path audit required for commit closeout.
4. The REG04 symlink remains an intentional escape probe. The adapter rejects it before reading the target, and the manifest/provenance now represent it explicitly. Its existence is not evidence of following symlinks.
5. No cwasm-read-specific pre-guest matrix case appears in the current inventory. The implemented audit has a coherent stage model and zero current mismatches; if such a case is later added, its lifecycle rule should be reviewed explicitly. This is not a defect in the exact current matrix/run.

## Decision

The four prior blocking findings are actually fixed in the reviewed bytes and corroborated by the exact new run, not merely asserted. The broader acceptance surface also reconciles: exact counts and open gaps, corrected field errors, expected-ABI/W6 ordering, one-Engine evidence, empty capability non-authority, complete bounded output, freshness/KR evidence, no receipts, protected-input stability, writer/CLI controls, immutable prior runs, and absence of prohibited command evidence.

This verdict is strictly limited to the offline observation-spike exact source and run `integration-20261207T152704Z-34454x617822`. It is not production readiness, not C1/C4 adjudication, not PostgreSQL/P0/P1 acceptance, not W7 authorization, not release approval, and not owner-gate approval.

PASS
