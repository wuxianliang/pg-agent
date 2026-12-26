# V29 G5 CBOR profile freeze 报告（2026-12-26）

| 项 | 值 |
|---|---|
| 日期 | 2026-12-26 |
| 任务 | V29 G5 前置第 3 步：deterministic CBOR profile `v29-cbor-profile-v1` 冻结 |
| 基线 HEAD | `8d7e9eb926646b19dd2c366013bc370d7db38790` |
| 工作区 | dirty；本报告所述 artifacts 未 commit、未 push |
| Profile | `v29-cbor-profile-v1`，G0 **candidate freeze**；not owner-signed / not activated |
| 结论 | profile/vectors 已落入 G0 candidate layout；199-case corpus 在独立 Python/Rust 双实现上通过；G0 validator 通过；G1 freeze baseline 已同步，full `test_contracts` 通过（`migration_accept=pass_green`，`vectors_pass=5`） |

## 1. 范围与边界

本轮完成：

- 把候选 profile 逐字节落入 `docs/designs/v29-g0/v29-cbor-profile-v1.md`，digest 保持不变；
- 把候选 corpus、独立 Python reference oracle、Rust host-style 实现、test-only synthetic envelope 与 manifest 落入 `docs/designs/v29-g0/vectors/v29-cbor-profile-v1/`；
- 更新 `docs/reviews/v29-g0-reference-freeze.md` 的 artifact inventory/digest 表；
- 更新 `docs/designs/v29-g0/validate_g0_artifacts.py` 与 `validation-summary.json`；
- 新增可复现 gate `v29/tests/test_g5_cbor_profile.py`；
- 完成 G1 freeze baseline 集成修复：同步 `v29/migrations.py` 与 `v29/tests/test_contracts.py` 的 companion digests 与 42-row 期望，并运行 full `test_contracts`（见 §5.4）；
- 写本报告。

本轮未做：

- 未创建 owner signoff、activation record、approval 或 production enablement；
- 未 commit、未 push；
- 未联网、未调用真实 provider、未构建 wasm32 guest；`test_contracts` 的 live 部分仅使用 disposable scratch PostgreSQL 并完成清理；
- 未修改 `docs/designs/v29-g0/sql/0006_wasm.sql`、`docs/designs/v29-g0/pgagent-component/**`、`docs/designs/v29-g0/validate_pgagent_component_freeze.py`、`v29/wasm/**`、既有 `v29/tests/test_g5_*.py`、`v26/**`、`uv.lock` 或 `docs/plans/v29-aw-plugin-layer-shape-2026-12-20.md`。`v29/migrations.py` 与 `v29/tests/test_contracts.py` 仅按 follow-up 要求同步 companion digest / 42-row 期望，未改变 G1 可执行/vector digest 或既有 25 个 artifact 的校验。

与 2026-12-26 executor 架构裁决的关系：该裁决 §4 C/§6 对 0006/approval 相关的 G0 freeze 变更设限；本次按当前直接指令执行独立的 CBOR profile freeze，只向 root freeze index 新增 CBOR profile/vectors rows。`0006_wasm.sql` 的 bytes/digest、既有 25 个 artifact 的 bytes/digest 与 pgagent-component freeze 均未改变。

## 2. Profile contract

| 项 | 值 |
|---|---|
| G0 路径 | `docs/designs/v29-g0/v29-cbor-profile-v1.md` |
| bytes | 15,244 |
| SHA-256 | `6d6ad3a2cc3d468866c2d065c4847fb500c8e1b63031f7692704ba98652e97c7` |
| 源候选路径 | `v29/.scratch/g5-spikes/cbor-golden/candidate/v29-cbor-profile-v1.md` |
| 源候选 SHA-256 | `6d6ad3a2cc3d468866c2d065c4847fb500c8e1b63031f7692704ba98652e97c7` |
| 路径/digest 对应 | 逐字节复制到 G0 路径；digest 不变 |
| Digest scope | 实际合同文件 bytes（UTF-8/LF/no BOM/final newline），不是渲染后 Markdown，也不是重新序列化 JSON |

候选 profile 内部的 `**Status:** experimental candidate / not frozen / not a G0 contract artifact.` 行作为历史 candidate bytes 逐字节保留；当前 G0 状态以 root freeze index 的 `candidate / not signed` 记录为准。该文件不包含对自身 digest 的引用，root freeze index 也不包含自身，因此无 self-digest recursion。

## 3. Vectors / manifest

Vector 根目录：`docs/designs/v29-g0/vectors/v29-cbor-profile-v1/`，共 16 个文件（manifest + 15 个非-manifest files）。

| 项 | 值 |
|---|---|
| Manifest 路径 | `docs/designs/v29-g0/vectors/v29-cbor-profile-v1/manifest.json` |
| Manifest bytes | 8,573 |
| Manifest SHA-256 | `6029bd1e8fe1d94ed7fba238318747f6fcfc4a37e5709b8ff6a7ee38f40056a2` |
| Manifest 覆盖 | 15 个非-manifest files；不 hash 自身；root freeze index 另行 pin manifest 自身 |
| Corpus 文件数 | 7 |
| Corpus digest | `2b8d46060058f2713b4fa9cbf971e0b0404f479273aa83b6d43b5549dae74b0f`（与 spike 相同） |
| Synthetic envelope | `fixtures/synthetic-envelope-v1.md`，3,715 bytes，SHA-256 `ecf8f3288c844913f1b02423687c0343b9f19275e059e1cd632a6e73c9bf87f2`，**test-only fixture**，不是 V29 envelope |
| Python reference oracle | `oracle/reference.py`，12,997 bytes，SHA-256 `b6cc472cc69646e7fe19b7154421d393a8819b876629a0e192a8664775caee9f` |
| Rust host-style | `rust/Cargo.toml`、`rust/Cargo.lock`、`rust/src/{main,cbor,sha256}.rs`；std-only，offline `--locked` |
| Test driver | `v29/tests/test_g5_cbor_profile.py` |

Corpus 7 个文件与 spike candidate 逐字节一致，因此 corpus digest 保持 `2b8d4606…`。`corpus/README.md` 中历史性的 "not a G0 freeze artifact" 句子由 vector README、manifest 与 root freeze index 的当前状态覆盖；corpus bytes 未修改。

## 4. G0 freeze index 与 validator 变更

### 4.1 `docs/reviews/v29-g0-reference-freeze.md`

- inventory 从 25 个 artifact 扩展为 **42 个**：既有 25 个 + 1 个 CBOR profile 合同 + 16 个 CBOR vector files（manifest + 15 个非-manifest files）。
- 新增 17 rows（§1.3 表末），既有 25 rows 与 `0006_wasm.sql` row 保持原样。
- 新增 §1.4 “CBOR profile freeze provenance（2026-12-26）”，记录 profile/corpus/synthetic envelope/oracle/rust 的来源、digest 对应关系与 candidate-freeze 边界。
- §1.2 更新 digest coverage 规则：明确 root manifest 覆盖 8 个根 vector files，CBOR sub-manifest 覆盖 15 个 CBOR vector files，二者均不 hash 自身。
- §2 增加说明：CBOR profile/vectors 只作为 candidate freeze artifact 入 index，不关闭 D1、D2、D4–D10，不改变 `candidate / not signed` 判定。
- §6 增加说明：CBOR sub-manifest 不修改根 `vectors/manifest.json` 的 48/48 closed-set，也不混入 48 个 contract vector IDs。
- §7 sign-off block 仍为 pending，未填写。

### 4.2 `docs/designs/v29-g0/validate_g0_artifacts.py`

- 新增 `check_cbor_profile_artifacts()` 静态检查，校验：
  - profile 文件存在、15,244 bytes、SHA-256、无 BOM/CR、final LF、UTF-8、profile id 与资源 limit tokens；
  - manifest deterministic JSON、schema/profile/status、contract 源候选 digest/path 映射；
  - manifest 15 个非-manifest file 的存在性、bytes、SHA-256，且不 hash manifest 自身；
  - corpus 7 个文件、corpus digest、manifest corpus entries；
  - 199-case counts、22 error categories 与负例覆盖；
  - synthetic envelope 路径/digest 与 **test-only / not a V29 envelope definition** 标记；
  - test driver 路径存在。
- `indexed_artifacts()` 扩展为要求 42 个 artifact；既有 25 个仍逐一要求。
- `collect_digests()` 增加 `cbor_profile` 与 `cbor_vectors`。
- 既有 8 个 root vector JSON 检查、48/48 vector coverage、vector digest/invariant、schema contract、SQL static checks 未削弱或删除。
- `not_validated` 明确：CBOR corpus 的 Python/Rust 执行由 `v29/tests/test_g5_cbor_profile.py` 覆盖，validator 本身不做执行。

### 4.3 `docs/designs/v29-g0/validation-summary.json`

由 `python3 docs/designs/v29-g0/validate_g0_artifacts.py --write-summary` 重新生成：

- `overall_status = pass`
- `freeze_index_digests`: 42/42 required indexed artifact digests match；freeze index self-indexed=false
- `cbor_profile_artifacts`: pass，profile 15,244 bytes / `6d6ad3a2cc3d…`，corpus 7 files / `2b8d46060058…`，15 manifest files，0 failures
- 既有 checks 全部保持 pass。

`validation-summary.json` 是 validation support，不属于 freeze contract inventory。

### 4.4 未修改的校验

`docs/designs/v29-g0/validate_pgagent_component_freeze.py` 未修改；运行结果仍为 `pgagent_component_freeze=pass artifacts=4`。pgagent-component freeze 的 4 个文件未修改。

## 5. Corpus 计数与验证结果

### 5.1 Corpus 计数

| 类别 | 数量 |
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
| equivalence groups | 1（2 members） |
| non-equivalence pairs | 1 |
| rejected counterexamples | 3 |
| error categories | 22（全部被负例使用） |

覆盖：integers、shortest encoding、negative-integer bounds、map key byte order、duplicate key、indefinite length、strict UTF-8、floats/NaN/Infinity/-0.0、tags/bignum、unknown/missing/wrong schema field、trailing/truncated、input 1 MiB、depth 32、node 65,536（含 map key）、等价组与非等价对。

### 5.2 实际命令与退出码

| 命令 | 退出码 | 结果 |
|---|---:|---|
| `python3 docs/designs/v29-g0/validate_g0_artifacts.py --write-summary` | 0 | `overall_status=pass`；freeze index 42/42；CBOR check pass；summary 已写入 |
| `python3 docs/designs/v29-g0/validate_pgagent_component_freeze.py` | 0 | `pgagent_component_freeze=pass artifacts=4` |
| `python3 v29/tests/test_g5_cbor_profile.py` | 0 | `[passed] v29 g5 cbor profile; cases=6814; corpus_cases=199; positive=60; negative=139; error_categories=22; rust_toolchain=1.96.0; rust_unit_tests=10` |
| `uv run python v29/tests/test_g5_cbor_profile.py` | 0 | 同上（uv 环境重复通过） |
| `uv run python` 调用 `test_contracts._check_static_contracts()` | 0 | `[passed] v29 contract schema static checks; cases=399; coverage_rows=48; partition=5/8/35; vectors_pass=0`（补充证据） |
| `uv run --frozen python -c "import v29.migrations as m; m._run_freeze_validation({})"` | 0 | 无输出；full gate 中记录 `freeze=pass artifacts=42 companions=3 validator_runs=1` |
| `uv run --frozen python v29/tests/test_contracts.py` | 0 | static 399 cases；`freeze=pass artifacts=42 companions=3 validator_runs=1`；`migration_accept=pass_green exit_code=0 vectors_pass=5` |

注：`uv run` 曾自动把 `uv.lock` 中本地 editable 包 `pgembed` 的版本从 `0.3.0rc2` 更新为 `0.3.0rc3`；已立即执行 `git restore -- uv.lock` 恢复，最终 `uv.lock` 与 HEAD 一致。后续最终验证使用 `python3` 与 `uv run --frozen`，未再触发 `uv.lock` 变更。

### 5.3 双实现与边界结果

- Python/Rust accept/reject agreement：**199/199**。
- Positive canonical round-trip：**60/60**（两套实现均在 canonical bytes 上再解码/重编码且字节稳定）。
- Negative rejection：**139/139**，错误类别与 expected 一致。
- Error categories：**22/22**，全部被负例使用。
- Equivalence group `eq-env-default-x-false`：members 的 canonical bytes 均为 `a1617601`，SHA-256 均为 `1a192210cda38666a0d04cb15e6afd2b27bc097c1bc872240329e11bbfb4c1cb`。
- Non-equivalence pair `neq-nfc-nfd`：`pos-text-utf8-2byte` canonical digest `701813d6d5ac9e087e4b469881bd4bf116fee5027a3b7ea436d513b0d8049737` 与 `pos-text-nfd` canonical digest `daf8719f463a8018c94c6e70fdef01d6358ca282c10e781a52be5923beaa8a8a` 不同。
- Resource boundaries：
  - `pos-input-size-1MiB`（1,048,576 bytes）accept，digest `f42605e8…`；`neg-res-input-over-1MiB` / `neg-env-res-input-over-1MiB`（1,048,577 bytes）reject `resource_input_size`。
  - `pos-depth-32-array`（33 bytes）accept，digest `ee10086c…`；`neg-res-depth-33`（34 bytes）reject `resource_depth`。
  - `pos-node-array-65535`（65,538 bytes）accept，digest `6972e76e…`；`neg-res-node-array-65536`（65,541 bytes）reject `resource_node_limit`。
  - `pos-node-map-32767`（163,838 bytes）accept，digest `4c4d6c81…`；`neg-res-node-map-32768`（163,843 bytes）reject `resource_node_limit`。
  - 声明长度预检查负例 `neg-res-node-array-declared-65536-truncated`、`neg-res-node-map-declared-32768-truncated` 均 reject `resource_node_limit`。
- Rust 实现：`rustup run 1.96.0 cargo`，offline `--locked`；10 个 Rust unit tests 通过；release binary SHA-256 `fae642feaaf1d9c7ab7db30f46d1ecebb19e14b1b7987fb357910c740637bc20`，与 2026-12-25 spike clean build 记录一致。
- 测试证据摘要写入 `v29/.scratch/g5-cbor-freeze/last-test-summary.json`（scratch，未跟踪）。

### 5.4 G1 freeze baseline 集成修复（follow-up）

初始 freeze 完成后，`v29/migrations.py` 的 `_run_freeze_validation` 仍要求 25 rows 且 companion digests 仍为旧值，导致 `v29.migrations accept` / G1 static gate 会失败。按 lead 的直接指令完成集成修复：

- `v29/migrations.py`：`FREEZE_INDEX_SHA256` → `94711e900dd40f1854ccff42a5fad1fba5930140b22c6a7075cb4baf8b07fc07`，`VALIDATOR_SHA256` → `6d86548f73543c3d60c6c7eb4f1b425a6d0d18bb370ba462401366aa3eeb952e`，`VALIDATION_SUMMARY_SHA256` → `72f2dad39857f33655b3fbd3bb3d23a274caead4fef989cff469ae07d2856e93`；`_run_freeze_validation` 的 row-count 期望从 25 更新为 42。未修改 `0006`、G5 admission SQL、G1 可执行/vector digest 或其它无关逻辑。
- `v29/tests/test_contracts.py`：同步上述 3 个 companion digest fixture constants；未修改 G1 可执行/vector digest 或 25 个既有 artifact 的校验。
- 修复前：`_run_freeze_validation({})` 以 `StaticCheckFailure: freeze index digest inventory is not exactly 25 artifacts` 失败（退出码 1）。
- 修复后：`_run_freeze_validation({})` exit 0；full `test_contracts` exit 0，`static ... cases=399`，`freeze=pass artifacts=42 companions=3 validator_runs=1`，`migration_accept=pass_green exit_code=0 vectors_pass=5`。
- `uv run --frozen` 未修改 `uv.lock`。

G1 freeze validation 现在与当前 42-artifact G0 freeze index 一致；未来任何 G0 freeze index/validator/summary 变化仍需同步这两个文件，否则 fail-closed。

## 6. 仍存在的边界

1. **G0 freeze 状态仍是 candidate / not signed。** 本次是 candidate freeze；profile 已入 root index，但未创建 owner signoff/activation，未启用 production。root freeze index 的 §7 sign-off block 仍为 pending。
2. **正式 V29 envelope schema 未定义。** `synthetic-envelope-v1` 只是 test-only fixture，不能作为 production receipt/evidence/admission/step schema；G5 仍需单独定义正式 envelope 字段闭集、required/optional/default 与 schema version。
3. **Receipt/evidence digest 域未定。** profile 中的 `SHA-256(host canonical bytes)` 仍是 experiment-local 定义；最终 domain separation 与 `step_receipts`/evidence 字段绑定仍需 G0/G5 设计。
4. **G5/G6/G7 集成未做。** 本轮没有 wasm32 guest build、Wasmtime/pgrx、PostgreSQL executor、host import 或实际 admission/approval 链。
5. **G0 freeze baseline 耦合仍需维护。** 未来任何 G0 freeze index/validator/summary 变化都必须同步 `v29/migrations.py` 与 `v29/tests/test_contracts.py` 的 companion digests 和 row-count 期望，否则 G1 static/live freeze validation 会 fail-closed。当前已同步到 42 artifacts，`freeze=pass artifacts=42 companions=3`。
6. **历史 candidate 状态行保留。** profile 文件与 `corpus/README.md` 为保持 candidate bytes/digest 逐字节未改，其中的历史 "not frozen / not a G0 freeze artifact" 文字由当前 README/manifest/root index 覆盖；审阅时应以 root index 的当前状态为准。
7. **旧裁决的 scope 说明。** 2026-12-26 executor 裁决 §4 C/§6 对 0006/approval 的 G0 freeze 变更设限；本次 CBOR freeze 按当前直接指令更新 root index，但未改变 0006 或 approval 相关 artifact。若后续要求 root freeze index 对 0006 保持字节不变，需要把本次新增的 CBOR rows 视为独立的 CBOR freeze 变更并重新协调 scope。

## 7. 写入文件

- `docs/designs/v29-g0/v29-cbor-profile-v1.md`（新增）
- `docs/designs/v29-g0/vectors/v29-cbor-profile-v1/**`（新增 16 个文件）
- `docs/reviews/v29-g0-reference-freeze.md`（修改）
- `docs/designs/v29-g0/validate_g0_artifacts.py`（修改）
- `docs/designs/v29-g0/validation-summary.json`（重新生成）
- `v29/tests/test_g5_cbor_profile.py`（新增）
- `v29/migrations.py`（修改，仅 companion digests + 42-row 期望集成）
- `v29/tests/test_contracts.py`（修改，仅 companion digest fixture constants 同步）
- `v29/.scratch/g5-cbor-freeze/**`（测试构建/摘要 scratch，未跟踪）
- `docs/reviews/v29-g5-cbor-profile-freeze-2026-12-26.md`（本报告，新增）

未修改受保护路径：`docs/designs/v29-g0/sql/**`、`docs/designs/v29-g0/pgagent-component/**`、`docs/designs/v29-g0/validate_pgagent_component_freeze.py`、`v29/wasm/**`、既有 `v29/tests/test_g5_*.py`、`v26/**`、`uv.lock`、`docs/plans/v29-aw-plugin-layer-shape-2026-12-20.md` 或其它前置/Executor 文件。
