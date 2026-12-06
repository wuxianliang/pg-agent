# v26 W6 · 双语言 body / P4 spike

状态：**FINAL GREEN spike-only**。本 README 是 coordinator closeout index；它只解释已冻结 W6 spike 的证据边界，不授权生产实现、生产启用、合同升版、W7 release、host imports/WASI、PostgreSQL catalog/executor integration、独立编译器生态结论、性能承诺或 Rust/Swift wasm readiness。

## Authoritative green run

| item | value |
|---|---|
| run id | `w6-20261206T183938Z-20241x904000` |
| command | `PATH=/opt/homebrew/bin:$PATH uv run --frozen python v26/w6/run_checks.py` |
| exit / stdout result | `0` / `RESULT PASS` |
| summary result | `pass_green_spike_only` |
| matrix entries / comparator cells | `72` / `61` |
| cell counts | `pass=58, fail=0, missing=0, not-applicable=3` |
| summary SHA-256 | `c17b1ab2da5f88090cffdf3b06f1ac8c2c6cc6e54e7384503a24b21cba1d523d` |
| harness-log SHA-256 | `b1fefd4592a3c5624a1e902b6156094adc74971bb4028f1e368d8df7b846c462` |
| handoff | `v26/w6/handoff/w6-to-w7.json` |
| handoff SHA-256 | `b42a3e469b485caf79959111961407323c77c4a5d8ea32a3b98ee9d8c06a455a` |

Gate stdout 末行是 authoritative `RESULT PASS`；narrow layer 的 `LAYER PASS ...` 都不是 gate。

## 命题与已支持 invariant

W6/P4 spike 命题是：至少两种不同源语言的 body 在同一 frozen ABI/version/world/standard32 profile 下，被同一 wasmtime Engine instance/configuration 装载执行，并与独立 exact corpus oracle 一致；结构负例在实际 byte/core/component ABI shape 处被拒绝，type-correct 但 semantic-wrong control 被 oracle 检出。

Green handoff 中已支持的 spike invariant 仅包括：

1. C17 与 C++20 source bodies 共享 `pgagent:fiber@0.1.0` zero-import `step` result ABI，并在一个 wasmtime Engine instance 中执行。
2. 实际 byte/core/component ABI 在 guest entry 前拒绝 legacy names、unknown exports、wrong types 与 async shapes。
3. 两个 frontends 匹配独立 exact corpus oracle；semantic-negative control 被检出。

## 75/56/61 reconciliation

| inventory | count | rule |
|---|---:|---|
| per-case evidence records | 75 | 28 ABI directional + 8 XP + 38 corpus per-frontend + 1 semantic-negative |
| `case_states` keys | 56 | 28 ABI + 8 XP + 19 corpus aggregate cells + `W6-SEM-01` |
| comparator cells | 61 | 56 case-state cells + 5 control/global cells |

五个 control/global cells 没有 standalone per-case files；它们在 summary 与 harness-log accounting 中显式对账：`W6-CTL-SAME-LANG`, `W6-CTL-WAT`, `same_engine_primary`, `runtime_config_exact_match`, `fuel_calibration`。Green run 中五项均为 `pass`。`harness-log.json` 记录 `accounting.comparator_cells=61`、`case_state_keys=56`、`per_case_evidence_records=75`，并与 summary control map 和 75 evidence keys 对账一致。

Corpus join：`case_states[W6-CORPUS-Cxx]` 是 aggregate comparator state；证据文件只有 `W6-CORPUS-Cxx-c17.json` 与 `W6-CORPUS-Cxx-cpp20.json`，没有 bare corpus stem。ABI/XP/semantic 的 evidence key、case-state key 与 cell id 相同。

## Narrow validation before the repair gate

这些 artifacts 全部声明 `authoritative_gate=false`，不写 authoritative evidence/summary/handoff，也不打印 authoritative `RESULT PASS`：

| layer | run id | result | artifact SHA-256 |
|---|---|---|---|
| integrate / F30 dry production planner | `w6-narrow-integrate-20261206T183838Z-19082x646000` | pass; 75 in-memory records, 56 case states, 61 cells; `no_evidence_written=true` | `221b2c8fecc1dbe0ab9add68525061c4c3307a6283a09f1e0e55f2cc662455e2` |
| corpus matrix | `w6-narrow-corpus-20261206T183845Z-19299x371000` | pass; relevant cells 20; fail/missing empty | `220559937a2497da5f2a40c3352fb90172c52277919542dc4693e7ec7d4cf541` |
| abi matrix | `w6-narrow-abi-20261206T183848Z-19451x475000` | pass; relevant cells 38; fail/missing empty | `5eb8995c2297fca88ef96b2629bc59c5a48d8071da42d83fee5b83b302a49cd2` |

Lane D scratch self-test 已在 coordinator wiring 前由 Lane D/orchestrator independent rerun 验证为 `LAYER PASS lane-d`；本 closeout 不把它伪装成 authoritative gate。

## Evidence index

Green evidence root：`v26/w6/evidence/w6-20261206T183938Z-20241x904000/`。

- 75 per-case schema-valid records：
  - `W6-ABI-V01..V14-GH/HG.json`：28 directional ABI records；其中 `W6-ABI-V02-HG.json`、`W6-ABI-V12-HG.json`、`W6-ABI-V14-HG.json` 是 registry-frozen reference-only `not-applicable` rationale records，不计作实际 negative execution coverage。
  - `W6-ABI-XP01..XP08.json`：8 wrong-language/provenance-pair records。
  - `W6-CORPUS-Cxx-c17.json` / `W6-CORPUS-Cxx-cpp20.json`：19 corpus cases × 2 frontends = 38 records。
  - `W6-SEM-01.json`：semantic-negative control。
- `summary.json`：run summary, fail/missing 均为 0。
- `harness-log.json`：commands、preflight/build/oracle/host/matrix facts 与 61-cell accounting。
- `v26/w6/handoff/w6-to-w7.json`：green-only handoff，由 gate 以 O_EXCL 创建；closeout 只 revalidate，未重写。

## Preserved red run

Initial repair-triggering run `v26/w6/evidence/w6-20261206T152452Z-6251x342000/` remains immutable and incomplete red evidence: 36 schema-valid ABI/XP records only, no corpus/semantic records, no summary, no harness log, no handoff. Its recursive manifest is 36 files with sha256 `9ebaa145cc17a0c35941a9ef88462c721f91fdeae06655a43b50e765515154f9`; the same manifest was byte-identical before narrow validation, after narrow validation, and after the green gate. It is preservation audit evidence only, never an oracle/test fixture input.

## 运行方式

Narrow non-authoritative layers：

```bash
PATH=/opt/homebrew/bin:$PATH uv run --frozen python v26/w6/run_checks.py --layer integrate
PATH=/opt/homebrew/bin:$PATH uv run --frozen python v26/w6/run_checks.py --layer corpus
PATH=/opt/homebrew/bin:$PATH uv run --frozen python v26/w6/run_checks.py --layer abi
```

Authoritative full gate（owner authorization required; do not use as a debugging loop）：

```bash
PATH=/opt/homebrew/bin:$PATH uv run --frozen python v26/w6/run_checks.py
```

## Boundary

`pass_green_spike_only` 的意思仅如上 boundary。它不排除以下开放事实：C/C++ 同属 LLVM/Clang family，P4 toolchain independence 仍是 missing；手写 glue 虽按 frontend 独立但算法相似；生产 canonical engine fingerprint inputs、host imports、PostgreSQL catalog/executor integration、performance/latency、其他 frontend/independent compiler ecosystem、完整 C++ runtime features、Rust/Swift wasm readiness 均未验证或未批准。详细开放项见 `docs/reviews/v26-w6-deviation-ledger-2026-12-06.md`；逐 cell 映射见 `docs/reviews/v26-w6-conformance-matrix-2026-12-06.md`。
