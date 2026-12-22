# V29 G3s conformance matrix

**Verdict: the G3s M1–M4 gates are green on this tree, with the accepted trust-boundary limits recorded in the deviation ledger.** G3s is an appended segment after G3; it does not rewrite G2/G3 artifacts, did not itself change the migration catalog, and does not claim G4/G5/G7 or a production runtime. The frozen `0007_cordis_kernel` and `guarded_ddl_manifest.json` remain byte-identical. Separate later GC-05/GC-08 increments have added contract-v2 migrations 10/11 and settlement-projection migration 12 outside the G3s segment; they do not retroactively make G3s a schema or vector-execution gate.

| item | value |
|---|---|
| gate segment | G3s (appended after G3) |
| plan | `docs/plans/v29-aw-plugin-layer-shape-2026-12-20.md` |
| contract note | `docs/reviews/v29-g3s-contract-note.md` |
| type layer | `v29/cordis/slots.py` |
| gate | `v29/tests/test_cordis_slots.py` |
| static gate | `.venv/bin/python v29/tests/test_cordis_slots.py` — 63 cases, exit 0 |
| live gate | `.venv/bin/python v29/tests/test_cordis_slots.py --live` — 277 cases, exit 0 on the G3 scratch PostgreSQL 18.4 chain |
| CLI | `python -m v29.cli slots --profile g3` (static) and `--live` (read-only projection) |
| applied chain (live) | legacy G3 chain `1,2,3,4,5,7,8`; version 6 remains the reserved wasm hole. The separate additive `g3v2` chain is `1,2,3,4,5,7,8,10,11`, the GC-08 `g4v2` chain is `1,2,3,4,5,7,8,9,10,11,12`, and neither is the G3s live profile |
| G3 gate precondition | G3-S8 completion evidence in LoopX records `g3_accept=pass`; this is gate evidence, not full-scope G3 closure. G3s did not modify `v29/exec/**` and did not rerun G3 acceptance |
| kernel mutation | none by G3s: zero DDL, zero new migration, zero `v29/cordis/schema_*` changes by G3s (the later exec-side versions 10/11 and Cordis projection version 12 are outside G3s) |

## Final frozen-byte closeout evidence record (2026-12-22 18:00)

This section is an **evidence-record-only documentation update**. It changes no code and is not itself part of the verified frozen bytes. On frozen HEAD `47deacf`, two consecutive complete closeout runs passed:

- run A `g3-closeout-final-20261222T1800-a`: receipt digest `c9c3353fb73ffcc6aff158bc9f0c71d229f3597f7ed2f7caa534cf313aa2f88d`; coverage digest `7c923f5c892f7b3df1469cb04367d6642db60bc489ead4d5c57efd6e3f3f9912`;
- run B `g3-closeout-final-20261222T1800-b`: receipt digest `8ae173f5d5339429c954d06beb9310806f7c911464373cdc589d42540d335bbc`; coverage digest `9657a8c81f56e14f880943df9329fffadb85771dcfd824ff39629676efc85112`.

The two runs bind exactly the same `final_head`, HEAD tree digest, and tracked working-tree source digest. Each passed regression `24 gates / 1213 cases`, aggregate composition `19/19`, and vector partition `pass=21 / not_run=0 / deferred=2`. Run B's coverage rows are GC-01 through GC-11 all `pass`. Accordingly, GC-09/GC-10/GC-11 are active `pass`, and overall G3 may be stated as **full-scope closeout evidence complete for frozen HEAD `47deacf`**.

This evidence status does not widen the technical claims: it does not imply G4/G5 readiness, exactly-once external effects, multi-host/cross-host behavior, universal clock agreement, independent lease provenance, live provider/network IO, hostile-native-caller resistance, or a general-purpose PostgreSQL `LedgerPort`. Because the present documentation-only delta changes tracked bytes, the resulting new HEAD `298279b` received two consecutive verification closeout runs; the final private receipt/coverage pair for the post-documentation tree is bound to HEAD `298279b`; the `47deacf` pair remains the prior record. Earlier stage-by-stage passages that describe preliminary implementation, `not_run`, or final-closeout-pending status are point-in-time history; the active closeout status is defined by this record and the closeout matrix's required rows, while the scoped production qualifiers remain unchanged.

## 0.1 Current G3 baseline note (2026-12-22)

The G3 baseline beneath this appended segment is now a **measured 24 gates / 1213 cases**
with aggregate composition **19/19** on the current integration tree. Preliminary closeout
run `g3-closeout-prelim-20261222T1725` passed and bound the same 24/1213 plus aggregate
19/19; final same-byte double-run evidence is complete for frozen HEAD `47deacf`; verification on the post-documentation HEAD `298279b` is complete. Count composition: the earlier
op33 native-owner +12 and registry +5 increments accounted for `1051→1068`. The GC-06-only
intermediate projection was 1130 cases with process-wire at 72; that point-in-time count is
retained. The pre-integration GC-07 projection was 1159 cases with process-wire at 81;
that point-in-time count is also retained. The current increments are
`v29/tests/test_g3_process_wire.py` growing from 11 to
92 cases (+81), `test_g3_tool_result.py` growing from 11 to 31 cases (+20), and
`test_g3_toolchain.py` growing from 25 to 26 cases after the new v25-process assertion
(+1), hence the pre-GC-09 projection `1068+81+1+20=1170`; that count is retained as
history. GC-09 initially brought `test_g3_evidence.py` from 11 to 27 cases (+16) and
`test_g3_accept.py` from 50 to 73 cases (+23), an S8 increase of 39 cases, making the then-active count 1209; those accept-73/1209 figures are implementation-partial point-in-time history. Subsequent GC-11 prior-run proof tests brought accept 73→77 (+4), making the active count 1213. `test_g3_native_owner.py` remains 45 cases,
`test_g3_registry.py` remains 139 cases, and `test_g3_pg_ledger.py` remains 24 cases. Independently,
`v29/tests/test_g3_schema_v3.py` passes 454 cases for migration 10
(`0010_exec_obligation_contract_v2`), migration 11 (`0011_exec_new_attempt_policy`),
generated `schema_v3.sql`/`schema_v3_retry.sql`, the `g3v2` profile
`1,2,3,4,5,7,8,10,11`, strict canonical payload validation before `jsonb` normalization,
method-aware replay identity, v2 response/refusal shapes, read-only `obligation_get`,
retry admission/redemption, and the compensation action-edge approval checkpoint. That
independent schema-v3 gate is not in the 24-gate regression.

This note does not widen G3s. The G3s live evidence above remains on the legacy G3 chain
`1,2,3,4,5,7,8`; schema v3, migration 11, migration 12 and the GC-06 native wiring are
outside the G3s segment, not Cordis kernel mutations and not G3s vectors. GC-05 required
vector-lane execution evidence is now complete: all twenty-one required lanes pass,
including `OA-EXPIRY-002`; `OA-CANCEL-001` and `OA-RESTORE-001` remain the two deferred
`not_applicable_for_g3` rows. The runner partition is `pass=21` / `not_run=0` /
`not_applicable=2` in the independent 358-case gate. At that pre-final point this did not make
GC-05 or overall G3 pass. The subsequent frozen HEAD `47deacf` A/B closeout evidence is complete;
operator/restore scope outside the required lanes remains a technical non-claim, not missing closeout evidence.

Schema v3 and the PostgreSQL ledger adapter continue to provide production-partial
approval/expiry, compensation/not-sent/visibility, absent-record not-sent CAS and retry
admission/redemption semantics. Migration 11 keeps frozen legacy chains unchanged where the
authorization table is absent; on `g3v2`, attempt>1 redemption goes through the obligation
row lock/generation CAS and same-transaction SQL revalidation/atomic consumption. The op33
compensation action-edge approval checkpoint remains production-partial evidence only:
the strict request binds `approval_ref`, the exact action `boundary_ref`, obligation, run
and policy; invalid/unknown checkpoint results fail closed before action with IDLE checks
around the checkpoint.

GC-06 is now **production partial**, not a general production pass, even though its frozen-byte
closeout-evidence row passes on HEAD `47deacf`. `NativeOwnerExecute` accepts optional
`process_invocation={descriptor,args}`; when absent, the legacy deterministic fixture
fallback remains. The native wrapper binds typed descriptor/args, descriptor/input digests,
the per-attempt reservation and the reconstructed invoke-frame digest before side effects.
At the action edge it constructs strict trusted roots from host-local
`process_context.trusted_roots`, requires canonical no-symlink trusted-root containment,
owner/mode and stat/open device+inode consistency, uses a scrubbed fixed-PATH environment
without a shell, and invokes vendored `ProcessInvokeExecutor` for a real child exactly
once. Response validation covers strict frame decode, caps, raw stdout digest,
observation digest/wire hash and external-IO count; unknown is not replayed and recovery
does not respawn. The focused owner-entry gate is 92 cases (72 at the GC-06-only stage and
81 at the pre-integration GC-07 stage).
This does not close the
post-boundary `known_not_sent` ledger representation, complete replacement-window closure,
GC-06 vector lanes, or the remaining GC-07 production scope; the frozen-byte closeout pass does
not widen those production claims.

GC-07 is now **scoped production pass / overall production partial**, not a general full production pass, also outside the G3s segment. The real-process
owner path durably writes validated exact raw response-frame bytes to a deterministic
digest-addressed private guard-local file (`O_EXCL`, mode 0600), fsyncs file then directory,
refuses same-key overwrite/respawn, carries closed op31 metadata, validates strict v25 response
depth/key/error profile and deterministic filename binding before PostgreSQL promotion, writes the pending
ToolResultRecord in the op31 transaction, revalidates local bytes before settle, flips
pending→settled in the settle transaction, and recovers by exactly-once promotion/replay or
ordinary settle without rerunning. Corruption/mismatch yields quarantine/debt rather than
success. Focused evidence is `test_g3_tool_result.py` 31 cases plus the 92-case process-wire
gate. `NativeOwnerExecute.recover` is now the production restart/recovery entry: it only
authenticates digest-addressed guard-local response bytes and calls `ledger.recover_tool_result`,
never spawning or rerunning the child. The crash-after-child-before-op31 lane proves exactly-once
promotion/replay or quarantine/debt without respawn; the crash-after-op31-before-settle lane
proves ordinary-path recovery-settle with spawn count unchanged. Those scoped lanes are
evidence-backed production pass. Crash-before-op31 outcome receipt/settle reconstruction, the
complete owner reconciler/worker loop, general provider shapes and GC-07 vectors remain open,
so GC-07 overall remains production-partial; the frozen-byte closeout pass does not widen that
production claim.

GC-08 remains **overall production partial** in the current tree, outside the G3s segment, although
the scoped real-process projection lanes below are evidence-backed production pass.
Additive migration 12 `0012_cordis_settlement_projection_v2` depends on `(7, 8)`, binds
composer-generated `v29/cordis/schema_v3_projection.sql` through
`guarded_projection_manifest.json`, and forms the distinct `g4v2` profile
`1,2,3,4,5,7,8,9,10,11,12`; legacy `g3`/`g4` remain unchanged. `v29_cordis.advance_v2`
delegates `v=1` to frozen `advance` and adds only the closed `v=2/class=not_sent`
completion. Runtime projection is fact-led and versioned: `send_uncertain` uses frozen v1
`unknown`, `known_not_sent` uses `advance_v2`, and `responded_ok/error` fail closed when
the exact settled GC-07 ToolResultRecord is absent or not exactly aligned. GC-07 now provides
normalized production-shape rows from the real process path. Worker recovery projects before
dispatch and never re-sends a recovery-only effect. The focused `test_settlement_projection.py`
gate is 130 cases (100 at the pre-integration writer stage and 92 at the initial GC-08-only
stage; those historical counts are retained). Two real `g4v2` lanes now run production
`SessionAPI` → real claimed `tool_call` → `NativeOwnerExecute(process_invocation)` exactly once
and project real-process `responded_ok`/`responded_error` to terminal Cordis `succeeded`/`failed`
with exact replay and no additional spawn. Those scoped lanes are evidence-backed production
pass. GC-08 does not alter G3s evidence and remains production-partial because general shapes,
vector lanes and the broader production scope remain open; the completed frozen-byte
closeout evidence does not widen that production scope.

GC-09 is also outside the G3s segment and is now **pass for final frozen-byte evidence binding**
on HEAD `47deacf`; this does not widen G3s. The current
tree adds `v29-g3-closeout-receipt-v2` / `v29-g3-closeout-coverage-v2` and
`v29/exec/accept.py --closeout`; the receipt binds final HEAD, HEAD tree digest, tracked
working-tree source digest, Python/Rust/PostgreSQL/platform environment, the full `g4v2`
chain `[1,2,3,4,5,7,8,9,10,11,12]` plus reserved hole `6`, S0–S8/regression/aggregate
terminals, vector manifest/summary/runner digests and counts, schema_v3, settlement
projection, tool-result and process-wire focused terminals, both composer checks, artifact
hashes, cleanup proof and a domain-separated digest. Coverage fixes GC-01..GC-11 rows in
order with closed status and non-empty evidence refs. The closeout path runs fresh
regression/vector/focused/composer/chain-binding producers, rechecks HEAD/tree/source
digests before and after, fails closed without a green pair on drift or missing/failing/
`not_run` input, and writes private append-only `O_EXCL`/0600 evidence under a 0700
directory with byte-for-byte readback validation; same-run-id rerun is refused. Focused
counts are `test_g3_evidence.py` 27 cases (11→27, +16) and `test_g3_accept.py` 77 cases
(50→73, +23 at the implementation-partial point; then 73→77, +4 for GC-11 prior-run proof tests),
with the active measured regression total now 24 gates / 1213 cases. The post-implementation-partial code delta is limited to GC-11 prior-run proof tests (accept 73→77, +4) and the pinned Rust environment correction. A real preliminary closeout
run passed with run id `g3-closeout-prelim-20261222T1725`: 24 gates / 1213 cases, aggregate
19/19, vector partition `pass=21` / `not_run=0` / `deferred=2`, receipt digest
`2d2f3055fa7fcc94f25a1f60a517a3db17d561fabfee0b3df5fd5a35bec0c5bd`, and coverage digest
`a5420b4c370a29ab34a6ecff1e419f7bdea0fac515682f5f49b839059888dadb`. Its coverage rows are
GC-01..GC-10 `pass` and GC-11 `not_run`; that partition is preliminary history. Final runs A
`g3-closeout-final-20261222T1800-a` (receipt `c9c3353fb73ffcc6aff158bc9f0c71d229f3597f7ed2f7caa534cf313aa2f88d`, coverage `7c923f5c892f7b3df1469cb04367d6642db60bc489ead4d5c57efd6e3f3f9912`) and B `g3-closeout-final-20261222T1800-b` (receipt `8ae173f5d5339429c954d06beb9310806f7c911464373cdc589d42540d335bbc`,
coverage `9657a8c81f56e14f880943df9329fffadb85771dcfd824ff39629676efc85112`) both passed on frozen HEAD `47deacf` with identical final_head/tree/source
binding, regression `24 gates / 1213 cases`, aggregate `19/19`, and vector partition `pass=21` /
`not_run=0` / `deferred=2`; B coverage rows are GC-01..GC-11 all `pass`. GC-09/GC-10/GC-11 are
therefore pass. The post-documentation HEAD `298279b` received two verification closeouts, and its final
private pair will be bound to that new HEAD.

GC-03 accounting is behavioral rather than a fresh-evidence-digest byte freeze: the G1
execution SHA remains unchanged and G2 must pass `g2_accept=pass` / `g2_evidence=pass`
with `8 gates / 2585 cases`. Contract v2 explicitly permits the controlled catalog/profile
exception in root `v29/migrations.py`, so fresh G2 evidence digests may change with that
source; this matrix does not claim that all bound source bytes are invariant.

## 1. Milestones

| milestone | result | evidence |
|---|---|---|
| M1 | pass | `5f9e984`: plan status active; `v29-g3s-contract-note.md` freezes D1–D7, failure semantics, drain-and-cutover and the explicit G3s path matrix; design §5.1 adds the phase derivation; G0 validator pass |
| M2 | pass | `e8295c6`: static type layer and vectors; M2 ran 58 cases; no PostgreSQL and no DDL |
| M3 | pass | `2f9777c`: live fixture and default lifecycle; install/pin/inverse/g2-registry/g3-registry regressions green; M4 and review fixes later added the live projection and boundary vectors, bringing the final live run to 277 cases |
| M4 | pass | CLI projection, conformance matrix, deviation ledger and README increment; all stage gates rerun on the final tree and pushed |
| Review fixes | pass | Review verdict `accept-with-fixes`; all must-fix findings and suggestions were addressed in the follow-up tree, with the live gate moved to the G3 chain, SLOT-007 bound to the live pin, SLOT-014 proved at the host boundary, and malformed intercepts rejected |

## 2. Vector results

| vector | result | proof |
|---|---|---|
| SLOT-001 | pass | static: `prompt` is an unknown phase; phase errors are distinguishable from mechanism-kind errors; the manifest cannot add a `phase` field |
| SLOT-002 | pass | live: a second provider at the same slot stays unregistered and fails with `provide_conflict/address_conflict`; a direct duplicate contribution insert is rejected by the existing partial unique index (`23505`) |
| SLOT-003A | pass | static: one manifest requiring `slot:model:main` and `slot:model:cheap` is rejected |
| SLOT-003B | pass | live: two independent consumer fibers pin main and cheap independently; both pins retain the provider contribution, epoch, contract digest and frozen descriptor |
| SLOT-003C | pass | live: `run_bindings_valid()` accepts one `model_call`, rejects two `model_call` entries, and accepts model plus tool |
| SLOT-004 | pass | live: a withdrawn and then released cheap provider is unresolvable; the live main provider remains resolvable and is never used as a fallback |
| SLOT-005 | pass | live: a default provider withdrawn under a live pin keeps the pin's contribution, episode, epoch, contract digest and frozen descriptor; provider P6 is deferred; consumer teardown releases the original pin; the provider inverse follows the original contribution. See D-G3S-02 for the call-classification limit |
| SLOT-006 | pass | live: one manifest exports model and tools; both contributions register and both phases project |
| SLOT-007 | pass | live: `project_slots()` is zero-write and matches contribution and pin rows; the test selects the contribution referenced by the live pin and asserts the projected pin list contains that live pin; the CLI live run against a seeded G3 scratch cluster matched the same projection |
| SLOT-008 | pass | live: `slot:tools:cheap` is one full pin key with frozen provider epoch, contract digest and descriptor |
| SLOT-009 | pass | live: replace starts with withdraw/drain, replacement activation fails while the old pin is live, no inverse occurs early, and replacement succeeds after pin release |
| SLOT-009B | pass | live: a two-phase provider is held at the pin barrier in both pinned-high and pinned-low layouts; after release, inverse follows strict `seq DESC`; no partial release is assumed |
| SLOT-010 | pass | static: `workspace`, `memory` and `event` are unknown phases and rejected |
| SLOT-011A | pass | static: local scope `slot:*` realm overrides and intercept rules are rejected |
| SLOT-011B | pass | live: inherited `slot:*` override/intercept, a closed scope, a missing scope, a non-root effective realm, malformed intercept envelopes/rules and malformed override values all fail closed |
| SLOT-012A | pass | static: `uses`, `exports` and any extra manifest top-level field are rejected |
| SLOT-012B | pass | live: `manifest_shape_valid()` rejects the negative manifest and accepts the legal slot manifest; the normal install entry rejects the negative and accepts the legal one; the negative transaction is inspected before rollback and the committed snapshot is unchanged |
| SLOT-013 | pass | static and live host constructor: `slot:model:*` with non-`model_call`, and `slot:tools:*` with non-`tool_call`, are rejected symmetrically |
| SLOT-014 | pass | live host boundary: reserved phases are rejected by the validated install/manifest path before DB submission, with a zero-write snapshot; positive installs also run through the same validator. The frozen kernel itself has no phase vocabulary (see D-G3S-01) |

## 3. Regression evidence

Run on the final tree, from the repository root:

```bash
uv run --frozen python v29/tests/test_cordis_slots.py
uv run --frozen python v29/tests/test_cordis_slots.py --live
uv run --frozen python v29/tests/test_cordis_install.py
uv run --frozen python v29/tests/test_cordis_pin.py
uv run --frozen python v29/tests/test_cordis_inverse.py
uv run --frozen python v29/tests/test_g2_registry.py
uv run --frozen python v29/tests/test_g3_registry.py
uv run --frozen python -m v29.cli slots --profile g3
uv run --frozen python -m v29.cli slots --profile g3 --live
```

Recorded results: slots static `63` cases; slots live `277` cases on the G3 chain; install `188`; pin `82`; inverse `405`; g2 registry `48`; g3 registry `100` at the original G3s closeout and `134` on the pre-op33 migration-11 tree after additive version-10/11 catalog/profile assertions; CLI static exit `0` and stable; CLI live exit `0` (temporary scratch cluster, empty projection; a separately seeded G3 scratch cluster produced model/tools rows and matched `project_slots()`). The CLI verifies that the requested profile's migration ledger matches the target before projecting, uses a read-only session, and recognizes only target-selecting libpq variables. G0 artifact validation remains pass.

## 4. What G3s adds and does not add

G3s adds a host-side type system:

- the seven-value `phase` vocabulary and full `slot:<phase>:<stack>` key grammar;
- constructor checks for manifests, capabilities, model-slot cardinality and reserved scope keys;
- a fail-closed live scope-ancestry check;
- a read-only `slots` projection over existing `contributions/pins` rows.

G3s does not add:

- any SQL table, column, index, CHECK or migration version;
- a change to `contributions.kind` or `pins` semantics;
- middleware stacking, per-hook/per-kind `uses` routing, or reload widening approval;
- a production runtime default component (the fixtures are ordinary install/activation probes);
- a guest-imported `ask`/consent API;
- any G4/G5/G7 contract or implementation claim.

## 5. Evidence boundary

The live gate uses the repository's scratch PostgreSQL 18.4 path on the G3 profile (`1,2,3,4,5,7,8`) and destroys the cluster with cleanup proof. It does not use a provider network, credentials or production database. The CLI live path is read-only; when no explicit PostgreSQL target is supplied it creates a temporary scratch cluster only to exercise the read path, and it never prints a DSN, socket path or credential. The projection filters to legal slot rows (service contribution, root realm, parseable slot key); direct SQL or a hand-built envelope that bypasses the host constructor is outside the G3s trust boundary.

## 6. Review record

The post-implementation Review workflow ran in a clean RepoPrompt workspace:

- workspace `3E7DA36C-A206-423C-AFC7-5E5ED58BAE11`, window `8`, context `A3C1B2E8-CBBF-4B04-9C88-438C76167CD6`
- session `85582F79-CDE9-4F23-AA5E-E18C7BB30C76`, workflow `Review`, scope `d794dfc..fec089b`
- verdict `accept-with-fixes`

The review identified five must-fix items: SLOT-014's live host boundary was not wired, the matrix claimed a G3 chain while the live fixture used G2, SLOT-007 could inspect a released contribution and skip the live pin, malformed intercept envelopes were not rejected fail-closed, and the projection used two statements rather than one snapshot. The follow-up tree addresses all five and the suggestions: builtin stack/type checks, narrowed CLI target variables with profile verification and a read-only session, a stronger SLOT-012B no-write assertion, symmetric SLOT-013 coverage, no unbound migration name on early failure, and accurate "does not connect" CLI wording. The final static and live gates above were rerun after those fixes; no review finding is left open in this tree.

## 5. Bounded exception: G3s completion is not G3 closure

G3s is an appended segment. Its completion must not be read as closing G3. **D-G3-01 was
split** on 2026-12-20 (`v29-g3-deviation-ledger.md`). At that time neither half was
accepted: the engineering half had just received its fourth rejection and the wording half
was being corrected with it. Since then both `01a` and `01b` have been accepted. That
acceptance closes the permit-boundary deviation only. Since then, frozen HEAD `47deacf` has
completed full-scope closeout evidence through two consecutive final runs; GC-09/GC-10/GC-11 are
pass in `docs/reviews/v29-g3-closeout-matrix-2026-12-22.md`. R2/F7 is closed only within the
private trusted-clock contract: the `1000 ppm` rate bound, no-forward-step database-clock
behavior and lease provenance are premises, not universal clock or lease-provenance
guarantees.

| item | value |
|---|---|
| deviation | D-G3-01 **split on 2026-12-20** — `01a` engineering and `01b` wording are both accepted; see `docs/reviews/v29-g3-deviation-ledger.md` |
| owner | no active D-G3-01 remediation remains in G3s; remaining full-scope work is owned by the G3 closeout matrix, not the G3s segment |
| exit criteria | the independent acceptance matrix `docs/designs/v29-g3-d-g3-01-split-acceptance-matrix-2026-12-20.md` has been satisfied for D-G3-01; it does not discharge GC-05 through GC-11 |
| what must not be claimed | anything outside the ledger's D-G3-01 split section: no authority boundary against arbitrary in-process code, no exactly-once effect, no live-provider proof, no cross-process uniqueness, no privileged-writer resistance, no universal clock agreement, no independent lease provenance |

**Dependency note for G4.** G4 (Agent Run: six verbs, model/tool loop, event modes,
terminal barrier) is Cordis-level and does **not** consume dispatch permits. The D-G3-01
acceptance removes the former open-deviation dependency caveat. Any G4 document that restates the
G3 baseline may record full-scope closeout evidence complete for frozen HEAD `47deacf`, but must
also carry the binding non-claims and must not infer G4/G5 readiness, exactly-once effects,
multi-host behavior, or universal clock agreement.
