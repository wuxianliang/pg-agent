# V29 × LispM：能否整体做插件，以及 Lisp 如何成为 V29 的一部分

**日期：** 2026-12-29
**状态：** 只读调查 + 设计提案。不是 Gate，不改生产代码，不宣称任何验收通过。
**对象：** `LispMachineLab/lispm`（umbrella `v0.33.0`，`components.eld`；Emacs Lisp + SBCL；AGPL-3.0-or-later）。
**基线：** `main` / `95678b93`（G7-2 已交付；G7-3/4/5 与 G9 未做）。
**问题：** lispm 能否整体作为 V29 的插件？还是拆成几部分，让 Lisp 语言成为 V29 的一部分？

---

## 0. 结论摘要

1. **整体作为 Cordis 插件：不行。** V29 的 plugin body 只有两种形状（`wasm_component`、`process_invoke`），而 LispM 是「Emacs 进程里的长驻 harness + SBCL kernel + 桌面 UI」；它没有 `install/pin/dispose` 语义，也不该有。
2. **整体作为「外部后端 + 薄 adapter」：可行，但只能当执行器。** LispM 侧必须放弃 provider / key / 审批 / agent 循环权威，只保留「跑代码、读 org、扫会话」这类能力。
3. **拆分可行，且有三块值得要：** kernel 的 Lisp 进程/世界、agent 的工具目录与策略语义、以及（独立于 LispM 的）Lisp→wasm 语言通道。
4. **「让 Lisp 成为 V29 的语言」有三条现成通道，两条今天就有证据：** `process_invoke` 插件 body（V25 script mode）与 Lisp world daemon（`v17` G1–G6 已绿）；wasm guest 通道有 Calcit 实测（10,144 B、0 imports、两轮一致），但要你先做 scope 决策，且只对「为 wasm 写的 Lisp」成立，**不是 SBCL/Elisp**。
5. **真正的缺口不是语言，是两件事：** 长驻 process body（daemon）合同，以及「只能有一个 harness 权威」的边界。前者与被搁置的 RepoPrompt 提案是同一块基础设施。
6. **推荐顺序：** P0 用 `process_invoke` 打通 Lisp 工具链闭环 → P1 与 RepoPrompt 合并立一个 daemon gate → P2（可选）Calcit guest spike。**不要**把 LispM 的 agent/provider/审批/记忆搬进来。

---

## 1. V29 的硬合同（决定拆分边界）

以下均为仓库内已实现或已冻结的事实，不是提案：

| 约束 | 事实 | 证据 |
|---|---|---|
| **body 闭集** | `wasm_component` / `process_invoke`，无第三种 | `v29/cordis/sql_command_port.py:99` |
| **phase 闭集（七值）** | `driver/input/context/model/tools/gate/output`；**v1 只有 `model→model_call`、`tools→tool_call` 可 live 注册**，其余是保留相位 | `v29/cordis/slots.py:19-35` |
| **`prompt` 已删除** | guest 不能拉起审批/同意通道；审批是 host-mediated interaction / operator approval | `docs/plans/v29-aw-plugin-layer-shape-2026-12-20.md` §Q4 |
| **workspace/memory/event 不是 phase** | 显式禁止；做成 slot 等于造第二写权威 | 同上 §Q3 |
| **tool_call 是 effect** | 预算、审批、attempt/fence、receipt、`ToolResultRecord`；失败/unknown 不得伪 success | `docs/plans/v29-repoprompt-port-split-2026-12-29.md` §1 |
| **长任务走 run** | G4 六动词 `start/poll/wait/cancel/steer/respond`，不是同步 tool | 同上 |
| **wasm guest 限额** | 零 import、同步、单 export `step`、每个 step 新 Store/Instance、≤65,536 B | `v29/wasm/pgagent_wasm/contracts/pgagent-fiber-core-1.0.0-fiber/expected.wit`；`v29/README.md` G5 |
| **host import 默认关** | `fiber-host@1.1.0` 有 `invoke/query` 两个 import，但 **disabled by default**，G7 未完成 | 同上；`.../pgagent-fiber-host-1.1.0-fiber/expected.wit` |
| **async 是新 world** | G9 用 WASI 0.3 形状，但 **NR-1：无持久栈**，不许保存 Store/Instance | `docs/plans/v29-g9-async-multilang-plugins-gate-2026-12-29.md` §1.1 |
| **process 是 one-shot** | `argv0` 绝对路径 + `/dev/fd/N` 脚本；`env_clear` 后精确 env；响应 ≤64 KiB；**macOS 无 executable mode**；无 daemon/session | `v25/process/README.md`「范围与硬边界」 |
| **生产未授权** | V29 全局：production activation 不授权；`process_invoke` executor 目前是 integration-only | `v29/README.md`；`v29/g3_contract_v2.py:143` |

**推论：** 任何想进 V29 的东西，必须先回答「你是哪种 body、占哪个 phase、被谁审批、失败算什么」；LispM 回答不了这套，因为它的设计前提正相反。

---

## 2. LispM 是什么（事实，不含评价）

**umbrella = `components.eld` 的版本清单**，不是代码；真正的东西在六个仓库：

| 仓库 | 角色 | 语言 |
|---|---|---|
| `lispm-desktop` | 经典桌面壳、窗口管理、Control Panels、App Store | Emacs Lisp |
| `lispm-agent` | Emacs 内 agent：org transcript、Elisp 工具、MCP/ACP、skills、roster | Emacs Lisp |
| `lispm-kernel` | SBCL 运行时：后台 worker、`lispm-exec`、local HTTP、WebSocket | Common Lisp (SBCL) |
| `lispm-auth` | 加密 key store | Emacs Lisp |
| `lispm-security` | 静态分析、tool pinning、OSV 检查 | Emacs Lisp |
| `lispm-ui` | 纯 UI & SDK：控件、布局、`lispm-kit`、`lispm-llm-provider` | Emacs Lisp |

**设计命题（`lispm-agent/DESIGN.org` 原文）：** 「In the usual agent architecture the editor is a client of the agent… LispM turns this around: **Emacs is the harness**.」agent 是 Emacs 进程里的长驻 Lisp 对象；context 是一个 buffer；tools 是 Lisp 函数；approvals 是 org TODO 状态；记忆是 org 文件 + git。

**kernel 协议：** Emacs 把 SBCL 当子进程，**一行一个 S-expression** 通信（`submit`/`chunk`/`done`）；jobs 含 `:exec`、`:llm-stream`、会话扫描、package 下载；kernel 崩溃不带走 Emacs，emacs 侧有指数退避重启。

**License：** umbrella、agent、kernel、acp、desktop、ui、auth、security、rotom 全部 **AGPL-3.0**。

---

## 3. 为什么「整体作为插件」不成立

1. **形状不匹配（硬约束）。** body 只有 wasm（≤64 KiB、零 import、同步）与 one-shot process。LispM 需要的是长驻 Emacs + SBCL 线程 + 事件循环 + UI 状态。把它塞进 `process_invoke` 等于每次工具调用重启一个 Emacs，不是集成，是行为艺术。
2. **权威冲突（设计层）。** V29 把 model、tools、审批、run 的权威放在 PostgreSQL/Cordis（pin/inverse/receipt/unknown）。LispM 把同一批东西放在 Emacs 的 hash table 和 org 文件里。两个 harness 同时在线，只能有一个是权威；V29 的 pin/dispose 语义要求 provider 是它生命周期里的对象，而不是「另一个编辑器里正在跑的东西」。
3. **没有 phase 落点。** LispM 的 org context 想对位 `context` —— 但 `context` 是保留相位，不是 live slot；approvals 想对位 `prompt` —— 已被删除；memory 想对位 workspace/memory —— 明令不是 phase。它能对上的只有 `tools`（live），这恰好说明它只能被降级成 tool stack 的提供者。
4. **License。** 全家 AGPL-3.0。任何「编进 V29 进程」的复用都会把 copyleft 带进 pg-agent；进程边界（arm's length）是唯一干净的边界。**架构边界和法务边界在这里指向同一个答案。**
5. **确定性/身份。** V29 的 admission 绑 artifact digest、两轮构建字节一致、runtime identity digest。SBCL 解释执行没有「构建产物」；V25 的 runtime identity 只哈希 `argv0` 字节，SBCL 的 `.core`/contrib 不在内（`v17` 只能用 `lisp-implementation-version` 兜底）。这不是不能做，是要显式设计。

---

## 4. 拆分映射（component → V29 归属）

三分法沿用 RepoPrompt 提案：**插件**（有生命周期、跨调用状态）、**工具**（单次 `tool_call`）、**run**（长任务、可取消）；外加 **adapter**（纯传输层，不是插件）。

| LispM 部件 | V29 归属 | 落点 | 判断 |
|---|---|---|---|
| `lispm-kernel`（SBCL worker / exec / world jobs） | **执行后端** | `process_invoke` 工具，或未来的 daemon body | **最值得要**；`v17` 已在仓库内证明这条路（见 §6） |
| `lispm-agent` 的工具目录、策略/审批语义 | **设计输入**，不是代码 | `slot:tools:<stack>` 的 descriptor/class 划分 | 复用「按副作用分类」的语义，不复用其运行时 |
| `lispm-agent` 的 agent 循环 / org transcript / 记忆 | **不复用** | G4 run + Cordis 持久对象 | 搬进来 = 第二套 harness 权威 |
| `lispm-agent` 的 MCP client | **adapter** | 未来 MCP adapter（现在只有计划稿） | LispM 是 MCP 消费者；V29 目前没有 MCP 实现 |
| `lispm-acp` | **adapter** | 无对应实现 | 只能作为外部集成参考 |
| `lispm-auth` | **不复用** | V29 provider gateway / key 权威 | 直接冲突 |
| `lispm-rotom`（模型网关） | **不复用** | `slot:model:*` | 同上；V29 每个 run 恰好一个 `model_call` |
| `lispm-security`（静态分析/OSV） | **工具**（只读查询） | `slot:tools:*` | 可以作为「扫描/查询」工具，不能当 admission 权威 |
| `lispm-desktop` / `lispm-ui` / `lispm-browser` / `lispm-store` | **host/UI concern** | 不进 V29 | V29 是后端 runtime；UI 是另一层 |

**一句话：** LispM 能贡献的是「一个真正的 Lisp 执行世界」和「一套工具分类学」，不是「一个 agent 运行时」。

---

## 5. 让 Lisp 成为 V29 的一部分：四条通道

| # | 通道 | 今天的支持 | 证据 | 缺口 | 适合 |
|---|---|---|---|---|---|
| **L1** | **Lisp 作为 `process_invoke` 插件 body** | 结构上已支持（body 闭集包含它） | `v25/process/README.md`：verified bytes → 私有 fd → `sbcl --script /dev/fd/N`，`env_clear`、64 KiB 响应、无 retry | executor 目前 integration-only；SBCL runtime identity 需补 core/版本钉；`sbcl` 需在可信根内 | 一次性纯函数：`eval`、格式化、解析、检查 |
| **L2** | **Lisp world 作为 daemon** | **仓库内已有实现（v17）** | `v17/lisp/src/worldd.lisp:1-46`：scan-driven、lease/fence、每个 job 从 CURRENT revision 导入全新 world、单事务 publish+journal+complete | V29 侧缺「长驻 process body」合同；与 RepoPrompt P3 是同一块 | 有状态 Lisp 世界：`lisp_eval`/`lisp_develop`、agent 长大工具 |
| **L3** | **Lisp 作为 wasm guest** | 技术可行，未进 scope | `docs/reviews/v29-g6-preflight-calcit-note-2026-12-26.md`：Calcit minimal component **10,144 B、0 imports、两轮 SHA 一致** | G6 已 closeout 为 B scope（C17+Rust+MoonBit）；加 Lisp 是 scope 决策；SBCL/ECL 无 wasm 后端（`v29-g9-0-language-expansion-2026-12-29.md` §6） | 真正的 Cordis 插件：可 pin、可 dispose、可进 G7/G9 |
| **L4** | **解释器 guest + 源码当数据** | 不支持，也不建议 | — | admission 绑 artifact digest；源码变数据后插件 identity 变成「解释器+源码」双哈希，等于新增动态代码准入 gate | 只有明确要做「用户上传 Lisp 脚本」时才考虑 |

**关键区分：** L1/L2 的「Lisp」是 SBCL（真 Lisp，但不是 wasm）；L3 的「Lisp」是 Calcit（是 Lisp 方言，但需要为 wasm 重写）。**没有一条通道能让 SBCL 或 Emacs Lisp 变成 wasm 插件** —— 这是工具链事实，不是取舍。

---

## 6. 仓库内已有的两块硬证据

**（1）`v17` 已经是一个「Lisp world」实现，且 gate 全绿。**
`v17/README.md`：v12 的七份 SQL 只读加载；SBCL worker 用 postmodern 直连 Postgres，替代 Python `QueueWorker`；G1 store / G2 world / G3 queue / G4 lisptools / G5 develop / G6 repair 全 green。其 world daemon 的崩溃语义恰好与 G9 的 NR-1 同构：

- 每个 job 从**持久 CURRENT revision** 导入全新 world，不跨 job 保留内存状态；
- publish 与 `complete_job` 在**同一事务**，崩溃即「未结算」，由 lease fence 重放；
- 没有保存的活栈，没有 uncertain 窗口 —— 用 COMMIT 替掉 jiti 的 fsync 之舞。

这正是把 LispM 的「live image」翻译成 V29 语言后应该长成的样子：**image 不是持久栈，是 Postgres 里的一份 revision。**

**（2）Calcit 证明「Lisp 能进 64 KiB 的 guest」。**
同一份实测：core 9,810 B、component 10,144 B、0 imports、两轮构建字节一致。对比 JS/TS 最小 973,588 B（超限 14.8×）—— 这解释了 G6 为什么最后选 C17+Rust+MoonBit。

---

## 7. 推荐路线

| 阶段 | 内容 | 验收 | 需要的决策 |
|---|---|---|---|
| **P0**（小，无 gate） | 用 `process_invoke` 做一个 `lisp.eval` 最小闭环：manifest + `sbcl --script` artifact + 一次 live `tool_call` + receipt + 失败/超时矩阵 | V29 的 effect 纪律能完整包住一个 Lisp 进程；`env_clear` 后看不到 PG/provider key | 无（沿用现有 V25 profile） |
| **P1**（中，新 gate） | **长驻 process body（daemon）合同**：install 启动、dispose 停止、restart/unknown/debt、fd/进程组纪律；把 `v17` 的 worldd 作为第一个实例 | restart/unknown/crash 矩阵；零残留；与 RepoPrompt P3 共用同一 gate | 是否与 RepoPrompt 合并立项 |
| **P2**（可选，scope 决策） | Calcit/Lisp guest spike：用 Lisp 实现 G6 的 `step` 语义，走 G5 admission/execute_step，量体积/确定性/import | 两轮一致 + 64 KiB 内 + 0 import；否则明确 NO-GO | 是否把 Lisp 加入 G6/G9 语言集 |
| **P3**（明确不做） | LispM 的 provider/key/agent/审批/记忆/UI | — | — |

**P1 是真正的杠杆点：** RepoPrompt 需要 daemon 才能「真插件」，LispM 需要 daemon 才能「真世界」。两个需求卡在同一个缺失能力上，应该合并成一次设计，而不是各做一半。

---

## 8. 待裁决

1. **目标是哪一个？** (a) 把 LispM 的能力搬进 V29；(b) 让 Lisp 能写 V29 插件/工具；(c) 让 V29 跑一个 Lisp world。三者路线不同，P0 相同，P1/P2 分叉。
2. **「Lisp」指哪一门？** Elisp（只能在 Emacs 里）、Common Lisp/SBCL（进程/世界，非 wasm）、Calcit（wasm guest）。三者不能互相替代。
3. **daemon gate 是否与 RepoPrompt P3 合并？** 建议合并。
4. **license 边界是否固定为「只允许进程边界」？** 建议是；这也和 V29 的 body 形状一致。
5. **插件 identity 是否接受「artifact digest + 解释器/core digest」双哈希？** 若接受，L1/L2 才可进 admission。
6. **是否接受「每次调用 fresh world、不保存活栈」？** 若接受，LispM 的「live image」只能以 checkpoint/revision 形式进来。

---

## 9. 非目标

- 不把 LispM 的桌面/UI/App Store 搬进 V29。
- 不在 V29 里复制第二套 agent/provider/审批/记忆权威。
- 不声称 SBCL/ECL 可编译为 wasm component（它们没有 wasm 后端）。
- 不在本文改 V25/V29 生产代码、不开新 Gate、不宣称任何验收。
- 不因为「Lisp 是 Lisp」就跳过 admission/预算/回执/审批。

---

## 10. 证据位置

- V29 合同：`v29/cordis/sql_command_port.py`、`v29/cordis/slots.py`、`v29/README.md`（G5/G6/Pre-G7）、`docs/plans/v29-aw-plugin-layer-shape-2026-12-20.md`。
- V25 process：`v25/process/README.md`；`v29/runtime/harness_process.py`。
- G9：`docs/plans/v29-g9-async-multilang-plugins-gate-2026-12-29.md`；`docs/reviews/v29-g9-0-language-expansion-2026-12-29.md`。
- Calcit：`docs/reviews/v29-g6-preflight-calcit-note-2026-12-26.md`。
- v17：`v17/README.md`、`v17/lisp/src/worldd.lisp`、`docs/plans/v17-sbcl-worker-plan-2026-10-06.md`。
- LispM：`LispMachineLab/lispm` `README.org`、`components.eld`；`lispm-agent/DESIGN.org`；`lispm-kernel/README.md`（本次为只读外部调查，未 clone）。
