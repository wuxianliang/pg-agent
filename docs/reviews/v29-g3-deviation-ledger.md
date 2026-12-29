# V29 G3 deviation ledger

## Final frozen-byte closeout evidence record (2026-12-22 18:00)

This section is an **evidence-record-only documentation update**. It changes no code and is not itself part of the verified frozen bytes. On frozen HEAD `47deacf`, two consecutive complete closeout runs passed:

- run A `g3-closeout-final-20261222T1800-a`: receipt digest `c9c3353fb73ffcc6aff158bc9f0c71d229f3597f7ed2f7caa534cf313aa2f88d`; coverage digest `7c923f5c892f7b3df1469cb04367d6642db60bc489ead4d5c57efd6e3f3f9912`;
- run B `g3-closeout-final-20261222T1800-b`: receipt digest `8ae173f5d5339429c954d06beb9310806f7c911464373cdc589d42540d335bbc`; coverage digest `9657a8c81f56e14f880943df9329fffadb85771dcfd824ff39629676efc85112`.

The two runs bind exactly the same `final_head`, HEAD tree digest, and tracked working-tree source digest. Each passed regression `24 gates / 1213 cases`, aggregate composition `19/19`, and vector partition `pass=21 / not_run=0 / deferred=2`. Run B's coverage rows are GC-01 through GC-11 all `pass`. Accordingly, GC-09/GC-10/GC-11 are active `pass`, and overall G3 may be stated as **full-scope closeout evidence complete for frozen HEAD `47deacf`**.

This evidence status does not widen the technical claims: it does not imply G4/G5 readiness, exactly-once external effects, multi-host/cross-host behavior, universal clock agreement, independent lease provenance, live provider/network IO, hostile-native-caller resistance, or a general-purpose PostgreSQL `LedgerPort`. Because the present documentation-only delta changes tracked bytes, the resulting new HEAD `298279b` received two consecutive verification closeout runs; the final private receipt/coverage pair for the post-documentation tree is bound to HEAD `298279b`; the `47deacf` pair remains the prior record. Earlier stage-by-stage passages that describe preliminary implementation, `not_run`, or final-closeout-pending status are point-in-time history; the active closeout status is defined by this record and the closeout matrix's required rows, while the scoped production qualifiers remain unchanged.

## D-G3-01 (split 2026-12-20): the native permit path, its claim and its limits

**Active status (2026-12-22):** D-G3-01a and D-G3-01b are both **accepted**. R2/F7 is
**closed only within the private trusted-clock contract** stated below; the `1000 ppm`
rate bound, no-forward-step database-clock behavior inside the bounded horizon, and lease
provenance are contract premises, not universal guarantees. The current full regression is
measured at `24 gates / 1213 cases`, with aggregate composition `19/19`. A preliminary
closeout run `g3-closeout-prelim-20261222T1725` passed with receipt digest
`2d2f3055fa7fcc94f25a1f60a517a3db17d561fabfee0b3df5fd5a35bec0c5bd` and coverage digest
`a5420b4c370a29ab34a6ecff1e419f7bdea0fac515682f5f49b839059888dadb`. That pair is retained as
preliminary history; final same-byte double-run evidence is complete for frozen HEAD `47deacf` as recorded above.
Historically the op33 native-owner +12 and registry +5 increments accounted for
`1051→1068`. The GC-06-only intermediate projection was `1130` with
`test_g3_process_wire.py` at 72 cases; that point-in-time count is retained. The
pre-integration GC-07 projection was `1159` with process-wire at 81 cases, also retained as
history. The current
increments are `test_g3_process_wire.py` growing from `11` to `92` cases (+81; the prior
pre-integration count of 81/+70 is retained as history),
`test_g3_tool_result.py` growing from `11` to `31` cases (+20), and
`test_g3_toolchain.py` growing from `25` to `26` cases after the new v25-process assertion
(+1), hence the pre-GC-09 projection `1068+81+1+20=1170`; that count is retained as history.
GC-09 initially brought `test_g3_evidence.py` from 11 to 27 cases (+16) and `test_g3_accept.py` from 50 to 73
cases (+23), an S8 increase of 39 cases, making the then-active count 1209; those figures are
implementation-partial point-in-time history. Subsequent GC-11 prior-run proof tests brought accept
73→77 (+4), making the active count 1213. Focused counts otherwise
remain native owner `45`, permit `123`, export `74`, G3-S5 registry `139`, PostgreSQL ledger `24`, and mutation
audit `171 cases / 80 registered mutants killed / 4 accepted residual`.
The independent additive schema-v3/retry-admission gate `v29/tests/test_g3_schema_v3.py`
passes `454` cases but is not yet part of that regression. Overall G3 is **full-scope closeout evidence complete for frozen HEAD `47deacf`**. GC-09,
GC-10 and GC-11 are **pass** in the closeout matrix. GC-05 through GC-08 retain scoped/partial
production qualifiers even though their closeout-evidence rows pass: closeout completion is not
general production readiness, multi-host scope, exactly-once external effects, or G4/G5 readiness.

Seven formal rejections are on record. The re-review of `794c9f7` accepted the engineering half (A); after four status-sync contradictions were corrected in `47d330b`, the original reviewer gave final acceptance to the documentation half (B). The root cause
(`docs/reviews/v29-g3-d-g3-01-root-cause-2026-12-20.md`) is that the author's closure
argument repeatedly got ahead of independent verification; the deviation was therefore
**split** rather than closed again at that time, and the acceptance standard was authored by someone
who did not implement the candidate
(`docs/designs/v29-g3-d-g3-01-split-acceptance-matrix-2026-12-20.md`).

### The claim (option A, trusted-path custody)

> Under the supported ABI and the trusted-component contract — the named path
> `v29_owner_execute` → Rust `PgOwnerLedger` → Python `PermitAuthorityTransport` →
> `v29/exec/ledger.py` on the controlled connection with the scoped writer — the export
> cannot turn a validated failure, uncertainty or non-authorizing result into fresh
> success. The export code and the response agree on the validated outcome, and success
> facts are validated for that operation and invocation.
>
> Permit custody means: the `DispatchPermit` is **opaque, non-copyable and
> non-serializable on that named trusted path**, and **PostgreSQL decides durable
> authorization and uniqueness**. A committed claim precedes issuance; the first write
> binds the original attempt, ticket and incarnation plus the SQL-derived expiry; an exact
> replay observes an existing boundary and grants no new dispatch.

### The assumptions the claim rests on

1. The callback, the scoped writer and the owner path are **trusted components**.
2. Callers pass valid, live, properly sized, thread-confined objects.
3. The connection is transactional (the transport rejects autocommit).
4. For this trusted-path permit claim, migration versions 1–8 are the applied legacy chain,
   with 6 as the reserved wasm hole. The additive `g3v2` chain is separate GC-05 SQL/profile
   evidence and is not the chain on which permit custody is claimed.

### The nine non-claims (from the acceptance matrix §4)

1. **No same-process attack resistance.** Not a sandbox, authority boundary or isolation
   guarantee against arbitrary code controlling the process, its memory, callbacks,
   writer or runtime. That needs a separate isolation boundary.
2. **No hostile native caller or unsafe-ABI guarantee.** Rust privacy and thread-local
   guards do not establish process-wide authority.
3. **No exactly-once external IO, and no exactly-once permit use.** At most one durable
   boundary for the tested attempt and exact read-only replay are distinct from exactly
   one delivery or effect. `Unknown` is not proof of rollback, of no effect, or of safe
   automatic retry; neither `Replay` nor `Missing` grants fresh dispatch authority.
4. **No live-provider or broader production-deployment proof.** The action witness is the
   offline deterministic fixture through the named FFI and controlled transport.
5. **No global mint/identity guarantee across threads, restarts or hosts.** Local
   issuance/consumption checks and the cross-thread SQL competition do not demonstrate
   cross-process or cross-host races, global permit-ID uniqueness or restart-safe minting.
6. **No privileged SQL-writer resistance.** The role/grant and SQL predicates describe the
   scoped path, not protection against a privileged writer, a bypassed callback, direct
   tampering or untested role combinations.
7. **No independent lease provenance or universal clock guarantee.** The private entry's
   supplied lease is not a separately authenticated lease-admission result. Conservative
   action-edge arithmetic is claimed only inside the private trusted-clock contract: the
   database sample ceiling, maximum `1000 ppm` rate error, no forward database-clock step
   inside the bounded horizon, and lease provenance are stipulated premises. See the R2/F7
   disposition below.
8. **No exhaustive fault or mutation coverage.** The audit kills **80 of 80 registered**
   mutants and carries **4 independently accepted residual behaviours**; that is a census of
   registered mutants, not coverage of every fault. Repeated final-tree runs demonstrate
   repeatability, not independent evidence.
9. **No inference of frozen-semantics changes, G3 closure or G4+ readiness.** The scope
   decision relaxes none of the V25 semantics and settles no unrelated conformance
   finding.

### R2/F7 disposition: closed within the private trusted-clock contract (2026-12-22)

The action-edge lease/clock claim is now made **only** under the private trusted-clock
contract between the owner entrypoint and its controlled database. The independent review
gave a qualified accept on that basis. The measured repair uses a millisecond ceiling for
the op32 database sample, includes ceiling RTT and post-finish elapsed time in the sample
age, applies the checked slow-monotonic reciprocal rate margin for the stipulated maximum
`1000 ppm` rate error, compares freshness using the rate-adjusted total age, accepts exact
expiry/lease equality while rejecting the first overdue/short millisecond, and fails closed
on checked-arithmetic overflow.

The following are **premises**, not independently proved guarantees: the trusted database
sample is bounded by that millisecond ceiling inside its measured round trip; owner
monotonic and database wall-clock rates differ by at most `1000 ppm` over the bounded
sample age; the database wall clock performs no forward step inside the bounded horizon;
and lease provenance remains a trusted private input. Consequently R2/F7 is closed for the
private contract but is **not** a universal clock-agreement claim, not an independent
lease-provenance claim, and not a cross-process/cross-host clock or lease result.

Current supporting counts: measured full-regression total `24 gates / 1213 cases`,
aggregate composition `19/19` (preliminary closeout passed; final same-byte double-run is complete for frozen HEAD `47deacf`; post-documentation verification is complete on HEAD `298279b`); process-wire owner-entry gate
`92` cases (up from `11`; 81 was the pre-integration count), tool-result gate `31` cases (up from `11`), toolchain gate `26` cases (up from `25`), native owner `45`,
permit `123`, export `74`, G3-S5 registry `139`, PostgreSQL ledger `24`, mutation audit `171 cases / 80 registered mutants killed /
4 accepted residual`; independent schema-v3/retry-admission gate `454` cases outside the
regression.

### GC-05 additive schema-v3 / retry-admission status (2026-12-22, partial)

The current tree also contains the additive contract-v2 SQL/profile core and retry
admission step: migration version 10 `0010_exec_obligation_contract_v2`
(`depends_on=(8,)`) binds generated `v29/exec/schema_v3.sql`; migration version 11
`0011_exec_new_attempt_policy` (`depends_on=(10,)`) binds generated
`v29/exec/schema_v3_retry.sql`; and the `g3v2` profile applies `1,2,3,4,5,7,8,10,11`
while legacy `g3`/`g4` remain unchanged. Schema v3 preserves the step-0008 legacy surface, adds
`obligation_receipts_v2` plus strict canonical validation/rendering and contract-v2
response/refusal helpers, and replaces the 18 same-signature entrypoints. Strict bytes are
validated before `jsonb` normalization; payload identity is the digest of strict canonical
payload bytes. Receipt-bearing write/operator/restore admission uses
`(session_user, request_key, method, strict payload digest)` as replay identity: exact
replay is zero-write, mismatched method/payload is zero-write conflict, stale generation or
invalid state is zero-write stale, and validation/policy/not-found/permission failures are
zero-write `{v,ok,error}` refusals. `obligation_get` is a read-only authoritative reread
that does not occupy a request receipt.

The schema-v3 core now also implements production approval/expiry semantics:
`v29_cordis.approval_issue`, `approval_get` and `approval_revoke` are real entrypoints;
boundary admission validates and consumes a live bound approval at the locked admission
checkpoint, serializing with revoke on the `operator_approvals` row (`already_crossed`
after consumption). Expiry is evaluated at that checkpoint; wall-clock expiry after a
successful check does not reverse the admission decision before commit. While admission
budget remains, `obligation_start_compensation` records invalid approval admission as a
durable compensation attempt with budget consumption and a committed `approval_invalid`
receipt.

The schema-v3/ledger core now also implements the production semantics needed by the
compensation, claimed-no-boundary and visibility lanes. The three compensation terminal
entrypoints locate the unique open compensation attempt inside the obligation CAS
transaction and atomically write that attempt's terminal state and `settled_at`; zero or
multiple open attempts are stale zero-write outcomes, while replay and competing terminal
marks remain serialized. `start_compensation` refuses compensation-identity reuse
(original `external_execution_id` or an already-existing execution record) as zero-write
`invalid_args` without an admission attempt, budget debit or receipt. `mark_not_sent`
durably re-reads `execution_records`, `dispatch_boundaries` and `evidence_index` in the
same CAS transaction and permits `resolved_not_sent` only for the claimed/known-not-sent
shape with no boundary, compatible visible evidence, and no contradictory or unreadable
facts. `classify_visibility` and `reconcile_orphan` classify durable facts as
`resolved_not_sent`, `boundary_committed` or honest `unknown` through the closed
transition matrix rather than using the `visibility_unknown` self-loop. In the PostgreSQL
ledger adapter, `record_outcome(known_not_sent)` no longer advances evidence-ready state,
and `settle` dispatches `known_not_sent` to `mark_not_sent` while other outcomes still use
`mark_settled`.

The schema-v3 core now also implements the absent-record not-sent CAS production branch
needed by the claim-CAS lanes. `mark_not_sent` and `reconcile_orphan` may write
`planned -> resolved_not_sent` only when the obligation is still `planned`, an explicit
non-empty `expected_version` exactly matches the generation re-read under lock, the same
transaction holds the obligation row lock/CAS, `execution_count=0`, no boundary exists,
and no restore/owner-generation ambiguity is present. That negative fact and the first
real `PermitSqlAdapter.claim` share the same obligation-row linearization point; the CAS
loser is zero-write and produces no V25 claim/boundary. Any recorded restore epoch or
owner-generation-chain gap is ambiguity and fails closed as zero-write `invalid_state`.
The execution-present branch is unchanged: `mark_not_sent` still requires the strict
claimed/known-not-sent shape, no boundary, compatible visible pre-dispatch evidence, and
no contradictory/unreadable evidence or attempt-set ambiguity.

Migration 11 adds durable `v29_exec.new_attempt_authorizations` and the internal closed
`v29-new-attempt-policy/v1` commit API. Successful admission persists the exact canonical
next record, peer-dedup binding, input/wire-key digests, receipt and derived replay bytes;
exact replay returns the stored replay, payload-mismatched key reuse is conflict, and
refusals are zero-write for authorization, attempt and boundary facts.
`PeerDedupDescriptorBindingV1` is closed to `descriptor_digest`, `wire_key_field`,
`peer_promise=same_key_non_repetition` and its schema constant; the digest must equal the
exact approved `ProcessDescriptorV1` canonical digest, and the wire-key field may only be
`reservation` or a required string in the descriptor args schema. Admission closes the
frozen v1 invoke frames, enforces exact per-attempt reservations, validates descriptor
args/type/required shape, requires canonical argument-byte equality across attempts, and
checks the selected peer-dedup wire-key decoded bytes exactly. A byte difference is
zero-write `Invalid/wire_key_bytes_differ` with no authorization, attempt 2 or boundary.

Trusted retry admission is intentionally narrow: the prior attempt must be
`SETTLED/known_not_sent`, with visible artifact-bound compatible evidence, no boundary or
contradictory/unreadable evidence, no restore epoch or owner-generation gap, unchanged
identity/artifact/retry policy, and explicit `policy_commit=true`. `send_uncertain`,
absent evidence, an already satisfied peer, an existing boundary and restore ambiguity do
not authorize a new attempt. Ledger `claim` remains unchanged for attempt 1. Migration 11
is additive: a frozen legacy chain without `v29_exec.new_attempt_authorizations` keeps the
frozen direct-insert path for a distinct physical attempt. On the `g3v2` chain, where that
table exists, attempt>1 requires `obligation_required=true` and a positive
`expected_obligation_generation` before any write (`retry_obligation_cas_required`
otherwise), then wins the planned-state generation CAS under the obligation row lock. SQL
`new_attempt_authorization_redeem` re-reads the obligation `FOR UPDATE` in the same
transaction, checks execution/obligation binding and the exact post-CAS generation, and
atomically revalidates the locked authorization, inserts the execution and consumes
`issued -> consumed`. Missing/consumed/mismatched authorization, CAS/binding/state mismatch
and concurrent losers create no new attempt.

The current tree additionally implements the op33 compensation action-edge approval
checkpoint as production-partial semantics. `v29_exec.compensation_approval_checkpoint(bytea)`
accepts a strict closed request containing `approval_ref`, `boundary_ref`, `obligation_id`,
`run_id` and `compensation_policy_id`; it locks the exact approval row, validates binding,
revocation and expiry, and requires the approval's `consumed_boundary_ref` to equal the
exact action `boundary_ref` rather than rejecting merely because the approval was consumed.
Python/Rust op33 runs only when the owner create envelope explicitly carries `approval_ref`;
it is ordered after revalidation, the first IDLE check and the action-edge clock check and
before the fixture action/evidence write, with a second IDLE check after checkpoint commit.
Expired, revoked, wrong-binding, wrong-or-missing consumed-boundary, malformed and unknown
results all fail closed before action. This is focused SQL/native evidence only.

This status does **not** close all OA/ES production/vector semantics beyond the required G3
closeout set. The 454-case schema-v3/retry-admission gate is independent and outside the 24-gate regression. Required
vector-lane execution evidence is now complete rather than absent: the independent vector
runner has pass result documents for all twenty-one required lanes (`ES-CANON-001`,
`ES-VERSION-001`, `ES-CONFLICT-001`, `ES-REPLAY-001`, `ES-STALE-001`, `OA-ADMIT-001`,
`OA-ADMIT-REPLAY-001`, `OA-EXPIRY-001`, `OA-VISIBILITY-001`, `ES-BOUNDARY-001`,
`ES-OUTCOME-001`, `OA-CLAIM-CAS-001`, `ES-CLAIM-CAS-001`, `ES-RETRY-001`, `ES-RETRY-002`,
`ES-RETRY-003`, `ES-UNKNOWN-001`, `OA-CLAIMED-NO-BOUNDARY-001`, `OA-COMP-NOTSENT-001`,
`OA-APPROVAL-001` and `OA-EXPIRY-002`). `OA-CANCEL-001` and `OA-RESTORE-001` remain the
two deferred `not_applicable_for_g3` rows. The runner partition is `pass=21`, `not_run=0`,
`not_applicable=2` in the 358-case independent runner gate. Operator/restore vector lanes
outside the required G3 set (including authoritative-reread/cancel interaction and restore
checklist/dispatch-reopen behavior) remain open. GC-05 is **pass in the bounded frozen-byte
closeout-evidence sense** on HEAD `47deacf`; that pass does not close those out-of-scope
production/vector semantics.


### GC-08 additive Cordis settlement projection status (2026-12-22, scoped production pass / overall partial)

The current tree adds migration version 12 `0012_cordis_settlement_projection_v2`
(`depends_on=(7, 8)`), composer-generated `v29/cordis/schema_v3_projection.sql`, the
exact-byte `v29/cordis/guarded_projection_manifest.json`, and the separate `g4v2` profile
`1,2,3,4,5,7,8,9,10,11,12`. Legacy `g3`/`g4` profiles, the frozen Cordis schema files and
the version-6 wasm hole are unchanged. This is additive GC-08 production evidence only;
it does not close GC-07, GC-08 or any vector lane.

`v29_cordis.advance_v2` is deliberately narrow and versioned. `v=1` delegates to frozen
`v29_cordis.advance`; `v=2/class=not_sent` accepts only a closed `{kind,request_key}` body
with the exact claimed token and matching effect kind, then commits terminal `not_sent`
with null outcome/outcome digest. `not_sent` is therefore a versioned additive completion,
not a direct runtime write into frozen `v29_cordis.effects` or `runs`: runtime code has no
direct INSERT/UPDATE path to those tables, and settlement-terminal mutations go only
through `advance`/`advance_v2`. Exact replay uses the existing `v29_cordis.requests` receipt;
stale claims, kind mismatches, malformed closed shapes and request-payload conflicts fail
closed.

`v29/runtime/cordis_sql_driver.py` and `v29/runtime/settlement_projection.py` project a
Cordis effect only after the committed V25 settle receipt exists. The writer re-reads
settle/outcome/execution/obligation/effect facts and requires identity, artifact/input
digest, visibility, settlement state, fence/ticket and claim alignment. `send_uncertain`
uses the frozen v1 `unknown` writer; `known_not_sent` uses `advance_v2`. `responded_ok`
and `responded_error` remain fail closed as `not_run` or refusal when the exact settled
ToolResultRecord is absent, noncanonical, digest/shape-mismatched, or lifecycle-misaligned.
GC-07 now supplies normalized production-shape records from the real process path. The scoped
real-process lanes described below project `responded_ok`/`responded_error` to terminal
`succeeded`/`failed`; the full general lifecycle and all-provider scope remain open, and those
two response classes must still never be fabricated when the exact fact chain is absent.

Worker recovery now tries settlement projection before dispatch. A claimed effect whose V25
settle fact is already committed is recovery-only: it is projected from durable facts and
never re-sent as external IO. If projection cannot prove the fact chain it fails closed or
leaves the claim for recovery; legacy non-projection mode likewise no longer converts
`known_not_sent` into a synthetic model/tool failure. Focused evidence is the 130-case
`v29/tests/test_settlement_projection.py` gate plus the composer exact-byte check; it was 100
cases at the pre-integration writer stage and 92 cases at the initial GC-08-only stage, and
those historical counts are retained. It includes manually seeded exact-record evidence, a
GC-07 normalized production-shape row, and two real `g4v2` process lanes that project
`responded_ok`/`responded_error` to terminal `succeeded`/`failed`.

The measured main-regression total is **24 gates / 1213 cases** with aggregate composition **19/19** (preliminary closeout passed; final same-byte double-run is complete for frozen HEAD `47deacf`; post-documentation verification is complete on HEAD `298279b`), and the
independent schema-v3 gate is 454 cases. The initial migration-12 increment did not change
the then-current `pass=16`/`not_run=5`/`not_applicable=2` partition; after the later vector
stages the current partition is `pass=21`, `not_run=0`, `not_applicable=2`, and
`ES-UNKNOWN-001`, `OA-CLAIMED-NO-BOUNDARY-001` and `OA-COMP-NOTSENT-001` now have OA/ES
vector pass evidence. GC-08 is nevertheless **overall production partial**: the scoped real-process
projection lanes are evidence-backed production pass, but general shapes, vector lanes and the
broader GC-08 production scope remain open; its frozen-byte closeout-evidence row passes on HEAD
`47deacf` without closing those production gaps.

For GC-03 accounting, contract v2 explicitly permits the controlled catalog/profile
exception in root `v29/migrations.py`. Consequently the active invariant is behavioral:
the frozen G1 execution SHA remains `f931811e…`, and G2 must still pass
`g2_accept=pass` plus `g2_evidence=pass` with `8 gates / 2585 cases`. A fresh G2 evidence
digest may change when that permitted source changes; do not claim that every bound source
byte or fresh evidence digest is byte-identical.


### GC-06 native real-process owner wiring status (2026-12-22, production partial)

The current tree also wires vendored `ProcessInvokeExecutor` into `v29_owner_execute` as
GC-06 production-partial evidence. This is not a pass and does not close GC-07, GC-08
or GC-09—GC-11:

- optional internal create-envelope `process_invocation={descriptor,args}` selects the real
  process path; absent invocation keeps the legacy deterministic offline fixture fallback;
- the native wrapper validates exact descriptor/args shape, descriptor/input digest,
  approval/mode binding, per-attempt reservation `v25:<execution_id>:<attempt>`, and the
  reconstructed domain-separated invoke-frame digest before side effects;
- host-local `process_context.trusted_roots` is not durable invocation input. At the action
  edge interpreter/artifact/cwd must be canonical no-symlink trusted-root-contained paths
  with owner/mode and stat/open device+inode consistency; the child receives an exact
  scrubbed fixed-PATH environment and no shell;
- after create-before-claim, boundary visibility, revalidation, trusted clock, actual IDLE
  and optional op33, the real child is spawned exactly once. Strict response-frame decode,
  cap enforcement, raw stdout digest, observation digest/wire hash and external-IO count
  are validated; unknown is not replayed and replay/recovery does not respawn;
- focused owner-entry evidence is `v29/tests/test_g3_process_wire.py` at 92 cases (up from
  11; 72 at the GC-06-only stage and 81 at the pre-integration GC-07 stage), contributing
  +81; together with `test_g3_tool_result.py`
  11→31 (+20) and the toolchain v25-process assertion expansion (`test_g3_toolchain.py` 25→26, +1), the pre-GC-09 projected
  regression total was 1170; GC-09 added evidence 11→27 (+16) and accept 50→73 (+23),
  a then-current S8 increase of 39 to 1209. GC-11 prior-run proof tests then added accept 73→77 (+4),
  so the active count is 1213, while native owner 45, registry 139 and independent schema-v3 454
  remain unchanged.

The remaining GC-06 production limits are explicit: post-boundary `known_not_sent` still lacks
the complete frozen-ledger settlement representation, trusted-root stat/open checks do not
claim the full interpreter/cwd replacement window through `exec`, and GC-06 vector lanes are not
closed. Final frozen-byte closeout evidence is complete for HEAD `47deacf`, but that pass does not
widen these production limits; post-documentation verification is complete on HEAD `298279b`.
GC-06 is therefore **production partial**, not a general production pass.

### GC-07 durable ToolResultRecord lifecycle status (2026-12-22, scoped production pass / overall partial)

The current tree also implements the guard-local/PostgreSQL ToolResultRecord lifecycle on
the real-process owner path. This is scoped production-pass/overall-partial evidence and does not close
GC-07, GC-08 or GC-09—GC-11 overall:

- validated exact raw response-frame bytes are written once to a deterministic
  execution/attempt/payload-digest-addressed private file (`O_EXCL`, 0600); file fsync
  precedes containing-directory fsync. Startup detects an existing valid or corrupt slot
  before ledger mutation/spawn and fails closed into recovery rather than rerunning;
- op31 admits only closed `tool_result` metadata. Before any SQL write, `record_outcome`
  rereads the file outside the transaction, enforces the deterministic filename binding,
  verifies raw and semantic digests, and mirrors the v25 strict response depth/key/error
  profile. A valid op31 transaction writes evidence, outcome receipt and a deterministic
  pending ToolResultRecord atomically;
- success stores normalized canonical semantic JSON; typed error stores exact canonical
  semantic bytes. The raw frame remains guard-local exact evidence authenticated by
  `local_buffer_digest`; public outcome digest authenticates the semantic body consumed by
  settlement projection. Missing bytes or mismatches are never synthesized into success;
- settle revalidates local bytes outside the transaction immediately before the callback,
  then flips pending→settled in the same settlement transaction. Recovery never reruns:
  valid crash-before-PG bytes promote exactly once, repeats replay, post-outcome pending
  rows can finish through ordinary settlement, and corruption/digest/effect mismatch yields
  quarantine plus deterministic residual debt;
- focused evidence is `test_g3_tool_result.py` 31 cases and `test_g3_process_wire.py` 92
  cases, including op31/settle-window corruption, startup corrupt fail-closed/no-respawn,
  exact-byte restore/recovery-settle and strict decoder parity negatives.

The remaining GC-07 production limits are explicit: crash-before-op31 recovery promotes the
ToolResultRecord but does not reconstruct missing evidence/outcome receipt/settle; the
complete owner reconciler/worker loop, general model/provider response shapes, GC-07 vector
lanes and multi-host/cross-host durability remain open. The production recovery-entry and two
crash-window lanes below are evidence-backed scoped production pass, but GC-07 is therefore
**overall production partial**, not a general full production pass; the frozen-byte closeout pass
does not widen those production limits.

### GC-07/GC-08 scoped production integration status (2026-12-22)

The newest scoped lanes are evidence-backed **production pass** without changing the overall
GC-07/GC-08 partial verdict:

- `NativeOwnerExecute.recover` is the production restart/recovery entry. It authenticates the
  digest-addressed guard-local response and invokes `ledger.recover_tool_result`; it does not
  enter process preparation, spawn a child or rerun external action. Non-IDLE, closed or
  autocommit connections are refused; commit failure remains `Unknown` rather than license to
  retry an external effect.
- crash-after-child-before-op31: rollback before the op31 commit leaves exactly one local
  digest-addressed response, zero PostgreSQL tool-result/outcome/evidence rows and spawn count
  one. Startup fails closed as `tool_result_recovery/durable_tool_result_exists`; production
  recovery returns `Promoted`, creates exactly one pending row, repeats as `Replay` without a
  row-count or spawn-count increase, and corrupt bytes return `Quarantined` plus deterministic
  residual debt.
- crash-after-op31-before-settle: rollback before the settle commit leaves a durable pending
  ToolResultRecord and visible outcome receipt with execution `RECEIPTED` and no settle
  receipt. Production recovery uses the ordinary settle path, returns `Settled`, writes exactly
  one settle receipt, advances execution to `SETTLED`, and keeps spawn count at one.
- two real `g4v2` lanes use production `SessionAPI` and the frozen model→tool successor to
  claim a real `tool_call` effect, then execute a real private-fd Python child exactly once
  through `NativeOwnerExecute(process_invocation)`. `responded_ok` stores normalized production
  shape and `responded_error` stores exact canonical semantic bytes; both settle with aligned
  effect identity/digests. `SettlementProjectionWriter` accepts direct input-digest equality or
  a deterministic rebuild/recompute of the domain-separated invoke-frame digest, and projects
  the two lanes to terminal Cordis `succeeded`/`failed`. Projection does not spawn, repeated
  projection is exact replay, and no terminal effect is double-written.
- focused counts: `test_g3_tool_result.py` remains 31 cases; `test_g3_process_wire.py` is 92;
  `test_settlement_projection.py` is 130; `test_g3_pg_ledger.py` is 24; and
  `test_g3_contract_v2.py` is 100.

These lanes do not close general model/provider body shapes, GC-07/GC-08 vector lanes,
multi-host/cross-host durability or the complete owner reconciler/worker loop. They also did not
by themselves close GC-09/GC-10/GC-11; those closeout rows are now pass only because of the separate
final frozen-byte A/B evidence recorded above.

### GC-09 closeout evidence-binding status (2026-12-22, pass / final frozen-byte binding)

The current tree adds additive `v29-g3-closeout-receipt-v2` /
`v29-g3-closeout-coverage-v2` and `v29/exec/accept.py --closeout`. The closed v2 receipt
binds run/verdict/start/finish, final HEAD, HEAD tree digest, tracked working-tree source
digest, Python/Rust/PostgreSQL/platform environment, the complete `g4v2` chain
`[1,2,3,4,5,7,8,9,10,11,12]` and reserved hole `6`, S0–S8 stage counts, full regression
gates/cases/aggregate result/terminal digest, vector manifest SHA/summary digest/runner SHA
and required/deferred/pass/not_run counts, schema_v3/settlement_projection/tool_result/
process_wire focused terminals, both composer checks, key artifact hashes, cleanup proof,
and a domain-separated receipt digest. Coverage fixes GC-01..GC-11 row order and requires
closed status plus non-empty evidence refs per row.

The `--closeout` implementation executes fresh full regression, the 23-vector runner, four
focused gates, two composer `--check`s and a disposable `g4v2` chain apply/destroy cleanup
proof. It parses only fresh terminal/JSON evidence, recomputes HEAD/tree/tracked-source
digests before and after, and fails closed without a green pair on input drift, missing
binding, required failure or vector `not_run`. Writes are append-only private `O_EXCL`/0600
inside a 0700 directory, are reread byte-for-byte and revalidated, and same-run-id rerun is
refused without changing the first evidence bytes. Public output contains only status,
counts and digests.

Focused evidence is `test_g3_evidence.py` **27 cases** and `test_g3_accept.py` **77 cases**
(73 was the implementation-partial point-in-time count; accept previously 50), with the active
measured regression total now **24 gates / 1213 cases** and aggregate composition **19/19**.
The post-implementation-partial code delta is limited to GC-11 prior-run proof tests (accept 73→77, +4) and the pinned Rust environment correction. A real preliminary `--closeout` live-binding run passed with run id
`g3-closeout-prelim-20261222T1725`: 24 gates / 1213 cases, aggregate composition 19/19,
vector partition `pass=21` / `not_run=0` / `deferred=2`, receipt digest
`2d2f3055fa7fcc94f25a1f60a517a3db17d561fabfee0b3df5fd5a35bec0c5bd`, and coverage digest
`a5420b4c370a29ab34a6ecff1e419f7bdea0fac515682f5f49b839059888dadb`; coverage rows are
GC-01..GC-10 `pass` and GC-11 `not_run`. That preliminary coverage partition is retained only as point-in-time history. The final frozen-byte evidence is now the two consecutive complete closeout passes on HEAD `47deacf`: A `g3-closeout-final-20261222T1800-a` (receipt `c9c3353fb73ffcc6aff158bc9f0c71d229f3597f7ed2f7caa534cf313aa2f88d`, coverage `7c923f5c892f7b3df1469cb04367d6642db60bc489ead4d5c57efd6e3f3f9912`) and B `g3-closeout-final-20261222T1800-b` (receipt `8ae173f5d5339429c954d06beb9310806f7c911464373cdc589d42540d335bbc`, coverage `9657a8c81f56e14f880943df9329fffadb85771dcfd824ff39629676efc85112`). Both bind identical `final_head`, HEAD tree and tracked-source digests; each passed `24 gates / 1213 cases`, aggregate `19/19`, and vector partition `pass=21` / `not_run=0` / `deferred=2`; B coverage rows are GC-01..GC-11 all `pass`. GC-09, GC-10 and GC-11 are therefore **pass** for frozen HEAD `47deacf`. This documentation delta is evidence-record-only: the post-documentation HEAD `298279b` received two consecutive verification closeouts, and the final private pair for that tree is the HEAD `298279b` verification pair recorded below.

> Historical-record note: every dated review/candidate/scope-decision subsection below is a
> point-in-time record. Its then-current counts and "open" / "parked" statements are preserved
> unchanged; the active status is the 2026-12-22 summary, the R2/F7 disposition, the
> GC-05/GC-08 status sections, and the scoped GC-07/GC-08 integration status above.

### Review outcome (2026-12-20, fourth review)

| half | verdict | what the review found |
|---|---|---|
| D-G3-01a engineering | **reject** | the acceptance unit is the entire exported ABI, not the named session path. Two legacy exports still turn unvalidated bytes into success: `LedgerTransport::call` treats any non-negative callback return as success, so a fabricated `not-a-state-or-generation` body reaches the exported dispatch as code `0`; and the clock path clamps a 33-byte reply into a 32-byte buffer instead of rejecting it. Also `v29_owner_execute` accepts a fabricated create acknowledgement for the wrong obligation, the A6 negative lanes are absent from the export harness, and the non-owned round-trip ABI evidence is missing |
| D-G3-01b wording | **accept-with-fixes** | the claim, the assumptions and all nine §4 non-claims are present and accurate in this section; no active sentence extends custody beyond option A. The fixes were the two stale custody sentences in the conformance matrices, now corrected |

A **fourth rejection** was warranted for the engineering half. The fix direction is named
by the review: validate the complete response per legacy operation (exact
operation/schema, closed state enum, decimal generation, request association) and only
then map the validated outcome to the ABI return code — the same rule the session path now
follows.

### Review outcome (2026-12-21, fifth review)

Candidate: head `9465c07` (fix `b4071aa`, attempt-4 report). Verdict: **reject — a fifth
rejection warranted.**

| finding | what the review found | minimal fix |
|---|---|---|
| 1 (decisive) | **round-trip exports leave stale success output visible on overall rejection.** `v29_owner_permit_round_trip` returns without writing or clearing `out` on every non-success exit after the claim stage (`v29/exec/native/src/lib.rs:257-258` first-presentation Conflict/Unknown; `:273-274` second-presentation conflict/unknown/contradiction/fresh-mint). A preinitialized buffer therefore keeps the first invocation's real boundary ID byte-for-byte after a rejecting invocation returns code `3`. Matrix A4 explicitly requires initialized-buffer inspection and "no stale facts as current facts" | clear (or write-empty) `out` at entry or on every failure exit; add harness lanes for both round-trip symbols that preload a captured boundary ID before a rejecting invocation |
| 2 | **two exemptions in the mutation audit are false.** `B10-exact-reread-projection` claims a narrow projection mutant "would fail an earlier reread control" — but the record-reread `core_state` projection is consumed at exactly one place, `v29/tests/test_g3_permit_authority.py:565`, the B10 target assertion itself; a mutant confined to the `TypedFacts::RereadRecord` arm (`v29/exec/native/src/pg_owner_ledger.rs:640`) fails exactly line 565 with all controls passing. `B16-missing-reread-typing` claims the perturbation needs both branches; the lane asserts both (`test_g3_permit_authority.py:731-736`), so a single-branch mutant is narrower, not broader — the audit's own `export-missing-conflation` row proves single-branch Missing mutations are constructible and killable | register the B10/B16 mutants or re-justify the exemptions honestly |
| 3 (minor) | stale counts: ledger non-claim 8 still says "43 of 43" (now 56); the G3 conformance matrix still says 20 gates / 591 cases and its S6 row omits the three new gates; `v29/README.md` still carries the pre-split "reopened" framing and 22/632 counts | refresh the stale counts |

What the review confirmed: **A0–A3, A6, A7 met** (inventory 29/21 custody vs 17 no-feature
confirmed; counterexample lanes pass; B13 lock-classification verified live and
mutant-killed); **A4, A5 not met** (finding 1); **A8 not met as claimed** (finding 2);
**B1–B3: no custody extension found** — the nine non-claims are intact, nothing claims
same-process resistance, exactly-once, live-provider proof, cross-process uniqueness,
privileged-writer resistance, clock conservatism or G3 closure. **R2/F7 remains properly
parked.**

### Sixth candidate (implemented 2026-12-21, awaiting sixth review)

Candidate `9f25c33` fixes the two fifth-review findings: the round-trip exports now write
an invocation-local failure body on overall rejection (no stale boundary ID survives in a
preinitialized buffer), and the three falsified `UNWITNESSED` explanations were replaced
with registered witnesses (58 → 60 registered mutants, 10 → 7 unwitnessed). The suite now
also gates the export-contract lane: `24 gates / 953 cases`, aggregate `19/19`.

**Not a closure claim.** The sixth independent review decides; R2/F7 stays parked.

**Reviewer caution (fifth review).** `v29/tests/test_g3_toolchain.py` rebuilds the shared-target
dylib **without** the custody feature, so two gates running concurrently in one checkout can
transiently unload custody symbols; sequential gate order self-heals because each dependent
gate rebuilds. The reviewer's own first native-owner failure was this artifact of its own
concurrency, not a candidate defect. Run the gates sequentially.

### Seventh candidate (implemented 2026-12-21, awaiting seventh review)

The seventh candidate (based on `308b8c4`, with the audit repair integrated by the
orchestrator) addresses the sixth review without changing production code:

- `settle-ack-exact-replay` and `B11-post-claim-ack-no-remint` are now registered witnesses;
- `owner-obligation-cas` is registered as a compound claim-time enforcement witness, with the
  claim narrowed to the combined precheck-plus-rowcount behavior rather than independent
  necessity of each SQL check;
- `owner-repeat-intent-no-action` is split: the durable-intent stage/reason half is registered,
  while only the independent physical no-action half remains residual;
- `owner-unprivileged-role` now names the frozen migration/ACL fabric and the independent
  registry/role-audit gates that own it, instead of invoking an unexplained mutation-model
  exclusion;
- the four residual entries have exact structural anchors and negative self-tests so silent
  source drift fails the audit rather than leaving stale impossibility prose.

Measured independently after integration: mutation audit `cases=145; mutants=64/64;
unwitnessed=4`; permit 123, native-owner 31, export-contract 63; full regression
`gates=24 cases=967`, aggregate 19/19. **Not a closure claim.** The seventh independent review
decides; R2/F7 remains parked.

### Bounded output-locality repair (2026-12-21, after seven-round investigation)

The seven-round investigation found one remaining source-level instance of the round-five
stale-output class: `v29_owner_permit_round_trip_owned` returned `1` for empty execution/idempotency
identities before clearing a reused output buffer. The Deep Plan
`docs/designs/v29-g3-d-g3-01a-output-buffer-initialization-plan-2026-12-21.md` limited the repair to
that output path.

The implementation now clears the owned round-trip output before record construction and returns
the documented delivery error if clearing cannot be delivered. The existing initialized-buffer lane
was extended with both empty-identity sublanes, asserting refusal, no stale boundary ID, and zero
callbacks. The mutation audit assertion inventory was re-anchored from 210 to 214 executed export
assertions; no mutant family, residual, matrix criterion, or production semantics outside that output
path changed. The two active open-issues annotations were also corrected.

Evidence: red-focused exit `1` on the pre-fix bytes; green-focused exit `0` after the repair; export
63, mutation audit `145 / 64-of-64 / 4 residual`, permit 123, native-owner 31; full regression
`gates=24 cases=967`, aggregate 19/19, frozen G1/G2 preserved.

**This is the candidate for the seventh independent review, not a closure claim.** R2/F7 remains
parked; the four residual dispositions belong to that reviewer.

### Seventh-review evidence repair (2026-12-21)

The two A-blocking evidence findings are repaired without production changes:

- every export row now prints structured `expected_code/status/reason` and
  `actual_code/status/reason`; all 64 rows carry the six fields;
- `a4_post_good_local_rejection` reuses a live session after a real committed boundary, then
  proves a second claim is locally refused as `1/Invalid/outstanding_claim` with zero new
  callbacks, zero rows for the second execution, and stale success replaced;
- the mutation audit's export assertion cardinality and physical line inventory are re-anchored
  to the final test bytes (225 executed export assertions); no mutant family or residual changed.

Measured independently after integration: export 64, mutation audit `145 / 64-of-64 / 4 residual`,
permit 123, native-owner 31; full regression `gates=24 cases=968`, aggregate 19/19, frozen G1/G2
preserved. The active documentation contradictions named by the seventh review were synchronized
in `7b32604`.

**A and B accepted at `47d330b`.** The four residual dispositions were independently accepted; R2/F7 remains parked and G3 is not closed by this deviation alone.

### Re-review outcome (2026-12-21, candidate `794c9f7`)

**Re-review at `794c9f7`: A / engineering — accept; B / documentation — reject on four one-line status contradictions only. Final confirmation at `47d330b`: A — accept; B — accept.**

The reviewer independently confirmed the structured expected/actual triples are runtime-derived,
the post-good local-rejection lane proves every required observation, all 64 rows pass, the four
residual dispositions are valid, and all five gates are green (`24 gates / 968 cases`, aggregate
19/19). It found no wrong-reason kill, goalpost movement, custody overclaim, or new engineering
obligation. R2/F7 remains parked.

The four B findings were stale active wording, not missing evidence: the ledger intro, the
open-issues D-G3-01a row, the G4 inherited qualifier, and the README qualifier. Those statements
were synchronized in `47d330b`. The original reviewer then confirmed B1/B2/B3 PASS and gave final
A/B acceptance. **No G3 closure is claimed; R2/F7 remains parked.**

### Review outcome (2026-12-21, seventh review)

Candidate `a009eee`. Verdicts: **A / engineering — reject (still open under the fixed matrix); B /
documentation — reject (still open)**.

The reviewer found **no new ABI behavior counterexample**. It independently passed the raw
initialized-buffer probes, replayed the R1 mutant and one non-R1 mutant with right-reason kills,
accepted all four residual dispositions, and confirmed A0, A7, A8, B1 and B3. The rejection is
narrower and evidentiary:

| # | finding | required correction |
|---|---|---|
| 1 | Export rows do not print the matrix-required expected and actual `code/status/reason` triples; they print free-form `projection`/`durable` strings | emit structured expected/actual triples on every row and re-anchor the audit |
| 2 | A4 lacks a candidate-harness lane that reuses a live session after a good response and then performs a **local** rejection; the reviewer's manual probe passed, but the required witness is absent from the manifest | add the post-good local-rejection lane with zero new callbacks/rows and stale-output replacement |
| 3 | README and G4 matrices say a sixth candidate is in progress; the G3 matrix names `45e6b8a`; the actual reviewed head was `a009eee` | synchronize active status text; preserve historical reports |

**D-G3-01a and D-G3-01b remain open.** No production behavior defect was found in this review;
the remaining work is evidence presentation plus one missing harness lane and status
synchronization. R2/F7 remains parked and no G3 closure is claimed.

### Review outcome (2026-12-21, sixth review)

Candidate `a3b3cfa`. Verdict: **reject — a sixth rejection is warranted.**

**The rejection is not a new ABI counterexample.** The review says the stale-output defect
appears genuinely fixed and the export behavior is failure-monotone: **A0–A7 met** (A4
probed with raw initialized-buffer ABI calls on both round-trip symbols; A5 both round trips
have positive/replay/rejection coverage; A6 legacy lanes pass; A7 real-SQL permits pass).
**A8 is not met** and **B1 met, B2/B3 not met**:

| # | finding | what the review showed |
|---|---|---|
| 1 | `settle-ack-exact-replay` exemption is false | a settle-specific arm mutant (`pg_owner_ledger.rs:1273-1277` exporting `Replay` as `Committed`) was killed at `test_g3_permit_authority.py:911-918` with the setup and initial ACK-loss control intact |
| 2 | `B11-post-claim-ack-no-remint` exemption is false | the ledger duplicate/identity preimage (`ledger.py:393-403`) killed the B11 retry assertion at `test_g3_permit_authority.py:584-586`; shared preimages across lanes are explicitly permitted by the audit itself |
| 3 | `owner-obligation-cas` exemption is false | disabling the stale-generation precheck and matching rowcount check (`ledger.py:405-414`) killed the native-owner CAS lane; `stage='boundary'` shows the claim-stage stop is load-bearing even though a downstream guard later blocks action |
| 4 | `owner-repeat-intent-no-action` is unproven rather than adjudicated | a narrow stage/reason kill exists at `test_g3_native_owner.py:199-204`; the physical no-action half may still be structural, but the blanket impossibility claim is unsubstantiated |
| 5 | active documentation contradicts the census | `v29-g3-conformance-matrix.md` and `v29-open-issues-2026-12-21.md` still said 56/10 while the ledger said 60/7 (fixed after this review) |

The review also assessed the seven remaining exemptions: `B5-rust-missing-permit-custody`
and `owner-boundary-ack-no-action` are plausibly structural; `owner-unprivileged-role`'s
reason ("outside the production mutation model") is too shallow and needs the frozen
schema/ACL argument stated; the other four are the findings above.

What the review confirmed as materially better than the fifth candidate: the round-trip
stale-output defect fixed at the ABI for both symbols and both presentation positions; the
export inventory complete at 29 custody exports / 21 status-bearing; the export-contract
gate genuinely inside the 24-gate / 953-case profile; the former B10/B16 exemptions now
registered and killed; real-SQL authority/replay/lock-classification/transaction/role lanes
green through G3-S8 with frozen G1/G2 preserved. Disqualifying moves: wrong-reason kills
**not found**; "calling a narrow witness impossible without ruling it out" **present**;
goalpost movement **not found**. R2/F7 remains correctly parked.

**D-G3-01a remains open** (sixth rejection). **D-G3-01b** is accepted once a reviewer
confirms the wording fixes.

## D-G3-01 scope decision (owner, 2026-12-20): trusted-path custody

Following the root-cause investigation (`docs/reviews/v29-g3-d-g3-01-root-cause-2026-12-20.md`)
and the Oracle ruling that the deviation must be split rather than the frozen semantics,
the owner selected **option A**:

> Custody is claimed as **opaque, non-copyable permit custody on the named trusted owner
> path**, with PostgreSQL deciding durable authorization and uniqueness. The project
> does **not** claim custody as an authority boundary against arbitrary in-process code;
> resisting arbitrary native code that controls the same process requires a separate
> isolation boundary and is out of scope for G3.

Two consequences, both recorded here rather than in a fourth closure attempt:

1. **D-G3-01a** — the export contract must be failure-monotone: a validated Rust
   rejection may never surface as an exported `Committed`, and only validated facts may
   appear in success responses (`v29/exec/native/src/lib.rs:354-364` is the site where the
   failure currently stops propagating). This is closable by engineering.
2. **D-G3-01b** — the claim wording must match the scope above, including what is
   explicitly not claimed. This is a documentation decision, already made.

**The acceptance matrix for both halves will be authored by someone who did not implement
the candidate**, per the Oracle's requirement. Until that matrix exists, work on D-G3-01
counts as engineering progress, not as a closure attempt.

## D-G3-02 (severity C, closed): the G3 receipt records the composition, not the commit

The G3 receipt and coverage pair is written to `v29/.scratch/receipts/` at mode 0600 and
is deliberately **untracked**: it records one run of the profile (run id, per-stage case
counts, digests), and committing it would turn a reproducible observation into a stale
artifact. The stable evidence is the gate sequence and the matrix in
`v29-g3-conformance-matrix.md`, both of which are versioned.

Closed by construction: `test_g3_accept.py` asserts the pair is private and outside
version control, and `tools/check_g3_regression.py` re-runs the frozen G1 vector evidence
and the G2 behavioral evidence on every stage.

<!-- BEGIN A5 2026-12-28 RECONCILIATION -->
## A5 2026-12-28 — G3 计数坐标、向量分母、已接受残余与后继时点

本节只补坐标与范围，不改写上文任何一行，也不重新打开 D-G3-01 或任何 GC 行。

### A5.1 本 gate 的计数字母（frozen HEAD `47deacf`）

| 量 | 值 | 坐标 |
|---|---|---|
| regression | **24 gates / 1213 cases** | 冻结 HEAD `47deacf` 上 A/B 两次完整 closeout（`g3-closeout-final-20261222T1800-a`/`-b`）；见本文件开头 §Final frozen-byte closeout evidence record 与 `docs/reviews/v29-g3-closeout-matrix-2026-12-22.md:7-16` |
| aggregate composition | **19/19** | 同上；19 = 15 个 G3 项 + 4 个 G4 项（`docs/reviews/v29-g4-conformance-matrix.md:19-21`） |
| vector partition | **pass=21 / not_run=0 / deferred=2** | 同上；deferred 两条为 `OA-CANCEL-001`（defer to G4/G8）与 `OA-RESTORE-001`（defer to G8），见 `docs/reviews/v29-g3-closeout-matrix-2026-12-22.md:42-47` |
| coverage rows | **GC-01…GC-11 全 pass**（B run） | `docs/reviews/v29-g3-closeout-matrix-2026-12-22.md:26-40` |
| 21 条 required lanes | 见上引 closeout §2 GC-05 行；首个 5 条为 ES lanes，其余含 `OA-ADMIT-001`、`OA-ADMIT-REPLAY-001`、`OA-EXPIRY-001`、`OA-VISIBILITY-001`、`ES-BOUNDARY-001`、`ES-OUTCOME-001`、`OA-CLAIM-CAS-001`、`ES-CLAIM-CAS-001`、`ES-RETRY-001/002/003`、`ES-UNKNOWN-001`、`OA-CLAIMED-NO-BOUNDARY-001`、`OA-COMP-NOTSENT-001`、`OA-APPROVAL-001`、`OA-EXPIRY-002` | 本文件 §Inherited G3 qualifier 段（`docs/reviews/v29-g4-deviation-ledger.md:329-334` 为同一清单的可读副本） |
| documentation-only 后的新 HEAD | `298279b`，已连续两次 verification closeout；`47deacf` pair 为前一次记录 | 本文件开头 §Final frozen-byte closeout evidence record 第 3 段 |
| 独立 schema-v3 gate | `v29/tests/test_g3_schema_v3.py` **454 cases**，不在 24-gate regression 内、不计入 1213 | `docs/reviews/v29-g3-conformance-matrix.md:40` |

### A5.2 与后继 G5 时点 `26/1318` 的区别（不同分母，不可互换）

G3 自身收口证据固定在 `47deacf`（及 `298279b` 文档后验证）的 **24 gates / 1213 cases**。后继 `tools/check_g3_regression.py --through G3-S8 --full` 的 **26 gates / 1318 cases** 是同一 runner 在 **D-G2-17 v3 successor contract** 生效后的新分母（两份 G2 live pins 被更新，active G3 contract 由 v2 升为 v3），首次记录于 `docs/plans/v29-m2-cordis-ports-real-authority-2026-12-24.md:9,84`，并在 G5/G5H 阶段继续作为保护性基线：`docs/reviews/v29-g5-admission-conformance-matrix.md:31`、`docs/reviews/v29-g5-conformance-matrix.md:70` 均为 `g3_regression=pass through=G3-S8 gates=26 cases=1318`。

因此：

- **不得**用 `26/1318` 重述 G3 的 closeout 分母，也**不得**用 `24/1213` 声称 G5 阶段回归；
- aggregate composition 在两套分母下都是 **19/19**（同一 19 项聚合清单）；
- G3 的 `pass=21 / not_run=0 / deferred=2` 与 G5 的 own vectors 是不同 manifest，不可互相替代。

### A5.3 已接受项（保留，不改写）

| 项 | 现行状态 | 说明 |
|---|---|---|
| `D-G3-01a`（engineering half，failure-monotone export） | **accepted** | `794c9f7` 修复、review re-accept、`47d330b` 文档最终确认；七个正式 rejection 保留为历史（本文件 §D-G3-01 开头） |
| `D-G3-01b`（wording half） | **accepted** | 同上 |
| `R2/F7` | **只在 private trusted-clock contract 内关闭** | `1000 ppm` 速率界、no-forward-step database clock、lease provenance 都是合同 premises，不是 universal guarantee（本文件 §R2/F7 disposition） |
| 四条已接受 mutation 残余 | **accepted**，仍是残余 | 精确 ID（`v29/tests/check_g3_d_g3_01_mutations.py:250-255` 的 `REQUIRED_UNWITNESSED`）：`B5-rust-missing-permit-custody`、`owner-boundary-ack-no-action`、`owner-unprivileged-role`、`owner-repeat-intent-no-action`；计数为 `171 cases / 80 registered mutants killed / 4 accepted residual`（本文件 §D-G3-01 non-claim 8 与 §R2/F7 计数行）。**这四条不得改写成"全部行为均有 witness"** |
| 删除任一残余或削弱结构锚点 | 视为校验失败 | `check_g3_d_g3_01_mutations.py:247-249` 明确：从两个可变字典删除残余、或丢掉 anchor，是 validation failure 而不是静默缩范围 |

### A5.4 与 G7 的关系

同步 Host Import 对 G3 后续全量产品能力无已知直接依赖（`docs/reviews/v29-pre-g7-debt-audit-2026-12-28.md` §G3、G3s 与 G4 表首行）。仅在 G7 纳入 post-commit V25 continuation 时，才需按所选平台、owner 形态、重启与 projection 路径补证，并保持 GC-05…GC-08 原有 coverage 限定。

### A5.5 边界

- 本节不关闭任何 GC 行、不改写 D-G3-01 的 accepted 判定、不把 scoped production qualifier 扩大为生产就绪。
- `docs/reviews/v29-g3-closeout-matrix-2026-12-22.md` 被 `v29/exec/accept.py` 列为 G3 closeout 的冻结来源文件之一（其 digest 参与 source binding），A5 **不改动**该文件；如需在 closeout matrix 内补同类坐标说明，交付文档给出未应用 patch 内容。

<!-- END A5 2026-12-28 RECONCILIATION -->
