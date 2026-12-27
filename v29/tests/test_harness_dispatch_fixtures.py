#!/usr/bin/env python3
"""V29 G5H-R1-FIX-02 fixture gate: manifest, digests, build entry, refusals.

This gate is the machine check for the committed cross-language dispatch
fixtures used by R1-18 (``v29/tests/test_harness_dispatch_live.py``).  It never
invokes a compiler, never opens a database and never writes into the fixture
tree, so it can run before (and independently of) the live gate:

* the manifest is the single lane source: 8 lanes, locked ``source_digest`` and
  ``component_digest``, closed expected semantics per lane;
* every ``source_digest`` is recomputed from the committed bytes;
* the locked canonical S1 business output is byte-exact and accepted by the real
  Host business decoder used by the live gate;
* the controlled build entry refuses unknown lanes, unsafe run ids, path
  traversal and writes outside the ignored evidence tree, and never writes into
  ``v29/tests/fixtures/**``;
* no generated binary (``wasm``/``cwasm``/``dylib``/``target``/cargo cache) is
  committed or present in the fixture tree;
* no historical scratch lane asset is referenced by the fixtures or by the live
  gate: the only allowed ``h2a-harness-guests`` line is the pinned G5 *host
  library* staging copy (an environment binary, never a lane component).

Run with::

    uv run --frozen python v29/tests/test_harness_dispatch_fixtures.py

Exit codes: ``0`` PASS, ``1`` FAIL.
"""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path
from typing import Any, Mapping, Sequence

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "v29" / "tests" / "fixtures" / "harness_dispatch"
MANIFEST_PATH = FIXTURES / "manifest.json"
BUILD_PATH = FIXTURES / "build.py"
LIVE_TEST = ROOT / "v29" / "tests" / "test_harness_dispatch_live.py"
CANONICAL_MOONBIT = ROOT / "v29" / "wasm" / "languages" / "moonbit"
CONTRACT_WIT = (
    ROOT / "v29" / "wasm" / "pgagent_wasm" / "contracts" / "pgagent-fiber-core-1.0.0-fiber" / "expected.wit"
)
for path in (str(ROOT), str(ROOT / "v29" / "tests")):
    if path not in sys.path:
        sys.path.insert(0, path)

CASES = 0
FAILURES: list[str] = []

EXPECTED_LANE_SPECS = (
    ("c17-normal", "c17", "normal"),
    ("c17-invalid_response", "c17", "invalid_response"),
    ("c17-trap", "c17", "trap"),
    ("c17-denied", "c17", "denied"),
    ("c17-timeout", "c17", "timeout"),
    ("c17-unknown", "c17", "unknown"),
    ("rust-normal", "rust", "normal"),
    ("moonbit-normal", "moonbit", "normal"),
)
NORMAL_LANES = ("c17-normal", "rust-normal", "moonbit-normal")


class GateFailure(AssertionError):
    pass


def check(condition: bool, detail: str) -> None:
    global CASES
    CASES += 1
    if not condition:
        FAILURES.append(detail)
        print(f"[fail] {detail}")


def section(title: str) -> None:
    print(f"\n== {title} ==")


def load_build() -> Any:
    spec = importlib.util.spec_from_file_location("v29_r1_fix_02_fixture_build_gate", BUILD_PATH)
    if spec is None or spec.loader is None:  # pragma: no cover - defensive
        raise GateFailure("fixture build entry is not importable")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    previous = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        spec.loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = previous
    return module


def load_live() -> Any:
    spec = importlib.util.spec_from_file_location("v29_r1_fix_02_live_gate", LIVE_TEST)
    if spec is None or spec.loader is None:  # pragma: no cover - defensive
        raise GateFailure("live gate is not importable")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    previous = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        spec.loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = previous
    return module


# ---------------------------------------------------------------------------
# 1. manifest schema and closed lane semantics
# ---------------------------------------------------------------------------


def check_manifest(manifest: Mapping[str, Any]) -> None:
    section("manifest schema")
    check(
        manifest.get("schema") == "v29-r1-fix-02-harness-dispatch-fixtures-v1",
        f"manifest schema is {manifest.get('schema')!r}",
    )
    check(manifest.get("todo") == "R1-FIX-02", "manifest todo is R1-FIX-02")
    check(manifest.get("closes") == "R1-18", "manifest closes R1-18")
    check(
        manifest.get("evidence_root") == "v29/.scratch/r1-fix-02",
        f"evidence root is {manifest.get('evidence_root')!r}",
    )
    lanes = manifest.get("lanes")
    check(isinstance(lanes, list) and len(lanes) == 8, f"manifest lane count is {len(lanes or [])}")
    if not isinstance(lanes, list):
        return
    observed = tuple((lane.get("lane_id"), lane.get("language"), lane.get("scenario")) for lane in lanes)
    check(observed == EXPECTED_LANE_SPECS, f"manifest lane set/order drifted: {observed}")
    required = (
        "lane_id",
        "language",
        "scenario",
        "source_paths",
        "source_digest",
        "toolchain",
        "component_digest",
        "expected_execution",
        "expected_effect_status",
        "expected_terminal",
        "expected_duplicate",
    )
    for lane in lanes:
        lane_id = lane.get("lane_id")
        missing = [key for key in required if key not in lane]
        check(not missing, f"{lane_id}: missing manifest keys {missing}")
        check(
            isinstance(lane.get("source_paths"), list) and bool(lane.get("source_paths")),
            f"{lane_id}: source_paths must be a non-empty list",
        )
        digest = lane.get("source_digest")
        check(
            isinstance(digest, str) and len(digest) == 64 and all(ch in "0123456789abcdef" for ch in digest),
            f"{lane_id}: source_digest is not a sha256 hex digest: {digest!r}",
        )
        component = lane.get("component_digest")
        check(
            isinstance(component, str) and len(component) == 64 and all(ch in "0123456789abcdef" for ch in component),
            f"{lane_id}: component_digest is not locked: {component!r}",
        )
        toolchain = lane.get("toolchain")
        check(
            isinstance(toolchain, Mapping) and isinstance(toolchain.get("locked"), Mapping) and bool(toolchain["locked"]),
            f"{lane_id}: toolchain.locked is empty",
        )
        execution = lane.get("expected_execution")
        check(
            isinstance(execution, Mapping) and execution.get("execute_calls") == 1 and execution.get("invoker_calls") == 1,
            f"{lane_id}: expected_execution must allow exactly one execute {execution}",
        )
        check(
            isinstance(execution, Mapping) and execution.get("receipts_delta") in (0, 1),
            f"{lane_id}: receipts_delta must be 0 or 1 {execution}",
        )
        terminal = lane.get("expected_terminal")
        check(isinstance(terminal, Mapping), f"{lane_id}: expected_terminal must be an object")
        duplicate = lane.get("expected_duplicate")
        check(
            isinstance(duplicate, Mapping) and duplicate.get("execute_calls") == 0,
            f"{lane_id}: duplicate must execute zero times {duplicate}",
        )
        check(
            isinstance(lane.get("g5_semantics"), str) and bool(lane.get("g5_semantics")),
            f"{lane_id}: g5_semantics is required",
        )
    ids = [lane["lane_id"] for lane in lanes]
    check(len(set(ids)) == len(ids), f"duplicate lane ids: {ids}")

    by_id = {lane["lane_id"]: lane for lane in lanes}
    normal = [lane_id for lane_id in NORMAL_LANES]
    check(all(by_id[lane_id]["expected_effect_status"] == "succeeded" for lane_id in normal),
          "normal lanes must expect a real succeeded effect")
    check(all(by_id[lane_id]["expected_terminal"]["outcome"] == "succeeded" for lane_id in normal),
          "normal lanes must expect a succeeded terminal outcome")
    check(all(by_id[lane_id]["expected_duplicate"]["decision"] == "replay" for lane_id in normal),
          "normal lanes must replay the duplicate")
    check(all(by_id[lane_id]["expected_duplicate"].get("replayed") is True for lane_id in normal),
          "normal lane duplicates must be marked replayed")
    for lane_id in ("c17-invalid_response", "c17-trap", "c17-denied"):
        lane = by_id[lane_id]
        check(lane["expected_effect_status"] == "failed", f"{lane_id}: failure lane must commit failed")
        check(lane["expected_terminal"]["outcome"] == "failed", f"{lane_id}: failure terminal outcome")
        check(lane["expected_duplicate"]["decision"] == "replay", f"{lane_id}: failure duplicate replays")
    timeout = by_id["c17-timeout"]
    check(timeout["expected_effect_status"] == "claimed", "timeout lane keeps the effect claimed")
    check(timeout["expected_terminal"]["kind"] is None, "timeout lane has no terminal event")
    check(timeout["expected_execution"]["receipts_delta"] == 0, "timeout lane writes no receipt")
    check(timeout["expected_duplicate"]["decision"] == "pending", "timeout duplicate is pending")
    check(timeout["expected_duplicate"]["debt_reason"] == "attempt_pending", "timeout duplicate debt reason")
    unknown = by_id["c17-unknown"]
    check(unknown["expected_effect_status"] == "unknown", "unknown lane commits effect unknown")
    check(unknown["expected_terminal"]["kind"] == "harness.unknown", "unknown lane terminal kind")
    check(unknown["expected_duplicate"]["decision"] == "unknown", "unknown duplicate decision")
    check(unknown["expected_duplicate"]["debt_reason"] == "attempt_unknown", "unknown duplicate debt reason")
    reasons = {by_id[lane_id]["expected_terminal"].get("reason_code") for lane_id in ("c17-invalid_response", "c17-trap", "c17-denied")}
    check(reasons == {"invalid_response", "guest_trap", "guest_denied"}, f"failure lanes must keep distinct reasons: {reasons}")
    check(
        by_id["c17-timeout"]["expected_terminal"].get("sqlstate") == "57014",
        "timeout lane must pin SQLSTATE 57014",
    )


# ---------------------------------------------------------------------------
# 2. source digests and provenance
# ---------------------------------------------------------------------------


def check_sources(manifest: Mapping[str, Any], build: Any) -> None:
    section("source digests")
    report = build.verify_only(manifest)
    for lane in report["lanes"]:
        check(bool(lane["source_digest_match"]), f"{lane['lane_id']}: source digest mismatch ({lane['source_digest']})")
        check(bool(lane["source_files"]), f"{lane['lane_id']}: no source files recorded")
        for relative in lane["source_files"]:
            check(
                "v29/.scratch/" not in relative and not relative.startswith("/"),
                f"{lane['lane_id']}: source path must be committed and repo-relative: {relative}",
            )
            check(
                (ROOT / relative).is_file(),
                f"{lane['lane_id']}: source file missing on disk: {relative}",
            )
    contract = manifest.get("contract_wit")
    check(isinstance(contract, Mapping), "manifest.contract_wit is required")
    if isinstance(contract, Mapping):
        path = ROOT / str(contract.get("path"))
        check(path.is_file(), f"contract WIT missing: {path}")
        check(
            path.is_file() and build.sha256_file(path) == contract.get("sha256"),
            "contract WIT digest drifted from the manifest lock",
        )
    # MoonBit lane provenance: canonical H5c tree + fixture override + H5b markers.
    moonbit = next(lane for lane in manifest["lanes"] if lane["lane_id"] == "moonbit-normal")
    sources = set(moonbit["source_paths"])
    for required in (
        "v29/wasm/languages/moonbit/toolchain.lock",
        "v29/wasm/languages/moonbit/patches/0001-cabi-allocator.patch",
        "v29/wasm/languages/moonbit/patches/0002-cabi-post-step.patch",
        "v29/wasm/languages/moonbit/guest/gen/cabi/cabi.mbt",
        "v29/wasm/languages/moonbit/guest/impl/impl.mbt",
        "v29/tests/fixtures/harness_dispatch/moonbit/impl.mbt",
    ):
        check(required in sources, f"moonbit lane source set is missing {required}")
    cabi = (CANONICAL_MOONBIT / "guest" / "gen" / "cabi" / "cabi.mbt").read_text(encoding="utf-8")
    impl = (CANONICAL_MOONBIT / "guest" / "impl" / "impl.mbt").read_text(encoding="utf-8")
    for marker in (
        "i32.const 8 i32.add call $moonbit.gc.malloc",
        "local.get 0 call $moonbit.init_array8",
    ):
        check(marker in cabi, f"H5b C1 patch marker missing: {marker!r}")
    for marker in (
        "cabi_post_step",
        '#export_name("cabi_post_step")',
        "@cabi.cabi_reset()",
    ):
        check(marker in impl, f"H5b C2 patch marker missing: {marker!r}")
    # The fixture override must not carry the preflight semantics.
    override = (FIXTURES / "moonbit" / "impl.mbt").read_text(encoding="utf-8")
    check(
        "b'g'" not in override and "push(b" not in override and "Ok(input)" not in override,
        "moonbit fixture must not reuse the preflight step semantics",
    )
    check("0xA3" in override, "moonbit fixture must emit the harness response bytes")


# ---------------------------------------------------------------------------
# 3. canonical business output
# ---------------------------------------------------------------------------


def check_business_output(manifest: Mapping[str, Any], live: Any) -> None:
    section("canonical business output")
    from v29.contracts.envelope import canonical_json_bytes

    business = manifest.get("business_output")
    check(isinstance(business, Mapping), "manifest.business_output is required")
    if not isinstance(business, Mapping):
        return
    text = business.get("canonical_json")
    check(isinstance(text, str), "business_output.canonical_json must be text")
    raw = text.encode("utf-8") if isinstance(text, str) else b""
    document = json.loads(raw.decode("utf-8")) if raw else None
    check(isinstance(document, Mapping), "business output must be a JSON object")
    check(
        isinstance(document, Mapping) and canonical_json_bytes(dict(document)) == raw,
        "business output is not canonical JSON",
    )
    check(
        business.get("bytes") == len(raw),
        f"business_output.bytes {business.get('bytes')} != {len(raw)}",
    )
    import hashlib

    check(
        business.get("sha256") == hashlib.sha256(raw).hexdigest(),
        "business_output.sha256 does not match the canonical bytes",
    )
    decoded = live.decode_tool_output("slot:tools:main", raw)
    check(
        isinstance(decoded, Mapping) and dict(decoded) == dict(document),
        f"Host business decoder rejected the canonical output: {decoded}",
    )
    check(
        dict(decoded).get("status") == "ok",
        "normal lane business output must be a tool success",
    )


# ---------------------------------------------------------------------------
# 4. fixture tree hygiene
# ---------------------------------------------------------------------------


def check_tree_clean() -> None:
    section("fixture tree hygiene")
    forbidden_suffixes = {".wasm", ".cwasm", ".dylib", ".so", ".o", ".a", ".rlib", ".pyc"}
    offenders: list[str] = []
    for path in sorted(FIXTURES.rglob("*")):
        if path.is_dir():
            if path.name in {"target", "vendor", "__pycache__", ".cargo-cache"}:
                offenders.append(str(path.relative_to(ROOT)))
            continue
        if path.suffix in forbidden_suffixes:
            offenders.append(str(path.relative_to(ROOT)))
    check(not offenders, f"generated binaries/artifacts in the fixture tree: {offenders}")
    check((FIXTURES / "README.md").is_file(), "fixture README is missing")
    check(BUILD_PATH.is_file(), "controlled build entry is missing")
    check(MANIFEST_PATH.is_file(), "manifest is missing")
    expected_files = {
        "c17/src/normal.c",
        "c17/src/invalid_response.c",
        "c17/src/trap.c",
        "c17/src/denied.c",
        "c17/src/timeout.c",
        "c17/src/unknown.c",
        "rust/Cargo.toml",
        "rust/Cargo.lock",
        "rust/src/lib.rs",
        "moonbit/impl.mbt",
    }
    present = {str(path.relative_to(FIXTURES)) for path in FIXTURES.rglob("*") if path.is_file()}
    missing = sorted(expected_files - present)
    check(not missing, f"committed fixture sources missing: {missing}")
    lock = (FIXTURES / "rust" / "Cargo.lock").read_text(encoding="utf-8")
    check("v29-r1-fix-02-dispatch-guest" in lock, "rust Cargo.lock does not pin the fixture crate")
    check(
        "[[package]]" in lock and lock.count("[[package]]") == 1,
        "rust Cargo.lock must contain exactly the fixture crate (no vendor tree)",
    )
    cargo = (FIXTURES / "rust" / "Cargo.toml").read_text(encoding="utf-8")
    check("[dependencies]\n" in cargo, "rust fixture must declare an empty [dependencies] section")
    try:
        completed = __import__("subprocess").run(
            ["git", "ls-files", "--", str(FIXTURES.relative_to(ROOT))],
            cwd=str(ROOT),
            check=False,
            capture_output=True,
            text=True,
        )
        tracked = [line for line in completed.stdout.splitlines() if line.strip()]
        tracked_bad = [
            line
            for line in tracked
            if Path(line).suffix in forbidden_suffixes or "/target/" in line
        ]
        check(completed.returncode == 0, "git ls-files failed for the fixture tree")
        check(not tracked_bad, f"generated binaries are tracked: {tracked_bad}")
    except FileNotFoundError:  # pragma: no cover - git is optional
        check(True, "git unavailable; tracked-binary check skipped")


# ---------------------------------------------------------------------------
# 5. controlled build entry and its refusal paths
# ---------------------------------------------------------------------------


def check_build_entry(manifest: Mapping[str, Any], build: Any) -> None:
    section("controlled build entry")
    check(BUILD_PATH.is_file(), "build.py missing")
    evidence_root = Path(build.EVIDENCE_ROOT)
    check(
        str(evidence_root).startswith(str(ROOT / "v29" / ".scratch" / "r1-fix-02")),
        f"build.py evidence root is not the ignored R1-FIX-02 tree: {evidence_root}",
    )
    check(
        not str(evidence_root.resolve()).startswith(str(FIXTURES.resolve())),
        "build.py evidence root must not be inside the fixture tree",
    )
    # unknown lane / unsafe run ids / path traversal
    try:
        build.build_lane("no-such-lane", run_id="gate-refusal", manifest=manifest)
        raised = False
    except build.BuildRefused:
        raised = True
    check(raised, "build.py must refuse an unknown lane")
    for bad in ("../escape", "a/b", "", ".hidden", "run id"):
        try:
            build.normalize_run_id(bad)
            raised = False
        except build.BuildRefused:
            raised = True
        check(raised, f"build.py must refuse the unsafe run id {bad!r}")
    try:
        build.repo_path("../../etc/passwd")
        raised = False
    except build.BuildRefused:
        raised = True
    check(raised, "build.py must refuse a source path that escapes the repository")
    try:
        build.repo_path("/etc/passwd")
        raised = False
    except build.BuildRefused:
        raised = True
    check(raised, "build.py must refuse an absolute source path")
    # The write-boundary guard: pointing the evidence root at the fixture tree
    # must still be refused.
    original = build.EVIDENCE_ROOT
    try:
        build.EVIDENCE_ROOT = FIXTURES
        try:
            build.lane_dir("gate-run", "c17-normal")
            raised = False
        except build.BuildRefused:
            raised = True
    finally:
        build.EVIDENCE_ROOT = original
    check(raised, "build.py must refuse to write generated artifacts into the fixture tree")
    # A build that is not requested must not create anything.
    lane = build.lane_entry(manifest, "c17-normal")
    before = {str(path) for path in Path(build.EVIDENCE_ROOT).rglob("*")} if Path(build.EVIDENCE_ROOT).is_dir() else set()
    dry = build.build_lane("c17-normal", run_id="gate-dry-run", manifest=manifest, build=False)
    after = {str(path) for path in Path(build.EVIDENCE_ROOT).rglob("*")} if Path(build.EVIDENCE_ROOT).is_dir() else set()
    check(dry["status"] == "READY" and dry.get("artifacts") == {}, f"build=False must not build: {dry}")
    check(before == after, "build=False must not create artifacts")
    # Tampered source digest -> BLOCKED, never a silent build.
    tampered = json.loads(json.dumps(manifest))
    for entry in tampered["lanes"]:
        if entry["lane_id"] == "c17-normal":
            entry["source_digest"] = "0" * 64
    blocked = build.build_lane("c17-normal", run_id="gate-tampered", manifest=tampered, build=False)
    check(
        blocked["status"] == "BLOCKED" and blocked["reason"] == "source_digest_mismatch",
        f"tampered source digest must be BLOCKED: {blocked.get('status')}/{blocked.get('reason')}",
    )
    # Tampered toolchain lock -> BLOCKED toolchain_drift.
    drifted = json.loads(json.dumps(manifest))
    for entry in drifted["lanes"]:
        if entry["lane_id"] == "c17-normal":
            entry["toolchain"]["locked"] = {"clang": "not-a-real-clang-version"}
    blocked = build.build_lane("c17-normal", run_id="gate-drift", manifest=drifted, build=False)
    check(
        blocked["status"] == "BLOCKED" and blocked["reason"] == "toolchain_drift",
        f"toolchain drift must be BLOCKED: {blocked.get('status')}/{blocked.get('reason')}",
    )
    check(bool(lane.get("source_paths")), "lane entry must expose source_paths")
    # Toolchain availability is reported, never faked.
    observed = build.observed_toolchain("c17")
    check(
        isinstance(observed, Mapping) and "wasm_tools_path" in observed,
        "observed_toolchain must report the resolved toolchain",
    )
    available = {
        language: build.observed_toolchain(language)
        for language in ("c17", "rust", "moonbit")
    }
    print(
        "[info] toolchains: "
        + json.dumps(
            {
                language: {
                    "wasm_tools": values.get("wasm_tools"),
                    "clang": values.get("clang"),
                    "rustc": values.get("rustc"),
                    "moon": values.get("moon"),
                }
                for language, values in available.items()
            },
            sort_keys=True,
        )
    )


# ---------------------------------------------------------------------------
# 6. no historical scratch lane assets
# ---------------------------------------------------------------------------


def check_no_scratch() -> None:
    section("no historical scratch lane assets")
    forbidden_markers = (
        "h2a-harness-guests",
        "harness-guests/c17/runs",
        "final-invalid-response",
        "final-guest-trap",
        "runs/rust",
        "runs/moonbit",
        "clean-2",
        "scratch_prebuilt",
    )
    hits: list[str] = []
    for path in sorted(FIXTURES.rglob("*")):
        if not path.is_file() or path.suffix not in {".py", ".json", ".md", ".c", ".rs", ".mbt", ".toml"}:
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        for marker in forbidden_markers:
            if marker in text:
                hits.append(f"{path.relative_to(ROOT)}: {marker}")
    check(not hits, f"fixture tree references historical scratch assets: {hits}")

    live_text = LIVE_TEST.read_text(encoding="utf-8")
    occurrences = [line for line in live_text.splitlines() if "h2a-harness-guests" in line]
    check(len(occurrences) == 1, f"live gate must have exactly one historical-path line, got {occurrences}")
    for line in occurrences:
        check(
            "host library" in line.lower(),
            f"the only historical path in the live gate must be the G5 host library fallback: {line.strip()}",
        )
    for symbol in ("H2A_GUESTS", "C17_BIN", "discover_lane_artifacts", "scratch_prebuilt_h2a_lane"):
        check(symbol not in live_text, f"live gate still references the removed scratch symbol {symbol}")
    for required in (
        "FIXTURE_BUILD",
        "FIXTURE_MANIFEST",
        "load_fixture_entry",
        "build_lane_fixtures",
        "fixtures.build_lane(",
        "fixtures.load_manifest()",
    ):
        check(required in live_text, f"live gate must load lanes through the fixture build entry ({required})")
    check(
        "committed_fixture_source+locked_manifest+controlled_build" in live_text,
        "live gate must record the fixture provenance string",
    )


# ---------------------------------------------------------------------------
# 7. live gate contract (normal lane must be a real success)
# ---------------------------------------------------------------------------


def check_live_contract(manifest: Mapping[str, Any]) -> None:
    section("live gate contract")
    live_text = LIVE_TEST.read_text(encoding="utf-8")
    by_id = {lane["lane_id"]: lane for lane in manifest["lanes"]}
    normal = " ".join(str(by_id[lane_id].get("expected_terminal", {}).get("outcome")) for lane_id in NORMAL_LANES)
    check(normal == "succeeded succeeded succeeded", f"normal lane outcomes are {normal!r}")
    for marker in (
        'check(first.disposition == "responded_ok"',
        'metrics["raw"].get("business_canonical") is True',
        'metrics["raw"].get("business_text") == manifest_business["canonical_json"]',
        'metrics["terminal"]["output_digest"] == business_output_digest',
        'duplicate["execute_calls"] == observed["execute_calls"]',
        'check(second.settlement == "withheld"',
    ):
        check(marker in live_text, f"live gate is missing the R1-18 assertion fragment {marker!r}")
    check(
        "responded_error" not in "\n".join(
            line
            for line in live_text.splitlines()
            if "normal" in line.lower() and "responded" in line
        ),
        "live gate must not accept responded_error for a normal lane",
    )
    for lane_id in ("c17-denied", "c17-trap", "c17-invalid_response", "c17-timeout", "c17-unknown"):
        check(
            f'"{lane_id}"' in live_text or lane_id in live_text,
            f"live gate must name the {lane_id} lane semantics",
        )


def main(argv: Sequence[str] | None = None) -> int:
    del argv
    print("V29 G5H-R1-FIX-02 fixture gate")
    if not MANIFEST_PATH.is_file():  # pragma: no cover - defensive
        print(f"[fail] manifest missing: {MANIFEST_PATH}")
        return 1
    build = load_build()
    live = load_live()
    manifest = build.load_manifest()
    check_manifest(manifest)
    check_sources(manifest, build)
    check_business_output(manifest, live)
    check_tree_clean()
    check_build_entry(manifest, build)
    check_no_scratch()
    check_live_contract(manifest)
    if FAILURES:
        print(f"\nFAIL: {len(FAILURES)} of {CASES} cases")
        for failure in FAILURES:
            print(f"  - {failure}")
        return 1
    print(f"\nPASS: {CASES} cases")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
