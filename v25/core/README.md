# v25-core

状态：E1 纯 Rust core 已实现并通过本目录内的离线 conformance gate。M1–M4 repair 后当前证据 run 为 committed run `E1-20261207T131146Z-local`：receipt `verdict="pass_green"`，46/46 vectors `pass`；coverage `verdict="complete"`，11 行 `covered`、1 行显式 `not_applicable`（`R-OWNER-ISOLATION` 静态隔离行）、0 行 `missing`。当前 core 语义包含 evidence schema v2、`BoundaryReceipt.authorization_expiry_ms`、fact-sensitive outcome digest，以及 fake evidence store 内部 staged write/fsync crash injection。

权威设计：`docs/designs/v25-external-execution-core-design-2026-12-06.md`。权威实施计划：`docs/plans/v25-external-execution-core-implementation-plan-2026-12-07.md`。当前接受证据：`docs/reviews/v25-m1-m4-repair-evidence-2026-12-08.md`。旧证据 `docs/reviews/v25-e1-conformance-evidence-2026-12-07.md` 已标记 superseded，仅保留为 pre-M1–M4-repair 历史基线。

B3 validator-scenario addendum 不改变 `v25/core/**` source、vector 或 conformance semantics，因此 E1 是 conditional no-op：final provenance 沿用 committed run `E1-20261207T131146Z-local` 及其实际 artifact digests；这不是 E1 技术语义变化，也不构成 PostgreSQL durability claim。

## 范围与硬边界

E1 只实现语言无关外部执行核心的 Rust reference crate：

- `ExecutionRecord` 可持久重读；`DispatchPermit` 单次、不可克隆、不可序列化、不能跨重启恢复；
- 闭集外部结局：`known_not_sent`、`responded_ok`、`responded_error`、`send_uncertain`；`SETTLED` 本身不代表外部成功；
- dispatch 必须先 committed intent/claim，再在独立 boundary commit 中提交 boundary；ack lost 只能重读 ledger；
- 逻辑端口：`LedgerPort`、`Clock`、`IdleGuardPort`、`EvidenceStore`、`Executor`；
- E1 fake 实现：内存 fake ledger、可控 fake clock、本地 append-only evidence store、fake IdleGuard、preconfigured fake executor；
- strict/canonical JSON、domain-separated digest、显式状态迁移表、conformance manifest/receipt/coverage 校验与 runner。

E1 明确不包含：

- PostgreSQL adapter 或真实数据库连接；
- 真实 provider、HTTP/client、网络 socket；
- process spawn、`std::process::Command`、shell 解析；
- async runtime、daemon、多 host、公平调度；
- wasmtime；
- V24/V26 path dependency 或物理表依赖。

内存 fake ledger 只是确定性状态机与故障注入 harness，**不是** PostgreSQL 语义或生产耐久性证明。

## 工具链与依赖纪律

- Rust toolchain：`1.96.0`。
- crate edition/MSRV：edition `2024`，`rust-version = "1.96.0"`。
- 唯一直接依赖：`sha2 = "=0.10.9"`。
- `Cargo.lock` 已固定；所有 cargo 命令使用 `--locked`。
- 未引入 serde/async runtime/database driver/network/client/provider crate/wasmtime/V24/V26 path dependency。
- 静态扫描未发现 `std::net`、`TcpStream`、`UdpSocket`、`std::process::Command`、wasmtime、数据库 driver 或 provider/client crate；源码中无 `unsafe`。

## 模块地图

- `src/strict_json.rs`：无 serde 的 strict JSON parser/canonical encoder；拒绝 float/exponent/`-0`/unsafe integer/duplicate key/BOM/非法 UTF-8/孤立 surrogate/control character/trailing bytes；对象键按 UTF-8 字节排序，canonical bytes 不追加 LF。
- `src/digest.rs`：plain SHA-256 hex 与 `v25.input.v1\0`、`v25.ticket.v1\0`、`v25.outcome.v1\0`、`v25.vector.v1\0` domain-separated digest。
- `src/types.rs`：`ExecutionRecord`、`ArtifactRef`、闭集 `RetryPolicy::v1()`、单次 `DispatchPermit`、outcome/receipt/failover/evidence 类型。`ExecutionRecord` canonical identity 不含 `ticket_digest`；`OutcomeRecord::with_facts` 把 response digest、manual debt、residual debt 绑定进 settlement digest；`BoundaryReceipt` 携带 durable `authorization_expiry_ms`；`EvidenceRecord` 使用 schema v2，`manual_debt` required，`timed_out`/`stderr_truncated` 等 process metadata 为 nullable projection。
- `src/state.rs`：显式闭式迁移表；未列迁移 invalid；settle/replay outcome mismatch 拒绝；settled 后 late evidence 不覆盖 outcome。
- `src/ports.rs`：五个逻辑端口及 closed result/error 类型。`Executor::execute` 的唯一合法调用形状要求 committed boundary。
- `src/fake/ledger.rs`：内存 fake ledger；claim/boundary/settle 的 before-commit 与 after-commit-before-ack 注入、fence CAS、replay、successor reconcile receipt/annotation 语义、A→B→C ordered failover、authorization expiry debt。boundary commit 与 revalidate 均从 durable boundary 携带相同 expiry；durable snapshot 不含 permit material。
- `src/fake/clock.rs`：可控 conservative clock；stale sample、missing RTT、clock rewind、lease 不足 fail-closed；revalidate 新样本重置 elapsed 起点且 RTT 只扣一次。
- `src/fake/idle_guard.rs`：受控连接枚举/probe/非 IDLE/unknown/concurrent borrower fail-closed。
- `src/fake/evidence.rs`：本地 append-only JSONL；初始 `O_EXCL`、目录 0700、文件 0600；每行必须是 closed-key canonical schema-v2 evidence record；partial append、截断、未知键、非 canonical bytes、权限错误或 unreadable 均 fail-closed。`after_write_before_fsync` 与 `after_fsync_before_ack` injection 在真实 write/sync/ack 序列内部消费并保留 per-append stage trace。
- `src/fake/executor.rs`：preconfigured fake executor；不 spawn、不联网；缺 boundary 或 boundary/record mismatch 不增加 invocation；valid boundary 一次调用，`retry_count=0`。
- `src/conformance.rs`：strict artifact parser与手工闭集/类型/范围/排序/唯一性/digest cross-reference 校验；不依赖通用 JSON Schema crate。
- `src/bin/v25_core_conformance.rs`：E1 runner，执行 46 个 core_fake 场景并生成 manifest/receipt/coverage。

## Schema、vectors 与 artifacts

机器可读 schema（JSON Schema draft 2020-12 的有限子集；checker 仍手工强制执行）：

- `schema/conformance-manifest-v1.schema.json`
- `schema/conformance-receipt-v1.schema.json`
- `schema/conformance-coverage-v1.schema.json`

输入 vectors：

- `vectors/e1_vectors.json`：46 个 required E1 vector，按 `vector_id` UTF-8 字节序排序；每个 entry 含 `vector_digest`。M1–M4 repair 对五个既有 vector 的标题做最小受控更新，以显式标注 durable authorization expiry、schema-v2 evidence 与 missing-expiry debt 语义；vector id、fault declarations、expected outputs 与 required count 未变。该文件是 canonical compact JSON，无 trailing LF，因此 `wc -l` 可显示 0 行，这不是缺失内容。

生成 artifacts：

- `conformance/e1_manifest.json`
- `conformance/e1_receipt.json`
- `conformance/e1_coverage.json`

runner 写出的三个 conformance artifacts 在 Unix 上强制 `0600`，并扫描常见 secret/provider marker。它们不包含 secret、raw prompt、provider content 或 raw stderr。

## 测试与 gate

单元/集成测试：

```bash
cargo +1.96.0 test --manifest-path v25/core/Cargo.toml --locked
```

最终实跑结果：exit 0，76/76 passed。

格式检查：

```bash
cargo +1.96.0 fmt --manifest-path v25/core/Cargo.toml -- --check
```

最终实跑结果：exit 0。

Clippy（warnings denied）：

```bash
cargo +1.96.0 clippy --manifest-path v25/core/Cargo.toml --workspace --all-targets --locked --offline -- -D warnings
```

最终实跑结果：exit 0。

E1 conformance 固定命令（从仓库根执行）：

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

最终 committed run `E1-20261207T131146Z-local`：exit 0；stdout 为 `E1 conformance verdict=pass_green coverage=complete`。

命令语义：

- `--milestone E1` 必须显式提供；
- 四个 artifact path 必须显式提供；
- runner 只有 receipt `verdict="pass_green"` 且 coverage `verdict="complete"` 时 exit 0；
- malformed input、缺字段、digest mismatch、missing/unexpected required vector、vector failure、infrastructure error、coverage incomplete 或 artifact 权限/内容检查失败均 exit 非零；
- 不使用 pytest。

## Fault-injection 说明

E1 每个 fault/recovery vector 至多声明一个 fault。runner 先按 vector id 对 `(at,action)` 做闭集预检；unknown、缺失、重复或与该 vector 不匹配会使该 vector fail。随后由对应场景在 fake ledger/clock/evidence/IdleGuard/executor 的显式注入点触发该单个 fault。因为 E1 没有多 fault 序列，`repeat` 与多注入顺序控制在 E1 不适用；E2 的 process fixture 注入点不在本 crate 中实现。

## 规模说明

计划预估 E1 为 1.8–2.8k 行 Rust，并要求超过 4k 行时解释。当前约 7k 行 Rust，其中约 1.36k 行为 `#[cfg(test)]` 单元测试；剩余行主要来自三部分：

1. 无 serde strict/canonical JSON parser 及手工 conformance artifact validator；
2. 46 个 vector 的显式独立场景，而非只静态检查向量存在；
3. 无数据库/网络/provider crate 可用时的本地 evidence 与故障注入实现。

该规模仍远小于旧 v25 工程，且没有引入 daemon、多 owner、多 host、async runtime、process backend 或 PostgreSQL adapter；膨胀集中在 E1 要求的离线可验证性，而不是架构失控。

## 当前限制

- E1 pass 不等于 E2 process invoke、E3 owner runtime 或 PostgreSQL 生产适配完成。
- fake ledger 的内存行为不能声称 PostgreSQL 证明。
- `R-OWNER-ISOLATION` 在 coverage 中是显式 `not_applicable` 行：它由静态依赖/实现扫描与 CT-5 分类证明，不由 vector 执行证明。
- CT-2 runtime identity object 与 CT-3 executable replacement window 属于 E2，本 milestone 未实施。
