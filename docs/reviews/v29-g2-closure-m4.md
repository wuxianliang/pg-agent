# V29 G2 closure — M4 review

日期：2026-12-25
结论：**M4 COMPLETE for the scoped driver-core-v2 milestone**；这不是 G2 Core 或 integrated closure 结论。
Base：`rp/v29-g2-closure` at `5ddbc12`；本 review 对应其后的 M4 patch。运行目录为 worktree root，解释器为 `/Users/wxl/Projects/pg-agent/.venv/bin/python`。Live 使用 disposable PostgreSQL scratch clusters 与 fake typed callbacks；无真实 provider/network IO。Authority: [deep plan §3](../plans/v29-g2-closure-deep-plan-2026-12-25.md#3-m4driver-精确版本化收窄).

Source under test for this final record: `914ef1b1052e6798129ab2458ce31d8d49bac864` plus the current uncommitted M4 corrections: restoration of the accidentally dropped `_driver_error`, explicit expired-lease and dict-handle/arbitrary-envelope gate cells, and this review update. The concurrent session created and pushed `914ef1b`; this final validation did not commit or push. Unrelated concurrent M5 paths (`uv.lock`, `v29/cordis/upgrade_switch.py`) are outside this review and were not used as evidence.

## 1. Blocker and production fix

修复前已实证：fault cursor 只在真实 `advance_v2` 后替换 writer cursor 返回的 emitted UUID，旧 `SqlCordisDriverPort.finish` 仍输出：

```text
finish=settled; returned_invented_successor=True; successor_exists=False; effect_status=succeeded
AssertionError: M4 finish committed a reply inconsistent with persisted state
```

本次生产修复位于 `v29/runtime/cordis_sql_driver.py`。`finish` 在同一 writer transaction 中执行 `advance_v2` 后、`_commit` 前，使用同一 connection 做 SELECT-only transaction-local reread，并逐字段比较 adapter-visible reply 与受保护事实：

1. target effect + run：identity、kind/status、input/outcome 及 canonical digest、attempt/fence、claim/lease/settled flags、request actor、run status/state/budget/result/end flags；
2. complete ordered successor set：parent 下真实 child rows、唯一 ordinal、kind/status/input/digest/run/owner binding/request actor，并重算 deterministic successor UUID；
3. frozen snapshot：pin、contribution、provider episode epoch、owner episode `committed_view`、frozen descriptor、contract version/digest；target 与 successor input 的 pin/key/contract 引用必须与该 snapshot 一致，successor pin 必须 active。

normalized success reply 要求 `v=1`、`disposition=committed`、target `effect_id`、ordered `emitted`、`revision=0`、`claim=NULL`，且 model/tool finish reply 不得带 `input/execution/ready_effects/reason`。invented、omitted、reordered、duplicate successor，substituted `replay`，revision drift，wrong outcome/status，或 error-after-write 均 mismatch；mismatch 走既有 `invalid_reply` rollback path，不 publish settled success。genuine error reply 只有在 reread 证明 target 仍是 exact pre-settlement claim、无 outcome/digest、无 successor 且 run 未结束时才可 commit 为 `refused`。

底层 closed union 仍保留 `replay`；但 finish target precheck 要求 serialized lane 上 effect 仍为 `claimed`，所以 driver-core-v2 finish 不存在合法 replay publication。该 lane 将 replay fail-closed 为 inconsistent state，而不是扩展底层 replay 语义。实现没有修改 schema/DDL、没有新增 reducer/direct DML/general SQL port、没有扩权。

## 2. M4 gate evidence

设计文档：`docs/designs/v29-g2-driver-core-v2.md`。
新 gate：`v29/tests/test_g2_driver_core_v2.py`。

静态命令实跑退出码 0：

```bash
PYTHONDONTWRITEBYTECODE=1 /Users/wxl/Projects/pg-agent/.venv/bin/python v29/tests/test_g2_driver_core_v2.py
```

输出：

```text
[lane] driver_v2.prepare_claim pass
[lane] driver_v2.prepare_recovery pass
[lane] driver_v2.finish_legacy pass
[lane] driver_v2.boundary pass
[counts] static_cases=162 live_cases=0
[passed] g2-driver-core-v2; live=no; lanes=4; cleanup=not_applicable
```

live 命令实跑退出码 0：

```bash
PYTHONDONTWRITEBYTECODE=1 /Users/wxl/Projects/pg-agent/.venv/bin/python v29/tests/test_g2_driver_core_v2.py --live
```

输出：

```text
[lane] driver_v2.prepare_claim pass
[lane] driver_v2.prepare_recovery pass
[lane] driver_v2.finish_legacy pass
[lane] driver_v2.boundary pass
[counts] static_cases=167 live_cases=133
[passed] g2-driver-core-v2; live=yes; lanes=4; cleanup=pass
```

四个 lane 均通过；无 lane 被跳过。live marker 的 `cleanup=pass` 由 gate 对每个 scratch world 的 cleanup proof 断言支持。

### Required mutation and reverse control

`driver_v2.finish_legacy` 的 live mutation lane 使用 production `SqlCordisDriverPort.finish`、真实 SessionAPI start/prepare、真实 g4v2 migration chain、actual runtime/readonly LOGINs 和一次 fake typed gateway callback。fault cursor 只在真实 `advance_v2` 执行后替换返回 bytea 中的 emitted successor；没有替换 SQL reducer、production adapter、ACL 或 provider。实测覆盖：

- `PortError.code == "invalid_reply"`；
- rollback 后 parent effect 仍为 `claimed`，`outcome IS NULL` 且未 settled；
- run snapshot 恢复到 pre-finish 状态；
- 无 real successor、无 invented successor、无 durable event；
- writer/observer connections IDLE；
- one-use handle 已消费，不能重用；
- scratch cleanup proof 通过。

reverse control 不注入 fault：truthful reply commit 后，返回的 ordered `emitted` 与数据库中按 ordinal 重读的 child effect IDs 完全相等，parent success/outcome 持久化，且 exactly one event receipt 存在。

### Other live boundary cells actually covered

同一 gate 还覆盖 restart/no-old-handle isolation、two-connection one-winner competition、foreign cancel terminal、ready obligation、ambiguous durable facts、permission refusal、GC-08 projection recovery、tool error/unknown lanes，以及真实 commit ACK boundary：

- connection loss before commit：独立 observer 看到原 claim 保留，无 successor/event；
- ACK loss after real commit：独立 observer 看到 exactly one settled effect/outcome、real successor/event；
- 两种 `commit_unknown` 都 discard writer/quarantine run，不自动 retry/reclaim/replay。

## 3. Protective regressions

以下命令均从 worktree root 实跑，退出码 0：

| Command | Final output |
|---|---|
| `PYTHONDONTWRITEBYTECODE=1 /Users/wxl/Projects/pg-agent/.venv/bin/python v29/tests/test_m2_driver_port.py --live` | `PASS static_cases=128 live_cases=74 mode=live` |
| `PYTHONDONTWRITEBYTECODE=1 /Users/wxl/Projects/pg-agent/.venv/bin/python v29/tests/test_settlement_projection.py` | `[passed] v29 settlement projection; cases=130` |
| `PYTHONDONTWRITEBYTECODE=1 /Users/wxl/Projects/pg-agent/.venv/bin/python v29/tests/test_m3_dispose_recovery.py --live` | `[passed] v29 m3 dispose recovery checks; static_cases=37; live_cases=293; live=yes; cleanup_proof=true,true,true,true; exit_code=0` |

M3 live lanes分别输出 `crash_restart=84`、`lost_ack=97`、`competition=89`、`lock_order=23`，每个 lane `cleanup_proof=true`。M2 与 settlement projection 的 scratch cleanup 由 fixture 内断言强制执行，final marker 不单独打印 proof payload。

## 4. Lane verdicts

- `driver_v2.prepare_claim`：**met**。static/live lane 通过，包含 authority、foreign/copied/stale handle、competition、cancel/terminal、ready-obligation 与 permission refusal cells。实际将 lease 设为 1ms 并以 database clock 证明已过期后，仍为 `no_work`，原 attempt/fence/claimed 不变。
- `driver_v2.prepare_recovery`：**met**。valid/refused/missing GC-08 recovery matrix 保持 projection-only/zero dispatch；projection authority 未被 legacy finish 替代。
- `driver_v2.finish_legacy`：**met**。production precommit reread/compare/rollback 由 static reply faults、genuine error reverse control、live invented-successor fault、truthful reverse control 与 restart isolation 实证。
- `driver_v2.boundary`：**met**。busy/busy-entry、rollback、commit_unknown before/after real commit、one-use handle、restart 与 IDLE boundary cells 通过。dict fake handle/token 与 arbitrary settlement envelope 另有直接 static 拒绝断言，且无 settle commit。

## 5. Remaining boundary

M4 只关闭 scoped driver-core-v2 milestone。它没有声称 G2 Core 或 integrated closure 完成；没有改变 v1 criterion/evidence/outstanding obligations；没有关闭 D-M2-01/02；没有支持 listener/interaction successor shape；也没有把 legacy refresh/owner projection 移入 `SqlCordisDriverPort`。这些仍需后续 milestone 独立验证。
