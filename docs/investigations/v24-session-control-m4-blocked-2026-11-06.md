# Investigation: v24 六动词会话控制 M4 无法收尾的原因

> 调查日期 2026-11-06；代码基准 `main` / `994860d`。只读调查，未改源码、未暂存、未提交。
> 独立复核：pair investigator 在同一工作区复跑并确认；关键命令输出并入本文 Investigation Log。

## Summary

M4 不是“还差最后一根接线”，而是被**两个独立问题**同时卡住：

1. **执行闭环缺失（硬阻断）。** 会话侧已实现六动词门面、recover、rollback 和 `AgentRuntimeBackend`，但 run 创建后没有任何 service 组件推进它：`SessionService` 没有 tick/drive，`v24/session/driver.py` 只有一把锁，`SessionBackend` 协议没有推进入口。唯一的生产驱动仍是 Chainlit `Backend.tick`（`v24/ui/app.py:504`）。直接把 `V24_SESSION_API` 切过去，新 run 没有持续执行来源；没有 worker round 产生终态，正超时 `wait` 只能返回 timeout。
2. **审计 gate 结构性失败（治理阻断）。** M4 gate 清单里的 `v24/ui/test_audit_m5.py` 是绑定 `v24/ui-chainlit@a6ba596` 的 **pre-commit** 快照合同；当前 main 已在其后 8 个提交，该 gate 在当前树上必然报 7 项漂移。审计脚本自述“提交后的树预期失败”（`v24/ui/audit_m5.py:1-14`）。把它当 post-commit 回归门，M4 永远不能全绿。

此外有四个会影响“接上就能跑”的次级问题：`wait` 的 owner 线程模型与已采纳设计冲突（H2）、`service.py` 错误路径的 `WireError` 未定义（已复现 `NameError`，H3）、适配器丢弃 service 校验过的 generation（H4）、以及 `.gitignore` 取消忽略 `prompt-exports/`（20 GB / 约 37.5 万文件，H7）。

## Symptoms

- 计划状态自述 “M4 进行中……UI 全量切换与 M5 审计基线未完成”（`docs/plans/v24-session-control-plan-2026-11-05.md:11`、`:44`）。
- `v24/ui/README.md:166`：Chainlit `Backend` 仍占 UI 路径；`V24_SESSION_API`、启动恢复、M5 evidence/audit 基线未完成。
- `V24_SESSION_API` 只存在于注释/文档（`v24/ui/session_backend.py:6`、README、plan/design）；`v24/ui/app.py` 对 `SessionService`/`AgentRuntimeBackend` 零引用——开关本身尚未实现。
- M4 gate 中唯一红项：`uv run python v24/ui/test_audit_m5.py` → exit 1，`mode=INCOMPLETE_snapshot; errors=7; blockers=3`；gate 期望内部 snapshot exit 3 + `NOT ACCEPTED`（`v24/ui/test_audit_m5.py:719`）。
- 工作树：`.gitignore` 把 `prompt-exports/` 从忽略改成注释，暴露 20 GB / 约 37.5 万文件；本次调查的 `uv run` 短暂改写 `uv.lock`（镜像 URL 变动），已恢复。

## Background / Prior Research

- **基线。** `prompt-exports/v24-m5-evidence/resume-baseline.json:2-14`：`branch=v24/ui-chainlit`、`head=a6ba59657c53…`、`main=origin_main=1143dce…`。其 SHA256 `31622c4d…` 与 1456 tracked + 55 captured-untracked 哈希固定在 `docs/reviews/v24-ui-m5-incomplete-checkpoint-2026-11-03.md:52`；`wi3-retained-manifest.json` 也固定该 hash。
- **拓扑。** `v24/ui-chainlit` 于 2026-11-04 fast-forward 合入 main（`da293a9`）。`a6ba596..HEAD` 共 **8** 个提交：`da293a9`、`d60c190`、`9d604dd`、`9a25d34`、`9965904`、`5dc0de9`、`c21198e`、`994860d`；其中后四个是 session M1–M4。当前 branch=`main`，HEAD/main/origin-main 均为 `994860d`。
- **设计裁决。** `docs/designs/v24-session-control-design-verified-2026-11-05.md:376-384` 已明确：当前 `app.tick` 是唯一驱动循环；service 若没有 driver，run 不会推进；S0 要 `session-owner` + `session-exec` + 调用方 `wait` 线程，且 `wait` 不得在 owner 上同步睡眠。`docs/reviews/v24-session-control-decision-record-2026-11-05.md:21,33` 同款。
- **M4 计划。** `docs/plans/v24-session-control-plan-2026-11-05.md:289` 要求 `driver.py` “重建 owner/exec、roster 恢复、finished 未 settle 处理”；`:299` 要求重启后 running 重新驱动；`:312`/`:526` 把 `test_audit_m5.py` 列入 gate。

## Investigator Findings

### H1 — service 执行闭环缺失（成立；附三点修正）

**发现：**

- `SessionService` 的公开面只有 `start`(:132)、`recover`(:217)、`steer`(:308)、`respond`(:520)、`wait`(:733)、`cancel`(:755)、`poll`(:909)、`snapshot`(:972)。`_projection`(:49) 只调 `backend.poll` 读投影；`recover`(:217-272) 只遍历、冻结 intent、调 backend rehydrate 并计数，**不建立执行 roster**。
- `v24/session/driver.py:13-41` 全文只有 `SessionSerialDomain`（RLock + Condition）；没有 owner/exec 线程、roster、tick 或 finished-未-settle 处理。
- `v24/session/models.py` 的 `SessionBackend` 协议只有 start/poll/cancel/steer/respond；即使想注入 driver，也没有 `step`/`drive` 入口。
- `AgentRuntimeBackend` 只做映射：`start`(:52-76) 委托 `runtime.start_run`；`poll`(:78-82) 只 `run_state`；`recover`(:113-124) 只 `rehydrate` + 读投影。
- 真实 `AgentRuntime`：`start_run`(:167-175) 把 `self._active_run` 设为新 run；`drive`(:206-219) 第一行 `run_id=str(self._active_run)` 并同步 `worker.run_once(scope)`。`discoveries` 按 run_id 保存（`control.py:57-66`、`:180-183`），`advance` 本身可跟踪多 run，因此 `_active_run` **不是** worker 的单 run 限制；缺的是 service 侧轮转驱动。
- 唯一生产驱动：`app.py:732` 构造 legacy `Backend`，`:759` hub 调 `tick`；`tick`(:504-525) 遍历 busy conversation，设 `rt._active_run=st.run_id` → `worker.run_once(st.scope)` → `advance` → `project`。旧 tick 只认自己的 `states`，不会发现 service store 里的 session。
- 既有原语：`v24/host/worker.py:122` 已有 `run_scopes_until_idle`（固定 roster 的 RR 公平循环，G11 覆盖），但 session/UI 零引用；`:651` 的 `run_once` 仍是同步执行，未拆 prepare/execute/finish。

**修正：**

1. 不能说“整个仓库没有 worker 调用”：`install_tools` 内部会调用 `run_once`（`control.py:113`、`:154`），但那只完成安装，不是 service 活跃 run 的常驻驱动。
2. 不能说“FakeRuntime 永远 running”：fake `cancel` 会把状态改成 cancelled（`test_session_backend.py:66-69`）；准确说法是 fake 不模拟**执行推进**。
3. “切过去 run 会停在 running”需要限定：显式 cancel 等控制动作仍能改状态（`v24.cancel` → `advance`，`v24/sql/47_verbs.sql:71-91`）；但新建 running run 在没有外部推进时不会自然完成，正超时 wait 最终 timeout（`timeout_ms=0` 返回 none）。

**结论：** M4 缺的是 service 生命周期内的 driver、roster、owner/exec 交接与恢复调度；仅改 UI 调用对象不够。

### H2 — `wait` 的 owner 线程模型与实现冲突（成立）

**发现：**

- `SessionStore` 在构造时记录 owner 线程（`store.py:117-118`），`_check()` 在非 owner 线程抛 `session_thread_mismatch`（`:150-152`）。
- `_read_state`(:605-620) 以 `with self.domain.enter()` 开始，而 `SessionSerialDomain.enter()`(:27-30) 先调 `store._check()`。因此 `wait` → `_wait_single` → `_read_state` 从**非 owner 线程**调用会直接抛 `session_thread_mismatch`。
- 从 owner 线程调用则相反：`wait` 在 owner 上循环 `domain.pause`(:36-38) 直到超时，owner 整段被占住，无法同时处理命令和 finish。
- 决策记录要求“调用方 `wait` 线程：短读 + 退避/条件变量，不占 owner”（`decision-record:33`），设计也明确“`wait` 不得在 owner 上同步睡眠”（`design:378-383`）。实现没有 waiter/queue/Future；`driver.py` 的 Condition 只做 20 ms 退避，且 `service.py` 无任何 queue 机制。
- `wait` **确有通知源**：start/steer/respond/cancel 提交后共 6 处 `domain.notify()`（`service.py:193,439,517,600,815,896`），且 `_wait_single`/`_wait_many` 每 20 ms 重读投影（`:660-680`、`:682-737`）。所以“wait 永不醒”不成立；根因是没有执行者改变 run 投影，加上调用线程模型不成立。
- `test_session_verbs.py` 无任何 `thread`/`Thread`/executor 用例；caller-thread wait 未被 gate 覆盖。

**结论：** 即使补一个 tick 循环，也必须同时解决 wait 的执行位置（owner 内联步进 / owner 消息队列 / 放宽读路径线程检查）；否则 M4 的“控制入口 1 秒内返回”无法满足。

### H3 — 错误路径 `WireError` 未定义（成立，已复现）

**发现：**

- `service.py:8-13` 只 `from . import wire`；但 `_projection` 和 `_start_result` 使用裸名 `WireError`（`:54,57,66,78,80,85,100`），其他位置用 `wire.WireError`。
- 运行探针（`SessionService.__new__` + 返回 error dict 的 stub backend 调 `_projection`）输出：`NameError: name 'WireError' is not defined`。
- 影响：`backend.poll` 返回错误字典时（如 run 不存在，`session_backend.py:78-82` 返回 `not_found_or_denied`），`_read_state`/`_poll_one` 只捕获 `wire.WireError`，NameError 会穿透；poll/wait 不是返回 `not_found_or_denied` 信封，而是异常。

**结论：** 这是 M4 切换后会立即遇到的真实缺陷，现有 fake gate 走不到该分支。

### H4 — generation CAS 在适配器层被丢弃（成立）

**发现：**

- `SessionService.steer/respond` 先校验 `expected_generation`，再把 `generation` 传给 backend；但 `AgentRuntimeBackend.steer`(:94-95) 的签名收下 `generation` 后**不传给** `runtime.steer`，`runtime` 在 RPC 前用 `_generation(run_id)` 重读当前值（`control.py`）。`respond` 同理（`session_backend.py:106-110`）。
- 在“service 校验”到“内核写”之间，若 driver 推进了 generation，内核按新值接受，service 的 CAS 失效。当前没有 driver，窗口暂不存在；加 driver 后会出现。

**结论：** 需要把 service 校验过的 generation 原样下传，或明确取消 service 层 CAS 承诺；并补 TOCTOU gate。

### H5 — M5 审计 gate 结构性失败（成立）

**发现：**

- `audit_m5.py:1-14` 自述：snapshot 只做 pre-commit 完整性/身份认证；“after the milestone commit the tracked/untracked inventory changes, so a committed tree is expected to fail the snapshot integrity checks and must not be used as acceptance evidence”。
- 7 个 error 与 `:880`（四 refs 全等）、`:887-894`（HEAD 变更固定集合）、`:908-911`（untracked/inventory/frozen）一一对应：`refs_changed_since_resume`、`unexpected_resume_tracked_changes`、`unexpected_HEAD_changes`、`unexpected_captured_untracked_changes`、`unexpected_new_untracked_paths`、`tracked_inventory_changed`、`frozen_tracked_mismatch`。
- 白名单（`audit_m5.py:37-56`）不含 `v24/session/**`、`v24/ui/session_backend.py`；`:890` 甚至要求指定文件集合仍是 HEAD 未提交差异。即使工作树完全干净，refs/inventory 仍不匹配。
- 退出码：内部 snapshot 有 error → 1；无 error → 3（`NOT ACCEPTED`）；只有 `--completion` 且无 error/blocker → 0。`test_audit_m5.py:719` 要求内部 exit 3；当前 exit 1 导致 gate 失败（gate 自身在合同满足时 exit 0）。
- 当前 active blockers 是 `current_exec11_guard_rejected_before_write_bind_bash_readback_final`、`final_profile_capacity_repeats_and_recommendation_incomplete`、`full_UI_acceptance_and_formal_M5_review_not_accepted`；两条历史证据损失（original52、WI1 preincident）由 `ABANDONED_EVIDENCE_PROOFS` 单独报告，**不是**当前 3 个 blocker。因此不能把“接受同一 3 个 blocker”当作修复（`test_audit_m5.py:751` 还要求 completion 模式清除已解决的 exec11/capacity 项）。
- **不存在原地更新该基线且保留既有身份承诺的合法路径：** `resume-baseline.json` 实测 SHA256 正是 `31622c4d…`；改 baseline 会触发 retained manifest mismatch（`audit_m5.py:875-878`），连带改 retained 又破坏固定 hash；abandonment 记录只放弃两条历史 proof，不授权重写快照。需要另行明确的审计合同/新基线决定，并保留旧快照与 abandonment 事实。

**结论：** 这是 gate 适用范围错配，不是代码回归，也不是“清掉工作树就能过”。

### H6 — 两套 “M4 gate” 定义并存（成立）

- 计划 §6 的 M4 追加清单含 `test_audit_m5.py`（plan:312、:526 重复）。
- `v24/ui/run_m4_checks.py:33-36` 实际只跑 16 条：`test_ui_gate.py` + s13×13 + `test_backend_regressions.py` + `test_artifact_regressions.py`；**不含** audit_m5，也不含 `test_session_verbs.py`/`test_session_backend.py`。
- 计划 §5.3（plan:486-500）又说 S0 不改 `v24/host/worker.py` 的 run/effect 结算，只在 service 侧包 prepare/execute/finish；但 worker 目前没有拆分点，service 侧无从“包”起。与决策记录 §3 的字面冲突需要裁定。

**结论：** “M4 gate 全绿”目前没有唯一定义；修 gate 之前先确定权威清单与 worker 拆分范围。

### H7 — 工作树与提交污染（成立；`uv.lock` 为本次调查副作用）

- `.gitignore` 工作树版本把 `prompt-exports/` 改为 `#prompt-exports/`；该目录实测 **20 GB / 约 375,186 个文件**（`du -sh prompt-exports`；`git ls-files --others --exclude-standard -- prompt-exports/ | wc -l`）。`AGENTS.md:50` 禁止全量 add，`:81` 要求私有证据忽略，`:84` 明令不提交 `prompt-exports/`。
- 未忽略本身不会自动把文件放进 commit（当前 index 为空、无 tracked evidence），但会保留泄露入口；一次 `git add .`/`-A` 就会卷入大量私有证据。
- `uv.lock` 在本次调查开始时是干净的；`uv run` 于 06:51 把它改写为镜像 URL（`pypi.org` → 清华源，1654/1654 行）。这是调查副作用，已 `git checkout -- uv.lock` 恢复，不应算作既有阻塞。

## Investigation Log

### [Phase 1] M4 gate 实跑

**Hypothesis:** M4 未完成是因为某个既有 gate 回归。

| Gate | 结果 |
|---|---|
| `v24/session/test_session_verbs.py` | `[passed] v24 session M1/M2/M3 gate`，exit 0 |
| `v24/ui/test_session_backend.py` | `[passed] v24 session backend adapter`，exit 0 |
| `v24/ui/test_ui_gate.py` | `[passed] v24 UI gate; steps=10; effects=5; artifacts=2; families=2`，exit 0 |
| `v24/ui/test_backend_regressions.py` | `[passed] backend regressions; …`，exit 0 |
| `v24/ui/test_artifact_regressions.py` | `[passed] M4 artifact regressions; …`，exit 0 |
| `v24/ui/test_audit_m5.py` | exit 1，`('snapshot semantics', 1, '[failed] M5 audit; mode=INCOMPLETE_snapshot; errors=7; blockers=3')` |

**Conclusion:** 没有运行时回归；但通过的 gate 都不覆盖“service 能推进 run”（H1）或“caller-thread wait”（H2）。

### [Phase 1] 审计失败归因

复现方式：在 `audit_m5.EVIDENCE` 下建临时目录，写入 `current-sources.json`（当前 `CURRENT_SOURCES` 哈希），运行 `audit_m5.py --snapshot`。输出 exit 1、7 个 error、3 个 active blocker，`abandoned_evidence` 为两条历史 proof。

**Conclusion:** 7 个 error 全部是相对历史基线的漂移；工作树干净后 refs/HEAD/inventory 仍红（H5）。

### [Phase 2] 驱动链路核查

- `grep -n "tick|drive|run_once|_active_run" v24/session/service.py v24/ui/session_backend.py`：仅 `from .driver import SessionSerialDomain`；无 tick/drive/run_once。
- `grep -n "V24_SESSION_API|SessionService|AgentRuntimeBackend" v24/ui/app.py`：无输出（exit 1）。
- `grep -n "domain\.notify\(" v24/session/service.py`：6 处提交后通知（193/439/517/600/815/896）。
- 运行探针复现 `NameError`（H3）。

**Conclusion:** 驱动缺口与 wait 线程冲突成立；通知源存在，但没有执行者产生新状态。

### [Phase 2] 审计基线核查

- `git rev-list --count a6ba596..HEAD` = **8**；`git log --oneline a6ba596..HEAD` 含 `da293a9` 与 7 个后续提交。
- `sha256(resume-baseline.json)` = `31622c4d…`，与 checkpoint `:52` 相同。
- 当前 HEAD/main/origin/main 均为 `994860d`，branch=`main`。

**Conclusion:** 基线是 `v24/ui-chainlit@a6ba596` 的 pre-commit 快照；当前 main 已离开 8 个提交，gate 不可能通过（H5）。

### [Phase 3] 工作树核查

- `git status`：`M .gitignore`、`?? docs/investigations/...`、`?? prompt-exports/`（`uv.lock` 已恢复）。
- `du -sh prompt-exports` = 20 GB；递归文件数约 375,186。
- `.gitignore` diff：`prompt-exports/` → `#prompt-exports/`。

**Conclusion:** `.gitignore` 是真实的提交卫生风险；`uv.lock` 不是既有阻塞。

## Root Cause

**M4 被两个独立问题卡住，任意一个都足以阻止收尾。**

1. **会话执行模型未完成（硬阻断）。**
   - `SessionService` 是控制门面，不是执行器：run 创建后没有 service 调度者；`driver.py` 只有锁；协议没有推进入口（H1）。
   - 唯一生产驱动是 UI `tick`；旧 tick 只遍历自己的 conversation 状态，不会发现 service store 的 session（H1）。
   - `wait` 无法在“调用方线程”上工作：读路径要求 owner 线程；在 owner 上同步等待又会占住 owner（H2）。因此即使补一个 tick，也必须重新设计 owner/exec/waiter。
   - 现有全绿 gate 只证明映射与旧 UI 行为，不证明 service 能推进或恢复执行（H1/H2）。
   - 这正是“UI 全量切换未完成”的技术根因，不是单纯没接线。
2. **M5 审计 gate 被错误地放进 M4 清单（治理阻断）。**
   - 它是 pre-commit 快照合同，绑定 `v24/ui-chainlit@a6ba596`；当前 main 已前进 8 个提交，7 项漂移必然出现（H5）。
   - 不能靠清工作树、重写 `current-sources.json` 或接受固定 blocker 数量绕过；改 baseline 会破坏固定 SHA/retained manifest，需要单独批准的新审计合同或新基线文件（H5）。
   - 计划与 `run_m4_checks.py` 对“M4 gate”的定义不一致（H6），进一步使“全绿”不可判定。
3. **次级但会立即暴露的代码缺陷。**
   - `WireError` 裸名导致错误路径 `NameError`（H3）。
   - 适配器丢弃 service 校验过的 generation，CAS 存在 TOCTOU（H4）。
4. **提交卫生。** `.gitignore` 取消忽略 `prompt-exports/`，暴露 20 GB/约 37.5 万私有文件；必须在 M4 提交前恢复（H7）。

## Recommendations

### 代码（按依赖顺序）

1. **实现 session driver/roster。** 在 `v24/session/driver.py` 落地计划 `:289`：owner 线程拥有 store/runtime/roster/waiter；对 `store.sessions[].active_binding.scope_id` 去重后轮转；每轮设 `rt._active_run` → `worker.run_once(scope)` → `rt.advance(discovery(run_id))`；有状态变化后 `domain.notify()`。优先复用 `worker.run_scopes_until_idle`（已有 G11 公平合同），但注意它是同步执行，不能直接在 owner 上跑完整 provider I/O。
2. **解决 wait 的线程模型。** 三选一，需 owner 决策：
   - wait 注册到 owner 的 waiter 表，返回 future；owner 提交后唤醒，调用方在 owner 外等待；
   - owner 消息队列 + 读快照；
   - 放宽 store 读路径的 owner 检查（写仍 owner-only），读在锁内取不可变快照。
   无论哪种，都补“caller-thread wait 不占 owner”的 gate。
3. **修 `WireError`。** `service.py:54,57,66,78,80,85,100` 改为 `wire.WireError`；补 `backend.poll` 返回 `not_found_or_denied` 的用例，断言 poll/wait 返回错误信封而非异常。
4. **修 generation 下传。** `AgentRuntimeBackend.steer/respond` 把 service 校验的 generation 原样传给 RPC（或让 runtime 接受 expected_generation），补“service 校验后 driver 推进 generation”的 TOCTOU gate。
5. **统一 M4 gate 清单。** 明确 plan §6 与 `run_m4_checks.py` 谁是权威；把 session gate/adapter gate 纳入 runner，避免“旧 16 条全绿 = M4 完成”的误读。
6. **分离历史审计与当前回归。** 保留 `resume-baseline.json`、`31622c4d…`、retained manifest 与 abandonment 记录不动；将 `test_audit_m5.py` 从 M4 必跑项改为“历史 M5 证据保全检查”（断言仍报告 INCOMPLETE 且不篡改证据），或由协调者批准**新增**独立基线文件并记录新旧关系。不要断言固定 3 个 blocker（H5）。
7. **裁定 worker 拆分范围。** 决策记录 §3 要求 prepare/execute/finish；计划 §5.3 要求不改 worker 结算语义。二者可解释为“保持语义、机械重构”，但必须形成明确的 M4 实施说明，否则“控制入口 1 秒内返回”无法验收。

### 提交卫生

8. 恢复 `.gitignore` 的 `prompt-exports/` 忽略；不要 `git add -A`/`git add .`；按路径暂存 M4 文件。`uv.lock` 已恢复，无需处理。
9. **不要把 20 GB 私有证据放进 Git。** 若需保留 pair audit，放 `docs/reviews/` 的公开脱敏版本。

## Preventive Measures

- 每个 gate 标注作用域/分支/HEAD 前提，区分 **pre-commit snapshot gate** 与 **post-commit regression gate**；收尾脚本先断言 branch/HEAD 匹配基线，再跑审计。
- session 线使用自己的 evidence 基线文件，不复用 M5 的 `resume-baseline.json`，避免一次提交就使所有快照门失效。
- M4 gate 至少包含一个“无 Chainlit、真实 driver 推进 running→terminal”的用例，以及“caller-thread wait 不占 owner”的用例；fake 必须能观察执行阶段，不能由测试直接改终态替代。
- 在 gate 中加 pyflakes 级静态检查，拦截 `WireError` 这类未定义名。
- 证据目录保持 ignored；禁止用取消 ignore 的方式“让 git 看见”私有证据。

## Open Decisions（需协调者，不是代码事实）

1. driver 归属：`v24/session/driver.py`（计划/设计/决策的写法）还是 UI hub roster 扩展？若选后者，需要修订已采纳设计。
2. wait 的执行位置（owner waiter / 消息队列 / 放宽读检查）。
3. `HostWorker.run_once` 是否在 M4 拆 prepare/execute/finish（决策记录 vs 计划 §5.3）。
4. M4 gate 权威清单，以及 M5 历史快照的保留方式（改测试归类 vs 新增基线文件）。
5. `v24/ui/real.py` 的启动 recover 是否属于 M4 范围。
