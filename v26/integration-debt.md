# v26 集成债登记

日期：2026-12-05 · 状态：**问题清单，不是设计** · 用途：v26 是探索性验证项目，不解决集成问题；本文把「正式版必须回答什么」逐条登记，避免正式版从零重新发现。
维持纪律：**本文只写问题与已知事实，不写答案。** 出现答案时，它属于正式版的设计文档。

---

## 为什么需要这份清单

v26 的五层（L0 执行 / L1 账本 / L2 组合面 / L3 host / L4 检索）分属三个版本血统：L1 来自 v24，L3 来自 v25，L0/L2/L4 是 v26 新设计。它们各自有合同，**但两两之间的接缝没有任何一份文档**。v26 按探索性范围不解决这些接缝，于是它们成为正式版的输入。

---

## D1 · L1 ↔ L2：账本与组合面

**已知事实**
- v24：10 张冻结表，`v24.advance(p_effect_id, p_outcome)` 是唯一领域写口（`v24/sql/30_advance.sql:85`）。
- v26：`fiber registry` / `pin` / `逆账本` 设计为 `pg_cordis` 纯 SQL 扩展（`v26-roadmap` §4 Phase A）。
- `v26/contracts/schema/` 对 `v24` 的引用数：**0**。

**正式版必须回答**
1. `pg_cordis` 的 fiber/episode 与 `v24.runs` 是同一身份还是两张表？
2. effect 的第一写入者是 `advance`，还是 `pg_cordis` 的逆账本写入函数？两者冲突时谁先？
3. `advance` 是否仍是唯一写口？若不是，新的单权威写入点如何机检（防止旁路）？
4. 组合事务与账本事务是同一个 PG 事务，还是嵌套？

---

## D2 · L1 ↔ L0：receipt 与 effect journal

**已知事实**
- v26 Z1b 定义了 `pgagent_wasm` 的 catalog 与 `step_receipt`（v0/v1/v2 draft）。
- v24 账本有 effect journal、claim、receipt（v24 血统）。
- 两套 receipt 的形状没有映射文档。

**正式版必须回答**
1. `step_receipt` 与 v24 effect receipt 是同一记录的两个视图，还是两条独立记录？
2. wasm 步在事务内成功、但外层 effect 最终 unknown/abort 时，receipt 如何标记？
3. 审计时以哪一套为准？另一套是派生还是并列？
4. `output_hash` / `output_commitment_contract`（Z2 裁决）如何与 v24 journal 的既有字段对齐？

---

## D3 · L2 ↔ L0：host import 回调

**已知事实**
- C7/C8 要求 `invoke`/`query` 只能转发到「经特权注册、带批准链和授权上下文的 SQL 函数」。
- 这些 SQL 函数应由 `pg_cordis` 提供，而 `pg_cordis` 尚未实施。
- v26 的探索性范围（W7）只用 wasm body，不用 host import 嵌套。

**正式版必须回答**
1. 回调注册的特权通道是什么（`SECURITY DEFINER`？独立扩展？安装期脚本？）；
2. 不可伪造上下文令牌（backend-local）如何传递，SQL 函数名为何不能作为授权凭据；
3. 嵌套调用的 capability 传播与预算收窄，在哪一层强制；
4. 回调失败/超时与 `pgwasm` 防火墙的交互（C3 的错误分类如何穿透回调边界）。

---

## D4 · L3 缺位：host/pump 的残余职责

**已知事实**
- `v25-execution-host-core` 明确**不**规定 Rust crate、provider adapter、fair scheduler（§9 非目标）。
- `v25/rust` 有 95,466 行在 `v25/m1-c2-2026-11-29`，C2 是未验收 WIP；M0 基线在 main。
- v26 的 10 步里没有任何一步实现 L3；W7 用测试驱动代替 host。

**正式版必须回答**
1. L3 是**薄驱动**（model loop + process body 派发 + scheduler）还是**保留硬核**（v25 的三态/fencing/恢复全套）？
2. 若是薄驱动，`owner_epoch` / `fencing` / `deadline` 归 L2 还是 L3？一个 fiber 同时有 wasm 步与 process 步时，谁持有 `owner_epoch`？
3. `v25/rust` 的复用边界：wire/launcher/registry 可复用，parity 机器不可复用——正式版是否还有 parity 需求？
4. 被 GitHub 大小限制卡住的 `m1-*` 分支与 bundle，正式版如何处置（历史保留 or 只留代码快照）？

---

## D5 · 运行时迁移：v24/v25 → 正式版

**已知事实**
- v24 是当前唯一可运行的 agent 运行时（`v24/host/worker.py` 1540 行 + UI + 账本）。
- v26 不写生产代码，不产生迁移路径。
- 正式版计划「V24+V25+V26 从零整合重写」。

**正式版必须回答**
1. 重写期间 v24 是否继续服务？双写/双读如何避免两套权威？
2. v24 的 10 张冻结表是沿用还是重设计？沿用时 schema 迁移策略是什么？
3. 验收标准：什么证据能证明正式版「不弱于 v24 + 不弱于 v26 的可行性结论」？
4. 迁移期数据（journal/历史 effect）如何保留可审计性？

---

## W4 探索结论（2026-12-05）

**状态**：W4 red / W9 rejection path；W5–W8 未启动。

- P3（组合面权威行锁与逆账本）未建立：写面封闭、23/23 deterministic inverse、append drain、backend-scoped marker、合法并发 root 已取得 spike 证据，但 `intent-vs-seal` 的 fixture/runtime 证据形状仍使 hard assertions fail。
- 对 D1 的新增输入：正式版必须先定义 append/intent Active 准入、Unloading drain、seal 扫描三者的权威边界，以及 fixture-injected 与 runtime-produced 证据的 schema 级区分。
- 对 D2 的新增输入：transaction-local root guard 不能变成跨 backend 全局锁；正式版需重新证明同事务第二根拒绝与跨 backend 并发可共存。
- W4 spike schema、角色、fixture identity、global marker 与 evidence evaluator 不得直接晋升为生产实现。

---

## 使用方式

- v26 的每个 W 步收尾时，若发现新的接缝问题，**追加到本文件**，不改答案。
- 正式版立项的第一份文档应逐条回应 D1–D5，回应即关闭。
- 本文件不参与 v26 的任何 gate；它是交接物，不是验收物。

---

## 2026-12-06 W5 startup supersession addendum

本节只追加，不改写上文 D1–D5 与 2026-12-05 W4 red / W9 rejection path 的历史登记。

1. **状态 supersession**：上文 “W4 red / W9 rejection path；W5–W8 未启动” 是历史状态。当前 W4 authoritative machine fact 是 infra-repair final run `w4-20261205T203321Z-59514x324000` 的 **green spike-only**；summary SHA-256 `db0664aefd4224915489a5ba633f103940da19987566fd134204bc21dfef586f`，handoff SHA-256 `f961e60c791afeb0a8fabe8e2e9d0ed80e43163988cd6ede8ef890ff75b078a9`，边界仍为 `spike_only_not_production`。
2. **D1–D5 均未关闭**：W4 green spike-only 不回答账本/组合面身份、receipt 映射、host import 回调、L3 职责或运行时迁移问题；也不关闭 production schema/roles/scope、完整 RetirementTx/CompensationSpan、观察隔离、owner repair、retention/GC 或 integration debt。
3. **W5 startup 授权边界**：owner 2026-12-06 授权实现 W5 startup conditions，且 W5 Deep Plan 必须用 Deep Plan 工作流。`docs/reviews/v26-w5-launch-decision-2026-12-06.md` 只授权后续 Deep Plan；不授权 W5 implementation、Orchestrate 实施、SQL、gate 或 evidence generation。
4. **新增正式版问题（仍只登记问题，不写答案）**：W4 handoff 是 singleton overwritten path 且 §14 字面嵌套 fidelity 未裁决。正式版必须回答：handoff/evidence registry 是否 run-scoped immutable 或 append-only；W4 这种 runtime-produced roster 与 fixture-based corruption variants 在 schema 中如何显式分型；`effect_version` 等 identity fields 是否必须在 post-commit observer projection 中自包含；lock-tier evidence status/evidence_ref 的严格 machine schema 是什么。
5. **当前输入 pin**：`v26/w5/input-manifest.json` 记录 emitted 9 与 registry-18 语义、forbidden dependencies、sealed rosters 和四个 handoff 缺字段 disposition。`effect_version` evidence-derived；`prefix_points` evidence-derived projection；`fixture_id` 与 `corrupt_variants` missing/unadjudicated。任何后续 Deep Plan/implementation 都不得把这些缺口当作已关闭。
