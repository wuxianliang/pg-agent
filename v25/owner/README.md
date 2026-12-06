# v25-owner

状态：E3 Rust reference owner 已实现并通过本目录内的离线 conformance gate。当前证据 run 为 `E3-20261206T225507Z-local`：receipt `verdict="pass_green"`，27/27 vectors `pass`；coverage `verdict="complete"`，16/16 rows covered、0 missing；fault-injection report `verdict="complete"`，24/24 required injection points covered。本状态只覆盖 reference owner/core port contract，不是 PostgreSQL-backed owner 或生产批准。

权威设计：`docs/designs/v25-external-execution-core-design-2026-12-06.md`。权威实施计划：`docs/plans/v25-external-execution-core-implementation-plan-2026-12-07.md` §8。最终 review/evidence：`docs/reviews/v25-e3-reference-owner-review-2026-12-07.md`。

## 范围与硬边界

E3 实现 single-active-incarnation、单线程、同步 Rust reference owner，并按设计顺序编排 E1 core ports 与 E2 process executor：

`recover/admission → claim → boundary → IdleGuard → Clock/revalidate → external action → evidence → settle/reconcile`

实现内容：

- `ReferenceOwner` generic over `LedgerPort`/`Clock`/`IdleGuardPort`/`EvidenceStore`/`Executor`；
- OwnerIncarnation single-active admission、pure failover admission arithmetic、authorization expiry + cleanup margin、A→B→C ordered takeover；
- claim/boundary/settle COMMIT ack-loss 后的 ledger reread 与幂等 re-presentment；ledger-level re-presentment 不是 external retry；
- restart/crash recovery 只重读 durable ledger/evidence；不恢复、不序列化、不重建 permit；successor 只能 `reconcile_original` 并随即幂等 settle original attempt，不能 re-dispatch original attempt；
- evidence append 先于 ledger receipt/settle；append failure、partial append、unreadable evidence、ledger visibility failure 均 fail-closed；
- `send_uncertain` settle 为 `UNKNOWN_DEBT` 语义，`retry_count=0`，owner 在 same-owner、restart 与 successor recovery 路径均阻止 second external IO；
- E2 `ProcessInvokeExecutor` owner-level replay：canonical descriptor digest/ArtifactRef、exact invoke wire digest、offline tempdir Python fixture；无网络/provider/database。

E3 明确不包含：

- PostgreSQL adapter、真实数据库、真实 provider、网络 client、daemon/session、async runtime、scheduler、多 host、多 active owner、公平调度；
- wasmtime、V24/V26 code/path/physical dependency；
- 通用生产 sandbox、seccomp/namespace/cgroup/资源隔离；
- production durability claim。evidence fixture 是真实本地 append-only JSONL 文件；crash/recovery/ack-loss/successor scenarios 还会在 scenario tempdir 写入 bounded canonical JSON ledger fixture（0600），并在 simulated restart durable reread 后逐项核对 active incarnation/history、record identity、boundary receipt、core state、ledger time、debt、authorization-expiry metadata 与 `permit_material=false`。ledger port semantics 仍由 E1 in-memory `FakeLedger` durable snapshot 提供；该文件 fixture 是 explicit verification artifact，不是 file-backed ledger 或 PostgreSQL durability proof。

## 工具链与依赖纪律

- Rust toolchain：`1.96.0`；edition `2024`，`rust-version = "1.96.0"`。
- 直接 path dependencies 只有：`v25-core = { path = "../core" }`、`v25-process = { path = "../process" }`。
- `Cargo.lock` 固定；所有 cargo 命令使用 `--locked`。
- 无 serde/async runtime/network/database driver/provider/wasmtime/V24/V26 dependency。
- `E3-ISO-001` 在 runner 内实际扫描 `Cargo.toml`、`Cargo.lock`，并递归扫描 owner `src/**/*.rs` 与 `tests/**/*.rs` 的 forbidden package/physical-reference tokens。

## 模块地图

- `src/owner.rs`：reference owner state machine、admission、dispatch order、ack-loss reread、evidence-before-settle、idempotent settle。`OwnerLedgerPort` 是 crate-local narrow extension，用来暴露 E1 fake 的 receipt/state/incarnation reread surface；它不是 SQL adapter。
- `src/recovery.rs`：restart/ack-loss/successor reconciliation；executor-free recovery，evidence 与 exact ticket/boundary/wire digest correlation，不恢复 permit。
- `src/failover.rs`：pure OwnerIncarnation admission arithmetic 与 fail-closed successor policy。
- `src/harness.rs`：owner-phase crash injection points；unit tests 与 conformance runner 共用。
- `src/faults.rs`：§5.5 E3 closed injection-point/action validation 与 one-shot actual-consumption controller。
- `src/bin/v25_owner_conformance.rs`：27 个 owner_crash vectors 的显式 runner、process/fake fixtures、fault consumption record、manifest/receipt/coverage/fault report generation。
- `tests/state_machine.rs`：25 个 narrow state-machine integration tests。

## 规模说明

计划估算 E3 为约 1.2–2.0k LOC Rust + vectors。当前 owner production modules（`src/lib.rs`、`owner.rs`、`recovery.rs`、`failover.rs`、`harness.rs`、`faults.rs`）合计 1571 行，处于该范围；另有 2469 行显式 conformance runner 与 1342 行 narrow integration tests，总计 5382 行。超出估算的部分是 fault/vector harness、artifact validation 与 E1/E2 replay 验证证据，不是 scheduler、daemon、adapter 或额外生产功能。

## Vectors 与 artifacts

输入 vectors：

- `vectors/e3_vectors.json`：27 个 required vectors（`E3-FAIL-001..006`、`E3-ISO-001..003`、`E3-ORC-001..006`、`E3-REC-001..012`），按 `vector_id` UTF-8 byte order 排序；canonical compact JSON，无 trailing LF；每个 entry 含 embedded `vector_digest`。

生成 artifacts：

- `conformance/e3_manifest.json`
- `conformance/e3_receipt.json`
- `conformance/e3_coverage.json`
- `conformance/e3_fault_injection_report.json`

runner 写出的 artifacts 在 Unix 上强制 `0600`，并扫描常见 secret/provider marker。它们不包含 secret、raw prompt、provider content 或未截断 stderr。

当前 artifact digest/mode：

| artifact | bytes | sha256 | mode |
|---|---:|---|---|
| `vectors/e3_vectors.json` | 13924 | `b0bdeddc323495b24bd7f1aa8c84cdf9e38ba450b35a4d24f08cd58446c33d97` | `0600` |
| `conformance/e3_manifest.json` | 14593 | `4a580d813c6b4efcfc83076809656e684420891c9884b85025550400a252f794` | `0600` |
| `conformance/e3_receipt.json` | 5532 | `6f974d43cef5e92b0ba085907ea25a78eac9bf7caaa2d71f88f22c1bb3f0b899` | `0600` |
| `conformance/e3_coverage.json` | 6712 | `01f0576aaf82b4146e9c52d7bb174cf1c4765370d2ed99e2fbb7b4f5325cf41b` | `0600` |
| `conformance/e3_fault_injection_report.json` | 5983 | `9e7087e0246a3e4b2312131b7aa6a0e78ec41c08ac003515d452b9b76a051d7f` | `0600` |

## 测试与 gate

单元/集成测试：

```bash
cargo +1.96.0 test --manifest-path v25/owner/Cargo.toml --locked
```

最终实跑结果：exit 0；3/3 failover unit tests + 25/25 state-machine integration tests passed（doc tests 0）。

格式检查：

```bash
cargo +1.96.0 fmt --manifest-path v25/owner/Cargo.toml -- --check
```

最终实跑结果：exit 0。

Clippy（warnings denied）：

```bash
cargo +1.96.0 clippy --manifest-path v25/owner/Cargo.toml --locked --offline -- -D warnings
```

最终实跑结果：exit 0。

E3 conformance 固定命令（从仓库根执行）：

```bash
cargo +1.96.0 run \
  --manifest-path v25/owner/Cargo.toml \
  --locked \
  --bin v25_owner_conformance -- \
  --milestone E3 \
  --manifest v25/owner/conformance/e3_manifest.json \
  --vectors v25/owner/vectors/e3_vectors.json \
  --receipt-out v25/owner/conformance/e3_receipt.json \
  --coverage-out v25/owner/conformance/e3_coverage.json \
  --fault-report-out v25/owner/conformance/e3_fault_injection_report.json
```

最终实跑结果：exit 0；stdout 为 `E3 conformance verdict=pass_green coverage=complete`。

命令语义：

- `--milestone E3` 必须显式提供；
- manifest/vectors/receipt/coverage/fault-report path 均显式提供；
- runner 只有 receipt `pass_green`、coverage `complete`、fault report `complete` 时 exit 0；
- malformed input、digest mismatch、expected mismatch、infrastructure error、unused required injection point、wrong-order/unconsumed/mismatched fault、coverage incomplete 或 artifact 权限/内容检查失败均 exit 非零。

## E1/E2 replay mapping

Owner-level replay 不替代 E1/E2 milestone evidence，只验证关键语义在 owner 编排层保持：

- E1 permit/boundary/ack-loss：`E3-REC-001/002/004/005`、`E3-ORC-002`；
- E1 clock/IdleGuard：`E3-ORC-003`；
- E1 evidence/visibility：`E3-REC-006/007`、`E3-FAIL-006`；
- E1 failover/reconcile：`E3-FAIL-001..006`、`E3-REC-008..012`；
- E2 exact wire/process success 与 real spawned-child env/cwd probe：`E3-ORC-001`、`E3-ISO-002`；
- E2 responded classification/no-retry：`E3-ORC-005/006`、`E3-ISO-003`。

当前 coverage rows 为 16/16 covered，包括四个 required `R-OWNER-*` rows 与显式 E1/E2 replay rows（`R-CORE-*`、`R-PROC-*` 子集）。

## Fault-injection harness notes

- `src/faults.rs` 只接受计划 §5.5 的 24 个 E3 injection points 与 21 个 closed actions；unknown point/action、重复同一 injection-point declaration、wrong-order consumption、action mismatch、unconsumed declaration 都会 fail。
- Consumption 不是仅仅复制 declaration：每个 scenario 只在观察到对应 runtime effect（例如 commit unknown、crash point error、activation rejection、evidence error、second-spawn block）后调用 `consume`；report 聚合的是这些 observed consumptions。
- 24/24 required injection points covered。closed actions 中 `return_stale_owner`、`clock_missing_rtt`、`clock_rewind`、`borrower_unknown`、`skip_revalidate` 当前未被任何 vector 使用，fault report 的 `missing_closed_actions` 明确列出；计划要求覆盖 required injection points，并未要求每个 closed action 都必须出现在 E3 vectors 中。
- `evidence.append.after_write_before_fsync` 与 `after_fsync_before_ack` 是 owner-level reference approximation：E1 `FakeEvidenceStore` 不暴露 write/fsync 内部切口，因此 harness 在 append 操作返回前后边界模拟 owner crash；它证明 owner 不在这些阶段继续 receipt/settle 或重复 IO，但不声称 kernel/fsync interleaving fidelity。
- `idle_guard.borrow_during_guard` 在单线程 reference harness 中以 controlled borrower 使 guard entry fail-closed 并记录 debt；它不是多线程 concurrent borrower race proof。

## 当前限制

- 本 crate 是 reference owner，不是 production owner、PostgreSQL-backed owner 或 sandbox。
- Evidence fixture 是 file-backed JSONL；ledger recovery correctness additionally uses per-scenario canonical JSON file fixtures verified against simulated restart durable rereads。底层 ledger port semantics 仍来自 E1 in-memory durable snapshot，因此证明的是 core port contract + fixture cross-check，不证明 file-backed ledger/PostgreSQL durability。
- successor/reconcile 仍依赖 fake ledger semantics；未来 adapter 必须提供同等 CAS、visibility、expiry upper bound 与 durable state reread。
- process replay 只使用 offline tempdir fixture；没有真实 provider/network/database。
- 本 milestone 未修改 E1/E2；若后续发现下层缺陷，必须回到对应 milestone 修复并重跑。
