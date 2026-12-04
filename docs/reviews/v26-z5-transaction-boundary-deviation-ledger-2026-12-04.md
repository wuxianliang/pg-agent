# v26-Z5 transaction boundary — deviation ledger

更新：2026-12-05。状态：v0 结构 gate 与 owner-decision addendum 结构 gate 当前均 **PASS / exit 0**，v0 digest 快照核验一致；8 个 Q-new 已登记为 `owner-decided`，但语义终审、完整合同合并和 roadmap §9 级联仍未完成。

| ID | 偏差 / 边界 | 状态 / 处理 |
|---|---|---|
| DEV-Z5-1 | 基线合同仍为 `v0-draft`；digest 冻结只是内容快照冻结 | OPEN_OWNER；2026-12-05 未原地改写 v0。完整 merged v1、digest 重算/登记和受影响 plan 标注仍待后续 owner/合同升版流程 |
| DEV-Z5-2 | 8 个 Q-new 原全部 open | OWNER_DECIDED_ADDENDUM；canonical 台账 `v26/contracts/transaction-boundary-v1-q-new.md` 已登记 8 行 `owner-decided`/2026-12-05/OD 落盘位置，但状态不是 `merged-in-design`、`contract-updated` 或 `retired` |
| DEV-Z5-3 | 19 条 N-Z5 是 v0 合同新增保守裁决，不是上游设计稿原文事实 | OPEN_FUTURE；下游引用 v0-draft 自动继承草案地位；OD addendum 不改变此事实 |
| DEV-Z5-4 | v1 禁止同树自动重试，是保守 lane 2 裁决 | RECORDED；lane 1 后半输出不完整，缺失章节未作为证据；2026-12-05 OD-Z5-1/OD-GEN-1 继续维持不自动重试 |
| DEV-Z5-5 | 外部/provider 逆不伪装跨系统原子性 | RECORDED；OD-Z5-8 继续采用 intent/control/事务外 compensation/settle/reconcile，并要求对端条件执行可验证证据 |
| DEV-Z5-6 | structural checker 不是语义证明 | RECORDED；两个 checker 的 exit 0 均不得表述为完整事务正确性验证 |
| PROC-Z5-1 | Z5 session 开始时 Z0 artifact 尚未落盘，依赖由协调者人工补齐 | RECORDED；后续用 roadmap 执行状态表降低人工依赖 |
| DEV-Z5-7 | 2026-12-05 Oracle 证据是 partial lane：最初详细 lane 失败；compact claude lane completed 但明确无法独立补齐，只有 gpt lane 给出逐项裁决 | RECORDED_RISK；因 owner 明确委托 Oracle 裁决而登记为 owner-delegated technical adjudication，但不得表述成 unanimous consensus；冲突必须回 owner/design |
| DEV-Z5-8 | 2026-12-05 artifact 是精确 addendum/overlay，不是完整 merged v1 contract | OPEN_MERGE；它是一次性过渡 overlay，不建立永久 addendum registry 先例；仍欠完整版本化合同快照（正文/BNF/规则表/W1–W4/SQL 伪码）、digest 重算登记、roadmap §9 受影响 plan 标注 |
| DEV-Z5-9 | OD-Z5-3 的逐逆物理提交 refinement 以观测域隔离为启用门槛 | OPEN_DESIGN_RISK；若普通 SQL/其他 episode 能读到并依赖补偿前缀，不得宣称精确 refinement；receipt/目标行/普通 SQL 读面与权威审计读面的物理隔离未证明 |
| DEV-Z5-10 | retention window 具体时长、archive/tombstone 字节格式、owner 授权物理载体、外部对端证据格式尚未定义 | OPEN_FUTURE；OD-Z5-6/7/8 只给出保守语义门槛，A 线/完整合同合并必须补齐 |
| DEV-Z5-11 | roadmap 与 risk register 未按本次 Z5 owner-decision closeout 级联 | OPEN_COORDINATION；本次任务边界明确这些文件归其他 agent；工作区可有其他线路并行修改，但不能据此声称 Z5 的 roadmap §9/risk 级联完成 |

## Q-new 阻塞/引用提醒

Q-new-Z5-1..8 不再处于 `open`；但下游只能把它们作为 **owner-decided addendum** 引用。A4a/A2b/A4c/process/provider 相关实施必须同时满足 v0 基线与 OD-Z5 条款，尤其：不得静默跳过 `inverse_failed`；`unknown` 永不自动重试；缺失证据不得推定未提交；逐逆 RetirementTx 的 partial replay 只有在观测域隔离条件下才可宣称 refinement；v1 组合写入口仍仅限受信 host/pump。Z1a/Z1b 不因本 addendum 被要求改 schema；roadmap §9 级联未完成前不得把任何 Q-new 标成 `contract-updated` 或 `retired`。
