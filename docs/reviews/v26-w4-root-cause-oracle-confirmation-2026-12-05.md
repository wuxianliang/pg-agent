# v26 W4 根因 Oracle 确认与返工线索

日期：2026-12-05 · 状态：**Oracle confirmed — W4 保持 red，W5 blocked，当前授权仍为停止** · 性质：只读调查的裁决增补，不授权修复
Investigate 会话：`DD4EF67C-4DD2-4521-86F8-AA34F9C6F24F`
Oracle group：`2649D5D3-E4C1-4608-BC7F-DD6601CE913E`（2/2 lanes completed）
Oracle 导出：`prompt-exports/oracle-review-2026-12-05-230121-new-chat-f72f40-8e3d.md`
调查报告：`docs/investigations/v26-w4-root-cause-2026-12-05.md`

## Oracle reconciliation

两个 Oracle lane 均完成：`claude-opus-5-5` 与 `gpt-6.2-sol`。以下按材料 claim 汇总；只合并完全一致的重复项。

| # | 材料 claim | 来源 lane | 核对证据 | disposition |
|---|---|---|---|---|
| 1 | 首要 active technical root cause 是 Lane B 在 `run_intent_vs_seal` 的 `evaluation.active_status_scan_matrix` 聚合处丢失 `evidence_origin` / `fixture_injected` | Oracle 1 + Oracle 2 | `concurrency.py:4849-4869` raw producer；`:5108` raw envelope；`:5032-5039` lossy aggregation；`checks.py:2724-2745` consumer | accepted |
| 2 | `141521` 的 42 个 fail cells 是同一缺陷的传播：20 schedule semantics + 20 derivative post-commit + 2 aggregate hard assertions | Oracle 1 + Oracle 2 | `checks.py:2840-2844`、`:3025-3104`、`:3136-3153`；最终 evidence `W4-02/000082..000101` | accepted |
| 3 | Lane C 对聚合矩阵 provenance 的 fail-closed 检查正确，不应放宽 | Oracle 1 + Oracle 2 | `checks.py:2724-2745`；缺键时 `.get()` 返回 None，`fixture_matrix_exact=false` | accepted |
| 4 | 先前 Oracle 裁决只明确要求 Lane B 标注 fixture 来源，没有逐字规定 Lane C 的 provenance 比较项；责任归属需由本次裁决补足 | Oracle 1 | 先前裁决 §3 与 `checks.py` 现行实现 | accepted |
| 5 | `construct_independent_post_commit_projection` 的 pass 只证明 projection 形状存在且 schedule semantics pass，不构成独立的 expected/unexpected rows、owner、status、identity、roster、seal flag 比较 | Oracle 1 | `_post_commit_observer_evaluation` 无独立 `write_set_comparison`/`comparison` 路径；唯一 fail 路径继承 semantics | accepted（新 deviation） |
| 6 | `140531` 的 timeout 与 `141521` 的 semantic red 相互独立；timeout 只解释旧轮的 3 个 unexpected missing | Oracle 1 + Oracle 2 | `140531` ROLLBACK 7/10；`141521` 10/10、infra error=0；两轮均有相同 40 个 intent per-iteration fail | accepted |
| 7 | timeout 应定性为「未解释的间歇性 infrastructure 失败，两次均在 iteration 7」，不能称 reproducible，也不能归因 SQL 语义 | Oracle 1 + Oracle 2 | 15 个 run 中仅 2 次；缺 timed-out iteration document | accepted |
| 8 | `141521` 不是 authoritative，也不是第二次 repair rerun；只能标为 diagnostic / infrastructure confirmation，不产生新修复额度 | Oracle 1 + Oracle 2 | 既有裁决只授权一次 repair rerun；`140531` 已成立 red verdict；`141521` 未改动源码但执行授权未明记 | accepted（取两 lane 的保守交集） |
| 9 | W9 作为下游文档，无权自行把 `141521` 追认为 authoritative 或修改 stop rule | Oracle 1 + Oracle 2 | W9 与 W4 README/conformance/deviation 的 provenance 冲突 | accepted |
| 10 | singleton handoff 被后跑覆盖是 process/design deviation；正式版应改为 run-scoped immutable handoff 或 append-only registry | Oracle 1 + Oracle 2 | `run_checks.py:310-336` 每次写同一路径 | accepted |
| 11 | literal successful holder×seal direct overlap 的 root-cause 地位已关闭；`W4-MISS-17/18` 保持 preauthorized missing | Oracle 1 + Oracle 2 | 先前 hybrid 裁决；TB5.4/TB5.8 | accepted |
| 12 | 最小返工只在 Lane B 聚合处补传两个 provenance 字段；Lane C、SQL 030–033、admission、锁序、角色与硬断言均不改 | Oracle 1 + Oracle 2 | 源码因果链与最终 evidence | accepted |
| 13 | 当前 W4 停止、W5 blocked、W9 rejection path 继续有效 | Oracle 1 + Oracle 2 | stop rule 与未满足的 W5 启动条件 | accepted |
| 14 | 未来 harness-only 修复也属于新修复，需要新的书面授权包 | Oracle 1 + Oracle 2 | 当前授权只允许调查与文档增补 | accepted |

## 最终根因确认

**当前 active technical root cause：Lane B 的证据聚合是有损的。** `run_intent_vs_seal` 在 raw `scan_matrix` 中正确写入 fixture provenance，但构造 `evaluation.active_status_scan_matrix` 时只复制三个语义字段，丢弃 `evidence_origin` 与 `fixture_injected`。Lane C 按现行机器边界 fail-closed，因此每个 intent 迭代只有 `active_status_matrix_exact=false`，其他 drain/scan/post-seal 子事实均为 true。

因此：

- `141521` 的 42 个 fail cells = **一个 Lane B 聚合缺陷的 42 个证据单元表现**；
- 不是 42 个独立缺陷；
- 不是 SQL 锁协议或 seal-scan 语义失败；
- `140531` 的 timeout 是另一条历史 infrastructure 因果，仅解释该轮 3 个 unexpected missing；
- 当前红色在技术上可定位、可修复，但停止原因是 **stop rule**，不是技术不可修复。

## 返工线索（仅在未来新授权后适用）

### 必须改

| 位置 | 最小改动 |
|---|---|
| `v26/w4/harness/concurrency.py` → `run_intent_vs_seal` → `evaluation.active_status_scan_matrix`（当前 :5032-5039） | 每个 status 额外传递 `evidence_origin` 与 `fixture_injected`，值取自同一个 raw `scan_results[status]` item；不得默认补造 |
| 正式版 evidence contract | 将 raw 与 aggregated 两个对象的 provenance 字段声明为兼容 schema，并做 producer/consumer round-trip 测试 |

### 不应改

- SQL 030–033；
- Active-only append/intent admission；
- authority → episode drain 锁序；
- locked-Unloading compensation/consume admission；
- backend-scoped root marker 与同事务第二根检测；
- append nested comparator；
- runtime role expectations；
- valid-concurrent-roots 硬断言；
- Lane C provenance fail-closed 检查；
- gate pass/fail 规则。

### 必须新增的测试

1. **Lane C 消费端钉住测试**：用 `141521/W4-02/000082.json` 的 `lane_b_result` 调 `_schedule_semantics("intent-vs-seal", …)`，断言 fail 且 `false_flags` 恰为 `active_status_matrix_exact`。
2. **同一 envelope 正例**：只在 evaluation 矩阵补两个 provenance 键，断言 pass，证明没有第二个阻塞项。
3. **生产者序列化测试**：四个 active status 的 raw 与 evaluation provenance 逐键相等，布尔值序列化后仍为布尔。
4. **窄端到端测试**：scratch PG 跑 intent COMMIT/ROLLBACK 各 1 次，核对 raw、evaluation、Lane C 判定。
5. **回归测试**：append-vs-seal 与角色 multiset 仍 exact。
6. **infrastructure 记账测试**：timeout 不计 valid iteration、不伪装成 semantic fail，并正确影响汇总完整性。

## 当前授权边界

| 对象 | 当前允许 | 当前禁止 |
|---|---|---|
| W4 | 追加式文档增补、保留证据 | 改 source/SQL/plan/fixture、再跑 `run_checks.py`、任何修复 |
| W5 | 无 | 启动 |
| W9 | 增补 provenance 与根因措辞 | 把停止归因于技术不可修复、静默追认 run 权威 |

## 源码指纹

- `v26/w4/harness/concurrency.py` SHA-256：`43cf22507a3f844bf1fe1a1c190b43e205dbc762f930e634be17078758756482`
- `v26/w4/harness/checks.py` SHA-256：`69ef11bcd2b39085a4c4848211ed952648683bcfcd732dd1a343ae204ac54074`
- `v26/w4/run_checks.py` SHA-256：`ca2136683ae97615c081387f761030850f43310417ab3f87992ded7ef3a3d8ca`
