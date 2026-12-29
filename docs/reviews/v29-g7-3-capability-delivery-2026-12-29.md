# V29 G7-3 capability / invoke 交付记录（2026-12-30）

## 1. 范围与最终状态

本切片基于 G7-2 提交 `95678b93`，实现同步 G7 的 capability 签发、父子交集、真实 host→host→core、嵌套预算与执行身份绑定。当前是 main 上尚未提交的 G7-3 candidate，不是 G7-4/G7-5 或生产激活。

最终实测：

- **`test_g7_capability.py`: 246 checks, `not_run=0`, exit 0**，日志 `/tmp/g7-3-plan-capability-r3.log`；
- **`test_reentry.py`: 169 checks, `not_run=0`, exit 0**，G7-2 R01–R06 未回退；
- **`test_host_import.py`: 139 checks, `not_run=0`, exit 0**；
- registry=341、trust_chain=133、budget=264、firewall=219、role_audit=542、admission=355、expected_contract=20、resolver_pin=119、contracts=400、catalog=13；四个 migration accepts 均通过；
- G6 multilang=2108、live=456 保持通过。综合回归日志 `/tmp/g7-3-plan-final-regression.log`。

独立 native Review 首轮为 **NO-GO**，指出权限交集、执行身份、累计 fuel、硬限制 terminal 和空 seed fallback 五个 blocker，以及 byte cap、目标固定和验收标签问题。这些阻断项已修复并重跑；最终独立 Review 结果另记于本轮 review 记录，不由本文自行宣称 GO。

## 2. Review 阻断项修复

### 2.1 权限交集与 handle

`P/src/capability.rs` 的 `Grant` 绑定：

- op、canonical resource、principal_scope；
- registration id/version/digest、registration expiry；
- registration 解析出的 admitted target；
- root `ExecutionIdentity`：principal_id、backend_pid、run/effect/attempt/fence、fiber/episode/epoch、pin、approval、attestation、contract/descriptor digest。

`intersect` 只保留同一 `(op, resource, principal_scope)` 的 grants，并消费当前 admitting grant。Sibling operation 不再下传，旧测试中借 `__budget_probe` sibling op 进入 child 的用例已改成同 `chain` op 的真实嵌套执行。多 registration 重进同一 artifact 仍可能发生，但每层 frame depth 硬限且 handle 集严格缩小，不构成 depth 绕过；没有以全局 frame 计数冒充 host depth。

伪造 handle/op、跨 principal、resource 不符、过期/external target 均 terminal。硬 `child_call_cap_exceeded`、child trap、boundary failure、nested `must_finish` 都不能被 guest 忽略后返回 root Ok。

### 2.2 执行身份与受控 reader

`P/src/trust_chain.rs` 新增 `ExecutionIdentity`；root envelope 必须携带 principal/run/effect/attempt/fence/backend/fiber/episode/epoch/pin/approval/attestation/contract/descriptor 等身份字段。

新增 `pgagent_wasm.host_execution_identity_get(bytea)`：

- `SECURITY DEFINER`，owner=`v29_cordis_executor`；
- 只给 `v29_wasm_extension_owner` EXECUTE，不给 native 私有表权限；
- 重读 `session_bindings` 与 `effects`，验证 principal/run/effect/attempt/fence/fiber/episode/epoch、`request_actor=session_user` 和当前 `pg_backend_pid()`；
- 用既有 `harness_identity_get` 重读 pin→contribution→install→build binding，验证 released pin、build/approval/attestation/admission/contract/descriptor；
- 用 Cordis 自有 UUIDv5-URL helper 校验 `attempt_id`，不扩大 `pgagent_wasm.uuid5_url` 权限；
- 返回封闭 `identity_mismatch`、`attempt_mismatch` 或 `pin_identity_mismatch`。

测试创建真实 requests/runs/session_bindings/effects/contributions/pins/installs，provider 与 consumer fiber 分离且保持单根无环图。负例逐一篡改 run/effect/attempt/fence/backend/pin/approval/attestation/descriptor，均零 guest/frame；另一个 backend 重放、released pin、缺失 policy 和 revoke 后 backend reuse 也均拒绝。

`prepare_child` 不再用任意 logical artifact 的 `ORDER BY build_id LIMIT 1`，而由 registration approval 固定 build。wrapper 使用统一 checked encoder，序列化总长度受 Level input cap；typed guest error 和成功输出都受 output cap。

### 2.3 累计 fuel 与硬预算

`Shared` 维护执行树总账：

- 每层 Store 在 callback 边界按自己的 `fuel_limit` 结算已耗增量；
- callback 返回时把父 Store 的 fuel 同步为 `min(Shared剩余, 本Level剩余)`，baseline 区分真实消耗与人工收缩，防止父 guest 恢复后继续超额执行或放大目标 ceiling；
- child 返回时只结算 baseline→最终 Store 的未计尾段，interrupt/instantiation/export 路径也统一结算，避免 nested host/grandchild 双重扣费或漏计；Frame 同时记录 descendant 子树消耗，ancestor ceiling 随子树收缩；
- terminal 检查前先结算，linker 只能保持或降低当前 Store fuel；连续 16 次忽略 forged-handle 错误的 guest 在低预算下最终 `fuel_exhausted`；`plan_child` 同时与父 frame 剩余子树额度取 min，中间 host ceiling 的嵌套准入反例通过；
- 成功、trap、PG error 和 rollback child 都不返还预算；
- root executor 最后结算 root Store，receipt 使用全树总消耗；
- 超额部分转为 `fuel_exhausted`，receipt 不会出现 `fuel_consumed > fuel_limit`。

C04 不再使用合成固定 fuel 计数，而验证 callback 前已扣费；C05 验证池耗尽后仍不返还且是 terminal failure。`host_runtime_manifest.target_budgets` 提供 policy 绑定的目标 ceiling，独立 artifact 的 1 字节输入上限实测为 `child_input_too_large`。

### 2.4 seed 与错误关闭

`level_seed` 改为 `Result`：空值、PgError、Driver、Interrupt 都显式失败，不再退回可预测的空 seed。pre-guest ERROR 仍在 root begin 前执行；G7-2 的 C guard、receipt 边界、Driver/typed-error terminal 和 bounded arena 保持。

## 3. 主要实现文件

- `P/src/capability.rs`：权威 Grant、handle、严格交集、per-call authorize；
- `P/src/reentry.rs`：Shared/Frame/Level、nested host linker、fresh Store/Instance、frame parent/depth、累计 fuel、terminal failure；
- `P/src/trust_chain.rs`：ExecutionIdentity、host/core target 分类、registration approval 固定 build；
- `P/src/host_import.rs`：closed root envelope、身份 reader 调用、seed Result、checked wrapper、policy/build digest；
- `P/src/executor.rs`：root Store 结算与全树 fuel receipt；
- `P/sql/schema_v7_host_identity.sql`：additive step-28 `host_execution_identity_get` 及最小 ACL；step-27 原样保留；
- `v29/migrations.py`、`v29/wasm/pgagent_wasm/migrations.py`：注册 step-28 与 guard，G7 probe 推到 29；
- `P/host_runtime_manifest.json`：op/resource/principal 交集、身份权威与 digest pin；
- `T/test_reentry.py`：真实身份 fixture 与既有 R01–R06；
- `T/test_g7_capability.py`、`W/vectors/g7-capability.json`：host→host、预算、身份、G02/G03、released-pin 负例。

其中 `P=v29/wasm/pgagent_wasm`，`W=v29/wasm`，`T=v29/tests`。

## 4. 验证环境

使用 PostgreSQL 18.4 disposable scratch cluster、当前 main native、C17/Rust host/core artifacts、A3 现有离线 vendor 与 pinned resolver。没有真实 provider/network 调用，没有启用 production。

`V29_G5_RESOLVER` 使用 main 的 gate-build `v29-dig-surface-resolver`，SHA-256 `b9cb58e0…`，与 manifest pin 一致。native build identity 继续由 `build.rs` 对 Cargo/source/C shim/host manifests/contracts 生成；本轮 manifest 变更后重新构建并重绑。

最终回归 `/tmp/g7-3-final-hardcap-regression.log` 中早期 registry probe 断言 RED 不记 PASS；`test_g7_registry=341`、registry retests 与最后三项修正后的结果 supersede 它们。host-import 的最终结果为 139/0/exit 0，其他所列命令均 exit 0。accept 另有独立 step-27→28 upgrade：先应用至 27，再只新增 28，检查 reader owner/EXECUTE/PUBLIC 和 replay。

## 5. 未声明范围

- G7-4 query registration、RLS、RR snapshot、query log；
- G7-X 外部 dispatch、ExternalObligation、claim、continuation；
- production activation；
- MoonBit/JS/TS host world；
- A3 正式 clean native re-qualification 与 G7-5 集成关闭；
- 不因 221/169 的 live gate 结果就宣称 G7-3 独立 Review 已通过。
