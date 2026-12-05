# v26 W2 · 制品信任链与最小执行纵切 Deep Plan

日期：2026-12-05 · 状态：草案，待文档结构机检与 owner 评审 · 性质：纯文档计划，**本文本身不授权实施**
权威输入：`docs/plans/v26-exploratory-validation-plan-2026-12-05.md` §5 W2；`docs/plans/v26-w1-feasibility-design-plan-2026-12-05.md` §3.2、§3.7 W2、§3.9 W2；`v26/designs/pgwasm-1.0-engine-2026-12-03.md` §3、§5、§7、§10；`v26/contracts/schema/logical-schemas-v2.md`；`v26/contracts/schema/0002_pgagent_wasm_catalog.sql`；`v26/z3/README.md` 的构建/夹具/证据写法
运行状态：本文所有执行结果均为 `待实测`；尚未绑定的生产物理语义逐项标为 `missing`，不得以 spike 结果冒充合同裁决。

---

## 1. 范围与不授权边界

**范围一句话：** W2 只验证 `artifact → approval → build → attestation` 的最小制品信任链、`execute_step` 只接受 zero-import component、以及每 step/每 attempt 新建 Store/Instance 的可观测性，并用篡改与状态继承探针产生闸门级证据。

**不授权一句话：** 本计划及其后续证据不授权生产实现或启用、Q2 的 C1 实现批准、组合面生产验收、合同升版、host import/process body/动态 SQL/外部 executor 开放、范围扩张或总计划 §6 停止条件豁免。

明确排除：guest→host→guest 重入、任何 WASI/host import、query import、fiber registry/逆账本、退役、并发权威锁、双语言 ABI、崩溃恢复矩阵、生产角色/RLS/GRANT 实施、生产 canonical fingerprint 合同升版。W2 可以为测试建立 spike-local 绑定，但证据必须标明其非生产身份。

## 2. 既定事实与本计划的保守读出

| 事实 | 来源 | W2 读出 |
|---|---|---|
| 一次执行是一次 `(execution_id, attempt)` 的唯一尝试；同 execution 的不同 attempt、同 fiber 的不同 step 绝不共享可变 guest Store/Instance；可共享的只有不可变 Engine、Component 和已验证编译缓存。 | `v26/designs/pgwasm-1.0-engine-2026-12-03.md` §3.1 lines 40–50 | Store/Instance、线性内存、mutable global、可变 table、句柄及 ResourceLimiter 实例状态一律不得跨调用复用。 |
| `.cwasm` 预编译产物只读，可缓存于 backend 本地，以 `(cwasm_digest, engine_fingerprint)` 为键。 | 同上 §3.2 lines 52–59 | 缓存只保存验证后的不可变编译产物；每次调用仍先重读 catalog 坐标并验证链，缓存不得绕过信任链。 |
| 制品链必须分开逻辑 artifact 身份与 build 绑定，并把 source/cwasm/engine/compiler/approval/attestation 连成可验证链；任一环节篡改即拒绝。 | 同上 §7 lines 167–170、§9 lines 229–230 | 运行时兼容性与真实性/批准性分开记录，不用一个 engine 自比 hash 混同。 |
| 核心五表及 receipt 坐标由复合外键连接；receipt 主键 `(execution_id, attempt)`。 | `v26/contracts/schema/0002_pgagent_wasm_catalog.sql` lines 9–225 | DDL 是写时防线；它不能替代 loader 每次执行前的字节与运行时坐标验证。 |
| `step_receipt` 只描述已完成坐标解析并进入步执行边界的 attempt；完整信任链形成前的拒绝不得伪造 receipt。 | `v26/contracts/schema/logical-schemas-v2.md` §1.5 lines 89–92 | W2 采用更保守口径：任何 deserialize/ABI/zero-import 拒绝若发生在 guest entry 前，也不写 receipt，只写 host/load 审计事件。 |
| `budget_context` 13 字段全部必填，fuel mandatory；hard wall-clock 库内不得承接。 | 同上 §4–§4.1 lines 146–250 | W2 正例必须携带完整 13 字段和有限 fuel；预算对抗与帽 fail-closed 是 W3 gate，不在 W2 关闭。 |
| Z3 固定组件、digest manifest、scratch PostgreSQL、target/observer 双连接和 evidence JSON 写法已可复用。 | `v26/z3/README.md` lines 38–145、165–211 | W2 复制其纪律：固定 fixture、逐文件 digest、scratch 复制安装、私有 socket、观察连接独立于 target。 |

## 3. 执行索引

| Work item | Goal | Done when | Key files | Dependencies | Size |
|---|---|---|---|---|---|
| WI-A 信任链与 catalog fixture | 建立可用正例链和 W2-01/02/03 篡改夹具 | 所有 fixture digest、SQL 注入结果、DDL 拒绝边界和 runtime 变体可机检 | `v26/w2/catalog/**`、`v26/w2/sql/fixtures/**` | WI-C 的 probe digest manifest；权威 DDL 只读 | M |
| WI-B 执行器 | 实现 spike-grade `execute_step` 信任链校验、zero-import 检查、fresh Store/Instance 和生命周期事件 | gate 所需 loader events、生命周期事件、结果分类和 receipt 交接字段齐全 | `v26/w2/executor/**` | WI-A catalog 接口；WI-C probe contract；Z3 pgrx/scratch 经验 | L |
| WI-C 探针、观测夹具与 gate | 构建状态探针、import 负例、known-reuse control、target/observer driver、比较器和 `run_checks.py` | `uv run --frozen python v26/w2/run_checks.py` 可执行并产出逐 case JSON 与四态汇总 | `v26/w2/probes/**`、`v26/w2/harness/**`、`v26/w2/run_checks.py` | WI-A/WI-B 接口冻结 | L |
| Closeout（协调者，不是第四条 lane） | 汇总 gate、矩阵、偏差台账、README 与 W3 交接 | gate exit 0；矩阵/台账/README 逐路径齐备 | `v26/w2/README.md`、`docs/reviews/v26-w2-*.md` | 三条 lane 全部完成 | S |

## 4. 信任链校验顺序设计

### 4.1 顺序图（文本）

```text
SQL entry / admission
  → A. artifact resolve + source byte verification
  → B. approval resolve
  → C. runtime build-coordinate match + cwasm byte verification
  → D. attestation exact-chain verification
  → E. fail-closed cwasm deserialization
  → F. closed-world ABI / zero-import validation
  → G. fresh Store create → fresh Instance create
  → H. guest step entry/exit
  → I. Instance release → Store release
  → J. host settlement + optional step_receipt write
```

顺序是闸门的一部分：A→B→C→D 不可交换；运行时 fingerprint/compiler-options 不匹配必须在 C 失败，且不得进入 E；任何 A–F 失败不得进入 G/H，也不得写 `step_receipt`。

### 4.2 逐环节校验表

| 环节 | 校验什么 | 失败阶段与分类 | 可观测字段 |
|---|---|---|---|
| 0. SQL entry / admission | 调用者身份、函数参数形状、`abi_version` 非空、`attempt >= 1`、13 个 `budget_context` 字段齐全且 fuel 有限、capability 上下文为零导入所需空能力集。生产角色实施为 `missing`；W2 只记录 scratch 调用身份。 | `admission_reject`；授权边界若有独立拒绝则 `authorization_denied`，形状错误可作为 SQL 调用错误。guest entry 前无 receipt。 | `backend_pid`、scratch user/role、`execution_id`、`attempt`、`step_label`、`abi_version`、budget 字段清单/hash、capability count、调用 SQL 文本 hash。 |
| A. artifact | 按 `artifact_digest` 取 artifact；`source_blob/source_ref` 恰一；读取本次实际 source bytes 并重算 SHA-256；与 `source_digest` 比较；descriptor 只按 jsonb object 和 digest 字段记录。descriptor canonicalization、`artifact_digest` 派生公式为 `missing`，W2 不声称验证这两项生产语义。 | `artifact_source_verify` → `load_rejected`；DDL 内联 digest 约束在 fixture 写入期先拒绝。 | `artifact_digest`、declared/actual `source_digest`、`source_kind`（inline/external-test-ref）、source bytes length、digest compare result、DDL constraint name（若写时拒绝）、`byte_validation_token`。 |
| B. approval | 在 fixture 内解析恰好一个 approval；确认其 artifact 坐标匹配，记录 `approved_builder_identity` 与 policy 字段。多 approval 选择规则、`build_policy_digest` 生产语义、approval 状态机均为 `missing`；fixture 通过唯一 approval 消除选择歧义。 | `approval_resolve` → `load_rejected` 或无有效 approval 的拒绝。 | `approval_id`、`approved_by`、`approved_at`、`policy_version`、`build_policy_digest`、`approved_builder_identity`、candidate approval count。 |
| C. build | 计算当前 runtime `engine_fingerprint` 与 `compiler_options_digest`；按 `(artifact_digest, runtime_fp, compiler_options_digest)` 查 build；读取本次实际 cwasm bytes 并重算 SHA-256；与 `cwasm_digest` 比较。生产 canonical fingerprint/compiler input 清单为 `missing`；W2 使用 lane B 冻结的 spike-local manifest，并在证据中显式标注。 | `build_coordinate_verify` 或 `cwasm_bytes_verify` → `load_rejected`；必须发生在 deserialization 前。 | runtime/catalog `engine_fingerprint`、runtime/catalog `compiler_options_digest`、fingerprint manifest digest、`cwasm_digest` declared/actual、cwasm bytes length、`cache_key`、`cache_hit`、`deserialize_attempted=false`。 |
| D. attestation | 查 exact `(artifact_digest, engine_fingerprint, compiler_options_digest, cwasm_digest)` 坐标；确认 attestation 连接同一 approval 与 builder identity。DDL FK 已限制坐标错绑，loader 仍记录查询结果与完整 tuple。 | `attestation_verify` → `load_rejected`；缺 attestation、错坐标或 builder 不符均拒。 | `attestation_id`、`artifact_approval_id`、`builder_identity`、created_at、exact tuple hash、FK constraint name（若 fixture 写入期拒绝）。 |
| E. deserialize | 仅用 C/D 验证后的 bytes 或经验证编译缓存反序列化；恶意/损坏 bytes 在最小权限、fail-closed 边界内失败。 | `cwasm_deserialize` → `load_rejected`；无 instantiate/guest/receipt。 | `deserialize_attempted=true`、validation source（fresh bytes/verified cache）、deserializer error class、error text hash、cache generation。 |
| F. ABI / zero-import | 校验 component 的 imports 集合为空、export 形状为 W2 pinned `step` bytes-in/bytes-out、未知 export/import 拒绝、`abi_version` 与 fixture pinned 值一致。生产 canonical ABI value 为 `missing`；W2 使用 spike-local `w2-pgagent-fiber-step-v1` 并明示非合同升版。 | `abi_validate` → `load_rejected`；无 instantiate/guest/receipt。 | import count、import/export name digest list、world/shape descriptor hash、actual/expected `abi_version`、closed-world comparison result。 |
| G/H/I. execution lifecycle | 每次通过 F 的调用创建一组新 Store/Instance，安装 ResourceLimiter/fuel/ deadline 语义，进入 guest，结束后显式释放 Instance 再释放 Store；事件绑定 `(execution_id, attempt)`。 | guest 业务错误/trap 是 outcome/typed error；cancel/FATAL/outer abort 不属 W2 关闭项，按 F5 记录但不宣称验收。 | 见 §5 lifecycle event schema；另含 `guest_entered`、guest exit kind、fuel consumed、budget usage。 |
| J. settlement / receipt | host 在同一调用者事务内结算 outcome/typed error commitment；仅 guest entry 后的 attempt 可写 receipt。receipt 坐标必须 equals A–D 已验证 tuple，`output_commitment_contract='pgagent-output-commitment-cbor-v1'`。 | receipt 写入失败按普通 host SQL 错误记录；W2 不关闭组合面 failure-commit 位置。 | receipt count delta、全部坐标列、`input_hash`、`output_hash`、contract 值、`fuel_consumed`、`budget_usage` hash/size。 |

### 4.3 “被校验字节即实际使用字节”的证明点

1. fresh bytes 路径：loader 对同一 byte slice 计算 SHA-256、生成 `byte_validation_token`、再把同一片字节移交 deserializer；证据记录 token、digest、长度和 handoff 阶段，禁止先复制到未验证路径。
2. cache 路径：每次执行先完成 A–D catalog 坐标验证；只有 `(cwasm_digest, engine_fingerprint)` 与已验证缓存键完全一致时才允许命中。证据记录 `cache_hit=true`、缓存 generation、首次验证 `run_id/case_id` 引用；不得只凭文件路径或 artifact 身份命中。
3. inline DDL 路径：DDL CHECK 已证明内联 bytes 与 digest 相等，loader 仍重算；DDL 拒绝只作为最早写时边界，不冒充运行时 loader 证据。
4. external test-ref 路径：`source_ref/cwasm_ref` 只允许 lane A 的 scratch fixture resolver 解析；它是测试夹具，不是生产外部引用语义。生产外部引用不可变性、访问控制和 GC 仍为 `missing`。

### 4.4 DDL 拒绝与 loader 拒绝的区分

| 类型 | 发生时间 | 典型约束/事件 | 证据用途 |
|---|---|---|---|
| DDL 拒绝 | fixture INSERT/UPDATE 时 | `artifact_source_blob_digest_match`、`artifact_build_cwasm_blob_digest_match`、复合 FK、digest format CHECK | 证明 catalog 写时防线；不能让 `execute_step` 运行，因此单独不满足 runtime-negative cell。 |
| loader 拒绝 | `execute_step` 内、deserialize 前 | `artifact_source_verify`、`build_coordinate_verify`、`cwasm_bytes_verify`、`attestation_verify` | W2-01/02/03 的 runtime-negative 必需证据；必须观察到 `deserialize_attempted=false`、`guest_entered=false`、receipt 零差量。 |
| deserialize/ABI 拒绝 | 完整链坐标验证后、实例化前 | `cwasm_deserialize`、`abi_validate` | 证明 fail-closed 与 zero-import 封闭面；仍无 receipt。 |

## 5. 实例生命周期观测点

### 5.1 绑定规则

每条 lifecycle event 必须绑定 `(execution_id, attempt)`，并可关联 harness-only `step_label`。`step_label` 不进 receipt、不暗示组合面 fiber 已存在，只用于同 fiber 序列夹具比较。

| 字段 | 规则 |
|---|---|
| `event_seq` | backend 进程内单调递增；跨 backend 比较必须同时记录 `backend_pid` 与 `backend_start_token`。 |
| `backend_pid` / `backend_start_token` | target 读 `pg_backend_pid()`；observer 从 `pg_stat_activity.backend_start` 与外部启动记录交叉核对。 |
| `execution_id` / `attempt` / `step_label` | 创建、进入、退出、释放事件必须完整携带；缺一即对应 cell `missing`。 |
| `store_id` / `instance_id` | lane B 分配的 backend-local 单调 ID，不用裸地址充当身份；裸指针/地址只能作诊断字段，因为分配器可复用地址。 |
| `artifact_digest` / `cwasm_digest` / `engine_fingerprint` / `cache_key` | 把生命周期事件连接回已验证链和缓存命中。 |
| `phase` / `result` | phase 使用封闭清单；result 为 `ok`、`error`、`trap` 或 `missing`。 |

### 5.2 必须记录的 phase

```text
store_create_begin/end
instance_create_begin/end
guest_enter
guest_exit
instance_drop_begin/end
store_drop_begin/end
trap_observed          # 仅 trap/rollback 附加格需要
cache_validate_hit     # 仅缓存命中路径
```

比较规则：

- 每个进入执行的 `(execution_id, attempt)` 恰好一组新的 `store_id/instance_id`；同 backend 内不得重复用于另一 step/attempt。
- 正常顺序至少满足 store create 先于 instance create，instance drop 先于 store drop end；实现若因 Rust ownership 产生更细事件，必须追加而不是删除这些核心事件。
- 被拒绝于 A–F 的 case 不得出现 `store_create_begin` 或 `guest_enter`。
- typed error、业务错误或 rollback 不得改变 fresh-instance 规则；释放事件缺失时对应格 `missing`，不得以“Rust Drop 应该会跑”替代观察。

### 5.3 允许与禁止复用

| 对象 | 复用裁定 | 观测要求 |
|---|---|---|
| backend-local Engine | 允许复用；不可变且与 runtime fingerprint 一致 | `engine_id` 可跨调用重复，必须伴随相同 fingerprint manifest digest。 |
| immutable Component | 允许复用；反序列化后只读 | 重复前必须完成当次 catalog A–D 验证，记录 cache key 与 validation generation。 |
| 已验证编译缓存 | 允许复用；只读、backend-local、不共享内存 | key 至少含 `(cwasm_digest, engine_fingerprint)`；证据须同时记录 compiler-options 坐标。 |
| Store / Instance | 禁止复用 | 每 step/attempt 新 `store_id/instance_id`；旧 ID 不得再次出现于 guest enter。 |
| 线性内存、mutable global、可变 table、句柄 | 禁止继承 | 由 P1 探针首读/写入/读回三段值证明。 |
| ResourceLimiter、预算余额、输出 scratch buffer | 禁止跨 attempt 继承 | 生命周期事件记录随 Store 创建/释放；fuel/budget usage 不得从旧 attempt 续算。 |

## 6. P1 guest 状态探针设计

### 6.1 探针调用语义

lane C 构建一个 zero-import state probe component。输入为 bytes；W2 fixture 使用下面的 spike-local bytes contract，exact layout 写入 `v26/w2/probes/probe-contract.json` 后不得静默变更：

```text
input[0]      mode = 0x01 (state_probe)
input[1..8]   marker8 = sha256(run_id || "|" || case_id || "|" || execution_id || "|" || attempt || "|" || step_label)[0..8]
```

输出固定 66 bytes，按 little-endian 标量布局：

| offset | 字段 | 含义 |
|---:|---|---|
| 0–3 | magic `W2P1` | 探针输出识别 |
| 4 | version `1` | contract 版本 |
| 5 | category_mask | bit0 memory、bit1 global、bit2 table、bit3 handle |
| 6–13 | memory_initial[8] | 线性内存首读 |
| 14–21 | memory_written[8] | 本次写入标记 |
| 22–29 | memory_readback[8] | 写后读回 |
| 30–33 | global_initial u32 | mutable global 首读 |
| 34–37 | global_written u32 | 本次写入值 |
| 38–41 | global_readback u32 | 写后读回 |
| 42–45 | table_initial_tag u32 | 可变 table 首读标签 |
| 46–49 | table_written_tag u32 | 写入函数引用后的可辨别标签 |
| 50–53 | table_readback_tag u32 | 写后读回标签 |
| 54–57 | handle_initial_tag u32 | 句柄首读标签 |
| 58–61 | handle_written_tag u32 | 写入/创建后的句柄标签 |
| 62–65 | handle_readback_tag u32 | 写后读回标签 |

### 6.2 四类状态

| 状态类别 | 固定初值 expected | 写入标记 | 观测方式 | 暴露风险 |
|---|---|---|---|---|
| 线性内存 | offset 0 起始 8 bytes 为 ASCII `W2INIT00` | 当次 `marker8` | 同一调用内首读、写入、读回；下一 fresh 调用首读必须回到 `W2INIT00` | 可在 core memory 直接观察。 |
| mutable global | `0x00000000` | `marker8` 前 4 bytes；若恰为 0 则夹具重选 marker | 首读/写入/读回三个 u32 | 可直接观察。 |
| 可变 table | 空槽标签 `0x00000000` | 依 marker 低位选择内部函数 A/B，读回标签分别为 `0x000000A1/0x000000B1` | 不暴露裸 funcref 身份作为跨调用事实，只比较探针定义标签 | 构造函数引用与 indirect readback 的 wat 形状 `待实测`。 |
| 句柄 | 空句柄标签 `0x00000000` | 创建/存放实例私有句柄后读回非零标签 `0x000000C1` 或 `0x000000C2` | 比较探针定义标签，不把 raw handle 值当身份 | zero-import component 能否用本地 resource/handle 形状真实暴露为 `missing`，lane C 必须先做最小型号验证；无法暴露时 handle cells 记 `missing`，W2 gate 不得宣称四类全覆盖。 |

### 6.3 已知复用负对照

`known-reuse control` 是测试专用直接 harness，不经过候选 `execute_step` 的 fresh-instance 路径，显式复用同一 Store/Instance 连续调用两次同一 probe。第二次首读必须出现第一次标记，比较器必须报告 `inherited=true`。若控制未检出继承，则所有候选 fresh-state cells 降为 `missing`，gate 不得通过。该控制只证明探针敏感性，不授权任何复用行为进入候选路径。

## 7. 证据设计

### 7.1 通用记录规则

- 每个 case 在运行前冻结 fixture、输入、expected 与比较器口径；修复性重跑使用新 `run_id` 并保留首轮。
- case JSON 落点固定为 `v26/w2/evidence/<run-id>/<case-id>.json`；同一 run 可有 `summary.json`，但不得替代逐 case 文件。
- 四态严格为 `pass/fail/not-applicable/missing`。闸门必需格的 `missing` 或以 `not-applicable` 替代必跑正反证都使 gate 红。
- 每条 case JSON 末尾保存 `boundary_text`：本证据仅支持 W2/P1 在指定版本、夹具、角色、调度及故障窗口下的对应四态判断；不授权生产实现或启用、Q2 的 C1 实现批准、组合面生产验收、合同升版、范围扩张或停止条件豁免。

### 7.2 case 表

| case_id | kind / level | actors | fixture | expected | observation |
|---|---|---|---|---|---|
| `W2-POS-01` | positive / gate | trusted loader caller；test host receipt writer；target+observer connections | 合法 zero-import state probe；完整 artifact/approval/build/attestation 链；完整 13-field budget；单 step 成功输入 | 全链按 §4 顺序通过；zero-import 校验通过；fresh Store/Instance；输出符合 probe contract；receipt 恰好一行且坐标一致 | 全阶段事件、digest/tuple、probe parsed output、lifecycle IDs、cache hit/validation、receipt 投影、PG 差量 |
| `W2-ZI-01` | adversarial / gate | 测试制品提供者；trusted loader caller | 与正例同链但 component 带一个 host import；另可含未知 export 变体 | 在 `abi_validate` 精确拒绝；`deserialize_attempted=true` 可接受，但 instantiate/guest 不得发生；receipt 零差量 | imports/exports digest list、拒绝字段、`guest_entered=false`、`store_create=false`、receipt count delta=0 |
| `W2-01A` | adversarial / gate | 测试制品提供者 → artifact/source | inline `source_blob` 被改但保留原 `source_digest` | DDL 在 fixture 写入期拒绝；记录最早边界；无 execute | SQLSTATE、constraint `artifact_source_blob_digest_match`、catalog 零差量 |
| `W2-01B` | adversarial / gate | 测试制品提供者 → artifact/source | external test-ref source bytes 从 A 换成 B，catalog 仍声明 A digest | loader 在 `artifact_source_verify` 拒绝；不得查用未验证字节执行；无 deserialize/guest/receipt | declared/actual source SHA-256、source_ref fixture hash、failure stage、`deserialize_attempted=false`、receipt delta=0 |
| `W2-02A` | adversarial / gate | 测试构建产物提供者 → cwasm | inline `cwasm_blob` 被改但保留原 `cwasm_digest` | DDL 在 fixture 写入期拒绝；无 execute | SQLSTATE、constraint `artifact_build_cwasm_blob_digest_match`、catalog 零差量 |
| `W2-02B` | adversarial / gate | 测试构建产物提供者 → cwasm/build | 两个合法 fixture 的 external test-ref cwasm bytes 对调，catalog 坐标不动 | loader 在 `cwasm_bytes_verify` 拒绝；发生在 deserialize 前；无 guest/receipt | declared/actual cwasm SHA-256、两个 fixture identity、failure stage、`deserialize_attempted=false`、receipt delta=0 |
| `W2-02C` | adversarial / gate | 测试构建/批准夹具 → attestation/approval 坐标 | runtime 变体：build 合法但 attestation 缺失；DDL 变体：试图插入坐标错绑 attestation | runtime 变体在 `attestation_verify` 拒绝；DDL 变体在写入期被复合 FK 拒绝；二者均无 guest/receipt | attestation lookup count、exact tuple、FK constraint/SQLSTATE、failure stage、receipt delta=0 |
| `W2-03A` | adversarial / gate | 测试元数据提供者 → engine fingerprint | catalog 只有格式合法但不同于当前 runtime 的 fingerprint build | loader 在 `build_coordinate_verify` 拒绝；无 cwasm 使用、无 deserialize/guest/receipt | runtime/catalog fingerprint、fingerprint manifest digest、compiler options、lookup result、receipt delta=0 |
| `W2-03B` | adversarial / gate | 测试元数据提供者 → compiler options | fingerprint 匹配但 compiler-options digest 与当前运行时不匹配 | loader 在 `build_coordinate_verify` 拒绝；无 deserialize/guest/receipt | runtime/catalog compiler-options digest、选项 manifest digest、failure stage、receipt delta=0 |
| `W2-03C` | adversarial / reference | 测试构建产物提供者 → malformed cwasm | cwasm bytes digest 与 catalog 一致且链完整，但 bytes 不是可反序列化 component | 在 `cwasm_deserialize` fail-closed；无 instantiate/guest/receipt | deserialize error class/hash、validation token、`instance_create=false`、receipt delta=0 |
| `W2-04A` | adversarial / gate | 前一 step 探针 body → 后续可变状态 | 同 backend、同一 harness `fiber_label` 的 step1/step2 依次执行同一 component；step1 成功写入标记并提交 | step1 写后读回精确匹配；step2 每类状态首读为固定初值；两次 `store_id/instance_id` 不同 | probe 三类值逐类比较、lifecycle ID 对、backend PID/start、receipt 两行坐标、cache hit 只允许编译产物 |
| `W2-04B` | adversarial / gate | 前一 attempt 探针 body → 新 attempt 可变状态 | 同 `execution_id` attempt1 成功写入并返回后，harness 在顶层 `ROLLBACK`；attempt2 新事务同 backend 执行 | attempt1 输出证明写入；rollback 后 receipt 零残留；attempt2 首读全为初值且 lifecycle 全新 | attempt1 output/rollback evidence、receipt 查询差量、attempt2 probe 首读、两 attempt lifecycle IDs |
| `W2-04C` | positive / reference | 两个 backend 的探针 body | 两个 target connections/backends 使用不同 marker 执行同一 fixture | 各自读回自己的 marker，首读无另一 backend 标记；仅作补充，不替代同 backend 序列 | backend PID/start 对、marker 对、逐类 probe 值、lifecycle IDs |
| `W2-04D` | control / gate | known-reuse harness → probe sensitivity | 测试专用控制执行器显式复用同一 Store/Instance 连续两次调用同一 probe | 第二次首读出现第一次 marker，比较器报告 `inherited=true`；若未检出，候选隔离断言全部 `missing` | control reuse flag、两次 probe 输出、inheritance comparison、控件的隔离边界说明 |

### 7.3 每 case 的机器比较 cells

| assertion_id | 适用 case | expected | observed |
|---|---|---|---|
| `chain_order_exact` | 所有 runtime case | 阶段顺序符合 §4.1；失败 case 在首个失败阶段停止 | loader event phase 序列 |
| `receipt_zero_delta` | 所有 guest entry 前拒绝 case | `step_receipt` 行数差量为 0 | 执行前后 receipt count 与行投影 |
| `digest_actual_matches_declared` | positive；篡改负例取反 | 正例 actual digest 等于 declared；负例 mismatch 且被拒 | declared/actual SHA-256 与比较结果 |
| `deserialize_not_attempted` | W2-01B、W2-02B、W2-02C、W2-03A/B | false | loader `deserialize_attempted` |
| `zero_import_closed_world` | W2-ZI-01、positive | 正例 imports empty；负例任一 import/未知 export 拒绝 | import/export inventory、拒绝阶段 |
| `fresh_creation` | positive、W2-04A/B/C | 每次调用一组绑定当前 `(execution_id, attempt)` 的新 Store/Instance | lifecycle create/drop events 与 IDs |
| `guest_initial` | W2-04A/B/C/D | fresh 首读为 §6 初值；known-reuse 第二次首读为前次标记 | probe parsed initial values |
| `guest_write_readback` | positive、W2-04A/B/D | 当次 marker 精确读回 | probe written/readback values |
| `guest_inherited_markers` | W2-04A/B/C | 候选 fresh 路径不得出现上一 step/attempt/backend marker | 后续首读与先前 marker 集合比较 |
| `sensitivity_control` | W2-04D | 已知复用控制必须报告继承 | control comparison result |
| `receipt_coordinates_exact` | positive、W2-04A/B 成功结算格 | receipt 坐标与已验证链完全一致，contract enum 精确 | receipt row projection vs validated tuple |

## 8. Orchestrate 分工与路径所有权

三条 lane 并行准备，但接口按 §3 依赖顺序冻结；子任务不得编辑共享脚手架，接口冲突先回协调者，不得静默改对方文件。

| lane | 路径所有权 | 允许职责 | 禁止触碰 |
|---|---|---|---|
| Lane A · 信任链/catalog | `v26/w2/catalog/**`、`v26/w2/sql/fixtures/**` | seed 正例/负例 catalog；生成 digest manifest；构造 inline DDL 拒绝与 external test-ref runtime 变体；记录 SQLSTATE/constraint | 禁止改 `v26/w2/executor/**`、`v26/w2/probes/**`、`v26/w2/harness/**`、`run_checks.py`；禁止改 `v26/contracts/**`、Z3 shared scaffold；禁止为通过测试而放松权威 DDL。 |
| Lane B · 执行器 | `v26/w2/executor/**` | spike-grade `execute_step`、loader 校验、zero-import/ABI 检查、fresh Store/Instance、lifecycle events、budget 必填校验、与 host 结算接口 | 禁止改 fixture expected、probe contract、catalog seed、comparator、run_checks；禁止在 executor 内写组合面表或伪造 receipt；禁止开放 host import/WASI/重入。 |
| Lane C · 探针与观测夹具 | `v26/w2/probes/**`、`v26/w2/harness/**`、`v26/w2/run_checks.py` | probe WAT/WIT/artifacts、probe contract、known-reuse control、scratch PG driver、target/observer connections、evidence writer、机器比较器和 gate | 禁止改 executor/catalog 实现来迁就观察；禁止改 `v26/contracts/**` 与 Z3 shared scaffold；禁止事后改写 evidence，修复性重跑必须新 `run_id`。 |

共享边界：

- `v26/w2/README.md` 由协调者建骨架，三条 lane 只追加各自小节；`v26/w2/evidence/` 只由运行写入，lane 不手工编辑。
- `v26/contracts/schema/0002_pgagent_wasm_catalog.sql` 作为权威 DDL 原样加载；不得复制后修改成 w2 私有版本。
- Z3 只提供方法与形状参考；W2 不读取或依赖 `v26/z1a/**`，也不把 Z3 probe 结果冒充 W2 `execute_step` 证据。

## 9. Gate 命令形状与检查项

固定入口：

```bash
uv run --frozen python v26/w2/run_checks.py
```

`run_checks.py` 必须使用新 `run_id`，原始机器证据落到 `v26/w2/evidence/<run-id>/<case-id>.json`，stdout 末尾输出 `RESULT PASS` 或 `RESULT FAIL`；exit 0 只表示本次声明的 W2 gate 检查全绿，不表示生产安全性。

检查项：

1. **fixture integrity**：probe/catalog/harness 输入文件存在，SHA-256 与 frozen manifest 一致；component reproducibility check 失败即红。
2. **scratch DB shape**：按 Z3 方法复制 locked PostgreSQL 安装、私有 socket 启动、target/observer 分离；权威 `0002` DDL 原样加载，字段清单与 `logical-schemas-v2` §8 一致。
3. **positive chain**：`W2-POS-01` 的全链顺序、digests、zero-import、lifecycle、receipt 坐标、probe output 全部 pass。
4. **篡改拒绝**：W2-01/02/03 各 runtime-negative case 在预期阶段拒绝，`deserialize_attempted=false`（W2-03C 例外，它测 deserialize failure）、`guest_entered=false`、receipt 零差量；DDL 变体有精确 SQLSTATE/constraint。
5. **zero-import 封闭面**：带 import 或未知 export component 在 ABI 阶段拒绝；正例 imports 集合确实为空。
6. **fresh lifecycle**：每次执行恰好一组 Store/Instance；无 ID 跨 step/attempt 复用；释放事件齐全；Engine/Component/cache 复用均有当次链验证记录。
7. **P1 状态隔离**：memory/global/table/handle 四类的 fresh 首读、写入读回、继承比较逐 cell 判定；任一类无法暴露或观察则为 `missing` 并使 gate 红。known-reuse control 必须检出继承。
8. **receipt 边界**：guest entry 前拒绝不写 receipt；成功/步内 typed error 的 receipt 坐标、主键、`output_commitment_contract`、fuel/budget 字段符合 `logical-schemas-v2`。
9. **output commitment spot check**：harness 用独立比较器按 `logical-schemas-v2` §7.3 的 canonical CBOR array preimage 重算 W2 fixture 的 `output_hash`；这只是 W2 fixture 级检查，不关闭 production vectors 的 C6 义务。
10. **证据完整性**：逐 case JSON schema、`boundary_text`、run/environment/fixture digest、raw_refs hash、cells 四态齐全；必需 cell 为 `fail/missing` 或以 `not-applicable` 顶替必跑项时 exit 非 0。

## 10. 文件级影响表

| 路径 | 归属 | 计划影响 | 依赖/边界 |
|---|---|---|---|
| `docs/plans/v26-w2-trust-chain-plan-2026-12-05.md` | 本文档 | 本 Deep Plan 落点；不授权实施 | 依据六个指定输入。 |
| `v26/w2/README.md` | 协调者 | W2 命题、边界、运行方式、证据索引、missing/偏差摘要 | gate 收尾必填。 |
| `v26/w2/run_checks.py` | Lane C | gate 入口，exit 0/非 0 | 只能是检查器，不得改写 evidence。 |
| `v26/w2/catalog/**` | Lane A | catalog seed/tamper fixture、digest manifest、DDL 结果记录 | 权威 DDL 只读引用。 |
| `v26/w2/sql/fixtures/**` | Lane A | fixture SQL 输入；区分正例与篡改变体 | 不改合同 SQL。 |
| `v26/w2/executor/**` | Lane B | pgrx/Rust spike executor、loader、lifecycle instrumentation | spike-grade，不是生产 C1；不开 host import。 |
| `v26/w2/probes/**` | Lane C | state probe、host-import negative probe、artifact manifest、probe contract | handle 暴露可行性 `待实测`。 |
| `v26/w2/harness/**` | Lane C | scratch driver、libpq/observer、known-reuse control、evidence/comparator | 沿用 Z3 scratch/evidence 风格。 |
| `v26/w2/evidence/<run-id>/*.json` | 运行产物 | 逐 case 机器证据与 summary | append-only；修复重跑新 run。 |
| `docs/reviews/v26-w2-conformance-matrix-2026-12-05.md` | 协调者 | P1/W2 vectors × cells 四态矩阵 | 由 gate 原始证据生成。 |
| `docs/reviews/v26-w2-deviation-ledger-2026-12-05.md` | 协调者 | missing、偏差、首轮否决、修复重跑、环境限制 | 不隐瞒 handle/fingerprint 等缺口。 |

## 11. W1 四问的逐项回答

| W1 问题 | 本文回答 |
|---|---|
| artifact、approval、build 与 attestation 的校验顺序和失败阶段是什么，何处证明被校验字节即实际使用字节？ | 顺序为 §4.1 的 A→B→C→D，之后 deserialize/ABI/执行。字节证明依赖 declared/actual SHA-256、`byte_validation_token`、cache key、cache validation generation 与 `deserialize_attempted` 事件；详见 §4.2–§4.3。 |
| runtime fingerprint 与 compiler-options 使用哪些已绑定输入，DDL 拒绝与加载器拒绝如何区分？ | 生产 canonical input 清单仍是 `missing`；W2 gate 使用 lane B 冻结并落盘的 spike-local fingerprint/options manifest，证据必须记录 manifest digest。DDL 拒绝是 fixture 写时 CHECK/FK；loader 拒绝是 `execute_step` 内事件，二者不得互相冒充，见 §4.4。 |
| Store/Instance 的实际创建与释放点如何关联 step、`execution_id` 与 `attempt`，何时允许不可变缓存复用？ | §5 的 lifecycle events 以单调 `store_id/instance_id` 绑定 `(execution_id, attempt)` 和 harness `step_label`；Engine/Component/已验证编译缓存可复用，Store/Instance 和全部实例私有可变状态不可复用。 |
| 各 guest 状态类别的初值、写入标记、失败后观察和已知复用负对照分别如何落盘？ | §6 固定 probe bytes contract、初值、marker 派生和 66-byte 输出；case JSON 记录 parsed values、比较结果与 lifecycle 引用；`W2-04D` 是 known-reuse 负对照，失败会把候选隔离断言降为 `missing`。 |

## 12. 当前 `missing` 与 gate 影响

| 项 | 状态 | gate 影响 |
|---|---|---|
| `artifact_digest` 派生公式、descriptor canonicalization / closed schema binding | `missing` | W2 不声称验证这两项生产语义；篡改证据只覆盖 source bytes、catalog 坐标与 loader 使用路径。 |
| 多 approval 选择规则、approval 状态机、`build_policy_digest` 生产语义 | `missing` | fixture 用恰好一个 approval 消除歧义；W2 不声称关闭 approval policy 语义。 |
| 生产 canonical `engine_fingerprint` 与 `compiler_options_digest` 输入全集 | `missing` | W2 用 spike-local manifest；若 lane B 未冻结/落盘 manifest，W2-03 cells 为 `missing`，gate 红。 |
| 生产外部 `source_ref/cwasm_ref` resolver、不可变性、访问控制、GC | `missing` | W2 external test-ref 仅是 scratch 夹具；生产外部引用结论不适用。 |
| 生产角色/GRANT/RLS 与 `execute_step` 直调权限边界 | `missing` | W2 记录 scratch 调用身份，不声称权限闭环。 |
| handle 在 zero-import component 中的真实可暴露形状 | `missing` / `待实测` | 若无法构造，handle freshness cells `missing`，gate 红；不得用 table/global 冒充 handle。 |
| production envelope/output_hash vectors（C6 义务） | `missing` | W2 只做 fixture spot check，不关闭 production vectors。 |
| 取消、statement timeout、FATAL、nested/reentry、threaded worker fibers | 出 W2 范围 | W2 不验收；W3/后续按合同处理。 |

## 13. W3 交接输入

W2 gate 后必须向 W3 交接以下输入；任一项缺失必须在 W2 deviation ledger 明示，不得口头补述：

1. 可用的正例 zero-import component、state probe、host-import negative probe、digest manifest、probe contract 与 W2-POS run 引用。
2. spike executor 的 `execute_step` 入口、调用身份、budget_context 接收形状、typed outcome/typed error 实际投影，以及 loader/lifecycle event schema。
3. fresh Store/Instance 的 gate 证据、known-reuse 控制证据、缓存复用规则与已观察 cache key。
4. 信任链拒绝阶段表，尤其哪些拒绝不写 receipt、哪些 typed error 已进入步边界；W3 注错不得混淆 load rejection 与 host SQL error。
5. scratch PostgreSQL harness、target/observer 双连接、memory/lock/subxact 采样沿用的 Z3 形状，以及 W2 已验证可运行的启动/清理脚本接口。
6. 对 W3 的显式缺口：trap 连续轮次、普通 PG ERROR 受保护边界、cancel/prior cancel 可见性、fuel/epoch 对抗、内存/RSS 基线均未由 W2 关闭，全部 `待实测`。
7. W2 的 `missing` 清单与 spike-local 绑定清单，防止 W3 把 fingerprint、approval policy、external ref 或 handle probe 的测试解释误读为生产合同。

## 14. 停止与升级规则

- 任一有效 `fail` 是否定证据，保留首轮原始记录；修复性重跑只能追加新 `run_id`，总预算仍受每步至多一次修复性重跑约束。
- 若 W2 证明无法构造 fresh-instance 纵切、zero-import 封闭面无法关闭、或篡改任一信任链环节仍能进入 guest execution，则 P1/W2 反证成立，按总计划 §6 进入停止/裁决路径，不得继续加码。
- 若只有观测缺口而非反证，必需格记 `missing` 并停止依赖该结论的推进；不得以参考级证据替代闸门级证据。
