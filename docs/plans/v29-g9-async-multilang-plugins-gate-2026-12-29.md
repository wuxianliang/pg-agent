# V29 G9：异步多语言插件 Gate 定义（WASI 0.3）

**日期：** 2026-12-29
**状态：** **Gate 定义候选，未实施，未运行任何 gate，不构成生产批准。**
**用户裁决（2026-12-29）：** 新增 G9；G7 保持同步不变；G7-X 并入 G9；异步以 **WASI 0.3** 为 ABI 形状来源；语言范围 C17 + Rust + MoonBit；wasm body + process/external 经 V25。
**基线：** `main` / `95678b93`（G7-2 已交付，G7-3/4/5 未做）。
**上游依据：**

- `docs/investigations/v29-wasi03-multilang-harness-research-2026-12-26.md`（下称「WASI 0.3 研究」）：明确要求单开 gate，不得塞进 G5/G6/G7。
- `docs/plans/v29-g7-sync-host-import-deep-plan-2026-12-28.md` §6.2、§9.3、§10：同步 G7 的边界、G7-X 的独立边界、post-commit 新 attempt 的归属。
- `docs/designs/v29-multilang-cordis-agent-2026-12-09.md` §6.1、§7、§13、§16：world/ABI、host import、完成定义。
- `docs/plans/v29-cordis-harness-plan-2026-12-26.md` §4：「异步调度、取消、结算统一归 Cordis；S1/S2 guest 不暴露 async」——G9 正式改写这一条，但只在新 world/profile 内生效。

---

## 0. 一句话定义

**异步多语言插件**：以 C17、Rust 或 MoonBit 构建、通过 `pgagent:fiber-async@1.0.0` world 准入的 wasm component；它可以用 WASI 0.3 形状的 `async func` / `future<T>` / `stream<T>` 在**同一 backend、同一事务**内异步调用另一个同类插件；当目标需要跨事务（process/provider/external）时，它必须**结束当前 step、提交、由新 attempt 以新 guest 实例继续**，而不是持有挂起的 guest 栈。

> 核心裁决：**WASI 0.3 提供异步 ABI 形状，不提供持久化。** 跨事务续接是 Cordis/V25 的 durable continuation，不是保存的 wasm 栈。

---

## 1. 三层模型（规范性）

| 层 | 名称 | 边界 | 持久性 | 归属 |
|---|---|---|---|---|
| **L1** | guest async（WASI 0.3 形状） | guest ↔ host，一次 step / 一个 backend 事务内 | 无（不持久化 task/waitable/stream 状态） | G9 native executor |
| **L2** | Cordis 异步调度 | activation / invoke / settlement / cancel 的排队与结算 | Cordis events / attempt / debt | G9 + G2/G5H 既有权威 |
| **L3** | 跨事务续接 | 父 step 提交 → 新 attempt 继续 | `ExternalObligation` + 显式 lineage | G9 消费 V25（B3/B5/B7/C2）与 G7-X 输入 |

### 1.1 不可协商规则

- **NR-1（无持久栈）：** L3 不得实现为挂起的 wasm 栈、保存的 `Store`/`Instance` 或跨请求 task。每次续接都是 fresh Store/Instance、新 `step_execution_id`、新 attempt，父 lineage 显式记录。
- **NR-2（async 不是安全边界）：** `async func`/`future`/`stream` 只解决调度与通信形状；capability、RLS、预算、撤销、G3/G4 身份绑定仍由 G7+ authority 层提供。
- **NR-3（不跨事务等待）：** L1 的 suspension 不得跨越 PostgreSQL commit；任何需要等待外部结果的操作必须在提交前返回 `external_target_requires_commit` 并走 L3。
- **NR-4（旧 world 不动）：** `fiber-core@1.0.0` 与 `fiber-host@1.1.0` 的 expected.wit、合同、manifest、admission、resolver 与 G5/G6/G7 证据保持原字节；async 是新 world + 新 profile。
- **NR-5（同一 attempt 不伪造）：** L1 内的嵌套 async 调用不创建新的 Cordis effect/attempt；只有 L3 的 post-commit 续接才创建新 attempt。

---

## 2. Gate 通过谓词（G9-PASS = 以下全部成立）

| ID | 谓词 | 最低证据 |
|---|---|---|
| **P1 World/admission** | `pgagent:fiber-async@1.0.0` 注册 exact expected.wit / surface digest / profile `v29-wasm-async-admission-profile-v1`；未知/额外 import、错版本、WASI 未声明、async 函数放错 world 全部拒绝；core/host/async 三 world 交叉拒绝 | static + live admission 负例；零 guest 计数 |
| **P2 Engine** | 锁定支持 `component-model-async` 的 wasmtime（当前 52.0.1 已含该 feature）与新 resolver/admission profile；**冻结 core resolver 字节不变**，否则建立新 engine profile 并按 A3 级重跑 G5 再资格化 | 两轮 clean build；resolver/core digest 对照；engine fingerprint 记录 |
| **P3 语言集** | C17、Rust、MoonBit 各自产出真实 async component（非 core/host 冒充）；每语言 toolchain lock、两轮 clean build 字节一致 | 三语言 artifact digest；`build.json` |
| **P4 L1 语义** | async step/invoke/query、`future<T>` 与 `stream<T>` 往返、取消、背压、错误传播、预算记账、每 step fresh instance、无跨 step 状态 | 真实后端 live；超限/取消/背压负例 |
| **P5 L2 调度** | attempt 身份不变；settlement 恰好一次；cancel/unknown/debt 可恢复；无重复 effect | Cordis + G5H 事件/回执矩阵 |
| **P6 L3 续接** | 外部目标提交前返回 `external_target_requires_commit`；obligation 在 boundary 前独立提交；新 attempt lineage；补偿/unknown 矩阵；零提前 dispatch | V25 owner live；crash/recovery 负例 |
| **P7 默认关闭** | 无 enable policy 时 async 入口 fail-closed；撤销/漂移/普通角色/直接 SQL 旁路全部拒绝；生产 activation 不在本 Gate 宣称 | G01 类默认关闭矩阵 |
| **P8 回归** | G5 core、G6 B、G7 同步、角色审计、registry/migration 全绿 | 既有 gate 实跑 |
| **P9 文档** | conformance matrix、deviation ledger、README、两轮独立 review | 文件与 review digest |
| **P10 范围诚实** | 未通过的语言/能力只能标 `G9-S1` 或 `not_run`，不得写成三语言通过 | 矩阵逐行状态 |

**G9-PASS 的默认标签：** 三语言全部通过 → `G9 PASS（C17+Rust+MoonBit）`；任一语言失败 → 只能 `G9-S1 PASS（记录缺口）`，并明确「原始三语言范围未满足」。

---

## 3. 语言阶梯（先 spike，后实现）

| 语言 | 可行性判断（依据 WASI 0.3 研究） | G9 要求 |
|---|---|---|
| **Rust** | 最可能先跑通：`wasm32-wasip3` Tier 2（Rust 1.100+）或经验证的 `wasm32-unknown-unknown` + wit-bindgen async 路线 | 必过；参考实现 |
| **C17** | 无语言级 async/await；需 callback-based stackless canonical ABI（可手写 glue） | 必过；G9-0 先证明 glue 可行 |
| **MoonBit** | 无已知 WASI 0.3 async 工具链证据 | 必过；G9-0 先做工具链 spike，失败则 G9 重定范围 |
| JS/TS、Python、Erlang、Rattle | 不在本 Gate 范围 | 非目标 |
| C++20、Swift | 推荐扩展，不计入门槛 | 非目标 |

**G9-0 是硬前置：** 三语言各做一个最小 async component（async export + 一个 `future<u32>` 或 `stream<u8>` 往返 + 取消），在 disposable 环境中跑通；任一语言 NO-GO，必须在实现前重定 Gate 范围，不得先写实现再补语言。

---

## 4. 测试矩阵（ID 为定义，不是已执行结果）

### 4.1 World / admission

| ID | 正例 | 必拒/负例 |
|---|---|---|
| W01 | async world 精确匹配 | 错版本、缺 async 声明、额外 import、WASI 未声明 |
| W02 | core/host/async 三 world 各自准入 | 交叉冒用、core 带 async import、host 带 stream |
| W03 | async func 只在 async world | 把 async func 放进 core/host world |
| W04 | 新 profile 独立 approval/attestation | 借 core/host approval；错 build/attestation |

### 4.2 L1（guest async）

| ID | 正例 | 必拒/负例 |
|---|---|---|
| A01 | async `step` 完成 | 同步 world 冒充 async |
| A02 | async `invoke` 调用另一插件 | 目标非 async world、未注册 callback |
| A03 | `future<u32>` 往返 | future 永不 resolve、重复 resolve |
| A04 | `stream<u8>` 往返/多块 | 超 buffer、乱序、提前关闭 |
| A05 | guest 协作取消 + host hard cancel | cancel 后仍发布成功、后端不健康 |
| A06 | 背压 at-limit 成功 | 超限截断成功、静默丢块 |
| A07 | typed error 传播 | 错误被吞、伪成功、PG ERROR 穿栈 |
| A08 | 预算计入父子 | 子失败不扣预算、回滚返还预算 |
| A09 | 每 step fresh instance | 同实例残留、跨 step 状态泄漏 |
| A10 | 无持久 task/waitable | 把 task 句柄写进 receipt/digest |

### 4.3 跨语言与 backend

| ID | 正例 | 必拒/负例 |
|---|---|---|
| B01 | C17 async → Rust async | 只有 host-mediated 串接（两次独立 step）不算 |
| B02 | Rust async → C17 async | 不同 backend、不同事务 |
| B03 | MoonBit 作为 async callee | 用 core MoonBit 冒充 async |
| B04 | MoonBit 作为 async caller | 工具链缺失时标 not_run，不得跳过 |
| B05 | 同向量跨语言 response/stream digest 一致 | 字节漂移 |
| B06 | 同 backend PID / 同事务 | 跨 backend 复用、跨连接 |

### 4.4 L3（跨事务续接）

| ID | 正例 | 必拒/负例 |
|---|---|---|
| C01 | external 目标提交前返回 `external_target_requires_commit` | 提交前 dispatch、创建 claim/boundary |
| C02 | 提交后新 attempt 继续 | 复用旧 attempt、伪造 lineage |
| C03 | 新 guest 实例 + 新 step id | 保存/恢复 guest 栈、复用 handle |
| C04 | obligation 在 boundary 前独立提交 | 父事务内 obligation、缺行 dispatch |
| C05 | 父失败后 compensation | 宣称整树原子回滚 |
| C06 | unknown 进入 debt/reconcile | 伪 not_sent、自动重发 |
| C07 | 续接恰好一次 | 重复执行、双 settlement |
| C08 | 无持久 wasm 栈 | receipt/digest 声称 durable stack |

### 4.5 L2（Cordis 调度）

| ID | 正例 | 必拒/负例 |
|---|---|---|
| D01 | 异步 activate/invoke/settle 队列 | 绕过 attempt/fence |
| D02 | 异步 cancel | cancel 后新 step 仍执行 |
| D03 | settlement 恰好一次 | 重复 settlement、双 receipt |
| D04 | debt/unknown 可恢复 | 静默丢弃、无 debt |
| D05 | 恢复后不重放副作用 | 恢复即重发 |

### 4.6 回归

R01 G5 core；R02 G6 B；R03 G7 同步；R04 角色审计；R05 registry/migration（含新 migration step、unknown probe 前移）。

---

## 5. WIT / ABI 草案（方向性，最终以 expected.wit 为准）

```wit
package pgagent:fiber-async@1.0.0;

world fiber {
  // 导出：async step；返回 future 或直接 async result
  export step: async func(input: list<u8>) -> result<list<u8>, string>;

  // 导入：仅 host-mediated，禁止 WASI I/O imports
  import invoke: async func(handle: u64, op: string, payload: list<u8>)
      -> result<list<u8>, string>;
  import query: async func(handle: u64, params: list<u8>)
      -> result<list<u8>, string>;

  // 可选：流式结果
  import stream_out: func(handle: u64) -> stream<u8>;
}
```

**v1 明确不启用：** `wasi:io`、`wasi:cli`、filesystem、network、`resource` 跨 suspension、栈切换、shared memory、threads。理由：PG backend 内没有异步 I/O reactor；真实外部 I/O 必须走 V25/L3。若未来需要 WASI I/O，另开 profile/Gate，不在 G9 内扩。

**取消/背压：** 每个 async step 有 fuel + epoch deadline；stream buffer 有硬上限；超限 fail-closed，不得截断成功。

---

## 6. 引擎、构建与身份约束

1. **引擎坐标：** 当前 `wasmtime =52.0.1` 已含 `component-model-async` feature（`async` + `component-model` + `futures`）；G9 需新增 `wasmtime-wasi` p3 仅用于研究对照，v1 运行时不启用 WASI imports。
2. **core resolver 不变：** `v29-dig-surface-resolver` 冻结字节（`b9cb58e0…`）不得因 async feature 改变。若同一 crate 的 feature 变更导致其字节变化，必须把 async executor 拆成独立 crate/profile，或建立新 engine profile 并按 A3 级重跑 G5 再资格化；**不得**用「行为没变」替代字节证据。
3. **新 manifest：** `async_runtime_manifest.json`、`async_expected_contract_manifest.json`、独立 resolver/admission profile；`engine.wasi` 字段必须明确写 `async-only`，不得写成 `on` 冒充完整 WASI。
4. **构建隔离：** C17/Rust/MoonBit async 树各自 toolchain lock、两轮 clean build、字节一致；不得复用 core/host 树的产物冒充。
5. **pgrx/panic：** async executor 不得在 PG `siglongjmp` 下夹 Rust/Wasmtime 帧；所有可能 `ereport` 的操作走既有 C guard；`panic=unwind` 与 `catch_unwind` 的边界按 G7-2 的纪律，不得扩大。

---

## 7. 写域（Create / Modify / Forbidden）

**Create（G9 独占）：**

- `v29/wasm/pgagent_wasm/contracts/pgagent-fiber-async-1.0.0-fiber/{expected.wit,contract.json,provenance.md}`
- `v29/wasm/pgagent_wasm/{async_runtime_manifest.json,async_expected_contract_manifest.json}`
- `v29/wasm/pgagent_wasm/src/{async_executor,async_import,async_reentry,async_continuation}.rs`
- `v29/wasm/pgagent_wasm/sql/schema_v7_async.sql`、`pgagent_wasm--1.2.0.sql`、升级脚本
- `v29/wasm/languages/{c17,rust,moonbit}/async/**`
- `v29/wasm/vectors/{g9-async.json,g9-continuation.json,g9-manifest.json}`
- `v29/tests/{test_g9_async_static.py,test_g9_async_live.py,test_g9_continuation.py,test_g9_registry.py}`
- `docs/reviews/{v29-g9-conformance-matrix.md,v29-g9-deviation-ledger.md,v29-g9-final-review.md}`

**Modify（最小、逐路径）：**

- `v29/wasm/pgagent_wasm/Cargo.toml`（新 feature/profile；不动 core pin 语义）
- `v29/migrations.py`（新 step、profile、probe 前移）
- `v29/runtime/{harness_attempts,harness_composition,harness_gateway,harness_runtime_identity}.py`（新 lane `g9`，旧 `g5/v25` 分支不变）
- `v29/README.md`（G9 段）

**Forbidden（不得改）：**

- G5/G6/G7 的冻结 SQL（step 14/25/26/27）、core/host expected.wit、`resolver_manifest.json`、`runtime_manifest.json`、`host_runtime_manifest.json` 的既有字节
- G5/G6/G7 的 conformance matrix / deviation ledger / 历史 receipt
- `fiber-core@1.0.0`、`fiber-host@1.1.0` 的 admission/profile/approval 语义

---

## 8. 切片与顺序（串行，红即停）

| 切片 | 交付 | 前置 | 验收 |
|---|---|---|---|
| **G9-0** 工具链/引擎 spike | C17/Rust/MoonBit 最小 async component；wasmtime 52 async；in-PG executor 可行性；core resolver 字节稳定性 | 本文 | 三语言 GO/NO-GO + 引擎 profile 裁决；不改生产代码 |
| **G9-1** World/admission/registry | async world、manifest、独立 approval、migration、默认关闭 | G9-0 GO；G7-1 输入 | P1、P7、W 系列 |
| **G9-2** L1 runtime + C17/Rust | async executor、future/stream、取消/背压、fresh instance | G9-1 | P4；A 系列；B01/B02 |
| **G9-3** MoonBit + 跨语言 parity | MoonBit async 树、三语言 digest 一致 | G9-2 | P3；B03–B06 |
| **G9-4** L2 Cordis 调度 | 异步 activate/invoke/settle/cancel/debt | G9-2 | P5；D 系列 |
| **G9-5** L3 续接 | `external_target_requires_commit`、obligation、新 attempt、补偿/unknown | G9-4；V25 B3/B5/B7/C2 输入 | P6；C 系列 |
| **G9-6** 集成收口 | RuntimeWorker 组合、回归、matrix/ledger/README、两轮独立 review | G9-1…5 | P8/P9/P10；全矩阵 |

**G9-X 不再单列：** 原 G7-X 的 post-commit continuation、obligation、补偿/unknown 已并入 G9-5；G7-X 名称只作为历史引用保留。

---

## 9. 依赖与前置

1. **G7-5 同步收口**（或明确在独立分支上并行）：G9 不得重开 G7 的同步验收；G7 的 capability/query 合同作为 G9 的输入复用。
2. **G7-X 输入**：post-commit 新 step/attempt、lineage、`external_target_requires_commit` 的语义已在 G7 计划 §6.2/§9.3 冻结，G9 直接消费，不重新定义。
3. **V25 外部执行**：B3（生产 Driver/接缝）、B5（执行恢复/owner lifecycle）、B7（G5H 生产缺口）、C2（external inverse/补偿）是 G9-5 的前置；缺一项则 L3 只能标 `not_run`。
4. **A1–A6**：G2 证据重绑、Harness identity/claim 绑定按 G7-3 同款消费；G9-4 不得自建第二 authority。
5. **引擎**：`component-model-async` feature 的引入必须先证明不改 core resolver 字节；否则按 §6.2 处理。
6. **工具链**：Rust `wasm32-wasip3`/wit-bindgen async、C17 callback glue、MoonBit async 三份 lock；G9-0 未 GO 的语言不得进入实现。

---

## 10. 非目标（明确不做）

- JS/TS、Python、Erlang、Rattle（不在本 Gate 语言集）。
- daemon process body、多 host、跨机器、exactly-once 外部执行。
- 栈切换、shared memory、threads、`resource` 跨 suspension。
- 持久化 guest 栈/Store/Instance。
- 在 PG backend 内做真实网络/文件 I/O；外部 I/O 一律 V25/L3。
- production activation（G9 只做 qualification enable 与生产 policy 形状/负例）。
- 改写 G5/G6/G7 的完成状态、分母或历史证据。
- 把 WASI 0.3 async 当作安全隔离；capability/RLS/预算仍由 V29 authority 提供。

---

## 11. 未决问题（G9-0 必须给出裁决）

1. **C17 async binding**：wit-bindgen C 是否已支持 async？若不支持，手写 callback-based stackless glue 的最小集合是什么？
2. **MoonBit**：是否存在可用的 WASI 0.3 async 组件工具链？若没有，G9 是否降为 C17+Rust 的 `G9-S1`？
3. **in-PG executor**：`futures::executor::block_on` 只驱动「host callback 同步完成」的 future 是否足够？任何真实 I/O 必须拒绝，不得用后台线程等待。
4. **WASI imports**：v1 是否完全禁用 `wasi:io`/`wasi:cli`（本文建议禁用）？若启用，需要另立 reactor/profile 设计。
5. **引擎**：52.0.1 的 `component-model-async` 是否足够稳定；是否需要 53+；升级是否移动 core resolver 字节。
6. **attempt 语义**：L1 内 async 子调用不新建 Cordis attempt（本文 NR-5），与 G2/G4 的 effect/fence 账本如何对账，需要 G9-4 给出映射表。

---

## 12. 证据入口（计划，不是已执行）

```bash
uv run --frozen python v29/tests/test_g9_async_static.py
PGRX_PG_CONFIG_PATH=... CLANG_NO_DEFAULT_CONFIG=1 CARGO_NET_OFFLINE=true \
uv run --frozen python v29/tests/test_g9_async_live.py
PGRX_PG_CONFIG_PATH=... CLANG_NO_DEFAULT_CONFIG=1 CARGO_NET_OFFLINE=true \
uv run --frozen python v29/tests/test_g9_continuation.py
uv run --frozen python v29/tests/test_g9_registry.py
uv run --frozen python -m v29.migrations accept --profile g9
```

每轮交付记录：命令、退出码、profile、lane/case、适用范围、cleanup、两轮 digest、独立 review digest。任一红或未跑不得记 PASS。

---

## 13. 与现有 Gate 的关系

| Gate | 关系 |
|---|---|
| G5 | core world 与冻结字节不变；G9 若移动 engine fingerprint，必须按 A3 级重跑 G5 再资格化 |
| G6 | B 口径（C17+Rust+MoonBit）不变；G9 的 async 语言树是新树，不复用 core 树冒充 |
| G7 | 同步 G7 合同/证据不变；G9 复用 capability/identity/query 合同，但不改写 G7 的 PASS 口径 |
| G7-X | 并入 G9-5；名称只作历史引用 |
| G8 | 不受影响；G9 不替代 G8 的故障/冻结/最终 review |

**结论：** G9 是「WASI 0.3 形状的异步多语言插件」的独立 Gate。它关闭的是 L1 async + L2 调度 + L3 跨事务续接三件事；不关闭生产启用、JS/TS、WASI I/O、持久栈或 G8 整体验收。
