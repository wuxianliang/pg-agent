# V29 G3 deviation ledger

## D-G3-01 (severity B): S6 does not independently issue or consume dispatch permits

**Corrected after an independent review and an Oracle ruling.** An earlier version of this
entry claimed that a permit "cannot leave `v25-core`" and that an external crate therefore
"cannot implement `LedgerPort`". Both statements were wrong, and both are retracted below.

### The custody invariant, stated accurately

> One permit per successful claim; one commit boundary per permit. Re-presentation may
> return the original boundary, never create a second. `DispatchPermit` is an opaque,
> non-cloneable, non-serializable Rust value. It may be moved, held and borrowed across
> Rust crates in one process. Under the shipped API, only `v25-core` mints it or marks it
> consumed. Neither the permit nor a transportable representation of it enters SQL,
> Python, the C ABI, another process, or restart-persistent state. Recovery rereads
> durable records and receipts, not permits.

### What was retracted, and why

- **"A permit cannot cross the crate boundary."** False. `ports.rs` returns
  `Claimed(DispatchPermit)` **by value**, and `v25-owner/src/owner.rs` stores it in
  `ClaimOutcome::Permit` and later passes `&mut permit` into `commit_boundary`. What is
  `pub(crate)` is the constructor and the consume mutator, not the value.
- **"An external crate cannot implement `LedgerPort::claim`."** False. The vendored owner
  harness already does, **by delegation**
  (`v25-owner/src/bin/v25_owner_conformance.rs:195-205`): its `claim` forwards to an inner
  ledger that lives inside the crate. Implementation is possible; *independent permit
  issuance* is what is missing.
- **The proposed third option was circular.** A `pub fn dispatch_once(ledger: &mut dyn
  LedgerPort, …)` added to the core does not help, because the unchanged trait still asks
  the supplied ledger to return the permit. Any fix must change where permits are
  *produced*, not where the caller lives.

### What is actually unproven

**Independent PostgreSQL-backed issuance and consumption.** The native runtime can drive
the ledger protocol, the idle guard, create-before-claim and reconcile-on-lost-ack
(S6, `test_g3_native_owner.py`), but it can neither mint a permit nor commit a boundary
with one. G3 therefore does **not** establish a full PostgreSQL-backed `LedgerPort` or an
end-to-end permit lifecycle through that backend.

### Are the shipped S2 functions adequate?

**As an observational hook, yes; as an implementation of I-G3-02 as written, no.** The
shipped `with_custody` / `is_consumed` observe a permit the caller already holds; they
neither mint nor consume. The Oracle ruling requires that this narrowing be *recorded*
rather than inferred: the plan's I-G3-02 must be amended to say S2 ships a read-only
observational hook, and S6's scope change must be recorded alongside it. A mint/consume
pair would be a larger change than it looks — it would alter the declared adaptation
delta (`v29/exec/native/adaptations/rewrites.json`), require fresh conformance evidence for
that path, and stop the tree being the upstream pin plus one narrow patch.

### What the gate proves, and what it only checks structurally

`test_g3_native_owner.py` proves by execution that create precedes claim, that a stale
claim conflicts without advancing the generation, that a lost acknowledgement stays
`unknown` and triggers a reconcile reread, and that the idle guard flips with the
transaction. The "permit never crosses" axis is a **structural** grep of the non-comment
lines of `pg_ledger.rs`; it proves the transport does not *name* the permit, not custody.

### Required follow-up (open)

1. Amend plan I-G3-02 to describe the shipped hook as read-only, and record S6's narrowed
   scope in the same place.
2. Either implement the mint/consume pair with its own conformance evidence, or accept the
   narrowing explicitly as the G3 terminal state.
3. Until (1) lands, the G3 conformance matrix carries a qualified verdict.

## D-G3-02 (severity C, closed): the G3 receipt records the composition, not the commit

The G3 receipt and coverage pair is written to `v29/.scratch/receipts/` at mode 0600 and
is deliberately **untracked**: it records one run of the profile (run id, per-stage case
counts, digests), and committing it would turn a reproducible observation into a stale
artifact. The stable evidence is the gate sequence and the matrix in
`v29-g3-conformance-matrix.md`, both of which are versioned.

Closed by construction: `test_g3_accept.py` asserts the pair is private and outside
version control, and `tools/check_g3_regression.py` re-runs the frozen G1 and G2 evidence
on every stage.
