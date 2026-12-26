# r17i full1 launch blocker — root validator stale pins

- Date: 2026-11-17 (CST)
- Status: `BLOCKED_PRE_LAUNCH_NO_ATTEMPT_CONSUMED`
- Package: `r17i-full1-release-01` (sealed, 25 files; seal self-excluded)
- PREPARE: `PREPARED_FROZEN_READY` (one invocation; `preflight-01` + `ROOT-RELEASE.json`)
- Intended launch path: `ROOT-OWNED-VALIDATION.py --root-release-sha256 <ROOT-RELEASE sha> FULL1_ONLY`

## Finding

The sealed r17i `ROOT-OWNED-VALIDATION.py` (21,280 B,
`f64d8ea2fc2790a8757db66bcb191773bf7a86422cf4da881f71c9469f23c793`) still carries the
r17d closure literals. The r17i closure itself is the r17i set. The validator therefore
refuses before it creates `run-01`.

| validator literal | value in r17i validator | actual r17i closure |
|---|---|---|
| `_production` | `r17d-release-01/PRODUCTION-CONSUMER.py` | `r17i-full1-release-01/PRODUCTION-CONSUMER.py`, 11,884 B, `d529e055709edbc21e911fc9b57d55bd73b85ea75089cea173502ac2f388b177` |
| `_acceptance` | `r17d-release-01/FORWARD-CAPACITY-ACCEPTANCE-R17-REVIEW.json`, 5,535 B, `c3323969bc526cd2dc435e74c4e7a4638ba117830d6bf0a4e5867e029b5b589c`, `accepted=false` | `r17i-full1-release-01/FORWARD-CAPACITY-ACCEPTANCE-R17I.json`, 7,145 B, `4141a5ba68a2c4852d282eeeceb561b465f716b883f2d396b13ab719a20d6269`, `accepted=true` |
| `_forward_module` | `r17d-release-01/FORWARD-CAPACITY.py`, 6,565 B, `031ed680fd180425e19b2b75821e3e645c99020735046bfebac5df660a3c9bab` | `r17i-full1-release-01/FORWARD-CAPACITY.py`, 6,565 B, `5fe6d8c0049588b88f2072bfc1b5a1415372d63a52c7b402d98ed65a9ab6768c` |
| `static_recipe` | `r17d-release-01/rendered/full1-RESERVE-RECIPE.json`, 4,201 B, `f419fdb5…` | `r17i-full1-release-01/rendered/full1-RESERVE-RECIPE-R17I.json`, 4,545 B, `d6b3773769150fcc2b1a28a152ec3f40a4137feaaca9a1248c95e7b8ad488d22` |

First failing assertion, line 91:

```python
assert reserve['forward_module']==_forward_module,'forward_module'
```

Line 92 would also fail (`_acceptance['forward_module']==_forward_module`), and line 95
would fail on the r17d recipe pin. `assert_production_reserve` would additionally fail on
`recipe['acceptance'] == acceptance` because the r17d acceptance is `accepted=false` and
its receipt is `c3323969…`, not the r17i `4141a5ba…`.

The failing assertions are all before `RUN.parent.mkdir`; `run-01` was never created, no
PG owner was started, and the one-shot launch opportunity is still unspent.

## Why the closure review did not catch it

- The r17i build order scoped the validator delta to the LITERAL-SPEC inline pin
  (`BUILD-R17I-LANE.py`, ~lines 101–110). The r17d consumer/acceptance/forward/recipe
  literals were not part of that delta.
- The independent closure review inspected the closure/PREPARE pins and called
  `assert_production_reserve` with the r17i consumer/acceptance directly. It did not
  execute the validator's own inline literals.
- `VERIFY-R17I.py` was not executed because it writes outside the allowed output roots.

## Disposition

- Do not run the r17i validator and do not hot-patch sealed r17i bytes.
- Minimal forward path: a new sealed lane revision (`r17j`) that reuses the accepted r17i
  closure byte-for-byte, corrects only the validator's four stale literals to the r17i
  closure, rebinds the lane self-paths and the LITERAL-SPEC pin, then obtains an
  independent review, root acceptance, a new dispatch order, one new PREPARE, and one
  full1 launch.
- The r17i package remains sealed and untouched; no Git write is performed.

## Evidence pins

- r17i `ROOT-OWNED-VALIDATION.py`:
  `f64d8ea2fc2790a8757db66bcb191773bf7a86422cf4da881f71c9469f23c793`, 21,280 B.
- r17i `PRODUCTION-CONSUMER.py`:
  `d529e055709edbc21e911fc9b57d55bd73b85ea75089cea173502ac2f388b177`, 11,884 B.
- r17i `FORWARD-CAPACITY-ACCEPTANCE-R17I.json`:
  `4141a5ba68a2c4852d282eeeceb561b465f716b883f2d396b13ab719a20d6269`, 7,145 B.
- r17i `FORWARD-CAPACITY.py`:
  `5fe6d8c0049588b88f2072bfc1b5a1415372d63a52c7b402d98ed65a9ab6768c`, 6,565 B.
- r17i `full1-RESERVE-RECIPE-R17I.json`:
  `d6b3773769150fcc2b1a28a152ec3f40a4137feaaca9a1248c95e7b8ad488d22`, 4,545 B.
- r17i `RESERVE-ADMISSION.json`:
  `5baace5bb2212f831108ea7871daceaf282de2bfb55efe47ee89890da24be106`, 4,608 B
  (pins the r17i recipe/forward, not the r17d literals).
- r17i `LITERAL-SPEC.json`:
  `ef6d244808b05337a753463dfedff3a328a160736a1a52947ea3637ce6397e4b`, 125,393 B.
