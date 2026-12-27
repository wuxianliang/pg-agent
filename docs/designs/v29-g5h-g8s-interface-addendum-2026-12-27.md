# V29 G5H / G8-S 联合接口附录 HA

| 项 | 值 |
|---|---|
| 文件 | `docs/designs/v29-g5h-g8s-interface-addendum-2026-12-27.md` |
| 日期 | 2026-12-27 |
| 状态 | H0 文档交付物 / 联合接口附录；不是 gate PASS、实现完成、生产启用或 owner signoff |
| 计划基线 | `main / da64d629c78c8dda5c31a82f06eca342e10b44c4`；本文件写作时工作区 HEAD 为 `5c2542d3` |
| 规范依据 | `docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md`（H0 计划）；`docs/plans/v29-g8-durable-run-streams-deep-plan-2026-12-26.md`（G8-S 草稿，只读） |
| 证据输入 | `docs/plans/v29-hatchet-streaming-research-2026-12-26.md`；`docs/reviews/v29-cordis-harness-research/t2-dispatch-seam.md`；`docs/reviews/v29-cordis-harness-research/t4-write-migration-surface.md` |
| 写域 | 本文件只新增 HA；不修改 G8-S 草稿、Hatchet 研究、HC/HM/HL、`v29/**`；不 commit/push；不运行 gate |
| 语言准入 | S1 = C17 + Rust + MoonBit（MoonBit 条件准入）；S3 仅在 H4 获准后启用；HA 不改变 HC 语言集合 |
| 证据标记 | **[事实]** 直接观察/既有源码或文档；**[裁决]** 本附录的规范结论；**[推断]** 由事实推出的判断；**[待验证]** 尚未闭合、由 WP0/H1 负责的项 |

> 本文是 H0 的联合接口附录，不是 H0 合同本身，也不是 H1 实施计划。本文只冻结 G5H 与 G8-S 之间的接口边界；任何未来生产写入仍需按主设计 §13.4 逐路径登记和裁决。本文没有运行测试、连接数据库、执行 migration 或产生机器证据。

## 1. Status、接口所有者与冲突来源

### 1.1 Status

**[事实]** H0 计划把 HA 定义为 New 文档，固定章节结构为 13 章，并明确“HC 引用 HA，不重复维护第二份完整 producer、cursor、terminal 规范”。HA 的职责是关闭 G5H 与 G8-S 对 event/entry、producer、terminal、cursor、migration 和验证职责的冲突。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:1679-1707`、`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:2528-2551`。

**[裁决]** HA 是 H0 唯一新增的联合规则来源；对 G8-S 当前草稿的修订以“必须同步的条款”表达，不要求 H0 修改未跟踪的 G8-S deep plan 文件。HA 的 `FROZEN` 只表示文档合同冻结，不表示 17/18 已注册、migration 已接受、gate 已通过或生产已启用。

**[事实]** 本文件写作时未取得已完成的 HC 作为交叉校对输入；HA 的 event 基础模型按 H0 计划 §3.3 记录，HC/HA 的最终交叉校对应在 H0-50 完成。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:2995-3047`、`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:3449-3495`。

**[事实]** 当前基线的机器事实是：catalog 最大版本为 16，unknown probe 为 17，`g5` profile 精确包含 `1–5, 7–16`，版本 6 保持 deferred。依据：`v29/migrations.py:167-185`、`v29/migrations.py:213-233`、`v29/migrations.py:6802-6812`。

### 1.2 接口所有者

| 面 | 所有者 | 职责 | 不拥有 |
|---|---|---|---|
| Cordis events / `global_seq` | G2 kernel / migration 7 | 唯一 event 日志、单行 allocator、`events.global_seq` 唯一、既有 kind 闭集 | 不解释 Harness 业务状态，不创建第二 offset 权威 |
| Harness 七事件业务语义 | G5H / H1 | 七种 `harness.*` event 的身份、payload 闭集、阶段迁移、业务 validator、窄 writer | 不直接 DML `run_stream_entries`，不拥有 cursor/seal |
| Stream registry / CAS / entry / cursor / seal | G8-S / migration 17 | 六种 stream kind registry、producer CAS、entry、`v29-stream-cursor/v1`、`run_stream_closed` marker | 不重新解释 Harness settlement，不拥有 Harness 业务 validator |
| Migration 18 窄 Harness writer | G5H / H1 | 验证 Harness 调用合法性并委托 17 内部 append；维护 18 专属 guard/manifest | 不新增 event allocator，不向 guest 开放任意 event INSERT |
| Host 身份派生 | H2/H3/H4 composition | 从受控 authority 上下文派生 `stream_id`、`producer_id`、`identity_kind`、`identity_id` | 不接受 guest、客户端 DTO 或业务 output 自报 |
| Guest | S1/S3/S4 guest | 只提交 Harness request；不接触 stream writer | 不指定 producer/stream identity，不写 stream 表，不读未授权历史 |
| G4 session | G4 runtime | 保持 session v1 的 `after_event_seq` cursor 与信封 | 不混用 `after_global_seq`，不把 payload 塞入 v1 descriptor |

**[裁决]** 正常写入的逻辑接口是 `append_harness_control(validated_attempt_fact, expected_predecessor) → append_result`；受控审计接口是 `append_harness_audit(verified_historical_fact) → audit_result`。这两个名称是合同层操作，不要求 H0 创建两个 SQL 函数；migration 18 可以通过同一窄入口的两个受控分支承载，操作模式由权威事实决定，不接受 guest 任意选择。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:1687-1707`。

**[裁决]** **G5H 只写 events；G8-S 独占 stream 表/cursor/seal。** 更精确地说：G5H 的业务写者只校验并提交 Harness event 业务事实，不直接对 stream 表执行 DML；有投影的 append 由 migration 17 的内部事务型 stream append 能力完成，migration 18 的窄 writer 只负责验证后委托。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:1687-1707`。

### 1.3 冲突来源

| 来源 | 冲突或缺口 | HA 处理 |
|---|---|---|
| G8-S §4.4 | producer model 只有 provider/tool/runtime incarnation，没有 Harness attempt | 加入 `identity_kind=harness_attempt` 与 `producer_id=harness:<attempt_id>` |
| G8-S §4.4/§4.6 | `stream_id` 允许 `model:<run_id>:<step>`、`tool:<effect_id>`、`control:<run_id>`；Harness 未单独冻结 | Harness 只用 `control:<run_id>`；其他 stream 留给其他 producer |
| G8-S §4.3/§5.2 | 以 `run_stream_chunk` 包装 event 描述 stream 写入 | Harness 不写包装 event；一个 `harness.*` event 直接投影到六种 stream kind 之一 |
| G8-S §4.3 | 说不能修改冻结 step 7 的 `event_payload_valid`，只提出 `stream_event_payload_valid` | H0 允许 18 以 `CREATE OR REPLACE` 增加七种 Harness 业务形状；17 不改 G2 validator；H1 必须证明 legacy 注入被拒 |
| G8-S §4.6 | terminal trigger 按 `runs.status` 进入 terminal 集合 seal，但未区分 attempt unknown 与 run terminal | 冻结四个 run terminal 状态；Harness `unknown`、`blocked_unknown` 等不 seal |
| G8-S §4.6 | terminal 后 append 拒绝，但未定义受控 late audit | 普通 append 拒绝；受控 audit 只写 events、不写 entry、不推进 producer |
| G8-S §10 | 默认 stream retention 7 天 | 7 天只是展示 retention 目标；真实 R1–R5 class 与窗口是 WP0 前置项，未确认前禁止删除 |
| G8-S §4.5 | 独立 `v29-stream-cursor/v1`，位置 `after_global_seq` | Harness 不另建 cursor；G4 session v1 保持 `after_event_seq`；历史 run 授权按 stream 身份 |
| G8-S §7/§8 | G8-S 使用 17，G7 使用 ≥18；WP0 只协调 G7 | 冻结 G8-S=17、G5H=18、联合 probe=19；WP0 同时协调 G5H |
| t4 | 17/18 与 unknown probe 的精确迁移、guard fallback、共享文件串行 | HA 第 10 章冻结 17→18→19、profile 闭包与 guard 要求 |
| t2 | `send_uncertain` 不自动重试；ACK loss 只重读；new attempt 需独立授权 | HA 第 6 章冻结 dedupe、ACK loss、new attempt 与 `supersedes_attempt_id` |
| Hatchet research | Hatchet 先预留 topic offset 再 dedupe，重复/跳号会消耗 offset | V29 必须 dedupe 先于 allocator；非 committed 不消耗 `global_seq` |
| H0 §3.5.8 / H0-40 | “seal 后所有 event 都拒绝”与“seal 后所有 event 都正常投影”两种互斥规则 | 正式裁决：普通 append 拒绝；受控 audit events-only；二者按权限和事实分流 |

依据：`docs/plans/v29-g8-durable-run-streams-deep-plan-2026-12-26.md:283-370`、`docs/plans/v29-g8-durable-run-streams-deep-plan-2026-12-26.md:506-543`、`docs/plans/v29-hatchet-streaming-research-2026-12-26.md:107-159`、`docs/reviews/v29-cordis-harness-research/t2-dispatch-seam.md:109-112`、`docs/reviews/v29-cordis-harness-research/t4-write-migration-surface.md:12-35`、`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:1876-1922`、`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:2978-2982`。

### 1.4 非目标与边界

**[裁决]** HA 不建立真实 registry、不定义第二套 stream writer、不修改未跟踪 G8-S 草稿、不创建 migration 17/18 SQL、不实现 cursor/seal、不运行 gate、不授权 H1 生产写入。HA 也不把 G8-S 的 `stream_event_payload_valid` 当作已完成实现；它只记录 17/18 的接口归属与验证责任。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:2528-2551`、`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:2676-2713`。

## 2. 与两份上位计划的规范性差异

**[事实]** 本附录的规范基线是 H0 计划；G8-S deep plan 是只读草稿，Hatchet research、t2、t4 是研究/审查输入，不是新的执行授权。以下差异是 HA 对 G8-S 草稿的规范性修订要求，不表示 H0 已修改 G8-S 文件。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:1679-1686`、`docs/plans/v29-g8-durable-run-streams-deep-plan-2026-12-26.md:1-17`。

| ID | 上位计划陈述或缺口 | HA 规范结论 | 影响 |
|---|---|---|---|
| D-01 | G8-S 计划使用 version 17，G7 使用 ≥18；H0 计划使用 G8-S=17、G5H=18、probe=19 | 冻结 17→18→19；17 先独立落地，18 显式依赖 17 | WP0/WP1/H1 共享文件串行；不得抢号 |
| D-02 | G8-S producer model 为 provider/tool/runtime incarnation | Harness producer 增加 `identity_kind=harness_attempt`、`identity_id=<attempt UUID>` | 通用 producer 规则不得覆盖 Harness 身份 |
| D-03 | G8-S 允许 model/tool/control 三类 `stream_id` | Harness 固定 `stream_id=control:<run_id>` | 不得为 Harness 创建 model/tool stream |
| D-04 | G8-S 以 `run_stream_chunk` 作为 stream event kind/包装 | Harness 不写包装 event；七种 `harness.*` event 直接映射六种 stream kind | 一个事实只占一个 allocator 序号、一条 event、一条 entry |
| D-05 | G8-S 定义 producer_seq 与 entity_seq 分离，但未明确排除项 | 二者不冻结恒等；audit-only、sealed late audit、无 run、observe 等不推进 producer | 不得用 `producer_seq=entity_seq` 简化实现 |
| D-06 | G8-S terminal trigger 在 `runs.status` 进入 terminal 集合时 seal | 冻结四个 run terminal 状态；seal 只由 run terminal 触发；attempt unknown/`blocked_unknown` 不 seal | 不得把 attempt 结局当 run seal |
| D-07 | G8-S 只定义 terminal 后普通 append 拒绝 | 增加受控 late audit：只写 events、不写 entry、不推进 producer；支持 append-first/terminal-first 两种顺序 | 解决 sealed stream 与历史审计冲突 |
| D-08 | G8-S 说不能修改冻结 step 7 的 `event_payload_valid` | 17 管 stream schema；18 管 Harness event 业务 schema；18 允许受 guard 约束的 `CREATE OR REPLACE`，但必须保留旧语义并拒绝 legacy 注入 | 17 不修改 G2 validator；H1 必须证明无绕过 |
| D-09 | G8-S 默认 stream retention 7 天 | 7 天只是展示目标；真实 retention class/窗口是 WP0 前置项，未确认前禁止删除 | 联合 retention 条款不得标 FROZEN |
| D-10 | G8-S 定义 `v29-stream-cursor/v1`、`after_global_seq` | Harness 不另建 cursor；G4 session v1 保持 `after_event_seq`；历史 run 按 stream 身份授权 | cursor 不混用，不跟随 successor |
| D-11 | G8-S WP1 要求 17 一次交付 SQL 合同，但未声明 17 可脱离 18 | 17 必须独立安装，不依赖 18；18 可依赖 17，反向禁止；17 提供全部内部能力 | 17 不能要求 18 先存在，18 不能形成循环依赖 |
| D-12 | G8-S 默认把 stream kind registry 作为通用入口 | 17 可注册六种 Harness stream schema，但 18 未安装/未通过业务验证前，普通调用者不能发布 Harness fact | registry 行不等于发布授权 |

依据：`docs/plans/v29-g8-durable-run-streams-deep-plan-2026-12-26.md:302-370`、`docs/plans/v29-g8-durable-run-streams-deep-plan-2026-12-26.md:283-301`、`docs/plans/v29-g8-durable-run-streams-deep-plan-2026-12-26.md:506-543`、`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:2015-2121`、`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:2227-2303`。

## 3. 七 event 到六 stream kind 的映射

### 3.1 三层枚举

| 层 | 枚举 | 说明 |
|---|---|---|
| Guest request kind | `dispatch` / `inverse` / `teardown` / `observe`（4 种） | `observe` 只读观察，不创建执行 attempt |
| Cordis attempt event kind | `harness.prepared` / `harness.dispatched` / `harness.settled` / `harness.unknown` / `harness.inverse_started` / `harness.inverse_done` / `harness.torn_down`（7 种） | `observe` 不得注册为第八个 attempt event；inverse 开始和完成不得合并 |
| G8-S stream kind | `harness.prepared` / `harness.dispatched` / `harness.settled` / `harness.unknown` / `harness.inverse` / `harness.teardown`（6 种） | 由 17 的 registry 绑定；`inverse` 是合并展示 kind |

**[裁决]** 三层枚举必须分别维护，不得把 request kind、event kind 和 stream kind 混成一个枚举。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:1123-1134`、`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:1709-1740`。

### 3.2 映射表

| Cordis event | G8-S stream kind | schema_id | validator_version | 投影说明 |
|---|---|---|---|---|
| `harness.prepared` | `harness.prepared` | `v29-harness-prepared-v1` | 1 | 首条事件；对应 prepared 语义槽 |
| `harness.dispatched` | `harness.dispatched` | `v29-harness-dispatched-v1` | 1 | dispatch/teardown 分支的开始事实 |
| `harness.settled` | `harness.settled` | `v29-harness-settled-v1` | 1 | dispatch 的普通终态；`audit_only=true` 时不投影 |
| `harness.unknown` | `harness.unknown` | `v29-harness-unknown-v1` | 1 | attempt 结局；不触发 run seal |
| `harness.inverse_started` | `harness.inverse` | `v29-harness-inverse-v1` | 1 | 来源 `event_kind` 精确区分 started |
| `harness.inverse_done` | `harness.inverse` | `v29-harness-inverse-v1` | 1 | 来源 `event_kind` 精确区分 done |
| `harness.torn_down` | `harness.teardown` | `v29-harness-teardown-v1` | 1 | 来源固定为 `harness.torn_down` |

**[裁决]** `harness.inverse` 的两种形态由来源 `event_kind` 精确区分：`harness.inverse_started` 与 `harness.inverse_done`。reader 可以派生 `phase=started/done`，但该字段属于展示 projection，不改变 event payload 与 digest。`harness.teardown` 的来源固定为 `harness.torn_down`，不另造 teardown 开始事件。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:1709-1740`。

### 3.3 Stream projection descriptor

**[裁决]** stream projection 的公共 descriptor 至少包含：原 `global_seq`、原 event kind、`harness_attempt_id`、`entity_seq`、映射后的 stream kind、经过授权的 payload 摘要、原 `payload_digest`。其中原 event kind 用于区分 `harness.inverse` 的两个形态；展示 kind 只用于读面分类。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:1709-1740`。

**[裁决]** 不对同一 Harness 事实同时写一条 `harness.*` event 和一条 `run_stream_chunk` 包装 event。每个可投影的 Harness 事件只能使用一个 allocator 序号、一个 authoritative event 和一条对应 entry。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:1709-1740`。

### 3.4 映射生效条件

| 场景 | 是否写 entry | 是否推进 producer | 说明 |
|---|---|---|---|
| run-scoped 正常 append，run 开放，`audit_only=false` | 是 | 是 | 事件与 entry 同事务；使用映射后的 stream kind |
| exact replay（同 key、同 digest、同源事件绑定） | 否（返回既有 entry） | 否 | 零新写、零新 offset |
| `audit_only=true`，即使 stream 尚未 seal | 否 | 否 | events-only；避免把 unknown 误读为恢复成功 |
| sealed 后普通新 append | 否（拒绝） | 否 | 普通 append 看到 closed 后零写 |
| sealed 后受控 late audit | 否 | 否 | 只写 events；可产生大于 marker 的 `global_seq` |
| 无 run 的合法 lifecycle 操作 | 否 | 否 | events-only；不创建虚构 run、entry、producer 或 cursor |
| `observe` | 否 | 否 | 只读观察；不创建 attempt event，不产生 stream entry |
| Harness `unknown` 的正常投影 | 是 | 是 | 但 `unknown` 本身不触发 run seal |

依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:1742-1779`、`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:1843-1922`、`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:1328-1357`。

## 4. Payload registry、schema ID 与 validator 归属

### 4.1 所有权拆分

| 层 | Owner | 对象 | 关键内容 | 发布权 |
|---|---|---|---|---|
| Stream schema registry | G8-S / migration 17 | `run_stream_event_kinds`（G8-S 草稿名）及六种 stream schema | 六种 stream kind、schema_id、validator_version=1、内部 append/CAS/entry、projection 校验、sealed marker validator | 17 的内部受限分派；普通调用者不能直接发布 Harness fact |
| Harness event 业务 schema | G5H / migration 18 | 七种 `harness.*` event payload 业务形状 | 身份、阶段、条件字段、状态迁移、业务授权；窄 writer | 18 是六种 Harness stream schema 的唯一合法业务调用方 |
| Cordis 既有 validator | G2 / migration 7 | `v29_cordis.event_payload_valid` 与既有 `advance` | 既有 kind 闭集、receipt 行为、unknown kind 返回 false | 17 不修改；18 只按 H0 允许范围 replacement |
| G8-S 通用 writer | G8-S / WP2 | 通用 producer/stream 入口 | 派生并鉴权 producer；拒绝伪造身份 | 拒绝伪造 `harness_attempt` identity，不解释 Harness 业务 |

**[裁决]** 17 管 stream schema，18 管 Harness event 业务 schema。17 的 registry 定义六种投影 schema 和内部受限分派能力；18 的窄 writer 是这些 schema 的业务调用方。17 不需要修改冻结 G2 validator 来提前认可尚未生效的 Harness 业务事件；18 在未安装、未通过业务验证前，17 不得允许普通调用者直接发布 Harness fact。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:1709-1740`、`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:1956-2013`、`docs/plans/v29-g8-durable-run-streams-deep-plan-2026-12-26.md:283-301`。

### 4.2 schema_id 与 validator_version

**[裁决]** 六种 stream kind 各自绑定一个 schema_id，均为 version 1：`v29-harness-prepared-v1`、`v29-harness-dispatched-v1`、`v29-harness-settled-v1`、`v29-harness-unknown-v1`、`v29-harness-inverse-v1`、`v29-harness-teardown-v1`。七种 event kind 中，`inverse_started`/`inverse_done` 共用 `v29-harness-inverse-v1`，`torn_down` 使用 `v29-harness-teardown-v1`。registry 的 `validator_version` 字段当前均为 1；未来版本升级必须 additive，不得重解释既有行。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:1709-1740`。

**[事实]** 当前冻结的 `event_payload_valid` 是封闭 kind 集，未包含任何 `harness.*` kind；未知 kind 落到 `ELSE false`。依据：`v29/cordis/schema_v2.sql:852-952`。

### 4.3 Validator replacement 与 legacy 注入

**[裁决]** migration 18 允许且仅允许以下 validator 变化：以 `CREATE OR REPLACE` 替换 `v29_cordis.event_payload_valid(text,jsonb) → boolean`，保留既有所有 kind 语义和 `receipt` 行为，保持未知 kind `ELSE false`，新增且仅新增七种 Harness event 的严密形状校验。17 不得修改该函数；17 的 stream schema 校验与 18 的业务校验是两层，不是二选一。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:2080-2121`。

**[待验证]** H1 必须证明 replacement 不会让 legacy `advance` 路径接受调用方构造的 Harness event。若存在绕过窄 writer 的路径，立即停止 H1，不得继续扩大 validator 接受面。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:2105-2121`。

**[待验证]** H1 必须核验 owner、REVOKE、EXECUTE、`search_path` 和 SECURITY DEFINER 实际归属；PUBLIC 无 EXECUTE，loader/readonly/guest 不因新增入口获得 Harness append 权，调用者不获得 events/stream/effect/debt 表直接写权限。若无法闭合，提交权限前置需求，不隐式扩大 grant。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:2123-2197`。

### 4.4 Payload 与 digest 约束

**[裁决]** Harness event payload 使用 Cordis canonical JSON，不使用 CBOR；所有事件禁止未知字段，可选字段缺失与显式 null 不等价，v1 不接受 null；所有 event 摘要 canonical JSON UTF-8 长度 ≤65,536 B；不保存业务 input/output 原始 bytes、完整 snapshot、token、secret、raw error detail；`payload_digest` 由写者重算，不接受调用者提交的可信 digest。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:1173-1220`。

## 5. Producer identity、stream_id 与 producer_seq

### 5.1 冻结身份

| 字段 | 冻结值/规则 |
|---|---|
| `stream_id` | `control:<run_id>` |
| `producer_id` | `harness:<harness_attempt_id>` |
| `identity_kind` | `harness_attempt` |
| `identity_id` | 该 attempt 的 UUID 文本 |
| `producer_seq` | 当前 producer 已接受的可投影事件数 + 1，从 1 开始 |

**[裁决]** `retention_class` 不属于上述身份冻结范围：其字段归属属于 stream descriptor，但具体取值是 WP0-08 前置项，当前 `INCOMPLETE`，见第 9 章；在确认前不得启用 retention 删除，也不得将该条款标记为 `FROZEN`。

**[裁决]** 所有身份均由 Host 从受控 authority 上下文派生；guest、客户端 DTO 和业务 output 均不得指定 producer 或 stream identity。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:1742-1760`。

**[裁决]** 无 run 的合法 lifecycle 操作：允许写 Cordis events；不创建虚构 run；不创建 stream entry 或 producer 水位；不进入 run cursor。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:1742-1760`、`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:1843-1922`。

### 5.2 producer_seq 与 entity_seq 独立

**[事实]** `entity_seq` 表示当前 attempt 的全部权威事件位置；`producer_seq` 表示当前 producer 的可投影控制事件位置。H0 计划明确不冻结二者恒等。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:1762-1779`。

| 场景 | entity_seq 示例 | producer_seq 示例 | 说明 |
|---|---|---|---|
| 正常 dispatch | prepared=1, dispatched=2, settled=3 | 1, 2, 3 | 无排除项时数值可以相同，但不是合同恒等 |
| unknown 后迟到审计 | prepared=1, dispatched=2, unknown=3, settled(audit_only)=4 | 1, 2, 3 | audit-only 不推进 producer |
| sealed 后受控审计 | 已有 sealed 水位；新 audit event 有更大 entity_seq | 保持原水位 | audit-only 不创建新 entry |
| 无 run lifecycle | events 有 entity_seq | 不适用 | 不创建 producer |
| observe | 不创建 attempt event | 不适用 | 不进入 stream |

**[裁决]** 明确排除项不推进 producer 水位：`audit_only=true`、sealed stream 后仅允许审计的事实、无 run 的 attempt、未形成合法 Harness 事件的 observe。**[推断]** 将二者强制绑定会让 events-only 审计与 producer 连续性发生矛盾，也会使未来合法非投影事件形成虚假 gap。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:1762-1779`。

## 6. Dedupe、gap、retry 与 new attempt

### 6.1 去重键与判定

**[裁决]** G8-S 去重键为 `(run_id, stream_id, producer_id, producer_seq)`。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:1781-1807`。

| 情况 | 处理 |
|---|---|
| 相同 key、相同冻结身份与 payload digest | 返回既有 entry，零新写 |
| 相同 key、不同 digest 或不同 source event 绑定 | `producer_payload_conflict` |
| 下一合法 seq | 接受 |
| 超过下一 seq | gap，拒绝 |
| 已过期且无法证明原 entry | 显式 expired/无法恢复，不创建新 identity |
| ACK loss | 使用原 producer、原 seq 重读 |
| 新授权 attempt | 新 UUID、新 producer，seq 从 1 开始 |

**[裁决]** 上述所有非 committed 情况不得消耗新的 event allocator 序号，不得推进 producer 水位。相同 seq 的 exact replay 返回既有 entry，不产生新 offset；gap 拒绝且不预占 offset。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:1781-1807`、`docs/plans/v29-hatchet-streaming-research-2026-12-26.md:107-143`。

### 6.2 ACK loss 与过期

**[裁决]** ACK loss 时只使用原 producer、原 seq 重读；不重新执行 guest/process，不生成新 identity，不自动重发 `send_uncertain`。这与 t2 的“ack recovery 不等于外部重试”结论一致：claim unknown 先 reread record，settle unknown 的一次 re-presentment 不调用 executor，第二次 unknown 即失败。依据：`docs/reviews/v29-cordis-harness-research/t2-dispatch-seam.md:109-112`、`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:1395-1464`。

**[裁决]** producer 去重状态必须覆盖允许的 replay 窗口。若去重证据已过期且无法证明原 entry，必须显式返回 expired/无法恢复，不能创建新 identity 或新 seq 空间。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:1781-1807`、`docs/plans/v29-g8-durable-run-streams-deep-plan-2026-12-26.md:302-318`。

### 6.3 New attempt

**[裁决]** 新授权 attempt 必须满足：新 UUID、新 `producer_id`、`producer_seq` 从 1 开始、引用 `supersedes_attempt_id`、满足独立授权条件。V25 物理重试还必须满足其原有 durable new-attempt policy；`send_uncertain` 不允许触发自动新 attempt；并发相同业务授权只能产生一个 attempt identity。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:1781-1807`、`docs/reviews/v29-cordis-harness-research/t2-dispatch-seam.md:141-143`、`docs/plans/v29-g8-durable-run-streams-deep-plan-2026-12-26.md:676-722`。

### 6.4 Disposition 与错误分类

**[裁决]** Harness append 的逻辑 disposition 闭集为 `committed / replay / conflict / stale / refused / unknown`，与 Guest disposition、V25 四标签相互独立。`producer_payload_conflict` 是 stream/producer 层的冲突分类；普通 append 的 exact replay、conflict、stale、refused 不得消耗 allocator 序号或推进 producer。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:1395-1464`、`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:1781-1807`。

## 7. 单 allocator、事务组合与锁序

### 7.1 单 allocator 事实

**[事实]** `v29_cordis.event_allocator` 是单行权威，写事务必须 `UPDATE ... FOR UPDATE` 并持锁到 COMMIT，使分配顺序等于提交顺序；`events.global_seq` 有唯一约束；`v29_cordis.allocate_event_global_seq(bytea)` 仍是 reference stub，不能假设可直接调用。依据：`v29/cordis/schema_v1.sql:73-82`、`v29/cordis/schema_v1.sql:563-589`、`v29/cordis/schema_v1.sql:1042-1056`。

**[裁决]** 不新增 stream offset authority，不为 entry 再分配第二个 `global_seq`，不在 Python 中缓存将来的 offset，不用 G1 未实现的 allocator stub 假装已有 API。entry 的 `global_seq` 来自同一 allocator，并与 event 同事务写入。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:1809-1841`、`docs/plans/v29-g8-durable-run-streams-deep-plan-2026-12-26.md:676-722`。

### 7.2 正常 append 的逻辑顺序

**[裁决]** HA 冻结以下逻辑顺序（不是现有全部 writer 已无环的证明）：

1. 认证、输入及业务闭集检查。
2. 按统一权威锁纪律取得对应 run 锁。
3. 取得需要的 effect、episode、contribution 等业务锁并重验。
4. 查询已存在语义槽和精确 replay。
5. 检查 run terminal 与 stream sealed 状态。
6. 在同一事务内校验 producer identity 与 `next_seq`。
7. 仅对真正的新事实推进 producer CAS。
8. 通过现有 Cordis allocator 取得一个 `global_seq`。
9. 写入 authoritative Harness event。
10. G8-S 使用相同 `global_seq` 创建对应 entry。
11. 提交相关业务事实。
12. 提交后允许 best-effort wake。

**[裁决] Advisory-first（2026-12-27 G0-01 补正）：** G5H append writer 必须在取得任何行锁（run/effect/episode/contribution/producer/allocator）之前先取得 `pg_advisory_xact_lock(24,1)`；legacy `advance` 在 `lock_closure` 之前预锁 `effects` 的反序（`v29/cordis/schema_v2.sql:338,1910` 对 `:1509-1545`）由该 advisory 中和，G5H 不得依赖行锁顺序复制该反序。G8-S terminal trigger **不得**在已持 run 锁后再取该 advisory（触发点 `v29/runtime/schema_v1.sql:1033` 在不持 advisory 时持 run 锁，后取会成环）；seal 必须发生在同一事务最后一条 event+entry 之后，STR-24/P-04 的 seal-before-entry 集成点由 H1 机器测试验证。依据：`v29/cordis/schema_v2.sql:278,338,1509-1545,6162,6331-6345`、`v29/runtime/schema_v1.sql:983,1033-1038`。

**[裁决]** 不允许：在 producer 去重之前预留 Harness 的 `global_seq`；在 Python 中缓存将来的 offset；先提交 event，再依赖异步任务补 control entry；为 entry 再分配一个 `global_seq`；在持锁期间进行外部 IO；使用 G1 未实现的 allocator stub 假装已有可用 API。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:1809-1841`。

[裁决] gateway 幂等边界（H2a-04b）：同一 `(harness_attempt_id, expected_entity_seq)` 的重复 dispatch 由 gateway 的注入式 `slot_lookup/slot_store/replay_result` 处理；同 `request_digest` 不重复调用 invoker，异 digest → `event_conflict`。gateway 不写 SQL；跨进程幂等仍由 18 的 exact replay 负责，二者不得互相冒充。

### 7.3 锁图与事务边界

**[待验证]** WP0 必须对 G2 `advance`、G4 barrier、G4R readiness/debt、G8-S terminal trigger 和 G5H writer 的完整锁图进行交叉审计。若既有 writer 需要在取得 allocator 锁后再等待尚未持有的 producer/run 锁，应在 WP0 停止并调整事务组合，不得将死锁风险推迟至 closeout。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:1809-1841`。

**[裁决]** S1 的 prepare 与 execute/finalize 使用两个持久化边界；G5 receipt、业务 settlement、episode CAS、terminal event 不得在相互无证明关联的提交中分裂；S3 的外部执行必须保持独立事务边界，不能在打开 PG 事务期间进行外部 IO。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:1466-1546`。

**[裁决]** allocator/entry/event 任一步失败时全事务 rollback；不得保留半份投影。ACK loss 只重读，不重新执行 guest/process。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:1466-1546`。

## 8. Terminal 判定、seal 与 events-only audit

### 8.1 Terminal 集合

**[事实]** 当前 `RuntimeWorker.TERMINAL_STATUSES` 为 `terminal_success`、`terminal_failure`、`terminal_cancelled`、`terminal_blocked`。依据：`v29/runtime/worker.py:46-48`。

**[裁决]** HA 将以上四项冻结为本次联合接口的 run terminal 集合。以下均不自动 seal：Harness attempt `unknown`、run `blocked_unknown`、pending cleanup、待确认 cancel、waiting interaction、compensating、单个 tool/listener 已结算、guest 返回 `refused` 或 `error`。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:1843-1874`。

### 8.2 Seal 语义

**[裁决]** G8-S 的 `run_stream_closed` marker 由 migration 17 的 G8-S writer 和 validator 独占；在 run 首次进入已确认 terminal 集合时提交；同一 stream incarnation 只生成一次；`terminal_global_seq` 是该 incarnation 的最终 stream 高水位；不新增或修改现有六阶段 barrier。后续 Cordis events 可以具有更大的 `global_seq`，但不因此变成 stream entry。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:1843-1874`。

**[裁决]** seal 只由 run terminal 触发；Harness attempt 的 `unknown` 不是 run terminal，不触发 seal；run `blocked_unknown` 也不触发 seal。若 run 尚无 stream incarnation，不得为 seal 创建虚构 entry/stream；seal 只作用于既有 stream 状态。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:1843-1874`、`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:1924-1954`。

**[裁决]** terminal marker 使用同一 allocator 取得一个 `global_seq`；它不重新解释既有六阶段 barrier，也不改变 barrier witness。terminal 事务与 append 通过同一 run 行锁串行化。依据：`docs/plans/v29-g8-durable-run-streams-deep-plan-2026-12-26.md:350-370`、`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:1843-1874`。

### 8.3 Sealed stream 与 late audit 的冲突裁决

**[裁决]** 正式裁决：**正常 append 继续拒绝；受控 late audit 只写 events。** 依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:1876-1922`。

| 场景 | Cordis event | stream entry | producer 水位 | effect/debt |
|---|---|---|---|---|
| 正常 append，run 开放 | 新事件 | 新 entry | 推进 | 按 authority 正常处理 |
| exact replay | 返回旧事件 | 返回已有 entry | 不变 | 不变 |
| seal 后普通新 append | 拒绝 | 无 | 不变 | 不变 |
| seal 后历史 attempt 的可信迟到 completion | 允许受控审计事件 | 无 | 不变 | 不覆盖既有结局 |
| 未 seal 的 unknown 迟到可信 completion | 允许受控审计事件 | 无 | 不变 | 不覆盖 unknown |
| 伪造 late 或无历史绑定 | 拒绝 | 无 | 不变 | 不变 |
| 无 run 的合法 closing 事实 | 允许 | 无 | 不适用 | 由 lifecycle writer 处理 |

**[裁决]** 即使 stream 尚未 seal，`audit_only=true` 也走 events-only，避免让展示流将 unknown 误读为恢复成功。受控审计事件可以具有比 marker 更大的 `global_seq`，但不得改变 marker 与 stream incarnation，不得写 entry，不得推进 producer。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:1328-1357`、`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:1876-1922`。

#### 受控审计路径的条件

**[裁决]** 受控审计必须同时满足：

1. 存在该 attempt 的 prepared 事实。
2. 存在能够证明历史授权的 binding。
3. 存在已经确定的原始业务结局，或能从独立 Cordis/V25 authority 核验其历史终态。
4. 新 evidence 与该历史 attempt 精确关联。
5. 当前调用者具有历史审计追加权限。
6. 没有冲突的既有 late-audit 槽位。
7. 写入不会改变已发布 outcome、pin、snapshot、readiness、successor 或 seal。

**[裁决]** 禁止将过期的普通 worker token 当成 late-audit 权限。若原 settling transaction 根本未完成，且现有 authority 无法证明其历史结局，则不能仅凭迟到回复伪造 `settled`，必须进入 recovery/debt 路径。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:1876-1922`。

#### 两种并发顺序

**[裁决] Append 先取得 run 锁：** 完成 event + entry；terminal writer 等待；terminal marker 随后提交；marker 的 stream 高水位覆盖此前 entry。

**[裁决] Terminal 先取得 run 锁：** 提交 closed marker 与最终水位；普通 append 看到 closed 后拒绝，零写；只有独立满足审计条件的请求，才可通过受控 events-only 路径获得新的 Cordis 序号；此序号可以大于 marker，但不得改变 marker 与 stream incarnation。

**[裁决]** 在同一业务事务中既产生最后一个可投影 Harness 结局又导致 run terminal 时，必须先完成该结局的正常 event+entry，再执行 terminal seal。若已有 terminal trigger 调用顺序使这一点无法证明，WP0/H1 必须停止并重新裁决集成点。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:1876-1922`。

## 9. Cursor、historical run、retention 与权限

### 9.1 Cursor 边界

**[裁决]** G8-S cursor 为 `v29-stream-cursor/v1`，位置字段为 `after_global_seq`；G5H 不另建 cursor。G4 session v1 保持 `after_event_seq`，不得与 stream cursor 混用。G8-S 草案的 cursor 字段包括 `v`、`principal_id`、`session_id`、`run_id`、`binding_generation`、`stream_id`、`incarnation_id`、`after_global_seq`；principal 从认证解析，不能由 cursor 自报。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:1924-1954`、`docs/plans/v29-g8-durable-run-streams-deep-plan-2026-12-26.md:319-349`。

### 9.2 Historical run 与 terminal

**[裁决]** 历史 run 按 stream 固化身份授权，不跟随 successor；`run_stream_state` 记录 principal/session/binding 授权，不依赖 `session_bindings.current_run_id`；successor 后旧 run cursor 仍只读旧 run 的 stream。cursor 身份不匹配返回 `redirected/cursor_stale`。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:1924-1954`、`docs/plans/v29-g8-durable-run-streams-deep-plan-2026-12-26.md:319-349`。

**[裁决]** reader 追平 `terminal_global_seq` 后结束，不额外推进；late audit 不从 sealed stream 返回，必须走单独授权的 event/audit 读面；过期返回 `cursor_expired + window_start` 或明确 gap；不重新执行以补数据；空页只能推进到同快照 watermark；不使用时间戳作为 cursor。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:1924-1954`、`docs/plans/v29-hatchet-streaming-research-2026-12-26.md:144-159`。

### 9.3 Retention（WP0 前置，INCOMPLETE）

**[事实]** 现有 `docs/designs/v29-retention-restore.md` 列出 R1 authority、R2 immutable bytes、R3 observation JSONL、R4 projections、R5 secrets 五类；但该文件状态仍是 G0 冻结候选、尚未成为只读合同，且没有给出 Harness control event 到具体 class ID、最短保留窗口和恢复引用规则的逐类映射。依据：`docs/designs/v29-retention-restore.md:1-8`、`docs/designs/v29-retention-restore.md:55-59`。

**[待验证]** retention class 未确认。必须把 WP0-08 作为联合接口的前置项：按正式 retention 文档确定真实 class ID、最短保留窗口及恢复引用规则。无法确认时，禁止启用 Harness stream retention 删除；联合 retention 条款不得标记为 FROZEN。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:1948-1952`、`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:2455-2464`。

**[待验证]** Harness 控制事件采用以下约束，但在 retention class 确认前不冻结：使用 G8-S 与权威 control event 对应的同一获准 retention class；不为 Harness 单独建立第六种 retention authority；去重证据必须覆盖全部允许的 replay 窗口；业务债务未解决或存在恢复依赖时，不得因 stream 展示过期删除必要的权威事实；payload 只承载摘要，大字节使用既有获准 immutable reference，不使用 G5 artifact CAS 冒充通用存储；G8-S 草案默认 7 天仅作为展示 retention 目标，不能直接升级成 Harness 权威事件的删除策略。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:1924-1954`、`docs/plans/v29-g8-durable-run-streams-deep-plan-2026-12-26.md:927-943`。

### 9.4 权限与读面

**[裁决]** reader 必须使用已认证 principal；historical audit 追加权限与普通 worker 权限分开；guest 不信任；late audit 的读面与 sealed stream 的读面分开；不提供任意 guest SQL；reader 不得因读 stream 获得写权限。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:1876-1922`、`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:1924-1954`。

**[待验证]** 17 的 ACL、角色继承、EXECUTE 授权、PUBLIC revoke、loader/readonly/guest 无直接 DML 的完整证据由 WP1-09/H1 提供；在证据出现前，不宣称权限闭环。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:1956-2013`、`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:2166-2197`。

## 10. Migration 17/18/19 协调及 profile 闭包

### 10.1 当前基线

**[事实]** 当前 catalog 最大版本 16，unknown probe 17，`g5` profile 为 `1–5, 7–16`，版本 6 保持 deferred；G5 的 17/18 尚未注册。依据：`v29/migrations.py:167-185`、`v29/migrations.py:213-233`、`v29/migrations.py:6802-6812`、`docs/reviews/v29-cordis-harness-research/t4-write-migration-surface.md:12-35`。

### 10.2 时间点与 unknown probe

| 时间点 | catalog max | 真正未注册的 unknown probe | 可用 profile |
|---|---:|---:|---|
| 当前基线 | 16 | 17 | 既有 g1–g5 |
| G8-S WP1 注册完成后 | 17 | 18 | 既有 profile + g8s |
| G5H H1 注册完成后 | 18 | 19 | 既有 profile + g8s + g5h |
| G5H H3 注册 19 后 | 19 | 20 | 既有 profile + g8s + g5h（到 19） |
| G5H H4 注册 20 后 | 20 | 21 | 既有 profile + g8s + g5h（到 20） |
| G5H WP2 注册 21 后 | 21 | 22 | 既有 profile + g8s + g5h（到 21） |

**[裁决]** 19 是最终联合基线上的 unknown probe，不是预先注册的空 migration；若未来真实注册 19，probe 再随 catalog max+1 前移。H0 不修改当前 probe 17；6 始终 deferred，不可作为替代编号；不允许抢占、覆盖或重新解释已发布的 17/18。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:2017-2033`。

### 10.3 Step 与 profile 目标

| 项目 | 值 |
|---|---|
| Step 17 | `0017_cordis_durable_run_streams` |
| Step 17 domain | `cordis` |
| Step 17 SQL | `v29/cordis/schema_v3_streams.sql`（G8-S 草案目标） |
| Step 17 depends_on | `(7, 9, 13)` |
| Step 18 | `0018_cordis_harness_attempts` |
| Step 18 domain | `cordis` |
| Step 18 SQL | `schema_v4_harness.sql` |
| Step 18 depends_on | `(7, 12, 13, 16, 17)` |
| Step 18 sparse / deferred / g1_required | `true / false / false` |

| Profile | 精确 required/allowed |
|---|---|
| `g5` | `1–5, 7–16` |
| `g8s` | `1–5, 7–17` |
| `g5h` | `1–5, 7–21` |

**[裁决]** 17 必须能独立安装，不依赖尚不存在的 18；18 显式依赖 17；两者不得形成循环依赖。既有 G1、G2、G3、G4 及其版本化 profile 保持原集合，不能把 H1 的新增版本反向加入 G5。H1 的实施前置是 WP0 联合合同闭合、17 的 SQL 契约和 profile 稳定安装；不要求等待 G8-S WP7。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:2035-2078`、`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:1956-2013`。

### 10.3.1 H1 实际落地函数

| Step | 函数 | 说明 |
|---|---|---|
| 17 | `run_stream_closed_payload_valid`、`run_stream_is_sealed`、`seal_run_stream`、`run_stream_append`、`run_stream_project_entry` | 5 个；`project_entry` 只投影已存在 `global_seq`，不分配、不写 event |
| 18 | `event_payload_valid`（replacement）、`harness_event_append`、`harness_attempt_fold` | 3 个；`fold` 只读 |

依据：`v29/cordis/stream_ddl_manifest.json`、`v29/cordis/harness_ddl_manifest.json`、commit `b7b138b6`。

### 10.4 Validator replacement、guard 与共享文件

**[裁决]** 18 的 `CREATE OR REPLACE event_payload_valid` 必须保留既有所有 kind 语义、receipt 行为、未知 kind `ELSE false`，并只新增七种 Harness event；必须验证不会让 legacy `advance` 接受调用方构造的 Harness event。18 需要专属 `v29/cordis/harness_ddl_manifest.json`，包含 schema ID、version 18、step name、完整 depends_on、exact SQL byte count、exact SQL SHA-256、predecessor validator 身份与 definition digest、函数 inventory、owner、固定 search_path、SECURITY DEFINER、EXECUTE grants 与 PUBLIC revoke、禁止的直接表写和未声明对象。guard 必须对 18 无条件分派，不能落入 G2 non-function exemption。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:2080-2197`。

| 共享文件 | WP1 责任 | H1 责任 |
|---|---|---|
| `v29/migrations.py` | 注册 17、g8s、guard、probe 18 | 注册 18、g5h、guard、probe 19 |
| `v29/cordis/migrations.py` | Cordis registrar 17 | Cordis registrar 18 |
| `v29/tests/test_contracts.py` | current/probe 更新至 17/18 | 更新至 18/19 |
| `v29/tests/test_g5_registry.py` | 17 真实、18 未注册 | 18 真实、19 未注册 |
| `v29/tests/test_g5_executor_registry.py` | 静态/live probe 协调 | 同步至 19 |
| `v29/tests/test_g3_registry_catalog.py` | 验证无错误 unknown token | 复验，必要改动须另获路径许可 |
| `v29/README.md` | g8s 入口与历史边界 | g5h 入口与历史边界 |

**[裁决]** WP1 与 H1 不得同时编辑上述共享文件；17/18 的注册必须串行。H0 的 HA 不注册任何 migration；后续路径登记与 §13.4 裁决由 H1 负责。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:2199-2225`、`docs/reviews/v29-cordis-harness-research/t4-write-migration-surface.md:136-148`。

## 11. WP0/WP1/WP2 同步条款

**[裁决]** 以下三张表是 HA 对 G8-S 当前草稿的规范性修订要求；H0 不修改未跟踪的 G8-S deep plan 文件。每行都必须由 G8-S WP0/WP1/WP2 明确接受，否则联合合同不得视为闭合。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:1956-2013`。

### 11.1 WP0 — Contract freeze

| ID | 当前缺口/冲突 | 必须同步的结论 |
|---|---|---|
| WP0-01 | 只协调 G7 的 17/18 | 同时协调 G5H，冻结 G8-S=17、G5H=18 |
| WP0-02 | producer identity 不含 Harness | 加入 `harness_attempt` |
| WP0-03 | 未定义 Harness `stream_id` | `control:<run_id>` |
| WP0-04 | 未定义七阶段与六 kind 映射 | 采用 HA registry 表 |
| WP0-05 | 未区分 event 与 entry 的 terminal 拒绝 | 正常 append 拒绝，授权 late audit events-only |
| WP0-06 | 未闭合 validator 所有权 | 17 管 stream schema；18 管 Harness event 业务 schema |
| WP0-07 | 未证明 mixed writer 锁图 | 联合审计 run、effect、producer、allocator、barrier |
| WP0-08 | retention 未逐类映射 | 明确 control class、重放窗口、未决债务保留 |
| WP0-09 | terminal 集合未明确 | 与现有四个 run terminal 状态一致 |
| WP0-10 | 未定义无 run lifecycle | events-only，不伪造 stream |
| WP0-11 | 未定义 feature disabled 行为 | 不启动要求 stream 的新 run-scoped Harness attempt |
| WP0-12 | §13.4 无 G5H/G8-S 联合路径 | 分别登记并走正式路径裁决 |

### 11.2 WP1 — Migration 17

| ID | 当前缺口/风险 | 必须同步的结论 |
|---|---|---|
| WP1-01 | G8-S WP1 只在 g8s 验收，未证明 17 可脱离 18 独立安装 | 17 先落地，独立安装时不依赖尚不存在的 18 |
| WP1-02 | G1 `allocate_event_global_seq` 仍是 stub，Harness 内部能力未具体化 | 提供所有必需的受控内部 append/CAS/allocator/entry 能力 |
| WP1-03 | 未冻结 seal 判定与 marker validator 归属 | 提供 sealed 状态判定与 `run_stream_closed` marker validator |
| WP1-04 | G8-S 通用 registry 未区分来源 event kind 与展示 stream kind | 能将来源 event kind 与展示 stream kind 分开映射 |
| WP1-05 | 通用 stream kind registry 可能让普通调用者提前发布 Harness fact | 可注册 HA 六种 stream schema；在 18 未安装、未通过业务验证前不可由普通调用者直接发布 Harness fact |
| WP1-06 | G8-S 通用入口未明确拒绝伪造 `harness_attempt` identity | G8-S 通用入口拒绝伪造 `harness_attempt` identity |
| WP1-07 | 17/18 函数依赖方向未定义 | 不静态依赖 migration 18 内的函数，不产生循环依赖 |
| WP1-08 | 当前 unknown probe 为 17；G8-S WP1 要求迁到 18 | 只在真实注册 17 后迁移 unknown probe 至 18 |
| WP1-09 | G8-S manifest/guard 目标未覆盖 G5H 联合 ACL 证据 | 17 自有 manifest、guard、完整 profile 和 ACL 证据 |
| WP1-10 | G8-S 未声明 stream disabled 下既有恢复事实的解释 | stream disabled 不产生新的 stream 写入，既有恢复事实不得被错误解释为未执行 |

### WP1 执行状态（2026-12-27 G0-02）

**[事实]** migration 17 已注册并安装：`v29/cordis/schema_v3_streams.sql`（6 表 + 3 函数 + 六 kind registry）、`v29/cordis/stream_ddl_manifest.json`（guard `step_sha256=bffb4a09…`）；`g8s` profile = `1–5,7–17`；unknown probe = 18；两轮 clean PostgreSQL 18.4 accept 均通过（commit `27c93c5f`）。依据：`v29/cordis/schema_v3_streams.sql:1-228`、`v29/cordis/stream_ddl_manifest.json:1-160`、`v29/migrations.py`（G8S_REQUIRED_VERSIONS）、`v29/tests/test_stream_registry.py`。

| WP1 | 状态 | 证据 / 残留 |
|---|---|---|
| WP1-01 独立安装 | 通过 | 17 只依赖 7/9/13；`g8s` accept 未需要 18 |
| WP1-02 受控内部能力 | 部分 | 表/CAS 基础与 `seal_run_stream` 已建；append/CAS/cursor 属 WP2，未实现 |
| WP1-03 seal 判定与 marker validator | 通过 | `run_stream_closed_payload_valid`、`run_stream_is_sealed`、`seal_run_stream` |
| WP1-04 来源 kind 与展示 kind 分离 | 通过 | `run_stream_event_kinds` 六行 registry |
| WP1-05 18 前普通调用者不可发布 Harness fact | 通过 | 六表 owner `v29_cordis_executor`；runtime/readonly 仅 SELECT；无 stream DML |
| WP1-06 拒绝伪造 `harness_attempt` | 待 WP2 | 需要 append 入口实现后才能验证 |
| WP1-07 不静态依赖 18 | 通过 | 17 SQL 不引用 `harness_event_append` |
| WP1-08 probe 迁移 | 通过 | 17 注册后 probe = 18（硬编码与动态 max+1） |
| WP1-09 自有 manifest/guard/ACL | 通过 | `stream_ddl_manifest.json` + `test_stream_registry` 172 cases |
| WP1-10 stream disabled 语义 | 文档 | 17 不创建 terminal trigger、不写 stream；恢复事实解释待 WP2 |

**[裁决]** P-13 的“17 实际注册、probe 迁移、两轮 accept”已闭合；18 部分仍归 H1。WP1-02/WP1-06/WP1-10 的剩余部分属 G8-S WP2，不阻塞 H1 合同，但阻塞 G5H 真实 append。

### 11.3 WP2 — Append writer

| ID | 当前缺口/风险 | 必须同步的结论 |
|---|---|---|
| WP2-01 | G8-S 通用 producer 规则未包含 Harness，guest 自报未被明确拒绝 | Host 派生 producer，guest 自报拒绝 |
| WP2-02 | G8-S 通用 replay 向量未绑定 Harness 七事件/六 kind | 同 seq 同 digest 返回旧 entry，零 offset |
| WP2-03 | G8-S 只列异 digest，未列不同原始 event identity | 同 seq 异 digest、不同原始 event identity 拒绝 |
| WP2-04 | G8-S 跳号拒绝未绑定 Harness producer 不预占 | 跳号拒绝，不能预占 offset |
| WP2-05 | G8-S 多 producer gate 不含 `harness_attempt` 生产者 | 多 producer 独立连续 |
| WP2-06 | G8-S event+entry 原子性未在 18 writer 组合中验证 | 单次 event+entry 原子提交与回滚 |
| WP2-07 | G8-S terminal-first 拒绝未区分普通 append 与受控 audit | terminal-first 拒绝普通 append |
| WP2-08 | G8-S append-first 后 seal 覆盖未绑定 Harness entry | append-first 后 seal 覆盖该 entry |
| WP2-09 | G8-S 未定义 sealed 后受控 late audit 的 stream 行为 | sealed 后受控 late audit 零 stream 写入 |
| WP2-10 | G8-S 未定义 audit-only 对 producer_seq 的影响 | audit-only 不推进 producer_seq |
| WP2-11 | G8-S 未声明 Harness sealed stream 与 G4 session cursor 边界 | G4 session cursor 不变，stream reader 不越过 terminal |
| WP2-12 | G8-S 并发授权向量未覆盖 Harness attempt identity | 并发相同业务授权只产生一个 attempt identity |

**[裁决]** 其中需要 migration 18 的跨阶段向量由 G8-S WP2 预登记，并由 H1 在联合 profile 中完成；WP2 不得在只有 17 的环境中声称这些跨阶段向量已通过。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:1956-2013`、`docs/plans/v29-g8-durable-run-streams-deep-plan-2026-12-26.md:676-722`。

## 12. 联合正负例与消费者责任

### 12.1 联合正例

| ID | 场景 | 预期 |
|---|---|---|
| HA-P-01 | 正常 dispatch：prepared → dispatched → settled | 三条 event/entry；producer_seq 1,2,3；global_seq 递增；每次一个 allocator 序号 |
| HA-P-02 | 正常 inverse：prepared → inverse_started → inverse_done | prepared 为 `harness.prepared`；inverse_started/inverse_done 两条 entry 均为 `harness.inverse`；来源 event kind 区分 started/done；phase 仅展示 |
| HA-P-03 | 正常 teardown：prepared → dispatched → torn_down | prepared 为 `harness.prepared`；dispatched 为 `harness.dispatched`；torn_down entry 为 `harness.teardown`；来源固定 `harness.torn_down` |
| HA-P-04 | exact replay：同 key、同 digest、同源事件 | 返回旧 entry；零新写、零新 offset、producer 不变 |
| HA-P-05 | ACK loss：提交结果不可见 | 用原 producer、原 seq 重读；不重发、不建新 identity |
| HA-P-06 | 新授权 attempt | 新 UUID、新 producer、seq 从 1；`supersedes_attempt_id`；独立授权 |
| HA-P-07 | 未 seal 时 `audit_only=true` | events-only；不写 entry、不推进 producer |
| HA-P-08 | append-first 后 run terminal | entry 先提交；marker 后提交；marker 高水位覆盖 entry |
| HA-P-09 | terminal-first 后普通 append | 看到 closed 后拒绝；零写 |
| HA-P-10 | seal 后受控 late audit | events-only；global_seq 可大于 marker；无 entry、producer 不变 |
| HA-P-11 | 无 run lifecycle closing 事实 | events-only；无虚构 run/entry/producer/cursor |
| HA-P-12 | 历史 run cursor 读取 | 用 `after_global_seq`；只读旧 run；不跟随 successor；追平 terminal 后结束 |
| HA-P-13 | 17 独立安装后 18 安装 | 17 后 probe=18；18 后 probe=19；g5h 含完整 g8s |

### 12.2 联合负例

| ID | 场景 | 预期 |
|---|---|---|
| HA-N-01 | guest 自报 `producer_id`/`stream_id` | 拒绝；身份只能 Host 派生 |
| HA-N-02 | 同 seq 异 digest 或不同源事件绑定 | `producer_payload_conflict`/conflict；不推进 producer |
| HA-N-03 | 跳号（超过 next_seq） | gap 拒绝；不消耗 allocator 序号 |
| HA-N-04 | attempt `unknown`/run `blocked_unknown` 触发 seal | 拒绝；不是 run terminal |
| HA-N-05 | sealed 后普通 append 写 entry | 拒绝；零写 |
| HA-N-06 | sealed 后受控 audit 写 entry 或推进 producer | 拒绝；只能 events-only |
| HA-N-07 | audit 覆盖 unknown/既有 outcome，或创建第二份 settlement | 拒绝；late audit 只更新审计注释 |
| HA-N-08 | 无 run 时伪造 run/stream entry | 拒绝；events-only |
| HA-N-09 | 第二 allocator、预占 global_seq、entry 另分配 global_seq | 拒绝；单一 allocator |
| HA-N-10 | event 已提交但 entry 未提交（或反向） | 全事务 rollback；不得半份投影 |
| HA-N-11 | legacy `advance` 注入 Harness event | 拒绝；否则 H1 STOP |
| HA-N-12 | 混用 G4 session `after_event_seq` 与 stream `after_global_seq` | 拒绝；两个读面分离 |
| HA-N-13 | 未确认 retention class 就删除 Harness stream | 禁止；retention 保持 INCOMPLETE |
| HA-N-14 | 17 已注册但仍把 17 当 unknown probe | fail-closed；probe 必须迁到 18 |
| HA-N-15 | 17/18 并行编辑共享文件或版本已被占用 | STOP；重新读取 catalog 并串行分配 |

### 12.3 消费者责任

| 消费者 | 必须遵守 | 不得做 |
|---|---|---|
| G5H/H1 | 七事件业务语义、业务 validator、窄 writer、18 guard/profile/ACL、跨阶段向量 | 不直接写 stream 表；不新增 allocator；不把 audit-only 投影成 entry |
| G8-S/WP1–WP5 | 六 stream schema registry、producer CAS、entry、cursor、seal、retention 实现（class 待 WP0）与联合负例 | 不重新解释 Harness settlement；不绕过 18 业务校验 |
| G2/G4 | 既有 events、allocator、barrier 和 session v1 保持不变 | 不新增第七 barrier stage；不改 v1 信封 |
| H2/H3/H4 | Host 派生身份；S1/S3/S4 执行边界；不持事务外部 IO | 不让 guest 自报 identity；不自动重发 `send_uncertain` |
| Reader/BFF | `after_global_seq`；principal 认证；terminal 后停止；late audit 走独立读面 | 不把 sealed stream 当审计日志；不因缺数据重新执行 |
| Operator | 检查 retention/debt/restore/ACL 状态 | 不把展示 7 天当权威删除策略；不把缺行判 not-sent |

**[事实]** 上述正负例是未来 H1/H2/H3/G8-S 的机器验证输入，不是本次已执行结果；当前所有新 machine status 均为 `PENDING`。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:3402-3448`、`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:3449-3495`。

## 13. 尚待 WP0 验证的项目及 STOP 条件

### 13.1 WP0 尚待验证项目

| ID | 待验证项 | Owner | 当前缺口 | 不闭合的后果 |
|---|---|---|---|---|
| P-01 | retention class 逐类映射、最短窗口、恢复引用 | WP0 | WP0 审计：R1–R5 无数字窗口/逐类映射/逐类恢复引用；文档仍为 G0 候选（见 ## WP0 闭合） | retention 条款保持 INCOMPLETE；禁止删除 |
| P-02 | mixed writer 锁图无死锁环 | WP0 | WP0 联合审计：legacy advance effect→run 反序、G5H 无 advisory-first 可达死锁环（见 ## WP0 闭合 STOP） | 不能冻结 append/seal 锁序；停止实施 |
| P-03 | validator 归属与 legacy 注入拒绝 | WP0/H1 | WP0 静态判定：无 legacy advance 可达注入路径；H1 机器证明 PENDING（见 ## WP0 闭合） | H1 发现绕过立即停止；不得扩大 validator |
| P-04 | terminal trigger 与六阶段 barrier 原子性 | WP0/H1 | trigger 尚未实现；不能破坏 barrier witness | 停止 seal 集成 |
| P-05 | 17 独立安装、18 无循环依赖 | WP1/H1 | 17 的 SQL 合同尚未落地 | 停止注册 17/18 |
| P-06 | late audit 历史绑定与权限 | H1/H3 | 历史证据/绑定/审计权限未闭合 | 不得启用 late audit |
| P-07 | historical run cursor 授权 | G8-S WP3 | 是否只支持 current run 需 WP0 明确 | 若仅 current run，必须缩窄并声明 |
| P-08 | 17+18 联合 profile 跨阶段向量 | H1 | 17-only 环境不能证明 18 业务语义 | WP2 不得声称跨阶段通过 |
| P-09 | G8-S WP0 接受 HA 修订 | WP0 | 三张同步表尚未由 G8-S WP0 明确接受 | 联合合同不闭合 |
| P-10 | feature disabled 与既有恢复事实 | WP0/WP1 | disabled 语义未写清 | 不得错误解释为未执行 |
| P-11 | producer dedupe 覆盖 replay 窗口 | WP0/WP1 | 去重过期窗口未确定 | ACK loss 可能产生新事件；STOP |
| P-12 | §13.4 联合路径登记 | H0/H1 | §13.4 尚无 G5H/G8-S 联合行 | 不得进行生产写入 |
| P-13 | 17/18 实际注册、probe 迁移、两轮 accept | WP1/H1 | 17 已注册并两轮 accept；18 未注册 | 17 可宣称已接受；18 仍待 H1 |
| P-14 | HC/HA 最终一致性 | H0-50 | 写作时未取得已完成 HC 输入；event 模型待交叉校对 | 不得宣称 H0 四文件一致 |

### 13.2 H0 必须停止完整冻结声明的情况

**[裁决]** 出现以下任一项时，将相应合同或矩阵行标记为 `INCOMPLETE`，不得把局部完成升级为全局 `H0 DOCUMENTATION FROZEN`：

- 基线与已提供证据无法对应，且无法说明偏移来源。
- 四份文档之外出现必须修改的文件才能完成当前文档任务。
- HC 与 HA 对 event、terminal 或 allocator 产生互斥定义。
- 同一字段仍有两个不同的权威来源。
- 同一个错误既被映射为 `known_not_sent` 又被映射为普通 failure。
- 事件合法转移图无法覆盖某个必须支持的 operation。
- 需要使用无法验证的伪造 claim、principal、step ID 或 producer。
- G8-S WP0 未能明确 retention class、validator 归属或必要的内部 append 接口。
- 仍有关键负例没有后续 owner 或验证路径。
- 需要修改 G0 freeze 才能继续当前实际写入。
- 发生与 H5b 并行修改同一 ledger 的不可安全合并冲突。

依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:2676-2695`。

### 13.3 后续实施必须停止的情况

**[裁决]** 出现以下任一项时立即停止，不降低门槛：

- 需要编辑任何已发布的 frozen SQL 或 manifest。
- 17/18 已被其他工作流占用。
- 无法通过同一 run 锁证明 seal 与 append 串行化。
- 需要第二套 event/offset/receipt authority。
- 无法保证普通 event 与 entry 的原子提交。
- 无法证明重复授权只产生一次新执行。
- 新增 validator 使 legacy 调用者可以注入 Harness event。
- 无法建立可信的 claim、pin、artifact 和 receipt 联合身份。
- S1 正常实现要求放宽 G5 上限或开放 host import。
- 外部执行要求持有打开的 PG 事务。
- 需要自动重发 `send_uncertain`。
- H3 snapshot CAS 或 inverse 后置条件无法与 writer 原子组合。
- 需要把未满足 H5b/H5c 条件的 MoonBit 版本当作已准入 S1 才能完成首版。
- 需要把 17/18 的未知版本 probe 改回已注册号码，或双注册/覆盖 migration。
- 需要修改 G0 freeze 或 §13.4 才能继续实施。
- 17 独立安装要求静态依赖 18，或 18 反向依赖形成循环。
- sealed 后受控 audit 写 entry、推进 producer 或覆盖既有 outcome。
- retention class 未确认却启用 Harness stream retention 删除。

依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:2676-2713`、`docs/plans/v29-g8-durable-run-streams-deep-plan-2026-12-26.md:981-1000`、`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:2227-2303`、`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:2445-2464`。

### 13.4 交接

**[裁决]** 本附录闭合的是联合接口的文档合同，不闭合 retention class、锁图、ACL、legacy 注入证明、17/18 实际注册与联合机器验证。H1 开工前必须取得 WP0 联合合同闭合、17 的 SQL 契约和 profile 稳定安装，以及 §13.4 的正式路径裁决。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:2035-2078`、`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:3449-3495`。

## 本文件状态

**[裁决]** `FROZEN` 表示本文件的文档合同冻结，不表示实现、migration、gate 或生产状态；`DOCUMENTED` 表示已记录但需 H0-50/后续阶段交叉校对；`INCOMPLETE` 表示前置项未闭合，不能用于宣称完整冻结。retention 相关条款全部为 `INCOMPLETE` 或 pending，不列为 `FROZEN`。

| 状态 | ID | 范围 |
|---|---|---|
| FROZEN | F-01 | 七 event → 六 stream kind 映射与 schema_id/validator_version 表 |
| FROZEN | F-02 | registry 所有权拆分：17 stream schema、18 Harness event 业务 schema、发布权限制 |
| FROZEN | F-03 | `stream_id=control:<run_id>`、`producer_id=harness:<attempt_id>`、`identity_kind=harness_attempt` |
| FROZEN | F-04 | `producer_seq` 独立于 `entity_seq` 及排除项 |
| FROZEN | F-05 | dedupe/replay/conflict/gap/ACK loss/new attempt 规则 |
| FROZEN | F-06 | 单 allocator、dedupe 先于 `global_seq`、event+entry 同事务、禁止持锁外部 IO |
| FROZEN | F-07 | 四个 run terminal 状态、seal 仅由 run terminal 触发、unknown/`blocked_unknown` 等不 seal |
| FROZEN | F-08 | sealed 后普通 append 拒绝、受控 audit events-only、append-first/terminal-first 两种顺序 |
| FROZEN | F-09 | cursor `after_global_seq`、历史 run 隔离、G4 session v1 不变 |
| FROZEN | F-10 | migration 17→18→19 序列与 g8s/g5h profile 闭包目标 |
| DOCUMENTED | D-01 | Status、接口所有者、冲突来源 |
| DOCUMENTED | D-02 | 与 H0/G8-S 两份上位计划的规范性差异 |
| DOCUMENTED | D-03 | WP0/WP1/WP2 同步条款三张表 |
| DOCUMENTED | D-04 | 联合正负例与消费者责任 |
| DOCUMENTED | D-05 | 尚待 WP0 验证项及 STOP 条件清单 |
| FROZEN（合同） | I-01 | retention class 映射（WP0-08）：删除保持禁用；events→R1、entries/state→R4、payload→R2 保守继承；启用删除前须 owner 冻结并提供数字窗口与恢复引用规则；STOP 见 ## WP0 闭合 |
| FROZEN（合同） | I-02 | mixed writer 锁图（WP0-07）：advisory-first 与 terminal no-advisory-after-run 已写入 §7.2；legacy effect→run 反序由 advisory 中和；STR-24/P-04 与并发机器测试由 H1 验证 |
| FROZEN | I-03 | validator/ACL 归属、legacy 注入静态判定与窄 append ACL 矩阵（WP0-06）；H1 机器证明与 WP1-09 17 ACL 证据仍 PENDING |
| INCOMPLETE | I-04 | terminal trigger 与 barrier 原子性证明（WP0/H1） |
| INCOMPLETE | I-05 | 17/18 实际注册、probe 迁移、两轮 accept（WP1/H1） |
| INCOMPLETE | I-06 | 17+18 联合 profile 跨阶段向量（WP2/H1） |
| INCOMPLETE | I-07 | HC/HA 最终交叉校对（H0-50） |
| INCOMPLETE | I-08 | §13.4 未来路径登记与 G0 路径裁决（H0/H1） |

**统计：** FROZEN 13 项；DOCUMENTED 5 项；INCOMPLETE 5 项。I-01 retention 在“删除禁用”前提下合同层 `FROZEN`，I-02 锁图在 advisory-first 规则写入后合同层 `FROZEN`，两者的机器验证（删除水位、并发锁序、STR-24/P-04）仍 PENDING；I-03 仅在 WP0-06 合同/静态判定层 `FROZEN`。本文件不构成 H0 整体 `DOCUMENTATION FROZEN` 的证明；H0 整体状态仍取决于 HC/HA/HM/HL 四文件一致性、WP0 前置项闭合与后续机器验证。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:3449-3495`、`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:2676-2713`。

## WP0 闭合

**[事实]** 本节为 V29 G5H G0-01（WP0 合同闭合）的文档审计记录：只读核对既有文档、计划与源码；不连接数据库、不执行 migration、不运行测试或 gate，不制造机器证据；所有 Machine Status 仍为 `PENDING`。本节中的 `FROZEN` 仅指 WP0 合同/静态判定层，不表示 H1 实现、catalog、ACL 机器验证或生产启用。证据标记沿用本文口径：**[事实]** 直接观察；**[裁决]** 本附录规范结论；**[推断]** 由事实推出的判断；**[待验证]** 尚未闭合项。引用别名：HA = `docs/designs/v29-g5h-g8s-interface-addendum-2026-12-27.md`；HC = `docs/designs/v29-cordis-harness-contract-2026-12-26.md`；HM = `docs/reviews/v29-g5h-conformance-matrix.md`；H0 = `docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md`；G8S = `docs/plans/v29-g8-durable-run-streams-deep-plan-2026-12-26.md`。依据：`HA:13,15`、`HM:13,33,801`、`H0:3449-3495`、`H0:2676-2713`。

### WP0-08 / I-01 — Retention class 映射（INCOMPLETE / STOP）

**[事实]** `docs/designs/v29-retention-restore.md:6` 标注状态为“G0 冻结候选；待 owner 签认；签认前不是只读合同”；`docs/reviews/v29-g0-reference-freeze.md:6` 为 `candidate / not signed`，`:35` 将该文件列为 candidate，`:84` 说明当前不能签认，`:98` 说明签认后才只读；`docs/reviews/v29-g0-conformance.md:20` 记录 retention/restore 的 decision/evidence 仍开放（restore drill 未实跑）。依据：`docs/designs/v29-retention-restore.md:6`、`docs/reviews/v29-g0-reference-freeze.md:6,35,84,98`、`docs/reviews/v29-g0-conformance.md:20`。

**[事实]** `docs/designs/v29-retention-restore.md:53-59` 的 R1–R5 表只有 class、内容与默认处置三列：R1 authority（`:55`）、R2 immutable bytes（`:56`）、R3 observation JSONL（`:57`）、R4 projections（`:58`）、R5 secrets（`:59`）。表内没有任何 class 的数字最短保留窗口；§4 没有逐类“恢复引用规则”列；恢复规则只在存储层/restore epoch/absence/vector 层给出（`docs/designs/v29-retention-restore.md:13-16,25-26,29-35,39-47,65-73,77`）。默认处置原文为：R1 不得随 projection 清理、保留至 owner 批准生命周期结束（`:55`）；R2 digest 可验证、删除前必须有 PG retention marker（`:56`）；R3 append-only、截断/压缩必须保留 digest 链与高水位证明（`:57`）；R4 可重建、可删除（`:58`）；R5 不进入 artifact/evidence/log/receipt（`:59`）。现有 SQL 仅出现精确 class 名：`v29/exec/schema_v1.sql:229` 使用 `R1 authority`/`R2 immutable bytes`/`R3 observation JSONL`；`docs/designs/v29-g0/sql/0006_wasm.sql:35,50` 使用 `R2 immutable bytes`；仓库不存在 `run_stream_*` SQL。依据：`docs/designs/v29-retention-restore.md:53-59`、`v29/exec/schema_v1.sql:229`、`docs/designs/v29-g0/sql/0006_wasm.sql:35,50`。

| 项 | class | 依据 | 最短保留窗口 | 恢复引用规则 | 状态 |
|---|---|---|---|---|---|
| 基线 R1–R5 | R1 authority / R2 immutable bytes / R3 observation JSONL / R4 projections / R5 secrets | `docs/designs/v29-retention-restore.md:53-59` | 无数字窗口；仅默认处置规则（R1 `:55`、R2 `:56`、R3 `:57`、R4 `:58`、R5 `:59`） | 仅存储层恢复规则（`docs/designs/v29-retention-restore.md:13-16,25-26,29-35,39-47,65-73,77`），无逐类恢复引用列 | [事实] class ID 存在、无数字窗口；[事实] 源文档非只读合同；[待验证] 正式冻结与逐类映射 |
| (a) `v29_cordis.events` 权威 `harness.*` control events | [推断] R1 authority（R1 内容列未点名 events；由唯一事件权威与排除 R2–R5 推断） | `G8S:264,296`、`docs/designs/v29-retention-restore.md:55,16` | 无数字窗口；若归 R1，保留至 owner 批准生命周期结束（`:55`） | [推断] PG 备份/恢复点 + restore epoch + absence + RR-001/002/005/006（`docs/designs/v29-retention-restore.md:13,25-26,29-35,39-47,67-72`） | [待验证] class 未确认；禁止删除 |
| (b) `run_stream_entries` projection | [推断] R4 projections（G8S 称其为派生索引/投影；R4 内容列未点名 stream entries） | `G8S:197,265,298`、`docs/designs/v29-retention-restore.md:58`、`docs/designs/v29-g0/vectors/rr.json:376,384` | R4 可重建、可删除 | [推断] 由权威 events/ledger 重建，不改变 cursor 证据（`docs/designs/v29-retention-restore.md:73`） | [待验证] 与 `run_stream_retention` 水位/`cursor_expired` 的交互（`G8S:270,344`）及 `HA:339`“与权威 control event 同一获准 class” |
| (c) `run_stream_state` / producer dedupe state / `run_stream_retention` 水位 | [待验证] 无显式映射；不在 R1–R5 内容列（`docs/designs/v29-retention-restore.md:55-59`） | `G8S:268-270` | 未定义；去重必须覆盖全部允许 replay 窗口，但窗口未定义（`HA:222`、`H0:1943`、`G8S:939`、P-11 `HA:525`） | 未定义 | [待验证] |
| (d) durable text payload bytes（`run_stream_payloads`/CAS） | [推断] 字节 → R2 immutable bytes（R2 内容列未点名 stream text chunks）；PG 索引 class [待验证] | `G8S:251-259,267,418,429,433,437`、`docs/designs/v29-retention-restore.md:56`、`docs/designs/v29-multilang-cordis-agent-2026-12-09.md:565,567`、`H0:1945`、`HA:339` | 无数字窗口；R2 digest 可验证，删除前必须有 PG retention marker | [推断] digest 校验 + CAS 高水位对账 + RR-004（`docs/designs/v29-retention-restore.md:15,18,26,33,70`） | [待验证] G8S §5.2 class 子集（`G8S:437,439-446`） |
| (e) `run_stream_closed` marker event | [推断] R1 authority | `G8S:363,365,367`、`docs/designs/v29-retention-restore.md:55`、`H0:1944`、`HA:339` | 无数字窗口 | [推断] PG restore/epoch + RR-001/002/005/006（`docs/designs/v29-retention-restore.md:13,25-26,29-35,39-47,67-72`） | [待验证] class 未确认 |
| (f) sealed-stream late audit events | [推断] R1 authority（events-only，无 entry/producer 推进） | `HA:81,193-194,198,331`、`HC:951`、`docs/designs/v29-retention-restore.md:55` | 无数字窗口 | [推断] PG restore/absence + 单独授权 audit 读面（`HA:331`；`docs/designs/v29-retention-restore.md:13,25-26,39-47`） | [待验证] |
| (g) G8-S “7 days default” | 无 class；不是最短保留窗口 | `G8S:929,938`、`HA:55,83,339,505`、`H0:1946` | 仅展示目标，不得升级为权威删除策略 | 不适用 | [待验证] 确认前禁止删除 |

**[裁决]** WP0-08 未闭合：class ID 仅类别推断、无数字最短保留窗口、无逐类恢复引用规则、源文档非只读合同。I-01 保持 `INCOMPLETE`；禁止启用 Harness stream retention 删除；retention 条款不得标 `FROZEN`；7 天仅为展示目标。依据：`docs/designs/v29-retention-restore.md:6,53-59`、`HA:335-339,569`、`H0:1948`。

**[裁决] 2026-12-27 G0-01 收敛：** 在 owner 冻结 `v29-retention-restore.md` 前，Harness retention **删除保持禁用**；工件采用保守继承（events→R1、entries/state→R4、payload→R2），因此不需要数字窗口即可安全运行。I-01 记为 `FROZEN（合同，删除禁用）`；启用删除是独立后续 todo，必须提供 owner 冻结、数字窗口与逐类恢复引用规则。

**STOP（I-01 / WP0-08）：** 在 `docs/designs/v29-retention-restore.md` 正式冻结并确认 Harness/G8-S 工件到 R1–R5 的逐类映射、最短保留窗口和恢复引用规则前，不进入 H1、不宣称 WP0 闭合或 H0 `DOCUMENTATION FROZEN`。HM STR-28（及超出本次写域的 BOUND-10）保持 `INCOMPLETE`。依据：`HA:180,337,339,492,569`、`docs/designs/v29-retention-restore.md:6,55-59`、`docs/reviews/v29-g0-reference-freeze.md:6,35,84,98`、`H0:1948,2689,3471`、`HC:955,1103`、`HM:326,550`。

### WP0-07 / I-02 — Mixed-writer 锁图（INCOMPLETE / STOP）

**[事实]** 有效 SQL 与 profile：Cordis step 7 为 `v29/cordis/schema_v2.sql`（`v29/cordis/migrations.py:21-57`，具体 `:38-44`；catalog entry 7 见 `v29/migrations.py:168-180`，具体 `:174`）；runtime step 9 为 `v29/runtime/schema_v1.sql`、step 13 为 `v29/runtime/schema_v2_ready.sql`（`v29/runtime/migrations.py:17-40`；catalog entries 9/13 见 `v29/migrations.py:176,180`）。`barrier_stage` v1（`v29/runtime/schema_v1.sql:1092-1270`）对 `g4` profile 生效（`G4_REQUIRED_VERSIONS` 不含 13，`v29/migrations.py:196-236`，具体 `:198,215-233`）；v2_ready override（`v29/runtime/schema_v2_ready.sql:146-317`）对包含 13 的 profile 生效（`g4r`/`g5`/未来 `g8s`，`v29/migrations.py:206-233`）。依据：`v29/cordis/migrations.py:21-57`、`v29/migrations.py:168-180,196-236`、`v29/runtime/migrations.py:17-40`。

**[事实]** 事务边界：每次 port 调用各占一个事务；native 回调不持有 `v29_cordis` 表事务。依据：`v29/cordis/sql_command_port.py:35,374-384,527-575`、`v29/cordis/sql_port_boundary.py:346-490`、`v29/runtime/cordis_sql_driver.py:72-99,218-222`、`v29/runtime/barrier.py:4-8,135-137`、`v29/runtime/worker.py:263-265`、`v29/exec/native/src/lib.rs:216-285,1031,1240`。

| 阶段/事务 | 锁获取顺序 | 证据 path:start-end | 状态 |
|---|---|---|---|
| 1. G2 `advance` command | `advisory(24,1) → requests FOR UPDATE → [reserved continuation: effects FOR UPDATE] → lock_closure(scopes→runs→effects→installs→fibers→episodes→contributions→pins) → domain DML → event_allocator UPDATE → events INSERT → successors/requests INSERT` | `v29/cordis/schema_v2.sql:278,285-286,309-316,1910,360-362,1509-1545,6004-6432,6331-6345` | 已证明（源码）；reserved continuation 预锁 effects 为反序（effect→run），由 `advisory(24,1)` 中和 |
| 2. G2 `advance` non-command | `advisory(24,1) → effects FOR UPDATE → lock_closure(scopes→runs→effects→...) → ... → allocator` | `v29/cordis/schema_v2.sql:278,338,357-362,1509-1545,6331-6345` | 已证明；存在 effect→run 反序，由 `advisory(24,1)` 中和 |
| 3. G2 `advance_v2` v=2 | `advisory(24,1) → requests FOR UPDATE → effects FOR UPDATE → UPDATE effects / INSERT requests`（无 run/allocator/events） | `v29/cordis/schema_v3_projection.sql:13-98`（`:60,73-83,87,93-96`） | 已证明 |
| 4. G2 `debt_resolve` | `debts FOR UPDATE`（无 advisory、无 run/allocator） | `v29/cordis/schema_v2.sql:6484-6580`（`:6533-6558`） | 已证明 |
| 5. G4 session 四个动词 | `advisory(session) → advisory(24,1) → requests → session_bindings → runs → [effects / new run/pin/effect] → requests INSERT` | `v29/runtime/schema_v1.sql:155-183,252-345,507-592,621-724,726-871,873-970` | 已证明 |
| 6. G4 `session_refresh_run` | `runs → pins`（无 advisory） | `v29/runtime/schema_v1.sql:975-1041`（`:983,1033-1038`） | 已证明；terminal trigger 触发点之一（无 advisory） |
| 7. G4 `barrier_stage` v1 | `runs → [new effect/readiness] → allocator → events`（无 advisory） | `v29/runtime/schema_v1.sql:1092-1270`（`:1109,1193-1199,1231-1250`） | 已证明（`g4` profile 生效） |
| 8. G4 `barrier_stage` v2_ready | `runs → debts(ready, ORDER BY debt_id) → new effect/readiness → allocator → events`（无 advisory） | `v29/runtime/schema_v2_ready.sql:146-317`（`:163,223-233,252-257,290-309`） | 已证明（`g4r`/`g5`/`g8s` 生效） |
| 9. G4R `g4_report_execution_debt` | `runs → new debt (FK KEY SHARE effect)`（无 advisory） | `v29/runtime/schema_v2_ready.sql:319-424`（`:348,417-419`）；FK 见 `v29/cordis/schema_v1.sql:714-716` | 已证明；前置条件阻止与 advance 反序成环 |
| 10. G8-S terminal trigger（目标） | `runs (already locked by UPDATE) → run_stream_state → allocator → events/entry/closed marker`；MUST NOT 在 run 锁后取 `advisory(24,1)` | `HA:275-281,315-319`、`G8S:350-370`；触发点 `v29/cordis/schema_v2.sql:6162`、`v29/runtime/schema_v1.sql:1033` | 目标未实现；未证明；advisory-after-run 会成环 |
| 11. G5H writer（目标） | `advisory(24,1) FIRST (required remediation) → runs → effects/episodes/contributions (lock_closure order) → semantic slot/replay → terminal/sealed → producer CAS → allocator → event → entry → business facts` | `HA:240-257`、`v29/cordis/schema_v2.sql:278,338,362,1509-1545,6331-6345` | 目标未实现；现行 HA §7.2 缺 advisory-first，与 legacy advance 形成可达死锁环 |
| 12. Migration-time table lock（背景） | `LOCK TABLE runs, debts, successor_readiness IN EXCLUSIVE MODE` 仅 step 13 apply 期间 | `v29/runtime/schema_v2_ready.sql:6` | 迁移期；非运行时写者 |

**[事实]** 已证明（源码）：`lock_closure` 固定顺序为 `scopes→runs→effects→installs→fibers→episodes→contributions→pins`（`v29/cordis/schema_v2.sql:1509-1545`）；`advance`、`advance_v2` 与四个 session 动词均在行锁前取得 `pg_advisory_xact_lock(24,1)`（`v29/cordis/schema_v2.sql:278`、`v29/cordis/schema_v3_projection.sql:60`、`v29/runtime/schema_v1.sql:553,655,772,912`）；四个非 advisory 写者（`barrier_stage`、`session_refresh_run`、`g4_report_execution_debt`、`debt_resolve`）均不取得 effects→runs 反序（前三者 runs 先于 effects/pins；`debt_resolve` 仅锁 `debts`），allocator 为叶锁。机器并发测试只覆盖 barrier↔dispute/resolve 的 R29–R32（`v29/tests/test_g2_successor_ready.py:3212,3324,3439,3554`），没有 advance↔barrier/refresh/report 并发测试。

**[推断]** 在现行可达状态下，既有写者之间不存在可达死锁（由上述锁序、advisory-first 与叶锁结构推出）；该结论不是机器证明。依据：`v29/cordis/schema_v2.sql:278,338,1509-1545,6331-6345`、`v29/runtime/schema_v1.sql:983,1033-1038`、`v29/runtime/schema_v2_ready.sql:163,232,348`。

**[待验证]** 未证明/缺口：

- 既有反序 effect→run 位于 `v29/cordis/schema_v2.sql:338`（non-command）与 `:1910`（`continuation_state`），仅由 `pg_advisory_xact_lock(24,1)`（`:278`）中和。
- 现行 HA §7.2 的 G5H 顺序未要求 advisory-first，与 legacy `advance` 形成可达死锁环（advance 持有 effect E、等待 run R；G5H 持有 run R、等待 effect E）。
- terminal trigger 不得在 run 锁后取 advisory：触发点 `session_refresh_run`（`v29/runtime/schema_v1.sql:1033`）在不持 advisory 的情况下持有 run 锁；若取 advisory，会与 advisory-first 写者成环；且冻结 step 9 SQL 不能修改。
- 若 terminal trigger 在 `session_refresh_run` 内运行并在 `:1037` pins UPDATE 之前取 allocator，则 `run→allocator→pins` 与 advance 的 `runs→pins→allocator` 顺序需要合同与测试覆盖。
- STR-24/P-04 同事务 seal-before-entry 风险：`advance` 的 `run_seal` UPDATE（`v29/cordis/schema_v2.sql:6162`）发生在 events 循环（`:6331-6345`）之前，同一事务中最后一个 Harness event+entry 可能先被 seal；该风险属于 I-04/P-04，本次不闭合。
- G8-S terminal trigger 与 G5H writer 尚未实现。

**[裁决] 2026-12-27 G0-01 收敛：** 上述 advisory-first 与 terminal no-advisory-after-run 已写入 §7.2；legacy 反序由 advisory(24,1) 中和。I-02 合同层记为 `FROZEN（合同）`；STR-24/P-04 seal-before-entry 与 advance↔barrier/refresh/report 并发锁序仍由 H1 机器测试验证，未通过则 STOP H1。

**STOP（I-02 / WP0-07）：** 联合审计发现 legacy `advance` 在 `lock_closure` 之前预锁 `effects`（`v29/cordis/schema_v2.sql:338,1910`），与 `lock_closure` 的 `runs→effects` 顺序（`:1509-1545`）相反；该反序仅由 `pg_advisory_xact_lock(24,1)`（`:278`）中和。现行 HA §7.2 的 G5H 顺序未要求 advisory-first，与 legacy `advance` 形成可达死锁环；G8-S terminal trigger 若在 run 锁后取 advisory 也会与 advisory-first 写者成环。在合同明确 G5H writer 必须在任何行锁前取得 `pg_advisory_xact_lock(24,1)`、terminal trigger 不得在 run 锁后取该 advisory、并解决 STR-24/P-04 同事务 seal-before-entry 集成点之前：I-02/STR-16 保持 `INCOMPLETE`；不得实施 G5H writer 或 terminal trigger；不得修改冻结 step 7/9 SQL；不得宣称 WP0 闭合。依据：`HA:261,548-571`、`HA:240-257`、`v29/cordis/schema_v2.sql:278,338,362,1509-1545,6162,6331-6345`、`v29/runtime/schema_v1.sql:983,1033-1038`、`HM:314`。

### WP0-06 / I-03 — Validator/ACL 归属（FROZEN at WP0-06 contract; H1 machine PENDING）

**[裁决]** 归属矩阵：

| 面 | Owner | 对象/职责 | 不拥有/禁止 | 依据 |
|---|---|---|---|---|
| Cordis events / `global_seq` / allocator / 既有 kind 闭集 | G2 / migration 7 | 唯一 event 日志、单行 allocator、既有 kind 闭集 | 不解释 Harness 业务状态；不创建第二 offset 权威 | `HA:31-43,137-148`、`v29/cordis/schema_v2.sql:852-952` |
| Stream schema registry / CAS / entry / cursor / seal / marker | G8-S / migration 17 | 六种 stream schema、`schema_id`、`validator_version=1`、内部 append/CAS/entry、projection 校验、marker validator | 不修改 G2 validator；不重新解释 Harness settlement；18 之前普通调用者不能发布 Harness fact | `HA:143-148,156-162,383,422-435` |
| Harness 七事件业务 schema / identity / transitions / authorization / 窄 writer | G5H / migration 18 | 七种 `harness.*` event schema、业务授权、窄 writer | 不直接 DML `run_stream_entries`；不拥有 cursor/seal；不创建 allocator/offset 权威；不开放任意 event INSERT；不创建通用 debt/effect/pin/readiness DML；不扩展 inverse descriptor；不夹带 episode snapshot schema | `HA:34-36,139-148`、`HC:829-833,930-953` |
| G8-S 通用 writer WP2 | G8-S / WP2 | 派生并鉴权 producer；拒绝伪造 `harness_attempt` identity | 不解释 Harness 业务语义 | `HA:146-148,431` |

**[事实]** `event_payload_valid` 的签名、属性与调用链：

- `v29/cordis/schema_v2.sql:852-853`：`event_payload_valid(text,jsonb)` 为 `LANGUAGE sql IMMUTABLE`，非 `SECURITY DEFINER`，`search_path=pg_catalog,v29_cordis,pg_temp`。
- 封闭 CASE：15 个既有 `p_kind` 分支（14 种业务 kind + `receipt` 任意对象）+ 未知 `ELSE false`（`v29/cordis/schema_v2.sql:856-951`）。
- owner `v29_cordis_executor`，PUBLIC revoked，无 owner 外 EXECUTE（`v29/cordis/schema_v2.sql:6682-6683`；默认权限 `v29/cordis/schema_v1.sql:168-171`）。
- 唯一调用点：`validate_delta` 于 `v29/cordis/schema_v2.sql:3180`；`validate_delta` 仅被 `validate_and_apply_delta` 于 `:6026` 调用；`validate_and_apply_delta` 仅被 `advance` 于 `:439` 及递归 `:6308` 调用；两者为 `SECURITY INVOKER`，owner executor，PUBLIC revoked，无 EXECUTE grant（`:3157-3159,6004-6005,6902-6905`）。
- `advance` 为 `SECURITY DEFINER`，owner `v29_cordis_executor`，`search_path=pg_catalog,v29_cordis,pg_temp`（`:221-222`），PUBLIC revoked，EXECUTE 仅 `v29_loader_admin`/`v29_runtime`（`:6590-6591,6916-6917`）；`role_allowed` 约束 class/kind（`:136-184`）。
- 所有 delta `event_kind` 均为服务端字面量（代表：`:585-588,1349-1352,1397-1404,1666-1677,2305-2308,2580-2632,2795-2801,2917-2943,5451-5533`）；domain validators 固定 delta（`:6026-6037,3536-3539,3625-3633,4622-4650,4662-4743,5771-5779,5852-5861,5914-5923,5938-5950`）。
- `events` 表 owner executor；runtime/readonly 仅获 SELECT；无直接 INSERT/UPDATE/DELETE；append-only triggers（`v29/cordis/schema_v1.sql:588,794-806`、`v29/cordis/schema_v2.sql:6478-6480`）；`events.event_kind` CHECK 仅非空（`v29/cordis/schema_v1.sql:583`）。
- 其他 event INSERT：`barrier_stage` 写 literal `'receipt'`（`v29/runtime/schema_v2_ready.sql:298-310`；v1 被取代的 `v29/runtime/schema_v1.sql:1239-1251`），绕过 validator 但不能发出 Harness kind；owner executor、`SECURITY DEFINER`、`search_path=v29_cordis, pg_catalog`、PUBLIC revoked、EXECUTE `v29_runtime`（`v29/runtime/schema_v2_ready.sql:146-148,426-434`）。
- `advance_v2` v=2 不写 events 且不调用 validator（`v29/cordis/schema_v3_projection.sql:10-15,31-33,104-118`）；`debt_resolve` 只写 `debts`/`debt_resolutions`，不写 events（`v29/cordis/schema_v2.sql:6484-6488,6455,6632-6633`）。

**[裁决]** 在 18 replacement 保留全部既有 kind 语义、`receipt` 行为、未知 kind `ELSE false`，且仅新增七种 `harness.*` 形状，并维持现有 owner/ACL/role 模型的条件下，不存在可经 legacy `advance` 或其他 legacy 调用者注入调用方构造 Harness event 的可达路径。依据：`HA:158-162`、`HC:832-833`、`v29/cordis/schema_v2.sql:852-953,136-184,221-222,6590-6591,6916-6917`。

条件：18 replacement 仅新增七种 `harness.*` kind；保留旧 kind/`receipt`/`ELSE false`；核验 predecessor validator 身份与 definition digest；不改变函数签名/属性；不新增 legacy 可达 delta producer 或调用方可控 `event_kind`。`event_payload_valid` 只是 payload 形状验证，不承担 principal、claim、状态迁移和历史关联授权（`HC:832-833`）。H1 必须验证没有任何 login 是 `v29_cordis_executor` 成员（`role_family()` 检查的是组角色成员方向 `WHERE member=r.oid`，不检查 login 成员关系；`v29/cordis/schema_v2.sql:136-184`；测试以单组成员 login 为例 `v29/tests/test_cordis_operator.py:64-70`）。

**[待验证]** H1 机器证明 PENDING：legacy `advance` 负例、直接调用 validator/apply 被拒、直接 INSERT 被拒、`barrier_stage` 仅 `receipt`、实际 catalog owner/search_path/SECURITY DEFINER/EXECUTE/PUBLIC revoke/predecessor digest、无 login 属于 `v29_cordis_executor`。

| 对象/函数 | owner | SECURITY DEFINER | search_path | PUBLIC | EXECUTE | 直接表写 | 状态/依据 |
|---|---|---|---|---|---|---|---|
| `v29_cordis.advance(uuid,bytea)`（既有） | `v29_cordis_executor` | 是 | `pg_catalog, v29_cordis, pg_temp` | PUBLIC revoked | `v29_loader_admin`、`v29_runtime` | 仅 definer DML；`role_allowed` 约束 class/kind | 已证明（源码）：`v29/cordis/schema_v2.sql:221-222,278-281,136-184,6590-6591,6916-6917` |
| `v29_cordis.event_payload_valid(text,jsonb)`（既有） | `v29_cordis_executor` | 否（IMMUTABLE SQL，SECURITY INVOKER） | `pg_catalog, v29_cordis, pg_temp` | PUBLIC revoked | 无 owner 外 EXECUTE；仅被 `validate_delta` 调用 | 无 | 已证明（源码）：`v29/cordis/schema_v2.sql:852-853,3180,6682-6683,6904-6905` |
| `v29_cordis.validate_delta(jsonb,text,boolean,text)` / `validate_and_apply_delta(uuid,uuid,jsonb,jsonb,jsonb,text)`（既有） | `v29_cordis_executor` | 否（SECURITY INVOKER） | `pg_catalog, v29_cordis, pg_temp` | PUBLIC revoked | 无 EXECUTE grant；仅内部调用者 | 仅经 definer 写路径生效 | 已证明（源码）：`v29/cordis/schema_v2.sql:3157-3159,6004-6005,6026,6902-6905,439,6308` |
| `v29_cordis.harness_event_append(bytea) → bytea`（18 目标窄 append） | `v29_cordis_executor` | 是（SECURITY DEFINER） | `pg_catalog, v29_cordis, pg_temp` | PUBLIC 无 EXECUTE | 仅 `v29_runtime`（loader_admin/readonly/operator/guest 无） | 调用者无 events/stream/effect/debt 直接 DML；closed request bytea，不接受 global_seq/event_id/entity_type/producer/principal 自报；逻辑 operation 闭集 append/audit，由 writer 核验 authority；audit 权限另属 P-06 | 目标合同（WP0-06 FROZEN）；H1 实现/catalog 证明 PENDING：`HC:829-864`、`HA:34-43,158-162,385-399` |
| `v29_cordis.event_payload_valid(text,jsonb)`（18 replacement） | `v29_cordis_executor` | 保持既有非 definer/IMMUTABLE SQL 属性 | `pg_catalog, v29_cordis, pg_temp` | PUBLIC revoked | 无 owner 外 EXECUTE | 保留 15 个既有分支（14 种业务 kind + `receipt` 任意对象）与未知 `ELSE false`；仅新增七种 `harness.*`；核验 predecessor 身份/definition digest；guard 无条件 | 目标合同：`HC:829-833,865-879`、`HA:158-162,387`、`v29/cordis/schema_v2.sql:852-853,6682-6683` |
| 17 stream schema 函数 / `run_stream_*`（WP1 目标） | `v29_cordis_executor`（`role_family` 要求 `v29_cordis` 全部函数归 executor，`v29/cordis/schema_v2.sql:136-157`） | 待 WP1-09 合同/证据 | 待 WP1-09 合同/证据 | 待 WP1-09 合同/证据 | 待 WP1-09 合同/证据 | 17 不得修改 G2 `event_payload_valid`；17 自有 manifest/guard/ACL 证据（WP1-09）；17 独立安装、不依赖 18；18 未安装/未通过业务验证前普通调用者不能发布 Harness fact | 目标合同；WP1-09 证据 PENDING：`HA:143-148,383-399,422-435`、`G8S:283-301,627-720`、`HC:930-957` |
| `v29_cordis.allocate_event_global_seq(bytea)`（既有 stub） | `v29_cordis_executor` | 是 | `v29_cordis, pg_catalog` | PUBLIC revoked | 无 EXECUTE grant | 抛出 `P0001`；不可用 stub | 已证明（源码）：`v29/cordis/schema_v1.sql:1042-1056` |
| `v29_cordis.barrier_stage(uuid,text)`（既有 event writer） | `v29_cordis_executor` | 是 | `v29_cordis, pg_catalog` | PUBLIC revoked | `v29_runtime` | 写 literal `receipt` event，绕过 validator；不能发出 Harness kind | 已证明（源码）：`v29/runtime/schema_v2_ready.sql:146-148,303-309,426-434`；v1 `v29/runtime/schema_v1.sql:1092-1093,1239-1251` |

**[事实]** 角色策略：`role_family()` 要求 schema owner 为 `v29_cordis_executor`、schema 内全部函数归 executor、五个组角色为 NOLOGIN/non-super/INHERIT 且不隶属于其他角色（`v29/cordis/schema_v2.sql:136-157`）；`role_allowed()` 要求 login 角色可登录且 inherit、非 super/createdb/createrole/replication/bypassrls、恰有一个组成员关系；loader_admin/operator 仅可 command install/reconcile/dispose；runtime 可对 `host_io`/`run_start`/`model_call`/`tool_call`/`listener_call` 执行 claim/success/failure/unknown（`v29/cordis/schema_v2.sql:162-183`）。H1 必须验证无 login 属于 `v29_cordis_executor`（源码未见相应 grant；测试使用单组成员 login，如 `v29/tests/test_cordis_operator.py:64-70`）。

**[裁决]** WP0-06 合同闭合：17/18 归属、legacy 注入静态判定、窄 append ACL 矩阵已定界；I-03 在 WP0-06 合同层 `FROZEN`。H1 机器证明与 WP1-09 17 ACL 证据仍 PENDING，Machine 状态仍 PENDING。依据：`HA:34-43,143-148,158-162,385-399,422-435`、`HC:829-881,930-957`、`HM:285,288`。

**STOP（I-03 / WP0-06 残余）：** 若 H1 发现 legacy `advance`/非窄 legacy 调用者接受调用方构造 Harness event，或实际 owner/search_path/SECURITY DEFINER/EXECUTE/PUBLIC revoke/角色继承偏离本矩阵，或 predecessor validator 身份/digest 不匹配，立即 STOP H1；不得扩大 validator 接受面，不得隐式扩大 grant。依据：`HC:832-833,880-881`、`HA:160-162`、`HM:285,288`、`H0:2704`。

### WP0 残余与边界

**[裁决]** P-09（G8-S WP0 对 HA 三张同步表的明确接受）仍未闭合；I-04/I-05/I-06/I-07/I-08 状态不变；WP1-09 的 17 ACL 证据与 H1 机器证明仍 PENDING；所有 Machine Status 仍为 `PENDING`。本节仅为文档审计，不授权生产写入。依据：`HA:403,523`、`HA:601-605`、`HM:552`、`HM:735-742`、`H0:3449-3495`。HM §27.1/27.2 属本次写域外，未修改。
