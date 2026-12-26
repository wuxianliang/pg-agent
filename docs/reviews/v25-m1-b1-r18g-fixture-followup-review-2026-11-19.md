# R18G fixture follow-up — independent source/W1 evidence review

2026-11-19. **The exact fixture-only successor delta, actual QG2 capture/check, bounded original R4 and fresh W1 copy/equivalence results are supported by the inspected evidence. B1 remains UNVERIFIED; no seven-domain/package/runtime acceptance is granted.** This review did not rerun tests, rehash all source bytes, invoke PG/provider, pack/delete files or edit source. Previously pinned sourcequal/domain7 reports are unchanged.

`REV = prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions`; `QG1 = REV/r18g-e11-rss4-source-refresh-01/qualification`; `QG2 = REV/r18g-e11-rss4-source-refresh-02/qualification`; `BG = prompt-exports/v25-r18g-e11-rss4-build-20261119-01`, within the same bound worktree.

## Exact delta

Compared the two captured source row lists, without rereading all753 source files: **752 rows equal; only `v25/tests/test_b1_a4_copy_adapter.py` changes; no added/removed paths**. Both contain753 unique paths. Independently recomputing the canonical QG2 row-list hash yields **`9b0680dd6f2270e04bac869a6b14114b3c98e097e01dbf856f725e7ed7c91b15`**.

Current test: **20998 / `664e6beb4907849f316218b25e22af72cdeb1139618479cbb2bcff546edd472b`**. Removing the one unique `'m1_b1_e11_preflight'` addition from `FIXTURE_MODULES` exactly reconstructs **20975 / `8416c57e0fd03938be8b42c003121a044b719421537e3fa5d8e6ddd0fa85e1f1`**, the QG1 tuple. Production adapter directly imports that preflight module; the fixture copies only its explicit module list. This is a necessary fixture import-closure correction, not a production behavior or threshold change. Previous review already checked the relevant production adapter/preflight/regression against QG1; this follow-up also verifies the frozen regression through the R4 and REBASE watched pins.

## Actual qualification evidence

| Artifact | Bytes / SHA256 independently checked |
| --- | --- |
| `QG2/CANDIDATE-SOURCE.json` | 96301 / `ad1ed35d768a565cba5b2835a2268d841f6897ca666aa0a8718262a3fb63197c` |
| `QG2/FORMAL-B1INPUTS-CAPTURE-R18G.json` | 1215033 / `02ad01e0f05dfa74b7340e9910557284ee05d7dba134a309222212bc7758f23b` |
| `QG2/QUALIFICATION-RESULT-R18G.json` | 1531 / `9f130d272092b23f3e91df21a187149d389d96d743d6dddad7c4e37da901e604` |
| `QG2/R4-INPUTS-R18G.json` | 4665 / `1550706e59b64e605b82cd8e14bf2625c82e39d91c4241067d6b0578df3c7197` |
| `QG2/R4-REBIND-RECEIPT.json` | 1746 / `b7bae565152224b592e402e7e833f1004d5e64124eb98a2d2ae176f59a62dd03` |
| `BG/REBASE-CONTROLS-04.json` | 304212 / `181287ac43c8f2936883f67c11a681e8890411e846df5b86b00b32305567a1d3` |

QG2 `CAPTURE-EXECUTION.json`, `IMPORT-CLOSURE-EXECUTION.json`, `R4-EXECUTION.json` each record **exit0**, and their stdout/stderr pins match; stderr is empty. Their respective SHA256 values are `19627f3bf654d20be11003fa197a793d29b906caeb995daaf6de2c23781a0634`, `1bdc42584e16f338bd510749f7cd3201f146408b0e21b35a3adf22f4b346f196`, `3d2e59ef9fb8482dbac7611a237d0a4d27031f51803cde72437d66107d957481`.

Formal capture has `check_completed=true`, source exactly QG2; external, Python, root and check status equal QG1. No fresh lifecycle execution is attributed to this reviewer. **All13 direct R4 input pins matched**, including immutable regression `7fc46402…`, source/recheck, qualification, bootstrap and authority records. The receipt joins those exact new hashes and executes one `original_prior_A4_exact_function_bytes` predicate: preserved prior/A4 function bytes, approved inverse and duplicate/normalized rejection. It is not the entire R4 suite or a FULL run.

REBASE04 contains **136 unique IDs, all PASS**, and source exactly QG2. All five watched source/immutable/input-capture pins matched. The retained capture used by that targeted control remains correctly distinct from QG2's separate actual capture/check; the control itself is `PASS_TARGETED_REBASE_ONLY`.

## Fresh W1 actual results

`QG1/W1-COPY-EQUIVALENCE-R18G-03.json` is **1000 / `12aa0ba5acb8bc4bf3830bf76225471d63fe9a27c88759d01a564ae6f3b0fdd0`**, status `PASS_FRESH_BOUNDED_COPY_EQUIVALENCE`, source `9b068…`, acceptance false. Its directory name is historical QG1 placement; its recorded candidate is the successor, not d817.

- Adapter02 execution: **2496 / `b0b0a929248079d963e9b07c0ef0999ea3f91007e0cfd7cf006217942f5d045e`**, actual exit0. Result `w1-copy-equivalence-02/adapter/result.json`: **1880 / `c19211f9e8485257c43fa36152fceaa9bf2cb49d49fa1c52eebb7ba37757ffe6`**, `PASS_COPY_SEAM_ONLY`,28 facts, no PG/Rust/B1 acceptance.
- Equivalence03 execution: **2543 / `92239238aa4aec489e744eb7bdb12c95d99b744ecae40bc2bdbe6e7e5ac3385c`**, actual exit0. Result `w1-copy-equivalence-03/equivalence/result.json`: **13596 / `159bdfce1361f47b42e36b486b015a51c2e462108beff7fad868a17f0e581c8b`**, `PASS_BOUNDED_NON_PG_SOURCE_CONTROLS_QUALIFICATION`. `source_at_copy` and `source_after_checks` equal QG2. Actual live-producer `source-before.json` is byte-identical to QG2's candidate document.

Both execution records and their stdout/stderr pins match. The equivalence receipt identifies **two actual unmodified B1-explicit live producer chains**, plus three modes of private assembly differential. Its three assembly comparisons have exact returns/copy bytes and no raw differences. It retains56 independent live-repeat observation differences, `generic_normalizer=false`, `production_controls_replaced=false`, and **`whole_live_equivalence=false`**. These limitations are correct and must remain in the domain6 adjudication; a successful assembly differential is not three-mode whole-live equality.

The earlier equivalence02 parent remains **exit1**, record **2523 / `0380e5f6e2a86df50029994a5c65184083c452bbecf54a9cfbc31faeabbf6ee4`**, with `eq_child_terminal:live-producer`. Its recorded PATH is `/usr/bin:/bin`; equivalence03 records `/Users/wxl/.local/bin:/usr/bin:/bin`, with private owner HOME/cache and offline/no-sync UV settings. The coordinator identifies missing `uv` as the first attempt's environment cause; the inspected parent error alone establishes the failed child join, not that deeper cause. Preserve the failed attempt and its child evidence. The corrected PATH is a private qualification invocation setting, not a production-source modification or retroactive pass for the failed attempt.

## Disposition

The fixture-only source follow-up, actual capture/R4 and bounded fresh W1 contribution are ready to join the successor seven-domain adjudication. Domain7 evidence previously reviewed for d817 still needs its precise **9b068 source/reference wrapper rebind**; this report does not infer an RG2 delivery merely from unchanged reader business functions. Bind the fresh source/capture/R4, preserved old executions and explicit delta in that successor handoff, then complete independent package/lane review.

The old-test archive candidates are handled separately in the existing archive report; this report grants no packing or launch authority. **B1 UNVERIFIED; package acceptance=false.**
