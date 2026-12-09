# V28 Native EOS

V28 is the PostgreSQL-native development control plane for Epic, Spec, Card,
Development Claim, PathClaim, Decision, GateDefinition, Evidence, DispatchIntent,
quota, and execution receipts. PostgreSQL is the control-state authority; V24
remains execution authority and V27 N1 remains the session-control seam.

## Milestone status

**M1 complete: schema, contracts, setup commands, claims, receipts, and pure
eligibility.** M2 dispatch/quota/N1 and M3 evidence/gates/proof/settlement/export
production modules are intentionally absent.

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

## Authoritative gates

Run from the repository root:

```text
uv run python v28/tests/test_inventory.py
uv run python v28/tests/test_contracts.py
uv run python v28/tests/test_state_machine.py
uv run python v28/tests/test_storage.py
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
)
result = composition.executor.execute(verb, closed_request_mapping, context)
```

The administrator supplies persistence and authentication. Startup calls
`migrations.verify_baseline` with the injected major/login allowlist and exposes
no executor on mismatch. V28 does not open a driver connection, construct HostDB,
select a V24 session principal, or create a worker. An optional already-constructed
public `SessionControlAPI` is not used until the separately authorized M2 adapter
exists.

## Evidence and deviations

See the [conformance matrix](../docs/reviews/v28-conformance-matrix-2026-12-08.md)
and [deviation ledger](../docs/reviews/v28-deviation-ledger-2026-12-08.md). The
`contracts.py` `WireEnvelope` correction is within the M1 allowlist and is
recorded as D-001. The root planning-contract phase guard and review byte-hash
addendum are documented as D-006.
