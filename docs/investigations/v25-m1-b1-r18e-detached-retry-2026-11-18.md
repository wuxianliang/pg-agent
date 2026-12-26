# v25 M1/B1 r18e — same-source detached FULL1 retry

Date: 2026-11-18. User explicitly authorized a new r18e lane after the consumed r18d run was interrupted. Worktree branch: `v25/m1-b1-closeout-2026-11-15`; HEAD: `324ca7396b7f72ce5de8555766162bed618a630f`.

## Read-only predecessor audit

The coordinator read the r18d resume prompt, source-order investigation, independent review (b), and the three guardian terminal records in the requested order. `abort-before-cleanup.json` identifies `guardian.parent_identity` / `ContractError` / `b1_resource_monitor_failed`. `outer-result.json` records exit -15, classified exit 2, all registered processes gone, no cleanup errors, and 23 nested terminal records: 21 exit 0 and two expected exit 101 negative feature checks. The resume prompt incorrectly described the last two as cancelled: both original inner result records say `cancelled=false`, no signals, no timeout or monitor failure; stderr contains respectively `a1_transport_features_mutually_exclusive` and `a1_transport_feature_required`, exactly the `expected=101` diagnostics in `v25/harness/m1_b1_build.py:206-207`. This correction does not modify the old handoff or evidence. `launcher-failure.json` says `b1_guardian_batch_unverified`; no batch result exists. These records support interruption after loss of the owner, not a demonstrated gate failure. They do not identify the external actor that terminated the owner. No source repair is justified by this evidence.

All 752 source rows were independently read and hashed from disk; zero size/hash mismatches. Canonical row aggregate remains `6c7f57a782131b0538b458f36f17ad51ce089236f55a6a9361a7190fcb42cd2e`. `m1_b1_regression.py` remains `7fc46402d4dc4d8e198e304b60edd405e151b734818960731c0f0861dba48ad8`. No qualified source file was changed. r18d's consumed run and package remain preserved.

## New package

Revision: `prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r18e-full1-release-01`.

- The builder is `prompt-exports/v25-r18e-build-20261118-01/BUILD-R18E.py`; writes use O_EXCL/0600 under private directories.
- Qualification remains the existing `r18d-source-refresh-01/qualification` chain. Source delta is zero.
- `campaign_retry_of`: `r18d-full1-release-01/run-01`.
- Reason: `parent owner/shell terminated during run; guardian aborted at guardian.parent_identity; no gate failure`.
- Seal: `282c10877b626bb37322ac9e4817ff9ce26669ea8ab62944c5fab4fe7e4be290`, 16 members.
- Spec: `af4963e3ebcb2c3d81c94935a3e402cc3156448ae5ad2e46a35f2f44044c2899`.
- Root-owned validator: `0a024ffbc2047c837d0521f6d53662fb7c845e4d02e69df03c575234e8148493`.
- Upstream: `f547be09387b42b13e3a743bf82c739be3935ab52dfaaf15137dd69263909c97`.
- Coordinator recursively checked 288 pin occurrences in the new JSON package against disk: zero mismatches or missing files. PREPARE remains byte-identical to r18d.

## PREPARE and hosting corrections

The resume prompt's abbreviated PREPARE command omits a required argument. The unchanged PREPARE asserts `--root-inputs-sha256` and its actual upstream hash, after creating the preflight directory. The authorized single PREPARE will therefore include that argument, with `umask 077`, repository cwd, and `/Users/wxl/Projects/pg-agent/.venv/bin/python -I -B`.

This macOS host has no `setsid` executable. The equivalent launch uses Python `subprocess.Popen(..., env=spec['environment'], start_new_session=True, close_fds=True)`, stdin `/dev/null`, and stdout/stderr redirected to a fresh 0600 `launch.log`. The short launch command returns immediately. A disposable three-second probe survived its launching tool command and reported PPID 1, PID=PGID=SID=10596; its record is `prompt-exports/v25-r18e-build-20261118-01/DETACH-PROBE.json`. This validates the detachment mechanism, not the FULL1 result.

## Host disk admission changed during review

At approximately 20:24–20:25 +08:00, free space fell from about 18.47 GB at package creation to 15,598,288,896 B. The exact FULL1 requirement is `13,958,643,712 + 2,478,190,592 = 16,436,834,304` B, leaving an 838,545,408 B deficit at that observation. This is a host admission failure, not a source or package failure; PREPARE has not been attempted.

Read-only inspection found that Chrome recreated `/Users/wxl/Library/Application Support/Google/Chrome/OptGuideOnDeviceModel/2025.8.8.1141` at 20:18:44 +08:00. Its parent occupies 4,186,132 KiB according to `du -sk`; it is the same regenerable model cache recorded in the r18d cleanup report. New r18e build/launch artifacts and the package together occupy less than 0.4 MB. The coordinator requested authorization to delete only that exact model-cache directory; no cache has been removed in this session. Existing evidence, tools, source, and old lanes remain untouched.

## Independent review outcome and required follow-up

The independent report `docs/reviews/v25-m1-b1-r18e-full1-independent-review-2026-11-18.md` records **static package PASS / runtime admission FAIL**. In addition to its observed disk deficit, it found the decisive device mismatch: current root `st_dev=16777231`, whereas unchanged PREPARE line 107 and ROOT-OWNED-VALIDATION line 65 require `16777229`. The coordinator independently confirmed that the worktree, main checkout and `/System/Volumes/Data` currently all report 16777231. No PREPARE or launch was attempted.

The old external declaration `r17-wi3-rss4gib-01/qualification/EXTERNAL-R17-DECLARATION.json` also binds `current_device=16777229`, `previous_device=16777226`; changing just two assertions would therefore be insufficient and would not constitute qualification. A bounded read-only metadata comparison across its 1,443 file rows plus 2,898 package rows found all 4,341 entries present on device 16777231, with zero differences in inode, size, mtime, ctime, mode, uid or gid. This comparison did **not** rehash all external bytes or recheck all xattrs, and is not a new external qualification.

A later free-space observation was 17,718,824,960 B, above the combined start requirement of 16,436,834,304 B. Space is dynamic; the earlier disk FAIL remains a valid historical observation. No cache was deleted, and cache removal is no longer necessary at that later reading. Device binding remains unresolved regardless of free space.

Proposed follow-up, before any execution:

1. Preserve this sealed r18e package, its FAIL review, and all consumed predecessor evidence unchanged.
2. Establish a fresh device-binding revision: recheck all external file/package byte hashes, metadata, xattrs and exact sets, current Python/tool/cache closure, volume/topology and reserve assumptions. Only a device-number-only transition may be treated as such; stop on any other drift.
3. Keep the same 752-file source and frozen regression bytes. Create a forward external declaration and qualification receipts, then a fresh lane with all affected argv, pins, PREPARE/validator device contracts, reserve bindings, delta and seal derived from the verified current epoch. Do not blindly replace the old device literal or reuse qualification as if its device were current.
4. Obtain independent review of that concrete revision, remeasure free-minus-reserve, then perform exactly one PREPARE and one detached FULL1 launch. No in-place retry or editing of consumed runs.

The device transition requires a broader environment-binding repair than the original same-input lane relabel. This session stops before that repair; no source, device assertion, external declaration or old qualification has been changed, and no staging, commit or push has occurred.

## State at package creation

Independent prelaunch review is pending. No PREPARE, run directory, or ROOT-RELEASE exists in r18e. No full result, B1 acceptance, M1 completion, staging, commit, or push is claimed. Subsequent execution outcomes must be recorded separately; the package's unrun fields describe its creation-time state.
