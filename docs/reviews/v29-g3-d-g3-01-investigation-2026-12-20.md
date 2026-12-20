# D-G3-01 investigation: what actually has to be built

Measured 2026-12-20 after an adversarial review rejected the closure attempt
(`5b23a9c`, `c4bae2c`). This note is the input to the deep plan; it records what the
frozen semantics require, what exists, and the exact gap per finding.

## 1. The frozen semantics (authority: the vendored core, not my prose)

`v25-core/src/state.rs:83-97` — the transition table:

```
Planned + ClaimCasSucceeded          -> Claimed
Claimed + BoundaryCommitSucceeded    -> Dispatched      <- the one my path skips
Claimed + PreDispatchFailureNoAction -> Settled(KnownNotSent)
Dispatched + ResponseEvidenceDurable -> Receipted(outcome)
Receipted(o) + SettleOriginalIdentity(o') -> Settled if o == o' else OutcomeMismatch
```

`v25-core/src/fake/ledger.rs:291-334` — `claim`:

1. visibility check → `Unknown` on failure;
2. `auth_is_active(current_auth)` → `Invalid("stale_owner")`;
3. the attempt must not already exist → `Invalid("intent_already_exists")`;
4. write the intent;
5. `authorization_expiry = ledger_time + active_incarnation.max_action_deadline_ms`;
6. `DispatchPermit::new(record.ticket_digest(), auth.current_fence, expiry, permit_id)`.

`v25-core/src/fake/ledger.rs:345-400` — `commit_boundary`:

1. visibility check;
2. locate the attempt **by ticket digest**; if it already has a boundary → `Replay`
   (and mark the permit consumed with that boundary);
3. active fence must equal `permit.captured_fence()` → `Conflict("stale_fence")`;
4. `permit.authorization_expiry_ms() < ledger_time` → `Conflict("authorization_expired")`;
5. the attempt state must be `Claimed` → `Conflict("intent_not_claimed")`;
6. generate a boundary id; `committed_at = ledger_time`;
7. transition `Claimed -> Dispatched`; store the boundary; mark consumed.

`v25-core/src/fake/executor.rs:81-85` — the executor refuses a record whose ticket digest
does not match what the boundary carries.

## 2. What exists on the SQL side

| fact | evidence |
|---|---|
| `execution_records` PK `(execution_id, attempt)`, `ticket_digest` UNIQUE | `v29/exec/schema_v1.sql:86` and the PK line |
| `core_state ∈ PLANNED/CLAIMED/DISPATCHED/RECEIPTED/SETTLED` | `:78` |
| **no unique constraint on `idempotency_key`** — only a plain index `(idempotency_key, attempt)` | `:92` |
| `dispatch_boundaries` FK → `(execution_id, attempt)`, `UNIQUE (execution_id, attempt)`, columns `boundary_id, execution_id, attempt, ticket_digest, fence, committed_at_ms, authorization_expiry_ms` | `:95-112` |
| `owner_incarnations` has `max_action_deadline_ms`, `admit_after_ms`, and a partial unique index `owner_incarnations_one_active` on `(owner_id) WHERE termination_evidence IS NULL` | `:17-32` |
| there is no ledger-time table; the natural source is the database clock | — |

## 3. The gap, finding by finding

| finding | what is wrong today | what has to change |
|---|---|---|
| 1 boundary semantics | `_boundary_core` inserts `attempt = 1`, `committed_at_ms = 0`, `authorization_expiry_ms = 0`, never checks `CLAIMED`, never writes `DISPATCHED` | the boundary operation must: lock the record, verify `core_state = 'CLAIMED'`, verify the ticket digest, set `core_state = 'DISPATCHED'`, store `committed_at_ms` from the DB clock and the permit's expiry, all in one statement |
| 2 ticket digest | fixture stores `sha256(execution_id)`; Rust sends the canonical digest; nothing compares | the record must carry the canonical ticket digest (the seeded fixture must produce it via `ExecutionRecord::ticket_digest`), and the boundary SQL must reject a mismatch |
| 3 fencing / expiry | fence echoed, no `owner_incarnations` read, expiry near-max, stored expiry 0 | claim must require an active incarnation for `(owner_id, fence)` and compute `expiry = ledger_time + max_action_deadline_ms`; boundary must re-check the fence is still active and `expiry >= ledger_time` |
| 4 port identity | one `self.claimed` pair, overwritten, set before issuance, never matched | bind the claim to the permit digest; set the claim record only after `issue_permit` succeeds; refuse a second claim while one is outstanding |
| 5 duplicate issuance | `thread_local!` set, not process-wide | either a process-wide `Mutex<BTreeSet>` (a real guard for the in-process case) or drop the claim and rely on SQL uniqueness; the ledger must say which |
| 6 evidence | 12 of 22 assertions are strings | the behavioural set in §4 |
| 7 transport | ops 22-26 fall through to `-1`; `reread_record` treats any non-empty body as corrupt | implement `revalidate`, `settle`, `reconcile_original`, `reread_record`, `reread_boundary` against real SQL, with typed wire forms |
| 8 attribution | the 22-case gate was credited with vendor reconstruction | correct the ledger; the port-manifest gate owns that claim |

## 4. The behavioural evidence the gate must carry

Each row is one test; the point is that none of them can pass without the semantics.

| # | scenario | expected |
|---|---|---|
| B1 | claim with no active incarnation | `Invalid("stale_owner")`, zero writes |
| B2 | claim for an attempt that already exists | `Invalid("intent_already_exists")`, zero writes |
| B3 | claim succeeds, then a second claim of the same record | refused; no second permit |
| B4 | cross-thread claim of the same record | exactly one permit; the other refused |
| B5 | boundary before any claim | `Conflict("intent_not_claimed")` (or `missing_intent`) |
| B6 | boundary with a stale captured fence | `Conflict("stale_fence")` |
| B7 | boundary after `authorization_expiry_ms` | `Conflict("authorization_expired")` |
| B8 | boundary whose ticket digest differs from the record | refused |
| B9 | boundary committed, then presented again in a **fresh transaction** | `Replay` with the same boundary id; no second row |
| B10 | after a committed boundary, `core_state` is `DISPATCHED`, not `CLAIMED` | observable |
| B11 | claim ACK loss (commit succeeded, caller sees unknown) | `Unknown`, then a reread shows the claim; no second claim |
| B12 | boundary ACK loss | `Unknown`, then a reread shows the boundary; replay returns it |
| B13 | two concurrent boundaries for one permit | exactly one row, the loser conflicts |
| B14 | `revalidate` on a stale owner | `Invalid("stale_owner")` |
| B15 | `settle` with an outcome that differs from the receipted outcome | `Conflict` / `OutcomeMismatch` |
| B16 | `reread_record` for a missing record | `Ok(None)`, not `CorruptState` |

## 5. What is already right and must not be thrown away

- the four-function authority surface (`issue_permit`, `consume_permit`, `with_custody`,
  `is_consumed`) declared in `guarded_port_manifest.json`;
- `PgOwnerLedger` implementing `LedgerPort` itself, with no delegation;
- the composer staying the only producer of the vendored tree.

## 6. Open design questions the plan must settle

1. **Process-wide or SQL-level duplicate-issuance guard?** The in-process set cannot see
   another process; SQL can. Decide which is normative and say what each protects.
2. **Where does the boundary get its `committed_at_ms`?** The database clock is the only
   source both sides agree on; the Rust side currently sends nothing usable.
3. **Does the callback transport carry the fence and expiry, or does SQL decide them?**
   Today Rust sends the fence and SQL trusts it. The reference decides from the active
   incarnation; the boundary operation should too.
4. **Is `revalidate/settle/reconcile` in scope for this closure, or a follow-on?** They are
   trait methods; the review counts them as missing. Either implement them or narrow the
   claim to "claim and boundary only" and say so in the ledger.
