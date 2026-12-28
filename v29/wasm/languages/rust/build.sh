#!/usr/bin/env bash
# V29 G6-2 formal Rust `v29-harness-envelope-v1` guest build — fail-closed.
#
# Offline, dependency-free build of this crate into the declared
# `pgagent:fiber-core@1.0.0#fiber` component:
#
#   cargo build --release --locked --offline --target wasm32-unknown-unknown
#     -> core wasm (zero imports, exports exactly memory/cabi_realloc/step)
#     -> wasm-tools component embed <contract WIT> --world fiber
#     -> wasm-tools component new
#     -> append the `pgagent:component` admission declaration custom section
#     -> wasm-tools validate + wasm-tools component targets <WIT> --world fiber
#
# Gates (any failure exits non-zero and publishes nothing):
#   * toolchain.lock pins: rustc/cargo/wasm-tools versions and binary SHA-256,
#     the wasm32-unknown-unknown target, one-package Cargo.lock, no_std source
#   * two independent clean rounds (private CARGO_TARGET_DIR/CARGO_HOME) with
#     byte-identical core / component / declared digests
#   * core: validate, zero imports, exports exactly cabi_realloc+memory+step
#   * component: validate, zero imports, exactly one outer export `step`,
#     WIT surface equals the frozen contract signature
#   * declared component: validate, still targets `world fiber`, <= 65536 B,
#     zero imports, exactly one outer export `step`
#   * network denied for cargo when sandbox-exec is available; always --offline
#
# OUT_DIR is the only output location. Environment overrides:
#   OUT_DIR         output directory (relative paths resolve from repo root)
#   RUSTC_BIN       rustc binary to use (still SHA-256 pinned)
#   CARGO_BIN       cargo binary to use (still SHA-256 pinned)
#   WASM_TOOLS_BIN  wasm-tools binary to use (still SHA-256 pinned)
#   KEEP_WORK=1     keep the private temp work directory
set -euo pipefail
export LC_ALL=C
export LANG=C
export TZ=UTC
umask 022

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../../../.." && pwd)"
LOCK_FILE="$SCRIPT_DIR/toolchain.lock"
CONTRACT_WIT="$REPO_ROOT/v29/wasm/pgagent_wasm/contracts/pgagent-fiber-core-1.0.0-fiber/expected.wit"
CARGO_MANIFEST="$SCRIPT_DIR/Cargo.toml"
CARGO_LOCK="$SCRIPT_DIR/Cargo.lock"

# Exact admission declaration used by the G5 fixture lane; the JSON is
# canonical (sorted keys, compact separators) and must stay byte-stable.
DECLARATION='{"capabilities":[],"component":{"package":"pgagent:fiber-core","version":"1.0.0","world":"fiber"},"exports":["step"],"imports":[],"profile":"v29-wasm-admission-profile-v1","schema":"v29-wasm-admission-declaration-v1","schema_version":1}'
DECLARATION_BYTES=236
DECLARATION_SECTION_NAME="pgagent:component"

CORE_EXPORTS_EXPECTED="cabi_realloc memory step"
STEP_WIT_LINE='export step: func(input: list<u8>) -> result<list<u8>, string>;'

OUT_DIR="${OUT_DIR:-$REPO_ROOT/v29/.scratch/g6-2-rust/build}"
case "$OUT_DIR" in
  /*) ;;
  *) OUT_DIR="$REPO_ROOT/$OUT_DIR" ;;
esac

log() { printf '[rust-build] %s\n' "$*"; }
fail() { printf '[rust-build] ERROR: %s\n' "$*" >&2; exit 1; }

# Never publish into the source tree or the repository root itself.
case "$OUT_DIR" in
  "$SCRIPT_DIR"|"$SCRIPT_DIR/"|"$REPO_ROOT"|"$REPO_ROOT/")
    fail "refusing to use the source tree as OUT_DIR ($OUT_DIR); choose another OUT_DIR"
    ;;
esac
# Fail closed: a failed build must not leave a previous build's artifacts
# behind, so only our four outputs are cleared up front.
mkdir -p "$OUT_DIR"
rm -f "$OUT_DIR/core.wasm" "$OUT_DIR/component.wasm" "$OUT_DIR/declared.wasm" "$OUT_DIR/build.json"

sha256_file() {
  local path="$1"
  if command -v shasum >/dev/null 2>&1; then
    shasum -a 256 "$path" | awk '{print $1}'
  elif command -v sha256sum >/dev/null 2>&1; then
    sha256sum "$path" | awk '{print $1}'
  else
    fail "neither shasum nor sha256sum is available"
  fi
}

sha256_stdin() {
  if command -v shasum >/dev/null 2>&1; then
    shasum -a 256 | awk '{print $1}'
  else
    sha256sum | awk '{print $1}'
  fi
}

lock_get() {
  local key="$1"
  sed -n "s/^[[:space:]]*${key}[[:space:]]*=[[:space:]]*\"\\([^\"]*\\)\".*/\\1/p" "$LOCK_FILE" | head -n 1
}

run_tool() {
  local label="$1" log_file="$2"
  shift 2
  if ! "$@" >"$log_file" 2>&1; then
    printf '[rust-build] ERROR: %s failed\n' "$label" >&2
    tail -n 40 "$log_file" >&2 || true
    exit 1
  fi
}

require_tool_version() {
  local label="$1" actual="$2" expected="$3"
  case "$actual" in
    *"$expected"*) ;;
    *) fail "$label version mismatch: expected '$expected', got: $actual" ;;
  esac
}

# ---------------------------------------------------------------------------
# 1. Toolchain pins.
# ---------------------------------------------------------------------------
[ -f "$LOCK_FILE" ] || fail "missing toolchain.lock: $LOCK_FILE"
[ -f "$CARGO_MANIFEST" ] || fail "missing Cargo.toml: $CARGO_MANIFEST"
[ -f "$CARGO_LOCK" ] || fail "missing Cargo.lock: $CARGO_LOCK"
[ -f "$SCRIPT_DIR/src/lib.rs" ] || fail "missing src/lib.rs"
[ -f "$CONTRACT_WIT" ] || fail "missing contract WIT: $CONTRACT_WIT"

lock_toolchain="$(lock_get rust_toolchain)"
lock_rust_release="$(lock_get rust_release)"
lock_rustc_version="$(lock_get rustc_version)"
lock_rustc_sha256="$(lock_get rustc_sha256)"
lock_cargo_version="$(lock_get cargo_version)"
lock_cargo_sha256="$(lock_get cargo_sha256)"
lock_wasm_target="$(lock_get wasm_target)"
lock_wasm_tools_version="$(lock_get wasm_tools_version)"
lock_wasm_tools_sha256="$(lock_get wasm_tools_sha256)"
lock_component_limit="$(lock_get component_bytes_limit)"

for pin in lock_toolchain lock_rust_release lock_rustc_version lock_rustc_sha256 \
  lock_cargo_version lock_cargo_sha256 lock_wasm_target lock_wasm_tools_version \
  lock_wasm_tools_sha256 lock_component_limit; do
  [ -n "${!pin}" ] || fail "toolchain.lock is missing $pin"
done

if [ -n "${RUSTC_BIN:-}" ]; then
  rustc_bin="$RUSTC_BIN"
elif command -v rustup >/dev/null 2>&1; then
  rustc_bin="$(rustup which --toolchain "$lock_toolchain" rustc 2>/dev/null || true)"
else
  rustc_bin=""
fi
[ -n "$rustc_bin" ] || fail "cannot resolve rustc for toolchain $lock_toolchain (install rustup or set RUSTC_BIN)"
[ -x "$rustc_bin" ] || fail "rustc is not executable: $rustc_bin"

if [ -n "${CARGO_BIN:-}" ]; then
  cargo_bin="$CARGO_BIN"
elif command -v rustup >/dev/null 2>&1; then
  cargo_bin="$(rustup which --toolchain "$lock_toolchain" cargo 2>/dev/null || true)"
else
  cargo_bin=""
fi
[ -n "$cargo_bin" ] || fail "cannot resolve cargo for toolchain $lock_toolchain (install rustup or set CARGO_BIN)"
[ -x "$cargo_bin" ] || fail "cargo is not executable: $cargo_bin"

if [ -n "${WASM_TOOLS_BIN:-}" ]; then
  wasm_tools="$WASM_TOOLS_BIN"
elif command -v wasm-tools >/dev/null 2>&1; then
  wasm_tools="$(command -v wasm-tools)"
else
  wasm_tools="/opt/homebrew/bin/wasm-tools"
fi
[ -x "$wasm_tools" ] || fail "wasm-tools is not executable: $wasm_tools"

rustc_version_out="$("$rustc_bin" -vV 2>&1)" || fail "rustc -vV failed"
rustc_version_line="$(printf '%s\n' "$rustc_version_out" | head -n 1)"
[ "$rustc_version_line" = "rustc $lock_rustc_version" ] || \
  fail "rustc version mismatch: expected 'rustc $lock_rustc_version', got: $rustc_version_line"
require_tool_version "rustc release" "$rustc_version_out" "release: $lock_rust_release"

cargo_version_out="$("$cargo_bin" -V 2>&1)" || fail "cargo -V failed"
[ "$cargo_version_out" = "cargo $lock_cargo_version" ] || \
  fail "cargo version mismatch: expected 'cargo $lock_cargo_version', got: $cargo_version_out"

wasm_tools_version_out="$("$wasm_tools" --version 2>&1)" || fail "wasm-tools --version failed"
[ "$wasm_tools_version_out" = "wasm-tools $lock_wasm_tools_version" ] || \
  fail "wasm-tools version mismatch: expected 'wasm-tools $lock_wasm_tools_version', got: $wasm_tools_version_out"

actual_rustc_sha256="$(sha256_file "$rustc_bin")"
[ "$actual_rustc_sha256" = "$lock_rustc_sha256" ] || \
  fail "rustc SHA-256 mismatch: expected $lock_rustc_sha256, got $actual_rustc_sha256"
actual_cargo_sha256="$(sha256_file "$cargo_bin")"
[ "$actual_cargo_sha256" = "$lock_cargo_sha256" ] || \
  fail "cargo SHA-256 mismatch: expected $lock_cargo_sha256, got $actual_cargo_sha256"
actual_wasm_tools_sha256="$(sha256_file "$wasm_tools")"
[ "$actual_wasm_tools_sha256" = "$lock_wasm_tools_sha256" ] || \
  fail "wasm-tools SHA-256 mismatch: expected $lock_wasm_tools_sha256, got $actual_wasm_tools_sha256"

sysroot="$("$rustc_bin" --print sysroot 2>&1)" || fail "rustc --print sysroot failed"
if ! ls "$sysroot/lib/rustlib/$lock_wasm_target/lib"/libcore-*.rlib >/dev/null 2>&1; then
  fail "target $lock_wasm_target is not installed for toolchain $lock_toolchain"
fi

# Static intent markers: the crate must stay no_std and dependency-free.
grep -Fq '#![no_std]' "$SCRIPT_DIR/src/lib.rs" || fail "src/lib.rs no longer declares #![no_std]"
lock_packages="$(grep -c '^\[\[package\]\]' "$CARGO_LOCK" || true)"
[ "$lock_packages" -eq 1 ] || \
  fail "Cargo.lock must contain exactly the root package (zero dependencies), found $lock_packages"

# Contract WIT surface must still be the frozen world/export signature.
grep -Fq 'world fiber' "$CONTRACT_WIT" || fail "contract WIT no longer declares 'world fiber'"
grep -Fq "$STEP_WIT_LINE" "$CONTRACT_WIT" || fail "contract WIT step signature drifted from '$STEP_WIT_LINE'"

log "toolchain: rustc $lock_rustc_version, cargo $lock_cargo_version, wasm-tools $lock_wasm_tools_version, target $lock_wasm_target"
log "OUT_DIR=$OUT_DIR"

# ---------------------------------------------------------------------------
# 2. Component assembly helpers.
# ---------------------------------------------------------------------------
# Append a wasm custom section. The declaration payload is small and the name is
# short, but the section body crosses 127 bytes, so the LEB128 length is real.
append_declaration() {
  local component="$1" out="$2"
  local payload_len name_len body_len
  payload_len="$(printf '%s' "$DECLARATION" | wc -c | tr -d '[:space:]')"
  [ "$payload_len" -eq "$DECLARATION_BYTES" ] || \
    fail "declaration payload is $payload_len bytes, expected $DECLARATION_BYTES"
  name_len="${#DECLARATION_SECTION_NAME}"
  body_len=$(( name_len + payload_len + 1 ))  # +1 for the name-length prefix
  {
    cat "$component"
    printf '\000'                               # custom section id 0
    emit_uleb "$body_len"
    emit_uleb "$name_len"
    printf '%s' "$DECLARATION_SECTION_NAME"
    printf '%s' "$DECLARATION"
  } >"$out"
}

emit_uleb() {
  local value="$1" byte
  while :; do
    byte=$(( value & 0x7f ))
    value=$(( value >> 7 ))
    if [ "$value" -ne 0 ]; then
      byte=$(( byte | 0x80 ))
    fi
    printf '%b' "$(printf '\\%03o' "$byte")"
    if [ "$value" -eq 0 ]; then
      break
    fi
  done
}

# ---------------------------------------------------------------------------
# 3. One clean build round.
# ---------------------------------------------------------------------------
build_round() {
  local round="$1" dir="$2"
  mkdir -p "$dir/target" "$dir/cargo-home" "$dir/logs"
  local logs="$dir/logs"
  local core="$dir/core.wasm"
  local component="$dir/component.wasm"
  local declared="$dir/declared.wasm"

  log "round $round: cargo build (private CARGO_TARGET_DIR/CARGO_HOME, offline)"
  local -a cargo_env=(
    "CARGO_TARGET_DIR=$dir/target"
    "CARGO_HOME=$dir/cargo-home"
    "CARGO_NET_OFFLINE=true"
    "CARGO_INCREMENTAL=0"
    "RUSTC=$rustc_bin"
  )
  local -a cargo_cmd=(
    "$cargo_bin" build --release --locked --offline
    --target "$lock_wasm_target"
    --manifest-path "$CARGO_MANIFEST"
  )
  if [ -x /usr/bin/sandbox-exec ]; then
    run_tool "round $round cargo build" "$logs/cargo-build.log" \
      /usr/bin/sandbox-exec -p '(version 1)(allow default)(deny network*)' \
      env -u RUSTFLAGS -u CARGO_ENCODED_RUSTFLAGS -u CARGO_BUILD_RUSTFLAGS \
      "${cargo_env[@]}" "${cargo_cmd[@]}"
    R_NETWORK_SANDBOX="sandbox-exec:deny-network"
  else
    log "round $round: warning: sandbox-exec unavailable; relying on --offline"
    run_tool "round $round cargo build" "$logs/cargo-build.log" \
      env -u RUSTFLAGS -u CARGO_ENCODED_RUSTFLAGS -u CARGO_BUILD_RUSTFLAGS \
      "${cargo_env[@]}" "${cargo_cmd[@]}"
    R_NETWORK_SANDBOX="unavailable"
  fi

  local artifact="$dir/target/$lock_wasm_target/release/v29_g6_rust_envelope_guest.wasm"
  [ -f "$artifact" ] || fail "round $round: cargo produced no wasm at $artifact"
  cp "$artifact" "$core"

  run_tool "round $round core validate" "$logs/core-validate.log" \
    "$wasm_tools" validate "$core"
  run_tool "round $round core print" "$logs/core.print" \
    "$wasm_tools" print "$core"

  local core_imports core_exports
  core_imports="$(grep -cE '^  \(import[[:space:]]' "$logs/core.print" || true)"
  [ "$core_imports" -eq 0 ] || fail "round $round: core has $core_imports imports (expected 0)"
  core_exports="$(sed -n 's/^  (export "\([^"]*\)".*/\1/p' "$logs/core.print" | sort | tr '\n' ' ' | sed 's/[[:space:]]*$//')"
  [ "$core_exports" = "$CORE_EXPORTS_EXPECTED" ] || \
    fail "round $round: core exports are [$core_exports], expected [$CORE_EXPORTS_EXPECTED]"

  run_tool "round $round component embed" "$logs/component-embed.log" \
    "$wasm_tools" component embed "$CONTRACT_WIT" --world fiber "$core" -o "$dir/embedded.wasm"
  run_tool "round $round component new" "$logs/component-new.log" \
    "$wasm_tools" component new "$dir/embedded.wasm" -o "$component"
  run_tool "round $round component validate" "$logs/component-validate.log" \
    "$wasm_tools" validate "$component"
  run_tool "round $round component targets" "$logs/component-targets.log" \
    "$wasm_tools" component targets "$CONTRACT_WIT" --world fiber "$component"
  run_tool "round $round component wit" "$logs/component.wit" \
    "$wasm_tools" component wit "$component"
  run_tool "round $round component print" "$logs/component.print" \
    "$wasm_tools" print "$component"

  local component_size
  component_size="$(wc -c < "$component" | tr -d '[:space:]')"
  [ "$component_size" -le "$lock_component_limit" ] || \
    fail "round $round: component is $component_size bytes (limit $lock_component_limit)"
  if grep -q '(import' "$logs/component.print"; then
    fail "round $round: component print contains an import"
  fi
  if grep -q 'import' "$logs/component.wit"; then
    fail "round $round: component WIT contains an import"
  fi
  [ "$(grep -cE '^  \(export ' "$logs/component.print" || true)" -eq 1 ] || \
    fail "round $round: component has more than one outer export"
  grep -qE '^  \(export .*"step"' "$logs/component.print" || \
    fail "round $round: component outer export is not step"
  [ "$(grep -cE '^[[:space:]]*export ' "$logs/component.wit" || true)" -eq 1 ] || \
    fail "round $round: component WIT has more than one export"
  grep -Fq "$STEP_WIT_LINE" "$logs/component.wit" || \
    fail "round $round: component WIT export surface differs from the frozen contract"

  append_declaration "$component" "$declared"
  local declared_size
  declared_size="$(wc -c < "$declared" | tr -d '[:space:]')"
  [ "$declared_size" -le "$lock_component_limit" ] || \
    fail "round $round: declared component is $declared_size bytes (limit $lock_component_limit)"

  run_tool "round $round declared validate" "$logs/declared-validate.log" \
    "$wasm_tools" validate "$declared"
  run_tool "round $round declared targets" "$logs/declared-targets.log" \
    "$wasm_tools" component targets "$CONTRACT_WIT" --world fiber "$declared"
  run_tool "round $round declared wit" "$logs/declared.wit" \
    "$wasm_tools" component wit "$declared"
  run_tool "round $round declared print" "$logs/declared.print" \
    "$wasm_tools" print "$declared"

  if grep -q '(import' "$logs/declared.print"; then
    fail "round $round: declared component print contains an import"
  fi
  if grep -q 'import' "$logs/declared.wit"; then
    fail "round $round: declared component WIT contains an import"
  fi
  [ "$(grep -cE '^  \(export ' "$logs/declared.print" || true)" -eq 1 ] || \
    fail "round $round: declared component has more than one outer export"
  grep -qE '^  \(export .*"step"' "$logs/declared.print" || \
    fail "round $round: declared component outer export is not step"
  grep -Fq "$STEP_WIT_LINE" "$logs/declared.wit" || \
    fail "round $round: declared component WIT export surface differs from the frozen contract"
  grep -Fq "$DECLARATION_SECTION_NAME" "$logs/declared.print" || \
    fail "round $round: declared component is missing the $DECLARATION_SECTION_NAME custom section"

  R_CORE_SHA="$(sha256_file "$core")"
  R_CORE_SIZE="$(wc -c < "$core" | tr -d '[:space:]')"
  R_CORE_EXPORTS="$core_exports"
  R_CORE_IMPORTS="$core_imports"
  R_COMPONENT_SHA="$(sha256_file "$component")"
  R_COMPONENT_SIZE="$component_size"
  R_DECLARED_SHA="$(sha256_file "$declared")"
  R_DECLARED_SIZE="$declared_size"
  log "round $round: core $R_CORE_SHA ($R_CORE_SIZE B); component $R_COMPONENT_SHA ($R_COMPONENT_SIZE B); declared $R_DECLARED_SHA ($R_DECLARED_SIZE B)"
}

# ---------------------------------------------------------------------------
# 4. Two independent clean rounds.
# ---------------------------------------------------------------------------
WORK_DIR="$(mktemp -d "${TMPDIR:-/tmp}/g6-2-rust-build.XXXXXX")"
cleanup() {
  if [ "${KEEP_WORK:-0}" = "1" ]; then
    log "keeping work dir: $WORK_DIR"
  else
    rm -rf -- "$WORK_DIR"
  fi
}
trap cleanup EXIT

build_round 1 "$WORK_DIR/round-1"
core_sha_1="$R_CORE_SHA"
core_size_1="$R_CORE_SIZE"
core_exports_1="$R_CORE_EXPORTS"
core_imports_1="$R_CORE_IMPORTS"
component_sha_1="$R_COMPONENT_SHA"
component_size_1="$R_COMPONENT_SIZE"
declared_sha_1="$R_DECLARED_SHA"
declared_size_1="$R_DECLARED_SIZE"

build_round 2 "$WORK_DIR/round-2"
core_sha_2="$R_CORE_SHA"
core_size_2="$R_CORE_SIZE"
core_exports_2="$R_CORE_EXPORTS"
core_imports_2="$R_CORE_IMPORTS"
component_sha_2="$R_COMPONENT_SHA"
component_size_2="$R_COMPONENT_SIZE"
declared_sha_2="$R_DECLARED_SHA"
declared_size_2="$R_DECLARED_SIZE"

[ "$core_sha_1" = "$core_sha_2" ] || \
  fail "core SHA-256 differs between rounds: $core_sha_1 vs $core_sha_2"
[ "$component_sha_1" = "$component_sha_2" ] || \
  fail "component SHA-256 differs between rounds: $component_sha_1 vs $component_sha_2"
[ "$declared_sha_1" = "$declared_sha_2" ] || \
  fail "declared SHA-256 differs between rounds: $declared_sha_1 vs $declared_sha_2"
[ "$core_size_1" = "$core_size_2" ] || fail "core size differs between rounds"
[ "$component_size_1" = "$component_size_2" ] || fail "component size differs between rounds"
[ "$declared_size_1" = "$declared_size_2" ] || fail "declared size differs between rounds"
[ "$core_exports_1" = "$core_exports_2" ] || fail "core exports differ between rounds"
[ "$core_imports_1" = "$core_imports_2" ] || fail "core imports differ between rounds"
log "two clean rounds: core/component/declared SHA-256 all match"

# ---------------------------------------------------------------------------
# 5. Publish artifacts only after every gate has passed.
# ---------------------------------------------------------------------------
declaration_sha="$(printf '%s' "$DECLARATION" | sha256_stdin)"
core_sha_src="$(sha256_file "$SCRIPT_DIR/src/lib.rs")"
cargo_toml_sha="$(sha256_file "$CARGO_MANIFEST")"
cargo_lock_sha="$(sha256_file "$CARGO_LOCK")"
build_sh_sha="$(sha256_file "$SCRIPT_DIR/build.sh")"
lock_sha="$(sha256_file "$LOCK_FILE")"
wit_sha="$(sha256_file "$CONTRACT_WIT")"

mkdir -p "$OUT_DIR"

tmp_core="$OUT_DIR/.core.wasm.$$"
tmp_component="$OUT_DIR/.component.wasm.$$"
tmp_declared="$OUT_DIR/.declared.wasm.$$"
tmp_manifest="$OUT_DIR/.build.json.$$"
cp "$WORK_DIR/round-1/core.wasm" "$tmp_core"
cp "$WORK_DIR/round-1/component.wasm" "$tmp_component"
cp "$WORK_DIR/round-1/declared.wasm" "$tmp_declared"

cat >"$tmp_manifest" <<EOF
{
  "schema": "v29-g6-rust-build-v1",
  "language": "rust",
  "guest": "v29-harness-envelope-v1",
  "contract": {
    "abi": "pgagent:fiber-core@1.0.0#fiber",
    "wit": "v29/wasm/pgagent_wasm/contracts/pgagent-fiber-core-1.0.0-fiber/expected.wit",
    "wit_sha256": "$wit_sha",
    "world": "fiber"
  },
  "sources": {
    "Cargo.lock": "$cargo_lock_sha",
    "Cargo.toml": "$cargo_toml_sha",
    "build.sh": "$build_sh_sha",
    "src/lib.rs": "$core_sha_src",
    "toolchain.lock": "$lock_sha"
  },
  "artifacts": {
    "component": {
      "bytes": $component_size_1,
      "path": "component.wasm",
      "sha256": "$component_sha_1"
    },
    "core": {
      "bytes": $core_size_1,
      "path": "core.wasm",
      "sha256": "$core_sha_1"
    },
    "declared": {
      "bytes": $declared_size_1,
      "declaration": {
        "bytes": $DECLARATION_BYTES,
        "sha256": "$declaration_sha"
      },
      "path": "declared.wasm",
      "sha256": "$declared_sha_1"
    }
  },
  "toolchain": {
    "cargo": "$lock_cargo_version",
    "rust_release": "$lock_rust_release",
    "rustc": "$lock_rustc_version",
    "wasm_target": "$lock_wasm_target",
    "wasm_tools": "$lock_wasm_tools_version"
  },
  "gates": {
    "component_bytes_limit": $lock_component_limit,
    "component_imports": 0,
    "core_exports": ["cabi_realloc", "memory", "step"],
    "core_imports": 0,
    "declared_bytes": $declared_size_1,
    "declared_imports": 0,
    "declared_exports": ["step"],
    "declared_within_limit": true,
    "network_sandbox": "$R_NETWORK_SANDBOX",
    "offline": true,
    "two_round_digest_match": true
  }
}
EOF

mv -f "$tmp_core" "$OUT_DIR/core.wasm"
mv -f "$tmp_component" "$OUT_DIR/component.wasm"
mv -f "$tmp_declared" "$OUT_DIR/declared.wasm"
mv -f "$tmp_manifest" "$OUT_DIR/build.json"
chmod 644 "$OUT_DIR/core.wasm" "$OUT_DIR/component.wasm" "$OUT_DIR/declared.wasm" "$OUT_DIR/build.json"

printf '\n'
echo "core_path=core.wasm"
echo "core_sha256=$core_sha_1"
echo "core_size_bytes=$core_size_1"
echo "core_exports=$core_exports_1"
echo "core_imports=0"
echo "component_path=component.wasm"
echo "component_sha256=$component_sha_1"
echo "component_size_bytes=$component_size_1"
echo "component_exports=step"
echo "component_imports=0"
echo "declared_path=declared.wasm"
echo "declared_sha256=$declared_sha_1"
echo "declared_size_bytes=$declared_size_1"
echo "declaration_sha256=$declaration_sha"
echo "declaration_size_bytes=$DECLARATION_BYTES"
echo "component_size_limit=$lock_component_limit"
echo "two_round_digest_match=true"
echo "network_sandbox=$R_NETWORK_SANDBOX"
echo "output_dir=$OUT_DIR"
echo "build_json=$OUT_DIR/build.json"
log "BUILD OK"
