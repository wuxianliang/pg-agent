# v26 W6 deviation ledger · 2026-12-06

状态：**FINAL GREEN spike-only**。本台账记录 green 不得掩盖的限制、fixture/surrogate 边界、preauthorized missing 与过程偏差。权威证据为 run `w6-20261206T183938Z-20241x904000`；summary SHA-256 `c17b1ab2da5f88090cffdf3b06f1ac8c2c6cc6e54e7384503a24b21cba1d523d`；harness-log SHA-256 `b1fefd4592a3c5624a1e902b6156094adc74971bb4028f1e368d8df7b846c462`；handoff SHA-256 `b42a3e469b485caf79959111961407323c77c4a5d8ea32a3b98ee9d8c06a455a`。

## Preauthorized missing registry disposition

| id | dimension | green-run disposition |
|---|---|---|
| `W6-MISS-01` | wasm-tools 1.263 async-lift mutant G→H 构造能力（若不可构造）；不覆盖、也不豁免 V11 H→G realizable cell | NOT_TRIGGERED in this run: async mutant artifact was present/constructible; V11 H→G remained required and passed |
| `W6-MISS-02` | clang `producers` custom section 是否区分 C17/C++20（只作 corroborating signal） | EMITTED_OPEN: present in summary and handoff; remains an open bounded gap, not a pass |
| `W6-MISS-03` | PostgreSQL catalog/executor integration | EMITTED_OPEN: present in summary and handoff; remains an open bounded gap, not a pass |
| `W6-MISS-04` | host imports / handwritten glue with host imports | EMITTED_OPEN: present in summary and handoff; remains an open bounded gap, not a pass |
| `W6-MISS-05` | other frontends / independent compiler ecosystems | EMITTED_OPEN: present in summary and handoff; remains an open bounded gap, not a pass |
| `W6-MISS-06` | performance/latency | EMITTED_OPEN: present in summary and handoff; remains an open bounded gap, not a pass |
| `W6-MISS-07` | C++ runtime features（exceptions/RTTI/libc++/threads/static constructors） | EMITTED_OPEN: present in summary and handoff; remains an open bounded gap, not a pass |
| `W6-MISS-08` | production canonical engine fingerprint inputs | EMITTED_OPEN: present in summary and handoff; remains an open bounded gap, not a pass |
| `W6-MISS-09` | P4 toolchain independence（C/C++ 同属 LLVM/Clang family） | EMITTED_OPEN: present in summary and handoff; remains an open bounded gap, not a pass |

`preauthorized_missing` in summary and handoff are byte-identical arrays: `["W6-MISS-02", "W6-MISS-03", "W6-MISS-04", "W6-MISS-05", "W6-MISS-06", "W6-MISS-07", "W6-MISS-08", "W6-MISS-09"]`. They are bounded gaps copied forward, not completed work.

## Ledger

| id | item | status | note |
|---|---|---|---|
| DEV-W6-01 | spike-only boundary | OPEN_LIMITATION | green 仅覆盖 frozen W6 spike artifacts/toolchain/schedule/failure window；不授权 production implementation/enablement、Q2 C1 approval、contract upgrade、W7 release、scope expansion 或 stop-condition waiver |
| DEV-W6-02 | red evidence-serialization crash | CLOSED_BY_REPAIR_GREEN | initial run `w6-20261206T152452Z-6251x342000` was incomplete red evidence caused by coordinator corpus oracle serialization; it is preserved immutable. Repair used Lane D pure planner/builders plus coordinator wiring and one authorized fresh gate `w6-20261206T183938Z-20241x904000` |
| DEV-W6-03 | crash-time hardening | NOT_COMPLETED_OPEN_LIMITATION | crash-time summary/harness-error hardening was explicitly out of scope and is not marked complete. A future crashed run remains incomplete non-green evidence; no overwrite/retry/recovery is implied |
| DEV-W6-04 | C/C++ same LLVM/Clang family | OPEN_LIMITATION | `W6-MISS-09` remains open; P4 toolchain independence is never pass in this W6 spike |
| DEV-W6-05 | independent but algorithmically similar handwritten glue | OPEN_LIMITATION | per-frontend glue is independent to avoid shared ABI implementation collapse, but algorithmic similarity is a承重 limitation and does not prove implementation diversity |
| DEV-W6-06 | draft/spike ABI status | OPEN_LIMITATION | evidence uses frozen `w6-pgagent-fiber-step-result-v1` spike ABI and existing v26 contract shape; it does not upgrade or production-approve the ABI |
| DEV-W6-07 | platform/toolchain restriction | OPEN_LIMITATION | evidence is current-host-only macOS aarch64 Apple M2 with Homebrew clang/clang++/wasm-ld 23.1.6, wasm-tools 1.263.0, wasmtime crate 44.0.0, Rust 1.96.0 host-only; no general platform claim |
| DEV-W6-08 | Rust/Swift readiness | OPEN_LIMITATION | Rust wasm32 target absent and required OSS Swift/Embedded wasm blocker facts remain; W6 does not evaluate them as available frontends |
| DEV-W6-09 | PostgreSQL catalog/executor integration | OPEN_LIMITATION | `W6-MISS-03`; W6 host is not pgrx, does not start PostgreSQL, and does not prove catalog/trust-chain executor integration |
| DEV-W6-10 | host imports/WASI | OPEN_LIMITATION | `W6-MISS-04`; W6 positives are zero-import closed-world artifacts, so host-import or WASI shapes are not approved/covered |
| DEV-W6-11 | other frontends / independent compiler ecosystems | OPEN_LIMITATION | `W6-MISS-05`; only C17/C++20 positives are covered |
| DEV-W6-12 | performance/latency | OPEN_LIMITATION | `W6-MISS-06`; fuel threshold control passed, but no performance or latency guarantee is made |
| DEV-W6-13 | full C++ runtime features | OPEN_LIMITATION | `W6-MISS-07`; exceptions/RTTI/libc++/threads/static constructors are deliberately excluded or restricted in the spike fixture |
| DEV-W6-14 | production canonical engine fingerprint inputs | OPEN_LIMITATION | `W6-MISS-08`; runtime manifest is non-production and `production_canonical_fingerprint_status` remains missing |
| DEV-W6-15 | clang producers signal | OPEN_LIMITATION | `W6-MISS-02`; measured `@producers processed-by` entries are identical and do not distinguish C17/C++20 in these artifacts. This is only a corroborating-signal limitation, not a claim that clang inherently cannot emit distinguishing metadata |
| DEV-W6-16 | reference-only static NA cells | REFERENCE_NOT_APPLICABLE | `W6-ABI-V02-HG`, `W6-ABI-V12-HG`, `W6-ABI-V14-HG` are registry-frozen rationale records. They are `not-applicable`, not pass and not executed negative coverage |
| DEV-W6-17 | semantic-negative breadth | OPEN_LIMITATION | `W6-SEM-01` proves the frozen +1-transform mutation is detected; it does not prove detection of every possible semantic mutation class |
| DEV-W6-18 | corpus/body semantics scope | OPEN_LIMITATION | corpus validates the frozen byte statistics/+1 transform/trap/err fixture semantics only; it is not a general language semantics or compiler correctness suite |
| DEV-W6-19 | narrow validation | CLOSED_PRE_GATE | repair narrow ids `w6-narrow-integrate-20261206T183838Z-19082x646000`, `w6-narrow-corpus-20261206T183845Z-19299x371000`, `w6-narrow-abi-20261206T183848Z-19451x475000` passed; all were non-authoritative and wrote no authoritative evidence/summary/handoff |
| DEV-W6-20 | authoritative full gate | FINAL_GREEN_SPIKE_ONLY | run `w6-20261206T183938Z-20241x904000` exit 0 / `RESULT PASS`; `pass=58, fail=0, missing=0, not-applicable=3`; 75/56/61 reconciliation verified |
| DEV-W6-21 | network/provider/DuckDB prohibition | RESPECTED_BOUNDARY | repair and gate used offline/local commands only; no network/provider/DuckDB path was used or validated |
| DEV-W6-22 | handoff write discipline | CLOSED_FOR_W6_GREEN | gate created `v26/w6/handoff/w6-to-w7.json` once; closeout revalidated it read-only and did not rewrite/recreate it. It is green-only and run-id-bound, not a production handoff |
| DEV-W6-23 | unrelated workspace dirty files | RESPECTED_BOUNDARY | closeout/commit audit must use explicit per-path inclusion only; unrelated dirty/untracked files and caches are excluded |
| DEV-W6-24 | production/generalization claims | NOT_COMPLETED_OPEN_LIMITATION | green does not close production readiness, general toolchain portability, multi-platform coverage, production engine integration, performance, host imports, independent compiler diversity, or any W7 authorization |

## 当前收尾判定

唯一 fresh repair authoritative gate 已为 **green spike-only**：exit 0 / `RESULT PASS`，summary `pass_green_spike_only`，75 per-case records、56 case states、61 comparator cells，fail/missing 为 0，unexpected/required missing 为空。Green handoff 已存在且只被 read-only revalidate。

该结论不是生产批准、不证明生产语义、不授权 W7 或任何范围扩张。上表所有 `OPEN_LIMITATION`/`NOT_COMPLETED` 项仍开放；`W6-MISS-02..09` 已按 registry 规则 emitted 到 summary 与 handoff，`W6-MISS-01` 本 run 未触发。
