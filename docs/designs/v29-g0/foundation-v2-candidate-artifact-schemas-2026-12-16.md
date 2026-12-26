---
id: v29-foundation-v2-candidate-artifact-schemas
type: design
status: design-only / candidate-skeleton / non-evidence
date: 2026-12-16
---

# Foundation-v2 candidate artifact and evidence schema design

## 0. Scope and hard boundary

This document is the Work item 1 design for the minimal foundation-v2 candidate artifact set and validation/evidence schema family. It is not a validator implementation, test result, migration result, owner signoff, gate pass, foundation-v2 credit, or G2+ credit.

Session constraints honored here: no network or provider access; no database, migration, or harness execution; no git commit/push or history mutation; no edit to migration implementation, SQL, existing tests, frozen artifacts, signed evidence, historical reports, or prior evidence; no fake digest. Unknown digests are represented by structured `placeholder_non_evidence` digest references with `value:null`, or are omitted where the schema permits.

The machine-readable artifacts described here live at:

- `v29/validation/schemas/fv2-common-v1.schema.json`
- `v29/validation/schemas/fv2-baseline-manifest-v1.schema.json`
- `v29/validation/schemas/fv2-evidence-v1.schema.json`
- `v29/validation/schemas/fv2-g1r-mechanism-acceptance-input-v1.schema.json`
- `v29/validation/schemas/fv2-recomputable-evidence-index-v1.schema.json`
- `v29/validation/schemas/fv2-validation-error-v1.schema.json`
- `v29/validation/candidate/foundation-v2-candidate-manifest.skeleton.json`
- `v29/validation/candidate/g1r-mechanism-acceptance-input.skeleton.json`
- `v29/validation/candidate/recomputable-evidence-index.skeleton.json`

All three files under `v29/validation/candidate/` have `artifact_status:"skeleton_non_evidence"`. They are shape/input skeletons only.

## 1. Fixed input facts used by the skeletons

The following retry-1 facts are copied only from the orchestration plan's fixed facts and the public retry-1 report:

| item | value |
|---|---|
| public report | `docs/reviews/v29-fb-mig-dryrun-retry-1-report-2026-12-16.md` |
| public report sha256 | `18fa33de43e4dc6cb60b2c72642216d6ec182ab9096a387b2ebdf051583bcf1c` |
| raw evidence sha256 | `7d9ed7a9f102b10ac7dc681b2923cb93cc831435e33f295f3c986715b164a0e9` |
| harness sha256 | `19ea5079780854a622a8d5cb49997368b6b89b8af822284e3b943319dab7bf4a` |
| overall conclusion | `pass` |
| positive/negative cases | `2/2`, `5/5` |
| disposable clusters created/destroyed | `6/6` |
| scratch root | removed |

Retry-1 is exact-input disposable-scratch mechanism evidence only. Its harness bytes are not in the tree, so exact retry-1 recomputation is unavailable even though `harness_sha256` is fixed. Any later run is new evidence, not byte-level replay of retry-1.

Additional recomputability facts represented explicitly:

- `v29/README.md` current sha256 was locally observed as `61060169a8c54105333ff1206591f54ceece08af2d8a065de3aeef9bb8be10b2`, while the old input-bundle digest recorded by C0 is `2c6c5b32c76f4712ee2b2a81c0ee2593a36790a87c2bef1c7ddb87cf507853df`. This is a stale/drifted binding, not something to hide.
- The canonical G1-R scope-matrix block digest was locally recomputed as `a2a3c2acf0d4d8934773eb79b549bae23309ab090fefa60fcdd260d96543e460`. The current snapshot file hash differs from the decision-recorded file hash because a governance note was added outside the canonical fenced section; the canonical digest remains the scope binding.
- `docs/reviews/v29-g1-conformance.md#section10-schema-text` was locally recomputed as `0b08853e97862c0a99b6634c309f6af6564682d5bfeb5e3685fe04a9eda81246`, matching its BEGIN-marker digest.

## 2. Artifact family overview

| artifact/schema | schema id | domain constant | purpose |
|---|---|---|---|
| common definitions | n/a; reusable `$defs` | n/a | digest references, evidence classes, credit object, source identity, errors |
| baseline manifest | `v29-fv2-baseline-manifest-v1` | `v29.foundation-v2.manifest.v1` | immutable per-generation artifact inventory, lineage, upstream evidence references, exclusions, unresolved items |
| evidence profile | `v29-fv2-evidence-v1` | `v29.foundation-v2.evidence.v1` | foundation-v2 receipt/coverage envelope with manifest binding, evidence class, credit class, run/input/harness/result identity |
| G1-R acceptance input package | `v29-fv2-g1r-mechanism-acceptance-input-v1` | `v29.foundation-v2.g1r-acceptance.v1` | aggregate exact G1-R input, scope matrix, MIG-DRYRUN, regression, non-file-key evidence, exclusions, deviations, unresolved items |
| recomputable evidence index | `v29-fv2-recomputable-evidence-index-v1` | `v29.foundation-v2.evidence-index.v1` | bind exact commit/tree, artifact digests, evidence/test/harness identities, recompute commands/rules, stale/missing/unrecomputable states |
| validation error | `v29-fv2-validation-error-v1` | `v29.foundation-v2.validation-error.v1` | structured fail-closed error object with `credit_emitted:false` |

The integer schema version field is `v:1` for every document schema. `schema_id`, `v`, `domain`, and `profile_id` are closed constants in each document schema; they are identity fields, not hints.

## 3. Canonical encoding and digest-reference model

Canonical JSON follows the existing V29 rule used by `ES-CANON-001`: UTF-8, object keys ordered by UTF-8 bytes, compact `,`/`:` separators, no insignificant whitespace, no duplicate keys, no floats or noncanonical literals. A domain-separated canonical digest is:

```text
sha256(ASCII(domain_constant) || NUL(0x00) || canonical_json(document_without_that_digest_field))
```

A raw byte digest is plain `sha256(exact_bytes)`. The schemas distinguish these through `digest_ref.kind`:

- `raw_bytes` — digest of exact file/section/embedded bytes;
- `canonical_domain` — domain-separated canonical document digest;
- `external_report` — digest fixed by an external/report artifact;
- `derived_set` — digest over a defined set/bundle;
- `unspecified` — only for placeholders or non-evidence skeleton slots.

`digest_ref.status` is machine-readable:

| status | meaning |
|---|---|
| `fixed` | a real digest value is fixed in this artifact; this alone does not claim the bytes were recomputed in the current session |
| `placeholder_non_evidence` | intentional empty skeleton slot; `value` must be null; never evidence |
| `missing` | required digest/evidence is absent; `value` must be null |
| `stale` | a real old digest no longer matches the current input/binding |
| `unrecomputable` | a real digest may be fixed, but exact bytes/harness/rules needed for recomputation are unavailable |

Validators for final or credit-bearing artifacts must reject `placeholder_non_evidence` and `missing` in required digest positions. A skeleton can contain them precisely because `artifact_status` is `skeleton_non_evidence`.

### 3.1 Offline schema reference resolution

Every `https://pg-agent.local/...` `$id` in this schema family is a non-resolvable opaque identifier, despite its URL-like form. It is not a network location, retrieval endpoint, or permission to perform DNS/HTTP resolution.

Validators must construct an explicit local in-memory schema registry or mapping populated only with the exact schema files loaded from `v29/validation/schemas/` in the repository checkout. A relative reference such as `fv2-common-v1.schema.json#/$defs/digest_ref` must resolve only through that local registry. Validators must never perform remote `$id` resolution or any other network access. If a reference, including a reference to the schema currently being validated, is absent from the local registry, validation fails closed with a structured `schema_resolution_failed` error and no credit is emitted.

## 4. Lifecycle and one-way digest direction

The required digest direction is:

```text
pre-manifest inputs
  → manifest
  → receipt/coverage and other post-manifest candidate evidence
  → signoff
  → external append-only supersession index
```

`g1r_mechanism_acceptance` input packages and the recomputable evidence index are side inputs between evidence and signoff. They may reference upstream evidence and, when generated after a manifest, the manifest digest. They must never be referenced by the manifest if they reference that manifest. The pre-signoff evidence index has `downstream_references_allowed:false`; it must not reference signoff or supersession artifacts.

Rules:

1. A manifest may reference only upstream input evidence created before it and incapable of containing that manifest digest.
2. Receipt/coverage references the manifest digest; a manifest must not embed receipt/coverage digests.
3. Signoff references manifest, receipt/coverage, acceptance-package, and evidence-index digests; none of those artifacts may reference the signoff digest.
4. The supersession index references signoff digests; signoff does not reference future supersession rows.
5. Manifest `supersedes` is a creation-time lineage declaration. Operational `current/superseded/superseded_by` status lives only in the external append-only index. A mismatch is fail-closed and is never repaired by rewriting an immutable manifest.
6. Any cycle in the reference graph is a structured `digest_cycle` error and no credit is emitted.

Future signoff and supersession machine artifacts are not separate JSON Schema files in this work item, because no signoff candidate exists. Their minimum semantics are nevertheless fixed now:

- signoff: schema id/version/domain/profile, baseline id, manifest id/digest, receipt/coverage digests, acceptance-package digest, evidence-index digest, exact commit/tree/input digest, accepted deviations, exclusions, unresolved items, explicit credit scope, and a domain-separated signoff digest excluding that digest field;
- supersession row: baseline id, operational status, optional `superseded_by`, effective time/condition, signoff digest, append-only row digest, and no writeback into manifests or signoffs.

Whether these two become standalone JSON Schemas in Work item 2 or a later candidate-packaging item is an unresolved packaging choice, not a license to create a cycle.

## 5. Multi-baseline machine manifest format

`fv2-baseline-manifest-v1.schema.json` defines a generational manifest rather than a one-off freeze note. Required top-level semantics:

| field | semantics |
|---|---|
| `schema_id`, `v`, `domain`, `profile_id` | exact identity: `v29-fv2-baseline-manifest-v1`, integer `1`, `v29.foundation-v2.manifest.v1`, `foundation-v2` |
| `baseline_id` | generational id such as `v29-foundation-baseline-v2` |
| `manifest_id` | unique artifact id within that baseline |
| `artifact_status` | `skeleton_non_evidence`, `candidate`, `final_candidate`, `signed`, or `historical` |
| `source_identity` | exact git commit/tree when known, scoped worktree digest, and input-bundle digest |
| `artifact_keys` | closed inventory of file and non-file artifact keys |
| `lineage` | creation-time `supersedes` declarations; not operational status |
| `supersession` | declares external append-only index as sole status authority and fail-closed mismatch handling |
| `evidence_refs` | upstream-only evidence/input references |
| `validator_identity` | validator runner id, implementation status, and validator digest reference |
| `exclusions` | machine-readable exclusions |
| `accepted_deviations` | only deviations actually accepted for the candidate; empty in the skeleton |
| `unresolved_items` | machine-readable open/blocking/informational gaps |
| `manifest_digest` | domain-separated canonical digest of the manifest excluding this field |

`evidence_refs.evidence_class` is intentionally narrower than the full evidence enum: pre-signoff upstream inputs may be historical regression, current regression, mechanism evidence, static validation, or candidate evidence, but may not be `current_gate_credit`. The same restriction applies to evidence entries aggregated by the G1-R acceptance input package and the pre-signoff recomputable evidence index.

Artifact keys have `key_type` one of `file`, `embedded_step`, `delimited_section`, `logical_document`, `external_evidence`, or `git_object`. Non-file keys must carry a recomputation rule appropriate to their type; validators must not read them as ordinary file paths. Each key also carries artifact class, mutability class, introduction scope, gate scope, digest reference, and recomputation rule.

The candidate manifest skeleton uses real local digests only for existing files/sections that were actually hashed or recomputed in this design pass. Newly introduced schema/design files are placeholder entries because the final candidate input set is not fixed. The v1 lineage entry is also a placeholder: historical G1 has no machine manifest in this new schema family, and the exact final lineage reference must be selected deliberately rather than invented.

## 6. Foundation-v2 evidence profile

`fv2-evidence-v1.schema.json` is intentionally distinct from G1 v2 and G1-R v3 evidence. It uses:

- `schema_id:"v29-fv2-evidence-v1"`
- integer `v:1`
- `domain:"v29.foundation-v2.evidence.v1"`
- `profile_id:"foundation-v2"`
- explicit `artifact_kind:"receipt"|"coverage"`
- explicit `manifest_ref` containing baseline id, manifest id, and manifest digest
- machine-readable `evidence_class`
- machine-readable `credit` object

The evidence class/credit matrix is closed:

| `evidence_class` | allowed `credit.class` | meaning |
|---|---|---|
| `historical_regression` | `none` | historical G1/G1-R evidence or rerun of historical behavior; never foundation-v2/G2+ credit |
| `current_regression` | `candidate_input` | current regression input for candidate preparation; not gate credit |
| `mechanism_evidence` | `candidate_input` | migration/catalog/ledger/profile mechanism evidence such as MIG-DRYRUN; exact input only |
| `static_validation` | `candidate_input` | offline static/schema/profile validation input; not runtime proof or gate credit |
| `candidate_evidence` | `candidate_input` | final-candidate supporting evidence before signoff; still not gate credit by itself |
| `current_gate_credit` | `current_gate_credit` | reserved for a future valid final-candidate credit artifact; mere use of the label emits no credit |

`credit` is an object, not a free-form string:

```json
{
  "class": "none | candidate_input | current_gate_credit",
  "scope": "none | foundation-v2",
  "transferable_to_g2_plus": false
}
```

The consistency rules are part of the schema family's required manual-validator behavior:

- `historical_regression` must use `credit.class:"none"` and `scope:"none"`;
- candidate-input classes must use `candidate_input` and `scope:"foundation-v2"`;
- `current_gate_credit` must use `current_gate_credit` and `scope:"foundation-v2"`;
- `transferable_to_g2_plus` is always false in this schema version;
- a failed, stale, missing, or not-proven artifact does not become credit merely because its class fields are structurally valid.

Receipt/coverage payload details, including the final foundation-v2 vector partition, are deliberately not frozen in this skeleton. `payload` is a closed extension point for the final candidate profile. This is a blocking unresolved item for signoff, not permission to reuse the G1 `5/8/35` partition as credit.

## 7. Wrong-schema/domain/profile/credit negative behavior

Validation must fail closed before trust or credit propagation. Required negative behavior:

| negative | required result |
|---|---|
| wrong `schema_id` | structured `wrong_schema`, no credit emitted |
| wrong/non-integer schema version | structured `wrong_schema_version`, no credit emitted |
| wrong digest domain or domain constant | structured `wrong_domain`, no credit emitted |
| wrong `profile_id` | structured `wrong_profile`, no credit emitted |
| evidence class unknown | structured `unrecognized_evidence_class`, no credit emitted |
| credit class unknown | structured `unrecognized_credit_class`, no credit emitted |
| evidence class inconsistent with credit class | structured `wrong_credit_class`, no credit emitted |
| required digest reference absent, placeholder in final evidence, or malformed digest | `missing_digest_reference`, `placeholder_in_evidence`, or `digest_mismatch`; no credit emitted |
| manifest/receipt/signoff/supersession reference cycle | structured `digest_cycle`, no credit emitted |
| non-file key read as ordinary file path | structured `non_file_key_read_as_file`, no credit emitted |
| forbidden secret/DSN/provider/prompt/content/reasoning material | structured `forbidden_content`, no credit emitted |

Illustrative error object only — this is not implemented validator code:

```json
{
  "schema_id": "v29-fv2-validation-error-v1",
  "v": 1,
  "domain": "v29.foundation-v2.validation-error.v1",
  "profile_id": "foundation-v2",
  "error_id": "example-wrong-credit-class",
  "artifact": {
    "artifact_key": "example-receipt",
    "path": null,
    "schema_id": "v29-fv2-evidence-v1"
  },
  "code": "wrong_credit_class",
  "expected": "historical_regression requires credit.class=none and credit.scope=none",
  "actual": "credit.class=candidate_input",
  "message": "Historical regression evidence cannot be used as foundation-v2 candidate-input credit.",
  "credit_emitted": false
}
```

A validator encountering any such error must stop normal acceptance output for that artifact or mark the aggregate input `not_proven`; it must not emit partial credit.

## 8. `g1r_mechanism_acceptance` input package

`fv2-g1r-mechanism-acceptance-input-v1.schema.json` aggregates exactly the input classes required by the baseline decision:

1. exact G1-R input commit/tree digest and scoped worktree/input-bundle digest slots;
2. canonical scope-matrix digest and snapshot-file digest provenance;
3. MIG-DRYRUN mechanism evidence digest, including public report, raw evidence, and harness identity;
4. ordinary regression evidence references;
5. independent evidence state for the two non-file artifact keys;
6. machine-readable exclusions;
7. accepted deviations and unresolved items;
8. explicit true statements that it is not G1-R gate pass, not foundation-v2 signoff, not current gate credit, and not G2+ credit.

The skeleton uses the real G1-R commit `cb389bcf5e65ef74667bd8ee8599f8f584d60d60` and git tree `a6cdb3df799100fb3a40fd1cdfe3db259667c277`. Worktree and acceptance input-bundle digests are placeholders because no final input bundle has been assembled.

The non-file artifact key entries carry these required negative matrices:

- `v29/migrations.py#0005_runtime_projection`: missing key, digest mismatch, ordinary file sha256 substituted for embedded digest, registry step missing/replaced, uppercase or non-hex digest;
- `docs/reviews/v29-g1-conformance.md#section10-schema-text`: begin/end missing, duplicate markers, reversed markers, empty body, marker digest mismatch, whole-file digest substituted, key read as ordinary path.

The section-text artifact digest is locally fixed; its negative-matrix evidence digest is still a placeholder. The embedded-step artifact digest and negative-matrix evidence are both placeholders. Thus the package demonstrates closure structure without claiming closure.

Historical G1-R v3 receipt/coverage digests are included only as `historical_regression` with `credit.class:"none"`. Private receipt paths are intentionally omitted. Current regression entries for `test_contracts.py` and `test_g1_vector_runner.py` are present as missing-current placeholders; Work item 1 ran neither.

## 9. Recomputable evidence index

`fv2-recomputable-evidence-index-v1.schema.json` binds:

- exact subject git commit/tree plus scoped worktree/input-bundle digest slots;
- artifact bindings with expected/current digest references and explicit binding state;
- evidence entries with evidence class, credit, artifact references, harness identity, test identity, recompute commands or rules, result binding, recomputability state, and limitations;
- explicit `stale`, `missing`, `unrecomputable`, and `not_attempted` counts;
- `downstream_references_allowed:false`.

Recomputability states are:

| state | meaning |
|---|---|
| `recomputable` | exact inputs/rules are present and sufficient for independent recomputation |
| `partially_recomputable` | behavior can be rerun as new evidence, but original bytes/run identity cannot be recreated |
| `stale` | expected and current digests differ or the evidence no longer binds current inputs |
| `missing` | required artifact/evidence/digest is absent |
| `unrecomputable` | exact recomputation is impossible because harness bytes, inputs, or rules are unavailable |
| `not_attempted` | recomputation was not attempted and no result is claimed |

The skeleton includes, among other bindings:

- `v29/README.md` as `stale`, with both the old input-bundle digest and the current locally verified digest;
- retry-1 as `unrecomputable`, because harness bytes are not in the tree;
- ordinary current regression as `missing`, because no tests were run in Work item 1;
- the embedded runtime-projection non-file key as `missing`, because independent recomputation and negatives do not yet exist;
- G1-R v3 historical acceptance as `partially_recomputable` and `historical_regression`/`credit=none`.

The index records future recompute commands only as recomputation metadata. Recording a command is not executing it and is not evidence of exit code or pass.

## 10. Candidate skeleton inventory

| path | role | evidence status |
|---|---|---|
| `v29/validation/candidate/foundation-v2-candidate-manifest.skeleton.json` | candidate manifest shape with real fixed input hashes where verified and placeholders for unknowns | non-evidence |
| `v29/validation/candidate/g1r-mechanism-acceptance-input.skeleton.json` | acceptance input package shape with fixed retry-1/scope/G1-R references and missing-current regression/non-file closures | non-evidence |
| `v29/validation/candidate/recomputable-evidence-index.skeleton.json` | recomputability index shape with stale/missing/unrecomputable states explicit | non-evidence |

No skeleton digest was computed and embedded. This avoids presenting a mutable skeleton as signed or immutable evidence. If a later final candidate chooses to digest these files, it must do so after freezing their exact bytes and must label the resulting artifact according to its actual evidence class.

## 11. Mutual consistency invariants

The schema family is consistent only if all of the following remain true:

1. `schema_id`, integer `v`, `domain`, and `profile_id` are exact closed identity fields.
2. Digest direction remains one-way and acyclic.
3. Manifest evidence references are upstream-only.
4. Non-file artifact keys are never treated as ordinary paths.
5. Historical regression never carries candidate or gate credit.
6. Candidate-input evidence never becomes gate credit by label alone.
7. `current_gate_credit` is reserved for final valid credit artifacts and is absent from all Session C-1 skeletons.
8. Exclusions state at minimum: not G1-R gate pass, not G2+ credit, no `schema_v2.sql`, no G2 business implementation, no version 6/7 target apply, no 0006 amendment, and no managed/persistent/manual/production target modification.
9. Retry-1 remains exact-input mechanism evidence and is not inflated into final-candidate evidence.
10. README digest drift and retry-1 harness unavailability remain visible as recomputability limitations.
11. Placeholder digests never appear in final evidence or credit-bearing artifacts.
12. Validators fail closed with structured errors and `credit_emitted:false`.
13. No pre-signoff manifest, acceptance input package, or recomputable evidence index structurally accepts `current_gate_credit` as input evidence.
14. Schema reference resolution is local-only; absent local registry entries fail closed.

## 12. Unresolved design choices

These choices are deliberately left open and are represented as unresolved items rather than silently decided:

1. Final foundation-v2 vector partition and receipt/coverage payload rows; the envelope is designed, but the credit-bearing partition is not frozen.
2. Exact scoped worktree digest algorithm and final input-bundle assembly rule.
3. Exact machine representation of the historical foundation-v1 lineage reference, since no v1 machine manifest exists in this schema family.
4. Whether signoff and supersession index formats become standalone JSON Schemas in Work item 2 or a later packaging step.
5. Exact packaging of ordinary regression output digests: canonical evidence artifact, captured stdout digest, or both.
6. Final accepted-deviation object shape and the actual accepted-deviation set; the skeleton leaves it empty rather than treating inherited G1/G1-R deviations as accepted.
7. Exact final validator runner implementation identity/digest; `v29-fv2-validation-runner-v1` is only the reserved planned identity in the skeleton.

## 13. Non-claims

This design and the skeletons do not claim:

- owner signoff or human approval;
- G1-R gate pass;
- foundation-v2 gate pass or credit;
- G2 or later gate credit;
- current regression, validation, migration, or harness execution in this work item;
- target audit completeness or `proven_not_applied` for 0006;
- authorization for any target apply, production write, destructive cleanup, network/provider use, reference SQL execution, or migration implementation change.
