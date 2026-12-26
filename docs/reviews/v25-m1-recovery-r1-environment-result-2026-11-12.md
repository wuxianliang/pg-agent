# v25 R1 entry05 deterministic environment result — 2026-11-12

Status: current-candidate R1 entry controls completed as an **INCOMPLETE subset**. Coordinator independent audit is **UNRUN**. No R1 stage release, B1 acceptance, qualified seal or M1 completion is claimed.

## Authorized repair

Only `v25/tests/test_b1_recovery_controls.py:environment` changes behavior: explicitly submit the approved current Darwin input `__CF_USER_TEXT_ENCODING=0x1F5:0x19:0x34`, bound to UID 501 (`0x1F5`). All 15 environment keys are constructed explicitly; only the existing finite `R1_DEADLINE_NS` is inherited. Incoming CF, provider/PG secrets and arbitrary keys are never copied. The complete observed==submitted dictionary comparisons remain byte-for-byte unchanged; unexpected keys and value drift still fail. There is no ignore, normalization or arbitrary CF passthrough.

The controls file outside that helper changes only its PRIVATE entry04→entry05 assignment. `v25/harness/m1_b1_outer.py` is an exact private-root rebase only. Original guard/Guardian/admit/finite-owner/resource/cleanup bodies, existing-store correction, F1 full vectors at actual Python positions, nine variants/18 cases, five denial types, original `/bin/false`, and independent prespawn second barrier remain unchanged.

## Static admission

The recovery plan and dynamic coordination log were read before edits. Plan SHA256: `8065e5cb5e82f8cd39e08129b653b07ba3bc957884d0009765394361753640e6`; R0 report SHA256: `1dcad1e48ad8cec5429309d0d82bcba0a88a1d9d5c90e5bb67189a041f16ec94`.

`FINISH-FREEZE-05.py` actually exited 0 before the batch, using the proven entry04 freezer semantics with the named environment proof and complete immutable predecessor closure. It did not import project code or execute a child/control. It proved the exact two-path source delta, complete 15-key/value environment, hostile incoming CF/secret/unexpected-key stripping, UID drift rejection, exact 18 future vectors and original store/F1 contracts. Prelaunch free space was 13,146,472,448 bytes, above 8 GiB; the launcher checked the floor again before execution.

| Frozen domain | Identity |
|---|---|
| Source | 740 files; aggregate `e60575859f9635e32353a9885bae3832a96b02d23577e761c3b79c5dfca8b6c5` |
| Candidate freeze | `c32040f7eb148fc181575692c01c90a99af4df9eb745bd8c1dfee832cb405b6e` |
| Future command | `3bbf6e66b1838340e15771e5a69350493f853bb4447cbca5668dfcd18736a840` |
| Immutable before/after | 383 typed rows, identical bytes; SHA256 `a8de854f780f83bf296ac41befe1e57ef6226c9080604627b966ae72e0ed0ddf` |
| Live readset | 773 rows; size/SHA/device/inode/mtime/ctime/mode/uid/gid/xattrs |
| Raw evidence summary | `925e947cd9576735e2047a641a81ac6c56730883a9ef69b8e188e7dd0d0ff57f` |

Bootstrap and RUN are exact private-root rebases of entry04. Their hashes and all future argv positions are frozen in `FUTURE-CONTROL-CONTRACT.json`; no future business/full argv was executed.

All prior entry01–entry04 trees, inputs, reports, drafts, agent selfchecks and entry04 coordinator v4 evidence are preserved with complete metadata/xattrs and exact file/directory sets. The pinned entry04 v4B manifest is `0b239b7b779f7154eeeae2b55848861da23a536e5a944b57022d6b6b8ac21b12`; its coordinator actual0/stderr0/PID=PGID67709/reaped/GONE/errors[] remains failed-delivery integrity evidence only. The new freezer revalidated that predecessor's inventory, original immutable rows, pinned report and coordinator assessment before capturing the complete current closure.

## One actual batch

Physical execution root: `/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d`.

Private root: `prompt-exports/v25-m1-recovery-r1-entry-20261112-05/`.

The one authorized batch used the pinned `LAUNCH-ONCE.py` and `LAUNCH-CONTRACT.json`. The top wrapper was invoked through `/usr/bin/env -i` with the exact 15-key sanitized environment and fixed CF input. The wrapper asserts the complete initial environment and UID. RUN/driver/controller/worker receive the same explicit policy with their own private HOME/XDG/TMP paths. All raw driver/controller/worker observed environments equal their submitted complete dictionaries.

- Actual top wrapper exit **0**, tool session 41003. Its original owner ran RUN exit **0**; RUN's original owner ran the driver exact exit **2**. Driver `RESULT.json` is `INCOMPLETE`, `entry_controls=PASS`, with all **18 exact ordered case rows**.
- Both layers retain the original cases: positive, wrong-root, missing-root, bad-sha, bad-size, argv-permutation, script-bootstrap, c-script-args, missing-flags. Every negative retains its precise original reason, exit64 and exact stderr. Actual full interpreter argv, cwd, pre-import modules and PID/PGID/birth are retained in raw bootstrap events and COMMAND/assessment files.
- **13 F1 records / 65 denial attempts / zero OS spawns**. Every original denial type fails in the production hook before the independent barrier; barrier_hits=0 and no handle obtained. The original `/bin/false` denial is separately retained in successful payload spawn audits.
- Host monitors stayed outside the guard. Controllers used the original guard; workers inherited policy, controller PGID and the original bounded output pipes, without another guard/session/capture. All **20 direct original owner terminals** report leader_reaped=true, group_observation=GONE, cleanup_errors=[]. All **10 worker waits** report reaped, with final group cleanup established by their controller's original terminal. Every owner terminal/raw partial stream and worker raw slice was checked; expected negative stderr is retained.
- Source and complete readset snapshots before/after equal the frozen candidate, including live stat/xattrs. Original limits remain group15s/driver240s/total1800s/private128MiB/output32MiB/RSS2GiB/free8GiB. Wrapper/driver raw sample minimum free: **12,043,894,784 bytes**; driver sampled peak group RSS: **261,373,952 bytes**. Sealing admission measured private allocation 7,913,472 bytes and retained output file sizes 809,576 bytes. Sampled RSS is not a hard allocation limit or full-runtime proof.

| Actual role | PID / PGID | Birth | Exit / cleanup |
|---|---|---|---|
| top wrapper | 72764 / 72764 | [1794468662,446274] | tool exit0; child owner facts below |
| RUN | 72862 / 72862 | [1794468664,258085] | 0; reaped/GONE/errors[] |
| driver | 72871 / 72871 | [1794468664,911837] | 2; reaped/GONE/errors[] |
| first controller | 72876 / 72876 | [1794468665,570134] | 0; reaped/GONE/errors[] |
| first worker | 72878 / 72876 | [1794468665,705231] | 0; directly reaped; shared group GONE/errors[] |

RUN and driver stderr each: size0/SHA256 `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855`. `EVIDENCE-SUMMARY.json` and original COMMAND/owner intent/terminal/raw/assessment files retain the full actual argv/cwd/exit/stderr SHA/PID/PGID/birth/reap/group/errors for all roles. No batch retry or source repair followed execution.

## Sealed handoff and coordinator audit UNRUN

`DELIVERY-MANIFEST.json` enumerates the exact complete delivery file/directory sets and metadata/xattrs, excluding only itself and the exact future `independent-audit-coordinator/` subtree. This report is separately pinned with full metadata/xattrs. The manifest SHA is returned externally to avoid a self-hash cycle.

| Coordinator artifact, not executed | SHA256 |
|---|---|
| `AUDIT-LAUNCH.py` | `893240c5bce77c31a0d66730ed81f0f111315ca115d41627ee67501cb3cd58df` |
| `AUDIT-FINAL-READONLY.py` | `8516cfecceb8f1bcf795fc502b1c41beb6581b22fbd578a2476449309afefef4` |
| `AUDIT-READY-COMMAND.sh` | `4881e3c9b535585785e804fd9d52c43735f9d4c540ca307da112461fdce305e8` |

After independently reading and hash-prechecking these artifacts and the manifest, the coordinator can invoke `/bin/sh <entry05>/AUDIT-READY-COMMAND.sh <manifest-sha256>`. It uses literal deterministic environment values, then the self-pinned launcher and original finite owner run the read-only child under the original guard. The launcher captures actual argv/cwd/exit/stderr size/SHA/PID/PGID/birth/reap/group/errors. Full `sys.orig_argv` is compared to actual interpreter argv; `sys.argv` is compared separately to script argv.

The child retains v4B's deny-write/deny-spawn hook and base64 dependency, typed directory/file checks, exact audit-subtree exclusions, all 773 live stat/xattr rows and all 383 immutable rows/exact predecessor sets. It revalidates the pinned entry04 manifest inventory/original rows/coordinator audit, exact source delta and environment helper, every raw case/reason/environment, original owner terminal/stream, inherited guard/group/pipes and exact 13/65 zero-spawn denial set. It imports no project module, writes nothing and spawns nothing. Its exit0 would establish only its audited evidence domain, not stage release.

`SEAL-DATA-05.py` actually exited0 while producing the immutable-after and raw summary. An earlier inline sealing-script generator failed parsing nested quotes before creating any script; `SEAL-GENERATION-FAILURE-01.json` records that tooling failure. It caused no source edit, batch rerun or audit execution. No audit selfcheck, extra probe, hook-order/import-closure experiment or general review was run.

R2/Cargo/full/PG/provider/original eight controls/Git/archive were not run or changed. External identity inputs remain untouched. `b1_acceptance=false`, `qualified_seal=false`, `m1_complete=false`, `PG_owner=NONE`; SQL_LOAD_ORDER=N/A. Root independently accepts or rejects only this current candidate's submitted entry controls.
