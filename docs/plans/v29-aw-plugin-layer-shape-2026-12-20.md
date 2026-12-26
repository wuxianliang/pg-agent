---
id: v29-aw-plugin-layer-shape
type: implementation-plan
status: active
date: 2026-12-20
trigger: G3（v29/exec，`.loopx/goals/v29-g3-exec`）验收关闭后执行；不阻塞 G3
predecessor: docs/plans/v29-development-strategy-2026-12-18.md
authority: docs/designs/v29-multilang-cordis-agent-2026-12-09.md（架构说明；冲突以 G0 冻结合同为准）
reference: https://github.com/prettysmartdev/aw @ v0.2.0（7229574）（外部参考；Rust/WIT 只读取证，未构建验证。相对草案基线 v0.1.0（55fcab1）只差一个 release 提交，被引的 8 个文件中仅 defaults.rs 有一行可见性改动）
---

# V29 插件层形状：吸纳 aw 的 slot / phase 装配语义

> **性质**：这是一份待执行计划，不是 gate 结果。本文不声明任何向量通过、不改变 G0/G1/G2/G3 表述。
> **治理**：按 `docs/plans/v29-personal-governance-reset-2026-12-16.md`，本文不引入任何开发流程审批层；用户指令即执行许可。产品内的 artifact approval、operator approval 与 host-mediated interaction 是安全机制，不受该 reset 影响。
> **本版修订**：2026-12-20 证据驱动修订。原草案的待复核问题已闭合，并经一轮对抗复核修正：最关键修正是放弃 `(realm='slot:<phase>', key='<stack>')` 两段式地址，因为冻结 `resolve()` 以 requires key 全串匹配 `contributions.key`。

## 0. 一句话

aw 给 V29 的不是运行时，而是**插件层的类型系统**：phase 是 service contribution 的类型标签，slot key 是组合点，命名栈是解析轴，pin 是冻结引用，默认件是普通 contribution。V29 已有对象图与 pin/inverse 内核，缺的是多语言组件可共享的装配词表。本计划只补类型系统、构造期校验与只读投影，不复制 aw 的 manifest/reload/runtime。

## 1. 为什么值得做（判断，非论证）

- V29 §9.2 的 runtime 模块表（Provider Gateway / Workspace Manager / Compaction Scheduler / EventPublisher / InputRouter）说明 host 需要多种职责，但**这些职责不自动都是用户可替换相位**。phase 只应覆盖可安装、可 pin、可 audit 的 service contribution 类型；host 单写权威与 projection 发布不能组件化。
- 相位成为闭集后，多语言矩阵的成本从“语言 × 全部契约”降为“语言 × 它实际导出的相位”。
- 相位词表是轨道 A（G2 `v29/cordis`）与轨道 D（G4 `v29/runtime`）的共同类型。G3 关闭后两条轨道并行；词表必须先定，否则 G4/G5 会各自发明一套。

## 2. 已核实的 pg-agent 现状锚点（2026-12-20）

| 事实 | 证据 |
|---|---|
| `contributions.kind` 是五值机制闭集 `service/listener/cell/reservation/child`；这是机制轴，不是 phase 轴 | `v29/cordis/schema_v1.sql:437` |
| contribution state 是 `active/withdrawn/released` 三态，且时间列与状态互相对应 | `v29/cordis/schema_v1.sql:444-449` |
| service 地址唯一索引是 `UNIQUE (realm,key) WHERE kind='service' AND released_at IS NULL`；因此 **withdrawn 但未 released 的行仍占用地址** | `v29/cordis/schema_v1.sql:454-456` |
| `pins.key` 的约束是“含至少一个非空白字符”，不是严格非空；fiber/run 二选一 | `v29/cordis/schema_v1.sql:488-493` |
| pin 有两条部分唯一索引：`(consumer_fiber_id,consumer_episode_id,key)` 与 `(consumer_run_id,key)`，都只约束未释放 pin | `v29/cordis/schema_v1.sql:498-503` |
| pin 的表注释明确冻结 provider contribution/episode/epoch/contract digest；teardown 沿 pin 解析，绝不重解析 latest | `v29/cordis/schema_v1.sql:497`；设计 §5.4 |
| `0007_cordis_kernel` 字节冻结：`step_sha256=8c0160e9…c187e`、`function_count=175`、`buffer_lines=6916`；manifest 还含 `trigger_attachments`、`ddl_delta_columns`、`ddl_delta_constraints`、`acl_revocations`、`stub_replacements` 等键 | `v29/cordis/guarded_ddl_manifest.json` |
| migration catalog 已占用 1–8：5 是 `0005_runtime_projection`，6 是 `0006_wasm` reserved hole，7/8 分别是 cordis kernel 与 exec obligations | `v29/migrations.py:162-171` |
| version 6 永远保留给 wasm，且不是后续 gate 的前置依赖；G2/G3 用显式依赖边跨过该洞 | `v29/migrations.py:174-182` |
| profile 只有 `g1/g2/g3`；`G3_REQUIRED_VERSIONS` 值等于 `(1,2,3,4,5,7,8)`，测试断言该值且断言 6 不在 chain 中 | `v29/migrations.py:173-192`；`v29/tests/test_g3_registry.py:49-52` |
| v29 已有名为 `slot` 的 run/spawn 索引与 `migration_phase` 等局部词，但**没有插件 phase/slot 装配模型**；`middleware` 不存在 | `v29/cordis/schema_v1.sql:407`；`v29/validation/fv2_core.py:3711` |
| `v29/cli.py` 目前只注册 `doctor` 子命令 | `v29/cli.py:184-193` |
| 冻结 `resolve()` 对每个 requires key 先经 scope ancestry 计算 realm（缺省 `'root'`），再用**同一个完整 key**匹配 `c.key`；不存在“phase 在 realm、stack 在 key”的两段式查找 | `v29/cordis/schema_v2.sql:1787-1805,4290-4305` |
| manifest 顶层键闭集是 `requires/provides/priority/check`（可含 `listeners`）；不能新增 `uses`、`exports` 或 `phase` 字段而不改冻结内核 | `v29/cordis/schema_v2.sql:2858-2887` |
| 现有 activation registration 生成的 service contribution 一律 `prev_contribution_id=null`，totality 也要求 null；该列存在但不是当前可用的 replace/upgrade 通道 | `v29/cordis/schema_v2.sql:5298-5321,5558-5581,6447-6452` |

结论：吸纳 aw 的形状只能作为一个**正交、零 DDL 的 host 构造/投影层**。它不是 `contributions.kind` 的第六值，不改 `pins` 语义，不改 `0007`，也不提供数据库级新约束；若未来要求 SQL 强制，则必须另立 additive migration。

## 3. 已核实的 aw 源码事实（只取机制，不取词表）

| 主题 | 源码事实 | 证据 |
|---|---|---|
| HookKind | aw 有八个 kind：driver/input/context/model/tools/gate/prompt/output；这是 aw 的私有词表，不可未经裁决照抄 | `aw/crates/aw-data/src/manifest/kind.rs:6-23,27-36,50-61` |
| hook entry | `[[hook]]` 有 `replace/kinds/source/sha256/stack/uses/config/permissions/limits/settings` 等字段；`uses` 类型是 `BTreeMap<HookKind, StackName>` | `aw/crates/aw-data/src/manifest/mod.rs:160-192` |
| stack | 缺省 stack 是 `main`；stack 名复用统一名称语法校验 | `aw/crates/aw-data/src/manifest/mod.rs:302-331` |
| 默认件 | aw 默认件经同一个 layer merge 路径进入栈，无特殊运行时旁路；`ui` 同时是 output 与 prompt hook | `aw/crates/aw-data/src/defaults.rs:39-50`；`aw/crates/aw-data/src/layers.rs:169-216` |
| replace/remove | merge 按层序执行；每层先 remove 后 add/replace；`replace=true` 原位整体替换，未命中下层即错误；撞名且无 replace 即错误 | `aw/crates/aw-data/src/layers.rs:171-216` |
| uses 校验 | `uses` 所指命名栈必须含该 kind 的 hook，否则 manifest binding 失败；driver 不得有 stack | `aw/crates/aw-data/src/resolve.rs:370-396,1181-1195` |
| uses 路由 | 同 kind import 走自己栈的下一位；跨 kind import 走 `uses` 指定栈头，缺省 main；无 hook 时由 `StackEnds` 回答 | `aw/crates/aw-engine/src/graph/mod.rs:1-13,535-552` |
| 路由时机 | route 表在 graph 初始化和 reconfigure 时计算，并原子换入；失败前不触碰旧 graph，tool-owner 检查失败会换回原 routes。**不是每次调用动态重解析 latest** | `aw/crates/aw-engine/src/graph/mod.rs:178-218,270-280,419-432,498-518` |
| reload | aw 的 reload 分类为 narrowing/neutral/widening；model/context/tools/gate 可在 step boundary 应用；driver/input/prompt/output 属于需 turn boundary 的 power/user-facing 侧 | `aw/crates/aw-data/src/manifest/classify.rs:127-180` |
| widening 审批 | aw 明确禁止用 prompt hook、gate 或 remembered answer 批准 reload widening；审批由 chat frontend 直接询问 | `aw/crates/aw-command/src/reload.rs:40-45` |
| prompt | aw `prompt` 是 `ask(question) -> answer key`，是向用户取回答案的同意/问答通道，不是纯渲染 | `aw/wit/aw-hooks/hooks.wit:94-100` |
| host 服务 | aw 的 state/conversation/log/manifest/terminal 等是 host import，不是 hook kind；aw 没有 workspace/memory/event kind | `aw/wit/aw-host/*.wit`；`aw/crates/aw-data/src/manifest/kind.rs:6-23` |
| 自检面被移除 | 0.2.0 删除了 `aw:host/grants`：组件 import 它即被拒绝（AW0326，v0.2.0 breaking change），即"连让组件读自己被授予什么"都收回 | `aw/wit/aw-host/`（无 `grants.wit`）；`aw/docs/releases/v0.2.0.md` |

不可复制的部分：aw 的 declarative manifest merge、link-time graph、reload widening 审批模型都假设一个单进程、单 session、可随时重建 graph 的 harness。V29 的 contribution/pin/inverse 是持久权威对象，不能把“replace 即清单重解析”误译成“原地改行”。

## 4. 四个问题的闭合裁决

### Q1：`uses` 是否产生独立 pin？

**结论：必须产生独立 pin；在零 DDL 的 V29 中，`uses` 不实现为 manifest 新字段，而实现为 requires 选择完整 slot key。**

例如 consumer fiber 需要便宜模型时，manifest `requires` 包含 `slot:model:cheap`；需要主模型时包含 `slot:model:main`。两者是不同 key，因此内核允许它们成为两行独立 activation pin，互不覆盖。

- 这不是把 cheap provider 变成会阻塞 consumer retire/dispose 的“activation 依赖”。consumer 的 retire/dispose 只受自己的 open/unknown debt、未释放 pin 与 teardown 进度约束；provider withdraw 不撤销既有 frozen pin。
- 若只做解析期绑定，provider release 后 consumer 的 frozen descriptor 无法归因，teardown 只能悬空或重解析 latest，直接违反 pin 不变量。
- 正确阻塞方向是：live pin 阻塞 provider contribution 的 inverse/release；不阻塞 consumer 沿自己的 closing 游标退役。
- v1 的取舍是静态声明：命名栈是不同 consumer fiber/episode 之间的选择轴；需要 main 的 fiber 与需要 cheap 的 fiber 分开声明。内核虽能容纳两条 activation pin，但 run binding 对每个 run 恰好要求一个 `model_call`，同一 consumer episode 若同时 requires 两个 `model` slot，会使其 run binding 含两个 `model_call` 而无法通过冻结校验。因此 v1 host 构造器拒绝同一 manifest 同时 requires 多个 `model` slot。aw 在 graph 构造/reconfigure 时绑定的 per-hook、per-kind 路由表不在 v1 复制。

### Q2：默认件被 replace 时 inverse 归谁？

**结论：inverse 永远归原 contribution 所属的 provider fiber/episode；installer 只编排，不承接，顶替件也不继承。**

- `descriptor.builtin=true` 只是标记，不改变归属。默认件一旦注册，其 inverse descriptor 与该 contribution 的 `(fiber_id,episode_id,seq)` 一起冻结。
- `contribution_inverse` 拒绝 live pin；service 地址索引在 `released_at IS NULL` 期间仍占地址。因此 replace 不是同事务原地交换，而是一个状态机：停止新 pin/withdraw → 等待既有 consumer episode/run 正常释放 pin（或经既有 fiber 控制面请求其 retire）→ 原 provider 在自己 closing episode 内 inverse/release → 新 provider 才能在同一 key append。
- v1 没有 force-drain。若 consumer 不退出，replace 保持 pending，不得跳过 pin、不得伪造 release、不得由 installer 代执行 inverse。SLOT-009 的判据是这个 pending/阻塞语义，而不是“必然限时完成”。
- `prev_contribution_id` 列虽存在，但当前 activation registration 只写 null 且 totality 要求 null；M1–M4 不得把它当作 replace/upgrade 通道。使用该链或实现无停机 upgrade 属于后续 kernel/DDL 工作。
- 这与 aw 的 merge 语义对齐的是“整体替换、无残片”，不是“瞬时无停机交换”。

### Q3：是否需要 workspace/memory/event phase？

**结论：不需要，也不得新增。phase 闭集不含 workspace/memory/event。**

判据：一个模块成为 phase 必须同时是用户可替换 contribution、具备不破坏单写权威的独立 failure domain、并参与 per-fiber/per-run pin/audit。Workspace Manager、Compaction Scheduler、EventPublisher 是 host/Cordis 权威或 projection 职责；把它们做成可替换 fiber 会形成第二写权威或让第三方组件改写恢复/发布语义。

映射：workspace 能力经 `tools` 相位暴露；compaction 是 `context/model` 相位的调用方，可通过命名栈选择便宜模型；event/projection 的对外呈现经 `output` 相位。host 内部服务不走 slot。

### Q4：`prompt` 是否进入 phase 闭集？

**结论：删除 `prompt`。V29 phase 闭集是七值，不是 aw 的八值。**

aw 的 `prompt` 是 guest 可 import 的 `ask` 同意通道；manifest widening 审批则明确不由 prompt hook、gate 或 remembered answer 批准，而由 chat frontend 直接询问。二者共同说明 prompt/approval 是用户交互面，不是纯渲染。V29 capability W9 草案明确禁止 guest-imported consent/ask API，禁止把用户确认对话框当 sandbox 或持久授权；没有既有受管通道时必须 deny。V29 已有 host-mediated `waiting_interaction/respond` 与 operator approval 机制，不能借 phase 词表重新引入一条 guest 拉起的审批通道。纯展示问题属于 `output`，接收用户输入属于 `input`，交互编排属于 host。

## 5. 设计增量

### D1　phase 闭集（新增的不是修复）

```text
phase ∈ {driver, input, context, model, tools, gate, output}
```

- 闭集，七值，未知值在 host 构造期拒绝；`prompt` 必须作为未知值拒绝；
- phase 是 service contribution 的类型标签，不是 `contributions.kind`；两轴正交共存；
- 一个 artifact 可通过多个 `provides` 条目导出多个 phase；**不新增 manifest 字段**；
- phase 必须绑定 capability，否则 key 只是字符串而不是类型：v1 可 live 注册的映射只有 `model → model_call` 与 `tools → tool_call`；`driver/input/context/gate/output` 是保留相位，M1–M4 只做静态词表/投影，不得注册为 live slot，直到 G4 冻结对应 host contract capability；
- Workspace Manager、Compaction Scheduler、EventPublisher、host-mediated interaction 都不是 phase。

### D2　slot key 约定（零 DDL；对抗复核后修正）

```text
logical slot key = 'slot:<phase>:<stack>'
contribution row: kind='service', key=logical slot key, realm='root'
pin key = logical slot key
```

- 冻结 `resolve()` 用 requires key 全串匹配 `contributions.key`，realm 只由 `service_realm(scope,key)` 决定；因此 phase 与 stack 必须都编码进 key，不能拆成 `realm='slot:<phase>', key='<stack>'`；
- 选择默认 `'root'` realm 是为了让未 override 的 scope 按现有语义直接解析；`slot:` 是 root key 命名空间内的保留前缀；
- v1 将 `slot:*` 视为保留 key 空间：host 构造器必须拒绝为这些 key 构造 `realm_overrides` 或 scope intercept；live 构造/校验还必须沿完整 scope ancestry 复算每个 slot key 的 effective realm 与 intercept 结果，要求 effective realm 恰为 `'root'` 且无 slot intercept。祖先链上的 inherited override 同样非法；无法读取祖先链时 fail closed。直接 SQL/手工 envelope 绕过该构造器属于信任边界外，不是本计划能在零 DDL 下阻止的写入；
- `stack` 默认 `'main'`；`'cheap'` 等命名栈用于“后台 compaction 用便宜模型”；stack 名称冻结为 `^[a-z][a-z0-9_-]{0,63}$`，不允许空串、冒号与空白；
- slot 行必须是 `kind='service'`；非 service、phase 未知、key 形状不符都不是合法 slot 行；
- 不需要新表、不需要新索引、不修改 `schema_v1.sql` 既有对象。

### D3　pin 绑定约定（零 DDL）

```text
requires entry = pin key = 'slot:<phase>:<stack>'
```

- `pins.key` 已可容纳该文本，无需改列；
- fiber 选择命名栈的方式就是在 manifest `requires` 中声明完整 slot key；activation pin 会按该 key 独立冻结 provider `episode/epoch/contract_digest/frozen_descriptor`；
- 冻结 `run_bindings_valid()` 要求每个 run 恰好一个 `model_call`；命名栈不扩大 run 的模型绑定容量。v1 host 构造器拒绝同一 manifest 同时 requires 多个 `model` slot；main/cheap 应由不同 consumer fiber/episode 使用。直接 SQL/手工 envelope 绕过构造器仍属信任边界外；
- 新 pin 只能从当前可解析、active 的 slot contribution 建立；已有 pin 的调用语义仍遵循 provider retiring/teardown_safe 规则；
- 不得静默 fallback 到 `main` 或默认件；解析失败必须显式失败；
- 不实现 aw 在 graph 构造/reconfigure 时绑定的 per-hook、per-kind `uses` 路由表；v1 的命名栈选择是静态 manifest 依赖。

### D4　默认件（零 DDL，用 descriptor 标记）

- 宿主可为 phase 提供内建默认组件；M1–M4 的 live fixture 只覆盖已有执行语义的 `model` 与 `tools` 相位，其余保留相位不得注册为 live slot；
- 默认件必须通过普通 install/contribution 路径注册为 `kind='service'`、`realm='root'`、`key='slot:<phase>:main'`，`descriptor` 内带 `builtin=true` 且 `descriptor.capability` 等于该 phase 的冻结 capability；
- 默认件同样受 pin、receipt、inverse、audit 覆盖，不是运行时硬编码旁路；
- `remove` 只表示停止新解析并进入 drain；它不删除历史、不绕过 inverse、不释放 live pin；
- `replace` 是 drain-and-cutover 状态机，不是原地 edit：原 provider 的 inverse 归原 provider；生命周期单位是 provider fiber/episode，不是单个 slot。多相位 provider 的任一导出被替换时，整个 episode 进入 closing，所有 contribution 按 seq DESC inverse/release；需要独立替换的默认件必须拆成独立 provider fiber。只有旧行 `released_at` 后，新 provider 才能占同一 key；
- M1–M4 只用 fixture provider 证明该生命周期。可执行的生产默认组件属于 G4 artifact/runtime 范围，本计划不得声称它们在 G3 后已经存在。

### D5　栈形状（v1 只允许单层）

- v1 规则：一个 logical slot key 只有一个 position-0 provider；
- middleware/叠放需要顺序、owner、错误传播与 DDL，不在本计划；见 M5；
- aw 的“同 kind import 走下一位”语义在 v1 没有可表达对象，因此不实现。

### D6　`check` 投影（只读）

```bash
uv run --frozen python -m v29.cli slots --profile g3
uv run --frozen python -m v29.cli slots --profile g3 --live
```

- 默认静态模式只打印七值词表、key grammar、保留前缀、profile/version 规则与迁移边界，不连接 PG；
- `--live` 才读取 scratch/指定 PG 中的 `contributions/pins` 并输出 `phase → stack → contribution@digest → builtin? → pin 状态`；
- 投影纯读，不写权威。

### D7　转发给 G5/G7 的约束（不在本计划实现）

1. `fiber-core.wit` 冻结时，artifact 的可导出相位必须能映射到七值 phase 闭集；manifest 侧载体是若干 `provides` 条目的 slot key，不是新增 `exports` 字段。G4 冻结对应 capability 前，`driver/input/context/gate/output` 只能静态声明/投影，不得注册 live contribution；
2. G5/G7 不得添加 guest-imported `ask`/consent API。需要人工决定时只能走 host-mediated interaction/operator approval；无受管通道则 deny；
3. `state/transcript/log` 等 host service 面若要预留，只能作为 host import 版本面，不是 phase，也不是 guest 权威。
4. G4 若为 `driver` 相位开放 host import，gate 判定必须仍由 host 调用：aw 0.2.0 把 "Drivers no longer call the gates" 列为 breaking change——第三方 driver 自调 `gate.check` 会使同一次工具调用被判定两次。V29 不得给 driver 相位任何自审通道；这条与 `aw:host/grants` 的移除是同一原则的两个证据。

## 6. 代码改动（M2–M4，零 DDL）

| 文件 | 动作 | 内容 |
|---|---|---|
| `v29/cordis/slots.py` | 新建 | `PHASES` 七值闭集；`slot_key(phase, stack)`；`parse_slot_key(key)`；`validate_manifest_slot_keys(manifest)`；`validate_scope_slot_reservation(scope)`；`assert_live_slot_realm_root(conn, scope_id, key)`；`expected_slot_capability(phase)`；`build_slot_provide_entry(...)`；`project_slots(conn)` |
| `v29/cli.py` | 修改 | 增 `slots` 子命令（静态词表/规则；`--live` 才连接 PG 投影） |
| `v29/cordis/schema_v1.sql` | **不改** | 不新增列、不改 CHECK、不改索引 |
| `v29/cordis/schema_v2.sql` / `guarded_ddl_manifest.json` | **不改** | 0007 字节冻结 |
| `v29/tests/test_cordis_slots.py` | 新建 | 静态/夹具向量；`--live` 才走 scratch PG |
| `v29/README.md` | 修改 | 增 slots 段与 gate 命令 |
| `docs/reviews/v29-g3s-contract-note.md` | 新建（M1） | ≤3 页，冻结 D1–D7、失败语义、drain-and-cutover 生命周期与信任边界 |
| `docs/plans/v29-aw-plugin-layer-shape-2026-12-20.md` | 修改 | 状态与合同修正；不 retroactively 改写 G2/G3 |
| `docs/designs/v29-multilang-cordis-agent-2026-12-09.md` | 修改 | §5.1 增 `phase` 一行说明；明确由 `provides[].key` 派生，不是新增 manifest 字段 |
| `docs/reviews/v29-g3s-conformance-matrix.md` | 新建（M4） | G3s 验收覆盖矩阵 |
| `docs/reviews/v29-g3s-deviation-ledger.md` | 新建（M4） | G3s 偏差台账 |

> **写边界裁决**：本计划把 **G3s** 定义为 G3 之后的追加 gate 段，不是 retroactively 修改 G2/G3 文件矩阵。M1 的 contract note 必须登记上述 Create/Modify 路径作为该追加段的显式路径矩阵；不得悄悄把路径塞进既有 G2/G3。若执行时发现 G0 freeze 禁止追加段，则先修 freeze/path matrix，否则 M2 不得开始。

## 7. 验收向量（本计划自带负例，不是既有 gate 的替代）

| ID | 场景 | 期望 |
|---|---|---|
| SLOT-001 | host 构造器收到未知 phase；显式包含 `prompt` | 拒绝构造 envelope；错误可区分“未知 phase”与“未知 kind” |
| SLOT-002 | 同一 logical slot key 存在第二个未 released service | live kernel 因现有唯一索引/address conflict 拒绝；不新增约束 |
| SLOT-003A | manifest 同时 requires `slot:model:main` 与 `slot:model:cheap` | host 构造器拒绝；命名栈不扩大单 run 的 `model_call=1` 容量 |
| SLOT-003B | 两个独立 consumer fiber 分别 requires `slot:model:main` 与 `slot:model:cheap` | 允许；各自 activation pin 独立，provider digest/epoch 分别冻结 |
| SLOT-003C | 低层 fixture 对照同一 run binding 的模型基数 | 同一合法 fixture 下一个 `model_call` 时 `run_bindings_valid()` 返回 true；仅增加第二个合法 `model_call` 后返回 false；不新增约束 |
| SLOT-004 | 新解析指向已 withdrawn/released 的层 | 不可解析；不得 fallback 到 main/default |
| SLOT-005 | 默认件 withdraw 后仍有既有 pin | 新解析失败；旧 pin 的 contribution ID、episode、epoch、contract digest 与 frozen descriptor 不变；provider retiring 后非 `teardown_safe` 调用拒绝，合法 teardown 沿原 pin 处理，不重解析 latest |
| SLOT-006 | manifest 通过两个 `provides` 条目导出 `model` 与 `tools` 两个 phase，且 capability 正确 | 允许；两个 phase 可分别注册/投影 |
| SLOT-007 | `--live` 投影与 `contributions/pins` 行 | 逐行一致；只读，不改状态 |
| SLOT-008 | fiber requires `slot:<phase>:cheap` | 形成独立 pin key `slot:<phase>:cheap`，provider digest/epoch 被冻结 |
| SLOT-009 | replace 一个仍有 live pin 的默认件 | inverse/release 不发生；installer 不承接 inverse；replace 保持 pending，pin 释放后才允许完成 |
| SLOT-009B | 多相位 provider 的另一条 contribution 仍持有 live pin | 任一 contribution 仍有 live pin 时不得判定整个 provider episode 的 replace 已完成；closing 游标与各地址实际释放顺序遵循冻结 kernel 语义，不假设 episode 级原子释放；fixture 覆盖被 pin contribution 位于目标 contribution 较高/较低 `seq` 两种排列 |
| SLOT-010 | 尝试构造 workspace/memory/event phase | 作为未知 phase 在构造期拒绝 |
| SLOT-011A | 本地 scope/envelope 为 `slot:*` key 显式配置 realm override 或 intercept | host 构造器静态拒绝构造 |
| SLOT-011B | existing/child scope 继承 `slot:*` override/intercept，effective realm 非 root，或无法读取完整祖先链 | `--live` 校验 fail closed |
| SLOT-012A | manifest 含 `uses`、`exports` 或额外顶层字段 | Python host 构造器拒绝；不得试图绕过 |
| SLOT-012B | 同一负例与合法 `slot:model:main`/`slot:tools:main` 正例进入 `--live` scratch PG | 冻结 `manifest_shape_valid()`/正常 install 入口拒绝负例、接受正例 |
| SLOT-013 | `slot:model:*` 使用非 `model_call` capability，或 `slot:tools:*` 使用非 `tool_call` capability | host 构造器拒绝构造 |
| SLOT-014 | 试图 live 注册 `driver/input/context/gate/output` slot | M1–M4 拒绝；这些相位只保留词表，等待 G4 contract capability |

gate 命令：

```bash
uv run --frozen python v29/tests/test_cordis_slots.py
uv run --frozen python v29/tests/test_cordis_slots.py --live   # 显式 opt-in，scratch PG 18.4
uv run --frozen python -m v29.cli slots --profile g3
uv run --frozen python -m v29.cli slots --profile g3 --live
```

回归（同一 stage 全跑，防回归）：

```bash
uv run --frozen python v29/tests/test_cordis_install.py
uv run --frozen python v29/tests/test_cordis_pin.py
uv run --frozen python v29/tests/test_cordis_inverse.py
uv run --frozen python v29/tests/test_g2_registry.py
uv run --frozen python v29/tests/test_g3_registry.py
```

## 8. 里程碑

| # | 范围 | 产物 | 完成判据 |
|---|---|---|---|
| M1 | 文档定稿（纯文档，G3 关闭当天可做） | 本文转 `status: active`；`docs/reviews/v29-g3s-contract-note.md`；主设计 §5.1 增 `phase` 一行说明 | contract note 冻结：七值闭集、完整 slot key、静态 requires 绑定、run `model_call=1` 容量、phase→capability 映射、provider-episode 级 drain-and-cutover、inherited-override fail-closed、无 guest ask、host-only enforcement、G3s 路径矩阵 |
| M2 | 类型层（零 DDL、零 PG） | `v29/cordis/slots.py` + `test_cordis_slots.py` 静态向量 | `test_cordis_slots.py` exit 0；SLOT-001/003A/006/010/011A/012A 绿 |
| M3 | live fixture 与默认件生命周期 | `slots.py` 构造普通 `command_install`/activation fixture；`model/tools` fixture 默认件 `builtin=true` 且 capability 正确 | `--live` 向量绿；SLOT-002/003B/003C/004/005/006/008/009/009B/011B/012B/013/014 绿；install/pin/inverse 回归绿；不声称生产 runtime 已接入 |
| M4 | 投影与收口 | `v29.cli slots`；`docs/reviews/v29-g3s-conformance-matrix.md`、`docs/reviews/v29-g3s-deviation-ledger.md`、`v29/README.md` 增量 | 静态输出稳定；`--live` 输出与库内行一致；按路径提交并 push |
| M5 | **可选**，仅在真的需要第二层或 SQL 强制时立项 | 下一可用版本（≥9）的 additive step、`slot_layers` 或 SQL CHECK、叠放解析、新 profile | 新 profile 的 accept 绿；G3 断言 `(1,2,3,4,5,7,8)` 不变；版本 6 不用 |

M1–M4 **不需要新迁移版本**，因此 `test_g3_registry.py:51` 的断言保持绿。M5 的精确版本号、step 名、`depends_on` 与 profile 在立项时按当时 catalog 分配，不在本文预占。

## 9. 与其它 gate 的边界

- **不碰**：`0007_cordis_kernel`、`guarded_ddl_manifest.json`、冻结错误码、`contributions.kind` 五值、`pins` 现有语义、`schema_v1.sql` 既有对象。
- **不碰** G3 的 `v29/exec/**`：本计划所有实现路径都在 `v29/cordis/`、`v29/cli.py`、测试与文档，G3 关闭后再动。
- **G4**：G4 可实现 driver/input/output 的 runtime 行为，但不得自建第二套 phase 词表，也不得把 Workspace Manager/EventPublisher 组件化。生产默认组件的 executable artifact 归 G4；本计划只冻结 slot 类型与生命周期语义。
- **G5/G7**：D7 写进 G5 contract note；G7 不得借 host import 重新引入 guest ask/consent。
- **aw**：只吸取类型系统；不复制 aw 的 manifest/lock/reload/approval/runtime。

## 10. 不做清单

- 不做 middleware 叠放运行时（M5 才评估，且需要 additive DDL）；
- 不改 ABI：不加 WIT interface、不加流式、不复刻 aw 的八个 `aw:hooks/*` 接口；
- 不做 guest-imported ambient `ask`；不做 guest 自选 consent/policy；
- 不复制 aw 的 reload classifier 或 widening approval 模型；V29 的变更走 contribution/pin/artifact approval 生命周期；
- 不把 Workspace Manager、Compaction Scheduler、EventPublisher、InputRouter 变成 slot phase；
- 不新增 manifest 顶层 `uses`/`exports` 字段；不实现 aw 在 graph 构造/reconfigure 时绑定的 per-hook、per-kind `uses` 路由表；
- 不使用 `prev_contribution_id` 实现 replace/upgrade；不做无停机 upgrade；
- 不复刻 aw 的 manifest/lock、`requires` 版本门、错误码词表；
- 不为“研究 aw”新增报告文档：本文 + M1 contract note 是全部产出。

## 11. 风险与回退

| 风险 | 处置 |
|---|---|
| phase 与 `contributions.kind` 混用 | 两个闭集不同名、不同入口；SLOT-001/010 覆盖 |
| phase 与 capability 错配 | 冻结 `model→model_call`、`tools→tool_call`；M1–M4 禁止其它相位 live 注册；SLOT-013/014 覆盖 |
| 零 DDL 校验不是数据库约束 | M1 contract note 明确信任边界：`slots.py` 是 host payload 构造/校验层；直接 SQL/手工 envelope 可绕过。需要硬强制时只能 M5/另行 additive migration |
| `slot:*` 被 realm override/intercept 改写 | v1 保留 `slot:*` key 空间；host 构造器拒绝，live 校验沿 scope ancestry 复算 effective realm/intercept，无法确认即 fail closed；SLOT-011A/B 覆盖。绕过构造器仍属信任边界外 |
| future overlay 准入变化影响 slot 解释 | 当前 production fresh install preflight 拒绝非 null `policy_ref` 或非 `{}` `overlay`；v1 不定义 slot overlay 语义。未来若开放相关入口，启用前必须复核 effective descriptor、slot capability 约束及 activation/run binding 冻结语义 |
| 默认件成为逃逸审批旁路 | 默认件必须经普通 contribution 路径；SLOT-004/005/009 覆盖 |
| replace 被误实现成原地交换或 force-drain | contract note 写明 pending/drain-and-cutover；SLOT-009 覆盖 live pin/address 占用；禁止 installer 代执行 inverse |
| `prev_contribution_id` 被误当现成 upgrade 链 | 本文明确禁用；当前 kernel activation/totality 要求 null |
| `prompt` 借词表复活 | 七值闭集显式拒绝；SLOT-001 覆盖；D7 禁止 guest ask |
| G4 自建词表 | M1 先行；G4 contract note 引用本文 |
| 回退 | M1–M4 只新增 host 侧文件与只读投影；删除 `slots.py`、CLI 子命令与文档增量即回到现状，无 schema 回滚 |

## 12. 复核状态与证据边界

原草案的三项外部复核已闭合：`uses`/命名栈必须产生独立 pin，且在 V29 中由 requires 选择完整 slot key 表达（Q1）；inverse 归原 provider，replace 为 pending/drain-and-cutover（Q2）；不新增 workspace/memory/event phase（Q3）。本版额外闭合 Q4：`prompt` 删除，phase 为七值。

一轮独立对抗复核已导致本版四处实质修正：

1. 放弃 `(realm='slot:<phase>',key='<stack>')`，改为完整 slot key 存入 `key`、默认 root realm；
2. 明确零 DDL enforcement 只是 host 构造期校验，不是 SQL admission；
3. 明确 replace 无 force-drain，`prev_contribution_id` 不可用；
4. 明确 manifest 不能新增 `uses`/`exports` 字段，导出集由 `provides` slot keys 表达。

最终复核又闭合两个高风险点：inherited scope override/intercept 必须在 live 校验中沿祖先链复算并 fail closed；phase 必须绑定 capability，M1–M4 只允许 `model→model_call` 与 `tools→tool_call` live 注册，其余相位保留到 G4。

Oracle 复核再导致两项合同修正：命名栈不得被解释为扩大单 run 的 `model_call=1` 容量；replace 的生命周期单位必须明确为 provider fiber/episode，而不是 episode 内单个 slot。Oracle 最初提出的 install overlay P1 经反证复核撤回：当前 production fresh install admission 拒绝非空 overlay，合法 overlay patch 也不能修改 capability；本文只保留未来准入变化时的复核边界。Oracle 收口验证确认无剩余 P0/P1；其两项验收精度补强已纳入 SLOT-003C 与 SLOT-009B。

证据边界仍需保留：

1. aw 侧结论来自 v0.2.0（7229574）的 Rust/WIT 只读源码取证，未运行 `make check`、未构建、未验证 runtime 行为；被引源码在 v0.1.0（55fcab1）→v0.2.0 之间除 `defaults.rs` 一行可见性外未变，故行号仍有效。若 aw 再发布新版本，先重跑本节 §3 的逐条复核再引用；
2. pg-agent 侧结论来自当前工作树只读复核，未连接 PostgreSQL、未跑 gate；
3. 本计划不声明 G3 已关闭，也不改变 G3 的任何验收表述；
4. 若执行时发现本计划与 G0 冻结合同冲突，以冻结合同为准，并先修订本计划。
