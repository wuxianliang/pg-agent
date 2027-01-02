#!/usr/bin/env bash
# Offline, dependency-free two-round clean build for the G9-2 Rust reference
# protocol / formal vector oracle crate (L/rust/async).
#
# Requirements verified (fail-closed):
#   * cargo +1.99.1 test --offline --locked passes (SHA-256 NIST + digest pins + wire vectors)
#   * two independent clean CARGO_HOME and CARGO_TARGET_DIR directories produce
#     byte-identical reference binaries (with --remap-path-prefix)
#   * running each binary emits byte-identical vector catalog JSON
#   * if the checked-in v29/wasm/vectors/g9-async.json exists, its bytes equal
#     the freshly generated catalog byte-for-byte
#   * build.json (0600) is written into OUT_DIR (never the source tree or repo root)
#
# Env:
#   OUT_DIR   output directory (defaults to a new private mktemp directory)
set -euo pipefail
export LC_ALL=C
export LANG=C
export TZ=UTC
export RUSTUP_AUTO_INSTALL=0
export CARGO_NET_OFFLINE=true
umask 077

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../../../../.." && pwd)"
MANIFEST="$SCRIPT_DIR/Cargo.toml"
VECTORS_PIN="$REPO_ROOT/v29/wasm/vectors/g9-async.json"

OUT_DIR="${OUT_DIR:-}"
if [ -z "$OUT_DIR" ]; then
  OUT_DIR="$(mktemp -d "${TMPDIR:-/tmp}/g9-rust-async-out-XXXXXXXX")"
fi
mkdir -p "$OUT_DIR"
OUT_DIR="$(cd "$OUT_DIR" && pwd)"
case "$OUT_DIR" in
  "$SCRIPT_DIR"|"$SCRIPT_DIR/"*|"$REPO_ROOT")
    echo "refusing source-tree or repo-root OUT_DIR" >&2
    exit 2
    ;;
esac

TOOLCHAIN="1.99.1"
rustc_ver="$(rustc +"$TOOLCHAIN" --version)"
cargo_ver="$(cargo +"$TOOLCHAIN" --version)"

TMP_BASE="$(mktemp -d "${TMPDIR:-/tmp}/g9-rust-async-work-XXXXXXXX")"
trap 'rm -rf "$TMP_BASE"' EXIT

sha256_file() {
  shasum -a 256 "$1" | awk '{print $1}'
}

bin_hashes=()
vec_hashes=()
for r in 1 2; do
  w="$TMP_BASE/r$r"
  mkdir -p "$w/home" "$w/target" "$w/work"
  touch "$w/home/config.toml"
  remap_flags="--remap-path-prefix=$w=/g9-ref-work"
  (
    cd "$w/work"
    env CARGO_HOME="$w/home" CARGO_TARGET_DIR="$w/target" RUSTFLAGS="$remap_flags" \
      cargo +"$TOOLCHAIN" test --manifest-path "$MANIFEST" --offline --locked
    env CARGO_HOME="$w/home" CARGO_TARGET_DIR="$w/target" RUSTFLAGS="$remap_flags" \
      cargo +"$TOOLCHAIN" build --release --manifest-path "$MANIFEST" --offline --locked
  )
  bin="$w/target/release/g9-rust-async-reference"
  test -x "$bin"
  "$bin" > "$OUT_DIR/vectors.r$r.json"
  chmod 600 "$OUT_DIR/vectors.r$r.json"
  bin_hashes+=("$(sha256_file "$bin")")
  vec_hashes+=("$(sha256_file "$OUT_DIR/vectors.r$r.json")")
done

if [ "${bin_hashes[0]}" != "${bin_hashes[1]}" ]; then
  echo "reference binary bytes differ between clean rounds" >&2
  exit 1
fi
if [ "${vec_hashes[0]}" != "${vec_hashes[1]}" ]; then
  echo "generated vector JSON bytes differ between clean rounds" >&2
  exit 1
fi

if [ -f "$VECTORS_PIN" ]; then
  if ! cmp -s "$OUT_DIR/vectors.r1.json" "$VECTORS_PIN"; then
    echo "checked-in V/g9-async.json differs from Rust reference generator output" >&2
    exit 1
  fi
fi

cp "$OUT_DIR/vectors.r1.json" "$OUT_DIR/vectors.json"
chmod 600 "$OUT_DIR/vectors.json"
rm -f "$OUT_DIR/vectors.r1.json" "$OUT_DIR/vectors.r2.json"

bin_sha="${bin_hashes[0]}"
vec_sha="${vec_hashes[0]}"
cat > "$OUT_DIR/build.json" <<EOF
{
  "schema": "v29-g9-rust-async-reference-build-v1",
  "status": "PASS",
  "scope": "Rust reference protocol/vector oracle build only; not G9-2 or G9-S1 product PASS",
  "package": "g9-rust-async-reference",
  "toolchain": "$TOOLCHAIN",
  "rustc_version": "$rustc_ver",
  "cargo_version": "$cargo_ver",
  "offline_locked": true,
  "external_dependencies": 0,
  "rounds": 2,
  "clean_target_dirs_distinct": true,
  "binary_sha256": "$bin_sha",
  "binary_byte_identical_across_rounds": true,
  "vectors_sha256": "$vec_sha",
  "vectors_byte_identical_across_rounds": true
}
EOF
chmod 600 "$OUT_DIR/build.json"
echo "g9-rust-async-reference build=PASS rounds=2 binary_sha256=$bin_sha vectors_sha256=$vec_sha out_dir=$OUT_DIR"
