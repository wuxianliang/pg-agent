---
id: v29-foundation-v2-input-bundle-digest-rules
type: design
status: design-only / packaging-contract / non-evidence
date: 2026-12-17
---

# Foundation-v2 scoped-worktree digest and input-bundle rules — Session C-2 WI1

## 0. Scope and non-claims

This document defines the deterministic scoped-worktree digest and input-bundle assembly contract for Session C-2 WI1. It is a packaging contract only. It is not evidence, not owner signoff, not a gate pass, not foundation-v2 credit, not G2+ credit, not migration authorization, and not final-candidate migration mechanism revalidation.

The machine-readable companion inventories are:

- `v29/validation/candidate/c2-input-inventory.r1.json`
- `v29/validation/candidate/c2-runner-interface-inventory.r1.json`

Those inventories are WI1 design/inventory outputs. They are not candidate packages, evidence indexes, regression evidence, or credit-bearing artifacts.

Hard boundaries for all use of this contract: no network or provider access; no production, managed, persistent, manual, or live target access; no modification of migration implementation, SQL, frozen artifacts, signed evidence, historical evidence, or historical reports; no overwrite of the three C-1 `*.skeleton.json` files or retry/failed-run evidence; no B2/MIG-DRYRUN retry-1 rerun; no final-candidate migration mechanism revalidation; no git commit, push, staging manipulation, or isolated worktree requirement.

## 1. Normative terms and encoding

`canonical_json(document)` means the existing foundation-v2 canonical JSON rule implemented by `v29.validation.fv2_core.canonical_json_bytes`: UTF-8, object keys ordered deterministically in UTF-8 byte order by the canonical encoder, compact `,`/`:` separators, no insignificant whitespace, no duplicate object keys, no floats, and no noncanonical literals. Duplicate keys must be rejected before encoding, not silently collapsed. The identity objects defined here contain ASCII keys, so no ambiguity about non-ASCII key collation affects WI1.

`H bytes` means lowercase hexadecimal SHA-256 over exact bytes, with no newline normalization, transcoding, formatting, or whitespace normalization.

A domain-separated canonical digest is exactly:

```text
sha256(ASCII(domain_constant) || NUL(0x00) || canonical_json(identity_object))
```

The identity object does not contain the digest being computed. A packaging implementation must fail closed rather than inventing a digest when a required identity object cannot be constructed.

The digest domains introduced here are distinct from the existing artifact domains:

| use | domain constant | digest kind |
|---|---|---|
| scoped worktree identity | `v29.foundation-v2.scoped-worktree.v1` | `derived_set` |
| input bundle identity | `v29.foundation-v2.input-bundle.v1` | `derived_set` |

These domains must not be substituted for the existing manifest, evidence, acceptance-package, evidence-index, validation-error, vector, receipt, coverage, or cleanup-proof domains. Domain substitution is a fail-closed validation error.

## 2. Scoped-worktree scope model

The scoped-worktree digest never means “the whole repository” and never means “all tracked files” or “all untracked files”. It is defined only by an explicit repository-relative allowlist.

The initial C-2 scope identifier is:

```text
fv2-candidate-worktree-scope-c2-r1
```

The exact initial allowlist is the machine-readable `scoped_worktree_allowlist` array in `v29/validation/candidate/c2-input-inventory.r1.json`. This document and that inventory are intended to agree. If they disagree, packaging must stop; an implementer must not guess which one is authoritative.

The allowlist is selected from these input classes:

1. foundation baseline decision, scope-matrix, and public review inputs;
2. frozen G0 reference/vector/SQL artifacts and the validation-support files read by the pre-existing ordinary regression path;
3. G1/G1-R migration, catalog, contract, seam, runtime-skeleton, Cordis protocol, README, and ordinary regression runner files;
4. Session C-1 foundation-v2 schema/design/validator/test/skeleton/report inputs;
5. Python/uv lockfile inputs that determine the offline frozen local tool environment.

Being in scope does not make a file evidence, credit, a signed artifact, or a candidate artifact key. Conversely, a scoped file can be a historical/review/provenance input without becoming a mutable candidate artifact. The candidate manifest `artifact_keys` inventory remains a separate semantic inventory; WI1 does not close or redefine that inventory.

The mode-0600 G1-R review artifacts are included as byte inputs because the baseline decision explicitly includes G1-R review artifacts in the regression input surface. WI1 exposes only their repository-relative paths, byte lengths, and digests; it does not copy their content into public evidence. Their permission bits are not part of the digest. If those files are later judged too sensitive even for digest-only binding, the allowlist and rule version must be revised explicitly rather than silently dropping them.

### 2.1 Untracked C-1 deliverable classification

All Session C-1 deliverables are currently untracked. They are classified one by one below. `in-scope` means included in `fv2-candidate-worktree-scope-c2-r1`; it does not mean evidence or credit.

| path | classification | reason |
|---|---|---|
| `docs/designs/v29-g0/foundation-v2-candidate-artifact-schemas-2026-12-16.md` | in-scope / candidate-definition | schema-family design source |
| `docs/reviews/v29-fv2-candidate-prep-session-c1-report-2026-12-16.md` | in-scope / provenance-input | authoritative C-1 fact, gap, and fixed-digest provenance source |
| `v29/validation/__init__.py` | in-scope / validator-implementation | validation package source |
| `v29/validation/artifact_keys.py` | in-scope / validator-implementation | non-file artifact-key recomputation source |
| `v29/validation/fv2_core.py` | in-scope / validator-implementation | offline validation/canonicalization source |
| `v29/validation/fv2_validator.py` | in-scope / validator-implementation | validator CLI source |
| `v29/tests/test_fv2_validation.py` | in-scope / regression-runner | standalone offline validation regression source |
| `v29/validation/candidate/foundation-v2-candidate-manifest.skeleton.json` | in-scope / source-template-non-evidence | input template for a later C-2 revision; never evidence |
| `v29/validation/candidate/g1r-mechanism-acceptance-input.skeleton.json` | in-scope / source-template-non-evidence | input template for a later C-2 revision; never evidence |
| `v29/validation/candidate/recomputable-evidence-index.skeleton.json` | in-scope / source-template-non-evidence | input template for a later C-2 revision; never evidence |
| `v29/validation/schemas/fv2-baseline-manifest-v1.schema.json` | in-scope / schema | local offline schema registry input |
| `v29/validation/schemas/fv2-common-v1.schema.json` | in-scope / schema | local offline schema registry input |
| `v29/validation/schemas/fv2-evidence-v1.schema.json` | in-scope / schema | local offline schema registry input |
| `v29/validation/schemas/fv2-g1r-mechanism-acceptance-input-v1.schema.json` | in-scope / schema | local offline schema registry input |
| `v29/validation/schemas/fv2-recomputable-evidence-index-v1.schema.json` | in-scope / schema | local offline schema registry input |
| `v29/validation/schemas/fv2-validation-error-v1.schema.json` | in-scope / schema | local offline schema registry input |

No C-1 deliverable is excluded as unrelated. Ordinary test byproducts and orchestration files are not C-1 deliverables and remain excluded as generated/scratch/private/orchestration material.

## 3. Path normalization and filesystem rules

For each allowlist entry, the logical path must be a repository-relative POSIX path satisfying all of the following:

1. non-empty and valid Unicode without surrogate escapes;
2. normalized to Unicode NFC; an input spelling that differs from its NFC form is rejected;
3. no leading `/`, no trailing `/`, no repeated `/` separators, and no backslash;
4. no empty, `.`, or `..` component;
5. no NUL byte or other filesystem-control byte;
6. not an absolute path and not a path escape after lexical normalization;
7. unique after NFC and lexical normalization; duplicate logical paths are rejected before reading.

Paths are ordered by the UTF-8 byte encoding of their normalized POSIX spelling. This ordering is part of the digest identity. Reordering the input allowlist must not change the digest because implementation ordering is always canonical, but omitting, adding, or renaming a path must change the digest or fail validation.

The repository root itself may be resolved for local filesystem access, but absolute root spelling is not part of the digest. For every selected path:

- every parent component below the repository root must be a real directory and must not be a symlink;
- the final component must exist, must not be a symlink, and must be a regular file;
- symlinked final files are rejected even when the target stays inside the repository;
- directories, FIFOs, sockets, devices, and other non-regular files are rejected;
- implementation-defined hard-link relationships do not affect identity because only exact file bytes and logical paths are digested;
- permission bits, ownership, timestamps, extended attributes, git index state, and git tracking state are not part of the digest.

Implementations should use no-follow file opening where available and must re-check type if platform race protection is unavailable. A race or inability to prove regular-file semantics fails closed.

## 4. Exclusion rules

The allowlist is positive-selection only. In addition, any selected path matching an excluded class must be rejected rather than included. Exclusions include at least:

- `prompt-exports/**` and other orchestration/session exports;
- `v29/.scratch/**`, including private receipts, raw run evidence, harnesses, scratch clusters, socket/data paths, and cleanup artifacts;
- `**/__pycache__/**`, `*.pyc`, `*.pyo`, `.pytest_cache/**`, build/dist cache output, virtual environments, and editor/platform metadata;
- `.pgdata/**`, `.pgdata.*`, `.uidata/**`, `.chainlit/**`, `.loopx/**`, `.egm/**`, `.spike-flock/**`, demo workspaces, dependency checkouts, and local tool caches;
- generated regression/evidence output, whether under `v29/validation/candidate/` or elsewhere;
- Session C-2 self-generated outputs, including `v29/validation/candidate/c2-*.r*.json`, future `*.c2-r*.json` candidate revisions, future machine-packaged execution evidence, the regenerated evidence index, and the final C-2 report;
- unrelated untracked files, including prior-version evidence, handoff, reports, scratch matrices, and exploratory `.egm` output;
- private evidence or sensitive paths. Public packages may record approved public digests/statuses for such evidence where the schema already requires them, but must not copy private paths, private bytes, DSNs, hosts, ports, secrets, provider material, prompts, content, reasoning, or authorization tokens.

Exclusion is not permission to omit a required input silently. If a required input is excluded by rule, the input design is inconsistent and packaging fails closed.

## 5. Scoped-worktree identity object and digest

For each canonical-path ordered entry `p`, read exact current worktree bytes and compute `sha256_bytes(p)` as a lowercase hexadecimal digest. Construct exactly this identity object shape:

```json
{
  "v": 1,
  "path_encoding": "nfc-posix-repository-relative-v1",
  "entry_digest_algorithm": "sha256",
  "entries": [
    {"path": "normalized/path", "sha256": "lowercase-hex-file-digest"}
  ]
}
```

The `entries` array is sorted by UTF-8 bytes of `path`. The only per-entry identity fields are `path` and `sha256`. File size, selection rationale, source class, tracking state, mode, timestamps, absolute paths, and mutation-check metadata may appear in a diagnostic manifest but must not be added to this identity object.

The scoped-worktree digest is:

```text
sha256(
  ASCII("v29.foundation-v2.scoped-worktree.v1")
  || NUL(0x00)
  || canonical_json(the identity object above)
)
```

Its schema-facing `digest_ref` representation is `algorithm:"sha256"`, `kind:"derived_set"`, and `status:"fixed"` only when every required input was present and readable. Otherwise no valid scoped-worktree digest exists.

## 6. Missing-input and mutation behavior

Missing, unreadable, symlinked, non-regular, duplicated, escaped, or excluded required input is a hard failure. A packaging implementation must not emit a partial worktree digest for it and must not substitute a null, zero, repeated, example, or previous digest.

Packaging uses a two-pass mutation check:

1. validate paths and compute per-entry digests in canonical order;
2. construct the scoped-worktree identity object and digest;
3. before sealing any dependent package or evidence object, re-read every scoped file in the same canonical order and compare path set and per-entry digests;
4. if any difference is observed, discard the candidate binding as stale, retain only clearly labeled failed/partial diagnostic evidence where permitted, and do not overwrite prior evidence.

For long-running ordinary regression execution, the same comparison must be performed immediately before command execution and again after command completion before the run is bound to the candidate. Mutation during a run makes that run unusable as evidence for the supposedly frozen input set; it may be retained only as failed/stale diagnostic evidence.

A later change does not rewrite history. It produces a new scoped-worktree digest and requires a new candidate/input-bundle revision.

## 7. Input-bundle logical model

The input bundle is a deterministic logical-input set. It is not a concatenation of unrelated hashes and not a compressed archive. Every logical input has a unique input ID, source class, source reference, digest kind, digest status, and lowercase SHA-256 value.

The initial C-2 bundle rule identifier is:

```text
fv2-input-bundle-c2-r1
```

Logical input IDs must be unique, non-empty ASCII strings using only lowercase letters, digits, `.`, `_`, `-`, and `/`, and must be sorted by UTF-8 byte order in the identity object. Duplicate IDs are rejected before sorting.

Each identity entry has exactly these fields:

```json
{
  "input_id": "logical-input-id",
  "source_class": "scoped_worktree|embedded_step|delimited_section|external_evidence|canonical_object",
  "source_ref": "repository-relative path, non-file key, or non-private logical reference",
  "digest_kind": "raw_bytes|canonical_domain|derived_set|external_report",
  "digest_status": "fixed|unrecomputable",
  "sha256": "lowercase-hex-digest"
}
```

Rules:

1. exactly one entry has `source_class:"scoped_worktree"` and binds the current scoped-worktree digest as `digest_kind:"derived_set"`;
2. raw file and exact byte-slice inputs use `digest_kind:"raw_bytes"`;
3. canonical JSON object inputs use `digest_kind:"canonical_domain"` and must state the object domain in surrounding package metadata when needed;
4. externally fixed reports whose bytes are unavailable may use `digest_status:"unrecomputable"` with their real fixed digest value;
5. `placeholder_non_evidence`, `missing`, and `stale` statuses are forbidden inside the input-bundle identity object;
6. an entry with `digest_status:"unrecomputable"` must still carry a real lowercase SHA-256 value; it means exact bytes/rules for independent recomputation are unavailable, not that the value is unknown;
7. if a required byte-recomputable input is absent or cannot be recomputed, bundle assembly fails and no input-bundle digest is emitted;
8. stale historical values, unresolved accepted deviations, lineage placeholders, final vector partition gaps, and evidence gaps are not hidden inside the bundle. They are represented in downstream artifacts as `stale`, `missing`, `unrecomputable`, `not_proven`, or unresolved items as applicable;
9. package outputs, regression outputs, evidence indexes, signoff material, supersession rows, and the input bundle itself are downstream objects and must not be bundle inputs;
10. ordinary regression evidence is downstream evidence, not a pre-manifest bundle input;
11. repository-contained bytes are represented once, through the single scoped-worktree entry. A file inside the scoped worktree must not also be a separate raw-file bundle entry. Embedded steps, delimited sections, canonical scope-matrix text, and other projections of scoped files are derived checks or downstream artifact bindings, not independent bundle inputs. This is the no-double-counting rule;
12. external or historical evidence identities that are not contained in the scoped worktree may be independent bundle inputs only when the package semantics require them and they existed before packaging.

The distinction is provenance and timing. Pre-existing historical evidence identities required by the package semantics may be inputs when they existed before packaging. Newly generated C-2 regression outputs, candidate revisions, evidence indexes, reports, and machine-packaged execution evidence are outputs and must not be inputs to their own bundle. This is the no-cycle/no-self-inclusion rule.

The initial independent logical input set is enumerated in `c2-input-inventory.r1.json`. It consists of the scoped worktree plus the out-of-scope/private historical evidence identities required by the C-1 acceptance skeleton: MIG-DRYRUN retry-1 raw evidence, MIG-DRYRUN retry-1 harness, historical G1-R v3 receipt, and historical G1-R v3 coverage. Repository-covered logical references—including the two non-file artifact keys, canonical scope-matrix section, and retry-1 public report file—are inventoried separately as projections or scoped files and are not independent bundle inputs. The bundle does not include ordinary regression outputs or final-candidate migration revalidation claims.

In the acceptance skeleton, `g1r_input.git_commit` and `g1r_input.git_tree` are the fixed historical G1-R upstream identity already recorded by C-1. `g1r_input.worktree_digest` and `g1r_input.input_bundle_digest` are instead the current scoped-byte/input identities for the package being assembled. They are complementary but not interchangeable: the current scoped-worktree digest does not prove that the current worktree equals the historical G1-R tree, and the historical tree does not prove the current byte input. If a later artifact intends exact historical-tree reconstruction rather than current scoped bytes, it must say so and use a revised rule; WI1 does not silently equate those meanings.

## 8. Input-bundle identity object and digest

Construct exactly this identity object shape after all entries are validated and sorted:

```json
{
  "v": 1,
  "rule_id": "fv2-input-bundle-c2-r1",
  "entries": [
    {
      "input_id": "logical-input-id",
      "source_class": "source-class",
      "source_ref": "source-reference",
      "digest_kind": "digest-kind",
      "digest_status": "fixed-or-unrecomputable",
      "sha256": "lowercase-hex-digest"
    }
  ]
}
```

The input-bundle digest is:

```text
sha256(
  ASCII("v29.foundation-v2.input-bundle.v1")
  || NUL(0x00)
  || canonical_json(the identity object above)
)
```

Its schema-facing `digest_ref` representation is `algorithm:"sha256"`, `kind:"derived_set"`, and `status:"fixed"` only when the identity object satisfies every rule above. The digest is not a claim that every referenced evidence object is independently byte-recomputable; entries marked `unrecomputable` preserve that limitation explicitly.

## 9. Raw, canonical, external, and derived digest separation

Digest kinds must not be interchanged:

- a whole-file SHA-256 is not a delimited-section or embedded-step digest;
- a raw file/section digest is not a canonical JSON object digest;
- a scoped-worktree or input-bundle digest is `derived_set`, not `raw_bytes`;
- an externally fixed retry/harness/raw-evidence digest remains external/unrecomputable as applicable and does not become locally recomputed evidence by being copied;
- regression stdout digests, canonical execution-result digests, and execution identities are downstream evidence concepts and must not be placed in the pre-manifest input bundle;
- historical receipt/coverage digests remain `historical_regression` with `credit.class:"none"` wherever referenced.

## 10. Environment and out-of-repository inputs

The scoped worktree covers repository-relative files only. It does not capture the host operating system, Python executable, uv executable, installed wheel contents, or the external editable `pgembed`/PostgreSQL toolchain path used by pre-existing scratch tests. Those are environment inputs/limitations, not repository worktree inputs.

For C-2 ordinary regression packaging, runner records must state the exact command, runner source digest basis, `pyproject.toml`/`uv.lock` digests through the scoped worktree, observed exit code, output digests where permitted, and environmental limitations. They must not claim hermetic toolchain closure. Final-candidate migration mechanism revalidation remains a separate later requirement and is not performed or closed by WI1.

## 11. Artifact revision recommendations

WI1 creates only:

- this design document;
- `v29/validation/candidate/c2-input-inventory.r1.json`;
- `v29/validation/candidate/c2-runner-interface-inventory.r1.json`.

WI2 should use new revision paths and must not overwrite skeletons. Recommended names remain:

- `v29/validation/candidate/foundation-v2-candidate-manifest.c2-r1.json`
- `v29/validation/candidate/g1r-mechanism-acceptance-input.c2-r1.json`
- additional clearly scoped machine-readable evidence/manifest files under `v29/validation/candidate/`

WI3 should use a new evidence-index revision rather than overwriting `recomputable-evidence-index.skeleton.json`.

## 12. Non-goals and explicit limitations

This WI1 contract does not:

- assemble final candidate packages;
- regenerate the evidence index;
- implement packaging tooling;
- execute or package final-candidate migration mechanism validation;
- close the final foundation-v2 vector partition or receipt/coverage payload choice;
- select an accepted-deviation set;
- create signoff or supersession schemas/artifacts;
- resolve the historical foundation-v1 lineage representation;
- prove hermetic host/toolchain identity;
- convert retry-1 exact-input mechanism evidence into final-candidate evidence;
- convert historical G1/G1-R evidence into current proof or credit;
- hide `v29/README.md` digest drift or retry-1 harness unavailability.
