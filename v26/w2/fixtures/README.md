# Lane A generated fixture payloads

This directory is Lane-A-owned. Generated payloads are produced only by:

```bash
uv run --frozen python v26/w2/sql/generate_fixtures.py
```

Do not hand-edit generated files. The authoritative operator notes are in `v26/w2/sql/README.md`.

Key files after a successful real generation:

- `external/**` — scratch-only external test-ref bytes, including benign positive A, tampered source B, valid negative/swap cwasm B, and malformed cwasm fixtures;
- `catalog-coordinates.json` — machine protocol consumed by the harness (`seed_order`, per-case coordinates, DDL-negative expectations);
- `manifest.json` — schema `v26-w2-fixture-manifest-v1`, with path/sha256/byte length/role/generation-input digests for every emitted payload file other than the necessarily self-excluded manifest itself.

`catalog-coordinates.json` and generated SQL intentionally retain `@W2_REPO_ROOT@`; the harness substitutes the absolute repository root before executing SQL. These external references are test fixtures only. Production external-reference resolver, immutability, access control, and GC semantics remain `missing`.
