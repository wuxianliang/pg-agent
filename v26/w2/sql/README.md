# Lane A notes — v26 W2 catalog / trust-chain fixtures

Date: 2026-12-05 · Status: spike-local lane implementation · Ownership: Lane A only (`v26/w2/sql/**`, `v26/w2/fixtures/**`)

These notes are the Lane A interface/operating contract. They do not amend the frozen sections of `v26/w2/README.md`, the authoritative DDL, or any Lane B/C file.

---

## 1. What Lane A emits

`v26/w2/sql/generate_fixtures.py` is the only generator. A successful real run emits:

- `v26/w2/sql/generated/010_seed_positive_chain.sql` — complete positive zero-import state-probe chain: one artifact, exactly one approval for that artifact, exact runtime build coordinate, exact attestation.
- `v26/w2/sql/generated/011_seed_zero_import_negative_chain.sql` — complete chain for the host-import negative component used by `W2-ZI-01`; the chain is valid so rejection must occur at ABI/zero-import validation, not at catalog verification.
- `v26/w2/sql/generated/020...025_*.sql` — separate runtime-negative artifact rows for `W2-01B`, `W2-02B`, `W2-02C`, `W2-03A`, `W2-03B`, and `W2-03C`. Separate artifact digests are deliberate: reusing the positive artifact row would either violate the DDL primary key or leave the positive exact build/attestation visible to the loader.
- `v26/w2/sql/generated/110_ddl_negative_w2_01a_source_inline.sql` — inline tampered `source_blob` with the original `source_digest`; expected write-time constraint is exactly `artifact_source_blob_digest_match`.
- `v26/w2/sql/generated/111_ddl_negative_w2_02a_cwasm_inline.sql` — transaction-local valid artifact scaffold plus inline tampered `cwasm_blob` with the original `cwasm_digest`; expected constraint is exactly `artifact_build_cwasm_blob_digest_match`.
- `v26/w2/sql/generated/112_ddl_negative_w2_02c_attestation_fk.sql` — transaction-local valid artifact/approval/build scaffold followed by a coordinate-mismatched attestation; expected composite FK is exactly `artifact_build_attestation_exact_build_fk`.
- `v26/w2/fixtures/external/**` — scratch-only external test-ref bytes (see §5).
- `v26/w2/fixtures/catalog-coordinates.json` — machine execution protocol for the harness: seed order, per-case artifact/build/approval/attestation coordinates, declared vs actual external-byte digests, and DDL-negative expectations.
- `v26/w2/fixtures/manifest.json` — frozen payload inventory schema `v26-w2-fixture-manifest-v1` (see §7).

The static SQL templates are in `v26/w2/sql/templates/**`. The generator renders them; manual edits under `sql/generated/` are not authoritative.

---

## 2. Required inputs and generation command

Real generation requires all of the following Lane B/C inputs. It does not use self-test mock data and does not hand-copy digests:

1. `v26/w2/components/probe-contract.json`;
2. positive component bytes, normally `v26/w2/components/artifacts/w2-state-probe.component.wasm`;
3. host-import negative component bytes, normally `v26/w2/components/artifacts/w2-host-import-negative.component.wasm`;
4. `v26/w2/pgrx/runtime-manifest.json` containing exactly one distinct lowercase hex `engine_fingerprint` and one distinct lowercase hex `compiler_options_digest`, plus an explicit spike/non-production/missing marker;
5. Lane B's offline cwasm compiler entry in `v26/w2/pgrx/Cargo.toml`.

Run from the repository root:

```bash
uv run --frozen python v26/w2/sql/generate_fixtures.py
```

Useful validation modes:

```bash
uv run --frozen python v26/w2/sql/generate_fixtures.py --dry-run
uv run --frozen python v26/w2/sql/generate_fixtures.py --self-test
```

`--dry-run` validates and resolves real inputs without compiling or writing. `--self-test` uses ephemeral mock inputs and a fake compiler in a temporary directory below Lane A's fixtures directory, verifies byte-for-byte repeat generation, and cleans up; it never reads real Lane B/C inputs and never writes final fixtures.

The real compiler invocation is exactly the frozen shape (implemented without a shell):

```bash
CARGO_NET_OFFLINE=true RUSTUP_AUTO_INSTALL=0 \
rustup run 1.96.0 cargo run --manifest-path v26/w2/pgrx/Cargo.toml \
  --bin w2_cwasm_compile -- <input-component.wasm> <output.cwasm>
```

Each component is compiled twice into a Lane-A-private temporary directory and the two outputs must be byte-identical; otherwise generation fails rather than freezing a nondeterministic fixture.

### Probe-contract consumption rule

The frozen README does not specify a JSON schema beyond required content. The generator therefore uses a conservative consumer adapter:

- the exact ABI string `w2-pgagent-fiber-step-v1` must occur in the contract;
- positive/host-import component paths are preferred from `components.positive-state-probe.artifact` and `components.host-import-negative.artifact`, with the frozen artifact filenames as fallback;
- the actual SHA-256 of each selected `.component.wasm` must occur in the contract in a context containing the corresponding positive/state-probe or host-import-negative identity;
- a matching byte-length field must occur near that digest;
- positive and negative component paths and digests must differ.

This is input validation only; it does not redefine Lane C's contract schema. If Lane C changes schema shape, the adapter fails closed rather than guessing.

---

## 3. Catalog seed semantics

All runtime seed scripts insert rows in dependency order inside one transaction:

1. `pgagent_wasm.artifact`;
2. `pgagent_wasm.artifact_approval`;
3. `pgagent_wasm.artifact_build`;
4. `pgagent_wasm.artifact_build_attestation` except for the intentional `W2-02C` missing-attestation runtime variant.

The harness should execute the seeds in `catalog-coordinates.json.seed_order` against a fresh scratch database after loading the authoritative `v26/contracts/schema/0002_pgagent_wasm_catalog.sql` unchanged. Lane A never copies, edits, relaxes, or shadows that DDL.

The runtime-negative matrix is:

| case | catalog shape | expected runtime stop |
|---|---|---|
| `W2-01B` | declared positive source A digest; external ref resolves to tampered source B | `artifact_source_verify` |
| `W2-02B` | declared positive cwasm A digest; external ref resolves to valid negative cwasm B | `cwasm_bytes_verify` |
| `W2-02C` | valid artifact/approval/build, no attestation | `attestation_verify` |
| `W2-03A` | only catalog build engine fingerprint differs from current runtime | `build_coordinate_verify` |
| `W2-03B` | only catalog compiler-options digest differs from current runtime | `build_coordinate_verify` |
| `W2-03C` | digest-matched but deterministic malformed cwasm bytes, complete chain | `cwasm_deserialize` |
| `W2-ZI-01` | complete valid chain for host-import negative component | `abi_validate` |

`W2-03A/B` mismatch digests are derived at generation time by domain-separated SHA-256 from the current runtime coordinates; they are not hard-coded. `W2-03C` malformed bytes are deterministic ASCII/domain bytes incorporating the positive cwasm digest binary value; they are not compiler output.

---

## 4. Spike-local artifact/descriptor derivation — not production

Production `artifact_digest` derivation and descriptor canonicalization are explicitly `missing`. Lane A therefore uses a clearly labelled spike-local construction only:

```text
descriptor canonical bytes = UTF-8 JSON, object keys sorted recursively,
                             no insignificant whitespace, trailing LF
descriptor_digest         = sha256(descriptor canonical bytes), lowercase hex
artifact_digest           = sha256(
    b"v26-w2-spike-artifact-digest-v1\0"
    || source_digest_bytes || b"\0"
    || descriptor_digest_bytes || b"\0"
    || artifact_role_utf8
  ), lowercase hex
```

The descriptor itself is a spike JSON object containing the case id, artifact role, ABI version, declared source digest, probe-contract digest, expected result, and explicit non-production marker. Approval IDs and attestation IDs are deterministic UUID-shaped values derived by domain-separated SHA-256 with UUID version/variant bits. The fixed timestamps and policy strings are fixture data, not production approval-policy semantics.

These derivations are recorded in both `catalog-coordinates.json` and `manifest.json`. They must not be cited as production artifact identity, descriptor schema, approval policy, builder authentication, or external-reference semantics.

---

## 5. External test-ref bytes and path placeholder

`source_ref` and `cwasm_ref` in runtime seeds use this literal placeholder shape:

```text
@W2_REPO_ROOT@/v26/w2/fixtures/external/<filename>
```

The generator intentionally leaves `@W2_REPO_ROOT@` unresolved. The harness must substitute the absolute repository root before executing SQL. If the root text contains a single quote, substitution must be SQL-literal-safe; in the normal workspace it is a plain absolute path. These refs are scratch-only resolver fixtures, not production external-ref semantics.

External payload files are:

| file | role |
|---|---|
| `source-positive-a.component.wasm` | benign positive source A, byte-identical to Lane C positive component |
| `source-positive-b-tampered.component.wasm` | deterministic middle-bit tamper of positive source A |
| `source-negative-host-import.component.wasm` | benign host-import negative component source |
| `cwasm-positive-a.cwasm` | positive offline compiler output |
| `cwasm-positive-b-swapped.cwasm` | byte-identical copy of valid negative cwasm, used as the swapped B file while catalog declares positive A digest |
| `cwasm-negative-host-import.cwasm` | negative offline compiler output |
| `cwasm-malformed.cwasm` | deterministic malformed non-cwasm bytes |

Interface note: Lane B's draft resolver may require an executor-side scratch root such as `W2_FIXTURE_ROOT`. Lane A does not own that setting. The generated refs all resolve below `<repo>/v26/w2/fixtures/external` after the documented substitution; harness/executor integration must configure any such root before backend start and keep it lexically aligned with the refs (or use an equivalently laid-out scratch copy). Production external-ref immutability, access control, and GC remain `missing`.

---

## 6. DDL-negative script discipline

The three `11x_*.sql` files are input scripts for write-time rejection cases. They are not runtime seeds and `execute_step` must not be called for those cases.

Each script starts its own transaction. The expected constraint error aborts that transaction; the harness/direct driver should roll back or close it. The trailing `ROLLBACK` is residue protection if the constraint unexpectedly does not fire; in that unexpected case the case is still a failure because no SQLSTATE/constraint was observed. Do not run these scripts inside an outer transaction if exact write-time error attribution is required.

Observed Lane C harness run `w2-20261205T024454Z-79266x699000` used the current catalog-coordinate bytes (`sha256=4e6e5b48aa797f928ef40e80fa10a18d536f87b9a04f9f90c1163b46b59ba2c9`) and reported passes for the intended exact boundaries: SQLSTATE `23514` / `artifact_source_blob_digest_match`, SQLSTATE `23514` / `artifact_build_cwasm_blob_digest_match`, and SQLSTATE `23503` / `artifact_build_attestation_exact_build_fk`. That run is Lane C's evidence, not a Lane A claim of final closeout approval.

---

## 7. Manifest schema and reproducibility

`v26/w2/fixtures/manifest.json` is canonical UTF-8 JSON with sorted object keys and schema `v26-w2-fixture-manifest-v1`. For every payload file emitted by the generator it records:

- repo-relative `path`;
- actual lowercase SHA-256 `sha256`;
- byte length `bytes`;
- machine `role`;
- `generation_input_digests` for the relevant probe contract, runtime manifest, component bytes, cwasm intermediate, compiler command shape, and SQL template.

The manifest also records global input file digests, template digests, generator digest/version, exact frozen compiler command shape, derived mismatch/tamper/malformed digests, spike-local artifact derivation, and non-production status.

`manifest.json` does not contain a self-entry. A finite file cannot practically embed the SHA-256 fixed point of its own final bytes; adding sidecar hashes only moves the same recursion. The schema therefore defines coverage as every other emitted payload file and makes the self-omission explicit rather than pretending to solve the self-reference problem. Harnesses can independently hash the canonical manifest file itself.

Determinism rule: identical probe contract, component bytes, runtime manifest, templates, generator, and frozen compiler behavior produce byte-identical external payloads, SQL, coordinates, and manifest. The generator compiles each component twice and fails if compiler output differs.

---

## 8. Boundaries and known interface ambiguity

- Lane A does not implement or validate component ABI internals; it consumes Lane C's contract and artifact digests.
- Lane A does not implement the loader, external resolver, fingerprint semantics, or runtime evidence events; those are Lane B/C responsibilities.
- The exact JSON schemas of `probe-contract.json` and `runtime-manifest.json` are not frozen beyond their required content. Lane A's adapter is intentionally fail-closed; schema drift is an integration stop, not something to silence.
- The executor-side external-ref root/environment contract is an active Lane B/C integration ambiguity. Lane A's obligation is limited to emitting controlled files and documented absolute refs under `v26/w2/fixtures/external/**`.
- These fixtures are spike-grade evidence inputs only. They do not authorize production implementation or enablement, C1 approval, composition-face production acceptance, contract upgrade, host imports, production external refs, or scope expansion.
