# V29 G5 pinned resolver

Standalone offline Rust resolver copied from the DIG-SURFACE spike
(`v29/.scratch/g5-spikes/dig-surface/resolver/`).  It resolves an actual
component's canonical surface and an independent expected WIT contract into
the same `V29SURF` model-1 payload.

The spike copy is preserved read-only.  This copy differs only in:

- `Cargo.toml`: standalone `[workspace]`, `rust-version = "1.99.1"`, and a
  `sha2` build-dependency;
- `build.rs`: derives the parser coordinate from `Cargo.lock` and fails the
  build if `wasmparser` or `wit-parser` is not exactly `0.263.0`;
- `src/main.rs`: reports the build-time parser coordinate and Cargo.lock
  digest instead of hard-coded version strings, and drops the observation-only
  `-v1` coordinate branch;
- `rust-toolchain.toml`: pins Rust 1.99.1.

`src/pgagent_component.rs` and `src/strict_json.rs` remain byte-identical to
the DIG-SURFACE copies.  No pgrx dependency is required.

## Reproducible build

From the repository root:

```bash
python3 v29/wasm/pgagent_wasm/resolver/build.py \
  --out-dir v29/.scratch/g5-resolver-pin/build --builds 2 --json
```

The helper runs `cargo +1.99.1 build --release --locked --offline` twice in
clean directories with `CARGO_NET_OFFLINE=true`, `-C debuginfo=0`,
`-C strip=symbols`, and path remaps for the clean build directory and the
cargo registry source.  It exits non-zero if the two binaries differ.

The pinned binary digest and source digest are recorded in
`v29/wasm/pgagent_wasm/resolver_manifest.json`.  Reproducibility is claimed
only for the recorded host/toolchain combination.

## Test pin helper

`resolver_pin.py` is the shared helper for the G5 expected-contract,
admission and trust-chain gates.  It verifies the manifest source/binary/
parser/pin-helper digests, then builds or reuses the pinned binary under
`v29/.scratch/g5-resolver-pin/gate-build`.  A missing or mismatched cache is
rebuilt with `--locked --offline` and re-verified; the observation-only spike
v1 resolver is no longer a default gate resolver.
