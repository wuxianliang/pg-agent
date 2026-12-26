# F5 — FULL1 acceptance-pin structural blocker

Date: 2026-11-17 · Lane: `full1` · Status: **STOP FOR ADJUDICATION**

## Finding

The r17h full1 `PREPARE.py` (19,049 B / `47ab94ba…`) calls, at its reserve block:

```python
_production = runpy.run_path('…/r17d-release-01/PRODUCTION-CONSUMER.py')
_acceptance = {'path': '…/r17d-release-01/FORWARD-CAPACITY-ACCEPTANCE-R17-REVIEW.json',
               'size': 5535,
               'sha256': 'c3323969…',
               'mode': 384,
               'forward_module': {'path': '…/r17d-release-01/FORWARD-CAPACITY.py',
                                  'size': 6565, 'sha256': '031ed680…', 'mode': 384}}
_checked = _production['assert_production_reserve'](reserve, spec['lane'], _acceptance)
```

`PRODUCTION-CONSUMER.py::assert_production_reserve` ends with `load_acceptance(acceptance)`.
`load_acceptance` (lines 42–57) does **not** merely check the passed pin; it checks the file:

```python
require(obj['accepted'] is True and obj['source_aggregate'] == CAP['AGGREGATE'], 'acceptance_pin')
...
require(pin['forward_module'] == FORWARD_MODULE, 'acceptance_forward_module')
```

`CAP` is `runpy.run_path(HERE/'FORWARD-CAPACITY.py')`, i.e. the r17d module whose
`AGGREGATE` is `23eab867…`. The pinned review `c3323969…` has `accepted=false`,
`proposal_only=true`, `independently_accepted=false`, `method_adopted_by_root=false`, and
`source_aggregate=23eab867…`.

Therefore, with a **byte-identical** `PREPARE.py` and consumer, no r17i overlay can pass:
`load_acceptance` raises `acceptance_pin` because `obj['accepted']` is false. Changing the
review file to `accepted=true` changes its SHA and breaks the `c3323969…` pin; changing
`PREPARE.py`/the consumer is a new execution-closure byte, not a release overlay.

This is independent of the G1 reserve-method review. Even a fully accepted new recipe and a
root adoption record cannot satisfy `load_acceptance` while the pinned review is a proposal.

## Options

A. **New sealed execution closure in r17i** — new `FORWARD-CAPACITY-R17I.py` with
   `AGGREGATE=1a68e6a0…` (numbers unchanged), a new acceptance artifact with
   `accepted=true`, `source_aggregate=1a68e6a0…`, `forward_module` = the new module, a new
   consumer copy whose `CAP`/`ACCEPTANCE`/`REV`-relative paths bind those bytes, and a new
   `PREPARE.py` pointing at that consumer. This is clean but requires a new closure review,
   root acceptance, and a new dispatch order. `PREPARE.py` would no longer be byte-identical.

B. **In-memory monkey-patch of the consumer** in a new `PREPARE.py` (mutate
   `_production['ACCEPTANCE']` and `_production['CAP']['AGGREGATE']` before the call).
   Rejected: it is a hot-patch of sealed consumer semantics, defeats the consumer's own
   contract, and would not be honestly reviewable.

C. **Replace the review at the same path** with `accepted=true`. Impossible: the SHA is
   pinned at `c3323969…`; a different file fails the pin.

D. **Root declaration that the proposal is accepted** without changing bytes. Impossible
   under `load_acceptance`; the consumer reads `obj['accepted']`, not a root record.

## Consequence

The planned r17i release overlay (byte-identical `PREPARE.py`/`STATIC-READ-PINS.json`) cannot
reach PREPARE. A new execution closure is required, or the root must stop B1 as BLOCKED with
this structural defect named. No PREPARE, lane run, or Git write was performed while finding
this.
