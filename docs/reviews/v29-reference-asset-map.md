# V29 Reference Asset Map（G0 freeze candidate）

| 项 | 值 |
|---|---|
| 日期 | 2026-12-12 |
| 状态 | G0 冻结候选；待 owner 签认 |
| 当前仓库 HEAD | `4b8ec113814f5efd125e2012b472d0dd20f73c73` |
| 注意 | 工作区存在未提交/未跟踪文件；本表按当前工作区路径整理，最终 freeze 签认时必须重新核对提交号与 digest |

## 1. 资产映射

| 参考资产 | 状态 | V29 用途 | 必须重新验证 / port 决策 |
|---|---|---|---|
| `v24/kernel/**`、`v24/host/**` | present | Command/Query/Driver/Settlement 端口、IDLE/journal 纪律 | V29 schema/API、crash/unknown 矩阵全部重跑 |
| `v24/cordis/**` | present | lifecycle、pin、inverse、event modes、scanner、upgrade/dispose 语义与反例 | 不复用物理表；迁移到 V29 合同后重跑 |
| `v25/core/**` | present | core ledger contracts、E1 vectors | vendor/port；新 PG LedgerPort、create-before-claim、permit custody 必须重证；禁止 FakeLedger 生产路径 |
| `v25/process/**` | present | process profile、E2 vectors | v1 one-shot profile、byte/shape/cap、negative vectors 重跑 |
| `v25/owner/**` | present | owner orchestration、E3 vectors | OwnerLedgerPort、ToolResultRecord、owner recovery 重证 |
| `v26/w2/**`、`v26/w3/**` | present | trust chain、fresh instance、firewall、budget 负例 | 新 world `fiber-core@1.0.0` 与 `pgagent_wasm` schema 重证 |
| `v26/w6/**`、`v26/integration/**` | present | 多语言 ABI/corpus 方法 | 旧 `pgagent:fiber@0.1.0` vectors 只作语义参考，不能直接当 V29 gate |
| `v26/w7/**`、`v26/w8/**` | present | host-mediated chain、transaction-boundary crash 反例 | 真实 host import、in-backend executor、compensation identity 重证 |
| `v27/session/**`、`v27/runtime/**` | present | 六动词、cursor、attempt/fence、terminal barrier | 改成 V29 Cordis SessionBinding/Request/SuccessorReadiness 后重证 |
| `v27/providers/v25_executor.py`、`v26_executor.py` | present | offline conformance translator 参考 | 不得当生产 bridge；必须由 V25OwnerRuntime 替代 |

## 1a. 本次 G0 生成的合同 artifact sets

| artifact set | 状态 | 内容 | 边界 |
|---|---|---|---|
| `docs/designs/v29-g0/vectors/` | candidate / not owner-signed | 48 个 closed-set contract candidate IDs、8 个 manifest digest 覆盖文件、2 个 JSON Schema、vector manifest | 不是 executable harness input；没有 v29 runner；不得记为 gate pass |
| `docs/designs/v29-g0/sql/` | candidate / not owner-approved | 0001–0006 exact reference SQL、README、`security_definer_api.sql` | contract reference SQL，不是 executable G1 migration；未做 PostgreSQL parse/execution |
| `docs/designs/v29-g0/validate_g0_artifacts.py`、`validation-summary.json` | validation support | JSON/digest/coverage/file-existence/static SQL 机器检查 | 不是冻结合同 artifact；不证明 runtime、migration 或 owner approval |

## 2. 关键向量来源

| 向量资产 | 用途 | 处理 |
|---|---|---|
| `v25/core/vectors/e1_vectors.json` | core ledger/fence/retry/reconcile 语义参考 | port 后重跑；不直接关闭 V29 |
| `v25/process/vectors/e2_vectors.json` | process frame/cap/shape 语义参考 | 按 v1 one-shot 收窄后重跑 |
| `v25/owner/vectors/e3_vectors.json` | owner recovery/evidence 语义参考 | 按 V29 owner/ToolResultRecord 重跑 |
| `v25/seam-v24/fixtures/v24_neutral_vectors.json` | seam 兼容参考 | 只作翻译输入，不作 V29 golden |
| `v25/vectors/v1/**`、`v25/vectors/v2/**` | canonical/wire/provider/render 等历史向量 | 逐文件裁决 port/requalify/retire |
| `v26` ABI/corpus/integration vectors | 多语言与 wasm 方法参考 | 旧 world digest 不直接作为 V29 gate |

## 3. 决策规则

- 未列入本表的参考代码不得进入 V29 实现。
- 每个资产在 G1 前必须有 `port / requalify / retire` 决策。
- `port` 只表示可作为输入或 vendor 起点，不表示免除 V29 gate。
- 任何 fake ledger/provider/process 证据不能证明 PostgreSQL/production 路径。

## 4. 待 owner 裁决

| 项 | 原因 |
|---|---|
| vendor 精确 commit 与文件 digest | 当前工作区 dirty；需 owner 决定先提交参考基线还是只在 freeze 中记录 digest |
| V25 vendored 源清单 | §17.2 要求完整清单；本文件先冻结目录边界，逐文件清单在 G0 签认前补齐 |
| 旧向量逐文件保留/退役 | 数量较大，应按 port/requalify/retire 决策表执行 |
