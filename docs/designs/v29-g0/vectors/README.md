# V29 G0 contract-candidate vectors

Status: **candidate, not owner-signed**. No v29 runner exists. Every entry has `executable: false`, `runner: null`, and `harness_input.status: not_executable`. `expected` is a contract outcome. It is not a measured harness result, a golden byte fixture, or an execution receipt.

Do not report a gate pass from this directory. Until a runner exists, a G0–G8 receipt in `docs/reviews/v29-g0-reference-freeze.md` §5 stays `verdict: not_run`. An ID listed in `manifest.json` is included. It has not passed.

## Closed set

The closed set is every vector ID declared in the five G0 contract tables:

| Prefix | Source table | File | Count |
|---|---|---|---|
| ES | `docs/designs/v29-exec-seam-v1.md` §8 | `es.json` | 12 |
| OA | `docs/designs/v29-obligation-api-v1.md` §6 | `oa.json` | 11 |
| AM | `docs/designs/v29-authority-matrix.md` §6 | `am.json` | 6 |
| TM | `docs/designs/v29-threat-model.md` §5 | `tm.json` | 12 |
| RR | `docs/designs/v29-retention-restore.md` §5 | `rr.json` | 7 |

48 IDs are included. `exclusions` is empty. No declared ID was dropped. The freeze-index ranges in `docs/reviews/v29-g0-reference-freeze.md` §6 expand to this same set.

Only the ES table declares `golden` or `negative`. The other `kind` values (`crash_window`, `authority`, `security`, `restore_drill`) are corpus labels for those tables. `future_gates` is advisory routing for a later runner. It is not evidence that G1–G8 ran.

`pass_condition` is the contract table cell, copied unchanged. Assertions that use the main design are listed in `contract.upstream_refs`.

## How a future gate consumes this directory

1. Read `manifest.json`. Keep treating the corpus as unsigned while `owner_signed` is false and `status` is `candidate`.
2. Recompute SHA-256 over the raw bytes of every `files[].path` and compare it with `files[].sha256`. The manifest does not hash itself. A later freeze index can pin this file.
3. For each vector object, remove `vector_digest`, encode the rest as canonical JSON, and check `SHA-256("v29.g0.vector.v1" || NUL || canonical_bytes)`.
4. Check set equality between `declared_ids` and the IDs in the family files. Accept an absence only when `exclusions[]` carries a justification. There are none today.
5. Do not attach executable fixtures without a freeze change. `harness_input.bytes_pinned` is false, and these digests do not cover fixture bytes.
6. Only after a real runner exists may a receipt count an ID as pass, fail, or not_applicable. A missing fixture is `not_run`, not pass, and not not_applicable.

Canonical JSON is the v25 compact encoding, not the pretty file bytes: UTF-8; object keys sorted by Unicode code point; separators `,` and `:` with no insignificant whitespace; safe integers only; string escapes `\"`, `\\`, `\b`, `\t`, `\n`, `\f`, `\r`, and `\u00xx` for other controls below U+0020; lone surrogates rejected. The domain is `v29.g0.vector.v1` plus NUL. It is not `v25.vector.v1`. A v25 harness must not load these files as E1 vectors.

File bytes are pretty JSON: UTF-8, LF endings, keys sorted, two-space indent, and one final LF. `json.dumps(..., ensure_ascii=False, indent=2, sort_keys=True)` plus that LF is the encoding used here. File digests cover those bytes, including the final LF. Vector digests cover one compact vector object and do not cover the family wrapper.

JSON Schema for the family files and the manifest is under `schema/`. A schema check does not execute a vector.

## What is intentionally absent

- No concrete canonical request or response bytes for `ES-CANON-001`.
- No exact `search_path` literal for `AM-SEARCHPATH-001`. The authority contract requires a fixed path and rejects caller injection. Exact SQL belongs to the SQL reference artifacts and is outside this digest.
- No W9 COMMIT-in-flight theorem. Retention §3 leaves that case as an evidence item, so it is not an excluded vector ID.
- No v29 runner, no runtime code, and no owner signature.

## Contract notes a later editor should see

`manifest.json` records these without editing the contracts:

- Obligation API §5 uses `disposition=invalid` for some admission failures. Exec seam §2 closes disposition to `committed|replay|conflict|stale|unknown`. `OA-ADMIT-001` itself uses `disposition=committed` for `approval_invalid`.
- `OA-CANCEL-001` is declared in the obligation vector table. The `found` and `Run.cancel_intent` rules it needs are in main-design §9.4, which is outside that document's upstream list.
- Main-design §8.7 names a `v29-obligation-api/v1` envelope. Obligation API §3 says writes use the `v29-exec-seam/v1` envelope. The five G0 contracts do not define a second envelope.
- Main-design §17.2.11 leaves the cross-layer writer table to G0 and does not add one. `AM-CROSSLAYER-001` checks authority matrix §3 against the constraints §17.2.11 does state.
