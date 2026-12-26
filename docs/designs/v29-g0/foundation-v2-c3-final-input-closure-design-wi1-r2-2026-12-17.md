---
id: foundation-v2-c3-final-input-closure-design-wi1-r2-2026-12-17
type: design-input-inventory
status: wi1_r2_design_only_non_evidence
date: 2026-12-17
credit_emitted: false
---

# Foundation-v2 Session C-3 final-input closure design — WI1-R2

## 0. Purpose, companions, and controlling boundary

This is the replacement Session C-3 WI1 design/inventory deliverable. It reconciles the C-2 candidate-packaging gaps and defines the proposed c3 input revision for a downstream WI2 implementer. It is design only. It is not a candidate package, evidence artifact, validation result, signoff artifact, authorization artifact, gate decision, foundation-v2 credit, or G2+ credit.

Companion machine-readable inventories:

- `v29/validation/candidate/c3-wi1-input-gap-inventory.wi1-r2.json`
- `v29/validation/candidate/c3-wi1-scope-matrix-row-inventory.wi1-r2.json`

No database was created, started, connected to, migrated, or destroyed. No migration revalidation, retry-1 rerun, network/provider access, git mutation, edit to any pre-existing candidate package/implementation file, overwrite of any pre-existing file, or evidence execution was performed. `credit_emitted:false` is controlling.

Pre-existing non-`wi1-r2` c3 files in the worktree are not inputs to this replacement design unless separately reviewed and explicitly re-designated. They are not positive-selected into the proposed c3 scope. Where those materials differ, the deliberate WI1-R2 choices are: the migration harness belongs in `v29/validation/fv2_migration_revalidation.py` rather than the offline `v29/tests` runner surface; no separate historical-lineage schema file is required; signoff uses the neutral schema/file name `fv2-signoff-v1` with explicit signatory/decision/time fields rather than the prior `owner-signoff` naming sketch; and supersession/signoff digests are embedded canonical self-digests excluding the digest field, consistent with the existing artifact family, rather than externally computed complete-row digests.

Controlling input facts accepted from C-2:

- c2 scoped-worktree digest: `054d556512de6ab7f0de984b5d78fa0243d1034d332c1119e97f4d2b720d8bf4`
- c2 input-bundle digest: `2fde07a710266cb063c2fc302ace1457d894018b421feb15d8e8e41e2d7a282d`
- c2 scope id/rule id: `fv2-candidate-worktree-scope-c2-r1` / `fv2-input-bundle-c2-r1`
- c2 aggregate remains `not_proven`, with `credit_emitted:false`
- c2 blocking unresolved items: `accepted-deviation-set`, `final-candidate-revalidation`, `full-scope-matrix-regression-package`, `foundation-v2-vector-partition`
- canonical scope-matrix section digest: `a2a3c2acf0d4d8934773eb79b549bae23309ab090fefa60fcdd260d96543e460`
- historical G1-R input identity bound by the c2 acceptance package: commit `cb389bcf5e65ef74667bd8ee8599f8f584d60d60`, tree `a6cdb3df799100fb3a40fd1cdfe3db259667c277`; these are historical git identities, not current scoped-byte digests
- c2 candidate-packaging source identity recorded in c2 artifacts: commit `93f1a9872946f7023ee004de6464989467131b4a`, tree `8748c7b84fd91ecf73fc535b5c8e2d3cf1e148fe`; these are c2 provenance only, not c3 input identity
- current scope-matrix snapshot file sha256: `3ff29dcdd44d9cf71cd9fce1c7f26b1efa8332980f01149bf149fec72df2ecc9`; the older decision-recorded file digest `e9cb3f97c7cd0b7dce8b25e2c4a19dc9516f8729d9e9481c7551be84acc298eb` differs only because governance prose was added outside the canonical section

## A. C-2 gap inventory and disposition

The machine-readable version is `c3-wi1-input-gap-inventory.wi1-r2.json`. Summary dispositions:

| gap | c2 state | c3 WI1-R2 disposition |
|---|---|---|
| `foundation-v2-vector-partition` | missing/blocking | **remain missing/not_proven**. No existing executable vector evidence directly supports a foundation-v2 partition or payload. Do not reuse G1 `5/8/35` or G1-R v3 as credit. |
| `accepted-deviation-set` | missing/open | close only as a **design decision for an explicit empty set**; implementation still required. No inherited G1/G1-R deviation is accepted silently. |
| `full-scope-matrix-regression-package` | missing/blocking | exact 17-row inventory designed; evidence package remains missing until c3 execution/packaging. |
| `final-candidate-migration-revalidation` | `not_attempted` | controlled fixture/harness precondition matrix designed; execution remains `not_attempted`. Bare `accept --profile g1-r` is insufficient for the exact baseline §8.1 case set. |
| `historical-lineage-representation` | missing/open | use a derived canonical historical-lineage object; never invent a foundation-v1 machine-manifest digest. Implementation still required. |
| `signoff-supersession-schema-representation` | absent/open | schema-only closure designed. No signoff or supersession artifact may be instantiated in WI1/WI2/WI3. |
| `readme-input-digest-drift` | stale/open | bind current README bytes as the intended c3 input and preserve the old C0 digest as stale provenance; do not hide or repair by editing README. |
| `retry-1-unrecomputability` | unrecomputable | permanent historical limitation. Raw evidence/harness digests remain fixed but unrecomputable; retry-1 is never final-candidate evidence. |
| `static-validation-naming-domain-separation` | c2 historical limitation | c3 must use distinct static-validation ids/result domain; preserve c2 artifacts byte-identical. |
| `scope-matrix-snapshot-file-digest-drift` | stale whole-file digest | not a canonical scope gap; canonical section remains authoritative and stable. |
| `c2-aggregate-and-completeness-not-proven` | `not_proven` | all c3 evidence must be regenerated/rebound after final input freeze; c2 rows are stale for c3 identity even if file bytes are unchanged. |
| `c2-implementation-hardcoded-scope` | implementation constraint | WI2 must not reuse `assemble_c2_input_bundle` as c3 assembly; add parameterized or c3-specific assembly without changing preserved c2 artifact meaning. |
| `runner-inventory-provenance` | superseded source hashes in some rows | c3 runner inventory must record current scoped bytes and preserve old values only as superseded provenance. |
| `g1-vector-runner-credit-classification` | row not complete | c3 scope-matrix accounting must treat reruns of historical G1 vector behavior as `historical_regression`/`credit:none`, or leave the row `not_proven`; never count it as foundation-v2 candidate credit. |

## B. Proposed c3 scope/rule revision

### B.1 Identifiers

- scoped-worktree scope id: `fv2-candidate-worktree-scope-c3-r1`
- input-bundle rule id: `fv2-input-bundle-c3-r1`
- scoped-worktree domain: `v29.foundation-v2.scoped-worktree.v1`
- input-bundle domain: `v29.foundation-v2.input-bundle.v1`
- scoped input id: `worktree/scoped-c3-r1`

WI1-R2 computes **no** c3 scoped-worktree digest and **no** c3 input-bundle digest. Any c2 identifier or c2 digest presented as current c3 input identity must be rejected as stale. c2 identifiers may occur only in explicit historical/provenance fields. If a c3 manifest records `git_commit`/`git_tree`, they must identify the frozen pre-output input revision; they must not be a self-referential commit/tree containing the manifest being digested. Null git identity is preferable when that distinction cannot be proven.

### B.2 Exact additive allowlist changes relative to c2

The c2 allowlist has 80 paths in `v29/validation/candidate/c2-input-inventory.r1.json`. The proposed c3 closure scope inherits all 80 without removal and adds the following five already-existing historical/provenance inputs:

| added path | current sha256 | justification |
|---|---|---|
| `docs/designs/v29-g0/foundation-v2-input-bundle-digest-rules-2026-12-17.md` | `34d59efd0d09b68a9116266ac5bea216dcf48b7e8ffe5d8e6ced67509967fcca` | frozen c2 rule/provenance input needed for stale-c2 rejection and revision comparison |
| `docs/reviews/v29-fv2-candidate-packaging-session-c2-report-2026-12-17.md` | `9b99e857cc00ba0e258cc41c79240d3852d40b48c89c1f58b9043b8c03c4565c` | authoritative c2 gap and limitation record |
| `docs/reviews/v29-g0-signoff-package.md` | `91c201990467ed13dde06ef9f639229837d634642978eebbf96d7a858b8bbb48` | exact repository artifact containing historical V29 G1 signoff facts needed for the derived lineage representation; historical only, not current authorization |
| `v29/validation/candidate/c2-input-inventory.r1.json` | `152e4d4c87c25a5e14923bf289a425b1263152f0608606eaf179673c3452d3c4` | frozen historical c2 rule input, positive-selected as provenance despite the normal generated-candidate exclusion |
| `v29/validation/candidate/c2-runner-interface-inventory.r1.json` | `862e1efba231b396f78a2b4445510c369de762eed0545b0d2ad3e5e7f152ae3a` | frozen historical c2 runner inventory, positive-selected as provenance despite the normal generated-candidate exclusion |

The proposed closure scope also requires these three implementation-input paths. They do not exist as WI1-R2 outputs and must be created by WI2 before c3 assembly; until then assembly fails closed as missing input rather than emitting a partial digest:

| required implementation-input path | reason |
|---|---|
| `v29/validation/fv2_migration_revalidation.py` | scoped, digest-bound controlled migration-revalidation harness; keeping harness bytes out of scope would repeat retry-1 unrecomputability |
| `v29/validation/schemas/fv2-signoff-v1.schema.json` | schema-only representation of future signoff shape and digest direction; no artifact is instantiated |
| `v29/validation/schemas/fv2-supersession-index-entry-v1.schema.json` | schema-only representation of the external append-only supersession row shape |

This is an intentional rule revision, not a broad opening of generated output: the c2 implementation hard-excludes the Session C-2 report path and all non-skeleton files under `v29/validation/candidate/`. WI2 must make exclusion/positive-selection decisions rule-versioned or otherwise c3-aware so exactly the five provenance paths above can be inputs while other generated candidate/evidence files remain excluded. It must not mutate the preserved c2 rule meaning or c2 artifacts.

Four inherited c2 input-inventory metadata rows are stale diagnostics even though c2 packaging correctly hashed current bytes at packaging time: `v29/tests/test_fv2_validation.py`, `v29/validation/fv2_core.py`, `v29/validation/fv2_validator.py`, and `v29/validation/schemas/fv2-g1r-mechanism-acceptance-input-v1.schema.json`. WI2 must not copy those old values as current c3 input metadata. The c3 inventory must re-read and record the then-current scoped bytes, while preserving the c2 values only as superseded provenance.

Thus the intended c3 closure scope has 88 logical file paths if all closure work is implemented. If WI2 cannot implement one of the three implementation inputs, WI2 must not silently drop it: the corresponding gap remains open and final c3 acceptance remains blocked. A smaller scope would be a different explicitly named rule, not `fv2-input-bundle-c3-r1`.

### B.3 Logical input bundle

The independent logical input set remains deliberately small:

| input id | source class | digest kind/status | value/treatment |
|---|---|---|---|
| `worktree/scoped-c3-r1` | `scoped_worktree` | `derived_set` / `fixed` after WI2 assembly | exactly one scoped-worktree entry; digest unknown in WI1 |
| `evidence/mig-dryrun-retry-1-raw-evidence` | `external_evidence` | `external_report` / `unrecomputable` | `7d9ed7a9f102b10ac7dc681b2923cb93cc831435e33f295f3c986715b164a0e9` |
| `evidence/mig-dryrun-retry-1-harness` | `external_evidence` | `external_report` / `unrecomputable` | `19ea5079780854a622a8d5cb49997368b6b89b8af822284e3b943319dab7bf4a` |
| `evidence/g1r-v3-receipt-historical` | `external_evidence` | `external_report` / fixed historical identity, credit none | `6c5b78b15c24c5bd566f4a7e4753e8a772fd7d13b95ce5de5daa1d10d25e5ee1` |
| `evidence/g1r-v3-coverage-historical` | `external_evidence` | `external_report` / fixed historical identity, credit none | `9d0f7ebe7129dac62370f6cce62daa5d519487cefd629ee1d4cb1d7d701d09c0` |

The c3 acceptance package must continue to bind the historical G1-R git identity `cb389bcf5e65ef74667bd8ee8599f8f584d60d60` / `a6cdb3df799100fb3a40fd1cdfe3db259667c277` as historical input identity while binding current candidate execution to c3 scoped-byte digests. Those two identity systems must not be conflated.

The repository-covered logical keys remain projections, not independent bundle inputs:

- `v29/migrations.py#0005_runtime_projection` = `b66f29b80fe7c7615abcc518c9efc1dedcc5e324a135322fd5430cd9711e1440`
- `docs/reviews/v29-g1-conformance.md#section10-schema-text` = `0b08853e97862c0a99b6634c309f6af6564682d5bfeb5e3685fe04a9eda81246`
- `docs/reviews/v29-g1r-scope-matrix-snapshot-2026-12-15.md#canonical-section` = `a2a3c2acf0d4d8934773eb79b549bae23309ab090fefa60fcdd260d96543e460`

The historical foundation-v1 lineage representation is a downstream derived canonical object, not an independent pre-manifest bundle input. The WI1-R2 design/inventory files themselves are active rule-construction inputs: they are not positive-selected into the scoped worktree and must instead be raw-sha256-pinned in WI2 packaging metadata. This follows the c2 no-self-inclusion pattern and avoids rule-output fixed-point confusion.

### B.4 Exclusions that must remain

At minimum, the c3 rule must continue to reject or exclude:

- `prompt-exports/**` and orchestration/session exports;
- `v29/.scratch/**`, including private evidence, raw run artifacts, harness scratch output, scratch clusters, sockets, data directories, DSNs, and cleanup artifacts;
- `**/__pycache__/**`, `*.pyc`, `*.pyo`, `.pytest_cache/**`, build/dist/cache output, virtual environments, editor/platform metadata;
- `.pgdata/**`, `.pgdata.*`, `.uidata/**`, `.chainlit/**`, `.loopx/**`, `.egm/**`, `.spike-flock/**`, demo workspaces, dependency checkouts, and local tool caches;
- generated regression/evidence output and candidate output, including all c2/c3 `*.c2-r*.json` and `*.c3-r*.json` outputs except the two explicitly positive-selected frozen c2 WI1 inventories listed above;
- this WI1-R2 design document, the two WI1-R2 JSON inventories, future WI2 c3 input inventories, future c3 evidence/package outputs, and any pre-existing non-`wi1-r2` c3 artifact unless separately reviewed and explicitly positive-selected;
- private evidence bytes/paths, secrets, DSNs, hosts, ports, provider material, prompts, content, reasoning, and authorization tokens.

Exclusion is not permission to omit a required input silently. If a required input is excluded by rule, the input design is inconsistent and packaging fails closed.

### B.5 Ordering, mutation, path, duplicate, and cycle validation

WI2 must preserve the c2 rules unchanged in substance:

1. Logical paths are repository-relative NFC POSIX paths; reject empty/non-Unicode/surrogate paths, leading or trailing `/`, repeated `/`, backslash, empty/`.`/`..` components, control bytes, absolute paths, and lexical path escapes.
2. Reject duplicate logical paths after NFC/lexical normalization before reading. Order entries by UTF-8 bytes of normalized path. Reordering the declarative allowlist must not alter the digest; adding, removing, or renaming a path must alter it or fail validation.
3. Every parent component below the repository root must be a real non-symlink directory. Every final input must exist, be a regular non-symlink file, and be opened without following symlinks where the platform supports it. Missing, unreadable, symlinked, non-regular, duplicated, escaped, or excluded input fails closed.
4. Permission bits, ownership, timestamps, extended attributes, git index state, and tracking state are not digest inputs.
5. Use a two-pass mutation check when computing the scoped worktree. Before sealing a package and before/after every long-running evidence command, re-read all scoped files in canonical order and compare path set and per-entry digests. Mutation discards the candidate binding or makes the run `not_proven`; never overwrite prior evidence.
6. Logical input IDs are unique non-empty ASCII strings using lowercase letters, digits, `.`, `_`, `-`, `/`; reject duplicates before sorting. Exactly one `scoped_worktree` entry is allowed. `placeholder_non_evidence`, `missing`, and `stale` are forbidden inside the input-bundle identity. `unrecomputable` entries still carry real lowercase sha256 values.
7. Repository-contained bytes are represented once through the scoped-worktree entry. Embedded steps, delimited sections, and canonical projections are downstream checks/artifact bindings, not duplicate bundle inputs.
8. Package outputs, regression outputs, evidence indexes, signoff material, supersession rows, and the input bundle itself are downstream objects and must not be inputs to their own bundle. This is the no-cycle/no-self-inclusion rule.
9. Historical c2 outputs that predate c3 may be positive-selected only as provenance when they cannot contain c3 digests. They must not be used as current c3 evidence merely because they exist in the tree.
10. If this design and the future WI2 machine-readable c3 inventory disagree, packaging stops; the implementer must not guess which is authoritative.

### B.6 Schema-only signoff/supersession representation

WI2 may close only the **schema representation** gap. WI1/WI2/WI3 must not instantiate a signoff artifact, a supersession row, operational status, gate pass, or credit. The following shapes are design commitments for the two schema files named in Section B.2; they are not artifact instances.

Signoff schema (`v29/validation/schemas/fv2-signoff-v1.schema.json`):

- local schema id: `v29-fv2-signoff-v1`
- canonical signoff digest domain: `v29.foundation-v2.signoff.v1`
- closed object (`additionalProperties:false`) with required top-level keys `schema_id`, `v`, `domain`, `profile_id`, `baseline_id`, `signoff_id`, `signatory`, `decision`, `decided_at`, `conditions`, `manifest_ref`, `receipt_ref`, `coverage_ref`, `acceptance_input_ref`, `evidence_index_ref`, `source_identity`, `accepted_deviations`, `exclusions`, `unresolved_items`, `credit`, and `signoff_digest`
- `schema_id` is constant `v29-fv2-signoff-v1`; `v` is integer `1`; `domain` is the signoff domain above; `profile_id` is exactly `foundation-v2`, never a G1/G1-R profile
- `signoff_id` is a nonempty unique ASCII identifier; `signatory` is a nonempty public/pseudonymous signatory identifier rather than a secret or credential; `decision` is `approved_exact_scope` or `rejected_exact_scope`; `decided_at` is an RFC3339 UTC timestamp; `conditions` is an explicit array of nonempty strings and may be empty
- digest references are fixed lowercase sha256 digest objects and must point downstream-to-upstream in exactly this direction: signoff → manifest, receipt/coverage, acceptance input package, and evidence index. None of those referenced artifacts may reference the signoff digest.
- `source_identity` binds exact commit/tree when available plus scoped-worktree and input-bundle digests. It must not confuse historical git identities with scoped-byte digests.
- `accepted_deviations`, `exclusions`, and `unresolved_items` are explicit arrays; omission and empty array are distinguishable.
- `credit` uses the existing closed credit-object shape. For `approved_exact_scope` it may represent `current_gate_credit` limited to `foundation-v2` and non-transferable to G2+; for `rejected_exact_scope` it must be `none`/`none`. This WI does not create either object.
- `signoff_digest` is a domain-separated canonical digest of the object excluding `signoff_digest`; raw file bytes are not the canonical signoff identity.

Supersession-entry schema (`v29/validation/schemas/fv2-supersession-index-entry-v1.schema.json`):

- local schema id: `v29-fv2-supersession-index-entry-v1`
- canonical row digest domain: `v29.foundation-v2.supersession-index-entry.v1`
- closed object with required top-level keys `schema_id`, `v`, `domain`, `index_id`, `sequence`, `entry_id`, `baseline_id`, `operational_status`, `effective_time_or_condition`, `signoff_ref`, and `row_digest`; `superseded_by` is optional but required when `operational_status` is `superseded`
- `operational_status` is one of `active`, `superseded`, `withdrawn`, or `rejected`; the external append-only index remains the sole operational-status authority
- `baseline_id` and any `superseded_by` value are nonempty baseline-id strings using the existing `v29-foundation-baseline-v<integer>` shape; `effective_time_or_condition` is a nonempty string; `signoff_ref` is a fixed canonical-domain sha256 digest object
- `sequence` is a positive integer, strictly append-only within one `index_id`; reuse, deletion, rewrite, fork, or non-contiguous ordering fails closed
- `signoff_ref` references exactly one fixed signoff digest. Signoff must not reference future supersession rows, and pre-signoff artifacts must not reference supersession rows.
- `row_digest` is a domain-separated canonical digest of the row excluding `row_digest`; it must never be written back into a manifest or signoff.

Required negative validation includes wrong reference direction, manifest/signoff/supersession cycles, duplicate baseline or sequence rows, missing referenced digests, malformed lowercase sha256 values, non-contiguous append-only sequence, `superseded` without `superseded_by`, and external-index/status mismatch. Schema validation success is only structural; it does not create or authorize operational status.

### B.7 Derived historical-lineage representation

The manifest `lineage.supersedes` entry for foundation-v1/G1 must use `reference_kind:"historical_baseline"` and baseline id `v29-foundation-baseline-v1`. Because foundation-v1/G1 has no machine manifest in the foundation-v2 schema family, WI2 must not invent or backfill a v1 manifest digest. Instead, the digest field is the domain-separated canonical digest of a derived lineage object under domain `v29.foundation-v2.historical-lineage.v1`.

The derived object is closed, canonical-JSON sorted, UTF-8/LF, and contains at least these keys:

| key | exact required content |
|---|---|
| `v` | integer `1` |
| `baseline_id` | `v29-foundation-baseline-v1` |
| `reference_kind` | `historical_baseline` |
| `historical_commit` | `0da92b06cc3829346d19d0d81b1d8bbf3fac3eb5` |
| `signoff_document` | path `docs/reviews/v29-g0-signoff-package.md` and sha256 `91c201990467ed13dde06ef9f639229837d634642978eebbf96d7a858b8bbb48` |
| `receipt` | sha256 `d98acfb98c025f3a485452880159b6a05bd81151541ab2ad0809415a86238620`, marked private-byte content omitted |
| `coverage` | sha256 `5971b4d84dba3e84cb5f786139e7fa6ce8bdb926aed416a2349f41662a8ce63e`, marked private-byte content omitted |
| `vector_execution` | runner id `v29-g1-vector-runner-v1`, execution sha256 `098f6db7d7d767a252cc9df6ca4238f95e0a41b8984847f93e0448cf64287039`, historical result `5 pass / 0 fail / 43 not_run` |
| `vector_partition` | historical fact `5/8/35`, machine fields `historical_regression` and credit class/scope `none`/`none` |
| `machine_manifest` | explicit `absent`/`not_applicable` status; no fabricated digest value |
| `private_inputs` | explicit statement that private receipt/coverage bytes and private paths are intentionally omitted |
| `credit` | class `none`, scope `none`, `transferable_to_g2_plus:false` |

The object must not reference the c3 manifest, c3 evidence index, c3 signoff, c3 supersession row, c3 scoped-worktree digest, or c3 input-bundle digest. It is therefore acyclic and may be generated before manifest sealing. Its canonical digest is recomputed independently by validation. Any attempt to use the whole signoff file digest, the G1-R v3 receipt/coverage identity, or a fabricated v1 manifest digest as the manifest lineage digest fails closed.

This object closes only the machine **representation** of lineage identity. It does not by itself prove historical schema validity, historical evidence authenticity, owner authorization, current gate credit, or live-target lineage. Those remain separate validation/audit questions and must not be silently marked closed.

No separate `fv2-historical-lineage-v1.schema.json` input is required by this design: the derived object is not a standalone pre-signoff artifact family member, and its closed shape can be manually validated alongside the other c3 packaging negatives in `v29/tests/test_fv2_validation.py`/`fv2_core.py`. If WI2 instead chooses a standalone lineage schema, that is an additional scope revision requiring an explicitly different inventory/rule revision, not a silent insertion into `fv2-input-bundle-c3-r1`.

## C. Vector/coverage payload treatment

The c3 disposition is explicit `missing`/`not_proven`; **no final foundation-v2 vector partition or receipt/coverage payload shape is proposed**.

Reason: baseline §5.1 requires a new vector partition/coverage domain and prohibits reusing G1 `5/8/35` as credit. The only executable vector evidence visible in the authoritative inputs is historical G1/G1-R evidence or ordinary regression of that historical behavior. It does not directly support a foundation-v2 credit-bearing partition. `test_fv2_validation.py` and ordinary validation outputs report `vectors_pass=0` for foundation-v2 purposes. Therefore an evidence-lane checklist, a repartitioned G1 corpus, or a verification-subscope list would be design inference, not direct executable vector evidence, and must not be frozen as the final payload.

Required fail-closed constraints for any later, separate vector closure:

- a new foundation-v2 partition id and coverage domain must be distinct from G1/G1-R;
- historical lanes may exist only as `historical_regression`/`credit:none` and never count toward candidate credit;
- receipt/coverage must reference the manifest digest one-way and must bind scoped-worktree/input-bundle identity;
- duplicate, missing, extra, stale, or cross-profile rows fail closed;
- `5/8/35` may appear only as a historical fact, never as a foundation-v2 credit total;
- until such a partition is independently defined and backed by executable foundation-v2 evidence, the c3 manifest, acceptance package, receipt/coverage payload, and evidence index must retain `foundation-v2-vector-partition` as blocking/missing/not_proven.

## D. Accepted-deviation treatment

The proposed c3 accepted-deviation set is explicitly empty:

```json
[]
```

This is a deliberate design decision, not omission and not inheritance. No G1/G1-R deviation—including the historical identifiers D2, D4, D5, D6, D7, D8, D9, and D10—is accepted for foundation-v2 by this design. Such items must be:

1. closed by c3 evidence where they affect the candidate mechanism;
2. classified as excluded/out-of-scope where the scope matrix excludes them;
3. carried as explicit limitations or unresolved blockers where not closed; or
4. treated as immutable historical facts with `credit:none`.

The empty set does not assert that those underlying questions are resolved. In particular, the missing vector partition, missing full scope-matrix evidence, missing migration revalidation, incomplete lineage/signoff/supersession machine validation, and README/provenance limitations remain visible as their own items. A c3 validator must reject silent import of historical deviation objects into `accepted_deviations` and must distinguish an explicit empty array from a missing field.

## E. Migration revalidation precondition matrix

### E.1 State and required harness identity

Execution is `not_attempted` in WI1-R2. Retry-1 is exact-input historical mechanism evidence only and cannot substitute.

Required new runner identity:

- runner id: `fv2-final-migration-mechanism-revalidation-c3-r1`
- harness path: `v29/validation/fv2_migration_revalidation.py`
- authoritative command form: `PYTHONDONTWRITEBYTECODE=1 uv run --offline --frozen python -m v29.validation.fv2_migration_revalidation --run-c3-final`
- canonical result domain: `v29.foundation-v2.migration-revalidation-result.v1`
- fixture-manifest canonical domain: `v29.foundation-v2.migration-fixture-manifest.v1`
- evidence class/credit: `mechanism_evidence` / `credit.class:candidate_input`, `scope:foundation-v2`, `transferable_to_g2_plus:false`
- even a pass is candidate evidence only, never signoff, gate pass, migration authorization, target apply authorization, or current gate credit.

The harness may use versioned private functions inside `v29/migrations.py` because the harness and migration implementation are both scoped and digest-bound. It must not mutate migration source, executable bytes, central catalog files, signed evidence, or the repository during a run. Any harness-local registry adaptation is in-memory test fixture construction only and is not central-catalog registration.

### E.2 Input-freeze preconditions

All must hold before the first cluster is created:

1. `fv2-candidate-worktree-scope-c3-r1` and `fv2-input-bundle-c3-r1` are the active ids; c2 ids/digests are rejected as current identity.
2. Scoped-worktree and input-bundle digests are recomputed twice and agree before execution.
3. The scoped harness file exists, is a regular non-symlink file, and is included in the scoped digest.
4. The validator implementation subset digest is recomputed from the exact c3 implementation paths.
5. A deterministic fixture manifest is generated before cluster creation from immutable fixture definitions embedded in the scoped harness, not loaded from an unscoped mutable file, and its canonical digest is recorded. It must enumerate every case, deliberate fixture mutation, fixture registry construction, expected refusal/success, and durable-write assertion. Once execution starts it is immutable.
6. `pyproject.toml`, `uv.lock`, migration implementation, SQL inputs, harness bytes, fixture definitions, and test dependencies are inside the frozen scoped input or explicitly listed as environment limitations.
7. PostgreSQL tool identity is fixed before cluster creation: at minimum the sha256 of the exact `initdb`, `postgres`, `pg_ctl`, and `createdb` binary bytes used by the run is computed and recorded without exposing their private paths. If those bytes cannot be read or digested, classify `not_attempted`. Because the relocatable PostgreSQL installation is outside the scoped repository, this binary identity remains an explicit environment limitation even when digested.
8. Child environments strip provider keys, secrets, tokens, passwords, authentication material, and PG* connection variables while preserving the necessary offline local execution environment.
9. No network/provider access, live/managed/persistent/manual/production target, reference-SQL-as-migration execution, version 6/7 apply, central-catalog fixture registration, business data, or destructive cleanup of pre-existing objects is present or planned.
10. Output paths do not exist and are opened with no-overwrite semantics. Public output must not contain DSNs, hosts, ports, secrets, private paths, business rows, prompts, content, reasoning, or provider material.
11. After execution, scoped-worktree and input-bundle digests are recomputed again. Any mutation makes the run `not_proven` if it started, or the binding invalid if execution never validly started.

### E.3 Scratch lifecycle preconditions

- Use only run-owned disposable local PostgreSQL clusters beneath a private scratch area such as `v29/.scratch/fv2-c3-migration-revalidation-clusters/<run-id>/`; the exact private path is not copied into public artifacts.
- The cluster root must be absent before creation, not a symlink, created mode `0700`, and never reused. Evidence may be retained in a separate private report root mode `0700` with raw files mode `0600`; cluster/data/socket roots themselves must be removed.
- Use Unix-socket-only PostgreSQL with TCP listening disabled. Socket path UTF-8 length including NUL must be at most 100 bytes; otherwise classify `not_attempted` rather than bypassing the constraint.
- The connected server must report `server_version_num` exactly `180004`; any other value is a precondition failure/`not_attempted`, not a reason to relax the oracle.
- Confirm that the connection target is the created scratch database/socket and not a pre-existing database. Do not record host/port/DSN in public artifacts.
- Data is synthetic only.
- Required lifecycle counts balance for every cluster: create/start/connection-target confirm/stop/destroy. `postmaster.pid` must be absent after stop, the cluster root removed, and cleanup proof recorded before a pass can be considered.
- A positive `apply` cluster may also perform `replay`; each negative case uses its own fresh cluster. The expected shape is therefore six clusters for seven logical cases, but an implementation that uses more fresh clusters is acceptable if every case is isolated and counts balance.

### E.4 Exact positive and negative case matrix

A negative pass means the exact expected refusal class is observed, the refusal is attributable to the orchestrator rather than startup/connection/unrelated failure, and no unintended durable partial write is observed. Deliberate fixture mutations are recorded separately and are not counted as unintended writes.

| case | required fixture/operation | expected result |
|---|---|---|
| `apply` | fresh empty scratch; load the frozen G1 executable registry for versions 1–5; invoke the existing orchestrator apply path | exact versions `[1,2,3,4,5]` apply once in dependency order; ledger rows match names/digests; objects exist; no version 6/7 apply |
| `replay` | same successfully applied positive cluster; invoke apply again | empty apply result `[]`; ledger and object state unchanged; no duplicate object/marker/error |
| `missing_dependency` | fresh scratch; construct a controlled harness-local registry fixture by taking the frozen full registry and omitting version 1 while retaining versions 2–5 and their declarations; invoke apply | exact refusal `missing_dependency` before migration writes; ledger/object state remains empty. This fixture is required because deleting a version-2 marker in the real 1–5 ledger is caught as `partial_marker` before exact missing-dependency behavior. No central catalog mutation or registration occurs. |
| `unknown_version` | apply only version 1 in a fresh scratch to create valid ledger infrastructure, then deliberately insert committed ledger row `(8, '0008_unknown', '0000000000000000000000000000000000000000000000000000000000000000')`; invoke apply | exact refusal `unknown_higher_version`; no writes beyond the deliberate fixture state |
| `digest_mismatch` | apply only version 1, then deliberately commit an update of its ledger digest to the fixed value `0000000000000000000000000000000000000000000000000000000000000000` after first proving that value differs from the real step digest; invoke apply | exact refusal `digest_mismatch`; no writes beyond the deliberate fixture state |
| `object_without_marker` | apply only version 1 and commit, then deliberately delete only the version-1 ledger marker and commit, leaving durable version-1 objects in place; invoke full apply | exact refusal `object_without_marker`; no writes beyond deliberate fixture state. This is the required durable case and is not the same as the built-in `objects_without_marker` test whose injected abort occurs inside the step transaction and rolls back object creation. |
| `marker_without_objects` | apply only version 1 and commit, then deliberately drop a required version-1 object such as `v29_cordis.scopes` with `CASCADE` and commit; invoke full apply | exact refusal `object_missing`; no writes beyond deliberate fixture state |

The case ids in machine output may be prefixed (`MIG-C3-POS-APPLY`, etc.) but the logical case names and expected refusal strings above must be preserved exactly. Cases must not be retried after unknown outcomes. Tool startup failure, PostgreSQL unavailability, connection failure, timeout, or inability to prove cleanup is not a negative pass.

### E.5 Required public machine-output schema shape

The exact implementation may add diagnostic fields, but the canonical result object must contain at least these keys and no forbidden content:

| key | required content |
|---|---|
| `v` | integer `1` |
| `result_kind` | exact string `migration_revalidation` |
| `runner_id` | `fv2-final-migration-mechanism-revalidation-c3-r1` |
| `run_id` | nonempty ASCII run identifier generated before cluster creation and stable across all case/cluster/evidence references |
| `database_policy` | exact string `disposable_scratch_only` |
| `network_policy` | exact string `forbidden` |
| `command` | shell string, argv, cwd `repository-root`, and `PYTHONDONTWRITEBYTECODE:1` environment prefix |
| `input_binding` | c3 scope id, c3 rule id, pre/post scoped-worktree digests, pre/post input-bundle digests, validator implementation digest, mutation state |
| `harness_identity` | harness path, harness sha256, runner source digest basis |
| `fixture_manifest` | fixture-manifest digest, digest domain, generation identity, per-fixture digests/counts; no mutable path required in public output |
| `postgresql` | for a started run, server version string, exact `server_version_num:180004`, sha256 identity of the exact `initdb`/`postgres`/`pg_ctl`/`createdb` binaries used, and scratch isolation facts; for `not_attempted`, explicit null/unavailable fields plus the precondition error; never host/port/DSN/private socket or install path |
| `case_results` | exactly seven logical rows in the fixed matrix order for pass, not-proven, and precondition-not-attempted outcomes alike; each row has case id, type, operation, expected result/refusal, observed result/refusal, pass boolean, deliberate fixture-write digest/count, unintended durable write count, ledger-before/after digests or explicit nulls, cleanup reference or explicit null, and error class |
| `scratch_lifecycle` | per-cluster pseudonymous references plus created/started/confirmed/stopped/destroyed counts, postmaster-pid-absent, cluster-root-removed, aggregate cleanup proof |
| `stdout` / `stderr` | sha256, byte length, embedding status; stderr may be digest-only environment noise |
| `result_classification` | `pass`, `not_proven`, or `not_attempted` |
| `exit_code` | `0` only for pass, `1` for started-but-not-proven, `2` for precondition/not-attempted |
| `limitations` | host/toolchain non-hermeticity and all boundary non-claims |
| `credit_emitted` | literal `false` |

The canonical result digest is computed under `v29.foundation-v2.migration-revalidation-result.v1` over that object excluding the digest field. Raw evidence may contain additional private operational detail only inside the private mode-0600 evidence root; public packaging references its sha256 without copying forbidden content.

### E.6 Abort and classification conditions

Classify `not_attempted` before execution when any input freeze, harness, fixture, scratch isolation, output no-overwrite, or safety precondition cannot be met. Classify `not_proven` when execution starts but any case mismatches, evidence is incomplete, input mutation occurs, cleanup is unbalanced, forbidden target/content is detected, or durable-write provenance cannot be established. Abort immediately without retry when:

- a scoped input is missing, unreadable, symlinked, duplicated, escaped, excluded, or mutates;
- the harness or fixture manifest digest cannot be fixed before cluster creation;
- scratch root is pre-existing/non-empty/symlinked, the socket path exceeds the limit, or the target cannot be proven disposable;
- PostgreSQL binaries are absent or server identity cannot be validated;
- any case is missing, duplicated, extra, or returns an unrelated error;
- any reference SQL execution, version 6/7 apply, central-catalog registration, network/provider access, live target access, or production/managed/persistent/manual target mutation is requested or observed;
- cleanup fails, `postmaster.pid` remains, or the cluster root cannot be removed;
- public output would contain forbidden private/sensitive content.

## F. Static-validation evidence/domain separation design

C-2 generated useful static-validation artifacts, but the shared helper wrote evidence ids beginning `c2-regression-...` and used the single canonical result domain `v29.foundation-v2.ordinary-regression-result.v1` even when `evidence_class` was `static_validation`. That is a c2 historical limitation, not proof that static validation is ordinary regression. The c2 artifacts must remain byte-identical and may be referenced only within that limitation.

For new c3 evidence:

| evidence kind | id prefix/example | canonical result domain | evidence class |
|---|---|---|---|
| ordinary regression | `c3-ordinary-regression-<runner-id>` | `v29.foundation-v2.ordinary-regression-result.v1` | `current_regression` or schema-consistent historical regression for historical behavior |
| static validation | `c3-static-validation-<runner-id>` | `v29.foundation-v2.static-validation-result.v1` | `static_validation` |
| migration revalidation | `c3-migration-mechanism-revalidation` | `v29.foundation-v2.migration-revalidation-result.v1` | `mechanism_evidence` |

The canonical result object should also carry an explicit `result_kind` (`ordinary_regression`, `static_validation`, or `migration_revalidation`) so id, class, kind, and domain can be cross-checked. WI2 must implement evidence-class-aware result-domain selection for c3 rather than retrofitting c2. Validation must fail closed for:

- static-validation evidence using the ordinary-regression result domain;
- ordinary regression evidence using the static-validation result domain;
- migration mechanism evidence using either ordinary/static domain;
- evidence id/class/domain mismatch;
- nonzero exit represented as success;
- c2 evidence ids or c2 input digests presented as current c3 evidence.

## G. Scope-matrix row inventory explanation

The canonical 17-row source is the fenced section in `docs/reviews/v29-g1r-scope-matrix-snapshot-2026-12-15.md`, digest `a2a3c2acf0d4d8934773eb79b549bae23309ab090fefa60fcdd260d96543e460`. The companion JSON is authoritative for the detailed machine-readable row inventory. Summary:

| row | inclusion status | c3 coverage disposition | current observation |
|---:|---|---|---|
| 1 data-driven migration catalog/registry | included | final-candidate-required | contracts ordinary regression exists but is c2-bound; migration revalidation not attempted |
| 2 sparse ledger/dependency topology | included | final-candidate-required | ordinary sparse negatives exist but exact controlled fixture set is absent |
| 3 profile/evidence separation | included transitional | new | schema/profile envelope statically validated; foundation-v2 vector/payload missing |
| 4 versioned stub policy | included | ordinary | correct evidence kind is contracts regression; requires c3 rerun/rebind |
| 5 frozen runner registry | included | ordinary | correct evidence kind is g1-vector-runner regression; requires c3 rerun/rebind |
| 6 session G1/G1-R profiles | included | ordinary | both session runners exist; require c3 rerun/rebind and structural-only labeling |
| 7 contract/companion validator tests | included | ordinary | contracts runner exists; requires c3 rerun/rebind |
| 8 G1 vector runner regression gate | included | historical-only plus ordinary runner mechanics | results must be `historical_regression`/credit none; no foundation-v2 credit |
| 9 Cordis four Protocols | included | ordinary | structural session evidence is appropriate; no business implementation proof |
| 10 README | included | docs-only/unbound | digest drift represented; no row-specific machine closure |
| 11 G1-R review artifacts | included | historical-only/docs-only/unbound | scoped bytes exist but no row-complete binding; never close deviations |
| 12 `schema_v2.sql` | excluded | excluded | remain uncovered except exclusion-still-holds evidence |
| 13 G2 business implementation | excluded | excluded | remain uncovered except exclusion-still-holds evidence |
| 14 signed schema/contract business semantics | excluded modification | excluded | historical/regression inputs only; no modification coverage except exclusion evidence |
| 15 runtime business implementation | excluded | excluded | structural session checks are not implementation coverage |
| 16 Wasm artifact/executor | excluded | excluded | no v6/v7 apply, no 0006 amendment; exclusion evidence only |
| 17 production/manual target modification | excluded | excluded | final migration harness can supply scratch-only boundary evidence, but row remains excluded |

Interpretation rules:

- `ordinary` does **not** mean already closed. It means the existing runner is the right kind of evidence but must be rerun/rebound to frozen c3 input and mapped into the 17-row package.
- `new` means new c3-specific machine evidence or a new evidence-backed artifact is required.
- `historical-only` rows may prove non-regression or provenance but never current foundation-v2 credit.
- `final-candidate-required` rows cannot close without the controlled final migration revalidation in Section E.
- `docs-only` rows require exact byte binding plus explicit non-signoff/non-credit semantics; prose alone is not executable proof.
- `unbound` rows currently lack a digest-bound machine row even if the files are scoped.
- `excluded` rows are not coverage gaps to be filled behaviorally. The full matrix package should represent them only with exclusion-still-holds evidence or an explicit absent/not-applicable boundary result.

### G.1 Minimum machine package shape

WI2 should package the full matrix as one closed canonical object with package digest domain `v29.foundation-v2.scope-matrix-regression-package.v1`. This is a c3 packaging object, not a new vector/coverage payload and not a credit artifact. The proposed static validation command is `PYTHONDONTWRITEBYTECODE=1 uv run --offline --frozen python -m v29.validation.fv2_validator validate-c3-scope-matrix`, implemented inside the already scoped `v29/validation/fv2_validator.py`/`fv2_core.py` implementation surface; no additional scope-matrix runner source path is required. Required top-level keys are `v`, `package_id`, `canonical_scope_matrix`, `input_binding`, `row_count`, `rows`, `evidence_refs`, `unresolved_items`, `credit_emitted`, and `package_digest`; additional keys are forbidden unless the WI2 validator is updated in the same input revision. Requirements:

- `v:1`; `package_id` unique for the c3 revision; `row_count:17`; `credit_emitted:false`.
- `canonical_scope_matrix` binds snapshot path, current whole-file sha256, canonical section sha256 `a2a3c2acf0d4d8934773eb79b549bae23309ab090fefa60fcdd260d96543e460`, and the digest-rule description.
- `input_binding` binds c3 scoped-worktree/input-bundle digests and rejects c2 identity as current.
- `rows` is exactly the 17 rows in canonical order. Each row carries row number/id/title, inclusion status, disposition classifications, evidence reference list, row status (`covered`, `boundary_evidence_only`, `historical_regression_only`, `docs_only`, `unbound`, `not_proven`, or `excluded`), and limitations. Missing, duplicate, extra, reordered, or misclassified rows fail closed.
- `evidence_refs` must use schema-valid evidence classes/credit classes. Historical rows carry `historical_regression`/credit none; static rows carry `static_validation`/candidate input; ordinary rows carry `current_regression`/candidate input; migration rows carry `mechanism_evidence`/candidate input.
- Excluded rows may reference only boundary/exclusion-still-holds evidence and must not be marked `covered` in the behavioral sense.
- `package_digest` is the domain-separated canonical digest excluding that field. The object must not reference its own digest, the evidence-index digest that references it, signoff, or supersession rows.

## H. Implementation handoff checklist and insufficiency conditions

### H.1 WI2 checklist

1. Create new WI2-owned c3 inventory/runner-inventory revisions; do not overwrite c2 artifacts, C-1 skeletons, WI1-R2 files, or any pre-existing non-WI2 artifact.
2. Implement c3 scoped-worktree/input-bundle assembly with the exact ids and additive scope in Section B. Do not call `assemble_c2_input_bundle` as c3 assembly. Preserve c2 compatibility only as historical limited-artifact handling.
3. Create and scope `v29/validation/fv2_migration_revalidation.py` before input freeze if migration closure is attempted. Do not execute migration revalidation merely as part of implementation static validation.
4. Add `fv2-signoff-v1.schema.json` and `fv2-supersession-index-entry-v1.schema.json` plus local-registry/static negative validation if schema closure is attempted. Do not instantiate signoff/supersession artifacts.
5. Implement class-aware c3 evidence ids/result domains as in Section F, while leaving c2 bytes untouched.
6. Implement the explicit empty accepted-deviation decision from Section D.
7. Keep `foundation-v2-vector-partition` missing/blocking. Do not implement a lane-based or G1-derived partition as final evidence.
8. Implement derived historical-lineage representation exactly as a derived object; do not invent a v1 machine manifest digest or copy private receipt/coverage bytes/paths.
9. Implement the 17-row scope-matrix package according to the companion row inventory, including distinct treatment of included, historical-only, docs-only/unbound, and excluded rows.
10. Regenerate ordinary regression and static-validation evidence only after final c3 input freeze; c2-bound outputs are stale for c3.
11. Validate all output writes with no-overwrite semantics and run mutation checks before/after long-running commands.
12. Update offline regression tests so schema validation, digest direction, non-file keys, evidence-class/credit consistency, duplicate/path/symlink/mutation rejection, static/domain separation, lineage direction, signoff/supersession shape, and scope-matrix packaging negatives fail closed.

### H.2 WI3 checklist

1. Perform final migration mechanism revalidation only after every Section E precondition is met; otherwise record `not_attempted`.
2. If the run starts but any case, cleanup, fixture, input integrity, or evidence requirement fails, record `not_proven`; never count unrelated errors as negative passes.
3. Revalidate ordinary and static runners against the final frozen c3 input set and reject c2 input bindings as current evidence.
4. Validate row count exactly 17, canonical section digest equality, per-row evidence disposition, exclusion boundaries, and absence of duplicate/missing/extra rows.
5. Validate the c3 manifest, acceptance package, evidence index, non-file keys, negative matrix, lineage representation, and digest-direction graph directly against the new c3 artifact paths.
6. Preserve `credit_emitted:false` and all non-claims. WI3 evidence must never be labeled signoff, gate pass, owner approval, current gate credit, G2+ credit, production approval, or migration authorization.

### H.3 Abort/insufficiency conditions

Stop and leave the relevant item `missing`, `not_attempted`, or `not_proven` if any of the following occurs:

- required c3 implementation inputs are absent, so the 88-path closure scope cannot be assembled;
- vector/payload closure is requested but no direct foundation-v2 executable vector evidence exists;
- migration fixture/harness identities cannot be frozen before execution;
- exact `missing_dependency` or durable `object_without_marker` fixtures cannot be constructed as designed;
- scratch isolation, cleanup proof, or no-overwrite evidence handling cannot be proven;
- a row inventory entry cannot be mapped without inflating excluded/docs-only/historical material into current proof;
- signoff/supersession schema implementation would require instantiating a signoff artifact or creating a digest cycle;
- any input mutates during packaging or execution;
- any validation requires network/provider access or a live/managed/persistent/manual/production target.

Final controlling statement: this WI1-R2 design closes the *input-definition questions* needed for WI2 planning, but it does not close foundation-v2 acceptance. The vector partition remains missing/not_proven, migration revalidation remains not_attempted, the full scope-matrix evidence package remains missing, and no credit or gate pass is emitted.
