# V25 E0 — EGM 设计重写与归档裁决

日期：2026-12-07 · 状态：**E0 完成，ready-for-deep-plan** · 范围：设计文档与存档标识；不含生产实现批准

## 1. 交付物

- 当前设计：[V25 外部执行核心设计](../designs/v25-external-execution-core-design-2026-12-06.md) v25-core-design-r4；
- 存档索引：[V25 历史资料存档索引](../designs/v25-archive-index-2026-12-06.md)；
- 旧 Rust control pump 设计/计划、旧 execution host core、旧 process backend contract、M0 README 均已增加 ARCHIVED 或 SUPERSEDED/REFERENCE 标识；
- V26 r2 下游对旧 V25 合同的精确引用已更新为新设计入口。

## 2. EGM 审查过程

| 轮次 | reviewer | 结果 |
|---|---|---|
| 5 | egm-design | ok；3 blocker |
| 5 | egm-structural | ok；4 blocker |
| 5 | egm-codebase-details | ok；6 blocker |
| 5 | egm-zoom-out | timeout；不计通过 |
| 5 | egm-implementation-readiness | timeout；不计通过 |
| 6 | egm-design | timeout；不计通过 |
| 6 | egm-structural | timeout；不计通过 |
| 6 | egm-codebase-details | ok；1 blocker + 3 major |
| 7 | egm-codebase-details | ok；blocker=0，verdict=ready-for-deep-plan |

报告位置：`.egm/reports/5/egm-*-5.md`、`.egm/reports/5/egm-codebase-details-6.md`、`.egm/reports/5/egm-codebase-details-7.md`。

超时 lane 未被当作同意；最终 ready 结论来自完成 reviewer 的实质复核，并结合仓库事实核对。

## 3. 已关闭的主要问题

1. 持久 ExecutionRecord 与一次性 DispatchPermit 分离；
2. current authorization fence 与原 attempt identity/fence 分离；
3. outcome、RECEIPTED、SETTLED/UNKNOWN_DEBT 的显式迁移；
4. claim/intent 与 boundary 的独立短事务及 COMMIT 回执丢失重读；
5. OwnerIncarnation、authorization_expiry、admit_after 与 A→B→C quarantine；
6. IdleGuard 连接集合、独占临界区和 fail-closed；
7. Clock 采样点、RTT、monotonic elapsed 的保守公式；
8. 自包含 `v25-process-invoke-v1` 请求/响应/分类表；
9. 与 V24 stderr/meta 策略的具名差异；
10. 语言无关 core 与未来 PostgreSQL adapter 的边界；
11. E0 默认值与 E1–E4 出口；
12. ticket_digest 自引用修正；
13. 历史资料归档与下游引用清理。

## 4. 留给 RepoPrompt Deep Plan 的 non-blocker 项

Deep Plan 首批交付必须包含：

1. conformance manifest/receipt/覆盖矩阵的最小机器可读 schema；
2. process descriptor 的 canonical digest 精确输入；
3. E2/E3 fault-injection 清单与 harness 接口；
4. 全仓旧 V25 合同引用检查及 E0 证据登记。

这些项已写入新设计 §16，不得推迟为实现期自由选择。

## 5. 边界

- 本裁决不授权生产 schema、角色、V24/V26 表复用或真实集成；
- 不恢复旧 V25 M1–M3；
- 不把旧 C2 WIP 当作实现基线；
- E1–E3 只交付 core port-conformant reference 实现；E4b 必须等待 V26 Fiber 逻辑合同完成。
