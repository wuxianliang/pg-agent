---
id: v29-g3-v25-execution-backend-implementation-plan
type: implementation-plan
status: proposed
date: 2026-12-19
gate: G3
scope: v29/exec/**
---

# V29 G3 — V25 execution backend deep implementation plan

## 0. Status, authority, and measured baseline

This is the implementation handoff for G3. It is a **porting plan**, not evidence that G3 has run and not a redesign of V25. Implementation agents must leave every change uncommitted and must not run `git add`, `git commit`, `git push`, stash, reset, or clean. RepoPrompt runs at most one implementation agent at a time.

The brief supplies the following facts; they are acceptance inputs, not numbers to re-derive or “repair” during implementation:

- G1: frozen chain `1,2,3,4,5`, `migration_accept=pass_green`, `vectors_pass=5`, and `execution_sha256=f931811e0826bd0e88f9d73491f8b035244295759ad1df07fdea6b03da1b0978`.
- G2: step `0007_cordis_kernel`, 174 declared step functions plus the declared `debt_resolve` replacement, 22 trigger attachments, and the declared DDL/ACL delta. `g2_accept=pass`; `g2_evidence=pass gates=8 cases=2585`.
- Direct Cordis gate counts: kernel 96, install 188, pin 82, inverse 405, debt 136, events 1162, concurrency 493, operator 23, and role audit 4565. The first eight are the G2 evidence gate set; role audit is the ninth direct regression gate.
- V25 accepted behavior: E1 `46/46` vectors and `76/76` tests, E2 `39/39` vectors and `68/68` tests, E3 `27/27` vectors with all 24 required owner fault points. These behaviors are the semantic source of truth.
- The brief's 116-file implementation surface is `core`, `process`, `owner`, `seam-v24`, `harness`, `gate`, and `tests`. The older root `v25/vectors/v1..v5`, `v25/README.md`, and `v25/run_checks.py` are historical assets, not a mandate to restore M0 byte parity. §12 dispositions cover them as well so no source file is silently admitted.
- `v29/exec/schema_v1.sql` currently installs 18 fail-closed functions: 16 `ExternalObligationService` methods, the distinct `operator_obligation_reconcile` wrapper, and `restore_epoch_record_check`. It is inaccurate to call all 18 V25 service methods; V25 does not define the V29 obligation service.

Normative authorities, in order for their respective surfaces:

1. `docs/designs/v29-multilang-cordis-agent-2026-12-09.md`, especially §8 and §13;
2. `docs/designs/v29-exec-seam-v1.md`, `docs/designs/v29-obligation-api-v1.md`, `docs/designs/v29-authority-matrix.md`, and `docs/designs/v29-retention-restore.md`;
3. `docs/designs/v25-external-execution-core-design-2026-12-06.md` and the accepted V25 source/vectors;
4. the executable G1 fixture contracts in `v29/tests/test_seam.py` and `v29/tests/test_v25_port_conformance.py`;
5. the G2 composer/guarded-manifest pattern in `tools/port_v24_cordis.py` and `tools/compose_schema_v2.py`.

If two contract texts permit different public behavior, the affected stage parks under §10; an implementer does not choose a convenient reading. In particular, G1 already proves that `invalid` is **not** a wire disposition. G3 must not add it merely because an older obligation-API paragraph uses that word.

## 1. Fixed implementation decisions

### 1.1 Port, do not rewrite V25 semantics

The three V25 crates retain package names, module structure, state machines, result variants, strict JSON, digest domains, fault declarations, and test/vector semantics. Relative path dependencies remain `../core` and `../process` inside the vendored tree. The only mechanical changes are declared path/provenance rewrites and the explicitly authorized custody hook.

The port has four input layers and one writer:

| layer | exact input | role |
|---|---|---|
| Source selection | `tools/v25_exec_ports.json` | One row for every V25 source asset: mode, source SHA-256, target, gate; unknown files fail closed |
| Mechanical rewriter | `tools/port_v25_exec.py` | Per-file/per-literal diagnostics; no silent regex rewrite of Rust semantics |
| Reviewed adaptations | `v29/exec/native/adaptations/rewrites.json`, `v29/exec/native/adaptations/core_custody.rs` | The small V29-only delta: custody hook, conformance receipt paths, and module/feature insertion |
| V29 contract | `v29/exec/g3_contract_v1.json` | Closed obligation payload/transition/replay/disposition contracts, FFI operation IDs, and G3 case IDs |
| **Sole composer** | `tools/compose_v25_exec.py` | Emits vendored source, SQL, and both guarded manifests; `--check` byte-compares every output and fails on any undeclared residue |

Generated outputs are read-only: `v29/exec/native/v25-core/**`, `v29/exec/native/v25-process/**`, `v29/exec/native/v25-owner/**`, `v29/exec/conformance/v24_neutral_vectors.json`, `v29/exec/schema_v2.sql`, `v29/exec/guarded_ddl_manifest.json`, `v29/exec/native/guarded_port_manifest.json`, and `docs/plans/v29-g3-port-ledger.json`. Agents never hand-edit them. The native root `v29/exec/native/src/**`, Python adapters, SQL base/adaptation inputs, and tests are hand-written source, not generated output.

The SQL inputs are `v29/exec/schema_v2_base.sql` and `v29/exec/schema_v2_adaptations.sql`. The composer admits exactly the frozen 18 replacements, declared helper objects, declared additive DDL, and preserved owners/search paths/grants. A new function, column, grant, trigger, source file, rewrite, or generated target that is not enumerated fails composition. No allowlist may be widened to make a diagnostic disappear.

### 1.2 Rust toolchain and offline build

Vendoring is source vendoring, not a Python translation and not a daemon. The native root is a Rust `cdylib` plus `rlib`, loaded in-process by `v29/exec/native.py` through `ctypes`. There is no PyO3, libpq, async runtime, serde, new database driver, or new registry dependency.

- Compiler: `rustc 1.96.0`, release commit `ac68faa20c58cbccd01ee7208bf3b6e93a7d7f96`, LLVM 22.1.2.
- Cargo: `cargo 1.96.0`, release commit `30a34c682`.
- Declared crates remain `sha2 =0.10.9` and `libc =0.2.186`; all lockfiles are checked and every Cargo command uses `+1.96.0`, `--locked`, and `--offline` (formatting/clippy use the same toolchain and offline dependency graph as applicable).
- `v29/exec/native/toolchain.lock` records these identities, supported POSIX hosts, the native adapter source-manifest digest, and every Cargo lock digest. `build.rs` checks host and compiler identity without downloading anything.
- Every Cargo target directory is untracked scratch state. No gate runs `rustup`, `cargo fetch`, a package installer, or a network command.

Investigation found Rust 1.96.0 installed locally for `aarch64-apple-darwin`; this is availability evidence, not a test pass. The worktree has no `.venv`, and there are no tracked CI workflow files. Therefore:

- generic CI can run only the Python static/contract gates;
- native and vector gates require a worker with Rust 1.96.0, the locked crate cache, and a POSIX host;
- live gates additionally require the repository's PostgreSQL 18.4 scratch installation;
- a worker missing any of these returns `not_run`/exit 2 and cannot close G3;
- Linux evidence remains `not_run` until run on Linux. macOS evidence is not silently generalized.

Before any stage, the orchestrator materializes the ignored worktree `.venv` from the frozen Python environment. All new Python commands below literally use `.venv/bin/python`. Existing G2 evidence internally retains its frozen `uv run --frozen python` child commands; changing those commands would change G2 and is forbidden.

### 1.3 Permit custody: one declared exception, no permit value at any boundary

V25 currently keeps `DispatchPermit::new` and `mark_consumed` crate-private and gives the type no `Clone`, `Serialize`, or `Deserialize`. G3 preserves that type and adds only the architecture-authorized trusted hook:

- generated `v25-core/Cargo.toml` declares an empty `v29-custody` feature;
- generated `v25-core/src/lib.rs` declares `#[cfg(feature = "v29-custody")] pub mod custody;`;
- `core_custody.rs` supplies exactly `issue_permit` and `consume_permit`, forwarding to the existing crate-private constructor/mutator;
- only the native Rust `PgLedgerPort` enables `v29-custody`. Conformance crates do not enable it;
- `PgLedgerPort::claim` issues a permit **after** the PostgreSQL claim transaction commits. `commit_boundary` consumes it only through the same native object. ACK loss returns no permit and follows V25 reread behavior.

The hook is the single declared exception to V25 constructor privacy; it is not a serializable public execution API. No permit, permit pointer, permit ID, `DispatchPermit` debug string, or consumed-state token crosses SQL, Python, the C ABI, `v29-exec-seam/v1`, a receipt, a journal, or a process frame. There is no public SQL function for `claim` or `commit_boundary`.

`v29/exec/native/v25-core/tests/permit_custody.rs` and `v29/tests/test_g3_v25_core.py` prove source/type closure, compile-fail clone misuse, replay consumption, restart non-construction, absence of custody from default conformance features, and absence of permit fields/symbols from SQL and FFI responses. No new test dependency is introduced for negative compilation; compile-fail doctests and the guarded source/FFI scans are sufficient.

### 1.4 FFI and the single PostgreSQL loader

A second Rust/libpq connection path would violate the single-loader rule. Instead, the native owner uses a small callback backend:

```text
Python ExecutionPort / seam
  -> v29.exec.native.NativeOwnerRuntime (ctypes handle, one thread)
     -> Rust ReferenceOwner + PgLedgerPort + ProcessInvokeExecutor
        -> internal FFI callback with canonical scalar/JSON bytes
           -> v29.exec.ledger.LedgerTransactions
              -> an already-open DB-API connection supplied by v29.migrations
```

`v29/migrations.py` remains the only file importing `psycopg2`. Tests obtain connections through `ScratchCluster.connect`; they never import `psycopg2`. No connection pointer or raw driver object crosses C. Callback requests contain only closed operation IDs and canonical values. Callback responses are copied before native-owned buffers are freed.

The initial FFI probe must prove, before owner work starts:

- `ctypes` -> Rust -> Python callback reentrancy and GIL behavior on the same thread;
- handle thread affinity, a Python-side non-reentrant call lock, panic containment at every `extern "C"` entry, and fail-closed callback exceptions;
- bounded input/output buffers, exact UTF-8/canonical JSON checks, native-buffer free exactly once, and no retained borrowed pointers;
- transaction callbacks return only after COMMIT or ROLLBACK, and external execution begins only while every controlled connection is verified IDLE;
- callback fault injection cannot manufacture a permit or turn an unknown commit into success.

If safe reentrancy or these lifetime rules cannot be proved, the stage parks. The fallback is not a Python owner, daemon IPC, serialized permit, or libpq side channel.

### 1.5 PostgreSQL transaction and ownership mapping

`v29/exec/ledger.py` is the only Python SQL transaction adapter for the V25 ledger. `PgLedgerPort` in Rust owns V25 port semantics; Python does not re-decide fencing, outcome, retry, or recovery. `v29/exec/obligation.py` calls only the public obligation functions and never writes tables directly.

| V25/owner operation | PostgreSQL transaction and cross-layer fact |
|---|---|
| create-before-claim | `obligation_create` independently commits the pre-generated obligation and `external_execution_id` before native `claim` is called |
| claim | One short transaction locks the active owner and obligation, requires `planned`, CAS-advances obligation generation, checks immutable identity/ticket/current fence, inserts `execution_records core_state=CLAIMED`, and commits. Only then does Rust issue the permit |
| commit_boundary | A second short transaction rechecks ticket/fence/expiry/state, inserts the unique boundary, calls `obligation_mark_boundary_committed`, and commits. No external IO occurs in it |
| final revalidate / executing | The final short revalidation transaction checks current authorization and, only when valid, calls `obligation_mark_executing` before returning to Rust for the one external action |
| local evidence | While the guard is held, native code appends/fsyncs V25 observation JSONL and any applicable ToolResultRecord buffer without borrowing a DB connection |
| outcome receipt | After guard exit, one short transaction writes evidence index rows, a pending ToolResultRecord when a valid response exists, the visible original-attempt outcome receipt, `execution_records core_state=RECEIPTED`, and `obligation_mark_evidence_ready` |
| settle | A later short transaction consumes that visible receipt, inserts the settlement receipt, marks any tool result settled, writes residual debt facts, updates `SETTLED`, and calls `obligation_mark_settled`. Cordis projection follows V25 settlement through the G2 command writer, never direct adapter DML |
| ACK loss / recovery | Reread committed record/boundary/receipt on a fresh short transaction. Never replay external IO. Successors call only `reconcile_original`; no permit is reconstructed |

Internal obligation calls use deterministic, execution-bound request keys and canonical envelopes, so their own replay rules remain effective. `v29_exec_owner` has EXECUTE only on the already frozen service grants; obligation state changes still execute inside the `ExternalObligationService` functions. Ledger code may perform only the contract-authorized obligation-generation CAS, not arbitrary obligation-state DML.

`session_user` is the SQL replay principal. The Python seam verifies that its authenticated connection's `session_user` equals the principal passed to `submit_write`; it does not trust a payload-supplied principal or a settable GUC. A new `v29_exec.obligation_request_receipts` table stores exact request/response bytes for principal-scoped service replay. `compensation_attempts` retains its separate admission-budget/replay role. `get` is read-only and writes no request receipt.

### 1.6 Dispositions and obligation methods

The G1 closed set remains `committed|replay|conflict|stale|unknown`. The S0 contract resolves every error into an existing behavior without adding `invalid`:

- malformed canonical bytes, unknown fields/methods, and invalid arguments are zero-write `invalid_args` contract errors, not a newly invented disposition;
- same principal/key/different canonical bytes is `conflict` with zero domain writes;
- CAS generation failure is `stale/stale_generation`; illegal state is `stale/invalid_state` where the frozen seam specifies that mapping;
- missing/revoked/expired approval after admission is the already specified **durable** `ok=false`, `error.code=approval_invalid`, `disposition=committed` result with attempt, budget, and receipt in one transaction;
- an unconfirmed COMMIT result is `unknown`, followed by authoritative reread;
- successful first persistence is `committed`; an exact replay returns the original receipt with `replay` and no second budget/state write.

S0 must write the complete per-method payload keys and the `policy_mismatch`/zero-write refusal mapping into `g3_contract_v1.json`, checked against the frozen G1 parser and every OA/ES vector. If an exact mapping cannot be derived without changing a frozen contract, S0 stops instead of returning an arbitrary disposition.

### 1.7 Process, evidence, and ToolResultRecord reuse

The production executor is the vendored `ProcessInvokeExecutor`, not a Python spawner. `v29/exec/process.py` only translates approved descriptors and admission inputs. Native `process_security.rs` adds the V29 narrowing before construction and again at the execution boundary:

- `args.input` must be an object;
- reservation is exactly `v25:<external_execution_id>:<attempt>`;
- the fully generated outbound frame is decoded and shape-checked again before dispatch;
- interpreter, artifact, and cwd are absolute; canonical components contain no symlink; approved admin roots and non-writability by the service/plugin UID are checked on the real launch path;
- script mode uses the existing verified-bytes private-fd path; executable mode remains unsupported/fail-closed;
- v1 frame fields, caps, one-shot spawn, deadline/reap, cleanup classification, and zero automatic retry are unchanged.

A native instrumented executor retains `ProcessExecutionReport.last_report()` only inside the owner. For `RespondedOk`, ToolResultRecord stores the normalized JSON value; for `RespondedError`, it stores exact response bytes. In both cases the response digest binds the exact frame. No record is synthesized for an unknown/missing response. The local buffer and PG row use domain `v29.exec.tool-result-record.v1\0`, canonical identity, 0700 directories, 0600 `O_EXCL` files, append/fsync before guard exit, and recovery-time digest/attempt verification. Public reports contain statuses/counts/digests, not tool response bodies.

### 1.8 Why G3 acceptance cannot edit the G2 runner

`v29/g2_evidence.py::G2_REQUIRED_ARTIFACT_PATHS` includes `v29/migrations.py`, and the receipt validator rejects a stale runner digest. Adding a `g3` branch to that file would therefore alter fresh G2 evidence even with no behavior change. G3 must not edit that file, `v29/g2_evidence.py`, any G2 gate, the G2 composer inputs, or the G2 generated SQL/manifest.

Consequently G3 registers version 8 in `v29/exec/migrations.py` and exposes the profile-specific command:

```bash
.venv/bin/python -m v29.exec.accept --profile g3
```

`v29/exec/accept.py` is a thin G3 profile orchestrator, **not a second database loader or evidence writer**. It calls the existing `v29.migrations` `ScratchCluster`, `_apply_registered_steps`, catalog checks, cleanup proof, and `_write_private_json`; it contains no driver import, SQL loader, JSON writer, or duplicated G1/G2 receipt logic. Default G1 and G2 entrypoints and their artifact-bound files remain byte-identical. `test_g3_accept.py` asserts this reuse statically and live. If a reviewer interprets the historical “sole public apply entry” wording as forbidding a profile-specific module command, this is a parking contract conflict; the plan does not resolve it by editing G2 evidence.

Version 8 is `0008_exec_v25_backend`, depends on `(7,)`, and leaves version 6 reserved and unmarked. The G3 applied chain is `1,2,3,4,5,7,8`. G1 still loads `1..5`; G2 still loads `1..5,7`.

## 2. Required investigations and their dispositions

These are bounded entry investigations, not new evidence milestones. A missing answer parks the named dependent stage.

| ID | question and current finding | required proof / dependent stage |
|---|---|---|
| **I-G3-01** | **Toolchain:** local Rust/Cargo 1.96.0 is installed for arm64 macOS; no CI workflows or worktree `.venv` exist. | S0 validates compiler/commit/host and frozen `.venv`; S1 proves the root crate builds offline. Each vendored stage proves its crate cache with `--locked --offline`. No download fallback |
| **I-G3-02** | **Permit shape:** `DispatchPermit` is non-Clone/non-serde; constructor and consumption mutator are `pub(crate)`, but the value itself crosses Rust crate boundaries (returned by value, stored, borrowed). | S2 ships a feature-gated **read-only observational** hook (`with_custody`, `is_consumed`) — amended 2026-12-20 after review: it observes a permit, it does not mint or consume one. S6 accordingly does **not** issue or consume permits and does not establish a PostgreSQL-backed `LedgerPort` (D-G3-01). Hard stop unchanged: serialization, SQL storage, a third hook, or a public Python permit |
| **I-G3-03** | **FFI feasibility:** V25 has no existing C FFI; V29 requires Rust + Python FFI and single-loader PostgreSQL. | S1 probe proves reentrancy, thread affinity, panic/error containment, buffer ownership, and callback transaction boundaries before S6 |
| **I-G3-04** | **18-stub mapping:** 16 methods map to V29's service, one to operator reconcile, one to restore-check writing; none is a V25 core service method. | S0 emits exact per-method payload/CAS/replay/disposition schemas and §3's mapping. S5 refuses any signature/ACL drift |
| **I-G3-05** | **Replay principal/disposition:** the public envelope has no principal and G1 has no `invalid` disposition. | S0 proves `session_user` binding and closes the zero-write/durable-failure mapping against G1 and OA/ES vectors. Unresolved contradiction parks S5 |
| **I-G3-06** | **G2 digest freeze:** the G2 receipt binds `v29/migrations.py` and all G2 generation/gate inputs. | S0 records the forbidden-edit set; S8 and the regression runner compare fresh G2 artifact hashes and counts. G3 uses the thin `v29.exec.accept` profile orchestrator |
| **I-G3-07** | **Conformance paths:** V25 runners have repository-relative receipt command strings; the E2 vector builder has a fixed output path. | S2–S4 permit only declared receipt-path rewrites. The vector builder runs in a fresh temporary cwd and its bytes are compared to the vendored vector; no V25 or checked-in V29 vector is overwritten |
| **I-G3-08** | **PostgreSQL/IDLE:** only `v29/migrations.py` may import the driver; external IO must not share a DB transaction. | S5 proves all transaction helpers use supplied connections and rollback on faults; S6/S7 trace IDLE before spawn and after local fsync, including connection loss and concurrent-borrower negatives |
| **I-G3-09** | **Trusted process roots:** V25 proves verified bytes but V29 adds admin-owned runtime/cwd root admission. | S7 probes canonicalization, UID/mode inspection, symlink and replacement races on the actual POSIX host. Unsupported proof closes script mode; executable mode never falls back |
| **I-G3-10** | **Legacy V25 scope:** the M0 harness/vectors are not the accepted E1–E3 implementation line. | S2's port ledger covers every file. No agent invokes `v25/run_checks.py`, restores byte parity, or treats retired assets as a G3 dependency |

## 3. Frozen-stub to implementation/vector mapping

All replacements keep `request_canonical bytea -> bytea`, `SECURITY DEFINER`, exact `search_path`, owner, and existing GRANT/REVOKE shape. The public methods call a closed internal dispatcher; the operator and restore functions remain distinct. `test_g3_sql_role_audit.py` proves no direct table bypass and no PUBLIC execution.

| existing function | semantic home | principal proof / required vectors |
|---|---|---|
| `obligation_create` | V29 service `create`; pre-generated external identity and independent attribution commit | `OA-CLAIM-CAS-001`, `ES-REPLAY-001`, `ES-CONFLICT-001`; create must precede native claim |
| `obligation_mark_boundary_committed` | V29 service `mark_boundary_committed`; called by boundary transaction | `ES-BOUNDARY-001`, real boundary visibility and duplicate-boundary negatives |
| `obligation_mark_executing` | V29 service `mark_executing`; final valid revalidation immediately before executor | real launch sequence, no executing mark after rejected revalidation, zero DB work during child execution |
| `obligation_mark_evidence_ready` | V29 service `mark_evidence_ready`; outcome-receipt transaction | `ES-OUTCOME-001`, durable local evidence precedes it |
| `obligation_mark_settled` | V29 service `mark_settled`; settlement transaction | `ES-OUTCOME-001`, `ES-UNKNOWN-001`, settle replay and ACK-loss reread |
| `obligation_mark_visibility_unknown` | V29 service `mark_visibility_unknown` | `OA-VISIBILITY-001`, `OA-RESTORE-001`; no dispatch/compensation guess |
| `obligation_mark_unknown` | V29 service `mark_unknown`; uncertain outcome/debt, never success | `ES-UNKNOWN-001`, no automatic second external IO |
| `obligation_start_compensation` | V29 service `start_compensation`; admission, approval, 3-attempt/5-minute budget | `OA-ADMIT-001`, `OA-ADMIT-REPLAY-001`, automatic-approval refusal and cross-principal negatives |
| `obligation_mark_compensated` | V29 service `mark_compensated`; independent compensation identity | compensation success resolves only the compensation path; original execution identity is unchanged |
| `obligation_mark_compensation_failed` | V29 service `mark_compensation_failed`; failed/unknown compensation keeps debt | original outcome/boundary/debt facts are not rewritten; no implicit retry |
| `obligation_mark_compensation_not_sent` | V29 service `mark_compensation_not_sent` | `OA-COMP-NOTSENT-001`; original effect/boundary/debt remain, budget rules remain |
| `obligation_mark_not_sent` | V29 service `mark_not_sent`; original-action not-sent only | `OA-CLAIM-CAS-001`, `OA-CLAIMED-NO-BOUNDARY-001`; shared first-claim CAS, never compensation |
| `obligation_resolve` | V29 service `resolve`; legal terminal annotation/resolution only | closed transition matrix, immutable terminal receipt, no resolution of open unknown debt without evidence |
| `obligation_classify_visibility` | V29 service `classify_visibility`; authoritative same-epoch reread | `OA-VISIBILITY-001`, `OA-RESTORE-001`; absence after restore is never not-sent proof |
| `obligation_reconcile_orphan` | V29 service `reconcile_orphan`; no new external attempt | orphan before claim, claimed without boundary, visible boundary, and unreadable-ledger rows from the obligation contract |
| `obligation_get` | V29 service `get`; read-only obligation/policy/attempt/debt view | role-scoped read, no receipt write, no secret/raw response projection |
| `operator_obligation_reconcile` | **Operator wrapper**, not the service `reconcile_orphan`; accepts planned/visibility-unknown plus operator evidence ref | `OA-RESTORE-001`, `OA-CANCEL-001`, authoritative reread and persisted cancel-intent interaction |
| `restore_epoch_record_check` | **Internal restore writer**, not a service method; owner-only checklist row write | `OA-RESTORE-001`, all six check names, dispatch stays closed until required checks pass |

## 4. V25 vector and test requalification matrix

The ported binaries, not the original V25 binaries, execute these vectors. Conformance manifests still pin the original V25 design bytes; only declared receipt command paths change. Runtime artifacts go to fresh private `v29/.scratch/g3/<run_id>/...` paths and are never overwritten or presented as source artifacts.

| new gate | exact command | exact vector input and required result |
|---|---|---|
| `test_g3_v25_core.py` | `.venv/bin/python v29/tests/test_g3_v25_core.py` | `v29/exec/native/v25-core/vectors/e1_vectors.json`: 46/46; E1 coverage complete; `cargo +1.96.0 test --manifest-path v29/exec/native/v25-core/Cargo.toml --locked --offline`: 76/76; custody negatives included separately, not hidden in the 46 |
| `test_g3_v25_process.py` | `.venv/bin/python v29/tests/test_g3_v25_process.py` | `v29/exec/native/v25-process/vectors/e2_vectors.json`: 39/39; tests 68/68; 14/14 runtime + 5/5 validator points, all 50 declarations consumed. The builder regenerates bytes in an isolated cwd and compares exact equality |
| `test_g3_v25_owner.py` | `.venv/bin/python v29/tests/test_g3_v25_owner.py` | `v29/exec/native/v25-owner/vectors/e3_vectors.json`: 27/27; E3 coverage complete and 24/24 required owner fault points; all vendored owner unit/integration tests pass |
| `test_g3_seam.py` | `.venv/bin/python v29/tests/test_g3_seam.py` | `v29/exec/conformance/v24_neutral_vectors.json`: all ten E4A inputs requalified with V29 expectations. Unsupported V24 operations remain unsupported; no V24 physical adapter or byte-parity claim |
| `test_g3_obligation.py` | `.venv/bin/python v29/tests/test_g3_obligation.py` | Every `OA-*` row in `docs/designs/v29-g0/vectors/oa.json` becomes executable, plus closed generated legal/illegal transitions and replay/conflict matrices |
| `test_g3_seam.py`, `test_g3_end_to_end.py` | `.venv/bin/python v29/tests/test_g3_seam.py && .venv/bin/python v29/tests/test_g3_end_to_end.py` | Every later-G3 `ES-*` row in `docs/designs/v29-g0/vectors/es.json`: claim CAS, boundary, outcome, unknown, retry rejection, version closure; G1 executable rows are re-run unchanged |
| `test_g3_process_wire.py`, `test_g3_process_security.py` | `.venv/bin/python v29/tests/test_g3_process_wire.py && .venv/bin/python v29/tests/test_g3_process_security.py` | E2 frame/cap cases re-run through the real native owner->process path; V29 reservation/input-object/trusted-root/executable negatives added without weakening E2 expectations |

A green fake-only E1/E2/E3 port gate proves preservation of reference semantics, not PostgreSQL or production proof. The S5–S8 live gates supply that separate proof.

## 5. Stage table

Each stage acceptance command runs the new stage gates through that stage **and the complete §8.2 regression block**. `--through` is an explicit progress selector, never a final-pass claim; omission runs every stage. Exit 2 is `not_run`, not green. The S0-created `tools/check_g3_regression.py` contains the frozen command/case manifest, uses `.venv/bin/python` for new commands, executes serially with finite timeouts and no retries, and never imports a DB driver.

| stage | goal | exact files the owner may create/modify | literal acceptance command | dependencies | owner |
|---|---|---|---|---|---|
| **G3-S0** | Close I-G3-01/04/05/06/10; freeze payload/replay/disposition/FFI/case contracts and the regression manifest. No production behavior | `v29/exec/g3_contract_v1.json`; `v29/tests/test_g3_contract.py`; `tools/check_g3_regression.py`; this design file only | `.venv/bin/python tools/check_g3_regression.py --through G3-S0` | G1/G2 measured baseline; all S0 investigations answered | **G3-C** contract/coordinator agent |
| **G3-S1** | Pin native toolchain and prove minimal in-process callback/lifetime/IDLE probe before it becomes load-bearing | `v29/exec/native/Cargo.toml`; `Cargo.lock`; `build.rs`; `rust-toolchain.toml`; `toolchain.lock`; `v29/exec/native/src/lib.rs`; `src/ffi.rs`; `v29/exec/native.py`; `v29/tests/test_g3_native_probe.py`; `v29/tests/test_g3_toolchain.py` | `.venv/bin/python tools/check_g3_regression.py --through G3-S1` | S0 green; Rust 1.96 and POSIX probe host | **G3-N** native/FFI agent |
| **G3-S2** | Build the fail-closed port/composer, vendor core and E1 assets, add only the custody hook, run E1 and all core tests | `tools/v25_exec_ports.json`; `tools/port_v25_exec.py`; `tools/compose_v25_exec.py`; `v29/exec/native/adaptations/rewrites.json`; `core_custody.rs`; generated `v29/exec/native/v25-core/**`; generated `native/guarded_port_manifest.json`; generated `docs/plans/v29-g3-port-ledger.json`; `v29/tests/test_g3_port_manifest.py`; `test_g3_v25_core.py` | `.venv/bin/python tools/check_g3_regression.py --through G3-S2` | S1 green; per-file source hashes; permit shape closed | **G3-P** port/composer agent |
| **G3-S3** | Vendor process profile, fixture, E2 vectors/runner/builder; re-run all E2 behavior without overwriting vectors | Generated `v29/exec/native/v25-process/**`; P-owned adaptation/selection/composer inputs and manifest/ledger; `v29/tests/test_g3_v25_process.py` | `.venv/bin/python tools/check_g3_regression.py --through G3-S3` | S2 green; I-G3-07 path probe | **G3-P** |
| **G3-S4** | Vendor owner orchestration/recovery/failover/faults and E3 vectors/tests; vendor E4A fixture for later seam requalification | Generated `v29/exec/native/v25-owner/**`; generated `v29/exec/conformance/v24_neutral_vectors.json`; P-owned adaptation/selection/composer inputs and manifest/ledger; `v29/tests/test_g3_v25_owner.py` | `.venv/bin/python tools/check_g3_regression.py --through G3-S4` | S3 green | **G3-P** |
| **G3-S5** | Add version-8 composed SQL, real obligation service and PostgreSQL transaction backend, registry/ACL/replay/approval/restore gates. No main-G2-runner edit | `v29/exec/migrations.py`; `schema_v2_base.sql`; `schema_v2_adaptations.sql`; generated `schema_v2.sql`; generated `guarded_ddl_manifest.json`; `v29/exec/ledger.py`; `obligation.py`; `v29/tests/test_g3_registry.py`; `test_g3_sql_role_audit.py`; `test_g3_obligation.py`; `test_g3_pg_ledger.py` | `.venv/bin/python tools/check_g3_regression.py --through G3-S5` | S4 green; S0 method/disposition contract; composer handoff; PG 18.4 | **G3-L** SQL/ledger agent |
| **G3-S6** | Connect native `PgLedgerPort`/OwnerLedgerPort to the callback backend and real ReferenceOwner; prove create-before-claim, permit custody, ACK loss, unknown, reconcile on scratch PG | N-owned `native/Cargo.toml`, `Cargo.lock`, `build.rs`, `src/lib.rs`, `src/ffi.rs`; create `src/pg_ledger.rs`, `src/pg_clock.rs`, `src/idle_guard.rs`, `src/owner_runtime.rs`, `v29/exec/owner.py`; `v29/tests/test_g3_native_owner.py`; native `tests/pg_owner.rs`, `tests/permit_ffi.rs` | `.venv/bin/python tools/check_g3_regression.py --through G3-S6` | S1 FFI + S5 PostgreSQL backend green; no FakeLedger | **G3-N** |
| **G3-S7** | Add production process admission/trusted roots, instrumented executor, append-only evidence and ToolResultRecord buffer/promotion/recovery; run real launch/fault matrix | N-owned native root build files as needed; create `src/process_security.rs`, `src/process_executor.rs`, `src/evidence_store.rs`, `src/tool_result.rs`; `v29/exec/process.py`, `evidence.py`, `tool_result.py`; `v29/tests/test_g3_process_wire.py`, `test_g3_process_security.py`, `test_g3_evidence.py`, `test_g3_tool_result.py`; native `tests/process_security.rs`, `tests/tool_result.rs` | `.venv/bin/python tools/check_g3_regression.py --through G3-S7` | S6 green; I-G3-08/09; offline process fixture | **G3-N** |
| **G3-S8** | Make `v29-exec-seam/v1` a real translator, add thin G3 acceptance/evidence, full end-to-end and final public docs | `v29/exec/seam.py`; create `v29/exec/accept.py`; `v29/g3_evidence.py`; `v29/tests/test_g3_seam.py`; `test_g3_end_to_end.py`; `test_g3_evidence.py`; `test_g3_accept.py`; `docs/reviews/v29-g3-conformance-matrix.md`; `docs/reviews/v29-g3-deviation-ledger.md`; `v29/README.md` | `.venv/bin/python tools/check_g3_regression.py` | S7 green; every prior handoff complete | **G3-S** seam/acceptance/docs agent |

No stage edits `v25/**`, `v29/migrations.py`, `v29/g2_evidence.py`, `v29/cordis/**`, `tools/compose_schema_v2.py`, `tools/port_v24_cordis.py`, `tools/cordis_v2_ports.txt`, existing G1/G2 tests, or any G0 frozen artifact. If a stage needs such an edit, it stops and returns a design issue.

## 6. Agent assignment and serialization

- **G3-C** owns only the S0 contract and regression manifest. It does not implement runtime behavior.
- **G3-N** owns the native root, Python native/owner/process/evidence/tool-result adapters, and native/FFI tests. G3-P never edits those paths.
- **G3-P** owns the selection, rewriter, composer, reviewed native adaptations, generated V25 trees, port ledger, and V25 port gates. Its composer is the only writer of generated outputs, including SQL outputs owned by G3-L. G3-L may invoke `--write` but may not edit the generator or generated bytes.
- **G3-L** owns SQL source inputs/generated SQL, exec registration, Python ledger/obligation adapters, and their tests. It never edits the main G2 runner or native Rust.
- **G3-S** owns the production seam, thin G3 profile acceptance/evidence, integration tests, and G3 public docs. It does not alter prior stages; defects are returned through the coordinator to the owning agent.

Everything serializes on the one-agent ceiling, the generated composer, PostgreSQL scratch clusters, `/tmp/v29s-*` sockets, and the final acceptance/evidence write. Gates run serially in one shell with captured public-safe output. There is no background Cargo test, parallel scratch cluster, gate fan-out, or concurrent evidence writer.

A cross-boundary defect follows `discoverer -> coordinator -> owning agent -> full stage rerun`; the discoverer never patches outside ownership. All agents leave changes uncommitted.

## 7. Handoff contract

Every handoff contains: exact files changed; the literal stage command and exit; each new gate's actual status/count lines; the §8.2 G1/G2 regression result including the full G1 SHA; composer `--check` result once the composer is introduced in S2; open investigation/deviation IDs; and an explicit “no git mutation” statement. Placeholders, skipped live halves, unexecuted commands, and pasted private evidence are incomplete handoffs.

| handoff | additional required artifacts and entry condition for the next stage |
|---|---|
| **S0 -> N** | Contract digest; all 18 method schemas and disposition mappings; forbidden-edit set; frozen stage/gate/case-ID manifest. No unresolved payload/principal/disposition ambiguity |
| **S1 -> P** | Toolchain lock digest and actual compiler/host; minimal library hash; callback reentrancy, panic, stale-handle, buffer-free, wrong-thread, and IDLE negative results. Cargo target remains untracked |
| **S2 -> P(S3)** | Source/target manifest digest; E1 `46/46`, core `76/76`, coverage complete; custody negative matrix; composer `--check` clean. No V25 source or old receipt changed |
| **S3 -> P(S4)** | E2 `39/39`, tests `68/68`, 14/14 runtime + 5/5 validator coverage, 50/50 declarations; regenerated vector bytes exactly equal; private artifact paths and digests |
| **S4 -> L** | E3 `27/27`, 24/24 owner points, coverage complete, all owner tests; ten E4A inputs vendored exactly; complete per-file port ledger and composer handoff for 18 SQL replacements |
| **S5 -> N** | `0008_exec_v25_backend` applied/replayed on `1..5,7,8`; version 6 unmarked; all 18 former stubs callable under preserved ACLs; OA matrix, approval timing/revocation, replay/conflict, direct-write denial, and PG transaction/ACK-loss outputs. No G2-bound source changed |
| **S6 -> N(S7)** | Real-PG ReferenceOwner reports for claim/boundary/receipt/settle/reconcile; no-FakeLedger static/runtime proof; permit non-crossing proof; ACK-loss and successor zero-second-external-IO proof; IDLE trace |
| **S7 -> S** | Real process launch and verified-bytes evidence; trusted-root and executable-mode negatives; E2 frames through owner; local append/fsync and ToolResultRecord pending->settled/promotion/corruption outcomes; retry count zero and cleanup proof |
| **S8 -> coordinator** | `g3_accept=pass applied=1,2,3,4,5,7,8 reserved_hole=6 cleanup=pass`; `g3_evidence=pass` with actual gate/case counts and public digests; private receipt/coverage run ID/modes only; final matrix/ledger and README; complete regression output with G1 SHA and G2 `8/2585` plus role audit `4565` |

## 8. Verification gates

### 8.1 Per-stage static/generated gates

At every stage:

```bash
.venv/bin/python v29/tests/test_g3_contract.py
.venv/bin/python tools/compose_v25_exec.py --check          # once introduced
.venv/bin/python tools/check_g3_regression.py --through <current-stage>
```

The regression runner also executes `python3 docs/designs/v29-g0/validate_g0_artifacts.py`, `tools/compose_schema_v2.py --check` through the existing frozen interpreter command, import/doctor checks, and verifies that no generated file differs after the gates. Missing PostgreSQL/Rust/cache is not a static pass.

### 8.2 Frozen G1/G2 regression block

The S0 runner hard-codes and executes these existing public gates serially; it does not replace their runners:

```bash
python3 docs/designs/v29-g0/validate_g0_artifacts.py
.venv/bin/python -m v29.cli doctor
.venv/bin/python v29/tests/test_contracts.py
.venv/bin/python v29/tests/test_seam.py
.venv/bin/python v29/tests/test_session.py
.venv/bin/python v29/tests/test_session.py --profile g1-r
.venv/bin/python v29/tests/test_v25_port_conformance.py
.venv/bin/python v29/tests/test_g1_vector_runner.py
.venv/bin/python v29/tests/test_evidence_store.py
.venv/bin/python v29/tests/test_artifact_paths.py
.venv/bin/python v29/tests/test_g2_registry.py
.venv/bin/python v29/tests/test_g2_evidence.py
.venv/bin/python v29/tests/test_g2_accept.py
.venv/bin/python v29/tests/test_cordis_advance.py
.venv/bin/python v29/tests/test_cordis_b5_kernel.py
.venv/bin/python v29/tests/test_cordis_install.py
.venv/bin/python v29/tests/test_cordis_pin.py
.venv/bin/python v29/tests/test_cordis_inverse.py
.venv/bin/python v29/tests/test_cordis_events.py
.venv/bin/python v29/tests/test_cordis_debt.py
.venv/bin/python v29/tests/test_cordis_concurrency.py
.venv/bin/python v29/tests/test_cordis_operator.py
.venv/bin/python v29/tests/test_cordis_role_audit.py
.venv/bin/python -m v29.migrations accept
.venv/bin/python -m v29.migrations accept --profile g1-r
.venv/bin/python -m v29.migrations accept --profile g2
```

It requires a successful exit from `test_g1_vector_runner.py` and both substrings in that command's own output:

```text
vectors_pass=5
execution_sha256=f931811e0826bd0e88f9d73491f8b035244295759ad1df07fdea6b03da1b0978
```

It requires G2 `g2_accept=pass`, `g2_evidence=pass`, `gates=8`, `cases=2585`, exact applied versions, and all nine direct gate counts. Exit 0 alone is insufficient; `[not_run]`, a missing terminal pass, a count mismatch, or exit 2 blocks the stage. The runner also verifies the G2-bound source set byte-for-byte against the S0 snapshot, so a G3 edit cannot silently re-baseline G2 evidence.

### 8.3 Native/reference gates

```bash
cargo +1.96.0 test --manifest-path v29/exec/native/v25-core/Cargo.toml --locked --offline
cargo +1.96.0 test --manifest-path v29/exec/native/v25-process/Cargo.toml --locked --offline
cargo +1.96.0 test --manifest-path v29/exec/native/v25-owner/Cargo.toml --locked --offline
cargo +1.96.0 test --manifest-path v29/exec/native/Cargo.toml --locked --offline
cargo +1.96.0 fmt --manifest-path v29/exec/native/Cargo.toml -- --check
cargo +1.96.0 clippy --manifest-path v29/exec/native/Cargo.toml --workspace --all-targets --locked --offline -- -D warnings
.venv/bin/python v29/tests/test_g3_v25_core.py
.venv/bin/python v29/tests/test_g3_v25_process.py
.venv/bin/python v29/tests/test_g3_v25_owner.py
```

The wrappers run the vendored conformance binaries with explicit fresh manifest/vector/receipt/coverage/fault-report paths and validate vector-file and result digests. No reference conformance artifact is overwritten.

### 8.4 PostgreSQL and production gates

```bash
.venv/bin/python v29/tests/test_g3_registry.py
.venv/bin/python v29/tests/test_g3_sql_role_audit.py
.venv/bin/python v29/tests/test_g3_obligation.py
.venv/bin/python v29/tests/test_g3_pg_ledger.py
.venv/bin/python v29/tests/test_g3_native_owner.py
.venv/bin/python v29/tests/test_g3_process_wire.py
.venv/bin/python v29/tests/test_g3_process_security.py
.venv/bin/python v29/tests/test_g3_evidence.py
.venv/bin/python v29/tests/test_g3_tool_result.py
.venv/bin/python v29/tests/test_g3_seam.py
.venv/bin/python v29/tests/test_g3_end_to_end.py
```

Required behavioral partitions, all fail-closed:

1. create-before-claim and claim/`resolved_not_sent` one-winner CAS;
2. claim -> boundary -> revalidate/executing -> exactly one process invocation -> local evidence -> visible receipt -> settle -> Cordis projection;
3. claim, boundary, receipt, and settle after-COMMIT-before-ACK loss, with reread and no second external IO;
4. pre-boundary known-not-sent versus visible-boundary uncertain; successor reconcile only;
5. unknown/send_uncertain, malformed frame, timeout/signal, cleanup debt, and evidence failure produce zero automatic retry;
6. approval automatic rejection, admission replay, revoke-first/boundary-first, locked-check expiry, COMMIT-before-expiry allowance, and post-COMMIT/pre-action expiry refusal;
7. restore epoch, missing rows, owner-generation discontinuity, evidence/CAS high-water mismatch, and cancel-intent survival;
8. role/direct-write/search_path/PUBLIC-EXECUTE denial and no SQL claim/boundary entrypoint;
9. verified-bytes execution, symlink/replacement/trusted-root rejection, executable-mode refusal, exact reservation and outbound-frame revalidation;
10. ToolResultRecord local fsync, pending PG row, settlement, crash promotion, digest mismatch/corruption, and no response synthesis;
11. every controlled connection IDLE at external IO and every scratch `/tmp/v29s-*` socket/cluster cleaned without evidence overwrite.

### 8.5 G3 acceptance and evidence

`v29/g3_evidence.py` uses new G3 schema/domain IDs and derives required case IDs from the S0 contract plus the actual V25/OA/ES vector files, not from a test's self-declared total. The receipt binds:

- applied `1,2,3,4,5,7,8`, reserved hole 6, replay idempotence, PostgreSQL 18.4, and full cleanup proof;
- the 18 preserved replacement signatures/ACLs and the complete live function/object inventory;
- all G3 source/generation/toolchain/lockfile/test digests and the S0 G1/G2 forbidden-edit snapshot;
- native adapter manifest and Cargo locks, no-FakeLedger production scan, no-permit SQL/FFI scan, and the G1 execution SHA;
- the ordered G3 gate set with literal `.venv/bin/python`/Cargo commands, exact required case-ID digests, exit codes, and source digests;
- provider/network IO zero, retry count zero, and per-dispatch process external-IO counts without conflating local scratch sockets with provider traffic.

Coverage retains `partial` and `not_run` rows honestly; a green migration receipt is not a claim that unsupported platforms or later G4+ behavior passed. `v29/exec/accept.py` validates in memory, writes a new private coverage/receipt pair only through `_write_private_json`, re-reads/revalidates, prints only public statuses/counts/hashes, and never overwrites evidence. Failure or `not_run` writes no green pair.

Final success lines:

```text
g3_accept=pass applied=1,2,3,4,5,7,8 reserved_hole=6 cleanup=pass ...
g3_evidence=pass run_id=<uuid> gates=<actual> cases=<actual> receipt_digest=<64hex> coverage_digest=<64hex> matrix_row_set_digest=<64hex>
```

## 9. CI and platform partition

| lane | commands that may run | cannot claim |
|---|---|---|
| Python static | contract, source manifest, composer `--check`, parser/fixture tests that do not load native code | native build, real process, PostgreSQL, G3 closure |
| Rust offline POSIX | toolchain probe, Cargo test/fmt/clippy, E1/E2/E3 reference vectors, FFI probe | PostgreSQL-backed behavior without the live lane; another OS architecture |
| PostgreSQL 18.4 + Rust + POSIX | all S5–S8 live gates, real offline child fixture, scratch cleanup, final `g3_accept` | real provider/network, production sandbox, multi-owner/multi-host, Windows |

The repository currently has no CI workflow to inherit. Adding a green-looking Python-only workflow is not a substitute for provisioning the native/live lanes. A missing lane remains a visible `not_run` coverage row and blocks final G3 done.

## 10. Parking rule

Park immediately on a red gate, an actual vector/count/digest mismatch, an unresolved contract ambiguity, an unsafe FFI/lifetime result, a second equivalent `not_proven`, or any missing required toolchain/PostgreSQL lane.

- Record the exact command, safe error type, owned file, investigation ID, and objectively testable resume condition in the handoff and, when implementation has started, the G3 deviation ledger.
- Keep changes uncommitted. Revert only the agent's own incomplete owned edits with targeted edits; never use destructive git operations that could remove another agent's work.
- Do not rerun the same harness hoping for a new result, open another evidence session, or create candidate JSON as a substitute for code.
- Missing Rust/cache/PostgreSQL is exit 2/`not_run`, not a pass and not permission to skip the live half.
- After two equivalent failures, stop and escalate the design question. Do not switch to a daemon, Python owner, file ledger, public permit, libpq loader, or relaxed process mode as a workaround.

## 11. Do-not-weaken rule

No agent may:

- lower E1/E2/E3 counts, drop fault points/declarations, change vector expected values, rename `not_run` to pass, or treat fake/reference evidence as PostgreSQL proof;
- edit V25 originals or historical receipts, restore M0 byte parity, or port a retired asset without a new explicit design amendment;
- clone, serialize, persist, log, return, or reconstruct a permit; add a custody hook beyond the declared two functions; expose SQL `claim`/`commit_boundary`; or let `FakeLedger` into any production constructor/path;
- combine claim and boundary, perform external IO in a DB transaction, auto-retry unknown, redispatch a successor's original attempt, settle without a visible outcome receipt, or synthesize missing evidence/response bytes;
- widen the v1 process frame, accept non-object V29 input, assume backend deduplication from a ledger key/reservation, relax verified-bytes/trusted-root checks, or silently enable executable mode;
- add an undeclared dependency, function, column, GRANT, rewrite, target, generated file, loader, writer, or allowlist exemption; hand-edit generated output; or import `psycopg2` outside `v29/migrations.py`;
- edit the G1/G2 forbidden set, change G1 profile bytes/version expectations, update the G1 execution SHA, reduce G2's eight evidence gates/2585 cases or the ninth role-audit gate, or re-baseline G2 artifact digests;
- overwrite existing evidence, leak DSN/socket/tool/provider content, use pytest, run stages concurrently, or commit/push agent output.

If a criterion is wrong, the agent writes the before/after wording and returns it for a separate design amendment. It never settles the issue by editing a test, vector, count, or validator.

## 12. Per-asset V25 reuse ledger

Mode meanings: **vendor** = mechanically copied/re-written into the exact target and requalified; **reimplement** = V29-specific implementation from the same semantics, not a physical source copy; **consult** = read-only design/negative evidence, with only the named target consuming it; **retire** = excluded from G3 and asserted absent, with no runtime target. “Ledger only” targets refer to `docs/plans/v29-g3-port-ledger.json`; they do not admit source into production.

### 12.1 V25 core

| source asset | mode | exact target | proving gate |
|---|---|---|---|
| `v25/core/.gitignore` | vendor | `v29/exec/native/v25-core/.gitignore` | `test_g3_v25_core.py` |
| `v25/core/Cargo.lock` | vendor | `v29/exec/native/v25-core/Cargo.lock` | `test_g3_v25_core.py` |
| `v25/core/Cargo.toml` | vendor | `v29/exec/native/v25-core/Cargo.toml` | `test_g3_v25_core.py` |
| `v25/core/README.md` | consult | `docs/plans/v29-g3-port-ledger.json` (ledger only) | `test_g3_port_manifest.py` |
| `v25/core/conformance/e1_coverage.json` | consult | `v29/.scratch/g3/<run_id>/e1/` (fresh output; old bytes not vendored) | `test_g3_v25_core.py` |
| `v25/core/conformance/e1_manifest.json` | consult | `v29/.scratch/g3/<run_id>/e1/` (fresh output; old bytes not vendored) | `test_g3_v25_core.py` |
| `v25/core/conformance/e1_receipt.json` | consult | `v29/.scratch/g3/<run_id>/e1/` (fresh output; old bytes not vendored) | `test_g3_v25_core.py` |
| `v25/core/schema/conformance-coverage-v1.schema.json` | vendor | `v29/exec/native/v25-core/schema/conformance-coverage-v1.schema.json` | `test_g3_v25_core.py` |
| `v25/core/schema/conformance-manifest-v1.schema.json` | vendor | `v29/exec/native/v25-core/schema/conformance-manifest-v1.schema.json` | `test_g3_v25_core.py` |
| `v25/core/schema/conformance-receipt-v1.schema.json` | vendor | `v29/exec/native/v25-core/schema/conformance-receipt-v1.schema.json` | `test_g3_v25_core.py` |
| `v25/core/src/bin/v25_core_conformance.rs` | vendor | `v29/exec/native/v25-core/src/bin/v25_core_conformance.rs` (conformance/test only) | `test_g3_v25_core.py` |
| `v25/core/src/conformance.rs` | vendor | `v29/exec/native/v25-core/src/conformance.rs` | `test_g3_v25_core.py` |
| `v25/core/src/digest.rs` | vendor | `v29/exec/native/v25-core/src/digest.rs` | `test_g3_v25_core.py` |
| `v25/core/src/fake.rs` | vendor | `v29/exec/native/v25-core/src/fake.rs` (conformance/test only) | `test_g3_v25_core.py` |
| `v25/core/src/fake/clock.rs` | vendor | `v29/exec/native/v25-core/src/fake/clock.rs` (conformance/test only); production time adapter `v29/exec/native/src/pg_clock.rs` | `test_g3_v25_core.py`; `test_g3_native_owner.py` |
| `v25/core/src/fake/evidence.rs` | vendor | `v29/exec/native/v25-core/src/fake/evidence.rs` (conformance/test only); production storage adapter `v29/exec/native/src/evidence_store.rs` | `test_g3_v25_core.py`; `test_g3_evidence.py` |
| `v25/core/src/fake/executor.rs` | vendor | `v29/exec/native/v25-core/src/fake/executor.rs` (conformance/test only) | `test_g3_v25_core.py` |
| `v25/core/src/fake/idle_guard.rs` | vendor | `v29/exec/native/v25-core/src/fake/idle_guard.rs` (conformance/test only); production guard adapter `v29/exec/native/src/idle_guard.rs` | `test_g3_v25_core.py`; `test_g3_native_owner.py` |
| `v25/core/src/fake/ledger.rs` | vendor | `v29/exec/native/v25-core/src/fake/ledger.rs` (conformance/test only); production port `v29/exec/native/src/pg_ledger.rs` + SQL backend `v29/exec/ledger.py` | `test_g3_v25_core.py`; `test_g3_pg_ledger.py`; `test_g3_native_owner.py` |
| `v25/core/src/lib.rs` | vendor | `v29/exec/native/v25-core/src/lib.rs` | `test_g3_v25_core.py` |
| `v25/core/src/ports.rs` | vendor | `v29/exec/native/v25-core/src/ports.rs` | `test_g3_v25_core.py` |
| `v25/core/src/state.rs` | vendor | `v29/exec/native/v25-core/src/state.rs` | `test_g3_v25_core.py` |
| `v25/core/src/strict_json.rs` | vendor | `v29/exec/native/v25-core/src/strict_json.rs` | `test_g3_v25_core.py` |
| `v25/core/src/types.rs` | vendor | `v29/exec/native/v25-core/src/types.rs` | `test_g3_v25_core.py` |
| `v25/core/vectors/e1_vectors.json` | vendor | `v29/exec/native/v25-core/vectors/e1_vectors.json` | `test_g3_v25_core.py` |

### 12.2 V25 process

| source asset | mode | exact target | proving gate |
|---|---|---|---|
| `v25/process/.gitignore` | vendor | `v29/exec/native/v25-process/.gitignore` | `test_g3_v25_process.py` |
| `v25/process/Cargo.lock` | vendor | `v29/exec/native/v25-process/Cargo.lock` | `test_g3_v25_process.py` |
| `v25/process/Cargo.toml` | vendor | `v29/exec/native/v25-process/Cargo.toml` | `test_g3_v25_process.py` |
| `v25/process/README.md` | consult | `docs/plans/v29-g3-port-ledger.json` (ledger only) | `test_g3_port_manifest.py` |
| `v25/process/conformance/e2_coverage.json` | consult | `v29/.scratch/g3/<run_id>/e2/` (fresh output; old bytes not vendored) | `test_g3_v25_process.py` |
| `v25/process/conformance/e2_fault_injection_report.json` | consult | `v29/.scratch/g3/<run_id>/e2/` (fresh output; old bytes not vendored) | `test_g3_v25_process.py` |
| `v25/process/conformance/e2_manifest.json` | consult | `v29/.scratch/g3/<run_id>/e2/` (fresh output; old bytes not vendored) | `test_g3_v25_process.py` |
| `v25/process/conformance/e2_receipt.json` | consult | `v29/.scratch/g3/<run_id>/e2/` (fresh output; old bytes not vendored) | `test_g3_v25_process.py` |
| `v25/process/fixtures/invoke_fixture.py` | vendor | `v29/exec/native/v25-process/fixtures/invoke_fixture.py` (conformance/test only) | `test_g3_v25_process.py` |
| `v25/process/src/artifact.rs` | vendor | `v29/exec/native/v25-process/src/artifact.rs` | `test_g3_v25_process.py` |
| `v25/process/src/bin/v25_process_build_vectors.rs` | vendor | `v29/exec/native/v25-process/src/bin/v25_process_build_vectors.rs` (conformance/test only) | `test_g3_v25_process.py` |
| `v25/process/src/bin/v25_process_conformance.rs` | vendor | `v29/exec/native/v25-process/src/bin/v25_process_conformance.rs` (conformance/test only) | `test_g3_v25_process.py` |
| `v25/process/src/classify.rs` | vendor | `v29/exec/native/v25-process/src/classify.rs` | `test_g3_v25_process.py` |
| `v25/process/src/descriptor.rs` | vendor | `v29/exec/native/v25-process/src/descriptor.rs` | `test_g3_v25_process.py` |
| `v25/process/src/execution_fd.rs` | vendor | `v29/exec/native/v25-process/src/execution_fd.rs` | `test_g3_v25_process.py` |
| `v25/process/src/faults.rs` | vendor | `v29/exec/native/v25-process/src/faults.rs` | `test_g3_v25_process.py` |
| `v25/process/src/fixture.rs` | vendor | `v29/exec/native/v25-process/src/fixture.rs` (conformance/test only) | `test_g3_v25_process.py` |
| `v25/process/src/frame.rs` | vendor | `v29/exec/native/v25-process/src/frame.rs` | `test_g3_v25_process.py` |
| `v25/process/src/lib.rs` | vendor | `v29/exec/native/v25-process/src/lib.rs` | `test_g3_v25_process.py` |
| `v25/process/src/profile.rs` | vendor | `v29/exec/native/v25-process/src/profile.rs`; production instrumentation `v29/exec/native/src/process_executor.rs` | `test_g3_v25_process.py`; `test_g3_process_wire.py` |
| `v25/process/src/spawn_unix.rs` | vendor | `v29/exec/native/v25-process/src/spawn_unix.rs` | `test_g3_v25_process.py` |
| `v25/process/vectors/e2_vectors.json` | vendor | `v29/exec/native/v25-process/vectors/e2_vectors.json` | `test_g3_v25_process.py` |

### 12.3 V25 owner

| source asset | mode | exact target | proving gate |
|---|---|---|---|
| `v25/owner/.gitignore` | vendor | `v29/exec/native/v25-owner/.gitignore` | `test_g3_v25_owner.py` |
| `v25/owner/Cargo.lock` | vendor | `v29/exec/native/v25-owner/Cargo.lock` | `test_g3_v25_owner.py` |
| `v25/owner/Cargo.toml` | vendor | `v29/exec/native/v25-owner/Cargo.toml` | `test_g3_v25_owner.py` |
| `v25/owner/README.md` | consult | `docs/plans/v29-g3-port-ledger.json` (ledger only) | `test_g3_port_manifest.py` |
| `v25/owner/conformance/e3_coverage.json` | consult | `v29/.scratch/g3/<run_id>/e3/` (fresh output; old bytes not vendored) | `test_g3_v25_owner.py` |
| `v25/owner/conformance/e3_fault_injection_report.json` | consult | `v29/.scratch/g3/<run_id>/e3/` (fresh output; old bytes not vendored) | `test_g3_v25_owner.py` |
| `v25/owner/conformance/e3_manifest.json` | consult | `v29/.scratch/g3/<run_id>/e3/` (fresh output; old bytes not vendored) | `test_g3_v25_owner.py` |
| `v25/owner/conformance/e3_receipt.json` | consult | `v29/.scratch/g3/<run_id>/e3/` (fresh output; old bytes not vendored) | `test_g3_v25_owner.py` |
| `v25/owner/src/bin/v25_owner_conformance.rs` | vendor | `v29/exec/native/v25-owner/src/bin/v25_owner_conformance.rs` (conformance/test only) | `test_g3_v25_owner.py` |
| `v25/owner/src/failover.rs` | vendor | `v29/exec/native/v25-owner/src/failover.rs` | `test_g3_v25_owner.py` |
| `v25/owner/src/faults.rs` | vendor | `v29/exec/native/v25-owner/src/faults.rs` (conformance/test only) | `test_g3_v25_owner.py` |
| `v25/owner/src/harness.rs` | vendor | `v29/exec/native/v25-owner/src/harness.rs` (conformance/test only) | `test_g3_v25_owner.py` |
| `v25/owner/src/lib.rs` | vendor | `v29/exec/native/v25-owner/src/lib.rs` | `test_g3_v25_owner.py` |
| `v25/owner/src/owner.rs` | vendor | `v29/exec/native/v25-owner/src/owner.rs`; production instantiation `v29/exec/native/src/owner_runtime.rs` | `test_g3_v25_owner.py`; `test_g3_native_owner.py` |
| `v25/owner/src/recovery.rs` | vendor | `v29/exec/native/v25-owner/src/recovery.rs` | `test_g3_v25_owner.py`; `test_g3_native_owner.py` |
| `v25/owner/tests/state_machine.rs` | vendor | `v29/exec/native/v25-owner/tests/state_machine.rs` (conformance/test only) | `test_g3_v25_owner.py` |
| `v25/owner/vectors/e3_vectors.json` | vendor | `v29/exec/native/v25-owner/vectors/e3_vectors.json` | `test_g3_v25_owner.py` |

### 12.4 V25 neutral seam

| source asset | mode | exact target | proving gate |
|---|---|---|---|
| `v25/seam-v24/README.md` | consult | `docs/plans/v29-g3-port-ledger.json` (ledger only) | `test_g3_port_manifest.py` |
| `v25/seam-v24/check_seam.py` | consult | `docs/plans/v29-g3-port-ledger.json` (ledger only); production translation `v29/exec/seam.py` | `test_g3_port_manifest.py`; `test_g3_seam.py` |
| `v25/seam-v24/conformance/e4a_coverage.json` | consult | `v29/.scratch/g3/<run_id>/e4a/` (fresh output; old bytes not vendored) | `test_g3_seam.py` |
| `v25/seam-v24/conformance/e4a_manifest.json` | consult | `v29/.scratch/g3/<run_id>/e4a/` (fresh output; old bytes not vendored) | `test_g3_seam.py` |
| `v25/seam-v24/conformance/e4a_negative_evidence.json` | consult | `v29/.scratch/g3/<run_id>/e4a/` (fresh output; old bytes not vendored) | `test_g3_seam.py` |
| `v25/seam-v24/conformance/e4a_receipt.json` | consult | `v29/.scratch/g3/<run_id>/e4a/` (fresh output; old bytes not vendored) | `test_g3_seam.py` |
| `v25/seam-v24/fixtures/v24_neutral_vectors.json` | vendor | `v29/exec/conformance/v24_neutral_vectors.json` (conformance/test only) | `test_g3_seam.py` |

### 12.5 V25 M0 harness

| source asset | mode | exact target | proving gate |
|---|---|---|---|
| `v25/harness/anchors.py` | consult | `tools/v25_exec_ports.json` | `test_g3_port_manifest.py` |
| `v25/harness/backend_probe.py` | retire | — (excluded from G3 source closure) | `test_g3_port_manifest.py` |
| `v25/harness/call_surface.py` | retire | — (excluded from G3 source closure) | `test_g3_port_manifest.py` |
| `v25/harness/capture.py` | retire | — (excluded from G3 source closure) | `test_g3_port_manifest.py` |
| `v25/harness/clock_probe.py` | consult | `v29/exec/native/src/pg_clock.rs` | `test_g3_native_owner.py` |
| `v25/harness/common.py` | consult | `v29/exec/evidence.py`; `v29/g3_evidence.py` | `test_g3_evidence.py`; `test_g3_accept.py` |
| `v25/harness/crash_child.py` | consult | `v29/exec/native/tests/pg_owner.rs` | `test_g3_native_owner.py` |
| `v25/harness/crash_probe.py` | consult | `v29/tests/test_g3_native_owner.py` | `test_g3_native_owner.py` |
| `v25/harness/decimal_candidate.py` | retire | — (excluded from G3 source closure) | `test_g3_port_manifest.py` |
| `v25/harness/deltas.py` | retire | — (excluded from G3 source closure) | `test_g3_port_manifest.py` |
| `v25/harness/dependency_prepare.py` | consult | `v29/exec/native/toolchain.lock` | `test_g3_toolchain.py` |
| `v25/harness/fixture.py` | retire | — (excluded from G3 source closure) | `test_g3_port_manifest.py` |
| `v25/harness/measure.py` | retire | — (excluded from G3 source closure) | `test_g3_port_manifest.py` |
| `v25/harness/network_guard.py` | consult | `tools/check_g3_regression.py` | `test_g3_contract.py` |
| `v25/harness/normalize.py` | retire | — (excluded from G3 source closure) | `test_g3_port_manifest.py` |
| `v25/harness/oracle.py` | retire | — (excluded from G3 source closure) | `test_g3_port_manifest.py` |
| `v25/harness/pg_canonical.py` | consult | `v29/tests/test_g3_pg_ledger.py` | `test_g3_pg_ledger.py` |
| `v25/harness/probes.py` | consult | `tools/check_g3_regression.py` | `test_g3_contract.py` |
| `v25/harness/real_entry_audit.py` | retire | — (excluded from G3 source closure) | `test_g3_port_manifest.py` |

### 12.6 V25 M0 gate manifests

| source asset | mode | exact target | proving gate |
|---|---|---|---|
| `v25/gate/artifact_attestation.schema.json` | consult | `v29/g3_evidence.py` | `test_g3_evidence.py` |
| `v25/gate/call_surface.json` | retire | — (excluded from G3 source closure) | `test_g3_port_manifest.py` |
| `v25/gate/call_surface_v2.json` | retire | — (excluded from G3 source closure) | `test_g3_port_manifest.py` |
| `v25/gate/call_surface_v3.json` | retire | — (excluded from G3 source closure) | `test_g3_port_manifest.py` |
| `v25/gate/call_surface_v4.json` | retire | — (excluded from G3 source closure) | `test_g3_port_manifest.py` |
| `v25/gate/commands.json` | retire | — (excluded from G3 source closure) | `test_g3_port_manifest.py` |
| `v25/gate/contract_inventory.json` | retire | — (excluded from G3 source closure) | `test_g3_port_manifest.py` |
| `v25/gate/delta_rules.json` | retire | — (excluded from G3 source closure) | `test_g3_port_manifest.py` |
| `v25/gate/generate_scenarios.py` | retire | — (excluded from G3 source closure) | `test_g3_port_manifest.py` |
| `v25/gate/real_entry_audit.json` | retire | — (excluded from G3 source closure) | `test_g3_port_manifest.py` |
| `v25/gate/rust_deps.json` | consult | `v29/exec/native/toolchain.lock` | `test_g3_toolchain.py` |
| `v25/gate/rust_probe_lock.txt` | consult | `v29/exec/native/toolchain.lock` | `test_g3_toolchain.py` |
| `v25/gate/scenarios.json` | retire | — (excluded from G3 source closure) | `test_g3_port_manifest.py` |
| `v25/gate/scenarios.py` | retire | — (excluded from G3 source closure) | `test_g3_port_manifest.py` |
| `v25/gate/source_manifest.json` | consult | `tools/v25_exec_ports.json` | `test_g3_port_manifest.py` |
| `v25/gate/toolchain.json` | consult | `v29/exec/native/toolchain.lock` | `test_g3_toolchain.py` |

### 12.7 V25 M0 tests/fixtures

| source asset | mode | exact target | proving gate |
|---|---|---|---|
| `v25/tests/fixtures/backends/go.go` | retire | — (excluded from G3 source closure) | `test_g3_port_manifest.py` |
| `v25/tests/fixtures/backends/javascript.mjs` | retire | — (excluded from G3 source closure) | `test_g3_port_manifest.py` |
| `v25/tests/fixtures/backends/python.py` | retire | — (excluded from G3 source closure) | `test_g3_port_manifest.py` |
| `v25/tests/fixtures/backends/recipes.json` | retire | — (excluded from G3 source closure) | `test_g3_port_manifest.py` |
| `v25/tests/fixtures/backends/rust.rs` | retire | — (excluded from G3 source closure) | `test_g3_port_manifest.py` |
| `v25/tests/fixtures/backends/swift.swift` | retire | — (excluded from G3 source closure) | `test_g3_port_manifest.py` |
| `v25/tests/fixtures/backends/typescript.mts` | retire | — (excluded from G3 source closure) | `test_g3_port_manifest.py` |
| `v25/tests/fixtures/decimal_pricing.rs` | retire | — (excluded from G3 source closure) | `test_g3_port_manifest.py` |
| `v25/tests/test_baseline.py` | retire | — (excluded from G3 source closure) | `test_g3_port_manifest.py` |
| `v25/tests/test_capture.py` | retire | — (excluded from G3 source closure) | `test_g3_port_manifest.py` |

### 12.8 Historical root runner and vectors

These files remain untouched in `v25/**`. `consult` means a developer may read the named historical asset for the listed negative evidence; no G3 production dependency or gate credit follows. `retire` rows are enforced absent from the generated source closure.

| source asset | mode | exact target | proving gate |
|---|---|---|---|
| `v25/README.md` | consult | `docs/plans/v29-g3-port-ledger.json` (historical note only) | `test_g3_port_manifest.py` |
| `v25/run_checks.py` | retire | — (excluded from G3 source closure) | `test_g3_port_manifest.py` |
| `v25/vectors/generate.py` | retire | — (excluded from G3 source closure) | `test_g3_port_manifest.py` |
| `v25/vectors/v1/canonical/corpus.json` | retire | — (excluded from G3 source closure) | `test_g3_port_manifest.py` |
| `v25/vectors/v1/index.json` | retire | — (excluded from G3 source closure) | `test_g3_port_manifest.py` |
| `v25/vectors/v1/journal/records.json` | retire | — (excluded from G3 source closure) | `test_g3_port_manifest.py` |
| `v25/vectors/v1/provider/pricing.json` | retire | — (excluded from G3 source closure) | `test_g3_port_manifest.py` |
| `v25/vectors/v1/provider/projection.json` | retire | — (excluded from G3 source closure) | `test_g3_port_manifest.py` |
| `v25/vectors/v1/registry/manifest_adapter.json` | retire | — (excluded from G3 source closure) | `test_g3_port_manifest.py` |
| `v25/vectors/v1/renderers/contracts.json` | retire | — (excluded from G3 source closure) | `test_g3_port_manifest.py` |
| `v25/vectors/v1/results/contracts.json` | retire | — (excluded from G3 source closure) | `test_g3_port_manifest.py` |
| `v25/vectors/v1/schema/contracts.json` | retire | — (excluded from G3 source closure) | `test_g3_port_manifest.py` |
| `v25/vectors/v1/wire/v2.json` | retire | — (excluded from G3 source closure) | `test_g3_port_manifest.py` |
| `v25/vectors/v2/canonical/corpus.json` | retire | — (excluded from G3 source closure) | `test_g3_port_manifest.py` |
| `v25/vectors/v2/fair/entry.jsonl` | retire | — (excluded from G3 source closure) | `test_g3_port_manifest.py` |
| `v25/vectors/v2/fair/selection.jsonl` | retire | — (excluded from G3 source closure) | `test_g3_port_manifest.py` |
| `v25/vectors/v2/index.json` | retire | — (excluded from G3 source closure) | `test_g3_port_manifest.py` |
| `v25/vectors/v2/ipc/host_control.json` | retire | — (excluded from G3 source closure) | `test_g3_port_manifest.py` |
| `v25/vectors/v2/journal/records.json` | retire | — (excluded from G3 source closure) | `test_g3_port_manifest.py` |
| `v25/vectors/v2/lease/contracts.json` | retire | — (excluded from G3 source closure) | `test_g3_port_manifest.py` |
| `v25/vectors/v2/provider/pricing.json` | retire | — (excluded from G3 source closure) | `test_g3_port_manifest.py` |
| `v25/vectors/v2/provider/projection.json` | retire | — (excluded from G3 source closure) | `test_g3_port_manifest.py` |
| `v25/vectors/v2/registry/manifest_adapter.json` | retire | — (excluded from G3 source closure) | `test_g3_port_manifest.py` |
| `v25/vectors/v2/renderers/contracts.json` | retire | — (excluded from G3 source closure) | `test_g3_port_manifest.py` |
| `v25/vectors/v2/results/contracts.json` | retire | — (excluded from G3 source closure) | `test_g3_port_manifest.py` |
| `v25/vectors/v2/schema/contracts.json` | retire | — (excluded from G3 source closure) | `test_g3_port_manifest.py` |
| `v25/vectors/v2/stats/fair.json` | retire | — (excluded from G3 source closure) | `test_g3_port_manifest.py` |
| `v25/vectors/v2/stats/single.json` | retire | — (excluded from G3 source closure) | `test_g3_port_manifest.py` |
| `v25/vectors/v2/wire/v2.json` | retire | — (excluded from G3 source closure) | `test_g3_port_manifest.py` |
| `v25/vectors/v3/canonical/corpus.json` | retire | — (excluded from G3 source closure) | `test_g3_port_manifest.py` |
| `v25/vectors/v3/deltas/D-ERROR.json` | retire | — (excluded from G3 source closure) | `test_g3_port_manifest.py` |
| `v25/vectors/v3/deltas/D-LEASE.json` | retire | — (excluded from G3 source closure) | `test_g3_port_manifest.py` |
| `v25/vectors/v3/deltas/D-NOIO.json` | retire | — (excluded from G3 source closure) | `test_g3_port_manifest.py` |
| `v25/vectors/v3/deltas/D-RECOVER.json` | retire | — (excluded from G3 source closure) | `test_g3_port_manifest.py` |
| `v25/vectors/v3/deltas/D-TOKEN.json` | retire | — (excluded from G3 source closure) | `test_g3_port_manifest.py` |
| `v25/vectors/v3/deltas/D-TOOLLEASE.json` | retire | — (excluded from G3 source closure) | `test_g3_port_manifest.py` |
| `v25/vectors/v3/deltas/rules.json` | retire | — (excluded from G3 source closure) | `test_g3_port_manifest.py` |
| `v25/vectors/v3/fair/entry.jsonl` | retire | — (excluded from G3 source closure) | `test_g3_port_manifest.py` |
| `v25/vectors/v3/fair/selection.jsonl` | retire | — (excluded from G3 source closure) | `test_g3_port_manifest.py` |
| `v25/vectors/v3/index.json` | retire | — (excluded from G3 source closure) | `test_g3_port_manifest.py` |
| `v25/vectors/v3/ipc/host_control.json` | retire | — (excluded from G3 source closure) | `test_g3_port_manifest.py` |
| `v25/vectors/v3/journal/records.json` | retire | — (excluded from G3 source closure) | `test_g3_port_manifest.py` |
| `v25/vectors/v3/lease/contracts.json` | retire | — (excluded from G3 source closure) | `test_g3_port_manifest.py` |
| `v25/vectors/v3/provider/pricing.json` | retire | — (excluded from G3 source closure) | `test_g3_port_manifest.py` |
| `v25/vectors/v3/provider/projection.json` | retire | — (excluded from G3 source closure) | `test_g3_port_manifest.py` |
| `v25/vectors/v3/registry/manifest_adapter.json` | retire | — (excluded from G3 source closure) | `test_g3_port_manifest.py` |
| `v25/vectors/v3/renderers/contracts.json` | retire | — (excluded from G3 source closure) | `test_g3_port_manifest.py` |
| `v25/vectors/v3/results/contracts.json` | retire | — (excluded from G3 source closure) | `test_g3_port_manifest.py` |
| `v25/vectors/v3/schema/contracts.json` | retire | — (excluded from G3 source closure) | `test_g3_port_manifest.py` |
| `v25/vectors/v3/stats/fair.json` | retire | — (excluded from G3 source closure) | `test_g3_port_manifest.py` |
| `v25/vectors/v3/stats/single.json` | retire | — (excluded from G3 source closure) | `test_g3_port_manifest.py` |
| `v25/vectors/v3/wire/v2.json` | retire | — (excluded from G3 source closure) | `test_g3_port_manifest.py` |
| `v25/vectors/v4/canonical/corpus.json` | retire | — (excluded from G3 source closure) | `test_g3_port_manifest.py` |
| `v25/vectors/v4/canonical/pg_jsonb_pairs.json` | retire | — (excluded from G3 source closure) | `test_g3_port_manifest.py` |
| `v25/vectors/v4/deltas/D-ERROR.json` | retire | — (excluded from G3 source closure) | `test_g3_port_manifest.py` |
| `v25/vectors/v4/deltas/D-LEASE.json` | retire | — (excluded from G3 source closure) | `test_g3_port_manifest.py` |
| `v25/vectors/v4/deltas/D-NOIO.json` | retire | — (excluded from G3 source closure) | `test_g3_port_manifest.py` |
| `v25/vectors/v4/deltas/D-RECOVER.json` | retire | — (excluded from G3 source closure) | `test_g3_port_manifest.py` |
| `v25/vectors/v4/deltas/D-TOKEN.json` | retire | — (excluded from G3 source closure) | `test_g3_port_manifest.py` |
| `v25/vectors/v4/deltas/D-TOOLLEASE.json` | retire | — (excluded from G3 source closure) | `test_g3_port_manifest.py` |
| `v25/vectors/v4/deltas/rules.json` | retire | — (excluded from G3 source closure) | `test_g3_port_manifest.py` |
| `v25/vectors/v4/fair/entry.jsonl` | retire | — (excluded from G3 source closure) | `test_g3_port_manifest.py` |
| `v25/vectors/v4/fair/selection.jsonl` | retire | — (excluded from G3 source closure) | `test_g3_port_manifest.py` |
| `v25/vectors/v4/index.json` | retire | — (excluded from G3 source closure) | `test_g3_port_manifest.py` |
| `v25/vectors/v4/ipc/host_control.json` | retire | — (excluded from G3 source closure) | `test_g3_port_manifest.py` |
| `v25/vectors/v4/journal/failures.json` | retire | — (excluded from G3 source closure) | `test_g3_port_manifest.py` |
| `v25/vectors/v4/journal/records.json` | retire | — (excluded from G3 source closure) | `test_g3_port_manifest.py` |
| `v25/vectors/v4/journal/recovery.json` | retire | — (excluded from G3 source closure) | `test_g3_port_manifest.py` |
| `v25/vectors/v4/lease/contracts.json` | retire | — (excluded from G3 source closure) | `test_g3_port_manifest.py` |
| `v25/vectors/v4/provider/build.json` | retire | — (excluded from G3 source closure) | `test_g3_port_manifest.py` |
| `v25/vectors/v4/provider/history.json` | retire | — (excluded from G3 source closure) | `test_g3_port_manifest.py` |
| `v25/vectors/v4/provider/interpret.json` | retire | — (excluded from G3 source closure) | `test_g3_port_manifest.py` |
| `v25/vectors/v4/provider/pricing.json` | retire | — (excluded from G3 source closure) | `test_g3_port_manifest.py` |
| `v25/vectors/v4/provider/projection.json` | retire | — (excluded from G3 source closure) | `test_g3_port_manifest.py` |
| `v25/vectors/v4/registry/manifest_adapter.json` | retire | — (excluded from G3 source closure) | `test_g3_port_manifest.py` |
| `v25/vectors/v4/renderers/contracts.json` | retire | — (excluded from G3 source closure) | `test_g3_port_manifest.py` |
| `v25/vectors/v4/results/contracts.json` | retire | — (excluded from G3 source closure) | `test_g3_port_manifest.py` |
| `v25/vectors/v4/schema/contracts.json` | retire | — (excluded from G3 source closure) | `test_g3_port_manifest.py` |
| `v25/vectors/v4/stats/fair.json` | retire | — (excluded from G3 source closure) | `test_g3_port_manifest.py` |
| `v25/vectors/v4/stats/single.json` | retire | — (excluded from G3 source closure) | `test_g3_port_manifest.py` |
| `v25/vectors/v4/wire/process.json` | retire | — (excluded from G3 source closure) | `test_g3_port_manifest.py` |
| `v25/vectors/v4/wire/v1.json` | retire | — (excluded from G3 source closure) | `test_g3_port_manifest.py` |
| `v25/vectors/v4/wire/v2.json` | retire | — (excluded from G3 source closure) | `test_g3_port_manifest.py` |
| `v25/vectors/v5/canonical/corpus.json` | consult | `v29/tests/test_g3_v25_core.py` (strict-JSON negative consultation only) | `test_g3_v25_core.py` |
| `v25/vectors/v5/canonical/pg_jsonb_pairs.json` | consult | `v29/tests/test_g3_pg_ledger.py` (PG JSONB comparison only) | `test_g3_pg_ledger.py` |
| `v25/vectors/v5/deltas/D-ERROR.json` | consult | `v29/tests/test_g3_native_owner.py` (historical negative consultation only) | `test_g3_native_owner.py` |
| `v25/vectors/v5/deltas/D-LEASE.json` | consult | `v29/tests/test_g3_native_owner.py` (historical negative consultation only) | `test_g3_native_owner.py` |
| `v25/vectors/v5/deltas/D-NOIO.json` | consult | `v29/tests/test_g3_native_owner.py` (historical negative consultation only) | `test_g3_native_owner.py` |
| `v25/vectors/v5/deltas/D-RECOVER.json` | consult | `v29/tests/test_g3_native_owner.py` (historical negative consultation only) | `test_g3_native_owner.py` |
| `v25/vectors/v5/deltas/D-TOKEN.json` | consult | `v29/tests/test_g3_native_owner.py` (historical negative consultation only) | `test_g3_native_owner.py` |
| `v25/vectors/v5/deltas/D-TOOLLEASE.json` | consult | `v29/tests/test_g3_native_owner.py` (historical negative consultation only) | `test_g3_native_owner.py` |
| `v25/vectors/v5/deltas/rules.json` | consult | `v29/tests/test_g3_native_owner.py` (historical negative consultation only) | `test_g3_native_owner.py` |
| `v25/vectors/v5/fair/entry.jsonl` | consult | `docs/plans/v29-g3-port-ledger.json` (ledger only) | `test_g3_port_manifest.py` |
| `v25/vectors/v5/fair/selection.jsonl` | consult | `docs/plans/v29-g3-port-ledger.json` (ledger only) | `test_g3_port_manifest.py` |
| `v25/vectors/v5/index.json` | consult | `docs/plans/v29-g3-port-ledger.json` (ledger only) | `test_g3_port_manifest.py` |
| `v25/vectors/v5/ipc/host_control.json` | consult | `docs/plans/v29-g3-port-ledger.json` (ledger only) | `test_g3_port_manifest.py` |
| `v25/vectors/v5/journal/failures.json` | consult | `v29/tests/test_g3_native_owner.py` (historical negative consultation only) | `test_g3_native_owner.py` |
| `v25/vectors/v5/journal/records.json` | consult | `v29/tests/test_g3_native_owner.py` (historical negative consultation only) | `test_g3_native_owner.py` |
| `v25/vectors/v5/journal/recovery.json` | consult | `v29/tests/test_g3_native_owner.py` (historical negative consultation only) | `test_g3_native_owner.py` |
| `v25/vectors/v5/lease/contracts.json` | consult | `docs/plans/v29-g3-port-ledger.json` (ledger only) | `test_g3_port_manifest.py` |
| `v25/vectors/v5/provider/build.json` | consult | `docs/plans/v29-g3-port-ledger.json` (ledger only) | `test_g3_port_manifest.py` |
| `v25/vectors/v5/provider/history.json` | consult | `docs/plans/v29-g3-port-ledger.json` (ledger only) | `test_g3_port_manifest.py` |
| `v25/vectors/v5/provider/interpret.json` | consult | `docs/plans/v29-g3-port-ledger.json` (ledger only) | `test_g3_port_manifest.py` |
| `v25/vectors/v5/provider/pricing.json` | consult | `docs/plans/v29-g3-port-ledger.json` (ledger only) | `test_g3_port_manifest.py` |
| `v25/vectors/v5/provider/projection.json` | consult | `docs/plans/v29-g3-port-ledger.json` (ledger only) | `test_g3_port_manifest.py` |
| `v25/vectors/v5/registry/manifest_adapter.json` | consult | `docs/plans/v29-g3-port-ledger.json` (ledger only) | `test_g3_port_manifest.py` |
| `v25/vectors/v5/renderers/contracts.json` | consult | `docs/plans/v29-g3-port-ledger.json` (ledger only) | `test_g3_port_manifest.py` |
| `v25/vectors/v5/results/contracts.json` | consult | `docs/plans/v29-g3-port-ledger.json` (ledger only) | `test_g3_port_manifest.py` |
| `v25/vectors/v5/schema/contracts.json` | consult | `docs/plans/v29-g3-port-ledger.json` (ledger only) | `test_g3_port_manifest.py` |
| `v25/vectors/v5/stats/fair.json` | consult | `docs/plans/v29-g3-port-ledger.json` (ledger only) | `test_g3_port_manifest.py` |
| `v25/vectors/v5/stats/single.json` | consult | `docs/plans/v29-g3-port-ledger.json` (ledger only) | `test_g3_port_manifest.py` |
| `v25/vectors/v5/wire/process.json` | consult | `v29/tests/test_g3_process_wire.py` (historical frame negatives only; not byte-parity evidence) | `test_g3_process_wire.py` |
| `v25/vectors/v5/wire/v1.json` | consult | `v29/tests/test_g3_process_wire.py` (historical frame negatives only; not byte-parity evidence) | `test_g3_process_wire.py` |
| `v25/vectors/v5/wire/v2.json` | consult | `v29/tests/test_g3_process_wire.py` (historical frame negatives only; not byte-parity evidence) | `test_g3_process_wire.py` |

## 13. Deviation and closeout policy

- S0 records no deviation merely for investigations it closes. Any unresolved payload/disposition/FFI/authority contradiction leaves the dependent stage unstarted and gets a uniquely numbered G3 deviation after checking the new ledger's next free ID.
- Every deviation records severity, exact unmet condition, why no safe port exists, and a testable closing condition. Historical G1/G2 deviations are not rewritten or implicitly closed by G3.
- `docs/reviews/v29-g3-conformance-matrix.md` binds each criterion to actual gates and vector IDs. `docs/reviews/v29-g3-deviation-ledger.md` records only real remaining limitations; `v29/README.md` documents the new profile and exact commands without changing the G1/G2 sections' meaning.
- Runtime evidence remains private and untracked. Public docs contain only commands, statuses, counts, platform identity, and hashes.
- G3 is done only when every S0–S8 handoff is complete, all new and frozen regression gates are green on the required native/live lane, G1's full execution SHA is unchanged, G2 remains `8/2585` with role audit `4565` and unchanged bound sources, all 18 replacements and native production behaviors are proved, final G3 evidence validates after re-reading, and the matrix/ledger/README match the actual result.
- G3 does not claim production provider access, exactly-once external effects, a general sandbox, multi-host/multi-active-owner support, Windows, G4+ behavior, or permission to commit/push. Any missing item leaves G3 parked, not narrated as complete.

## Review findings awaiting owner decision

These findings record unresolved design or gate-specification questions; they do not change stage ownership, proof requirements, or the parking rule. Review A refers to the load-bearing-claims review; review B refers to the stage-executability review.

| Review finding | Decision or clarification needed |
|---|---|
| A1 / B4 — permit custody | Specify the declared composer input or deterministic transformation for generated `tests/permit_custody.rs` and how S2 verifies generation **and execution**. Define the proof of exclusive custody and two-hook sufficiency across feature combinations and failure/replay/restart paths. The serialization hard stop remains unchanged. |
| A2 / B3 — S1 callback proof | Decide whether S1 proves transaction lifecycle with an actual-bridge protocol harness followed by live confirmation, or needs a live PostgreSQL prerequisite itself. Specify observable negatives for nested/wrong-thread calls, Rust panic and Python exception, buffer cleanup, COMMIT/ROLLBACK, IDLE, and unknown commit. A handshake alone is not proof; a protocol harness is not live PostgreSQL evidence. |
| A3 — G3 acceptance profile | Prove that the thin profile runs the G3 checks rather than delegating to green G2, and resolve any conflict with the historical sole-public-apply wording without changing the frozen G2 runner. G2's byte binding does not itself prescribe a unique entrypoint design. |
| A4 — stub replacement proof | Decide how S5 will independently reconcile the full symbol/ACL inventory and method-to-behavior coverage, including operator and restore behavior, so removing stub markers or returning unconditional success cannot count as implementation. |
| B2 / B7 — regression runner closure | Specify how S0 rejects empty/incomplete selected-prefix gate inventories, skipped mandatory gates and false green results without requiring future artifacts, and how governance of the frozen runner/plan is handled if a later stage finds a defect. Require observable proof rather than exit codes alone for conformance counts, faults and regeneration; real PG and real-process coverage; and final receipt/inventory reconciliation. |
| B5 — S7/S8 evidence test ownership | Both stages list `v29/tests/test_g3_evidence.py`, but §6 forbids S from changing prior stages. Decide whether to separate the files or explicitly transfer ownership. Serial execution alone does not resolve the conflict. |
| B6 — S4→S5 composer handoff | Specify the demonstrated SQL generation/check interface, exact replacement set and input/output handoff that lets L regenerate without editing the generator or manually editing generated bytes. |
| B6 — S1→S6 adapter handoff | Decide whether S1 must freeze and demonstrate the complete Python native binding used by S6, or S6 needs explicit continuation authority for `v29/exec/native.py`. |

## Review decisions (orchestrator, 2026-12-19)

These resolve the findings above. They change no stage ownership and relax no rule; each one makes an
existing proof obligation concrete.

| finding | decision |
|---|---|
| A1 / B4 — permit custody | `tests/permit_custody.rs` is **generated** by the S2 composer from a declared input, so S2 both regenerates-and-compares it and executes it. Exclusivity is proved by three negatives: a compile-fail assertion that neither `Clone` nor `Serialize` is implemented, a second-consumption attempt that must fail, and a feature-matrix run proving exactly two hooks across every combination. The serialization hard stop is unchanged. |
| A2 / B3 — S1 callback proof | Split the evidence: **S1 proves the protocol in-process with no database** (reentrancy, thread affinity, panic containment, Python exception, buffer cleanup, COMMIT/ROLLBACK, IDLE, unknown commit), and **S6 proves the live PostgreSQL lifecycle**. S1 must never claim live evidence, and S6 must not re-prove the protocol. |
| A3 — G3 acceptance profile | `v29/exec/accept.py` runs the G3 checks itself and prints its own per-gate lines; it fails if any declared G3 gate is missing from its inventory. It does not delegate to G2 and the frozen G2 runner is untouched. |
| A4 — stub replacement proof | S5 reconciles the **full symbol and ACL inventory** and runs a per-method behaviour vector for all 18 entrypoints, including the operator wrapper and the restore writer. Removing a stub marker, or returning unconditional success, fails the gate. |
| B2 / B7 — regression runner closure | The S0 runner rejects an empty prefix inventory, a missing mandatory gate, and any gate whose evidence is an exit code without a terminal evidence line. After S0 the runner is frozen; a later defect is handled by a declared amendment stage, never by editing it in place. |
| B5 — S7/S8 evidence test ownership | Split the file: S7 owns `v29/tests/test_g3_evidence_units.py`, S8 owns `v29/tests/test_g3_evidence.py`. Ownership transfers explicitly, so serial execution is no longer the only thing separating them. |
| B6 — S4→S5 composer handoff | S4 delivers a demonstrated `compose_v25_exec.py --write` / `--check` interface plus the exact replacement set and its input/output files, so L regenerates step 8 without editing the generator or touching generated bytes. |
| B6 — S1→S6 adapter handoff | S1 freezes `v29/exec/native.py` and S6 holds explicit continuation authority for that file, named in both stages' ownership lists. |
