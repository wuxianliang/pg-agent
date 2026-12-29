# V29 G5H-R2-08 fix status (2026-12-28, after `45b7a65f`)

> **[HISTORICAL SNAPSHOT]** This file records the state right after `45b7a65f`, before the R2-A freeze (`8baf8116`) and before the final accept. Its header (`REQUEST CHANGES`, `R2 PASS remains withheld`), its `F17 OPEN / NOT VERIFIED` cell and its `Remaining blockers` list are superseded: FIX-E closed at `fef46fd1`, F17 closed by `3d965089`/`107716ca`/`30029692`, FIX-G by `fb9f01da`/`dd731397`, and the final verdict is **R2 PASS ACCEPTED at `2c565132`** (`v29-g5h-r2-conformance.md`). Labelled 2026-12-28 by the A4 reconciliation (`docs/reviews/v29-a4-g5h-hm-exit-recon-delivery-2026-12-28.md` §6.1 C-3).

Oracle review (historical): REQUEST CHANGES. R2 PASS remains withheld. Production path inactive.

| FIX | Status | Evidence |
|---|---|---|
| A opt-in fail closed | DONE | `cc5d999f`; worker 21 cases |
| B replay via R1 reader | DONE | `45b7a65f`; canonical result digest; smoke 23/34/30/18; R1 core 18/18 |
| C full claim token | DONE | `6b3afde8`; owner/run required, stale rejected |
| D discard propagation | DONE | `251f3d99`, `5922aaee`; fresh-connection ACK recovery |
| E formal authority | DONE | smoke now starts runs through R1 `SessionAPI` -> `v29_cordis.session_start(bytea)` (request + run + session_binding in one authority transaction); remaining DML is only the intentional `nostream` negative that deletes the binding |
| F06/F07 recovery | DONE | `6f72950d`; one prepared event, no settled, fresh-connection pending retry |
| F17 projection-only | OPEN / NOT VERIFIED | Composed `g5h` fixture absent; see `docs/investigations/v29-g5h-r2-f17-recovery-gap-2026-12-28.md` |
| G ledger / metrics / re-review | DONE | F18 p50=160.4ms, p95=273.7ms; Oracle ACCEPT R2-A at `fb9f01da`; final zero-blocker confirmation at `dd731397` |

## Current evidence

- `test_harness_dispatch_live`: 18 pass / 0 fail / 0 blocked.
- R2 suite: preflight 30, identity 29, decision 8, worker 21, composition 16, install binding 7, r2 prereq 12.
- smoke: default 23; ACK2 34; ACK3 30; trap 18; non-IDLE 25; nostream 18; denied 19; crash 49.

## Remaining blockers

1. FIX-E: no formal session/run authority helper exists in the test harness; must be built or Oracle must accept direct DML as test-only fixture.
2. F17: covered by `test_harness_runtime_f17_live.py` (composed fixture).
3. FIX-G: F18 statistics + re-review.
