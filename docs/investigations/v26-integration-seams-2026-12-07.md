# Investigation: v26 PostgreSQL/pgwasm Integration Seams

日期: 2026-12-07
基线: W6 green commit `4d42297f9bf4d08de0f695554635291e278a38bf`; run `w6-20261206T183938Z-20241x904000`
性质: offline, non-production integration-seam investigation only
状态: **Complete — current-source audit; no gate executed and no production authorization**

## Summary

**Verdict:** the smallest truthful next seam is a separately authorized, offline, standalone Rust **observation adapter** that presents an `execute_step`-shaped local request/response boundary while reusing W6's zero-import byte/ABI/cwasm runtime. The existing W6 CLI is runtime substrate, not that adapter; W2's `w2_execute_step` is a real scratch-PostgreSQL observation wrapper but uses an older ABI and is not the production API. The proposed adapter must not masquerade as a PostgreSQL function, catalog executor, capability implementation, or persistent receipt writer.

P0 remains closed zero-import. Any `invoke`, `query`, WASI, or other host import is a later P1 capability opening requiring a contract upgrade and explicit authorization. The production canonical engine-fingerprint input inventory is not frozen: C1 must decide its inputs and their separation from artifact, compiler, build, attestation, and backend evidence. Real PostgreSQL is mandatory for SQL/role/catalog/transaction/receipt/`siglongjmp`/backend-lifecycle claims. Every `W6-MISS-02..09` item remains open.

## Scope and Non-goals

This investigation uses current source and preserved spike evidence to delimit a future offline, non-production seam. It does not:

- implement an adapter or production integration;
- modify contracts, designs, W2-W5, W6 evidence, gates, or source code;
- create W7 or authorize a contract upgrade;
- use DuckDB, providers, networks, or dependency installation;
- run a gate or treat a documentation review as executable acceptance;
- touch unrelated dirty V25/W3 files or any preserved evidence.

Only this report was edited.

## Questions to Answer

1. What is the intended `pgagent_wasm.execute_step` outer boundary, and how does it differ from W2's wrapper and W6's standalone host?
2. Does P0 require host imports, and what gates apply to any future host import?
3. Which fingerprint facts do W2/W6 actually hash, which facts are only measured, and which production facts remain unassigned?
4. What catalog/attestation/approval dependencies must fail closed before execution, and what requires real PostgreSQL?
5. What are the truthful dispositions of `W6-MISS-02..09`?

## Background / Prior Research

- Baseline commit `4d42297f9bf4d08de0f695554635291e278a38bf` exists with parent `d79e616f85b988d6afc8754b1e07dc7e13e06fc2`, subject `v26: implement w6 multilang spike and repair evidence serialization`; `git merge-base --is-ancestor` against current `HEAD` exited 0.
- That commit contains 77 tracked files under the authoritative W6 evidence run, so the green evidence is committed history rather than only a dirty-worktree artifact.
- W6 reports `pass_green_spike_only`, 75 per-case records, 56 `case_states`, and 61 comparator cells; its README expressly withholds production, host-import, PostgreSQL-integration, contract-upgrade, and W7 authorization (`v26/w6/README.md:3-17`, `v26/w6/README.md:37-48`, `v26/w6/README.md:89-91`).
- The handoff has `authorization_boundary="spike_only_not_production"`, forbids treating PostgreSQL trust-chain execution, host imports/WASI, or production enablement as delivered, and carries exactly `W6-MISS-02..09` in `preauthorized_missing` (`v26/w6/handoff/w6-to-w7.json:1`).
- The W6 ledger marks all eight as `EMITTED_OPEN`; `W6-MISS-01` was not triggered in this green run (`docs/reviews/v26-w6-deviation-ledger-2026-12-06.md:7-19`).
- The engine and foundation documents are design drafts, and the WIT/schema artifacts are drafts, not a frozen production implementation (`v26/designs/pgwasm-1.0-engine-2026-12-03.md:1-4`; `v26/designs/agent-foundation-postgres-pgwasm-2026-12-03.md:1-4`; `v26/contracts/wit/README.md:1-4`; `v26/contracts/schema/logical-schemas-v2.md:1-6`).

## Investigator Findings: boundary and host imports

### A1. Intended outer boundary

The design's execution unit is one `execution_id + attempt`: bytes enter, bytes or a typed error leave, and mutable Store/Instance state is fresh per step and attempt. Retries after success, business error, trap, host/SQL error, cancellation, abort, or crash must not reuse guest state. P0 links no WASI; only instance-private memory/table/global state is recovered by discarding the instance, not host effects or committed outcomes (`v26/designs/pgwasm-1.0-engine-2026-12-03.md:38-58`).

The logical mechanism-layer call is:

```text
pgagent_wasm.execute_step(
  artifact_digest, abi_version, input bytes, execution_id, attempt,
  budget_context, capability_context
) -> outcome
```

It is the generic execution mechanism and unique SQL-visible outer boundary; it must not learn fiber/pin/inverse-ledger/routing/target/episode policy. Direct invocation authority is itself a capability, with orchestration traffic intended to pass through the composition layer (`v26/designs/pgwasm-1.0-engine-2026-12-03.md:190-237`). The foundation design assigns execution, resource governance, artifact verification, and the `siglongjmp` firewall to L0 while assigning composition and lifecycle policy above it (`v26/designs/agent-foundation-postgres-pgwasm-2026-12-03.md:36-59`).

“Outer boundary” also describes error ownership: only the SQL call site may finally `ereport`; internal layers return structured errors. `QUERY_CANCELED`, statement timeout, FATAL, process exit signals, and outer abort must propagate after narrow cleanup rather than become guest-swallowable outcomes (`v26/designs/pgwasm-1.0-engine-2026-12-03.md:66-80`). Direct-call role/audit shape is expressly a P0 closeout item that blocks integration while unresolved (`v26/designs/pgwasm-1.0-engine-2026-12-03.md:331-334`).

### A2. W2 and W6 are not interchangeable implementations

| dimension | W2 current source | W6 current source | consequence |
|---|---|---|---|
| host | scratch pgrx/PostgreSQL observation extension | standalone Rust host | only W2 supplies real-PG spike evidence; neither is production |
| SQL/boundary | `w2_execute_step(artifact_digest, execution_id, attempt, step_label, abi_version, input, budget_context)` | fixture/input-oriented host API, no SQL function | W2 adds observation `step_label` and lacks logical `capability_context`; W6 lacks execute-step admission |
| ABI | `step(list<u8>) -> list<u8>` | `step(list<u8>) -> result<list<u8>,string>` | W6 components cannot be dropped into W2 unchanged |
| runtime config | fuel on, epoch off, 524,288-byte wasm stack, Cranelift | imports the same W2 config by path | no current hard-deadline or production epoch claim |
| trust evidence | catalog/source/approval/build/cwasm/attestation chain under fixture simplifications | file-backed identity plus byte/core/surface/cwasm checks | different halves of the seam, not equivalent trust proofs |

W2 calls its wrapper spike-only and not the production API (`v26/w2/README.md:50-75`; `v26/w2/pgrx/src/lib.rs:3185-3204`). Its validator requires the older non-result return shape (`v26/w2/README.md:42-48`; `v26/w2/pgrx/src/lib.rs:1669-1687`). W6's expected ABI matches the current draft WIT result shape (`v26/w6/abi/expected_abi.json:52-75`; `v26/contracts/wit/fiber.wit:1-7`). This ABI mismatch is decisive: W2's green PostgreSQL evidence cannot be relabeled as acceptance of W6's current ABI.

### A3. W6 is the reusable offline substrate, not yet the boundary adapter

W6 verifies file-backed identity first, parses component bytes and target-core ABI, freshly precompiles the exact inspected component with the same Engine, requires both fresh and supplied cwasm digests to equal the approved fixture coordinate, deserializes only afterward, and then validates component surface and descriptor coordinates (`v26/w6/host/src/runtime.rs:200-367`, `v26/w6/host/src/runtime.rs:370-481`). Surface validation rejects nonzero imports, missing/unknown exports, async shape, and wrong result/ok/error types (`v26/w6/host/src/abi.rs:313-385`, `v26/w6/host/src/abi.rs:422-470`); core inspection separately rejects legacy/unknown exports and target-core imports (`v26/w6/host/src/byte_inspect.rs:961-998`, `v26/w6/host/src/byte_inspect.rs:1047-1052`).

Every `invoke_prepared` constructs a fresh limited Store, installs fixed 500,000,000 fuel, uses an empty linker, instantiates, binds typed `step`, and calls once. Memory and table limits are fixed at 64 MiB and 1024 entries (`v26/w6/host/src/runtime.rs:14-16`, `v26/w6/host/src/runtime.rs:586-639`). The host distinguishes pre-guest rejection from accepted `ok`, `guest_err`, and `trap` observations with hashes and fuel/trap evidence (`v26/w6/host/src/runtime.rs:145-198`, `v26/w6/host/src/runtime.rs:640-664`). A W6 `guest_err` string is not yet a production closed-enum `business_error`; an adapter must not silently rename it (`v26/contracts/schema/logical-schemas-v2.md:278-310`).

The missing seam is therefore precise: W6 has no `execution_id/attempt` admission, complete 13-field budget request, logical capability context, configurable per-call budget enforcement, PostgreSQL cancellation surface, catalog authority, or real receipt. Its `PreflightInput` and base report confirm that narrower scope (`v26/w6/host/src/runtime.rs:121-168`). Fresh construction is lifecycle evidence, but semantic non-inheritance of memory/table/global contents still requires explicit probes; construction intent alone is not a freshness proof.

### A4. Zero-import P0 versus P1 host imports

The active draft P0 world is exactly one synchronous export and zero imports. `invoke` and `query` occur only as comments/candidate registrations; their encoding, authorization, errors, budgets, and audit attribution require a contract upgrade (`v26/contracts/wit/fiber.wit:1-15`; `v26/contracts/wit/README.md:17-32`). Engine design §6.1/§6.2 likewise requires a pinned world/canonical ABI and rejection of unknown imports/exports (`v26/designs/pgwasm-1.0-engine-2026-12-03.md:123-147`).

| gate | required semantics | current evidence boundary |
|---|---|---|
| **P0 zero-import** | closed world; approved artifact/build chain; fresh Store/Instance; 13-field budget; finite fuel; memory/table/input/output/serialization and other applicable caps; fail-closed ABI/cwasm; structured error taxonomy; direct-call role/audit closure; real-PG firewall/lifecycle matrix before production | W2/W6 cover disjoint spike subsets. Current shared config has epoch off, so no production deadline/cancellation claim |
| **P1 host import** | versioned ABI upgrade; opaque unforgeable capability context; privileged callback registration; per-call operation authorization; query handle confinement; capability/budget meet; row/byte/time caps; RLS/identity/search_path; nested depth/lock/error/cancel matrix | no authorization and no W6 positive coverage; zero-import rejection is evidence of closure, not readiness to open |

The logical budget has exactly 13 required fields, with absent fields invalid rather than unlimited and nested usage narrowed by meet (`v26/contracts/schema/logical-schemas-v2.md:146-190`). Fuel remains mandatory; ordinary in-library execution's deadline semantics are coarse, nondeterministic, best-effort epoch interruption, not a hard upper bound, and production ticker enablement still requires supplementary gates (`v26/contracts/schema/logical-schemas-v2.md:193-209`). The actual shared config only sets mach-port use off, signal traps off, fuel on, epoch off, stack size, and Cranelift (`v26/w2/pgrx/src/runtime_config.rs:1-23`).

For P1, `capability_context` requires an opaque handle, a finite possibly-empty granted set, execution identity, and audit attribution; SQL function names are not credentials (`v26/contracts/schema/logical-schemas-v2.md:250-275`). Generic `invoke` requires per-call host dispatch authorization, while `query` requires pre-registered read-only same-snapshot handles and strict SQL/result/identity confinement (`v26/designs/pgwasm-1.0-engine-2026-12-03.md:149-171`). P1 opens only after its privilege, resource, RLS/identity/search_path, and error matrices pass (`v26/designs/pgwasm-1.0-engine-2026-12-03.md:274-280`).

### A5. Boundary verdict

A thin offline observation adapter over W6 is justified only as a way to test local execute-step shaping and reuse real W6 runtime behavior. It is not a route around the direct-`execute_step` gate. A production PostgreSQL adapter is a larger P0 integration; host imports are a separate P1 opening. Neither may be inferred from W2/W6 green spike evidence (`v26/w6/README.md:89-91`; `docs/reviews/v26-w2-deviation-ledger-2026-12-05.md:47-56`).

## Investigator Findings: fingerprint, admission, and W6-MISS

### B1. Canonical fingerprint and trust-chain baseline

**B1.1 — The production input inventory is not frozen.** The logical schema fixes the storage representation as lowercase 64-character SHA-256 hex and says `engine_fingerprint` represents the current engine binary, ABI-relevant build configuration, and deserialization-compatibility facts, not a version string. It explicitly assigns the exact canonical inventory to a future C1 implementation-contract upgrade (`v26/contracts/schema/logical-schemas-v2.md:44-48`). Therefore W2/W6 cannot be graded against an already-frozen production list; they are different spike-local approximations.

**B1.2 — Artifact identity and build identity are separate.** `artifact_digest` commits to logical source/descriptor-like facts, while `artifact_build` binds `(artifact_digest, engine_fingerprint, compiler_options_digest)` to a cwasm digest. Engine/compiler changes therefore select another build coordinate without rewriting logical artifact identity (`v26/contracts/schema/logical-schemas-v2.md:58-75`; `v26/designs/pgwasm-1.0-engine-2026-12-03.md:229-229`). Install-time precompilation, backend-local immutable-component caching, and per-call coordinate revalidation are design goals, not evidence that the production cache exists (`v26/designs/pgwasm-1.0-engine-2026-12-03.md:54-58`).

**B1.3 — Compatibility and authenticity are distinct.** Same-Engine fresh-precompile equality is local byte-binding evidence. It does not authenticate the approved source, builder, approval, attestation, or production deserializer compatibility. The design requires an approved artifact with matching ABI/descriptor, a trusted current engine/compiler build, an attestation binding exact cwasm/compiler/engine coordinates to approval and builder, and a consistent source/catalog chain (`v26/designs/pgwasm-1.0-engine-2026-12-03.md:168-169`, `v26/designs/pgwasm-1.0-engine-2026-12-03.md:229-229`).

**B1.4 — Bare DDL is necessary but insufficient.** The DDL enforces digest shapes, inline/reference exclusivity, inline byte digests, and exact foreign-key coordinates across artifact/build/approval/attestation/receipt (`v26/contracts/schema/0002_pgagent_wasm_catalog.sql:8-149`, `v26/contracts/schema/0002_pgagent_wasm_catalog.sql:151-226`). It expressly contains no functions, triggers, roles, GRANTs, or policy implementation (`v26/contracts/schema/0002_pgagent_wasm_catalog.sql:1-5`). Logical loader and receipt-writer roles remain unenforced (`v26/contracts/schema/logical-schemas-v2.md:110-120`).

### B2. Actual W2/W6 fingerprint formulas

#### B2.1 W2 current formula

The complete current `runtime_config.rs` is 23 lines. It sets `macos_use_mach_ports(false)`, `signals_based_traps(false)`, `consume_fuel(true)`, `epoch_interruption(false)`, `max_wasm_stack(524_288)`, and `strategy(Strategy::Cranelift)`. It does **not** set a 2 MiB stack, enable epoch, select `auto`, or declare the memory-reservation/guard, optimization, debug-info, module-cache, SIMD, relaxed-SIMD, or float settings asserted in the earlier partial report (`v26/w2/pgrx/src/runtime_config.rs:1-23`).

W2 canonical JSON sorts object keys and removes insignificant whitespace but has **no trailing LF** (`v26/w2/pgrx/src/util.rs:46-87`). Its executable preimages are:

```text
engine = sha256(
  "w2-spike-engine-fingerprint-v1\n" +
  canonical_json({abi,engine_config,postgresql,rust_toolchain,serialization,wasmtime})
)
compiler = sha256(
  "w2-spike-compiler-options-v1\n" +
  canonical_json({compiler_config,serialization,wasmtime})
)
```

These are the objects constructed at `v26/w2/pgrx/src/runtime_manifest.rs:57-89`. The manifest carries declared PostgreSQL/pgrx, Rust, wasmtime/Cargo-lock, configuration, serialization, and W2 ABI facts (`v26/w2/pgrx/runtime-manifest.json:8-69`). Contrary to the earlier partial report, W2's engine preimage contains **no `config_source_sha256`**. The checker recomputes and compares engine/compiler/manifest digests (`v26/w2/pgrx/src/runtime_manifest.rs:36-135`), and execution fails at admission if coordinate loading fails (`v26/w2/pgrx/src/lib.rs:2754-2805`).

#### B2.2 W6 current formula

W6 imports W2's config at `v26/w6/host/src/lib.rs:1-2` and embeds those source bytes for hashing at `v26/w6/host/src/manifest.rs:6-7`. It checks the declared source hash and the explicit fuel/epoch/mach-port/signals/stack/strategy coordinates before deriving values (`v26/w6/host/src/manifest.rs:68-103`). W6 canonical JSON includes one trailing LF (`v26/w6/host/src/util.rs:88-99`). Its formulas and input values are declared at `v26/w6/host/runtime-manifest.json:3-7` and `:9-68`; the executable preimages are at `v26/w6/host/src/manifest.rs:105-124`:

```text
engine = sha256(
  "w6-spike-engine-fingerprint-v1\n" +
  canonical_json({abi,config_source_sha256,engine_config,rust_toolchain,serialization,wasmtime})
)
compiler = sha256(
  "w6-spike-compiler-options-v1\n" +
  canonical_json({compiler_config,serialization,wasmtime})
)
```

Here canonical JSON includes its trailing LF. W6 deliberately marks itself non-production with canonical status `missing`; its current values are the config hash `068bd476...b8922`, compiler digest `1cec474d...fafe`, and engine fingerprint `989d4028...a194` (`v26/w6/host/runtime-manifest.json:70-76`). Its serialization coordinate says `interoperable=false` and requires same-Engine, exact-component, fresh-precompile digest binding (`v26/w6/host/runtime-manifest.json:52-57`; `v26/w6/host/src/runtime.rs:287-367`).

#### B2.3 Measured, included, and unassigned facts

| fact class | current spike treatment | C1 decision still required |
|---|---|---|
| ABI/world/profile | included in both formulas, but W2 and W6 pin different result shapes | exact WIT/canonical-ABI/adapter identity and versioning |
| declarative config | W2 hashes declared values and a defaults marker; W6 hashes declared values plus config-source bytes | resolved effective configuration, defaults, SIMD/float policy, and canonical serialization |
| Rust/wasmtime/dependency coordinates | versions, host/triple, requested features and selected lock facts are included | actual engine/library binary identity, build provenance, complete compiler/link flags, target CPU and supply-chain inputs |
| PostgreSQL/pgrx/backend | W2 includes version/crate coordinates; W6 includes none; neither authenticates production server or extension binaries | whether server binary/build config, extension shared-library/link identity, and backend identity enter the fingerprint or separate runtime attestation/evidence |
| cwasm serialization | format/producer/binding facts included; W6 checks same-Engine fresh bytes | canonical deserializer-compatibility matrix, version/upgrade policy, target-platform coverage |
| frontend/build inputs | W6 records frontend drivers/flags in identities and measures tool versions outside the engine fingerprint | ownership among `compiler_options_digest`, artifact/build attestation, source/glue identity, and reproducible-build evidence |
| runtime observations | W6 measures Config-debug hash, resolved SIMD/relaxed-SIMD/float booleans, host OS/arch/CPU/AdvSIMD/NEON, and artifact instructions/memory/table/global types outside the fingerprint | which measurements are promotable to canonical identity versus evidence-only |
| process/cache controls | process ids, `engine_id`, `engine_new_count`, cache generations are spike observations | production backend/cache identity and invalidation semantics; they are not binary authentication |

W6's host measurements are explicitly current-host-only, and Cargo features are not treated as proof of SIMD availability (`v26/w6/host/src/feature_evidence.rs:97-137`). Artifact-level instruction/resource observations are separate (`v26/w6/host/src/feature_evidence.rs:140-174`), while the preflight measures clang/clang++/wasm-ld 23.1.6, wasm-tools 1.263.0, and the current Apple M2 SIMD tuple (`v26/w6/run_checks.py:121-175`). Resolved Cranelift ISA and inferred CPU feature vector are explicitly `not_measured` (`v26/w6/host/src/feature_evidence.rs:132-136`).

No current evidence authenticates a production PostgreSQL server binary/build, production extension shared library/linker provenance, actual production wasmtime binary build, production cross-platform cwasm compatibility, or a production backend identity. These are candidate inventory/attestation facts, not a license to stuff every observation into `engine_fingerprint`. C1 must assign ownership and canonical encoding for each class. W6's platform and canonical-fingerprint limitations remain open (`docs/reviews/v26-w6-deviation-ledger-2026-12-06.md:31-38`).

### B3. Admission dependency order and missing trust semantics

#### B3.1 Contract dependencies are not a frozen total execution order

The DDL reference chain requires artifact rows before builds/approvals, matching builds and approvals before attestations, and consistent execution coordinates for receipts (`v26/contracts/schema/logical-schemas-v2.md:68-75`). The design requires all trust links before execution and rejection on source/cwasm/engine/compiler/approval/attestation tamper (`v26/designs/pgwasm-1.0-engine-2026-12-03.md:229-240`). Neither fact alone freezes every implementation stage's total order.

The minimum dependency closure for a future executor is:

1. validate request shape and direct-call authority;
2. resolve artifact and verify actual source bytes, descriptor/artifact identity, invocation ABI, and a valid selected approval;
3. resolve the exact current engine/compiler build coordinate;
4. verify actual cwasm bytes and the exact attestation → approval → builder binding;
5. only then validate cache generation, deserialize, validate the closed ABI surface, and create fresh limited guest state;
6. call once, then let the trusted host settle any eligible receipt in the caller transaction.

This is a **partial safety order**, not a newly adjudicated production stage list. Pre-trust-chain rejection has no complete receipt coordinates and must not fabricate a `step_receipt`; in-boundary typed failures and cancellation/FATAL/abort have different receipt/propagation rules (`v26/contracts/schema/logical-schemas-v2.md:89-91`, `v26/contracts/schema/logical-schemas-v2.md:278-295`).

#### B3.2 W2's implemented spike order

W2 enumerates `artifact_source_verify → approval_resolve → build_coordinate_verify → cwasm_bytes_verify → attestation_verify → cache_validate → cwasm_deserialize → abi_validate → store_create → instance_create → step_export_bind → guest_call → receipt_write` (`v26/w2/pgrx/src/lib.rs:145-166`). Its chain validator reads and hashes actual source bytes before requiring exactly one fixture approval, resolves current spike engine/compiler coordinates, verifies cwasm bytes, and requires exactly one exact-coordinate attestation tied to the selected approval/builder (`v26/w2/pgrx/src/lib.rs:949-1185`, `v26/w2/pgrx/src/lib.rs:1190-1505`). Only afterward does loading/deserialization/ABI/lifecycle proceed.

This is useful fail-closed real-PG spike evidence, not a production approval state machine. Artifact-digest derivation/descriptor canonicalization, multi-approval selection, build-policy semantics, production fingerprints, external references, and GRANT/RLS remain open (`docs/reviews/v26-w2-deviation-ledger-2026-12-05.md:12-16`).

#### B3.3 W6's implemented spike order and identity limits

W6's order is byte/ABI-centric and differs from W2: fixture identity → component/core inspection → same-Engine fresh-precompile and supplied-cwasm binding → deserialize → component surface/descriptor → fresh Store/Instance/call (`v26/w6/host/src/runtime.rs:200-481`, `v26/w6/host/src/runtime.rs:586-639`). `RawTestOnly` never instantiates and is not the primary cwasm-bound path (`v26/w6/host/src/runtime.rs:113-119`, `v26/w6/host/src/runtime.rs:586-599`).

W6's artifact digest is spike-local: domain `v26-w6-spike-artifact-digest-v1`, binary source digest, binary descriptor digest, and artifact-role slug. It checks fixture uniqueness, descriptor/component/source-derived/cwasm coordinates, and UUID-v5-shaped approval/attestation identifiers (`v26/w6/host/src/identity.rs:43-99`, `v26/w6/host/src/identity.rs:104-194`). It does not read source bytes or a PostgreSQL catalog, select an approval, authenticate a builder/signature, resolve production external references, or enforce a catalog state machine. Fixture coordinates are not production trust authority.

#### B3.4 Missing trust semantics

1. **Artifact/descriptor canonicalization:** production artifact-digest derivation and closed descriptor/ABI binding are unfinished C1 work (`v26/contracts/schema/logical-schemas-v2.md:60-66`).
2. **Approval lifecycle and selection:** multiple approvals, withdrawal/supersession, signer authority, status transitions, and `build_policy_digest` semantics are not implemented by the DDL (`v26/contracts/schema/0002_pgagent_wasm_catalog.sql:78-107`; `docs/reviews/v26-w2-deviation-ledger-2026-12-05.md:13`).
3. **Builder and attestation authenticity:** the draft conservatively binds one approved builder identity per approval, but authentication, keys/signatures, revocation, expiry, and multi-builder policy remain future trust-chain decisions (`v26/contracts/schema/logical-schemas-v2.md:68-75`, `v26/contracts/schema/logical-schemas-v2.md:94-99`).
4. **External references:** inline digest checks do not establish immutable object storage, access control, retention/GC, or secure production resolution. W2's run-private nofollow/regular-file resolver is explicitly only a scratch boundary (`docs/reviews/v26-w2-deviation-ledger-2026-12-05.md:15`, `docs/reviews/v26-w2-deviation-ledger-2026-12-05.md:23`).
5. **Catalog/cache lifecycle:** artifact/build status state machines, approval selection, validation generations, engine/compiler upgrade invalidation, and cross-backend visibility remain unimplemented. ABI/toolchain upgrades require new vectors, compatibility matrices, and rollback policy (`v26/designs/pgwasm-1.0-engine-2026-12-03.md:147-147`).
6. **Role/receipt authority:** loader and receipt-writer roles are logical only; direct-call GRANT/RLS/audit, append-only enforcement, and receipt correction/retention require C1/real-PG work (`v26/contracts/schema/logical-schemas-v2.md:110-123`).
7. **Production binary/platform compatibility:** current same-host evidence does not authenticate binaries or establish cross-platform deserializer/backend behavior (`docs/reviews/v26-w6-deviation-ledger-2026-12-06.md:31-38`).
8. **Host-import trust:** P0 is zero-import; capability and callback semantics remain P1 gates (`v26/designs/pgwasm-1.0-engine-2026-12-03.md:165-171`, `v26/designs/pgwasm-1.0-engine-2026-12-03.md:274-280`).

### B4. W6-MISS baseline

The green run emitted `W6-MISS-02..09` as bounded open gaps, not passes (`docs/reviews/v26-w6-deviation-ledger-2026-12-06.md:7-19`). The conformance matrix likewise says green does not close production readiness, canonical fingerprints, PostgreSQL integration, host imports, performance, independent compiler diversity, full C++ runtime features, Rust/Swift readiness, or P4 toolchain independence (`docs/reviews/v26-w6-conformance-matrix-2026-12-06.md:116-118`). Their individual dispositions appear below and remain unchanged by this investigation.

### B5. Existing rejection evidence

**W2 real-PG spike negatives:** the current 80-line matrix records inline source/cwasm DDL rejection, external source/cwasm loader rejection, missing/misbound attestation rejection, engine/compiler mismatch rejection, malformed-cwasm fail-closed behavior, and host-import/unknown-export ABI rejection (`docs/reviews/v26-w2-conformance-matrix-2026-12-05.md:21-43`). Its assertions cover exact chain order, zero receipt delta for pre-guest rejection, digest matching, no premature deserialize, fail-closed deserialize, and zero-import closure (`docs/reviews/v26-w2-conformance-matrix-2026-12-05.md:45-63`). Earlier references to lines 82-115 were stale and have been removed.

**W6 byte/ABI negatives:** the matrix has 28 directional V01-V14 records, but V02-HG, V12-HG, and V14-HG are reference-only `not-applicable`, not executed negatives. Other directional/XP rows cover wrong shapes, nonzero imports, legacy/unknown/missing exports, async shape, non-component bytes, and wrong-language presentation; XP07/XP08 are valid cross-lane controls (`docs/reviews/v26-w6-conformance-matrix-2026-12-06.md:30-65`). C00 supplies exact guest error-string evidence, C17 canonical trap facts, and W6-SEM-01 detects a type-correct semantic mutation after guest entry (`docs/reviews/v26-w6-conformance-matrix-2026-12-06.md:66-85`, `docs/reviews/v26-w6-conformance-matrix-2026-12-06.md:107-114`).

These cases distinguish pre-guest rejection, accepted guest error/trap, and semantic oracle mismatch. They do not establish production typed-error mapping, approval authenticity, catalog transaction behavior, or cancellation propagation.

### B6. Fingerprint/admission conclusion

W2 proves a scratch PostgreSQL/catalog trust-chain subset under an older ABI and fixture simplifications. W6 proves richer current-ABI zero-import byte/cwasm/runtime behavior without PostgreSQL. Combining their evidence is useful for seam design but does not manufacture a production executor. Offline work can test local boundary and byte/ABI/budget mechanics; catalog/transaction/role/firewall/backend claims require a separately authorized real-PG path. The most consequential missing pieces are C1 identity ownership plus approval/builder/attestation authority and lifecycle semantics, not another ad hoc digest formula.

## Investigation Log

### Phase 1 — Scope and baseline

**Hypothesis:** current design/contract and W2/W6 source are sufficient to delimit the seam without executing integration.
**Findings:** confirmed. Git verified the W6 baseline, ancestry, subject, parent, and 77 tracked evidence files. Current sources, not stale exploration notes, were used for every retained line citation.
**Conclusion:** confirmed as an offline source investigation only.

### Phase 2 — Context Builder route

Two bounded calls were attempted, first with `response_type=question`, then context-only `clarify` after the route failure. Both returned:

```text
[-32600] Invalid Request: Context Builder discovery finished without its MCP route
```

No chat, analysis, or adjudication resulted. The task handoff also records earlier Context Builder/Oracle/Devin route failures or partial findings; missing prior analyses were not treated as decisions. Direct bounded reads replaced broad automated discovery.

### Phase 3 — Pair investigation

The Devin-backed pair session `1156749C-5A16-41AC-9DB7-554C96CEF64C` completed and edited only this report's boundary/host-import section. It established the W2/W6 ABI split, W6 runtime/gap analysis, P0/P1 separation, and the observation-only adapter proposition. The coordinator then spot-checked its load-bearing design, WIT, W2 wrapper/validator/chain, W6 ABI/byte/runtime, and contract citations. No gate or network was used.

### Phase 4 — Oracle route

A focused review call with the curated selection failed before analysis with HTTP 403 `insufficient_user_quota` during pre-authorization. It was not retried and supplied no approval, rejection, or independent review. Transient `workspace_authority_superseded` read failures were retried only as direct single-file reads; no conclusion relies on a failed read.

### Phase 5 — Citation correction and synthesis

The audit corrected the earlier partial report's principal errors:

- replaced the fictitious longer W2 config description with the actual 23-line config;
- removed W2 trailing-LF and config-source-hash claims;
- moved W2 formulas to `runtime_manifest.rs:57-89` and W6 formulas/checks to their current locations;
- corrected W6 serialization references to `runtime-manifest.json:52-57`;
- replaced stale W2 chain-validator ranges with `lib.rs:949-1505`;
- replaced citations beyond the current 80-line W2 conformance matrix with `:21-63`;
- removed unsupported upgrade/collision claims and unverified registry citations;
- separated offline adapter evidence from real-PostgreSQL acceptance.

**Conclusion:** the report is source-faithful to the files read in this session. No independent Oracle adjudication is claimed.

## Source Evidence

| evidence | current source locations | what it supports |
|---|---|---|
| intended mechanism boundary | `v26/designs/pgwasm-1.0-engine-2026-12-03.md:38-80`, `:123-171`, `:190-240`, `:274-280`, `:331-334` | fresh attempts, WIT/imports, budget/trust/error/P0-P1 gates |
| layer ownership | `v26/designs/agent-foundation-postgres-pgwasm-2026-12-03.md:36-59` | L0 mechanism versus composition policy |
| active draft ABI | `v26/contracts/wit/fiber.wit:1-15`; `v26/contracts/wit/README.md:17-32` | one result-returning export, zero imports, future candidates only |
| logical catalog/budget/capability/errors | `v26/contracts/schema/logical-schemas-v2.md:44-123`, `:146-209`, `:250-310` | C1 fingerprint gap, FK chain, receipt eligibility, meet, epoch, capabilities, typed errors |
| physical DDL | `v26/contracts/schema/0002_pgagent_wasm_catalog.sql:1-226` | relational constraints only; no executor/roles/policy |
| W2 boundary and limits | `v26/w2/README.md:42-75`, `:197-218`; `v26/w2/pgrx/README.md:168-182` | observation wrapper, older ABI, production gaps |
| W2 chain and ABI implementation | `v26/w2/pgrx/src/lib.rs:145-166`, `:949-1505`, `:1669-1687`, `:2754-2805`, `:3185-3204` | exact spike stage order, fixture selection, old ABI, manifest failure, wrapper |
| actual runtime config | `v26/w2/pgrx/src/runtime_config.rs:1-23`; `v26/w6/host/src/lib.rs:1-2` | six explicit settings and W6 path reuse |
| W2 fingerprint | `v26/w2/pgrx/src/runtime_manifest.rs:36-135`; `v26/w2/pgrx/src/util.rs:46-87`; `v26/w2/pgrx/runtime-manifest.json:8-69` | actual preimages/checker and no trailing LF/config-source hash |
| W6 fingerprint | `v26/w6/host/src/manifest.rs:36-171`; `v26/w6/host/runtime-manifest.json:3-76`; `v26/w6/host/src/util.rs:88-99` | actual config hash/preimages/checker and trailing LF |
| W6 runtime/identity | `v26/w6/host/src/runtime.rs:121-481`, `:586-664`; `v26/w6/host/src/identity.rs:43-194` | byte/cwasm/ABI order, fixed budgets, outcomes, fixture-only identity |
| feature/build measurements | `v26/w6/host/src/feature_evidence.rs:97-174`; `v26/w6/run_checks.py:121-175` | measured evidence versus unmeasured ISA and unassigned identity |
| green boundaries/gaps | `v26/w6/README.md:3-48`, `:89-91`; `v26/w6/handoff/w6-to-w7.json:1`; `docs/reviews/v26-w6-deviation-ledger-2026-12-06.md:7-54` | spike-only result and open missing registry |
| rejection matrices | `docs/reviews/v26-w2-conformance-matrix-2026-12-05.md:21-63`; `docs/reviews/v26-w6-conformance-matrix-2026-12-06.md:30-118` | exact existing negative and control coverage |

## Root Cause / Integration-seam Assessment

There is no single implementation defect to repair. The integration risk comes from conflating three different artifacts:

1. a design/draft logical `execute_step` mechanism with PostgreSQL error and role obligations;
2. W2's real-PG observation wrapper and fixture trust chain under an older ABI;
3. W6's current-ABI standalone zero-import runtime with fixed local budgets and fixture identity.

A fake production adapter would hide those differences by renaming W6's CLI or W2's wrapper. That would create false claims about ABI compatibility, catalog authority, approval/attestation authenticity, transactions/receipts, cancellation, and backend safety. The truthful seam is narrower: add a local observation boundary over W6, prove only local behavior, and keep real-PG P0 and host-import P1 behind explicit owner gates.

The fingerprint problem has the same shape. W2 and W6 hash internally consistent but incompatible spike objects. Neither supplies the C1 canonical inventory or authenticates production binaries. A third local formula would add confusion rather than close `W6-MISS-08`; the next required step is a contract decision about identity ownership and canonicalization.

## Minimum Offline Spike Proposition

This is a proposed future spike, not work performed here and not a production adapter.

1. **Authorize and label the boundary.** Use a new local Rust/JSON request shaped like the seven logical execute-step arguments. Mark output `offline_adapter_spike_only_not_production`. Do not register a SQL function, use the `pgagent_wasm` schema, or claim direct-call authorization.
2. **Bind existing W6 fixtures.** Reuse W6 cwasm-bound identity/component/descriptor/ABI checks and positive/negative artifacts. Treat approval/attestation IDs as opaque fixture coordinates only. Do not add a new production fingerprint formula.
3. **Validate local admission.** Cover malformed digest/ABI/execution ID/attempt, missing/extra budget fields, nonfinite or expired deadlines, invalid fuel, oversized input, and nonempty capabilities. Use an explicitly empty fixture capability set; any handle is non-authoritative test data. Declare whether zero fuel is immediate invalid admission or accepted-then-budget-exhausted; never interpret it as unlimited.
4. **Execute with caller-selected local caps.** Replace fixed spike constants only inside the proposed adapter path, while retaining finite fuel and fresh Store/Instance per attempt. Enforce memory/table/input/output caps, record fuel and limiter observations, and report epoch/deadline enforcement as absent under the current config. Do not claim hard wall-clock behavior.
5. **Preserve outcome planes.** Distinguish admission/load rejection before guest entry from `ok`, raw `guest_err`, trap, local budget exhaustion, and local host error. Do not map raw W6 errors to production enum values without a contract. Test semantic freshness with explicit probes or report it unproven.
6. **Emit observations, not receipts.** Record stage/class, deserialize/guest-entry flags, lifecycle and budget facts, and exact hashes. No `step_receipt` insert or rollback/atomicity claim. If a comparison needs receipt-shaped fields, name them `nonpersistent_observation_projection`, never a production receipt.
7. **Keep non-goals hard.** No PostgreSQL/pgrx, GRANT/RLS, catalog writes, network, WASI/host imports, production epoch/cancellation, independent instance-deallocation claim, performance claim, contract change, or W6 evidence mutation.

The spike's largest truthful deliverable is a local boundary/admission matrix plus execution observations. It is not integrated PostgreSQL acceptance.

## Rejection and Negative Cases

| case class | offline adapter can test | evidence that remains necessary |
|---|---|---|
| request shape | malformed IDs/attempt/ABI, missing/extra/wrong budget fields, expired/nonfinite deadline, oversized input, nonempty capabilities | production SQL signature, direct-call role/audit, real capability token verification |
| artifact/descriptor | fixture digest mismatch, descriptor mismatch, wrong ABI/profile | C1 canonical artifact derivation/closed descriptor schema and actual catalog binding |
| source/cwasm/build | file-backed source/cwasm substitution, malformed cwasm, spike engine/compiler mismatch | authenticated builder/attestation, external-ref policy, production binary/deserializer compatibility |
| closed ABI | nonzero imports, missing/unknown/legacy exports, async and wrong result shapes, non-component bytes | production C1 loader equivalence using the current result ABI, not W2's older ABI |
| budget/lifecycle | fuel exhaustion, memory/table/input/output caps, fresh construction, explicit semantic-freshness probes | end-to-end C4 accounting, epoch/ticker/cancel matrix, backend RSS/compile/instantiation/serialization enforcement |
| accepted calls | raw guest error, trap, exact output, semantic mismatch | production typed-error mapping and eligible diagnostic receipt behavior |
| catalog/transaction | nothing beyond fixture-shaped observations | real DDL constraints, approval selection/state, cache invalidation, caller-transaction visibility, receipt atomicity/rollback |
| PostgreSQL faults | no truthful simulation | `siglongjmp`, panic/SPI/subtransaction cleanup, `QUERY_CANCELED`, statement timeout, FATAL, abort, backend/fork/restart survival |
| P1 imports | reject all nonzero imports | contract upgrade plus per-call capabilities, query confinement, nested lock/budget/error matrices |

Every pre-guest negative must show no guest entry and no real or projected receipt. Accepted guest error/trap is not the same as pre-guest rejection; cancellation/FATAL/outer abort must never be converted to a swallowable typed outcome (`v26/contracts/schema/logical-schemas-v2.md:278-295`).

## W6-MISS-02..09 Dispositions

| id | disposition after this investigation |
|---|---|
| `W6-MISS-02` | **Open — corroborating signal only.** Offline inspection may add artifact-local producers observations, but identical current entries do not prove clang cannot distinguish languages and cannot replace source/catalog provenance (`docs/reviews/v26-w6-deviation-ledger-2026-12-06.md:39`). |
| `W6-MISS-03` | **Open — requires real controlled PostgreSQL/pgrx integration.** Offline fixtures cannot prove DDL enforcement in an executor, catalog/cache visibility, transaction/receipt atomicity, GRANT/RLS, backend identity, or PG errors. W6 did not start PostgreSQL (`docs/reviews/v26-w6-deviation-ledger-2026-12-06.md:33`). |
| `W6-MISS-04` | **Open — P1 authorization and new evidence required.** Offline work may prove zero-import rejection and inventory gates; it cannot approve WASI/imports, callbacks, resource transfer, or import-time cancel/trap behavior (`docs/reviews/v26-w6-deviation-ledger-2026-12-06.md:34`). |
| `W6-MISS-05` | **Open — requires additional real frontends/ecosystems.** W6 covers C17/C++20 positives only and leaves Rust/Swift readiness blocked; matrices alone manufacture no coverage (`docs/reviews/v26-w6-deviation-ledger-2026-12-06.md:32`, `:35`). |
| `W6-MISS-06` | **Open — requires authorized controlled benchmarks.** Fuel calibration is not a performance/latency guarantee; the proposed observation spike must not close this item (`docs/reviews/v26-w6-deviation-ledger-2026-12-06.md:36`). |
| `W6-MISS-07` | **Open — requires new C++ runtime fixtures and outcomes.** Exceptions, RTTI, libc++, threads, and static constructors remain excluded/restricted; offline analysis cannot claim support or safe rejection (`docs/reviews/v26-w6-deviation-ledger-2026-12-06.md:37`). |
| `W6-MISS-08` | **Open — C1 plus production measurements required.** The exact inventory is deferred to C1 and W6 marks canonical status `missing`; another spike-local hash cannot close it (`v26/contracts/schema/logical-schemas-v2.md:44-48`; `v26/w6/host/runtime-manifest.json:70-76`). |
| `W6-MISS-09` | **Open — requires genuinely independent toolchain evidence.** C17 and C++20 share the LLVM/Clang family, and W6 explicitly never hides that as a pass (`docs/reviews/v26-w6-deviation-ledger-2026-12-06.md:28`). |

None is closed, downgraded, or reclassified by this report.

## Independent-review Questions

These remain questions for reviewers/owners; the unavailable Oracle route answered none of them.

1. Is the proposed local observation boundary useful enough to justify a new spike without being mistaken for a production adapter?
2. Should any local `capability_context` handle be omitted entirely rather than represented as fixture data, to avoid normalizing fake authority?
3. Should zero fuel be rejected during admission or enter and deterministically exhaust, and where should C4/C1 freeze that classification?
4. Which PostgreSQL server, extension, wasmtime, Rust, host CPU/OS, and resolved-Config facts belong in `engine_fingerprint`, and which belong in separate backend/build attestation or evidence?
5. What exact artifact/source/descriptor canonicalization and approval-selection rules make the partial safety order a complete production executor order?
6. Does every pre-chain rejection correctly produce no `step_receipt`, and are all in-boundary error/receipt placements consistent with the transaction contract?
7. Which explicit probes are sufficient to prove semantic non-inheritance rather than merely fresh Store construction?
8. Is it acceptable for the offline spike to report deadline shape while epoch is disabled, provided no P0 production claim is made?
9. What is the migration path from W2's older ABI evidence to a real-PG matrix using W6's result-returning ABI without reusing unsupported conclusions?
10. Are C1/C4 contract decisions, real-PG P0 evidence, independent review, and target-platform repetition all explicitly scheduled before any production enablement?
11. Does the P1 gate adequately prevent a generic `invoke` bytes channel from becoming ambient authority?
12. Do reviewers agree that all `W6-MISS-02..09` remain open after the offline spike?

## Explicit Owner Gates

| gate | owner decision/evidence required before proceeding |
|---|---|
| **G0 — offline observation spike only** | Authorize the exact local adapter scope, fixture inventory, output label, negative matrix, and non-claims. No SQL/catalog/production adapter and no contract/evidence edits. |
| **C1 identity and descriptor contract** | Freeze canonical artifact/descriptor binding, engine-fingerprint input inventory, canonical encoding/domain separation/versioning, and ownership among engine/compiler/artifact/build/backend evidence. Include binary/build/provenance and deserialization/platform policy. |
| **C1 trust, roles, and lifecycle** | Freeze approval selection/state/build policy, builder/attestation authenticity, external-reference security, cache invalidation/upgrade behavior, direct-call role/audit, GRANT/RLS, and receipt-writer authority. The design says unresolved direct-call role/audit blocks integration (`v26/designs/pgwasm-1.0-engine-2026-12-03.md:331-334`). |
| **C4 budget/error semantics** | Freeze complete usage accounting, zero-limit classifications, production SQLSTATE/typed-error mapping, serialization/compile/instantiation caps, cancel precedence, and receipt metadata. Epoch remains coarse and production enablement separately gated (`v26/contracts/schema/logical-schemas-v2.md:193-209`). |
| **P0 real-PostgreSQL integration** | Use the current result ABI; prove catalog chain, actual source/cwasm resolution, transaction/receipt behavior, roles, `siglongjmp`/panic/SPI cleanup, cancellation/FATAL/abort, backend/fork/restart lifecycle, ResourceLimiter and epoch supplementary matrices on target platforms. W2 evidence alone is insufficient. |
| **P1 host imports** | Separately approve the ABI/version upgrade and capability/callback threat model; prove per-call authorization, query confinement, meet budgets, RLS/identity/search_path, nested depth/lock ordering, and repeated error/trap/cancel survival. Keep disabled until all required gates pass (`v26/designs/pgwasm-1.0-engine-2026-12-03.md:274-280`). |
| **Release/evidence gate** | Independent source review and fresh authorized executable acceptance must reconcile exact evidence inventories and carry all open gaps. Documentation, route failures, or an offline green spike cannot authorize production or W7. |

## Recommendations

1. **If further offline evidence is wanted, authorize only G0.** Build the observation-only execute-step-shaped seam over W6 and publish its local negative/positive matrix with explicit non-claims. Do not create a fake production SQL/catalog adapter.
2. **Prioritize C1 before any production fingerprint implementation.** Decide the complete identity inventory and ownership split first; then generate one canonical contract, vectors, and versioned migration policy rather than a third spike formula.
3. **Treat trust authority as first-class C1 work.** Approval state/selection, builder and attestation authenticity, external references, roles, and cache/receipt lifecycle are blockers, not operational details to infer from DDL.
4. **Run real-PG P0 as a separate authorized integration.** Port the current result ABI into that matrix and reuse W2 only as methodological precedent for catalog negatives, transaction observations, and evidence shape.
5. **Keep epoch/deadline claims precise.** Current W2/W6 epoch-off configuration is suitable only for their bounded spikes. Production P0 needs the contract's coarse epoch semantics plus mandatory fuel and the required supplementary lifecycle evidence; hard-deadline calls remain rejected or routed only to an independently validated executor.
6. **Keep P1 closed.** Do not add linker imports to “test integration.” A nonzero-import negative is the only currently authorized import-path behavior.
7. **Carry `W6-MISS-02..09` unchanged.** Close each only with its own authorized evidence: real PG, P1, new frontends, benchmarks, C++ cases, C1/production identity, or independent toolchains as applicable.

## Preventive Measures

- **Cite symbols/sections plus current line ranges and re-read before reuse.** The stale config, formula, chain, and matrix citations show why prior exploration summaries are leads rather than evidence.
- **Keep design, spike observation, and production acceptance states machine-distinct.** Require `authorization_boundary` and explicit open-gap propagation in every adapter/evidence schema.
- **Use one versioned C1 identity authority.** Add canonical test vectors for trailing LF, key ordering, domain separation, config-source inclusion, and ownership changes; never silently copy W2/W6 formulas into production.
- **Make admission fail closed by construction.** Emit ordered stage evidence, prove no deserialize/guest/receipt before required checks, and keep compatibility checks separate from approval/authenticity checks.
- **Do not infer semantic freshness from constructors.** Pair lifecycle observations with explicit memory/table/global inheritance and known-reuse controls.
- **Do not turn unavailable analysis into adjudication.** Record Context Builder/Oracle/Devin route outcomes, preserve partial evidence as partial, and require actual reviewer/owner decisions at the named gates.
- **Preserve evidence and concurrent work.** Use fresh run directories for any future spike, never rewrite W6 artifacts/handoff, and audit changes per path so unrelated V25/W3 or other worktree edits remain untouched.
