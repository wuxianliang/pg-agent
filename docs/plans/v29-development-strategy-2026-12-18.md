---
id: v29-development-strategy
type: operating-strategy
status: active
date: 2026-12-18
---

# V29 开发策略：从「整合路径」到「逐 gate 纵向切片」

> 本文件回答一个问题：在 v24–v27 代码量巨大、V29 又拆成 G0–G8 的情况下，用什么单位表达和推进整合。
> 它不替代 `docs/designs/v29-multilang-cordis-agent-2026-12-09.md`（架构权威），只约束推进方式。
> 与本文件冲突的历史流程工件，按 `docs/plans/v29-personal-governance-reset-2026-12-16.md` 处置。

## 0. 结论

1. **不要写"整合路径"。** 没有一条能写出来的 v24–v27 → v29 路线。正确的表达单位是「每个源文件一条 `port / reimplement / consult / retire` 决策」，按 gate 取视图。路线图是 ledger 的查询结果，不是一篇文档。
2. **当前阻塞不是代码量，是阶梯自锁。** `v29/migrations.py` 把「G1 那一版世界」实现成全局不变量（F1–F16），而设计 §13.4 的写边界不允许 G2 去改这些文件。先解冻，再开发。这是 2026-12-15 之后零产品代码的唯一原因。
3. **EGM + LoopX + RepoPrompt 可以用，且适合这个任务，但粒度必须反转。** 现状是每个 WI 都走一遍三段链，于是链在稳定地生产证据而不是产品（103 个 candidate JSON、0 行 G2 代码）。改成「每 gate 一次 EGM、每 gate 一个 LoopX goal、每 slice 一个 RP workflow」，再配一条预算规则。

## 1. 事实基线（2026-12-18 实测）

| 版本 | 受跟踪文件 | 受跟踪行数 | 说明 |
|---|---|---|---|
| v24 | 254 | 145,812 | 语义核心（`kernel`+`host`+`cordis`+`session`+`sql`）127 个文件 / 61,607 行；`s1–s13` 约 61K 行是 gate 测试；`ui` 21.6K 行 |
| v25 | 230 | 49,772 | `core`/`process`/`owner` 成熟度高（E1 46/46、E2 39/39、E3 27/27） |
| v26 | 6,830 | 59,203,545 | 其中 `w4` 单独 2,056 文件 / 55.2M 行是 evidence JSON 转储；真实语义面 `w6/w7/w8/integration/contracts` ≈ 14.5 万行（含 corpus/fixture） |
| v27 | 48 | 15,067 | 六动词、terminal barrier、fake provider |
| v29 | 31 | 15,754 | 另有 103 个未跟踪 `v29/validation/candidate/*.json`、38 个未跟踪 v29 文档 |

- **按 gate 看的真实整合面是 15–40 个文件**，不是 8,000 个：G2 主要吃 `v24/cordis/{sql,dp6}` + `v24/kernel/contracts.py`；G3 吃 `v25/{core,process,owner}`；G4 吃 `v27/{session,runtime}`；G5/G6 吃 `v26/{w2,w3,w6}`；G7 吃 `v26/w7`；G8 吃 `v24/s7–s9` + `v26/w8`。
- 自 2026-12-15 起**只有 1 个提交**（governance reset）。2026-12-15～17 的产物是 14 份 `v29-fb-*`、4 份 `v29-fv2-candidate-session-c*` 报告和 103 个 candidate JSON；C-4 报告的终态是 `not_proven` + `credit emitted: false`。

## 2. 三个结构性障碍

### P1　粒度错位
「整合路径」被当成一篇要写的文档，所以永远写不完。它实际是一张表：每行一个源文件 + sha256 + 目标 gate + 处置方式 + 目标 v29 路径。按 gate 过滤后每张视图只有十几行。

### P2　阶梯自锁
`docs/plans/v29-g2-foundation-adaptation-2026-12-13.md §4` 的 F1–F16 全部指向同一件事：`v29/migrations.py`、`v29/tests/test_contracts.py`、`v29/cordis/ports.py` 把「1..5 连续 + 6 个固定 step + 34 个 stub + runtime/wasm 不存在」写成全局断言。F15 是致命项：§13.4 允许 G2 只改 `v29/cordis/migrations.py` 和 `README.md`。于是 **G2 需要的修改恰好是 G2 不被允许做的修改**，四个 gate 就卡在这里。

### P3　证据通胀
每出现一个「未能证明」的结果，就再开一个 session、再写一份报告、再冻结一次 digest 链（c2-r1 → c3-wi2-r2 → c4-r2 → c5-r1）。证据从交付物的副产品变成了交付物本身。这条链会把任何 gate 都拖成四天零代码。

## 3. 策略

### 3.1 用 port ledger 代替整合路径

单个 JSON（`docs/plans/v29-port-ledger.json`），每行：

```json
{
  "source": "v24/cordis/sql/41_lifecycle.sql",
  "sha256": "...",
  "gate": "G2",
  "mode": "reimplement",
  "target": "v29/cordis/schema_v2.sql",
  "contract": "cordis-lifecycle-v2",
  "evidence": ["test_cordis_lifecycle.py"]
}
```

- `mode` 只有四种取值，**不允许 TBD**：`vendor`（原样搬 + 改指合同）、`reimplement`（照语义重写，不复用物理表）、`consult`（只读设计意图）、`retire`（明确不复用）。
- 生成方式机械化：`git ls-files` + `sha256sum` 脚本产出骨架，人只填 `gate/mode/target`。`--gate g2` 打印该 gate 的视图。
- 判据：参考实现的测试能在 1 天内改指到 v29 合同 → `vendor`；schema 语义不同（例如 v24 物化表）→ `reimplement`；只有反例/断言价值 → `consult`。
- **反例库优先于实现代码。** `v24/s7–s9`、`v24/cordis/dp6/test_*.py`、`v25/vectors`、`v26/w8` 是断言而不是 schema，移植成本最低、对 gate 通过贡献最大，应当排在各 gate 的第一批。

### 3.2 每个 gate 只交付固定几件产物

沿用 `AGENTS.md` 的里程碑口径，不再新增类别：

1. 一页 contract note（方法闭集、状态迁移、失败语义），**≤ 3 页**；
2. 一个 additive `schema_vN.sql`，并注册进 `SQL_LOAD_ORDER`；
3. 一个单写口模块（Python）；
4. `v29/tests/test_<gate>.py`，在 scratch PG 上 exit 0；
5. conformance matrix + deviation ledger 增量，README 一段。

其余一切都是 debt：写进 deviation ledger 一行，不进本 gate 交付物。**「证据工作」不单独立项。**

### 3.3 Stage 0：解冻阶梯（半天，先做）

| # | 动作 | 落点 |
|---|---|---|
| 1 | 版本策略改为 **sparse reserved hole**：6=wasm、7=G2、8=G3、9=G4、10=G5；ledger 从「1..5 连续前缀」改为「已注册集合 + 显式 `depends_on`」 | `v29/migrations.py`、`v29/{cordis,exec}/migrations.py` |
| 2 | 写边界从「阶段」改为「模块所有权」：`v29/migrations.py` 与 `v29/tests/test_contracts.py` 归当前 gate 共同所有，规则是「**G1 profile 字节不变 + 新 profile 新增**」，而不是「禁止触碰」 | 设计 §13.4 + G2 计划 |
| 3 | 一次性作废 G2-G1R-SCOPE 等 user gate（governance reset 已废止），不重建、不改名、不再等裁决 | `.loopx/goals/*`、G2 报告 |
| 4 | 验收：默认 `accept` 仍绿；`accept --profile g2` 能注册版本 7（空 DDL）；G1 五向量仍 5/5 | gate 命令 |

版本策略选 (a) 而不是「严格连续重编号」：后者要重定义已冻结的 `0006=wasm` 语义和全部历史 receipt 解释，代价远大于收益。

### 3.4 解冻后按 4 条轨道并行

唯一真串行点是 **migration registry + envelope 方法集**。这两处通用化之后，各 gate 目录不相交、版本号各自持有：

| 轨道 | gate | 目录 | 依赖 |
|---|---|---|---|
| A | G2 Cordis 内核 | `v29/cordis/**` | Stage 0 |
| B | G3 V25 执行后端 | `v29/exec/**` | Stage 0；真实 wiring 需 A 的端口 |
| C | G5+G6 wasm 执行器与多语言 | `v29/wasm/**` | Stage 0；末段接线需 A/B |
| D | G4 Agent runtime | `v29/runtime/**` | 可先对 fake 开发，最后接线 |

G7 依赖 A+C，G8 收口。串行 8 gate → 4 条轨道并行，这是最大的一张进度牌。

### 3.5 移植判据（回到「充分利用 v24–v27」）

- `vendor`：`v25/core`、`v25/process` —— 成熟度最高、语义最接近，但 D4 逐文件 digest 未闭环前不能 vendor，且必须留 `permit custody` 与 `FakeLedger` 禁令。
- `reimplement`：`v24/cordis/*` → G2 —— V29 是 bytea canonical envelope + Request/SessionBinding/SuccessorReadiness，搬运 `v24_cordis.*` 表会造出第二套权威。
- `consult`：`v26` 的 evidence 转储、`v24/ui`、V25/V26 translator —— 只提供设计意图与反例，不进生产路径。
- 硬红线沿用设计 §2/§13.2：**未列入 ledger 的参考代码不得进入 V29 实现。**

## 4. EGM / LoopX / RepoPrompt 的分工与粒度

结论：**全链路可用，但要按 gate 而不是按 WI 调用。**

| 工具 | 用在哪 | 粒度 | 输入 → 输出 | 当前状态（2026-12-18） |
|---|---|---|---|---|
| EGM | gate 前:Stage 5–7 审 contract note；gate 后:Stage 9 终审 | 每 gate 2 次 dispatch | contract note → blocker 清单 | 可用 |
| LoopX | 一个 gate 一个 goal | 每 goal 3–6 个 todo，**无 user gate** | gate 目标 → 持久状态 + settlement | **已修复（2026-12-18）**：根因是 PATH 上的 CLI 为 2.4.1，而 goal 状态由 2.4.2 写入；launcher 已钉到 2.4.2 并自补 node PATH，`loopx status` 恢复 `ok=true, errors=0` |
| RepoPrompt | 一个 slice 一个 workflow | 每 slice | gate 测试当 oracle | **不可用**：两个 MCP server `disconnected`（RepoPrompt CE 进程在跑，连接未建立） |
| scratch PG 18 | 所有 live gate | — | — | **已可用**：`v29/migrations.py` 的 `PGINSTALL_SOURCE` 直接指向 `~/Projects/pgembed/src/pgembed/pginstall`（PostgreSQL 18.4 relocatable），live gate 不再依赖 PATH |

修复状态（2026-12-18）：

1. **PG 18 已接地**：`v29/migrations.py` 的 `PGINSTALL_SOURCE` 指向 `~/Projects/pgembed/src/pgembed/pginstall`（18.4 relocatable），live gate 不依赖 PATH。
2. **LoopX 已修复**：`~/.local/bin/loopx` 原样执行共享 venv 的 2.4.1，而协调状态由 2.4.2 写入（`coordination_state_contract` 的 domain 契约 71 字段 vs 2.4.1 的 70）。launcher 改为优先走 `~/Projects/loopx/.worktrees/egm-todo-materializer` 的 2.4.2，并在 PATH 上无 node 时自补 nvm 路径；备份在 `~/.local/bin/loopx.bak-20261218`。`loopx status` 由 `ok=false, errors=5` 恢复为 `ok=true, errors=0`。
3. **RepoPrompt MCP**：`repoprompt_ce_cli --backend app` 单独 stdio 探针返回正常 `initialize`，说明不是二进制问题，而是本会话启动时的连接；重启会话即可恢复，`loopx_rp_*` 桥依赖它。
4. 一个附带后果：曾在 `EFFECT_RUNTIME` 守护进程受阻时用 2.4.1 bootstrap 出的半成品 goal `v29-g2` 已删除重建（项目内 `.loopx/registry.json` 有备份），并以 2.4.2 重建了 5 条 G2 todo。

三条具体用法：

- **EGM 只审合同，不审代码风格。** 它的价值在于「这个合同法表达不了 X」这类判断，正好是 V29 风险最高的地方。Stage 9 终审一次即可，不要每个 WI 审一次。
- **LoopX 的 todo 就是 §3.2 那五件产物**，settlement 条件是 gate 命令 exit 0。不设「等 owner 裁决」类 todo。
- **RepoPrompt 用来物化 port ledger 视图。** 让它的 selection/codemap 挑出某 gate 涉及的 v24/v25 文件，挑中的文件直接写回 ledger 行 —— 这就是「代码太大、路径表达不出来」的机械解法：不表达，只筛选并记录。

### 预算规则（防 P3 复发，必须写进每个 goal）

1. 一个 gate 的「证据工作」不超过 1 个 session；超了说明设计没想清楚，**砍设计，不补报告**。
2. 连续两次 `not_proven` → 强制设计裁剪，禁止再跑同一个 harness。
3. 每个 gate 的 evidence 上限：1 receipt + 1 coverage + ledger 增量；额外 candidate JSON 一律不进仓库。
4. 冻结 digest 只约束「已签字节」，不约束「下一次修改」。改了代码就重跑门禁，不要为 digest 链新开文档。

## 5. 接下来三个 session

| session | 目标 | 完成判据 |
|---|---|---|
| S1 | Stage 0 解冻：参数化 registry、sparse 版本策略、废止 user gate | 默认 `accept` 绿；`--profile g2` 注册版本 7；G1 5/5 |
| S2 | G2 contract note（install/fiber/episode/pin/effect 方法闭集）→ EGM Stage 5–6 | blocker 清单收敛，闭集冻结 |
| S3 | G2 `schema_v2.sql` + lifecycle 单写口 + `test_cordis_lifecycle.py` 首条 live 断言 | scratch PG 上 exit 0 |

## 6. 非承诺

- 本文件不证明任何 gate 通过，不改变 G0/G1 的表述方式。
- 4 条轨道并行的前提是 Stage 0 真的做到「注册集合 + 显式依赖」；若退化为打补丁，轨道会重新串行。
- 工具链修复（LoopX/RP/PG）是前置条件而非工作本身；不得把修工具算成 gate 进展。
