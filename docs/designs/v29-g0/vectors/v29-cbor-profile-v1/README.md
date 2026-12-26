# V29 G0 CBOR profile vectors — `v29-cbor-profile-v1`

**Status:** candidate freeze artifact in the root G0 candidate index
(`docs/reviews/v29-g0-reference-freeze.md`); **not owner-signed** and **not a
production activation**. The root index remains `candidate / not signed`. This
directory records the deterministic CBOR profile and its 199-case golden corpus;
it does not create an owner signoff, activation record, or approval layer.

## Artifact identity

| Item | Path | Bytes | SHA-256 |
|---|---|---:|---|
| Profile contract | `docs/designs/v29-g0/v29-cbor-profile-v1.md` | 15,244 | `6d6ad3a2cc3d468866c2d065c4847fb500c8e1b63031f7692704ba98652e97c7` |
| Vector manifest | `docs/designs/v29-g0/vectors/v29-cbor-profile-v1/manifest.json` | — | pinned by the root freeze index |
| Corpus tree | `docs/designs/v29-g0/vectors/v29-cbor-profile-v1/corpus/` | 7 files | corpus digest `2b8d46060058f2713b4fa9cbf971e0b0404f479273aa83b6d43b5549dae74b0f` |
| Synthetic envelope fixture | `docs/designs/v29-g0/vectors/v29-cbor-profile-v1/fixtures/synthetic-envelope-v1.md` | 3,715 | `ecf8f3288c844913f1b02423687c0343b9f19275e059e1cd632a6e73c9bf87f2` |
| Python reference oracle | `docs/designs/v29-g0/vectors/v29-cbor-profile-v1/oracle/reference.py` | 12,997 | `b6cc472cc69646e7fe19b7154421d393a8819b876629a0e192a8664775caee9f` |
| Rust host-style crate | `docs/designs/v29-g0/vectors/v29-cbor-profile-v1/rust/` | 5 files | see manifest |

The profile contract is a **byte-identical copy** of the 2026-12-25 candidate at
`v29/.scratch/g5-spikes/cbor-golden/candidate/v29-cbor-profile-v1.md`; its
SHA-256 is unchanged. Its internal status line ("experimental candidate / not
frozen / not a G0 contract artifact") is preserved as historical candidate bytes.
The authoritative current status is the root G0 freeze index entry, which records
the artifact as a **candidate freeze artifact, not owner-signed**.

The synthetic envelope is a **test-only fixture**. It is not a V29 envelope
definition, not a production receipt/evidence/admission/step schema, and not a
G0 contract artifact. It exists only to prove the default-omission normalization
mechanism across two independent implementations. The formal V29 envelope schema
is still undefined.

The corpus files are byte-identical to the spike candidate corpus, so the corpus
digest is unchanged (`2b8d4606…`). The historical sentence in `corpus/README.md`
that the corpus "is not a G0 freeze artifact" is superseded by this README, the
manifest, and the root freeze index. The corpus JSON bytes themselves are not
modified.

## Layout

```text
docs/designs/v29-g0/vectors/v29-cbor-profile-v1/
  README.md                         this file
  manifest.json                     digests, counts, provenance; does not hash itself
  corpus/
    README.md
    error-categories.json           22 rejection categories
    positive/profile.json           57 accepted profile-level cases
    positive/envelope.json          3 accepted synthetic-envelope cases
    negative/profile.json           106 rejected profile-level cases
    negative/envelope.json          33 rejected synthetic-envelope cases
    equivalent/envelope.json        1 equivalence group, 1 non-equivalent pair,
                                    3 rejected counterexamples
  fixtures/
    synthetic-envelope-v1.md        test-only schema fixture
  oracle/
    reference.py                    independent Python reference (stdlib only)
  rust/
    Cargo.toml
    Cargo.lock
    src/main.rs
    src/cbor.rs
    src/sha256.rs                   independent Rust host-style implementation
```

The runnable driver is `v29/tests/test_g5_cbor_profile.py`. It validates the
profile digest, the manifest and corpus digests, the 199-case corpus, and
executes the corpus against both implementations. It does not use the network,
PostgreSQL, a real provider, wasm32, or a G5/G6/G7 production path.

## Digest rules

- The profile digest is SHA-256 over the **exact contract file bytes**
  (UTF-8, LF, no BOM, final newline), not over rendered Markdown and not over a
  re-serialized JSON value.
- The corpus digest is SHA-256 over the sorted concatenation of
  `vector_relative_path + NUL + file_sha256 + LF` lines for all files under
  `corpus/`, where `vector_relative_path` is relative to this directory (for
  example `corpus/positive/profile.json`).
- `manifest.json` records digests for all 15 non-manifest files in this
  directory; it does **not** include itself. The root freeze index pins
  `manifest.json` separately.
- The root freeze index does not include itself. No digest in this directory
  depends on the root freeze index.

## Coverage

| Category | Count |
|---|---:|
| Positive profile cases | 57 |
| Positive envelope cases | 3 |
| **Positive total** | **60** |
| Negative profile cases | 106 |
| Negative envelope cases | 33 |
| **Negative total** | **139** |
| **Total cases** | **199** |
| Manual golden cases | 174 |
| Independently constructed boundary cases | 25 |
| Equivalence groups | 1 (2 members) |
| Non-equivalent pairs | 1 |
| Rejected counterexamples | 3 |
| Error categories | 22 (all used by negatives) |

The corpus covers integers and shortest encoding, negative-integer bounds, map
key byte order, duplicate keys, indefinite lengths, strict UTF-8, floats
(including NaN, infinity, and negative zero), tags/bignums, unknown/missing/wrong
schema fields, trailing bytes, truncation, and the resource boundaries
(1 MiB input, depth 32, 65,536 nodes including map keys). The equivalence group
`eq-env-default-x-false` proves that `{v:1}` and `{v:1,x:false}` normalize to the
same canonical bytes; the non-equivalent pair `neq-nfc-nfd` proves that NFC and
NFD text remain distinct.

## Reproduce

From the repository root:

```bash
python3 docs/designs/v29-g0/validate_g0_artifacts.py
python3 docs/designs/v29-g0/validate_pgagent_component_freeze.py
uv run python v29/tests/test_g5_cbor_profile.py
```

The test prefers the pinned Rust `1.96.0` toolchain when `rustup` provides it,
builds the std-only crate with `--offline --locked`, and writes build artifacts
under `v29/.scratch/g5-cbor-freeze/rust-target`. No network is used.

## Non-goals and remaining boundaries

- No formal V29 envelope schema; `synthetic-envelope-v1` is test-only.
- No final V29 receipt/evidence digest domain; the profile's
  `SHA-256(host canonical bytes)` remains an experiment-local definition.
- No G5 executor, G6 guest build, or G7 host-import implementation.
- No owner signoff, activation record, approval, or production enablement.
- The root G0 freeze index is still `candidate / not signed`.
