# AGENTS.md — pg-agent 开发约定

本文件是仓库级约定，适用于所有在 `/Users/wxl/Projects/pg-agent` 下工作的人与 agent。

---

## 个人实验项目的授权模型（2026-12-16）

本仓库是个人实验项目。用户在当前对话中的直接指令就是执行许可；不存在单独的 owner/activation/signoff 审批层。除非用户在当前对话中明确要求，任何 agent MUST NOT 创建、要求或等待 `umbrella authorization`、`action-specific activation record`、`owner_immediate_confirmation`、exact path matrix authorization、authorization digest、Session B1/B2 授权拆分或 owner signoff，也不得以缺少这些工件为由停止普通本地开发、文件编辑、测试、disposable scratch database 或 evidence capture。

Oracle、子代理、review 和历史文档只提供技术建议，不是授权来源，也不能新增许可门槛。历史文档中的 owner-approved/signoff/authorization 字样只作为历史事实或产品安全设计术语阅读；不得解释为当前执行前还要另行批准。V29 的简化治理见 `docs/plans/v29-personal-governance-reset-2026-12-16.md`。

仍须遵守本文件的安全边界：不泄露密钥；真实 provider/network 只能使用下方列出的受控入口；production write、destructive cleanup、覆盖/删除既有 evidence、force-push 等不可逆或有真实副作用的操作必须先向用户说明并取得当次明确确认。普通本地测试、disposable scratch PostgreSQL、仓库内代码/文档编辑不需要额外授权。

---

## 里程碑完成后必须提交并推送

**规则：完成计划中的一个里程碑、且该里程碑的全部测试通过后，MUST 立即提交代码并推送到远程仓库。MUST NOT 把多个里程碑积压到一次提交。**

### v24 Chainlit 本地分支例外（2026-11-03）

仅 `v24/ui-chainlit` 的里程碑，完整验收且协调者正式 review 通过后，由协调者逐路径创建独立本地 milestone commit；**不 push、不 amend、不修改或切换 main**。未完成的 M5/WI checkpoint 必须标记 INCOMPLETE，保持未暂存、未提交；不得拆出「完成提交」绕过验收。用户当前明确要求不暂存、不提交时优先遵守。本节以外仍沿用下述默认规则。

### v25 M1 C2 Oracle delegated-authority 例外（2026-12-02）

仅适用于 `v25/m1-c2-2026-11-29` 及后续明确延续该分支/里程碑的 v25 M1 C2 工作。用户授权采用下列委派规则，目的是减少例行技术裁决对用户的中断；本节不改变最终验收标准，也不允许用 Oracle 或 owner 签字替代机器证据。

1. **D0 实现细节由 agent 自决。** 包括非受保护普通文件的具体实现、测试组织、scratch copy 构建、离线 targeted-test 顺序、新文件命名和局部重构边界。agent 不再就这些细节请求用户确认，但仍须遵守本文件、适用计划和冻结/protected surface 约束。
2. **D1 技术/程序争议由 Oracle 终裁。** 包括实现顺序、seam 归属、semantic parity 解释、diff 是 formatting-only 还是 semantic、patch 是否越界、recipe/proof/lifecycle inventory 的技术构造，以及类似非不可逆开发决策。agent 必须在新的 Oracle session 中请求裁决，记录 export path、export sha256、模型、时间、问题 scope 和关键输入 hash；裁决与冻结 ledger、SQL、identity 约束或机器 gate 不冲突时，直接执行，不再向用户复述请示。
3. **D2 scoped protected-surface patch 可在 Oracle 批准后执行。** 对受保护或 identity-pinned surface 的修改，必须先准备未应用 patch proposal，逐文件列出 path、new/modified、purpose、pre sha256/size、post sha256/size，并在 scratch copy 中完成离线编译/测试。实现者和裁决 Oracle session 必须分离，Oracle 不得批准自己生成的 patch。Oracle 明确批准且 patch scope、路径白名单、exact pre/post hashes、机器校验全部一致后，agent 可将同一 patch 应用到真实树，不再另行请求用户确认；任何 hash、scope 或校验不一致都必须停止并报告。
4. **final candidate freeze 可在双 Oracle 一致且机器校验通过后执行。** freeze packet 必须由两个相互独立的 Oracle 模型在各自 fresh session 中审查，并对同一 packet 明确作出一致批准；同时机器校验必须确认 exact hashes、protected paths、授权 scope、冻结输入、无未解决 drift、无 forbidden-path 写入及适用的 identity/gate 校验全部通过。两个 Oracle 不一致、任一机器校验失败、packet 输入变化或证据不完整时，必须停止，不得 freeze。满足全部条件时，agent 可执行 final freeze，不再另行请求用户确认。
5. **Oracle/委派批准仅是 change-control，不是验收证据。** Oracle、owner 或 agent 均不得通过 prose/signoff 宣称 PASS、关闭 residual、放宽 predicate、排除 scope、替代 ledger/proof/handoff 证据，或将 targeted test 结果描述为 L2/PASS evidence。最终 C2 PASS 只能由机器 evidence algebra 和适用 gate 得出。
6. **以下事项仍必须在使用前逐项获得用户明确授权：** PostgreSQL/lifecycle 执行、真实网络或真实 provider 调用、破坏性覆盖/删除、commit、push，以及任何超出本节 scope 的冻结 ledger、v24 reference、SQL、Cargo manifest/lockfile、历史 receipt 或网络 sandbox policy 修改。对于 v25 M1 C2，本条优先于上文的自动 milestone commit/push 规则；即里程碑完成后也必须先取得用户对该次 commit/push 的明确授权，随后仍按路径逐项 add、commit、push，不得全量暂存。
7. **每次使用委派授权都必须留下审计记录。** 至少记录决策类别、Oracle export path/hash、参与模型、审批对象、patch/freeze packet hash、机器校验命令与结果、执行时间和停止条件。缺失审计记录时，该次委派授权无效。

本节仅授权上述 v25 M1 C2 委派流程；本节以外仍沿用仓库默认规则。

### 什么算一个里程碑

- 计划文件位于 `docs/plans/*.md`；里程碑 = 计划正文划分的 stage / gate。
  例：`v8-native-lifecycle-plan-2026-09-16.md` 的 G6 / G7a / G7b / G7c / G8a / G8b / G9a / G9b；
  `flock-rag-on-duckdb-final-plan-v4.1.md` 的 Phase 0。
- 一个里程碑一次提交。不要顺手把无关工作区的改动卷进同一次提交。

### 前置条件（缺一不可）

1. **测试实际跑过且全绿。** v8 的 gate 运行方式（仓库根，退出码 0 = 通过）：

   ```bash
   uv run python v8/<stage>/test_<name>.py
   ```

   同一 stage 的**全部** gate 都要跑，不只是新写的那个（防回归）。
2. **该里程碑的收尾工件已更新**（计划正文的硬性要求，不是可选项）：
   - 新增 SQL 已追加进 `v8/load.py` 的 `SQL_LOAD_ORDER`；
   - `docs/reviews/<version>-conformance-matrix-*.md` 覆盖矩阵已更新；
   - `docs/reviews/<version>-deviation-ledger-*.md` 偏差台账已更新；
   - 对应 stage 的 `README.md` 已更新。
3. **没有把未完成的工作当成完成。** gate 红就是红，先修再提交。MUST NOT 在没有实跑的情况下声称 gate 通过。

### 提交

```bash
git status                    # 先看清工作区
git add <按路径逐项添加>        # MUST NOT 用 `git add -A` / `git add .`
git status                    # 再看清暂存区
git commit -m "<版本>: <祈使句摘要>"
```

- 提交信息沿用仓库既有风格 `<版本>: <祈使句摘要>`，例如
  `v6: add DuckDB-side agent runtime (ingress, tools, queue bridge, budgets)`。
  摘要写「做了什么」，不写「修好了 bug」。
- **MUST NOT `git add -A` / `git add .`。** 工作区长期并存多条并行线的未跟踪文件（`.DS_Store`、`.spike-flock/`、其他版本的 docs 与 review），全量添加会把无关工作卷进里程碑提交。按路径逐项添加。
- 提交前用 `git status` 复查暂存内容。**发现任何疑似密钥/凭据的文件（`.env`、含 API key 的配置、`mineru.json` 之类）一律不提交** —— 即使文件名看起来无害，也要打开确认内容。
- MUST NOT 用 `--no-verify`，MUST NOT 跳过 hook。hook 失败要修根因，不要绕过。

### 推送

```bash
git push origin main
```

- 当前远程：`origin` = `https://github.com/wuxianliang/pg-agent.git`；工作分支 `main` 跟踪 `origin/main`。
- **MUST NOT force-push `main`**（`--force` 与 `--force-with-lease` 都不行）。历史只追加。
- push 被拒（远程有新提交）时：先 `git fetch origin` 看差异；需要时 `git pull --rebase origin main` 后重推。**MUST NOT 用 force 或 `reset --hard` 去「解决」分歧。**
- 若远程已分叉且无法安全合并：**停下来问用户**，不要自作主张。

### 顺序（不可颠倒，失败即停）

```
测试全绿 → 更新收尾工件 → git add（按路径）→ git commit → git push
```

任何一步失败就在那一步停下，不要跳到下一步，也不要用降低标准的方式「让它过去」。

---

## 其他既有约定（勿违反）

- **外部 IO 一律不进数据库事务**（v8 不变量 4）。测试用 FakeLLM / FakeTool，不调真实 provider。`v15/**/test_*.py` 仍然如此，不得打开网络套接字。真实 provider 套接字只允许以下受控入口，调用当时不得有打开的数据库事务。第 1–5 项是既有 smoke/demo，不能单独证明完整运行时验收；第 6 项只承载 V29 G8-A 的本地联合实测，不代表生产或 G8-F 完成：
  1. `v15/provider/smoke.py --real-provider-smoke`
  2. 仓库根 `demo_v15/drive.py`，且环境变量 `DEMO_MODE=real`。已 force-add 的 8 个驱动源文件受跟踪；`.gitignore` 仍含 `/demo_v15/`，因此 `reports/`、`__pycache__/` 与此后新增文件仍被忽略。无 key 时驱动打印 `credentials_absent`、退出码 2，不构造 `DeepSeekProvider`，不调用 `complete`。`DEMO_MODE` 缺省为 `fake`。
  3. `v24/host/smoke.py --real-provider-smoke`（模块入口 `python -m v24.host.smoke`）。无 flag 时打印 `not_requested`、退出码 0；flag 且无 `DEEPSEEK_API_KEY` 时打印 `credentials_absent`、退出码 2，不构造 adapter、不打开数据库；有 key 时只执行一次短的 start → model → final，不打印 prompt/content/reasoning/key，失败时保留 journal。
  4. v24 UI/CLI 受控入口：Chainlit `v24/ui/app.py` 仅 `V24_UI_MODE=real` 显式 opt-in（默认 fake）；手动 CLI `python -m v24.ui.real --real-provider-smoke`（无 flag 为 `not_requested`/0）。DEEPSEEK_API_KEY 优先，OPENAI_API_KEY 回退；缺 key 时 UI 显示 `credentials_absent` 且服务继续，CLI 打印同码、退出 2；两者均不得构造 adapter、建目录或打开数据库。顺序为 key → 实际 DeepSeekAdapter → 本地 preflight → 显式空 scratch 校验 → 数据库/AgentRuntime，外部 IO 前两连接全部 IDLE。real UI 必须显式设置绝对路径 `V24_UI_WORKSPACE_ROOT` 且目录为空；只允许仓库外、`.uidata/` 或 `prompt-exports/` 下的 scratch，禁止直接写活仓库。real UI 默认工具集为 `read`；`write`/`exec`（含 bash）必须显式 `V24_UI_TOOLSET`，因为该前端没有认证，只能绑定回环地址。真实调用使用显式有限预算；不重试 unknown、不重放副作用；成功失败均保留私有 journal。原始证据目录 0700/文件 0600、忽略于 Git；`--evidence-dir` 在仓库内只允许 `prompt-exports/`，审计结果以 `O_EXCL` 新建，禁止覆盖保留证据。公开报告只含状态/数值/哈希，不含 key、Authorization、prompt/content/reasoning/resume token。工具子进程剥离 provider key 和 PG*。缺 key 的 UI 浏览器验证可用独立 scratch cwd 启动本地服务，清除 provider/PG 环境，不连接数据库；本地 UI 服务 socket 不属于 provider 实测。`test_*.py` 仍不得进行真实 provider 网络调用。real UI 的 stop/steer 在一次 provider 调用期间可能排队，不能据此宣称 W13 交互验收完成。
  5. `v24/ui/litellm_session.py --real-provider-smoke`：LiteLLM/OpenAI-compatible 受控探针（用于 step-5-preview 等显式模型）。无 flag 为 `not_requested`/0；flag 且缺 `STEPFUN_API_KEY`/`STEPFUN_CODING_PLAN_API`（或 `V24_LITELLM_API_KEY`/`V24_LITELLM_API_BASE`）时打印 `credentials_absent`、退出 2，不构造 adapter、不建目录、不开数据库；有凭据时只跑一次有限预算的 `cogcode` 会话（`--toolset cogcode_data` 跑数据分析，`--toolset cogcode_context` 跑选择/codemap/上下文）；外部 IO 前连接必须 IDLE；不打印 prompt/content/reasoning/key，失败保留 0700 journal。它不是 gate，不能单独证明完整运行时验收。
  6. V29 G8-A 受控联验（入口待实现）：`uv run --frozen python -m v29.runtime.g8_deepseek_live --real-provider-live`。只允许在显式 opt-in 的本地联验套件内，经真实 V29/V25 owner 调用官方 `https://api.deepseek.com/chat/completions` 上的 `deepseek-flash`；使用 disposable PG、回环 CopilotKit 与合成只读 fixture。进程只从继承环境读取 `DEEPSEEK_API_KEY`，不自行读取或 source shell 配置，不接受 key 参数或其他 provider 回退；缺 flag/key 时在构造 adapter、建库或联网前分别返回 `not_requested`/退出码 0 与 `credentials_absent`/退出码 2，均为零外呼。`--real-provider-live --smoke` 只执行一次无工具、有限预算的 DeepSeek 请求并验证 V25/Cordis 链，不能替代联合验收。仅模型 owner 持有凭据，浏览器/BFF/Swift 和测试子进程不继承。外呼前验证 DB 连接 IDLE、claim/boundary 已提交；按固定请求与 token/时间上限执行，无隐式重试或模型替换，未知不重发。只向 DeepSeek 发送合成 fixture 文本与脱敏工具结果，公开证据只留模型标识、状态、计数和摘要。普通自动化测试仍不联网；本入口未实现、联验未跑或只有 API smoke 均不算 G8-A 通过。
- 测试是独立可跑脚本（`uv run python ...`，退出码 0 = 通过），不是 pytest 套件。每个 stage 的 `setup_db.py` 会 DROP/CREATE 自己的库，并按 `v8/load.py` 的 `SQL_LOAD_ORDER` 累计加载全部已注册 SQL。
- 规格原文是唯一权威（`docs/designs/v8-dev.md`），`docs/analysis/v8-impl-digest/` 只作入口摘要。任何改动 MUST NOT 破坏既有 gate。
- `prompt-exports/`、`.pgdata/`、`.venv`、`/memory` 已在 `.gitignore` 中，不要提交。
