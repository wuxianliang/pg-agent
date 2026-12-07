# V25 E1 conformance evidence — pure Rust core

日期：2026-12-07

> **SUPERSEDED — pre-M1–M4-repair baseline.** 本文件中的 E1 green 是 2026-12-07 M1–M4 repair 前的历史运行记录，不得作为当前接受证据引用，也不得用于关闭 M1/M2/M3/M4。当前接受证据为 `docs/reviews/v25-m1-m4-repair-evidence-2026-12-08.md` 及其中列出的新生成 conformance artifacts。以下原文仅按历史保留，未改写。

权威计划：`docs/plans/v25-external-execution-core-implementation-plan-2026-12-07.md`。权威设计：`docs/designs/v25-external-execution-core-design-2026-12-06.md`。本文件记录 E1 最终实跑证据；不修改设计/计划，不证明 E2/E3，也不把 fake ledger 当作 PostgreSQL 证明。

## 总结判定

| 项 | 结果 |
|---|---|
| Rust test | `cargo +1.96.0 test --manifest-path v25/core/Cargo.toml --locked` exit 0，61/61 passed |
| rustfmt | `cargo +1.96.0 fmt --manifest-path v25/core/Cargo.toml -- --check` exit 0 |
| clippy | `cargo +1.96.0 clippy --manifest-path v25/core/Cargo.toml --workspace --all-targets --locked --offline -- -D warnings` exit 0 |
| E1 conformance gate | fixed cargo command exit 0 |
| receipt | `verdict="pass_green"`；`total=46, pass=46, fail=0, missing=0, not_applicable=0` |
| coverage | `verdict="complete"`；`covered=11, missing=0, not_applicable=1` |
| external retry | receipt 中 `retry_count` 总和 0 |
| external IO | receipt 中 `external_io_count` 总和 8；全部为 fake executor 计数，无真实网络/provider/process |
| forbidden dependency scan | clean |
| unsafe scan | clean |
| artifact permission/content check | pass；生成的 manifest/receipt/coverage 均为 `0600`，无 secret/raw prompt/provider marker |

E1 verdict：**pass_green / coverage complete（限于 E1 fake-core 范围）**。

## 实跑命令

### 1. Rust tests

```bash
cargo +1.96.0 test --manifest-path v25/core/Cargo.toml --locked
```

结果：exit 0。关键输出：

```text
test result: ok. 61 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out
```

binary 无独立单元测试是预期；其场景覆盖率由 conformance runner 的 46 个向量执行结果证明。

### 2. rustfmt

```bash
cargo +1.96.0 fmt --manifest-path v25/core/Cargo.toml -- --check
```

结果：exit 0。

### 3. E1 gate

```bash
cargo +1.96.0 run \
  --manifest-path v25/core/Cargo.toml \
  --locked \
  --bin v25_core_conformance -- \
  --milestone E1 \
  --manifest v25/core/conformance/e1_manifest.json \
  --vectors v25/core/vectors/e1_vectors.json \
  --receipt-out v25/core/conformance/e1_receipt.json \
  --coverage-out v25/core/conformance/e1_coverage.json
```

结果：exit 0。关键输出：

```text
E1 conformance verdict=pass_green coverage=complete
```

receipt `run_id`：`E1-20261206T184017Z-local`。


### 4. checker negative spot checks（不写仓库 artifacts）

在 `/tmp/v25-e1-negative/` 使用固定 runner 对三份临时 vector 输入做负例验证：

| case | exit | 关键错误 |
|---|---:|---|
| 删除 required `E1-STATE-001` | 2 | `E1 vector closed set mismatch missing=["E1-STATE-001"]` |
| tamper `E1-CLOCK-001.vector_digest` | 2 | `digest mismatch embedded=000... computed=43e6...` |
| malformed vector JSON | 2 | `vector file strict JSON invalid` |

这些负例均非零退出，未改写仓库内 green artifacts。

## Artifact digest / permission

| artifact | bytes | sha256 | mode |
|---|---:|---|---|
| `v25/core/vectors/e1_vectors.json` | 19695 | `5236555d0b524b5bc173c3e68765a8f4ccd406fda50dd40b0d31fef00469f4a3` | `0644` |
| `v25/core/conformance/e1_manifest.json` | 20271 | `c710737a14985cce448c15616056d5392861c093e0548549bea67eaae6214702` | `0600` |
| `v25/core/conformance/e1_receipt.json` | 8495 | `a14f9a77af44cafa35f08939d61ce397db18975d8334cfc6a445ae70f7efda65` | `0600` |
| `v25/core/conformance/e1_coverage.json` | 5288 | `35f12a9ec2075afc51fb87789a7d1cafc295ee001246f0f50b84611c40743fdd` | `0600` |

说明：receipt/coverage digest 会因后续重新 run 的 `run_id`、时间和 artifact digest 而变化；上表是当前保留文件的精确 digest，可用 `shasum -a 256` 直接核验。vector/manifest 在 vector/design 输入不变时稳定。vectors 文件是 canonical compact JSON，无 trailing LF。

## Coverage 结论

coverage rows：

- 11 个 `R-CORE-*` requirement 全部 `covered`，且每行至少引用一个 passing vector；
- `R-OWNER-ISOLATION` 为显式 `not_applicable`：它不是 vector 执行项，而是由静态依赖/实现扫描与 CT-5 引用分类证明；
- `missing=0`；verdict `complete`。

`R-OWNER-ISOLATION` notes 记录：无 wasmtime/database/network/provider/V24/V26 dependency；CT-5 中 v26 的 stale references 仍是历史 owner/doc debt，不是当前依赖。

## Vector 覆盖确认

`src/conformance.rs` 冻结 `REQUIRED_E1_VECTOR_IDS`，数量为 46。manifest validator 对 E1 做闭集比较：缺任何一个计划列出的 vector 或出现计划外 E1 vector 都会拒绝 manifest/infrastructure fail，而不是生成绿色结果。

实际 receipt：46 个 result 全部 `pass`，无 `fail/missing/not_applicable`。向量涵盖：

- state/outcome：happy path、responded_error、known_not_sent、非法迁移矩阵、send_uncertain、late evidence annotation；
- permit/boundary/ack loss：单次消费、boundary replay、重启无 permit material、claim/boundary before/after commit ack loss；
- fencing/reconcile：stale fence settle+dispatch、successor reconcile debt、禁止 re-dispatch、late response before/after settle、settle replay、original identity 稳定；
- IdleGuard/Clock/failover：非 IDLE/unknown/probe/enumeration/concurrent borrower、stale/missing RTT/rewind/lease/revalidate、admit_after、A→B→C、old owner alive、missing expiry/unreadable evidence；
- evidence/digest：append failure、partial append successor detection、unreadable evidence、0700/0600/O_EXCL/append-only truncation check、exact wire digest、canonical key order、strict JSON negatives、outcome digest sensitivity。

## 实现要点

- strict/canonical JSON 不使用 serde；重复键、float/exponent、`-0`、unsafe integer、孤立 surrogate、非法 UTF-8、BOM、control character 与 trailing bytes 均拒绝。
- `ExecutionRecord` canonical identity 不含 `ticket_digest`；ticket digest 由 ledger 派生。
- `DispatchPermit` 不 Clone、不序列化、crate 外不可构造；durable snapshot 不含 permit material。
- executor 唯一合法路径接受 committed boundary；无 boundary 或 mismatch 不增加 external IO 计数。
- settle replay 按 original identity/outcome digest 幂等返回原 receipt；outcome mismatch 拒绝。
- successor 可 reconcile/adopt debt，但不得 re-dispatch 原 physical attempt；current fence 不改写 original identity。
- evidence JSONL 每行必须是 closed-key canonical record；unknown key、非 canonical bytes、partial append、截断、权限错误、unreadable 都 fail-closed。
- conformance artifact validator 手工强制闭集、类型、范围、排序、唯一性、digest cross-reference；不是只做 `parse` 或依赖 schema 文档。

## 静态扫描

### Dependency scan

```bash
rg -n "serde|tokio|async|postgres|sqlx|diesel|rusqlite|mysql|reqwest|hyper|axum|provider|wasmtime|v24|v26" \
  v25/core/Cargo.toml v25/core/Cargo.lock
```

结果：无命中。

### Forbidden implementation scan

```bash
rg -n "std::net|TcpStream|UdpSocket|reqwest|hyper|sqlx|postgres|rusqlite|mysql|wasmtime|std::process::Command|tokio|async" \
  v25/core/src v25/core/Cargo.toml
```

结果：无命中。

### unsafe scan

```bash
rg -n '\bunsafe\b' v25/core/src
```

结果：无命中。

### Artifact sensitive marker scan

对生成的 manifest/receipt/coverage 扫描 `begin private key`、`bearer `、`sk-`、`xoxb-`、`deepseek_api_key`、`openai_api_key`、`pgpassword`、`authorization":`：无命中。runner 自身也在写 artifact 时执行 bounded marker scan，并在 Unix 强制生成 artifact `0600`。

## CT-5 final scan note

已从仓库根重跑计划指定命令：

```bash
rg -n "v25-(execution-host-core|process-backend-contract-v1|rust-control-pump)" -S .
```

结果：exit 0，60 lines / 24 files。相对 WI-0 新增的命中主要是本轮 `docs/reviews/v25-e1-*.md` 证据文档对扫描命令/分类的必要引用（self-hits）；原有分类不变：

- `cordis-multilang-interplugin-r2` 是允许的当前下游引用，已指向新设计；
- `v26/README.md`、`v26/designs/agent-foundation-postgres-pgwasm-2026-12-03.md`、`v26/integration-debt.md` 仍是 stale references/owner-doc debt；
- 其余命中保持 archived/superseded/reference/historical-artifact 语义；
- 本轮未改写这些历史或 v26 文件。

## 规模说明

计划要求超过 4k 行 Rust 时解释。当前约 7k 行 Rust，其中约 1.36k 行为 `#[cfg(test)]`；其余主要来自无 serde strict JSON/手工 conformance validator、46 个显式场景以及离线 evidence/fault harness。没有引入旧 v25 的 daemon、多 owner、多 host、async runtime、process backend 或 PostgreSQL adapter；该规模是 E1 离线可验证性的成本，而不是架构膨胀。`v25/core/README.md` 也记录了同一说明。

## 边界与未做事项

- 未实现 process spawn、process invoke profile、PostgreSQL adapter、真实 owner runtime、wasmtime、真实 provider/network/database。
- CT-2 runtime identity object 与 CT-3 executable replacement window 属 E2，未实施。
- 本文件不声称 E2/E3/E4 完成。
- 实施 agent 按协调者指令未自行 git commit/push；由协调者在独立复跑验证后按仓库里程碑纪律处理。

## Scoped worktree state

本轮新增/修改范围只包括：

- `v25/core/**`
- `docs/reviews/v25-e1-closed-tasks-2026-12-07.md`
- `docs/reviews/v25-e1-orchestration-checklist-2026-12-07.md`
- `docs/reviews/v25-e1-conformance-evidence-2026-12-07.md`

未触碰 `v25/process`、`v25/owner`、旧 `v25/tests`/`vectors`/`gate`/`harness`、`v24`、`v26`、contracts、`.loopx` 或无关 dirty files。
