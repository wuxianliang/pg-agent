# V25 B3 validator-scenario semantics repair focused review

日期：2026-12-08（UTC artifact timestamps 为 2026-12-07）

审查对象：B3 validator-scenario semantic migration 与 F2 provenance repair 的 pre-commit lane state。权威计划为 `docs/plans/v25-b3-validator-scenario-addendum-2026-12-08.md` §10–§11；既有 provenance 证据为 `docs/reviews/v25-m1-m4-repair-evidence-2026-12-08.md`。

审查性质：最终 focused verification/review slice。本文不重跑 E2 conformance，因为协调者已在 docs 写入前执行 mandatory final rerun；再次重跑会制造更新的 run id/digest 并使 final provenance 失效。本文只做静态检查、独立 digest/invariant 复算、fmt/clippy/test/build_vectors 复核，以及 write-scope/hard-boundary diff 审查。

## 0. Verdict

**Verdict：accept（限本 pre-commit lane 的 B3/F2 implementation acceptance）。**

含义精确限定如下：

1. 在当前工作树冻结输入上，addendum §11 items 1–10 全部满足；B3 的 runtime/validator semantic split 与 F2 的 provenance correction 可判为 implementation-acceptance 通过。
2. **B3 implementation commit hash 目前不能存在，也没有被记录。** 这些 implementation/vector/artifact bytes 尚未由协调者提交；任何 implementation hash 只能在协调者之后实际 commit 产生后另行记录。本文不猜测、不预写、不自引用该 hash。若协调者提交的内容与本次核验 bytes 有任何语义 drift，本 verdict 不自动转移到该 commit。
3. 这不是 production approval，不打开 E4b；E4b 仍 **blocked**。本 review 不授权 V26 production seam、PostgreSQL adapter、真实 provider/network/database、daemon/session、host import、multi-owner/multi-host、parity/shadow/UI compatibility 或生产批准。

## 1. Final-state inputs and non-rerun discipline

协调者已建立的最终输入被本 review 视为 mandatory final provenance：

- final E2 run id：`E2-20261207T154815Z-local`；
- final E2 exit：0；
- final E2 stdout exactly：`E2 conformance verdict=pass_green coverage=complete`；
- 本 review **没有**重跑 E2 conformance。

本 review 对 receipt/coverage/report 做只读复核：`e2_receipt.json` 内 `run_id` 确为 `E2-20261207T154815Z-local`，`verdict="pass_green"`，counts exactly `total=39,pass=39,fail=0,missing=0,not_applicable=0`；coverage `verdict="complete"`；fault report schema `v25-process-fault-report-v4`、`verdict="complete"`。

## 2. Verification command table

所有命令均从仓库根执行。`python3 - <<'PY' ... PY` 行是 ephemeral here-doc checker；未写入仓库文件。表中 exit 是本 review 实跑退出码，唯独 final E2 rerun 行记录协调者已执行的 mandatory run。

| # | command | exit | result / classification |
|---:|---|---:|---|
| 1 | `git status --short` | 0 | 工作树含本 lane 修改以及 unrelated `.gitignore`/`uv.lock`/`docs/designs/v26-*`/`v26/**` dirty/untracked files；后者未纳入本验收。 |
| 2 | `git diff --name-only -- v25 docs/reviews/v25-m1-m4-repair-evidence-2026-12-08.md` | 0 | 输出 exactly 12 个本 lane pre-review 修改文件，见 §7.1。 |
| 3 | `cargo +1.96.0 fmt --manifest-path v25/process/Cargo.toml -- --check` | 0 | pass。 |
| 4 | `cargo +1.96.0 clippy --manifest-path v25/process/Cargo.toml --workspace --all-targets --locked --offline -- -D warnings` | 0 | pass，warnings denied。 |
| 5 | `cargo +1.96.0 test --manifest-path v25/process/Cargo.toml --locked` | 0 | 68/68 passed；integration/bin/doc test rows 0 failure。 |
| 6 | `cargo +1.96.0 run --manifest-path v25/process/Cargo.toml --locked --bin v25_process_build_vectors` | 0 | stdout `wrote v25/process/vectors/e2_vectors.json`；before/after sha256 both `39970511ee99dbed4596f172197a978f68043c8936d861ef08fe174dcc5473db`，byte-identical comparison exit 0。 |
| 7 | `cargo +1.96.0 run --manifest-path v25/process/Cargo.toml --locked --bin v25_process_conformance -- --milestone E2 --manifest v25/process/conformance/e2_manifest.json --vectors v25/process/vectors/e2_vectors.json --receipt-out v25/process/conformance/e2_receipt.json --coverage-out v25/process/conformance/e2_coverage.json --fault-report-out v25/process/conformance/e2_fault_injection_report.json` | 0 | **协调者 mandatory final rerun，非本 review 重跑**；run `E2-20261207T154815Z-local`；stdout exactly `E2 conformance verdict=pass_green coverage=complete`。 |
| 8 | migration invariant checker：ephemeral Python 比较 `git show HEAD:v25/process/vectors/e2_vectors.json` 与当前 vector file | 0 | PASS；详细结果见 §3。 |
| 9 | report invariant checker：ephemeral Python 检查 `v25/process/conformance/e2_fault_injection_report.json` 与 vector declarations | 0 | PASS；详细结果见 §4。 |
| 10 | independent digest checker：ephemeral Python 对 14 个 final artifacts 重算 bytes/sha256/mode，并隔离比对 evidence §5、process/owner README rows | 0 | PASS；14/14 rows exact，见 §5.2。 |
| 11 | artifact mode/secret-marker/receipt status checker：ephemeral Python 扫描 13 个 generated artifacts + receipt/coverage/report status | 0 | PASS；generated artifacts modes 全部 `0600`，secret/provider markers 0 hit，receipt/coverage/status/io/retry checks pass，见 §5.3。 |
| 12 | provenance scan S1（exact command 见表后 Scan commands） | 0 | 5 个 hits 全部位于 evidence §10 explicit superseded/intermediate historical section（lines 288,289,294,295,296）；三个 README 0 hit；current status/final table 0 hit。 |
| 13 | static semantic scan S2 plus JSON-aware classifier（exact scan command 见表后 Scan commands） | 0 | legacy consumption/report-v2/20-injection tokens 0 hit；`argv.build`/`env.build` 只在 retired-alias metadata/explanation；`exceed_stdout` 只在 valid `stdout.read` rows 或 forbidden-pair explanatory metadata/documentation；详细分类见 §5.4。 |
| 14 | E1 trigger diff：`git diff --name-only -- v25/core` 并按 path 分类 | 0 | 仅 `v25/core/README.md`；`v25/core/src`、`v25/core/vectors`、`v25/core/conformance` 均 empty diff。 |
| 15 | E3 trigger diffs：对 `v25/process/src/profile.rs`、`src/frame.rs`、`src/descriptor.rs`、`src/artifact.rs`、`src/spawn_unix.rs`、`fixtures/invoke_fixture.py`、`src/fixture.rs`、`v25/owner` 分别执行 `git diff --name-only -- <path>` | 0 | 前七个 process replay inputs 全部 empty diff；`v25/owner` 仅 `v25/owner/README.md`。详细 rationale 见 §6。 |
| 16 | hard-boundary path diff scan：对 production executor/frame/descriptor/artifact/spawn/fixture、`v25/core/src`、`v25/core/vectors`、`v25/core/conformance`、`v25/owner/src`、`v25/owner/tests`、`v25/owner/vectors`、`v25/owner/conformance` 执行 `git diff --name-only` | 0 | 全部 empty；semantic/replay seams 未被修改，见 §7.2。 |
| 17 | modified-Rust boundary scan wrapper over `v25/process/src/faults.rs`、`v25_process_build_vectors.rs`、`v25_process_conformance.rs`：第一张网扫 network/db/provider/wasmtime/V24/V26 imports，第二张网扫 `std::process::Command`/`Command::new`/`.spawn()`/`.output()`/`.status()`；wrapper 要求两个 `rg` 均为 no-hit exit 1 | 0 | wrapper pass；dependency/import scan `rg_exit=1`（0 hit），process-command scan `rg_exit=1`（0 hit）。文件中的 `std::process::ExitCode` 只是 CLI exit type，不是 process-spawn seam。 |
| 18 | `git diff --check -- v25 docs/reviews/v25-m1-m4-repair-evidence-2026-12-08.md` | 0 | whitespace/error check clean。 |
| 19 | receipt/coverage cross-artifact provenance checker：ephemeral Python 对 E1/E2/E3 receipt/coverage embedded sha256 与 current file bytes 交叉复算 | 0 | E1/E2/E3 all PASS；final run ids exactly `E1-20261207T131146Z-local`、`E2-20261207T154815Z-local`、`E3-20261207T131151Z-local`。 |
| 20 | runner integrity spot check：`wc -l`、tail inspection、newline/brace-delta scan | 0 | runner 3025 lines、ends with newline、brace delta 0、tail `main` structure coherent；见 §8 item 6。 |

Scan commands（保留为 fenced block，避免 Markdown table 对 `|` 的转义改变命令文本）：

```bash
# S1 — provenance scan
rg -n '3274e48|uncommitted working tree|E1-20261207T115608Z-local|E2-20261207T115907Z-local|E3-20261207T122421Z-local' \
  docs/reviews/v25-m1-m4-repair-evidence-2026-12-08.md v25/core/README.md v25/process/README.md v25/owner/README.md

# S2 — static semantic scan
rg -n 'observed_runtime_effect_only|20/20.*injection|v25-process-fault-report-v2|argv\.build|env\.build|exceed_stdout' \
  v25/process/README.md v25/process/vectors/e2_vectors.json v25/process/conformance/e2_fault_injection_report.json
```

S1/S2 的 raw `rg` 输出因 vector/report 是单行 canonical JSON 而不可直接人工分行阅读；因此本 review 用 §5.4 的 JSON-aware classifier 对命中语义进行分类，而不是把单行 raw output 当作充分证据。

## 3. Migration invariant verification（39/50）

### 3.1 Result

Migration invariant checker verdict：**PASS**。

Baseline 是 `git show HEAD:v25/process/vectors/e2_vectors.json`；current 是工作树 `v25/process/vectors/e2_vectors.json`。检查不是只看 count，而是逐 vector id join 后比较 object fields、fault cardinality、digest/content diff 与 forbidden/retired pairs。

### 3.2 Exact facts

- current vector count = **39**；baseline vector count = **39**。
- current declaration count = **50**；baseline declaration count = **50**。
- vector id order/set preserved exactly。39 ids 为：`E2-ART-001 E2-ART-002 E2-ART-003 E2-ART-004 E2-ART-005 E2-ART-006 E2-ART-007 E2-ART-008 E2-ART-009 E2-CLASS-001 E2-CLASS-002 E2-CLASS-003 E2-CLASS-004 E2-CLASS-005 E2-CLASS-006 E2-CLASS-007 E2-CLASS-008 E2-CLASS-009 E2-CLASS-010 E2-CLASS-104 E2-WIRE-001 E2-WIRE-002 E2-WIRE-003 E2-WIRE-004 E2-WIRE-005 E2-WIRE-006 E2-WIRE-007 E2-WIRE-008 E2-WIRE-009 E2-WIRE-010 E2-WIRE-106 E2-WIRE-107 E2-WIRE-108 E2-WIRE-109 E2-WIRE-206 E2-WIRE-207 E2-WIRE-208 E2-WIRE-209 E2-WIRE-308`。
- 对每个 vector id，`expected`、`kind`、`harness`、`requirement_ids` 全部 unchanged；每个 vector 的 declaration cardinality unchanged。
- 这里的 “declarations preserved” 指无 declaration 丢失、减少或 cardinality drift；批准的五个 entries 内的 fault stage/action labels 按 addendum migration rule 改变，不是 declaration removal。
- non-digest content diff ids exactly：`E2-ART-003`、`E2-ART-005`、`E2-ART-006`、`E2-WIRE-009`、`E2-WIRE-010`。
- embedded `vector_digest` changed ids exactly同上五条；其余 34 条 digest unchanged。
- 50 个 fault objects 全部保持 exact keys `action,args,at`，且 `args` 全部仍为 `{}`；没有新增 keys。
- 同一 vector 内 exact `(at,action)` uniqueness violations = **0**；同一 `at` distinct actions 仅在批准形状中存在。
- retired/forbidden zero counts：
  - `argv.build` declarations = **0**；
  - `env.build` declarations = **0**；
  - `frame.encode/exceed_stdout` declarations = **0**。
- exact migrated counts：
  - `descriptor.binding` declarations = **5**，actions exactly `tamper_argv×2`、`tamper_env×2`、`tamper_cwd×1`；
  - `descriptor.validate/leak_forbidden_env` = **1**；
  - `frame.encode/exceed_request` = **1**；
  - `stdout.read/exceed_stdout` = **2**，仍属真实 stdout pipe/read cap injection。
- fault object exact-key check independent result：50 checked、0 bad。

## 4. Report v4 semantics and counts

Report invariant checker verdict：**PASS**。检查对象为 `v25/process/conformance/e2_fault_injection_report.json` 并与 current vector declarations 交叉 join。

### 4.1 Schema/mode/required arrays

- `schema_version` exactly `v25-process-fault-report-v4`。
- `consumption_mode` exactly `runtime_injection_exact_effect; validator_scenario_input_driven; supplemental_scenario_non_required; declarations_never_imply_coverage`。
- `declaration_use` exactly `install_and_validation_only; declarations never imply coverage`。
- 不存在 standalone/legacy claim `observed_runtime_effect_only`。
- `required_runtime_injection_points` exactly 14 points in order：`artifact.verify`、`runtime.verify`、`spawn.before`、`spawn.exec_error_pipe`、`stdin.write`、`stdout.read`、`stderr.read`、`deadline.wait`、`child.exit`、`child.reap`、`process_group.kill`、`cleanup.verify`、`response.decode`、`response.classify`。
- `required_validator_scenario_points` exactly 5 points in order：`descriptor.load`、`descriptor.validate`、`artifact.resolve`、`frame.encode`、`descriptor.binding`。
- `retired_stage_aliases` exactly stages `argv.build`、`env.build` with replacement metadata。
- `forbidden_legacy_pairs` exactly `spawn.before/tamper_cwd` 与 `frame.encode/exceed_stdout`。

### 4.2 Validator contracts

`validator_scenario_contracts` exactly **12** entries、12 unique `(vector_id,at,action)` keys：

1. `E2-ART-003 descriptor.binding/tamper_argv`
2. `E2-ART-003 descriptor.binding/tamper_env`
3. `E2-ART-003 descriptor.binding/tamper_cwd`
4. `E2-ART-005 descriptor.validate/return_invalid`
5. `E2-ART-006 descriptor.validate/leak_forbidden_env`
6. `E2-ART-008 artifact.resolve/return_invalid`
7. `E2-ART-009 descriptor.load/corrupt_bytes`
8. `E2-ART-009 descriptor.validate/return_invalid`
9. `E2-WIRE-009 frame.encode/exceed_request`
10. `E2-WIRE-010 descriptor.validate/return_invalid`
11. `E2-WIRE-010 descriptor.binding/tamper_argv`
12. `E2-WIRE-010 descriptor.binding/tamper_env`

每条 validator coverage row 都 joins exactly one contract；`stage_boundary`/`predicate` 非空且与 contract projection exactly equal。`descriptor.binding` row 的 coverage actions 含 `tamper_argv×2`、`tamper_env×2`、`tamper_cwd×1`，三个 migrated obligations 均可见。

### 4.3 Counts and one-to-one consumption

机器复算结果：

| metric | exact value |
|---|---:|
| vectors | 39 |
| declarations | 50 |
| consumed declarations | 50 |
| runtime-injection flat consuming rows | 20 |
| validator-scenario flat rows | 12 |
| validator-scenario consuming rows | 12 |
| supplemental flat rows | 20 |
| supplemental consuming rows | 18 |
| supplemental non-consuming rows | 2 |
| consuming rows total | 50 |
| flat rows total | 52 |
| runtime required covered | 14/14 |
| validator required covered | 5/5 |

Exactly two non-consuming supplemental rows：

- `E2-CLASS-002 stderr.read/exceed_stderr`（fixture stderr suite）；
- `E2-WIRE-005 response.decode/return_invalid`（fixture meta malformed suite）。

Both rows have `consumes_declaration=false` and no `sequence`。所有 consuming rows 的 `(vector_id,sequence,at,action)` 集合与 50 个 vector declarations 的数组顺序一一对应；无 duplicate consumption、无 consumed-but-undeclared row、无 missing declaration。non-consuming supplemental rows 不参与 cursor advancement 或 declaration count。

### 4.4 Projection integrity

`runtime_injection_rows` 是 flat `runtime_injection_consumptions` 按 point 过滤/分组后的 exact projection；`validator_scenario_rows` 是 flat `validator_scenario_coverage` 的 exact projection，且 `contract_refs` 也由同一 flat rows 投影。未发现手写独立 rows 与 flat arrays drift。

`verdict="complete"` 与 completeness rule 一致：14/14 runtime rows 全部 `runtime_injection_covered`，5/5 validator rows 全部 `validator_scenario_covered`，无 retired alias consumption、无 forbidden legacy pair consumption、无 validator scenario 混入 runtime rows、无 supplemental scenario 用于满足 required rows。

## 5. Provenance repair and artifact integrity（F2）

### 5.1 Commit/run provenance

- M1–M4 implementation commit exactly `55de3e40a83455cc75574a208962f3c1d8de770f`（`55de3e4`），subject `v25: bind settlement facts, propagate process metadata, enforce dispatch expiry`。
- B3 addendum plan/document commits exactly：
  - `0d125dfd1296686785a90c4a281d78c059fa0a22`（`0d125df`，`v25: add B3 validator scenario semantics addendum`）；
  - `07cda4464762212c2a4f4e548a8c30b3343449e8`（`07cda44`，`v25: finalize B3 validator scenario semantics addendum`）。
- 三者互不相同；两个 addendum commits 是 plan/document commits，不是 M1–M4 implementation commit，也不是 B3 implementation commit。
- 当前 review 时 HEAD 是 unrelated later commit `5a61d0d3e670d4fb7c80fdb99a0b67e43691e4a4`（`v26: add offline execute-step observation adapter`）；`55de3e4` 与 addendum commits 均是其 ancestors。该 V26 commit/dirty lane 不属于本验收。
- final run ids exactly：
  - E1 committed run `E1-20261207T131146Z-local`；
  - E2 final mandatory rerun `E2-20261207T154815Z-local`；
  - E3 committed run `E3-20261207T131151Z-local`。
- evidence 的旧 base `3274e48`、旧 intermediate run ids 与 “uncommitted working tree” 只存在于 §10 explicit superseded/intermediate historical section；current status/final table 不命中这些 stale tokens。
- 本 review 与 evidence 均**没有**猜测或记录 B3 implementation commit hash。

### 5.2 Independent digest recomputation

以下 bytes/sha256/mode 是本 review 对当前 files 独立重算，并已逐行隔离比对 evidence §5 final table（14/14 exact）以及 process/owner README digest rows（10/10 exact）。E1 vector 是 input vector，保留 `0644`；generated artifacts 的 mode 检查见 §5.3。

| artifact | bytes | sha256 | mode |
|---|---:|---|---|
| `v25/core/vectors/e1_vectors.json` | 19784 | `f998edb5b97219dcf37f0bd015371a6de6e0e684a46530a4360a9e9a91b9eee0` | `0644` |
| `v25/core/conformance/e1_manifest.json` | 20360 | `5914a55624f140c0ff719f7767bf4806ba5fe0398d88940a1fa87cb48bda9e2f` | `0600` |
| `v25/core/conformance/e1_receipt.json` | 8494 | `896d97b0d7eaf17ae3c334347c41f034dfba4568aa85f2584a6bc84bffeb1775` | `0600` |
| `v25/core/conformance/e1_coverage.json` | 5288 | `c62be5832277c31b691a6e5a59c44e8092a3b24013d15d72d41aa3629275a994` | `0600` |
| `v25/process/vectors/e2_vectors.json` | 17787 | `39970511ee99dbed4596f172197a978f68043c8936d861ef08fe174dcc5473db` | `0600` |
| `v25/process/conformance/e2_manifest.json` | 18285 | `88b734cd2523bee70b1cebf284801ee0bbbdc3fdb1c6675d2f5a531a4f2bd4e6` | `0600` |
| `v25/process/conformance/e2_receipt.json` | 7414 | `63c693d12aee8ea66f6686a9c8d2057c3e0eadd0bb9b2b22a5d0b9b77bde0314` | `0600` |
| `v25/process/conformance/e2_coverage.json` | 3572 | `d34d5de5448d87a6f33e92e407143ba47d4c2807d83fe72322115e6432fe6f87` | `0600` |
| `v25/process/conformance/e2_fault_injection_report.json` | 33174 | `f557b53a88d39968a5c7f049b9821b622d0618410293f3b02ac632a572477e1f` | `0600` |
| `v25/owner/vectors/e3_vectors.json` | 14107 | `9fede93ab72651b332995b6fe4642973516c4d02ccb5fefd7f25a94093998413` | `0600` |
| `v25/owner/conformance/e3_manifest.json` | 14776 | `08d8658b2b8956af26cfba5714b574f818af9011a17bb010f58640b26e2a876f` | `0600` |
| `v25/owner/conformance/e3_receipt.json` | 5536 | `b72c3f0759061f79487c43bf2d5369eadced42b2a518f02f1de620e390e4ba00` | `0600` |
| `v25/owner/conformance/e3_coverage.json` | 6712 | `7c4ba0ee216edc75f5981e7b4e07f1a3da4463a9e5095616c8dcfe2a07b665e5` | `0600` |
| `v25/owner/conformance/e3_fault_injection_report.json` | 6964 | `d8e166cb85537b1a939cb56032c44c5fe4b1383073e0186afb482789d83c158d` | `0600` |

Receipt/coverage embedded digest cross-checks also pass：E1/E2/E3 receipts correctly name current run ids；receipts embedded manifest/vector sha256 与 current bytes 一致；coverage embedded manifest/receipt sha256 与 current bytes 一致。

### 5.3 Artifact mode/secret/status scan

对 13 个 generated artifacts（E1 manifest/receipt/coverage；E2 vector/manifest/receipt/coverage/fault report；E3 vector/manifest/receipt/coverage/fault report）独立扫描：

- Unix mode exactly `0600`：13/13 pass；
- markers `begin private key`、`bearer `、`sk-`、`xoxb-`、`deepseek_api_key`、`openai_api_key`、`pgpassword`、`authorization":`：0 hit；
- E2 receipt counts exactly `total=39,pass=39,fail=0,missing=0,not_applicable=0`；
- all 39 E2 result rows `status="pass"`；
- all result rows `retry_count=0`；
- all result rows `external_io_count` 与 vector `expected.external_io_count` exactly equal；
- pre-spawn rows `external_io_count=0` violations = 0；
- coverage `verdict="complete"`、totals `covered=6,missing=0,not_applicable=0`；
- fault report `verdict="complete"`。

### 5.4 Provenance/static-token hit classification

Provenance scan 的 5 个命中全部位于 `docs/reviews/v25-m1-m4-repair-evidence-2026-12-08.md` §10 explicit superseded section：line 288 (`3274e48`)、line 289 (`uncommitted working tree`)、lines 294–296（旧 E1/E2/E3 intermediate run ids）。`v25/core/README.md`、`v25/process/README.md`、`v25/owner/README.md` 0 hit；current status/final artifact table 0 hit。

Static semantic scan + JSON-aware classifier结果：

- `observed_runtime_effect_only`：0 hit；
- `20/20.*injection`：0 hit；
- `v25-process-fault-report-v2`：0 hit；
- vector file 中 `argv.build`/`env.build` = 0；`frame.encode/exceed_stdout` = 0；
- report rows/contracts/declarations 中 retired aliases 或 `frame.encode/exceed_stdout` = 0；
- `argv.build`/`env.build` 只出现在 report `retired_stage_aliases` explanatory metadata 与 process README line 138 的 retired-stage migration explanation；
- `exceed_stdout` 在 vector file 中出现 2 次，均为 valid `stdout.read/exceed_stdout`；在 report 中作为 valid `stdout.read` runtime rows（`E2-CLASS-003`、`E2-WIRE-009`）或 forbidden-pair explanatory metadata 出现；不作为 `frame.encode` row/contract/vector declaration 出现。

## 6. E1/E3 no-rerun rationale

### 6.1 E1

E1 conditional trigger checklist result：

| trigger family | diff result |
|---|---|
| `v25/core/src` | empty |
| `v25/core/vectors` | empty |
| `v25/core/conformance` | empty |
| shared conformance validator/digest/strict JSON/types/fake ledger/evidence/clock | empty（均在 `v25/core/src` 下） |
| `v25/core/README.md` | documentation-only diff |

因此 B3 addendum 不改变 E1 source/vector/conformance semantics；E1 是 evaluated conditional no-op，final provenance 沿用 committed run `E1-20261207T131146Z-local`。这不是“无需评估”；若未来任一 trigger 改变，必须真实重跑 E1。

### 6.2 E3

Addendum §9.2 trigger paths 复核结果：

| trigger path | current diff |
|---|---|
| `v25/process/src/profile.rs` | empty |
| `v25/process/src/frame.rs` | empty |
| `v25/process/src/descriptor.rs` | empty |
| `v25/process/src/artifact.rs` | empty |
| `v25/process/src/spawn_unix.rs` | empty |
| `v25/process/fixtures/invoke_fixture.py` | empty |
| `v25/process/src/fixture.rs` | empty |
| `v25/owner/**` | only `v25/owner/README.md` |

关键 nuance：后续 W9 owner README edit 是 documentation-only provenance update，不是 owner vectors/source/conformance replay input；它不 retroactively trigger E3 rerun。除此 README 外，`v25/owner/src`、`v25/owner/tests`、`v25/owner/vectors`、`v25/owner/conformance` 全部 empty diff。E3 因而是 evaluated conditional no-op，final provenance 沿用 committed run `E3-20261207T131151Z-local`。若未来任一 replay-input trigger path 改变，必须停止沿用该 evidence 并真实重跑 E3。

## 7. Write scope and hard-boundary verification

### 7.1 Exact pre-review modified file list

`git diff --name-only -- v25 docs/reviews/v25-m1-m4-repair-evidence-2026-12-08.md` 在本 review 写入前输出 exactly：

1. `docs/reviews/v25-m1-m4-repair-evidence-2026-12-08.md`
2. `v25/core/README.md`
3. `v25/owner/README.md`
4. `v25/process/README.md`
5. `v25/process/conformance/e2_coverage.json`
6. `v25/process/conformance/e2_fault_injection_report.json`
7. `v25/process/conformance/e2_manifest.json`
8. `v25/process/conformance/e2_receipt.json`
9. `v25/process/src/bin/v25_process_build_vectors.rs`
10. `v25/process/src/bin/v25_process_conformance.rs`
11. `v25/process/src/faults.rs`
12. `v25/process/vectors/e2_vectors.json`

本 final review slice 的新增/修改仅限：新增本文 `docs/reviews/v25-b3-semantics-repair-review-2026-12-08.md`；以及按用户授权在 `v25/process/README.md` 中把 runner 规模表述从约 2.0k 行修正为约 3.0k 行。除此之外未编辑其他文件。

### 7.2 Semantic/replay seams unchanged

以下路径 current diff 全部 empty：

- production executor/profile seam：`v25/process/src/profile.rs`；
- invoke wire/frame seam：`v25/process/src/frame.rs`；
- descriptor validation/canonical digest seam：`v25/process/src/descriptor.rs`；
- artifact/binding/runtime verification seam：`v25/process/src/artifact.rs`；
- process runtime seam：`v25/process/src/spawn_unix.rs`；
- fixture seams：`v25/process/fixtures/invoke_fixture.py`、`v25/process/src/fixture.rs`；
- core semantics/artifacts：`v25/core/src`、`v25/core/vectors`、`v25/core/conformance`；
- owner replay inputs：`v25/owner/src`、`v25/owner/tests`、`v25/owner/vectors`、`v25/owner/conformance`。

`v25/core/README.md` 与 `v25/owner/README.md` 的 diffs 是 documentation/provenance-only；它们不是 core/owner source、vector 或 conformance semantics。

### 7.3 Hard boundary scan

- modified Rust files 中 network/db/provider/wasmtime/V24/V26 dependency-import scan 与 `std::process::Command`/`Command::new`/`.spawn()`/`.output()`/`.status()` process-command scan 均 0 hit；`std::process::ExitCode` 只是 CLI exit type，不是 process-spawn seam。
- `git diff --name-only -- v26` 仅显示 pre-existing unrelated `v26/w3/README.md` dirty file；本 review lane 未触碰它，且它不是 V26 production seam change。
- 本 lane 未修改 `docs/plans/v25-b3-validator-scenario-addendum-2026-12-08.md`。
- 本 lane 未新增 PostgreSQL adapter、真实 provider/network/database、daemon/session、host import、production approval、V24/V26 physical dependency、multi-owner/multi-host、parity/shadow/UI compatibility。
- 宽 token scan 中 `PostgreSQL`/`provider`/`production` hits 均为否定性边界文字、redaction metadata 或既有 artifact evidence 内容，不是新增 production dependency/approval。
- E4b 仍 blocked。

## 8. Residual limitations and risks

1. **Pre-commit hash caveat**：B3 implementation/final E2 artifacts 目前是 verified pre-commit lane state；implementation commit hash 尚不存在。协调者之后必须逐路径提交 exact verified files，并在 commit 后另行记录真实 hash。本文 verdict 不构成对未来不同 bytes 的自动背书。
2. **Category not encoded in vector object**：vector object schema 没有 `category` key；runtime/validator/supplemental split 的机器可读证据位于 v4 fault report/consumption rows。vector bytes alone 不能表达该分类，这是 addendum 的显式 representation decision，不是隐藏 schema drift。
3. **Conformance-only hooks**：runtime injection instrumentation 是 conformance-only hook/controller 体系；正常 production constructor 不启用这些 hooks。E2 pass 证明 reference profile 在 offline fixture 中的 closed behavior，不是生产 fault-injection framework。
4. **Executable mode unsupported**：macOS 无可用 `fexecve`/`execveat`，且 `execve("/dev/fd/N")` 对脚本与 Mach-O 均失败；executable mode 当前 explicit unsupported/fail-closed，不静默 fallback。这是有意行为，但仍是功能边界。
5. **Non-production/fake durability scope**：E1/E3 的 fake ledger/evidence durability 不证明 PostgreSQL transaction semantics、kernel crash、host power-loss 或 production durability；E2/E3 pass 不等于 production owner/adapter 完成。
6. **Earlier runner truncation incident**：协调上下文中提到的 earlier runner truncation incident 需要透明记录。本 review 的独立复核没有发现残留完整性问题：runner 当前 3025 lines、ends with newline、brace delta 0、tail `main` structure coherent，`fmt`/`clippy`/68 tests/`build_vectors` 全绿，migration/report invariants 与 final artifacts 均可独立复算。该结论只说明本 audit 未发现残余 integrity issue，不表示 incident 从未发生，也不替代未来提交时的逐路径 diff review。
7. **POSIX cleanup boundary**：process-group cleanup 仍是 POSIX best-effort verification，不是 cgroup/namespace isolation；逃逸出原 process group 且关闭 pipe 的 descendant 不能被 POSIX `killpg` 可靠追溯，只能表现为 cleanup debt 或依赖 host 更强隔离。
8. **Unrelated dirty worktree**：`.gitignore`、`uv.lock`、`docs/designs/v26-*`、`v26/**` 及若干 untracked files 与本 lane 并存。它们未纳入验收；协调者后续 commit 必须继续逐路径选择，不能 `git add -A/.` 卷入无关工作。

## 9. Final acceptance mapping against plan §11 items 1–10

| §11 item | verdict | evidence |
|---|---|---|
| 1. B3 semantic split implemented | **satisfied** | 14/14 runtime rows `runtime_injection_covered`；5/5 validator rows `validator_scenario_covered`；12 exact contracts join 12 validator rows；见 §4。 |
| 2. No false runtime claim | **satisfied** | `consumption_mode` exactly split runtime/validator/supplemental/declaration-use semantics；无 `observed_runtime_effect_only`；validator rows 不混入 runtime rows；见 §4.1、§5.4。 |
| 3. Action corrected | **satisfied** | vector/report 中 `frame.encode/exceed_stdout` = 0，`frame.encode/exceed_request` = 1，`stdout.read/exceed_stdout` = 2；见 §3.2、§5.4。 |
| 4. Retirement enforced | **satisfied** | `argv.build`/`env.build` declarations/rows = 0；只在 retired alias metadata/documentation；forbidden pairs 只在 explanatory metadata，不在 accepted declarations/consumptions；见 §3.2、§4.1、§5.4。 |
| 5. Vectors preserved | **satisfied** | 39 ids、50 declarations、expected/kind/harness/requirement_ids/declaration cardinality unchanged；only approved five entries digest/content changed；见 §3。 |
| 6. Gate green honestly | **satisfied** | coordinator mandatory final E2 rerun exit 0 with exact stdout；receipt `pass_green`、coverage `complete`、fault report v4 `complete`；fmt/clippy/test/build_vectors independently rerun exit 0；build_vectors byte-identical；见 §2。 |
| 7. E3/E1 policy satisfied | **satisfied** | exact trigger checklist empty for replay/semantic inputs；owner README nuance documentation-only；final E1/E3 provenance retained；见 §6。 |
| 8. F2 provenance corrected | **satisfied** | M1–M4 commit `55de3e4` exact；addendum commits `0d125df`/`07cda44` distinct；final run ids/digests cross-checked；old tables explicitly superseded；no guessed B3 implementation hash；见 §5。 |
| 9. Hard boundaries intact | **satisfied** | no production/replay semantic seam diffs；no V26 production seam/PostgreSQL/provider/network/database/daemon/session/host import/production approval；E4b blocked；见 §7。 |
| 10. Review evidence sufficient | **satisfied** | exact contracts/boundaries/predicates visible in v4 report；artifact digests independently recomputed and matched；migration/report/static/write-scope checkers all PASS；见 §3–§7。 |

## 10. Final statement

在 pre-commit lane 的精确语义下，B3/F2 implementation acceptance conditions **satisfied**。该结论依赖两个不可省略的限定：第一，final E2 provenance 固定为协调者已执行的 `E2-20261207T154815Z-local`，本 review 未重跑 conformance；第二，B3 implementation commit hash 尚不存在，本文不记录也不推测该 hash。协调者后续提交若保持本次核验 bytes，可将真实 commit hash 作为新的 provenance fact 另行追加；若有任何 drift，必须重新验证。
