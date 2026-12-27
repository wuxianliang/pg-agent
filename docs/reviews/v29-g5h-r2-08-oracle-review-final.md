# V29 G5H-R2-08 final Oracle review (2026-12-28)

Candidate: `8baf8116` (R2-A freeze). Verdict: **REJECT (R2-A)**.

Minimum blockers:

1. `_committed_replay()` runs before kind/run/owner validation; effect/attempt/fence alone can return replay.
2. Discard isolation is incomplete: T2 rollback failure marks only instance-local `_discarded`; Worker still refreshes/observes and a later writer can reuse the failed connection.
3. Opt-in settlement leak: `eligible + send_uncertain + driver_decision=None` Harness tool results can still reach `driver.settle()`.

R2 PASS remains withheld; this review does not authorize production activation.
