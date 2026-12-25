# V29 G5 DIG-SURFACE spike report — declaration carrier 对齐轮

**Date:** 2026-12-25
**Initial task HEAD:** `2a794e13b93495448d90bbba7a07dc9fc6a4ed1b`
**Final measured HEAD:** `7be919d9183cae066bb1eb67a0158b01eebf6c3a`
**Lane:** `v29/.scratch/g5-spikes/dig-surface/`
**Parser coordinate:** `wasmparser-0.263.0+wit-parser-0.263.0+wasm-tools-1.263.0`
**Verdict:** **GO（locked-version candidate experiment）**；**production admission 仍 INCONCLUSIVE / 不得启用**。

No network, real provider, database, production write, owner signoff/activation record,
commit or push was used. The externally advanced HEAD is recorded, not created by this
task. Historical `runs/final-*` and all development runs are preserved.

## 1. Carrier migration completed

The previous 67-case experiment used a `component-type` custom section containing
wasm-encoded WIT metadata. That made the embedded declaration a second WIT graph and
left the actual V29 `pgagent:component` schema unresolved.

This round replaces that path with the shared candidate:

- `docs/designs/v29-g5-pgagent-component-declaration-v1.md`
- `resolver/src/pgagent_component.rs` + `strict_json.rs`, byte-identical to SECTION;
- one top-level `pgagent:component` custom section;
- closed canonical JSON with schema/version/profile, component package/version/world,
  and UTF-8-sorted imports/exports/capabilities;
- canonical-by-admission with raw-byte commitments. `[ ]`, noncanonical key order,
  escapes and array order reject rather than being normalized;
- common declaration/artifact limits and error codes;
- `domain || 0x00 || payload` for both section and surface domains, with different
  domains and payloads.

`component-type` remains only in generator/runner negative fixtures and is rejected as
`missing_component_declaration` under `admit-core`.

## 2. Binding model

The resolver keeps three facts separate:

1. actual bytes resolved by locked `wit-parser`/`wasmparser`;
2. the self-asserted canonical embedded declaration;
3. an independent expected WIT contract.

When declaration + expected contract are present, admission requires:

- exact package/version/world agreement (`binding_conflict` on mismatch);
- exact sorted top-level import/export name agreement (`imports_mismatch` /
  `exports_mismatch`);
- full resolved canonical surface equality, including functions, types, resources,
  ownership and aliases (`expected_contract_mismatch` on mismatch);
- for core, empty imports/capabilities and the required ABI/world.

The declaration is deliberately **not** treated as a complete WIT graph. Its name arrays
cannot prove signatures or resource identity; the expected-WIT full-surface comparison
performs that check. B28 now proves this distinction: rich bytes with a V29 identity
and matching declared names reject as `expected_contract_mismatch`.

Expected-contract-only analysis may emit a diagnostic surface digest but always has
`binding_sufficient_for_admission=false`. Parser-synthesized `root:component` / `root`,
manifest strings, WIT display text and paths are never identity or digest inputs.

## 3. Surface digest and framing

The resolved graph/canonical binary model is unchanged: `V29SURF`, model 1, fixed node
tags, deterministic local type IDs, sorted named sets, semantically ordered fields /
variants / parameters, nominal resources and own/borrow identity. Parser internal IDs
are excluded.

```text
surface_digest = SHA-256(domain || 0x00 || canonical_surface_payload)
domain = ASCII("v29-wasm-admission-profile-v1/surface")
artifact_digest = SHA-256(exact raw component bytes)
```

DIG-SECTION now uses the same NUL-separated convention with its own `/section` domain
and raw records. Artifact raw identity, raw section commitments and semantic surface
remain three independent facts. No cross-parser-version stability is claimed; an
explicit coordinate mismatch returns `unsupported_parser_coordinate`.

## 4. Corpus and final counts

`generate.py` derives declaration names from the actual component binary, then emits
canonical JSON. It generates 146 corpus artifact records. The matrix has **84 cases**,
including the aligned carrier/parser cases (C24–C39):

- noncanonical whitespace and array order;
- unknown root and missing nested fields;
- duplicate key, wrong schema version, declaration size limit;
- declared import/export mismatch;
- legacy `component-type`, non-empty core capabilities;
- changed parser coordinate.

Each final run `carrier-final-{1,2}` produced:

| category | total | pass | fail | not_run | inconclusive |
|---|---:|---:|---:|---:|---:|
| A equivalence/baseline | 11 | 11 | 0 | 0 | 0 |
| B difference/rejection | 34 | 34 | 0 | 0 | 0 |
| C fail-closed | 39 | 39 | 0 | 0 | 0 |
| **total** | **84** | **84** | **0** | **0** | **0** |

By kind: baseline 5, equivalence 8, change 26, reject 44, observation 1. Every rejected
case has `surface_digest=null`.

Development runs are retained: `align-dev-1` had 78/79 because B28 exposed that full
expected-contract matching was only enforced in `admit-core`; `align-dev-2` passed
79/79. After the review added five fail-closed cases and corrected parser-coordinate
handling, `align-dev-3` and both final `carrier-final-{1,2}` runs passed 84/84. The
failed evidence is retained.

## 5. Old/new ABI ambiguity remains a provenance boundary

The raw old/new core components remain byte-identical:

```text
raw pgagent:fiber@0.1.0 = raw pgagent:fiber-core@1.0.0
SHA-256 = 6f572861727327a9dcdf88edfaa6888b6e79a5fab723832cb48027b31e4644db
```

Their different canonical declarations make the complete artifacts different:

```text
V29 embedded  = 1cf86272d0cf288484015051cd95b9a10c8655e4080b98bc1397cdd953d6fd01
old embedded  = d9e498f6d2907531d5436d1e005fab360be39c42e35a77b9cfde32d926ef065d
```

Relabeling the identical old raw bytes with the V29 declaration produces exactly the
V29 embedded artifact and the same section/surface digests. This is expected: the
carrier binds an admission identity; it does not prove original producer provenance.
Production approval must bind declaration identity and independent expected-contract
content, not rely on artifact or surface digest alone.

## 6. Independent verification and reproduction

From the repository root:

| command | exit | result |
|---|---:|---|
| `python3 -I v29/.scratch/g5-spikes/dig-surface/generate.py` | 0 | corpus generated |
| `python3 -I v29/.scratch/g5-spikes/dig-surface/run.py all --run-id carrier-final-1` | 0 | 84/84; verify green |
| `python3 -I v29/.scratch/g5-spikes/dig-surface/run.py all --run-id carrier-final-2` | 0 | 84/84; verify green |

`run.py all` executes preflight → build → run → verify. Builds use Rust 1.96.0,
`cargo build --locked --offline`, `CARGO_NET_OFFLINE=true`, two clean V0-A/V0-B builds
and an observation-only 0.264.0 V1 build.

Final verification per run:

- independent Python surface oracle **38/38**, zero mismatches;
- internal clean reproduction **78/78** non-special cases, zero mismatches;
- valid admission record recomputation true; tampered bytes/digest/profile/parser reject;
- V0-A/V0-B/V0-C representative surface results equal;
- V1 representative results happen to match, but remain observation only;
- full two-run semantic summary comparison **84/84 equal**, excluding only the
  run-specific `evidence` path (`runs/carrier-final-semantic-comparison.json`).

The first whole-summary comparison file is retained with mismatches because it included
that path; it is not a digest mismatch. V0-A/V0-B parser coordinates are equal, but
resolver binary SHA-256 values are **not** equal. No byte-identical resolver-binary
claim is made.

Oracle limitations remain: top-level function aliases from component instances and
cross-interface outer aliases are primary-only. They are not silently counted as
independent-oracle coverage.

## 7. Joint matrix

The final joint runs use these exact final binaries and SECTION final runs:

```bash
python3 -I v29/.scratch/g5-spikes/_integration/run.py all \
  --run-id joint-carrier-final-1 --section-run carrier-final-1 --surface-run carrier-final-1
python3 -I v29/.scratch/g5-spikes/_integration/run.py all \
  --run-id joint-carrier-final-2 --section-run carrier-final-2 --surface-run carrier-final-2
python3 -I v29/.scratch/g5-spikes/_integration/run.py verify \
  --run-id joint-carrier-final-2 --compare-run-id joint-carrier-final-1
```

All exited 0. Each matrix is **23/23**; the comparison has 23 cases, zero mismatches.
The harness recomputes raw artifact SHA-256, four section commitments from raw ranges,
and surface SHA-256 from `domain || NUL || canonical_payload`.

Baseline surface digest is
`b7ef464dcc8cf7d1a3c50a2ddb1ae1040758539993efc1d16b6894ad3ecab334`.
Body/metadata/type-index equivalence, ABI relabel/expected-only ambiguity, semantic
mismatch, declaration failures and parser-coordinate rejection are covered together.

## 8. Production verdict and remaining blockers

Resolved at candidate/spike level: unified carrier, schema/version/canonical rules,
common limits/errors, NUL framing, declaration + expected-WIT binding, actual-name and
full-surface consistency, joint evidence and two clean rounds.

Still open:

1. G0 freeze of this contract, profile and limits;
2. production expected-WIT content commitment and approval/provenance chain;
3. parser upgrade, cross-platform and old-admission-fact revision policy;
4. capabilities vocabulary/G7 host world and authorization semantics;
5. the two Python-oracle alias coverage gaps, if that oracle becomes mandatory;
6. resolver binary byte reproducibility is not established (not a surface-digest blocker);
7. no migration version 6, G5 executor/DDL or production approval/admission exists.

**Final conclusion: GO for the locked candidate experiment only. Production admission
must remain disabled / INCONCLUSIVE.** No protected production, `_shared`, other-lane,
G0 or migration files were modified.
