# V29 G8 / G8-S / G9 / G10：共同合同

基线：本地 `main` = `f73faab2`（2026-12-30）。状态：跨轨设计，**不是实现、Gate PASS 或生产启用**。本文只定义共同合同；[路线图](../plans/v29-g8-g10-roadmap.md) 排依赖与分工，[对账](../reviews/v29-g8-g10-baseline-review.md) 记录现状和历史差异，[交接索引](../plans/v29-g8-g10-design-handoff.md) 指向各轨。未被本文扩展的旧 scope、ACL 和证据保持原样；不覆盖 [主设计](v29-multilang-cordis-agent-2026-12-09.md)、[权威矩阵](v29-authority-matrix.md)、[威胁模型](v29-threat-model.md) 与 [保留/恢复](v29-retention-restore.md) 的底线。

## 1. 唯一权威表

| 面 | 权威 / 唯一写入口 | 事务边界与可见事实 | 明确不拥有 |
|---|---|---|---|
| Cordis 插件与 G4 run | Cordis command executor / G4 SessionAPI、SqlDriver；已有 install/approval/contribution、run pin、Request/SessionBinding、effect/attempt/fence、receipt、debt、ready/terminal | 请求、claim、settle、dispose 等分别按已定义事务提交；G4 `poll/wait` 保持 `after_event_seq` 与 descriptor v1；terminal 仍由既有 barrier/结果定义 | 不做模型网络、Swift 进程/文件 IO；不把投影当 admission 或 settlement |
| Provider 角色及 Registry | Cordis 插件 descriptor / contribution / run pin；Registry 只读投影，展示 declared/effective/available（不许凭 health 改 pin） | run 冻结贡献与非秘密配置版本；变更只影响新 run；fixture 可用现有受信模型 contribution，不等待 native body | 无第二 `ProviderProfile` 安装/启停 API、`v29_services`、release/lease/receipt；不存明文 key |
| 模型 gateway | `model_call` 适配；构造有预算的模型请求，转换结构化结果；真实适配器由受控 V25 owner 管 dispatch/outcome | claim/boundary 提交之后且连接 IDLE 才外呼；真实执行结果由 V25 settle，再投影给 Cordis 一次。fake 无网络，仍走 G4 claim/settle | 不拥有 Swift child、工具选择权威、run loop、cursor；status/读操作不触发发送 |
| 工具路由 | ToolGateway 按已提交的 `tool_call`、pin、可信 workspace 和后端已绑定的执行身份解析；模型工具名映射到每个工具各自的已批准 slot（`repo_read_file` / `repo_get_code_structure`）+ `args.tool/arguments`，保证同一模型结果的 key 唯一 | 每次校验 pin、权限与预算，Cordis 将合法 claim 关联到对应 native activation/generation；未知/未就绪/撤销拒绝，无 fallback 到 fake 或其他 lane | 不接受模型、浏览器或 Swift 自报 binding、根目录、catalog、fence；不创建第二套 effect 或结算 |
| Native executor | `native_service` body executor 持有进程/transport/时限；Cordis activation 的 RuntimeBinding 扩展保存 owner epoch、generation、pin/artifact/catalog、state/cleanup | 短事务记录启动资格，事务外 spawn/handshake，CAS 发布 ready；dispose 先提交逻辑撤销再 drain/close/reap。响应必须命中 `(activation_id, owner_epoch, generation_id, effect_id, attempt_fence)`，由 Cordis 窄入口条件结算 | Swift 不连 PG、不持 key、不决定成功、不可改 pin；不经 V25 script wrapper 绕过 executable fail-closed；该资格 lane 不等于 V25 外部承诺 |
| G8-S 客户端持久流 | Stream writer 用 Cordis `events/global_seq` 唯一顺序；entry 是索引，producer CAS 去重，payload 只指向 R2 不可变字节；reader 按 principal/session/generation/run 授权 | 精确字节事务外持久化；短事务验证 producer、提交 event+entry/ref，提交后才展示。`v29-stream-cursor/v1`/`after_global_seq` 与 G4 cursor 不混；seal marker 高水位，不消费 late audit | 不拥有模型调用、执行结果或 cancel；不从可丢 projection、NOTIFY 或 AG-UI 事件号推进 cursor |
| G9 L1：PG step 内 async | `pgagent_wasm` 独立 world/profile 和单 backend executor；G7 能力/预算/快照的约束继续有效 | 一个 step/事务/父 attempt，fresh Store/Instance；本地 task/future/stream 和子 frame 可 suspend/resume，cancel/错误收口；不做真实外部 IO | 不增加同 step 子 effect/attempt；无 PG 之外等待、resource/handle/栈持久化；不等于 G8-S 流 |
| G9 L2/L3：调度与跨事务续接 | L2 由 Cordis driver/attempt/settle；L3 由 Cordis committed intent + 既有 ExternalObligationService / V25 owner | step 先返回 `external_target_requires_commit`，提交 intent；独立提交 obligation 后才有 claim/boundary/外呼；结果 settle 后以新 attempt、新 `step_execution_id` 和 fresh guest 续接，显式 parent lineage | 不是 Swift 首版前置；不保存栈/Store/future，不承诺外部 exactly-once 或树原子回滚 |

**三条 effect lane，按 effect 选择，同一 run 可并存。** 基线 worker 只有 legacy eligible、V25 settlement projection 和整 run 的 R2 `harness_opt_in`；G8-A 新增默认关闭的 `effect_lanes.resolve(run_id, step)`，在首次 projection 与 `gateway.send` 之前完成选择，异常不得改变已选 lane：

| lane | 用于 | 结算 | 禁止 |
|---|---|---|---|
| `legacy` | 显式离线 fake 回归 | 原 `settlement_envelope` + `driver.settle` | 真实 provider / native |
| `v25_model` | 真实 `deepseek-flash` | V25 owner claim/boundary/execute/outcome/settle，再由 worker 做 Cordis projection | `driver.settle`、缺投影继续 |
| `native_tool` | G10 native | G10 受 fence 约束的 Cordis 工具结算，worker 只认 `withheld` | V25 projection、`driver.settle` |

现有 V25 只有 `process_invoke` 与 deterministic fixture，没有父进程内 model action；`v25_model` 的 live 路径依赖待建 B3-M（见 [G8 计划 §D.6](../plans/v29-g8-agent-delivery.md#d6-b3-ma4-live-的硬前置)），未通过前只能 `not_run`。

`effect_lanes` 与 `harness_opt_in` 互斥；resolver 由受信 composition 按冻结 pin 构造，不读模型 args、浏览器字段或回包。真实 `deepseek-flash` 的 `model_call` 经 V25 owner claim/boundary、事务外发送、owner outcome/settle、Cordis projection；worker 只在投影已提交或精确重读后继续，模型调用不得走通用 eligible。fake model 仅离线回归，仍走原 eligible 路径。native 工具适配器使用受 fence 约束的 Cordis 工具结算（同一提交重验绑定/attempt，写既有 receipt），新增仅对该 run 已选 native lane 有效的 worker 分流：只有窄入口已提交或精确重读同一结果，回 `withheld/continue`；未确认、失去资格或无法判明是否已提交回 `withheld/stop_recovery`（或确定拒绝时 `stop_rejected`），不再走 worker 通用 settle。异常捕获也必须沿该 lane，不能落到 legacy eligible。拒绝/过期/未能确认的情况不可降级为默认 fake。不可对该 run 整体打开既有 R2 `harness_opt_in` 并假设 native 工具已经在其 T2 内结算；不改既有 R2/GC-08 与生产默认。若现有 `advance` 无法在不改冻结工件的情况下被窄入口同事务复用，先停并设计 additive 接缝；禁止用“先查 epoch、后另开事务写成功”替代原子校验。未知只保守结算一次或留权威 recovery/debt；已有不可变结局不回写。

**外部动作适用面。** 真实模型网络与 G9 L3 仍经 V25 owner；G10 只增加一个默认关闭的本地 host-owned 只读资格 body。它的进程由 NativeServiceExecutor 在事务外管理，由 Cordis 按 pin/effect 收口；不开放一般外部 IO、daemon/第三方 executable 或生产例外。资格验收不能替代原 V25 权威或威胁模型所需回归。真实模型的父进程内 V25 action（B3-M）尚未实现；在它通过前，`v25_model` 的 live 证据只能 `not_run`。

## 2. 调用 / 提交时序

```mermaid
sequenceDiagram
    participant UI as CopilotKit/AG-UI（或诊断 CLI）
    participant W as G4 SessionAPI / Worker
    participant C as Cordis / PG（短事务）
    participant M as Model Gateway / V25（真实适配）
    participant N as ToolGateway / Native Executor / Swift
    participant S as G8-S Bytes / Writer / Reader
    UI->>W: start(request_key)；订阅指定 run/cursor
    W->>C: T0 SessionAPI.start：run/pin/binding/request receipt；COMMIT
    W->>C: T1 CordisSqlDriver.step：effect claim；COMMIT
    W->>M: model_call（受控 DeepSeek Flash）
    M->>C: V25 owner claim/boundary；COMMIT
    Note over M: DB 连接 IDLE 后才请求官方 DeepSeek API
    M->>C: V25 outcome/settle；COMMIT
    W->>C: Cordis 投影已提交结果，产生并 claim 同 run 的 tool_call；COMMIT
    W->>C: 校验 native activation 并保留启动代际；COMMIT
    W->>N: spawn + handshake（事务外）
    N->>C: CAS ready/登记 contribution 可用；COMMIT
    W->>C: 固定本次 dispatch 身份；COMMIT
    W->>N: 发送 pinned 两工具之一（事务外）
    N-->>W: 有限响应 / crash / timeout
    W->>C: 绑定/attempt 条件 settle，一份 Cordis receipt；COMMIT
    W->>C: claim 后续 model_call；COMMIT
    W->>M: 带权威工具结果继续（先 V25 claim/boundary 提交，再 IDLE 外呼）
    M-->>S: 有界可展示文本；不是执行 receipt
    S->>S: 事务外持久化 exact bytes
    S->>C: 短事务 CAS + event/ref/entry；COMMIT 后可读
    UI--xS: 链路断开（不 cancel/不重新 start）
    S->>C: 后续 chunk 已提交；flush/关闭 producer
    M->>C: V25 最终模型 outcome/settle；COMMIT
    W->>C: 投影最后模型结果；run 进入 terminal 时同事务 seal
    Note over W,C: 保留既有 barrier 的独立见证/事务，不并入外部 IO 或 stream authority
    UI->>S: 认证后按最后已应用 cursor 重连
    S-->>UI: 顺序补读到 terminal watermark，再发送终态
    W->>C: dispose 撤销 admission；COMMIT
    W->>N: drain / close / reap（事务外）
    W->>C: 确认释放并完成，或保留 pending/unknown
    Note over W,N: 下方仅 G9；不是同一条 Swift / G4 链的步骤
    W->>C: PG step：L1 async，同 backend/事务；返回 continuation intent 后 COMMIT
    C->>C: L2/L3 独立提交 obligation，再 claim/boundary
    W->>M: 已提交后外部动作（V25 owner，事务外）
    M-->>C: owner evidence/settle；新 attempt 携带 lineage
    W->>C: fresh guest / 新 step 执行；没有跨 commit 的 Wasm 栈
```

流的终止以 marker 作为 read high-watermark；最后成功接纳的 chunk 必须先于 seal。`blocked_unknown` 与 attempt unknown 不是 terminal；受控 late audit 可晚于 marker，仅写 events，不改 stream、原结局或 producer 水位。客户端 cursor 绑定旧 run；有 successor 不自动跟随。通知可丢，read 才是事实；同快照算页与水位，校验 payload 后再推进消费 cursor。外部等待、字节读取、慢客户端写 socket 均不得持 PG 事务；读取 payload 失败不越过坏条目。

逻辑撤销先于物理回收；失败可见但不恢复工具资格。未发送必须有证明；提交 ACK 丢失按原身份重读，不能据缺行猜测未发送，更不能自动重发。首版不声明严格单 UID 隔离、生产恢复、外部调用 exactly-once 或逐 token 保真回放。恢复检查复用原 restore epoch；PG/CAS/owner 不一致时关闭派发，保留既有不可变结果，缺字节只标 quarantine/debt。
