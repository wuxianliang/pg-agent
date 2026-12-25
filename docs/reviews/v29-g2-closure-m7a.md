# V29 G2 closure — M7a command error detail v2

日期：2026-12-25。结论：**M7a COMPLETE**；M7 三条 coeffect TAMPER-OOB lane 已通过公开 `SqlCommandPort`，M7 矩阵整体 exit 0。不是 G2-Core/integrated closure 结论。

Base：`rp/v29-g2-closure` at `d8f1760`。Authority: [deep plan §7a](../plans/v29-g2-closure-deep-plan-2026-12-25.md#7a-m7acommand-error-detail-合同-prerequisite)、[Command Error Detail v2](../designs/v29-g2-command-error-detail-v2.md)。

## 1. 修复

M7 已证明真实 SQL 对 coeffect tamper/out-of-bounds 返回 canonical `receipt_conflict`，detail 为 `{reason:"pin_drift",key:<service-key>}`，且完整 snapshot 零写；M2 validator 只接受 `{}` 或 `{reason}`，导致公开 port 返回 `invalid_reply`。

M7a 仅扩展客户端 error-detail union：

- `{}`；
- `{reason:string}`；
- 精确 `{reason:string,key:<non-empty string>}`。

其它键、类型、空 key、缺 reason 均拒绝。SQL/DDL、错误码、disposition、claim、replay、success `ready_effects` 和事务语义不变。

## 2. 证据

| 命令 | 实际结果 |
|---|---|
| `test_m2_command_port.py` | exit 0，340 static cases |
| `test_m2_command_port.py --live` | exit 0，610 total / 266 live；`listener_ready_effect=true` |
| `test_g2_core_matrices.py` | exit 0，6345 static cases |
| `test_g2_core_matrices.py --live` | exit 0，`command=87 coeffect=12 bypass=3630 incomplete=0`，3729 lanes，4976 live cases，cleanup=pass |

三条 `CO-*-TAMPER-OOB` lane 现在要求：

1. 公开 port 返回 canonical `receipt_conflict`，detail 含正确 `reason` 与 `key`；
2. 完整 ordered snapshot 字节不变；
3. direct SQL replay 与 port 回复逐字节一致且零写；
4. frozen pin row 保持不变。

M2 新增正例与 wrong type、empty key、extra key、missing reason 负例。M7 manifest 的 source pins 已按最终实现重算。

## 3. 边界

- 不把 detail 当成功或授权 token。
- 不改变 M5a success-reply union。
- M7 的 D-G2-10 closed、D-G2-15 accepted_C、D-G2-18 accepted_C、D-G2-17 closed 状态见更新后的 M7 review。
- M8 successor integrated lanes 与 M9 cross-coverage v2 仍待交付。
