# V29 G1 Implementation Plan — 2026-12-12

Status: **implementation plan only**. No G0, G1, or later gate has passed. No command in this plan has been run for this document. This file does not implement `v29/`, and it does not amend freeze-indexed G0 artifacts.

This file is the durable authority for the G1 classification and the runner decisions. A clean clone does not contain `prompt-exports/`. Implementers do not need those local notes. §5 states the classification: **5 G1 in-scope, 8 G1 partial/static-only, 35 later-gate**. IDs are not renamed.

### Local provenance (not authoritative)

`prompt-exports/` is gitignored. The notes below may be absent. They are not inputs, and they are not in the §2 precedence chain. This plan supersedes them. The hashes record which local bytes were folded in at authorship. Do not open the notes to implement G1, and do not recompute these hashes as an acceptance check.

| local note | SHA-256 at authorship | where this plan restates it |
|---|---|---|
| `prompt-exports/v29-g1-plan-orchestration-2026-12-12.md` | `5c299176587be8729bdd165c5b24e5a8e4cb2b2a5872a8769c3544849ee94e4d` | the assignment to write this plan |
| `prompt-exports/v29-g1-vector-gate-mapping-draft.md` | `2075b8c2a64904800cea6eacaa88631c59cbcf336914e65bea14577e5950fc4f` | §5 classification and §17 conflicts |
| `prompt-exports/v29-g1-migration-receipt-deviation-draft.md` | `e9da10c8f6ca0e8c567504155a915c355dd1ad7fb09e776bed217625c8827040` | runner, receipt, and deviation text, as amended by §3 |

---

## 1. Scope and non-goals

### 1.1 What G1 implementation delivers

G1 is the independent skeleton in design §13:

- a new `v29` package, schema, and namespace;
- one migration orchestrator and one version ledger;
- identity, receipt, and `v29-exec-seam/v1` envelope;
- CLI doctor;
- V25 port-conformance fixtures on a fixture port;
- EvidenceStore port re-validation (append-only JSONL, modes `0700`/`0600`, `O_EXCL`, partial append / unreadable / digest mismatch fail-closed);
- refusal of artifact/evidence symlink and runtime replacement on the G1 path surface.

The pass bar in §13 is: a clean checkout installs and starts; adapter shape and failure semantics match V25 core; artifact/evidence symlink and runtime replacement are refused. Session six-verb success is G4. Cordis lifecycle execution is G2. LedgerPort behavior is G3. Wasm execution is G5.

### 1.2 What this plan file is

An implementable recipe for that skeleton. A green command set makes the skeleton **eligible for a conformance note**. It does not close the G1 gate, does not satisfy freeze §4's "closed vectors pass" sentence, and does not close D2, D4, D5, D6, D7, D8, D9, or D10.

### 1.3 Non-goals

- Implementing `v29/` in the same change as this plan.
- Editing freeze-indexed paths, the freeze index, the signoff package, the G0 deviation ledger, `validate_g0_artifacts.py`, or `validation-summary.json`.
- Applying reference SQL as-is.
- Applying `0006_wasm` or creating any `v29/wasm/**` or `v29/runtime/schema_v1.sql` path.
- A production V25 adapter, a second SQL loader, or a `v29_session` schema.
- Vendoring `v25/**`, choosing the G3 platform/UID/trusted-root matrix, or proving the W9 committed-branch theorem.
- Pinning `ES-CANON-001` golden bytes or flipping manifest `executable`, `runner`, or `owner_signed`.
- Full `SECURITY DEFINER` business bodies. G1 bodies are fail-closed stubs.
- Commit or push, unless a later milestone instruction says otherwise.

---

## 2. Authoritative inputs

Use this order when texts disagree. A lower row fills gaps. It does not override a higher row.

| priority | source | use |
|---|---|---|
| 1 | Owner Decision A in `docs/reviews/v29-g0-signoff-package.md` (owner `wuxianliang`, 2026-12-12, baseline `190879b48d6c95f15711fad34b5dc4ae2d94469b9d0472614994fc86d2fb0f4c`) | which deviations stay open |
| 2 | Freeze-indexed bytes listed in `docs/reviews/v29-g0-reference-freeze.md` §1.3 (25 artifacts) | digests and contract text |
| 3 | Design `docs/designs/v29-multilang-cordis-agent-2026-12-09.md` §10.4, §13, §13.3, §13.4 | file boundary and migration contract |
| 4 | `docs/designs/v29-authority-matrix.md` | writer matrix and migration must/must-not |
| 5 | `docs/designs/v29-g0/sql/README.md` and `0001`–`0006` plus `security_definer_api.sql` | reference shape, read-only |
| 6 | `docs/designs/v29-g0/vectors/manifest.json` (`84672c2138ea5045795380cb7731136a02e89e43ed8e94eed1a95cfb170fa2fb`) | the 48 IDs and their contract text; `future_gates` is advisory |
| 7 | This plan, §3 and §5 | G1 classification and runner decisions. This row supersedes the local notes in the provenance table. Those notes are not sources. |

Companion digests from the signoff, not from the 25-artifact inventory:

| file | SHA-256 |
|---|---|
| `docs/designs/v29-g0/validate_g0_artifacts.py` | `130c985e2d23fe5d207df8d08377fae9a96dd3220cc4f92bd2040df92eb289fd` |
| `docs/designs/v29-g0/validation-summary.json` | `e95948eaa8a7a6f91dd5c960a3f82953d1c46e014e444da978c8f1bb46a1daf1` |

`future_gates` is advisory. Where it disagrees with §5, §5 is the rule. Do not consult `prompt-exports/` to resolve a disagreement.

Design §13.4: G0 may change a later path only by a per-path ruling in the freeze document. G1 must not expand the boundary. This plan does not expand it.

---

## 3. Adjudication: versions 1–5 at G1, `0006` deferred

Two placements were considered. Both are restated in the table below, so this section stands alone. This section is the rule.

### 3.1 The tension

| text | what it says |
|---|---|
| Design §10.4, authority matrix §4, SQL README | Fixed order is `0001_cordis_base → 0002_cordis_lifecycle → 0003_exec_base → 0004_exec_runtime → 0005_runtime_projection → 0006_wasm`. Fresh install runs that order. Upgrade applies missing versions. |
| Design §10.4 | `v29/runtime/schema_v1.sql` may contain only `v29_obs` projection/outbox tables. |
| Design §13.3 | G1 creates `v29/migrations.py`, `v29/cordis/schema_v1.sql`, `v29/exec/schema_v1.sql`, and the two domain registrars. It does not create `v29/runtime/schema_v1.sql`, `v29/runtime/migrations.py`, or any wasm path. |
| Design §13.4 | G4 creates `v29/runtime/schema_v1.sql` and `v29/runtime/migrations.py`. G5 creates `v29/wasm/pgagent_wasm/sql/schema.sql` and `v29/wasm/pgagent_wasm/migrations.py`. G4 and G5 do not modify `v29/migrations.py`. |
| Placement kept by §3.2 | `AM-MIG-002` is G1 in-scope. Carry `0005` bytes in the existing `v29/migrations.py`. Do not apply `0006`. Wasm schema is a G5 file. A stray higher marker fail-closes under `AM-MIG-001`. |
| Placement rejected by §3.4 | One orchestrator applies versions 1–6. Put `0005` and `0006` sections in `v29/exec/schema_v1.sql` so no new path is added. |

Applying `0006` from `v29/exec/schema_v1.sql` would install the `pgagent_wasm` catalog during G1 and park G5's schema in the exec file. That blurs the G1/G5 boundary. Creating `v29/runtime/schema_v1.sql` or `v29/wasm/**` during G1 is a boundary expansion, which §13.4 forbids without a freeze-path ruling. This plan does not amend the freeze.

`AM-MIG-002` requires the runtime projection migration to be `v29_obs` projection/outbox only, with SessionBinding and Request remaining in `v29_cordis` via `0002`. It does not require `0006`. No G1 in-scope ID requires wasm DDL.

### 3.2 Adopted rule

1. `v29/migrations.py` is the only orchestrator and the only module that imports `psycopg2`.
2. G1 `accept` applies versions **1 through 5**, in that order, each in one transaction that ends by inserting `v29_migrations.schema_migrations`.
3. Executable homes:
   - versions 1–2: sections of `v29/cordis/schema_v1.sql`, registered by `v29/cordis/migrations.py`;
   - versions 3–4: sections of `v29/exec/schema_v1.sql`, registered by `v29/exec/migrations.py`;
   - version 5: a delimited SQL constant inside `v29/migrations.py`. No new path. `v29/exec/schema_v1.sql` does not contain `0005` or `0006`.
4. Version 6 is reserved by name `0006_wasm`. G1 does not embed its SQL, does not execute it, and does not create its schema. Absence of version 6 after a 1–5 prefix is the G1 steady state, not a partial marker.
5. The orchestrator optional-imports `v29.runtime.migrations` and `v29.wasm.pgagent_wasm.migrations`. `ModuleNotFoundError` means that registrar is absent. Any other import error fail-closes. G1 code must already contain those optional imports, because later gates are not allowed to edit `v29/migrations.py`.
6. When a runtime registrar is importable, it supplies step 5 and the embedded constant is a pin. Byte mismatch fail-closes. The step is not applied twice.
7. When a wasm registrar is importable, it may supply step 6 only after versions 1–5 are committed and the bytes are that registrar's. G1's tree has no such module, so the branch is unexercised.
8. A marker row with version 6 while the wasm registrar is absent fail-closes with reason `deferred_unregistered`, exit 1, no DDL. Version 6 is known and reserved. It is not an unknown version.
9. A version outside `{1,2,3,4,5,6}` fail-closes with reason `unknown_higher_version`. That is the `AM-MIG-001` unknown-higher case.
10. The receipt records `ledger_rows: 5` on the happy path, `deferred_steps: ["0006_wasm"]`, and `six_step_chain_complete: false`. G1 must not report a completed `0001→0006` install.
11. `0001` still creates the three `NOLOGIN` wasm roles (`v29_wasm_extension_owner`, `v29_wasm_executor`, `v29_wasm_receipt_writer`). They belong to the frozen `0001` body. Creating those roles is not applying `0006` and does not create schema `pgagent_wasm`.

Reference files stay read-only inputs for derivation and digest checks. They are never sent to PostgreSQL.

### 3.3 Why this is the least-invasive reading

The fixed order is the contract of the single orchestrator for the whole chain. §13.3 is the list of files G1 may create. The chain contract does not move G4's and G5's files into G1. Carrying `0005` in `v29/migrations.py` discharges `AM-MIG-002` without a new path and without putting `v29_obs` DDL in the exec schema file. Design §10.1 keeps `v29_obs` distinct from `v29_exec`. Design §10.4's sentence about `v29/runtime/schema_v1.sql` restricts what that file may contain. It does not require G1 to create the file early.

`v29_migration_admin`'s described job, "execute 0001–0006", is the role's authority across the program. At G1 that role exists and the orchestrator executes the registered prefix. It does not invent wasm DDL so the role's description can be completed early.

### 3.4 Recorded alternative (not the rule)

The rejected placement is versions 1–6, with `0005` and `0006` sections inside `v29/exec/schema_v1.sql`. An owner who wants that placement amends the §13.3 path list first, recomputes the freeze baseline, and only then allows implementation to follow the amendment. Implementers do not switch to that placement on their own.

### 3.5 Sticky pin and later additive versions

`0005`'s executable source stays in `v29/migrations.py` until a boundary amendment says otherwise. G4 may create `v29/runtime/schema_v1.sql`, and the orchestrator will prefer that registrar only when its step-5 bytes equal the G1 pin. G4 is not given permission, by this plan, to edit `v29/migrations.py`.

G2 creates `v29/cordis/schema_v2.sql` and may modify `v29/cordis/migrations.py`. G3 may modify `v29/exec/migrations.py`. Those edits happen before G5. Integer versions are a total order, and 6 is reserved for `0006_wasm`. There is no integer between 5 and 6. This plan does **not** assign schema_v2 a version number and does **not** teach the G1 orchestrator to apply versions greater than 6. A registrar that yields a version outside 1–6 fail-closes with `not_implemented_version` during G1. That leaves G2's numbering to owner gate OG-ORDER (§16). G1 must not "keep the numbers contiguous" by applying `0006`.

### 3.6 What `accept` means

Design §10.4's fresh install runs every registered step in the fixed order once the domain registrars exist. After G5, that can be versions 1–6. G1 `accept` is the prefix 1–5. Completing `0001→0006` is a later property of the same orchestrator. It is not a G1 result.

---

## 4. Exact G1 file boundary

Create and modify only these paths. The list is design §13.3.

```text
C v29/__init__.py
C v29/contracts/__init__.py
C v29/contracts/identity.py
C v29/contracts/envelope.py
C v29/contracts/errors.py
C v29/cordis/__init__.py
C v29/cordis/ports.py
C v29/cordis/schema_v1.sql
C v29/cordis/migrations.py
C v29/migrations.py
C v29/exec/__init__.py
C v29/exec/seam.py
C v29/exec/obligation.py
C v29/exec/schema_v1.sql
C v29/exec/migrations.py
C v29/runtime/__init__.py
C v29/runtime/session.py
C v29/runtime/worker.py
C v29/runtime/gateway.py
C v29/cli.py
C v29/tests/test_contracts.py
C v29/tests/test_seam.py
C v29/tests/test_session.py
C v29/tests/test_v25_port_conformance.py
C v29/tests/test_evidence_store.py
C v29/tests/test_artifact_paths.py
C v29/README.md
C docs/reviews/v29-g1-conformance.md
C docs/reviews/v29-g1-conformance-matrix.md
C docs/reviews/v29-g1-deviation-ledger.md
M pyproject.toml
M uv.lock
```

SQL placement inside that list:

| path | holds | does not hold |
|---|---|---|
| `v29/cordis/schema_v1.sql` | executable steps `0001_cordis_base`, `0002_cordis_lifecycle` | `0005`, `0006`, `BEGIN`/`COMMIT`, `schema_migrations` inserts |
| `v29/cordis/migrations.py` | registration of steps 1–2 | a database driver, reference-file reads at apply time |
| `v29/exec/schema_v1.sql` | executable steps `0003_exec_base`, `0004_exec_runtime` | `0005`, `0006`, function bodies that still use the G0 sentinel |
| `v29/exec/migrations.py` | registration of steps 3–4 | a database driver |
| `v29/migrations.py` | orchestrator, step-5 SQL constant, ledger writes, scratch lifecycle | step-6 SQL |

`pyproject.toml` already depends on `psycopg2-binary`. Change `pyproject.toml` / `uv.lock` only if `uv run --frozen python -m v29.cli` cannot import the package without a package-table edit. Do not add a second database driver. Do not add a JSON Schema package. An empty diff on those two files is acceptable.

Do not create, among others: `v29/runtime/schema_v1.sql`, `v29/runtime/migrations.py`, `v29/wasm/**`, `v29/tests/test_migrations.py`, `v29/.scratch/**` as a committed tree, any path under `docs/designs/v29-g0/`, or a second loader. Do not modify `v24/**` through `v28/**`. `.gitignore` is outside the boundary. Do not edit it. Do not commit `v29/.scratch/`.

`v29/exec/obligation.py`, `v29/runtime/session.py`, and `v29/runtime/worker.py` may be importable skeletons. Their presence does not pull any `OA-*` ID or `TM-CURSOR-001` into G1.

---

## 5. Vector mapping

Corpus: manifest `declared_ids`, 48 IDs, `owner_signed: false`, `executable: false`, `runner: null`, `harness_input.status: not_executable`. Advisory `future_gates` are not the classification.

| class | count | meaning in G1 |
|---|---:|---|
| G1 in-scope | 5 | Every pass assertion has a G1 check. The manifest ID stays `not_run` until a freeze change makes it executable. |
| G1 partial/static-only | 8 | G1 runs the named slice. The ID is not a pass. |
| later-gate | 35 | G1 does not run the ID. A constraint that keeps a later proof possible is not coverage. |

A scratch-database migration check is G1. A live LedgerPort, claim/boundary race, external call, process start, wasm load, or restore drill is not.

### 5.1 All 48 IDs

| ID | class | G1 evidence | blocking check | remainder |
|---|---|---|---|---|
| `AM-CROSSLAYER-001` | partial | static matrix and grants | yes, slice | G2 Cordis executor, G3 ledger/obligation, G3/G8 resend and CAS |
| `AM-MIG-001` | in-scope | live scratch negatives on the 1–5 ledger | yes | none for this ID; the missing cross-schema companion rule is runner behavior, not a new ID |
| `AM-MIG-002` | in-scope | live step-5 catalog | yes | `RR-007` rebuild stays later; G4 re-run if a later edit adds a SessionBinding or Request writer |
| `AM-ROLE-001` | partial | static grants and secret scan | yes, slice | process environment and child inheritance are G3, with a possible G8 re-run |
| `AM-SEARCHPATH-001` | in-scope | live `proconfig` on G1 stub bodies | yes | none; do not invent a vector digest for the literal |
| `AM-WRITER-001` | partial | static single-writer grants versus G1 modules | yes, slice | G2 Cordis effect/run writer, G3 ledger and obligation writers |
| `ES-BOUNDARY-001` | later | none | no | G3 |
| `ES-CANON-001` | in-scope | contract rule checks, no golden bytes | yes | a G3 adapter must call this encoder |
| `ES-CLAIM-CAS-001` | later | none | no | G3, G8 |
| `ES-CONFLICT-001` | partial | fixture port | yes, slice | committed PostgreSQL receipt is G3 |
| `ES-OUTCOME-001` | later | none | no | G3 |
| `ES-REPLAY-001` | partial | fixture port | yes, slice | durable ledger replay is G3 |
| `ES-RETRY-001` | later | none | no | G3 |
| `ES-RETRY-002` | later | none | no | G3 |
| `ES-RETRY-003` | later | none | no | G3 |
| `ES-STALE-001` | partial | fixture port | yes, slice | generation CAS on a real obligation row is G3 |
| `ES-UNKNOWN-001` | later | none | no | G3, G8 |
| `ES-VERSION-001` | in-scope | parser and closed method/field/version | yes | schema-digest branch may re-run after `AM-MIG-001` if it reads the ledger |
| `OA-ADMIT-001` | later | none | no | G3 |
| `OA-ADMIT-REPLAY-001` | later | none | no | G3, session recheck may exist at G4 |
| `OA-APPROVAL-001` | later | none | no | G3, G8 |
| `OA-CANCEL-001` | later | none | no | G4, G8 |
| `OA-CLAIM-CAS-001` | later | none | no | G3, G8 |
| `OA-CLAIMED-NO-BOUNDARY-001` | later | none | no | G3, G8 |
| `OA-COMP-NOTSENT-001` | later | none | no | G3; effect non-rewrite can be shown at G2 once the executor exists |
| `OA-EXPIRY-001` | later | none | no | G3, G8 |
| `OA-EXPIRY-002` | later | none | no | G3, G8 |
| `OA-RESTORE-001` | later | none | no | G8 |
| `OA-VISIBILITY-001` | later | none | no | G3, G8 |
| `RR-001` | later | none | no | G8 |
| `RR-002` | later | none | no | G8 |
| `RR-003` | partial | EvidenceStore port fail-closed | yes, slice | dispatch quarantine is G8 |
| `RR-004` | later | none | no | G8 |
| `RR-005` | later | none | no | G8 |
| `RR-006` | later | none | no | G8 |
| `RR-007` | later | none | no | G8; schema half is `AM-MIG-002` |
| `TM-CURSOR-001` | later | none | no | G4 |
| `TM-GATE-001` | partial | static: gateway does not spawn and does not call a provider | yes, slice | managed V25 send is G3/G4; start-as-local-admission is G4 |
| `TM-GATE-002` | later | none | no | G3, G8 |
| `TM-HOST-001` | later | none | no | G7 |
| `TM-HOST-002` | later | none | no | G7 |
| `TM-PROC-001` | later | none | no | G3 |
| `TM-PROC-002` | later | none | no | G3; G1 artifact/evidence path refusal is a separate gateless check |
| `TM-PROC-003` | later | none | no | G3; G8 may re-run credential stripping |
| `TM-RESTORE-001` | later | none | no | G8 |
| `TM-UID-001` | later | none | no | G7, with a G5 negative that is still not this ID |
| `TM-WASM-001` | later | none | no | G5, repeated at G6 |
| `TM-WASM-002` | later | none | no | G5 |

`not_applicable` stays empty. Later IDs are in scope for a later gate. `pending_mapping` stays empty because this plan consumes the mapping.

### 5.2 In-scope check content

**`AM-MIG-001`.** The only version ledger is `v29_migrations.schema_migrations(version, name, digest, applied_at)`. DDL and the marker commit in one transaction. Digest mismatch, a gap inside the registered prefix, and an unknown version outside `{1..6}` stop the run and write nothing. A missing cross-schema dependency on steps 1–5 also fail-closes. That companion rule is the note on `AM-MIG-001` in the frozen file `docs/designs/v29-g0/vectors/am.json`. It is not a separate ID. Step 6's dependency is not evaluated while step 6 is unregistered.

**`AM-MIG-002`.** After step 5, `v29_obs` relations are exactly `event_projection`, `run_projection`, `outbox_messages`, and `projection_checkpoints`. Step 5 creates no function, no `session_bindings`, and no `requests`. SessionBinding and Request remain in `v29_cordis` from step 2. `v29_runtime` has no `INSERT`/`UPDATE`/`DELETE`/`TRUNCATE` on `v29_cordis.session_bindings` or `v29_cordis.requests`. `v29_obs` is not the event-sequence authority.

**`AM-SEARCHPATH-001`.** Every G1 `SECURITY DEFINER` function has a fixed `search_path` copied from the reference block, with no `public`. A session `SET search_path` does not change `proconfig` and does not inject. The proof runs on the stub bodies. The reference file is not loaded. The vector file does not pin the literal; G1 must not write one back into the manifest. "SECURITY DEFINER does not return a raw connection" is not this ID.

**`ES-CANON-001`.** `v29/contracts/envelope.py` follows design §5.2: UTF-8, object keys ordered by UTF-8 bytes, compact separators, safe integers only, one escape form, rejection of duplicate keys, floats, exponents, and lone surrogates. Repeated encodings match. A byte change changes the digest. `bytes_pinned` stays false. Do not invent sample bytes and call them the corpus.

**`ES-VERSION-001`.** Unknown field, `v` other than 1, or unknown method returns `error.code = invalid_args` and writes nothing. A missing method fail-closes. An unknown higher envelope version fail-closes. That branch stays a different ID from `AM-MIG-001`. Additive compatibility is a new optional field plus an envelope version bump, not a silent accept. Do not collapse branches that leave `expected.error_code` and `expected.disposition` null. The seam, V25 core digest, or Cordis schema mismatch branch fail-closes with no extra code name. If that branch reads the migration ledger, re-run it after `AM-MIG-001`. Do not block step 5 on it. Do not invent a pinned schema digest.

Envelope name: G1 implements `v29-exec-seam/v1` only. It does not create a `v29-obligation-api/v1` envelope. It does not add `invalid` to the seam disposition set `committed | replay | conflict | stale | unknown`.

### 5.3 Partial slices

| ID | G1 slice | stop before |
|---|---|---|
| `AM-CROSSLAYER-001` | Encode authority matrix §3 and the two §17.2.11 prohibitions (do not delete `settled → compensating`; do not auto-resend `send_uncertain`) as the single-writer table. G1 grants add no second writer for those facts. | LedgerPort, OwnerLedgerPort, ExternalObligationService, Cordis command executor, first-claim CAS, and behavioral no-resend. Passing `ES-UNKNOWN-001` or `OA-CLAIM-CAS-001` does not pass this ID. |
| `AM-ROLE-001` | No role inherits plugin or provider credentials. G1 tree and GRANTs contain no provider secret and no PG key or DSN. | The process environment of an external action, and child inheritance. |
| `AM-WRITER-001` | Outcome receipt, settle, intent/claim, boundary, and obligation state each have one granted writer. Adapter, reconciler, and operator are not granted table write. G1 modules do not write those receipts. | Live proof that settle does not write the receipt, that boundary contains no external IO, that the Cordis executor is the only effect writer, and that `event_allocator` assigns `global_seq` inside the write transaction. |
| `ES-CONFLICT-001` | Fixture port: same key, different payload, disposition `conflict`, zero writes, original receipt kept. Identity is principal plus `request_key`. | The same proof against a committed PostgreSQL receipt. |
| `ES-REPLAY-001` | Fixture port: same principal, key, and payload returns the original receipt, disposition `replay`, no second migration, `retry_count` 0, `external_io_count` 0. | Durable receipt replay. `OA-ADMIT-REPLAY-001` is a different crash window. |
| `ES-STALE-001` | Fixture port: old `expected_version` returns disposition `stale`, `error.code = stale_generation`, zero writes. This row is not `invalid_state`. | Generation CAS on a real obligation row. Do not use this ID to prove the illegal-state mapping. |
| `RR-003` | `test_evidence_store.py`: partial append, unreadable JSONL, and digest mismatch fail closed. Modes `0700`/`0600` and `O_EXCL` initial create. | Related dispatches unknown or quarantined. The gap is not classified not-sent. No dispatch is opened. |
| `TM-GATE-001` | `v29/runtime/gateway.py` does not spawn and does not call a provider. | "Send is a managed V25 action" and "start is local admission". |

Fixture slices for `ES-CONFLICT-001`, `ES-REPLAY-001`, and `ES-STALE-001` are executed. Their vector verdict is still not pass, because the manifest entries are not executable and the PostgreSQL half is G3. `bytes_pinned` stays false.

### 5.4 Gateless G1 hard-gate checks

These have no ID among the 48. Do not record them as a vector pass.

| check | file | proves | does not prove |
|---|---|---|---|
| artifact/evidence symlink and runtime-replacement refusal | `v29/tests/test_artifact_paths.py` | §13 hard-gate path refusal | `TM-PROC-002`, the G3 trusted-root matrix, or the G8 security matrix |
| install and import | `python -c "import v29, v29.cli, v29.migrations"` | the package imports | a gate |
| doctor | `python -m v29.cli doctor` | imports, freeze baseline, no DSN and no provider credential in the inspected environment | SQL apply, or a vector |
| session skeleton | `v29/tests/test_session.py` | `v29/runtime/session.py` imports and does not open a database connection or claim a six-verb success | `TM-CURSOR-001`, `OA-CANCEL-001` |

Owner question on the artifact-path test, left open: whether a later freeze should pin that test under `TM-PROC-002` or leave it gateless. G1 leaves it gateless.

### 5.5 Execution order

Run the 13 IDs below as checks. Do not execute a later-gate ID as a G1 result.

Group A has no database. Group B needs the scratch runner. They may proceed in parallel except for the optional `ES-VERSION-001` schema-digest re-run.

| step | ID | depends on | proves |
|---|---|---|---|
| A1 | `ES-CANON-001` | none | encoder rules, no golden bytes |
| A1 | `RR-003` | none | EvidenceStore port fail-closed only |
| A1 | `TM-GATE-001` | gateway module present | no direct spawn, no direct provider call |
| A2 | `ES-VERSION-001` | A1 `ES-CANON-001` | parser and closed method/field/version |
| A3 | `ES-STALE-001` | A2 | fixture `stale` / `stale_generation` |
| A3 | `ES-REPLAY-001` | A1 `ES-CANON-001` | fixture `replay` |
| A4 | `ES-CONFLICT-001` | A3 `ES-REPLAY-001` | fixture `conflict` |
| B1 | `AM-MIG-001` | runner | ledger fail-closed on the 1–5 prefix |
| B2 | `AM-MIG-002` | B1 | step 5 has no authoritative SessionBinding or Request |
| B3 | `AM-SEARCHPATH-001` | B2 | fixed `search_path` on stub bodies |
| B3 | `AM-ROLE-001` | B2 | static grant / no-secret slice |
| B3 | `AM-WRITER-001` | B2 | static single-writer slice |
| B4 | `AM-CROSSLAYER-001` | B3 `AM-WRITER-001` | matrix and grants; behavior not included |

After B1, re-run the `ES-VERSION-001` schema-digest branch only if that branch reads the ledger.

Suggested build order so the tests have a subject:

1. `v29/contracts/envelope.py`, `errors.py`, `identity.py`, then group A through `ES-VERSION-001`.
2. `v29/exec/seam.py` and `v29/tests/test_v25_port_conformance.py`, then the three fixture slices.
3. `v29/tests/test_evidence_store.py` with the `RR-003` slice. `v29/runtime/gateway.py` with the `TM-GATE-001` slice. `v29/tests/test_artifact_paths.py` with the gateless path check.
4. Executable SQL and `v29/migrations.py`, then group B.
5. CLI doctor and the import check. They do not replace B1.

### 5.6 Later-gate order (not a G1 schedule)

Kept so the 35 IDs have a home. G1 does not implement this list.

- G2: Cordis remainder of `AM-WRITER-001` and `AM-CROSSLAYER-001`; effect non-rewrite half of `OA-COMP-NOTSENT-001`.
- G3, in seam dispatch order: `ES-OUTCOME-001` and the live half of `AM-WRITER-001`; `ES-CLAIM-CAS-001` with `OA-CLAIM-CAS-001`; `ES-BOUNDARY-001` then `OA-CLAIMED-NO-BOUNDARY-001`; `OA-ADMIT-001` then `OA-ADMIT-REPLAY-001`; `OA-APPROVAL-001`, `OA-EXPIRY-001`, `OA-EXPIRY-002`, then the boundary half of `OA-COMP-NOTSENT-001`; `OA-VISIBILITY-001`; `ES-RETRY-001`, `ES-RETRY-002`, `ES-RETRY-003` (003 does not authorize a `send_uncertain` resend); `ES-UNKNOWN-001` and `TM-GATE-002`; `TM-PROC-001`, `TM-PROC-002`, `TM-PROC-003`, and the process half of `AM-ROLE-001`; the positive half of `TM-GATE-001`.
- G4: `TM-CURSOR-001`; `OA-CANCEL-001` after G3 `found` exists; session recheck of `OA-ADMIT-REPLAY-001` if the six verbs share that identity; the `TM-GATE-001` clause that start is local admission.
- G5 then G6: `TM-WASM-002`, then `TM-WASM-001`; G6 repeats `TM-WASM-001` on C17, Rust, and JS/TS. `TM-UID-001` may show "profile stays off" at G5 and does not pass there.
- G7: `TM-HOST-002` default-closed, then `TM-HOST-001`, and only then may host import open. `TM-UID-001` completes only after G7 results are not reported as a UID boundary.
- G8: `RR-001` after G3 claim/boundary rules; `RR-007` after `AM-MIG-002` and `TM-CURSOR-001`; `RR-002`, `RR-005`, `RR-006`, `TM-RESTORE-001`, `OA-RESTORE-001`; the quarantine remainder of `RR-003`; `RR-004` with `ES-UNKNOWN-001` already holding no-resend; crash residues already tagged G8 on the G3 IDs.

---

## 6. Migration runner

### 6.1 Process

`python -m v29.migrations accept` is the only apply entry. `python -m v29.cli doctor` does not connect and does not apply SQL. There is no flag, environment variable, or CLI switch that loads `docs/designs/v29-g0/sql/`.

Domain registrars do not import a driver and do not run alone. Only the orchestrator opens a connection.

### 6.2 Apply algorithm

Take `pg_advisory_xact_lock` on the constant bigint `829051001` inside the same transaction as the step. That constant is an orchestrator choice, not a freeze artifact.

Before any step, when `v29_migrations.schema_migrations` exists:

- a version outside `{1,2,3,4,5,6}` → `unknown_higher_version`, write nothing;
- a version `6` row while the wasm registrar is absent → `deferred_unregistered`, write nothing;
- a known registered row whose `digest` differs from the executable step digest → `digest_mismatch`, write nothing;
- the registered versions are not a prefix of `1..5` → `partial_marker`, write nothing;
- required objects for a marked version are absent, or objects for an unmarked registered version are already present → stop, write nothing. Do not insert a marker over dirty objects and do not drop objects to heal them.

Absence of version 6 after versions 1–5 is success, not `partial_marker`.

For the next missing registered version `N`:

1. Confirm version `N-1` is committed when `N > 1`.
2. Confirm the cross-schema dependency. Step 3 and later see schema `v29_cordis`. Step 5 sees role `v29_runtime` and does not create authoritative session tables in `v29_obs`. A missing dependency fail-closes and is not a new vector ID.
3. `BEGIN`.
4. `SET LOCAL lock_timeout = '5s'` and `SET LOCAL statement_timeout = '60s'`.
5. Execute the hashed buffer. The buffer contains no `BEGIN` and no `COMMIT`.
6. `INSERT INTO v29_migrations.schema_migrations (version, name, digest) VALUES (%s, %s, %s)` with bound parameters. `digest` is lowercase hex SHA-256 of that buffer. `applied_at` stays the column default.
7. `COMMIT`.
8. Re-read the row. A digest mismatch after commit stops the run. Do not retry and do not repair.

`external_io_count` for this runner is 0. `retry_count` is 0. One failed transaction fails the case.

Idempotent replay: a second `accept` on the same database, with the same five digests, applies zero SQL, leaves five rows, and exits 0.

### 6.3 Negative cases

Each case uses a fresh `initdb` unless it says it continues a database that just committed.

| case | setup | required result |
|---|---|---|
| happy path | empty database | 5 rows, versions 1–5, names exact, digests equal executable digests, `pgagent_wasm` schema absent, wasm roles from `0001` present and `NOLOGIN` |
| replay | second accept on the happy-path database | zero new rows, same digests, exit 0 |
| digest mismatch | happy path, then a different digest for version 1 | exit 1, no new row, versions 2–5 unchanged, no DDL |
| unknown higher version | insert version 7 with a well-formed digest | exit 1, the extra row remains, no other write |
| deferred marker | insert version 6 with a well-formed digest | exit 1, reason `deferred_unregistered`, no DDL |
| gap | delete the version 2 row after the happy path | exit 1, no insert, no DDL |
| marker without objects | delete a marked table after commit | exit 1, no replacement marker |
| objects without marker | test double executes the step buffer and aborts before the insert | rollback removes the objects and the row; a following accept retries cleanly |
| skip to step 3 | ask for version 3 on an empty database | exit 1 before executing step 3 SQL |
| apply step 6 | ask for version 6 with no wasm registrar | exit 1 before executing step 6 SQL, no DDL |
| reference sentinel | a stub body containing `v29 G0 contract reference only` | static failure before connect, exit 1 |
| symlink swap | replace an executable SQL path with a symlink, or a path that escapes the package root | refuse; execute only the buffer already hashed at load |

The abort-before-insert double is an in-process hook argument on the orchestrator call. The default is no hook. There is no environment variable that enables it. Production `accept` passes no hook.

---

## 7. Scratch PostgreSQL lifecycle

Acceptance uses a private PostgreSQL 18 cluster created by the runner. It does not use a developer database, a shared cluster, TCP, a password, or the repo's `pgembed` instance.

`0001` creates `NOLOGIN` group roles inside the migration transaction. `CREATE ROLE` is cluster-scoped, so a second database on the same cluster cannot replay role DDL. Each acceptance case gets its own `initdb`. Replay is a second run against the same database after the marker commit. The runner does not catch `duplicate_object` and does not rewrite role DDL into idempotent `DO` blocks.

### 7.1 Case setup

1. Create a mode-`0700` directory under `v29/.scratch/pg/<run_id>`. This is a database directory, not a git worktree. Do not create a git worktree for it, including under `/tmp`, `/private/tmp`, `/var/tmp`, or `$TMPDIR`.
2. `initdb -D <scratch>/data -U v29_bootstrap --auth-local=trust --auth-host=reject --no-instructions`.
3. Start `postgres` with `listen_addresses=''`, a unix socket inside the scratch directory, and a free port chosen by the runner. Do not use 5432. Do not pass a password.
4. `createdb` of `v29_g1_` plus random hex. The database name is not a frozen contract.
5. Connect as `v29_bootstrap` through the unix socket. Reject any DSN that contains `host`, `hostaddr`, a comma, a `service=` file, or a password.
6. Record `server_version` and `server_version_num`. Major must be 18 (`180000`–`189999`). Any other major is `not_run` for the live half, exit 2, and the runner does not apply SQL. Full version text is stored. Exact 18.4 is the G5 executor pin. G1 records the patch and does not fail a different 18.x solely for that pin.
7. Apply the case.
8. Write the receipt to a mode-`0600` file under `v29/.scratch/receipts/`, then `pg_ctl -m immediate` and delete the data directory in `finally`. The receipt must not contain the socket path, the data directory path, the DSN, or the port.

`v29_bootstrap` exists only inside that scratch cluster. It is the DDL superuser required to `CREATE ROLE` and to `AUTHORIZATION` other roles. The reference does not grant `v29_migration_admin` membership in the other roles, so `SET ROLE v29_migration_admin` cannot perform those owner assignments. Business commands never use this login. The receipt field is `apply_principal: "scratch_superuser"`.

`v29/.scratch/` is untracked runtime output. Committing it is prohibited. If a crash leaves the directory behind, delete the data directory before any `git add`. Do not add a `.gitignore` line to hide it; that file is outside §13.3.

---

## 8. Static and live validation

Static checks never connect. A static failure skips live checks and is `fail_red`, exit 1. A missing PostgreSQL 18 binary is `not_run`, exit 2, and is not a pass. Pytest must not convert a missing server into a skip that still exits 0.

### 8.1 Static

| check | pass condition |
|---|---|
| Freeze baseline | `python3 docs/designs/v29-g0/validate_g0_artifacts.py` with no `--write-summary` exits 0 and stdout contains `overall_status=pass`. Also recompute the freeze-index digest, the validator digest, and the validation-summary digest in §2. |
| Reference shape | On the untouched reference files: 6 files, one `BEGIN`/`COMMIT` each, zero functions inside `0001`–`0006`, zero `CREATE OR REPLACE`, 34 `CREATE FUNCTION` blocks = 32 public + 2 helpers, fixed non-empty `search_path` without `public`, helper grants absent, public grants present. |
| Executable equivalence | For each of steps 1–5, the multiset of `CREATE SCHEMA`, `CREATE ROLE`, `CREATE TABLE`, `CREATE INDEX`, constraint names, `OWNER TO`, `GRANT`, and `REVOKE` in the executable body equals the reference body between `BEGIN` and `COMMIT`, plus exactly the spliced functions for that step. Step 6 is hashed against the freeze index and is not executed. |
| Stub shape | 34 executable bodies match the `v29.g1.not_implemented` template. None contain `v29 G0 contract reference only` or `$v29_ref$`. |
| Step 5 | Relations in `v29_obs` are exactly the four reference tables. No `session_bindings`, no `requests`, no function. |
| Step 6 absent | No executable buffer named `0006_wasm`. No `CREATE SCHEMA pgagent_wasm` in G1 SQL. |
| Forbidden shapes | The derivation rejects in §9. |
| Path hygiene | `schema_v1.sql` realpaths stay inside `v29/cordis/` and `v29/exec/`. The step-5 constant is read from `v29/migrations.py`. The hashed buffer is the executed buffer. Symlinks are refused. |
| Secret scan | Executable SQL and receipt text contain no password, DSN, `Authorization` header, prompt, or key material. |
| Single loader | `psycopg2` is imported only by `v29/migrations.py`. No execute path contains the string `docs/designs/v29-g0/sql`. |

`validate_g0_artifacts.py --write-summary` is prohibited. It would rewrite `validation-summary.json` and move the signoff companion digest.

### 8.2 Live

| check | pass condition |
|---|---|
| Version | `server_version_num` major 18. Receipt stores the full version string. |
| Apply | Happy path commits five markers. `pg_get_functiondef` for all 34 functions contains `v29.g1.not_implemented` and does not contain the reference sentinel. Schema `pgagent_wasm` is absent. |
| Catalog | Live relations, owners, constraints, and indexes equal the executable inventory for steps 1–5. |
| Privileges | Live grants equal the reference `GRANT`/`REVOKE` set for those steps. `v29_runtime` has no `INSERT`/`UPDATE`/`DELETE`/`TRUNCATE` on `v29_cordis.session_bindings` or `v29_cordis.requests`. |
| `proconfig` | Every function's `proconfig` contains the reference `search_path` and does not contain `public`. A session `SET search_path = public` by `v29_runtime` does not change `proconfig`. |
| Stub call | As each granted role, call one function from that step. Expect SQLSTATE `P0001` and message prefix `v29.g1.not_implemented:`. A successful business envelope is not a G1 requirement. |
| Roles | All `v29_*` roles from `0001` are `NOLOGIN`. No role password is stored. |
| Ledger negatives | §6.3. |
| Replay | Second accept is a no-op. |
| No second authority | `v29_session` is absent. `v29_obs` is not the event-sequence authority. No permit object and no `FakeLedger` object. No `v29_exec` foreign key to Cordis effect, run, episode, or fiber. |

A stub call proves the frozen surface was installed. It does not prove `AM-WRITER-001` or `AM-CROSSLAYER-001`.

---

## 9. Executable migration policy

G0 SQL is a contract reference. Each migration file says it is not an executable G1 migration. `security_definer_api.sql` bodies raise `v29 G0 contract reference only`. Derivation is a checked-in authoring step plus the static checks in §8. It is not an apply-time loader.

### 9.1 Derivation

1. Recompute SHA-256 of each freeze-indexed reference file from the freeze index. Stop if any byte differs from the approved baseline.
2. For `0001`–`0005`, take the SQL strictly between the single `BEGIN;` and the single `COMMIT;`. Keep DDL, comments attached to objects, grants, revokes, owners, and the `event_allocator` seed insert. Drop `BEGIN` and `COMMIT`. Do not do this for `0006` in G1.
3. Parse `security_definer_api.sql` into the 34 `CREATE FUNCTION` blocks. Preserve, verbatim, the signature `(request_canonical bytea) RETURNS bytea`, `LANGUAGE plpgsql`, `SECURITY DEFINER`, `SET search_path`, `ALTER FUNCTION ... OWNER`, `COMMENT ON FUNCTION`, `REVOKE ALL ... FROM PUBLIC`, and every `GRANT EXECUTE`.
4. Replace only the function body:

```sql
BEGIN
  RAISE EXCEPTION 'v29.g1.not_implemented: %', '<schema.function>'
    USING ERRCODE = 'P0001';
END;
```

   The body contains no reference sentinel, no `$v29_ref$`, and no statement other than that `RAISE`. Dollar-quote tag: `$v29_g1$`.
5. Append each rewritten block to the step in §9.2.
6. Do not insert `schema_migrations` inside the SQL. The orchestrator inserts it in the same transaction. The digest is not hard-coded in the SQL file.
7. Run §8.1 before any database is created. A failed check does not connect.

Section delimiters, including around the step-5 Python constant:

```text
-- v29-migration-step: 0001_cordis_base
<executable body>
-- v29-migration-step-end: 0001_cordis_base
```

The digest preimage is the interior bytes, UTF-8, with one trailing newline, excluding the delimiter lines. That same buffer is what the server executes. The runner does not read the file a second time between hashing and execution.

### 9.2 Function binding

31 functions carry an `Installed by migration` comment. Three do not. This plan binds the three by table availability. It does not edit the reference to add the comment.

| function | step | why |
|---|---:|---|
| `v29_cordis.approval_issue`, `approval_get`, `approval_revoke` | 1 | comment says `0001` |
| six `v29_cordis.session_*` and six operator verbs `run_reconcile`, `run_compensate`, `run_cancel`, `barrier_resolve`, `request_resolve`, `debt_resolve` | 2 | comment says `0002` |
| `v29_cordis.allocate_event_global_seq` | 2 | untagged internal helper; event tables are created in `0002_cordis_lifecycle.sql`; no `GRANT EXECUTE` |
| 16 `v29_exec.obligation_*` entrypoints including `obligation_get` and `obligation_reconcile_orphan` | 3 | comment says `0003` |
| `v29_exec.operator_obligation_reconcile` | 3 | untagged; obligation tables arrive in `0003`; `GRANT EXECUTE` to `v29_operator`; owner `v29_obligation_service` |
| `v29_exec.restore_epoch_record_check` | 4 | untagged internal helper; `restore_epochs` and `restore_epoch_checks` are created in `0004_exec_runtime.sql`; no `GRANT EXECUTE` |

That is 34 functions: 3 + 13 + 17 + 1. Steps 5 and 6 contain zero `CREATE FUNCTION`. Step 6 is not executable at G1. Owners, `search_path` literals, and grants are copied from the reference block, including multi-schema paths such as `v29_exec, v29_cordis, pg_catalog`. A path containing `public` fails the static check.

`AM-SEARCHPATH-001` says the vector file does not pin the literal. The SQL artifact does. G1 preserves the artifact literal and does not store a new literal in the vector digest.

### 9.3 Why stubs

§13's G1 bar is install, adapter shape, failure semantics, and symlink/runtime-replacement refusal. Session success is G4. Cordis lifecycle is G2. LedgerPort behavior is G3. Full function bodies would move those gates into G1.

The conforming G1 implementation is the frozen surface plus the versioned fail-closed error. Later behavior is a new migration version, authored under a later gate, after OG-ORDER is decided. G1 does not `CREATE OR REPLACE` inside versions 1–5. Scratch databases are destroyed, so the executable bytes can still be edited until the first accepted receipt. After `pass_green`, changing those bytes is a new version, not a silent rewrite, because the ledger digest would stop matching. G1 itself has no version greater than 5 to spend on that rewrite.

### 9.4 Derivation rejects

The authoring step and the runner both reject:

- `psql -f` or `\i` of anything under `docs/designs/v29-g0/sql/`;
- executing a reference file, including after stripping only the warning header;
- a function body that still contains the reference sentinel;
- `CREATE OR REPLACE`;
- `CREATE SCHEMA v29_session`;
- `CREATE SCHEMA pgagent_wasm` or any other `0006` object in a G1 buffer;
- a `FakeLedger` table, type, or function;
- a SQL object whose name matches the validator's permit-object rule;
- a foreign key from a `v29_exec` table to `v29_cordis.effects`, `runs`, `episodes`, or `fibers`;
- `GRANT EXECUTE` on either internal helper;
- a public entrypoint with zero `GRANT EXECUTE`;
- an extra or missing table relative to the reference body of steps 1–5;
- step 5 text that creates `session_bindings` or `requests`, or any function;
- a hardcoded digest inside the SQL file.

---

## 10. Receipt and coverage schema

Freeze §5 schema v0 stays the envelope. `v` remains `1`. The v0 keys remain required. G1 adds a closed set of fields. `additionalProperties` is false. The normative text is this section. The implementation copies it into `docs/reviews/v29-g1-conformance.md` and checks it in `v29/tests/test_contracts.py`. No new JSON Schema package and no new freeze-inventory path.

`deviations` stays a string array so the v0 type does not change. Effects live in `deviation_effects`.

File mode `0600`. The document must not contain a DSN, password, port, socket path, data directory, `Authorization` value, prompt, model content, reasoning, or key. `dsn_recorded` is the constant `false`. A secret-scan failure is `fail_red` even if SQL succeeded.

Canonical JSON for the digest matches `ES-CANON-001` and design §5.2: UTF-8, object keys sorted by UTF-8 bytes, separators `,` and `:`, no insignificant whitespace. Unicode code-point order is not the rule. ASCII keys, which this schema uses, sort the same either way. The checker still implements UTF-8 byte order.

`receipt_digest` is SHA-256 over ASCII `v29.g1.receipt.v1`, a NUL byte, and canonical JSON of the document without `receipt_digest`. `coverage_digest` uses domain `v29.g1.coverage.v1` the same way, over the document without `coverage_digest`.

### 10.1 Receipt shape

The JSON below is a shape. It is not a receipt from a run. Digests of executable SQL do not exist until that SQL is written.

```json
{
  "schema_id": "v29-g1-receipt-v1",
  "v": 1,
  "gate": "G1",
  "run_id": "uuid",
  "started_at": "rfc3339",
  "finished_at": "rfc3339",
  "command": ["uv", "run", "--frozen", "python", "-m", "v29.migrations", "accept"],
  "verdict": "pass_green",
  "vectors": {
    "total": 48,
    "pass": 0,
    "fail": 0,
    "missing": 0,
    "not_applicable": 0,
    "g1_in_scope": 5,
    "g1_partial": 8,
    "later_gate": 35,
    "static_only": 0,
    "live": 0,
    "pending_mapping": 0
  },
  "external_io_count": 0,
  "retry_count": 0,
  "artifact_digests": {"relative/path": "sha256"},
  "receipt_digest": "sha256",
  "freeze_baseline": {
    "freeze_index_path": "docs/reviews/v29-g0-reference-freeze.md",
    "freeze_index_sha256": "190879b48d6c95f15711fad34b5dc4ae2d94469b9d0472614994fc86d2fb0f4c",
    "validator_sha256": "130c985e2d23fe5d207df8d08377fae9a96dd3220cc4f92bd2040df92eb289fd",
    "validation_summary_sha256": "e95948eaa8a7a6f91dd5c960a3f82953d1c46e014e444da978c8f1bb46a1daf1",
    "inventory_match": true,
    "accepted_open_deviations": ["D2", "D4", "D5", "D6", "D7", "D8", "D9", "D10"]
  },
  "postgres": {
    "server_version": "PostgreSQL 18.x",
    "server_version_num": 180000,
    "major_ok": true,
    "connection": "unix_socket_scratch",
    "database_name_prefix": "v29_g1_",
    "apply_principal": "scratch_superuser",
    "dsn_recorded": false,
    "scratch_destroyed": true
  },
  "migrations": {
    "order": [
      "0001_cordis_base",
      "0002_cordis_lifecycle",
      "0003_exec_base",
      "0004_exec_runtime",
      "0005_runtime_projection",
      "0006_wasm"
    ],
    "applied_versions": [1, 2, 3, 4, 5],
    "deferred_steps": ["0006_wasm"],
    "six_step_chain_complete": false,
    "loaded_reference_as_is": false,
    "begin_commit_owned_by_runner": true,
    "ledger_rows": 5,
    "unknown_higher_version": false,
    "partial_marker": false,
    "digest_mismatch": false,
    "steps": [
      {
        "version": 5,
        "name": "0005_runtime_projection",
        "reference_path": "docs/designs/v29-g0/sql/0005_runtime_projection.sql",
        "reference_sha256": "6079a7d538b829ef2f2d3a14fdc5ad8b6e6af649641e5ffedf416045e6bf5d1e",
        "executable_path": "v29/migrations.py#0005_runtime_projection",
        "executable_sha256": "sha256-of-executed-buffer",
        "marker_digest": "same-as-executable_sha256",
        "marker_matches_executable": true,
        "function_body_policy": "none",
        "applied": "applied",
        "catalog_check": "pass"
      }
    ]
  },
  "static_checks": {
    "g0_validate_g0_artifacts": "pass",
    "executable_derivation": "pass",
    "forbidden_shapes": "pass",
    "symlink_escape": "pass"
  },
  "live_checks": {
    "parse_and_apply": "pass",
    "replay_idempotent": "pass",
    "am_mig_001": "pass",
    "am_mig_002": "pass",
    "search_path_proconfig": "pass",
    "stub_not_reference_sentinel": "pass"
  },
  "deviations": ["D2", "D4", "D5", "D6", "D7", "D8", "D9", "D10"],
  "deviation_effects": [
    {"id": "D2", "g1_effect": "non_blocking_for_skeleton", "blocks_vector_pass": true}
  ],
  "notes": "Skeleton checks only. vectors.pass is 0 because every manifest entry is executable:false. pass_green is not a G1 gate signature and does not satisfy freeze §4 closed-vector pass."
}
```

`applied` is `applied`, `replayed`, `deferred`, or `failed`. Version 6 on a G1 happy path is `deferred`. `catalog_check` and the check enums are `pass`, `fail`, or `not_run`. `verdict` is `pass_green`, `fail_red`, or `not_run`.

`pass_green` requires every static check `pass`, every live check `pass`, `inventory_match` true, `loaded_reference_as_is` false, `six_step_chain_complete` false, five marker rows on the happy path, `external_io_count` 0, `retry_count` 0, `vectors.pass` 0, `vectors.total` 48, and a coverage document whose blocking **checks** passed. `vectors.pass` counts only IDs whose manifest `executable` is true. A runner that marks an `executable: false` ID as `vectors.pass` is `fail_red`. A checker that requires `vectors.pass > 0` before `pass_green` is wrong under D2.

`live_checks.am_mig_001: pass` means the scratch negative cases passed. It does not move `AM-MIG-001` into `vectors.pass`.

`artifact_digests` includes the executable SQL files, `v29/migrations.py`, and the schema text committed in the G1 conformance note. It does not rewrite G0 files.

### 10.2 Coverage shape

```json
{
  "schema_id": "v29-g1-coverage-v1",
  "v": 1,
  "gate": "G1",
  "verdict": "checks_recorded",
  "vector_execution": "not_run",
  "source_manifest_sha256": "84672c2138ea5045795380cb7731136a02e89e43ed8e94eed1a95cfb170fa2fb",
  "mapping_draft_sha256": "2075b8c2a64904800cea6eacaa88631c59cbcf336914e65bea14577e5950fc4f",
  "rows": [
    {
      "vector_id": "AM-MIG-001",
      "class": "g1_in_scope",
      "manifest_future_gates": ["G1"],
      "evidence": "live_negative_scratch",
      "check_result": "pass",
      "vector_result": "not_run",
      "blocking_for_g1_check": true
    }
  ],
  "g1_in_scope": ["AM-MIG-001", "AM-MIG-002", "AM-SEARCHPATH-001", "ES-CANON-001", "ES-VERSION-001"],
  "g1_partial": ["AM-CROSSLAYER-001", "AM-ROLE-001", "AM-WRITER-001", "ES-CONFLICT-001", "ES-REPLAY-001", "ES-STALE-001", "RR-003", "TM-GATE-001"],
  "later_gate": [],
  "covered": [],
  "missing": [],
  "not_applicable": [],
  "static_only": [],
  "pending_mapping": [],
  "coverage_digest": "sha256"
}
```

The `later_gate` array in a real document lists the 35 IDs from §5.1. The snippet leaves it empty only to keep the example short. A document with an empty `later_gate` array is invalid.

Partition rule: the arrays `g1_in_scope`, `g1_partial`, `later_gate`, `covered`, `missing`, `not_applicable`, `static_only`, and `pending_mapping` contain each of the 48 IDs exactly once. For this plan the last five of those arrays are empty, and the first three hold 5, 8, and 35. `covered` stays empty so it is not read as a vector pass. `static_only` stays empty so the eight partials, some of which are executed fixtures, are not mislabeled as static-only. Their class lives in `g1_partial`, and each row's `evidence` says whether the slice was `static_grant`, `static_source`, `fixture_port`, or `port_fail_closed`.

`class` is `g1_in_scope`, `g1_partial`, or `later_gate`. `check_result` is `pass`, `fail`, or `not_run`. `vector_result` stays `not_run` while `executable` is false.

`verdict` is:

| value | when |
|---|---|
| `incomplete` | `missing` or `pending_mapping` is non-empty, or any `blocking_for_g1_check` row has `check_result` `not_run` |
| `fail` | any blocking check is `fail` |
| `checks_recorded` | every blocking check is `pass` and `vector_execution` is `not_run` |

Do not use `complete` for a G1 coverage document. `complete` would be read as vector closure. Freeze §4's command frame still says closed vectors pass. D2 says they cannot. `checks_recorded` is the honest name.

`source_manifest_sha256` is the freeze digest of `manifest.json`. `mapping_draft_sha256` is the provenance constant `2075b8c2a64904800cea6eacaa88631c59cbcf336914e65bea14577e5950fc4f` from the table at the top of this plan. Copy that constant. Do not open `prompt-exports/` to fill it, and do not treat a missing local note as a check failure.

---

## 11. Acceptance commands

Run from the repository root after G1 code exists. None of these commands have been run for this plan. Exit 0 is pass for that command, exit 1 is `fail_red`, exit 2 is `not_run` (PostgreSQL 18 unavailable, or doctor/import not yet meaningful only where §7 says so). A static failure is exit 1, not exit 2.

Freeze §4 names the minimum G1 command shape: `uv run python v29/tests/test_contracts.py` plus a migration conformance runner. This plan keeps those entry points and adds `--frozen` plus the other §13.3 tests. `--frozen` is a tightening. The freeze text does not require the flag. Both layers are required.

```bash
python3 docs/designs/v29-g0/validate_g0_artifacts.py
```

No `--write-summary`. Expected stdout contains `overall_status=pass`. This is the freeze-baseline precondition, not a G1 pass.

```bash
uv sync --frozen
uv run --frozen python -c "import v29, v29.cli, v29.migrations"
uv run --frozen python -m v29.cli doctor
```

`doctor` exits 0 only when imports succeed, the freeze baseline matches, and the process environment it inspects contains no PostgreSQL DSN and no provider credential. It does not connect and does not apply SQL. A dirty freeze digest is exit 1. It does not print secret values. Unset `DATABASE_URL`, `PG*`, and provider keys in the acceptance environment before invoking it.

```bash
uv run --frozen python v29/tests/test_contracts.py
uv run --frozen python v29/tests/test_seam.py
uv run --frozen python v29/tests/test_session.py
uv run --frozen python v29/tests/test_v25_port_conformance.py
uv run --frozen python v29/tests/test_evidence_store.py
uv run --frozen python v29/tests/test_artifact_paths.py
```

| test | must do | must not do |
|---|---|---|
| `test_contracts.py` | Check identity, receipt, and envelope rules. Validate one fixture receipt and one fixture coverage document against §10. Call `accept` when PostgreSQL 18 is present. Exit 2 when it is absent. | Count a manifest ID in `vectors.pass`. Skip-as-success when PostgreSQL is missing. |
| `test_seam.py` | Run `ES-CANON-001`, `ES-VERSION-001`, and the fixture slices for replay, conflict, and stale. | Invent golden bytes. Add disposition `invalid`. |
| `test_session.py` | Import the session skeleton and assert it does not open a database connection. | Claim a six-verb success or pull `TM-CURSOR-001` / `OA-*` into G1. |
| `test_v25_port_conformance.py` | Compare adapter shape and failure semantics to the frozen seam and to V25's existing public contract, on a fixture port. | Copy `v25/**` or construct a production LedgerPort. |
| `test_evidence_store.py` | Partial append, unreadable JSONL, digest mismatch, modes, `O_EXCL`. | Open a dispatch or receipt the quarantine half of `RR-003`. |
| `test_artifact_paths.py` | Refuse artifact/evidence symlink and runtime replacement. | Select the G3 trusted-root matrix or mark `TM-PROC-002` passed. |

```bash
uv run --frozen python -m v29.migrations accept
```

This is the migration conformance runner. It performs §6, §7, and §8, writes the mode-`0600` receipt and coverage files, and exits 0, 1, or 2. It does not rewrite G0 files.

Aggregate, after `uv sync --frozen`:

```bash
python3 docs/designs/v29-g0/validate_g0_artifacts.py \
&& uv run --frozen python -m v29.cli doctor \
&& uv run --frozen python v29/tests/test_contracts.py \
&& uv run --frozen python v29/tests/test_seam.py \
&& uv run --frozen python v29/tests/test_session.py \
&& uv run --frozen python v29/tests/test_v25_port_conformance.py \
&& uv run --frozen python v29/tests/test_evidence_store.py \
&& uv run --frozen python v29/tests/test_artifact_paths.py \
&& uv run --frozen python -m v29.migrations accept
```

A green aggregate means the skeleton command set is eligible for `docs/reviews/v29-g1-conformance.md`. The note states counts, verdicts, and receipt SHA-256. It states that freeze §4's closed-vector sentence is not met. It does not say the G1 gate passed. It does not say G2–G8 ran. It does not close D2, D4, D5, D6, D7, D8, D9, or D10. It does not mean contract vectors executed.

---

## 12. Deviation handling

Owner Decision A accepted D2, D4, D5, D6, D7, D8, D9, and D10 as technically open. G1 must not mark them closed in the G0 ledger. The new `docs/reviews/v29-g1-deviation-ledger.md` records the G1 slice and points back at the G0 ledger and the signoff. It does not edit either.

D1 is `closed_by_approval` in the signoff package. D3 is `closed_artifact` only: the reference SQL exists and is digested. D3 is not execution evidence. G1 live apply produces execution evidence for the derived steps 1–5, not for the reference files and not for `0006`.

| id | G0 state | G1 blocking? | G1 consequence |
|---|---|---|---|
| D2 | `open_partially_reduced` | non-blocking for the skeleton command set; blocking for any vector-pass claim | Machine-readable contract vectors exist. Executable fixtures, a runner manifest, and `ES-CANON-001` golden bytes do not. Migration accept and port-shape tests may pass. `vectors.pass` stays 0. Do not edit `manifest.json`. `owner_signed` stays false, `runner` stays null, `executable` stays false. |
| D4 | open | non-blocking for migration and schema; blocking for vendoring or executing V25 source | G1 does not copy `v25/**` and does not add a production adapter. Port conformance uses `test_v25_port_conformance.py`. A missing per-file vendored digest means G1 cannot vendor. |
| D5 | open | non-blocking while bytes match the approved baseline; blocking on any drift | The approved baseline is the working-tree digest set, not a git commit. The runner compares current bytes to the freeze index and the two signoff companion digests. It does not rehash and adopt a new baseline. Drift is `fail_red`. HEAD equality is not the check. |
| D6 | open | non-blocking | JS/TS zero-import is a G6 risk. G1 does not add a jco or toolchain task, does not treat C/C++ as a substitute, and does not apply `0006`. The receipt lists D6 under the later-gate effect. |
| D7 | open | non-blocking | W9 COMMIT-in-flight stays evidence, not a theorem. G1 may create the `0004` restore tables and the `restore_epoch_record_check` stub. It must not claim a restore or crash theorem. All `RR-*` IDs stay out of `vectors.pass`. The `RR-003` port slice does not close D7. |
| D8 | open | non-blocking | G3 platform, owner/child UID, and trusted-root choice stay unselected. G1 symlink and runtime-replacement refusals are the §13 hard gate only. They do not freeze a trusted root and do not pass `TM-PROC-002`. |
| D9 | open | blocking for G1 closeout until the §10 schemas validate inside `test_contracts.py`; non-blocking for G2–G8 | G1 specifies and checks the G1 receipt and coverage documents. That does not expand G2–G8 schemas and does not close D9. The G1 ledger says `D9 open, G1 slice specified`. |
| D10 | `open_reduced` | blocking for the live G1 half | Static `validate_g0_artifacts.py` remains a precondition. G1 adds live parse and execution of executable steps 1–5 and the ledger negatives. A static-only result is `not_run` or `fail_red`, never `pass_green`. D10 stays open for every gate this run did not execute, including `0006` and G2–G8. |

`deviation_effects` uses `non_blocking_for_skeleton` or `blocking_for_live_half` or `blocking_for_vector_pass`, matching the table. D2 has both non-blocking for the skeleton and `blocks_vector_pass: true`.

---

## 13. Freeze-change control

Approved baseline, unchanged by this plan:

- Freeze index `docs/reviews/v29-g0-reference-freeze.md`, SHA-256 `190879b48d6c95f15711fad34b5dc4ae2d94469b9d0472614994fc86d2fb0f4c`. The index is not a member of the 25-artifact inventory.
- The 25 artifacts in freeze §1.3.
- Signoff Decision A. Indexed artifacts were not modified by the approval.
- Vector IDs and their digests. `executable: false`, `runner: null`, `harness_input.status: not_executable`.

G1 reads that baseline. G1 does not amend it.

The indexed freeze file still says the candidate cannot be signed, and the indexed deviation ledger still lists D1 as open. The non-indexed signoff records Decision A and `D1 = closed_by_approval`. G1 trusts the signoff for the owner decision and trusts the indexed bytes for digests. G1 does not edit either file to make the prose match. That edit would move the approved baseline. See §18.

### 13.1 If a real conflict requires a freeze change

Stop. Do not edit indexed files as part of G1 implementation. An owner action has to amend the signed set, recompute digests on an explicit baseline, and record the new baseline before G1 trusts it. D5 says the current baseline is a working tree, so a quiet rehash is drift, not a fix.

Placing `0005` or `0006` in a new file, or pulling `v29/runtime/schema_v1.sql` or `v29/wasm/**` forward into G1, is a freeze path amendment. This plan does not start that procedure.

---

## 14. Implementation phases

Each phase stops on red. A later phase does not start by weakening an earlier check. No phase is a gate signature.

| phase | work | done when |
|---|---|---|
| P0 | Read this plan. Confirm OG-0005's adopted rule. Do not create `v29/` until the implementer is following §3.2 rather than the rejected 1–6 placement in §3.4. | The work tree still has no `v29/` package, or the first files already match §4. |
| P1 | `v29/contracts/{identity,errors,envelope}.py` and `test_seam.py` through `ES-CANON-001` and `ES-VERSION-001`. | Those two checks run with no database. `vectors.pass` stays 0. No golden bytes are added to `docs/designs/v29-g0/`. |
| P2 | `v29/exec/seam.py`, `test_v25_port_conformance.py`, fixture slices for stale, replay, and conflict. | The three slices return the required dispositions and write nothing. They are not vector passes. |
| P3 | `test_evidence_store.py`, `v29/runtime/gateway.py`, `test_artifact_paths.py`. | `RR-003` port slice and the gateway static slice run. The path test refuses symlink and runtime replacement and names no vector ID. |
| P4 | Derive steps 1–4 into the two `schema_v1.sql` files. Embed step 5 in `v29/migrations.py`. Splice the 34 stubs per §9.2. Static equivalence only. | §8.1 passes. No database has been created. Step 6 has no executable buffer. |
| P5 | Scratch lifecycle and `accept`, including §6.3. | Happy path leaves 5 rows. Version 6 is deferred. Version 7 fail-closes. Reference SQL is not loaded. |
| P6 | `v29/cli.py doctor`, session skeleton test, README. | Doctor does not connect. Session test does not claim a verb success. |
| P7 | Run the §11 aggregate. Write the three `docs/reviews/v29-g1-*` files from the receipt: verdict, counts, receipt SHA-256, deviation slice. | The note says the skeleton command set result. It does not say the G1 gate passed. If PostgreSQL 18 is missing, the live half is `not_run`, exit 2, and the note says that. |

`v29/cordis/ports.py` and `v29/exec/obligation.py` land with the modules that need their types. They stay skeletons. They do not open connections.

---

## 15. Evidence artifacts

| artifact | mode | committed? | contents |
|---|---|---|---|
| `v29/.scratch/pg/<run_id>/` | `0700` directory | no | cluster data; deleted in `finally` |
| `v29/.scratch/receipts/<run_id>.json` | `0600` | no | receipt document |
| `v29/.scratch/receipts/<run_id>.coverage.json` | `0600` | no | coverage document |
| `docs/reviews/v29-g1-conformance.md` | normal | yes, at P7 | verdict, counts, command list, receipt SHA-256, explicit non-pass of the gate |
| `docs/reviews/v29-g1-conformance-matrix.md` | normal | yes, at P7 | the 48 rows plus the gateless checks |
| `docs/reviews/v29-g1-deviation-ledger.md` | normal | yes, at P7 | D2, D4–D10 slices; pointers to the G0 ledger and the signoff |
| `v29/README.md` | normal | yes | how to run §11, and the statement that a green aggregate is not a gate pass |

Public evidence contains status, counts, and hashes. It omits DSN, password, socket path, port, prompt, content, reasoning, and keys.

Until P7 has actually run, those review files either do not exist or say `not_run`. This plan does not create them.

---

## 16. Owner and user decision gates

| id | when | adopted default | stop condition |
|---|---|---|---|
| OG-0005 | before the first `v29/` migration file is written | §3.2: apply versions 1–5; embed `0005` in `v29/migrations.py`; do not apply `0006`; do not put either step in `v29/exec/schema_v1.sql` | The owner rejects the default in writing. Implementation stops. The fallback is a freeze-path amendment, not the rejected 1–6 placement in §3.4. |
| OG-ORDER | before G2 adds `schema_v2` as a ledger version | G1 refuses versions outside 1–6 and does not apply version 6. G2's version number is undecided. | G1 must not invent version 7, must not reuse version 6 for Cordis, and must not apply `0006` to keep integers contiguous. The owner chooses, before G2 SQL is applied: amend the boundary so `0006` exists first, or amend the numbering rule. |
| OG-STUB | before replacing a stub body with business SQL | versions 1–5 keep `v29.g1.not_implemented` | Full bodies require a new plan that re-scopes §13. They are not a silent G1 edit. |
| OG-PATH-ID | any time someone wants `test_artifact_paths.py` to satisfy `TM-PROC-002` | the test stays gateless | A vector rename or retarget is a freeze change. |
| OG-GOLDEN | any time someone wants `ES-CANON-001` byte fixtures | `bytes_pinned` stays false; no corpus bytes are invented | Pinning bytes is a freeze change under D2. |

OG-0005's default is the implementation rule of this plan. Silence does not authorize the rejected 1–6 placement. An owner veto stops the work. An owner who accepts the default, or who directs an implementer to follow this plan, unblocks P1–P7.

The three untagged functions are not a gate. §9.2 binds them from table availability. Do not edit the reference comments.

PostgreSQL 18 availability is not a gate to rewrite. Missing binaries yield `not_run`, exit 2.

---

## 17. Carried conflicts

These conflicts are part of this plan. §3.2 resolves item 3. The others stay open and must not be "fixed" inside G1 by editing frozen contracts.

1. **`ES-CANON-001` has no golden bytes.** Class stays G1 in-scope. The check is the encoder rules. Inventing bytes would break the manifest rule against invented fixtures.
2. **`AM-SEARCHPATH-001` has no pinned vector literal.** Class stays G1 in-scope. Executable SQL copies the reference literal. The vector digest is not updated.
3. **`AM-MIG-002` versus the §13.3 file list.** Resolved here by §3.2 without a freeze change. `0005` bytes live in `v29/migrations.py`. `0006` is not applied.
4. **`RR-003` advisory gates are G8 only.** Design §8.5 still requires the G1 EvidenceStore port re-check. Class stays partial. G1 does not receipt the dispatch/quarantine assertions.
5. **`TM-GATE-001` advisory gates are G3 and G4.** §13.3 still creates `v29/runtime/gateway.py` at G1. Class stays partial.
6. **`AM-WRITER-001` advisory gates omit G2.** The assertions name the Cordis command executor. G2 stays in the remainder. The ID is not split.
7. **`AM-CROSSLAYER-001` behavioral lines duplicate later IDs.** G1 checks the matrix and grants. It does not run `ES-UNKNOWN-001` or `OA-CLAIM-CAS-001`.
8. **Symlink and runtime replacement have no vector ID for the G1 surface.** `TM-PROC-002` stays later-gate. `test_artifact_paths.py` stays gateless. OG-PATH-ID tracks any later pin.
9. **Credential stripping and executable mode.** `TM-PROC-003` and `TM-PROC-002` stay G3 by their scenarios. G8 may re-run them. That does not make them G1. `AM-ROLE-001` carries the static secret slice.
10. **`OA-DISPOSITION-INVALID`.** Obligation API §5 uses `disposition=invalid` for some admission failures. The seam closes disposition to `committed | replay | conflict | stale | unknown`. `OA-ADMIT-001` uses `committed` for `approval_invalid`. G1 must not add `invalid` to the seam enum.
11. **`UPSTREAM-ENVELOPE-NAME`.** Design §8.7 names a `v29-obligation-api/v1` envelope. Obligation API §3 says writes use `v29-exec-seam/v1`. G1 `envelope.py` implements the seam envelope only.
12. **`OA-CANCEL-001` citation gap.** The pass line agrees with design §9.4. The obligation document's upstream list omits §9.4. Not a G1 classification change. Do not edit the frozen contract.
13. **`ES-VERSION-001` schema-digest branch versus `AM-MIG-001`.** Optional dependency, only if the implementation reads the ledger. Both IDs stay as classified.
14. **`TM-UID-001` cannot pass at a single gate.** Class stays later-gate. A G1 default-off is not a partial slice.
15. **Companion rules that are not IDs.** Do not invent vectors for missing cross-schema dependency, raw connection return, W9 COMMIT-in-flight, or a second envelope.
16. **No ID is executable.** A G1 run before a runner and frozen fixtures is `not_run` for the ID, including the five in-scope IDs. This plan does not change that.

---

## 18. Consistency issues

1. **Indexed prose versus signoff.** Freeze §2 and the indexed deviation ledger still describe an unsigned candidate and an open D1. Signoff Decision A records approval and `D1 = closed_by_approval` without modifying indexed bytes. G1 does not reconcile those files. Digest checks use the indexed bytes. Deviation disposition uses the signoff.
2. **Canonical JSON wording.** Design §5.2 and `ES-CANON-001` require UTF-8 byte order. Unicode code-point order is not the rule.
3. **Coverage verdict name.** The verdict is `checks_recorded`, with `vector_execution: not_run`. The name `complete` is not used, so a green skeleton is not reported as vector closure.
4. **Ledger width.** The happy path is five rows. A six-row happy path that includes `0006` is `fail_red`.
5. **`static_only` array.** Partial IDs live in `g1_partial`. `static_only` stays empty, because four of the eight slices are executed fixtures or port tests.
6. **Freeze §4 versus D2.** Freeze §4's G1 row says closed vectors pass. D2, accepted by the owner, says the vectors are not executable. A green §11 aggregate does not meet that freeze sentence. The conformance note has to say so.
7. **G2 version hole.** Reserved version 6 plus G2's `schema_v2.sql` arriving before G5 cannot be numbered inside G1 without either applying `0006` or inventing a numbering exception. OG-ORDER holds that decision. G1 does not paper over it.
8. **Sticky `0005` pin.** Because §13.4 does not let G4 edit `v29/migrations.py`, the step-5 constant remains the pin after G4 creates `v29/runtime/schema_v1.sql`. A divergent G4 file fail-closes. Moving the pin is a boundary amendment.
9. **Provenance constant.** `mapping_draft_sha256` is the constant `2075b8c2a64904800cea6eacaa88631c59cbcf336914e65bea14577e5950fc4f` recorded in this plan. It is not recomputed from a local note, and a null value is not valid. Absence of `prompt-exports/` does not change it.

---

## 19. Prohibited actions

- Editing any freeze-indexed path, the freeze index, the signoff package, the G0 deviation ledger, `validate_g0_artifacts.py`, or `validation-summary.json`.
- Running the validator with `--write-summary` during acceptance.
- Loading `docs/designs/v29-g0/sql/*.sql` into PostgreSQL, including through `psql -f`, `\i`, or a wrapper that only strips the header.
- Applying version 6, embedding `0006` SQL, creating `pgagent_wasm` objects, or creating `v29/wasm/**`.
- Putting `0005` or `0006` into `v29/exec/schema_v1.sql`.
- Creating `v29/runtime/schema_v1.sql` or `v29/runtime/migrations.py` during G1.
- A second SQL loader, a second session authority, a `v29_session` schema, or a production V25 adapter.
- Modifying `v24/**`, `v25/**`, `v26/**`, `v27/**`, or `v28/**`.
- Creating `v29/tests/test_migrations.py` or any new file under `docs/designs/v29-g0/`.
- `CREATE OR REPLACE` inside steps 1–5.
- Hard-coding a migration digest inside executable SQL.
- Rewriting a committed step's bytes after `pass_green` without a new version number.
- Renaming vector IDs, pinning `ES-CANON-001` golden bytes, or setting manifest `executable`, `runner`, or `owner_signed`.
- Counting a non-executable contract vector as `vectors.pass`.
- Recording DSN, password, socket path, port, prompt, content, reasoning, or keys in a receipt.
- Using a shared, TCP, or `pgembed` database for acceptance.
- Swallowing `duplicate_object` on `CREATE ROLE`.
- Retrying a failed migration transaction.
- Claiming G0, G1, or any later gate passed, from this plan or from a green skeleton run.
- Committing `v29/.scratch/**`.
- Closing D2, D4, D5, D6, D7, D8, D9, or D10 in the G0 ledger.
- Editing `.gitignore` to hide the scratch directory.
- Placing a git worktree under `/tmp`, `/private/tmp`, `/var/tmp`, or `$TMPDIR`. The PostgreSQL scratch directory is not a worktree and is deleted after the receipt is written.
- Implementing `v29/` in the same change as this plan. This plan is the handoff. Implementation is a later change.
- Reading `prompt-exports/` to classify a vector, choose a migration placement, or fill `mapping_draft_sha256`. This plan is the authority for those decisions.
