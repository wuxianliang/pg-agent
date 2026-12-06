# V25 外部执行核心实施计划

日期：2026-12-07 · 状态：**IMPLEMENTATION-READY PLAN** · 性质：Deep Plan 产物；不是实施证据、不是生产批准、不授权真实 provider/网络/数据库接线

## 1. Goal

为 `docs/designs/v25-external-execution-core-design-2026-12-06.md`（v25-core-design-r4，EGM blocker=0）实施一个**小而硬、可恢复、可对账、不可隐式重试**的事务外执行核心：

1. E1：纯 Rust core crate、逻辑端口、fake ledger/clock/evidence/IdleGuard 与 E1 conformance；
2. E2：自包含 one-shot process `invoke` profile `v25-process-invoke-v1` 与 E2 conformance；
3. E3：Rust reference owner、崩溃/failover harness 与 E3 conformance；
4. E4a：V24 neutral/fixture seam 报告与 fixture 校验，不绑定物理表；
5. E4b：V26-gated production seam 评审入口；在 V26 Fiber 逻辑合同完成前保持关闭，只定义启动判据，不实施生产接线。

本计划明确不恢复旧 V25 95k 行工程，不恢复 M0–M3、Python byte parity、shadow tape、UI/provider 兼容或未验收 C2 WIP。

## 2. 权威输入、降级通道与计划边界

### 2.1 权威输入

- `docs/designs/v25-external-execution-core-design-2026-12-06.md` 是唯一权威设计。冲突时以它为准。
- `docs/reviews/v25-e0-egm-design-review-2026-12-07.md` 宣告 E0 完成、ready-for-deep-plan，并把四个 non-blocker 项列为 Deep Plan 首批交付。
- `.egm/reports/5/egm-codebase-details-7.md` 要求在 E1/E2 实施前固定 manifest/receipt/coverage 字段、descriptor canonical digest 输入、崩溃/failover 注入位置。
- `docs/designs/v25-archive-index-2026-12-06.md` 与 `v25/README.md` 限定旧 V25 全部仅为历史参考。
- V24 参照事实来自已读的 `docs/designs/v24-tool-plugin-abi-v1-2026-10-30.md` §4.4/§5.1、`v24/host/line_json.py`、`v24/host/canonical.py`、`v24/host/process_io.py`、`v24/host/descriptor.py` 与 `v24/host/worker.py` 相关片段。
- V26 参照事实来自 `docs/plans/v26-w5-deep-plan-input-2026-12-06.md`、`v26/w5/README.md`、`docs/reviews/v26-w5-launch-decision-2026-12-06.md`；W5 green 是 spike-only，不是 Fiber 逻辑合同完成证明。

### 2.2 Oracle/context_builder 通道记录

本轮按用户明确指令**未调用 Oracle、context_builder 或外部模型**；这些通道对本计划记为 `degraded/not_returned`。它们既不构成批准，也不构成反对；计划只依据上述仓库内权威材料与已读实现事实。后续若 owner 要求外部评审，必须作为独立 review 追加，不得回填为本 Deep Plan 已使用过外部模型。

### 2.3 计划边界

- 本文件只授权后续按里程碑实施所述测试/fixture/reference 代码；本文件本身不是测试通过证据。
- E1–E3 不依赖 V24/V26 物理表、函数、角色或 SQL；不链接 wasmtime；不调用真实 provider；不打开网络套接字。
- E1–E3 的 ledger/clock/executor 全部是 fake 或本地可控实现；reference owner 只能声称 **core port-conformant**，不能声称 PostgreSQL 核心或生产 owner 已批准。
- 没有 committed dispatch boundary 不得外呼；`send_uncertain` 一律结算为 `UNKNOWN_DEBT`，禁止自动重试或第二次外呼。
- 外部 IO 一律不进数据库事务。E1–E3 甚至没有真实数据库连接；IdleGuard 是端口与 fake 状态机，不是 PostgreSQL adapter。

## 3. 执行索引

| 阶段 | 目标摘要 | Dependencies | Size | 独占路径 |
|---|---|---|---|---|
| E1 | 纯 Rust core、五端口、fake conformance 基座 | E0 设计冻结 | M：约 1.8–2.8k LOC Rust + vectors/schema | `v25/core/**` |
| E2 | process invoke profile、fixture backend、wire/artifact/cleanup 向量 | E1 | M：约 1.5–2.5k LOC Rust + fixtures | `v25/process/**` |
| E3 | Rust reference owner、恢复/failover harness | E1+E2 | M：约 1.2–2.0k LOC Rust + vectors | `v25/owner/**` |
| E4a | V24 neutral/fixture seam、逻辑映射与差距报告 | E1+E2；可与 E3 并行收尾，但报告必须在 E3 后定稿 | S：fixture/checker 约 0.3–0.7k LOC + report | `v25/seam-v24/**`、`docs/reviews/v25-v24-neutral-seam-*.md` |
| E4b | V26 production seam 启动判定与差距报告；不实施接线 | E1+E2+E3+E4a + V26 Fiber 完成门槛 | XS/S：报告与检查记录；无生产代码 | `docs/reviews/v25-v26-production-seam-*.md` |

路径纪律：每个 milestone 只能写自己的独占路径。共享 conformance schema 在 E1 冻结；E2/E3 不得改 schema 版本或语义，只能按 schema 增加自己的 vectors/results。若必须改共享 schema，停止并升版设计/计划。

## 4. 全里程碑硬 invariant

1. **两类对象分离**：`ExecutionRecord` 可持久重读；`DispatchPermit` 单次、不可克隆、不可序列化、不可跨重启恢复。
2. **三态闭集**：`known_not_sent`、`responded{ok|error}`、`send_uncertain`；`manual_debt` 只是附加标记。
3. **两段独立短事务**：claim/intent 与 dispatch boundary 不得合并；无 committed boundary 不得外呼；COMMIT 回执丢失必须重读 ledger。
4. **successor 不得重新 dispatch 原 attempt**；只能 `reconcile_original`。新物理尝试必须是新 attempt 和新策略批准。
5. **A→B→C 顺序接管**：每个 successor 等前一 fence 的完整 `authorization_expiry + cleanup_margin`；缺一即 fail-closed/debt。
6. **保守 Clock**：ledger upper bound + monotonic elapsed + RTT upper bound；样本过期、回拨、RTT 缺失或无法保守扣除即 unknown/拒绝 dispatch。
7. **IdleGuard fail-closed**：无法枚举、检查失败、状态未知或非 IDLE 都拒绝外呼。
8. **证据最小化**：append-only JSONL；目录 0700、文件 0600、`O_EXCL` 初始创建；只存 digest、分类、计时和必要元数据；不得存秘密、provider 原文、Authorization、prompt/content/reasoning。
9. **unknown 零自动重试**：任何 `send_uncertain`、坏帧、超时、cleanup debt 都不能触发同 attempt 或隐式新 attempt。
10. **V24/V26 隔离**：E1–E3 不 import/depend on V24/V26 代码、SQL、表、函数、角色；E4a/E4b 只做接缝验证/报告。

## 5. EGM non-blocker 的首批封闭交付

以下交付是 E1/E2 实施前置或同步冻结项，不是实现者自由项。

### 5.1 Conformance manifest/receipt/coverage 最小 JSON schema

E1 在 `v25/core/schema/` 冻结三份机器可读 schema。schema 使用 JSON Schema draft 2020-12 的有限子集；conformance checker 还须手工强制闭集、类型、范围、digest 交叉引用，不能只做 `json.load`。

#### 5.1.1 `conformance-manifest-v1.schema.json`

Logical type `ConformanceManifestV1`，顶层键闭集：

| field | type / rule |
|---|---|
| `schema_version` | constant `"v25-conformance-manifest-v1"` |
| `milestone` | `"E1" \| "E2" \| "E3" \| "E4a" \| "E4b"` |
| `design` | object `{path,sha256}`；`sha256` lowercase hex64，当前必须 pin 设计文件 bytes |
| `vector_file` | object `{path,sha256}`；pin 本 milestone vector JSON bytes |
| `vectors` | non-empty array，按 `vector_id` UTF-8 字节序唯一排序 |
| `coverage_requirements` | non-empty array of requirement id，覆盖本计划 §5.4 注册表至少一个子集 |

每个 vector entry 键闭集：

| field | type / rule |
|---|---|
| `vector_id` | `^E[1234][AB]?-[A-Z0-9]+-[0-9]{3}$`；实际使用 ID 必须在本文对应清单中 |
| `title` | 1..160 UTF-8 bytes，无控制字符 |
| `kind` | `"positive" \| "negative" \| "fault" \| "recovery" \| "seam"` |
| `harness` | `"core_fake" \| "process_fixture" \| "owner_crash" \| "v24_neutral_fixture" \| "v26_gate_review"` |
| `requirement_ids` | non-empty array，所有 id 必须出现在 `coverage_requirements` |
| `faults` | array of fault object；无注入时为空 array |
| `expected` | object，至少含 `final_outcome`、`terminal_state`、`external_io_count`、`retry_count` |
| `vector_digest` | `SHA-256("v25.vector.v1\0" || canonical_json(vector entry without vector_digest))` 的 hex64 |

`expected.external_io_count`/`retry_count` 是安全断言；unknown/negative/recovery 向量通常要求 `retry_count=0`。

#### 5.1.2 `conformance-receipt-v1.schema.json`

Logical type `ConformanceReceiptV1`，顶层键闭集：

| field | type / rule |
|---|---|
| `schema_version` | constant `"v25-conformance-receipt-v1"` |
| `milestone` | 同 manifest |
| `run_id` | `^E[1234][AB]?-[0-9]{8}T[0-9]{6}Z-[a-z0-9][a-z0-9-]{0,63}$` |
| `started_at` / `finished_at` | RFC3339 UTC `Z` 时间字符串 |
| `manifest` | object `{path,sha256}` |
| `vector_file` | object `{path,sha256}`，必须与 manifest pin 一致 |
| `command` | array of non-empty strings；记录实际执行命令 |
| `environment` | object `{os,arch,rustc,cargo,python?}`；不得含 env dump/key |
| `counts` | object `{total,pass,fail,missing,not_applicable}`，全部非负安全整数且 total 等于其他四项和 |
| `results` | array，逐 vector result，按 `vector_id` 排序且数量等于 `counts.total` |
| `verdict` | `"pass_green" \| "fail" \| "incomplete"` |
| `redaction` | constant object `{"secrets":"excluded","provider_content":"excluded","raw_prompt":"excluded"}` |

每个 result entry 键闭集：`vector_id,status,elapsed_ms,external_io_count,retry_count,evidence_refs,error`。`status` 为 `pass|fail|missing|not_applicable`；`error` 为 null 或 bounded safe classification string，不得含 raw stderr/secret。`pass_green` 仅当 `fail=0,missing=0` 且全部 required vectors `pass`。

#### 5.1.3 `conformance-coverage-v1.schema.json`

Logical type `ConformanceCoverageV1`，顶层键闭集：

| field | type / rule |
|---|---|
| `schema_version` | constant `"v25-conformance-coverage-v1"` |
| `milestone` | 同 manifest |
| `manifest` | object `{path,sha256}` |
| `receipt` | object `{path,sha256}` |
| `rows` | non-empty array，按 `requirement_id` 排序且唯一 |
| `totals` | object `{covered,missing,not_applicable}` |
| `verdict` | `"complete" \| "incomplete"` |

每个 row 键闭集：`requirement_id,design_ref,vector_ids,status,evidence_refs,notes`。`status` 为 `covered|missing|not_applicable`；`covered` 必须至少一个 passing vector id；`notes` 不超过 512 UTF-8 bytes。完整验收要求全部 required rows `covered` 或经计划显式批准的 `not_applicable`；E1–E3 不允许 required row `missing`。

### 5.2 Canonical JSON 与 digest 规则

E1 实现一个独立 strict/canonical JSON 模块，不复用 V24 代码，但语义对齐已确认的 V24 strict J 规则：

- UTF-8、无 BOM；对象键按 UTF-8 字节排序；紧凑分隔符；
- string 只使用 JSON 必需转义：`\"`、`\\`、`\b`、`\t`、`\n`、`\f`、`\r`，其他控制字符用 lowercase `\u00xx`；非 ASCII 直接 UTF-8 输出；
- 只允许安全整数 `[-(2^53-1), 2^53-1]`；拒绝浮点/指数、`-0`、非安全整数、`NaN`/`Infinity`、重复键、孤立代理项、非法 UTF-8；
- canonical bytes 不追加 LF；wire frame 才追加单个 LF。

固定 digest：

```text
input_bytes_sha256 = SHA-256("v25.input.v1\0" || exact_wire_bytes)
artifact_digest    = SHA-256("v25.process.artifact.v1\0" || raw_artifact_bytes)
runtime_digest     = SHA-256("v25.process.runtime.v1\0" || runtime_identity_bytes)
ticket_digest      = SHA-256("v25.ticket.v1\0" || canonical_json(ExecutionRecord))
descriptor_digest  = SHA-256("v25.process.descriptor.v1\0" || canonical_json(ProcessDescriptorV1))
outcome_digest     = SHA-256("v25.outcome.v1\0" || canonical_json(OutcomeRecordV1))
```

`wire_sha256` 是 exact request wire bytes 的 plain SHA-256，用于 evidence 关联；它不等于 domain-separated `input_bytes_sha256`。

### 5.3 Process descriptor canonical digest 精确输入

E2 冻结 `ProcessDescriptorV1`。顶层键闭集如下；多/少/未知键都 invalid：

| field | exact rule |
|---|---|
| `schema_version` | constant `"v25-process-descriptor-v1"` |
| `profile` | constant `"v25-process-invoke-v1"` |
| `artifact_mode` | `"script" \| "executable"` |
| `approval_id` | UTF-8 string 1..128 bytes，无控制字符 |
| `tool` | 匹配 `^[a-z][a-z0-9_.-]{0,127}$`，且不得为保留 key `agent.spawn` |
| `argv0` | canonical absolute path；script 为 interpreter，executable 为 launcher |
| `artifact_path` | canonical absolute path |
| `cwd` | canonical absolute existing directory path |
| `env` | exact object of string→string；key 非空、无 `=`/NUL，value 无 NUL；v1 不允许动态继承；禁止 key 以 `PG` 开头或匹配 provider/key/token/secret 常见敏感名 |
| `limits` | exact object `{timeout_ms,stdout_bytes,stderr_bytes,max_action_deadline_ms,cleanup_margin_ms}`，全部非负安全整数；`timeout_ms>0`、caps>0、`max_action_deadline_ms>0`；`cleanup_margin_ms` 可为 0 但必须显式存在 |
| `resource` | v1 exact object `{"process_group":"new","fd_policy":"stdio_only"}`；任何扩展必须升版 |
| `retry_policy` | exact object `{"schema_version":"v25-retry-policy-v1","automatic_retry":"forbidden","new_attempt":"requires_new_policy_commit"}` |
| `args_schema` | exact object `{"schema_version":"v25-args-schema-v1","required":[...],"properties":{...}}`；必须包含 required `"input"`；properties key 闭集即 args 允许键；value 只能是 `"any"|"object"|"array"|"string"|"integer"|"boolean"|"null"` |

`descriptor_digest` 的输入是上表完整对象 canonical bytes，不含 artifact bytes、artifact digest、runtime digest 或本地临时路径 alias。变更任何 timeout/cap/env/cwd/resource/retry/args key 都改变 digest。负例必须覆盖：key 顺序不同但语义相同则 digest 相同；timeout 改 1ms、env 改一个值、args_schema 增删 key、浮点/unsafe integer/重复键/孤立代理项分别拒绝或改变规范化结果。

`runtime_identity_bytes` 在 E2 首批封闭任务中固定为 canonical object：至少含 `schema_version="v25-process-runtime-identity-v1"`、`artifact_mode`、`argv0`、`argv0_sha256`。该对象不得包含 artifact bytes 或环境秘密；fixture runtime 必须先 canonicalize path 再 hash file bytes。

### 5.4 Requirement registry（coverage 必备 ID）

E1–E4a coverage matrix 使用以下 requirement id。不得删除；新增必须追加，不得重用。

- `R-CORE-IDENTITY`：ExecutionRecord/ticket digest/immutable identity；
- `R-CORE-PERMIT`：permit 单次、replay、重启不可恢复；
- `R-CORE-STATE`：三态与状态迁移闭集；
- `R-CORE-BOUNDARY`：独立 boundary 事务、ack-lost 重读；
- `R-CORE-FENCE`：original identity 与 current auth 分离；
- `R-CORE-RECONCILE`：successor reconcile、late evidence、禁止 re-dispatch；
- `R-CORE-CLOCK`：保守 lease 与时间故障；
- `R-CORE-IDLE`：IdleGuard fail-closed；
- `R-CORE-FAILOVER`：OwnerIncarnation、admit_after、A→B→C；
- `R-CORE-EVIDENCE`：append-only、权限、不可读/部分追加 fail-closed；
- `R-CORE-DIGEST`：exact bytes/canonical JSON 负例；
- `R-PROC-WIRE`：`v25-process-invoke-v1` 请求/响应精确形状；
- `R-PROC-STRICTJ`：strict JSON/深度/键数/字节边界；
- `R-PROC-CLASSIFY`：完整分类表；
- `R-PROC-ARTIFACT`：artifact/runtime/descriptor/argv/env/cwd 批准与篡改；
- `R-PROC-CLEANUP`：reap、process group、pipe、residual debt；
- `R-PROC-NORETRY`：unknown 零重试/零二次外呼；
- `R-OWNER-ORDER`：owner dispatch 顺序与动作紧前 revalidate；
- `R-OWNER-RECOVERY`：崩溃恢复、settle/replay/admission；
- `R-OWNER-FAILOVER`：单 active incarnation 与顺序接管；
- `R-OWNER-ISOLATION`：无 PG/wasmtime/provider/V24/V26 物理依赖；
- `R-SEAM-V24`：V24 逻辑 outcome/frame 差异映射；
- `R-SEAM-V26`：V26 Fiber 完成门槛核验。

### 5.5 Fault-injection harness 接口

所有 fault-injection 只在 fake ledger、fake clock、fake evidence、fixture backend、owner harness 内发生；禁止指向真实 provider、真实网络、真实数据库或未授权文件。机器可读 fault object：

```json
{"at":"<point>","action":"<action>","args":{"<bounded-key>":"<strict JSON>"}}
```

Harness API（概念接口，Rust 可用 trait/generic 实现）：

```text
load_vector(vector) -> validated VectorPlan | Invalid
install_faults(vector.faults) -> FaultController
run(vector, fault_controller) -> VectorResult
inject(point, context) -> Continue | Inject(action,args) | AlreadyConsumed
```

每条 fault 至多触发一次，除非 vector 显式声明 `repeat`; 注入点 unknown、未消费但标记 required、或注入发生在错误顺序，都使向量 fail/infrastructure error，不得悄悄通过。

#### E2 固定注入点

- `descriptor.load`
- `descriptor.validate`
- `artifact.resolve`
- `artifact.verify`
- `runtime.verify`
- `argv.build`
- `env.build`
- `frame.encode`
- `spawn.before`
- `spawn.exec_error_pipe`
- `stdin.write`
- `stdout.read`
- `stderr.read`
- `deadline.wait`
- `child.exit`
- `child.reap`
- `process_group.kill`
- `cleanup.verify`
- `response.decode`
- `response.classify`

#### E2 固定 action

`fail_before`、`return_invalid`、`corrupt_bytes`、`truncate`、`duplicate_frame`、`omit_lf`、`invalid_utf8`、`duplicate_key`、`float_number`、`unsafe_integer`、`negative_zero`、`exceed_depth`、`exceed_object_keys`、`exceed_total_keys`、`exceed_stdout`、`exceed_stderr`、`replace_artifact_after_verify`、`replace_runtime_after_verify`、`tamper_argv`、`tamper_env`、`tamper_cwd`、`leak_forbidden_env`、`pass_extra_fd`、`exit_code`、`exit_signal`、`timeout`、`hold_pipe_open`、`spawn_not_started`、`cleanup_fail`、`survive_process_group`。

#### E3 固定注入点

- `ledger.claim.before_commit`
- `ledger.claim.after_commit_before_ack`
- `owner.after_claim_before_boundary`
- `ledger.boundary.before_commit`
- `ledger.boundary.after_commit_before_ack`
- `owner.after_boundary_before_idle_guard`
- `idle_guard.enumerate`
- `idle_guard.probe`
- `idle_guard.borrow_during_guard`
- `clock.sample`
- `ledger.revalidate.before_return`
- `executor.before_external_io`
- `executor.after_external_io_before_evidence`
- `evidence.append.before_write`
- `evidence.append.partial_write`
- `evidence.append.after_write_before_fsync`
- `evidence.append.after_fsync_before_ack`
- `ledger.settle.before_commit`
- `ledger.settle.after_commit_before_ack`
- `owner.crash`
- `owner.restart`
- `successor.activate`
- `successor.before_admit_after`
- `successor.reconcile`

#### E3 固定 action

`drop_ack`、`return_unknown`、`return_conflict`、`return_stale_owner`、`crash_owner`、`restart_owner`、`corrupt_partial_append`、`deny_evidence_write`、`deny_evidence_read`、`clock_stale`、`clock_missing_rtt`、`clock_rewind`、`advance_clock`、`borrower_non_idle`、`borrower_unknown`、`concurrent_borrower`、`old_owner_alive`、`omit_authorization_expiry`、`admit_early`、`skip_revalidate`、`second_external_io`（必须被 owner 防住并记 fail）。

### 5.6 全仓旧 V25 引用检查与 E0 证据登记

2026-12-07 本 Deep Plan 已做一次只读扫描，命令：

```bash
rg -n "v25-(execution-host-core|process-backend-contract-v1|rust-control-pump)" -S .
```

登记结果：

- 全仓 30 个文件命中；`docs/` 内 16 个，`v26/` 内 3 个。
- `docs/designs/cordis-multilang-interplugin-r2-2026-12-02.md:122,392` 已指向新外部执行核心设计，并把旧两份合同标为历史参考，这是允许的当前下游引用。
- `v26/README.md:14-15`、`v26/designs/agent-foundation-postgres-pgwasm-2026-12-03.md:177,229`、`v26/integration-debt.md:62` 仍含把旧合同/旧 host core 当作当前依赖或候选权威的历史措辞。它们是 E0 后仍需 owner/文档线处理的 stale references；本 Deep Plan 按用户限制不修改这些文件。
- 其余命中位于新设计自身的导航、archive index、已归档旧文档、旧 M0/harness/gate、EGM 报告或历史 review/plan，只要保持 `ARCHIVED`/`SUPERSEDED`/`REFERENCE` 语义即允许。

E1 实施前必须重跑同一命令并把命中分类写入该 milestone coverage matrix 的 `R-OWNER-ISOLATION` notes；E4a 报告必须再次复核 V26 下游引用。禁止在实现里程碑中 silently rewrite 历史文档；如需清理，单独 owner 授权。

## 6. E1 — 纯 Rust core

### Goal

实现语言无关外部执行核心的 Rust reference crate：身份/digest/state machine/五个端口/fake ledger/fake clock/fake evidence/fake IdleGuard/conformance schema 与 E1 vectors。E1 不含 process spawn、PostgreSQL、wasmtime、V24/V26 依赖或真实 provider。

### Done when

- `v25/core` crate 可独立 `cargo +1.96.0 test --locked`；
- strict/canonical JSON、digest、状态迁移、fake ledger CAS/replay/recovery、Clock、IdleGuard、EvidenceStore、failover vectors 全绿；
- `conformance-manifest-v1/receipt-v1/coverage-v1` schema 冻结且 checker 能拒绝 malformed/缺字段/missing vector；
- `v25/core/vectors/e1_vectors.json`、manifest、receipt、coverage matrix 全部生成并互相 digest 对齐；
- crate metadata/依赖扫描证明无 `wasmtime`、数据库 driver、网络/client/provider crate、V24/V26 path dependency。

### Key files

- `v25/core/Cargo.toml`、`v25/core/Cargo.lock`
- `v25/core/src/lib.rs`
- `v25/core/src/types.rs` — ExecutionRecord、Permit、OwnerIncarnation、outcome/state 类型
- `v25/core/src/strict_json.rs` — strict parser/canonical encoder
- `v25/core/src/digest.rs` — domain-separated digest
- `v25/core/src/ports.rs` — LedgerPort、Clock、Executor、EvidenceStore、IdleGuard
- `v25/core/src/state.rs` — 显式迁移表与非法迁移拒绝
- `v25/core/src/fake/ledger.rs`、`fake/clock.rs`、`fake/evidence.rs`、`fake/idle_guard.rs`、`fake/executor.rs`
- `v25/core/src/conformance.rs`、`v25/core/src/bin/v25_core_conformance.rs`
- `v25/core/schema/conformance-manifest-v1.schema.json`
- `v25/core/schema/conformance-receipt-v1.schema.json`
- `v25/core/schema/conformance-coverage-v1.schema.json`
- `v25/core/vectors/e1_vectors.json`
- `v25/core/README.md`

### Dependencies

- 输入：E0 设计、EGM non-blocker、本计划 §4–§5。
- Rust toolchain：1.96.0；crate edition/MSRV 与之匹配。
- 依赖首批封闭任务：只承认 lockfile 固定、已发布至少 7 天的最小 crate；默认候选不超过 `sha2` 与必要 test/dev helper。不得引入 async runtime、database driver、HTTP client、wasmtime、V24/V26 path dependency。若需要 `serde/serde_json`，只能用于 conformance artifact，不得用于 untrusted wire strict parser。
- 无 SQL；`SQL_LOAD_ORDER: N/A`。

### Size

M：预计 1.8–2.8k 行 Rust（不含 vectors/schema），1–2k 行 JSON vectors/schema。超过 4k 行 Rust 必须停下来拆分或说明为什么没有膨胀成旧 95k 工程。

### 独占路径

`v25/core/**`。不得修改旧 `v25/tests/**`、`v25/vectors/**`、`v25/gate/**`、其他版本目录、合同或 `.loopx/**`。

### 测试向量

E1 manifest 至少包含以下 vector id；每个都必须有明确 expected outcome/state/external_io_count/retry_count：

#### State / outcome

- `E1-STATE-001` happy path：PLANNED→CLAIMED→DISPATCHED→RECEIPTED(responded_ok)→SETTLED；
- `E1-STATE-002` exit/business error 映射 `responded{error}`，SETTLED 不表示外部成功；
- `E1-STATE-003` boundary 前批准/预检失败且无可疑动作，settle `known_not_sent`；
- `E1-STATE-004` 从 PLANNED 直接 settle/dispatch 被拒绝；
- `E1-STATE-005` 无 committed boundary 调 executor 被 owner/core 防线拒绝且 external_io_count=0；
- `E1-STATE-006` `send_uncertain` 结算为 `UNKNOWN_DEBT`，retry_count=0；
- `E1-STATE-007` SETTLED 后 late evidence 只追加 annotation，不覆盖 outcome；
- `E1-STATE-008` 生成式非法迁移矩阵：所有未列迁移均 invalid。

#### Permit / boundary / ack loss

- `E1-PERMIT-001` permit 单次消费；
- `E1-PERMIT-002` 同 permit 重复 commit boundary 返回同一 boundary replay；
- `E1-PERMIT-003` owner 重启后不能反序列化/重建 permit；
- `E1-PERMIT-004` claim COMMIT ack lost，重读已有 intent 后按原身份继续；
- `E1-PERMIT-005` claim COMMIT ack lost，重读确认无 intent 后才可重新 claim；
- `E1-PERMIT-006` boundary COMMIT ack lost，重读有 boundary ⇒ `send_uncertain`；
- `E1-PERMIT-007` boundary COMMIT ack lost，重读确认无 boundary ⇒ `known_not_sent`。

#### Fencing / reconcile

- `E1-FENCE-001` stale fence settle/dispatch 均拒绝；
- `E1-FENCE-002` successor 用当前 fence `reconcile_original` 成功/adopt debt；
- `E1-FENCE-003` successor 试图 re-dispatch 原 attempt 被拒绝；
- `E1-FENCE-004` late response 且 attempt 未 settle：追加证据并幂等 settle；
- `E1-FENCE-005` late response 且 attempt 已 settle：只追加证据；
- `E1-FENCE-006` settle ack lost 后同身份重放返回原 receipt；
- `E1-FENCE-007` current fence 不改写 original identity/fence。

#### Idle / clock / failover

- `E1-IDLE-001` 任一受控连接非 IDLE ⇒ 不外呼；
- `E1-IDLE-002` 状态 unknown/probe failure ⇒ fail-closed；
- `E1-IDLE-003` 无法枚举连接 ⇒ fail-closed；
- `E1-IDLE-004` guard 内并发 borrower 被检测并拒绝/记 debt；
- `E1-CLOCK-001` ledger 样本过期 ⇒ unknown/no dispatch；
- `E1-CLOCK-002` RTT upper bound 缺失 ⇒ unknown/no dispatch；
- `E1-CLOCK-003` 时钟回拨 ⇒ unknown/no dispatch；
- `E1-CLOCK-004` remaining lease 小于 action deadline + cleanup margin ⇒ no dispatch；
- `E1-CLOCK-005` revalidate 新样本重置 elapsed 起点且 RTT 不重复扣减；
- `E1-FAILOVER-001` successor 在 admit_after 前不得 claim/dispatch；
- `E1-FAILOVER-002` admit_after 完整等待后可接管；
- `E1-FAILOVER-003` A→B→C 每代都等待前一 fence expiry+cleanup；
- `E1-FAILOVER-004` 旧 owner 存活 ⇒ 禁止接管并记 debt；
- `E1-FAILOVER-005` authorization expiry 上界缺失/证据不可读 ⇒ debt。

#### Evidence / digest

- `E1-EVID-001` evidence append 失败 ⇒ 不 settle/fail-closed；
- `E1-EVID-002` 部分 append 被 successor 检出 ⇒ fail-closed；
- `E1-EVID-003` successor 不可读 evidence ⇒ 禁止接管；
- `E1-EVID-004` 目录 0700、文件 0600、初始 `O_EXCL` 与 append-only 检查；
- `E1-DIGEST-001` exact wire bytes 改一个字节即改变 input digest；
- `E1-DIGEST-002` 语义相同但 serialization 不同的 exact bytes digest 不同；
- `E1-DIGEST-003` ExecutionRecord 不含 ticket_digest，digest 无自引用；
- `E1-DIGEST-004` canonical object key order 稳定；
- `E1-DIGEST-005` duplicate key/unsafe integer/float/-0/lone surrogate 全部拒绝；
- `E1-DIGEST-006` outcome digest 对 outcome 分类/响应 digest 敏感。

### 退出判据

1. `cargo +1.96.0 test --manifest-path v25/core/Cargo.toml --locked` exit 0；
2. `cargo +1.96.0 run --manifest-path v25/core/Cargo.toml --bin v25_core_conformance -- --milestone E1 ...` exit 0，产出 pass_green receipt；
3. coverage matrix `verdict=complete`，上述 required vectors 无 missing；
4. dependency/static scan 证明无 forbidden dependency；
5.  conformance artifacts 权限/内容检查通过，无 secret/raw prompt/provider text；
6. 按仓库纪律更新 `v25/core/README.md` 后，单 milestone 按路径提交。

### 禁止事项

- 禁止 PostgreSQL adapter、真实 DB、真实 provider、网络 socket、wasmtime、V24/V26 物理表或 path dependency；
- 禁止 async runtime/公平调度/daemon/multi-owner/multi-host；
- 禁止把 fake ledger 的内存行为当作生产 PostgreSQL 证明；
- 禁止为了过测试引入 shell 脚本写数据库或修改旧 v25 baseline harness/receipt；
- 禁止用 happy path 代替 negative/fault/recovery vectors。

## 7. E2 — process invoke profile

### Goal

实现自包含 `v25-process-invoke-v1`：严格 line-json invoke 帧、ArtifactRef/descriptor approval、one-shot spawn、deadline、stdout/stderr bound、cleanup/classification 与 fake backend vectors。它复用 V24 line-json.v2 invoke 帧形状，但不是逐字节兼容别名。

### Done when

- `v25/process` crate 独立测试全绿，path dependency 只指向 `v25/core`；
- descriptor canonical digest、runtime identity、artifact verification、args closure、strict request/response parser 全部实现；
- fixture backend 能产生合法 success/error 与全部 malformed/lifecycle negative cases；
- stderr 超限截断并记 `stderr_truncated`，不改变合法响应分类；meta 仅允许非负整数 `wall_ms`；
- cleanup/process-group/pipe/residual debt 向量全绿；unknown retry_count/external_io_count 断言成立。

### Key files

- `v25/process/Cargo.toml`、`v25/process/Cargo.lock`
- `v25/process/src/lib.rs`
- `v25/process/src/descriptor.rs` — ProcessDescriptorV1/args schema/digest
- `v25/process/src/artifact.rs` — ArtifactRef、artifact/runtime verification
- `v25/process/src/frame.rs` — invoke request/response strict frames
- `v25/process/src/spawn_unix.rs` — POSIX one-shot spawn/pipes/deadline/process group
- `v25/process/src/classify.rs` — §11.4 分类表
- `v25/process/src/profile.rs` — Executor implementation for core port
- `v25/process/fixtures/` — fake backend scripts/binaries与 descriptor fixtures
- `v25/process/vectors/e2_vectors.json`
- `v25/process/README.md`

### Dependencies

- E1 completed/pass_green；
- 只允许 path dependency `v25/core`；可新增 POSIX syscall 所需最小 crate（例如 `libc`），版本锁定；
- 不依赖 V24 Python/Rust 代码；只把 V24 文档/实现事实作为 seam 对照；
- fixture backend 不访问网络/provider/database；若使用 Python fixture，只能使用仓库既有 Python 环境且绝对路径由测试运行时解析，不写入 repo 外共享状态。

### Size

M：约 1.5–2.5k 行 Rust + fixture/vectors。若 process group/fd 平台兼容代码开始膨胀，优先缩小平台声明为 POSIX/macOS+Linux reference，不得变成通用生产沙箱。

### 独占路径

`v25/process/**`。不得改 `v25/core/**`；发现 core 缺陷时停止并回到 E1 修正/重跑，不得在 E2 monkey-patch。

### 测试向量

#### Wire positive/negative

- `E2-WIRE-001` 合法 invoke + exit0 success frame ⇒ `responded{ok}`；
- `E2-WIRE-002` 合法 invoke + exit3 typed error frame ⇒ `responded{error}`；
- `E2-WIRE-003` meta 缺失可接受；
- `E2-WIRE-004` `meta.wall_ms` 非负安全整数可接受；
- `E2-WIRE-005` meta unknown key/非 object/wall_ms 负数或浮点 ⇒ bad frame/uncertain；
- `E2-WIRE-006` stdout EOF/半帧/缺 LF/额外帧/额外空行 ⇒ uncertain；
- `E2-WIRE-007` bad UTF-8/BOM/malformed JSON/non-object/v≠2/ok 非 bool/top-level key mismatch ⇒ uncertain；
- `E2-WIRE-008` duplicate key/float/unsafe integer/-0/NaN/Infinity/lone surrogate ⇒ uncertain；
- `E2-WIRE-009` depth >64、单对象键 >1024、总键数 >4096、request >1MiB、response >64KiB ⇒ uncertain；
- `E2-WIRE-010` reservation/tool/args key closure 违反 profile 或 regex ⇒ pre-spawn invalid/known_not_sent。

#### stderr/stdout/classification

- `E2-CLASS-001` stderr ≤16KiB 且无 frame 缺陷时不影响分类；
- `E2-CLASS-002` stderr 超限时截断/继续 drain/记 `stderr_truncated`，合法 success/error 仍保持 responded；
- `E2-CLASS-003` stdout 超限继续 drain 并清理，分类 uncertain；
- `E2-CLASS-004` timeout、signal、非 0/3 exit ⇒ uncertain；
- `E2-CLASS-005` spawn/exec error-pipe 证明目标未开始 ⇒ known_not_sent；
- `E2-CLASS-006` boundary 前 descriptor/artifact/preflight 失败 ⇒ known_not_sent 且 external_io_count=0；
- `E2-CLASS-007` 完整响应后 cleanup failure ⇒ responded + residual/manual debt；
- `E2-CLASS-008` 清理成功但响应缺失 ⇒ uncertain；
- `E2-CLASS-009` 后代持 pipe 不欺诈 EOF；deadline 后 kill/reap；
- `E2-CLASS-010` unknown 后 zero automatic retry、zero second external IO。

#### Artifact/descriptor/security

- `E2-ART-001` artifact bytes 改一位 ⇒ digest mismatch/pre-spawn refusal；
- `E2-ART-002` runtime binary/path/digest 篡改 ⇒ refusal；
- `E2-ART-003` argv0/artifact_path/cwd/env 篡改 ⇒ descriptor mismatch/refusal；
- `E2-ART-004` 核验后替换 artifact ⇒ replacement-window defense 或 fail-closed，不得执行替换后 bytes；
- `E2-ART-005` shell/PATH 解析、relative path、NUL argv/env ⇒ invalid；
- `E2-ART-006` forbidden PG/provider/key/token/secret env 泄漏 ⇒ invalid；
- `E2-ART-007` extra fd inheritance ⇒ invalid 或检测 fail-closed；
- `E2-ART-008` executable mode 不能闭合替换窗口时必须使用 verified fd；做不到则 unsupported/fail，不得静默 fallback；
- `E2-ART-009` descriptor digest canonicalization 负例全集（§5.3）。

### 退出判据

1. `cargo +1.96.0 test --manifest-path v25/process/Cargo.toml --locked` exit 0；
2. E2 conformance runner exit 0，receipt `pass_green`；
3. coverage rows `R-PROC-*` 全 covered；
4. fault-injection report 显示 §5.5 E2 注入点至少被对应 negative/fault vectors 覆盖，unused required injection point 不得存在；
5. 无真实外部命令/网络/provider；fixtures 均在临时目录运行且结束无残留 process group；
6. 更新 `v25/process/README.md`，单 milestone 按路径提交。

### 禁止事项

- 禁止实现 prepare/release/inspect/daemon/session/host import；
- 禁止把 V24 `line_json.py` 当运行时依赖或逐字节兼容目标；
- 禁止用 shell 解析命令、PATH 查找 artifact、继承整包环境；
- 禁止把 stderr 超限归为 unknown（这是 V24 差异，不是 V25 行为）；
- 禁止把 cleanup 成功当作未执行证明，或把完整响应后的 cleanup failure 改成 uncertain。

## 8. E3 — Rust reference owner

### Goal

实现 single-active-incarnation Rust reference owner，把 E1 core 与 E2 process executor 按设计顺序编排：recover/admission→claim→boundary→IdleGuard→Clock/revalidate→external action→evidence→settle/reconcile。提供崩溃/failover harness 与 E3 vectors。

### Done when

- owner 只能在 committed boundary、IDLE guard、新鲜 clock sample、动作紧前 revalidate 全部通过后调用 executor；
- owner crash/restart 不恢复 permit，不重复外呼；ack-lost 全部走 ledger 重读；
- successor admission 遵守 OwnerIncarnation、authorization expiry、cleanup margin、A→B→C；
- evidence/ledger visibility failure 全部 fail-closed；
- E1/E2 关键向量能在 owner 编排层重放，E3 vector receipt pass_green；
- crate 只 path-depend `v25/core`/`v25/process`，无 wasmtime/V24/V26/真实 provider/真实 DB。

### Key files

- `v25/owner/Cargo.toml`、`v25/owner/Cargo.lock`
- `v25/owner/src/lib.rs`
- `v25/owner/src/owner.rs` — reference owner state machine
- `v25/owner/src/recovery.rs` — startup reconcile/ack-lost reread/admission
- `v25/owner/src/failover.rs` — OwnerIncarnation/quarantine logic
- `v25/owner/src/harness.rs` — crash/fault injection harness
- `v25/owner/src/bin/v25_owner_conformance.rs`
- `v25/owner/vectors/e3_vectors.json`
- `v25/owner/README.md`

### Dependencies

- E1+E2 pass_green；
- path dependencies：`v25/core`、`v25/process`；
- 不允许 async runtime、数据库 driver、network crate、wasmtime、真实 provider SDK；
- clock/evidence/ledger 仍为 fake/controllable。若实现内存 owner state，只允许用文件 evidence/ledger fixture 验证恢复语义，不得声称生产 durability。

### Size

M：约 1.2–2.0k 行 Rust + vectors。reference owner 保持单线程/顺序模型；不得为实现方便引入 scheduler/daemon。

### 独占路径

`v25/owner/**`。不得改 `v25/core/**` 或 `v25/process/**`；发现下层缺陷必须回到对应 milestone 修复并重跑。

### 测试向量

#### Orchestration

- `E3-ORC-001` happy path 完整顺序：claim→boundary→idle→clock→revalidate→spawn→evidence→settle；
- `E3-ORC-002` 无 committed boundary 时 executor 调用计数为 0；
- `E3-ORC-003` revalidate stale/unknown/lease不足时 external_io_count=0；
- `E3-ORC-004` evidence 先 durable，ledger settle 后发生；颠倒顺序被 harness 检测为 fail；
- `E3-ORC-005` executor 返回 responded_error 也只结算一次，不重试；
- `E3-ORC-006` send_uncertain 结算 UNKNOWN_DEBT，zero second external IO。

#### Crash/recovery/ack loss

- `E3-REC-001` after_claim_before_boundary crash；重启重读 intent/boundary，按规则分类；
- `E3-REC-002` boundary after_commit_before_ack；有 boundary ⇒ uncertain，无 boundary ⇒ not_sent；
- `E3-REC-003` after_external_io_before_evidence crash；successor/recovery 不重复外呼；
- `E3-REC-004` settle after_commit_before_ack；重放返回原 receipt；
- `E3-REC-005` permit 不序列化；重启只读 ExecutionRecord；
- `E3-REC-006` evidence partial append/write failure/read failure 均 fail-closed；
- `E3-REC-007` ledger visibility failure 时禁止 dispatch/admission。

#### Failover/admission

- `E3-FAIL-001` 单 active incarnation；并发 activate 被拒绝；
- `E3-FAIL-002` successor before_admit_after 不得 claim/dispatch；
- `E3-FAIL-003` admit_after 满足后可 `reconcile_original`，不得 re-dispatch；
- `E3-FAIL-004` A→B→C 快速接管逐代等待；
- `E3-FAIL-005` old owner alive/termination evidence missing ⇒ no takeover + debt；
- `E3-FAIL-006` evidence unreadable/authorization upper bound missing ⇒ no takeover + debt。

#### Isolation

- `E3-ISO-001` dependency scan：无 wasmtime/provider/network/db driver/V24/V26 physical reference；
- `E3-ISO-002` environment scrub：fixture child 不继承 provider/PG secret；
- `E3-ISO-003` injected `second_external_io` 被 owner 防住并使向量 fail，不得出现第二次真实 spawn。

### 退出判据

1. `cargo +1.96.0 test --manifest-path v25/owner/Cargo.toml --locked` exit 0；
2. owner conformance runner exit 0，receipt `pass_green`；
3. coverage rows `R-OWNER-*` 全 covered，且 E1/E2 replay 映射无 missing；
4. crash/failover harness 所有 required injection points 已消费；任何注入未触发都记 infrastructure error；
5. 全部向量 `retry_count=0`，unknown 无第二次外呼；
6. 更新 `v25/owner/README.md`，单 milestone 按路径提交。

### 禁止事项

- 禁止把 reference owner 称生产批准或 PostgreSQL-backed owner；
- 禁止多 active owner、多主机、公平调度、daemon/session、host import、wasm 执行；
- 禁止真实 provider/真实网络/真实数据库；
- 禁止用 `kill -9` 外部脚本、共享临时状态或未清理进程组伪造 crash harness；
- 禁止在 owner 中推断 retry policy；只能使用账本/批准 descriptor 的版本化声明。

## 9. E4a — V24 neutral/fixture seam

### Goal

在 V26 Fiber 前完成 V24 逻辑接缝：把 V25 三态、process invoke frame、stderr/meta 差异、permit/boundary 纪律映射到 V24 effect/tool outcome 的**逻辑概念**，输出 fixture 校验和差距报告。E4a 不绑定 V24 物理表、不改 V24、不实现生产 adapter。

### Done when

- `v25/seam-v24` fixture checker 用静态/本地 fixtures 验证映射表；
- 报告明确哪些映射 exact、哪些只能 neutral、哪些不得映射；
- 报告引用 V24 ABI 与实现行号，并 pin 所引用文件 digest；
- stderr超限与 meta 两处具名差异有 fixture negative/positive；
- 报告包含旧 V25 引用复核结果和剩余 stale references，不擅自修改它们。

### Key files

- `v25/seam-v24/Cargo.toml` 或 `v25/seam-v24/check_seam.py`（二选一，首批封闭任务；优先无依赖 Python checker）
- `v25/seam-v24/fixtures/v24_neutral_vectors.json`
- `v25/seam-v24/README.md`
- `docs/reviews/v25-v24-neutral-seam-<date>.md`

### Dependencies

- E1+E2 pass_green；报告定稿还需要 E3 pass_green，确保 owner 语义不再变化；
- V24 只读输入：ABI §4.4/§5.1、`v24/host/line_json.py`、`canonical.py`、`process_io.py`、`worker.py`；
- 无 V24 数据库、effect 表、host journal、生产 worker 或真实 plugin。

### Size

S：约 0.3–0.7k LOC checker + fixture + report。

### 独占路径

`v25/seam-v24/**` 与 `docs/reviews/v25-v24-neutral-seam-*.md`。不得写 `v24/**`、V24 SQL、其他 review。

### 测试向量

- `E4A-SEAM-001` V25 `responded{ok}` → neutral `responded_ok`，可映射 V24 logical success 的前提/限制；
- `E4A-SEAM-002` V25 `responded{error}` → neutral `responded_error`，可映射 V24 logical failure 的前提/限制；
- `E4A-SEAM-003` V25 `send_uncertain` → neutral `uncertain`，对应 V24 unknown，但不得反推外部未发生；
- `E4A-SEAM-004` V25 `known_not_sent` → neutral `not_sent`；记录 V24 无统一精确终态，禁止静默映射 success；
- `E4A-SEAM-005` manual/residual debt 是正交 annotation，不占 outcome；
- `E4A-SEAM-006` V25 stderr truncated fixture 不映射 V24 unknown 分类；
- `E4A-SEAM-007` V25 meta 仅 `wall_ms`；V24 object-meta 宽松输入在 seam 中标记 incompatible；
- `E4A-SEAM-008` V24 prepare/release/inspect 在 V25 invoke-only profile 中为 unsupported，不得隐式降级；
- `E4A-SEAM-009` V24 frame shape `{v,operation,reservation,tool,args}` 与 V25 invoke key closure一致，但 args schema/保留 input 差异显式记录；
- `E4A-SEAM-010` V24 worker 的 external effect 状态、`claim` token 与 V25 ExecutionRecord/Permit 无一一物理映射；报告列为 adapter gap。

### 退出判据

1. fixture checker exit 0；
2. seam report 中每个 V24/V25 差异都有 file:line 或 digest pin；
3. coverage row `R-SEAM-V24` covered；
4. 报告明示不授权 V24 表复用、物理 adapter、worker 改线或生产接线；
5. 单 milestone 按路径提交。

### 禁止事项

- 禁止修改 `v24/**` 或把 V24 worker 接入 V25 owner；
- 禁止读取/写入 V24 物理表、effect queue、journal；
- 禁止把 `known_not_sent` 静默映射为 success/failure/unknown 中任何一个而不记录语义损失；
- 禁止宣称 byte parity、shadow compatibility 或 UI/provider compatibility。

## 10. E4b — V26-gated production seam

### Goal

定义并核验 V26 production seam 的启动门槛。E4b 当前保持 **CLOSED/BLOCKED**：即使 V26 W5 已 green spike-only，也不等于 V26 Fiber 逻辑合同完成。门槛满足后，E4b 也只做 seam 评审/差距报告和未来实施输入；任何生产 SQL、角色、adapter、ledger wiring 都需要另行 owner 授权和新的实施计划。

### Done when

E4b 只有在以下条件全部满足时才允许从 blocked 变为 ready-for-review：

1. V26 Fiber 逻辑身份完成：fiber/episode/attempt/effect/inverse 身份及版本化 digest 有权威合同；
2. 权威写口完成：目标变更、lifecycle 推进、退役逆消费、发布切换有单权威写入路径；
3. 逆/退役完成：所有权校验、inverse_failed/compensation、A→B→C 反例在新证据中闭合；
4. 观察隔离完成：普通读者不可依赖部分补偿前缀，权威/普通读者边界有 gate；
5. 并发/崩溃 gate 完成：并发发布/读取、seal、drain、崩溃恢复、COMMIT/ROLLBACK 矩阵闭合；
6. W4/W5 的 spike-only missing/forbidden dependencies 被逐条 disposition，而不是被 green 静默关闭；
7. owner 显式批准启动 E4b seam review。

当前事实记录：`v26/w5/README.md` 声明 W5 是 `pass_green_spike_only`，不是生产实现、生产启用批准、合同升版或完整 RetirementTx/CompensationSpan；因此 E4b 在本计划完成日仍为 blocked。

### Key files

- `docs/reviews/v25-v26-production-seam-<date>.md`（仅在门槛满足后创建）
- 只读输入：V26 contracts、W4/W5 pinned evidence/handoff、V26 后续 Fiber 逻辑合同完成证据

### Dependencies

- E1+E2+E3+E4a pass_green/complete；
- V26 Fiber 完成门槛五项闭合；
- owner 显式授权。

### Size

XS/S：检查记录与报告。本计划不为 E4b 分配生产实现 size；生产 adapter/schema 超出范围。

### 独占路径

`docs/reviews/v25-v26-production-seam-*.md`。不得写 `v26/**`、V25 代码、SQL、contracts。

### 测试向量 / review cells

E4b 不是代码 milestone，使用 review cells：

- `E4B-GATE-001` Fiber logical identity 证据核验；
- `E4B-GATE-002` 权威写口证据核验；
- `E4B-GATE-003` inverse/retirement/A→B→C 证据核验；
- `E4B-GATE-004` observation isolation 证据核验；
- `E4B-GATE-005` concurrency/crash gate 证据核验；
- `E4B-GATE-006` W4/W5 missing disposition 核验；
- `E4B-GATE-007` V25 outcome 与 V26 CompensationSpan/process body 逻辑映射差距表；
- `E4B-GATE-008` 生产 adapter 仍需独立授权的显式结论。

### 退出判据

- 若任一门槛无证据：E4b 保持 blocked，报告不得创建为 pass；
- 若全部门槛闭合且 owner 授权：只输出 gap/readiness report 与未来实施问题清单；不得写生产 SQL/roles/adapter；
- coverage row `R-SEAM-V26` 只能是 `covered`（完成评审）或 `not_applicable`（明确仍 blocked），不得伪造 pass。

### 禁止事项

- 禁止把 V26 W4/W5 spike-only green 当生产合同完成；
- 禁止绑定 V26/V24 物理表、函数、角色、RLS 或 migration；
- 禁止实现 PostgreSQL LedgerPort adapter、V26CordisAdapter、真实 process/provider settlement；
- 禁止修改 `v26/**` 或 contracts 来迎合 V25 seam。

## 11. 实施顺序与并行规则

1. E1 必须先完成；E2/E3 不得在未通过 E1 的情况下开始。
2. E2 完成后，E3 与 E4a 的数据收集可并行，但路径不得重叠；E4a 报告定稿仍需 E3 结果。
3. E4b 不参与日常实施排程；它是 gate review，当前 blocked。
4. 每个 milestone 测试全绿、收尾工件更新后才能提交；按 AGENTS.md 单 milestone 单提交并推送，不 `git add -A`/`git add .`，不 force-push；若用户给出明确授权例外，按该例外记录并执行。
5. 任一 gate red 即停止；不得通过删除向量、改 expected、降低 injection 覆盖或把 missing 改名 pass 来变绿。

## 12. 首批 closed tasks（不是开放设计问题）

这些不是重新设计，而是实施开始时必须按计划完成/核验的封闭任务：

1. **CT-1 dependency lock**：E1 选择最小 crate 集并生成 lockfile；验证所有版本发布时间满足仓库供应链纪律；禁止新增未列明依赖。
2. **CT-2 runtime identity object**：E2 按 §5.3 固定 runtime identity canonical object，并用 fixture 验证 path canonicalization/hash。
3. **CT-3 executable replacement window**：E2 实现 verified fd 或证明 approval directory 防写闭合；两者都不可用时 executable mode fail-closed/unsupported，不得 fallback。
4. **CT-4 harness runner command shape**：E1/E2/E3 各自把 conformance runner命令固定写入 README；命令必须 exit 0/非零清晰，不需要 pytest。
5. **CT-5 stale reference review**：E1 重跑 §5.6 命令并分类；E4a 复核 V26 下游引用是否仍 stale。

## 13. 明确非目标（再次冻结）

- 不迁移、恢复或复活旧 V25 95k 行 Rust 工程；
- 不恢复 M0–M3、Python byte parity、shadow tape、UI/provider 兼容、旧 C2 WIP；
- 不实现 Fiber/Cordis/episode/pin/inverse；
- 不绑定 V24/V26 物理表、函数、角色、migration 或 RLS；
- 不实现 PostgreSQL LedgerPort adapter、daemon/session、host import、wasm 执行、公平调度、多主机、多 active owner；
- 不调用真实 provider，不打开真实网络套接字；
- 不承诺外部 exactly-once、多租户沙箱或生产批准。

## 14. References

- `docs/designs/v25-external-execution-core-design-2026-12-06.md`
- `docs/reviews/v25-e0-egm-design-review-2026-12-07.md`
- `.egm/reports/5/egm-codebase-details-7.md`
- `docs/designs/v25-archive-index-2026-12-06.md`
- `v25/README.md`
- `docs/designs/v24-tool-plugin-abi-v1-2026-10-30.md`
- `v24/host/line_json.py`
- `v24/host/canonical.py`
- `v24/host/process_io.py`
- `v24/host/descriptor.py`
- `docs/plans/v26-w5-deep-plan-input-2026-12-06.md`
- `v26/w5/README.md`
- `docs/reviews/v26-w5-launch-decision-2026-12-06.md`
