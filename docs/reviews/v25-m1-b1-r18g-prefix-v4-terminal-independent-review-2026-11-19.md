# r18g V4 terminal correction — independent review

2026-11-19. **PASS for the exact V4 terminal-order correction and its bounded reserve-policy disposition.** V4 closes the preview03 defect in which completion could precede mandatory terminal log IO. No implementation or missing-control blocker remains within this reviewed delta. The V4 numerical policy is independently supported for root adoption: incremental allowance548864 B, proposed R183848960 B. This is not root adoption, final package acceptance, capacity admission, prefix execution or B1 acceptance. **B1 UNVERIFIED; M1 INCOMPLETE.**

The user explicitly resumed this review. I read the resume prompt, V4 handoff and checkpoint first. Only this new report is written; prior reports/evidence, source and renderers remain unchanged. No tests/controls were rerun, no helper/runtime entry imported or executed, and no PREPARE, launch, pack, provider/PG or subagent operation occurred. Source753/9b068 and HEAD324ca739 are the root's supplied fresh observations and the accepted QG2 baseline; this review does not repeat their full measurement.

## Exact reviewed pins

`ROOT = /Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d`

`B = ROOT/prompt-exports/v25-r18g-e11-rss4-build-20261119-01`

`P = B/PREFIX-RENDER-REVIEW-04`

`TARGET = ROOT/prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r18g-e11-rss4-prefix-release-01`

| Artifact | Bytes | SHA256 |
| --- | ---: | --- |
| B/PREFIX-TERMINAL-CLOSURE-HANDOFF-R18G-V4.md | 11068 | `5acb1dcc01745258e0f5b319f643e28478fa02c32bdf9ac5334874c83cdd6f36` |
| B/PREFIX-RESTART-CHECKPOINT-R18G-V4.json | 16473 | `3ae7fcedd17b224175df94ab2068bea049500971ae86e9d2acefa4d12d532247` |
| B/PREFIX-RENDERER-R18G-V4.py | 50805 | `1e452ec33ba4a9be2ce6b4541f68ef6a35225ab9128522dc3c92a2132c996677` |
| B/PREFIX-DETACHED-OUTPUT-R18G-V2.py | 7214 | `ad9bac58edaf87d65abb23042f448d56b97b3366a27aa93e3bca79c7b9083c09` |
| B/PREFIX-TERMINAL-CONTROLS-R18G-V3.py | 10852 | `054861f53191fd716f09e2b10ff271e97afec07a082f9d5a564b2c34944f3ddd` |
| B/PREFIX-TERMINAL-CONTROLS-RESULT-03.json | 20507 | `bd93a22a161265780f22b4ba8bf74609a283e82e4205a07e89e3022c08db503c` |
| B/PREFIX-TERMINAL-CONTROLS-EXECUTION-03.json | 1968 | `ac7729cf93e03150f892b5335619220fab03ee9fed4a4f20fac04ce752533228` |
| P/DETACHED-OUTPUT-POLICY.json | 2803 | `f72f3067b68de717c8700c3503de995ce3b618d3fa2b593c1072cdb87f3abaa1` |
| P/RESERVE-WRITER-EVIDENCE.json | 15583 | `2d0158b965a07d7b01dc92107a3bcab8f6d0f6d1e04ad1c9ecc0393789cd1a72` |
| P/lanes/prefix/ROOT-OWNED-VALIDATION.py | 30442 | `b6819b2967073d71206721dd6562cc1c46749539e18d7989a8f2d1d713587a1e` |
| P/lanes/prefix/LAUNCH-DETACHED.py | 9540 | `1d604694de1955b28137f62df5d6abdddc7d0f40b686fef70d9d1d780f1f025e` |
| P/lanes/prefix/PREPARE.py | 27678 | `c44ce2fe8b1f348ca27eaab1a2101c7462d308534aee11c24e81671a201869d0` |
| P/lanes/prefix/PACKAGE-MANIFEST.json | 8394 | `1cec18c1cdefd87399f7878cdf8c4d419b562eac4c837f79506ea98c7cf02b11` |
| P/lanes/prefix/UPSTREAM-INPUTS.json | 4074 | `e36102c675e65a9a8dc87b8c0cfce9440a47bbf6f0aca5c3b985ac7743d5d6cf` |

All42 checkpoint tuples and45 RESULT03 tuples were independently read and checked for size/SHA/mode, with no mismatch; the execution receipt's script pin also matches. All84 internal logical-target pin references in preview JSON were checked against the corresponding preview bytes, with no mismatch. This is offline preview mapping, not runtime path substitution. P contains28 files /449318 payload bytes. TARGET was independently observed absent.

## Why the defect is closed

HelperV2 `finish_terminal` at lines95–114 makes a single terminal attempt. It writes/fsyncs the bounded terminal record, checks the failed flag and closes the stream; only after all succeed does it commit terminal_exit and terminal_closed. Any exception marks failure and propagates. The previous caps, preencoded JSON writers, sole noninheritable log fd and raw owner stdio DEVNULL remain intact.

Generated validator lines396–399 now perform:

```
assert log not failed
finish_terminal(2)  # write → fsync → failed-flag check → close
publish unchanged completion.json
raise SystemExit(2)
```

On successful closure, owner_entry's SystemExit branch checks the terminal exit value without writing, fsyncing or closing the log again; its finally skips the already-finalized log. The generated path therefore has no mandatory log IO after completion publication. On failed terminal closure, positive completion is unreachable; the original owner exception handler records launcher-failure and exits1. The outer helper does not retry a failed terminal record. Cleanup close may still run on an unfinalized failure path, entirely before any positive completion; this is not a retry of terminal publication.

The dormant FULL completion site also receives finish_terminal(0), but prefix-only dispatch remains enforced. This review grants no FULL route or execution claim.

I compared the actual rendererV3→V4 and helperV1→V2 diffs and inspected the generated code. After removing the two new finish_terminal calls and normalizing only literal pin sizes/digests, the generated owner-main AST is equal to V3. Thus original cleanup/control flow and completion expressions are preserved; the new behavior is terminal closure plus necessary pin rebinding. HelperV2 is exactly embedded in PREPARE, validator and launcher. The full prefix-reader bytes remain72352 B / `4d810234fcf046ad26574baad3d050813b36c334cd9ed78b7306b59a7a5f24a0`, byte-identical to preview03, preserving the47 accepted function/class bodies without changing acceptance predicates.

This closes the specific last-log-failure gap recorded in the prior correction/reserve review, SHA `6bc470442bcbe0d625198ef56f0bd6318a164dd60e3c2e75ac173d508cbf8875`. It does not claim to newly prove every unrelated filesystem-failure path or repeat the original package/runtime validation.

## Actual24 controls, not runtime

The saved EXECUTION03 records approved Python -I -B, actual exit0 and empty stderr. Its parsed stdout count/cases exactly match RESULT03. All24 check IDs are unique and PASS. The control script was read: it extracts the actual generated terminal tail, actual sha/put definitions and original exception handlers, then supplies synthetic guardian/source state and injected logger IO. It does not execute the complete owner, PREPARE or launcher and creates no guardian/process. Controls use `SYNTHETIC_CONTROL_NOT_CURRENT_SOURCE`; their completion is not current-candidate runtime evidence.

| Saved case | Actual control exit | Synthetic completion exists | Terminal writes | Log IO after publication |
| --- | ---: | --- | ---: | ---: |
| Clean | 2 | yes | 1 | 0 |
| Terminal write raises | 1 | no | 1 | 0 |
| Terminal short write | 1 | no | 1 | 0 |
| Terminal fsync raises after full line | 1 | no | 1 | 0 |
| Terminal close raises | 1 | no | 1 | 0 |
| Failed flag injected during terminal write | 1 | no | 1 | 0 |

The fsync case specifically leaves the terminal line present while proving completion absent; mere terminal-line existence is not used as success. Failure cases retain launcher-failure evidence and do not retry the terminal record. The clean case traps write/fsync/close after publication and observes none. These actual scoped controls substantiate the corrected order; they do not establish real guardian cleanup, prefix PASS or package acceptance.

Earlier terminal-control attempts remain exit1: EXECUTION01 is1341 B / `efe7c688d233212ea0c1fa811276fd076d3923f28d52d62439fa6a3d1df2eba2`; EXECUTION02 is1342 B / `a8fb02a6c2a2919711bdecec70139aa7836adfe35572eaa5b8fb9bda1ad138b0`. Their clean synthetic case failed; they are not retroactively PASS. RESULT03 supplies the separate successful current evidence. The earlier56-control receipt remains pinned at20887 B / `0aba8589b187c8b9e3d155c119f942f9c93a9d1e9b81f89ba4f84fa3bae64437`; it was not rerun or relabelled as V4 execution.

## V4 bounded numerical-policy disposition

**Independent scoped disposition: accepted for these exact V4 policy/writer bytes and the stated four-file model, pending root adoption.** The only V3→V4 policy changes are helper pin, renderer pin and the explicit terminal-before-completion failure-path statement. Caps, allocation rows, both-F accounting and all numerical values are identical. The terminal correction adds no output file, process, rotation or new directory and needs no extra reserve row.

| Output | Logical cap B | Adoptable allocated/free policy allowance B |
| --- | ---: | ---: |
| DETACHED-LAUNCH-INTENT.json | 4096 | 8192 |
| DETACHED-LAUNCH-RECEIPT.json | 512 | 8192 |
| launch.log | 262144 | 524288 |
| preflight-01/PREFLIGHT-PROCESS-IDENTITY.json | 4096 | 8192 |
| Total | 270848 | 548864 |

Payload168787968 + metadata15060992 = **R183848960 B**; required F is **14142492672 B**. Each file is charged by the explicit `2 * round_up(cap,4096)` policy at both PREPARE and validator F, retaining the conservative treatment of already-materialized files and receipt timing. The23 inherited source-writer delta may remain zero; total new-output delta is548864. Baseline6GiB is excluded.

The previously reviewed device record remains873 B / `b4904f30211e3950d44b329b2cbf3ab40df97c798a606a828213cfdff5a217d7`. Its APFS/device16777231/4096-byte observations support the stated policy applicability; they are not current admission or whole-domain allocation measurements. The prior review's actual saved-control allocation observations remain the limited empirical support, not a future APFS theorem. No1MiB per-file floor follows from f_bsize. A larger applicable measured/adopted allocation floor must still replace a smaller row; exceedance remains REJECT_OR_UNKNOWN_NO_ACCEPTANCE. No new device probe or capacity claim was made here.

For actual root disposition/accounting, use **V4**, not V3:

- output_policy_sha256: `f72f3067b68de717c8700c3503de995ce3b618d3fa2b593c1072cdb87f3abaa1`.
- writer_evidence_sha256: `2d0158b965a07d7b01dc92107a3bcab8f6d0f6d1e04ad1c9ecc0393789cd1a72`.
- Accounting policy tuple: logical `TARGET/DETACHED-OUTPUT-POLICY.json`, size2803, mode384, V4 SHA above. TARGET is absent; the renderer resolves its staged in-memory policy before final materialization. Do not claim the logical path was already a live input during this review.
- new_output_allowance548864; both_prepare_and_validator_F_charged=true; unchanged explicit device/source/lane, budget, review/accounting joins and root policy adoption requirements.

The root's latest reported free15070162944 B is contextual only. This report does not convert it into admission or promise future free space.

## Remaining work and blockers

**No actual blocker remains for this V4 terminal delta or its scoped numerical-policy disposition. No additional control rerun is requested for these claims.** The original ordering defect is closed, and the requested24-control evidence is complete.

Root still must issue real V4 reserve/accounting adoption, materialize the final unsigned target with exact rendererV4, and submit those actual final package bytes for independent review before authority/signing and runtime steps. Preview acceptance fields remain their creation-time false values; this separate report supplies only the scoped independent correction/policy disposition. Final render, final package review, root signing and fresh supported capacity/input admission are outstanding stages, not evidence supplied by the synthetic controls. No prefix/FULL/B1 acceptance or launch authority is granted here.
