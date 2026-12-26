# V25 M1 B1 r17d durable addendum independent review — 2026-11-16

## Supplemental root-adjudicated verdict

**SUPPLEMENTAL ROOT-ADJUDICATED VERDICT: `ACCEPTED`**

**blocking: []**

Root authoritatively corrected the two overbroad predicates in the original review brief. Both corrected predicates were independently recomputed and pass. The original `REJECTED` verdict was therefore a **contract-wording correction, not a package defect**. It is superseded by this supplemental verdict; the original record remains below for auditability.

| Corrected predicate | Independent supplemental result |
|---|---|
| P3→current has exactly three changes: the previously accepted 4 GiB `m1_b1_process.py`, plus `m1_b1_outer.py` and `m1_reference_os.py`; r17d adds exactly the latter two over accepted r17 | PASS. Fresh manifest expansion gives 750 rows and aggregate `23eab867062dc31c0ae1f0f49d90acf4dd718b50ef2db76931506aca18ab645d`. Added=0, removed=0, changed=3 against P3 and changed=2 against accepted r17. No fourth source file differs. |
| Closure v2 remains unchanged | PASS. v=2, 112 rows, every row rehashed to the current durable file, mismatch=0, no pgembed source rows; document remains 21916 B / `6b6ffa824d29d405893db612c33dd883e87ea7986e3ff6f57756992005ab5a03`. |
| Complete helper reference scope is the offline sealer plus the two historical offline builders; neither builder is production-reachable | PASS. Inventory contains `SEAL-R17.py` (offline backup reader), `RUN-CONTROLS.py:19`, and `qualification/BUILD-QUALIFICATION.py:22`. Exact helper references remain limited to the two builders. Zero references to either builder, the helper, backup, or session tokens occur in any live lane file or `v25/harness/*`. All six lane PREPARE/ROOT-OWNED-VALIDATION entry points were checked; neither builder is in a production lane call graph. |

Supplemental commands, both from the worktree with bytecode writing disabled:

| ID | Command / operation | Exit | Result |
|---|---|---:|---|
| C15 | `PYTHONDONTWRITEBYTECODE=1 python3 -B - <<'PY'` — fresh source enumeration, canonical aggregate, exact P3/r17 deltas, and full closure-v2 rehash | 0 | `PASS_SUPPLEMENTAL_SOURCE_PREDICATE`; 750 rows; three P3 deltas; two additional r17d deltas; closure 112/mismatch 0 |
| C16 | `PYTHONDONTWRITEBYTECODE=1 python3 -B - <<'PY'` — AST helper inventory, sealer classification, and live-lane/harness production call-graph token scan | 0 | `PASS_SUPPLEMENTAL_RESTORE_CALL_GRAPH_PREDICATE`; production hits=[]; helper unreachable |

All other independently passing facts and pins in the original review remain unchanged, including the 33,592-row index with mismatch=0/missing=0, consumer old/new pins, commit identities, no-action evidence, reseal history, and 40-live/six-forward scope discipline. The candidate JSON remains unsigned with `accepted=false` and `root_acceptance=false`.

No production, PREPARE, launch, PG, provider, carrier, launchd, Git mutation, package edit, pgembed edit, or venv edit was performed. `SEAL-R17D.py`, `VERIFY-R17D.py`, and `WRITE-R17D-RECEIPT.py` were not executed. Only this review and its candidate JSON were updated.

---

## Original review record — superseded contract wording

**Original verdict: `REJECTED` (superseded by the supplemental root-adjudicated verdict above).**

**Original blocking, now cleared by root adjudication:**

1. `R17D-REVIEW-SOURCE-BASELINE-01` — the original brief said that only `m1_b1_outer.py` and `m1_reference_os.py` differed against P3. The actual three-file P3 delta includes the previously accepted `m1_b1_process.py`; the two-file statement applies only to the additional r17→r17d delta.
2. `R17D-REVIEW-RESTORE-REFERENCES-01` — the original brief said only the offline sealer referenced the helper. The complete inventory also includes `RUN-CONTROLS.py:19` and `qualification/BUILD-QUALIFICATION.py:22`, both historical offline builders outside the production call graph.

The original `REJECTED` applied the literal all-must-pass instruction to those overbroad statements. It did not identify a defect in the lane-root repair or package bytes. The checklist and evidence below are preserved as the original audit record; rows 3 and 5 describe the superseded wording, not current blockers.

## Original checklist (superseded contract wording)

| # | Result | Independent finding |
|---:|---|---|
| 1 | PASS | Old/new consumer pins match. Reapplying the two intended textual replacements to the old bytes exactly reconstructs the new bytes; no other semantic change exists. Real `runpy` plus `assert_lane_templates()` passes. FULL1/FULL2 resolve to `r17-wi3-rss4gib-01/lanes/{full1,full2}`. `r17d-release-01/lanes` does not exist. |
| 2 | PASS | Final index has 33,592 unique rows; full size/SHA-256/mode rehash gives mismatch=0, missing=0, duplicates=0. Consumer is the new pin. Both post-seal tools are absent from the index. Index/seal/stage/final-verify/handoff/static-verification pins agree. |
| 3 | **FAIL** | Closure v2 itself passes: v=2, 112 rows, every durable file matches, zero pgembed/external-editable rows, and both real guards pass. The source-baseline subassertion fails as written: three files differ from original P3, not two. Only the additional r17→r17d delta is exactly two files. |
| 4 | PASS | pgembed HEAD is `c4ccb135591001e8d08a9a119196e1f556863b4b`; scoped status is empty. The four formerly swapped files equal `git show HEAD:<path>` and the recorded durable user bytes, not the old transient HEAD copies. pg-agent HEAD is `324ca7396b7f72ce5de8555766162bed618a630f`. |
| 5 | **FAIL** | No PREPARE, ROOT-OWNED-VALIDATION, or `v25/harness/*` reference reaches the helper. No r17b/r17c/r17d Python file references it. However, two historical offline non-sealer builders do, so “only offline sealer” is not an accurate complete inventory. |
| 6 | PASS | No forbidden production object exists in any live lane. Prefix `preflight-01` is intact at 0700 with exactly ten 0600 evidence files and no FROZEN/ROOT-RELEASE/run-01. Forty-seven checked action flags are false; acceptance/authority flags remain false. |
| 7 | PASS | Original 33,592-row index, rejected first reseal at 33,594 rows, and final 33,592-row index are preserved and explained. The first attempt adds exactly the two post-seal tools. Both preservation manifests and every preserved copy rehash correctly. |
| 8 | PASS | All 40 live after-pins and all six forward-repair rows match the preserved pre-lane-root-repair receipt exactly. No lane file changed in the lane-root repair. No Git mutation was performed by this review. |

## Exact recomputed pins

Paths below are relative to the worktree unless absolute. `mode=384` is 0600.

### Consumer

| State | Path | Size | SHA-256 | Mode |
|---|---|---:|---|---:|
| old | `prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17d-superseded-lane-root-01/PRODUCTION-CONSUMER.py` | 11379 | `b6a7de500f282ad9eb9b1796a680ced38f10a8a1c3950d6351212eaa2fdd1ac9` | 384 |
| new | `prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17d-release-01/PRODUCTION-CONSUMER.py` | 11534 | `62be8d55c255be66ef0ce84133dbca348972088daa8ddd44bccfb2615bd161a5` | 384 |

The exact delta is the addition of `LIVE = HERE.parent / 'r17-wi3-rss4gib-01'`, its live-root comment and `require(LIVE.is_dir(), 'live_lane_root')`, plus replacement of the lane base from `HERE / 'lanes' / lane` to `LIVE / 'lanes' / lane`. `assert_lane_templates()` returned all seven capture pins and did not call PREPARE.

### Index and downstream artifacts

All paths in this table are under `prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17d-release-01/`.

| Artifact | Size | SHA-256 | Mode |
|---|---:|---|---:|
| `REVIEWABLE-STATIC-INDEX.json` | 12649924 | `da8e3cd9958ba5efefc1206987b6c36f4d5a1abb14b36de3bf81fe60190e24a3` | 384 |
| `FINAL-CAPACITY-SEAL.json` | 9071 | `260b93d07fd450bd0a3ec1a2753b6ab012beed94cf08a19a95d933dadddfdf49` | 384 |
| `STAGE-RESULT.json` | 16970 | `880edcab0cd0977060b0d7f9961b0e706ea6ce0e6a36b8549bc80d1145e261c1` | 384 |
| `FINAL-VERIFY-RECEIPT.json` | 5574 | `a4f1b270f35ecdc84948ceac24393455ce6441c2c6c2325584270581966817a5` | 384 |
| `HANDOFF-R17.json` | 12625843 | `a49b3d7e51c6407fc6bcb9d5a6b062203785adee6af4ea3f375f4c68f95726e7` | 384 |
| `HANDOFF-R17.md` | 5892 | `419ef0d1cd6126e6cbfb18095144d0d3df5d41a151ce4fff13e30860d777087d` | 384 |
| `R17D-STATIC-VERIFICATION.json` | 12087 | `84d01a1155e7ada83570e16a76d86d5f7b8bde63cd0cfbcb20e7f0282e2665c9` | 384 |
| `R17D-RERENDER-RECEIPT.json` | 930335 | `d0cdf8dbecd9898c270d083d7e91f20ffd2df0943aaf6cb609446786ec6b7d2c` | 384 |
| `R17D-RERENDER-RECEIPT.md` | 14593 | `62fa16c145b25642b2ecc9e6121a5814b5564618457eebde9a132d5ecb570b67` | 384 |
| `FREE-SPACE-FINAL.json` | 310 | `d16b58ed7e894801ca8e6817bccb1d4b21ee0ede283e4366365852e5d3b59892` | 384 |

Independent cross-pin assertions passed for `seal.index`; `stage.index` and `stage.seal`; `final.index`, `final.seal`, and `final.stage`; all four corresponding `handoff.artifacts` pins; `handoff.files == index.files`; and all six `R17D-STATIC-VERIFICATION.index_pins`. The shared source aggregate is `23eab867062dc31c0ae1f0f49d90acf4dd718b50ef2db76931506aca18ab645d`. `VERIFY-R17D.py` and `WRITE-R17D-RECEIPT.py` have zero index rows.

### Closure and source identity

`qualification/PYTHON-CLOSURE-R17.json`: 21916 bytes, SHA-256 `6b6ffa824d29d405893db612c33dd883e87ea7986e3ff6f57756992005ab5a03`, mode 384, format `v25-b1-full-python-closure`, v=2.

- Rows=112, unique=112, mismatch=0, missing=0, duplicates=0.
- Rows under `/Users/wxl/Projects/pgembed/src/`=0; rows outside the pinned Python base and venv roots=0.
- Executing the real `FULL_SUPPORT` from `v25/harness/m1_b1_outer.py` under `/Users/wxl/Projects/pg-agent/.venv/bin/python -I -B` produced `closure_read=112` and passed `runtime_identity`.
- Injecting `sys.modules['pgembed']` then calling the real `runtime_identity` raised exactly `b1_full_forbidden_module`.
- `external_tree_pin` and `forbidden_module` guards are therefore both present and behaviorally exercised.

`qualification/CANDIDATE-SOURCE.json`: 95888 bytes, SHA-256 `c6bb71b314916544e70cccabada89793547bb5faaa060ac72c9d331e8b06100c`, mode 384. Independent manifest expansion and canonical-row hashing recomputed 750 rows and aggregate `23eab867062dc31c0ae1f0f49d90acf4dd718b50ef2db76931506aca18ab645d`.

| Comparison | Added | Removed | Changed |
|---|---:|---:|---|
| current vs accepted r17 source `8ce4b7506b80eb421efe548dd39840797e322e6af6d2b7573a58457923495858` | 0 | 0 | `m1_b1_outer.py`, `m1_reference_os.py` |
| current vs original P3 source `755b8a9456b1bdca20553d296d77752695ff321ddbe5aa6e85806b81a37fa5dd` | 0 | 0 | `m1_b1_outer.py`, `m1_b1_process.py`, `m1_reference_os.py` |

The P3→current rows are:

| Path | P3 size/SHA-256 | Current size/SHA-256 |
|---|---|---|
| `v25/harness/m1_b1_outer.py` | 59376 / `d714d66db96b71f9a7a9d11cec744a3fa08770071c4e66b99e436fabc4dc9af1` | 59615 / `743be9d2e9ecb2ec3518dfa78ec4b91cb4d3267df97ae438c45b6eac57d45e94` |
| `v25/harness/m1_b1_process.py` | 38857 / `63534dcfd4ff79d8ce82760753d42453bc353e91def224a9118824e480676ff4` | 38857 / `da404c257000857dec4f6ec8e20134ae570de789bea89ee06e991b56c4c783f1` |
| `v25/harness/m1_reference_os.py` | 3056 / `a85deb9267fcca376289c2a0f0785f245f710c1b1cfbce8d642db7e49f04d7dc` | 3289 / `ef967bb9e915c854598d54d9eee72b37b5f708e5186ae0e5bedb9dd62965c5d5` |

The root r17 static acceptance explicitly records the process-only 4 GiB delta against P3. This proves why the two-file statement must be scoped to the new r17d delta; it does not make the literal original-P3 assertion true.

### Commit identity

- pgembed HEAD: `c4ccb135591001e8d08a9a119196e1f556863b4b`.
- `git --no-optional-locks -C /Users/wxl/Projects/pgembed status --porcelain=v1 --untracked-files=all -- src/pgembed`: empty, exit 0.
- pg-agent HEAD: `324ca7396b7f72ce5de8555766162bed618a630f`; branch `v25/m1-b1-closeout-2026-11-15`.

The four pgembed working-tree files exactly equal their HEAD objects and the durable `user_files` records, and differ from the preserved transient `195f2f269f07d18a01152f63b2fadb16aace7e32` copies:

| Path | Size | SHA-256 |
|---|---:|---|
| `src/pgembed/__init__.py` | 10861 | `36fd7afd621d81b9f2dc58882c2095174f3fd418700e44994801b12d074f732e` |
| `src/pgembed/_bundle_metadata.py` | 18052 | `d7b98105f217fc4badffa967a198b0ddf02046367e732c8ad7fe298a2e303baf` |
| `src/pgembed/base.py` | 9403 | `26d418b0d4574ec661d1a510a132d1183b97d6e40af56cc8ff035d81fdde5259` |
| `src/pgembed/errors.py` | 3570 | `01637b373d5abe6edfb2df6eeb027e368afa697ff78898568d25aa9623505d29` |

Closure v2 contains no pgembed Python rows, so these four files are no longer closure overpins. They were checked to establish that the formerly transient identity is not being reused. The pg-agent campaign harness files are untracked at the baseline HEAD (`??` for all three paths); this review does not falsely claim those campaign files are present in or pinned to commit `324ca739…`.

### Restore-helper reachability

Independent AST/string inventory over r17, r17b, r17c, r17d, and `v25/harness` Python files found exactly two `PGEMBED-RESTORE` reference sites:

- `r17-wi3-rss4gib-01/RUN-CONTROLS.py:19`: `runpy.run_path(str(HERE / 'PGEMBED-RESTORE.py'))`.
- `r17-wi3-rss4gib-01/qualification/BUILD-QUALIFICATION.py:22`: `runpy.run_path(str(R17 / 'PGEMBED-RESTORE.py'))`.

Zero references occur in any lane PREPARE/ROOT-OWNED-VALIDATION or `v25/harness/*`; zero occur in r17b/r17c/r17d Python. The r17 sealer reads backup manifest/user copies at `SEAL-R17.py:171-180`; the r17d sealer reports `restore_helper_called=False` at `SEAL-R17D.py:329-332`. Thus the production stop condition is not triggered, but the narrower only-sealer inventory claimed by the review requirement is factually false.

### No-action and preflight evidence

Recursive checks under prefix/full1/full2 found no `FROZEN.json`, `run-01`, `preflight-02`, `carrier-01`, `I12-CALLER.lock`, `ROOT-RELEASE.json`, or `LAUNCH-INTENT.json`. No `__pycache__` exists in the release, preservation sibling, or live lane trees after this review.

`lanes/prefix/preflight-01` remains mode 0700 with exactly these ten mode-0600 files:

| File | Size | SHA-256 |
|---|---:|---|
| `ARGV-SCANNER-PREFLIGHT.json` | 100442 | `ddc5009573dc8389b5e272e23dabd1b5c04f52b45715e779f5e34c81a9c6ff19` |
| `GIT-BEFORE.json` | 330 | `8f428e18d9b9dbda7d7fca5c49429e4d8a4c5c4eec9430dac66d15c7e831670b` |
| `GIT-BEFORE.porcelain.raw` | 121524 | `2596c6be0710d72354356059b9d973823ce81015e4a66ba4b9f0f98e0dc1075f` |
| `OS-GUARD-PREFLIGHT.json` | 311 | `83fd1adcb7a58d3d260a705a1d2fa0381e18f67f41aeff2aca51a44820c99856` |
| `PREFLIGHT-PROCESS-IDENTITY.json` | 78 | `8c380814cff0c7f8a8859759906bf2d275c93de933e49317c8400d4e1640816f` |
| `PREPARED-CACHE-BEFORE.json` | 294161 | `b37ec985d2d3ab080d4c3710dc442d7c6d2065b9cd112cc1197f085d66d7d9fc` |
| `PROCESSES-BEFORE.raw` | 65756 | `3de02f56dbb5501fdf8520a63cd6a47a80e2f146062fcf9d2736b2d8fb738458` |
| `PROCESSES-BEFORE.stderr` | 0 | `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855` |
| `TOOLS-BEFORE.json` | 2451 | `26f5d0ac91cacc4a687738a13f609028596019ee5a0312db62304628193cf58e` |
| `UPSTREAM-ACCEPTANCES.json` | 1782 | `551faa4131b877aba62f835e7c1f537b1c4ea1d445d591c863ca04851d319493` |

Across index/seal/stage/final-verify/static-verification/rerender/handoff, 47 present action flags for prepare/launch/PG/provider/carrier/launchd/run/preflight-02/FROZEN/Git were checked false. `production_authorized`, independent/root acceptance, B1 acceptance, and M1 completion remain false where present.

### Reseal history and preservation

| Manifest | Rows verified | Size | SHA-256 |
|---|---:|---:|---|
| `r17d-superseded-lane-root-01/MANIFEST.json` | consumer old/new | 1513 | `3e7e2bd1a6076e0eb9bbc3c0c1d8de2cc5e655d5f98a1e0de52357450ab6ff83` |
| `pre-reseal/MANIFEST.json` | 10 files | 6071 | `e20d50f22bf4ebd95e6ead079b988288f0b73f454cca7ca65fb0607bfb5f4c78` |
| `pre-reseal-02/MANIFEST.json` | 7 files + 2 restored tools | 6624 | `4bb8e487cb6f0e682264c46e1ae27eece644033028b95ae4bd7865db10d8da74` |

- Original index: 33,592 rows.
- First reseal: 33,594 rows; exactly `VERIFY-R17D.py` and `WRITE-R17D-RECEIPT.py` added, no rows removed.
- Final index: 33,592 rows; exactly those two rows removed relative to the first attempt.
- First→final common-row difference: only the dynamic `FREE-SPACE-FINAL.json` observation.
- Original→final common-row differences: only the consumer and that free-space observation.
- Both restored audit tools match their recorded pins and are absent from the final index.

### Scope discipline

The final rerender receipt’s 40 file rows are byte-for-byte the same JSON rows as in the preserved pre-lane-root-repair receipt. Every current live after-pin, preserved before-pin, and initial-apply pin rehashes exactly. The static verification’s production-lane pins are likewise unchanged from pre-repair.

Six rows carry `consumer_path_repair`: full1/full2 `PREPARE.py`, `ROOT-OWNED-VALIDATION.py`, and `ROOT-OWNER-LAUNCH.json`. The other 34 live rows have initial-apply content equal to final content. Changed-path counts remain prefix=12, full1=14, full2=14; flagged semantic changes=[].

## Commands and actual exit codes

All inline Python commands ran from the worktree with `PYTHONDONTWRITEBYTECODE=1`; `PY` denotes an independent read-only here-doc implementing the named assertions, not a saved package script.

| ID | Command / operation | Exit | Result |
|---|---|---:|---|
| C01 | `python3 -B - <<'PY'` — exact old-byte transformation, pins, `runpy`, `assert_lane_templates`, lane resolution, old-lanes absence | 0 | `PASS_INDEPENDENT_CONSUMER` |
| C02 | `python3 -B - <<'PY'` — rehash all index rows and cross-check seal/stage/final/handoff/static pins | 0 | 33592 rows; mismatch=0; missing=0; duplicates=0 |
| C03 | `python3 -B - <<'PY'` — rehash every closure row and classify external paths | 0 | v2/112; mismatch=0; missing=0; pgembed rows=0 |
| C04 | `/Users/wxl/Projects/pg-agent/.venv/bin/python -I -B - <<'PY'` — execute real `FULL_SUPPORT`, closure/runtime guards, injected pgembed negative | 0 | `b1_full_forbidden_module` observed |
| C05 | `python3 -B - <<'PY'` — independent manifest expansion, 750-row canonical aggregate, r17/P3 comparisons | 0 | aggregate matched; two new vs r17; **three vs P3** |
| C06 | `git --no-optional-locks -C /Users/wxl/Projects/pgembed rev-parse HEAD` and scoped `status --porcelain=v1 --untracked-files=all -- src/pgembed` | 0 | full HEAD matched; status empty |
| C07 | `python3 -B - <<'PY'` — compare four pgembed files to `git show HEAD:path` and durable/transient manifest rows | 0 | HEAD/durable match; transient old-HEAD mismatch |
| C08 | `git --no-optional-locks rev-parse HEAD`, `branch --show-current`, and scoped source `status --porcelain=v1 --untracked-files=all` | 0 | HEAD/branch matched; three campaign sources shown `??` |
| C09 | `python3 -B - <<'PY'` — AST/string helper-reference inventory and production-entry scan | 0 | production refs=0; two offline non-sealer refs |
| C10 | `python3 -B - <<'PY'` — recursive forbidden lane-object scan and preflight-01 file/mode/hash inventory | 0 | forbidden hits=0; ten preflight files intact |
| C11 | `python3 -B - <<'PY'` — no-action flag assertions across seven artifacts | 0 | 47 flags false |
| C12 | `python3 -B - <<'PY'` — content-aware 40-live/six-forward comparison to preserved pre-repair receipt | 0 | all live and preserved pins matched |
| C13 | `python3 -B - <<'PY'` — manifests, both reseal indices, tool restoration, dynamic free-space exception | 0 | 33592→33594→33592 history verified |
| C14 | `python3 -B - <<'PY'` — post-review `__pycache__` scan | 0 | no hits |

Reviewer-script corrections, not package failures: an early combined Git probe exited 1 because it incorrectly assumed the untracked campaign harness files existed in pg-agent’s baseline HEAD; C08 established their actual status. A mistyped Git option probe exited 129 and was rerun as C08. Initial scope/reseal assertions exited 1 because they compared paths rather than content and omitted the indexed dynamic free-space observation; C12/C13 are the corrected, stricter content-aware checks. No failing assertion was converted into a passing package claim.

## Acceptance boundary

The current result is the supplemental root-adjudicated `ACCEPTED` with `blocking: []`, based on fresh C15/C16 recomputation under root’s corrected predicates. The original rejection and its two blockers are historical contract-wording findings, not current package blockers.

The candidate JSON is still not acceptance and deliberately keeps `accepted=false` and `root_acceptance=false`. Root must sign the separate real JSON if it elects to proceed. No package, historical evidence, pgembed, venv, or Git bytes were changed by either review pass.
