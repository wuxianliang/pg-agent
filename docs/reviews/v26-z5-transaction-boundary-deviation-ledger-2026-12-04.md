# v26-Z5 transaction boundary — deviation ledger

更新：2026-12-04。状态：结构 gate 当前 **PASS / exit 0**，digest 快照核验一致；语义终审仍待 owner。

| ID | 偏差 / 边界 | 状态 / 处理 |
|---|---|---|
| DEV-Z5-1 | 合同为 `v0-draft`；digest 冻结只是内容快照冻结 | OPEN_OWNER；Q-new/N-Z5 owner 归并后按 roadmap §9 升版并重审影响面 |
| DEV-Z5-2 | 8 个 Q-new 全部 open | OPEN_OWNER；canonical 台账为 `v26/contracts/transaction-boundary-v1-q-new.md`，本文件不复制正文 |
| DEV-Z5-3 | 19 条 N-Z5 是合同新增保守裁决，不是上游设计稿原文事实 | OPEN_FUTURE；下游引用 v0-draft 自动继承草案地位 |
| DEV-Z5-4 | v1 禁止同树自动重试，是保守 lane 2 裁决 | RECORDED；lane 1 后半输出不完整，缺失章节未作为证据 |
| DEV-Z5-5 | 外部/provider 逆不伪装跨系统原子性 | RECORDED；采用 intent → control boundary → 事务外 compensation → settle/reconcile |
| DEV-Z5-6 | structural checker 不是语义证明 | RECORDED；不得把 exit 0 表述为完整事务正确性验证 |
| PROC-Z5-1 | Z5 session 开始时 Z0 artifact 尚未落盘，依赖由协调者人工补齐 | RECORDED；后续用 roadmap 执行状态表降低人工依赖 |

## Q-new 阻塞提醒

Q-new-Z5-3 建议在 A2a/A4a 前优先裁决；Q-new-Z5-1/2 阻塞 A4a/A2b/A4c 深入；Q-new-Z5-5/7 阻塞 process/acquisition 接缝；Q-new-Z5-8 阻塞 provider/外部逆实施。Z1a/Z1b 不被这 8 项阻塞。
