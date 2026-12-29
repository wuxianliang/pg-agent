# V29 G4 deviation ledger

## Final frozen-byte closeout evidence record (2026-12-22 18:00)

This section is an **evidence-record-only documentation update**. It changes no code and is not itself part of the verified frozen bytes. On frozen HEAD `47deacf`, two consecutive complete closeout runs passed:

- run A `g3-closeout-final-20261222T1800-a`: receipt digest `c9c3353fb73ffcc6aff158bc9f0c71d229f3597f7ed2f7caa534cf313aa2f88d`; coverage digest `7c923f5c892f7b3df1469cb04367d6642db60bc489ead4d5c57efd6e3f3f9912`;
- run B `g3-closeout-final-20261222T1800-b`: receipt digest `8ae173f5d5339429c954d06beb9310806f7c911464373cdc589d42540d335bbc`; coverage digest `9657a8c81f56e14f880943df9329fffadb85771dcfd824ff39629676efc85112`.

The two runs bind exactly the same `final_head`, HEAD tree digest, and tracked working-tree source digest. Each passed regression `24 gates / 1213 cases`, aggregate composition `19/19`, and vector partition `pass=21 / not_run=0 / deferred=2`. Run B's coverage rows are GC-01 through GC-11 all `pass`. Accordingly, GC-09/GC-10/GC-11 are active `pass`, and overall G3 may be stated as **full-scope closeout evidence complete for frozen HEAD `47deacf`**.

This evidence status does not widen the technical claims: it does not imply G4/G5 readiness, exactly-once external effects, multi-host/cross-host behavior, universal clock agreement, independent lease provenance, live provider/network IO, hostile-native-caller resistance, or a general-purpose PostgreSQL `LedgerPort`. Because the present documentation-only delta changes tracked bytes, the resulting new HEAD `298279b` received two consecutive verification closeout runs; the final private receipt/coverage pair for the post-documentation tree is bound to HEAD `298279b`; the `47deacf` pair remains the prior record. Earlier stage-by-stage passages that describe preliminary implementation, `not_run`, or final-closeout-pending status are point-in-time history; the active closeout status is defined by this record and the closeout matrix's required rows, while the scoped production qualifiers remain unchanged.

## D-G4-01 (severity C, recorded): G4's DDL lives in the single version-9 file under `v29_cordis`

**Finding.** The design's G4 file set names `v29/runtime/schema_v1.sql` as the
SQL artifact, while V29 §10.4 describes that filename as the `v29_obs`
projection/outbox step. G4 nevertheless needs authoritative session/barrier
functions and V24-compatible additive run columns.

**Resolution.** Step 9 (`0009_runtime_agent_run`) is the single G4 SQL file and
is guarded by `v29/runtime/guarded_ddl_manifest.json`. It contains only
V24-compatible additive columns on the existing `v29_cordis.runs` table,
G4 functions owned by `v29_cordis_executor`, and a run revision/terminal guard.
It creates **no new `v29_cordis` table**, no second session schema and no
second receipt store. The alternative (a second G4 SQL file outside the
declared target set) was rejected.

## D-G4-02 (severity C, recorded): G1 unknown-version probes move with later registered versions

**Finding.** Two frozen G1 checks originally used version 9 as an "unknown version" probe:
`v29/tests/test_contracts.py` and the G1 negative matrix in
`v29/migrations.py`. G4 registers version 9, so those probes are no longer
unknown.

**Resolution.** At G4 closeout the probes moved to then-unregistered version 10
(`0010_unknown`). The G1 static check that required later-gate runtime files to be absent
was replaced by the semantic check that the `g1` profile still loads exactly `1..5` and
never loads later versions; `v29/wasm` remains absent. The G1 schema, five closed vectors,
receipt format and
`execution_sha256=f931811e0826bd0e88f9d73491f8b035244295759ad1df07fdea6b03da1b0978`
are unchanged. This is test/profile maintenance, not a G1 contract change.

**2026-12-22 maintenance note.** The separate additive GC-05 schema-v3/retry increments
register version 10 (`0010_exec_obligation_contract_v2`) and version 11
(`0011_exec_new_attempt_policy`) for the `g3v2` profile; the additive GC-08 settlement
projection registers version 12 (`0012_cordis_settlement_projection_v2`) for the distinct
`g4v2` profile. The unknown-version probes therefore use unregistered version 13
(`0013_unknown`) in the current tree. This does not re-open D-G4-02 and does not alter the
G1 execution SHA or the legacy `g3`/`g4` profiles.

## D-G4-03 (severity C, open): interaction production, active-steer consumption and cancel-aware seal are not delivered

**Finding.** The frozen G2 loop cannot produce the design's waiting-interaction
output: `model_receipt_valid(success)` requires `result.interaction = null`.
The G2 run writer also has no pending-steer consumption or cancel-aware close.

**Resolution / non-claim.** G4 implements the public `respond` verb against an
existing authoritative waiting interaction and fully implements terminal
successor steering. Active `steer` records the V24-compatible `pending_steer`
value and advances the run generation, but does **not** claim background
consumption or a new model continuation. Session `cancel` records the accepted
intent and cancels ready children; a claimed child's later success can still
race a terminal seal. The G4 gate's cancel vector is therefore the no-claimed-
child vector. Operator `run_cancel`, `run_reconcile` and `run_compensate` remain
outside G4.

**Why not fix in G4.** Adding interaction output, pending-steer consumption or
cancel-aware close to G2 would require changing the frozen G2 run writer or
introducing a second loop writer. Both violate the single-writer boundary and
the "reuse the ported loop" rule.

## D-G4-04 (severity C, open): pending/unknown request-receipt history is not implemented

**Finding.** V29 §9.1 defines an append-only receipt history for pending,
committed and linked terminal outcomes. G4 uses the existing
`v29_cordis.requests` row for committed `start`/`cancel`/`steer`/`respond`
replay/conflict.

**Resolution / non-claim.** Same-key/same-payload replay, same-key/different-
payload conflict, and same-client-key/new-key `session_exists` are implemented
and tested. Pending → linked terminal history and operator `request_resolve`
are not implemented and are not claimed. No second receipt table was added.

## D-G4-05 (severity C, open): `teardown_uncertain` has no operator `barrier_resolve`

**Finding.** G4's barrier emits the durable `teardown_uncertain` response and
does not write a ready witness while the original resource is live.

**Resolution / non-claim.** Recovery is proved by rechecking and releasing the
original resource identity; the operator `barrier_resolve` verb and its
evidence override are not implemented. This is a G4 non-claim, not a claim
that the barrier can publish a successor while teardown is uncertain.

## D-G4-06 (severity C, open): G4 starts runs directly rather than through a G2 `run_start` successor

**Finding.** The frozen G2 activation path creates a `run_start` successor only
for a `chat_tool` policy install, and fresh non-neutral policy/overlay installs
are rejected by the B5 admission boundary.

**Resolution / non-claim.** G4's `session_start` creates the first run, its run
pins and the first model effect directly through the G2 run/binding helpers,
then writes the session binding and receipt in the same authority transaction.
It does not fabricate an activation-time `run_start` effect. The run/model/tool
settlement loop itself remains the G2 writer.

## D-G4-07 (severity C, open): `wait` re-reads the authority without a LISTEN/NOTIFY subscription

**Finding.** V27's API and the design describe check → subscribe → authoritative
re-read for `wait`. G4's Python façade performs bounded authoritative re-reads
with a clock/sleep loop and validates each response; there is no PostgreSQL
LISTEN/NOTIFY subscription.

**Resolution / non-claim.** Cursor advancement, wake reason (`terminal`,
`interaction`, `epoch`, `event`, `none`) and timeout-as-success are implemented
and tested. Notifications never advance a cursor, and no subscription is
claimed.

## D-G4-08 (severity C, open): `respond` exists but model-originated waiting interaction is not claimed

This is the public-API side of D-G4-03. The G4 gate seeds an authoritative
waiting interaction to prove exact matching and one model continuation; it does
not claim that the frozen G2 model receipt can create a waiting interaction.
`interaction_mismatch` is in the closed error set and is returned for a
non-matching or non-waiting run.


## GC-08 additive settlement-projection qualifier (2026-12-22, scoped production pass / overall partial)

The current tree contains additive migration version 12
`0012_cordis_settlement_projection_v2` (`depends_on=(7, 8)`), composer-generated
`v29/cordis/schema_v3_projection.sql`, exact-byte `guarded_projection_manifest.json`, and
the distinct `g4v2` profile `1,2,3,4,5,7,8,9,10,11,12`. This is outside the legacy G4
acceptance profile and does not rewrite the frozen G4 chain, frozen Cordis schema files,
legacy `g3`, or the version-6 wasm hole.

`v29_cordis.advance_v2` is a narrow versioned writer. `v=1` delegates to frozen
`v29_cordis.advance`; `v=2/class=not_sent` accepts only the closed `{kind,request_key}`
body with the exact claim token and matching effect kind, then commits terminal `not_sent`.
That completion is additive rather than a direct runtime write into frozen
`v29_cordis.effects`/`runs`: the runtime driver/projection/worker path has no direct table
write channel, and settlement-terminal mutation goes only through `advance` or
`advance_v2`. Exact replay/conflict remains receipted through the existing
`v29_cordis.requests` row; stale token, kind mismatch, malformed shape and conflicting
payloads fail closed.

`CordisSqlDriver` and `SettlementProjectionWriter` project only committed V25 settlement
facts after re-reading and aligning settle/outcome/execution/obligation/effect identity,
digest, ticket/fence and claim state. `send_uncertain` uses frozen v1 `unknown`;
`known_not_sent` uses `advance_v2`; `responded_ok`/`responded_error` remain `not_run` or
refusal whenever the exact settled ToolResultRecord is missing, noncanonical,
digest/shape-mismatched, or lifecycle-misaligned. GC-07 now supplies a normalized production-shape record from the real
process path. Scoped real-process lanes now project the two response classes to terminal
`succeeded`/`failed`; the full general lifecycle and all-provider scope remain open, and those
response classes must not be fabricated when the exact fact chain is absent. Worker recovery tries
projection before dispatch; recovery-only effects are never re-sent as external IO, and
legacy non-projection mode no longer rewrites `known_not_sent` as failure.

The focused evidence is `v29/tests/test_settlement_projection.py` at 130 cases plus the
composer exact-byte check; it was 100 cases at the pre-integration writer stage and 92 cases
at the initial GC-08-only stage, and those historical counts are retained. It includes manually
seeded exact-record evidence, a GC-07 normalized production-shape positive, and two real
`g4v2` process lanes that project `responded_ok`/`responded_error` to terminal
`succeeded`/`failed`. GC-08 therefore remains
**overall production partial**, with scoped production-pass lanes. The current measured regression total is 24 gates / 1213
cases with aggregate composition 19/19 (preliminary closeout passed; final same-byte double-run is complete for frozen HEAD `47deacf`; post-documentation verification is complete on HEAD `298279b`), the independent schema-v3 gate is 454 cases, and the vector partition is
`pass=21`/`not_run=0`/`not_applicable=2`. `ES-UNKNOWN-001`,
`OA-CLAIMED-NO-BOUNDARY-001` and `OA-COMP-NOTSENT-001` now have OA/ES vector pass evidence.
That still does not close GC-08 in production-scope terms: general provider/model shapes, GC-08 vector lanes,
the remaining GC-07 durable ToolResultRecord lifecycle scope and the broader GC-08 production scope remain open;
the frozen-byte closeout-evidence row passes on HEAD `47deacf` without closing those gaps.

## GC-06 native real-process qualifier (2026-12-22, production partial)

The inherited G3 baseline now also includes GC-06 production-partial wiring of vendored
`ProcessInvokeExecutor` into `v29_owner_execute`. Optional internal create-envelope
`process_invocation={descriptor,args}` selects the real-process path; absent invocation
keeps the legacy deterministic offline fixture fallback. The native wrapper validates
typed descriptor/args, descriptor/input digest binding, approval/mode binding, the
per-attempt reservation and the reconstructed invoke-frame digest before side effects.
Host-local `process_context.trusted_roots` is action-edge context rather than durable
invocation input.

At the action edge, interpreter/artifact/cwd must be canonical no-symlink paths inside
trusted roots with owner/mode and stat/open device+inode consistency. The child receives
an exact scrubbed fixed-PATH environment, is not run through a shell, and is spawned at
most once after create-before-claim, boundary visibility, revalidation, trusted-clock,
actual-IDLE and optional op33 checks. Strict response-frame decode, caps, raw stdout
digest, observation digest/wire hash and external-IO count are validated; unknown is not
replayed and replay/recovery does not respawn. The focused owner-entry gate is
`v29/tests/test_g3_process_wire.py` at 92 cases, up from 11; it was 72 at the GC-06-only
stage and 81 at the pre-integration GC-07 stage. Together with `test_g3_tool_result.py`
growing from 11 to 31 and `test_g3_toolchain.py`
growing from 25 to 26 cases after the new v25-process assertion, these account for the historical
1068→1170 pre-GC-09 projection increase; GC-09 then added evidence 11→27 (+16) and accept 50→73 (+23),
a then-current total S8 increase of 39 to 1209. GC-11 prior-run proof tests then added accept
73→77 (+4), making the active count 1213.

This qualifier must not be read as a general GC-06 production pass. Post-boundary `known_not_sent`
ledger representation, complete replacement-window closure, GC-06 vector lanes and the remaining GC-07
durable ToolResultRecord lifecycle production scope remain open. The completed frozen-byte closeout
does not widen those production limits.

## GC-07 durable ToolResultRecord lifecycle qualifier (2026-12-22, scoped production pass / overall partial)

The inherited G3 baseline now also includes GC-07 scoped production-pass/overall-partial durable lifecycle
semantics. Validated exact raw response-frame bytes are written once with `O_EXCL`/0600 to a
deterministic execution/attempt/payload-digest-addressed private guard-local file, with file
fsync before containing-directory fsync. Startup checks that exact slot before ledger
mutation/spawn and fails closed on valid-existing or corrupt evidence. Closed op31 metadata carries the path,
effect, raw-frame digest, semantic response digest and outcome. Before SQL writes,
`record_outcome` enforces deterministic filename binding, strict v25 response depth/key/error
profile, exact local bytes and digest/outcome alignment, then writes the deterministic
pending ToolResultRecord atomically with evidence/outcome receipt.

Success stores normalized canonical semantic JSON; typed error stores exact canonical
semantic bytes. Settlement revalidates guard-local bytes outside the transaction immediately
before the settle callback, then flips pending→settled in the settlement transaction.
Recovery never reruns: valid crash-before-PG bytes promote exactly once, repeated recovery
replays, post-outcome pending rows may finish through ordinary settlement, and corruption or
digest/effect mismatch produces quarantine plus deterministic residual debt. Focused evidence
is `test_g3_tool_result.py` 31 cases and `test_g3_process_wire.py` 92 cases.

This qualifier must not be read as a general full GC-07 production pass. `NativeOwnerExecute.recover` and the two
crash-window lanes below are evidence-backed scoped production pass, but crash-before-op31
recovery does not reconstruct missing outcome evidence/receipt/settle; the complete owner
reconciler/worker loop, general provider/model response shapes, GC-07 vector lanes and
multi-host/cross-host durability remain open; the frozen-byte closeout pass does not widen this
production-partial verdict.

## GC-07/GC-08 scoped production-integration qualifier (2026-12-22)

The newest scoped lanes are evidence-backed **production pass** for their exact scope only;
they do not close the broader production scope of GC-07/GC-08:

- `NativeOwnerExecute.recover` is the production restart/recovery entry. It authenticates the
  digest-addressed guard-local response and invokes `ledger.recover_tool_result`; it does not
  enter process preparation, spawn or rerun a child. Non-IDLE, closed or autocommit connections
  are refused, and commit failure remains `Unknown` rather than a retried external effect.
- Crash-after-child-before-op31: rollback before the op31 commit leaves exactly one local
  digest-addressed response, zero PostgreSQL tool-result/outcome/evidence rows and spawn count
  one. Startup fails closed as `tool_result_recovery/durable_tool_result_exists`; production
  recovery returns `Promoted`, creates exactly one pending row, repeats as `Replay` without a
  row-count or spawn-count increase, and corrupt bytes return `Quarantined` plus deterministic
  residual debt.
- Crash-after-op31-before-settle: rollback before the settle commit leaves a durable pending
  ToolResultRecord and visible outcome receipt with execution `RECEIPTED` and no settle receipt.
  Production recovery uses the ordinary settle path, returns `Settled`, writes exactly one
  settle receipt, advances execution to `SETTLED`, and keeps spawn count at one.
- Two real `g4v2` lanes use production `SessionAPI` and the frozen model→tool successor to claim
  a real `tool_call` effect, then execute a real private-fd Python child exactly once through
  `NativeOwnerExecute(process_invocation)`. `responded_ok` stores normalized production shape and
  `responded_error` stores exact canonical semantic bytes; both records settle with aligned
  effect identity/digests. `SettlementProjectionWriter` accepts direct input-digest equality or
  deterministic invoke-frame rebuild/recompute, then projects the lanes to terminal Cordis
  `succeeded` and `failed`. Projection does not spawn, repeats as exact replay, and never
  double-writes terminal state.
- Focused counts: `test_g3_tool_result.py` remains 31, `test_g3_process_wire.py` is 92,
  `test_settlement_projection.py` is 130, `test_g3_pg_ledger.py` is 24, and
  `test_g3_contract_v2.py` is 100.

The scoped recovery-entry/pending-promotion/pre-settle-recovery lanes are therefore GC-07
production pass, and the scoped real-process responded lanes are GC-08 production pass. Overall
GC-07/GC-08 remain production-partial pending general provider/model shapes, vector lanes, the
complete owner reconciler/worker loop and multi-host scope. Completion of the frozen-byte closeout
rows does not close those production-scope gaps; post-documentation verification is a separate
evidence-binding step.

## GC-09 closeout evidence-binding qualifier (2026-12-22, pass / final frozen-byte binding)

The inherited G3 baseline now includes additive `v29-g3-closeout-receipt-v2` /
`v29-g3-closeout-coverage-v2` and `v29/exec/accept.py --closeout`. The receipt binds final
HEAD, HEAD tree digest, tracked working-tree source digest, Python/Rust/PostgreSQL/platform
environment, the full `g4v2` chain `[1,2,3,4,5,7,8,9,10,11,12]` with reserved hole `6`,
S0–S8 stage counts, regression/aggregate terminal facts, vector manifest/summary/runner
digests and required/deferred/pass/not_run counts, schema_v3, settlement projection,
tool-result and process-wire focused terminals, both composer checks, artifact hashes,
cleanup proof and a domain-separated receipt digest. Coverage fixes GC-01..GC-11 row order
and requires closed rows with non-empty evidence refs.

The implementation runs fresh regression, vector, focused-gate, composer and disposable
`g4v2` chain cleanup producers; it parses only fresh terminal/JSON evidence, recomputes
HEAD/tree/tracked-source digests before and after, and fails closed without a green pair on
input drift, missing binding, failure or vector `not_run`. Evidence files are private
append-only `O_EXCL`/0600 beneath a 0700 directory, are reread byte-for-byte and
revalidated, and same-run-id rerun is refused without overwriting the first bytes. Public
stdout carries only status/count/digest.

Focused evidence is `test_g3_evidence.py` 27 cases (11→27, +16) and `test_g3_accept.py`
77 cases (50→73, +23 at the implementation-partial point; then 73→77, +4 for GC-11
prior-run proof tests), with active measured regression total now 24 gates / 1213 cases.
The post-implementation-partial code delta is limited to GC-11 prior-run proof tests (accept 73→77, +4) and the pinned Rust environment correction. A real preliminary `--closeout` live-binding run passed with run id
`g3-closeout-prelim-20261222T1725`: 24 gates / 1213 cases, aggregate composition 19/19,
vector partition `pass=21` / `not_run=0` / `deferred=2`, receipt digest
`2d2f3055fa7fcc94f25a1f60a517a3db17d561fabfee0b3df5fd5a35bec0c5bd`, and coverage digest
`a5420b4c370a29ab34a6ecff1e419f7bdea0fac515682f5f49b839059888dadb`; coverage rows are
GC-01..GC-10 `pass` and GC-11 `not_run`. That preliminary coverage partition is retained only as point-in-time history. The final frozen-byte evidence is now the two consecutive complete closeout passes on HEAD `47deacf`: A `g3-closeout-final-20261222T1800-a` (receipt `c9c3353fb73ffcc6aff158bc9f0c71d229f3597f7ed2f7caa534cf313aa2f88d`, coverage `7c923f5c892f7b3df1469cb04367d6642db60bc489ead4d5c57efd6e3f3f9912`) and B `g3-closeout-final-20261222T1800-b` (receipt `8ae173f5d5339429c954d06beb9310806f7c911464373cdc589d42540d335bbc`, coverage `9657a8c81f56e14f880943df9329fffadb85771dcfd824ff39629676efc85112`). Both bind identical `final_head`, HEAD tree and tracked-source digests; each passed `24 gates / 1213 cases`, aggregate `19/19`, and vector partition `pass=21` / `not_run=0` / `deferred=2`; B coverage rows are GC-01..GC-11 all `pass`. GC-09, GC-10 and GC-11 are therefore **pass** for frozen HEAD `47deacf`. This documentation delta is evidence-record-only: the post-documentation HEAD `298279b` received two consecutive verification closeouts, and the final private pair for that tree is the HEAD `298279b` verification pair recorded below.

## Inherited G3 qualifier (mandatory when restating the baseline)

The G3 gates were green at the last completed full regression. The current integration tree
measured regression total is **24 gates / 1213 cases** with aggregate composition **19/19** as
of 2026-12-22, with the preliminary closeout passing and the final same-byte double-run complete for frozen HEAD `47deacf`; post-documentation verification is complete on HEAD `298279b` (at G4 closeout they were 22 / 632;
the intermediate D-G3-01 acceptance tree was 968; earlier growth included the R2/F7 clock repair, additive schema-v3 and
retry-admission registry wiring, op33 native-owner checkpoint lanes, and op33 registry
inventory/ACL checks; the immediately preceding GC-06-only projection was 1130 cases with
process-wire at 72, and that point-in-time count is retained; the pre-integration GC-07
projection was 1159 cases with process-wire at 81, also retained as history; the current increments are
`test_g3_process_wire.py` growing from 11 to 92 cases (81 was the pre-integration count), `test_g3_tool_result.py` growing
from 11 to 31 cases, and `test_g3_toolchain.py` growing from 25 to 26 cases after the new
v25-process assertion. G3-S5 registry remains 139 cases, `test_g3_pg_ledger.py` remains
24 cases, and `test_g3_native_owner.py` remains 45 cases, up from 33). D-G3-01 was **split** on 2026-12-20 after a fourth independent review
rejected the engineering half. The evidence-presentation findings were later repaired
in `794c9f7`; re-review accepted A / engineering, and the original reviewer gave final
B / documentation acceptance after the status-sync fixes in `47d330b`. Both halves are
therefore accepted, but that acceptance is distinct from the later closeout evidence: overall G3
full-scope closeout evidence is complete for frozen HEAD `47deacf`, GC-09/GC-10/GC-11 are pass,
and GC-05 through GC-08 retain scoped production qualifiers; post-documentation verification is separate.
R2/F7 is closed only within the private trusted-clock contract; the `1000 ppm` rate
bound, no-forward-step database-clock behavior and lease provenance are premises, not
universal clock or lease-provenance guarantees. The current baseline also includes the
additive contract-v2 core: migration 10 `0010_exec_obligation_contract_v2`, generated
`schema_v3.sql`, migration 11 `0011_exec_new_attempt_policy`, generated
`schema_v3_retry.sql`, and the `g3v2` chain `1,2,3,4,5,7,8,10,11`, with strict canonical
payload validation before `jsonb` normalization and method-aware replay identity
`(session_user, request_key, method, strict payload digest)`. The independent
`test_g3_schema_v3.py` gate passes 454 cases outside the 24-gate regression. That is only
partial GC-05 SQL/profile evidence. Required vector-lane execution evidence is now
complete: all twenty-one required lanes pass (the first five ES lanes, `OA-ADMIT-001`,
`OA-ADMIT-REPLAY-001`, `OA-EXPIRY-001`, `OA-VISIBILITY-001`, `ES-BOUNDARY-001`,
`ES-OUTCOME-001`, `OA-CLAIM-CAS-001`, `ES-CLAIM-CAS-001`, `ES-RETRY-001`,
`ES-RETRY-002`, `ES-RETRY-003`, `ES-UNKNOWN-001`, `OA-CLAIMED-NO-BOUNDARY-001`,
`OA-COMP-NOTSENT-001`, `OA-APPROVAL-001` and `OA-EXPIRY-002`). `OA-CANCEL-001`/
`OA-RESTORE-001` remain the two deferred rows (`pass=21` / `not_run=0` /
`not_applicable=2`). Schema v3 and the
PostgreSQL ledger adapter now implement production approval/expiry,
compensation/not-sent/visibility, and absent-record not-sent CAS semantics. Migration 11
adds durable `v29_exec.new_attempt_authorizations`; closed `PeerDedupDescriptorBindingV1`
binding to the exact approved process descriptor and wire-key field; exact cross-attempt
wire-key decoded-byte checking (`wire_key_bytes_differ` on mismatch); narrow trusted admission only for a `SETTLED/known_not_sent` prior
attempt with compatible visible evidence and no boundary/restore ambiguity; and attempt>1
redemption on the `g3v2` chain only through the obligation row lock/generation CAS plus
same-transaction SQL revalidation and atomic `issued -> consumed` consumption. Frozen legacy
chains without the authorization table keep their frozen direct-insert path. `ES-RETRY-002` and
`ES-RETRY-003` now have pass evidence at vector level.
The absence branch is allowed only when the obligation is still `planned`, explicit
non-empty `expected_version` exactly matches the generation re-read under lock, the same
transaction holds the obligation row lock/CAS, `execution_count=0`, no boundary exists,
and no restore/owner-generation ambiguity is present; it shares the obligation-row
linearization point with the first real `PermitSqlAdapter.claim`, and the loser is
zero-write. Execution-present `mark_not_sent` validation remains strict and unchanged:
the claimed/known-not-sent shape, no boundary, compatible visible pre-dispatch evidence,
and no contradictory/unreadable evidence or attempt-set ambiguity are required. These are
focused SQL/ledger gate evidence only. The op33 compensation action-edge approval
checkpoint is production-partial evidence: the strict request contains `approval_ref` and
the exact action `boundary_ref` plus obligation/run/policy binding; SQL validates binding,
revocation and expiry and requires the approval's `consumed_boundary_ref` to equal that
exact boundary. The owner path performs op33 after revalidation, the first IDLE check and
the action-edge clock check, then re-checks IDLE after commit; expired, revoked,
wrong-binding, wrong-or-missing consumed-boundary, malformed and unknown results fail
closed before action. This does not execute or close `OA-EXPIRY-002`. Operator
authoritative-reread/cancel interaction and restore checklist/dispatch-reopen vector
semantics are not closed.
GC-05 is **pass in the bounded frozen-byte closeout-evidence sense** on HEAD `47deacf`, while
retaining production-scope limits; operator/restore semantics outside the required G3 set remain
open. Root `v29/migrations.py` is a controlled catalog/profile exception explicitly permitted by
contract v2; fresh G2 evidence digests may change with that source, while the behavioral requirement
remains `g2_accept=pass`, `g2_evidence=pass`, `8 gates / 2585 cases`. G4 does not claim G3 closure,
does not consume dispatch permits, and does not claim a general-purpose PostgreSQL `LedgerPort`
that proves `revalidate`, `settle` and `reconcile_original` end-to-end. G4 does not change those
qualifiers.

## Non-claims shared with the matrix

- No live provider/network/process IO; G4's gateway is a fake and uses the
  frozen V25 outcome vocabulary.
- No wasm, version 6 registration, host import or multi-language backend.
- No new `v29_cordis` table or second receipt authority.
- No production operator surface; only existing `debt_resolve` is used for the
  blocked-unknown matrix.
- No delivery of G5–G8; the frozen G1 vector result, G2 behavioral evidence and
  G3 regression remain the regression proof.
- No GC-08 production closure by G4: migration 12/`g4v2` and settlement projection include evidence-backed
  scoped production-pass lanes, but general shapes, vector lanes, the remaining GC-07
  ToolResultRecord lifecycle scope and the broader GC-08 production scope are still open.

<!-- BEGIN A5 2026-12-28 RECONCILIATION -->
## A5 2026-12-28 — G4 归属说明、S0–S3 计数与 D-G4-03…08 的后继指向

### A5.1 归属说明（本文件混入的 G3 冻结记录）

本文件开头的 **"Final frozen-byte closeout evidence record (2026-12-22 18:00)"** 一节（`docs/reviews/v29-g4-deviation-ledger.md:3-12`）与 **"Inherited G3 qualifier (mandatory when restating the baseline)"** 一节（`:299-371`），以及 `docs/reviews/v29-g4-conformance-matrix.md:41-50` 的同名段落，**都是 G3 的冻结字节 closeout 记录**，不是 G4 的 gate 结果：

- 它们记录的 `final_head=47deacf`、A/B run id、receipt/coverage digest、`24 gates / 1213 cases`、`19/19`、`vector pass=21/not_run=0/deferred=2`、GC-01..GC-11，全部属于 G3 closeout；
- 出现在 G4 文档里的原因是要"在复述基线时必须带上 G3 的 scoped 限定"，属于 G4 对 G3 基线的引用，不是 G4 自身的 closeout 记录；
- 阅读时不得把 `47deacf` 的 A/B 双跑当作 G4 的双跑，也不得把 GC-01..GC-11 当作 G4 的 coverage 行。G4 自身没有 GC 编号，其行是 S0–S3 与 `G4-AL-*`/`G4-TB-*` 向量（`docs/reviews/v29-g4-conformance-matrix.md:303-334`）。

### A5.2 G4 自身计数（S0–S3）

| 量 | 值 | 坐标 |
|---|---|---|
| static gates | `test_agent_loop.py` **21**、`test_terminal_barrier.py` **9** | `docs/reviews/v29-g4-conformance-matrix.md:60` |
| live gates | `test_agent_loop.py --live` **102**、`test_terminal_barrier.py --live` **43** | `docs/reviews/v29-g4-conformance-matrix.md:61` |
| runtime structural | `test_session.py` **44** 与 `test_session.py --profile g1-r` **44** | `docs/reviews/v29-g4-conformance-matrix.md:62` |
| aggregate 中的 G4 项 | 4 项（`g4_agent_loop`、`g4_agent_loop_live`、`g4_terminal_barrier`、`g4_terminal_barrier_live`），使 aggregate 由 15 项变 19 项 | `docs/reviews/v29-g4-conformance-matrix.md:19-21,63` |
| G3 回归引用 | `22 gates / 632 cases` 是 **G4 closeout 时点**的 G3 计数；现行为 `24/1213`（G3 收口）与 `26/1318`（D-G2-17 之后的保护性基线），三者是不同时点 | `docs/reviews/v29-g4-conformance-matrix.md:63` |

### A5.3 D-G4-03 / 04 / 05 / 06 / 07 / 08 后继指向

六项均保持原 ledger 的 **open** 状态，没有任何后继 gate 关闭它们。清理路径统一落到计划 §4 **B6**（`Deep Plan`：G4 交互、请求历史、恢复与 lineage）。

| 条目 | 现行边界（不变） | 待补的具体能力 | 依据 |
|---|---|---|---|
| `D-G4-03` | `respond` 对已存在的 waiting interaction 有证据；模型产出 waiting interaction、active-steer 后续消费、cancel-aware seal 仍缺 | 真实模型交互起源、恰一次续接、活动任务 steer/cancel 的矩阵 | `docs/reviews/v29-g4-deviation-ledger.md:52-71` |
| `D-G4-04` | `start/cancel/steer/respond` 有 replay/conflict；缺 pending/unknown → linked terminal 历史与 `request_resolve` | 同一 request authority 下的历史与恢复 | `:73-83` |
| `D-G4-05` | `teardown_uncertain` 靠权威重查与释放原资源身份恢复；缺 operator `barrier_resolve` | operator 处置与原资源/状态/恢复证据的绑定 | `:85-93` |
| `D-G4-06` | `session_start` 直接用 G2 helper 写 run/pin/binding/首个 model effect，未走 G2 `run_start` successor | 若 G7 query log 需 `run_start` lineage，需另补路由与证据 | `:95-105` |
| `D-G4-07` | `wait` 用有界权威重读与时钟循环，缺 LISTEN/NOTIFY | 重连与提示丢失后的权威重读；**按产品范围延期，与 G8 stream wake 各自验收** | `:107-117` |
| `D-G4-08` | `respond` 存在，但"模型产出 waiting interaction"不声称 | 与 D-G4-03 同一缺口的 public-API 侧 | `:119-125` |

### A5.4 与 G7 的关系

- G7 若在 callback 支持交互，才直接依赖 `D-G4-03`/`D-G4-08`；若要求跨步恢复并向 operator 暴露历史，纳入 `D-G4-04`；若嵌套调用依赖 barrier，先界定 `D-G4-05` 的读取与恢复条件。
- `D-G4-06` 对 G7 的意义是"先证明已持久化 run/effect/attempt 归因是否足够"，而不是自动要求补 `run_start`。
- `D-G4-07` 与同步 Host Import **无直接依赖**。

### A5.5 边界

- 本节不关闭任何 D-G4 项，不改写 S0–S3 的 pass 判定，也不把 G3 的 closeout 记录算作 G4 的证据。
- 本节只做归属与坐标补充；六项的实际实施属 **B6**，不在 A5 范围。
<!-- END A5 2026-12-28 RECONCILIATION -->
