# V30 K0.1 Contracts

This directory freezes the WIT byte copy and 16 static, language-neutral decision inputs for K0.1. The JSON fixtures mirror the WIT record shape only for contract inspection; the `binding` values copied from the research probe are not the K0.3 product CBOR identity.

`manifest.toml` is the K0.1 version entry. Its `build.lock_path` is a fixed future reference only; K0.1 does not require that file to exist. Later cards may append under `[extensions.<owner>]` but may not rewrite K0.1-owned tables.

`expected.json` expresses operation semantics and faults, never offer IDs. The K0.1 test independently derives the expected semantic result, checks ID permutations and next-state semantics, and reports `not_run` for component execution, engine, PG, provider, and K0 merge work.

The gate does not prove resistance to a fully self-consistent rewrite of the WIT design, manifest, fixtures, and expected values; that case remains `not_run`. It also does not prove Blood/Wasmtime equivalence. The K0.1 machine checks are contract consistency and deterministic fixture checks, not a K0.4 component execution result.
