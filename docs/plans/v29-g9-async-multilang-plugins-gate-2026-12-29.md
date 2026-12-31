# V29 G9：异步多语言插件 Gate 定义（WASI 0.3）

**日期：** 2026-12-29
**状态：** Gate 定义候选，未实施，不构成生产批准。执行顺序、WIT 约束、现状与派工以 [§14 基线重审](#14-f73faab2-重审和可派工切片) 优先；原 P1–P10 全量口径保留。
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
- `v29/wasm/pgagent_wasm/sql/schema_v8_async.sql`（文件版本后缀与迁移号分别登记）、`pgagent_wasm--1.2.0.sql`、升级脚本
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

- G5/G6/G7 的冻结 SQL（包括 step 14/25/26/27/28）、core/host expected.wit、`resolver_manifest.json`、`runtime_manifest.json`、`host_runtime_manifest.json` 的既有字节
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

## 14. f73faab2 重审和可派工切片

[共同合同](../designs/v29-g8-g10-common-contract.md)定义 L1/L2/L3 边界；[路线图](v29-g8-g10-roadmap.md)只给依赖与排期。同步 G7 已完成限域资格验收，26/27/28 已注册；**不改 G7 的 WIT、approval、migration、历史证据、关闭范围或默认**。G7-X 的 X01 只证明同步目标被截断，2026-12-29 草案把剩余 post-commit 行为转给 G9-5，不能把 G7-X 再当成必先完成的另一个 Gate，也不能把它当作已验收依赖。

**入口口径。** [G9-0 原计划](v29-g9-0-toolchain-spike-plan-2026-12-29.md)为历史计划；[spike 报告](../reviews/v29-g9-0-toolchain-spike-report-2026-12-29.md)的 Rust async export/import、C17 export、MoonBit bytes export/异步标量 import 是宿主实验；不是 PG、guest→PG host→另一个真实 guest、future/stream、cancel/backpressure 或字节隔离闭合。当前生效依赖仍以锁为准，`52.0.1` 有 async feature 不代表当前扩展已配置使用。缺 vendor/工具链、原 scratch 或锁不能复验，就记 `BLOCKED/not_run`；不能从未执行推断语言不可行。用户选择：若有可复现 NO-GO（或者经时间盒后有具名阻断及明确限定）且公共 in-PG 出口为 GO，可先发布独立 **G9-S1 资格范围**的计划，明确列出支持语言/能力、被排除 P 项与矩阵；只有该子范围全部实跑才可标其 PASS。不能重标三语言通过，也不能在仅一门语言时声称跨语言 parity；如果 L1 本身 NO-GO，所有 G9 实施停在 spike。

**额外硬边界：解析器与写集。** 冻结 [core resolver](../../v29/wasm/pgagent_wasm/resolver/src/main.rs#L1012) 的 v1 profile 拒 `future`/`stream`，不能只翻 Wasmtime feature 就宣称准入。保留 async 的 future/stream 目标，选 **独立钉 digest 的 async resolver 构建/工具 + 新 profile**（计划 `v29/wasm/pgagent_wasm/async_resolver/**`，同一 admission/loader 权威按 profile 选择；旧 resolver 字节、默认、旧调用及 pin 不动）。G9-1 增补 `pgagent_wasm.control` / 安装与逐版本升级脚本 / async DDL guard manifest / Wasm registrar；现行 27 的 contract/profile 闭集只能用 additive successor，不能编辑历史 SQL。G9-2 写集包含 native `Cargo.toml`/`Cargo.lock`、`src/lib.rs` 的新入口和需要的新 guard（优先隔离实现，保留同步入口）；离线 vendor 必须覆盖 async dependencies，clean rebuild 固定构建坐标/路径 remap 并独立记录 engine fingerprint。G9-4 既有 Harness step 18/协议/teardown 的 `s1_wasm/s3_process`、`g5/v25` 是闭集；如需进入现有 attempt 账本，由 additive Cordis successor 加受限 async lane，不能伪装 g5 或绕过 `advance`。`harness_protocol.py`、`harness_teardown.py` 和受影响 registry tests 由单写人同步改动，保留旧闭集回归。

### 14.1 G9-0 补证（并行、只建未来 scratch 探针）

这明确扩展旧 G9-0 计划 §6 的 host-only 约束，仅允许**下一实施轮**在 disposable scratch 副本建 in-PG probe，不改仓库生产路径。缺可复现输入则保持 `not_run`。

| ID | 目标、写集与依赖 | 入口（待建）、必测、出口 |
|---|---|---|
| 0E 引擎与 resolver | 独占 `v29/.scratch/g9-0-followup/engine/**`；Wasmtime 52.0.1 精确 lock + 可离线 vendor 与两轮 clean build，保留 core/host 字节；不用临时 path patch 当生产坐标。 | scratch `run_engine_probe.py`，对同一 Wasmtime 52 async import/export 含真实 suspension；负：feature 关闭/错 component 类型/同一 WIT 回归；对比冻结 resolver clean build bytes、旧 core/host fingerprint 和实际 linker。若 resolver/engine identity 漂移，隔离 crate/profile 或走 A3 再资格化，不能仅靠“无依赖边”判生产成功。记录 lock、工具链、offline 构建输出、精确 digest。 |
| 0P in-PG / cancel / pressure | 独占 `v29/.scratch/g9-0-followup/pg/**`；先可写 harness，运行需 0E 坐标和 disposable PostgreSQL，复用 G7 C guard 纪律；无 product SQL、本地或网络 I/O callback、无外部 reactor/后台 PG 操作。 | scratch `run_pg_probe.py`：真实 backend PID 和事务 ID、guest→host→guest、`future<u32>` 与两块 `stream<u8>`，容量边界可观测为 pending 后消费再继续，按序零丢失。负：永久 pending / 超界拒绝/typed error/PG `ERROR`；协作取消、宿主 deadline/fuel 与独立连接 `pg_cancel_backend` 三路都不成功发布，检查回滚、同 backend 后续查询健康、无 handle/Store 存活。若永远要 reactor 或 PG longjmp 穿 Rust/Wasmtime、不能证明 bounded cancel/pressure，记 NO-GO，不进 G9-1。记录 PID、xid、yield 次数、queue peak、取消延迟、帧/settlement 差分。 |
| 0C C17 async import | 独占 `v29/.scratch/g9-0-followup/c17/**`，0E 锁，合成 callback 与 Rust 参考 component；试真实 canonical waitable/task/subtask glue 与 bounded allocator，不只看 raw lowering。 | scratch `run_c17_probe.py`：执行立即完成和至少一次 WAIT→resume 的 import，结果与 Rust 双向对照；覆盖 future/stream 一种往返、cancel/close、subtask 错或重复关闭不成功、资源回到基线；两 clean builds 对比。若只能 sync/host 串两次 step 或无法受控释放，记录 CONDITIONAL/NO-GO 与可复现原因。 |
| 0M MoonBit ABI | 独占 `v29/.scratch/g9-0-followup/moonbit/**`，0E 锁；以相同可复现工具链做 Rust ↔ MoonBit 对照，优先 bytes 合同而不是改 upstream generator。 | scratch `run_moonbit_probe.py`：导出与导入，错误 bytes 的字面量/拼接/非 ASCII/嵌入 NUL 逐字节一致，至少一种 future/stream 往返与取消，提供两个 clean build digest；复现旧 `string` 错误作为回归反例，另拒绝 malformed/oversized bytes。若仍有 ABI 类型含 string、失败路径损坏或只有 core，不把 MoonBit 纳入。 |

冻结 **async-only** 新 WIT：替换 §5 草案里的全部 `string`（不仅错误，含 `invoke.op`），使用注册枚举/受控编号或有长度与版本的字节载荷，跨 guest error 采用有界 `list<u8>` 协议（若内部要求 UTF-8，再单独校验）。按探针证实的 `async func / future / stream` 类型、架构与 allowlist 锁住 ABI；WASI I/O、线程、共享内存、跨 suspension 的 resource、跨事务句柄一律禁止，不以 `async-only` 表示完整 WASI 0.3。Swift native 属于 G10；[语言调查](../reviews/v29-g9-0-language-expansion-2026-12-29.md#4-swift)的 Swift 观察不代表其 WASI 组件 async 工具链可用。上游版本/语言研究只作方向，不代替锁和 live 结果。

### 14.2 实施包（未来入口均待建）

G9-5 先交可单独评审的 L3 子合同：分别编号 parent guest attempt、V25 execution/attempt 与 resumed guest attempt，说明各自 fence、唯一写者、稳定幂等键和关联引用；不是把外部回执身份重用为 fresh guest。必须定义 committed-intent scan/claim、obligation commit、boundary、外部 outcome、resume-ready 的各崩溃窗口与不允许 fallback 的表格。只有写完这一子合同与实际 V25 输入齐备才能实现，不把旧 G7-X 的一张边界表当详细设计。

以下入口沿用 §12 命令；路径按 §7 及本表收敛，实际 SQL 文件号交单写人，不把 29 现 probe 当已占 migration，也不改 28。共享 runtime/registry files 不并写。先做 1、2；3（语言）与 4（Cordis L2）在 L1 稳定后可并行。5 的 V25 接缝设计可提前开始，不抢 4 的集成或产品化；6 才收总分母。

| 工作包 / 目标和非目标 | 依赖与写集 | 验收入口、正负例、停止 / 证据 |
|---|---|---|
| G9-1 world/admission/default-off（不执行 guest） | 0E+0P 与选定语言 0C/0M 或具名有限范围判定；§7 `contracts/…/expected.wit`、async manifests/profile、SQL successor、`test_g9_async_static.py`、`test_g9_registry.py`。 | W01–W04、P7/R05：exact world/provenance 可资格准入；额外 import、错误 profile/approval、撤销、直接 SQL 或 cross-world 全拒，entered=0；两轮 apply/replay/cleanup、ACL/老 hashes；一旦老 world drift/default enabled 停。 |
| G9-2 L1 executor 与参考 guest | G9-1、0P 及可锁定的 Rust async 参考 guest（0E/0P 实跑；若 Rust 也 NO-GO，先停参考实现，不用纯宿主 callback 替代）；§7 async executor/import/reentry、Rust 新 async 树、`g9-async.json`、`test_g9_async_live.py`；不碰冻结 core/host linker 和 runner。 | A01–A10，真实 PG 下的 future/stream 多块、受控 query/invoke、同 PID/xid、父子 snapshot/预算、鲜实例；非法 target/RLS、取消/溢出、回滚/不可重复句柄不得伪成功；超限、backend 不健康或出现外部 IO 停。已有 `test_host_import.py`、`test_reentry.py`、`test_g7_query.py`、`test_g7_integrated.py` 是同步回归，不作 async 证据。 |
| G9-3 各语言 parity 与发布包 | G9-2 可用 ABI、选定语言 GO；`v29/wasm/languages/{c17,moonbit}/async/**`、语言 build locks/`build.json`、新 `g9-parity.json`、`test_g9_async_languages.py`。 | B01–B06：选定方向使用真实组件和同一步骤身份，双向 digest 一致，两轮构建；把旧 core/host 或独立 host 步骤冒充 async、错字节/只测试 echo 皆拒；任一未过保留原三语言分母不满。 |
| G9-4 L2 Cordis 调度与 recoverable settlement | G9-2、实际消费的 G2/G5H 身份/claim binding 可用；新增 `v29/runtime/g9_scheduler.py`、`test_g9_scheduler.py`，§7 runtime 接线列共享；与 G9-3 可并行。 | D01–D05：原 attempt/fence 映射到 L1 子 frame，单 receipt；取消后不能新 step、陈旧/重复 settle 拒绝或重读，unknown/debt 不自动重放；合格事实未绑定到同一身份，保持默认关闭。 |
| G9-5 L3 续接（承接原 G7-X） | G9-4 + B3/B5/B7/C2 的实际 V25 受管输入；`async_continuation.rs` 仅构造有界 intent，不保留 guest；新 `v29/runtime/g9_continuation.py`、`g9-continuation.json`、`test_g9_continuation.py`，共享外部接缝单写。 | C01–C08：先完成父事务（rollback 零 obligation/claim/boundary）；由本包明确设计义务、lineage、恢复/补偿语义（G7 原文只给边界，非完整实现合同），首套同 run 新 attempt 不创建 terminal successor；若将来消费 successor，先加 A2 对应的当前候选证据。幂等消费已提交 intent，ExternalObligation 先独立 durable，才允许新 V25 尝试。记录 `(parent attempt, step_execution_id, intent digest)`、pinned profile、授权/预算，结果结算后重验 lineage/资格，fresh guest 与新的 attempt/step，显式外部目标/原 receipt 绑定；补偿不是全树回滚。两事务间 crash、ACK 丢失、重复消费、伪 lineage、恢复/unknown 都不重发；同步 G7 拒绝外部目标只够作 X01 回归。V25 输入或 restore 缺失则 L3 `not_run`，不是用 G10 或 fake 证明 G9-5。 |
| G9-6 集成、回归与收尾 | 所声明的 1–5 及最小 evidence I/O；`g9-manifest.json`、§7 matrix/ledger/final review、README 单写；`python -m v29.migrations accept --profile g9` 两轮。 | R01–R05、P1–P10 状态逐项、两轮独立只读 review 和 clean 构建/运行记录。旧 G5 core / G6 B / G7 同步/registry/roles 实跑，限定 profile 仍拒普通调用；不得用计划、stub 或现有 G7 证据代替，任何全量未跑项不得报 G9 PASS。 |
