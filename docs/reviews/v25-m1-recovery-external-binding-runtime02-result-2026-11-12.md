# v25 external-binding runtime-02 — preparation stopped

2026-11-12. **STOPPED BEFORE FREEZE; controls NOTRUN; actual qualification NOTRUN.** The single runtime-02 preparation attempt exited 1 in the newly rebound predecessor-list check. No repair/retry or part launch followed. This is not a control FAIL/PASS, external acceptance or R3/B1 release. PG NONE; B1 UNVERIFIED; M1 INCOMPLETE.

## Identity, authorization and admission

The persistent worktree remains `wt_e291d972bddfb721be1f602c223ba24a0527c67cfe64f9c35c6bc3a3ae98169b`, physical root `/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d`, branch `v25/m0-baseline`, HEAD `324ca7396b7f72ce5de8555766162bed618a630f`. The coordination log's “External preparation resource stop and seven-root storage recovery” section authorized only the new append-only runtime-02 with unchanged reviewed joint742 source `f2788163e9b4d03ac5b15e46d581ebffb06338bf5945965448dc8d2789cc8447`, reviewed 72 controls, 17 fixed parts and original budgets.

The actual new admission read in `runtime-02/ADMISSION.json` observed **28,554,481,664 free bytes**, threshold **8,589,934,592 bytes**, from `os.statvfs(BASE).f_bavail=6971309` × `f_frsize=4096`. UTC epoch ns interval: **1794478786847419000–1794478786847454000**. This was sufficient; this attempt did not stop for storage. Root subsequently supplied its separate 28,938,756,096-byte reading at 1794478796905243000. Neither reading backfills runtime-01's historical failure.

## Append-only preparation and static inspection

Only `prompt-exports/v25-m1-recovery-external-binding-20261112-01/runtime-02/**` and this new report were written. Original formal source, 72 controls, runtime-01 failure/report, static report/review/pins and old declaration were not modified.

META was rebound to runtime-02; its protection list added the entire runtime-01 and retained the old failed report, excluding only the newly authorized runtime02 result path. PART and the initial LAUNCH body were copied byte-for-byte. PREPARE gained exact old-failure preservation checks; the new BATCH-CONFIG created a fresh deadline. Budgets remained group15s/driver240s/total1800s/private128MiB/output32MiB/RSS2GiB/free8GiB. Approved Python flags, exact CF environment, original outside-guard finite owner/network guard, write/spawn denial hook and Darwin typed-metadata/xattr helper were retained.

Pre-freeze static inspection caught a missed literal `runtime-01/PART.py` in the first bootstrap copy. That unrun copy was preserved; path-only `BOOTSTRAP-runtime02.txt`, `LAUNCH-runtime02.py` and `PREPARE-FREEZE-runtime02.py` were appended, with the exact active selection documented in `STATIC-REBIND-FINAL.json`. No child or freeze had run before this static correction. The sole preparation invocation used the suffix version.

## Exact preparation failure

Issued command: sanitized `/usr/bin/env -i ...` with the private runtime-02 wrapper-home/XDG/TMP paths, `__CF_USER_TEXT_ENCODING=0x1F5:0x19:0x34`, offline/Python settings, then approved Python `-I -S -B` and `runtime-02/PREPARE-FREEZE-runtime02.py`; cwd was the physical root. The exact issued argv/environment are in `PREPARE-FAILURE-OBSERVATION.json`. Tool session **3704**, initial chunk `002488`, final chunk `f0b675`, **exit 1**:

```text
PREPARE-FREEZE-runtime02.py:27
assert all(current[k]==r[k] for k in current),('runtime01_predecessor_drift',str(q))
AssertionError: ('runtime01_predecessor_drift', 'prompt-exports/v25-m1-recovery-external-binding-20261112-01')
```

The old sealed manifest serializes paths relative to the worktree. The added check constructed `q=Path(r['path'])`, then compared it with absolute BASE before the intended parent exclusion. That comparison is false. The assertion therefore checked the private **parent BASE**, whose authorized new runtime-02 child necessarily changed directory metadata; it did not identify a changed runtime-01 file. This preparation-path error was missed in static inspection. No correction was applied after the failure.

Read-only failure localization found exactly these parent differences against the prior seal:

| Field | Old sealed parent | Current parent |
|---|---:|---:|
| st_size | 384 | 416 |
| st_mtime_ns | 1794477000391851846 | 1794478786847566231 |
| st_ctime_ns | 1794477000391851846 | 1794478786847566231 |

The other **32 old sealed rows** matched full recorded typed metadata, xattrs, file bytes and allocation. Old runtime-01 failure-manifest SHA remains `1c6ee0b6eef3ba694b8e6456e92d5a55f1dabc12540c3b6c604dd5dfee8cee7d`; all five formal source pins still match the accepted static pins. These are targeted preservation/localization observations, not an independent passing-delivery audit.

Preserved combined tool output: `runtime-02/PREPARE-FAILURE-TOOL-OUTPUT.txt`, **512 bytes**, SHA256 `a4bd5ea316489ce07ecb7815c53586bd9d1cd77a64f296f6ef2abbececd177bb`. It is not a separately captured original stderr stream. Failed-process actual sys.orig_argv, PID/PGID/birth, independent reap/group observation, and separate stderr size/SHA are **NOT_CAPTURED**. The exec tool reported completion/exit1. The original finite owner was never invoked, so no owner cleanup success or GONE is claimed.

`PREPARE-FAILURE-OBSERVATION.json`: **22,282 bytes**, SHA256 `29e356df9eb35c1f25568261ab6314cc9337293a7beaa348342efd0686bc246b`. It contains raw pins, issued argv/cwd/environment, exact comparison issue, parent deltas, old-row preservation results, five source pins and a typed created-path inventory.

## Remaining state and handoff

FROZEN.json, driver-01, controls-01, independent-audit-coordinator and every part RESULT remain absent. The fresh BATCH-CONFIG exists but was never used to admit a part. **Zero managed business children** were launched; there are no managed spawn/owner terminal artifacts. No frozen readset/protected before-after result is claimed. All 72 controls and the complete 1443 transition +2898 epoch/eight-chain qualification remain NOTRUN; the 253 nonpackage rows and 1095 p0 non-read_paths byte limits remain unchanged obligations.

New paths were created under umask0077, directories0700/files0600/O_EXCL; no chmod or overwrite occurred. Final exact paths, typed metadata/xattrs, allocations, report pin and the named manifest self-record exclusion are retained in `runtime-02/FAILURE-DELIVERY-MANIFEST.json`. No passing-delivery audit machinery or selfcheck was run for this unstarted batch.

Root owns the next failure review and any explicit correction/new execution authorization. There is no automatic retry, budget change, source fix, real B1 capture, PG, Cargo/full, provider/network, archive/restore/pack or Git write, and no R3/B1 release.
