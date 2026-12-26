# ROOT-R17I-BUILD-01 — r17i FULL1 release-revision build order

Date: 2026-11-17
Lane: `full1` · Revision: `r17i-full1-release-01` · Opportunity: `C01-FULL1-REPLACEMENT-02`
HEAD `324ca7396b7f72ce5de8555766162bed618a630f` · branch `v25/m1-b1-closeout-2026-11-15`

## Authority

This order replaces `ROOT-FULL1-R17H-DISPATCH-01` for the full1 lane only. The r17h dispatch is
**BLOCKED**, not failed: no PREPARE was invoked and no attempt was consumed. The user authorized
continued progress and instructed that the Oracle's ruling be executed. Oracle chat
`new-chat-A70857` returned **NEW_REVISION_REQUIRED** and **FRESH_REVIEW_REQUIRED** for the full1
reserve basis, with no new capacity measurement required.

Basis bytes: prior dispatch `267dd16f…`, blocked result `10a91b75…`, replan `a3504d0a…`, root
prefix acceptance `6ff76df6…` (12,669 B), prefix audit addendum-02 `f6f176d9…` (56,245 B), r17h
static acceptance `7ce987b4…` (32,138 B), r17h independent review `e63169cb…` (19,618 B).

## Gates

- **G0** this order.
- **G1** a named independent review of the full1 reserve basis, plus a root adoption record,
  **before** any accepted recipe is written. The review must cover: the byte diff between
  `031ed680…` (pinned) and `40f26415…`; that `23eab867…→1a68e6a0…` changed no
  `WRITE-SITE-INVENTORY.json` row or capture pin; the delta-zero equivalence to the 2026-11-15
  root acceptance `d1c7d6e7…` and `C5-CAPACITY-EQUIVALENCE.json` `d973f655…`; and that the
  method remains a forward budget synthesis with `mathematical_bound=false` components.
- **G2** R4 and current-control flags must name existing independent artifacts (r17h review
  `e63169cb…` sections 2 and 4; root static acceptance `7ce987b4…`) and be re-verified in the
  r17i package review.
- **G3** re-hash `6ff76df6…`, `f6f176d9…` and the coordination log from disk.
- **G4** grep the five carrier/PREPARE/consumer files for every old path/hash before rebinding.

## Build boundary

New files only under `prompt-exports/.../revisions/r17i-full1-release-01/`. `PREPARE.py` and
`STATIC-READ-PINS.json` are byte copies; the two active `PENDING` strings in `LITERAL-SPEC.json`
are replaced; self-lane paths are rebound; the validator, launch, manifest, carrier template and
instantiate command are rebuilt; a real predecessor acceptance binds `f6f176d9…` and `6ff76df6…`;
the release bindings and the accepted recipe are written only after G1.

## Not authorized

Any r17h/r11–r17h mutation; any source/qualification/payload/closure change; any PREPARE, run-01,
guardian, PG, provider, carrier, launchd; any FULL2 act; any Git write. `production_authorized`,
`full1_execution_authorized` and `m1_complete` stay false.

## Next gate

G1 independent reserve-basis review, then the root adoption record.
