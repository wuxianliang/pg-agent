# V25 E3 reference owner review/evidence

日期：2026-12-07

> **SUPERSEDED — pre-M1–M4-repair baseline.** 本文件中的 E3 green 是 2026-12-07 M1–M4 repair 前的历史运行记录，不得作为当前接受证据引用，也不得用于关闭 M1/M2/M3/M4。当前接受证据为 `docs/reviews/v25-m1-m4-repair-evidence-2026-12-08.md` 及其中列出的新生成 conformance artifacts。以下原文仅按历史保留，未改写。

权威计划：`docs/plans/v25-external-execution-core-implementation-plan-2026-12-07.md` §8。权威设计：`docs/designs/v25-external-execution-core-design-2026-12-06.md`。本文件记录 E3 Rust reference owner 的最终实跑证据与 review；不修改设计/计划，不证明 PostgreSQL-backed owner、生产 sandbox 或后续 milestone。

## 总结判定

| 项 | 结果 |
|---|---|
| Rust test | `cargo +1.96.0 test --manifest-path v25/owner/Cargo.toml --locked` exit 0；3/3 unit + 21/21 integration passed |
| rustfmt | `cargo +1.96.0 fmt --manifest-path v25/owner/Cargo.toml -- --check` exit 0 |
| clippy | `cargo +1.96.0 clippy --manifest-path v25/owner/Cargo.toml --locked --offline -- -D warnings` exit 0 |
| E3 conformance gate | fixed cargo command exit 0 |
| receipt | `verdict="pass_green"`；`total=22, pass=22, fail=0, missing=0, not_applicable=0` |
| coverage | `verdict="complete"`；`covered=16, missing=0, not_applicable=0` |
| fault report | `verdict="complete"`；24/24 required injection points covered，无 unused required point |
| external retry | receipt 中 `retry_count` 总和 0 |
| external IO | receipt 中 `external_io_count` 总和 10；process cases 为本地 tempdir fixture process 计数，无网络/provider/database |
| dependency/physical isolation scan | `E3-ISO-001` pass |
| artifact permission/content check | pass；vectors/manifest/receipt/coverage/fault report 均为 `0600`，无 sensitive marker |
| commit/push | 实施会话在 gate 后提交并推送 `2b3da2e`；协调者已复核提交范围仅含 E3 路径，并独立重跑全部 gate |

E3 verdict：**pass_green / coverage complete（限于 single-thread Rust reference owner、E1 fake core ports、file-backed evidence fixture 与 offline E2 process fixture 范围）**。这不是 production owner verdict。

当前 receipt `run_id`：`E3-20261206T210110Z-local`。

## 实跑命令与结果

### 1. Rust tests

```bash
cargo +1.96.0 test --manifest-path v25/owner/Cargo.toml --locked
```

结果：exit 0。关键输出：

```text
test result: ok. 3 passed; 0 failed
test result: ok. 21 passed; 0 failed
```

因此总测试数为 24/24 pass（另有 0 个 binary/doc tests）。21 个 integration tests 覆盖 happy ordering、claim/boundary/settle ack-loss、after-claim/after-boundary/after-external-IO crash recovery、evidence failure/partial append、ledger visibility、insufficient lease、unknown outcome、same-owner second IO、successor reconcile/admission、missing authorization expiry 与 A→B→C takeover。

### 2. rustfmt

```bash
cargo +1.96.0 fmt --manifest-path v25/owner/Cargo.toml -- --check
```

结果：exit 0。

### 3. clippy

```bash
cargo +1.96.0 clippy --manifest-path v25/owner/Cargo.toml --locked --offline -- -D warnings
```

结果：exit 0。

### 4. E3 gate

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

结果：exit 0。关键输出：

```text
E3 conformance verdict=pass_green coverage=complete
```

## Artifact digest / permission

| artifact | bytes | sha256 | mode |
|---|---:|---|---|
| `v25/owner/vectors/e3_vectors.json` | 10879 | `0a868e54649f4790578f54836bd81bacdfc5b62e0852148c4cc45426ed9f742a` | `0600` |
| `v25/owner/conformance/e3_manifest.json` | 11548 | `a0554dc58222898d114ccc83554d7a2f14a6d6cfdcd30b52e600c158e9725333` | `0600` |
| `v25/owner/conformance/e3_receipt.json` | 4686 | `b4e3241426dd008f1ab4bbd7e890b9e2d6fbcf85d84611e5cd0ec6bf1a47f12f` | `0600` |
| `v25/owner/conformance/e3_coverage.json` | 6088 | `913fa1ca5fad54f022e4b9dcf7320f6333a341f471d61edfd4b7e5c8dcaa5d12` | `0600` |
| `v25/owner/conformance/e3_fault_injection_report.json` | 5211 | `dd256098b75ee2838adfeb6275ebaf231b2dc4d12ce1f46f12da73e576c63ddf` | `0600` |

说明：receipt/coverage digest 会因后续重新 run 的 `run_id`、时间和 cross-reference digest 而改变；上表是当前保留文件的精确 digest。vectors 文件是 canonical compact JSON，无 trailing LF。

## 规模复核

计划估算为约 1.2–2.0k LOC Rust + vectors。当前 owner production modules 合计 1545 行，仍处于估算范围；2252 行 conformance runner 与 1125 行 integration tests 是显式 crash/fault/vector/replay 验证资产，不包含额外生产功能。总 Rust 行数 4922 的偏差因此是可解释的验证规模，而非 owner runtime scope 扩张。

## Coverage 结论

coverage rows 16/16 `covered`，`missing=0`，coverage verdict `complete`。Required owner rows均有实际 passing vector references：

- `R-OWNER-ORDER`：`E3-ORC-001..006`；
- `R-OWNER-RECOVERY`：`E3-REC-001..007`；
- `R-OWNER-FAILOVER`：`E3-FAIL-001..006`；
- `R-OWNER-ISOLATION`：`E3-ISO-001..003`。

Coverage 还显式记录 owner-level E1/E2 replay rows，包括 `R-CORE-*` 与 `R-PROC-ARTIFACT/CLASSIFY/NORETRY/WIRE` 子集。该映射表示 owner 编排层 replay，不替代 E1 commit `d79e616` 或 E2 commit `565b321` 的独立 milestone evidence。

## Vector 覆盖确认

22 个 pinned vectors 全部实际执行并通过：

- `E3-ORC-001..006`：process happy path exact order、boundary-before-commit no IO、IdleGuard/clock/revalidate fail-closed、evidence-before-settle、responded_error single settlement、send_uncertain zero retry。
- `E3-REC-001..007`：claim/boundary/settle ack-loss reread、after-claim/after-boundary/after-external-IO crash、no-permit restart、evidence write/partial/read/crash fail-closed、ledger visibility fail-closed。
- `E3-FAIL-001..006`：concurrent active rejection、admit_after、cleanup+authorization expiry、old-owner-alive rejection、A→B→C ordered takeover、successor reconcile without original redispatch。
- `E3-ISO-001..003`：dependency/physical-reference scan、process env scrub、same-owner/restart second-external-IO block。

Receipt totals：`external_io_count=10`、`retry_count=0`。没有 vector 通过删除、弱化 expected 或重命名 failure 来变绿。

## 实现要点 review

- `ReferenceOwner` 只依赖 E1/E2 ports/path crates；单线程、同步、无 async runtime、无 scheduler/daemon。
- Dispatch 顺序由 runtime event points 验证：`claim → boundary → IdleGuard → clock → revalidate → executor-before-external-IO → executor-after-external-IO-before-evidence → evidence → ledger receipt → settle`。
- `OwnerLedgerPort` 是 owner crate 的 narrow extension surface，用 E1 fake 暴露 receipt/state/incarnation reread；它不是 SQL adapter，也不修改 `v25/core`。
- Permits 只在内存中单次使用；durable snapshot 不含 permit material。restart 后 pre-existing record 强制 `RecoveryRequired`，successor 只能 reconcile，不能 redispatch original attempt。
- claim/boundary/settle COMMIT ack-loss 均通过 ledger reread 判定 absent/present/settled；settle replay 只在 ledger level re-present 原 receipt，不构成 external retry。
- Evidence correlation 要求 execution/attempt/ticket digest、boundary identity 与 exact-wire digest 匹配；相关但不匹配的 positive evidence 不会被误信，会进入 uncertain/debt 语义。
- Process replay canonicalizes descriptor bytes并重新 parse，保持 `FixtureLayout` 存活，使用 exact invoke wire digest与 `ArtifactRef` binding；不访问网络/provider/database。

## Fault-injection honesty note

`src/faults.rs` 对 §5.5 E3 closed injection-point/action sets 做 declaration validation：unknown point/action、重复同一 injection-point declaration、wrong-order consumption、action mismatch、unconsumed declaration均 fail。每个 scenario 只在观察到对应 runtime effect 后调用 `consume`；fault report 聚合的是 observed consumption，不是复制 vector declaration。

24/24 required injection points均有至少一个 observed consumption，无 unused required point。当前 fault report 同时诚实列出未被任何 vector 使用的 closed actions：`return_stale_owner`、`clock_missing_rtt`、`clock_rewind`、`borrower_unknown`、`skip_revalidate`。计划要求覆盖 required injection points；这些 action 属于 closed action vocabulary，但不是本轮每个 vector 都必须使用的独立 required coverage row。

两个 reference-harness approximation 必须明确：

1. `evidence.append.after_write_before_fsync` / `after_fsync_before_ack`：E1 `FakeEvidenceStore` 不暴露内部 write/fsync 切口，owner harness 只能在 append 操作返回前后边界模拟 owner crash。它证明 owner 不继续 receipt/settle/IO，但不声称 kernel/fsync interleaving fidelity。
2. `idle_guard.borrow_during_guard`：单线程 reference harness 用 controlled borrower 使 guard entry fail-closed并记录 debt；这不是多线程 concurrent borrower race proof。

这些限制不降低已执行 gate 的 exit status，但限制证据外推范围。

## 静态隔离扫描

### Dependency scan

`v25/owner/Cargo.toml` 直接依赖仅：

```text
v25-core = { path = "../core" }
v25-process = { path = "../process" }
```

`E3-ISO-001` 实跑扫描 `Cargo.toml`、`Cargo.lock`，并递归扫描 owner `src/**/*.rs` 与 `tests/**/*.rs`，未发现 serde、async runtime、wasmtime、network/client、database driver、provider crate 或 `v24::`/`v26::` physical references。`Cargo.lock` transitive package set保持 E1/E2 既有集合。

### Environment scrub

`E3-ISO-002` 先检查 offline process descriptor exact env keys仅 `LANG` 与 `PYTHONIOENCODING`，再使用 `probe_env` 真实 spawned offline fixture 验证 decoded child response：`forbidden_present=[]` 且 child `cwd` 与 descriptor cwd 完全一致。该检查证明 `env_clear` 后 exact env/cwd 行为，未向 child 添加任何 secret。

### Second external IO

`E3-ISO-003` 用真实 offline process fixture完成第一次 spawn后：same-owner second dispatch 被 `SecondExternalIoBlocked` 阻断；fresh owner restart dispatch 被 `RecoveryRequired` 阻断。实际 process invocation count 与 external IO total均保持 1。

## Durability / fixture limitation

Evidence fixture是 file-backed append-only JSONL，包含 partial append/write denial/unreadable checks，因此可证明 reference owner 在该文件 fixture上的 recovery semantics。

Ledger verification now also writes a bounded canonical JSON file fixture in each relevant crash/recovery/ack-loss/successor scenario tempdir（0600），并在 simulated restart durable reread 后核对 active incarnation/history、record canonical identity、boundary presence/receipt fields、core state、ledger time、debt、observable authorization-expiry metadata以及 `permit_material=false`。这些 fixture files are explicit harness verification artifacts。**E3 仍没有实现 file-backed ledger、PostgreSQL ledger adapter、真实事务、多进程 crash durability或生产 availability proof；底层 ledger port semantics 仍由 E1 in-memory `FakeLedger` durable snapshot 提供。** 因此本次 pass 只能声明 core-port/reference recovery semantics + file fixture cross-check，不得声明 production durability。

## 写域与版本控制状态

本轮实际写域：

- `v25/owner/**`（新增 crate、vectors、conformance artifacts、README）
- `docs/reviews/v25-e3-reference-owner-review-2026-12-07.md`

未修改 `v25/core/**`、`v25/process/**`、`v24/**`、`v26/**`、plans、contracts、`.loopx/**` 或 unrelated dirty files。未执行 broad git add。实施会话在 gate 后创建单 milestone commit `2b3da2e` 并推送；协调者复核 18 个提交路径全部属于 E3 范围，并独立重跑 fmt/clippy/24 tests/22 vectors。

## 当前限制/不声称事项

- E3 pass 不等于 PostgreSQL-backed owner、E4 seam、生产 sandbox 或多 host failover 完成。
- Reference owner 是单线程同步实现；concurrent borrower、真实进程崩溃、文件系统 crash consistency、数据库事务可见性仍需后续 adapter/seam证据。ledger file fixture 是 verification artifact，不是 file-backed ledger implementation。
- Evidence fsync crash injection是 owner-level approximation，不是 kernel-level proof。
- Process replay只覆盖 offline fixture；没有真实 provider、网络或数据库。
- `OwnerLedgerPort` 的存在暴露了 E1 `LedgerPort` 对 owner 所需 visibility/incarnation/receipt reread surface不完全的问题；本轮按边界在 owner crate内做 narrow extension，没有修改 E1。
- 本文件不修改计划或设计，也不授权后续 milestone。
