#!/usr/bin/env bash
# V29 G7-1 Rust host-world probe build — fail-closed, offline.
#
# Builds this crate into the declared `pgagent:fiber-host@1.1.0#fiber`
# component:
#
#   cargo build --release --locked --offline --target wasm32-unknown-unknown
#     -> core wasm (imports invoke/query, exports memory/cabi_realloc/step)
#     -> wasm-tools component embed <central host WIT> --world fiber
#     -> wasm-tools component new
#     -> append the host `pgagent:component` declaration custom section
#     -> wasm-tools validate + wasm-tools component targets <WIT> --world fiber
#
# Gates (any failure exits non-zero and publishes nothing):
#   * toolchain.lock pins: rustc/cargo/wasm-tools versions and binary SHA-256,
#     the wasm32-unknown-unknown target, one-package Cargo.lock, no_std source
#   * two independent clean rounds (private CARGO_TARGET_DIR/CARGO_HOME) with
#     byte-identical core / component / declared digests
#   * core/component/declared: exactly the host imports invoke+query and
#     exactly one export step, WIT surface equal to the central host contract
#   * declared component <= 65536 bytes and byte-exact declaration section
#
# Scope: world/ABI/admission probe only; not the G7-2 reentry matrix.
#
# OUT_DIR is the only output location. Environment overrides:
#   OUT_DIR, RUSTC_BIN, CARGO_BIN, WASM_TOOLS_BIN, KEEP_WORK=1
set -euo pipefail
export LC_ALL=C LANG=C TZ=UTC
umask 022

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../../../../.." && pwd)"
LOCK_FILE="$SCRIPT_DIR/toolchain.lock"
CONTRACT_WIT="$REPO_ROOT/v29/wasm/pgagent_wasm/contracts/pgagent-fiber-host-1.1.0-fiber/expected.wit"
CARGO_MANIFEST="$SCRIPT_DIR/Cargo.toml"
CARGO_LOCK="$SCRIPT_DIR/Cargo.lock"

DECLARATION='{"capabilities":["invoke","query"],"component":{"package":"pgagent:fiber-host","version":"1.1.0","world":"fiber"},"exports":["step"],"imports":["invoke","query"],"profile":"v29-wasm-host-admission-profile-v1","schema":"v29-wasm-admission-declaration-v1","schema_version":1}'
DECLARATION_BYTES=273
DECLARATION_SECTION_NAME="pgagent:component"

CORE_EXPORTS_EXPECTED="cabi_realloc memory step"
HOST_IMPORTS_EXPECTED="invoke query"

OUT_DIR="${OUT_DIR:-$REPO_ROOT/v29/.scratch/g71-rust-host/build}"
case "$OUT_DIR" in /*) ;; *) OUT_DIR="$REPO_ROOT/$OUT_DIR" ;; esac

log() { printf '[rust-host-build] %s\n' "$*"; }
fail() { printf '[rust-host-build] ERROR: %s\n' "$*" >&2; exit 1; }

case "$OUT_DIR" in
  "$SCRIPT_DIR"|"$SCRIPT_DIR/"|"$REPO_ROOT"|"$REPO_ROOT/")
    fail "refusing to use the source tree as OUT_DIR ($OUT_DIR)" ;;
esac
mkdir -p "$OUT_DIR"
rm -f "$OUT_DIR/core.wasm" "$OUT_DIR/component.wasm" "$OUT_DIR/declared.wasm" "$OUT_DIR/build.json"

sha256_file() { shasum -a 256 "$1" | awk '{print $1}'; }
lock_get() { sed -n "s/^[[:space:]]*$1[[:space:]]*=[[:space:]]*\"\\([^\"]*\\)\".*/\\1/p" "$LOCK_FILE" | head -n 1; }
run_tool() {
  local label="$1" log_file="$2"; shift 2
  if ! "$@" >"$log_file" 2>&1; then
    printf '[rust-host-build] ERROR: %s failed\n' "$label" >&2
    tail -n 40 "$log_file" >&2 || true
    exit 1
  fi
}
require_tool_version() {
  case "$2" in *"$3"*) ;; *) fail "$1 version mismatch: expected '$3', got: $2" ;; esac
}

[ -f "$LOCK_FILE" ] || fail "missing toolchain.lock"
[ -f "$CARGO_MANIFEST" ] || fail "missing Cargo.toml"
[ -f "$CARGO_LOCK" ] || fail "missing Cargo.lock"
[ -f "$SCRIPT_DIR/src/lib.rs" ] || fail "missing src/lib.rs"
[ -f "$CONTRACT_WIT" ] || fail "missing central host contract WIT: $CONTRACT_WIT"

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
lock_declaration_size="$(lock_get declaration_size)"
lock_declaration_sha256="$(lock_get declaration_sha256)"
lock_imports="$(lock_get guest_imports)"
lock_exports="$(lock_get guest_exports)"

for pin in lock_toolchain lock_rustc_version lock_cargo_version lock_wasm_target \
  lock_wasm_tools_version lock_component_limit lock_declaration_size; do
  [ -n "${!pin}" ] || fail "toolchain.lock is missing $pin"
done
[ "$lock_imports" = "$HOST_IMPORTS_EXPECTED" ] || fail "guest_imports mismatch"
[ "$lock_exports" = "step" ] || fail "guest_exports mismatch"

if [ -n "${RUSTC_BIN:-}" ]; then rustc_bin="$RUSTC_BIN";
else rustc_bin="$(rustup which --toolchain "$lock_toolchain" rustc 2>/dev/null || true)"; fi
[ -n "$rustc_bin" ] && [ -x "$rustc_bin" ] || fail "cannot resolve rustc for $lock_toolchain"
if [ -n "${CARGO_BIN:-}" ]; then cargo_bin="$CARGO_BIN";
else cargo_bin="$(rustup which --toolchain "$lock_toolchain" cargo 2>/dev/null || true)"; fi
[ -n "$cargo_bin" ] && [ -x "$cargo_bin" ] || fail "cannot resolve cargo for $lock_toolchain"
if [ -n "${WASM_TOOLS_BIN:-}" ]; then wasm_tools="$WASM_TOOLS_BIN";
else wasm_tools="$(command -v wasm-tools || true)"; fi
[ -n "$wasm_tools" ] && [ -x "$wasm_tools" ] || fail "wasm-tools not found"

rustc_version_out="$("$rustc_bin" -vV 2>&1)" || fail "rustc -vV failed"
[ "$(printf '%s\n' "$rustc_version_out" | head -n 1)" = "rustc $lock_rustc_version" ] || \
  fail "rustc version mismatch"
require_tool_version "rustc release" "$rustc_version_out" "release: $lock_rust_release"
[ "$("$cargo_bin" -V 2>&1)" = "cargo $lock_cargo_version" ] || fail "cargo version mismatch"
[ "$("$wasm_tools" --version 2>&1)" = "wasm-tools $lock_wasm_tools_version" ] || fail "wasm-tools version mismatch"
[ "$(sha256_file "$rustc_bin")" = "$lock_rustc_sha256" ] || fail "rustc SHA-256 mismatch"
[ "$(sha256_file "$cargo_bin")" = "$lock_cargo_sha256" ] || fail "cargo SHA-256 mismatch"
[ "$(sha256_file "$wasm_tools")" = "$lock_wasm_tools_sha256" ] || fail "wasm-tools SHA-256 mismatch"

sysroot="$("$rustc_bin" --print sysroot 2>&1)" || fail "rustc --print sysroot failed"
ls "$sysroot/lib/rustlib/$lock_wasm_target/lib"/libcore-*.rlib >/dev/null 2>&1 || \
  fail "target $lock_wasm_target is not installed for toolchain $lock_toolchain"

grep -Fq '#![no_std]' "$SCRIPT_DIR/src/lib.rs" || fail "src/lib.rs no longer declares #![no_std]"
[ "$(grep -c '^\[\[package\]\]' "$CARGO_LOCK" || true)" -eq 1 ] || \
  fail "Cargo.lock must contain exactly the root package (zero dependencies)"
grep -Fq 'world fiber' "$CONTRACT_WIT" || fail "contract WIT no longer declares 'world fiber'"
grep -Fq 'import invoke' "$CONTRACT_WIT" || fail "contract WIT lost the invoke import"
grep -Fq 'import query' "$CONTRACT_WIT" || fail "contract WIT lost the query import"

declaration_bytes="$(printf '%s' "$DECLARATION" | wc -c | tr -d '[:space:]')"
[ "$declaration_bytes" = "$lock_declaration_size" ] || fail "declaration size $declaration_bytes != locked $lock_declaration_size"
[ "$(printf '%s' "$DECLARATION" | shasum -a 256 | awk '{print $1}')" = "$lock_declaration_sha256" ] || \
  fail "declaration SHA-256 mismatch"

log "toolchain: rustc $lock_rustc_version, cargo $lock_cargo_version, wasm-tools $lock_wasm_tools_version, target $lock_wasm_target"
log "OUT_DIR=$OUT_DIR"

emit_uleb() {
  local value="$1" byte
  while :; do
    byte=$(( value & 0x7f )); value=$(( value >> 7 ))
    if [ "$value" -ne 0 ]; then byte=$(( byte | 0x80 )); fi
    printf '%b' "$(printf '\\%03o' "$byte")"
    [ "$value" -eq 0 ] && break
  done
}

append_declaration() {
  local component="$1" out="$2"
  local payload_len name_len body_len
  payload_len="$(printf '%s' "$DECLARATION" | wc -c | tr -d '[:space:]')"
  [ "$payload_len" -eq "$DECLARATION_BYTES" ] || fail "declaration payload $payload_len != $DECLARATION_BYTES"
  name_len="${#DECLARATION_SECTION_NAME}"
  body_len=$(( name_len + payload_len + 1 ))
  {
    cat "$component"
    printf '\000'
    emit_uleb "$body_len"
    emit_uleb "$name_len"
    printf '%s' "$DECLARATION_SECTION_NAME"
    printf '%s' "$DECLARATION"
  } >"$out"
}

build_round() {
  local round="$1" dir="$2" logs="$2/logs"
  mkdir -p "$dir/target" "$dir/cargo-home" "$logs"
  local core="$dir/core.wasm" component="$dir/component.wasm" declared="$dir/declared.wasm"

  local -a cargo_env=(
    "CARGO_TARGET_DIR=$dir/target" "CARGO_HOME=$dir/cargo-home"
    "CARGO_NET_OFFLINE=true" "CARGO_INCREMENTAL=0" "RUSTC=$rustc_bin"
  )
  local -a cargo_cmd=(
    "$cargo_bin" build --release --locked --offline
    --target "$lock_wasm_target" --manifest-path "$CARGO_MANIFEST"
  )
  if [ -x /usr/bin/sandbox-exec ]; then
    run_tool "round $round cargo build" "$logs/cargo-build.log" \
      /usr/bin/sandbox-exec -p '(version 1)(allow default)(deny network*)' \
      env -u RUSTFLAGS -u CARGO_ENCODED_RUSTFLAGS -u CARGO_BUILD_RUSTFLAGS \
      "${cargo_env[@]}" "${cargo_cmd[@]}"
  else
    run_tool "round $round cargo build" "$logs/cargo-build.log" \
      env -u RUSTFLAGS -u CARGO_ENCODED_RUSTFLAGS -u CARGO_BUILD_RUSTFLAGS \
      "${cargo_env[@]}" "${cargo_cmd[@]}"
  fi

  local artifact="$dir/target/$lock_wasm_target/release/v29_g7_rust_host_probe.wasm"
  [ -f "$artifact" ] || fail "round $round: cargo produced no wasm at $artifact"
  cp "$artifact" "$core"

  run_tool "round $round core validate" "$logs/core-validate.log" "$wasm_tools" validate "$core"
  run_tool "round $round core print" "$logs/core.print" "$wasm_tools" print "$core"

  local core_imports core_exports
  core_imports="$(sed -n 's/^  (import "\([^"]*\)" "\([^"]*\)".*/\2/p' "$logs/core.print" | sort | tr '\n' ' ' | sed 's/[[:space:]]*$//')"
  [ "$core_imports" = "$HOST_IMPORTS_EXPECTED" ] || fail "round $round: core imports [$core_imports] != [$HOST_IMPORTS_EXPECTED]"
  core_exports="$(sed -n 's/^  (export "\([^"]*\)".*/\1/p' "$logs/core.print" | sort | tr '\n' ' ' | sed 's/[[:space:]]*$//')"
  [ "$core_exports" = "$CORE_EXPORTS_EXPECTED" ] || fail "round $round: core exports [$core_exports] != [$CORE_EXPORTS_EXPECTED]"

  run_tool "round $round component embed" "$logs/component-embed.log" \
    "$wasm_tools" component embed "$CONTRACT_WIT" --world fiber "$core" -o "$dir/embedded.wasm"
  run_tool "round $round component new" "$logs/component-new.log" \
    "$wasm_tools" component new "$dir/embedded.wasm" -o "$component"
  run_tool "round $round component validate" "$logs/component-validate.log" "$wasm_tools" validate "$component"
  run_tool "round $round component targets" "$logs/component-targets.log" \
    "$wasm_tools" component targets "$CONTRACT_WIT" --world fiber "$component"
  run_tool "round $round component wit" "$logs/component.wit" "$wasm_tools" component wit "$component"

  local wit_imports wit_exports
  wit_imports="$(sed -n 's/^[[:space:]]*import \([a-zA-Z0-9_-]*\):.*/\1/p' "$logs/component.wit" | sort | tr '\n' ' ' | sed 's/[[:space:]]*$//')"
  [ "$wit_imports" = "$HOST_IMPORTS_EXPECTED" ] || fail "round $round: WIT imports [$wit_imports] != [$HOST_IMPORTS_EXPECTED]"
  wit_exports="$(sed -n 's/^[[:space:]]*export \([a-zA-Z0-9_-]*\):.*/\1/p' "$logs/component.wit" | sort | tr '\n' ' ' | sed 's/[[:space:]]*$//')"
  [ "$wit_exports" = "step" ] || fail "round $round: WIT exports [$wit_exports] != [step]"

  append_declaration "$component" "$declared"
  local declared_size
  declared_size="$(wc -c < "$declared" | tr -d '[:space:]')"
  [ "$declared_size" -le "$lock_component_limit" ] || fail "round $round: declared $declared_size B (limit $lock_component_limit)"
  run_tool "round $round declared validate" "$logs/declared-validate.log" "$wasm_tools" validate "$declared"
  run_tool "round $round declared targets" "$logs/declared-targets.log" \
    "$wasm_tools" component targets "$CONTRACT_WIT" --world fiber "$declared"
  run_tool "round $round declared wit" "$logs/declared.wit" "$wasm_tools" component wit "$declared"
  run_tool "round $round declared print" "$logs/declared.print" "$wasm_tools" print "$declared"
  tail -c "$declaration_bytes" "$declared" | cmp -s - <(printf '%s' "$DECLARATION") || \
    fail "round $round: pgagent:component payload does not match the canonical host declaration"

  R_CORE_SHA="$(sha256_file "$core")"
  R_CORE_SIZE="$(wc -c < "$core" | tr -d '[:space:]')"
  R_COMPONENT_SHA="$(sha256_file "$component")"
  R_COMPONENT_SIZE="$(wc -c < "$component" | tr -d '[:space:]')"
  R_DECLARED_SHA="$(sha256_file "$declared")"
  R_DECLARED_SIZE="$declared_size"
  log "round $round: core $R_CORE_SHA ($R_CORE_SIZE B); component $R_COMPONENT_SHA ($R_COMPONENT_SIZE B); declared $R_DECLARED_SHA ($R_DECLARED_SIZE B)"
}

WORK_DIR="$(mktemp -d "${TMPDIR:-/tmp}/g71-rust-host-build.XXXXXX")"
trap '[ "${KEEP_WORK:-0}" = "1" ] && log "keeping $WORK_DIR" || rm -rf -- "$WORK_DIR"' EXIT

build_round 1 "$WORK_DIR/round-1"
r1=( "$R_CORE_SHA" "$R_CORE_SIZE" "$R_COMPONENT_SHA" "$R_COMPONENT_SIZE" "$R_DECLARED_SHA" "$R_DECLARED_SIZE" )
build_round 2 "$WORK_DIR/round-2"
r2=( "$R_CORE_SHA" "$R_CORE_SIZE" "$R_COMPONENT_SHA" "$R_COMPONENT_SIZE" "$R_DECLARED_SHA" "$R_DECLARED_SIZE" )
for i in 0 1 2 3 4 5; do
  [ "${r1[$i]}" = "${r2[$i]}" ] || fail "round digests differ at index $i"
done
log "two independent clean builds: core, component, and declared digests match"

cp "$WORK_DIR/round-1/core.wasm" "$OUT_DIR/core.wasm"
cp "$WORK_DIR/round-1/component.wasm" "$OUT_DIR/component.wasm"
cp "$WORK_DIR/round-1/declared.wasm" "$OUT_DIR/declared.wasm"
cat >"$OUT_DIR/build.json" <<EOF
{
  "schema": "v29-g7-1-rust-host-build-v1",
  "schema_version": 1,
  "task": "G7-1",
  "language": "rust",
  "scope": "host world admission probe; not the G7-2 reentry matrix",
  "abi": "pgagent:fiber-host@1.1.0#fiber",
  "world": "fiber",
  "artifacts": {
    "core": {"file": "core.wasm", "bytes": ${r1[1]}, "sha256": "${r1[0]}"},
    "component": {"file": "component.wasm", "bytes": ${r1[3]}, "sha256": "${r1[2]}"},
    "declared": {"file": "declared.wasm", "bytes": ${r1[5]}, "sha256": "${r1[4]}"}
  },
  "declaration": {"section": "pgagent:component", "bytes": $declaration_bytes, "sha256": "$lock_declaration_sha256", "profile": "v29-wasm-host-admission-profile-v1", "imports": ["invoke", "query"], "exports": ["step"], "capabilities": ["invoke", "query"], "canonical": true},
  "contract": {"wit": "v29/wasm/pgagent_wasm/contracts/pgagent-fiber-host-1.1.0-fiber/expected.wit", "world": "fiber", "wit_sha256": "$(sha256_file "$CONTRACT_WIT")"},
  "source": {"lib_rs": {"file": "src/lib.rs", "bytes": $(wc -c < "$SCRIPT_DIR/src/lib.rs" | tr -d '[:space:]'), "sha256": "$(sha256_file "$SCRIPT_DIR/src/lib.rs")"}},
  "toolchain": {
    "rust": {"version": "$lock_rustc_version", "target": "$lock_wasm_target"},
    "wasm_tools": {"version": "$lock_wasm_tools_version", "sha256": "$lock_wasm_tools_sha256"}
  },
  "gates": {"clean_builds": 2, "digests_equal": true, "imports": ["invoke", "query"], "exports": ["step"], "declaration_bytes_exact": true}
}
EOF
python3 -c "import json; json.load(open('$OUT_DIR/build.json')); print('[rust-host-build] build.json parses')" || fail "build.json is not valid JSON"
log "published: core.wasm component.wasm declared.wasm build.json"
