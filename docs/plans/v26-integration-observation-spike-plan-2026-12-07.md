# v26 Offline Integration Observation Spike — Implementation Plan

日期： 2026-12-07
状态： **PLAN ONLY — revised after independent critique; implementation/gate not executed in this planning run**
里程碑： **G0, one offline observation-spike milestone and one new authoritative gate**
授权： `offline_adapter_spike_only_not_production`
调查基线： `docs/investigations/v26-integration-seams-2026-12-07.md`
调查 SHA-256： `1c907e85deb5580a8e3fd8c5bcec57333c9c3fe75a9e052efe2f0eba7f83b3f1`
W6 上游基线： commit `4d42297f9bf4d08de0f695554635291e278a38bf`, run `w6-20261206T183938Z-20241x904000`

## 0. Owner-authorized amendment — 2026-12-07

**Status: binding owner amendment.** The owner decision is already taken and binding: amend this plan to match wasmtime engine semantics. This section is controlling text for the narrow points below. It does not implement code or vectors, does not execute a gate, and does not weaken unrelated requirements.

### 0.1 Wasmtime engine evidence

Read-only source inspection of the pinned wasmtime 44.0.0 dependency confirms that wasmtime-environ 44.0.0 `trap_encoding.rs` defines:

```text
CannotEnterComponent = "cannot enter component instance"
```

wasmtime 44.0.0 `src/runtime/component/func.rs` checks `store.0.may_enter(instance)` before entering a component export and raises that trap via `bail!(crate::Trap::CannotEnterComponent)`. The runtime's `may_enter` rule is false when the store has been poisoned due to a trap. Therefore, after a guest trap the same component instance cannot be re-entered; post-trap reuse on one `Instance` is physically impossible, and a raw probe cannot observe post-trap inherited guest memory because the engine refuses re-entry before guest execution.

### 0.2 Surviving known-reuse controls

The known-reuse control inventory is amended as follows:

| control | required semantics | exact cargo test name |
|---|---|---|
| KR01 `after_ok` | Raw one-Instance reuse control proving that inherited linear-memory counter/sentinel state is detectable after raw `ok`. | `known_reuse_control_negative_control_not_execution_authorization_detects_inherited_memory_after_ok` |
| KR02 `after_guest_err` | Raw one-Instance reuse control proving that inherited linear-memory counter/sentinel state is detectable after raw `guest_err`. | `known_reuse_control_negative_control_not_execution_authorization_detects_inherited_memory_after_guest_err` |
| KR03 post-trap refusal | Control asserting that after a guest trap the engine refuses re-entry of the same instance. The fresh-attempt initial-state half is already proven by P13. | `known_reuse_control_negative_control_not_execution_authorization_detects_inherited_memory_after_trap` |

KR04, KR05, and KR06 are removed as raw reuse controls because their named branches are adapter-level and cannot occur in a raw reuse probe that bypasses the adapter: post-entry `local_budget`, post-call fuel-accounting `host_error`, and post-call response-serialization `host_error` are adapter classifications or harness faults, not raw guest outcomes. Branch evidence is carried by P14 and P15, which remain mandatory and must still pass unchanged. Their removal is not a waiver of those branches.

The historical KR03 identifier contains the stale wording `detects_inherited_memory_after_trap`. That identifier is retained as a stable control ID/name, while its required assertion is the amended post-trap refusal semantics above; it is not renamed in this docs phase, and the test must retain executable assertions of the amended semantics.

### 0.3 `field_errors` host contract and correction of red vector assertions

The controlling sections are §4.1 and §5: §4.1 defines duplicate-free closed-envelope field validation, and §5 defines the response shape containing `outcome.field_errors`. §4.2 is the fixture-registry section and does not define response shape; any shorthand reference to “per plan §4.2” is corrected to §4.1/§5.

`field_errors[].code` is the fixed local error code and `field_errors[].path` is the JSON path. They must not be inverted. `field_errors` remains capped at 32 entries, with field paths capped at 128 bytes and no raw invalid values echoed. This host contract makes correction of the 32 red assertions unambiguous. In particular:

- N02-01 vector `{code:"$.abi_version", path:null}` must become host-contract `{code:"unsupported_abi_version", path:"$.abi_version"}`
- N03-01 `{code:"$.execution_id", path:null}` -> `{code:"invalid_execution_id", path:"$.execution_id"}`
- N04-01 `{code:"$.budget_context.wall_clock_deadline", path:null}` -> `{code:"invalid_budget_context", path:"$.budget_context.wall_clock_deadline"}`
- N10-02 `{code:"$.schema_version", path:null}` -> `{code:"invalid_schema_version", path:"$.schema_version"}`
- N11-01 `{code:"$.raw", path:null}` -> `{code:"unknown_field", path:"$.raw"}`

### 0.4 Inventory/count reconciliation

Read-only inspection of the current pre-amendment vector matrix shows `expected_counts.by_scope.cargo_unit_control=6` and `expected_counts.expanded_total=145`. The required `cargo_unit_control` inventory is now exactly three surviving cases: KR01, KR02, and KR03 with the exact cargo test names in §0.2. Because KR04–KR06 are exactly three removed cases and read-only inspection of the plan, current vector matrix, and runner shows no other explicit numeric count dependency beyond those case entries, the expected expanded total is **derived** as 142 (= 145 − 3); it is not an independently re-audited count. Any matrix, summary, README, or conformance text that says or implies six `cargo_unit_control` cases or a 145-case expanded total must be reconciled before a fresh gate. All other scope counts remain unchanged unless a separate explicit count defect is found; no silent recalculation is authorized.

### 0.5 Additional open deviation/gap

Add `V26-INT-MISS-05` as the least disruptive explicit new identifier. It records the owner-authorized wasmtime post-trap re-entry semantics and the removal of impossible raw reuse controls KR04–KR06: raw post-trap reuse cannot prove memory inheritance because wasmtime 44.0.0 refuses re-entry, and the adapter-level branches formerly named by KR04–KR06 are instead evidenced by P14/P15. This is an open documented deviation/scope limitation, not a pass and not production readiness. Existing `V26-INT-MISS-01..04` are not removed or renumbered. `V26-INT-MISS-05` must later appear in the integration deviation ledger and in every gate summary/handoff `integration_open_gaps` array.

### 0.6 Final-plan-review hash correction

`docs/reviews/v26-integration-final-plan-review-2026-12-07.md` records reviewed plan hash `794fdaa697a27f5a0a0e920b0aba9e727f69f44e1511ea65ab3411c95ef87dc2`, while the current pre-amendment plan bytes were sha256 `5e981370b78547e9af95f535a2c55bd9edf4bd8e0ff1cae7dd0c28ccfe9c7b8b`. The prior ACCEPT therefore does not by itself review the amended bytes. A fresh independent review of the exact amended plan bytes is required before implementation may proceed or before any existing implementation evidence may be treated as reviewed under this plan.

### 0.7 Requirements expressly unchanged

Except for the narrow amendment above, every other requirement remains unchanged. In particular: P11–P15 remain required and must pass; ENG01 strictness is unchanged; P18 remains the named cargo test `post_call_empty_output_zero_cap_retains_ok_without_suppression_or_receipt`; run-scoped immutable handoffs are unchanged; the one-batch-one-Engine authoritative topology is unchanged; all `W6-MISS-02..09` gaps remain open unchanged; and `V26-INT-MISS-01..04` remain open unchanged. This amendment adds `V26-INT-MISS-05` but closes no gap and grants no production, PostgreSQL, P1, W7, or release authorization.

## 1. Goal and acceptance boundary

Build the smallest truthful local adapter that presents an `execute_step`-shaped JSON request/response boundary while reusing W6's current result-ABI, zero-import byte/ABI/cwasm admission machinery. The adapter proves selected offline request, budget, lifecycle, and outcome mechanics. It does **not** implement `pgagent_wasm.execute_step`, a PostgreSQL function, a catalog executor, a production trust chain, a capability service, or a receipt writer.

The owner has authorized this offline observation spike and its subsequent Orchestrate/gate. This planning run does not implement or execute that gate. G0 is complete only when the new integration gate is green, its independent implementation review passes, all closeout artifacts reconcile the same run, the exact path audit passes, and the single milestone commit is pushed without including unrelated work.

### 1.1 Hard non-goals

- No modification to `v26/contracts/**`, `v26/designs/**`, `v26/w2/**` through `v26/w6/**`, their historical evidence, or their gates.
- No new W7 directory, W7 handoff, production enablement, SQL function, `pgagent_wasm` schema object, pgrx/PostgreSQL connection, DuckDB, provider call, network use, or dependency installation.
- No changes to unrelated dirty V25/W3 files, root `.gitignore`, `uv.lock`, or shared build configuration.
- No host import, WASI, `invoke`, `query`, callback, nonempty capability grant, or authority handle. The only authorized import behavior is fail-closed rejection.
- No third production fingerprint formula, production artifact/descriptor canonicalization, approval selection, builder/attestation authentication, role/GRANT/RLS rule, cache generation, or production trust-chain claim.
- No persistent `step_receipt`, rollback/atomicity claim, production typed-error/SQLSTATE mapping, performance/latency claim, hard-deadline claim, or production cancellation claim.
- No rerun, relabel, or reuse of W6's authoritative gate as this spike's gate.

## 2. Current-state findings that constrain the design

### 2.1 Three boundaries must remain distinct

| artifact | what it actually is | ABI / authority | consequence for G0 |
|---|---|---|---|
| Intended `pgagent_wasm.execute_step` | Draft generic mechanism boundary for bytes in, bytes/typed error out; fresh state per `execution_id + attempt` | Seven logical arguments; direct-call role/audit and production errors unresolved | Copy the shape only; do not claim the SQL/production boundary |
| W2 `w2_execute_step` | Scratch-PostgreSQL observation wrapper and fixture trust chain | Older `step(list<u8>) -> list<u8>`; extra `step_label`; no logical capability context | Methodological prior art only; W6 components cannot be dropped into it |
| W6 host | Standalone current-ABI zero-import runtime and byte/ABI/cwasm substrate | `step(list<u8>) -> result<list<u8>,string>`; fixture identity only; no SQL/catalog/receipt | Reuse admission and runtime coordinates; add only local observation admission/execution |

Sources: `v26/designs/pgwasm-1.0-engine-2026-12-03.md:38-80`, `:190-237`; `v26/w2/pgrx/src/lib.rs:1669-1687`, `:3185-3204`; `v26/w6/abi/expected_abi.json:1-76`; `v26/contracts/wit/fiber.wit:1-15`.

The active P0 world has one synchronous export and zero imports. Candidate `invoke`/`query` entries are comments, not an active ABI (`v26/contracts/wit/README.md:17-32`). P1 requires a versioned contract and capability/callback upgrade plus explicit authorization (`v26/designs/pgwasm-1.0-engine-2026-12-03.md:149-171`, `:274-280`).

### 2.2 Actual reusable W6 API

`w6-host` is an unpublished Rust crate with public:

- `runtime::HostRuntime::new`, `preflight_component`, and `invoke_prepared` (`v26/w6/host/src/runtime.rs:43-143`, `:200-482`, `:586-668`);
- `identity::{select_identity, verify_identity, derive_artifact_digest}` (`v26/w6/host/src/identity.rs:43-198`);
- `cli_support::verify_expected_abi_binding` (`v26/w6/host/src/cli_support.rs:148-178`);
- public `PreparedLoad.component` and `HostRuntime.engine`, sufficient for an external execution layer. `v26/w6/host/tests/w6_host_tests.rs` already demonstrates external-crate use of the public preflight/invoke API.

Two details are load-bearing:

1. Direct `preflight_component` use does **not** enforce the CLI's expected-ABI byte-digest binding. G0 must call `verify_expected_abi_binding(runtime, expected_sha256, false, false)` before preflight (`v26/w6/host/src/cli_support.rs:98-178`).
2. `invoke_prepared` cannot satisfy G0. It fixes fuel at 500,000,000, memory at 64 MiB, table entries at 1024, and emits output only as a hash plus at most 256 hex bytes, with a 160-character guest-error preview (`v26/w6/host/src/runtime.rs:14-16`, `:586-668`). G0 therefore owns the Store/Instance/typed-call layer while reusing W6 preflight.

### 2.3 W6 failure order to preserve

`preflight_component` returns the first failure in this order (`v26/w6/host/src/runtime.rs:200-481`):

1. `identity_verify`;
2. `component_byte_parse`;
3. `core_abi_inspect`;
4. `component_decode_or_deserialize`;
5. `component_surface_validate`;
6. `descriptor_check`.

In `CwasmBound` mode, `identity_verify` first checks the supplied-cwasm digest against the fixture coordinate. Stage 4 then freshly precompiles the exact inspected component with the same Engine, requires the fresh digest to equal the approved fixture coordinate and rechecks the supplied bytes against those fresh bytes, and only then performs unsafe deserialization. Surface validation rejects nonzero imports, missing/unknown exports, async shape, and wrong result/ok/error types (`v26/w6/host/src/abi.rs:313-470`). Core inspection rejects legacy/unknown/missing exports and target-core imports (`v26/w6/host/src/byte_inspect.rs:936-1055`). G0 never exposes `RawTestOnly`.

### 2.4 Budget and identity facts

The logical budget has exactly 13 required fields; absent fields are invalid rather than unlimited, zero means no available resource, and nested usage is narrowed by meet (`v26/contracts/schema/logical-schemas-v2.md:146-190`). The actual shared config enables fuel and disables epoch interruption (`v26/w2/pgrx/src/runtime_config.rs:1-23`). Even the contract's later epoch semantics are coarse, nondeterministic, and best-effort, never a hard wall-clock bound; production ticker enablement requires supplementary gates (`v26/contracts/schema/logical-schemas-v2.md:193-209`).

`execution_id` is a UUID and `attempt` is a positive SQL integer beginning at 1 (`v26/contracts/schema/logical-schemas-v2.md:51-55`). Digest text is lowercase 64-character SHA-256 hex (`:44-48`). The accepted W6 ABI version is exactly `w6-pgagent-fiber-step-result-v1` (`v26/w6/abi/expected_abi.json:1-3`).

W6's artifact/source/approval/attestation coordinates are fixture-local. It does not read actual source bytes for catalog verification, select approvals, authenticate builders/signatures, implement roles, or resolve production external references (`v26/w6/host/src/identity.rs:43-194`). W2 and W6 use different spike-local engine/compiler formulas, while C1 explicitly owns the production canonical inventory (`v26/contracts/schema/logical-schemas-v2.md:44-75`). G0 echoes W6 coordinates with W6-specific field names and `canonical_status=missing`; it never creates another formula.

## 3. Chosen architecture and rejected alternatives

### 3.1 Choose an integration-local Rust hybrid

Create `v26/integration/host` with:

- a path dependency on `../../w6/host` (from `v26/integration/host` to `v26/w6/host`);
- direct, exact dependencies only on the already pinned `wasmtime 44.0.0`, `serde 1.0.228`, `serde_json 1.0.149`, and `sha2 0.10.9`, matching `v26/w6/host/Cargo.toml:10-15`;
- `w6-host` for Engine/runtime coordinates, fixture identity, expected-ABI binding, byte/core inspection, fresh precompile/cwasm binding, deserialization, component surface, and descriptor checks;
- integration-owned request validation, fixture registry resolution, budget admission, `Store`/`ResourceLimiter`/fuel setup, empty `Linker`, fresh `Instance`, typed `step` binding, one call, full bounded output, outcome classification, and response shaping;
- Python standard library only for the authoritative matrix/evidence coordinator;
- one integration-internal batch invocation for the authoritative matrix, plus a one-request CLI retained for development probes and gate-owned CLI failure controls.

All Cargo operations use `--offline --locked`, a committed integration `Cargo.lock`, and a gate-managed temporary target directory under `v26/integration/.build/`. No new external crate/dependency, registry update, or toolchain install is permitted.

### 3.2 Alternatives and tradeoffs

| alternative | decision | reason |
|---|---|---|
| Thin Rust wrapper calling only `invoke_prepared` | **Reject** | Smallest code, but cannot vary fuel/memory/table and cannot return complete output; would fake budget enforcement |
| Python orchestration of W6 `call` CLI | **Reject as adapter; retain Python only for evidence orchestration** | Same fixed limits/truncation; CLI structured rejection/guest error/trap exits 0, and no full output stream exists |
| New independent runtime that duplicates W6 preflight | **Reject** | Larger drift surface around byte/ABI/cwasm ordering and same-Engine deserialization invariants |
| Edit W6 to add parameters | **Reject** | Violates path ownership and historical W6 scope |
| **Rust preflight reuse + integration-owned invocation** | **Choose** | Uses actual public W6 API, makes budgets/output truthful, keeps all writes integration-local, and needs no new dependencies |

The chosen cost is a small amount of invocation bookkeeping parallel to W6. Contract tests must compare W6 preflight stage/class propagation and assert the integration adapter uses an empty linker, current result ABI, and fresh state. This is not authority to copy W6's fixed limits or production-map its outcomes.

### 3.3 Authoritative batch and harness-only configuration

The authoritative coordinator invokes `v26_integration_observe batch --harness-config <run-scoped-path>` exactly once for the primary matrix. That process constructs exactly one `HostRuntime`, executes all batch cases through the same adapter state machine, and emits one `v26-integration-batch-response-v1` object containing the run ID, runtime identity, `engine_new_count=1`, and every case response. Every primary-batch response carries the same Engine ID/PID/start token. Store/Instance construction remains fresh per attempt. Python writes the returned batch and per-case evidence; it does not spawn one Rust process per primary case.

The one-request CLI remains for development probes and gate-owned malformed-input/initialization-failure controls. Those control processes are outside the primary batch's same-Engine assertion and are separately inventoried as controls.

The batch-only `v26-integration-harness-config-v1` is trusted test configuration, not part of the execute-step-shaped request. Each case binds a stable case ID, raw request path, immutable base registry entry, optional fixture/registry overrides, typed fault injections, and `harness_only=true`. Overrides can substitute run-scoped component/cwasm/descriptor/identity/expected-ABI bytes and select duplicate/escaping registry mutations. Typed faults cover admission clock, preflight/instantiation durations, limiter denial, store/bind/instantiation failures, post-call fuel accounting, and response serialization. No injection key enters the production-shaped request, and no raw execution mode is exposed.

Run-scoped overrides are anchored beneath the current `v26/integration/evidence/<run-id>/fixtures/**` root with no-follow resolution. The harness config records every override and before/after hash. The adapter executes the same registry validation, preflight, invocation, and response-classification code as ordinary cases; testing a helper alone does not satisfy a matrix row.

REG01–REG04 mutations are opaque data in the case-specific registry view, not errors pre-rejected by the harness parser; the adapter must produce the required `registry_integrity` classification without following an escaped path. The single-request CLI control accepts the same harness-only fault configuration when a control needs runtime-initialization or post-call injection; no environment-variable backdoor is defined.

## 4. Frozen local request shape

### 4.1 Closed envelope

The CLI accepts one UTF-8 JSON object with `schema_version = "v26-integration-execute-step-request-v1"` and exactly the seven logical argument fields below plus that schema marker. Unknown keys are rejected. `input` is lowercase, even-length hexadecimal text (`""` is empty bytes); this is a local JSON encoding, not a production envelope decision.

```json
{
  "schema_version": "v26-integration-execute-step-request-v1",
  "artifact_digest": "<64 lowercase hex characters>",
  "abi_version": "w6-pgagent-fiber-step-result-v1",
  "input": "",
  "execution_id": "00000000-0000-0000-0000-000000000001",
  "attempt": 1,
  "budget_context": {
    "wall_clock_deadline": 1893456000000000,
    "fuel_limit": 500000000,
    "guest_memory_limit": 67108864,
    "table_limit": 1024,
    "host_sql_time_limit": 0,
    "host_sql_row_limit": 0,
    "host_sql_bytes_limit": 0,
    "input_bytes_limit": 1048576,
    "output_bytes_limit": 1048576,
    "compile_time_limit": 5000000,
    "instantiation_time_limit": 1000000,
    "serialization_bytes_limit": 1048576,
    "max_nesting_depth": 0
  },
  "capability_context": {
    "kind": "offline_empty_capability_set_v1",
    "grants": []
  }
}
```

Field rules:

- `artifact_digest`: exactly `[0-9a-f]{64}`. It selects only an integration registry fixture and must equal that W6 `IdentityRecord.artifact_digest`; it is not catalog lookup or production artifact derivation.
- `abi_version`: exactly the current W6 value above. Older W2 or unknown values fail before component loading.
- `execution_id`: canonical lowercase 36-character UUID text with the 8-4-4-4-12 hyphen layout. No version/variant restriction is invented beyond the source `uuid` type; the adapter validates but never generates identity.
- `attempt`: JSON integer `1..=2147483647`; zero, negatives, fractions, strings, booleans, and overflow fail.
- The eleven non-deadline u64 resource fields are JSON unsigned integers in `0..=18446744073709551615`; `max_nesting_depth` is a JSON unsigned integer in `0..=4294967295`. No quoted numbers, floats, exponent forms, nulls, or implicit defaults.
- `wall_clock_deadline` is a JSON signed integer containing Unix epoch microseconds. This deliberately avoids a new date/time dependency and is a **local wire encoding only**. It is finite by construction; strings such as `"infinity"`, floats, and null are invalid. Conversion to PostgreSQL `timestamptz` remains real-PG/C4 work.
- `budget_context` contains exactly the 13 named fields—no version, usage, extension, or missing-field default is added inside it.
- `capability_context.kind` is exactly `offline_empty_capability_set_v1`; `grants` is exactly an empty array. Any grant, handle, role, token, identity, or extra key fails closed. No fake authority handle is defined.

Malformed JSON, invalid UTF-8, duplicate JSON object members at any request nesting level, or an unreadable request is a CLI document/input failure (exit 2) because no accepted request document exists. A duplicate-rejecting serde visitor must reject duplicate top-level, `budget_context`, and `capability_context` members rather than accept last-value-wins behavior. Once a duplicate-free top-level object is parseable, field failures produce a structured `admission_reject`; invalid identity fields are null in the response echo and named in `field_errors`. Structured responses also require successful runtime initialization; an injected pre-response runtime/manifest failure exits 3 with no structured response.

### 4.2 Fixture registry is not a catalog

`v26/integration/fixtures/registry.json` has schema `v26-integration-offline-fixture-registry-v1`. Each closed entry maps one `artifact_digest` to:

- `fixture_id` and `case_kind`;
- repo-root-relative `identities_path`, `descriptor_path`, `expected_abi_path`, and `component_path`, plus `cwasm_path` for every artifact that reaches decode;
- read-only W6 source manifest coordinates or integration-local freshness artifact coordinates;
- expected gate result metadata kept separate from the executable request.

Base entries resolve current W6 `v26/w6/fixtures/identities.json` and `manifest.json`, including `c17-positive`, `cpp20-positive`, selected ABI negatives, and `W6-SEM-01`. Their existing paths include `v26/w6/artifacts/positive/{c17,cpp20}/`, `v26/w6/harness/cwasm/`, and `v26/w6/abi/expected_abi.json`. G0 records the exact consumed hashes but never edits those files.

Unknown digests and duplicate registry digests fail closed. Registry paths must be repo-root-relative, contain no `..`, absolute path, or symlink escape, and resolve only to the declared W6 fixture locations, `v26/integration/fixtures/**`, or the current run's explicitly authorized `v26/integration/evidence/<run-id>/fixtures/**` override root. Registry approval/attestation UUIDs remain opaque W6 fixture coordinates, never authority.

`cwasm_path` may be null only for a declared pre-decode negative whose identity also has a null cwasm coordinate; `DecodeMode::CwasmBound` still reaches the same byte/core failure before any missing-cwasm decode error. Every positive or decode-reaching case requires cwasm bytes. This preserves the no-`RawTestOnly` rule without inventing cwasm for parser negatives.

## 5. Frozen local response shape

Every accepted, duplicate-free request document processed after successful runtime initialization yields schema `v26-integration-execute-step-response-v1` with:

| field | frozen content |
|---|---|
| `authorization_boundary` | constant `offline_adapter_spike_only_not_production` |
| `request` | echo of valid `artifact_digest`, `abi_version`, `execution_id`, `attempt`; invalid/unavailable values are null during admission failure; `request_sha256` always hashes raw request bytes |
| `outcome` | `{plane, stage, class, resource, detail_sha256, detail_preview, field_errors}`; planes/classes are local observations, not production enums. `field_errors` is capped at 32 entries, uses fixed local codes plus field paths capped at 128 bytes, and never echoes raw invalid values |
| `input_observation` | `{sha256, length}` after valid hex decoding, otherwise null |
| `output` | for `ok` only: `{encoding:"hex", data, sha256, length}` with complete bounded output; otherwise null |
| `guest_error` | for `guest_err`: raw string length/SHA-256 and at most 160-character preview plus truncation flag; no `business_error` rename |
| `trap_observation` | raw local trap variant/detail hash/preview and available frame evidence capped at 64 frames with a truncation flag; no production SQLSTATE or typed-error mapping |
| `budget_observation` | requested budget plus usage/enforcement fields in §7 and limiter-denial facts |
| `lifecycle` | ordered booleans/hashes in §8 plus run-scoped store/instance IDs when created |
| `runtime_evidence` | W6 Engine ID/PID/start token, expected-ABI hash, config-source hash, `w6_spike_engine_fingerprint`, `w6_spike_compiler_options_digest`, `canonical_status:"missing"`, `identity_scope:"w6_fixture_only"` |
| `raw_guest_outcome` | `not_attempted`, `ok`, `guest_err`, or `trap`; preserves the pre-classification result when output/limiter logic selects `local_budget` |
| `receipt_observation` | constant `{status:"not_applicable_offline_observation", persistent_receipt_written:false, projection_emitted:false}` |
| `observation_integrity` | integration adapter schema/version and hashes of consumed registry, identity, descriptor, component, and cwasm bytes; hashes for inputs not yet reached are null |

### 5.1 Outcome planes

| plane | meaning | guest call | output |
|---|---|---:|---|
| `admission_reject` | Closed request/capability validation or unknown-artifact registry lookup failed before W6 artifact load | never | null |
| `load_reject` | W6 preflight rejection; preserve W6 `HostFailure.stage/class` verbatim in nested load evidence | never | null |
| `ok` | Guest returned `Ok(bytes)` and all adapter post-call checks passed | once | complete hex bytes within limit |
| `guest_err` | Guest returned `Err(String)`; string is raw ABI evidence only | once | null |
| `trap` | Guest call trapped and no adapter limiter/fuel exhaustion owns the classification | once | null |
| `local_budget` | A named local limit was exhausted or denied; `resource` and `stage` are mandatory | never or once, depending on resource | null; hash/length may remain in observations |
| `host_error` | Fixture I/O, runtime manifest, store configuration, non-limiter instantiation/binding, fuel accounting, or internal serialization failed | normally never; if after a call, raw outcome is retained | null |

An expected-ABI file digest mismatch against W6's runtime manifest is `host_error` at `expected_abi_binding`, not a request rejection and never bypassed with a mutation-allowed flag. CLI exit 0 means a structured observation was produced, including rejection/guest error/trap/local budget. Exit 2 is request/CLI input failure; exit 3 is host integrity failure before a structured response can be produced. The gate always asserts the JSON plane, never exit code alone.

## 6. Admission, byte/ABI/cwasm, and invocation order

Use one `HostRuntime` for the single authoritative batch process so all primary-matrix calls share verified W6 Engine coordinates; assert `engine_new_count=1` and one runtime identity across the batch. Every attempt performs fresh preflight and fresh Store/Instance construction; Engine reuse is not guest-state reuse. Separate gate-owned CLI control processes do not join this assertion.

1. **Parse and validate closed request shape.** Check all fields before execution, including all 13 budget fields and the empty capability set. Reject unknown keys and unsupported ABI.
2. **Apply pre-load local admission budgets.** Expired deadline, oversized input, request-serialization overflow, and `compile_time_limit=0` become `local_budget`; invalid shapes remain `admission_reject`. Zero fuel is **not** rejected here.
3. **Resolve the integration registry.** An unknown request digest is `admission_reject`; a duplicate registry digest or registry/identity mismatch is `host_error/registry_integrity`. All reject before component bytes are read. Fixture I/O/JSON integrity failures are `host_error`.
4. **Bind expected ABI bytes.** Hash the exact expected-ABI file and call `verify_expected_abi_binding(..., false, false)`. No inline or mutation-allowed route exists.
5. **Run W6 `preflight_component` in `CwasmBound`.** Preserve its six-stage order in §2.3. Do not deserialize on identity, byte, core, fresh-precompile, supplied-cwasm, or digest failure. A W6 failure becomes `load_reject` with the original stage/class.
6. **Apply the local post-preflight compile observation.** After successful preflight only, compare the measured total preflight wall window with `compile_time_limit`; overflow becomes `local_budget` before Store creation. This is conservative post-hoc admission, not interruption or a pure compile-time measurement.
7. **Create fresh limited Store.** Install adapter-owned limiter state and exact caller fuel. `instantiation_time_limit=0` returns `local_budget` before Store creation. Store/fuel configuration failures are `host_error`.
8. **Instantiate once with an empty Linker.** A recorded limiter denial is `local_budget`; other instantiation failure is `host_error`. After successful instantiation, an elapsed-time overflow is `local_budget` before export binding or guest call. Timing is non-preemptive and not benchmark evidence.
9. **Bind typed `step` and call once.** Binding failure is `host_error`. Set `guest_call_attempted=true` immediately before `TypedFunc::call`; this flag means the host invoked the boundary, not proof that a guest instruction retired. Trap-frame `step_entered` evidence remains separate and optional.
10. **Classify raw result.** `Ok` remains bytes; `Err(String)` remains `guest_err`; trap remains trap unless an adapter limiter denial or out-of-fuel condition proves `local_budget`. Never infer budget exhaustion from an arbitrary error string.
11. **Apply post-call caps.** Oversized successful output changes the plane to `local_budget(resource=output_bytes_limit)` and suppresses output bytes while retaining raw output length/hash. A successful response exceeding the locally defined serialization scope also becomes `local_budget`; diagnostic responses are treated as in §7.
12. **Emit the observation.** No receipt is written in any branch. The evidence writer appends exactly one case record and never rewrites prior records.

Single-fault matrix cases avoid relying on precedence between multiple simultaneous invalid fields. Byte/ABI/cwasm ordering tests do rely on the exact stage sequence above.

## 7. Per-field budget contract for this offline spike

This table is the complete local enforcement contract. “Observed only” is not enforcement and must not be described as such. All usage values are integers with explicit units; timing uses monotonic wall windows and is not performance evidence.

| field | local admission/execution behavior | limitation / classification |
|---|---|---|
| `wall_clock_deadline` | Convert the signed Unix-microsecond value with checked arithmetic; `deadline <= admission_now` is `local_budget(resource=wall_clock_deadline, stage=request_admission)`. A future deadline is echoed and remaining microseconds recorded. | **Unenforced after admission:** epoch is off, no ticker/deadline is installed, and later expiry never becomes a timeout outcome. Record `deadline_enforcement="absent_epoch_off"` and `expired_at_completion`. Real-PG/coarse epoch/cancel behavior remains P0/C4. |
| `fuel_limit` | Install the exact u64 with `Store::set_fuel`; record remaining/consumed with checked subtraction. | **Zero fuel is valid admission and accepted-then-exhausted**, never unlimited. Do not presuppose whether the selected component consumes fuel during instantiation. Accept only typed out-of-fuel evidence yielding `local_budget(resource=fuel_limit)` at either `instance_create` (`guest_call_attempted=false`) or `guest_call` (`guest_call_attempted=true`), with lifecycle flags matching the observed stage. Production zero-limit classification stays C4-open. |
| `guest_memory_limit` | Checked conversion to host `usize`; install before instantiation through an adapter-owned `ResourceLimiter` wrapping W6-equivalent `StoreLimits`. | Zero is not malformed. Only an observed limiter denial may reclassify instantiation/trap as `local_budget`; other memory traps stay `trap`/`host_error`. No RSS/native/deallocation bound is claimed. |
| `table_limit` | Checked `usize` conversion; install as maximum table elements before instantiation; record limiter observations. | Same denial-classification rule as memory. Table semantic freshness is separately marked unproven unless a probe lands. |
| `host_sql_time_limit` | Require and validate u64; echo it; record usage 0 microseconds. | `not_applicable_zero_import`; no SQL path exists and a positive value grants nothing. |
| `host_sql_row_limit` | Require and validate u64; record usage 0 rows. | Same zero-import non-applicability. |
| `host_sql_bytes_limit` | Require and validate u64; record usage 0 bytes. | Same zero-import non-applicability. |
| `input_bytes_limit` | Compare decoded input length before registry artifact loading; overflow is `local_budget(stage=request_admission)`. | Counts raw guest input bytes, not hex text length. Empty input with a zero limit is valid. |
| `output_bytes_limit` | After raw `Ok`, compare raw output length; overflow suppresses bytes and yields `local_budget(stage=response_admission)` with `raw_guest_outcome=ok`. | Counts raw bytes, not doubled hex text. Empty output with zero limit is valid. Guest error/trap are not relabeled as output exhaustion. |
| `compile_time_limit` | Zero returns `local_budget` before W6 preflight. For a positive limit, measure the entire successful W6 preflight wall window and reject post-hoc before Store if elapsed exceeds the limit. A W6 load failure retains its load classification. | `post_hoc_total_preflight_window_not_compile_only`; cannot interrupt compilation and can be conservative. No latency guarantee or W6-MISS-06 closure. |
| `instantiation_time_limit` | Zero returns `local_budget` after successful preflight and before Store. For a positive limit, measure exactly `linker.instantiate`; on success, reject post-hoc before binding/call if elapsed exceeds the limit. | Non-preemptive. Instantiation failure retains limiter/host classification. No hard wall-clock claim. |
| `serialization_bytes_limit` | Enforce against raw request JSON bytes before artifact loading and against the serialized successful `ok` response before returning it. Overflow yields `local_budget`; successful output is suppressed on response overflow. | **Local narrowing, not C4 semantics:** raw JSON includes whitespace; diagnostic `admission_reject`/`load_reject`/`guest_err`/`trap`/`local_budget`/`host_error` responses are bounded by their closed shape but exempt from this cap and their actual sizes are evidence. Register diagnostic-envelope accounting as an open local gap; never claim complete production serialization accounting. |
| `max_nesting_depth` | Require u32; record current depth 0 and check `0 <= limit`. | `not_applicable_zero_import`; no nested/reentry/host call path is opened. |

Host-range conversion failures for memory/table limits fail closed as `admission_reject(class=budget_out_of_host_range)` before artifact load; no truncation is allowed. Fuel accounting failure after a call is `host_error`, retains the raw guest outcome, and suppresses output. No wall-time observation may be used as a benchmark or stable timing assertion; gate tests use zero limits and injected clock/duration seams for determinism.

## 8. Lifecycle, freshness, and no-receipt invariants

### 8.1 Ordered lifecycle evidence

The response/evidence records these flags in order, defaulting to false:

`expected_abi_bound`, `identity_verified`, `component_parsed`, `core_abi_inspected`, `fresh_precompile_completed`, `fresh_cwasm_digest_matched`, `supplied_cwasm_digest_matched`, `deserialize_performed`, `surface_validated`, `descriptor_checked`, `store_created`, `instance_created`, `step_export_bound`, `guest_call_attempted`.

Store and instance IDs are local monotonic observations prefixed with run/Engine identity; they are not backend/cache identity. `step_entered` from trap frames is optional and distinct from `guest_call_attempted`. Every accepted call constructs a new Store and Instance even when `execution_id` is unchanged and `attempt` increments. No adapter artifact cache, replay cache, durable intent, or duplicate-attempt authority is introduced.

### 8.2 Semantic freshness probes

Fresh constructors alone are insufficient. Add one integration-local C17 `freshness` body using the unchanged W6 C17 glue and current W6 build recipe:

- on each `measure` call, return the previous values of two mutable linear-memory slots (a counter and an independent sentinel), then increment/set them; a trap command mutates both before executing `__builtin_trap`;
- two adapter `measure` calls with the same `execution_id`, attempts 1 and 2, must return byte-identical initial-state outputs and distinct fresh Store/Instance IDs;
- for trap freshness, attempt 1 mutates then traps and attempt 2 `measure` must still return initial state. For output-budget freshness, attempt 1 mutates and returns raw `Ok` but is classified `local_budget` by a zero output cap; attempt 2 must return initial state. For guest-error freshness, use a three-attempt sequence: `measure` mutates, empty input returns the stock glue's `guest_err` without entering the body, and a final `measure` must return initial state;
- for post-call host-error freshness, attempt 1 mutates and returns raw `Ok` but a typed harness-only fuel-accounting or response-serialization fault converts it to `host_error`; attempt 2 removes the fault and must return initial state;
- test-only known-reuse controls in `v26/integration/host/tests` deliberately reuse one Instance outside the adapter. Under §0.2, KR01/KR02 must observe changed counter/sentinel output after raw `ok`/`guest_err`; KR03 must assert the engine's post-trap re-entry refusal rather than impossible post-trap memory inheritance. KR04–KR06 are removed as raw reuse controls. These controls never go through the adapter entrypoint and are labeled `negative_control_not_execution_authorization`.

This proves the probe detects inherited linear-memory state and that the adapter avoids it. C static slots do not prove WebAssembly-global semantics. **WebAssembly-global and table-content semantic non-inheritance, plus independent instance-deallocation/RSS evidence, remain explicitly missing** unless separate integration-local probes are added without expanding dependencies. The gate carries the first group as `V26-INT-MISS-01` and deallocation/RSS as `V26-INT-MISS-02`; it must not convert constructor evidence into a pass for them.

Freshness artifacts and their source/descriptor/cwasm coordinates live only under `v26/integration/fixtures/**`. Reuse W6's existing spike-local identity derivation if needed; do not define a new production digest domain. The existing C17 positive fixture also supplies the 512-byte output case, so no wide-output component is required. Prebuilt freshness artifacts are committed with exact source/tool/cwasm hashes so the authoritative gate need not compile C or access a network.

### 8.3 Explicit no-receipt rule

No code path opens PostgreSQL or writes `step_receipt`. No `nonpersistent_observation_projection` is emitted. Every observation has `persistent_receipt_written=false` and `projection_emitted=false`; observation JSON is harness evidence, not a receipt.

For every rejection before `guest_call_attempted`, assert:

- `guest_call_attempted=false`;
- no output/guest result is manufactured;
- no real or projected receipt exists;
- `deserialize_performed=false` for failures before the deserialization stage;
- stage-specific later lifecycle flags remain false.

Accepted `guest_err`, `trap`, and post-entry `local_budget` are not pre-guest rejects. Production receipt eligibility, correction, transaction placement, cancellation/FATAL/abort propagation, and typed errors remain unimplemented owner-gated semantics (`v26/contracts/schema/logical-schemas-v2.md:278-310`).

## 9. Narrow positive/negative matrix

The gate uses current W6 read-only fixtures plus an integration-local freshness fixture. The existing C17 component returns `16 + input.len()` bytes (`v26/w6/bodies/c17/glue.c:100-116`; `v26/w6/host/tests/w6_host_tests.rs:157-174`), so a 496-byte input supplies the 512-byte output probe without another component. `W6-SEM-01` is a comparator self-test, not a production semantic oracle. Each case has a stable `V26-INT-*` ID, request/vector hash, expected plane/stage/resource, and required lifecycle/no-receipt assertions.

### 9.1 Positive and accepted-outcome cases

| ID | fixture / mutation | required result |
|---|---|---|
| P01 | C17 positive, ordinary corpus input | `ok`; exact expected bytes/hash; current result ABI; complete output |
| P02 | C++20 positive, ordinary corpus input | `ok`; exact expected bytes/hash; C/C++ evidence is not independent-toolchain proof |
| P03 | C17 positive with a 496-byte input | `ok`; returned hex decodes to all 512 output bytes, proving no W6 256-byte preview truncation |
| P04 | Existing W6 guest-error-triggering corpus case | `guest_err`; raw error hash/preview, no production `business_error` |
| P05 | Existing W6 deterministic trap case | `trap`; raw variant/hash/frame evidence, not `local_budget` absent a limiter denial |
| P06 | Positive fixture, `fuel_limit=0` | valid admission, then typed out-of-fuel `local_budget/fuel_limit` at either `instance_create` or `guest_call`; assert lifecycle flags matching the observed stage; never unlimited or invalid shape |
| P07 | Same fixture with sufficient fuel after P06, next attempt | `ok`; fresh state and independent fuel accounting |
| P08 | Input exactly at `input_bytes_limit` | `ok`; one-byte-over negative is N08 |
| P09 | Empty input with zero `input_bytes_limit` | Raw `guest_err` after valid zero-byte admission; the limit is neither unlimited nor an implicit shape error |
| P10 | Future deadline with epoch off | outcome proceeds normally; response explicitly says deadline unenforced, not deadline-pass evidence |
| P11–P15 | Freshness attempts after ok/guest_err/trap/local_budget/post-call host_error | initial-state outputs on every fresh attempt; surviving KR01–KR03 controls satisfy §0.2, while the adapter-level branch evidence remains with P14/P15 |
| P16 | Nonempty host-SQL budgets and nonzero `max_nesting_depth` | zero-import execution remains identical; values grant no SQL/nesting capability |
| P17 | Gate comparator receives intentional semantic mutation | comparator reports mismatch; self-test passes because wrong output cannot become `ok` acceptance |
| P18 | Gate-owned unit control outside the primary batch: raw `Ok(vec![])` with `output_bytes_limit=0` | `ok` with empty output; no new guest fixture or same-Engine batch claim is needed |

### 9.2 Request/admission negatives

| ID | single mutation | required result |
|---|---|---|
| N01 | uppercase/short/nonhex artifact digest; unknown but well-formed digest | `admission_reject` for malformed; unknown digest rejected at registry before component read |
| N02 | W2 older ABI version and unknown ABI version | `admission_reject/unsupported_abi_version`, no preflight |
| N03 | malformed/uppercase UUID; attempt 0, negative, fraction, or > SQL integer max | `admission_reject`, no guest |
| N04 | parameterize each of 13 missing budget fields | `admission_reject/invalid_budget_context`, name exact field; never default unlimited |
| N05 | parameterize one extra budget key, wrong numeric type, negative/overflow u64, and u32 overflow | `admission_reject`, no truncation |
| N06 | `"infinity"`, `"-infinity"`, null, float deadline | `admission_reject`; no nonfinite deadline accepted |
| N07 | finite expired deadline | `local_budget/wall_clock_deadline` at request admission, no artifact load/guest/receipt |
| N08 | input one byte over limit | `local_budget/input_bytes_limit` before artifact load |
| N09 | nonempty grants, forged handle, role/token/identity key, wrong capability kind | `admission_reject/unsupported_capability_context`; no fake authority normalization |
| N10 | top-level unknown key or wrong request schema | `admission_reject` |
| N11 | raw-mode request/CLI option | no such mode is exposed; usage/admission rejection, never raw execution |

N04 is 13 executable cases and N05 is parameterized by exact field/type; the summary reconciles expanded case counts rather than counting table rows.

### 9.3 Byte/ABI/cwasm/load negatives

Use W6 directional negatives where applicable and integration-run copies for substitutions. Never overwrite W6 bytes. Raw-only W6 parser negatives may be copied into an integration cwasm-bound case only when the same pre-raw stage remains truthful; otherwise retain them as cited W6 evidence, not fabricated G0 execution.

| ID | mutation | required stage/result |
|---|---|---|
| L01 | registry entry's declared digest does not match its selected identity | `host_error/registry_integrity` before component read; do not misclassify tampered fixture metadata as a valid request |
| L02 | component byte substitution / identity digest mismatch | `load_reject/identity_verify`; no parse/deserialize/guest |
| L03 | non-component bytes | `load_reject/component_byte_parse`; no precompile/deserialize |
| L04 | target-core import | `load_reject/core_abi_inspect` |
| L05 | nonzero component import / WASI-shaped import | `load_reject/component_surface_validate`; P1 remains closed |
| L06 | legacy, missing, or unknown export | exact W6 core/surface stage; no guest |
| L07 | older non-result, async, wrong ok/error, or wrong parameter result shape | exact W6 core/surface rejection; no silent W2 compatibility |
| L08 | malformed supplied cwasm with coordinate mismatch | `load_reject/identity_verify`; no precompile/deserialize/guest |
| L09 | supplied cwasm matches its identity coordinate but fresh precompile of the inspected component differs | `load_reject/component_decode_or_deserialize`; no deserialize |
| L10 | missing cwasm, or cwasm bytes supplied for a null identity cwasm coordinate | `load_reject/identity_verify`; no deserialize |
| S01 | source-only defense-in-depth check: stage 4 compares supplied bytes to fresh bytes again before deserialize | Inspect the preserved W6 source and record `not_applicable` for a separate dynamic case: ordinary supplied/identity mismatches already fail at L08, so do not fabricate a reachable later-stage failure |
| L11 | descriptor ABI/profile mismatch | `load_reject/descriptor_check` after surface validation |
| L12 | expected-ABI source bytes differ from W6 runtime manifest | `host_error/expected_abi_binding`; no mutation override |
| L13 | missing/unreadable fixture file or malformed fixture JSON | `host_error` at named I/O stage, no guest/receipt |

### 9.4 Budget/host/response negatives

| ID | mutation | required result |
|---|---|---|
| B01 | memory limit below fixture requirement | `local_budget/guest_memory_limit` only with limiter denial; otherwise fail the classifier test |
| B02 | table limit below fixture requirement | `local_budget/table_limit` only with limiter denial |
| B03 | `compile_time_limit=0` | `local_budget` before preflight/deserialize/guest |
| B04 | injected preflight duration above positive compile limit | post-preflight `local_budget`, no Store/guest; no timing benchmark assertion |
| B05 | `instantiation_time_limit=0` | post-preflight, pre-Store `local_budget` |
| B06 | injected instantiation duration above positive limit | post-instantiation `local_budget`, no bind/guest |
| B07 | output one byte over limit | `local_budget/output_bytes_limit`, raw guest `ok`, hash/length retained, bytes suppressed |
| B08 | request JSON one byte over serialization limit | pre-load `local_budget/serialization_bytes_limit` |
| B09 | successful response over local serialization limit | `local_budget`, output suppressed; diagnostic exemption recorded, not hidden |
| B10 | adapter limiter denies during instantiation | `local_budget` at `instance_create`; no guest call |
| B11 | non-limiter instantiation/bind/store/fuel-accounting fault injection | `host_error`, never mislabeled guest/budget |
| B12 | pre-guest rejection audit across every N/L/B pre-entry case | all later lifecycle flags false and real/projected receipt counts zero |
| B13 | typed post-call fuel-accounting/serialization fault after a mutating raw `Ok` | `host_error` with raw outcome retained; the next fresh attempt passes the P15 initial-state assertion |

### 9.5 CLI, registry, Engine, and writer controls

These cases run through the gate-owned control interfaces or the same batch adapter state machine as appropriate. They are included in the expanded inventory but are not forced into the primary batch's same-Engine set when they intentionally test a separate process.

| ID | control | required result |
|---|---|---|
| ENG01 | Primary batch runtime accounting | exactly one `HostRuntime`/Engine identity and `engine_new_count=1` across all primary cases; distinct Store/Instance IDs for fresh attempts |
| CLI01 | malformed JSON, invalid UTF-8, and unreadable request | exit 2, no structured response; the gate records an expected control pass |
| CLI02 | duplicate top-level, `budget_context`, and `capability_context` members | duplicate-rejecting parser exits 2; no last-value-wins acceptance |
| CLI03 | injected pre-response runtime/manifest initialization failure | exit 3, no structured response or closeout |
| REG01 | duplicate registry digest | `host_error/registry_integrity`, no component read/guest |
| REG02–REG04 | absolute path, `..` escape, and symlink escape | `host_error/registry_integrity`; anchored/no-follow validation rejects before reading the escaped target |
| WR01 | parameterize writer faults between observation, case, batch-response, summary, harness-log, handoff, and final-token steps | nonzero/non-PASS; run marked INCOMPLETE; no reusable run ID or closeout; all prior evidence byte-identical |
| WR02 | two successive green runs in the writer self-test | distinct run-scoped handoffs and evidence roots; both remain byte-identical throughout the self-test and their hashes enter the real harness log; no self-test run is selected for real closeout |
| WR03 | synthetic secret-like marker presented to each writer boundary | scan rejects in memory before the target `O_EXCL` write; no real credential is used and no immutable file needs redaction |

Writer self-tests use disposable `v26/integration/.build/**` directories, never preserved evidence runs. Their preservation assertions hold through the test; only those disposable directories are cleaned afterward. A real writer/batch crash leaves the real run INCOMPLETE and non-PASS; a later run must use a fresh run directory. Crash-time complete-summary hardening is not claimed and is registered as `V26-INT-MISS-04`.

### 9.6 Deliberately uncached semantic freshness status

Required linear-memory freshness cases P11–P15 and the surviving KR01–KR03 known-reuse controls in §0.2 must pass; KR04–KR06 are removed and must not be replaced with impossible raw probes. WebAssembly-global/table-content freshness and deallocation/RSS are expected open gaps, not `not_applicable` passes. If required freshness artifacts cannot be built from the existing offline toolchain, the gate is red/INCOMPLETE; the implementer may not silently substitute constructor assertions. Only the explicitly registered missing dimensions may be emitted open.

## 10. New authoritative gate and evidence

### 10.1 One gate, never W6's gate

Authoritative command from the repository root:

```bash
PATH=/opt/homebrew/bin:$PATH uv run --frozen --no-sync python v26/integration/run_checks.py
```

The runner uses Python standard library only and invokes integration Cargo tests/builds with `--offline --locked`, `CARGO_NET_OFFLINE=true`, and a fresh temporary target under `v26/integration/.build/`. It invokes the Rust batch binary once for the primary matrix, retains the one-request CLI only for separately inventoried CLI failure controls, and asserts the ENG01 same-Engine facts. It removes only that disposable build cache afterward; it never deletes or rewrites evidence. `--no-sync` prevents uv environment synchronization/install. No provider, PostgreSQL, DuckDB, or network environment is needed or used.

There are no authoritative `--layer`, `--narrow`, `--gate`, or W6 passthrough modes. Rust unit tests and development commands are non-authoritative. In particular, never run `v26/w6/run_checks.py` for G0 acceptance and never cite a W6 `RESULT PASS` as the integration result.

The integration no-argument gate owns its own run ID `integration-YYYYMMDDTHHMMSSZ-<pid>x<6-digit-fraction>`, summary schema, case inventory, and final token:

```text
RESULT PASS
result_token=pass_offline_observation_spike_only_not_production
run_id=<integration-...>
```

PASS requires every required case and comparator self-test to pass, exact expected/actual inventory reconciliation, no unexpected missing/fail, all protected-input hash checks stable, every declared open gap emitted, and successful completion of every evidence/handoff write. The final token is printed only after the run-scoped green handoff is durable. Declared open gaps do not count as passes. Red before handoff prevents handoff creation. Any writer/batch failure preserves evidence, marks the run INCOMPLETE, and forbids closeout, commit, or push; if failure occurs after an immutable pending handoff was created, that handoff remains non-authoritative. A run ID is never reused after any failure.

### 10.2 Append-only evidence layout

```text
v26/integration/evidence/<run-id>/
  cases/<case-id>.json          # request/response, expected/actual, lifecycle and no-receipt assertions
  observations.jsonl            # one append-only observation per expanded case
  fixtures/                     # O_EXCL run-local mutated inputs and harness overrides; never W6 writes
  harness-config.json           # trusted batch cases, override paths and typed faults; not a production request
  batch-response.json           # single-process responses and same-Engine accounting
  protected-inputs.json         # before/after hashes of consumed W6/contract/design/investigation inputs
  harness-log.json              # commands, exit codes, inventory and comparator self-test facts
  summary.json                  # counts, result token, authorization boundary, open-gap arrays
```

Directory mode is 0700 and files 0600. Structured records are canonical UTF-8 JSON/JSONL; binary component/cwasm and other opaque fixture files are exact immutable bytes, with SHA-256 digests and byte lengths recorded in structured evidence. Every file is created with `O_EXCL`; no overwrite, truncate, unlink, or follow-symlink write. `observations.jsonl` is opened once with append+exclusive creation by the single gate writer. All case IDs and paths are unique. Every structured document is serialized and secret-scanned in memory **before** its `O_EXCL` write; binary fixture bytes are secret-scanned byte-wise before their `O_EXCL` write without UTF-8 decoding or mutation. Scanning covers provider keys, Authorization, PG credentials, and accidental environment dumps; fixture inputs/outputs contain no secrets. No post-write redaction is possible.

`summary.json` carries exactly `W6-MISS-02..09` in `upstream_open_gaps`, integration gaps in `integration_open_gaps`, and `authorization_boundary=offline_adapter_spike_only_not_production`. It also records source investigation SHA-256, W6 baseline commit/run, integration source/config hashes, exact expanded case counts, and any `not_applicable` reasons. No public evidence contains a provider key, prompt/content/reasoning, real credential, or production token.

On gate green the runner creates `v26/integration/handoff/<run-id>.json` with `O_EXCL`, status `gate_green_pending_independent_review`, the same open-gap arrays, and `production_authorized=false`, `w7_created=false`. Every green run gets a distinct immutable handoff; none is rewritten or unlinked. Closeout names exactly the independently reviewed run. A green handoff is not production or W7 authorization.

## 11. File-by-file impact

All paths below are new except the explicitly named read-only references and closeout plan/reviews.

| path | responsibility |
|---|---|
| `v26/integration/host/Cargo.toml` | Exact offline dependencies and W6 path dependency; no workspace/root manifest edit |
| `v26/integration/host/Cargo.lock` | Committed offline resolution; no new dependencies |
| `v26/integration/host/src/lib.rs` | Narrow single-attempt library entrypoint plus one-Engine batch entrypoint |
| `v26/integration/host/src/model.rs` | Closed serde request/response types, exact field validation, hex/UUID helpers, local schema constants |
| `v26/integration/host/src/budget.rs` | Thirteen-field validation, clock/duration test seams, limiter state, usage/classification |
| `v26/integration/host/src/adapter.rs` | Registry resolution, expected-ABI binding, W6 preflight, fresh invocation, lifecycle/outcome evidence |
| `v26/integration/host/src/harness.rs` | Closed batch-only override/fault configuration, anchored run-scoped resolution, batch response/runtime accounting |
| `v26/integration/host/src/bin/v26_integration_observe.rs` | One-request development/CLI-control mode plus single-process authoritative batch mode; no SQL/server/receipt/raw mode |
| `v26/integration/host/tests/request_matrix.rs` | Shape, budget, zero-fuel, capability, and failure-classification unit tests |
| `v26/integration/host/tests/freshness.rs` | Fresh attempts and the explicitly labeled surviving KR01–KR03 known-reuse controls in §0.2 |
| `v26/integration/fixtures/registry.json` | Non-authoritative fixture locator and W6/integration source coordinates |
| `v26/integration/fixtures/bodies/freshness.c` | Linear-memory inheritance detector using existing W6 C17 glue ABI; Wasm-global/table freshness remains open |
| `v26/integration/fixtures/artifacts/**` | Committed integration-only components/cwasm/descriptors/identities/build provenance |
| `v26/integration/fixtures/build_fixtures.py` | Optional offline reproducibility helper using existing W6 recipe/toolchain; not an authoritative gate and never writes W6 |
| `v26/integration/vectors/requests/**` | Closed base requests and single-fault mutation definitions, including all 13 missing-field cases |
| `v26/integration/vectors/matrix.json` | Stable case IDs, expected plane/stage/resource, lifecycle/no-receipt assertions |
| `v26/integration/run_checks.py` | Sole authoritative coordinator, offline Cargo runner, matrix/evidence/handoff writer |
| `v26/integration/README.md` | Scope, exact command, authoritative run/counts/token, non-claims, open gaps, upstream provenance |
| `v26/integration/evidence/<run-id>/**` | New append-only executable evidence only |
| `v26/integration/handoff/<run-id>.json` | Green-only run-scoped pending-review handoffs; immutable and no W7 naming/content |
| `docs/reviews/v26-integration-conformance-matrix-2026-12-07.md` | Requirement → case → evidence mapping and exact inventory reconciliation |
| `docs/reviews/v26-integration-deviation-ledger-2026-12-07.md` | Integration gaps plus unchanged W6-MISS-02..09 dispositions |
| `docs/reviews/v26-integration-observation-spike-review-2026-12-07.md` | Independent implementation/source/evidence review and verdict |
| `docs/reviews/v26-integration-observation-spike-plan-critique-2026-12-07.md` | This plan's independent critique; planning artifact, not executable acceptance |

No root `.gitignore` change is made. Disposable `.build` content is removed by the runner; `__pycache__` remains ignored/uncommitted. If evidence or another required path is ignored, stop and report rather than editing ignore rules or force-adding.

## 12. Execution index and path-exclusive lanes

G0 is one milestone. WI-1 through WI-6 are implementation work items, not separate milestone gates and not authorization for interim milestone commits. Lane ownership is exclusive; two agents may work concurrently only on disjoint owned paths. Review agents write only their named review document.

| work item | Goal | Done when | Key files | Dependencies | Size |
|---|---|---|---|---|---|
| WI-1 / Lane A | Freeze executable models | Closed request/response and batch/harness serde tests cover every field/type, duplicate members, exact 13 fields, UUID/attempt/hex, empty capability, and response planes | `host/Cargo.*`, `model.rs`, `request_matrix.rs` | G0 plan | M |
| WI-2 / Lane A | Reuse W6 without editing it | Expected-ABI binding and six-stage preflight propagate exactly; adapter-owned fresh execution enforces selected budgets, complete output, raw outcomes, and no-receipt flags | `lib.rs`, `budget.rs`, `adapter.rs`, `harness.rs`, CLI | WI-1; actual W6 public API | L |
| WI-3 / Lane B | Add only necessary integration fixtures | C17/cpp20 and selected negatives resolve read-only; the freshness artifact has reproducible source/cwasm coordinates; 496-byte C17 input proves full 512-byte output; KR01/KR02 detect inheritance and KR03 proves post-trap re-entry refusal | `fixtures/**`, `freshness.rs` | WI-1 model; existing offline W6 recipe/toolchain | M |
| WI-4 / Lane C | Build matrix and new gate | Every §9 expanded case runs through the batch or a named control interface, ENG01 holds, comparator/writer self-tests can fail, evidence is append-only, counts reconcile, protected hashes stay stable, open gaps emit, red stops | `vectors/**`, `run_checks.py` | WI-2 and WI-3 complete | L |
| WI-5 / coordinator + independent reviewer | Reconcile evidence and review | New final-candidate gate green; reviewer checks that exact source/run and returns no blocking finding; README/matrix/ledger/run-scoped handoff agree on run and gaps | README, named docs/reviews, handoff | WI-4 green | M |
| WI-6 / coordinator | Audit and publish one milestone | Exact path allowlist/staging audit passes; one non-amend commit containing the run ID is pushed non-force; unrelated dirty paths untouched | enumerated allowlist only | WI-5 review PASS | S |

### 12.1 Sequencing and ownership rules

1. Lane A owns `v26/integration/host/**`; Lane B never edits its Cargo manifest or tests.
2. Lane B owns `v26/integration/fixtures/**`; Lane A consumes the frozen registry/artifact interface but does not write it.
3. Lane C owns `v26/integration/vectors/**` and `run_checks.py` only after WI-2/WI-3 interfaces are available. Only the gate process writes `evidence/<run-id>/**` and the green handoff.
4. The coordinator alone owns `v26/integration/README.md`, this plan, and `docs/reviews/v26-integration-*.md`, except that the independent reviewer exclusively writes its named review file.
5. No lane writes contracts/designs/W2–W6, V25/W3, root manifests, `.gitignore`, another lane's files, or an existing evidence run. A cross-path need is handed back to the coordinator rather than patched concurrently.
6. Any red required case, missing required freshness fixture, review blocker, or path-audit violation marks G0 **INCOMPLETE**. Do not split a partial “completion” commit.

## 13. Verification, independent review, and closeout

### 13.1 Gate and focused checks

The sole authoritative acceptance is the no-argument command in §10.1. It internally runs request/budget unit tests, freshness controls, all expanded matrix cases, protected-input checks, evidence inventory checks, CLI/registry/writer controls, one-Engine batch accounting, and the comparator self-test.

Useful but non-authoritative development checks are:

```bash
cargo test --manifest-path v26/integration/host/Cargo.toml --offline --locked
```

with a disposable integration-local `CARGO_TARGET_DIR`, and direct one-request CLI probes. Neither substitutes for the gate. Do not run W6's gate or access external services.

### 13.2 Independent implementation Review

Select a final green candidate, then dispatch one independent RepoPrompt design Review of that exact source and run. The reviewer must read this plan, current integration source, the authoritative run summary/cases, the unchanged investigation, and load-bearing W6/contract source. It writes only `docs/reviews/v26-integration-observation-spike-review-2026-12-07.md` and returns `PASS` or `FAIL` with source-backed findings.

Review scope:

- exact request/response and 13-field shape, zero-fuel choice, capability non-authority, and epoch-off claims;
- expected-ABI binding and W6 byte/ABI/cwasm order, including no premature deserialize;
- limiter/fuel versus trap/host classification and complete bounded output;
- fresh-attempt semantic probes P11–P15, including post-call `host_error`, plus the surviving KR01–KR03 controls in §0.2, with WebAssembly-global/table/deallocation still missing;
- every pre-guest no-receipt assertion and absence of production enum/fingerprint/trust mapping;
- gate independence, one-Engine batch accounting, harness-only mutation/fault provenance, CLI/registry/writer controls, append-only evidence, exact counts/open gaps, protected paths, and absence of network/provider/PG/DuckDB/dependency installation;
- path exclusivity and unrelated dirty-file preservation.

The reviewer is not Oracle and cannot adjudicate C1/C4/production semantics. It may approve only source-backed local choices. Any material semantic conflict becomes an owner decision and blocks the affected claim. All actionable findings are verified and fixed before one fresh full gate; do not amend an existing evidence run or handoff. Any integration source/fixture/gate change after a review requires both a new run and a new independent review of that new run. Closeout proceeds only on the reviewed final green candidate.

### 13.3 Green closeout artifacts

After review PASS on the selected final green run:

1. Update `v26/integration/README.md` with the final run ID, exact expanded counts, result token, gate command, independent review path/verdict, and non-production boundary.
2. Write the conformance matrix mapping every requirement and §9 case to `cases/<case-id>.json`; reconcile summary/case/observation counts and comparator controls.
3. Write the deviation ledger with integration-local gaps and every W6-MISS-02..09 disposition from §15. Include `W6-MISS-01=NOT_TRIGGERED` only as upstream history, not a new open item.
4. Revalidate the selected run's `handoff/<run-id>.json` read-only: run ID/hashes/open arrays match summary; status remains `gate_green_pending_independent_review` because it is immutable. README/review supply the later review verdict separately.
5. Verify the investigation still has the pinned SHA-256 and all consumed W6/contract/design hashes match `protected-inputs.json`.
6. If anything is red, missing, or inconsistent, stop with G0 INCOMPLETE; no commit/push.

### 13.4 Path audit, commit, and push

Because the checkout already contains unrelated modified/untracked files, do not demand or create a globally clean worktree. Capture a baseline status/hash list at spike start. At closeout require:

- no new or changed path outside the allowlist `v26/integration/**`, this plan, `docs/reviews/v26-integration-*.md`, and the unchanged pinned investigation if it is included as the directly related baseline;
- no content change to any preexisting dirty V25/W3/root file;
- `git status --short -- v26/contracts v26/designs v26/w2 v26/w4 v26/w5 v26/w6` shows no new or changed entry relative to the spike-start baseline; preexisting untracked W6 build/probe artifacts are recorded and left untouched, and W3's preexisting state is unchanged;
- no disposable build cache, `__pycache__`, secret-bearing file, or unrelated export is staged;
- `git diff --cached --name-only` contains only explicitly staged allowed paths. If the unchanged investigation is staged, verify its pinned hash first; otherwise leave it unstaged and record that the plan's baseline reference is local-only.

Stage path by path—never `git add -A` or `git add .`; never force-add ignored evidence or edit `.gitignore`. Inspect staged status again. Create exactly one non-amend milestone commit:

```text
v26: add offline execute-step observation adapter

run: <final-integration-run-id>
Co-Authored-By: Claude Code <noreply@anthropic.com>
```

Do not use `--no-verify`. Push with `git push origin main`; never force-push. If rejected, fetch and inspect. Rebase only if it can proceed without disturbing unrelated dirty files; otherwise stop and ask the owner. Never use force or `reset --hard` to resolve divergence.

## 14. Tradeoffs, risks, and required mitigations

| risk | mitigation / residual limitation |
|---|---|
| Direct W6 library use omits expected-ABI binding | Explicit public helper call and L12 negative; fail closed on host coordinate drift |
| Unsafe cwasm deserialization becomes trusted merely because a fixture exists | Same-Engine fresh precompile plus fresh/supplied digest checks before deserialize; `CwasmBound` only; no authenticity claim |
| Adapter duplicates W6 invocation bookkeeping | Keep invocation layer narrow; reuse preflight; test stage propagation, empty linker, current ABI, and fresh lifecycle; do not fork W6 admission |
| Limiter/fuel errors are misclassified from strings | Adapter-owned denial flags and typed out-of-fuel inspection; arbitrary traps remain trap, internal failures host_error |
| Zero fuel silently means unlimited or invalid | Exact fuel installed; P06 proves accepted-then-local-budget with typed out-of-fuel and stage-consistent lifecycle flags; C4 production classification remains open |
| Deadline field implies hard timeout | Local integer wire format, future validation, `absent_epoch_off` marker, no ticker; P10 makes the limitation visible |
| Post-hoc time caps imply interruption/performance | Zero/injected-duration deterministic tests; total-preflight and instantiate-only labels; W6-MISS-06 stays open |
| Serialization cap is overclaimed | Request + successful-response-only local rule; diagnostic exemption and C4 accounting gap explicitly recorded |
| Constructor freshness is mistaken for semantic freshness | Linear-memory freshness probes cover ok/guest_err/trap/local_budget/post-call host_error; KR01/KR02 prove inheritance detection after raw ok/guest_err and KR03 proves post-trap re-entry refusal, while adapter-level branch evidence remains P14/P15; WebAssembly-global/table/deallocation gaps stay open |
| Raw guest errors/traps become production errors | Preserve raw kinds/hashes/previews; no `business_error`, `budget_exhausted`, SQLSTATE, or receipt mapping |
| Fixture coordinates become a trust chain | Registry labeled non-authoritative; no handle/roles/source-catalog approval; C1 gates remain explicit |
| Existing dirty worktree is overwritten or committed | Path-exclusive lanes, baseline hashes/status, exact staged-path audit, no bulk add/ignore edits |
| Offline green is misread as integration/production readiness | Unique result token, README/handoff non-claims, all open gaps propagated, real-PG/C1/C4/P1/release gates below |

## 15. Open gaps and explicit owner gates

### 15.1 W6-MISS-02..09 carried unchanged

Every integration summary, ledger, and handoff carries this exact array:

```json
["W6-MISS-02","W6-MISS-03","W6-MISS-04","W6-MISS-05","W6-MISS-06","W6-MISS-07","W6-MISS-08","W6-MISS-09"]
```

| ID | status after G0 |
|---|---|
| `W6-MISS-02` | **OPEN — corroboration only.** Producers observations do not prove language distinction or source/catalog provenance. |
| `W6-MISS-03` | **OPEN — real controlled PostgreSQL/pgrx required.** G0 proves no DDL/catalog/cache/transaction/receipt/role/backend/PG-error behavior. |
| `W6-MISS-04` | **OPEN — P1 required.** Nonzero-import rejection proves closure, not host-import readiness. |
| `W6-MISS-05` | **OPEN — additional real frontends/ecosystems required.** C17/C++20 reuse adds no Rust/Swift readiness. |
| `W6-MISS-06` | **OPEN — authorized controlled benchmarks required.** Fuel/timing observations are not performance/latency evidence. |
| `W6-MISS-07` | **OPEN — new C++ runtime fixtures required.** Exceptions/RTTI/libc++/threads/static constructors are not proven. |
| `W6-MISS-08` | **OPEN — C1 + production measurements required.** Echoing W6 coordinates and canonical status `missing` does not create a canonical fingerprint. |
| `W6-MISS-09` | **OPEN — genuinely independent toolchain evidence required.** C/C++ share LLVM/Clang and cannot close P4 independence. |

Integration-local gaps additionally include WebAssembly-global/table-content freshness (`V26-INT-MISS-01`), independent deallocation/RSS (`V26-INT-MISS-02`), diagnostic-envelope serialization accounting (`V26-INT-MISS-03`), crash-time complete-summary/transactional multi-file evidence hardening (`V26-INT-MISS-04`), and the owner-authorized wasmtime post-trap re-entry semantics/removal of impossible raw reuse controls KR04–KR06 (`V26-INT-MISS-05`). A partial/crashed run is always INCOMPLETE/non-PASS and cannot close out, but the spike does not claim crash-complete recovery. These are emitted open, never counted as passes. Any further missing required probe is a gate failure, not a new silent waiver.

### 15.2 Owner decisions and evidence gates beyond G0

| gate | required decision/evidence before any broader claim |
|---|---|
| **C1 identity and descriptor contract** | Freeze artifact/descriptor canonicalization, engine-fingerprint input inventory, canonical encoding/domain/versioning, binary/build/provenance ownership, backend evidence split, deserialization/platform/upgrade policy, and canonical vectors. No third local formula is authorized. |
| **C1 trust, roles, and lifecycle** | Freeze approval selection/state/build policy, signer/builder/attestation authenticity, revocation/expiry, external-reference security, catalog/cache generations and invalidation, direct-call GRANT/RLS/audit, and receipt-writer authority. Unresolved direct-call role/audit blocks production integration. |
| **C4 budget/error semantics** | Freeze complete parent/child accounting, production zero-limit classifications, compile/instantiation/serialization caps, deadline/cancel precedence, typed errors/SQLSTATEs, and receipt metadata. G0's local zero-fuel and serialization choices are non-authoritative. |
| **P0 real-PostgreSQL integration** | Separately authorize and test the current result ABI with actual source/cwasm resolution, catalog/approval/attestation, transaction/receipt atomicity/rollback/visibility, GRANT/RLS/roles, `siglongjmp`/panic/SPI/subtransaction cleanup, QUERY_CANCELED/statement timeout/FATAL/abort, backend/fork/restart lifecycle, ResourceLimiter, and target-platform epoch/ticker matrices. W2's older ABI evidence is insufficient. |
| **P1 host imports** | Separately approve ABI/version and capability/callback threat model; prove opaque unforgeable handles, per-call operation authorization, query same-snapshot confinement, row/byte/time caps and meet, RLS/identity/search_path, nested depth/lock ordering, and repeated error/trap/cancel survival. Keep imports disabled until then. |
| **Release/evidence** | Independent source review plus fresh authorized executable acceptance on target platforms; reconcile all evidence and open gaps. Offline G0 green, plan review, unavailable Oracle routes, or documentation alone cannot authorize production or W7. |

## 16. Planning-route record and surviving questions

The prescribed Context Builder plan pass was attempted against this plan's curated Background and failed before analysis with `Context Builder discovery finished without its MCP route`. No export, model response, or semantic adjudication resulted. Earlier investigation Oracle quota failure likewise supplied no verdict. This plan therefore makes only source-backed local choices and requires independent RepoPrompt Review; it does not claim Oracle approval.

The independent design critique at `docs/reviews/v26-integration-observation-spike-plan-critique-2026-12-07.md` returned **FAIL** on the pre-revision draft with six findings. This revision resolves them through run-scoped handoffs and final-run review ordering; a one-Engine batch interface; typed harness-only overrides/faults; post-call `host_error` freshness; typed zero-fuel evidence with explicit stage alternatives; and CLI/duplicate-member/registry/writer/secret-scan controls plus crash-hardening gap registration. No second critique or Oracle adjudication is claimed.

The surviving questions are exactly the owner-gated items in §15.2 plus the explicitly registered `V26-INT-MISS-01..05` gaps. Local architecture, request/response shape, empty capability context, zero-fuel classification, epoch-off behavior, outcome planes, failure order, gate ownership, and evidence rules are resolved for G0 and need no further user checkpoint.

## 17. References

- `docs/investigations/v26-integration-seams-2026-12-07.md` (pinned SHA-256 above)
- `v26/designs/pgwasm-1.0-engine-2026-12-03.md:38-80`, `:123-171`, `:190-240`, `:274-280`, `:331-334`
- `v26/designs/agent-foundation-postgres-pgwasm-2026-12-03.md:36-59`
- `v26/contracts/wit/fiber.wit:1-15`; `v26/contracts/wit/README.md:17-32`
- `v26/contracts/schema/logical-schemas-v2.md:44-75`, `:89-123`, `:146-209`, `:250-310`
- `v26/contracts/schema/0002_pgagent_wasm_catalog.sql:1-226`
- `v26/w2/README.md:42-75`; `v26/w2/pgrx/src/lib.rs:145-166`, `:949-1505`, `:1669-1687`, `:2754-2805`, `:3185-3204`; `v26/w2/pgrx/src/runtime_config.rs:1-23`
- `v26/w6/README.md:3-91`; `v26/w6/host/Cargo.toml:1-21`; `v26/w6/host/src/runtime.rs:121-198`, `:200-481`, `:586-668`; `v26/w6/host/src/cli_support.rs:98-215`; `v26/w6/host/src/identity.rs:43-194`; `v26/w6/abi/expected_abi.json:1-76`
- `docs/plans/v26-w6-green-repair-plan-2026-12-06.md:337-429`; `docs/plans/v26-w6-multilang-body-plan-2026-12-06.md:493-520`
- `docs/reviews/v26-w2-conformance-matrix-2026-12-05.md:21-63`; `docs/reviews/v26-w6-conformance-matrix-2026-12-06.md:30-118`; `docs/reviews/v26-w6-deviation-ledger-2026-12-06.md:7-54`
