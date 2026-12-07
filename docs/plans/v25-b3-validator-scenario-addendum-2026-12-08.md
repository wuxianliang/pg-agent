# V25 B3 validator-scenario semantic addendum 实施计划

日期：2026-12-08
状态：implementation-ready plan；本文件只授权后续实施，不在本 Deep Plan 中实施代码
唯一交付物：本计划文件

## 0. Authority、适用范围与工具降级

### 0.1 Authority

本 addendum 是 `docs/reviews/v25-focused-final-review-2026-12-08.md` B3 最小修复路径 2 的**显式协调者批准**：接受 input-driven / validator refusal 作为若干 pre-spawn stage 的合法 fault model，并相应修订 E2 fault-injection 语义。它不是悄悄缩减 `docs/plans/v25-external-execution-core-implementation-plan-2026-12-07.md` §5.5，也不授权通过删除 negative、删除 declaration、降低 expected 或伪造 runtime hook 来变绿。

权威输入：

- focused review B3：`docs/reviews/v25-focused-final-review-2026-12-08.md:75-131`
- focused review F2：`docs/reviews/v25-focused-final-review-2026-12-08.md:215-227`
- focused review 最小修复路径：`docs/reviews/v25-focused-final-review-2026-12-08.md:255-262`
- 原实施计划 §5.5：`docs/plans/v25-external-execution-core-implementation-plan-2026-12-07.md:212-256`
- 原 E2 退出判据：`docs/plans/v25-external-execution-core-implementation-plan-2026-12-07.md:517-526`
- 当前实现：`v25/process/src/faults.rs`、`v25/process/src/bin/v25_process_conformance.rs`

本文中的 `file:line` 引用均针对 addendum 前的 committed implementation baseline `32e1732e87cfd36631dbbd4b174ef4a7962def6b`；当前 git HEAD 可能已包含本计划文档本身，但代码、vectors 与 conformance artifacts 的引用仍以该 implementation state 为准。实施后行号可漂移，语义引用不变。

### 0.2 Context Builder 降级记录

按 Deep Plan 流程曾两次调用 RepoPrompt `context_builder(response_type="plan", export_response=true)`。两次均在 provider/response 开始前失败，错误均为：

`Context Builder discovery finished without its MCP route`

协调者随后明确指示停止重试 Context Builder / Oracle，直接使用已核实证据完成计划。因此本计划**不声称**完成 Context Builder plan pass 或 Oracle/design-agent review；它是对权威 review、原计划、当前源码、vectors、committed artifacts 与 provenance 文件直接核验后的实施计划。此工具降级不放宽任何验收条件。

### 0.3 硬边界

- 不恢复旧 V25 大工程；E4b 仍 blocked。
- 不授权 production seam、PostgreSQL adapter、daemon/session、真实 provider、真实网络、真实数据库、V24/V26 物理复用、parity/shadow/UI compatibility 或生产批准。
- 不得修改 `docs/designs/**`、其他 `docs/plans/**`、`.loopx/**`、V26 production seam、PostgreSQL adapter、真实 provider/network/database。
- 本计划本身不实施代码；后续实施只能在本文列出的独占路径内工作。
- 不为变绿删除 vector、删除 declaration、减少 negative、改 expected、跳过 gate、绕过 hook、使用 `git add -A/.`、force-push 或 `--no-verify`。

## 1. Goal

关闭 B3 的结构性 false-green：把 E2 fault coverage 诚实拆成真实 runtime injection 与 input-driven validator scenario 两类，修正 `frame.encode` action 语义，退役从未存在的 `argv.build`/`env.build` stage 名，保留全部 39 个 vectors 与 50 个 fault declarations，并让 E2 只有在两类 required coverage 都 complete 时才 exit 0。

同时关闭 F2：把 M1–M4 repair evidence/README 的 provenance 从 uncommitted/base `3274e48` 修正为 committed `55de3e4`，刷新最终 run id 与 artifact digest；旧表只能作为明确标记 superseded 的 intermediate evidence 保留。

## 2. Current-state diagnosis

### 2.1 已核实 blocker 事实

1. `argv.build` / `env.build` 不是真实 runtime stage。`v25/process/src/bin/v25_process_conformance.rs:1327-1354` 构造 argv/env tampered descriptor，但传入原 fixture 的 `ArtifactRef`；拒绝发生在 `verify_artifact_ref_binding` 的 descriptor digest/binding 校验，而不是 argv/env 构建阶段。实际 binding 校验在 `v25/process/src/artifact.rs:229-242`。
2. `frame.encode/exceed_stdout` action 错配。`v25/process/src/bin/v25_process_conformance.rs:727-741` 用 1 MiB input 使 constructor/request encode 拒绝，却消费 `exceed_stdout`；真正 stdout cap injection 在 `:742-755` 发生并正确消费 `stdout.read/exceed_stdout`。真实 request cap 在 `v25/process/src/frame.rs:99-105`。
3. `descriptor.load` / `descriptor.validate` / `artifact.resolve` 也是 pre-spawn parser/validator/preflight 覆盖，不是 executor runtime 内部 hook。descriptor parser/validator 见 `v25/process/src/descriptor.rs:260-367` 与 `:476-542`；executable-mode preflight refusal 见 `v25/process/src/profile.rs:254-299`。
4. 当前 `v25/process/conformance/e2_fault_injection_report.json` 仍声称 `consumption_mode="observed_runtime_effect_only"`、schema `v25-process-fault-report-v2`、20/20 rows `injection_covered`；这是 focused review 判定的局部结构性假绿。
5. `docs/reviews/v25-b2-b3-repair-2026-12-07.md:67-72` 已承认六个 pre-spawn 构造点不是 executor runtime 内部 hook，但当时为了保留 §5.5 20 点而继续记为 injection。

### 2.2 现有 controller/vector 事实

- `v25/process/src/faults.rs:16-40` 把原 §5.5 的 20 个点全部定义为 required injection points。
- `faults.rs:41-72` 定义 30 个 closed actions；当前 vectors 使用全部 30 个。
- `faults.rs:139-149` 当前以 `at` 唯一；`faults.rs:172-218` 实施按声明顺序、one-shot consumption、wrong-order/action mismatch/unconsumed fail。
- vector exact shape 仍由 `v25/core/src/conformance.rs:328-416` 冻结：`faults` 中每个 object 只有 `at/action/args` 三键；当前 E2 的 `args` 全为 `{}`。**本 addendum 不改变这个 object shape，也不给 vector/fault object 增加 category 字段。**
- 当前 `v25/process/vectors/e2_vectors.json` 有 39 vectors、50 declarations。类别不是 vector schema 字段；实施后的 coverage class 由 stage membership 派生并序列化在 report/consumption 中。

### 2.3 当前 provenance drift

- `docs/reviews/v25-m1-m4-repair-evidence-2026-12-08.md:9-10` 与 `:224` 仍称 evidence 对应 uncommitted working tree、base/HEAD `3274e48`；M1–M4 implementation 已 committed 为 `55de3e40a83455cc75574a208962f3c1d8de770f`（`55de3e4`）。
- 当前 committed receipts/run ids：
  - E1 `E1-20261207T131146Z-local`，receipt sha256 `896d97b0d7eaf17ae3c334347c41f034dfba4568aa85f2584a6bc84bffeb1775`；
  - E2 `E2-20261207T131147Z-local`，receipt sha256 `fe63bd59565205b90e377ef6edfa473567a3587fadb62fd3be90061d01e6ed51`；
  - E3 `E3-20261207T131151Z-local`，receipt sha256 `b72c3f0759061f79487c43bf2d5369eadced42b2a518f02f1de620e390e4ba00`。
- `v25/process/README.md:3` 与 `:120-130` 仍描述旧 mixed injection semantics；`v25/core/README.md:3` 与 `v25/owner/README.md:3` 仍引用旧 run ids；`v25/owner/README.md:67-75` 的 digest table 与 committed artifacts 不一致。

## 3. Normative semantic revision

### 3.1 两类 coverage 严格分离

实施后只有以下两类 required coverage：

1. `runtime_injection_covered`
   - 只能来自 executor/process runtime 内的真实 instrumentation；若 conformance harness 参与，它只能安装/触发该 instrumentation，coverage 仍必须由 runtime boundary 的 exact effect 证明；fixture/input selection alone 不算；
   - runner 必须观察到 exact runtime effect predicate 后才能 consume；
   - 例：pipe boundary corruption/over-cap、deadline/exit/reap/process-group lifecycle event、spawn exec-error pipe、artifact/runtime verify hook、spawn.before hook、cleanup verification injection、response decode/classify boundary mutation。
2. `validator_scenario_coverage`
   - 只用于 input-driven pre-spawn parser/constructor/descriptor-binding/artifact-resolution negative；
   - runner 必须观察到该 scenario 的 exact refusal predicate；
   - 不得计入 `runtime_injection_covered`，也不得把这类 consumption 描述成 `observed_runtime_effect_only`。

第三类非-required evidence 命名为 `supplemental_scenario_coverage`：fixture-selected malformed response、additional strict-JSON negatives、natural lifecycle/input-selected negatives、补充 stderr/decode suite 等可以保留为证据，但**永远不能满足任一 required point**。它不是第三类 required coverage，只是防止现有语义证据丢失。

### 3.2 Required runtime injection points

原 20 点中，以下 14 点保留为 required runtime injection points：

| required runtime injection point | 真实 runtime/instrumentation 依据 |
|---|---|
| `artifact.verify` | executor preflight 内 artifact verification hook / digest failure effect |
| `runtime.verify` | executor preflight 内 runtime verification + post-hook re-verification effect |
| `spawn.before` | executor 在 `run_one_shot` 前触发 hook；extra-fd 与 artifact replacement effect |
| `spawn.exec_error_pipe` | spawn/exec error-pipe target-not-started effect |
| `stdin.write` | pipe-write boundary byte corruption effect |
| `stdout.read` | pipe-read boundary over-cap / hold-open effect |
| `stderr.read` | pipe-read boundary corruption / over-cap effect |
| `deadline.wait` | runtime pump deadline expiry effect |
| `child.exit` | real child exit code/signal observation effect |
| `child.reap` | reap lifecycle failure/timeout effect |
| `process_group.kill` | process-group kill / survivor lifecycle effect |
| `cleanup.verify` | cleanup verification unproven/failure effect |
| `response.decode` | exact response bytes mutation immediately before strict decode |
| `response.classify` | exact classification input mutation at classify boundary |

这 14 点要求 `kind="runtime_injection"` 的 consumption。`supplemental_scenario_coverage` 不得满足它们。

### 3.3 Required validator scenario points

以下 5 点构成 required validator scenario points：

| required validator scenario point | 语义 |
|---|---|
| `descriptor.load` | descriptor input load/strict parse boundary |
| `descriptor.validate` | descriptor object/schema/semantic validation boundary |
| `artifact.resolve` | executor preflight 中 artifact mode/resolution refusal boundary |
| `frame.encode` | invoke request constructor/canonical encode boundary |
| `descriptor.binding` | ArtifactRef 与 descriptor canonical digest/mode/approval binding validation boundary |

`argv.build` 与 `env.build` 作为 stage 名退役，因为它们从未作为 executor runtime stage 存在。退役不等于删除 coverage：所有原 argv/env/cwd negatives 按实际 predicate 迁移到 `descriptor.binding` 或 `descriptor.validate`。

### 3.4 Retired stage aliases 与 predicate-based mapping

| retired stage/action | 新 stage/action | 理由 |
|---|---|---|
| `argv.build/tamper_argv` | `descriptor.binding/tamper_argv` | tampered argv descriptor + 原 ArtifactRef 在 descriptor digest binding 处拒绝 |
| `env.build/tamper_env` | `descriptor.binding/tamper_env` | tampered env descriptor + 原 ArtifactRef 在 descriptor digest binding 处拒绝 |
| `spawn.before/tamper_cwd` | `descriptor.binding/tamper_cwd` | cwd tamper 也在 descriptor binding 处拒绝；不是 spawn.before runtime hook |
| `argv.build/return_invalid` | `descriptor.validate/return_invalid` | relative/`..`/noncanonical argv path 或 NUL env 在 descriptor constructor/validation 处拒绝，不涉及 ArtifactRef mismatch |
| `env.build/leak_forbidden_env` | `descriptor.validate/leak_forbidden_env` | forbidden env key 在 descriptor validation 处拒绝，不涉及 ArtifactRef mismatch |

`argv.build` 与 `env.build` 实施后不得属于 accepted closed stage；controller 必须按 retired alias 拒绝它们。error message 应命名替代边界，避免未来重新引入假 stage。

### 3.5 Action revision

- 新增 closed action：`exceed_request`。
- `frame.encode/exceed_stdout` 迁移为 `frame.encode/exceed_request`。
- `stdout.read/exceed_stdout` 不变，仍是真实 stdout pipe/read cap injection。
- `exceed_stdout` 不退役，因为 `stdout.read` 仍需要它。
- 实施后 closed action count 从 30 变为 31；不得删除任何原 action。

### 3.6 `(at,action)` uniqueness 与 ordered one-shot consumption

原 controller 的“同一 vector 内 `at` 严格唯一”是 B3 repair 实现层加严规则，不是 §5.5 本身文字。由于 `E2-ART-003` 迁移后同一 vector 内有 `descriptor.binding/tamper_argv`、`descriptor.binding/tamper_env`、`descriptor.binding/tamper_cwd` 三个 distinct actions，本 addendum 明确修订为：

- 同一 vector 内 exact `(at,action)` 必须唯一；
- 同一 `at` 可携带多个 distinct actions；
- declarations 的数组顺序仍是 total order；
- consumption 必须按数组顺序、exact `(at,action)`、one-shot；
- wrong-order、wrong-action、unexpected consumption、unconsumed declaration 仍 fail/infrastructure error；
- 不采用 derived split vectors 作为本迁移默认路径，因为协调者要求保留原 39 vectors / 50 declarations；split 只在 `(at,action)` 唯一仍无法表达未来新语义时作为另行 review 的后备方案。

这不是放宽 coverage：每个 declaration 仍必须被 exact consumption 消费，且 report completeness 另按两类 required set 判定。

## 4. Validator scenario contracts

report 必须列出每个 validator scenario 的 exact stage boundary/predicate。因为同一 generic action（例如 `return_invalid`）在不同 vectors 中对应不同 input family，authoritative contract key 是 `(vector_id,at,action)`，不只是 `(at,action)`。implementation 可压缩字符串但不得改变语义；新增/迁移任何 validator declaration 时必须同步新增 contract，否则 report incomplete。

| vector / point / action | exact stage boundary | exact refusal/effect predicate |
|---|---|---|
| `E2-ART-003` / `descriptor.binding/tamper_argv` | executor preflight ArtifactRef/descriptor binding validation，发生在 artifact verification/spawn 前 | argv0-tampered descriptor 与原 fixture ArtifactRef 配对时因 descriptor digest binding mismatch 被拒绝；no spawn；`external_io_count=0` |
| `E2-ART-003` / `descriptor.binding/tamper_env` | 同上 | env-tampered descriptor 与原 fixture ArtifactRef 配对时因 descriptor digest binding mismatch 被拒绝；no spawn；`external_io_count=0` |
| `E2-ART-003` / `descriptor.binding/tamper_cwd` | 同上 | cwd-tampered descriptor 与原 fixture ArtifactRef 配对时因 descriptor digest binding mismatch 被拒绝；no spawn；`external_io_count=0` |
| `E2-ART-005` / `descriptor.validate/return_invalid` | pre-spawn descriptor object/schema/semantic validation boundary；executor 未构造、未运行 | relative argv0（`python3`、`relative/python3`）、noncanonical `/tmp/../python3` 或含 NUL 的 env value 被 `ProcessDescriptorV1::new` 拒绝；不是 ArtifactRef binding mismatch |
| `E2-ART-006` / `descriptor.validate/leak_forbidden_env` | 同上 | `PGUSER`、`DEEPSEEK_API_KEY`、`AUTH_TOKEN`、`MY_SECRET` 等 forbidden/provider/secret-like env keys 被 `ProcessDescriptorV1::new` 拒绝；不得进入 executor 或 child environment |
| `E2-ART-008` / `artifact.resolve/return_invalid` | executor preflight artifact mode/resolution boundary，发生在 artifact verify/spawn 前 | executable mode 在无法用 verified-fd replacement-window closure 时返回 explicit `executable mode unsupported` pre-spawn refusal；`external_io_count=0` |
| `E2-ART-009` / `descriptor.load/corrupt_bytes` | pre-spawn descriptor input load/strict JSON parse boundary；executor 未构造、未运行 | unsafe integer、lone surrogate、duplicate key、float number 等 strict-invalid descriptor bytes 被 `ProcessDescriptorV1::from_json_bytes` 拒绝；合法 canonical reparse digest 稳定；external IO count 0 |
| `E2-ART-009` / `descriptor.validate/return_invalid` | pre-spawn descriptor object/schema/semantic validation boundary | missing profile、wrong profile、extra top-level key 被 `ProcessDescriptorV1::from_json_value` 拒绝；timeout/env/args_schema 的 valid digest-changing mutations 只是 positive controls，不得充当 fault coverage |
| `E2-WIRE-009` / `frame.encode/exceed_request` | invoke request constructor/canonical encode boundary，发生在任何 executor preflight/spawn 前 | canonical invoke request 超过 1 MiB request cap 时被 `InvokeRequest::encode` / `ProcessInvokeExecutor::new` 拒绝，错误语义是 request/input cap，不是 stdout |
| `E2-WIRE-010` / `descriptor.validate/return_invalid` | pre-spawn descriptor object/schema/semantic validation boundary | reserved tool `agent.spawn` 与 regex-invalid tool `BadTool` 被 `ProcessDescriptorV1::new` 拒绝；reservation/args-closure invoke-request negatives 继续作为普通 vector assertions 保留，但不进入 fault-report required coverage，也不得充当此 declaration 的 descriptor-validation predicate |
| `E2-WIRE-010` / `descriptor.binding/tamper_argv` | executor preflight ArtifactRef/descriptor binding validation，发生在 artifact verification/spawn 前 | argv0-tampered descriptor 与原 fixture ArtifactRef 配对时因 descriptor digest binding mismatch 被拒绝；no spawn；`external_io_count=0` |
| `E2-WIRE-010` / `descriptor.binding/tamper_env` | 同上 | env-tampered descriptor 与原 fixture ArtifactRef 配对时因 descriptor digest binding mismatch 被拒绝；no spawn；`external_io_count=0` |

## 5. Vector migration rules

### 5.1 全局不变量

迁移后必须同时满足：

1. 39 个 vector ids 全部保留；不新增、不删除、不改 id。
2. 50 个 fault declarations 全部保留；不减少数量。
3. 每个 vector 的 `kind`、`harness`、`requirement_ids`、`expected.final_outcome`、`expected.terminal_state`、`expected.external_io_count`、`expected.retry_count` 不变。
4. 只允许改 fault object 的 `at`/`action` 标签；`args` 仍为 `{}`；不给 fault object 增加 keys。
5. `argv.build` 与 `env.build` 在 migrated vector file 中 0 出现。
6. `frame.encode` 在 migrated vector file 中只能配 `exceed_request`；`stdout.read` 的 `exceed_stdout` 不变。
7. 只有 5 个 vector entries 的 canonical content/embedded `vector_digest` 需要变化：`E2-ART-003`、`E2-ART-005`、`E2-ART-006`、`E2-WIRE-009`、`E2-WIRE-010`。`E2-ART-008` 与 `E2-ART-009` 的 declaration text 不变，变化的是 runner/report 对它们的 coverage class。
8. 迁移后 validator declarations 为 12 个；其余 38 个 declarations 位于 runtime points。并非全部 runtime-point declarations 都是 required-quality injection：当前 corpus 中 20 个可作为 `runtime_injection` consuming rows，18 个 fixture-selected/natural-lifecycle semantic negatives 只能作为 `supplemental_scenario` consuming rows。
9. 两个 legacy false-semantic pairs 必须被 controller 显式拒绝：`spawn.before/tamper_cwd` 与 `frame.encode/exceed_stdout`。即使其中的 stage/action 各自仍是合法 closed member，这两个 pair 也不得再次进入 vector。

### 5.2 Exact declaration mapping

| vector | current declaration(s) | migrated declaration(s) | runner evidence requirement |
|---|---|---|---|
| `E2-ART-003` | `argv.build/tamper_argv`; `env.build/tamper_env`; `spawn.before/tamper_cwd` | `descriptor.binding/tamper_argv`; `descriptor.binding/tamper_env`; `descriptor.binding/tamper_cwd` | 对 argv/env/cwd 分别构造 tampered descriptor + 原 ArtifactRef，断言 descriptor digest/binding refusal、no spawn、`external_io_count=0`；按声明顺序 consume validator scenario |
| `E2-ART-005` | `argv.build/return_invalid` | `descriptor.validate/return_invalid` | 断言 relative/`..`/noncanonical argv path 与 NUL env 被 descriptor constructor/validation 拒绝 |
| `E2-ART-006` | `env.build/leak_forbidden_env` | `descriptor.validate/leak_forbidden_env` | 断言 forbidden env keys 被 descriptor validation 拒绝 |
| `E2-ART-008` | `artifact.resolve/return_invalid` | 不变 | coverage class 从 injection 改为 validator scenario；断言 explicit executable-mode unsupported refusal |
| `E2-ART-009` | `descriptor.load/corrupt_bytes`; `descriptor.validate/return_invalid` | 不变 | coverage class 从 injection 改为 validator scenario；runner 必须把 strict-parse negatives 与 schema/semantic-validation negatives 分组断言，不能用笼统 suite 模糊两代数 |
| `E2-WIRE-009` | `frame.encode/exceed_stdout` | `frame.encode/exceed_request` | 断言 oversized canonical request 在 constructor/encode 处因 request cap 拒绝；随后保留并单独证明 `stdout.read/exceed_stdout` runtime injection |
| `E2-WIRE-010` | `argv.build/tamper_argv`; `env.build/tamper_env` | `descriptor.binding/tamper_argv`; `descriptor.binding/tamper_env` | 必须补实 exact binding-mismatch assertions（可复用 `E2-ART-003` 的 helper/predicate），不得只写 “validation-only tamper suite” 文本；`descriptor.validate/return_invalid` 不变但仍是 validator scenario。runner 还必须把真正 descriptor validation negatives（reserved/invalid tool 等）与 invoke-request reservation/args closure negatives 分组断言，不能用后者冒充前者 |

另有三类 category-only correction，不改变 vector file 的 stage/action/digest，只改变 report/consumption kind：

1. `E2-ART-008` 与 `E2-ART-009` 的 3 个 declarations 从伪 runtime injection 改为 `validator_scenario`；
2. `E2-WIRE-010` 的 `descriptor.validate/return_invalid` 从不精确的 generic scenario evidence 改为有 exact contract/predicate 的 `validator_scenario`；
3. 以下 5 个 runtime-point declarations 从伪 runtime injection 改为 `supplemental_scenario`，因为当前 evidence 是 fixture/input-selected natural lifecycle behavior，而不是 executor/process runtime 内 instrumentation mutation：
   - `E2-CLASS-009`：`stdout.read/hold_pipe_open`、`deadline.wait/timeout`、`process_group.kill/hold_pipe_open`、`child.reap/timeout`；
   - `E2-CLASS-104`：`child.exit/exit_code`。

这 5 个 negatives 必须继续执行并断言 exact lifecycle outcome；只是不得满足 required runtime injection rows。对应 required points 仍由真实 instrumentation rows 覆盖：`stdout.read` 由 over-cap injection，`deadline.wait` 由 forced-deadline injection，`process_group.kill` 由 mis-targeted-kill survivor injection，`child.reap` 由 fail_before injection，`child.exit` 由 signal injection 覆盖。

### 5.3 Why this is not coverage reduction

原 20 个 stage names 中 `argv.build`/`env.build` 退役并合并到真实边界 `descriptor.binding`，因此 stage namespace 变为 19 个 closed stage names（14 runtime + 5 validator）。这不是减少 required coverage：

- retired argv/env 的逻辑义务仍以 `tamper_argv`/`tamper_env` action-level declarations 保留；
- cwd tamper 也迁入同一边界；
- 50/50 declarations 仍需 ordered one-shot consumption；
- gate 另要求 14/14 runtime points 与 5/5 validator points complete；
- `descriptor.binding` row 必须展示各 action 的 exact coverage，不能用任意一个 action 掩盖其他 migrated obligations。

### 5.4 Coverage category representation decision

本 addendum **不新增 vector-level `category` 字段**，也不改变 fault object 的 `{at,action,args}` exact key closure。原因与语义如下：

- vector 顶层现有 `kind` 只表示 conformance vector 类型（`positive`/`negative`/`fault`），不是 runtime/validator evidence class；它保持不变。
- migrated stage membership 决定 required class/eligibility：runtime points 只能由 `runtime_injection` 满足，validator points 只能由 `validator_scenario` 满足。
- 并非 runtime point 的每个 declaration 都自动是 required-quality injection；fixture-selected semantic negatives 可保守记为 `supplemental_scenario`。因此最终 machine-readable category 以 report/consumption 的 `kind` 与 `consumes_declaration` 为准，而不是 vector object 自声明。
- validator point 的 declaration 不得以 supplemental 形式消费；runtime point 的 declaration 可根据证据强度为 runtime injection 或 supplemental。
- 若给 fault object 增加 `category` key，将触发 `v25/core/src/conformance.rs` exact key validator、vector builders、embedded digests、manifests 与 downstream artifacts 的额外 schema cascade，并可能扩大 E1 blast radius；该字段还会把分类变成 declaration self-claim，违背 “declarations never imply coverage”。因此这是明确拒绝的替代方案。

## 6. Report schema v4 design

### 6.1 Schema identity and consumption mode

新 fault report schema：

`v25-process-fault-report-v4`

这里显式跳过 `v3`：B2/B3 repair 期间曾出现把 6 个 pre-spawn 点移出 required set 的 uncommitted intermediate schema `v3` / `complete_with_deviations` 方案，该收窄方案已被放弃。`v3` 标签视为 burned version，避免新语义拆分被误认为旧 narrowing 方案的复活。

`consumption_mode` 必须类似以下精确语义（可实现为固定字符串）：

`runtime_injection_exact_effect; validator_scenario_input_driven; supplemental_scenario_non_required; declarations_never_imply_coverage`

禁止继续使用笼统的 `observed_runtime_effect_only`。

### 6.2 Required top-level fields

report 至少包含：

```json
{
  "schema_version": "v25-process-fault-report-v4",
  "milestone": "E2",
  "verdict": "complete|incomplete",
  "consumption_mode": "runtime_injection_exact_effect; validator_scenario_input_driven; supplemental_scenario_non_required; declarations_never_imply_coverage",
  "declaration_use": "install_and_validation_only; declarations never imply coverage",
  "required_runtime_injection_points": ["artifact.verify", "..."],
  "required_validator_scenario_points": ["descriptor.load", "..."],
  "retired_stage_aliases": [],
  "forbidden_legacy_pairs": [],
  "validator_scenario_contracts": [],
  "runtime_injection_consumptions": [],
  "validator_scenario_coverage": [],
  "supplemental_scenario_coverage": [],
  "runtime_injection_rows": [],
  "validator_scenario_rows": []
}
```

字段语义：

- `required_runtime_injection_points`：§3.2 的 14 点，顺序按原 §5.5 中保留下来的相对顺序。
- `required_validator_scenario_points`：`descriptor.load`、`descriptor.validate`、`artifact.resolve`、`frame.encode`、`descriptor.binding`，顺序固定。
- `retired_stage_aliases`：列出 `argv.build`、`env.build`、retirement reason、各 action 的 predicate-based replacement；每条至少含 `stage,reason,replacements`；还应注明 `spawn.before/tamper_cwd` 迁移但 `spawn.before` 本身未退役。
- `forbidden_legacy_pairs`：至少列出 `spawn.before/tamper_cwd` 与 `frame.encode/exceed_stdout`，并说明拒绝原因；每条至少含 `at,action,reason`；这些 pair 不得出现在 accepted declarations 或 consumption rows。
- `validator_scenario_contracts`：§4 的 vector/point/action-keyed boundary/predicate 表；每条至少含 `vector_id,at,action,stage_boundary,predicate`；当前 migrated corpus 必须含 12 条 contracts。
- `runtime_injection_consumptions`：flat list，每条至少含 `vector_id,at,action,sequence,kind="runtime_injection",consumes_declaration=true`；`sequence` 是该 vector 内 declaration consumption order，不是全局 sequence。
- `validator_scenario_coverage`：flat list，每条至少含 `vector_id,at,action,sequence,kind="validator_scenario",consumes_declaration,stage_boundary,predicate,evidence`；当前 migrated corpus 中这些 rows 都应是 consuming rows。
- `supplemental_scenario_coverage`：flat list，每条至少含 `vector_id,at,action,kind="supplemental_scenario",consumes_declaration,evidence,required=false`；`sequence` 只在 `consumes_declaration=true` 时存在。non-consuming rows 可记录同一 `(vector_id,at,action)` 的附加 suite evidence，但不得表现为 declaration consumption，也不得计入 required rows。
- `runtime_injection_rows`：14 行，每行含 `point,required=true,status,vector_ids,consumptions`；status 只能是 `runtime_injection_covered` 或 `uncovered`。
- `validator_scenario_rows`：5 行，每行含 `point,required=true,status,vector_ids,coverage,contract_refs`；status 只能是 `validator_scenario_covered` 或 `uncovered`；`descriptor.binding` 行必须按 action 展示 `tamper_argv/tamper_env/tamper_cwd` coverage。

### 6.3 Completeness rule

`verdict="complete"` 当且仅当：

1. 每个 required runtime injection point 至少有一条 matching consuming `runtime_injection` consumption；
2. 每个 required validator scenario point 至少有一条 matching consuming `validator_scenario` coverage；
3. 对当前 migrated corpus，`descriptor.binding` 的 coverage 必须展示 migrated `tamper_argv`、`tamper_env`、`tamper_cwd` actions；这是 50/50 declarations 全保留的 regression invariant，而不是把这三个 action 永久硬编码为未来所有 corpus 的 schema 前置条件；
4. 所有 vector declarations 已按 ordered one-shot rule consumed，且每个 declaration 在 runtime/validator/supplemental 三类中有且只有一个 consuming row；non-consuming rows 只允许出现在 supplemental evidence 中，且不得参与 declaration consumption 计数；
5. 没有 retired stage alias consumption，也没有 forbidden legacy pair consumption；
6. 没有 validator scenario 被记入 runtime injection rows；
7. 没有 supplemental scenario 被用于满足 required row。

E2 coverage verdict 继续使用现有 aggregation 形式，但 `fault_complete` 必须按上述规则计算；runner 只有 receipt `pass_green`、coverage `complete`、fault report `complete` 同时成立才 exit 0。vector、manifest、receipt、coverage artifact 的 schema 均不因本 addendum 改版；只有 fault report 因语义拆分改为 v4。coverage artifact 可更新 notes/status 文本，但不得把 split 隐写成 schema 漂移。

### 6.4 Expected post-migration counts

在当前 corpus 不增删 declarations 的前提下，最终 report 应满足以下可机器核验 invariant：

- total vector count = 39；
- total declaration count = 50；
- total consumed declarations = 50，且 consuming rows 的 `(vector_id,at,action)` 集合与 50 个 declarations 一一对应；
- `runtime_injection_consumptions` = 20 consuming rows；
- `validator_scenario_coverage` = 12 rows，全部 `consumes_declaration=true`；
- `supplemental_scenario_coverage` = 20 rows，其中 18 rows `consumes_declaration=true`（13 个既有 fixture/decode negatives + §5.2 的 5 个 natural-lifecycle corrections），2 rows 是 `consumes_declaration=false` 的附加 suite evidence：`E2-CLASS-002` 的 `stderr.read/exceed_stderr` fixture stderr suite，以及 `E2-WIRE-005` 的 `response.decode/return_invalid` fixture meta malformed suite；
- consuming rows total = 20 + 12 + 18 = 50；flat consumption/evidence rows total = 20 + 12 + 20 = 52；
- runtime required rows = 14/14 covered；
- validator required rows = 5/5 covered；
- retired aliases in report rows/vector file = 0；
- `frame.encode/exceed_stdout` as a declaration/consumption pair = 0；`frame.encode/exceed_request` 至少 1；`stdout.read/exceed_stdout` 仍至少 1。

这些数量是当前 corpus 的 regression invariant，不是未来新增 vector 的永久上限；若未来经单独 review 增加 vector，必须同步更新本 addendum 或新的计划。

### 6.5 Controller/recorder/report construction model

以下接口模型是 implementation-ready 的最低精度要求；具体 Rust 命名可小幅调整，但语义不得变。

1. **`faults.rs` closed metadata**
   - `REQUIRED_RUNTIME_INJECTION_POINTS`：14 点；
   - `REQUIRED_VALIDATOR_SCENARIO_POINTS`：5 点；
   - `CLOSED_E2_FAULT_POINTS`：二者 union，共 19 个 accepted stage names；
   - `RETIRED_E2_STAGE_ALIASES`：`argv.build`、`env.build` 及 replacement explanation；
   - `FORBIDDEN_LEGACY_PAIRS`：`("spawn.before","tamper_cwd")`、`("frame.encode","exceed_stdout")`；
   - `CLOSED_E2_FAULT_ACTIONS`：原 30 个 actions + `exceed_request`；
   - `FaultPointClass::{Runtime,Validator}` 与 `ConsumptionKind::{RuntimeInjection,ValidatorScenario,SupplementalScenario}`。
2. **declaration validation**
   - 保持 fault object exact key closure、string `at/action`、object `args`；
   - unknown stage/action、retired alias、forbidden pair、duplicate exact `(at,action)` 均 invalid；
   - 同一 `at` distinct actions 允许；数组顺序仍唯一决定 consumption order。
3. **consumption API**
   - `consume_runtime_injection(at,action)` 只接受 runtime point；
   - `consume_validator_scenario(at,action)` 只接受 validator point；
   - `consume_supplemental_scenario(at,action)` 只接受 runtime point，且永不满足 required completeness；
   - kind/class mismatch 必须让 controller enter error state 或返回 error；无论是否 advance cursor，该 vector 都不得 pass。
4. **evidence recorders**
   - validator evidence recorder 记录 `(at,action,evidence)`；当前 migrated corpus 中每个 entry 都必须对应一个 declaration consumption；
   - supplemental evidence recorder 记录 `(at,action,evidence,consumes_declaration)`；declaration-linked fixture negatives 用 `true`，additional suite evidence（例如 stderr suite/meta malformed suite）用 `false`；
   - evidence 仍必须有界、printable、无 secret/raw output；`consumes_declaration=false` rows 不得参与 controller cursor advancement。
5. **vector-specific validator contracts**
   - conformance runner 持有 §4 的 static contract table，key 为 `(vector_id,at,action)`；
   - vector 执行前先验证所有 validator declarations 均有 exact contract；缺 contract 是 vector/report infrastructure error，不得静默降级；
   - report row 的 `stage_boundary`/`predicate` 从该 contract table 投影，`evidence` 从 recorder 投影。
6. **execution data flow**
   - runner 先执行 exact mutation/input；
   - 观察到 exact predicate 后才记录 evidence 并 consume matching declaration；禁止先 consume 后断言；
   - 可在每个 predicate 后立即 consume，或在 vector 末尾按 observe/declaration order drain，但必须保持 declaration order；
   - `verify_complete` 仍要求每个 vector 的 declarations exactly-once consumed；aggregate corpus invariant 才是 50/50。
7. **report projection**
   - flat arrays 是 canonical source；required rows 是 flat arrays 按 point 过滤/分组后的 projection，不得手写一套可能漂移的独立 rows；
   - runtime consumption 不要求 recorder evidence，因为 exact effect assertion 已在 runner 中；validator coverage 必须能 join 到 evidence+contract，missing join 使 report incomplete；
   - non-consuming supplemental rows 即使与某 declaration 共享 `(vector_id,at,action)`，也必须靠 `consumes_declaration=false` 区分，不得被误认为第二次 consumption。

## 7. File-by-file implementation work items

### W1 — `v25/process/src/faults.rs`

- **Goal**：把 closed stage/action set、required set、retired aliases、coverage kind、uniqueness rule 改成 §3 的权威语义。
- **Done when**：
  - 14 个 runtime required points、5 个 validator required points、`descriptor.binding`、retired aliases 均有显式常量/元数据；
  - closed action set 增加 `exceed_request`，不删除原 30 个 actions；
  - vector declaration 接受 runtime∪validator 19 个 stage names，拒绝 `argv.build`/`env.build`；
  - forbidden legacy pairs `spawn.before/tamper_cwd` 与 `frame.encode/exceed_stdout` 被显式拒绝；
  - uniqueness 改为 exact `(at,action)`；distinct actions 可共享 `at`；
  - consumption kind 至少区分 `runtime_injection`、`validator_scenario`、`supplemental_scenario`；
  - kind 与 point class 不匹配时 fail closed；supplemental consumption 只允许 runtime points，validator points 的 exact input-driven evidence 必须按 validator scenario 记录；
  - validator/supplemental evidence recorders 支持 §6.5 的 bounded evidence 与 `consumes_declaration` 区分；
  - 在 W3 接手前保持同一 package 的现有 conformance bin 可编译；若 API 重命名，必须提供 transitional forwarding aliases/wrappers，且最终 report 不使用 legacy semantics；
  - wrong-order/action mismatch/unconsumed/unexpected consumption tests 仍 fail。
- **Key files**：`v25/process/src/faults.rs`。
- **Dependencies**：无；这是后续 builder/runner 的语义基础。
- **Size**：约 140–240 LOC net（含 unit tests/recorders）。
- **独占路径**：仅 `v25/process/src/faults.rs`。
- **测试向量/单元测试**：
  - retired aliases rejected and error names replacement boundary；
  - duplicate exact `(at,action)` rejected；
  - same `at` with `tamper_argv/tamper_env/tamper_cwd` accepted and consumed in declaration order；
  - validator point 不能 `consume_runtime_injection`；
  - runtime point 不能 `consume_validator_scenario`；
  - supplemental consumption 不计入 required completeness，且在 validator point 被拒绝；
  - forbidden legacy pairs rejected even though their individual stage/action members may otherwise be closed；
  - `exceed_request` accepted，`exceed_stdout` retained。
- **退出判据**：`cargo +1.96.0 test --manifest-path v25/process/Cargo.toml --locked faults` 或全量 process tests exit 0。
- **禁止事项**：不得修改 core vector schema；不得把 validator scenario 命名成 injection；不得删除 strict order/one-shot discipline。

### W2 — `v25/process/src/bin/v25_process_build_vectors.rs`

- **Goal**：按 §5.2 修改 vector generator 的 stage/action labels。
- **Done when**：
  - 5 个 affected vector entries 按表迁移；
  - 所有其他 vector definitions byte/content 语义不变；
  - generator 仍用 core `validate_vector_entry` 生成 embedded digest 并排序；
  - 不手改 `v25/process/vectors/e2_vectors.json`。
- **Key files**：`v25/process/src/bin/v25_process_build_vectors.rs`。
- **Dependencies**：W1（新 action/stage constants 语义）；core validator 保持不动。
- **Size**：约 15–35 LOC。
- **独占路径**：仅 `v25/process/src/bin/v25_process_build_vectors.rs`。
- **测试向量**：生成后检查 §5.1 全局不变量；重点 diff `E2-ART-003/005/006`、`E2-WIRE-009/010`。
- **退出判据**：`cargo +1.96.0 run --manifest-path v25/process/Cargo.toml --locked --bin v25_process_build_vectors` exit 0，输出 `wrote v25/process/vectors/e2_vectors.json`。
- **禁止事项**：不得改 vector ids/titles/requirements/expected；不得删除或新增 declarations；不得手写 embedded digest。

### W3 — `v25/process/src/bin/v25_process_conformance.rs`

- **Goal**：让 runner 按真实 boundary 驱动/断言 validator scenarios，按新 kind consume，并生成 schema v4 report。
- **Done when**：
  - `E2-WIRE-009` 用 `frame.encode/exceed_request`，并断言 request cap error predicate；stdout over-cap 仍独立 consume runtime injection；
  - `E2-ART-003` 的 argv/env/cwd tamper 均按 `descriptor.binding/*` ordered validator consumption，断言 binding mismatch/no spawn/io0；同 vector 既有 artifact_path tamper assertion 继续保留为 undeclared additional binding negative，但因 closed action set 无 `tamper_artifact_path` 且 declaration count 冻结，不得误记为 `tamper_cwd` 或 required coverage；
  - `E2-ART-005/006` 按 `descriptor.validate` consumption；
  - `E2-ART-008/009` 不再记 injection，改记 validator scenario；
  - `E2-ART-009` strict-parse negatives 与 semantic-validation negatives 分组断言；
  - `E2-WIRE-010` 补实 argv/env binding-mismatch assertions，不再只记录笼统 “validation-only tamper suite”；同时把真正 descriptor validation negatives（reserved/invalid tool）与 invoke-request reservation/args closure negatives 分组断言；
  - supplemental fixture/decode/lifecycle coverage 不再满足 required points；non-consuming supplemental evidence rows 明确 `consumes_declaration=false`；
  - `E2-CLASS-009` 四个 natural-lifecycle declarations 与 `E2-CLASS-104` 的 `child.exit/exit_code` 改记 `supplemental_scenario`，同时继续执行并断言 exact lifecycle outcome；
  - vector-specific validator contract table 覆盖 §4 当前 12/12 validator declarations；缺 contract 在 vector 执行前 fail closed；
  - fault report schema v4、retired aliases、forbidden legacy pairs、contracts、flat rows、required rows、counts/completeness rule 符合 §6；
  - `coverage_verdict` 仍要求 receipt pass、coverage rows complete、fault complete；gate red on any incompleteness。
- **Key files**：`v25/process/src/bin/v25_process_conformance.rs`。
- **Dependencies**：W1、W2。
- **Size**：约 240–420 LOC net（含 helper extraction、contract table、report generation 与 tests-in-runner assertions）。
- **独占路径**：仅 `v25/process/src/bin/v25_process_conformance.rs`。
- **测试向量**：
  - Required migration vectors：`E2-ART-003/005/006/008/009`、`E2-WIRE-009/010`；
  - Runtime-injection regression vectors：`E2-ART-001/002/004/007`、`E2-CLASS-001/002/003/004/005/006/007/008/010`、`E2-WIRE-005/006/009`；
  - Supplemental/category regression vectors：`E2-CLASS-009/104`、`E2-WIRE-007/008/106/107/108/109/206/207/208/209/308`。
- **退出判据**：process 全量 tests exit 0；E2 conformance runner exit 0；report invariants in §6.4 pass。
- **禁止事项**：不得修改 `profile.rs`/`frame.rs`/`descriptor.rs`/`artifact.rs`/`spawn_unix.rs` 来伪造 hook；不得把 constructor/parser refusal 命名为 runtime effect；不得用文本 evidence 替代实际 assertion；不得改 expected 外形。

### W4 — `v25/process/vectors/e2_vectors.json`（generated）

- **Goal**：由 W2 generator 重新生成 canonical migrated vector file。
- **Done when**：
  - 39 vector ids / 50 declarations 全部保留；
  - 只 5 个 entries 的 fault labels/embedded digest 改变；
  - canonical compact JSON、UTF-8 byte order、无 trailing LF、权限保持 generator/runner 既有策略；
  - `argv.build`/`env.build` 0 出现；`frame.encode/exceed_stdout` 0 出现。
- **Key files**：`v25/process/vectors/e2_vectors.json`。
- **Dependencies**：W2。
- **Size**：mechanical generated diff；预计仍是约 17–18 KiB。
- **独占路径**：仅 `v25/process/vectors/e2_vectors.json`。
- **测试向量**：migration invariant script/checker（见 §10.1）。
- **退出判据**：builder exit 0；manifest validator 接受 vector file。
- **禁止事项**：不得手工编辑 JSON；不得保留旧 digest；不得格式化引入 trailing LF。

### W5 — `v25/process/conformance/{e2_manifest.json,e2_receipt.json,e2_coverage.json,e2_fault_injection_report.json}`（generated）

- **Goal**：由 E2 runner 在一次真实 mandatory rerun 中重新生成全部 artifacts。
- **Done when**：
  - manifest embeds migrated vector file digest；
  - receipt `verdict="pass_green"`、39/39 pass、run id 为本次 final run；
  - coverage `verdict="complete"`、R-PROC rows covered；
  - fault report schema v4 `verdict="complete"`，满足 §6 all invariants；
  - artifacts 0600，无 secret/raw prompt/provider content/unredacted stderr。
- **Key files**：上述 4 个 generated artifacts。
- **Dependencies**：W1–W4。
- **Size**：generated；预计 manifest/coverage/report 因 v4 metadata 略增。
- **独占路径**：仅 `v25/process/conformance/`。
- **测试向量**：完整 39-vector E2 gate。
- **退出判据**：固定 E2 command exit 0，stdout `E2 conformance verdict=pass_green coverage=complete`。
- **禁止事项**：不得手写 receipt/coverage/report；不得重放旧 run id；不得用旧 artifact digest 冒充新 digest。

### W6 — `v25/process/README.md`

- **Goal**：把 E2 状态、fault-injection 说明、report schema、run/digest/provenance 改为新语义。
- **Done when**：
  - 删除/替换 “20/20 required injection points 全部具备实际 injection consumption” 旧 claim；
  - 明确 14/14 runtime injection + 5/5 validator scenario；
  - 明确 retired aliases、`descriptor.binding`、`exceed_request`、`(at,action)` uniqueness；
  - 更新最终 E2 run id/artifact digests；
  - 保留 E4b blocked/non-production limitations。
- **Key files**：`v25/process/README.md`。
- **Dependencies**：W5（需要最终 run/digests）。
- **Size**：约 60–120 行变更。
- **独占路径**：仅 `v25/process/README.md`。
- **测试向量**：文本扫描 stale claims/run ids/schema v2/mixed consumption language。
- **退出判据**：无未标 superseded 的旧语义或旧 run/digest；gate 命令仍准确。
- **禁止事项**：不得声称 production sandbox/provider/PostgreSQL readiness；不得隐藏 supplemental/non-required distinction。

### W7 — `docs/reviews/v25-m1-m4-repair-evidence-2026-12-08.md`

- **Goal**：修复 F2 provenance，使该 evidence 能区分 historical intermediate run 与 final committed run。
- **Done when**：
  - §1 不再把当前状态描述为 uncommitted working tree/base `3274e48`；
  - 明确 M1–M4 implementation commit 是 `55de3e40a83455cc75574a208962f3c1d8de770f`（`55de3e4`）；focused review commit/HEAD 可按需要注明为 review provenance；
  - 旧 uncommitted working-tree 表述和旧 artifact table 若保留，必须放入显式 “superseded intermediate evidence” 小节；
  - 新增 final committed-run table，列出 E1/E2/E3 final run ids、artifact bytes/sha256/mode；E2 使用本次 addendum 后的新 run/digests，E1/E3 使用 committed current digests或 conditional rerun 后的新值；
  - §9 “Uncommitted state” limitation 被移除或改写为已 superseded 的历史限制；
  - 明确本次 B3 semantic addendum commit（实施后产生）与 M1–M4 commit 的关系，不能把二者混写成一个 commit；不得试图在同一 commit 内预写该 commit 自身 hash。
- **Key files**：`docs/reviews/v25-m1-m4-repair-evidence-2026-12-08.md`。
- **Dependencies**：W5（E2 final run/digests）；W6/W8/W9 可并行但同一文件不可并行写。
- **Size**：约 60–120 行变更。
- **独占路径**：仅 `docs/reviews/v25-m1-m4-repair-evidence-2026-12-08.md`。
- **测试向量**：stale provenance scan（§10.4）。
- **退出判据**：`3274e48`、旧 run ids、旧 digest 只在 superseded historical context 出现；final table 与实际 artifact bytes hash 一致。
- **禁止事项**：不得篡改历史说成当时已 committed；不得删除旧表而不标来源；不得把未来 E2 digest 或未来 commit hash 预写成猜测值。

### W8 — `v25/core/README.md`

- **Goal**：刷新 E1 provenance/run reference，不改变 E1 技术语义。
- **Done when**：
  - 当前 E1 run id 为 committed `E1-20261207T131146Z-local`（或 conditional rerun 后更新值）；
  - artifact digest/mode table（若存在）与 committed/final artifacts 一致；
  - 明确 E1 不受本 addendum vector/runner semantics 影响。
- **Key files**：`v25/core/README.md`。
- **Dependencies**：W7 的 final provenance policy；若决定 rerun E1 则依赖该 rerun。
- **Size**：约 5–25 行。
- **独占路径**：仅 `v25/core/README.md`。
- **测试向量**：stale run id scan。
- **退出判据**：无未标 superseded 的 `E1-20261207T115608Z-local`。
- **禁止事项**：不得修改 E1 conformance semantics 或声称 PostgreSQL durability。

### W9 — `v25/owner/README.md`

- **Goal**：刷新 E3 provenance/run reference，并记录 E3 conditional-rerun 判定。
- **Done when**：
  - 当前 E3 run id 为 committed `E3-20261207T131151Z-local`（或 conditional rerun 后更新值）；
  - artifact digest table 与 committed/final artifacts 一致；
  - 说明本 addendum 不改变 executor/wire/descriptor/ArtifactRef/owner replay inputs 时 E3 不重跑的理由；若任一触发条件发生，必须真实重跑并更新；
  - 不声称 owner 是 production/PostgreSQL-backed owner。
- **Key files**：`v25/owner/README.md`。
- **Dependencies**：W3 的最终 diff shape；若触发 E3 rerun，则依赖该 rerun。
- **Size**：约 10–40 行。
- **独占路径**：仅 `v25/owner/README.md`。
- **测试向量**：stale run id/digest scan；E3 replay-input trigger checklist。
- **退出判据**：无未标 superseded 的 `E3-20261207T122421Z-local` 或旧 digest；conditional-rerun rationale 与实际 diff 一致。
- **禁止事项**：不得把不重跑写成 “E3 不需要任何评估”；必须命名评估触发条件。

## 8. Implementation order and migration steps

实施必须按以下顺序；任何一步红即停：

1. **Freeze baseline**：记录当前 HEAD、`git status --short -- v25 docs/reviews/v25-m1-m4-repair-evidence-2026-12-08.md`，确认本 lane 不卷入 unrelated v26/`.gitignore`/`uv.lock` dirty files。
2. **W1 faults semantics**：先改 controller 与 unit tests。
3. **W2 builder labels**：改 generator。
4. **W4 generate vectors**：实跑 builder；用 migration invariant checker 验证 39/50、五 entries digest changed、其余 entries digest unchanged。
5. **W3 runner/report**：改 conformance runner；先跑 process tests，再跑 E2 gate。
6. **W5 artifacts**：只允许 runner 写 generated artifacts；检查 permissions/content markers/digests。
7. **W6 process README**：根据 final artifacts 更新。
8. **W7 evidence provenance**：新增 final committed-run table，旧表标 superseded。
9. **W8/W9 core/owner READMEs**：按 conditional rerun 结果更新。
10. **Final verification**：执行 §10 全部静态与 gate checks。
11. **Commit/push**：按 AGENTS.md 单 milestone、逐路径 `git add`、不用 `-A/.`、不 `--no-verify`、不 force-push。若用户另行授权例外，按该例外记录。

## 9. E1/E2/E3 rerun strategy

### 9.1 E2 — mandatory

E2 必须完整重跑：

```bash
cargo +1.96.0 run \
  --manifest-path v25/process/Cargo.toml \
  --locked \
  --bin v25_process_conformance -- \
  --milestone E2 \
  --manifest v25/process/conformance/e2_manifest.json \
  --vectors v25/process/vectors/e2_vectors.json \
  --receipt-out v25/process/conformance/e2_receipt.json \
  --coverage-out v25/process/conformance/e2_coverage.json \
  --fault-report-out v25/process/conformance/e2_fault_injection_report.json
```

同时必须跑：

```bash
cargo +1.96.0 fmt --manifest-path v25/process/Cargo.toml -- --check
cargo +1.96.0 clippy --manifest-path v25/process/Cargo.toml --workspace --all-targets --locked --offline -- -D warnings
cargo +1.96.0 test --manifest-path v25/process/Cargo.toml --locked
cargo +1.96.0 run --manifest-path v25/process/Cargo.toml --locked --bin v25_process_build_vectors
```

### 9.2 E3 — conditional

E3 仅在以下任一 replay input 受影响时重跑：

- `v25/process/src/profile.rs` executor behavior changed；
- `v25/process/src/frame.rs` invoke wire shape/encode semantics changed；
- `v25/process/src/descriptor.rs` descriptor validation/canonical digest changed；
- `v25/process/src/artifact.rs` ArtifactRef/binding/runtime/artifact verification semantics changed；
- `v25/process/src/spawn_unix.rs` process runtime behavior changed；
- `v25/process/fixtures/invoke_fixture.py` 或 `v25/process/src/fixture.rs` owner replay fixture semantics changed；
- `v25/owner/**` vectors/source/conformance inputs changed。

本计划的预期实现不触碰上述 production/replay seam；W3 只改 conformance runner，`faults.rs` 是 process-local conformance controller，不改变 executor behavior。因此默认 **E3 不重跑**，但必须用 git diff/path checklist 证明触发条件均未发生，并在 `v25/owner/README.md` 与 repair evidence 写明该 rationale。若实现过程中发现必须触碰任一 trigger file，立即停止并重估；不能先改后沿用旧 E3 evidence。

若触发 rerun，固定命令为：

```bash
cargo +1.96.0 fmt --manifest-path v25/owner/Cargo.toml -- --check
cargo +1.96.0 clippy --manifest-path v25/owner/Cargo.toml --locked --offline -- -D warnings
cargo +1.96.0 test --manifest-path v25/owner/Cargo.toml --locked
cargo +1.96.0 run \
  --manifest-path v25/owner/Cargo.toml \
  --locked \
  --bin v25_owner_conformance -- \
  --milestone E3 \
  --manifest v25/owner/conformance/e3_manifest.json \
  --vectors v25/owner/vectors/e3_vectors.json \
  --receipt-out v25/owner/conformance/e3_receipt.json \
  --coverage-out v25/owner/conformance/e3_coverage.json \
  --fault-report-out v25/owner/conformance/e3_fault_injection_report.json
```

### 9.3 E1 — normally no-op, conditional only

E1 不应受本 addendum 影响，因为不修改 `v25/core/**` source/vector/conformance semantics。E1 只有在 shared conformance validator、digest、strict JSON、types、fake ledger/evidence/clock 或 E1 vectors/artifacts 被修改时才重跑。预期实现不触碰这些路径，因此默认 **E1 不重跑**；final provenance 使用 committed E1 run `E1-20261207T131146Z-local` 及其真实 digests。

若触发 rerun，固定命令为：

```bash
cargo +1.96.0 fmt --manifest-path v25/core/Cargo.toml -- --check
cargo +1.96.0 clippy --manifest-path v25/core/Cargo.toml --workspace --all-targets --locked --offline -- -D warnings
cargo +1.96.0 test --manifest-path v25/core/Cargo.toml --locked
cargo +1.96.0 run \
  --manifest-path v25/core/Cargo.toml \
  --locked \
  --bin v25_core_conformance -- \
  --milestone E1 \
  --manifest v25/core/conformance/e1_manifest.json \
  --vectors v25/core/vectors/e1_vectors.json \
  --receipt-out v25/core/conformance/e1_receipt.json \
  --coverage-out v25/core/conformance/e1_coverage.json
```

## 10. Verification plan

### 10.1 Migration invariant checker

实施可用 ephemeral Python/script（不必提交）或 runner self-check 验证：

- vector ids exactly current 39 ids；
- declaration count exactly 50；
- expected objects unchanged per vector id；
- only `E2-ART-003/005/006`、`E2-WIRE-009/010` 的 embedded vector digest changed relative to pre-migration baseline；
- migrated file has zero `argv.build`, zero `env.build`, zero `frame.encode` + `exceed_stdout` pair；
- `descriptor.binding` declarations exactly `tamper_argv×2`、`tamper_env×2`、`tamper_cwd×1`（当前 corpus）；
- `descriptor.validate/leak_forbidden_env` exactly 1；`frame.encode/exceed_request` exactly 1。

### 10.2 Report invariant checker

对 final `e2_fault_injection_report.json` 验证：

- schema exactly `v25-process-fault-report-v4`；
- `consumption_mode` 不含 standalone claim `observed_runtime_effect_only`；
- runtime/validator required arrays exactly match §3；
- retired aliases list contains `argv.build`/`env.build`；forbidden pairs list contains both legacy false-semantic pairs；
- rows/consumption flat arrays consistent；
- `validator_scenario_contracts` exactly 12 entries and every validator coverage row joins exactly one contract；
- counts in §6.4；consuming rows 与 declarations 一一对应，non-consuming supplemental rows 全部 `consumes_declaration=false` 且无 `sequence`；
- no retired alias or forbidden legacy pair in vector file or consumption rows；
- `validator_scenario_coverage` rows all have non-empty exact `stage_boundary` and `predicate`；
- `descriptor.binding` row contains all three migrated actions；
- verdict complete iff both classes complete。

### 10.3 Gate and artifact checks

- E2 runner exit 0；
- generated artifact modes `0600`；
- artifact scanner finds no common provider/secret markers；
- receipt counts exactly `total=39,pass=39,fail=0,missing=0,not_applicable=0`；
- all result rows `retry_count=0`；pre-spawn rows `external_io_count=0`；executed rows expected io count unchanged；
- no temp process groups remain（沿用现有 runner fixture assertions）。

### 10.4 Provenance/static text checks

至少执行：

```bash
rg -n '3274e48|uncommitted working tree|E1-20261207T115608Z-local|E2-20261207T115907Z-local|E3-20261207T122421Z-local' \
  docs/reviews/v25-m1-m4-repair-evidence-2026-12-08.md v25/core/README.md v25/process/README.md v25/owner/README.md
```

命中只能位于显式 superseded/intermediate historical section；当前 status/final table 不得命中。

再执行：

```bash
rg -n 'observed_runtime_effect_only|20/20.*injection|v25-process-fault-report-v2|argv\.build|env\.build|exceed_stdout' \
  v25/process/README.md v25/process/vectors/e2_vectors.json v25/process/conformance/e2_fault_injection_report.json
```

允许 `exceed_stdout` 仅出现在 `stdout.read` 或 action registry 语义中；不允许出现在 `frame.encode` row/contract/vector declaration。`argv.build`/`env.build` 只能出现在 retired-stage alias explanation 中，不能是 accepted/current coverage stage。

### 10.5 Independent digest check

对 final artifacts 逐文件重新计算 bytes/sha256/mode，并逐字复制到 evidence/README；不得从 runner stdout 或旧表转抄。建议命令形态：

```bash
python3 - <<'PY'
import hashlib, os
for path in [
  'v25/core/conformance/e1_receipt.json',
  'v25/process/conformance/e2_receipt.json',
  'v25/owner/conformance/e3_receipt.json',
]:
    data = open(path, 'rb').read()
    print(path, len(data), hashlib.sha256(data).hexdigest(), oct(os.stat(path).st_mode & 0o777))
PY
```

实际 final table 必须覆盖 vectors/manifest/receipt/coverage/fault report 全部适用 artifacts，不只是 receipts。

## 11. Final focused-review acceptance conditions

后续 focused review 只有在以下条件全部满足时才可把 B3/F2 关闭并重新评估整体 verdict：

1. **B3 semantic split implemented**：14 个 required runtime points 全部有 `runtime_injection` exact-effect consumption；5 个 required validator scenario points 全部有 input-driven exact-predicate coverage。
2. **No false runtime claim**：report 不再把 parser/constructor/binding/resolution refusal 写成 runtime hook；`consumption_mode` 不再笼统写 `observed_runtime_effect_only`。
3. **Action corrected**：`frame.encode/exceed_request` 取代 `frame.encode/exceed_stdout`；`stdout.read/exceed_stdout` 独立存在且语义不变。
4. **Retirement enforced**：`argv.build`/`env.build` 不出现在 accepted declarations/current rows；只在 retired alias metadata/documentation 中解释。
5. **Vectors preserved**：39 vector ids、50 declarations、expected outcomes、requirement ids 全部保留；唯一 vector content 差异是批准的 stage/action label migration（以及由这些 label 派生的 embedded digest 重算）。
6. **Gate green honestly**：E2 mandatory rerun exit 0，receipt `pass_green`、coverage `complete`、fault report v4 `complete`；没有删除/弱化/跳过任何 negative。
7. **E3/E1 policy satisfied**：若 trigger files 未变，文档明确 no-rerun rationale；若变了，对应 gate 已真实重跑并更新 artifacts。
8. **F2 provenance corrected**：evidence/README 中 M1–M4 implementation commit 为 `55de3e4`；final run ids/digests 与 committed artifacts 一致；旧表明确 superseded；没有未解释 stale run id/base commit。
9. **Hard boundaries intact**：未触碰 V26 production seam、PostgreSQL adapter、真实 provider/network/database、daemon/session、host import、production approval；E4b 仍 blocked。
10. **Review evidence sufficient**：focused reviewer 能直接从 report contracts/rows 看到每个 validator scenario 的 exact boundary/predicate，并能复算 artifact digests。

## 12. Risks、tradeoffs与 edge cases

### 12.1 `(at,action)` uniqueness tradeoff

允许同一 `at` 多 actions 放松了 B3 repair 中的实现层限制，但保留 exact pair uniqueness 与 ordered one-shot consumption。相比新增 derived split vectors，它更好地满足“39/50 全保留”的协调者约束，并避免把同一物理 scenario 人为拆开。风险是未来报告读者误以为同一点多 action 可并行；必须用 declaration order/sequence 明确它们仍串行 one-shot。

### 12.2 Validator scenario evidence sharpness

`E2-WIRE-010` 当前只记录笼统 validation-only 文本；实施后必须补实 binding mismatch assertions，否则只是换一种标签的假绿。`E2-ART-009` 也必须把 parse/validation 分组，否则 exact boundary/predicate 不够清楚。

### 12.3 Supplemental scenario 不构成 coverage inflation

大量 response.decode fixture negatives 与 natural lifecycle negatives 是有价值语义证据，但它们不是 causal runtime injection。`E2-CLASS-009/104` 的 natural lifecycle negatives 同理：它们证明真实 lifecycle outcome 与 cleanup discipline，但 fault 来自 fixture-selected child behavior，而不是 executor/process runtime 内 instrumentation mutation。保留为 `supplemental_scenario_coverage` 可避免证据丢失，同时防止它们满足 required rows。report 必须让 non-required 性质机器可读，不能只靠 README 解释。

### 12.4 Stage count 19 vs original 20

stage namespace 从 20 变 19 是 retirement/merge 的结果，不是 coverage 缩减。reviewer 可能关注数字变化；report/evidence 必须同时展示 retired aliases、action-level migration 和 50/50 declarations consumed，证明没有缩水。

### 12.5 E3 formal dependency

原 E3 的正式验收依赖 E1+E2 pass_green。由于本 addendum 预期不改变 E3 replay inputs，协调者裁决允许 conditional no-rerun；但文档必须明确 trigger checklist。若 reviewer 要求形式化重跑，实施者应遵守新的协调者指令，而不是用本计划阻挡。

## 13. Explicit non-goals

- 不实现 production executor sandbox、PostgreSQL LedgerPort adapter、V26CordisAdapter、daemon/session、multi-owner/multi-host、fair scheduler。
- 不重新打开 M1–M4 已关闭语义，除非实施中发现新证据；若发现，停止并重新 review。
- 不处理 F3 `reconcile_original` facts-aware port hygiene；它是非阻塞后续合同清理，不属于 B3/F2 最小修复。
- 不把 supplemental response/decode suite 删除；它只是不再冒充 required-quality injection。
- 不修改 `.loopx` 或 LoopX 状态；不调用真实 provider/network/database。

## 14. Open questions

无阻塞性 open design questions。新 E2 final run id 与 regenerated artifact digests 是 implementation-time facts，不能预先知道，必须在实施时如实填入。若实施过程中触发 E3/E1 rerun 条件，对应 run id/digests 也成为 implementation-time facts；不得预先编造。

本 addendum implementation commit hash 是 post-commit provenance fact，不是可在同一 commit 内自引用填入的 design input；不得猜测或预写。实施后由 commit object、final handoff 或后续 focused review 直接引用 git 事实；若协调者要求 evidence 文件内显式记录该 hash，只能作为单独、明确标记的 post-commit provenance follow-up 处理。
