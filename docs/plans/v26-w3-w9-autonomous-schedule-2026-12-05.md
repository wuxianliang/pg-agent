# v26 W3–W9 自主执行排程

日期：2026-12-05 · 状态：**owner 已授权自主执行** · 授权原文：「你自己将任务写进一个文档，然后串行并行由你决定，要求是先 Deep plan 再 orchestrate，不用让我裁决，Oracle 裁决，你执行。」

权威范围：`docs/plans/v26-exploratory-validation-plan-2026-12-05.md`（W0–W9）。本文件只排程，不改语义。

---

## 0. 执行纪律（每步固定）

```
Deep Plan（只读指定输入，产出 docs/plans/v26-w<n>-*-plan-2026-12-05.md）
  → Orchestrate（lane 分工，路径独占，落盘即证据）
  → Gate（uv run --frozen python v26/w<n>/run_checks.py，exit 0）
  → 收尾（conformance matrix + deviation ledger + README）
  → 逐路径单次提交 + push
```

- 每一步只允许 **一次修复性重跑**；第二次仍红即按停止条件处理。
- `missing` 可以接受，**伪造 pass 不可以**；每条证据必须带「不授权边界」。
- 禁止修改：`v26/contracts/**`、`v26/designs/**`、`v26/z*/**`、根 `pyproject.toml`/`uv.lock`、既有 plan 文档。

## 1. Oracle 裁决协议（替代 owner 裁决）

**触发条件**（满足任一即启动，不自行拍板）：

1. 计划内部两条约束冲突，且证据无法区分哪条优先；
2. 需要在两种都可行的生产语义之间取舍（例如 teardown 归属、fence 边界）；
3. 某格连续两轮红且根因不在实现而在语义；
4. 发现总计划的命题/停止条件需要修订。

**调用方式**：`ask_oracle(mode="plan"|"review", export_response=true)`，问题必须写成「给定证据 X，选 A 还是 B，代价分别是什么」的可裁决形式，不写开放讨论。

**记录**：`docs/reviews/v26-w<n>-oracle-adjudication-2026-mm-dd.md`，内容只含：问题、证据引用、Oracle 结论、落点（改哪个文档/哪条 gate）。引用 `prompt-exports/oracle-*.md` 的导出路径。

**限制**：Oracle 裁决**不能**替代实测；任何被裁决的语义仍须在 W 步里有对应证据格。

## 2. 串并行决定（本次授权范围内）

```
W3（防火墙/预算）──┐
W4（registry/逆账本）─┴→ W5（退役/逆回放）─┐
W6（双语言）──────────────────────────────┴→ W7（端到端）→ W8（崩溃）→ W9（裁决）
```

| 决定 | 理由 |
|---|---|
| **W3 与 W4 并行** | 路径完全 disjoint（`v26/w3/` vs `v26/w4/`），输入不重叠；W3 读引擎 §4/§5 + epoch 裁决，W4 读事务边界 + owner addendum |
| **W5 依赖 W4，不与 W3 并行** | W5 的逆回放必须复用 W4 的锁与账本语义；并行会造两套锁模型 |
| **W6 与 W5 并行** | 语言载体与组合面无关；W6 只需 Z1a ABI + 组件构建链 |
| **W7 串行等待 W3+W5+W6** | 端到端要同时具备防火墙、逆账本、双语言 |
| **W8 串行等待 W7** | 崩溃矩阵需要真实的 PG 行映射与冻结夹具 |
| **W9 收尾** | 汇总四态、失败清单、integration debt 定稿 |

预算：W3–W9 共 7 个里程碑提交；每步 ≤1 次修复性重跑、≤2 次 Oracle 裁决。

## 3. 逐步排程

| 步 | 状态 | Deep Plan 只读输入 | Orchestrate lane | Gate 要点 |
|---|---|---|---|---|
| **W3** | **完成（2026-12-05，RepoPrompt 两轮：Deep Plan + Orchestrate）** | `v26/designs/pgwasm-1.0-engine-2026-12-03.md` §4/§5/§10；`v26/designs/epoch-interrupt-decision-v1.md` §0.1；`v26/contracts/schema/logical-schemas-v2.md` §4.1/§6；W1 §3.3/§3.7 W3；W2 evidence 的 cancel/OOM 缺口（DEV-W2-9） | A 故障注入器（trap/PG ERROR/cancel）；B 预算与 fuel；C 存活观测夹具（进程/连接/残留/下一请求） | 三类故障各 N 轮后 backend 存活、无残留；超帽 fail-closed；`57014` 不被吞 |
| **W4** | **red / W9 rejection path（2026-12-05）**：Deep Plan 完成；两轮 Orchestrate + Oracle mandated repair 后最终独立复跑仍 `fail=42 / missing=9 / pass=1051`，unexpected missing=0 | `v26/contracts/transaction-boundary-v1.md` TB1–TB5；`transaction-boundary-v1-owner-decisions-2026-12-05.md`；`logical-schemas-v2.md`；W1 §3.4/§3.7 W4；W2 的 SQL fixture 写法 | A registry/写面清单与角色；B 权威行锁与并发驱动；C 逆账本与证据比较器 | 旁路写集合为空；并发不能绕过锁；逆严格 `seq DESC`、身份精确 |
| **W5** | **blocked：W4 未转绿，不得启动** | W4 证据 + 事务边界 TB4.7–TB4.14 + OD-Z5-2/3；W1 §3.4.2/§3.7 W5 | A 退役事务；B A→B→C 反例夹具；C 观察隔离（普通读者 vs 权威读者） | A→B→C 全拦截；退役不损毁新版本；部分补偿前缀不可被普通读者依赖 |
| **W6** | **blocked：依赖链未满足** | `v26/contracts/wit/`（Z1a）；`v26/designs/engine-language-decision-v1.md`；`v26/z3/pgrx` 构建链；W1 §3.5/§3.7 W6 | A 语言一（Rust）；B 语言二（C 或 Swift，按 D1 证据定）；C ABI 形状比较与负例 | 两语言各自正例；双向交叉负例在 ABI 阶段精确拒绝 |
| **W7** | **blocked：W3 pass，W5/W6 未执行** | 三步证据 + 引擎 §3.3/§8 + envelope 裁决 §0.1 + W2/W4 的 PG 行映射 | A 组合事务与 pin；B 两语言链与 invoke；C 重放与冷启动基线 | 整链落账；只凭 receipt+envelope 可复现；无旁路写；fresh-instance 相对成本可判 |
| **W8** | **blocked：W7 未执行** | W7 证据 + 事务边界 TB3/TB4.5–6 + W1 §3.6/§3.7 W8 | A 故障驱动（kill -9/应答丢失）；B 对账器；C 前缀 `k=0…n` 复算 | 不重复效果、不丢逆、unknown 不当失败重试 |
| **W9** | **完成：rejection path（2026-12-05）**，见 `v26/designs/feasibility-verdict-2026-12-05.md` | 全部已执行 W 证据 + 总计划 §6 | 无 lane（判断与写作） | P1–P5 逐条四态、失败清单、integration debt 定稿、owner 签认 |

## 4. 停止与升级

继承总计划 §6 四条。新增一条自主升级规则：**任一 W 步的 Oracle 裁决与实测证据冲突时，以实测为准**，冲突本身写进该步 deviation ledger 并升级到 W9 结论。

命中停止条件即：停止后续 W 步 → 直接进 W9 → 出否决结论（否定是成功产出）。

## 5. 本轮动作

1. 提交本排程；
2. ~~并行启动 W3 与 W4 的 Deep Plan~~（改为本地执行，见 §6）；
3. 两份计划落盘后各自评审（结构 + 与本排程的一致性），再决定 Orchestrate 串并行（预计 W3 先跑，W4 紧随，避免同时编译两套 pgrx）。

---

## 6. 执行记录

- 2026-12-05：RepoPrompt 的 Agent admission 被阻断（canonical workspace 存在非本窗口产生的未保存改动，`dirtyWithoutLiveSave`），无法启动 Deep Plan/Orchestrate 会话。改为**本地执行 Deep Plan**：W3、W4 两份计划已按同一模板产出并提交（`07de291`）。
- Oracle 裁决通道（`ask_oracle`）与本阻断无关，需要裁决时仍按 §1 协议调用。
- 恢复 RepoPrompt 代理的代价：在 RepoPrompt 中保存或丢弃该 canonical 改动后重试即可；不阻塞本地执行。

### 2026-12-05 解除 RepoPrompt admission 阻断的尝试记录

owner 要求必须使用 RepoPrompt CE。实际排查：

1. **首轮症状**：`agent_run` 返回 `RepoPrompt.AgentAdmission Code=2 dirtyWithoutLiveSave`——canonical workspace 存在非本窗口产生的未保存改动（working revision 2412 / saved 2395）。
2. **尝试一（重绑定）**：`bind_context` 到 window 1 / 各 tab / 新建 tab——绑定成功，但 admission 仍拒。
3. **尝试二（重启应用）**：`open -a "RepoPrompt CE"` 触发应用退出后重新启动（进程 PID 77861 起）；重开 pg-agent workspace；MCP `bind_context`、`manage_workspaces`、`create_tab` 均恢复正常。
4. **尝试三（新窗口）**：`workspace switch pg-agent --new-window` 返回 window 4；但 CLI `-w 4` 报 `Window 4 not found or MCP tools not enabled`，而 `-w 1` 报 `tool_execution_window_terminal: The selected window is closing or no longer owns this tool catalog`。
5. **结论**：应用的**窗口/工具目录所有权**处于不一致状态；`dirtyWithoutLiveSave` 的 working revision 跨重启仍被持有。MCP 的只读/绑定类工具可用，但 agent 执行与 CLI 工具执行都会被该状态拒绝。
6. **未尝试**：删除 `~/Library/Application Support/RepoPrompt CE` 下的 working 状态（有破坏用户会话状态的风险）；GUI 的 Save/Discard 动作（osascript UI scripting 因辅助功能权限被拒，`-10004`）。

**解除条件**：在 RepoPrompt CE 界面里保存或丢弃该未保存改动（或走应用的 recovery 流程）后，`agent_run` 即可恢复；MCP 侧已绑定 pg-agent，无需再配置。

### 2026-12-05 RepoPrompt admission 解除记录（已解决）

- 根因不是 admission，而是 **窗口 MCP 工具目录注册**：重启后窗口的 tool catalog 句柄失效，表现为 `agent_run → Tool not found`、CLI `Window 1 not found or MCP tools not enabled`、`tool_execution_window_terminal`。
- 解除动作：Settings → MCP Server → Tools → **"Enable MCP tools for this window"** 关/开一次（源码 `MCPToolsSettingsView.swift:55`）。canonical workspace 本身在 owner 按 ⌘S 后已干净（journal `savedRevision 2418 = workingRevision 2418`，无 `dirtyRevision`）。
- 解除后实测：W3 Deep Plan 会话 `E4554FCB-AA2A-45EB-8801-7EA236B24006` 启动并完成，产出 `docs/plans/v26-w3-firewall-budget-plan-repoprompt-2026-12-05.md`；命令形态 `rpce-cli --backend app -w 1 -t <context_id> -e 'agent_run ...'`（必须给显式 tab context）。

### 2026-12-05 W3 收尾

- 权威 run：`w3-20261205T065150Z-96589x299000`，exit 0，`RESULT PASS`，`pass=2100 / fail=0 / missing=113（全部 preauthorized）`，unexpected missing=0。
- 协调者独立复跑：`w3-20261205T065602Z-7313x989000`，同样 `RESULT PASS` / 2100 pass。
- 反造假：第一轮 14:45 的 green 被 Orchestrate 自己否决（spin guest 可能先被 coarse epoch 打断，不能证明 cancel-before-budget），修正 executor/harness 后才收尾。
- 提交与 .gitignore：`v26/w3/.gitignore` 只保留上述两个 run，中间 run 留本地；`pgrx/target/` 忽略。

---

## 2026-12-06 W5 startup supersession addendum

本节只为 supersession 而追加，不改写上文 2026-12-05 的排程、W4 red、W5 blocked 或 W9 rejection path 历史事实。

1. **当前 W4 机器状态 superseded**：上文 W4 red / W5 blocked / W9 rejection path 是历史状态。后续 owner-authorized infra-repair cycle 的唯一 authoritative run `w4-20261205T203321Z-59514x324000` 已 exit 0 / `RESULT PASS`，当前结论是 **green spike-only**；summary SHA-256 `db0664aefd4224915489a5ba633f103940da19987566fd134204bc21dfef586f`，handoff SHA-256 `f961e60c791afeb0a8fabe8e2e9d0ed80e43163988cd6ede8ef890ff75b078a9`，边界仍为 `spike_only_not_production`。
2. **W5 startup 的当前授权范围**：owner 2026-12-06 授权的是实现 W5 startup conditions，并要求 W5 Deep Plan 必须使用 Deep Plan 工作流。`docs/reviews/v26-w5-launch-decision-2026-12-06.md` 只闭合“可启动后续 Deep Plan”的启动条件；它不授权 W5 implementation、Orchestrate 实施 lane、SQL、gate 或 evidence generation。
3. **不恢复原宽授权的自动实施效力**：本 addendum 不把本文件原 owner 自主执行授权解释为 green 后自动恢复实施；也不改写 W9 rejection 在当时的过程真相。W5 之后任何实施仍需未来 Deep Plan 完成并按当时授权链另行放行。
4. **handoff fidelity**：final handoff 的 weak green shape 与 nonempty sealed rosters 存在，但 §14 字面嵌套 fidelity 仍 `missing-unadjudicated`。`v26/w5/input-manifest.json` pin 了 run id/hash、emitted 9、registry-18 语义、forbidden dependencies 与四个缺字段的 derived/missing disposition；不得伪造 `fixture_id` 或 `corrupt_variants`。
5. **仍然开放**：9 个 final-run emitted missing、handoff singleton limitation、direct-overlap 语义、完整 RetirementTx/CompensationSpan/观察隔离/PinC/owner repair/retention 等缺口不因 green spike-only 关闭。W6–W9 的状态也不由本 addendum 重新裁决。
