# v25 M1 B1 I1 implementation receipt — finite P controls

**Date:** 2026-11-13  
**Scope:** I1 / DP0–DP1 final verification and delivery, from the preserved implementation.  
**Status:** I1 implementation delivered for root review. **B1 remains UNVERIFIED; M1 remains INCOMPLETE.** All runs below are finite, offline controls. No production prefix/FULL/build/PG/provider/guardian was started; no R4, candidate source-finalization, Q, or ref-content/commit update was performed. One superseded readiness attempt (03) invoked `git write-tree`; it returned the existing HEAD tree and made no ref-content change. Final readiness attempt-04 uses no `write-tree`. Read-only Git commands may refresh the index stat cache; the raw drift is recorded below.

## 1. Checkout, refs, and staging

- Physical checkout: `/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d`
- Branch: `v25/m0-baseline`
- HEAD: `324ca7396b7f72ce5de8555766162bed618a630f`
- Final readiness probe: `readiness-attempt-04`. It uses only read-only ref/index queries (`git branch --show-current`, `git rev-parse`, `git diff --cached --name-only`). It does **not** use `git write-tree`.
- `git diff --cached --name-only` is empty. HEAD tree is `52b7227f1ef05466cc12e91ce99c6ad73da0c968`.
- Raw Git index bytes are `1a03bfb5a1b8c1b4db889bd883cff56b2dd79f9983ee7452c7aace7b76fc29da`; DP0 recorded `99fb8762667a193c5b9d674a79fab60a9c45b7f587fb6e6691ce43f367fe0438`. `index_raw_matches_dp0=false`. This is stat-cache drift from read-only Git commands, not a staged change. No path is staged.
- No upstream is configured for this branch. No commit, push, add, checkout, reset, or branch/ref content update was performed. Read-only Git commands may refresh the index stat cache; the raw drift is recorded above. The only object-writing-capable command used was `git write-tree` in superseded readiness attempt-03; it returned the existing HEAD tree.
- Four pre-existing tracked documentation modifications remain (three files under `docs/` plus `v25/README.md`); they are outside I1 and were not edited. The three I1 source/test files are untracked in this baseline worktree. This is the baseline's actual state, not a claim that they are staged.

## 2. Source and obligation migration

The final I1 source is exactly these three files:

| Path | Size | SHA-256 | Lines |
|---|---:|---|---:|
| `v25/harness/m1_b1_regression.py` | 26827 | `561a095747a79cd8c6b4b97a3ce47f7688d93003260a531d70ce83b487e9b590` | 565 |
| `v25/tests/test_b1_prior_glue_controls.py` | 25693 | `7dc1608ced6cac24ba2c2f8d349f2fa1b8eebf3cf55335a09c661db86c270892` | 478 |
| `v25/tests/test_b1_prior_lifetime_controls.py` | 28815 | `20fc0ed03152c48c330b36541ebcce288148b2504b6003130c28106636c353f3` | 490 |

The pre-existing glue test is `18596 B` / `4b5f4b6da47cc8c5480edf80242a926851a035c6519d10eba1c86358eb74edf7`. **It is not in frozen689.**

`run_prior`, `run_a4`, and `_request_bytes_equal` are byte-identical to DP0:

| Function | Size | SHA-256 |
|---|---:|---|
| `run_prior` | 1550 | `03fb5224ecf4e6194be51f77357e9aceb9edee2c36f68c2950dfab4c41935568` |
| `run_a4` | 1569 | `486c5d973e6a6960844c4005a33d8880f9e60b23c9cc04dfc90899609d0252d2` |
| `_request_bytes_equal` | 713 | `564593d46c7434246a0273b6ee5f6fd4cb47ee17ed45535269450b541863929b` |

Current source identity:

- 750 manifest files; aggregate `bb0b6bbcc43b3e564c263f19d56b29131f66af0a0d9652135dd4ff0b7d6ffb31`.
- Changed vs DP0: exactly `v25/harness/m1_b1_regression.py` and `v25/tests/test_b1_prior_glue_controls.py`.
- Added: exactly `v25/tests/test_b1_prior_lifetime_controls.py`.
- Removed: none.
- Frozen691 minus `canonical.rs`/`lib.rs` = 689 files, all exact. `canonical.rs` is insert-only 51,281→63,381 (+302 lines); `lib.rs` is insert-only 530→627 (+5 lines).
- Import closure: exit 0, 46 loaded modules, same aggregate/count, Python `/Users/wxl/Projects/pg-agent/.venv/bin/python` 3.12.11.

### Old-test obligation migration

The old glue control is not discarded or weakened:

- The static control reconstructs the exact expected transform from the frozen original `run_regressions` source, not from the current target: 31 original statements, 8 insertion anchors, `inverse_exact=true`, `direct_helper_frames=1`.
- The W1 import (`prepare`/`compare`/`LOCK_CASES` and the original verifier) is preserved.
- The dynamic matrix has 10 modes: the original 8 (`positive`, `unknown`, `duplicate`, `missing`, `negative-wrong`, `command-failure`, `reconstruction-bytes`, `reconstruction-mismatch`) plus `spill-pin-failure` and `request-pin-failure`.
- The old 8 A2 comparator controls and 9 `_request_bytes_equal` blocks are retained. `ObservedStore` forwards `poisoned`; the added negative modes require the real store to be poisoned and retained, with no A3 producer started and `forbidden.json` rejected.
- The 762-case A3 fixture path is exercised in T07; production module dictionaries are checked unchanged after every private-namespace run.

No old-test obligation was removed. The new lifetime test adds T01–T05/T07 coverage; it does not replace the migrated glue test.

## 3. Exact control records

`cwd` is the physical checkout for every record. `$PY=/Users/wxl/Projects/pg-agent/.venv/bin/python`; `$I1=<checkout>/prompt-exports/v25-m1-b1-i1-p-20261113-01`.

**E1 clean environment (LIFETIME, GLUE, SUPPLEMENTAL, READINESS, W1):**

```text
HOME=/Users/wxl
LANG=en_US.UTF-8
LC_ALL=en_US.UTF-8
PATH=/Users/wxl/.local/bin:/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin
PYTHONDONTWRITEBYTECODE=1
PYTHONHASHSEED=0
TMPDIR=/tmp
UV_NO_ENV_FILE=1
UV_NO_SYNC=1
UV_OFFLINE=1
V24_UI_MODE=fake
XDG_CACHE_HOME=/Users/wxl/.cache
XDG_CONFIG_HOME=/Users/wxl/.config
XDG_DATA_HOME=/Users/wxl/.local/share
```

**E0 clean environment (FULL_SPILL, W2, W3):**

```text
HOME=/Users/wxl
PATH=/Users/wxl/.local/bin:/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin
PYTHONDONTWRITEBYTECODE=1
PYTHONHASHSEED=0
UV_NO_ENV_FILE=1
UV_NO_SYNC=1
UV_OFFLINE=1
V24_UI_MODE=fake
```

No provider/PG key or PG* variable is present in either environment. The exact unexpanded `argv`, `cwd`, environment, limits, and exit records are in `I1-DELIVERY.json` (`records.*.argv`, `.cwd`, `.environment`, `.limits`, `.actual_exit`); the commands below are the rendered forms.

- **LIFETIME** — `$PY -I -B v25/tests/test_b1_prior_lifetime_controls.py --a3-control-reference $I1/a3-control-input.json --a3-control-reference-sha256 92ce0021a9c35f98121b9f397ede94057745b146f06e755d3ac43e55f28f5171 --evidence-dir $I1/lifetime-evidence-06`; E1; exit 0; wall 0.966 s; native maxrss 54,378,496 B; sampled 54,263,808 B.
- **GLUE** — `$PY -I -B v25/tests/test_b1_prior_glue_controls.py --evidence-dir $I1/glue-evidence-06`; E1; exit 0; wall 1.681 s; native 72,515,584 B; sampled 55,099,392 B.
- **FULL_SPILL** — `$PY -I -B v25/tests/test_b1_prior_lifetime_controls.py --full-spill-only --evidence-dir $I1/full-spill-evidence-01`; E0; exit 0; wall 68.046 s; native 2,006,106,112 B; sampled 1,951,334,400 B.
- **SUPPLEMENTAL** — `$PY -I -B $I1/supplemental-controls.py --evidence-dir $I1/supplemental-evidence-03`; E1; exit 0; wall 3.695 s; native 53,821,440 B; sampled 53,805,056 B.
- **READINESS** — `$PY -I -B $I1/readiness.py --evidence-dir $I1/readiness-evidence-04`; E1; exit 0; wall 1.205 s; native 272,220,160 B; sampled 527,876,096 B.
- **W1_COPY** — `$PY -I -B v25/tests/test_b1_a4_copy_adapter.py --python $PY --evidence-dir $I1/w1-copy-evidence-02`; E1; exit 0; wall 1.307 s; native 47,022,080 B; sampled 75,350,016 B.
- **W1_EQUIV** — `$PY -I -B v25/tests/test_b1_a4_source_controls_equivalence.py --python $PY --evidence-dir $I1/w1-equivalence-evidence-03`; E1; exit 0; wall 55.678 s; native 375,111,680 B; sampled 573,161,472 B.
- **W2_CLEANUP** — `$PY -I -B v25/tests/test_b1_joint_repair_controls.py --mode seams --evidence-dir $I1/w2-cleanup-evidence-01`; E0; exit 0; wall 28.224 s; native 35,094,528 B; sampled 67,862,528 B.
- **W3_DIAG** — `$PY -I -B v25/tests/test_b1_diagnostic_controls.py --evidence-dir $I1/w3-diagnostic-evidence-01`; E0; exit 0; wall 0.648 s; native 37,830,656 B; sampled 37,814,272 B.
- **W3_FULL** — `$PY -I -B v25/tests/test_b1_full_entry.py --python-closure $I1/../v25-m1-recovery-full-entry-20261112-01/PROPOSED-PYTHON-CLOSURE.json --python-closure-size 25793 --python-closure-sha256 18d81bf9e61b420482be736e64abb59fdb46edbd077e5c666368c2afa576d4da --evidence-dir $I1/w3-full-entry-evidence-01`; E0; exit 0; wall 2.329 s; native 260,194,304 B; sampled 260,063,232 B.

Result artifacts:

| Record | Result | Size | SHA-256 |
|---|---|---:|---|
| LIFETIME | `lifetime-evidence-06/result.json` | 10111 | `1182554862d511b7d8f55911cf58e2395da9414d2e3b26c45be5d48c07074d68` |
| GLUE | `glue-evidence-06/result.json` | 10799 | `52a7c9a3fb4606dfbabd3c16a99989463b9112ed1b8023e0e3a8802cd04e5c25` |
| FULL_SPILL | `full-spill-evidence-01/full-spill-result.json` | 5559 | `d5a5aeb359d5a34a33e2af76b84001b7a3b166addb26505e733526b9eaebdd38` |
| SUPPLEMENTAL | `supplemental-evidence-03/result.json` | 4015 | `de80cd9f818dc35ee50390d388ff9dc8b9a27c061da3974421bb80fe02665d97` |
| READINESS | `readiness-evidence-04/result.json` | 11954 | `edb84d2828edf3c3c16f8e88bbd463c3e51a682776001ed3dc3b8e727b2fb5f7` |
| W1_COPY | `w1-copy-evidence-02/result.json` | 1880 | `c19211f9e8485257c43fa36152fceaa9bf2cb49d49fa1c52eebb7ba37757ffe6` |
| W1_EQUIV | `w1-equivalence-evidence-03/result.json` | 12392 | `6990189eacea0ace5365905449d864879bf7bb402432da172453ec1c550abaa5` |
| W2_CLEANUP | `w2-cleanup-evidence-01/result.json` | 2895 | `817f5231cc2d470e06652705e76800fef5932f76d6e634dd30ff22c1c057e026` |
| W3_DIAG | `w3-diagnostic-evidence-01/result.json` | 467 | `902cbdf670e9ea74acf558077be8a1456891a7ba3d700ddf71515e34b48fbf71` |
| W3_FULL | `w3-full-entry-evidence-01/result.json` | 1677 | `4e984ec286bd4cd38a27dad3919884a87e207cefbc753c4758fc6536b4bc3ef0` |

## 4. T01–T10 coverage map

| ID | Finite evidence | Observed | Unsupported / UNKNOWN |
|---|---|---|---|
| T01 | LIFETIME T01 (14 rows); FULL_SPILL actual expected audit | Encoder roundtrips for Unicode, negative zero, 2**300 and a 180 KiB scalar; exact-type/key/nonfinite/cycle/depth rejects; 2 encoder exceptions. Actual expected counts: bool 224,816; dict 274,655; int 246,184; list 147,736; str 1,296,460. | No production prefix/PG. No second retained canonical copy of the 158,695,957 B payload; canonical equality is the frozen SHA match. |
| T02 | LIFETIME T02 (32 rows); FULL_SPILL actual scan | 9 raw byte domains, 22 structured/nested-JSON/key cases, explicit/default sentinel. Actual 158,695,957 B passed the original recursive scan and complete read-only mmap regexes. | Production sentinels are empty; non-empty sentinel is small-only. No fixed-window or bounded-context scan is claimed. |
| T03 | LIFETIME T03 (26 modes); FULL_SPILL actual writer | 26 modes cover short write, open/fdopen/partial existing/symlink, zero/write/flush/fsync/close, directory fsync/close, link/unlink/capture/pin/scan/encode/mmap, cancel/memory/base, wrong SHA, poisoned store. Actual 158,695,957 B written, fsynced, mmap-scanned, linked, published, captured and pinned. | Fault injection is small-payload only. Full-spill wrapper test bytes are older than final test bytes; measured producer/spill functions are unchanged (see §5). |
| T04 | LIFETIME T04 (11 modes); FULL_SPILL payload identity | All 11 modes available and rejected: tamper/truncate/append/replacement/chmod/chown/mtime/xattr/ancestor/symlink/read-replacement. Actual payload inode 219,491,428, size/SHA capture match. | No full-size tamper/replacement test. `chown`/xattr are same-owner/platform domains; no cross-uid test. |
| T05 | LIFETIME T05 (23 rows); FULL_SPILL request2 | 9 A2 shape/provenance/order/count cases; 14 A3 document/request/lock/path/query/appends/faults/foreign/external/fixture cases. Actual request2: 224,813 rows, 116,453,488 B, SHA `c9509a4f37cdd898c67767ee1883a9aa09bbd3acb47b9cab90691b5568e9d47e`, unique IDs and pinned sequence. | No actual 762-case A3 producer in full-spill; A3 shape is small-only. No second 224,813 request graph retained. |
| T06 | GLUE dynamic 10 modes | Positive exact W1–W8 event order and all 7 markers. Unknown/duplicate/missing/negative-wrong/command-failure/reconstruction-bytes/reconstruction-mismatch/spill-pin-failure/request-pin-failure also covered. Positive checks no A2/A3 graph at marker boundaries, both mismatch writes before the single require, replay/A3 files cleared in `finally`, and real-store poison forwarding. | Small collaborator probes with exact production code objects; no full 224,813/762 glue. Production-sized order/resource behavior is UNKNOWN. |
| T07 | LIFETIME T07 | Original `a3.compare` returns empty; original `comparator_controls` 19; original `host_required_mutation` with finite Builder; original compile/replay argv; original `finally` clears `a3_files`. Historical host-mutant output pinned as input (287,195 B / SHA `92ce0021a9c35f98121b9f397ede94057745b146f06e755d3ac43e55f28f5171`). | No fresh Rust mutant compile or replay: `fresh_Rust_compile=false`, `fresh_Rust_replay=false`. The small-builder/historical-output limitation remains explicit. |
| T08 | GLUE positive/negative reconstruction | Independent second `prepare_a2`, `compare_a2`, expectations write after object release; reconstruction-bytes/mismatch negatives. `_request_bytes_equal` 9 block/EOF cases and unchanged 713 B function. | No full second 224,813 producer; full-spill performed one original prepare only. Production-sized W8 behavior is UNKNOWN. |
| T09 | SUPPLEMENTAL 14 controls | Positive accepted; 13 negatives rejected: missing pin/marker, reorder, tamper, same-byte replacement, cross-batch, wrong source, wrong scan version, self-pin, poison success, wrong marker, wrong count, extra private file. Reader pins manifest/source/W8 captures, exact private set, marker order/binding, pin schema and canonical metadata. | Actual production P supplemental audit not executed. Partial interrupted run / Q cleanliness is UNKNOWN; the reader never qualifies incomplete runs. |
| T10 | READINESS, W1_COPY, W1_EQUIV, W2_CLEANUP, W3_DIAG, W3_FULL | Readiness: 750 `bb0b6bb...`, exactly 2 changed + 1 added, 689 exact, canonical/lib insert-only 302/5, three function pins, 46-module import closure, no staged paths. W1 copy 28 facts exit 0; W1 equivalence 3 modes exit 0, aggregate `bb0b6bb...`, `whole_live_equivalence=false`. W2 40 seams + 5 real groups exit 0, historical EPERM/ESRCH failure retained. W3 diagnostic 6 outer-parser + 11 receipt rejections exit 0, status `FINITE_DIAGNOSTIC_SEAMS_ONLY`. W3 full-entry F01–F26 exit 0, status `FOCUSED_ONLY`. | No production prefix/FULL; 278/23 and 284 command counts/schema not executed. No R4 or candidate source-finalization. W2/W3 are finite seam/transport controls, not production acceptance. Per-lane unmaterialized reserve and `F_launch` remain UNKNOWN. |

## 5. Full-spill actual evidence

`full-spill-attempt-01` is an actual finite run of the original `prepare_a2` producer, not a copied old artifact:

- Exit 0; count `224813`; size `158695957`; SHA-256 `c5678cef34e7f7094db48014f15d75efae0558855af6c720026dee23295d7849`; payload inode `219491428`; capture match confirmed by independent rehash.
- Request file: 116,453,488 B; SHA `c9509a4f37cdd898c67767ee1883a9aa09bbd3acb47b9cab90691b5568e9d47e`; inode `219491255`.
- Stages: prepare 36.715 s; verify 1.063 s; spill and pin 22.418 s; restore 5.274 s; total 67.730852916 s. Native maxrss 2,006,106,112 B; sampled 1,951,334,400 B.
- Status: `PASS_FULL_ORIGINAL_PREPARE_SPILL_CONTROL_ONLY`. No prefix/FULL/PG/provider was executed.

Measured producer/verifier source:

| Path | SHA-256 |
|---|---|
| `v25/harness/m1_a2_contracts.py` | `055afe49ecd95dff1e6611d3e932d5c897b3072692ac541b15e8c197b3d3ba73` |
| `v25/tests/test_m1_a3_journal.py` | `d82d2af840431549bf599f739ad46183e095f4e5176b5bad6ad45aa5ef514e84` |
| `v25/harness/common.py` | `15187fda5d86b7503ef3d6d8f587ba28a5df22eccb43aa5ea5217c3883d3dcf6` |

**Wrapper note (not rebased):** attempt-01's launch pinned the lifetime test at `20791 B` / `026be34060cb33892672c668dd6b079cb93d16d0b40ad13972d750bf5154b334`; the final test is `28815 B` / `20fc0ed03152c48c330b36541ebcce288148b2504b6003130c28106636c353f3`. The measured original `prepare_a2` producer and the P spill/pin functions are unchanged (`m1_b1_regression.py` `26827 B` / `561a0957...`). The receipt is preserved as an actual run and is not represented as a run of the final wrapper bytes.

This is a finite control only. It does not grant prefix/FULL/resource qualification or production launch authorization.

## 6. Supplemental reader, recipe, and controls

- Reader: `supplemental-reader.py`, 12,219 B, SHA `b3ca311b769f0344506f93a5e7d96bddfd1d1edc3db5084a286c4dab1ad9bc67`.
- Control/recipe builder: `supplemental-controls.py`, 4,871 B, SHA `115f4b42e568599a125783a8b95e1b1f5b44b4c12553013870d1315e9138c932`.
- Positive recipe: `supplemental-evidence-03/positive-recipe.json`; result status `PASS_T09_SUPPLEMENTAL_CONTROLS_ONLY`; 14 controls: 1 accepted, 13 rejected.
- Positive status: `PASS_COMPLETED_P_SUPPLEMENTAL_ONLY`; `Q_eligible=false`; `original_seal_coverage=false`; `production_acceptance=false`.
- Partial interruption / Q cleanliness: `UNKNOWN`. The reader is a finite independent reimplementation; it does not qualify an actual production P run.

## 7. W1/W2/W3 finite controls

- **W1 copy:** status `PASS_COPY_SEAM_ONLY`; 28 facts CA01–CA28; exit 0.
- **W1 equivalence:** status `PASS_BOUNDED_NON_PG_SOURCE_CONTROLS_QUALIFICATION`; 3 assembly modes; source aggregate `bb0b6bb...`; `whole_live_equivalence=false`; exit 0. This is bounded source-control qualification, not whole-live equivalence.
- **W2 cleanup:** status `W2C_FINITE_CONTROLS_ONLY`; 40 seams + 5 real groups; actual arg1 zombie/API observer true; exit 0. Historical EPERM/ESRCH failure is retained (`EPERM_ESRCH_reappear_historical_failure`); no platform-reproduction claim is made. `b1_acceptance=false`, `business_pass=false`.
- **W3 diagnostic:** status `FINITE_DIAGNOSTIC_SEAMS_ONLY`; 6 outer-parser cases + 11 receipt rejections; exit 0.
- **W3 full-entry:** status `FOCUSED_ONLY`; 23 original + 3 diagnostic = 26 cases; 16 child cases; exit 0. F26's deliberate bootstrap closure-pin rejection is not a production prior-stop qualification. `b1_acceptance=false`.

All four are finite seam/transport/cleanup controls. They do not prove production prefix/FULL behavior or B1/M1 acceptance.

## 8. Readiness and reserve

- Final readiness: `readiness-attempt-04`, status `PASS_I1_SOURCE_IMPORT_FROZEN_READINESS_ONLY`.
- 750 files, aggregate `bb0b6bbcc43b3e564c263f19d56b29131f66af0a0d9652135dd4ff0b7d6ffb31`; exactly 2 changed, 1 added, 0 removed; frozen689 exact; canonical/lib insert-only 302/5.
- Import closure: exit 0, 46 modules, same aggregate/count, Python 3.12.11.
- Index: no staged paths; HEAD tree `52b7227f1ef05466cc12e91ce99c6ad73da0c968`; raw stat-cache bytes differ from DP0. The final probe uses no `write-tree`.
- Reserve (I2 accounting only): free 19,618,566,144 B observed; full expected logical 158,695,957 B / allocated 168,787,968 B; request2 pin 2,512/4,096 B; expected-pin 2,885/4,096 B; lifecycle maximum (partial/final share one inode). Per-lane unmaterialized reserve and `F_launch` are `UNKNOWN`. `production_launch_authorized=false`.

Readiness attempts 01–03 are preserved: 01 failed the raw index-byte pin; 02 was rejected by the secret scanner while writing exact fixture sources; 03 used `write-tree` and is superseded for index-check compliance by attempt-04. The scanner and product policy were not weakened; exact fixture sources are private raw `O_EXCL|O_NOFOLLOW` 0600 snapshots, while the normal `EvidenceStore` scanner is unchanged.

## 9. Unsupported / UNKNOWN

- No production guardian, PG, provider, prefix, FULL, build, R4, candidate source-finalization, or Q was run.
- No 278/23 or 284 command count/schema execution.
- No real Rust mutant compile/run; T07 uses historical mutant output plus a finite Builder.
- No full 224,813/762 glue, no second 224,813 producer, no 762-case A3 producer in full-spill.
- No fault injection at the full payload size; no full-size tamper/replacement test.
- No actual production supplemental audit; partial/Q cleanliness is UNKNOWN.
- Per-lane unmaterialized reserve and `F_launch` are UNKNOWN; reserve values are not launch admission.
- Full-spill used older wrapper test bytes; the measured producer/spill functions are unchanged and the receipt is preserved.
- Raw Git index stat-cache bytes differ from DP0, but no path is staged and no ref-content/commit update was made. Superseded readiness attempt-03 invoked `git write-tree`; final attempt-04 does not.
- **B1 is UNVERIFIED. M1 is INCOMPLETE.** Root owns the single subsequent code review.

## 10. Delivery

- Private final manifest: `prompt-exports/v25-m1-b1-i1-p-20261113-01/I1-DELIVERY.json`; 61,247 B; SHA `72d61bb80b5cd8c6df0f416e72e72debdce909cc4f76acc38c077a1f74a5d8ab`. It contains the exact unexpanded argv/cwd/environment/limits/exits, source pins, T01–T10 map, full-spill, supplemental, W1/W2/W3, readiness and reserve.
- Final implementation: the three files in §2.
- Evidence roots: `lifetime-evidence-06`, `glue-evidence-06`, `full-spill-evidence-01`, `supplemental-evidence-03`, `readiness-evidence-04`, `w1-copy-evidence-02`, `w1-equivalence-evidence-03`, `w2-cleanup-evidence-01`, `w3-diagnostic-evidence-01`, `w3-full-entry-evidence-01`, all under `prompt-exports/v25-m1-b1-i1-p-20261113-01/`.
- No root plan edit, no Oracle, no ref-content/commit update. Superseded readiness attempt-03 used `git write-tree`; final attempt-04 does not. Stop at I1 delivery.
