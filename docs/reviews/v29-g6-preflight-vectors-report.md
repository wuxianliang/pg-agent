# V29 G6 preflight G6-P0-E report — Shared golden / ABI-negative corpus

- **Task:** G6-P0-E — Shared golden / ABI-negative corpus
- **Baseline HEAD:** start `3b81981520a0caef444114a231864ca18797c013`; this matches `v29/.scratch/g6-preflight/_shared/baseline.json` `source_head`. The task-book header still names `2e1b2da1` (an ancestor, stale relative to the shared baseline). During this lane HEAD advanced to `d8348ead009755a6846e793f8f506ab2717720f9` (`v29: research WASI 0.3 multilingual plugin harness`); that commit adds one plan document only and does not touch the ABI or protected paths.
- **Verdict:** **GO (G6-P0-E corpus deliverable only; not a G6 formal gate GO)**
- **Scope / non-scope:** Build an independent, machine-readable, reusable `preflight-step-v1` golden corpus and ABI-negative vectors for `pgagent:fiber-core@1.0.0#fiber`; validate negative classification with existing G5 resolver/admission/expected-contract logic; record runtime-only and gap items for the G6 formal gate. Not in scope: G6 formal vectors, language lanes, G7 host world, live PostgreSQL execution, production activation, commit/push.
- **Toolchain (exact versions + integrity):** Python 3.14.6; `wasm-tools 1.263.0` (`sha256 74848fd45a5be18118995544470c1de5e7f3b68432cc23c609181f76e03b8ce6`); pinned resolver `v29-dig-surface-resolver` (`sha256 d8e1fdacc7ef46401ec6429c92831455ace997fee8bd9f0b0d392bbefd304dbb`; manifest `sha256 d52594aa63828f339033c73710e9cb6ac0bdf202992b3cb47520f16285664ff9`); parser coordinate `wasmparser-0.263.0+wit-parser-0.263.0+wasm-tools-1.263.0`. Shared baseline toolchains recorded but not used by this lane: host Rust 1.99.1, guest Rust 1.96.0, cargo-pgrx/pgrx 0.20.1, Wasmtime 44.0.0, PostgreSQL 18.4, clang 23.1.6, Node v24.23.0, npm 11.21.3. Auxiliary sanity only: `wasmtime 51.0.0` CLI (not G5 44.0.0, not gate evidence).
- **Commands and exit codes:** see §1 and Appendix B. All required commands exited 0; the only nonzero exits were the intentional auxiliary Wasmtime trap probes.
- **Evidence counts / digests:** golden 16 cases; ABI-negative 54 cases + 2 controls; 31 required negative categories, 0 missing; validation 1,129/1,129 checks passed; `golden.json` `sha256 fc12881a78d246c962314d6038ea4b6b1960672f745206051b83994f2aea0096`; `abi-negative.json` `sha256 2954218877f96b90bdf14d2b3e454203096652198a12bbb3e3146ddb5db90ed5`; `validation.json` `sha256 1aa964e66c009955ff2ce57fe1880bd54292323d232938c34a37cee056ceda14`; `manifest.json` `sha256 0b2f50a4f649b622e96fb9a1010a12702c3085797d78d985f48036e0b6918f55`; artifact tree `sha256 87acee31d7e9545c6b50bf887f57d58d8e564d24d9cc25c59a1a8968f2f2fb8e` (59 files, 3,597,095 bytes).
- **Real G5 admission/approval/execute_step/receipt results:** **none live.** No PostgreSQL 18.4 scratch or `execute_step` run was performed in this lane. G5 layer-B `admission.inspect` and the pinned resolver `admit-core` path were used for all 54 negatives and 2 controls. 42 negatives were rejected by at least one layer, 1 is an explicit G5 gap, and 11 are runtime-only and unverified.
- **Two clean build results:** two independent rounds, each 65 files / 3,784,852 bytes, both tree `sha256 bdf2e3762f1caa71eea5be7dbb68c1b424e4a70f0d286a5dba226e4a7e8b858f`; byte-identical, including artifacts, evidence, build manifest, and validation.
- **Resource limits observed:** exact 65,536-byte control accepted by admission and resolver; 65,537 bytes rejected (`binary_size_limit` / `input_too_large`); runtime `component_too_large` not executed. Memory/table/fuel/input/output/depth vectors are defined and surface-checked, but their live executor rejections are not executed. No limit was relaxed.
- **Remaining blockers / decisions:** close the G5 UTF-16 string-encoding gap; execute runtime-only vectors on the G6 live G5 executor gate; decide the G5 public envelope limit interaction with the 1 MiB input/output ceilings; migrate this preflight corpus into `v29/wasm/vectors/**` and add live G6 evidence.
- **Protected paths touched:** **none.** Writes were limited to `v29/.scratch/g6-preflight/vectors/**` and this report. `git diff --exit-code HEAD -- v29/wasm v29/tests v26 docs/designs/v29-g0 v29/migrations.py uv.lock v29/.scratch/g6-preflight/_shared` exited 0. No commit, push, provider, network, or shared `pgembed` prefix use.
- **Recommendation for G6 formal implementation:** migrate the stable IDs, digests, ABI pins, and case expectations; keep runtime-unverified and gap cases explicitly non-GO until live evidence exists; add a live G5 admission/approval/build/CAS/execute_step/receipt gate; fix or explicitly gate the UTF-16 string-encoding acceptance; decide how the formal gate reaches the 1 MiB boundary given the current CBOR envelope cap. See §9.

---

## 1. Commands and exit codes

Run from `/Users/wxl/Projects/pg-agent`.

| Command | Exit |
|---|---:|
| `git rev-parse HEAD` (start) | 0 (`3b81981520a0caef444114a231864ca18797c013`) |
| `PYTHONDONTWRITEBYTECODE=1 python3 -B v29/.scratch/g6-preflight/vectors/run_two_rounds.py` | 0 |
| `python3 -B v29/.scratch/g6-preflight/vectors/build_vectors.py --out-dir v29/.scratch/g6-preflight/vectors/rounds/round-1` | 0 |
| `python3 -B v29/.scratch/g6-preflight/vectors/validate_vectors.py --corpus-dir v29/.scratch/g6-preflight/vectors/rounds/round-1` | 0 |
| `python3 -B v29/.scratch/g6-preflight/vectors/build_vectors.py --out-dir v29/.scratch/g6-preflight/vectors/rounds/round-2` | 0 |
| `python3 -B v29/.scratch/g6-preflight/vectors/validate_vectors.py --corpus-dir v29/.scratch/g6-preflight/vectors/rounds/round-2` | 0 |
| Digest/round verification snippet (manifest, validation, rounds) | 0 |
| `git diff --exit-code HEAD -- v29/wasm v29/tests v26 docs/designs/v29-g0 v29/migrations.py uv.lock v29/.scratch/g6-preflight/_shared` | 0 |
| `wasmtime --version` (auxiliary) | 0 (`wasmtime 51.0.0 (32656dc48 2026-11-20)`) |
| `wasmtime run --invoke 'step([97,98,99])' .../step-append.declared.wasm` (auxiliary) | 0 (`ok([97, 98, 99, 58, 103, 54])`) |
| Auxiliary Wasmtime probes for return-area-invalid / return-area-pointer / invalid-UTF-8 artifacts | 1 each (expected traps; not G5 gate evidence) |

The driver writes the exact command records to `v29/.scratch/g6-preflight/vectors/rounds/commands.json`.

## 2. Deliverables and ABI pins

- `v29/.scratch/g6-preflight/vectors/golden.json` — 16 positive cases.
- `v29/.scratch/g6-preflight/vectors/abi-negative.json` — 54 negative cases, 2 controls, required-category list.
- `v29/.scratch/g6-preflight/vectors/artifacts/` — component binaries, large golden input/output files, and negative request inputs.
- `v29/.scratch/g6-preflight/vectors/validation.json` — per-case G5 admission/resolver observations, checks, gap, and runtime-unverified list.
- `v29/.scratch/g6-preflight/vectors/rounds/` — two independent clean rounds and byte-level comparison.
- `v29/.scratch/g6-preflight/vectors/evidence/` — UTF-16 gap evidence.
- `v29/.scratch/g6-preflight/vectors/README.md` — schema and reproduction notes.

The ABI is exactly the G5 core contract:

```wit
package pgagent:fiber-core@1.0.0;

world fiber {
  export step: func(input: list<u8>) -> result<list<u8>, string>;
}
```

- Expected WIT file `sha256`: `03ee295b1c3d593e064eae1180acf58c052cee21f6a311bc47b1aef989cfde90`.
- Expected WIT source digest: `88347c0fd803bad0fbf0e07a64d70850905af5e590fac377048aec1d3b5d7bfc`.
- Expected surface digest: `b7ef464dcc8cf7d1a3c50a2ddb1ae1040758539993efc1d16b6894ad3ecab334`.
- Semantics: `step(input) = Ok(input || b":g6")`, raw bytes, zero imports / WASI-off.
- Expected outputs are computed only from the semantics rule; no language implementation or guest execution is used to define them.

## 3. Positive coverage

| ID | input bytes | output bytes | tags |
|---|---:|---:|---|
| `GOLD-EMPTY-01` | 0 | 3 | empty |
| `GOLD-SINGLE-NUL-01` | 1 | 4 | single_byte |
| `GOLD-SINGLE-FF-01` | 1 | 4 | single_byte, binary_non_utf8 |
| `GOLD-ASCII-HELLO-01` | 15 | 18 | ascii |
| `GOLD-ASCII-CONTROL-01` | 8 | 11 | ascii |
| `GOLD-ASCII-ALREADY-SUFFIX-01` | 6 | 9 | ascii, suffix_append |
| `GOLD-BINARY-MIXED-01` | 7 | 10 | binary_non_utf8 |
| `GOLD-BINARY-INVALID-UTF8-01` | 8 | 11 | binary_non_utf8 |
| `GOLD-BOUNDARY-255-01` | 255 | 258 | boundary_length |
| `GOLD-BOUNDARY-256-01` | 256 | 259 | boundary_length |
| `GOLD-BOUNDARY-4096-01` | 4096 | 4099 | boundary_length |
| `GOLD-BOUNDARY-65535-01` | 65535 | 65538 | boundary_length |
| `GOLD-BOUNDARY-65536-01` | 65536 | 65539 | boundary_length |
| `GOLD-BOUNDARY-1048573-01` | 1048573 | 1048576 | boundary_length, max_safe_io_boundary |
| `GOLD-REPEAT-ASCII-01` | 9 | 12 | repeat, ascii |
| `GOLD-REPEAT-BINARY-01` | 9 | 12 | repeat, binary_non_utf8 |

Every case records input/output length, SHA-256, and bytes (inline base64 or lane-local file). The two repeat cases set `repeat_count = 3` and carry three identical expected run digests. The validator recomputes every expected output as `input || b":g6"` and verifies all input/output digests and lengths.

The largest positive case has input 1,048,573 and output exactly 1,048,576 bytes. Because G5 public `execute_step` wraps input in a CBOR envelope capped at 1 MiB, this case may need a direct component harness or a G6 envelope decision; it is still a valid semantic golden within the guest input/output ceilings.

## 4. ABI-negative coverage

The corpus has **54 cases**, **2 controls**, and **31 required categories**, all present. Category summary:

| Required category | Cases | G5 result / validation status |
|---|---|---|
| `identity.package` | `NEG-IDENTITY-PACKAGE-01` | admission `invalid_component_identity`; resolver `binding_conflict`; `verified_rejected` |
| `identity.version` | `NEG-IDENTITY-VERSION-01` | admission `invalid_component_identity`; resolver `binding_conflict`; `verified_rejected` |
| `identity.world` | `NEG-IDENTITY-WORLD-01` | admission `invalid_component_identity`; resolver `binding_conflict`; `verified_rejected` |
| `export.missing_step` | `NEG-EXPORT-MISSING-STEP-01` | admission `exports_mismatch`; resolver `expected_contract_mismatch`; `verified_rejected` |
| `import.invoke` | `NEG-IMPORT-INVOKE-01` | admission `imports_mismatch`; resolver `core_host_import_forbidden`; `verified_rejected` |
| `import.wasi` | `NEG-IMPORT-WASI-01` | admission `imports_mismatch`; resolver `core_host_import_forbidden`; `verified_rejected` |
| `import.host` | `NEG-IMPORT-HOST-01` | admission `imports_mismatch`; resolver `core_host_import_forbidden`; `verified_rejected` |
| `signature.input-u16` | `NEG-SIGNATURE-INPUT-U16-01` | admission accept; resolver `expected_contract_mismatch`; `verified_rejected_by_resolver_only` |
| `signature.extra-param` | `NEG-SIGNATURE-EXTRA-PARAM-01` | admission accept; resolver `expected_contract_mismatch`; `verified_rejected_by_resolver_only` |
| `signature.input-string` | `NEG-SIGNATURE-INPUT-STRING-01` | admission accept; resolver `expected_contract_mismatch`; `verified_rejected_by_resolver_only` |
| `signature.return-ok-u16` | `NEG-SIGNATURE-RETURN-OK-U16-01` | admission accept; resolver `expected_contract_mismatch`; `verified_rejected_by_resolver_only` |
| `signature.return-ok-string` | `NEG-SIGNATURE-RETURN-OK-STRING-01` | admission accept; resolver `expected_contract_mismatch`; `verified_rejected_by_resolver_only` |
| `signature.return-err-u32` | `NEG-SIGNATURE-RETURN-ERR-U32-01` | admission accept; resolver `expected_contract_mismatch`; `verified_rejected_by_resolver_only` |
| `string_encoding.utf16` | `NEG-STRING-ENCODING-UTF16-01` | admission accept; resolver accept; **`g5_gap`** |
| `return_area` | `NEG-RETURN-AREA-DISCRIMINANT-01`, `NEG-RETURN-AREA-POINTER-01` | admission/resolver accept; runtime `trap`; `runtime_unverified` |
| `string_encoding.runtime_utf8` | `NEG-RETURN-STRING-INVALID-UTF8-01` | admission/resolver accept; runtime `trap`; `runtime_unverified` |
| `component.malformed` | `NEG-COMPONENT-NOT-A-COMPONENT-01`, `NEG-COMPONENT-WRONG-MAGIC-01`, `NEG-COMPONENT-TRUNCATED-01`, `NEG-COMPONENT-BAD-SECTION-SIZE-01` | admission/resolver reject; `verified_rejected` |
| `component.decode_error` | `NEG-COMPONENT-DECODE-ERROR-01` | admission accept; resolver `component_decode_error`; `verified_rejected_by_resolver_only` |
| `declaration.missing` | `NEG-DECL-MISSING-01` | admission/resolver `missing_component_declaration`; `verified_rejected` |
| `declaration.duplicate` | `NEG-DECL-DUPLICATE-01` | admission/resolver `duplicate_component_declaration`; `verified_rejected` |
| `declaration.noncanonical` | 8 cases (`WHITESPACE`, `KEY-ORDER`, `LEADING-WHITESPACE`, `BOM`, `DUPLICATE-KEY`, `TRAILING-DATA`, `INVALID-JSON`, `INVALID-UTF8`) | admission/resolver reject with matching layer codes; `verified_rejected` |
| `declaration.unknown_field` | `NEG-DECL-UNKNOWN-FIELD-01` | admission/resolver `unknown_field`; `verified_rejected` |
| `declaration.schema_mismatch` | `NEG-DECL-SCHEMA-MISMATCH-01` | admission/resolver `schema_mismatch`; `verified_rejected` |
| `declaration.schema_version` | `NEG-DECL-SCHEMA-VERSION-01` | admission/resolver `schema_version_unsupported`; `verified_rejected` |
| `resource.component_bytes` | `NEG-RESOURCE-COMPONENT-BYTES-01` | admission `binary_size_limit`; resolver `input_too_large`; runtime `component_too_large` unexecuted |
| `resource.memory` | `NEG-RESOURCE-MEMORY-01` | admission/resolver accept; runtime `memory_exceeded`; `runtime_unverified` |
| `resource.table` | `NEG-RESOURCE-TABLE-01` | admission/resolver accept; runtime `table_exceeded`; `runtime_unverified` |
| `resource.fuel` | `NEG-RESOURCE-FUEL-01` | admission/resolver accept; runtime `fuel_exhausted`; `runtime_unverified` |
| `resource.input` | `NEG-RESOURCE-INPUT-BUDGET-01` | admission/resolver accept; runtime `input_too_large`; `runtime_unverified` |
| `resource.output` | `NEG-RESOURCE-OUTPUT-01` | admission/resolver accept; runtime `output_too_large`; `runtime_unverified` |
| `resource.depth` | `NEG-RESOURCE-DEPTH-01` | admission/resolver accept; runtime `depth_exceeded`; `runtime_unverified` |

Additional cases beyond the required minimum: empty export, declaration profile mismatch, noncanonical array order, duplicate entry, declaration size limit, non-empty capabilities, declaration imports/exports mismatch, invalid identity, invalid UTF-8, malformed JSON, memory-budget request, and input-envelope ceiling. The full 54-row matrix is in Appendix A.

Controls:

- `CTRL-REFERENCE-STEP-01` — synthetic append-step reference component accepted by admission and resolver; surface digest matches the frozen expected surface.
- `CTRL-COMPONENT-BYTES-AT-LIMIT-01` — component padded to exactly 65,536 bytes accepted by admission and resolver.

## 5. G5 validation results and the UTF-16 gap

Validation method:

1. `admission.inspect` (G5 layer-B declaration/section checks) on every negative artifact and control.
2. Pinned resolver `resolve --mode admit-core --embedded require --expected-wit ... --world fiber` on every negative artifact and control.
3. Recomputed expected-WIT source digest, limits profile digest, contract/manifest file digests, and expected surface digest.
4. Recomputed all golden outputs from `input || b":g6"`.

Results:

- 35 cases rejected by admission and resolver;
- 7 cases rejected by the resolver only (six signature/type variants plus the malformed type-ref component);
- 1 explicit G5 gap (`NEG-STRING-ENCODING-UTF16-01`);
- 11 runtime-only cases unverified;
- 2 controls accepted;
- 1,129/1,129 validation checks passed.

The UTF-16 gap is reproducible and is not a GO case:

- The component is built with `wasm-tools component embed --encoding utf16`.
- `wasm-tools print` shows `string-encoding=utf16` on the canonical lift.
- The pinned resolver returns `status=ok` and the same surface digest
  `b7ef464dcc8cf7d1a3c50a2ddb1ae1040758539993efc1d16b6894ad3ecab334` as the UTF-8 expected contract.
- Evidence: `v29/.scratch/g6-preflight/vectors/evidence/utf16-component.print.txt` and `utf16-resolver.json`.

Implication: the current G5 surface model/digest does not bind canonical string encoding. G6 must either bind it in the surface model/digest or reject non-UTF-8 component encodings before admission. Until then, a UTF-16 component can be admitted as if it were the UTF-8 expected contract.

A related coverage note: `NEG-COMPONENT-DECODE-ERROR-01` is accepted by `admission.inspect` alone but rejected by the resolver with `component_decode_error`. G5's trust chain uses the resolver module, so the combined G5 path catches it; the G6 formal gate must ensure the decode/resolve step remains mandatory and must not rely on layer-B admission alone.

No live G5 admission/approval/build/attestation/CAS/`execute_step`/receipt run was performed. Therefore this report makes no live-executor claim.

## 6. Two-round consistency

Two clean rounds were generated and validated independently:

| Round | Files | Bytes | Tree SHA-256 |
|---|---:|---:|---|
| `rounds/round-1` | 65 | 3,784,852 | `bdf2e3762f1caa71eea5be7dbb68c1b424e4a70f0d286a5dba226e4a7e8b858f` |
| `rounds/round-2` | 65 | 3,784,852 | `bdf2e3762f1caa71eea5be7dbb68c1b424e4a70f0d286a5dba226e4a7e8b858f` |

The comparison covers `golden.json`, `abi-negative.json`, every artifact, evidence files, `build-manifest.json`, and `validation.json`. `rounds/comparison.json` records `byte_identical: true`; no timestamps are embedded in generated corpus or validation files. Root `golden.json` / `abi-negative.json` are the published round-1 corpus and match both rounds byte-for-byte.

## 7. Unverified negatives and future G6 gate capabilities

Runtime-only cases (11):

| ID | Expected G5 executor result | Why unverified |
|---|---|---|
| `NEG-RETURN-AREA-DISCRIMINANT-01` | `trap` (entered 1) | canonical result-area validation requires execution |
| `NEG-RETURN-AREA-POINTER-01` | `trap` (entered 1) | canonical result-area pointer validation requires execution |
| `NEG-RETURN-STRING-INVALID-UTF8-01` | `trap` (entered 1) | canonical string UTF-8 validation requires execution |
| `NEG-RESOURCE-MEMORY-01` | `memory_exceeded` (entered 0) | memory limiter requires live instantiation |
| `NEG-RESOURCE-TABLE-01` | `table_exceeded` (entered 0) | table limiter requires live instantiation |
| `NEG-RESOURCE-FUEL-01` | `fuel_exhausted` (entered 1) | fuel exhaustion requires live execution |
| `NEG-RESOURCE-MEMORY-BUDGET-01` | `memory_exceeded` (entered 0) | per-request memory limiter requires live instantiation |
| `NEG-RESOURCE-INPUT-BUDGET-01` | `input_too_large` (entered 0) | trust-chain budget check requires live executor |
| `NEG-RESOURCE-INPUT-ENVELOPE-01` | `malformed_envelope` (entered 0) | public CBOR envelope cap requires live executor; direct trust-chain reason would be `input_too_large` |
| `NEG-RESOURCE-OUTPUT-01` | `output_too_large` (entered 1) | output budget check requires live execution |
| `NEG-RESOURCE-DEPTH-01` | `depth_exceeded` (entered 0) | trust-chain depth check requires live executor |

Additionally, `NEG-RESOURCE-COMPONENT-BYTES-01` is verified rejected at admission/resolver, but its runtime trust-chain reason `component_too_large` was not executed. Its `verification_plan.status_hint` is `partially_verified_runtime_requires_live_g5_executor`.

G6 formal gate capabilities needed:

- Live PostgreSQL 18.4 admission → approval → build/attestation → CAS → `execute_step` → receipt harness with the recorded budget envelope.
- A way to reach runtime limit cases that are currently unreachable through the public envelope (notably near-1 MiB input/output and the 1 MiB CBOR envelope cap).
- A resolver/surface-model fix or explicit gate for canonical string encoding.
- Mandatory component decode/resolve in the formal admission path, not layer-B admission alone.

Auxiliary sanity only (not G5 evidence, not used to derive expected): `wasmtime 51.0.0` invoked the reference fixture and returned `ok([97, 98, 99, 58, 103, 54])` for input `abc`, and reported discriminant-out-of-range, pointer-out-of-bounds, and invalid-UTF-8 errors for the three corresponding runtime artifacts. G5 pins Wasmtime 44.0.0, so this is not a G5 result.

## 8. Remaining blockers and decisions

1. **UTF-16 string encoding is accepted by the current resolver.** This is a concrete G6 blocker for ABI-negative coverage; the vector is present and evidenced.
2. **Runtime-only vectors are not executed.** The corpus is complete at the vector level, but the G6 formal gate must execute them and record actual reason codes, entered flags, fuel consumption, and receipts.
3. **Public envelope cap vs 1 MiB limits.** `execute_step`'s CBOR envelope is capped at 1,048,576 bytes. A 1 MiB+1 input is rejected as `malformed_envelope` before trust-chain `input_too_large`; a near-1 MiB input that would produce >1 MiB output also cannot be delivered. G6 must decide whether to add a direct component harness, adjust the envelope, or narrow the formal boundary.
4. **Formal vectors do not exist yet.** This lane is preflight scratch; `v29/wasm/vectors/golden.json` and `abi-negative.json` still need to be authored from this corpus with the G6 schema and live evidence.
5. **Language lanes have not consumed this corpus yet.** C17/Rust/JS/TS lanes must build their own guests; the synthetic reference fixture is not a substitute and must not be used as a language gate.
6. **No G0/G5 historical debt or production activation was closed here.** No production target, no shared `pgembed` prefix, no activation.

## 9. Recommendation for G6 formal vectors

1. **Migrate stable IDs and digests.** Keep the 16 golden IDs and 54 negative IDs; preserve the input/output and artifact digests. The formal files should be generated or copied deterministically, not re-authored by hand.
2. **Keep the ABI pins and semantic rule.** Carry `expected_wit_file_sha256`, `expected_wit_source_digest`, `expected_surface_digest`, `parser_coordinate`, `limits`, and the `preflight-step-v1` rule into the formal files.
3. **Separate formal expectations from preflight observations.** In `v29/wasm/vectors/abi-negative.json`, keep `expected.g6` as the formal requirement; move `expected.g5` and the current `validation.json` observations to G6 evidence, or relabel them as preflight evidence. Do not let a G5 gap case silently become GO.
4. **Add live execution evidence.** For every runtime-only case, record the real G6 admission/approval/build/CAS/execute_step/receipt result, including `entered`, reason code, fuel consumed, and output absence/presence. Update the case status only after that evidence exists.
5. **Close the string-encoding gap before claiming ABI-negative completeness.** Either bind canonical string encoding in the resolver/surface model and reject UTF-16, or make the expected contract explicitly encoding-aware. Re-run `NEG-STRING-ENCODING-UTF16-01` and record the rejection.
6. **Decide the envelope/boundary policy.** Document whether G6 formal vectors use the public CBOR envelope or a direct component harness. If the 1 MiB boundary remains in the corpus, add a G6 gate that can actually reach it; otherwise lower the boundary explicitly and record the deviation.
7. **Keep controls and add coverage.** Keep `CTRL-COMPONENT-BYTES-AT-LIMIT-01` and `CTRL-REFERENCE-STEP-01`. Consider adding formal negatives for nested same-name `pgagent:component` sections, declaration count/string limits, duplicate nested keys, core-level WASI/`wasi_snapshot_preview1` imports, and trust-chain `component_too_large` live evidence.
8. **Do not include language-specific runtime details in the general corpus.** The reference WAT fixture is a control only; C17/Rust/JS/TS must each build their own component from source and run the shared golden cases.
9. **Keep the preflight scratch intact.** Preserve `rounds/round-1`, `rounds/round-2`, `rounds/comparison.json`, `validation.json`, and the UTF-16 evidence for audit; do not overwrite them when migrating.

## 10. Protected paths and repository state

- Writes: `v29/.scratch/g6-preflight/vectors/**` and this report only.
- Not touched: `_shared/`, other task lanes, `v29/wasm/**`, `v29/tests/**`, `v26/**`, G0/G5 freeze files, `v29/migrations.py`, `uv.lock`, shared `pgembed` prefix.
- No commit, push, live provider, network, or database.
- `git diff --exit-code HEAD -- v29/wasm v29/tests v26 docs/designs/v29-g0 v29/migrations.py uv.lock v29/.scratch/g6-preflight/_shared` exit 0.
- Concurrent HEAD movement was a docs-only commit; no protected path changed.

## Appendix A — full ABI-negative matrix

| ID | category | G5 admission | G5 resolver | status |
|---|---|---|---|---|
| `NEG-IDENTITY-PACKAGE-01` | `identity.package` | `reject:invalid_component_identity` | `reject:binding_conflict` | `verified_rejected` |
| `NEG-IDENTITY-VERSION-01` | `identity.version` | `reject:invalid_component_identity` | `reject:binding_conflict` | `verified_rejected` |
| `NEG-IDENTITY-WORLD-01` | `identity.world` | `reject:invalid_component_identity` | `reject:binding_conflict` | `verified_rejected` |
| `NEG-EXPORT-MISSING-STEP-01` | `export.missing_step` | `reject:exports_mismatch` | `reject:expected_contract_mismatch` | `verified_rejected` |
| `NEG-EXPORT-EMPTY-01` | `export.empty` | `reject:exports_mismatch` | `reject:expected_contract_mismatch` | `verified_rejected` |
| `NEG-IMPORT-INVOKE-01` | `import.invoke` | `reject:imports_mismatch` | `reject:core_host_import_forbidden` | `verified_rejected` |
| `NEG-IMPORT-WASI-01` | `import.wasi` | `reject:imports_mismatch` | `reject:core_host_import_forbidden` | `verified_rejected` |
| `NEG-IMPORT-HOST-01` | `import.host` | `reject:imports_mismatch` | `reject:core_host_import_forbidden` | `verified_rejected` |
| `NEG-SIGNATURE-INPUT-U16-01` | `signature.input-u16` | `accept` | `reject:expected_contract_mismatch` | `verified_rejected_by_resolver_only` |
| `NEG-SIGNATURE-EXTRA-PARAM-01` | `signature.extra-param` | `accept` | `reject:expected_contract_mismatch` | `verified_rejected_by_resolver_only` |
| `NEG-SIGNATURE-INPUT-STRING-01` | `signature.input-string` | `accept` | `reject:expected_contract_mismatch` | `verified_rejected_by_resolver_only` |
| `NEG-SIGNATURE-RETURN-OK-U16-01` | `signature.return-ok-u16` | `accept` | `reject:expected_contract_mismatch` | `verified_rejected_by_resolver_only` |
| `NEG-SIGNATURE-RETURN-OK-STRING-01` | `signature.return-ok-string` | `accept` | `reject:expected_contract_mismatch` | `verified_rejected_by_resolver_only` |
| `NEG-SIGNATURE-RETURN-ERR-U32-01` | `signature.return-err-u32` | `accept` | `reject:expected_contract_mismatch` | `verified_rejected_by_resolver_only` |
| `NEG-STRING-ENCODING-UTF16-01` | `string_encoding.utf16` | `accept` | `accept` | `g5_gap` |
| `NEG-COMPONENT-NOT-A-COMPONENT-01` | `component.malformed` | `reject:not_a_component` | `reject:malformed_component` | `verified_rejected` |
| `NEG-COMPONENT-WRONG-MAGIC-01` | `component.malformed` | `reject:not_a_component` | `reject:not_a_component` | `verified_rejected` |
| `NEG-COMPONENT-TRUNCATED-01` | `component.malformed` | `reject:malformed_component` | `reject:malformed_component` | `verified_rejected` |
| `NEG-COMPONENT-BAD-SECTION-SIZE-01` | `component.malformed` | `reject:malformed_component` | `reject:malformed_component` | `verified_rejected` |
| `NEG-COMPONENT-DECODE-ERROR-01` | `component.decode_error` | `accept` | `reject:component_decode_error` | `verified_rejected_by_resolver_only` |
| `NEG-DECL-MISSING-01` | `declaration.missing` | `reject:missing_component_declaration` | `reject:missing_component_declaration` | `verified_rejected` |
| `NEG-DECL-DUPLICATE-01` | `declaration.duplicate` | `reject:duplicate_component_declaration` | `reject:duplicate_component_declaration` | `verified_rejected` |
| `NEG-DECL-NONCANONICAL-WHITESPACE-01` | `declaration.noncanonical` | `reject:noncanonical_encoding` | `reject:noncanonical_encoding` | `verified_rejected` |
| `NEG-DECL-NONCANONICAL-KEY-ORDER-01` | `declaration.noncanonical` | `reject:noncanonical_encoding` | `reject:noncanonical_encoding` | `verified_rejected` |
| `NEG-DECL-LEADING-WHITESPACE-01` | `declaration.noncanonical` | `reject:leading_whitespace` | `reject:leading_whitespace` | `verified_rejected` |
| `NEG-DECL-BOM-01` | `declaration.noncanonical` | `reject:bom_not_allowed` | `reject:bom_not_allowed` | `verified_rejected` |
| `NEG-DECL-DUPLICATE-KEY-01` | `declaration.noncanonical` | `reject:duplicate_key` | `reject:duplicate_key` | `verified_rejected` |
| `NEG-DECL-TRAILING-DATA-01` | `declaration.noncanonical` | `reject:noncanonical_encoding` | `reject:trailing_data` | `verified_rejected` |
| `NEG-DECL-INVALID-JSON-01` | `declaration.noncanonical` | `reject:noncanonical_encoding` | `reject:unexpected_end` | `verified_rejected` |
| `NEG-DECL-INVALID-UTF8-01` | `declaration.noncanonical` | `reject:invalid_utf8` | `reject:invalid_utf8` | `verified_rejected` |
| `NEG-DECL-UNKNOWN-FIELD-01` | `declaration.unknown_field` | `reject:unknown_field` | `reject:unknown_field` | `verified_rejected` |
| `NEG-DECL-MISSING-FIELD-01` | `declaration.missing_field` | `reject:missing_field` | `reject:missing_field` | `verified_rejected` |
| `NEG-DECL-SCHEMA-MISMATCH-01` | `declaration.schema_mismatch` | `reject:schema_mismatch` | `reject:schema_mismatch` | `verified_rejected` |
| `NEG-DECL-SCHEMA-VERSION-01` | `declaration.schema_version` | `reject:schema_version_unsupported` | `reject:schema_version_unsupported` | `verified_rejected` |
| `NEG-DECL-PROFILE-MISMATCH-01` | `declaration.profile_mismatch` | `reject:unsupported_profile` | `reject:unsupported_profile` | `verified_rejected` |
| `NEG-DECL-ARRAY-ORDER-01` | `declaration.noncanonical_array_order` | `reject:noncanonical_array_order` | `reject:noncanonical_array_order` | `verified_rejected` |
| `NEG-DECL-DUPLICATE-ENTRY-01` | `declaration.duplicate_entry` | `reject:duplicate_entry` | `reject:duplicate_entry` | `verified_rejected` |
| `NEG-DECL-SIZE-LIMIT-01` | `declaration.size_limit` | `reject:declaration_size_limit` | `reject:declaration_size_limit` | `verified_rejected` |
| `NEG-DECL-CAPABILITIES-NONEMPTY-01` | `declaration.capabilities_not_empty` | `reject:capabilities_not_empty` | `reject:capabilities_not_empty` | `verified_rejected` |
| `NEG-DECL-IMPORTS-MISMATCH-01` | `declaration.imports_mismatch` | `reject:imports_mismatch` | `reject:imports_mismatch` | `verified_rejected` |
| `NEG-DECL-EXPORTS-MISMATCH-01` | `declaration.exports_mismatch` | `reject:exports_mismatch` | `reject:exports_mismatch` | `verified_rejected` |
| `NEG-DECL-INVALID-IDENTITY-01` | `declaration.invalid_identity` | `reject:invalid_component_identity` | `reject:invalid_component_identity` | `verified_rejected` |
| `NEG-RETURN-AREA-DISCRIMINANT-01` | `return_area` | `accept` | `accept` | `runtime_unverified` |
| `NEG-RETURN-AREA-POINTER-01` | `return_area` | `accept` | `accept` | `runtime_unverified` |
| `NEG-RETURN-STRING-INVALID-UTF8-01` | `string_encoding.runtime_utf8` | `accept` | `accept` | `runtime_unverified` |
| `NEG-RESOURCE-MEMORY-01` | `resource.memory` | `accept` | `accept` | `runtime_unverified` |
| `NEG-RESOURCE-TABLE-01` | `resource.table` | `accept` | `accept` | `runtime_unverified` |
| `NEG-RESOURCE-FUEL-01` | `resource.fuel` | `accept` | `accept` | `runtime_unverified` |
| `NEG-RESOURCE-MEMORY-BUDGET-01` | `resource.memory_budget` | `accept` | `accept` | `runtime_unverified` |
| `NEG-RESOURCE-INPUT-BUDGET-01` | `resource.input` | `accept` | `accept` | `runtime_unverified` |
| `NEG-RESOURCE-INPUT-ENVELOPE-01` | `resource.input_ceiling` | `accept` | `accept` | `runtime_unverified` |
| `NEG-RESOURCE-OUTPUT-01` | `resource.output` | `accept` | `accept` | `runtime_unverified` |
| `NEG-RESOURCE-DEPTH-01` | `resource.depth` | `accept` | `accept` | `runtime_unverified` |
| `NEG-RESOURCE-COMPONENT-BYTES-01` | `resource.component_bytes` | `reject:binary_size_limit` | `reject:input_too_large` | `verified_rejected` (runtime aspect unexecuted) |

## Appendix B — toolchain and integrity summary

| Item | Value |
|---|---|
| Python | `3.14.6` |
| wasm-tools | `wasm-tools 1.263.0`, SHA-256 `74848fd45a5be18118995544470c1de5e7f3b68432cc23c609181f76e03b8ce6` |
| Resolver binary | `v29-dig-surface-resolver`, SHA-256 `d8e1fdacc7ef46401ec6429c92831455ace997fee8bd9f0b0d392bbefd304dbb` |
| Resolver manifest | SHA-256 `d52594aa63828f339033c73710e9cb6ac0bdf202992b3cb47520f16285664ff9` |
| Parser coordinate | `wasmparser-0.263.0+wit-parser-0.263.0+wasm-tools-1.263.0` |
| Expected WIT source digest | `88347c0fd803bad0fbf0e07a64d70850905af5e590fac377048aec1d3b5d7bfc` |
| Expected surface digest | `b7ef464dcc8cf7d1a3c50a2ddb1ae1040758539993efc1d16b6894ad3ecab334` |
| Expected WIT file SHA-256 | `03ee295b1c3d593e064eae1180acf58c052cee21f6a311bc47b1aef989cfde90` |
| Golden corpus SHA-256 | `fc12881a78d246c962314d6038ea4b6b1960672f745206051b83994f2aea0096` |
| ABI-negative corpus SHA-256 | `2954218877f96b90bdf14d2b3e454203096652198a12bbb3e3146ddb5db90ed5` |
| Validation SHA-256 | `1aa964e66c009955ff2ce57fe1880bd54292323d232938c34a37cee056ceda14` |
| Manifest SHA-256 | `0b2f50a4f649b622e96fb9a1010a12702c3085797d78d985f48036e0b6918f55` |
| Artifact tree SHA-256 | `87acee31d7e9545c6b50bf887f57d58d8e564d24d9cc25c59a1a8968f2f2fb8e` |
| Round tree SHA-256 | `bdf2e3762f1caa71eea5be7dbb68c1b424e4a70f0d286a5dba226e4a7e8b858f` |

Shared baseline toolchains not exercised by this lane: host Rust 1.99.1, guest Rust 1.96.0, cargo-pgrx/pgrx 0.20.1, Wasmtime 44.0.0, PostgreSQL 18.4, clang 23.1.6, Node v24.23.0, npm 11.21.3.
