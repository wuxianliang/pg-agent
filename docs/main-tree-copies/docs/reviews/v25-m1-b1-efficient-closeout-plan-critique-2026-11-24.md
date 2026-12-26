# v25 M1 B1 efficient-closeout plan critique — 2026-11-24

## Context and scope

This review covers only the requested plan/export comparison and the named worktree checks.

- **P** = `docs/plans/v25-m1-b1-efficient-closeout-plan-2026-11-24.md` in the main checkout.
- **E** = only the GPT-lane baseline in `prompt-exports/oracle-plan-2026-11-24-221256-deep-plan-v25-m1-b1-7177.md:139-445`. The preceding Final Prompt and Selection were not treated as plan content.
- The two §3.6 adjudication transcripts were read as background. Changes deliberately made by R2-Q1/R2-Q2 (manifest identity and retirement before L2) are not criticized merely for departing from E.
- **W** = `/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d`. Unqualified implementation paths below are W-relative. Line numbers are 1-based.
- W was inspected read-only: source/document reads, existence/size checks, file counts, and `git ls-files`. No builds, tests, package execution, Git mutations, or writes in W were performed.

The plan retains much accurate, necessary detail. In particular, the proposed gate name is free, all six catalog casefiles are present with the catalogued sizes, the A2 cache and digest are present, all three mutation anchors match uniquely, and whole-`v25/` classification is feasible at 325 files. The following seams nevertheless prevent the plan from being executed literally as written.

## Findings

### 1. Blocker — the stated keep-set has an immediate retirement break

P:91-94, P:210, P:227, P:254, and P:313 treat the three `m1_b1_{contracts,catalog,reference}.py` files plus `common.py` as the effective keep-set and require imports into retired files to fail. The actual direct import graph is:

| Keep file | Stdlib imports | Project imports |
|---|---|---|
| `v25/harness/m1_b1_contracts.py:6-10` | `hashlib`, `json`, `pathlib.Path` | `v25.harness.common`; `v25.harness.m1_a1_identity.require` |
| `v25/harness/m1_b1_catalog.py:2-7` | `json`, `pathlib.Path` | `common`; `m1_a1_identity.require`; **`m1_b1_identity.{ROOT,CATALOG,pinned}`**; `m1_b1_contracts` |
| `v25/harness/m1_b1_reference.py:6-19,170` | `argparse`, `json`, `os`, `pathlib.Path`, `sys` | six `v24.host` modules; `common`; `m1_b1_contracts.strict_json`; `m1_a1_identity.require` |

`common.py:5-17` and `m1_a1_identity.py:6-13` add only stdlib dependencies beyond the one-way `m1_a1_identity` → `common` edge. No keep file directly imports `m1_b1_build`, `m1_b1_suite`, `m1_b1_mutants`, or `m1_b1_fixture`.

The break is **`m1_b1_identity`**. `m1_b1_catalog.py:10-27,53-54,90-95` actively uses its root, catalog location, and pin validator. Retiring that file with the other B1 harness modules makes the retained catalog fail during import, before replay starts.

Keeping `m1_b1_identity.py` is not a clean no-op either:

- Its import-time closure includes A1/A2/A4 identity (`m1_b1_identity.py:9-12`), and A4 adds A3 (`m1_a4_identity.py:7-10`); those protected A-segment files must then be explicit identity inputs.
- It imports `m1_b1_outer` conditionally in the old `full_python` capture/check branches (`m1_b1_identity.py:340-358`). Ordinary `load_catalog()`/`case_role()` does not execute those branches, so outer retirement does not break normal replay. A syntactic rule that rejects *every* import naming a retired file would nevertheless reject the retained module.

**Correction:** resolve this before signing the revised D §10. The smaller closure is to move the exact `ROOT`/`CATALOG`/`file_record`/`pinned` behavior (`m1_b1_identity.py:14-17,44-58`) into the new gate or a small retained input-pin module and update `m1_b1_catalog.py:6`; test path rejection, symlink rejection, size/SHA mismatch, and stat-drift behavior. The alternative is to retain `m1_b1_identity.py` and its A-segment closure explicitly, while making the import check reachability-aware or removing the obsolete optional outer branches. Leaving the current three-file keep-set unchanged is disproven by the code.

### 2. Blocker — “six private casefiles” is not the loader’s complete private-input closure

P:93, P:102, P:131, and P:221 make the six `catalog['casefiles']` entries the named private corpus inputs. Those files are necessary but not sufficient for the retained loader:

- `load_catalog()` also calls `load_ref()` for `authority`, `coverage`, and `matrix`, and reads `page_bases`, `leaf_mutations`, and `leaf_original_expected` (`m1_b1_catalog.py:15-29`). Their pinned paths and hashes are in `b1_input_catalog.json:170-215,1545-1564`.
- The RESOURCE.004 role additionally pins the authority file, `docs/reviews/v25-m1-helper-resource-clarification-2026-11-09.md`, and `prompt-exports/v25-m1-b1-caller-profiles-20261110-01/RESOURCE004-PROVENANCE-final.json` (`m1_b1_catalog.py:81-95`). Two of those are beyond the six casefiles and the six additional loader artifacts.

Thus checking only the six casefiles can produce a “complete” manifest while bytes that determine case membership, expected responses, leaf expansion, closure checks, and the diagnostic role remain unbound. Presence of the six files also does not prove that the loader can run.

**Correction:** generate the private-input manifest from every actual `load_ref()`/`pinned()` reference, with role and authority provenance, rather than equating private input with `catalog['casefiles']`. Include the resolution and corrected-mutant authorities discussed below. Apply a closure-completeness rule to these external inputs, not only to files under `v25/`.

This also exposes one implementation-bearing weakening from E. E:229 explicitly required **approved tree/blob binding for tracked external dependencies and existing digests for evidence files**. P:102 instead lumps the tracked v24 reference closure into “private inputs.” Restore the distinction:

- tracked source dependency: path, approved commit/tree/blob, size, and SHA-256;
- ignored/private evidence: path, size, existing authoritative SHA-256, and the catalog/receipt that authorized it.

Hashing whichever tracked v24 bytes happen to be present is not the same as binding the approved source revision.

### 3. Blocker — the Git retirement and closeout commands contradict their own staging/order requirements

There are two independent defects.

1. **`git rm` does not leave deletions unstaged.** P:104, P:227, P:254, and P:313 require both `git rm -- <file>` and “删除保持未暂存直到 closeout commit.” `git rm` removes the file and stages that deletion immediately. It also conflicts with using `git diff --cached --exit-code` as a clean-index check.

   **Correction:** for the primary no-candidate-commit route, delete only owner-approved exact paths with non-recursive `rm -- <file>` if the deletions must remain unstaged, then stage each deletion during closeout. Alternatively, permit staged deletions and rewrite the index/preflight checks accordingly; do not retain both current requirements.

2. **New files cannot be read from `HEAD` before the closeout commit.** P:98 and P:296 correctly place `HEAD:<path>` verification after closeout, but P:257 moves it before that commit. The new gate and identity manifest are explicitly new and have no candidate commit on the primary route, so `git cat-file blob HEAD:<new-path>` must fail at that point.

   **Correction:** before staging, compare worktree bytes with the receipt; after path-by-path staging, compare staged blobs (`:<path>`) with the receipt; after commit, repeat against `HEAD:<path>`. The displayed verification command must actually hash the blob stream (for example, pipe it to SHA-256), since `git cat-file blob` emits content, not a digest. A post-commit mismatch stops later delivery/push and is reported; it is not hidden by amend.

### 4. High — the uniform mutant algorithm contradicts the corrected PGNUM control

The three SITES strings are accurate, but P:145 and P:179 reduce every mutant to “one baseline case, run the same case on the mutant, and require `compare_one` to raise `ContractError`.” That is not the frozen `pgnum_as_helper` control.

The versioned authority `v25/gate/b1_mutant_control_overlay_20261112.json:1` defines:

- positive `B1.DRAFT03.HELPER.float_1`: `EQUIVALENCE_POSITIVE_NOT_DETECTION`, with normal and mutant comparator exits both **0**;
- negative-zero control-only case: normal comparator exit **0**, mutant comparator exit **1**, with a successful semantic byte difference rather than an arbitrary failure.

The implementation agrees: the mutant positive response must pass `compare_one` (`m1_b1_mutants.py:456-460`), while the separate negative response goes through `pgnum_semantic_mismatch` (`:461-465`). That helper validates both envelopes, requires the mutant result to remain `ok=True`, and only then accepts the semantic mismatch (`:384-393`).

**Correction:** preserve both positive and negative PGNUM roles, both baselines, positive mutant parity, and the negative well-formed success-byte discriminator. Apply the simpler one-case mismatch rule only where the frozen control actually specifies it. Either retain `b1_mutant_control_overlay_20261112.json` and its required legacy references as explicit inputs, or transcribe the entire corrected control into the new frozen manifest with an equivalence proof. The current D §10 revision list (P:210) does not name this overlay as protected.

Two source references also need correction: SITES begins at `m1_b1_mutants.py:13`, with `target_mutation` at `:23-26`; the generic `mismatch` helper is at `:29-36`, not P:58’s `:35-43`. The PGNUM references at `:168-171`, `:197+`, `:414`, and `:488` do hold.

### 5. High — the proposed CLI cannot execute E3 before retirement

P:113-117 defines three phases:

- `replay`: corpus/golden/overlay replay;
- `controls`: the five historical negative controls and positive controls;
- `l2`: the complete set, but only after E4 retirement and candidate freezing.

P:253 and P:312 nevertheless require E3 to complete the 19+3 native tests and all three mutant checks **before E4**, including validation while `m1_b1_mutants.py` is still present. None of the non-acceptance phases exposes native or mutant execution, and the controls example has no build-record input for the required drivers/mutant builds.

**Correction:** either make `controls` run the five controls plus native/mutant preflight, with an explicit build record and evidence directory, or add a non-acceptance `preflight` phase covering the same exact member set as L2. It must return `b1_acceptance=false`, use the same production-path functions as L2, and run before E4. This is not an additional test layer; it makes the already-required E3 executable.

### 6. High — receipt identity and outcome schemas were not reconciled with the manifest route

P:91-106 selects per-path manifest identity and explicitly has no candidate commit. The receipt at P:171 still requires `候选 commit/root tree/v25_tree`. On the primary route there is no candidate commit, and R2-Q1 removed tree OIDs from the acceptance predicate. Leaving these as unconditional required fields either makes receipt issuance impossible or recreates a second identity by the back door.

**Correction:** version the receipt identity variants explicitly. The manifest route should require the manifest SHA-256 and its ordered input identity; base HEAD/root/tree values may be optional provenance only. Candidate commit and candidate tree OIDs belong to the named fallback route. The PASS predicate must name which variant is present and reject mixed or ambiguous identity records.

The outcome mapping is also incomplete. P:171 permits only `status=complete|incomplete`, while P:176-182 distinguishes `FAIL`, `INCOMPLETE`, and `UNVERIFIED`; both semantic failure and interruption use exit 1. Define the machine-readable tuple for every row, for example:

- pass: completed execution, `b1_acceptance=true`, exit 0;
- semantic fail: completed execution, `b1_acceptance=false`, exit 1;
- interrupted/resource-incomplete: incomplete execution, false, exit 1;
- unverified prerequisite: false, exit 2, with the documented cases where no receipt can be written.

An explicit `outcome=pass|fail|incomplete|unverified` is another valid encoding, but the current schema does not say how a consumer distinguishes semantic failure from interruption.

Finally, E:216 required signer, time, and signed-text identity to be linked to the authorization record/final commit. That sentence was lost from P:80, leaving P:171’s “签署输入引用” undefined. Restore a concrete signed-contract record: S/D paths and SHA-256 values, authorization reference, signing time, and signing commit. Editing only S:3 does not remove the need to identify which revised S/D bytes were signed.

### 7. High — OQ1 probes the wrong retained-PG pathname

S:44 and D:113 both name:

```text
/private/tmp/v25-m0-pg-9vt2fhf
```

P:25 and E:161 instead record absence of:

```text
/private/tmp/v25-m0-pg-9vt2qfhf
```

The latter contains an extra `q`. The cited **line numbers** are correct, but the object identifier is not. Both spellings were absent in this review’s path-only check; that does not retroactively make the earlier probe evidence about the S-named runtime, and it does not prove absence of its processes, sockets, or lease holders.

**Correction:** replace the pathname everywhere and rerun OQ1’s same-time checks against the exact S/D object and its associated postmaster/socket/lease evidence. Preserve `observed absent / cleanup provenance unknown`; do not infer cleanup success from either path check.

### 8. High — OQ2’s static-only premise conflicts with S:47

P:24 says the helper-identity modification has had only static checks and `0 runs / 0 cases / exit=null`. S:47 describes the A-window tracked modification as:

> `已 fresh 复验 exit0、59/59`

These could refer to different attempts or different bytes, but the plan does not establish that. Proceeding with a WIP commit message saying “static-only, never run” would contradict the existing contract draft’s provenance.

**Correction:** before the OQ2 commit and before rewriting S §5, match the exact diff SHA to the alleged 59/59 run and locate its receipt. If S:47 is stale or erroneous, record that correction with evidence; if it describes the same bytes, preserve the successful observation and revise the OQ2 rationale. Do not silently erase either claim.

### 9. Medium — D already defines the L0/L1 memory-shaped budgets as scratch, not an unknown metric

P:166 says the measurement object for L0/L1 non-time budgets is unknown and proposes deciding between RSS and storage. D:14-15 explicitly says:

- L0: wall `<10s/family`; **scratch `<100MB`**;
- L1: wall `<10min`; **scratch `<2GiB`**.

Only the byte-unit conversion remains unstated. D’s receipt schema can report `peak_rss_bytes` (D:32-34), but D does not give B1 an L0/L1 RSS hard limit; its explicit fixture RSS cap is L3 (D:17), which B1 does not run.

**Correction:** bind L0/L1 to scratch usage as written and define MB/GiB units explicitly. Report RSS if useful, but do not invent a B1 RSS gate without a contract change. P:176’s generic “内存预算超” should name the actual layer and metric, or be limited to evidence/scratch/floor conditions defined for B1.

### 10. Medium — the new harness’s own failure and crash behavior lacks focused tests

Both E and P test product semantics and five historical controls, but neither defines tests for much of the new parent harness’s own decision logic: unclassified manifest entries, lost/duplicated seed responses, evidence-write failure, timeout escalation, process-group reap, cache drift, receipt readback failure, or the FAIL/INCOMPLETE/UNVERIFIED mapping. A full L2 run is an inefficient and sometimes impossible way to induce these paths safely.

P:176 covers handled SIGINT/SIGTERM/timeout, but neither document defines ownership after SIGKILL/OOM/parent crash, when the sole parent cannot reap its child group.

**Correction:** add small table-driven fake-child tests for the parent state machine before retirement/L2, without PG or provider access. Record child PID/PGID and start identity in private evidence. For unhandleable parent death, specify either a bounded next-run orphan check using that identity or an explicit manual-INCOMPLETE recovery contract; never kill a reused/unknown PID. This can remain a thin synchronous parent—no old Guardian/PTY machinery is needed.

## Priority spot-check ledger

### a. Gate-name collision — no collision

`W/v25/tests/test_b1_contract.py` is absent. There are currently 22 tracked `v25/tests/test_b1_*.py` files and 26 tracked `v25/harness/m1_b1_*.py` files, so the new name must still be explicitly excluded from the retirement glob.

### b. Keep-set import closure — broken as written

The direct graph is given in Finding 1. The immediate missing keep dependency is `m1_b1_identity.py`; ordinary replay does not require the optional old outer branches if the pin functionality is separated. A1–A4 identity files become relevant if the whole identity module is retained.

### c. v24 reference closure — resolvable, but the manifest entry must be explicit

`m1_b1_reference.py:15-16` imports `canonical`, `descriptor`, `tool_schema`, `renderers`, `tool_results`, and `tool_pages`; `:87-143` directly executes their parsers, schema compiler/validator, renderer registry/digests, page validator, result builders/assertions, framing, measurement, and classification. The resolvable tracked v24 file set is:

```text
v24/host/__init__.py
v24/host/canonical.py
v24/host/descriptor.py
v24/host/tool_schema.py
v24/host/renderers.py
v24/host/tool_results.py
v24/host/tool_pages.py
```

Their relative imports stay within that set: `descriptor` adds `renderers` and `tool_schema`; `tool_pages` adds `renderers`; the others return to `canonical`. No additional v24 import or file-read closure was found in these modules. The reference also needs the v25 dependencies in Finding 1 and the interpreter/runtime profile.

Therefore a “v24 Python/reference closure” manifest entry is meaningful **only if** it enumerates these tracked files with approved blob identity, plus the v25/runtime entries. A single vague label or a hash of the current working bytes is insufficient.

### d. Six corpus casefiles — all present, exact sizes match the catalog

`b1_input_catalog.json:180-210` and the filesystem agree:

| Bytes | W-relative path |
|---:|---|
| 7,875,081 | `prompt-exports/v25-m1-b1-source-draft-20261110-01/final/cases/concrete-cases-02.json` |
| 14,833,505 | `prompt-exports/v25-m1-b1-source-draft-20261110-02/cases/requests-increment.json` |
| 124,644 | `prompt-exports/v25-m1-b1-source-draft-20261110-02/cases/additional-requests-02.json` |
| 39,024 | `prompt-exports/v25-m1-b1-source-draft-20261110-02/cases/source-increment-requests-02.json` |
| 85,979 | `prompt-exports/v25-m1-b1-source-draft-20261110-02/cases/sum-requests.json` |
| 1,127,164 | `prompt-exports/v25-m1-b1-source-draft-20261110-03/cases/concrete-increment.json` |

This verifies only the six named casefiles, not the larger loader closure in Finding 2.

### e. S/D references — cited lines hold; three associated facts do not

- S:3 is the draft/signature status line; S:22 is the UNVERIFIED/INCOMPLETE freeze clause; S:44 is the retained-PG row; S:51 gives signature → D effective → D §11 implementation.
- D:23 is the Git-tree identity clause. D:94-105 puts retirement after new-gate/L2 success, so the plan correctly identifies the order that R2-Q2 revises.
- The retained-PG **path** is misquoted, as detailed in Finding 7.
- S:47’s fresh 59/59 statement conflicts with P:24, as detailed in Finding 8.
- D:14-15 already says **scratch**, contrary to P:166’s unknown-measurement claim (Finding 9).

### f. A2 offline cache — present with 125 crates and the expected dependency digest

`prompt-exports/v25-m1-a2-20261109-01/candidate-01/cargo-home` exists. It contains 125 `registry/src/**/Cargo.toml` files (125 in the whole cache) and 125 `.crate` archives.

`prompt-exports/v25-m1-a2-20261109-01/candidate-01/build-identity.json` contains 125 `cache.packages[]` entries and the top-level:

```text
dependency_manifest_sha256 = 007246714b5f3624c31c7c1115688844a64fa1cb8ba5c933dbfd2af1075d59a9
```

The requested cache assumption therefore holds. A separate lifecycle question remains: P §3.3 forbids routine rescans when `Cargo.lock` is unchanged, while P §3.1 requires repeated identity checks. The implementation must state how same-lock cache/content drift is excluded—read-only cache ownership, actual-consumed-byte checks, or another cheap binding. Lock equality alone does not prove cache equality.

### g. Mutant sites — exact and unique; the execution semantics need Finding 4’s correction

All three search strings occur exactly once in the current source:

- `strictJ_global`: `Value::parse_python(&raw, p)` at `v25/rust/crates/pump/tests/b1_contract_driver.rs:76`;
- `pgnum_as_helper`: the two-line `.materialized_owned(true)?` / `.legacy_pg_bytes()` sequence at `v25/rust/crates/pump/src/schema.rs:207-210`;
- `schema_sort`: the exact unsorted `for (_, index) in entries` block at `v25/rust/crates/pump/src/schema.rs:668-670`.

The target paths and single-text-patch shapes in `m1_b1_mutants.py:13-26` therefore match P’s transcription. The special PGNUM positive/negative semantics do not match the generalized algorithm, as detailed above.

### h. Whole-`v25/` classification — feasible at current scale

Excluding any directory named `target`, W currently has **325 physical files under `v25/`**. `git ls-files` also reports 325; non-ignored untracked files are zero, and no `target/` directory exists. Thus the completeness check is implementable and its scale does not justify the candidate-commit fallback.

The reusable M0 exclusions already include `__pycache__`, `.pgdata`, `.venv`, `node_modules`, `prompt-exports`, and `target` (`v25/gate/source_manifest.json:17-18`). Generate the classification from the actual filesystem/Git inventory with explicit exclusions and self-manifest handling; do not hand-wave the 325 entries, but do not claim they are too numerous to classify.

## Questions whose answers materially change design or order

1. **Pin-helper ownership:** should the gate own the small exact pin helper, or is the whole `m1_b1_identity.py` retained? This determines the real keep-set, A1–A4 manifest edges, static import-check behavior, and D §10 deletion list. The smaller helper is the simpler retirement design, but its equivalence must be tested.
2. **PGNUM contract:** is the versioned two-role positive/negative control the required B1 semantics? The existing overlay and code say yes. If a one-case generic mutant is intended instead, that is a new contract simplification requiring explicit approval, not transcription.
3. **Helper provenance:** does S:47’s 59/59 run cover the exact current diff SHA? The answer determines whether the WIP commit is static-only preservation or preservation plus an existing successful observation, and whether an optional new run adds anything.
4. **Cache freshness:** is the shared `CARGO_HOME` made/read-only for the L2 window, or which actual bytes are rechecked at each seed boundary? This determines whether the four identity checks are meaningful without a 125-package rescan.
5. **Crash ownership:** after unhandleable parent death, must the next invocation perform bounded orphan reconciliation, or is manual INCOMPLETE recovery acceptable? This determines whether a small recovery mechanism is required before the old lifecycle machinery is retired.

## Bottom line

Do not weaken the plan’s accurate corpus, driver, comparator, budget, or evidence detail. Before E0 signing, correct the retained-PG identifier and S:47 provenance conflict; before implementing E1/E4, close the actual import/private-input graph and the Git staging/order contradictions; before E3/L2, make the preflight phase invocable, preserve the special PGNUM control, and define one coherent receipt/outcome schema. The 325-file manifest itself is feasible and should not be used as a reason to abandon the selected manifest route.
