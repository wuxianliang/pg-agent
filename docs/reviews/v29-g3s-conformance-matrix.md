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

## 0.1 Current G3 baseline note (2026-12-22)

The G3 baseline beneath this appended segment is now a **projected 24 gates / 1068 cases**
with aggregate composition **19/19** (the op33 focused gates are measured, but a fresh full
regression run on the final op33 tree is still pending); the G3-S5 registry gate is 139 cases (the additive version-10/11
catalog/profile wiring had brought it to 134, and op33 approval-checkpoint inventory/ACL
checks add 5), `test_g3_pg_ledger.py` is 24 cases, and `test_g3_native_owner.py`
is now 45 cases (up from 33 because of the op33 approval-checkpoint lanes). Together the
op33 native-owner +12 and registry +5 increments account for the 1051→1068
main-regression increase. Independently,
`v29/tests/test_g3_schema_v3.py` passes 454 cases for migration 10
(`0010_exec_obligation_contract_v2`), migration 11 (`0011_exec_new_attempt_policy`),
generated `schema_v3.sql`/`schema_v3_retry.sql`, the `g3v2` profile
`1,2,3,4,5,7,8,10,11`, strict canonical payload validation before `jsonb` normalization,
method-aware replay identity `(session_user, request_key, method, strict payload digest)`,
v2 committed/replay/stale/conflict/refusal shapes, read-only `obligation_get` authoritative
reread, retry admission/redemption, and the compensation action-edge approval checkpoint.
That independent schema-v3 gate is not in the 24-gate regression.

This note does not widen G3s. The G3s live evidence above remains on the legacy G3 chain
`1,2,3,4,5,7,8`; schema v3 and migration 11 are exec-side additive work, not a Cordis
kernel mutation and not a G3s vector. GC-05 remains **in progress / partial**, but vector
execution is no longer absent: twenty required lanes pass (the first five ES lanes,
`OA-ADMIT-001`, `OA-ADMIT-REPLAY-001`, `OA-EXPIRY-001`, `OA-VISIBILITY-001`,
`ES-BOUNDARY-001`, `ES-OUTCOME-001`, `OA-CLAIM-CAS-001`, `ES-CLAIM-CAS-001`,
`ES-RETRY-001`, `ES-RETRY-002`, `ES-RETRY-003`, `ES-UNKNOWN-001`,
`OA-CLAIMED-NO-BOUNDARY-001`, `OA-COMP-NOTSENT-001` and `OA-APPROVAL-001`). The sole
remaining required OA/ES lane, `OA-EXPIRY-002`, remains `not_run`, and
`OA-CANCEL-001`/`OA-RESTORE-001` are the two deferred `not_applicable_for_g3` rows. The
runner partition is `pass=20` / `not_run=1` / `not_applicable=2` in the independent
343-case gate.
Schema v3 and the PostgreSQL ledger adapter now implement production approval/expiry,
compensation/not-sent/visibility, and absent-record not-sent CAS semantics. Migration 11
adds durable `v29_exec.new_attempt_authorizations`, closed `PeerDedupDescriptorBindingV1`
admission, exact cross-attempt peer-dedup wire-key byte checking (`wire_key_bytes_differ` on mismatch), trusted
`SETTLED/known_not_sent` admission, and attempt>1 redemption on the `g3v2` chain only
through the obligation row lock/generation CAS plus same-transaction SQL revalidation/atomic
`issued -> consumed` transition. Frozen legacy chains without the authorization table keep
their frozen direct-insert path. `ES-RETRY-002` and `ES-RETRY-003` now have pass evidence at
vector level. The absence branch is narrow: `mark_not_sent`/
`reconcile_orphan` may write `planned -> resolved_not_sent` only when the obligation is
still `planned`, explicit non-empty `expected_version` exactly matches the generation
re-read under lock, the same transaction holds the obligation row lock/CAS,
`execution_count=0`, no boundary exists, and no restore/owner-generation ambiguity is
present. It shares the obligation-row linearization point with the first real
`PermitSqlAdapter.claim`; the loser is zero-write. Recorded restore epochs and
owner-generation-chain gaps fail closed. The execution-present branch keeps its strict
evidence validation unchanged: the claimed/known-not-sent shape, no boundary, compatible
visible pre-dispatch evidence, and no contradictory/unreadable evidence or attempt-set
ambiguity are required. These are focused SQL/ledger gate evidence only.
The op33 compensation action-edge approval checkpoint is production-partial evidence only:
its strict request contains `approval_ref` and the action `boundary_ref` plus obligation,
run and policy binding; SQL requires the consumed approval's `consumed_boundary_ref` to
equal that exact boundary, and the owner path performs the checkpoint after revalidation,
the initial IDLE check and the action-edge clock check, then re-checks IDLE after commit.
Expired, revoked, wrong-binding, wrong-or-missing consumed-boundary, malformed and unknown
results fail closed before action. This does not execute or close the `OA-EXPIRY-002`
vector lane. Operator authoritative-reread/cancel interaction and restore
checklist/dispatch-reopen vector semantics are not closed.

GC-08 is also only **production partial** in the current tree, outside the G3s segment.
Additive migration 12 `0012_cordis_settlement_projection_v2` depends on `(7, 8)`, binds
composer-generated `v29/cordis/schema_v3_projection.sql` through
`guarded_projection_manifest.json`, and forms the distinct `g4v2` profile
`1,2,3,4,5,7,8,9,10,11,12`; legacy `g3`/`g4` remain unchanged. `v29_cordis.advance_v2`
delegates `v=1` to frozen `advance` and adds only the closed `v=2/class=not_sent`
completion. That `not_sent` completion is versioned and additive: runtime code does not
directly write frozen `v29_cordis.effects`/`runs`. `CordisSqlDriver` and
`SettlementProjectionWriter` project only committed V25 settle facts; `send_uncertain`
uses frozen v1 `unknown`, `known_not_sent` uses `advance_v2`, and `responded_ok/error`
fail closed as `not_run`/refusal while the GC-07 ToolResultRecord lifecycle is absent or
not exactly aligned. Worker recovery projects before dispatch and never re-sends a
recovery-only effect. The focused `test_settlement_projection.py` gate is 92 cases. This
does not alter G3s evidence. The current regression projection is 24 gates / 1068 cases with aggregate composition
19/19 (final full rerun pending), the independent schema-v3 gate is 454 cases, and the vector partition is
`pass=20`/`not_run=1`/`not_applicable=2`; `ES-UNKNOWN-001`,
`OA-CLAIMED-NO-BOUNDARY-001` and `OA-COMP-NOTSENT-001` now have OA/ES vector pass evidence,
while `OA-EXPIRY-002` remains the sole required `not_run` lane.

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
acceptance closes the permit-boundary deviation only. Overall G3 remains
**not closed** because the full-scope closeout rows GC-05 through GC-11 are still open in
`docs/reviews/v29-g3-closeout-matrix-2026-12-22.md`. R2/F7 is closed only within the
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
acceptance removes the former open-deviation dependency caveat, but it does not make G3
closed: any G4 document that restates the G3 baseline must carry the remaining GC-05
through GC-11 and private trusted-clock qualifiers rather than claiming full G3 closure.
