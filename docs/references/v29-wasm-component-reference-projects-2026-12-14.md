# V29 Wasm Component 参考项目调研与设计修改建议

日期：2026-12-14  
状态：调研整理；只读研究，不构成 owner 授权，不修改 G0/G1 冻结合同  
研究对象：`wuxianliang/pg-agent` v29 设计稿、G0 冻结件、G2 前置调查，以及若干外部 Wasm Component / Agent 工具项目

---

## 1. 研究范围与版本锚点

### 1.1 本仓库设计输入

已阅读：

- `docs/designs/v29-multilang-cordis-agent-2026-12-09.md`
- `docs/designs/v29-threat-model.md`
- `docs/designs/v29-authority-matrix.md`
- `docs/designs/v29-exec-seam-v1.md`
- `docs/designs/v29-obligation-api-v1.md`
- `docs/designs/v29-retention-restore.md`
- `docs/plans/v29-g2-foundation-adaptation-2026-12-13.md`
- `v29/README.md`

本地研究时 `pg-agent` HEAD：`f5ade90`。

### 1.2 外部项目版本锚点

以下为调研时浅克隆的 HEAD 短哈希，仅用于复核，不表示推荐依赖这些版本：

| 项目 | 本地参考目录 | HEAD |
|---|---|---|
| microsoft/wassette | `ref-wassette` | `8ad5d16` |
| jnicholls/pgwasm | `ref-pgwasm` | `535b533` |
| ashitikov/wasm-sql | `ref-wasm-sql` | `4032e86` |
| actcore/act-spec | `ref-act-spec` | `97d9b74` |
| wasmcp/wasmcp | `ref-wasmcp` | `9fbce02` |

---

## 2. 总体结论

1. **v29 选择 Wasm Component Model 是正确方向**，但当前设计中最重要的 ABI 问题是：§7.1 要求 capability handle “不可伪造”，§14 又否定可序列化 handle，然而 §6.1 的 WIT 却使用 `u64` 传递 handle。`u64` 不是类型系统层面的能力凭据，应改成 Component Model `resource`。
2. 外部项目最大价值不是直接依赖，而是分别补足 v29 的五块设计：**WIT resource capability、artifact admission、PG 内 Wasmtime executor、capability policy、MCP 边界**。
3. `jnicholls/pgwasm` 是 PG 内嵌 Wasmtime 的最直接工程参考，但不能照搬 instance pool，因为 v29 明确要求每个 step/attempt fresh Store/Instance。
4. `wasm-sql` 的价值在于 resource 形状，不在于引入 arbitrary SQL 或独立数据库连接；后者会破坏 v29 的预注册只读查询、快照继承和“插件无 PG 凭据”。
5. Wassette/ACT 对 capability ceiling 和 artifact policy 很有参考价值，但必须防止“agent 直接拉 OCI component 运行”的便利模型绕过 v29 的 artifact approval。
6. `cargo-component` 不应再作为 Rust 推荐路径；应改成 `wasm32-wasip2` native target + `wit-bindgen` + `wasm-tools`。
7. 这些修改不应直接改已签认的 G0/G1 冻结件，而应走 owner 批准的 **G0 addendum / ABI v1.1 change package**。

---

## 3. 项目总表

| 优先级 | 项目 | 链接 | 对 v29 的价值 | 结论 |
|---|---|---|---|---|
| P0 | jnicholls/pgwasm | <https://github.com/jnicholls/pgwasm> | PG backend 内嵌 Wasmtime executor、catalog、policy、error mapping | 重点研究；参考实现，不作生产依赖 |
| P0 | ashitikov/wasm-sql | <https://github.com/ashitikov/wasm-sql> | WIT resource 表达 host-mediated DB 资源 | 重点借 resource 形状；不借 arbitrary SQL/pool |
| P0 | microsoft/wassette | <https://github.com/microsoft/wassette> | component policy、MCP runtime、OCI、permission boundary | 重点研究安全策略；不照搬 agent-driven load |
| P1 | actcore/act-spec | <https://github.com/actcore/act-spec> | embedded metadata、capability ceiling、dCBOR、semantic consent | 协议设计价值高；生态不成熟 |
| P1 | Noorle docs | <https://noorle.com/docs/build/plugins/overview> | admission validation、import allowlist、resource limits | 参考设计；核心不开源 |
| P1 | Bytecode Alliance tooling | <https://component-model.bytecodealliance.org/> | Wasmtime/WIT/wasm-tools/wit-bindgen/wac/wkg | 不是参考项目，是必需底座 |
| P2 | wasmcp | <https://github.com/wasmcp/wasmcp> | component composition → MCP server | 仅在 MCP 暴露时参考 |
| P2 | componentize-py | <https://github.com/bytecodealliance/componentize-py> | Python component pipeline | 未来加 Python 时再用 |
| P2 | jco/componentize-js | <https://github.com/bytecodealliance/jco> | JS/TS component pipeline | G6 独立生态 spike 必查 |
| P3 | WasmAgent | <https://github.com/WasmAgent/wasmagent-js> | signed evidence / audit export | 可选审计导出参考，不进核心 |
| P3 | Splicer | <https://github.com/ejrgilbert/splicer> | component interposition/instrumentation | 后续 observability/policy middleware 再看 |
| P4 | Extism | <https://github.com/extism/extism> | core-module plugin framework | 备选路线，不改 v29 Component Model 方向 |
| P4 | pg_extism | <https://github.com/dylibso/pg_extism> | Postgres UDF Wasm 历史参考 | 实验性，非 Component Model |
| P4 | wasmer-postgres | <https://github.com/wasmerio/wasmer-postgres> | 早期 PG Wasm 扩展 | 历史参考，不适合 v29 |
| P4 | wasi-pg-client | <https://github.com/Djudicael/pg_client> | guest 直连 Postgres | 与“插件无 PG 凭据”方向相反 |
| P4 | Spin/wasmCloud | <https://www.spinframework.dev/> / <https://wasmcloud.com/> | 分布式/边缘应用平台 | 首版不需要 |

---

## 4. 分项目调研结论

## 4.1 jnicholls/pgwasm

链接：

- GitHub：<https://github.com/jnicholls/pgwasm>
- 架构文档：<https://github.com/jnicholls/pgwasm/blob/main/docs/architecture.md>
- WIT→PG 类型映射：<https://github.com/jnicholls/pgwasm/blob/main/docs/wit-mapping.md>

### 已核实事实

- 项目是 PostgreSQL extension，目标是把 WebAssembly components/modules 绑定为 SQL-visible functions。
- 使用 Wasmtime；Component Model 是一等路径，core module 是 degraded path。
- 文档明确描述了 catalog tables、on-disk artifacts、shared memory、load/unload/reload/reconfigure lifecycle。
- Engine 配置包括 component model、epoch interruption、fuel、禁用 wasmtime 默认 compilation cache、关闭 parallel compilation。
- 每次调用创建 fresh `Store<HostState>`，但 instance 可池化复用。
- 有 `StoreLimits`、fuel、epoch deadline、WASI GUC 默认关闭、模块级 policy narrowing。
- trap/error 映射明确：`Interrupt` → timeout/query canceled，`OutOfFuel` → resource limit，其他 trap → external routine exception。
- `.cwasm` 反序列化前检查 engine compatibility hash / precompiled file 类型。
- WIT→PostgreSQL type mapping 很完整：record/variant/enum/flags/list/option/result 等。

### 对 v29 的帮助部位

主要帮助：

- 主设计 §6 `pgagent_wasm`
- §6.2 执行语义
- §6.4 预算
- §11.3 sandbox 基线
- G5/G6 实现与验收

### 可借鉴内容

1. PostgreSQL extension 内嵌入 Wasmtime 的工程结构。
2. catalog/artifact/runtime state 分离。
3. fuel、epoch、StoreLimits 的具体落地。
4. trap/error/SQLSTATE 映射表。
5. GUC 全局默认 + module-level narrowing 的权限模型。
6. compiled artifact compatibility hash。
7. WIT→PG 类型映射，作为未来 SQL-visible plugin function 的参考。

### 不应照搬内容

- **instance pool**。v29 主设计明确要求每个 step、每个 attempt fresh Store/Instance。pgwasm 虽然每次 fresh Store，但 instance 可复用；这与 v29 口径不同。
- SQL-visible UDF 自动注册不是 v29 首版核心。v29 插件调用应通过 Cordis/capability，而不是让插件直接变成普通 SQL 函数。
- `pgwasm:host/query` 的 SPI 查询接口不能直接照搬；v29 必须保持预注册只读查询、snapshot/budget/schema 绑定。

### 对设计稿的建议修改

在 §6.2/§6.4 增补实现级约束：

- 可共享 immutable Engine/Component/cwasm；
- 不可共享 Store/Instance；
- 每个 step/attempt fresh Store/Instance；
- Wasmtime Config 显式记录 component model、fuel、epoch interruption、cache policy、parallel compilation policy；
- trap 分类写入 receipt：fuel exhaustion、epoch/interrupt、guest trap、host error、cancel；
- cwasm 必须使用 engine compatibility hash，不兼容时拒绝或重编译，不得盲目反序列化。

### 需要进一步核实的问题

1. pgwasm 的 trap/error 映射在真实 PostgreSQL backend crash/cancel 矩阵中是否覆盖 v29 的 `QUERY_CANCELED`/`FATAL`/outer abort 口径？
2. `fresh Store + pooled Instance` 与 `fresh Store + fresh Instance` 的性能差是否足够大，是否值得为性能重新讨论 v29 的 fresh-instance 不变量？
3. pgwasm 的 `.cwasm` compatibility handling 是否可直接移植到 v29 的 artifact trust chain？
4. pgwasm 的 policy narrowing 是 GUC∩JSON options；v29 是否需要更严格的 PG catalog/approval 版本化 policy，而不是 GUC 动态配置？
5. pgwasm 对 nested composites 的支持限制是否影响 v29 未来 SQL-visible plugin function 的类型映射？

---

## 4.2 ashitikov/wasm-sql

链接：

- GitHub：<https://github.com/ashitikov/wasm-sql>
- crates.io：<https://crates.io/crates/wasm-sql>

### 已核实事实

- 项目是 Wasmtime host capability，用 Component Model/WIT 让 guest 访问 SQL 数据库。
- WIT 中有 `pool`、`connection`、`transaction`、`query`、`query-results` 等 resource/interface。
- `transaction`/`connection` 是 WIT resource，drop 默认 rollback/release，体现资源生命周期。
- query executor 可以是 pool、connection 或 transaction。
- 支持 PostgreSQL/SQLite codecs，MySQL planned。
- 项目很新、很小，不应当作生产级依赖。

### 对 v29 的帮助部位

主要帮助：

- §7.1 Capability Handle
- §7.2 Query Handle
- G7 Host Import WIT 设计

### 可借鉴内容

1. 用 WIT `resource` 表达 host-mediated 资源，而不是整数 handle。
2. resource 生命周期：drop/close/rollback/release 的语义。
3. query result 可以作为 resource/cursor，而不是一次性 `list<u8>` 返回。
4. host 端可以把资源绑定到执行上下文、budget、快照和权限。

### 不应照搬内容

- `execute_raw` / arbitrary SQL。
- guest 可见的 connection pool。
- 独立 transaction/connection 语义。
- 插件直接持有数据库连接能力。

这些都会破坏 v29 的以下设计约束：

- 插件不持 PG 凭据；
- 只允许预注册只读查询；
- query 在调用者事务快照内执行；
- 禁止任意 SQL、多语句、写 CTE、volatile/危险函数。

### 对设计稿的建议修改

把 `fiber-host@1.1.0` 从 `u64` handle 改成 resource 形式。概念草图：

```wit
package pgagent:fiber-host@1.1.0;

interface host {
  resource capability-handle;
  resource query-handle;

  invoke: func(
    handle: borrow<capability-handle>,
    op: string,
    payload: list<u8>
  ) -> result<list<u8>, string>;

  query: func(
    handle: borrow<query-handle>,
    params: list<u8>
  ) -> result<list<u8>, string>;
}

world fiber {
  import host;
  export step: func(input: list<u8>) -> result<list<u8>, string>;
}
```

同时保留 v29 的 query 约束：

- query handle 创建时绑定 SQL digest、参数 schema、返回 schema、snapshot identity、search_path、RLS、time/row/byte cap；
- result 可以是 resource/cursor；
- transaction/attempt 结束后 resource 必须失效；
- 不引入 raw SQL/pool/独立 transaction。

### 需要进一步核实的问题

1. 在目标 `wasm-tools`/`wit-bindgen` 版本中，imported interface 内定义 resource、host 注入 resource 的确切 WIT 语法和 wasmtime linking 方式是什么？
2. `borrow<resource>` 在跨 canonical ABI 调用时的所有权/生命周期如何保证？host 能否强制 attempt 结束后失效？
3. resource 是否真的满足 v29 所需“不可伪造、不可序列化、不可跨 attempt 重放”？需要 G7 spike 证明。
4. query result resource/cursor 是否会让 reentry/cancel 更复杂？大结果集是否值得 v1 引入，还是继续 bytes cap？
5. wasm-sql 的 async/component-model-async 依赖是否与 v29 in-backend synchronous executor 冲突？大概率不能照搬 async 语义。

---

## 4.3 microsoft/wassette

链接：

- GitHub：<https://github.com/microsoft/wassette>
- 文档：<https://microsoft.github.io/wassette/>
- Microsoft 介绍：<https://opensource.microsoft.com/blog/2025/08/06/introducing-wassette-webassembly-based-tools-for-ai-agents/>

### 已核实事实

- Wassette 是 Microsoft 开源的 security-oriented runtime，用 Wasmtime 运行 WebAssembly Components，并通过 MCP 暴露为 tools。
- 项目自称 early development，但活跃度和采用度在这些项目中最高。
- 支持从本地、HTTP、OCI registry 加载 component。
- 有 per-component policy，覆盖 network/storage/environment。
- 近期 release 强化了默认拒绝：publisher-supplied OCI policy 默认不被信任，未显式批准时不给 env/secrets。
- 架构流程包括：load component → compile → extract WIT → generate JSON schema → register tool → apply policy → instantiate/call。

### 对 v29 的帮助部位

主要帮助：

- §5.1 Plugin Manifest
- §6.3 Artifact Trust Chain
- §8.6 Process Profile
- §9/L4 MCP 边界
- G3 process security / G5 admission / L4 MCP adapter

### 可借鉴内容

1. per-component policy 形状：network/storage/environment 分离。
2. deny-by-default 和 policy-free execution 默认无 env/secrets。
3. publisher-supplied policy 默认不信任，必须 operator 明确批准。
4. component tool schema 自动生成与 MCP tool boundary。
5. load/attach-policy/detach-policy/get-policy 的 operator lifecycle。

### 不应照搬内容

- agent 通过聊天直接加载 OCI component。
- MCP server 自己成为插件安装/审批权威。
- 组件附带的 policy 自动生效。

这些与 v29 冲突：v29 的 artifact 必须批准、不可变、可审计，PostgreSQL 是唯一语义权威。

### 对设计稿的建议修改

在 §9/L4 增加 MCP adapter 边界：

- MCP server 不得直接 load/install/approve component；
- MCP tool list 只能来自已 install+approved 的 Cordis contribution；
- MCP tool call 必须进入 Cordis/V29 run/effect/capability 路径；
- agent 不得通过 MCP 修改 policy 或 attach publisher-supplied policy；
- publisher-supplied policy 最多是 evidence，默认不信任，必须 operator/loader 批准。

在 §5/§6 trust chain 中补充：

- artifact embedded policy/capability declaration 是 ceiling；
- loader approval 和 operator policy 只能收窄；
- 任何 publisher-supplied policy 默认不生效；
- policy digest 必须进入 approval evidence。

### 需要进一步核实的问题

1. Wassette 的 policy schema 是否能覆盖 v29 process profile 的 argv/env/cwd/fd/process-group 细粒度要求？大概率只能部分覆盖。
2. Wassette 对 component imports 的静态 inspection 做到什么程度？能否作为 v29 admission validation 实现参考？
3. Wassette 的 tool schema 生成是否适合 v29 bytes/CBOR envelope，还是只适合 JSON-schema MCP tools？
4. OCI artifact/policy signing 的 trust chain 与 v29 approval/attestation 如何对齐？需要具体比较 cosign/sigstore/in-toto 模型。
5. Wassette 自身仍 early development；哪些部分已经完成测试，哪些只是设计文档？

---

## 4.4 ACT / actcore

链接：

- 组织：<https://github.com/actcore>
- 规范仓库：<https://github.com/actcore/act-spec>
- 网站：<https://actcore.dev/>

### 已核实事实

- ACT（Agent Component Tools）是把工具打包成 Wasm Component 的协议/工具链方向。
- 组件 metadata 存在 WASM custom section `act:component`，host 可不实例化 component 就读取 name/version/capabilities。
- capabilities declaration 是组件侧 ceiling；effective policy 是 `user_policy ∩ component_declaration`。
- `wasi:filesystem`、`wasi:http` 等有 positive-only allow 规则。
- ACT 使用 deterministic CBOR，并明确 host 负责 canonicalization 和 schema validation。
- ACT Sessions 定义了 open/use/close/session-id propagation。
- ACT Consent 定义了 semantic capability 的 declaration/grant/ask/deny 决策顺序。
- ACT 仓库和生态很新、采用度低；不能说成熟。

### 对 v29 的帮助部位

主要帮助：

- §5.1 Plugin Manifest
- §5.2 Body Descriptor
- §6.1 deterministic CBOR / ABI
- §7 capability ceiling
- OperatorApprovalService 的 semantic approval 规则
- 未来 MCP/streaming/session 设计

### 可借鉴内容

1. embedded metadata/custom section。
2. capability ceiling 的数学模型：`artifact declaration ∩ operator grant`。
3. semantic class 不允许 wildcard declaration。
4. `ask` 无人工通道时必须降级为 `deny`。
5. 对组件返回统一 `deny`，不暴露是 undeclared、denied 还是 no-channel，避免探测 policy。
6. host canonicalizes component-produced CBOR。

### 不应照搬内容

- 完整 ACT session/tool streaming 模型不宜进入 v29 v1。
- ACT 不是成熟生态，不应成为外部依赖。
- consent 是绑定 cooperating component 的语义层，不是 sandbox；不能替代 physical capability 控制。

### 对设计稿的建议修改

在 §5.1/§5.2 增加 artifact embedded metadata 要求：

```text
pgagent:component custom section:
  name/version
  world/package/version
  requested physical capabilities
  requested semantic capabilities
  tool metadata
```

安装/approval 时必须验证：

```text
effective capability =
  artifact-declared ceiling
  ∩ loader-approved manifest
  ∩ operator/deployment policy
```

在 §6.1 明确 deterministic CBOR profile：

- integer shortest encoding；
- map keys sorted by encoded bytes；
- no indefinite-length items；
- no duplicate keys；
- host canonicalizes guest-produced CBOR before evidence/receipt。

在 OperatorApprovalService 中吸收 ACT Consent 的决策顺序，但 v1 不把 consent 作为 guest-imported API：

1. artifact 未声明 → hard deny；
2. operator grant 只能收窄；
3. semantic approval 的 class/key/decision 全量进审计；
4. 无人工通道时 ask → deny；
5. 对组件返回的拒绝不区分具体拒绝原因。

### 需要进一步核实的问题

1. ACT 的 custom section 格式是否适合直接借用到 `pgagent:component`，还是只需要借用思想、自定义 v29 schema？
2. ACT 的 dCBOR 规则与 v29 目前“deterministic CBOR profile”是否完全一致？需要逐条比对。
3. `std.capabilities` 的 positive-only declaration 是否能表达 v29 的 process/capability/invoke/query 语义？可能需要 v29 自己的 namespace。
4. ACT Consent 的 `key` 是 component-chosen；v29 是否应让 host/Cordis 生成或约束 key，避免 key 与实际动作不一致？
5. ACT session 模型与 v29 fresh step/attempt 模型是否冲突？如果要支持 stateful external resource，是否应另立 v1.5/v2 milestone？

---

## 4.5 Noorle

链接：

- 插件运行文档：<https://noorle.com/docs/build/plugins/overview>
- plugin examples：<https://github.com/noorle/plugin-examples>

### 已核实事实

- Noorle 是 managed MCP gateway/platform，不是开源核心 runtime。
- 文档明确说明插件是 WASI Preview 2 component，运行在 Wasmtime sandbox。
- admission validation 包括：必须是 Component Model binary；imports 必须在限定 WASI prefix 内；至少一个 callable export；大小超限警告/限制。
- tool discovery 从 component exports 自动发现。
- 有内存、CPU、网络、filesystem 等 sandbox/resource limits。

### 对 v29 的帮助部位

主要帮助：

- §6.3 Artifact Trust Chain
- G5 admission validation vectors
- §12 observability/resource limits

### 可借鉴内容

1. admission validation 独立成阶段。
2. import prefix/allowlist。
3. export callable 检查。
4. size/resource cap。
5. operator-facing effective policy visibility。

### 不应照搬内容

- 平台核心不开源，无法验证实现细节。
- 不能把 Noorle 当依赖或生产证据。
- Noorle 的通用插件平台目标不同于 v29 的 PG 权威 Cordis 生命周期。

### 对设计稿的建议修改

§6.3 应增加“安装/批准时静态 admission”和“执行时 runtime verification”两阶段，并把 admission digest 写入 PG catalog。

### 需要进一步核实的问题

1. Noorle 文档中的 nine WASI prefixes 是否与 v29 zero-import/WASI-off 策略兼容？v29 需要更严格的闭集。
2. export callable 的具体检查方式能否用 wasm-tools/component type inspection 复现？
3. import digest 是否应包含版本号精确值，而不是 prefix？
4. size cap、type depth、export count 的合理阈值需要通过 G5 spike 测定。

---

## 4.6 wasmcp

链接：

- GitHub：<https://github.com/wasmcp/wasmcp>
- Spin 相关文章：<https://spinframework.dev/blog/mcp-with-wasmcp>

### 已核实事实

- wasmcp 是 WebAssembly Component Development Kit for MCP。
- 可以把多个 tool components compose 成一个 MCP server。
- 支持 Rust/Python 等生成模板、registry、composition。
- 项目较小，但方向真实存在。

### 对 v29 的帮助部位

主要帮助：

- §3 L4 MCP adapter
- 未来 component composition/deployment 工具链

### 可借鉴内容

1. component→MCP tool catalog 的映射。
2. 多 component composition 工程经验。
3. registry/package/version 管理思路。

### 不应照搬内容

- 不应让 wasmcp composed server 成为第二个插件控制面。
- 不应绕过 Cordis install/approval/run/effect/event 权威。
- v29 首版不需要把多个插件静态 compose 成一个 component。

### 需要进一步核实的问题

1. wasmcp 的 composition 是 build-time 还是 runtime？对 v29 artifact immutability 有何影响？
2. MCP tool schema 与 v29 bytes/CBOR envelope 是否需要 adapter 层？
3. 如果 v29 对外暴露 MCP，是直接在 L3/L4 实现 adapter，还是生成/复用 component composition 工具？

---

## 4.7 Bytecode Alliance 工具链

链接：

- Component Model 文档：<https://component-model.bytecodealliance.org/>
- Wasmtime：<https://github.com/bytecodealliance/wasmtime>
- wasm-tools：<https://github.com/bytecodealliance/wasm-tools>
- wit-bindgen：<https://github.com/bytecodealliance/wit-bindgen>
- wac：<https://github.com/bytecodealliance/wac>
- componentize-py：<https://github.com/bytecodealliance/componentize-py>
- jco：<https://github.com/bytecodealliance/jco>
- WASI security：<https://wasi.dev/security>

### 结论

这些不是“可选参考项目”，而是 v29 必须掌握的底座。

关键设计修正：

- Rust 不应再走 `cargo-component`。
- 应改为 `wasm32-wasip2` native target + `wit-bindgen` + `wasm-tools`。
- `wasm-tools component wit` / validation 可用于 admission evidence。
- `wac` 只在确有需要时做 component composition，不是 v29 首版核心。
- `wkg`/OCI/cosign 可作为分发与签名供应链参考。

### 需要进一步核实的问题

1. 当前选择的 wasmtime/wit-bindgen/wasm-tools 版本组合是什么？必须锁定并写进 toolchain.lock。
2. `wasm32-wasip2` 对 v29 所需 resource/import/export/async 的支持程度是否足够？
3. JS/TS 的 `jco/componentize-js` 是否能满足 v29 core world 和 host world？这是 G6 最大 open risk。
4. Rust native target 生成 component 的流程是否完全替代 cargo-component 的 metadata/adapter 能力？哪些步骤需要 `wasm-tools component new` 补齐？

---

## 4.8 其他项目

### WasmAgent

链接：<https://github.com/WasmAgent/wasmagent-js>

结论：

- 可参考 signed evidence / audit record / compliance trace。
- 对 v29 核心插件模型帮助有限，因为 v29 已经有更强的 PG 权威 ledger/evidence 设计。
- 可作为未来跨系统审计导出格式参考，不应改核心。

待核实：

- AEP record 是否能映射 v29 execution/attempt/evidence/debt identity？
- 签名证据导出是否会泄漏 prompt/content/DSN？需要 redaction schema。

### Splicer

链接：<https://github.com/ejrgilbert/splicer>；论文：<https://arxiv.org/abs/2610.38682>

结论：

- Component interposition/instrumentation 有研究价值。
- 可用于未来审计、监控、policy middleware。
- 不进入 v29 v1 设计。

待核实：

- interposition 是否会影响 artifact digest 和 trust chain？若改写 component，如何保持批准语义？
- 是否能在不改写 artifact 的情况下做 host-side observation？

### Extism / pg_extism / wasmer-postgres / wasi-pg-client

结论：

- Extism 是成熟 plugin framework，但偏 core module/自宿主 host function，不具备 Component Model/WIT resource 的原生强类型能力模型。
- pg_extism 是实验性 Postgres UDF 方案，非 v29 路线。
- wasmer-postgres 是早期历史项目，不适合 v29。
- wasi-pg-client 让 guest 直连 Postgres，与“插件无 PG 凭据、host-mediated DB capability”相反。

这些项目不建议导致 v29 设计修改。

---

## 5. 汇总：设计稿建议修改清单

以下修改建议应按 owner 批准的 addendum/change package 处理，不应直接修改已冻结合同。

### 5.1 ABI v1.1：capability/query handle 改为 WIT resource

优先级：P0

修改部位：主设计 §6.1、§7.1、§7.2；G7 gate。

核心变更：

- 删除 `handle: u64`；
- 引入 `resource capability-handle` / `resource query-handle`；
- host 在 instantiation/linking 时注入；
- 绑定 principal、run/effect/attempt、fiber/episode、allowed op、resource scope、expiry、budget；
- attempt 结束后失效；
- 不可序列化、不可跨 attempt 重放。

### 5.2 Artifact embedded capability declaration

优先级：P0

修改部位：§5.1、§5.2、§6.3。

核心变更：

- component binary 内嵌入 `pgagent:component` metadata/custom section；
- 内容包括 world/version、physical capabilities、semantic capabilities、tool metadata；
- install/approval 时验证 embedded declaration 与外部 manifest 的关系；
- 加入 `component_imports_digest`、`component_exports_digest`、`embedded_capabilities_digest`、`policy_digest`。

### 5.3 Admission validation 独立成阶段

优先级：P0

修改部位：§6.3、G5 vectors。

核心变更：

安装/批准时静态 admission：

1. 必须是 Component Model binary；
2. imports/exports 可抽取、可 digest；
3. world/package/version 精确匹配；
4. imports 必须在批准闭集；
5. capability ceiling 不被 approval 扩大；
6. size/type depth/export count 上限；
7. digest 写入 PG catalog。

执行时 runtime verification：

1. artifact/source/cwasm digest；
2. engine/compiler compatibility；
3. approval/attestation binding；
4. fresh Store/Instance；
5. budget/limiter 配置。

### 5.4 G5 executor 吸收 pgwasm 工程细节

优先级：P0

修改部位：§6.2、§6.4、G5。

核心变更：

- Wasmtime Config 明确写入设计；
- fuel/epoch/StoreLimits/error mapping 具体化；
- cwasm compatibility hash；
- catalog/artifact/runtime state 分离；
- 不采用 instance pool。

### 5.5 Query handle 保持预注册只读查询

优先级：P0

修改部位：§7.2、G7。

核心变更：

- 只借 wasm-sql resource 生命周期；
- 不引入 arbitrary SQL/pool/独立 transaction；
- result 可以是 resource/cursor；
- attempt/transaction 结束后失效。

### 5.6 Rust 工具链纠错

优先级：P1

修改部位：§6.5、G6。

核心变更：

```text
Rust = wasm32-wasip2 native target + wit-bindgen + wasm-tools
```

不再写 `cargo-component` 作为推荐路径。

### 5.7 MCP adapter 边界

优先级：P1

修改部位：§3、§9、L4 公共入口。

核心变更：

- MCP 只是 transport adapter；
- 不得 load/install/approve component；
- tool list 只能来自 approved Cordis contribution；
- tool call 必须进入 Cordis/V29 run/effect/capability；
- publisher-supplied policy 默认不信任。

### 5.8 physical/semantic capability 分层

优先级：P1

修改部位：§11 threat model、OperatorApprovalService、G7/G8。

核心变更：

```text
physical capability:
  wasi:filesystem / wasi:http / env / sockets / process

semantic capability:
  invoke / query / compensation / destructive-effect / provider-action
```

采用 ACT 的 ceiling/grant/audit/deny 规则，但 v1 不把 consent 作为 guest-imported API。

---

## 6. 建议的新增变更包

建议形成以下 owner 批准文件，而不是直接改 G0 冻结件：

1. `v29-fiber-host-wit-v1.1`  
   resource capability/query handle ABI。

2. `v29-wasm-admission-v1`  
   静态 admission、digest、catalog evidence、negative vectors。

3. `v29-capability-policy-v1`  
   artifact ceiling ∩ approval ∩ operator policy；physical/semantic capability 分层。

4. `v29-mcp-adapter-v1`  
   MCP transport-only 边界；禁止 agent-driven install/load/policy mutation。

5. `v29-toolchain-correction-v1`  
   Rust/JS/TS 工具链版本、wasm-tools/wit-bindgen/jco spike 要求。

---

## 7. 建议的研究顺序

如果逐项深入研究，建议按以下顺序：

1. **Bytecode Alliance Component Model/WIT/wasmtime**  
   先确认 resource、borrow/own、imported interface、canonical ABI 的真实语法和生命周期。

2. **wasm-sql**  
   看 `wit/executors.wit`、`wit/query.wit`，重点研究 resource 形状，不看 SQL 功能本身。

3. **jnicholls/pgwasm**  
   看 `docs/architecture.md` §4、§6、§7、§9、§11–§13，重点看 PG backend executor 与 policy/error mapping。

4. **ACT spec**  
   看 `ACT-SPEC.md` §3.2、§6、§7，`ACT-CONSENT.md` §3–§8，重点看 custom section、capability ceiling、dCBOR、semantic consent。

5. **Wassette**  
   看 `docs/design/permission-system.md`、architecture、policy/reference，重点看 per-component policy 和 MCP boundary。

6. **Noorle docs**  
   看 admission validation/resource limits，提取静态准入 checklist。

7. **wasmcp/jco/componentize-py**  
   只在确定 MCP adapter 或多语言 pipeline 时深入。

---

## 8. 最关键的待核实问题清单

### 8.1 ABI/resource 必须 spike 验证

1. WIT resource 在 imported host interface 中的准确语法和 wasmtime host 实现方式。
2. host 注入 resource 后，guest 是否确实无法伪造、复制所有权或跨实例使用。
3. `borrow`/`own` 生命周期与 attempt 结束后的失效语义。
4. resource 是否能在 reentry/nested invoke 中保持 budget/capability meet。
5. 现有 `u64` 方案能否被安全补救；如果不能，ABI v1.1 是否必须在 G5 前冻结。

### 8.2 PG 内 Wasmtime executor 必须 spike 验证

1. fresh Store/Instance 的真实性能成本。
2. PG ERROR 是否能做到不穿透 wasmtime/Rust stack；`PG_TRY/PG_CATCH` 边界如何与 Rust panic/trap 交互。
3. query cancel/epoch interrupt/fuel exhaustion 是否都能在真实 PostgreSQL 18 backend 中稳定复现。
4. `.cwasm` compatibility hash 与 PostgreSQL/Wasmtime 升级流程。
5. instance pooling 是否坚决不用；若性能不足，是否有不破坏 fresh semantics 的优化。

### 8.3 artifact admission/policy 必须核实

1. `pgagent:component` custom section 的 canonical encoding 与 digest 规则。
2. imports/exports digest 是否足以代表 capability surface。
3. embedded declaration 与外部 manifest 不一致时的裁决规则。
4. operator approval 是否能覆盖 semantic capability，而不造成 prompt fatigue。
5. publisher-supplied policy 默认不信任如何实现：拒绝加载、忽略、还是作为 evidence-only？

### 8.4 MCP adapter 必须核实

1. v29 是否需要 v1 暴露 MCP；若是， MCP tools 与 Cordis contribution 的映射粒度是什么。
2. MCP tool arguments 是 JSON schema 还是 dCBOR bytes envelope。
3. MCP 是否只读 session verbs，还是允许 tool invocation。
4. MCP server 崩溃/重启后的 run/cursor/evidence 恢复路径。

### 8.5 工具链必须核实

1. Rust `wasm32-wasip2 + wit-bindgen` 完整构建 component 的最小可复现 pipeline。
2. JS/TS `jco/componentize-js` 是否支持 v29 core/host world；若不支持，G6 阻塞。
3. wasm-tools 版本锁定后，admission inspection 输出是否稳定可 digest。
4. Python 是否进入首发；若进入，`componentize-py` 的资源/ABI 能力是否足够。

---

## 9. 最终建议

最值得马上推进的三项设计修正是：

1. **把 capability/query handle 从 `u64` 改成 WIT resource**；
2. **把 artifact admission 与 capability digest 写入 trust chain/catalog**；
3. **纠正 Rust 工具链为 `wasm32-wasip2 + wit-bindgen + wasm-tools`**。

这三项会影响 ABI、G5/G6/G7 文件边界和验收向量，越晚修改成本越高。其余项目可作为分阶段参考，不应扩大 v1 范围。
