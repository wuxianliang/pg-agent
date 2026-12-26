# v25 external-binding runtime — stopped before freeze

2026-11-12. **PRECONDITION STOP; controls NOTRUN; actual full-scope qualification NOTRUN.** The single preparation attempt exited 1 at the original 8GiB free-space prerequisite. This is neither a control FAIL nor PASS. No source repair, retry, freeze, business execution or independent passing-delivery audit followed. External identity remains UNBOUND, B1 UNVERIFIED, M1 INCOMPLETE, PG owner NONE.

## Authorized identity and attempted work

RepoPrompt confirmed persistent worktree `wt_e291d972bddfb721be1f602c223ba24a0527c67cfe64f9c35c6bc3a3ae98169b`, physical root `/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d`, branch `v25/m0-baseline`, HEAD `324ca7396b7f72ce5de8555766162bed618a630f`. Authority was the frozen recovery plan §3.15/§4 and coordination log's “Joint source correction accepted; next bounded execution release”. Authorized joint source: 742 files / `f2788163e9b4d03ac5b15e46d581ebffb06338bf5945965448dc8d2789cc8447`; reviewed five-source and old static-artifact pins remain unchanged. BB49D081's seven accepted static claims retain their execution/proof limits.

Append-only preparation was confined to existing `prompt-exports/v25-m1-recovery-external-binding-20261112-01/runtime-01/`. Original static report/review/pins/declaration and all formal source files were untouched. The fixed plan was one complete 72-control part, eight transition parts and eight package parts, each with original 15s group / 240s driver / 1800s total / 128MiB private / 32MiB output / 2GiB RSS / free≥8GiB limits. No part was launched.

## Exact failure and raw evidence

Issued interpreter: `/Users/wxl/.local/share/uv/python/cpython-3.12.11-macos-aarch64-none/bin/python3.12 -I -S -B`; cwd was the physical worktree root. The issued command cleared the environment with `/usr/bin/env -i`, supplied the explicit private wrapper HOME/XDG/TMP directories, original offline/Python settings and exact `__CF_USER_TEXT_ENCODING=0x1F5:0x19:0x34`, then invoked `runtime-01/PREPARE-FREEZE.py`. The exact issued argv/environment are retained in `runtime-01/PREPARE-FAILURE-COMMAND.json`; they are not presented as a separately observed `sys.orig_argv` from the failed process.

Tool session 15983: initial chunk `624c1e`, final chunk `1bb745`, **exit 1**. Failure:

```text
PREPARE-FREEZE.py:106: private_modes();resources()
META.py:44: assert shutil.disk_usage(P).free>=8*1024**3,'free_floor'
AssertionError: free_floor
```

Preserved tool-output transcript: `runtime-01/PREPARE-FAILURE-TOOL-OUTPUT.txt`, 661 bytes, SHA256 `6e87333c2ecae7104d5694ee7c16bfdfcc5c46c270125492029e642a8763d9c6`. This is the tool-returned combined output copied verbatim, not a separately captured original stderr stream. Original stderr raw/size/SHA, failure-read timestamp and exact failure-read free bytes are **NOT_CAPTURED**. The failed assertion establishes only that its own `shutil.disk_usage(P).free` read was below 8,589,934,592 bytes.

No PID/PGID/birth was captured for the failed preparation process. The exec tool reported completion with exit 1; an independent wait/reap record and process-group observation were not captured. No GONE or clean-up success is inferred from this. The original finite owner was not invoked, so its cleanup record/errors are not applicable; OS cleanup observations remain NOT_CAPTURED.

## Separate post-failure measurement

`runtime-01/POST-FAILURE-READONLY-OBSERVATION.json`, 1,898 bytes, SHA256 `bb45c4a648f2cefb640847c8f10b6eb92d6c6a164ffada8de3c9d8d7b6e39f74`, records a new diagnostic read after stopping. It is not backfilled into the failed assertion:

| Observation | Exact value |
|---|---:|
| Direct `os.statvfs(runtime-01).f_bavail` | 1966788 |
| `f_frsize` | 4096 |
| `f_bavail * f_frsize` | **8055963648 bytes** |
| Threshold | **8589934592 bytes** |
| UTC epoch ns immediately before statvfs | 1794477299626608000 |
| UTC epoch ns immediately after statvfs | 1794477299627861000 |
| Monotonic ns interval | 32889022723458 → 32889023975875 |
| Separate following `shutil.disk_usage(...).free` | 8055963648 bytes |

The diagnostic retains the approved interpreter's actual `shutil.disk_usage` source, which obtains `os.statvfs(path)` and computes free from `f_bavail * f_frsize`. The failed script used `shutil.disk_usage`; the table's direct statvfs and subsequent shutil call are distinct new reads with their own timestamps. Root separately reported a current read of **8048078848 bytes** in the user message; that is another observation, not the failed script's value.

## Preserved state and permissions

`runtime-01/PREPARE-FAILURE-OBSERVATION.json`, 12,365 bytes, SHA256 `6174509860a0dd979f06d712dd835d70d49af51a9d2b4705e29b37024670ce7d`, records the exact created paths with typed metadata, xattrs, size/SHA and allocated bytes. At that observation, the existing private base plus prepared runtime and raw transcript contained **12 directories / 18 files**, **7,188,480 allocated bytes** including directory allocation; every directory was 0700 and every file 0600, with zero mode failures. That count precedes the subsequent diagnostic/observation/command and sealing files; the final manifest records the final exact set. Creation used umask0077 and O_EXCL files; nothing was chmodded or rewritten.

The original nine static artifacts remain present and byte-pinned. New runtime preparation contains META/BOOTSTRAP/PART/LAUNCH/PREPARE-FREEZE, private home directories, BATCH-CONFIG, the fixed QUALIFICATION-PLAN and CHAIN-INPUT-PINS. Their creation is preparation evidence, not qualified behavior or full-scope metadata evidence. Local pre-freeze readset/protected lists were never published and are not claimed as a frozen before/after result.

The following are actually absent: `runtime-01/FROZEN.json`, `runtime-01/driver-01`, `runtime-01/controls-01`, `runtime-01/independent-audit-coordinator`, and every runtime part RESULT file. The launch/owner code was never invoked: **zero managed business children**, no managed spawn/owner terminal artifacts. No 72-control result, actual 1443+2898/eight-chain qualification, source freeze or passing-delivery audit exists. The 253 nonpackage scope and 1095 p0 non-read_paths bytes limits remain obligations; declaration values do not substitute for observed current metadata.

Root subsequently assigned storage peer E6AD74E9 a separate read-only eligibility investigation of seven old nonfull roots. Its stated boundary excludes this private root and report and forbids pack, tests, PG, monitor or archive mutation. This report does not rely on that investigation for any runtime or preservation result.

Failure sealing is append-only. No formal source, old static report/review/pin, frozen plan, coordination log, other actor file, Git state, archive, restore tree, PG or provider was written. Independent passing-delivery audit machinery was not constructed for this unstarted batch and no selfcheck was run. Root owns the next independent storage read and any future authorization; this failure delivery grants no R3/B1 release.
