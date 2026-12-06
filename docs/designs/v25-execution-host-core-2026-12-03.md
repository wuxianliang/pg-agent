# v25 执行宿主核心合同（execution host core）

> **SUPERSEDED / REFERENCE — 历史参考（2026-12-06）**：本稿是旧候选骨架，仅作新设计的历史输入。当前入口为 [V25 外部执行核心设计](v25-external-execution-core-design-2026-12-06.md)；本稿不再作为实施或验收权威。

日期：2026-12-03 · 状态：**候选骨架 r2，未裁决，未实施** · 关系：从 `v25-rust-control-pump-2026-11-06.md`（v25 分支谱系上的迁移设计，不在 main）蒸馏出的实现无关核心；旧文档中的 Rust 迁移、Python parity、M0–M3、M2 shadow 与 UI/provider 兼容细节不属于本核心。

## 0. 定位

v25-core 回答唯一问题：**任何 host/pump/executor 替 pg-agent 发起事务外执行时，必须满足哪些不可违反的纪律。**

它是执行安全与恢复合同，不是 Rust/Python 选型、provider/model 循环、fiber/Cordis 组合语义、WASM/WIT 合同或性能承诺。若本文件未来获裁决，旧 v25 文档应降级为 legacy migration design；其中与本核心冲突的实现细节不得反过来修改核心语义。

## 1. 术语与身份

| 术语 | 定义 |
|---|---|
| authoritative ledger | pg-agent 在 PostgreSQL 中的权威执行事实集合；外部世界自身状态不属于 ledger |
| execution | 一次被账本授权的逻辑外部操作，对应 v26 的 `execution_id` |
| attempt | 同一 execution 下的一次物理尝试；不同 attempt 不得共享执行资格 |
| `idempotency_key` | host 为 execution 生成、跨 attempt 稳定的幂等/对账身份；host 生成后必须经账本持久化 |
| fence/token | 账本签发并校验的 owner/attempt 有效性凭证；fence 是授权状态，token 是其可观测表示 |
| execution domain | 一组共享同一 owner、writer、fencing 与恢复边界的 executions |
| execution owner | 当前唯一被允许读取资格、发起执行、写执行证据并完成结算的主体 |
| execution ticket | owner 在外部动作前不可变捕获的执行资格，绑定 execution/attempt、`idempotency_key`、fence/token、制品身份、输入 digest、预算与 deadline |
| external action | 一旦发出就不能靠 PG rollback 撤消的动作，例如进程执行、frame/请求发送、网络调用、共享文件写入、provider/API 调用 |
| journal/evidence | 非权威但可恢复的执行证据存储；接管者必须能读到。权威结论仍只能经 ledger 结算。若是本地文件，只支持同主机接管；跨主机接管要求共享持久化证据存储 |

除非 profile 另作版本化规定，输入 digest 是**实际发送的 exact wire bytes** 的 SHA-256；不是对语义 JSON 重新规范化后的实现相关 digest。账本或证据层必须能从 digest 找回对应字节或明确重建规则。

## 2. 终局三态（闭集）

一个 execution/attempt 的 outcome 只能落入三态：

| outcome | 含义 | 允许后续 |
|---|---|---|
| `known_not_sent` | owner 能证明没有发起任何 irreversible external action | 是否以新 attempt 执行由账本/组合层策略决定 |
| `responded` | 收到与本次 execution/attempt 严格关联、schema/帧完整的响应；响应内部可以是业务 ok 或业务 error | 按账本层正常 settle；不得重发同一 attempt |
| `send_uncertain` | 不能证明外部动作未发生，也不能取得完整有效响应 | 记 unknown/uncertain；不得自动重试、洗成功或改写为业务 failure |

两条补充定义：

- `manual debt` 不是第四种 outcome，而是附加在 `send_uncertain` 或恢复记录上的标记，表示自动证据不足以闭环。
- `implementation failure` 不是 outcome，而是 owner/实现的停机或拒绝服务状态；受影响 attempt 的 outcome 仍按崩溃窗口归入三态。

业务错误不是传输层 `send_uncertain`。如果 executor 按合同完整返回 typed business error，它属于 `responded{status:"error"}`；组合面如何处理该错误是上层语义。

## 3. dispatch 顺序与账本前提

core 不拥有账本，但显式依赖以下账本前提；缺失任一前提时，实现不得声称满足本核心：

1. host 生成 `execution_id`、`attempt`、`idempotency_key`，并只能通过 ledger 的公开 API 持久化；fence/token 由 ledger 签发与校验。
2. settle 对原 execution/key、原 fence/token、原内容幂等；settle COMMIT 成功但回执丢失时，重复对账不得产生第二次外部动作或第二份权威 outcome。账本还必须提供 `reconcile_original` 或等价恢复写口：由当前 owner 的有效 fence 授权，携带原 execution、attempt、原 token 与 `idempotency_key`，只能写入/幂等结算原 attempt 的证据，不能重新 dispatch；若该写口不可用，恢复只能记录 evidence/manual debt。
3. durable intent/ticket/boundary/evidence 必须写入 ledger 或共享持久化证据存储，并随事务 COMMIT 后对 successor owner 可见；只存在未提交内存脏页、崩溃 owner 本地内存或不可接管文件中的记录不满足恢复要求。
4. 账本提供可比较的 lease/deadline 时间基准；host 用单调时钟测量本地 elapsed/deadline，不用宿主 wall clock 延长 lease。

外部动作前必须按此顺序执行：

```text
核验 ticket 与执行 profile
→ 在当前事务内写入 intent/ticket digest
→ 在当前事务内写入 dispatch boundary 记录
→ COMMIT 确认且对接管者可见
→ 用 ledger 时间样本保守投影到本地单调时钟，动作紧前重新确认 fence/token 有效，且剩余 lease ≥ deadline + 清理余量
→ 才允许发起 external action
```

该顺序是 `known_not_sent` 可判定的基础：没有 committed dispatch boundary，就证明尚未到允许外呼点；存在 boundary 而缺少有效完成证据时，原则上保守归为 `send_uncertain`，除非 profile 能提供可信的负证据（例如 exec 错误管道证明目标 artifact 未开始执行）。ticket 单次使用，owner 重启后不得把旧 ticket 恢复为可执行资格。

## 4. 崩溃窗口解释

host/owner 在任意点崩溃后，恢复逻辑只能按证据分类，不得按意图猜测：

| 崩溃窗口 | 分类规则 |
|---|---|
| dispatch boundary COMMIT 前，或 committed boundary 不存在且无其他外呼证据 | `known_not_sent` |
| boundary 已 COMMIT 且对接管者可见后，响应缺失、不完整或无法关联；且无可信负证据 | `send_uncertain` |
| 完整响应已在崩溃前 durable，或崩溃后可按原 execution/attempt 唯一取回且响应本身满足合同 | `responded` |
| 证据矛盾、损坏或不足 | 一律 `send_uncertain`，可附 `manual debt` 标记 |

late response 可以保存为证据，但不能改变原 token/fence 已失效后的授权状态，也不能用于第二次 settle。

## 5. 硬不变量

### C1 权威边界

PostgreSQL 拥有 pg-agent 的权威执行事实。owner 不得把内存、本地文件、进程状态或外部服务返回当作未入账的权威事实。外部服务自身可有独立权威状态，但 pg-agent 只能记录 claim/receipt/reconciliation 证据。

### C2 单 owner 与 fencing

同一 execution domain 同一时刻最多一个 active owner。owner 切换必须使旧 owner 失去继续 dispatch/settle 的 fence；无法证明旧 owner 已失能时停止接管，不得双写。external action 前必须再次确认 fence，而不能只依赖 ticket 捕获时的旧校验。

对不强制校验 fencing token 的外部目标，host 侧不存在能把“最后一次 fence 检查”和“external action”严格线性化的纯软件技巧；本核心不伪装该窗口不存在。合规实现只能二选一：(a) 目标/协议在 action 边界强制校验 fence/token；或 (b) owner failover 先证明旧 owner 已终止，再经过不小于最大 dispatch deadline + 清理时间的 quarantine window 后才接管。无法取得其中任一保护时停止接管并记 manual debt。lease 使用 ledger 时间样本保守投影到单调时钟；样本不确定时禁止 dispatch。

### C3 事务/外部 IO 分离

发起任何 external action 前，owner 的所有数据库连接必须处于已确认 IDLE/无打开事务状态。无法确认即停止 dispatch。external action 完成后重新进入账本写入；不得持数据库事务跨外部 IO。

### C4 执行资格不可变且单次使用

dispatch 前必须形成 immutable execution ticket。后续 token、registry 或 artifact 变化不 retroactively 修改该 ticket。ticket 只能用于一个 attempt，不能克隆、转让或重启后重放。

### C5 三态闭集

实现不得发明第四类 outcome。所有错误分类必须映射到三态之一；实现自身故障只改变 owner 状态，不改变 attempt 的三态分类规则。

### C6 禁止未经授权的重试

owner 不得绕过账本决策重发同一 attempt 或同一执行资格。账本/组合层对 descriptor 声明为 read-only/idempotent 的 operation 创建新 attempt，是上层策略，不属于本核心禁止的隐式重试。

### C7 原身份对账

旧 outcome、late receipt、重启恢复和 settle 只能按原 execution/attempt、原 fence/token、原 `idempotency_key` 对账。token/fence 变化、cancel、expiry 不授权用新 token 包装旧结果，也不授权再次外呼。

### C8 profile 隔离边界

每个 executor profile 必须定义自己的秘密、句柄、环境、文件系统、网络和能力边界，以及哪些边界是强制的、哪些只是批准声明。host 不得把未强制的能力声明写成结构性安全结论。

### C9 有限 deadline 与终止证据

每个 external action 必须有有限 deadline。profile 必须定义终止/清理的可判定证据；无法取得该证据时，owner 至少隔离对应 execution/profile 的后续 admission，并把无法清理的 residual 记为 manual debt 或环境事故。

### C10 执行身份核验

external action 前必须核验执行对象身份与批准身份。核验对象与实际执行对象之间存在可替换窗口时，profile 必须声明信任边界或提供绑定机制；无法闭合则不得声称防篡改。

### C11 transport/error 分类封闭

每个 transport profile 必须定义版本、帧边界、大小/深度上限、编码、合法响应键集、known error 表示和 malformed/timeout/signal/exit code 的分类。只有完整合法响应可进入 `responded`；其他情况按窗口进入 `known_not_sent` 或 `send_uncertain`。

### C12 SQL/API 受限

owner 只能通过版本化公开 SQL/API 写账本和读取授权视图；不得直接修改私有表、调用私有 helper、执行任意 SQL 或绕过账本层伪造 outcome。

### C13 executor 非权威

executor/backend 不能自注册能力，不能访问 host/DB 状态，不能延长 lease/deadline，不能声明自己已 settle。executor 返回只是响应证据，结算权始终在 owner/ledger。

### C14 证据完整且最小化

每次 external action 必须留下足以按原 execution/attempt 对账的 durable evidence：ticket digest、dispatch boundary、响应或缺失分类、计时与 resource usage 的合同字段。证据只含必要字段、非秘密数据的 digest、稳定分类和计时；不得记录秘密、provider 原文或超过授权的数据内容。executor 的错误文本是不可信输入，必须限长并按可泄漏文本处理。

## 6. cancellation 与 timeout

cancel/timeout/deadline 是终止未来等待的信号，不撤回已经发生的 external action：

- 若 external action 尚未到 dispatch boundary，结局可为 `known_not_sent`；
- 若 boundary 已建立或无法证明未建立，结局为 `send_uncertain`；
- owner 可停止等待、执行 profile 定义的终止/清理并记录证据，但不得把清理成功写成外部效果从未发生；
- timeout 的分类规则必须在对应 transport profile 中与业务 error 分开。

## 7. conformance 要求

任何声称 v25-core conformant 的实现必须提供：

1. 三态状态机实现表，含每个错误码/异常/信号到三态的映射；
2. 事务 IDLE 探针与负例：非 IDLE 状态下不得发生 external action；
3. owner/fencing 负例：ticket 捕获后、dispatch 前，以及最后一次 fence 复核后、action 前发生 owner 切换/lease 过期时的处置；
4. token 变化、cancel、expire、late response、settle-ack-lost 的恢复向量；
5. profile 秘密/句柄/环境边界负例；
6. 执行身份核验与核验后替换窗口负例；
7. deadline、终止、清理证据和残余隔离向量；
8. crash-before-boundary / crash-after-boundary-before-send / crash-after-send / crash-before-receipt / crash-after-receipt 窗口向量。

性能数据可报告，但不得替代上述正确性证据。实现语言、连接数、证据存储格式和调度策略都是实现自由，前提是不违反本核心。

## 8. 与 v26 的关系

v26 可以把 v25-core 当作 process execution 的机制层约束：

- v25-core 不理解 fiber、pin、episode、inverse、Cordis 路由或 pgwasm artifact/build；
- v26/pg_cordis 必须把组合语义映射成 opaque execution input，并消费三态 outcome；
- pgwasm 是另一条库内执行路径；它与 v25 process backend 共享 execution/attempt/outcome 的概念形状，但不共享 transport、artifact 信任链或实现边界。

## 9. 显式非目标

- 不承诺外部 exactly-once；
- 不做多租户对抗沙箱；
- 不规定 Rust crate、Python façade、连接数、UI verb、provider adapter 或 fair scheduler；
- 不定义 daemon transport；daemon 是 process profile 的可选扩展；
- 不要求 v26 与 legacy Python host 逐字节一致。
