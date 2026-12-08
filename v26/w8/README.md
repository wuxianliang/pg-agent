# v26 W8 · PostgreSQL Backend Crash-Matrix Feasibility Spike

日期：2026-12-08 · 状态：**FINAL GREEN spike-only / fresh independent implementation review PASS** · 边界：`spike_only_not_production`

本目录实现并验证 W8 crash-matrix spike：在 scratch PostgreSQL 中，对真实 PostgreSQL client backend 执行 SIGKILL，观察 transaction-boundary crash recovery、原子性、reconcile、DESC retirement prefix、unknown retention、idempotency conflict、compensation-intent continuation 与 host-process supplementary 行为。

它**不是** in-backend wasm crash 测试，不是生产 executor/catalog/trust chain，不批准 C1/C4/P0/P1，不创建 W8 release，也不构成生产就绪或 production enablement。

## 权威结果

| item | value |
|---|---|
| authoritative command | `PATH=/opt/homebrew/bin:$PATH uv run --frozen --no-sync python v26/w8/run_checks.py` |
| exit / result | `0` / `RESULT PASS` |
| result token | `pass_w8_crash_matrix_spike_only_not_production` |
| run id | `w8-20261208T052014Z-1478xfa7357` |
| cases | 32/32 PASS；无 missing/extra case |
| miss counters | `window_miss=0`、`kill_unverified=0`、`export_incomplete=0`、`field_incomplete=0` |
| protected inputs | before/after 相等，6,380 entries |
| matrix-summary file SHA-256 | `e9afb8e9b0889f299e37f7cd8d6d312c92570933091815c4e7076aeccbc29f25` |
| matrix-summary internal canonical SHA-256 | `e27f4d15d4e4b698caf3ce0ed31047fd6cb81ee94a07e44ba668de711cd6ea58` |
| handoff SHA-256 | `c58fba7844b0e6a9352d6da712ede645465baef6d4c54bf28f375c6ce4471af8` |
| fresh implementation review | `docs/reviews/v26-w8-implementation-review-2026-12-08.md` |
| review SHA-256 / verdict | `b0be67e700ce5d9025c43cc343058ecb0d1d9c38456962205fa663b0b050612a` / PASS |
| production / release | `production_authorized=false`、`w8_release_created=false` |

## 精确范围

W8 证明的是 scratch PostgreSQL 中真实 backend crash 后的 transaction-boundary 行为：

- effect/receipt/inverse 写入是原子的；midpoint kill 不留 partial rows；
- `pre_commit`、COMMIT in-flight、retirement pre-commit、close window、post-commit/pre-retire、observer-export 等窗口使用真实 SIGKILL；
- crash 后用 fresh PostgreSQL connection 做 read-only repeatable-read row export；
- reconcile authority-first lock order、post-lock reread、adopt/not_committed/unknown_blocked/idempotency_conflict 语义在 spike 模型内可观察；
- retirement consumption 严格按 `ORDER BY seq DESC`；n=3 时 x1=seq3、x2=seq2、x3=seq1；
- unknown 不自动 retry；只有 `not_committed_clean_retry` 后显式 attempt+1；
- same key/different immutable hash 是 typed `idempotency_conflict`，zero authoritative delta。

W8 **不证明**：

- in-backend wasm executor 或 guest 执行中 backend crash 的 wasm 层语义；
- 生产 compensation executor、真实外部 target row mutation、provider/network send；
- 多连接并发 crash matrix 或 whole-cluster unrestricted negative inference；
- production readiness、C1/C4/P0/P1 closure、A11b authorization、release creation。

## 实现结构

- `sql/w8.sql`：scratch-only `w8spike` 11-table schema。
- `fixtures/`：pins、executions、inverses、intents；fixture-constructed 与 runtime-produced facts 分区。
- `harness/`：scratch PostgreSQL/libpq、kill、executor、retire、fake executor、observer、reconcile、evidence writer。
- `matrix.py`：fixed 32-case registry、family/P5 accounting、semantic evaluator。
- `run_checks.py`：唯一权威 gate coordinator；严格无 CLI 参数；`W8_DRY_RUN=1` 只写 `.build/dry-evidence` 且禁止 handoff。

## Matrix inventory

| class | count | cases |
|---|---:|---|
| `backend_kill` | 13 | `W8W-00`、`W8W-00B`、`W8W-01`、`W8W-02`、`W8W-05`、`W8W-06-k0/k1/k2`、`W8W-07-k3`、`W8W-09a`、`W8W-10-m1/m2/m3` |
| `deterministic_no_backend_kill` | 6 | `W8W-02C`、`W8W-03`、`W8W-04`、`W8W-07-positive`、`W8W-08`、`W8W-09b` |
| `supplementary_host_kill` | 1 | `W8W-11` |
| `adversarial_probe` | 4 | `W8W-06-k0-out-of-order`、`W8W-06-k1-duplicate`、`W8W-06-k1-out-of-order`、`W8W-06-k2-duplicate` |
| `harness_control` | 8 | `W8-CLI01..04`、`W8-W01..04` |

Prefix families are exact: `W8W-06` is exactly k=0,1,2; `W8W-07` is exactly terminal k=3 plus the separate positive control. `W8W-04` is a positive control but is excluded from P5 row accounting. The 4+4 CLI/writer controls are control-only and never P5 evidence.

`W8W-11` is supplementary host-process evidence only: `not_backend_kill=true`、`p5_accounting=excluded`。它证明 controlled host child SIGKILL 后 read-only restart/rebuild 与 PG zero drift；不得替代任何 backend-kill 或 P5 证据。

## 证据与 handoff

最终 evidence root：

`v26/w8/evidence/w8-20261208T052014Z-1478xfa7357/`

关键 artifacts：

- `matrix-summary.json`；
- `writer-close.json`；
- append-only `observations.jsonl`；
- 32 个 `cases/<case-id>.json` case evidence files；
- 13 个 backend-kill crash pods：每个包含 `postmaster-log-excerpt.json/.log`、`pre-export.json`、`post-export.json`、`kill-evidence.json`、`case-pod.json`；
- `cases/W8W-02/` 具有同样完整 crash-pod shape，并另含 raw `final-export.json`；
- 24 个 fixture-backed cases 的 `cases/<case-id>/final-export.json` raw final exports；
- CLI/writer controls只有 control case evidence，不生成 PostgreSQL final export。

最终 handoff：

`v26/w8/handoff/w8-20261208T052014Z-1478xfa7357.json`

内容为 `w8-green-handoff-v1`、`status=gate_green_pending_independent_review`、`production_authorized=false`、`w8_release_created=false`、summary hash 与 protected-input before/after hash。handoff 是 gate 产物；本 README 不回写或改写它。

## W8W-02 bounded hit clones

`W8W-02` 是单一 matrix cell。为在最多五次真实 COMMIT-window 尝试中避免 identity collision，coordinator 显式注册 bounded hit-clone identities `W8W-02-hit1` … `W8W-02-hit5`。每个 clone 是 frozen W8W-02 fixture 的 deep-copy substring derivation；它们不是额外 matrix cases，也不是额外 P5 rows。权威 run 的 evidence-bearing hit 是 `W8W-02-hit1`，其 scope 在 evidence 中公开记录。

## Superseded rework history

早期 run `w8-20261208T043927Z-4553xb68411` 曾因 W8W-02 crash pod 缺失和 W1 multiset/`target_delta` 语义错误而 FAIL。该 run 与 handoff 保留为历史 artifacts，但**不是**有效 PASS 证据。当前 PASS 仅属于 rework 后的权威 run `w8-20261208T052014Z-1478xfa7357` 与 fresh independent review。

## 开放缺口

| id | status | meaning |
|---|---|---|
| `W8-MISS-01` | OPEN | in-backend wasm executor 不存在；W8 只证明 PostgreSQL transaction-boundary crash recovery |
| `W8-MISS-02` | OPEN | COMMIT in-flight committed/rolled-back branch 不可控；单次 run 不要求双分支命中 |
| `W8-MISS-03` | OPEN | inverse/settlement/intent/fake executor send 是 fixture-constructed spike semantics，非生产补偿执行器 |
| `W8-MISS-04` | OPEN | single backend/single postmaster scratch matrix，非多连接并发 crash matrix |
| `V26-INT-MISS-01` | CARRIED OPEN | global/table freshness 未覆盖 |
| `V26-INT-MISS-02` | CARRIED OPEN | deallocation/RSS 证据缺失 |
| `V26-INT-MISS-03` | CARRIED OPEN | diagnostic serialization accounting 未完成 |
| `V26-INT-MISS-04` | PARTIALLY ADVANCED, NOT CLOSED | per-case crash pods/postmaster excerpts 有有限推进；transactional multi-file complete-summary 与 harness-self-crash evidence 仍未完成 |
| `V26-INT-MISS-05` | CARRIED OPEN | wasmtime post-trap/KR 语义偏差仍开放 |
| `W6-MISS-02` … `W6-MISS-09` | CARRIED OPEN | 上游边界原样携带，W8 不关闭 |

## 非授权声明

W8 green 不授权生产实现/启用、C1/C4、P0 真实 PostgreSQL、P1 host imports/WASI、合同升版、W8 release、性能/RSS/跨平台声明、多连接 crash 完整性、in-backend wasm crash 语义或 production readiness。任何 source/fixture/schema/harness/evaluator/evidence-writer/matrix 变更都要求 fresh authoritative gate 与 fresh independent implementation review。
