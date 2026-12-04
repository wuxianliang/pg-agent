# v26-Z5 transaction boundary contract — conformance matrix

更新：2026-12-05。实施范围：`v26/contracts/transaction-boundary-v1.md`、`transaction-boundary-v1-walkthrough.md`、`transaction-boundary-v1-q-new.md`、`transaction-boundary-v1-owner-decisions-2026-12-05.md`、`check_transaction_boundary_v1.py`、`check_transaction_boundary_v1_owner_decisions.py`。基线合同签章仍为 `v0-draft`；2026-12-05 新增的是精确 owner-decision addendum/overlay，不是完整 merged v1 contract。

结构 gate：

- `python3 v26/contracts/check_transaction_boundary_v1.py` 于 2026-12-05 复跑 **exit 0**；输出：`transaction-boundary-v1 structural check OK`，checked `9 base rules + L-Raise, 46 TB clauses, 8 Q-new items`。
- `python3 v26/contracts/check_transaction_boundary_v1_owner_decisions.py` 于 2026-12-05 实跑 **exit 0**；输出：`transaction-boundary-v1 owner-decision structural check OK`，checked `v0 digest preserved, 8 owner-decided Q-new rows, 32 OD decision clauses`。

digest 核验：按文件头规则移除“本合同正文”表行后计算 canonical UTF-8/LF SHA-256，结果 `7ea431c660fbf898eb740483579085bcd4d918be8cc9178e237d1bbdf32ecc02`，与冻结 v0-draft、roadmap §9 原登记及 owner-decision addendum 基线一致；本次没有原地改写冻结 v0。

| 合同/closeout 要求 | 实现与当次证据 | 结果 |
|---|---|---|
| v0 五章/走查/Q-new 成文 | 三个 v0 文档与 structural checker 均存在；v0 checker exit 0 | PASS |
| v0 事务树、错误边界、结局、重试保守形状 | v0 checker 覆盖 9 base rules + L-Raise 与 46 个 TB 条款编号 | PASS |
| v0 四场景/交错覆盖 | v0 checker 机检 walkthrough 结构、SQL block 形状与 W4 笛卡尔叶 | PASS |
| v0 digest 快照冻结且不被回写 | 2026-12-05 owner checker 重算 digest 与冻结值一致 | PASS |
| Q-new 唯一 canonical 台账 | `transaction-boundary-v1-q-new.md` 保持 8 项连续编号；每行状态 `owner-decided`、日期 `2026-12-05`、落盘位置指向 OD 条款 | PASS |
| owner-delegated Oracle provenance | 台账与 addendum 均记录 owner 授权、导出路径、Oracle group/end marker、最初详细 lane 失败/compact claude lane 无实质裁决、gpt lane 单详细 lane partial evidence、非 unanimous consensus | PASS |
| Q-new 裁决保守落盘 | addendum 逐项包含 OD-Z5-1..8；structural checker 覆盖 inverse_failed 禁止静默跳过、unknown 不自动重试、缺失证据不推未提交、观测域隔离、受信 host/pump-only 写入口、late fence/retention 条件 | PASS_STRUCTURE |
| 精确 supersession 关系 | addendum §2 逐项列出 superseded/refined v0 位置；§13 明确未合并事项 | PASS_STRUCTURE |
| 完整 v1 合同正文+walkthrough 合并 | 未执行；addendum 是有意选择的精确 overlay，避免把 46 条 TB 条款与 W1–W4 伪合并 | OPEN_DEBT |
| roadmap §9 升版登记与受影响 plan 标注 | 未执行；roadmap/risk register 按任务边界归其他 agent/后续级联，本文件只记录事实 | OPEN_DEBT |
| SQL_LOAD_ORDER | 未新增 SQL | N/A |
| 语义正确性证明 | 两个 checker 都是 document-structure checker, not semantic proof | NOT_CLAIMED |

## 证据边界

`check_transaction_boundary_v1.py` 与 `check_transaction_boundary_v1_owner_decisions.py` 都是 **document-structure checker, not a semantic proof**。exit 0 只表示结构、覆盖、digest 保持、canonical 状态和保守关键词可机审，不证明事务语义正确，也不证明观测域隔离、archive/tombstone 或外部条件执行证据在物理实施中可行。`v0-draft` 冻结的是原内容快照；2026-12-05 addendum 是 owner-delegated Oracle adjudication 的精确 overlay，当前下游必须引用「v0-draft + addendum」组合，且不得声称 Q-new 已 `contract-updated`。
