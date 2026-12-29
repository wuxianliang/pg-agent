# V29 G5H-R2-08 final Oracle review (2026-12-28)

> **[HISTORICAL]** This review targets candidate `8baf8116` (R2-A freeze). That candidate was superseded by the fixes listed in `v29-g5h-r2-conformance.md`; the final verdict is **R2 PASS ACCEPTED at `2c565132`**. Keep this file as the record of the R2-A rejection, not as the current R2 status. Labelled 2026-12-28 by the A4 reconciliation (`docs/reviews/v29-a4-g5h-hm-exit-recon-delivery-2026-12-28.md` §6.1 C-4).

Candidate: `8baf8116` (R2-A freeze). Verdict (historical): **REJECT (R2-A)**.

Minimum blockers:

1. `_committed_replay()` runs before kind/run/owner validation; effect/attempt/fence alone can return replay.
2. Discard isolation is incomplete: T2 rollback failure marks only instance-local `_discarded`; Worker still refreshes/observes and a later writer can reuse the failed connection.
3. Opt-in settlement leak: `eligible + send_uncertain + driver_decision=None` Harness tool results can still reach `driver.settle()`.

R2 PASS remains withheld; this review does not authorize production activation.
