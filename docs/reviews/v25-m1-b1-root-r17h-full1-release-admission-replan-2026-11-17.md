# r17h FULL1 release-admission replan — in-place overlay is not admissible

Date: 2026-11-17
Status: **BLOCKED / replan only.** No PREPARE invocation, no attempt consumed, no lane run, no PG/provider/carrier/launchd, no Git write.
Basis: `ROOT-FULL1-R17H-DISPATCH-01` (`267dd16f…`), `v25-m1-b1-root-r17h-full1-prepare-blocked-2026-11-17.md`, and a byte-level re-read of `r17h-source-refresh-01/lanes/full1`.
HEAD `324ca7396b7f72ce5de8555766162bed618a630f`; branch `v25/m1-b1-closeout-2026-11-15` (unchanged).

## Why this note exists

The dispatch order authorized a new-files-only FULL1 release/admission overlay and one PREPARE.
A read-only replay of `PREPARE.py` against the current lane found **three additional hard
defects** beyond the already-reported false release flags, plus one pin-graph conflict with the
dispatch order's own basis. Together they show that no new-files-only overlay on the accepted
`r17h` full1 lane can reach PREPARE. A new sealed revision (`r17i`) is required.

No byte under `r17h-source-refresh-01/` was modified.

## Findings

### F1 — the full1 lane is missing two files that PREPARE reads unconditionally

`r17h-source-refresh-01/lanes/full1/` has 12 files and no
`CARRIER-TEMPLATE.json` / `INSTANTIATE-CARRIER-COMMAND.json`. The last full1 lane that has both
is `r17-wi3-rss4gib-01/lanes/full1/` (`8,099 B / 6c502726…` and `41,245 B / 0c685814…`).

`PREPARE.py` lines 119–131 do, without a fallback:

```python
_lane_contract={'template':str(BASE/'CARRIER-TEMPLATE.json'),
                'instantiate':str(BASE/'INSTANTIATE-CARRIER-COMMAND.json'),
                'release':str(BASE/'LANE-RELEASE-FIELD-CONTRACT.json')}
_lane_template=_lane_json.loads(_LanePath(_lane_contract['template']).read_bytes())
assert _lane_template['lane_directory']==str(BASE),'lane_directory'
...
_lane_instantiate=_lane_json.loads(_LanePath(_lane_contract['instantiate']).read_bytes())
_lane_argv=_lane_instantiate['argv']
assert _lane_argv[...]=='--payload'...  # CARRIER-ATTEMPTS.py path and sha256
```

`PRODUCTION-CONSUMER.py::assert_lane_templates` (lines 115–147) also fixes the required shape:
`template['lane_directory'] == str(base)`, `inst['argv']` tail `== [str(base), template_sha256,
upstream_sha256]`, and `release['carrier_template'] == file_pin(base/'CARRIER-TEMPLATE.json')`.
`BUILD-R17H.py` copied only the seven release files plus five support files (`S7` + `SUPPORT`);
the two carrier files were never in that copy set.

### F2 — the accepted LITERAL-SPEC itself contains `PENDING`, and the dispatch order pins it

`lanes/full1/LITERAL-SPEC.json` (`125,431 B / 2fa20a53…`) contains three `PENDING` strings:

- `status = "R17H_STATIC_PENDING_INDEPENDENT_AND_ROOT_UNSIGNED"` (active)
- `execution_state = "UNRUN; PENDING_REVIEW; UNSIGNED_STATIC_CANDIDATE"` (active)
- `original_campaign_history.PG_owner = "NOT_RETURNED_PENDING_EXACT_CLEANUP_EVIDENCE"` (excluded by `active_spec`)

`PREPARE.py` asserts `'PENDING' not in json.dumps(active_spec)`. The two active strings therefore
have to change. But `ROOT-FULL1-R17H-DISPATCH-01` pins this exact file as a basis
(`full1_literal_spec: 125,431 / 2fa20a53…`) and prohibits any change to "the full1 execution
payload / static bytes." An in-place edit would both violate that order and invalidate the
r17h static acceptance, whose 64-pin table includes this file.

### F3 — the full1 reserve admission is still a proposal, and PREPARE requires an accepted one

`lanes/full1/RESERVE-ADMISSION.json` (`4,281 B / 5aa8a601…`) has:

```json
"accepted": false, "root_package_acceptance": false,
"stage": "prelaunch_pending_independent_and_root"
```

and pins `r17d-release-01/rendered/full1-RESERVE-RECIPE.json` (`4,201 B / f419fdb5…`), whose
fields are `accepted=false`, `independently_accepted=false`, `method_adopted_by_root=false`,
`source_aggregate=23eab867…` (the pre-r17h aggregate), and which has no `sufficient_bound=true`.

`PRODUCTION-CONSUMER.py::assert_production_reserve` (called by `PREPARE.py` line 135) requires:

```python
require(reserve['independently_accepted'] is True, 'independently_accepted')
require(reserve['method_adopted_by_root'] is True, 'method_adopted_by_root')
require(reserve['accepted'] is True, 'production_requires_accepted_R')
...
require(recipe['accepted'] is True and recipe['independently_accepted'] is True
        and recipe['method_adopted_by_root'] is True, 'production_recipe')
require(recipe['acceptance'] == acceptance, 'recipe_acceptance_pin')
```

The dispatch order authorizes a new release binding with `R=2478190592`, but it does **not**
authorize a new root/independent acceptance of the full1 reserve recipe. Setting these three
booleans without that acceptance would be self-acceptance.

### F4 — the package manifest pins six lane-local files, four of which necessarily change

`lanes/full1/PACKAGE-MANIFEST.json` (`6,833 B / 299ba02f…`) has six lane-local rows:
`INDEPENDENT-ACCEPTANCE-INPUTS.json`, `LITERAL-SPEC.json`, `PREPARE.py`,
`ROOT-OWNED-VALIDATION.py`, `ROOT-OWNER-LAUNCH.json`, `STATIC-READ-PINS.json`.

`LITERAL-SPEC` changes for F2; `ROOT-OWNED-VALIDATION.py` inline-pins `LITERAL-SPEC`
(`21,281 B / b2a5e9cf…`, line 52); `ROOT-OWNER-LAUNCH.json` inline-pins the validator
(`1,200 B / bfe6581c…`); `INDEPENDENT-ACCEPTANCE-INPUTS.json` contains the lane's own
`batch`/`guardian`/`owner` paths. All four hashes change, so the manifest and
`UPSTREAM-INPUTS.package_manifest_sha256` change, which in turn changes the
`UPSTREAM-INPUTS` hash the single PREPARE would consume.

## Consequence

The r17h full1 lane cannot be made PREPARE-clean by adding new release files only. Under the
dispatch order's own stop condition — "If any static pin, lane byte, source identity, reserve, or
contract binding cannot be made to fit without changing the accepted payload, stop and report
BLOCKED; do not hot-patch" — the correct report is **BLOCKED**, and the forward path is a **new
sealed revision**, not an in-place overlay.

## Proposed r17i shape (not yet built, not yet authorized)

New directory `prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17i-full1-release-01/`
containing only what is needed to prepare FULL1:

| File | Source | Change |
|---|---|---|
| `lanes/full1/PREPARE.py` | r17h full1 | byte-identical |
| `lanes/full1/STATIC-READ-PINS.json` | r17h full1 | byte-identical (all pins are external) |
| `lanes/full1/LITERAL-SPEC.json` | r17h full1 | self-lane paths → r17i; `status`/`execution_state` de-PENDING'd |
| `lanes/full1/ROOT-OWNED-VALIDATION.py` | r17h full1 | inline LITERAL-SPEC pin replaced |
| `lanes/full1/ROOT-OWNER-LAUNCH.json` | r17h full1 | validator pin replaced |
| `lanes/full1/INDEPENDENT-ACCEPTANCE-INPUTS.json` | r17h full1 | self-lane `run-01` strings replaced |
| `lanes/full1/PACKAGE-MANIFEST.json` | r17h full1 | six lane-local rows rebound; `root_admitted=true` |
| `lanes/full1/CARRIER-TEMPLATE.json` | r17-wi3 full1 | `lane_directory`=r17i; aggregate/r17h closure pins |
| `lanes/full1/INSTANTIATE-CARRIER-COMMAND.json` | r17-wi3 full1 | tail `[r17i, template_sha, upstream_sha]` |
| `lanes/full1/PREDECESSOR-ACCEPTANCE.json` | new | binds `f6f176d9…` PASS + `6ff76df6…` root acceptance |
| `lanes/full1/ROOT-CANDIDATE-RELEASE.json` | r17h full1 | final/run/finalization/acceptance true |
| `lanes/full1/RESERVE-ADMISSION.json` | r17h full1 | `accepted=true`, `stage=prelaunch`, new recipe pin |
| `lanes/full1/LANE-RELEASE-FIELD-CONTRACT.json` | r17h full1 | four flags true; new pins |
| `lanes/full1/UPSTREAM-INPUTS.json` | r17h full1 | four flags true; new pins + manifest sha |
| `rendered/full1-RESERVE-RECIPE-R17I.json` | r17d recipe | accepted/independent/root-adopted true; aggregate 1a68e6a0 |

The 750-row source aggregate, the qualification bytes, the payload, the external declaration,
the Python closure, and every r17h/r17d/r14/r5 evidence byte stay unchanged. `owner-home/` is
recreated as empty 0700 directories. The revision needs its own independent review, its own root
acceptance, a new dispatch order naming `r17i`, and one new PREPARE attempt.

## Open question for Oracle

Two points need adjudication before building:

1. Is a new sealed revision the correct response, or is there an admissible in-place construction
   not seen here?
2. For F3, may the r17i recipe set `accepted/independently_accepted/method_adopted_by_root=true`
   on the basis of the existing r17d method review (`c3323969…`) plus the r17h capacity-unblock
   measurement, or does FULL1 need a fresh independent capacity review first?
