#!/usr/bin/env bash
# V29 G7-1 C17 host-world build — fail-closed, offline, deterministic.
#
# Builds the C17 `pgagent:fiber-host@1.1.0#fiber` admission probe from
# `src/guest.c`, consuming the central host contract
# `v29/wasm/pgagent_wasm/contracts/pgagent-fiber-host-1.1.0-fiber/expected.wit`
# directly (no local WIT copy), and publishes:
#
#   $OUT_DIR/core.wasm       clang core module (pre-componentization)
#   $OUT_DIR/component.wasm  component before the pgagent:component section
#   $OUT_DIR/declared.wasm   final component including the declaration section
#   $OUT_DIR/build.json      deterministic metadata (digests/sizes/toolchain/gates)
#
# Scope: world/ABI/admission only. This probe is not the G7-2 reentry matrix.
#
# Usage: OUT_DIR=/tmp/c17-host ./build.sh --out-dir /tmp/c17-host
# Exit codes: 0 = every gate passed and artifacts published; 1 = FAIL.
set -euo pipefail

export LC_ALL=C LANG=C TZ=UTC

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../../../../.." && pwd)"
GUEST_SRC="$SCRIPT_DIR/src/guest.c"
HOST_WIT="$REPO_ROOT/v29/wasm/pgagent_wasm/contracts/pgagent-fiber-host-1.1.0-fiber/expected.wit"
LOCK_FILE="$SCRIPT_DIR/toolchain.lock"

COMPONENT_LIMIT=65536
CORE_EXPORTS_EXPECTED="cabi_realloc memory step"
CORE_IMPORTS_EXPECTED="invoke query"

DECLARATION='{"capabilities":["invoke","query"],"component":{"package":"pgagent:fiber-host","version":"1.1.0","world":"fiber"},"exports":["step"],"imports":["invoke","query"],"profile":"v29-wasm-host-admission-profile-v1","schema":"v29-wasm-admission-declaration-v1","schema_version":1}'

log() { printf '[c17-host-build] %s\n' "$*"; }
fail() { printf '[c17-host-build] ERROR: %s\n' "$*" >&2; exit 1; }
lock_get() { sed -n "s/^[[:space:]]*$1[[:space:]]*=[[:space:]]*\"\\([^\"]*\\)\".*/\\1/p" "$LOCK_FILE" | head -n 1; }
sha256_file() { shasum -a 256 "$1" | awk '{print $1}'; }
sha256_stdin() { shasum -a 256 | awk '{print $1}'; }
file_bytes() { wc -c <"$1" | tr -d '[:space:]'; }
run_tool() {
  local label="$1" log_file="$2"; shift 2
  if ! "$@" >"$log_file" 2>&1; then
    printf '[c17-host-build] ERROR: %s failed\n' "$label" >&2
    tail -n 40 "$log_file" >&2 || true
    exit 1
  fi
}

OUT_DIR_ARG=""
case "${1:-}" in
  "") ;;
  --out-dir) shift; OUT_DIR_ARG="${1:-}"; [ -n "$OUT_DIR_ARG" ] || fail "--out-dir requires a path" ;;
  --out-dir=*) OUT_DIR_ARG="${1#--out-dir=}" ;;
  -h|--help) sed -n '2,24p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'; exit 0 ;;
  -*) fail "unknown option: $1" ;;
  *) OUT_DIR_ARG="$1" ;;
esac
OUT_DIR="${OUT_DIR_ARG:-${OUT_DIR:-$REPO_ROOT/v29/.scratch/g71-c17-host/build}}"
case "$OUT_DIR" in /*) ;; *) OUT_DIR="$PWD/$OUT_DIR" ;; esac
[ "$OUT_DIR" != "/" ] || fail "refusing to build into /"
if [ -e "$OUT_DIR" ] && [ ! -d "$OUT_DIR" ]; then fail "OUT_DIR is not a directory: $OUT_DIR"; fi

[ -f "$LOCK_FILE" ] || fail "missing toolchain.lock"
[ -f "$GUEST_SRC" ] || fail "missing guest source"
[ -f "$HOST_WIT" ] || fail "missing central host contract WIT: $HOST_WIT"

lock_clang_path="$(lock_get clang_path)"
lock_clang_version="$(lock_get clang_version)"
lock_clang_sha256="$(lock_get clang_sha256)"
lock_wasm_tools_path="$(lock_get wasm_tools_path)"
lock_wasm_tools_version="$(lock_get wasm_tools_version)"
lock_wasm_tools_sha256="$(lock_get wasm_tools_sha256)"
lock_declaration_sha256="$(lock_get declaration_sha256)"
lock_declaration_size="$(lock_get declaration_size)"
lock_component_limit="$(lock_get component_size_limit)"
lock_abi="$(lock_get guest_abi)"
lock_profile="$(lock_get guest_profile)"
lock_imports="$(lock_get guest_imports)"
lock_exports="$(lock_get guest_exports)"

[ -n "$lock_clang_version" ] || fail "toolchain.lock missing clang_version"
[ -n "$lock_wasm_tools_version" ] || fail "toolchain.lock missing wasm_tools_version"
[ -n "$lock_declaration_sha256" ] || fail "toolchain.lock missing declaration_sha256"
[ "$lock_component_limit" = "$COMPONENT_LIMIT" ] || fail "component_size_limit mismatch"
[ "$lock_abi" = "pgagent:fiber-host@1.1.0#fiber" ] || fail "guest_abi mismatch"
[ "$lock_profile" = "v29-wasm-host-admission-profile-v1" ] || fail "guest_profile mismatch"
[ "$lock_imports" = "$CORE_IMPORTS_EXPECTED" ] || fail "guest_imports mismatch"
[ "$lock_exports" = "step" ] || fail "guest_exports mismatch"

CLANG="${CLANG:-$lock_clang_path}"
[ -x "$CLANG" ] || fail "clang not found at $CLANG"
WASM_TOOLS="${WASM_TOOLS:-$lock_wasm_tools_path}"
[ -x "$WASM_TOOLS" ] || fail "wasm-tools not found at $WASM_TOOLS"
command -v python3 >/dev/null 2>&1 || fail "python3 required to parse build.json"

[ "$("$CLANG" --version 2>&1 | head -n 1)" = "$lock_clang_version" ] || fail "clang version mismatch"
[ "$(sha256_file "$CLANG")" = "$lock_clang_sha256" ] || fail "clang SHA-256 mismatch"
[ "$("$WASM_TOOLS" --version 2>&1 | head -n 1)" = "$lock_wasm_tools_version" ] || fail "wasm-tools version mismatch"
[ "$(sha256_file "$WASM_TOOLS")" = "$lock_wasm_tools_sha256" ] || fail "wasm-tools SHA-256 mismatch"

declaration_bytes="$(printf '%s' "$DECLARATION" | wc -c | tr -d '[:space:]')"
[ "$declaration_bytes" = "$lock_declaration_size" ] || fail "declaration size $declaration_bytes != locked $lock_declaration_size"
[ "$(printf '%s' "$DECLARATION" | sha256_stdin)" = "$lock_declaration_sha256" ] || fail "declaration SHA-256 mismatch"
wit_sha256="$(sha256_file "$HOST_WIT")"
log "contract: $HOST_WIT sha256=$wit_sha256"

mkdir -p "$OUT_DIR"
OUT_DIR="$(cd "$OUT_DIR" && pwd)"
WORK_DIR="$OUT_DIR/.c17-host-work.$$"
trap 'rm -rf -- "$WORK_DIR"' EXIT
mkdir -p "$WORK_DIR"

uleb() {
  local v="$1" out=""
  while :; do
    local b=$(( v & 0x7f )); v=$(( v >> 7 ))
    if [ "$v" -ne 0 ]; then out="${out}\\x$(printf '%02x' $(( b | 0x80 )))";
    else out="${out}\\x$(printf '%02x' "$b")"; break; fi
  done
  printf '%b' "$out"
}

append_declaration() {
  local component="$1" declared="$2"
  local name="pgagent:component"
  local name_len=${#name}
  local uleb_len_bytes
  uleb_len_bytes="$(uleb "$name_len" | wc -c | tr -d '[:space:]')"
  local body_len=$(( uleb_len_bytes + name_len + declaration_bytes ))
  cp "$component" "$declared"
  {
    printf '\x00'
    uleb "$body_len"
    uleb "$name_len"
    printf '%s' "$name"
    printf '%s' "$DECLARATION"
  } >>"$declared"
}

build_round() {
  local round="$1" dir="$2"
  local logs="$dir/logs"; mkdir -p "$logs"
  run_tool "round $round clang" "$logs/clang.log" \
    "$CLANG" --target=wasm32 -O2 -nostdlib -fno-builtin -Wall -Wextra -Werror \
    -Wl,--no-entry -Wl,--export-memory -Wl,--export=cabi_realloc \
    -Wl,--export=step -Wl,--max-memory=16777216 "$GUEST_SRC" -o "$dir/core.wasm"
  run_tool "round $round core validate" "$logs/core-validate.log" "$WASM_TOOLS" validate "$dir/core.wasm"
  run_tool "round $round core print" "$logs/core.print" "$WASM_TOOLS" print "$dir/core.wasm"

  local imports exports
  imports="$(sed -n 's/^  (import "\([^"]*\)" "\([^"]*\)".*/\2/p' "$logs/core.print" | sort | tr '\n' ' ' | sed 's/[[:space:]]*$//')"
  [ "$imports" = "$CORE_IMPORTS_EXPECTED" ] || fail "round $round: core imports are [$imports], expected [$CORE_IMPORTS_EXPECTED]"
  exports="$(sed -n 's/^  (export "\([^"]*\)".*/\1/p' "$logs/core.print" | sort | tr '\n' ' ' | sed 's/[[:space:]]*$//')"
  [ "$exports" = "$CORE_EXPORTS_EXPECTED" ] || fail "round $round: core exports are [$exports], expected [$CORE_EXPORTS_EXPECTED]"

  run_tool "round $round component embed" "$logs/component-embed.log" \
    "$WASM_TOOLS" component embed "$HOST_WIT" --world fiber "$dir/core.wasm" -o "$dir/embedded.wasm"
  run_tool "round $round component new" "$logs/component-new.log" \
    "$WASM_TOOLS" component new "$dir/embedded.wasm" -o "$dir/component.wasm"
  run_tool "round $round component validate" "$logs/component-validate.log" \
    "$WASM_TOOLS" validate "$dir/component.wasm"
  run_tool "round $round component targets" "$logs/component-targets.log" \
    "$WASM_TOOLS" component targets "$HOST_WIT" --world fiber "$dir/component.wasm"

  append_declaration "$dir/component.wasm" "$dir/declared.wasm"
  run_tool "round $round declared validate" "$logs/declared-validate.log" \
    "$WASM_TOOLS" validate "$dir/declared.wasm"
  run_tool "round $round component wit" "$logs/component.wit.txt" \
    "$WASM_TOOLS" component wit "$dir/declared.wasm"
  run_tool "round $round declared print" "$logs/declared.print" "$WASM_TOOLS" print "$dir/declared.wasm"

  local declared_bytes; declared_bytes="$(file_bytes "$dir/declared.wasm")"
  [ "$declared_bytes" -le "$COMPONENT_LIMIT" ] || fail "round $round: declared $declared_bytes bytes (limit $COMPONENT_LIMIT)"
  local wit_imports
  wit_imports="$(sed -n 's/^[[:space:]]*import \([a-zA-Z0-9_-]*\):.*/\1/p' "$logs/component.wit.txt" | sort | tr '\n' ' ' | sed 's/[[:space:]]*$//')"
  [ "$wit_imports" = "$CORE_IMPORTS_EXPECTED" ] || fail "round $round: WIT imports are [$wit_imports], expected [$CORE_IMPORTS_EXPECTED]"
  local wit_exports
  wit_exports="$(sed -n 's/^[[:space:]]*export \([a-zA-Z0-9_-]*\):.*/\1/p' "$logs/component.wit.txt" | sort | tr '\n' ' ' | sed 's/[[:space:]]*$//')"
  [ "$wit_exports" = "step" ] || fail "round $round: WIT exports are [$wit_exports], expected [step]"
  tail -c "$declaration_bytes" "$dir/declared.wasm" | cmp -s - <(printf '%s' "$DECLARATION") || \
    fail "round $round: pgagent:component payload does not match the canonical host declaration"

  R_CORE_SHA="$(sha256_file "$dir/core.wasm")"
  R_COMPONENT_SHA="$(sha256_file "$dir/component.wasm")"
  R_DECLARED_SHA="$(sha256_file "$dir/declared.wasm")"
  R_CORE_BYTES="$(file_bytes "$dir/core.wasm")"
  R_COMPONENT_BYTES="$(file_bytes "$dir/component.wasm")"
  R_DECLARED_BYTES="$declared_bytes"
  log "round $round: core $R_CORE_SHA ($R_CORE_BYTES B)"
  log "round $round: component $R_COMPONENT_SHA ($R_COMPONENT_BYTES B)"
  log "round $round: declared $R_DECLARED_SHA ($R_DECLARED_BYTES B)"
}

build_round 1 "$WORK_DIR/round-1"
r1=( "$R_CORE_SHA" "$R_COMPONENT_SHA" "$R_DECLARED_SHA" "$R_DECLARED_BYTES" )
build_round 2 "$WORK_DIR/round-2"
r2=( "$R_CORE_SHA" "$R_COMPONENT_SHA" "$R_DECLARED_SHA" "$R_DECLARED_BYTES" )
[ "${r1[0]}" = "${r2[0]}" ] || fail "core SHA-256 differs between rounds"
[ "${r1[1]}" = "${r2[1]}" ] || fail "component SHA-256 differs between rounds"
[ "${r1[2]}" = "${r2[2]}" ] || fail "declared SHA-256 differs between rounds"
[ "${r1[3]}" = "${r2[3]}" ] || fail "declared size differs between rounds"
log "two independent clean builds: core, component, and declared digests match"

cp "$WORK_DIR/round-1/core.wasm" "$OUT_DIR/core.wasm"
cp "$WORK_DIR/round-1/component.wasm" "$OUT_DIR/component.wasm"
cp "$WORK_DIR/round-1/declared.wasm" "$OUT_DIR/declared.wasm"
cat >"$OUT_DIR/build.json" <<EOF
{
  "schema": "v29-g7-1-c17-host-build-v1",
  "schema_version": 1,
  "task": "G7-1",
  "language": "c17",
  "scope": "host world admission probe; not the G7-2 reentry matrix",
  "abi": "pgagent:fiber-host@1.1.0#fiber",
  "world": "fiber",
  "artifacts": {
    "core": {"file": "core.wasm", "bytes": $R_CORE_BYTES, "sha256": "${r1[0]}"},
    "component": {"file": "component.wasm", "bytes": $R_COMPONENT_BYTES, "sha256": "${r1[1]}"},
    "declared": {"file": "declared.wasm", "bytes": ${r1[3]}, "sha256": "${r1[2]}"}
  },
  "declaration": {"section": "pgagent:component", "bytes": $declaration_bytes, "sha256": "$lock_declaration_sha256", "profile": "$lock_profile", "imports": ["invoke", "query"], "exports": ["step"], "capabilities": ["invoke", "query"], "canonical": true},
  "contract": {"wit": "v29/wasm/pgagent_wasm/contracts/pgagent-fiber-host-1.1.0-fiber/expected.wit", "world": "fiber", "wit_sha256": "$wit_sha256"},
  "source": {"guest_c": {"file": "src/guest.c", "bytes": $(file_bytes "$GUEST_SRC"), "sha256": "$(sha256_file "$GUEST_SRC")"}},
  "toolchain": {
    "clang": {"version": "$lock_clang_version", "sha256": "$lock_clang_sha256", "target": "wasm32"},
    "wasm_tools": {"version": "$lock_wasm_tools_version", "sha256": "$lock_wasm_tools_sha256"}
  },
  "gates": {"clean_builds": 2, "digests_equal": true, "imports": ["invoke", "query"], "exports": ["step"], "declaration_bytes_exact": true}
}
EOF
python3 -c "import json,sys; json.load(open('$OUT_DIR/build.json')); print('[c17-host-build] build.json parses')" || fail "build.json is not valid JSON"
log "published: core.wasm component.wasm declared.wasm build.json"
