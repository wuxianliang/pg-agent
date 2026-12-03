# v26 contracts 证据索引

本目录归 Z 线合同工件使用；跨目录共享文件按 roadmap §6 的追加纪律维护。

## Z5：事务边界合同（v0-draft）

| 工件 | 作用 |
|---|---|
| `transaction-boundary-v1.md` | 五章事务边界合同：事务树 BNF、九规则包络、三态/五结局、UNKNOWN 身份、MVCC-pin/CAD lease 映射 |
| `transaction-boundary-v1-walkthrough.md` | W1/W2/W3/W4 可复审交错表、W2 n+1 续跑覆盖、W4 决策树覆盖、真实修订日志 |
| `transaction-boundary-v1-q-new.md` | 连续编号的 Q-new-Z5-N 设计空白清单，附倾向答案与理由 |
| `check_transaction_boundary_v1.py` | 结构机检脚本；从仓库根运行：`python3 v26/contracts/check_transaction_boundary_v1.py`，退出码 0 为通过 |

状态：`v0-draft` 内容快照已冻结并登记 roadmap digest；它仍是草案签章，下游引用自动继承草案地位。Z5 的 A1/A2a/A3/A4a 前置阻塞按本快照解除，但不解除下游对 Q-new/N-Z5 升版级联的跟踪义务。
