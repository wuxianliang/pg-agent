# v25 M1 recovery R1 — entry04 audit correction (v4B)

Status: **v3 rejected and unrun.** The coordinator pre-execution review found four
load-bearing defects in `AUDIT-FINAL-READONLY-03.py`; it was not executed, and
`independent-audit-coordinator-v4/` is absent. The first v4 draft was also not
executed; it is retained in the closed set. **v4B** is the new, unrun,
hash-pinned read-only audit handoff. No audit/probe/selfcheck, batch retry,
source edit, later stage, or Git write was performed.

The old report
`docs/reviews/v25-m1-recovery-r1-evidence-owner-result-2026-11-12.md`
is pinned at SHA-256
`24e002239434c51d0921d936721e17f635054cf7456335803edd152e64b6e753`
and was not changed. v1 and v2 remain preserved self-check evidence, never
coordinator acceptance.

## v4B hashes

- `AUDIT-FINAL-READONLY-04B.py` (child):
  `226d71dd1ac000b317498a529d9fcb8e5bacb0459aa726cbf4caa0501ba8e200`
- `AUDIT-LAUNCH-04B.py` (host owner / launcher):
  `ac29a78c0309aebb76fc9193f439a5c55c7dc825ba41835cb44e61145ded0a28`
- `DELIVERY-MANIFEST-04B.json` (superseding manifest):
  `0b239b7b779f7154eeeae2b55848861da23a536e5a944b57022d6b6b8ac21b12`

Manifest: 112 file rows, 44 directory rows, 1 pinned external report row. It
includes every v1/v2/v3 artifact, both selfcheck trees (13 files each), the
initial unrun v4 draft, and the v4B child/launcher. It excludes only
`DELIVERY-MANIFEST-04B.json` and the exact fresh directory
`independent-audit-coordinator-v4/`.

The additional `base64` import in v4B is required by the exec’d
`archive_xattrs()` helper; the initial v4 draft lacked it and was never run.

## Static reconciliation of the four rejected gaps

### 1. Fresh-directory file-set exclusion

v3 excluded only `independent-audit-01`/`02` from the actual file set while its
launcher created a third directory before the child. v4B fixes this in both
places with the **same exact name**:

- manifest `audit_exclusion` = `independent-audit-coordinator-v4`;
- child excludes only `DELIVERY-MANIFEST-04B.json` and
  `independent-audit-coordinator-v4/` from actual files/directories;
- the child requires that fresh directory to exist, so the launcher-created
  tree is present but consistently excluded;
- both prior selfcheck trees and the unrun v4 draft are now **included** in the
  closed set, not excluded or dropped.

No broad allowlist or wildcard exclusion is used.

### 2. Deny-write / deny-spawn audit hook

v4B restores the entry03 `block` audit hook and installs it before the manifest
is read. It denies `subprocess.Popen`, `os.system`, `os.fork`, `os.posix_spawn`,
`os.exec`, `pty.spawn`, socket creation/connect/bind, file removal/rename/
mkdir/rmdir/chmod/chown/utime/link/symlink/truncate, and any `open` with
write/create/truncate/append flags. The child reports
`spawn_capability='DENIED_BY_AUDIT_HOOK'`, and the launcher requires that exact
capability.

### 3. Full readset metadata and immutable predecessor exactness

v4B restores entry03’s full exact comparisons:

- all 773 frozen readset rows: absolute resolved path, size, SHA-256, device,
  inode, `mtime_ns`, `ctime_ns`, mode, uid, gid, and decoded xattrs, with exact
  key sets and exact value types;
- all 203 immutable rows revalidated with `record()`; directories and files use
  stored type, exact stat fields, uid/gid, and file hashes;
- `IMMUTABLE-AFTER` must equal `IMMUTABLE-BEFORE`, and the current exact path
  sets under entry01/entry02/entry03 must equal the immutable predecessor rows;
- the old report is separately pinned by exact current file record.

### 4. Script argv vs full interpreter argv

The first selfcheck failure was exactly this distinction. v4B preserves it:

- child reports `argv=sys.orig_argv` (full interpreter plus `-I -S -B` plus
  script plus manifest SHA) and `script_argv=sys.argv` (script plus manifest
  SHA);
- launcher requires `events[0]['argv'] == argv` and
  `events[0]['script_argv'] == [child, manifest_sha]`;
- the v1 failure reason `launcher_argv_representation_mismatch` remains in the
  manifest and is checked by the child.

## Execution shape

The launcher runs as a finite host owner outside the original guard. It pins the
frozen readset, creates the fresh private evidence directory, and invokes the
child as a read-only, no-spawn audit under the inherited original network guard
with 15 s and 32 MiB limits. The child imports no project module and writes
nothing. The launcher writes only its own evidence directory after the child
finishes.

## Coordinator command (run once; v4B is unrun)

```bash
cd /Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d
/Users/wxl/.local/share/uv/python/cpython-3.12.11-macos-aarch64-none/bin/python3.12 \
  -I -S -B prompt-exports/v25-m1-recovery-r1-entry-20261112-04/AUDIT-LAUNCH-04B.py \
  0b239b7b779f7154eeeae2b55848861da23a536e5a944b57022d6b6b8ac21b12 \
  ac29a78c0309aebb76fc9193f439a5c55c7dc825ba41835cb44e61145ded0a28
```

Expected: exit 0, child `passed=true`, evidence under
`independent-audit-coordinator-v4/`, `batch_status=FAIL_STOPPED_NO_RETRY`,
`failure_reason=r1_actual_environment`, 1 executed row, 0 completed rows, 3 F1
records / 15 attempts, and no R1/B1/M1 acceptance. Any non-zero exit or missing
`passed=true` is a failed audit, not a batch retry.

This correction changes no product result: the entry04 batch remains
`FAIL_STOPPED_NO_RETRY`, `b1_acceptance=false`, `m1_complete=false`,
`qualified_seal=false`, `PG_owner='NONE'`.
