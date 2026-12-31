# V29 Cordis 插件 / 工具提供者编写教程

读者：要在 V29 里写一个 Cordis 插件贡献（service / listener）或工具提供者（`tool_call` / `model_call` 槽位）的工程师。
状态：本文只写**当前仓库代码里真实存在的入口**。G8-F / G9 / G10 未完成，本文不是 Gate PASS，也不是生产启用声明。
权威顺序：SQL 冻结函数 > `v29/cordis/*` 宿主入口 > 本文。本文与代码冲突时以代码为准并修本文。

## 1. 身份与注册：descriptor → contribution → pin → effect

| 对象 | 载体 | 冻结事实 | 证据 |
|---|---|---|---|
| install | `v29_cordis.installs` | `contracts` / `manifest` 各带 digest；`artifact_kind ∈ {wasm_component, process_invoke}` | `v29/cordis/schema_v1.sql:256`、`:271-272`、`:289` |
| descriptor / contribution | `v29_cordis.contributions` | `kind` 只有 5 值；每条贡献固定 `contract_version` + `contract_digest` | `v29/cordis/schema_v1.sql:413`、`:425-426`、`:437` |
| run pin | `v29_cordis.pins` | 保存 `frozen_descriptor` + `contract_digest` + `consumer_run_id`；teardown 沿 pin 解析，**不重解 latest** | `v29/cordis/schema_v1.sql:461`、`:471-472`、`:497` |
| effect | `v29_cordis.effects` | `model_call`/`tool_call` 的 input 必须带 `pin_id` | `v29/cordis/schema_v2.sql:555` |
| run | `v29_cordis.runs` | terminal / cancel 由既有状态机定义，插件不写 | `v29/runtime/cordis_sql_driver.py:109-133` |

**注册顺序（不可跳步）。** 唯一写入口是 `v29_cordis.advance(uuid,bytea)`（`v29/cordis/schema_v2.sql:221`），宿主侧只能经 `SqlCommandPort.execute`（`v29/cordis/sql_command_port.py:352`）提交 `command_install` / `command_reconcile` / `command_dispose`（`:47`）。

1. `command_install`：payload 键集闭合为 12 个（`v29/cordis/sql_command_port.py:79-94`），`effect_id` 由 `command_effect_id(principal, kind, request_key)` 派生（`:118`），请求信封由 `build_sql_command_envelope` 生成（`:248`）。SQL 侧要求 `op='admit_and_apply'`、`canonical_bytes == canonical_json(payload)`（`v29/cordis/schema_v2.sql:258-269`）。
2. `command_reconcile`：`action ∈ {on, advance, off, retry, ensure}`，带 `expected_control_seq`（`v29/cordis/sql_command_port.py:96-98`）。`on` 会分配 continuation，必须逐步 `advance` 到 active（测试侧 `activate` 就是这个循环：`v29/tests/cordis_b5_fixture.py:717-740`）。
3. 贡献在 active 后写入 `contributions`；run 侧用命令 delta 的 `op='run_pin_bind'` 绑定 pin，并同时引用 contributions 与 provider episodes（`v29/cordis/schema_v2.sql:659-662`）。
4. effect 进入 `ready` 后由 driver `claim`。`claim_contract` 沿 `pin_id → contributions → installs.contracts[capability]` 取**冻结**合同（`v29/cordis/schema_v2.sql:555-562`），并要求 effect input 的 `contract_version` / `handler_digest` 与之逐字节相等（`:382-391`）；不等时 `run_start/model_call/tool_call` 直接 `invalid_outcome`（`:387-390`）。

**变更边界。** 贡献变更 / provider 换代只影响**新 run**：pin 冻结了 `frozen_descriptor` 与 `contract_digest`（`v29/cordis/schema_v1.sql:471-472`），旧 run 的 claim 永远读旧合同（`v29/cordis/schema_v2.sql:555-562`）。不许“按最新贡献重解”已绑定 run。

## 2. install / activate / dispose 生命周期

| 阶段 | 生产侧真实入口 | 语义 |
|---|---|---|
| install | `SqlCommandPort.execute` → `advance`（`cls='command'`） | 一次事务提交 request receipt + install 行；replay 返回原响应 + `disposition='replay'`（`v29/cordis/schema_v2.sql:291`） |
| activate | `CordisLifecycleDriver.step` / `run_once`（`v29/cordis/lifecycle_driver.py:812`、`:856`） | 只消费持久化 continuation；结果词表 `idle/progressed/replay/deferred/refused/unknown/observed/complete`（`:55`） |
| dispose | `CordisDisposeDriver.step`（`v29/cordis/dispose_driver.py:1049`） | 先提交逻辑撤销，再在事务外 drain/close/kill/reap（`v29/native/executor.py:416-469`）；结果词表 `idle/progressed/replay/deferred/refused/unknown`（`v29/cordis/dispose_driver.py:54`） |
| 物理回收 | `NativeServiceExecutor.dispose` | 只有 reap 成功才 `confirmed`；否则 `cleanup_status ∈ {pending, unknown}`（`v29/native/executor.py:44`、`:459-469`） |

> `fx.install_root` / `fx.install_owned` / `fx.activate`（`v29/tests/cordis_b5_fixture.py:492`、`:841`、`:717`）是**测试 helper**，不是 API。生产代码请引用上面的 `v29/cordis/*` 入口。

M3 限制仍然有效：dispose 只允许同一 runtime writer 身份、同 actor 链；loader 创建的链可见但被拒绝消费（`v29/README.md:719-721`）。提交 ACK 丢失时丢弃 writer、用新只读 observer 恢复，**不自动重放**。

## 3. 槽位与能力

- 槽位键语法：`slot:<phase>:<stack>`；phase 固定 7 值 `driver/input/context/model/tools/gate/output`，stack 匹配 `^[a-z][a-z0-9_-]{0,63}$`，整键 ≤128 字符（`v29/cordis/slots.py:19-27`、`:34-37`、`:75-84`）。
- 唯一 live 能力映射：`model → model_call`、`tools → tool_call`；其余 5 个 phase 只是词表，未冻结宿主合同（`v29/cordis/slots.py:29-32`、`:99-103`；`v29/README.md:541-543`）。
- `contract_version` 由 contribution 声明、由 pin 冻结、由 claim 校验（§1）。它是**每次 claim 都重验**的运行时条件，不是注释。
- Registry 是**只读投影**：`project_slots` 用一条 SQL 同时读 contributions 与 pins（`v29/cordis/slots.py:442-445`），展示 declared/effective/available；不允许凭 health 改 pin（`docs/designs/v29-g8-g10-common-contract.md:10`）。仓库里不存在第二套 `ProviderProfile` 安装/启停 API。

## 4. 结算纪律

```text
claim(T1 提交) → boundary → 外部动作（连接 IDLE、事务外）→ outcome → settle(T2 提交)
```

- 词表：`advance` v1 只接受 `class ∈ {command, claim, success, failure, unknown}`（`v29/cordis/schema_v2.sql:242`）；`advance_v2` 的 `v=1` 逐字节委派给 `advance`，`v=2` 只新增一个类 `not_sent`（仅 `model_call`/`tool_call`，body 仅 `{kind, request_key}`，token 必须 `{attempt,fence,owner}`）（`v29/cordis/schema_v3_projection.sql:14`、`:33-37`、`:38-52`）。
- 响应 disposition：`claimed` / `committed` / `replay` / `deferred` / `blocked_unknown`；`settle` 只在 `{committed, replay}` 时算成功，否则抛错（`v29/runtime/cordis_sql_driver.py:213-226`）。
- 失败码（SQL 侧闭集，宿主侧同集）：`invalid_args`、`unauthorized`、`not_found_or_denied`、`request_conflict`、`effect_id_conflict`、`receipt_conflict`、`stale_generation`、`registration_stale`、`already_terminal`、`owner_closing`、`install_not_ready`、`interaction_mismatch`、`provider_unavailable`、`scope_closed`、`dependency_unresolved`、`provide_conflict`、`install_identity_conflict`、`budget_exceeded`、`invalid_outcome`、`stale_claim`、`cleanup_cycle`、`retry_with_closure`、`blocked_unknown`、`spawn_key_conflict`（`v29/cordis/schema_v2.sql:76-80`；宿主镜像 `v29/runtime/cordis_sql_driver.py:243-250`）。
- `stale_claim` 有两种含义：租约未过期时 `detail.reason='claim_busy'`（driver 视为「暂无工作」返回 `None`，`v29/runtime/cordis_sql_driver.py:204-205`）；token 的 attempt/fence/owner 与行不符时是硬失败（`v29/cordis/schema_v2.sql:411-413`）。
- 外部动作前必须已提交 claim/boundary 且连接 IDLE；外部 IO 不进数据库事务（`docs/designs/v29-g8-g10-common-contract.md:80`；claim 路径 `v29/cordis/schema_v2.sql:374-408`）。
- 未发送必须有证据：`not_sent` 是唯一承认「没发」的类，且只能由已 claim 的 effect 走 `advance_v2(v=2)` 落账。禁止用「查不到行」推断未发送。

## 5. 流式文本（G8-S）

模型正文只有一条链路，插件不得旁路：

1. **顺序唯一**：`v29_cordis.events(global_seq)` + 单行 `event_allocator` 是唯一顺序权威；entry 只是索引（`docs/reviews/v29-g8s-authority-addendum.md:32`；`docs/designs/v29-g8-g10-common-contract.md:14`）。
2. **写入口唯一**：`v29_cordis.append_model_text(bytea)`，`v29_runtime` 独占 EXECUTE（`v29/cordis/schema_v11_model_text.sql:346`），Python 唯一调用方是 `ModelTextWriter.append`（`v29/cordis/stream_writer.py:31`、`:144`）。返回闭集 `committed|replay|conflict|gap|sealed|refused`（`v29/streams/contracts.py:63-65`）；只有 `committed/replay` 提交事务并推进水位（`v29/cordis/stream_writer.py:175-179`、`v29/streams/producer.py:213-237`）。
3. **producer CAS 去重**：客户端 `DeltaIndexLedger` 从 1 起、每次 +1、拒绝 gap/duplicate（`v29/streams/producer.py:151-237`）；SQL 侧 `run_stream_entries_dedupe_unique UNIQUE (run_id, stream_id, producer_id, producer_seq)` 兜底（`v29/cordis/schema_v3_streams.sql:51`），`run_stream_producers.next_seq` 只是 producer 水位、不是第二 event log（`:84`）。同 descriptor 重放返回原 `global_seq`，不写新 event、不耗 allocator。
4. **payload 只在 R2**：DB 只存 `payload_ref='sha256:<hex>'` + byte_length；字节在 `ImmutableByteStore`，`O_EXCL`+`0600`、run dir `0700`、先 fsync 再返回引用（`v29/streams/payload_store.py:11-34`、`:52-55`、`:267`）。同 digest 重放校验既有字节，异字节拒绝（`:253`）。
5. **提交后才可见**：reader 用一个快照取 binding/水位/marker/debt（`v29/cordis/stream_reader.py:1049-1056`），字节在事务外读并整体校验长度/digest/严格 UTF-8（`:780-794`）。
6. **terminal 与 final-only 同页**：`model_text_final/v1` + `render=replace`（`v29/cordis/stream_reader.py:138-140`、`:440-481`），只在 `tail_state='terminal'` 时下发（`v29/cordis/stream_reader.py:705`）；事实必须与 terminal/seal **同一事务**提交（`v29/cordis/schema_v14_model_text_final.sql:128`、`:131-138`），且只存 4 个标识字段，不存第二份文本（`:48-63`）。
7. **cursor 不得越未提交水位**：entry 的 `global_seq` 必须 ≤ 快照 `high_watermark`（`:650-651`）；`after_global_seq` 只推进到最后已应用 entry 或已证明的水位（`:668-682`）；空页且水位未证明时停留在原位（`:680-682`）。cursor 是位置不是授权：run/session/generation 不符直接 `binding_mismatch`（`:605-612`）。
8. **缺字节只 quarantine**：读异常 → `payload_unavailable`，短字节/坏 digest/坏 UTF-8 → `payload_quarantine`（`:781-794`），两者都是 stop reason（`:184-197`），只返回坏条目之前的 prefix，`tail_state='paused'`，不合成正文、不重发、不改已发布 outcome（`v29/tests/test_stream_restore.py:183-196`）。

**NOTIFY 不是交付路径。** step 32 的 trigger 只 `pg_notify` 且异常被吞（fail-open），丢 100% 通知必须靠 poll 追平（`v29/cordis/schema_v13_stream_wake.sql:43-60`；`v29/streams/subscriptions.py:20-23`）。订阅侧有界队列满了是断开该 listener，不是阻塞 writer（`v29/streams/subscriptions.py:354-365`）。

## 6. 权限与安全

| 角色 | 能做 | 不能做 | 证据 |
|---|---|---|---|
| `v29_runtime` | claim / settle `host_io/run_start/model_call/tool_call/listener_call`；执行 `append_model_text`、`run_stream_project_entry` | 直接写 events/entries/allocator；执行 command | `v29/cordis/schema_v2.sql:176-179`；`v29/cordis/schema_v11_model_text.sql:346`；`v29/cordis/schema_v3_streams.sql:644` |
| `v29_loader_admin` | 只 `admit_and_apply` 三个 command kind | claim/settle；stream 函数；表 DML | `v29/cordis/schema_v2.sql:176-179`；`docs/reviews/v29-g8s-authority-addendum.md:145`、`:157` |
| `v29_operator` | command admit；`v29_exec.operator_obligation_reconcile`（需 `evidence_ref`，自身不做外部 IO） | drive run；写 stream；第二结算 | `v29/exec/schema_v2.sql:453-492` |
| `v29_readonly` | 只 SELECT 5 张 `DRIVER_TABLES`；stream 六表 SELECT | `advance`/`advance_v2`/`session_*`；任何写；schema CREATE | `v29/runtime/cordis_sql_driver.py:373-376`、`:287-306`；`v29/cordis/schema_v3_streams.sql:646-651` |

- observer 越权是硬失败：启动时用 `OBSERVER_WRITE_AUTHORITY_PROBE_SQL` 逐项断言（`v29/runtime/cordis_sql_driver.py:307-371`），任一 `disallowed=true` 即拒绝构造。
- 可信根：`TrustedRoots.from_paths` + `admit` / `require_admitted`（`v29/exec/process.py:31-67`）。拒绝码由 Rust 侧给出：`not_absolute`、`unclean_path`、`escape`、`missing`、`wrong_owner`、`writable_by_group_or_world`、`not_regular_file`、`replaced`、`symlink_component`、`noncanonical_path`（`v29/exec/native/src/process_security.rs:41-49`）。不要自己写路径检查替代它。
- 子进程环境是 allowlist：只有 `LC_ALL/LANG/TZ`，前缀 `PG`、`DEEPSEEK_`、`OPENAI_`、`ANTHROPIC_`、`AWS_`、`GITHUB_`、`STEPFUN_` 一律拒绝（`v29/native/executor.py:40-41`、`:149-157`）。插件不得把 provider key 传进子进程。

## 7. 预算：两级，互不替代

| 级 | 上限 | 证据 |
|---|---|---|
| wasm step（六项硬预算） | fuel 1e9、memory 16 MiB、table 1024、input 1 MiB、output 1 MiB、depth 1 | `v29/wasm/pgagent_wasm/src/budget.rs:11-16`、`:18-26` |
| agent loop | `max_steps`（默认 16），循环到 terminal/`blocked_unknown`/cancel 或无 ready effect | `v29/runtime/worker.py:119-129`、`:308-320` |

wasm 预算是**单 step 内**的资源墙；`max_steps` 是**跨 step 的调度上限**。任何一方耗尽都不代表另一方安全：不能因为 `max_steps` 还有余量就放宽 fuel，也不能用 fuel 余量替代 loop 计数。

## 8. 最小可运行插件骨架（伪代码，标 frozen / test-only）

```python
# frozen: 槽位构造与校验
from v29.cordis import slots
SLOT = slots.slot_key("tools", "repo")                 # "slot:tools:repo"  v29/cordis/slots.py:75
assert slots.expected_slot_capability("tools") == "tool_call"   # v29/cordis/slots.py:99

# frozen: 贡献声明（写进 install.contracts，被 pin 冻结）
contracts = {"tool_call": {"contract_version": "repo-tool/v1", "handler_digest": "<64hex>"}}
manifest  = {"requires": [], "provides": [SLOT], "priority": 0, "check": {}}   # v29/cordis/slots.py:38-39

# frozen: 唯一命令通道
port = SqlCommandPort(writer_connection)                       # v29/cordis/sql_command_port.py:337
port.execute(build_sql_command_envelope("command_install", "me/install-1", install_payload))
port.execute(build_sql_command_envelope("command_reconcile", "me/on-1",
             {"fiber_id": fiber, "action": "on", "expected_control_seq": n}))
# 之后用 CordisLifecycleDriver.step 消费 continuation 直到 active  v29/cordis/lifecycle_driver.py:812

# frozen: 被派发时（宿主 driver 侧，不在插件进程里）
step = driver.step(run_id)          # claim 提交后返回 token{attempt,fence,owner}  v29/runtime/cordis_sql_driver.py:156
result = do_tool_call(step.input)   # 事务外；无 DB 事务、无网络（除受控 lane）
driver.settle(run_id, step.effect_id, step.token, outcome)   # v=1 或 v=2  v29/runtime/cordis_sql_driver.py:213

# 流式文本（若提供 model_call）
store  = ImmutableByteStore(root, run_id=run_id)   # v29/streams/payload_store.py:184
stored = store.put(delta_text, run_id=run_id)      # v29/streams/payload_store.py:267
producer.request(delta_index=i, payload_ref={"sha256": stored.sha256,
                                             "byte_length": stored.byte_length})  # v29/streams/producer.py:112
```

`fx.install_root/install_owned/activate`、`g8_joint_fixture`、`stream_restore_fixture.ColdCopyRestore` 全部是**测试专用**，不得进生产路径。

## 9. 不要做

1. 不新增第二套 stream / cursor / receipt / event log / scheduler / server 权威（`docs/reviews/v29-g8s-authority-addendum.md:58`）。
2. 不改冻结 migration 字节（17、22、29、30、31 与 14、18-21、23、25-28），不重签 manifest、不改 guard 常量（同上 `:57`）。
3. 不把 `pg_notify` 当交付路径，不让 append 等 listener（`:59`）。
4. 不在测试或插件里联网 / 调真实 provider（`:64`）。
5. 不在数据库事务内做外部 IO（含读 payload、慢客户端写 socket）（`docs/designs/v29-g8-g10-common-contract.md:80`）。
6. 不用 `driver.settle` 处理 native lane，也不把 `not_sent` 推断成 failure（`docs/designs/v29-g8-g10-common-contract.md:23-24`、`:81`）。
7. 不改 `after_event_seq` / session v1 信封 / AG-UI event id（`docs/reviews/v29-g8s-authority-addendum.md:62`）。

## 10. 未实现 / 未核实

- `v25_model` lane 的父进程内 V25 model action（B3-M）已随 G8-A/A3 交付（`test_owner_model_action.py` 152 cases、`test_g8_model_adapter.py` 684 cases）；仍未实现的是 `model-aware recovery promotion`，G8-F 不重跑真实 provider（`not_run`）。注意 `docs/designs/v29-g8-g10-common-contract.md:26`/`:30` 的"B3-M 未实现"是过期表述，以交付台账为准。
- 真实删除 / R4 reclamation：`DELETION_ENABLED=False`，`reclaimable_entries()` 恒空（`v29/streams/retention.py:40`、`:127-136`）。
- 本文未实跑任何 gate；行号对应当前工作树，提交后需重核。
