# v26-W2 制品信任链与最小执行纵切 — deviation ledger

日期：2026-12-05 · 状态：**W2 spike gate 实测通过；偏差与未关闭生产语义已登记** · 性质：spike 台账，不是生产批准

权威计划：`docs/plans/v26-w2-trust-chain-plan-2026-12-05.md`。正式 evidence run：`w2-20261205T030153Z-27505x711000`；命令 `uv run --frozen python v26/w2/run_checks.py`；实测 `RESULT PASS`、exit code `0`、四态汇总 `pass=66, fail=0, not-applicable=0, missing=0`。本台账只登记事实，不把 spike pass 扩写为生产证明。

## 偏差与缺口登记

| id | 项 | 状态 | 影响 | 处置 / evidence |
|---|---|---|---|---|
| DEV-W2-1 | 本次 Orchestrate 物理目录按 owner 指令使用 `sql+fixtures/pgrx/components+harness`，对应计划的逻辑 lane `catalog/executor/probes` | RECORDED_PROCESS | 不改变 case/证据语义；路径引用已明确映射 | `v26/w2/README.md` §1 |
| DEV-W2-2 | `artifact_digest` 派生公式、descriptor canonicalization / closed schema binding 的生产语义 | OPEN_PRODUCTION_MISSING | W2 使用 `catalog-coordinates.json` 中唯一、明确的 fixture digest；未关闭生产派生/canonicalization 命题 | W3/设计阶段处理；不得引用本次 green 为证明 |
| DEV-W2-3 | 多 approval 选择规则、approval 状态机、`build_policy_digest` 生产语义 | OPEN_PRODUCTION_MISSING | fixture 只有一个 active approval/attestation，消除选择歧义；不代表生产 policy | W3/设计阶段处理 |
| DEV-W2-4 | 生产 canonical `engine_fingerprint` 与 `compiler_options_digest` 输入全集 | OPEN_PRODUCTION_MISSING | W2 使用 `v26/w2/pgrx/runtime-manifest.json` 的 spike-local 坐标，成功验证 mismatch fail-closed；不证明生产 canonical 输入全集 | runtime manifest SHA-256 `4dd0a2368e5853741f72e70a10d75e0a16149eea9e2e5a8f55d9880ba2d5c5ea`；W2-03A/B pass |
| DEV-W2-5 | 生产 external `source_ref/cwasm_ref` resolver、不可变性、访问控制、GC | OPEN_PRODUCTION_MISSING | 本次 external refs 是 run-private scratch fixture，覆盖 digest mismatch；不证明生产引用生命周期/权限/GC | W2-01B/W2-02B pass；README §2.3 |
| DEV-W2-6 | 生产角色/GRANT/RLS 与 `execute_step` 直调权限边界 | OPEN_PRODUCTION_MISSING | scratch harness 以本地 trust role 执行；只观测 loader/runtime 行为，不关闭权限命题 | W3/安全设计处理 |
| DEV-W2-7 | handle 在 zero-import component 中的真实可暴露形状 | RESOLVED_SPIKE_ONLY | component 内部资源 probe 可构造；W2-04D control 对 handle 检出继承 | positive component SHA-256 `aa460cb246576821a21dc3634f01600484494399d89ca71af20bd476d1badf34`；W2-04D `comparisons.handle=true` |
| DEV-W2-8 | production envelope/output_hash vectors（C6 义务） | OPEN_PRODUCTION_MISSING | W2 只执行固定 fixture 的 canonical-CBOR spot check，不覆盖生产 vectors/schema matrix | W2-POS-01 `output_commitment_spot_check=pass`；生产义务移交后续 |
| DEV-W2-9 | 取消、statement timeout、FATAL、nested/reentry、threaded worker fibers | OUT_OF_SCOPE_OPEN | 本次没有构造这些故障窗口；不得外推 | W3 显式设计/测试 |
| DEV-W2-10 | 用户要求本次不提交、不推送 | RECORDED_PROCESS | evidence hash 不是 commit-level immutable freeze | 本会话遵守；未 commit、未 push |
| DEV-W2-11 | wasmtime 44 component `Instance` 是 Store-owned 轻量句柄，无独立 deallocation API | RECORDED_LIMIT | W2 采用每 Store 至多一个 instance 的 spike-local teardown 映射；不是独立 instance deallocation API 证明 | evidence lifecycle 顺序：`instance_drop_begin → store_drop_begin → instance_drop_end → store_drop_end`；W2-POS-01/W2-04A/B/C pass |
| DEV-W2-12 | W2 receipt `input_hash` 使用显式 spike-local canonical-CBOR preimage；生产跨 attempt idempotency 输入全集未关闭 | RECORDED_SPIKE_LIMIT / OPEN_PRODUCTION_MISSING | 当前 preimage 只绑定 operation/artifact/ABI/input bytes/显式空 target 绑定；不是生产幂等身份 | 协调者独立重算 W2-POS-01 input_hash `36eabe2875974719091f0eaee212c3143b73db890bf83bce4cdccabea6ad0ba9` 与 result/receipt 一致 |
| DEV-W2-13 | external test-ref resolver 的 run-private root、nofollow/regular-file 检查是 scratch 防误用边界，不是生产外部引用安全模型 | RECORDED_LIMIT | 能防本次 fixture 的常见路径误用，但无生产 immutable/object-store/permission/GC 语义 | harness 每 run 复制 external tree 并设置 `W2_FIXTURE_ROOT`；W2-01B/W2-02B pass |
| DEV-W2-14 | W2 zero-import 探针只覆盖 component 内部 memory/global/table/handle；不覆盖 host-import capability、resource transfer、host handle 或跨 component instance handle | OPEN_PRODUCTION_MISSING | W2 freshness 结论严格限于 zero-import spike probe | W3 若开放 import/capability 必须重做 handle/resource 语义 |
| DEV-W2-15 | typed-error output/envelope 分支、fuel exhaustion 与 OOM 等失败路径未构成 production vectors | OPEN_PRODUCTION_MISSING | 本次 positive/rejection 主要验证 pre-guest fail-closed 与成功 output commitment；未穷尽所有 runtime failure classes | W3/后续矩阵 |

## 首轮否决 / 修复性重跑

有。正式 green 前经历了三轮真实红 gate，均保留 evidence，未被重写：

| run id | exit / result | cell counts | 根因摘要 | 修复后状态 |
|---|---|---|---|---|
| `w2-20261205T023944Z-63002x786000` | exit 1 / `RESULT FAIL` | pass 22 / fail 8 / missing 34 | harness 未设置 run-private `W2_FIXTURE_ROOT`，runtime cases 在 `artifact_source_verify` 被拒 | 已修；不作为最终结论 |
| `w2-20261205T024109Z-66824x118000` | exit 1 / `RESULT FAIL` | pass 27 / fail 5 / missing 32 | catalog build coordinates 与 runtime manifest 不一致，`build_coordinate_not_found` | Lane A 重新生成坐标；不作为最终结论 |
| `w2-20261205T024206Z-69744x724000` | exit 1 / `RESULT FAIL` | pass 46 / fail 11 / missing 7 | comparator teardown 顺序仍按旧模型、`guest_inherited_markers` 误把 `index` metadata 当继承、W2-02C runtime invocations 被 DDL 元数据覆盖、receipt 坐标别名未规范化 | 已修；最终重跑 green |

这些红 run 证明 harness 不是静态写绿；最终结论只以 `w2-20261205T030153Z-27505x711000` 为准。

## 环境限制

实测环境：macOS arm64 本机、PostgreSQL 18.4 scratch copy（复制自 pgembed，不写原安装目录）、Rust/cargo `1.96.0`、pgrx/cargo-pgrx `0.19.1`、wasmtime crate `44.0.0`、wasm-tools `1.263.0`、Python/uv frozen locked environment、cargo offline/vendored dependencies。不得外推到其他平台、编译器、wasmtime 版本或生产 PostgreSQL 配置。

## 未关闭事项（交接 W3）

1. 生产 artifact digest/descriptor canonicalization 与 closed schema binding。
2. 多 approval 选择、approval 状态机、生产 policy digest。
3. 生产 canonical fingerprint/compiler input 全集与跨版本 cache invalidation 语义。
4. 生产 external-ref resolver、不可变性、访问控制、GC。
5. 生产角色/GRANT/RLS 与直调权限边界。
6. typed-error/envelope vectors、fuel/OOM/cancel/timeout/FATAL/reentry/threaded fibers。
7. host import/capability/resource transfer/host handle 的生命周期与 freshness。
8. 独立 instance deallocation API 若未来 wasmtime 提供，需要重新证明；当前只有 store-owned teardown 映射。

## 边界文本

本台账只支持 W2/P1 在指定 spike 版本、夹具、角色、调度及故障窗口下的偏差记录；不授权生产实现或启用、Q2 的 C1 实现批准、组合面生产验收、合同升版、范围扩张或停止条件豁免。66/66 pass 是 spike gate 结果，不是生产安全性、生产指纹、生产 external-ref、生产权限或生产 commitment vectors 的证明。
