# V29 G5H H4 收口（2026-12-27）

**状态：** H4 **complete（scoped lane）**。适配器、session 与真实 V25 `NativeOwnerExecute` live 证据均已具备。  
**LoopX goal：** `v29-g5h-g0`；**基线：** `main` / `484f60ec`。

## 1. 结论

- process frame 协议、timeout、cancel、unknown、reconcile、零重试：**已实现并有 93 cases**；
- **[STALE pre-H4-06]** transport 是本地 `subprocess`，**不是 V25 owner**；未走 obligation/boundary/evidence/settle；
- **[STALE pre-H4-06]** H4 的“真实 V25 owner”退出条件**不满足**（D-G5H-20）。
  → Superseded by H4-06 (§3 table, §6 below). The two bullets above describe the H4-02 state only.

## 2. 交付

| 项 | 证据 |
|---|---|
| `harness_process.py` | profile 校验、frame、response、五状态映射 |
| `harness_process_runner.py` | subprocess transport、超时强杀 |
| `HarnessProcessSession` | 幂等、unknown、reconcile、cancel、cleanup |
| tests | 51 + 17 + 25 |
| migration 20 | cleanup debt writer（D-G5H-18 resolved） |

## 3. H4 退出清单

| 条件 | 状态 |
|---|---|
| frame/profile/response 合同 | 通过 |
| timeout/cancel/cleanup | 通过（本地 transport） |
| unknown 不自动重试 | 通过 |
| reconcile 不执行 | 通过 |
| 真实 V25 owner | **通过**（H4-06：harness frame 经 NativeOwnerExecute，2 live cases） |
| 真实 process descriptor 与 runtime digest 绑定 | **通过**（descriptor/invocation/record bound in H4-06） |
| g5h accept 到 20 / probe 21 | 通过 |

## 4. 未闭合

| ID | 项 | 影响 |
|---|---|---|
| D-G5H-20 | **已解决**：H4-06 真实 V25 owner 路径 | 无 |
| D-G5H-19 | 事件绑定未持久化 | inverse/teardown 事件身份仍为合成 |
| H2b-00 | listener writer 接缝未获准 | 五模式未接 |

## 5. 建议

1. **[STALE pre-H4-06]** 若要完成 H4：接 V25 `v25_process` 的 owner 执行链，或明确把 subprocess 标为非生产并重裁 H4。
   → Already done by H4-06 for the ok lane; see §6 for the exact lane/version/obligation path.
2. 不要把本地 transport 的 ok 当作 Cordis/V25 结算。
3. H2b 继续 blocked，不因 H4 收口自动解除。

**本文件不是 gate PASS。**

---

## 6. H4-06 lane / 版本 / obligation 路径（A4 补齐，2026-12-28）

Source: `v29/tests/test_harness_process_v25_live.py` (2 cases, exit 0 after R1-FIX-03).

| 维度 | 实际取值 |
|---|---|
| gate | `v29/tests/test_harness_process_v25_live.py` — `owner->adapter ok`, `payload round-trip through owner` |
| **lane** | S3-process **ok 分支** only: `HarnessProcessAdapter` + `ProcessProfileV1` + `invoker=owner_execute`. **No** timeout/cancel/crash/unknown V25 branch. |
| 身份 | `CREATE ROLE v29h4_*` + `GRANT v29_exec_owner`; `v29_exec.owner_incarnations('owner-h4-v25','fence-h4-v25', gen=1, deadline 60000, margin 1000)` |
| **版本（迁移 profile）** | `migrations._load_step_registry(profile="g3")` → `1,2,3,4,5,7,8`. This gate does **not** consume `g5h` (17–25). |
| 引擎 / guest | 无 wasm guest。artifact 为 Python wrapper 脚本，解释器取 `test_g3_process_wire.gc06_fd_capable_python()`。 |
| **obligation 路径** | `native.make_obligation_create_envelope(execution_id, POLICY)` (`compensation_policies.policy_version='g3'`, `unknown_safe=true`, `approval_required=false`) → `process.attach_process_invocation` → `native.NativeOwnerExecute(PermitAuthorityTransport(conn), trusted_roots=[root, interpreter_dir]).execute(record, make_auth(owner,fence), evidence_dir, envelope)`; `native.build(with_custody=True)` |
| 结果断言 | 读 `v29_exec.tool_result_records.normalized_value`（`external_execution_id` + `attempt=1`）断言 frame base64 往返，随后 `conn.rollback()` |
| **未断言** | obligation **settle/compensation 终态**、evidence/boundary 逐项字段、boundary ACK、cleanup。H4-06 proves create→execute→tool_result promotion→frame round-trip, **not** a full settle chain. |

**Boundary:** `D-G5H-20` is resolved only at the “harness frame runs through real `NativeOwnerExecute`” layer, scoped to 2 ok-branch cases on the `g3` profile with no guest. G7 external continuation must not select evidence by the H4 heading; it must re-prove per this table. Full-lane and settle-chain gaps are handed to B7-5/B7-6.
