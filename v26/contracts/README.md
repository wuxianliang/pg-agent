# v26 contracts 证据索引

本目录归 Z 线合同工件使用；跨目录共享文件按 roadmap §6 的追加纪律维护。

## Z5：事务边界合同（v0-draft + 2026-12-05 owner-decision addendum）

| 工件 | 作用 |
|---|---|
| `transaction-boundary-v1.md` | 五章事务边界合同：事务树 BNF、九规则包络、三态/五结局、UNKNOWN 身份、MVCC-pin/CAD lease 映射 |
| `transaction-boundary-v1-walkthrough.md` | W1/W2/W3/W4 可复审交错表、W2 n+1 续跑覆盖、W4 决策树覆盖、真实修订日志 |
| `transaction-boundary-v1-q-new.md` | 连续编号的 Q-new-Z5-N canonical 台账；2026-12-05 已登记 owner-delegated Oracle adjudication，状态为 owner-decided、尚未 contract-updated |
| `transaction-boundary-v1-owner-decisions-2026-12-05.md` | Q-new-Z5-1..8 的精确 owner-decision addendum/overlay；与 v0-draft 合并阅读，明确列示 supersession 与未合并债务 |
| `check_transaction_boundary_v1.py` | v0 结构机检脚本；从仓库根运行：`python3 v26/contracts/check_transaction_boundary_v1.py`，退出码 0 为通过 |
| `check_transaction_boundary_v1_owner_decisions.py` | owner-decision addendum 结构机检脚本；从仓库根运行：`python3 v26/contracts/check_transaction_boundary_v1_owner_decisions.py`，退出码 0 为通过 |

状态：`transaction-boundary-v1.md` 的 `v0-draft` 内容快照已冻结并登记 roadmap digest；它仍是草案签章，下游引用自动继承草案地位，且未被原地改写。2026-12-05 owner-decision addendum 是精确 overlay，不是完整 merged v1 contract 或 roadmap §9 最终冻结。Z5 的 A1/A2a/A3/A4a 前置阻塞按 v0 快照解除，但下游引用 Q-new 相关语义时必须引用「v0-draft + 2026-12-05 owner-decision addendum」组合；完整合同合并、roadmap §9 升版登记和受影响 plan 标注仍是后续债务。
