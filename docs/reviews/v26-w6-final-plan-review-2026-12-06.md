# v26 W6 final plan independent review

日期：2026-12-06
Reviewed plan：`docs/plans/v26-w6-multilang-body-plan-2026-12-06.md`

## Current verdict — corrected plan

**ACCEPT**

Current required SHA-256：`80d705b45696b6e99ccd6794f5a692ed84d1c3798d337a87ff8d6172061ead9d`
Observed SHA-256：`80d705b45696b6e99ccd6794f5a692ed84d1c3798d337a87ff8d6172061ead9d` — exact match

No concrete remaining blocker was found in the corrected plan. This review did not edit the plan or code, did not implement, build, or run any gate, and did not use `v26/w5/**`.

## Resolution of the two prior blockers

### Prior B1 — V11 async classification — **resolved**

The corrected plan no longer assumes that an async artifact can survive wasmtime validation or reach `component_type`. It now freezes async detection at `component_byte_parse`, before wasmtime decode:

- The inspector must resolve the exported/lifted `step` through `CanonicalFunction::Lift.type_index` in the component type index space, read the resolved `ComponentType::Func`’s `ComponentFuncType.async_`, and also treat lift canonical options `Async` or `Callback` as async evidence (`docs/plans/v26-w6-multilang-body-plan-2026-12-06.md:148`).
- The exact comparison is `actual_async = resolved async_ OR lift options contain Async/Callback`; `actual_async=true` or any actual/expected async-bit mismatch reports closed class `step_async`, with priority over generic canonical-option mismatch (`:148`).
- V11 G→H is `step_async` at `component_byte_parse` when constructible; only construction inability is bounded missing under `W6-MISS-01`. V11 H→G is explicitly always required because it compares the sync baseline against mutated expected async and does not depend on async-artifact construction (`:307`).
- The plan explicitly states that this does not enable, validate, or execute async and does not claim async runtime support (`:148`, `:544`).

The claimed wasmparser path is real in the cached 0.246.2 sources:

- `ComponentTypeSectionReader` exists as a raw `SectionLimited<ComponentType>` reader (`wasmparser-0.246.2/src/readers/component/types.rs:525-533`).
- The non-validating `FromReader for ComponentType` reads function type byte `0x43` into `ComponentFuncType { async_: true, ... }` without invoking the validator’s `cm_async` feature gate (`.../types.rs:274-313`, especially `:290-295`; `ComponentFuncType.async_` is defined at `:393-399`).
- `CanonicalFunction::Lift` carries `type_index` and raw canonical `options` (`wasmparser-0.246.2/src/readers/component/canonicals.rs:37-49`), and the non-validating canonical-option reader recognizes `Async` (`0x06`) and `Callback` (`0x07`) directly (`.../canonicals.rs:449-464`).

Therefore the earlier objection — that the frozen wasmtime configuration made the required `step_async` class unreachable — no longer applies. The plan now classifies the shape before wasmtime decode and does not claim runtime async support.

### Prior B2 — V02/V12 H→G static NA freeze — **resolved**

The corrected plan now explicitly requires machine-readable `static_not_applicable` and `cell_requiredness` maps in `registry.json` (`docs/plans/v26-w6-multilang-body-plan-2026-12-06.md:441-451`).

The exact static NA IDs and rationale are frozen:

- `W6-NA-V02-HG`: baseline artifact has no extra component export, so mutating only host expectation cannot manufacture an actual unknown export (`:447`).
- `W6-NA-V12-HG`: baseline artifact has zero imports, so mutating only host expectation cannot manufacture an actual nonzero import (`:448`).
- `W6-NA-V14-HG`: a non-component input has no valid host-expectation counterpart to mutate (`:449`).

`cell_requiredness` must classify every cell as `required-pass`, `required-negative-rejection`, `bounded-missing-if-triggered`, or `reference-only-not-applicable`; absent or unknown entries are harness schema errors rather than implicit NA (`:451`). This satisfies the plan’s four-state requirement that NA be static and predeclared (`:386`).

## Current mandated invariant checklist

| invariant | verdict | evidence |
|---|---|---|
| UTF8 canonical options | **pass** | Positive expectation remains exactly `CanonicalOption::UTF8`, Memory, Realloc, PostReturn; UTF16/CompactUTF16/other encodings are `canonical_option_mismatch` (`docs/plans/v26-w6-multilang-body-plan-2026-12-06.md:148`). This matches the ABI lock’s `string-encoding=utf8` (`v26/contracts/abi-lock-v0.md:44`, `:51`) and locked Z1a lift evidence (`v26/z1a/probes/artifacts/component-print.txt:249`). |
| V02/V12 H→G | **pass** | Directional impossibility is now explicit reference-only NA with exact static IDs and rationales (`docs/plans/v26-w6-multilang-body-plan-2026-12-06.md:298`, `:308`, `:447-449`). |
| V11 | **pass** | Async classification is parser-level and pre-decode; G→H construction inability alone is bounded `W6-MISS-01`, while H→G remains required (`:148`, `:307`, `:429`). |
| V13 | **pass** | Descriptor `abi_version` mismatch remains `abi_version_mismatch` in both directions (`:309`), after byte/core/surface inspection (`:152`). |
| V14 | **pass** | Core-module input is rejected as `not_a_component` at byte parse before decode/precompile (`:310`, `:148`); H→G is exactly registered as `W6-NA-V14-HG` (`:449`). |
| XP classes | **pass** | XP01–XP08 remain byte/ABI-shape based, not lane-label based; XP07/XP08 valid cross-lane artifacts must load but cannot earn language credit (`:316-336`). |
| required unknown-export coverage | **pass** | Component-level unknown export is V02 G→H; core-level unknown export has wrong-language provenance coverage in XP03/XP04 (`:298`, `:314`, `:329-330`). |
| required type-mismatch coverage | **pass** | V06 runs in both realizable host/artifact directions, and XP05/XP06 cover wrong-language provenance pairs (`:302`, `:314`, `:331-332`). |
| required legacy/wrong-language coverage | **pass** | Legacy core-name rejection is covered bidirectionally by XP01/XP02 as `legacy_export` at `core_abi_inspect` (`:314`, `:327-328`). |
| inspected-component-to-cwasm binding | **pass** | Identity verification covers artifact/cwasm digests (`:147`); the same Engine must precompile the exact freshly inspected bytes and match the cwasm digest before deserialize, otherwise `cwasm_component_binding_mismatch` (`:150`). |
| exact corpus/trap | **pass** | Corpus constructors, deterministic stream, expected digests, C16 sensitivity, semantic-negative control, and the exact `16*1024*1024+1` realloc-time unreachable trap remain frozen (`:205-230`). |
| red-only preserve/stop | **pass** | Red preserves append-only evidence/summary/harness-log and stops; no handoff, closeout reviews, commit, push, or automatic full-gate rerun (`:496`, `:500`). |
| lane path exclusivity | **pass** | Lane write sets remain disjoint and coordinator integration serial (`:455-467`). |
| four-state mapping | **pass** | Pass/fail/missing/NA semantics are defined (`:381-388`); static NA and cell requiredness are now machine-readable and exhaustive (`:441-451`). |
| `engine_new_count` | **pass** | Primary matrix remains single-process/single-thread with one Engine; `engine_new_count` must be hard-asserted exactly 1 (`:177`) and is carried in evidence (`:370`). |

## Authorization boundary check

The corrected plan remains within the owner authorization: W6 is independent of W5; green is only `pass_green_spike_only`; production enablement, Q2/C1 implementation approval, contract upgrade, W7 release, host imports/WASI, Rust/Swift readiness, and independent compiler-ecosystem diversity remain forbidden dependencies. Async parser-level rejection is explicitly not async runtime support.

## Historical review — superseded rejection

### Prior reviewed hash

`c190af4cdb7ccac5943653da69e237f1a25c7fa965b9a1e3e00775bc2dcbd933` — exact match at the time of the first review.

### Prior verdict

**REJECT**

### Prior blocking findings, now resolved

1. **B1 — V11 G→H had no pipeline path that could produce `step_async`.** The prior plan pinned wasmtime without `component-model-async` but required constructible async artifacts to reach wasmtime surface validation as `step_async`. Since wasmparser validation rejects async component function types when `cm_async` is off, the required class was unreachable. This is resolved in the current hash by parser-level pre-decode async-bit and canonical-option classification.
2. **B2 — V02/V12 H→G `not-applicable` entries were not validly frozen.** The prior plan marked those directions NA but did not require exact static registry IDs or a complete `cell_requiredness` map. This is resolved in the current hash by `W6-NA-V02-HG`, `W6-NA-V12-HG`, `W6-NA-V14-HG`, and the mandatory machine-readable requiredness registry.

## Required disposition

The corrected plan at SHA-256 `80d705b45696b6e99ccd6794f5a692ed84d1c3798d337a87ff8d6172061ead9d` is acceptable to proceed to the authorized next step, subject to the plan’s own freeze, narrow-test, one-full-gate, red-stop, and closeout boundaries.
