# v26 W6 conformance matrix · 2026-12-06

状态：**FINAL GREEN spike-only**。本矩阵覆盖 `docs/plans/v26-w6-multilang-body-plan-2026-12-06.md` 与 W1 `W6-01`/`W6-02` 向量的 spike 边界；不是生产验收矩阵。权威证据是 run `w6-20261206T183938Z-20241x904000`；本文件不重写任何 evidence 或 handoff。

## Authoritative result

| item | value |
|---|---|
| run id | `w6-20261206T183938Z-20241x904000` |
| command | `PATH=/opt/homebrew/bin:$PATH uv run --frozen python v26/w6/run_checks.py` |
| exit / result | `0` / `RESULT PASS`; summary `pass_green_spike_only` |
| counts | `pass=58, fail=0, missing=0, not-applicable=3` |
| inventory | 75 per-case evidence records / 56 `case_states` / 61 comparator cells |
| summary SHA-256 | `c17b1ab2da5f88090cffdf3b06f1ac8c2c6cc6e54e7384503a24b21cba1d523d` |
| harness-log SHA-256 | `b1fefd4592a3c5624a1e902b6156094adc74971bb4028f1e368d8df7b846c462` |
| handoff SHA-256 | `b42a3e469b485caf79959111961407323c77c4a5d8ea32a3b98ee9d8c06a455a` |
| unexpected/required missing | `[]` / `[]` |
| red cases | `[]` |

## Vector mapping rule

- `W6-01`：两种语言正例同 ABI/same-engine execution 与双向单变量错误形状拒绝。Corpus positive rows 是 primary positive execution；V01–V14 directional rows 是 primary wrong-shape matrix；XP07/XP08 是 valid cross-lane label controls；pair/global controls 是 supporting controls。
- `W6-02`：adapter 向 `standard32` closed export 提交 legacy、unknown export 和 type-correct-but-semantic-wrong controls。XP01/XP02 是 legacy primary，XP03/XP04 是 unknown-export primary，`W6-SEM-01` 是 semantic-negative primary。其他 ABI/corpus rows 只作 supporting evidence，不重复计为额外 primary coverage。
- `primary/supporting` 是 conformance mapping 角色，不改变四态 semantics；`not-applicable` 不是 pass，也不是 missing。

## W6-01/W6-02 × case × cell four-state mapping

| case | cell | state | W6-01 role | W6-02 role | evidence ref | interpretation |
|---|---|---|---|---|---|---|
| `V01 G→H` | `W6-ABI-V01-GH` | **pass** | primary bidirectional single-variable ABI shape rejection | supporting closed standard32/export rejection | `W6-ABI-V01-GH.json` | required-negative-rejection; pass observed |
| `V01 H→G` | `W6-ABI-V01-HG` | **pass** | primary bidirectional single-variable ABI shape rejection | supporting closed standard32/export rejection | `W6-ABI-V01-HG.json` | required-negative-rejection; pass observed |
| `V02 G→H` | `W6-ABI-V02-GH` | **pass** | primary bidirectional single-variable ABI shape rejection | supporting closed standard32/export rejection | `W6-ABI-V02-GH.json` | required-negative-rejection; pass observed |
| `V02 H→G` | `W6-ABI-V02-HG` | **not-applicable** | primary bidirectional single-variable ABI shape rejection | supporting closed standard32/export rejection | `W6-ABI-V02-HG.json` | reference-only static NA; not executed negative coverage |
| `V03 G→H` | `W6-ABI-V03-GH` | **pass** | primary bidirectional single-variable ABI shape rejection | supporting closed standard32/export rejection | `W6-ABI-V03-GH.json` | required-negative-rejection; pass observed |
| `V03 H→G` | `W6-ABI-V03-HG` | **pass** | primary bidirectional single-variable ABI shape rejection | supporting closed standard32/export rejection | `W6-ABI-V03-HG.json` | required-negative-rejection; pass observed |
| `V04 G→H` | `W6-ABI-V04-GH` | **pass** | primary bidirectional single-variable ABI shape rejection | supporting closed standard32/export rejection | `W6-ABI-V04-GH.json` | required-negative-rejection; pass observed |
| `V04 H→G` | `W6-ABI-V04-HG` | **pass** | primary bidirectional single-variable ABI shape rejection | supporting closed standard32/export rejection | `W6-ABI-V04-HG.json` | required-negative-rejection; pass observed |
| `V05 G→H` | `W6-ABI-V05-GH` | **pass** | primary bidirectional single-variable ABI shape rejection | supporting closed standard32/export rejection | `W6-ABI-V05-GH.json` | required-negative-rejection; pass observed |
| `V05 H→G` | `W6-ABI-V05-HG` | **pass** | primary bidirectional single-variable ABI shape rejection | supporting closed standard32/export rejection | `W6-ABI-V05-HG.json` | required-negative-rejection; pass observed |
| `V06 G→H` | `W6-ABI-V06-GH` | **pass** | primary bidirectional single-variable ABI shape rejection | supporting closed standard32/export rejection | `W6-ABI-V06-GH.json` | required-negative-rejection; pass observed |
| `V06 H→G` | `W6-ABI-V06-HG` | **pass** | primary bidirectional single-variable ABI shape rejection | supporting closed standard32/export rejection | `W6-ABI-V06-HG.json` | required-negative-rejection; pass observed |
| `V07 G→H` | `W6-ABI-V07-GH` | **pass** | primary bidirectional single-variable ABI shape rejection | supporting closed standard32/export rejection | `W6-ABI-V07-GH.json` | required-negative-rejection; pass observed |
| `V07 H→G` | `W6-ABI-V07-HG` | **pass** | primary bidirectional single-variable ABI shape rejection | supporting closed standard32/export rejection | `W6-ABI-V07-HG.json` | required-negative-rejection; pass observed |
| `V08 G→H` | `W6-ABI-V08-GH` | **pass** | primary bidirectional single-variable ABI shape rejection | supporting closed standard32/export rejection | `W6-ABI-V08-GH.json` | required-negative-rejection; pass observed |
| `V08 H→G` | `W6-ABI-V08-HG` | **pass** | primary bidirectional single-variable ABI shape rejection | supporting closed standard32/export rejection | `W6-ABI-V08-HG.json` | required-negative-rejection; pass observed |
| `V09 G→H` | `W6-ABI-V09-GH` | **pass** | primary bidirectional single-variable ABI shape rejection | supporting closed standard32/export rejection | `W6-ABI-V09-GH.json` | required-negative-rejection; pass observed |
| `V09 H→G` | `W6-ABI-V09-HG` | **pass** | primary bidirectional single-variable ABI shape rejection | supporting closed standard32/export rejection | `W6-ABI-V09-HG.json` | required-negative-rejection; pass observed |
| `V10 G→H` | `W6-ABI-V10-GH` | **pass** | primary bidirectional single-variable ABI shape rejection | supporting closed standard32/export rejection | `W6-ABI-V10-GH.json` | required-negative-rejection; pass observed |
| `V10 H→G` | `W6-ABI-V10-HG` | **pass** | primary bidirectional single-variable ABI shape rejection | supporting closed standard32/export rejection | `W6-ABI-V10-HG.json` | required-negative-rejection; pass observed |
| `V11 G→H` | `W6-ABI-V11-GH` | **pass** | primary bidirectional single-variable ABI shape rejection | supporting closed standard32/export rejection | `W6-ABI-V11-GH.json` | bounded-missing-if-triggered; pass observed |
| `V11 H→G` | `W6-ABI-V11-HG` | **pass** | primary bidirectional single-variable ABI shape rejection | supporting closed standard32/export rejection | `W6-ABI-V11-HG.json` | required-negative-rejection; pass observed |
| `V12 G→H` | `W6-ABI-V12-GH` | **pass** | primary bidirectional single-variable ABI shape rejection | supporting closed standard32/export rejection | `W6-ABI-V12-GH.json` | required-negative-rejection; pass observed |
| `V12 H→G` | `W6-ABI-V12-HG` | **not-applicable** | primary bidirectional single-variable ABI shape rejection | supporting closed standard32/export rejection | `W6-ABI-V12-HG.json` | reference-only static NA; not executed negative coverage |
| `V13 G→H` | `W6-ABI-V13-GH` | **pass** | primary bidirectional single-variable ABI shape rejection | supporting closed standard32/export rejection | `W6-ABI-V13-GH.json` | required-negative-rejection; pass observed |
| `V13 H→G` | `W6-ABI-V13-HG` | **pass** | primary bidirectional single-variable ABI shape rejection | supporting closed standard32/export rejection | `W6-ABI-V13-HG.json` | required-negative-rejection; pass observed |
| `V14 G→H` | `W6-ABI-V14-GH` | **pass** | primary bidirectional single-variable ABI shape rejection | supporting closed standard32/export rejection | `W6-ABI-V14-GH.json` | required-negative-rejection; pass observed |
| `V14 H→G` | `W6-ABI-V14-HG` | **not-applicable** | primary bidirectional single-variable ABI shape rejection | supporting closed standard32/export rejection | `W6-ABI-V14-HG.json` | reference-only static NA; not executed negative coverage |
| `XP01` | `W6-ABI-XP01` | **pass** | supporting bidirectional wrong-language control | primary legacy core-name rejection | `W6-ABI-XP01.json` | required-negative-rejection; pass observed |
| `XP02` | `W6-ABI-XP02` | **pass** | supporting bidirectional wrong-language control | primary legacy core-name rejection | `W6-ABI-XP02.json` | required-negative-rejection; pass observed |
| `XP03` | `W6-ABI-XP03` | **pass** | supporting bidirectional wrong-language control | primary unknown-export rejection | `W6-ABI-XP03.json` | required-negative-rejection; pass observed |
| `XP04` | `W6-ABI-XP04` | **pass** | supporting bidirectional wrong-language control | primary unknown-export rejection | `W6-ABI-XP04.json` | required-negative-rejection; pass observed |
| `XP05` | `W6-ABI-XP05` | **pass** | primary bidirectional wrong-type shape control | supporting closed-shape type rejection | `W6-ABI-XP05.json` | required-negative-rejection; pass observed |
| `XP06` | `W6-ABI-XP06` | **pass** | primary bidirectional wrong-type shape control | supporting closed-shape type rejection | `W6-ABI-XP06.json` | required-negative-rejection; pass observed |
| `XP07` | `W6-ABI-XP07` | **pass** | primary valid cross-lane control; no language credit | — | `W6-ABI-XP07.json` | required-pass; pass observed |
| `XP08` | `W6-ABI-XP08` | **pass** | primary valid cross-lane control; no language credit | — | `W6-ABI-XP08.json` | required-pass; pass observed |
| `C00` | `W6-CORPUS-C00` | **pass** | primary positive same-ABI execution matched to oracle | supporting corpus discrimination baseline | `W6-CORPUS-C00-c17.json`, `W6-CORPUS-C00-cpp20.json` | both frontend records embed this aggregate cell; oracles are per-frontend |
| `C01` | `W6-CORPUS-C01` | **pass** | primary positive same-ABI execution matched to oracle | supporting corpus discrimination baseline | `W6-CORPUS-C01-c17.json`, `W6-CORPUS-C01-cpp20.json` | both frontend records embed this aggregate cell; oracles are per-frontend |
| `C02` | `W6-CORPUS-C02` | **pass** | primary positive same-ABI execution matched to oracle | supporting corpus discrimination baseline | `W6-CORPUS-C02-c17.json`, `W6-CORPUS-C02-cpp20.json` | both frontend records embed this aggregate cell; oracles are per-frontend |
| `C03` | `W6-CORPUS-C03` | **pass** | primary positive same-ABI execution matched to oracle | supporting corpus discrimination baseline | `W6-CORPUS-C03-c17.json`, `W6-CORPUS-C03-cpp20.json` | both frontend records embed this aggregate cell; oracles are per-frontend |
| `C04` | `W6-CORPUS-C04` | **pass** | primary positive same-ABI execution matched to oracle | supporting corpus discrimination baseline | `W6-CORPUS-C04-c17.json`, `W6-CORPUS-C04-cpp20.json` | both frontend records embed this aggregate cell; oracles are per-frontend |
| `C05` | `W6-CORPUS-C05` | **pass** | primary positive same-ABI execution matched to oracle | supporting corpus discrimination baseline | `W6-CORPUS-C05-c17.json`, `W6-CORPUS-C05-cpp20.json` | both frontend records embed this aggregate cell; oracles are per-frontend |
| `C06` | `W6-CORPUS-C06` | **pass** | primary positive same-ABI execution matched to oracle | supporting corpus discrimination baseline | `W6-CORPUS-C06-c17.json`, `W6-CORPUS-C06-cpp20.json` | both frontend records embed this aggregate cell; oracles are per-frontend |
| `C07` | `W6-CORPUS-C07` | **pass** | primary positive same-ABI execution matched to oracle | supporting corpus discrimination baseline | `W6-CORPUS-C07-c17.json`, `W6-CORPUS-C07-cpp20.json` | both frontend records embed this aggregate cell; oracles are per-frontend |
| `C08` | `W6-CORPUS-C08` | **pass** | primary positive same-ABI execution matched to oracle | supporting corpus discrimination baseline | `W6-CORPUS-C08-c17.json`, `W6-CORPUS-C08-cpp20.json` | both frontend records embed this aggregate cell; oracles are per-frontend |
| `C09` | `W6-CORPUS-C09` | **pass** | primary positive same-ABI execution matched to oracle | supporting corpus discrimination baseline | `W6-CORPUS-C09-c17.json`, `W6-CORPUS-C09-cpp20.json` | both frontend records embed this aggregate cell; oracles are per-frontend |
| `C10` | `W6-CORPUS-C10` | **pass** | primary positive same-ABI execution matched to oracle | supporting corpus discrimination baseline | `W6-CORPUS-C10-c17.json`, `W6-CORPUS-C10-cpp20.json` | both frontend records embed this aggregate cell; oracles are per-frontend |
| `C11` | `W6-CORPUS-C11` | **pass** | primary positive same-ABI execution matched to oracle | supporting corpus discrimination baseline | `W6-CORPUS-C11-c17.json`, `W6-CORPUS-C11-cpp20.json` | both frontend records embed this aggregate cell; oracles are per-frontend |
| `C12` | `W6-CORPUS-C12` | **pass** | primary positive same-ABI execution matched to oracle | supporting corpus discrimination baseline | `W6-CORPUS-C12-c17.json`, `W6-CORPUS-C12-cpp20.json` | both frontend records embed this aggregate cell; oracles are per-frontend |
| `C13` | `W6-CORPUS-C13` | **pass** | primary positive same-ABI execution matched to oracle | supporting corpus discrimination baseline | `W6-CORPUS-C13-c17.json`, `W6-CORPUS-C13-cpp20.json` | both frontend records embed this aggregate cell; oracles are per-frontend |
| `C14` | `W6-CORPUS-C14` | **pass** | primary positive same-ABI execution matched to oracle | supporting corpus discrimination baseline | `W6-CORPUS-C14-c17.json`, `W6-CORPUS-C14-cpp20.json` | both frontend records embed this aggregate cell; oracles are per-frontend |
| `C15` | `W6-CORPUS-C15` | **pass** | primary positive same-ABI execution matched to oracle | supporting corpus discrimination baseline | `W6-CORPUS-C15-c17.json`, `W6-CORPUS-C15-cpp20.json` | both frontend records embed this aggregate cell; oracles are per-frontend |
| `C16a` | `W6-CORPUS-C16a` | **pass** | primary positive same-ABI execution matched to oracle | supporting corpus discrimination baseline | `W6-CORPUS-C16a-c17.json`, `W6-CORPUS-C16a-cpp20.json` | both frontend records embed this aggregate cell; oracles are per-frontend |
| `C16b` | `W6-CORPUS-C16b` | **pass** | primary positive same-ABI execution matched to oracle | supporting corpus discrimination baseline | `W6-CORPUS-C16b-c17.json`, `W6-CORPUS-C16b-cpp20.json` | both frontend records embed this aggregate cell; oracles are per-frontend |
| `C17` | `W6-CORPUS-C17` | **pass** | primary positive same-ABI execution matched to oracle | supporting corpus discrimination baseline | `W6-CORPUS-C17-c17.json`, `W6-CORPUS-C17-cpp20.json` | both frontend records embed this aggregate cell; oracles are per-frontend |
| `W6-SEM-01-C04` | `W6-SEM-01` | **pass** | — | primary type-correct semantic-negative control | `W6-SEM-01.json` | expected/derived comparison mismatch; inverted-control comparator state pass |
| `W6-CTL-SAME-LANG` | `W6-CTL-SAME-LANG` | **pass** | primary non-interchangeability pair control | — | `summary.json` + `harness-log.json` accounting; no standalone file by design | control/global cell: in 61 cells, absent from 56 case_states and 75 evidence keys by design |
| `W6-CTL-WAT` | `W6-CTL-WAT` | **pass** | primary non-interchangeability pair control | — | `summary.json` + `harness-log.json` accounting; no standalone file by design | control/global cell: in 61 cells, absent from 56 case_states and 75 evidence keys by design |
| `same_engine_primary` | `same_engine_primary` | **pass** | supporting same-engine/runtime/fuel control | — | `summary.json` + `harness-log.json` accounting; no standalone file by design | control/global cell: in 61 cells, absent from 56 case_states and 75 evidence keys by design |
| `runtime_config_exact_match` | `runtime_config_exact_match` | **pass** | supporting same-engine/runtime/fuel control | — | `summary.json` + `harness-log.json` accounting; no standalone file by design | control/global cell: in 61 cells, absent from 56 case_states and 75 evidence keys by design |
| `fuel_calibration` | `fuel_calibration` | **pass** | supporting same-engine/runtime/fuel control | — | `summary.json` + `harness-log.json` accounting; no standalone file by design | control/global cell: in 61 cells, absent from 56 case_states and 75 evidence keys by design |

## Inventory reconciliation

| set | count | membership |
|---|---:|---|
| ABI evidence/case states | 28 | V01–V14 × GH/HG；3 个 reference-only static NA 包含在内 |
| XP evidence/case states | 8 | XP01–XP08 |
| corpus case states | 19 | bare `W6-CORPUS-Cxx` aggregate cell only |
| corpus evidence | 38 | only `<cell>-c17` and `<cell>-cpp20` |
| semantic evidence/case state | 1 | `W6-SEM-01` |
| per-case evidence | 75 | 28+8+38+1 |
| case states | 56 | 28+8+19+1 |
| comparator cells | 61 | 56 + five control/global cells |

Five control/global cells are `W6-CTL-SAME-LANG`, `W6-CTL-WAT`, `same_engine_primary`, `runtime_config_exact_match`, `fuel_calibration`; all are `pass` in this run, appear in summary/harness-log accounting, and intentionally have no standalone case evidence files.

## Cross-cutting hard verification already performed

- C01 c17/cpp20 oracle digests and lengths are per-frontend exact and structurally not aggregate-object copies.
- C00 both frontends are `guest_err` error-string digest exact.
- C17 both frontends are canonical trap-fact digest exact (`trap_fact_sha256`).
- All 36 ABI/XP records retain exactly the four-key null/`not-run` oracle shape.
- `W6-SEM-01` has `expected_comparison="mismatch"`, derived `comparison="mismatch"`, and comparator state `pass`.
- Preserved red run `w6-20261206T152452Z-6251x342000` remained byte-identical by recursive manifest `9ebaa145cc17a0c35941a9ef88462c721f91fdeae06655a43b50e765515154f9`.

## Boundary

This green matrix does not close production readiness, production canonical engine fingerprint inputs, PostgreSQL catalog/executor integration, host imports/WASI, performance/latency, independent compiler ecosystem diversity, full C++ runtime features, Rust/Swift wasm readiness, or P4 toolchain independence. Those gaps are carried in `docs/reviews/v26-w6-deviation-ledger-2026-12-06.md` and the handoff `preauthorized_missing`/`open_spike_gaps` arrays.
