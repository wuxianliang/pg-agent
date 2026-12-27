# V29 G5H-R2-00 — 接线与 Authority 前置审计（2026-12-27）

**基线：** `main` / `c3a41cb1`  
**范围：** 只审计与冻结 R2 接线；不实现、不改 SQL。  
**结论：** R2-01/03/04 **GO**；R2-02 **CONDITIONAL GO**（需新增窄 identity reader）；R2-05 起依赖 01/02。**R2 不能只靠现有 grant 完成身份构造。**

---

## 1. 接线事实（冻结）

| 事实 | 证据 |
|---|---|
| `RuntimeWorker` 默认 gateway 是 `FakeProviderGateway` | `v29/runtime/worker.py:124` |
| worker 每步调用 `driver.settle`；`settlement_envelope` 对 `withheld` 抛错 | `worker.py:84`、`:261` |
| worker 把 `step.context` 原样放进 `GatewayDispatch` | `worker.py:215` |
| `HarnessGateway` 只接受 `tool_call` | `harness_gateway.py:93` |
| `compose_harness_dispatch` 明确“not wired into the worker” | `harness_dispatch.py:703` |
| T2 要求 `run_stream_state` 存在，否则 `stream_state_missing` | `harness_dispatch.py:107`、`:304` |
| T2 要求同连接、`autocommit=False`、IDLE | `harness_dispatch.py:268` |
| `CordisSqlDriver` 暴露 `self.connection` | `cordis_sql_driver.py:61` |

**冻结方案：**

- 新增 `RoutingGateway`（R2-04）：`model_call` → 原 gateway；S1 `tool_call` → HarnessGateway；禁止失败 fallback。
- `RuntimeWorker` 增加显式 opt-in 与 withheld 驱动决策（R2-03/04）；默认 G4 路径不变。
- 每个 attempt 重建 composition；T1/T2 共用 driver 的 writer 连接，入口必须 IDLE。
- V25 projection recovery 仍在 send 前优先。

---

## 2. 身份材料来源

| 字段 | 权威来源 | 状态 |
|---|---|---|
| `contract_digest` | `pins.contract_digest`（`schema_v1.sql:471`）或 `contributions.contract_digest` | 可读 |
| `descriptor_digest` | `pins.frozen_descriptor` 的 digest / `contributions.descriptor_digest` / effect input | 可读 |
| `budget_digest` | 受信 budget 配置，由 builder 计算 | 可构造 |
| `state_revision` | migration 19 episode snapshot；无快照时为 0 | 可读（需 read op） |
| `binding_digest` | HC §6.4 对象：`admission_id/approval_id/attestation_id/artifact_digest/build_id` + claim + pin + digest | **来源存在，但 runtime 无权直接读** |

**关键缺口：**

- `pgagent_wasm.artifact_admissions` 仅 `v29_readonly` SELECT；`artifact_build` / `artifact_build_attestation` 无 runtime/executor SELECT。
- `v29_cordis.wasm_artifact_approvals` / `wasm_build_bindings` 由 `v29_cordis_executor` 拥有，但未给 runtime SELECT。
- `pgagent_wasm.admission_binding` / `admission_exists` 只授给 `cordis_executor`，runtime 无 EXECUTE。

**结论：** R2-02 需要 **additive 窄 reader**（`SECURITY DEFINER`，owner `v29_cordis_executor`，EXECUTE TO `v29_runtime`），返回 binding 所需的 artifact 身份字段；不得给 runtime 开放通用 artifact 表 SELECT。

---

## 3. `run_stream_state` 初始化

- 全仓 SQL 无 `INSERT INTO v29_cordis.run_stream_state`；只有测试手插（preflight 已断言）。
- `runs` 无 principal/session；`session_bindings` 按 `current_run_id` 提供 `session_id/principal/binding_generation`。
- runtime 已有 `GRANT SELECT ON ALL TABLES IN SCHEMA v29_cordis`，但无 stream state INSERT。

**冻结方案（R2-01）：** migration 22 `run_stream_ensure(request bytea)`：

1. 按 `run_id` 读 `session_bindings`，要求 `current_run_id` 命中且 `closed_at IS NULL`；
2. 写 `run_stream_state(run_id, principal_id, session_id, binding_generation)`，`ON CONFLICT DO NOTHING`；
3. 若已存在，校验 identity 一致，不一致 `refused`；不重置 closed/producer/seq；
4. `SECURITY DEFINER`、owner executor、EXECUTE 仅 runtime；advisory-first 与 17 的锁序一致。

`g5h` 到 22、probe 23；不改 17/18/19/21。

---

## 4. ACL / 事务 / 部署

| 项 | 现状 | R2 处置 |
|---|---|---|
| `execute_step` EXECUTE | 只授 `v29_wasm_executor`；runtime 无 | 部署前提 A5-P；测试 scratch 显式 grant；代码不执行 GRANT |
| stream state INSERT | 无 runtime grant | 经 migration 22 函数 |
| artifact 元数据 SELECT | runtime 无 | 经 R2-02 窄 reader，不开放表 |
| 连接 | driver 暴露 connection；T2 要求 IDLE/autocommit False | composition 持有并校验，禁止第二连接 |
| 全局 advisory lock | 持有到 commit | 记录基线，不优化 |

---

## 5. GO / NO-GO

| 工作包 | 判定 | 条件 |
|---|---|---|
| R2-01 stream init | **GO** | migration 22 + guard + 两轮 accept |
| R2-02 identity builder | **CONDITIONAL GO** | 先批准并实现窄 identity reader；否则 STOP |
| R2-03 驱动决策 | **GO** | 代码 + 单测；不改 G2 |
| R2-04 Worker 路由 | **GO** | 默认路径兼容 |
| R2-05+ composition/live | **依赖** | 01/02/03/04 全 PASS |

**需要 owner 追加确认：** identity reader 是否随 R2-01 一起进 migration 22（推荐），还是单独 migration 23。若拒绝新增读 API，R2-02 无法在不合成身份的前提下完成，R2 应停在 R2-01/03/04。

---

## 6. 证据

- `v29/tests/test_harness_runtime_preflight.py`（30 cases，静态断言上述事实）
- R1 closeout §9.5、final acceptance §6–7
- 本审计不修改任何 SQL/ACL；所有 grant 事实来自 committed schema 文件。
