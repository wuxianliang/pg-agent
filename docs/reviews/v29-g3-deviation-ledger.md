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
cannot be. Closing this deviation would require either moving the owner runtime inside
the core (a design decision for the owner) or adding a third custody hook (rejected by
I-G3-02). Neither is taken here.

## D-G3-02 (severity C, closed): the G3 receipt records the composition, not the commit

The G3 receipt and coverage pair is written to `v29/.scratch/receipts/` at mode 0600 and
is deliberately **untracked**: it records one run of the profile (run id, per-stage case
counts, digests), and committing it would turn a reproducible observation into a stale
artifact. The stable evidence is the gate sequence and the matrix in
`v29-g3-conformance-matrix.md`, both of which are versioned.

Closed by construction: `test_g3_accept.py` asserts the pair is private and outside
version control, and `tools/check_g3_regression.py` re-runs the frozen G1 and G2 evidence
on every stage.
