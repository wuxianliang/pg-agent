# V29 G3 deviation ledger

## D-G3-01 (severity B, **closed** 2026-12-20): the native runtime issues and consumes its own permits

**History.** S2 originally shipped two read-only observers (`with_custody`, `is_consumed`)
while plan item I-G3-02 implied a mint/consume pair, so the native runtime could observe a
permit but never issue one. An earlier version of this entry also claimed that a permit
"cannot leave `v25-core`" and that an external crate "cannot implement `LedgerPort`" —
both retracted: the permit value crosses crate boundaries by value, and the vendored owner
harness already implemented `claim` by delegation. What was missing was *independent
issuance*, not trait implementability.

**Closure.** The declared custody patch now carries four functions — two observers and
two authorities:

| function | authority | purpose |
|---|---|---|
| `with_custody` | read-only | lends an existing permit for the length of a closure |
| `is_consumed` | read-only | reports whether a permit has been consumed |
| `issue_permit` | **mint** | mints a permit from a claimed record; refuses a second permit for an id already issued in this process |
| `consume_permit` | **consume** | consumes once, and returns the *original* boundary on a repeat rather than creating a second |

`v29/exec/native/src/pg_owner_ledger.rs` implements `LedgerPort` **itself** — no
`Deref`, no `self.inner`, no delegation — minting through `issue_permit` and consuming
through `consume_permit`. `DispatchPermit::new` and `mark_consumed` remain `pub(crate)`:
the authority is a declared, feature-gated surface, not a widened constructor.

**Evidence** (`v29/tests/test_g3_permit_authority.py`, 22 cases):
vendor reconstruction through the composer; four-function authority surface declared in
the manifest; the external port names no inner ledger; a clean round trip issues one
permit and commits exactly one boundary; a second presentation replays the original
boundary (code 4) instead of minting a second; a competing claim on the same idempotency
key is refused; re-presenting an already-claimed record does not mint a second permit.

**What remains true, and is still a non-claim.** The custody invariant is unchanged: one
permit per successful claim, one boundary per permit, non-cloneable, non-serializable,
never in SQL, never in Python, never across a process or restart. G3 still does not claim
a *general-purpose* `LedgerPort` covering every trait method against a live PostgreSQL
instance — `revalidate`, `settle` and `reconcile_original` are implemented against the
declared callback protocol and the SQL that backs them exists in the frozen baseline, but
only the claim/boundary path carries end-to-end permit evidence today.

**Vendored-tree cost, as predicted.** The patch grew from two functions to four and the
probe crate gained exactly one dependency (`v25-core` by path, whose lockfile is the
sha2 chain). `test_g3_toolchain.py` pins the allowed dependency set so nothing else can
appear silently.

## D-G3-02 (severity C, closed): the G3 receipt records the composition, not the commit

The G3 receipt and coverage pair is written to `v29/.scratch/receipts/` at mode 0600 and
is deliberately **untracked**: it records one run of the profile (run id, per-stage case
counts, digests), and committing it would turn a reproducible observation into a stale
artifact. The stable evidence is the gate sequence and the matrix in
`v29-g3-conformance-matrix.md`, both of which are versioned.

Closed by construction: `test_g3_accept.py` asserts the pair is private and outside
version control, and `tools/check_g3_regression.py` re-runs the frozen G1 and G2 evidence
on every stage.
