# V29 G2 closure — M5 review

日期：2026-12-25
结论：**M5 COMPLETE for the scoped durable upgrade milestone**。这不是 G2 Core closure、integrated closure、M6 lifecycle/recovery 或 M7 matrix 结论。

Validation base：`rp/v29-g2-closure` at `32ef10304fc9809127b013eb449ee79067c893d2` (`v29: accept schema-defined ready effects in command replies`)。Closeout integration base：`2367d98690aa96c7e2f33654e629194ad3c526db` (`v29: record M5a reply contract evidence`)，该后继提交只修改 `docs/reviews/v29-g2-closure-m5a.md`，不改变任何受测 production/gate code。运行目录为 worktree root，解释器为 `.venv/bin/python`（Python 3.12.11）。Live 使用 disposable PostgreSQL scratch clusters、真实 G2 migration chain `(1,2,3,4,5,7)`、实际 runtime/readonly LOGIN 角色和 fault-injection/proxy 边界；无真实 provider/network IO。

M5-owned paths validated in the working tree:

| Path | SHA256 at validation time |
|---|---|
| `v29/cordis/upgrade_switch.py` | `e96f94a99f768a2b1e68150b9e379a06a3c6127bc159bc13cd7d2e9c477c1119` |
| `v29/tests/test_g2_upgrade_switch.py` | `d9d324aaf444af7018b4230b9e3e37e5202943ff36f9e0e083a67eab1e7acdb7` |
| `docs/reviews/v29-g2-closure-m5.md` | this closeout artifact |

The earlier INCOMPLETE review recorded a real authority blocker: listener-bearing activation continuations returned schema-defined `ready_effects`, while the M2 closed reply validator rejected that key. That blocker is now fixed by the M5a reply-contract commit at the validation base. This rerun did not edit or stage `uv.lock`, `docs/reviews/v29-g2-closure-m5a.md`, M4 paths, SQL/DDL, `_LockedCommandExecution`, or any M2/M3 production module. Pre-existing unrelated `uv.lock` working-tree drift remains outside this milestone.

Exact raw logs from this rerun are retained locally in ignored `v29/.scratch/m5-rerun-20261224T214044Z-49741/`; the final evidence lines are embedded below. No M6 work was started.

## 1. Production shape under test

`v29/cordis/upgrade_switch.py` implements the receipt-only `UpgradeSwitchDriver` seam:

- public operations: `start(plan)`, `status(operation_id)`, `resume(operation_id)`, `step(candidate)`;
- writer authority is an authenticated runtime `SqlCommandPort`; status/observer reads use an independently verified readonly observer;
- durable identity is the exact committed install receipt in the versioned `cordis/g2-upgrade/v1` namespace, not a new journal table;
- phase keys embed the operation UUID, source install/fiber/episode/control sequence, owner episode, fixed phase, and durable-progress digest where multi-step ensure/dispose continuation is required;
- `cordis/reconcile/<parent>/<ordinal>` remains reserved for SQL-emitted continuations and is never borrowed for upgrade root keys;
- every write is a single `_LockedCommandExecution`: acquire G, reread authority in the same transaction, execute at most one `advance`, validate the reply before commit, and commit only inside that unmodified M3 primitive;
- Python performs no direct domain DML, no DDL, no advisory-lock ownership outside the primitive, no second reducer, and no commit around the primitive.

The driver implements conservative admission/resumption checks for exact replay, actor/payload conflict, overlapping operations, source/target/owner generation drift, unknown or ambiguous durable facts, physical drain blockers, foreign dispose roots, ambiguous continuation forests, reusable old-install fibers, target takeover proof, and retire closure proof. These are now gate-validated within the scoped M5 matrix rather than merely inspected properties.

## 2. Static gate evidence

Command actually run from the worktree root, exit code 0:

```bash
PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 .venv/bin/python v29/tests/test_g2_upgrade_switch.py
```

Exact output:

```text
[lane] U01 pass
[lane] U02 pass
[lane] U03 pass
[lane] U04 pass
[lane] U05 pass
[lane] U06 pass
[lane] U07 pass
[lane] U08 pass
[lane] U09 pass
[lane] U10 pass
[lane] U11 pass
[lane] U12 pass
[lane] U13 pass
[lane] U14 pass
[lane] U15 pass
[lane] U16 pass
[lane] U17 pass
[lane] U18 pass
[evidence] m5-upgrade-static lanes=18 static_cases=9
[counts] static_cases=9 live_cases=0 lanes=18
[passed] v29-g2-upgrade-switch; live=no; lanes=18; cleanup=not_applicable
```

The static lane checks prove, among other things, exact lane inventory, production reuse of `_LockedCommandExecution`, no direct domain-write/DDL fragments, zero Python `commit` calls in the production driver, no sleep-based concurrency control in the test, fixed versioned key shape, durable digest suffixes, and separation from the SQL continuation namespace.

## 3. Listener-bearing live gate evidence

Command actually run from the worktree root, exit code 0:

```bash
PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 .venv/bin/python v29/tests/test_g2_upgrade_switch.py --live
```

Exact output:

```text
[lane] U01 pass
[lane] U02 pass
[lane] U03 pass
[lane] U04 pass
[lane] U05 pass
[lane] U06 pass
[lane] U07 pass
[lane] U08 pass
[lane] U09 pass
[lane] U10 pass
[lane] U11 pass
[lane] U12 pass
[lane] U13 pass
[lane] U14 pass
[lane] U15 pass
[lane] U16 pass
[lane] U17 pass
[lane] U18 pass
[evidence] m5-upgrade-static lanes=18 static_cases=9
[lane] U01 pass
[lane] U02 pass
[lane] U03 pass
[lane] U04 pass
[lane] U05 pass
[lane] U06 pass
[lane] U07 pass
[lane] U08 pass
[lane] U09 pass
[lane] U10 pass
[lane] U11 pass
[lane] U12 pass
[lane] U13 pass
[lane] U14 pass
[lane] U15 pass
[lane] U16 pass
[lane] U17 pass
[lane] U18 pass
[evidence] m5-upgrade-live scenarios=normal_restart_replay,faults_competition,blockers_staleness applied=1,2,3,4,5,7 live_cases=145
[counts] static_cases=9 live_cases=145 lanes=18
[passed] v29-g2-upgrade-switch; live=yes; lanes=18; cleanup=pass
```

The duplicate lane lines are intentional: the script first runs the independent static gate and then prints lane lines only after the live `PASSED_LANES` set contains all U01–U18. `applied=1,2,3,4,5,7` is the real migration chain in each disposable scratch cluster. `cleanup=pass` is backed by the fixture cleanup-proof assertion for all three live scenarios. No lane was skipped or inferred from static output.

The previously failing activation continuation now passes through the production authority because the base validator version-admits only the schema-defined `ready_effects` shape. The live gate still requires the listener continuation to be real SQL output; the test does not strip, rewrite, or reinterpret replies before the locked pre-commit validator.

## 4. Lane verdicts

| Lane | Verdict | Evidence summary |
|---|---|---|
| U01 | met | New neutral target declaration with same identity/artifact digest and new version installs once as dormant (`want_on=false`, control seq 0, no episode). |
| U02 | met | Same-version/in-place and preexisting-target admissions are refused before `advance`; no durable orphan start receipt or fiber is created. |
| U03 | met | Normal install → drain → switch → retire chain completes through production `step`; exact start/off/on/retire receipts persist committed with no pending/unknown operation receipt. |
| U04 | met | Pin pressure is a physical drain blocker; the driver does not release, switch, or retire while the pin prevents closure. |
| U05 | met | An open run makes the real drain continuation zero-write deferred/refused and prevents target activation. |
| U06 | met | Unsettled listener/effect state and an open run in a child install both block drain/release without early switch. |
| U07 | met | Unknown inverse/debt state blocks release, activation, and retire rather than treating metadata resolution as physical freedom. |
| U08 | met | The single-address drain exposes a real observable empty window before activation; early independent target activation is rejected as third-party movement. |
| U09 | met | A missing dependency blocks before any activation write; the target remains dormant and no synthetic episode/rollback is invented. |
| U10 | met | Pre-commit connection loss is reported as `commit_unknown`; rollback proof leaves no receipt, the writer is discarded, and a fresh DB-only resume rediscovers the same fixed key exactly once. |
| U11 | met | Recovery after install-side progress uses a fresh driver/connection and durable receipts rather than process memory. |
| U12 | met | Fresh driver/connection restart during drain, including the drain/release boundary, continues only from exact committed continuation witnesses and fixed keys. |
| U13 | met | Fresh driver/connection restart during switch/activation continues through real SQL-emitted continuations without inventing keys or adopting foreign state. |
| U14 | met | Fresh driver/connection restart through retire pending→disposed reaches terminal closure; old install/fiber tombstones and receipts are independently verified. |
| U15 | met | Both lost-ACK cases are covered: uncommitted loss is recovered only after rollback proof; committed ACK loss remains unknown to the discarded writer while fresh observation finds exactly one committed witness and never retransmits. |
| U16 | met | Overlapping unfinished operations are refused before orphan target creation; same/different operation concurrency, dual drivers, actor/payload conflicts, lock competition, and stale loser candidates fail closed. |
| U17 | met | Source, target, owner, and closure generation staleness plus independent on/off or third-party takeover produce blocked/stale zero-write outcomes rather than key drift or adoption. |
| U18 | met | Service/listener resolution moves to the new generation; real host listener settlement is drained; the old install is actually `disposed`; disposed-install reuse is refused; terminal replay/status is writeless. |

## 5. Protective regressions actually run

All commands below were run from the worktree root after the M5 live gate and exited 0.

| Command | Final output |
|---|---|
| `PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 .venv/bin/python v29/tests/test_m2_command_port.py` | `[passed] v29 m2 command port checks; cases=311; live_cases=0; live=no` |
| `PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 .venv/bin/python v29/tests/test_m2_command_port.py --live` | `[passed] v29 m2 command port checks; cases=581; live_cases=266; live=yes` |
| `PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 .venv/bin/python v29/tests/test_m3_dispose_scanner.py --live` | `[passed] v29 m3 dispose scanner checks; static_cases=224; live_cases=97; live=yes; cleanup_proof=true,true; exit_code=0` |
| `PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 .venv/bin/python v29/tests/test_m3_dispose_driver.py --live` | `[passed] v29 m3 dispose driver checks; static_cases=187; live_cases=77; live=yes; cleanup_proof=true,true,true; exit_code=0` |
| `PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 .venv/bin/python v29/tests/test_m3_dispose_recovery.py --live` | `[passed] v29 m3 dispose recovery checks; static_cases=37; live_cases=293; live=yes; cleanup_proof=true,true,true,true; exit_code=0` |

Additional exact evidence lines retained in the logs:

```text
[evidence] m2-command-live profile=g2 applied=1,2,3,4,5,7 deferred=true blocked_unknown=true ack_commit_unknown=true locked_g=true locked_zero_write=true locked_ack_commit_unknown=true ordinary_command_v1_union=true listener_ready_effect=true live_cases=265
[evidence] m3-scanner-live lane=core profile=g2 applied=1,2,3,4,5,7 installed_excluded=true dispose_pending=true root_actor_visible=true continuation=true restart_rescan=true readonly_acl=true zero_write=true live_cases=55
[evidence] m3-scanner-live lane=keyset profile=g2 applied=1,2,3,4,5,7 multipage_no_duplicates=true concurrent_add_visible=true live_cases=40
[evidence] m3-driver-live lane=core profile=g2 applied=1,2,3,4,5,7 live_cases=45 cleanup_proof=true
[evidence] m3-driver-live lane=pin profile=g2 applied=1,2,3,4,5,7 live_cases=18 cleanup_proof=true
[evidence] m3-driver-live lane=debt profile=g2 applied=1,2,3,4,5,7 live_cases=14 cleanup_proof=true
[evidence] m3-recovery-live lane=crash_restart profile=g2 applied=1,2,3,4,5,7 crash_before=true crash_after=true same_key_replay=true restart_continuation=true live_cases=84 cleanup_proof=true
[evidence] m3-recovery-live lane=lost_ack profile=g2 applied=1,2,3,4,5,7 uncommitted=true committed=true new_observer=true pending_unknown=true dead_writer_refused=true live_cases=97 cleanup_proof=true
[evidence] m3-recovery-live lane=competition profile=g2 applied=1,2,3,4,5,7 same_key=true different_key=true continuation=true lock_barrier=pg_locks live_cases=89 cleanup_proof=true
[evidence] m3-recovery-live lane=lock_order profile=g2 applied=1,2,3,4,5,7 advisory_g=true row_wait=true canonical_order=scopes_runs_effects_installs_fibers_episodes_contributions_pins live_cases=23 cleanup_proof=true
```

These regressions protect the unmodified M2 command-port authority and M3 dispose scanner/driver/recovery primitives that M5 reuses. In particular, M2 retains ordinary command reply shape plus the schema-defined listener `ready_effect` lane; M3 retains crash/restart, both ACK-loss classes, competition with a `pg_locks` barrier, canonical lock order, keyset scanning, cleanup proofs, and zero-write behavior.

## 6. Scope boundary and commit rule

M5 is complete only for the planned durable upgrade install→drain→switch→retire milestone. This review does not claim:

- G2 Core closure or integrated closure;
- M6 local lifecycle/event/debt scanner recovery;
- M7 command/coeffect/bypass matrices;
- generic host-IO inverse execution beyond the planned conservative stop/defer behavior;
- listener/interaction support outside the listener-bearing upgrade lanes actually exercised; or
- any change to SQL/DDL, schema migrations, `_LockedCommandExecution`, M2/M3 production modules, M4 runtime driver code, `uv.lock`, or the M5a review.

The only paths eligible for the M5 milestone commit are:

1. `v29/cordis/upgrade_switch.py`
2. `v29/tests/test_g2_upgrade_switch.py`
3. `docs/reviews/v29-g2-closure-m5.md`
