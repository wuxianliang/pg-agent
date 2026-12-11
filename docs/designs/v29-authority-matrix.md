# V29 Authority Matrix（G0 freeze candidate）

| 项 | 值 |
|---|---|
| 日期 | 2026-12-12 |
| 状态 | G0 冻结候选；待 owner 签认；签认前不是只读合同 |
| 上游 | 主设计 §10、§11、§13.2–§13.3、§17.2 |

## 1. 角色与数据库主体

| role | 用途 | 禁止 |
|---|---|---|
| `v29_migration_admin` | 唯一 migration owner；执行 0001–0006 | 业务读写 |
| `v29_cordis_executor` | Cordis command executor；写组合面、Request、debt、readiness | 直接写 V25 ledger |
| `v29_exec_owner` | V25OwnerRuntime/OwnerLedgerPort | 改写 Cordis effect/run 终态 |
| `v29_obligation_service` | ExternalObligationService 唯一写者 | 直接执行外部 IO |
| `v29_runtime` | Agent Runtime projection/outbox、读公共快照 | 写 SessionBinding/Request 权威表 |
| `v29_operator` | L4 operator verbs | 绕过 API 直写表 |
| `v29_loader_admin` | install/approval/policy 管理 | 运行时代理权限 |
| `v29_readonly` | 审计/诊断只读 | 任何写 |

插件不持 PG 凭据。所有 SECURITY DEFINER 函数必须固定 `search_path`，只暴露批准 method，不返回裸连接。

## 2. Schema ownership

| schema | owner | 内容 | 写者 |
|---|---|---|---|
| `v29_cordis` | `v29_cordis_executor` | lifecycle/pin/effect/event/run/Request/SessionBinding/SuccessorReadiness/debt/policy/approval | 对应唯一权威入口 |
| `v29_exec` | `v29_exec_owner` | V25 ledger/boundary/settle/evidence index/ExternalObligation/ToolResultRecord/compensation_attempts | LedgerPort、OwnerLedgerPort、ExternalObligationService |
| `pgagent_wasm` | wasm extension owner | WASM catalog/artifact/step/query log | pgagent_wasm executor |
| `v29_migrations` | `v29_migration_admin` | 唯一 version ledger | migration orchestrator |
| `v29_obs` | `v29_runtime` | 可重建 projection/outbox | runtime projector；不是权威事件源 |

## 3. 跨层写者/提交点矩阵

| 事实/提交点 | 权威写者 | 同事务事实 | 禁止 |
|---|---|---|---|
| Cordis effect 创建/settlement | Cordis command executor | effect receipt/event | 独立改写外部 outcome |
| V25 intent/claim | LedgerPort | intent+CAS fence+obligation generation CAS | 迟到 claim 越过 resolved_not_sent |
| V25 boundary | LedgerPort | boundary+permit consume | 事务内外部 IO |
| V25 outcome receipt | OwnerLedgerPort | outcome receipt | 用 settle 代替 receipt 写入 |
| V25 settle | LedgerPort | settlement | 改写 original identity |
| 原 obligation 状态 | ExternalObligationService | 状态迁移+generation | adapter/operator 直写 |
| compensation admission | ExternalObligationService | attempt+预算+失败回执 | ACK 丢失后同键二次扣预算 |
| compensation boundary | LedgerPort + Service | boundary+approval consume | 与 approval revoke 无共同行锁 |
| Cordis run/debt/ready/successor | Cordis command executor | 同一 run 锁内重验 | 锁外 ready=true |
| event seq | event_allocator 写事务 | global_seq 分配顺序=提交顺序 | projection 决定命令合法性 |

## 4. Migration 映射

固定顺序：`0001_cordis_base → 0002_cordis_lifecycle → 0003_exec_base → 0004_exec_runtime → 0005_runtime_projection → 0006_wasm`。

| migration | 必须包含 | 不得包含 |
|---|---|---|
| 0001_cordis_base | schema、event_allocator、基础 identity/compensation policy/operator approval | V25 ledger |
| 0002_cordis_lifecycle | install/fiber/episode/contribution/pin/effect/event/run/debt/Request/SessionBinding/SuccessorReadiness | 独立 v29_session schema |
| 0003_exec_base | V25 execution/boundary/settle/evidence index、ExternalObligation、compensation_attempts | FakeLedger 生产路径 |
| 0004_exec_runtime | ToolResultRecord、owner/runtime 支撑表 | Cordis 组合写 |
| 0005_runtime_projection | `v29_obs` projection/outbox | 权威 SessionBinding/Request |
| 0006_wasm | pgagent_wasm catalog/artifact/step/query log | 外部执行权威 |

`v29_migrations.schema_migrations(version,name,digest,applied_at)` 是唯一 ledger；DDL 与 marker 同事务。digest 不匹配、未知更高版本、partial marker、跨 schema 依赖缺失均 fail-closed。

## 5. GRANT / SECURITY DEFINER 矩阵

| 对象 | migration_admin | cordis_executor | exec_owner | obligation_service | runtime | operator | loader_admin | readonly |
|---|---|---|---|---|---|---|---|---|
| v29_migrations | RW | - | - | - | - | - | - | R |
| v29_cordis 权威表 | DDL | RW | - | 必要逻辑读 | R | API-only | 管理写限定 | R |
| v29_exec 权威表 | DDL | - | RW | RW obligation | R | API-only | - | R |
| v29_obs | DDL | - | - | - | RW | - | - | R |
| pgagent_wasm catalog | DDL | - | - | - | R | - | 管理写限定 | R |

`R/W` 只表示最高能力；生产路径应尽量通过 SECURITY DEFINER API 暴露窄方法。任何 role 不得继承插件或 provider 凭据。

## 6. G0 vectors

| vector | 通过条件 |
|---|---|
| AM-ROLE-001 | 插件/process 环境无 PG/provider secret |
| AM-SEARCHPATH-001 | SECURITY DEFINER search_path 固定且不接受调用者注入 |
| AM-MIG-001 | digest 错/partial marker/未知高版本 fail-closed |
| AM-MIG-002 | runtime projection migration 不含权威 SessionBinding/Request |
| AM-WRITER-001 | receipt 写者与提交点矩阵无第二写者 |
| AM-CROSSLAYER-001 | compensation attempt、原 obligation、Cordis effect/run/debt 的写者与主设计 §17.2.11 一致 |
