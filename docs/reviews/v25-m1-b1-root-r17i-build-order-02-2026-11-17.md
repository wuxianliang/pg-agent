# ROOT-R17I-BUILD-02 — replacement execution closure

Date: 2026-11-17 · Lane: `full1` · Revision: `r17i-full1-release-01`
Supersedes the byte-identical-PREPARE clause of `ROOT-R17I-BUILD-01`.

## Why

F5 (`4b8f64cc…`) proves the r17h full1 `PREPARE.py` cannot pass with a byte-identical copy:

1. `PRODUCTION-CONSUMER.load_acceptance` reads `pin['markdown']`; PREPARE's `_acceptance`
   has no `markdown`, so the call raises `KeyError`.
2. The pinned acceptance `c3323969…` has `accepted=false`; `load_acceptance` requires
   `accepted is True`.
3. PREPARE pins `reserve['static_recipe']` to the r17d recipe `f419fdb5…`, which has
   `accepted=false` and is rejected by the consumer.
4. PREPARE pins `_forward_module` and `_acceptance['forward_module']` to the r17d path
   `031ed680…`; the consumer resolves pins against its own `HERE`.

Both Oracle lanes (`11270CDA…`, claude-opus-5-5 and gpt-6-astra-fast-xhigh) returned
**NEW_CLOSURE_REQUIRED**: a replacement execution closure must be built, independently
reviewed, root-adopted, and dispatched separately. The r17h bytes stay untouched.

## Closure

At the r17i revision root:

- `FORWARD-CAPACITY.py` — r17d bytes with only `AGGREGATE=1a68e6a0…`; size must stay 6,565.
- `PRIVATE-IO.py` — byte copy of the r17d helper.
- `PRODUCTION-CONSUMER.py` — r17d bytes with only `FORWARD_SHA` and `ACCEPTANCE` changed;
  `HERE` at the revision root keeps `R14`, `LIVE` and `HERE.parents[4]` unchanged.
- `FORWARD-CAPACITY-ACCEPTANCE-R17I.json` — `accepted=true`, current aggregate, both lane
  numbers, `markdown` and `forward_module` pins, production/B1/M1 false.
- `FORWARD-CAPACITY-REVIEW-R17I.md` — the accepted basis, no production claim.
- `rendered/full1-RESERVE-RECIPE-R17I.json` — exact acceptance dict, new module and the
  unchanged r14 capture pins; no `"accepted":false`.

In the lane: `PREPARE.py` with four literal edits (consumer path, `_acceptance`, new
`_forward_module`, new `static_recipe`), an extended `STATIC-READ-PINS.json`, the ordinary
lane files, and the six-row manifest update.

## Gates

- **G1** independent reserve-method review of the new module and the r17h aggregate, plus a
  root adoption record, before the acceptance JSON.
- **G1b** independent closure review of the module/consumer/PREPARE/acceptance/recipe deltas
  and the `assert_lane_templates` behavior on the r17-wi3 lanes; may be combined with the
  package review but must be a different session from the builder.
- **G2** R4/control flags named to `e63169cb…`/`7ce987b4…` and re-verified.
- **G3** on-disk re-hash of `6ff76df6…`, `f6f176d9…`, the coordination log.
- **G4** old-path/hash grep with historical pins classified as unchanged.
- **G5** reviewed read-only admission harness (exec the sealed source with redirected writes,
  never a real PREPARE invocation).
- **G6** root acceptance + new single PREPARE dispatch.

## Not authorized

Historical-byte mutation; source/qualification/payload/closure change; any PREPARE, run,
guardian, PG, provider, carrier, launchd; FULL2; Git write; hot-patching r17d/r17h. If any
gate refuses, B1 is **BLOCKED**, the opportunity stays unspent, and no attempt is consumed.
