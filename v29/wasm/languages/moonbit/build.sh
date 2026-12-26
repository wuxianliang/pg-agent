#!/usr/bin/env bash
# V29 H5c MoonBit S1 build — fail-closed.
#
# Offline MoonBit build of guest/ with the two H5b canonical ABI fixes:
#   0001-cabi-allocator.patch  (wasm_alloc size+8 and init_array8 length)
#   0002-cabi-post-step.patch  (cabi_post_step post-return export)
#
# Gates:
#   * pinned toolchain (toolchain.lock versions + binary SHA-256)
#   * patch markers present in guest/gen/cabi/cabi.mbt and guest/impl/impl.mbt
#   * moon build --target wasm --release --strip --frozen --target-dir <tmp>
#   * core: zero imports; exact exports memory/step/cabi_realloc/cabi_post_step
#   * component: embed/new/validate/component wit/component targets; <= 64 KiB;
#     only export step; zero imports; post-return wired to cabi_post_step
#   * two independent clean target-dir builds with equal core/component SHA-256
#   * artifacts written only after every gate passes
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../../../.." && pwd)"
GUEST_DIR="$SCRIPT_DIR/guest"
WIT="$SCRIPT_DIR/wit/expected.wit"
LOCK_FILE="$SCRIPT_DIR/toolchain.lock"
G5_WIT="$REPO_ROOT/v29/wasm/pgagent_wasm/contracts/pgagent-fiber-core-1.0.0-fiber/expected.wit"

MOON_HOME="${MOON_HOME:-$REPO_ROOT/v29/.scratch/h5-moonbit/toolchain/moon-home}"
OUT_DIR="${OUT_DIR:-$REPO_ROOT/v29/.scratch/h5c-moonbit/build}"
case "$OUT_DIR" in
  /*) ;;
  *) OUT_DIR="$REPO_ROOT/$OUT_DIR" ;;
esac

MOON_BIN="$MOON_HOME/bin/moon"
MOONC_BIN="$MOON_HOME/bin/moonc"
COMPONENT_LIMIT=65536
CORE_EXPORTS_EXPECTED="cabi_post_step cabi_realloc memory step"

log() { printf '[moonbit-build] %s\n' "$*"; }
fail() { printf '[moonbit-build] ERROR: %s\n' "$*" >&2; exit 1; }

lock_get() {
  local key="$1"
  sed -n "s/^[[:space:]]*${key}[[:space:]]*=[[:space:]]*\"\\([^\"]*\\)\".*/\\1/p" "$LOCK_FILE" | head -n 1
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

run_tool() {
  local label="$1" log_file="$2"
  shift 2
  if ! "$@" >"$log_file" 2>&1; then
    printf '[moonbit-build] ERROR: %s failed\n' "$label" >&2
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
# 1. Toolchain pin (toolchain.lock) and offline prerequisites.
# ---------------------------------------------------------------------------
[ -f "$LOCK_FILE" ] || fail "missing toolchain.lock: $LOCK_FILE"
[ -f "$WIT" ] || fail "missing WIT: $WIT"
[ -d "$GUEST_DIR" ] || fail "missing guest template: $GUEST_DIR"
[ -x "$MOON_BIN" ] || fail "moon binary not executable: $MOON_BIN"
[ -x "$MOONC_BIN" ] || fail "moonc binary not executable: $MOONC_BIN"
command -v wasm-tools >/dev/null 2>&1 || fail "wasm-tools not found in PATH"

lock_moon_version="$(lock_get moon_version)"
lock_moon_commit="$(lock_get moon_commit)"
lock_moon_sha256="$(lock_get moon_sha256)"
lock_moonc_version="$(lock_get moonc_version)"
lock_moonc_sha256="$(lock_get moonc_sha256)"
lock_wasm_tools_version="$(lock_get wasm_tools_version)"
lock_wasm_tools_sha256="$(lock_get wasm_tools_sha256)"
lock_wasmtime_version="$(lock_get wasmtime_version)"
lock_moon_component="$(lock_get moon_component)"

[ -n "$lock_moon_version" ] || fail "toolchain.lock missing moon_version"
[ -n "$lock_moon_commit" ] || fail "toolchain.lock missing moon_commit"
[ -n "$lock_moon_sha256" ] || fail "toolchain.lock missing moon_sha256"
[ -n "$lock_moonc_version" ] || fail "toolchain.lock missing moonc_version"
[ -n "$lock_moonc_sha256" ] || fail "toolchain.lock missing moonc_sha256"
[ -n "$lock_wasm_tools_version" ] || fail "toolchain.lock missing wasm_tools_version"
[ -n "$lock_wasm_tools_sha256" ] || fail "toolchain.lock missing wasm_tools_sha256"
[ -n "$lock_wasmtime_version" ] || fail "toolchain.lock missing wasmtime_version"
[ -n "$lock_moon_component" ] || fail "toolchain.lock missing moon_component"

actual_moon_sha256="$(sha256_file "$MOON_BIN")"
[ "$actual_moon_sha256" = "$lock_moon_sha256" ] || \
  fail "moon SHA-256 mismatch: expected $lock_moon_sha256, got $actual_moon_sha256; update toolchain.lock and rerun M4b/M5/M7"
actual_moonc_sha256="$(sha256_file "$MOONC_BIN")"
[ "$actual_moonc_sha256" = "$lock_moonc_sha256" ] || \
  fail "moonc SHA-256 mismatch: expected $lock_moonc_sha256, got $actual_moonc_sha256; update toolchain.lock and rerun M4b/M5/M7"

moon_version_out="$("$MOON_BIN" version 2>&1 || true)"
case "$moon_version_out" in
  *"$lock_moon_version"*"$lock_moon_commit"*) ;;
  *) fail "moon version mismatch: expected $lock_moon_version ($lock_moon_commit), got: $moon_version_out" ;;
esac
moonc_version_out="$("$MOONC_BIN" -v 2>&1 || true)"
case "$moonc_version_out" in
  *"$lock_moonc_version"*) ;;
  *) fail "moonc version mismatch: expected $lock_moonc_version, got: $moonc_version_out" ;;
esac
wasm_tools_path="$(command -v wasm-tools)"
wasm_tools_version_out="$(wasm-tools --version 2>&1 || true)"
case "$wasm_tools_version_out" in
  *"$lock_wasm_tools_version"*) ;;
  *) fail "wasm-tools version mismatch: expected $lock_wasm_tools_version, got: $wasm_tools_version_out" ;;
esac
actual_wasm_tools_sha256="$(sha256_file "$wasm_tools_path")"
[ "$actual_wasm_tools_sha256" = "$lock_wasm_tools_sha256" ] || \
  fail "wasm-tools SHA-256 mismatch: expected $lock_wasm_tools_sha256, got $actual_wasm_tools_sha256"

log "toolchain: moon $lock_moon_version ($lock_moon_commit), moonc $lock_moonc_version, wasm-tools $lock_wasm_tools_version"
log "moon_component source: $lock_moon_component; wasmtime pin (H5b host, not invoked here): $lock_wasmtime_version"
log "MOON_HOME=$MOON_HOME"
log "OUT_DIR=$OUT_DIR"

# ---------------------------------------------------------------------------
# 2. Patch markers (C1 allocator, C2 post-return). Missing any marker fails.
# ---------------------------------------------------------------------------
CABI_MBT="$GUEST_DIR/gen/cabi/cabi.mbt"
IMPL_MBT="$GUEST_DIR/impl/impl.mbt"
[ -f "$CABI_MBT" ] || fail "missing guest/gen/cabi/cabi.mbt"
[ -f "$IMPL_MBT" ] || fail "missing guest/impl/impl.mbt"

check_marker "$CABI_MBT" 'i32.const 8 i32.add call $moonbit.gc.malloc' 'C1 wasm_alloc header size 8'
check_marker "$CABI_MBT" 'local.get 0 call $moonbit.init_array8' 'C1 init_array8 length'
check_marker "$IMPL_MBT" 'cabi_post_step' 'C2 cabi_post_step export'
check_marker "$IMPL_MBT" '#export_name("cabi_post_step")' 'C2 cabi_post_step export name'
check_marker "$IMPL_MBT" '@cabi.cabi_reset()' 'C2 post-return buffer reset'

if [ -f "$G5_WIT" ]; then
  if ! cmp -s "$WIT" "$G5_WIT"; then
    fail "wit/expected.wit drifted from G5 contract expected.wit"
  fi
else
  log "warning: G5 expected.wit not found at $G5_WIT; skipping copy comparison"
fi
log "patch markers: OK (C1 allocator x2, C2 cabi_post_step x3)"

# ---------------------------------------------------------------------------
# 3. Build helpers.
# ---------------------------------------------------------------------------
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

build_round() {
  local round="$1" round_dir="$2"
  local target_dir="$round_dir/target"
  local home_dir="$round_dir/home"
  local core_print="$round_dir/core.print"
  local component_print="$round_dir/component.print"
  local component_wit="$round_dir/component.wit.txt"
  local core="$round_dir/core.wasm"
  local embedded="$round_dir/embedded.wasm"
  local component="$round_dir/component.wasm"
  mkdir -p "$round_dir"

  log "round $round: moon build (clean target-dir $target_dir)"
  if ! run_moon_build "$target_dir" "$home_dir" "$round_dir/moon-build.log"; then
    printf '[moonbit-build] ERROR: round %s moon build failed\n' "$round" >&2
    tail -n 40 "$round_dir/moon-build.log" >&2 || true
    exit 1
  fi
  local raw_core="$target_dir/wasm/release/build/impl/impl.wasm"
  [ -f "$raw_core" ] || fail "round $round: core wasm missing at $raw_core"
  cp "$raw_core" "$core"

  run_tool "round $round core validate" "$round_dir/core-validate.log" \
    wasm-tools validate "$core"
  run_tool "round $round core print" "$core_print" \
    wasm-tools print "$core"

  local core_imports core_exports
  core_imports="$(grep -cE '^  \(import[[:space:]]' "$core_print" || true)"
  [ "$core_imports" -eq 0 ] || fail "round $round: core has $core_imports imports (expected 0)"
  core_exports="$(sed -n 's/^  (export "\([^"]*\)".*/\1/p' "$core_print" | sort | tr '\n' ' ' | sed 's/[[:space:]]*$//')"
  [ "$core_exports" = "$CORE_EXPORTS_EXPECTED" ] || \
    fail "round $round: core exports are [$core_exports], expected [$CORE_EXPORTS_EXPECTED]"

  run_tool "round $round component embed" "$round_dir/component-embed.log" \
    wasm-tools component embed "$WIT" --world fiber "$core" -o "$embedded"
  run_tool "round $round component new" "$round_dir/component-new.log" \
    wasm-tools component new "$embedded" -o "$component"
  run_tool "round $round component validate" "$round_dir/component-validate.log" \
    wasm-tools validate "$component"
  run_tool "round $round component wit" "$component_wit" \
    wasm-tools component wit "$component"
  run_tool "round $round component targets" "$round_dir/component-targets.log" \
    wasm-tools component targets "$WIT" --world fiber "$component"
  run_tool "round $round component print" "$component_print" \
    wasm-tools print "$component"

  local component_size component_imports outer_exports wit_exports
  component_size="$(wc -c < "$component" | tr -d '[:space:]')"
  [ "$component_size" -le "$COMPONENT_LIMIT" ] || \
    fail "round $round: component is $component_size bytes (limit $COMPONENT_LIMIT)"
  if grep -q '(import' "$component_print"; then
    fail "round $round: component print contains an import"
  fi
  component_imports=0
  outer_exports="$(grep -cE '^  \(export ' "$component_print" || true)"
  [ "$outer_exports" -eq 1 ] || fail "round $round: component has $outer_exports outer exports (expected 1: step)"
  grep -qE '^  \(export .*"step"' "$component_print" || \
    fail "round $round: component outer export is not step"
  grep -Fq '(post-return $cabi_post_step)' "$component_print" || \
    fail "round $round: component post-return is not wired to cabi_post_step"
  if grep -q 'import' "$component_wit"; then
    fail "round $round: component wit contains an import"
  fi
  wit_exports="$(grep -cE '^[[:space:]]*export ' "$component_wit" || true)"
  [ "$wit_exports" -eq 1 ] || fail "round $round: component wit has $wit_exports exports (expected 1)"
  grep -Fq 'export step: func(input: list<u8>) -> result<list<u8>, string>;' "$component_wit" || \
    fail "round $round: component wit export surface differs from expected step signature"

  R_CORE_SHA="$(sha256_file "$core")"
  R_COMPONENT_SHA="$(sha256_file "$component")"
  R_CORE_SIZE="$(wc -c < "$core" | tr -d '[:space:]')"
  R_COMPONENT_SIZE="$component_size"
  R_CORE_EXPORTS="$core_exports"
  R_CORE_IMPORTS="$core_imports"
  R_COMPONENT_EXPORTS="step"
  R_COMPONENT_IMPORTS="$component_imports"
  log "round $round: core $R_CORE_SHA ($R_CORE_SIZE B); component $R_COMPONENT_SHA ($R_COMPONENT_SIZE B)"
}

WORK_DIR="$(mktemp -d "${TMPDIR:-/tmp}/moonbit-build.XXXXXX")"
cleanup() {
  if [ "${KEEP_WORK:-0}" = "1" ]; then
    log "keeping work dir: $WORK_DIR"
  else
    rm -rf -- "$WORK_DIR"
  fi
}
trap cleanup EXIT

# ---------------------------------------------------------------------------
# 4. Two independent target-dir builds and digest comparison.
# ---------------------------------------------------------------------------
build_round 1 "$WORK_DIR/round-1"
core_sha_1="$R_CORE_SHA"
component_sha_1="$R_COMPONENT_SHA"
core_size_1="$R_CORE_SIZE"
component_size_1="$R_COMPONENT_SIZE"
core_exports_1="$R_CORE_EXPORTS"
core_imports_1="$R_CORE_IMPORTS"

build_round 2 "$WORK_DIR/round-2"
core_sha_2="$R_CORE_SHA"
component_sha_2="$R_COMPONENT_SHA"
core_size_2="$R_CORE_SIZE"
component_size_2="$R_COMPONENT_SIZE"
core_exports_2="$R_CORE_EXPORTS"
core_imports_2="$R_CORE_IMPORTS"

[ "$core_sha_1" = "$core_sha_2" ] || \
  fail "core SHA-256 differs between rounds: round1=$core_sha_1 round2=$core_sha_2"
[ "$component_sha_1" = "$component_sha_2" ] || \
  fail "component SHA-256 differs between rounds: round1=$component_sha_1 round2=$component_sha_2"
[ "$core_exports_1" = "$core_exports_2" ] || fail "core exports differ between rounds"
[ "$core_imports_1" = "$core_imports_2" ] || fail "core imports differ between rounds"
[ "$component_size_1" = "$component_size_2" ] || fail "component size differs between rounds"
log "two clean builds: core and component SHA-256 match"

# ---------------------------------------------------------------------------
# 5. Publish artifacts only after every gate has passed.
# ---------------------------------------------------------------------------
mkdir -p "$OUT_DIR"
tmp_core="$OUT_DIR/.core.wasm.$$"
tmp_component="$OUT_DIR/.component.wasm.$$"
tmp_manifest="$OUT_DIR/.manifest.txt.$$"
cp "$WORK_DIR/round-1/core.wasm" "$tmp_core"
cp "$WORK_DIR/round-1/component.wasm" "$tmp_component"
cat >"$tmp_manifest" <<EOF
schema=v29-moonbit-build-manifest-v1
moon_version=$lock_moon_version
moon_commit=$lock_moon_commit
moon_sha256=$lock_moon_sha256
moonc_version=$lock_moonc_version
moonc_sha256=$lock_moonc_sha256
wasm_tools_version=$lock_wasm_tools_version
wasm_tools_sha256=$lock_wasm_tools_sha256
wasmtime_pin=$lock_wasmtime_version
moon_component=$lock_moon_component
core_sha256=$core_sha_1
core_size_bytes=$core_size_1
core_exports=$core_exports_1
core_imports=$core_imports_1
component_sha256=$component_sha_1
component_size_bytes=$component_size_1
component_exports=step
component_imports=0
component_size_limit=$COMPONENT_LIMIT
patch_markers=ok
two_round_digest_match=true
EOF
mv -f "$tmp_core" "$OUT_DIR/core.wasm"
mv -f "$tmp_component" "$OUT_DIR/component.wasm"
mv -f "$tmp_manifest" "$OUT_DIR/manifest.txt"

printf '\n'
echo "core_sha256=$core_sha_1"
echo "core_size_bytes=$core_size_1"
echo "core_exports=$core_exports_1"
echo "core_imports=$core_imports_1"
echo "component_sha256=$component_sha_1"
echo "component_size_bytes=$component_size_1"
echo "component_exports=step"
echo "component_imports=0"
echo "component_size_limit=$COMPONENT_LIMIT"
echo "round_1_core_sha256=$core_sha_1"
echo "round_2_core_sha256=$core_sha_2"
echo "round_1_component_sha256=$component_sha_1"
echo "round_2_component_sha256=$component_sha_2"
echo "patch_markers=ok"
echo "two_round_digest_match=true"
echo "output_dir=$OUT_DIR"
log "BUILD OK"
