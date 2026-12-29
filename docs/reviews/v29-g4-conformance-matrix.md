# V29 G4 conformance matrix

**Verdict: the G4 S0–S2 gates are green on this tree, and the frozen G1
vector result, G2 behavioral evidence and the last completed G3 regression are green — but G4 is delivered with explicit scope limits recorded in
the deviation ledger.** G4 closes one session → one run → model/tool → terminal
and the batch/terminal/unknown/blocked_unknown matrix. It does not claim live
provider IO, wasm, a general-purpose PostgreSQL `LedgerPort`, or G5–G8.

The G3 **gates** were green at the last completed full regression. For the current integration
tree the current measured full-regression total is **24 gates / 1213 cases** as of 2026-12-22.
Historical counts are retained: at G4 closeout they were 22 gates / 632 cases; the
intermediate D-G3-01a acceptance tree was 968 cases; earlier growth included the R2/F7
clock repair, additive schema-v3/retry-admission registry wiring, the expanded PostgreSQL
ledger gate, and the op33 native-owner checkpoint lanes and registry inventory/ACL checks;
and the immediately preceding GC-06-only projection was 1130 cases with process-wire at 72.
The pre-integration GC-07 projection was 1159 cases with process-wire at 81; that count is
retained as history. The current increments are `test_g3_process_wire.py` growing from 11 to 92 cases,
`test_g3_tool_result.py` growing from 11 to 31 cases, and `test_g3_toolchain.py` growing
from 25 to 26 cases after the new v25-process assertion. The aggregate composition is
**19/19** — the 15 G3 items plus the four G4 gates, which are now part of the aggregate so
a G3-side change cannot silently break G4. The current-tree full regression is measured,
and preliminary closeout run `g3-closeout-prelim-20261222T1725` passed at the same
24 gates / 1213 cases; final same-byte double-run evidence is complete for frozen HEAD `47deacf`; verification on the post-documentation HEAD `298279b` is complete. G1
`execution_sha256=f931811e0826bd0e88f9d73491f8b035244295759ad1df07fdea6b03da1b0978`
is unchanged. The G2 invariant is behavioral rather than a fresh-evidence-digest byte
freeze: contract v2 explicitly permits controlled catalog/profile wiring in root
`v29/migrations.py`, so a fresh G2 evidence digest may change with that source while
`g2_accept=pass`, `g2_evidence=pass`, and `gates=8 cases=2585` must still hold. D-G3-01 was
**split** on 2026-12-20 after a fourth independent review
rejected the engineering half; both `01a` and `01b` are now accepted (see
`docs/reviews/v29-g3-deviation-ledger.md`). That acceptance is not by itself the closeout
evidence, but frozen HEAD `47deacf` now has full-scope closeout evidence complete:
GC-09/GC-10/GC-11 are pass, while GC-05 through GC-08 retain scoped production qualifiers. R2/F7 is closed only
within the private trusted-clock contract; its maximum-`1000 ppm`-rate-error,
no-forward-step and lease-provenance assumptions are premises, not universal clock or
lease-provenance guarantees. G4 does not consume dispatch permits and does not restate G3 closure.
The general-purpose PostgreSQL `LedgerPort` (`revalidate`, `settle`,
`reconcile_original` end-to-end) remains a non-claim. G3s remains 63 static + 277
live cases green.

## Final frozen-byte closeout evidence record (2026-12-22 18:00)

This section is an **evidence-record-only documentation update**. It changes no code and is not itself part of the verified frozen bytes. On frozen HEAD `47deacf`, two consecutive complete closeout runs passed:

- run A `g3-closeout-final-20261222T1800-a`: receipt digest `c9c3353fb73ffcc6aff158bc9f0c71d229f3597f7ed2f7caa534cf313aa2f88d`; coverage digest `7c923f5c892f7b3df1469cb04367d6642db60bc489ead4d5c57efd6e3f3f9912`;
- run B `g3-closeout-final-20261222T1800-b`: receipt digest `8ae173f5d5339429c954d06beb9310806f7c911464373cdc589d42540d335bbc`; coverage digest `9657a8c81f56e14f880943df9329fffadb85771dcfd824ff39629676efc85112`.

The two runs bind exactly the same `final_head`, HEAD tree digest, and tracked working-tree source digest. Each passed regression `24 gates / 1213 cases`, aggregate composition `19/19`, and vector partition `pass=21 / not_run=0 / deferred=2`. Run B's coverage rows are GC-01 through GC-11 all `pass`. Accordingly, GC-09/GC-10/GC-11 are active `pass`, and overall G3 may be stated as **full-scope closeout evidence complete for frozen HEAD `47deacf`**.

This evidence status does not widen the technical claims: it does not imply G4/G5 readiness, exactly-once external effects, multi-host/cross-host behavior, universal clock agreement, independent lease provenance, live provider/network IO, hostile-native-caller resistance, or a general-purpose PostgreSQL `LedgerPort`. Because the present documentation-only delta changes tracked bytes, the resulting new HEAD `298279b` received two consecutive verification closeout runs; the final private receipt/coverage pair for the post-documentation tree is bound to HEAD `298279b`; the `47deacf` pair remains the prior record. Earlier stage-by-stage passages that describe preliminary implementation, `not_run`, or final-closeout-pending status are point-in-time history; the active closeout status is defined by this record and the closeout matrix's required rows, while the scoped production qualifiers remain unchanged.

| item | value |
|---|---|
| gate segment | G4 S0–S2 (plus closeout S3) |
| plan | `docs/designs/v29-g4-agent-run-deep-plan-2026-12-20.md` |
| legacy migration | version 9 `0009_runtime_agent_run`, file `v29/runtime/schema_v1.sql` |
| applied chain | legacy `g4` chain `1,2,3,4,5,7,8,9`; version 6 stays the unmarked wasm hole |
| additive successor profile | GC-08 `g4v2` chain `1,2,3,4,5,7,8,9,10,11,12`; distinct from legacy `g4` and not a rewrite of the G4 acceptance profile |
| dependency edge | version 9 depends explicitly on `(5, 7, 8)` |
| G4 static gates | `test_agent_loop.py` 21, `test_terminal_barrier.py` 9 |
| G4 live gates | `test_agent_loop.py --live` 102, `test_terminal_barrier.py --live` 43 |
| runtime structural | `test_session.py` 44 and `test_session.py --profile g1-r` 44 |
| G1/G2/G3 regression | `tools/check_g3_regression.py --through G3-S8 --full`: measured **24 gates / 1213 cases** as of 2026-12-22 (22 / 632 at G4 closeout); aggregate composition **19/19**, with the preliminary closeout passing and the final same-byte double-run complete for frozen HEAD `47deacf`; post-documentation verification is complete on HEAD `298279b` (15 G3 items + `g4_agent_loop`, `g4_agent_loop_live`, `g4_terminal_barrier`, `g4_terminal_barrier_live`) |
| frozen artifacts | `v29/cordis/schema_v2.sql`, `v29/cordis/guarded_ddl_manifest.json`, `v29/exec/schema_v1.sql`, legacy `v29/exec/schema_v2.sql`, G1/G2 receipt/manifest artifacts, and `v29/exec/native/v25-core/**` were not edited by the additive migration-10/11/12 increments; root `v29/migrations.py` is the contract-v2 controlled catalog/profile exception, so fresh G2 evidence digests are behavioral evidence rather than invariant bytes |

## 0.1 Additive G3 contract-v2 / retry-admission baseline (2026-12-22)

The G3 baseline now includes additive migration version 10
`0010_exec_obligation_contract_v2` (`depends_on=(8,)`), additive migration version 11
`0011_exec_new_attempt_policy` (`depends_on=(10,)`), and the `g3v2` profile
`1,2,3,4,5,7,8,10,11`. This does not change the legacy G4 profile or chain
`1,2,3,4,5,7,8,9`. Composer-generated `v29/exec/schema_v3.sql` preserves the step-0008
legacy surface and adds `obligation_receipts_v2`, strict canonical validation/rendering
before `jsonb` normalization, contract-v2 response/refusal helpers, and 18 same-signature
replacement entrypoints. Receipt-bearing admission is method-aware over `(session_user,
request_key, method, strict payload digest)`; exact replay is zero-write, identity mismatch
is zero-write conflict, stale generation/invalid state is zero-write stale, and validation
or policy failures are zero-write `{v,ok,error}` refusals. `obligation_get` is a read-only
authoritative reread that does not occupy a request receipt.

Evidence boundary: G3-S5 registry is 139 cases, `test_g3_pg_ledger.py` is 24 cases,
`test_g3_native_owner.py` is 45 cases, `test_g3_process_wire.py` is now 92 cases (up
from 11; 72 at the GC-06-only stage and 81 at the pre-integration GC-07 stage), and `test_g3_tool_result.py` is now 31 cases (up
from 11). `test_g3_toolchain.py` is now 26 cases (up from 25) after the new v25-process assertion. The full-regression
pre-GC-09 projection was **24 gates / 1170 cases** (`1068+81+1+20`); that count is
retained as history. GC-09 initially brought `test_g3_evidence.py` from 11 to 27 cases (+16) and
`test_g3_accept.py` from 50 to 73 cases (+23), an S8 increase of 39 cases to the then-active
1209 count; those figures remain point-in-time history. Subsequent GC-11 prior-run proof tests
brought accept 73→77 (+4), so the current active count is **24 gates / 1213 cases** (net +43
over pre-GC-09). The deeper independent gate
`v29/tests/test_g3_schema_v3.py` passes 454 cases but is not yet part of that regression.

GC-05 is **pass in the bounded frozen-byte closeout-evidence sense** on HEAD `47deacf`, while
retaining production-scope limits. All twenty-one required OA/ES lanes pass, including
`OA-EXPIRY-002`; `OA-CANCEL-001` and `OA-RESTORE-001` remain the two deferred
`not_applicable_for_g3` rows. The runner partition is `pass=21` / `not_run=0` /
`not_applicable=2` in the independent 358-case gate. Operator authoritative-reread/cancel
interaction and restore checklist/dispatch-reopen semantics outside that required G3 set remain
open; the completed frozen-byte receipt/regression binding does not close those out-of-scope
production semantics.

Schema v3 and the PostgreSQL ledger adapter implement production-partial approval/expiry,
compensation/not-sent/visibility, absent-record not-sent CAS and retry admission/redemption
semantics. Migration 11 adds durable `v29_exec.new_attempt_authorizations` and a closed
internal retry-admission API; `PeerDedupDescriptorBindingV1` binds the exact approved
process descriptor and closed wire-key field, admission requires exact cross-attempt
wire-key decoded bytes (`wire_key_bytes_differ` on mismatch), trusted positive admission
requires a `SETTLED/known_not_sent` prior attempt with compatible visible evidence and no
boundary/restore ambiguity, and attempt>1 redemption on the `g3v2` chain is forced through
the obligation row lock/generation CAS plus same-transaction SQL revalidation and atomic
`issued -> consumed` consumption. Frozen legacy chains without the authorization table keep
their frozen direct-insert path.

The absence branch remains narrow: `mark_not_sent`/`reconcile_orphan` may write
`planned -> resolved_not_sent` only when the obligation is still `planned`, explicit
non-empty `expected_version` exactly matches the generation re-read under lock, the same
transaction holds the obligation row lock/CAS, `execution_count=0`, no boundary exists,
and no restore/owner-generation ambiguity is present. Execution-present validation remains
strict. The op33 compensation action-edge approval checkpoint is also production-partial:
the strict request carries `approval_ref` and the exact action `boundary_ref` plus
obligation/run/policy binding; SQL validates binding, revocation and expiry and requires
the approval's `consumed_boundary_ref` to equal that exact boundary. The owner path orders
op33 after revalidation, the first IDLE check and the action-edge clock check, then
re-checks IDLE after the checkpoint commit; invalid/unknown results fail closed before
action.

## 0.2 Additive GC-08 Cordis settlement projection baseline (2026-12-22, scoped production pass / overall partial)

The current tree adds migration version 12 `0012_cordis_settlement_projection_v2`
(`depends_on=(7, 8)`) and the distinct `g4v2` profile `1,2,3,4,5,7,8,9,10,11,12`. The
legacy `g4` acceptance profile remains exactly `1,2,3,4,5,7,8,9`; legacy `g3` is unchanged;
version 6 remains the wasm hole. Migration 12 is composed from
`v29/cordis/schema_v3_projection_base.sql` into `schema_v3_projection.sql` and exact-byte
bound by `v29/cordis/guarded_projection_manifest.json`; frozen `schema_v1.sql` and
`schema_v2.sql` are not edited.

`v29_cordis.advance_v2` is the only additive writer surface. `v=1` delegates to frozen
`v29_cordis.advance`; `v=2/class=not_sent` accepts only the closed `{kind,request_key}`
body, exact claimed token and matching model/tool kind, then commits terminal `not_sent`
with null outcome/outcome digest, clears claim/lease and records `settled_at`. This is a
versioned additive completion, not a runtime-side direct write: `CordisSqlDriver`,
`SettlementProjectionWriter` and worker code do not directly INSERT/UPDATE frozen
`v29_cordis.effects` or `runs`; settlement-terminal mutations go through `advance`/`advance_v2`. Receipts use
the existing `v29_cordis.requests` exact replay/conflict semantics. Stale tokens, kind
mismatch, closed-shape violations and payload conflicts fail closed.

The runtime projection path is deliberately fact-led. `SettlementProjectionWriter` runs
only when a committed V25 settle receipt exists, then re-reads settle/outcome/execution/
obligation/effect facts and validates identity, visibility, artifact/input digest,
ticket/fence, settlement state and claim alignment. `send_uncertain` projects through the
frozen v1 `unknown` writer; `known_not_sent` projects through `advance_v2`.
`responded_ok` and `responded_error` remain fail closed (`not_run` or refusal) when the
exact settled ToolResultRecord is missing, noncanonical, digest/shape-mismatched, or when
its lifecycle is misaligned. GC-07 now supplies a normalized production-shape record from the
real process path. Scoped real-process lanes now project the two response classes to terminal
`succeeded`/`failed`; the full general lifecycle and all-provider scope remain open, and those
classes must not be fabricated when the exact fact chain is absent.

Worker recovery is projection-first. Before any dispatch, a claimed effect with an already
committed V25 settle fact is recovery-only: projection may complete or replay it from
durable facts, but the external action is never re-sent. If the fact chain cannot be
proved, the worker fails closed or leaves the claim for recovery; legacy non-projection
mode also no longer rewrites `known_not_sent` as failure. Focused evidence is
`v29/tests/test_settlement_projection.py` with 130 cases plus the composer exact-byte
check; it was 100 cases at the pre-integration writer stage and 92 cases at the initial
GC-08-only stage, and those historical counts are retained. In addition to the manually seeded
exact-record positive and the GC-07 normalized production-shape positive, two real `g4v2`
process lanes project `responded_ok`/`responded_error` to terminal Cordis `succeeded`/`failed`.

GC-08 is therefore **overall production partial**, with scoped production-pass lanes. The measured
main-regression total is **24 gates / 1213 cases** with aggregate composition **19/19** (preliminary closeout passed; final same-byte double-run is complete for frozen HEAD `47deacf`; post-documentation verification is complete on HEAD `298279b`); `test_g3_schema_v3.py` remains an
independent 454-case gate. The current vector partition is `pass=21` / `not_run=0` /
`not_applicable=2`; the GC-08-relevant OA/ES lanes `ES-UNKNOWN-001`,
`OA-CLAIMED-NO-BOUNDARY-001` and `OA-COMP-NOTSENT-001` now pass. That does not close GC-08
in production-scope terms: general shapes, GC-08 vector lanes and the broader GC-08 production scope
remain open; its frozen-byte closeout-evidence row passes on HEAD `47deacf` without closing those gaps.

## 0.3 GC-06 native real-process owner wiring baseline (2026-12-22, production partial)

GC-06 now has production-partial native process evidence. `NativeOwnerExecute` accepts
optional internal create-envelope `process_invocation={descriptor,args}`; if it is absent,
the legacy deterministic offline fixture fallback remains unchanged. Before side effects
the native wrapper validates the typed descriptor/args, descriptor/input digest,
approval/mode binding, per-attempt reservation `v25:<execution_id>:<attempt>`, and the
reconstructed domain-separated invoke-frame digest. Host-local
`process_context.trusted_roots` is action-edge context, not durable invocation input.

After create-before-claim, boundary visibility, revalidation, trusted-clock, actual-IDLE
and optional op33 checks, vendored `ProcessInvokeExecutor` spawns the real child exactly
once. Interpreter/artifact/cwd must be canonical no-symlink trusted-root-contained paths
with owner/mode and stat/open device+inode consistency; the child uses an exact scrubbed
fixed-PATH environment without a shell. Response validation covers strict frame decode,
caps, raw stdout digest, observation digest/wire hash and external-IO count. Unknown is
not replayed, and replay/recovery does not spawn again. Focused evidence is the 92-case
`test_g3_process_wire.py` gate; the process-wire expansion now contributes +81. Together with
`test_g3_tool_result.py` growing from 11 to 31 (+20) and `test_g3_toolchain.py` growing
from 25 to 26 cases after the new v25-process assertion (+1), the main-regression projection
was consequently 1170 cases before GC-09; GC-09 added evidence 11→27 (+16) and accept
50→73 (+23), a then-current total S8 increase of 39 to 1209 cases. GC-11 prior-run proof tests
then added accept 73→77 (+4), so it is now 1213 cases while native-owner 45, registry 139 and schema-v3 454 are unchanged.

This is **production partial**, not a general GC-06 production pass. Post-boundary `known_not_sent`
ledger representation, complete replacement-window closure, GC-06 vector lanes and the remaining
GC-07 production scope remain open. The frozen-byte closeout pass does not widen this production
verdict; post-documentation verification is complete on HEAD `298279b`.

## 0.4 GC-07 durable ToolResultRecord lifecycle baseline (2026-12-22, scoped production pass / overall partial)

GC-07 now has scoped production-pass/overall-partial durable lifecycle evidence on the real-process owner path.
Validated exact raw response-frame bytes are written once with `O_EXCL`/0600 to a deterministic
execution/attempt/payload-digest-addressed private guard-local file, with file fsync before
directory fsync. Startup detects an existing/corrupt slot before ledger mutation or spawn and
fails closed.
Closed op31 metadata carries path/effect/local/raw-frame and semantic-response digest facts;
`record_outcome` enforces the deterministic filename, strict v25 response depth/key/error
profile and digest/outcome alignment before any SQL write, then inserts the deterministic
pending ToolResultRecord in the same op31 transaction. Success stores normalized canonical
semantic JSON; typed error stores exact canonical semantic bytes. Settlement revalidates the
local bytes outside the transaction immediately before the settle callback and flips
pending→settled atomically in the settlement transaction. Recovery never reruns: valid local
bytes promote exactly once, repeats replay, post-outcome pending rows can finish ordinary
settlement, and corruption/mismatch produces quarantine/debt.

Focused evidence is `test_g3_tool_result.py` 31 cases and `test_g3_process_wire.py` 92 cases,
including strict decoder parity, deterministic path binding, corruption windows, startup
no-respawn, recovery-settle and quarantine/debt lanes. `NativeOwnerExecute.recover` is now
the production restart/recovery entry, and the two crash-window lanes in section 0.5 are
evidence-backed scoped production pass. This is still **overall production partial**, not a general
GC-07 production pass:
crash-before-op31 recovery does not reconstruct missing outcome evidence/receipt/settle; the
complete owner reconciler/worker loop, general provider shapes, GC-07 vectors and multi-host
durability remain open. The frozen-byte closeout pass does not widen this production-partial verdict.

## 0.5 GC-07/GC-08 scoped production integration baseline (2026-12-22)

The newest scoped lanes are evidence-backed **production pass** for their exact scope only;
they do not close the broader production scope of GC-07/GC-08:

- `NativeOwnerExecute.recover` is the production restart/recovery entry. It authenticates the
  digest-addressed guard-local response and invokes `ledger.recover_tool_result`; it does not
  enter process preparation, spawn or rerun a child. Non-IDLE, closed or autocommit connections
  are refused, and commit failure remains `Unknown` rather than a retried external effect.
- In the crash-after-child-before-op31 lane, rollback before the op31 commit leaves exactly one
  digest-addressed local response, zero PostgreSQL tool-result/outcome/evidence rows and spawn
  count one. Startup fails closed as `tool_result_recovery/durable_tool_result_exists`;
  production recovery returns `Promoted`, creates exactly one pending row, repeats as `Replay`
  without changing row or spawn counts, and corrupt bytes return `Quarantined` plus
  deterministic residual debt.
- In the crash-after-op31-before-settle lane, rollback before the settle commit leaves a durable
  pending ToolResultRecord and visible outcome receipt with execution `RECEIPTED` and no settle
  receipt. Production recovery uses the ordinary settle path, returns `Settled`, writes exactly
  one settle receipt, advances execution to `SETTLED`, and keeps spawn count at one.
- Two real `g4v2` lanes use production `SessionAPI` and the frozen model→tool successor to
  claim a real `tool_call` effect, then execute a real private-fd Python child exactly once
  through `NativeOwnerExecute(process_invocation)`. `responded_ok` stores normalized production
  shape and `responded_error` stores exact canonical semantic bytes; both records settle with
  aligned effect identity/digests. `SettlementProjectionWriter` accepts direct input-digest
  equality or deterministic invoke-frame rebuild/recompute, then projects the lanes to terminal
  Cordis `succeeded` and `failed`. Projection does not spawn, repeats as exact replay, and never
  double-writes terminal state.
- Focused counts: `test_g3_tool_result.py` remains 31, `test_g3_process_wire.py` is 92,
  `test_settlement_projection.py` is 130, `test_g3_pg_ledger.py` is 24, and
  `test_g3_contract_v2.py` is 100.

The scoped recovery-entry/pending-promotion/pre-settle-recovery lanes are therefore GC-07
production pass, and the scoped real-process responded lanes are GC-08 production pass. The
overall rows remain production-partial pending general provider/model shapes, vector lanes, the
complete owner reconciler/worker loop and multi-host scope. Completion of the frozen-byte closeout
rows does not close those production-scope gaps; post-documentation verification is a separate
evidence-binding step.

## 0.6 GC-09 closeout evidence-binding baseline (2026-12-22, pass / final frozen-byte binding)

The inherited G3 tree now contains additive `v29-g3-closeout-receipt-v2` /
`v29-g3-closeout-coverage-v2` and `v29/exec/accept.py --closeout`. The v2 receipt binds
run/verdict/start/finish, final HEAD, HEAD tree digest, tracked working-tree source digest,
Python/Rust/PostgreSQL/platform environment, the full `g4v2` applied chain
`[1,2,3,4,5,7,8,9,10,11,12]` and reserved hole `6`, S0–S8 stage counts, full regression
gates/cases/aggregate result/terminal digest, vector manifest/summary/runner digests and
required/deferred/pass/not_run counts, schema_v3/settlement_projection/tool_result/
process_wire focused terminals, both composer checks, artifact hashes, cleanup proof and a
domain-separated digest. The coverage artifact fixes GC-01..GC-11 rows in order and
requires closed status plus non-empty evidence references.

`--closeout` executes fresh regression/vector/focused/composer evidence producers and an
independent disposable `g4v2` chain apply/destroy cleanup proof, parses only fresh terminal
or JSON evidence, rechecks HEAD/tree/tracked-source digests before and after, and fails
closed without a green pair on drift, missing binding, failure or vector `not_run`.
Evidence is private append-only `O_EXCL`/0600 under a 0700 directory, is reread byte-for-byte
and revalidated after writing, and same-run-id rerun is refused without altering prior
bytes. Public output is limited to status/count/digest.

Focused evidence is `test_g3_evidence.py` 27 cases (11→27, +16) and `test_g3_accept.py`
77 cases (50→73, +23 at the implementation-partial point; then 73→77, +4 for GC-11
prior-run proof tests); the active measured regression total is now 24 gates / 1213 cases
with aggregate composition 19/19. The post-implementation-partial code delta is limited to GC-11 prior-run proof tests (accept 73→77, +4) and the pinned Rust environment correction. A real preliminary `--closeout` live-binding run passed
with run id `g3-closeout-prelim-20261222T1725`: 24 gates / 1213 cases, aggregate 19/19,
vector partition `pass=21` / `not_run=0` / `deferred=2`, receipt digest
`2d2f3055fa7fcc94f25a1f60a517a3db17d561fabfee0b3df5fd5a35bec0c5bd`, and coverage digest
`a5420b4c370a29ab34a6ecff1e419f7bdea0fac515682f5f49b839059888dadb`. Coverage rows are
GC-01..GC-10 `pass` and GC-11 `not_run`. That preliminary coverage partition is retained only as point-in-time history. The final frozen-byte evidence is now the two consecutive complete closeout passes on HEAD `47deacf`: A `g3-closeout-final-20261222T1800-a` (receipt `c9c3353fb73ffcc6aff158bc9f0c71d229f3597f7ed2f7caa534cf313aa2f88d`, coverage `7c923f5c892f7b3df1469cb04367d6642db60bc489ead4d5c57efd6e3f3f9912`) and B `g3-closeout-final-20261222T1800-b` (receipt `8ae173f5d5339429c954d06beb9310806f7c911464373cdc589d42540d335bbc`, coverage `9657a8c81f56e14f880943df9329fffadb85771dcfd824ff39629676efc85112`). Both bind identical `final_head`, HEAD tree and tracked-source digests; each passed `24 gates / 1213 cases`, aggregate `19/19`, and vector partition `pass=21` / `not_run=0` / `deferred=2`; B coverage rows are GC-01..GC-11 all `pass`. GC-09, GC-10 and GC-11 are therefore **pass** for frozen HEAD `47deacf`. This documentation delta is evidence-record-only: the post-documentation HEAD `298279b` received two consecutive verification closeouts, and the final private pair for that tree is the HEAD `298279b` verification pair recorded below.

## 1. Stage rows

| stage | commit | gate(s) | result | what it proves |
|---|---|---|---|---|
| G4-S0 | `8aad06f` | plan + baseline double run | pass | the deep plan is on disk; the measured baseline at G4-S0 was G3 22/632 (current measured regression count 24/1213), aggregate 15/15, G1 digest unchanged |
| G4-S1 | `5952124` | `test_agent_loop.py` (static/live), `test_session.py`, regression | pass | version 9 applies/replays; one session starts, drives model → tool batch → model → terminal; replay/conflict, cursor/wait, unknown/blocked_unknown and the five public writes work |
| G4-S2 | `0b18db2` | `test_terminal_barrier.py` (static/live), `test_agent_loop.py --live`, regression | pass | six durable barrier stages, digest recomputation, replay, blocking debt, teardown uncertainty, terminal successor linearization, cross-run cursor redirect, and terminal_blocked |
| G4-S3 | this closeout commit | final double run (G4 gates + G3 regression) | pass | matrix, deviation ledger, README and final evidence are consistent with the green tree |

The G4 gates are independent commands; `test_agent_loop.py` and
`test_terminal_barrier.py` each have a static mode and a `--live` scratch
PostgreSQL 18.4 mode. The live mode is a G4 gate, not a provider smoke or a
production runtime claim.

## 2. G4 vector map

| id | stage | proof |
|---|---|---|
| G4-AL-001 | S1 | `session_start` writes one `session_bindings` row, one run, run pins, one receipt and the first model effect in one authority transaction; the session id is the exact UUIDv5 of `canonical_json([principal, client_session_key])` |
| G4-AL-002 | S1 | `advance` drives model → two-slot tool batch → continuation; the second model sees both persisted tool receipts; tool results are pinned tool receipts, not event fan-out |
| G4-AL-003 | S1 | final, model failure and budget exhaustion produce `terminal_success` / `terminal_failure` with the frozen reason and result |
| G4-AL-004 | S1 | an unknown tool stops at `blocked_unknown`, creates one open debt, and never returns a fabricated second model success |
| G4-AL-005 | S1 | poll/wait return authoritative same-snapshot cursor/event pages; wrong epoch is `cursor_stale`; wait timeout is a successful no-wake read; a terminal wait wakes with `terminal` |
| G4-AL-006 | S1 | same-key/same-payload replay, same-key/different-payload conflict, and same-client-key/new-key `session_exists`; write receipts are stored in the existing `v29_cordis.requests` |
| G4-AL-007 | S1 | cancel records an accepted intent and cancels ready children; with no claimed child the run reaches `terminal_cancelled`; respond clears only the exact waiting interaction and publishes one model continuation |
| G4-TB-001 | S2 | the barrier commits `drain, recheck, assemble, publish, teardown, ready_for_successor` in order, with one `successor_readiness` witness and one `barrier` effect per stage |
| G4-TB-002 | S2 | every stage digest and the barrier digest recompute from the frozen domain prefixes; replay is idempotent and writes no second stage/effect/event |
| G4-TB-003 | S2 | an open or accepted-unknown debt blocks `ready_for_successor`; resolving it permits the ready witness; `debt_ids` freeze at ready |
| G4-TB-004 | S2 | terminal steer before readiness is `stale/teardown_pending` with zero successor/binding writes; after readiness it creates exactly one successor and increments binding generation in one transaction |
| G4-TB-005 | S2 | an old binding cursor returns `stale/redirected` after successor switch; resolved unknown debt permits `terminal_blocked` and the full barrier; `teardown_uncertain` completes only after the original resource is released |
| G4-TB-006 | S2 | the five Cordis event modes remain in the frozen G2 kernel; G4 barrier stages and tool batches are disjoint from `emit/parallel/serial/bail/waterfall`, and the barrier creates no dispatch/listener children |
| G4-CL-001 | S3 | matrix, ledger and README state all non-claims, include the D-G3-01 general-purpose `LedgerPort` qualifier, and the final double run is green |

## 3. Reuse rather than rebuild

| source | use in G4 | not claimed |
|---|---|---|
| V24 `48_session.sql`, `47_verbs.sql` | outer session lock order, replay/conflict before domain write, binding insert/update, terminal successor transaction, poll/wait wake shape | V24 physical tables and `session_commands` |
| V27 `session/models.py`, `session/api.py` | closed response/cursor/wake shapes, cursor evaluation, deterministic session-id helper, 64-event window | V27 V24 adapters and V27's V24-bound runtime bridge |
| V27 `runtime/terminal_barrier.py` | ordered barrier semantics, staged retry and teardown-uncertain behaviour | process-local barrier as authority; the durable witness is V29 `successor_readiness` |
| V29 G2 `advance`, `run_delta`, `run_settle_facts`, `run_successors`, `reduce_chat_tool` | the model/tool loop, batch reducer, receipt validation, unknown debt projection and terminal seal | a second loop or second writer |
| V29 `exec/seam.py::V25_OUTCOME_MAPPING` | the V25/G3 outcome vocabulary used by the G4 gateway | live V25/provider IO in this gate |
| V26 | not used as an Agent Run backend | wasm/pgrx/host-mediated spike code |

## 4. Explicit G4 non-claims

These are also recorded as deviations/non-claims in
`docs/reviews/v29-g4-deviation-ledger.md`.

- **No live provider or process IO.** G4's gateway is a deterministic fake and
  imports the V25 outcome vocabulary; no test opens a provider socket.
- **No wasm and no version 6 registration.** The reserved hole stays unmarked.
- **No general-purpose PostgreSQL `LedgerPort`.** The D-G3-01 scope qualifier remains
  in force even though both halves are accepted; G4 also does not claim an end-to-end
  permit lifecycle through that backend or overall G3 closure.
- **No new `v29_cordis` table or second receipt store.** G4 reuses
  `session_bindings`, `requests`, `successor_readiness`, `runs`, `effects`,
  `events`, `pins` and `debts`, adding only V24-compatible additive `runs`
  columns.
- **No model-originated waiting interaction or active-steer consumption.**
  The frozen G2 `model_receipt_valid` requires a null interaction and the G2 run
  writer has no cancel/pending-steer consumption path. G4's `respond` works
  against an authoritative waiting interaction; active `steer` records the
  V24-compatible `pending_steer` value but does not claim background
  consumption. Terminal successor steering is complete.
- **No cancel-aware in-flight seal guarantee.** Session `cancel` records the
  intent and cancels ready children; a claimed child's later successful
  settlement can still race a terminal seal because the frozen G2 writer has no
  cancel-aware close. The operator `run_cancel` path is not part of G4.
- **No operator `barrier_resolve`, `run_reconcile`, `run_compensate`,
  `run_cancel` or `request_resolve` surface.** G4 uses the existing
  `debt_resolve` authority for the blocked-unknown matrix; `teardown_uncertain`
  is recovered only by rechecking the original resource identity.
- **No pending/unknown request-receipt history.** G4 uses the existing
  `requests` row for committed replay/conflict; the design's pending → linked
  terminal history is not implemented and not claimed.
- **No run_start command effect.** Session start creates the run and model
  effect through G2 run/pin helpers; it does not fabricate a G2 activation-time
  `run_start` successor.
- **No LISTEN/NOTIFY wait subscription.** `wait` re-reads the authority and
  summarizes the wake reason; notifications never advance the cursor.
- **No GC-08 closure by G4.** Migration 12/`g4v2` and the 130-case projection gate include
  evidence-backed scoped production-pass lanes, but G4 does not close general
  `responded_ok/error` provider/model shapes, GC-08 vector lanes, the remaining GC-07
  ToolResultRecord lifecycle scope, or the broader GC-08 production scope.

## 5. Reproduce

```bash
export PATH="$HOME/.cargo/bin:$PATH"
.venv/bin/python v29/tests/test_agent_loop.py
.venv/bin/python v29/tests/test_agent_loop.py --live
.venv/bin/python v29/tests/test_terminal_barrier.py
.venv/bin/python v29/tests/test_terminal_barrier.py --live
.venv/bin/python v29/tests/test_session.py
.venv/bin/python v29/tests/test_session.py --profile g1-r
.venv/bin/python tools/compose_cordis_projection.py --check
.venv/bin/python v29/tests/test_settlement_projection.py
.venv/bin/python tools/check_g3_regression.py --through G3-S8 --full
```

The last command must remain green, including its 19-item aggregate, before
every G4 commit. The G3 profile, G1 vector result and G2 behavioral evidence are protected
by re-running that command; G4 does not rewrite them. Because contract v2 permits the
controlled root `v29/migrations.py` catalog/profile exception, fresh G2 evidence digests
may differ across source revisions even when the required pass lines and `8/2585` behavior
remain green.

The common failure mode is a missing Rust toolchain on `PATH` (G3 builds the
native crate); export `$HOME/.cargo/bin` before the regression command.

<!-- BEGIN A5 2026-12-28 RECONCILIATION -->
## A5 2026-12-28 — 混入段落的归属说明与计数坐标

**归属：** 本文件 `:41-50` 的 "Final frozen-byte closeout evidence record (2026-12-22 18:00)" 一节是该文件顶部 `:3-39` 所述基线的组成部分，但它的内容是 **G3 的冻结字节 closeout 记录**（`final_head=47deacf`、A/B run id、GC-01..GC-11、`24 gates / 1213 cases`、`vector 21/0/2`），不是 G4 的 gate 结果。G4 自身没有 GC 编号；其证据是 S0–S3（`:303-310`）与 `G4-AL-*`/`G4-TB-*`（`:317-334`）。同一说明也写在 `docs/reviews/v29-g4-deviation-ledger.md` §A5.1。

| 量 | 值 | 坐标 |
|---|---|---|
| G4 static | `test_agent_loop.py` 21、`test_terminal_barrier.py` 9 | 本文件 `:60` |
| G4 live | `test_agent_loop.py --live` 102、`test_terminal_barrier.py --live` 43 | 本文件 `:61` |
| G4 runtime structural | `test_session.py` 44、`test_session.py --profile g1-r` 44 | 本文件 `:62` |
| G3 在 G4 closeout 时点 | 22 gates / 632 cases（历史时点） | 本文件 `:63` |
| G3 收口时点 | 24 gates / 1213 cases、aggregate 19/19、vector 21/0/2 | `docs/reviews/v29-g3-conformance-matrix.md` + `docs/reviews/v29-g3-closeout-matrix-2026-12-22.md:7-16` |
| D-G2-17 之后的保护性基线 | 26 gates / 1318 cases（同一 runner，+2 gates/+105 cases） | `docs/plans/v29-m2-cordis-ports-real-authority-2026-12-24.md:9,84` |

三者是不同时点，不可互换。本节只补归属与坐标，不改写任何 stage row、verdict 或 non-claim。
<!-- END A5 2026-12-28 RECONCILIATION -->
