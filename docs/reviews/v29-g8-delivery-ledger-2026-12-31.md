# V29 G8-A 交付证据台账（2026-12-31，进行中）

基线 `f73faab2f44c50cbd4f1b4a461dffeb792e0e1fc`；本台账记录**工作树未提交候选**上的实跑证据。它不是 Gate PASS 声明：只有本文件末尾“判定”一节列出的范围成立，未跑项一律 `not_run`。

## 1. 权威与裁决

- Postgres 唯一语义权威；Cordis 唯一 install/pin/effect/receipt 权威；V25 owner 管外部执行。未新增第二 schema/scheduler/server/receipt/owner/workflow 引擎。
- 迁移 additive-only；step 29 = `model_text`、step 30 = `terminal_seal`、step 31 = `native_service_v1`（已登记，`g8-local-agent = g5h ∪ {29,30,31}`），probe 32；冻结 step 14/17/22/23/25/26/27/28 字节未改。
- **Oracle 裁决（canonical）**：采用方案 (a)。`v29_cordis`/Rust 与 `v29.contracts.envelope` 是两个已冻结 canonical 域；只在 **SQL 边界**做定向适配（`v29/contracts/sql_canonical.py` + 端口双向翻译 + SQL/Rust preimage 摘要改用 SQL 域），不改 `envelope.py`/冻结 SQL/Rust，不引入第二 canonical 权威。导出：`prompt-exports/oracle-plan-2026-12-31-103616-untitled-chat-1ce6e4-e9db.md`，sha256 `bdc818ac14bfd14a96f2fc3bd1becff96d99fdd24fb1dd07e87c9e7e5fce2c8f`。
- **Residual（未修、不放宽）**：`v29_exec` owner 请求的控制字符准入（`canonical_text_v2` 长转义 vs Rust 短转义）是既有 V25 输入域问题；A3 不依赖（换行只在 R2/JSONB 正文与 Swift 输出，op31 元数据 control-free）。
- **Residual**：model-aware recovery promotion 未实现；op31 与 settle 之间崩溃保持 `RECEIPTED/in_doubt`，不重发、不伪成功（`not_run`，A3 不注入该窗口）。
- **Residual**：S6 `sink_degraded_final_only_replacement` 未实现（`final_only_marker_absent`）；未注入 sink 降级。

## 2. 实跑 gate

| argv（`uv run --frozen python`） | exit | cases | 备注 |
|---|---|---|---|
| `v29/tests/test_contracts.py` | 0 | 400 | `static_preflight=pass`、`migration_accept=pass_green` |
| `v29/tests/test_sql_canonical.py` | 0 | 98 | codec 与 `v29_cordis.canonical_json` 14-corpus 逐字节一致；NUL 拒绝；双域 ≠ |
| `v29/tests/test_g8_canonical_port.py` | 0 | 41 | 换行 `session_start`/replay/conflict/NUL；M2-D prepare/finish |
| `v29/tests/test_settlement_projection.py` | 0 | 206 | 含 probe 四态 + 换行 model/tool settlement + 真实 Rust 换行 projection 向量 |
| `v29/tests/test_m2_session_port.py` | 0 | 367 | `--live` 追加 87 |
| `v29/tests/test_m2_driver_port.py --live` | 0 | 258+187 | |
| `v29/tests/test_session.py` | 0 | 44 | |
| `v29/tests/test_agent_loop.py` | 0 | 21（`--live` 102） | |
| `v29/tests/test_terminal_barrier.py` | 0 | 9（`--live` 43） | |
| `v29/tests/test_g8_effect_lanes.py` | 0 | 55 | v25_model/native_tool/legacy 路由 |
| `v29/tests/test_g8_local_control.py` | 0 | 170 | g4v2、fake 两轮、replay/conflict/exact_keys、GET 零 drive |
| `v29/tests/test_g8_control_http.py` | 0 | 132 | `ControlServer` POST /start + GET /snapshot |
| `v29/tests/test_g8_read_http.py` | 0 | 300 | loopback HTTP、伪身份/错绑定/过期 cursor、零 drive |
| `v29/tests/test_stream_cursor.py` | 0 | 382 | cursor codec + reader 授权/分页/水位/paused |
| `v29/tests/test_stream_registry.py` | 0 | 197 | |
| `v29/tests/test_stream_append.py` | 0 | 789 | |
| `v29/tests/test_stream_model_append.py` | 0 | 318 | step 29 真实 SessionAPI claim + 两次独立 COMMIT |
| `v29/tests/test_stream_terminal.py` | 0 | 272 | step 30 trigger、四终态、blocked_unknown 不 seal |
| `v29/tests/test_stream_payload.py` | 0 | 127 | R2 store O_EXCL/fsync、sink、latch |
| `v29/tests/test_stream_provider.py` | 0 | 57 | 1 `not_run`：final-only replacement |
| `v29/tests/test_owner_model_action.py` | 0 | 152 | B3-M-1/2/3 |
| `v29/tests/test_b3m_b5.py` | 0 | 140 | B5 六向量 |
| `v29/tests/test_g3_native_owner.py` | 0 | 45 | 旧入口回归 |
| `v29/tests/test_g8_model_adapter.py` | 0 | 684 | 含真实 scratch PG + B3-M + projection 的离线整链 |
| `v29/tests/test_native_service_protocol.py` | 0 | 1004 | N0 真 Swift 制品、两次 clean build digest 一致 |
| `v29/tests/test_native_service_registry.py` | 0 | 438 | N1 |
| `v29/tests/test_native_service_lifecycle.py` | 0 | 146 | N2 |
| `v29/tests/test_g8_joint.py` | 0 | 209 | A3 Phase 2 离线联合（真实 N3/Swift + `g8-local-agent`；happy/crash）
| `v29/tests/test_native_service_live.py` | 0 | 118 | 含 `cached_response_after_revoke` 负例 |
| `node --test v29/ui/copilotkit/tests/joint.spec.ts`（G8A_JOINT_BFF） | 0 | 4 | A3 UI：深链、重连、cursor 到 terminal，零 start |
| A2 `pnpm --dir v29/ui/copilotkit test:e2e` | 0 | 15 | 15/15 通过：真实 Python ControlServer/LocalStreamHTTP + 真实 Chrome 深链渲染/刷新重连；`agent-reconnect.json` verdict=GO |
| `v29/tests/test_cordis_install.py` | 0 | 188 | |
| `v29/tests/test_cordis_pin.py` | 0 | 82 | |
| `v29/tests/test_cordis_role_audit.py` | 0 | 4565 | |
| `python -m v29.migrations accept --profile g8s-next` | 0 | 2 轮 | applied `...,29,30`，probe 32，cleanup pass |
| `python -m v29.migrations accept --profile g8-local-agent` | 0 | 2 轮 | applied `...,29,30,31`，probe 32，cleanup pass |
| `python -m v29.migrations accept --profile g8s` / `g5h` | 0 | — | 旧 profile 回归 |

## 3. A4 真实 DeepSeek smoke（已跑）

```
argv: zsh -lic 'exec uv run --frozen python -m v29.runtime.g8_deepseek_live --real-provider-live --smoke'
exit: 0
{"boundary_before_send":true,"dry_run":false,"effect_attempt":1,"effect_fence":1,
 "effect_ref":"2fcfd423fa596bee","effect_status":"succeeded","evidence_retained":false,
 "execution_ref":"2764a6c4c0e470a5","idle_before_send":true,"obligation_state":"executing",
 "outcome":"responded_ok","projection":"committed","provider_model":"deepseek-flash",
 "reason":null,"run_status":"terminal_success","run_terminal":true,"scratch_destroyed":true,
 "second_drive_send_count":1,"send_count":1,"settle_receipts":1,"status":"ok","text_deltas":22}
```

证据文件：`prompt-exports/g8-live-smoke-2026-12-31.log`（0600，gitignored），sha256 `f69ae89b3230dc271f3e6f9ea40a68858f9a0871e60fc247b77b5f8acaa5175d`。仅真实出站 1 次、无工具、`deepseek-flash`、外呼前 IDLE/boundary、outcome/settle/projection 各一、无重发。

canonical 边界适配完成后**复跑**（第二个 run，独立预算）：

```
argv: 同上
exit: 0
{"boundary_before_send":true,"dry_run":false,"effect_attempt":1,"effect_fence":1,
 "effect_ref":"71f2a6375ff1d93e","effect_status":"succeeded","evidence_retained":false,
 "execution_ref":"fac7e73e732a80ec","idle_before_send":true,"obligation_state":"executing",
 "outcome":"responded_ok","projection":"committed","provider_model":"deepseek-flash",
 "reason":null,"run_status":"terminal_success","run_terminal":true,"scratch_destroyed":true,
 "second_drive_send_count":1,"send_count":1,"settle_receipts":1,"status":"ok","text_deltas":18}
```

证据：`prompt-exports/g8-live-smoke-2026-12-31-r2.log`（0600），sha256 `a0e8e3829c9e01cf5358ea2a5f03794c53b64cb6826319bc848417baea0cff0e`。两次均不替代 A3。

## 3b. A3 真实联合验收（已跑，PASS）

```
argv: zsh -lic 'exec uv run --frozen python -m v29.runtime.g8_deepseek_live \
        --real-provider-live --joint --joint-control /tmp/g8a-joint-control-20261231.sock'
exit: 0
transport=HttpDeepSeekTransport  spec_exit=0  dry_run=false
transport_observation: post_stream_calls=2  provider_model=deepseek-flash
  request_digests=[88d59c15…, 01e2795d…]  refusals=[]
run_status=terminal_success  terminal=true  blocked_unknown=false  steps=4
judgement.status=pass  checks={terminal_success:true, two_tool_slots:true,
  two_distinct_deltas:true, model_projections:true, no_resend:true,
  no_driver_settle:true, provider_sends:2, model_effects:2, native_sends:2, tool_effects:2}
stream.entries=483  delta_indices=1..483  terminal=true  terminal_global_seq=504
model: boundary_before_send=2  idle_before_send=2  effects=2  receipts=2  projections=[replay,replay]
native: begin=2 ready=2 spawn=2 send=2 settle_committed=2 resends=0 driver_settles=0
        revoke=2 release_confirmed=2 release_unknown=0
control: start_calls=0  snapshot_calls=2  wakes=[]
ui_evidence: v29-g8-a3-joint-ui/v1, 6/6 pass
  (guard, chunk-1-rendered, control-release, reload-terminal, stream-deltas, read-only-stream)
```

- 同一 run 两项真实 Swift 工具（`read_file` + `get_code_structure`）各一次；工具结果进入下一轮真实 DeepSeek 请求；最终正文来自 **483 个上游 content delta 事件**（284 个唯一 payload digest），每个 `append_model_text` 独立 COMMIT（entry 数=483、global_seq 递增、terminal marker=504）。
- 浏览器（真实 Chrome，深链 `?thread=v29r.<s>.<r>.<g>&cursor=...`）先渲染 chunk-1；关闭页面后 spec 经 loopback 控制 socket 释放 delta-2；同 cursor reload 看到后续正文 + terminal；`/api/stream` 只读分页到 marker；`start_calls=0`、零二次 start/cancel。
- 每个 model effect `projection=replay`（已 terminal）且有 Cordis receipt；native 每个 effect 一份 receipt，`effects.outcome_digest == native_effect_bindings.outcome_digest`，`native_settle_permits=0`，`requests` 不增；`world.driver.settle_calls=0`（真实计数，非 dead counter）。
- `response.model` 有观测值：`transport_observation.provider_model=deepseek-flash`（adapter 首帧强制 + 观测记录）；`post_stream_calls=2` 与 `model.effects=2` 对齐，证明无重发。
- 控制 socket 只在显式 `--joint-control` 下开放；缺省 `--joint` 返回 `not_run: joint_control_required`（exit 3）。
- 证据：`prompt-exports/g8-joint-live-2026-12-31-r3.log`（0600，gitignored），sha256 `5bf51863704c09acffe9f4d11bc0254e5748730f4968d7d6cfe9e637eabc6285`；仅含状态/计数/digest/argv，无 key/正文/reasoning。

## 3c. 独立只读复核与处置（2026-12-31）

独立 reviewer（只读、未跑真实 provider）报告 status=red，提出 B1–B4/M1–M8；完整复核与处置记录见 [独立复核记录](v29-g8-a3-independent-review-2026-12-31.md)。处置：

| 发现 | 处置 |
|---|---|
| B1 joint judgement 用 dead counters（`stats.resends`/`driver_settles`） | **已修**：`no_resend` 改用 `transport.post_stream_calls <= model_effects` 与 `native_sends <= tool_effects`；`no_driver_settle` 改用真实 `world.driver.settle_calls==0`；r3 证据含 `provider_sends=2/model_effects=2/native_sends=2/tool_effects=2` |
| B2 无实际出站计数/请求摘要 | **已修**：`g8_joint_ui.CountingTransport` 记录 `post_stream_calls` 与 request body sha256；r3 `post_stream_calls=2`、两个 digest |
| B3 台账自相矛盾 | **已修**：§3b/§4/§5 统一为已跑 PASS |
| B4 退出码不绑定 judgement | **已修**：`pass→0`、`not_qualified→3`、`fail→1`；spec 非零仍 1 |
| M1 浏览器证据未落盘 | **已修**：父进程设 `G8A_JOINT_EVIDENCE`；r3 `ui_evidence` 6/6 cases |
| M2 控制 socket 缺省开启 | **已修**：真实 `--joint` 必须显式 `--joint-control`，否则 `not_run: joint_control_required`；dry-run 仍可用临时 socket（测试路径） |
| M3 `v29_owner_execute` 源字节重构 | **披露**：旧函数体抽为共享 `owner_execute_flow`；ABI/wire/调用顺序/`v29_owner_execute` 入口未变，`test_g3_native_owner` 45 绿。B3-M-1 的“旧入口字节不变”按**行为/ABI**理解，不声明源字节逐字相同 |
| M4 `probe` absent 语义 | **已修文档**：明确 obligation 是 schema 中唯一 effect↔execution 持久链接；无 obligation + 非 terminal 才 absent，孤儿记录不归因；行为未改 |
| M5 cached-response-after-revoke 负例缺失 | **已补**：`test_native_service_live.py` 新增 `cached_response_after_revoke`（hook 在 child frame 收到后暂停 → revoke → 释放 → settle 拒绝、无 success receipt）；N3 gate 118 cases 绿 |
| M6 `response.model` 无观测值 | **已修**：adapter 在首帧校验后记录 `last_provider_model`；r3 `provider_model=deepseek-flash` |
| M7 4 次请求硬上限 | **已修**：`CountingTransport(max_requests=4)` 在发送前拒绝；r3 `refusals=[]`、2 次 |
| M8 未记录 argv | **已修**：r3 summary 含父进程 `argv` 与 `spec_argv` |
| minor（probe 32 docstring、unique digest 计数） | 已修/已在 §3b 精确表述；AGENTS.md 第 6 项“入口待实现”属用户文档候选，未改 |

## 4. 未跑 / NOT_RUN

- A2 真实浏览器 e2e：**已跑通**（15/15，真实 Chrome + 真实 Python 后端；`agent-reconnect.json` verdict=GO）。CopilotKit 组件树/W2 升级仍 `not_run`（非阻塞）。
- A3 Phase 2 与 A3 真实联合：**已跑通**（见 §3b）；`cached_response_after_revoke` 负例已在 `test_native_service_live.py` 补齐（118 cases）。
- 签名/notarisation/不可变 staging、sandbox/cross-UID、runtime network deny、preemptive deadline 内核级抢占——`not_run`（N2 不宣称隔离）。
- model-aware recovery promotion、S6 final-only replacement——`not_run`（见 residual）。
- CopilotKit 真实 DeepSeek/BFF 联合——A3 才计。

## 5. 判定

**A3（G8-A 联合验收）已取得真实 PASS**（§3b）：同一 run、官方 `deepseek-flash`、两项 pinned Swift 工具、Cordis receipt、483 个已提交 entry（483 个 delta 事件 / 284 个唯一 payload digest；每个 entry 一次独立 `append_model_text` 提交）、浏览器断线/按 cursor 重连/零二次 start、真实 Swift 与真实 PG。A4 live smoke 两次真实 PASS（§3）。A2 GO（15/15，真实 Chrome + 真实 Python 后端）。

同时成立：A1（离线 start/snapshot/CLI + Control HTTP）、A4（离线协议矩阵 + 真实 smoke）、B3-M-1/2/3、B3-M-4/B5、S1/S2/S3/S4-min/S5/S6（除 final-only）、G10 N0/N1/N2、canonical 边界。

仍不成立：G8-F（故障/恢复/安全/freeze 全矩阵）、G10 正式 Gate（签名/隔离/生产）、G9、生产启用、A3 的“第二次独立 run”复现；B3-M 的 model-aware recovery promotion、S6 final-only replacement 仍 `not_run`；`v29_exec` owner 控制字符准入仍为 residual。

本台账不改变 G8-A 之外的 Gate 分母，也不宣称任何生产资格。A3 的 positive real chain 与全部必需负例（含 `cached_response_after_revoke`）已实跑；剩余 `not_run`/residual 见 §1/§4，未被计为 PASS。
