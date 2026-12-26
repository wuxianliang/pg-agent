# v25 M1/B1 r18f — verified device-only rebind

Date: 2026-11-18. The user explicitly authorized the device-rebinding follow-up proposed after r18e prelaunch FAIL. Worktree remains `v25/m1-b1-closeout-2026-11-15`, HEAD `324ca7396b7f72ce5de8555766162bed618a630f`.

## Scope and preservation

The r18e package passed static review but could not satisfy its old `st_dev=16777229` runtime contract. Current worktree and Data volume report `16777231`. r18e remains sealed and unprepared; r18d run-01 remains consumed and untouched. The retry allocation is still `r18d-full1-release-01/run-01`, whose owner-loss abort was not a demonstrated gate failure. The two inner exit-101 commands were expected negative feature checks, not cancellations.

No file in the 752-row qualified source was changed. Aggregate remains `6c7f57a782131b0538b458f36f17ad51ce089236f55a6a9361a7190fcb42cd2e`; frozen `m1_b1_regression.py` remains `7fc46402d4dc4d8e198e304b60edd405e151b734818960731c0f0861dba48ad8`. No cache was removed.

## Current environment qualification

New qualification: `prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r18f-device-refresh-01/qualification`.

The coordinator used the existing `_binding_observe` predicate to read and hash 3,704 file-row occurrences (3,463,225,679 bytes), check 637 directory-row occurrences, and verify all metadata and xattrs: 4,341 current records total. All records match their old qualified values except device 16777229 → 16777231. The declaration's existing validator schema is retained: fixed historical baseline 16777226 is projected to the verified current epoch. A separate `DEVICE-TRANSITION-RECHECK.json` preserves the intervening r17/r18d device-16777229 declaration and proves the current change is device-only.

The old Python closure's 112 file records match (the initial review brief incorrectly called this 19 inputs); a byte-equivalent closure document is pinned at a fresh path. The prepared Cargo cache matches r18d's preflight record exactly: 125 packages and 7,997 dependency files. Original tool records match on every field other than device. `/System/Volumes/Data` is APFS, device identifier `disk3s1`, volume UUID `D2FF7F10-4765-4C24-9445-3CB06D3D45C3`, 4096-byte device blocks. Existing writer paths, source, topology and reserve values are retained; full1 R is 2,478,190,592 B and delta_R is zero.

The existing `CAPTURE-R18D.py` ran in the installed venv with `-I -B` and explicit fresh declaration/closure pins. Its real `B1Inputs.capture()` and `inputs.check()` both completed, subprocess exit 0. The resulting scope is 1,443 transition files, 2,898 package rows, 8 packages, current device 16777231. This executes the existing exact-set and binding validators; it is not a source-only assertion or B1 acceptance. The old R4 named-function receipt is retained because both source aggregate and named function bytes are unchanged; no R4 suite rerun is claimed.

The qualification helper's first invocation stopped at a `diskutil info` command using the worktree subdirectory. Its already-written five outputs, original helper and failure record are preserved. The corrected invocation uses the actual mount point; it rechecked all earlier predicates and accepted existing partial files only after byte/mode equality, without overwriting them. `CAPTURE-EXECUTION.json` records the subsequent successful actual capture. The final qualification seal covers both the intermediate failure record and final outputs.

`QUALIFICATION-REBIND-R18F.json` SHA-256: `1c24201f9197199c042937cedb589609526ea7e5760095e595ee01f956b56f32`.

## Fresh lane

New revision: `prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r18f-full1-release-01`.

- Seal, 16 members: `308fbec7bf14073ddf8da0f4fb03df2ad53565d960895ca0dcc815015076c3d1`.
- Spec: `12bf47bc625ce445dd96a56a7ed5e30643687e2fc9f07ec8ab52d2af2fef3348`.
- Upstream: `e6349b65ad9c7cd35bd851e91766c4ad07f5e0746f564475e3bd1743c371ba83`.
- Validator: `f162d7343e2581e5f8bb9f9b892e5d50376ffc6af8b1b6edca44e04cef07b253`.

The generated PREPARE and root-owned validator replace the old device literal predicate with a pinned qualification/transition/reserve join. Both enforce the same qualified source, exact external declaration and Python closure pins, the device-only transition, APFS/reserve provenance, and actual current root device. They preserve the original reserve thresholds and all unrelated checks. The source modules are unchanged. Outer and worker argv were regenerated with the existing helper functions and the new external/closure pins; package, root candidate, lane contract, manifest and upstream were repinned.

Coordinator checks: all 291 recursive pin occurrences in the new lane package match disk; both actual device-guard fragments execute successfully in a read-only namespace; Python syntax checks pass. The preserved r18e seal and new qualification seal also match after construction.

## Execution boundary

At package creation, independent review is pending, PREPARE has not run, and no run-01/ROOT-RELEASE exists. Current free-space sample was 17,692,577,792 B; the combined start requirement remains 16,436,834,304 B and must be remeasured immediately before execution.

After independent PASS only: execute the unchanged PREPARE calling convention with the new upstream SHA (one attempt); use the private `prompt-exports/v25-r18f-build-20261118-01/LAUNCH-DETACHED.py` with the actual new ROOT-RELEASE SHA. It supplies the exact 14-key spec environment, starts a new session, redirects stdin to DEVNULL and stdout/stderr to O_EXCL/0600 launch.log, and returns without waiting. No business acceptance, completion, staging, commit or push is claimed here.
