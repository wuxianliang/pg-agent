# V29 G5 admission 双轮完整 reproduction 报告（2026-12-26）

**原始完整运行基线：** `/Users/wxl/Projects/pg-agent`，HEAD `1fd5739b7c6a91e5e14ab234133a14f12df9d6c8`（七 gate × 两轮完整运行）。
**D-G5-07 关闭后基线：** HEAD `059d3a788d242d4b089f49cc9595121c8f81d19d`（`v29: switch remaining G5 gates to the pinned resolver`；只重跑 role-audit / approval）。
**目标平台：** 本地 disposable PostgreSQL 18.4（`server_version_num=180004`）。
**结论：** 最终两轮完整 G5 admission/approval/trust-chain 套件全部 exit 0，最终计数为 expected-contract 20、resolver-pin 122、registry 61、admission 354、role-audit 339、approval 71、trust-chain 92；两轮计数与关键 digest 一致；D-G5-07 已关闭；G0 validator、component freeze、`test_contracts.py`、`test_g5_cbor_profile.py` 均通过；§13.4 G5 Create/Modify 行已完成逐路径范围登记。**没有 gate 失败。** 本任务未 commit/push、未联网、未调用真实 provider、未创建 owner signoff/activation。

## 1. 范围与执行方式

- 套件包含 `test_g5_expected_contract.py`、`test_g5_resolver_pin.py`、`test_g5_registry.py`、`test_g5_admission.py --live`、`test_g5_role_audit.py --live`、`test_g5_approval.py --live`、`test_g5_trust_chain_matrix.py --live`。
- **原始完整运行（HEAD `1fd5739`）：** 两轮各自使用新的 round scratch tree；每个 gate 都在新的 `uv run --frozen python` 进程中运行；每个 live gate 通过 `ScratchCluster.create(uuid, ...)` 创建新的随机 disposable cluster 并在结束时销毁。两轮及所有 gate 严格串行执行，本任务没有并行运行 PostgreSQL 测试。
- **D-G5-07 关闭后的 follow-up（HEAD `059d3a7`）：** commit `059d3a7` 将 `test_g5_role_audit.py` 和 `test_g5_approval.py` 切到 pinned resolver；按指示，只在 round-1 和 round-2 中各重跑了这两个 gate，其它五个 gate 保留原始完整运行的证据。原始 role-audit（332）与 approval（62）日志/manifest 已归档在 `logs/pre-d-g5-07-closed/` 与 `round-manifest-pre-d-g5-07-closed.json`。
- **元数据变更说明：** commit `059d3a7` 同时更新了 `test_g5_resolver_pin.py` 的证据说明字段（`existing_test_mismatch` → `historical_observation_only_v1` / `integration`）、`resolver_manifest.json` 的集成元数据和 resolver-pin 报告；这些变更不改变 resolver 断言、binary/source/parser pin 或 122-case 计数。按“只重跑变更的两个 gate”的指示，resolver-pin 未重跑，其原始两轮证据保留；当前文件哈希见 Appendix B。
- 所有私有证据/日志写入 `v29/.scratch/g5-admission-dual-repro/**`（目录 `0700`，证据文件 `0600`，Git 忽略）。既有 `v29/.scratch/g5-admission-closeout/`、`v29/.scratch/g5-resolver-pin/test-evidence/`、`v29/.scratch/g5-cbor-freeze/`、`v29/.scratch/receipts/` 未被覆盖。
- **evidence 重定向说明：** 为遵守写集，实际通过 `v29/.scratch/g5-admission-dual-repro/runner/run_gate.py` 调用每个 gate 的 `main()`，把固定 evidence 输出目录和 `v29.migrations.SCRATCH_ROOT` 重定向到本轮私有目录；gate 测试代码与断言未改。逻辑 gate 命令与直接调用等价，只是实际执行多一层 wrapper。若不重定向，`test_g5_registry.py` 会写 `v29/.scratch/g5-admission-closeout/`，`test_g5_resolver_pin.py` 会写 `v29/.scratch/g5-resolver-pin/test-evidence/` 与 `test-build/`，`test_g5_cbor_profile.py` 会写 `v29/.scratch/g5-cbor-freeze/`，`test_contracts.py` 会写 `v29/.scratch/receipts/`。本轮没有覆盖这些既有 evidence。
- 实际 gate 参数按各脚本 CLI 执行：`test_g5_expected_contract.py`、`test_g5_resolver_pin.py`、`test_g5_registry.py` 不解析 `--live`（无该 CLI 语义），按实际用法不带参数运行；`test_g5_admission.py` 不检查 argv，按要求传入的 `--live` 被忽略但 live 路径照常执行；`test_g5_role_audit.py`、`test_g5_approval.py`、`test_g5_trust_chain_matrix.py` 要求精确的 `--live`，不带该参数会以 exit 2 结束。
- 使用 `uv run --frozen`；`uv.lock` SHA-256 在任务前后均为 `115dc4d5c73ca7f20d97a55d1785a05784f8b8418f3264396242708a7d29fc10`，未漂移。
- 运行期间工作区出现与本任务无关的并行改动（例如 `v29/runtime/**`、`v29/tests/test_m2_*`、`docs/reviews/v29-m2-*` 等），本任务未写入、未回退，也未触碰其他 agent 的 scratch 集群。本任务自身写入仅限 §8 列出的路径。

## 2. 两轮实际命令、退出码与计数

### 2.1 Driver 与重跑命令

```bash
# 原始完整运行（HEAD 1fd5739），两轮均 exit 0
python3 v29/.scratch/g5-admission-dual-repro/runner/run_round.py round-1
python3 v29/.scratch/g5-admission-dual-repro/runner/run_round.py round-2

# D-G5-07 关闭后（HEAD 059d3a7），只重跑 role-audit / approval，全部 exit 0
uv run --frozen python v29/.scratch/g5-admission-dual-repro/runner/run_gate.py v29/.scratch/g5-admission-dual-repro/round-1 test_g5_role_audit.py --live
uv run --frozen python v29/.scratch/g5-admission-dual-repro/runner/run_gate.py v29/.scratch/g5-admission-dual-repro/round-1 test_g5_approval.py --live
uv run --frozen python v29/.scratch/g5-admission-dual-repro/runner/run_gate.py v29/.scratch/g5-admission-dual-repro/round-2 test_g5_role_audit.py --live
uv run --frozen python v29/.scratch/g5-admission-dual-repro/runner/run_gate.py v29/.scratch/g5-admission-dual-repro/round-2 test_g5_approval.py --live
```

### 2.2 原始完整运行的每个 gate 实际命令

Round-1 实际命令如下；round-2 将 `round-1` 替换为 `round-2`，其余相同。每条命令的 stdout/stderr、`.cmd`、`.rc` 均保存在对应 `round-N/logs/`，完整 argv 记录在 `round-N/round-manifest.json`。

```bash
uv run --frozen python v29/.scratch/g5-admission-dual-repro/runner/run_gate.py v29/.scratch/g5-admission-dual-repro/round-1 test_g5_expected_contract.py
uv run --frozen python v29/.scratch/g5-admission-dual-repro/runner/run_gate.py v29/.scratch/g5-admission-dual-repro/round-1 test_g5_resolver_pin.py
uv run --frozen python v29/.scratch/g5-admission-dual-repro/runner/run_gate.py v29/.scratch/g5-admission-dual-repro/round-1 test_g5_registry.py
uv run --frozen python v29/.scratch/g5-admission-dual-repro/runner/run_gate.py v29/.scratch/g5-admission-dual-repro/round-1 test_g5_admission.py --live
uv run --frozen python v29/.scratch/g5-admission-dual-repro/runner/run_gate.py v29/.scratch/g5-admission-dual-repro/round-1 test_g5_role_audit.py --live
uv run --frozen python v29/.scratch/g5-admission-dual-repro/runner/run_gate.py v29/.scratch/g5-admission-dual-repro/round-1 test_g5_approval.py --live
uv run --frozen python v29/.scratch/g5-admission-dual-repro/runner/run_gate.py v29/.scratch/g5-admission-dual-repro/round-1 test_g5_trust_chain_matrix.py --live
```

### 2.3 最终结果表

| Gate | 最终 round-1 exit | 最终 round-1 cases | 最终 round-2 exit | 最终 round-2 cases | live | 证据来源 |
|---|---:|---:|---:|---:|---|---|
| expected contract | 0 | 20 | 0 | 20 | 否（不打印 live） | 原始完整运行 |
| resolver pin | 0 | 122 | 0 | 122 | 否（不打印 live） | 原始完整运行 |
| registry | 0 | 61 | 0 | 61 | 是（`live=true`） | 原始完整运行 |
| admission | 0 | 354 | 0 | 354 | 是 | 原始完整运行 |
| role audit | 0 | 339 | 0 | 339 | 是 | D-G5-07 关闭后重跑（原 332） |
| approval | 0 | 71 | 0 | 71 | 是 | D-G5-07 关闭后重跑（原 62） |
| trust chain | 0 | 92 | 0 | 92 | 是 | 原始完整运行 |

最终 stdout 的 `[passed]` 行（两轮相同）：

```text
[passed] v29 g5 expected contract; cases=20
[passed] v29 g5 resolver pin; cases=122; resolver_sha256=d8e1fdacc7ef46401ec6429c92831455ace997fee8bd9f0b0d392bbefd304dbb; expected_surface_digest=b7ef464dcc8cf7d1a3c50a2ddb1ae1040758539993efc1d16b6894ad3ecab334
[passed] v29 g5 admission trust chain; cases=61; live=true
[passed] v29 g5 admission; cases=354; live=true
[passed] v29 g5 role audit; cases=339; live=true
[passed] v29 g5 approval; cases=71; live=true
[passed] v29 g5 trust chain; cases=92; live=true
```

### 2.4 时间窗口（UTC）

- 原始完整运行 round-1：`2026-12-26T02:36:34Z` 开始，`2026-12-26T02:39:43Z` 结束；round-1 的两次 registry accept 输出为 `started=2026-12-26T02:36:57Z` 与 `started=2026-12-26T02:37:06Z`。
- 原始完整运行 round-2：`2026-12-26T02:39:52Z` 开始，`2026-12-26T02:42:48Z` 结束；round-2 的两次 registry accept 输出为 `started=2026-12-26T02:40:16Z` 与 `started=2026-12-26T02:40:24Z`。
- D-G5-07 关闭后重跑：round-1 role-audit `02:56:25Z–02:56:33Z`、approval `02:56:33Z–02:56:43Z`；round-2 role-audit `02:56:48Z–02:57:00Z`、approval `02:57:00Z–02:57:13Z`。
- 每个 gate 的最终起止时间见 `round-1/round-manifest.json`、`round-2/round-manifest.json`。

## 3. 双轮一致性

**两轮最终 exit code、case 计数和 `live` 标志全部一致；`summary.json` 中 `all_identical=true`。**

| 检查项 | round-1 | round-2 | 一致 |
|---|---|---|---|
| expected contract cases | 20 | 20 | 是 |
| resolver pin cases | 122 | 122 | 是 |
| registry cases | 61 | 61 | 是 |
| admission cases | 354 | 354 | 是 |
| role audit cases | 339 | 339 | 是 |
| approval cases | 71 | 71 | 是 |
| trust chain cases | 92 | 92 | 是 |
| resolver clean-build binary SHA-256 | `d8e1fdacc7ef46401ec6429c92831455ace997fee8bd9f0b0d392bbefd304dbb` | 同左 | 是 |
| resolver source-tree SHA-256 | `753d174b903423584974c5eb4a563705fa9d67be95f6656399dea38364ac7d93` | 同左 | 是 |
| resolver Cargo.lock SHA-256 | `8135e4d57ec8b5d964e6744a367a949b74e0df83ee3e7f0d14763530d6390824` | 同左 | 是 |
| expected surface digest | `b7ef464dcc8cf7d1a3c50a2ddb1ae1040758539993efc1d16b6894ad3ecab334` | 同左 | 是 |
| resolver canonical payload | 182 bytes / `6f98b7404a875509c79b35393cd8211d6eb7dddf8db74b0ae11f9944bc05b7a4` | 同左 | 是 |
| resolver negatives | 10 | 10 | 是 |
| guarded step digest（registry） | `57e1f9fbfd4ed98b2920c1ab42141f0ec627f86b07816a7b8c4715faaa985a8d` | 同左 | 是 |

- 两轮 `test_g5_resolver_pin.py` 都在各自的 round scratch 中执行了 `clean_build`（`binary_source=clean_build`），两轮二进制字节相同，大小均为 `2610848` bytes。两轮保留的 `resolver-pin-evidence.json` 只有 `generated_at` 不同，因此证据文件本身的 SHA-256 不同（round-1 `f9976747…`，round-2 `9d786b00…`）；除时间戳外，resolver/source/canonical/negative 等实质字段逐项一致（`resolver_evidence_substantive_identical=true`）。该证据保留自原始完整运行（HEAD `1fd5739`）；commit `059d3a7` 只更新了 resolver-pin 测试的证据说明字段和 manifest 集成元数据，未改变 122-case 结果或 binary/source/parser pins。
- `test_g5_registry.py` 每轮执行两次 `accept("g5")`，两轮共四次；每次前缀均为 `g5_accept=pass applied=1,2,3,4,5,7,8,9,10,11,12,13,14 cleanup=pass`，仅 `started=` 时间不同。每轮两个 accept 前缀彼此一致，跨轮也一致（`registry_accept_prefix_identical_across_rounds=true`）。
- 所有 live gate 使用的 admission/artifact/context 常量保持一致：artifact `e70f6a8b9f280ff95a63ffd8d61b4fb6516309fbaa245e74716690e4cc9ec9cc`、admission id `f10a5b31-5ab9-5096-b8ac-dc27e7a53f30`、context digest `3fdd25bf1a224773603176c93c6ed80693a3fe5a6b6bcc6150a8ff08988b0700`。

## 4. 关键 digest

| 项目 | 值 |
|---|---|
| 原始完整运行 HEAD | `1fd5739b7c6a91e5e14ab234133a14f12df9d6c8` |
| D-G5-07 关闭后当前 HEAD | `059d3a788d242d4b089f49cc9595121c8f81d19d` |
| G5 guarded step digest（step 14） | `57e1f9fbfd4ed98b2920c1ab42141f0ec627f86b07816a7b8c4715faaa985a8d` |
| resolver manifest SHA-256（当前） | `d52594aa63828f339033c73710e9cb6ac0bdf202992b3cb47520f16285664ff9` |
| resolver manifest SHA-256（原始完整运行） | `402285f03709836e9300f747f685cf98dafaec9fcf546061ef23a83e9c115544` |
| resolver binary SHA-256（两轮） | `d8e1fdacc7ef46401ec6429c92831455ace997fee8bd9f0b0d392bbefd304dbb` |
| resolver source-tree SHA-256 | `753d174b903423584974c5eb4a563705fa9d67be95f6656399dea38364ac7d93` |
| resolver Cargo.lock SHA-256 | `8135e4d57ec8b5d964e6744a367a949b74e0df83ee3e7f0d14763530d6390824` |
| parser coordinate | `wasmparser-0.263.0+wit-parser-0.263.0+wasm-tools-1.263.0` |
| expected WIT source digest | `88347c0fd803bad0fbf0e07a64d70850905af5e590fac377048aec1d3b5d7bfc` |
| expected surface digest | `b7ef464dcc8cf7d1a3c50a2ddb1ae1040758539993efc1d16b6894ad3ecab334` |
| canonical resolved payload | 182 bytes / `6f98b7404a875509c79b35393cd8211d6eb7dddf8db74b0ae11f9944bc05b7a4` |
| Python oracle surface digest | `b7ef464dcc8cf7d1a3c50a2ddb1ae1040758539993efc1d16b6894ad3ecab334` |
| artifact digest | `e70f6a8b9f280ff95a63ffd8d61b4fb6516309fbaa245e74716690e4cc9ec9cc` |
| admission id | `f10a5b31-5ab9-5096-b8ac-dc27e7a53f30` |
| admission context digest | `3fdd25bf1a224773603176c93c6ed80693a3fe5a6b6bcc6150a8ff08988b0700` |
| section digest `capabilities` | `71222b17c9d7c1ba8b572b189dfd098a428883370f5b0eeeec0b6c6cb5edcc05` |
| section digest `exports` | `fc525ab56b6d91ca051d7e5054516a12750bd4f470f3c97dc01ebfb468e10a9c` |
| section digest `imports` | `ba55afd2af153480f2dfecace19783ed2bb7396b9ae8d24d08be93698ce8a409` |
| section digest `pgagent_component` | `4d46c3babbfe6e6f67a127ed042f43d6464aa2ff669a6ff0071d3524647ef2bd` |
| CBOR profile SHA-256 | `6d6ad3a2cc3d468866c2d065c4847fb500c8e1b63031f7692704ba98652e97c7` |
| CBOR corpus digest | `2b8d46060058f2713b4fa9cbf971e0b0404f479273aa83b6d43b5549dae74b0f` |
| CBOR manifest SHA-256 | `6029bd1e8fe1d94ed7fba238318747f6fcfc4a37e5709b8ff6a7ee38f40056a2` |
| G0 freeze index SHA-256 | `94711e900dd40f1854ccff42a5fad1fba5930140b22c6a7075cb4baf8b07fc07` |
| G0 validator SHA-256 | `6d86548f73543c3d60c6c7eb4f1b425a6d0d18bb370ba462401366aa3eeb952e` |
| G0 validation-summary SHA-256 | `72f2dad39857f33655b3fbd3bb3d23a274caead4fef989cff469ae07d2856e93` |
| step 14 `sql/schema.sql` SHA-256（未改） | `c0dc9bf8e696b52dda8413eee704b554cb56a9163b522c5447fc4e50e99bada6` |
| step 14 `ddl_manifest.json` SHA-256（未改） | `b55e079e17e1a0ea7c9efef594c16c329ec630373f8ef9558dcd78acbdce9c50` |
| `expected_contract_manifest.json` SHA-256（未改） | `ba49c2565ca5f5760d41d824b3fc9542fa8b5ebf0f6a972fdaf9b797f32f3a2d` |
| `uv.lock` SHA-256（未漂移） | `115dc4d5c73ca7f20d97a55d1785a05784f8b8418f3264396242708a7d29fc10` |

commit `059d3a7` 只修改 resolver manifest 的集成元数据；resolver binary/source-tree/Cargo.lock/parser pins 与上述值一致，未变化。

## 5. G0/G1 集成与 CBOR gate

以下结果来自第 4 步原始完整运行后的验证；D-G5-07 关闭只改 G5 测试、resolver manifest 元数据和 resolver-pin 报告，未触及 G0/G1/CBOR 路径，因此 follow-up 未重跑 `test_contracts.py` 与 `test_g5_cbor_profile.py`。文档编辑后重新运行 `validate_g0_artifacts.py`，仍为 `overall_status=pass`。

| 命令 | 退出码 | 结果 |
|---|---:|---|
| `python3 docs/designs/v29-g0/validate_g0_artifacts.py` | 0 | `overall_status=pass`；JSON 8/8、manifest file digests 8/8、vector coverage 48/48、vector digests 48/48 + executable closed set 5/5、freeze index 42/42、CBOR profile 15244 bytes / `6d6ad3a2cc3d…`、corpus 7 files / `2b8d46060058…`、15 manifest files / 0 failures、SQL static 34 functions（32 public + 2 helpers） |
| `python3 docs/designs/v29-g0/validate_pgagent_component_freeze.py` | 0 | `pgagent_component_freeze=pass artifacts=4 index=docs/reviews/v29-g0-pgagent-component-declaration-freeze.md` |
| `uv run --frozen python v29/tests/test_contracts.py`（经 scratch 重定向 wrapper） | 0 | `cases=399; coverage_rows=48; partition=5/8/35; vectors_pass=0`；`static_preflight=pass`；`freeze=pass artifacts=42 companions=3 validator_runs=1`；`reference_shape=pass files=6 functions=34 public=32 helpers=2 search_paths=34`；`executable_equivalence=pass steps=5 entries=682 by_step=1:76,2:272,3:227,4:60,5:47`；`policy=pass`；`hygiene=pass`；`migration_accept=pass_green exit_code=0 vectors_pass=5` |
| `uv run --frozen python v29/tests/test_g5_cbor_profile.py`（经 scratch 重定向 wrapper） | 0 | `cases=6814; corpus_cases=199; positive=60; negative=139; error_categories=22; rust_toolchain=1.96.0; rust_unit_tests=10` |

`test_contracts.py` 的 live G1 acceptance 生成的 receipt/coverage 写在 `v29/.scratch/g5-admission-dual-repro/post/pg-scratch/receipts/`，没有写入 `v29/.scratch/receipts/`。CBOR gate 的 Rust target 与 summary 写在 `v29/.scratch/g5-admission-dual-repro/post/cbor-freeze/`。

## 6. 路径范围登记摘要

已更新 `docs/designs/v29-multilang-cordis-agent-2026-12-09.md` §13.4 的 **G5 Create/Modify 行**；G2/G3/G4/G6/G7/G8 行逐字未变。D-G5-07 关闭未改变该范围登记。

- **Create（27 项）：**
  - crate/toolchain：`v29/wasm/pgagent_wasm/Cargo.toml`、`Cargo.lock`、`rust-toolchain.toml`、`pgagent_wasm.control`、`toolchain.lock`；
  - manifests/SQL：`executor_ddl_manifest.json`、`runtime_manifest.json`、`sql/pgagent_wasm--1.0.0.sql`、`sql/schema_v2_executor.sql`；
  - Rust 源：`src/lib.rs`、`src/runtime.rs`、`src/resolver.rs`、`src/trust_chain.rs`、`src/executor.rs`、`src/budget.rs`、`src/firewall.rs`、`src/receipt.rs`；
  - resolver：`resolver/**`、`resolver_manifest.json`；
  - executor gates：`v29/tests/test_wasm_executor.py`、`test_g5_executor_registry.py`、`test_g5_executor_role_audit.py`、`test_g5_executor_trust_chain.py`、`test_g5_executor_budget.py`、`test_g5_executor_firewall.py`；
  - review 工件：`docs/reviews/v29-g5-conformance-matrix.md`、`docs/reviews/v29-g5-deviation-ledger.md`。
- **Modify（12 项）：**
  - `v29/migrations.py`、`v29/wasm/pgagent_wasm/migrations.py`、`v29/tests/test_contracts.py`、`v29/tests/test_g5_registry.py`、`v29/README.md`；
  - 既有 `v29/tests/test_g5_*.py` 中确需新增 executor 断言的 gate：`test_g5_expected_contract.py`、`test_g5_resolver_pin.py`、`test_g5_admission.py`、`test_g5_role_audit.py`、`test_g5_approval.py`、`test_g5_trust_chain_matrix.py`、`test_g5_cbor_profile.py`（行内注明仅在确需新增 executor 断言时修改）。
- 旧 G5 行中的 `v29/wasm/pgagent_wasm/control`、`v29/wasm/pgagent_wasm/wit/fiber-core.wit`、`v29/wasm/pgagent_wasm/sql/schema.sql` 已从 executor 范围行移除：实际文件名是 `pgagent_wasm.control`；不另建 `wit/fiber-core.wit`（expected WIT 继续由 `contracts/pgagent-fiber-core-1.0.0-fiber/expected.wit` 作为独立 authority）；`sql/schema.sql` 按 Oracle 裁决 §6 明确禁止修改，step 14 digest 保持不变。
- 未修改 G0 freeze index、`0006_wasm.sql`、冻结 G1–G4 文件、`v29/tests/**`、`v29/wasm/**`、`v29/migrations.py`、`uv.lock`、`v26/**`。

## 7. 偏差、失败与剩余阻塞

**Gate 失败：无。** 最终两轮七个 gate、G0 两个 validator、`test_contracts.py`、`test_g5_cbor_profile.py` 全部 exit 0。

**D-G5-07（已关闭）：** 原始发现是 `test_g5_role_audit.py` 和 `test_g5_approval.py` 仍使用历史 spike v1 resolver（digest `fc713059c8b061d7cbba5ddfbdc52fdef54e470efa247d354707ebaf96a70a78`）构造 admission envelope。关闭证据：

- commit `059d3a788d242d4b089f49cc9595121c8f81d19d`（`v29: switch remaining G5 gates to the pinned resolver`）将这两个 gate 改为通过 `resolver_pin.pinned_resolver_binary()` / `resolver_manifest.json` 使用 pinned resolver；manifest 的 integration 列表也已包含 `test_g5_role_audit.py` 与 `test_g5_approval.py`。
- D-G5-07 关闭后，在 round-1 与 round-2 各重跑 `test_g5_role_audit.py --live` 和 `test_g5_approval.py --live`，四次命令全部 exit 0；最终计数为 role-audit **339**、approval **71**（两轮一致）。
- **剩余约束仍然存在：** step 14 SQL 只检查 `resolver_coordinate = parser_coordinate` 和 `resolver_digest` 为 64-hex，不比较 `resolver_digest` 与 `resolver_manifest.json` 的 `binary.sha256`；executor trust chain 必须在进入 guest 前执行该精确比对。

**剩余阻塞/约束：**

1. executor deep plan 仍 HOLD；production executor、step 15 migration、native executor、budget/firewall/receipt 尚未实现。本次 reproduction 只覆盖 admission/approval/trust-chain，不声称 guest 执行、真实 host import、second ledger 或 production enablement。
2. step 14 SQL 层不校验 `resolver_digest` 值等于 `resolver_manifest.json`（resolver pin 报告 §7.1 已记录）；该精确绑定仍是 executor trust chain 的强制义务。
3. resolver 可复现性只证明同一 host（`aarch64-apple-darwin`）、Rust 1.99.1、离线 registry 下两轮 clean build 字节相同；未声称跨 host/跨平台可复现。
4. G0 freeze baseline 仍为 42 artifacts；未来任何 G0 freeze index/validator/summary 变化都必须同步 `v29/migrations.py` 与 `v29/tests/test_contracts.py` 的 companion digests/row-count，否则 fail-closed。
5. 未创建 owner signoff/activation，未 commit/push。

## 8. 写入文件

- `docs/reviews/v29-g5-admission-dual-reproduction-2026-12-26.md`（本文件；已更新为 D-G5-07 关闭后的最终计数与证据）
- `docs/reviews/v29-g5-admission-conformance-matrix.md`（追加双轮证据小节；已更新最终计数与 D-G5-07 关闭说明）
- `docs/reviews/v29-g5-admission-deviation-ledger.md`（追加 D-G5-07；已标记 closed 并记录关闭证据）
- `docs/designs/v29-multilang-cordis-agent-2026-12-09.md`（仅 §13.4 G5 Create/Modify 行）
- `v29/.scratch/g5-admission-dual-repro/**`（私有证据/日志；含重跑日志、归档日志与最终摘要）

未修改：`v29/tests/**`、`v29/wasm/**`、`v29/migrations.py`、G0 文件、`uv.lock`、`v26/**`、`docs/plans/v29-aw-plugin-layer-shape-2026-12-20.md` 及其它未列路径。

## Appendix A — 证据文件

| 证据 | 路径 |
|---|---|
| 原始基线哈希（HEAD `1fd5739`） | `v29/.scratch/g5-admission-dual-repro/baseline-hashes.json` |
| D-G5-07 关闭后基线哈希（HEAD `059d3a7`） | `v29/.scratch/g5-admission-dual-repro/baseline-hashes-d-g5-07-closed.json` |
| 最终双轮机器摘要 | `v29/.scratch/g5-admission-dual-repro/summary.json` |
| 原始双轮机器摘要（归档） | `v29/.scratch/g5-admission-dual-repro/summary-pre-d-g5-07-closed.json` |
| round-1 最终日志/manifest | `v29/.scratch/g5-admission-dual-repro/round-1/logs/`、`round-1/round-manifest.json` |
| round-2 最终日志/manifest | `v29/.scratch/g5-admission-dual-repro/round-2/logs/`、`round-2/round-manifest.json` |
| 原始 role-audit/approval 日志（归档） | `round-1/logs/pre-d-g5-07-closed/`、`round-2/logs/pre-d-g5-07-closed/` |
| 原始 round manifest（归档） | `round-1/round-manifest-pre-d-g5-07-closed.json`、`round-2/round-manifest-pre-d-g5-07-closed.json` |
| resolver pin 证据（两轮，原始完整运行） | `round-1/resolver-pin/test-evidence/resolver-pin-evidence.json`、`round-2/resolver-pin/test-evidence/resolver-pin-evidence.json` |
| resolver clean-build 二进制（两轮） | `round-1/resolver-pin/test-build/target/release/v29-dig-surface-resolver`、`round-2/...`（SHA-256 相同） |
| registry accept 证据（两轮） | `round-N/shadow-root/v29/.scratch/g5-admission-closeout/accept-run-{1,2}.txt`、`guarded-step-sha256.txt` |
| G0/G1/CBOR 后置日志 | `v29/.scratch/g5-admission-dual-repro/post/logs/` |
| `test_contracts` receipt/coverage | `v29/.scratch/g5-admission-dual-repro/post/pg-scratch/receipts/` |
| 重定向 runner | `v29/.scratch/g5-admission-dual-repro/runner/run_gate.py`、`runner/run_round.py` |

## Appendix B — 当前 Gate 源文件与 pin 文件 SHA-256

| 文件 | SHA-256 |
|---|---|
| `v29/tests/test_g5_expected_contract.py` | `5f1b71c62a3c696ef025caf44de99dd5cd9b26360de06a8943ef5aadfac6090c` |
| `v29/tests/test_g5_resolver_pin.py` | `4a9975bb3116554966d367c57cf49059dcd84d908ce40732f01834a663acc1aa` |
| `v29/tests/test_g5_registry.py` | `1db039a15396475a30dd258b0675ff95df5765c6f63249e921ee80620ea38ea5` |
| `v29/tests/test_g5_admission.py` | `267219f223af773805a33e86bbc8991cb2ba0c7340b6a09cbc0f369f75f2e5a1` |
| `v29/tests/test_g5_role_audit.py` | `ad6485bde332ccba8ec4d399fb46fd9d8b81843a4c8869980569c95acf1cf27f` |
| `v29/tests/test_g5_approval.py` | `640249084c5cb3da8067f66422fa3b0c57a8c8fc696e3169d3ee875163537e2c` |
| `v29/tests/test_g5_trust_chain_matrix.py` | `67ba0544a44db003ac6aebcf72e2a5c4d0f847e770419a9135645537ac54163d` |
| `v29/tests/test_g5_cbor_profile.py` | `fbe009f2e2679dc9bc9d1d5b4d75ec842b9dd0292eb8fed0e204c4915214888a` |
| `v29/wasm/pgagent_wasm/resolver_manifest.json` | `d52594aa63828f339033c73710e9cb6ac0bdf202992b3cb47520f16285664ff9` |
| `v29/wasm/pgagent_wasm/contracts/pgagent-fiber-core-1.0.0-fiber/contract.json` | `fa9624e702404e3dda2e613ec8ec5f6029f1b7c5769a70277d4a6e7e2cbaf048` |
| `v29/wasm/pgagent_wasm/contracts/pgagent-fiber-core-1.0.0-fiber/expected.wit` | `03ee295b1c3d593e064eae1180acf58c052cee21f6a311bc47b1aef989cfde90` |

`test_g5_role_audit.py`、`test_g5_approval.py`、`test_g5_resolver_pin.py` 与 `resolver_manifest.json` 在 commit `059d3a7` 中更新；其余 gate 源文件与上表一致、未变。
