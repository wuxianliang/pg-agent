# v26 W4 harness-only 修复 Deep Plan

日期：2026-12-05 · 状态：**READY_FOR_ORCHESTRATE / 未实施** · 性质：owner-authorized one-shot spike harness repair plan，不是生产批准

> 本计划只规定一次已授权的 W4 harness-only 修复周期。它是 Orchestrate 的唯一执行依据；执行前不得再修改代码，执行中不得把本计划之外的修复混入。当前会话只产出本计划，未实施、未提交、未推送。

---

## 0. 目标、判据与一句话设计

### 0.1 Goal

在一次且仅一次修复周期内，修复 `v26/w4/harness/concurrency.py` 中 `run_intent_vs_seal` 对 `evaluation.active_status_scan_matrix` 的有损聚合：每个 active status 从同一个 raw `scan_results[status]` item 原样补传 `evidence_origin` 与 `fixture_injected`，使 Lane C 现有的 provenance fail-closed 检查能看到机器边界事实。随后以窄测试和一次完整 frozen-tree authoritative gate 判定 green/red，并按结果只做对应收尾。

### 0.2 一句话最小设计

在 `concurrency.py` 现有 `evaluation["active_status_scan_matrix"]` 内层 dict comprehension 中增加两行透传：

```python
"evidence_origin": item["evidence_origin"],
"fixture_injected": item["fixture_injected"],
```

除此之外不改变接口形状、默认值、SQL、Lane C、生命周期、锁序或 gate 规则。raw 字段不存在时必须继续 loud-fail（`KeyError`/现有异常路径），不得 `.get()` 默认值、不得补造 fixture 事实。

### 0.3 最终 green 条件（全部同时成立）

1. 修复后 6 个要求的窄测试按本计划通过，且 T7 preflight 无 confirmed failure（inconclusive 项已记录）；
2. 恰好一次完整命令 `uv run --frozen python v26/w4/run_checks.py` 写出新 run evidence，stdout `RESULT PASS`、summary `result == "pass"`；
3. `fail=0`、`unexpected_missing_count=0`、schema/evidence write errors 为 0、hard assertions 无 fail/missing；
4. emitted preauthorized missing 集合仍 exactly 为 `W4-MISS-04/06/08/09/10/15/16/17/18`，不关闭、不外推；任何 missing-set drift 都不是 green；
5. handoff 显示 `gate_result=pass_green_spike_only` 且 green-path sealed rosters 非空；
6. 收尾文档明确该 green 只是 spike gate green，不是生产批准。

### 0.4 最终 red 条件与停止规则

只要完整 gate 未满足 green 条件，即为 red；**red 即停止**。不自动开第二轮修复，不再改 `concurrency.py`，不改 Lane C/SQL/角色/comparator，不 retry semantic failure，不启动 W5。infrastructure timeout 若再次出现也不获得额外 gate 额度；它分类为 `RED-INFRA` 或混合红，但仍消耗本次授权的一次 gate。`141521` 永远保持 diagnostic / infrastructure confirmation，不得改写为 authoritative 或 repair rerun。

### 0.5 明确 non-goals

禁止把以下事项混入本次执行：SQL 030–033、Active-only admission、锁序、seal semantics、backend-scoped root marker、post-commit observer cell 独立性修复、singleton handoff redesign、intermittent timeout investigation/fix、Lane C provenance fail-closed 放宽、runtime role expectations、append comparator、valid-concurrent-roots 断言、gate pass rules、evidence schema、production 实现/启用、W5、合同升版、范围扩张、联网或真实 provider IO。

---

## 1. 权威输入与不可重议事实

权威输入：

1. `docs/reviews/v26-w4-harness-repair-authorization-2026-12-05.md` — 本次唯一授权边界；
2. `docs/reviews/v26-w4-root-cause-oracle-confirmation-2026-12-05.md` — active root cause 与最小返工确认；
3. `docs/investigations/v26-w4-root-cause-2026-12-05.md` — 只读调查证据链；
4. `v26/designs/feasibility-verdict-2026-12-05.md` — green-path handoff 可行性与 uncommitted/red-tree 风险提示；
5. `docs/reviews/v26-w4-oracle-adjudication-2026-12-05.md`、`docs/plans/v26-w4-registry-inverse-plan-repoprompt-2026-12-05.md`、`v26/w4/INTERFACE-FROZEN.md` — 既有合同和冻结接口。

不可重议根因：raw scan entries 已含 `evidence_origin="fixture_injected"` 与 `fixture_injected=True`；Lane B evaluation matrix 聚合只复制三个语义布尔，丢弃两键；Lane C 对四个 active statuses 逐项要求五键语义，缺键即 fail-closed。由此在 `141521` 形成 42 个 fail cells：20 个 `construct_schedule_semantics_exact`、20 个 derivative `construct_independent_post_commit_projection`、2 个 aggregate hard assertions（`writes_without_required_lock`、`post_commit_observer_exact`）。这是一个聚合缺陷的传播，不是 42 个独立缺陷。

---

## 2. 规划阶段已核验事实（执行时只复查，不重新调查）

### 2.1 代码事实

| 事实 | 位置 |
|---|---|
| raw producer 写入 `evidence_origin` / `fixture_injected` | `v26/w4/harness/concurrency.py:4849-4869` |
| raw envelope 暴露 `scan_matrix` | `v26/w4/harness/concurrency.py` intent envelope assembly（约 `:5108`） |
| lossy aggregation 只复制三键 | `v26/w4/harness/concurrency.py:5032-5039` |
| Lane C fail-closed consumer | `v26/w4/harness/checks.py:2724-2745` |
| `ACTIVE_INTENT_STATUSES=("planned","claimed","dispatched","unknown")` | `v26/w4/harness/concurrency.py:3903` |
| evidence iteration validator 不检查 `active_status_scan_matrix` 键形状 | `v26/w4/harness/matrix.py::validate_iteration_document` |
| matrix green rule 要求无 failures/unexpected missing/schema errors/result reasons/hard fail/hard missing；preauthorized missing 不计 unexpected | `v26/w4/harness/matrix.py::summarize_case_documents` |
| handoff green 时才填 `sealed_rosters` | `v26/w4/run_checks.py::build_w5_handoff` |
| 目标 comprehension 现有最后一项 `episode_remains_unsealed` 已带 trailing comma；在 hash 不变前提下 exact diff 可为两行新增、零删除/零修改 | `v26/w4/harness/concurrency.py:5032-5039`（规划期只读复核） |
| `_controlled_probe_attribution` 与 `_connection_close_rows` 是 staticmethod；intent/append 的 `_schedule_semantics` 与 `_runtime_role_evaluation` 路径不依赖 `__init__` 实例状态。RW0 仍必须重新静态复核此事实 | `v26/w4/harness/checks.py` |
| `_call_laneb_schedule` 默认 `reset=True`，每次调用前经 `_reset_schedule_database` 重置/重种 schedule scope，并采集独立 projection；同一 scratch cluster 可顺序执行 heterogeneous narrow iterations，而不靠 fiber/episode id 单独隔离 | `v26/w4/harness/checks.py::_call_laneb_schedule` |

### 2.2 冻结源 hash（RW0 必须复验）

- `v26/w4/harness/concurrency.py` `43cf22507a3f844bf1fe1a1c190b43e205dbc762f930e634be17078758756482`
- `v26/w4/harness/checks.py` `69ef11bcd2b39085a4c4848211ed952648683bcfcd732dd1a343ae204ac54074`
- `v26/w4/harness/matrix.py` `4c2026c13a42cf3d721c422db02465e0ea60538d2d4a895128b70cc1c57316de`
- `v26/w4/run_checks.py` `ca2136683ae97615c081387f761030850f43310417ab3f87992ded7ef3a3d8ca`
- 两份 write-surface manifest byte-identical：`af81699e50022b454d103ac50970dac7ed9eac515af96d108c4137eb47bb6fe5`
- 当前 singleton handoff（`141521` red 内容）`e6a04be1967997c114553e748983c44f3881e5a631b520303b3e9a2f2d6d0289`

### 2.3 冻结证据事实

- `140531`：exit 1 / `RESULT FAIL`，pass=1035、fail=40、missing=12、unexpected=3；唯一明确授权的 frozen-tree repair rerun，仍 red。
- `141521`：pass=1051、fail=42、missing=9、unexpected=0、infrastructure errors=0；diagnostic / infrastructure confirmation，不是 authoritative，不产生 repair 额度。
- 两个 run emitted preauthorized missing 均为 `W4-MISS-04/06/08/09/10/15/16/17/18`。
- `141521/W4-02/000082..000101.json` 正好是 intent-vs-seal COMMIT iteration 0–9 与 ROLLBACK iteration 0–9 的 20 份冻结 envelope。
- 规划期只读复核全部 20 份 intent envelope：修复前 state=`fail` 且 false flags 恰为 `["active_status_matrix_exact"]`；深拷贝后仅从 raw item 补入两键，state=`pass` 且无 false flags。也复核全部 20 份 append envelope：`_schedule_semantics("append-vs-seal", ...)` pass 且 runtime roles exact 为 `w4_owner×3 + w4_fixture×1`。这些是 T1/T2/T5 的设计依据，不替代修复后的窄 E2E 与完整 gate。

### 2.4 green-path 可行性已降低但未消除的风险

- G1 已核验：preauthorized missing 不会使 summary red；`result=="pass"` 的失败来源是 explicit fail、unexpected missing、schema errors、result reasons、hard fail/missing。已有 9 个 preauthorized missing 本身可 green。
- G2 已核验：不能直接把 compact `schedules.json` 喂给 `evidence_derived_sealed_rosters`（该 artifact 故意用 `result_summaries` 替代 full `results`）；正确离线重建是按 runtime shape 把 `141521/W4-02/000002..000021.json` 的 full `lane_b_result` 放回 append-vs-seal COMMIT/ROLLBACK series 的 `results`，再用 `types.SimpleNamespace` 包装。如此 `run_checks.evidence_derived_sealed_rosters` 返回长度 2（COMMIT roster len 3、ROLLBACK roster len 2）。因此 green-path roster derivation 不是显然死路。
- 但 green path 从未在真实 authoritative gate 中端到端执行；`build_w5_handoff` 仍可能在完整 run data、manifest、coverage 或 write path 上暴露未实测问题。该风险不能通过修改 `run_checks.py` 预防，因为本授权禁止；只能靠 RW5 只读预检和一次 gate 实测。

### 2.5 工作区/git 事实

- `v26/w4/` 当前整体未跟踪，无 git baseline 可 `git diff`/`git checkout` 回滚；因此 RW0 的文件备份与 hash manifest 是强制安全前提。
- `v26/w4/evidence` 体积约 1.6G，包含多次 red/diagnostic immutable runs；规划期 tar+gzip-9 粗略压缩量级约 95 MiB（不是 git pack 精确值）。green 后若按仓库里程碑纪律首次提交 W4，暂存范围和 push 体量必须在 RW7 显式审计；不得用根目录宽 add 把无关 dirty 工作卷入。
- `prompt-exports/` 已 gitignore，可作为本次修复的备份与测试输出 scratch；不得把 backup/output 目录放进 `v26/w4` 后被意外提交。

---

## 3. 兼容性、并发与失败行为论证

1. **接口兼容性**：修复只在已有 evaluation object 的每个 active-status entry 增加两个 raw 已存在字段；不改 key 集合中的原有三个语义键、不改类型、不改状态列表、不改 raw scan matrix、不改 Lane C 读取方式。对旧 consumer 而言新增键可被忽略；对现行 Lane C 而言正是必需键。
2. **无隐式语义补造**：字段值必须来自同一个 loop variable `item`，禁止 literal、禁止 cross-status copy、禁止 `.get()` 默认值。若 producer 合同漂移，执行应在聚合点 loud-fail，而不是制造看似 compliant 的 evidence。
3. **并发/生命周期不变**：补丁在 schedule 完成后的 evaluation 聚合阶段执行，不触碰锁、wait edge、admission、drain、seal、transaction boundary、retry 或 side effect 顺序；因此不改变 concurrent behavior，只改变 evidence fidelity。
4. **terminal statuses 不变**：`settled`/`not_sent` 的 terminal matrix 不属于本缺陷；不得顺手“统一” terminal shape。
5. **formal shape 限制**：当前 evidence schema validator 不校验该 nested map。本 spike 修复不新增 schema/round-trip 合同；正式版 schema 化是后续工作，记入 missing，不在本次范围。

---

## 4. 文件与角色边界

### 4.1 允许写入/生成

| 路径 | 操作 | 约束 |
|---|---|---|
| `v26/w4/harness/concurrency.py` | 单处编辑 | 只加两行 provenance 透传；Lane B producer owner |
| `v26/w4/repair/offline_scan_matrix_pin.py` | 新建 | 离线 frozen-evidence 测试 T1/T2/T5-offline |
| `v26/w4/repair/intent_append_narrow_e2e.py` | 新建 | live scratch E2E T3/T4/T5-live |
| `v26/w4/repair/infrastructure_accounting_pin.py` | 新建 | 离线 frozen-evidence 测试 T6 |
| `v26/w4/repair/green_path_preflight.py` | 新建 | 只读 green-path preflight；不算语义修复测试 |
| `v26/w4/repair/pre-repair-handoff-w4-to-w5.json` | RW0 新建 | 永久保留 gate 覆盖前的 singleton handoff 原样副本；这是窄证据，不是 backup scratch |
| `v26/w4/repair/authorized-repair.diff` | RW3 新建 | 永久保存 before/after unified diff；因 W4 首次提交无 baseline，它是 git 之外的 exact-minimality 证据 |
| `v26/w4/repair/authorized-repair-diff-manifest.json` | RW3 新建 | before/after source hash、diff hash、target lines、编辑时间 |
| `v26/w4/repair/authorized-repair-binding.json` | gate 后新建 | 因 run-internal label impossible 而使用的 sidecar binding |
| `docs/reviews/v26-w4-authorized-repair-closeout-2026-12-05.md` | gate 后新建 | 唯一 closeout；红绿都必须写 |
| `v26/w4/README.md`、`docs/reviews/v26-w4-conformance-matrix-2026-12-05.md`、`docs/reviews/v26-w4-deviation-ledger-2026-12-05.md` | green 后 append/update | 只更新状态与新增授权修复段落；不得 erase/redact 历史 red 事实 |
| `v26/w4/evidence/w4-<new-run-id>/` | gate 自动生成 | O_EXCL immutable；不得改写旧 run |
| `v26/w4/handoff/w4-to-w5.json` | gate 自动覆盖 | RW0 必须先备份当前 singleton handoff |
| `prompt-exports/v26-w4-repair-backup-<ts>/`、`prompt-exports/v26-w4-repair-test-output-<ts>/` | 新建 | 本地 safety/scratch，永不提交 |

### 4.2 禁止写入

`checks.py`、`matrix.py`、`run_checks.py`、`evidence.py`、`inverse_matrix.py`、SQL 030–033、fixtures/manifests、contracts/designs/既有 master plan、`v26/w2/**`、`v26/w3/**`、根 `pyproject.toml`/`uv.lock`、旧 evidence run、 unrelated dirty files。除非 green 后按 RW7 需要更新 README/conformance/deviation/handoff，不得触碰任何其他文档。

### 4.3 执行角色

- Lane B producer owner：唯一允许编辑 `concurrency.py` 的 writer；不得并行运行其他 Lane B 修复 worker。
- Lane C consumer owner：只读复核 fail-closed consumer 未被修改，并复核 T1/T2/T3 结果；不得编辑 `checks.py`。
- Coordinator：备份、hash、test runner、一次 gate、classification、closeout、staging audit/commit。
- 禁止并行实施 agent；禁止 control-plane worker 在 gate 启动后写源码。gate 启动前必须确认工作区源码 frozen。

---

## 5. 测试计划（6 个修复测试 + 1 个非计数的 green-path preflight）

测试均为独立可执行脚本，运行方式 `uv run --frozen python <script>`，退出码 0=pass、1=semantic/assertion fail、2=infrastructure/bootstrap fail。不得用 pytest 收集副作用；不得联网、不得真实 provider IO。live E2E 使用 copied scratch PostgreSQL 18.4 与现有 W4 harness bootstrap，输出写入 `prompt-exports/v26-w4-repair-test-output-<ts>/`，不得写 evidence run。覆盖多个测试 ID 的脚本必须逐项输出 `RESULT <ID> PASS|FAIL`（例如 `RESULT T1 PASS`），最后才输出 aggregate `RESULT PASS|FAIL`；partial failure 不得被单行 aggregate 掩盖。

### T1 — Lane C negative pin（frozen evidence，offline）

**目的**：钉住旧形状仍被 Lane C 拒绝，防止把 Lane C 放宽或把测试变成恒真。

- 输入：`141521/W4-02/000082..000101.json` 全部 20 份 intent envelope。
- 对每份原样 lane_b_result 调用 `W4CheckRunner._schedule_semantics("intent-vs-seal", ...)`；runner 实例可用 `W4CheckRunner.__new__(W4CheckRunner)` 创建，禁止启动 scratch PG。该捷径只在 RW0 重新确认 §2.1 的 staticmethod/无实例状态事实后允许；若复核发现 intent/append 路径依赖 `__init__` state，这是测试构造失败，不是第二语义 blocker，必须停止且不得编辑。
- 20/20 必须 state=`fail`，false flags exactly `["active_status_matrix_exact"]`；其他 semantics flags 必须 true。
- mutation fail-closed matrix：先按 T2 规则把 provenance 补入深拷贝，确认 unmutated positive copy pass；再至少在 `000082`（COMMIT）与 `000092`（ROLLBACK）上，对四 status × 四类 mutation（删 `evidence_origin`、删 `fixture_injected`、origin 改 `runtime_transition`、`fixture_injected` 改 false）调用同一 consumer。每个 mutant 必须 state=`fail` 且 false flags exactly `["active_status_matrix_exact"]`。不得对原始缺键 envelope 做“删除” mutation（那会是 no-op 假阴性测试）。
- 若原样 envelope 在修复前已经 pass，说明 Lane C/输入理解漂移：立即停止，不得编辑。

### T2 — same-envelope positive control（frozen evidence，offline）

**目的**：证明同一 envelope 仅从 raw item 补传两键即可通过现有 Lane C 检查，支持单缺陷假设。

- 对同样 20 份 envelope 深拷贝；对每个 active status 将 `lane_b_result.scan_matrix[status]` 的两键复制进 `evaluation.active_status_scan_matrix[status]`。
- 20/20 必须 state=`pass`、false flags empty。
- 若任一 envelope 不 pass，说明存在第二个语义 blocker；立即停止，不得编辑 `concurrency.py`。

### T3 — producer serialization/round-trip（live narrow E2E）

**目的**：证明真实 producer 输出的 evaluation matrix 在 JSON round-trip 后仍保留 provenance，不是只存在于 Python object。

- 在 T4 同一 scratch bootstrap 中收集修复后的 intent-vs-seal COMMIT/ROLLBACK envelope。
- `json.loads(json.dumps(evaluation.active_status_scan_matrix))` 后逐 status 断言：key set exactly `{defer_exact,scan_counts_complete,episode_remains_unsealed,evidence_origin,fixture_injected}`；`evidence_origin=="fixture_injected"`；`fixture_injected is True`；三语义布尔为 bool；没有任何额外键。
- 同时断言 evaluation 三语义键与 raw scan item 对应值一致，两 provenance 键与 raw item 完全相同。
- 修复前 producer output 的 key set 应只有三键；`--expect red-baseline` 把这一点作为预期红色证据确认，`--expect green` 则必须观察到五键完整 round-trip。

### T4 — intent-vs-seal COMMIT/ROLLBACK narrow E2E（live scratch）

**目的**：在真实 schedule 路径上证明修复，而不是只用 frozen evidence。

- 使用 `W4CheckRunner` 现有 bootstrap/start/close 和 `_call_laneb_schedule` 私有集成路径；不得复制/改写 Lane C gate，不得修改 harness 来迁就测试。精确 bootstrap 模板：

  ```python
  evidence = EvidenceLog("v26-w4-repair-narrow-e2e", repo_root=REPO_ROOT, metadata={"kind": "repair_test"})
  runner = W4CheckRunner(w4_dir=W4_DIR, repo_root=REPO_ROOT, run_id=f"repair-narrow-{run_tag}", evidence=evidence)
  try:
      runner.start()
      # assert copied libpq available, Lane A SQL installed, no bootstrap runtime.errors
      module = importlib.import_module("harness.concurrency")
      result = runner._call_laneb_schedule(
          module,
          name="intent-vs-seal",
          iteration=<n>,
          release="commit",  # or "rollback"
          schedule_kwargs={"fiber_id": <unique>, "episode_id": <unique>},
          pass_release_argument=True,
          reset=True,
      )
  finally:
      runner.close()
  ```

- 每个 release（COMMIT/ROLLBACK）执行至少 1 个 valid intent-vs-seal iteration；使用唯一 test fiber/episode id，并保留 `_call_laneb_schedule` 默认 `reset=True` 语义，逐次重置/重种 scratch state。不得为了省时间关闭 reset。
- 对每个 envelope 断言 `attempt_kind=="valid"`、`status=="observed"`、`failure is None`、`evaluation` 为 object；随后断言 Lane C `_schedule_semantics` 在 green 模式 pass、post-commit observer 形状存在且 `active_status_matrix_exact` 不再出现在 false flags。若 `status=="infrastructure_error"` 或 `attempt_kind=="infrastructure_error"`，按 infrastructure 路径处理，不得当 semantic red/green。
- red-baseline 模式必须显示 false flags exactly `["active_status_matrix_exact"]`；green 模式必须无 false flags。模式由显式 CLI flag `--expect red-baseline` 或 `--expect green` 选择；禁止默认模式含糊。在 `--expect red-baseline` 下，`RESULT T3/T4 PASS` 的含义是“预期红色基线被证实”，不是修复已生效；在 `--expect green` 下同一 RESULT 才表示修复后 producer/semantics 通过。输出 artifact 必须记录 mode，避免误读。
- infrastructure failure 不是 semantic pass/fail。同一模式最多总计 2 次 bootstrap/schedule 尝试且全部记录；两次仍 infrastructure failure 则 exit 2 并停止，不得把 timeout 当 valid/semantic iteration，也不得调查/修复 intermittent timeout。

### T5 — append-vs-seal 与 runtime-role regression（offline + live）

**目的**：证明改动不改变 append comparator、runtime role boundary 或其他 intent semantics。

- offline 部分：用 `141521/W4-02/000002..000021.json` 的 20 份 append-vs-seal envelope（`000002..000011` COMMIT、`000012..000021` ROLLBACK）验证 `_schedule_semantics("append-vs-seal", ...)` 仍 pass，并用 `_runtime_role_evaluation` 验证 runtime role observations 与冻结期望一致。
- live 部分：在同一 scratch bootstrap 至少执行 append-vs-seal COMMIT/ROLLBACK 各 1 个 valid iteration；这些 envelope 不含 `active_status_scan_matrix`，但必须 pass schedule semantics。
- 对 append/intent 全部 live envelopes 断言 runtime roles exact：append `w4_owner×3 + w4_fixture×1`；intent `w4_owner×2 + w4_fixture×1`；不得新增 unauthorized runtime role，也不得改变 construct cell 的 role expectation outcome。
- 对 append drain-chain nested facts（release causality、roster/selection、reverse edge、post-seal reject）不得出现修复前后语义回退。

### T6 — infrastructure accounting pin（frozen evidence，offline）

**目的**：确保 intermittent inverse-error timeout 继续按 infrastructure 记账，不被转化为 pass、valid iteration 或 semantic fail。

RW0 必须先从 frozen JSON 独立重导出下列 oracle 值并写入测试输出；若任何值与本计划不符，这是测试 oracle/evidence 漂移，按停止条件处理，不得把它误报为第二语义 blocker：

- `140531` summary：`concurrency_lane.infrastructure_error_count==1`；`inverse-error-lock-retention:ROLLBACK` 在 compact `schedules.json` 中 `valid_count==7`、`complete is false`、`stopped_on.reason == "timed out waiting for B.B-consume"`。
- `140531/W4-02/000001.json` 中 `authority_lock_retained_through_failure_commit` rollback observed `valid_count==7`、`series_complete is false`。
- `140531` explicit fail cells 按 schedule 归因不得包含 inverse-error timeout series；所有 explicit fail 归因应限于 intent-vs-seal 缺陷传播，timeout 不得伪装成 semantic fail。
- `141521` summary：`infrastructure_error_count==0` 且 unexpected missing=0。

### T7 — green-path preflight（只读、非语义修复测试）

**目的**：在消耗唯一 gate 前降低 green-path 未实测风险；不计入 6 个修复测试数量。

- 静态只读调用/模拟 `evidence_derived_sealed_rosters`：不得直接使用 compact `schedules.json`；必须把 `141521/W4-02/000002..000021.json` 的 full `lane_b_result` 按 runtime shape 重建为 append-vs-seal COMMIT/ROLLBACK series `results`，确认每 branch 首个 roster 非空。
- 静态复核 green rule：preauthorized missing 不计 unexpected；green 需要无 explicit fail/unexpected/schema/hard failure。
- 复核 `build_w5_handoff` green branch 所需 inputs 在当前源码中存在；只报告风险，不得修改 `run_checks.py`。
- T7 结果必须显式二分：**confirmed failure**（例如 guaranteed exception、roster 在 frozen facts 下仍必然为空）→ gate 前停止；**inconclusive**（离线不能完全证明真实 green path）→ 不停止，作为剩余风险写入 preflight/closeout。不得把“无法完全验证”误报为 confirmed defect。

---

## 6. 执行工作项

### RW0 — freeze、backup、baseline inventory（Coordinator）

1. 记录当前 UTC timestamp、PID、git status；确认无并行 W4 writer。
2. 复验 §2.2 hashes。任一 hash 不匹配即停止，不编辑。
3. 在 `prompt-exports/v26-w4-repair-backup-<ts>/` 备份：`concurrency.py`、`checks.py`、`matrix.py`、`run_checks.py`、当前 `v26/w4/handoff/w4-to-w5.json`、README/conformance/deviation 的当前副本；写 `SHA256SUMS` 与 `MANIFEST.json`（源路径、hash、size、mtime、备份路径）。另将当前 handoff 的 byte-identical 副本写入 `v26/w4/repair/pre-repair-handoff-w4-to-w5.json` 并记录 hash，作为会随 green commit 保留的窄证据。
4. 确认 `prompt-exports` 被 gitignore；除上一条明确命名的 permanent handoff copy 外，不得把 backup 放入 `v26/w4`。
5. 盘点 `v26/w4/evidence` 最新 run id，记录 140531/141521 immutable hashes；禁止改写。
6. 静态复核 `_controlled_probe_attribution`/`_connection_close_rows` 仍为 staticmethod，且 intent/append 的 `_schedule_semantics`/`_runtime_role_evaluation` 路径不读 `__init__` state；若不复成立，这是 offline test-construction blocker，停止且不编辑。
7. 从 frozen JSON 独立重导出 T6 所有 oracle 数值/字符串，确认与本计划一致；不一致则停止为 evidence/test-oracle drift。
8. 只读确认目标 comprehension trailing comma 仍存在（hash 匹配时应必然成立）；若源码形状与 §2.1 不符，停止。

**完成条件**：hash 全部匹配、backup 完整可恢复、无并行 writer、test-construction 与 T6 oracle preflight 通过。否则停止。

### RW1 — authoring + offline frozen-evidence baseline（Coordinator/Lane C read-only）

1. 新建 `v26/w4/repair/` 四个脚本；先写测试，不改 `concurrency.py`。
2. 运行 T1/T2/T5-offline/T6：
   - T1 必须全部 red-as-expected；
   - T2 必须全部 pass-after-provenance-copy；
   - T5-offline 必须 pass；
   - T6 必须 pass。
3. 任一结果不符合即停止；不得进入 RW3。

### RW2 — pre-edit narrow E2E red baseline（Lane B read-only execution）

1. 运行 `intent_append_narrow_e2e.py --expect red-baseline`。
2. 期望：intent COMMIT/ROLLBACK 至少各 1 valid iteration，false flags exactly `["active_status_matrix_exact"]`；T3 serialization key set 缺两键；append regression pass；runtime roles exact。
3. 若 pre-edit false flags 为空、出现额外 false flag、append/role regression fail、bootstrap impossible without forbidden edits，立即停止。
4. 输出保存到 `prompt-exports/v26-w4-repair-test-output-<ts>/red-baseline.json`；不得写 evidence。

### RW3 — exact edit（Lane B producer owner）

1. 在编辑前再次 hash `concurrency.py` 并与 §2.2 比对。
2. 只在 `evaluation["active_status_scan_matrix"]` 内层 dict 中添加 §0.2 两行。
3. 禁止 reformat、import reorder、helper extraction、comment churn、type refactor、额外键、`.get()`、默认值、其他语义改动。value position 禁止 literal `"fixture_injected"`/`True` 补造；必须引用同一个 `item`。
4. 编辑后立即把 before/after copies 保存在 backup scratch，并将 unified diff 写入 `v26/w4/repair/authorized-repair.diff`，把 before/after source SHA-256、diff SHA-256、目标行号、UTC 时间写入 `v26/w4/repair/authorized-repair-diff-manifest.json`。diff 必须只包含两行新增（上下文行不计变更）；因 §2.1 已确认 trailing comma，若实际 diff 需要修改既有行即停止。

### RW4 — post-edit narrow verification（Coordinator）

1. 源码 frozen 后运行 offline 脚本：T1 对原始 frozen evidence 仍 red-as-expected；T2/T5-offline/T6 pass。
2. 运行 `intent_append_narrow_e2e.py --expect green`：T3/T4/T5-live 全 pass。
3. 对 post-edit `concurrency.py` 记录 SHA-256；除该文件与 `v26/w4/repair/` 新脚本外不得出现本任务造成的源码改动。
4. 任一 semantic failure：停止，不跑 authoritative gate，不二次修复。infrastructure failure 按 T4 规则最多两次尝试；仍 infrastructure failure 则停止并写 `PRE-GATE-STOP` closeout（cause=infrastructure）；此时 authoritative gate 尚未消耗，不得把它记录成 RED-INFRA gate outcome。

### RW5 — pre-gate checklist（Coordinator + Lane C read-only）

消耗唯一 gate 前逐项确认：

- [ ] exact diff 仍只有两行；
- [ ] `checks.py`/`matrix.py`/`run_checks.py` hash 未变；
- [ ] T1/T2/T5/T6 offline pass，T3/T4/T5 live green pass；
- [ ] T7 green-path preflight 无 confirmed failure；inconclusive 项已记录为风险；
- [ ] 当前 handoff 已备份，接受 gate 将覆盖 singleton handoff；
- [ ] 旧 evidence immutable，未改写；
- [ ] 无并行 writer，gate 期间冻结全部源码；
- [ ] 运行环境使用仓库根 `uv run --frozen`；
- [ ] 本次只允许一次完整 gate；任何 red 都停止。

### RW6 — exactly one authoritative gate（Coordinator）

执行且只执行一次：

```bash
uv run --frozen python v26/w4/run_checks.py
```

- 捕获完整 stdout/stderr 到 `prompt-exports/v26-w4-repair-test-output-<ts>/gate.stdout.log` 与 `gate.stderr.log`；不得 interactive retry。
- 记录 exit code、new run id、summary path/hash、handoff path/hash、cell counts、unexpected missing、schema/evidence errors、infrastructure errors、hard assertion states。
- 不得修改 run 内 evidence；不得删除/覆盖旧 run。
- 若进程未能创建 run/summary，按 NOT-RUN/RED-INFRA closeout；不得自动重跑。

### RW7 — classification + closeout + conditional commit（Coordinator）

先写 sidecar `v26/w4/repair/authorized-repair-binding.json`：

```json
{
  "classification": "authorized_repair",
  "authorization": "docs/reviews/v26-w4-harness-repair-authorization-2026-12-05.md",
  "plan": "docs/plans/v26-w4-harness-repair-plan-2026-12-05.md",
  "run_id": "<new-run-id>",
  "gate_outcome_class": "<GREEN|RED-SEMANTIC|RED-INFRA|RED-MIXED|RED-SHAPE|RED-ANOMALY|NOT-RUN>",
  "summary_sha256": "<summary hash>",
  "handoff_sha256": "<handoff hash>",
  "gate_command": "uv run --frozen python v26/w4/run_checks.py",
  "repair_diff": "v26/w4/repair/authorized-repair.diff",
  "repair_diff_sha256": "<diff hash>",
  "pre_repair_concurrency_sha256": "43cf22507a3f844bf1fe1a1c190b43e205dbc762f930e634be17078758756482",
  "post_repair_concurrency_sha256": "<post-edit hash>",
  "run_internal_machine_label": "missing_not_implemented_under_authorization",
  "diagnostic_run_not_authoritative": "w4-20261205T141521Z-82917x493000"
}
```

然后按 §7 分类写 `docs/reviews/v26-w4-authorized-repair-closeout-2026-12-05.md`。若停止发生在 RW6 前、尚未消耗 gate，则不写 run binding sidecar；closeout 使用 `outcome_class="PRE-GATE-STOP"`，明确 gate 未消耗、run id 不存在、后续是否重新授权由 owner 决定。pre-gate stop 不自动转化为第二次修复或测试重写循环。

**green path only**：

1. append/update README、conformance matrix、deviation ledger：新 run 明确标为 `authorized_repair`；`140531` 保持前次 authorized frozen-tree red，`141521` 保持 diagnostic/infrastructure confirmation；green 仅 `pass_green_spike_only`；preauthorized missing 仍 open；W5 只能按新 green handoff 的边界继续评估，不自动启动。
2. handoff 已被 gate 覆盖为 green 版本；closeout 记录 backup hash 与新 hash。
3. 按仓库纪律准备提交，但必须按路径暂存并审计：不得 `git add -A`/`git add .`；不得把 `prompt-exports`、backup、test output、unrelated dirty files 纳入。由于 `v26/w4/` 首次提交且 evidence 约 1.6G，先用 `git status --short v26/w4`、`git check-ignore`、`du -sh` 和暂存后 `git diff --cached --stat` 审计，确认只含 W4 里程碑产物与不可变证据。允许使用明确路径 `git add v26/w4`，但前提是 backup/output 不在其中且暂存审计无异常；否则逐项缩窄。不得为了制造 diff baseline 而先提交 red/incomplete W4；因此 git history 中 `concurrency.py` 将表现为首次新增，不能单独证明 minimality。永久 minimality 证据是已纳入暂存范围的 `v26/w4/repair/authorized-repair.diff` 与 diff manifest，closeout 必须明确这一点。
4. commit message 遵循 `<版本>: <祈使句摘要>`，建议 `v26: close W4 spike gate with authorized harness repair`。不得 `--no-verify`。
5. push 按 AGENTS.md；若 push 被拒绝或分叉，停止并按仓库规则处理，不 force。

**red path（含 `RED-SEMANTIC`/`RED-INFRA`/`RED-MIXED`/`RED-SHAPE`/`RED-ANOMALY`/`NOT-RUN`）**：仍必须先写 sidecar（其中 `gate_outcome_class` 记录实际分类）并写 closeout（含 evidence/run/hash/classification/停止声明）；不更新 green 状态、不改 README/conformance/deviation 为 green、不提交、不推送、不还原源码、不删除 evidence。`RED-ANOMALY` 明确并入此红色收尾路径，等待 owner 后续裁决，不得因 fail=0/infra=0 而自行当 green。

### RW8 — final report（Coordinator）

报告必须包含：plan 已执行/停止位置、exact diff hash、六项测试结果、preflight 结果、gate command/run id/exit/code hashes、green/red classification、closeout 路径、commit hash（仅 green 且已提交时）、所有 missing/风险项。不得声称超出证据的结论。

---

## 7. Gate classification table

| classification | 判定 | 行动 |
|---|---|---|
| `GREEN` | summary `result=="pass"`，§0.3 全部满足 | green closeout + conditional commit |
| `RED-SEMANTIC` | result fail，infrastructure error count 0，存在 explicit fail cells、unexpected missing、hard fail/missing 或语义 result reasons | red closeout，停止 |
| `RED-INFRA` | result fail 且 `concurrency_lane.infrastructure_error_count>0`，无独立 semantic fail 证据；或 timeout 导致 iteration/inventory 不完整 | red closeout，停止；不调查 timeout、不额外 rerun |
| `RED-MIXED` | infrastructure errors 与独立 semantic fail 同时存在 | red closeout，停止；不得拆成第二次修复 |
| `RED-SHAPE` | schema errors、evidence write errors、artifact shape invalid（含 summary pass 但 handoff 不是 `pass_green_spike_only` 或 sealed rosters 为空），或 summary/handoff 无法信任 | red closeout，停止 |
| `RED-ANOMALY` | explicit fail=0 且 infra=0，但 emitted preauthorized missing set 不是 exactly `W4-MISS-04/06/08/09/10/15/16/17/18`，或出现本表无法归因的 result/pass-shape drift | red/anomaly closeout，停止；不得自动当 green |
| `NOT-RUN` | 命令无法启动或在 run/summary artifact 形成前失败 | red/infra closeout，停止；是否消耗授权由 owner 后续裁决，本计划不自动给第二次 |

优先级：若同时满足多类，按 `RED-SHAPE` > `RED-MIXED` > `RED-ANOMALY` > `RED-INFRA` > `RED-SEMANTIC` 记录主分类，并列出全部 contributing classes。所有非 GREEN 的最终动作相同：停止。

---

## 8. Missing / explicit limitations（不得静默消音）

| id | 项 | 处理 |
|---|---|---|
| M1 | run-internal machine-readable `authorized_repair` 字段/enum 不存在；修改 `run_checks.py` 或 evidence schema 超出授权 | **missing**；用 RW7 sidecar + closeout/docs 外部分类，文件内 `run_internal_machine_label` 明示 missing |
| M2 | RED-INFRA 是否“消耗”唯一 gate 没有独立于授权文本的新 owner 书面确认 | 按授权语句“若 gate 仍红：停止”执行：**消耗，停止**；不得自行争取第二次 |
| M3 | sidecar binding 是否足以满足“明确 `authorized_repair` 标签”的 owner 期望 | 授权未给可实现的 run-internal 位置；本计划采用最佳可行外部 binding，并在 closeout 标明限制 |
| M4 | green-path `build_w5_handoff` 从未真实端到端通过 | T7 只读预检降低风险；若 gate 暴露 defect，本授权不修复 |
| M5 | singleton handoff 每次覆盖 | 不修；RW0 备份，closeout 记录前后 hash |
| M6 | intermittent inverse-error timeout 根因未知 | 不调查、不修复；若复发即 RED-INFRA/RED-MIXED 停止 |
| M7 | `repair_rerun_count` summary 字段目前固定 0，本授权不得改 schema | 不改；closeout 解释该字段不能作为本次授权修复计数证据 |
| M8 | W4 首次提交包含约 1.6G immutable evidence（tar+gzip 粗估约 95 MiB，非 git pack 精确值），push 体量/时间未知 | green commit 前必须审计；不得因此擅自省略 evidence 或宽 add 无关文件 |
| M9 | 正式版 nested schema/round-trip contract 未实现 | 后续工作，不属于本次 spike repair |
| M10 | post-commit observer cell 独立性不足 | 已在 DEV-W4-33 记录；本次不修，不得把 green 外推为独立投影证明 |
| M11 | exact live E2E 运行时长未知 | 预算上按长任务处理；不得为省时间减少 required iterations/assertions |
| M12 | 因 W4 无 git baseline，green commit 的 git history 不能把 `concurrency.py` 显示为两行变更 | 不先提交 red baseline；以 `authorized-repair.diff` + diff manifest + sidecar/closeout 作为永久 minimality 证据 |

---

## 9. Hard stop conditions（任一触发即停止）

1. RW0 hash 与 §2.2 不匹配，或检测到并行 writer/control-plane 写源码；
2. 无法在无 forbidden edit 的情况下备份 handoff 或创建 backup manifest；
3. RW0 发现 offline test-construction 前提不成立（staticmethod/no-instance-state 复核失败）或 T6 evidence oracle drift；
4. T1 pre-edit frozen envelopes 不表现为唯一 false flag `active_status_matrix_exact`；
5. T2 same-envelope provenance copy 不能 20/20 pass（说明可能存在第二 blocker）；
6. pre-edit narrow E2E false flags 不 exactly `["active_status_matrix_exact"]`，或 append/role regression 已 fail；
7. exact diff 不是仅两行新增，或需要修改任何 forbidden file；
8. post-edit 任一 semantic test fail；
9. T7 发现 confirmed green-path failure；
10. gate 非 GREEN（含 infrastructure/shape/mixed/anomaly/not-run）；
11. 任何人要求 retry semantic failure、改写旧 evidence、放宽 Lane C、修 timeout/handoff/schema、启动 W5 或做 scope expansion。

停止后允许做的唯一事情：保留现场、写 closeout/报告、按授权边界说明证据。禁止自动 revert exact edit；是否回滚由 owner 后续决定，因为红路径也需要保留失败现场供审计。

---

## 10. Acceptance checklist for Orchestrate completion

- [ ] 本计划被逐条执行，未发生 scope expansion；
- [ ] 若进入 RW3，`concurrency.py` diff 只有两行 provenance pass-through；若之前停止，closeout 明确未编辑；
- [ ] 6 个修复测试全部按预期通过，或 closeout 明确在哪一项 pre-gate stop；T7 preflight 已执行或明确停止原因；
- [ ] 若进入 RW6，恰好一次 authoritative gate 被消耗；若 pre-gate stop，closeout 明确 gate 未消耗且无 run binding；
- [ ] 新 run evidence immutable 且 hash 记录（pre-gate stop 时此项 not-applicable 并说明原因）；
- [ ] closeout 明确 `authorized_repair`、run id、summary/handoff hash、green/red classification、停止/收尾决策；
- [ ] `141521` 分类未被改写；
- [ ] green 时 README/conformance/deviation/handoff 已更新且按路径审计后 commit/push；red 时未提交未推送；
- [ ] 未关闭任何 preauthorized missing，未声称生产批准；
- [ ] 所有 missing/limitations 在 closeout 中仍可见。

---

## 11. 执行前最终提醒

这份计划的正确性依赖于“单一 evidence-shape 缺陷”假设。T2 是进入编辑前最后的廉价反证点；一旦它失败，说明授权的前提不再成立，必须停止而不是扩大修复。即使所有窄测试转绿，authoritative gate 仍是唯一判定；任何局部 pass 都不能替代 `RESULT PASS`。green 也只是 spike-grade `pass_green_spike_only`。
