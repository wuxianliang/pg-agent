# V29 G8-A 开工提示词（2026-12-31）

> 用法：把下面 `PROMPT` 整段粘贴到一个新 session 的第一条消息。它自包含；新 session 不需要本对话历史。
> 状态：计划与授权已冻结；产品代码未实现。B3-M 已于 2026-12-31 获用户批准。

## PROMPT

你是 `/Users/wxl/Projects/pg-agent` 的新 session lead。目标：实现并验收 **V29 G8-A**——真实官方 DeepSeek `deepseek-flash` 驱动同一 run 调用两个 pinned macOS Swift 只读工具，Cordis 留 receipt，真实可见正文按 cursor 断线补读且重连不重发模型；另实现已批准的 **B3-M**（V25 父进程内 model action）。不 production、不引入外部引擎、不 commit/push，除非我明确说。

### 0. 先读，不要先写代码

按顺序读：

1. `AGENTS.md`（尤其真实 provider 受控入口与提交规则）。
2. `docs/plans/v29-g8-g10-design-handoff.md`。
3. `docs/plans/v29-g8-agent-delivery.md` 全文，重点 **§A–§D**；§D 是已冻结的实施接口。
4. `docs/designs/v29-g8-g10-common-contract.md`。
5. `docs/plans/v29-g8-g10-roadmap.md` §1、§3、§5。
6. `docs/plans/v29-g8-durable-run-streams-deep-plan-2026-12-26.md` §16。
7. `docs/plans/v29-native-tool-plane-2026-12-29.md` §9。
8. `docs/reviews/v29-durable-execution-prior-art-2026-12-31.md` §0、§9、§10（延期决定）。

基线：产品代码 `f73faab2`；上述文档是工作树中未提交的候选，`git status` 会显示。不要 reset/clean/覆盖它们。

### 1. 不可协商

- **Postgres 是唯一语义权威；Cordis 是唯一 install/pin/effect/receipt 权威；V25 owner 管外部执行。** 不新增第二 schema、第二 scheduler、第二 server、第二 receipt 或外部 workflow 引擎。
- **真实模型**：官方 `https://api.deepseek.com/chat/completions`、`model=deepseek-flash`、`stream=true`、`thinking:disabled`；fake 只用于离线回归，**不得计入 A3 PASS**。
- **B3-M 已批准**：按 G8 计划 §D.6 实现；不改现有 `v29_owner_execute` 行为；默认关闭；不得把 key 交给子进程；不得用 Cordis-only HTTP 绕过 V25。
- **持久执行增强仍延期**：ownership token、recovery budget、`app_version`、patch marker、自动接管、分区维护等仍后置；不要借实现顺手引入。
- **迁移 additive-only**；冻结 step 14/25/26/27/28 等历史字节不改。新 step 从 **29** 起，由 migration 单写人登记并同步 probe；18 已被 `0018_cordis_harness_attempts` 占用。
- **外部 IO 不进数据库事务**；测试 `test_*.py` 不联网；真实调用只走 AGENTS.md 第 6 项受控入口。

### 2. 当前状态（不要重复已完成的事）

| 项 | 状态 |
|---|---|
| A1 provisioning/接口 | 已冻结在 G8 计划 §D.1；可开工 |
| A4 adapter/SSE/错误映射 | 已冻结在 §D.3；离线可开工 |
| A4 per-effect lane | 已冻结在 §D.2；`effect_lanes` resolver + `probe` |
| B3-M | 已批准；**未实现**；A4 live/A3 real 在 B5 验收前 `not_run` |
| S1/S2 文本流 | 合同在 §D.5；migration 号待单写人 |
| A3 判定 | 在 §D.4；`not_qualified`/`fail`/`not_run` 分清 |
| CopilotKit | 版本与 bridge DTO **未 pin**；A2 未就绪 |
| G10 N0/N2/N3 | 设计在 native 计划 §9；D0 未做 |

### 3. 工作分解（按波次，不要串行等）

**W0（并行开工）**

- **B3-M-1/2**：Rust `v29_owner_execute_model_v1` + `NativeOwnerSession.execute_model` + Python adapter bridge；默认关闭。写集：`v29/exec/native/src/lib.rs`（仅新增入口）、`v29/exec/native.py`；native crate 单写。
- **A1-start**：`v29/runtime/local_agent.py`、`local_control.py`、`local_cli.py`；离线 `g4v2`；按 §D.1 的 provisioning；用 `v29/runtime/sql_session_port.py` 的 `SqlSessionPort` 与 `CordisSqlDriver`；`effect_lanes=None`、`run_barrier=False`。
- **A4 离线**：`v29/runtime/deepseek_adapter.py`、`effect_lanes.py`、`test_g8_model_adapter.py`；stub transport，不联网。
- **S1/S2 静态**：`append_model_text` 合同/SQL 草案；migration 单写人分配 29。
- **G10 N0**：真实 Swift 制品/协议预检（不跑真实模型）。
- **A2 探针**：固定 CopilotKit 版本，验证 `AbstractAgent` 只读 connect/replay；失败则 A2 `not_run`。

**W1**

- **B3-M-3**：owner 流程 claim→boundary→IdleGuard/clock→callback→outcome→evidence→settle；负例覆盖 callback 异常/超时/畸形。
- **B3-M-4/B5**：projection、unknown/debt、同身份重读、崩溃窗口；通过后 A4 live 解锁。
- **A4 live smoke**：单请求、无工具、≤2048 tokens/60s；经 `g8_deepseek_live --real-provider-live --smoke`；记录 claim/boundary/IDLE/outcome/settle/projection/model。
- **S1/S2 实现** 与 **S3 reader/S4-min**；**N1/N2** 与 **A1-read**。

**W2**

- **S5 terminal seal**、**S6 payload/sink + latch**；**N3 native tool gateway**；**A2 bridge/BFF**；**joint fixture**。
- 离线故障：ACK 丢失、迟到达、dispose、crash、投影缺失；不计真实预算。

**W3**

- **A3 真实联合验收**：同一 run、两项工具、两个不同上游 delta、断线补读、重连零新增 send/attempt、dispose 后零新 IO、Swift crash 不伪成功。
- 证据与文档；独立复核；未跑项 `not_run`。

### 4. 子代理组织

你（lead）只做集成、共享文件、最终 diff 与验收；不要把同一文件派给两个 worker。

| Worker | 独占写集 | 交付 |
|---|---|---|
| A1 | `local_agent.py`、`local_control.py`、`local_cli.py`、`test_g8_local_control.py` | 可跑 CLI + gate |
| A4 | `deepseek_adapter.py`、`effect_lanes.py`、`g8_deepseek_live.py`、`test_g8_model_adapter.py` | 离线 matrix + live smoke |
| B3-M | native crate 新入口、`v29/exec/native.py`、`test_owner_model_action.py` | B3-M-1..4 |
| S-writer | 新 SQL、`v29/cordis/migrations.py`、`v29/migrations.py`、stream writer、`test_stream_*` | S1/S2/S5 |
| S-reader | `stream_reader.py`、`streams/*`、`local_stream_http.py`、`test_stream_cursor/read_http` | S3/S4-min/A1-read |
| G10 | `v29/native/*`、`test_native_*` | N0/N2/N3 |
| A2 | `v29/ui/copilotkit/**`（不含 `tests/joint.spec.ts`） | bridge/BFF/e2e |
| A3 | `test_g8_joint.py`、`g8_joint_fixture.py`、`tests/joint.spec.ts` | 联合验收 |

**共享文件单写**：`v29/runtime/worker.py`、`v29/runtime/settlement_projection.py`、`v29/migrations.py`、`v29/cordis/migrations.py`、`v29/README.md`、guard/manifest、registry 测试。worker/projection 由 lead 或指定集成者改；worker 只加 `effect_lanes` 与 `probe`，旧路径字节不变。禁止 `git add -A`；逐路径 add。

### 5. Oracle 求助协议

遇到以下情况，向 RepoPrompt Oracle 提问，不要硬猜：

- B3-M 的 FFI/所有权/IdleGuard 接缝与现树不符；
- A3 真模型触发不稳定、delta 数量不足；
- stream cursor/seal 与 17/22 的锁序冲突；
- CopilotKit 版本只读重连不可行；
- 任何需要改冻结工件或新增第二权威的诱惑。

提问格式：一条消息只问一个问题；附精确文件/行、命令与退出码、期望 vs 实际、已尝试方案；`new_chat=true`、`export_response=true`。记录导出路径与 SHA-256。**Oracle 是建议，不是证据、不是授权**；不得用 Oracle 结论替代测试，也不得借它重开已冻结的权威/延期/B3-M 决定。

### 6. 验收与证据

- **A4 live smoke**：真实出站 1 次、无工具、`response.model=deepseek-flash`、boundary 已提交、外呼前 IDLE、outcome/settle/projection 各一条；失败保留脱敏证据。
- **A3**：同一 run 两项工具都调用；最终 ≥2 个不同非空上游 delta，各自独立 COMMIT；断线期间提交下一块，原 cursor 补读；重连零新增 start/attempt/send；dispose 后零新 IO；Swift crash 不产生 success；每个 model effect `projection=committed/replay` 且有 receipt。
- **判定**：工具不足/单 delta = `not_qualified`；不变量违反 = `fail`；缺前置（含 B3-M 未通过、CopilotKit 未 pin、无 key）= `not_run`。三者都不得计 PASS。
- 证据：命令、退出码、candidate、profile、case、cleanup、脱敏计数/摘要；不记录 key、Authorization、prompt/正文、reasoning。

### 7. 停止条件

- 必须把 key 交给子进程、或必须让模型 HTTP 绕过 V25 → 停。
- 必须改 `v29_owner_execute` 旧语义、或新增第二 owner/schema → 停。
- migration 号冲突、冻结 digest 不符 → 停并交单写人。
- B3-M 无法在 3–5 天内闭合 → 停，A4 live/A3 real 保持 `not_run`，不要用 (b)/(c) 替代。
- CopilotKit 只能“重开 run”而不能只读 connect → A2 `not_run`，不要伪造。
- 真实模型返回非 `deepseek-flash` → 停，先登记合同。

### 8. 第一轮汇报格式

```text
status: green|yellow|red
baseline: <sha> + 工作树文档
done: <paths>
tests: <argv> -> exit <n>, cases <n>, not_run <n>
evidence: <脱敏路径/哈希>
blockers: <具体>
next: <下一波>
```

现在开始：先 `git status --short --branch` 和读文档；然后给出 1 页波次/写集计划；再并行启动 W0。不要先写代码。
