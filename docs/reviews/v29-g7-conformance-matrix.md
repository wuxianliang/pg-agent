# V29 同步 G7 conformance matrix（G7-5 candidate，2026-12-30）

> **状态：同步 G7 qualification 证据与独立 final Review 均完成，GO；不是 production activation。**
> 基线为 main `df1b811ea5cc07f3551903165b314a137c26a651`，加上本文件所列未提交 G7-5 写集。
> `g7-manifest.json` 累计 30 个不重复 case ID；`case_count` 不是断言数。

## 1. 证据分账

| 类别 | 当前实测范围 | 结果 |
|---|---|---|
| live integrated | G2 T02 SessionAPI/SqlDriver + `RuntimeWorker.drive`、真实 host→host invoke、restricted query、zero-execution | `test_g7_integrated.py`: **121 checks / not_run=0 / exit 0** |
| live G7 | reentry、capability、query、host admission、registry | 169 / 246 / 632 / live cleanup=pass / 341，均 exit 0 |
| A3 native | 当前树 offline cargo metadata + release build，Wasmtime 52.0.1、parser-v2 0.264.0 | 2 个构建命令均 exit 0；dylib 11,027,040 B |
| G5/core | 计划 §13.1 的 17 个 gate | 全 exit 0；role_audit repin **114 checks** |
| G6/Harness | multilang、live 和 9 个受影响 Harness gate | multilang **2108**、live **456**；其余全 exit 0 |
| core/host differential | 两个 resolver mode，145 个 component | **290 comparisons / 0 mismatches** |
| registry | 两轮 `g5/g8s/g5h/g7` accept + 3 个 registry gate | 两轮全 exit 0、cleanup=pass；153 / 250 / 341 |
| final static/ABI | host contract、declaration、resolver 与 final manifest | 普通 `test_host_import.py`: **168 checks / not_run=0**；detached validator: **1030 / 0** |

46 条普通命令另有 `execution_records`，host-import 则由测试完成后外部 capture 的 1 个 detached receipt 证明。
`test_g7_evidence.py` 按 command ID 用固定 regex/JSON parser 从已哈希日志提取 checks/not_run/native versions/registry applied/probe/cleanup，
与 record/final/manifest 三方比对；不是 marker 子串。51 个输入文件绑定 detached `candidate_input_digest`（两个生成索引自身排除），
并校验 HEAD=df1b811e 与精确 7+1 写集（新增 validator 是第 8 个输入脚本）。缺 `G7_EVIDENCE_ROOT` 时 NOT_RUN/2。
普通 records 还强制执行 exit=0、not_run=0；host admission cleanup=pass、dispatch fail/blocked=0、
native/differential parsed facts 与 record 全字段一致且 mismatches=0。十组内存变异
（checks=0/not_run=4、cleanup=fail、dispatch fail=1、native version 漂移、components/mismatches 漂移）全部 MUTATION_REJECTED；
非 Git 返回 NOT_RUN/2，capture 失败不写证。
所有命令使用 `/Users/wxl/Projects/pg-agent/.venv/bin/python`（3.12.11），子进程 PATH 前置
`/Users/wxl/Projects/.repoprompt-worktrees/.v29-uvshim`。Cargo 全程 offline，使用 188 个目录源包。
真实 provider/network 未调用；所有数据库均为 disposable scratch PostgreSQL 18.4。

## 2. 计划 §11 全矩阵

| ID | 当前证据与结果 | lane / 主日志 |
|---|---|---|
| W01 | core 零 import 与 host world 分离；core legal control 在 host revoke 前后均成功 | live/static；`g7-5-host-import-invariant-final.log`、`g7-5-integrated-final.log` |
| W02 | host 1.1.0 精确 surface、resolver/declaration 负例 | static+live；`g7-5-host-import-invariant-final.log` |
| W03 | host 独立 admission/approval/build/attestation，approval 不复用 core | live；`g7-5-host-admission.log` |
| W04 | loader/admin 注册；普通角色 policy/query/table/public-entry 伪造均拒绝 | live；`g7-5-query.log`、`g7-5-integrated-final.log` |
| R01 | C17→Rust、Rust→C17 真 reentry，same backend，子结果驱动父输出 | live；`g7-5-reentry.log` |
| R02 | 每次 child fresh Store/Instance，distinct frame 与 child-entry probe | live；同上 |
| R03 | typed child error 局部回滚，父可成功，无伪 child 成功 receipt | live；同上 |
| R04 | 父失败/abort 无 orphan ok receipt | live；同上 |
| R05 | recoverable PG ERROR 经 C guard 成 typed error，backend 恢复 | live；同上 |
| R06 | statement_timeout/cancel 传播，后续健康检查通过 | live；同上 |
| C01 | principal/pin/effect/attempt/fence/backend 全绑定，伪造与跨身份全拒 | live；`g7-5-capability.log`、`g7-5-integrated-final.log` |
| C02 | 父子能力交集、resource/op/principal/released pin 拒绝 | live；`g7-5-capability.log` |
| C03 | host→host→core 有限预取与受控锁序 | live；同上 |
| C04 | depth/fuel/memory/table/input/output 与 target ceiling 交集 | live；同上 |
| C05 | 失败扣燃料不恢复，反复失败不能重置额度 | live；同上 |
| X01 | 外部目标 `external_target_requires_commit`，无 obligation/claim/boundary/外呼 | live；`g7-5-capability.log` |
| RC | READ COMMITTED 在 guest 前拒绝，无 frame | live；`g7-5-capability.log` |
| Q01 | 仅批准静态 SQL；任意/多语句/write CTE/DDL/DML/volatile/writer/role switch 全拒 | live；`g7-5-query.log` |
| Q02 | declared role + fixed search_path + RLS；独立 LOGIN、跨 principal 与零行对照 | live；同上 |
| Q03 | 父子两次 query 同 RR snapshot；并发提交只在后续 root 可见 | live；同上 |
| Q04 | row/byte/time hard cap，拒绝不截断，累计预算不重置 | live；同上 |
| Q05 | handle/params/result/snapshot/context digest 独立重算；错误与 rollback 归因准确 | live；同上及 `g7-5-integrated-final.log` |
| T01 | RC writer→G7 拒绝，18 business+5 host 表无 G7 差分；RR writer SQLSTATE 25000 | live；`g7-5-query.log` |
| T02 | 真实 G2 terminal run；first ready RR=25000、RC commit、published replay RR 例外、writer RR=25000 | live；同上 |
| G01 | missing/malformed policy、普通角色伪造、直接 SQL/native 旁路均零执行 | live；`g7-5-integrated-final.log` |
| G02 | qualification enable 在真实 worker run 上执行；缺证据/错候选/普通角色拒绝 | live；`g7-5-integrated-final.log`、`g7-5-capability.log` |
| G03 | native build/callback-set/version drift 后，先证明当前 policy 可执行，再 revoke；后续新 root 零执行 | live；`g7-5-integrated-final.log` |
| M01 | fresh/upgrade/no-op、hole 6、unknown probe 29、profile/ACL/cleanup | two accept rounds；`g7-5-registry-round{1,2}-*.log` |
| B01 | 当前 52/parser-v2 A3、G5/G6、core-host differential、contracts 全通过 | live+static+regression；§3–§5 |
| I01 | 真实 worker 组合：1 root + 1 nested host invoke + 2 query logs，随后 terminal_success | live；`g7-5-integrated-final.log` |

### I01 绑定明细

最终日志中的公开 fixture ID：run `b997a1ae-aa55-3847-22ea-67bfce365ae3`，effect
`6a9477a4-ec07-c61d-1822-5f072e47e870`，root `de104a94-5cec-4770-91b3-d8be5df5bbba`，
attempt=1、fence=1。两阶段 worker 首先 model→host（run/pin 保持 active），完成 policy 矩阵后恢复
final model。root 与 child 各有 1 条 query log；handle/params/result digest 独立重算，root context digest
按 `v29-g7-host-execution-context-v2` 独立重算。两 frame 同 backend、同 RR snapshot。

### 零执行统一判据

native refusal 要求显式整数 `entered=0`；missing/malformed/revoked policy 的 SQL preflight 无 `entered` 字段，
必须证明未进入 native，不能以缺省 0 冒充。随后在独立 committed observer 上比较：
全部 frame、depth>1 child frame、query log、outcome=ok receipt、`v29_exec.execution_records`、
`external_obligations`、`dispatch_boundaries` 计数。SQL 伪造/旁路另要求 SQLSTATE 42501。
未新增全局 guest-entry SQL ABI；native root 用显式 `entered=0`，SQL preflight 单独标记 `sql_preflight_no_native`。
唯一 open binding 另由 `run_stream_ensure` 接受，worker 的完整 tool outcome 与 canonical digest 逐字段核验。

## 3. A3 / G5 命令、退出码与计数

统一环境还包含 `CARGO_NET_OFFLINE=true`、`CLANG_NO_DEFAULT_CONFIG=1` 和 pinned `PGRX_PG_CONFIG_PATH`。
“最终日志”只列最终通过的调用；早期环境失败见 deviation ledger，不计入通过次数。

| # | argv（均省略统一 Python 前缀） | exit | cases / 结果 | 最终日志（/tmp） |
|---:|---|---:|---|---|
| 1 | `cargo +1.99.1 metadata --manifest-path v29/wasm/pgagent_wasm/Cargo.toml --locked --offline --format-version 1` | 0 | metadata JSON 保留 | `g7-5-a3-g5-cargo-metadata.log` |
| 2 | `cargo +1.99.1 build … --release --offline --locked --no-default-features --features pg18` | 0 | current native 52 build；sha256 `9a2ba5e4…` | `g7-5-a3-g5-cargo-build.log` |
| 3 | `python v29/tests/test_contracts.py` | 0 | 400 | `g7-5-a3-g5-contracts.log` |
| 4 | `python v29/tests/test_g5_expected_contract.py` | 0 | 20 | `g7-5-a3-g5-expected-contract.log` |
| 5 | `python v29/tests/test_g5_resolver_pin.py` | 0 | 122；clean rebuild resolver `b9cb58e0…` | `g7-5-a3-resolver-clean-rebuild.log` |
| 6 | `python v29/tests/test_g5_registry.py` | 0 | 153 | `g7-5-a3-g5-g5-registry.log` |
| 7 | `python v29/tests/test_g5_admission.py --live` | 0 | 355 | `g7-5-a3-g5-admission.log` |
| 8 | `python v29/tests/test_g5_role_audit.py --live` | 0 | 542 | `g7-5-a3-g5-role-audit.log` |
| 9 | `python v29/tests/test_g5_approval.py --live` | 0 | 74 | `g7-5-a3-g5-approval.log` |
| 10 | `python v29/tests/test_g5_trust_chain_matrix.py --live` | 0 | 92 | `g7-5-a3-g5-trust-chain-matrix.log` |
| 11 | `python v29/tests/test_g5_cbor_profile.py` | 0 | 6814；10 Rust unit tests | `g7-5-a3-g5-cbor-profile.log` |
| 12 | `python v29/tests/test_g5_executor_registry.py` | 0 | 155；两轮 fresh/upgrade/negative | `g7-5-a3-g5-executor-registry-rerun.log` |
| 13 | `python v29/tests/test_g5_executor_role_audit.py` | 0 | **114，repin 通过** | `g7-5-a3-g5-executor-role-audit.log` |
| 14 | `python v29/tests/test_g5_executor_trust_chain.py` | 0 | 133 | `g7-5-a3-g5-executor-trust-chain-rerun.log` |
| 15 | `python v29/tests/test_g5_executor_budget.py` | 0 | 264 | `g7-5-a3-g5-executor-budget.log` |
| 16 | `python v29/tests/test_g5_executor_firewall.py` | 0 | 221 | `g7-5-a3-g5-executor-firewall-rerun.log` |
| 17 | `python v29/tests/test_wasm_executor.py --live` | 0 | firewall 221 + budget 264 | `g7-5-a3-g5-wasm-executor.log` |
| 18 | `python v29/tests/test_g5_g3_g4_integration.py` | 0 | 276 | `g7-5-a3-g5-g3-g4-integration.log` |
| 19 | `python v29/tests/test_g5_packaging_staging.py --fresh-target` | 0 | 56；shared prefix paths=0 | `g7-5-a3-g5-packaging-staging-fresh.log` |

## 4. G6 / Harness 命令与计数

| argv | exit | cases / 结果 | 日志（/tmp） |
|---|---:|---|---|
| `python v29/tests/test_multilang.py` | 0 | 2108；C17/Rust/MoonBit core two-round identical | `g7-5-g6-multilang.log` |
| `python v29/tests/test_multilang_live.py` | 0 | 456；3 languages | `g7-5-g6-multilang-live-rerun2.log` |
| `python v29/tests/test_harness_lifecycle.py` | 0 | 138 | `g7-5-harness-lifecycle.log` |
| `python v29/tests/test_harness_dispatch_live.py` | 0 | pass=18 fail=0 blocked=0 | `g7-5-harness-dispatch-live.log` |
| `python v29/tests/test_harness_runtime_composition.py` | 0 | 16 | `g7-5-harness-runtime-composition.log` |
| `python v29/tests/test_harness_runtime_identity.py` | 0 | 29 | `g7-5-harness-runtime-identity.log` |
| `python v29/tests/test_harness_runtime_decision.py` | 0 | 8 | `g7-5-harness-runtime-decision.log` |
| `python v29/tests/test_harness_runtime_worker.py` | 0 | 24 | `g7-5-harness-runtime-worker.log` |
| `python v29/tests/test_harness_runtime_smoke_live.py` | 0 | 22 | `g7-5-harness-runtime-smoke-live.log` |
| `python v29/tests/test_harness_attempts.py` | 0 | 306 | `g7-5-harness-attempts.log` |
| `python v29/tests/test_harness_attempts_live.py` | 0 | 127 | `g7-5-harness-attempts-live.log` |

G6 B 只声明 C17/Rust/MoonBit **core**。MoonBit host、JS/TS、原始 G6 A scope 未交付、未计入完成。

## 5. G7 与 registry 最终命令

| argv | exit | cases / 结果 | 日志（/tmp） |
|---|---:|---|---|
| `python v29/tests/test_reentry.py` | 0 | 169 / not_run=0 | `g7-5-reentry.log` |
| `python v29/tests/test_g7_capability.py` | 0 | 246 / not_run=0 | `g7-5-capability.log` |
| `python v29/tests/test_g7_query.py` | 0 | 632 / not_run=0 | `g7-5-query.log` |
| `python v29/tests/test_g7_host_admission.py` | 0 | live cleanup=pass | `g7-5-host-admission.log` |
| `python v29/tests/test_g7_registry.py` | 0 | 341 / live=true | `g7-5-registry-round1-g7-registry.log` |
| `python v29/tests/test_g7_core_host_differential.py` | 0 | 145 / 290 / 0 mismatch | `g7-5-core-host-differential.log` |
| `python v29/tests/test_g7_integrated.py` | 0 | **121 / not_run=0** | `g7-5-integrated-final.log` |
| `python v29/tests/test_host_import.py` | 0 | **168 / not_run=0** | `g7-5-host-import-invariant-final.log` |
| `G7_EVIDENCE_ROOT=/tmp/g7-5-detached-bundle python v29/tests/test_g7_evidence.py` | 0 | **1030 / not_run=0；46+1** | `g7-5-evidence-strengthened-final.log` |
| `python v29/tests/test_g5_registry.py` | 0 | 153 | `g7-5-registry-round1-g5-registry.log` |
| `python v29/tests/test_harness_registry.py` | 0 | 250 | `g7-5-registry-round1-harness-registry.log` |

两轮 accept 均为：g5 applied `1,2,3,4,5,7,8,9,10,11,12,13,14,15,16,25`；
g8s 再加 17；g5h 为 `1–5,7–25`；g7 为 `1–5,7–28`。g5h/g7 输出 probe=29，
四个 profile 每轮均 `cleanup=pass`。日志分别为 `g7-5-registry-round{1,2}-accept-{g5,g8s,g5h,g7}.log`。

## 6. 非覆盖与结论边界

- production activation、G7-X external continuation/obligation/claim/boundary 未执行。
- 本矩阵证明 G2 `RuntimeWorker.drive` 组合，不证明原子 G5H T1/T2 host composition。
- 通用非 UUID principal 映射未交付；集成使用 qualification UUID alias，详见 deviation ledger。
- MoonBit/JS/TS host 与原始 G6 A JS/TS 范围未完成；G6 B core 结果不得扩写。
- 独立 final Review GO；本文件是证据索引，不替代该独立结论。
