# r18g preview03 corrections and reserve — independent disposition

2026-11-19. **Scoped PASS for the enforced logical output bounds and the explicit548864-byte incremental allocation-policy proposal; CHANGES REQUIRED for final package terminal closure.** The resulting proposed R is183848960 B. This is independent support for a bounded numerical policy under its stated assumptions, not root adoption, an APFS theorem, a capacity admission, package acceptance or runtime evidence. **B1 UNVERIFIED.**

This follows the immutable preview01 review without editing it. Only this new report was written. No tests/controls were rerun; no source, renderer, lane, PREPARE, launch or archive mutation occurred. The builder's actual56-control receipt is now available and reviewed, so those controls are no longer pending. One narrowly identified terminal-failure integration issue remains before final package acceptance.

## Exact scope and evidence

`ROOT = /Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d`

`BUILD = ROOT/prompt-exports/v25-r18g-e11-rss4-build-20261119-01`

`P = BUILD/PREFIX-RENDER-REVIEW-03`

The reviewed preview has28 files /442232 payload bytes. Its logical final destination is the fresh `r18g-e11-rss4-prefix-release-01` revision; physical preview bytes are not runtime files.

| Artifact | Bytes | SHA256 |
| --- | ---: | --- |
| BUILD/PREFIX-RENDERER-R18G-V3.py | 50392 | `c5c37535217c7e71cb8736f627e8819044c6b87307269a3c321e496b5bfb7cc5` |
| BUILD/PREFIX-DETACHED-OUTPUT-R18G-V1.py | 5487 | `0bbbefd920749100d6f858b2811ba2129b35c723a1aaf0adf9be15d4da7d85b5` |
| P/DETACHED-OUTPUT-POLICY.json | 2703 | `a1ca9aa1b12dd105a670753e6b9bcdd1d31a24d5e5a16f782255613f53974e33` |
| P/RESERVE-WRITER-EVIDENCE.json | 15583 | `d7f4ef9e67ef2c2eb54671821276aff1e9189fbb541c2a42954ec9f621181622` |
| P/lanes/prefix/LAUNCH-DETACHED.py | 7813 | `87a86ed0e2b227ee87e3c052321775e0d408cddbe9823fedbb2dcb9118dc3467` |
| P/lanes/prefix/ROOT-OWNED-VALIDATION.py | 28637 | `022e5790e0f83927b8e727c59f1ecfca82f301351d1e7829858e1ff2dd617da7` |
| P/lanes/prefix/PREPARE.py | 25951 | `172335de98d3ae8750c7fa307875b8709769fa877228f26965b7fd2502c0f246` |
| BUILD/PREFIX-BOUNDED-CONTROLS-RESULT-02.json | 20887 | `0aba8589b187c8b9e3d155c119f942f9c93a9d1e9b81f89ba4f84fa3bae64437` |
| BUILD/PREFIX-BOUNDED-CONTROLS-EXECUTION-02.json | 956 | `e876585afa510f9327b8f89da2657b91114a615edf1486da9bca7cef8d01f4fd` |
| BUILD/PREFIX-CURRENT-DEVICE-01.json | 873 | `b4904f30211e3950d44b329b2cbf3ab40df97c798a606a828213cfdff5a217d7` |

The helper is an exact byte prefix of all three generated scripts and is also delivered as `P/helpers/detached-output-v1.py`. The result receipt's39 distinct file tuples, including28 preview files and8 small control artifacts, were independently hashed and mode-checked with no mismatch. The56 check IDs are unique. No production source manifest or prior qualification controls were recomputed.

## Corrections verified

The helper's `encoded_record` checks encoded bytes, including LF, before opening intent/receipt files. `exclusive_record` retains O_EXCL/O_NOFOLLOW and fsync. Intent4096 B, receipt512 B and preflight identity4096 B are actual enforced limits. PREPARE line326 supplies preencoded, bounded identity bytes to its existing writer; no oversize identity inode is created, although the enclosing preflight directory already exists at that point.

The launcher at lines160–163 prewrites bounded intent, starts the same validator/session topology with stdin/stdout/stderr DEVNULL and close_fds=True, then writes bounded receipt. It no longer owns a regular launch.log fd. `BoundedOwnerLog` alone opens that file, explicitly makes its fd noninheritable, and never rotates/reopens it. Guardian subprocess output still goes to the original PIPE/buffer path. No inherited RLIMIT_FSIZE or production output cap was introduced.

Each progress record is at most512 B; at most482 records are allowed. Diagnostics have a4096-byte record cap and8192-byte cumulative cap. Thus reachable progress plus diagnostic writes are at most254976 B, below the separate262144-byte aggregate guard. Requested bytes are counted before IO; partial writes are non-retried and non-accepting. Unrepresentable diagnostics emit a bounded explicit fallback and set failed=True; diagnostic budget exhaustion raises before writing. Raw error/interpreter output follows DEVNULL, not an alternative growing log.

At generated validator line303, progress exceptions enter the original except/finally block: first_failure is recorded and `finish_group` runs at lines314–315. The helper's outer owner_entry handles startup/terminal exceptions around that original main body; failures do not introduce a new owner process or replace cleanup. Errors raised while formatting/writing an error diagnostic still pass through finally/close and terminate nonzero; raw traceback cannot enlarge launch.log. Logger initialization failure occurs before guardian creation. These observations establish bounded output and fail-closed process behavior, subject to the acceptance-consumer gap below.

## Remaining required package correction — final diagnostic can fail after completion

**Concrete path:** generated `ROOT-OWNED-VALIDATION.py:358–360` checks log.failed, writes the positive diagnostic-prefix `owner/completion.json`, then raises SystemExit(2). Helper `owner_entry:109–112` catches that exit and only then writes/fsyncs the owner_terminal log record. A terminal write/fsync error therefore occurs **after completion is already present** and exits the owner nonzero. A terminal line can even have reached disk before fsync raises.

The unchanged prefix reader `_check_completion` at lines297–320 checks `guardian_actual_exit==2`; `_check_owner`'s command-result check at lines394–403 likewise observes the guardian command. It does not consume launch.log or the detached owner's final process exit. The preview's declared acceptance inputs do not supply a concrete new consumer that closes this last-output failure path. A generic requirement for an independent actual-exit record is not yet an implemented join. Checking only that a terminal JSON line exists would miss the write-succeeded/fsync-failed case.

This does not invalidate the finite byte bound or its reserve arithmetic. It does prevent declaring all logger failures non-accepting at the final package-consumer level.

**Smallest concrete fix:** arrange for all mandatory terminal log output and its flush/close to succeed before committing positive completion, and ensure owner_entry performs no further mandatory log IO after that commit. Preserve original cleanup and original completion schema/47 reader bodies. Alternatively supply a concrete independent final-owner-exit/error consumer that rejects this path; do not silently substitute guardian exit for owner exit. A new output file would need its own accounting, so the ordering fix can be smaller.

The existing56 controls check clean SystemExit(2), startup failure, count/diagnostic exhaustion and progress cleanup, but do not exercise a terminal write/fsync failure after completion. After the correction, a new narrowly targeted control should prove that terminal-log failure cannot leave consumer-acceptable positive completion (or is necessarily rejected by the explicit added consumer). No rerun of unrelated passing production/source controls is requested. Final corrected helper/generated pins and this specific behavior evidence are needed to finish package correction review.

## Actual controls and their limits

`PREFIX-BOUNDED-CONTROLS-R18G-V2.py` is17916 B / `178009faaed55418c5bb2cb8fac1d6e79eac5a0becbaf42321655f6e2e06ae6a`. The saved execution reports actual exit0, empty stderr and56 checks. Its implementation was read, not executed by this reviewer.

The controls cover exact-cap and oversize-before-open behavior for all three JSON writers; one-shot refusal; progress483 rejection; diagnostic exhaustion; generated syntax/internal pins;47 unchanged reader bodies/original obligations; prefix-only predicates; environments; reserve arithmetic; refusal of final render without accepted reserve; and extracted private guard mutations. The original cleanup AST is actually executed with stubbed process/IO calls and a synthetic oversize progress event. This supports control-flow preservation, **not actual process cleanup or lane execution**. Memory-only accepted-reserve fixtures are not real reserve acceptance documents. No APFS capacity measurement is claimed.

The first control execution remains actual exit1: the extracted cleanup fixture omitted `argv`, causing NameError. `PREFIX-BOUNDED-CONTROLS-EXECUTION-01.json` is1113 B / `6c4fc8734a829218924587f4a63c92a4973d5d4c86b03c6f934e26d0931c6ba4`. The separate V2 control script supplied that fixture variable; the successful02 receipt does not retroactively change01 to PASS.

## Independent bounded reserve-policy disposition

The fourth row correctly charges the process-identity file shifted after PREPARE's F check. Receipt's post-Popen race remains conservatively charged. Full allowances apply at both PREPARE and validator F; already materialized bytes are not subtracted as claimed free headroom. Existing private parent directories and no rotation/clone/hardlink/xattr/new per-output directory remain explicit assumptions.

| File | Enforced logical cap | Proposed allocated/free allowance |
| --- | ---: | ---: |
| DETACHED-LAUNCH-INTENT.json | 4096 | 8192 |
| DETACHED-LAUNCH-RECEIPT.json | 512 | 8192 |
| launch.log | 262144 | 524288 |
| preflight-01/PREFLIGHT-PROCESS-IDENTITY.json | 4096 | 8192 |
| Total | 270848 | 548864 |

The policy is `2 * round_up(cap,4096)` per file. Exact arithmetic:

```
payload_charge       = 168787968
metadata_charge      = 14512128 + 548864 = 15060992
R_unmaterialized     = 183848960
required_F           = 13958643712 + R = 14142492672
```

I accept this as an explicit conservative **bounded policy proposal for these four files**, with unchanged baseline components and no baseline6GiB add-on. The old23 source-writer delta may remain zero, but the total new output delta is548864. Renderer load_reserve and both generated runtime guards now require the positive allowance floor, exact policy/evidence pins, current-source/device join, both-F accounting, arithmetic and explicit root policy adoption. This closes the previous boolean-only accounting gap; the draft's null disposition and false authority flags remain appropriate.

The supplied current-device observation records APFS disk3s1, mount /System/Volumes/Data, st_dev16777231, DeviceBlockSize4096, fragment_size4096 and available_bytes15003521024. The current worktree stat also returned16777231. The initial unsupported arbitrary-directory diskutil request is disclosed; the mounted-volume query exited0. This is a filesystem observation, not an allocation-policy test or admission. Its f_bsize1048576 is an IO sizing field, **not a1MiB per-file allocation floor**.

To assess an actually applicable larger floor without a new probe, I read st_blocks of the eight already-created, pin-verified control files on the same device. Intent-exact4096 B and preflight-identity-exact4096 B each allocate4096 B; receipt-exact512 B allocates4096 B. Count-bound.log246840 B allocates249856 B; diagnostic-bound.log8192 B allocates8192 B. The other three small logs each allocate4096 B. None exceeds its proposed per-file allowance. These are current allocation observations of those specific saved files, not a free-space delta measurement, a future whole-domain peak, or proof that APFS metadata/COW can never exceed the policy. No additional allocation-floor probe is required by the evidence reviewed here merely because f_bsize is1MiB.

A larger applicable measured/adopted floor must still replace the smaller policy row. Exceedance remains REJECT_OR_UNKNOWN_NO_ACCEPTANCE. Root must explicitly adopt this policy and pin current device/accounting evidence in the final disposition; it must not label the doubled allowance a mathematical bound or measured D. The supplied F exceeds the proposed threshold by861028352 B **at that observation only**; this arithmetic is not fresh runtime admission.

## Status to root

The concrete byte caps, same-owner logger design, four-row accounting and numerical reserve proposal have a scoped independent positive disposition. No final controls are missing for those already-reviewed claims:56 actual controls are present. Final package acceptance remains withheld for the terminal-output/completion ordering gap and the subsequent corrected-byte integration. Root adoption, final render/signing, fresh supported F admission and actual prefix execution remain separate. Nothing in this report authorizes launch or supplies runtime/B1 acceptance.
