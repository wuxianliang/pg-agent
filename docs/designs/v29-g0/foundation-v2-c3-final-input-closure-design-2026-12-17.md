---
id: foundation-v2-c3-final-input-closure-design-2026-12-17
type: design-input-inventory
status: wi1_design_only_non_evidence
date: 2026-12-17
credit_emitted: false
---

# Foundation-v2 Session C-3 final input closure design (WI1)

## 1. Purpose and controlling boundary

This report is the Session C-3 WI1 design/inventory deliverable. It reconciles the C-2 candidate-packaging gaps and defines the c3 input revision well enough for WI2 implementation and WI3 final validation. It is not a candidate package, evidence artifact, signoff artifact, authorization artifact, or gate decision.

WI1 performed no network or provider access, no database connection, no migration revalidation, no retry-1 rerun, no git mutation, no owner signoff, and no credit emission. `credit_emitted:false` remains controlling for this report and all companion inventory/design JSON files.

WI1 did **not** create the future candidate objects:

- `v29/validation/candidate/foundation-v2-candidate-manifest.c3-r1.json`
- `v29/validation/candidate/g1r-mechanism-acceptance-input.c3-r1.json`
- `v29/validation/candidate/recomputable-evidence-index.c3-r1.json`

Those objects remain WI2/WI3 outputs and must be written as new revisions, never by overwriting skeletons or c2 artifacts.

## 2. Companion machine-readable design inputs

The following files were created by WI1. They are deterministic JSON design/inventory inputs, not evidence. They are excluded from the scoped-worktree digest because they are c3 rule-construction outputs; WI2 must pin their raw SHA-256 values outside the scoped bundle in implementation/packaging metadata.

| path | bytes | raw sha256 | mode | intended role |
|---|---:|---|---|---|
| `v29/validation/candidate/c3-input-inventory.r1.json` | 61081 | `73de43195ad0192c9bdcb6436fa0ba59a5fb71610b1fb3ccf68d0d3a83c8f3ec` | `0600` | c3 scope/input-bundle rule input; not scoped input |
| `v29/validation/candidate/c3-scope-matrix-row-inventory.r1.json` | 19286 | `36e63795a98065e3eb1a8a944e9dac7d919bc4e717e45abd46713cead9aa4bc3` | `0600` | schema/design input; not scoped input |
| `v29/validation/candidate/c3-migration-revalidation-preconditions.r1.json` | 8960 | `d1872847b8aa11fd95a3bd2597dc0ebda01f6d077918a794498508d37dc6a58f` | `0600` | schema/design input; not scoped input |
| `v29/validation/candidate/c3-accepted-deviation-design.r1.json` | 5721 | `75100d5baa5ce34dc652342b3625f3524dc9aef6113be458417e739bb0e04af5` | `0600` | schema/design input; not scoped input |
| `docs/designs/v29-g0/foundation-v2-c3-final-input-closure-design-2026-12-17.md` | recorded after write | recorded after write | `0644` | human/machine design contract; not scoped input |

The markdown report cannot contain its own final digest without self-reference. The final response for WI1 records the report digest externally.

## 3. c3 scope/input-bundle revision

### 3.1 New identifiers

- scoped-worktree scope id: `fv2-candidate-worktree-scope-c3-r1`
- input-bundle rule id: `fv2-input-bundle-c3-r1`
- scoped-worktree digest domain: `v29.foundation-v2.scoped-worktree.v1`
- input-bundle digest domain: `v29.foundation-v2.input-bundle.v1`
- digest kind: `derived_set`

No c3 scoped-worktree digest or input-bundle digest is computed in WI1. WI2 must implement the revision and recompute both from disk. The c2 values remain historical facts only:

- c2 scope id: `fv2-candidate-worktree-scope-c2-r1`
- c2 input-bundle rule id: `fv2-input-bundle-c2-r1`
- c2 scoped-worktree digest: `054d556512de6ab7f0de984b5d78fa0243d1034d332c1119e97f4d2b720d8bf4`
- c2 input-bundle digest: `2fde07a710266cb063c2fc302ace1457d894018b421feb15d8e8e41e2d7a282d`

A c3 validator or package must reject those c2 identifiers/digests if presented as current input identity. They may occur only in explicitly labeled superseded/historical/provenance fields. Any c2-bound evidence row is stale for c3 even if the command bytes or stdout happen to be unchanged.

### 3.2 Allowlist changes relative to c2

The c2 scoped allowlist had 80 paths. The c3 design allowlist has 85 paths. No c2 path is removed.

Added historical/provenance paths:

1. `docs/designs/v29-g0/foundation-v2-input-bundle-digest-rules-2026-12-17.md` — frozen C-2 rule document used for stale-c2 rejection and revision provenance.
2. `docs/reviews/v29-fv2-candidate-packaging-session-c2-report-2026-12-17.md` — frozen public C-2 gap/closure report.
3. `docs/reviews/v29-g0-signoff-package.md` — historical owner-signoff document needed as exact source bytes for the derived foundation-v1 lineage representation.
4. `v29/validation/candidate/c2-input-inventory.r1.json` — frozen C-2 WI1 input inventory, explicitly positive-selected despite the candidate-output exclusion.
5. `v29/validation/candidate/c2-runner-interface-inventory.r1.json` — frozen C-2 WI1 runner inventory, explicitly positive-selected despite the candidate-output exclusion.

Four existing rows required metadata correction because the C-2 WI1 inventory preserved pre-correction source hashes while C-2 package generation correctly hashed current bytes:

- `v29/tests/test_fv2_validation.py`
- `v29/validation/fv2_core.py`
- `v29/validation/fv2_validator.py`
- `v29/validation/schemas/fv2-g1r-mechanism-acceptance-input-v1.schema.json`

The c3 inventory stores diagnostic current byte hash and size metadata for every one of the 85 current pre-WI2 paths; authoritative packaging must re-read bytes rather than trusting that metadata after WI2 edits. WI1 verified that every allowlisted path exists, is a regular non-symlink file, has no duplicate path, is UTF-8 sorted, and matches the recorded SHA-256 and byte length. These 85 paths are the base allowlist, not a claim that WI2 implementation is already frozen. Before final c3 digest freeze, WI2 must positive-add the required new schema/harness files named in the machine inventory: `fv2-historical-lineage-v1.schema.json`, `fv2-owner-signoff-v1.schema.json`, `fv2-supersession-index-entry-v1.schema.json`, and `v29/tests/fv2_final_migration_revalidation_harness.py`. Any additional new implementation, schema, or harness path requires an explicit c3-plus inventory revision rather than silent insertion.

### 3.3 Candidate-directory exclusion treatment

Generated files under `v29/validation/candidate/` remain excluded by default. The only positive-selected candidate-directory inputs are:

- the three frozen C-1 non-evidence skeletons already present in the c2 scope; and
- the two frozen C-2 WI1 inventory files listed above.

All c2 candidate-package/evidence outputs, all c3 design/inventory files, all c3 evidence outputs, and all future candidate revisions remain outside the scoped-worktree digest. This avoids self-reference and prevents downstream outputs from becoming inputs to their own bundle. External fixed identities may still be referenced in clearly labeled provenance fields without double counting repository-covered bytes.

### 3.4 Logical input bundle

The initial logical input set remains the scoped worktree plus explicitly fixed/unrecomputability-marked external historical identities:

1. `worktree/scoped-c3-r1` — design state deferred/not assembled in WI1; final packaging requires a recomputed `fixed` digest.
2. `evidence/mig-dryrun-retry-1-raw-evidence` — `unrecomputable`, sha256 `7d9ed7a9f102b10ac7dc681b2923cb93cc831435e33f295f3c986715b164a0e9`.
3. `evidence/mig-dryrun-retry-1-harness` — `unrecomputable`, sha256 `19ea5079780854a622a8d5cb49997368b6b89b8af822284e3b943319dab7bf4a`.
4. `evidence/g1r-v3-receipt-historical` — fixed external historical identity sha256 `6c5b78b15c24c5bd566f4a7e4753e8a772fd7d13b95ce5de5daa1d10d25e5ee1`; credit none.
5. `evidence/g1r-v3-coverage-historical` — fixed external historical identity sha256 `9d0f7ebe7129dac62370f6cce62daa5d519487cefd629ee1d4cb1d7d701d09c0`; credit none.

`fixed` for the two G1-R v3 identities means only that their digest identities are fixed historical inputs. It does not mean their private bytes are locally recomputable or that they are current foundation-v2 evidence. Retry-1 raw evidence is now consistently carried as `unrecomputable` in c3 design rather than relying on the c2 packaging-time correction.

The repository-covered logical artifact keys remain:

- `v29/migrations.py#0005_runtime_projection` — embedded-step digest `b66f29b80fe7c7615abcc518c9efc1dedcc5e324a135322fd5430cd9711e1440`
- `docs/reviews/v29-g1-conformance.md#section10-schema-text` — delimited-section digest `0b08853e97862c0a99b6634c309f6af6564682d5bfeb5e3685fe04a9eda81246`
- `docs/reviews/v29-g1r-scope-matrix-snapshot-2026-12-15.md#canonical-section` — canonical-section digest `a2a3c2acf0d4d8934773eb79b549bae23309ab090fefa60fcdd260d96543e460`

These logical keys are never independent input-bundle entries. Their containing repository bytes are represented once through the scoped-worktree digest where applicable.

### 3.5 Re-entry recomputation requirements

Before every c3 packaging, validation, or evidence-generation command, WI2/WI3 must:

1. recompute the scoped-worktree digest twice and require equality;
2. recompute the input-bundle digest twice and require equality;
3. verify the raw sha256 of this report and the four c3 JSON design inputs against the values pinned in WI2 implementation metadata;
4. recompute the validator implementation subset digest from the exact current implementation input paths;
5. after the command, recompute the same identities and reject the run if anything changed; and
6. treat any mutation as `not_attempted` if execution never validly started, or `not_proven` if it started but input integrity cannot be proven.

## 4. Gap closure dispositions

| gap | c2 state | c3 WI1 disposition | final acceptance consequence |
|---|---|---|---|
| vector partition / receipt-coverage payload | missing | **not frozen in WI1**; authoritative basis is insufficient, so the state remains explicit `missing`/`not_proven` with exact missing decisions encoded in `c3-input-inventory.r1.json` | still blocking until an explicit future payload/partition design decision exists and final evidence executes |
| accepted-deviation set | missing | closed **as design input** by an explicit empty accepted-deviation set | packaging implementation still required |
| full scope-matrix rows / regression coverage | missing | exact 17-row classification inventory created | still blocking until machine evidence package exists |
| final-candidate migration revalidation | not attempted | exact precondition/case matrix created; no execution performed | still blocking and must run after final input freeze |
| historical lineage representation | missing | derived historical representation designed; no invented v1 machine manifest digest | implementation artifact still required |
| signoff/supersession machine schemas | missing | schema shapes and digest direction designed | WI1 creates no signoff/supersession artifact |
| README digest drift | stale preserved | bind current sha256 `61060169a8c54105333ff1206591f54ceece08af2d8a065de3aeef9bb8be10b2`; keep old C0 digest only as stale provenance | no accepted deviation needed if c3 consistently binds current bytes |
| retry-1 harness/raw evidence | unrecomputable preserved | both are historical unrecomputable identities; never final evidence | final migration revalidation remains mandatory |
| static-validation naming/domain separation | open limitation | c3 uses distinct static-validation and ordinary-regression evidence names/domains; c2 bytes not retrofitted | prevents future conflation |

## 5. Scope-matrix row inventory decision

The canonical scope-matrix section remains digest `a2a3c2acf0d4d8934773eb79b549bae23309ab090fefa60fcdd260d96543e460`. The containing file digest is `3ff29dcdd44d9cf71cd9fce1c7f26b1efa8332980f01149bf149fec72df2ecc9`; the file-level difference from the older snapshot-file digest is governance prose outside the canonical section and is not the scope binding.

`c3-scope-matrix-row-inventory.r1.json` classifies all 17 rows. Counts:

| classification | count |
|---|---:|
| already covered by ordinary regression rows | 7 |
| needs new rows/evidence | 5 |
| historical-only | 2 |
| final-candidate revalidation required | 3 |

Important interpretation rules:

- “Already covered” does not mean final proof is already available. It means no new specialized evidence design is needed beyond rerunning and rebinding the ordinary regression rows to frozen c3 input.
- Exclusion rows are not automatically closed by absence. They need explicit exclusion evidence or final-run boundary proof.
- `G1 vector runner regression gate` and `G1-R review artifacts` are historical-only. They can be digest-bound and regression-checked, but they cannot become foundation-v2 current proof or credit.
- Rows 1, 2, and 17 require final migration revalidation because they concern migration mechanism behavior or the scratch-only target boundary.

## 6. Vector partition and receipt/coverage payload decision

There is **not** enough authoritative evidence/design basis in WI1 to freeze a final foundation-v2 vector partition or receipt/coverage payload. The foundation baseline requires a new vector partition/coverage domain and forbids reuse of G1 `5/8/35` as credit, but it does not define the final vector universe, the exact credit-bearing rows, the partition arithmetic, or the exact receipt/coverage payload contract. The candidate-artifact schema design explicitly leaves this payload as an unresolved extension point. Batch-1 `FV2-*` and `G1R-*` labels are verification/check subscopes; they are not, by themselves, an authoritative credit-bearing vector partition. Treating them as one would be invention rather than reconciliation.

Therefore WI1 creates no `c3-vector-coverage-design.r1.json` and encodes the state as explicit `missing`/`not_proven` in `c3-input-inventory.r1.json`. The missing decisions/evidence are exactly:

1. an explicit foundation-v2 vector universe and partition rule identifying which validation/evidence rows are credit-bearing candidate-input rows, which are historical-only, and which are excluded future scope;
2. an exact receipt payload contract with required fields, row keys, status enum, closure arithmetic, provenance binding, and anti-credit-transfer rules;
3. an exact coverage payload contract with row-level evidence references, full scope-matrix integration, exclusion states, and cross-field closure rules;
4. validation rules separating prerequisite evidence from owner signoff/current gate credit and forbidding G2+ transfer; and
5. final c3-bound execution evidence only after that payload design is actually frozen.

Until those exist, `foundation-v2-vector-partition` remains a blocking unresolved item. A c3 package must not infer a partition from G1 `5/8/35`, G1-R v3 artifacts, ordinary regression command grouping, or batch-1 verification subscope labels.

## 7. Accepted-deviation decision

The c3 candidate accepted-deviation set is explicitly empty:

- accepted-deviation set id: `fv2-c3-accepted-deviations-empty-r1`
- accepted deviations: `[]`
- decision state: `explicit_empty_set_not_silent_inheritance`

No inherited G1/G1-R deviation is silently accepted. Relevant items must be closed by c3 evidence, represented as historical-only/out-of-scope, recorded as explicit limitations, or remain unresolved/blocking. In particular:

- G1R-DEV-05 remains close-or-block: `5/8/35` is forbidden as foundation-v2 credit, and no replacement partition is frozen in WI1.
- G1R-DEV-04 and future schema/version-7 questions are excluded future scope requiring exclusion evidence, not accepted deviations.
- G1R-DEV-06 and G1R-DEV-07 are intentional structural/type-skeleton scope shapes, not proof of runtime business implementation.
- D9/D10 are close-or-block items: signoff/lifecycle schema closure and execution coverage must be implemented or final acceptance remains blocked.

## 8. Final migration revalidation design

`c3-migration-revalidation-preconditions.r1.json` is a design-only matrix. Execution remains `not_attempted` in WI1.

Required positives:

- `apply`
- `replay`

Required fail-closed negatives:

- `missing_dependency`
- `unknown_higher_version`
- `digest_mismatch`
- `object_without_marker`
- `object_missing` for marker-without-objects

A negative pass means the exact expected refusal class is observed and no unintended durable partial write occurs. Startup failure, connection failure, unrelated errors, or inability to start scratch PostgreSQL are not negative passes.

Mandatory safety/input conditions include frozen c3 input digests, a scoped harness implementation at `v29/tests/fv2_final_migration_revalidation_harness.py` (to be created by WI2; scratch-only or unavailable harness bytes are forbidden), deterministic synthetic fixture binding, validator implementation digest binding, private scratch root, synthetic data only, Unix-socket-only disposable PostgreSQL, environment scrubbing, balanced cluster create/start/confirm/stop/destroy lifecycle, raw evidence mode `0600`, cleanup proof, root removal, and post-run input recomputation. Forbidden operations include network/provider access, managed/persistent/manual/production target access, reference SQL execution as migration, version 6/7 apply, central-catalog registration of synthetic fixtures, destructive cleanup, implementation mutation during the run, retry of unknown outcomes, and capture of DSN/host/port/secrets/private paths in public artifacts.

The result digest domain for c3 migration revalidation is `v29.foundation-v2.migration-revalidation-result.v1`. Its evidence id and helper/domain names must remain distinct from ordinary regression evidence.

## 9. Static-validation and ordinary-regression naming/domain separation

C-2 reused ordinary-regression helper/result naming for several static-validation artifacts. That is a historical packaging limitation; WI1 does not byte-retrofit c2 artifacts.

For c3:

- validator/regression matrix evidence uses ordinary regression naming such as `c3-ordinary-regression-*` and the ordinary regression result domain `v29.foundation-v2.ordinary-regression-result.v1`;
- offline schema/artifact/non-file/static validation evidence uses static naming such as `c3-static-validation-*` and a distinct result domain, recommended `v29.foundation-v2.static-validation-result.v1`;
- migration revalidation uses `c3-migration-mechanism-revalidation.c3-r1` and domain `v29.foundation-v2.migration-revalidation-result.v1`;
- evidence ids, runner ids, canonical result domains, and evidence classes must all agree; a static validation row must not be labeled as a rerun of an ordinary command merely because the same subprocess invocation is used.

## 10. Historical lineage representation

Foundation-v1 has no machine baseline manifest in the foundation-v2 schema family. Therefore WI1 must not invent a v1 manifest digest. The designed representation is a derived canonical historical lineage object:

- representation kind: `derived_historical_lineage_not_original_machine_manifest`
- digest domain: `v29.foundation-v2.historical-lineage.v1`
- baseline id: `v29-foundation-baseline-v1`
- historical exact candidate commit: `0da92b06cc3829346d19d0d81b1d8bbf3fac3eb5`
- owner-signoff document: `docs/reviews/v29-g0-signoff-package.md`, sha256 `91c201990467ed13dde06ef9f639229837d634642978eebbf96d7a858b8bbb48`
- final v2 receipt sha256: `d98acfb98c025f3a485452880159b6a05bd81151541ab2ad0809415a86238620`
- final v2 coverage sha256: `5971b4d84dba3e84cb5f786139e7fa6ce8bdb926aed416a2349f41662a8ce63e`
- vector execution sha256: `098f6db7d7d767a252cc9df6ca4238f95e0a41b8984847f93e0448cf64287039`

The future foundation-v2 manifest lineage entry uses `reference_kind:"historical_baseline"` and the derived canonical digest, with a note explicitly saying no original v1 machine manifest exists. Private receipt/coverage paths and bytes must not be copied into public artifacts. Historical owner signoff remains valid only in its exact historical scope and does not transfer to foundation-v2 or G2.

## 11. Signoff and supersession schema treatment

WI1 designs but does not create signoff or supersession artifacts.

Proposed owner-signoff schema:

- path: `v29/validation/schemas/fv2-owner-signoff-v1.schema.json`
- schema id: `v29-foundation-v2-owner-signoff-v1`
- domain: `v29.foundation-v2.owner-signoff.v1`
- artifact kind: `owner_signoff`
- required subject digests: baseline manifest, receipt, coverage, acceptance input package, and recomputable evidence index
- decision enum: `approved_exact_scope` / `rejected_exact_scope`
- `credit_emitted` constant false

Proposed supersession-index-entry schema:

- path: `v29/validation/schemas/fv2-supersession-index-entry-v1.schema.json`
- schema id: `v29-foundation-v2-supersession-index-entry-v1`
- domain: `v29.foundation-v2.supersession-index-entry.v1`
- artifact kind: `external_append_only_supersession_index_entry`
- statuses: `active`, `superseded`, `withdrawn`, `rejected`
- inconsistency rule: fail closed when manifest creation lineage and external operational status disagree
- `credit_emitted` constant false
- entry identity digests are computed externally over complete append-only entries, never embedded as self-digests; `previous_entry_digest` is null only for the first entry and otherwise must exactly match the preceding entry

Digest direction remains one-way:

```text
baseline manifest -> receipt/coverage/evidence/acceptance/evidence-index -> owner signoff -> external supersession index
```

No pre-signoff artifact may reference signoff or supersession artifacts. Multi-baseline validation must reject wrong direction, cycles, duplicate baseline ids, missing signoff references, cross-version substitution, and inconsistent external status.

## 12. Environment and recomputation limitations

The scoped digest is repository-relative. It does not capture host OS, Python executable, uv executable, installed wheel contents, pgembed/PostgreSQL binaries, process environment, network state, time, or private evidence bytes. Those facts must be explicit limitations or non-scoped execution facts. They must not be silently treated as hermetic closure and must not become accepted correctness deviations.

Independent review must use the c3 scoped-worktree/input-bundle digests plus pinned design-input hashes, not git commit/tree alone. `g1r_input.git_commit` and `git_tree` remain fixed historical G1-R upstream identity and are complementary to, not interchangeable with, the current scoped worktree/input-bundle digests.

## 13. WI2/WI3 implementation instructions

WI2 should implement, without overwriting c2 or c1 artifacts:

1. c3 scope/input-bundle computation using `c3-input-inventory.r1.json` and the new ids;
2. rejection of c2 input ids/digests as current identity;
3. c3 evidence generation with separated static-validation, ordinary-regression, and migration-revalidation names/domains;
4. explicit `missing`/`not_proven` vector-partition/payload packaging using `vector_payload_basis_assessment` in `c3-input-inventory.r1.json`; do not invent a replacement partition;
5. explicit empty accepted-deviation packaging according to `c3-accepted-deviation-design.r1.json`;
6. full scope-matrix machine packaging using all 17 rows in `c3-scope-matrix-row-inventory.r1.json`;
7. derived historical lineage representation and validation;
8. owner-signoff and supersession schema definitions/validation as schema work only, with no actual signoff artifact unless separately instructed later; and
9. new c3 candidate package objects only after exact input freeze, while keeping the vector/payload blocker explicit.

WI3 should execute final migration revalidation only after all preconditions in `c3-migration-revalidation-preconditions.r1.json` are met. If preconditions cannot be met, record `not_attempted`; if execution starts but integrity/case/cleanup evidence is incomplete or wrong, record `not_proven`.

## 14. Explicit non-claims

This report does not claim or imply:

- c3 scoped-worktree/input-bundle digest values;
- candidate package completeness or aggregate proof;
- migration mechanism execution;
- owner signoff or human approval;
- foundation-v2 gate pass or current gate credit;
- G2+ credit or transferability;
- authorization for production, managed, manual, live, or persistent target modification;
- authorization for network/provider access;
- reuse of retry-1 as final-candidate evidence;
- reuse of G1 `5/8/35` as foundation-v2 credit;
- acceptance of any inherited deviation; or
- permission to overwrite c1/c2 artifacts, existing evidence, or future c3 outputs.
