# v26 W2 Lane B · pgrx executor / loader（spike）

日期：2026-12-05  
状态：Lane B spike 实现完成；当前跨 lane `run_checks.py` 可运行且已在最终 Lane B 代码上实测通过；**不是生产实现**

本目录是 Lane B 独占实现面。跨 lane 冻结接口以协调者 `v26/w2/README.md` 与计划 `docs/plans/v26-w2-trust-chain-plan-2026-12-05.md` 为准；本文件只记录 Lane B 的实现事实、偏差、已做/未做验证。Lane A catalog fixture 与 Lane C probe/harness/gate 现已存在；Lane B 不拥有、不修改那些路径。

## 1. 交付物

- `src/lib.rs` — pgrx 扩展 `w2_pgrx`：
  - `w2_execute_step(artifact_digest text, execution_id text, attempt integer, step_label text, abi_version text, input bytea, budget_context jsonb) returns jsonb`；
  - test-only `w2_known_reuse_control(artifact_digest text, input1 bytea, input2 bytea) returns jsonb`；
  - SPI catalog 读取、A–F fail-closed validation、backend-local verified Component cache、每调用 fresh Store/Instance、fuel/ResourceLimiter、typed outcome/error commitment、receipt 写入与 lifecycle events。
- `src/bin/w2_cwasm_compile.rs` — 离线 cwasm compiler binary，使用与 runtime 相同的 `src/runtime_config.rs`。
- `runtime-manifest.json` + `src/runtime_manifest.rs` — spike-local runtime/compiler 坐标清单与启动时自校验；生产 canonical fingerprint 明确 `missing`。
- `src/cbor.rs` — W2 所需封闭 canonical CBOR preimage encoder。
- `src/util.rs` — SHA-256/hex/canonical JSON 辅助。
- `Cargo.toml`、`Cargo.lock`、`.cargo/config.toml`、`vendor/` — 按 Z3/Z4 模式的离线 cargo 单元；三者必须一起变更/审计。
- `w2_pgrx.control` — extension control。

## 2. 冻结坐标与 runtime manifest

当前 `runtime-manifest.json` 自校验值：

```text
engine_fingerprint      f002258d1b3049e045f0bb4e991db5178e6135776ba723879011a26d87a10ffe
compiler_options_digest 1f1eb8de865d8989257ffb471e1935a5a673ab38c0f5e22468c5ba730808d752
manifest_digest         696f578965050489f29f64b8e2913b79c7d21ed7c9e33ac49e9955f7915350cb
```

这些只是 spike-local 坐标。manifest 明确记录：

- Rust toolchain `1.96.0-aarch64-apple-darwin`；
- PostgreSQL `18.4`、pgrx/cargo-pgrx `0.19.1`；
- wasmtime crate exactly `44.0.0`，`default-features=false`，请求 `runtime,cranelift,component-model`；
- runtime 与 compiler 共用 Config：consume fuel、Cranelift、max wasm stack 524288、macOS mach ports off、signals-based traps off、epoch interruption off；
- cwasm producer `Engine::precompile_component`，runtime consumer `Component::deserialize`；
- `non_production=true`、`production_canonical_fingerprint_status="missing"`。

extension 每次执行先在 backend 内 parse 嵌入 manifest 并按 manifest 内公式重算三个 digest；不匹配则 admission 前返回 `host_error/runtime_manifest_invalid`。公式是 spike-local 可证伪规则，不声称是生产 canonical engine fingerprint。

## 3. cwasm 编译命令

冻结命令形状：

```bash
CARGO_NET_OFFLINE=true RUSTUP_AUTO_INSTALL=0 \
rustup run 1.96.0 cargo run --manifest-path v26/w2/pgrx/Cargo.toml \
  --bin w2_cwasm_compile -- <input-component.wasm> <output.cwasm>
```

实现事实：compiler binary 通过 `#[path = "../runtime_config.rs"]` 编译同一份 Config 源文件，不复制选项；它不做 ABI 准入判断，只对输入 component 执行 wasmtime precompile/serialize。Lane A 可使用该工具生成 fixture cwasm；Lane B 不写 Lane A 目录。

## 4. 执行路径实现顺序

`w2_execute_step` 的候选路径按因果顺序执行：

1. admission：artifact digest 形状、execution id 可规范化为 hyphenated lowercase UUID、attempt ≥1、abi 非空、`budget_context` 恰好 13 个必填字段、deadline 有限且未过期、input bytes cap、fuel 为有限 `uint64`；capability 观测固定为空集；
2. A `artifact_source_verify`：SPI 读取 `pgagent_wasm.artifact`，inline/external-test-ref 恰一，直接读取本次 byte buffer 并重算 SHA-256，与 declared `source_digest` 比较；
3. B `approval_resolve`：W2 fixture 内要求恰好一个 approval，记录 policy 与 approved builder identity；
4. C `build_coordinate_verify` + `cwasm_bytes_verify`：按 `(artifact_digest,runtime engine_fingerprint,runtime compiler_options_digest)` 查 build，读取本次 cwasm bytes 并重算 SHA-256，与 declared `cwasm_digest` 比较；
5. D `attestation_verify`：查 exact `(artifact,engine,compiler,cwasm)` attestation，要求恰好一个并连接同一 approval/builder；
6. cache validation：只有 A–D 当次成功后才查 backend-local cache；cache key preimage 明确包含 cwasm digest、engine fingerprint、compiler options digest；命中时 `deserialize_attempted=false`、`validation_source="verified_cache"`，未命中才进入 E；
7. E `cwasm_deserialize`：只对当次验证 bytes 调用 unsafe `Component::deserialize`；任何 wasmtime error fail-closed，不回退编译；
8. F `abi_validate`：imports 必须为零；exports 必须恰好一个 `step: func(input: list<u8>) -> list<u8>`，且 ABI version 必须精确等于 `w2-pgagent-fiber-step-v1`；
9. G/H/I execution lifecycle：每个通过 F 的调用创建新 Store/Instance，安装 fuel 与 ResourceLimiter，bind `step`，只有一次 guest call；
10. guest exit 后按冻结诚实映射记录 `instance_drop_begin -> store_drop_begin -> drop Store -> instance_drop_end -> store_drop_end`，事件带 `teardown_model="wasmtime-store-owned"`；
11. 只有已经 `guest_enter` 的 outcome/typed error 才计算 commitment 并写 `step_receipt`；A–F 或 pre-guest 失败不写 receipt。

事件是 backend 进程内单调 `event_seq`，并携带 execution/attempt/step_label/backend pid/start token、artifact digest、runtime fingerprints。`cache_hit=true` 路径仍重新执行 A–D catalog validation；cache 只是 immutable Component 的 backend-local read-only reuse。

## 5. Hash / receipt 事实

W2 spike `input_hash` 使用协调者 README §2.5 的 canonical CBOR array：

```text
["pgagent-w2-input-hash-spike-v1", "execute_step",
 artifact_digest, abi_version, input_bytes, []]
```

`output_hash` 使用 logical-schemas-v2 §7.3：

```text
["pgagent-envelope-cbor-v1", "pgagent-output-hash-schema-v1", [branch, body]]
```

成功 branch 0 body 为 `{"result": output_bytes}`；typed error branch 1 body 为恰含 `code/detail` 的 map。实现只编码这些封闭形状；`code` 只产生于合同闭枚举（本路径实际可产生 `guest_trap`、`budget_exhausted`、`capacity_denied`）。没有使用 output bytes 的裸 SHA-256。

receipt 在 caller transaction 内通过 SPI `INSERT ... RETURNING` 写 `pgagent_wasm.step_receipt`，列坐标全部来自当次 validated chain；`output_commitment_contract` 精确为 `pgagent-output-commitment-cbor-v1`。写入结果必须恰好一行，否则返回 `host_error/receipt_write_failed`，不把 duplicate precheck 或未插入冒充成功 receipt。rollback 时 receipt 随 caller transaction 消失；这是 PostgreSQL 事务语义，不是额外实现声称。

`budget_usage` 是 spike projection，不是 C4 封闭 usage schema：zero-import 下 host SQL 三项固定 0；wall-clock/compile/instantiation 的对抗性强制不属于 W2 关闭范围；serialization bytes 当前记录 output commitment preimage 长度并显式给出 cap 观测位。canonical JSON 写入前检查 1024 字节帽。

## 6. External test-ref resolver

实现按冻结接口读取 postmaster 环境变量 `W2_FIXTURE_ROOT`：

- 未设置、空、非绝对或含 `..` 时 external ref 不可用；
- catalog ref 必须是 harness 替换后的绝对路径（允许 `file://` 前缀形式）且 lexically 位于该 root 下；
- 拒绝任何 `..`、root 本身、symlink component、非 regular file；
- digest 直接对本次 `open/read` 得到的 buffer 计算，不做 digest 自动纠错。

诚实限制：Rust std 没有 `openat2/RESOLVE_NO_SYMLINKS`；实现做 lexical containment 与逐 component `symlink_metadata` 检查后再对同一路径读一次，但并发文件系统替换仍有 TOCTOU race。该限制是 spike deviation，不是生产 external-ref resolver 安全证明。

## 7. Store/Instance 与 cache 边界

wasmtime 44 的 component `Instance` 是 Store-owned lightweight/Copy handle。实现不谎称 Rust handle release 是独立 instance deallocation：

- 每个 Store 至多 instantiate 一个 component instance；
- 每 step/attempt 单调分配新的 backend-local `store_id/instance_id`；
- guest exit 后不再使用该 instance；
- 真正状态回收归因于 Store drop；
- `w2_execute_step` 从不复用 Store/Instance；
- Engine 与 immutable Component cache 可以 backend-local 复用，但每次先完成 A–D catalog validation。

`w2_known_reuse_control` 明确是 probe sensitivity control：同一 Store/Instance 连续 call 两次、返回两次原始输出和 reuse flag、绝不写 receipt。它不被候选路径调用，也不证明任何生产复用可接受。

## 8. Authoritative W2 gate 复跑事实

协调者/Lane C 的固定入口是仓库根：

```bash
uv run --frozen python v26/w2/run_checks.py
```

Lane B 在最终实现与最终本 README 文件就位后复跑该入口；stdout 末尾为 `RESULT PASS`，exit code 0，summary 四态计数为 `pass=66, fail=0, not-applicable=0, missing=0`，无 red cases。具体 run id/evidence 路径以当次 stdout 与协调者 root README/evidence index 为准；Lane B 不手工编辑 evidence JSON。该 gate 使用 Lane C harness 的 install-cache source digest；digest 覆盖 `v26/w2/pgrx/**` 非 target 文件，因此 Lane B 源码或文档变化不会静默复用旧 dylib。

这一结果只支持 W2 spike 的四态判断；不授权生产实现或启用，也不消除 §11 列出的 missing/deviation。

## 9. Lane B 自行 scratch 冒烟事实（pre-gate 自检）

在 Lane A/C 交付前，Lane B 曾用 `/tmp/w2-laneb-smoke` 的 scratch PostgreSQL 18.4 copy、copied `pg_config`、权威 `0002` DDL 和一个 **临时 z3-hello 改名导出的 ephemeral step component** 做过实现冒烟。该 component 不是 Lane C state probe，输出前缀仍是 `z3-hello:`；这些事实只证明 Lane B plumbing，不证明 W2 probe contract。authoritative gate 现已取代这些自检成为跨 lane 证据。

观察到的主要事实（最终代码局部改动后曾重新安装/复跑 positive/cache；详细命令见 §10）：

- `cargo pgrx install` 成功，生成 SQL 中两个函数签名与冻结 SQL 类型一致；pgrx 生成 `STRICT`/default volatile；
- positive inline chain：`status="ok"`、`guest_entered=true`、首轮 `deserialize_attempted=true`、输出 `z3-hello:abc`、receipt 恰好一行；fuel 观察值 382（仅该 ephemeral artifact/环境的样本事实）；
- 同一 psql backend 连续两次调用：第一次 cache miss/deserialize true，第二次 `cache_hit=true`、`deserialize_attempted=false`、`validation_source="verified_cache"`，且 `store_id/instance_id` 从 `(1,1)` 变为 `(2,2)`；
- external positive：`W2_FIXTURE_ROOT` 下 source/cwasm ref 均可读并执行；把 source 文件替换为不同 bytes 后，`artifact_source_verify/source_digest_mismatch`、`deserialize_attempted=false`、`guest_entered=false`；
- host-import negative（z3 host-import component 的临时链）：`abi_validate/nonzero_imports`、`deserialize_attempted=true`、无 store/guest event、receipt 差量 0；
- malformed cwasm negative：`cwasm_deserialize/cwasm_deserialize_failed`、无 instantiate/guest、receipt 差量 0；
- ephemeral trap component：`status="typed_error"`、code `guest_trap`、trap variant `UnreachableCodeReached`、receipt 写入；Python 独立重算 branch-1 output hash 与 receipt一致；
- fuel limit 10：typed code `budget_exhausted`、trap variant `OutOfFuel`、fuel consumed 10、receipt 写入；
- output cap 4 而输出 12 bytes：typed code `capacity_denied`、detail 记录 `output_len=12;limit=4`、receipt 写入；
- known-reuse control：两次 guest enter 使用同一 control store/instance，返回两次完整输出，receipt 差量 0；
- smoke 中独立 Python 按 §2.5/§7.3 重算 positive input/output hash，均与返回/receipt 一致。

这些冒烟不是必需 gate cells，不覆盖 Lane C marker8/state probe、target/observer 双连接、rollback matrix、DDL-negative matrix、双 backend matrix、正式 evidence JSON 或 comparator。

## 10. 已运行验证命令

Lane B 本地验证使用的主要命令形状：

```bash
CARGO_NET_OFFLINE=true RUSTUP_AUTO_INSTALL=0 \
rustup run 1.96.0 cargo check --locked --offline --all-targets

CARGO_NET_OFFLINE=true RUSTUP_AUTO_INSTALL=0 \
rustup run 1.96.0 cargo test --locked --offline --lib

CARGO_NET_OFFLINE=true RUSTUP_AUTO_INSTALL=0 \
rustup run 1.96.0 cargo pgrx install \
  --manifest-path /Users/wxl/Projects/pg-agent/v26/w2/pgrx/Cargo.toml \
  --pg-config /tmp/w2-laneb-smoke/pginstall/bin/pg_config
```

单元测试覆盖：empty success canonical CBOR 精确 bytes/hash、typed-error canonical CBOR 精确 bytes/hash、W2 input-hash canonical CBOR 精确 bytes/hash、嵌入 runtime manifest Rust 侧重算自校验。compiler smoke 还对同一输入连续两次生成 byte-identical cwasm。

## 11. 明确 missing / deviation / 不授权

- 生产 artifact_digest 派生公式、descriptor canonicalization/closed production schema：missing；Lane A 现有的是 spike-local fixture 公式，Lane B 只把 artifact digest 当作 catalog 坐标并记录 descriptor digest/text hash 与 jsonb object 事实；
- 多 approval 选择规则、approval 状态机、build policy 生产语义：missing；W2 fixture 要求恰好一个 approval；
- 生产 canonical engine fingerprint/compiler input 全集：missing；当前只有 spike-local manifest；
- 生产 external-ref 不可变性、访问控制、GC、防 TOCTOU：missing；
- 生产角色/GRANT/RLS/append-only enforcement：missing；scratch smoke 以 postgres superuser 执行；
- wall-clock deadline 在 guest continuous execution 中的 hard guarantee：明确不声称；当前 Config `epoch_interruption=false`，只验证 finite/future deadline 形状，fuel mandatory；cancel/timeout/FATAL/reentry 不由 W2 关闭；
- compile/instantiation time cap 的对抗性精确强制、serialization cap 的最终 C4 语义、内存/RSS 基线：W3/missing；W2 只记录 spike usage projection 与明显 input/output/fuel/memory/table 边界；
- host SQL budget 在 zero-import 下不可达，usage 三项为 0，不证明未来 host-import 路径；
- wasmtime Instance handle 不是独立 deallocation API；采用冻结的 store-owned teardown model，若 harness 无法接受该映射，对应格必须记 missing；
- query cancel、prior cancel、panic/longjmp 混合边界、nested/reentry、threaded worker fibers：不由本 Lane B spike 关闭；
- Lane C probe contract 已给出 zero-host-import internal component resource 的 handle feasibility 结论；Lane B 不重新解释该结论，也不用 table/global 冒充 handle。生产级 resource cleanup/deallocation 语义仍不在 W2 授权范围内。

本目录与上述冒烟不授权生产实现或启用、Q2 C1 批准、组合面生产验收、合同升版、host import 开放、external executor 开放或范围扩张。
