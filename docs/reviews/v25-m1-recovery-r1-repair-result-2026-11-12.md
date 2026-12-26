# v25 M1 recovery — R1 entry03 failed-delivery sealing — 2026-11-12

Status: **FAILED BATCH SEALED / R1 UNVERIFIED / B1 NOT ACCEPTED / M1 INCOMPLETE**.

This document seals the already-executed entry03 failure. It does not resume, retry, repair, or accept any control, and it does not create entry04. Its only positive claim is failed-delivery integrity for the root's independent audit.

## Binding

| Item | Value |
|---|---|
| Execution root | `/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d` |
| Branch / HEAD | `v25/m0-baseline` / `324ca7396b7f72ce5de8555766162bed618a630f` |
| Frozen plan | `docs/plans/v25-m1-completion-recovery-2026-11-12.md`, SHA256 `8065e5cb5e82f8cd39e08129b653b07ba3bc957884d0009765394361753640e6` |
| Entry03 directory | `prompt-exports/v25-m1-recovery-r1-entry-20261112-03` |
| Frozen candidate | SHA256 `98690a35a5863b0a61af49bcdc370ba21b207f7a3f91de3ab4cf36ce3b24b1b2`, 771 readset rows |
| Source at freeze / current | 740 files, aggregate `02bb34d0049eab0315fddf41acb3f39de7bd0124287f8490b06da53112cffd9d`; previous aggregate `191a43c6afd21f2b793208cef28180fb75fd297e3a8019012c6a64f209095bff` |
| Source delta | `v25/harness/m1_b1_outer.py`, `v25/tests/test_b1_recovery_controls.py` |
| Delivery manifest | `prompt-exports/v25-m1-recovery-r1-entry-20261112-03/DELIVERY-MANIFEST.json`, SHA256 `75967be51e6f679511c4f6682c4f66788966ce4a2d547c6ac7451c9489e2689f` |

The coordinator reported no active writer at sealing time. Session provenance: the prior pair `F6807744-9799-4165-9FF5-1FC70C64139A` completed the one authorized batch and then stalled in Reconnecting twice; the coordinator cancelled it with no pending prompt. Cancellation added no attempt and no control evidence. The durable terminal records below show both owned process groups reaped and `GONE`.

## Executed batch — one attempt

| Fact | Observed |
|---|---|
| Authorized batch attempts | 1 (`batch_attempts=1`, `rerun=false`, `source_fix_after_execution=false`) |
| Layers run | `launcher-01` and `driver-01`, each actual exit `1` |
| Case rows executed | 0 of 18 |
| Final raw event | `{"b1_acceptance":false,"reason":"FileExistsError","result_exit":1,"status":"FAIL"}` |
| `F1-DENIALS.json` | absent |
| `run-01/controller-positive-command` | absent |
| `run-01/RESULT.json` | absent |
| Driver stderr | 0 bytes, SHA256 `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855` |
| Launcher stderr | 0 bytes, SHA256 `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855` |
| Driver cleanup | `leader_reaped=true`, `group_gone=true`, `group_observation=GONE`, `cleanup_errors=[]` |
| Launcher cleanup | `leader_reaped=true`, `group_gone=true`, `group_observation=GONE`, `cleanup_errors=[]` |
| Candidate before / after | `run-01/CANDIDATE-BEFORE.json` = `driver-01/CANDIDATE-AFTER.json` = `FROZEN-CANDIDATE.json`, SHA256 `98690a35a5863b0a61af49bcdc370ba21b207f7a3f91de3ab4cf36ce3b24b1b2` |

Driver stdout is exactly three JSON events and ends with the raw event above. Launcher stdout records `actual_exit=1`, `driver_assessment=false`, `stderr_size=0`. The driver assessment remains `status=INCOMPLETE`, `b1_acceptance=false`, `candidate_unchanged=true`, `f1_denials_passed=false`.

The earlier static-freezer defect remains separately frozen: `STATIC-FAILURE-01.json` (SHA256 `982a4885c5c27b6b336ccc6720d5407c8e8a78851000b751a2e0c74ce862d4b8`) has `exit=1`, `batch_attempts=0`, and no freeze write. The corrected `FINISH-FREEZE-02.py` later produced `FROZEN-CANDIDATE.json`; `RESUME-STATIC-RECONCILIATION.json` (SHA256 `3f5dac2cafff3e83300d1d4ac1ce2decd51cc826452f0d7b24010c5b0ea1eb0b`) links that prior failure without rewriting it. No retroactive cleanup or freeze PASS is claimed for the failed freezer.

## Failure localization — raw type only, static cause separated

**Raw observation.** The retained batch event contains only the exception type `FileExistsError`. The conflicting path, `errno`, and traceback are `NOT_CAPTURED`; no diagnostic rerun or source instrumentation was performed. Do not backfill them into the raw record. `FAILURE-DIAGNOSIS.json` (SHA256 `acced5f64b5feaa3ba988b8f08162d59889ec3248f6861d8e8cfee0abc67afc1`) records this limit.

**Static localization (grade S / inference from frozen source and observed artifacts).** The frozen source creates the same private evidence directory twice:

| Source | Line | Text / effect |
|---|---|---|
| `v25/tests/test_b1_recovery_controls.py` | 441 | `s = store(evidence)` — `run()` creates the store for `run-01` |
| `v25/tests/test_b1_recovery_controls.py` | 69 | `return NarrowStore(directory)` — store construction |
| `v25/harness/common.py` | 201 | `self.path = private_dir(directory, root=root)` — `EvidenceStore.__init__` |
| `v25/harness/common.py` | 181 | `path.mkdir(mode=0o700, exist_ok=False)` — `private_dir` refuses the existing directory |
| `v25/tests/test_b1_recovery_controls.py` | 477 | `denial_controls(..., evidence, evidence)` — same directory passed as `cwd` and `directory` |
| `v25/tests/test_b1_recovery_controls.py` | 165 | `store(directory).write('F1-DENIALS.json', result)` — second store over `run-01` in the same constructor |

The inferred conflicting path is `.../v25-m1-recovery-r1-entry-20261112-03/run-01`, which does exist with `CANDIDATE-BEFORE.json`, `DRIVER-ATTESTATION.json`, `PLAN.json`, and `home`. That path is an inference, not a raw exception field. The static path implies the denial loop precedes the failing write, but no `F1-DENIALS.json` exists and no denial PASS is claimed. This is not a case PASS, not a denial PASS, and not an R1 result.

## Delivery and preservation

`DELIVERY-MANIFEST.json` pins the 58 pre-manifest files in entry03 with absolute path, byte size, SHA256, and mode, excluding itself by design; the audit re-adds the manifest path to the expected exact set. It also pins `immutable_before` with all 102 predecessor rows (97 files and directories under entry01/entry02, plus 5 pre-existing docs) using device/inode/size/mtime/ctime/mode/uid/gid and SHA256 where applicable. No predecessor row drifted at manifest generation. `independent-audit-01` is reserved for the root audit and is not part of the delivery set.

Existing entry01/02 evidence, the earlier static-failure record, `FROZEN-CANDIDATE.json`, the batch outputs, and both audit scripts are preserved byte-for-byte. The 740-file source still matches the frozen aggregate and the frozen readset count is 771. No source edit, batch retry, Cargo/PG/provider/full/archive execution, Git write, or new entry04 occurred. This report is a new file outside entry03 and is not included in the manifest.

## Independent audit handoff

| Artifact | SHA256 |
|---|---|
| `DELIVERY-MANIFEST.json` | `75967be51e6f679511c4f6682c4f66788966ce4a2d547c6ac7451c9489e2689f` |
| `AUDIT-FINAL-READONLY.py` (hash-pinned child) | `1fa85d6a453df477280edfffd298d161973c67096e560ccca7c3643b12f5658a` |
| `AUDIT-LAUNCH.py` (coordinator launcher) | `b66127409c97df84cbb9612f287e11e51f9aea8439d8e148b588412bca7cfd25` |
| `LAUNCH-ONCE.py` (historical batch launcher) | `25f87a6b8df6983d72bb37ab2f99d34295f2b168f7a21bef08e18e2e08b83556` |
| `BATCH-FAILURE-01.json` | `7edc40024a63b6e9e8a518f9d183f925496649d0cec074ca1ec6c81811737e6a` |

Exact ready command (run from the execution root; `independent-audit-01` must not pre-exist):

```bash
cd /Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d && /Users/wxl/.local/share/uv/python/cpython-3.12.11-macos-aarch64-none/bin/python3.12 -I -S -B prompt-exports/v25-m1-recovery-r1-entry-20261112-03/AUDIT-LAUNCH.py 75967be51e6f679511c4f6682c4f66788966ce4a2d547c6ac7451c9489e2689f b66127409c97df84cbb9612f287e11e51f9aea8439d8e148b588412bca7cfd25
```

`AUDIT-LAUNCH.py` verifies its own external hash, the manifest hash, the frozen candidate and 771-row readset before project import, then runs `AUDIT-FINAL-READONLY.py` under the original network guard with a no-write/no-spawn audit hook. Exit `0` with `passed=true` means only failed-delivery integrity. Exit nonzero means preserve the evidence and stop; do not repair from this delivery. A separate, explicitly authorized entry is required before any new repair or batch.

## Non-claims

- R1 is not released and no R1 case passed; 0 of 18 rows executed.
- B1 acceptance is false; M1 is incomplete.
- The raw failure path, errno, and traceback were not captured.
- The static double-creation sequence is source inference, not a reconstructed exception object.
- Cleanup `GONE`/`[]` and zero stderr prove process-terminal integrity only, not control behavior.
- No root audit has been run by the sealing agent; the command above is the handoff.
