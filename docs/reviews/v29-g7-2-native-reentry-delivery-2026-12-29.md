# V29 G7-2 native reentry / firewall 交付记录（2026-12-29）

## 1. 范围与结论

本切片在 G7-1 (`e94586c2`) 之上实现同一 backend 的真实 native reentry 和 PostgreSQL callback firewall。
它不是 capability/query 验收，不启用 production，也不声明 G7-X external continuation。

已实测：

- C17 host caller → Rust core callee；
- Rust host caller → C17 core callee；
- fresh child Store/Instance、root/child frame、同 backend PID、child 输出驱动 parent 输出；
- typed child error 回滚子事务后作为 parent 数据返回，且无 child success receipt；
- parent output-budget failure 无 orphan `outcome='ok'` receipt；
- recoverable PG ERROR 转为 `pg_callback_error:22012` typed value；
- statement_timeout/cancel 传播到最外层，随后同 backend `SELECT 1` 成功。

**`test_reentry.py`: 169 checks, `not_run=0`, exit 0。**

## 2. 新增 additive migration 27

A6 §5.3 要求 host admission/approval 与 core 隔离。G7-1 的 step 26 没有扩展 G5 core-only
admission CHECK，因此 G7-2 新增 `0027_wasm_host_admission`，不修改已验收的 step 14/25/26 字节：

- `sql/schema_v6_host_admission.sql` 接受精确 pair：
  `v29-wasm-host-admission-profile-v1 ↔ pgagent:fiber-host@1.1.0#fiber`；core pair 保持原样。
- `classify_declaration` 的 host 分支精确要求 imports/capabilities `["invoke","query"]`、exports `["step"]`。
- 新增 host 独立 `host_admission_context_digest` 与 `host_section_digest` 域；`artifact_admit`、
  `admission_binding`、rejection 按 profile 选择 core/host 域。
- admission/rejection/approval 的 profile/context CHECK 同时接受旧 core 与 host，且不放宽未知组合。
- 迁移器登记 step-27 替换函数排除集与专用 guard；ledger 不放宽 `object_without_marker`。
- G7 版本集为 G5H + `{26,27}`；所有 unknown probe 从 27 前进到 28，g5/g8s/g5h 的历史版本集不变。

专项 `test_g7_host_admission.py` 实际执行 host contract 注册、host artifact admission、approval、
attestation、`artifact_admission_verify`、`wasm_artifact_approval_require` 与 core/host 交叉拒绝，exit 0，
`cleanup=pass`。记录：`/tmp/g7-host-admission-final.log`。

## 3. Native 实现

### 3.1 Host linker 与 execution tree

- `src/host_import.rs`：native `_execute_host_step_native`，重读 qualification policy、RR/backend_pid、
  host runtime/resolver identity；预解析 callback targets；选择空 linker 或精确 host linker。
- `src/reentry.rs`：`Tree` 预签发 handle；每个 child 新建 Store/Instance，在 guard-owned internal
  subtransaction 中执行；父/子 frame 由 `step_execution_links` 记录。
- `step_input` 使用带长度和二进制 capability entry 的 `v29-g7-host-step-input-v1` wrapper，
  不再把未分隔的 request/capability 字节直接拼接。
- typed guest error 保留错误 payload、回滚 child 后作为 parent 数据；trap/cancel 仍失败。
- `src/trust_chain.rs` 按 profile 选择 `canonical_payload` 或 `canonical_payload_host`，不混用 surface domain。
- `verify_policy` 从嵌入 manifest 重算 runtime digest，并将 policy 的 `callback_set_digest` 与实际
  registration digest 集比较；callback set 不匹配时拒绝。host 路径同样执行 pre-guest probe，
  `host_step_child_calls` 与 `host_depth` 分开计数。
- root 业务子事务在 `Tree::open` 前建立，只有最终成功才 release；parent failure 回滚整棵 frame tree。
  mandatory frame 只接受 `Outcome::Ok`，begin/release/rollback 保留 Outcome/interrupt，重复 frame id
  故障注入也 fail closed。`native_build_digest` 由 `build.rs` 对 Cargo/source/C shim/host manifests/contracts
  生成编译期 build identity，不依赖 dylib 当前路径或替换后的文件；Cargo/source/C shim/host manifests/contracts
  均有 rerun-if-changed，mismatched-build 负例通过。Base64 只允许合法末尾 padding 与 trailing bits。
  outcome receipt 在 root release/rollback 后发布，R04 保留恰好一个失败诊断。
- R02 每个 root 连续两次 child，验证两个不同 child frame；R05/R06 的 `__guard_depth` 只保留 active
  root=1，R06 callback-entry frame 回滚。R02 另有实际 `CHILD_ENTRIES=4`，R03 有 business-write
  rollback probe，R04 同时检查无 orphan ok receipt、无残留 frame 和边界外恰好一个失败诊断。
  pre-guest ERROR 在 root begin 前触发，backend 复用无残留 frame。C17/Rust `cabi_realloc`
  使用有界、对齐、旧数据复制的 1MiB arena，含非 8 字节连续 allocation、大输入和 child-trap
  adversarial guest 负例。

### 3.2 C guard

- `src/pg_guard.c` 独占 `PG_TRY/PG_CATCH`、internal subtransaction、SPI 清理、MemoryContext/ResourceOwner 恢复。
- `src/pg_guard.rs` 仅做值返回桥接；不在 Rust/Wasmtime 中 `catch_unwind`，不让 PG longjmp 跨栈。
- qualification-only `__pg_error` / `__pg_cancel` callback seam 用于真实 firewall 矩阵；production 仍
  `production_activation_unavailable`，无 enable row 仍 `host_import_disabled`。
- `build.rs` 用 `cc` 编译 C shim；没有新的 executor、loader、authority 或 guest PG include path。

### 3.3 D-1 同步控制

`pgagent_wasm.control` 升级为 `default_version = '1.1.0'`；两份 successor SQL 的 native member 使用
`pgagent_wasm."_execute_host_step_native"` schema-qualified 声明、owner 和 `REVOKE ALL FROM PUBLIC`。
executor/parser/host manifests、step-26/27 frozen surface 与 `v29/migrations.py` pin 同步更新。
`_stage_g5_executor_extension` 在 package 存在时同时 stage 1.1.0 升级脚本；旧 G5 package 行为不变。

## 4. 实测证据

| 命令 | exit | 结果/日志 |
|---|---:|---|
| `uv run --frozen python v29/tests/test_reentry.py` | 0 | **169 checks / not_run=0**，R01–R06 全过；`/tmp/g7-reentry-final-r15.log` |
| `uv run --frozen python v29/tests/test_g7_host_admission.py` | 0 | host admission/approval + cleanup；`/tmp/g7-host-admission-final.log` |
| `uv run --frozen python v29/tests/test_g7_registry.py` | 0 | 339 cases, live=true；`/tmp/g7-2-final-regression-r2.log` |
| `uv run --frozen python v29/tests/test_host_import.py` | 0 | 134 checks / not_run=0，26 个 vector 文件 digest |
| `uv run --frozen python v29/tests/test_g5_executor_trust_chain.py` | 0 | 133 cases |
| `uv run --frozen python v29/tests/test_g5_executor_budget.py` | 0 | 264 cases |
| `uv run --frozen python v29/tests/test_g5_executor_firewall.py` | 0 | 218 cases |
| `uv run --frozen python v29/tests/test_g5_role_audit.py --live` | 0 | 542 cases |
| `uv run --frozen python v29/tests/test_g5_admission.py --live` | 0 | 355 cases |
| `uv run --frozen python v29/tests/test_g5_expected_contract.py` | 0 | 20 cases |
| `uv run --frozen python v29/tests/test_g5_resolver_pin.py` | 0 | 119 cases，core resolver `b9cb58e0…` |
| `uv run --frozen python v29/tests/test_contracts.py` | 0 | 400 cases，migration_accept=pass_green；`/tmp/g7-2-final-regression-r2.log` |
| `uv run --frozen python v29/tests/test_g3_registry_catalog.py` | 0 | 13 cases |
| `uv run --frozen python v29/tests/test_multilang.py` | 0 | 2108 checks，C17/Rust/MoonBit formal trees；`/tmp/g7-2-multilang.log` |
| `uv run --frozen python v29/tests/test_multilang_live.py` | 0 | 456 checks，languages=3；`/tmp/g7-2-multilang-live.log` |
| `uv run --frozen python -m v29.migrations accept --profile g5` | 0 | 历史版本集，cleanup=pass |
| `uv run --frozen python -m v29.migrations accept --profile g8s` | 0 | 历史版本集，probe=28，cleanup=pass |
| `uv run --frozen python -m v29.migrations accept --profile g5h` | 0 | 历史版本集，probe=28，cleanup=pass |
| `uv run --frozen python -m v29.migrations accept --profile g7` | 0 | applied through 27，probe=28，cleanup=pass |

最终回归日志：`/tmp/g7-2-final-regression-r2.log`。早期 r1/r2 仅保留历史调试过程，已被该最终批次 supersede。
所有 live 使用 disposable PostgreSQL 18.4；无真实 provider/network。

## 5. 语言工件与 vectors

C17/Rust host caller 从 admission-only probe 升级为真实 `invoke` 转发，两个 build.sh 均完成双轮
clean build。core C17/Rust callee 也完成双轮 clean build。`g7-host-world.json`、`g7-reentry.json`、
`g7-manifest.json` 已更新真实 artifact digests 和 26 个文件 digest；`test_host_import` 消费这些 vectors。

`g7-reentry.json` 只记录 R01–R06 的已执行结果；B01 已用 2108+456 G6 checks 闭合。
不再把未执行的 MoonBit host、query、capability、G7-X 或 production activation 写入通过集。

## 6. 构建环境与清理

worktree 全量构建因磁盘不足不可行，改为在 main 用同一源码和既有离线 vendor/增量 target 构建。
主 crate release build exit 0，测试使用当前树的 `g7-2/package`，不使用旧 `g5-executor-wp1` dylib。
`resolver_pin=119` 是复用 core binary 的 pin 校验，不单独宣称 clean-build 可复现。
仅清理了废弃 wp4 target 构建缓存和 disposable PostgreSQL scratch；证据文档、源码与当前缓存保留。

## 7. 明确未声明

- G7-3 capability issuance/intersection 与 G7-4 query/RLS/snapshot：未实现、未声明。
- G7-X external target/post-commit continuation：未实现、未声明。
- production activation：禁止；production policy 仍 `production_activation_unavailable`。
- MoonBit/JS/TS host world：不在通过集。
- 独立 clean native re-qualification 与最终 G7 integrated acceptance：属于后续 G7-5，不由此切片替代。

独立 native Review 是 G7-2 收口及进入 G7-3 的必要条件。
