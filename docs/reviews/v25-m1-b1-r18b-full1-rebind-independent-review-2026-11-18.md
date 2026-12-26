# r18b full1 lane rebind — independent review
**PASS**
blocking: []

Independent re-review on 2026-11-18 of the new r18b release and qualification. **B01, B02 and B03 are CLOSED. The source/package rebind, restored mandatory tool inputs and current disk admission checks pass; no blocker remains at the recorded observations.** This is not execution authorization, a signature, production qualification, or B1/M1 acceptance. No PREPARE, ROOT-OWNED-VALIDATION, launch, PG server/client, provider, carrier instantiation, launchd operation, or Git write was executed. Only the two new review reports were written in the repository; controls and working evidence stayed in `/private/tmp` (the physical macOS `/tmp`).

`REV` below means `prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions`; `P` is `REV/r18b-full1-release-01`; `L` is `P/lanes/full1`; `Q` is `REV/r18b-source-refresh-01/qualification`.

## B03 closure — Exact required toolchain restored

**B03 is CLOSED.** The fixed TOOLBIN is `/Users/wxl/.rustup/toolchains/1.96.0-aarch64-apple-darwin/bin`, defined at `v25/harness/m1_build.py:36`; its seven TOOLS are read unconditionally by `L/PREPARE.py:156`. I independently called only the read-only `file_record()` function on each restored path. All seven succeed with nonzero-size regular files, mode 0755, no symlink in any path component, and stable device/inode/mode/size/mtime/ctime across each read. No `b1_input_symlink_or_missing` remains.

| Restored tool | Bytes | SHA-256 |
| --- | ---: | --- |
| cargo | 31,817,288 | `fec239e6b74df873f54ef52912bfcfcc8d8414bc14a7ae1e0be80460bae72841` |
| rustc | 412,504 | `c5922366bfe3d6d028a65d626f4e629b3adad066995cf0b60c8a4b617bba5ffe` |
| rustdoc | 11,725,816 | `702eb65b0e89c984a8466468d41c0e82fb6db5396a5bdd47d25c053fc346287f` |
| cargo-fmt | 1,259,512 | `a3626a1379846d575e4d495a57984b8be2971c3f9427fb6a3fa6ab74641f8a67` |
| rustfmt | 4,476,072 | `d3bf25e0aef37bbe0951090017f8c1f913cf5ac50e8108747c6e704c2ac1f8b9` |
| cargo-clippy | 1,129,728 | `2619a7f4712053affe0efef165de75c7293fd759d834bc2c4a82de510919caef` |
| clippy-driver | 13,670,304 | `a1e69abcc2e4d7a27dc5083c673a47991add66c4aad5cf8b01fb0dd54c3fc791` |

Every size/SHA/mode equals the original independent review's successful tool record. Reinstallation changed inodes and timestamps; these were recorded explicitly, not described as identical historical metadata. This is non-blocking: `file_record` requires stability during the read, and the unrun PREPARE captures fresh metadata into TOOLS-BEFORE.json. It does not compare these paths against the old review's inode/mtime values. The seven fixed paths are under 1.96.0; no nightly path is in this capture set.

The user reports restoring 1.96.0 with rustfmt/clippy and removing only the unnecessary nightly toolchain afterward, with **no evidence removed** and no repository/package/evidence byte changed. I independently rechecked all 281 package pin occurrences, r18/r18b package and qualification hashes/modes, the prior r18 reports, source identity, and the prepared cache. All match; r18b remains exactly 16 sealed members plus its seal, with no preflight/run/release artifacts. A fresh isolated, read-only B1Inputs.capture/check also exactly matches the r18b qualification after restoration. No toolchain executable, PREPARE or launch was run. Full current tool metadata is preserved in JSON at `b03_closure.tools`; earlier missing-file observations remain historical.

## B02 closure — Host-space remediation succeeds

B02 was environmental and can be cleared by host-cache remediation. It is **CLOSED**. After toolchain restoration, at **2026-11-18 15:42:34 +08:00**, both `shutil.disk_usage(ROOT).free` and `os.statvfs(ROOT).f_bavail * f_frsize` returned **19,636,215,808 B** (`f_bavail=4,793,998`, `f_frsize=4,096`, device 16777229).

```text
free                         19,636,215,808 B
R_unmaterialized              2,478,190,592 B
free - R                     17,158,025,216 B
13 GiB gate                  13,958,643,712 B
positive margin               3,199,381,504 B
```

This comfortably satisfies PREPARE:139 and validator:97. An earlier fresh sample also passed with margin 3,016,159,232 B. The former 151,490,560-byte shortage is retained only as historical evidence in the JSON.

The user reports clearing only regenerable host caches and `~/.rustup/toolchains`, with **no evidence removed**, no repository/lane changes and no PREPARE/launch. I independently rehashed the reviewed r18/r18b package and qualification artifacts against prior records: none was removed or changed. The prepared Cargo input cache also remains intact (125 packages, zero missing, 7,997 dependency files). This does not reconstruct every host-cache deletion or certify an inventory of all historical prompt-exports files. The initial toolchain removal caused B03; the subsequent exact restoration closes B03 while preserving a comfortable disk margin. The remediation does not invalidate B02 closure.

## B01 closure

At `v25/harness/m1_b1_outer.py:527`, IDENTIFIED now additionally requires `immediate_errno == 0`. The shared `cleanup_identity_observation` is unchanged. I independently constructed full-size real BSDInfo values (136 bytes, matching PID/PGID 910123, real field layout, retained birth/UID), passed them through the actual shared classifier, and exercised the actual discovery helper and Guardian.observe_owned_group with an in-memory store. The native read was mocked; killpg was forbidden by a mock that raises on any invocation.

| Native input | Shared state | Discovery/result |
| --- | --- | --- |
| live status 2, EPERM (1) | IDENTIFIED | UNKNOWN; `b1_guardian_observed_identity_unknown`; no group registration and no debt |
| live status 2, ESRCH (3) | IDENTIFIED | UNKNOWN; same error; no group registration and no debt |
| live status 2, errno 0 | IDENTIFIED | IDENTIFIED; registered with real identity; no debt |
| terminal status 5, errno 0 | UNKNOWN with identity retained | TERMINAL; registered with real identity and terminal-leader discovery debt |

Both rejected cases emit the unknown-observation diagnostic to the in-memory store. No native process query, signal or evidence-file write occurred in these boundary checks. The companion JSON's `b01_closure` section contains full input/output tuples.

The actual control command was:

```text
python3 -B v25/tests/test_b1_discovery_controls.py --evidence-dir /private/tmp/r18b-review-discovery
```

It exited **0**, with **20/20 named results** and `B1_R18_DISCOVERY_CONTROLS_CHECKED`. The prior 18 results remain in order after the `pid-mismatch` → `identity-none-eperm` label correction. Only the two new full-size/live errno controls were added; no prior assertion was weakened or removed.

This was checked byte-for-byte, not inferred from the test count: undoing the single discovery predicate addition yields the exact r18 outer bytes, 68,880 / `0335feb4382a414fdca0d6076897e1c4be77fecfe0aa119544e0aaf90a2ac883`. Removing the two new case tuples and reversing the label/comment edits yields the exact r18 test, 19,362 / `dbaba925304e09266e1521c02a0bac87383fcc9f74a91e4e21cc4c275492d859`. Thus the shared classifier, strict identity/admission/startup behavior, unresolved-group reconciliation, and all other previously reviewed code are unchanged by r18b.

## Release verification

| Area | Independently checked result |
| --- | --- |
| Seal/package closure | 16 seal members, exactly 17 files including SEAL-R18B.json. No extras, missing files or symlinks. No preflight-*, run-*, FROZEN.json, ROOT-RELEASE.json, carrier-01 or I12-CALLER.lock. |
| Package pin graph | All 281 pin occurrences over 165 unique paths match live size/SHA and specified mode, including all 55 STATIC-READ-PINS entries, 26 manifest rows, independent acceptance inputs, upstream authority/receipt pins, worker, external declaration and resource profile. Rechecked unchanged before reporting. |
| Source | `b1_source_identity()` equals Q/CANDIDATE-SOURCE.json in full: **751 files**, aggregate `db592937817e39bd133a3488b8ade0e7838efb488d39a6c4af7082e442b3d903`. Spec, SOURCE-RECHECK, R4 and candidate release agree. Against r18: exactly outer and discovery test modified, 749 unchanged, no additions/removals. Q's delta document uses the older r17h baseline, as its pinned previous_source explicitly states. |
| Source payloads | Outer **68,919 B**, SHA `add9111815564ed98861c8683baf6f6f7f9c1c33cea04d04f9bde8af52258179`; discovery test **19,735 B**, SHA `2e3219f18a9a1a553bfe1da5f414ec8d8c720bfe71d6d5b1c1150ec445613a84`. |
| Argv | Live `full_entry_argv` reproduces spec.argv **43/43 entries**; live `worker_entry_argv` reproduces expected_worker_argv **45/45 entries**, including bootstrap/payload source strings and environment/resource-derived arguments. Worker environment is exactly the owner environment plus V25_B1_GUARDIAN_ROOT. |
| Python closure | Both argv arrays, including repeated post-`--` closure flags, use the exact spec path `REV/r17h-source-refresh-01/qualification/PYTHON-CLOSURE-R17.json`, **21,916 B**, SHA `6b6ffa824d29d405893db612c33dd883e87ea7986e3ff6f57756992005ab5a03`. Format `v25-b1-full-python-closure`, integer v=2; all **112** installed rows verified. |
| Qualification | **29** additional qualification-document pins and all **46** loaded source-closure rows verified. Approved isolated venv `B1Inputs.capture` with explicit external binding and full Python closure, followed by `check()`, completed; source/Python/external objects exactly equal Q/FORMAL-B1INPUTS-CAPTURE-R18B.json. |
| External binding | Entire external object equals Q/FORMAL-EXTERNAL-IDENTITY-R18B.json: current device **16777229**, previous **16777226**, **1,443** transition files, **2,898** epoch rows, **8** packages and **1,456** file records. No bare external_identity() derivation. |
| R4 | Current aggregate; check_count=1; run_prior_exact, inverse_whole_function_exact and duplicate_and_normalized_rejected all true. Independently compared whole current functions to pinned W2AB/prior/inverse references and rejected all three altered/duplicate/whitespace variants. r4-rebind.py was not executed. |
| Reserve | R **2,478,190,592** = payload **168,787,968** + metadata **2,309,402,624**; delta R=0. All **23** supplemental inventory writer calls matched their pinned live AST calls. |
| Reserve consumer | Actual read-only r17i `assert_production_reserve` returned A=2,307,661,824; B=2,300,724,597; C=D=2,309,402,624; R_candidate=2,478,190,592. Audit hook prohibited mutations, process creation and sockets. It loaded carrier definitions and derived an argv, but never instantiated or ran a carrier. |
| Validator | EXPECTED_SOURCE at line 9 is the new aggregate. Inline spec pin at line 52 names the r18b spec and its exact size/hash. Compared with r18 validator, only these two lines differ. PREPARE.py is byte-identical to r18. Neither script was executed; literals were parsed as data. |
| Static admission | Active spec (excluding original_campaign_history) and upstream contain no PENDING. Root final-candidate and run-release flags true; source/lane/authority/predecessor/reserve/receipt/manifest/carrier-pin joins, scanner predicates and single-attempt/no-retry predicates hold. |
| Cache/tools/process state | 125/125 approved cache packages, zero missing, 7,997 dependency files; cargo-home 0700. All seven required Rust tools are restored and independently rehashed to the original bytes; **B03 is closed**. Actual HEAD `324ca7396b7f72ce5de8555766162bed618a630f`, branch `v25/m1-b1-closeout-2026-11-15`, matching spec. Read-only process snapshot found zero blocked PG/build processes. No build/tool/PG binary executed. |
| Preservation | r18 **16/16** seal members match; its whole sealed package, seal itself and qualification bytes/modes match the previous independent report's recorded hashes. r17j **16/16** sealed members also match. Both r18 FAIL report files retain their previous hashes. No active r18b executable/closure/runtime path loads from the rejected r18 package or r17j run-01. |

All user-supplied rebuild hashes match:

| Artifact | Bytes | SHA-256 |
| --- | ---: | --- |
| LITERAL-SPEC.json | 136,572 | `a0d7903055ed5865510320ea6aac7b137eda7568d9ba21f1221b3994e51402f1` |
| ROOT-OWNED-VALIDATION.py | 21,653 | `90c532695757385ebe370740a187c6c3a2bd2cf555e5f53a7a4dcc6be29d8947` |
| PACKAGE-MANIFEST.json | 8,747 | `5cdf47b8af065cf50104739953574d10fbaa04e5e016683a4bdcb311a09dcb04` |
| UPSTREAM-INPUTS.json | 3,509 | `92d4e25f0fe1ce577751924abcee9e25f6b35dffa6c1bd551b84c033267b4350` |
| SEAL-R18B.json | 5,575 | `07ce06853c0f220cb25cb5114ee9c3d40b129ca318a134d2496e44393dc54994` |

## Disk observation and non-blocking discrepancies

The current disk gate passes after toolchain restoration with **3,199,381,504 B** margin, as detailed in the B02 closure section. Earlier low-space samples and the former B02 failure remain historical observations. Actual admission must still recheck free space; free space is not reserved.

Other inherited non-blocking discrepancies:

1. Carrier template/lane opportunity fields still name `C01-FULL1-REPLACEMENT-02`. They do not encode the separately authorized single FULL1 retry. The direct validator executes spec.argv and does not read those opportunity fields; this review does not approve a carrier route or treat legacy metadata as dispatch authority.
2. Package root and owner-home remain 0755; cache/config/data are empty 0700. Sealed file modes match their pins. These directory modes are not predicates of the reviewed PREPARE/direct-validator path.
3. The original r18 plan's payload pin remains historical. Active r18b payload/source/qualification/embedded argv/seal all consistently use the new bytes. Q's proposal remains PENDING_INDEPENDENT_AND_ROOT, as explicitly allowed; active root declarations supersede it and pass the no-PENDING predicate.
4. Retry provenance strings still name the consumed r17j attempt. They are explanatory metadata; runtime roots point to fresh r18b run-01. No source from either failed/rejected lane is reused as an executable closure.

## Disposition

**PASS for the reviewed static rebind and current admission inputs; B01, B02 and B03 are CLOSED; blocking: [].** No new blocker was found. The r18 rejection is preserved, not retroactively changed. The single-attempt/no-in-lane-retry scope remains intact. This review grants no execution authority and cannot guarantee future disk, environment or runtime conditions. No restoration, cache cleanup, package mutation or production action was performed by this reviewer.

This review did not run the fresh sandbox-exec ability probe, PREPARE, validator, FULL1, PG, provider, carrier or full R4 suite. Exact owner environment remains an invocation requirement. Fresh runtime envelopes, scheduling and cleanup outcomes cannot be certified before execution. Reserve checks establish adopted arithmetic/pins, not a new empirical capacity measurement or sufficiency proof. Historical whole-run-tree immutability beyond the checked artifacts is not reconstructed. No production/B1/M1 acceptance or launch authority is granted.
