# r18c full1 lane rebind — independent review
**PASS**
blocking: []

Independent static review on 2026-11-18. The r18c lane construction corrects the r18b HOME-mode defect without changing the accepted source, qualification, payload, resource policy or argv semantics. No new static blocker or deterministic reason for a repeat failure before command 0 was found. This is a lane-rebind review, not a business-test result or new execution authorization. The r18b failure was a bootstrap admission failure, not a B1 business-test failure.

Only this Markdown report and its companion JSON were written. No PREPARE, ROOT-OWNED-VALIDATION, builder, launch, PG executable, provider, carrier, sandbox ability probe, project test or Git write was run. Checks used standard-library byte reads, JSON/AST inspection, directory metadata, source-manifest expansion, read-only Git identity queries and a process snapshot. Project/package modules were not imported or evaluated. The previously accepted 20-control result is inherited from the pinned r18b review; those controls were not rerun.

`REV` denotes `prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions`; `P = REV/r18c-full1-release-01`, `L = P/lanes/full1`, and `Q = REV/r18b-source-refresh-01/qualification`.

The prior Markdown review independently matches the supplied **15,151 B / f36c13b4488e114e688c92170d5d5680fe28191e01e340063fc5aa181cd06218**. Its companion JSON supplies the historical package and qualification inventories used below.

## r18b failure and preservation

The preserved `run-01/owner/command.stderr` is exactly the 21 bytes `b1_full_private_home\n`; stdout is empty. `command-result.json` records exit 2 after **0.028753958999914175 s**, a reaped leader, group GONE, no cleanup errors and no signals. Intent environment and result argv exactly match the r18b literal spec. The run tree contains only its nine owner evidence files; there is no guardian directory, worker evidence or B1 command-intent tree.

The embedded bootstrap and live `v25/harness/m1_b1_outer.py:339` require HOME to be an absolute, resolved directory within this workspace's `prompt-exports`, with permission bits exactly 0700. The preserved r18b HOME remains **0755**, while its cache/config/data children are 0700. Failure occurs at this predicate, before Python-closure runtime validation, native process observation, bootstrap stdout, payload execution or any B1 command. Consequently **zero B1 commands and no lane-started PG/provider/carrier activity** are supported by the actual argv, stderr, empty stdout and control flow, rather than by absence of a result alone. The launcher failure is the consequent missing-terminal-evidence read, not another business failure.

All **17 original r18b package files** and **12 Q files** retain the exact size, SHA-256 and mode recorded in the earlier independent JSON report. Both r18b and r18c seals pass all 16 member checks. The failed r18b lane still has its ROOT-RELEASE, 13 preflight files and nine owner evidence files. Its HOME was not chmodded and no in-lane retry artifacts appeared. Inventories of r18b, r18c and Q, totaling **84 file/directory entries**, were equal at the beginning and end of verification, including file bytes, modes and sizes. Timestamp observations also matched at the tool transport's numeric precision; the JSON records exact final nanosecond timestamps as decimal strings.

The r18c builder has no write destination in r18b or Q: its explicit write/jwrite destinations are under the new R18C/L18, its writer uses O_EXCL and O_NOFOLLOW, and it rejects an already existing r18c root. This, the historical hash matches, and preserved failed-run layout support that r18c construction did not mutate r18b. There is no separately supplied pre-r18c hash inventory for the newly generated r18b run evidence; retrospective whole-history immutability is not claimed. The companion JSON records current hashes of every owner evidence file for subsequent comparison.

## Exact delta and live construction

All **17 corresponding package files** compare exactly after replacing the lane/revision names, revision status/schema/source-refresh labels, and the independently checked resulting package hashes. No other byte differences remain. Five files are byte-identical without normalization: PREPARE.py, PREDECESSOR-ACCEPTANCE.json, RESERVE-ADMISSION.json, ROOT-CANDIDATE-RELEASE.json and STATIC-READ-PINS.json. The validator changes only its inline spec path/hash at line 52; its source aggregate and executable logic are unchanged.

The builder `prompt-exports/v25-r18c-build-20261118-01/BUILD-R18C.py` is **17,059 B / 0bdf034e7e01478b6999bd580cbb0b92b581603966523b6137fca833088971f9**. Read-only inspection confirms `os.umask(0o077)` at line 18, explicit HOME `mkdir(mode=0o700)` at line 76, and XDG-child `mkdir(mode=0o700)` at line 78. It was not executed by this review.

| Directory | Live mode | Result |
| --- | --- | --- |
| P | 0700 | Directory, no symlink |
| P/lanes | 0700 | Directory, no symlink |
| L | 0700 | Directory, no symlink |
| L/owner-home | 0700 | Absolute/resolved, inside prompt-exports |
| L/owner-home/cache | 0700 | Empty directory |
| L/owner-home/config | 0700 | Empty directory |
| L/owner-home/data | 0700 | Empty directory |

The owner environment has **exactly 14 keys**, with no additions or omissions:

- HOME = the absolute r18c `L/owner-home` path.
- XDG_CACHE_HOME, XDG_CONFIG_HOME and XDG_DATA_HOME = its cache, config and data children, respectively.
- PATH = `/Users/wxl/.local/bin:/usr/bin:/bin`.
- LANG = C; LC_ALL = C; TMPDIR = /tmp; PYTHONHASHSEED = 0.
- PYTHONDONTWRITEBYTECODE, UV_OFFLINE, UV_NO_SYNC and UV_NO_ENV_FILE = 1.
- __CF_USER_TEXT_ENCODING = `0x1F5:0x19:0x34`.

Worker environment is exactly that dictionary plus V25_B1_GUARDIAN_ROOT pointing to r18c `run-01/guardian`. The literal outer argv has **43 entries** and worker argv **45 entries**, both identical to accepted r18b after lane-path substitution. Embedded bootstrap source is unchanged, embedded payload suffixes match the live source bytes exactly, argument payload size/hash fields agree, and both embedded Python strings parse successfully. No argv was executed.

No r18c `run-01`, `preflight-01`, ROOT-RELEASE.json, carrier-01 or I12-CALLER.lock exists. The complete package contains exactly the seal's **16 members plus SEAL-R18C.json**, with no extra files or symlinks. Every sealed file is 0600.

## Source, qualification and pin graph

Independent expansion of the current B1 source manifest, including its current file set, exactly reproduces Q/CANDIDATE-SOURCE.json: **751 files**, aggregate **db592937817e39bd133a3488b8ade0e7838efb488d39a6c4af7082e442b3d903**. Thus the accepted discovery predicate requiring immediate_errno == 0 and its tests are unchanged. Outer payload remains **68,919 B / add9111815564ed98861c8683baf6f6f7f9c1c33cea04d04f9bde8af52258179**.

Q is reused in place, not regenerated. All 12 qualification files match the prior independent inventory, including the formal combined capture, external identity, R4 inputs, receipt and script. The R4 input hash matches the receipt's binding_inputs_sha256. R4, reserve, external declaration/binding, Python closure, payload and worker payload references are unchanged in the normalized spec/package. Reserve remains **2,478,190,592 B = 168,787,968 B payload + 2,309,402,624 B metadata**, with zero reserve delta. No R4 suite, reserve consumer or B1Inputs capture was executed in this review.

The package JSON and literal Python dictionaries contain **306 checked pin occurrences over 165 unique paths**; this count includes repeated AST literal occurrences. Extending byte/size/mode checks through qualification documents, the 112-row installed Python closure and both seals yields **3,511 pin occurrences over 1,754 unique paths**, with **zero mismatches**. Source-manifest remeasurement is additional to those pin checks. The package manifest's 26 rows and STATIC-READ-PINS' 55 rows are included. No active r18c package text references `r18b-full1-release-01`; r18b qualification references are expected and live. The only r17j lane references in the package are retry/parent explanatory fields in R18C-DELTA, ROOT-ADOPTION and LITERAL-SPEC. None is an executable, closure or runtime root. Qualification capture history may name the earlier r17j spec; this is retained history, not a current run-root load.

| Artifact | Bytes | SHA-256 |
| --- | ---: | --- |
| LITERAL-SPEC.json | 136,572 | e8de1cd0a62db64d02281bc1789f23c422b7da8939ce49a963442b583c1896c6 |
| ROOT-OWNED-VALIDATION.py | 21,653 | 1c1d81a8033249ec4f32b00412d0b6961f35a6d3bd81c1e3c57756e570b18bae |
| PACKAGE-MANIFEST.json | 8,747 | 7070a53473fee08743a29ec790e211e8272d04e5bdaa567e595efc222a4feca6 |
| UPSTREAM-INPUTS.json | 3,509 | 23967c2184cef2fdff1dd94896fda49da6ce9db64ebbf9f67cb9945825c15ff9 |
| SEAL-R18C.json | 5,575 | 6cba17b388656f676ca491407e3062715b569c49c14cd6d360ee95ac44757151 |

All five supplied pins match. Validator line 52 pins the live r18c spec; ROOT-OWNER-LAUNCH and PACKAGE-MANIFEST pin the live validator. The companion JSON includes all 17 package-file records.

## Current admission observations and limits

At **2026-11-18 15:53:17 +08:00**, available space was **19,454,951,424 B** on device **16777229**. Subtracting reserve leaves **16,976,760,832 B**, exceeding the 13 GiB gate (**13,958,643,712 B**) by **3,018,117,120 B**. All seven fixed Rust 1.96.0 tool files independently retain the prior reviewed size/hash/0755 mode, with no symlink components and stable metadata during reads. sandbox-exec and ps exist. No tool binary or sandbox probe was executed.

Read-only Git identity matches the spec: HEAD **324ca7396b7f72ce5de8555766162bed618a630f**, branch **v25/m1-b1-closeout-2026-11-15**. UID is 501. A read-only process snapshot found no blocked PG/build executable. These observations establish current static prerequisites, not future resource reservation or a dynamic runtime guarantee. Fresh PREPARE/freeze, root release and exact-environment invocation remain required by the existing workflow; their intentional absence is not a package defect. This report neither supplies those artifacts nor changes the single-authorized-launch/no-in-lane-retry scope.

## Non-blocking discrepancies

1. **Prior review correction:** the r18b PASS report called HOME 0755 non-blocking because it was not a PREPARE/direct-validator predicate. That assessment missed the full-entry bootstrap predicate reached by the validator's child. The 0755 mode was a real launch blocker for consumed r18b; it is corrected in r18c. The prior reports remain untouched.
2. **Failure-record filename:** the investigation describes the missing read as `run-01/guardian/batch/result.json`. The preserved traceback points to validator line 171, which actually reads `run-01/guardian/outer-result.json`. Both are absent because bootstrap never entered the payload. This documentation mismatch does not change the root cause or zero-command conclusion.
3. **Inherited provenance labels:** retry/parent fields still describe r17j, source-change metadata and builder comments describe the earlier source refresh, adoption metadata retains 2026-11-17, and carrier opportunity metadata remains C01-FULL1-REPLACEMENT-02. In particular `no_source_change: false` is relative to the older baseline, not the r18b-to-r18c delta. These are inherited explanatory labels, not evidence of a new r18c source change or authority for another attempt. Carrier dispatch is outside this review.
4. **Additional directory hardening:** umask 077 also changes the package root and `lanes` directory from r18b's 0755 to r18c's 0700. Thus the filesystem delta is slightly broader than HOME alone; access for the same owner is preserved, file modes remain pinned, and this is non-blocking.
5. **Inherited qualification status:** the qualification proposal's PENDING_INDEPENDENT_AND_ROOT wording and historical source/payload references remain historical. The accepted r18b qualification, unchanged active declarations and live r18c pins determine this review; no historical status string is treated as launch or business acceptance.

**Disposition: PASS; blocking: [].** The actual HOME construction defect is corrected, accepted inputs are preserved, and no additional static command-0 blocker was identified. Business/runtime outcome remains untested by this review.
