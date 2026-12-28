# V29 G6-0 baseline audit（2026-12-28）

**状态：** G6-0 基线审计；不是 G6 gate PASS，不是实现代码，不是 production activation，也不是 G5H-R2 的新验收。
**仓库：** `/Users/wxl/Projects/pg-agent`
**实际基线：** `b1f63b71109324407304b884832416cab2990860`（`main`，`origin/main` 同点）
**R2 被接受候选：** `2c56513238eede2561b0c08015cf149c56fcdf2e`
**配套计划：** [`docs/plans/v29-g6-deep-plan-2026-12-28.md`](../plans/v29-g6-deep-plan-2026-12-28.md)

**G6-0 判定：** 审计与 deep plan 已完成。
**G6 正式实施判定：** **NOT READY / BLOCKED**；G6-1 必须先关闭本文 §8 的阻塞项、固化 G6 scope decision，之后才能开始正式语言树实现；G6-0 本身不关闭这些阻塞项。

---

## 0. 结论摘要

| 项 | 审计结论 |
|---|---|
| Git 基线 | 实际 HEAD `b1f63b71`；R2 PASS 的候选是 `2c565132`。`b1f63b71` 只记录 R2 PASS，并修正文档与 `probe=25` 输出，不改变 R2 运行时行为。 |
| 工作区 | tracked worktree 与 index 干净；存在未跟踪的 `.egm/` 与 4 个并行文档，不属于 G6-0 写域。 |
| G5H profile | 当前精确为 `1–5, 7–24`（6 deferred），unknown probe **25**。G6 测试必须用 `g5h`，不得用 `g5`/`g8s` 冒充。 |
| 引擎 | 当前 `runtime_manifest` 是 Wasmtime `52.0.1`，`engine_fingerprint=92f0f5dc…`；不是旧 preflight 的 `44.0.0`。 |
| Parser | 仍有未关闭的 `parser-v2` 临时状态：admission resolver 0.263 代，而 Wasmtime 52 内部是 0.264 代。engine policy 明确要求 G6 正式证据前关闭；当前未关闭。 |
| Guest 合同 | G6 guest 必须消费/产生 `v29-harness-envelope-v1` 的 canonical CBOR request/response；**不是**裸 `step(bytes)`，也不是把 `preflight-step-v1` 的 `input || ":g6"` 当作 G6 guest。 |
| live 路径 | G6 live 证据必须走 `RuntimeWorker(harness_opt_in=True)` + T1/T2，使用真实 `g5h`、真实 G5；direct `execute_step` 不得冒充 G6 live gate。 |
| 语言资产 | 已有 `v29/wasm/languages/moonbit/**`（H5b/H5c 落地，raw preflight guest）；已有 8 条 C17/Rust/MoonBit `harness_dispatch` fixture lane；C17、Rust、JS 正式语言树均不存在。MoonBit 现有树也还不是 envelope-v1 guest。 |
| Fixture 资产 | `harness_dispatch` 是 **测试 fixture**，不是正式语言树：8 lane 的 guest 都返回固定响应或固定错误，不解析真实 Harness request；它证明 Host/G5 路径与故障分支，不证明语言能解析 envelope。 |
| JS/TS jco | 当前 S1 合同下 **NO-GO**；S3 process/deferred 下为 **INCONCLUSIVE / 未评估**。Wasmtime 52 只解除部分引擎层问题，未解除 component 字节、envelope 字节、table（StarlingMonkey）与 clean-build 确定性阻塞。不得用 C/C++ 或 C++20 冒充 JS/TS。 |
| G6-1..G6-4 | 详细阶段、gate 谓词、写域、证据要求见配套 deep plan；本文 §7 给出旧 preflight 复用/重写结论。 |

---

## 1. 基线、R2 接受关系与证据

### 1.1 执行的只读基线检查

| 检查 | 结果 |
|---|---|
| `git rev-parse HEAD` | `b1f63b71109324407304b884832416cab2990860` |
| `git rev-parse origin/main` | 同 HEAD |
| `git status --short` | tracked 无改动；未跟踪 `.egm/`、`docs/plans/v29-g8-copilotkit-frontend-research-2026-12-26.md`、`docs/plans/v29-g8-durable-run-streams-deep-plan-2026-12-26.md`、`docs/plans/v29-hatchet-streaming-research-2026-12-26.md`、`docs/reviews/v29-h5-moonbit-reclassification-draft-2026-12-27.md` |
| `git diff --quiet` | exit 0，tracked worktree 干净 |
| `git diff --cached --quiet` | exit 0，index 干净 |
| `git diff --check` | exit 0 |
| `uv run --frozen python v29/tests/fixtures/harness_dispatch/build.py --verify-only` | exit 0；8 lane 的 `source_digest` 全部匹配锁定值 |
| `uv run --frozen python v29/tests/test_harness_dispatch_fixtures.py` | exit 0；`PASS: 246 cases`（不调用编译器、不打开数据库） |

> 本 G6-0 未运行 PostgreSQL live gate、未执行 migration、未构建 host extension、未调用真实 provider、未启用 production。上面的 fixture gate 只是静态资产/边界检查，不是 G6 live 证据。

### 1.2 必读文件基线摘要

| 文件 | SHA-256（本次只读快照） |
|---|---|
| `docs/reviews/v29-g5h-r2-conformance.md` | `869f9e863825d917ec5d6dc56bd22a8dd1fb7397bf3d42e341c31e4e3964bba6` |
| `docs/reviews/v29-g5h-r2-pass-evidence.md` | `ca0d41d5c14aaa22e17a5b242bcd2c89ae35401d170ddc0fd63db7089dc4542c` |
| `docs/reviews/v29-g5h-r2-07-residual-ledger.md` | `bcc417c5d718eef6817fb86a02994a92b2ad5cbddc908461cd8c32cd802e3bf5` |
| `docs/designs/v29-cordis-harness-contract-2026-12-26.md` | `1149aa8f27f568823e3d0939167cb39c10a41cdcc6be7ef46fa1dbececd6a4d1` |
| `docs/designs/v29-g5h-g8s-interface-addendum-2026-12-27.md` | `9c866b83cc94620e1fe62cc9fed3f69e0843e5eb17505932c668fdb6594aaeb8` |
| `docs/plans/v29-g6-preflight-subagent-tasks-2026-12-26.md` | `c1d95f91996acb1ab230808ac80ad0c0595541f37f23e5b233487b8aafd00fd2` |
| `docs/designs/v29-multilang-cordis-agent-2026-12-09.md` | `9ab7edc6a0495bb0feffb1adbe79edb0f1671cdc4cede7ce07d917c0b2dbba3f` |
| `v29/tests/fixtures/harness_dispatch/build.py` | `7c6a1d843b80f88733ea4b11a93bfb559b3d1d8c5ff6c65306b04ae3c8b043b4` |
| `v29/tests/fixtures/harness_dispatch/manifest.json` | `9d72ee339b9e963464062f5281397b4aac2b03e7f5648a02eafd0391f88be92d` |

### 1.3 R2 接受候选与 HEAD 的关系

- `docs/reviews/v29-g5h-r2-conformance.md:3` 写明：**R2 PASS ACCEPTED at `2c565132`**。
- `docs/reviews/v29-g5h-r2-pass-evidence.md` 记录 candidate `2c565132`，并记录 Oracle re-review `ACCEPT FULL R2 PASS at 2c565132`。
- 实际 HEAD `b1f63b71` 是 **记录提交**，位于 `2c565132` 之后一个提交。它修改：
  - R2 三份文档的最终状态/计数；
  - `v29/migrations.py` 中 `g8s` / `g5h` accept 成功输出里的 `probe=24` → `probe=25` 文案。
- 因此：
  - 当前 HEAD 可以引用 R2 PASS 的历史候选，不应把 `b1f63b71` 误写成 R2 的测试候选。
  - R2 PASS 证据仍以 `2c565132` 为准；HEAD 的 probe 文案修正与文档记录不构成新的 R2 回归证据。
  - 当前 `v29/migrations.py` 自 `2c565132` 之后只有这两处打印值变化，没有新增 migration 或运行时行为变化。

**文档漂移（需记录，不应静默覆盖历史证据）：**

1. `docs/reviews/v29-g5h-r2-conformance.md:51` 仍写 `"No production activation, no H1–H4 closure, no R2 PASS."`，与本文件第 3 行的 `R2 PASS ACCEPTED` 冲突。这是遗留在 R2-A 口径的句子，不能作为当前 R2 结论。
2. `docs/reviews/v29-g5h-r2-08-oracle-review-final.md` 是旧候选 `8baf8116` 的 REJECT 记录，不是 `2c565132` 的最终 review；它保留为历史证据正确，但不能被引用为当前 R2 失败。
3. `docs/reviews/v29-g5h-conformance-matrix.md` 仍写 H0 口径 `S1 = C17 + Rust；MoonBit NO-GO`，而当前 HC §13.2 与 H5c 已接受 `C17 + Rust + MoonBit`（MoonBit 条件准入）。该矩阵需要以追加更正/新 G6 文档记录，而不是用旧行冒充当前语言集。

G6-0 不改这三份历史文档；G6-1 必须在 G6 deviation ledger/scope decision 中明确引用和更正，避免 G6 gate 声称与当前合同不一致。

---

## 2. G5H profile、migration 与 production 状态

### 2.1 profile 事实

`v29/migrations.py:252` 定义：

```python
G5H_REQUIRED_VERSIONS = tuple(sorted(set(G8S_REQUIRED_VERSIONS) | {18, 19, 20, 21, 22, 23, 24}))
```

当前 `g5h` 的精确集合是：

```text
1, 2, 3, 4, 5, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24
```

- version **6** 始终 deferred，不能补注册；
- unknown probe 是 **25**；`g5h_accept=pass ... probe=25` 的输出在 `v29/migrations.py:10821`；
- 旧 preflight 的 `g5`/版本 `1–16`、`g8s`/`1–17`、`g5h`/`1–21` 都不是当前 G6 基线；
- G6 测试必须使用当前 `g5h` profile，不能用 `g5` 或 `g8s` 代替；
- 若 G6-1 新增 additive migration（例如 `parser-v2`），必须显式把 `g5h` profile、probe、guard、tests 一起更新，不能只写一个新 SQL 文件而不进入 profile。

### 2.2 未激活 production

- 当前代码没有 production activation 入口/授权；G6-0 未执行 activation。
- 不得写共享 `pgembed` prefix；不得以 G6 测试为由安装 extension 到 production/shared prefix。
- 不得修改冻结 SQL/control/manifest；需要 schema 变化时只允许 additive migration，并保留旧版本历史行。

---

## 3. 引擎、parser 与 G5 contract 基线

### 3.1 当前引擎坐标

`v29/wasm/pgagent_wasm/runtime_manifest.json` 当前为：

| 项 | 值 |
|---|---|
| engine | Wasmtime **52.0.1** |
| engine_fingerprint | `92f0f5dc433c1a6ab688fcce4f474208c5af692276269b95c0d1d2abf64dc5a5` |
| compiler options digest | `2cef3cf6ed34cd0d1f3c85b0a2b0936e1eec29692faa72d3e2cce905dcd9a92f` |
| resolver digest | `d8e1fdacc7ef46401ec6429c92831455ace997fee8bd9f0b0d392bbefd304dbb` |
| parser coordinate | `wasmparser-0.263.0+wit-parser-0.263.0+wasm-tools-1.263.0` |

G6 必须以 **52.0.1 当前坐标**取证，不得沿用旧 preflight 的 Wasmtime 44.0.0 证据冒充当前引擎结果。`docs/designs/v29-engine-version-policy-2026-12-27.md` 明确把 engine-v2 放在 G6 正式实施之前，并要求 `parser-v2` 紧随其后、在 G6 前关闭混合 parser 代际。

### 3.2 parser-v2 未关闭

- `runtime_manifest` 的 admission resolver 仍是 0.263 代；
- Wasmtime 52.0.1 内部使用 `wasmparser 0.264.0` / `wit-parser 0.264.0` 一代；
- `docs/reviews/v29-g5-deviation-ledger.md` 中 `D-ENG2-03/D-ENG2-04` 记录了混合代际与 0.263 对 import-only component 的 panic 风险；
- `docs/designs/v29-engine-version-policy-2026-12-27.md` 要求 `parser-v2`（resolver 升 0.264、matching `wasm-tools` 版本、additive migration）在 G6 正式证据前完成；当前 catalog max 是 24，因此下一个可用 additive version 是 **25**（若确定实施），probe 将随真实注册迁到 26。

**结论：** 这是 G6-1 的入口阻塞，不是 G6-0 可以静默跳过的事项。若在 parser-v2 未关闭时产出 G6 正式证据，必须明确标注为混合代际证据，且不能作为 G6 PASS。

### 3.3 G5 资源上限（G6 不得放宽）

来自 `runtime_manifest.json`，与 HC §13.1 一致：

| 项 | 上限 |
|---|---:|
| component bytes | 65,536 |
| memory | 16,777,216 B |
| table | 1,024 elements |
| fuel | 1,000,000,000 |
| input/output/serialization | 1,048,576 B 各层上限 |
| depth | 1 |
| imports | 0 |
| WASI / guest async | 关闭 |
| fresh Store/Instance | 每次调用 |

G6 的 guest 不能通过放宽这些上限、开启 WASI、增加 host import 或换用 sidecar 来绕过问题；需要放宽时只能形成架构/用户决策，G6 不自行修改。

---

## 4. 语言树与 Harness fixture 资产清点

### 4.1 正式语言树

| 路径 | 现状 |
|---|---|
| `v29/wasm/languages/moonbit/**` | **存在**。H5b/H5c 落地；包含 `build.sh`、`toolchain.lock`、`guest/**`、`patches/0001-cabi-allocator.patch`、`patches/0002-cabi-post-step.patch`、`recheck.sh`。当前 `guest/impl/impl.mbt` 实现的是 **preflight-step-v1** `input || ":g6"`，不是 envelope-v1 guest。 |
| `v29/wasm/languages/c17/**` | **不存在**。旧 preflight 只有 scratch 构建配方，没有正式语言树。 |
| `v29/wasm/languages/rust/**` | **不存在**。旧 preflight 只有 scratch 构建配方；当前 `harness_dispatch` 里的 Rust crate 是 test-only fixture。 |
| `v29/wasm/languages/js/**` | **不存在**。旧 preflight 只有 JS/TS feasibility spike；该路线当前 S1 判定 NO-GO。 |

MoonBit 现有树的证据边界：

- `v29/wasm/languages/moonbit/README.md` 记录 component 10,828 B、core 10,521 B、H5b 两轮 digest、`cabi_post_step` 必需与 H5b patch 固化条件；
- 它证明的是 H5c 的 raw preflight guest 已落地且可构建，不证明 envelope-v1 guest 已实现；
- G6 若要复用该树，必须保留 H5c 历史文件/证据，新增 envelope guest 模式或目录，不能重写 H5c 已发布文件来假装 G6 证据。

### 4.2 Harness fixture lanes

`v29/tests/fixtures/harness_dispatch/manifest.json` 当前为 schema `v29-r1-fix-02-harness-dispatch-fixtures-v1`，`closes="R1-18"`，共 8 条 lane：

| lane_id | language | scenario |
|---|---|---|
| `c17-normal` | c17 | normal |
| `c17-invalid_response` | c17 | invalid_response |
| `c17-trap` | c17 | trap |
| `c17-denied` | c17 | denied |
| `c17-timeout` | c17 | timeout |
| `c17-unknown` | c17 | unknown |
| `rust-normal` | rust | normal |
| `moonbit-normal` | moonbit | normal |

关键限制：

1. **不是正式语言树。** 它们位于 `v29/tests/fixtures/**`，是 R1-18 的受控测试 lane；`build.py` 只支持 c17/rust/moonbit，没有 js。
2. **不解析真实 Harness request。** 例如 `c17/src/normal.c`、`rust/src/lib.rs`、`moonbit/impl.mbt` 都是固定返回 canonical `harness-response-v1` 字节；`step` 对 `input` 直接 `ignore`/不使用。因此它们能证明 Host 的 response 解码、G5 执行、重放和故障分支，不能证明 C17/Rust/MoonBit 能解析 `v29-harness-envelope-v1` request。
3. **没有 JS/TS lane。** 8 lane 中没有 JavaScript/TypeScript；`build.py` 没有 js builder。
4. **test-only 产物不提交。** wasm/cwasm/dylib/target/cargo cache 只写到 ignored 证据目录；当前 fixture gate 已验证无生成二进制入库。
5. 现有 R2 smoke 可以在 `RuntimeWorker(harness_opt_in=True)` + T1/T2 路径使用这些 lane（见 `v29/tests/test_harness_runtime_smoke_live.py:129` 等），但 G6 正式 live gate 不能把固定响应 fixture 当作正式 envelope-v1 guest 证据。

### 4.3 当前缺失的 G6 正式工件

以下路径当前均不存在（G6-0 只读确认）：

- `v29/wasm/vectors/**`（G6 golden / ABI-negative 正式 corpus）；
- `v29/tests/test_multilang.py`（G6 正式多语言 gate）；
- `docs/reviews/v29-g6-conformance-matrix.md`、`docs/reviews/v29-g6-deviation-ledger.md`；
- `v29/wasm/languages/c17/**`、`v29/wasm/languages/rust/**`、`v29/wasm/languages/js/**`。

旧 preflight 的 C17/Rust/JS/vectors 报告与 scratch 材料仍可作方法参考，但**不能直接当作 G6 gate 证据**：它们用的是 `preflight-step-v1`/裸 step、旧引擎 44（部分）以及 preflight 时的 G5 链，不是当前 `v29-harness-envelope-v1` + `g5h` + RuntimeWorker opt-in + T1/T2 的 G6 合同。

---

## 5. G6 guest 合同与 live 路径审计

### 5.1 正确的合同边界

HC §4/§5 冻结的四层边界：

```text
Cordis claim + frozen context
  → Host 构造 Harness request CBOR（L2, v29-harness-envelope-v1）
  → 作为 G5 native envelope.input 的 bytes
  → pgagent_wasm.execute_step
  → G5 public result JSON bytea
  → 提取 guest output bytes
  → Harness response CBOR（L2）
  → Host 业务/身份/预算校验
  → ExecutionResult
  → Cordis authority settlement + Harness event
```

因此：

- guest 的 `step(input)` 收到的是 **完整 canonical Harness request CBOR**（L2 文档作为 L3-W 的 `input` 字段），不是裸业务 bytes；
- guest 必须返回 canonical `v29-harness-envelope-v1` response CBOR（`v`、`disposition`、条件字段 `output`/`error`/`state`/`usage`/`inverse_hint`），而不是裸 step output；
- G5 native envelope（`admission_id / budget / build_id / input / logical_artifact_id / v` 等）是 **L3-W 独立合同**，不能与 L2 混用；
- G5 public result 是 JSON wrapper，Host 提取 guest output 后再解码 response；不能用 G5 receipt 推导 Cordis settlement；
- guest 不得自报 principal/claim/attempt/fence/producer/stream 身份；这些只由 Host 权威上下文构造；
- `assoc` 字段只是 Host 生成的摘要，不构成授权；guest 不接触 claim token。

### 5.2 G6 guest 必须实现的 envelope 语义

G6 正式语言树要补的正是当前 fixture 不具备的部分：

1. 接收 canonical `v29-harness-envelope-v1` request；
2. 按 `v29-cbor-profile-v1` 解码：definite-length、最短整数、无重复键、无未知字段、无 trailing bytes、严格 UTF-8、map key ordering、版本 `v=1`；
3. 解析 `harness`、`assoc`、`call`、可选 `state`、`expect`；
4. 至少对 G6 基线 `dispatch` 语义产生相同规范化结果；guest 必须能使用 `call.input`，而不是像 fixture 一样忽略输入；
5. 输出 canonical response，按 disposition 闭集构造 `ok/error/refused/unknown` 与允许字段，不能携带 Host 权威错误码；
6. 可以拒绝当前不支持的操作，但必须使用合同允许的 guest error code；不能把 Host admission 错误伪装成 guest response；
7. 每次调用 fresh Store/Instance，zero import，WASI off，不依赖 Node/Python sidecar/host import。

> 具体 G6 测试业务语义和向量由 G6-1 固化；本审计只锁定合同边界，不把 `preflight-step-v1` 的 `input || ":g6"` 误写成 G6 正式 guest 语义。

### 5.3 live gate 的强制路径

R2 已经把正确路径打通，并有 `g5h` 上的真实证据：

- `v29/tests/test_harness_runtime_smoke_live.py` 使用 `RuntimeWorker(..., harness_opt_in=True).drive(run_id)`；
- 该测试经 `CordisSqlDriver`、`HarnessRuntimeComposition`、`PerAttemptHarnessGateway`、`RoutingGateway` 和 T1/T2，真实走 `pgagent_wasm.execute_step` 与 Cordis settlement；
- 当前 R2 smoke 的 C17/Rust/MoonBit 证据使用的是 8 条 fixture lane 中的 normal 等固定响应 lane，不能直接替代 G6 正式 envelope guest。

G6 证据要求：

- 必须调用 `RuntimeWorker(harness_opt_in=True)`，并证明 T1（prepared）与 T2（execute + settle + terminal）真实发生；
- 必须用 `g5h` profile（或 G6-1 显式升级后的 `g5h` profile），不能退回 `g5`/`g8s`；
- 必须真实 PostgreSQL 18.4 + 真实 G5 executor + 真实 Cordis driver；
- 必须记录 `driver.settle=0`/`withheld` 规则、单次 `execute_step`、receipt 增量 1、attempt/replay、无第二次 settlement；
- direct `execute_step` 只能作为**辅助组件探针/负例诊断**，不能作为 G6 live 验收证据；也不得绕过 T1/T2 直接写 receipt/事件。

### 5.4 当前公开面风险

旧 preflight 记录过以下未关闭风险，G6 仍需处理或明确收窄：

- public `execute_step` 对 pre-guest refusal 可能统一显示 `executor_unwired`；G6 只能使用受控 native diagnostic/证据区分，不得虚构 native reason；
- G5 UTF-16 string encoding gap（resolver 接受非 canonical encoding）需要在 G6 向量中明确；不得把“accepted surface”当成 canonical encoding 已被证明；
- 1 MiB G5 native envelope overhead 与 1 MiB Harness request/response 上限的交互必须逐层检查；direct G5 通过不等于 public G5 通过；
- G5 无公开 build/attestation producer API，G6 正式 pipeline 若需要生产 producer 合同，必须在 G6-1 明确是复用既有受控 SQL 路径还是新增 additive 能力；不得把测试 direct SQL harness 伪装成生产 API。

---

## 6. JS/TS jco 判定与未解风险

### 6.1 G6-0 判定

| 范围 | Verdict | 依据 |
|---|---|---|
| **S1 / G6 当前合同**（Wasmtime 52.0.1、zero-import、component ≤65,536 B、G5 六项 budget、WASI off、`v29-harness-envelope-v1`） | **NO-GO** | 旧 preflight JS/TS spike 已在真实工具链上构建出 JS 与 TS component，但最小 QuickJS `--opt-size --sync` declared component 为 **973,588 B**（65,536 的 **14.856×**）；最小 admission envelope 为 **1,298,753 B**（1,048,576 的 **1.239×**）；6/6 变体两轮 clean build 字节/digest 不一致；StarlingMonkey 初始 table 7,712 > 1,024，Wasmtime 44 还有 validator/调用问题。Wasmtime 52 只解除部分引擎层问题，不解除尺寸/envelope/determinism；当前 G6 还要求 envelope-v1 guest，不能拿裸 step spike 代替。 |
| **S3 process / deferred** | **INCONCLUSIVE / 未评估** | 当前 HC §13.2/计划将 JS/TS 放入 S3/后续逐个准入；H4 process profile 的 descriptor/映射、真实 V25 owner→process round trip 是另一里程碑。G6-0 不为 S3 发 GO。 |
| **用 C/C++/C++20 代替 JS/TS** | **禁止** | 用户硬约束与主设计 §6.5/§13.1 明确禁止；C/C++ 同属 LLVM 家族，不能证明独立非 LLVM 生态。 |

### 6.2 结论的含义

- 如果 G6 仍按原始主设计 §6.5/§13/§16 的 **C17 + Rust + JS/TS 最小集**验收，则当前 **G6 不可能 PASS**；JS/TS 是硬 NO-GO，除非先做架构变更（component/envelope/table 上限、Wasmtime 52 坐标、确定性 componentization）并重新取证。
- 如果按 2026-12-27 用户裁决后的 **S1 = C17 + Rust + MoonBit（条件）** 以及 JS/TS 走 S3/deferred 的口径验收，则 JS/TS 的 NO-GO 不阻塞该 S1 口径，但 G6 最终结论必须明确它**不满足原始 G6 三语言最小集**；“G6 PASS”不能扩展成“原始设计 G6 完成”。
- 不论采用哪个口径，G6-3 必须留下 `docs/reviews/v29-g6-js-ts-verdict.md` 的正式 verdict 记录；不得创建假 JS 语言树、不得用 C/C++ 代替、不得静默删去该语言。

---

## 7. 旧 G6 preflight 任务：可复用与必须重写

旧任务书 [`docs/plans/v29-g6-preflight-subagent-tasks-2026-12-26.md`](../plans/v29-g6-preflight-subagent-tasks-2026-12-26.md) 的基线是 `2e1b2da1`，合同是 `preflight-step-v1`/raw step，不是当前 G6 合同。其报告与 scratch 只能作为方法/风险输入。

| 旧任务 | 结论是否可复用 | 必须重写的部分 |
|---|---|---|
| **G6-P0-A — JS/TS jco** | **Verdict 记录可复用：S1 NO-GO**；工具链表、最小尺寸/envelope 数据、jco/QuickJS 路线失败原因是有效历史证据。 | 任务卡必须改写为 G6-3 的 **verdict/scope decision**，不是正式 JS 语言树实施；需在 G6-1 记录 S1 范围决定，在 G6-3 给出当前口径 verdict。若未来改架构，必须在新的变更决策下重跑，不得直接复用 44/裸 step 结果当 GO。 |
| **G6-P0-B — G5 packaging** | 方法、pinned SQL vs generated SQL 差异分析、canonical artifact 建议可复用；报告明确差异不是 ABI 变化。 | 改用当前 HEAD 的 engine 52、`g5h` profile 与当前 `ensure_g5_executor_package()` 路径重新验证 clean-clone staging；不能用旧 1–16 证据证明 G6 基线。当前代码中 `_package_ready()` 仍要求 generated SQL 与 pinned SQL digest 相同（`v29/tests/test_g5_executor_registry.py:61-80`），该 clean-clone 阻塞仍待 G6-1 处理。 |
| **G6-P0-C — C17** | C17 freestanding wasm 构建配方、`wasm-tools` embed/new 方法、旧 ABI-negative 经验可复用。 | 必须新建正式 `v29/wasm/languages/c17/**`，把 guest 从 `preflight-step-v1` 重写为 envelope-v1 request/response guest；live 证据必须换成 `RuntimeWorker(harness_opt_in=True)` + T1/T2 + `g5h` + Wasmtime 52；旧 scratch 证据不能直接当 G6 gate。 |
| **G6-P0-D — Rust** | “独立 guest 工具链、离线构建、两轮 clean build”的方法可复用；当前 fixture 的零依赖 `#![no_std]` + `wasm32-unknown-unknown` + `wasm-tools` 也证明了最小路线可行。 | 必须新建正式 `v29/wasm/languages/rust/**`，固定正式 guest toolchain（旧 fixture 用 nightly 1.102.0，旧 preflight 用 Rust 1.96.0 + `wit-bindgen`，两者都不是当前正式树）；重写为 envelope-v1 guest；同样的 RuntimeWorker/T1/T2/`g5h` live 证据。 |
| **G6-P0-E — vectors** | golden/ABI-negative 的分类方法、16 golden + 54 negative + 2 control 的覆盖思路可复用。 | 必须重新生成/迁移到正式 `v29/wasm/vectors/**`，把 **Harness request/response envelope-v1**、guest envelope 解码、当前 engine 52、`g5h`、RuntimeWorker/T1/T2 边界纳入；旧 `preflight-step-v1` 向量不能直接当 G6 正式 gate。 |
| **G6-INT — 主代理整合** | 仅“汇总报告 + 核对写集/证据”的流程可复用。 | 由 G6-0 审计/deep plan 和 G6-4 closeout 取代；不能再以“所有 P0 GO”作为 G6 结论，因为 JS/TS 是 NO-GO 且旧证据不是当前合同。 |

**补充：MoonBit 资产不是旧 preflight 的 P0 任务，但必须在 G6 处理：**

- 可复用的是 `v29/wasm/languages/moonbit/**` 的 H5b/H5c 构建合同、patch 固化、`cabi_post_step`、toolchain lock、两轮 digest 和真实 G5/H5 证据；
- 必须重写的是 guest 语义：当前 `guest/impl/impl.mbt` 返回 `input || ":g6"`，是 preflight，不是 envelope-v1 guest；G6-3 需新增 envelope guest 模式，且不覆盖 H5c 历史证据。

---

## 8. G6 readiness 阻塞项

按严重度列出；G6-1 必须逐项关闭或明确 scope decision：

1. **parser-v2 未关闭（硬阻塞）**：resolver 0.263 vs engine 52 内部 0.264；engine policy 要求 G6 前关闭。若 G6 正式证据建立在混合代际上，只能标候选/INCOMPLETE。
2. **G6 scope 权威冲突（硬阻塞）**：原始主设计 G6 最小集为 C17+Rust+JS/TS；当前 HC §13.2/HL/计划为 C17+Rust+MoonBit，JS/TS S3/deferred。G6-1 必须固化选择；按原始最小集则 JS/TS NO-GO 阻塞 G6。
3. **C17/Rust 正式语言树缺失（硬阻塞）**：只有 test-only fixture；正式树、toolchain lock、build script、envelope guest 都未落地。
4. **C17/Rust/MoonBit 都没有 envelope-v1 正式 guest 证据（硬阻塞）**：fixture 固定响应、MoonBit 现有树是 preflight；没有语言证明能解析真实 Harness request。
5. **G6 正式 vectors / gate / matrix / ledger 未落地**：旧 scratch 不能直接转正；缺少 envelope-v1 golden/ABI-negative 与 RuntimeWorker live gate。
6. **packaging staging 未闭合**：pinned SQL vs generated SQL 的 clean-clone 路径仍是旧 preflight 的未解决项；当前测试代码仍要求在 package 缺失时重建 generated SQL 并匹配 pinned digest。
7. **旧 preflight 的引擎/合同口径过期**：旧 C17/Rust/JS 证据部分基于 44.0.0/raw step，不是 52.0.1 + envelope-v1 + `g5h`；不能作为 G6 PASS。
8. **公开面/边界风险未纳入正式 corpus**：UTF-16 string-encoding gap、G5 public reason masking、1 MiB G5 native envelope 与 1 MiB L2 文档边界、build/attestation producer 合同。
9. **文档漂移**：R2 conformance 的 “no R2 PASS” 残留、G5H conformance matrix 的 S1 口径过期；需在 G6-1 以追加更正记录，不覆盖历史证据。

**在以上 1–4、6 未关闭前，G6-1 不应开始实现正式语言树，也不应声称 G6 已开启为 PASS 候选。**

---

## 9. G6-0 结论与下一步

- **G6-0 完成：** 本审计 + `docs/plans/v29-g6-deep-plan-2026-12-28.md`。
- **不是 G6 PASS：** 未运行 G6 live gate，未创建语言树/向量/迁移，未启用 production。
- **立即可做：** 按 deep plan 的 G6-1 关闭 parser-v2、packaging staging、scope decision、正式 guest 合同与 vectors；不要在 G6-1 之前创建 C17/Rust 正式树或把 JS/TS 写进正式树。
- **JS/TS：** 当前 S1 口径 NO-GO；S3/deferred INCONCLUSIVE；不得用 C/C++ 冒充。
- **G6 测试语言集纪律：** 用 `v29-harness-envelope-v1`，用 `RuntimeWorker(harness_opt_in=True)` + T1/T2，用当前 `g5h` profile（当前 `1–5,7–24`、probe 25）；若 G6-1 增加 additive migration，测试 profile/probe 必须随之显式更新。
