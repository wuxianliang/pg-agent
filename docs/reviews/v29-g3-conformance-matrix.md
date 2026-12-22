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
| accepted cases | 1213 active measured (1209 at the GC-09 implementation-partial stage is retained as point-in-time history; pre-GC-09 projection 1170; 1159 at the pre-integration GC-07 stage, 1130 at the GC-06-only stage, 1068 before the GC-06/GC-07 process/tool-result expansions, 1051 before op33; preliminary closeout run `g3-closeout-prelim-20261222T1725` passed at 24/1213 with aggregate 19/19; final same-byte closeout/double-run evidence remains pending) |
| acceptance command | `.venv/bin/python v29/exec/accept.py` |
| regression command | `.venv/bin/python tools/check_g3_regression.py --through G3-S8 --full` |
| legacy applied chain | `1,2,3,4,5,7,8` with the wasm hole at 6 unmarked |
| additive successor chains | contract-v2 `g3v2` profile `1,2,3,4,5,7,8,10,11`; GC-08 `g4v2` profile `1,2,3,4,5,7,8,9,10,11,12`; versions 10–12 are additive and do not rewrite the legacy `g3`/`g4` profiles |
| independent schema-v3 gate | `v29/tests/test_g3_schema_v3.py` — 454 cases; **not yet part of the 24-gate regression or the measured 1213-case total** |
| frozen G1 | `migration_accept=pass_green`, `vectors_pass=5`, `execution_sha256=f931811e…` |
| G2 behavioral evidence | `g2_accept=pass`, `g2_evidence=pass`, `gates=8 cases=2585` |
| controlled G2 exception | contract v2 explicitly permits bounded catalog/profile wiring in root `v29/migrations.py`; fresh G2 evidence digests may therefore change with source bytes while the behavioral pass lines above remain mandatory |

## 1. Stage rows

| stage | gate(s) | cases | what it proves |
|---|---|---|---|
| S0 | `test_g3_contract.py` | 97 | the frozen contract: 18 entrypoints with their grant matrix, the five byte-frozen evidence files, the closed disposition set, the replay rule, the nine FFI negatives, and a nine-stage gate sequence in which every stage names runnable gates |
| S1 | `test_g3_toolchain.py`, `test_g3_native_probe.py` | 26 + 35 | Rust 1.96.0 pinned and built `--locked --offline`; the callback protocol is proved in-process: reentrancy refused with a code, thread affinity, panic containment, Python exception conversion, buffer ownership, and the four transaction verdicts; the toolchain cases include the new v25-process assertion |
| S2 | `test_g3_port_manifest.py`, `test_g3_v25_core.py` | 76 + 20 | the V25 core is generated from declared sources, its **76 reference tests pass unchanged**, and the custody hook declares four public functions behind one feature: two observers plus the mint/consume pair. The current surface and its limits are described in the D-G3-01 split section of the ledger, not here |
| S3 | `test_g3_v25_process.py` | 16 | the V25 process crate is vendored with one declared path rewrite; its **68 E2 tests pass**, and the E2 vector file regenerates byte-identically in a throwaway directory |
| S4 | `test_g3_v25_owner.py` | 16 | the V25 owner crate is vendored with two declared rewrites; its **36 E3 tests pass**; the E4A neutral fixture is carried forward byte-identically |
| S5 | `test_g3_registry.py`, `test_g3_sql_role_audit.py`, `test_g3_obligation.py`, `test_g3_pg_ledger.py` | 139 + 16 + 27 + 24 | version 8 applies on top of the kernel; the 18 entrypoints are real; create/replay/conflict, CAS, the closed transition matrix, the compensation budget and the operator/restore authorization all behave; no business role can write obligation state; the ledger port is thin and transactional, including `known_not_sent` settle dispatch without evidence-ready advancement. The registry gate also proves the additive version-10/11 catalog/profile wiring, the `g3v2` chain `1,2,3,4,5,7,8,10,11`, and the op33 approval-checkpoint function/ACL inventory; deep contract-v2 and retry-admission SQL semantics are separately gated by `test_g3_schema_v3.py` |
| S6 | `test_g3_native_owner.py`, `test_g3_permit_authority.py`, `test_g3_export_contract.py`, `check_g3_d_g3_01_mutations.py` | 45 + 123 + 74 + 171 | the native owner runtime drives the ledger through callbacks: create precedes claim, a stale claim conflicts without advancing, a lost acknowledgement stays `unknown` and triggers a reconcile reread, and the idle guard flips with the transaction; the permit-rights path and its mutation audit are gated alongside (80 registered mutants killed, 4 independently accepted residual rows) |
| S7 | `test_g3_process_wire.py`, `test_g3_process_security.py`, `test_g3_evidence_units.py`, `test_g3_tool_result.py` | 92 + 13 + 9 + 31 | the owner-entry process wire now drives a real private-fd Python child through vendored `ProcessInvokeExecutor` exactly once under trusted-root admission, validates descriptor/args/frame digests and strict response frames, preserves the legacy deterministic fixture fallback when optional `process_invocation` is absent, and proves replay/recovery does not respawn; trusted-root admission remains closed by default, evidence is append-only and fsynced with duplicates refused, and a tool result is promoted once and recovered without re-running |
| S8 | `test_g3_registry_catalog.py`, `test_g3_seam.py`, `test_g3_end_to_end.py`, `test_g3_evidence.py`, `test_g3_accept.py` | 13 + 30 + 16 + 27 + 77 | the seam translates a closed envelope set and refuses everything else before SQL; one execution crosses seam → service → transition → ledger; the G3 receipt/coverage pair is domain-separated, self-verifying and written 0600 outside version control; the closeout v2 receipt/coverage schema and `accept.py --closeout` implementation are covered, with a preliminary completed run recorded but without claiming final frozen-byte closeout |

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
  results fail closed before action. The checkpoint itself is not the vector evidence; the separate `OA-EXPIRY-002` lane is accounted in the vector summary below;
- the independent gate `v29/tests/test_g3_schema_v3.py` passes 454 cases. It has not yet
  been added to the 24-gate regression. The measured regression total is 24 gates / 1213
  cases with aggregate composition 19/19. Historically the op33 native-owner +12 and
  registry +5 increments accounted for `1051→1068`. The GC-06-only intermediate projection
  was 1130 cases with `test_g3_process_wire.py` at 72; that point-in-time count is retained.
  The current increments are `test_g3_process_wire.py` growing from 11 to 92 cases (+81; the prior
  pre-integration count of 81/+70 is retained as history),
  `test_g3_tool_result.py` growing from 11 to 31 cases (+20), and
  `test_g3_toolchain.py` growing from 25 to 26 cases after the new v25-process assertion
  (+1), so the pre-GC-09 projection was `1068+81+1+20=1170`; that count is retained as
  history. GC-09 initially brought `test_g3_evidence.py` from 11 to 27 cases (+16) and
  `test_g3_accept.py` from 50 to 73 cases (+23), an S8 increase of 39 cases, making the
  then-active count 1209; those accept-73/1209 figures are retained as implementation-partial
  point-in-time history. Subsequent GC-11 prior-run proof tests brought accept 73→77 (+4),
  so the active count is 1213 and the net S8 increase over pre-GC-09 is 43.
  `test_g3_native_owner.py` remains 45 cases and `test_g3_registry.py` remains 139 cases.
  This 1213/19 total is the active measured full-regression result on the current integration
  tree; it is not by itself final GC-11 frozen-byte double-run evidence.

Explicitly not closed by this stage: GC-05 overall remains partial even though required
vector-lane execution evidence is now complete. The independent vector runner has
append-only pass result documents for all twenty-one required lanes: the first five ES
lanes (`ES-CANON-001`, `ES-VERSION-001`, `ES-CONFLICT-001`, `ES-REPLAY-001`,
`ES-STALE-001`), `OA-ADMIT-001`, `OA-ADMIT-REPLAY-001`, `OA-EXPIRY-001`,
`OA-VISIBILITY-001`, `ES-BOUNDARY-001`, `ES-OUTCOME-001`, `OA-CLAIM-CAS-001`,
`ES-CLAIM-CAS-001`, `ES-RETRY-001`, `ES-RETRY-002`, `ES-RETRY-003`, `ES-UNKNOWN-001`,
`OA-CLAIMED-NO-BOUNDARY-001`, `OA-COMP-NOTSENT-001`, `OA-APPROVAL-001` and
`OA-EXPIRY-002`. `OA-CANCEL-001` and `OA-RESTORE-001` remain the two deferred
`not_applicable_for_g3` rows. The current runner partition is `pass=21`, `not_run=0`,
`not_applicable=2` in the independent 358-case runner gate. Operator authoritative-reread
and cancel-intent interaction plus restore checklist/dispatch-reopen vector semantics are
still outside the completed required set. GC-05 is **vector lanes complete / overall
partial**, not pass: final frozen-byte receipt/regression binding, the full regression
rerun and the non-vector closeout rows remain open.

## 1.2 Additive GC-08 Cordis settlement projection status (2026-12-22, scoped production pass / overall partial)

The working tree also contains the additive GC-08 production projection increment. This
is focused production-writer/integration evidence, not OA/ES vector execution evidence and not a
full GC-08 pass:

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
  or lifecycle-misaligned. GC-07 now supplies normalized production-shape rows from the
  real process path. The earlier manually seeded and narrow writer positives remain
  historical stepping stones; section 1.5 records the newer scoped real-process
  integration evidence. The full general lifecycle and all-provider scope are still not
  closed;
- worker recovery checks projection before dispatch. A claimed effect with a committed
  V25 settle receipt is recovery-only: it is projected from durable facts and never
  re-sent as external IO. In legacy non-projection mode `known_not_sent` is no longer
  rewritten as a model/tool failure;
- focused evidence is `v29/tests/test_settlement_projection.py` with 130 cases (100 at the
  pre-integration GC-07 writer stage and 92 at the initial GC-08-only stage; those
  historical counts are retained), plus the composer exact-byte check. It includes manually
  seeded exact-record evidence, a GC-07 normalized production-shape row, and two real
  `g4v2` process lanes in which `responded_ok`/`responded_error` project to terminal
  Cordis `succeeded`/`failed`. The scoped lanes are evidence-backed production pass;
  the full general lifecycle/vector scope remains open.

The measured main-regression total is **24 gates / 1213 cases** with aggregate composition **19/19** (preliminary closeout passed; final same-byte double-run still pending);
`test_g3_schema_v3.py` remains an independent 454-case gate. The current vector partition
is `pass=21`, `not_run=0`, `not_applicable=2`. `ES-UNKNOWN-001`,
`OA-CLAIMED-NO-BOUNDARY-001` and `OA-COMP-NOTSENT-001` now have OA/ES vector pass
evidence, but that does not close GC-08 overall: the scoped real-process projection lanes are
production pass, while the full GC-07/GC-08 vector, general-shape and closeout scope
remains open.


## 1.3 GC-06 native real-process owner wiring (2026-12-22, production partial)

The current tree wires the vendored `ProcessInvokeExecutor` into the native owner entrypoint
as **production partial** evidence, not a GC-06 pass:

- `NativeOwnerExecute` accepts optional internal create-envelope
  `process_invocation={descriptor,args}`. When it is absent, the legacy deterministic
  offline fixture action remains the fallback and the legacy public report shape is not
  widened; when it is present, the process path is the action under test.
- Before ledger/action side effects the native wrapper validates the exact descriptor and
  args shapes, descriptor/input digest and approval/mode binding, the per-attempt
  reservation `v25:<execution_id>:<attempt>`, and the domain-separated invoke-frame digest
  after reconstruction/redecode. Host-local `process_context.trusted_roots` is used only at
  the action edge and is not durable invocation input.
- After create-before-claim, boundary visibility, revalidation, trusted-clock, actual-IDLE
  and optional op33 checks, the executor spawns the real child at most once. Interpreter,
  artifact and cwd must be canonical no-symlink paths inside trusted roots with owner/mode
  and stat/open device+inode consistency; the child uses an exact scrubbed fixed-PATH
  environment and no shell. The strict response frame, output cap, raw stdout digest,
  observation digest/wire hash and external-IO count are validated before evidence
  classification. Unknown outcomes are not replayed and replay/recovery does not spawn a
  second child.
- Focused evidence is `v29/tests/test_g3_process_wire.py` at 92 cases (up from 11; it was
  72 at the GC-06-only stage and 81 at the pre-integration GC-07 stage). The process-wire
  expansion now contributes +81; together with
  `test_g3_tool_result.py` growing from 11 to 31 (+20) and `test_g3_toolchain.py` growing
  from 25 to 26 cases after the new v25-process assertion (+1), the pre-GC-09 projection was 1170 cases; GC-09 added evidence 11→27 (+16) and accept 50→73 (+23), a then-current S8 increase of 39 to 1209 cases. GC-11 prior-run proof tests then added accept 73→77 (+4), so the active count is 1213 cases while
  `test_g3_native_owner.py` stays 45, `test_g3_registry.py` stays 139 and the independent
  schema-v3 gate stays 454.

GC-06 remains **production partial**, not pass. The post-boundary `known_not_sent` ledger
representation, complete replacement-window closure, GC-06 vector lanes, the remaining GC-07
vector/recovery-integration scope, GC-08 follow-on scope, GC-09/GC-10/GC-11 and the final
frozen-byte full regression/double run remain open.

## 1.4 GC-07 durable ToolResultRecord lifecycle (2026-12-22, scoped production pass / overall partial)

The current tree also wires the durable ToolResultRecord lifecycle into the real-process
owner path as scoped production-pass/overall-partial evidence, not a full GC-07 pass:

- after the vendored decoder accepts a response, native code writes the exact raw response
  frame bytes to a deterministic digest-addressed guard-local file beneath the owner evidence
  directory. Creation is write-once/private (`O_EXCL`, mode 0600); file fsync precedes
  containing-directory fsync. There is no overwrite/truncate operation. Startup probes the
  same execution/attempt slot before ledger mutation or spawn: an existing valid slot or a
  corrupt slot fails closed into recovery rather than spawning again.
- op31 admits only the closed `tool_result={effect_id,path,local_buffer_digest,outcome,
  response_digest}` metadata addition. `record_outcome` validates the deterministic
  execution/attempt/digest filename and rereads the exact local bytes outside the database
  transaction before SQL writes, re-decoding with the v25 depth/key/error-profile limits.
  Only exact digest/outcome agreement inserts the deterministic pending ToolResultRecord in
  the same op31 transaction as evidence and outcome receipt.
- successful responses store the normalized canonical semantic body in `normalized_value`;
  typed errors store the canonical semantic body in `exact_response_bytes`. The raw transport
  frame remains local exact evidence authenticated by `local_buffer_digest`; the public
  outcome `response_digest` authenticates the semantic body consumed by settlement
  projection. This transformation is deterministic and never manufactures a response.
- settlement revalidates the exact guard-local bytes immediately before the settle callback,
  outside the database transaction. In the settle transaction a pending row flips atomically
  to settled; non-pending state conflicts and rolls back. `recover_tool_result` never reruns:
  missing PostgreSQL rows are promoted exactly once from valid local bytes, repeated recovery
  replays, post-outcome pending rows can settle through the normal settle path, and local or
  metadata mismatches produce quarantine/residual debt rather than success.
- focused evidence is `v29/tests/test_g3_tool_result.py` at 31 cases plus the 92-case
  process-wire gate. Coverage includes private exact-byte durability, duplicate-write
  refusal, corruption authentication refusal, strict response depth/meta/error-profile
  parity, deterministic filename binding, crash-before-PG exactly-once promotion/replay,
  typed-error exact semantic bytes, post-outcome recovery-settle, op31/settle-window
  corruption refusal, startup fail-closed/no-respawn, restore/recovery-settle and
  quarantine/debt lanes.

GC-07 is now **scoped production pass / overall partial**. `NativeOwnerExecute.recover`
is the production restart/recovery entry, and the two crash-window lanes in section 1.5
are evidence-backed production pass. Crash-before-op31 recovery still only promotes the
ToolResultRecord rather than reconstructing missing outcome evidence/receipt/settle, and
the complete owner reconciler/worker loop is not closed. General provider/model shapes,
GC-07 vector lanes, multi-host/cross-host durability, GC-09/GC-10/GC-11 and final
frozen-byte regression/double-run evidence remain open.

## 1.5 GC-07/GC-08 scoped production integration evidence (2026-12-22)

This increment is an evidence-backed **scoped production pass** for the named lanes only.
It is not a full GC-07 or GC-08 pass and does not close GC-09 through GC-11:

- `NativeOwnerExecute.recover` is now the production restart/recovery entry. It performs
  digest-addressed guard-local response authentication and calls
  `ledger.recover_tool_result`; it does not enter process preparation, spawn a child, or
  rerun external action. Non-IDLE, closed or autocommit connections are refused, and commit
  failure remains `Unknown` rather than a retried external effect.
- The crash-after-child-before-op31 lane injects rollback before the op31 commit. The first
  child leaves exactly one digest-addressed local response and no PostgreSQL tool-result,
  outcome-receipt or evidence row; ordinary startup fails closed without respawning;
  production `recover` then returns `Promoted`, exactly one pending row exists, repeated
  recovery is `Replay`, and the spawn count remains one. Corrupt bytes in the same window
  return `Quarantined` with deterministic residual debt, no promotion and no respawn.
- The crash-after-op31-before-settle lane injects rollback before the settle commit. The
  pending ToolResultRecord and visible outcome receipt are durable, the execution is
  `RECEIPTED`, and no settle receipt exists. Production `recover` uses the ordinary settle
  path, returns `Settled`, writes exactly one settle receipt, advances execution to
  `SETTLED`, and still does not respawn.
- Two real `g4v2` lanes start through production `SessionAPI`, follow the frozen
  model→tool successor, claim a real `tool_call` effect, and execute a real private-fd
  Python child exactly once through `NativeOwnerExecute(process_invocation)`. The execution
  input digest matches the deterministic `v25.input.v1` invoke-wire digest; `responded_ok`
  stores the normalized production shape and `responded_error` stores exact canonical
  semantic bytes. Both records settle with effect identity/digest alignment.
- `SettlementProjectionWriter` now accepts either direct input-digest equality or a
  deterministic rebuild of the `v25:<execution>:<attempt>` invoke frame from the Cordis
  effect key/args plus execution/attempt, then recomputes the domain-separated digest. All
  other mismatches fail closed. The two real-process lanes project to terminal Cordis
  `succeeded` and `failed` respectively; projection does not change spawn count, repeated
  projection is exact replay, and no terminal effect is double-written or externally
  re-executed.
- Focused evidence: `test_g3_tool_result.py` 31 cases (unchanged),
  `test_g3_process_wire.py` 92 cases, `test_settlement_projection.py` 130 cases,
  `test_g3_pg_ledger.py` 24 cases, and `test_g3_contract_v2.py` 100 cases.

Accordingly, the recovery-entry/pending-promotion/pre-settle-recovery lanes are GC-07
**production pass** within scope, and the real-process `responded_ok`/`responded_error` →
settled ToolResultRecord → Cordis `succeeded`/`failed` lanes are GC-08 **production pass**
within scope. GC-07/GC-08 overall remain **partial** until the general body shapes, vector
lanes, owner reconciler/worker loop, multi-host scope, final evidence binding, frozen-byte
full regression and double-run rows (including GC-09 through GC-11) are closed.

## 1.6 GC-09 closeout evidence binding (2026-12-22, implementation pass / preliminary live binding)

The current tree adds additive `v29-g3-closeout-receipt-v2` /
`v29-g3-closeout-coverage-v2` and `v29/exec/accept.py --closeout`. The mechanism is
implementation-pass evidence and one preliminary complete closeout run has now executed;
neither fact makes the preliminary pair final frozen-byte evidence. The v2 receipt shape binds run/verdict/start/
finish, final HEAD, the HEAD tree digest, the tracked working-tree source digest,
Python/Rust/PostgreSQL/platform environment, the full `g4v2` applied chain
`[1,2,3,4,5,7,8,9,10,11,12]` with reserved hole `6`, S0–S8 stage counts, full regression
gates/cases/aggregate result/terminal digest, vector manifest/summary/runner digests plus
required/deferred/pass/not_run counts, the schema_v3/settlement_projection/tool_result/
process_wire focused gates, both composer checks, key artifact hashes, cleanup proof and a
domain-separated receipt digest. The coverage artifact fixes rows GC-01..GC-11 in order
and requires closed status plus non-empty evidence references on every row.

`--closeout` is a live binding path: it runs the fresh full regression, the 23-vector
runner, four focused gates, two composer `--check`s and an independent disposable `g4v2`
chain apply/destroy cleanup proof. It parses only fresh terminal/JSON evidence, recomputes
HEAD/tree/tracked-source digests before and after the run, and fails closed without a
green pair if an input changes or any required regression/vector/focused/composer/chain
binding is missing, failing or `not_run`. Evidence output is append-only private
`O_EXCL`/0600 under a 0700 directory, is reread byte-for-byte and revalidated after
writing, and a repeated run id is refused without modifying prior bytes. Public stdout
carries only status/count/digest, not private evidence paths.

Focused evidence is `v29/tests/test_g3_evidence.py` at **27 cases** and
`v29/tests/test_g3_accept.py` at **77 cases** (73 was the implementation-partial
point-in-time count; accept previously 50). The active measured main-regression total is
**24 gates / 1213 cases** with aggregate composition **19/19**. The post-implementation-partial code delta is limited to GC-11 prior-run proof tests (accept 73→77, +4) and the pinned Rust environment correction. A real preliminary
`--closeout` live-binding run executed and passed with run id
`g3-closeout-prelim-20261222T1725`: 24 gates / 1213 cases, aggregate composition 19/19,
vector partition `pass=21` / `not_run=0` / `deferred=2`, receipt digest
`2d2f3055fa7fcc94f25a1f60a517a3db17d561fabfee0b3df5fd5a35bec0c5bd`, and coverage digest
`a5420b4c370a29ab34a6ecff1e419f7bdea0fac515682f5f49b839059888dadb`. Its coverage rows are
GC-01..GC-10 `pass` and GC-11 `not_run`. GC-09 is therefore **implementation pass
(mechanics + preliminary live binding)** and GC-10 is **pass for active-doc synchronization
after this round**. The preliminary pair is not final frozen-byte evidence: GC-11 remains
**pending** until the same final commit bytes pass two consecutive complete
regression/acceptance runs, and that final double run will generate a new final
receipt/coverage pair.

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
- **OA/ES full closeout or GC-05/GC-06/GC-08 pass.** Schema v3/migrations 10+11/`g3v2`
  are a partial SQL/profile core, migration 12/`g4v2` is only production-partial settlement
  projection evidence whose scoped real-process lanes are production-pass, and the native
  process wiring is only GC-06 production-partial evidence. All twenty-one required OA/ES vector lanes have pass evidence and two rows
  remain deferred, but GC-05 overall is still partial pending final binding/full regression
  and the explicitly reserved non-vector closeout criteria; operator/restore semantics
  outside the required G3 set are not closed.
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
.venv/bin/python tools/check_g3_regression.py --through G3-S8 --full   # current measured 24 gates / 1213 cases + aggregate composition 19/19 + G1/G2 behavioral evidence
.venv/bin/python v29/exec/accept.py                             # the legacy G3 profile and its receipt pair
.venv/bin/python v29/tests/test_g3_schema_v3.py                 # independent schema-v3/retry-admission gate: 454 cases, outside the 24-gate regression
.venv/bin/python v29/tests/test_g3_pg_ledger.py                  # focused PostgreSQL ledger gate: 24 cases (also in the main regression)
.venv/bin/python v29/tests/test_g3_vector_runner.py              # independent vector runner: 358 cases; pass=21 / not_run=0 / not_applicable=2
.venv/bin/python v29/tests/test_settlement_projection.py          # independent GC-08 settlement-projection gate: 130 cases
.venv/bin/python v29/tests/test_g3_process_wire.py                  # focused GC-06/GC-07 owner-entry real-process/recovery gate: 92 cases
```
