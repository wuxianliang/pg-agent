# V29 G5 resolver pin 报告（2026-12-26）

**任务基线：** `/Users/wxl/Projects/pg-agent`，HEAD `8d7e9eb`
**执行范围：** V29 G5 前置第 2 步：固定 resolver binary digest，补齐独立 expected/actual semantic resolution 证据。
**结论：** resolver source/binary pin 已完成；在同一 `aarch64-apple-darwin` host + Rust 1.99.1 + 离线 cargo cache 上两轮 clean release build 字节相同；新 resolver pin gate 通过（`cases=122`）。既有 G5 expected-contract / admission / trust-chain / role-audit / approval / registry gates 已切换到 `resolver_manifest.json` 固定的 resolver 并通过（`cases=20 / 354 / 92 / 339 / 71 / 61`）。D-G5-07 已关闭：`test_g5_role_audit.py` 与 `test_g5_approval.py` 不再读取 spike v1 resolver。**剩余约束：step 14 SQL 只检查 `resolver_coordinate = parser_coordinate` 与 `resolver_digest` 为 64-hex，不校验 digest 等于 manifest；executor trust chain 必须执行精确 digest 比对。** 本任务未修改 step 14 SQL、`ddl_manifest.json`、`expected_contract_manifest.json` 或 `contracts/**`。

本任务没有 commit/push、没有联网、没有调用真实 provider、没有创建 owner signoff/activation、没有修改 `v29/.scratch/g5-spikes/**` 原证据、没有修改冻结 step 14 SQL/`ddl_manifest.json`/`expected_contract_manifest.json`/`contracts/**`。为完成 resolver pin 集成，只修改了 `v29/tests/test_g5_expected_contract.py`、`test_g5_admission.py`、`test_g5_trust_chain_matrix.py`、`test_g5_role_audit.py`、`test_g5_approval.py` 五个既有 G5 测试（见 §4.2）；admission/approval 生产函数逻辑未改。

## 1. 读取的来源

- `AGENTS.md`
- `docs/designs/v29-g5-executor-architecture-migration-decision-2026-12-26.md`
- `docs/designs/v29-g5-production-admission-trust-chain-plan-2026-12-26.md`
- `docs/reviews/v29-g5-admission-conformance-matrix.md`
- `v29/wasm/pgagent_wasm/admission.py`
- `v29/wasm/pgagent_wasm/expected_contract_manifest.json`
- `v29/wasm/pgagent_wasm/contracts/pgagent-fiber-core-1.0.0-fiber/contract.json`
- `v29/.scratch/g5-spikes/dig-surface/`：`README.md`、`resolver/`（`Cargo.toml`、`Cargo.lock`、`src/main.rs`、`src/pgagent_component.rs`、`src/strict_json.rs`）、`resolver-v1/`、`oracle/oracle.py`、`run.py`、`generate.py`、`runs/carrier-final-1/build.json`
- `docs/reviews/v29-g5-spike-dig-surface-report.md`

## 2. 固定的 resolver source 与工具链

### 2.1 写入的 resolver 源

新增 `v29/wasm/pgagent_wasm/resolver/`，从 spike 复制最小 resolver 源：

| 文件 | SHA-256 | 说明 |
|---|---|---|
| `Cargo.toml` | `7c2503b5a6b6f6aa1178972a9ac308b345f0016b4febb795f56ea3969dd5a804` | 独立 `[workspace]`；`rust-version = "1.99.1"`；`sha2` build-dependency |
| `Cargo.lock` | `8135e4d57ec8b5d964e6744a367a949b74e0df83ee3e7f0d14763530d6390824` | 与 spike `resolver/Cargo.lock` 字节相同；wasmparser/wit-parser 均 `0.263.0` |
| `rust-toolchain.toml` | `ca67e66659a82661386e5a08471c913cb8b3f7c7ce37592207d3f513589a41c2` | 固定 Rust `1.99.1` |
| `build.rs` | `ec487b7346e65832ae90a3dc629350633e4ffc3a823360855e87b09724aac08d` | 从 `Cargo.lock` 派生 parser coordinate；锁文件漂移则 build fail |
| `src/main.rs` | `6484430f4d43a5de222612707f72c320efc84d42a2742815b20d5267f0120e0e` | `version` 输出 build-time coordinate/Cargo.lock digest；移除 observation-only `-v1` 分支 |
| `src/pgagent_component.rs` | `2169d31b2c27f91f998c4147088cc4d23c0e802009a2395df305f5b0b8d15016` | 与 spike 字节相同 |
| `src/strict_json.rs` | `71c2e82a9e06eadf19dab08fd5284872a20936c9e697ed92da1820d2f4909158` | 与 spike 字节相同 |
| `build.py` | `f3d42464d5c0ee940c3f965ff67a99a42a2c11859add498a470a398e1dacd026` | 可复现离线 build helper（不在 binary build input 内） |
| `resolver_pin.py` | `fad46ec3ef7a8f383ef7d76ea982c09577dd88c2dc2a4e4f406248e49799a13a` | G5 测试共享 pin helper；绑定 manifest source/binary/parser/pin-helper digest |
| `README.md` / `.gitignore` | 见文件 | 说明与 `target/` 忽略 |

`source_tree_sha256`（manifest 中的 source pin）：

```text
753d174b903423584974c5eb4a563705fa9d67be95f6656399dea38364ac7d93
```

算法：`v29-g5-resolver-source-tree-v1`，对排序后的 build input 逐个写入 `UTF-8 path || 0x00 || raw file bytes || 0x00` 后取 SHA-256。build inputs 为 `Cargo.toml`、`Cargo.lock`、`rust-toolchain.toml`、`build.rs`、`src/*.rs`。`build.py`/`README.md`/`.gitignore` 不计入该 source digest；`build.py` 自身 digest 记录在 manifest 的 `resolver.build_recipe.sha256`。

与 spike 源的有意差异仅限：standalone `[workspace]`、Rust 1.99.1 的 `rust-version`、`build.rs` 的 parser lock 检查、`main.rs` 的 build-time version 输出、`rust-toolchain.toml`、构建/说明文件。`pgagent_component.rs` 与 `strict_json.rs` 保持字节一致；未修改 spike 原目录。

### 2.2 工具链与 parser coordinate

| 项目 | 值 |
|---|---|
| Rust / cargo | `rustc 1.99.1 (58cf8f9c3 2026-10-13)` / `cargo 1.99.1 (5f94df478 2026-08-27)` |
| Rustup toolchain | `1.99.1-aarch64-apple-darwin` |
| Target | `aarch64-apple-darwin` |
| wasmparser | `0.263.0`（Cargo.lock + `cargo tree` 验证） |
| wit-parser | `0.263.0`（Cargo.lock + `cargo tree` 验证） |
| wasm-tools | `wasm-tools 1.263.0`，`/opt/homebrew/bin/wasm-tools`，SHA-256 `74848fd45a5be18118995544470c1de5e7f3b68432cc23c609181f76e03b8ce6` |
| parser coordinate | `wasmparser-0.263.0+wit-parser-0.263.0+wasm-tools-1.263.0` |
| pgrx | resolver **不需要** pgrx；G5 executor 的 `cargo-pgrx 0.20.1 / pgrx 0.20.1` 不在 resolver binary 依赖内 |

离线验证命令：

```bash
cd v29/wasm/pgagent_wasm/resolver
CARGO_NET_OFFLINE=true CARGO_TARGET_DIR=.../tree-target \
  /Users/wxl/.cargo/bin/cargo +1.99.1 tree --locked --offline
# exit=0；wasmparser v0.263.0；wit-parser v0.263.0
```

依赖来自本机离线 cargo cache；未联网。没有缺失依赖，未出现 `toolchain_incomplete`。

## 3. 可复现 binary build

### 3.1 构建命令与 flags

最终构建由 `v29/wasm/pgagent_wasm/resolver/build.py` 执行，核心命令：

```bash
cargo +1.99.1 build --release --locked --offline
```

环境：

```text
CARGO_NET_OFFLINE=true
RUSTUP_TOOLCHAIN=1.99.1
CARGO_TARGET_DIR=<clean-build-dir>/target
RUSTFLAGS=-C debuginfo=0 -C strip=symbols \
  --remap-path-prefix=<clean-build-dir>=resolver \
  --remap-path-prefix=<cargo-home>/registry/src=registry-src
LC_ALL=C
LANG=C
```

两轮 clean build 的完整记录：`v29/.scratch/g5-resolver-pin/build-final.json`（目录 `0700`，gitignored）。

### 3.2 两轮 clean build 结果

| Build | 目录 | 退出码 | Binary SHA-256 |
|---|---|---:|---|
| 1 | `v29/.scratch/g5-resolver-pin/build-final/clean-1` | 0 | `d8e1fdacc7ef46401ec6429c92831455ace997fee8bd9f0b0d392bbefd304dbb` |
| 2 | `v29/.scratch/g5-resolver-pin/build-final/clean-2` | 0 | `d8e1fdacc7ef46401ec6429c92831455ace997fee8bd9f0b0d392bbefd304dbb` |

- **两轮 binary SHA-256 相同：true**
- Binary size：`2610848` bytes
- Binary SHA-256：`d8e1fdacc7ef46401ec6429c92831455ace997fee8bd9f0b0d392bbefd304dbb`
- 初始 spike 报告的 V0-A/V0-B binary digest 不相等；本轮通过 `debuginfo=0`、`strip=symbols` 和 build-path/registry-path remap 在同一 host/toolchain 上得到字节相同的两轮 clean build。
- 复现范围仅限本报告记录的 host/toolchain/offline registry；**没有**声称跨 host、跨平台或跨工具链可复现。若未来需要跨 host 复现，必须重新执行两轮 clean build 并更新 manifest；在此之前只能把当前 digest 当作受控 build artifact digest 使用，不能伪装成跨环境可复现。

## 4. Resolver manifest 与 admission envelope 兼容性

新增 `v29/wasm/pgagent_wasm/resolver_manifest.json`（SHA-256 `d52594aa63828f339033c73710e9cb6ac0bdf202992b3cb47520f16285664ff9`），固定：

- resolver 名称/版本：`v29-dig-surface-resolver` `0.1.0`
- binary SHA-256、size、target、profile、build command、build env、两轮 build 结果
- source tree SHA-256 与每个 build input 文件 digest
- `Cargo.toml` / `Cargo.lock` digest
- parser coordinate 与 wasmparser/wit-parser/wasm-tools 版本、wasm-tools path/digest
- Rust/cargo 版本、rustup toolchain、target
- `admission_envelope` 约定与兼容说明
- 限制与已知既有测试不匹配

### 4.1 admission envelope 是否需要新字段

**不需要新字段。** 现有 envelope 已包含 `resolver_coordinate` 和 `resolver_digest`，step 14 SQL 也已约束 `resolver_coordinate = parser_coordinate` 且 `resolver_digest` 为 64-hex。最小兼容约定：

```text
resolver_coordinate = parser_coordinate = wasmparser-0.263.0+wit-parser-0.263.0+wasm-tools-1.263.0
resolver_digest     = SHA-256(resolver binary bytes)
                    = d8e1fdacc7ef46401ec6429c92831455ace997fee8bd9f0b0d392bbefd304dbb
```

未修改 step 14 SQL、`ddl_manifest.json`、`expected_contract_manifest.json` 或 `contracts/**`。注意：SQL 层只检查 coordinate 和 digest 格式，**不**校验 digest 值等于 manifest；manifest 的 `admission_envelope.remaining_constraint` 明确记录了这一剩余约束，精确绑定必须由后续 executor trust chain 在调用 admission 前/加载前完成。

### 4.2 既有 G5 测试集成结果

五个既有测试已切换到 manifest 固定的 resolver，不再默认使用 spike 的 observation-only v1 binary：

- `v29/tests/test_g5_expected_contract.py`（SHA-256 `5f1b71c62a3c696ef025caf44de99dd5cd9b26360de06a8943ef5aadfac6090c`）
- `v29/tests/test_g5_admission.py`（SHA-256 `267219f223af773805a33e86bbc8991cb2ba0c7340b6a09cbc0f369f75f2e5a1`）
- `v29/tests/test_g5_trust_chain_matrix.py`（SHA-256 `67ba0544a44db003ac6aebcf72e2a5c4d0f847e770419a9135645537ac54163d`）
- `v29/tests/test_g5_role_audit.py`（SHA-256 `ad6485bde332ccba8ec4d399fb46fd9d8b81843a4c8869980569c95acf1cf27f`）
- `v29/tests/test_g5_approval.py`（SHA-256 `640249084c5cb3da8067f66422fa3b0c57a8c8fc696e3169d3ee875163537e2c`）

集成方式：

- 五个测试均导入 `v29/wasm/pgagent_wasm/resolver/resolver_pin.py`，调用 `pinned_resolver_binary()`；
- helper 校验 `resolver_manifest.json` 的 schema、parser coordinate、source-tree digest、`Cargo.lock` / `Cargo.toml` digest、`build_recipe` digest、`pin_helper` digest，以及 binary SHA-256 / size / `version` 输出；
- helper 默认使用 `v29/.scratch/g5-resolver-pin/gate-build` 的 pinned cache；缺失或 digest 不符时用 `build.py --locked --offline` 重建并再次校验；`V29_G5_RESOLVER` override 也必须通过同样的 digest 校验；
- expected-contract gate 使用 pinned resolver 解析 pinned sample，验证 expected surface digest；admission/trust-chain/role-audit/approval gates 使用 pinned resolver 解析 fixture，并用 pinned binary digest（`d8e1fdac…`）构造 admission envelope，不再硬编码 `fc7130…`；
- `test_g5_admission.py` / `test_g5_trust_chain_matrix.py` / `test_g5_role_audit.py` / `test_g5_approval.py` 继续只把 `resolver_digest` 作为 64-hex 字段写入 envelope；step 14 SQL 不校验该 digest 等于 manifest 的边界仍保留，记录在 §7；
- **D-G5-07 已关闭：** `test_g5_role_audit.py` 与 `test_g5_approval.py` 已移除 `RESOLVER_PATH` / `fc7130…` 依赖，改用 `resolver_pin.py` 和 `resolver_manifest.json` 的 pinned resolver（binary digest `d8e1fdac…`、source/parser coordinate 校验）。

历史说明：spike v1 binary（digest `fc713059c8b061d7cbba5ddfbdc52fdef54e470efa247d354707ebaf96a70a78`）由 `resolver-v1/Cargo.lock` 实际 pin `wasmparser = 0.264.0` / `wit-parser = 0.264.0`，但 `version` 输出硬编码 0.263.0。它现在仅是历史 spike 证据，不再是任何 G5 gate 的默认 resolver。

集成后命令结果：

| Gate | 退出码 | 计数 |
|---|---:|---|
| `uv run --frozen python v29/tests/test_g5_expected_contract.py` | 0 | `cases=20` |
| `uv run --frozen python v29/tests/test_g5_admission.py --live` | 0 | `cases=354; live=true` |
| `uv run --frozen python v29/tests/test_g5_trust_chain_matrix.py --live` | 0 | `cases=92; live=true` |
| `uv run --frozen python v29/tests/test_g5_role_audit.py --live` | 0 | `cases=339; live=true` |
| `uv run --frozen python v29/tests/test_g5_approval.py --live` | 0 | `cases=71; live=true` |
| `uv run --frozen python v29/tests/test_g5_resolver_pin.py` | 0 | `cases=122` |
| `uv run --frozen python v29/tests/test_g5_registry.py` | 0 | `cases=61; live=true` |

## 5. 独立 expected/actual semantic resolution 证据

新增 gate：`v29/tests/test_g5_resolver_pin.py`（SHA-256 `4a9975bb3116554966d367c57cf49059dcd84d908ce40732f01834a663acc1aa`）。

运行结果：

```text
[passed] v29 g5 resolver pin; cases=122; resolver_sha256=d8e1fdacc7ef46401ec6429c92831455ace997fee8bd9f0b0d392bbefd304dbb; expected_surface_digest=b7ef464dcc8cf7d1a3c50a2ddb1ae1040758539993efc1d16b6894ad3ecab334
```

证据文件：`v29/.scratch/g5-resolver-pin/test-evidence/resolver-pin-evidence.json`（目录 `0700`，证据文件 `0600`）。

### 5.1 Positive：expected WIT 与 actual component canonical resolved surface 相等

使用现有 expected contract 的 pinned sample：

- actual component：`v29/.scratch/g5-spikes/dig-surface/corpus/components/v29_core_impl_b.embedded.wasm`
- artifact SHA-256：`e70f6a8b9f280ff95a63ffd8d61b4fb6516309fbaa245e74716690e4cc9ec9cc`
- expected WIT：`v29/wasm/pgagent_wasm/contracts/pgagent-fiber-core-1.0.0-fiber/expected.wit`
- expected WIT source digest：`88347c0fd803bad0fbf0e07a64d70850905af5e590fac377048aec1d3b5d7bfc`
- expected surface digest：`b7ef464dcc8cf7d1a3c50a2ddb1ae1040758539993efc1d16b6894ad3ecab334`

resolver `--mode admit-core --embedded require --expected-wit …` 结果：

- `status=ok`，exit 0
- actual `surface_digest = b7ef464d…`
- expected contract `surface_digest = b7ef464d…`
- `expected_surface_match=true`
- `embedded_surface_match=true`
- `binding_sufficient_for_admission=true`
- `binding.source=embedded+expected`，`binding.abi_version=pgagent:fiber-core@1.0.0`，`binding.world=fiber`
- canonical payload：182 bytes，SHA-256 `6f98b7404a875509c79b35393cd8211d6eb7dddf8db74b0ae11f9944bc05b7a4`
- 独立重算 `SHA-256("v29-wasm-admission-profile-v1/surface" || 0x00 || payload) == b7ef464d…`，与 resolver 输出一致

另做 expected-only 路径（`--embedded ignore --mode surface`）：`surface_digest=b7ef464d…`，`expected_surface_match=true`，`binding_sufficient_for_admission=false`，binding source 为 `expected`；证明 actual component 的 surface 解析不依赖 embedded declaration。

### 5.2 独立 Python oracle 交叉证据

调用 spike 的独立 Python-stdlib component reader/canonical encoder（未修改）：

- `status=ok`，exit 0
- `surface_digest = b7ef464d…`
- `canonical_payload_sha256 = 6f98b740…`，length 182
- `input_sha256 = e70f6a8b…`
- binding package/version/world 与 expected contract 一致

**覆盖限制（如实记录，不宣称全覆盖）：**

- Python oracle 的 expected-WIT 侧只读取 package/world header，不解析 WIT 类型/函数；expected semantic resolution 由 pinned Rust resolver 从 repository `expected.wit` 完成。
- spike oracle 对 top-level function alias（来自 component instance）与 cross-interface outer alias 仍只有 primary resolver 覆盖；本 gate 不把这些 case 计为 oracle-covered，也没有宣称 Python oracle 全覆盖。

### 5.3 旧/新 ABI 同 raw bytes 的 provenance/declaration 边界

| 事实 | 值 |
|---|---|
| old raw / new raw 字节 | 相同；SHA-256 `6f572861727327a9dcdf88edfaa6888b6e79a5fab723832cb48027b31e4644db` |
| old embedded artifact | `d9e498f6d2907531d5436d1e005fab360be39c42e35a77b9cfde32d926ef065d` |
| new (V29) embedded artifact | `1cf86272d0cf288484015051cd95b9a10c8655e4080b98bc1397cdd953d6fd01` |
| old raw + V29 metadata relabel | `1cf86272…`，与 new embedded **字节相同** |
| old ABI coordinate | `pgagent:fiber@0.1.0#fiber` |
| new ABI coordinate | `pgagent:fiber-core@1.0.0#fiber` |
| old surface digest | `71f3db4579997a4be51576aa68be334190e7b84c4bf1e937158a39c4aba75018` |
| new surface digest | `b7ef464dcc8cf7d1a3c50a2ddb1ae1040758539993efc1d16b6894ad3ecab334` |

行为：

- old embedded + old expected WIT（`mode=surface`）：resolve 成功，surface `71f3db45…`，binding ABI `pgagent:fiber@0.1.0`，internal binding sufficient=true。
- old embedded + new expected WIT：拒绝，`binding_conflict`，exit 2，无 surface digest。
- old embedded + old expected WIT 在 `admit-core`：拒绝，`component_identity_mismatch`，exit 2。
- old raw + expected-only old WIT：surface `71f3db45…`；old raw + expected-only new WIT：surface `b7ef464d…`，但两者 `binding_sufficient_for_admission=false`。
- old raw + V29 metadata relabel（与 new embedded 字节相同）在 `admit-core` 成功，surface `b7ef464d…`。

结论：同一 raw bytes 可以通过 declaration/expected contract relabel；artifact/surface digest 本身**不能**证明原始 producer/provenance。Admission 必须绑定 declaration identity 与独立 expected contract identity，approval 必须绑定 admission_id；本任务没有新增任何 provenance 证明，也没有用 digest 消解旧/新 ABI 歧义。

### 5.4 负例（10 个）

| # | 负例 | 结果 |
|---:|---|---|
| 1 | signature changed（`v29_core_signature_changed.embedded.wasm` + expected core） | exit 2；`expected_contract_mismatch`；无 surface digest |
| 2 | resolved graph bad type ref（`v29_core_bad_type_ref.embedded.wasm`） | exit 2；`component_decode_error`；无 surface digest |
| 3 | 声明名称相同但 actual surface 不同（`rich_v29_metadata.wasm` + expected core） | exit 2；`expected_contract_mismatch`；无 surface digest。测试同时验证该 declaration 的 imports/exports 名称与 rich actual surface 名称一致 |
| 4 | old declaration vs new expected contract | exit 2；`binding_conflict` |
| 5 | old ABI 作为 admit-core | exit 2；`component_identity_mismatch` |
| 6 | manifest binary digest 被篡改 | fail closed：`resolver_digest_manifest_mismatch` |
| 7 | manifest parser coordinate 非 singleton | fail closed：`unsupported_parser_coordinate` |
| 8 | manifest source digest 被篡改 | fail closed：`resolver_source_digest_mismatch` |
| 9 | resolver binary 被改 1 byte | fail closed：`resolver_binary_digest_mismatch` |
| 10 | resolver 运行参数 `--parser-coordinate wasmparser-0.264.0+…` | exit 2；`unsupported_parser_coordinate`；无 surface digest |

### 5.5 计数

- gate 总检查数：**122**（`cases=122`）
- positive resolver 路径：2（embedded+expected admit-core；expected-only surface）
- 独立 Python oracle 交叉验证：1（pinned sample）
- 既有 G5 gate 集成计数：expected-contract 20、admission 354、trust-chain 92、role-audit 339、approval 71、registry 61
- 负例：**10**
- clean builds：**2**（binary SHA-256 相同）
- expected/actual canonical payload：182 bytes；payload SHA-256 `6f98b7404a875509c79b35393cd8211d6eb7dddf8db74b0ae11f9944bc05b7a4`

## 6. 实际命令与退出码

| 命令 | 退出码 | 结果 |
|---|---:|---|
| `python3 v29/wasm/pgagent_wasm/resolver/build.py --out-dir v29/.scratch/g5-resolver-pin/build-final --builds 2 --json` | 0 | 两轮 clean build 均成功；两轮 binary SHA-256 相同 `d8e1fdac…` |
| `cd v29/wasm/pgagent_wasm/resolver && CARGO_NET_OFFLINE=true CARGO_TARGET_DIR=... cargo +1.99.1 tree --locked --offline` | 0 | wasmparser v0.263.0；wit-parser v0.263.0 |
| `python3 v29/tests/test_g5_resolver_pin.py` | 0 | `cases=122`；resolver digest `d8e1fdac…`；expected surface `b7ef464d…` |
| `uv run --frozen python v29/tests/test_g5_resolver_pin.py` | 0 | `cases=122`；同上 |
| `uv run --frozen python v29/tests/test_g5_expected_contract.py` | 0 | `cases=20`；使用 manifest pinned resolver |
| `uv run --frozen python v29/tests/test_g5_admission.py --live` | 0 | `cases=354; live=true` |
| `uv run --frozen python v29/tests/test_g5_trust_chain_matrix.py --live` | 0 | `cases=92; live=true` |
| `uv run --frozen python v29/tests/test_g5_role_audit.py --live` | 0 | `cases=339; live=true` |
| `uv run --frozen python v29/tests/test_g5_approval.py --live` | 0 | `cases=71; live=true` |
| `uv run --frozen python v29/tests/test_g5_registry.py` | 0 | `cases=61; live=true` |
| `python3 -m py_compile v29/tests/test_g5_resolver_pin.py v29/tests/test_g5_expected_contract.py v29/tests/test_g5_admission.py v29/tests/test_g5_trust_chain_matrix.py v29/tests/test_g5_role_audit.py v29/tests/test_g5_approval.py v29/wasm/pgagent_wasm/resolver/build.py v29/wasm/pgagent_wasm/resolver/resolver_pin.py` | 0 | 语法编译通过 |
| `shasum -a 256 <resolver files>` | 0 | 见 §2/§3 digest |

## 7. 剩余阻塞与非声明

1. **SQL 层不校验 resolver digest 值（剩余约束，不是 SQL 修改项）。** 现有 step 14 SQL 只检查 `resolver_coordinate = parser_coordinate` 和 `resolver_digest` 为 64-hex；它不把 `resolver_digest` 与 `resolver_manifest.json` 的 `binary.sha256` 比较。manifest 的 `admission_envelope.remaining_constraint` 已记录该边界；executor trust chain 必须在进入 guest 前精确校验。本任务未修改 step 14 SQL/`ddl_manifest.json`（无不可避免的 SQL 硬阻塞）。
2. **可复现性范围有限。** 仅证明同一 `aarch64-apple-darwin` host、Rust 1.99.1、离线 registry 下两轮 clean build 字节相同；未证明跨 host/跨平台。跨环境使用前需重新构建验证并更新 manifest，或把当前 digest 作为受控 build artifact digest 使用。
3. **Python oracle 覆盖限制。** expected-WIT 侧 header-only；top-level function alias / cross-interface outer alias 不是独立 oracle 全覆盖。expected semantic resolution 的 authority 是 pinned Rust resolver + repository `expected.wit`。
4. **wasm-tools 是外部工具。** resolver 不链接 wasm-tools；`1.263.0` 作为 parser coordinate 的一部分由 manifest/测试记录 path/digest。若 wasm-tools 版本变化，必须重新 pin parser coordinate 和 resolver manifest。
5. **D-G5-07 已关闭；历史 v1 resolver 仅保留为 spike 证据。** `test_g5_role_audit.py` 与 `test_g5_approval.py` 已改用 pinned resolver；`fc7130…` 的 observation-only v1 binary（实际 parser 0.264.0、self-report 0.263.0）已不再是任何 G5 gate 的默认 resolver，不得把它作为 production admission 证据。
6. **没有创建 owner signoff/activation、production executor、step 15 SQL 或 production enablement。** 本任务只是 G5 executor 前置 resolver pin、semantic resolution 证据与既有 G5 测试集成。

## 8. 写入文件

```text
v29/wasm/pgagent_wasm/resolver/.gitignore
v29/wasm/pgagent_wasm/resolver/Cargo.toml
v29/wasm/pgagent_wasm/resolver/Cargo.lock
v29/wasm/pgagent_wasm/resolver/README.md
v29/wasm/pgagent_wasm/resolver/build.py
v29/wasm/pgagent_wasm/resolver/build.rs
v29/wasm/pgagent_wasm/resolver/rust-toolchain.toml
v29/wasm/pgagent_wasm/resolver/src/main.rs
v29/wasm/pgagent_wasm/resolver/src/pgagent_component.rs
v29/wasm/pgagent_wasm/resolver/src/strict_json.rs
v29/wasm/pgagent_wasm/resolver/resolver_pin.py
v29/wasm/pgagent_wasm/resolver_manifest.json
v29/tests/test_g5_expected_contract.py
v29/tests/test_g5_admission.py
v29/tests/test_g5_trust_chain_matrix.py
v29/tests/test_g5_role_audit.py
v29/tests/test_g5_approval.py
v29/tests/test_g5_resolver_pin.py
docs/reviews/v29-g5-resolver-pin-2026-12-26.md
v29/.scratch/g5-resolver-pin/**   (private evidence, gitignored)
```

未修改：`v29/wasm/pgagent_wasm/Cargo.toml`/`Cargo.lock`/`rust-toolchain.toml`/`pgagent_wasm.control`/`src/lib.rs`/`toolchain.lock`、`sql/**`、`migrations.py`、`admission.py`、`approval.py`、`ddl_manifest.json`、`expected_contract_manifest.json`、`contracts/**`、`v29/migrations.py`、除上述五个集成测试以外的既有 `v29/tests/test_g5_*.py`、`v26/**`、G0 文件、`uv.lock`、`docs/plans/v29-aw-plugin-layer-shape-2026-12-20.md`。工作区中其它并发文件的改动不是本任务产生的。
