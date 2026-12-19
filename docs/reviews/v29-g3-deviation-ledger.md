# V29 G3 deviation ledger

## D-G3-01 (severity B, **REOPENED** 2026-12-20): the native runtime still does not implement the permit semantics

**An earlier version of this entry declared this deviation closed. That was wrong and is
retracted.** An adversarial review of commits `5b23a9c` and `c4bae2c` returned **reject**
and found that the claim/boundary path does not implement the frozen permit, transaction,
fencing, replay or identity semantics. Only three narrow claims survive.

### What is genuinely true

- `v29/exec/native/core_custody.rs` declares four public functions: two observers
  (`with_custody`, `is_consumed`) and two that carry authority (`issue_permit`,
  `consume_permit`).
- `v29/exec/native/src/pg_owner_ledger.rs` implements `LedgerPort` itself, with no
  `Deref`, no `self.inner` and no delegation.
- The vendored tree is reproducible: `tools/compose_v25_exec.py --check` passes, the
  generated set matches the manifest, and `guarded_port_manifest.json` declares
  `public_functions: 4`, `read_only_functions: 2`, `authority_functions: 2`.

### What the review found to be wrong

| # | finding | why the closure does not hold |
|---|---|---|
| 1 | the boundary is semantically invalid | `_boundary_core` inserts with `attempt = 1`, `committed_at_ms = 0` and `authorization_expiry_ms = 0`; it never checks the record is `CLAIMED`, never transitions `CLAIMED → DISPATCHED` (`v25-core/src/state.rs:86-87`), and the gate asserts the post-boundary state is still `CLAIMED`, contradicting the state machine |
| 2 | the ticket digest is never compared | the fixture stores `sha256(execution_id)` as the database ticket digest while Rust sends `ExecutionRecord::ticket_digest()`; nothing checks equality, and the reference executor rejects exactly this mismatch (`v25-core/src/fake/executor.rs:81-85`) |
| 3 | fencing and expiry are effectively absent | `_claim_core` echoes the caller's fence without consulting `owner_incarnations`; the permit expiry is a near-maximum constant; the stored boundary expiry is `0`; no stale-owner or expiry negative exists |
| 4 | the port can confuse permits with executions | `self.claimed` is a single pair overwritten on each claim, is set **before** issuance succeeds, and is never matched against `permit.execution_record_digest()` at boundary time |
| 5 | the duplicate-issuance guard is thread-local, not process-wide | the entry claimed "already issued in this process"; the guard is a `thread_local!` set, so another thread can mint the same id |
| 6 | 12 of the 22 gate assertions are structural | manifest values, `pub fn` substrings and no-delegation greps; missing behavioural checks include cross-thread duplication, rollback/commit failure, separate claim and boundary transactions, replay after a committed boundary in a fresh transaction, ACK loss on both paths, concurrent boundary insertion, multiple attempts sharing a key, stale fence, expired authorization, canonical ticket digest and the `DISPATCHED` transition |
| 7 | three trait methods have no transport | the entry said `revalidate`, `settle` and `reconcile_original` were implemented; the Python transport falls through to `-1` for ops 22-26 (`native.py:217-222`), and `reread_record` treats any non-empty response as `CorruptState` |
| 8 | the composer evidence was mis-attributed | the entry credited the 22-case permit gate with vendor reconstruction; that gate never invokes `tools/compose_v25_exec.py` — the port-manifest gate does |

### Status

**Open.** The four-function authority surface and the non-delegating port are real and
worth keeping, but they are scaffolding: until findings 1-4 and 7 are fixed and the
behavioural checks in finding 6 exist, this deviation stays open and G3 must not claim a
permit lifecycle.

### Process note

This is the third time in this project that an independently reviewed claim was found
wrong where a self-review had passed it. The closure was recorded before the review
landed; the review should have gated the writeback, not followed it.

## D-G3-02 (severity C, closed): the G3 receipt records the composition, not the commit

The G3 receipt and coverage pair is written to `v29/.scratch/receipts/` at mode 0600 and
is deliberately **untracked**: it records one run of the profile (run id, per-stage case
counts, digests), and committing it would turn a reproducible observation into a stale
artifact. The stable evidence is the gate sequence and the matrix in
`v29-g3-conformance-matrix.md`, both of which are versioned.

Closed by construction: `test_g3_accept.py` asserts the pair is private and outside
version control, and `tools/check_g3_regression.py` re-runs the frozen G1 and G2 evidence
on every stage.
