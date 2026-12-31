# V29 G8：首个可用 Agent 与原 G8-F 的交付计划

基线 `f73faab2`；未实施。共同语义见[共同合同](../designs/v29-g8-g10-common-contract.md)，依赖见[路线图](v29-g8-g10-roadmap.md)。[CopilotKit 研究](v29-g8-copilotkit-frontend-research-2026-12-26.md) 保留为研究；其 G8-A 范围由本计划的 **G8-A 本地 Agent** 取代，其 G8-B 对应主设计原 G8（这里称 **G8-F**）。G8-A 不是 G8-F，也不是上线许可。

## A. 客户端选择与最小行为

| 路径 | 优点 | 代价 / 本轮裁决 |
|---|---|---|
| CLI / 薄 UI 先行 | 最快隔离 worker、receipt、cursor，语言栈少 | CLI 留作诊断与一致性测试；后端可以先走 CLI，但不能替代联合验收前端。 |
| CopilotKit | 真实聊天界面验证 AG-UI 与刷新/重连 | **用户选择纳入首版**。仅本地回环、自定义 `AbstractAgent`/bridge、窄 BFF；不使用 BuiltInAgent、SDK 直连模型或内存/SQLite 权威 runner。若版本不能只读 connect/replay、只能 start，停该切片，不用变相 POST 新 run 代替。 |

首版只有本地已认证单 principal、一个预置受信 Agent 配置、真实 DeepSeek API `deepseek-flash`、两项 pinned Swift 工具、答复/工具状态、terminal 和可按 cursor 续读。禁 provider/agent CRUD、任意 URL/模型选择、在线 secret 设置、operator 面板、steer/interaction 全矩阵、多用户/远程。首版 UI/CLI 不暴露 stop/cancel（S5 仍测受管入口的 `terminal_cancelled` 防回归）；以后若暴露，只向现有 G4 `cancel(expected_run_id,expected_generation)` 发独立有鉴权命令，回显 accepted/rejected 而非“已杀模型/撤销副作用”。关闭浏览器或 abort SSE 只释放订阅。

本地 BFF 启动时锁定版本，Python Control API 只监听受信本地通道（优先 Unix socket）；回环仍需服务器认证、固定 origin / CSRF 防护、不信任浏览器自报身份。`POST start` 用稳定 `request_key`、canonical input 做 replay/conflict；后台 worker 是独立于 Next.js BFF 的本地 Python 受信进程：start 提交后，向单 worker 投递该 run 的有界唤醒，唤醒不是事实；其 job 只在已有 Cordis claim/fence 获准时执行。重连和 start replay 不会再驱动；首版不承诺 Python owner 整进程重启后自动恢复或自动重发，若丧失确定性保持 queued/recovery 状态，由后续恢复合同收口。`GET snapshot` 和 `GET stream` 都按 principal、session、run、generation 授权；GET 绝不 drive/claim/start。AG-UI `threadId/runId` 是传输关联，不是 V29 认证身份；以权威 run/message/effect 标识做映射，UI 将 commit cursor 与已应用的 per-message 状态一并保存；无可信本地快照时从授权起点重建，不拿或只信浏览器消息数组。`TEXT_MESSAGE_*` 只来自已提交的 DeepSeek 可见正文块；每个非空上游 `content` delta 原样触发一次 `append_model_text` 独立提交，不合并且不切分，不保证 token 边界；terminal 只在补完 marker 前可见数据后映射。若 sink 降级，使用同 message ID 的已验证最终文本替换/补齐，而非在已有前缀后重复追加。未知、cleanup pending/debt 和被阻止状态显式非成功；工具结果卡片用 Cordis receipt 的安全摘要，不送内部证据、源码原始结果、reasoning、provenance secrets 给浏览器。

## B. 可直接分派的切片

执行者使用[路线图的证据格式](v29-g8-g10-roadmap.md#4-验收与证据格式)；下列新增脚本均为待建，Python 命令前缀默认 `uv run --frozen python`。A1-start 与 A1-read 在 W0 先共定鉴权、DTO 和错误映射。A1-start 拥有 `POST start` / `GET snapshot`；A1-read 独占 Python `GET stream`（有界 long-poll，组合 S3 reader 与 S4-min subscriptions，HTTP 等待不占 DB 事务）；A2 只消费 DTO、把它转为 AG-UI 浏览器订阅。A2 随包新增离线 `pnpm --dir v29/ui/copilotkit test:e2e`，浏览器与本地服务使用锁定版本、测试自管临时端口，在新 runner 环境无已有依赖时 `not_run`；A3 的离线矩阵在同一套命令中选择 joint fixture；真正的 provider 联验只由 [AGENTS 的 V29 受控入口](../../AGENTS.md#其他既有约定勿违反)启动，同一 Playwright 场景连接该实际运行实例。fake/stub、负例注入与真实联网证据分别结算，前者不能替代 A3 的真模型成功链。

| ID、目标 / 非目标 | 依赖；独占写集（路径为计划） | 验收入口与正反例 | STOP / 证据 |
|---|---|---|---|
| A1-start G4 预置配置、fake 模型、start/snapshot 与诊断 CLI；不改 run 状态机 | 共同合同、[§D.1](#d1-a1-provisioning)；离线 profile 用 `g4v2`（`CordisSqlDriver` 依赖 `advance_v2`=migration 12，`g4` 缺该步）；新 `v29/runtime/local_agent.py`、`v29/runtime/local_control.py`、`v29/runtime/local_cli.py`；共享 worker/composition 只由集成者修改；新 `v29/tests/test_g8_local_control.py` | 现有 `v29/tests/test_session.py`、`test_agent_loop.py`、`test_terminal_barrier.py` 回归。新 gate：合法请求启动一次，fake 两次模型 effect（工具前后）经过真实 SessionAPI 与 `CordisSqlDriver`，A1-start 可显式用 fake 工具回归 slot，不引入测试 `SqlDriver`、不计作 native 资格；同键重读、异 payload conflict、未授权/陈旧 generation 拒绝；未安装 native 不准偷偷退到 fake tool | 未找到真实 SessionAPI/Driver 或需直写权威表则停；记录请求/effect/receipt 计数、DB 事务状态和默认路径回归。 |
| A1-read Python HTTP 读适配；不拥有 start/drive 或浏览器事件 | A1-start 的 auth/DTO 合同、S3/S4-min；独占 `v29/runtime/local_stream_http.py`、`v29/tests/test_g8_read_http.py`（与 A1-start 只交换端口） | 待建 gate：真实 reader 的两页按 cursor 补读且请求计数不驱动 worker；伪身份/错绑定/未授权/过期 cursor 显式拒绝；断开释放 listener、无 cancel/claim。 | 若还需要复用 start 路由或持 PG 跨网络等待则停；留事务 IDLE 采样、授权差分和零派发计数。 |
| A2 CopilotKit bridge + BFF + Chat；不实现业务/生产管理 | 可用 mock 先并行；集成依赖 A1-start/A1-read DTO + S5/S6 真文本；新 `v29/ui/copilotkit/**`（锁文件与浏览器测试包含在内，`tests/joint.spec.ts` 专属 A3、不并写） | 待建 `v29/ui/copilotkit/tests/agent-reconnect.spec.ts`，固定版本的离线 runner，从终端实际 trace 验证：实时看到 chunk；刷新/重启 BFF 后接原 run，无二次 start；有/无已存 UI snapshot 都一致。拒绝跨 principal、伪 threadId、错误版本 cursor、CSRF/错 origin；断线不 cancel | 若组件只支持重开 run 或前端需 provider key、未提交字节、第二日志，停并写 pin/协议复现；证据保留脱敏 AG-UI frames 与 trace、后端计数。 |
| A4 DeepSeek Flash adapter 与受控联验入口；A3 硬前置，默认不联网、非生产 | A1 模型 slot；[B3-M](#d6-b3-ma4-live-的硬前置) 与 B3/B5 的窄 V25 接缝（model claim、已提交 boundary、IdleGuard、真实 outcome 与 Cordis projection、同身份重读及 `send_uncertain` 保守停止），不等待整个生产恢复轨。新 `v29/runtime/{deepseek_adapter,g8_deepseek_live,effect_lanes}.py`、`v29/tests/test_g8_model_adapter.py`；共享 `v29/runtime/{worker,settlement_projection}.py` 只由集成者改，按 effect 选择结算 lane 并加只读 `probe`，见 [§D.2](#d2-a4-per-effect-lane) 与 [§D.3](#d3-a4-deepseek-adapter)。 | 普通测试以 stub transport 验真实协议形状：多帧工具参数组装、同一响应两个不同 `tool_call_id` 分别映射到 `slot:tools:repo_read_file` 与 `slot:tools:repo_get_code_structure`（无重复 key）、tool message 配对、正文 delta、finish/usage；缺 opt-in/key 零 IO，URL/重定向拒绝、断流不成功、未知不重发、错误脱敏。A4 退出必须同时有离线 stub gate PASS 和 `--real-provider-live --smoke` 的单请求、无工具实测 PASS（≤2,048 tokens/60s）；记录 V25 claim/boundary、外呼前 IDLE、outcome/settle、出站计数和 `response.model`。该 smoke 与 A3 分开计预算，不能替代 A3。 | 没有真实 owner 路径、事务 IDLE 检查、密钥隔离或 smoke 实测则 A4 不退出；B3-M 未通过时 live smoke 只能记 `not_run: model_action_profile_unavailable`；不能用旧 smoke、独立 curl、mock、其他 DeepSeek 模型或其他 provider 代替。 |
| A3 首个三轨联合资格验收；不是完整恢复 | A1-start+A1-read+A2+A4+B3-M + G8-S 首版 + G10-N0…N3；集成者独占 `v29/tests/{test_g8_joint,g8_joint_fixture}.py` 与 `v29/ui/copilotkit/tests/joint.spec.ts`；其中 `test_*.py` 永远离线 | 必须由真实 `deepseek-flash` 在同一 run 的多轮合法 model effects 中返回两项工具调用（可一轮或分轮）；判定见 [§D.4](#d4-a3-真模型判定与夹具)：工具不足或最终非空 content delta 少于两个记 `not_qualified`，不变量违反记 `fail`，缺运行前置记 `not_run`，三者都不得计 PASS，且不自动重新发起实验；真实 macOS Swift 从合成只读 workspace 执行 `read_file` 与 `get_code_structure`，Cordis 留 receipt，结果进入后续真实模型请求，最后正文至少两块独立提交；浏览器断线期间提交下一块，按原 cursor 补读并观察 terminal，重连无新增外呼或 attempt。另跑离线受控 crash/dispose/迟到/回收负例，不为测试故障重复付费。 | B3-M 未通过时真实联验只能记 `not_run: model_action_profile_unavailable`，不得用 fake 计 PASS；缺任一实际 provider send/V25 outcome、每个 model effect 的 `projection=committed/replay`、对应 Cordis receipt 序号、两个不同工具 call 的专属 key/pin、native receipt、工具结果回传、chunk 提交或重连计数即不通过；dispose 后对已退休 activation 的新调用必须零 spawn/零外呼，真实 Swift crash 不得产生 success receipt，`response.model` 必须精确为 `deepseek-flash`（其他返回值须先登记新合同，不得现场放行）；记录请求模型与响应模型（如有）、实际出站发送次数与每次 effect/boundary、receipt 摘要、chunk cursor/marker、IDLE 和 cleanup。 |

**A3 固定测试编排。** 一块的定义是“一个非空上游 content delta 对应一次独立 `append_model_text` 提交”；必须观察到至少两个不同上游 delta 分别产生两次 COMMIT 才满足文本流判据，只有一个 delta 时记 `not_qualified`，不得本地切分、合并或拿最终全文补块。使用 [g8-local-agent 拟建 profile](v29-g8-g10-roadmap.md#3-并行分派与单写点) 的 clean scratch PG。以 test-owned fixture 的独立 observer/latch 等 `chunk-1` 提交并由 UI 应用，记录 `cursor_1` 后切断浏览器连接；断线期间不重启 worker、不改变 run；latch 只作用于 sink 提交时机，用 latch 释放 `chunk-2` 写入并查到其已提交事实，再通过原 session/run 的授权 GET 重连（有缓存与无缓存各一个场景）。在最后一条模型请求已经发出后触发断线，之后仅释放正文分块；比较真实出站计数、V25 boundary 和 effect attempts，确认重连带来零新增外呼和零 start/cancel。另用同步钩子在 native 子进程已收帧、未回包时注入崩溃；对「明确已进入 IO」与「撤销赢在 admission 前」分别判 unknown 与零新 send。用事件/receipt/marker 约束排序，不能仅比较 sleep 后的 UI 画面。`g8_deepseek_live` 是唯一父进程：它启动 scratch PG/profile、worker 与 BFF，在受信父进程内 import `g8_joint_fixture`，仅以显式 `--joint-control <unix socket>` 开放权限受限的测试控制 socket（缺省关闭，部署不挂此路由）；启动 Playwright 时剥离 provider/PG 环境变量。S6 的 chunk latch 接口与 N2 的 crash/迟到响应钩子均在 W0 冻结、默认关闭，分别由 S6/N2 单写人提供，不由集成者叠补丁。证据分别记录受控父进程和已 scrub 的浏览器测试进程 argv 与退出码。再用测试 transport 缓存一个原本有效的 Swift 响应，撤销提交后才放行，断言无新成功/重复 receipt；单独注入 close/reap 确认失败，观察 `cleanup_pending` 或 `unknown` 与 debt、无 `finalize_dispose`，测试 teardown 仍必须确证实体 child 已退出。这两类注入不替代真 Swift 正例和真实崩溃负例。

**A4 真实模型合同。** Cordis model contribution 固定官方 Chat Completions endpoint、`model=deepseek-flash`（[DeepSeek 官方模型页](https://api-docs.deepseek.com/quick_start/pricing/)明确使用此 ID，旧名 `deepseek-v4-flash` 不用）、`stream:true`、初版 `thinking: {type: disabled}`（[官方模式合同](https://api-docs.deepseek.com/guides/thinking_mode/)）和非秘密配置版本。受管 owner 校验完整工具调用及 `tool_call_id`，只归一化可见 `content` delta，不将 `reasoning_content` 纳入展示/日志。双工具的 fixture 均为合成文件，响应经上限、路径摘要与字段过滤后才回送模型。联验每次只启动一个目标 run，最多 4 次实际模型请求，每次最多 2,048 输出 tokens、60 秒，输入 ≤32 KiB；无隐式重试、故障不自动重跑、安全负例离线。启动器仅从调用者已导出的 `DEEPSEEK_API_KEY` 读取，不直接读或改 `.zshrc`，不把凭据传给 Next.js、Swift、浏览器或其测试 subprocess；操作者可从自己的交互登录 shell 启动 `zsh -lic 'exec uv run --frozen python -m v29.runtime.g8_deepseek_live --real-provider-live'`，使 `.zshrc` 已导出的变量只留在该受控进程内；只有模型 owner 有权使用。无 key、认证拒绝、限流、非预期模型或不完整流要记录实测失败/未执行，不回落 fake。公开证据不含 key、Authorization、原 prompt/正文/tool payload、reasoning；不新增 ProviderProfile 管理权威。

## C. G8-F（原 G8）：故障、恢复、安全与 reference freeze

**范围提示：** 依[路线图 §5](v29-g8-g10-roadmap.md#5-外部先例候选机制与持久执行增强的延期决定)，F1/F2 当前只验证已声明的提交、身份、结算与读取语义；ownership token、recovery budget、`app_version`、patch marker 等是[先例审查](../reviews/v29-durable-execution-prior-art-2026-12-31.md)中的候选机制，**不是本阶段前置**。不得因 F1 存在 crash 向量就宣称已具备通用 durable execution。

沿用[主设计 §13、§16](../designs/v29-multilang-cordis-agent-2026-12-09.md#13-实施阶段与硬门槛)的原范围，不拿 G8-A、SPA 或 G8-S 子集替代。早期开矩阵/失效模型，最终关闭只对明确纳入的能力结论负责；历史 V25/source evidence 不重写。以下路径与主设计写边界对齐；并发/资源用矩阵独立向量，不把同 UID 逃逸标为已隔离。

| ID、范围 | 依赖 / 写集 | 验收与停止条件 |
|---|---|---|
| F1 crash/concurrency 与 observer 隔离 | 全部被消费的生产形状 seams（包括路线图 C1–C4 中适用项）；拟建 `v29/tests/test_crash_matrix.py`、`test_observer_isolation.py`，复用现有 `test_cordis_concurrency.py` 等。 | 正：已提交且 ACK 丢失只读返回同 receipt。负：claim/boundary/outcome/settle 竞态、观察者/第二写者拒绝、缺 inverse/双 effect/假 success 判失败；有 `not_run` 不冻结；留独立 observer 差分。 |
| F2 安全、资源、恢复 | F1 合同、B2/B5/C2/C3 对应路径；拟建 `v29/tests/test_security_matrix.py`、`test_restore.py`；受影响 stream G8-S 完整矩阵。 | 正：同 generation 正确重读、可信根/正常 scratch restore 对账后才 reopen。负：symlink/运行时替换、凭据泄漏、executable-mode、资源超限、截断 CAS/JSONL、旧 PG 点、错误 owner epoch、收殓失败记 debt；任何恢复前新派发即停；留 RR-001…007 和资源预算。 |
| F3 独立复核与冻结 | F1+F2、已声明各 gate 证据、相应文档；主设计列出的 `docs/tutorials/v29-plugin-authoring.md`、`docs/runbooks/v29-operations.md`、`docs/reviews/v29-{conformance-matrix,deviation-ledger,final-review}.md`；README 单写。 | 正：按冻结输入重算、两轮支撑足够、零 blocker/major。负：跨候选混证、任何声明范围内必测缺项即拒绝冻结；文档评审不可顶替机器证据。 |

## D. G8-A 实施接口附录

2026-12-31 Oracle 评审后冻结；把 A1/A4/A3 补到可直接写代码。只约束 G8-A，不改变共同合同、路线图 §5 的延期决定或 G8-F 分母。

### D.1 A1 provisioning

**profile。** 离线 A1 使用 `g4v2`（`1,2,3,4,5,7–12`），**不用 `g4`**：`CordisSqlDriver.step` 调 `advance_v2`，该函数在 migration 12；`g4`（`1–5,7–9`）缺它。`session_refresh_run` 在 migration 9，`advance` 在 7，均已在 `g4v2` 内。

**固定 slot 与预算。**

```text
slot:model:main
slot:tools:repo_read_file
slot:tools:repo_get_code_structure
budget = {"steps": 8}
catalog = {"owner_fiber_id": <runner fiber>, 仅此一个键}
```

`session_start` 的 `exact_keys` 只接受上述 budget/catalog；`{"steps":8,"tokens":...}` 或 `{"owner_fiber_id":...,"model":...}` 均 `invalid_args`，零 run、零 wake、零外呼。

**调用顺序**（与 `test_agent_loop._open_world` 同构；`local_agent.py` 不得 import 测试模块）：

1. bootstrap：`_load_step_registry(profile="g4v2")` + `_apply_registered_steps`。
2. loader：install root → activate root，取 `root_owner`。
3. loader：install model provider（`slot:model:main`，`g4-model-v1`）→ activate。A1 用离线 fake model contribution；A4 改为 V25 owner 支持的 model contribution，只影响新 run 的 pin，不改在途 run。
4. loader：A1 离线 fake 工具：分别 install/activate `repo_read_file`、`repo_get_code_structure`（`g4-tools-v1`）。A3 必须换成 G10 的 native contribution，不能把普通 G4 capability 当 native 资格。
5. loader：install runner，`requires` 上述三个 slot → activate，取 `runner_owner`。
6. runtime：`SessionAPI(SqlSessionPort(conn)).start(principal=..., client_session_key=..., request_key=..., input={"text":...}, budget={"steps":8}, catalog={"owner_fiber_id": runner_owner.fiber_id})`。
7. runtime：`CordisSqlDriver(worker_conn, observer=observer_conn, claim_owner="g8-local-worker")`；A1 用 `RuntimeWorker(driver, gateway, max_steps=16, effect_lanes=None, settlement_projection=None)`，走原 legacy 路径；A4/A3 才注入 resolver 与 projection。A1 以 `run_barrier=False` 运行，不启用 terminal barrier（`barrier_stage` 的六阶段版本在 migration 13，`g4v2` 不含）；barrier 回归仍是既有独立 gate，A3 的 `g8-local-agent` 才带 13。

**start replay。** `session_start` 的 replay 分支返回已存储响应，其 disposition 仍是 `committed`，不能靠它判断首次提交。wake 只是提示：单 worker 按 `run_id` 去重；replay 造成的重复 wake 是 no-op；进程重启后不自动 wake，由 CLI 显式 resume。wake 不是执行事实，也不进恢复权威。

**负例：** 两个并发 start 同 `request_key` 只产生一个 run；第二个得到 replay/conflict，且不产生第二个 wake 或外呼。

### D.2 A4 per-effect lane

**接口。** 不扩展 `ExecutionResult`、不改 `DriverStep.kind`；新增受信 resolver：

```python
EffectLane = Literal["legacy", "v25_model", "native_tool"]

class EffectLaneResolver(Protocol):
    def resolve(self, run_id: str, step: DriverStep) -> EffectLane: ...

RuntimeWorker(..., effect_lanes: EffectLaneResolver | None = None)
```

`effect_lanes is not None` 与 `harness_opt_in=True` 互斥，构造时即拒绝。resolver 由受信 composition 按本 run 已冻结的 pin/配置构造，不读模型 `args`、浏览器字段或 gateway 回包来决定 lane。

| 组合 | `model_call` | `tool_call` |
|---|---|---|
| A1 离线 | 不注入 resolver（原 legacy） | 同左 |
| A4 smoke | `v25_model` | 拒绝 |
| A3 联验 | `v25_model` | `native_tool` |

**worker 改动。** 只在 `step = driver.step(...)` 之后、首次 `_project()` 之前插入分派，抽 `_drive_selected_effect(...)`，不改 `settlement_envelope`、不改 `harness_opt_in` 旧分支、不改 `CordisSqlDriver` 的 claim/`projection_recovery_only` 语义。`effect_lanes is None` 时原控制流字节不变。

```text
v25_model:
  1 缺 settlement_projection → stop_recovery，零 send
  2 已有提交事实的 projection → committed/replay 则 continue，零 send
  3 refused / recovery_only / 无法判明 → stop
  4 仅“明确无既有提交事实”且 owner 允许新执行 → gateway.send
  5 对原 effect_id + 原 token 再 projection
  6 committed/replay → continue；否则 stop_recovery
  7 永不 driver.settle

native_tool:
  1 禁止 V25 projection
  2 gateway.send → G10 fenced settlement
  3 仅 withheld + continue → continue；其余 stop
  4 永不 driver.settle

legacy:
  仅显式离线配置；原 settlement_envelope + driver.settle
```

**“无既有事实”的判据。** 不在 worker 里用 `None`/异常猜。A4 给 `SettlementProjectionWriter` 增加只读 `probe(run_id, effect_id) -> {"absent","committed","replay","in_doubt"}`：仅当 obligation、execution_record、settle_receipt 三者都不存在时返回 `absent`；任一存在但信息不全返回 `in_doubt`；`committed/replay` 按原身份重读。只有 `absent` 才允许 `gateway.send`；`in_doubt` 一律 `stop_recovery`，零 send。`probe` 不写库、不分配 seq。

**V25 调用归属。** `CordisSqlDriver.step` 只负责 Cordis claim；模型网络由 gateway 调受管 V25 owner（claim → boundary → IdleGuard → adapter → evidence → settle）；worker 只做 projection。`ExecutionResult` 用 `settlement="withheld"`，不提前签发 `driver_decision="continue"`；是否继续由 projection 结果决定。

**负例：** V25 已 settle、projection 返回 `refused`/缺失时，`model_send_count=1`、`driver.settle_count=0`、`legacy_settlement_envelope_count=0`、`driver_decision=stop_recovery`、下一模型请求为 0；恢复只按原身份重读 projection。

### D.3 A4 DeepSeek adapter

文件 `v29/runtime/deepseek_adapter.py`；**不 import `v24/host/deepseek.py`**（未审查其在 owner/流/预算/脱敏/事务边界上的证据）。

```python
class DeepSeekTransport(Protocol):
    def post_stream(self, *, body: bytes, deadline_monotonic: float) -> AbstractContextManager[StreamResponse]: ...

def build_request(dispatch: GatewayDispatch, *, tools_enabled: bool) -> bytes: ...
def iter_sse_data(chunks: Iterable[bytes]) -> Iterator[str]: ...
def stream_complete(transport: DeepSeekTransport, request: bytes, *, deadline_monotonic: float,
                    on_content: Callable[[int, str], None]) -> ExecutionResult: ...
```

请求固定 `model=deepseek-flash`、`stream=true`、`thinking={"type":"disabled"}`、`max_tokens=2048`、`stream_options={"include_usage":True}`；输入 ≤32 KiB；不跟随重定向；transport 绑定固定 URL 与认证能力，公开签名不接受 key/URL/header。

SSE 规则：按空行组帧、增量 UTF-8 解码；`delta.content` 每个非空值调用一次 `on_content(index, text)`；`reasoning_content` 丢弃；`tool_calls` 按 `index` 累积 `arguments`，id/name 不得漂移；`finish_reason=tool_calls` 要求至少一个完整合法调用；`stop` 要求无待完成调用；`length`/未知 finish 不算成功；`[DONE]` 必须与 finish 一致。

工具映射固定：

```text
repo_read_file          → slot:tools:repo_read_file
repo_get_code_structure → slot:tools:repo_get_code_structure
```

参数必须是完整 JSON object；拒绝重复 key、未知字段、越界路径、未知工具、重复 `call_id`、重复 slot key。上游多帧不豁免最终唯一性校验。

错误映射（`ExecutionResult`）：可证明零发送 → `known_not_sent`；401/403 → `responded_error/provider_auth_rejected`；429 → `provider_rate_limited`；其他完整 4xx → `provider_request_rejected`；5xx → `provider_server_error`；3xx → `provider_redirect_rejected`；发送后 timeout/断流/缺 `[DONE]` → `send_uncertain` + `cleanup="unknown"`；非法 tool args → `invalid_tool_arguments`；模型 ID 不符 → `provider_model_mismatch`；非法 finish/usage → `invalid_provider_response`。所有真实结果 `settlement="withheld"`，必须经 V25 evidence/settle，不得直接当 Cordis success。

**负例：** 同一响应两个不同 `call_id` 都指向 `repo_read_file` → `invalid_tool_arguments`；不得改写为另一个 slot，也不得执行其中一个后宣称通过。

### D.4 A3 真模型判定与夹具

**工具 schema。** 两个独立 function，`path` 只允许 `enum: ["Sources/Fixture.swift"]`，`additionalProperties: false`。合成 workspace 的该文件需同时具备类型、函数和注释，使两项工具结果都不可由文件名猜出。

**prompt 固定要求：** 必须实际各调用一次 `repo_read_file` 与 `repo_get_code_structure`；可同轮或分轮；获得两项结果前不提交最终答案；之后用中文写 400–600 字分析，最终答案不再调用工具。长回答只提高多 delta 概率，**不保证**；禁止本地切分补数。

**请求预算。** 每次受控联验只启动一个 run；同轮正常 2 次请求，分轮 3 次，硬上限 4 次（只能来自合法后续 `model_call` effect）；不对同一 effect 重试，不自动启动新 run；操作者显式重跑算新 run、新证据、重新计预算。

**判定。**

| 观察 | 结论 |
|---|---|
| 两项工具都调用、最终 ≥2 个不同非空 content delta、各自独立 COMMIT | 可继续按 A3 其余判据评 PASS |
| 只调用一个工具，或最终只有 1 个 delta | `not_qualified`（不是 fail） |
| 两个 delta 被合并为一次提交，或一个 delta 被本地拆成两块 | `fail` |
| Swift crash 后产生 success receipt、重连新增 start/attempt/send、投影缺失 | `fail` |
| 缺 opt-in/key 或前置未就绪 | `not_run` |

三个非 PASS 类别都不得计 PASS；`not_qualified` 不自动重跑。

**latch 与 crash。** S6 提供默认关闭的 `ChunkLatch.after_commit/before_append`：delta-1 提交、observer 证实 `global_seq`、UI 应用并保存 cursor 后断开；再释放 delta-2 的 `before_append`，等其提交后用原 session/run/generation GET 重连。latch 只改提交时机，不改 prompt/SSE/delta 边界，等待期间不持 PG 事务。N2 提供 `after_child_frame_received` 测试钩子，在真实 Swift 已收帧、未回包时终止子进程；离线模型 transport 跑 crash 负例，不重复消耗真实预算。

**负例：** 两个独立新 run 各调用一个工具，不得合并证据通过 A3。

### D.5 S1/S2 最小文本流合同

**event。** `event_kind=model_text_chunk`，payload 闭合为：

```json
{"v":1,"run_id":"UUID","effect_id":"UUID","attempt":1,"fence":1,
 "message_id":"UUID","delta_index":1,
 "payload_ref":{"sha256":"64hex","byte_length":36}}
```

`global_seq` 用事件外层字段；`message_id` 由服务端按 model effect 确定（建议直接用 `effect_id`）；`delta_index` 从 1 递增；不存正文、reasoning、绝对路径、key。

**窄入口。** 新 `v29_cordis.append_model_text(request bytea)`，请求字段：

```json
{"schema":"v29-append-model-text/v1","v":1,"run_id":"UUID","effect_id":"UUID",
 "claim":{"attempt":1,"fence":1,"owner":"g8-local-worker"},
 "message_id":"UUID","delta_index":1,
 "payload_ref":{"sha256":"64hex","byte_length":36}}
```

返回 `{v,disposition,event_id,global_seq,delta_index}`；同身份同 digest 返回 replay，异 digest 冲突，跳号拒绝，退休 producer 拒绝。SQL 内部派生 `stream_id=model:<effect_id>` 与 producer 身份，不接受调用方自报。写入顺序：事务外 R2 存 exact bytes → 短事务锁 run/producer/stream state、核对 claim/fence/未 seal、CAS delta_index、写 event+entry+ref、COMMIT。

**R1/R2。** 事件、摘要、引用、producer 水位、seal 元数据属 R1；exact UTF-8 正文属 R2。**禁止**直接用 migration 17 的裸 `run_stream_append` 承载可信模型正文，也不得把任意已有 `model_text_chunk` 事件当合法 chunk；reader 只认 S2 窄入口建立的 entry 链。ACL：stream writer 可 EXECUTE 新函数，但不能直写 events/entry/producer，也不能借旧 append 写新文本流。

**cursor。** `v29-stream-cursor/v1`：`{schema,session_id,run_id,binding_generation,after_global_seq}`，base64url(canonical JSON) 去 padding；解码严格校验 canonical bytes/字段/UUID/非负安全整数。cursor 只是位置，不是授权；每次按 principal/session/run/generation/可见水位重验。不得复用 G4 `after_event_seq`，不得用 AG-UI event id 推进。

**terminal seal。** S5 默认在新 migration 建 `AFTER UPDATE OF status ON v29_cordis.runs`（仅四个 terminal 状态、仅首次转换）触发器，内部与 append 共用 run 锁序：关闭新正文 admission → 写唯一 marker → 冻结高水位 → 与 terminal 同事务提交。落地前必须静态枚举所有 terminal 写入路径，并证明 status 更新后同事务没有合法 chunk 写入；若 G2 guard/role audit 拒绝新增 trigger，改用 `advance_v3`（调 `advance` 后同事务 seal）+ 显式 cancel wrapper，**不得**回退为无 seal。`blocked_unknown` 不 seal；marker 后新 chunk 不新增 entry、不推进 producer。

**migration 与 profile。** 18 已被 `0018_cordis_harness_attempts` 占用，**不是空闲号**。G8-S 首版已登记 29（model-text）与 30（terminal seal），G10 native 已登记 31；当前 catalog max=31、probe=32。G8-S 剩余新 step 从 32 起由 migration 单写人登记并同步 probe（W1 已裁决 wake 占 32、final-only 占 33）。profile：

```text
g8s-next        = g5h ∪ {29,30}（含 22 的 run_stream_ensure）
g8-local-agent  = g8s-next ∪ {31}（+ G10 native step）
```

两者均已存在：`G8S_NEXT_REQUIRED_VERSIONS`、`G8_LOCAL_AGENT_REQUIRED_VERSIONS` 与 `python -m v29.migrations accept --profile g8s-next/g8-local-agent` 均可用；A3 的真实联验绑定 `g8-local-agent`。

### D.6 B3-M：A4 live 的硬前置

**已确认缺口。** [`v29_owner_execute`](../../v29/exec/native/src/lib.rs) 只支持 `process_invocation` 或 deterministic fixture；`NativeOwnerSession` 不暴露 `record_outcome`；`PermitSqlAdapter.record_outcome` 可用但会绕过 native permit custody/IdleGuard/clock；`process_executor` 拒绝 provider env，子进程拿不到 key。因此现有 V25 **没有**"父进程持 key、boundary/IdleGuard 后做模型 HTTP、再写 evidence/settle"的模式。

**结论。** A4 live 与 A3 真实联验依赖新增 **B3-M（Model Action Profile，V29 pre-G7 B3 的窄扩展，不是 v25 M1 的 B3 里程碑）**：在既有 native owner custody 内增加受信、同步、父进程内 Python model callback，默认关闭；不是第二 owner，不新增 schema。Oracle 估算 3–5 工程日、800–1500 行（待 native 接口核对）。

**最小接口（拟）。**

```c
typedef int32_t (*model_action_v1)(void *ctx, const uint8_t *request, size_t request_len,
                                   uint64_t remaining_ms, uint8_t *response,
                                   size_t response_cap, size_t *response_len);
```

```python
NativeOwnerSession.execute_model(*, adapter: ModelActionCallback) -> OwnerExecutionReceipt
```

责任：claim/boundary/revalidate/IdleGuard/clock/permit/outcome 校验/evidence/settle 仍由 native owner；HTTP/SSE/sink 由 Python callback；callback 异常/超时/畸形/不确定 → `send_uncertain`，不能证明零发送不得 `known_not_sent`；evidence/settle 无法确认 → unresolved/recovery，不重发。

**禁止。** (b) 子进程 FD/keychain 传 key（仍使 child 接触 key）；(c) Cordis-only 模型 HTTP（违反共同合同 §1/§2）；直接 `PermitSqlAdapter.record_outcome` 绕过 custody；把 fake 计入 A3 PASS。

**Gate 与状态。** B3-M 是 A4 live 的硬前置，B5 验证 outcome/settle/projection 闭环；未获批或未通过前：

| 项 | 状态 |
|---|---|
| A4 离线协议/stub | 可继续，独立结算 |
| A4 live smoke | `not_run: model_action_profile_unavailable` |
| A3 离线夹具 | 可继续，不计真实资格 |
| A3 真实联验 | `not_run: model_action_profile_unavailable` |

**实施切片（B3-M，批准后）。**

| 切片 | 内容 | 退出 |
|---|---|---|
| B3-M-1 | Rust FFI `v29_owner_execute_model_v1` + `NativeOwnerSession.execute_model`；默认关闭，不改现有 `v29_owner_execute` | ABI/静态测试；旧入口字节不变；未启用时零行为变化 |
| B3-M-2 | Python adapter bridge：ctx 绑定、canonical request/response、`remaining_ms`、异常映射 | 无 key/畸形响应/超时各一负例；可证明零发送时 `known_not_sent` |
| B3-M-3 | owner 流程：claim→boundary→IdleGuard/clock→callback→outcome 校验→evidence/record_outcome→settle | 成功/失败/不确定各一；无二次结算；callback 异常不伪成功 |
| B3-M-4 | B5 闭环：projection、unknown/debt、同身份重读、崩溃窗口 | A4 live smoke 可用；A3 real 解锁 |

**批准状态：** 用户于 2026-12-31 批准新增 B3-M；仍需实现并经 B5 验收。未通过前 A4 live/A3 real 保持 `not_run`，不得用 (b)/(c) 替代，也不降低共同合同。

### D.7 仍未冻结

| 项 | 状态 | 处理 |
|---|---|---|
| CopilotKit 版本与 bridge DTO | 未 pin | A2 开工前必须固定版本并复验只读 connect/replay；失败记 `not_run`，不得用“重开 run”替代 |
| S1/S2 与 native 的 migration 号 | 待登记（18 已占用） | 由 migration 单写人按当前 registry 分配；本附录不预占 |
| terminal seal 的 trigger vs wrapper | 默认 trigger，待 guard 核验 | 见 D.5；guard 拒绝则 `advance_v3` + cancel wrapper，不得省略 |
| B3-M | 2026-12-31 已批准；待实现/验收 | 未通过则 A4 live/A3 real 保持 `not_run`；见 D.6 |
