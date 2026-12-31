# V29 G8-A / A3 独立只读复核记录（2026-12-31）

**复核者：** 独立 reviewer subagent（只读；未修改文件、未 commit、未运行真实 provider）。
**基线：** `f73faab2` + 工作树未提交候选。**复核时结论：** `red`（证据质量问题，不是产品运行时失败）。
**处置后：** 见文末“处置”；全部 blocker/major 已修或披露，剩余项为 `not_run`/residual，未计 PASS。

## 1. 复核者提出的 blocker

| ID | 发现 | 证据 |
|---|---|---|
| B1 | A3 joint judgement 的 `no_resend`/`no_driver_settle` 用 `NativeGatewayStats.resends`/`driver_settles`，两者全仓无自增点，恒真、不可失败。 | `v29/runtime/native_tool_gateway.py:181-182` 仅在 summary 读出；`g8_joint_fixture.py:1777-1778` 当判据；真实 `world.driver.settle_calls` 未进日志。 |
| B2 | A3 日志没有实际出站请求计数/请求摘要；`HttpDeepSeekTransport` 无 `post_stream_calls`/`requests`，`request_digests=[null,null]`。 | `g8_deepseek_live.py:848`、fixture `:1232-1239`；无法独立证明“实际出站次数/重连零新增外呼”。 |
| B3 | 台账自相矛盾：§3b 称 A3 PASS，§4/§5 仍写“未跑/不成立”。 | `docs/reviews/v29-g8-delivery-ledger-2026-12-31.md` 旧版 §4/§5。 |
| B4 | A3 入口退出码不绑定 `judgement`：`not_qualified`/`fail` 仍可能 exit 0（browser spec 只 push not_qualified）。 | `g8_deepseek_live.py:920-924`；`joint.spec.ts:470-500`。 |

## 2. major / minor

- **M1** 浏览器证据未落盘：`joint.spec.ts` 读 `G8A_JOINT_EVIDENCE`，父进程从未设置。
- **M2** 控制 socket 缺省开启：无 `--joint-control` 时自建临时 socket，违反“显式 opt-in、缺省关闭”。
- **M3** `v29_owner_execute` 源字节重构（抽出 `owner_execute_flow`），未在台账披露；ABI/wire/G3 gate 未由复核者复跑。
- **M4** `probe` 的 `absent` 只查 obligation，未查 execution_record/settle_receipt，与 §D.2“三者都不存在”及其 docstring 不符。
- **M5** 缺“缓存一个有效 Swift 响应 → 撤销后放行 → 无新成功/重复 receipt”负例。
- **M6** `response.model` 无观测值；A4 smoke 的 `provider_model` 是常量，不是解析值。
- **M7** 4 次模型请求硬上限未实现。
- **M8** 未记录受控父进程/浏览器 spec 的 argv。
- minor：台账“456 个不同 delta”不准确（payload digest 有重复）；`AGENTS.md` 第 6 项仍写“入口待实现”；`_accept_g8s_next_registry` docstring 写 probe 30；`JointControlSocket` 无 dispose hook 仍 ok；台账 §5 漏 N3。

## 3. 复核者已核对 PASS 的项

- 冻结 step 7/14/17/18/22/23/25/26/27/28 全部与 `f73faab2` hash 一致；`v29/contracts/envelope.py`、`tests/test_seam.py` 未改；step 29/30/31 additive，depends_on 与 pin 一致，probe 32。
- 无第二 schema/scheduler/server/owner/receipt；native settle 复用 `v29_cordis.advance`，permit 单事务写入并清零。
- A3 日志数值一致：`transport=HttpDeepSeekTransport`、`dry_run=false`、`judgement=pass`、`terminal_success`、`steps=4`、`entries=456`、delta 连续、marker 477、model 2 / receipts 2 / projections `[replay,replay]`、`control.start_calls=0`。
- native 两 slot 各一次、2 effect bindings、digest 相等、2 spawn/send/settle、children reaped、releases confirmed 2。
- 模型合同：官方 endpoint、`deepseek-flash`、`thinking disabled`、max_tokens 2048、无隐式重试；key 只在父进程；日志无 Authorization/Bearer/key/正文/reasoning；BFF/Swift 子进程 env scrub。
- `test_*.py` 不联网；真实调用仅 `g8_deepseek_live --real-provider-live`；`not_run`/residual 未被计 PASS。
- 复核者实跑的离线 gate（exit 0）：`test_contracts` 400、`test_sql_canonical` 98、`test_g8_effect_lanes` 55、`test_stream_cursor` 382、`test_g8_read_http` 300。

## 4. 处置（2026-12-31，lead）

| ID | 处置 | 证据 |
|---|---|---|
| B1 | `no_resend` 改用 `transport.post_stream_calls <= model_effects` 与 `native_sends <= tool_effects`；`no_driver_settle` 改用真实 `world.driver.settle_calls==0`；judgement checks 记录 `provider_sends/model_effects/native_sends/tool_effects`。 | r3：`provider_sends=2, model_effects=2, native_sends=2, tool_effects=2`，`no_resend/no_driver_settle=true` |
| B2 | 新增 `v29/runtime/g8_joint_ui.CountingTransport`：发送前计数、request body sha256、`max_requests=4`、预算拒绝；父进程包裹真实 transport。 | r3：`post_stream_calls=2`、两个 request digest、`refusals=[]` |
| B3 | 台账 §3b/§4/§5 统一为“已跑 PASS”，证据改为 r3。 | 台账 §3b/§5 |
| B4 | `judgement.status` 映射 exit：`pass→0`、`not_qualified→3`、`fail→1`。 | `g8_deepseek_live._live_joint` |
| M1 | 父进程设 `G8A_JOINT_EVIDENCE`，读取并写入 summary。 | r3 `ui_evidence`：6/6 cases |
| M2 | 真实 `--joint` 必须显式 `--joint-control`，否则 `not_run: joint_control_required`/exit 3；dry-run 保留临时 socket（测试路径）。 | 实跑：`not_run: joint_control_required`，exit 3 |
| M3 | 台账披露：内部重构，ABI/wire/调用顺序/入口未变；`test_g3_native_owner` 45 绿；不声明源字节逐字相同。 | 台账 §3c；`test_g3_native_owner` exit 0 |
| M4 | `probe` docstring 明确：obligation 是 schema 中唯一 effect↔execution 持久链接；无 obligation + 非 terminal 才 `absent`；孤儿记录不归因。行为未改。 | `settlement_projection.py` |
| M5 | `test_native_service_live.py` 新增 `cached_response_after_revoke`：hook 在 child frame 收到后暂停 → revoke → 释放 → settle 拒绝、无 success receipt、无二次结算。 | N3 gate 118 cases 绿 |
| M6 | adapter 在首帧校验后记录 `last_provider_model`；CountingTransport 暴露观测值。 | r3 `provider_model=deepseek-flash` |
| M7 | `CountingTransport(max_requests=4)` 在发送前拒绝；r3 2 次、`refusals=[]`。 | 单元验证 5 次拒绝 |
| M8 | summary 记录父进程 `argv` 与 `spec_argv`。 | r3 `argv`/`spec_argv` |
| minor | 台账改为“483 entries / 284 unique payload digest”；probe docstring 修正；`AGENTS.md` 第 6 项属用户文档候选，未改（在台账 §4 记录）。 | 台账 §3b/§4/§5 |

## 5. 处置后的 A3 真实证据

`prompt-exports/g8-joint-live-2026-12-31-r3.log`（0600，gitignored），sha256 `5bf51863704c09acffe9f4d11bc0254e5748730f4968d7d6cfe9e637eabc6285`：

```
exit=0  transport=HttpDeepSeekTransport  spec_exit=0  dry_run=false
post_stream_calls=2  provider_model=deepseek-flash  request_digests=[88d59c15…, 01e2795d…]
run_status=terminal_success  steps=4  judgement.status=pass
stream.entries=483  terminal_global_seq=504
model: effects=2 receipts=2 projections=[replay,replay] boundary/idle=2/2
native: begin=2 ready=2 spawn=2 send=2 settle_committed=2 resends=0 driver_settles=0
control: start_calls=0 snapshot_calls=2 wakes=[]
ui_evidence: v29-g8-a3-joint-ui/v1 6/6 pass
```

## 6. 仍未跑 / residual（不计 PASS）

- `v29_exec` owner 请求控制字符准入（`canonical_text_v2` 长转义 vs Rust 短转义）——既有 V25 输入域问题；A3 不依赖。
- B3-M model-aware recovery promotion（op31→settle 崩溃窗口保持 `RECEIPTED/in_doubt`，不重发/不伪成功）。
- S6 `sink_degraded_final_only_replacement`（`final_only_marker_absent`）。
- 签名/notarisation/不可变 staging、sandbox/cross-UID、runtime network deny、preemptive deadline——G10 N2 声明范围外。
- G8-F、G10 正式 Gate、G9、生产启用。
- `AGENTS.md` 第 6 项“入口待实现”文案未更新（用户文档候选）。
