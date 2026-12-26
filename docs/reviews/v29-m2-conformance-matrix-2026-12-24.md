# V29 M2 — Cordis Ports: Real Authority Slice conformance matrix

日期：2026-12-24。最终代码基线：`f198b9c`（M2-A…D 及评审修正）；D-G2-17 前置修复：`e8410b3`。M2-E 文档本身是代码证据收尾，不改变运行时行为。

## 1. 判定

M2 在计划范围内交付四个现存 Protocol 的生产实现映射与真实 adapter：

- `CordisCommandPort.execute`：**pass（scoped）**。
- `CordisQueryPort.query`：**pass（scoped）**，只覆盖 `command_receipt` 与 `current_run` 两个点查。
- `CordisSessionCommandPort.send`：**pass（scoped）**，复用 G4 六动词权威。
- `CordisDriverPort.prepare`：**partial**。
- `CordisDriverPort.finish`：**partial**。

M2 不等于 G2/G2-Core 关闭，也不把原 G2 `G2-PORT-PROTOCOLS` 规范行从 `not_run` 升级为 `pass`。跨 gate evidence 的绑定仍由 M1 cross-coverage 合同决定。

## 2. 逐方法覆盖

| Protocol / 方法 | 生产实现 | 真实 authority | 结果 | 边界 |
|---|---|---|---|---|
| `CordisCommandPort.execute` | `v29/cordis/sql_command_port.py::SqlCommandPort` | 唯一 `v29_cordis.advance(uuid,bytea)` | pass | 三 command kinds、五 reconcile actions、canonical/base64、ID 本地推导+SQL 重验、replay/conflict/deferred、rollback/commit unknown；不恢复 28-method API。 |
| `CordisQueryPort.query` | `v29/cordis/sql_query_port.py::SqlQueryPort` | 独立 `v29_readonly` observer 上的固定参数化 SELECT | pass | 仅 `command_receipt` / `current_run`；subject 从已认证 writer 绑定；missing 与不可见同字节；不声称 RLS 或通用资源 ACL。 |
| `CordisSessionCommandPort.send` | `v29/runtime/sql_session_port.py::SqlSessionPort` | G4 `session_start/poll/wait/cancel/steer/respond` 六函数 | pass | 六动词 literal SQL whitelist；原 bytes/回包；SessionBinding/receipt 仍在 SQL；不新增第七动词或第二 authority。 |
| `CordisDriverPort.prepare` | `v29/runtime/cordis_sql_driver.py::SqlCordisDriverPort.prepare` | `g4v2` `advance_v2` claim + READ COMMITTED 同锁可见性重读 | partial | 真实 model/tool claim、竞争、no-work/refused、projection-only 恢复交接；descriptor-bearing claim 不支持，live deferred 不可达，不发送 provider IO。 |
| `CordisDriverPort.finish` | 同类 `finish` | `advance_v2` / frozen `advance` 的 typed legacy settlement | partial | 仅显式 legacy/no-V25 lane；responded_ok/error/send_uncertain；known_not_sent 零 settle 且拒绝；production V25 finish 与 projection-only finish 不覆盖。 |

`refresh` 不是这四个 Protocol 的方法，保持 **uncovered by these Protocols**；旧 `CordisSqlDriver` 与 RuntimeWorker 调用路径不变。

## 3. Gate 证据

以下命令均在最终代码基线 `f198b9c` 上用 `uv run --frozen python` 实跑，退出码均为 0：

| Gate | Static | Live | 结果 |
|---|---:|---:|---|
| `test_m2_port_boundary.py` | 210 | 0 | pass |
| `test_m2_command_port.py` | 195 | 186（live 总 385） | pass |
| `test_m2_query_port.py` | 603 | 61 | pass |
| `test_m2_session_port.py` | 357 | 87 | pass |
| `test_m2_driver_port.py` | 258 | 187 | pass |
| `test_settlement_projection.py` | 130 | 含真实本地 process fixture | pass |
| `test_session.py` | 44 | gateless | pass |
| `test_g2_cross_coverage.py` | 344 | pure validator | pass |

Live evidence 均使用 disposable PostgreSQL 18.4 和 FakeProviderGateway；没有真实 provider/network IO。Query live 分别为 g2 24 / g4 35 并给出 ordered row-state zero-mutation proof。Session live 覆盖 nonempty event/cursor、stale/foreign steer/respond、read rollback finalization 与 migration ledger readback。Driver live 覆盖 lease expiry、post-observation competition、commit-before-ACK-loss 与 uncertain-before-commit、projection-only recovery、obligation/terminal negatives、advisory-lock retirement 与 cross-database rejection。

## 4. 保护性基线

D-G2-17 后 active G3 contract 为 v3，full regression 基线为 **26 gates / 1318 cases + aggregate 19/19**。G2 仍为 **8 gates / 2585 cases**，G1 `execution_sha256=f931811e…` 不变。M2 新 gate 不挤入该分母。

最终完整回归结果在收尾提交前记录于 §6；只有实际 exit 0 才写 pass。

## 5. 非承诺与残余

- 不证明 G2/G2-Core 关闭；原 G2 coverage 仍为 2 pass / 2 partial / 11 not_run / 7 not_applicable。
- 不实现 scanner、auto-dispose、upgrade、后台重试或外部 IO 重放。
- Query 不提供任意 scope/fiber/episode/contribution/pin/run 历史查询，不把表级 SELECT 当租户隔离。
- Driver `prepare` 不证明 provider send、V25 permit/owner 接线、descriptor-bearing claim 或其余 effect kinds。
- Driver `finish` 不证明 production V25 durable result finish、projection-only finish、arbitrary envelope 或 known-not-sent 投影。
- Legacy lane 的 run-level owner isolation 仍由 trusted composition root 断言；bridge 只能使 lane 不可变、绑定 handle 并做 SQL no-obligation recheck，不能自证部署永不混用 projection/legacy owner。
- 不改变 frozen G2 schema/manifest、M1 scope/evidence、G3 registry/aggregate 或 G4 既有测试。
- 不声称 exactly-once、multi-host、universal clock、独立 lease provenance 或 general PostgreSQL `LedgerPort`。

## 6. 最终验证记录

### Focused verification（最终代码基线，全部 exit 0）

```text
test_m2_port_boundary.py: cases=210
test_m2_command_port.py: static=195; --live cases=385 live_cases=186
test_m2_query_port.py: static=603; --live live_cases=61 cleanup_proof=true,true
test_m2_session_port.py: static=357; --live live_cases=87 cleanup proof complete
test_m2_driver_port.py: static=258; --live live_cases=187 cleanup proof complete
test_settlement_projection.py: cases=130
test_session.py: cases=44
test_g2_cross_coverage.py: cases=344
```

2026-12-26 合并回 `main` 时额外保留了 main 独立加入的 `914ef1b` 提交前事务状态重读校验，并适配了不透明 handle 与 M4 gate 的兼容；上述 Driver 计数不变，`test_g2_driver_core_v2.py` static 297 cases 通过。该整合不改变本节历史分支基线 `f198b9c` 的证据边界。

### Full protective regression

在最终代码基线 `f198b9c` 上实跑：

```bash
uv run --frozen python tools/check_g3_regression.py --through G3-S8 --full
```

结果：exit 0。关键输出：

```text
g3_frozen=pass g1=pass_green g2=pass execution_sha256_unchanged=true
g3_aggregate=pass commands=19 validate_g0=pass doctor=pass contracts=pass seam=pass session_g1=pass session_g1r=pass v25_port=pass evidence_store=pass artifact_paths=pass g1_vector_runner=pass accept_default=pass accept_g2=pass g2_registry=pass g2_advance=pass g2_install=pass g4_agent_loop=pass g4_agent_loop_live=pass g4_terminal_barrier=pass g4_terminal_barrier_live=pass
g3_regression=pass through=G3-S8 gates=26 cases=1318
```

Regression runner 明确包含 `test_agent_loop.py` / `test_terminal_barrier.py` 的 static 与 `--live` 四条 G4 aggregate，均 pass；因此不另行列举重复 live 运行。G1 execution SHA 仍为 `f931811e0826bd0e88f9d73491f8b035244295759ad1df07fdea6b03da1b0978`，G2 accept/evidence 保持 pass（既有分母 8 gates / 2585 cases）。M2 新 gate 未计入 26/1318。

### 相关本地提交链

```text
f1c27f3  M2-A command port and transaction boundary
1ac39c3  M2-B query port
884baf2  M2-B repeatable-read correction
40fad69  M2-C session port initial implementation
6fc23de  M2-B live mutation-evidence correction（实际落在 M2-C 之后，见 deviation ledger）
972bf95  M2-C transaction/evidence corrective remediation
6d52d99  M2-C read-finalization fault coverage
5eaf93f  M2-D driver bridge initial implementation
7a04c45  M2-D first Oracle corrective remediation
0c0e2ce  M2-D transaction cleanup second pass
f198b9c  M2-D cleanup/snapshot-isolation final pass（Oracle scoped acceptance）
1ea26a6  initial M2-E documentation（早于修正完成，内容由本收尾修正）
```
