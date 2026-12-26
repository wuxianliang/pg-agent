# v25 FULL entry — bounded static scope review

2026-11-12. **No material finding demonstrated in the changed scope. Runtime readiness remains UNRUN; this is not execution authorization, candidate freeze, B1 acceptance or M1 completion.** Root owns dispositions and the next joint candidate measurement. This review stops here.

Reviewed the source-barrier delivery, frozen recovery plan §§3.3.1/3.12/3.13, the four changed sources, exact diff/before-copies, proposed closure and literal focused-driver argv. RepoPrompt binding was the requested physical `rp-worktree-v25-m0-baseline-68610da6-7baf963d` worktree. Branch/HEAD context supplied by root: `v25/m0-baseline` / `324ca7396b7f72ce5de8555766162bed618a630f`; no Git operation was performed. Root's source743 / `bec0191fd3b1715d53e7d27a0468dc6eda599dae67718eae3a654f10cdc3e559` remains a supplied provisional measurement, not independently rerun here.

## Source pins

Independent byte counts/SHA256 matched at review start and end:

| Path | Bytes | SHA256 |
|---|---:|---|
| `v25/harness/m1_b1_outer.py` | 52079 | `31fb37d59db6246d6a9fadf67375a4ddcfbdcbfaf8643ac145ef5c21cb2289d0` |
| `v25/harness/m1_b1_identity.py` | 22916 | `fd3779626118dcf24b2daf2e815c7be0198065b26d1e93b35eba522fbb7955f2` |
| `v25/tests/test_b1_contracts.py` | 6124 | `2523bbaec982439fc56ea88ffde1fa817d70dd5dc4fe4efe45630b5503da6029` |
| `v25/tests/test_b1_full_entry.py` | 10821 | `363e0e6dffaad8d022227d37a1052430abb9b02fc34efe1ac154cd093a1a109b` |

Private inputs under `prompt-exports/v25-m1-recovery-full-entry-20261112-01/` independently rehashed: `EXACT-DIFF.patch` = `ede07676f7a5c28402f5582237a4b6829f9ba06f8326317a33cfe0d26056d5ba`; `STATIC-PINS.json` = `7ddea828c3970f46189b34fc2db3fe521885849a2b37590fce05995ef36fdcc5`; closure = `18d81bf9e61b420482be736e64abb59fdb46edbd077e5c666368c2afa576d4da`; focused argv = `2d63d829a79dd10deac62c9179c31dc933faa51776def5eb70f58ab1d7b07d80`. All 135 declared installed-file rows independently matched current byte size/SHA (28,776,710 bytes); this did not execute the closure enumerator or loaders. The three before-copy hashes also matched their declared originals.

## Concrete checks

- `m1_b1_outer.py:301`: the frozen FULL vector explicitly starts approved venv spelling with `-I -S -B`; root/payload/closure/environment checks precede project execution. The second `execve` explicitly supplies `-I -B`, retains argv tail/environment and creates no new session. Site-stage runtime checks precede payload execution. Same PID/PGID/birth is intended by this code, not observed here.
- `m1_b1_outer.py:201`: startup hooks, installed source/cache/native files and interpreter link are checked against the explicit closure. `runtime_identity` at line 256 retains standard loaders, admits the physical-root namespace and pinned installed origins, and qualifies the named imports plus fixed `parse_dsn` without a connection call. No concrete namespace/import incompatibility was established in the direct affected paths.
- `m1_b1_outer.py:402`, `test_b1_contracts.py:36`, `m1_b1_identity.py:341`: FULL closure arguments and the unchanged external-binding triple propagate to worker/capture/check. Base A2 provenance remains separate; default capture does not request FULL identity. Detector deepcopy retains the complete Python dictionary; existing candidate-key hashing consumes it without normalization.
- Before-copy byte comparison independently preserved the original entry prefix and the complete BSDInfo/admission/Guardian body. The exact diff preserves the default worker vector while adding the explicit FULL branch; no changed ownership/handshake mechanism was found.
- `test_b1_full_entry.py:31`: F01–F07 use synthetic identity returns. Lines 88–159 construct minimal children, preserve raw output/terminal evidence, require cleanup and exact negative exit/stderr, and check both positive exec-stage identities. Proposed driver flags, payload/closure pins, allowed environment and physical paths agree with this route. It requires the proposed fresh 0700 owner HOME/config/cache/data and enclosing finite owner/resource contract; minimal children alone receive the network guard. No static R1 pure-entry whitelist conflict was found on this separate FULL bootstrap route.

## Proof limits

No tests, candidate-source execution, import probes, capture, compile, PG, provider, archive operation or Git operation ran. Utility reads/hashing/comparison were static only. F01–F21, actual import/native-loader ability, same-PID observations and all resource/cleanup behavior remain **UNRUN**. The import audit hook covers its listed Python process/socket events during dependency qualification; it is not an exhaustive native-IO sandbox. File reads are expected; the minimal payload's `business=0` literal alone is not a dynamic zero-business-IO proof. No atomic hash-to-exec guarantee or general packaging/security redesign is inferred.

Only this review document was written; source, frozen plan, coordination log and private inputs were preserved. No broader B1 review or runtime approval is granted.
