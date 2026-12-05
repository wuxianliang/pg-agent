# v26 W2 · 制品信任链与最小执行纵切（spike）

日期：2026-12-05 · 状态：**W2 spike gate 实测通过；收尾工件已回填** · 性质：spike-grade 探索代码与证据，**不是生产实现**

权威计划：`docs/plans/v26-w2-trust-chain-plan-2026-12-05.md`。本 README 是协调者骨架；三条 lane 只追加各自小节，不改写本「接口冻结」部分。最终 gate、证据索引、missing 清单和偏差摘要由协调者收尾补齐。

---

## 0. 不授权边界

本目录及其证据不授权生产实现或启用、Q2 的 C1 实现批准、组合面生产验收、合同升版、host import/process body/动态 SQL/外部 executor 开放、范围扩张或总计划 §6 停止条件豁免。

---

## 1. 目录与 lane 所有权（本次 Orchestrate 冻结）

用户 2026-12-05 的 Orchestrate 指令指定了物理目录；下表把它映射到 W2 计划的逻辑 lane。语义要求仍以计划逐节为准。

| 物理路径 | lane | 计划逻辑归属 | 所有权 |
|---|---|---|---|
| `v26/w2/sql/**` | A | catalog seed / SQL fixture | Lane A 独占 |
| `v26/w2/fixtures/**` | A | digest manifest、external test-ref bytes、生成夹具 | Lane A 独占 |
| `v26/w2/pgrx/**` | B | executor / loader / lifecycle instrumentation | Lane B 独占 |
| `v26/w2/components/**` | C | probe WAT/WIT/artifacts/probe contract | Lane C 独占 |
| `v26/w2/harness/**` | C | scratch driver、target/observer、comparator、known-reuse driver | Lane C 独占 |
| `v26/w2/evidence/**` | 运行产物 | 逐 case JSON 与 summary | 只能由 gate 运行写入 |
| `v26/w2/run_checks.py` | C | gate 入口 | Lane C 独占 |
| `v26/w2/README.md` | 协调者 | 本文件 | 协调者主干；lane 只追加各自小节 |

禁止修改：`v26/z3/**`、`v26/z4/**`、`v26/contracts/**`、`v26/designs/**`、根 `pyproject.toml`/`uv.lock`。禁止联网安装依赖；Python 一律 `uv run --frozen`；cargo 离线并复用 Z3 vendor/lock 模式；PostgreSQL 只使用 scratch 副本，绝不写 `../pgembed` 安装目录。

计划 §8/§10 中的 `catalog/`、`executor/`、`probes/` 是本 spike 的逻辑角色名；本次 owner 指令把物理实现分别放在 `sql+fixtures`、`pgrx`、`components+harness`。该映射不改变任何 case、证据、四态或 trust-chain 语义。

---

## 2. 跨 lane 接口冻结

### 2.1 Probe ABI 与 artifacts

Lane C 冻结并拥有 `v26/w2/components/probe-contract.json`。未经协调者确认不得静默变更。

- spike-local ABI version：精确字符串 `w2-pgagent-fiber-step-v1`。
- positive component 的 WIT export 形状：唯一 export `step: func(input: list<u8>) -> list<u8>`；**零 import**。
- state-probe 输入严格 9 bytes：`input[0]=0x01`，`input[1..8]` 为计划 §6.1 的 marker8。
- state-probe 输出严格 66 bytes，布局逐字节按计划 §6.1。
- positive artifact 建议文件名：`v26/w2/components/artifacts/w2-state-probe.component.wasm`。
- host-import negative artifact 建议文件名：`v26/w2/components/artifacts/w2-host-import-negative.component.wasm`；它与正例同形状但带至少一个 world-level import。
- probe contract 必须包含每个 artifact 的 SHA-256、字节数、WAT/WIT source digest、构建命令/工具版本、imports/exports inventory digest，以及 handle 暴露可行性结论。

### 2.2 Lane B executor SQL 接口

Lane B 在 `v26/w2/pgrx/` 实现 pgrx 扩展，扩展名建议 `w2_pgrx`。对 harness 暴露的 spike-only 观测入口冻结为：

```sql
w2_execute_step(
  artifact_digest text,
  execution_id text,
  attempt integer,
  step_label text,
  abi_version text,
  input bytea,
  budget_context jsonb
) returns jsonb
```

说明：这是 W2 观测包装，不是生产 API。返回值必须至少包含：

- `schema_version`、最终 `status`、`failure_stage`/`failure_class`；
- `deserialize_attempted`、`guest_entered`；
- `output_hex`（成功时）、`typed_error`（适用时）、`fuel_consumed`、`budget_usage`；
- `validated`：artifact/source/cwasm digests、runtime/catalog fingerprint 与 compiler options、approval/attestation IDs、builder identity、cache key/cache hit/validation generation、`byte_validation_token`；
- `events`：按因果顺序排列的 loader 与 lifecycle 事件；每个事件带 `event_seq`、`phase`、`result`、`execution_id`、`attempt`、`step_label`、适用的 `store_id`/`instance_id`、artifact/cwasm/engine/cache 坐标。loader 事件必须形成精确 A→D 顺序前缀并在首个失败阶段停止；不得只写最终状态。每个 reached stage 必须带 declared/actual digest、查询计数或精确 tuple；unreached stage 不得伪造 success 事件。`cache_hit=true` 时也必须先完成当次 A–D catalog 坐标验证，事件应写 `cache_validate_hit`/validation generation，不得谎称发生新 deserialize；`deserialize_attempted` 只描述当次是否把 bytes 交给 deserializer。

`budget_context` 必须验证 logical-schemas-v2 的 13 个必填字段且 fuel 有限；缺项或非有限 fuel 在 admission 阶段关闭执行。capability 上下文必须是 zero-import 所需的显式空能力集。生产角色/GRANT/RLS 仍为 missing，W2 只记录 scratch 调用身份。

wasmtime 44 的 component `Instance` 是由 Store 拥有的轻量句柄；Rust 句柄退休不等于独立销毁实例。W2 冻结如下诚实映射：每个 Store 至多实例化一个 component instance；guest exit 后不再使用该 instance；释放顺序事件按 `instance_drop_begin` → `store_drop_begin` → 实际 drop Store（其所有权语义回收 instance/store 状态）→ `instance_drop_end` → `store_drop_end` 记录，并在事件附加 `teardown_model='wasmtime-store-owned'`。这不是独立 instance deallocation API 的证明；该 spike-local 映射必须写进 evidence 与 deviation ledger。若实现无法保证每 Store 至多一个 instance 或无法在 store drop 后确认不再使用，对应释放格记 `missing`。

Lane B 另提供 test-only known-reuse 控件入口（由 Lane C 驱动，但不是候选 fresh path）：

```sql
w2_known_reuse_control(
  artifact_digest text,
  input1 bytea,
  input2 bytea
) returns jsonb
```

该入口显式绕过候选 fresh-instance 规则，在同一 Store/Instance 连续调用同一 probe 两次；不得写 receipt，不得被 `w2_execute_step` 使用。返回两次完整原始输出、reuse flag、同一 `store_id/instance_id` 证据与控件内部事件。Lane C 必须逐类（memory/global/table/handle）独立比较 inherited marker；只给聚合 `inherited=true` 不足以证明探针敏感性。handle 比较必须以存活 owned handle 的 `resource.rep` 读回为依据，不得用保存的 numeric tag 或 global/table 冒充。若任一类未检出继承，该类及依赖它的 fresh-state cells 记 `missing`。

### 2.3 Trust-chain fixture 生成接口

Lane A 拥有 catalog 与 fixture 生成，但必须从以下来源读取输入，不得手工复制 digest：

1. `v26/w2/components/probe-contract.json`（Lane C）；
2. `v26/w2/pgrx/runtime-manifest.json`（Lane B），其中含 spike-local `engine_fingerprint`、`compiler_options_digest`、输入清单、manifest digest 与「非生产」标识；
3. Lane B 提供的离线 cwasm 编译工具。命令形状冻结为：

   ```bash
   CARGO_NET_OFFLINE=true RUSTUP_AUTO_INSTALL=0 \
   rustup run 1.96.0 cargo run --manifest-path v26/w2/pgrx/Cargo.toml \
     --bin w2_cwasm_compile -- <input-component.wasm> <output.cwasm>
   ```

   该工具必须使用与 runtime 完全相同的 wasmtime crate/version/Config 坐标序列化 cwasm。Lane A 可以调用该工具读取 positive component source bytes，并把生成的 cwasm 写到 `v26/w2/fixtures/**`；Lane B 不直接写 Lane A 目录。

权威 DDL `v26/contracts/schema/0002_pgagent_wasm_catalog.sql` 只能原样加载，禁止复制后修改。external test-ref 只是 scratch 夹具，生产 external-ref 语义仍 missing。resolver 冻结为：harness 每次运行把 Lane A 生成的 external tree 复制到 run-private scratch root，启动 postmaster 前设置 `W2_FIXTURE_ROOT` 为该绝对路径；catalog 中的 ref 是替换后的绝对路径。executor 只接受 lexically 位于该 root 下、无 `..`、非 symlink 的 regular file，并直接对本次 open/read 得到的 byte buffer 计算 digest；不得在检查路径后重新打开另一条路径，也不得由 resolver 按 digest 自动纠错。若无法用 pinned stack 实现 nofollow/regular-file 检查，必须在 evidence/deviation 中明示该限制而不是冒充生产安全。

### 2.4 Harness / evidence 接口

Lane C 的 `run_checks.py` 固定入口：

```bash
uv run --frozen python v26/w2/run_checks.py
```

每次运行必须使用新 `run_id`，逐 case 写 `v26/w2/evidence/<run-id>/<case-id>.json`，并可写 `summary.json`。stdout 末尾输出 `RESULT PASS` 或 `RESULT FAIL`；exit 0 仅表示本次声明的 W2 gate 检查全绿。

Harness 必须：复制 scratch PostgreSQL 18.4；私有 socket；target/observer 双连接；离线 build/install extension；加载权威 `0002` DDL；执行 Lane A fixture SQL；机器比较 W2-POS-01、W2-ZI-01、W2-01A/B、W2-02A/B/C、W2-03A/B/C、W2-04A/B/C/D 的必需 cells。证据四态严格为 `pass/fail/not-applicable/missing`；必需格的 `missing` 或以 `not-applicable` 顶替必跑项必须使 gate 红。

### 2.5 Input/output commitment spot check

`input_hash` 的生产级跨 attempt 幂等语义不由 W2 关闭；但 receipt 中的 W2 fixture 值仍必须有明确、可复算、域分离的 spike-local preimage。冻结为 canonical CBOR array 的 SHA-256：

```text
[
  "pgagent-w2-input-hash-spike-v1",
  "execute_step",
  artifact_digest,      ;; CBOR text
  abi_version,          ;; CBOR text
  input_bytes,          ;; CBOR bytes，完整原始输入
  []                    ;; W2 zero-import slice 无 target/generation/pin 绑定；显式空数组
]
```

该公式只覆盖 W2 可绑定的事实：操作、制品/ABI 坐标、完整输入 bytes，并显式记录本 slice 无 target/generation/pin。它不得被引用为生产 `input_hash` 合同；生产幂等身份仍是 missing。Lane B 在 receipt 写入时计算；Lane C 用独立 Python 实现重算并比较。

`output_hash` 的 W2 fixture 级 preimage 必须按 logical-schemas-v2 §7.3 精确 canonical CBOR：

```text
["pgagent-envelope-cbor-v1", "pgagent-output-hash-schema-v1", [branch, body]]
```

成功 result 使用 branch `0`、body 为恰含 `result` 键且 payload 是 guest 输出 bytes 的 map。Lane B 在 receipt 写入时计算；Lane C 用独立 Python 实现重算并比较。严禁把 output bytes 直接 SHA-256 后冒充合同 hash。

---

## 3. 当前运行方式与证据索引

正式复现命令（仓库根）：

```bash
uv run --frozen python v26/w2/run_checks.py
```

最终实测（2026-12-05）：

- stdout 末尾：`RESULT PASS`
- exit code：`0`
- run id：`w2-20261205T030153Z-27505x711000`
- evidence root：`v26/w2/evidence/w2-20261205T030153Z-27505x711000/`
- summary：`pass=66, fail=0, not-applicable=0, missing=0`
- red cases：无

逐 case 结果：

| case | cells | state |
|---|---:|---|
| W2-POS-01 | 7/7 pass | pass |
| W2-ZI-01 | 4/4 pass | pass |
| W2-01A | 2/2 pass | pass |
| W2-01B | 5/5 pass | pass |
| W2-02A | 2/2 pass | pass |
| W2-02B | 5/5 pass | pass |
| W2-02C | 5/5 pass | pass |
| W2-03A | 5/5 pass | pass |
| W2-03B | 5/5 pass | pass |
| W2-03C | 4/4 pass | pass |
| W2-04A | 6/6 pass | pass |
| W2-04B | 7/7 pass | pass |
| W2-04C | 5/5 pass | pass |
| W2-04D | 4/4 pass | pass |

四向量结论：

| 向量 | 状态 | 证据要点 |
|---|---|---|
| 制品/cwasm/build 坐标信任链篡改 fail-closed | pass | W2-01A/B、02A/B/C、03A/B 全部在对应阶段拒绝；`deserialize_attempted=false`、`guest_entered=false`、receipt delta 0；W2-03C malformed bytes 在 deserialize fail-closed |
| zero-import / 封闭 ABI | pass | W2-POS-01 imports empty；W2-ZI-01 host-import/unknown-export negative 在 ABI 阶段拒绝 |
| fresh Store/Instance 与四类状态 freshness | pass | W2-04A/B/C 每 step/attempt 独立 Store/Instance，memory/global/table/handle 初值无继承；W2-04B attempt1 rollback residual receipt rows=0 |
| known-reuse sensitivity control | pass | W2-04D 显式复用同一 Store/Instance 时 memory/global/table/handle 四类全部检出继承，且 control 不写 receipt |

协调者独立复核：W2-POS-01 的 spike-local canonical-CBOR `input_hash` 重算值 `36eabe2875974719091f0eaee212c3143b73db890bf83bce4cdccabea6ad0ba9`，与 executor result 和 persisted receipt 一致；output_hash 已由 harness 的独立 canonical-CBOR recomputation 比对通过。

关键哈希：

- positive component SHA-256：`aa460cb246576821a21dc3634f01600484494399d89ca71af20bd476d1badf34`
- positive artifact digest：`a0b1d7973d8a64b7333d748d3a0aa3cce87b327146001527df6da54f7e3fcef1`
- catalog coordinates SHA-256：`4e6e5b48aa797f928ef40e80fa10a18d536f87b9a04f9f90c1163b46b59ba2c9`
- runtime manifest SHA-256：`4dd0a2368e5853741f72e70a10d75e0a16149eea9e2e5a8f55d9880ba2d5c5ea`

历史上保留三轮真实红 run（`w2-20261205T023944Z-63002x786000`、`w2-20261205T024109Z-66824x118000`、`w2-20261205T024206Z-69744x724000`）作为首轮否决/修复证据；最终结论仅以本节 green run 为准。详见 deviation ledger。

---

## 4. Missing 清单

正式 green run 中，本次声明并分配的 W2 cells 没有机器态 `missing`（66/66 pass）。但这只表示 **W2 spike gate** 绿；以下生产语义仍未关闭，必须作为后续 missing/风险承接，不得被本次 green 覆盖：

1. 生产 `artifact_digest` 派生公式、descriptor canonicalization、closed schema binding。
2. 多 approval 选择规则、approval 状态机、生产 `build_policy_digest`。
3. 生产 canonical `engine_fingerprint` / `compiler_options_digest` 输入全集；本次只使用 spike-local runtime manifest。
4. 生产 external `source_ref/cwasm_ref` resolver、不可变性、访问控制、GC；本次 external refs 是 run-private scratch fixture。
5. 生产角色/GRANT/RLS 与 `execute_step` 直调权限边界。
6. production envelope/output_hash vectors、typed-error 分支及完整 failure-class matrix。
7. cancel、statement timeout、FATAL、nested/reentry、threaded worker fibers、OOM/fuel exhaustion。
8. host import/capability、resource transfer、host handle 或跨 component instance handle 的生命周期；本次 handle 仅是 zero-import component 内部资源探针。
9. 独立 instance deallocation API；wasmtime 44 中 `Instance` 是 Store-owned 轻量句柄，W2 只证明 spike-local store-owned teardown 映射。
10. 生产跨 attempt idempotency `input_hash` 输入全集；W2 只使用显式 spike-local preimage 做 fixture spot check。

---

## 5. Lane 小节

### Lane A · catalog / fixtures

已交付并使用：`v26/w2/sql/generate_fixtures.py`、SQL 模板、catalog coordinate manifest、19 个 generated payload、positive/tamper external fixture bytes。Lane A 自身的接口/生成说明见 `v26/w2/sql/README.md` 与 `v26/w2/fixtures/README.md`。fixtures 从 probe contract、runtime manifest 与 Lane B offline cwasm compiler 输出派生；authoritative `0002` DDL 原样加载，未修改。最终 `catalog-coordinates.json` SHA-256：`4e6e5b48aa797f928ef40e80fa10a18d536f87b9a04f9f90c1163b46b59ba2c9`；`manifest.json` SHA-256：`95327e1d213c34d64721ee056b121c81328912763e45dd564d859b3cd2f3d583`，覆盖 19 个 emitted payload，且不包含不可能稳定嵌入的 self-entry。若 Lane B/C 的 probe contract、component bytes 或 runtime manifest 之后再变，必须重跑 generator 后才能把新输入视为冻结。

### Lane B · pgrx executor

已交付并使用：`v26/w2/pgrx/` spike extension 与 offline cwasm compiler helper；Lane B 自身架构、验证和限制说明见 `v26/w2/pgrx/README.md`。实现 admission、artifact/source、approval、build coordinates、cwasm bytes、attestation、cache validation、fail-closed deserialize、closed ABI/zero-import validation、fresh Store/Instance execution、receipt write 与 test-only known-reuse control。最终 `src/lib.rs` SHA-256：`318570a4c3e9597db5618314d60816b0346568b82abb7e53d6f4c2ea75ddc61c`；`runtime-manifest.json` SHA-256：`4dd0a2368e5853741f72e70a10d75e0a16149eea9e2e5a8f55d9880ba2d5c5ea`。Lane B 另完成 offline `cargo check`、4/4 unit tests、cwasm 重编译字节等价和 scratch typed-error smoke；这些补充验证不替代 authoritative gate。wasmtime `Instance` teardown 是 store-owned spike-local 映射，不是独立 deallocation 证明。

### Lane C · probes / harness / gate

已交付并使用：positive state probe、host-import/unknown-export negatives、probe contract、known-reuse control driver、scratch harness、comparator、evidence writer 与 `run_checks.py`。positive probe 输入 9 bytes、输出 66 bytes；handle 是 component 内部 resource 的真实 probe，不是 table/global 冒充。最终 gate 见 §3。

### 协调者收尾工件

- `docs/reviews/v26-w2-conformance-matrix-2026-12-05.md`：已按最终 run 回填，66/66 pass。
- `docs/reviews/v26-w2-deviation-ledger-2026-12-05.md`：已登记 spike 限制、生产 missing、首轮红 run 与 W3 交接风险。
- 本次遵守用户约束：未 stage、未 commit、未 push。

---

## 6. W3 最可能踩的坑

1. 把 W2 spike-local runtime manifest 误当成生产 canonical fingerprint 输入全集。
2. 把 store-owned teardown 事件误读成独立 instance deallocation API。
3. 把 zero-import component 内部 resource probe 外推到 host handle/resource transfer。
4. 在开放 import/capability 后仍沿用本 probe 的 freshness 结论。
5. 用 fixture 唯一 approval 的结果覆盖生产 approval 选择/状态机/policy digest。
6. 忘记 external refs 只是 scratch fixture；生产 resolver/GC/权限不可继承。
7. typed-error/cancel/timeout/FATAL/reentry/threaded fibers/OOM 没有 evidence；W3 必须显式设计故障窗口。
