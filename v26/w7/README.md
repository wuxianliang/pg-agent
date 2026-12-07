# v26 W7 · End-to-End Fiber Chain Feasibility Spike

日期：2026-12-08 · 状态：**FINAL GREEN spike-only / independent implementation review PASS** · 边界：`spike_only_not_production`

本目录实现并验证一条 host-mediated 的双语言 fiber 链：C17 body A → `invoke` → C++20 body B，包含 pin 绑定、scratch PostgreSQL effect/receipt 原子落账、self-contained replay、fresh instance、故障对照与 run-scoped evidence。

它**不是**生产 executor/catalog/trust chain，不批准 C1/C4/P0/P1，不开放 guest host imports/WASI，不创建 W7 release，也不构成生产就绪。

## 权威结果

| item | value |
|---|---|
| authoritative command | `PATH=/opt/homebrew/bin:$PATH uv run --frozen --no-sync python v26/w7/run_checks.py` |
| exit / result | `0` / `RESULT PASS` |
| result token | `pass_w7_e2e_spike_only_not_production` |
| run id | `w7-20261207T190913Z-92515x722662` |
| expanded cases | 44 |
| pass / fail / missing | 44 / 0 / 0 |
| primary batch | 16 |
| engine_new_count | 1 |
| protected inputs | 49 paths，before/after 相等 |
| invalid-budget preflight | pass；`invalid_budget_context` / `request_validation`；0 guest calls |
| summary SHA-256 | `094440ed5c4cad5f59cd69c98531569194b45ce84dec8fe0faa5a0a5c9204249` |
| handoff SHA-256 | `fe9602a020725d5ca6a1802247308d1e65efbcaff9ce05e702b22f73f9d740bb` |
| independent review | `docs/reviews/v26-w7-final-review-2026-12-08.md` |
| review SHA-256 | `1c3cb455a4cdf3e4468dcd8651f4f29fafa6cdc84cf6d98a519dc1dbf04179ba` |
| review verdict | PASS，仅适用于上述确切 source/run |

## `invoke` 裁决

主探索计划使用 `body1 -> invoke -> body2` 措辞，而 integration debt 明确排除探索性 W7 的 host-import 嵌套。W7 采用后者作为安全边界：

- `invoke` 是 W7 host 的组合操作；
- body A 的 raw `Ok` 输出成为 body B 的输入；
- guest import table 为空；
- 不注册 callback，不形成 guest → host → guest 嵌套；
- `max_nesting_depth` 与 host SQL budgets 必须为 0。

W7 证明的是 host-mediated 组合、pin/落账/replay 与 fresh-instance 语义，不证明真实 host import、capability 传播或 callback firewall。

## 实现结构

- `src/chain.rs`：单 Engine batch、host-mediated A→B、fresh Store/Instance、raw outcome 分类。
- `src/pin.rs`：独立 authority snapshot、ordered A/B chain-set digest、epoch/status/identity fail-closed。
- `src/ledger.rs`：exactly-one effect/receipt helper、自包含 envelope、receipt+envelope replay。
- `src/model.rs` / `src/main.rs`：closed canonical JSON 与 `w7_observe` CLI。
- `sql/w7.sql`：scratch-only `w7spike` schema；无 role/GRANT/RLS/生产权限/逆账本。
- `fixtures/`：immutable W6 artifact 引用、pin/input/contract/oracle fixtures。
- `vectors/matrix.json`：44 个 machine-consumable cases。
- `harness/`：scratch PostgreSQL、O_EXCL evidence、protected-input 与 command helpers。
- `run_checks.py`：唯一权威 gate。

## 证据与 handoff

最终 evidence：`v26/w7/evidence/w7-20261207T190913Z-92515x722662/`

- 44 个 case evidence；
- `summary.json`、`harness-log.json`；
- `protected-inputs.json`：49 条 before/after path/length/SHA-256；
- `w3-preflight.json`：W3 handoff/summary/source hashes 与 direct-dependency map；
- `invalid-budget-preflight.json`：pre-guest invalid-budget probe；
- 早期 red/FAIL-reviewed runs 与 handoffs 均保留，未被覆盖。

最终 handoff：`v26/w7/handoff/w7-20261207T190913Z-92515x722662.json`

- status：`gate_green_pending_independent_review`（gate 产物，不被 closeout 改写）；
- `production_authorized=false`；
- `w7_release_created=false`；
- summary hash 与开放缺口数组已只读复验。

## 验证纪律

1. Rust：`cargo fmt --check`、`cargo test --offline --locked`、`cargo build --offline --locked --bin w7_observe`。
2. Python：语法、matrix count/family/unique-id、oracle、writer 与 protected-input 检查。
3. 完整 `W7_DRY_RUN=1` 演练，不写真实 evidence/handoff。
4. 唯一权威 gate 生成 run-scoped evidence 与 green-only handoff。
5. 独立 Review 针对确切 source/run；source 变更必须 fresh gate + fresh review。

## 开放缺口

集成本地：

- `V26-INT-MISS-01` — WebAssembly global/table 内容 freshness 未覆盖；
- `V26-INT-MISS-02` — 独立 deallocation/RSS 证据缺失；
- `V26-INT-MISS-03` — 诊断信封序列化核算未完成；
- `V26-INT-MISS-04` — crash-time complete-summary/transactional multi-file hardening 未完成；
- `V26-INT-MISS-05` — wasmtime post-trap/KR 语义偏差仍开放。

上游未变：`W6-MISS-02` … `W6-MISS-09`。

正式版仍需 owner 裁决 C1、C4、P0 真实 PostgreSQL、P1 host imports、发布与证据门禁。W7 green 不关闭这些门禁。
