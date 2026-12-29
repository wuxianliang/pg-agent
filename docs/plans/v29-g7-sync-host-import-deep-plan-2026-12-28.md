# V29 同步 G7 Host Import Deep Plan（2026-12-28）

**状态：A6 独立 design critique 后的实施计划；当前只落文档，未实现、未执行 gate、未验收。**
**工作分支：** `rp/agent/a6-g7-sync-host-import-plan`
**核实基线：** `5fd13885defa162725f06c2e1886dae2591e70c9`
**主产物边界：** 同步、同一 PostgreSQL backend、纯库内 wasm-body `invoke` 与受限只读 `query`；外部 continuation 属 G7-X。
**当前动作边界：** 不实现生产代码、不写 SQL/migration、不改既有源码或既有 review 台账、不 commit/push、不访问真实 provider/网络；共享 registry/manifest/README 仅列变更单。

> 路径缩写：`P = v29/wasm/pgagent_wasm/`，`W = v29/wasm/`，`R = v29/runtime/`，`T = v29/tests/`。文中“Create/Modify”是**未来实施写集**，不是本次 A6 已写文件。本次只创建本文与可选的输入核实文档。

---

## 0. 方法与降级说明

A6 原指定 workflow 为 **Deep Plan**。协调者已尝试 `workflow_name="Deep Plan"`（pair/design 两种 role）、`deep-plan`、`builtin-deep-plan`，分别遭遇 capability 拒绝或 not found，因此本会话无法启动该 workflow。实际采用等价但有明确降级标记的路径：

1. `ask_oracle(mode=plan)` 先产出计划骨架与关键裁决；
2. A6 作为独立 design critique，不照抄符号，逐项对照基线真实源码、SQL、manifest、测试与 review；
3. 将事实错误、必要漏项和共享写集冲突纠正后形成本文。

Oracle 输入（只读，不是验收证据）：

- `/Users/wxl/Projects/pg-agent/prompt-exports/oracle-plan-2026-12-28-232252-new-chat-bbef31-bf57.md`
- SHA-256：`650a413f250e17ad1ca468801d6f5cb0d3142b8573619ad6387071fff51ed2dc`
- Oracle 自己声明：附件没有 native 源码，现存函数符号、registrar 路径和构建入口须由 downstream design-role 对照源码映射。本文的 E01–E10 就是该映射结果。

本计划不新增用户审批门，也不把 Oracle/review 当授权来源。后续普通本地实现和 disposable scratch PostgreSQL 依仓库既有约定执行；生产启用不在本次文档动作内。

---

## 1. 最终裁决摘要

| 主题 | 本计划裁决 |
|---|---|
| G5 native 写域 | §7.3 与 §13 的 G7 行是功能约束，§13.4 的 G7 Create/Modify 是漏项；实施前先以逐路径设计变更单修订 §13.4，再定向扩展同一 `pgagent_wasm` crate。不得新建第二套 executor、SQL loader、Cordis/V25 authority。 |
| WIT 权威源 | 采用 `P/contracts/pgagent-fiber-host-1.1.0-fiber/{expected.wit,contract.json,provenance.md}`。**不创建** `P/wit/fiber-host.wit`；§13.4 原 Create 路径须修订，而不是保留双份 WIT。 |
| core 隔离 | `fiber-core@1.0.0#fiber` 的合同、zero-import、`execute_step`、runtime manifest、depth=1、预算与 receipt 语义不变；core artifact 永不因 world 推断获得 host linker。 |
| host 身份 | 新增独立 host admission/runtime 身份与 `pgagent_wasm.execute_host_step`，不复用 `s1_wasm` 冒充 host，不修改 G5 runtime manifest。host artifact 必须独立 admission/build/approval/attestation。 |
| 真实接线 | 挂在现有 `PerAttemptHarnessGateway` → `HarnessRuntimeComposition` → `compose_harness_dispatch` → T2 → invoker 链；需要定向扩展 Harness 的 ABI/profile/identity/composition，不能只新增三个 `v29/wasm/*.py`。 |
| 事务 | G7 根 T2 固定 **REPEATABLE READ（RR）**；M8-R execution-dispute writer 与首次 ready 固定 **READ COMMITTED（RC）**。同步 G7 **不存在 RR/RC 组合路径**。 |
| 外部目标 | 同步 invoke 仅 wasm-body。process/provider/external 返回 `external_target_requires_commit`，强制结束当前树；不 dispatch、不创建 ExternalObligation/claim/boundary，不自动续接。post-commit continuation 归 G7-X。 |
| 默认关闭 | catalog 无有效 policy 即关闭；Python 早拒与 native 在 linker/实例化/callback 前复核。真实 reentry 矩阵通过前只有显式默认拒绝证据，不开放 host 执行。 |
| 交付边界 | G7-1…G7-5 只关闭“同步 G7”；不改写 G2 Integrated、G5H HM、G6 原始 A 口径或 H1–H4 退出状态，不以同步结果替代 G7-X/G8。 |

---

## 2. Oracle 拟定 vs 真实源码：核实与纠错表

下表将**事实错误/必要漏项**计为 E01–E10，共 **10 项**；“新增设计”不因为文件尚不存在而算错误。行号均为上述基线。

| ID | 项目 | Oracle 拟定/省略 | 真实情况与依据 | 本计划处置 |
|---|---|---|---|---|
| 确认 | crate 结构 | `src/{runtime,executor,firewall,budget,receipt,resolver,trust_chain,lib}.rs` | 八个文件均存在，另有 `src/cbor.rs`；`src/lib.rs:6-13` 逐个装配。无 host/capability/query/reentry 模块。 | 新模块可加入同一 crate；core `cbor.rs` 不动。 |
| 确认 | contracts 层级 | `contracts/pgagent-fiber-core-1.0.0-fiber/{expected.wit,contract.json}` | 路径正确，另有 `provenance.md`；`contract.json:2-12` 固定 core/parser。无 `P/wit/`。 | core 三文件原字节冻结；host 新包沿用同根。 |
| E01 | world-specific linker 位置 | 修改 `runtime.rs` 负责 linker | `runtime.rs:1-70` 只负责 Engine 配置、Component cache/deserialize；真正 `Linker::<HostState>::new` 与 instantiate 在 `executor.rs:151-197`，空 import 检查在 `:91-93,111-113`。 | linker/host callback 放在 `executor.rs` + 新 `host_import.rs`；`runtime.rs` 无需改。 |
| E02 | host 合同 manifest | 新增 host 合同，但漏写合同 manifest 的落地方式 | 现有 `expected_contract_manifest.json:2-16` 是单 core 合同数组，且被 `trust_chain.rs:36` include；Oracle 写集未覆盖它。 | 为隔离 core，新增 `host_expected_contract_manifest.json`，而不是改写 core manifest或漏掉身份绑定。 |
| E03 | resolver 泛化 | `resolver.rs`/resolver 子工程“增加版本化 world 识别”即可 | in-process `src/resolver.rs:880-882,3794-3955` 与 CLI `resolver/src/main.rs:25-27,2577-2588,2725-2743` 均把 core package/version/world 和 `admit-core` 写死；`canonical_payload` 固定 include core WIT。 | 新增 world 参数化的共享解析路径与 `admit-host`；保留 `canonical_payload`/`admit-core` core wrapper 原语义，不复制 resolver 算法。 |
| E04 | host 执行身份 | Python 组合层提供 principal/pin/effect/attempt，native 消费即可 | `trust_chain.rs:39-47` 的 core envelope 只要求 admission/build/logical/input/budget，effect/run 仅 optional；`Prepared`（`:79-90`）连这些 optional 身份也不携带，且 `:35-37` 固定 core manifest。 | 新增独立 host envelope 与 `prepare_host`，完整身份进入 native 执行树；core `prepare` 与 envelope 不变。 |
| E05 | 嵌套预算/runtime | 修改 `budget.rs`/现有 runtime manifest 支持父子预算 | `budget.rs:10-25` 的 `DEPTH_CEILING=1`；`runtime_manifest.json:4-13` 也是 depth 1；Harness `harness_protocol.py:773-809` 更要求 budget.depth 恰好 1。 | 新增 `host_runtime_manifest.json` 与 host 执行树预算，host depth 上限单独批准；core manifest、`budget.rs`、core depth=1 不动。 |
| E06 | 生产 Harness 挂载点 | Create `W/host_import.py` 等即形成生产入口 | 真实链为 `PerAttemptHarnessGateway.send`（`R/harness_runtime_compose.py:192-231`）→ `HarnessRuntimeComposition.build`（`:62-91`）→ `compose_harness_dispatch`（`R/harness_dispatch.py:720-801`）→ `G5DispatchTransaction._invoke`（`:454-489`）→ `G5Invoker.invoke_document`（`R/harness_gateway.py:525-568`）。Oracle 未列这些 identity/composition 修改。 | 按 §6.1 定向 Modify 七个 Harness 文件；不改 `RuntimeWorker`、不接 `v29/exec/**`。 |
| E07 | Harness profile/ABI | 沿用 G5H 身份证据和 host artifact 即可 | `harness_attempts.py:270-313`、`harness_composition.py:521-553`、`harness_gateway.py:284-335`、`harness_runtime_identity.py:19-34,142-176` 都把 profile/ABI 限为 `s1_wasm` + `fiber-core`；`EXECUTION_LANES` 仅 g5/v25（`harness_composition.py:67`）。 | 新增 `g7_host_wasm` 与 host ABI 的显式闭集分支，S1 原分支不变；历史 G5H 证据只作机制输入，不能冒充 host 身份。 |
| E08 | M8-C/successor 入口 | `R/barrier.py`、M8-C successor 创建入口保持不动 | `barrier.py` 是 barrier digest/helper；真实 successor 创建由 `v29_cordis.session_steer` 调 `g4_run_create`，位于 `R/schema_v1.sql:726-871`（尤其 `:817-838`）。 | 同步 G7 不调用也不修改二者；文档引用改为真实 writer 坐标。 |
| E09 | callback PG 错误桥接 | 下游核实 C shim/build 路径，必要时补写集 | 当前 crate 根无 `build.rs`、无 `csrc/`；`firewall.rs` 只在 guest 前/Store 释放后处理 SPI/cancel，`executor.rs:151-247` 没有 host callback。 | G7-2 必须新增受审 C guard shim 与 crate build 接线；没有它不得宣称 callback 内 PG ERROR 不跨 Rust/Wasmtime。 |
| E10 | registry/probe/共享写集 | Create `T/test_g7_registry.py`；26 分给 G7，unknown probe 推 27 | 当前 `g5h=1–5,7–25`、hole 6、probe 26（`v29/migrations.py:171-285`，`T/test_g5_registry.py:100-145`）正确；但 `v29/migrations.py:10171,11434,11492` 的 g5/g8s/g5h probe 也都硬编码 26，且 A6 禁写 registry 测试。 | 全部列入共享串行变更单：g5/g8s/g5h/g7 probe=27、profile/registrar/manifest/ACL/既有及新 registry 测试同步；A6 不直接写。 |
| 确认 | admission/approval Python | `admission.py`、`approval.py`、resolver pin | `admission.py` 提供 `inspect/build_envelope/admission_id`，但 `:293-300` 固定 core 且 capabilities/imports 必须空；`approval.py:16-66` 是通用 envelope helper；pin 实际在 `P/resolver/resolver_pin.py:42-244`，不是 crate 根。 | admission 增加 host 专用入口；approval helper 可复用；resolver pin 路径按实际引用。 |
| 确认 | G5 live/回归入口 | `test_g5_*`、executor budget/firewall 等 | 均存在；另有聚合 `T/test_wasm_executor.py --live`，以及 `test_g5_g3_g4_integration.py`、`test_g5_packaging_staging.py`。 | §13 全量保留，既有 G5 测试文件不为了 G7 改断言。 |
| 确认 | G6 live/回归入口 | 可能的 `test_g6*` | 实际不是 `test_g6*`，而是 `T/test_multilang.py` 与 `T/test_multilang_live.py`；live `:1-30,781-825` 固定 C17/Rust/MoonBit，经 RuntimeWorker/T1/T2/G5/g5h。 | 新 host guest 放独立子树，G6 正式 guest/golden 不动。 |
| 确认 | M8-R writer/ready | `R/schema_v2_ready.sql`、`guarded_ready_manifest.json` | 均存在。`g4_report_execution_debt` 在 SQL `:319-424`，RC 检查 `:337-339`；首次 ready RC 检查 `:227-230`；已发布 stage replay 在 `:169-180`，先于新 ready 的 RC 分支。manifest `:1-76` 与三函数/ACL 对应。 | 保留精确合同；G7 测试调用真实函数做互斥反例。 |
| 确认 | 工具链坐标 | Wasmtime 52.0.1、parser-v2 migration 25 | `P/Cargo.toml:19-25` 为 Wasmtime `=52.0.1`、parser `=0.264.0`；`runtime_manifest.json:19-28` 为 52/0.264；migration 25 在 `v29/migrations.py:217-221`。 | 作为 A3 输入坐标，不拿旧 44/offline CLI 代替 live 再资格化。 |
| 新增设计 | host Python/SQL/native 文件 | 多个 Create 文件名 | 当前均不存在；这是待实施设计，不是“丢失的既有实现”。 | 按 §4 逐路径冻结，禁止目录级无限写权。 |

补充事实：现有 G6 B 口径由 `docs/reviews/v29-g6-scope-decision-2026-12-28.md:9-25` 正式选择 C17+Rust+MoonBit；原始 A（含 JS/TS）未满足。它不构成 MoonBit host-world 或 JS/TS 的任何准入证据。

---

## 3. §7.3 与 §13.4 写域冲突的最终裁决

### 3.1 原文依据

主设计 §7.3（`docs/designs/v29-multilang-cordis-agent-2026-12-09.md:472-479`）不仅要求真实 guest→host→guest，还写明：

> 未通过 reentry 矩阵前，host import 保持关闭。G7 必须获准改 G5 native，至少包括 linker、回调错误防火墙和同 backend 重入。不要把实重入证明留在 G5。

§13 的 G7 行（`:1015`）重复同一要求。与此相对，§13.4 当前 G7 行（表起点 `:1106`，G7 行 `:1115`）实际只列：

- **Create：** `v29/wasm/host_import.py`、`v29/wasm/capability.py`、`v29/wasm/query_log.py`、`v29/wasm/pgagent_wasm/wit/fiber-host.wit`、`v29/tests/test_host_import.py`、`v29/tests/test_reentry.py`、`docs/reviews/v29-g7-conformance-matrix.md`、`docs/reviews/v29-g7-deviation-ledger.md`。
- **Modify：** 仅 `v29/README.md`。

若照 §13.4 字面执行，就无法修改真实 linker 所在的 `executor.rs`、trust/admission、PG callback 防火墙或 Harness 组合，§7.3 不可实现。

### 3.2 可写入实施基线的裁决文字

> **A6-G7-WD-01：** §7.3 与 §13 的 G7 行控制功能写域，§13.4 的 G7 行属于路径枚举漏项。G7 实施必须先以逐路径设计变更单修订 §13.4，再在同一 `pgagent_wasm` crate 内定向扩展 linker/admission、callback PG 错误防火墙、同 backend 重入、嵌套预算与执行树关联，并接入真实 Harness composition。该修订不重新开放 core world、core `execute_step`、G5 trust/budget/receipt 语义，不建立第二套 executor、SQL loader、Cordis/V25 authority。未列路径不得随实施扩张；真实 reentry 矩阵通过前 Host Import 保持关闭。
>
> **A6-G7-WD-02：** host WIT 唯一权威源是 `P/contracts/pgagent-fiber-host-1.1.0-fiber/expected.wit`。§13.4 的 `P/wit/fiber-host.wit` Create 项删除并替换为完整 host 合同包；不得维护第二份手写 WIT，也不得修改既有 core 语言树来证明 host。
>
> **A6-G7-WD-03：** 共享 migration/registrar/registry 测试/runtime 或 registry manifest/README 不由 A6 直接写。它们按 §8 的单一串行变更单与代码切片对齐；A6 文档本身不代替实际变更落盘，也不要求新增用户审批门。

### 3.3 冲突处置顺序

1. 先落主设计 §13.4 G7 行的 Create/Modify 修订及本计划冻结写集；
2. 再落 §4 的独占 native/Harness/SQL/test 代码；
3. 共享 registry 由一条串行线按 §8 同步落地；
4. 若实施发现新必需路径，停止该切片并回到本计划补变更单，不能“先写后补”。

---

## 4. 逐路径实施写集

### 4.1 Create（未来实施；Owner 标 SHARED 的只能走共享变更单）

| 路径 | Owner | 切片 | 责任/边界 |
|---|---|---|---|
| `P/contracts/pgagent-fiber-host-1.1.0-fiber/expected.wit` | A6 | G7-1 | 唯一 host WIT；精确 export `step`、import `invoke/query`。 |
| `P/contracts/pgagent-fiber-host-1.1.0-fiber/contract.json` | A6 | G7-1 | host ABI、profile、parser、surface/wit digest。 |
| `P/contracts/pgagent-fiber-host-1.1.0-fiber/provenance.md` | A6 | G7-1 | 来源、范围、非目标；不是第二 WIT。 |
| `P/src/host_import.rs` | A6 | G7-2 | host linker、两个 import callback、must-finish 状态。 |
| `P/src/reentry.rs` | A6 | G7-2 | 执行树/frame、fresh child、父子子事务编排。 |
| `P/src/capability.rs` | A6 | G7-3 | native opaque handle 表、身份/权限交集、锁与预算。 |
| `P/src/query.rs` | A6 | G7-4 | 预登记 query、参数/结果 schema、快照与日志输入。 |
| `P/csrc/host_guard.c` | A6 | G7-2 | 不回调 Rust 的 PG_TRY/PG_CATCH、internal subtransaction/SPI C 边界。 |
| `P/build.rs` | A6 | G7-2 | 编译上述 C shim；不把 PG include 路径或依赖交给 guest。 |
| `P/host_expected_contract_manifest.json` | SHARED | G7-1 | host 合同包 digest 与 parser 坐标；core manifest 不改。 |
| `P/host_runtime_manifest.json` | SHARED | G7-1 | host engine/build 身份、depth/call/handle/SQL caps；core manifest 不改。 |
| `P/host_import_ddl_manifest.json` | SHARED | G7-1 | migration 26 对象、owner、ACL、guard、digest。 |
| `P/sql/schema_v5_host_import.sql` | A6+SHARED | G7-1 | additive catalog/函数/ACL；文件含且只含 `0026_wasm_host_import` step。 |
| `W/host_import.py` | A6 | G7-2/5 | HostImportInvoker 与 host composition factory；不签发 handle、不直接执行任意 SQL。 |
| `W/capability.py` | A6 | G7-3 | 权威上下文声明/重读、绑定 digest；不是 capability authority。 |
| `W/query_log.py` | A6 | G7-4 | query log 只读验证、独立 hash/树归因检查。 |
| `W/languages/c17/host/src/guest.c` | A6 | G7-1/2 | C17 host caller/callee probe；import ABI 精确实现。 |
| `W/languages/c17/host/build.sh` | A6 | G7-1 | 直接消费中央 host expected.wit；双 clean/offline build。 |
| `W/languages/c17/host/toolchain.lock` | A6 | G7-1 | clang/wasm-tools/parser/declaration 精确 pin。 |
| `W/languages/c17/host/README.md` | A6 | G7-1 | 构建、范围、非 production fixture 声明。 |
| `W/languages/rust/host/src/lib.rs` | A6 | G7-1/2 | no_std/no-WASI Rust host caller/callee probe。 |
| `W/languages/rust/host/Cargo.toml` | A6 | G7-1 | host guest crate；不依赖 executor crate。 |
| `W/languages/rust/host/Cargo.lock` | A6 | G7-1 | 可复现离线闭包。 |
| `W/languages/rust/host/build.sh` | A6 | G7-1 | 直接消费中央 host expected.wit；双 clean/offline build。 |
| `W/languages/rust/host/toolchain.lock` | A6 | G7-1 | Rust/wasm-tools/parser/declaration 精确 pin。 |
| `W/languages/rust/host/README.md` | A6 | G7-1 | 构建、return-area/allocator 约束与范围。 |
| `W/vectors/g7-host-world.json` | A6 | G7-1 | world/ABI/admission/approval 正负向量。 |
| `W/vectors/g7-reentry.json` | A6 | G7-2/3 | 调用树、freshness、预算、错误、外部截断向量。 |
| `W/vectors/g7-query.json` | A6 | G7-4 | 注册、RLS、RR、资源帽、日志与 M8-R 互斥向量。 |
| `W/vectors/g7-manifest.json` | A6 | G7-1…4 | 上述向量逐文件 digest、候选坐标和 required IDs。 |
| `T/test_host_import.py` | A6 | G7-1/5 | 合同、默认关闭、生产组合与零执行证明。 |
| `T/test_reentry.py` | A6 | G7-2 | C17→Rust、Rust→C17 的真实同 backend reentry/PG 错误矩阵。 |
| `T/test_g7_capability.py` | A6 | G7-3 | 身份、交集、预算、锁序、跨上下文与外部截断。 |
| `T/test_g7_query.py` | A6 | G7-4 | query/RLS/RR/log 与 RC 互斥。 |
| `T/test_g7_registry.py` | SHARED | G7-1/4 | migration 26 fresh/upgrade/no-op、hole/guard/ACL/probe 27。 |
| `docs/reviews/v29-g7-conformance-matrix.md` | A6 | G7-5 | 分切片、逐 ID、live/static/fixture 分账。 |
| `docs/reviews/v29-g7-deviation-ledger.md` | A6 | G7-5 | 待绑定、延期、未覆盖和范围限制。 |
| `docs/reviews/v29-g7-final-review.md` | A6/独立 reviewer | G7-5 | 只评价同步范围，不自动宣告完整 G7/G8。 |

**语言目录已展开为文件；没有授权在 `host/` 下任意新增生成物、WIT 副本、vendor 或 scratch。** 构建输出只能进入 gitignored 私有 scratch，不进入提交写集。

### 4.2 Modify（未来实施；保持现有入口的 core 分支兼容）

| 路径 | 切片 | 允许的修改与禁止事项 |
|---|---|---|
| `docs/designs/v29-multilang-cordis-agent-2026-12-09.md` | G7-0 | 按 §3 修订 §13.4 写域和 WIT 路径；不重写历史 G2–G6 行。 |
| `P/src/lib.rs` | G7-2 | 装配四个新模块和私有 `_execute_host_step_native`；core `_execute_step_native` 保持原路由。 |
| `P/src/executor.rs` | G7-2 | 抽出共享 fresh Store/Instance/step 调用，按已批准 world 选空 linker 或 host linker；不得放宽 `has_import` 的 core 拒绝。 |
| `P/src/firewall.rs` | G7-2 | 复用 trap/cancel/die 到最外层的传播，支持 host 执行树在 Store 全部释放后重抛；不得把 cancel/abort 变成 guest 可吞错误。 |
| `P/src/resolver.rs` | G7-1 | 将共享 surface 算法参数化为明确合同/world，新增 host wrapper；`canonical_payload` core wrapper 保持字节级行为。 |
| `P/src/trust_chain.rs` | G7-1/3 | 新增 `prepare_host`、host manifest/policy/RR/全身份校验；core `prepare`、常量与关联检查不放宽。 |
| `P/resolver/src/main.rs` | G7-1 | 新增 `admit-host` 精确分支；`surface`/`admit-core` 原分支不变。 |
| `P/admission.py` | G7-1 | 新增 host constants/`inspect_host`/host envelope builder；原 `inspect/build_envelope` core 默认行为不变。 |
| `P/Cargo.toml` | G7-2 | 只增加编译 C shim 所需 build 配置/经审 `cc` 依赖；Wasmtime/parser 版本不变。 |
| `P/Cargo.lock` | G7-2 | 只锁定上述新增 build dependency 及闭包；不得借机升级 engine/parser。 |
| `R/harness_protocol.py` | G7-1/3 | 增加 host ABI/profile 的显式校验分支和 host depth 规则；S1 `ABI_VERSIONS` 行为、budget.depth=1 不变。 |
| `R/harness_attempts.py` | G7-3 | `FrozenTarget` 接受精确 host profile/ABI；保留 attempt/fence/run/fiber/episode 校验，S3/S1 原拒绝不变。 |
| `R/harness_composition.py` | G7-3 | recorder 增加 host profile/ABI 和 `execution_lane="g7"` 的闭集分支；旧 g5/v25 记录不变。 |
| `R/harness_runtime_identity.py` | G7-3 | 从权威行构建 host binding（含 principal/全身份/host contract）；不得从 business payload 补身份。 |
| `R/harness_gateway.py` | G7-3/5 | config 接受精确 host profile/ABI，保留 HostImportInvoker 的 public document/step id；新增 external 错误映射，core G5Invoker 不变。 |
| `R/harness_dispatch.py` | G7-2/5 | composition factory 可注入 HostImportInvoker；T2 增加可选 `required_isolation="repeatable read"`，默认 legacy 行为不变。 |
| `R/harness_runtime_compose.py` | G7-3/5 | 根据权威 host identity 选择 host factory，补齐 principal 与根上下文；S1 工厂选择不变。 |
| `v29/migrations.py` | SHARED | 仅按 §8 变更单：catalog 26、g7 profile/guard/accept、全部 probe 27；唯一编排入口。 |
| `P/migrations.py` | SHARED | 仅登记 version 26 的 registrar declaration；不得新建 loader。 |
| `P/resolver_manifest.json` | SHARED | resolver 源/二进制/build/parser 新 digest；由两轮 clean build 重算，不手写。 |
| `T/test_g5_registry.py`、`T/test_harness_registry.py` | SHARED | 保留历史 profile 精确集，新增 g7 邻接与 probe 27 断言；不改写旧证据。 |
| `v29/README.md` | SHARED | G7-5 最后统一写实际支持、默认关闭、未交付项；不在早先切片宣称完成。 |

### 4.3 明确不需要修改 / 必须保持不动

| 路径/对象 | 冻结理由 |
|---|---|
| `P/contracts/pgagent-fiber-core-1.0.0-fiber/{expected.wit,contract.json,provenance.md}` | core zero-import 合同与原 digest。 |
| `P/{expected_contract_manifest.json,runtime_manifest.json}` | core 单合同/runtime/depth=1 身份；host 使用新 manifest。 |
| `P/src/{runtime.rs,budget.rs,receipt.rs,cbor.rs}` | Engine/cache、core ceilings、execution-only receipt、CBOR 原语义可复用，无需改。 |
| `P/sql/{schema.sql,schema_v2_executor.sql,schema_v3_association_reads.sql,schema_v4_parser.sql,pgagent_wasm--1.0.0.sql}` | 已发布 migration 14/15/16/25 与 install SQL；只能 additive successor。 |
| 所有既有 `T/test_g5_*.py`、`T/test_wasm_executor.py` | 不为 G7 改 case 数、predicate 或 reason/entered；按 §13 原命令重跑。 |
| `W/languages/{c17,rust,moonbit}/**` 既有 core/harness guest、`W/vectors/{golden.json,abi-negative.json,probes.json}` | G6 B 正式树与 golden 不用来“改造成 host 通过”；host 在独立子树。 |
| `R/schema_v2_ready.sql`、`R/guarded_ready_manifest.json` | M8-R RC、七类 debt、锁序与 published replay 合同。 |
| `R/schema_v1.sql` 的 `session_steer`、`R/barrier.py` | M8-C/successor 非同步 G7 功能依赖，不调用、不修改。 |
| `v29/cordis/schema_v1.sql`、`schema_v2*.sql` 及既有 debt/pin/effect writer | 不新增第二 principal/pin/effect/debt authority。 |
| `v29/exec/**`、vendored V25 core | 同步 G7 不实现 dispatch/permit/boundary/compensation。 |
| `R/worker.py`、`R/cordis_sql_driver.py` | 既有 RuntimeWorker/claim 入口可复用；无需为 host 新建 worker。 |
| 历史 G2/G5/G5H/G6 acceptance、matrix/ledger、source binding | 历史候选和分母不改写；G7 新建自己的证据。 |
| `v24/**`、`v25/**`、`v26/**`、`v27/**`、`v28/**` | 只读参考，不作本轮生产写入。 |

---

## 5. Host world、admission 与版本共存

### 5.1 精确 WIT 与目录

host `expected.wit` 逐字采用主设计 §6.1 的形状：

```wit
package pgagent:fiber-host@1.1.0;

world fiber {
  export step: func(input: list<u8>) -> result<list<u8>, string>;
  import invoke: func(handle: u64, op: string, payload: list<u8>)
      -> result<list<u8>, string>;
  import query: func(handle: u64, params: list<u8>)
      -> result<list<u8>, string>;
}
```

即：**一个 export `step`，两个 import `invoke/query`**，不是三个 export。版本共存布局：

```text
P/contracts/
├── pgagent-fiber-core-1.0.0-fiber/   # 原字节冻结
└── pgagent-fiber-host-1.1.0-fiber/   # G7 新增，独立批准
```

`fiber-host` 不是 core 的“宽松超集”：package/version 不同，admission policy 不同，linker 不同，runtime manifest 不同，public SQL entry 不同。未知/缺失/重复 import/export、异版、签名漂移、额外 WASI、async、future/stream/resource 全部拒绝。

### 5.2 host admission 身份

新增拟定坐标（实现时写入合同并计算 digest）：

- ABI：`pgagent:fiber-host@1.1.0#fiber`
- admission profile：`v29-wasm-host-admission-profile-v1`
- Harness target profile：`g7_host_wasm`
- execution lane：`g7`
- host exec envelope：`v29-wasm-host-exec-envelope-v1`
- host runtime manifest：`v29-g7-host-runtime-manifest-v1`

host declaration 仍为 canonical `pgagent:component`，但精确要求：

- `profile = v29-wasm-host-admission-profile-v1`；
- package/version/world 与 host ABI 完全一致；
- `imports = ["invoke","query"]`、`exports = ["step"]`、`capabilities = ["invoke","query"]`（均按 canonical byte order）；
- core declaration 继续是原 profile、空 imports/capabilities、`["step"]`。

### 5.3 四层一致性与批准隔离

1. **manifest ↔ 合同：** host contract.json、host expected manifest、实际 expected.wit bytes 的 package/world/version/parser/digest 一致。
2. **component ↔ world：** pinned Rust resolver 同时检查 raw sections、embedded declaration 与 decoded resolved surface；不能只信文件名或调用者声明。
3. **descriptor/admission ↔ 合同：** artifact/admission 的 `expected_contract_id`、ABI、section/surface/wit digest、profile/context digest 与所选 host 合同一致。
4. **build/approval/attestation ↔ artifact+world：** logical_artifact_id、admission_id、build_id、engine/cwasm/compiler、builder、approval、attestation 全部精确绑定；core approval 不能用于 host。

`expected_contract_register` 可复用现有通用表，但 host 只能由 loader/admin 注册。additive migration 需要让 admission/rejection/approval 的 CHECK 同时接受原 core 与 host profile/context，并保证“profile↔contract”只能上述两种精确组合；旧 core 行保持有效，新行只发当前 parser 0.264。

resolver CLI 增加 `admit-host`，in-process 增加 `resolve_pair_for_contract`；原 `admit-core`/`canonical_payload` 只是固定 core 参数的 wrapper。`resolver_manifest.json` 的 source/binary digest必须在两轮 clean/offline build 后更新，host runtime 固定该新 resolver digest。

### 5.4 语言范围

- 同步 reentry 最小集：**C17 host caller ↔ Rust core callee，以及 Rust host caller ↔ C17 core callee**；再补 host→host 以证明能力交集。
- 既有 C17/Rust/MoonBit core G6 B 回归保持；MoonBit host-world 需另做 allocator、return-area、nested call 资格化，未做前不在 G7 通过集。
- JS/TS 不在本轮范围；G6 原始 A 未满足的状态不被改写。
- host build 直接读取中央 expected.wit，**不复制** core 语言树现有的本地 WIT 模式。

---

## 6. 真实 Harness、native reentry、capability 与 query

### 6.1 生产挂接链与责任

现有链（已核实）：

```text
RuntimeWorker(harness_opt_in=True)
  → PerAttemptHarnessGateway.send
  → _authoritative_context（权威 effects/episode/run/claim 重读）
  → HarnessRuntimeComposition.build
  → compose_harness_dispatch
  → HarnessGateway / T1 SqlAttemptAdmission
  → G5DispatchTransaction（T2 单 writer、单 commit）
  → invoker.invoke_document
  → pgagent_wasm.execute_step
```

G7 在同一链增加精确分支：

1. `harness_runtime_compose._authoritative_context` 额外重读 run 对应 `session_bindings.principal` 和 `principal_id`，要求 run-scoped `tool_call`；principal/request_actor/claim owner 不得由 guest input 提供。
2. `build_attempt_identity` 产生 host binding，包含 principal、run/effect/attempt/fence、fiber/episode/epoch、pin、host contract/descriptor/build/approval/attestation、op/resource/expiry/budget。
3. `HarnessRuntimeComposition.build` 仅在权威 ABI 是 host 时选择 `W/host_import.py` 的 `compose_host_import_dispatch`；S1 继续 `compose_harness_dispatch`。
4. 新 `HostImportInvoker` 实现 `invoke_document`，但只负责构造 host envelope/解析 public document。handle 签发、linker、子执行、SQL、预算扣减都在 native。
5. `G5DispatchTransaction` 新增可选 RR 模式；默认模式与既有 G5H T2 完全一致。T1 prepared 提交后，T2 在 IDLE 上显式开启 RR，再写 dispatched/execute/CAS/settle/terminal，最后唯一 commit。

不修改 `RuntimeWorker`/`CordisSqlDriver`，不把 host import 挂到 `v29/exec/**`，不把 Harness `observe` 扩成 query 后门。

### 6.2 host envelope、handle 发布与子请求重建

`HostImportInvoker` 输入仍是真实 Harness request bytes。native `prepare_host` 要求 closed host envelope，至少含：

- root artifact admission/build/logical id、原 Harness request bytes；
- principal UUID + principal role/request_actor、run/effect/attempt/fence；
- fiber/episode/epoch、driving generation、pin/contract/descriptor/build/approval/attestation digest；
- host policy id/version/digest、请求的有限 callback/query registration ids、root budget；
- 不含 `external_execution_id`，不接受 guest 提供的 principal/attempt/snapshot。

native 验证后用执行树内随机、防碰撞的 `u64` 索引签发 handle。权威映射保存在 native 执行树，u64 不是跨请求 token，也不能跨 attempt/backend/tree 重放。根 guest 收到新的 `v29-g7-host-step-input-v1`：

```text
{ request: 原 Harness request bytes,
  capabilities: [{handle, kind: invoke|query, op, resource_digest}...] }
```

这解决 WIT 没有 enumerate 的问题，同时保证“真实 handle 由 native 签发”。host guest tree 解析该 wrapper；core child 不接收 wrapper。

`invoke(handle, op, payload)` 中 `payload` **仅为 child `call.input`**。native 重建 child Harness request 的 assoc/artifact/budget/expect，禁止 parent guest 注入 child principal/effect/attempt。每个 child 分配新 `step_execution_id` 和 `parent_step_execution_id`；同一 root Cordis attempt 内的库内 child 不伪造新的 Cordis effect/attempt，receipt 用 parent/root/attempt binding 归因。G7-X 的 post-commit 新 step 才创建新 attempt。

### 6.3 callback 注册与 PG 错误防火墙

callback registration 是 loader/admin 特权安装操作，独立于 artifact approval，至少绑定：

- registration id/version、target_kind=`wasm_body|process|provider`、target artifact admission/build/approval/attestation（wasm 时必填）；
- allowed op/key、canonical resource key、principal scope、host contract、registration digest/status/expiry；
- query 不适用 artifact triple，改为 §6.5 的 SQL/role/schema/caps；
- process/provider 只允许用于识别并返回 `external_target_requires_commit`，同步 policy 不授予 dispatch。

**不得直接在现有 Rust host callback 里调用 SPI。** G7-2 的 C shim 约束如下：

1. 每个可能 `ereport` 的 PG 操作在 `P/csrc/host_guard.c` 内以 PG_TRY/PG_CATCH 和 internal subtransaction 包围；C guard 不调用 Rust callback，避免在 PG setjmp 下再夹入 Rust/Wasmtime 帧。
2. child step 的 begin/release/rollback 与每次 query 的 begin/SPI/restore/rollback 是分开的受控 C 调用；Rust 只编排顺序。普通 PG ERROR 在 C 内恢复当前子事务、MemoryContext、ResourceOwner、SPI 栈，复制受限 SQLSTATE/诊断后以值返回。
3. 可恢复错误先在 child/query 子事务外形成诊断，再回 typed error；父错误回滚父业务子事务，失败 receipt 写在该业务边界之外、根事务之内。
4. `QUERY_CANCELED`、die/outer abort 只记录 pending 状态，所有 Store/Instance/Caller 释放后到最外层 `check_for_interrupts`/重抛；FATAL 保留 PostgreSQL 原生终止语义，不承诺 backend 存活。
5. Rust panic/trap 与 PG ERROR 分账；不得用 `catch_unwind` 伪装 PG longjmp 安全，不得让 `siglongjmp` 穿过 Rust/Wasmtime stack。

G7-2 独立 review 必须审查 C/Rust 调用栈和实际故障向量；没有真实 ERROR/cancel 后健康 backend 证据，不得进入 G7-3。

### 6.4 capability、父子交集、预算与锁序

每个 native handle 的权威记录绑定：

`tree/root/step frame、backend_pid、principal、run/effect/attempt/fence、fiber/episode/epoch、pin、contract、op、canonical resource、registration version、expiry、remaining budget digest`。

规则：

- 根调用前从有限 registration 集解析全部可能目标；按现有 artifact approval/share-lock 顺序，再按 canonical resource key 排序预取、去重、重验。未预取目标或动态扩权 fail-closed。
- 子能力 = 父能力 ∩ 当前请求 ∩ 目标 registration；principal/run/fence/pin 不兼容、released pin、过期/retired、op/resource 不符均拒绝。首版不依赖未证明的 teardown 分类能力。
- host child 可继续获得交集后的 handles；core child 没有 import/handle。
- deadline 取较早者，数值帽取较小者；host depth、累计 child calls、handles、fuel、memory/table、input/output/serialization、SQL time/rows/bytes 都受 host runtime cap。core child 自身 budget.depth 仍为 1，树深度由 host frame 单独执法。
- 子实际消耗（包括 trap、PG ERROR、回滚前的 fuel/SQL/bytes/instantiation）计入父余额；子事务回滚不返还预算。深度和累计额度在进入下一层前检查。
- fuel/memory/table/bytes/depth 为 hard；host SQL time 为 cooperative + outer cancel；wall clock 为 coarse epoch；RSS/native heap 只 observed，均不得升级表述。
- handle 在根事务结束、attempt/fence 变化、policy revoke 后的新根执行、backend 复用时无效；旧 guest 保存的数值无权威。

### 6.5 受限只读 query

`query_registrations` 只接受 loader/admin 特权注册，冻结：

- query_handle_digest、单条静态参数化 SQL 与 sql_digest；
- 参数类型/顺序/required 集、结果列类型/顺序/schema digest；
- 固定 fully-qualified `search_path`、执行 role/RLS identity、principal scope；
- time/row/byte cap、registration version/status/expiry。

执行前重新计算 SQL digest，并拒绝任意 SQL、多语句、写 CTE、DDL/DML、volatile/危险函数、未声明 role switch、`SET SESSION AUTHORIZATION`。SQL 在声明 role、`row_security=on`、固定 search_path 下运行；不得在 extension owner/bypass RLS 身份下执行。角色切换只能是已登记且经特权批准的 `SET LOCAL ROLE`，返回前恢复。

参数与结果采用批准的 deterministic schema/codec；超过行/字节/time cap 即失败，不发布截断成功。每次 query 记录：step/query_seq、handle digest、params/result hash、rows/bytes、snapshot_evidence_digest、success/error class、树/attempt binding。`snapshot_evidence_digest` 由 native 对 backend pid、`pg_current_snapshot()`、isolation 和 root id 做 domain-separated hash；同树必须一致，公开报告只发布 digest/计数。

### 6.6 执行树、receipt 与外部截断

新增 `step_execution_links` 只保存关联，不复制 G5 receipt：root/parent/child step id、depth、backend pid、execution_context_digest、snapshot_evidence_digest。根 frame 先于 child 写入，因此没有“parent receipt 尚未存在”的 FK 倒置；`step_receipts` 仍由既有 `step_receipt_append` 写 execution outcome。

普通 child 失败只回滚 child 业务子事务并向父返回 typed error；父处理后可成功。父失败回滚父业务子树，但根失败诊断可在 T2 内提交。外层 T2 abort 则全部事务内事实消失，不补写伪成功。

一旦 invoke 解析为 process/provider/external：

- native 返回 `external_target_requires_commit` 并设置 `must_finish`；后续 import 拒绝，root `Ok` 也转为 denied，guest 不能忽略后继续成功；
- 只提交根失败诊断/Harness failed outcome（若外层无其他错误），作为后续可识别的 committed intent 线索；**不是** ExternalObligation；
- 零 V25 claim、零 obligation、零 boundary、零外呼、零自动 continuation；G7-X 从已提交诊断与原身份另行规划新 attempt。

---

## 7. RR/RC 事务组合路径：写死为“不存在”

### 7.1 唯一 G7 根事务

1. T1 使用既有 authority 并提交 prepared；
2. T2 开始时连接必须 `autocommit=False` 且 IDLE；已有 RC、SERIALIZABLE 或任何外层事务一律拒绝，不能先 `rollback` 把调用者既有写入藏掉；
3. T2 第一条事务控制为 `START TRANSACTION ISOLATION LEVEL REPEATABLE READ`，在首个业务读/写前完成；
4. Python 读取 `current_setting('transaction_isolation')`，native 在 `prepare_host` 再核验 RR、backend pid 与 root 上下文；
5. root/child/query 均同一 backend、同一 RR snapshot；callback 内不得 commit、不得新建业务连接、不得切换隔离级别；
6. T2 末尾唯一 commit；任何错误按既有 T2 rollback/discard 规则处理。

T2 外层可信 Harness 的 event/CAS/`advance_v2` settlement 可以在该 RR 根事务内执行；这与“guest capability 不得调用 writer”是两件事。

### 7.2 M8-R 的真实 RC 合同

- `v29_cordis.g4_report_execution_debt`：`R/schema_v2_ready.sql:319-424`，非 RC 抛 SQLSTATE `25000`（`:337-339`）。
- `v29_cordis.barrier_stage(...,'ready_for_successor')` 的**首次发布**：非 RC 抛 `25000`（`:227-230`）。
- 已发布 stage 的 replay 在 `:169-180` 先返回；该窄例外不扩展到 writer 或首次 ready。
- M8-R 只读回归与 18 表差分入口是 `T/test_g2_successor_ready.py`；G7 复用真实 SQL/快照辅助思想，不修改其 lane 或标记。

### 7.3 强制不混用的机制

1. **能力闭集：** guest 可执行目标只有已批准 wasm invoke 与只读 query；不得注册或间接调用 `g4_report_execution_debt`、`barrier_stage`、`debt_resolve`、`advance/advance_v2`、任意 SQL writer。
2. **根隔离校验：** Python IDLE/RR 与 native RR 双检，RC 外层在执行 guest 前拒绝。
3. **注册闭集：** query SQL validator 拒绝 writer/volatile/未知函数；callback registration 不含 Cordis writer target。
4. **无降级：** 需要 debt、terminal ready、外部结算时返回不适用/截断，不在当前 step 先造债再查询。
5. **撤销与新根：** policy revoke 后新根拒绝；旧根不获得新能力，紧急中止使用 PostgreSQL cancel。

### 7.4 可验收判据

- RC 中先调用真实 dispute writer，再请求 G7：进入 guest 前拒绝，authoritative 18 表与 host 执行/log 表无新增 G7 写入。
- RR 中尝试 dispute writer/首次 ready：真实 SQLSTATE `25000`； published replay 例外仍只限 replay。
- 并发连接在两次 query 之间提交更新：root/child 两次结果仍来自同一 RR snapshot，snapshot digest 相同。
- RR 中尝试 writer 不得因 query registration/SECURITY DEFINER/search_path 间接绕过。
- 测试结束显式 rollback 临时组合事务；调用前已有写入不得计入 G7 差分。

**若未来确需组合：** 只能在 G7-X/后续独立合同中先结束并确认当前 T2 提交，再由 RC writer 在独立事务处理；重新执行 guest 必须分配新 attempt/new root step，保留 lineage，不继承旧 handle/snapshot。同步 G7 不实现该路径。

---

## 8. 必要 SQL、registry 写序与原子落地

### 8.1 additive catalog（规划，不是本次 SQL）

| 对象 | 最小内容/约束 |
|---|---|
| `pgagent_wasm.host_import_policy` | append-only policy id/version、environment=`qualification|production`、host contract/runtime/resolver/native build/callback-set/reentry-evidence/candidate digest、action=`enable|revoke`、supersedes、created_by/at。**migration 不插 enable 行。** |
| `pgagent_wasm.host_callback_registrations` | registration id/version、target kind/artifact approval/op/resource/principal scope/status/expiry/digest；append-only 新版本替代，不原地放宽。 |
| `pgagent_wasm.query_registrations` | §6.5 全绑定；sql_text 仅注册参考，执行前重算 digest；不向 runtime/guest 开放 DML。 |
| `pgagent_wasm.step_execution_links` | step id PK、root/parent id、depth、backend pid、context/snapshot digest；root 先插、parent 自引用、深度/root 约束。 |
| `pgagent_wasm.step_query_logs` | `(step_execution_id,query_seq)` PK、handle/params/result/snapshot digest、rows/bytes/outcome；query_seq `<256`，关联 frame。 |

函数最小集：

- `pgagent_wasm.execute_host_step(bytea)`：独立 SECURITY DEFINER public entry，调用私有 native symbol；core `execute_step` 不改。
- `host_callback_register/revoke`、`host_query_register/revoke`：loader/admin 专用，封闭 envelope、digest 重算和 replay/conflict。
- `host_import_policy_publish/revoke`：loader/admin 专用；production publish 必须绑定完整证据，qualification publish 必须绑定私有 scratch 身份。
- 私有 append/read helpers 只归 extension owner；不向 guest 暴露通用 SQL。

ACL：migration owner 安装对象但不自动启用；`v29_loader_admin` 仅执行注册/策略函数；`v29_wasm_executor`/`v29_runtime` 仅执行各自必需的 host entry；`v29_readonly` 只读批准的审计视图/表；普通 LOGIN、guest、agent 无表 DML、无注册/策略函数、无私有 native symbol。

### 8.2 migration 26 与 profile

在 26 仍为空位时拟定：

- catalog：`MigrationCatalogEntry(26, "0026_wasm_host_import", "wasm", "registrar_file", ("sql/schema_v5_host_import.sql",), (15, 22, 23, 24, 25), True, False, False)`；
- registrar：同 version/name/domain/depends_on/file；
- `G7_REQUIRED_VERSIONS = sorted(G5H_REQUIRED_VERSIONS ∪ {26})`，g1…g5h 原集合不变；
- version 6 永久 deferred hole，不作为依赖；
- 新 `_accept_g7_registry` 验证 fresh/upgrade/no-op、对象/ACL/guard、probe 27 与 cleanup；
- g5/g8s/g5h 的硬编码 unknown 26 同步推 27；不是只改新 g7。

若实施时 26 已被其他线占用，**停止，不抢号、不改历史**；由共享 registry 协调者重定版本和全部 probe。

### 8.3 串行写入顺序

1. §13.4 设计变更单与本计划路径冻结；
2. host 合同/resolver/admission/native host manifest 草案及双 clean build digest；
3. `schema_v5_host_import.sql` + `host_import_ddl_manifest.json` + ACL 完成静态审核；
4. registrar declaration、中央 catalog/profile/guard/accept、probe 27、registry tests **同一串行变更单**；
5. 在 disposable scratch 做 fresh/upgrade/no-op/失败回滚，DDL 与 `schema_migrations` marker 由既有 orchestrator 同事务提交；
6. G7-2…4 仅消费已安装且默认关闭的 catalog，不回改 migration 26；若 schema 必须变化，停止并新裁 additive successor，不能原地编辑已验收 step；
7. G7-5 最后更新 README/matrix/ledger，并两轮 accept g5/g8s/g5h/g7。

`v29/migrations.py` 始终是唯一编排入口；不得新增 Python SQL loader、绕过 guard 的 setup SQL 或测试专用 migration 通道。

---

## 9. 默认关闭、启用、撤销与 G7-X 分界

### 9.1 关闭与启用机制

- **默认：** 无有效 enable policy 即关闭。Python 早拒只用于诊断；native 在 host linker 选择、实例化、每次 callback 前都必须复核固定 policy version/digest。
- **qualification：** 仅私有 disposable cluster，绑定 cluster nonce、candidate/native build、允许测试集和 bootstrap evidence；用于解决“先有 reentry 证据才能 production enable”的循环。不能迁移为 production policy。
- **production 形态：** 绑定 world/contract、native build、engine/runtime/resolver manifest、callback set、完整 reentry/capability/query evidence、候选 commit/tree、独立 review digest。缺一项或漂移即 fail-closed。
- **启用权：** 只有 loader/admin 受控函数；migration 安装不启用，普通角色/env/GUC/test 参数不能启用。禁止 `skip_gate`、公开 enable GUC、免检测试 linker。
- **撤销：** 根开始时读取并锁定 policy；执行树内不扩权。撤销提交后所有新根拒绝，backend 复用也拒绝；紧急中止用 PG cancel，不声称 RR 内即时看见后提交撤销。
- **G7-5 范围：** 只要求 qualification enable 的完整证据和生产 policy 形状/负例；本计划不宣称已执行生产 activation。

### 9.2 零执行证明

策略缺失、未批准、digest 错误、版本漂移、普通角色伪造、直接 SQL 旁路、撤销后重试、backend 复用时，必须同时证明：

- guest entry counter 不增加；
- 无 host callback、无 query、无 child frame、无成功 receipt；
- 无 ExternalObligation/claim/boundary/外呼；
- 合法 core `execute_step` 仍按原路径工作。

### 9.3 G7-X 独立边界

| 行为 | 同步 G7 | G7-X |
|---|---|---|
| wasm-body 嵌套与只读 query | 交付 | 复用但新建执行上下文 |
| 外部目标 | 识别、`external_target_requires_commit`、强制结束 | 消费已提交 intent |
| ExternalObligation | 不创建 | boundary/execute 前独立提交 |
| permit/claim/boundary/IdleGuard/execute | 不进入 | 真实 V25OwnerRuntime |
| continuation | 不提供 | post-commit 新 step/attempt，显式 lineage |
| 父失败后的补偿/unknown | 不宣称覆盖 | reconcile/compensation/unknown debt 独立矩阵 |

---

## 10. 实施切片、前置与 Review 点

| 切片 | 最小交付 | 前置依赖 | 验收矩阵 / Review |
|---|---|---|---|
| **G7-0** 设计与写域 | 本文、输入核实、§13.4 修订草案、共享变更单 | 当前 A6 | 路径无目录级授权；E01–E10 均有处置。**本阶段只做文档。** |
| **G7-1** Host world/admission/registry | 双 world、host manifest/resolver、独立 approval、C17/Rust host build、migration 26/catalog 默认关闭 | G7-0；A3 坐标确认；G6 B 构建输入；共享 registry 排期 | W01–W04、M01、G01；core 零扩权；fresh/upgrade/no-op/probe 27。 |
| **G7-2** Native reentry/firewall | host linker、C guard、fresh child、RR 执行树、C17↔Rust 实调用、错误传播 | G7-1；A3 firewall/fresh/budget 输入；qualification policy | R01–R06、B01；**独立 Review，未过不得进入 G7-3/启用。** |
| **G7-3** Capability/invoke | 权威 principal/pin/effect/attempt、native handle、交集、锁序、嵌套预算、外部截断 | G7-2；A1 所选 G2 证据重绑；A4 所选 Harness identity/claim 绑定 | C01–C05、X01、G02/G03；跨 principal/run/attempt/backend 全拒。 |
| **G7-4** Query/query log | 特权注册、受限 SQL、RLS、RR snapshot、日志、M8-R 反例 | G7-2/3；查询 role/目标核实；共享 registry 已完成 | Q01–Q05、T01/T02；**独立 Review。** |
| **G7-5** 集成与限域关闭 | RuntimeWorker 组合、撤销/零执行、G5/G6/Harness 回归、matrix/ledger/final review | G7-1…4；A3 正式再资格化；全部当前输入重绑 | 全矩阵、两轮 accept、**独立 Review**；只发布同步 G7 结论，无生产 activation 宣称。 |
| **G7-X** 外部 continuation | committed intent、obligation、V25 owner、恢复/补偿、新 attempt | 独立 Deep Plan；B7、必要 G3/G4/Cordis authority | crash/unknown/recovery 独立验收；不是同步 G7 前置或替代项。 |

切片串行；共享文件不能由并行线同时改。每个切片的测试全绿后才进入下一切片，任何红/未跑不记 PASS。

---

## 11. 验收矩阵（计划断言，不是已执行结果）

所有 live 行使用真实 PostgreSQL 18.4、真实 G5/G7 native 和同一 backend；static、fixture、offline CLI、历史证据分别计数。

| ID | 正例 | 必须拒绝/负例与证据 |
|---|---|---|
| W01 core 隔离 | 原 core guest 正常 | core 带 invoke/query/额外 import；合同 digest、实际 inspection、零 guest。 |
| W02 host 精确匹配 | 完整 host 1.1.0 | 错版/缺失/额外/异签名/WASI/async/resource；resolver 阶段与零执行。 |
| W03 独立批准 | host 完整 trust chain | 借 core approval、错 build/attestation/world/resolver；catalog 身份和零 guest。 |
| W04 特权注册 | loader/admin 注册 callback/query | 普通 LOGIN、越权替换、未知 target、直接表 DML；ACL 与零写差分。 |
| R01 真 reentry | C17→Rust、Rust→C17，子结果驱动父输出 | host-mediated 串接/不同 backend 不算；PID、root/parent/child id。 |
| R02 fresh execution | 连续/嵌套目标均 fresh | Store/Instance/guest memory 泄漏；状态探针与 frame 证据。 |
| R03 子局部回滚 | 子 typed error 后父成功 | 子业务事实残留/伪成功；子前后差分、诊断在边界外。 |
| R04 父失败/abort | 成功树一次提交 | 子成功后父失败、根 rollback；无孤儿成功 receipt。 |
| R05 PG callback firewall | 可恢复 ERROR 后同 backend 健康执行 | PG ERROR 穿栈、MemoryContext/ResourceOwner/SPI 污染；SQLSTATE+PID。 |
| R06 cancel | 正常 callback 完成 | 真 cancel/statement_timeout/outer abort；最外层异常、无成功发布、后续健康检查。 |
| C01 身份绑定 | 当前 principal/pin/effect/attempt 合法 | 跨 principal/run/attempt/fence/backend、伪 handle；权威重读和零调用。 |
| C02 权限交集 | 子能力为父子集 | 扩权、过期、released pin、错 op/resource；目标执行计数为零。 |
| C03 锁序 | 预取有限多 key 调用 | 动态扩张/逆序/并发失效；锁 witness、受控顺序、无死锁。 |
| C04 嵌套预算 | at-limit 合法 | depth/fuel/memory/table/bytes/calls/handles 超限；父余额与拒绝阶段。 |
| C05 失败扣预算 | 失败子消耗仍计入 | 反复失败恢复额度；累计账无重置。 |
| Q01 只读注册 | 批准静态 SQL + 合法参数 | 任意 SQL、多语句、写 CTE、volatile/危险函数；digest/schema/拒绝原因。 |
| Q02 RLS/身份 | 声明 role 读取可见行 | 跨主体、未声明 role、search_path 漂移、bypass RLS；独立 LOGIN 对照。 |
| Q03 RR snapshot | 父子两次查询相同 snapshot | 并发提交后读新值；结果与 snapshot digest、提交顺序。 |
| Q04 SQL caps | at-limit | 超行/字节/超时；无截断成功，rows/bytes/SQLSTATE。 |
| Q05 query log | 成功/可恢复失败准确归因 | 错 step/params/tree、rollback 后伪日志；独立重算 hash。 |
| T01 RR/RC 互斥 | 独立 RR query、独立 RC writer | RC writer→G7、RR writer/首次 ready；`25000`、18 表+host 差分。 |
| T02 M8-R 保留 | published replay 原例外 | 例外扩到 writer/首次 ready；真实 SQL 对照。 |
| X01 外部截断 | process/provider 被识别 | guest 忽略后继续成功、直接 dispatch；指定 reason、零 obligation/claim/boundary/外呼。 |
| G01 默认关闭 | core 正常、host 拒绝 | env/GUC/伪策略/直接 SQL；零 guest/callback/query/receipt。 |
| G02 qualification enable | 绑定候选的矩阵执行 | 缺证据/错候选/manifest/普通角色；policy、构建、ACL。 |
| G03 撤销/漂移 | 撤销后新根拒绝 | backend 复用/构建漂移/版本漂移；并发顺序与零新执行。 |
| M01 registry | fresh/upgrade/no-op | hole 6、错 digest、部分 marker、未知 27；profile/DDL/ACL/rollback/cleanup。 |
| B01 G5/G6 回归 | 52/parser-v2、G6 B 原范围通过 | core 扩权、预算降级、旧引擎/offline CLI 混入；argv/exit/count/cleanup。 |

---

## 12. 当前输入坐标与待绑定项

| 输入 | 当前可核实坐标 | 对同步 G7 的关系 |
|---|---|---|
| G2 principal/run/effect/attempt/fence | `R/harness_runtime_compose.py:233-278` 重读 effects/episode/run/claim；`R/harness_runtime_identity.py:74-176` 构造 binding；`R/harness_attempts.py:283-402` 固定 target/attempt。principal 需按 §6.1 补 session binding 权威重读。 | **功能前置，但只需重绑实际消费项。** A1 successor/M9 总结不是替代品。 |
| pin/artifact/host contract | `v29_cordis.harness_identity_get` 在 `v29/cordis/schema_v8_r2.sql:72-138` 走 pin→contribution→install/build binding并拒绝 released pin；当前只返回 S1 所需字段。 | G7-3 需 host 扩展或平行受控 reader，不能伪称现有 S1 reader 已证明 host。 |
| 生命周期/ready | M8-R 32 lanes 已见 `docs/reviews/v29-g2-closure-m8-r.md:194-199`；A2 已交付独立 7/7 live（checks=868、cleanup=pass），但正式 A1/M9 binding 仍 pending，四 deferred parks 仍 open。 | A1 的 SUCCESSOR-READY 正式 binding **非前置**，因同步 G7 不消费 ready；A2 的 M8-C 七格 **非前置**，因不创建 successor。 |
| Wasmtime/parser | `P/Cargo.toml:23-25` =52.0.1/0.264.0；migration 25；`runtime_manifest.json` 有当前 fingerprint/digest。 | A3 是 native 验收硬前置：G7-5 必须对修改后的 native 做正式 G5/52 再资格化，不能只引用历史结果。 |
| G6 B guest | `T/test_multilang*.py`；C17/Rust/MoonBit core；JS/TS NO-GO。 | 只复用 C17/Rust core callee/build 方法；MoonBit/JS host 非前置且未准入。 |
| Harness 组合 | `R/harness_runtime_compose.py`、`harness_dispatch.py`、`harness_gateway.py` 真实 chain；G5H R2 有组合证据。 | A4 需绑定所选 identity/claim/attempt/composition 行；H1–H4 全退出不是前置，但缺真实身份时不能用 fixture 补生产路径。 |
| V25/external | `v29/exec/**` 与 V25 owner 路径存在，但同步 G7 不调用。 | B7 仅 G7-X/外部 settlement 前置；**同步 G7 非前置**。 |

### 定稿前仍须外部绑定的事项

- **A1：** 不是等待 successor binding 全部完成，而是对 G7 实际消费的 G2 principal/pin/effect/attempt/fence 证据做 current-candidate rebinding；若选择消费 ready，才另等 successor-ready binding。
- **A2：** 独立 7/7 live（checks=868、cleanup=pass）已交付，但正式 A1/M9 binding 仍 pending；同步 G7 无依赖。G7-X 若使用 terminal successor continuation，须消费该 A2 证据并完成所需正式 binding，不得再把七格写成未交付。
- **A3：** G7-5 前必须提供修改后 native 的正式 52/parser-v2 live 再资格化；在此之前可写合同和做非验收构建，不能冻结 PASS 候选。
- **A4：** G7-3/5 前绑定实际选用的 Harness identity/claim/composition 与 host artifact 行。
- **B7：** 同步 G7 明确非前置；G7-X 开工前再绑定外部 dispatch/settlement/recovery authority。

---

## 13. 必须保持并通过的回归入口

### 13.0 A3 环境前置（当前 PARTIAL）

隔离 worktree 中的下列 `uv run` 实施命令，必须先显式固定 shim 与主工作区解释器，不能用隔离环境隐式解析结果代替：

```bash
export PATH="$PWD/.v29-uvshim:$PATH"
export UV_PYTHON="/Users/wxl/Projects/pg-agent/.venv/bin/python"
```

实施记录必须保存实际 `PATH`、`UV_PYTHON` 与 `sys.executable`，确认使用上述主 `.venv` 解释器。**A3 当前只有 PARTIAL；cargo 缓存缺失的 5 项必须记为 missing/not_run，不得视为通过或计入全绿。** G7-5 必须在同一显式环境下，对修改后的 native 补跑 A3 及全部相关回归并全绿，才可关闭同步 G7；历史 PARTIAL 或旧 native 结果均不能替代。

以下是**实施期命令**，本次 A6 未执行。所有命令从仓库根运行；live/static 分账，退出码 0 才通过。

### 13.1 G5/core（原断言不改）

```bash
uv run --frozen python v29/tests/test_contracts.py
uv run --frozen python v29/tests/test_g5_expected_contract.py
uv run --frozen python v29/tests/test_g5_resolver_pin.py
uv run --frozen python v29/tests/test_g5_registry.py
uv run --frozen python v29/tests/test_g5_admission.py --live
uv run --frozen python v29/tests/test_g5_role_audit.py --live
uv run --frozen python v29/tests/test_g5_approval.py --live
uv run --frozen python v29/tests/test_g5_trust_chain_matrix.py --live
uv run --frozen python v29/tests/test_g5_cbor_profile.py
uv run --frozen python v29/tests/test_g5_executor_registry.py
uv run --frozen python v29/tests/test_g5_executor_role_audit.py
uv run --frozen python v29/tests/test_g5_executor_trust_chain.py
uv run --frozen python v29/tests/test_g5_executor_budget.py
uv run --frozen python v29/tests/test_g5_executor_firewall.py
uv run --frozen python v29/tests/test_wasm_executor.py --live
uv run --frozen python v29/tests/test_g5_g3_g4_integration.py
uv run --frozen python v29/tests/test_g5_packaging_staging.py
```

必须保留：core zero-import、WASI-off、fresh Store/Instance、trust-chain 全链拒绝、未知 import/export、1 MiB envelope/input/output 限制、fuel/memory/table/bytes/depth=1、compile best-effort/coarse/observed 原分级、trap/ERROR/cancel 防火墙、execution-only receipt 与 reason/entered。

### 13.2 G6 B 与受影响 Harness

```bash
uv run --frozen python v29/tests/test_multilang.py
uv run --frozen python v29/tests/test_multilang_live.py
uv run --frozen python v29/tests/test_harness_lifecycle.py
uv run --frozen python v29/tests/test_harness_dispatch_live.py
uv run --frozen python v29/tests/test_harness_runtime_composition.py
uv run --frozen python v29/tests/test_harness_runtime_identity.py
uv run --frozen python v29/tests/test_harness_runtime_decision.py
uv run --frozen python v29/tests/test_harness_runtime_worker.py
uv run --frozen python v29/tests/test_harness_runtime_smoke_live.py
uv run --frozen python v29/tests/test_harness_attempts.py
uv run --frozen python v29/tests/test_harness_attempts_live.py
```

G6 live 必须仍是 C17/Rust/MoonBit core；host 向量不能计入 G6 golden 分母，offline PATH wasmtime CLI 不能替代 live 52。

### 13.3 registry

```bash
uv run --frozen python -m v29.migrations accept --profile g5
uv run --frozen python -m v29.migrations accept --profile g8s
uv run --frozen python -m v29.migrations accept --profile g5h
uv run --frozen python -m v29.migrations accept --profile g7
uv run --frozen python v29/tests/test_g5_registry.py
uv run --frozen python v29/tests/test_harness_registry.py
uv run --frozen python v29/tests/test_g7_registry.py
```

前三个 profile 的 applied set 必须保持各自历史精确集、probe=27；g7 才含 26。所有 scratch cleanup=pass。

### 13.4 收尾证据

每条证据绑定实际 commit/tree、逐文件 blob SHA-256、engine/parser/resolver/native build、registry profile、完整 argv、lane、退出码、计数、cleanup 与证据文件 SHA-256。失败/未执行/fixture 不得改记 live PASS。G7-2、G7-4、G7-5 独立 review 的 blocker/major 未关闭时，qualification/production enable 均不得发布。

---

## 14. 剩余缺口、停止条件与下一项

当前剩余缺口：

1. A1/A3/A4 的 current-candidate 正式绑定尚未由本计划代替；§12 已区分非前置的 A2/B7。
2. host profile/context digest、WIT/surface digest、host runtime/native build digest必须在实现时计算，本文不预造。
3. C guard 的真实 PG ABI、错误恢复与 cancel 矩阵尚无实现/证据，是 G7-2 最大技术风险。
4. 26 只在基线可用；共享 registry 未串行确认前不得写入。
5. 本计划没有运行任何测试，也没有创建 host artifact、migration、policy 或生产启用记录。

停止条件：需要放宽 core 合同/预算、需要第二套 executor/loader/authority、无法在 C/Rust 边界证明 PG ERROR 安全、无法取得真实 principal/attempt、需要外部 IO 持有打开事务、需要修改 frozen SQL/历史 evidence、26 被占用而未协调、任一相关回归红，均停止对应切片。

**下一项：** 由实施 Orchestrate 先落 §13.4 逐路径修订和共享 registry 顺序确认，再启动 G7-1；不要把本计划当作 G7 PASS 或生产启用凭据。
