# V29 G3 deviation ledger

## D-G3-01 (split 2026-12-20): the native permit path, its claim and its limits

Four closure attempts, three rejections. The root cause
(`docs/reviews/v29-g3-d-g3-01-root-cause-2026-12-20.md`) is that the author's closure
argument repeatedly got ahead of independent verification; the deviation is therefore
**split** rather than closed again, and the acceptance standard was authored by someone
who did not implement the candidate
(`docs/designs/v29-g3-d-g3-01-split-acceptance-matrix-2026-12-20.md`).

### The claim (option A, trusted-path custody)

> Under the supported ABI and the trusted-component contract — the named path
> `v29_owner_execute` → Rust `PgOwnerLedger` → Python `PermitAuthorityTransport` →
> `v29/exec/ledger.py` on the controlled connection with the scoped writer — the export
> cannot turn a validated failure, uncertainty or non-authorizing result into fresh
> success. The export code and the response agree on the validated outcome, and success
> facts are validated for that operation and invocation.
>
> Permit custody means: the `DispatchPermit` is **opaque, non-copyable and
> non-serializable on that named trusted path**, and **PostgreSQL decides durable
> authorization and uniqueness**. A committed claim precedes issuance; the first write
> binds the original attempt, ticket and incarnation plus the SQL-derived expiry; an exact
> replay observes an existing boundary and grants no new dispatch.

### The assumptions the claim rests on

1. The callback, the scoped writer and the owner path are **trusted components**.
2. Callers pass valid, live, properly sized, thread-confined objects.
3. The connection is transactional (the transport rejects autocommit).
4. Migration versions 1–8 are the applied chain, with 6 as the reserved wasm hole.

### The nine non-claims (from the acceptance matrix §4)

1. **No same-process attack resistance.** Not a sandbox, authority boundary or isolation
   guarantee against arbitrary code controlling the process, its memory, callbacks,
   writer or runtime. That needs a separate isolation boundary.
2. **No hostile native caller or unsafe-ABI guarantee.** Rust privacy and thread-local
   guards do not establish process-wide authority.
3. **No exactly-once external IO, and no exactly-once permit use.** At most one durable
   boundary for the tested attempt and exact read-only replay are distinct from exactly
   one delivery or effect. `Unknown` is not proof of rollback, of no effect, or of safe
   automatic retry; neither `Replay` nor `Missing` grants fresh dispatch authority.
4. **No live-provider or broader production-deployment proof.** The action witness is the
   offline deterministic fixture through the named FFI and controlled transport.
5. **No global mint/identity guarantee across threads, restarts or hosts.** Local
   issuance/consumption checks and the cross-thread SQL competition do not demonstrate
   cross-process or cross-host races, global permit-ID uniqueness or restart-safe minting.
6. **No privileged SQL-writer resistance.** The role/grant and SQL predicates describe the
   scoped path, not protection against a privileged writer, a bypassed callback, direct
   tampering or untested role combinations.
7. **No independent lease provenance or universal clock guarantee.** The private entry's
   supplied lease is not a separately authenticated lease-admission result, and the
   bounded fixture check does not establish conservative action-edge clock arithmetic.
   See the R2/F7 disposition below.
8. **No exhaustive fault or mutation coverage.** The audit kills **43 of 43 registered**
   mutants and explicitly lists **10 unwitnessed behaviours**; that is a census of
   registered mutants, not coverage of every fault. Repeated final-tree runs demonstrate
   repeatability, not independent evidence.
9. **No inference of frozen-semantics changes, G3 closure or G4+ readiness.** The scope
   decision relaxes none of the V25 semantics and settles no unrelated conformance
   finding.

### R2/F7 disposition: parked and open

The action-edge lease/clock claim is **not made**. `ledger.py`'s millisecond floor is
still used where a conservative upper bound would be required, and no conservative
action-edge clock arithmetic is asserted anywhere in this documentation. A future change
that wants that claim must establish a genuine bound, including fractional rounding,
sample latency, clock-domain and rate assumptions, and the equality and
first-rejected-millisecond edges — or continue to park it.

### Review outcome (2026-12-20, fourth review)

| half | verdict | what the review found |
|---|---|---|
| D-G3-01a engineering | **reject** | the acceptance unit is the entire exported ABI, not the named session path. Two legacy exports still turn unvalidated bytes into success: `LedgerTransport::call` treats any non-negative callback return as success, so a fabricated `not-a-state-or-generation` body reaches the exported dispatch as code `0`; and the clock path clamps a 33-byte reply into a 32-byte buffer instead of rejecting it. Also `v29_owner_execute` accepts a fabricated create acknowledgement for the wrong obligation, the A6 negative lanes are absent from the export harness, and the non-owned round-trip ABI evidence is missing |
| D-G3-01b wording | **accept-with-fixes** | the claim, the assumptions and all nine §4 non-claims are present and accurate in this section; no active sentence extends custody beyond option A. The fixes were the two stale custody sentences in the conformance matrices, now corrected |

A **fourth rejection** was warranted for the engineering half. The fix direction is named
by the review: validate the complete response per legacy operation (exact
operation/schema, closed state enum, decimal generation, request association) and only
then map the validated outcome to the ABI return code — the same rule the session path now
follows.

**D-G3-01a remains open.** **D-G3-01b** is accepted once a reviewer confirms the matrix
fixes.

## D-G3-01 scope decision (owner, 2026-12-20): trusted-path custody

Following the root-cause investigation (`docs/reviews/v29-g3-d-g3-01-root-cause-2026-12-20.md`)
and the Oracle ruling that the deviation must be split rather than the frozen semantics,
the owner selected **option A**:

> Custody is claimed as **opaque, non-copyable permit custody on the named trusted owner
> path**, with PostgreSQL deciding durable authorization and uniqueness. The project
> does **not** claim custody as an authority boundary against arbitrary in-process code;
> resisting arbitrary native code that controls the same process requires a separate
> isolation boundary and is out of scope for G3.

Two consequences, both recorded here rather than in a fourth closure attempt:

1. **D-G3-01a** — the export contract must be failure-monotone: a validated Rust
   rejection may never surface as an exported `Committed`, and only validated facts may
   appear in success responses (`v29/exec/native/src/lib.rs:354-364` is the site where the
   failure currently stops propagating). This is closable by engineering.
2. **D-G3-01b** — the claim wording must match the scope above, including what is
   explicitly not claimed. This is a documentation decision, already made.

**The acceptance matrix for both halves will be authored by someone who did not implement
the candidate**, per the Oracle's requirement. Until that matrix exists, work on D-G3-01
counts as engineering progress, not as a closure attempt.

## D-G3-02 (severity C, closed): the G3 receipt records the composition, not the commit

The G3 receipt and coverage pair is written to `v29/.scratch/receipts/` at mode 0600 and
is deliberately **untracked**: it records one run of the profile (run id, per-stage case
counts, digests), and committing it would turn a reproducible observation into a stale
artifact. The stable evidence is the gate sequence and the matrix in
`v29-g3-conformance-matrix.md`, both of which are versioned.

Closed by construction: `test_g3_accept.py` asserts the pair is private and outside
version control, and `tools/check_g3_regression.py` re-runs the frozen G1 and G2 evidence
on every stage.
