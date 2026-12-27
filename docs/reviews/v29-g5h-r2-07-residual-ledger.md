# V29 G5H-R2-07 residual ledger (2026-12-28)

Scope: Worker-level Harness wiring fault matrix. Status is machine evidence only.

| ID | Scenario | Status | Evidence |
|---|---|---|---|
| F01 | exact replay after settlement | PASS | `3c4d2b14`, 23 checks |
| F02 | concurrent gateway admission | PASS | `23c8f056`, 27 checks |
| F03 | two real Workers | PASS | `26f81a2e`, 30 checks; `claim_busy` -> no work |
| F04 | T1 commit ACK loss | PASS | `da499e5a`, 31 checks; prepared-only, claimed, 0 receipt |
| F05 | T2 commit ACK loss | PASS | `da499e5a`, 30 checks; committed, replay on retry |
| F08 | re-claim after T1 ACK loss | PASS | `fa04dbac`, 34 checks; one new execution, one receipt |
| F09 | stale/forged token | PASS | `3c4d2b14` negative; stop_rejected, no receipt |
| F10 | guest unknown | PASS | `3bf7a93` lineage; 18 checks; unknown status, 3 events |
| F11 | statement timeout | PASS | `76e38b93`; 57014 via `SET statement_timeout`; claimed, 0 receipt |
| F12 | missing A5-P EXECUTE | PASS | `3c173da2`; revoke from v29_runtime + PUBLIC; 42501, 0 receipt |
| F13 | stream state missing | PASS | `3747a290`; stop_rejected, 0 receipt, 0 events |
| F14 | binding/descriptor drift | PASS-by-invariant | `guard_immutable`: contribution identity/inverse immutable; release blocked by live pin |
| F15 | non-IDLE caller transaction | PASS | `8fde6047`; rejected before replay, caller txn preserved |
| F16 | unverifiable replay | PASS-by-invariant | `effects_terminal_outcome_shape` requires outcome_digest for terminal states |
| F18 | global advisory lock baseline | PASS | 8 workers x 5 runs: 148.3, 149.5, 262.9, 160.4, 273.7 ms (median 160.4, max 273.7); one execution and one receipt per run |

Residual (not PASS):

| ID | Scenario | Why not |
|---|---|---|
| F06 | crash after T1 prepared, before T2 | needs independent child process `os._exit`, shared scratch DSN, IPC evidence; transaction-rollback evidence would be indistinguishable from F04 |
| F07 | crash after execute, before T2 commit | same; must prove real G5 return + zero durable receipt/terminal in child crash |
| F17 | projection-only recovery | needs a legal "stream settled, effect not settled" state; current schema ties terminal outcome to status, so no fixture exists yet |
| — | — | — |

Known residual risks pending R2-08:
- `_committed_replay` replay path is code-verified but only F01/F05/F08 exercise it.
- F14/F16 rely on DB invariants; no runtime negative test is possible without violating schema.
- R2-06 smoke uses direct DML to seed request/session binding; production path not activated.
