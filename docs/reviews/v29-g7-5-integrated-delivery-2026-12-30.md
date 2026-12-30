# V29 G7-5 集成与限域关闭交付记录（2026-12-30）

> **最终状态：同步 G7 qualification 的实现、实测与独立 final Review 均已完成，GO；里程碑按 AGENTS.md 提交并推送。**
> **不是 production activation、不是 G7-X、不是原子 G5H host composition、不是 MoonBit/JS/TS host 交付。**
> 基线：main `df1b811ea5cc07f3551903165b314a137c26a651`。G7-1…4 的既有实现未重写，未新增 migration。

## 1. 最终写集

新增：

- `v29/tests/test_g7_integrated.py`
- `v29/tests/test_g7_evidence.py`（独立 bundle validator + host-import 外部 capture）
- `v29/wasm/vectors/g7-final.json`
- `docs/reviews/v29-g7-conformance-matrix.md`
- `docs/reviews/v29-g7-deviation-ledger.md`
- `docs/reviews/v29-g7-5-integrated-delivery-2026-12-30.md`

仅收尾所需修改：

- `v29/wasm/vectors/g7-manifest.json`：G7-5、30 IDs、5 个 vector 文件、51 个文件 digest、46 条普通 execution records + 1 个 detached receipt、A3/G6/integrated/registry 结果；
- `v29/tests/test_host_import.py`：仅做普通静态/ABI 校验，不读取 `/tmp` 历史日志，也不生成自身 receipt。

`v29/README.md` 已恢复 HEAD 原样，**不在最终写集**，因此未触发其 A1 rebind 规则。

未创建 `v29-g7-final-review.md`：它应由独立 reviewer 产生。未修改 native、migration、
`v29/migrations.py`、worker、G7-4 实现或历史 receipt。

## 2. I01 真实 RuntimeWorker 组合

### 2.1 执行链

`test_g7_integrated.py` 复用 G2 T02 的 `SessionAPI`、`SqlDriver` 和 `RuntimeWorker.drive`：

1. 真实 session start 后，第一阶段 worker 执行 model→tool，保留 active run/pin；
2. tool 将已准入 host artifact 绑定到真实 pin，读取权威 session/effect/attempt/fence/episode 行；
3. native public host entry 在 RR 内运行 1 个 root query 和 1 个真实 host→host invoke，child 再跑 restricted query；
4. 独立重算 root context、handle/params/result digest，并核对 2 个 frame、2 条 query log、receipt、same backend/snapshot；
5. drift/revoke 矩阵结束后，恢复同一 fixture 执行 final model，达到 `terminal_success`。

最终公开 fixture ID：run `b997a1ae-aa55-3847-22ea-67bfce365ae3`，effect
`6a9477a4-ec07-c61d-1822-5f072e47e870`，root `de104a94-5cec-4770-91b3-d8be5df5bbba`，
attempt=1、fence=1。RLS 结果为 `(1,10),(2,20)`，parent/child 一致。

```bash
/Users/wxl/Projects/pg-agent/.venv/bin/python v29/tests/test_g7_integrated.py
# exit 0；test_g7_integrated: total checks=121 not_run=0
# 日志 /tmp/g7-5-integrated-final.log
```

### 2.2 qualification fixture 的明确边界

- G2 默认 principal 不是 native host 所需 UUID；测试先关闭原 fixture binding，再配置 qualification UUID binding，
  独立断言 open binding=1，并由 `run_stream_ensure` 接受；通用 principal 映射仍未交付。
- fresh v2 install binding 必须 `committed` 并读回全部字段；legacy 部分是 privileged compatibility provisioning，
  未修改 immutable declaration/artifact_bytes_digest，不把它冒充 controlled-writer 验证。
- worker 的完整 tool outcome、claim、result rows 和 canonical outcome digest 均独立核验。
- host RR root 与 G2 Cordis settlement 是两条提交边界；本 gate **不宣称**原子 G5H T1/T2 host composition。

## 3. G01/G03 零执行矩阵

| case | 预期 / 实测结果 | 零执行证据 |
|---|---|---|
| missing policy | `host_import_disabled` | SQL preflight no native + 全部计数差分=0 |
| malformed root envelope | `malformed_envelope` | 同上 |
| native build drift | `native_build_mismatch` | 同上 |
| callback-set drift | `callback_set_mismatch` | 同上 |
| query registration version drift | `callback_set_mismatch` | 同上 |
| 当前有效 policy 先执行成功，再 revoke + backend reuse（两次新 root） | `host_import_disabled` / SQL preflight no native | 同上 |
| ordinary role policy publish forgery | SQLSTATE 42501 | 无执行事实变化 |
| direct policy-table INSERT | SQLSTATE 42501 | 无执行事实变化 |
| ordinary role public host entry | SQLSTATE 42501 | 无执行事实变化 |
| bound runtime 直接调用私有 native symbol | SQLSTATE 42501 | 无执行事实变化 |

native refusal 必须显式返回整数 `entered=0`；SQL preflight 不得用缺省 0 冒充 native entry。
每次 refusal 比较独立 observer 上的全部 frame、depth>1 child frame、query log、成功 receipt、
`v29_exec.execution_records`、`external_obligations`、`dispatch_boundaries`。合法 core `execute_step`
在 revoke 前后各成功一次，golden output 不变；最终 backend 健康检查通过。

## 4. A3 当前 native 52 / parser-v2 再资格化

环境：`/Users/wxl/Projects/pg-agent/.venv/bin/python` 3.12.11；uv shim 在 PATH 首位；
offline directory-source vendor 188 包；`CARGO_NET_OFFLINE=true`；PostgreSQL 18.4 disposable clusters。
详见 `/tmp/g7-5-environment.log`。未调用真实 provider/network。

当前 native cargo metadata/build 均 exit 0。保留 dylib：
`/tmp/g7-5-native-build-df1b811e/libpgagent_wasm.dylib`，SHA-256
`9a2ba5e4704eabc79ef22b0728ba0bc3ac11b430401d84b0626cb321bb580c58`，11,027,040 B。
Packaging fresh-target 的 library 为 `e29f0af09b3f467e57c6468773212021d5c91b61b164b399c35d7e15f0b96aab`；
不同 target 路径不混称同一二进制 digest。

| gate argv（Python 前缀同上） | exit | cases | 最终日志（/tmp） |
|---|---:|---:|---|
| `cargo +1.99.1 metadata … --locked --offline --format-version 1` | 0 | metadata retained | `g7-5-a3-g5-cargo-metadata.log` |
| `cargo +1.99.1 build … --release --offline --locked --no-default-features --features pg18` | 0 | native 52 build | `g7-5-a3-g5-cargo-build.log` |
| `v29/tests/test_contracts.py` | 0 | 400 | `g7-5-a3-g5-contracts.log` |
| `v29/tests/test_g5_expected_contract.py` | 0 | 20 | `g7-5-a3-g5-expected-contract.log` |
| `v29/tests/test_g5_resolver_pin.py` | 0 | **122；clean rebuild** | `g7-5-a3-resolver-clean-rebuild.log` |
| `v29/tests/test_g5_registry.py` | 0 | 153 | `g7-5-a3-g5-g5-registry.log` |
| `v29/tests/test_g5_admission.py --live` | 0 | 355 | `g7-5-a3-g5-admission.log` |
| `v29/tests/test_g5_role_audit.py --live` | 0 | 542 | `g7-5-a3-g5-role-audit.log` |
| `v29/tests/test_g5_approval.py --live` | 0 | 74 | `g7-5-a3-g5-approval.log` |
| `v29/tests/test_g5_trust_chain_matrix.py --live` | 0 | 92 | `g7-5-a3-g5-trust-chain-matrix.log` |
| `v29/tests/test_g5_cbor_profile.py` | 0 | 6814 | `g7-5-a3-g5-cbor-profile.log` |
| `v29/tests/test_g5_executor_registry.py` | 0 | 155 | `g7-5-a3-g5-executor-registry-rerun.log` |
| `v29/tests/test_g5_executor_role_audit.py` | 0 | **114；repin 通过** | `g7-5-a3-g5-executor-role-audit.log` |
| `v29/tests/test_g5_executor_trust_chain.py` | 0 | 133 | `g7-5-a3-g5-executor-trust-chain-rerun.log` |
| `v29/tests/test_g5_executor_budget.py` | 0 | 264 | `g7-5-a3-g5-executor-budget.log` |
| `v29/tests/test_g5_executor_firewall.py` | 0 | 221 | `g7-5-a3-g5-executor-firewall-rerun.log` |
| `v29/tests/test_wasm_executor.py --live` | 0 | 221 + 264 | `g7-5-a3-g5-wasm-executor.log` |
| `v29/tests/test_g5_g3_g4_integration.py` | 0 | 276 | `g7-5-a3-g5-g3-g4-integration.log` |
| `v29/tests/test_g5_packaging_staging.py --fresh-target` | 0 | 56 | `g7-5-a3-g5-packaging-staging-fresh.log` |

Resolver 已用 registry-equivalent 路径完成真实 clean rebuild（122 checks，binary digest 不变）；
当前 native 另完成 offline release build 和 packaging fresh-target build。

## 5. G6 / Harness 回归

| argv | exit | cases | 日志（/tmp） |
|---|---:|---:|---|
| `v29/tests/test_multilang.py` | 0 | 2108 | `g7-5-g6-multilang.log` |
| `v29/tests/test_multilang_live.py` | 0 | 456 | `g7-5-g6-multilang-live-rerun2.log` |
| `v29/tests/test_harness_lifecycle.py` | 0 | 138 | `g7-5-harness-lifecycle.log` |
| `v29/tests/test_harness_dispatch_live.py` | 0 | 18/0/0 | `g7-5-harness-dispatch-live.log` |
| `v29/tests/test_harness_runtime_composition.py` | 0 | 16 | `g7-5-harness-runtime-composition.log` |
| `v29/tests/test_harness_runtime_identity.py` | 0 | 29 | `g7-5-harness-runtime-identity.log` |
| `v29/tests/test_harness_runtime_decision.py` | 0 | 8 | `g7-5-harness-runtime-decision.log` |
| `v29/tests/test_harness_runtime_worker.py` | 0 | 24 | `g7-5-harness-runtime-worker.log` |
| `v29/tests/test_harness_runtime_smoke_live.py` | 0 | 22 | `g7-5-harness-runtime-smoke-live.log` |
| `v29/tests/test_harness_attempts.py` | 0 | 306 | `g7-5-harness-attempts.log` |
| `v29/tests/test_harness_attempts_live.py` | 0 | 127 | `g7-5-harness-attempts-live.log` |

G6 live 是 C17/Rust/MoonBit **core**；host vectors 未计入 golden 分母，offline CLI 未替代 live 52。

## 6. G7、core-host differential 与 contracts

| argv | exit | cases / not_run | 日志（/tmp） |
|---|---:|---|---|
| `v29/tests/test_reentry.py` | 0 | 169 / 0 | `g7-5-reentry.log` |
| `v29/tests/test_g7_capability.py` | 0 | 246 / 0 | `g7-5-capability.log` |
| `v29/tests/test_g7_query.py` | 0 | 632 / 0 | `g7-5-query.log` |
| `v29/tests/test_g7_host_admission.py` | 0 | live cleanup=pass | `g7-5-host-admission.log` |
| `v29/tests/test_g7_registry.py` | 0 | 341 / live | `g7-5-registry-round1-g7-registry.log` |
| `v29/tests/test_g7_core_host_differential.py` | 0 | 145 components；290 comparisons；0 mismatch | `g7-5-core-host-differential.log` |
| `v29/tests/test_g7_integrated.py` | 0 | **121 / 0** | `g7-5-integrated-final.log` |
| `v29/tests/test_host_import.py` | 0 | **168 / 0** | `g7-5-host-import-invariant-final.log` |
| `G7_EVIDENCE_ROOT=/tmp/g7-5-detached-bundle python v29/tests/test_g7_evidence.py` | 0 | **1030 / 0；46+1** | `g7-5-evidence-strengthened-final.log` |
| `v29/tests/test_g5_registry.py` | 0 | 153 | `g7-5-registry-round1-g5-registry.log` |
| `v29/tests/test_harness_registry.py` | 0 | 250 | `g7-5-registry-round1-harness-registry.log` |

## 7. 两轮 registry accept

每轮依次执行：

```bash
python -m v29.migrations accept --profile g5
python -m v29.migrations accept --profile g8s
python -m v29.migrations accept --profile g5h
python -m v29.migrations accept --profile g7
```

两轮 8 个命令全部 exit 0、cleanup=pass。g5/g8s/g5h 保持历史精确 applied set；
g7 为 `1,2,3,4,5,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21,22,23,24,25,26,27,28`；
g5h/g7 输出 probe=29。日志：`/tmp/g7-5-registry-round{1,2}-accept-{g5,g8s,g5h,g7}.log`。

## 8. Final manifest 与静态校验

`g7-manifest.json`：`task=G7-5`、`base_commit=df1b811e`、30 个不重复 IDs、
`vector_files=5`、51 个逐文件 SHA-256、46 条普通 execution records + 1 个 detached host-import receipt、`not_run=[]`。
`candidate_input_digest` 绑定实际输入；两个生成索引自身排除，manifest 不自哈希。
`g7-final.json` 明确分离 integrated、A3/G5、G6/Harness、registry 和 differential 结果。

最终 artifact 的实际 SHA-256 只保存在 detached `/tmp/g7-5-final-artifact-sha256.log`，不写入本文件，
以免本文件与纳入 candidate inputs 的生成索引形成哈希循环。

普通 `test_host_import.py`：**168 checks / not_run=0 / exit 0**，日志
`/tmp/g7-5-host-import-ordinary.log`。测试完成后，`test_g7_evidence.py --capture-host-import`
外部生成 `receipts/host-import.json`，不计入普通 records，也不由 host-import 自指生成。
独立 validator：**1030 checks / not_run=0，46 records + 1 detached receipt，10/10 mutations rejected**，日志
`/tmp/g7-5-evidence-strengthened-final.log`；缺 root 实测 **NOT_RUN / exit 2**，日志
`/tmp/g7-5-evidence-missing-root-final.log`。非 Git 环境同样 NOT_RUN/2（无 traceback），日志
`/tmp/g7-5-evidence-non-git.log`；重复 capture 拒绝覆盖，原 receipt/log 哈希不变。
普通 records 强制 exit=0/not_run=0，host admission cleanup=pass、dispatch fail/blocked=0、
native/differential 与 record 全字段一致且 mismatches=0；十组内存变异全部拒绝。
artifact 哈希日志为 `/tmp/g7-5-final-artifact-sha256.log`。

## 9. 环境失败与最终通过的关系

早期 not_run/失败全部保留日志，没有改写成通过：缺 fixture、offline cache 缺包、
initdb/ENOSPC、WP3 staging mismatch、MoonBit/core fixture 缺失、capability 专用 fixture 缺失、
packaging/target symlink。恢复输入、清理 disposable 中间物或改用测试自带 fresh-target 后，
最终矩阵只引用上列绿色日志。详见 `v29-g7-deviation-ledger.md`。

## 10. 未覆盖与交接给独立 Review 的事项

- production activation、G7-X external continuation/obligation/claim/boundary：未执行；
- 原子 G5H T1/T2 host composition、通用非 UUID principal/install 自动适配：未交付；
- MoonBit/JS/TS host、原始 G6 A JS/TS：未交付；
- full G2 Integrated、H1–H4 exit、A1/A2/B7 其他独立轨道：未改写；
- 独立 final Review：GO（0 blocker / 0 major），仅针对同步 G7 qualification；
- commit/push：按 AGENTS.md 里程碑规则执行。

**交付结论：同步 G7 qualification 的 G7-5 candidate 证据已实跑齐全，integrated not_run=0；
请独立 reviewer 对上述写集、日志、fixture 边界和未覆盖范围作最终裁决。**
