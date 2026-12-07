# v26 W7 Deviation Ledger

日期：2026-12-08 · 最终权威 run：`w7-20261207T190913Z-92515x722662` · 结果：**PASS 44/44 + independent review PASS** · 边界：`spike_only_not_production`

## 1. 流程偏差

| id | item | status | note |
|---|---|---|---|
| DEV-W7-01 | Deep Plan `design` route quota exhaustion | CLOSED_BY_DEGRADED_PATH | `design` 路由 Token Plan 配额耗尽；改用 `engineer`/Devin。 |
| DEV-W7-02 | Context Builder / Oracle infrastructure unavailable | OPEN_LIMITATION | 计划由直接源码综合完成，并在计划与评审中披露；未冒充 Oracle verdict。 |
| DEV-W7-03 | RepoPrompt lane provider 无产出/孤儿写入 | CLOSED_BY_REPLACEMENT | 旧 Devin ACP 进程终止；改用 harness subagents，保持路径独占。 |
| DEV-W7-04 | owner 评审门免除 | OWNER_DECISION | owner 明确要求 Deep Plan 后自动 Orchestrate；保留独立技术 Review。 |
| DEV-W7-05 | 多次 red/FAIL-reviewed authoritative runs | PRESERVED | `w7-20261207T184459Z-63364x27fa79` 与 `w7-20261207T190326Z-86580xf44c17` 及 handoffs 保留，未覆盖。 |
| DEV-W7-06 | 磁盘空间不足导致 dry-run 基础设施失败 | CLOSED_BY_CLEANUP | 仅清理 disposable `.build` 与 `/tmp/w7-*` Cargo targets；真实 evidence 未触碰。 |

## 2. 实现评审缺陷与修复

| id | finding | status | correction |
|---|---|---|---|
| DEV-W7-07 | B1 output oracle 未比对且 P06/P08 映射错误 | CLOSED_BY_FRESH_GREEN | 从 W6 body semantics 重新生成 oracle；gate 精确比较 intermediate/final bytes。 |
| DEV-W7-08 | B2 W3 preflight 缺失 | CLOSED_BY_FRESH_GREEN | 记录 W3 handoff/summary/15 source hashes；direct-dependency map；W3 PASS 仅作历史观察。 |
| DEV-W7-09 | B2 invalid-budget-before-guest 未复证 | CLOSED_BY_FRESH_GREEN | 新增内部 `W7-INVALID-BUDGET-PREFLIGHT`；`invalid_budget_context` / `request_validation`；0 guest/Store/Instance。 |
| DEV-W7-10 | B3 unknown-after-commit 未注入 | CLOSED_BY_FRESH_GREEN | 显式 post-commit response loss + 原 execution_id reconcile；`auto_retry_count=0`；1/1 effect/receipt。 |
| DEV-W7-11 | B4 44/44 仅计数、部分探针未执行 | CLOSED_BY_FRESH_GREEN | exact case-ID/assertion reconciliation；W02/L07/F04/CLI02/CLI04/F03 全探针并持久化。 |
| DEV-W7-12 | B4 CLI 24 条断言未 evaluator | CLOSED_BY_FRESH_GREEN | CLI 在 scratch DB 可用时运行，记录 before/after rows，调用统一 evaluator。 |
| DEV-W7-13 | B5 protected before/after 未落盘 | CLOSED_BY_FRESH_GREEN | `protected-inputs.json` 持久化 49 paths 的 before/after path/length/SHA-256/equality。 |
| DEV-W7-14 | SQL rollback 观察未持久化 | CLOSED_BY_FRESH_GREEN | L02/L03 `control_observation.sql_fault` 记录注入与 post-rollback 0/0。 |
| DEV-W7-15 | output-commitment contract 未纳入 protected set | CLOSED_BY_FRESH_GREEN | 加入 protected paths，W04 contract hash 检查不再 vacuous。 |

## 3. 架构与语义偏差

| id | item | status | note |
|---|---|---|---|
| DEV-W7-16 | `invoke` 与主计划字面 host-import 措辞冲突 | OWNER_AUTHORIZED_SCOPE_DECISION | W7 采用 host-mediated composition；不开放 guest host imports/WASI/callback/nesting。 |
| DEV-W7-17 | inverse-ledger/inverse-replay | OUT_OF_SCOPE | W4/W5 inverse 证据仅背景；W7 schema/ledger 明确无 inverse authority。 |
| DEV-W7-18 | scratch schema 晋升生产 | FORBIDDEN | `w7spike` 仅 disposable scratch；无生产 role/GRANT/RLS/catalog/executor 权限。 |
| DEV-W7-19 | replay 读取当前可变状态 | FORBIDDEN | replay 只消费 committed receipt+envelope；L07 在 registry/artifacts/cwasm read-denied sandbox 下通过。 |
| DEV-W7-20 | handoff 字段 `w7_created=false` | CORRECTED | W7 使用 `w7_release_created=false`，精确表示未创建生产 W7 release。 |

## 4. 最终验证记录

- Rust：`cargo fmt --check`、`cargo test --offline --locked`（12 lib + 1 bin tests）、`cargo build --offline --locked --bin w7_observe` 全部 exit 0。
- Python：语法、44-case count/family/unique-id、oracle、writer、protected-input 检查通过。
- 完整 dry-run 通过后才运行权威 gate。
- 最终 gate：exit 0，`RESULT PASS`，44/44，`engine_new_count=1`，49 protected paths 相等。
- 最终独立 Review：PASS，B1–B5 全部关闭；仅适用于确切 source/run。
- handoff 只读复验：run id、summary hash、open gaps、authorization boundary 全部一致。

## 5. 开放缺口

| id | status |
|---|---|
| `V26-INT-MISS-01` | OPEN — WebAssembly global/table freshness |
| `V26-INT-MISS-02` | OPEN — deallocation/RSS |
| `V26-INT-MISS-03` | OPEN — diagnostic serialization accounting |
| `V26-INT-MISS-04` | OPEN — crash-time evidence hardening |
| `V26-INT-MISS-05` | OPEN — post-trap/KR 语义偏差 |
| `W6-MISS-02` .. `W6-MISS-09` | OPEN — 上游边界原样携带 |

## 6. 非授权

W7 green 不授权生产实现/启用、C1/C4、P0 真实 PostgreSQL、P1 host imports/WASI、合同升版、W7 release、性能/RSS/跨平台/独立编译器生态或 crash-complete 声明。正式版必须从 integration debt 与上述开放门禁继续。
