**ACCEPTED**
blocking: []

# v25 M1 B1 r17h source-refresh independent review

Date: 2026-11-17

Verdict scope: the r17h package is internally consistent as an **UNSIGNED static candidate**. This is not runtime qualification, lane acceptance, B1 release, or production authorization.

## Scope and method

Reviewed directly from raw bytes:

- Candidate: `prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17h-source-refresh-01`.
- Prefix base: `r17g-prefix-closure-rebind-01/lanes/prefix`, confirmed post-sign (`root_final_candidate_release=true`, `root_run_release=true`, and `source_finalization_authorized=true` in the base release artifacts).
- FULL1/FULL2 comparison bases: `r17-wi3-rss4gib-01/lanes/full1` and `.../full2`.
- Frozen control: `r17d-release-01/qualification/FINAL-SOURCE-QUALIFICATION-HANDOFF-R17.json`.

I did not use `VERIFY-R17H-RECEIPT.json` or the handoff as proof. Independently I:

1. Ran the real `b1_source_identity()` with `/Users/wxl/Projects/pg-agent/.venv/bin/python -I -B`, compared every returned row with `CANDIDATE-SOURCE.json`, and compared the path-keyed result with the r17d old identity.
2. Recomputed SHA-256, sizes, and permission modes for lane, qualification, evidence-index, input, capture-metadata, capacity, control, and Git pins. Parsed literal pins from the three `ROOT-OWNED-VALIDATION.py` files with the Python AST.
3. Constructed the candidate-internal directed pin graph and searched it for self-references and cycles.
4. Ran the byte-identical bounded `qualification/r4-rebind.py` from a temporary directory under the required evidence root. Its temporary receipt was compared with the candidate receipt and then removed with the temporary directory.
5. Invoked the real `B1Inputs.capture()` and `check()` under the recorded 14-key environment, using the pinned interpreter, external declaration, and closure; compared the fresh result with both stored formal identities.
6. Independently diffed all before/after lane JSON leaves, inspected every container-shape change, compared exact protected-tree inventories, and checked mtimes and read-only `git status`/Git pins.

No PREPARE, lane, PG, provider, carrier, launchd, or Git write was run for this review. The only retained artifact written is this review; the temporary R4 script copy and receipt were removed.

## Independent recomputation results

### 1. Source identity: exact match, one changed row

The fresh `b1_source_identity()` result is exactly equal to `qualification/CANDIDATE-SOURCE.json`: all 750 paths, sizes, and SHA-256 values match, with no missing, added, or differing row.

| Item | Old (r17d) | New (r17h) |
|---|---|---|
| Row count | 750 | 750 |
| Aggregate | `23eab867062dc31c0ae1f0f49d90acf4dd718b50ef2db76931506aca18ab645d` | `1a68e6a05d6353754f694a33553959f1d76e0e81259dc5751c982848a4a390f9` |
| `CANDIDATE-SOURCE.json` | 95,888 / `c6bb71b314916544e70cccabada89793547bb5faaa060ac72c9d331e8b06100c` | 95,888 / `8c963492162665247c0328e6999a6b4d1b245b10097e8c71153450d8932763e9` |

There is exactly one changed row and 749 unchanged rows; the path sets are identical:

| Version | Path | Size | SHA-256 |
|---|---|---:|---|
| Old | `v25/vectors/v6/canonical/pg_numeric.json` | 111,716,756 | `b174de1df6ebea6d64db7f131e796515cf98e76d367475e0ffbf07a7ae8fd792` |
| New | `v25/vectors/v6/canonical/pg_numeric.json` | 111,715,893 | `2eeb35b9eb76c96037b560f8265f3664f0a19823aba111afae63aacc25263ee3` |

`v25/harness/m1_reference_os.py` is unchanged at 3,289 / `ef967bb9e915c854598d54d9eee72b37b5f708e5186ae0e5bedb9dd62965c5d5`.

The new vector and aggregate also match the separate root-signed numeric-freeze acceptance:

- `r17h-numeric-freeze-01/ROOT-R17H-NUMERIC-FREEZE-RECONCILIATION-ACCEPTANCE.json`: 3,745 / `dc3d4211d528bb81ccfae0cc0ecb90ebeed2fb201023c0127429fa788448f663`.
- `r17h-numeric-freeze-01/FREEZE-RESULT.json`: 2,787 / `e2b3b87891407db75198e0e8030733e43dcb7b73a99f6e0dcf3e4f0b06602436`.
- The recorded comparison has 24,672 equal case bytes in both generations and case SHA-256 `04d3aa935fef95be8a3b0e1e3be71293ab9706df19d990e3956358a012ec3da6` on each side.

Those historical freeze receipts corroborate provenance; I did not re-execute their PG evidence.

### 2. Real capture and bounded R4 predicate

A fresh direct `B1Inputs.capture()` followed by `check()` exited 0 with empty stderr. The fresh source, Python, root, and external values equal the stored formal capture/external identity after applying the same absolute-path representation used by the stored capture.

| Artifact/input | Size | SHA-256 |
|---|---:|---|
| `qualification/FORMAL-B1INPUTS-CAPTURE-R17H.json` | 193,716 | `d103fdd709bf205355778b938ef17710fb83f5667a77be5813de62c30d5d69c9` |
| `qualification/FORMAL-EXTERNAL-IDENTITY-R17H.json` | 1,093,609 | `370584008cc28cb4e173ff0716d4f5879e0d744a0f85269642ff511fe37a3d74` |
| `qualification/PYTHON-CLOSURE-R17.json` | 21,916 | `6b6ffa824d29d405893db612c33dd883e87ea7986e3ff6f57756992005ab5a03` |
| `EXTERNAL-R17-DECLARATION.json` at the original r17 qualification path | 4,670,303 | `19098b9b9530972483ff03bf5a2d19454c9416ca983b6147a6957a298209b347` |
| `qualification/QUALIFICATION-RESULT-R17H.json` | 3,206 | `7bf167b6bddfd0c52dcef13edb90fd2f982232929137e06938c621e525219cc1` |
| `qualification/QUALIFICATION-REBIND-R17H.json` | 3,574 | `5e9f08e6dc048fdb6b95fd897e0e7e581d3cbd14c08485496a86fa4d8ac85e22` |

Capture consistency confirmed:

- Exactly 112 closure rows; the fresh full-entry file list equals the pinned closure file list.
- Interpreter `/Users/wxl/Projects/pg-agent/.venv/bin/python`, isolated flag 1, dont-write-bytecode flag 1; recorded capture argv uses `-I -B`.
- The recorded capture environment equals the prefix lane environment and has exactly 14 keys. FULL1 and FULL2 also each have 14 keys with their own lane-scoped owner-home paths.
- External binding scope is current device 16777229, previous device 16777226, 2,898 epoch rows, 1,443 transition files, and 8 packages.

The bounded R4 rerun exited 0 and generated a receipt byte-identical to the candidate receipt:

| Artifact | Size | SHA-256 |
|---|---:|---|
| `qualification/R4-INPUTS-R17H.json` | 3,080 | `168b9b4415fd63bb24fa6eb33c9e5db43db2a8dbfc211c3979dc2eb2cb562698` |
| `qualification/r4-rebind.py` | 6,359 | `c7e9368e162d63028062d070c511813ae5cf8f7f0f668402b820ed13b3ffd388` |
| Fresh temporary receipt and `qualification/R4-REBIND-RECEIPT.json` | 1,746 | `14f948be391be5392dc06bef088703657e214d257fe0013e0e7474b826498bea` |

Predicate results are exactly `check_count=1`, `original_check_id=original_prior_A4_exact_function_bytes`, `run_prior_exact=true`, `inverse_whole_function_exact=true`, `duplicate_and_normalized_rejected=true`, `run_a4_only_approved_unique_statement=true`, source count 750, and aggregate `1a68e6a05d6353754f694a33553959f1d76e0e81259dc5751c982848a4a390f9`. The receipt explicitly says this is named-function rebinding only, not the R4 suite or B1 acceptance.

### 3. Lane pins, release files, and acyclic evidence

Across the three lanes' requested JSON artifacts plus `EVIDENCE-INDEX.json`, I checked 677 absolute-path pin references covering 207 unique paths:

- All 677 size/SHA checks pass.
- All 671 references with an explicit mode pass. Six historical r17f closure references omit a mode field; their actual files are both 0600, and their size/SHA checks pass.
- All 24 literal pins embedded in the three Python root-owned validators pass: 2 prefix, 11 FULL1, and 11 FULL2.
- The three hash-only `package_manifest_sha256` links and the three `control_delivery_sha256` values match their target bytes.
- No pin points to its containing artifact. The 47-node, 184-edge candidate JSON pin graph has no cycle.

The claimed prefix release set matches exactly, all mode 0600:

| File | Size | SHA-256 |
|---|---:|---|
| `LITERAL-SPEC.json` | 125,509 | `a4f8be8a8d6f85725ab367849b0f6a8a48fe4252bc6512c368576ce33d9de692` |
| `ROOT-OWNED-VALIDATION.py` | 15,841 | `098d094a55b825f2480db186ff2ca3dbd1e86487a10d113b2136da3db4b1fb86` |
| `ROOT-OWNER-LAUNCH.json` | 1,202 | `fba82afd9b2d79e3352d5e102008991c826e9ac06777c4e9ce998d2e2473aa80` |
| `RESERVE-ADMISSION.json` | 2,085 | `0c8f4951b701319ff31a9c3db3faee640b1fa0d50e6deeada4f7be36b2f04c53` |
| `ROOT-CANDIDATE-RELEASE.json` | 1,996 | `f1758c2c4beb699437f574ff5e51ab98f30a536b8ec2deb045d06cb25a768eb8` |
| `LANE-RELEASE-FIELD-CONTRACT.json` | 2,138 | `ee0a5981717226d7bd8daa2bbbd686679fe0e83c935a47fb614b135afb42f697` |
| `UPSTREAM-INPUTS.json` | 3,576 | `ced4ee13336459ac3c4ed60785eabf53f96f978988134a990e37f240a3d4fe56` |

The FULL-lane release sets also recompute as follows, all mode 0600:

| Lane | File | Size | SHA-256 |
|---|---|---:|---|
| full1 | `LITERAL-SPEC.json` | 125,431 | `2fa20a53c315f570b104fb0d303fa42f3856fac961bafaed0fa80cfdede072c1` |
| full1 | `ROOT-OWNED-VALIDATION.py` | 21,281 | `b2a5e9cffaefee8a3a1306c0d63cd2f49f9a26ef5c34b2c93d39d329923af1a9` |
| full1 | `ROOT-OWNER-LAUNCH.json` | 1,200 | `bfe6581c45389f35061fcdfd40e78bb0df121abb0f21dd03a4cee47b0dda2abd` |
| full1 | `RESERVE-ADMISSION.json` | 4,281 | `5aa8a601650d8231491ef1fc2aafc8da73353e8d74cde06fcb163f937de8bc21` |
| full1 | `ROOT-CANDIDATE-RELEASE.json` | 1,995 | `8b93e6a635602296bc4454eefafba02684381abadd6e9587900aa1d281186d4b` |
| full1 | `LANE-RELEASE-FIELD-CONTRACT.json` | 4,094 | `c84ca7406f0caab362750bfff9c2cfbbb070e339f20d2f58f1eb8fd511b28daa` |
| full1 | `UPSTREAM-INPUTS.json` | 3,573 | `ce02ea659d862a406312f297bfc2f81b0b811910dcac15a2e6e7bfed40d546cc` |
| full2 | `LITERAL-SPEC.json` | 125,431 | `7415320f4e2acb4df1f73672372d7061f03ff2f0398ea44e4d6712490aaf2cc5` |
| full2 | `ROOT-OWNED-VALIDATION.py` | 21,281 | `8fab3950a441bf29432456f3fb3ace716c4cdc945a45504f4db5c5885741d46b` |
| full2 | `ROOT-OWNER-LAUNCH.json` | 1,200 | `507c4e8743f44184d857321b3bb969538d1d0ef9eb7c1eaa5b2bb05ab3899f7f` |
| full2 | `RESERVE-ADMISSION.json` | 4,281 | `90f4e9644fc6534b9782288049c81ab7f8bbb096d1f5d0b4d0785f9fd841254b` |
| full2 | `ROOT-CANDIDATE-RELEASE.json` | 1,995 | `658f192a86651a328b3b7cd959376ccc5d9f465e1669d31c7b503e07f45bef28` |
| full2 | `LANE-RELEASE-FIELD-CONTRACT.json` | 4,091 | `94d15fe6d9d4f0b311a7fc283f75ba455a4140304abba82d31d6b1d90b46b4f6` |
| full2 | `UPSTREAM-INPUTS.json` | 3,573 | `91626e25a9e6d960af42e9e45eac69524b9c988c1965cbe300859f069ab563b0` |

Package-manifest pins are prefix 6,854 / `8fbf860a1843cc49be39500e0bbeca5511ac71b8f48c4e4492aebcdd1bfdaec2`, full1 6,833 / `299ba02f966d5745217fc75af73ce145094abf64eca93195b6b210623649c2e8`, and full2 6,833 / `a1d7bfcdc94e25ef5ffc380dde2caa3c42801ac9c4bfaf0d796fa07761c59db6`.

`EVIDENCE-INDEX.json` has 55 distinct pins, all valid. The candidate has 57 regular files; the index covers every one except exactly `EVIDENCE-INDEX.json` itself and the later `VERIFY-R17H-RECEIPT.json`. There are no uncovered or non-current entries, no self-pin, no verify-receipt pin, and no dependency cycle.

### 4. Frozen control and reserves

Every lane's `ROOT-CANDIDATE-RELEASE.json` has:

- `control_delivery_sha256=73391da86a9a01048b608b1a9fb23f69fe49e212028c3302439e9e2862f04244`.
- `source_rows_and_current_control_receipts_from=prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17d-release-01/qualification/FINAL-SOURCE-QUALIFICATION-HANDOFF-R17.json`.

That handoff is byte-unchanged at 7,181 / `73391da86a9a01048b608b1a9fb23f69fe49e212028c3302439e9e2862f04244`, mode 0600. It also matches the pre-build input pin and the exact nine-entry r17d qualification inventory.

Reserves are unchanged from the live lanes:

| Lane | Live `R_unmaterialized` | Candidate `R_unmaterialized` | `delta_R` |
|---|---:|---:|---:|
| prefix | 183,300,096 | 183,300,096 | 0 |
| full1 | 2,478,190,592 | 2,478,190,592 | 0 |
| full2 | 2,479,206,400 | 2,479,206,400 | 0 |

For every lane, `independently_accepted=true` and `method_adopted_by_root=true` are explicitly the reused r17d reserve-method acceptance. The new package state remains `accepted=false`, `root_package_acceptance=false`, `production_authorized=false`, and `stage=prelaunch_pending_independent_and_root`.

All 23 write-site pins verify, all 23 report `call_exact=true` and `delta_R=0`, and the numeric vector path is absent from the writer inventory. All 12 capacity-named pre-build input pins, including the capacity control receipt and r17d forward-capacity acceptance, are unchanged. `capacity_receipts_rerendered=false` is consistent with the bytes.

`qualification/RESERVE-DELTA-CHECK.json` itself is 9,520 / `22cf535de320b70d44a1a4a0d630368c81ec31c610a8455c4834aeb6841ff25e`.

### 5. r17g history and protected trees

Each lane's `LITERAL-SPEC.original_campaign_history.r17g_prefix_attempt` records revision `r17g-prefix-closure-rebind-01`, opportunity `C01-PREFIX-R17G-REPLACEMENT-01`, failure `numeric_source_drift`, and `opportunity_consumed=true`. It explicitly records `retry=false`, `retry_forbidden=true`, `second_retry=false`, and `receipt=false`. The r17h binding has `opportunity_allocated=false`, `root_release_issued=false`, and `retry_forbidden=true`. Thus no second retry or new opportunity is implied.

The failed r17g revision remains intact:

| Protected tree | Exact entries | Result |
|---|---:|---|
| `r17-wi3-rss4gib-01/lanes` | 114 | No additions, deletions, or duplicates |
| `r17d-release-01/qualification` | 9 | No additions, deletions, or duplicates |
| `r17g-prefix-closure-rebind-01` | 28,691 | No additions, deletions, or duplicates |

All latest mtimes in those trees predate the candidate directory. The r17g latest entry is its pre-existing failed disposition, not an r17h artifact.

The pre-build `INPUT-PINS.json` snapshot independently verifies:

- 1,157/1,157 file pins, including exact pins for all 750 current source rows and 18 documentation inputs.
- 1,456/1,456 capture-metadata rows, including device, inode, size, SHA-256, mode, mtime, and ctime.
- Both Git pins: worktree HEAD 46 / `26942a77dd31b59d202f599b0ce5b00937dd62e0e5704050f6ce52f4c1fea789` and index 206,036 / `77a975953e2557003c2dac8b4d529a5c9d6a493b53a651b4b9ba715bd29c66c3`.
- HEAD remains `324ca7396b7f72ce5de8555766162bed618a630f`.

The builder's `stage()` and `write()` confine writes to the new r17h output directory. Combined with the unchanged source/document pins, protected inventories, and Git metadata, this supports the claim that the build did not modify live lanes, `v25/`, docs, or Git state. The worktree was already broadly dirty before this review (1,622 porcelain entries); no clean-worktree claim is made or needed for this byte-level verdict.

### 6. Delta structure and unsigned state

All 36 before/after pins in `R17H-DELTA.json` verify. An independent diff reproduces all 960 JSON scalar/empty-container changes; the remaining 12 changes are four literal-only Python token changes per lane. Recorded totals are prefix 234 release + 54 support, and 288 release + 54 support for each FULL lane, plus the Python literal changes.

Container-shape changes occur only in the three `LITERAL-SPEC.json` files and three `LANE-RELEASE-FIELD-CONTRACT.json` files. They are limited to replacing/adding the r17h binding, preserving r17f/r17g consumed-attempt history, and adding the inherited `source_aggregate` contract. No unexplained structural change was found.

The candidate is honest about its state:

- Each lane has `status=R17H_STATIC_PENDING_INDEPENDENT_AND_ROOT_UNSIGNED` and `execution_state=UNRUN; PENDING_REVIEW; UNSIGNED_STATIC_CANDIDATE`.
- `QUALIFICATION-REBIND-R17H.json` has `status=PENDING_INDEPENDENT_AND_ROOT`; every predecessor verdict is `PENDING`.
- All JSON occurrences of `production_authorized` (27), `root_final_candidate_release` (10), `source_finalization_authorized` (3), and `root_run_release` (6) are false. No occurrence is true.
- `prepare_executed`, `launch`, `pg_started`, `provider_started`, `carrier_started`, and `full_child_started` are false wherever asserted.
- No candidate artifact or directory is named `preflight-*`, `FROZEN`, `FROZEN.json`, or `run-01`; no `ROOT-RELEASE.json` exists. Owner-home contains only the empty `cache`, `config`, and `data` directories.
- Static specs necessarily contain future `run-01` paths, and `INPUT-PINS.json` contains historical protected-tree names. Those strings are requirements/inventory records, not execution receipts.

The candidate contains only static qualification/capture/R4 evidence. No PREPARE or lane execution is represented as complete.

## Findings

| Severity | Path | Evidence and disposition |
|---|---|---|
| Blocking: none | All requested candidate, lane, source, control, and protected-tree inputs | No wrong pin, aggregate row, R4 result, capture identity, reserve, control binding, protected-tree claim, or unexplained structural change was found. |
| Informational | `qualification/r4-rebind.py`, `qualification/R4-REBIND-RECEIPT.json` | The predicate is deliberately bounded to exact `run_prior` bytes and the single approved `run_a4` inverse. It is not the full R4 suite and not B1 acceptance. Non-blocking because the candidate states this limit accurately. |
| Informational | Git worktree and `INPUT-PINS.json` | The worktree has extensive pre-existing modifications/untracked files. HEAD/index pins are unchanged and all reviewed source/document bytes are pinned; this review does not claim a clean Git tree. |
| Informational | `lanes/*/LITERAL-SPEC.json` | Two historical r17f closure references per lane omit a mode member. They are not mode-bearing pin objects; their raw size/SHA match and both referenced files are mode 0600. No pin mismatch results. |
| Residual risk, non-blocking | `v25/vectors/v6/canonical/pg_numeric.json`, all three lanes | Static recomputation and the earlier signed freeze establish exact identity/provenance, but they do not execute this r17h lane package or prove its runtime/memory behavior. Fresh authorized execution and independent acceptance remain necessary. |

**Strongest residual risk:** the bounded R4 and capture checks do not exercise the refreshed numeric corpus in the r17h lanes. A byte-correct unsigned package can still fail during PREPARE or runtime; no runtime success may be inferred from this verdict.

## Authorization boundary and required next gates

**This is a review of an UNSIGNED static candidate. It does NOT authorize PREPARE, prefix, FULL1/FULL2, B1 release, or any production action.**

The candidate must remain PENDING with its current release flags false. A separate root sign act—not this review and not the unsigned candidate—must perform any later PENDING removal and release-flag changes in explicit signed artifacts.

Required next gates, in order:

1. **Root allocation and signature:** after root review of this independent result and the numeric-freeze reconciliation, explicitly allocate any replacement opportunity and sign the r17h release/reconciliation artifacts. No opportunity is allocated by this review.
2. **Separate PREPARE authorization:** root must separately authorize PREPARE for the signed lane. Fresh preflight and exact input/environment checks are required; the unsigned package must not be launched directly.
3. **Separate execution and acceptance gates:** successful PREPARE does not authorize a lane run. Root must issue the distinct lane execution release, then obtain actual output, resource, cleanup, current-control, R4, and independent acceptance evidence. FULL1/FULL2 additionally require their predecessor acceptance chain.
4. **B1 closeout:** any later B1 release requires the remaining full-lane and root acceptance gates. No M1 completion or production authorization follows from this static review.
