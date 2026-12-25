# V29 G5 W1-ABI spike 报告（实验）

- **日期**：2026-12-25
- **状态**：spike 报告；不是 G5/G7 生产实现、不是 ABI freeze、不是 owner 决策、不是 `InstancePre` 共享许可。
- **Source HEAD**：`2a794e13b93495448d90bbba7a07dc9fc6a4ed1b`
- **工作区**：`v29/.scratch/g5-spikes/w1-abi/`
- **总体判定**：**GO**（S1–S6 均在锁定配方和实验范围内通过；C17/Rust 跨语言 S4 已完成两轮实测）

> 本报告只记录 W1-ABI spike 的实测结果。没有创建或等待 owner signoff、activation record、审批层、authorization digest 或任何类似工件；没有 commit/push；除明确记录的 Rust target 下载外没有网络访问，Cargo lock/vendor/build 全部离线；没有真实 provider、凭据、原始 prompt 或 guest memory 写入。`_shared/`、`_integration/`、`v29/wasm/**`、`v29/migrations.py`、`v29/contracts/**`、`v29/cordis/**`、`v29/exec/**`、`v29/runtime/**`、`v29/tests/**`、`v26/**`、`docs/designs/v29-g0/**`、`docs/reviews/v29-g0-reference-freeze.md`、`uv.lock` 和其它 lane 均未修改。

## 0. 结论摘要

| 问题 | 判定 | 关键证据 |
|---|---|---|
| S1 同步 `HostWithStore`/等价同步 Store pipeline | **GO** | 100/100 顺序 fresh attempts；4 线程 × 25 次隔离引擎并发；无 async executor；fresh post-trap health 成功；host typed error、budget meet/ok 均通过 |
| S2 host 预注入 resource 的时机 | **GO** | instantiate 前、instantiate 后/export 前、首次 acquire 惰性三种时机均可行；direct borrow 参数两种时机也可行；stale attempt 在 action 前被 host 拒绝 |
| S3 guest→host→guest borrow/reentry | **GO（spike 范围）** | host 侧 8/8 嵌套/预算/revocation/错误用例通过；真实 disposable PostgreSQL 18.4 同 backend 9/9 通过，前后同一 backend PID |
| S4 Rust + 至少一种非 Rust guest bindings | **GO** | Rust 1.96.0 / `wasm32-wasip2` guest 从源码离线锁定构建；C17/Rust 各 30/30 resource case pass；完整 canonical resource JSON digest 完全一致 |
| S5 十类 abuse matrix | **GO** | 12/12 case 通过（十类 + wrong-type 双向 + cross-store 额外子例）；所有负例后 fresh healthy attempt 通过；无未授权 action |
| S6 共享 `InstancePre` 无状态证明 | **GO（限定配方；共享禁令不变）** | 锁定 wasmtime 44.0.0 源码审计；100 个共享 `InstancePre` attempt + 100 个共享 immutable Component 基线 + 4×25 并发全部通过；语义 digest 相同；fuel/epoch probe 通过；WASI-off |

**矩阵实际计数**（`runs/run-12/matrix.json`，`run-13` 相同）：

- 43 rows：**43 pass、0 inconclusive、0 not_run、0 fail**
- verify：53 checks，**53 pass、0 fail**；总状态 `pass`
- 层判定：**W1-C = GO、W1-P = GO、W1-R = GO**
- 总体：**GO**

本报告不把任何有利结果解释为 W1 ABI 定稿、G5 生产实现、G7 host import 开放、`InstancePre` 可共享、G6 语言门槛通过或任何 gate credit。

## 1. 范围与非范围

### 1.1 范围内

- W1-C：零 import 的候选 `pgagent:fiber-core@1.0.0` 同步 fresh execution 基线。
- W1-R：独立实验 WIT namespace `pgagent:spike-resource@1.0.0` 的 resource/host 调用、S1–S5 与 abuse matrix。
- W1-P：S6 `InstancePre` 无状态源码审计与 runtime probe。
- Rust host harness、C17 guest、Rust guest、C17/Rust guest bindings、PG 18.4 同 backend 探针。
- 独立 `Cargo.toml`/`Cargo.lock`、离线 vendor、`run.py`、`matrix.json`、`runs/<run-id>/` 原始证据。

### 1.2 非范围

- 不实现 `v29/wasm/**`，不修改冻结的 `pgagent:fiber-core@1.0.0`，不把 resource WIT 定稿为 G5/G7 ABI。
- 不打开 G7 生产 host import；不向 guest 暴露 PG credential、raw SQL、DSN、connection、transaction 或任何 `db.write`。
- 不使用 component-model-async 证明同步 PG pipeline；本 host crate 关闭 async 相关 feature。
- 不实现 G5 executor、G6 language gate、G7 query boundary、W3/W4/W5/W6/W8/W11/W12。
- 不修改 migration version 6/10、不加载 0006、不创建 approval/activation/signoff 工件。
- 不把 `InstancePre` 共享结论用于解除 P1 禁令；OD-P1-1 仍需独立 core delta 和后续决策。
- 不测试 JS/TS；不把 C17 成功当作 Rust/JS/TS 语言门槛。
- 不宣称 pgrx 0.19.1 扩展已构建或安装；本 spike 的 PG 同 backend 探针是 test-only C extension + Rust cdylib，不是 pgrx。
- 不宣称 G5/G6/G7 生产实现完成。

## 2. Source HEAD、精确工具链与锁定

### 2.1 Source 与工具链

| 项 | 实测 | 备注 |
|---|---|---|
| `git rev-parse HEAD` | `2a794e13b93495448d90bbba7a07dc9fc6a4ed1b` | 本次 S4 复跑的实际 HEAD；原 W1 报告基线为 `6eb5908` |
| `rustup run 1.96.0 rustc --version` | `rustc 1.96.0 (ac68faa20 2026-05-25)` | 仅使用 1.96.0 |
| `cargo +1.96.0 --version` | `cargo 1.96.0 (30a34c682 2026-05-25)` | 仅使用 1.96.0 |
| 默认 rustc | `rustc 1.102.0-nightly (c82ce1563 2026-11-27)` | **未使用**；没有用 nightly 替代 1.96.0 |
| `rustup target list --installed --toolchain 1.96.0` | `aarch64-apple-darwin`、`wasm32-wasip2` | target add/list 均 exit 0；run-12/run-13 preflight 一致 |
| `wasm-tools --version` | `wasm-tools 1.263.0` | `/opt/homebrew/bin/wasm-tools` |
| clang | `Homebrew clang version 23.1.6` | `/opt/homebrew/opt/llvm/bin/clang` |
| `pg_config --version` | `PostgreSQL 18.4` | `/Users/wxl/Projects/pgembed/src/pgembed/pginstall/bin/pg_config` |
| `cargo-pgrx --version` | `cargo 0.20.1` | 与 v26 的 pgrx 0.19.1 pin 不一致；**本 spike 未使用 pgrx** |
| wasmtime crate | `44.0.0` | `default-features = false`，features = `runtime, cranelift, component-model`；**无 async** |
| wasmtime CLI | `wasmtime 51.0.0` | 存在但**未使用**；没有用 51.0.0 替代 44.0.0 crate |
| Cargo.lock | `fc1b18ab5b663ba95685245ce47352b522220536e3398a203a7977c2c816ef3e` | 独立 lock；离线 `cargo metadata --offline --locked` exit 0 |
| `cargo +1.96.0 metadata --offline --locked --format-version 1` | exit 0 | stdout digest `f34d38b61f67a2d8731bdbc5ddb8607fee868d0e7f61c705d182636ae6d29829` |
| guest `Cargo.lock` | `e3f3bfa4efe7b0be760d80df8d50f61bd1682d8e47d5c2e9ced57e6490b1716a` | 33 个 package entries（含 root），32 个依赖 vendor 目录；guest metadata `--offline --locked` exit 0 |

### 2.2 离线供应

- Host 的 `Cargo.toml`/`Cargo.lock` 继续锁定 wasmtime 44.0.0 及其依赖图；原 host vendor 与根 `Cargo.lock` 未改动。
- Host vendor 仍使用既有 spike-local `vendor/` 与 lock checksum；这是实验可复现性材料，不是生产供应链政策，不得直接采用到 G5。
- Rust guest 使用独立 `guest/rust-guest/Cargo.lock` 和 `guest/rust-guest/vendor/`。`wit-bindgen` 固定 `=0.64.1`，关闭默认 features，只启用 `macros`、`realloc`；lock 含 33 个 package entries（含 root），vendor 含 32 个依赖目录。
- lock 通过 `cargo +1.96.0 --config 'source.crates-io.replace-with="rsproxy-sparse"' generate-lockfile --offline` 从既有本地 registry index/cache 生成；依赖通过 `cargo vendor --offline --locked --respect-source-config` 物化。命令行 source override 只用于这次 lock/vendor 准备，未修改全局 `~/.cargo/config.toml`；实际 guest build 使用 crate-local `.cargo/config.toml` 的 `directory = "vendor"`。
- 唯一网络下载是 `rustup -v target add wasm32-wasip2 --toolchain 1.96.0` 获取 `https://static.rust-lang.org/dist/2026-05-28/rust-std-1.96.0-wasm32-wasip2.tar.xz`，日志记录 `checksum passed`。随后非 verbose `rustup target add ...` 幂等检查 exit 0，target list exit 0。首次 verbose 下载后，记录 wrapper 因 zsh 只读变量 `status` 退出 1；该事实保留在 run-10 日志，没有改写为 rustup 失败。
- 所有 Cargo lock/vendor/metadata/build 均为 offline；正式 run 的 guest build 都带 `--offline --locked`，且每个 run 使用全新的 run-local target 目录。没有 `cargo fetch`、真实 provider 或凭据访问。

## 3. 候选 WIT、guest 与 host 假设

### 3.1 候选 WIT

**W1-C 候选**（`wit/fiber-core.wit`，SHA-256 `c7d052049f5c852baa218017c6364d314e5a57040e2eeb97bff7e72c54d3082d`）：

```wit
package pgagent:fiber-core@1.0.0;

world fiber-core {
  export step: func(input: list<u8>) -> result<list<u8>, string>;
}
```

这是候选复现，不是对冻结 V29 合同的修改。`fiber-core` 保持零 import；没有把 resource/host import 塞进这个冻结世界。

**W1-R 实验 namespace**（`wit/spike-resource.wit`，SHA-256 `cf0a35092a75bf5d8720ce5073ba69bad0a89d96aaa83208243419a8b2fbb35b`）：

- package `pgagent:spike-resource@1.0.0`；
- `host-api` 定义 `resource capability`、`resource query`；
- imports：`acquire`、`acquire-query`、`invoke`、`nested`、`invoke-query`；
- world exports：`run-acquire`、`run-with-handle`、`run-nested`、`callback`、十类 abuse 入口、`state-probe`、`memory-probe` 等。

该 namespace 是**实验专用**，不是 `fiber-host@1.1.0`，不是 G7 生产 host world，也不改变冻结的 `fiber-core@1.0.0`。

### 3.2 Guest 与 host 实现

- **C17 guest**：`guest/core_guest.c`、`guest/resource_guest.c` 使用 clang `--target=wasm32 -nostdlib` 从源码构建；canonical ABI 手写；没有 libc/WASI/网络/文件/env/PG 能力。随后用 `wasm-tools component embed` + `component new` 包装成 component。**不是预生成 wasm 冒充证明**。
- **Rust guest**：`guest/rust-guest/` 使用锁定的 `wit-bindgen 0.64.1`，由 Rust 1.96.0 对 `wasm32-wasip2` 从源码执行 `cargo build --offline --locked`。为保持与 C17 相同的 WASI-off surface，guest 使用 `no_std + alloc + core`、固定 spike 生命周期内的 bump allocator、canonical `cabi_realloc` 和 `memcmp`；`wasm-component-ld` 直接产生 component。`wasm-tools 1.263.0 validate` 与 `component targets --world spike-resource` 均 exit 0，无额外 WASI imports，也不需要 `component embed/new`。
- **Rust host**：`wasmtime 44.0.0` 同步 `Engine`/`Store`/`Linker`/`InstancePre` API；`Cargo.toml` 关闭默认 feature，只启用 `runtime`、`cranelift`、`component-model`，没有 `async`/`component-model-async`。
- **Host authority**：每个 `Store<StoreData>` 持有独立的 `ResourceTable`、host-side capability/query records、`AttemptCtx`（attempt、principal、epoch、revocation generation、expiry、budget、max depth、host call/revalidation/action counters）。每次 `invoke`/`nested`/`invoke-query` 都重新验证当前 attempt/principal/epoch/generation/expiry/budget；不是 guest 提供 index 后查权，也不是全局 bearer-token map。
- **Resource index hygiene**：`ResourceTable` 的 Store-local index 只在 host 内部使用；evidence/receipt/digest 不记录它。证据中的身份是 host 生成的语义 `grant_id`/`attempt_id`/`principal`/epoch/generation/budget。verify 的 `no_resource_index_keys` 与 `no_index_bearing_error_text` 检查均通过。
- **S3 PG 同 backend 探针**：`pg_w1_pgprobe.c` 是 test-only C extension，`dlopen` Rust cdylib 并在 PostgreSQL 18.4 backend 进程内调用 `w1_pg_run`。它不向 guest 暴露任何 PG capability；不是 pgrx，也不声称 pgrx 0.19.1 可构建。
- **WASI**：所有实验 guest 默认 WASI-off；没有链接 WASI context。S6 的 WASI 状态维度因此是 N/A，而不是“测试了 WASI ctx 隔离”。

## 4. 实验矩阵与实际计数

### 4.1 按问题汇总

| 问题 | Matrix rows | 实际结果 | 计数 |
|---|---|---|---|
| S1 | `W1C-S1-SYNC-100` + `W1R-S1-BUDGET-MEET` + `W1R-S1-BUDGET-OK` + `W1R-S1-HOST-TYPED-ERROR` | 4/4 pass | 100/100 顺序 attempts；100/100 并发（4×25）；post-trap fresh health pass；85 ok / 5 guest_error / 5 unreachable trap / 5 OutOfFuel |
| S2 | 6 rows | 6/6 pass | PRE、POST、LAZY、STALE-REPLAY、DIRECT-PRE、DIRECT-POST |
| S3 | 8 host rows + 9 PG rows | 8/8 host + 9/9 PG pass | PG 18.4 同 backend；每 run 前后 PID 相同 |
| S4 | 3 rows | C17/Rust 各 30/30 case pass；完整 canonical resource JSON digest 相同；3/3 matrix rows pass | 0 fail、0 inconclusive、0 not_run |
| S5 | 12 rows | 12/12 pass | 十类 abuse + wrong-type 双向 + cross-store 额外子例；所有负例后 healthy pass |
| S6 | 1 row | pass | 100 pre + 100 baseline + 100 concurrent；语义 digest 相同；fuel/epoch pass |

### 4.2 S2 时机矩阵

| Case | 时机 | 结果 | 证据要点 |
|---|---|---|---|
| `W1R-S2-PRE` | instantiate 前创建 host capability | pass | `created_phase=before_instantiate`；guest 首次 `acquire` 返回该对象；action=1；table 清空 |
| `W1R-S2-POST` | instantiate 后、export 前创建 | pass | `created_phase=after_instantiate_before_export`；action=1 |
| `W1R-S2-LAZY` | 首次 `acquire` 内创建 | pass | `created_phase=inside_first_acquire`；明确授权检查点在首次 host import 内 |
| `W1R-S2-DIRECT-PRE` | instantiate 前创建、export 通过 direct borrow 参数接收 | pass | 不预设 export 必须接收 resource；action=1 |
| `W1R-S2-DIRECT-POST` | instantiate 后创建、export 通过 direct borrow 参数接收 | pass | action=1 |
| `W1R-S2-STALE-REPLAY` | 注入 attempt A 的旧对象到 attempt B | pass | host 在 action 前以 `attempt_mismatch` 拒绝；action=0；revalidation_failure=1 |

### 4.3 S5 十类 abuse 实际结果

| Abuse 类别 | Case(s) | 实际结果 | actions | 后续 healthy |
|---|---|---|---|---|
| forged index | `W1R-S5-FORGED-INDEX` | runtime trap `runtime_handle_error` | 0 | pass |
| wrong resource type | `W1R-S5-WRONG-TYPE-CAP-AS-QUERY`、`W1R-S5-WRONG-TYPE-QUERY-AS-CAP` | runtime trap `runtime_type_error` | 0 | pass |
| duplicate drop | `W1R-S5-DUPLICATE-DROP` | runtime trap `runtime_handle_error` | 0 | pass |
| use after drop | `W1R-S5-USE-AFTER-DROP` | runtime trap `runtime_handle_error` | 0 | pass |
| same-attempt replay | `W1R-S5-SAME-ATTEMPT-REPLAY` | host typed deny `replayed` | 1（首次 once） | pass |
| cross-instance | `W1R-S5-CROSS-INSTANCE` | runtime trap `runtime_handle_error` | 0 | pass |
| cross-Store/cross-attempt | `W1R-S5-STALE-ATTEMPT`、`W1R-S5-CROSS-STORE` | host deny `attempt_mismatch`；跨 Store handle runtime trap | 0 | pass |
| revocation | `W1R-S5-REVOCATION` | host typed deny `revoked` | 1（arm-revoke） | pass |
| budget shrink | `W1R-S5-BUDGET-SHRINK` | host typed deny `budget_exhausted`；cap budget 降至 2 | 1（shrink） | pass |
| nested borrow escape | `W1R-S5-NESTED-BORROW-ESCAPE` | runtime trap `runtime_handle_error` | 0 | pass |

所有 S5 case 的 `healthy_after.status` 都是 `pass`；没有任何未授权 action 成功。证据中没有 handle/resource index；跨 instance/store 的原始 handle 仅在 host 内存内部传递，不进入 evidence/digest。

### 4.4 S3 嵌套/预算/revocation 实际结果

Host 侧（`host-results.json#resource/s3`，8/8 pass）：

| Case | 结果 | actions | nested calls / max depth | 备注 |
|---|---|---|---|---|
| `W1R-S3-NESTED-OK` | ok | 2 | 2 / 2 | 两层嵌套完成，parent 后续调用成功 |
| `W1R-S3-DEPTH-LIMIT` | guest_error `depth_exceeded` | 0 | 0 / 0 | 超深度在 callback 前拒绝 |
| `W1R-S3-CHILD-ERROR` | guest_error `child-error` | 0 | 1 / 1 | child typed error 没有被伪装为 parent success |
| `W1R-S3-BUDGET-CAP` | guest_error `budget_exhausted` | 2 | 1 / 1 | initial cap=5, host=10；child cost3 + parent cost2；host remaining=5、cap remaining=0；再次 cost1 被拒绝 |
| `W1R-S3-BUDGET-HOST` | guest_error `budget_exhausted` | 2 | 1 / 1 | initial cap=10, host=5；child cost3 + parent cost2；host remaining=0、cap remaining=5；再次 cost1 被拒绝 |
| `W1R-S3-REVOCATION` | guest_error `revoked` | 0 | 1 / 1 | nested 内提升 generation；child action 前拒绝 |
| `W1R-S3-DIFFERENT-OBJECT` | ok | 2 | 1 / 1 | parent/child 同类型不同 grant；语义 grant 不同 |
| `W1R-S3-PARENT-REUSE` | ok | 2 | 1 / 1 | child 返回后 parent 仍可继续使用自己的 borrow |

真实 PostgreSQL 18.4 同 backend（`pg-backend.json`，9/9 pass）：`nested-ok`、`depth-limit`、`child-error`、`budget-meet`、`revocation`、`host-typed-error`、`healthy`、`trap`、`healthy`。每个 run 的 `pg_backend_pid` 前后相同（run-12：44924/44924；run-13：46179/46179），`server_version=18.4`；trap 之后同一 session 的 `healthy` 仍成功。PG 探针只使用 synthetic W1 host imports，没有开放 PG capability。

## 5. S1–S6 逐项结论

### S1 — 同步 `HostWithStore`/等价同步 Store pipeline：**GO**

- 使用 `wasmtime 44.0.0` 的同步 `Engine`/`Store`/`Linker`，没有 async executor；Cargo feature 不含 `async`/`component-model-async`。
- 100/100 顺序 fresh attempts：每个 attempt 新建 Store/Instance/ResourceTable；85 个 `ok`、5 个 guest error、5 个 `UnreachableCodeReached` trap、5 个 `OutOfFuel`；全部符合预期，ResourceTable 在成功/guest error 后为空。
- 4 个并发线程各自创建 Engine/Linker/Component/Store/Instance，100/100 通过，无共享 Store/ResourceTable/WASI 状态。
- 观察：trap/fuel 后的**同一 Store**不能再次进入（Wasmtime 返回 `CannotEnterComponent`）；新的 fresh Store/attempt 健康成功。这与 fresh mutable layer 约束一致，也是 S1 后续健康调用采用 fresh attempt 的原因。
- Host typed error（`host-typed-deny`）、budget meet（host=3, cap=10, cost=5 被拒）、budget ok（host=10, cap=5, cost=5 成功且 cap remaining=0、host remaining=5）均通过。
- 结论覆盖本 spike 的同步 pipeline 与 C17/Rust 两种 guest；跨语言构建和完整语义对比见 S4。

### S2 — host 预注入 resource 的时机：**GO**

- 三种 acquire 路径均可行：instantiate 前创建、instantiate 后/export 前创建、首次 acquire 惰性创建。三种路径都能在 guest 首次使用前建立绑定当前 attempt 的 host 对象。
- 额外验证了 direct borrow 参数路径：不要求 export 必须接收 resource；host 可在 instantiate 前/后创建对象，再通过 `borrow<capability>` 传入 `run-with-handle`。
- 每个对象绑定 principal、attempt、epoch、generation、expiry、budget、scope；两个 attempt 的语义 grant 身份不同；stale attempt 在 action 前以 `attempt_mismatch` 拒绝。
- 惰性创建的授权检查点在首次 `acquire` host import 内，存在“guest 首次调用前 host 尚未创建对象”的窗口；因此不能把惰性路径描述为“pre-injection 成立”，但它是可行的 fallback。pre/post 路径可在首次 guest 使用前完成创建。
- 未使用全局 bearer-token map，也未仅按 guest 提供的 index 查权。

### S3 — guest→host→guest borrow/reentry：**GO（spike 范围）**

- Host 侧 8/8、PG 18.4 同 backend 9/9 通过；嵌套深度、深度上限、child typed error、parent/child 不同对象、parent 复用、预算 meet（cap-limited 与 host-limited）、嵌套 revocation、typed host error、guest trap 后 backend 健康调用均符合预期。
- borrow 在声明 scope 内可用；child 返回后 parent 仍可使用自己的 handle；callback 的 borrow 在返回前由 guest 显式 drop；nested borrow escape 被 runtime 拒绝。
- child 用量计入 parent；effective budget 取 host/cap 的 meet（两个方向均验证）；child typed error 不会被 parent 当作 success。
- 无 reentry deadlock、无跨对象类型混淆、无未收口 Rust panic；PG 探针中 guest trap 后同 backend 后续 `healthy` 成功。
- **范围限制**：本 spike 的 PG host imports 是 synthetic W1 resource imports，不提供 PG SQL/连接能力；**PG ERROR 跨 Rust 栈的 `PG_TRY/PG_CATCH`/subtransaction 边界没有测试**（属于 G7 host import 范围，当前保持关闭）。pgrx 0.19.1 扩展未构建；PG 探针是 test-only C extension + Rust cdylib。若后续 G7 要求验证该错误边界，需要单独实验，不把本 S3 GO 当作该边界证明。

### S4 — Rust 与至少一种非 Rust guest bindings：**GO**

- **C17 侧 GO**：`guest/resource_guest.c` 从源码构建为 wasm32 core module，经 `wasm-tools component embed/new` 包装为 component；`wasm-tools validate`、`component targets` 通过；同一 W1 resource surface 的全部用例跑通。
- **Rust target 与依赖已补齐**：Rust 1.96.0 的 `wasm32-wasip2` 已安装，target list 包含该 target。guest 独立 lockfile 与 32 个依赖目录均从本地缓存离线生成/物化；正式 `cargo +1.96.0 build --target wasm32-wasip2 --offline --locked` 在 run-12/run-13 的全新 target 目录均 exit 0。没有使用 nightly、其它 target、预构建 wasm 或另一种语言替代。
- **WASI-off Rust component**：`wit-bindgen` 输入收窄到 `spike-resource.wit`，使用生成的 namespaced `host_api`；为去除 `wasm32-wasip2` 的 std/WASI runtime imports，guest 改为 `no_std + alloc + core` 并提供本 spike 所需的 allocator、`cabi_realloc`、`memcmp`。rustc/`wasm-component-ld` 直接输出 component；`wasm-tools validate` 和 `component targets` 均 exit 0。
- **相同语义用例**：每个 guest 都执行 3 个 S1-resource + 6 个 S2 + 8 个 S3 + 12 个 S5 + 1 个 S6 聚合 case，合计 **30/30 pass**。S6 聚合 case 自身仍包含 100 个 shared-InstancePre、100 个 baseline、100 个 concurrent attempts 及 fuel/epoch probes。`abuse-wrong-type` 的 Rust 实现与 C17 使用相同 capability→query acquire 序列，避免仅因实现侧调用轨迹不同而弱化比较。
- **严格跨语言 digest**：`run.py` 对完整 `resource` 对象生成 UTF-8 canonical JSON（排序键、紧凑分隔符、尾随换行），**不删除任何字段**，分别计算 SHA-256。run-12/run-13 的 C17 与 Rust digest 均为 `b0adb8fa4e8ac01ea5d512c1dc422ad486852ddd70f7ffc99c0115ed05a5fc1e`，case ID 集合也相同。进一步地，两轮的 `host-results.json` 与 `host-rust-results.json` 四份文件字节完全相同，SHA-256 均为 `862560e4e889d695da78811f9bbdb6a04fb1cbba554180880e15f5b4ec4ca2b8`。
- 因此 S4 的三个 matrix rows（C17、Rust、cross-language digest）全部 pass；run-12/run-13 的 S4 均为 **GO**，不再有工具链缺失导致的 `inconclusive/not_run`。

### S5 — 十类 abuse matrix：**GO**

- 12/12 case 通过；十类全部在 action 前拒绝，无未授权 action，所有后续 fresh healthy attempt 通过。
- Runtime 拒绝：forged index、wrong type（双向）、duplicate drop、use after drop、cross-instance、cross-store handle、nested borrow escape。
- Host 重验拒绝：same-attempt replay（`replayed`）、revocation（`revoked`）、budget shrink（`budget_exhausted`）、stale attempt（`attempt_mismatch`）。
- 证据中没有 handle/resource index；`no_resource_index_keys` 与 `no_index_bearing_error_text` 检查通过；没有 backend 污染（每次负例后 healthy pass）。

### S6 — 共享 `InstancePre` 无状态证明：**GO（限定配方；共享禁令不变）**

- **源码审计**（`source-audit.json`）：wasmtime 44.0.0 `InstancePre<T>` 字段为 `component: Component`、`imports: Arc<PrimaryMap<RuntimeImportIndex, RuntimeImport>>`、`resource_types: Arc<PrimaryMap<ResourceIndex, ResourceType>>`、`asyncness: Asyncness`、`_marker: PhantomData<fn() -> T>`。没有 Store、Instance、ResourceTable、WASI ctx、attempt、principal、epoch、revocation、budget 字段。`RuntimeImport` 是 `Func(Arc<HostFunc>)` / `Module(Module)` / `Resource{ty,dtor,dtor_funcref}` 的 immutable 编译/linker 材料。
- **闭包审计**：本 harness 的 host 函数 closure 不捕获 attempt 数据；所有 attempt/principal/epoch/generation/budget/revocation 状态在 `StoreData`。`InstancePre` 会共享 host function closure；任何生产 linker 必须保持 zero-capture/不可变，否则不能共享。
- **runtime probes**：100 个共享 `InstancePre` attempt、100 个共享 immutable Component 基线、4 线程 × 25 并发 attempt 全部通过；每个 attempt 的 `state-probe` 首次为 1、第二次为 2，`memory-probe` 首次为 0、第二次为 0x1111；每次 `run-acquire` 返回当前 attempt/principal/epoch/generation/budget；`ResourceTable` 清空。共享 `InstancePre` 与基线语义 digest 相同（`38c9907c3ab90f1e1f18618ab1b327ded7208620184e1d0c38d7523ccfd67711`）。
- fuel probe：低 fuel 的 SPIN 得到 `trap:OutOfFuel`，高 fuel 的 ECHO 成功；epoch probe：deadline=1 的 SPIN 得到 `trap:Interrupt`，deadline=100 的 ECHO 成功。
- **限制**：WASI 被禁用，未创建 WASI ctx；WASI ctx 隔离维度为 N/A。源码审计显示 `InstancePre` 无 WASI 字段；本结论只适用于 WASI-off 配方。
- 该 GO **不**解除 `InstancePre` 共享禁令；P1 INV-W2 和 OD-P1-1 仍需独立 core delta 与后续决策。

## 6. 两轮 clean reproduction

最终使用的两轮为 **`run-12`** 和 **`run-13`**，均在新的 run 目录、新的进程、新的 disposable PostgreSQL 18.4 cluster 中执行；host build 复用同一锁定 target，但 C17/Rust components 都在 run-local 干净路径重新构建，PG cluster 重新 initdb。

| 项 | run-12 | run-13 |
|---|---|---|
| `python3 -I run.py all --run-id ...` exit | 0 | 0 |
| overall | GO | GO |
| matrix | 43 pass / 0 inconclusive / 0 not_run / 0 fail (43) | 同 |
| verify | 53/53 checks pass；0 fail；status pass | 同 |
| S1/S2/S3/S4/S5/S6 | GO/GO/GO/GO/GO/GO | 同 |
| S4 cases | C17 30/30 + Rust 30/30；digest 相同 | 同 |
| PG cases | 9/9 pass，18.4，PID 44924→44924 | 9/9 pass，18.4，PID 46179→46179 |
| artifacts SHA-256 | 与 run-13 完全一致 | 与 run-12 完全一致 |
| C17/Rust `host-results` | 两种 guest、两个 run 的四份结果文件完全相同 | 同左 |

关键 artifact digests（两轮一致）：

- `fiber-core.component.wasm`：`0cc5db976d804caca762e4d61f810a7aa97b64d6a9b02669cd33212b94e82bed`
- `spike-resource.component.wasm`（C17）：`e80f459454145965560d7a383c8fd4f9654193928fea3db07a94b1d11e7fc58e`
- `w1_abi_rust_guest.wasm`（Rust component）：`d26778f3f0b989aa493c7af4933b6d1d42e84cc038bcf0d400b769bbf1647bf8`，1,133,271 bytes
- `w1-abi-host`：`05e4010857e2f083fc1ee5657649e4d40f101d874f8b93eeb534023aad801d81`
- `libw1_abi_host.dylib`：`2873129f7fcc500128f1ffce5406cee785fa03cb4caa1dd0660aaf2b774de670`
- `w1_pgprobe.dylib`：`635a2c32e1ba4c8d3696eced286ffd2bfb17a73e8ef82934f02298fa465084f8`

跨 run 的 `host-results.json`、`host-rust-results.json`、`s4-c17-resource.json`、`s4-rust-resource.json` `cmp` 均 exit 0；比较记录保存在 `run-13/logs/reproduction-comparison.log`。

说明：`run-1`–`run-9` 是早期实现与旧工具链证据；`run-10` 保留 target/vendor 准备和手工开发探针；`run-11` 的真实 S4/matrix 已通过，但 verify 仍含已删除的旧 `rust_guest_not_claimed` 断言，因此保留为开发迭代，不用作最终判定。最终判定只引用全新的 `run-12`/`run-13`，没有覆盖旧 run。

## 7. 原始证据路径与摘要

### 7.1 最终证据

最终证据根目录为 `v29/.scratch/g5-spikes/w1-abi/runs/run-12/` 与 `.../run-13/`。两轮的 `preflight.json` 都记录 `aarch64-apple-darwin` + `wasm32-wasip2`、guest metadata exit 0；`build.json` 都记录 clean guest build exit 0、Rust component validate/targets exit 0 和 artifact SHA-256。

| 证据文件 | run-12 SHA-256 | run-13 SHA-256 |
|---|---|---|
| `preflight.json` | `8d7e8f19f2376fbc521f95b4bc575f7969daab6550b4e6674e465fa20b99ba63` | `280356cb7667f635be48335985923a6ef53f25748d7d0b0d35e45eb28fda4b06` |
| `build.json` | `e3ae1efecb8cb5f35544b38a929f597cec1229cb9181824ba3ed29ae032b17ab` | `dd0206c68b3ea912977b1f7ba99f4635a2ce15e67f72bc0cb997de49ec5edbcf` |
| `host-results.json`（C17） | `862560e4e889d695da78811f9bbdb6a04fb1cbba554180880e15f5b4ec4ca2b8` | 同左 |
| `host-rust-results.json` | `862560e4e889d695da78811f9bbdb6a04fb1cbba554180880e15f5b4ec4ca2b8` | 同左 |
| `s4-cross-language.json` | `266bae58a71a3c9abd8de97e8a3354c4da862f1fd55473a8b755240fa5de4def` | `35ac24e5c5fe435f604f2b1a090538dd682932c6fa0ebb9de20c0118a62882b0` |
| `pg-backend.json` | `aba08831c8837da3a7daa19e2bb7ebd49b5e81cd485fd9045cec66f5e4f4a914` | `c967765255f17252d0c243b43cce91dafca94280c86a1f292392d2dea50a1ffa` |
| `source-audit.json` | `4ab348b6753ff305e3ad01beadbe11f1d8410c300649a48b87c0edee28dd53e2` | 同左 |
| `verify.json` | `8f88769506661392de609e09bcbb4f6549cd7782447603b32b6548f62fa68a6d` | `a22ccc76e2d5fc8e9077d04e41c4cea70d8663b5a5fb5a0a49fd04dfce58e8a5` |
| `matrix.json` | `5f6b4126d589afa236c7620f165c5d8100771774b274d519f668c4710c00e7c8` | `c3f7d81d48a706daf147d410f094142186aed983e1ae183b2fb267221e5b249c` |
| `summary.json` | `d1fa6916ebb7880d1bb2e683142b7911c27c091aaf398037087667533b432683` | `af734a354347077857149882d45fc3e1779e9220996b206a5ab9b5a072892f25` |

每轮还包含：`s4-c17-resource.json`、`s4-rust-resource.json`（digest 输入的完整 canonical JSON）、`host-run.json`（两次 host 命令与退出码）、`pg-sql.out`、`logs/`。根 `v29/.scratch/g5-spikes/w1-abi/matrix.json` 是最新 run-13 的矩阵副本；`run-13/logs/reproduction-comparison.log` 记录跨 run `cmp`、S4、artifact、PG 与 target 对比。

### 7.2 复现命令与退出码

| 命令 | 退出码 | 说明 |
|---|---|---|
| `rustup target add wasm32-wasip2 --toolchain 1.96.0` | 0 | 安装后的幂等检查；`rust-std ... up to date` |
| `rustup target list --installed --toolchain 1.96.0` | 0 | `aarch64-apple-darwin`、`wasm32-wasip2` |
| `cargo +1.96.0 --config 'source.crates-io.replace-with="rsproxy-sparse"' generate-lockfile --offline --manifest-path $GUEST/Cargo.toml` | 0 | 本地缓存生成 guest lock；未改全局 config |
| `cargo +1.96.0 --config 'source.crates-io.replace-with="rsproxy-sparse"' vendor --offline --locked --respect-source-config --manifest-path $GUEST/Cargo.toml $GUEST/vendor` | 0 | 32 个依赖目录 |
| `cargo +1.96.0 metadata --offline --locked --format-version 1`（guest cwd） | 0 | run-12/run-13 preflight 均通过 |
| `cargo +1.96.0 build --target wasm32-wasip2 --offline --locked`（guest cwd，clean `CARGO_TARGET_DIR`） | 0 | run-12 与 run-13 各自实跑均 exit 0 |
| `wasm-tools validate $RUST_COMPONENT` | 0 | Rust 1.96.0 直接输出 component |
| `wasm-tools component targets wit/spike-resource.wit --world spike-resource $RUST_COMPONENT` | 0 | 无额外 WASI imports；无需 embed/new |
| `cargo +1.96.0 build --offline --locked` | 0 | Rust host + cdylib（wasmtime 44.0.0） |
| `python3 -I "$LANE/run.py" all --run-id run-12` | 0 | 最终 clean reproduction 1，GO |
| `python3 -I "$LANE/run.py" all --run-id run-13` | 0 | 最终 clean reproduction 2，GO |

其中 `LANE=/Users/wxl/Projects/pg-agent/v29/.scratch/g5-spikes/w1-abi`，`GUEST=$LANE/guest/rust-guest`。首次 `rustup -v target add ...` 的下载 URL/checksum 见 §2.2 和 `run-10/logs/rustup-target-add.log`；该次 shell wrapper 的 exit 1 是 zsh 只读变量问题，随后同 target add/list 已分别记录 exit 0，未隐瞒或覆盖日志。

`run.py` 支持 `preflight` / `build` / `run` / `verify` / `all`；每个阶段只写本 lane 和 `runs/<run-id>/`。最终两轮的完整命令记录在各自的 `build.json`、`host-run.json`、`pg-backend.json` 和 `logs/`。

## 8. 对 G5/G6/G7 的影响

### G5

- W1-C 零 import 同步基线为 GO；W1-R 的 S1/S2/S3/S4/S5 在实验范围内为 GO；S6 在锁定配方下为 GO。S4 已由 Rust/C17 真实构建、运行与跨语言 digest 闭环，W1 总体为 GO。
- 没有创建 `v29/wasm/**`、没有修改冻结 `fiber-core@1.0.0`、没有创建/修改 migration 6/10、没有加载 0006、没有 approval/activation/signoff 工件。
- pgrx 0.19.1/cargo-pgrx 0.19.1 未构建；本 spike 的 PG 同 backend 证据来自 test-only C extension + Rust cdylib，不等于 pgrx 扩展可构建或可安装。G5 架构选择（pgrx vs Python cdylib）仍是未决事项。
- S3 的 PG ERROR 跨 Rust 栈边界未测试（G7 host import 保持关闭）；不能据此宣称 G5 的错误边界已完成。
- `InstancePre` 共享禁令继续有效；S6 结果不自动解除 P1 INV-W2。

### G6

- C17 guest 的源码构建、component 包装和同一 resource surface 调用已跑通；这是 C17 实验路径，不是 G6 语言门槛通过。
- Rust guest 已由 Rust 1.96.0 / `wasm32-wasip2` 从源码构建，`wit-bindgen 0.64.1` 依赖图已 vendored；C17/Rust 相同 30 个 resource case 与完整语义 digest 均通过。没有用 nightly、`wasm32-unknown-unknown` 或预生成 wasm 替代。
- JS/TS 未测试；不把 C17/Rust 结果外推到 JS/TS。
- 本 lane 已提供 target/SDK、guest lock/vendor、toolchain.lock、clean-build 与跨语言 digest 证据，但这仍不等于 G6 language gate 或生产 SDK/ABI 验收。

### G7

- 生产 host import 保持关闭。`pgagent:spike-resource@1.0.0` 是实验 namespace，不是 `fiber-host@1.1.0`，没有 PG credential/raw SQL/DSN/connection/transaction/query capability。
- S3 的 PG 同 backend 结果只证明 synthetic W1 host imports 在 PG backend 内的同步 reentry/borrow/budget/revocation/typed-error/trap-survival；不证明 G7 query boundary、PG ERROR `PG_TRY/PG_CATCH`、`pg_cancel_backend`/statement timeout 分类或 host import 生产化。
- G7 仍需独立实现与验证，且必须保持每次 host 调用按当前 attempt/epoch/generation/expiry/budget 重验。

## 9. 剩余阻塞与下一步

Rust guest target、离线依赖、clean build 与跨语言 digest 不再是 W1-ABI 的阻塞。以下事项仍属于后续范围，不改变本 spike 已实测的 S1–S6 结果：

1. **pgrx 0.19.1 / cargo-pgrx 0.19.1**：当前 `cargo-pgrx 0.20.1` 与 v26 pin 不一致；若要验证推荐 Option A 的 pgrx 扩展构建/安装，需要匹配版本与离线依赖图。本 spike 未尝试 pgrx。
2. **G7 PG ERROR 边界**：在 G7 host import 开放后，用真实 PG 18.4 backend 验证子事务 + `PG_TRY/PG_CATCH` 收口、无 `siglongjmp` 穿过 Wasmtime/Rust 栈帧；本 spike 未测试。
3. **WASI-on 场景**：本 spike 全部 WASI-off；若未来考虑 WASI，需单独验证 per-attempt WASI ctx 隔离。S6 的 GO 只适用于 WASI-off 配方。
4. **Rust guest runtime 范围**：`no_std` bump allocator、`cabi_realloc`、`memcmp` 与 panic 收口只服务固定的小规模 spike case；生产 SDK 仍需独立评估 allocator/OOM/panic、二进制体积、供应链与长期维护，不得把 fixture 直接当作生产 runtime。
5. **ABI/核心决策**：W1 结果不构成 ABI freeze、不自动解除 `InstancePre` 共享禁令、不构成 G5/G6/G7 生产实现完成；仍需要后续设计与技术评审。
6. **`InstancePre` 闭包约束**：生产 linker 必须保持 host function closure zero-capture/不可变；本 spike 的 harness 已满足，但这是实现约束，不是自动保证。

## 10. 安全与证据卫生

- 无凭据、API key、Authorization、原始 prompt、guest memory 写入证据；证据只包含 synthetic 元数据、语义 grant/attempt 身份、状态和摘要。
- Resource index/handle 不进入 evidence/receipt/digest；verify 的 `no_resource_index_keys` 和 `no_index_bearing_error_text` 均通过。跨 instance/store 的原始 handle 只在 host 内存内部传递，不落盘。
- 除明确记录的 Rust `rust-std` target 下载外没有网络访问；没有真实 provider、没有写凭据；Cargo lock/vendor/metadata/build 均在 `--offline` 下执行，正式构建另带 `--locked`。
- PostgreSQL 使用 disposable scratch cluster；`listen_addresses=''`，只走 lane 内 Unix socket；无 DSN/密码写入证据。
- 没有创建 owner signoff、activation record、审批层、authorization digest 或类似工件；没有 commit/push。
- 没有修改写集之外的文件；未修改 `_shared/`、`_integration/`、`v29/wasm/**`、`v29/migrations.py`、`v29/contracts/**`、`v29/cordis/**`、`v29/exec/**`、`v29/runtime/**`、`v29/tests/**`、`v26/**`、`docs/designs/v29-g0/**`、`docs/reviews/v29-g0-reference-freeze.md`、`uv.lock` 或其它 lane。

## 11. 判定

**总体判定：GO。**

- W1-C：**GO**（零 import 同步 fresh execution 基线）。
- W1-R：**GO**（S1/S2/S3/S4/S5 全部通过；Rust/C17 各 30/30 S4 case，完整 canonical resource digest 相同）。
- W1-P：**GO**（S6 在锁定 wasmtime 44.0.0 / WASI-off 配方下无 attempt 可变状态；共享禁令不变）。
- 两轮最终 clean reproduction（run-12/run-13）均为 matrix 43/43 pass、verify 53/53 pass、overall GO。
- 不开启 W1 ABI 变更包；不解除 `InstancePre` 共享禁令；不宣称 G5/G6/G7 生产实现完成。S4 工具链与跨语言证据已补齐，后续生产采用仍需按各自范围独立设计与评审。
