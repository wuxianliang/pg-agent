# V29 G5H H2a-04 真实 G5 Harness 负例实施报告（2026-12-27）

**状态：** H2a-04 负例实施证据；**不是** H2a 总验收，不是 G5H/H2/H3/H4 gate PASS，不是 production activation。
**工作树：** `main` / `d8c3ad850071a21fbb347ff6933779254483edf5`（未 commit/push）。
**范围：** 真实 G5（disposable PostgreSQL 18.4、`g5h` profile、wasmtime 52.0.1）负例 1/2；纯单测负例 3/4/6；负例 5 记录为 `not_implemented` 并附现有 `harness_event_append` replay 证据。
**写域：** `v29/.scratch/h2a-harness-guests/negative/**`（ignored）、新建 `v29/tests/test_harness_negative.py`（untracked）、本报告（新增 untracked）。未修改 `v29/runtime/**`、`v29/wasm/**`、SQL、migrations、HC/HA/HM/HL、计划；未 commit/push；未调用真实 provider。

---

## 1. 结论

| # | 负例 | 载体 | 实际结果 |
|---:|---|---|---|
| 1 | invalid response | 真实 G5 C17 guest 返回 1 字节 `0xff` | G5 receipt `outcome=ok`、`output_commitment=sha256(0xff)`；`HarnessGateway.send` → `responded_error` / `invalid_response`，`value=None`；零 Cordis settlement/event/request；receipt 恰 1 条 |
| 2 | guest trap | 真实 G5 C17 guest 主动 trap | G5 receipt `outcome=trap`、`output_commitment=sha256(b"")`；`HarnessGateway.send` → `responded_error` / `guest_trap`，`value=None`；零 Cordis settlement/event/request；receipt 恰 1 条 |
| 3 | listener 误路由 | fake invoker 纯单测 | `responded_error` / `listener_not_supported_in_h2a`；invoker 调用 **0**、decoder 0、recorder 0；`model_call`/`barrier`/空 kind 同样 `operation_not_allowed` 且零调用 |
| 4 | stale claim | fake invoker 纯单测 | `dispatch.context` 的 attempt/fence 与 claim（owner fence）不一致、自相矛盾或缺失 → `stale_claim`；invoker 调用 **0**、decoder 0、recorder 0 |
| 5 | 重复 dispatch 幂等 | fake invoker 纯单测 + 既有 live replay gate | **gateway 层 `not_implemented`**：同一 attempt/seq 第二次仍调用 invoker（实测 2 次），不查事件 slot；事件层 `harness_event_append` 已有 exact replay，由 `test_harness_crash.py` 实测 115 cases；归属 **H2a-05** |
| 6 | 投影/结算失败回滚 | fake attempt_recorder 抛错/拒绝纯单测 | 原 disposition/value/error 不变，附加 `residual_debt={"reason":"harness_event_append_failed"}`；成功、失败、unknown 三路均不伪造成功、不自动重试 |

- 真实 G5 负例 1/2 均为 **GO 35/35**，两个 scratch cluster 均 `cleanup_ok=true`（五项 cleanup proof 全真）。
- 新纯单测 `v29/tests/test_harness_negative.py`：**118 cases 通过**，`not_implemented=1`。
- 既有回归：`v29/tests/test_harness_gateway.py` **PASS 1028 cases**；`v29/tests/test_harness_crash.py` **passed 115 cases, live=true**。
- 本 lane 只覆盖 H2a-04 指定负例；正向 G5 路径引用 H2a-03b C17 报告与 H2a-03c parity 报告，本 lane 未重跑正向 `HarnessGateway` 控制或 Rust/MoonBit。

---

## 2. 环境与 provenance

- 工作树 HEAD：`d8c3ad850071a21fbb347ff6933779254483edf5`（G5 evidence `preflight.json` 记录；运行后新增本报告与允许的新测试文件，未改 tracked 文件）。
- PostgreSQL：**18.4**（`server_version_num=180004`）；每变体独立 disposable scratch cluster。
- migration profile：`g5h`；applied steps 两变体均为 `[1, 2, 3, 4, 5, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18]`。
- 引擎：wasmtime `52.0.1`；engine fingerprint `92f0f5dc433c1a6ab688fcce4f474208c5af692276269b95c0d1d2abf64dc5a5`；compiler options digest `2cef3cf6ed34cd0d1f3c85b0a2b0936e1eec29692faa72d3e2cce905dcd9a92f`；resolver digest `d8e1fdacc7ef46401ec6429c92831455ace997fee8bd9f0b0d392bbefd304dbb`。
- 工具：clang 23.1.6、wasm-tools 1.263.0。
- 复用 C17 lane 共享二进制（未重建）：
  - host library：`v29/.scratch/h2a-harness-guests/c17/bin/libpgagent_wasm.dylib`，11,891,472 B，SHA-256 `808fb002fb5d687a7f3f0cb25062da27deaa63defc3d6d441d0889413fbe23b9`；
  - cwasm helper：`.../c17/bin/wp4_cwasm`，11,129,216 B，SHA-256 `713dd3034e06a6984794bc1e058df92bc40a69dc1e71fe094e3b287376c4731e`；
  - resolver：`.../c17/bin/v29-dig-surface-resolver`，2,610,848 B，SHA-256 `d8e1fdacc7ef46401ec6429c92831455ace997fee8bd9f0b0d392bbefd304dbb`。
- G5 package SQL SHA-256 `9373352b5163d6536c8fbd1721929e708fe2965d93ce34aec29689ace7f4c21b`；control SHA-256 `32acf216f8754b4295b7c85126ab799d44ddf0f82b23aef27e72b4ba9a3cc0c5`；package library SHA-256 `c1c36d611ecc97771dc423d94c916290e08dcd2a6facb0587bfa0bfd24a2d0ee`（运行前后不变）。运行期间按 C17 流程把 scratch cluster 的 staged library 替换为所选 host library（`808fb002…`）；package 原 library 未被改写。
- 所有 G5 路径均经 admission → approval → build/attestation → CAS → `pgagent_wasm.execute_step` → `step_receipts`；`HarnessGatewayConfig` 使用 `s1_wasm` profile、冻结 6-key budget、`G5Invoker`（默认 `commit=False`，lane 在 send 后单独 commit 以检查 receipt）。

### 2.1 负例 guest 源

| 变体 | 源 | 行为 |
|---|---|---|
| invalid_response | `v29/.scratch/h2a-harness-guests/negative/guest/invalid_response.c` | zero-import C17 guest；`step` 返回 1 字节 `0xff`（不是 canonical CBOR Harness response） |
| guest_trap | `v29/.scratch/h2a-harness-guests/negative/guest/guest_trap.c` | zero-import C17 guest；`step` 直接 `__builtin_trap()` |

两个 guest 均按 C17 流程构建：clang → `wasm-tools validate` → `component embed`（G5 expected WIT / world fiber）→ `component new` → 追加 canonical `pgagent:component` declaration → `validate` / `component targets` / `component wit` / `print`；随后 `wp4_cwasm` 预编译，删除临时 `tmp/`。C17 lane 的 driver 构建/静态检查函数被 negative driver 直接复用（`importlib` 加载 `../c17/run.py`，只覆盖 `LANE`/`SOURCE`）。

---

## 3. 真实 G5 负例 1/2

### 3.1 运行命令与退出码

在仓库根目录执行（均退出码 **0**）：

```bash
uv run --frozen python v29/.scratch/h2a-harness-guests/negative/run.py run \
  --variant invalid_response --run-id final-invalid-response

uv run --frozen python v29/.scratch/h2a-harness-guests/negative/run.py run \
  --variant guest_trap --run-id final-guest-trap
```

### 3.2 G5 IDs / component / receipt

| 项 | invalid_response | guest_trap |
|---|---|---|
| run id | `final-invalid-response` | `final-guest-trap` |
| component bytes | 956 | 880 |
| component SHA-256 / artifact digest | `b4be5b6fd594035b5c337f08e6bc35635919e9bad5774795cf3a84f242930943` | `d337262b06d8fc4f2c8449ae074f7f375304fb020af1d052c0f1317ad30beeb6` |
| logical_artifact_id | `9e2aff70-f4f0-5f50-8dda-70da0f6c100c` | `85b4d697-9560-5738-928b-342cbacb846a` |
| admission_id | `2df0aa45-4398-53ab-9812-d9d67869a86d` | `df01d15b-e2bb-5994-b7f2-a5d0bee6b425` |
| approval_id | `233b6f33-fd53-5d11-b288-8126153c1591` | `68cc6084-f171-58d5-bcf1-c98872acaaa5` |
| build_id | `c6e7f30b-c877-5639-9017-9ad6c6ab2fa4` | `74092086-6d41-5120-8132-11f491fed5f7` |
| attestation_id | `17e856c0-7558-545e-9beb-86fa6b533d57` | `d9e983c6-36cf-5893-9c7c-ff988d26921d` |
| cwasm SHA-256 | `386f96429317d248bc410fa77fe669e9400460cf2c3a8aa07e23d4025f3304c6` | `ddf81fa03ce34ef30c3777d2a2018d15e197f794aece1eab11356b9cd6e3a0bd` |
| receipt `step_execution_id` | `d44e04c6-ff36-45c2-b8c5-5bdf48e92dd6` | `2e5072a5-e7b1-4c36-9b33-8bac144e1186` |
| receipt outcome | `ok` | `trap` |
| receipt fuel_consumed / limit | 62 / 1,000,000,000 | 36 / 1,000,000,000 |
| receipt input_commitment | `bb3a7309d8e7c1ba80d854be15a5d667e247cf6c6c29c8001e2ae17605a2e2d5` | `c3aa6a4e06b53e0158f5577bbdda040bc9df230039720d75988ea8305e846169` |
| receipt output_commitment | `a8100ae6aa1940d0b663bb31cd466142ebbdbd5187131b92d93818987832eb89` = `sha256(0xff)` | `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855` = `sha256(b"")` |
| gateway result | `responded_error` / `invalid_response` | `responded_error` / `guest_trap` |
| gateway value / cleanup / debt | `None` / `complete` / `None` | `None` / `complete` / `None` |
| gateway status | `found` | `found` |
| invoker calls / decoder calls | 1 / 0 | 1 / 0 |
| in-memory recorder event kinds | `harness.dispatched` → `harness.settled` | `harness.dispatched` → `harness.settled` |
| recorder outcome / executed / reason | `failed` / `true` / `invalid_response` | `failed` / `true` / `guest_trap` |
| recorder g5_outcome / g5_reason_code | `null` / `null` | `trap` / `trap` |
| recorder step_execution_id | `null`（G5Invoker 未向 gateway 暴露该字段） | `2e5072a5-e7b1-4c36-9b33-8bac144e1186` |

**G5 vs Harness 边界说明：**

- invalid_response 变体中，G5 本身执行成功（receipt `outcome=ok`，`output_commitment=sha256(0xff)`），说明 guest 确实返回了 1 字节 `0xff`；`HarnessGateway` 在 Harness response 解码阶段拒绝，返回 `responded_error` / `invalid_response`。这不是 G5 执行失败，也不是 G5 伪造失败。
- guest_trap 变体中，G5 记录 `outcome=trap`；`G5Invoker` 将其映射为 `G5ExecutionFailure("guest_trap")`，`HarnessGateway` 返回 `responded_error` / `guest_trap`。
- 两次运行均只有 1 条 G5 step receipt（`receipts_before=0` → `receipts_after=1`）；`v29_cordis.requests`、`v29_cordis.events`（含 `entity_type='harness_attempt'` 的 Harness 事件）、`v29_cordis.wasm_artifact_approvals` 均无新增（见下表），因此 **无 Cordis settlement、无伪造 value、无额外事件**。本 lane 的 attempt_recorder 是纯内存 recorder，只捕获 gateway record，不执行 `harness_event_append`。
- 两个 cluster 的 cleanup proof 均为：`destroyed=true`、`pg_ctl_returncode=0`、`postmaster_pid_absent=true`、`root_removed=true`、`socket_removed=true`；`cleanup_ok=true`。空的 `pg-scratch` 父目录在验证为空后已 `rmdir`；临时 `tmp/` 已删除；本 lane 无 Cargo target 目录。

### 3.3 写边界计数（两变体相同）

| 计数 | before | after |
|---|---:|---:|
| `pgagent_wasm.step_receipts` | 0 | 1 |
| `v29_cordis.requests` | 0 | 0 |
| `v29_cordis.events`（全部） | 0 | 0 |
| `v29_cordis.events`（`entity_type='harness_attempt'`） | 0 | 0 |
| `v29_cordis.wasm_artifact_approvals` | 1 | 1 |

---

## 4. 纯单测负例 3/4/6

### 4.1 运行命令

在仓库根目录执行（退出码 **0**）：

```bash
uv run --frozen python v29/tests/test_harness_negative.py
```

输出：

```text
[not_implemented] gateway-level duplicate dispatch idempotency: NOT_IMPLEMENTED; same attempt/seq re-invokes G5 (owner H2a-05); harness_event_append exact replay is the existing event-level evidence
[passed] v29 g5h h2a negative unit; cases=118; not_implemented=1
```

### 4.2 测试 cases 分布

| 测试 | cases | 覆盖 |
|---|---:|---|
| `test_listener_misrouting_zero_invoker` | 30 | `listener_call` 在有效/缺失/空 context 下均 `listener_not_supported_in_h2a`；invoker/decoder/recorder 全 0；status `unknown`；`model_call`/`barrier`/空 kind 均 `operation_not_allowed` 且零调用 |
| `test_stale_claim_zero_invoker` | 56 | 匹配 claim 正例；context attempt/fence 与 owner claim 不一致、fence > attempt、attempt=0、fence<0、字段缺失、effect/run 不一致、owner attempt/fence/run 不一致 → `stale_claim`；invoker/decoder/recorder 全 0 |
| `test_recorder_failure_preserves_disposition_and_adds_debt` | 24 | recorder 抛异常（成功/失败/unknown）；recorder 返回 refused/conflict/stale/false；原 disposition/value/error/cleanup 保持；`residual_debt=harness_event_append_failed`；unknown 不自动重试 |
| `test_duplicate_dispatch_observation` | 8 | 同一 dispatch 两次：invoker 实测 2 次；两次 record 的 `HarnessAttemptRecorder` 事件请求字节相同（dispatched→settled）；记录为 `not_implemented` |
| **合计** | **118** | |

关键断言：

- 负例 3：`result.error == {"code": "listener_not_supported_in_h2a"}`，`len(invoker.calls) == 0`。
- 负例 4：`result.error == {"code": "stale_claim"}`，`len(invoker.calls) == 0`。
- 负例 6：recorder 抛 `RuntimeError("append failed")` 时，成功结果仍为 `responded_ok` 且 value 保留；失败结果仍为 `responded_error` 且 error 保留；两者 `residual_debt == {"reason": "harness_event_append_failed"}`，无伪造成功。

---

## 5. 负例 5：重复 dispatch 幂等（`not_implemented`）

**实际结果：gateway 层 `not_implemented`；归属 H2a-05。**

- `HarnessGateway.send` 没有按 `effect_id/attempt/fence`（或 attempt/seq）缓存、查 slot、短路或 replay；`status` 只记录 `found`，不阻止下一次 `send`。
- 新单测 `test_duplicate_dispatch_observation` 对同一 `GatewayDispatch` 连续调用两次：invoker 调用 **2 次**，recorder 记录 **2 次**，两次结果均为 `responded_ok`。这说明当前 gateway 不是幂等的。
- 两次 gateway record 经 `HarnessAttemptRecorder.requests(include_prepared=False, start_entity_seq=1)` 生成的 event-append 请求字节 **完全相同**（`harness.dispatched` @ seq 1、`harness.settled` @ seq 2），因此如果上层把这些记录交给 `v29_cordis.harness_event_append`，事件层有 exact replay 的输入；但 gateway 自身在调用 G5 之前不查该 slot，仍会第二次执行。
- 现有事件层 replay 证据：`v29/cordis/schema_v4_harness.sql` 的 `harness_event_append` 在 `v_slot_count=1` 且 `event_kind`/`effect_id`/canonical payload 相同时返回 `disposition='replay'`（约 583–590 行）；同一文件对 claim/fence 校验在前（D-G5H-14 基线）。
- 已运行既有 live gate 作为 replay 证据（仓库根，退出码 **0**）：

  ```bash
  uv run --frozen python v29/tests/test_harness_crash.py
  ```

  输出：`[passed] v29 g5h harness crash; cases=115; live=true`。其中 CR-02 `prepared` 重试 exact replay、CR-04 terminal ACK-loss 重试 replay 且零写、CR-10 late audit replay、CR-11 inverse replay 均通过；`not_applicable` 项（CR-06/07/08/09/13）为该 gate 的既有登记，不涉及本负例。

**未伪造声明：** 本报告不把上述事件层 replay 证据当作 gateway 层幂等 PASS；负例 5 仍为 `not_implemented`，需 H2a-05 决定并实现 gateway/组合层的 attempt/seq 幂等或显式 slot 查询顺序（同时保持 claim/fence 校验语义）。

---

## 6. 既有回归与测试证据

| 命令（仓库根） | 退出码 | 结果 |
|---|---:|---|
| `uv run --frozen python v29/.scratch/h2a-harness-guests/negative/run.py run --variant invalid_response --run-id final-invalid-response` | 0 | GO 35/35；`responded_error`/`invalid_response`；cleanup_ok |
| `uv run --frozen python v29/.scratch/h2a-harness-guests/negative/run.py run --variant guest_trap --run-id final-guest-trap` | 0 | GO 35/35；`responded_error`/`guest_trap`；cleanup_ok |
| `uv run --frozen python v29/tests/test_harness_negative.py` | 0 | 118 cases；not_implemented=1 |
| `uv run --frozen python v29/tests/test_harness_gateway.py` | 0 | PASS: 1028 cases |
| `uv run --frozen python v29/tests/test_harness_crash.py` | 0 | passed 115 cases；live=true |

- `test_harness_gateway.py` 为既有 H2a-02 纯单测 gate；本次未修改 `v29/runtime/**`，该 gate 仍全绿。
- `test_harness_crash.py` 使用 disposable PG 18.4、`g5h` profile 与 migration 18 的窄 writer；本次运行后无残留 cluster（该 gate 自带 cleanup proof）。

---

## 7. not_implemented 列表

| 项 | 状态 | 归属 | 证据 / 说明 |
|---|---|---|---|
| gateway-level duplicate dispatch idempotency（同一 attempt/seq 第二次不再执行） | **not_implemented** | **H2a-05** | `test_duplicate_dispatch_observation` 实测 invoker 2 次；`HarnessGateway.send` 无 slot/replay 查询；事件层 `harness_event_append` exact replay 存在并由 `test_harness_crash.py` 115 cases 实测。不得把事件层 replay 当作 gateway 层幂等 PASS。 |

本 lane 未发现其他需要登记为 `not_implemented` 的指定负例。

---

## 8. 失败点 / 过程说明

- **最终运行无失败点**：两条真实 G5 负例命令、`test_harness_negative.py`、`test_harness_gateway.py`、`test_harness_crash.py` 均退出码 0。
- 本 lane 未跑真实 provider；未重建 host library / cwasm helper / resolver；未修改 tracked runtime/wasm/SQL/migrations/plan 文件。
- 过程说明：G5 负例 lane 直接 `importlib` 加载 `v29/.scratch/h2a-harness-guests/c17/run.py` 复用其构建/静态检查函数；`LANE` 与 `SOURCE` 在 negative driver 中覆盖为 negative lane / 对应 guest 源。G5 admission/approval/build/attestation/CAS 安装步骤由 negative driver 按 C17 流程实现，G5 IDs 与 C17 报告中的固定 ID 不同（按变体派生 uuid5），因此可与 C17 运行区分。
- 未对 `v29/tests/test_harness_negative.py` 之外的既有测试文件做修改；该新文件是允许的可选写域，当前为 untracked。
- 本报告只声明 H2a-04 指定负例的实施证据；不声明 H2a 总验收、H2/H3/H4 gate PASS 或 production activation。

---

## 9. 证据索引

| 证据 | 路径 / 摘要 |
|---|---|
| negative driver | `v29/.scratch/h2a-harness-guests/negative/run.py`（SHA-256 `fe818cf49b879af5f1ef305c94d12df324b82d01b03a4744a7eca32aede8fa9f`） |
| invalid-response guest 源 | `v29/.scratch/h2a-harness-guests/negative/guest/invalid_response.c`（SHA-256 `f7d7de809be4b02e3ab874d2fb3dc60d1d5b5132b0cc65bc5b149a84594265b3`） |
| guest-trap guest 源 | `v29/.scratch/h2a-harness-guests/negative/guest/guest_trap.c`（SHA-256 `cf16bd2cf4cd77b1dcfeefb3aff5d4ca70f6d626564a057f07cafa979da2393d`） |
| invalid-response 构建 | `v29/.scratch/h2a-harness-guests/negative/runs/final-invalid-response/build.json` |
| invalid-response 静态检查 | `v29/.scratch/h2a-harness-guests/negative/runs/final-invalid-response/component-checks.json` |
| invalid-response 预编译 | `v29/.scratch/h2a-harness-guests/negative/runs/final-invalid-response/precompile.json` |
| invalid-response G5 evidence | `v29/.scratch/h2a-harness-guests/negative/runs/final-invalid-response/g5-evidence.json`（SHA-256 `7b75c3abfee7aea5d283c70f3a4eec562058f1645dfe9ca5d7ac01faf4fe14d8`） |
| invalid-response summary | `v29/.scratch/h2a-harness-guests/negative/runs/final-invalid-response/summary.json`（SHA-256 `7400f42bc442cf7995b4bf44171535582219b604bedb357b018b12f5dd550c7d`） |
| guest-trap 构建 | `v29/.scratch/h2a-harness-guests/negative/runs/final-guest-trap/build.json` |
| guest-trap 静态检查 | `v29/.scratch/h2a-harness-guests/negative/runs/final-guest-trap/component-checks.json` |
| guest-trap 预编译 | `v29/.scratch/h2a-harness-guests/negative/runs/final-guest-trap/precompile.json` |
| guest-trap G5 evidence | `v29/.scratch/h2a-harness-guests/negative/runs/final-guest-trap/g5-evidence.json`（SHA-256 `029a926d1d006300fbdc25c0492b09551945a2973a45c788f2266417ed8901b9`） |
| guest-trap summary | `v29/.scratch/h2a-harness-guests/negative/runs/final-guest-trap/summary.json`（SHA-256 `b605e9da372a26176a574ebaade0c575102084c89b8b74e74a9110ae8bb2c04c`） |
| 纯单测负例 3/4/6/5 观察 | `v29/tests/test_harness_negative.py`（SHA-256 `93562928db2e0595ceae118587d6bb9ee72c3f8125d19bd452076852f591bdc6`） |
| 事件层 replay 实现 | `v29/cordis/schema_v4_harness.sql`（`v_slot_count=1` 与 `disposition='replay'` 段，约 583–590 行） |
| 事件层 replay live gate | `v29/tests/test_harness_crash.py`（115 cases，CR-02/CR-04/CR-10/CR-11 等） |
| 既有 gateway 回归 | `v29/tests/test_harness_gateway.py`（1028 cases） |
| 正向 G5 C17 基线 | `docs/reviews/v29-g5h-h2a-c17-report.md` |
| 三语 parity 基线 | `docs/reviews/v29-g5h-h2a-parity-report.md` |

**本报告只声明 H2a-04 指定负例的实施证据；不声明 H2a 总验收、完整 S1 语言验收或任何 gate PASS。**
