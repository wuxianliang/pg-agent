# v25 M1 C1 provider/history/pricing 开发计划（2026-11-28）

> **状态**：implementation-ready plan；**NOT_IMPLEMENTED**。本文创建时不授权任何 Git 写、commit 或 push；2026-11-28 owner 随后给出的 bounded Git/TZif/probe 决定已记录于附录 A1。当前 preparation slice 只允许更新本计划与创建 `v25/gate/c1_deny_network.sb`；不发生产品 provider 实现、probe、commit 或 push。
>
> **Oracle provenance**：RepoPrompt Oracle chat `untitled-chat-906BAA`（mode=`plan`，2026-11-28）生成初稿；`context_builder` 两次在 admission/provider 前失败（`emptyProcessedContent`），因此按用户指示改用 direct Oracle。Oracle 返回的 export 路径未实际落盘，本文按捕获的完整响应整合，并由人工校正已核实偏差（sha2 已 pin、cache 路径实际存在、gate 必须保持独立脚本而非 pytest）。
>
> **权威优先级**：M1 kernel 计划、completion-recovery §3.6、deadline route review、resource-efficient test design、Python oracle 源码优先于本文推断。本文中标注“默认规则”的条目必须在 S1 对照源码复核；若冲突，按 §8 的停止/升级规则处理。

## 1. 摘要

C1 在 B3 已 PASS 的树上新增 Rust `provider` 模块，只增不改：build、send、interpret、history、pricing 和 deadline 账本都放在这个模块里。配套工作包括：固定 Asia/Shanghai TZif 资源，写一份不 import oracle 的独立 Python reference，写一个 `harness = false` 的 Rust contract driver，以及一个单文件 C1 gate。gate 用 v5 的 55 个 frozen provider case、B0 request byte anchors 和 C1 自有 synthetic controls，在 seed 0/25 下各完整执行一次，三方比对（frozen expected、reference、Rust）后产出唯一 receipt。

本方案选择定向新增而非重构。现有 `types.rs`、`clock.rs`、`journal.rs`、`canonical.rs`、`registry.rs` 已提供需要的钩子，C1 只消费它们。deadline 逻辑做成纯事件账本（`DeadlineLedger`），Fake 与 live 两条 transport 共用这一份账本，不存在并行实现。live-http 只做编译与配置检查，gate 内没有可达的 live 路径。C1 PASS 不构成 M1 完成，也不接线真实 provider。

## 2. 权威边界与当前事实

### 2.1 权威范围

| 事实 | 来源 |
|---|---|
| kernel 图含 `A3 → C1`、`B2 → C1`、`C1 → C2`，工作项行直接依赖为 `A3/B3/O3/O4`（B3 已传递依赖 B2）；Done-when：请求/下一请求 bytes、异常分段、完整 pricing；gate 无 live 可达路径；4–6 人日 | `docs/plans/v25-m1-rust-contract-kernel-2026-11-08.md:1017-1051` |
| 产品合同 `build/send/interpret` 三段 | 同文件 `:414-421` |
| owner 在 execute admission 生成绝对单调 deadline D；J 固定 5s 只用于终止/join；completion、termination、join 是三个不同事实 | `docs/plans/v25-m1-completion-recovery-2026-11-12.md:363-400`（§3.6） |
| transport 路线：自有绝对期限 TCP Connector → ureq 内置 RustlsConnector → 外层 deadline guard；登记的系统 resolver helper；每次调用独立 Agent；无默认 connector/resolver、无 proxy/redirect fallback；live-http 仅编译/配置检查 | `docs/reviews/v25-m1-c1-deadline-implementation-route-2026-11-11.md:1-25` |
| C1 L2：PROVIDER/HISTORY/PRICING/SECRET 全族 + Fake 全链；无 L3；seed 0/25 各完整执行；L2 ≤30min；evidence ≤512MiB | `docs/plans/v25-m1-resource-efficient-test-design-2026-11-24.md:10-20,79-95` |
| B3 PASS：commit `6efa7e8`，receipt SHA-256 `97e0168acbd75b08c292e4792ba9ca0f79929b10f45c5e89924a9a5e5aac89a5`。B3 不覆盖 M1 acceptance、Rust+PG lifecycle、live reader、TS typecheck、真实 provider/网络/数据库/PG18 | `v25/README.md:170-176` |

C1 不继承 B3 的 C2 handoff。C1 的 PASS 覆盖面只有 provider/history/pricing/SECRET/Fake 全链。

### 2.2 当前代码状态

- 尚不存在：`v25/rust/crates/pump/src/provider.rs`、`pump/resources/`、`v25/tests/test_c1_contract.py`、`v25/tests/m1_c1_reference.py`、`pump/tests/c1_contract_driver.rs`。
- `pump/src/lib.rs` 导出 15 个模块，并已有 `gate-fake` / `live-http` 的互斥与必选 feature 编译 guard。binary 仍是 exit-2 skeleton，C1 不改它。
- `Cargo.toml:15-28` 固定 `ureq =3.3.0`、`rustls =0.23.40`、`bigdecimal =0.4.11`。`gate-fake` 是默认 feature，`live-http = [dep:ureq, dep:rustls]`。

### 2.3 可复用钩子与用法

| 钩子 | 位置 | C1 用法 |
|---|---|---|
| `DispatchOutcome<F>` | `types.rs:387-400` | interpret 的返回外壳（见 §4.5） |
| `claim_lease_ms` | `clock.rs:310-318` | build 的 lease 计算；S1 核对公式与 `deepseek.py:168-211` 一致 |
| `HostJournal::records_for` / `records_for_run` | `journal.rs:766,774` | history 的唯一输入源 |
| journal provider payload shape | `journal.rs:305-336` | history 解码 assistant/tool 记录 |
| canonical byte identity | `canonical.rs` | request body 序列化；不另写 JSON 序列化器 |
| `ApprovedTool` / `RegistryRevision::match_tool` | `registry.rs:294,1008` | tool descriptor 查找 |

### 2.4 阻塞点（需在编码前证伪）

- ureq 3.3.0 只有相对 phase timeout。`timeout_global` 从 Agent run 开始计时，不含 admission 与排队时间。`NextTimeout::not_zero()` 会把零剩余提升为 1s。内置 TCP connect 对每个地址至少用 10ms。resolver timeout 分支会丢弃 JoinHandle。rustls 没有 timeout 和 resolver API。
- bigdecimal 无法原生表示负零，也没有 Python 的 `InvalidOperation`。`v25/tests/fixtures/decimal_pricing.rs` 只是 probe，不能当验收用。
- 默认 `~/.cargo` 缺 bigdecimal 0.4.11 和若干精确的 transitive 版本。已批准候选 cache `prompt-exports/v25-m1-a3-coordinator-20261110-01/independent-01/batch/cargo-home/` 在当前 worktree 中实际存在，但这只证明路径存在，不证明内容可信；S0 仍必须重新核对 125 个 crate 的 SHA 与 `Cargo.lock` checksum，见 PRE-C1-CARGO-CACHE。
- 运行时需要 SHA-256，用于 tool name 后缀（原 key 的 UTF-8 SHA-256 前 8 hex）。该依赖问题已部分裁决：`v25/rust/Cargo.toml` workspace 固定 `sha2 =0.11.0`，且 `crates/pump/Cargo.toml` 已声明 `sha2.workspace = true`。C1 必须复用该 pinned crate，不新增依赖；S0/S2 只需验证 cache 中精确版本与 API/NIST 向量行为。

### 2.5 方案选择：定向新增

C1 的全部新行为都能挂在新的 `provider` 模块下，现有模块只被读取。只有 `lib.rs` 需要加一行导出，`Cargo.toml` 需要加 driver/probe 两个受 feature 限制的 `[[test]]` 条目。重构 journal、canonical 或 registry 不会带来 C1 需要的能力，还会扩大 B3 已冻结面的 blast radius。

## 3. Open Questions 裁决

### Q1 owner 纪律

- 流程纪律沿用 B3：`MAX_WIP=2`、branch-per-stage、每阶段独立 closeout commit。理由：这是现行约定，C1 没有改变它的需要。
- 签署包需要新建。B3 receipt 边界明确不含真实 provider 与 C1 范围，不能复用 B3 签署。具名前置 **PRE-C1-OWNER-SIGNOFF** 在 S0 只签署可在 probe 前确定的事项：TZif 来源/版本/SHA/许可（Q4），v6 不新增 provider 向量的决定（Q2），ureq probe 的授权/固定输入/停止规则，cargo cache 绑定路径与 125 crate SHA 复核结果，复用已 pin `sha2 =0.11.0` 的验证结论。**POST-C1-UREQ-SIGNOFF** 在 S2 probe 完成后、S9 candidate 前签署实际 probe 结论与 review SHA；不得在 S0 预填未实跑结论。签署记录分两段写入附录 A。

### Q2 v6/provider 补充向量

裁决：C1 不新增 `v25/vectors/v6/provider/`，也不修改 `v25/vectors/v6/v5-applicability.json`。

- v5 的 55 个 case 按 `as_is/as_frozen` 原样消费。
- history/next-request 的补强来自 `v24/b0/golden/provider_requests_v1.json` 的 4 个 golden case ID、2 条完整链、3 个唯一 request digest，这些是已冻结的 oracle 产物。success/known_error 的 request1 digest 相同但 case ID 不得丢弃。
- SECRET-BOUNDARIES、deadline lifecycle、pricing 边界、interpret 分类表补行放进 C1 自有 synthetic controls 文件 `v25/tests/fixtures/c1_controls.json`，在 identity manifest 中登记 SHA。这些是 gate 内部控制项，不是冻结向量。
- M2-PORTS 不属于 C1 PASS 面，C1 不设该 family。

理由：新增 v6 向量需要重开 v6 冻结与 applicability 审计，而 C1 Done-when 不需要。

`scenarios_m1.json` 当前指向不存在的 `v25/tests/test_contracts.py`。C1 的处理：

- 不创建 `test_contracts.py`，也不加 shim，以免冒充已验收。
- C1 gate 读取 `v25/gate/scenarios_m1.json` 与 `v25/vectors/v6/v5-applicability.json`。scenario 的 55 行是 `V5:provider/<file>#/cases/N` 指针，`family="V5-APPLICABILITY"`；gate 必须机械解析 source path + JSON pointer，取出原 case ID 后与 C1 实际执行 ID 多重集相等。五个 `M1-TARGET:{PROVIDER-BUILD,PROVIDER-INTERPRET,HISTORY-NEXT,PRICING,SECRET-BOUNDARIES}` 行绑定到 C1 receipt，但它们不是逐 case 标注。
- source-file→family 的映射固定进 `c1_build_profile.json`：`build.json`/`projection.json`→PROVIDER-BUILD，`interpret.json`→PROVIDER-INTERPRET，`history.json`→HISTORY-NEXT，`pricing.json`→PRICING；SECRET-BOUNDARIES 由 C1 controls 覆盖。不得声称 scenario 已逐 case 给出这些 family。
- receipt 记录 `scenario_target_binding: "unbound:test_contracts.py"`，作为已知缺口 **GAP-SCENARIO-TARGET** 移交 G。
- `v25/gate/scenarios_m1.json` 与 `v25/vectors/v6/v5-applicability.json` 都纳入 identity manifest。

### Q3 ureq 接线是否先 probe

裁决：必须先做 compile-only probe（S2），probe 通过前不写 live transport。

probe 只在 `--no-default-features --features live-http` 下编译，不发任何网络请求。它需要证明以下五点：

1. ureq 3.3.0 公开 API 允许自定义 Connector，并把自有 TCP 流作为 chained transport 交给内置 `RustlsConnector`。
2. 公开 API 允许注册自定义 Resolver，使 helper 线程的 JoinHandle 留在 owner 可见的登记表里，而不是被 ureq 丢弃。
3. Agent 可以配置成 redirect 为 0、无 proxy、非 2xx 状态不转成 error，从而拿到原始 3xx/4xx/5xx 响应。
4. 外层 guard 能拿到底层 `TcpStream` 的 clone，以便 D 到期时执行 `shutdown(Both)`。
5. 编译/配置检查能静态核验：保留证书根、原 hostname/SNI 与证书验证；无 DefaultConnector/default resolver/proxy/redirect fallback；每次调用独立 Agent；D 流向 connector、resolver、TLS、write/read、body buffering 与 interpret 前后检查。

正确性不依赖 ureq 自身的 timeout。owner 在零剩余时不调用 ureq（绕开 `not_zero` 把 0 提升为 1s 的问题），自有 connector 绕开每地址 10ms 下限，外层 guard 是 D 的唯一权威。

停止码与升级路径：

| 停止码 | 触发条件 |
|---|---|
| `C1-STOP-UREQ-CONNECTOR` | 第 1 点不可达 |
| `C1-STOP-UREQ-RESOLVER-JOIN` | 第 2 点不可达 |
| `C1-STOP-UREQ-RAW-STATUS` | 第 3 点不可达 |
| `C1-STOP-DEADLINE-UNENFORCEABLE` | 第 4 点不可达 |
| `C1-STOP-UREQ-SECURITY-CONFIG` | 第 5 点证书/hostname/SNI/fallback/独立 Agent 配置不可静态核验 |

任一停止码触发时：写 `docs/reviews/v25-m1-c1-ureq-probe-<date>.md`，列出证据和候选方案（换 pin 的 ureq 版本、基于 rustls 的自有最小 HTTP/1.1 client、或具名 kernel/D 修订下的 live-http 范围变更），由 owner 裁决后才能继续。`live-http 移出 M1` 不是普通 probe 处置；若选择它，必须另行形成 kernel/D 修订、C1/G receipt 映射和独立审查。换 pin 或新增实现路线同样先过依赖与授权边界。Fake 链的 S3–S7 不依赖 probe 结果，可以并行推进。

### Q4 TZif 来源

裁决（含 2026-11-28 owner 具名 amendment/deviation）：内容权威仍是 IANA tzdata 2026f/rearguard；**载体不是 PyPI `tzdata` wheel**。owner 明确批准接受已归档的 host-derived 2026f Asia/Shanghai TZif bytes，archive 为 `prompt-exports-archives/v25-m1-c1-pure-source-draft-20261111-01.tar.zst`。这是对原“固定版本 PyPI wheel carrier”要求的具名合同偏差；所有文档、meta、manifest、receipt 与 closeout 必须称其为 host-derived archived TZif，**不得称之为 PyPI wheel**。

- 不从网络下载，不在实施时重新拷贝宿主 `/usr/share/zoneinfo`；只允许从上述固定 archive 的成员 `resources/asia_shanghai.tzif` 取 bytes。host lookup 只作为已归档 provenance 记录，不作为运行时来源。
- 已核验事实写入附录 A1：archive SHA-256、archive member SHA-256、tzif size/version/footer、host realpath、`tzdata.zi`/version hash。许可依据是 `tzdata.zi` 的 public-domain 声明；因为没有 PyPI wheel carrier，原 meta 中的 `carrier:"tzdata==<pin> wheel"` 与 Apache-2.0 carrier 字段不再适用，不得虚构。
- Rust 与 Python reference 读取同一份 pinned bytes。Rust 用 `include_bytes!`，reference 用 `zoneinfo.ZoneInfo.from_file`，都不经过宿主时区库。
- 具名前置 **PRE-C1-TZIF-PIN**：owner 已指定 2026f host-derived archive。若 archive、member、size、footer 或 SHA-256 与附录 A1 不符，以 `C1-STOP-TZIF-SOURCE` 停止；不允许从网络或当前宿主补取。

`asia_shanghai.meta.json` 的形状（owner amendment 后的固定形状；字段值必须与附录 A1 一致）：

```json
{"zone":"Asia/Shanghai","iana_release":"2026f","source_rules_version":"2026f-rearguard",
 "carrier":"host-derived-archive",
 "carrier_archive":"prompt-exports-archives/v25-m1-c1-pure-source-draft-20261111-01.tar.zst",
 "carrier_sha256":"c1ddd0bbd7941210bc6c8dd20a97bffd160a1fc76cb618cef404e8fee7c0f3d2","file_path_in_carrier":"resources/asia_shanghai.tzif",
 "tzif_sha256":"64ffc2e43a94435a043c040d1d3af7e92d031adc78e7737af1861baa4eeef3e6","tzif_bytes":561,
 "host_provenance":{"lookup":"/usr/share/zoneinfo/Asia/Shanghai","realpath":"/private/var/db/timezone/tz/2026f.1.0/zoneinfo/Asia/Shanghai"},
 "license":{"data":"public-domain","carrier":"none; not a PyPI wheel"},
 "deviation":"owner-approved host-derived TZif carrier; not a PyPI tzdata wheel"}
```

## 4. 产品合同与 deadline 合同

### 4.1 模块布局

`src/provider.rs` 只声明子模块并 re-export 三个入口。子模块放在 `src/provider/` 目录下：

```
provider.rs           pub mod 声明 + pub use build/send/interpret/build_history/price
provider/request.rs   build、PreparedCall、KnownPreSendFailure
provider/tools.rs     ToolNameMap（v1/v2）
provider/transport.rs Transport trait、TransportFacts、SECRET 注入
provider/deadline.rs  DeadlineLedger/LifecycleFacts（纯逻辑，无 I/O）
provider/guard.rs     Fake/Live 共用 deadline supervisor/guard
provider/fake.rs      #[cfg(feature="gate-fake")] FakeTransport 与 Fake 子进程生命周期驱动
provider/live.rs      #[cfg(feature="live-http")] LiveTransport（仅编译）
provider/interpret.rs interpret 分类
provider/history.rs   build_history
provider/pricing.rs   price、peak 判定
provider/pydecimal.rs Python Decimal 兼容层
provider/tz.rs        最小 TZif 解析器
```

子模块文件不命名为 `build.rs`，避免与 crate 根部的构建脚本混淆。拆文件是为了控制单文件体量，不引入额外抽象层。

### 4.2 build

```rust
pub struct AdapterConfig {
    pub credentials_present: bool,       // 只表达是否存在，不携带 secret
    pub body_byte_ceiling: Option<u64>,
    pub timeout_s: f64,
}
pub fn build(effect: &EffectInput, history: &[Message], pins: &ProviderPins,
             config: &AdapterConfig)
    -> Result<PreparedCall, KnownPreSendFailure>;   // 同步、纯函数、无 I/O
```

- `AdapterConfig` 由 owner/调用方注入。它只包含布尔 credential presence 与非秘密配置，绝不包含 API key。这样可以在零 HTTP 的 pre-send 路径复现 `credentials_absent`，又不把 secret 放进 `PreparedCall` 或 facts。
- `EffectInput` 与 `ProviderPins` 从 canonical.rs 的值类型解码。输入里的 JSON 类型检查（数值不接受 bool、整数必须是精确整数）在解码边界一次完成。token/count 语义不得因 Rust 机器整数宽度缩窄；需要任意精度整数的 pricing 低层入口见 §5.1/§5.2。
- `PreparedCall` 为 owned，不实现 `Clone`。字段至少如下：
  - `body: CanonicalValue`：含最终 `max_tokens` 的结构化 body，供 journal/to_journal 与 interpret 使用
  - `request_bytes: Vec<u8>`：该 body 的 canonical UTF-8 bytes
  - `messages: Vec<Message>`：与 body 相同的 provider wire-shape `provider_messages`（与 Python `PreparedCall.messages` 一致）；如另需 journal-shaped 输入，必须用独立具名字段，不得替代此字段
  - `reserve_tokens`/`max_tokens`：provider 自有的非负任意精度十进制整数表示（不新增 num-bigint 依赖、不缩窄到 u64）、`estimate: u64`
  - `timeout_ms`
  - `lease_ms`，以及单独的 `admission_required` 字段，两者不合并
  - `tools: ToolNameMap`
  - `model` 固定为 `"deepseek-flash"`，`endpoint` 固定为 `https://api.deepseek.com/chat/completions`
- `PreparedCall` 不含 secret，也不含 Authorization header。
- `KnownPreSendFailure` 的 reason 闭集必须逐行覆盖 `deepseek.py` 的 AdapterFailure/timeout 校验：`credentials_absent`、`request_invalid`、`reserve_zero`、`input_messages_missing`、`input_messages_invalid`、`history_missing`、`instruction_invalid`、`response_invalid`、`history_invalid`、`history_missing_reasoning`、`history_duplicate_tool_call_id`、`body_too_large`、`max_output_tokens_invalid`、`reserve_insufficient`、`pin_invalid`、`descriptor_invalid`、`duplicate_pin_key`、`tool_name_collision`、`timeout_invalid`。S1 把每个 variant 对应的源码行号记入附录 B；`ModelMismatch` 不是 pre-send build failure，不得放入该闭集。
- 计算顺序（逐行复现 `deepseek.py:168-259`）：
  1. adapter/config 校验：credentials 不存在即 `credentials_absent`；timeout `0 < timeout_s <= 239`，bool/非数拒绝。
  2. 计算 lease：`min((ceil(timeout_s)+60)*1000, 300000)`。
  3. 按 cause 闭集 `start/spawn/steer/respond/continuation` 构造 messages；start/spawn 只接受 system/user 非空消息，steer/respond 使用 history 并追加对应 user 消息。
  4. 构造 tool descriptors/map，并先 `_validate_history`。
  5. 序列化不含 `max_tokens` 的 canonical body，`estimate` = 其 UTF-8 长度 + 256；若显式 `body_byte_ceiling` 且未加 margin 的 body bytes 超 ceiling，先 `body_too_large`。
  6. 取 `max_output_tokens`：默认 256；必须是精确整数，再 clamp 到 `[1,512]`，得到 cap。
  7. `max_tokens = min(cap, reserve - estimate)`。不足时若未设 ceiling 为 `reserve_insufficient`；若设 ceiling，则按源码回退为 `min(cap, reserve)`。
  8. 加入 `max_tokens`，序列化最终 body 与 `request_bytes`。
- canonical 序列化必须等价于 Python `json.dumps(ensure_ascii=False, sort_keys=True, separators=(",",":"), allow_nan=False)`：key 按 Unicode code point 排序，非 ASCII 字符原样输出 UTF-8，float 采用 Python `repr`，NaN/Infinity 拒绝。S1 核对 `canonical.rs` 是否满足这四点。不满足时以 `C1-STOP-CANONICAL-DRIFT` 停止，不在 provider 内另写序列化器。

### 4.3 tool name 映射

```rust
pub struct ToolNameMap {
    descriptors: Vec<ToolDescriptor>,        // 保持 pin 顺序
    by_provider: BTreeMap<String, usize>,
    by_key: BTreeMap<String, usize>,
}
pub enum ToolNameScheme { V1, V2 }
```

- v1 流程：sanitize → strip → 截取 base 前 80 → base 为空时回退为 `tool` → 追加原 key UTF-8 SHA-256 的前 8 位 hex → 最终长度 ≤128。
- v2 流程：只有当 `_SAFE_NAME.sub("_", key).strip("_") == key` 且 key 长度 ≤80 时才直接用原名，否则走 v1；v2 descriptor 的 `tool.key` 必须等于 pin key 且不得是 `RESERVED_KEY=agent.spawn`。
- sanitize 的字符集、strip 的规则、hash 前的分隔符，逐字照抄 `deepseek.py:124-139`。
- 遍历 pins 时按 oracle 语义跳过 `released_at != None` 的 pin；剩余 pin 中 key 非空字符串、descriptor/tool shape/version/parameters/description 全部按源码校验。
- 映射过程中出现重复 key 或 provider 名碰撞时立即失败，返回对应的 `KnownPreSendFailure`。不做自动去重。
- descriptor 的审批权威来自 `RegistryRevision::match_tool`，provider 只做投影/自洽校验，不复制 registry 逻辑。

### 4.4 send、deadline guard 与生命周期 facts

```rust
pub struct SendContext {
    pub deadline: Mono,                 // D：execute admission 时由 owner 生成
    pub original_ticket: TicketId,
    pub driver_epoch: DriverEpoch,
    pub ownership: OwnershipRegistry,   // 先注册真实 task/helper/socket 身份再执行
}
pub trait TransportBackend {
    fn execute(&mut self, call: &PreparedCall, cx: &mut SendContext,
               secret: &Secret) -> BackendOutcome;   // 不直接决定 domain outcome
}
pub fn send(call: PreparedCall, cx: SendContext, backend: &mut impl TransportBackend,
            secret: &Secret) -> (PreparedCall, TransportFacts);
```

`TicketId`、`DriverEpoch`、`HelperId` 在 C1 中是 opaque owner-port newtype，只要求可比较、可记录、可放入 facts；真实 owner 生命周期与 DB/ticket 接线归 C2/C4，C1 不用具体数据库类型替代它们。

`send` 消费 owned 的 `PreparedCall`，再原样交还供 interpret 使用。`send` 不是单纯计时器：Fake 与 Live 必须共用同一个外层 deadline guard/supervisor 状态机，backend 只执行受控 I/O。该 guard 持有共享 expiry/error latch、原 ticket/epoch、主任务/ helper 注册表、socket clone 注册表和终止/join 事实；所有 partial/Interrupted/WouldBlock 循环与两层输入缓存分支都必须检查同一 D 和 latch。

`DeadlineLedger` 仍不读时钟、不做 I/O，时间由调用方以单调毫秒注入；但它记录的是完整生命周期事实，而不是一个布尔 join：

```rust
pub enum Phase { Queue, Resolve, Connect, Tls, Write, Read, BodyBuffer, InterpretPre, InterpretPost }
pub enum Check { Proceed { remaining_ms: u64 /* >=1 */ }, Expired }
pub enum CompletionFact { Absent, Timely { at: Mono }, Late { at: Mono } }
pub enum WriteEvidence { ZeroHttpWriteObserved, HttpWriteObserved, Indeterminate }
pub struct LifecycleFacts {
    pub expired_at_phase: Option<Phase>,
    pub completion: CompletionFact,
    pub main_termination: Option<Mono>,
    pub main_join: Option<Mono>,
    pub helper_terminations: BTreeMap<HelperId, Mono>,
    pub joins: BTreeMap<HelperId, Mono>,
    pub all_helpers_joined: bool,
    pub join_timeout: bool,
    pub write_evidence: WriteEvidence,
    pub latch: LatchFacts,              // expiry/error 一旦置位不可被 TLS 或迟到错误清除
}
```

不变量：

- D 在 execute admission 生成一次，之后不可修改，工作线程启动不得重置。J 固定 5000ms，只用于 termination/join，不延长发送。
- 每个 phase 开始前调用一次 `check`。只要返回 `Expired`，该 phase 不得开始；live 因此永远不会以零剩余调用 ureq。`remaining_ms` 只在 `now < D` 时产生，必然 ≥1。
- completion、主任务终止、主任务 join、每个 helper 终止、每个 helper join 是独立事实。completion 在 D 后仍是 `CompletionFact::Late`，不得擦除；只是它不产生及时成功资格。termination 不要求只能在 Expired 后发生，正常完成后的终止/join 同样必须记录。
- 迟到 facts 只关联原 ticket/driver epoch；终态后不改 outcome/history、不二次 settle，不由新 epoch 接管旧资格。
- 有 completion 但 helper 未全部 join 时不得释放资格。D+J 仍无法确认全部终止/join 时，独立 owner/watchdog 必须执行 `join_timeout` 非零整进程退出；不得提前写 finished/settle、归还 permit 或主动解锁。该行为是进程级停止事实，不是普通 `unknown` 结果。
- `KnownNotSent` 只能由明确的零 HTTP-write 证据产生。若只能证明未 completion，或 write evidence 为 indeterminate，则结果是 unknown，不得声称未发送。

`TransportFacts` 把“响应观察”和“结果分类”拆开，错误/超时也保留已观察到的原/部分响应：

```rust
pub struct TransportFacts {
    pub result: TransportResult,
    pub response: ResponseFacts,       // 可为空，但字段永远存在
    pub lifecycle: LifecycleFacts,
    pub uncertainty: SendUncertainty,
    pub wall_ms: u64,
}
pub struct ResponseFacts {
    pub status: Option<u16>,
    pub bytes: Vec<u8>,                // 原样保存完整或部分 response bytes
    pub complete_body: bool,
    pub metadata: ResponseMeta,        // 只含 oracle 实际使用的 response metadata
}
pub enum TransportResult {
    Completed,
    DeadlineExceeded,
    TransportError { kind: TransportErrorKind },
}
```

`ResponseMeta` 不虚构 HTTP header 集合；Python oracle 的 transport 只返回 status/raw bytes/wall_ms，interpret 使用的 metadata 来自 response body（finish_reason/model/response_id/pricing_revision/peak/cost_usd）。若后续 transport route 真需要 header，必须先有 oracle/合同依据。

两种 backend 的边界：

- **FakeTransport**：确定性脚本输入驱动同一 guard/state machine。普通 build/send/interpret 用内存虚拟时钟以获得可重放结果；deadline 生命周期矩阵必须把同一 Fake guard 放进受控本地 Fake 子进程，覆盖权威列出的 delayed/no completion、EOF、旧 ticket/epoch、join-timeout 等真实进程生命周期。脚本不是隐藏故障注入开关，而是 identity manifest 冻结的 case 输入。
- **LiveTransport**（只编译/配置检查）：owner 线程创建该次调用独有的 worker/Agent；自有 Connector 逐地址 `connect_timeout(addr, remaining)`，登记 `TcpStream` clone；resolver helper 先登记真实 JoinHandle/身份再解析；超时后 shutdown(Both) 并在 J 内 join worker/helper。每次调用独立 Agent，redirect=0、无 proxy、无默认 connector/resolver fallback，保留证书根、hostname/SNI 和证书验证。body buffering 读到 EOF；除非 oracle 自身有上限，不新增上限，S1 核对。

SECRET 边界：

- `Secret` 是 newtype，不实现 `Serialize`、`Clone`、`Display`。`Debug` 输出固定为 `Secret(<redacted>)`。
- live 下只在 worker 线程组装 header 时读取 secret；Fake 只记录 `authorization_present: bool`。
- `PreparedCall`、`TransportFacts`、domain outcome、history 中都不出现 secret。编码前 header/body bytes、env、stdout/stderr、错误串均纳入 §6.4 sentinel 扫描；真实 provider/PG 凭据在子进程环境中剥离，只显式注入测试 sentinel。

### 4.5 interpret

```rust
pub fn interpret(call: &PreparedCall, facts: TransportFacts,
                 priced_at: PricingInstant) -> DispatchOutcome<ProviderOutcome>;
```

- interpret 是同步纯函数，不读宿主时钟、不做 I/O。`priced_at` 由 owner/调用方在 interpret admission 前注入，用于 pricing；它作为输入进入 facts/outcome 证据，而不是 interpret 内部隐式采样。
- 先消化 deadline facts：D 前完整完成且 InterpretPre/InterpretPost 检查通过，才进入 response 分类；DeadlineExceeded、InterpretPre 到期、InterpretPost 到期、join/latch 不确定均按 §4.4 facts 映射为 unknown 或进程级 join_timeout，不得擦除 `ResponseFacts`。
- 完整 HTTP 分类逐行复现 `deepseek.py:436-594`：
  - `300..=399` → unknown `http_3xx`
  - `408`、`429`、`500..=599` → unknown `http_{status}`
  - 其他 `400..=499` → failure `http_status`（不是 `http_{status}`）
  - 其他非 200 → unknown `http_{status}`
  - raw 非 UTF-8/JSON → unknown `response_not_json`；非 object → `response_not_object`；model 字段存在且不等于 deepseek-flash → `model_mismatch`；choices/message/usage/reasoning 形状错误分别 `choices_invalid`/`message_invalid`/`usage_invalid`/`reasoning_invalid`
  - `finish_reason == "content_filter"` → failure `content_filter`
  - `finish_reason == "stop"`：非 list 或非空 list tool_calls → unknown `contradictory_finish`；content 非 string → unknown `content_missing`；否则 final success
  - `finish_reason == "tool_calls"`：缺/非 list → unknown `tool_calls_missing`；空 list → failure `zero_tool_calls`；>16 → failure `too_many_tool_calls`；content 非 None 且非 string → unknown `contradictory_content`；单个 call 形状错误 → failure `tool_call_invalid`；重复 provider id → failure `duplicate_tool_call_id`；provider name 不能反查 → failure `unknown_tool_name`；arguments 非 JSON object → failure `invalid_tool_arguments`
  - `finish_reason in {"length","aborted","insufficient_system_resource","other"}` → unknown `finish_{finish}`；`finish_reason=None` → unknown `finish_None`；其他字符串 → unknown `finish_unknown`
- `unknown_tool_name` 通过 `call.tools.by_provider` 反查。tool-call 的 raw arguments 字符串原样保存，供 history 使用；parsed args 只作为 domain result，不回写 raw bytes。
- outcome shape 逐行复现 `_unknown/_failure/_usage_result`：tokens 可得时 result 含 `usage:{tokens,wall_ms}`，否则只有 `text:null`；failure/unknown 的 assistant_message/tool_calls 为 null，reply 可为 null。success-stop 的 result 是 `final.text`；success-tool_calls 的 result 是 key/args 投影，assistant message 保留 provider id/name/raw arguments 与 reasoning。
- 成功时 usage 的 prompt/completion 与 cache hit/miss 交给 §5.2 的两层 pricing。低层 `InvalidOperation` 或非法/缺失价格输入在公开 adapter wrapper 中转为无价格 metadata；这不是 interpret failure。
- 复用 `DispatchOutcome` 前，S1 核对 `types.rs:387-400` 是否能表达 success/failure/unknown 三分以及完整 reply/assistant/tool_calls/usage/reason。能表达就直接用；只能 additive 补齐的，先跑 B3 回归再保留；需要破坏性修改的，以 `C1-STOP-OUTCOME-SHAPE` 停止。`ProviderOutcome` 必须同时承载 result、reply、assistant_message、tool_calls 与 reason，不得只建一个名为 `ProviderFailure` 的类型。

### 4.6 history

```rust
pub fn build_history(records: &[JournalRecord]) -> Vec<Message>;
```

输入来自 `HostJournal::records_for_run`，按 journal 的 canonical order 排列（`journal.py:249-316`）。该函数逐行复刻 `worker.py::_history`；对合法 journal 记录不发明额外失败。时间与空间都是 O(n)：

1. `seed` 初始为 `None`。遍历时只在 `seed is None` 且当前 `effect_prepared` payload 的 `seed_messages` 是 list 时采用它；如果前一个 prepared 没有合法 seed，后续合法 seed 仍可采用。最终前缀是 `(seed or [])`，没有 seed 不报错。
2. 每条 `effect_prepared` 中合法 list 的 `appended_messages` 按 journal 顺序进入 timeline。
3. 遇到 `dispatch_finished(kind="model_call")` 且 assistant_message 为 dict 时，追加 assistant message，包含 content、`reasoning_content`、provider tool-call id、raw arguments（逐字节保留，不重新序列化），并为该 effect 建立 tool bucket。
4. 遇到 `dispatch_finished(kind="tool_call")` 且 tool_message 为 dict、parent/ordinal 类型合法时，把 `(ordinal, journal order, tool_message)` 放入 parent bucket。parent 没有 assistant 的 bucket 不投影；重复 tool result 不去重也不报错；同一 parent 内按 ordinal 稳定排序，ordinal 相同保持 journal 顺序。
5. 输出 `(seed or []) + timeline projection`。没有 `NoSeed`、`OrphanToolResult`、`DuplicateToolResult` 这三种 failure；synthetic controls 必须验证这些 oracle 行为，而不是验证新发明错误。若未来要收紧语义，必须走具名合同修订，不能由 reference/Rust 双方共同发明后互证。

history 的验收比较的是下一次 build 产出的 `request_bytes`，不是 journal 能否被解析。Fake 全链使用 evidence scratch 内 0700/0600 的真实临时 `HostJournal` 文件并走现有 append/read 路径；不得虚构“内存版 HostJournal”，除非 owner 另授权修改 `journal.rs` 并扩大回归。

## 5. Python oracle 语义的 Rust 落点

### 5.1 Python Decimal 兼容层（`pydecimal.rs`）

```rust
pub struct PyDec { negative: bool, magnitude: BigDecimal }  // magnitude 归一为非负；negative 单独保存，可表达 -0
pub struct PyCtx;   // 固定 prec=28, HalfEven，对应 Python 默认/显式 Context
pub enum DecError { InvalidOperation, UnsupportedInput }
```

需要实现的操作分两层：

| 操作 | 规则 |
|---|---|
| `from_int` / `from_decimal_str` | 精确转换。`from_decimal_str` 是 frozen quantize/price vector 的 gate 输入边界，必须接受这些十进制/科学记数法字符串；不得再以“只用于内部价格常量”排除。非有限或不受支持形式 fail-closed。 |
| `mul` | 先算精确乘积，再按 28 位有效数字 HalfEven 舍入；符号为两数符号异或。 |
| `add` | 精确求和后按 28 位 HalfEven 舍入；`(+0)+(-0)=+0`、`(-0)+(-0)=-0`、`x+(-x)=+0`。 |
| `quantize_e12_half_up` | 复现 Python `quantize(1e-12, ROUND_HALF_UP)` 在 precision=28 下的结果；结果系数超过 28 位时返回 `InvalidOperation`；保留负零。 |
| `to_sci_string` | 复现 Python `Decimal.__str__`：指数 >0 或 adjusted < -6 时用科学记数法，例如 `-0E-12`、`1.00000E-7`、`0.000001000000`。 |

bigdecimal 可作为 BigInt/scale 算术基础，但它不能原生表达负零与 Python `InvalidOperation`，因此兼容层必须自己保存符号和执行舍入/位数判定。`v25/tests/fixtures/decimal_pricing.rs` 只作手写 probe 参考，不是验收证据，也不直接复用。

### 5.2 pricing 的两层入口与 peak/TZif（`pricing.rs`、`tz.rs`）

frozen `pricing.json` 不是 36 个公开 `price(model, usage, at)` 调用，而是 21 个 `kind="quantize"` 字符串 case 加 15 个 `kind="price"` 算术 case。driver/reference 协议必须按 `kind` 分派：

```rust
pub fn decimal_quantize_case(input: &str) -> Result<String, DecError>;       // quantize kind
pub fn price_arithmetic(peak: bool, hit: &str, miss: &str, output: &str)
    -> Result<String, DecError>;                                            // price kind，count 为任意精度非负整数字符串
pub fn adapter_price(model: &str, usage: &Usage, at: &PricingInstant)
    -> Option<String>;                                                      // 公开 wrapper
```

- `price-33/34` 等 frozen expected 是 `ERR:InvalidOperation`，所以低层算术入口必须能返回该错误；只有外层 `adapter_price` 才把 `InvalidOperation`、naive/非 datetime、model mismatch、非法 count、非有限结果映射为 `None`，对应 `deepseek.py::_cost` 的 broad-catch 行为。两层不得混为一个返回类型。
- price case 的 peak 是 frozen 显式输入，不经过 TZif；quantize/price arithmetic 用于验证 Decimal 兼容层。TZif/peak 判定另由 synthetic controls 与 transition 差分覆盖。
- 公开 usage 的 count 只接受非负精确整数，bool/负数/非整数拒绝。JSON 解码不得把大整数强行缩窄到 u64；低层输入保留任意精度十进制整数。
- peak 判定：任何 aware instant 先换算到 Asia/Shanghai，本地工作日（周一到周五）的 `[09:00,12:00)` 或 `[14:00,18:00)` 为 peak；周末 off-peak；不考虑节假日。naive/非 datetime 返回无价格。
- `tz.rs` 实现最小 TZif v2+ 解析器：只读 64 位 transition/ttinfo 段和 footer TZ 串；超出最后 transition 时仅接受固定偏移 footer（预期 `CST-8`）。S0 对实际 pinned Asia/Shanghai footer 做字节级核验：若为固定形式，把该限制登记为本资源限定；若含 DST 规则，加载 fail-closed，不得静默退化为固定 +08。
- TZif/peak 差分必须覆盖 kernel 要求的完整集合：全部 transition ±1 秒、最早/最远 aware 时间、非 UTC 偏移输入、日期边界、1986–1991 夏令时、日常峰谷端点（08:59:59.999999/09:00/11:59:59.999999/12:00/14:00/18:00）、周末、naive/非 datetime 与原异常分层映射。reference 与 Rust 使用同一 pinned TZif bytes 并逐项差分，receipt 记录计数。

### 5.3 独立 Python reference（`m1_c1_reference.py`）

- 只允许 import 标准库最小集：`json`、`decimal`、`hashlib`、`math`、`zoneinfo`、`datetime`、`re`、`sys`、`argparse`、`pathlib`。禁止 import `v24.*`、`v15.*` 以及任何 sibling gate。这条由 gate 的 R 规则做 AST 扫描强制执行；不得用隐藏 `__import__` 绕过。
- 提供与 driver 协议一一对应的函数：`build_case`、`interpret_case`、`history_next_case`、`decimal_quantize_case`、`price_arithmetic_case`、`adapter_price_case`、`deadline_case`、`secret_case`，并实现独立 `--self-check` CLI，退出码 0/1/2。
- 时区一律通过 `ZoneInfo.from_file(open(resources/asia_shanghai.tzif, "rb"))` 获取。pricing 使用 `localcontext(Context(prec=28, rounding=ROUND_HALF_EVEN))`，最终 quantize 使用 ROUND_HALF_UP。
- reference 以 oracle 源码为规格独立重写。它作为第三方参与比对：frozen 向量能发现 reference 和 Rust 共同的错误；synthetic controls 没有 frozen 期望，只能做 reference 与 Rust 的二方比对。§8 记录这一局限。

## 6. 依赖 probe、语料与 gate 设计

### 6.1 依赖 probe

| ID | 内容 | 通过条件 | 失败停止码 |
|---|---|---|---|
| P-CACHE | 把 `CARGO_HOME` 绑定到已批准 cache，执行 `--offline --locked` fetch，逐个核对 125 个 crate 的 SHA 与 `Cargo.lock` 的 checksum | 全部一致 | `C1-STOP-CARGO-CACHE` |
| P-SHA256 | 验证已 pin `sha2 =0.11.0` 在 gate-fake 依赖图中可用，并用 NIST/已知向量测试 digest 输出 | API 与输出一致，且不新增依赖 | `C1-STOP-SHA256-PARITY`；停止并复核 crate/cache，不允许手写替代或新增依赖绕过 |
| P-UREQ | §3 Q3 列出的 compile-only probe，放在 `pump/tests/c1_ureq_probe.rs`，target 以 `required-features=["live-http"]` 选择 | Q3 五点全部编译/配置核验通过 | Q3 列出的五个停止码 |
| P-BIGDEC | 用 `Context::new(28, HalfEven)` 和 `with_scale_round(12, HalfUp)` 跑 pricing 的 36 case 加负零、超精度边界 | 与 reference 一致 | `C1-STOP-DECIMAL-PARITY` |

### 6.2 语料、机械绑定与 family

C1 frozen corpus 是 v5 provider 五个文件共 55 case：`build.json` 7、`history.json` 1、`interpret.json` 5、`pricing.json` 36、`projection.json` 6。family 不由 scenario 逐 case 标注；`c1_build_profile.json` 必须冻结以下 source-file→family 映射，并由 scenario/applicability 机械绑定校验：

| Family | frozen corpus | B0/golden | synthetic controls（`c1_controls.json`） |
|---|---|---|---|
| PROVIDER-BUILD | `build.json` 7；`projection.json` 6（3 个 `kind="byte"`、3 个 `kind="table"`） | success/known_error request1：341B，SHA `37ab4a8b…` | timeout 边界（极小正数、1、1.5、239、239.0001、bool）、`max_output_tokens` 边界（0、1、512、513、bool、256.0）、body ceiling、credentials_absent、tool v1/v2 碰撞与重复 |
| PROVIDER-INTERPRET | `interpret.json` 5 | — | §4.5 分类表每一行至少一个用例，含 `content_filter`、其他 4xx `http_status`、`finish_None`、tool_calls 全部分支 |
| HISTORY-NEXT | `history.json` 1 | success request2：687B，SHA `55b0520d…`；known-error request2：690B，SHA `bd48617e…` | 无 seed 空前缀、首个无合法 seed 后采用后续合法 seed、orphan 不投影、重复 tool result 保留、同 ordinal 稳定排序 |
| PRICING | `pricing.json` 36（21 quantize + 15 price arithmetic） | — | TZif/peak 全量差分：全部 transition±1s、最早/最远 aware、非 UTC aware、日期边界、1986–1991 DST、峰谷端点、周末、naive/非 datetime；公开 wrapper 的 InvalidOperation→None 分层 |
| SECRET-BOUNDARIES | — | — | 用 sentinel secret 跑全链，扫描 header/body bytes、env、stdout/stderr、错误串、evidence；真实 provider/PG env 剥离负控 |
| Fake 全链/deadline | — | 4 个 golden case ID、2 条完整链、3 个唯一 digest 全部执行 | 零预算；多地址耗尽；partial IO；Interrupted/WouldBlock；TLS 吞错 latch；两层缓存；迟到 body/decode；shutdown 失败；helper/clone 残留；本地 Fake 子进程 delayed/no completion/EOF/旧 ticket/epoch/join-timeout；每例核 handle、锁、资格与债务 |

`scenarios_m1.json` 绑定算法：

1. 选取 55 行 `id` 形如 `V5:provider/<file>#/cases/N` 且 `family="V5-APPLICABILITY"` 的 scenario。
2. 从每行的 `source` 与 id 中 JSON pointer 解出 `(file, case_index)`；再与 `v25/vectors/v6/v5-applicability.json` 中对应 entry 的 `source_pointer`、`source_case_sha256`、disposition/applicability 交叉核对。
3. 用该 pointer 读取 frozen source case 的原 `id`，形成 expected multiset；C1 driver/reference 实际执行 ID 多重集必须严格相等。
4. 五个 `M1-TARGET:{PROVIDER-BUILD,PROVIDER-INTERPRET,HISTORY-NEXT,PRICING,SECRET-BOUNDARIES}` 行只作为族级 target 写入 receipt。它们指向不存在的 `v25/tests/test_contracts.py`，receipt 继续记录 `scenario_target_binding:"unbound:test_contracts.py"` 与 GAP-SCENARIO-TARGET。

B0 的完整 SHA 由 S0 从 golden 文件读出并写入 identity manifest；本文前缀只用于人工核对。success 与 known_error 两条完整链都必须执行，四个 golden case ID 一个不得丢失；digest 层可因 request1 相同而去重。完整链所需 start/pins/scripted replies 从 `v24/b0/golden_cases.py` 的确定性输入独立移植进已 pin controls，reference 不得 import v24，也不得只回显 expected bytes。

Fake 全链流程：`build(seed)` → `send(Fake 脚本化响应)` → `interpret(注入 priced_at)` → 把结果写入 evidence scratch 内 0700/0600 的真实临时 `HostJournal` 文件 → `records_for_run` → `build_history` → `build(next)`。最后比较每一步 request bytes、完整/部分 response facts 和 anchor bytes/SHA。不得使用不存在的内存版 HostJournal。

### 6.3 Rust contract driver 与 probe target

- `c1_contract_driver` 在 `Cargo.toml` 中登记为 `[[test]] name="c1_contract_driver" harness=false required-features=["gate-fake"]`。`c1_ureq_probe` 登记为 `[[test]] name="c1_ureq_probe" harness=false required-features=["live-http"]`（若 probe 不需要运行入口，也可用 libtest harness；target 闭集必须由 `cargo metadata` 证明）。不得依赖文件顶部 cfg 让 target 在 live-http 下“自然消失”。
- driver 协议：`argv[1]` 是输入 JSONL 路径，`argv[2]` 是输出 JSONL 路径。输出文件用 O_EXCL 创建，权限 0600。每行包含 `{case_id, family, output}`；output 用 canonical 编码，bytes 字段以 hex 表示。协议按 vector kind 分派 build/projection byte/projection table/interpret/history/quantize/price arithmetic/adapter price/deadline/secret。
- driver 不包含隐藏环境故障注入开关；它只消费 identity manifest 冻结的 case 数据。deadline 故障矩阵是明确输入，不是 secret env 开关。
- secret 由 gate 通过环境变量 `PG_AGENT_C1_SENTINEL_SECRET` 传入，driver 包装成 `Secret` 交给 FakeTransport；driver 子进程环境先剥离真实 DEEPSEEK/OPENAI/PG 凭据。
- S2/S7 必须用 `cargo metadata`、gate-fake `cargo test --no-run` 和 live-http `cargo check --tests` 证明 target 选择闭集：gate-fake 产物含 driver、不含 ureq/rustls；live-http check 含 probe、不选择 Fake driver。

### 6.4 gate（`test_c1_contract.py`）

gate 是单文件，不 import sibling gate。B2 的机制按语义重写，不复制 B2 import。prepare/replay/controls 的 receipt 恒 `acceptance=false`；唯一 candidate acceptance receipt 由单次 `--phase l2 --seeds 0,25` 内部完整执行两个 seed 后生成。

1. **参数耦合**：`PG_AGENT_C1_EVIDENCE_DIR` 必须与 `--evidence-dir` 完全相同、预先不存在且位于允许私有根下；所有公开 phase 都需要。`PG_AGENT_C1_SEEDS` 只在 l2 需要且必须严格等于 `"0,25"`，同时 `--seeds` 必须相同；prepare/replay/controls 禁止该变量，避免隐式耦合。内部 fake-child 由 gate 以受控专用入口启动，不接受公开 phase 参数，也不绕过 identity/secret 检查。
2. **离线/OS guard**：正式 uv/Python/Cargo/driver/reference 进程都在 `v25/gate/c1_deny_network.sb` 的 deny-network profile 内执行；环境固定 `UV_OFFLINE=1 UV_NO_SYNC=1 UV_NO_ENV_FILE=1 PYTHONDONTWRITEBYTECODE=1`。gate 保留本地网络 canary 正控，证明 guard 确实拒网。`--offline --locked` 不是省略 guard 的理由。
3. **构建 profile 核验**：按 `c1_build_profile.json` 固定参数构建，包括 pinned toolchain、`CARGO_HOME`、`CARGO_TARGET_DIR`、feature 集、目标 triple、`cargo test --no-run --message-format=json` 取 driver 可执行文件路径。用 cargo metadata/tree、二进制符号与依赖图证明 gate-fake driver 不含 ureq/rustls。
4. **identity manifest 完备性**：`v25/` 每个文件必须属于 include 或显式 exclude，未归类即 FAIL；exclude 需逐条理由。manifest 还必须登记实际消费的 v24/v15 oracle、v6 applicability、B0 golden、scenarios、计划/附录、权威签署输入、TZif carrier/meta、Cargo.lock、cache/toolchain、c1 controls/profile/guard profile。每个 seed 前后共四份快照，同时核 HEAD、index、worktree、manifest 登记值与实际消费字节；两个 seed 使用同一 manifest，中间禁止 Git 写。计划/附录作为 candidate 输入在 S9 后冻结，不得再追加 Result。closeout 后逐 include 核 `HEAD:<path>` blob；独立 closeout review 属于 closeout 新增文件，不回溯修改 candidate payload。
5. **source_control R1–R9（C1 专用）**：R1 branch/base 精确；R2 owner 批准的 WIP 数量、顺序、single-parent，不继承 B2 数字；R3 HEAD 在授权链上；R4 WIP1 精确路径集；R5 WIP2/closeout 精确路径段与 blob/mode/status；R6 各段并集等于授权闭包；R7 index 为空；R8 `v25/` worktree 无未授权 dirty/untracked；R9 signature/private-input blob SHA 绑定。每项至少一个负控。静态源码规则另列：reference import AST 白名单；cfg-aware 地证明 gate-fake 实际产物无网络 API；`Secret` 不派生 Serialize/Clone；不存在 `test_contracts.py` shim。符号扫描只作辅助，不能单独证明不可达。
6. **执行**：单次 l2 内对每个 seed 用 `random.Random(seed)` 打乱全集顺序，生成输入 JSONL，运行 driver，再在 guard 内运行 reference。每个 seed 都执行全集；两个 seed 的结果集合必须与顺序无关地相同。
7. **比对**：frozen case 要求 expected、reference、Rust 三方 `typed_equal`。synthetic case 要求 reference 与 Rust 二方相等，B0 再加 bytes 与 SHA 比对。projection byte/table、pricing quantize/price arithmetic、deadline lifecycle 都按各自 schema 验证，不得统一压成字符串。
8. **SECRET 扫描**：在 evidence、driver stdout/stderr、输出 JSONL、错误摘要中搜索 sentinel 原文、hex、base64。poison 正控只在隔离 expected-fail 子运行中执行；一旦正式 store 发现 secret，立即停止写 receipt，错误摘要不包含命中内容。scanner 自身必须先通过 poison 证明能命中。
9. **harness fake-child 正负控**：运行受控专用 child 冒充 driver。`replay` 照抄 reference 输出必须接受；`flip_request_byte`、`negzero_to_zero`、`leak_secret`、`drop_case`、`extra_case`、`join_fact_swap`、`unknown_as_failure` 必须拒绝并给出具体原因。该 harness child 不同于 §4.4 的 provider Fake 生命周期子进程；两者都必需。
10. **唯一 receipt**：`c1_receipt.json` 用 O_EXCL 创建，权限 0600；写入后重新读取严格解析，用 `typed_equal` 与内存对象比较，并通过 acceptance guard：所有 family 计数非零、两个 seed 完整、无 skip、四快照一致。receipt 记录 boundary、`scenario_target_binding`、synthetic oracle limitation、每 seed/合计耗时与 evidence bytes。L2 总耗时 ≤30min，evidence ≤512MiB；超限判 fail，不缩集。receipt SHA-256 打印到 stdout。

## 7. 文件级影响

| 文件 | 变更 | 依据 | 顺序依赖 |
|---|---|---|---|
| `v25/rust/crates/pump/src/lib.rs` | 新增 `pub mod provider;`，导出模块数从 15 变为 16，feature guard 不动 | §4.1 | S3 |
| `.../pump/src/provider.rs` 与 `src/provider/*.rs` | 新增，内容见 §4、§5 | 核心实现 | request/tools 依赖 S1 核对结论；live.rs 依赖 P-UREQ 通过 |
| `.../pump/resources/asia_shanghai.tzif`、`.meta.json` | 新增 | Q4 | PRE-C1-TZIF-PIN |
| `.../pump/Cargo.toml` | S2 新增 `[[test]] c1_ureq_probe required-features=["live-http"]`；S7 新增 `[[test]] c1_contract_driver harness=false required-features=["gate-fake"]`；不得新增或修改 sha2/ureq/rustls/bigdecimal 依赖 | §6.3、P-SHA256 | S2/S7 |
| `.../pump/tests/c1_contract_driver.rs` | 新增 | §6.3 | S7 |
| `.../pump/tests/c1_ureq_probe.rs` | 新增，只在 live-http target 下编译 | Q3、M11 | S2 |
| `.../pump/src/types.rs` | 只在 `DispatchOutcome` 需要 additive variant 时修改 | §4.5 | S1 结论 |
| `v25/tests/m1_c1_reference.py` | 新增 | §5.3 | S4 |
| `v25/tests/fixtures/c1_controls.json` | 新增，包含 B0 独立移植输入、deadline 生命周期矩阵、TZif/peak 差分、SECRET/interpret 补行 | Q2、§6.2 | S4 |
| `v25/tests/test_c1_contract.py` | 新增 | §6.4 | S8 |
| `v25/gate/c1_deny_network.sb` | 新增；在 S2 任何 probe/build 之前创建并字节固定，S8 只验证/复用，S9 纳入 candidate identity | §6.4、R3 | S2 |
| `v25/gate/c1_build_profile.json`、`c1_identity_manifest.json` | 新增；manifest 在最后一次源码改动之后生成并纳入 candidate identity | §6.4 | S9 |
| `docs/plans/v25-m1-c1-provider-history-pricing-plan-2026-11-28.md` | 写入本正文，并在 candidate 前补齐附录 A（pre/post-probe 签署）和附录 B（源码行号对照表）；S9 后冻结，不在收口时追加 Result | Q1、S0/S1/S2 | S0/S2/S9 |
| `docs/reviews/v25-m1-c1-closeout-review-<date>.md` | 收口时新增独立 C1 Result/评审对账文件；它是 closeout 文档，不属于 candidate payload 身份 | R4、§10.5 | S10 |
| `docs/reviews/v25-rust-control-pump-conformance-matrix-2026-11-06.md` | 收口时新增 C1 段落/行：命令、耗时、receipt SHA、边界、GAP | AGENTS 收尾工件 | S10 |
| `docs/reviews/v25-rust-control-pump-deviation-ledger-2026-11-06.md` | 收口时登记 GAP-SCENARIO-TARGET、synthetic reference-only、live-only-compile、本地 stage commit/延后 push（若适用）等偏差 | AGENTS 收尾工件 | S10 |
| `v25/README.md` | 收口时增加 C1 段落：candidate/WIP head、manifest/receipt SHA、符号化 closeout、边界、GAP-SCENARIO-TARGET；不得写入同一 commit 才知道的自身 closeout SHA | §10、M12 | S10 |

不改动的文件：binary、`journal.rs`、`canonical.rs`、`registry.rs`、`clock.rs`、v5/v6 向量、`scenarios_m1.json`。若实施中确需修改 `journal.rs`（例如新增内存构造器）或 canonical/registry，必须停止并取得逐路径 owner 改裁，同时扩大回归范围。

## 8. 风险与停止码

| 停止码 / 风险 | 触发 | 处置 |
|---|---|---|
| `C1-STOP-CARGO-CACHE` | cache 路径不存在或 crate SHA 不一致 | 停止，由 owner 指定已批准的 cache |
| `C1-STOP-SHA256-PARITY` | 已 pin `sha2 =0.11.0` 缺精确 crate、API 不兼容或 digest 向量不一致 | 停止并复核 crate/cache；不新增依赖、不手写替代 |
| `C1-STOP-TZIF-SOURCE` | owner-approved host-derived archive/member 缺失或 SHA/size/footer 不符 | 停止，不从网络或当前宿主补取，也不得改称其为 PyPI wheel |
| `C1-STOP-UREQ-*` / `C1-STOP-DEADLINE-UNENFORCEABLE` | Q3 probe 失败 | 写 review，由 owner 裁决；Fake 链继续推进 |
| `C1-STOP-CANONICAL-DRIFT` | `canonical.rs` 与 Python dumps 不等价 | 停止；修 canonical 属于 B 系列已冻结面，需要 owner 批准 |
| `C1-STOP-OUTCOME-SHAPE` | `DispatchOutcome` 需要破坏性修改 | 停止 |
| `C1-STOP-DECIMAL-PARITY` | bigdecimal 加兼容层仍无法复现 Python 结果 | 停止，附上差异 case |
| `C1-STOP-CONTRACT-CONFLICT` | §3.6 或源码与本计划的默认规则冲突，且冲突影响 known/unknown 划分 | 以原文为准修改附录 B；如果原文本身含糊，交 owner 裁决 |
| `C1-STOP-SCENARIO-BINDING` | scenario/v6 applicability/source case 三重 pointer 绑定不一致 | 停止；不得硬编码绕过或改 frozen 文件 |
| `C1-STOP-IDENTITY-INCOMPLETE` | `v25/` 文件未归类、semantic input 未登记或四快照不一致 | 停止 candidate；manifest/profile 修正后从 S9 重跑 |
| `C1-STOP-GUARD-INEFFECTIVE` | deny-network canary 正控失败或 uv/cargo 在 guard 外执行 | 停止；不得把 offline flag 当作 OS guard |
| `C1-STOP-TARGET-FEATURE-DRIFT` | live-http `--tests` 选择 Fake driver，或 gate-fake 产物含 ureq/rustls | 停止；修正 required-features/target 闭集后重跑 S2/S7 |
| `C1-STOP-PREPROBE-SIGNOFF` | S0 要求或填写尚未执行的 ureq probe 结论 | 停止；改走 pre/post-probe 两段签署 |

| synthetic 只有二方比对 | reference 与 Rust 可能犯同样的错 | 用 fake-child 负控和 B0 anchor 弥补；receipt 中如实标注 `synthetic_oracle: reference_only` |
| LiveTransport 未经运行验证 | 只编译 | C1 边界中明确声明；接线真实 provider 属于后续阶段 |
| join 超时导致线程/helper 状态无法确认 | live 下 getaddrinfo 等系统调用不可取消；Fake 子进程可复现 | 不得降级为普通 unknown 后放资格；必须由独立 watchdog 执行 `join_timeout` 非零整进程退出，不 finished/settle、不归还 permit、不主动解锁。C1 在 Fake 子进程矩阵验证记账与进程级行为，live 只编译/配置检查 |

## 9. 实施顺序与执行索引

每一步结束时必须保持当前 workspace/pump 测试在 gate-fake 下通过。B3 保护字节不得改变；是否重跑旧完整 B2/B3 L2 按 §10.4 的 owner-ruled 回归边界执行，不把旧完整 L2 模糊放大为每个 slice 的默认动作。

1. **S0 前置与 pre-probe 签署**：固定 cache/TZif/语料路径与 owner 签署；不写代码。核对 `scenarios_m1.json`、v6 applicability、55 个 source case pointer 与 family profile 草案。填写附录 A 的 pre-probe 部分，取得 PRE-C1-OWNER-SIGNOFF。此签署只覆盖 probe 授权/固定输入/停止规则，不包含 probe 结论。
2. **S1 源码对照表**：对 `deepseek.py:124-617`、`pricing.py:30-94`、`worker.py:1415-1456`、`journal.py:249-316`、`types.rs:387-400`、`clock.rs:310-318`、`canonical.rs` 逐项核对，把每个 enum variant 与分支映射到源码行号，写入附录 B。canonical/outcome/body buffering/history 细节在这一步定案。
3. **S2 guard profile + P-UREQ probe**：首先创建并字节固定 `v25/gate/c1_deny_network.sb`；在它存在前不得运行任何正式 uv/cargo/probe。随后在 `pump/Cargo.toml` 中加入 probe 的 `required-features=["live-http"]` target，并执行 compile-only probe，写 `docs/reviews/v25-m1-c1-ureq-probe-<date>.md`。probe 后由 owner 填写附录 A 的 POST-C1-UREQ-SIGNOFF，绑定 probe/review SHA。profile 创建是所有构建的共同串行前置；profile 就位后，probe 可与 S3–S7 并行，但未完成前不得进入 S9 candidate。若获得 Git 写授权，probe 是否独立 commit 或并入 WIP 由 §9.2 授权表预先决定。
4. **S3 模块骨架**：加入 `lib.rs` 导出、`provider.rs`、`deadline.rs`、`guard.rs`、`pydecimal.rs`、`tz.rs` 与资源文件，写 ledger/lifecycle、负零、sci-string、TZif 加载单测。
5. **S4 reference 与 controls**：写 `m1_c1_reference.py` 和 `c1_controls.json`。reference 对 v5 55 case 与 B0 四 golden case ID 自检一致；controls 覆盖 §6.2 全矩阵。
6. **S5 build、tools、pricing**：用 frozen build/projection/pricing 向量做 Rust 单测，与 reference 对齐；pricing quantize/price arithmetic/adapter wrapper 三层分别对齐。
7. **S6 transport、guard、Fake、interpret、history**：与 reference 对齐；Fake 全链复现 B0 两条完整链/四个 case ID，deadline 生命周期子进程矩阵逐项核 handle、锁、资格和债务。
8. **S7 driver/targets**：加入 `Cargo.toml` 的 driver `[[test]]` 条目与 `c1_contract_driver.rs`（probe target 已在 S2 加入），用 cargo metadata 证明 feature/target 闭集。
9. **S8 gate**：写 `test_c1_contract.py`，复用并核验 S2 已固定的 `c1_deny_network.sb`；先让 harness fake-child 正控和全部负控、secret poison expected-fail 子运行、guard canary 通过。
10. **S9 冻结/candidate**：确认 POST-C1-UREQ-SIGNOFF，生成 build profile 与 identity manifest；单次 `--phase l2 --seeds 0,25` 正式运行并生成唯一 receipt。S9 后任何源码/manifest/profile/reference/driver/gate 改动都使 candidate 失效，必须从 S9 重新开始。
11. **S10 收口**：更新 README、conformance matrix、deviation ledger，并新增独立 `docs/reviews/v25-m1-c1-closeout-review-<date>.md` 记录 Result/评审对账；本计划正文及附录在 S9 后保持冻结。做获授权的 closeout commit，记录唯一 receipt SHA。README 只写 candidate/WIP head 与符号化 closeout，不写同一 commit 自身 SHA。

### 9.1 执行索引（Goal / Done when / Key files / Dependencies / Size）

总工作量按 4–6 人日控制；S2 可与 S3–S7 并行，不能因并行而省略其 candidate 前置地位。

| Slice | Goal | Done when | Key files | Dependencies | Size |
|---|---|---|---|---|---|
| S0 前置与 pre-probe 签署 | 固定 cache/TZif/语料路径、scenario 绑定和 owner pre-signoff；不编码 | 附录 A pre-probe 五项齐全；cache 125 crate SHA 复核通过；55 pointer/family profile 核验记录完成 | 本计划附录 A；`c1_build_profile.json` 草案输入 | B3 PASS 树；owner 可用 | 0.5d |
| S1 源码对照表 | 每个 build/interpret/history/pricing/deadline variant 对照 oracle 行号 | 附录 B 完整；canonical/outcome/body buffering/history 无未决“默认规则” | `deepseek.py`、`worker.py`、`journal.py`、`pricing.py`、本计划附录 B | S0 | 0.75d |
| S2 guard profile + P-UREQ probe | 先固定 deny-network profile，再 compile-only 证实/证伪 live transport API 可行性并完成 post-probe 签署 | profile 存在且字节固定；probe 编译通过、review 写入、POST-C1-UREQ-SIGNOFF 绑定 SHA；或触发具名停止码 | `c1_deny_network.sb`、`pump/tests/c1_ureq_probe.rs`、ureq probe review、附录 A | S0；profile 是 S3–S7 共同前置；probe S9 前必须完成 | 0.5d |
| S3 模块骨架 | provider/deadline/guard/decimal/TZif 纯逻辑骨架落地 | gate-fake `cargo test` 通过 lifecycle、负零、sci-string、TZif 单测 | `src/provider*.rs`、`resources/*`、`lib.rs` | S0/S1；TZif pin | 0.5d |
| S4 reference/controls | 独立 Python reference 与 synthetic controls 可自检 | reference 对 v5 55 case + B0 四 case ID 自检一致；import AST 白名单可执行 | `m1_c1_reference.py`、`c1_controls.json` | S1 | 0.5d |
| S5 build/tools/pricing | Rust build、tool mapping、pricing 三层对齐 | build/projection/pricing frozen Rust 单测与 reference/frozen 一致；碰撞/重复 fail-closed | `provider/{request,tools,pricing,pydecimal}.rs` | S3/S4 | 0.75d |
| S6 transport/guard/Fake/interpret/history | Fake 全链、deadline facts、interpret 分类、history 重建完成 | Fake 全链复现 B0 两链四 ID；deadline lifecycle controls 两侧一致并核资格/锁/债务 | `provider/{transport,guard,fake,interpret,history}.rs` | S5 | 1.0d |
| S7 driver/targets | contract driver 与 feature target 闭集完成 | driver O_EXCL/0600 输出；cargo metadata/check 证明 gate-fake/live-http target 选择正确 | `c1_contract_driver.rs`、`c1_ureq_probe.rs`、`pump/Cargo.toml` | S6 | 0.25d |
| S8 gate | 单文件 C1 gate 四 phase、自控、正负控完成 | harness fake-child replay 接受、负控全拒绝；secret poison expected-fail 有效；guard canary 通过；development receipt acceptance=false | `test_c1_contract.py`；复用 `c1_deny_network.sb` | S2 profile + S4/S7 | 0.5d |
| S9 冻结/candidate | profile/manifest 对应最终源码，单次正式双 seed L2 | 四份身份快照一致；seed 0/25 完整 PASS；预算达标；唯一 receipt SHA 生成 | `c1_build_profile.json`、`c1_identity_manifest.json`、candidate evidence | POST-C1-UREQ-SIGNOFF + S8 | 0.25d |
| S10 收口 | 更新 README/matrix/ledger、新增独立 closeout review，并形成获授权 closeout commit | README 写 candidate/WIP head 与符号化 closeout；matrix/ledger/closeout review 完整；B2/B3 owner-ruled 回归满足；closeout 路径集明确；无 push 除非另行授权 | `v25/README.md`、matrix、ledger、`v25-m1-c1-closeout-review-<date>.md` | S9 | 0.25d |

### 9.2 development/candidate 与 Git 写授权边界

- S0–S8 是 development：可以写源码和运行 dry-run，但所有 development receipt 恒 `acceptance=false`，不得作为 C1 PASS 证据。
- S9 才允许 candidate：identity manifest 必须对应最终源码；S9 后任何源码/manifest/profile/reference/driver/gate 改动都使 candidate 失效，必须从 S9 重新开始。
- 本文创建时不预授权 Git 写；2026-11-28 owner 已给出 bounded 授权，封闭表已冻结在附录 A1.6。首次 commit 前必须复核该表逐项不变：base commit、branch 名称、WIP1/WIP2 精确路径集、ureq probe 并入 WIP1、closeout 精确路径集、本地 stage commit/延后 push 例外、push 不授权。任何计划外路径、WIP 超支或 push 请求都需要新的 owner 改裁。
- 默认纪律沿用 B3：`MAX_WIP=2`、逐路径 `git add`、禁止 `git add -A/--no-verify`、不 amend/reset/force-push。若 WIP 预算不足或需要计划外路径，停止在 INCOMPLETE。kernel 原文“A/B/C…不拆 milestone commit”和 B3 的具名本地 stage 偏差不得被解释成无条件通用授权。

## 10. 验证命令与收口

### 10.1 命令形状与退出码

- C1 gate 与 reference 都是独立脚本，直接以 `uv run python ...` 执行；退出码语义固定为：`0=PASS`、`1=FAIL`（实现了但不符合合同）、`2=UNVERIFIED/INCOMPLETE`（环境、工具链、cache、证据或前置不足）。不得使用 pytest 作为验收入口。
- prepare/replay/controls 是 development/debug phase，receipt 恒 `acceptance=false`。唯一 candidate acceptance receipt 由自包含的单次 `--phase l2 --seeds 0,25` 生成：它在一个 fresh evidence dir 内完成构建核验、两个 seed 全集执行、四份身份快照、聚合预算和最终 receipt。不存在两个独立 L2 component receipt 后再聚合的 ambiguity。
- 正式 uv/Python/Cargo/driver/reference 进程都必须受 `v25/gate/c1_deny_network.sb` OS guard；环境固定 `UV_OFFLINE=1 UV_NO_SYNC=1 UV_NO_ENV_FILE=1 PYTHONDONTWRITEBYTECODE=1`。gate 先做本地网络 canary 正控。即使 `--offline` 已禁用 crates.io 访问，也不能省略 guard。
- evidence 根目录必须在允许私有根下且预先不存在；gate 以 `0700` 创建，文件 `0600`/`O_EXCL`。示例路径只作形状说明，执行时替换为唯一不存在路径。
- 预算单位固定为二进制：`MiB=2^20`、`GiB=2^30`；全局 free floor 为 4GiB。30min/512MiB 是唯一 candidate L2 evidence dir 及其全部子进程产物的合计口径；development dry-run 使用独立证据目录，不计入 candidate receipt，但也不得复用/覆盖。

### 10.2 Rust 验证命令（形状；准确 cache/toolchain 在 S0 固化到 build profile）

```sh
export REPO="$PWD"
export CARGO_HOME="$REPO/prompt-exports/v25-m1-a3-coordinator-20261110-01/independent-01/batch/cargo-home"
export CARGO_TARGET_DIR="$REPO/prompt-exports/c1-target-<unique>"
export CARGO="/Users/wxl/.rustup/toolchains/1.96.0-aarch64-apple-darwin/bin/cargo"
export M="$REPO/v25/rust/Cargo.toml"

run_guarded() {
  /usr/bin/sandbox-exec -f "$REPO/v25/gate/c1_deny_network.sb" \
    /usr/bin/env -i \
    HOME="$HOME" PATH="/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin" \
    TMPDIR="${TMPDIR:-/tmp}" \
    UV_OFFLINE=1 UV_NO_SYNC=1 UV_NO_ENV_FILE=1 PYTHONDONTWRITEBYTECODE=1 \
    CARGO_HOME="$CARGO_HOME" CARGO_TARGET_DIR="$CARGO_TARGET_DIR" \
    "$@"
}

run_guarded "$CARGO" fetch  --manifest-path "$M" --offline --locked
run_guarded "$CARGO" fmt    --manifest-path "$M" --all -- --check
run_guarded "$CARGO" clippy --manifest-path "$M" --workspace --all-targets --offline --locked --no-default-features --features gate-fake -- -D warnings
run_guarded "$CARGO" test   --manifest-path "$M" -p pg-agent-pump --offline --locked --no-default-features --features gate-fake
run_guarded "$CARGO" check  --manifest-path "$M" -p pg-agent-pump --bin pg-agent-pump --offline --locked --no-default-features --features live-http
run_guarded "$CARGO" check  --manifest-path "$M" -p pg-agent-pump --offline --locked --no-default-features --features live-http --tests
run_guarded "$CARGO" metadata --manifest-path "$M" --offline --locked --no-default-features --features live-http --format-version 1
# gate-fake 构建的 tree/driver 符号审计中不得出现 ureq/rustls；禁止 --all-features。
```

S0 必须先核实 stable 1.96.0 工具链已经存在，避免 rustup 自动安装；若路径或 host triple 不同，必须在 build profile 中固定实际已批准路径，不得在线解析。

### 10.3 Python/gate 验证命令（计划接口）

`test_c1_contract.py` 采用 `--phase prepare/replay/controls/l2` 独立入口。所有公开 phase 要求 `PG_AGENT_C1_EVIDENCE_DIR` 与 `--evidence-dir` 完全相同；不一致在任何构建前 exit 2。`PG_AGENT_C1_SEEDS` 只在 l2 出现且必须严格等于 `0,25`，同时 `--seeds 0,25`；prepare/replay/controls 禁止该变量。

```sh
run_guarded /opt/homebrew/bin/uv run python v25/tests/m1_c1_reference.py --self-check

BASE="$REPO/prompt-exports/c1-evidence-<unique>"
mkdir -p "$(dirname "$BASE")"  # parent 可存在；phase evidence dir 本身不得存在

# development prepare
E="$BASE/prepare"; test ! -e "$E"
run_guarded PG_AGENT_C1_EVIDENCE_DIR="$E" \
  /opt/homebrew/bin/uv run python v25/tests/test_c1_contract.py \
  --phase prepare --evidence-dir "$E"

# development replay smoke（正式全集在 L2 内执行；这里只做开发调试）
for seed in 0 25; do
  E="$BASE/replay-seed$seed"; test ! -e "$E"
  run_guarded PG_AGENT_C1_EVIDENCE_DIR="$E" \
    /opt/homebrew/bin/uv run python v25/tests/test_c1_contract.py \
    --phase replay --evidence-dir "$E" \
    --build-record "$BASE/prepare/build-record.json" --seed "$seed"
done

# development controls/self-tests
E="$BASE/controls"; test ! -e "$E"
run_guarded PG_AGENT_C1_EVIDENCE_DIR="$E" \
  /opt/homebrew/bin/uv run python v25/tests/test_c1_contract.py \
  --phase controls --evidence-dir "$E" \
  --build-record "$BASE/prepare/build-record.json"

# candidate：单次自包含 L2，内部完整执行 seed 0 与 25，写唯一 acceptance receipt
E="$BASE/l2"; test ! -e "$E"
run_guarded PG_AGENT_C1_EVIDENCE_DIR="$E" PG_AGENT_C1_SEEDS=0,25 \
  /opt/homebrew/bin/uv run python v25/tests/test_c1_contract.py \
  --phase l2 --evidence-dir "$E" --seeds 0,25
```

如需保留多次 development dry-run，必须每次使用新的唯一 `BASE`，不得复用或覆盖任何文件。candidate 只能在 frozen manifest 与 POST-C1-UREQ-SIGNOFF 之后执行。

### 10.4 回归

C1 closeout 前必须冻结精确回归命令。最低要求：当前 workspace/pump 全测试、B2/B3 保护字节与 identity blob 复核、owner 选定的当前树必要回归。按 B3 owner-ruled 先例，B1/B2 gate 脚本不默认在 C1 树重跑完整旧 L2；若 owner 确需重跑旧完整 L2，必须单独授权并计入选项预算。不得仅引用历史 receipt 代替当前树回归，也不得把“重跑 B2/B3”模糊写成无边界义务。

### 10.5 收口条件

- C1 candidate L2 输出 PASS，并打印唯一 receipt SHA-256。
- 两个 seed `0,25` 在同一 L2 进程/同一 manifest 下完整执行；没有 skip；每个 family 计数非零；四份身份快照一致。
- L2 总耗时 ≤30min，evidence ≤512MiB；guard canary 通过；live-http compile/config check 通过；gate-fake driver 不含 ureq/rustls。
- README、conformance matrix、deviation ledger 与独立 `docs/reviews/v25-m1-c1-closeout-review-<date>.md` 已更新。README 记录 candidate/WIP head、manifest/receipt SHA 和符号化 closeout；实际 closeout SHA 只在 commit 后的外部汇报中记录，不回写同一 commit；本计划在 candidate 后不再修改。
- matrix/ledger 明确：覆盖面 provider/history/pricing/SECRET/Fake 全链；live-http 仅编译/配置检查；不覆盖 M1 acceptance、真实 provider、网络、PG；移交 G 的 GAP-SCENARIO-TARGET、synthetic reference-only、live-only-compile 及其他偏差。

C2 从该 receipt 开始。C1 PASS 不关闭 M1，也不授权 C2–C5/G 的任何省略。

## 11. References

- `docs/plans/v25-m1-rust-contract-kernel-2026-11-08.md`（M1/C1 定义、三段合同、依赖图、Done-when）
- `docs/plans/v25-m1-completion-recovery-2026-11-12.md` §3.6（绝对 deadline D/J、completion/termination/join、join_timeout）
- `docs/reviews/v25-m1-c1-deadline-implementation-route-2026-11-11.md`（已选 transport route）
- `docs/plans/v25-m1-resource-efficient-test-design-2026-11-24.md`（C1 L2 family/seed/预算冻结）
- `docs/plans/v25-m1-b3-registry-launcher-plan-2026-11-27.md` 与 `v25/tests/test_b3_contract.py`（阶段/gate 纪律参照）
- `v25/tests/test_b2_contract.py`（严格 differential/fake-child 模式参照；只借鉴语义，不 import）
- `v24/host/deepseek.py`、`v24/host/worker.py`、`v24/host/journal.py`、`v15/provider/pricing.py`（只读 Python oracle）
- `v24/b0/golden/provider_requests_v1.json`（B0 request byte anchors）
- `v25/rust/Cargo.toml`、`v25/rust/crates/pump/Cargo.toml`（pinned Rust 依赖/feature 边界）
- `docs/reviews/v25-m1-c1-provider-history-pricing-plan-critique-2026-11-28.md`（design critique；本文已按 Must-fix/Should-fix 修正）

### 附录 A：owner 签署（分两段；A1 已填写，A2 明确未填写）

**A1 pre-probe（S0 填写，2026-11-28）**：本段只记录 probe 前已经能够核验的事实、owner 已给出的 bounded 授权和停止规则。**它不记录、不暗示、不预填任何 ureq probe 编译结论。** 本 preparation slice 未运行 cargo/uv，未访问网络，未写 provider 实现，未 commit/push。

**Review provenance caveat**：`docs/reviews/v25-m1-c1-provider-history-pricing-plan-critique-2026-11-28.md` 的 Final READY 绑定计划 SHA-256 `4f2e743ed20b026c80a15889cd6ee38be2b89399b9d65bababa3127bb83dc044`。当前文件因 owner 明确指示的 TZif carrier amendment、A1/A2 填写、guard/profile 与封闭 Git 表而已不同于该 SHA；本 preparation slice 不声称对当前 bytes 有新的独立 READY re-review。owner 的 2026-11-28 决定是后续合同修订输入，而不是由 agent 代签的 review verdict。

#### A1.1 PRE-C1-OWNER-SIGNOFF 状态

- 签署状态：**owner approved（bounded, 2026-11-28）**。批准范围只包括：按本节固定输入执行后续 compile-only ureq probe 的授权、TZif host-derived archive amendment、v6 不新增 provider vector、复用已 pin `sha2`、以及附录 A1.6 的本地 Git 写边界。
- 明确不批准：真实 provider/网络访问、在线依赖解析、runtime ureq probe 结论预填、push、force/amend/reset、超出 A1.6 路径闭包的 Git 写。
- 后续 P-SHA256/P-UREQ/P-BIGDEC 的实际执行结论仍属于 S2/S3+；A1 只确认依赖 pin、cache byte identity 与既有源码/API 事实。

#### A1.2 cargo cache、toolchain 与依赖 pin 核验

核验方式：本地只读 Python/SHA-256 检查；未执行 cargo/uv，未访问网络。

| 项 | 已核验事实 |
|---|---|
| cache 路径 | `/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/prompt-exports/v25-m1-a3-coordinator-20261110-01/independent-01/batch/cargo-home`（存在；`registry/cache/index.crates.io-1949cf8c6b5b557f` 存在） |
| lock/cache 一致性 | `Cargo.lock` 中带 checksum 的 crate entries = **125**；cache `.crate` 文件数 = **125**；SHA-256 全部一致 = **125/125**；missing=0；mismatch=0 |
| lock identity | `v25/rust/Cargo.lock` bytes=29312，SHA-256 `4fb7b1467879ab44c3ad32a5a67e9de61e9e92f09d3fb013e7b1c6fff496cd8f` |
| workspace manifest identity | `v25/rust/Cargo.toml` SHA-256 `b0b3695f01871773ffd5ebcdae57fca79e54b953be6fcf482926e4750739d114`；`v25/rust/crates/pump/Cargo.toml` SHA-256 `4009a3e40fb1088081ee87a677b63e961ea1c69c788ae4e8b0937e9ac1c43e59` |
| toolchain | workspace `rust-version="1.96"`、edition 2024；`/Users/wxl/.rustup/toolchains/1.96.0-aarch64-apple-darwin/bin/rustc` 存在，version output `rustc 1.96.0 (ac68faa20 2026-05-25)`；`/Users/wxl/.rustup/toolchains/1.96.0-aarch64-apple-darwin/bin/cargo` 存在且 executable。因本 slice 禁止运行 cargo，未采集 `cargo --version`，后续 build profile 必须固定该绝对 cargo path。 |

| crate | workspace pin / feature 边界 | lock+cache SHA-256 |
|---|---|---|
| `sha2` | `=0.11.0`, `default-features=false`；pump 已 `sha2.workspace=true`；C1 不新增依赖 | `446ba717509524cb3f22f17ecc096f10f4822d76ab5c0b9822c5f9c284e825f4` |
| `ureq` | `=3.3.0`, `default-features=false`, `features=["rustls"]`；pump optional，只属 `live-http` | `dea7109cdcd5864d4eeb1b58a1648dc9bf520360d7af16ec26d0a9354bafcfc0` |
| `rustls` | `=0.23.40`, `default-features=false`, `features=["std","ring","tls12"]`；pump optional，只属 `live-http` | `ef86cd5876211988985292b91c96a8f2d298df24e75989a43a3c73f2d4d8168b` |
| `bigdecimal` | `=0.4.11`, `default-features=false`, `features=["std"]` | `8fa3f3d8cbf4dffcfe4991de61d012bef509a409ecbe9dd41049bfe32b4d4653` |

`sha2` pre-probe 结论：允许复用已 pin crate，禁止手写替代或新增依赖。只读源码核对显示 crate `sha2-0.11.0/src/lib.rs` 公开 `digest::{self, Digest}`（line 19）并定义 `Sha256`（line 36）；当前树已有 B 系列 Rust 代码使用 `sha2::{Digest, Sha256}`。这不是 P-SHA256 的 compile/NIST 结果；P-SHA256 仍必须在后续 guard 内实跑，本段不预填。

#### A1.3 TZif pin、host-derived amendment/deviation 与许可

**具名合同偏差**：原 Q4 要求以固定 PyPI `tzdata` wheel 为 carrier。owner 在 2026-11-28 明确批准改为接受下述已归档 host-derived 2026f Asia/Shanghai TZif bytes。该偏差必须在 plan/meta/manifest/receipt/closeout 中逐项声明；**任何位置都不得称该资源来自 PyPI wheel**。

| 项 | 已核验事实 |
|---|---|
| archive | `prompt-exports-archives/v25-m1-c1-pure-source-draft-20261111-01.tar.zst`；bytes=116866；SHA-256 `c1ddd0bbd7941210bc6c8dd20a97bffd160a1fc76cb618cef404e8fee7c0f3d2` |
| archive member | `v25-m1-c1-pure-source-draft-20261111-01/resources/asia_shanghai.tzif`；bytes=561；SHA-256 `64ffc2e43a94435a043c040d1d3af7e92d031adc78e7737af1861baa4eeef3e6`（与 owner reported resource SHA 完全一致） |
| archived meta | `resources/asia_shanghai.meta.json` SHA-256 `7749f51fab7e0ba5a58084e895da0fd78d8abcef9aef88719a66a3e39ce24ac3` |
| version member | `resources/tzdata.version` bytes=6，content `2026f\n`，SHA-256 `9f9a9e6bfd18cd6a0a4d65764931072577edcbb731981a068ef52bba6615b1de` |
| rules source | `resources/tzdata.zi` bytes=107344，SHA-256 `d1ff834c282ae649b0811a397d2996bedae453c009f55db88d9cdcef82bfccfa`；line 1 `# version 2026f-rearguard`，line 3 `This zic input file is in the public domain.` |
| host provenance | 当前 `/usr/share/zoneinfo/Asia/Shanghai` realpath 为 `/private/var/db/timezone/tz/2026f.1.0/zoneinfo/Asia/Shanghai`；当前 host bytes 仍为 561 bytes 且 SHA-256 同为 `64ffc2e43a94435a043c040d1d3af7e92d031adc78e7737af1861baa4eeef3e6`。这只是 provenance 对照；实施不得重新从 host 拷贝。 |
| TZif structure | `TZif2`；v2 counts `(isutcnt=0,isstdcnt=0,leapcnt=0,timecnt=29,typecnt=3,charcnt=12)`；first transition `1900-12-31T15:54:17Z`，last transition `1991-09-14T17:00:00Z`；footer exact bytes `\nCST-8\n`，是固定偏移 footer。ttinfo 包括 LMT `+29143s`、CDT `+32400s,isdst=1`、CST `+28800s,isdst=0`。 |
| license | IANA/zic input public-domain。无 PyPI wheel carrier，因此无 `tzdata` wheel Apache-2.0 carrier 事实；meta 必须写 `carrier:"none; not a PyPI wheel"` 或等价否定句，不得虚构 wheel license。 |

S0 footer 核验结论：footer 为固定形式 `CST-8`，满足 §5.2 对最小 TZif parser 的资源限定；1986–1991 DST 必须来自 transition table，不得用固定 +08 替代全部历史时段。若后续提取 bytes 的 SHA/size/footer 任一不符，触发 `C1-STOP-TZIF-SOURCE`。

#### A1.4 v6/vector/scenario 决定与机械绑定事实

- owner/计划决定：C1 **不新增** `v25/vectors/v6/provider/`，也**不修改** `v25/vectors/v6/v5-applicability.json`。当前已核验 `v25/vectors/v6/` 无 `provider` 目录。
- `v25/vectors/v6/v5-applicability.json` bytes=920650，SHA-256 `e497533603e1395dd50c6033e7f9e2346dd99b89c7710fd3ce6c10deca3af11d`。
- `v25/gate/scenarios_m1.json` bytes=12999206，SHA-256 `cb902ab363f90a35b6721deb90030838357dcfc48ea9f8a74198f9d7839ceddb`；`scenarios` rows=28729，其中 `V5:provider/...` 且 family `V5-APPLICABILITY` 的 row 正好 55。`v25/tests/test_contracts.py` 不存在；五个 C1 target row 的 family/source 分别为 `PROVIDER-BUILD`、`PROVIDER-INTERPRET`、`HISTORY-NEXT`、`PRICING`、`SECRET-BOUNDARIES` → `v25/tests/test_contracts.py`，所以 receipt 必须保留 `scenario_target_binding:"unbound:test_contracts.py"` 与 GAP-SCENARIO-TARGET。
- frozen v5 provider corpus identity/count：

| file | cases | SHA-256 |
|---|---:|---|
| `v25/vectors/v5/provider/build.json` | 7 | `1965fd1fab696d381c37e4dd8b4803989b17de19731498164b9ae2c061c0f1f2` |
| `v25/vectors/v5/provider/history.json` | 1 | `d8b1276daae3a94d6ffec1c56d25ad93ba6de494f5693d45419a404e82d0fe75` |
| `v25/vectors/v5/provider/interpret.json` | 5 | `0f3c6a46d0f2b3482e2c5f2fb0f6adee6087b8a5b07079b5028a5006d2874e6c` |
| `v25/vectors/v5/provider/pricing.json` | 36 | `8d54ef7b3c7e6c1aa1dbce5a2ba4d7573a70f2c60e9c01ddc2510c50380badf4` |
| `v25/vectors/v5/provider/projection.json` | 6 | `92d1758df19a6691c2f4f679106e78addd461b001ff7bbd5686ace98ed9980a1` |

- B0 golden file `v24/b0/golden/provider_requests_v1.json` bytes=8650，SHA-256 `36ed983f0302c374fc92b3153c0c2a5dbb0fbb722665394ef5643bc51d86e921`。四个 case ID 全部保留：`provider.success.request1`（341B，`37ab4a8b8d5f2aae86689dd8f7703c33cc70acdb7c977a504a14d24d44ee3fec`）、`provider.success.request2`（687B，`55b0520db96aaa118cfb253d5ef7ccc42c0c8260fd18894d1f53436389ead8c4`）、`provider.known_error.request1`（341B，同 request1 digest）、`provider.known_error.request2`（690B，`bd48617e3628fb2fc847519acf7f3d9e297a95566a8b06a1f071d2013562af40`）。digest 层去重为 3，case ID 不得去重。

#### A1.5 ureq probe 授权、固定输入与停止规则（非结论）

授权：只允许 compile-only probe。probe 不得发送网络请求、不得解析真实 provider 域名、不得访问 crates.io/网络、不得写入 live transport 产品实现。probe target 固定为 `v25/rust/crates/pump/tests/c1_ureq_probe.rs`，Cargo target 必须 `required-features=["live-http"]`；编译形状为 `--no-default-features --features live-http`，offline+locked，并受 `v25/gate/c1_deny_network.sb` guard。固定依赖输入为 A1.2 的 `ureq=3.3.0`、`rustls=0.23.40`、125/125 cache 和 rust toolchain path。

probe 必须核验且只能核验 Q3 五点：

1. ureq 3.3.0 public API 是否允许自定义 Connector，并把自有 TCP stream 作为 chained transport 交给内置 `RustlsConnector`；失败停止码 `C1-STOP-UREQ-CONNECTOR`。
2. public API 是否允许注册自定义 Resolver，且 helper thread JoinHandle 可留在 owner-visible registry；失败停止码 `C1-STOP-UREQ-RESOLVER-JOIN`。
3. Agent 是否可配置 redirect=0、无 proxy、非 2xx 不转 error，从而取得原始 3xx/4xx/5xx response；失败停止码 `C1-STOP-UREQ-RAW-STATUS`。
4. 外层 guard 是否能拿到 `TcpStream` clone 以便 D 到期 `shutdown(Both)`；失败停止码 `C1-STOP-DEADLINE-UNENFORCEABLE`。
5. 编译/配置检查能否静态核验证书根、hostname/SNI、证书验证、无 DefaultConnector/default resolver/proxy/redirect fallback、每次调用独立 Agent、D 流向 connector/resolver/TLS/write/read/body buffering/interpret 前后检查；失败停止码 `C1-STOP-UREQ-SECURITY-CONFIG`。

probe 执行后无论通过或停止都必须写固定路径 `docs/reviews/v25-m1-c1-ureq-probe-2026-11-28.md`；任一停止码触发时，该文件列证据和候选路线，owner 裁决后才能继续。`live-http 移出 M1`、换 pin、或新增实现路线都不是本授权的默认处置。

#### A1.6 C1 deny-network guard profile 与 Git 写授权封闭表

guard profile 已在任何正式 cargo/uv/probe 前创建：`v25/gate/c1_deny_network.sb`。精确 bytes 为：

```text
(version 1)
(allow default)
(deny network*)
```

bytes=44，SHA-256 `5c358b8d847211333e7ba22df82d84f796b5f30a41a2682209a949d783adbd08`。语义沿用 B1/B2/B3 的 `(allow default)`+`(deny network*)` 实践；C1-specific 边界是 standalone `-f` profile、无 Unix-socket carveout、无机器/ scratch-dependent path rule。后续 gate 只能核验并复用这些 bytes；任何改动都使 candidate identity 失效。

**Git bounded authorization（owner approved, local only）**

下文精确文件名是对正文 `<date>` 占位符的封闭实例化；实施/closeout 必须使用这些精确路径，不得按实际执行日另选日期。

| 项 | 冻结值 |
|---|---|
| base commit | `6efa7e83dfe2c3fed3bc7ab8e1c10cd48b00218c`（short `6efa7e8`，B3 PASS base） |
| branch | `v25/m1-c1-2026-11-28`；本 preparation slice 已从 base 创建/切换，HEAD 仍为 base，未产生 commit |
| commit budget | `MAX_WIP=2`，另加 1 个 closeout commit；ureq probe **不独立 commit，并入 WIP1** |
| push | 不授权；branch/local commits only。禁止 force-push、amend、reset、`git add -A/.`、`--no-verify`。任何 push 或计划外路径须重新 owner 改裁 |
| commit order | WIP1 → WIP2 → closeout；single-parent；不按路径批量 sweep；commit 前逐路径 `git add` 并复核 `git status` |

**WIP1 精确路径闭包（pre-candidate implementation + probe；只允许这些路径）**

- `docs/plans/v25-m1-c1-provider-history-pricing-plan-2026-11-28.md`
- `docs/reviews/v25-m1-c1-provider-history-pricing-plan-critique-2026-11-28.md`
- `docs/reviews/v25-m1-c1-ureq-probe-2026-11-28.md`
- `v25/gate/c1_deny_network.sb`
- `v25/rust/crates/pump/Cargo.toml`
- `v25/rust/crates/pump/src/lib.rs`
- `v25/rust/crates/pump/src/provider.rs`
- `v25/rust/crates/pump/src/provider/request.rs`
- `v25/rust/crates/pump/src/provider/tools.rs`
- `v25/rust/crates/pump/src/provider/transport.rs`
- `v25/rust/crates/pump/src/provider/deadline.rs`
- `v25/rust/crates/pump/src/provider/guard.rs`
- `v25/rust/crates/pump/src/provider/fake.rs`
- `v25/rust/crates/pump/src/provider/live.rs`
- `v25/rust/crates/pump/src/provider/interpret.rs`
- `v25/rust/crates/pump/src/provider/history.rs`
- `v25/rust/crates/pump/src/provider/pricing.rs`
- `v25/rust/crates/pump/src/provider/pydecimal.rs`
- `v25/rust/crates/pump/src/provider/tz.rs`
- `v25/rust/crates/pump/resources/asia_shanghai.tzif`
- `v25/rust/crates/pump/resources/asia_shanghai.meta.json`
- `v25/rust/crates/pump/tests/c1_contract_driver.rs`
- `v25/rust/crates/pump/tests/c1_ureq_probe.rs`
- `v25/tests/m1_c1_reference.py`
- `v25/tests/fixtures/c1_controls.json`
- `v25/tests/test_c1_contract.py`

`v25/rust/crates/pump/src/types.rs` **不在**授权闭包；附录 B 的结论是 `DispatchOutcome` 组合表达足够，无需修改。若实施推翻该结论，停止并请求逐路径 owner 改裁。

**WIP2 精确路径闭包（candidate freeze artifacts）**

- `v25/gate/c1_build_profile.json`
- `v25/gate/c1_identity_manifest.json`

**closeout 精确路径闭包**

- `v25/README.md`
- `docs/reviews/v25-rust-control-pump-conformance-matrix-2026-11-06.md`
- `docs/reviews/v25-rust-control-pump-deviation-ledger-2026-11-06.md`
- `docs/reviews/v25-m1-c1-closeout-review-2026-11-28.md`

**只读 authority inputs（可用于核验/manifest，不因本授权 staging；若需修改其中任何 Git-tracked 文件即停止改裁）**

- Python oracle：`v24/host/deepseek.py`、`v24/host/worker.py`、`v24/host/journal.py`、`v15/provider/pricing.py`、`v15/provider/deepseek.py`
- frozen inputs：`v24/b0/golden/provider_requests_v1.json`、`v25/vectors/v5/provider/build.json`、`history.json`、`interpret.json`、`pricing.json`、`projection.json`、`v25/vectors/v6/v5-applicability.json`、`v25/gate/scenarios_m1.json`
- Rust read-only hooks/manifests：`v25/rust/Cargo.toml`、`v25/rust/Cargo.lock`、`v25/rust/crates/pump/src/types.rs`、`clock.rs`、`canonical.rs`、`journal.rs`、`registry.rs`
- authority docs：`docs/plans/v25-m1-rust-contract-kernel-2026-11-08.md`、`docs/plans/v25-m1-completion-recovery-2026-11-12.md`、`docs/reviews/v25-m1-c1-deadline-implementation-route-2026-11-11.md`、`docs/plans/v25-m1-resource-efficient-test-design-2026-11-24.md`
- local non-git inputs：A1.2 cargo cache directory、A1.2 rust toolchain paths、A1.3 TZif archive。它们作为 local evidence/input 记录 SHA/path，不由本表加入 Git。

**明确排除**：当前工作区中 unrelated untracked B-series/other files 不得进入任何 C1 commit，包括但不限于 `docs/investigations/repoprompt-context-builder-worktree-projection-2026-11-26.md`、`docs/investigations/v25-m1-b3-oracle-pass-execution-blocker-2026-11-26.md`、`docs/plans/v25-m1-b1-efficient-closeout-plan-2026-11-24.md`、`docs/plans/v25-m1-b2-wire-process-plan-2026-11-25.md`、`docs/plans/v25-m1-b3-registry-launcher-plan-2026-11-26.md`、`docs/plans/v25-m1-b3-registry-launcher-plan-2026-11-27.md`、`docs/reviews/R17-DURABLE-ADDENDUM-ACCEPTANCE.CANDIDATE.json`、`docs/reviews/ROOT-RELEASE-ACCEPTANCE.R17D.CANDIDATE.json`、`docs/reviews/v25-m1-b2-plan-critique-2026-11-25.md`、`docs/reviews/v25-m1-b3-registry-launcher-plan-critique-2026-11-26.md`，以及 `prompt-exports-archives/` 下除 A1.3 具名 C1 archive 被只读引用外的所有文件。

**A2 post-probe（S2 后、S9 前填写）**：**POST-C1-UREQ-SIGNOFF / ACCEPTED**。owner 于 2026-11-28 明确接受 S2 compile-only ureq probe 的实际 PASS 结论并签署 POST-C1-UREQ-SIGNOFF。probe source SHA-256：`38aa86cef251a224b15bf93f729c1c6fd672e8736ad69895cf59e6b442c6798f`；review SHA-256：`1d457209d5af27b18a57a7739db101030d7953ea4eae4cb23a8f6b491553c310`；probe executable SHA-256：`a2e415a340bec9e69cd0a5d3c9a61d4608ad1c5796958f48d63cd31287c91009`；review path：`docs/reviews/v25-m1-c1-ureq-probe-2026-11-28.md`。边界保持 compile-only：无真实网络、无 provider runtime、无 M1 acceptance；本签署不把这些边界扩展为 live transport 正确性或候选验收。

### 附录 B（S1 填写）：源码行号对照表

列含义：variant 或分支、oracle 文件与行号、本计划的默认规则、核对结论。本表由直接阅读当前工作区源码得出；未运行 cargo/uv。行号引用 Python oracle、Rust hook、权威计划和已批准 cache 中的 crate 源码。结论中没有发现需要立即触发 `C1-STOP-CONTRACT-CONFLICT` 的冲突；所有 intentional deviation/clarification 集中在 B9。

#### B1 canonical serialization 与 response bytes decode

| variant/分支 | oracle/source 行号 | 计划默认规则 | 核对结论 |
|---|---|---|---|
| request canonical JSON | `v24/host/deepseek.py:113-115`；`v24/host/journal.py:64-69` | 等价于 `json.dumps(ensure_ascii=False, sort_keys=True, separators=(",",":"), allow_nan=False)` | Python oracle 固定这四项。Rust `canonical.rs` 的 string quoting 输出 UTF-8、只转义 control/quote/backslash（`v25/rust/crates/pump/src/canonical.rs:1622-1645`），Python/J domain separator 无空格（`1678-1692`），非 finite number 在 encode 拒绝（`1709-1715`）。 |
| object key ordering | Python `sort_keys=True` 语义；`v25/rust/crates/pump/src/canonical.rs:190-191` 的 `BTreeMap<Text,usize>`，`480-500` materialized object，`1728-1756` encode | key 按 Unicode code point 排序 | `Node::Object` 用 `BTreeMap<Vec<u32>,_>`，其 ordering 是 Unicode scalar code point sequence 的 lexicographic order；Python encode 不改用 PG byte-length ordering。结论：兼容。 |
| float repr | `v25/rust/crates/pump/src/canonical.rs:995-1013`、`1088-1121` 及后续 exact-distance 选择 | float 采用 Python `repr` | Rust 已有 `python_float_repr`，目标就是 shortest round-trip binary64 / ties-to-even；不应在 provider 内另写序列化器或用 serde/rust `Display`。 |
| request body construction | `v24/host/deepseek.py:230-251`；`v25/rust/crates/pump/src/canonical.rs:416-500` public constructors、`522-526` `PythonValue::canonical_bytes` | `canonical.rs` 若满足四点则复用 | **结论：兼容，但必须使用 `PythonValue`/arena-style values 并最终 `canonical_bytes()`**。public constructors 可 materialize object/array/text/integer；decode 输入保留 number lexeme/repr。不得用 `serde_json::to_string`、手写 JSON 或 PG domain。 |
| response bytes decode | `v24/host/deepseek.py:446-449`；`v25/rust/crates/pump/src/canonical.rs:505-512` vs `514-520` | response bytes 必须按 oracle 解码 | oracle 是 `json.loads(raw.decode("utf-8"))`：先 strict UTF-8 decode，再做 JSON parse；**没有 CPython `json.loads(bytes)` 的 BOM/UTF-16/32 autodetect**。UTF-8 BOM 会成为 U+FEFF 并导致 JSON parse failure。Rust 必须用 `PythonValue::parse_utf8`（明确无 BOM/UTF-16/32 detection），不得用 `PythonValue::parse`（它有 autodetect）。 |
| duplicate keys/constants | `v25/rust/crates/pump/src/canonical.rs:505-512`、`584-595` | interpret 输入按 Python legacy loads | Python `json.loads` duplicate keys last-wins，且接受 `NaN/Infinity` token；后续 shape/usage validation 决定分类。`parse_utf8` 的 Python domain 与该语义匹配；canonical encode 再拒绝 non-finite，两者不矛盾。 |
| integer boundaries | `v24/host/deepseek.py:118-121`；`v25/rust/crates/pump/src/canonical.rs:219-264`；`v25/rust/crates/pump/src/types.rs:56-84` | token/count 不因机器宽度缩窄 | oracle `_int_token` 接受非 bool 的 Python `int >=0`（任意精度）；Rust `ExactInteger`/PythonValue number lexeme 可保留任意精度。JSON parser 仍需复现 CPython digit policy；pricing 低层 strings/counts 不得缩窄 u64。 |

#### B2 build / pre-send failure variants

计算顺序由 `v24/host/deepseek.py:213-259` 固定：credentials/request/cause/reserve → messages → tools → history validation → provider wire messages/body → estimate/body ceiling → max_output_tokens → reserve/max_tokens → final body。该顺序会影响多重错误时首先暴露的 reason，必须保留。

| variant/分支 | oracle/source 行号 | 计划默认规则 | 核对结论 |
|---|---|---|---|
| `credentials_absent` | `v24/host/deepseek.py:197-200`, `213-214` | AdapterConfig 只携带 presence boolean | oracle 在 build 开头检查 `_api_key` falsy。Rust 用 boolean presence 复现，不传 secret。 |
| `request_invalid` | `v24/host/deepseek.py:215-220` | request 非 dict 或 cause 不在闭集 | cause 闭集在 `v24/host/deepseek.py:49`：`start/steer/respond/continuation/spawn`。 |
| `reserve_zero` | `v24/host/deepseek.py:221-224` | tokens bool/非 int/<=0 | reason 名是 `reserve_zero`，但实际覆盖 missing reserve、missing/non-int/bool tokens 和 tokens<=0。 |
| `input_messages_missing` | `v24/host/deepseek.py:264-268` | start/spawn input.messages 缺失或空 list | oracle 要求 outer list 非空。 |
| `input_messages_invalid` | `v24/host/deepseek.py:270-276` | start/spawn message role/content shape | role 必须 `system/user`，content 必须是 `str`。**空字符串 content 被允许**；“非空”只适用于 outer messages list。这是 B9 澄清。 |
| `history_missing` | `v24/host/deepseek.py:278-280` | steer/respond/continuation 需要非空 history | oracle 对非 start/spawn 的三类统一要求 history list 且非空。 |
| `instruction_invalid` | `v24/host/deepseek.py:282-286` | steer instruction 必须非空 str | exact。 |
| `response_invalid` | `v24/host/deepseek.py:287-291` | respond response 必须 dict | response 用 `_canonical(response)` 变成 user content；extra key 全保留 canonical bytes。 |
| continuation | `v24/host/deepseek.py:278-292` | continuation 用 history | continuation 不追加新 message；仅要求 history 非空并通过后续 validation。 |
| provider wire shape | `v24/host/deepseek.py:226-230`, `295-321` | PreparedCall.messages 必须是 provider wire shape | system/user 只留 role/content；assistant 保留 content（absent 时默认 `""`，但显式 None 仍按原值 None 进入 wire）、可选 reasoning、provider id/name/raw arguments；tool 保留 tool_call_id/content。journal shape 不可替代。 |
| `history_invalid` | `v24/host/deepseek.py:319-320`, `323-360` | history shape 闭集 | system/user content str；assistant content 可缺省/None/str；assistant tool_calls absent/None 允许，非 None 必须 list，每个 call id/name/arguments 均 str；tool message 的 id 必须已出现且 content str。unknown role fail。 |
| `history_missing_reasoning` | `v24/host/deepseek.py:341-344` | 有 tools 时 assistant tool_calls 需 reasoning | 只有 `has_tools` 为 true 且 assistant 的 `tool_calls` 非 None（包括 empty list）时要求 `reasoning_content` str；`tool_calls` absent/None 或无 tools 不要求。 |
| `history_duplicate_tool_call_id` | `v24/host/deepseek.py:345-353` | duplicate assistant provider id fail | seen_ids 只来自 assistant calls；tool result 不加入。 |
| `body_too_large` | `v24/host/deepseek.py:230-237` | ceiling 比较未加 margin 的 body bytes | `estimate=len(canonical(body))+256`；`body_bytes=estimate-256`。ceiling 只比较未加 margin bytes，且在 max_output validation 之前。 |
| `max_output_tokens_invalid` | `v24/host/deepseek.py:238-244` | cap 默认 256，必须精确 int，clamp [1,512] | bool/非 int（包括 `256.0`）失败；**0 和负数不是 failure，而是 clamp 到 1**；>512 clamp 到 512。C1 controls 必须包含负数和 256.0。 |
| `reserve_insufficient` | `v24/host/deepseek.py:245-250` | `max_tokens=min(cap,reserve-estimate)`，不足时 ceiling 分支 | 无 ceiling 时 `reserve_insufficient`；有 ceiling 时 oracle 回退 `min(cap,reserve)`，即使这可能不再保留 framing margin。按 oracle 原样，不发明修复。 |
| `pin_invalid` | `v24/host/deepseek.py:367-372` | pin shape/key validation | **非 dict pin 与 `released_at != None` 一样被 `continue` 跳过，不失败**。剩余 dict pin 的 key 非空 str 否则 `pin_invalid`。 |
| `duplicate_pin_key` | `v24/host/deepseek.py:370-374` | duplicate active key fail | exact。 |
| `descriptor_invalid` | `v24/host/deepseek.py:375-396` | descriptor/tool shape/version/v2 key/parameters/description | v2 要求 `v` type exactly int 且 value 2、`tool.key == pin key` 且不是 `agent.spawn`；v1 走 `version != 1` equality 分支，因此 `True` 也会因 Python equality 被接受，且不检查 tool.key equality。parameters 必须是 dict 且 `type=="object"`；description 缺省 `""` 但若存在必须 str。 |
| `tool_name_collision` | `v24/host/deepseek.py:397-399` | provider name collision fail | exact；不自动去重。 |
| `timeout_invalid` | `v24/host/deepseek.py:176-179`, `203-208`；`v25/rust/crates/pump/src/clock.rs:288-318` | 归入 KnownPreSendFailure 闭集 | Python 在 adapter constructor/lease_ms 抛 `ValueError("timeout_s")`，不是 build 内 AdapterFailure。C1 把它规范化为 pre-send `timeout_invalid` 是 intentional mapping；公式 `min((ceil(timeout_s)+60)*1000,300000)` 与 `v25/rust/crates/pump/src/clock.rs:310-318` 完全一致，范围 `(0,239]`、finite、非 bool 语义一致。 |
| `ModelMismatch` | `v24/host/deepseek.py:452-453` | 不是 pre-send failure | 确认：`model_mismatch` 是 interpret unknown，不属于 build closure。 |

#### B3 tool-name mapping 与 registry authority

| variant/分支 | oracle/source 行号 | 计划默认规则 | 核对结论 |
|---|---|---|---|
| unsafe charset regex | `v24/host/deepseek.py:47` | sanitize 字符集逐字复现 | regex 是 `[^A-Za-z0-9_-]`，每个不匹配字符替换为 `_`。 |
| v1 `_safe_name` | `v24/host/deepseek.py:124-127` | sanitize→strip `_`→base[:80]→empty fallback `tool`→append key UTF-8 SHA256 前 8 hex→final[:128] | exact。`provider_tool_name` public helper 在 `142-146` 也使用 v1，空/non-str key 抛 ValueError；build 内 pin key 先校验。 |
| v2 direct-name condition | `v24/host/deepseek.py:130-139` | safe key 且 len<=80 时直接用原名 | 条件是 `_SAFE_NAME.sub("_",key).strip("_") == key`；因此 key 不只字符集合合法，还不能因 leading/trailing `_` 被 strip 改变。否则回退 v1。 |
| pin iteration skip | `v24/host/deepseek.py:363-369` | 跳过 released pin | 必须扩充为 exact oracle：`not isinstance(pin,dict)` **或** `released_at is not None` 都跳过。这是用户强调的 verified fact；synthetic controls 必须有 non-dict pin case。 |
| descriptor validation/v2 self-consistency | `v24/host/deepseek.py:375-397`；`v24/host/descriptor.py:29-31` | v2 `tool.key == pin key`，`agent.spawn` reserved | exact。provider 只做 projection/self-consistency；approval authority 仍是 registry。 |
| pin order | `v24/host/deepseek.py:402-412` | descriptors 保持 pin 顺序 | Python dict insertion order 使 `descriptors.values()` 跟 active pin iteration order；Rust `ToolNameMap.descriptors: Vec` 必须保序，两个 BTreeMap 只能用于 lookup。 |
| registry authority | `v25/rust/crates/pump/src/registry.rs:294-325`, `1008-1021` | `RegistryRevision::match_tool` 是审批权威 | `ApprovedTool::new_checked` 验证 approval source；`match_tool` 要求 pin key 与 key 相同、tool approved、digest/binding compare。provider 不复制 registry 审批逻辑，只消费已批准投影。 |

#### B4 send、deadline boundary 与 TransportFacts

| variant/分支 | oracle/source 行号 | 计划默认规则 | 核对结论 |
|---|---|---|---|
| oracle send serialization/header | `v24/host/deepseek.py:416-425` | request bytes canonical；secret 仅 Authorization | `payload=_canonical(prepared.body).encode()`；headers 只有 `Authorization: Bearer ...` 与 `Content-Type: application/json`。PreparedCall dataclass `94-110` 不含 secret。 |
| oracle relative send deadline | `v24/host/deepseek.py:422-430` | C1 send/deadline 边界 | oracle 在 send 内用 `monotonic()+timeout_s` 创建相对 deadline。 |
| **C1 absolute D** | `docs/plans/v25-m1-completion-recovery-2026-11-12.md:382-388`；`docs/reviews/v25-m1-c1-deadline-implementation-route-2026-11-11.md:13-17` | D 在 execute admission 生成、包含排队且不得重置 | **确认：C1 的 D 是 completion-recovery 的绝对 owner deadline 合同，不是 deepseek.py 的 relative send deadline**。`timeout_s` 仍用于 adapter 校验/lease 和 owner 计算 D 的输入，但 worker thread 不得重新计时。 |
| transport read bound | `v15/provider/deepseek.py:67-85`, `100-128` | body buffering 读到 EOF，除非 oracle 有上限 | oracle 确实有上限：`_CHUNK=65536`、`_MAX_BYTES=10*1024*1024`（`v15/provider/deepseek.py:21-22`），超过或到 deadline 都 close+ProviderUncertain。C1 不得新增额外上限，但应复现该 10MiB oracle cap。 |
| proxy/redirect | `v15/provider/deepseek.py:30-49` | 无 proxy/redirect fallback | stdlib oracle 已显式 empty ProxyHandler 和 NoRedirect；ureq live route 也必须静态配置 redirect=0/no proxy。 |
| transport return shape | `v24/host/deepseek.py:416-433` | response observation vs outcome 分类拆分 | oracle transport 只返回 `(status, raw bytes, wall_ms)`；headers 不进入 interpret metadata。metadata 来自 body（`v24/host/deepseek.py:472-493`）与 pricing，不应虚构 header set。 |
| completion/termination/join | `docs/plans/v25-m1-completion-recovery-2026-11-12.md:388-394` | LifecycleFacts 完整记录 | completion、main termination、main join、helper terminations/joins 是不同事实。迟到 completion 保留为 Late，不擦除；join_timeout 是进程级非零退出事实，不是普通 unknown。 |
| write evidence / KnownNotSent | `docs/reviews/v25-m1-c1-deadline-implementation-route-2026-11-11.md:14-17`；`v25/rust/crates/pump/src/types.rs:384-400` | KnownNotSent 只能零 HTTP-write 证据 | Python oracle 只给 `ProviderUncertain`，不保留 partial/write evidence；Rust `TransportFacts`/`WriteEvidence` 是 completion-recovery 要求的 intentional augmentation，不是 oracle contradiction。 |

#### B5 interpret classification 与 outcome shapes

顺序要点：HTTP status 分类先行；200 后 strict decode/object/model/choices/message/usage/reasoning validation；然后构造 metadata/reply 并计算 pricing；最后才按 finish_reason 分类。因此 **pricing metadata 可在 finish classification 前进入 reply**，只要 usage 有效且 `_cost` 成功。

| variant/分支 | oracle/source 行号 | 计划默认规则 | 核对结论 |
|---|---|---|---|
| 3xx | `v24/host/deepseek.py:438-439` | unknown `http_3xx` | exact，range 是 inclusive `300 <= status <= 399`。 |
| retryable/5xx | `v24/host/deepseek.py:440-441` | unknown `http_{status}` | 408、429、500–599 exact。 |
| other 4xx | `v24/host/deepseek.py:442-443` | failure `http_status` | exact；reason 不含具体 status。tokens 参数为 0，因此 result usage tokens=0/wall。 |
| other non-200 | `v24/host/deepseek.py:444-445` | unknown `http_{status}` | exact。 |
| non UTF-8/JSON | `v24/host/deepseek.py:446-449` | unknown `response_not_json` | strict UTF-8 then JSON；无 BOM autodetect（见 B1）。 |
| non-object/model mismatch | `v24/host/deepseek.py:450-453` | unknown `response_not_object`/`model_mismatch` | model 字段缺失可接受；存在且不等于 `deepseek-flash` 才 mismatch。 |
| choices/message/usage shape | `v24/host/deepseek.py:454-467` | unknown respective reason | choices 必须恰 1 个 dict；usage 必须 dict 且 prompt/completion 是非负 int（bool rejected）。usage validation 在 finish 分类前。 |
| reasoning shape | `v24/host/deepseek.py:468-471` | unknown `reasoning_invalid` | reasoning 可 absent/None；若非 None 必须 str。 |
| response_id sanitize | `v24/host/deepseek.py:472-474` | metadata shape | id 非 str 或不 match `^[A-Za-z0-9_-]{1,128}$` 时静默置 None，不 failure。 |
| metadata + pricing before finish | `v24/host/deepseek.py:475-494`, `594-617` | pricing metadata 可先 apply | metadata 先含 finish_reason/model/response_id/pricing_revision；`_cost` 在 finish branch 前调用，成功则 update `peak/cost_usd`。因此 content_filter、tool failure/unknown 等后续分支仍可携带 pricing metadata。 |
| content_filter | `v24/host/deepseek.py:495-496` | failure `content_filter` | exact。 |
| stop contradictory/content | `v24/host/deepseek.py:499-515` | stop success/contradictory_finish/content_missing | `tool_calls` 非 list 或非空 list → unknown `contradictory_finish`；content 非 str → unknown `content_missing`；否则 success final。assistant 含 reasoning（若有），不含 tool_calls key。 |
| other finish | `v24/host/deepseek.py:516-519` | unknown `finish_*`/`finish_unknown` | `length/aborted/insufficient_system_resource/other/None` → f-string `finish_{finish}`，所以 None 是 `finish_None`；其他任意值（包括非 string）落 `finish_unknown`。 |
| tool_calls missing/empty/too many | `v24/host/deepseek.py:521-529` | missing unknown；zero/too many failure | missing/non-list → unknown `tool_calls_missing`；empty → failure `zero_tool_calls`；>16 → failure `too_many_tool_calls`。 |
| contradictory content | `v24/host/deepseek.py:530-531` | unknown `contradictory_content` | content None 或 str 合法；其他类型触发。 |
| individual call shape | `v24/host/deepseek.py:532-543` | failure `tool_call_invalid` | call 必须 dict；id 非空 str；function dict；name str；arguments str。**`type` 字段不校验**，extra fields ignored。 |
| duplicate id / unknown name | `v24/host/deepseek.py:544-550` | failure respective reason | duplicate exact；provider name 用 `prepared.tool_map["by_provider"]` 反查，失败 `unknown_tool_name`。 |
| arguments parse | `v24/host/deepseek.py:551-556` | failure `invalid_tool_arguments` | raw arguments 必须 JSON object；raw string 原样保留，parsed args 只进 result/projection，不回写 raw。json.loads 语义包括 duplicate last-wins。 |
| tool success shape | `v24/host/deepseek.py:557-580` | success result/assistant/tool_calls | result is `{"tool_calls":[{"key","args"}]}` plus optional text/usage；assistant content 是 str 或 `""`，assistant tool_calls entries 形状为 `{id,type:"function",name,arguments}`（raw arguments 字符串，不 nested 到 function），reasoning 可保留；top-level `tool_calls` 是 parsed list，每项含 `provider_id/provider_name/key/args/arguments`。 |
| `_unknown` shape | `v24/host/deepseek.py:582-586` | class/result/reply/assistant/tool_calls/reason | result 是 `_usage_result`：tokens 不可得时只有 `{"text":None}`；可得时加 usage。assistant/tool_calls always None；reply 可 None。 |
| `_failure` shape | `v24/host/deepseek.py:588-592` | 同上 | same shape，class failure。 |
| ProviderReply.tool_calls | `v24/host/deepseek.py:60-85`, `484-494` | reply evidence | ProviderReply 构造时 `tool_calls=None` 且 `_tool_calls` 不更新它；即使 tool success，`reply.to_dict()["tool_calls"]` 仍为 None。真正 parsed/raw evidence 在 top-level/assistant。 |
| `_cost` fallback/cache | `v24/host/deepseek.py:594-617` | pricing wrapper broad-catch | prompt/completion None → no pricing；hit/miss 任一缺失或非法则 fallback `hit=0,miss=prompt`；clock/peak/compute 任何 Exception → no pricing；cost None/non-Decimal/non-finite → no pricing；成功返回 `peak` 与 `cost_usd=str(cost)`。v24 metadata 不包含 `priced_at`。 |

#### B6 history behavior

| variant/分支 | oracle/source 行号 | 计划默认规则 | 核对结论 |
|---|---|---|---|
| journal order | `v24/host/journal.py:143-173`, `257-261`；`v25/rust/crates/pump/src/journal.rs:636-650`, `774-781` | canonical order | Python `_records` 按 append/load seq order；`records_for_run` 保留该 order。Rust insert 将递增 index push 到 run bucket，`records_for_run` 按 index order clone。结论：兼容。 |
| seed adoption | `v24/host/worker.py:1422-1430` | first legal seed | `seed is None` 且 payload `seed_messages` 是 list 即采用；若前一个 prepared 没有 list，后续 list 仍可采用。list 元素本身此处不 validate，后续 build validation 才把关。无 seed → empty prefix，不报错。 |
| appended messages | `v24/host/worker.py:1430-1433` | journal order timeline | 每个合法 list 的 item 原样 append；此处不 validate。 |
| assistant/model finish | `v24/host/worker.py:1434-1439` | assistant bucket | `kind=="model_call"` 且 assistant_message dict 才追加 assistant，并为该 effect 建 bucket。raw content/reasoning/provider id/arguments 不在 `_history` 重序列化；build 的 `_provider_messages` 后保留 raw strings。 |
| tool result bucket | `v24/host/worker.py:1440-1446` | parent/ordinal legal 才入 bucket | parent str 且 `isinstance(ordinal,int)`。Python 语义下 **bool 也是 int subclass，因此 bool ordinal 会被接受**；这是 exact oracle 行为，不应擅自收紧。 |
| orphan/duplicate | `v24/host/worker.py:1424`, `1447-1456` | 无 invented failure | parent 无 assistant bucket不投影；重复 tool result 不去重不报错；`NoSeed/OrphanToolResult/DuplicateToolResult` 均不存在。 |
| ordinal ordering | `v24/host/worker.py:1448-1456` | same parent ordinal stable sort | Python `sorted(..., key=ordinal)` 稳定，因此同 ordinal 保持 journal insertion order；tool results 紧跟 parent assistant 后输出。 |
| output shape | `v24/host/worker.py:1455-1456`；`v24/host/deepseek.py:226-230`, `295-321` | compare next request bytes | `_history` 输出 `(seed or []) + messages`；验收不是 journal parse 成功与否，而是下一次 build 的 canonical request bytes。 |

#### B7 pricing、Decimal 与 TZif

| variant/分支 | oracle/source 行号 | 计划默认规则 | 核对结论 |
|---|---|---|---|
| price rates/revision | `v15/provider/pricing.py:28-41` | revision/rate exact | `PRICING_REVISION="deepseek-2026-09-29"`；off rates 0.15/0.003/0.60 per 1M，peak 0.30/0.006/1.20 per 1M。 |
| peak windows | `v15/provider/pricing.py:42-63` | Asia/Shanghai weekday half-open windows | aware datetime 转 Shanghai；weekday Mon–Fri 且 `[09:00,12:00)` 或 `[14:00,18:00)` 为 peak；周末 off；无 holiday calendar；naive/非 datetime → None。 |
| count validation | `v15/provider/pricing.py:66-69` | 非负精确整数 | `type(value) is int` 且 `>=0`；bool 与 int subclass 都不是 exact type int，低层拒绝。 |
| compute_cost layers | `v15/provider/pricing.py:72-94`；`v24/host/deepseek.py:605-617` | low-level error vs public no-price | `compute_cost` model mismatch/peak None/invalid count/non-finite → None，但 `quantize` 的 `InvalidOperation` 可向外抛；adapter `_cost` broad-catch Exception 并返回 None。frozen `ERR:InvalidOperation` 属于低层 arithmetic入口，不是 public wrapper。 |
| Decimal context | `v15/provider/pricing.py:24-31`, `72-94`；本地 CPython 3.14.6 核验 | precision 28/HalfEven arithmetic；1e-12 HalfUp final | Python default context verified `prec=28`, `ROUND_HALF_EVEN`；`quantize(1e-12, ROUND_HALF_UP)` 保留 `-0E-12`，`(+0)+(-0)=+0`、`(-0)+(-0)=-0`、exact cancellation → `+0`。`price-33/34` 的 `ERR:InvalidOperation` 与超 precision quantize 行为一致。 |
| bigdecimal limitation | `bigdecimal-0.4.11/src/lib.rs:217-240`, `358-363`, `1073-1082`, `1185-1188`；`context.rs:20-29`, `39-46` | bigdecimal 只作算术基础 | BigDecimal 是 `(BigInt,int scale)`；zero 的 sign 不能表达 Python negative zero，`is_negative` 依赖 `Sign::Minus`。`with_scale_round` zero 直接返回 `BigInt::zero()`。Context default precision 是 compile-time default 100，不是 Python 28；必须显式构造 precision=28/rounding=HalfEven 的 `Context`（`Context::new` 的 precision 类型是 `NonZeroU64`），并自行保存 sign/InvalidOperation。结论：计划中的 PyDec wrapper 必需，不是可选优化。 |
| TZif peak source | `v15/provider/pricing.py:28-29`；A1.3 | embed same bytes | Python oracle import-time 使用 host `ZoneInfo("Asia/Shanghai")`。C1 不采用宿主可变 lookup，而使用 owner-approved host-derived archive bytes；这是 intentional deviation from both oracle lookup mechanism and original PyPI carrier requirement。 |
| TZif bytes semantics | A1.3 parsed archive | transition+fixed footer | 已核验 `TZif2`、29 transitions 至 1991、footer `\nCST-8\n`。transition table 必须覆盖 1986–1991 DST；last transition 后才可用 fixed footer `CST-8`。不能全年固定 +08。 |
| pricing metadata timing | `v24/host/deepseek.py:475-494` | metadata before finish classification | 已确认（B5）；这与 finish 分支顺序不冲突。 |

#### B8 `DispatchOutcome` suitability 与 clock/journal/canonical hooks

| hook | source 行号 | 核对结论 |
|---|---|---|
| `DispatchOutcome<F>` shape | `v25/rust/crates/pump/src/types.rs:384-400` | variants 是 transport fact classes：`Responded { facts, wall_ms }`、`KnownNotSent { reason, wall_ms }`、`SendUncertain { reason, available_facts, wall_ms }`。`ExactInteger` 可表达 wall/token 宽度（`v25/rust/crates/pump/src/types.rs:56-84`）。 |
| existing usage precedent | `v25/rust/crates/pump/src/line_json.rs:584-689` | business unknown/known_error/success 都可以作为 `facts` 留在 `Responded`；只有 NotStarted 是 `KnownNotSent`，cleanup/interruption 才是 `SendUncertain`。这说明 outer enum 不是 oracle `class success/failure/unknown` 的同名字段。 |
| suitability conclusion | `v25/rust/crates/pump/src/types.rs:387-400` + oracle shape `v24/host/deepseek.py:582-592` | **组合表达足够，无需修改 `types.rs`**：`ProviderOutcome` 必须显式保存 oracle `class` 以及 result/reply/assistant_message/tool_calls/reason；outer `Responded` 表示 transport completion/usable response facts，`SendUncertain` 表示 deadline/transport/lifecycle 不确定，`KnownNotSent` 只用于零 HTTP-write 证据。不得把 HTTP 200 后的 oracle `class:"unknown"` 直接改写成 outer `SendUncertain` 而丢失“传输已完成”的事实。 |
| lease hook | `v25/rust/crates/pump/src/clock.rs:310-318` vs `v24/host/deepseek.py:202-208` | 公式、范围完全一致；model+adapter 时 `min((ceil seconds+60)*1000,300000)`，否则 30000。admission_required 仍须另字段，不能与 lease 合并。 |
| journal hooks | `v25/rust/crates/pump/src/journal.rs:766-781` | `records_for`/`records_for_run` 已存在并保持 insertion index order；journal provider payload keys support `seed_messages/appended_messages/assistant_message/tool_message/parent_effect_id/ordinal`（`v25/rust/crates/pump/src/journal.rs:290-350`）。无需为 C1 修改 journal。 |
| canonical hook | `v25/rust/crates/pump/src/canonical.rs:416-500`, `514-526` | PythonValue public constructors + `parse_utf8` + `canonical_bytes` 足以构建/解析 provider JSON；无需修改 canonical。 |

#### B9 documented ambiguities / intentional deviations / required controls

1. **TZif carrier deviation**：A1.3 是 owner-approved host-derived archive，不是 PyPI wheel。原始 wheel carrier 要求被具名修订；meta/license/manifest 必须如实写否定事实。
2. **deadline contract augmentation**：deepseek.py 的 relative send deadline 不是 C1 D；C1 D/J/completion/termination/join 来自 completion-recovery §3.6。`TransportFacts` 保留 partial/write evidence 是对 Python oracle 的 intentional augmentation。
3. **timeout normalization**：Python constructor/lease 的 `ValueError("timeout_s")` 在 C1 闭集内命名为 `timeout_invalid`；这是 normalization，不新增 oracle behavior。
4. **empty content clarification**：start/spawn 只要求 outer messages list 非空；system/user content 可以是 empty string。若后续有人把“非空消息”解释为 content 非空，将与 oracle 冲突；本表以源码为准。
5. **non-dict pins**：oracle 跳过 non-dict pin，不是 `pin_invalid`；controls 必须覆盖。
6. **max_output_tokens clamp**：0/negative clamp 到 1；>512 clamp 到 512；bool/任何 float（包括 256.0）fail。controls 必须包含 negative。
7. **response body cap**：oracle StdlibTransport 有 10MiB cap；C1 不得声称无限读 EOF，也不得另加更小上限。
8. **strict response decode**：必须使用 strict UTF-8/no BOM autodetect；不得误用 `PythonValue::parse` 的 bytes autodetect。
9. **ordinal bool**：worker 用 `isinstance(ordinal,int)`，bool 按 Python 语义被接受。若未来要拒绝 bool，是具名合同修订，不能由 reference/Rust 共同发明。
10. **ProviderReply tool_calls**：reply 内 tool_calls 永远 None；raw/parsed evidence 在 top-level `tool_calls` 与 assistant message。reference/Rust schema 不得“修正”这一点。
11. **bigdecimal**：默认 Context precision 100 不能用于 Python compatibility；必须显式 precision 28/HalfEven（`NonZeroU64` precision），并用 PyDec wrapper 表达 negative zero 与 InvalidOperation。
12. **scenario target gap**：`M1-TARGET` 五行指向不存在的 `v25/tests/test_contracts.py`；这是已知 GAP-SCENARIO-TARGET，不得创建 shim 冒充消除。
13. **synthetic controls oracle limitation**：synthetic controls 只有 reference/Rust 二方比对，receipt 必须标 `synthetic_oracle:"reference_only"`；不得以二方一致声称 frozen oracle 三方验收。
14. 本表未发现需要立即触发 `C1-STOP-CONTRACT-CONFLICT` 的冲突。若实现者认为上述任一 clarification 与正文语句不可调和，应停止并按 §8 升级，不得静默改语义。
