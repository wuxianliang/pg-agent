# Supabase Wasm FDW 对 V29 与 V27 的启发

日期：2026-12-13  
状态：外部架构与代码调查；只读，不修改 V29/V27 实现。  
范围：Supabase Wrappers `wasm_fdw`、`postgres-wasm-fdw` 模板、Supabase 2024-08-16 架构博客。

## 1. 来源与证据边界

| 来源 | 固定版本 | 用途 |
|---|---|---|
| [`supabase/wrappers` wasm_fdw](https://github.com/supabase/wrappers/tree/main/wrappers/src/fdw/wasm_fdw) | commit `e42239a8ddfd6b195e40fe9497f2b440a477aeef` | 宿主实现、WIT bindings、HTTP/JWT/time/stats/utils 能力、测试 |
| [`supabase-community/postgres-wasm-fdw`](https://github.com/supabase-community/postgres-wasm-fdw) | commit `54d499e40f2b6e9e2eb926a03fa836e247ff9e6a` | guest 模板、WIT world、routines/types/http/utils/time 接口 |
| [Supabase 博客](https://supabase.com/blog/postgres-foreign-data-wrappers-with-wasm) | 2024-08-16 | 架构意图、public alpha 定位、HTTP JSON 限制 |

本地只读副本位于 `v29/.scratch/external/`；15 个关键文件的 bytes/lines/SHA-256 记录在 `v29/.scratch/g2/supabase-wasm-fdw-source-manifest-20261213.json`，清单 SHA-256 为 `b66cfd8a7bc669d2b602028cd262626d643153b893f9dd9d3fc90b5976e0cabf`。

本报告不把博客的安全表述当作证明，也不把 public alpha 当作生产验收。未运行其 PostgreSQL 扩展、未调用外部数据源、未执行 Wasm。

## 2. 架构摘要

Supabase 的方案是一个 **Postgres 内的 Wasm Component Model FDW 宿主**：

- Host：pgrx 扩展，负责下载/缓存/校验 Wasm、实例化 Component、链接 WIT imports、转换 Postgres 行/列/qual/sort/limit、提供 HTTP/JWT/time/stats/utils。
- Guest：独立 Wasm Component，实现 `init/begin_scan/iter_scan/re_scan/end_scan/begin_modify/insert/update/delete/end_modify`。
- WIT：显式声明 host imports 与 guest exports；模板 world 为 `my-company:example-fdw@0.1.0`，引用 `supabase:wrappers/*@0.1.0`。
- 分发：`fdw_package_url/name/version/checksum`；支持 `file://`、直接 URL、`warg://` registry。
- 版本协商：guest 提供 `host_version_requirement()`，host 用 semver 检查；host 依次尝试 WIT v1/v2 instantiation。

它是“**数据库内同步 FDW 调用模型**”，不是 V29 需要的“**持久 effect + boundary + external executor + evidence/settle 模型**”。

## 3. 对 V29 的启发

### 3.1 应直接借鉴

| 模式 | Supabase 证据 | V29 目标 | 结论 |
|---|---|---|---|
| Component Model + 显式 WIT world | 模板 `wit/world.wit:1-10`；host `wasm_fdw.rs:444-469` | 主设计 §6.1 的 `fiber-core@1.0.0` / `fiber-host@1.1.0` | **借鉴**：WIT 是 V29 G5/G7 的正确 ABI 方向 |
| 宿主与 guest 分离 | `host/mod.rs` 实现 Host traits；guest 只实现 routines | Cordis/Wasm/Exec 分层 | **借鉴**：guest 不持 PG 连接、不直接写库 |
| 显式版本协商 | `wasm_fdw.rs:35-45,473-475`；guest `host_version_requirement` | artifact/ABI/world version compatibility | **借鉴**：load 时拒绝不兼容 guest |
| 窄能力接口 | WIT 将 HTTP/JWT/time/stats/utils 分开 | G7 capability handle 设计 | **借鉴接口形状，不借鉴权限范围** |
| 分阶段调用协议 | `routines.wit:14-34` 的 init/begin/iter/end/modify | step/attempt 生命周期、scan/dispose driver | **借鉴显式阶段，不借鉴同步事务模型** |
| 远端包 checksum 强制 | `wasm_fdw.rs:137-195,554-569` | artifact trust chain | **借鉴 checksum 必需性** |
| 上下文对象 | WIT `context` 暴露 options/quals/columns/sorts/limit | G7 invocation context | **借鉴 typed context** |

### 3.2 必须改造后使用

#### A. WIT world 不能把 Supabase 的宽 host imports 照搬进 G5

Supabase world 直接 import HTTP、JWT、stats、time、utils。V29 G5 的 `fiber-core@1.0.0` 是 zero-import；G7 才开放 invoke/query。

建议：

- G5 只保留 `step(input bytes) -> result bytes`，可增加纯时间/统计等无外部副作用能力，但不得 import HTTP/vault/JWT。
- G7 使用 V29 自己的 capability handle，不复用 `utils.get_vault_secret(secret_id)` 或任意 HTTP URL。
- WIT 版本号与 V29 artifact/ABI/world 合同绑定，不能只用 guest 自报 semver。

#### B. HTTP 能力必须改为 capability-scoped，并且移出数据库事务

Supabase `host/http.rs:38-49` 为每次请求创建 reqwest client，并启用最多 3 次 transient retry；`:67-93` 在 Postgres backend 内同步 `block_on` 发请求。

这与 V29 三条硬规则冲突：

1. 外部 IO 不得发生在数据库事务内；
2. unknown 不得自动重试；
3. 外部动作必须先有 committed boundary、IdleGuard、evidence 与 settle。

建议：

- G7 的 HTTP import 只返回 `external_target_requires_commit` intent；
- 当前 step 提交父事务，V25 post-commit dispatch 才发请求；
- retry 由显式 policy 控制，保持同一 execution/attempt 身份，未知结果只对账不重发；
- host 侧记录 URL digest、status、headers digest、body digest，不把响应正文当 receipt 权威。

#### C. Secret/Vault 不能以字符串直接交给 guest

Supabase `utils.wit:10-11` 与 `host/utils.rs:36-42` 允许 guest 按 id/name 取 vault secret；JWT WIT 还允许 guest 传 private key 给 host 签名。

这会使“沙箱 guest”实际拥有 secret exfiltration 通道。V29 应：

- guest 只持 opaque secret handle；
- host 绑定 principal/run/effect/attempt、allowed audience、expiry、budget；
- secret 仅在受控 host 操作内使用，不返回明文；
- JWT 签名由 host capability 完成，不接收 guest 提供的私钥材料。

#### D. 包分发与缓存必须升级为 V29 CAS/trust chain

Supabase 的正确点：

- 远程 URL 必须 checksum；
- 下载后 SHA-256 校验；
- 本地 `file://` 免 checksum；
- 支持 registry。

不能直接用的点：

- `file://` 允许任意路径；
- `warg://` 路径没有显式 checksum 校验；
- cache hit 只重新 parse component，不重新校验 checksum；
- cache key 不含 checksum；
- `fs::write` 非原子、无 fsync、无权限/symlink 防护；
- URL/name/version 是 server option，不是 approval/attestation 的一部分。

V29 应使用已设计的 `artifact → build → approval → attestation → step receipt` 链，并把 Supabase 的 URL 分发改造成受控 registry/CAS resolver。

#### E. 增加资源限制与结构化失败

Supabase `wasm_fdw.rs:444-452` 只开启 component model；未见 fuel、memory/table limiter、compile/instantiation cap、host SQL cap、nesting cap 或 cancellation epoch。

V29 必须保留主设计 §6.4 的 hard/coarse/observed 分级，不能因 Wasmtime 默认配置而宣称安全。

### 3.3 不应吸取

| 反模式 | 证据 | 原因 |
|---|---|---|
| 把 FDW 同步调用当 V29 执行模型 | `ForeignDataWrapper::begin_scan/iter_scan` 直接在 PG 调用中执行 | 外部 IO 在事务内、无 boundary/evidence/settle |
| 自动 HTTP retry | `host/http.rs:38-49` | 违反 V29 unknown 零自动重试 |
| 任意 URL/header/body | `http.wit:12-24` | SSRF、secret 外泄、capability 逃逸 |
| guest 取 vault secret | `utils.wit:10-11` | 破坏 guest 隔离 |
| guest 传 private key | `jwt.rs:9-35` | secret 进入 guest 内存 |
| 全局 `static mut` + `Box::leak` | 模板 `src/lib.rs:21-35` | 非 fresh instance、非 reentrant、泄漏 |
| 内存行集/cursor 作为扫描状态 | 模板 `src_rows/src_idx:16-18,74-89,121-133` | crash/restart 后丢失，不能做 V29 scanner |
| `re_scan` 直接不支持 | 模板 `:126-128` | V29 scanner 必须可恢复 |
| 写方法空实现 | 模板 `insert/update/delete:140-153` | stub 不应伪装成功 |
| string error | `types.wit:120-121` | 无法表达 typed error/debt/outcome |
| `numeric(f64)` | `types.wit:26` | 精度损失，违反 V29 safe-integer/canonical 模型 |
| JSON 以 string 传递 | `types.wit:33` | 无 canonical bytes/digest 保证 |
| `unimplemented!`/`expect` 处理 guest 输入 | `host/mod.rs:124,369` 等 | guest 可触发 host panic |
| 测试私钥写入 SQL options | `tests.rs:32` | secret 管理反例 |
| 把博客“improved security”当证明 | 博客安全 bullet | public alpha 陈述，不是威胁模型验收 |

## 4. 对 V27 的借鉴意义

V27 已经拥有比 Supabase FDW 更成熟的 runtime 语义：`DispatchIdentity`、`GatewayDispatch`、`ExecutionResult`、`DeliveryCoordinator`、`TerminalCommitBarrier`、`SessionIncarnationIndex`。Supabase 主要能帮助它补“接口与版本化”，不能替换其权威模型。

### 4.1 可借鉴

1. **版本化 provider/executor 合同**
   - Supabase 的 `host_version_requirement` + WIT world 可映射为 V27 `ProviderCapabilities` 的合同版本与兼容矩阵。
   - `RuntimeWorker`/gateway 应声明支持的 contract version，拒绝不兼容 provider，而不是只靠布尔 capability。

2. **显式调用上下文**
   - WIT `Context` 提供 options、quals、columns、sorts、limit。
   - V27 的 `GatewayDispatch` 已有 identity，但可增加 typed `GatewayContext`：principal、session、run、binding_generation、effect/attempt、scope、budget、contract version。

3. **分阶段生命周期**
   - `init → begin → iter → end` 可启发 provider 的 `start → send → status/reconcile → cleanup → close`。
   - V27 `RuntimeWorker.prepare_dispatch/finish_dispatch` 已实现 owner-thread prepare 与 IO worker send 的分离，方向比 Supabase 同步 FDW 更正确，应保留。

4. **fresh instance 与显式 teardown**
   - Supabase 模板的全局实例是反例。
   - V27 `SessionIncarnationIndex`、`ProviderOwner`、`cleanup` 可作为 per-session/per-attempt 实例模型，继续强化冷恢复。

5. **测试替身接口**
   - Supabase 用独立 mock HTTP server 测试 guest/host 集成。
   - V27 已有 `FakeExecutorGateway`；可增加 WIT-like contract tests，验证未知 capability、版本不匹配、context 缺失、cleanup unknown。

### 4.2 不应借鉴

- 不把 V27 provider 改成 Postgres FDW 或 WIT 进程内组件；V27 是 transport-neutral runtime。
- 不引入 `static mut`、`Box::leak`、内存 cursor。
- 不引入自动 HTTP retry；V27 `_reconcile_uncertain` 的 status/reconcile 循环比 Supabase retry middleware 更符合 unknown 语义。
- 不把 secret 放进 provider catalog/context；使用 broker/handle。
- 不把 string error 替换 V27 的结构化 `ExecutionResult`。
- 不把 FDW 的 `iter_scan` 当 session cursor；V27 cursor 必须来自权威事件偏移与 projection-local reset cookie。

## 5. 对 V29 既有缺陷审计的强化

| 既有审计项 | Supabase 证据的强化作用 | 结论 |
|---|---|---|
| G3-05 permit boundary | Supabase WIT 只有值传递，没有 native permit custody | 更不能把 permit JSON 化；V29 native-only 边界正确 |
| G3-10 payload schema | WIT 提供强类型 schema，而 V29 seam 只有 payload key 常量且未在 parse 层使用 | V29 应借鉴 WIT 的显式 schema 纪律 |
| G3-01 canonical codec | Supabase 用 WIT string/serde_json，不是 V29 canonical bytes | 不能复制其序列化；domain codec 分叉仍需裁决 |
| G5-01 trust chain | Supabase 只有 checksum，没有 approval/attestation | V29 信任链更强，不能回退 |
| G5-02 attempt mapping | Supabase 无 effect/attempt/step 映射 | V29 mapping 是必要新增 |
| G5-03 output commitment | Supabase output 是 JSON/string，不是 deterministic CBOR | 不能作为 V29 output profile |
| G5-06 budget/evidence | Supabase 未见 fuel/memory/timeout/receipt 结构 | V29 不能因“用了 Wasmtime”而降低预算门槛 |
| G5-07 role | Supabase host import 可访问 vault，角色边界宽 | V29 receipt writer/executor 分离更严格，应保留并修正伪继承 |
| G4-02 cursor | Supabase `src_idx` 是进程内扫描游标 | 只能作为反例，不能启发 V27/V29 权威 cursor |
| G4-03 request history | Supabase 无 request receipt | V27/V29 的持久 receipt 模型是正确方向 |

## 6. 优先级建议

### V29 P0（G5/G7 前必须）

1. 采用 Component Model/WIT，但冻结 V29 自己的 core/host world，不复制 Supabase 宽 imports。
2. 所有外部 IO 走 V25 boundary/post-commit 路径，禁止 backend 内 reqwest。
3. 禁止自动 retry；unknown 只 status/reconcile。
4. HTTP/vault/JWT 改为 opaque capability handle，绑定 principal/run/effect/attempt/expiry/budget。
5. fuel/memory/table/compile/instantiation/input-output/nesting/cancel 全量预算与故障向量。
6. artifact 分发改为 approval/attestation/CAS，不复用任意 URL/file:// 运行时下载。
7. 结构化 typed error、step receipt、effect/external/step attempt mapping。

### V29 P1（G7 前）

1. capability handle/callback/reentry 与 query snapshot 证据链。
2. WIT v1/v2 兼容矩阵与 golden corpus。
3. host import 错误防火墙，禁止 guest 触发 host panic。
4. registry/cache 原子写、digest 重验、symlink/权限防护。

### V27 P1

1. 为 `ProviderCapabilities` 增加 contract version/兼容矩阵。
2. 增加 typed `GatewayContext`，把 identity、budget、capability scope 一次性传入。
3. 保留并强化 `prepare_dispatch/finish_dispatch` 的 owner-thread/IO-worker 分离。
4. 增加 WIT-like contract negatives：版本不匹配、未知 capability、context 缺失、cleanup unknown。
5. 明确 provider secret broker，catalog/context 不出现明文 key。

## 7. 最终判断

Supabase Wasm FDW 对 V29 的最大价值是 **Component Model/WIT、显式 host/guest 边界、版本协商、分阶段 routines、checksum 分发**；对 V27 的最大价值是 **版本化 provider 合同与 typed invocation context**。

它不应被复制为 V29 的执行引擎，因为其同步 FDW 调用、事务内 HTTP、自动 retry、vault/JWT 直通、全局 guest 实例、内存 cursor、string error 和弱资源限制都与 V29/V27 的核心不变量冲突。

**可借鉴 ABI 与接口纪律；必须重写执行、信任、预算、cursor 与 receipt；拒绝把 public alpha 的架构陈述当作安全证明。**
