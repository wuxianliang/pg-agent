# v26 W6 实施授权：多语言 body / P4

日期：2026-12-06 · 分支：`main` · 启动基线：`260a1976babf9bd4563a4b4ffb0c9f904be897d6` · 状态：owner 已授权本 W6 的 Deep Plan、Orchestrate、窄测试、一次完整 gate 与相应收尾

## 1. 授权来源与范围

owner 于 2026-12-06 明确要求继续 pg-agent v26 的 W6 开发，使用 RepoPrompt **Deep Plan → Orchestrate** 工作流，直到 W6 gate 出结果；不要求 owner 中途裁决。语义取舍交 Oracle，执行者按裁决落实。此授权允许：

1. 本授权记录先行；随后在新的 RepoPrompt workspace 中，通过 Deep Plan 生成 `docs/plans/v26-w6-multilang-body-plan-2026-12-06.md`。
2. 评审计划后，通过 Orchestrate 以路径独占 lanes 实施 spike-grade P4 验证。
3. 先运行计划中列明的全部窄测试；全绿后，仅运行一次 `uv run --frozen python v26/w6/run_checks.py`。
4. green 时更新 README、conformance matrix、deviation ledger 与 run-scoped handoff，按路径审计、提交并推送；red 时保留证据并停止，不自动重跑完整 gate。

本记录只授权 W6，不启动 W7，不恢复或扩大旧排程中其他 W 步的授权。

## 2. W6 与 W5 的独立启动链

权威总计划 `docs/plans/v26-exploratory-validation-plan-2026-12-05.md` §4 将 W6 的前置明确为 **W1**；依赖图亦允许 W2、W4、W6 在 W1 后并行。`docs/plans/v26-w3-w9-autonomous-schedule-2026-12-05.md` §2 明确 W6 与 W5 可并行，原因是语言载体与组合面无关，W6 只需 Z1a ABI 与组件构建链。

因此本次执行遵循 owner 当前明确指令，W6 的启动不依赖、不等待 W5：

- 不修改或重跑 `v26/w5/**`，不引用其作为 W6 启动前置或证明依赖。
- 不等待任何 W5 open missing、生产批准或 W5→W7 handoff。
- 不把 W5 的 fake executor、observation isolation、RetirementTx、CompensationSpan 或其他实现当作 W6 的已证依赖。
- 不读取或执行 W5 来解除 W6 的 gate。W5 的任何状态都不替代 W6 自己的实测。
- W6 的计划、实施代码和运行证据只落在指定计划路径、`v26/w6/**` 及本步规定的 W6 review 文档中。

此解耦只解除 W6 对 W5 的不当依赖，不改写任何历史 W5 或 W9 记录，不推断 W7 已获准启动。

## 3. W6 的必要实测

W6 必须在同一 ABI version / export shape 下，由至少两种不同源语言各产出一个可装载 component，并由同一 pgwasm 引擎实例或同一引擎配置加载、执行两者。必须覆盖：

1. 两种语言各自的正向装载与执行，输出与独立 oracle 精确比较。
2. 双向交叉负例：错误语言形状、未知 export、legacy standard32、类型不匹配在 ABI/装载阶段精确拒绝。
3. 每个结构负例具备自洽制品身份和装载路径，证明拒绝不是提前信任链失败、伪造错误或“碰巧能跑”；负例不得进入 guest 执行。
4. 记录实际工具链、component digest、ABI descriptor、engine fingerprint 与逐 case 执行证据。
5. 四态证据和 hard assertions 必须能由独立运行复核；必要格不得以未跑冒充 pass。

第二语言由 Deep Plan 根据 Z1a、D1 Swift 证据、只读 prior art 和本机工具链作出选择；不预先假定 Swift 可用，也不把不同生成器的 WAT 当成两种源语言。

## 4. 工作流、写域与离线纪律

- 使用新建 RepoPrompt workspace，例如 `v26-w6-run`；不复用 W5 workspace。Deep Plan 的实际 session、workspace/window/context 与产出路径需记录。
- 计划只允许由 RepoPrompt Deep Plan 工作流产生；不得手工编写计划后冒充该工作流产出。
- Orchestrate lanes 必须路径独占；共享 gate、closeout 与提交由协调者串行整合。lane 不得并发写同一文件。
- 实施不得修改 `v26/contracts/**`、`v26/designs/**`、`v26/w2/**`、`v26/w3/**`、`v26/w4/**`、`v26/w5/**`，不修改 `v26/z3/**` 或 `v26/spikes/**`。这些输入只读。
- 不引入 DuckDB/B 线，不访问真实 provider，不让构建或测试联网，不安装或升级工具链。
- 不降低计划冻结的测试数量、跳过负例或放宽 ABI 检查。无法判定的必要证据标 `missing`，不得伪造通过。
- 避开启动时已有的无关 dirty/untracked 文件，包括 `.gitignore`、`uv.lock`、W3 文档及既有 analysis/investigations；不清理、不覆盖、不提交这些文件。
- 窄测试全绿是完整 gate 的必要条件。完整 gate 只运行一次；red 或必要 `missing` 不自动修复重跑。

## 5. 结果语义与停止边界

唯一可接受的 green 结论是 **`pass_green_spike_only`**。它只表示本 W6 冻结矩阵在本机锁定环境中取得通过证据，不表示生产批准、production enablement、Q2/C1 实现批准、合同升版或 W7 放行。

收尾必须列出仍未关闭的 spike/formal gaps，例如草案 ABI 的合同地位、所覆盖语料与形状的边界、工具链/平台限制及尚未验证的正式引擎集成。这些缺口不能被一条 green gate 隐去。

本授权不授权修改既有规格来迁就实现；语义冲突由 Oracle 裁决并记录，实测失败优先保留为事实。
