# v26-Z0：工具链 lockfile —— 一切「钉死版本」的统一钉死之处

日期：2026-12-03 · 状态：**未开工** · 前置：无（最前置，立即可启动） · 路线索引：`docs/plans/v26-roadmap-index-2026-12-03.md`

## §1 范围

Oracle 审查遗漏项-1 的落实：Z1a/Z1b/Z2/Z3/Z4/B 线都要求「钉死版本」，但分散在各 plan 里自封口径会产生互相矛盾的版本。本 plan 产出唯一权威 lockfile。

**产出物**：

```
v26/toolchain-lock.toml    # 唯一权威版本表
v26/z0/verify.py           # 实测安装验证脚本
```

**非目标**：不安装/升级任何系统级软件（只验证与记录；环境准备是 owner 运维动作）；不约束 v24/v25 既有线的版本。

## §2 lockfile 内容要求

每项记录：版本号、获取途径、安装验证命令、验证输出摘要、用途说明（哪些 plan 消费它）：

| 键 | 消费方 |
|---|---|
| postgresql（版本 + 关键 configure 选项） | Z1b/Z3/Z4/A/B 全部 |
| wasm-tools | Z1a |
| rust toolchain（rustc/cargo） | Z2/Z3/C 线 |
| pgrx（候选版本——Z3 探针用，不代表已选） | Z3 |
| wasmtime crate 版本 / wasmtime-c-api 版本（候选） | Z3/Z4/C 线 |
| swift toolchain（含 Embedded/wasm SDK 版本） | Z2/D1 |
| duckdb / sitting_duck | B 线 |
| python / uv（harness 运行时） | 全部 |

版本选择原则：**优先已发布 ≥7 天的稳定版**；任何一个键若本机实测装不上，lockfile 如实记 `unavailable` 并说明——这本身就是下游 plan 的输入（例如 wasmtime-c-api 不可得直接影响 Z3 候选评估），不得留空待猜。

## §3 里程碑与 gate

### M1：lockfile 成文 + 实测验证

| Gate | 内容 | 通过条件 |
|---|---|---|
| `uv run python v26/z0/verify.py` | 逐键执行验证命令，比对实测版本与 lockfile 声明 | 全部一致或如实登记 `unavailable`/偏差；任一不一致即红 |
| 覆盖机检 | 上表八个键无缺失 | 键齐全 |

### M2：下游引用纪律

| Gate | 内容 | 通过条件 |
|---|---|---|
| 引用检查 | Z1a/Z1b/Z2/Z3/Z4 plan 正文中的版本引用全部指向 lockfile（grep 无散落版本号硬编码——plan 里允许出现的版本数字只在引用示例中） | 机检过 |

## §4 关键纪律

1. lockfile 升版走与合同相同的归口纪律（roadmap §9）：升版登记原因与受影响下游。
2. 本 plan 只钉**开发与验证环境**；生产部署版本政策（wasmtime CVE 跟进节奏等）是 pgwasm 设计 §15 的运营义务，不在此文件。

## §5 停止条件

- scratch PG 无法在本机建立（任何版本）→ 停止上报：Z1b/Z3/Z4/B 线全部阻塞，这是环境前置问题不是 plan 问题。
