# V29 EGM 设计评审记录

日期：2026-12-09

目标：[V29 多语言 Cordis 插件 Agent 系统设计](<../designs/v29-multilang-cordis-agent-2026-12-09.md>)

## 结论

**设计级评审完成，V29 可进入 G0 Reference Freeze；不是实现授权。**

EGM Stage 5–9 发现的主要架构与合同问题已在设计正文中处置。剩余实现就绪度项均为 G0 必须冻结的合同、schema、角色、向量和平台细节，不应在 G0 之前由实施者自行决定。

## 阶段结果

| 阶段 | 结果 | 主要处置 |
|---|---|---|
| Stage 5 Zoom-out | 3 blocker 已关闭 | 父事务不能回滚 V25 外部效果；unknown listener 必须终止记账；PG 语义权威与字节存储分离 |
| Stage 6 Comprehension | 无 blocker；timeout 不计通过 | ExternalObligation、SessionBinding/Request 单写者、closed envelope、run/operator 合同、debt/outcome/identity |
| Stage 7 Design/Structural | blocker 已关闭；style 通道曾失败 | 备选方案、create-before-claim、V25OwnerRuntime、terminal 不可变、query snapshot、process wire、DriverPort、多语言最小集 |
| Stage 8 Zoom-out | 1 major 已关闭 | Provider Gateway 增加 `responded_error` |
| Stage 9 Implementation/Codebase/Style | 设计可交接 G0；实现细节登记为 G0 条件 | approval boundary 原子重验、reservation、outbound frame、permit vendor、runtime/cwd 信任、additive migration、精确文件边界 |

## 关键设计裁决

1. V29 从零构建，不物理合并 V24–V28。
2. Cordis 是唯一组合权威；pgagent_wasm 是库内多语言执行层；V25 是所有外部/process IO 的唯一纪律。
3. V25 外部 child 在 committed boundary 后不属于父 PG 事务回滚域。
4. `ExternalObligation` 在 V25 claim 前独立提交，父回滚后仍可对账。
5. SessionBinding、Request、SuccessorReadiness 归 Cordis；Runtime 不持有第二套持久权威。
6. 首发多语言最小集为 C17、Rust、JS/TS；C++20 推荐扩展，Swift 延期。
7. G5 只冻结 zero-import core world；G7 才开放 host import/capability/reentry。
8. 首版为受信插件体系，不承诺多租户敌对沙箱、多主机或外部 exactly-once。

## G0 必须冻结

- `v29-exec-seam/v1` 逐方法 JSON Schema 与 vectors；
- `v29-obligation-api/v1` 字段、状态、CAS、replay/conflict；
- `0001`–`0006` migration 与 exact SQL/列/约束/角色映射；
- 完整 V25 vendor 源清单与 permit custody/FFI API；
- PostgreSQL role/GRANT/SECURITY DEFINER/search_path 矩阵；
- G0–G8 gate 命令、vector manifest、receipt/coverage schema；
- G3 平台、UID、trusted-root 与原子路径校验方案；
- evidence 保留与 restore drill 判据。

## 通道限制

Stage 6 与 Stage 9 style 出现过 reviewer timeout；timeout 未被视为通过。早期同名但目标为 V27/V24/v15 的 stale 报告已排除。详细报告位于 `.egm/reports/5`–`.egm/reports/9`，其中 V29 有效报告均在 frontmatter 标明本设计目标路径。
