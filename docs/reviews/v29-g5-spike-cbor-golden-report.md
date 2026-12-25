# V29 G5 CBOR-GOLDEN spike report

| 项 | 值 |
|---|---|
| 日期 | 2026-12-25 |
| Spike | `CBOR-GOLDEN` |
| 候选 profile | `v29-cbor-profile-v1`（candidate，未冻结） |
| 测试 schema | `synthetic-envelope-v1`（test-only，不是 V29 envelope） |
| Source HEAD | `6eb59089f0d422aebb1739b7ae87610e4020f961` |
| 结论 | **GO（spike-level）** |
| 结论边界 | 只关闭 CBOR-GOLDEN 实验问题；不冻结 profile，不修改 G0/G5 实现，不修改 protected lane，不 commit/push |

本轮只写 `v29/.scratch/g5-spikes/cbor-golden/**` 和本报告。未编辑 `docs/designs/v29-g0/**`、`docs/reviews/v29-g0-reference-freeze.md`、`_shared/`、`_integration/`、`v29/wasm/**`、`v29/migrations.py`、`v29/contracts/**`、`v29/cordis/**`、`v29/exec/**`、`v29/runtime/**`、`v29/tests/**`、`v26/**`、`uv.lock` 或其它 lane。未联网，未使用真实 provider，未连接 PostgreSQL，未构建 wasm32 guest，未使用默认 Rust nightly。按用户直接指令执行，未创建 owner signoff、activation record 或任何审批层。

## 1. 范围与非范围

### 1.1 范围

- 建立独立的 `v29-cbor-profile-v1` 候选合同文本，定义严格确定性 CBOR 输入域、严格解码、确定性编码、资源限制和错误类别。
- 建立独立于 v26 六字段 envelope 的 synthetic envelope，用来验证 schema-aware canonical output 和 optional/default 语义归一。
- 建立正例、负例、等价组、非等价对和 rejected counterexample 组成的 golden corpus。
- 用两套独立实现验证：Python reference oracle（标准库）和 Rust host-style decoder/encoder（Rust 标准库，无第三方 crate）。两套实现不共享 canonical encoder。
- 验证正例 canonical bytes/digest 一致、负例全部拒绝且错误类别一致、canonical output 再解码重编码字节不变。
- 做两轮 clean reproduction，并保留原始 evidence 和 digest。

### 1.2 非范围

- 不是 v26 `pgagent-envelope-cbor-v1` 六字段 envelope 的升级，也不采用 v26 向量作为 V29 gate 答案。
- 不从 `canonical_json` 推导 CBOR，不把 JSON canonicalization 规则套到 CBOR。
- 不宣称等同 ACT dCBOR，不宣称与任何第三方 canonical CBOR 实现兼容。
- 不定义正式 V29 envelope schema；`synthetic-envelope-v1` 只证明归一机制。
- 不冻结 profile，不创建 G0 文件，不修改 `docs/reviews/v29-g0-reference-freeze.md`。
- 不决定最终 receipt/evidence digest 的 domain separation；本报告中的 `SHA-256(host canonical bytes)` 是 experiment-local 定义。
- 不测试 wasm32、wasmtime、pgrx、PostgreSQL、G5 executor、G6 guest build 或 G7 host imports。
- 不引入 owner signoff、activation record 或审批层。

## 2. Source HEAD 与工具链

- 实际 `git rev-parse HEAD`：`6eb59089f0d422aebb1739b7ae87610e4020f961`，与 `_shared/baseline.json` 一致。
- 工作区在 spike 开始前已有其它 lane 的修改/未跟踪文件；本轮没有编辑这些路径。`v29/.scratch/` 被 `.gitignore` 忽略。
- 本轮使用的工具链如下（`preflight.json` 记录）：

| 工具 | 实测版本 | 用途 |
|---|---|---|
| Python | CPython 3.14.6（`/opt/homebrew/opt/python@3.14/bin/python3.14`） | Python reference、harness、corpus authoring |
| Rust | `rustc 1.96.0 (ac68faa20 2026-05-25)` | Rust host-style implementation |
| Cargo | `cargo 1.96.0 (30a34c682 2026-05-25)` | 离线构建与测试 |
| Rust targets | `aarch64-apple-darwin` only | 不需要 wasm32；未安装 wasm32 |
| wasm-tools | `wasm-tools 1.263.0`（记录，未使用） | 本 spike 不需要 |
| PostgreSQL | 未使用 | 本 spike 不需要 |
| 网络/provider | 未使用 | 构建全部 `--offline --locked`，`CARGO_NET_OFFLINE=true` |

Rust 实现是 std-only crate，没有外部依赖；`Cargo.lock` 只有 159 bytes。`cargo +1.96.0 metadata --offline --locked --format-version 1 --no-deps`、`cargo +1.96.0 test --offline --locked`（10 tests）、`cargo +1.96.0 build --release --offline --locked` 均退出 0。默认 nightly 未被用于正式构建。

## 3. 候选 profile 规则

候选文本：`v29/.scratch/g5-spikes/cbor-golden/candidate/v29-cbor-profile-v1.md`（UTF-8、LF、无 BOM、固定结尾换行，15,244 bytes，SHA-256 `6d6ad3a2cc3d468866c2d065c4847fb500c8e1b63031f7692704ba98652e97c7`）。该 digest 是实际合同文件 bytes 的 SHA-256，不是渲染后 Markdown，也不是重新序列化 JSON 的 digest。

| 规则 | 候选行为 | 关键正例 / 负例 |
|---|---|---|
| unsigned integer | `0 .. 2^64-1`，major type 0，最短编码 | `pos-uint-0`、`pos-uint-23`、`pos-uint-24`、`pos-uint-255`、`pos-uint-256`、`pos-uint-65535`、`pos-uint-65536`、`pos-uint-2pow32-minus1`、`pos-uint-2pow32`、`pos-uint-2pow64-minus1` |
| negative integer | `-2^63 .. -1`，major type 1，`n = -1 - value`，最短编码；低于 `-2^63` 拒绝 | `pos-nint-1`、`pos-nint-24`、`pos-nint-25`、`pos-nint-256`、`pos-nint-257`、`pos-nint-2pow63`；`neg-nint-below-min`、`neg-nint-min-u64` |
| 最短编码 | integer 和所有 length 用最短形式；更宽形式拒绝 | 1/2/4/8 字节的 uint/nint 非最短例；`neg-nonshortest-bstr-len1-uint8`、`neg-nonshortest-tstr-len1-uint8`、`neg-nonshortest-array-len1-uint8`、`neg-nonshortest-map-len1-uint8` |
| byte string | definite length；任意 octet；空串允许 | `pos-bytes-empty`、`pos-bytes-simple`、`pos-bytes-nonutf8`；indefinite 负例 |
| text string | definite length；严格有效 UTF-8；不做 Unicode normalization | `pos-text-empty`、`pos-text-ascii`、`pos-text-utf8-2byte`、`pos-text-utf8-3byte`、`pos-text-utf8-4byte`、`pos-text-utf8-mixed`、`pos-text-nfd`；`neg-utf8-*` |
| array | definite length；元素递归；空数组允许 | `pos-array-empty`、`pos-nested-arrays-2`、`pos-depth-32-array`；`neg-indef-array` |
| map | definite length；key 必须是 text string；空 map 允许 | `pos-map-empty`、`pos-map-len-23`、`pos-map-len-24`、`pos-nested-maps-2`；`neg-indef-map`、`neg-map-key-*` |
| map key 排序 | 按已编码 key 的完整原始字节无符号字典序；不是裸 UTF-8 text 比较 | `pos-map-key-order-b-aa`、`pos-map-key-order-a-b-aa`、`pos-map-key-order-z-eacute`；`neg-map-order-*` |
| duplicate key | 在构建普通字典前检测并拒绝；不做 last-write-wins | `neg-dup-key-adjacent`、`neg-dup-key-nonadjacent`、`neg-dup-key-envelope-v`、`neg-env-dup-v` |
| indefinite length | byte/text/array/map 全部拒绝 | `neg-indef-bstr`、`neg-indef-tstr`、`neg-indef-array`、`neg-indef-map` |
| boolean/null | profile 数据模型包含 `false/true/null`，schema 决定字段是否允许；undefined 和其它 simple 拒绝 | `pos-false`、`pos-true`、`pos-null`；`neg-simple-undefined`、`neg-simple-16`、`neg-simple-32`、`neg-simple-255`、`neg-simple-break` |
| float | 所有宽度（half/single/double）拒绝，包括 NaN、±Infinity、-0.0 | `neg-float16-*`、`neg-float32-*`、`neg-float64-*` |
| tag / bignum | 所有 tag 拒绝；tag 2/3 单独归为 bignum reject | `neg-tag-0`、`neg-tag-1`、`neg-tag-32`、`neg-bignum-2`、`neg-bignum-3`、`neg-bignum-2-empty` |
| trailing / multiple top-level | 只允许一个顶层 item；多余字节和第二个顶层 item 拒绝 | `neg-trailing-two-uint`、`neg-trailing-envelope`、`neg-trailing-text`、`neg-trailing-two-items`、`neg-trailing-empty-array` |
| truncated | 声明长度/元素/key/value 未完成时拒绝 | `neg-trunc-empty`、`neg-trunc-uint8`、`neg-trunc-uint16`、`neg-trunc-uint32`、`neg-trunc-uint64`、`neg-trunc-bstr-content`、`neg-trunc-array-element`、`neg-trunc-map-value` 等 |
| unknown / missing / wrong type | envelope schema 闭集校验；未知字段、缺 required、错误类型/值拒绝 | `neg-env-unknown-field-*`、`neg-env-missing-v-*`、`neg-env-v-wrong-type-*`、`neg-env-x-wrong-type-*`、`neg-env-v-wrong-value-*` |
| resource limits | 输入 ≤ 1 MiB；容器深度 ≤ 32；总节点 ≤ 65,536（含 map key）；分配前检查声明长度/剩余预算 | 见 §6.3 精确边界表 |

完整规则表见候选 profile §2–§7；完整 case 列表见 `corpus/positive/*.json`、`corpus/negative/*.json`、`corpus/equivalent/envelope.json`。上述资源上限（1 MiB、depth 32、65,536 nodes）是实验候选上限，不是正式 V29 业务限制。profile-level `pos-false`/`pos-true`/`pos-null` 只验证格式层可表示；在 synthetic envelope 中 boolean 仅 `x` 允许，null 被拒绝（`neg-env-x-wrong-type-null`、`neg-env-v-wrong-type-null`、`neg-env-root-null`）。

## 4. Host canonicalization 流程

候选 profile 和两套实现使用同一流程：

```text
guest raw CBOR bytes
  -> resource / integrity gate（输入大小 <= 1 MiB）
  -> strict decode（最短编码、definite length、严格 UTF-8、key 类型/顺序/重复、类型检查）
  -> envelope schema validation（闭集字段、required v、类型/值）
  -> schema-declared semantic normalization（仅 synthetic envelope 的 x=false 默认省略）
  -> host deterministic encoding
  -> host canonical bytes
  -> SHA-256(host canonical bytes)
  -> 后续 receipt / evidence commitment
```

关键不变量：

- digest 输入必须是 host canonical bytes，不是 guest raw bytes。
- schema 只允许显式声明的语义归一；profile 本身不做语义归一。
- 不允许 last-write-wins、浮点转整数、修复无效 UTF-8、忽略未知字段、Unicode normalization。
- Store-local handle、pointer、resource index 不进入 canonical payload；synthetic schema 中 `handle`/`ptr` 字段作为未知字段拒绝。
- 对同一语义的合法等价输入，canonical bytes 和 digest 相同；非法编码不能进入等价关系集合。

Synthetic envelope 只声明一个归一：可选布尔 `x` 默认 `false`，canonical output 省略默认值。证据：

| Case | Raw input | Raw input SHA-256 | Host canonical | Canonical SHA-256 |
|---|---|---|---|---|
| `pos-env-v-only` | `a1617601` | `1a192210cda38666a0d04cb15e6afd2b27bc097c1bc872240329e11bbfb4c1cb` | `a1617601` | `1a192210cda38666a0d04cb15e6afd2b27bc097c1bc872240329e11bbfb4c1cb` |
| `pos-env-v-x-false` | `a26176016178f4` | `44645eaca84337f76b1c9a9d22a9ca0117de7e075997e3ffaeb213b17640019d` | `a1617601` | `1a192210cda38666a0d04cb15e6afd2b27bc097c1bc872240329e11bbfb4c1cb` |

这直接证明：raw guest bytes 不同，canonical digest 相同；`pos-env-v-x-false` 的 raw digest 与 canonical digest 不同，因此不能把 raw bytes 直接当 receipt/evidence digest。

等价组 `eq-env-default-x-false` 只包含 profile-canonical 输入 `a1617601` 和 `a26176016178f4`。以下“等价输入”被拒绝，不属于等价关系：

- `neg-env-nonshortest-v`：`a161761801` → `non_shortest_encoding`；
- `neg-env-dup-v`：`a2617601617601` → `duplicate_key`；
- `neg-env-map-order-x-before-v`：`a26178f4617601` → `map_key_order`。

## 5. Corpus 实际计数

Corpus 位于 `v29/.scratch/g5-spikes/cbor-golden/corpus/`，包含 7 个文件（含 README 和 error-categories.json）。根 manifest 记录的 corpus digest（按排序后的 `relative_path\0file_sha256\n` 计算）为 `2b8d46060058f2713b4fa9cbf971e0b0404f479273aa83b6d43b5549dae74b0f`。

| 类别 | 实际数量 |
|---|---:|
| positive profile cases | 57 |
| positive envelope cases | 3 |
| **positive total** | **60** |
| negative profile cases | 106 |
| negative envelope cases | 33 |
| **negative total** | **139** |
| **total cases** | **199** |
| manual golden cases | 174 |
| constructed-independent boundary cases | 25 |
| equivalence groups | 1 |
| equivalence group members | 2（引用 `pos-env-v-only`、`pos-env-v-x-false`） |
| non-equivalence pairs | 1（`neq-nfc-nfd`） |
| rejected counterexamples | 3 |

错误类别共 22 个，全部被负例覆盖；`corpus/error-categories.json` 是机器可读列表。两套实现对 199 个 case 的 accept/reject 结果为：60 accept、139 reject；199/199 agreement；199/199 expected match；60/60 positive roundtrip stable。

## 6. Python / Rust 一致性与关键边界

### 6.1 两套独立实现

| 实现 | 路径 | 说明 |
|---|---|---|
| Python reference oracle | `oracle/reference.py` | 只用 Python 标准库；独立 decoder/encoder；SHA-256 用 `hashlib` |
| Rust host-style | `rust/src/main.rs`、`rust/src/cbor.rs`、`rust/src/sha256.rs` | 只用 Rust 标准库；独立 decoder/encoder；独立 SHA-256 实现；无第三方 crate |
| Harness | `run.py`、`spike_common.py` | 构造输入 fixture、调用两套实现、比较结果；不包含 CBOR canonical encoder，也不调用任一待测实现来生成 expected canonical bytes |

Rust 的 SHA-256 通过已知向量自测（空串、`abc`、长向量），`cargo test` 共 10 tests 全部通过。两套实现没有共享同一 canonical encoder。基础 golden bytes 由人工写出；重复长度/资源边界由 `tools/build_corpus.py` / `spike_common.py` 的显式 recipe 构造（prefix + repeated payload、nested arrays、显式 map header），constructed case 的 expected canonical 是构造出的 canonical 输入本身，不是任一待测实现生成的。

### 6.2 一致性汇总

| 指标 | Python | Rust | 一致 |
|---|---:|---:|---|
| accepted | 60 | 60 | 是 |
| rejected | 139 | 139 | 是 |
| per-case accept/reject agreement | — | — | 199/199 |
| per-case expected canonical/error match | — | — | 199/199 |
| positive canonical roundtrip stable | — | — | 60/60 |
| error categories matched | — | — | 139/139 |
| equivalent group same canonical digest | — | — | 1/1 |
| non-equivalent pair distinct digest | — | — | 1/1 |
| rejected counterexamples rejected | — | — | 3/3 |

### 6.3 资源上限精确边界

| Case | Input bytes | 结果 | Canonical digest / error |
|---|---:|---|---|
| `pos-input-size-1MiB` | 1,048,576 | accept | `f42605e85c4b6bd2cf416d972b783c4bf4affad4f080e3b728d21a376124c6f3` |
| `neg-res-input-over-1MiB` | 1,048,577 | reject | `resource_input_size` |
| `neg-env-res-input-over-1MiB` | 1,048,577 | reject | `resource_input_size` |
| `pos-depth-32-array` | 33 | accept | `ee10086ce96c112894b1a0dd4ba8a17a20c9e1d3f1f61f860d2499928b445ee7` |
| `neg-res-depth-33` | 34 | reject | `resource_depth` |
| `pos-node-array-65535` | 65,538 | accept | `6972e76e1c71ec2d832f029f2c187150942d522cf3771925d45ec980f46252b5` |
| `neg-res-node-array-65536` | 65,541 | reject | `resource_node_limit` |
| `pos-node-map-32767` | 163,838 | accept | `4c4d6c815e203be07aa4ef08d58cab05029f872db774fc4fb0a55bad84ef8a21` |
| `neg-res-node-map-32768` | 163,843 | reject | `resource_node_limit` |
| `neg-res-node-array-declared-65536-truncated` | 5 | reject | `resource_node_limit`（节点预检查先于 truncated） |
| `neg-res-node-map-declared-32768-truncated` | 3 | reject | `resource_node_limit`（map key 计入节点） |

节点定义：每个解码 item 计 1 个节点，包括根、每个 map key、每个 map value。`pos-node-map-32767` 是 `1 + 2*32767 = 65,535` 个节点；`neg-res-node-map-32768` 是 `1 + 2*32768 = 65,537` 个节点。声明长度超预算的 truncated 输入在申请内存前被 `resource_node_limit` 拒绝。

### 6.4 其他关键边界

- unsigned/negative 边界：见 §3；正例全部通过，非最短编码和超范围负整数全部拒绝。
- 空 bytes/text/array/map：`pos-bytes-empty`、`pos-text-empty`、`pos-array-empty`、`pos-map-empty` 全部 accept。
- 多字节 UTF-8：`pos-text-utf8-2byte`、`pos-text-utf8-3byte`、`pos-text-utf8-4byte`、`pos-text-utf8-mixed` 全部 accept。
- Unicode 非归一：`neq-nfc-nfd` 比较 `pos-text-utf8-2byte`（NFC `62c3a9`）和 `pos-text-nfd`（NFD `6365cc81`）；canonical digest 分别为 `701813d6d5ac9e087e4b469881bd4bf116fee5027a3b7ea436d513b0d8049737` 和 `daf8719f463a8018c94c6e70fdef01d6358ca282c10e781a52be5923beaa8a8a`，两者不同。
- 长度编码边界：bytes/text/array 的 23/24/255/256 长度边界，bytes 的 65535/65536 边界，map 的 23/24 长度边界；全部 accept 且 canonical bytes 与构造输入一致。
- text key 顺序：`pos-map-key-order-b-aa`（`a261620062616100`）、`pos-map-key-order-a-b-aa`（`a361610161620262616103`）、`pos-map-key-order-z-eacute`（`a2617a0062c3a900`）均按完整编码 key bytes 排序，不是按裸文本排序。
- 多层容器：`pos-nested-arrays-2`、`pos-nested-maps-2`、`pos-nested-mixed-3`、`pos-depth-32-array` 全部 accept；depth 33 拒绝。
- 负例覆盖：每种整数宽度非最短编码、超范围负整数、indefinite string/array/map、重复 key、map 顺序错误、malformed UTF-8、float16/32/64、NaN/Infinity/-0.0、tag/bignum/undefined、未知字段/错误类型、多余尾部、截断、深度/节点数/输入大小超限。

## 7. 两轮 clean reproduction

两轮都在执行前清理 Rust target，构建日志显示实际 `Compiling`，不是缓存命中。命令和退出码：

```text
CARGO_NET_OFFLINE=true cargo +1.96.0 clean --manifest-path rust/Cargo.toml
  exit 0（Removed 194 files, 8.8MiB total）
python3 run.py all --run-id 20261225T125429Z-clean1
  exit 0
CARGO_NET_OFFLINE=true cargo +1.96.0 clean --manifest-path rust/Cargo.toml
  exit 0（Removed 194 files, 8.8MiB total）
python3 run.py all --run-id 20261225T125449Z-clean2
  exit 0
python3 run.py compare --left 20261225T125429Z-clean1 --right 20261225T125449Z-clean2 --out 20261225T125507Z-repro
  exit 0
python3 run.py verify --run-id 20261225T125449Z-clean2
  exit 0（verify 幂等：verification.json 前后 digest 均为 b74fbe5b197589fc2505a8ea0afaa1d66d34c15e738ba040bb6e840f546d9317，manifest.json 前后 digest 均为 8025d0ce24dc4abbc7d7c08374881848fdf640a93f6749efcf27f9f771bdbe9b）
```

`runs/20261225T125507Z-repro/reproduction.json` 的 checks 全部为 true；每轮 `verification.json` 的 `case_checks` 为 199/199 ok，`evidence_manifest_entries_verified` 为 445。

- `python_results_identical`：true
- `rust_results_identical`：true
- `comparison_identical`：true
- `summary_identical`：true（规范化投影；`summary.json` 文件 bytes 因 run_id/timestamps 不同而不同）
- `profile_identical`：true
- `corpus_identical`：true
- `rust_binary_identical`：true（两轮均为 `fae642feaaf1d9c7ab7db30f46d1ecebb19e14b1b7987fb357910c740637bc20`）
- `cargo_lock_identical`：true（`7c8087677ff01eedb8a0f5340d1dd01045c3e1958d8be53fdf211d3a0a8c3bc4`）
- `both_verdicts_go`：true

结论：`verdict = "reproduced"`。两轮 clean 构建的 Rust binary bytes/digest 一致，199 个 case 的 accept/reject、canonical digest、error category、等价组和非等价对结果一致。

另有一次初始运行 `runs/20261225T125354Z-round1`（使用已有 target 缓存，exit 0）；它不作为两轮 clean reproduction 的证据，目录保留未删。

## 8. 原始证据路径和摘要

### 8.1 根级候选与 manifest

| 路径 | bytes | SHA-256 |
|---|---:|---|
| `v29/.scratch/g5-spikes/cbor-golden/candidate/v29-cbor-profile-v1.md` | 15,244 | `6d6ad3a2cc3d468866c2d065c4847fb500c8e1b63031f7692704ba98652e97c7` |
| `v29/.scratch/g5-spikes/cbor-golden/candidate/synthetic-envelope-v1.md` | 3,715 | `ecf8f3288c844913f1b02423687c0343b9f19275e059e1cd632a6e73c9bf87f2` |
| `v29/.scratch/g5-spikes/cbor-golden/manifest.json` | 3,399 | `6abc690596fcc687eb846ce6eb4d4424962a342adaf93f81939c0e49ee6f0a50` |
| `v29/.scratch/g5-spikes/cbor-golden/rust/target/release/cbor-golden` | 491,696 | `fae642feaaf1d9c7ab7db30f46d1ecebb19e14b1b7987fb357910c740637bc20` |
| `v29/.scratch/g5-spikes/cbor-golden/rust/Cargo.lock` | 159 | `7c8087677ff01eedb8a0f5340d1dd01045c3e1958d8be53fdf211d3a0a8c3bc4` |

`manifest.json` 记录候选 profile 的实际文件 bytes digest、synthetic envelope digest、corpus 文件逐项 digest、corpus digest 和 case counts。corpus digest 覆盖 7 个 corpus 文件：`2b8d46060058f2713b4fa9cbf971e0b0404f479273aa83b6d43b5549dae74b0f`。

### 8.2 两轮 clean run 证据

每轮的 `manifest.json` 覆盖该 run 目录下除自身外的 446 个 evidence 文件（inputs、canonical、preflight、build、results、comparison、summary、verification）。`verification.json` 在自校验时跳过，以避免自引用；因此 `verification.json` 记录的 `evidence_manifest_entries_verified` 是 445。

| 路径 | bytes | SHA-256 |
|---|---:|---|
| `runs/20261225T125429Z-clean1/preflight.json` | 20,373 | `2d15438a253d6d692278d4ad4feaeb93714c6f7cba4de25abc77048fd1ddf7a7` |
| `runs/20261225T125429Z-clean1/build.json` | 4,969 | `9d8e71f156922631dab82575c4b03778310126e775485c8f93d973f9340aec38` |
| `runs/20261225T125429Z-clean1/results-python.json` | 251,935 | `39749ac6e9e360fabce3b3bca630b516a36be7c3678db86fb89486edec4ea1fe` |
| `runs/20261225T125429Z-clean1/results-rust.json` | 239,868 | `763b9f7f988db8b87535b74d6a709c6c60e893313839ef99dfee07e514f3e98f` |
| `runs/20261225T125429Z-clean1/comparison.json` | 638,331 | `68d83b3b81b4460c5d2aec58244105cbb03aaae03baee5d7b8be47ea117d1c54` |
| `runs/20261225T125429Z-clean1/summary.json` | 2,066 | `fde7831819a61ff1e8c8ea254324b322d2e911c852107d1005385d588b1f5e2a` |
| `runs/20261225T125429Z-clean1/verification.json` | 21,011 | `8049db9670e51db322e8079562868da6908e13040f69df3d660eaa88d0698d04` |
| `runs/20261225T125429Z-clean1/manifest.json` | 75,740 | `363f54b72ec2e11e89e1017fd24cf19dc507f0df6d4d48af8792e1f705f6eb67` |
| `runs/20261225T125449Z-clean2/preflight.json` | 20,373 | `9195e61d07baebe348eeeabe04fc555440b244c963a82bd119d7cee155818c78` |
| `runs/20261225T125449Z-clean2/build.json` | 4,969 | `4a63f8aba03ce9eb54086ee1fb32c8071ee09a7386f8d1d9d36d6f00b50016e6` |
| `runs/20261225T125449Z-clean2/results-python.json` | 251,935 | `7d2e5810b821ef5f8563b539e4efe8ac4e8a72e3a11c37dd98fae7e4b631962a` |
| `runs/20261225T125449Z-clean2/results-rust.json` | 239,868 | `f58faae538ed062b33087d229fa20e7627117ab6d3e0cc279b1c84936771b1c1` |
| `runs/20261225T125449Z-clean2/comparison.json` | 638,331 | `b31b6db94070807269ea9dad61934ab344cb8cc90f3f2e9e3fc1ac8486d174f4` |
| `runs/20261225T125449Z-clean2/summary.json` | 2,066 | `7169ceaf12be63f59b24aa1b05a1cae96513f6a9d1e82a9c71f0b3c8bcf8ba32` |
| `runs/20261225T125449Z-clean2/verification.json` | 21,011 | `b74fbe5b197589fc2505a8ea0afaa1d66d34c15e738ba040bb6e840f546d9317` |
| `runs/20261225T125449Z-clean2/manifest.json` | 75,740 | `8025d0ce24dc4abbc7d7c08374881848fdf640a93f6749efcf27f9f771bdbe9b` |
| `runs/20261225T125507Z-repro/reproduction.json` | 5,027 | `7256234e3b088cdd681461e4d74f66dc62f5234e6da3c43229da253e643d4e26` |
| `runs/20261225T125507Z-repro/manifest.json` | 316 | `613d04ad2b8d4929101f9e8bf0763797896a63021cf5550d2f3d1f8e290baa8c` |

`results-python.json`、`results-rust.json` 和 `comparison.json` 的逐 case 证据包含：case id、layer、input_len、input_sha256、status、canonical_len、canonical_sha256、error_category、canonical_path 和 roundtrip 结果。`manifest.json` 记录每个 input/canonical/evidence 文件的 bytes 和 SHA-256。

## 9. 总体判定

**GO（spike-level）。**

满足的退出标准：

- 独立候选 profile 文本和 synthetic envelope 已建立，profile 实际文件 bytes SHA-256 已计算。
- 两套独立实现（Python reference、Rust host-style）均完成严格 decoder/encoder；Rust 使用 std-only，离线构建；两套实现不共享 canonical encoder。
- 60 个正例全部 accept，canonical bytes/digest 与 expected 一致；60/60 roundtrip 稳定。
- 139 个负例全部 reject，错误类别与 expected 一致；199/199 两套实现一致。
- 等价组 `eq-env-default-x-false` 的 raw inputs 不同但 canonical bytes/digest 相同；非等价 NFC/NFD pair digest 不同；非最短/重复/乱序 counterexamples 全部拒绝且未进入等价集合。
- 资源上限精确边界覆盖：1 MiB、depth 32、node 65,536（含 map key），超限和预检查行为均有 case。
- 两轮 clean reproduction 的 normalized results、profile/corpus digests、Rust binary digest、Cargo.lock digest 全部一致；`verification.json` 幂等。

GO 的含义只限于本 spike 的实验问题：候选 profile 和 corpus 足以支持后续 G0 落位与 freeze 讨论。它不表示 profile 已冻结，不表示 V29 envelope schema 已定义，不表示 G5/G6/G7 实现已完成，也不表示最终 receipt digest 域已决定。

## 10. 对 G5 / G6 / G7 的影响

### G5

- G5 receipt/evidence digest 必须走 host canonicalization：guest raw CBOR → resource/integrity → strict decode → envelope schema validation → schema-declared normalization → host deterministic encoding → canonical bytes → digest。不得直接 hash guest raw output。
- G5 不得直接沿用 v26 `pgagent-envelope-cbor-v1`、`pgagent-output-commitment-cbor-v1` 或 `v26/w2/pgrx/src/cbor.rs` 的 profile/常量；必须等待 G0 冻结 `v29-cbor-profile-v1` 后再 port。
- G5 还需要定义正式 V29 envelope schema、receipt domain separation，以及与 `step_receipts`/G3/G4 identity 的映射；本 spike 的 synthetic envelope 不能直接当生产 schema。
- G5 可以把本 corpus 作为 candidate vectors 的来源，但在 profile 冻结和 G5 自身 gate 实跑前，不应把本报告当成 G5 通过证据。

### G6

- 两套独立实现和 199-case corpus 可作为 G6 guest CBOR fixture/验证方法的参考，尤其可用于检查不同语言 guest 的 canonical output。
- 本 spike 没有使用 wasm32、PostgreSQL、wasmtime/pgrx 或 guest build；Rust 1.96.0 只有 `aarch64-apple-darwin` target。G6 的 `wasm32-wasip2`/guest 构建与 reproducibility 缺口仍然存在，未被本 spike 关闭。
- G6 不得用本 spike 的 host Rust decoder 代替 guest 构建/锁定工具链证据；CBOR profile 通过不等于 G6 build gate 通过。

### G7

- G7 host import 的 CBOR payload 必须复用同一 host canonicalization 和 digest 边界；Store-local handle、pointer、resource index 不得进入 canonical payload。
- Synthetic schema 中 `neg-env-unknown-field-v-handle` 和 `neg-env-unknown-field-v-ptr` 作为未知字段拒绝，支持“handle/pointer 不进入 canonical payload”的方向，但 G7 仍需在 host-import 边界做实际 capability/reentry/authorization 测试。
- 本 spike 不测试 host imports、resource ABI、borrow/reentry、WASI、PG 错误边界或 cancel；这些仍是 G5/G7 的独立工作。

## 11. G0 落位建议

建议后续 G0 change flow 采用独立合同 artifact：

- profile 合同：`docs/designs/v29-g0/v29-cbor-profile-v1.md`，内容应与本轮 `candidate/v29-cbor-profile-v1.md` byte-identical（或明确记录修订后的新 digest）。
- vectors：`docs/designs/v29-g0/vectors/v29-cbor-profile-v1/`，包含 positive/negative/equivalent corpus 和 manifest。
- 更新 `docs/reviews/v29-g0-reference-freeze.md`，把 profile 实际文件 bytes 的 SHA-256 和 vector manifest digest 纳入 freeze index。
- digest 规则：对实际合同文件 bytes 计算 SHA-256（UTF-8/LF/no BOM/final newline），不对渲染后 Markdown 或重新序列化 JSON 计算。
- `synthetic-envelope-v1` 只作为 spike fixture，不建议作为 G0 合同 artifact；它只证明 default-omission 归一机制。
- 不把 v26 `pgagent-envelope-cbor-v1` 或 v26 golden vectors 直接当 V29 gate 答案；v26 材料只能作为历史参考。
- 本轮没有创建或编辑任何 G0 文件；以上只是落位建议。

## 12. 剩余阻塞与后续工作

- **G0 freeze 未发生**：`v29-cbor-profile-v1` 仍是 candidate；本轮没有修改 freeze index 或 G0 路径。
- **正式 V29 envelope schema 未定义**：`synthetic-envelope-v1` 不是生产 envelope；G5 需要单独定义字段闭集、required/optional/default 和 schema version。
- **receipt/evidence digest 域未定**：本 spike 的 `SHA-256(host canonical bytes)` 是 experiment-local；最终是否需要 domain prefix、与 `step_receipts`/evidence 字段如何绑定，仍需 G0/G5 设计。
- **G5 集成未做**：未接入 `step_receipts`、G3/G4 identity、admission/approval 或实际 PostgreSQL executor。
- **G6 guest 构建未做**：没有 wasm32 target、wasmtime/pgrx 或 guest 编译；G6 build/reproducibility gate 仍开放。
- **G7 host-import 边界未测**：没有 host import、resource ABI、reentry、WASI 或 capability 测试。
- **只比较了两套独立实现**：没有第三方 CBOR 库的 cross-check，也没有形式化证明；但两套实现共享的只是 profile 规则文本和错误类别合同，不共享 canonical encoder。
- **Corpus 仍是 candidate**：199 个 case 已覆盖任务要求的正/负/等价类别，但尚未进入 G0 freeze manifest，也未作为正式 V29 gate vectors 实跑。

## Appendix A — 实际命令与退出码

| 命令 | 退出码 | 结果 |
|---|---:|---|
| `git rev-parse HEAD` | 0 | `6eb59089f0d422aebb1739b7ae87610e4020f961` |
| `python3 --version` | 0 | Python 3.14.6 |
| `rustup run 1.96.0 rustc --version` | 0 | `rustc 1.96.0 (ac68faa20 2026-05-25)` |
| `cargo +1.96.0 --version` | 0 | `cargo 1.96.0 (30a34c682 2026-05-25)` |
| `rustup target list --installed --toolchain 1.96.0` | 0 | `aarch64-apple-darwin`（无 wasm32） |
| `/opt/homebrew/bin/wasm-tools --version` | 0 | `wasm-tools 1.263.0`（记录，未使用） |
| `cargo +1.96.0 metadata --offline --locked --format-version 1 --no-deps` | 0 | 离线 lock 解析成功 |
| `python3 tools/build_corpus.py` | 0 | 生成 57/3/106/33 cases，1 equivalence group |
| `python3 tools/refresh_manifest.py` | 0 | 写入 `manifest.json` 和 digests |
| `python3 run.py preflight` | 0 | 所有 preflight checks 通过 |
| `python3 run.py build` | 0 | 10 Rust tests 通过；release binary 生成 |
| `cargo +1.96.0 test --offline --locked` | 0 | 10 passed; 0 failed |
| `cargo +1.96.0 build --release --offline --locked` | 0 | release build 成功 |
| `CARGO_NET_OFFLINE=true cargo +1.96.0 clean --manifest-path rust/Cargo.toml` | 0 | 两次；每次 `Removed 194 files, 8.8MiB total` |
| `python3 run.py all --run-id 20261225T125429Z-clean1` | 0 | clean round 1：GO，verification ok |
| `python3 run.py all --run-id 20261225T125449Z-clean2` | 0 | clean round 2：GO，verification ok |
| `python3 run.py compare --left 20261225T125429Z-clean1 --right 20261225T125449Z-clean2 --out 20261225T125507Z-repro` | 0 | `verdict = reproduced` |
| `python3 run.py verify --run-id 20261225T125449Z-clean2` | 0 | verification ok；幂等 |
| `python3 run.py all --run-id 20261225T125354Z-round1` | 0 | 初始 cached-target run；不作为 clean reproduction 证据 |

## Appendix B — 关键 case 索引

- 正例 profile：`corpus/positive/profile.json`（57 cases）。
- 正例 envelope：`corpus/positive/envelope.json`（3 cases：`pos-env-v-only`、`pos-env-v-x-true`、`pos-env-v-x-false`）。
- 负例 profile：`corpus/negative/profile.json`（106 cases）。
- 负例 envelope：`corpus/negative/envelope.json`（33 cases）。
- 等价/非等价/拒绝反例：`corpus/equivalent/envelope.json`（group `eq-env-default-x-false`；pair `neq-nfc-nfd`；counterexamples `neg-env-nonshortest-v`、`neg-env-dup-v`、`neg-env-map-order-x-before-v`）。
- 错误类别：`corpus/error-categories.json`（22 categories，全部被负例使用）。
- 资源边界：`pos-input-size-1MiB`、`pos-depth-32-array`、`pos-node-array-65535`、`pos-node-map-32767`、`neg-res-input-over-1MiB`、`neg-env-res-input-over-1MiB`、`neg-res-depth-33`、`neg-res-node-array-65536`、`neg-res-node-map-32768`、`neg-res-node-array-declared-65536-truncated`、`neg-res-node-map-declared-32768-truncated`。
- 非最短整数：`neg-nonshortest-uint0-1byte` 到 `neg-nonshortest-nint65537-8byte` 等 21 个 case；非最短长度：`neg-nonshortest-bstr-len1-uint8`、`neg-nonshortest-tstr-len1-uint8`、`neg-nonshortest-array-len1-uint8`、`neg-nonshortest-map-len1-uint8`。
