# V29 G5H-R2-08 fix status (2026-12-28, after `45b7a65f`)

Oracle review: REQUEST CHANGES. R2 PASS remains withheld. Production path inactive.

| FIX | Status | Evidence |
|---|---|---|
| A opt-in fail closed | DONE | `cc5d999f`; worker 21 cases |
| B replay via R1 reader | DONE | `45b7a65f`; canonical result digest; smoke 23/34/30/18; R1 core 18/18 |
| C full claim token | DONE | `6b3afde8`; owner/run required, stale rejected |
| D discard propagation | DONE | `251f3d99`, `5922aaee`; fresh-connection ACK recovery |
| E formal authority | OPEN | smoke still seeds requests/session_bindings and UPDATEs effects for re-claim |
| F06/F07 recovery | DONE | `6f72950d`; one prepared event, no settled, fresh-connection pending retry |
| F17 projection-only | OPEN | Oracle rejected BLOCKED-by-schema; requires V25 settlement facts interrupted before Cordis projection |
| G ledger / metrics / re-review | OPEN | F18 has 8-worker single-series samples only; no p50/p95/throughput; final SHA not re-reviewed |

## Current evidence

- `test_harness_dispatch_live`: 18 pass / 0 fail / 0 blocked.
- R2 suite: preflight 30, identity 29, decision 8, worker 21, composition 16, install binding 7, r2 prereq 12.
- smoke: default 23; ACK2 34; ACK3 30; trap 18; non-IDLE 25; nostream 18; denied 19; crash 49.

## Remaining blockers

1. FIX-E: no formal session/run authority helper exists in the test harness; must be built or Oracle must accept direct DML as test-only fixture.
2. F17: fixture semantics per Oracle not yet implemented.
3. FIX-G: F18 statistics + re-review.
