# v24 会话控制五项决策记录（2026-11-05）

> 本记录是 S0-M1 的开工依据。它把 2026-11-05 评审 §5 的五项决策、两条 Oracle lane 的
> 裁决与协调者的合并结论固定为规范性文本。设计、API、计划中与本记录冲突的段落以本记录为准。

| 项 | 值 |
|---|---|
| 日期 | 2026-11-05 |
| 状态 | **已采纳（Adopted）**；S0 按本记录实施 |
| 输入 | `docs/reviews/v24-session-control-design-review-2026-11-05.md` §5/§8；`docs/analysis/v24-session-control-oracle-brief-2026-11-05.md`；两条 Oracle lane（claude-opus-5-5、gpt-6.1-sol-xhigh）的独立裁决 |
| 输出 | 五项裁决 + 未决项默认值 + 可实施边界 |
| 采纳方式 | 用户于 2026-11-05 明确指示「按照决策继续推进」；本记录据此视为产品/API/数据/runtime 四类 owner 的统一实施授权。实施中若发现边界冲突，修订本记录，不得回到评审前的二选一 |
| 相关文件 | 设计：`v24-session-control-design-verified-2026-11-05.md`；API：`v24-session-control-api-2026-11-05.md`；计划：`docs/plans/v24-session-control-plan-2026-11-05.md` |

## 0. 总裁决

**S0-M1 现在可以开工**，不需要等待 S1、MCP 或 HTTP 设计批准；但必须遵守以下三条不可协商的边界：

1. **S0 不改冻结内核**：`v24/sql/**`、`v24/load.py`、`v24/host/deepseek.py` 在 S0 收口时 diff 必须为空。S1 的 `runs.session_id` 与部分唯一索引另走 frozen-baseline bump。
2. **S0 的交付面是 Python 进程内 API + Chainlit UI**；MCP/HTTP 标为 reserved，现有 `v24.ui.real` CLI smoke 保持可运行，但不构成通用 CLI 合同。
3. **执行串行、控制不阻塞**：单 owner 线程持有 store/runtime/roster/waiter；单执行线程按并发 1 跑 adapter/tool；任何锁都不得包住 provider 调用。会话“独立”指控制入口互不阻塞与 roster 有界公平推进，不是 provider 并发。

## 1. 决策 1：服务与驱动

**裁决：修改后批准方案 A（transport-neutral `v24/session/`）。**

- 新增 `v24/session/{service,store,driver,wire,types}.py`。`SessionService` 只依赖 runtime protocol，不 import Chainlit，不 import `v24.ui`。
- S0 交付范围：Python 进程内 API + Chainlit UI。MCP/HTTP 为 reserved；不实现 MCP server，不做通用 CLI 合同。
- M1 不强制整体搬迁 `AgentRuntime`；由组合根注入现有 runtime，headless gate 注入 fake runtime。
- 线程模型（修正两条 Oracle lane 的“多 driver/并发 4”）：
  - `session-owner`：拥有 `SessionStore`、runtime、roster、waiter；执行所有控制与 finish/settle。
  - `session-exec`：只做 adapter/tool IO，并发 1；不碰 store/DB/journal。
  - 调用方 `wait` 线程：短读 + 退避/条件变量，不占 owner。
- `app.tick` 退出“唯一驱动者”地位；UI 只作为 adapter 调用 service。M1 可以先保留 UI 旧路径，但新 gate 必须能在不启动 Chainlit 的情况下跑完整生命周期。
- Gate 必须包含静态 import 检查（`v24/session` 不 import `chainlit`/`v24.ui`）与 headless 全生命周期。

**为什么拒绝多 driver / 并发 4**：`v24/host/worker.py:3` 明确“One process, at most one in-flight effect”，`run_once()` 每轮只 claim 一个 effect；`v24/ui/control.py:39` 的 `AgentRuntime` 是单写者。多开 worker 或并发 provider 会破坏 journal 单写者与单 in-flight 不变量。

**残余风险**：runtime 生命周期从 UI 转到 service，异常关闭/重建要覆盖。M1 用注入 + headless gate 锁住；UI 全量切换在 M4。

## 2. 决策 2：宿主命令账本

**裁决：修改后批准方案 A。持久 start 索引 + per-command receipt；两相位 `intent/completed` + `owner_epoch` 围栏；deferred 冻结首次响应；每 session 保留 256 条 completed receipt。**

- `v24.requests` 是 run 级 RPC 账本（`v24/sql/49_host_reads.sql:550-579`），不能与含 `session_id/cursor/snapshot` 的 session envelope 比较字节，必须另建宿主账本。
- receipt 至少包含：
  `command_id`、`principal_id`、`session_id`、`op`、完整 client key 哈希、RFC 8785 canonical digest、normalized request、`resolved_variant`/`target_run_id`、`run_request_key`/digest、`phase`、`outcome`、`original_envelope`、`owner_epoch`。
- 幂等作用域：`(principal, session, public_op, key_hash)`。`start` 另用 `start_index` 按 `(principal, key_hash)` 定位已完成命令。
- `steer_active` / `steer_new_run` 首次分派后固定；重试不得按当前状态改派，否则同 key 会随状态漂移。
- 写顺序：
  1. 查 receipt；
  2. 预检（授权、状态、CAS、预算）；
  3. 写 `intent`（`start` 同时 mint session + `start_index`）；
  4. 调内核 RPC；
  5. 追加 typed turn；
  6. 一次原子 replace 写 bind/counter/receipt `completed`。
- 拒绝结果也写 receipt；“零写”只指 run/effect/request 不变。
- deferred 是冻结的首次响应：同 key 重放返回同一 deferred，不得第二次变成 committed。暂时错误保持 `intent`；永久错误（`invalid_args`/`budget_exceeded`/`unauthorized`/`scope_closed`）记 `rejected`。
- 恢复：`intent` 存在时按 `run_request_key` 查 `host_request`；命中则补完本地提交，未命中才允许同 key 重试。`owner_epoch` 递增围栏，S0 不用时间 lease（单进程，崩溃后没有旧线程可写回）。
- receipt 保留 256 条 completed；超过后同 key 视为新命令。`start_index` 不随 receipt 淘汰。API 必须写明这个 replay 窗口。
- `turns.jsonl` 带 `command_id` / `session_revision`，读取按 `command_id` 去重；`respond` 不加 `user_turn_no`。

**残余风险**：256 条窗口是 API 参数；账本含用户请求和历史响应，必须 0600 且禁止提交。

## 3. 决策 3：交互安全

**裁决：修改后批准方案 A，但把“共享串行域”落在 owner 线程，而不是一把全局锁。**

- 单 owner 线程串行执行所有控制与 settle/finish；单执行线程（并发 1）只跑 provider/tool；任何锁都不得包住 provider 调用。
- `HostWorker.run_once` 拆成：
  - `prepare`（owner）：claim effect、写 journal；
  - `execute`（exec）：只调用 adapter/tool，不碰 DB/journal；
  - `finish`（owner）：settle、generation/late 规则。
- roster 在 owner 上轮转所有活动 scope；每轮每 run 最多推进一个短阶段；控制入口不被 provider 阻塞。
- waiting-steer 的竞态由 owner 线程天然互斥解决：`SessionService.steer` 的预检与内核写在 owner；driver 出 interaction 的 settle 也在 owner。若某个 settle/recover/reconcile 暂时无法搬回 owner，才使用 per-run 锁，锁序固定 `run → DB`，不得反向申请，不得跨 provider 持有。
- Gate：
  - adapter 被 barrier 阻塞时，另一个会话的 `start/steer/poll/cancel` 仍能在 1 秒内返回；
  - 在“steer 预检后、内核写前”插入 interaction settle，验证两种顺序都不会清除已提交 interaction；
  - 同一 barrier 覆盖 recover/reconcile。
- 明确不做：跨进程锁、advisory lock、多主机。

**残余风险**：`prepare/execute/finish` 拆分是 S0 最大实现风险，尤其 adapter 生命周期与 finished 未 settle 的恢复。

## 4. 决策 4：读合同

**裁决：修改后批准方案 A。S0 禁 poll 增量分页；poll 成功后可把 cursor 推进到已返回前缀最大 seq；wait 无 cursor 先取高水位；多会话用 per-session cursor 映射 + winner 轮转；`run_started` 优先于同 run 判断；cursor 增加 `session_revision`。**

- Cursor 字段固定为：
  `{session_id, run_id, run_revision, event_seq (int ≥0), registration_generation, epoch_no, generation, interaction_id|null, user_turn_no, session_revision}`；禁止 `event_seq=null`。
- `poll`：
  - `include_events=true` 返回当前 run 最早 64 条，不做 `after_event_seq` 增量分页；
  - 同 run 时 `event_seq=max(in.event_seq, prefix_max)`；`include_events=false` 时不变；换 run 时重置为 0；
  - `poll` 不写 store、不消费 wake、不增加 revision。
- `wait`：
  - 无 cursor 先分页调用 `wait_check` 取高水位，再开始正常等待（等价“从现在开始”，不是从 0 重放）；
  - `include_events=false` 不产生 event 唤醒、不推进 `event_seq`；
  - `event_seq` 只推进到实际返回的最后一条；
  - `run_started` 的判据改为“当前 run_id 与 cursor.run_id 不同”，覆盖“R1 终态 → steer 出 R2 → R2 在下一次 wait 前也终态”的窗口；同 run 的下一次 wait 再报 `terminal`。
- 多会话：请求 `session_ids + cursors`；响应保留 winner + `pending_session_ids`，新增完整 `cursors` 映射，只更新 winner 的 cursor；按 principal 轮转 winner，避免 sticky terminal 饿死其他 session。
- 未决项默认值：
  - `registration_stale` 映射为 `epoch` + 新快照 + `event_seq=0` 的重置 cursor，不新增第八种 wake；
  - unknown session 单会话整请求 `not_found_or_denied`；多会话逐项 `ok:false`；
  - `all_terminal` 是布尔标志，不新增 wake reason；
  - revision-only 默认不唤醒；正超时到期时返回快照并带 `changed=true`，避免忙等；
  - `include_events=false` 不推进 event cursor。
- Gate 必须覆盖：>64 条连续 wait 不跳不重；`include_events=false`、换 run、stale 均不越过未返回事件；generation-only/revision-only 各一个合同向量；R2 已终态的 `run_started`；多会话缺项/多项/未知/多个 ready/公平轮转/`all_terminal`。

**残余风险**：v1 客户端拿不到第 65 条以后的历史事件；这是 64 条能力边界，必须在 API 中写明。

## 5. 决策 5：v2 数据政策

**裁决：批准方案 A。`format_version=2`；legacy 计数近似延续并显式标注；`.v1.bak` + `.prev`；回滚前完整归档 v2 增量；损坏整体 fail-closed；撤回“单会话损坏不影响其他会话”。**

- 迁移：
  - `session_id = conversation_id`；
  - `run_no = len(bindings)`；
  - `user_turn_no = len(turns)`；
  - `counter_origin = legacy_approx | native_v2`；
  - `session_revision`、`owner_principal_id` 持久化。
- 备份：`sessions.json`、`turns.jsonl` 写 `.v1.bak`（0600）；每次原子替换保留 `.prev`；迁移失败 quarantine 新产物，不覆盖原件，不自动建空 store。
- 损坏：JSON/版本/必要结构损坏 → 整体 fail-closed，保留原件并给诊断；单 session 多活动 run → 冻结该 session 控制并报不变量错误，不自动挑一个。
- 回滚脚本 `v24/session/rollback.py`：
  1. 停准入/关 service；
  2. 归档 v2 sessions/turns/transcript/journal（0700/0600）；
  3. 恢复 `.v1.bak`；
  4. 校验 v1 可加载；
  5. 不覆盖归档，不做自动双向合并。
- 开关只控制入口；新二进制关开关仍读 v2；旧二进制必须走上述回滚。
- Gate：迁移往返、legacy 标记、损坏 fail-closed、从 `.prev` 恢复、回滚后旧代码可加载且归档完整。

**残余风险**：回滚后升级期间新建的 session/turn 对旧 UI 不可见，只能从归档查看；DB 中已提交 run 不受回滚影响。

## 6. 未决项与默认值

| # | 问题 | 默认值 | 状态 |
|---|---|---|---|
| 1 | `registration_stale` 的 wake 映射 | `epoch` + 新快照 + `event_seq=0` | 已定 |
| 2 | unknown session 的整请求/逐项错误 | 单会话整请求；多会话逐项 | 已定 |
| 3 | `all_terminal` | 布尔标志，不新增 wake | 已定 |
| 4 | revision-only 唤醒 | 默认不唤醒；正超时带 `changed=true` | 已定 |
| 5 | real respond 能力码 | `waiting_unsupported` | 已定 |
| 6 | legacy `user_turn_no` | 近似延续（`len(turns)`）+ `legacy_approx` 标记 | 已定 |
| 7 | 回滚后新数据 | 只读归档，旧 UI 不可见 | 已定 |
| 8 | S1 baseline bump | S0 观察期后独立批准；不阻塞 S0 | 治理项 |
| 9 | `s14/test_g12.py` | 目前不存在；S1 批准件决定新建或并入既有 gate | 治理项 |

## 7. 与三份文档的对应修改

| 文档 | 必须修改 |
|---|---|
| 核验版设计 | 写入本裁决；消除 D1/D6/D10/D11/D16 的二选一；D15 的 `v24.start(session_id)` 标 S1-only；§4.3–4.7/§4.9/§4.11/§5.1/§5.3/§6/附录 B 同步 |
| API | 传输改为「Python 进程内 + Chainlit；MCP/HTTP reserved」；固定 cursor 形状与 per-session 映射；poll 禁增量分页；wait 高水位/winner/`all_terminal`；receipt/deferred/256 窗口；real respond `waiting_unsupported`；错误表去重 |
| 计划 | 替换 M1 文件表为 `v24/session/*`；补 owner/exec 线程、锁序、账本形状、迁移回滚；S0 收口 diff 同时锁 `v24/sql`、`v24/load.py`、`v24/host/deepseek.py`；gate 清单固定并补 s5、s10–s12、Cordis |

## 8. 开工条件核对

- [x] 决策 1：`v24/session/` + Python/UI 范围 + owner/exec 线程
- [x] 决策 2：start 索引 + 两相位 receipt + 256 窗口
- [x] 决策 3：owner 串行域 + prepare/execute/finish
- [x] 决策 4：poll 禁增量分页 + per-session cursor + 高水位
- [x] 决策 5：v2 + `.v1.bak`/`.prev` + 归档回滚 + fail-closed
- [x] 用户实施授权（2026-11-05「按照决策继续推进」）
- [x] 设计/API/计划修订（本记录配套提交）
- [ ] S0-M1 gate 全绿
- [ ] M1 里程碑提交

**结论：S0-M1 可以开工。**

## 9. S0-M4 收尾裁定追加（2026-11-06）

依据 [M4 收尾计划](../plans/v24-session-control-m4-closeout-2026-11-06.md) §3/§10 的 Adopted 状态追加；上文为原 S0-M1 记录，未重写历史结果。**D1–D8 已决定；八项签收见 §9.1（2026-11-07，全部 ACCEPT）。** 本段保留为签收前状态，不是新的决定。

| 决策 | 结果 | M4 适用口径 |
|---|---|---|
| D1 | **a，已定** | owner 持 waiter 表，调用方在 owner 外等 Event；按 run 去重投影、按 cursor 分页，脏集定向与新鲜 sweep，恰好发布一次；FAILED 解析全部 waiter。0.25 s 是目标扫描间隔，不是响应上界。 |
| D2 | **a，已定** | HostWorker 机械拆分 prepare/execute/finish；只有 model call 默认 offload，owner 保留 DB/journal/settle；exec 并发 1。 |
| D3 | **A（与 D6 合并），已定** | `run_m4_checks.py` 为唯一 M4 权威（34 条，含 Cordis 三门）；`test_audit_m5.py` 退出 gate，历史 checkpoint 不重建；治理签字待定，不表示 M5 完成。 |
| D4 | **out of scope，已定** | `v24/ui/real.py` 不新增 SessionService 启动恢复；仅验 no-flag/flag-no-key 两个离线入口合同。 |
| D5 | **OFF，已定** | `V24_SESSION_API` 默认 OFF；组合根读一次，ON 单独验收；OFF 与 ON 都读 v2，OFF 不是回滚。 |
| D6 | **A，已定** | 新增只读 `test_m5_evidence_preserved.py`，独立于 34 条；`audit_m5.py`/`test_audit_m5.py`、`resume-baseline.json`/`wi3-retained-manifest.json` 与历史证据不改。`test_audit_m5.py` 是 pre-commit snapshot only；不声称历史快照重新通过。 |
| D7 | **A，已定** | 保留同步 setup/start + in-flight 守卫；不新增持久 setup 状态。`start` 的真实延迟上界为内联 host effect 之和；fake 的 1 s model barrier gate 不证明 DB setup 的 1 s 上界。`/close` 在 dispatch 在飞时返回可重试 `session_busy`。 |
| D8 | **B，已定** | `wait_check` 经 `AgentRuntime._rpc` 暴露，`v24/host/db.py` 不改；会话层忽略内核 wake，继续使用已有 wake 优先级与 cursor 合同；poll 保留 first-64 前缀。 |

### §5.3 解释与名称/原子性更正

原实施计划 §5.3 的「不改 worker 的 run/effect 结算」解释为：**不改 run/effect 结算与 journal 语义；允许机械拆分 prepare/execute/finish，`run_once` 行为等价，由 `test_worker_phases.py` 的 `split_equivalence` + s10–s12 证明。** 不复制结算算法；原计划 §5.3 正文保持不动。该解释及进程不变量重述已由 §9.1 的 `SC-M4-S1`/`SC-M4-S2` 签收：至多一个已 offload dispatch 在飞，其间 owner 只可为其他 scope 内联 host effect。

上文 §2 的 `store_generation` 名称更正为 **`session_revision`**；全仓库无 `store_generation` 实现。此处只更正名称，不声称 turns 已新增持久字段或迁移。上文 §2 的「一次原子 replace」只可能适用于单文件：turns 与 sessions 是两个文件，completion 先 turns 后 sessions，存在既有部分写窗口（C-23）；flock 不将两次替换合为事务。不得把 bind/counter/turn/receipt 描述为一次跨文件原子写。

M4 的响应性范围限于 **model-only offload**；tool/resource 留在 owner，任意工具执行期间响应性未获承诺。C-5：scope 创建后、`command_start` 提交前崩溃，无持久记录可定位该孤儿 scope，不可恢复，不声称完整 start-intent 恢复。C-5/C-23 是计划已列出的残余，风险接受已由 §9.1 的 `SC-M4-S7`/`SC-M4-S8` 签收。

### 签字与验收边界

收尾计划 §10 的八项签字已于 2026-11-07 全部 **ACCEPT**，权威记录见 §9.1（`SC-M4-S1`…`SC-M4-S8`）。以下为签收前边界，保留为历史；不把 Adopted 决策或技术绿门冒充这些签名。

W10 receipt：`/private/tmp/v24-session-m4-w10-rerun-20261106T064657Z/acceptance-receipt.json`，SHA256 `6b32c4a7b74feb38b8d139a544962e822d6681d0f5e1e6e36f2f6f0fad3e46f6`——**historical, unverifiable**：临时副本已被系统清理，当前无法复核，不再作为完成判据。现存锚点 R0：`/private/tmp/v24-m4-verify-20261106T1/acceptance-receipt.json`，SHA256 `49e62c21b6e7df9ecd5c87913bb5a823c01d8c319c2bb0167590f2a161b38b48`；34/34、exit 0、无 `[SKIP]`、`status=complete`，`source_after` 的 32 个文件与当前树逐一相等。技术 receipt 不证明签收；签收见 §9.1。

### §9.1 协调者签收（2026-11-07）

本节是收尾计划 §10 八项签字的权威记录，其余五处镜像只引用本节。协调者于 2026-11-07 将八项决定权委托给 Oracle，并指令「把八项签收请求整理成一张可直接勾选的表，让 Oracle 来裁决，然后执行到底。」两路 Oracle 逐项裁决：八项全部 `ACCEPT`，无 `REJECTED`、无 `PENDING`；聚合 `overall: accepted`。裁决者是 AI，不是协调者本人；`decided_by` 如实记为 Oracle，`acting_as` 为协调者委托的裁决者。

**证据锚点变更。** 计划依赖的 W10 receipt `/private/tmp/v24-session-m4-w10-rerun-20261106T064657Z/acceptance-receipt.json`（SHA256 `6b32c4a7b74feb38b8d139a544962e822d6681d0f5e1e6e36f2f6f0fad3e46f6`）的临时副本已被系统清理，当前无法复核，只能作 historical/unverifiable 引用。Oracle 裁定以现存 R0 `/private/tmp/v24-m4-verify-20261106T1/acceptance-receipt.json`（SHA256 `49e62c21b6e7df9ecd5c87913bb5a823c01d8c319c2bb0167590f2a161b38b48`）替代为现存技术锚点；R0 `status=complete`、34/34、`source_after` 的 32 个 manifest 文件与当前工作树逐一相等。V-post 仍完整重跑 34 条生成 R1，完成判据为 `R0.source_after == 当前 manifest map == R1.source_before == R1.source_after`。

**共同字段。** 八项的 `decided_at` 均为 `2026-11-07T09:10:00+08:00`；`decided_by` 均为 `Oracle (AI)`；`acting_as` 均为 `协调者委托的裁决者`；`decision_source_ref` 均为「用户 2026-11-07 原话：把八项签收请求整理成一张可直接勾选的表，让 Oracle 来裁决，然后执行到底。Oracle group `BF837770-359F-4C33-837C-E0DE44A3FB80`（`claude-opus-5-5` lane `new-chat-02993B`；`gpt-6.1-sol-xhigh` lane `new-chat-oracle-2-B843E9`）」。以下逐项仍重复这些字段，便于机械核对。

| ID | 项目 | 状态 |
|---|---|---|
| `SC-M4-S1` | §5.3 机械拆分解释 | `ACCEPT` |
| `SC-M4-S2` | 进程不变量重述 | `ACCEPT` |
| `SC-M4-S3` | D3 + D6 治理调整 | `ACCEPT` |
| `SC-M4-S4` | API owner | `ACCEPT` |
| `SC-M4-S5` | 名称更正 | `ACCEPT` |
| `SC-M4-S6` | 真实延迟口径 | `ACCEPT` |
| `SC-M4-S7` | C-5 残余 | `ACCEPT` |
| `SC-M4-S8` | C-23 残余 | `ACCEPT` |

**SC-M4-S1 — §5.3 机械拆分解释**

| 字段 | 值 |
|---|---|
| id | `SC-M4-S1` |
| status | `ACCEPT` |
| basis | 原计划 §5.3；`v24/host/test_worker_phases.py::split_equivalence`；s10–s12 在 34 条中全绿 |
| proposed_acceptance | 原计划 §5.3「不改 worker 的 run/effect 结算」解释为不改 run/effect 结算与 journal 语义；允许把 `HostWorker` 机械拆分为 prepare/execute/finish，`run_once` 保留签名、行为等价。 |
| limitations | 不批准第二套结算算法；不改 journal 格式或写路径；§5.3 原文不动。 |
| reason | —（ACCEPT） |
| authority_basis | 协调者 2026-11-07 委托 Oracle 裁决；两路一致 ACCEPT。 |
| decision_source_ref | 见 §9.1 共同字段。 |
| decided_at | `2026-11-07T09:10:00+08:00` |
| decided_by / acting_as | Oracle (AI) / 协调者委托的裁决者 |

**SC-M4-S2 — 进程不变量重述**

| 字段 | 值 |
|---|---|
| id | `SC-M4-S2` |
| status | `ACCEPT` |
| basis | `v24/host/worker.py:3-4` 原文；in-flight 守卫；`split_equivalence` |
| proposed_acceptance | 以 `v24/host/worker.py:3-4` 原文为准——「At most one offloaded dispatch is in flight; while it is, the owner may inline host-class effects only for other scopes.」它取代决策记录 §1 所引的「One process, at most one in-flight effect」。 |
| limitations | 不允许多于一个 offload；不开启 tool/resource offload；`journal.py` 单写者语义不变。实测「journal.py 与新不变量冲突」不成立，不据此改任何文件。 |
| reason | —（ACCEPT） |
| authority_basis | 协调者 2026-11-07 委托 Oracle 裁决；两路一致 ACCEPT。 |
| decision_source_ref | 见 §9.1 共同字段。 |
| decided_at | `2026-11-07T09:10:00+08:00` |
| decided_by / acting_as | Oracle (AI) / 协调者委托的裁决者 |

**SC-M4-S3 — D3 + D6 治理调整**

| 字段 | 值 |
|---|---|
| id | `SC-M4-S3` |
| status | `ACCEPT` |
| basis | `v24/ui/run_m4_checks.py` 34 条；R0 34/34；`test_m5_evidence_preserved.py` exit 0 |
| proposed_acceptance | `run_m4_checks.py` 的 34 条为 M4 唯一权威门；Cordis 三门属于 M4；`test_audit_m5.py` 退出必跑清单，历史证据由独立只读 `test_m5_evidence_preserved.py` 保全。 |
| limitations | 不批准修改历史基线、`audit_m5.py`、`test_audit_m5.py`、`resume-baseline.json`、`wi3-retained-manifest.json`；不表示 M5 完成；不声称历史快照重新通过。 |
| reason | —（ACCEPT） |
| authority_basis | 协调者 2026-11-07 委托 Oracle 裁决；两路一致 ACCEPT。 |
| decision_source_ref | 见 §9.1 共同字段。 |
| decided_at | `2026-11-07T09:10:00+08:00` |
| decided_by / acting_as | Oracle (AI) / 协调者委托的裁决者 |

**SC-M4-S4 — API owner**

| 字段 | 值 |
|---|---|
| id | `SC-M4-S4` |
| status | `ACCEPT` |
| basis | `docs/designs/v24-session-control-api-2026-11-05.md:762-774`；决策记录 `:12` 四类 owner 统一授权 |
| proposed_acceptance | `max_waiters` 默认 256；超额登记返回 `session_busy`（retryable=true），不淘汰既有 waiter；`/close` 在 dispatch 在飞时返回可重试 `session_busy`；driver 进入 FAILED 时在途 waiter 使用已有 `provider_unavailable`。 |
| limitations | 不新增动词，不新增错误码；六动词、cursor 与 wake 语义不变；也不表示同一个 FAILED driver 实例可以恢复。 |
| reason | —（ACCEPT） |
| authority_basis | 用户 2026-11-05「按照决策继续推进」按决策记录 `:12` 记为产品/API/数据/runtime 四类 owner 的统一实施授权（含 API owner）；协调者 2026-11-07 委托 Oracle 裁决，两路一致 ACCEPT。 |
| decision_source_ref | 见 §9.1 共同字段；另援引决策记录 `:12`。 |
| decided_at | `2026-11-07T09:10:00+08:00` |
| decided_by / acting_as | Oracle (AI) / 协调者委托的裁决者 |

**SC-M4-S5 — 名称更正**

| 字段 | 值 |
|---|---|
| id | `SC-M4-S5` |
| status | `ACCEPT` |
| basis | 全仓库 `grep -rn 'store_generation'` 无代码命中；决策记录 §2 使用旧名 |
| proposed_acceptance | 决策记录 §2 中的 `store_generation` 更正为 `session_revision`。 |
| limitations | 不声称 turns 新增了持久字段，也不声称发生了迁移。 |
| reason | —（ACCEPT） |
| authority_basis | 协调者 2026-11-07 委托 Oracle 裁决；两路一致 ACCEPT。 |
| decision_source_ref | 见 §9.1 共同字段。 |
| decided_at | `2026-11-07T09:10:00+08:00` |
| decided_by / acting_as | Oracle (AI) / 协调者委托的裁决者 |

**SC-M4-S6 — 真实延迟口径**

| 字段 | 值 |
|---|---|
| id | `SC-M4-S6` |
| status | `ACCEPT` |
| basis | 34 条中的 model barrier gate；DB `start` 只断言无死锁 |
| proposed_acceptance | M4 的响应性只覆盖 model-only offload；`start` 的上界是内联 host effect 之和；0.25 s 是目标扫描间隔，不是响应上界。 |
| limitations | 不承诺任意 tool/resource（含 bash）执行期间的控制响应时间；fake 的 1 s barrier 不证明真实 DB setup 也有 1 s 上界。 |
| reason | —（ACCEPT） |
| authority_basis | 协调者 2026-11-07 委托 Oracle 裁决；两路一致 ACCEPT。 |
| decision_source_ref | 见 §9.1 共同字段。 |
| decided_at | `2026-11-07T09:10:00+08:00` |
| decided_by / acting_as | Oracle (AI) / 协调者委托的裁决者 |

**SC-M4-S7 — C-5 残余**

| 字段 | 值 |
|---|---|
| id | `SC-M4-S7` |
| status | `ACCEPT` |
| basis | `v24/ui/session_backend.py:252-261`（`create_scope`/`install_tools` 在 `start_run` 之前，尚无持久 session 记录） |
| proposed_acceptance | 「scope 已建、`command_start` 未提交」窗口中的孤儿 scope 在崩溃后不可定位、不可恢复。 |
| limitations | 不声称具备完整 start-intent 恢复；不新增持久 setup 状态；也不授权任何自动清理/回收算法。 |
| reason | —（ACCEPT） |
| authority_basis | 协调者 2026-11-07 委托 Oracle 裁决；两路一致 ACCEPT。 |
| decision_source_ref | 见 §9.1 共同字段。 |
| decided_at | `2026-11-07T09:10:00+08:00` |
| decided_by / acting_as | Oracle (AI) / 协调者委托的裁决者 |

**SC-M4-S8 — C-23 残余**

| 字段 | 值 |
|---|---|
| id | `SC-M4-S8` |
| status | `ACCEPT` |
| basis | `v24/session/store.py:669-670`（先 `_write_turns()` 后 `flush()`）；docstring `:623-629` |
| proposed_acceptance | turns 与 sessions 两个文件之间存在既有的部分写窗口（先 turns 后 sessions）；文档措辞统一为「逐文件原子替换」。 |
| limitations | flock 不把两次 `os.replace` 变成一次事务；不声称有数据修复；`v24/session/store.py:623-629` 的冻结 docstring 仍写 "one atomic write"，本次不改，只在 ledger 记残余。 |
| reason | —（ACCEPT） |
| authority_basis | 协调者 2026-11-07 委托 Oracle 裁决；两路一致 ACCEPT。 |
| decision_source_ref | 见 §9.1 共同字段。 |
| decided_at | `2026-11-07T09:10:00+08:00` |
| decided_by / acting_as | Oracle (AI) / 协调者委托的裁决者 |

`overall: accepted`
