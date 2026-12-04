# v26-Z5 transaction boundary contract — conformance matrix

更新：2026-12-04。实施范围：`v26/contracts/transaction-boundary-v1.md`、`transaction-boundary-v1-walkthrough.md`、`transaction-boundary-v1-q-new.md`、`check_transaction_boundary_v1.py`。合同签章为 `v0-draft`。

结构 gate：`python3 v26/contracts/check_transaction_boundary_v1.py` 于 2026-12-04 复跑 **exit 0**；输出：`transaction-boundary-v1 structural check OK`，checked `9 base rules + L-Raise, 46 TB clauses, 8 Q-new items`。

digest 核验：按文件头规则移除“本合同正文”表行后计算 canonical UTF-8/LF SHA-256，结果 `7ea431c660fbf898eb740483579085bcd4d918be8cc9178e237d1bbdf32ecc02`，与合同及 roadmap §9 登记一致。

| 合同要求 | 实现与当次证据 | 结果 |
|---|---|---|
| 五章/走查/Q-new 成文 | 三个文档与 structural checker 均存在 | PASS |
| 事务树、错误边界、结局、重试保守形状 | checker 覆盖 9 base rules + L-Raise 与 46 个 TB 条款编号 | PASS |
| 四场景/交错覆盖 | checker 机检 walkthrough 结构、SQL block 形状与 W4 笛卡尔叶 | PASS |
| Q-new 唯一 canonical 台账 | 8 项连续编号、状态 open、优先级与阻塞边界登记 | PASS |
| digest 快照冻结 | 2026-12-04 重算结果与既有 digest 完全一致 | PASS |
| SQL_LOAD_ORDER | 未新增 SQL | N/A |

## 证据边界

`check_transaction_boundary_v1.py` 是 **document-structure checker, not a semantic proof**。exit 0 只表示结构、覆盖与引用形状可机审，不证明事务语义正确。`v0-draft` 冻结的是当前内容快照，不是 owner 已终审的语义冻结版。
