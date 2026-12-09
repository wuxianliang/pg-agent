# V28 Native EOS

V28 is the PostgreSQL-native development control plane for Epic, Spec, Card,
Development Claim, PathClaim, Decision, GateDefinition, Evidence, DispatchIntent,
quota, and execution receipts. PostgreSQL is the control-state authority; V24
remains execution authority and V27 N1 remains the session-control seam.

## Authority chain

- [Approved design](../docs/designs/v28-native-eos-2026-12-08.md)
- [Implementation spec](../docs/specs/v28-native-eos-implementation-spec.md)
- [Deep Plan spec](../docs/specs/v28-deep-plan-spec.md)
- [Accepted Deep Plan](../docs/plans/v28-native-eos-deep-plan-2026-12-08.md)
- [Deep Plan review](../docs/reviews/v28-deep-plan-review-2026-12-08.md)
- [M1 review](../docs/reviews/v28-m1-review-2026-12-09.md)
- [M2 review](../docs/reviews/v28-m2-review-2026-12-09.md)
- [M3 review](../docs/reviews/v28-m3-review-2026-12-09.md)
- [Final acceptance record](../docs/reviews/v28-final-acceptance-2026-12-09.md)

## Milestone status

**M1/M2/M3 implementation complete on the scratch conformance slice (2026-12-09).**
M3 adds shared quiescence evidence, Gates and waivers, usage settlement, positive
Card lifecycle transitions, CLI admission, and one-way `_eos/` export. Production
still has no executed-dispatch proof producer; only `v28/tests/harness.py` can
issue the attested `m3_fixture` proof used by the scratch slice.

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

The M1 baseline had no execution-domain proof producer. M2 and M3 preserve that
production boundary: absent proof and any `m3_fixture`-source row return
`quiescence_required` with Claim, paths, and revision held. The M2 additions below
add the authorized dispatch seam; M3 adds the scratch-only proof and positive
lifecycle paths.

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

M2 itself did not implement settlement, proof, Gates, acceptance, or export. M3
adds those paths without treating terminal observation, cancel acknowledgment,
elapsed time, or `recover_session` output as production proof.

## M3 evidence, Gates, settlement, lifecycle, CLI, and export

- closed `TrustedDebtRecord`/`QuiescencePayload` DTOs, canonical preimage hashes,
  append-only proof rows, issuer authority, observation/fence freshness, and the
  shared release/accept/reclaim/drop/move evaluator;
- scratch-only `m3_fixture` issuance from the original fake N1 terminal receipt,
  actual session/run/binding poll, and confirmed fake cleanup; production has no
  fixture producer or environment switch and rejects the same source row;
- positive submit/reject, two-phase reclaim with old-owner dispatch fence increment
  and atomic owner/epoch/path rebind, drop/move with Decision and target-Spec checks,
  and acceptance/rejection CAS race/replay/rollback vectors;
- GateInput digest freshness across Spec, Card revision, workspace, commands,
  ordered Evidence, definition/version/predicate digest, latest-result selection,
  exact same-Epic waiver authorization, `pending` versus `failed` semantics, and
  ContextVar workspace preflight before DB transactions;
- idempotent spent/released settlement, contradictory/unknown rejection, no-send
  close without a second release, stale-cancel terminal spend, and Gate failure
  after spend;
- typed CLI role/ownership/visibility admission with internal verbs absent;
- deterministic one-way `_eos/` rendering, Epic/event watermark, UUIDv5 export ID,
  atomic replacement with cross-process `fcntl.flock`, crash/rebuild, target
  rejection, and temporary-repo isolation.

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

`test_vertical_slice.py` runs the M2 and M3 tables in plan §§7.2–7.3 on
`scratch_pg` with the real V27 N1 constructor chain and fake executor. It invokes
`test_cli.py` and `test_git_export.py` from the vertical entry point and uses no
real network/provider. Current evidence: 940 cases, exit 0.

## Production composition

```python
from v28.composition import compose_production

composition = compose_production(
    connection_factory,       # trusted non-autocommit narrow DB protocol
    principal_registry,       # trusted subject -> UUID/role/agent registry
    expected_major=18,        # exact supported PostgreSQL major
    login_allowlist={service_login: ("v28_service",)},
    service_login=service_login,
    repository_factory=Repository,
    # M2 administrators may additionally inject:
    # session_api=constructed_session_control_api,
    # endpoint_configs={endpoint: EndpointConfig(...)},
    # principal_map={application_principal: v24_execution_principal},
    # runtime_owner_registry=shared_owner_registry,  # required across cold owners
    # owner_stop_attestation=trusted_host_stop_check,  # fresh-process cold recovery
    # export_targets={repo_id: authorized_worktree_root},  # M3 one-way export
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
