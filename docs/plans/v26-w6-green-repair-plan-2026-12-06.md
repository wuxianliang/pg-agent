# v26 W6 green repair Deep Plan

日期：2026-12-06 · 状态：implementation-ready Deep Plan · 性质：纯文档计划；本计划本身不授权实现、不运行 gate、不修改 preserved red evidence

> Provenance guard: `prompt-exports/oracle-chat-2026-12-07-005132-new-chat-e51778-5698.md` is an unrelated V25 external-execution export, and `prompt-exports/oracle-plan-2026-12-07-011602-new-chat-da3383-e770.md` is an inconsistent generated Oracle baseline. Both are explicitly rejected and neither is a baseline for this plan. This plan uses only the verified W6 investigation, repository evidence, and the binding W6 representation ruling at `prompt-exports/oracle-chat-2026-12-07-004137-new-chat-37cdd9-ddbe.md`.

## Goal

Produce the smallest faithful repair for the proven W6 corpus evidence-serialization defect so that, after scratch-only production-seam validation and explicit owner authorization, exactly one fresh authoritative repair gate can establish or refute `pass_green_spike_only` without overwriting the preserved red run `v26/w6/evidence/w6-20261206T152452Z-6251x342000/`.

## Background

### Proven defect and frozen evidence state

- The completed investigation is `v26/w6/investigations/gate-evidence-serialization-2026-12-06.md`. Its verdict: the red gate is a coordinator implementation defect in corpus evidence serialization, not a C00 oracle/data defect and not invalid ABI evidence.
- `v26/w6/run_checks.py:253` constructs corpus oracle objects as `{case_id, expected, observed, comparison}` with `comparison=cell["state"]`; comparator states are `pass|fail|missing|not-applicable` (`v26/w6/harness/comparator.py:18,34-39`), while evidence oracle comparisons are exactly `exact|mismatch|not-run` (`v26/w6/schemas/evidence-case.schema.json:125-140`). The same object omits required `expected_sha256` and `observed_sha256`.
- `v26/w6/run_checks.py:253-256` reuses that one aggregate oracle object for both c17 and cpp20 evidence records. Aggregate corpus observations are nested under `observed.frontends` by `aggregate_corpus_cell()` at `v26/w6/harness/comparator.py:225-247`; per-frontend oracle comparisons are computed inside `corpus_cell()` at `v26/w6/harness/comparator.py:134-174`.
- ABI/XP records are valid because `oracle=None` becomes `{case_id:null, expected_sha256:null, observed_sha256:null, comparison:"not-run"}` in `build_case_evidence()` (`v26/w6/harness/evidence.py:268-312`, especially `:291`); reference-only NA records use the same shape explicitly at `v26/w6/harness/evidence.py:315-351`.
- `EvidenceWriter.write_json()` schema-validates before writing, creates only with `O_EXCL`, uses 0700 directories and 0600 files, scans secrets, canonicalizes JSON, and poisons itself on any exception (`v26/w6/harness/evidence.py:183-234`). Thus no partial C00 file exists.
- The preserved red run contains exactly 36 schema-valid ABI/XP records: 28 directional ABI records plus 8 XP records, collectively 33 pass and 3 static reference-only NA. It has no corpus records, no `W6-SEM-01.json`, no `summary.json`, no `harness-log.json`, and no handoff. It must remain byte-for-byte untouched.

### Oracle and corpus semantics

- The independent oracle is stdlib-only and does not execute harness/body artifacts (`v26/w6/oracle/oracle.py:1-9`). `evaluate_bytes()` returns `err` for empty input, `trap` over the 16 MiB trap limit, and exact ok bytes otherwise (`v26/w6/oracle/oracle.py:60-99`).
- C00 is empty input → `err("empty input")`; registry lines `v26/w6/registry.json:1505-1518` freeze it. The oracle serializes err as `error_string` plus `error_sha256` (`v26/w6/oracle/oracle.py:132-139`). Comparator logic already compares `sha256(error_string)` to `call.error_sha256` (`v26/w6/harness/comparator.py:152-156`).
- C01 demonstrates per-language ok digests: c17 `d83ec79b…608f` and cpp20 `7498b507…717` at `v26/w6/registry.json:1520-1545`. Corpus comparison requirements are frozen at `v26/w6/registry.json:2007-2012`.
- C17 is deliberate trap, not err: `trap_variant="unreachable"`, `canonical_realloc_entered=true`, `step_entered=false`, and `must_not_be_classified_as="err"` at `v26/w6/registry.json:1988-2005`. Oracle trap semantics are at `v26/w6/oracle/oracle.py:71-79` and serialization at `:140-147`.
- `compare_exact()` in the independent oracle returns `not-run` for err/trap because it is only an ok-byte comparator (`v26/w6/oracle/oracle.py:154-180`); it must not be reused as the evidence comparison function for non-ok kinds.
- Semantic-negative `W6-SEM-01` uses C04 c17 correct oracle digest `3308b1de…1183` (`v26/w6/registry.json:2684-2704`). `v26/w6/run_checks.py:261` currently hardcodes `comparison="mismatch"`, truthful only on the desired green path.

### Inventory, contracts, and accounting

- Registry exact inventory is 61 comparator cells (`v26/w6/run_checks.py:211-217` asserts count; `v26/w6/harness/comparator.py:485-494` enforces exact emitted IDs; state validation is enforced through registry requiredness in summary analysis).
- Intended evidence inventory is frozen at 75 per-case records: 28 ABI directional + 8 XP + 38 corpus per-frontend + 1 semantic-negative. Corpus evidence has 38 files but only 19 aggregate registry cells; both frontend records embed the same aggregate cell.
- `case_states` should contain 56 keys: 28 ABI + 8 XP + 19 corpus aggregate IDs + `W6-SEM-01`. `evidence_sha256` should contain 75 keys. They intentionally differ.
- The five control/global cells without standalone per-case host-result evidence are `W6-CTL-SAME-LANG`, `W6-CTL-WAT`, `same_engine_primary`, `runtime_config_exact_match`, and `fuel_calibration` (`v26/w6/registry.json:1388-1471`; comparator implementations at `v26/w6/harness/comparator.py:275-328,431-439`).
- Summary schema requires `result`, `case_states`, `cell_counts`, missing lists, `evidence_sha256`, `run_lineage`, `red_cases`, and `authorization_boundary` (`v26/w6/schemas/summary.schema.json:1-78`) but uses generic objects for case/evidence accounting.
- Handoff schema has `additionalProperties:false`, exactly 12 keys, `gate_result` constant `pass_green_spike_only`, and is valid only after green (`v26/w6/schemas/handoff.schema.json:1-89`; `v26/w6/harness/evidence.py:427-459`). Registry handoff contract says writer is `v26/w6/run_checks.py` only and written only after green (`v26/w6/registry.json:2114-2157`).
- Evidence contract requires append-only O_EXCL writes, no overwrite, secret scan, absolute-path scrubbing, no DB connection static fact, and run-id format (`v26/w6/registry.json:2094-2113`).

### Validation seam gaps

- Lane D writer tests hand-construct an ABI-shaped null oracle attached to XP07 (`v26/w6/harness/self_test.py:327-336`); they validate writer mechanics, not production corpus serialization. Main Lane D flow invokes writer/summary/handoff validation at `v26/w6/harness/self_test.py:555-561`.
- Production narrow ABI/corpus layers execute the matrix and inspect comparator cell states (`v26/w6/run_checks.py:334-341`); integrate invokes only `dry_integration()` (`v26/w6/run_checks.py:342-344`).
- `dry_integration()` validates identities, registry, runtime manifest, and an intentionally empty fail-closed summary, but no production-shaped evidence and no realistic handoff inputs (`v26/w6/run_checks.py:351-372`); fragments for fixture/evaluate validation are dead behind `if False` at `:360-367`.
- Latest narrow artifacts are explicitly non-authoritative and did not construct corpus evidence. They can inform repair but cannot count as prior matrix green.

### Lane ownership and scope boundaries

Original W6 lane exclusivity (`docs/plans/v26-w6-multilang-body-plan-2026-12-06.md:461-473`; mirrored in `v26/w6/registry.json:2258-2367`):

- Lane A owns `v26/w6/bodies/**`, `v26/w6/build/**`, `v26/w6/artifacts/positive/**`, `v26/w6/fixtures/build-manifest.json`.
- Lane B owns `v26/w6/host/**`.
- Lane C owns `v26/w6/oracle/**`, `v26/w6/corpus/**`, `v26/w6/abi_negatives/**`.
- Lane D owns `v26/w6/harness/**`, `v26/w6/fixtures/identities.json`, `v26/w6/fixtures/manifest.json`.
- Coordinator owns `v26/w6/run_checks.py`, `v26/w6/README.md`, `v26/w6/evidence/**`, `v26/w6/handoff/**`, `docs/reviews/v26-w6-*.md`, and git add/commit.

Hard prohibitions include no changes to `v26/contracts/**`, `v26/designs/**`, `v26/w2/**`, `v26/w3/**`, `v26/w4/**`, `v26/w5/**`, `v26/z*/**`, or `v26/spikes/**`; no network/provider/tool installation; no DuckDB/W7; no `--allow-undefined`; no WAT as positive language; no automatic full-gate rerun (`v26/w6/registry.json:2158-2165`; original plan `docs/plans/v26-w6-multilang-body-plan-2026-12-06.md:28-36`).

Original gate/closeout discipline (`docs/plans/v26-w6-multilang-body-plan-2026-12-06.md:477-526`):

- Narrow layers are non-authoritative and must not write summary/handoff or print `RESULT PASS`.
- The authoritative gate is a single fresh serial run after narrow layers pass; red stops without closeout/handoff/commit/push.
- Green closeout updates README, conformance matrix, deviation ledger, writes run-scoped handoff, then path-audited add/commit/push only if the owner authorization chain remains valid.

### Oracle adjudication already obtained for this repair plan

Oracle export `prompt-exports/oracle-chat-2026-12-07-004137-new-chat-37cdd9-ddbe.md` rules:

1. Preserve `w6-evidence-v1`; no schema revision. Add typed fields under the existing additional-properties behavior rather than overloading null/not-run.
2. C00 uses `kind="err"`, `comparison_basis="error_string_utf8_sha256"`, typed `error_string="empty input"` and `error_string_sha256=sha256_utf8(error_string)`, with `expected_sha256` identical to `error_string_sha256`. For a present `guest_err`, `observed_sha256` is a valid `call.error_sha256` or null; for any other present call kind it is null. `exact` only for `call.kind="guest_err"` plus exact digest, `mismatch` for any present contradictory observation, `not-run` only for absent host result.
3. C17 uses `kind="trap"`, `comparison_basis="trap_fact_sha256"`, canonical expected facts `{"call_kind":"trap","canonical_realloc_entered":true,"step_entered":false,"trap_variant":"unreachable"}`, canonical observed facts from that frontend call, and sha256 of canonical JSON facts in digest slots. Present contradictory observations are `mismatch` with real observed digests, never null/not-run; absent host result is the only `not-run`.
4. Corpus ok uses per-frontend `expected.markers[lang].output_sha256` and that frontend `call.output_sha256`, with length checks and typed basis. Neither record may embed aggregate `cell["observed"]` as its oracle source.
5. `W6-SEM-01` derives exact/mismatch/not-run from actual output; `expected_comparison="mismatch"` records inverted control polarity. Remove hardcoded `"mismatch"`.
6. ABI/XP null/not-run oracle shape remains unchanged and corpus typed fields are forbidden there.
7. Control/global accounting uses documented summary/log reconciliation, not extra standalone evidence records, because the 75-record inventory is frozen. Require exact 61/56/75 reconciliation and explicit `control_global_cell_states` in summary plus 61-cell comparator states in harness log.
8. Crash-time summary/harness-error hardening is out of scope for the smallest repair. Any coordinator crash is incomplete red evidence: no handoff, no closeout, no commit, no overwrite; new owner authorization and fresh run id are required.

## Decision status

No material semantic question remains open. The representation ruling quoted in the Background is binding. In particular, the exact comparison-basis strings are `error_string_utf8_sha256` for C00 and `trap_fact_sha256` for C17; ABI/XP oracle records remain the existing four-key null shape with `comparison="not-run"`; comparator cell state `not-applicable` is a separate vocabulary and must never be copied into evidence oracle comparison.

## Implementation specification

## Current state and root cause

`map_evidence` (`v26/w6/run_checks.py:220-266`) is the production evidence mapper. It does not execute or compare the matrix; `execute_matrix` (`v26/w6/run_checks.py:211-217`) first runs the matrix and evaluates cells through `evaluate_matrix` (`v26/w6/harness/comparator.py:442-494`). `map_evidence` consumes those cells, constructs payloads through `build_case_evidence` (`v26/w6/harness/evidence.py:268-312`), and writes them through `EvidenceWriter.write_json` (`v26/w6/harness/evidence.py:202-233`).

ABI and XP already use the valid four-key oracle shape `{case_id:null, expected_sha256:null, observed_sha256:null, comparison:"not-run"}`: actual host-backed records pass `oracle=None`, which `build_case_evidence` converts to that object (`v26/w6/harness/evidence.py:291`), and reference-only records use the same shape through `build_reference_only_evidence` (`v26/w6/harness/evidence.py:315-351`). That shape must not gain `kind` or `comparison_basis`.

The corpus loop (`v26/w6/run_checks.py:249-258`) writes `{cell_id}-c17.json` and `{cell_id}-cpp20.json`, but constructs one aggregate oracle at `v26/w6/run_checks.py:253` as `{"case_id", "expected", "observed", "comparison": cell["state"]}` and reuses it for both frontends. This is the proven defect: comparator cell state vocabulary is `pass|fail|missing|not-applicable`, while evidence oracle comparison vocabulary is exactly `exact|mismatch|not-run` (`v26/w6/schemas/evidence-case.schema.json:125-140`); the object also omits required `expected_sha256` and `observed_sha256` keys. Neither `cell["state"]` nor `cell["comparison"]` may be copied by the repair.

`corpus_cell` (`v26/w6/harness/comparator.py:134-174`) already contains per-frontend semantic inputs: ok digest/length, err error-string digest, and trap variant/realloc/step-entry facts. `aggregate_corpus_cell` (`v26/w6/harness/comparator.py:225-247`) intentionally folds those into one registry cell whose observations are nested under `observed.frontends`. That aggregate cell is valid comparator trace and must remain embedded in evidence, but it is not a faithful per-frontend oracle source.

The semantic record (`v26/w6/run_checks.py:259-264`) reads host entry `W6-SEM-01-C04`, writes evidence key `W6-SEM-01`, and currently hardcodes `comparison:"mismatch"`. `semantic_negative_cell` (`v26/w6/harness/comparator.py:261-275`) has inverted control polarity: an exact correct-C04 output is comparator `fail`; a different comparable ok output is comparator `pass`; absent/non-comparable execution is `missing` or `fail`. Evidence comparison must therefore be derived independently rather than copied from either the hardcoded value or the cell state.

`build_case_evidence` passes the host-result `call` object through unchanged (`v26/w6/harness/evidence.py:268-312`); it does not drop `output_len`. `build_summary` (`v26/w6/harness/evidence.py:353-425`) already derives missing/red state from the comparator-cell inventory but does not expose the five control/global cell states. The authoritative gate writes summary and harness log at `v26/w6/run_checks.py:300-316`; the log is already exclusive-create (`open("x")`) and 0600. Handoff is written only for summary result `pass_green_spike_only` at `v26/w6/run_checks.py:318-322` through the green-only builder at `v26/w6/harness/evidence.py:427-459`.

`dry_integration` (`v26/w6/run_checks.py:351-373`) currently validates the matrix job, identities, registry, runtime manifest, and an intentionally empty fail-closed summary, then calls `preflight`. It does not validate production-shaped evidence or a realistic green handoff. The dead `if False` fragments are at `v26/w6/run_checks.py:360-367`; lines 313-315 are live harness-log construction and must not be deleted.

`validate_with_schema` (`v26/w6/harness/evidence.py:176-181`) enforces the current schemas. The evidence oracle subschema requires the four keys and permits additional typed properties (`v26/w6/schemas/evidence-case.schema.json:125-140`). Summary permits additional properties (`v26/w6/schemas/summary.schema.json`). Handoff forbids them (`v26/w6/schemas/handoff.schema.json`). The registry evidence contract (`v26/w6/registry.json:2094-2113`) freezes the evidence/summary/log/handoff layout and does not allocate standalone case records to the five control/global cells.

The preserved red run `v26/w6/evidence/w6-20261206T152452Z-6251x342000` is the proof of this mapper failure. It is not an input to repair code and must not be rewritten.

## Frozen Oracle rulings

These rulings are normative for the implementer. They are not open questions.

1. Per-frontend `ok` oracles compare that frontend's `call.output_sha256` and `call.output_len` with that frontend's registry marker and the shared `expected.output_length_bytes`. `c17` and `cpp20` expected digests differ where the markers differ.
2. C00 uses `comparison_basis` `error_string_utf8_sha256`, typed `error_string`, and typed `error_string_sha256`; `expected_sha256` is identical to `error_string_sha256`. A present `guest_err` uses its valid `call.error_sha256` or null; every other present call kind stores null observed digest and is `mismatch`. No output digest is consulted.
3. C17 compares canonical trap facts, not an output digest. Expected facts are exactly `call_kind=trap`, `canonical_realloc_entered=true`, `step_entered=false`, `trap_variant=unreachable`. Observed facts use those four keys and JSON null for a missing value. Both fact objects are digested with `sha256(canonical_json_bytes(...))` via `harness.common.canonical_json_bytes`. `comparison` is `exact` only when the facts are equal and the digests are equal.
4. For corpus kinds, `comparison` is `exact` or `mismatch` when a host result exists, and `not-run` only when the host result is absent. Do not copy `cell["state"]` or any aggregate cell observation as the oracle comparison source.
5. Semantic comparison is derived. `expected_comparison` stays the constant `mismatch`. `comparison` is `exact` when a comparable `ok` output equals the C04 `c17` digest, `mismatch` when a comparable `ok` output differs, and `not-run` when no comparable `ok` output exists. A mutant that matches the correct digest must not be recorded as `mismatch`.
6. ABI and XP keep exactly the four-key null / `not-run` oracle. No `kind` and no `comparison_basis`.
7. The inventory stays 75 per-case records: 28 ABI + 8 XP + 38 corpus + 1 semantic-negative. Comparator cells stay 61. `case_states` stays 56. The five control/global ids are not case files. Reconcile them in summary and harness-log.
8. Preserve `w6-evidence-v1`. Additional typed oracle fields are allowed by the existing schema. No schema revision unless a narrow test proves a required key cannot be represented. This repair does not meet that bar.
9. Do not make crash-time summary/handoff hardening a prerequisite. Do not add overwrite, unlink, or truncate. A crashed new run remains incomplete and non-green.
10. Handoff remains green-only. Narrow proof runs before one new gate. The preserved red directory is immutable.

## Detailed design

### Ownership of the mapping

Put the pure mapping in Lane D's `v26/w6/harness/evidence.py`. `run_checks.map_evidence` calls it and must not inline a second oracle shape. `comparator.py` stays unchanged: cell state and evidence comparison are different results and are allowed to disagree.

`build_case_evidence` stays as it is and passes the host-result `call` object through unchanged. The oracle builder reads `output_len` directly from that host-result call before constructing the oracle. Do not edit the evidence `call` projection; that would be an unrelated schema-facing change.

No new module, no new schema file, and no import of `oracle.py` or `compare_exact`.

### Constants

Define these in `evidence.py` and import them from `run_checks.py` and `self_test.py`. Do not copy them.

- `CONTROL_GLOBAL_CELL_IDS`, in this order: `W6-CTL-SAME-LANG`, `W6-CTL-WAT`, `same_engine_primary`, `runtime_config_exact_match`, `fuel_calibration`.
- `COMPARATOR_CELL_COUNT = 61`, `CASE_STATE_COUNT = 56`, `EVIDENCE_RECORD_COUNT = 75`.
- `TRAP_COMPARISON_BASIS = "trap_fact_sha256"`.
- `TRAP_EXPECTED_FACTS` with exactly these keys and JSON types: `call_kind` string `trap`, `canonical_realloc_entered` boolean true, `step_entered` boolean false, `trap_variant` string `unreachable`.

### Builder signatures

All are synchronous and raise `HarnessError` on contract violations. None write files.

```python
def build_corpus_oracle(case: dict, lang: str, host_result: dict | None) -> dict
def build_semantic_oracle(correct_sha256: str, host_result: dict | None) -> dict
def reconcile_w6_accounting(
    cells: list[dict],
    case_states: dict[str, str],
    evidence_keys: dict[str, str] | list[str],
) -> dict

def build_evidence_plan(
    run_id: str,
    registry: dict,
    identities: dict[str, dict],
    entries: list[dict],
    cells: list[dict],
) -> dict
```

`case` is one `registry["corpus"]["cases"]` object. `lang` is `c17` or `cpp20`. `host_result is None` means absent. `{}` is present and empty. Do not treat those as the same.

`build_evidence_plan` is the single production mapping seam. It is pure and returns `{"records": [{"key": key, "filename": f"{key}.json", "evidence": payload}, ...], "case_states": {...}, "evidence_keys": [...]}` in write order. Keys are digest-map stems without `.json`. It performs all host-entry lookups and oracle/cell payload construction but never creates `EvidenceWriter`, never opens `v26/w6/evidence`, and never executes the matrix. `run_checks.map_evidence` may only reconcile that plan and write its records; it must not reconstruct oracles.

`build_corpus_oracle` dispatches on `case["expected"]["kind"]`:

- `ok` returns `case_id`, `kind="ok"`, `comparison_basis="output_sha256"`, `expected_sha256`, `observed_sha256`, `expected_length_bytes`, `observed_length_bytes`, `comparison`.
- `err` returns `case_id`, `kind="err"`, `comparison_basis="error_string_utf8_sha256"`, `error_string`, `error_string_sha256`, `expected_sha256`, `observed_sha256`, `comparison`. It has no output-digest field and no length fields.
- `trap` returns `case_id`, `kind="trap"`, `comparison_basis=TRAP_COMPARISON_BASIS`, `expected_sha256`, `observed_sha256`, `expected_facts`, `observed_facts`, `comparison`.
- Any other kind, or a `lang` outside `{c17, cpp20}`, raises `HarnessError`.

`build_semantic_oracle` returns `case_id="C04"`, `kind="ok"`, `comparison_basis="output_sha256"`, `expected_comparison="mismatch"`, `expected_sha256`, `observed_sha256`, `comparison`. It does not include length fields. `expected_comparison` is the polarity constant and is never overwritten with the derived result.

Private helpers, also in `evidence.py`:

```python
def _nullable_sha256(value, field: str) -> str | None
def _sha256_utf8(text: str) -> str
def _fact_digest(facts: dict) -> str
```

`_nullable_sha256` accepts only `None` or a lowercase 64-hex string. Anything else, including uppercase hex, raises. `_sha256_utf8` is `hashlib.sha256(text.encode("utf-8")).hexdigest()`, the same operation as `comparator.py:152`. `_fact_digest` is exactly `canonical_sha256(facts)` from `v26/w6/harness/common.py:38-56`, which is `sha256_bytes(canonical_json_bytes(facts))`. Tests recompute through the same composition. Do not freeze a literal hex digest.

Length values must be `int` and must not be `bool`. A present non-int length raises. A missing length is null. A negative int is a real observation and compares unequal.

### Per-kind comparison

Host call lookup is `(host_result.get("call") or {})` when `host_result` is a dict.

`ok`:

- Expected digest is `case["expected"]["markers"][lang]["output_sha256"]`. Expected length is `case["expected"]["output_length_bytes"]`.
- Absent host: `observed_sha256` null, `observed_length_bytes` null, `comparison` `not-run`. Expected digest and expected length stay.
- Present host: `observed_sha256` is `call.output_sha256` or null. `observed_length_bytes` is `call.output_len` when that key is present and not null, else null.
- `exact` only when `call.kind=="ok"`, both digests are equal 64-hex strings, and both lengths are equal ints.
- Otherwise `mismatch`. A non-`ok` kind is `mismatch` even if an output digest happens to match. Do not substitute `error_sha256`.

`err`:

- Expected digest is `_sha256_utf8(case["expected"]["error_string"])`. Missing `error_string` raises.
- Absent host: observed null, `not-run`, expected digest retained.
- Present host with `call.kind=="guest_err"`: a missing or null `error_sha256` stores null and is `mismatch`; a present lowercase 64-hex `error_sha256` stores that value; a present non-lowercase-64-hex value raises `HarnessError` before write rather than being coerced to null.
- Present host with any other `call.kind`: observed is null even if an error digest field is present.
- `exact` only when `call.kind=="guest_err"` and observed equals expected.
- Otherwise `mismatch`, including `guest_err` with a null or different digest and every non-`guest_err` present call.

`trap`:

- `expected_facts` is a new dict copied from `TRAP_EXPECTED_FACTS`. `expected_sha256` is `_fact_digest(expected_facts)`.
- Absent host: `observed_facts` null, `observed_sha256` null, `comparison` `not-run`. Expected facts and expected digest stay.
- Present host: start from a null template and map fields explicitly as `call_kind=call.kind`, `canonical_realloc_entered=call.canonical_realloc_entered`, `step_entered=call.step_entered`, and `trap_variant=call.trap_variant`. `observed_facts` always has exactly those four keys. Missing source values become JSON null. Present `false` stays `false`. `observed_sha256` is the digest of that object, never null merely because a field is null.
- `exact` only when `observed_facts == expected_facts` and `observed_sha256 == expected_sha256`.
- Otherwise `mismatch`. A wrong or null `trap_variant` is `mismatch` even when the two booleans match.

Semantic:

- Comparable means host result is a dict, `call.kind=="ok"`, and `call.output_sha256` is a 64-hex string.
- Not comparable, including `host_result is None`, empty call, `not_called`, `trap`, `guest_err`, or missing digest: `observed_sha256` null and `comparison` `not-run`. Ignore a non-`ok` output digest; do not store it in the ok slot.
- Comparable and equal to `correct_sha256`: `exact`.
- Comparable and different: `mismatch`.
- Invalid `correct_sha256` raises before comparison.

ABI/XP oracle remains exactly:

```python
{"case_id": None, "expected_sha256": None, "observed_sha256": None, "comparison": "not-run"}
```

Build that with one helper, `abi_xp_oracle() -> dict`, so the two call sites cannot drift. Tests assert the key set equals those four names.

### What the cell is still allowed to contain

Both corpus files continue to embed a deepcopy of the same aggregate cell in `cells`. That cell is comparator trace: its actual shape is `state`, `expected`, nested `observed.frontends`, and `reason`; it has no authoritative top-level oracle digest or evidence comparison. Tests inject a top-level aggregate observed digest only to prove the mapper does not copy aggregate data: `oracle["observed_sha256"]` must come from the frontend call even when that injected aggregate value differs. Do not delete or recompute actual cell fields in this repair.

### Accounting

`reconcile_w6_accounting` raises `HarnessError` with the first broken rule's ids. On success it returns:

```python
{
    "comparator_cells": 61,
    "case_state_keys": 56,
    "per_case_evidence_records": 75,
    "control_global_without_evidence": list(CONTROL_GLOBAL_CELL_IDS),
    "control_global_cell_states": {id: state, ...},  # exactly the five
    "comparator_cell_states": {id: state, ...},      # all 61
}
```

Rules, in order:

1. `cells` has 61 unique ids. The id set equals the registry cell set already enforced by `execute_matrix` / matrix builders: 28 ABI direction ids, 8 XP ids, 19 corpus cell ids, `W6-SEM-01`, and the five control ids. Derive the names from the registry and matrix builders. Hardcode only the five control ids and the three counts.
2. Every cell `state` is in `pass|fail|missing|not-applicable`.
3. `case_states` keys are exactly the 61 ids minus the five control ids (56). Each value equals that cell's `state`.
4. Evidence keys are exactly: each ABI id, each XP id, `W6-SEM-01`, and for each corpus cell id both `{cell_id}-c17` and `{cell_id}-cpp20`. That is 75. The bare corpus cell id is not an evidence key. None of the five control ids is an evidence key or a `case_states` key.
5. If `evidence_keys` is a dict, every value is lowercase 64-hex. A list is used only by dry inventory checks before digests exist; production passes the digest dict.
6. Counts on the returned object are the constants above. `sum` of summary `cell_counts` for the four legal states is 61, with no extra count keys. `not-applicable` may be non-zero on an otherwise green gate. That existing green rule stays.

`build_summary` computes `control_global_cell_states` from `cells` with the same five-key object when the exact 61-cell inventory is present. An incomplete inventory, including the existing empty dry-integration summary, must still return a schema-valid fail-closed summary rather than raise. Missing control ids inside an otherwise exact inventory are impossible by construction; `reconcile_w6_accounting` raises if any control id is absent from the 61-cell production inventory. `required_missing`, `unexpected_missing`, `preauthorized_missing`, `red_cases`, and `cell_counts` remain derived through the existing registry/measurement rules from the 61-comparator-cell evaluation, never from whether evidence files exist. Existing optional diagnostic fields may remain, but this repair does not add `missing_analysis` as a required key and no consumer may depend on it.

`map_evidence` returns `case_states`, `digests`, and `accounting`. `authoritative_gate` copies that object into the log and also records `facts["matrix"]["cell_count"] == 61`, `facts["comparator_cell_states"]` for all 61 cells, and the existing 56-key `facts["case_states"]`. It does not build a second accounting map. Tests assert summary `control_global_cell_states == accounting["control_global_cell_states"]` and that each corpus `case_states[cell_id]` equals the state embedded in both frontend records.

### Production write path

`map_evidence` becomes two phases.

1. `build_evidence_plan(run_id, registry, identities, entries, cells) -> dict` builds every payload in memory. It does not construct `EvidenceWriter` and does not touch `v26/w6/evidence`. `entries` is `result["entries"]` from the matrix; `identities` is the already-loaded fixture identity map.
2. `map_evidence` calls `reconcile_w6_accounting(cells, plan["case_states"], plan["evidence_keys"])` before constructing the writer. On failure, raise before any directory is created. After writing, call it again with the digest map so digest values as well as keys are checked.
3. Only then construct `EvidenceWriter(EVIDENCE_DIR / run_id)` and write in the current order: ABI, XP, corpus cases in registry order with `c17` then `cpp20`, then `W6-SEM-01`.
4. Summary and harness-log remain in `authoritative_gate`, after `map_evidence` returns. Handoff remains the existing `summary["result"]=="pass_green_spike_only"` branch.

Lookup rules inside the planner:

- Required ABI and XP entries use `by_case[case_id]`; a missing entry raises `HarnessError` before the writer exists. The three `reference-only-not-applicable` ABI cells do not require host entries and continue to use `build_reference_only_evidence` with the baseline WAT identity. Do not invent any additional ABI/XP `not-run` record.
- Corpus uses `by_case.get(f"W6-CORPUS-{case_id}-{lang}")`. `None` produces a `not-run` oracle when the builder is tested directly, but the planner still raises `HarnessError` before the writer if the production entry is missing. Reason: a schema-valid case record requires `frontend`, `identity`, and digest fields that an absent host result does not have. Fabricating them would falsely claim `execution_basis` `actual-host-result`.
- Semantic host lookup uses `by_case.get("W6-SEM-01-C04")` (the matrix entry that owns the call), while the evidence stem, `case_states` key, and embedded comparator cell remain `W6-SEM-01`. If the entry is absent, raise before the writer for the same schema reason. A present non-comparable entry is written; that is the production `not-run` semantic record.
- The C04 digest passed to `build_semantic_oracle` is registry corpus case `C04` `expected.markers.c17.output_sha256`. Cross-check it against the embedded semantic cell's `expected.correct_c17_oracle_output_sha256`, the same value `semantic_negative_cell` uses (`v26/w6/harness/comparator.py:477-482`). Drift raises `HarnessError` before the writer.

`build_case_evidence` is called only with a real host-result dict. Oracle objects are fresh per file. Deepcopy the aggregate cell into each record's `cells` embed so the two frontend payloads do not share mutable state; never copy that aggregate cell into `oracle`.

### Summary and harness-log

Log construction stays at `v26/w6/run_checks.py:300-316` and remains a canonical JSON artifact rather than an `EvidenceWriter` case record. It is already written with exclusive-create mode (`open("x")`) and 0600 permissions. Add `facts["accounting"]` as returned by reconcile, plus the 61-cell comparator-state map described above. Keep the existing fact keys. Do not add evidence-file names for the five control cells. Do not add a crash summary writer and do not redesign the log writer in this repair.

Handoff gains no fields. `additionalProperties: false` must keep rejecting a copied summary.

### Dry seam

`dry_integration` keeps the existing matrix-job/registry/identity/schema checks, the empty fail-closed summary check, and the existing `preflight()` call. It does not currently have a 75/56/61 production-evidence cardinality check; this repair adds one in memory. Delete the dead `if False` fragments (`v26/w6/run_checks.py:360-367`) instead of enabling them. Do not call `execute_matrix`, `map_evidence`, or `EvidenceWriter`.

After those existing checks, construct a synthetic full `entries` map in memory covering every required host-backed matrix entry. It must include ordinary ABI/XP entries, both corpus frontends for C01/C00/C17 (with the remaining corpus cases generated by the same template), and `W6-SEM-01-C04`; reference-only ABI cells use the existing reference-only path. Then call the production `build_evidence_plan` exactly as `map_evidence` will call it. Validate all 75 returned payloads with `validate_with_schema`; assert 75 unique keys, fresh oracle objects per frontend, distinct C01 c17/cpp20 expected marker digests, the C00 typed error fields and digest, the C17 canonical fact digest, derived SEM comparison, and exact ABI/XP null shape. Use synthetic schema-valid frontend/identity/stage/call fields and test hashes, never bytes or digests from the preserved run. Also run one mutation in which a required corpus frontend entry is absent and assert the planner raises before any directory could exist.

Build the corresponding 61-cell comparator fixture, call `reconcile_w6_accounting` on the planner output, call `build_summary`, and validate the summary. Assert `required_missing`, `unexpected_missing`, `preauthorized_missing`, and `cell_counts` are derived through the existing registry/measurement rules from the 61-comparator-cell evaluation, not from evidence-file presence. Call `build_handoff` on a synthetic `pass_green_spike_only` summary with real reference identities already loaded by preflight, validate it, and discard it. Assert `build_handoff` raises when the summary result is not `pass_green_spike_only`. Return `no_evidence_written: true` and do not change the existing dry-run output contract.

### Narrow tests and writer

Lane D extends `v26/w6/harness/self_test.py`. Tests call the pure oracle builders and also call `build_evidence_plan` on the synthetic full matrix-entry map—the same production planner `map_evidence` uses—without constructing `EvidenceWriter` or opening `v26/w6/evidence`. Scratch writes use `tempfile.TemporaryDirectory` and `EvidenceWriter(..., allow_coordinator_paths=False)`.

The existing writer poison test remains. Add the no-overwrite case described in the failure matrix.

## File-by-file impact and lane ownership

| File | Lane | Change |
| --- | --- | --- |
| `v26/w6/harness/evidence.py` | D, exclusive | Add constants, `_nullable_sha256`, `_sha256_utf8`, `_fact_digest`, `abi_xp_oracle`, `build_corpus_oracle`, `build_semantic_oracle`, `reconcile_w6_accounting`, and `build_evidence_plan`. `build_summary` adds `control_global_cell_states`. No change to `build_case_evidence`, `build_handoff`, or `EvidenceWriter`. |
| `v26/w6/harness/self_test.py` | D, exclusive | Add oracle, accounting, schema, and scratch-writer tests. Update the summary assertion so the new key is expected. Do not weaken existing poison coverage. |
| `v26/w6/run_checks.py` | Coordinator, exclusive | Replace inline oracles in `map_evidence` with the builders. Split plan/write. Return `accounting`. Add `facts["accounting"]` and `facts["comparator_cell_states"]`. Extend `dry_integration` and remove the dead block. |
| `v26/w6/schemas/**` and `v26/w6/registry.json` evidence/handoff/cell contracts | Coordinator-frozen interface, no edit | Frozen. Additional oracle fields already validate under the existing evidence schema; no contract document or schema file is added. |
| `v26/w6/harness/comparator.py` | D, no edit | No edit; comparator cell state remains separate from evidence oracle comparison. |
| `v26/w6/harness/matrix.py` | D, no edit | No edit. |
| `v26/w6/registry.json` | Coordinator-frozen interface, no edit | No edit. |
| `v26/w6/oracle/**`, `v26/w6/corpus/**`, `v26/w6/abi_negatives/**` | C, no edit | No edit. |
| `v26/w6/host/**` | B, no edit | No edit. |
| `v26/w6/bodies/**`, `v26/w6/build/**`, `v26/w6/artifacts/positive/**` | A, no edit | No edit. |

No file is edited by two lanes. Shared behavior moves to `evidence.py`; the coordinator only calls it.

Forbidden paths, including during green closeout: `v26/w5/**`, contracts, designs, W2–W4 trees, `z/**`, `spikes/**`, DuckDB files, provider/network/tool installs, and `v26/w6/evidence/w6-20261206T152452Z-6251x342000`.

## Evidence inventory and reconciliation

| Set | Count | Membership |
| --- | --- | --- |
| ABI evidence and `case_states` | 28 | Direction `cell_id`. File `{id}.json`. |
| XP evidence and `case_states` | 8 | Probe `cell_id`. File `{id}.json`. |
| Corpus `case_states` | 19 | Bare corpus `cell_id`, one state for both frontends. |
| Corpus evidence | 38 | `{cell_id}-c17` and `{cell_id}-cpp20` only. |
| Semantic evidence and `case_states` | 1 | `W6-SEM-01`. |
| Per-case evidence | 75 | 28+8+38+1. |
| `case_states` | 56 | 28+8+19+1. |
| Comparator cells | 61 | The 56 plus the five control/global ids. |

Join: for ABI, XP, and semantic, the evidence key, the `case_states` key, and the cell id are the same string. For corpus, `case_states[cell_id]` is the cell state and the two evidence keys are `{cell_id}-c17` and `{cell_id}-cpp20`; both files embed that same cell, and their oracles are independent. The five control ids appear in `cells`, `comparator_cell_states`, `control_global_cell_states`, and `accounting.control_global_without_evidence`. They appear nowhere in `case_states` or `evidence_sha256`.

`cell_counts` pass+fail+missing+not-applicable equals 61. Green remains `fail==0` and `missing==0`. Control `not-applicable` does not by itself make the gate red.

## Narrow validation and failure-injection matrix

Run these, and only these, before any repair gate. They must not create a directory under `v26/w6/evidence`.

```bash
uv run --frozen python -m v26.w6.harness.self_test
uv run --frozen python v26/w6/run_checks.py --layer integrate
uv run --frozen python v26/w6/run_checks.py --layer corpus
uv run --frozen python v26/w6/run_checks.py --layer abi
```

The self-test module is the Lane D scratch harness. `--layer integrate` is the coordinator dry seam and must return/record `no_evidence_written: true`. `--layer corpus` and `--layer abi` remain non-authoritative matrix layers: they execute the matrix but must not write summary, handoff, or authoritative evidence. Before and after the validation set, compare the preserved run's recursive file list and sha256 manifest; it must be byte-identical. Narrow layer logs under `v26/w6/narrow/` are allowed and are not authoritative evidence.

Each row is a required assertion. "Record" means `build_case_evidence` plus `validate_with_schema` against `v26/w6/schemas/evidence-case.schema.json`. "Oracle" means the builder return value.

| ID | Fixture | Assertion |
| --- | --- | --- |
| F01 | C01 `c17` and `cpp20`, distinct markers, distinct `call.output_sha256`, aggregate cell observed set to a third digest | Each oracle expected digest equals its marker. Each observed digest equals its own call, not `cell["observed"]["output_sha256"]`. Records validate. |
| F02 | C01 present, `kind=ok`, digest equal, `output_len` equal | `comparison=exact`, both lengths recorded. |
| F03 | C01 digest equal, length different | `mismatch`, both lengths recorded. |
| F04 | C01 length equal, digest different | `mismatch`. |
| F05 | C01 `kind` is `trap` or `guest_err` while `output_sha256` matches the marker | `mismatch`. Observed digest remains the call output digest. |
| F06 | C01 `host_result is None` | Oracle `not-run`, observed digest null, observed length null, expected digest and length retained. No case file is planned for write. |
| F07 | C01 `host_result={}` | `mismatch`, not `not-run`. |
| F08 | C00 both langs | `kind=err`, basis `error_string_utf8_sha256`, typed `error_string="empty input"`, `error_string_sha256` and `expected_sha256` both equal sha256 UTF-8 of registry `error_string`, no output or length keys. Record validates. |
| F09 | C00 `guest_err` and matching `error_sha256` | `exact`. |
| F10 | C00 `guest_err`, different or null `error_sha256` | `mismatch`; a present malformed/non-hex digest raises `HarnessError` before write rather than being coerced. |
| F11 | C00 `kind=ok` even if `error_sha256` matches | `mismatch`, and observed digest is null because the kind is not `guest_err`. |
| F12 | C00 `host_result is None` | `not-run`, observed null, expected digest retained. |
| F13 | C17 expected side | Facts are exactly the four frozen keys and values. Expected digest equals `_fact_digest` of those facts. Basis is the frozen string. |
| F14 | C17 call matches the expected facts | Facts equal, digests equal, `comparison=exact`. |
| F15 | C17 booleans match, `trap_variant` differs | `mismatch`. |
| F16 | C17 `trap_variant` absent | Observed facts contain JSON null. Observed digest is the digest of that object, not null. `mismatch`. |
| F17 | C17 `host_result is None` | `not-run`, `observed_facts` null, observed digest null, expected facts and digest retained. |
| F18 | C17 present call with all four fields missing | `mismatch`, observed digest is the all-null fact digest. |
| F19 | One ABI and one XP record | Oracle key set is exactly the four null/`not-run` keys. Record validates. Adding `kind` fails the test even though the schema would allow it. |
| F20 | SEM `ok` output equals C04 `c17` digest | Oracle `comparison=exact`, `expected_comparison` still `mismatch`, `semantic_negative_cell` state is `fail`. |
| F21 | SEM `ok` output differs | Oracle `mismatch`, cell state `pass`. |
| F22 | SEM present `not_called`, `trap`, or `ok` without `output_sha256` | Oracle `not-run`, observed null. Cell state `fail`. Record validates. |
| F23 | SEM `host_result is None` | Oracle `not-run`. `semantic_negative_cell` state `missing`. Planner raises before write. |
| F24 | Registry-derived ids | Reconcile returns 61/56/75. Bare corpus ids and the five control ids are absent from evidence keys. Control ids are absent from `case_states` and present in summary and accounting. |
| F25 | Drop one corpus frontend key or add one control id as an evidence key | `reconcile_w6_accounting` raises. No evidence directory is created. |
| F26 | `cell_counts` | The four known states sum to 61. An unknown state fails reconcile. |
| F27 | Scratch writer | Write one valid payload, then one schema-invalid payload. `ValidationError`, writer `poisoned`, first file bytes unchanged, second path absent, a later write raises. |
| F28 | Handoff | Synthetic `pass_green_spike_only` handoff validates. A handoff dict plus `control_global_cell_states` fails schema validation. `build_handoff` raises when the summary result is not `pass_green_spike_only`. |
| F29 | Summary | A summary containing `control_global_cell_states` validates. Required summary keys are unchanged; `required_missing`, `unexpected_missing`, `preauthorized_missing`, and `cell_counts` are derived from the 61-cell evaluation rather than evidence-file presence. |
| F30 | Dry integration / production planner seam | Calls `build_evidence_plan` on the synthetic full entry map exactly as production does, validates all 75 in-memory records, proves a missing required entry raises before writer construction, returns `no_evidence_written` true, and leaves `v26/w6/evidence` unchanged. |

F20 and F21 must call `semantic_negative_cell` so a future edit cannot make the evidence comparison a copy of the cell state. F01 must use a cell observed digest that matches neither frontend.

## Authoritative repair gate protocol

After F01–F30 and the full narrow validation set pass, one owner-approved gate is authorized.

1. Before starting, verify that `v26/w6/evidence/w6-20261206T152452Z-6251x342000` exists and record its recursive file list and digests in scratch output only; do not use those bytes as oracle inputs.
2. Run `uv run --frozen python v26/w6/run_checks.py` once with no `--layer` argument. The existing coordinator generates a fresh authoritative run id internally; do not add a run-id CLI feature in this repair.
3. Do not rerun the gate. Do not point any writer at the preserved id.
4. If the process raises, exits 1, or the summary result is not `pass_green_spike_only`: leave the new directory as-is, do not delete it, do not write handoff by hand, do not commit, and do not start a second gate under this plan.
5. If it exits 0 and the summary result is `pass_green_spike_only`, read the new run only and spot-check before commit:
   - 75 per-case `*.json` files plus `summary.json` and `harness-log.json` inside the new evidence run directory (77 files total: 75 case records + summary + log). The green handoff is the separate coordinator artifact `v26/w6/handoff/w6-to-w7.json`; it is not a case record inside the run directory.
   - No filename stem is a control id or a bare corpus cell id.
   - Summary `fail` and `missing` are 0. `control_global_cell_states` has exactly the five ids.
   - Log `accounting` matches the summary control map and the 75 evidence keys.
   - Handoff validates and has no control field.
   - Green-run spot checks use only mutually consistent green predicates: C01 c17/cpp20 are per-frontend marker exact and not copied from aggregate `cell["observed"]` (F01/F02); C00 is `guest_err` error-digest exact (F08/F09); C17 trap facts and canonical digest are exact (F13/F14); ABI/XP retain the four-key null oracle (F19); SEM has `expected_comparison="mismatch"`, derived `comparison="mismatch"`, and comparator cell `pass` (F21). F20 and F22 remain narrow failure-injection cases and must not be demanded of one green SEM record.
6. A green cell count with a failed spot check is not closeout. Stop. Do not commit and do not launch another gate under this plan.

## Red and no-overwrite policy

- Do not open the preserved run for write, rename, delete, or format.
- Do not use it as a test fixture or as an expected-digest source.
- `EvidenceWriter` remains `os.open(..., O_CREAT|O_EXCL|O_WRONLY)`. Do not add a force flag, unlink, or truncate.
- Tests use `TemporaryDirectory` and `allow_coordinator_paths=False`.
- A failed new gate is retained. Incomplete evidence plus no handoff is the degraded state. Recovery is a later plan with a new run id, not a rerun of this one.
- The recursive file list and sha256 manifest of the preserved path recorded before validation must be byte-identical after the narrow validation set and after the gate. This integrity digest is used only for preservation auditing, never as an oracle/test fixture input.

## Green-only closeout, commit, and push

Closeout runs only after the spot checks pass.

- Update `v26/w6/README.md` with the new run id, green result, and the 75/56/61 reconciliation.
- Create or update exactly `docs/reviews/v26-w6-conformance-matrix-2026-12-06.md` with the W6-01/W6-02 × case × cell four-state mapping, and exactly `docs/reviews/v26-w6-deviation-ledger-2026-12-06.md` with the frozen gaps required by the original W6 plan. These are coordinator-owned closeout documents and are written only after green.
- Include the green-only run-scoped handoff `v26/w6/handoff/w6-to-w7.json` that the authoritative gate has already exclusively created. Closeout must revalidate its authoritative `run_id`, schema validity, and absence of control/global fields, then commit it; it must not write that path a second time because `EvidenceWriter` is `O_EXCL`. Red and incomplete-crash outcomes have no handoff.
- Do not retitle `w6-evidence-v1`, do not edit schemas, and do not edit this plan file.
- Do not commit scratch directories, `__pycache__`, DuckDB, toolchains, or provider caches.

Path audit before commit:

- `git status --short` contains only `v26/w6/harness/evidence.py`, `v26/w6/harness/self_test.py`, `v26/w6/run_checks.py`, `v26/w6/README.md`, `docs/reviews/v26-w6-conformance-matrix-2026-12-06.md`, `docs/reviews/v26-w6-deviation-ledger-2026-12-06.md`, the new green evidence directory, and the green handoff artifact. If the pre-repair W6 baseline is still untracked or otherwise unauditable, stop and report rather than sweeping it into this repair commit.
- The preserved red path digest manifest is unchanged.
- If the new evidence directory or handoff artifact is ignored, stop and report. Do not `-f` add unrelated ignored files. Adding them is allowed only when their paths are within the coordinator-owned evidence/handoff locations authorized by the original W6 plan and contain no secrets.

On a clean audit: one non-amend commit whose message states the oracle-mapping repair and the green run id, then a non-force push of the current branch. If the audit fails, do not commit and do not push.

## Errors and edge cases

| Condition | Behavior |
| --- | --- |
| Unknown corpus `kind` or `lang` | `HarnessError` in the builder. No write. |
| Present digest field not lowercase 64-hex, or `bool` used as a length | `HarnessError` before write. No coercion; missing/null observed digest remains representable only where the per-kind rule allows it. |
| `ok` length missing on a present host | Observed length null, `mismatch`. |
| `ok` length negative | `mismatch` if it differs, which it will against the registry length. |
| Present host, empty `call` | Corpus `mismatch`. Semantic `not-run`. |
| Absent host | Builder returns `not-run`. Planner raises before `EvidenceWriter` because the case schema cannot represent a hostless record. |
| Missing ABI/XP entry | `HarnessError` before the writer. |
| C04 registry marker differs from semantic cell expected digest | `HarnessError` before the writer. |
| Reconcile count or join failure | `HarnessError` before the writer. |
| Schema failure on a later file | Writer poisons. Earlier files remain. No summary, no handoff, no retry. |
| Summary or handoff schema failure after case files | Same poison path. Run is incomplete and non-green. |
| Non-green cells | Summary is written by the existing gate path, handoff is not, process exits 1. |
| Control cell `not-applicable` while fail and missing are 0 | Green. The five states are visible on the summary. |
| Same run id launched twice | First evidence `O_EXCL` fails. Do not catch it and do not overwrite the log as a repair behavior. |
| Canonical JSON key order | Digests use `canonical_json_bytes` output, not source order. Tests compare digests by recomputation, not by a stored hex. |

Interrupted narrow tests must leave no `TemporaryDirectory` and no new evidence path. Interrupted gate leaves whatever `O_EXCL` files were completed and no handoff if summary never validated.

## Tradeoffs and risks

The mapper is split into a pure planner plus the existing writer instead of writing each file immediately. That is the smallest way to fail a bad inventory before creating another partial run. It does not add crash recovery.

`not-run` for an absent corpus host is a builder result, not a case file. Writing a file would require fake frontend and identity digests or a schema change. Oracle forbade the schema change unless representation was impossible; the `not-run` oracle object itself fits the current oracle schema. Production `not-run` semantic records exist only when a real host result is present but not comparable.

Comparator code is untouched so cell pass/fail semantics, including "exact mutant output fails the semantic cell," stay stable. The risk is a reader treating `cells[0].state` or nested aggregate observations as the oracle. Tests F01 and F20 forbid that.

`build_summary`'s new field changes the summary canonical digest. Tests that snapshot the whole summary must expect the key. Handoff digests change only because the summary digest input changes; the handoff shape does not.

`dry_integration` still calls live `preflight` (pinned clang/clang++/wasm-ld/wasm-tools and related local tool facts). That is existing behavior, not a new network or install step. Dry evidence records are synthetic and in memory.

`harness-log.json` already uses exclusive-create mode. Do not expand this repair into writer hardening or crash recovery beyond preserving that behavior.

Implementation facts already verified for this plan:

- `harness/common.py:38-56` defines `canonical_json_bytes`, `sha256_bytes`, and `canonical_sha256` as the exact composition required above.
- Registry corpus cases expose `expected.kind`, `expected.markers[lang].output_sha256`, `expected.output_length_bytes`, and `expected.error_string`.
- Host-result calls expose `output_len` for `ok` executions. The evidence `call` projection does not need to.

## Implementation order

1. Add the `evidence.py` constants and pure digest/null helpers, with no caller changes.
2. Add `build_corpus_oracle`, `build_semantic_oracle`, and `abi_xp_oracle`.
3. Add `reconcile_w6_accounting` and the summary `control_global_cell_states` field; update Lane D summary expectations in the same change.
4. Add pure `build_evidence_plan` in `evidence.py`. It is still unused by production at this point.
5. Add Lane D self-test coverage F01–F29 plus a direct synthetic-full-entry `build_evidence_plan` test. Run `uv run --frozen python -m v26.w6.harness.self_test` only. Do not start the gate.
6. Switch coordinator `map_evidence` to call the already-tested planner, write only after reconcile, return `accounting`, and log the 61-cell accounting facts. The coordinator must not grow a second oracle shape.
7. Extend `dry_integration` for F30 and delete the dead fragments. Run the full narrow validation set. Confirm the preserved path digest manifest is unchanged.
8. Stop for owner approval. Then the single gate protocol. Spot-check. Closeout, path audit, commit, and push only on success.

Steps 2–4 can land together in Lane D. Step 6 must not land before step 5 is green. Step 8 is not part of implementation coding.

## Execution index

| Work item | Goal | Done when | Key files | Dependencies | Size |
| --- | --- | --- | --- | --- | --- |
| W1 Pure digest and null helpers | One UTF-8 and one canonical-fact digest path | Helpers reject bad hex and `bool` lengths; trap digest recomputes through `canonical_json_bytes` | `evidence.py` | None | S |
| W2 Corpus and semantic builders | Per-kind, per-frontend oracles | F01–F18 and F20–F23 pass against the builders | `evidence.py`, `self_test.py` | W1 | M |
| W3 ABI/XP oracle helper | Freeze the four-key null shape | F19 passes and the production planner uses the helper for both ABI and XP | `evidence.py`, `self_test.py` | W1 | S |
| W4 Accounting and summary field | 75/56/61 join, five controls named | F24–F26 and F29 pass; summary schema still validates | `evidence.py`, `self_test.py` | W2 | M |
| W5 Planner and coordinator wiring | Production seam uses the builders and writes only after reconcile | `map_evidence` has no inline corpus/semantic oracle; missing entry raises before `EvidenceWriter` | `evidence.py`, `run_checks.py` | W2–W4 | M |
| W6 Dry production-shaped validation | Dry seam schema-validates production-planner output without a run directory | F30 passes; the integrate facts still record `no_evidence_written: true` | `run_checks.py`, `evidence.py` | W5 | S |
| W7 Scratch writer no-overwrite | Poison does not rewrite a good sibling | F27 passes in a temp directory | `self_test.py` | Existing writer | S |
| W8 Handoff negative | Control state cannot leak into handoff | F28 passes | `self_test.py` | W4 | S |
| W9 Narrow validation set | Lane D scratch tests, integrate dry seam, and non-authoritative corpus/abi matrix layers agree | All four validation commands exit 0 and the preserved path is unmodified | `v26/w6/narrow/` logs only; no authoritative evidence | W5–W8 | S |
| W10 One repair gate and closeout | Green evidence or a retained red failure | Protocol above, including path-audited commit/push only after spot checks | New evidence dir, handoff artifact, `v26/w6/README.md`, two `docs/reviews` closeout docs | W9 and owner approval | M |

## Acceptance criteria

- Corpus `ok` evidence stores that frontend's marker, that frontend's `call.output_sha256`, both lengths, and a comparison computed from those values.
- C00 evidence stores typed `error_string`/`error_string_sha256`, `expected_sha256` identical to that error digest, and a valid `call.error_sha256` only for present `guest_err`; non-`guest_err` present calls store null observed digest, and no output digest is ever used.
- C17 evidence stores the frozen expected facts, observed facts with nulls for missing call fields, and digests of both objects. `exact` requires fact equality and digest equality.
- Semantic `expected_comparison` stays `mismatch`, while `comparison` is `exact`, `mismatch`, or `not-run` from the observation. An exact mutant is `exact` on the oracle and `fail` on the cell.
- ABI and XP oracles are exactly the four-key null shape with `comparison="not-run"`.
- A completed green run has 75 case records, 56 `case_states`, 61 cells, summary, harness-log, and handoff; a completed red evaluation may have 75 case records plus summary/log but no handoff; a crashed incomplete run retains only the exclusive-create files already written and is not completed evidence.
- `w6-evidence-v1` and all three schema files are byte-unchanged.
- `comparator.py`, registry, matrix, oracle, ABI, host, and toolchain files are unchanged.
- The preserved red run has no diff.
- Narrow validation set passed with no new evidence directory.
- At most one new gate run exists for this plan. Handoff exists only if that run is green.
- Commit and push happened only after the green spot checks and the path audit.

## Bounded design critique and fidelity record

Bounded critique export `prompt-exports/oracle-review-2026-12-07-012454-new-chat-39c6b6-d3cd.md` reviewed the generated draft against the binding W6 ruling, investigation, and schemas; final independent Reviews `prompt-exports/oracle-review-2026-12-07-014253-new-chat-97fb85-c494.md` and `prompt-exports/oracle-review-2026-12-07-015223-new-chat-14c15d-1f01.md` then checked the corrected candidate against actual source. All eleven actionable findings were verified before application and are incorporated: C00 typed error fields and non-`guest_err` null observed digest; `pass_green_spike_only` rather than a literal `green` token; the proven `cell["state"]` root cause; explicit trap-call field mapping; scratch validation through the production `build_evidence_plan` seam; the distinct `W6-SEM-01-C04` host-entry key; 61-cell missing/count/log joins; split completed-green/completed-red/incomplete-crash acceptance; corrected lane ownership; corrected oracle/summary schema citations; and deepcopied aggregate-cell embeds without using them as oracle sources.

Independent fidelity correction during final review additionally rejected generated-baseline artifacts that contradicted repository evidence: invented `--gate`/`--narrow`/`--dry-run` CLI flags, the claim that `harness-log.json` lacked exclusive-create protection, a citation to a nonexistent evidence-contract document, incorrect preflight tool names, conditional rather than required closeout review documents, and an implementation order that tested the planner before introducing it. The final command surface is the frozen W6 interface: four non-authoritative validation commands, then one no-argument authoritative coordinator invocation after owner approval.

The final Review corrections are also incorporated: green spot-checks no longer demand mutually exclusive SEM outcomes; the empty dry summary remains fail-closed; malformed present digests raise rather than coerce to null; current-state file/line claims were rewritten from actual source; aggregate-cell shape is described accurately; and closeout revalidates rather than rewrites the exclusively created handoff.

Final fidelity checks performed for this document: all referenced repository paths exist; cited line ranges are in range; key citations were spot-checked against the referenced symbols; no implementation file, schema, registry, corpus, oracle, or evidence file was edited; no gate or test was run; and the preserved red evidence directory was not modified. Both generated/external exports named in the provenance guard remain rejected.

## References

- Corpus oracle bug: `v26/w6/run_checks.py:249-258`, especially the aggregate oracle construction at `:253` and reuse at `:255`.
- Hardcoded semantic comparison: `v26/w6/run_checks.py:259-264`; semantic matrix entry id `W6-SEM-01-C04` at `v26/w6/harness/matrix.py:190,223`.
- Summary derivation and writer contracts: `v26/w6/harness/evidence.py:176-234`, `:268-313`, `:353-425`, `:427-459`.
- Summary/log/handoff integration: `v26/w6/run_checks.py:288-323`.
- Dry seam and dead fragments: `v26/w6/run_checks.py:351-373`.
- Aggregate corpus cell and C00 local hash: `v26/w6/harness/comparator.py:134-174`, `:225-247`.
- Semantic cell polarity and correct digest source: `v26/w6/harness/comparator.py:261-275`, `:477-482`.
- Canonical digest helpers: `v26/w6/harness/common.py:38-56`.
- Oracle comparison enum and required keys: `v26/w6/schemas/evidence-case.schema.json:125-140`.
- Summary required keys including `authorization_boundary`: `v26/w6/schemas/summary.schema.json:55-78`.
- Closed handoff object and `pass_green_spike_only`: `v26/w6/schemas/handoff.schema.json:1-89`.
- Evidence contract and run/artifact layout: `v26/w6/registry.json:2094-2113`.
- Binding representation ruling: `prompt-exports/oracle-chat-2026-12-07-004137-new-chat-37cdd9-ddbe.md`.
- Bounded design critiques applied: `prompt-exports/oracle-review-2026-12-07-012454-new-chat-39c6b6-d3cd.md`, `prompt-exports/oracle-review-2026-12-07-014253-new-chat-97fb85-c494.md`, `prompt-exports/oracle-review-2026-12-07-015223-new-chat-14c15d-1f01.md`.
- Preserved red run: `v26/w6/evidence/w6-20261206T152452Z-6251x342000`.
- Original lane/gate/closeout contract: `docs/plans/v26-w6-multilang-body-plan-2026-12-06.md:461-526`.
