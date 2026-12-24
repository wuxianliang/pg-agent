# V29 G2 closure — M6 review

日期：2026-12-25
结论：**M6 COMPLETE**。本地 lifecycle scanner/driver 已把事件恢复与三类自产债务消费闭合并联到生产路径；这不是 M7、G2 Core closure 或 integrated closure 结论。

Base：`rp/v29-g2-closure` at `09ebf5b`（`v29: add durable Cordis upgrade switch driver`）。Authority: [deep plan §5](../plans/v29-g2-closure-deep-plan-2026-12-25.md#5-m6m7残余矩阵与生产路径)。运行目录为 worktree root，解释器为 `.venv/bin/python`（Python 3.12.11）。Live 使用 disposable PostgreSQL scratch clusters、真实 G2 migration chain `(1,2,3,4,5,7)`、真实 `v29c_*` LOGIN 角色、bootstrap 只用于 fixture setup/fault injection/independent readback；无真实 provider/network IO。

M6-owned paths under test:

| Path | SHA256 before commit |
|---|---|
| `v29/cordis/lifecycle_scanner.py` | `94ba6111a461d13b2fe393c71b483c5c175c0891fbdf30435553cbe3f43448cc` |
| `v29/cordis/lifecycle_driver.py` | `ec3b3b306e5041b79931682f6b388296032d5b8741c39727cac868e8c5fb1daa` |
| `v29/tests/test_g2_lifecycle_recovery.py` | `d84a6cd6352c55b09c9e9cb53aa9e9e36900166c988ef783f43192809de6f0dd` |
| `docs/reviews/v29-g2-closure-m6.md` | this review |

Pre-existing uncommitted `uv.lock` was not used as evidence, not edited, and not staged. No SQL/DDL, schema migration, `_LockedCommandExecution`, M2 port module, M3 dispose production module, M4 runtime driver, or M5 upgrade production module was changed. M5/M6 scope boundary was preserved: dispose and upgrade execution are delegated to their existing production drivers rather than duplicated in M6.

## 1. Production implementation

`v29/cordis/lifecycle_scanner.py` implements a read-only keyset scanner over an authenticated readonly query observer:

- fixed work kinds, in stable scan order: `continuation`, `debt`, `dispose_pending`, `lifecycle_control`, `listener_recovery`, `upgrade_phase`;
- cursor shape `(work_kind, work_id)` as a scan position only, never completion state;
- default page size 32, hard maximum 1024;
- every scan runs in a repeatable-read/read-only transaction and ends by rollback;
- constructor verifies the exact observer and probes the 13-table scan closure for SELECT authority and absence of INSERT/UPDATE/DELETE/TRUNCATE authority;
- candidates are strictly validated immutable identity plus closed fact sets;
- scanner performs no write, no `commit`, no `advance`, no reducer logic, and no interpretation of missing rows/timeout as “never sent”.

`v29/cordis/lifecycle_driver.py` implements bounded local lifecycle execution:

- consumes scanner candidates and revalidates identity/state inside the same G-critical transaction before any write;
- performs at most one frozen `advance` per `step`/`run_once` round;
- never calls `claim`, never redispatches listener work, and never treats lease expiry alone as proof of crash or not-sent;
- listener recovery uses the original exact claim token and the original unknown-settlement ABI for the same trusted writer owner;
- conflicting/nonexact receipts are refused or deferred writelessly; exact committed receipts are replay/idle observations rather than new writes;
- continuation and lifecycle-control commands are generated only for durable authorized work, with versioned anchored ensure keys;
- dispose and upgrade candidates delegate to `CordisDisposeDriver` and `UpgradeSwitchDriver`;
- debt candidates are observational only; operator `debt_resolve` remains the only resolution authority;
- `commit_unknown` discards the driver and returns `unknown`; validation/authority failures map to the existing precommit rollback/refused boundary.

One checkpoint defect was corrected during M6 validation: `lifecycle_ensure_key` now rejects non-canonical anchors by requiring lowercase hex SHA-256-shaped digest text, rather than accepting arbitrary 64-character strings.

## 2. Fixed lane matrix and fixture decisions

The gate uses a fixed versioned enumeration in `v29/tests/test_g2_lifecycle_recovery.py`; lanes cannot be skipped implicitly.

### Event recovery — 20 lanes

`emit/parallel/serial/bail/waterfall` × four recovery vectors:

- `EV-<MODE>-CRASH-UNKNOWN`
- `EV-<MODE>-BUSY-FOREIGN-STALE`
- `EV-<MODE>-SETTLE-RACE`
- `EV-<MODE>-REPLAY-RESTART`

Each fixture starts from real production dispatch/listener materialization. The host listener is claimed by a real runtime LOGIN. Scanner discovery uses a real readonly LOGIN. Recovery is performed only through `CordisLifecycleDriver`/`run_once`.

The kernel permits only one singleton root install (`unique_root`). The gate therefore shares one root owner per scratch cluster and isolates independent listener fixtures by exact fiber-id listener filters. This preserves independent activation dispatches without violating the kernel invariant.

### Debt lifecycle — 27 lanes

`dispatch/execution/inverse` × consumption states:

- `DB-<KIND>-STATE-OPEN`
- `DB-<KIND>-STATE-RECONCILING`
- `DB-<KIND>-STATE-RESOLVED`
- `DB-<KIND>-STATE-ACCEPTED_UNKNOWN`

plus per-kind lifecycle aspects:

- `DB-<KIND>-PRODUCTION`
- `DB-<KIND>-REPLAY`
- `DB-<KIND>-ROLLBACK`
- `DB-<KIND>-RESTART`
- `DB-<KIND>-CONCURRENT-RESOLUTION`

The three debt kinds are produced by real SQL behavior:

1. `dispatch`: real host listener claim followed by an exact unknown settlement;
2. `execution`: real run start/model-call path after the explicitly labelled historical `chat_tool` fixture used by the existing debt gate;
3. `inverse`: bootstrap-inserted unknown inverse contribution followed by the real close-start command path.

No debt row is directly seeded as a produced-state claim. `reconciling` remains an explicitly labelled consumption fixture because no production/schema transition into that state exists; every kind also has real production proof, and live probes prove runtime/operator/readonly roles cannot directly write `v29_cordis.debts`.

## 3. What the live gate proved

The final end-to-end live run exited 0 and printed all 47 lane markers exactly once:

```text
[lane] EV-EMIT-CRASH-UNKNOWN pass
[lane] EV-EMIT-BUSY-FOREIGN-STALE pass
[lane] EV-EMIT-SETTLE-RACE pass
[lane] EV-EMIT-REPLAY-RESTART pass
[lane] EV-PARALLEL-CRASH-UNKNOWN pass
[lane] EV-PARALLEL-BUSY-FOREIGN-STALE pass
[lane] EV-PARALLEL-SETTLE-RACE pass
[lane] EV-PARALLEL-REPLAY-RESTART pass
[lane] EV-SERIAL-CRASH-UNKNOWN pass
[lane] EV-SERIAL-BUSY-FOREIGN-STALE pass
[lane] EV-SERIAL-SETTLE-RACE pass
[lane] EV-SERIAL-REPLAY-RESTART pass
[lane] EV-BAIL-CRASH-UNKNOWN pass
[lane] EV-BAIL-BUSY-FOREIGN-STALE pass
[lane] EV-BAIL-SETTLE-RACE pass
[lane] EV-BAIL-REPLAY-RESTART pass
[lane] EV-WATERFALL-CRASH-UNKNOWN pass
[lane] EV-WATERFALL-BUSY-FOREIGN-STALE pass
[lane] EV-WATERFALL-SETTLE-RACE pass
[lane] EV-WATERFALL-REPLAY-RESTART pass
[lane] DB-DISPATCH-ROLLBACK pass
[lane] DB-DISPATCH-PRODUCTION pass
[lane] DB-DISPATCH-REPLAY pass
[lane] DB-DISPATCH-RESTART pass
[lane] DB-DISPATCH-STATE-OPEN pass
[lane] DB-DISPATCH-STATE-RECONCILING pass
[lane] DB-DISPATCH-STATE-ACCEPTED_UNKNOWN pass
[lane] DB-DISPATCH-CONCURRENT-RESOLUTION pass
[lane] DB-DISPATCH-STATE-RESOLVED pass
[lane] DB-EXECUTION-ROLLBACK pass
[lane] DB-EXECUTION-PRODUCTION pass
[lane] DB-EXECUTION-REPLAY pass
[lane] DB-EXECUTION-RESTART pass
[lane] DB-EXECUTION-STATE-OPEN pass
[lane] DB-EXECUTION-STATE-RECONCILING pass
[lane] DB-EXECUTION-STATE-ACCEPTED_UNKNOWN pass
[lane] DB-EXECUTION-CONCURRENT-RESOLUTION pass
[lane] DB-EXECUTION-STATE-RESOLVED pass
[lane] DB-INVERSE-ROLLBACK pass
[lane] DB-INVERSE-PRODUCTION pass
[lane] DB-INVERSE-REPLAY pass
[lane] DB-INVERSE-RESTART pass
[lane] DB-INVERSE-STATE-OPEN pass
[lane] DB-INVERSE-STATE-RECONCILING pass
[lane] DB-INVERSE-STATE-ACCEPTED_UNKNOWN pass
[lane] DB-INVERSE-CONCURRENT-RESOLUTION pass
[lane] DB-INVERSE-STATE-RESOLVED pass
```

Final marker:

```text
[passed] g2-lifecycle-recovery; static_cases=42; live_cases=641; live=yes; lanes=47; cleanup=pass
```

Representative assertions behind those lane markers include:

- exactly one persisted unknown receipt, dispatch debt, and dispatch-progress projection for a recovered listener;
- no duplicate listener child and no fabricated next sequential child for serial/bail/waterfall;
- emit parent completion is not reversed by child unknown; parallel remains partial/incomplete until sibling outcomes exist;
- unexpired lease is `claim_busy` and zero-write;
- foreign runtime owner is `actor_mismatch` and zero-write;
- stale pre-recovery candidates are revalidated inside G and remain zero-write;
- recovery vs real settlement competition is serialized by observed PostgreSQL lock waiters, with exactly one winner and exact replay/stale loser behavior;
- restart rescan does not rediscover terminal unknown work, while exact settlement reread is replay and zero-write;
- global event allocator/projection remains contiguous with no duplicate IDs;
- rollback of unknown/debt-producing operations restores an exactly equal durable snapshot;
- debt scanner/driver observation is zero-write in all four states;
- restart rediscovery of open debt remains observational;
- concurrent operator resolutions use observed row-lock waiting; winner commits `resolved`, loser receives stable `already_terminal`, and the loser has no resolution row;
- physical debt rows and metadata resolution remain distinct; the driver never auto-resolves.

## 4. Production path smoke inside the same gate

Beyond the fixed 47 lanes, the same live gate includes non-lane production smoke for the remaining scanner work kinds:

- real ready continuation rediscovery exactly matches the manual continuation choice, then bounded `run_once` consumes the continuation chain to activation without test-script stitching;
- `dispose_pending` is delegated through `run_once` to the production dispose driver;
- an exact upgrade start receipt is discovered as `upgrade_phase`, and bounded `run_once` arbitration reaches an authorized upgrade phase delegated to the production upgrade driver;
- legal closing lifecycle-control work progresses through one locked ensure advance, and reusing the stale candidate is zero-write.

These checks are intentionally not extra lane IDs; the lane count remains exactly the plan-fixed 47.

## 5. Commands actually run

All commands were run from the worktree root and exited 0.

| Command | Final output |
|---|---|
| `.venv/bin/python -m py_compile v29/cordis/lifecycle_driver.py v29/cordis/lifecycle_scanner.py v29/tests/test_g2_lifecycle_recovery.py` | exit 0 |
| `.venv/bin/python v29/tests/test_g2_lifecycle_recovery.py` | `[passed] g2-lifecycle-recovery; static_cases=42; live_cases=0; live=no; cleanup=not_applicable` |
| `PYTHONDONTWRITEBYTECODE=1 .venv/bin/python v29/tests/test_g2_lifecycle_recovery.py --live` | `[passed] g2-lifecycle-recovery; static_cases=42; live_cases=641; live=yes; lanes=47; cleanup=pass` |
| `.venv/bin/python v29/tests/test_m2_command_port.py` | `[passed] v29 m2 command port checks; cases=311; live_cases=0; live=no` |
| `.venv/bin/python v29/tests/test_m2_command_port.py --live` | `[passed] v29 m2 command port checks; cases=581; live_cases=266; live=yes` |
| `.venv/bin/python v29/tests/test_m2_port_boundary.py` | `[passed] v29 m2 port boundary checks; cases=445; live_cases=0; live=no` |
| `.venv/bin/python v29/tests/test_m2_port_boundary.py --live` | `[passed] v29 m2 port boundary checks; cases=445; live_cases=20; live=yes` |
| `.venv/bin/python v29/tests/test_m3_dispose_scanner.py` | `[passed] v29 m3 dispose scanner checks; static_cases=224; live_cases=0; live=no; cleanup_proof=not_applicable; exit_code=0` |
| `.venv/bin/python v29/tests/test_m3_dispose_scanner.py --live` | `[passed] v29 m3 dispose scanner checks; static_cases=224; live_cases=97; live=yes; cleanup_proof=true,true; exit_code=0` |
| `.venv/bin/python v29/tests/test_m3_dispose_driver.py` | `[passed] v29 m3 dispose driver checks; static_cases=187; live_cases=0; live=no; cleanup_proof=not_applicable; exit_code=0` |
| `.venv/bin/python v29/tests/test_m3_dispose_driver.py --live` | `[passed] v29 m3 dispose driver checks; static_cases=187; live_cases=77; live=yes; cleanup_proof=true,true,true; exit_code=0` |
| `.venv/bin/python v29/tests/test_m3_dispose_recovery.py` | `[passed] v29 m3 dispose recovery checks; static_cases=37; live_cases=0; live=no; cleanup_proof=not_applicable; exit_code=0` |
| `.venv/bin/python v29/tests/test_m3_dispose_recovery.py --live` | `[passed] v29 m3 dispose recovery checks; static_cases=37; live_cases=293; live=yes; cleanup_proof=true,true,true,true; exit_code=0` |
| `.venv/bin/python v29/tests/test_g2_upgrade_switch.py` | `[passed] v29-g2-upgrade-switch; live=no; lanes=18; cleanup=not_applicable` |
| `.venv/bin/python v29/tests/test_g2_upgrade_switch.py --live` | `[passed] v29-g2-upgrade-switch; live=yes; lanes=18; cleanup=pass` |

Additional live evidence lines from protective regressions:

```text
[evidence] m2-command-live profile=g2 applied=1,2,3,4,5,7 deferred=true blocked_unknown=true ack_commit_unknown=true locked_g=true locked_zero_write=true locked_ack_commit_unknown=true ordinary_command_v1_union=true listener_ready_effect=true live_cases=265
[evidence] m2-boundary-live profile=g2 applied=1,2,3,4,5,7 locked_g=true txid_proof=true zero_write=true ownership_fail_closed=true live_cases=19
[evidence] m3-scanner-live lane=core profile=g2 applied=1,2,3,4,5,7 installed_excluded=true dispose_pending=true root_actor_visible=true continuation=true restart_rescan=true readonly_acl=true zero_write=true live_cases=55
[evidence] m3-scanner-live lane=keyset profile=g2 applied=1,2,3,4,5,7 multipage_no_duplicates=true concurrent_add_visible=true live_cases=40
[evidence] m3-driver-live lane=pin profile=g2 applied=1,2,3,4,5,7 live_cases=18 cleanup_proof=true
[evidence] m3-driver-live lane=debt profile=g2 applied=1,2,3,4,5,7 live_cases=14 cleanup_proof=true
[evidence] m3-recovery-live lane=competition profile=g2 applied=1,2,3,4,5,7 same_key=true different_key=true continuation=true lock_barrier=pg_locks live_cases=89 cleanup_proof=true
[evidence] m3-recovery-live lane=lock_order profile=g2 applied=1,2,3,4,5,7 advisory_g=true row_wait=true canonical_order=scopes_runs_effects_installs_fibers_episodes_contributions_pins live_cases=23 cleanup_proof=true
[evidence] m5-upgrade-live scenarios=normal_restart_replay,faults_competition,blockers_staleness applied=1,2,3,4,5,7 live_cases=145
```

Every live cluster used the exact G2 migration chain `(1,2,3,4,5,7)` and passed scratch cleanup proof.

## 6. Boundary of the result

M6 completes the scoped local lifecycle/recovery milestone only. It does not claim M7, command/coeffect/bypass closed matrices, integrated closure, or complete product recovery semantics for externally owned work. The scanner cursor remains a scan position, not durable completion state. Lease expiry remains only a conservative investigation trigger. Unknown outcomes remain explicitly uncertain; the driver does not fabricate success, not-sent, redispatch, or automatic debt resolution.

No incomplete or blocked M6 item remains open.
