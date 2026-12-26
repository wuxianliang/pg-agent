# v25 M1/B1 r18d FULL1 rebind — independent review (b)

Date: 2026-11-18 (review started 18:17, completed 18:22 +08:00).
Worktree: `/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d`
Revision: `prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r18d-full1-release-01`
Source qualification: `…/revisions/r18d-source-refresh-01/qualification`

**Verdict: PASS.** No blocker remains.

This is the second independent review of the r18d rebuild. The first review
(`…-review-2026-11-18.*`, verdict FAIL) is preserved unchanged. This review is
read-only: no `PREPARE.py`, no launch, no provider/PG execution, no git write.
The only writes are this file and its JSON companion. The equivalence
controller's scratch directory `prompt-exports/.rv2-eq` was created by the
controller and deleted after reading.

Not an acceptance: `prepare_executed=false`, `launch_executed=false`,
`launch_authorization_granted=false`, `business_acceptance=false`.

## 0. Disposition of the two prior blockers

1. **Full-equivalence controller red on the private A4 fixture.** The first
   build's preflight required `native_profile` exactly, but
   `SQL_EVIDENCE_NATIVE_PROFILE` embeds the absolute import-root paths
   (`ROOT/v25/harness/common.py`, `ROOT/v24/host/journal.py`); the controller's
   private A4/B1 fixture roots necessarily differ, so the A4 child refused
   before any producer ran. The rebuilt `m1_b1_e11_preflight.py` now *records*
   `native_matches` and does not put `native_profile` in `dirty`; the frozen E11
   writer guard (`v25/harness/m1_a4_suite.py:179`) still raises
   `BoundaryError('e11_native_profile')` before any production write. The
   controller was rerun and is green (§5).
2. **PREPARE ran during the first review.** The rebuilt lane has no `run-01`,
   no `preflight-*`, and no `ROOT-RELEASE.json`; `PREPARE.py` has not run. The
   first build's lane and qualification were deleted by the author before
   launch (no run evidence existed). This is disclosed in the investigation
   record; the stale parts of that record are listed in N01 below.

## 1. Source delta from the r18b 751-row source

- Previous (`r18b` `CANDIDATE-SOURCE.json`): 96,028 B,
  `f3f4bda2e4165293892fe1f8739925372dafecbac91540a720e5e2746ab323dc`,
  751 rows, aggregate
  `db592937817e39bd133a3488b8ade0e7838efb488d39a6c4af7082e442b3d903`.
- Current (`r18d` `CANDIDATE-SOURCE.json`): 96,162 B,
  `62f8624271aae398b52e5a901ab5e08a351eac746e71eeb85231be4c82a0f12c`,
  752 rows, aggregate
  `6c7f57a782131b0538b458f36f17ad51ce089236f55a6a9361a7190fcb42cd2e`.

`SOURCE-DELTA.json` (1,949 B,
`0f6bd47afb96403a8be9abd3f4a28efc84ea4c2c86ceeae2b6936e594202ca9`)
reports exactly:

- added 1: `v25/harness/m1_b1_e11_preflight.py` (4,557 B,
  `81b9a68af66eb0fde8e157a0b50980c938ee1504120d8d1b1ae474fad7325732`);
- changed 2: `v25/harness/m1_b1_a4_source_controls.py` (8,072 B /
  `7cc6928cd5289aa61454046fd338eb4ab4c00d246fb994288414ca712eba2805`
  to 8,491 B /
  `62a47bc2c8d43a238637a0e109575a4be877c4bc967799bcd4b908c4c20b8569`)
  and `v25/tests/test_b1_a4_source_controls_equivalence.py` (21,475 B /
  `8994319b255b…` to 26,860 B /
  `827f7799f0a5473f0ea88ad32c9d21ee9d036356527eb7d38d0c2824c8c28459`);
- removed 0; unchanged 749.

Independent re-measurement: every one of the 752 rows was re-hashed from disk
with `/Users/wxl/Projects/pg-agent/.venv/bin/python` (CPython 3.12.11). There
were 0 missing rows and 0 size/SHA-256 mismatches; the canonical aggregate was
recomputed from the rows and equals
`6c7f57a782131b0538b458f36f17ad51ce089236f55a6a9361a7190fcb42cd2e` exactly.
The 46-row loaded qualification closure was independently rechecked and its
referenced rows match disk.

## 2. Pinned adapter and the bounded R4 rebind

- `v25/harness/m1_b1_regression.py` is untouched: 27,337 B,
  `7fc46402d4dc4d8e198e304b60edd405e151b734818960731c0f0861dba48ad8`
  (also acceptance row 10).
- The `run_a4` function source extracted from that file, plus its trailing
  newline, is byte-equal to
  `prompt-exports/v25-m1-b1-validation-preparation-20261113-01/references/W2AB-run_a4.txt`:
  1,569 B,
  `486c5d973e6a6960844c4005a33d8880f9e60b23c9cc04dfc90899609d0252d2`.
  `run_prior` is likewise byte-equal to `W2AB-run_prior.txt`: 1,550 B,
  `03fb5224ecf4e6194be51f77357e9aceb9edee2c36f68c2950dfab4c41935568`.
- The string `preflight` (and `e11_entry_preflight`) does not occur anywhere
  in `m1_b1_regression.py`; the preflight is not in the pinned adapter.
- `REV/r17h-source-refresh-01/qualification/r4-rebind.py` is byte-identical to
  the copy in the new qualification (6,359 B,
  `c7e9368e162d63028062d070c511813ae5cf8f7f0f668402b820ed13b3ffd388`).
  Its assertions were executed against the current tree; the existing
  `O_EXCL` receipt was not rewritten. All assertions passed and the resulting
  status is exactly
  `EXACT_NAMED_FUNCTION_REBIND_ONLY_NOT_R4_SUITE_OR_B1_ACCEPTANCE`
  (`R4-REBIND-RECEIPT.json`, 1,746 B,
  `3a355aa4ba7b31b6ba67b64937d0530c52d51ece75de57f5f53906374300d24d`).
  The receipt records `source_count=752`, `run_a4_actual_sha256=486c5d97…`,
  `regression_sha256=7fc46402…`, `run_a4_only_approved_unique_statement=true`,
  and `inverse_whole_function_exact=true`.

## 3. `source_controls`: only the declared semantic differences

AST comparison (new 8,491 B module vs. the r18c/W1 8,072 B module) shows:

1. `sql_witness_controls(store)` and `evidence_namespace_controls(store)` are
   now executed before `claim_boundary_controls(store)` /
   `copy_order_controls(store, ...)`; every other producer keeps its relative
   order and none of the producer bodies changed. This is the declared B1
   producer order, and the same order is recorded in the test's
   `PRODUCER_SEQUENCE_B1` and in the controller's `static_proof.order`.
2. One new statement, `e11_entry_preflight(store)`, runs immediately after
   `document = case_plan()` (source line 51) and before any producer.
3. The two moved results are folded into the result dict literal; the returned
   keys and values are unchanged.

`copy_order_controls` is AST-identical between the old and new B1 module
(`ast.dump` with `include_attributes=False` is the same); it is also identical
to the A4 function except for the pre-existing `copy_source` seam that the
test statically removes. It is called exactly once inside `source_controls`,
at line 59, with `copy_source=copy_source`. The production caller
`v25/harness/m1_b1_regression.py:554` passes
`builder.a4_copy_source(before)` under
`require(source == self.source == b1_source_identity(), 'b1_a4_copy_candidate')`.
No producer body changed: `m1_a4_contracts.py` is 106,670 B /
`f5dd73a2687dff3545cd34466706a2da5dc1ae7ab26bbb182d5dbc3d67156a58`,
matches the equivalence test's static pin, and is not in the delta.

## 4. `m1_b1_e11_preflight.py`: read-only observation

80 lines; 4,557 B;
`81b9a68af66eb0fde8e157a0b50980c938ee1504120d8d1b1ae474fad7325732`.

AST/use audit:

- one `store.write` call (line 78) for the single new record
  `a4-e11-entry-before-source-controls.json`, followed by the `require` that
  raises on a dirty limb (line 79). Parent directories are created/chmodded
  by `EvidenceStore.write`; no other file is written.
- all other calls are reads: `suite._state()`,
  `suite._evidence_native_inputs()` (hashes imported native files),
  `suite._LOCK.locked()`, and module constants. There is no E11 writer call,
  no signal/trace/profile handler registration, no `gc` enable/disable or
  callback change, no thread start, no audit hook, no environment mutation.
- `dirty` limbs: recursion limit, trace, profile, `int_max_str_digits`, JSON
  identity, monitoring, itimer, callable signal handlers, `unraisablehook`,
  `excepthook`, `sitecustomize`, `usercustomize`, `gc.callbacks`,
  `asyncgen_hooks`, threads, writer lock, writer active, writer fatal — the
  frozen guard's enforceable entry limbs minus `native_profile`. `gc_enabled`
  is recorded for information but is not a limb (the guard does not require
  GC enabled). `writer_active` mirrors the guard's taint rule for a nested
  writer and is, if anything, stricter at an idle entry point; it cannot make
  a state pass that the writer would reject.
- `native_profile` is recorded as `native_matches` and not required. The
  constant embeds absolute import-root paths, so private A4/B1 fixture roots
  differ by construction; in the live production tree the profile matches and
  the frozen writer guard still enforces it before any write. This is the
  correct division between a named observation and the authoritative guard.

## 5. Equivalence controller

The exact command supplied in the brief does not run as written in this
worktree: `--evidence-dir prompt-exports/.rv2-eq` is relative and argparse
rejects it (`--evidence-dir must be absolute and new`, exit 2). With the path
made absolute, the controller's child-environment whitelist still raises
`KeyError: 'UV_OFFLINE'` unless `UV_OFFLINE`, `UV_NO_SYNC` and `UV_NO_ENV_FILE`
are present (the lane spec environment includes them). Both are review-command
recipe gaps, not lane defects; no child is started in either failure mode.

The corrected invocation (absolute `$PWD/prompt-exports/.rv2-eq`, plus
`UV_OFFLINE=1 UV_NO_SYNC=1 UV_NO_ENV_FILE=1`) exited 0. Its final line was
exactly:

```json
{"assembly_modes":["original-default","new-default","new-explicit"],"pg_executed":false,"status":"PASS_BOUNDED_NON_PG_SOURCE_CONTROLS_QUALIFICATION","whole_live_equivalence":false}
```

All three assembly comparisons (`new-default` vs. `original-default`,
`new-explicit` vs. `original-default`, `new-default` vs. `new-explicit`) report
`all_return_fields_exact=true`, `copy_bytes_exact=true`, and zero raw
differences. `static_proof` reports `PASS_STATIC_REHOME_ONLY`,
`copy_order_exact_inverse=true`, `exact_inverse=false` with the declared order
deviation, and the expected producer orders. All four child processes (A4
fixture, B1 fixture, live producer, live producer repeat) exited 0. The two
independent live launches differ in 56 raw fields (leader PID/PGID,
monotonic/timing, and launch bookkeeping); the controller explicitly does not
claim whole-live equivalence (`whole_live_equivalence=false`,
`three_mode_live_equality_not_claimed=true`), and `pg_executed=false`.
`source_at_copy` and `source_after_checks` are both
`6c7f57a782131b0538b458f36f17ad51ce089236f55a6a9361a7190fcb42cd2e`.
The scratch evidence directory was removed after reading.

## 6. Lane and qualification integrity

- Seal: 16/16 members match size, SHA-256 and mode; `self_excluded=true`,
  `file_count=16`; seal file 5,575 B /
  `e20a485257f920077c97d0b96ca656248f8460ac0bd103bc8e554c19d16953e8`.
- Package manifest: 26/26 rows match disk (14 `r5-static-v3` inputs, 6 r18d
  lane files, 6 `r17i` inputs); 8,747 B /
  `9e81f666a26c512b7e4978fed466e432a06aa44fe08da31bca220b76c5097200`.
- Static read pins: 55/55 rows match; 15,616 B /
  `fae2c1225c8ed03e6f417f4c489dbe9f6354a1582f6778e9c6c23ae30b6bd95c`.
  Pin 17 is `v25/harness/m1_b1_outer.py` (68,919 B, `add91118…`); pin 27 is
  the unchanged regression module (27,337 B, `7fc46402…`).
- Independent acceptance inputs: 27/27 rows match; 23,417 B /
  `78d1e0ad25c4ef4b10fb6c631566b564e2159e9e8175b105a0375e456d5ec9cc`.
  Row 0 is `m1_b1_outer.py`; row 10 is the regression module. The three
  validators, five recipes and eight authorities are present and separately
  pinned.
- Qualification directory: 12 files, all mode 0600, all current-size/SHA-256
  pins match disk. `SOURCE-DELTA.json`'s two `old` rows intentionally record
  the previous bytes of the two changed files and therefore do not match the
  current disk; its `new` rows do. No other pin is stale.
- Spec: 137,986 B /
  `be1fbfdcfe6797ca77260ab05f29eed94657d100fb730c059a0ca9d01a0066c3`;
  `source_aggregate` is the new aggregate and `source_count` is 752.
  Its `campaign_retry_of` is
  `r18c-full1-release-01/run-01 validator exit 1; B1 did not pass` (the exact
  retry target plus a reason clause; the canonical
  `R18D-DELTA.campaign_retry.retry_of` and `ROOT-ADOPTION-R18D` value is the
  bare `r18c-full1-release-01/run-01`). There is no `r17j` literal anywhere in
  the r18d revision and no `r18c` path literal: `r18c` appears only as the
  retry/reason label, the `r18c_source_refresh` key (whose four paths point to
  the r18b qualification), and the seal's `r18c_mutated:false` flag.
- Validator: 21,653 B /
  `664a1822700772b65d1be807c74ef32d72fb64a7bab1a9cf1d9cd335c5161a9b`;
  `EXPECTED_SOURCE` is the new aggregate at lines 9/29/38/47/61/103, with no
  old aggregate or r18c/r17j path literal.
- Owner environment: lane directory, `owner-home`, `cache`, `config` and `data`
  are all 0700 and contain no files; `HOME` and all three XDG variables point
  inside `owner-home`; the 14-key `environment` and the 15-key
  `expected_worker_environment` agree on those paths.
- Absent: `run-01`, `preflight-*`, `ROOT-RELEASE.json`. `PREPARE.py` is
  untouched (19,422 B, `1ae2176b…`); execution state is
  `UNRUN; RELEASE_ADMITTED; AWAITING_PREPARE`, one PREPARE and one launch, no
  in-lane retry.
- `SEAL-R18D.json` and `R18D-DELTA.json` say `prepare_executed:false`; this was
  true when the builder wrote them and is still true (no PREPARE output
  exists). It is not a forecast.
- Admission at review time: HEAD `324ca7396b7f72ce5de8555766162bed618a630f`,
  branch `v25/m1-b1-closeout-2026-11-15`, 19,141,976,064 B free on device
  16,777,229; reserve 2,478,190,592 B; start gate 13,958,643,712 B; margin
  2,705,141,760 B; no PG/build/launch process.

## 7. Preservation

- `SEAL-R17J.json` (16/16, 5,584 B,
  `a104eb17f997539f4cab2aff19a002587f6d4fea8f2da7175a3ba363d004b835`,
  mtime 2026-11-17 20:53), `SEAL-R18B.json` (16/16, 5,575 B,
  `07ce06853c0f220cb25cb5114ee9c3d40b129ca318a134d2496e44393dc54994`,
  mtime 2026-11-18 15:19), and `SEAL-R18C.json` (16/16, 5,575 B,
  `6cba17b388656f676ca491407e3062715b569c49c14cd6d360ee95ac44757151`,
  matching the r18c review, mtime 15:48) are intact.
- r18c `run-01`: 28,675 files / 4,583,117,703 B, maximum mtime 17:10:48
  (before the rebuild). `input-log` and `a4-server-log.txt` are both 5,945 B /
  `8ce5e711c4ef76f604e3f83a3595903700e08194d808b7f3fbae72e7578d847f`;
  `owner/launcher-failure.json` is 524 B /
  `4b78a804cb6d14acd6ab9cc69a9085175748902836223b7f7453fe1491a72fa2`;
  `guardian/launcher-failure.json` is 68 B /
  `f4c3f8c6a1bd75f711188c308bda93ef76b99cb4399e72518f7f2d43dc7733f3`.
  r18c's `ROOT-RELEASE.json` (2,900 B /
  `34a6bb44d7ee03a7021af8b79172ce7b54dcc032c7b9d7137334fafd52f35cad`,
  mtime 16:01) and `preflight-01` are also intact.
- References unchanged: `W2AB-run_a4.txt` 1,569 B / `486c5d97…`,
  `W2AB-run_prior.txt` 1,550 B / `03fb5224…`,
  `R4-A4-EXPECTED-INVERSE-v2.txt` 1,525 B / `6ec44b98…`;
  `v25-m1-b1-w1r-20261114-01/SOURCE-PINS.json` 1,929 B /
  `6e345b3c0452e7e28420b8226ea54fc53a409c54a06ff7a4ca742b436baad134`,
  including the regression row; r18c review JSON 58,053 B /
  `d933118849ce01e192ae8b1df1419bd51909e12830dd7a892a8ffb38f86b8e23`
  and MD 12,439 B /
  `50ac70f83e5f16f8f825866e829bfda72cfea27886fc403d502aca2de238a1a6`;
  r18c failure record 4,409 B /
  `b025f2ac899008a44ca9f595150af48b094d401764d68d70c8c437133da1d0a5`.
- The first r18d review (FAIL) is preserved: MD 16,314 B /
  `4dd5e201a15ca03991c5a35547466f9071d4b26c8d57bbb1a98f486875e4b4e9`,
  JSON 40,654 B.
- The first r18d build's lane/qualification were deleted by their author
  before launch and are not preserved; the first review's hashes are the only
  record (N06).

## 8. Non-blocking discrepancies

- **N01 — stale investigation doc.** In
  `docs/investigations/v25-m1-b1-r18d-a4-source-control-order-fix-2026-11-18.md`,
  §3 still names the first build's aggregate `c2e9c645…` (line 80) and capture
  `ac5bfd28…` (line 86); §4's "Preflight construction note (first build)"
  describes deleted `preflight-01`/`02`/`03` directories, and its "15 package
  files" count is one short of the 16 sealed members. §4's "Current build"
  block and §5 are otherwise accurate (new aggregate, 12 Q files, capture
  `da4702f1…`, spec `be1fbfdc…`, upstream `fb028c4d…`, lane/owner-home
  facts). Documentation-only; the lane and seals are unaffected.
- **N02 — controller command recipe.** The brief's exact command uses a
  relative evidence directory (argparse rejects it) and omits the three UV
  keys its child-environment whitelist reads (`KeyError: UV_OFFLINE`). With an
  absolute directory and those keys the controller is green; both failures are
  pre-child and do not touch lane state.
- **N03 — retry label suffix.** The spec's `campaign_retry_of` carries an
  explanatory suffix after the exact retry target; the canonical
  `R18D-DELTA`/`ROOT-ADOPTION` values are the bare
  `r18c-full1-release-01/run-01`. No path ambiguity.
- **N04 — inherited root acceptance labels.** `ROOT-CANDIDATE-RELEASE.json`,
  `UPSTREAM-INPUTS.json` and `LANE-RELEASE-FIELD-CONTRACT.json` carry
  `independent_acceptance`/`current_controls_independently_accepted: true`
  from the r17/r18 lineage. They were written before this review and do not
  constitute this review's acceptance; they are sealed inputs, not findings.
- **N05 — builder print typo.** `BUILD-R18D-QUAL.py`'s final print says
  `count=751`; every produced record says 752 and the on-disk source has 752
  rows. Build-log cosmetics only.
- **N06 — deleted first build.** The first r18d build's lane and qualification
  are not preserved (author-deleted pre-launch, disclosed). This limits direct
  byte-diffability against that build; the first review's JSON/MD preserve its
  hashes and the r18b-relative delta is exact.
- **N07 — `writer_active` strictness.** The preflight treats an active E11
  writer as a dirty entry limb, while the frozen writer would taint and then
  reject a nested writer. This is a stricter idle-point observation, not a
  weaker control; it cannot admit a state the guard rejects.

## 9. Verdict

**PASS.** The two prior blockers are resolved: the bounded equivalence
controller returns
`PASS_BOUNDED_NON_PG_SOURCE_CONTROLS_QUALIFICATION` with all three assembly
modes exact, `pg_executed=false`; and the rebuilt lane is genuinely unprepared
(no `run-01`, no `preflight-*`, no `ROOT-RELEASE.json`). The source delta is
exactly as declared and independently re-hashed; the pinned adapter and the
W2AB/W1R references are byte-intact; the production `copy_source` path is the
only one exercised; the preflight is read-only and the frozen guard remains
authoritative; the seal, manifest, static pins, acceptance inputs and
qualification are internally consistent; and the consumed r17j/r18b/r18c
evidence is preserved. The remaining items are documentation/recipe
discrepancies and do not block admission. This verdict is not a launch
authorization and not business acceptance.
