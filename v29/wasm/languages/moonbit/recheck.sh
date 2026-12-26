#!/usr/bin/env bash
# v29 H5c C4 — MoonBit recheck (M4b same-instance, M5 vectors, M7 real G5).
#
# Fail-closed: every step must pass, otherwise this script exits non-zero and
# prints "MoonBit recheck failed; remove it from S1 until fixed."
#
# Usage:
#   v29/wasm/languages/moonbit/recheck.sh
#   COMPONENT=<path> RUN_ID=<id> OUT_DIR=<dir> v29/wasm/languages/moonbit/recheck.sh
#
# Environment:
#   COMPONENT   component exercised by steps 1-2
#               (default: v29/.scratch/h5c-moonbit/build/component.wasm, i.e. build.sh output)
#   RUN_ID      run identifier, [A-Za-z0-9._-]{1,64}
#               (default: recheck-<UTC timestamp>)
#   OUT_DIR     evidence root (default: v29/.scratch/h5c-moonbit/recheck);
#               results land in $OUT_DIR/$RUN_ID, which must not exist yet
#   GOLDEN      shared golden corpus
#               (default: v29/.scratch/h5-moonbit/runs/t4-abi/e-corpus/golden.json)
#   HOST_DIR    repeat/vectors host crate (default: v29/.scratch/h5b-moonbit/runs/t3/host)
#   STEPS       diagnostic only: comma-separated subset of repeat,vectors,g5.
#               Defaults to the full "repeat,vectors,g5"; a subset run exits 3
#               (partial) and is explicitly NOT a GO signal.
#
# Steps:
#   1. same Store/Instance, 20 x 1 MiB: requires 20/20 calls and a flat memory curve;
#   2. wasmtime 44 shared golden: requires 16/16 cases and 20/20 runs;
#   3. real G5 through the H5b runner (disposable PostgreSQL): requires verdict=GO.
#
# Notes:
#   * Steps 1-2 exercise COMPONENT. Step 3 takes no component argument: the runner
#     rebuilds from v29/.scratch/h5b-moonbit/guest (the lane guest this template was
#     seeded from) and runs the real G5 trust chain. A GO therefore covers that
#     guest plus its own rebuild, not an arbitrary COMPONENT; if the language
#     template has drifted from the lane guest, step 3 prints a warning.
#   * The runner writes its own evidence to v29/.scratch/h5b-moonbit/runs/$RUN_ID
#     and refuses to overwrite it; this script copies its summary.json to
#     $OUT_DIR/$RUN_ID/g5-summary.json.
#   * The vectors host still pins the pre-fix T2 digest, so a corrected component
#     makes it exit 1 with result=M5_NO_GO even when all cases pass. Step 2
#     therefore judges the emitted JSON (16/16 cases, 20/20 runs, zero imports,
#     only `step` exported) and accepts M5_NO_GO only when the stale digest pin is
#     provably the sole cause.
#   * No production file is modified, no provider is contacted, no commit is made.
#
# Exit codes: 0 = GO (all three steps), 1 = a step failed, 2 = usage/prerequisite
#             error, 3 = selected subset passed (partial, diagnostic only).

set -uo pipefail

umask 077

readonly FAILURE_MESSAGE="MoonBit recheck failed; remove it from S1 until fixed."

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
if ! REPO_ROOT="$(git -C "$SCRIPT_DIR" rev-parse --show-toplevel 2>/dev/null)"; then
  REPO_ROOT="$(cd "$SCRIPT_DIR/../../../.." && pwd)"
fi
readonly REPO_ROOT

COMPONENT="${COMPONENT:-v29/.scratch/h5c-moonbit/build/component.wasm}"
RUN_ID="${RUN_ID:-recheck-$(date -u +%Y%m%dT%H%M%SZ)}"
OUT_DIR="${OUT_DIR:-v29/.scratch/h5c-moonbit/recheck}"
GOLDEN="${GOLDEN:-v29/.scratch/h5-moonbit/runs/t4-abi/e-corpus/golden.json}"
HOST_DIR="${HOST_DIR:-v29/.scratch/h5b-moonbit/runs/t3/host}"
STEPS="${STEPS:-repeat,vectors,g5}"

readonly LANE="v29/.scratch/h5b-moonbit"
readonly RUNNER="$LANE/runner/run.py"
readonly CALLS=20
readonly INPUT_BYTES=1048576
readonly EXPECTED_CASES=16

LOG_FILE=""
STEP_REPEAT="skipped"
STEP_VECTORS="skipped"
STEP_G5="skipped"

log() {
  printf '%s\n' "$*"
  if [ -n "$LOG_FILE" ]; then
    printf '%s\n' "$*" >>"$LOG_FILE"
  fi
}

fail() {
  log ""
  log "FAIL: $*"
  log "$FAILURE_MESSAGE"
  log "MoonBit 需再次移出 S1，直到 recheck 全绿。"
  log "evidence=$RUN_DIR"
  exit 1
}

usage_error() {
  printf 'recheck.sh: %s\n' "$*" >&2
  printf 'usage: [COMPONENT=...] [RUN_ID=...] [OUT_DIR=...] [STEPS=repeat,vectors,g5] %s\n' \
    "$SCRIPT_DIR/recheck.sh" >&2
  exit 2
}

# Resolve a path against the repository root; absolute paths pass through.
resolve() {
  case "$1" in
    /*) printf '%s' "$1" ;;
    *) printf '%s/%s' "$REPO_ROOT" "$1" ;;
  esac
}

require_file() {
  [ -f "$2" ] || usage_error "$1 not found: $2"
  [ -s "$2" ] || usage_error "$1 is empty: $2"
}

require_tool() {
  command -v "$1" >/dev/null 2>&1 || usage_error "required tool not found on PATH: $1"
}

sha256_of() {
  python3 -c 'import hashlib,sys; print(hashlib.sha256(open(sys.argv[1], "rb").read()).hexdigest())' "$1"
}

step_enabled() {
  case ",$STEPS," in
    *",$1,"*) return 0 ;;
    *) return 1 ;;
  esac
}

# ---------------------------------------------------------------------------
# Prerequisites
# ---------------------------------------------------------------------------

cd "$REPO_ROOT" || usage_error "cannot cd to $REPO_ROOT"
require_tool python3
require_tool cargo
require_tool uv

[ -n "$STEPS" ] || usage_error "STEPS is empty"

case "$RUN_ID" in
  ""|*[!A-Za-z0-9._-]*) usage_error "RUN_ID must match [A-Za-z0-9._-]{1,64}: $RUN_ID" ;;
esac
[ "${#RUN_ID}" -le 64 ] || usage_error "RUN_ID longer than 64 characters: $RUN_ID"

for step in $(printf '%s' "$STEPS" | tr ',' ' '); do
  case "$step" in
    repeat|vectors|g5) ;;
    *) usage_error "unknown step in STEPS: $step" ;;
  esac
done

COMPONENT_ABS="$(resolve "$COMPONENT")"
GOLDEN_ABS="$(resolve "$GOLDEN")"
HOST_DIR_ABS="$(resolve "$HOST_DIR")"
OUT_DIR_ABS="$(resolve "$OUT_DIR")"
RUN_DIR="$OUT_DIR_ABS/$RUN_ID"
G5_RUN_DIR="$REPO_ROOT/$LANE/runs/$RUN_ID"
RUNNER_ABS="$REPO_ROOT/$RUNNER"

if step_enabled repeat || step_enabled vectors; then
  if [ ! -s "$COMPONENT_ABS" ]; then
    usage_error "COMPONENT not found or empty: $COMPONENT_ABS
  run v29/wasm/languages/moonbit/build.sh first, or pass COMPONENT=<path>"
  fi
fi
if step_enabled vectors; then
  require_file GOLDEN "$GOLDEN_ABS"
fi
if step_enabled repeat || step_enabled vectors; then
  [ -d "$HOST_DIR_ABS" ] || usage_error "HOST_DIR not found: $HOST_DIR_ABS"
fi
if step_enabled g5; then
  require_file "G5 runner" "$RUNNER_ABS"
  [ -d "$REPO_ROOT/$LANE/guest" ] || usage_error "G5 guest not found: $LANE/guest"
fi

if [ -e "$RUN_DIR" ]; then
  usage_error "refusing to overwrite existing evidence directory: $RUN_DIR"
fi
if step_enabled g5 && [ -e "$G5_RUN_DIR" ]; then
  usage_error "refusing to overwrite existing G5 run directory: $G5_RUN_DIR"
fi

mkdir -p "$OUT_DIR_ABS" || usage_error "cannot create OUT_DIR: $OUT_DIR_ABS"
mkdir "$RUN_DIR" || usage_error "cannot create run directory: $RUN_DIR"
chmod 700 "$RUN_DIR"
LOG_FILE="$RUN_DIR/recheck.log"

COMPONENT_SHA256=""
COMPONENT_BYTES=""
if [ -f "$COMPONENT_ABS" ]; then
  COMPONENT_SHA256="$(sha256_of "$COMPONENT_ABS")"
  COMPONENT_BYTES="$(wc -c <"$COMPONENT_ABS" | tr -d ' ')"
fi

log "== v29 H5c MoonBit recheck =="
log "repo=$REPO_ROOT"
log "run_id=$RUN_ID"
log "steps=$STEPS"
log "out_dir=$RUN_DIR"
log "component=$COMPONENT_ABS"
if [ -n "$COMPONENT_SHA256" ]; then
  log "component_sha256=$COMPONENT_SHA256 bytes=$COMPONENT_BYTES"
fi
log "golden=$GOLDEN_ABS"
log "started_at=$(date -u +%Y-%m-%dT%H:%M:%SZ)"

# ---------------------------------------------------------------------------
# Host binaries (built offline into HOST_DIR/target when missing)
# ---------------------------------------------------------------------------

ensure_host_bin() {
  local name="$1" bin="$HOST_DIR_ABS/target/release/$1"
  if [ -x "$bin" ]; then
    printf '%s' "$bin"
    return 0
  fi
  log "host binary missing: $bin" >&2
  log "building offline: cargo build --release --offline --bin $name" >&2
  if ! ( cd "$HOST_DIR_ABS" && CARGO_NET_OFFLINE=true cargo build --release --offline --bin "$name" ) \
      >>"$RUN_DIR/host-build.log" 2>&1; then
    log "host build failed; see $RUN_DIR/host-build.log" >&2
    return 1
  fi
  if [ ! -x "$bin" ]; then
    log "host build reported success but $bin is not executable" >&2
    return 1
  fi
  printf '%s' "$bin"
}

# ---------------------------------------------------------------------------
# Step 1 — same Store/Instance, 20 x 1 MiB
# ---------------------------------------------------------------------------

run_repeat() {
  local binary host_rc=0
  binary="$(ensure_host_bin repeat)" || fail "step 1 (repeat): cannot build the repeat host"
  [ -n "$binary" ] || fail "step 1 (repeat): empty host binary path"

  log ""
  log "-- step 1: same Store/Instance, ${CALLS} x ${INPUT_BYTES} B --"
  log "repeat=$binary"

  "$binary" "$COMPONENT_ABS" "$RUN_DIR/repeat.json" "$CALLS" "$INPUT_BYTES" 2>&1 \
    | tee "$RUN_DIR/repeat.log" || host_rc=$?
  log "repeat host exit=$host_rc"

  [ -f "$RUN_DIR/repeat.json" ] || fail "step 1 (repeat): no repeat.json produced (host exit=$host_rc)"

  if ! python3 - "$RUN_DIR/repeat.json" "$CALLS" "$INPUT_BYTES" \
      <<'PY' 2>&1 | tee "$RUN_DIR/repeat.check.log"
import json
import sys

path, calls, input_bytes = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
document = json.load(open(path, encoding="utf-8"))
series = document.get("memory_series_bytes") or []
problems = []

if document.get("scheduled_calls") != calls:
    problems.append(f"scheduled_calls={document.get('scheduled_calls')} (expected {calls})")
if document.get("attempted_calls") != calls:
    problems.append(f"attempted_calls={document.get('attempted_calls')} (expected {calls})")
if document.get("successful_calls") != calls:
    problems.append(f"successful_calls={document.get('successful_calls')} (expected {calls})")
if document.get("all_scheduled_pass") is not True:
    problems.append(f"all_scheduled_pass={document.get('all_scheduled_pass')}")
if document.get("instantiation_count") != 1 or document.get("same_store_instance") is not True:
    problems.append("not a single Store/Instance run")
if document.get("first_failure_call") is not None:
    problems.append(f"first_failure_call={document.get('first_failure_call')}")
if document.get("limiter_denied_seen") is not False:
    problems.append("limiter denied a grow (memory pressure, not a clean run)")
if document.get("input_len") != input_bytes:
    problems.append(f"input_len={document.get('input_len')} (expected {input_bytes})")
if len(series) != calls:
    problems.append(f"memory samples={len(series)} (expected {calls})")
elif len(set(series)) != 1:
    problems.append(f"memory not flat: {series}")

print(
    "repeat: "
    f"{document.get('successful_calls')}/{document.get('scheduled_calls')} calls, "
    f"memory={series[0] if series else 'n/a'} B (flat={len(set(series)) == 1 if series else False}), "
    f"limiter_denied={document.get('limiter_denied_seen')}, "
    f"instantiation_count={document.get('instantiation_count')}"
)
for problem in problems:
    print(f"repeat: {problem}")
sys.exit(1 if problems else 0)
PY
  then
    fail "step 1 (repeat): 20/20 same-instance 1 MiB calls with a flat memory curve are required"
  fi

  STEP_REPEAT="pass"
  log "step 1: PASS"
}

# ---------------------------------------------------------------------------
# Step 2 — wasmtime 44 shared golden vectors, 16/16 cases
# ---------------------------------------------------------------------------

run_vectors() {
  local binary host_rc=0
  binary="$(ensure_host_bin h5-t3-host)" || fail "step 2 (vectors): cannot build the vectors host"
  [ -n "$binary" ] || fail "step 2 (vectors): empty host binary path"

  log ""
  log "-- step 2: wasmtime 44 shared golden, ${EXPECTED_CASES} cases --"
  log "vectors=$binary"

  # The host exits 1 when its own `result` is M5_NO_GO, which the stale T2
  # digest pin guarantees for a corrected component; judge the JSON below.
  "$binary" vectors --component "$COMPONENT_ABS" --golden "$GOLDEN_ABS" \
    --output "$RUN_DIR/vectors.json" 2>&1 | tee "$RUN_DIR/vectors.log" || host_rc=$?
  log "vectors host exit=$host_rc"

  [ -f "$RUN_DIR/vectors.json" ] || fail "step 2 (vectors): no vectors.json produced (host exit=$host_rc)"

  if ! python3 - "$RUN_DIR/vectors.json" "$EXPECTED_CASES" \
      <<'PY' 2>&1 | tee "$RUN_DIR/vectors.check.log"
import json
import sys

path, expected_cases = sys.argv[1], int(sys.argv[2])
document = json.load(open(path, encoding="utf-8"))
summary = document.get("summary") or {}
component = document.get("component") or {}
cases_passed = summary.get("cases_passed")
cases_total = summary.get("cases_total")
runs_passed = summary.get("runs_passed")
runs_total = summary.get("runs_total")
result = document.get("result")
stale_note = ""
problems = []

if document.get("phase"):
    problems.append(f"phase={document.get('phase')} error={document.get('error')}")
if cases_total != expected_cases:
    problems.append(f"cases_total={cases_total} (expected {expected_cases})")
if cases_passed != expected_cases:
    problems.append(f"cases_passed={cases_passed}/{cases_total} (expected {expected_cases}/{expected_cases})")
if runs_total is not None and runs_passed != runs_total:
    problems.append(f"runs_passed={runs_passed}/{runs_total}")
if component.get("size_within_ceiling") is not True:
    problems.append(f"component size {component.get('size_bytes')} B exceeds the 65,536 B ceiling")
if component.get("outer_imports") != []:
    problems.append(f"outer_imports={component.get('outer_imports')}")
if component.get("outer_exports") != [{"kind": "func", "name": "step"}]:
    problems.append(f"outer_exports={component.get('outer_exports')} (expected only step)")

# The vectors host still pins the pre-fix T2 digest (13034ca2...). A corrected
# component necessarily fails that single assertion, so M5_NO_GO is accepted
# only when the stale pin is provably the only cause and every case passed.
if result == "M5_PASS":
    pass
elif result == "M5_NO_GO" and component.get("digest_matches_t2") is False:
    stale_note = (
        " stale T2 digest pin: expected "
        f"{component.get('expected_t2_sha256')}, got {component.get('sha256')}"
    )
else:
    problems.append(f"result={result}")

print(
    "vectors: "
    f"cases={cases_passed}/{cases_total} runs={runs_passed}/{runs_total} "
    f"result={result} max_memory={summary.get('max_memory_allowed_bytes')}"
    + stale_note
)
for problem in problems:
    print(f"vectors: {problem}")
sys.exit(1 if problems else 0)
PY
  then
    fail "step 2 (vectors): 16/16 shared golden cases are required"
  fi

  STEP_VECTORS="pass"
  log "step 2: PASS"
}

# ---------------------------------------------------------------------------
# Step 3 — real G5 (admission -> approval -> build/attestation -> CAS ->
#           execute_step -> receipt) through the H5b runner
# ---------------------------------------------------------------------------

run_g5() {
  local host_rc=0 template_guest="$REPO_ROOT/v29/wasm/languages/moonbit/guest"
  log ""
  log "-- step 3: real G5 (disposable PostgreSQL) --"
  log "runner=$RUNNER"

  # Non-fatal: the G5 runner always rebuilds the lane guest, so template drift
  # would make a GO describe different sources than COMPONENT exercises.
  if [ -d "$template_guest" ] \
      && ! diff -r -x '_build' -x '.moon-lock' "$template_guest" "$REPO_ROOT/$LANE/guest" >/dev/null 2>&1; then
    log "WARN: language template guest differs from the lane guest; step 3 rebuilds the lane guest only"
  fi

  uv run --frozen --project . python "$RUNNER" --run-id "$RUN_ID" 2>&1 \
    | tee "$RUN_DIR/g5.log" || host_rc=$?
  log "g5 runner exit=$host_rc"

  [ -f "$G5_RUN_DIR/summary.json" ] || fail "step 3 (G5): no summary.json at $G5_RUN_DIR/summary.json (exit=$host_rc)"
  cp "$G5_RUN_DIR/summary.json" "$RUN_DIR/g5-summary.json"

  if ! python3 - "$RUN_DIR/g5-summary.json" \
      <<'PY' 2>&1 | tee "$RUN_DIR/g5.check.log"
import json
import sys

document = json.load(open(sys.argv[1], encoding="utf-8"))
verdict = document.get("verdict")
failures = document.get("failures") or []
checks = document.get("checks") or []
problems = []
if verdict != "GO":
    problems.append(f"verdict={verdict} (expected GO)")
if failures:
    problems.append(f"failures={len(failures)}: {failures[:3]}")
if not checks:
    problems.append("no checks recorded")

print(
    f"g5: verdict={verdict} checks={len(checks)} failures={len(failures)} "
    f"run_id={document.get('run_id')} head={(document.get('baseline') or {}).get('head')}"
)
for problem in problems:
    print(f"g5: {problem}")
sys.exit(1 if problems else 0)
PY
  then
    fail "step 3 (G5): verdict=GO with zero failures is required"
  fi

  STEP_G5="pass"
  log "step 3: PASS"
}

# ---------------------------------------------------------------------------
# Run
# ---------------------------------------------------------------------------

if step_enabled repeat; then run_repeat; fi
if step_enabled vectors; then run_vectors; fi
if step_enabled g5; then run_g5; fi

FINISHED_AT="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
COMPLETE=false
if [ "$STEP_REPEAT" = "pass" ] && [ "$STEP_VECTORS" = "pass" ] && [ "$STEP_G5" = "pass" ]; then
  COMPLETE=true
fi

python3 - "$RUN_DIR/recheck.json" "$RUN_ID" "$STEPS" "$COMPONENT_ABS" \
  "$COMPONENT_SHA256" "$COMPONENT_BYTES" "$STEP_REPEAT" "$STEP_VECTORS" "$STEP_G5" \
  "$FINISHED_AT" "$COMPLETE" "$REPO_ROOT" <<'PY'
import json
import sys

(path, run_id, steps, component, component_sha256, component_bytes,
 repeat, vectors, g5, finished_at, complete, repo_root) = sys.argv[1:13]

skipped = "skipped" in (repeat, vectors, g5)
document = {
    "schema": "v29-h5c-moonbit-recheck-v1",
    "plan": "docs/plans/v29-h5c-moonbit-landing-plan-2026-12-27.md",
    "condition": "C4",
    "run_id": run_id,
    "repo_root": repo_root,
    "steps_requested": [step for step in steps.split(",") if step],
    "complete": complete == "true",
    "verdict": "GO" if complete == "true" else ("PARTIAL" if skipped else "NO-GO"),
    "finished_at": finished_at,
    "component": {
        "path": component,
        "sha256": component_sha256 or None,
        "size_bytes": int(component_bytes) if component_bytes else None,
    },
    "steps": {
        "repeat_same_instance_20x1mib": {
            "status": repeat,
            "evidence": "repeat.json",
            "requires": "20/20 calls, single instantiation, flat memory, limiter never denied",
        },
        "wasmtime44_golden_vectors": {
            "status": vectors,
            "evidence": "vectors.json",
            "requires": "16/16 cases, 20/20 runs, zero imports, only step exported; M5_NO_GO accepted only for the stale T2 digest pin",
        },
        "real_g5": {
            "status": g5,
            "evidence": "g5-summary.json",
            "requires": "verdict=GO, zero failures; guest rebuilt from the lane template",
        },
    },
    "failure_message": None if complete == "true" else "MoonBit recheck failed; remove it from S1 until fixed.",
}

with open(path, "w", encoding="utf-8") as handle:
    json.dump(document, handle, indent=2, sort_keys=True)
    handle.write("\n")
print(document["verdict"])
PY

if [ "$COMPLETE" != "true" ]; then
  log ""
  log "PARTIAL: only '${STEPS}' ran; this is a diagnostic run, not a GO signal."
  log "evidence=$RUN_DIR"
  exit 3
fi

log ""
log "verdict=GO (repeat + vectors + G5)"
log "evidence=$RUN_DIR"
log "finished_at=$FINISHED_AT"
exit 0
