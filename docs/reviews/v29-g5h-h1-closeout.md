# V29 G5H H1 收口（2026-12-27）

**状态：** H1 scoped closeout。**不是** H2/H3/H4 gate PASS，不是 production activation。  
**LoopX goal：** `v29-g5h-g0`；**基线：** `main` / `a1bd6d69`。  
**范围：** migration 18（事件业务 schema）、attempt 状态机、17 受控 entry 投影、崩溃/审计/注入测试、文档同步。

---

## 1. 结论

**H1 在其声明范围内完成：** 18 已注册、可安装、两轮 accept；七事件状态机与 fold 已实现；`harness_event_append` 只在授权角色可用；legacy 注入负例通过；17 的 `run_stream_project_entry` 只投影、不写事件。

**H2a 可以开始**，但需先接受 D-G5H-14 的基线：claim/fence 校验先于 semantic-slot replay，claim 失效后不 replay。

## 2. 交付

| 项 | 证据 |
|---|---|
| 18 validator + fold + append | `v29/cordis/schema_v4_harness.sql`（3 函数）、`harness_ddl_manifest.json`；commit `b7b138b6` |
| 17 entry 投影 | `v29/cordis/schema_v3_streams.sql`（5 函数）、`stream_ddl_manifest.json` |
| 注册 | catalog 18、`g5h = 1–5,7–18`、probe 19；commit `450234ef` |
| 状态机测试 | `test_harness_attempt.py` 3238 cases |
| 崩溃/注入测试 | `test_harness_crash.py` 115 cases；CR-01…05/10/11/12/14 覆盖，CR-06…09/13 `not_applicable` |
| 回归 | `test_harness_registry` 243、`test_stream_registry` 196、`test_stream_append` 789、`test_g5_registry` 100、`test_g5_executor_registry` 139 |
| accept | `g5h` ×2 与 `g8s` ×2 均 `pass probe=19 cleanup=pass` |
| 文档 | HC §12.2 函数清单、HA §10.3.1、HM `MIG-03`/`MIG-10` PASS、HL D-G5H-15 resolved |

## 3. H1 退出清单（对照计划 §6.2）

| 条件 | 状态 |
|---|---|
| `g5h` 精确安装 `1–5,7–18`；`g5`/`g8s` 边界不变 | 通过 |
| version 6 未加载；probe 19 | 通过 |
| 两轮 clean accept、replay、cleanup | 通过 |
| 18 manifest 与函数 inventory | 通过（`test_harness_registry`） |
| legacy event validation 未放宽 | 通过（注入负例） |
| 非 Harness kind 不能经窄 writer 写入 | 通过 |
| 合法/非法状态迁移 | 通过（3238 cases） |
| 同授权并发只产生一个 attempt | 通过（同槽位并发） |
| exact replay 不消耗 allocator | 通过 |
| prepared 崩溃 → unknown/debt | 部分：fold 与 event 层通过；debt writer 属 H3/H2 |
| 重复/跳号/冲突/迟到/sealed audit | 通过 |
| event/entry 原子提交与回滚 | 通过 |
| authority role 无新增越权 | 通过（42501 负例） |

## 4. 未闭合与风险

| ID | 项 | 影响 | 责任 |
|---|---|---|---|
| R1 | **D-G5H-14**：claim 失效后不能 replay | H2 若需历史 replay 必须加只读授权 | H2a |
| R2 | `harness_event_append` 只按 effect claim 校验，未接 G4 `ProviderGateway` | H2a 需要把 dispatch/claim 上下文接上 | H2a |
| R3 | debt writer 未实现 | unknown → debt 只在事件层；真实 debt 表属 H3 | H3 |
| R4 | `STR-24/P-04` seal-before-entry | 已在 H1-03 覆盖两种并发顺序，但真实 run terminal trigger 未接 | H2a |
| R5 | listener 路径未开始 | H2b（A+ 拆分） | H2b |

## 5. 建议

1. H2a 先接 `ProviderGateway` 与 claim 上下文，再跑 C17/Rust/MoonBit 三语闭环。
2. H2a 必须显式测“tool settlement 拒绝误路由 listener”的负控制。
3. 不在 H2a 开 listener；H2b 以 listener writer 接缝为前置。

**本文件不是 gate PASS；H1 完成仅指其声明范围。**
