#!/usr/bin/env bash
# V29 G6-3 MoonBit envelope-v1 harness build — fail-closed, offline,
# deterministic.
#
# Builds the isolated envelope guest in `harness/guest/` (module
# `pgagent/g6_harness`) with the pinned MoonBit toolchain, turns the core module
# into a component for `wit/expected.wit` world `fiber`, appends the canonical
# `pgagent:component` declaration section, and publishes exactly:
#
#   $OUT_DIR/core.wasm       moonc core module (pre-componentization)
#   $OUT_DIR/component.wasm  component before the pgagent:component section
#   $OUT_DIR/declared.wasm   final component including the declaration section
#   $OUT_DIR/build.json      deterministic metadata (digests/sizes/toolchain/gates)
#
# Nothing else is published.  Build scratch (two independent clean rounds) is
# created inside $OUT_DIR and removed before exit, so the script writes only
# inside OUT_DIR.
#
# The H5c raw preflight tree (`guest/**`, `patches/**`, `build.sh`,
# `toolchain.lock`, `README.md`, `recheck.sh`, `wit/expected.wit`) is read-only
# here: the generated ABI package and `bindings.mbt` under `harness/guest/` are
# byte-identical copies and are compared with `cmp` on every build.
#
# Usage:
#   OUT_DIR=/tmp/g63-out ./build_harness.sh
#   ./build_harness.sh /tmp/g63-out
#   ./build_harness.sh --out-dir /tmp/g63-out
#   ./build_harness.sh --out-dir=/tmp/g63-out
#
# Exit codes: 0 = every gate passed and artifacts published; 1 = FAIL.
# A failed build publishes nothing and leaves no partially written artifact.
#
# Offline: no network, no package manager, no database, no host runtime.  The
# only tools executed are the pinned moon/moonc and wasm-tools (plus python3,
# which is used solely to prove `build.json` parses).
set -euo pipefail

export LC_ALL=C
export LANG=C
export TZ=UTC

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../../../.." && pwd)"
HARNESS_DIR="$SCRIPT_DIR/harness"
GUEST_DIR="$HARNESS_DIR/guest"
H5C_ROOT="$SCRIPT_DIR"
WIT_LOCAL="$SCRIPT_DIR/wit/expected.wit"
G5_WIT="$REPO_ROOT/v29/wasm/pgagent_wasm/contracts/pgagent-fiber-core-1.0.0-fiber/expected.wit"
LOCK_FILE="$HARNESS_DIR/toolchain.lock"

MOON_HOME="${MOON_HOME:-$REPO_ROOT/v29/.scratch/h5-moonbit/toolchain/moon-home}"
MOON_BIN="$MOON_HOME/bin/moon"
MOONC_BIN="$MOON_HOME/bin/moonc"

COMPONENT_LIMIT=65536
CORE_EXPORTS_EXPECTED="cabi_post_step cabi_realloc memory step"
COMPONENT_EXPORT_LINE="export step: func(input: list<u8>) -> result<list<u8>, string>;"

# Canonical `pgagent:component` declaration (schema v29-wasm-admission-
# declaration-v1).  Byte-identical to the C17/Rust formal guests: sorted keys,
# compact separators, no trailing newline.  SHA-256 and size are pinned in
# harness/toolchain.lock.
DECLARATION='{"capabilities":[],"component":{"package":"pgagent:fiber-core","version":"1.0.0","world":"fiber"},"exports":["step"],"imports":[],"profile":"v29-wasm-admission-profile-v1","schema":"v29-wasm-admission-declaration-v1","schema_version":1}'

log() { printf '[g63-harness-build] %s\n' "$*"; }
fail() { printf '[g63-harness-build] ERROR: %s\n' "$*" >&2; exit 1; }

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

uleb_len() {
  local v="$1" n=0
  while :; do
    n=$((n + 1))
    v=$((v >> 7))
    [ "$v" -eq 0 ] && break
  done
  printf '%s' "$n"
}

run_tool() {
  local label="$1" log_file="$2"
  shift 2
  if ! "$@" >"$log_file" 2>&1; then
    printf '[g63-harness-build] ERROR: %s failed\n' "$label" >&2
    tail -n 40 "$log_file" >&2 || true
    exit 1
  fi
}

check_marker() {
  local file="$1" needle="$2" label="$3"
  if ! grep -Fq -- "$needle" "$file"; then
    fail "patch marker missing ($label): '$needle' not found in ${file#"$REPO_ROOT"/}"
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
    sed -n '2,44p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'
    exit 0
    ;;
  -*) fail "unknown option: $1" ;;
  *) OUT_DIR_ARG="$1" ;;
esac

OUT_DIR="${OUT_DIR_ARG:-${OUT_DIR:-$REPO_ROOT/v29/.scratch/g63-moonbit/build}}"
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
# 2. Toolchain pin (harness/toolchain.lock): exact versions and binary SHA-256.
# ---------------------------------------------------------------------------
[ -f "$LOCK_FILE" ] || fail "missing harness/toolchain.lock: $LOCK_FILE"
[ -f "$WIT_LOCAL" ] || fail "missing local WIT: $WIT_LOCAL"
[ -f "$G5_WIT" ] || fail "missing G5 contract WIT: $G5_WIT"
[ -d "$GUEST_DIR" ] || fail "missing harness guest: $GUEST_DIR"
[ -x "$MOON_BIN" ] || fail "moon binary not executable: $MOON_BIN"
[ -x "$MOONC_BIN" ] || fail "moonc binary not executable: $MOONC_BIN"

lock_moon_version="$(lock_get moon_version)"
lock_moon_commit="$(lock_get moon_commit)"
lock_moon_sha256="$(lock_get moon_sha256)"
lock_moonc_version="$(lock_get moonc_version)"
lock_moonc_sha256="$(lock_get moonc_sha256)"
lock_moon_component="$(lock_get moon_component)"
lock_wasm_tools_path="$(lock_get wasm_tools_path)"
lock_wasm_tools_version="$(lock_get wasm_tools_version)"
lock_wasm_tools_sha256="$(lock_get wasm_tools_sha256)"
lock_probe_wasmtime_path="$(lock_get probe_wasmtime_path)"
lock_probe_wasmtime_version="$(lock_get probe_wasmtime_version)"
lock_probe_wasmtime_sha256="$(lock_get probe_wasmtime_sha256)"
lock_declaration_sha256="$(lock_get declaration_sha256)"
lock_declaration_size="$(lock_get declaration_size)"
lock_component_limit="$(lock_get component_size_limit)"

for pair in "moon_version:$lock_moon_version" "moon_commit:$lock_moon_commit" \
  "moon_sha256:$lock_moon_sha256" "moonc_version:$lock_moonc_version" \
  "moonc_sha256:$lock_moonc_sha256" "moon_component:$lock_moon_component" \
  "wasm_tools_version:$lock_wasm_tools_version" \
  "wasm_tools_sha256:$lock_wasm_tools_sha256" \
  "probe_wasmtime_version:$lock_probe_wasmtime_version" \
  "declaration_sha256:$lock_declaration_sha256" \
  "declaration_size:$lock_declaration_size" \
  "component_size_limit:$lock_component_limit"; do
  [ -n "${pair#*:}" ] || fail "harness/toolchain.lock missing ${pair%%:*}"
done
[ "$lock_component_limit" = "$COMPONENT_LIMIT" ] || \
  fail "toolchain.lock component_size_limit=$lock_component_limit != $COMPONENT_LIMIT"

moon_version_out="$("$MOON_BIN" version 2>&1 || true)"
case "$moon_version_out" in
  *"$lock_moon_version"*"$lock_moon_commit"*) ;;
  *) fail "moon version mismatch: expected $lock_moon_version ($lock_moon_commit), got: $moon_version_out" ;;
esac
moon_sha256="$(sha256_file "$MOON_BIN")"
[ "$moon_sha256" = "$lock_moon_sha256" ] || \
  fail "moon SHA-256 mismatch: expected $lock_moon_sha256, got $moon_sha256"

moonc_version_out="$("$MOONC_BIN" -v 2>&1 || true)"
case "$moonc_version_out" in
  *"$lock_moonc_version"*) ;;
  *) fail "moonc version mismatch: expected $lock_moonc_version, got: $moonc_version_out" ;;
esac
moonc_sha256="$(sha256_file "$MOONC_BIN")"
[ "$moonc_sha256" = "$lock_moonc_sha256" ] || \
  fail "moonc SHA-256 mismatch: expected $lock_moonc_sha256, got $moonc_sha256"

WASM_TOOLS="${WASM_TOOLS:-}"
if [ -z "$WASM_TOOLS" ] && [ -n "$lock_wasm_tools_path" ] && [ -x "$lock_wasm_tools_path" ]; then
  WASM_TOOLS="$lock_wasm_tools_path"
fi
if [ -z "$WASM_TOOLS" ]; then
  WASM_TOOLS="$(command -v wasm-tools || true)"
fi
[ -n "$WASM_TOOLS" ] && [ -x "$WASM_TOOLS" ] || \
  fail "wasm-tools not found (set WASM_TOOLS or install the locked toolchain)"
wasm_tools_version_out="$("$WASM_TOOLS" --version 2>&1 | head -n 1 || true)"
[ "$wasm_tools_version_out" = "$lock_wasm_tools_version" ] || \
  fail "wasm-tools version mismatch: expected '$lock_wasm_tools_version', got '$wasm_tools_version_out'"
wasm_tools_sha256="$(sha256_file "$WASM_TOOLS")"
[ "$wasm_tools_sha256" = "$lock_wasm_tools_sha256" ] || \
  fail "wasm-tools SHA-256 mismatch: expected $lock_wasm_tools_sha256, got $wasm_tools_sha256"

command -v python3 >/dev/null 2>&1 || \
  fail "python3 not found; it is required only to validate build.json metadata"

probe_wasmtime_seen=""
if [ -n "$lock_probe_wasmtime_path" ] && [ -x "$lock_probe_wasmtime_path" ]; then
  probe_wasmtime_seen="$("$lock_probe_wasmtime_path" --version 2>&1 | head -n 1 || true)"
fi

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

log "toolchain: moon $lock_moon_version ($lock_moon_commit) sha256=$moon_sha256"
log "toolchain: moonc $lock_moonc_version sha256=$moonc_sha256"
log "toolchain: $lock_wasm_tools_version sha256=$wasm_tools_sha256"
if [ -n "$probe_wasmtime_seen" ]; then
  log "offline probe runner (not invoked): $probe_wasmtime_seen (G5 live engine stays 52.0.1)"
fi
log "contract: $WIT_LOCAL sha256=$wit_sha256"
log "declaration: $declaration_bytes bytes sha256=$declaration_sha256"
log "MOON_HOME=$MOON_HOME"

# ---------------------------------------------------------------------------
# 3. Patch markers (C1 allocator, C2 post-return) and H5c template parity.
# ---------------------------------------------------------------------------
CABI_MBT="$GUEST_DIR/gen/cabi/cabi.mbt"
IMPL_MBT="$GUEST_DIR/impl/impl.mbt"
BINDINGS_MBT="$GUEST_DIR/impl/bindings.mbt"
CABI_PKG="$GUEST_DIR/gen/cabi/moon.pkg"
[ -f "$CABI_MBT" ] || fail "missing harness/guest/gen/cabi/cabi.mbt"
[ -f "$IMPL_MBT" ] || fail "missing harness/guest/impl/impl.mbt"
[ -f "$BINDINGS_MBT" ] || fail "missing harness/guest/impl/bindings.mbt"

check_marker "$CABI_MBT" 'i32.const 8 i32.add call $moonbit.gc.malloc' 'C1 wasm_alloc header size 8'
check_marker "$CABI_MBT" 'local.get 0 call $moonbit.init_array8' 'C1 init_array8 length'
check_marker "$IMPL_MBT" 'cabi_post_step' 'C2 cabi_post_step export'
check_marker "$IMPL_MBT" '#export_name("cabi_post_step")' 'C2 cabi_post_step export name'
check_marker "$IMPL_MBT" '@cabi.cabi_reset()' 'C2 post-return buffer reset'

# The H5b/H5c generated ABI templates must be carried over byte-for-byte, so
# the H5b allocator/post-return patches stay in force in the isolated module.
cmp -s "$CABI_MBT" "$H5C_ROOT/guest/gen/cabi/cabi.mbt" || \
  fail "harness/guest/gen/cabi/cabi.mbt drifted from the H5c patched template"
cmp -s "$CABI_PKG" "$H5C_ROOT/guest/gen/cabi/moon.pkg" || \
  fail "harness/guest/gen/cabi/moon.pkg drifted from the H5c generated package"
cmp -s "$BINDINGS_MBT" "$H5C_ROOT/guest/impl/bindings.mbt" || \
  fail "harness/guest/impl/bindings.mbt drifted from the H5c generated bindings"
log "patch markers: OK (C1 allocator x2, C2 cabi_post_step x3); H5c ABI template parity: OK"

# ---------------------------------------------------------------------------
# 4. Two independent clean rounds (OUT_DIR is created only after every
#    toolchain/contract/marker gate above has passed, so a failed build leaves
#    no directory behind).
# ---------------------------------------------------------------------------
mkdir -p "$OUT_DIR"
OUT_DIR="$(cd "$OUT_DIR" && pwd)"
log "OUT_DIR=$OUT_DIR"

WORK_DIR="$OUT_DIR/.g63-harness-work.$$"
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

run_moon_build() {
  local target_dir="$1" home_dir="$2" log_file="$3"
  mkdir -p "$target_dir" "$home_dir/tmp" "$home_dir/.cache" "$home_dir/.config" "$home_dir/.local/share"
  local -a clean_env=(
    "HOME=$home_dir"
    "MOON_HOME=$MOON_HOME"
    "XDG_CACHE_HOME=$home_dir/.cache"
    "XDG_CONFIG_HOME=$home_dir/.config"
    "XDG_DATA_HOME=$home_dir/.local/share"
    "TMPDIR=$home_dir/tmp"
    "PATH=$MOON_HOME/bin:/usr/bin:/bin:/usr/sbin:/sbin"
    "LC_ALL=C"
    "LANG=C"
    "TZ=UTC"
  )
  local -a build_cmd=(
    "$MOON_BIN" -C "$GUEST_DIR" build
    --target wasm
    --release
    --strip
    --frozen
    --target-dir "$target_dir"
  )
  if [ -x /usr/bin/sandbox-exec ]; then
    /usr/bin/sandbox-exec -p '(version 1)(allow default)(deny network*)' \
      env -i "${clean_env[@]}" "${build_cmd[@]}" >"$log_file" 2>&1
  else
    log "warning: sandbox-exec unavailable; relying on --frozen for offline build"
    env -i "${clean_env[@]}" "${build_cmd[@]}" >"$log_file" 2>&1
  fi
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

# Read the core memory type from `wasm-tools print` output.  MoonBit emits
# `(memory (;0;) <min>)` with no explicit maximum; the G5 Store limiter is what
# enforces the 16 MiB runtime ceiling (same shape as the admitted H5c guest).
read_core_memory() {
  local print_file="$1"
  local line cleaned
  line="$(grep -E '^  \(memory' "$print_file" | head -n 1 || true)"
  [ -n "$line" ] || fail "cannot find the core memory declaration"
  cleaned="$(printf '%s\n' "$line" | sed -E 's/\(;[0-9]+;\)//g')"
  local min max
  min="$(printf '%s' "$cleaned" | sed -E 's/^[^0-9]*([0-9]+).*$/\1/')"
  max="$(printf '%s' "$cleaned" | sed -E 's/^[^0-9]*[0-9]+[[:space:]]+([0-9]+).*$/\1/')"
  case "$min" in '' | *[!0-9]*) fail "cannot parse core memory minimum from [$line]" ;; esac
  case "$max" in '' | *[!0-9]*) max="none" ;; esac
  [ "$min" -le 256 ] || fail "core memory minimum is $min pages, above the 16 MiB ceiling"
  if [ "$max" != "none" ]; then
    [ "$max" -eq 256 ] || fail "core memory maximum is $max pages, expected 256 (16 MiB)"
  fi
  R_MEM_MIN="$min"
  R_MEM_MAX="$max"
}

build_round() {
  local round="$1" round_dir="$2"
  local core="$round_dir/core.wasm"
  local embedded="$round_dir/embedded.wasm"
  local component="$round_dir/component.wasm"
  local declared="$round_dir/declared.wasm"
  local logs="$round_dir/logs"
  mkdir -p "$logs"

  log "round $round: moon build --target wasm --release --strip --frozen"
  if ! run_moon_build "$round_dir/target" "$round_dir/home" "$logs/moon-build.log"; then
    printf '[g63-harness-build] ERROR: round %s moon build failed\n' "$round" >&2
    tail -n 40 "$logs/moon-build.log" >&2 || true
    exit 1
  fi
  local raw_core="$round_dir/target/wasm/release/build/impl/impl.wasm"
  [ -f "$raw_core" ] || fail "round $round: core wasm missing at $raw_core"
  cp "$raw_core" "$core"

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
  read_core_memory "$logs/core.print"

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
  local wit_exports outer_exports
  wit_exports="$(grep -cE '^[[:space:]]*export ' "$logs/component.wit.txt" || true)"
  [ "$wit_exports" -eq 1 ] || fail "round $round: component WIT has $wit_exports exports (expected 1)"
  grep -Fq "$COMPONENT_EXPORT_LINE" "$logs/component.wit.txt" || \
    fail "round $round: component WIT export surface differs from the frozen step signature"
  outer_exports="$(grep -cE '^  \(export ' "$logs/declared.print" || true)"
  [ "$outer_exports" -eq 1 ] || fail "round $round: declared component has $outer_exports outer exports (expected 1: step)"
  grep -qE '^  \(export .*"step"' "$logs/declared.print" || \
    fail "round $round: declared component outer export is not step"
  grep -Fq '(post-return $cabi_post_step)' "$logs/declared.print" || \
    fail "round $round: component post-return is not wired to cabi_post_step"

  # The declaration must be the exact appended section payload.
  if ! tail -c "$declaration_bytes" "$declared" | cmp -s - <(printf '%s' "$DECLARATION"); then
    fail "round $round: pgagent:component payload does not match the canonical declaration"
  fi

  R_CORE_SHA="$(sha256_file "$core")"
  R_COMPONENT_SHA="$(sha256_file "$component")"
  R_DECLARED_SHA="$(sha256_file "$declared")"
  R_CORE_BYTES="$(file_bytes "$core")"
  R_COMPONENT_BYTES="$(file_bytes "$component")"
  R_DECLARED_BYTES="$declared_bytes"
  R_CORE_EXPORTS="$core_exports"
  R_CORE_IMPORTS="$core_imports"
  R_MEM_PAGES="$R_MEM_MIN/$R_MEM_MAX"
  log "round $round: core $R_CORE_SHA ($R_CORE_BYTES B, memory $R_MEM_PAGES)"
  log "round $round: component $R_COMPONENT_SHA ($R_COMPONENT_BYTES B)"
  log "round $round: declared $R_DECLARED_SHA ($R_DECLARED_BYTES B)"
}

build_round 1 "$WORK_DIR/round-1"
round1=( "$R_CORE_SHA" "$R_COMPONENT_SHA" "$R_DECLARED_SHA" "$R_DECLARED_BYTES" "$R_MEM_PAGES" )
build_round 2 "$WORK_DIR/round-2"
round2=( "$R_CORE_SHA" "$R_COMPONENT_SHA" "$R_DECLARED_SHA" "$R_DECLARED_BYTES" "$R_MEM_PAGES" )

for index in 0 1 2 3 4; do
  [ "${round1[$index]}" = "${round2[$index]}" ] || \
    fail "two-round mismatch at slot $index: ${round1[$index]} != ${round2[$index]}"
done
log "two independent clean builds: core, component, and declared digests match"

# ---------------------------------------------------------------------------
# 5. Publish artifacts + deterministic build metadata (OUT_DIR only).
# ---------------------------------------------------------------------------
core_bytes="$R_CORE_BYTES"
component_bytes="$R_COMPONENT_BYTES"
declared_bytes="$R_DECLARED_BYTES"
core_sha="$R_CORE_SHA"
component_sha="$R_COMPONENT_SHA"
declared_sha="$R_DECLARED_SHA"
core_exports_json="$(printf '%s\n' "$CORE_EXPORTS_EXPECTED" | awk '{printf "["; for (i = 1; i <= NF; i++) printf "%s\"%s\"", (i > 1 ? ", " : ""), $i; printf "]"}')"

source_json=""
add_source() {
  local key="$1" rel="$2"
  local abs="$REPO_ROOT/$rel"
  [ -f "$abs" ] || fail "missing source file: $rel"
  local entry
  entry="{\"file\": \"$rel\", \"bytes\": $(file_bytes "$abs"), \"sha256\": \"$(sha256_file "$abs")\"}"
  if [ -n "$source_json" ]; then
    source_json="$source_json,"$'\n'"    \"$key\": $entry"
  else
    source_json="    \"$key\": $entry"
  fi
}
add_source "guest_impl" "v29/wasm/languages/moonbit/harness/guest/impl/impl.mbt"
add_source "guest_bindings" "v29/wasm/languages/moonbit/harness/guest/impl/bindings.mbt"
add_source "guest_impl_pkg" "v29/wasm/languages/moonbit/harness/guest/impl/moon.pkg"
add_source "guest_module" "v29/wasm/languages/moonbit/harness/guest/moon.mod"
add_source "cabi_template" "v29/wasm/languages/moonbit/harness/guest/gen/cabi/cabi.mbt"
add_source "cabi_template_pkg" "v29/wasm/languages/moonbit/harness/guest/gen/cabi/moon.pkg"
add_source "build_script" "v29/wasm/languages/moonbit/build_harness.sh"
add_source "toolchain_lock" "v29/wasm/languages/moonbit/harness/toolchain.lock"

h5c_json=""
H5C_PRESERVED_FILES=(
  "guest/moon.mod"
  "guest/impl/impl.mbt"
  "guest/impl/bindings.mbt"
  "guest/impl/moon.pkg"
  "guest/gen/cabi/cabi.mbt"
  "guest/gen/cabi/moon.pkg"
  "patches/0001-cabi-allocator.patch"
  "patches/0002-cabi-post-step.patch"
  "build.sh"
  "toolchain.lock"
  "README.md"
  "recheck.sh"
  "wit/expected.wit"
)
for rel in "${H5C_PRESERVED_FILES[@]}"; do
  abs="$H5C_ROOT/$rel"
  [ -f "$abs" ] || fail "missing H5c file: $rel"
  entry="{\"path\": \"v29/wasm/languages/moonbit/$rel\", \"sha256\": \"$(sha256_file "$abs")\"}"
  if [ -n "$h5c_json" ]; then
    h5c_json="$h5c_json,"$'\n'"      $entry"
  else
    h5c_json="      $entry"
  fi
done

tmp_core="$OUT_DIR/.core.wasm.$$"
tmp_component="$OUT_DIR/.component.wasm.$$"
tmp_declared="$OUT_DIR/.declared.wasm.$$"
tmp_build_json="$OUT_DIR/.build.json.$$"

cp "$WORK_DIR/round-1/core.wasm" "$tmp_core"
cp "$WORK_DIR/round-1/component.wasm" "$tmp_component"
cp "$WORK_DIR/round-1/declared.wasm" "$tmp_declared"

cat >"$tmp_build_json" <<EOF
{
  "schema": "v29-g6-moonbit-harness-build-v1",
  "schema_version": 1,
  "task": "G6-3",
  "language": "moonbit",
  "module": "pgagent/g6_harness",
  "mode": "envelope-v1",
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
  "source": {
$source_json
  },
  "patch_markers": {
    "c1_wasm_alloc_header_size_8": true,
    "c1_init_array8_length": true,
    "c2_cabi_post_step_export": true,
    "c2_post_return_reset": true,
    "cabi_template_matches_h5c": true,
    "cabi_package_matches_h5c": true,
    "bindings_matches_h5c": true
  },
  "h5c_raw_preflight": {
    "preserved": true,
    "note": "read-only; the H5c raw preflight guest is not rebuilt or modified by this script",
    "files": [
$h5c_json
    ]
  },
  "toolchain": {
    "moon": {"version": "$lock_moon_version", "commit": "$lock_moon_commit", "sha256": "$moon_sha256"},
    "moonc": {"version": "$lock_moonc_version", "sha256": "$moonc_sha256"},
    "moon_component": "$lock_moon_component",
    "wasm_tools": {"version": "$lock_wasm_tools_version", "sha256": "$wasm_tools_sha256"},
    "wasmtime_probe": {"version": "$lock_probe_wasmtime_version", "sha256": "$lock_probe_wasmtime_sha256", "role": "offline_probe_only", "invoked_by_build": false, "g5_live_engine": "wasmtime 52.0.1"}
  },
  "limits": {"component_bytes": 65536, "memory_bytes": 16777216, "table_elements": 1024, "fuel": 1000000000, "depth": 1, "input_bytes": 1048576, "output_bytes": 1048576},
  "core_memory": {"min_pages": $R_MEM_MIN, "max_pages": "$R_MEM_MAX", "note": "MoonBit emits the core memory without an explicit maximum; the G5 Store limiter enforces the 16 MiB ceiling (same shape as the admitted H5c guest)"},
  "gates": {
    "core_validate": "ok",
    "core_imports": $R_CORE_IMPORTS,
    "core_exports": $core_exports_json,
    "component_validate": "ok",
    "component_targets": "ok",
    "component_imports": 0,
    "component_exports": ["step"],
    "post_return": "cabi_post_step",
    "component_wit_export": "export step: func(input: list<u8>) -> result<list<u8>, string>;",
    "declared_validate": "ok",
    "declared_bytes": $declared_bytes,
    "component_size_limit_ok": true,
    "declaration_section_appended": true,
    "two_round_digest_match": true
  }
}
EOF

python3 - "$tmp_build_json" <<'PY' || fail "build.json is not valid JSON"
import json
import sys

with open(sys.argv[1], "r", encoding="utf-8") as handle:
    document = json.load(handle)
gates = document.get("gates", {})
if gates.get("two_round_digest_match") is not True:
    raise SystemExit("gates.two_round_digest_match is not true")
if document.get("language") != "moonbit":
    raise SystemExit("language is not moonbit")
if gates.get("component_imports") != 0:
    raise SystemExit("component_imports is not 0")
if gates.get("component_exports") != ["step"]:
    raise SystemExit("component_exports is not ['step']")
if gates.get("post_return") != "cabi_post_step":
    raise SystemExit("post_return is not cabi_post_step")
if document.get("artifacts", {}).get("declared", {}).get("bytes") != gates.get("declared_bytes"):
    raise SystemExit("declared byte count disagrees between artifacts and gates")
if document.get("patch_markers", {}).get("c2_cabi_post_step_export") is not True:
    raise SystemExit("cabi_post_step marker is not recorded")
if document.get("h5c_raw_preflight", {}).get("preserved") is not True:
    raise SystemExit("h5c preservation is not recorded")
for candidate in (document.get("artifacts", {}), document.get("source", {})):
    for entry in candidate.values():
        name = entry.get("file") if isinstance(entry, dict) else None
        if isinstance(name, str) and name.startswith("/"):
            raise SystemExit("build.json contains an absolute artifact path")
PY

mv -f "$tmp_core" "$OUT_DIR/core.wasm"
mv -f "$tmp_component" "$OUT_DIR/component.wasm"
mv -f "$tmp_declared" "$OUT_DIR/declared.wasm"
mv -f "$tmp_build_json" "$OUT_DIR/build.json"
chmod 0644 "$OUT_DIR/core.wasm" "$OUT_DIR/component.wasm" "$OUT_DIR/declared.wasm" "$OUT_DIR/build.json"

# ---------------------------------------------------------------------------
# 6. Summary.
# ---------------------------------------------------------------------------
printf '\n'
echo "core_sha256=$core_sha"
echo "core_bytes=$core_bytes"
echo "core_exports=$CORE_EXPORTS_EXPECTED"
echo "core_imports=$R_CORE_IMPORTS"
echo "core_memory_pages=$R_MEM_PAGES"
echo "component_sha256=$component_sha"
echo "component_bytes=$component_bytes"
echo "component_sha256_round1=$component_sha"
echo "component_sha256_round2=$component_sha"
echo "declared_sha256=$declared_sha"
echo "declared_bytes=$declared_bytes"
echo "declaration_sha256=$declaration_sha256"
echo "declaration_bytes=$declaration_bytes"
echo "component_exports=step"
echo "component_imports=0"
echo "component_post_return=cabi_post_step"
echo "component_size_limit=$COMPONENT_LIMIT"
echo "component_targets=ok"
echo "patch_markers=ok"
echo "abi_template_parity=ok"
echo "h5c_raw_preflight=preserved"
echo "two_round_digest_match=true"
echo "moon_version=$lock_moon_version"
echo "moon_sha256=$moon_sha256"
echo "moonc_version=$lock_moonc_version"
echo "moonc_sha256=$moonc_sha256"
echo "wasm_tools_version=$lock_wasm_tools_version"
echo "wasm_tools_sha256=$wasm_tools_sha256"
echo "wit_sha256=$wit_sha256"
echo "output_dir=$OUT_DIR"
log "BUILD OK"
