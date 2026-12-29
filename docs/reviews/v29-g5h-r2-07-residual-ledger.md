# V29 G5H-R2-07 residual ledger (2026-12-28)

Scope: Worker-level Harness wiring fault matrix. Status is machine evidence only.

| ID | Scenario | Status | Evidence |
|---|---|---|---|
| F01 | duplicate after settlement | PASS | `d0a9931c`; unverified owner -> `stop_recovery`, replayed=False, zero duplicate execution |
| F02 | concurrent gateway admission | PASS | `23c8f056`, 27 checks |
| F03 | two real Workers | PASS | `26f81a2e`, 30 checks; `claim_busy` -> no work |
| F04 | T1 commit ACK loss | PASS | `da499e5a`, 31 checks; prepared-only, claimed, 0 receipt |
| F05 | T2 commit ACK loss | PASS | `d0a9931c`; committed once, retry stops with `stop_recovery`, no second receipt |
| F08 | re-claim after T1 ACK loss | PASS | `2c565132`: formal `advance_v2` claim after lease expiry; attempt/fence 1→2, old token `stale_claim/stop_rejected`, new token executed, one receipt; ACK=2 37 checks |
| F09 | stale/forged token | PASS | `3c4d2b14` negative; stop_rejected, no receipt |
| F10 | guest unknown | PASS | `3bf7a93` lineage; 18 checks; unknown status, 3 events |
| F11 | statement timeout | PASS | `76e38b93`; 57014 via `SET statement_timeout`; claimed, 0 receipt |
| F12 | missing A5-P EXECUTE | PASS | `3c173da2`; revoke from v29_runtime + PUBLIC; 42501, 0 receipt |
| F13 | stream state missing | PASS | `3747a290`; stop_rejected, 0 receipt, 0 events |
| F14 | binding/descriptor drift | PASS-by-invariant | `guard_immutable`: contribution identity/inverse immutable; release blocked by live pin |
| F15 | non-IDLE caller transaction | PASS | `8fde6047`; rejected before replay, caller txn preserved |
| F16 | unverifiable replay | PASS | `d0a9931c`; missing owner after settle is a real negative: `stop_recovery`, no replay |
| F06 | crash after T1 prepared, before T2 | PASS | `a159dee5`; child `os._exit(17)` after prepared commit; claimed, 0 receipt, prepared retained |
| F07 | crash after execute, before T2 commit | PASS | `a159dee5`; child exits before commit after execution; claimed, 0 receipt, no outcome |
| F18 | global advisory lock baseline | PASS | 8 workers x 5 runs: 148.3, 149.5, 262.9, 160.4, 273.7 ms; p50=160.4 ms, p95=273.7 ms, max=273.7 ms; one execution and one receipt per run |

Residual history (reclassified):

> Renamed 2026-12-28 by the A4 reconciliation. The original heading `Residual (not PASS)` contradicted its own row (F17 was later composed and recorded PASS). The row below is kept as history with its reclassified status.

| ID | Scenario | Status | Evidence |
|---|---|---|---|
| F17 | projection-only recovery | PASS | `test_harness_runtime_f17_live.py` (10 checks): real NativeOwnerExecute V25 settle + interrupt before projection + fresh opt-in Harness worker with SettlementProjectionWriter; zero Harness start/send, `projection_recovery`, effect succeeded, no second V25 settle, no respawn; positive control proves the Harness path is reachable without the projector. |

Known residual risks pending R2-08:
- `_committed_replay` replay path is code-verified but only F01/F05/F08 exercise it.
- F14/F16 rely on DB invariants; no runtime negative test is possible without violating schema.
- R2-06 smoke uses direct DML to seed request/session binding; production path not activated.
