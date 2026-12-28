#!/usr/bin/env bash
# V29 G6-2 formal C17 language tree build — fail-closed, offline, deterministic.
#
# Builds the formal C17 `pgagent:fiber-core@1.0.0#fiber` guest from
# `src/guest.c` with the pinned freestanding wasm32 clang recipe, turns it into
# a component for `wit/expected.wit` world `fiber`, appends the canonical
# `pgagent:component` declaration section, and publishes:
#
#   $OUT_DIR/core.wasm       clang core module (pre-componentization)
#   $OUT_DIR/component.wasm  component before the pgagent:component section
#   $OUT_DIR/declared.wasm   final component including the declaration section
#   $OUT_DIR/build.json      deterministic metadata (digests/sizes/toolchain/gates)
#
# Nothing else is published.  Build scratch (two independent clean rounds) is
# created under $OUT_DIR and removed before exit, so the script writes only
# inside OUT_DIR.
#
# Usage:
#   OUT_DIR=/tmp/c17-build ./build.sh
#   ./build.sh /tmp/c17-build
#   ./build.sh --out-dir /tmp/c17-build
#   ./build.sh --out-dir=/tmp/c17-build
#
# Exit codes: 0 = every gate passed and artifacts published; 1 = FAIL.
# A failed build publishes nothing and leaves no partially written artifact.
#
# Offline: no network, no package manager, no database, no host runtime.  The
# only tools executed are the pinned clang and wasm-tools (plus python3, which
# is used solely to prove `build.json` parses).
set -euo pipefail

export LC_ALL=C
export LANG=C
export TZ=UTC

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../../../.." && pwd)"
GUEST_SRC="$SCRIPT_DIR/src/guest.c"
WIT_LOCAL="$SCRIPT_DIR/wit/expected.wit"
G5_WIT="$REPO_ROOT/v29/wasm/pgagent_wasm/contracts/pgagent-fiber-core-1.0.0-fiber/expected.wit"
LOCK_FILE="$SCRIPT_DIR/toolchain.lock"

COMPONENT_LIMIT=65536
CORE_EXPORTS_EXPECTED="cabi_realloc memory step"
COMPONENT_EXPORT_LINE="export step: func(input: list<u8>) -> result<list<u8>, string>;"

# Canonical `pgagent:component` declaration (schema v29-wasm-admission-
# declaration-v1).  Byte-exact, sorted keys, compact separators, no trailing
# newline.  SHA-256 and size are pinned in toolchain.lock.
DECLARATION='{"capabilities":[],"component":{"package":"pgagent:fiber-core","version":"1.0.0","world":"fiber"},"exports":["step"],"imports":[],"profile":"v29-wasm-admission-profile-v1","schema":"v29-wasm-admission-declaration-v1","schema_version":1}'

log() { printf '[c17-build] %s\n' "$*"; }
fail() { printf '[c17-build] ERROR: %s\n' "$*" >&2; exit 1; }

lock_get() {
  sed -n "s/^[[:space:]]*$1[[:space:]]*=[[:space:]]*\"\\([^\"]*\\)\".*/\\1/p" "$LOCK_FILE" | head -n 1
}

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
  elif command -v sha256sum >/dev/null 2>&1; then
    sha256sum | awk '{print $1}'
  else
    fail "neither shasum nor sha256sum is available"
  fi
}

file_bytes() { wc -c <"$1" | tr -d '[:space:]'; }

# LEB128 for the custom-section header (values here are < 16384).
uleb() {
  local v="$1" out=""
  while :; do
    local b=$(( v & 0x7f ))
    v=$(( v >> 7 ))
    if [ "$v" -ne 0 ]; then
      out="${out}\\x$(printf '%02x' $(( b | 0x80 )))"
    else
      out="${out}\\x$(printf '%02x' "$b")"
      break
    fi
  done
  printf '%b' "$out"
}

run_tool() {
  local label="$1" log_file="$2"
  shift 2
  if ! "$@" >"$log_file" 2>&1; then
    printf '[c17-build] ERROR: %s failed\n' "$label" >&2
    tail -n 40 "$log_file" >&2 || true
    exit 1
  fi
}

# ---------------------------------------------------------------------------
# 1. Out directory resolution (the only writable location).
# ---------------------------------------------------------------------------
OUT_DIR_ARG=""
case "${1:-}" in
  "") ;;
  --out-dir)
    shift
    OUT_DIR_ARG="${1:-}"
    [ -n "$OUT_DIR_ARG" ] || fail "--out-dir requires a path"
    ;;
  --out-dir=*) OUT_DIR_ARG="${1#--out-dir=}" ;;
  -h | --help)
    sed -n '2,30p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'
    exit 0
    ;;
  -*) fail "unknown option: $1" ;;
  *) OUT_DIR_ARG="$1" ;;
esac

OUT_DIR="${OUT_DIR_ARG:-${OUT_DIR:-$REPO_ROOT/v29/.scratch/g62-c17/build}}"
case "$OUT_DIR" in
  /*) ;;
  *) OUT_DIR="$PWD/$OUT_DIR" ;;
esac
[ -n "$OUT_DIR" ] || fail "OUT_DIR must not be empty"
[ "$OUT_DIR" != "/" ] || fail "refusing to build into /"
if [ -e "$OUT_DIR" ] && [ ! -d "$OUT_DIR" ]; then
  fail "OUT_DIR exists and is not a directory: $OUT_DIR"
fi

# ---------------------------------------------------------------------------
# 2. Toolchain pin (toolchain.lock): exact versions and binary SHA-256.
# ---------------------------------------------------------------------------
[ -f "$LOCK_FILE" ] || fail "missing toolchain.lock: $LOCK_FILE"
[ -f "$GUEST_SRC" ] || fail "missing guest source: $GUEST_SRC"
[ -f "$WIT_LOCAL" ] || fail "missing local WIT: $WIT_LOCAL"
[ -f "$G5_WIT" ] || fail "missing G5 contract WIT: $G5_WIT"

lock_clang_path="$(lock_get clang_path)"
lock_clang_version="$(lock_get clang_version)"
lock_clang_sha256="$(lock_get clang_sha256)"
lock_wasm_tools_path="$(lock_get wasm_tools_path)"
lock_wasm_tools_version="$(lock_get wasm_tools_version)"
lock_wasm_tools_sha256="$(lock_get wasm_tools_sha256)"
lock_wasmtime_path="$(lock_get wasmtime_selftest_path)"
lock_wasmtime_version="$(lock_get wasmtime_selftest_version)"
lock_wasmtime_sha256="$(lock_get wasmtime_selftest_sha256)"
lock_declaration_sha256="$(lock_get declaration_sha256)"
lock_declaration_size="$(lock_get declaration_size)"
lock_component_limit="$(lock_get component_size_limit)"

for pair in "clang_version:$lock_clang_version" "clang_sha256:$lock_clang_sha256" \
  "wasm_tools_version:$lock_wasm_tools_version" "wasm_tools_sha256:$lock_wasm_tools_sha256" \
  "declaration_sha256:$lock_declaration_sha256" "declaration_size:$lock_declaration_size" \
  "component_size_limit:$lock_component_limit"; do
  [ -n "${pair#*:}" ] || fail "toolchain.lock missing ${pair%%:*}"
done
[ "$lock_component_limit" = "$COMPONENT_LIMIT" ] || \
  fail "toolchain.lock component_size_limit=$lock_component_limit != $COMPONENT_LIMIT"

CLANG="${CLANG:-}"
if [ -z "$CLANG" ] && [ -n "$lock_clang_path" ] && [ -x "$lock_clang_path" ]; then
  CLANG="$lock_clang_path"
fi
if [ -z "$CLANG" ]; then
  CLANG="$(command -v clang || true)"
fi
[ -n "$CLANG" ] && [ -x "$CLANG" ] || fail "clang not found (set CLANG or install the locked toolchain)"
CLANG="$(cd "$(dirname "$CLANG")" && pwd)/$(basename "$CLANG")"

WASM_TOOLS="${WASM_TOOLS:-}"
if [ -z "$WASM_TOOLS" ] && [ -n "$lock_wasm_tools_path" ] && [ -x "$lock_wasm_tools_path" ]; then
  WASM_TOOLS="$lock_wasm_tools_path"
fi
if [ -z "$WASM_TOOLS" ]; then
  WASM_TOOLS="$(command -v wasm-tools || true)"
fi
[ -n "$WASM_TOOLS" ] && [ -x "$WASM_TOOLS" ] || fail "wasm-tools not found (set WASM_TOOLS or install the locked toolchain)"

clang_version_out="$("$CLANG" --version 2>&1 | head -n 1 || true)"
[ "$clang_version_out" = "$lock_clang_version" ] || \
  fail "clang version mismatch: expected '$lock_clang_version', got '$clang_version_out'"
clang_sha256="$(sha256_file "$CLANG")"
[ "$clang_sha256" = "$lock_clang_sha256" ] || \
  fail "clang SHA-256 mismatch at $CLANG: expected $lock_clang_sha256, got $clang_sha256"

wasm_tools_version_out="$("$WASM_TOOLS" --version 2>&1 | head -n 1 || true)"
[ "$wasm_tools_version_out" = "$lock_wasm_tools_version" ] || \
  fail "wasm-tools version mismatch: expected '$lock_wasm_tools_version', got '$wasm_tools_version_out'"
wasm_tools_sha256="$(sha256_file "$WASM_TOOLS")"
[ "$wasm_tools_sha256" = "$lock_wasm_tools_sha256" ] || \
  fail "wasm-tools SHA-256 mismatch at $WASM_TOOLS: expected $lock_wasm_tools_sha256, got $wasm_tools_sha256"

command -v python3 >/dev/null 2>&1 || \
  fail "python3 not found; it is required only to validate build.json metadata"

# The local WIT must be byte-identical to the frozen G5 contract WIT.
cmp -s "$WIT_LOCAL" "$G5_WIT" || \
  fail "wit/expected.wit drifted from the G5 contract expected.wit"
wit_sha256="$(sha256_file "$WIT_LOCAL")"

# The canonical declaration must match its pinned bytes.
declaration_bytes="$(printf '%s' "$DECLARATION" | wc -c | tr -d '[:space:]')"
[ "$declaration_bytes" = "$lock_declaration_size" ] || \
  fail "declaration size ${declaration_bytes} != locked ${lock_declaration_size}"
declaration_sha256="$(printf '%s' "$DECLARATION" | sha256_stdin)"
[ "$declaration_sha256" = "$lock_declaration_sha256" ] || \
  fail "declaration SHA-256 ${declaration_sha256} != locked ${lock_declaration_sha256}"

log "toolchain: $lock_clang_version (sha256 $clang_sha256)"
log "toolchain: $lock_wasm_tools_version (sha256 $wasm_tools_sha256)"
if [ -n "$lock_wasmtime_path" ] && [ -x "$lock_wasmtime_path" ]; then
  wasmtime_seen="$("$lock_wasmtime_path" --version 2>&1 | head -n 1 || true)"
  log "self-test probe runner (not invoked): $wasmtime_seen"
fi
log "contract: $WIT_LOCAL sha256=$wit_sha256"
log "declaration: $declaration_bytes bytes sha256=$declaration_sha256"

# ---------------------------------------------------------------------------
# 3. Two independent clean rounds (OUT_DIR is created only after every
#    toolchain/contract gate above has passed, so a failed build leaves no
#    directory behind).
# ---------------------------------------------------------------------------
mkdir -p "$OUT_DIR"
OUT_DIR="$(cd "$OUT_DIR" && pwd)"
log "OUT_DIR=$OUT_DIR"

WORK_DIR="$OUT_DIR/.c17-build-work.$$"
tmp_core=""
tmp_component=""
tmp_declared=""
tmp_build_json=""
cleanup() {
  rm -rf -- "$WORK_DIR"
  if [ -n "$tmp_core" ]; then rm -f -- "$tmp_core"; fi
  if [ -n "$tmp_component" ]; then rm -f -- "$tmp_component"; fi
  if [ -n "$tmp_declared" ]; then rm -f -- "$tmp_declared"; fi
  if [ -n "$tmp_build_json" ]; then rm -f -- "$tmp_build_json"; fi
  return 0
}
trap cleanup EXIT
mkdir -p "$WORK_DIR"

uleb_len() {
  local v="$1" n=0
  while :; do
    n=$((n + 1))
    v=$((v >> 7))
    [ "$v" -eq 0 ] && break
  done
  printf '%s' "$n"
}

append_declaration() {
  local component="$1" declared="$2" name="pgagent:component"
  local name_len=${#name}
  local body_len=$(( $(uleb_len "$name_len") + name_len + declaration_bytes ))
  cp "$component" "$declared"
  {
    printf '\x00'
    uleb "$body_len"
    printf "\\x$(printf '%02x' "$name_len")"
    printf '%s' "$name"
    printf '%s' "$DECLARATION"
  } >>"$declared"
}

build_round() {
  local round="$1" round_dir="$2"
  local core="$round_dir/core.wasm"
  local embedded="$round_dir/embedded.wasm"
  local component="$round_dir/component.wasm"
  local declared="$round_dir/declared.wasm"
  local logs="$round_dir/logs"
  mkdir -p "$logs"

  log "round $round: clang -O2 freestanding wasm32"
  run_tool "round $round clang" "$logs/clang.log" \
    "$CLANG" --target=wasm32 -O2 -nostdlib -fno-builtin -Wall -Wextra -Werror \
    -Wl,--no-entry -Wl,--export-memory -Wl,--export=cabi_realloc \
    -Wl,--export=step -Wl,--max-memory=16777216 "$GUEST_SRC" -o "$core"

  run_tool "round $round core validate" "$logs/core-validate.log" \
    "$WASM_TOOLS" validate "$core"
  run_tool "round $round core print" "$logs/core.print" \
    "$WASM_TOOLS" print "$core"

  local core_imports core_exports
  core_imports="$(grep -cE '^  \(import[[:space:]]' "$logs/core.print" || true)"
  [ "$core_imports" -eq 0 ] || fail "round $round: core has $core_imports imports (expected 0)"
  core_exports="$(sed -n 's/^  (export "\([^"]*\)".*/\1/p' "$logs/core.print" | sort | tr '\n' ' ' | sed 's/[[:space:]]*$//')"
  [ "$core_exports" = "$CORE_EXPORTS_EXPECTED" ] || \
    fail "round $round: core exports are [$core_exports], expected [$CORE_EXPORTS_EXPECTED]"

  # Operational memory must be typed within the G5 16 MiB ceiling: 256 pages.
  local core_memory_line mem_min mem_max
  core_memory_line="$(grep -E '^  \(memory' "$logs/core.print" | head -n 1 || true)"
  mem_min="$(printf '%s\n' "$core_memory_line" | sed -E 's/^ *\(memory \(;[0-9]+;\) ([0-9]+) ([0-9]+)\)$/\1/')"
  mem_max="$(printf '%s\n' "$core_memory_line" | sed -E 's/^ *\(memory \(;[0-9]+;\) ([0-9]+) ([0-9]+)\)$/\2/')"
  case "$mem_min" in '' | *[!0-9]*) fail "round $round: cannot parse core memory type from [$core_memory_line]" ;; esac
  case "$mem_max" in '' | *[!0-9]*) fail "round $round: core memory has no explicit maximum ([$core_memory_line])" ;; esac
  [ "$mem_max" -eq 256 ] || \
    fail "round $round: core memory maximum is $mem_max pages, expected 256 (16 MiB)"
  [ "$mem_min" -le 256 ] || \
    fail "round $round: core memory minimum is $mem_min pages, above the 16 MiB ceiling"
  R_MEM_MIN="$mem_min"
  R_MEM_MAX="$mem_max"

  run_tool "round $round component embed" "$logs/component-embed.log" \
    "$WASM_TOOLS" component embed "$WIT_LOCAL" --world fiber "$core" -o "$embedded"
  run_tool "round $round component new" "$logs/component-new.log" \
    "$WASM_TOOLS" component new "$embedded" -o "$component"
  run_tool "round $round component validate" "$logs/component-validate.log" \
    "$WASM_TOOLS" validate "$component"

  append_declaration "$component" "$declared"

  run_tool "round $round declared validate" "$logs/declared-validate.log" \
    "$WASM_TOOLS" validate "$declared"
  run_tool "round $round component targets" "$logs/component-targets.log" \
    "$WASM_TOOLS" component targets "$WIT_LOCAL" --world fiber "$declared"
  run_tool "round $round component wit" "$logs/component.wit.txt" \
    "$WASM_TOOLS" component wit "$declared"
  run_tool "round $round declared print" "$logs/declared.print" \
    "$WASM_TOOLS" print "$declared"

  local declared_bytes
  declared_bytes="$(file_bytes "$declared")"
  [ "$declared_bytes" -le "$COMPONENT_LIMIT" ] || \
    fail "round $round: declared component is $declared_bytes bytes (limit $COMPONENT_LIMIT)"

  if grep -q '(import' "$logs/declared.print"; then
    fail "round $round: declared component contains an import"
  fi
  if grep -q 'import' "$logs/component.wit.txt"; then
    fail "round $round: component WIT surface contains an import"
  fi
  local wit_exports
  wit_exports="$(grep -cE '^[[:space:]]*export ' "$logs/component.wit.txt" || true)"
  [ "$wit_exports" -eq 1 ] || fail "round $round: component WIT has $wit_exports exports (expected 1)"
  grep -Fq "$COMPONENT_EXPORT_LINE" "$logs/component.wit.txt" || \
    fail "round $round: component WIT export surface differs from the frozen step signature"

  # The declaration must be the exact appended section payload.
  if ! tail -c "$declaration_bytes" "$declared" | cmp -s - <(printf '%s' "$DECLARATION"); then
    fail "round $round: pgagent:component payload does not match the canonical declaration"
  fi

  R_CORE_SHA="$(sha256_file "$core")"
  R_COMPONENT_SHA="$(sha256_file "$component")"
  R_DECLARED_SHA="$(sha256_file "$declared")"
  R_DECLARED_BYTES="$declared_bytes"
  R_CORE_BYTES="$(file_bytes "$core")"
  R_COMPONENT_BYTES="$(file_bytes "$component")"
  R_CORE_EXPORTS="$core_exports"
  R_CORE_IMPORTS="$core_imports"
  R_MEM_PAGES="$mem_min/$mem_max"
  log "round $round: core $R_CORE_SHA ($R_CORE_BYTES B)"
  log "round $round: component $R_COMPONENT_SHA ($R_COMPONENT_BYTES B)"
  log "round $round: declared $R_DECLARED_SHA ($R_DECLARED_BYTES B)"
}

build_round 1 "$WORK_DIR/round-1"
round1=( "$R_CORE_SHA" "$R_COMPONENT_SHA" "$R_DECLARED_SHA" "$R_DECLARED_BYTES" "$R_MEM_PAGES" )

build_round 2 "$WORK_DIR/round-2"
round2=( "$R_CORE_SHA" "$R_COMPONENT_SHA" "$R_DECLARED_SHA" "$R_DECLARED_BYTES" "$R_MEM_PAGES" )

[ "${round1[0]}" = "${round2[0]}" ] || \
  fail "core SHA-256 differs between rounds: ${round1[0]} != ${round2[0]}"
[ "${round1[1]}" = "${round2[1]}" ] || \
  fail "component SHA-256 differs between rounds: ${round1[1]} != ${round2[1]}"
[ "${round1[2]}" = "${round2[2]}" ] || \
  fail "declared SHA-256 differs between rounds: ${round1[2]} != ${round2[2]}"
[ "${round1[3]}" = "${round2[3]}" ] || \
  fail "declared size differs between rounds: ${round1[3]} != ${round2[3]}"
[ "${round1[4]}" = "${round2[4]}" ] || \
  fail "core memory type differs between rounds: ${round1[4]} != ${round2[4]}"
log "two independent clean builds: core, component, and declared digests match"

# ---------------------------------------------------------------------------
# 4. Publish artifacts + deterministic build metadata (OUT_DIR only).
# ---------------------------------------------------------------------------
core_bytes="$R_CORE_BYTES"
component_bytes="$R_COMPONENT_BYTES"
declared_bytes="$R_DECLARED_BYTES"
core_sha="$R_CORE_SHA"
component_sha="$R_COMPONENT_SHA"
declared_sha="$R_DECLARED_SHA"
guest_c_bytes="$(file_bytes "$GUEST_SRC")"
guest_c_sha="$(sha256_file "$GUEST_SRC")"
core_exports_json="$(printf '%s\n' "$CORE_EXPORTS_EXPECTED" | awk '{printf "["; for (i = 1; i <= NF; i++) printf "%s\"%s\"", (i > 1 ? ", " : ""), $i; printf "]"}')"

tmp_core="$OUT_DIR/.core.wasm.$$"
tmp_component="$OUT_DIR/.component.wasm.$$"
tmp_declared="$OUT_DIR/.declared.wasm.$$"
tmp_build_json="$OUT_DIR/.build.json.$$"

cp "$WORK_DIR/round-1/core.wasm" "$tmp_core"
cp "$WORK_DIR/round-1/component.wasm" "$tmp_component"
cp "$WORK_DIR/round-1/declared.wasm" "$tmp_declared"

cat >"$tmp_build_json" <<EOF
{
  "schema": "v29-g6-c17-build-v1",
  "schema_version": 1,
  "task": "G6-2",
  "language": "c17",
  "semantics": "g6-dispatch-u53-v1",
  "abi": "pgagent:fiber-core@1.0.0#fiber",
  "world": "fiber",
  "artifacts": {
    "core": {"file": "core.wasm", "bytes": $core_bytes, "sha256": "$core_sha"},
    "component": {"file": "component.wasm", "bytes": $component_bytes, "sha256": "$component_sha"},
    "declared": {"file": "declared.wasm", "bytes": $declared_bytes, "sha256": "$declared_sha"}
  },
  "declaration": {"section": "pgagent:component", "bytes": $declaration_bytes, "sha256": "$declaration_sha256", "schema": "v29-wasm-admission-declaration-v1", "schema_version": 1, "canonical": true},
  "contract": {"wit": "wit/expected.wit", "world": "fiber", "wit_sha256": "$wit_sha256", "g5_contract_wit_sha256": "$wit_sha256", "wit_matches_g5_contract": true},
  "source": {"guest_c": {"file": "src/guest.c", "bytes": $guest_c_bytes, "sha256": "$guest_c_sha"}},
  "toolchain": {
    "clang": {"version": "$lock_clang_version", "sha256": "$clang_sha256", "target": "wasm32"},
    "wasm_tools": {"version": "$lock_wasm_tools_version", "sha256": "$wasm_tools_sha256"},
    "wasmtime_selftest": {"version": "$lock_wasmtime_version", "sha256": "$lock_wasmtime_sha256", "invoked_by_build": false}
  },
  "limits": {"component_bytes": 65536, "memory_bytes": 16777216, "table_elements": 1024, "fuel": 1000000000, "depth": 1, "input_bytes": 1048576, "output_bytes": 1048576},
  "gates": {
    "core_validate": "ok",
    "core_imports": $R_CORE_IMPORTS,
    "core_exports": $core_exports_json,
    "declared_validate": "ok",
    "component_targets": "ok",
    "component_imports": 0,
    "component_exports": ["step"],
    "declared_bytes": $declared_bytes,
    "core_memory_pages": {"min": $R_MEM_MIN, "max": $R_MEM_MAX},
    "core_memory_ceiling_ok": true,
    "component_size_limit_ok": true,
    "declaration_section_appended": true,
    "two_round_digest_match": true
  }
}
EOF

python3 - "$tmp_build_json" <<'PY' || fail "build.json is not valid JSON"
import json, sys
with open(sys.argv[1], "r", encoding="utf-8") as handle:
    document = json.load(handle)
if document.get("gates", {}).get("two_round_digest_match") is not True:
    raise SystemExit("gates.two_round_digest_match is not true")
if document.get("artifacts", {}).get("declared", {}).get("bytes") != document.get("gates", {}).get("declared_bytes"):
    raise SystemExit("declared byte count disagrees between artifacts and gates")
PY

mv -f "$tmp_core" "$OUT_DIR/core.wasm"
mv -f "$tmp_component" "$OUT_DIR/component.wasm"
mv -f "$tmp_declared" "$OUT_DIR/declared.wasm"
mv -f "$tmp_build_json" "$OUT_DIR/build.json"
chmod 0644 "$OUT_DIR/core.wasm" "$OUT_DIR/component.wasm" "$OUT_DIR/declared.wasm" "$OUT_DIR/build.json"

# ---------------------------------------------------------------------------
# 5. Summary.
# ---------------------------------------------------------------------------
printf '\n'
echo "core_sha256=$core_sha"
echo "core_bytes=$core_bytes"
echo "core_exports=$CORE_EXPORTS_EXPECTED"
echo "core_imports=$R_CORE_IMPORTS"
echo "component_sha256=$component_sha"
echo "component_bytes=$component_bytes"
echo "declared_sha256=$declared_sha"
echo "declared_bytes=$declared_bytes"
echo "declaration_sha256=$declaration_sha256"
echo "declaration_bytes=$declaration_bytes"
echo "component_exports=step"
echo "component_imports=0"
echo "component_size_limit=$COMPONENT_LIMIT"
echo "component_targets=ok"
echo "core_memory_pages=$R_MEM_MIN/$R_MEM_MAX"
echo "two_round_digest_match=true"
echo "clang_version=$lock_clang_version"
echo "clang_sha256=$clang_sha256"
echo "wasm_tools_version=$lock_wasm_tools_version"
echo "wasm_tools_sha256=$wasm_tools_sha256"
echo "guest_c_sha256=$guest_c_sha"
echo "wit_sha256=$wit_sha256"
echo "output_dir=$OUT_DIR"
log "BUILD OK"
