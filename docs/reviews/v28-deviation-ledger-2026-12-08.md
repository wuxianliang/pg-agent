# V28 Deviation Ledger

Status: **M1/M2/M3 implementation complete on the scratch conformance slice
(2026-12-09); no commit/push performed.** Production executed-dispatch proof
remains unavailable by design.

## Blocker-derived correction

### D-001 — durable error replay could not be represented by `WireEnvelope`

- **Finding:** plan §3.6 requires an exact replay to preserve a deterministic
  domain error while exposing `disposition=replay`. The completed
  `v28/contracts.py` rejected every non-ok envelope whose disposition was
  `replay`, making the required result impossible and causing replay to fall
  into `unknown`.
- **Correction:** minimally changed only the `WireEnvelope.__post_init__`
  disposition invariant. Non-ok `replay` is now allowed; non-ok `committed` and
  ok non-committed/non-replay remain invalid.
- **Authorization handling:** `contracts.py` is explicitly listed in the M1
  allowlist. This was an in-scope invariant correction, not a scope exception.
  No contract/state/schema/migration/harness/protected-test file outside the M1
  list was changed for D-001.
- **Evidence:** `test_storage.py` repeats a durable `stale_revision` receipt and
  asserts `disposition=replay` with the original `stale_revision` error. All
  four gates exit 0.

## Deliberate M1 fail-closed deviations from later milestones

D-002–D-003 describe the historical M1 phase boundary. M3 implements the positive
scratch paths; the production proof-source limitation in D-002 remains.

### D-002 — no production quiescence proof source

M1 has no M2 dispatch facts or M3 trusted proof producer. `card_release`,
`card_accept`, and `card_reclaim_finish` therefore return `quiescence_required`;
releasing `card_block` does the same. An empty dispatch set is not treated as
execution-domain cleanup. This is the planned M1 guard, not a waived invariant.

### D-003 — positive M3 verbs remain unavailable

Positive drop/move without a retained Claim returns `milestone_unavailable`;
drop/move with a retained Claim fails `quiescence_required`. In M1,
`card_submit`, `card_reject`, and `card_reclaim_begin` also return
`milestone_unavailable` without changing Card, Claim, or paths; their positive
state transitions belong to M3. Public `evidence_attach`, Gate evaluation/waiver,
dispatch, quota, settlement, and export have no M1 production handler.

### D-004 — built-in evaluator digest literal

The plan requires a registered built-in evaluator digest but does not specify
its literal preimage. M1 freezes
`SHA256(b'{"v":1,"evaluator":"v28-builtin-gate-v1"}')` as
`BUILTIN_GATE_EVALUATOR_DIGEST`; GateDefinition creation rejects any other value.
Gate evaluation itself remains M3.

### D-005 — resume Decision scope convention

The Decision `scope` object is opaque in the wire contract. M1 fails closed
unless a referenced resume Decision has same-Epic provenance and scope
`{"operation":"card_resume","card_id":"<current Card UUID>"}`. No caller-supplied
actor or target principal is accepted.

### D-006 — planning-only root contract phase transition

The Deep Plan task correctly prohibited creating `v28/**`. After the accepted
review and explicit implementation authorization, M1 creates that directory.
The root contract test preserves the original no-`v28/` assertion and skips it
only when the accepted review records `Implementation authorization: granted`.
The review also records the normalized final plan hash. These two phase-transition
closeout edits are outside the M1 implementation file list and are tracked here
rather than misreported as implementation scope.

### D-007 — M1 review corrections

The M1 review required fail-closed and conformance corrections rather than new
milestone scope:

- strict repo → Epic → Card → Claim → Transfer lock ordering;
- aggregate advisory locking before event sequence allocation, including the
  artifact-import principal aggregate;
- artifact/Spec approval provenance hash checks, `review_evidence_ids` persisted
  through an explicit `uuid[]` cast, and a real nonempty existing EvidenceRef
  approval test;
- typed missing-quota eligibility evaluated last by the pure predicate (after
  access/Epic/Card/Claim/Spec/Gate/paths/workspace/capabilities/health/active
  intent), with non-owner + missing quota returning `permission_denied` and
  quiescing + missing quota returning `stale_epoch`;
- paused single-read fast path, actual PathClaim/ownership checks, and workspace
  verification outside DB transactions;
- production startup baseline verification with injected major/login allowlist;
- explicit `validate_result` before successful envelope construction;
- M3 submit/reject/reclaim-begin phase commands return `milestone_unavailable`;
- exactly-one agent resolution with no exact-scoped tie break;
- concurrent-claim successful event/receipt assertions and post-commit ACK-loss
  `unknown` → same-key replay coverage.

These corrections are implemented and covered by `test_storage.py`; none grants
M2/M3 production authority.

## M2 scope and deliberate remaining debt

The unavailable items listed in D-008 were the planned M2 boundary and are
implemented by M3 except for the production executed-dispatch proof source.

### D-008 — M2 implements dispatch/quota/N1, not M3 settlement or proof

M2 adds `v28/control/dispatch.py`, `recovery.py`, `quota.py`,
`v28/adapters/v27.py`, and the vertical gate, with additive M1 repository,
command/internal-receipt, state-machine, composition, inventory, and N1 harness
changes. It implements the durable phases, permits, trusted results, pure
observation, explicit reattach/reconcile, fixed cancel fencing, Epic-serialized
reservation, and the two atomic definitive no-send release paths.

The following remain intentionally unavailable and are not waived:

- `dispatch_settle` returns `milestone_unavailable`; full spent/released usage
  settlement and no-send close belong to M3;
- production execution-domain quiescence proof is unavailable, so release,
  acceptance, reclaim finish, and retained-claim drop/move keep paths held with
  `quiescence_required`;
- terminal poll, stale cancel, elapsed lease/time, and `recover_session` output do
  not establish cleanup or release quota;
- public Evidence/Gate evaluation and export remain M3.

### D-009 — same-process owner and scratch-only execution fixture

V28 production injects an already-constructed public `SessionControlAPI`; it does
not construct HostDB, HostJournal, HostWorker, a provider, or a second runtime.
The scratch harness alone builds the plan §6 V27 N1 chain and reopens the original
journal for cold recovery. A transient owner admission lock spans preflight,
permit, invocation, fresh read, and internal result recording; no V28 transaction
or PostgreSQL lock spans V27 I/O. Cold compositions share an injected runtime-owner
registry, and `composition.close()` closes the public V27 worker before recording
the owner as stopped. Reattach fails closed while any prior same-scope owner is
active. A fresh process with no transient owner record additionally requires a
trusted host stop attestation. Unresolved reconciliation additionally requires an
existing operator
EvidenceRef; resume alone cannot resolve an attempt. `max_steps == 16` is checked
at composition and before drive admission, and is never passed to
`recover_session`.

### D-010 — lockfile restoration after validation

The validation runner rewrote `uv.lock` as a tool side effect. It was restored to
the exact HEAD bytes after detection; no lockfile change is included. Subsequent
validation used `uv run --frozen` where applicable. No dependency installation was
performed.

### D-011 — M2 review corrections

The M2 review required fail-closed corrections within the same milestone:

- observation recording rejects cursor revision/event/registration/epoch/
  incarnation/driving-generation regressions and preserves terminal receipt facts;
- remote cancel rejects terminal or `blocked_unknown` snapshots and existing
  terminal receipts before permit or V27 invocation;
- `created` with zero attempts cannot reconcile or establish a run;
- unresolved reconciliation requires an existing operator EvidenceRef and proof
  that the prior runtime owner is closed/stopped; resume alone is insufficient;
- added submit post-commit crash, redirected reset, wrong identity/generation,
  corrected start preflight, terminal cancel, observation regression, created
  reconcile, and active-owner reattach negative vectors.

These are M2 safety corrections, not M3 proof or settlement authority.

## M3 scope, proof boundary, and review corrections

### D-012 — scratch-only executed-dispatch proof source

`v28/tests/harness.py` is the only `m3_fixture` issuer. Its capability is bound to
the attested scratch database and fake N1 carrier, reads the original PG
DispatchIntent/ExecutionReceipt, polls the original session/run/binding, requires a
terminal snapshot, and confirms fake cleanup before constructing the closed
`TrustedDebtRecord`. A caller-forged record, public proof route, or unprivileged
internal capability creates no trusted fact. Production composition has no fixture
producer, flag, or environment switch; an absent proof and the same fixture-source
row both return `quiescence_required` and preserve Claim, paths, and revision.
This is the plan's explicit M3 boundary, not a waived production invariant.

### D-013 — M3 review corrections within scope

The M3 implementation pass corrected the following scaffold issues without
changing V24/V27, the schema, designs, or Deep Plan:

- added a fixed literal golden proof-preimage byte/digest assertion alongside
  independent hashing and closed-DTO negative vectors;
- normalized PostgreSQL `uuid[]` capture values before exact dispatch-set checks;
- converted database timestamps to UTC before proof/Evidence freshness comparison;
- released the old Claim before inserting the replacement under the one-live-Claim
  index, within the same reclaim-finish transaction;
- incremented captured Dispatch owner fences at reclaim begin and revalidated the
  target principal mapping at finish;
- required exact Decision operation names and approved target Specs for drop/move;
- made duplicate settlement a no-op, rejected contradictory/unknown usage, and
  used the Card's Epic ID for quota effects;
- distinguished missing required Evidence (`pending`) from verified nonzero
  command exit (`failed`), retained nonzero Evidence for Gate evaluation, and
  required the latest GateResult/evaluator digest plus exact waiver scope/version;
- moved Gate/acceptance workspace verification to a ContextVar preflight before
  the PostgreSQL transaction; acceptance re-preverifies the current head. The
  preflight is receipt-aware: a visible same-principal/request-key receipt skips
  external verification and reaches the existing post-lock replay/conflict check;
- persisted export projection/watermark in one SQL statement, used the specified
  UUIDv5 name preimage and relative `target_ref`, verified completion bytes,
  wrote exactly one content-hash trailer, and added trusted-host `fcntl.flock`
  serialization with a cross-process older-revision competition test;
- handled FrozenMap export results and kept the export internal capability aligned
  with the composed dispatch authority;
- enforced Evidence Epic visibility/null-claim role admission and immutable
  dispatch/run/receipt/effect provenance; authenticated before verifier IO and moved
  command/test Evidence verification to receipt-aware preflight;
- made settlement quota effect IDs deterministic, rejected backdated fixture proof,
  rejected no-claim drop/move with residual intents/attempts/held quota, and returned
  full closed WireEnvelope shapes for CLI malformed input.

### D-014 — validation side effects and closeout

`uv run` rewrote `uv.lock` during validation. It is restored to the exact HEAD
bytes before the final diff audit. No dependency installation, V24/V27 change,
`.loopx` change, generated repository `_eos/` output, commit, or push is included.
Export tests write only under `TemporaryDirectory`.

### D-015 — M3 export module placement

Deep Plan §7.3 lists `v28/adapters/git_export.py`, while the implementation keeps
one-way rendering/publication in `v28/control/exporting.py`, PostgreSQL
authorization/publication orchestration in `v28/control/export_service.py`, and
trusted completion receipts in `v28/control/internal.py`. This preserves the
approved boundary that adapters consume injected execution ports while control
modules own fixed Repository calls and domain transactions; no V24/V27 adapter or
second runtime is introduced. `v28/api/__init__.py` and `v28/api/cli.py` are the
plan-listed CLI surface. `test_inventory.py` now uses explicit `M3_PATHS` rather
than mixing these files into `M2_PATHS`.

### D-016 — persisted export receipt snapshot

Final review required exact export replay and crash recovery to survive process
restart, projection changes, deletion, or newer replacement. `export_receipts`
now stores the original `projection` and closed `result` JSON objects with the
planned revision/watermark/hash, and the reviewed schema digest is updated. The
service rebuilds from that immutable receipt snapshot; it no longer relies on an
in-memory cache. A replay never regresses a newer publication.

## Scope and environment notes

- M3 modified implementation: `v28/control/commands.py`, `evidence.py`,
  `export_service.py`, `exporting.py`, `gates.py`, `internal.py`, `lifecycle.py`,
  `quiescence.py`, `settlement.py`, `v28/api/cli.py`, additive
  `v28/storage/repository.py`, `v28/storage/schema.sql`, `v28/storage/migrations.py`,
  and `v28/tests/harness.py`. M3 tests cover `test_inventory.py`, `test_storage.py`,
  `test_vertical_slice.py`, `test_cli.py`, and `test_git_export.py`.
- Added tests/docs: `v28/tests/test_storage.py`, `v28/tests/test_cli.py`,
  `v28/tests/test_git_export.py`, `v28/README.md`, this ledger, the conformance
  matrix, and the M3 EGM review addendum.
- Phase-transition closeout outside the M1 implementation list: the root
  `tests/test_v28_deep_plan_contract.py` authorization guard and the accepted
  review's normalized-hash/implementation-authorization addendum (D-006).
- No changes to V24/V27, `uv.lock`, or `.loopx`. The only schema/migration changes
  are the D-016 export receipt snapshot columns and their reviewed fingerprints.
- No real network/provider, dependency installation, or generated repository `_eos/`
  output. No commit or push is performed.

## Validation

| Command | Exit |
|---|---:|
| `uv run python v28/tests/test_inventory.py` | 0 |
| `uv run python v28/tests/test_contracts.py` | 0 |
| `uv run python v28/tests/test_state_machine.py` | 0 |
| `uv run python v28/tests/test_storage.py` | 0 |
| `uv run python v28/tests/test_vertical_slice.py` | 0 |
| `uv run python v27/tests/test_vertical_slice.py` | 0 |
| `python3 -m unittest discover -s tests` | 0 |

Final M3 evidence: inventory 8602 cases; contracts 582; state machine 483;
storage 175 migration/drift/ACL/rollback cases plus 263 M1 command/storage cases;
vertical 940 M2+M3 cases including CLI/export; pinned V27 N1 baseline 109 cases;
root unittest 8 tests with 1 skipped. All exited 0.

No unresolved M3 implementation blocker remains. Production executed-dispatch
proof remains explicitly unavailable and requires separate authorization/contract.
