# V28 Native EOS

V28 is the PostgreSQL-native development control plane for Epic, Spec, Card,
Development Claim, PathClaim, Decision, GateDefinition, Evidence, DispatchIntent,
quota, and execution receipts. PostgreSQL is the control-state authority; V24
remains execution authority and V27 N1 remains the session-control seam.

## Milestone status

**M1 complete: schema, contracts, setup commands, claims, receipts, and pure
eligibility. M2 implementation complete: durable dispatch, quota reservation,
and V27 N1; review corrections applied, pending re-review.**
M3 evidence/gates/proof/settlement/export production modules remain intentionally
absent.

M1 implements:

- trusted authenticated context → stable application UUID/role/agent registry;
- public closed-DTO validation and canonical write bytes;
- receipt advisory lock, post-lock replay/conflict, domain savepoint, and
  unique-conflict winner reread with losing mutation/event rollback;
- Epic open/pause/resume/close, Spec create/approve, bounded artifact setup,
  Decision append, Card create/ready, and immutable GateDefinition versions;
- atomic Claim acquire/renew, segment-boundary cross-Epic PathClaim fencing,
  block/defer/resume, and fail-closed M3 lifecycle phase boundaries;
- `card_submit`, `card_reject`, and `card_reclaim_begin` return
  `milestone_unavailable` in M1 without changing Card, Claim, or paths;
- fail-closed release/accept/reclaim-finish/drop/move behavior when M2/M3 proof
  or domain authority is unavailable;
- append-only events and command receipts in the same transaction as domain
  writes; database-clock leases;
- pure, no-write dispatch eligibility, with paused fast path and missing quota
  evaluated last after access/Card/Claim/Spec/Gate/path/workspace checks;
- production composition with injected narrow connection/repository factory and
  principal registry, without HostDB, psycopg, V24 private state, V27 private
  runtime state, test support, network, or provider imports.

Production M1 has no execution-domain proof producer. Consequently `card_release`,
`card_accept`, and `card_reclaim_finish` return `quiescence_required`; a releasing
`card_block` does the same. Drop/move with a retained Claim fail closed, while
positive no-claim drop/move remains `milestone_unavailable` until M3. Public
Evidence/Gate evaluation and all dispatch verbs remain unavailable in M1.
The M2 additions below preserve that M1 baseline while adding the authorized
dispatch seam.

## M2 dispatch, quota, and N1

- Epic-locked fixed-unit quota policy/versioning and check-and-reserve; one `hold`
  effect per reservation and one definitive no-send `release` effect;
- durable `created → submitting → submitted → observed` intents plus explicit
  `unknown`, `cancelled`, and immutable `closed`, deterministic `v28:<dispatch_id>`
  session identity, fixed `v28:cancel:<dispatch_id>` key, and PG request blob;
- one-per-kind start/cancel history, partial unique unresolved-attempt index,
  owner-fence permits, same-process invocation capabilities, and trusted internal
  result receipts bound to attempt/session/fence/incarnation;
- public V27 `start/poll/wait/cancel/recover_session` adapter with pure observation,
  one cursor reset, explicit read-only reattach, and `drive=True` bounded by the
  injected `RuntimeWorker.max_steps == 16` (never a `recover_session` argument);
- definitive local/start no-send cancellation records a null run/binding receipt
  and releases quota once in the same transaction; ambiguous delivery/execution
  and stale cancel without an original terminal fact retain held quota/debt;
- PG-only scan/resume and cold journal reopen by the execution fixture only;
- monotonic cursor/projection recording (`after_revision`, `after_event_seq`,
  registration/epoch generations, incarnation, driving generation) and immutable
  terminal receipt facts; terminal/blocked-unknown cancel admission is rejected;
- unresolved reconciliation requires an existing operator EvidenceRef and a
  closed/stopped prior runtime owner; resume alone cannot resolve an attempt.

M2 does **not** implement usage settlement, execution-domain quiescence proof,
Evidence/Gate evaluation, acceptance, or export. `dispatch_settle` remains
`milestone_unavailable`; production release/accept paths remain
`quiescence_required` with paths held. Terminal observation, cancel acknowledgment,
elapsed time, and `recover_session` output never substitute for M3 proof.

## Authoritative gates

Run from the repository root:

```text
uv run python v28/tests/test_inventory.py
uv run python v28/tests/test_contracts.py
uv run python v28/tests/test_state_machine.py
uv run python v28/tests/test_storage.py
uv run python v28/tests/test_vertical_slice.py
```

`test_storage.py` executes every migration/drift/ACL/rollback case from
`test_migrations.py`, then runs setup/provenance, approval evidence policy,
claim/renewal, stale epoch, cross-Epic path fencing, competing claims with one
successful event/receipt set, same-key waiter replay, forced unique-receipt
conflict recovery, pre-commit crash, post-commit ACK-loss unknown→same-key
replay, concurrent principal event sequencing, paused/missing-quota eligibility,
verifier-outside-transaction, seeded nonterminal-debt release rejection, and
negative/fail-closed vectors. All database work uses `scratch_pg`; TCP/provider
tripwires are active.

`test_vertical_slice.py` runs the M2 table in plan §7.2 on `scratch_pg` with the
real V27 N1 constructor chain and fake executor: concurrent create, create/submit
and start/drive crash windows, trusted internal provenance, definitive no-send,
drive single-flight and fresh generations, pure poll/wait/cursor reset, explicit
reattach/reconcile, waiting/configuration, null fence/fixed cancel key, all three
stale-cancel branches, paused/unknown, PG-only cold recovery, and N1 wiring. It
uses no real network/provider and asserts unavailable production proof keeps paths
held. Current evidence: 485 cases, exit 0.

## Production composition

```python
from v28.composition import compose_production

composition = compose_production(
    connection_factory,       # trusted non-autocommit narrow DB protocol
    principal_registry,       # trusted subject -> UUID/role/agent registry
    expected_major=17,        # exact supported PostgreSQL major
    login_allowlist={service_login: ("v28_service",)},
    service_login=service_login,
    repository_factory=Repository,
    # M2 administrators may additionally inject:
    # session_api=constructed_session_control_api,
    # endpoint_configs={endpoint: EndpointConfig(...)},
    # principal_map={application_principal: v24_execution_principal},
    # runtime_owner_registry=shared_owner_registry,  # required across cold owners
    # owner_stop_attestation=trusted_host_stop_check,  # fresh-process cold recovery
)
result = composition.executor.execute(verb, closed_request_mapping, context)
# Dispatch writes use composition.dispatch_service.execute(...) so the first
# committed permit can invoke V27 and record its separate internal result.
```

The administrator supplies persistence and authentication. Startup calls
`migrations.verify_baseline` with the injected major/login allowlist and exposes
no executor on mismatch. V28 does not open a driver connection, construct HostDB,
select a V24 session principal, or create a worker. M2 accepts an already-constructed
public `SessionControlAPI`, trusted endpoint/scope/catalog configuration, and an
explicit application→V24 execution-principal map. Composition and every drive
admission require `type(api.worker.max_steps) is int and api.worker.max_steps == 16`.
Cold owners share the injected runtime-owner registry; `composition.close()` closes
the public V27 worker and records the stop. Reattach fails closed while any prior
same-scope owner remains active. A fresh process with no transient owner record
also requires a trusted host stop attestation.

## Evidence and deviations

See the [conformance matrix](../docs/reviews/v28-conformance-matrix-2026-12-08.md)
and [deviation ledger](../docs/reviews/v28-deviation-ledger-2026-12-08.md). The
`contracts.py` `WireEnvelope` correction is within the M1 allowlist and is
recorded as D-001. The root planning-contract phase guard and review byte-hash
addendum are documented as D-006.
