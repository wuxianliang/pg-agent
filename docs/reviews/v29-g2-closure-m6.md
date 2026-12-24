# V29 G2 closure — M6 review

日期：2026-12-25
结论：**M6 COMPLETE（remediated）**。五条 independent-review blocker 均已逐项修复并有 static/live 证据；这不是 M7、G2 Core closure 或 integrated closure 结论。

Base：`rp/v29-g2-closure` at `a905a4c`（`v29: add local Cordis lifecycle recovery driver`，本身基于 `09ebf5b`）。Authority: [deep plan §5](../plans/v29-g2-closure-deep-plan-2026-12-25.md#5-m6m7残余矩阵与生产路径)。运行目录为 worktree root。Live 使用 disposable PostgreSQL scratch clusters、真实 G2 migration chain `(1,2,3,4,5,7)`、真实 `v29c_*` LOGIN 角色；bootstrap 只用于 fixture setup/fault injection/independent readback。无真实 provider/network IO。

M6-owned paths under test:

| Path | SHA256 before remediation commit |
|---|---|
| `v29/cordis/lifecycle_scanner.py` | `94ba6111a461d13b2fe393c71b483c5c175c0891fbdf30435553cbe3f43448cc` |
| `v29/cordis/lifecycle_driver.py` | `872982c76925478f224059dbd9c883dff366ce5fd8583d04ac7df9c8b28094f0` |
| `v29/tests/test_g2_lifecycle_recovery.py` | `a4c6c45f27a098ed2bc665e1c6f506325be75bac60b00765f0f013ebbcca8a52` |
| `docs/reviews/v29-g2-closure-m6.md` | this review |

Pre-existing uncommitted `uv.lock` was not used as evidence, not edited, and not staged. No SQL/DDL, schema migration, `_LockedCommandExecution`, M2 port module, M3 dispose production module, M4 runtime driver, or M5 upgrade production module was changed. Dispose and upgrade execution remain delegated to their production drivers.

## 1. Independent-review blocker disposition

### B1 — lease expiry evidence semantics: resolved

`ListenerRecoveryEvidence` is now a closed, validated input with `effect_id`, `claim_owner`, `attempt`, `fence`, `proof`, and `evidence_ref`; accepted proofs are `worker_crash`, `lost_result`, and `unacknowledged_outcome`. The driver matches it exactly against scanner facts and the durable claimed row re-read inside G before advancing unknown. Lease expiry remains only the conservative investigation trigger and still must be true for this implementation, but it is never sufficient evidence.

Live crash lanes use a real fake worker: a separate same-login worker connection performs the actual SQL `claim`, closes without settlement/result return, and the test passes explicit evidence to the driver. Each crash lane also runs an expiry-only control with no evidence: the result is `deferred/recovery_evidence_required`, `advance_called=false`, and the full ordered closure snapshot is byte-for-byte unchanged; no effect becomes unknown and no debt/progress is written.

### B2 — resolved debt must not block or starve production work: resolved

Production readiness is explicit: `BLOCKING_DEBT_STATES = {"open","reconciling","accepted_unknown"}`. `resolved` debt remains scanner-visible metadata and driver-observable, but is not collected into `run_once.blocked_debt_ids` and cannot consume the production blocked-work budget. The resolved-state lanes rescan terminal debt through the real scanner, consume it as zero-write `observed/debt_resolved`, and then verify that `run_once` does not report that debt as a blocker.

### B3 — all 47 lanes use real scanner discovery/consumption: resolved

All event lanes continue to discover candidates through `CordisLifecycleScanner` over a real readonly LOGIN. Debt production/replay/rollback lanes now also use real scanner discovery and driver consumption after committed production/replay; rollback lanes use the scanner to prove no matching debt remained before the committed production proof. Concurrent-resolution lanes scan and zero-write consume `accepted_unknown` before resolution and `resolved` after resolution. Restart and all four state lanes were already scanner-mediated and remain so.

`reconciling` is explicitly emitted as `fixture=consumption-only` in the lane marker because no production/schema transition into that state exists. It is not represented as a produced state. Runtime/operator/readonly direct-write probes still receive `insufficient_privilege` (`42501`).

### B4 — shared oracle, exact replay, changed-bytes/kind conflict: resolved

The gate now has a shared `ordered_full_snapshot` oracle. It validates stable row ordering/identity, canonical JSON serializability, request/effect/event/resolution canonical-byte digests, contiguous ordered global event sequence, and exact event-allocator successor state. `oracle_zero_write` compares complete ordered snapshots exactly; positive settlement/debt production uses `oracle_write` with an explicit allowed-table set and fails on any unexpected table delta.

Every event lane performs exact settlement replay plus stable zero-write `receipt_conflict` probes for changed bytes and changed body kind. Debt probes perform the same settlement exact/conflict oracle for dispatch/execution and command exact replay plus `request_conflict` changed-bytes/kind probes for inverse continuations. Resolution authority additionally proves exact resolution replay, changed-ref `already_terminal`, and resolution-kind conflict behavior without extra rows.

### B5 — duplicate/weakened locked settlement boundary: resolved

`_LockedCommandExecution` cannot parse settlement wires and M2-owned files were not changed. M6 therefore aligns its internal settlement executor to the authoritative primitive rather than keeping the weaker boundary: the port runner is mandatory and is the discard authority; runner-discarded state is fail-closed; G is acquired/proven/re-proven in the same transaction; the bytea cursor type is verified as PostgreSQL type 17; precommit errors roll back; commit failure or non-idle commit is `commit_unknown`; Python never commits around the primitive. Static checks now pin these protections.

## 2. Production implementation after remediation

`v29/cordis/lifecycle_scanner.py` remains a read-only keyset scanner over an authenticated readonly observer:

- fixed work kinds in stable scan order: `continuation`, `debt`, `dispose_pending`, `lifecycle_control`, `listener_recovery`, `upgrade_phase`;
- cursor `(work_kind, work_id)` is a scan position only, never completion state;
- default page size 32, hard maximum 1024;
- scans run in repeatable-read/read-only transactions and end by rollback;
- constructor verifies the exact observer and probes the scanner table closure for SELECT authority and absence of write authority;
- candidates are strictly validated immutable identity plus closed typed fact sets;
- scanner performs no write, no commit, no advance, no reducer logic, and no inference that timeout/loss means not-sent.

`v29/cordis/lifecycle_driver.py` implements bounded local lifecycle execution:

- consumes scanner candidates and revalidates durable identity/state inside the same G-critical transaction before any write;
- performs at most one frozen `advance` per step/run round;
- never calls `claim`, never redispatches listener work, and never treats lease expiry alone as crash/loss proof;
- listener recovery uses the exact original claim token plus explicit same-owner recovery evidence;
- busy/unexpired, foreign-owner, stale, missing-evidence, and mismatched-evidence cases are zero-write deferred/refused outcomes;
- continuation/lifecycle-control commands use durable state and versioned anchored ensure keys;
- dispose/upgrade candidates delegate to their production drivers;
- debt candidates are observational only; operator `debt_resolve` remains the only resolution authority.

## 3. Fixed 47-lane matrix and live evidence

The fixed enumeration is unchanged: 20 event lanes (`emit/parallel/serial/bail/waterfall` × crash/busy/race/restart) plus 27 debt lanes (`dispatch/execution/inverse` × production/replay/rollback/restart/concurrent-resolution and four states). The final live run printed each lane exactly once. Every lane marker carries:

```text
oracle=ordered-full-snapshot+canonical-bytes+allocator+no-unexpected-delta scanner=real
```

The three reconciling lanes additionally carry `fixture=consumption-only`.

Final marker:

```text
[passed] g2-lifecycle-recovery; static_cases=46; live_cases=38878; live=yes; lanes=47; cleanup=pass
```

Representative live assertions include:

- exactly one persisted unknown receipt, dispatch debt, and dispatch-progress projection for evidenced recovery;
- expiry-only investigation is zero-write/no-unknown in every crash mode;
- no duplicate listener child and no fabricated next sequential child for serial/bail/waterfall;
- unexpired lease is `claim_busy`, foreign owner is `actor_mismatch`, stale candidates are `stale_claim`, all writeless;
- recovery/settlement competition is serialized through observed PostgreSQL lock waiters with exactly one winner and exact replay/stale loser behavior;
- restart does not rediscover terminal unknown work; exact settlement reread is replay/zero-write;
- rollback restores an exactly equal ordered full closure snapshot;
- real scanner consumption observes open/reconciling/accepted_unknown/resolved debts without resolution or writes;
- concurrent operator resolutions show row-lock waiting; one winner commits, the loser receives stable `already_terminal`, and exact replay/conflict probes add no rows;
- allocator/global event projection remains contiguous with no duplicates or unexpected allocation.

## 4. Production-path smoke in the same gate

Beyond the fixed lanes, the same live gate retains non-lane production smoke: real continuation rediscovery/consumption to activation, dispose delegation, upgrade-phase delegation, legal lifecycle-control ensure progression, and stale ensure replay/zero-write behavior. These are deliberately not extra lane IDs.

## 5. Commands actually run

All commands were run from the worktree root and exited 0.

| Command | Final output |
|---|---|
| `python3 -m py_compile v29/cordis/lifecycle_driver.py v29/cordis/lifecycle_scanner.py v29/tests/test_g2_lifecycle_recovery.py` | exit 0 |
| `uv run --frozen python v29/tests/test_g2_lifecycle_recovery.py` | `[passed] g2-lifecycle-recovery; static_cases=46; live_cases=0; live=no; cleanup=not_applicable` |
| `uv run --frozen python v29/tests/test_g2_lifecycle_recovery.py --live` | `[passed] g2-lifecycle-recovery; static_cases=46; live_cases=38878; live=yes; lanes=47; cleanup=pass` |
| `uv run --frozen python v29/tests/test_m2_command_port.py` | `[passed] v29 m2 command port checks; cases=311; live_cases=0; live=no` |
| `uv run --frozen python v29/tests/test_m2_command_port.py --live` | `[passed] v29 m2 command port checks; cases=581; live_cases=266; live=yes` |
| `uv run --frozen python v29/tests/test_m2_port_boundary.py` | `[passed] v29 m2 port boundary checks; cases=445; live_cases=0; live=no` |
| `uv run --frozen python v29/tests/test_m2_port_boundary.py --live` | `[passed] v29 m2 port boundary checks; cases=445; live_cases=20; live=yes` |
| `uv run --frozen python v29/tests/test_m3_dispose_scanner.py` | `[passed] v29 m3 dispose scanner checks; static_cases=224; live_cases=0; live=no; cleanup_proof=not_applicable; exit_code=0` |
| `uv run --frozen python v29/tests/test_m3_dispose_scanner.py --live` | `[passed] v29 m3 dispose scanner checks; static_cases=224; live_cases=97; live=yes; cleanup_proof=true,true; exit_code=0` |
| `uv run --frozen python v29/tests/test_m3_dispose_driver.py` | `[passed] v29 m3 dispose driver checks; static_cases=187; live_cases=0; live=no; cleanup_proof=not_applicable; exit_code=0` |
| `uv run --frozen python v29/tests/test_m3_dispose_driver.py --live` | `[passed] v29 m3 dispose driver checks; static_cases=187; live_cases=77; live=yes; cleanup_proof=true,true,true; exit_code=0` |
| `uv run --frozen python v29/tests/test_m3_dispose_recovery.py` | `[passed] v29 m3 dispose recovery checks; static_cases=37; live_cases=0; live=no; cleanup_proof=not_applicable; exit_code=0` |
| `uv run --frozen python v29/tests/test_m3_dispose_recovery.py --live` | `[passed] v29 m3 dispose recovery checks; static_cases=37; live_cases=293; live=yes; cleanup_proof=true,true,true,true; exit_code=0` |
| `uv run --frozen python v29/tests/test_g2_upgrade_switch.py` | `[passed] v29-g2-upgrade-switch; live=no; lanes=18; cleanup=not_applicable` |
| `uv run --frozen python v29/tests/test_g2_upgrade_switch.py --live` | `[passed] v29-g2-upgrade-switch; live=yes; lanes=18; cleanup=pass` |

Protective regression evidence included `locked_g=true`, `locked_zero_write=true`, `locked_ack_commit_unknown=true`, dispose crash/restart/lost-ack recovery, lock-order canonical table ordering, and upgrade normal/restart/replay/fault/blocker coverage. Every live cluster used migration chain `(1,2,3,4,5,7)` and passed cleanup proof.

## 6. Boundary of the result

M6 completes only the scoped local lifecycle/recovery milestone. It does not claim M7, command/coeffect/bypass matrices, integrated closure, or complete recovery semantics for externally owned work. Scanner cursors remain positions rather than durable completion state. Unknown remains explicitly uncertain; the driver does not fabricate success, not-sent, redispatch, or automatic debt resolution.

No known M6 blocker remains open.

## 7. Second re-review remediation（B2/B4/B5）

第二次独立复核指出三项残余：resolved debt 仍消耗 `run_once` scan budget、部分 positive lane 未真正包在 full oracle 中、settlement validator 的 `error.detail.reason` 类型校验漂移。本轮在 `c623243` 之后修复并提交为 `cc60cb5`，重新实跑：

- `LifecycleRunResult.next_cursor_position` 与 driver 内部 ephemeral sweep state 保存 keyset 位置、blockers、deferred 与 evidence fingerprint；resolved debt 在 driver arbitration 扫描中被过滤，不再消耗 actionable-work page budget。7 条 resolved debt 位于后续 listener candidate 之前、超过 `2×2` page budget 的回归证明后续工作仍可被发现和处理。
- 所有 47 条 lane 的 positive write 均包在 `ordered_full_snapshot`/canonical bytes/allocator/row-exact/no-unexpected-delta oracle 中；busy success、settlement race、restart recovery、concurrent resolution 不再只有 Universal marker。
- settlement reply validator 对 `error.detail.reason` 强制 string，并增加非 string 负例。

最终实测：

```text
[passed] g2-lifecycle-recovery; static_cases=50; live_cases=0; live=no; cleanup=not_applicable
[passed] g2-lifecycle-recovery; static_cases=50; live_cases=43785; live=yes; lanes=47; cleanup=pass
```

保护回归再次全部 exit 0：M2 command static 311 / live 266；M2 boundary live 20；M3 scanner 97、driver 77、recovery 293；M5 upgrade 18 lanes / 145 live。所有 live cleanup proof 为 true。
