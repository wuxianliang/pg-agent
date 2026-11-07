# v24 六动词会话控制 M4 收尾：计划（2026-11-06）

| 项 | 值 |
|---|---|
| 日期 | 2026-11-06 |
| 代码基准 | `main` @ `994860d`（`HEAD` = `main` = `origin/main`） |
| 状态 | **Adopted（2026-11-06）**；D1–D8 全部裁定；八项签收见决策记录 §9.1（2026-11-07，全部 ACCEPT） |
| 里程碑 | **技术 complete / 治理 accepted / Git 交付随本提交**：W0–W10 技术验收已绿（R0 34/34）；八项签收已落账；`origin/main` 包含关系由 Git 与私有执行记录证明，不预写“已推送” |
| 范围 | 只覆盖 **S0-M4**；不重写已完成的 M1–M3，不启动 S1-M5，不改冻结 SQL |
| 上游 | 上一份计划 [`v24-session-control-plan-2026-11-05.md`](v24-session-control-plan-2026-11-05.md)；阻断调查 [`v24-session-control-m4-blocked-2026-11-06.md`](../investigations/v24-session-control-m4-blocked-2026-11-06.md) |
| 交付 | 一个可判定的 M4 收尾：service 能自己推进 run、`wait` 不占 owner、控制入口不被 provider 阻塞、gate 清单唯一 |

---

## 0. 完成定义（DoD）

M4 只有在下列四条同时成立时才关闭：

1. **执行闭包。** `SessionService` 拥有自己的执行者 `SessionDriver`；新建的 run 无需 UI `tick` 也会推进到终态或 `waiting`。
2. **IO 离开 owner。** provider IO 通过 `HostWorker` 的 prepare/execute/finish 拆分移到并发为 1 的 exec 线程；owner 只做 store、DB、journal、settle。
3. **`wait` 不在 owner 上睡眠。** 调用方线程登记 waiter 后在自己的 `Event` 上阻塞；owner 在每次提交后与 0.25 s 扫描时重新评估。
4. **gate 唯一。** `v24/ui/run_m4_checks.py` 是唯一权威 M4 runner；历史 M5 pre-commit 快照审计不再是当前回归门。

**三轴状态（2026-11-07）。** 技术验证：complete（R0 34/34，证据见 §10 W11 段）。治理签收：accepted（决策记录 §9.1，八项全 ACCEPT）。Git 交付：随本提交落盘；`origin/main` 包含关系由 Git 与私有执行记录证明，本文件不预写“已推送”。

**整体关闭条件。** 技术验证通过 + 八项有效 ACCEPT + 一个 commit 被 `origin/main` 包含，三者同时成立；fallback 分支为 BRANCH-ONLY/INCOMPLETE，不满足 `main` 路径的关闭条件。

沿用上一份计划 §0.1 的全部 S0 DoD；本计划只补 M4 的执行语义，不改变六动词的对外合同、`sessions.json` v2 格式、cursor 语义或 256 条 receipt 窗口。

---

## 1. 背景与证据

上一份计划的 M1–M3 已实现并在 `994860d` 提交（`9965904`、`5dc0de9`、`c21198e`、`994860d`）。以下 B1–B10 是本次阻断调查与两路探查的蒸馏证据，作为后续设计的证据库；正文只引用，不重复。

### B1 执行闭环缺失（硬阻断）

- `SessionService` 的公开面只有 `start`(:132)、`recover`(:217)、`steer`(:308)、`respond`(:520)、`wait`(:733)、`cancel`(:755)、`poll`(:909)、`snapshot`(:972)，**无 tick/drive**（`v24/session/service.py`）。
- `v24/session/driver.py:13-41` 全文仅 `SessionSerialDomain`（`RLock` + `Condition`）；`assert_owner()`(:40) 全仓库无调用者。
- `v24/session/models.py:15-43` 的 `SessionBackend` 协议只有 5 个方法（start/poll/cancel/steer/respond），没有 step/observe/drive；`recover` 靠 `service.py:257-259` 的 `getattr` duck-typing 才被调到。
- 唯一生产驱动是 Chainlit `Backend.tick`（`v24/ui/app.py:504-525`）：它 `rt._active_run = st.run_id` → `worker.run_once(st.scope)` → `rt.advance(...)`，只遍历自身的 `states`，不会发现 service store 里的 session。
- `v24/ui/app.py` 对 `SessionService`/`AgentRuntimeBackend` 零引用；`V24_SESSION_API` 只存在于注释与文档（`v24/ui/session_backend.py:6`）。

### B2 可复用原语

- `AgentRuntime.advance(discovery)`（`v24/ui/control.py:183-202`）按参数寻址：`:184 run_id=discovery.run_id`，正文不读 `_active_run`。**对任意 run 安全。**
- `AgentRuntime.drive(scope)`（`control.py:206-220`）**绑定 `_active_run`**（`:207`），且循环内 `worker.run_once` 同步执行 IO。它是 UI 的便利入口，不是可复用的调度原语。
- `HostWorker.run_scopes_until_idle(scope_ids, max_rounds=16)`（`v24/host/worker.py:122` → `_run_scopes` `:139`）：固定 roster、按 scope UUID 排序轮转（`_fair_roster` `:221-242`）、`_fair_active` 重入保护（`:130-137`）、只有整圈无待办才 idle（`:173-176`）、否则 `blocked_no_progress`（`:177-180`）/`budget_exhausted`（`:186-190`）。由 `v24/s12/test_g11.py`（G11-A…L）覆盖。
- `HostWorker.run_once(scope)`（`worker.py:651-697`）是**一条线性函数**：`assert_all_idle`(:653) → `_reconcile`(:654) → `_resume_prepared`(:658) → `_orphan_state`(:672) → `_expired_claims`/`_recover`(:677-681) → `_discover_ready`(:683) → `_claim_and_execute`(:686) → 返回(:697)。**没有 prepare/execute/finish 拆分点**；私有执行入口是 `_claim_and_execute`(:891) → `_execute_model`(:929)/`_execute_tool`(:1027)/`_execute_resource`(:1087) → `_settle`(:1270)。
- `crash_after` 注入点已存在且是 M4 恢复测试的现成工具：`worker.py:86-96` 定义并校验 `crash_after ∈ (None,"prepared","started","finished")`，`HostCrash` 在 `:37`；实际抛出点在 `:970`（prepared）、`:985`（started）、`:1020`（finished）。

### B3 数据库连接是单线程资源

- `HostDB.__init__` 持有 `self.control` 与 `self.service` 两条 `psycopg2.connect`（`v24/host/db.py:87-91`），`autocommit=False`（`_connect` `:72-85`）。
- 每次 RPC 在 `_call` 内 `conn.commit()`，且 `finally` 强制回到 IDLE（`db.py:218-241`）。
- `assert_all_idle()`（`db.py:99-103`）在 `run_once` 入口与内部多处被调用（`worker.py:140,444,576,653,656`）。
- 文件内**没有任何锁或线程检查**。两个线程同时用同一连接会争抢同一条 libpq 会话。

### B4 `wait` 与 owner 线程冲突

- `SessionStore` 构造时记录 owner（`v24/session/store.py:118`），`_check()`（`:150-152`）在非 owner 线程抛 `RuntimeError("session_thread_mismatch")`；它只是身份检查，**不持锁**。
- `SessionSerialDomain.enter()`（`driver.py:26-30`）先取 `RLock` 再 `store._check()`。`_read_state`（`service.py:605-633`）每次都以 `domain.enter()` 开始，并在其中做一次 `store.get()` 和一次 `backend.poll`（数据库读）。
- 因此：非 owner 线程 `wait` → 立即 `session_thread_mismatch`；owner 线程 `wait` → `domain.pause`（`driver.py:36-38`）在 owner 上循环到超时。
- `_wait_single`（`service.py:660-680`）每轮一次 store 读，固定退避 `min(0.02, remaining)`（`:680`）；`timeout_ms == 0` 立即返回 `"none"`（`:673-675`）。`_wait_many`（`:682-731`）每轮对**每个** session 各读一次（`:693`），并用 `self._wait_rotation`（`:685-688`）轮转 winner。
- 唤醒源存在：6 处 `domain.notify()`（`service.py:193,439,517,600,815,896`）。缺口不是通知，而是**没有执行者改变 run 投影**。
- `test_session_verbs.py`（786 行）对 `thread`/`Thread(`/`executor`/`queue` 零匹配；`session_thread_mismatch` 全仓库从未被断言。

### B5 store 不是快照安全的

- 状态是裸 Python 可变对象：`self.sessions = []`、`self.turns = []`（`store.py:122-127`）；行是**原地修改的 dict**（如 `:741-743` 同时改 `user_turn_no`/`session_revision`/`updated_at`；`:706`/`:709`/`:721` 直接重绑定列表）。
- `get()` 返回**活行对象**（`:321-322`）；`wire.snapshot` 构造新 dict，但 `interaction`/`pending_steer` 是**活子对象别名**（`wire.py:361-362`）。
- `flush()` 直接序列化活列表（`:308-313`）。
- 结论：仅去掉 owner 检查而仍持 `RLock` 不会看到撕裂写，但调用方一旦把返回 dict 或子对象带出临界区，仍会观察到后续变更。任何「放宽读检查」方案必须同时解决快照语义。

### B6 线程原语先例

- `v24/host/worker.py` 与 `v24/ui/control.py` **完全无线程原语**。
- 唯一跨线程机制在 `v24/ui/app.py`：`ThreadPoolExecutor(max_workers=1, thread_name_prefix="v24-ui")`（`:721`），producer→consumer 用 `loop.call_soon_threadsafe(...queue.put_nowait, event)`（`:730`）投递到 per-session `asyncio.Queue`（`:710`），consumer `await session.queue.get()`（`:821`），hub 以 `await asyncio.wait_for(_DISPATCH.get(), timeout=0.15)`（`:742`）节奏化。owner 守卫在 `app.py:204-206`（`runtime_thread_mismatch`），`check_thread()` 在 `:295,345,447,505,675,684`。
- 即：UI 已经确立「一个线程拥有 runtime」的先例；M4 复用这个形状，不发明新原语。

### B7 M4 gate 有两个互相冲突的定义

- `v24/ui/run_m4_checks.py` 只跑 **16 条**：`ui`→`test_ui_gate.py`(:31)；13 条 `s13`（`:20-21,:32`）；`backend`→`test_backend_regressions.py`、`artifacts`→`test_artifact_regressions.py`（`:33-34`）。exit 0 要求 16 条全 0 **且**日志无 `[SKIP]`（`:67-71`）。`--only` 只接受 `ui|s13|backend|artifacts`（`:27`）。
- 它**不含** `test_audit_m5.py`、`test_session_verbs.py`、`test_session_backend.py`。
- 计划里有**两处**互相不一致的 M4 gate 清单：S0-M4 正文 `:306-314`（5 条，含 `test_audit_m5.py`）；§6「M4 追加」`:523-534`（8 条，含 `test_audit_m5.py`、`s10/test_g9.py`、`s11/test_g10.py`、`s12/test_g11.py`、`dp4/dp5/dp6`）。计划全文从未提到 `run_m4_checks.py`。

### B8 M5 审计是 pre-commit 快照合同

- `audit_m5.py:1-14` 自述：只做 pre-commit 完整性/身份认证；里程碑提交后 tracked/untracked inventory 变化，「a committed tree is expected to fail the snapshot integrity checks and must not be used as acceptance evidence」。
- `test_audit_m5.py` 进程内 patch `sys.argv` 调 `audit_m5.main()`（`:26-30`），期望**内部 exit 3**（`:719`），并要求 `milestone_acceptance is False`、`checks_passed is True`（`:728`）、`abandoned_evidence` 恰为两条历史 proof（`:733-738`）、`blockers ⊆ optional_blockers`（`:740-742`）。
- 退出码：缺 `current-sources.json` → 1（`:809-811`）；输出已存在 → 1（`:1048-1049`）；有 error → 1（`:1050-1053`）；`--completion` 全清 → 0（`:1054-1057`）；`--snapshot` 一致 → **3**（`:1058-1061`）。
- 哈希固定：`RETAINED_MANIFEST_SHA256`（`audit_m5.py:26`，校验于 `:875`）；`HISTORICAL_TEST_SHA256`（`:27`）**固定的是 `v24/ui/test_real_entry.py` 的历史记录值**，校验于 `:903` 对 `summary['source_sha256']` 读取——它校验历史证据未被改动，**不校验当前工作树里该文件的哈希**。因此按本计划扩充 `test_real_entry.py` 不会打破它。
- `resume-baseline.json` **没有** in-code hash（`:25,:397,:872` 是活基线）；其 SHA256 `31622c4d…` 只记录在 `docs/reviews/v24-ui-m5-incomplete-checkpoint-2026-11-03.md:52`。
- 白名单 `CURRENT_SOURCES`（`audit_m5.py:55-61`）**包含 `v24/ui/test_audit_m5.py` 自身**，且完全不含 `v24/session/**` 与 `v24/ui/session_backend.py`。
- 先例：`docs/reviews/v24-ui-m4-review-fixes-2026-11-03.md:7,:233,:399` 明确区分 pre/post-commit 并说明「deliberately fails after the later local repair commit」。**独立基线文件**先例是 `v24/ui/audit_m4_repair.py` + `--baseline`（`:7,:26,:71`）。

### B9 冻结边界的实际范围

- 12 个 SQL 文件在三处同源哈希固定：`v24/cordis/dp4/test_closeout.py:35-48`、`dp5/test_boundaries.py:48-59`、`dp6/test_boundaries.py:56-70`。
- 另对冻结提交 `57e2c1e` 字节锁 `v24/load.py`、`v24/sql`、`v24/s1..s12`（`dp5:549-559`、`dp6:817-877`）。
- **`v24/host/**`、`v24/session/**`、`v24/ui/**` 不在字节锁内**，因此 worker 拆分与 session 代码可改；SQL 与 s1–s12 不可改。
- bump 流程见 `docs/designs/v24-session-control-design-verified-2026-11-05.md:777,:855`；六路径例外机制见 `dp5/test_boundaries.py:517-546`。

### B10 已确认的缺陷与卫生问题

- **`WireError` 裸名**：`service.py:54,57,66,78,80,85,100` 用裸名，模块只 `from . import wire`（`:8-13`）。已复现 `NameError`；`backend.poll` 返回错误信封时 poll/wait 抛异常而非返回 `not_found_or_denied`。
- **generation 被适配器丢弃**：`service.py` 校验 `expected_generation` 后传给 backend，`AgentRuntimeBackend.steer`(:92-95)/`.respond`(:105-110) 收下但不传；`AgentRuntime.steer/respond/cancel` 在 RPC 前用 `_generation(run_id)` 重读（`control.py:221-225`）。
- **`store_generation` 在全仓库不存在**；最近似的单调计数器是 `session_revision`（`store.py:517,476,639,684`，镜像到 `wire.py:333`）。决策记录里的该名称需更正。
- **`steer(wait=true)` 改写已存 receipt（新发现）**：`_steer_locked` 返回 `holder["envelope"]`，与 store 保存的 `receipt["original_envelope"]` 是同一对象；`steer()` 随后在该对象上写 `wake`/`snapshot`/`cursor`。于是内存 receipt 被改、下次 `flush()` 落盘、重放返回等待数据。`start` 有同样的别名，只是当前无人改写。
- **`start` 内联跑 worker（新发现）**：`AgentRuntimeBackend.start` → `install_tools` → `worker.run_once(scope)`（最多 64 次，`control.py:113`）。新会话的 `start` 可能落在另一个 scope 的 model dispatch 执行期间。
- **tool/resource handler 未必不碰 DB（新发现）**：`PluginDispatcher` 用 `self.db` 构造（`control.py:41-63`）。只有 `model_call` 默认可安全外移。
- 工作树 `.gitignore` 把 `prompt-exports/` 改成注释，暴露 20 GB / 约 375,186 个文件；`AGENTS.md:81,:84` 明令忽略且不提交。`uv.lock` 曾被调查副作用改写并已恢复，**不是既有阻塞**。

### B11 两处对上一版叙述的更正

- **`wait` 「总是超时」的机制**：正确说法是「没有 worker round 运行，`wire.wake_reason` 因此看不到变化」。现有 20 ms 重读已经能吸收丢通知，所以「通知缺失」不是主因。
- **`poll` 与 `wait_check` 不对称（关键）**：`v24.poll(p_run_id, p_after_revision)` 的事件列表是 `WHERE entity_type='run' AND entity_id=p_run_id ORDER BY seq LIMIT 64`，**不按 `p_after_revision` 过滤**（`v24/sql/47_verbs.sql:52-60`）；`p_after_revision` 只影响 `changed`。而 `v24.wait_check(p_run_id, p_registration_generation, p_epoch, p_after_event_seq)` 有 `AND seq > p_after_event_seq`（`47_verbs.sql:117-125`）。两者都已 `GRANT EXECUTE`（`50_permissions.sql:34`），但 `v24/host/db.py` 与 `v24/ui/control.py` **都没有暴露 `wait_check`**。
  后果：一旦某个 run 累积超过 64 条事件，`include_events=true` 的连续 `wait` 就会**永远只看到最早的 64 条**，cursor 卡在 64 不再前进，且不报错——静默截断。M4 之前 `wait` 从不唤醒，该缺陷不可达；M4 让它可达。
- **`_wait_response` 在任意 `epoch` 上把 `event_seq` 归零**：`service.py:637-638` 对 `reason == "epoch"` 无条件重建 `wire.snapshot(..., event_seq=0)`。而 `wire.wake_reason` 的 `epoch` 分支（`wire.py:283-287`）**同时覆盖 `registration_generation` 变化与 `epoch_no`/`driving_generation` 变化**。后两者是正常的代际推进（例如一次 steer 提升 `driving_generation`），把它们当成重建会要求客户端**从事件 0 重新回放**。正确规则：只在 `registration_stale` 恢复时归零；普通代际变化保留本页实际返回的事件计数。这是 M4 必须修的缺陷，因为 driver 生效后代际变化会变得常见。
- **内核的 `wake` 不能当会话级判决**：`wait_check` 自己算了一个 `wake`，语义与 API 不同（无 `run_started`；`interaction` 只要非空就报；`epoch` 只看 `epoch_no` 而忽略 `driving_generation`）。会话层必须继续用 `wire.wake_reason`（含 interaction 身份比对与 `run_started` 优先级）。

---

## 2. 当前状态分析（对 Background 的增量）

B1–B11 继续作为证据库。本节只列会改变设计的事实。

### 2.1 修正

| 编号 | 修正 |
|---|---|
| C1 | **owner 串行化后，generation 的 TOCTOU 不是进程内竞态。** service 预检与 backend RPC 在同一 owner 作业内，driver finish 也是 owner 作业，二者无法交错。残余窗口只来自**进程外** writer（内核接受任意 principal session 的 RPC，`47_verbs.sql:35-224`）。仍然必须下传 generation，因为要让**内核的 CAS** 而不是重读值成为实际执行者。 |
| C2 | **`audit_m5.main()` 的 `len(m4)==16` 读的是历史 `manifests['checkpoint_m4']`，不是当前 runner 输出**（`audit_m5.py:943` 附近）。扩充 `run_m4_checks.py` 不改这个数，除非有人重建 checkpoint manifest——本计划禁止。 |
| C3 | **`test_audit_m5.py` 在任何晚于 `a6ba596` 的树上都不可能「保持绿」**：它要求内部 snapshot exit 3（`:719-721`），而 snapshot 在每棵已提交树上都报漂移（`audit_m5.py:1-12,:880-908`）。因此「重新归类」只有两种自洽做法：把它移出必跑清单并另加 read-only 证据保全检查，或改写它本身使其容忍已知漂移。 |
| C4 | **real CLI 非回归是两条断言，不是一条**：无 flag → `not_requested`，exit 0；`--real-provider-smoke` 无 key → `credentials_absent`，exit 2（`AGENTS.md:81` 条目 3/4）。带 flag 无 key 的 exit 2 不是回归失败。 |
| C5 | **roster 不受 `MAX_BINDINGS` 约束**：只有 `active_binding`/`active_run_id` 参与驱动，历史 binding 不被驱动；roster 规模 = 活动会话数。 |
| C6 | 见 B10「steer 改写已存 receipt」。这是 M4 必须修的缺陷，因为 driver 生效后跨线程返回同一对象会放大它。 |
| C7 | 见 B10「`start` 内联跑 worker」。worker 需要一个显式的 in-flight 守卫。 |
| C8 | 见 B10「handler 未必不碰 DB」。tool 的 offload 必须先验证或先拆分 `plugins.py`。 |
| C9 | **更正（C-18）**：`v24/ui/test_real_entry.py` 在 `:350-353` 有**函数内 import** `audit_m5.runtime_source_hashes`，并由 `:602-610` 的 `measurement_contracts()` 执行——顶层 import 扫描漏了它。因此它**确实**依赖 `runtime_source_hashes` 的一致性，源改动后必须重跑这项相等校验。但这仍不违反历史证据 hash：`audit_m5.py:903-904` 比对的是历史 summary 里的记录值，不是当前工作树文件。
| C10 | `uv.lock` 不是阻塞项。 |

### 2.2 复用与不采用

| 资产 | 状态 | 用途 |
|---|---|---|
| `AgentRuntime.discovery/advance` | 按 run_id 寻址（`control.py:180-202`） | driver 观察任意 run；**从不读写 `_active_run`** |
| `HostWorker.run_once` | 线性、每轮最多一个 effect | 变成 `prepare(offload=()) + execute(inline) + finish` 的同步包装，行为等价 |
| `_claim_and_execute` → `_execute_*` | 已有切缝（`worker.py:891-960`） | 在每个 `_execute_*` 的外部调用处切断 |
| `crash_after ∈ {prepared,started,finished}` | journal 边界（`worker.py:86-96`） | prepared/started 留在 prepare，finished 留在 finish；直接服务恢复测试 |
| `run_scopes_until_idle` + G11 | 同步、内联 IO（`worker.py:122-190`） | **不直接复用**；G11 仍是 worker 自身的合同。driver 只借用其 UUID 排序规则（`_fair_roster`） |
| journal 三个恢复索引 | `journal.py` `prepared_without_dispatch`/`pending_settlements`/`unfinished_dispatches` | 启动 roster 播种与每轮维护 |
| app executor + `call_soon_threadsafe` | `app.py:717-765` | driver owner executor；hosted 模式跑在 `v24-ui` executor 上 |
| `SessionSerialDomain` | `driver.py:13-41` | 保留；driver 模式下退化为短临界区，`pause()` 不再用于 wait |
| `_replay` 的 deepcopy | `service.py:115-128` | 把该模式扩展到 store 写入侧（C6） |

---

## 3. 决策

### D1 `wait` 的执行位置 ✅ Oracle 一致裁定

**选项**：(a) owner 持有 waiter 表、调用方在 owner 外等待；(b) 调用方在 owner 消息队列上轮询快照；(c) 放宽读路径的 owner 检查。

**裁定：a。** 两路一致。理由：c 在当前实现下不安全（`get()` 返回活行、`snapshot` 别名嵌套对象、`wait_response` 用活 `state['session']` 重建），而且会把 DB 读带到非 owner；b 需要第二套队列且无先例；a 直接对应已采纳规则「调用方 wait 线程……不占 owner」（`decision-record:33`、`design:376-384`）。

**具体化（两轮 Oracle 已确认该合并，并追加四条要求）：**
- 唤醒判定**在 owner 上**、对**新鲜投影**求值；调用方只在 `Event` 上等待。
- **不保留 20 ms 的 owner 轮询**。owner 侧改为两个触发点：每次状态变更作业之后，以及每 `waiter_sweep_s = 0.25` 的一次扫描（丢通知兜底）。
- **按 run 去重**：每次扫描与每次提交后解析，对每个不同的 `run_id` 至多读一次投影，共享给该 run 上的所有 waiter；post-tick 解析复用 `observe(run_id)` 已取回的投影，不二次读。没有这条，256 个 waiter × 每 0.25 s 一次读 ≈ 1000 次 owner DB 读/秒，正好复现该合并想消除的问题。
- **去重键对投影与事件页不同**：投影按 `run_id` 去重（与 cursor 无关，可共享）；而 `wait_check` 的**事件页是 cursor-参数化的**，键必须是 `(run_id, registration_generation, after_event_seq)`——同一 run 上两个不同 cursor 的 waiter 需求不同页，**不能**共用同一页结果。把二者当成同一个键会把 A 的 cursor 推进到 B 的位置，或让 A 永久漏掉 65–128 区间。
- **脏集定向**：提交后解析只评估 `session_ids` 与 `mark_dirty` 脏集相交的 waiter；只有 0.25 s 扫描评估全部。
- **sweep 必须读新鲜投影**，不能只看脏标记或 `_status_cache`，否则漏掉进程外 writer 与丢通知。
- 登记与首次判定在**同一个 owner 作业**内完成，消除「先读后登记」窗口。
- 调用方以自己的 `Event` 等待**剩余全部 deadline**（不切片提交读）；丢通知的代价上限是一次 sweep。**0.25 s 是目标扫描间隔，不是响应上界**：owner 负载与 DB 读时长会叠加。相对 20 ms 轮询，检测变慢是延迟代价，不是正确性损失。
- **恰好发布一次**：先把 detached 响应写入 `handle.result`，再 `set()` Event；deadline 回调若发现结果已发布，返回已发布值，**不得**用 `timeout` 覆盖。
- **无需调用方配合即可回收**：owner 扫描负责过期清理；取消、停止、失败同样移除 waiter 并 signal Event。
- **`WaiterHandle` 不受 `driver.call()` 的 deepcopy 约束**（它含 `Event` 等同步原语）；内部登记走句柄交接，公开响应信封仍然复制。
- 调用方在 owner 上、且 `timeout_ms > 0` 时 → `RuntimeError("wait_on_owner")`。这是编程错误，UI 必须用 `poll` + `on_state`。
- waiter 上限 `max_waiters`（默认 256，可配 1..1024）；超限返回 `session_busy`（可重试），**不淘汰**既有 waiter。该数值是 API 参数，需 API owner 签字，不是架构常数。
- **driver 转入 `FAILED` 必须解析全部 waiter**（错误码 `provider_unavailable`，`api:366,:765` 已存在的码），否则 waiter 会一直阻塞到自己的 deadline。
- **hosted 模式没有 pacer**：sweep 由 `tick()` 在距上次 sweep ≥0.25 s 时触发。

### D2 provider 并发形状 ✅ Oracle 一致裁定

**选项**：(a) 拆 `HostWorker` 为 prepare/execute/finish；(b) exec 线程用第二个 `HostDB`；(c) 维持单线程。

**裁定：a。** 两路一致。

**对 b 的否决**：第二条 `HostDB` 并不自动产生并发执行；它仍需要全局调度、journal 围栏与恢复协调，最终仍要建立本计划的单执行槽，因此没有收益，还会让两个 `run_once` 在同一 journal 上跑 `_reconcile`/`_recover`/`_discover`，破坏「单写者 + 每进程至多一个 in-flight effect」（`worker.py:1-14`、`journal.py:1-15`）。

**对 c 的否决**：直接不满足 1 秒控制验收。

**由此产生的两个显式裁定（需协调者签字）：**
1. **§5.3 重新解释。**「不改 worker 的 run/effect 结算」= **不改变结算与 journal 语义**，不是禁止编辑 `worker.py`。`run_once` 必须行为等价，由 s10–s12 加一个新的等价性测试证明。原计划 §5.3 正文不改，在 M4 节与决策记录追加该解释。
2. **进程不变量重述。** 原文「one process, at most one in-flight effect」改为「**至多一个已 offload 的 dispatch 在飞**；其在飞期间，owner 只可为**其他** scope 内联执行 host 类 effect」。这条改写在 `worker.py` docstring 内，是合同变更，需签字。它是 C7（`start` 在别人 dispatch 期间发生）的解法。

### D3 M4 gate 权威与历史 M5 审计 ✅ Oracle 一致裁定；机制由 D6 = A 定稿

**裁定（方向）**：`run_m4_checks.py` 成为唯一权威 runner 并纳入 Cordis 三门；`test_audit_m5.py` 退出必跑清单；**不修改历史基线、`resume-baseline.json`、`wi3-retained-manifest.json`、abandonment 记录**；不新建 M5 基线（那会扩大成新的 M5 审计授权，超出 M4）；历史 `len(m4)==16` 仍校验历史 receipt 文件，当前 runner 的 receipt 使用独立目录与格式标识，绝不覆盖 `checkpoint_m4`。

这是**验收范围调整**，不是代码修复；必须由协调者记录认可，且不能描述为「历史快照重新通过」，也不表示 M5 已完成。

**机制分歧 → D6。**

### D4 `v24/ui/real.py` 启动恢复 ✅ Oracle 一致裁定

**裁定：不纳入。** `real()` 自己构造并驱动 `AgentRuntime`（`v24/ui/real.py:431,:464,:531`），其合同是受控 smoke（`AGENTS.md:81`）。M4 只在 runner 里加两条非回归断言（C4）。不新增通用 CLI，不给 `real.py` 加 `SessionService` 路径。

### D5 `V24_SESSION_API` ✅ Oracle 一致裁定

**裁定：本 M4 默认 OFF。**

- 未设置或 `"0"` → legacy；`"1"` → SessionService 路径；其他值 → 启动失败 `invalid_session_api`（加入 `_submit` 的启动错误码集合）。
- 在 Backend 组合根构造时**读取一次**（env 逐命令检查是缺陷）；运行中不可切换。
- OFF 时**不 import** `v24.session.driver`、`v24.ui.session_backend`、`v24.ui.session_app`（C-21；镜像 `app.py:145-150` 的懒加载 real 分支）。保留 `v24.ui.sessions` 的兼容导入（它只是重导出已用的 store），它不是 ON 专属适配器。
- 两条路径都读 v2；关掉开关**不是**回滚，回滚是 `v24/session/rollback.py`。
- **OFF 路径通过不能替代 ON 路径验收。** runner 会剥离所有 `V24_*` 变量（`run_m4_checks.py:47-52`），所以 16 条既有检查自动走 OFF；ON 必须由 `test_session_api.py` 单独断言。

### D6 历史 M5 的保全机制 ✅ 裁定 **A**

**选项**：
- **A**：新增只读 `v24/ui/test_m5_evidence_preserved.py`，只校验证据哈希与「审计脚本未被修改」；`audit_m5.py`、`test_audit_m5.py` 零改动，后者文档化为只能在原 pre-commit 环境运行。
- **B**：改写 `test_audit_m5.py`，使其容忍七类已知身份漂移，用合成 fixture 保留 auditor 合同断言，另加 `--historical-snapshot` 模式。

**裁定：A。** 两路一致，均为 High confidence。

**理由：** `test_audit_m5.py` 是 pre-commit 合同的唯一可执行陈述，而且**它本身就是 `CURRENT_SOURCES` 的成员**（`audit_m5.py:55-61`）——改写它就破坏了它所要认证的身份。B 的合成 fixture 必须 mock `audit_m5.git()` 与 manifests，那是在测试 mock 而不是合同。

**A 所说的缺口比表面更小：**「审计器永远不会接受一棵漂移的树」是**结构性成立**的——`refs_changed_since_resume` 检查加上 `accepted = completion and not errors and not blockers`，使错误路径始终产出 `milestone_acceptance: False`（`audit_m5.py:860-870`）。A 可以直接断言这个性质，而不需要修改任何一个脚本。

**`test_m5_evidence_preserved.py` 的约束**

| 方面 | 要求 |
|---|---|
| 依赖 | 只用标准库；**不 import `audit_m5`**，用 `ast` 读取它的常量，避免自指 |
| `resume-baseline.json` | 比对**完整** SHA256，从 `docs/reviews/v24-ui-m5-incomplete-checkpoint-2026-11-03.md:52` 抄录；不得只写 `31622c4d…` 前缀 |
| `wi3-retained-manifest.json` | 必须等于 `1d6f4b33…66386c6`，且从 `audit_m5.py` 用 `ast` 解出的 `RETAINED_MANIFEST_SHA256` 字面量必须等于同一值 |
| `browser_manifest_hash` | 它的期望值**不是命名常量**，而是 `audit_m5.py:968-969` 里 `check(digest(browser_manifest) == '<hex>', 'browser_manifest_hash')` 的**内联字面量**。用 `ast` 解出该调用内那个 hex 操作数（不要找 `BROWSER_MANIFEST_HASH` 赋值，也不要用 `:945`）。`RETAINED_MANIFEST_SHA256`（`:26`）是真实命名常量，无需特殊处理 |
| 审计脚本字节 | `audit_m5.py`、`test_audit_m5.py` 的 SHA256。基准来源优先级：① `prompt-exports/v24-m5-evidence/` 里保留快照的 `deliverable_sha256[path]`；② 否则取**首次纳入跟踪的提交**（`git log --diff-filter=A --format=%H -- <path>`，预期为 `da293a9`）的 blob，作为字面量并在 docstring 中引用该提交。**注意：两个脚本在 `a6ba596` 时尚未纳入跟踪**（它们属于 `NEW` 集合），`git show a6ba596:<path>` 不可能作为基准 |
| abandonment 记录 | `docs/reviews/v24-ui-m5-evidence-abandonment-2026-11-04.json` 必须存在，其两个 ID 等于用 `ast` 解出的 `ABANDONED_EVIDENCE_IDS` |
| 证据缺失 | 判 **exit 1 + `evidence_missing`，绝不 skip**（runner 把 `[SKIP]` 当失败） |
| 模式 | 只读；不在 `prompt-exports/` 下写任何东西；只读清单内的证据，**不递归扫描** |
| 可选探针 | `auditor_never_accepts_drifted_tree`：仅当 V-D6 证明 `audit_m5` 允许把 `current-sources.json`/`--output` 放在 `EVIDENCE` 之外时加入；否则省略并记入偏差台账（测试不得写入证据树） |

**验证 V-D6**：读 `audit_m5.py:800-860`，确认 `sources_path` 的解析方式。

**残余代价（已接受）**：A 不提供「auditor 在新树上仍能产出 INCOMPLETE」的持续执行覆盖；它提供的是历史证据与脚本字节的保全。若协调者要求前者，那是另一份测试合同（需授权），不是本计划的范围。

**何者可以推翻**：协调者要求 `test_audit_m5.py` 本身必须在 main 上保持绿作为治理工件。那是偏好，不是工程需要——验收安全性已由上述结构性性质覆盖。

### D7 异步 setup 的范围 ✅ 裁定 **A**（范围保守默认）

- **A（M4）**：保留同步 `start`（含 `install_tools` 内联 `run_once`），只加 worker 的 in-flight 守卫。不新增持久字段，`sessions.json` v2 形状不变。
- **B（后续）**：异步 setup 状态机（`StartPending`、短阶段 install/close、`execution_phase` 等），见 §4.10。

**裁定：A。** 两路一致（Lane 2 标为 scope call，A 为保守默认）。

**A 成立的前置条件（必须在 §4.3 写明，不是建议）**
1. **V3 静态事实已核实**：`_orphan_state`、`_reconcile`、`_expired_claims` 均已按 scope 过滤（见 §4.3）。**仅剩一项实测**：人为把在飞 effect 的 lease 改为已过期后，守卫仍必须在读取 lease 之前返回 skipped。这一项为负时 D7-A 不成立，必须上报而不是自行改采 B。
2. `install_tools` 会调 `_refresh_registry()`，在 exec 运行时于 owner 上重绑 `dispatcher.registry`。对 `model_call` 安全；**任何 tool offload 都必须在 `prepare` 内捕获已解析的 handler**，不得在 exec 线程上解析。这是不变量，不是建议。
3. `/close` 在执行槽占用时返回可重试的 `session_busy`；空闲后沿用现有同步清理，并由 V4 验证。

**对「边界延迟」的修正（重要）**：**A 不构造性地证明 1 秒上界。**`HOST_KINDS` 是分类，不是时长保证：安装可能跑多轮并调用 handler（`inspect_resource` 在 owner 上跑 resource handler，每个受 `default_lease_ms` 约束）。所以：1 秒 gate 只在 fake 里断言 `start(B)`；DB 版 `db_start_during_inflight` **只记录延迟并断言无死锁**。`start` 的真实上界是内联 host effect 之和。

**可 offload 集合仍只有 model call。** DB 依赖的 tool/resource handler 继续在 owner 上，必须明确记录该限制，**不得**把「model call 可响应」描述成「任意 tool 执行期间可响应」。

**`plugins.py` 的解析/IO 拆分从 D7 移出**，它只由 D2/V2 决定：若 V2 证明 tool handler 不碰 `self.db` 且需要 tool offload，才做；否则不做。

**何者可以推翻**：V2 为负**且**协调者要求长 `bash` 工具调用在 M4 内不阻塞控制。即便如此，回应也只是 `plugins.py` 拆分，而不是 B 的状态机。若 DB 版 barrier 延迟测试失败，M4 保持 INCOMPLETE，**不得**默默改采 B 或放宽 gate。

### D8 `wait_check` 的采纳与路径 ✅ 裁定 **B，经 `control.py`**

- **A**：只用现有 `poll`，接受「单 run 超过 64 条事件后 `include_events=true` 的 wait 永久截断」，写进 API 与 README。
- **B**：暴露 `v24.wait_check` 供 cursor 分页。

**裁定：B。** 两路一致（Lane 1 High、Lane 2 High）。这是一个**基于已采纳 API 的工程要求**，不是可选的能力提升：冻结内核已经交付并授权了带 `seq > p_after_event_seq` 分页的 `wait_check`，而 `poll` 无法交付第 65 条以后的事件；M4 一旦让 `wait` 唤醒，A 就把已承诺的 cursor 语义变成静默截断。

**实施路径：经 `AgentRuntime._rpc`，不经 `v24/host/db.py`。**

理由：`HostDB` 有封闭的函数白名单（`_READS` `db.py:30`、`_READ_ARGS` `:41`、`_ALLOWED_SQL_FUNCTIONS` `:52`），且 `v24/s12/test_g11.py:184 static_guards()`（在 `:1009` 运行）对 host 代码做静态 AST 断言。而 `AgentRuntime` **本来就用 `_rpc` 直接发动词 RPC**（`control.py:167-225` 的 `start`/`poll`/`cancel`/`steer`/`respond` 都是 `SELECT v24.<verb>(...)`）。走同一路径与现有形状一致，且零白名单风险。

**因此 `v24/host/db.py` 保持逐字节不变**，§5、W2、§7.4 里对它的修改全部撤回。

**绑定规格**

| 层 | 要求 |
|---|---|
| `AgentRuntime.wait_check(run_id, registration_generation, epoch_no, after_event_seq) -> dict` | `_rpc("SELECT v24.wait_check(%s,%s,%s,%s)", ...)`，走 control 连接、与 `run_state` 同一 principal，因此授权与 `poll` 完全一致；同步、owner-only；可返回内核错误信封 |
| `AgentRuntimeBackend.wait_check(...)` | 透传信封；把 `error.code == "registration_stale"` 映射为 `{"stale": True, "run": <新鲜 poll 投影>, "events": []}`——**`run` 必须是 run 对象本身**，不能把整个 poll 信封塞进 `run`；`not_found_or_denied` 原样透传 |
| `SessionService` | **只用 `run` 与 `events`**；**忽略内核的 `wake` 字段**——它的语义与 API 不同（无 `run_started`；`interaction` 只要非空就报；`epoch` 只看 `epoch_no` 而忽略 `driving_generation`）——继续用 `wire.wake_reason` 自行计算 |
| `poll` | **不变**：保留 first-64 前缀，`p_after_revision` 仍然只影响 `changed`。`poll` 产出的 cursor（`event_seq` ≤ 前缀最大 seq）是合法的 `after_event_seq`，因为二者共用 `v24.events.seq` 域 |
| fake 路径 | `FakeBackend` 增加真正的后缀过滤与 64 条分页，使 `wait_more_than_64_events` 能在 headless 下跑 |

**验证 V-D8**（两项，失败即停下上报，**不得回退去改 `db.py`**）
1. 确认 `50_permissions.sql:34` 把 `wait_check` 授权给 control DSN 登录的那个角色（与 `poll` 相同）。
2. grep `v24/s12/test_g11.py:static_guards` 与 s13 wiring 测试，确认没有对 `AgentRuntime` 方法集或 `control.py` 的 SQL 字符串做断言。

**何者可以推翻**：V-D8 证明 control 角色无法执行 `wait_check`。那时只能改冻结的 `50_permissions.sql`，因此 A 成为唯一的 S0 选择，64 事件上限必须写进文档。

---

## 4. 设计

### 4.1 对象所有权与构造顺序

| 上下文 | 独占对象与允许操作 |
|---|---|
| 调用方线程 / async adapter | 提交请求；持有返回副本；在 `Event` 上等待。**不访问 store/runtime/DB** |
| `session-owner` | `SessionStore`、`AgentRuntimeBackend`、`AgentRuntime`、两条 DB 连接、journal、plugin registry、`discoveries`、roster、waiter 表；执行控制、prepare、finish、恢复 |
| `session-exec` | 一个已分离的执行任务；**只做** provider/tool/resource 外部 IO；**不访问** store、DB、journal、可变 registry |
| legacy UI executor（OFF） | 继续拥有原 runtime |
| legacy UI executor（ON） | 只拥有 UI attachment、呈现状态和 `SessionService` 门面 |

`SessionSerialDomain` 保持现状：`enter()` 只由 owner 调用；`pause()` 不再用于占用 owner 的 wait 循环。

**构造顺序是硬约束**，因为 `SessionStore` 在构造时捕获 owner 线程（`store.py:117-118`），而 `HostDB` 连接也没有跨线程保护（B3）。因此：

- 保留 `SessionService(store, backend, *, principal_id="local", driver=None)` 供现有 owner 内同步测试与兼容调用；该模式不启动线程、不承诺自行推进。
- 新增顶层工厂 `SessionService.open(data_dir, backend_factory, *, principal_id="local", lock_fd=None) -> SessionService`，按序在**新 owner 线程**上完成：进程锁（仅当 `lock_fd is None` 时自己取）→ 构造并 `load()` store → 调用 `backend_factory`（它创建 runtime、打开 DB 与 journal）→ 构造 `SessionService(driver=…)` → `recover()` → 播种 journal debt → 启用 roster。
- **`flock` 的所有权在组合根，不在 driver。** `v24/ui/app.py:162` 的 `Backend.__init__` 已经 `acquire_lock(data_dir)`；`flock(LOCK_EX|LOCK_NB)` 按**打开文件描述**生效，同一进程里第二个 `open()`+`flock` 依旧会 `EWOULDBLOCK`。因此 hosted 模式必须把**已持有的** `lock_fd` 传给 `open()`，既不重复获取也不释放；只有 headless（或测试）在 `lock_fd is None` 时自己取并自己释放。`driver.stop()` 只释放自己取的那一个。
- 由此：headless 服务与 Chainlit UI 不可能同时打开同一 `data_dir`（第二个 `flock` 失败 → `env_locked`，不建 DB、不建 journal）；`rollback.py` 在两者任一运行时同样拿不到锁 → `service_running`。这与 §4.9 是同一个不变量，不是两套机制。
- 禁止把已在其他线程构造的 store/runtime 交给 driver；禁止改写 `store.owner` 伪装转移所有权。
- 真实模式的前置检查（key → 实际 adapter → preflight → 空 scratch 校验 → 目录/锁/DB）封装为可复用函数，两个 UI 组合根共用，**不得提前创建 DB 或 journal**。

driver 的两个工厂：

| 工厂 | owner 线程 | 节奏来源 | 用途 |
|---|---|---|---|
| `SessionDriver.headless(build, ...)` | 新建 `ThreadPoolExecutor(1, "v24-session-owner")`；`build()` 在其上运行 | 自带 pacer 线程 | gate、未来的 headless 传输 |
| `SessionDriver.hosted(service, ...)` | 当前线程；断言 `service.store.owner == get_ident()` | 无 pacer，host 调 `tick()` | Chainlit（`v24-ui` executor） |

两种模式下 exec 都是 `ThreadPoolExecutor(1, "v24-session-exec")`，由 driver 拥有。

### 4.2 `SessionDriver`

位置 `v24/session/driver.py`，与保留的 `SessionSerialDomain` 同模块；只 import 标准库与 `v24.session.*`。

**拥有**：命令队列与每调用一个 `concurrent.futures.Future`；单 owner 线程；单 exec executor；一个执行槽（任务标识、scope、effect、claim、driver epoch、完成 Future）；scope RR 游标；waiter 表与 winner rotation；停止 `Event`；`_wake` 事件；`_completed` 结果槽（由 `_slot_lock` 保护，仅在槽交换时持有，**绝不跨 IO**）；`_observation_cache: dict[run_id, tuple[str,int]]`；`_faulted: dict[scope_id, (code, until_monotonic)]`。

**状态闭集**：`NEW → STARTING → RUNNING → STOPPING → STOPPED`，任一运行错误 → `FAILED`；失败后不得重新准入。`start()` 在 STARTING/RUNNING 再调用抛 `driver_already_running`（**不**声称同时是幂等成功）；停止后的实例不能重启，需重建 service。

**接口**

| 成员 | 线程 | 行为 |
|---|---|---|
| `on_owner() -> bool` | 任意 | 线程身份检查 |
| `call(fn, *a, **kw)` | 任意 | 在 owner 上 → 直接调用；否则 → **向命令队列投递 `(fn, args, Future)`**，owner 循环在控制段处理它，结果经 Future 回传；成功返回 `deepcopy(result)`，异常在调用方重抛。`STOPPING/STOPPED/FAILED` → `RuntimeError("driver_stopped"/"driver_failed")` |
| `submit(...)` | 任意 | 入队前复制请求参数（避免调用方入队后改 payload） |
| `tick() -> TickReport` | owner | 一个短阶段 |
| `mark_dirty(session_id)` | owner | service 每次提交后调用 |
| `register_waiter(...)` / `cancel_waiter(handle)` | 经 `call` | §4.5 |
| `stop(timeout_s=5.0)` | 任意 | §4.2 停止 |

`TickReport`：`action ∈ {"finish","step","idle","faulted"}`、`scope_id`、`progress`、`dispatched`、`observed: tuple[run_id,...]`。

**每轮先处理完成通知，再最多处理 8 条控制命令，再执行一个短调度阶段**——持续控制流不能无限推迟恢复，持续 roster 也不能独占命令通道。

**调度器必须是 owner 循环，不是 `ThreadPoolExecutor` 的任务流（C-6）。** 若 `call()` 与 `tick()` 各自 `submit` 到同一个单线程 executor，它们是两个独立 FIFO：既无处实施「最多 8 条命令」，也无法阻止已排队的命令把 tick 推到任意晚。因此 owner 线程上只跑**一个**显式循环：完成 → ≤8 条命令 → 一个阶段 → 重新评估。executor 仅用于承载这个循环（hosted 模式根本没有它，hosted 的 `tick()` 在 UI 线程上跑同一段排空逻辑）。

**Future 取消规则**：投递后、执行前取消 → 跳过该命令；已写入 durable intent 后取消 → **不回滚**，重放靠 receipt 查找，不是靠撤销。

**`tick()` 的一个短阶段**（owner）：
1. 若 `_completed` 有结果 → `backend.complete(scope, token, outcome)` → 清 `_inflight` → 观察该 scope 的 run → 返回。
2. 否则若 `_inflight` 已设 → 不 step，跳到 4。
3. 否则按 roster 取 `_rr_cursor` 之后的下一 scope，`backend.step(scope)`；若返回 dispatch → `_inflight = (scope, token, exec.submit(dispatch))`，完成回调在 `_slot_lock` 下换槽后 `_wake.set()`。无论是否 dispatch 都观察该 scope 的 run。
4. `resolve_waiters()`。
5. 对每个 `revision` 变化的 run 更新 `_observation_cache`（至少 `(status, revision)` 或 detached 投影）、`mark_dirty` 其 session、调 `on_state(session_id, projection)` / `on_effect(session_id, effect)`。回调跑在 owner 上且**必须不阻塞**；UI 传 `emit`，它本身线程安全（`app.py:727-730`）。

**Roster**（每 tick 在 owner 上从 store 重建）：
- 纳入：`state == "active"`、有 `active_binding.scope_id`、且有 `active_run_id` 且其缓存状态为 `running` 或尚未观察。
- 排除：`waiting`、终态、`blocked_unknown`、`closed`、以及处于 `_faulted` 退避中的 scope。
- **维护资格 ≠ 执行资格**（C-3）：
  - **执行资格**：只有 `running` 的 run 可以 discover/claim **新的** effect。
  - **维护资格**：`waiting`、终态、`blocked_unknown` 的 scope **可以**进入 roster 去 reconcile/settle/recover **已有** journal 债，但必须禁止派发新的 model/tool 工作（包括恢复 prepared 工作）。
- **债不因「访问过一次」而消除**：一个 scope 留在维护 roster 直到对应 journal 索引真的清空（`pending_settlements()` 空、无 unfinished dispatch、无 prepared-without-dispatch）。否则一次瞬时结算失败（`_settle()` 在 DB 错误时故意不写 `settlement_committed` 并返回 false，`worker.py:1282-1288`）会因终态被排除而**渡到下次进程重启**。
- 把 `RoundStats` 的 `pending_work` / `recovery_has_more` 带进调度决策，而不是丢掉；允许有界的债缓存（不需每 tick 全量扫描）。
- 按 `scope_id` 去重；每个条目映射到该 scope 上所有 `(session_id, run_id)`，一次 step 后全部观察。
- 排序：scope UUID 文本序，镜像 `_fair_roster`。
- **公平性上界**：exec 空闲时，每个可驱动 scope 至少每 `len(roster)` 个 tick 被 step 一次；exec 忙时按 D2 不 step 其他 scope，只在 dispatch 边界按 RR 顺序派发。
- 旧 `detach` 清空活动字段时，扫描该 session 至多 200 条 retained bindings 找到唯一活动 run；同一 session 多活动 run → 冻结该 session 控制并报不变量错误，**不自动选取**；同一 run 被多个 session 绑定 → 拒绝自动接管，保留只读诊断；不同 run 共享 scope → 去重为一个调度项并在一次阶段后更新所有相关 run。

**不用 `run_scopes_until_idle` 的理由**：它内联跑 IO、循环到 idle 而非一个阶段、且重入即抛。G11 仍是 worker 自身的合同；driver 只借用其排序规则。

**节奏**：headless 由 pacer 线程 `_wake.wait(interval)` → clear → 若无在途 tick 则提交 `tick`；同一时刻至多一个 tick 排队，因此 FIFO 命令最多被推迟一个阶段；有进展时 interval 为 0，否则为 `tick_interval_s`。hosted 由 UI hub 的 0.15 s 节奏驱动（`app.py:742-765`）。

**失败处理**

| 失败 | 响应 |
|---|---|
| `step`/`observe` 抛 `HostDBError` 或未预期异常 | `_faulted[scope] = (code, now + 1s)`，指数退避至 30 s 上限；日志只记安全码；driver 继续运行 |
| `complete` 抛 `HostCrash`/`JournalCorrupt`/`HostContractError`/`HostDBError` | `state = FAILED`；停 pacer；之后每次 `call` 抛 `driver_failed`，service 映射为 `provider_unavailable`；持久状态留给重启恢复 |
| **`HostCrash` 从 `step`（即 `prepare`）抛出** | 致命，**不进 `_faulted`** |
| 其余非 `HostCrash` 异常（`HostContractError`、`JournalCorrupt`） | 致命：合同或 journal 损坏，不是瞬时抖动 |
| exec 抛异常 | 捕获进 `DispatchOutcome.error`，**绝不在 exec 线程上抛出** |

**停止 `stop()`——两条互斥分支（C-8）**

- **已静止（quiesced）**：不再有新 prepare；在途 outcome 在 owner 上恰好 finish 一次；`store.flush()` 成功；`backend.close()`；释放**自己取的**锁（hosted 不释放）；关闭两个 executor；`STOPPED`。
- **超时/失败**：准入保持关闭；**不** close backend、**不** 释放锁、**不** 执行 rollback（因为 finish 仍可能完成）；在途仍留有 `dispatch_started` 而无 `dispatch_finished`，交给下次启动的 orphan/lease 规则（与崩溃同构）；抛 `driver_stop_timeout`；调用方可再次 `stop()` 继续等。

两处异常也必须写清：`flush()` 抛 → 留在非静止分支（不得假称成功）；`close()` 抛 → 不得重复解锁（`HostDB.close`/`HostJournal.close` 已幂等，仍由 driver 保证只调一次）。不使用线程强杀，不把 `Future.cancel()` 当作取消已开始的 provider IO。

**残余风险**：解释器退出会 join 池线程，挂住的 provider 调用会把退出延迟到 adapter 自己的 deadline。

### 4.3 `HostWorker` 的 prepare/execute/finish

位置 `v24/host/worker.py`；外部执行准备边界必要时延伸到 `v24/host/plugins.py`。

**新增类型（同模块）**
- `PreparedRound`：原 `RoundStats`、可选 `PendingDispatch`、owner 侧保留的 claim/effect/digest/adapter 准备信息。
| `PendingDispatch` | `effect_id`、`run_id`、`scope_id`、**`task_id`**、**`driver_epoch`**、`kind`（`model_call`/`tool_call`）、`token`、`digest`、`call`（闭包只捕获 adapter/handler 与**已分离的** input）、`context`（finish 所需私有状态：已准备请求、起始墙钟等） |
- `DispatchOutcome`：`value`、`error`、`wall_ms`，以及 **Lane 2 的三值结果语义**——「收到响应 / 已知未发送 / 发送结果不确定」三者互斥。这个三分是 `unknown` 语义的载体，不能退化成 `value|error`。

**新增成员**

| 成员 | 线程 | 行为 |
|---|---|---|
| `inflight: PendingDispatch \| None` | owner | prepare 返回 dispatch 时设置，finish 清空 |
| `prepare(scope, *, allow_dispatch=True, fair=False) -> PreparedRound` | owner | 今日 `run_once` 的前半；当被 claim 的 effect kind 允许 offload 时，在外部调用前停下并交付 dispatch |
| `finish(prepared, result) -> RoundStats` | owner | 今日外部调用之后的一切：`dispatch_finished`、interpret、`_settle`、late/generation 处理；末尾 `assert_all_idle()` |
| `run_once(scope)` | owner | 等价于 `prepare(allow_dispatch=False)` → 内联 `execute` → `finish`。**行为与今日一致** |

**每 kind 的切缝**：每个 kind 有 `_prepare_<kind>` / `_finish_<kind>`；`_execute_<kind>` 成为 `finish(prepare → call)` 的同步组合。
- **prepare**：到外部调用前最后一次 journal 追加（`dispatch_started`）为止；`prepared` 与 `started` 两个 crash 钩子留在 prepare。
- **execute**：只有外部调用。model 是 `adapter.send(prepared)`（`v24/ui/fake.py:10-13` 里 `send` 与 `interpret` 本就分离）；tool/resource 是已解析的进程/传输/资源 IO。
- **finish**：从结果开始，含 `adapter.interpret`（留在 owner）。`finished` crash 钩子留在 finish。
- 今日围绕外部调用的异常分类必须**逐分支保持**；`finish` 在同样的 `try` 结构里处理 `outcome.error`。
- 不发网络的失败分支（`adapter_absent`、preflight、`pins_unavailable`、构建期 `AdapterFailure`，`worker.py:929-960`）在 prepare 内结算并返回无 dispatch。

**任务隔离**：task 不得持有 `HostWorker`、`HostDB`、`HostJournal` 或可变 dispatcher registry；冻结 dataclass 不能替代嵌套对象隔离——输入须复制，或从 owner 向 exec 排他移交，owner 在完成前不再读这些对象。

**in-flight 守卫**

| 调用 | 在 `inflight` 已设时 |
|---|---|
| `prepare`/`run_once`，`scope == inflight.scope_id` | 返回 `RoundStats(skipped=1, idle=False)`，**零 DB、零 journal** |
| 其他 scope | discovery 过滤到 `HOST_KINDS`（`worker.py:31`），忽略 offload 请求，内联执行 host effect |
| `prepare` 被要求 offload | 抛 `HostContractError("dispatch_in_flight")` |
| `run_scopes_until_idle` | 抛 `HostContractError("dispatch_in_flight")` |
| `_orphan_state`/`_reconcile`/`_expired_claims` | 显式排除 `inflight.effect_id`（它已知存活且本进程持有）；其余 effect 的崩溃孤儿语义不变 |

守卫必须覆盖**每一条能发起 dispatch 的路径**，不只是 `_discover_ready()`：同 scope 的 `prepare`/`run_once` 必须在 `assert_all_idle()` **之前**就返回 skipped（否则无意义的连接断言会先触发）；其他 scope 的限制必须**同时**施加于已 prepared 工作的恢复（`_resume_prepared` 在 discovery 之前执行）与 fresh discovery。

**不变量：tool offload 必须捕获已解析的 handler。** `install_tools` 会调 `_refresh_registry()`，在 exec 运行时于 owner 上重绑 `dispatcher.registry`。对 `model_call` 安全；任何 tool offload 的 `PendingDispatch.call` 必须在 `prepare` 内捕获已解析的 handler，**不得在 exec 线程上解析**。

**V3 静态事实已核实（但不构成安全不变量）**：三条恢复路径确实**已按 scope 过滤**——`_orphan_state(scope)`（`worker.py:819-820`）、`_reconcile(scope)`（`:763-764`，且未 finished 的 effect 在 `:765-766` 被 `finish is None` 跳过）、`_expired_claims(scope)`（`:835-838` 用 `host_effects(scope, ...)` 在 DB 侧限定）。

**但不能把「lease 未过期」当作安全证明**：lease 在 claim 时算定（`worker.py:919-922`），没有刷新保证；一次 offload 的 provider 调用完全可以长于 lease，届时 `_orphan_state` 会把它判为 expired 并恢复为 `unknown`。因此：
- 守卫必须在**读取 lease 之前**就在同 scope 返回；
- 其他 scope 的恢复/discovery 限制不得依赖 lease 值；
- 任何 journal-wide 扫描必须显式排除活 effect ID（不依赖 scope 过滤这一实现细节）。

同 scope 的显式快路径是**正确性手段**而不是性能优化：它不能依赖「lease 一定仍有效」这个会随 provider 延迟变化的假设。验证方式：把在飞 effect 的 lease 人为改为已过期，守卫仍必须返回 skipped 且不把它恢复为 `unknown`。

**可 offload 的 kind**：默认 `("model_call",)`。`tool_call` 只有在验证 V2 证明 `PluginDispatcher.tool_handler` 在执行期不触碰 `self.db` 后才加入；若 V2 为负，tool 留在 owner 内联，**并把限制写进偏差台账**，1 秒 gate 只对 model call 断言。

**IO 与事务（Lane 2 的关键澄清）**：`assert_all_idle()` 保留在 dispatch 前与既有 owner 阶段边界；exec 从不触碰连接。IDLE 是**每次外部 IO 发起前**的条件，不是要求整个 HTTP 存续期间两条连接永远 IDLE——否则「执行期间仍能控制」本身不成立。

**兼容入口**：`run_once()` 保留签名与 `RoundStats` 行为；`run_until_idle()`、`run_scopes_until_idle()` 使用同一执行实现。已有 `_claim_and_execute`/`_execute_*` 逻辑必须迁入共同阶段，**不得留下第二份结算算法**。G11 的选择顺序、游标、统计与重入合同不变。

**开工前必须完成的验证（不能靠推断）**：
- **V1** 逐行读 `worker.py:960-1300`，定位每个 `_execute_*` 里唯一的外部调用点。
- **V2** grep `v24/host/plugins.py`，确认 `tool_handler` 可达路径是否触碰 `self.db`。
- **V3** 确认 `_orphan_state`/`_reconcile` 已按 scope 过滤（**已核实**，见 §4.3）；仍需实测人为过期 lease 下的守卫行为。

### 4.4 `SessionBackend` 协议与 `AgentRuntimeBackend`

保留现有五动词，把 duck-typing 提升为声明，并新增 driver 需要的接口：

```
recover(session, binding) -> dict | None          # 取代 getattr
rehydrate(scope_id, realm, toolset) -> None
step(scope_id) -> StepResult                      # owner；一个短阶段
complete(scope_id, token, outcome) -> StepResult  # owner；finish
observe(run_id) -> Observation                    # owner；advance + 投影，深拷贝
journal_debt_scopes() -> set[str]                 # owner；仅启动
wait_check(run_id, registration_generation, epoch_no, after_event_seq) -> dict
close() -> None
```

值类型：`StepResult(progress, dispatch, token, idle)`；`Observation(run, effects)`。

`advance`/`discovery`/worker 对象**不暴露给 service**，留在 `AgentRuntimeBackend` 内——这保持了「`v24/session` 从不 import `v24.ui`」的静态检查（`test_session_verbs.py:146-150`）。

**`AgentRuntimeBackend` 实现要点**：
- `step`：调 `runtime.worker.prepare(scope, offload_kinds=OFFLOAD)`；有 dispatch → `StepResult(dispatch=lambda: execute_dispatch(pending), token=pending)`；否则 `progress=stats.progress`。
- `complete`：先**校验 `task_id` 与 `driver_epoch`**（C-14）：不匹配当前槽的完成回调按**陈旧**忽略（重复的有效回调只消费一次），**在任何 journal 写入之前**判定；匹配则 `worker.finish(token, outcome)`。不把不匹配当作合同错误，除非是**同一** `task_id` 却参数矛盾——那是 `HostContractError`。
- `observe`：`runtime.advance(runtime.discovery(run_id))` 保留新 finalize 的记录 → `runtime.run_state(run_id)` → 深拷贝。**从不读写 `_active_run`。**
  **`observe` 必须是有界的（C-7）**：现有 `advance()` 会读完**所有**新 effect 页、再重读**所有**活动 effect（`control.py:183-201`），长历史或大活动集会把 owner 占住远超 1 s，“短阶段”名不副实。因此 session 观察路径必须自带 `max_pages` / `max_refresh` 上限，并对活动 effect 做**持久轮转**刷新（跨 tick 推进游标），不得丢 finalized 记录的 delta。需测：>1 discovery 页且 >64 个活动 effect 时，控制命令仍及时返回；且 UI 收到 effect 去重仍按 effect ID。
- `journal_debt_scopes`：三个 journal 查询结果的并集，按 `_resume_prepared` 的同一方式用 `db.host_effect(effect_id).effect.scope_id` 映射到 scope（`worker.py:703-712`）。
- **generation 下传**：`steer`/`respond`/`cancel` 都传 `expected_generation=generation`。`AgentRuntime.cancel/steer/respond` 增加 keyword-only `expected_generation=None`；为 `None` 时保留今日的 `_generation(run_id)` 重读，因此 `app.py` 的 legacy 调用点零改动。这优于从 adapter 直接发 `_rpc`（那会复制 SQL 字符串）。
- **real 模式 `respond`** 仍在任何 RPC 前返回 `waiting_unsupported`（`session_backend.py:105-110`），零 run 写。

**`SessionService` 路由**：每个公开动词（`start`、`recover`、`steer` 的加锁部分、`respond`、`cancel`、`poll`、`snapshot`）经同一个 `_owner(fn, *args)`：driver 为 `None` 或已在 owner → 直接调用；否则 `driver.call`。**driverless 模式保持今日行为**，供既有 M1–M3 用例继续跑。

**变更通知**：6 处 `self.domain.notify()` 改为 `self._changed(session_id)`，在 `domain.notify()` 之外再 `driver.mark_dirty(session_id)`（driver 存在时）。

### 4.5 `wait`、waiter 与快照

**提取纯函数**：从 `_wait_single`/`_wait_many` 抽出
`_evaluate(session_ids, base_cursors, include_events, *, rotation) -> (winner, reason, state_copy) | error`，
复用 `_read_state`、`wire.wake_reason` 与轮转逻辑，driverless 路径继续用原循环。

**driver 模式（调用方在 owner 外）**
1. `handle = driver.call(register_waiter, …)`；登记**当次**即完成首次判定（缺 cursor 时按今日规则建立高水位；`_wait_rotation` 每次请求前进一次）。
2. 已唤醒或 `timeout_ms == 0` → 直接用 `handle.result` 构造响应。
3. 否则 `handle.event.wait(remaining)`。
4. 唤醒 → 用 `handle.result` 构造响应。
5. 到 deadline → `driver.call(final_evaluate_and_unregister, handle)` 产生 `timeout` 响应，保留 `changed` 语义。

`WaiterHandle`（owner 写、调用方读，通过 `Event` 建立 happens-before）：`seq`、`session_ids`、`base_cursors`、`include_events`、`deadline`（单调时钟）、`event`、`result`、`cancelled`，以及幂等 `cancel()`（取消请求投递 owner）。predicate **只由 service 内部构造**，不得执行用户回调或任意 IO。完成时**先写结果再 set Event**。

**收尾必须幂等到句柄，而不只是「查不到就报错」**（C-13）：已发布的结果**永远**返回；deadline **不得**覆盖它；重复 `cancel`/`unregister` 返回同一结果。已完成的句柄保留到调用方确认或一个固定宽限期（0.5 s）：否则一次 sweep 可以在 `Event.wait()` 返回 False 的同时回收句柄，而调用方的最后一次 owner 调用就找不到结果。若 driver 已进入 `STOPPING`/`FAILED` 而该最后一次调用被拒，调用方**必须**能拿到已经发布的值而不是异常（先读 `handle.result`，再尝试 owner）。

**三类会话状态有不同结果（C-12）**：
| 状态 | waiter 结果 |
|---|---|
| `idle`（active 无 run）、保留的 `closed` | 立即 `terminal`（与 `run_started` 的优先级不变） |
| 已移除/未知 session | 单会话 `not_found_or_denied`；多会话写入 `errors` map |
| 等待中途被 close/remove | 同上，且**每条 close/remove 路径都必须 `mark_dirty`**，不能只依赖 0.25 s sweep |
注意现存的语义错位：`wire.public_status` 对无 run 的 active session 返回 `idle`（`wire.py:293-304`），但 `snapshot()["terminal"]` 不含 `idle`（`wire.py:337-352`）；legacy close 走 `store.remove()`（`app.py:642,:669`）会使会话变成 unknown。必须显式对齐并在测试中断言。

**快照不可变（三层，各有理由）**

| 层 | 改动 | 理由 |
|---|---|---|
| store 写侧 | `complete_start`、`complete_steer_active`、`complete_steer_run`、`complete_command`、`freeze_command`、`freeze_deferred` 存入 `copy.deepcopy(envelope)`；service 返回自己的实例 | 修 C6，对所有模式生效 |
| `wire.snapshot` | 深拷贝 `interaction`、`pending_steer`、`run_view` 的嵌套值（`result`/`interaction`/`pending_steer`/`close_intent`）与返回的 events 及 payload | backend 返回的 dict 不再别名进已存 receipt（`wire.py:361-362`） |
| `driver.call` | 返回 `deepcopy` | 跨线程隔离 |

`_read_state` 不返回活 session：只含 `wire.snapshot` 使用的 session 字段、复制后的 run、events 与 high-water；**不复制也不暴露** receipt、token hash、intent、规范化请求。复制成本是公开投影、结果与最多 64 条事件，**不为快照复制每个 session 的全部 256 条 receipt**。

**`poll` 保持原前缀合同**，不加分页参数。**`wait` 改用 `wait_check`**（经 `AgentRuntime._rpc`，不经 `v24/host/db.py`）：
- 缺 cursor 时逐页调用 `wait_check` 直到返回不足 64 条，建立当前高水位，**每页一个 owner 作业并在页间让出**；初始化不返回历史事件；初始化期间 run 或 registration 变化则重建该项基线。
- 已有 cursor 且 `include_events=false` → 不得推进 `event_seq`（保留调用方给的同一 run 事件位置）。
- 同 run 返回事件 → cursor 只前进到**实际返回的最后一条**。
- 换 run → 丢弃旧 run 的 `event_seq`。
- `registration_stale` → 重读投影，返回 `epoch`、`event_seq=0`、空 events，**不额外报 event**。
- **普通 `epoch`/generation 变化不得归零 cursor**（修 `service.py:637-638`）：**不得归零，也不得按“页长”推进**。`event_seq` 是全局 `v24.events.seq`（`47_verbs.sql:120-129`），不是计数：若上一位置为 100、本页返回的末项 seq 为 164，新位置就是 **164 而不是 100+64**。若无事件返回且无 registration 重置，保留原位置。
- **内核的 `wake` 字段一律忽略**，继续用 `wire.wake_reason` 计算。
- 优先级不变：`run_started → terminal → interaction → epoch → event → timeout → none`。
- revision-only 不唤醒；正超时返回最新快照并带 `changed=true`。
- 多会话：仅更新 winner cursor；缺项初始化，额外项忽略；按 principal 轮转 winner；保留 `all_terminal`。
- `timeout_ms == 0` 不因而不做基线建立：完成基线后若已到 deadline，立即返回 `timeout`/`none`。
- **先检 run 变化，再调 `wait_check`**：必须先用新鲜 run 元数据判断 `run_id` 是否改变，变了就直接合成 `run_started`；若反过来拿旧 cursor 的 `registration_generation` 去调新 run，会得到 `registration_stale` → 错误地报成 `epoch`，而优先级要求 `run_started`。新 run 的事件位置用**它自己**的 generation 建立。

### 4.6 启动恢复

**顺序（在 owner 上）**：store load/migration → `AgentRuntime`（DB + journal open）→ `AgentRuntimeBackend` → `SessionService(driver=…)` → `service.recover()` → `startup_debt_scopes = backend.journal_debt_scopes()` → driver 进入 `RUNNING`。driver 线程先存在，执行循环**最后**启用。

| durable 状态 | 动作 | 依据 |
|---|---|---|
| `starting` 有 intent/deferred 且无已提交 run | **先按记录的 run key 查 `host_request`**（读已存在：`v24/host/db.py:170-171`，返回 request 字节/response/effect_id，`v24/sql/49_host_reads.sql:550-579`；**不需新增 HostDB 读或改 SQL**）：命中 → 校验 request/response 身份后补完 binding 与本地 commit，**绝不再发 `v24.start`**；未命中 → 冻结 `recovery_pending` | 现有（`service.py:233-255`，仅处理 intent）需补 hit 路径 |
| 有活动 binding 且 run `running` | `recover`（rehydrate）→ 进 roster | `recover` + status cache |
| run `waiting` | rehydrate；interaction 保留；**不进 roster** | `public_status` |
| 终态 / `blocked_unknown` | 不 rehydrate 供驱动，不进 roster | 现有计数路径 |
| finished 未 settle（`pending_settlements`） | scope 强制进 roster；首个 `step` → `prepare` → `_reconcile` 重投 journal 记录的 outcome；**不重新派发**，故不会重复 final | journal + `worker.py:651-656` |
| prepared 未 started（`prepared_without_dispatch`） | 强制进 roster → `_resume_prepared`，按既有资格/token/lease 条件决定是否可发送 | `worker.py:700-720` |
| started 未 finished（`unfinished_dispatches`） | 强制进 roster → `_orphan_state`：仍 leased → skip（留在 roster）；expired → 恢复为 `unknown`，**绝不重发** | `worker.py:672-681` |
| binding/profile 不匹配 | replay-only；控制返回 `catalog_changed`，不自动换 workspace/toolset | — |

`recover()` 同时从它已读的投影播种 `_observation_cache`。恢复必须同时处理 `intent` 与 `deferred` **两种**未完成状态，**不能只检查 `phase=="intent"`**。

**四个必测案例（C-4）**：`intent`×命中、`intent`×未命中、`deferred`×命中、`deferred`×未命中。两种 phase **不可互换**：`intent` 可能尚无已发布响应；`deferred` 可能已向调用方返回过，必须保持重放稳定——**恢复所有权时不得改写已冻结的 deferred 公开信封或其重放字节**。若 D7=A 的现有字段无法表达该区分，就记下最小表示变更或明确将恢复标为 incomplete，**不得把所有 deferred 都当作已放弃**。

**已接受的残余（C-5，需签字）**：`AgentRuntimeBackend.start` 先建随机 scope 并 `install_tools`，再调 `start_run`；而 session 直到 `complete_start` 才持久化 scope/run 绑定（`session_backend.py:52-76`、`service.py:178-194`、`store.py:616-659`）。**在 scope 已建、但 `command_start` 未提交的窗口崩溃，没有任何持久记录能定位那个 scope**，而 D7-A 明确规定不新增持久字段。因此 M4 **接受该孤儿 scope 作为已文档化的残余**：不声称具备完整的 start-intent 恢复。必须写进 README 与偏差台账；若日后要求清理，则需最小持久 setup 所有权记录，那是新范围。

**跨文件提交的既有窗口（C-23，需签字）**：turns 与 sessions 是两个文件，现有 completion 先写 turns 再写 sessions（`store.py:457-458`、`:492-493`、`:658-659`），rollback 也分开替换（`rollback.py:112-117`）。这是**既有**缺陷，不是 M4 引入的；`flock` 只能排除并发写者，**不能把两次 `os.replace` 变成一次事务**。M4 **接受它为残余**，但必须**修正文档里的原子性措辞**（不得再写「一次原子写」），并在 `rollback.py` 的重建顺序上保持 fail-closed。若日后要关闭，需最小 fail-closed 加载语义，那是新范围。

`pending_settlements()` 是「finished 未 settle」的**权威索引**：先把原 outcome 重送到原 claim，再判断 run 状态，**绝不再次发送 final 请求**。started 未 finished 走原 orphan/lease 规则，不能凭「没有本地结果」推断可以重发。

### 4.7 UI 开关

**新增 `v24/ui/session_app.py`**，实现与 legacy `Backend` 相同的 hub-facing 方法（`command`/`tick`/`close`/`resume`），复用 `UiEvent`、renderer 与启动检查，**不复制 run 控制逻辑**。选独立模块而非在 `Backend` 内加分支，是为了让「开关关闭时 legacy 路径逐字节不变」成为结构性事实而不是回归断言。`SessionUiBackend` 不拥有 runtime/store，只持 service 门面。

`app.py` 的组合根做**一次性**选择：OFF → 现有 `Backend`；ON → 懒加载并构造 `AgentRuntime`（环境 + runtime，含 journal、DB）→ `SessionStore(data_dir, read_run=runtime.run)`（**必须绑定 `read_run`**，否则 `store.history()` 会静默丢掉后续 run 的 assistant final，`store.py:761-775`）→ `AgentRuntimeBackend` → `SessionService(driver=None, lock_fd=<UI 已持有的 fd>)` → `SessionDriver.hosted(...)` → `service.recover()` → `SessionUiBackend`。**任一构造/恢复步骤失败都要按逆序清理**（driver → service → backend → runtime/journal → store → 锁）。只有**一个** `SessionStore` 实例，且 session 模式下只有 `SessionService` 写它。`_hub` 不按每条命令检查环境变量。

`SessionUiBackend.tick()` = `self.driver.tick()`；`app.tick` 因此是 pacer 而非 driver。

| UI 动作 | ON 路径 |
|---|---|
| `/new` / 新 attachment | 只建 UI attachment；首次消息前不装 scope、不建空执行 session |
| 首次普通消息 | `start({message, request_key: f"ui:{sid}:start:{uuid4}"})` |
| 后续普通消息 / `/steer` | `steer`；`waiting` 下显式 `/steer` 保留拒绝 |
| AskUser answer | `respond`，携带原 run、interaction、generation；过期答案不得落到新 interaction。real 模式显示 `waiting_unsupported` |
| `/cancel` | `cancel`；不再依赖 tick 里检查 stop `Event` |
| `/resume <run_id> [token]` | 经 store bindings / `find_by_token` 解析 run→session；用 `poll(include_events=true)` + `observe` 渲染；**绝不写 `active_binding`** |
| `/close` | 无在途 dispatch 时执行现有 `close_conversation`（同步，owner 上）；有在途则 `session_busy` |
| detach | 只解绑 UI，不清 durable execution binding，不停止 roster |
| `tick` | 只拉取 detached 呈现变化；**禁止**调用 worker、`drive` 或修改 `_active_run` |

UI request key 每次用户动作用新 UUID，因此 UI 动作不会意外重放。`Backend.check_thread()`（`runtime_thread_mismatch`）与 `store._check()`（`session_thread_mismatch`）都保留；hosted 模式下二者指同一 `v24-ui` 线程。

**V4 验证项**：确认内核 cancel 会取消 ready 的 model effect，使 `/close` 内的 `rt.drive` 不会内联跑 provider；若不成立，把 `/close` 的延迟上界记为一次 dispatch 并写入 README。

### 4.8 gate runner

`v24/ui/run_m4_checks.py` 的条目形状变为 `(group, argv, expect_exit=0, expect_last_contains=None)`，`argv` 允许 `['-m','v24.ui.real', …]`；仍以退出码不符或日志出现 `[SKIP]` 判失败。

| group | 命令 |
|---|---|
| `ui`/`s13`/`backend`/`artifacts` | 既有 16 条，不变 |
| `session` | `v24/session/test_session_verbs.py`、`v24/session/test_session_driver.py`、`v24/ui/test_session_backend.py`、`v24/ui/test_session_api.py` |
| `host` | `v24/host/test_worker_phases.py`、`v24/s4/test_g2b.py`、`v24/s5/test_g4.py`、`v24/s7/test_g6.py`、`v24/s10/test_g9.py`、`v24/s11/test_g10.py`、`v24/s12/test_g11.py` |
| `frozen` | `v24/cordis/dp4/test_closeout.py`、`dp5/test_boundaries.py`、`dp6/test_boundaries.py` |
| `entry` | 仅 `v24/ui/test_real_entry.py` 一条 manifest entry；两条 `-m v24.ui.real` no-flag/flag-no-key 子进程断言在该脚本内部运行，不另计条目 |
| `contracts` | `v24/ui/test_m4_checks.py` |
| `manifest` | `v24/load.py`、`v24/s1/setup_db.py --self-check` |

共 **34** 条；此表按 group 汇总，实际执行顺序与完整 argv 以 §7.2 为准，已逐项与 `run_m4_checks.py` 的 `CHECKS`（含 `S13` 展开）核对一致。`--only` 扩充为上述 group；无 `--only` 才产生完整验收 receipt，focused receipt 必须标 `incomplete`。日志按 group + 检查标识生成唯一名，新日志目录 0700、文件 0600，**禁止覆盖**已存在的验收 receipt；记录每条命令、退出码、末行、日志 SHA、运行前后源码 SHA；保留 private PGDATA、清除 provider/PG 环境的行为。**源码身份集合必须显式定义为一个稳定 manifest**（C-20），而不是“整个仓库”：覆盖 `v24/session/*.py`、`v24/host/worker.py`、`plugins.py`、`v24/ui/control.py`、`session_backend.py`、`session_app.py`、`app.py`、`run_m4_checks.py`、`v24/sql/**`、`v24/load.py`、`v24/s1/setup_db.py` 以及 manifest 自身；排除 `__pycache__`、`.pgdata`、`.venv`、`.uidata`、`prompt-exports`、日志与 scratch，**且不含 `uv.lock`**（`uv run` 会重写其镜像 URL，调查中已实际发生过）。接受日志目录必须在被哈希的集合**之外**，子进程继续 `PYTHONDONTWRITEBYTECODE=1`。需两个反例测试：门改动被跟踪源文件 → 必须失败；门只写 runtime/scratch → **不得**误报为源码漂移。

历史保全（D6=A）**不进 34 条**：`uv run python v24/ui/test_m5_evidence_preserved.py`。

### 4.9 回滚

`v24/session/rollback.py` 在 `restore_v1` 前先取 UI 数据目录锁路径上的**非阻塞 `flock`**；拿不到 → `RollbackError("service_running")`，零恢复写。锁实现抽到 `v24/session/locking.py`（从 `v24/ui/env.py:64-78` 原样搬，不改变锁文件名或语义），供 UI、headless service、rollback 共用；`ui/env.py` 改为转出，避免出现第二种互不相斥的锁。

**`flock` 与运行中的服务是同一个排他锁**（见 §4.1）：hosted 模式下锁由 `app.py:162` 持有，`restore_v1` 拿不到 → `service_running`；headless 模式下由 `SessionService.open` 持有，结果相同。**不得用「进程内已有锁」作为放行条件**（`flock` 按打开文件描述生效，不是进程级），也不得先归档再探测。 `sessions`/`turns`/`.prev`/journal/已配置 transcript → 校验归档 hash → 恢复 `.v1.bak` → 验证 v1 → 释放锁。逐文件流式复制 + fsync + 哈希，目录 0700、文件 0600；**不递归归档**整个 evidence 或 workspace。driver 未停止、归档失败或任一 restore 失败 → 不启动旧 UI。

### 4.10 未采用的替代方案（保留证据，避免流失）

**Lane 2 的异步 setup（D7-B）**：短阶段 runtime 方法 `admit_tools`/`installation_status`/`activate_tools`/`retire_tools_step`/`close_scope_step`；`StartPending` + `on_binding` 回调 + `pending_intent.execution_phase ∈ {scope_pending, installing, start_ready, run_committed, recovery_pending}`；`session.close_pending`；`close_session`/`resolve_resume`/`presentation` 管理面；`complete_start` 与终态 steer 必须区分「执行已完成」与「首次公开响应已冻结」，后台完成不得改写已冻结的 deferred envelope。
**`plugins.py` 的解析/IO 拆分不属于 D7-B**，它只由 D2/V2 决定（见 §4.3 的条件行）。

**不采用的理由**：超出 M4 收尾所需，新增持久字段与状态机；M4 已有 4 个提交在前。若 D7 改选 B，上述条目即为实施清单，并需追加 `pending_intent`/typed-turn 的 v2 兼容扩展：`execution_phase`、`session.close_pending`（bool，默认 false）、typed user turn 的 `command_id`（UUID|null）与 `session_revision`（int|null）——全部可缺省，**不提升 `format_version`**；原 `pending_intent.phase` 的 intent/deferred 含义保持不变。

**Lane 2 的跨文件提交纪律**（若采纳 B 或 typed turn）：turns 与 sessions 是两个文件，**不能宣称一次 replace 原子提交两者**；须按「staged 内存副本 → typed turn 带 command_id 与目标 `session_revision` → 先写 turns 再写 sessions/receipt → 两者完成后才发布新的 owner 内存状态 → 加载时按 command_id 去重 → sessions 写失败即 fail-closed」执行；恢复命中 kernel request 后补完同一 command，不重复计数或追加 turn。

---

## 5. 文件影响

| 文件 | 变更 | 驱动 | 顺序 |
|---|---|---|---|
| `.gitignore` | 恢复 `prompt-exports/`；`git diff .gitignore` 确认只有该 hunk | 卫生 | W0 |
| `v24/session/service.py` | `wire.WireError` ×7；`driver=` 参数与 `_owner` 路由；`_changed`；抽出 `_evaluate`；driver 模式 `wait`；`wait_on_owner` 守卫；`cancel` 传 generation；`open()`；`wait` 改用 `backend.wait_check` 且普通 epoch 不归零 cursor | W1/W2/W4/W5 | W1/W2/W4/W5/W7 |
| `v24/session/store.py` | 六个 receipt 写入方法深拷贝 envelope | C6 | W1 |
| `v24/session/wire.py` | `snapshot`/`run_view` 深拷贝嵌套值；`idle` 在 `snapshot()["terminal"]` 中与 `wake_reason` 对齐（若采纳 C-12） | §4.5 | W5 |
| `v24/session/models.py` | `cancel(generation=)`；声明 `recover`；新增 `StepResult`/`Observation`/`DriverBackend` | §4.4 | W2/W4 |
| `v24/session/driver.py` | `SessionDriver`、`DriverState`、`TickReport`、`WaiterHandle`；保留 `SessionSerialDomain` | §4.2 | W4–W7 |
| `v24/session/locking.py`（新） | 承接 `ui/env.py` 的 `flock` 实现；定义「谁取、谁释放」的唯一语义 | §4.1/§4.9 | **W4** |
| `v24/session/rollback.py` | `restore_v1` 先取非阻塞 flock；归档加 `journal_path`/`transcript_paths` | §4.9 | W9 |
| `v24/session/__init__.py` | 导出新工厂与类型；不 import UI | — | W4 |
| `v24/host/worker.py` | `PreparedRound`/`PendingDispatch`/`DispatchOutcome`、`inflight`、`prepare`/`finish`、`_prepare_*`/`_finish_*`、in-flight 守卫、docstring 不变量重述 | D2 | W3 |
| `v24/host/plugins.py` | 仅当 V2 为负时需要：把 registry/DB 解析与实际 IO 分离 | D2/V2 | W3（条件） |
| `v24/host/db.py` | **不改**。`wait_check` 走 `control.py` 的 `_rpc`，避开 `_ALLOWED_SQL_FUNCTIONS` 白名单与 G11 静态守卫 | D8 | — |
| `v24/ui/control.py` | `cancel/steer/respond(…, expected_generation=None)`（additive，legacy 调用点零改动）；新增 `wait_check(run_id, registration_generation, epoch_no, after_event_seq)` 走 `_rpc` | W2 | W2 |
| `v24/ui/session_backend.py` | generation 下传；`step`/`complete`/`observe`/`journal_debt_scopes`/`wait_check`/`close` | §4.4 | W2/W6/W7 |
| `v24/ui/session_app.py`（新） | service UI adapter：attachment、命令路由、detached 呈现 | §4.7 | W8 |
| `v24/ui/app.py` | 一次性组合根选择；`invalid_session_api`；legacy 类保留；ON 路径 `_hub` 在 tick 前最多排空 8 条命令（`_hub` 现在会排空到空，可饿死 tick） | D5 | W8 |
| `v24/ui/env.py` | 从 `session/locking.py` 转出锁 API；其余不变 | §4.1 | **W4** |
| `v24/ui/run_m4_checks.py` | 34 条 manifest、独立 receipt、唯一日志名、源码身份检查 | D3 | W10 |
| `v24/session/test_session_verbs.py` | 新增用例；末行改 `[passed] v24 session M1-M4 gate` | — | W1/W2/W5/W9 |
| `v24/session/test_session_driver.py`（新） | driver / wait / barrier / 恢复 / 停止 / rollback 守卫 | — | W4–W7/W9 |
| `v24/host/test_worker_phases.py`（新） | 线程边界、等价结算、崩溃窗口、late、重入 | D2 | W3 |
| `v24/ui/test_session_backend.py` | FakeRuntime 扩充 worker；generation/step 断言 | — | W2 |
| `v24/ui/test_session_api.py`（新） | OFF 等价、ON 全生命周期、resume、detach、close | D5 | W8 |
| `v24/ui/test_m4_checks.py`（新） | runner manifest、失败传播、历史 receipt 隔离 | D3 | W10 |
| `v24/ui/test_m5_evidence_preserved.py`（新，若 D6-A） | 只读哈希与「审计脚本未被修改」 | D6 | W10 |
| `v24/ui/test_real_entry.py` | 补 no-flag / flag-no-key 子进程合同 | C4 | W8 |
| `v24/ui/README.md` | 默认 OFF、owner/exec、`/close` 在途返回 `session_busy`、回滚窗口、model-only offload 限制、sweep 节奏 | — | W8/W11 |
| `docs/plans/v24-session-control-plan-2026-11-05.md` | **只改** S0-M4 正文与 §6「M4 追加」块；M1–M3、§0.1、§5.3、§7 不重写 | §9 | W10/W11 |
| `docs/reviews/v24-session-control-decision-record-2026-11-05.md` | 追加 D1–D8、§5.3 解释、`store_generation`→`session_revision` 更正 | §9 | W11 |
| `docs/designs/v24-session-control-api-2026-11-05.md` | 仅补执行基础设施错误码适用范围（若 D7-B 另加异步 setup 说明）；六动词与 cursor 不变 | — | W11 |
| `docs/reviews/v24-ui-conformance-matrix-*.md`、`v24-ui-deviation-ledger-*.md` | 追加 M4 行、receipt 引用；不改历史结果 | — | W11 |

**明确不改**：`v24/sql/**`、`v24/load.py`、`v24/host/deepseek.py`、`v24/s1..s12/**`、`v24/host/journal.py` 的格式与写路径、`v24/ui/audit_m5.py`、`v24/ui/real.py` 的执行架构、历史证据文件、`uv.lock`。

---

## 6. 工作项（执行索引）

大小为工程估计：XS < 1 h，S ≈ 半天，M ≈ 1 天，L ≈ 2–3 天，XL ≈ 关键执行重构。

| # | Goal | Done when | Key files | Deps | Size |
|---|---|---|---|---|---|
| **W0** | 恢复证据忽略，确认提交卫生 | `git check-ignore prompt-exports/x` 成功；`git status` 只有预期路径；`git diff -- v24/sql v24/load.py v24/host/deepseek.py` 为空 | `.gitignore` | — | XS |
| **W1** | 修 `WireError` 与 receipt 别名（C6） | `poll_error_envelope`、`wait_error_envelope`、`steer_wait_does_not_mutate_receipt`、`undefined_names` 全绿 | `service.py`、`store.py`、`test_session_verbs.py` | W0 | S |
| **W2** | generation 原样下传 + `wait_check` 暴露 | `FakeRuntime` 记录三动词的 `expected_generation`；`generation_cas_enforced` 返回 `stale` 而非接受新值；`wait_check_control_role` 证明与 `poll` 同 principal；`wait_check` 可读 `after_event_seq` 之后的事件 | `control.py`、`session_backend.py`、`models.py`、`service.py`、`test_session_verbs.py`、`test_session_backend.py` | W1，且 V-D8 已过 | S |
| **W3** | `HostWorker` 机械拆分 + in-flight 守卫 | `host`/`frozen` group 绿且不变；`split_equivalence`、`inflight_same_scope_noop`（零 DB）、`inflight_other_scope_host_only`、`inflight_rejects_fair_loop`、`crash_hooks_positions` 全绿 | `worker.py`、`plugins.py`（条件）、`test_worker_phases.py` | — | XL |
| **W4** | driver core（headless + fake） | `driver_advances_running_to_terminal`、`driver_roster_fairness_bounded`、`driver_roster_excludes_waiting_terminal_blocked`、`driver_scope_dedup`、`driver_faulted_scope_backoff`、`driver_stop_flushes_and_rejects`、`driver_stop_timeout_preserves_resources`、`driver_stop_retry_succeeds`、`locking_extracted`、`two_processes_one_datadir`、`chainlit_lock_reused`、扩展 `import_boundary` 全绿 | `driver.py`、`models.py`、`service.py`、`__init__.py`、**`locking.py`**、**`ui/env.py`**、`test_session_driver.py` | W1 | L |
| **W5** | `wait` 迁出 owner + 快照隔离 + cursor 修正 | `wait_off_owner_thread`、`wait_on_owner_rejected`、`wait_all_seven_reasons_driver_mode`、`wait_many_driver_mode`、`wait_more_than_64_events`、`wait_missing_cursor_high_water`、`wait_epoch_preserves_cursor`、`waiter_reaped_on_timeout`、`waiter_cap`、`snapshot_is_immutable`、`driver_failed_resolves_waiters`、`waiter_sweep_dedupes_reads`、`waiter_external_change_within_sweep` 全绿；driverless 用例不变 | `service.py`、`wire.py`、`driver.py`、`test_session_verbs.py`、`test_session_driver.py` | W4 | L |
| **W6** | offload 执行真实生效 | `control_not_blocked_by_provider`（fake，1 s 界）、`waiting_steer_orderings`、DB 版 `headless_six_verb_lifecycle`、DB 版 `db_start_during_inflight`（无死锁，记录延迟）全绿 | `session_backend.py`、`driver.py`、`test_session_driver.py` | W3/W4/W5 | L |
| **W7** | 启动恢复 | `restart_running_redriven`、`restart_waiting_preserved`、`restart_terminal_not_reopened`、`restart_finished_unsettled_no_duplicate_final`、`restart_intent_recovery_pending`、`restart_started_unfinished_not_replayed` 全绿 | `service.py`、`driver.py`、`session_backend.py`、`test_session_driver.py` | W6 | L |
| **W8** | UI 开关（默认 OFF） | `switch_off_is_byte_identical`（`backend.driver is None`，首条消息仍走 legacy `store.bind`；注意 OFF 等价是**行为/导入隔离**意义的，`app.py` 本身必然因加组合根开关而改）、`switch_invalid_value`、`switch_on_full_lifecycle_headless`、`resume_legacy_run_id`、`detached_session_keeps_running`、`close_during_inflight_is_nonblocking` 全绿；16 条既有检查在开关未设时全绿 | `app.py`、`session_app.py`、`test_session_api.py`、`test_real_entry.py`、`README.md` | W7 | L |
| **W9** | 回滚排他与完整性 | `rollback_refused_while_service_running`、`rollback_lock_path_matches_env`、`stale_lease_guard_skips`、既有 `test_rollback` 全绿；归档含 journal/transcript | `rollback.py`、两个 session gate | W6（锁提取已在 W4） | M |
| **W10** | gate 权威收敛 | 完整 34 条 runner exit 0 且无 `[SKIP]`；`test_m4_checks.py` 的 manifest/失败传播/历史隔离全绿；`test_m5_evidence_preserved.py` 全绿 | `run_m4_checks.py`、`test_m4_checks.py`、`test_m5_evidence_preserved.py`、原计划 M4 块 | W3–W9 | M |
| **W11** | 文档与签字收口 | 文档列出的 runner 清单与 `run_m4_checks.py` 实际清单一致；决策记录含 D1–D8 与 §5.3 解释 | 本计划、原计划限定块、决策记录、API、README、matrix、ledger | W10 | M |

**原子实施边界**（不可拆半落地）：
1. W2 的 runtime / adapter / fake 签名一起改。
2. W4 的工厂、锁归属、资源构造一起启用；**不允许存在「把活对象迁到另一线程」的中间版本**。
3. W3 的 worker/plugin 拆分与 backend 交接一起启用；**不能先打开 UI 开关**。
4. W8 不得早于 W7，否则 ON 路径没有恢复。

**收尾顺序**：完整 runner 实跑 → 历史保全单独实跑 → 冻结/卫生证明 → 更新收尾工件 → 协调者 review → 按路径暂存 → **一个** M4 commit → 按 `main` 规则 push。任何红门、`[SKIP]`、未完成的 ON 路径或缺失收尾工件，都保持 M4 **INCOMPLETE**。

---

## 7. 验证

### 7.1 主命令

以下日志目录为示例；每次运行必须选择尚不存在的新目录，runner 拒绝覆盖已有 receipt。

```bash
uv run python v24/ui/run_m4_checks.py --log-dir /tmp/v24-session-m4-20261106-pre
```

聚焦单个 group（receipt 标 incomplete）：

```bash
uv run python v24/ui/run_m4_checks.py --log-dir /tmp/v24-session-m4-focused --only session
```

### 7.2 34 条检查的固定清单

```bash
uv run python v24/ui/test_ui_gate.py
uv run python v24/s13/test_contracts.py
uv run python v24/s13/test_descriptor.py
uv run python v24/s13/test_pages.py
uv run python v24/s13/test_registry.py
uv run python v24/s13/test_renderers.py
uv run python v24/s13/test_results.py
uv run python v24/s13/test_schema.py
uv run python v24/s13/test_tools.py
uv run python v24/s13/test_vectors.py
uv run python v24/s13/test_line_json.py
uv run python v24/s13/test_lifecycle.py
uv run python v24/s13/test_wiring.py
uv run python v24/s13/test_node.py --node
uv run python v24/ui/test_backend_regressions.py
uv run python v24/ui/test_artifact_regressions.py
uv run python v24/session/test_session_verbs.py
uv run python v24/session/test_session_driver.py
uv run python v24/host/test_worker_phases.py
uv run python v24/ui/test_session_backend.py
uv run python v24/ui/test_session_api.py
uv run python v24/ui/test_m4_checks.py
uv run python v24/ui/test_real_entry.py
uv run python v24/s4/test_g2b.py
uv run python v24/s5/test_g4.py
uv run python v24/s7/test_g6.py
uv run python v24/s10/test_g9.py
uv run python v24/s11/test_g10.py
uv run python v24/s12/test_g11.py
uv run python v24/cordis/dp4/test_closeout.py
uv run python v24/cordis/dp5/test_boundaries.py
uv run python v24/cordis/dp6/test_boundaries.py
uv run python v24/load.py
uv run python v24/s1/setup_db.py --self-check
```

`test_real_entry.py` 内部以**清除 provider key 的子进程**断言两条入口：`python -m v24.ui.real` → `not_requested`/0；`python -m v24.ui.real --real-provider-smoke` → `credentials_absent`/2；并断言未建 adapter、目录或 DB。这些子进程不调用真实 provider。

### 7.3 不进 34 条的命令

```bash
uv run python v24/ui/test_m5_evidence_preserved.py   # D6=A，不进 34 条
uv run python v24/ui/test_audit_m5.py                 # 历史，非 gate；main 上预期 exit 1
```

### 7.4 冻结与卫生证明

```bash
git diff --exit-code 994860d -- v24/sql v24/load.py v24/host/deepseek.py
git diff --exit-code 994860d -- v24/s1 v24/s2 v24/s3 v24/s4 v24/s5 \
    v24/s6 v24/s7 v24/s8 v24/s9 v24/s10 v24/s11 v24/s12
git check-ignore prompt-exports/
git ls-files -- prompt-exports/          # 必须无输出
git diff --check
```

**基线漂移更正（W11，2026-11-06）**：此前使用 `git diff --exit-code 57e2c1e -- v24/sql v24/load.py v24/s1..s12`（s1..s12 表示上面逐路径展开）作为本次冻结证明不成立：该比较在本计划自己的基线 `994860d` 上已经为红（exit 1），并非 M4 引入。`994860d` 相对 `57e2c1e` 的既有差异是 `v24/s1/test_g1.py`、`v24/s9/test_g8.py`、`v24/sql/50_permissions.sql`、`v24/s10/README.md`、`v24/s11/README.md`、`v24/s9/README.md`。不修改这些路径或历史基线来令旧命令转绿；不声称 `57e2c1e` 命令通过。M4 冻结证明改为上面两条相对 **`994860d`** 的空 diff（W11 已执行，均 exit 0、无输出）；Cordis 自己的历史冻结/例外合同保持不变。该漂移也追加到 UI deviation ledger。

若 V-D8 失败（control 角色无法执行 `wait_check`），`v24/host/db.py` 仍然**不改**；此时退回 D8-A，64 事件上限必须写进 API 与 README。本计划选择的路径下，收尾冻结证明是本节两条 `git diff`；其后为忽略/索引/空白卫生检查，**不包含 `v24/host/db.py`**。

### 7.5 命名测试用例

| 脚本 | 用例 |
|---|---|
| `test_session_verbs.py`（fake，无 DB） | `undefined_names`、`poll_error_envelope`、`wait_error_envelope`、`steer_wait_does_not_mutate_receipt`、`generation_cas_enforced`、`driver_advances_running_to_terminal`、`driver_roster_fairness_bounded`、`driver_roster_excludes_waiting_terminal_blocked`、`driver_scope_dedup`、`driver_faulted_scope_backoff`、`driver_stop_flushes_and_rejects`、`wait_off_owner_thread`、`wait_on_owner_rejected`、`wait_all_seven_reasons_driver_mode`、`wait_many_driver_mode`、`wait_more_than_64_events`、`wait_missing_cursor_high_water`、`wait_epoch_preserves_cursor`、`waiter_reaped_on_timeout`、`waiter_cap`、`snapshot_is_immutable`、`waiting_steer_orderings`、`wait_two_cursors_one_run`、`wait_run_switch_with_generation_change`、`wait_idle_terminal`、`wait_closed_terminal`、`wait_removed_error`、`waiter_finalize_idempotent`、`waiter_sweep_deadline_race`、`observe_bounded_under_large_active_set`、`duplicate_completion_once`、`stale_completion_ignored`、扩展 `import_boundary` |
| `test_worker_phases.py` | `split_equivalence`、`inflight_same_scope_noop`、`inflight_other_scope_host_only`、`inflight_other_scope_install_completes`、`inflight_rejects_fair_loop`、`crash_hooks_positions`、`exec_has_no_db_or_journal_access`、`reentrant_sync_drive_rejected`、`cancel_during_execute_preserves_late_settlement` |
| `test_session_backend.py` | `generation_forwarded_steer`、`generation_forwarded_respond`、`generation_forwarded_cancel`、`step_uses_explicit_run_id`、`step_returns_dispatch_for_model`、`observe_returns_copies`、`real_respond_zero_write`、`wait_check_forwarded` |
| `test_session_driver.py`（DB，`setup_db` fixture，`ScriptedUiAdapter`，无网络） | `headless_six_verb_lifecycle`、`db_start_during_inflight`、`control_not_blocked_by_provider`、`restart_running_redriven`、`restart_waiting_preserved`、`restart_terminal_not_reopened`、`restart_finished_unsettled_no_duplicate_final`、`restart_started_unfinished_not_replayed`、`restart_intent_recovery_pending`、`rollback_refused_while_service_running`、`rollback_lock_path_matches_env`、`driver_failed_resolves_waiters`、`waiter_sweep_dedupes_reads`、`waiter_external_change_within_sweep`、`debt_survives_transient_settle_failure`、`debt_waiting_scope_no_new_dispatch`、`restart_prepared_not_resent`、`restart_start_intent_hit`、`restart_start_intent_miss`、`restart_deferred_hit`、`restart_deferred_miss`、`wait_close_race`、`stale_lease_guard_skips` |
| `test_session_api.py` | `switch_off_is_byte_identical`、`switch_on_full_lifecycle_headless`、`switch_invalid_value`、`detached_session_keeps_running`、`resume_legacy_run_id`、`close_during_inflight_is_nonblocking`、`hub_bounded_before_tick` |
| `test_m4_checks.py` | `authoritative_manifest`、`nonzero_and_skip_fail`、`unique_receipt_paths`、`historical_receipts_untouched`、`source_drift_fails`、`scratch_write_not_drift` |
| `test_m5_evidence_preserved.py`（D6-A，不进 34 条） | `resume_baseline_hash`、`retained_manifest_hash`、`audit_scripts_unmodified`、`abandonment_record_present`、`missing_evidence_fails_loudly` |

**关键用例的判定方式**

- **`control_not_blocked_by_provider`**：fake `step` 返回一个阻塞在 `threading.Event` 屏障上的 dispatch；把会话 A tick 到 dispatch 在飞；从主线程分别调 `start(B)`、`steer(A)`、`poll(A)`、`cancel(B)`，各须 <1.0 s 返回；第三个线程的 `wait(A, timeout 5000)` 在屏障释放后返回 `terminal`。
- **`restart_finished_unsettled_no_duplicate_final`**：设 `rt.worker.crash_after = "finished"`（属性已存在，`worker.py:86-96`）→ 驱动到 `HostCrash`（driver 进入 FAILED）→ `stop()` 并 `rt.close()` → 在同一 journal 与 DB 上重建 runtime 与 driver → 断言 `adapter.calls` 计数不变（未重发）、该 effect 恰有一条 `settlement_committed`、run 为 `completed` 且只有一条 final。
- **`split_equivalence`**（C-15）：同一 scripted 场景分别经 `run_once` 与 `prepare → execute → finish` 走完。不能只比 `event_type` 序列：recovery 依赖 claim/token、request digest、prepared input、raw response、mapping、assistant/tool messages 与 outcome 本体（`worker.py:963-1019,:1074-1080,:1118-1122`）。因此必须比较：**规范化后的完整 journal 记录**（可显式豁免时间类非确定字段）、settled DB effect/outcome、run 投影、finalized 呈现记录、adapter/handler 调用次数。覆盖 model/tool/resource、不发网络的失败分支、cancel-during-execute/late settlement、resume/reconcile。`inflight_same_scope_noop` 必须断言**零 DB 且零 journal**操作。
- **崩溃钩子的逐 kind 事实（C-2）**：model 的 `prepared`/`started` 在 `worker.py:970-986`；tool 的 `started`/`finished` 在 `:1048-1049`/`:1081-1082`；resource 在 `:1102`/`:1123-1124`。**tool/resource 当前没有 `crash_after == "prepared"` 抛点**，所以不能写一个「每个 kind 三个钩子」的通用测试——必须按实际钩子位置断言，且**不得为对齐而新增崩溃行为**。
- **`test_generation_toctou`**：service 预检 g 之后，由**外部**（同 DB 的另一条连接，模拟进程外 writer）推进到 g+1，再让 RPC 到达；断言内核 CAS 拒绝并返回 `stale`，receipt 记为 rejected。**不得**靠让 driver 在 owner 作业中重入来伪造不可能的生产调度。
- **恢复类用例**：必须重建进程或完整的 owner/runtime/journal/store，**不得只清空 Python cache**；terminal 必须由 driver 执行产生，**不能**由测试调用 `FakeBackend.finish` 代替。
- **`undefined_names`**：用标准库 `ast`/`symtable` 解析词法作用域——每个函数作用域中 `is_global()` 的自由符号，必须是模块级已赋值/已导入名或内建名；不引入依赖，不用「所有 Name 减去所有赋值」这种忽略作用域的算法。

---

## 8. 风险与迁移

| 风险 | 缓解 / 残余 |
|---|---|
| **worker 拆分的顺序错误**（最高风险，决策记录 §3 已点名） | `split_equivalence` 比较事件序列；s10–s12 保持不变；`crash_hooks_positions` 证明三个钩子仍在原阶段。**回退方案**：W4–W5 以 `offload_kinds=()` 交付，gate 全绿但 1 秒验收**未达成**，M4 不得关闭——必须明说，不能当作完成 |
| D2 重述的「至多一个 offload 在飞」不变量 | 由 worker 内部的 in-flight 守卫强制，不靠约定；需签字 |
| tool call 留在 owner（V2 为负） | 长 bash 会阻塞控制到其超时；记入偏差台账；1 秒 gate 只对 model call 断言 |
| waiter 泄漏 | deadline 清理、`max_waiters`、调用方超时后 `cancel_waiter` |
| 一个 scope 的长 provider 调用拖慢其他 scope | exec 并发 1 的固有代价（决策记录 §0.3）；在 dispatch 边界按 RR 派发 |
| 重新归类 M5 审计 | 治理变更而非代码修复；旧快照与 abandonment 记录不动；保全检查证明未改 |
| 回滚与运行并存 | `flock` 守卫；顺序为停准入 → `driver.stop()`（flush、close）→ 释放锁 → `restore_v1`（先归档后恢复） |
| 数据 | 无 schema 变更；v2 格式不变（D7-A）；开关只控入口。旧二进制仍须走 `rollback.py`（原计划 §7.2 不变） |
| **`start` 在 dispatch 期间的真实延迟** | 只记录不承诺：`start` 上界是内联 host effect 之和（`inspect_resource` 等），不是 1 s；fake 的 1 s gate 只覆盖 `start(B)`，DB 版只断言无死锁 |
| `/close` 在执行槽占用时 | 返回可重试的 `session_busy`；空闲后沿用现有同步清理；内核 cancel 是否能使 `/close` 内的 `rt.drive` 不内联跑 provider，由 V4 验证并写入 README |
| D8 的残余限制 | `wait_check` 经 `_rpc`，`v24/host/db.py` 不改；若 V-D8 失败则退回 A 并把 64 事件上限写进文档 |

**v2 与旧二进制**：本计划（D7-A）不新增持久字段，v2 兼容扩展不是必需项。若 D7 改选 B，新增字段全部可缺省、不提升 `format_version`，但旧二进制即使容忍额外字段也不能理解进行中的 staged setup/close，因此**不承诺**旧二进制直接读取新写入状态；切 OFF 只选 legacy 入口，回到旧二进制必须走 v1 rollback。

---

## 9. 对既有文档的替换文本

**`docs/plans/v24-session-control-plan-2026-11-05.md` §3 S0-M4**：保留既有目标；Files / Tests / Gate 三部分替换为本计划 §5 / §7.5 / §7.1；Acceptance 增补三条——屏障下的 1 秒控制 gate、开关关闭时 legacy 路径全绿、`test_audit_m5.py` 不是 gate。

**§5.3** 原文保持不动；在 S0-M4 正文与决策记录追加以下解释（不直接替换 §5.3 条目）：

> 不改 run/effect 结算与 journal 语义；允许机械拆分 prepare/execute/finish，`run_once` 行为等价（由 `test_worker_phases.py` 的 `split_equivalence` 与 s10–s12 证明）。

**§6**：「M4 追加」清单替换为「M4：`run_m4_checks.py`（权威，34 条）」；移除 `test_audit_m5.py`；加注「pre-commit snapshot only；由 `test_m5_evidence_preserved.py` 保全」。

**决策记录 §9** 追加 D1–D8 及其状态；不修改原计划 §9 或其他未授权块。

---

## 10. 待签字与开放问题

**已裁定（不再开放）**

- **D1 a**：owner waiter 表 + 调用方 Event 等待；按 run 去重、脏集定向、sweep 读新鲜投影、恰好发布一次、FAILED 解析 waiter。
- **D2 a**：worker 机械拆分 prepare/execute/finish；默认只 offload `model_call`。
- **D3 + D6 A**：34 条 runner 为 M4 权威；`test_m5_evidence_preserved.py` 作为独立只读保全检查，不进 34 条。
- **D4 不入范围**：`v24/ui/real.py` 不做启动恢复。
- **D5 OFF**：默认关闭；OFF 通过不能替代 ON 验收。
- **D7 A**：同步 setup + in-flight 守卫；异步 setup 记入 §4.10。
- **D8 B**：`wait_check` 经 `AgentRuntime._rpc`；`v24/host/db.py` 不改。

**八项签收结果（2026-11-07）**

权威记录见决策记录 §9.1。两路 Oracle 逐项裁决，八项全部 `ACCEPT`，无 `REJECTED`/`PENDING`；`overall: accepted`。`decided_by=Oracle (AI)`，`acting_as=协调者委托的裁决者`；第 4 项 `authority_basis` 为决策记录 `:12` 的四类 owner 统一授权。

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

完整 `proposed_acceptance`、`limitations`、`authority_basis` 与决定来源见 §9.1。D1–D8 的 Adopted 裁定仍不等于签收；本次签收针对上述八项，不重开 D1–D8。

**原开工验证项（保留供协调者 review 核对；W11 不代填单项验证结果）**

- **V-D6 / V-D8 / V3 三个验证必须先跑**（均为只读 grep 或代码阅读）：
  - V-D6：`audit_m5.py:800-860` 的 `sources_path` 解析方式，决定可选探针是否加入。
  - V-D8：`50_permissions.sql:34` 是否把 `wait_check` 授权给 control 角色；`test_g11.py:static_guards` 与 s13 wiring 是否断言 `AgentRuntime` 方法集或 `control.py` 的 SQL 字符串。
  - V3：已核实静态 scope 过滤（见 §4.3），**仅剩**「人为过期 lease 下守卫仍返回 skipped」一项需实测；该实测失败时 D7-A 不成立，必须上报而不是自行改采 B。
- 若 D7 将来改选 B，`pending_intent.execution_phase` 的迁移路径与 `close_pending` 的显示语义需要单独设计。
- V4：内核 cancel 能否使 `/close` 内的 `rt.drive` 不内联跑 provider。

### W11 文档核对与验收引用（2026-11-06）

W10 绿门 receipt：`/private/tmp/v24-session-m4-w10-rerun-20261106T064657Z/acceptance-receipt.json`，SHA256 `6b32c4a7b74feb38b8d139a544962e822d6681d0f5e1e6e36f2f6f0fad3e46f6`——**historical, unverifiable**：该临时副本已被系统清理，当前无法复核，不再作为完成判据。

现存锚点 R0：`/private/tmp/v24-m4-verify-20261106T1/acceptance-receipt.json`，SHA256 `49e62c21b6e7df9ecd5c87913bb5a823c01d8c319c2bb0167590f2a161b38b48`；`status=complete`、34/34、每条 exit 0、日志无 `[SKIP]`、`source_after` 的 32 个文件与当前树逐一相等；离线 12 项断言全过（`prompt-exports/v24-m4-acceptance-20261107T010738Z/offline-report-R0.md`）。§7.2 的 34 条命令与当前 `run_m4_checks.py` manifest 按顺序和 argv 核对一致；两个 CLI 断言在 `test_real_entry.py` 内部，历史保全单列于 §7.3。§10 八项签字已于 2026-11-07 全部 ACCEPT（决策记录 §9.1）；技术 receipt 不证明签收，M4 的 Git 交付由本 commit 与私有执行记录证明。

---

## 11. 对批评的处置台账

本计划的 v1 草稿经一轮独立 `design` 批评，产出 [`v24-session-control-m4-plan-critique-2026-11-06.md`](../reviews/v24-session-control-m4-plan-critique-2026-11-06.md)（C-1…C-23）。下表逐条记录处置，**不留无处置项**。

| # | 严重度 | 处置 |
|---|---|---|
| C-1 | blocker | 已改：投影按 `run_id` 去重，`wait_check` 事件页按 `(run_id, registration_generation, after_event_seq)` 去重；新增「先检 run 变化再调 wait_check」；`stale` 形状明确为 `{stale, run, events: []}` |
| C-2 | blocker | 已改：失败分类区分致命与可退避；`HostCrash` 从 `prepare` 同样致命；补上逐 kind 钩子事实（tool/resource 无 `prepared` 抛点） |
| C-3 | blocker | 已改：引入「维护资格 vs 执行资格」；债务保留到 journal 索引真的清空 |
| C-4 | blocker | 已改：按 run key 查 `host_request`（现成 `db.py:170-171`）；四个 hit/miss × intent/deferred 用例；冻结 deferred 不得改写 |
| C-5 | material | **已决策**（非修正）：接受「scope 已建、`command_start` 未提交」窗口的孤儿 scope 作为已文档化残余，不声称完整 start-intent 恢复（§4.6） |
| C-6 | material | 已改：owner 循环而非 executor 任务流；补 Future 取消规则 |
| C-7 | material | 已改：`observe` 加 `max_pages`/`max_refresh` 与持久轮转；`_status_cache` → `_observation_cache: dict[run_id, tuple[str,int]]` |
| C-8 | material | 已改：stop 拆为「已静止」与「超时/失败」两条互斥分支 |
| C-9 | material | 已改：锁 fd 归属明确（§4.1）；hosted 复用 UI 的 fd；回滚顺序统一为 stop → release → 非阻塞 reacquire |
| C-10 | material | 已改：`locking.py` 与 `ui/env.py` 转出提前到 **W4** |
| C-11 | material | 已改：ON 构造补 `AgentRuntime`、`SessionStore(read_run=…)` 与逆序清理 |
| C-12 | material | 已改：`idle`/保留 `closed`/已移除三类 waiter 结果分表；指出 `wire.idle` 与 `terminal` 的现存错位 |
| C-13 | material | 已改：收尾幂等到**句柄**；0.5 s 宽限；stop/failed 后先读 `handle.result` |
| C-14 | material | 已改：`PendingDispatch`/`DispatchOutcome` 携带 `task_id` 与 `driver_epoch`，在**任何 journal 写之前**校验 |
| C-15 | material | 已改：`split_equivalence` 比完整规范化 journal/DB/投影/回调计数，不只比 `event_type` |
| C-16 | material | 已改：只把静态 scope 过滤标为已核实；**取消**「lease 未过期」作为安全论证；补人为过期 lease 用例 |
| C-17 | minor | 已改：`event_seq` 是 `v24.events.seq` 而非页长；普通 epoch 不归零的修法只在 `service.py`，`wire.py` 只担快照深拷贝与 `idle` 对齐 |
| C-18 | minor | 已改：C9 更正——`test_real_entry.py:350-353` 确实函数内 import `audit_m5.runtime_source_hashes` |
| C-19 | minor | 已改：`browser_manifest_hash` 期望值是 `audit_m5.py:968-969` 的内联字面量，不是 `:945` 的常量 |
| C-20 | material | 已改：源码身份集合定为显式 manifest（含 `v24/session/**`，排除 `uv.lock`/日志/scratch），并加两个反例测试 |
| C-21 | minor | 已改：OFF 隔离名单加入 `v24.ui.session_backend` |
| C-22 | minor | 已改：两个三列行已修为两列；W8 用例名与固定清单统一 |
| C-23 | material | **已决策**（非修正）：接受 turns/sessions 两文件既有部分写窗口为残余，**修正文档里的原子性措辞**，不得再写「一次原子写」 |

**不因批评而改变的部分**：D1–D5 与 D6=A / D7=A / D8=B 的裁定保持不变；批评本身也确认了 D8 经 `control.py` 不需要改 SQL 权限，且现有静态守卫不阻止该路线。

**批评中已核实为正确的项**（可作为可信依据）：`service.py` 全部公开方法与 6 个 notify 位置、`store.py` 的活行/活列表/6 个 receipt 写入方法与 receipt 别名、`control.py:183-201`/`:206-220`/`:112-117`/`:221-225`、`worker.py:651-698` 的相位顺序与三条恢复路径的 scope 过滤、poll 与 `wait_check` 的不对称、`50_permissions.sql:32-35` 对两动词的授权、M5 常量位置与 `da293a9` 首次纳管事实、V-D6 结论（可选探针不适用）、`deepcopy` 对现存类型的可用性、34 条算术。

## 12. References

- 上一份计划：`docs/plans/v24-session-control-plan-2026-11-05.md`
- 阻断调查：`docs/investigations/v24-session-control-m4-blocked-2026-11-06.md`
- 核验版设计：`docs/designs/v24-session-control-design-verified-2026-11-05.md`
- 决策记录：`docs/reviews/v24-session-control-decision-record-2026-11-05.md`
- API 合同：`docs/designs/v24-session-control-api-2026-11-05.md`
- M5 审计合同：`docs/reviews/v24-ui-m5-incomplete-checkpoint-2026-11-03.md`、`docs/reviews/v24-ui-m4-review-fixes-2026-11-03.md`
- 仓库约定：`AGENTS.md`
- 本计划的独立设计批评（C-1…C-23，已逐条处置）：`docs/reviews/v24-session-control-m4-plan-critique-2026-11-06.md`
- 生成本计划的 Oracle 两路导出（**保留**：批评与其处置台账引用其行号）：`prompt-exports/oracle-plan-2026-11-06-093020-plan-v24-session-con-0776.md`
