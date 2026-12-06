# v26 可行性裁决：当前探索未建立完整可行性

日期：2026-12-05 · 状态：**W9 rejection path — 探索停止，不进入 W5** · 性质：探索性验证裁决，不是生产批准
权威排程：`docs/plans/v26-exploratory-validation-plan-2026-12-05.md` §6；`docs/plans/v26-w3-w9-autonomous-schedule-2026-12-05.md`
Oracle 裁决：`docs/reviews/v26-w4-oracle-adjudication-2026-12-05.md`

## 0. 结论

**当前 `pgwasm` + `pg_cordis` 探索没有建立完整可行性。** P1/P2 在 spike 范围取得正向证据，P3 在 W4 仍为红色，P4/P5 未执行。按排程停止条件，W4 不再进行第三轮修复，W5–W8 不启动。

这不是「pgwasm + pg_cordis 不可能」的证明，而是「当前 W4 状态机、锁与证据实现不足以支撑继续」的否决结论。正式版必须把 W4 作为失败样本重新设计接缝，不能把局部 pass 当作底座可用。

## 1. P1–P5 四态

| 命题 | 状态 | 证据 | 边界 |
|---|---|---|---|
| **P1** 受信纯计算 body 可在 PG 库内加载执行，且每 step/attempt 不共享可变 guest 状态 | **pass（spike）** | W2 `7e17c81`；两次独立 gate 66/66 pass；memory/global/table/handle freshness + known-reuse control | 不覆盖生产 artifact policy、external ref、权限、Linux |
| **P2** 引擎故障不杀死 backend，trap/ERROR/cancel 后可继续服务 | **pass（spike）** | W3 `014b831`；两次独立 gate 2100 pass；trap/受保护 PG ERROR/外层 ERROR/cancel/timeout/fuel 循环 | 不覆盖 hard wall-clock、nested/reentry、threaded worker、生产启用 |
| **P3** 组合面权威在 PG 行内可证明：并发无旁路写、逆回放只回收自己的贡献 | **fail / partial** | W4 最终独立复跑 `w4-20261205T141521Z-82917x493000`：pass=1051, fail=42, missing=9（全部 preauthorized），unexpected missing=0 | 写面封闭、23/23 deterministic inverse、append drain、concurrent roots 已 pass；intent-vs-seal evidence shape 仍红 |
| **P4** 至少两种语言 body 共享同一 ABI 并被同一引擎执行 | **missing** | W6 未启动 | 不能从 W2 的单语言 zero-import probe 外推 |
| **P5** 崩溃后从 PG 行恢复，不重复效果、不丢逆、unknown 不当失败重试 | **missing** | W8 未启动 | W3 的故障注入不等于 W8 的崩溃恢复矩阵 |

## 2. W4 最终证据

### 2.1 权威 run

- command：`uv run --frozen python v26/w4/run_checks.py`
- run id：`w4-20261205T141521Z-82917x493000`
- exit：1 / `RESULT FAIL`
- counts：`pass=1051, fail=42, missing=9, not-applicable=0`
- unexpected missing：0
- preauthorized missing：`W4-MISS-04/06/08/09/10/15/16/17/18`
- evidence：`v26/w4/evidence/w4-20261205T141521Z-82917x493000/summary.json`

### 2.2 已真实成立

- 写面封闭与旁路写机检（W4-01 pass）；
- 23/23 deterministic inverse constructs（W4-03 pass）；
- exact-retry precedence、canonical key order、consumer rollback comparator 已修；
- backend-scoped root marker 与合法并发 root 共存（valid-concurrent-roots pass）；
- append-vs-seal 的 runtime holder → transition_unloading drain → seal 因果链 pass；
- `W4-MISS-17/18` 正确登记，未伪造直接成功 overlap。

### 2.3 仍未成立

- `intent-vs-seal` 的 evaluation scan matrix 未传播 `evidence_origin=fixture_injected` / `fixture_injected=true`，Lane C 按 Oracle 裁决判 `active_status_matrix_exact=false`；
- 上述差异传导为 `writes_without_required_lock` 与 `post_commit_observer_exact` 两个 hard assertion fail；
- 42 个 explicit fail cells 全部集中在 intent schedule 及其 post-commit projection；
- W4 handoff 仍 `gate_result=fail`、`sealed_rosters=[]`。

## 3. 停止理由

1. Oracle-mandated frozen-tree repair rerun 已消耗；继续修复会违反「一次修复性重跑」纪律。
2. 剩余红色是证据形状与状态机接缝问题，不是单个代码 bug；需要正式版重新定义 W4 的验收接口，而不是在 spike 内继续补丁。
3. W5 依赖 W4 的 green handoff 与 sealed rosters；当前条件不满足。
4. W6/W8 是独立命题，不能绕过 P3 先做。

## 4. 对正式版的输入

正式版应从以下问题重新开始，而不是复制 W4 实现：

1. **状态机**：append/intent 的 Active 准入、Unloading drain、seal 扫描三者的权威边界如何表达；直接成功 overlap 是否应作为需求，还是只验收 drain 因果链。
2. **root marker**：正式版是否需要 transaction-local root guard；若需要，如何同时满足同事务第二根拒绝与跨 backend 并发不被全局串行化。
3. **证据形状**：fixture-injected 与 runtime-produced 证据如何在 schema 层区分，避免 evaluator 依赖嵌套 key 传播。
4. **基础设施**：并发 schedule 的 timeout 必须与语义失败分离；基础设施重跑不能消耗语义修复额度。
5. **W4 不可复用项**：spike schema、角色、fixture identity、global marker、evidence evaluator 均不得直接晋升为生产实现。

## 5. Integration debt 更新

`v26/integration-debt.md` 增加 W4 探索结论：L1↔L2 的权威行锁与逆账本接缝仍未闭合；正式版必须先解决状态机/锁/证据形状，再讨论生产 schema。

## 6. 提交与保留状态

- W2/W3 已提交：`7e17c81`、`014b831`。
- W4 代码与证据保持**未提交**，因为权威 gate 为红；不得拆出「完成提交」绕过验收。
- 本 W9 裁决文档与 Oracle 裁决记录可作为拒绝结论提交；它们不把 W4 标记为完成。

## 7. Oracle root-cause addendum（2026-12-05）

最终 Oracle 复核见 `docs/reviews/v26-w4-root-cause-oracle-confirmation-2026-12-05.md`。本增补不改写上述历史，只修正权威措辞并留下返工线索：

1. `141521` 的正式分类是 **diagnostic / infrastructure confirmation**，不是 authoritative，也不是第二次 repair rerun；`140531` 仍是唯一有明确授权记录的 Oracle-mandated frozen-tree repair rerun。
2. W4 当前红色已定位为 **Lane B 在 `run_intent_vs_seal` 的 `evaluation.active_status_scan_matrix` 聚合处丢失 `evidence_origin` / `fixture_injected`**。`141521` 的 42 个 fail cells 是一个缺陷的 42 个证据单元表现，不是 42 个独立缺陷。
3. 停止依据是 stop rule，不是技术不可修复；当前证据下未观察到 SQL 锁协议或 seal-scan 语义违反。
4. `construct_independent_post_commit_projection` 的 pass 只证明 projection 形状存在并继承 schedule semantics，不构成独立投影证据；这是一条新 deviation。
5. 未来若获新授权，最小返工只在 Lane B 聚合处补传两个 provenance 字段；SQL 030–033、Lane C provenance 检查、admission、锁序、角色与硬断言均不得改动。
6. W4 停止、W5 blocked、W9 rejection path 继续有效。

---

## 2026-12-06 W5 startup supersession addendum

本节只追加，不改写上文作为 2026-12-05 W9 rejection path 的历史裁决。上文 P3 fail/partial、W4 red、W5 blocked、W5–W8 不启动与 W4 未提交等表述属于当时证据与控制面状态。

1. **当前机器事实 superseded**：后续 owner-authorized infra-repair cycle 产生了唯一 final authoritative run `w4-20261205T203321Z-59514x324000`，exit 0 / `RESULT PASS`，当前 W4 gate 为 **green spike-only**；summary SHA-256 `db0664aefd4224915489a5ba633f103940da19987566fd134204bc21dfef586f`，handoff SHA-256 `f961e60c791afeb0a8fabe8e2e9d0ed80e43163988cd6ede8ef890ff75b078a9`。
2. **本文件不是新的 P1–P5 综合裁决**：green spike-only 只改变 W4 spike gate 的当前机器事实，不把本文自动改写成新的 feasibility verdict。P3 后半仍缺 W5，W7 联合复核未完成，P4/P5 也未由本 addendum 关闭。
3. **W5 startup scope**：owner 2026-12-06 授权实现 W5 startup conditions，且 W5 Deep Plan 必须用 Deep Plan 工作流。`docs/reviews/v26-w5-launch-decision-2026-12-06.md` 只允许后续 Deep Plan；不授权 W5 implementation、Orchestrate 实施、SQL、gate 或 evidence generation。
4. **不授权边界**：W4 green 仍为 `spike_only_not_production`，不是生产批准、不证明生产语义、不关闭 9 个 emitted missing、不证明 direct overlap、不把 fixture-injected rows 变成 runtime lifecycle writes。
5. **handoff fidelity**：`v26/w5/input-manifest.json` pin 了 handoff provenance 与 fidelity disposition；`effect_version` 是 evidence-derived，`prefix_points` 是 evidence-derived projection，`fixture_id` 与 `corrupt_variants` 仍 missing/unadjudicated。后续 W5 Deep Plan 必须携带这些限制。
