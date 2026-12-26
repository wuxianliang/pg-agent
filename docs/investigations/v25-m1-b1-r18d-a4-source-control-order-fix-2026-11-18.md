# r18d — A4 source-control ordering fix, qualification and lane

Date: 2026-11-18. Authority: explicit user authorization `授权 r18d + host-cache cleanup`.
Predecessor disposition: `docs/investigations/v25-m1-b1-r18c-full1-a4-source-controls-failure-2026-11-18.md`.
Host cleanup record: `docs/investigations/v25-m1-b1-r18d-host-cache-cleanup-2026-11-18.md`.

## 1. The defect r18d had to remove

r18c FULL1 failed at the **first** `sql_witness_controls` sample with the frozen
mask `a4_witness_control_reason:parameters-lf-True`. The mask is emitted by
`v25/harness/m1_a4_contracts.py:959-966` (`finish` -> `require`), which drops the
guard's own `ContractError` text. The unmasked limb was therefore unknown, and
`a4-sql-observations-before-validation.json` was never written.

Two throwaway probes (deleted after use) showed:

1. the full worker entry plus every control, in the r18c order, passed in a
   fresh process and left `m1_a4_suite._state()` pristine after every step;
2. `prior_a2_controls` (the heaviest predecessor of the A4 source-control
   phase) also left `_state()` pristine.

So the r18c trigger was **not reproduced** and is not attributable to the
environment, the control bodies or `copy_order_controls` alone. The r18c
hypothesis (a JSON-heavy private-copy control before the E11 writers) remains a
hypothesis; r18d removes the ordering exposure and adds a named observation,
it does not claim a proven root cause.

## 2. The change (three source files)

`v25/harness/m1_b1_a4_source_controls.py`

- `source_controls` now runs the two pristine E11 writers **first**
  (`sql_witness_controls`, then `evidence_namespace_controls`), then
  `claim_boundary_controls`, then the unchanged
  `copy_order_controls(store, copy_source=copy_source)`, then
  repair / int-limit / bootstrap-retention / held-commit / SQL-call-projection /
  install-source. Exactly one `copy_order_controls` call remains, and its body is
  byte-identical (AST) to the frozen A4 function.
- one added statement, immediately after `document = case_plan()`:
  `e11_entry_preflight(store)`.

`v25/harness/m1_b1_e11_preflight.py` (new)

- read-only mirror of the frozen E11 entry predicates
  (`v25/harness/m1_a4_suite.py:157+`): recursionlimit, trace/profile,
  `get_int_max_str_digits`, JSON identity, `sys.monitoring`, `ITIMER_REAL`,
  signal handlers, unraisable/excepthooks, sitecustomize/usercustomize,
  `gc.callbacks`, asyncgen hooks, thread identity, writer lock/active/fatal,
  native profile.
- writes `a4-e11-entry-before-source-controls.json` and `require(...)`s a clean
  gate, so a recurrence names the dirty limb instead of the frozen label.
- it never calls a E11 writer and never mutates observed state.

`v25/tests/test_b1_a4_source_controls_equivalence.py`

- the B1/A4 proof is now "same producer set, declared producer order" instead of
  a whole-function AST inverse; `copy_order_controls` keeps exact `ast.dump`
  equality; the single preflight statement is a declared prefix in the
  non-producer statement sequence.

### Hard constraint discovered while fixing

`v25/harness/m1_b1_regression.py` **must stay byte-identical** (27337 B, sha256
`7fc46402d4dc4d8e198e304b60edd405e151b734818960731c0f0861dba48ad8`). The
independent R4 predicate (`revisions/r17h-source-refresh-01/qualification/r4-rebind.py`)
asserts the whole module equals `prompt-exports/v25-m1-b1-w1r-20261114-01/SOURCE-PINS.json`,
and `run_a4`'s bytes equal the independently prepared
`prompt-exports/v25-m1-b1-validation-preparation-20261113-01/references/W2AB-run_a4.txt`
(1569 B, sha256 `486c5d973e6a6960844c4005a33d8880f9e60b23c9cc04dfc90899609d0252d2`).
A first attempt placed the preflight inside `run_a4`; the R4 rebind rejected it
(`r4-rebind.py:68`). The module was restored byte-for-byte and the preflight was
moved to the B1-only module. The r18d source revision therefore does **not**
touch the regression adapter or the W2AB references.

## 3. Source identity and qualification

- Previous (r18b-qualified, the r18c lane's admitted input): 751 files,
  `db592937817e39bd133a3488b8ade0e7838efb488d39a6c4af7082e442b3d903`.
- New: **752 files**, aggregate
  `c2e9c645ed3c7a0c6a0d21dc6842474a10787296492b407f95fd4f2e78263d4e`.
- Delta (`revisions/r18d-source-refresh-01/qualification/SOURCE-DELTA.json`):
  changed `v25/harness/m1_b1_a4_source_controls.py`,
  `v25/tests/test_b1_a4_source_controls_equivalence.py`; added
  `v25/harness/m1_b1_e11_preflight.py`; removed none.
- `CANDIDATE-SOURCE.json`, `SOURCE-RECHECK.json` (`ALL_752_ROWS_RECHECKED`),
  `FORMAL-B1INPUTS-CAPTURE-R18D.json` (`ac5bfd28f18904dadd87ce814bf9d3b6a0fbcdbcd6f83d7a7cbb7171321409e7`),
  `R4-INPUTS-R18D.json` + `r4-rebind.py`
  (`EXACT_NAMED_FUNCTION_REBIND_ONLY_NOT_R4_SUITE_OR_B1_ACCEPTANCE`),
  `QUALIFICATION-REBIND-R18D.json`, `CANDIDATE-CLOSURE.json`,
  `RESERVE-DELTA-CHECK-R18D.json` are new, written O_EXCL/0600.
- The R4 inputs re-pin the regression adapter and the candidate source from the
  new tree before the bounded rebind; the rebind's `run_prior` whole-function
  bytes still equal the W2AB reference.

## 4. Lane package (rebuilt once, pre-launch)

A first build (source aggregate `c2e9c645…`, spec `697a11b5…`) was reviewed and
FAILED on two blockers: the preflight's `native_profile` limb was a false
positive for the structural test's private A4 fixture root, and PREPARE had run
during that review. The preflight now records `native_matches` but does not
require it (the frozen guard still enforces the real profile in production), the
full equivalence controller is green again, and **the source, qualification and
lane were rebuilt** with the corrected source. No run evidence existed for either
build; the first build's lane and qualification were removed by their author
before launch and are not preserved. The first review's two files remain in
`docs/reviews/` (`…-review-2026-11-18.*`, verdict FAIL) as the record of that
attempt.

Current build:

- Source aggregate `6c7f57a782131b0538b458f36f17ad51ce089236f55a6a9361a7190fcb42cd2e`,
  752 files; delta unchanged in shape (1 added `m1_b1_e11_preflight.py`,
  2 changed `m1_b1_a4_source_controls.py` and the equivalence test, 0 removed).
- `revisions/r18d-source-refresh-01/qualification`: 12 files, capture
  `da4702f1a4831a8691e54b256fc98ec5b92ed7b56f3256ce92083eda938ec762`,
  R4 rebind `EXACT_NAMED_FUNCTION_REBIND_ONLY_NOT_R4_SUITE_OR_B1_ACCEPTANCE`.
- `revisions/r18d-full1-release-01`: 15 package files + `SEAL-R18D.json`
  (`e20a485257f920077c97d0b96ca656248f8460ac0bd103bc8e554c19d16953e8`);
  `LITERAL-SPEC.json` `be1fbfdcfe6797ca77260ab05f29eed94657d100fb730c059a0ca9d01a0066c3`
  (137986 B); upstream `fb028c4df027982ab7c11ec82413fef3b975a3cbd6853b3d3fa28f6766f7e8c5`;
  `source_count` 752; `campaign_retry_of` `r18c-full1-release-01/run-01`.
- `owner-home`/`cache`/`config`/`data` 0700; `HOME` and XDG inside it.
- No `run-01`, no `preflight-*`, no `ROOT-RELEASE.json`: PREPARE has not run on
  this build.

### Preflight construction note (first build)

Two rejected PREPARE invocations on the first build (plain `python` ->
`b1_full_flags`; `-I -S -B` -> `b1_full_venv_runtime`) left partial
`preflight-01`/`preflight-02` directories, and a third, accepted invocation
(`-I -B`) wrote `preflight-03`. Those directories disappeared with the rebuild.
The rebuilt lane is prepared once, after the second independent review, with
`umask 077` and `python -I -B`.

## 5. State at the time of writing

- Second independent review requested (the first is preserved as FAIL).
- FULL1 launch command (not yet run):
  `umask 077 && <venv>/python -I -B <L>/ROOT-OWNED-VALIDATION.py --root-release-sha256 <ROOT-RELEASE sha256> FULL1_ONLY`
  from the repository root.
- Disk: >19 GB free; both gate limbs clear with >2.6 GB margin.
