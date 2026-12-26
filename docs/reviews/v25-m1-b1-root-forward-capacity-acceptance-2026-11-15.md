# Root forward capacity acceptance — 2026-11-15

## 性质

本文件是 root 对 B1 WI3 **前向容量方法和数值 R** 的静态接受，不是对 r12 包的接受，不是生产 launch，不是 B1 release，不是 M1 完成。它允许实施者用已接受的 C_fwd/R 渲染最终生产 consumer；最终生产字节仍须独立审查和 root 静态接受。

## 输入与独立复核

- Oracle 裁决：`docs/reviews/v25-m1-b1-wi3-capacity-oracle-reconciliation-2026-11-15.md`。
- 独立审查：session `88BE642D-A508-46D5-BAD7-7C3C8C935C78`，结论 `REJECTED`（包级），但算术、r11 原字节、writer→row、`AUDIT-DISPATCH` schema、seal/index 链通过；阻断为 accepted-R 生产门、实际 dispatch writer、postrun writer 未冻结、source guard 未接入捕获读取。
- r11 原字节：`CAPACITY.json` 13399/`34c4ec92…`；`MEASUREMENT-RECIPE-v2.json` 89660/`a4c42464…`；`MEASURE-CAPACITY.py` 9597/`d0c8c958…`；`MEASUREMENT-RESULT.json` 94608/`beed5669…`；`BLOCKER-FACTS.json` 23885/`933fada7…`。

## 接受的数值

```text
B_fwd = raw_B + 96 + 131072
A_fwd = raw_A + 16384 + 262144
D_fwd = raw_D + 16384 + 262144
C_fwd = max(B_fwd, A_fwd, D_fwd)
R     = C_fwd + 168787968
```

| lane | raw B | raw A | raw D | B_fwd | A_fwd | D_fwd | C_fwd | R |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| full1 | 2300593429 | 2307383296 | 2309124096 | 2300724597 | 2307661824 | 2309402624 | 2309402624 | 2478190592 |
| full2 | 2300593429 | 2309021696 | 2310139904 | 2300724597 | 2309300224 | 2310418432 | 2310418432 | 2479206400 |

- 96 = 2×48B claim 逻辑；16384 = 2×4096×2 claim reserve；131072 = `AUDIT-DISPATCH.json` 逻辑 cap；262144 = 2×131072 allocated/free reserve。
- 262144 只进 A/D，不进逻辑 B；131072 只进 B，不在 NORMAL membership 重复收费。
- D_fwd 是预算合成值，不是新的 free 观测；16384/262144 不是数学上界；未重测。
- payload 168787968 及原 writer/publish/device 适用域不变。

## 接受条件（最终生产字节必须满足）

1. 生产 consumer 必须接受本文件所代表的 accepted R（`independently_accepted=true`、`method_adopted_by_root=true`），不得再要求 `accepted is not True`；candidate preview 与 final production entry 必须分开。
2. 必须存在实际 `AUDIT-DISPATCH` writer：先 schema validate，再在 `O_EXCL` 前做 131072 cap 预检；超限不创建/不截断；cap 控制必须打这个 writer，不得用 schema 非法对象冒充 cap。
3. postrun writer（至少 `POSTRUN-ADMISSION.json`、`POSTRUN-ACTUAL.json` 和 dispatch 的 root writer）必须冻结路径、schema、cap、生命周期，并进入最终 pins；不能只留 recipe 行。
4. source zero-growth guard 必须接入实际捕获读取路径；只在 consumer 里断言常数不算。append/truncate/identity/out-of-bounds 必须具名拒绝或 UNKNOWN；128MiB snapshot 行和 8MiB line cap 不混用。
5. 最终 render 必须使用本文件的 SHA 作为 root acceptance pin；最终 seal/index 必须列本文件、全部 writer 和 guard。
6. 独立审查者复核最终字节；root 另签最终包静态接受后，才可进入 FULL1 fresh F−R 和生产门。

## 边界

- `production_authorized=false`；FULL1/FULL2 未启动；无 lane authority；无 Git；B1 UNVERIFIED；M1 INCOMPLETE。
- 本文件不改变 source aggregate `755b8a9456b1bdca20553d296d77752695ff321ddbe5aa6e85806b81a37fa5dd`、source750/closure46、q05/fresh278 已接受域。
- 任何新失败保留原件并停为 BLOCKED/UNKNOWN，不自动补测、不扩名额、不改 writer 语义。
