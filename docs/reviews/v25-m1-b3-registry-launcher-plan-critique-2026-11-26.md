# v25 M1 B3 registry/launcher 计划有界反方审查（2026-11-26）

**状态：评审记录，不是实施授权。** 本审查针对 `docs/plans/v25-m1-b3-registry-launcher-plan-2026-11-26.md` 当前 Oracle 整合稿。原派 design agent 因工具/会话超时未能交付；以下为本协调者在同一边界内做的保守反方审查。未运行任何 gate/test/compile，未做 Git 写操作。

## 结论

当前计划已有完整骨架和九项裁决，但**不能直接开工**。必须先修正 2 个 blocker、3 个 high；否则会把“部分覆盖”误写成 B3 PASS，或把不可证明的 launcher 见证当成证据。

## Blocker

### B1. “Rust+PG 标 partial”不能同时作为 B3 通过条件

- 计划位置：`docs/plans/v25-m1-b3-registry-launcher-plan-2026-11-26.md:110`、`:273`。
- 计划选择“B3 不启动 PG18”（`:32`），却又在验收矩阵中把 `LANG-LIFECYCLE` 写成六语言完整且“Rust+PG 标 partial 并登记移交”（`:273`）。
- 若 kernel 的 LANG-LIFECYCLE 确含 Rust+PG 语义，则“partial”不是 PASS；若 kernel 的 B3 Done-when/O8 只要六语言孤立目录生命周期，则必须把“Rust+PG”明确裁为非 B3 范围并由 owner 批准范围切片。不能两边同时保留。
- **必须修正**：在 Q6/验收矩阵中改成二选一：
  1. 保守默认：B3 不启 PG，`LANG-LIFECYCLE` 对 PG 部分记 `not_in_b3_scope`，该范围切片列入 owner gate G6/G12；B3 PASS 仅覆盖六语言孤立目录生命周期；或
  2. owner 要求 kernel 字面全覆盖：B3 增加 PG18 L3 触点并重新计预算/风险。
  未裁决前不得签发 B3 PASS。

### B2. launcher stderr 标记不是 same-PID exec 的充分见证，且可能污染进程包络

- 计划位置：`:35`、`:135-154`、`:292`。
- launcher 一旦 `exec` 成功，backend 继承同一 stderr；一行标记会进入 backend stderr 预算/协议证据，且 backend 也可伪造同样一行。它不是 same-PID image transition 的证明。
- kernel 对 launcher 的表述是最小 execve、不成为领域解释器；即使 owner 可批准偏离，也不能把弱证据当主证据。
- **必须修正**：主见证改为 OS 级同一 PID 的 pre-exec/post-exec image path/executable identity 观察（macOS 可用 API 在 S1 探针确定）、进程组/父_pid/启动时序和 bypass negative 的合取。stderr 标记最多作可选辅助，默认禁止；若 owner 仍要求，必须证明它不占用 backend stderr 合同字节或明确修改合同，不得静默加入。

## High

### H1. esbuild “拷入私有工具目录、不入 tracked” 的可复现性不足

- 计划位置：`:122-133`、`:217`、`:291`。
- 只记录绝对路径/SHA/`--version` 可证明当次身份，但不能证明后续 fresh 环境可复现；私有目录若在 `prompt-exports` 下，还受清理策略影响。
- **必须修正**：owner 在 G3 明确三选一：tracked vendored binary、hash-pinned private toolchain input、或 owner 批准的外部 toolchain scan。无论哪项，都要写明绝对路径、权限、provenance、拷贝后 SHA、guard 下执行方式、清理/保留策略和重建步骤。

### H2. “复制 B2 机械子集”缺少精确复制清单与偏差台账

- 计划位置：`:44`、`:90`、`:199-209`、`:222`。
- 复制而非 import 是正确方向，但“机械子集”没有被枚举；B2 的实际源控链已从旧计划两 WIP 扩为四 WIP，说明计划文本与实现可能漂移。
- **必须修正**：S0 输出一张复制/重写对照表，逐项列出 manifest、PIN_LOG、私有写、run_command、四快照、fake-child、receipt 读回、source-control R1-R9 的“复制/修改/不复制”及理由；所有修改进 deviation ledger。

### H3. compile-fail 诊断类别必须绑定 pinned rustc 的稳定性边界

- 计划位置：`:80-84`。
- rustc 诊断文本/错误码随版本变化；仅“检查预期诊断类别”若未定义类别，会出现语义漂移。
- **必须修正**：每个 compile-fail fixture 固定 pinned rustc 1.96.0、输入 crate 类型/edition、预期错误码或结构化诊断类别、禁止要求完整 stderr 文本；正控使用同 imports 与同 feature 配置。

## Medium

### M1. PGNUM 成本未知时应把“实测探针非 PASS 证据”前置为停止点

计划已在 `:69`、`:204`、`:252` 处理，但应在执行清单中把 S1 PGNUM timing 标成 hard go/no-go：未完成成本测量不得进入候选冻结。避免后续在预算压力下缩集。

### M2. `MAX_WIP=2` 是管理策略不是合同事实

`:90`  fixed上限合理，但 B2 实际历史需要四 WIP。计划应明确：若 WIP2 不够，不是失败实施，而是停止并重规划；不得为了遵守上限把多语义改动塞入一个 WIP。

### M3. 私稿 rebase 表需要“逐方法/逐类型”最小粒度

`:229` 起已有方向，但还必须记录每个复用点的危险假设处置，例如 owner-exec uid 检查、stdout/stderr 精确上限、J codec 选择、`LeaseObservation` 封闭构造、重复键检测。否则“参考结构”会在实施时退化为复制未验证代码。

## 必须修正 / 可接受 / 需 owner 裁决

**必须修正**：B1、B2、H1、H2、H3。

**可接受**：新建 B3 gate/manifest；不改 B1/B2 字节；PGNUM 全量属 B3 但预算修订需 owner；`MAX_WIP=2` 作为停止策略；push 与 B3 解耦。

**需 owner 裁决**：PG/Rust+PG 范围切片；esbuild toolchain 载体；是否允许任何 launcher stderr 辅助标记；PGNUM 预算修订（条件触发）；WIP 路径清单。

