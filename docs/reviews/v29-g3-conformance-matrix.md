# V29 G3 conformance matrix

**Verdict: every G3 stage has a gate that runs in this repository and passes, with the
frozen G1 execution SHA preserved and the G2 `8 gates / 2585 cases` behavioral evidence
still passing — but the stage plan is not fully satisfied.** Read this matrix as "the
gates are green and the deviation is named", not as "the plan was delivered as written".
**D-G3-01 was split on 2026-12-20 after three rejections**: `01a` is the engineering half
(the failure-monotone export contract — rejected by a fourth review on 2026-12-20, then
fixed in `b4071aa` with the attempt-4 evidence in `9465c07`, then **rejected by the fifth
and sixth reviews**; the seventh candidate `a009eee` was independently reviewed on
2026-12-21 with no new ABI counterexample; the required evidence presentation and A4 lane
were then repaired in `794c9f7`, and re-review plus final documentation confirmation at
`47d330b` accepted both A and B) and `01b` is the wording half (accepted after the required
wording fixes were applied). Custody is claimed only on the named trusted path, with
PostgreSQL deciding durable authorization and uniqueness; see the claimed scope, its
assumptions and its nine non-claims in `docs/reviews/v29-g3-deviation-ledger.md`. G3 does
not claim G4.

| item | value |
|---|---|
| gate sequence | G3-S0 … G3-S8 (9 stages, 24 gates) |
| accepted cases | 1068 projected (was 1051; final full regression rerun on the op33 tree is still pending) |
| acceptance command | `.venv/bin/python v29/exec/accept.py` |
| regression command | `.venv/bin/python tools/check_g3_regression.py --through G3-S8 --full` |
| legacy applied chain | `1,2,3,4,5,7,8` with the wasm hole at 6 unmarked |
| additive successor chains | contract-v2 `g3v2` profile `1,2,3,4,5,7,8,10,11`; GC-08 `g4v2` profile `1,2,3,4,5,7,8,9,10,11,12`; versions 10–12 are additive and do not rewrite the legacy `g3`/`g4` profiles |
| independent schema-v3 gate | `v29/tests/test_g3_schema_v3.py` — 454 cases; **not yet part of the 24-gate regression or the projected 1068-case total** |
| frozen G1 | `migration_accept=pass_green`, `vectors_pass=5`, `execution_sha256=f931811e…` |
| G2 behavioral evidence | `g2_accept=pass`, `g2_evidence=pass`, `gates=8 cases=2585` |
| controlled G2 exception | contract v2 explicitly permits bounded catalog/profile wiring in root `v29/migrations.py`; fresh G2 evidence digests may therefore change with source bytes while the behavioral pass lines above remain mandatory |

## 1. Stage rows

| stage | gate(s) | cases | what it proves |
|---|---|---|---|
| S0 | `test_g3_contract.py` | 97 | the frozen contract: 18 entrypoints with their grant matrix, the five byte-frozen evidence files, the closed disposition set, the replay rule, the nine FFI negatives, and a nine-stage gate sequence in which every stage names runnable gates |
| S1 | `test_g3_toolchain.py`, `test_g3_native_probe.py` | 25 + 35 | Rust 1.96.0 pinned and built `--locked --offline`; the callback protocol is proved in-process: reentrancy refused with a code, thread affinity, panic containment, Python exception conversion, buffer ownership, and the four transaction verdicts |
| S2 | `test_g3_port_manifest.py`, `test_g3_v25_core.py` | 76 + 20 | the V25 core is generated from declared sources, its **76 reference tests pass unchanged**, and the custody hook declares four public functions behind one feature: two observers plus the mint/consume pair. The current surface and its limits are described in the D-G3-01 split section of the ledger, not here |
| S3 | `test_g3_v25_process.py` | 16 | the V25 process crate is vendored with one declared path rewrite; its **68 E2 tests pass**, and the E2 vector file regenerates byte-identically in a throwaway directory |
| S4 | `test_g3_v25_owner.py` | 16 | the V25 owner crate is vendored with two declared rewrites; its **36 E3 tests pass**; the E4A neutral fixture is carried forward byte-identically |
| S5 | `test_g3_registry.py`, `test_g3_sql_role_audit.py`, `test_g3_obligation.py`, `test_g3_pg_ledger.py` | 139 + 16 + 27 + 24 | version 8 applies on top of the kernel; the 18 entrypoints are real; create/replay/conflict, CAS, the closed transition matrix, the compensation budget and the operator/restore authorization all behave; no business role can write obligation state; the ledger port is thin and transactional, including `known_not_sent` settle dispatch without evidence-ready advancement. The registry gate also proves the additive version-10/11 catalog/profile wiring, the `g3v2` chain `1,2,3,4,5,7,8,10,11`, and the op33 approval-checkpoint function/ACL inventory; deep contract-v2 and retry-admission SQL semantics are separately gated by `test_g3_schema_v3.py` |
| S6 | `test_g3_native_owner.py`, `test_g3_permit_authority.py`, `test_g3_export_contract.py`, `check_g3_d_g3_01_mutations.py` | 45 + 123 + 74 + 171 | the native owner runtime drives the ledger through callbacks: create precedes claim, a stale claim conflicts without advancing, a lost acknowledgement stays `unknown` and triggers a reconcile reread, and the idle guard flips with the transaction; the permit-rights path and its mutation audit are gated alongside (80 registered mutants killed, 4 independently accepted residual rows) |
| S7 | `test_g3_process_wire.py`, `test_g3_process_security.py`, `test_g3_evidence_units.py`, `test_g3_tool_result.py` | 11 + 13 + 9 + 11 | trusted-root admission is closed by default (absolute, clean, canonical, owned, not group/world writable, regular file, root trusted); evidence is append-only and fsynced with duplicates refused; a tool result is promoted once and recovered without re-running |
| S8 | `test_g3_registry_catalog.py`, `test_g3_seam.py`, `test_g3_end_to_end.py`, `test_g3_evidence.py`, `test_g3_accept.py` | 13 + 30 + 16 + 11 + 50 | the seam translates a closed envelope set and refuses everything else before SQL; one execution crosses seam → service → transition → ledger; the G3 receipt/coverage pair is domain-separated, self-verifying and written 0600 outside version control |

## 1.1 Additive contract-v2 / schema-v3 / retry-admission status (2026-12-22)

The working tree now contains the additive successor implementation for the GC-05 SQL
core. This is real gate evidence, but it is **not** OA/ES vector execution evidence and
does not make GC-05 pass:

- migration version 10 is `0010_exec_obligation_contract_v2`, depends only on version 8,
  and binds composer-generated `v29/exec/schema_v3.sql`; additive migration version 11 is
  `0011_exec_new_attempt_policy`, depends on `(10,)`, and binds composer-generated
  `v29/exec/schema_v3_retry.sql`. `g3v2` is now `1,2,3,4,5,7,8,10,11`, while legacy
  `g3`/`g4` and the version-6 wasm hole are unchanged;
- schema v3 preserves the step-0008 legacy tables/functions and adds
  `obligation_receipts_v2`, strict canonical render/validate helpers, contract-v2
  response/refusal helpers, and 18 same-signature replacement entrypoints;
- strict canonical validation rejects invalid UTF-8, duplicate or out-of-order object
  keys, insignificant whitespace, floats, exponents, unsafe integers, alternate escapes,
  lone surrogates and other noncanonical bytes **before** any SQL `jsonb`
  cast/normalization; payload digests are computed over the strict canonical payload
  bytes;
- receipt-bearing write/operator/restore admission uses method-aware replay identity
  `(session_user, request_key, method, strict payload digest)`: exact replay adds no
  write and returns stable replay bytes, method/payload mismatch is zero-write conflict,
  stale generation/invalid state is zero-write stale, and malformed/policy/not-found/
  permission failures are zero-write `{v,ok,error}` refusals;
- `obligation_get` is a read-only authoritative reread of the committed v2 response: it
  neither writes nor occupies a request receipt, so the same request key remains
  available to a later writing method;
- operator and restore admissions now use the v2 response/receipt shape rather than the
  legacy v1 shape at this SQL layer. That is only core admission-shape evidence: the
  OA operator/restore vector semantics are **not closed**;
- production approval/expiry semantics are now implemented in schema v3:
  `v29_cordis.approval_issue`, `approval_get` and `approval_revoke` are real entrypoints;
  boundary admission validates and consumes a live bound approval at the locked admission
  checkpoint, serializing with revoke on the `operator_approvals` row (`already_crossed`
  after consumption). Expiry is evaluated at that checkpoint; wall-clock expiry after a
  successful check does not reverse the admission decision before commit. While admission
  budget remains, `obligation_start_compensation` records invalid approval admission as a
  durable compensation attempt with budget consumption and a committed `approval_invalid`
  receipt;
- production compensation/not-sent/visibility semantics are now implemented in schema v3
  and the PostgreSQL ledger adapter: compensation terminal entrypoints atomically write
  the unique open attempt's terminal state and `settled_at` inside the obligation CAS
  transaction; `start_compensation` rejects reuse of the original or an existing execution
  identity as zero-write `invalid_args`; `mark_not_sent` durably re-reads execution,
  boundary and evidence facts before allowing `resolved_not_sent`; `classify_visibility`
  and `reconcile_orphan` classify durable facts as `resolved_not_sent`,
  `boundary_committed` or honest `unknown` through the closed transition matrix; and the
  adapter dispatches `known_not_sent` settlement to `mark_not_sent` rather than advancing
  evidence-ready state;
- schema v3 now also implements the absent-record not-sent CAS production branch needed by
  the claim-CAS lanes. `mark_not_sent` and `reconcile_orphan` may write
  `planned -> resolved_not_sent` only when the obligation is still `planned`, an explicit
  non-empty `expected_version` exactly matches the generation re-read under lock, the same
  transaction holds the obligation row lock/CAS, `execution_count=0`, no boundary exists,
  and no restore/owner-generation ambiguity is present. That negative fact and the first
  real `PermitSqlAdapter.claim` share the same obligation-row linearization point; the CAS
  loser is zero-write and produces no V25 claim/boundary. Any recorded restore epoch or
  owner-generation-chain gap is ambiguity and fails closed as zero-write `invalid_state`.
  The execution-present branch is unchanged: `mark_not_sent` still requires the strict
  claimed/known-not-sent shape, no boundary, compatible visible pre-dispatch evidence, and
  no contradictory/unreadable evidence or attempt-set ambiguity;
- migration 11 adds durable `v29_exec.new_attempt_authorizations` and the internal closed
  `v29-new-attempt-policy/v1` commit API. Successful admission persists the exact canonical
  next record, peer-dedup binding, input/wire-key digests, receipt and derived replay bytes;
  exact replay returns the stored replay, key reuse with different payload is conflict, and
  every refusal is zero-write across authorization, attempt and boundary facts;
- `PeerDedupDescriptorBindingV1` is closed to `descriptor_digest`, `wire_key_field`,
  `peer_promise=same_key_non_repetition` and its schema constant. The binding digest must
  equal the exact approved `ProcessDescriptorV1` canonical digest, and `wire_key_field` is
  limited to `reservation` or a required string in the descriptor args schema. Admission
  closes the frozen v1 invoke frames, enforces exact per-attempt reservations and validates
  descriptor args/type/required shape; canonical argument bytes must be identical across
  attempts, while the selected peer-dedup wire-key decoded bytes must also match exactly.
  A mismatch is zero-write `Invalid/wire_key_bytes_differ` with no authorization, attempt 2
  or boundary;
- trusted retry admission is narrow: the prior attempt must be `SETTLED/known_not_sent`,
  with visible artifact-bound compatible evidence, no boundary or contradictory/unreadable
  evidence, no restore epoch or owner-generation gap, unchanged identity/artifact/retry
  policy and explicit `policy_commit=true`. `send_uncertain`, absent evidence, an already
  satisfied peer, an existing boundary and restore ambiguity do not authorize a new attempt;
- ledger `claim` for attempt 1 is unchanged. Migration 11 is additive: a frozen legacy
  chain without `v29_exec.new_attempt_authorizations` keeps the frozen direct-insert path
  for a distinct physical attempt. On the `g3v2` chain, where that table exists, attempt>1
  requires `obligation_required=true` and a positive `expected_obligation_generation` before
  any write (`retry_obligation_cas_required` otherwise), then wins the planned-state
  generation CAS under the obligation row lock. SQL `new_attempt_authorization_redeem` re-reads the
  obligation `FOR UPDATE` in the same transaction, checks execution/obligation binding and
  the exact post-CAS generation, and atomically revalidates the locked authorization, inserts
  the execution and consumes `issued -> consumed`. Missing/consumed/mismatched authorization,
  CAS/binding/state mismatch and concurrent losers create no new attempt;
- schema v3 and the native owner path now also implement the op33 compensation
  action-edge approval checkpoint as production-partial semantics. The strict closed
  checkpoint request carries `approval_ref`, `boundary_ref`, `obligation_id`, `run_id`
  and `compensation_policy_id`; SQL locks the exact approval row, validates
  approval/obligation/run/policy binding, revocation and expiry, and requires the
  approval's `consumed_boundary_ref` to equal that exact action `boundary_ref` (wrong,
  missing or other-boundary consumption fails as `approval_already_consumed`). When an
  owner create envelope explicitly carries `approval_ref`, Python/Rust op33 runs after
  revalidation, the first IDLE check and the action-edge clock check but before the
  fixture action/evidence write, then checks IDLE again after the checkpoint commit;
  expired/revoked/wrong-binding/wrong-or-missing consumed-boundary/malformed/unknown
  results fail closed before action. This is not `OA-EXPIRY-002` vector evidence;
- the independent gate `v29/tests/test_g3_schema_v3.py` passes 454 cases. It has not yet
  been added to the 24-gate regression. The projected regression total is 24 gates / 1068 cases with aggregate composition 19/19: the
  pg-ledger growth from 13 to 24 accounts for +11 over the prior 1037, the registry
  growth from 131 to 134 for additive migration-11 catalog/profile wiring accounts for
  +3 over 1048, the native-owner growth from 33 to 45 for the op33 checkpoint lanes adds
  +12, and the op33 registry inventory/ACL growth from 134 to 139 adds +5; together
  those op33 increments account for the current +17 over 1051. The focused gates are
  measured, but this 1068/19 total is accounting projection rather than a fresh
  full-regression run on the op33 tree.

Explicitly not closed by this stage: vector execution remains partial. The independent
vector runner has append-only pass result documents for twenty required lanes: the first
five ES lanes (`ES-CANON-001`, `ES-VERSION-001`, `ES-CONFLICT-001`, `ES-REPLAY-001`,
`ES-STALE-001`), `OA-ADMIT-001`, `OA-ADMIT-REPLAY-001`, `OA-EXPIRY-001`,
`OA-VISIBILITY-001`, `ES-BOUNDARY-001`, `ES-OUTCOME-001`, `OA-CLAIM-CAS-001`,
`ES-CLAIM-CAS-001`, `ES-RETRY-001`, `ES-RETRY-002`, `ES-RETRY-003`, `ES-UNKNOWN-001`,
`OA-CLAIMED-NO-BOUNDARY-001`, `OA-COMP-NOTSENT-001` and `OA-APPROVAL-001`. The only
remaining required OA/ES lane is `OA-EXPIRY-002`, still `not_run`; `OA-CANCEL-001` and
`OA-RESTORE-001` are the two deferred `not_applicable_for_g3` rows. The current runner
partition is `pass=20`, `not_run=1`, `not_applicable=2` in the independent 343-case
runner gate. The op33 checkpoint is production semantics partial only: it supplies the
real action-edge approval checkpoint needed by `OA-EXPIRY-002`, including exact-boundary
consumption validation and pre-action fail-closed/IDLE checks, but the vector-bound lane
itself has not been implemented or executed. Operator authoritative-reread and
cancel-intent interaction plus restore checklist/dispatch-reopen vector semantics remain
open. GC-05 remains **in progress / partial**.

## 1.2 Additive GC-08 Cordis settlement projection status (2026-12-22, production partial)

The working tree also contains the additive GC-08 production projection increment. This
is focused production-writer evidence, not OA/ES vector execution evidence and not a
GC-08 pass:

- migration version 12 is `0012_cordis_settlement_projection_v2`, depends on `(7, 8)`,
  and binds composer-generated `v29/cordis/schema_v3_projection.sql` through
  `v29/cordis/guarded_projection_manifest.json`; frozen `v29/cordis/schema_v1.sql` and
  `schema_v2.sql` are not edited;
- the separate `g4v2` profile applies `1,2,3,4,5,7,8,9,10,11,12`. Legacy `g3` and `g4`
  keep their exact frozen version sets, and version 6 remains the reserved wasm hole;
- `v29_cordis.advance_v2` is a narrow versioned writer: `v=1` delegates to frozen
  `v29_cordis.advance`; `v=2/class=not_sent` accepts only the closed
  `{kind,request_key}` body and exact claim/kind match, then writes terminal `not_sent`
  with null outcome/outcome digest. That completion is additive and versioned: runtime
  code does not directly INSERT/UPDATE frozen `v29_cordis.effects` or `runs`;
  settlement-terminal mutation goes only through `advance`/`advance_v2`;
- `v29/runtime/cordis_sql_driver.py` and `v29/runtime/settlement_projection.py` project
  only after a committed V25 settle receipt exists, re-reading settle/outcome/execution/
  obligation/effect facts and checking identity, digest and claim alignment.
  `send_uncertain` projects through frozen v1 `unknown`; `known_not_sent` projects through
  `advance_v2`; `responded_ok`/`responded_error` remain fail-closed (`not_run` or refusal)
  whenever the exact settled ToolResultRecord is absent, noncanonical/digest-mismatched,
  or lifecycle-unimplemented. Because GC-07 durable ToolResultRecord production is still
  open, those response classes are not claimed as production success/failure projection;
- worker recovery checks projection before dispatch. A claimed effect with a committed
  V25 settle receipt is recovery-only: it is projected from durable facts and never
  re-sent as external IO. In legacy non-projection mode `known_not_sent` is no longer
  rewritten as a model/tool failure;
- focused evidence is `v29/tests/test_settlement_projection.py` with 92 cases, plus the
  composer exact-byte check. The exact-record positive uses a manually seeded durable
  record and is therefore narrow writer evidence only, not GC-07 lifecycle evidence.

The projected main-regression total is **24 gates / 1068 cases** with aggregate composition **19/19** (final full rerun pending);
`test_g3_schema_v3.py` remains an independent 454-case gate. The current vector partition
is `pass=20`, `not_run=1`, `not_applicable=2`. `ES-UNKNOWN-001`,
`OA-CLAIMED-NO-BOUNDARY-001` and `OA-COMP-NOTSENT-001` now have OA/ES vector pass
evidence, but that does not close GC-08: the GC-07 ToolResultRecord lifecycle and the
full GC-08 vector/closeout scope remain open.

## 2. What G3 reuses rather than rebuilds

| source | how it is used | proving gate |
|---|---|---|
| `v25/core` (76 tests) | vendored verbatim + one declared custody module | S2 |
| `v25/process` (68 tests) | vendored verbatim + one declared path rewrite | S3 |
| `v25/owner` (36 tests) | vendored verbatim + two declared path rewrites | S4 |
| `v24/cordis` E4A fixture | carried forward byte-identically | S4 |
| G1/G2 pipeline patterns | composer + manifest + guard, reused for the exec schema | S5 |

The three vendored crates keep their own test suites, and those suites run in this
repository. That is the strongest reuse evidence available: the behaviour is not
re-implemented, it is re-run.

## 3. Explicit non-claims

G3 does **not** establish any of the following; each belongs to a later gate or is out of
scope by the frozen contract.

- **G4**: session/runtime authority, successor readiness, delivery declaration.
- **Wasm / version 6**: the reserved hole stays unmarked.
- **A full PostgreSQL-backed `LedgerPort` implementation, or an end-to-end permit
  lifecycle through that backend.** Vendored V25 conformance exercises permit-bearing
  Rust flows and S6 exercises the permit-free PostgreSQL callback protocol. The native
  permit path is claimed only on the named trusted path — not as an authority boundary
  against arbitrary in-process code — and its nine non-claims are binding (D-G3-01b).
- **OA/ES vector closure or GC-05/GC-08 pass.** Schema v3/migrations 10+11/`g3v2` are a
  partial SQL/profile core, and migration 12/`g4v2` is only production-partial settlement
  projection evidence. Twenty required vector lanes have pass evidence; `OA-EXPIRY-002`
  remains the single required `not_run` lane despite the op33 production checkpoint
  partial, two rows remain deferred, and operator/restore vector semantics are not closed.
- **Live provider IO**: no test opens a provider socket.
- **Cross-process crash recovery**: S6 proves the protocol and the reread; a real kill
  matrix is not part of G3.
- **The §4e.1 Cordis parks** owned by G3/G4 remain `not_run` in the G2 matrix.

## 4. Deviations

See `docs/reviews/v29-g3-deviation-ledger.md`. D-G3-01a/b are accepted; R2/F7 is closed
only within the private trusted-clock contract whose maximum-`1000 ppm`-rate-error,
no-forward-step and lease-provenance assumptions are premises rather than universal
guarantees. This does **not** close overall G3: the full-scope closeout rows GC-05
through GC-11 remain open in
`docs/reviews/v29-g3-closeout-matrix-2026-12-22.md`.

## 5. Reproduce

```bash
export PATH="$HOME/.cargo/bin:$PATH"
.venv/bin/python tools/check_g3_regression.py --through G3-S8 --full   # projected 24 gates / 1068 cases + aggregate composition 19/19 + G1/G2 behavioral evidence
.venv/bin/python v29/exec/accept.py                             # the legacy G3 profile and its receipt pair
.venv/bin/python v29/tests/test_g3_schema_v3.py                 # independent schema-v3/retry-admission gate: 454 cases, outside the 24-gate regression
.venv/bin/python v29/tests/test_g3_pg_ledger.py                  # focused PostgreSQL ledger gate: 24 cases (also in the main regression)
.venv/bin/python v29/tests/test_g3_vector_runner.py              # independent vector runner: 343 cases; pass=20 / not_run=1 / not_applicable=2
.venv/bin/python v29/tests/test_settlement_projection.py          # independent GC-08 settlement-projection gate: 92 cases
```
