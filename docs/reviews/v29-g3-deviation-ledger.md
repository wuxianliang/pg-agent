# V29 G3 deviation ledger

## D-G3-01 (severity B): the permit cannot cross the crate boundary — S6 scoped around it

**Measured.** `DispatchPermit::new` is `pub(crate)` in the vendored core
(`v29/exec/native/v25-core/src/types.rs`), and the type is deliberately neither `Clone`
nor serializable. An external native owner runtime therefore **cannot** mint, receive or
store a permit, and `v25_core::ports::LedgerPort::claim` cannot be implemented outside
the crate: its success variant is `Claimed(DispatchPermit)`.

**Why this is not a defect.** It is the invariant the port depends on. The G3 plan
pre-declared it as a hard stop (I-G3-02): "any need for serialization, SQL storage, a
third hook, or a public Python permit is a hard stop."

**What S6 delivers instead.** The permit-bearing flows remain inside the crate, where
permits can exist (the `v29_custody` hook from S2 plus the core's own tests). The native
owner runtime owns everything that does *not* need a permit:

- `pg_ledger.rs` — the ledger transport; every operation is a callback into Python, so
  the dylib links no database driver and the single-loader rule holds;
- `idle_guard.rs` — external work is admitted only when the transport can prove no
  transaction is open;
- `owner_runtime.rs` (in `pg_ledger.rs`) — create-before-claim, reread-not-guess on a
  lost acknowledgement, and an explicit assignment of `unknown`.

`test_g3_native_owner.py` (28 cases) proves create-precedes-claim, that a stale claim
conflicts without advancing the generation, that a lost acknowledgement stays `unknown`
and triggers a reconcile reread, that the idle guard flips with the transaction, and
that no native module links a driver or opens a socket.

**Residual.** The full `LedgerPort` trait is not implemented by the probe crate, and
cannot be: `DispatchPermit::new` and `mark_consumed` are `pub(crate)`, every other method
is a read-only accessor, and the type derives neither `Clone` nor serde. The probe crate
can *read* a permit it is handed, but it can neither mint one nor consume one, so
`claim`'s `Claimed(DispatchPermit)` variant is out of reach.

A third option exists and is recorded here rather than taken. The two options the
original record named are coarser than they need to be: what is actually required is one
**driver function** inside the core — for example a feature-gated
`pub fn dispatch_once(ledger: &mut dyn LedgerPort, request: &Request) -> DispatchOutcome`
— which holds the permit internally for the length of the call and never exposes it. The
external runtime would then supply the PostgreSQL ledger through the existing callback
bridge, and custody would be unchanged: still one permit, still one boundary, still
neither cloneable nor serializable.

It is not taken because of two measured costs, not because it is unsafe:

1. I-G3-02's literal wording forbids "a third hook" as a hard stop. A driver function is
   a different category from the two custody functions, but taking it would still be a
   third public surface on the vendored crate, so it needs an explicit ruling rather than
   an implementer's judgement.
2. It moves essentially all of S6 inside the crate, which means the vendored tree stops
   being "the reference source plus one declared patch" and becomes a fork carrying new
   orchestration logic. That is a larger deviation than the one it closes.

So the record's conclusion stands, but its *reason* is now stated precisely: the choice
is to keep the vendored crate byte-faithful, and the price is that the permit-bearing
flows are proved inside the crate rather than by the external runtime.

**What the gate proves, and what it only checks structurally.**
`test_g3_native_owner.py` proves by execution that create precedes claim, that a stale
claim conflicts without advancing the generation, that a lost acknowledgement stays
`unknown` and triggers a reconcile reread, and that the idle guard flips with the
transaction. The "permit never crosses the boundary" axis is a **structural** check — it
greps the non-comment lines of `pg_ledger.rs` for `DispatchPermit`, `with_custody` and
`core_custody`. That proves the transport does not *name* the permit; it does not prove
custody, and the gate's label should not be read as a runtime proof of it.

## D-G3-02 (severity C, closed): the G3 receipt records the composition, not the commit

The G3 receipt and coverage pair is written to `v29/.scratch/receipts/` at mode 0600 and
is deliberately **untracked**: it records one run of the profile (run id, per-stage case
counts, digests), and committing it would turn a reproducible observation into a stale
artifact. The stable evidence is the gate sequence and the matrix in
`v29-g3-conformance-matrix.md`, both of which are versioned.

Closed by construction: `test_g3_accept.py` asserts the pair is private and outside
version control, and `tools/check_g3_regression.py` re-runs the frozen G1 and G2 evidence
on every stage.
