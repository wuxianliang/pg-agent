# B1 FULL entry — source barrier delivery

2026-11-12. **SOURCE_READY / HOLD for root scope review and final joint candidate pin.** All focused tests, dependency import ability, same-PID exec, actual argv/environment observations, admission, compile, cases/prior, controls, PG and audits are **UNRUN**. B1 UNVERIFIED / M1 INCOMPLETE / PG owner NONE. No Git writes. This is neither a candidate freeze nor execution authorization.

Bound workspace: `/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d`; binding `wt_e291d972bddfb721be1f602c223ba24a0527c67cfe64f9c35c6bc3a3ae98169b`; branch `v25/m0-baseline`; HEAD `324ca7396b7f72ce5de8555766162bed618a630f`. Starting source742 aggregate `f2788163e9b4d03ac5b15e46d581ebffb06338bf5945965448dc8d2789cc8447` is superseded by this source correction; root must measure the new aggregate before any execution. No previous behavior PASS transfers.

## Change and exact scope

Read frozen recovery plan §§3.3.1/3.12/3.13/3.16 and latest coordination log. The verified source seam was resolved base interpreter plus `-I -S -B` for the worker versus late A4 `psycopg2` import. No failing full or ModuleNotFoundError is claimed.

Only these formal files were written:

| Path | Bytes | SHA256 |
|---|---:|---|
| `v25/harness/m1_b1_outer.py` | 52079 | `31fb37d59db6246d6a9fadf67375a4ddcfbdcbfaf8643ac145ef5c21cb2289d0` |
| `v25/harness/m1_b1_identity.py` | 22916 | `fd3779626118dcf24b2daf2e815c7be0198065b26d1e93b35eba522fbb7955f2` |
| `v25/tests/test_b1_contracts.py` | 6124 | `2523bbaec982439fc56ea88ffde1fa817d70dd5dc4fe4efe45630b5503da6029` |
| NEW `v25/tests/test_b1_full_entry.py` | 10821 | `363e0e6dffaad8d022227d37a1052430abb9b02fc34efe1ac154cd093a1a109b` |

Root explicitly added the identity and contracts-entry paths after the initial scope report. No other formal extension was needed. In particular, PG detector reconstructs the existing `python` dictionary by deepcopy, which already retains the new identity without a new constructor field. No edit to `m1_b1_pg.py`, build, admit, Guardian, owner or original R1–R3 controls.

The FULL route is opt-in through an explicit `--python-closure / --python-closure-size / --python-closure-sha256` triple. Existing `ENTRY_BOOTSTRAP`, `entry_argv` and `worker_entry_argv` default vector remain unchanged; supplying a closure chooses FULL only. Actual outer/worker full CLI requires the triple before store/build/cache work. Pure modes reject the extra input.

Both full outer and full worker use the explicit `/Users/wxl/Projects/pg-agent/.venv/bin/python` spelling; its executable symlink is checked, never resolved for launch. A stdlib-only `-I -S -B -c` first exec checks physical root, payload size/SHA, explicit closure bytes and local startup layout. It then uses `execve` in the same PID/PGID/birth, with explicit `-I -B -c`, the same bootstrap, payload and environment. The second exec rechecks before first project import. No new session, owner, group or admission protocol is introduced. The admitted wrapper keeps its original no-site flags; the next interpreter gets its own flags explicitly.

The proposed closure pins the actual base executable/library, stdlib site.py/cache, pyvenv.cfg, both known .pth files, virtualenv helper/cache, psycopg2-binary 2.9.12 (including bundled native libraries), psutil 7.2.2, platformdirs 4.11.3, fasteners 0.20, their installed metadata/cache, and pgembed's current Python helper/cache files. PostgreSQL binaries/data retain the existing separate fixture/tool identity. No packaging resolution, download, installation, global site fallback or arbitrary module injection is used. Extra .pth, customize modules, changed package sets/bytes/symlinks or other local layouts fail closed; supporting another layout is outside this patch.

After site startup, the runtime checks exact interpreter/prefix/base-prefix/search path and required import origins, installs a validating import restriction preserving standard loaders, and imports the required installed modules. A fixed parse_dsn call checks psycopg2 ability without connecting. Process/socket capabilities are denied during this dependency qualification. This occurs before business spawn or expensive work. The fixed imports are identity-stable when later valid submodules load; all loaded modules in these installed packages must still have pinned origins.

The bootstrap emits actual argv/orig_argv, cwd, effective allowlisted environment, interpreter/flags and PID/PPID/PGID/birth at both stages; the second validation records payload and actual dependency import identities. Environment is assembled from explicit values; unknown keys are rejected before serialization. FULL worker uses private HOME/XDG directories and the previously observed UID501/CF value. TMPDIR remains `/tmp` to preserve the existing exact fixture-runtime admission boundary. Root must prepare the initial outer/driver private HOME before launch.

`B1Inputs.capture(full_python=None)` remains default-off and keeps the A2/base provenance unchanged. FULL explicitly adds `python.full_entry`, including closure pin, actual venv runtime and installed-file/import identities. `check()` uses that retained explicit pin and revalidates; candidate_key already hashes the whole python dictionary. The existing detector deepcopy preserves it. No base provenance is relabeled as venv execution, and no candidate-key path normalization is introduced.

## Static preservation and handoff artifacts

Private root: `prompt-exports/v25-m1-recovery-full-entry-20261112-01/`. Directories created0700, files0600/O_EXCL; static mode assertion passed. It contains only static preparation, before-copies, proposed inputs/argv and this change's diff. No runtime/freeze/audit directory was created. R4 private paths were neither read nor edited.

| Artifact | Bytes | SHA256 |
|---|---:|---|
| `EXACT-DIFF.patch` | 32064 | `ede07676f7a5c28402f5582237a4b6829f9ba06f8326317a33cfe0d26056d5ba` |
| `STATIC-PINS.json` | 8201 | `7ddea828c3970f46189b34fc2db3fe521885849a2b37590fce05995ef36fdcc5` |
| `PROPOSED-PYTHON-CLOSURE.json` | 25793 | `18d81bf9e61b420482be736e64abb59fdb46edbd077e5c666368c2afa576d4da` |
| `PROPOSED-FOCUSED-ARGV.json` | 15198 | `2d63d829a79dd10deac62c9179c31dc933faa51776def5eb70f58ab1d7b07d80` |

Closure inventory: 135 files / 28,776,710 bytes. This is static file hashing, not successful import qualification, installation provenance, final approval or immutable hash-exec proof. Concurrent changes between validation and exec/import are not claimed atomically excluded. Root owns approval and final freeze of this proposed closure.

Three reconstructed before-copies match their previously published whole-file size/SHA: outer37093/ae328f9b…, identity22288/4927949b…, contracts entry5355/8b96d000…. The first in-memory reconstruction omitted one separating newline and stopped at its SHA assertion; `STATIC-PREPARATION-01-FAILURE.txt` preserves that preparation failure. Correcting the in-memory reconstruction produced the exact original hashes; no source execution, test retry or old evidence rewrite occurred.

Stdlib AST-only parsing of the four sources and embedded FULL strings passed. Byte comparisons preserve `ENTRY_BOOTSTRAP`, `entry_argv`, Guardian/BSDInfo and process identity/admit/registration functions; the default worker argument expression has identical AST. These are static checks, not R1 re-execution. STATIC-PINS records retained read-only source/report hashes. Old external_identity/binding logic, plan and coordination log were not edited. No old private evidence was rewritten or chmodded.

External declaration remains the exact absolute path under this physical root: `prompt-exports/v25-m1-recovery-external-binding-20261112-01/EXTERNAL-THIRD-EPOCH-DECLARATION.json`, 4670303 / `9780e2de3a603abaac108cfeb475c1ece7746fb5900ecf0d5b63ced5310f4dab`; static rehash matched. Its full path/size/SHA triple passes unchanged through FULL worker arguments and capture/check.

## Proposed focused execution — NOT RUN

`PROPOSED-FOCUSED-ARGV.json` contains the complete literal argv/bootstrap, cwd, explicit environment and limits for the new test entry, including current payload and closure size/SHA. Root should inspect that artifact rather than retype bootstrap code. Its future owner-home/config/cache/data and evidence directory do not yet exist. Root must review/final-pin and separately authorize execution; no launcher/audit framework is supplied here.

Proposed exact IDs:

- F01 default vector; F02 FULL vector plus unchanged external binding; F03 default-off capture; F04 FULL capture/check; F05 installed-identity drift rejection; F06 detector deepcopy; F07 candidate key difference. These use synthetic identity returns, no real B1 capture or injected installed modules.
- F08 outer and F09 worker minimal payload: actual approved venv, two exec stages with same PID/PGID/birth, exact environment and project import source; zero business operation.
- F10 wrong root; F11 payload SHA; F12 argument order; F13 missing root; F14 closure SHA; F15 missing closure; F16 base interpreter substitution; F17 missing no-site first-stage flag; F18 forbidden fake secret environment; F19 validly pinned closure with omitted dependency row; F20 wrong layer; F21 script versus -c entry. Each requires exact rejection and no payload marker.

The parent uses the original finite owner outside the minimal-child OS guard. Minimal children use the existing owner/network guard with15s/1MiB output limits; driver240s, total1800s, private128MiB, original output ceiling32MiB, RSS2GiB and free8GiB are retained. Root must apply the enclosing narrow resource/creation contract. No PG/network/provider operations are part of these tests. First unexpected failure stops; no runtime repair or retry is authorized by this handoff.

Subsequent FULL is separate: explicitly pinned outer bootstrap/venv/closure plus the unchanged external triple; original Guardian/admit/sole PG owner and full13GiB start/8GiB running/2GiB RSS/32MiB output/240s command/14400s Guardian/14430s external limits remain. These focused tests cannot qualify full resource use, compile prefix, cases/prior, seals, R4, B1 or M1. Root must scope-review and remeasure the joint candidate before R4 freeze/capture or any later execution. Source writes are stopped at this delivery.
