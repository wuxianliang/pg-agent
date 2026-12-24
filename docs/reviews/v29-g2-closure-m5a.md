# V29 G2 closure — M5a advance reply contract v2

日期：2026-12-25。结论：**M5a COMPLETE for the narrow reply-contract prerequisite**；M5 仍需重跑 listener-bearing upgrade gate，本记录不宣称 M5 或 G2 关闭。

Base：`rp/v29-g2-closure` at `c9f1b1a`。Authority: [deep plan §3a](../plans/v29-g2-closure-deep-plan-2026-12-25.md#3a-m5aadvance-reply-合同-prerequisite)、[Command Reply v2](../designs/v29-g2-command-reply-v2.md)。运行目录为 worktree root；live 使用 disposable PostgreSQL 18.4，无真实 provider/network IO。

## 1. 修复内容

`SqlCommandPort` 的成功回包校验器原先把 schema 实际产生的 `ready_effects` 一律视为 closed union 外字段。M5 的 listener-bearing activation continuation 因此被 `_LockedCommandExecution` 在 commit 前拒绝。

M5a 只扩展客户端校验，不改 SQL/DDL、request bytes、effect identity、disposition、replay、claim、error code 或 listener reducer：

- 基础成功字段仍为 `v/disposition/effect_id/emitted/revision/claim`，`reason` 仍为可选 text。
- `ready_effects` 现在可选；缺省保持普通 command 原字节形状。
- 存在时必须是 array，每项恰为 `{effect_id, kind}`；ID 为 canonical UUID、kind 为 `listener_call`、不重复、且属于 `emitted`。
- 错误回包仍为原 `{v,error}` 闭集，不允许 `ready_effects`。
- 任何形状错误均为 `invalid_reply`，commit 前 rollback，不重试、不发布成功。

## 2. Gate 证据

以下命令均从 repo root 串行实跑，exit 0：

| 命令 | 实际结果 |
|---|---|
| `.venv/bin/python v29/tests/test_m2_command_port.py` | `[passed] v29 m2 command port checks; cases=311; live_cases=0; live=no` |
| `.venv/bin/python v29/tests/test_m2_command_port.py --live` | `[passed] v29 m2 command port checks; cases=581; live_cases=266; live=yes` |
| `.venv/bin/python v29/tests/test_m3_dispose_driver.py --live` | `[passed] v29 m3 dispose driver checks; static_cases=187; live_cases=77; live=yes; cleanup_proof=true,true,true; exit_code=0` |
| `.venv/bin/python v29/tests/test_m3_dispose_recovery.py --live` | `[passed] v29 m3 dispose recovery checks; static_cases=37; live_cases=293; live=yes; cleanup_proof=true,true,true,true; exit_code=0` |

M2 live 额外 marker：

```text
ordinary_command_v1_union=true listener_ready_effect=true
```

静态正例覆盖 absent/empty/one/multiple unique listener 形状；负例覆盖 null、wrong type、item 形状、缺键、多键、wrong kind、noncanonical UUID、duplicate、outside emitted、error reply 携带字段及非 canonical bytes。Live 通过真实 host listener install/activation continuation 证明非空 `ready_effects` 指向 `emitted` 中真实存在的 ready `listener_call` 行，同时普通 command reply 保持原 v1 key union。

M3 driver/recovery 证明共享 locked primitive 与 stored-response validation 未回归；cleanup proof 全部 true。

## 3. 边界与后续

- 本修订不证明 listener 可执行、不证明 M5 upgrade、不证明 G2-Core/integrated closure。
- M5 的未提交实现与 `docs/reviews/v29-g2-closure-m5.md` 保持原状；必须在 M5a 提交后重跑 listener-bearing `test_g2_upgrade_switch.py --live`。
- `uv.lock` 的本地解析漂移不属于 M5a，未暂存、未提交。
