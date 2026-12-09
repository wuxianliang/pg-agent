# V28 Deviation Ledger

Status: **M1/M2 implementation complete; M2 review corrections applied (2026-12-09),
pending re-review; no commit/push performed.**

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

## Scope and environment notes

- Modified implementation in this final correction: `v28/control/eligibility.py`,
  additive `v28/storage/repository.py`, `v28/tests/test_storage.py`, and closeout
  docs. Earlier M1 review work also modified `v28/control/commands.py`,
  `ownership.py`, `v28/composition.py`, and the D-001 `contracts.py` invariant.
- The reviewed M1 baseline additionally contains authorized review changes to
  `contracts.py`, `state_machine.py`, `harness.py`, `test_inventory.py`, and
  `test_migrations.py`; those files were not modified in this final correction.
- Added tests/docs: `v28/tests/test_storage.py`, `v28/README.md`, this ledger, and
  the conformance matrix.
- Phase-transition closeout outside the M1 implementation list: the root
  `tests/test_v28_deep_plan_contract.py` authorization guard and the accepted
  review's normalized-hash/implementation-authorization addendum (D-006).
- No changes to V24/V27, `schema.sql`, runtime `migrations.py`, `uv.lock`, or
  `.loopx`.
- No real network/provider, dependency installation, or generated `_eos/`
  output. Commit and push are performed only after this validated closeout.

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

Final M2 evidence: inventory 6582 cases; contracts 582; state machine 483; storage
175 migration/drift/ACL/rollback cases plus 263 M1 command/storage cases; vertical
485 M2 cases; pinned V27 N1 baseline 109 cases; root unittest 8 tests with 1
skipped. All exited 0.

No unresolved blocker remains for M2. M3 proof, full settlement, and positive
lifecycle work remains explicitly deferred.
