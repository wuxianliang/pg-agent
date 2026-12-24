# V29 M3 deviation ledger

日期：2026-12-24。范围：M3 First Autonomous Cordis Lifecycle — Dispose。M3 是有范围交付，不是 G2/G2-Core 关闭。

## D-M3-01 (severity C, recorded): M3 writer is one runtime identity

**Finding.** Existing all-table SELECT is granted to runtime/readonly, while loader has only the installs read surface. Continuation consumption also requires `effects.request_actor = session_user`. A driver that accepted arbitrary loader/runtime actors could either lack authority reads or consume another actor's chain.

**Disposition.** M3 fixes one verified runtime writer and an independent readonly observer. Only same-actor dispose roots and continuations are consumed; loader-created chains remain visible but return `refused(actor_mismatch)`. This is an explicit scope restriction, not a missing grant. No DDL or privilege expansion was added.

## D-M3-02 (severity C, recorded): debt resolution is not physical unblocking

**Finding.** `debt_resolve` changes debt/resolution metadata. It does not release an unknown contribution, settle an unknown effect, or create the missing trusted observation receipt.

**Disposition.** M3 tests debt metadata resolution separately from physical dispose progress. If the authoritative physical blocker remains, the driver continues to return deferred/blocked. M3 does not claim that resolving debt alone unblocks dispose.

## D-M3-03 (severity C, recorded): M1 cross-coverage v1 cannot bind M3 gates

**Finding.** The M1 cross-coverage v1 contract has a closed supplemental gate set (`role_audit`, `slots`, `terminal_barrier`) and a frozen scope manifest digest. Adding M3 scanner/driver/recovery gates would require a contract/version change and would invalidate the existing evidence binding.

**Disposition.** M3 does not silently extend the M1 manifest or rewrite the normative G2 row. The M3 matrix records direct evidence for `scanner_driver.keyset_scan`, `scanner_driver.deferred_zero_write` and `scanner_driver.dispose_recovery`; a future cross-coverage v2 or new G2-owned gate must bind it explicitly. `scanner_driver.upgrade_switch` remains not_run.

## D-M3-04 (severity C, recorded): unsupported host-IO dispose is deterministic refusal

**Finding.** The SQL dispose planner can return the deterministic `unsupported` branch for host-IO subtrees (SQLSTATE `0A000`). This is not a transient database failure.

**Disposition.** The driver maps `unsupported` to `refused` with a stable reason and does not retry it as a transient step. External inverse/host-IO lifecycle work remains outside M3.

## Execution note

RepoPrompt Deep Plan produced the initial plan; coordinator review corrected the dispose-step anchor, actor scope, receipt identity, lost-ACK and transaction-boundary semantics before implementation. RepoPrompt Orchestrate completed M3-A through M3-C. After the M3-D child stalled, it was cancelled and a focused implementation agent completed M3-D; the coordinator re-ran and reviewed the focused gates before commit. This process note does not change technical coverage.
