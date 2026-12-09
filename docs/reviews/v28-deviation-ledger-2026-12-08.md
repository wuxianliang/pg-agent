# V28 Deviation Ledger

Status: **M1 complete (2026-12-09); validation passed; ready for milestone commit.**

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
| `python3 -m unittest discover -s tests` | 0 |

Final evidence: inventory 4670 cases; contracts 582; state machine 483; storage
175 migration/drift/ACL/rollback cases plus 263 M1 command/storage cases; root
unittest 8 tests with 1 skipped. All exited 0.

No unresolved blocker remains for M1. M2/M3 proof and positive lifecycle work
remains explicitly deferred.
