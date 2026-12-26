# r18g prefix preview — independent reserve/package review

2026-11-19. **CHANGES REQUIRED; reserve and package acceptance withheld.** The concrete unsigned preview has coherent reviewed static joins, but its three detached-launch outputs do not yet have an enforced, completely accounted capacity envelope. The23 historical writer matches do not justify a total delta_R of zero. This report is a bounded review of the exact preview below, not source, prefix, runtime or B1 acceptance. **B1 UNVERIFIED.**

No tests/controls, PREPARE, launch, provider/PG, pack or storage exploration ran. Only this report was created; renderer, production source and earlier reports remain unchanged. Builder controls/report were still in progress; they are not presumed delivered or passing.

## Reviewed bytes and scope

`ROOT = /Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d`

`BUILD = ROOT/prompt-exports/v25-r18g-e11-rss4-build-20261119-01`

`P = BUILD/PREFIX-RENDER-REVIEW-01`

`REV = ROOT/prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions`

Preview contains24 files /388532 payload bytes. Embedded final paths refer to `REV/r18g-e11-rss4-prefix-release-01`; for preview-local verification only, those paths were mapped to P. This mapping is not runtime substitution or permission to execute the preview.

| Artifact | Bytes | SHA256 |
| --- | ---: | --- |
| BUILD/PREFIX-RENDERER-R18G.py | 40585 | `96c540b36367ec60385898f4b3c1669fcca4a7e6718d69e1384283519efbd58b` |
| P/RESERVE-WRITER-EVIDENCE.json | 15105 | `bffe277083bad4b856a88561b8708de9fdcca4de17c573698e763acc322a9d8e` |
| P/lanes/prefix/LAUNCH-DETACHED.py | 2695 | `aa97f8c04caa64305fc861cc148eb4f51066cbfb1a3e4d8d65e15b6561b8d8c7` |
| P/lanes/prefix/ROOT-OWNED-VALIDATION.py | 19674 | `44cff7de4a53c55c4c45b6d2ca75ee018907907b87736bdde0d8fe8b5c779b60` |
| P/lanes/prefix/PREPARE.py | 18213 | `376d18f55c6dcf702a64e34659f1fd86acf728297235dade239eda9b9d9f0851` |
| P/lanes/prefix/LITERAL-SPEC.json | 134190 | `a1b34b33d750d03df504cd639e5632f5b999b8683684e8b0752ea9271b317d6e` |
| P/lanes/prefix/RESERVE-ADMISSION.json | 2871 | `ef239633ae162a77ddee2e28940b1f7da374a243507029c3e9a5de2f2bc90e0e` |

Independent static verification found no mismatch among35 distinct direct tuples from the manifest, candidate, owner, upstream, source-qualified wrapper and reader-rebind documents. All23 historical writer file pins and recorded AST calls at their recorded lines match. All47 prefix-reader function/class bodies exactly match the accepted predecessor. Outer environment has14 keys and owner-home; worker has15 keys, guardian/python-home and guardian-root, consistent with the explicit guard. These positive findings do not resolve new output accounting.

Current root source qualification is separately accepted: `REV/r18g-e11-rss4-source-refresh-02/qualification/ROOT-SOURCE-QUALIFICATION-ACCEPTANCE-R18G.json`,4834 B / `bc8618665e69f4dc674ddd5ff319af0372f9b43f8440556f03be099cd8913b3c`. It binds source753/9b068 and the reviewed final seven-domain files while package/runtime/launch acceptance remain false. Renderer checks its exact pin and the independent report pin.

## Required correction 1 — close the three new writer bounds

`P/lanes/prefix/LAUNCH-DETACHED.py:28–41` creates intent, opens launch.log, spawns the validator with both stdout/stderr directed to that regular file, then creates the receipt. O_EXCL/O_NOFOLLOW and one-shot behavior constrain file count, not byte growth. The JSONs are streamed with json.dump without a pre-serialization limit. No cumulative launch.log byte limiter is present.

`ROOT-OWNED-VALIDATION.py:149–159` limits the loop wall to14430 seconds, progress frequency to roughly30 seconds, and the guardian stdout/stderr **buffers** to32MiB. That32MiB limit at line156 does not cover the validator's own print at line159 or stderr. The detached launcher connects those outputs directly to launch.log. Uncaught preflight/import exceptions before the validator's guarded body can also emit tracebacks to that file. A finite number of progress events alone is not a complete serialized-byte/error-path bound.

The smallest necessary implementation change is private packaging: serialize both JSON objects to bytes, enforce fixed caps before their O_EXCL writes, and enforce a finite cumulative bound on the actual launch.log output path, including startup/errors. Preserve the existing validator/guardian ownership and cleanup topology. An overflow must be named and non-accepting; it must not bypass cleanup, silently discard mandatory evidence and report success, rotate to an unaccounted file, or create a second attempt.

For the current fixed argv/environment and the existing json.dumps(sort_keys=True) shape, a static serialization calculation gives **2183 B for intent and273 B for receipt**, conditional on timestamps being nonnegative at most30 decimal digits and PIDs at most signed31-bit positive values. This calculation used data only, not launcher execution. Those ranges are not currently checked, so these are conditional shape maxima, not existing enforced limits. Pre-serialization byte caps avoid depending on timestamp-width assumptions.

A concrete small envelope the builder can implement is:

| Output | Proposed enforced logical cap | Necessary semantics |
| --- | ---: | --- |
| DETACHED-LAUNCH-INTENT.json | 4096 B | Serialize once, check exact encoded length before opening; fixed pinned argv/env; one file. |
| DETACHED-LAUNCH-RECEIPT.json | 512 B | Same write-before-cap prohibition; one file; reserve remains charged if spawn occurred but receipt fails. |
| launch.log | 262144 B | Bound the actual cumulative emitted bytes, including failure output; no rotation/retry or bypass through raw/inherited output. |

These constants are a proposed finite policy, not an already accepted reserve or a mathematically unique smallest possible cap. To retain ordinary progress inside256KiB, one possible proof is at most482 emissions of at most512 encoded bytes plus8192 bytes of bounded startup/failure diagnostics:254976 B. The current code does not enforce those per-record/count/error budgets; they must be enforced or replaced with another demonstrated finite strategy. If an unchanged full progress record does not fit, do not silently truncate evidence: select a larger explicitly charged cap or a reviewed auxiliary-progress policy. A lower arbitrary cap could always refuse earlier, so there is no meaningful absolute byte minimum without fixing the required logging semantics.

Do not apply a small inherited RLIMIT_FSIZE to the entire validator/guardian tree as a shortcut: that would also constrain unrelated production evidence files. A Python-level wrapper that leaves an unbounded raw fd/subprocess/error path is likewise not sufficient. The correction must identify the actual writer closure and show that every launch.log write is within the adopted envelope, while retaining cleanup on exhaustion.

## Required correction 2 — explicit stage-aware capacity and device disposition

The historical prefix components are payload168787968 + metadata14512128 = **183300096 B**. `reserve_evidence()` correctly says the old23 writer matches alone do not make the new files free, and leaves acceptance false. However, its proposed R still equals the historical value; `load_reserve()` checking `detached_outputs_accounted=true` plus a pinned document is not itself an accounting proof.

The F boundary matters:

- PREPARE reads free space at line98, before its buffered preflight writes at lines183–191. Static package inputs must already exist at the applicable future F; post-F output must be charged or a fresh supported admission checkpoint must account for it. The new PREFLIGHT-PROCESS-IDENTITY.json is materialized before the later validator free check, so it can be in that later F; it is not automatically in PREPARE's earlier F.
- Detached intent is fsynced before validator Popen and therefore exists before validator's reserve-adjusted free check at line110.
- Detached receipt is written by the parent **after Popen**. Parent scheduling can delay it beyond the validator free check. It cannot unconditionally be classified in_F.
- launch.log is opened before spawn but continues growing after F. An empty existing inode does not pre-account its future contents.

The simplest correction retains the full three-file reserve at both checks. This conservatively over-reserves already materialized bytes; do not call it an exact minimal remainder or subtract them twice in a claimed measurement. A smaller stage-specific remainder requires an explicit completion/order/identity join proving what is already reflected in F. Current code has no such receipt-before-admission synchronization. No storage measurement or runtime sequencing was executed in this review.

For the proposed4096/512/262144 caps, logical new bytes total **266752 B**. A *candidate allocation/free policy*, following the historical style of a doubled4096-rounded allowance per file, would be:

```
new_allocated/free_allowance = 2 * (4096 + 4096 + 262144) = 540672
payload_charge               = 168787968
metadata_charge              = 14512128 + 540672 = 15052800
R_unmaterialized             = 183840768
required_F                   = 13958643712 + R = 14142484480
```

This is an explicit **proposal**, not an APFS mathematical bound, fresh A/D measurement or accepted current-device result. Historical `FORWARD-CAPACITY.py` and its root acceptance expressly distinguish logical caps from allocated/free policy; their factors apply to their fixed objects and do not automatically authorize these three new inodes. The new accounting must state directory/inode/COW assumptions, same-device applicability, any applicable larger allocation floor, and named reject/UNKNOWN treatment on exceedance; independent/root adoption is still needed. Do not borrow old raw C−B/C−A headroom, double-charge the original payload, add the baseline6GiB, or report the unchanged source-writer delta as the total detached-output delta.

The current preview appropriately keeps reserve disposition null and draft flags false. `render` is blocked without an accepted disposition. Preserve that refusal until the final detached writer pins, output caps/lifecycle, current device evidence and adopted numerical R are joined by the disposition. If the builder chooses another envelope, recompute the explicit logical/allocation/free rows instead of copying these proposed numbers.

## Final package closure still required

After the private correction, regenerate rather than relabel the preview: launcher/validator pins, writer evidence, reserve disposition, wrapper, spec where affected, manifest, upstream and signing inputs must close over the corrected bytes. The new writer evidence must include the three detached outputs and their failure/partial-output paths, not just the inherited23 sites. Review the builder's actual bounded controls for oversize JSON refusal-before-open, log-bound/error/cleanup behavior, no retry/new uncharged files, and exact final pin closure; none were run or presumed PASS here.

No separate defect was found in the reviewed prefix-only dispatch,47 exact reader bodies, source-qualification join or corrected environments. Unsigned candidate/root-run flags and absent final reserve acceptance are intentional pending steps, not a reason to weaken checks. **This preview is not package-accepted or launch-ready.** The remaining substantive correction is the bounded detached-output implementation and its explicit current reserve accounting, followed by the final concrete controls/pins and independent/root package disposition.
