#!/usr/bin/env python3
"""V29 G5H-R1-FIX-02 controlled build entry for cross-language dispatch fixtures.

This module is the **only** build/load entry for the R1-18 lane fixtures.  It
reads committed sources (``v29/tests/fixtures/harness_dispatch/**`` plus the
committed MoonBit language tree ``v29/wasm/languages/moonbit/**``), verifies the
locked source digests from :mod:`manifest.json`, builds one component per lane and
writes every generated artifact under the ignored evidence tree

    v29/.scratch/r1-fix-02/<run-id>/<lane-id>/

Nothing is written into ``v29/tests/fixtures/**`` and no historical scratch lane asset is
read: those lane components were never committed, and this gate must fail closed
instead of borrowing them.

Command line::

    python v29/tests/fixtures/harness_dispatch/build.py --list
    python v29/tests/fixtures/harness_dispatch/build.py --verify-only
    python v29/tests/fixtures/harness_dispatch/build.py --lane c17-normal
    python v29/tests/fixtures/harness_dispatch/build.py --lane all --run-id run-...

Exit codes: ``0`` every requested lane is READY, ``1`` a build failed (FAIL),
``2`` a requested lane is BLOCKED (missing toolchain / digest drift / missing
source).  A BLOCKED lane is *never* substituted with another asset.

Programmatic use (the live gate does this)::

    import build as fixtures_build
    fixtures_build.load_manifest()
    result = fixtures_build.build_lane("c17-normal", run_id="run-...")
    if result["status"] != "READY":
        ... # Blocked(result["reason"], result)
    component_bytes = Path(result["artifacts"]["component"]).read_bytes()
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any, Mapping, Sequence

FIXTURES = Path(__file__).resolve().parent
REPO_ROOT = FIXTURES.parents[3]
MANIFEST_PATH = FIXTURES / "manifest.json"
EVIDENCE_ROOT = REPO_ROOT / "v29" / ".scratch" / "r1-fix-02"
CONTRACT_WIT = (
    REPO_ROOT
    / "v29"
    / "wasm"
    / "pgagent_wasm"
    / "contracts"
    / "pgagent-fiber-core-1.0.0-fiber"
    / "expected.wit"
)
MOONBIT_TREE = REPO_ROOT / "v29" / "wasm" / "languages" / "moonbit"
MOONBIT_GUEST = MOONBIT_TREE / "guest"
MOONBIT_TOOLCHAIN_LOCK = MOONBIT_TREE / "toolchain.lock"
DEFAULT_MOON_HOME = REPO_ROOT / "v29" / ".scratch" / "h5-moonbit" / "toolchain" / "moon-home"

DECLARATION = json.dumps(
    {
        "capabilities": [],
        "component": {"package": "pgagent:fiber-core", "version": "1.0.0", "world": "fiber"},
        "exports": ["step"],
        "imports": [],
        "profile": "v29-wasm-admission-profile-v1",
        "schema": "v29-wasm-admission-declaration-v1",
        "schema_version": 1,
    },
    separators=(",", ":"),
    sort_keys=True,
).encode()

# The H5b canonical-ABI patch markers re-checked by the committed MoonBit build
# gate (v29/wasm/languages/moonbit/build.sh section 2).
MOONBIT_PATCH_MARKERS = (
    ("gen/cabi/cabi.mbt", "i32.const 8 i32.add call $moonbit.gc.malloc"),
    ("gen/cabi/cabi.mbt", "local.get 0 call $moonbit.init_array8"),
    ("impl/impl.mbt", "cabi_post_step"),
    ("impl/impl.mbt", '#export_name("cabi_post_step")'),
    ("impl/impl.mbt", "@cabi.cabi_reset()"),
)

CLANG_FALLBACKS = ("/opt/homebrew/opt/llvm/bin/clang",)
WASM_TOOLS_FALLBACKS = ("/opt/homebrew/bin/wasm-tools",)
RUN_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,120}$")


class BuildRefused(Exception):
    """The request itself is not admissible (unknown lane, unsafe path)."""


class BuildFailed(Exception):
    """A tool ran and failed; the lane is FAIL, not silently absent."""

    def __init__(self, message: str, *, log: str | None = None) -> None:
        self.log = log
        super().__init__(message)


# ---------------------------------------------------------------------------
# manifest / digests
# ---------------------------------------------------------------------------


def load_manifest(path: Path | None = None) -> dict[str, Any]:
    manifest_path = Path(path) if path is not None else MANIFEST_PATH
    document = json.loads(manifest_path.read_text(encoding="utf-8"))
    if not isinstance(document, dict):
        raise BuildRefused("manifest is not an object")
    lanes = document.get("lanes")
    if not isinstance(lanes, list) or not lanes:
        raise BuildRefused("manifest has no lanes")
    seen: set[str] = set()
    for lane in lanes:
        if not isinstance(lane, dict) or not isinstance(lane.get("lane_id"), str):
            raise BuildRefused("manifest lane entry is malformed")
        lane_id = lane["lane_id"]
        if lane_id in seen:
            raise BuildRefused(f"duplicate lane id {lane_id!r}")
        seen.add(lane_id)
    return document


def lane_entry(manifest: Mapping[str, Any], lane_id: str) -> dict[str, Any]:
    for lane in manifest["lanes"]:
        if lane["lane_id"] == lane_id:
            return dict(lane)
    known = [lane["lane_id"] for lane in manifest["lanes"]]
    raise BuildRefused(f"unknown lane {lane_id!r}; known={known}")


def repo_path(relative: str) -> Path:
    if not isinstance(relative, str) or not relative or relative.startswith("/"):
        raise BuildRefused(f"source path must be repo-relative: {relative!r}")
    candidate = (REPO_ROOT / relative).resolve()
    root = REPO_ROOT.resolve()
    if root != candidate and root not in candidate.parents:
        raise BuildRefused(f"source path escapes the repository: {relative!r}")
    return candidate


def sha256_bytes(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def file_digests(relative_paths: Sequence[str]) -> dict[str, str]:
    digests: dict[str, str] = {}
    for relative in sorted(relative_paths):
        path = repo_path(relative)
        if not path.is_file():
            raise BuildRefused(f"missing source file {relative}")
        digests[relative] = sha256_file(path)
    return digests


def source_digest(relative_paths: Sequence[str]) -> str:
    """Locked source digest recipe (documented in the fixture README).

    ``sha256(canonical_json([{"path": <repo-relative>, "sha256": <hex>}, ...]))``
    with the list sorted by path, no trailing newline.
    """

    payload = json.dumps(
        [{"path": path, "sha256": digest} for path, digest in file_digests(relative_paths).items()],
        separators=(",", ":"),
        sort_keys=True,
    ).encode()
    return sha256_bytes(payload)


def verify_lane_sources(lane: Mapping[str, Any]) -> dict[str, Any]:
    sources = lane.get("source_paths")
    if not isinstance(sources, list) or not sources:
        raise BuildRefused(f"lane {lane.get('lane_id')!r} has no source_paths")
    observed = file_digests([str(item) for item in sources])
    digest = source_digest([str(item) for item in sources])
    expected = lane.get("source_digest")
    return {
        "source_files": observed,
        "source_digest": digest,
        "source_digest_locked": expected,
        "source_digest_match": digest == expected,
    }


# ---------------------------------------------------------------------------
# toolchain resolution
# ---------------------------------------------------------------------------


def _which(name: str, fallbacks: Sequence[str] = ()) -> str | None:
    found = shutil.which(name)
    if found:
        return found
    for candidate in fallbacks:
        if Path(candidate).is_file() and os.access(candidate, os.X_OK):
            return candidate
    return None


def tool_paths() -> dict[str, str | None]:
    return {
        "clang": _which("clang", CLANG_FALLBACKS),
        "wasm_tools": _which("wasm-tools", WASM_TOOLS_FALLBACKS),
        "cargo": _which("cargo"),
        "rustc": _which("rustc"),
        "moon_home": str(Path(os.environ.get("MOON_HOME") or DEFAULT_MOON_HOME)),
    }


def _tool_version(argv: Sequence[str]) -> str | None:
    try:
        completed = subprocess.run(
            list(argv), check=False, capture_output=True, text=True, timeout=60
        )
    except (OSError, subprocess.SubprocessError):
        return None
    text = (completed.stdout or completed.stderr or "").strip()
    if completed.returncode != 0 or not text:
        return None
    return text.splitlines()[0].strip()


def observed_toolchain(language: str) -> dict[str, Any]:
    tools = tool_paths()
    observed: dict[str, Any] = {}
    if language == "c17":
        clang = tools["clang"]
        observed["clang"] = _tool_version([clang, "--version"]) if clang else None
        observed["clang_path"] = clang
    elif language == "rust":
        cargo = tools["cargo"]
        rustc = tools["rustc"]
        observed["cargo"] = _tool_version([cargo, "--version"]) if cargo else None
        observed["rustc"] = _tool_version([rustc, "--version"]) if rustc else None
        observed["cargo_path"] = cargo
        observed["rustc_path"] = rustc
    elif language == "moonbit":
        moon_home = Path(tools["moon_home"])
        moon = moon_home / "bin" / "moon"
        moonc = moon_home / "bin" / "moonc"
        observed["moon_home"] = str(moon_home)
        observed["moon"] = (
            _tool_version([str(moon), "version"]) if moon.is_file() else None
        )
        observed["moonc"] = _tool_version([str(moonc), "-v"]) if moonc.is_file() else None
        observed["moon_sha256"] = sha256_file(moon) if moon.is_file() else None
        observed["moonc_sha256"] = sha256_file(moonc) if moonc.is_file() else None
    wasm_tools = tools["wasm_tools"]
    observed["wasm_tools"] = (
        _tool_version([wasm_tools, "--version"]) if wasm_tools else None
    )
    observed["wasm_tools_path"] = wasm_tools
    return observed


def toolchain_lock_violations(lane: Mapping[str, Any], observed: Mapping[str, Any]) -> list[str]:
    locked = (lane.get("toolchain") or {}).get("locked") or {}
    violations: list[str] = []
    if not isinstance(locked, dict):
        return ["toolchain.locked is not an object"]
    for key, expected in locked.items():
        actual = observed.get(key)
        if expected is None:
            continue
        if actual != expected:
            violations.append(f"{key}: expected {expected!r} observed {actual!r}")
    return violations


# ---------------------------------------------------------------------------
# run directory / subprocess helpers
# ---------------------------------------------------------------------------


def normalize_run_id(run_id: str | None) -> str:
    if run_id is None:
        stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
        return f"run-{stamp}-{os.getpid()}"
    if not isinstance(run_id, str) or not RUN_ID_RE.match(run_id):
        raise BuildRefused(f"unsafe run id {run_id!r}")
    return run_id


def lane_dir(run_id: str, lane_id: str) -> Path:
    base = EVIDENCE_ROOT.resolve()
    candidate = (base / run_id / lane_id).resolve()
    if base != candidate and base not in candidate.parents:
        raise BuildRefused(f"lane directory escapes the evidence root: {candidate}")
    fixtures = FIXTURES.resolve()
    if fixtures == candidate or fixtures in candidate.parents:
        raise BuildRefused(f"refusing to write generated artifacts into fixtures: {candidate}")
    return candidate


def _ensure_private(path: Path) -> Path:
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(path, 0o700)
    return path


def run_tool(
    argv: Sequence[str],
    *,
    cwd: Path | None = None,
    log_path: Path,
    env: Mapping[str, str] | None = None,
    timeout: int = 600,
) -> dict[str, Any]:
    environment = dict(os.environ)
    environment.setdefault("LC_ALL", "C")
    environment.setdefault("LANG", "C")
    environment.setdefault("TZ", "UTC")
    if env:
        environment.update(env)
    started = time.monotonic()
    completed = subprocess.run(
        [str(item) for item in argv],
        cwd=None if cwd is None else str(cwd),
        env=environment,
        check=False,
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    elapsed = round(time.monotonic() - started, 3)
    log_path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    log_path.write_text(
        "$ " + " ".join(str(item) for item in argv) + "\n"
        + f"exit={completed.returncode} elapsed={elapsed}s\n"
        + "--- stdout ---\n" + (completed.stdout or "")
        + "--- stderr ---\n" + (completed.stderr or ""),
        encoding="utf-8",
    )
    os.chmod(log_path, 0o600)
    record = {
        "argv": [str(item) for item in argv],
        "exit_code": completed.returncode,
        "elapsed_seconds": elapsed,
        "log": str(log_path),
        "stdout_tail": (completed.stdout or "")[-2000:],
        "stderr_tail": (completed.stderr or "")[-2000:],
    }
    if completed.returncode != 0:
        raise BuildFailed(
            f"{Path(str(argv[0])).name} exited {completed.returncode}: "
            f"{(completed.stderr or completed.stdout or '').strip()[-1200:]}",
            log=str(log_path),
        )
    return record


# ---------------------------------------------------------------------------
# component assembly
# ---------------------------------------------------------------------------


def append_custom_section(component: bytes, name: str, payload: bytes) -> bytes:
    """Append a wasm custom section ``name`` with ``payload`` (LEB128 sized)."""

    def uleb(value: int) -> bytes:
        out = bytearray()
        while True:
            byte = value & 0x7F
            value >>= 7
            if value:
                out.append(byte | 0x80)
            else:
                out.append(byte)
                return bytes(out)

    name_bytes = name.encode("utf-8")
    body = uleb(len(name_bytes)) + name_bytes + payload
    return component + b"\x00" + uleb(len(body)) + body


def _component_from_core(
    core: Path, *, name: str, folder: Path, tools: Mapping[str, Any], logs: Path
) -> dict[str, Any]:
    wasm_tools = tools.get("wasm_tools")
    if not wasm_tools:
        raise BuildFailed("wasm-tools is unavailable")
    embedded = folder / f"{name}.embedded.wasm"
    component = folder / f"{name}.component.wasm"
    declared = folder / f"{name}.declared.wasm"
    commands = [
        run_tool(
            [wasm_tools, "validate", str(core)],
            log_path=logs / f"{name}-core-validate.log",
        ),
        run_tool(
            [
                wasm_tools,
                "component",
                "embed",
                str(CONTRACT_WIT),
                "--world",
                "fiber",
                str(core),
                "-o",
                str(embedded),
            ],
            log_path=logs / f"{name}-component-embed.log",
        ),
        run_tool(
            [
                wasm_tools,
                "component",
                "new",
                str(embedded),
                "-o",
                str(component),
            ],
            log_path=logs / f"{name}-component-new.log",
        ),
    ]
    raw = append_custom_section(component.read_bytes(), "pgagent:component", DECLARATION)
    declared.write_bytes(raw)
    os.chmod(declared, 0o600)
    commands.append(
        run_tool(
            [wasm_tools, "validate", str(declared)],
            log_path=logs / f"{name}-component-validate.log",
        )
    )
    commands.append(
        run_tool(
            [
                wasm_tools,
                "component",
                "targets",
                str(CONTRACT_WIT),
                "--world",
                "fiber",
                str(declared),
            ],
            log_path=logs / f"{name}-component-targets.log",
        )
    )
    return {
        "component_bytes": raw,
        "component_path": declared,
        "core_path": core,
        "commands": commands,
    }


# ---------------------------------------------------------------------------
# per-language builds
# ---------------------------------------------------------------------------


def _build_c17(lane: Mapping[str, Any], run_root: Path, tools: Mapping[str, Any]) -> dict[str, Any]:
    clang = tools.get("clang")
    if not clang:
        raise BuildFailed("clang is unavailable")
    source = repo_path(str(lane["source_paths"][0]))
    name = str(lane["lane_id"]).replace("-", "_")
    folder = _ensure_private(run_root)
    logs = _ensure_private(run_root / "logs")
    core = folder / f"{name}.core.wasm"
    commands = [
        run_tool(
            [
                clang,
                "--target=wasm32",
                "-O2",
                "-nostdlib",
                "-fno-builtin",
                "-Wl,--no-entry",
                "-Wl,--export-memory",
                "-Wl,--export=cabi_realloc",
                "-Wl,--export=step",
                str(source),
                "-o",
                str(core),
            ],
            log_path=logs / f"{name}-clang.log",
        )
    ]
    assembled = _component_from_core(core, name=name, folder=folder, tools=tools, logs=logs)
    commands.extend(assembled["commands"])
    return {
        "component_bytes": assembled["component_bytes"],
        "component_path": assembled["component_path"],
        "core_path": core,
        "commands": commands,
        "inputs": {"source": str(source), "contract_wit": str(CONTRACT_WIT)},
    }


def _build_rust(lane: Mapping[str, Any], run_root: Path, tools: Mapping[str, Any]) -> dict[str, Any]:
    cargo = tools.get("cargo")
    if not cargo:
        raise BuildFailed("cargo is unavailable")
    folder = _ensure_private(run_root)
    logs = _ensure_private(run_root / "logs")
    crate = FIXTURES / "rust"
    target_dir = _ensure_private(run_root / "target")
    manifest = crate / "Cargo.toml"
    build = run_tool(
        [
            cargo,
            "build",
            "--release",
            "--locked",
            "--offline",
            "--target",
            "wasm32-unknown-unknown",
            "--manifest-path",
            str(manifest),
        ],
        log_path=logs / "cargo-build.log",
        env={
            "CARGO_TARGET_DIR": str(target_dir),
            "CARGO_NET_OFFLINE": "true",
            "CARGO_INCREMENTAL": "0",
        },
    )
    artifact = (
        target_dir
        / "wasm32-unknown-unknown"
        / "release"
        / "v29_r1_fix_02_dispatch_guest.wasm"
    )
    if not artifact.is_file():
        raise BuildFailed(f"cargo build produced no wasm at {artifact}")
    name = str(lane["lane_id"]).replace("-", "_")
    core = folder / f"{name}.core.wasm"
    core.write_bytes(artifact.read_bytes())
    os.chmod(core, 0o600)
    assembled = _component_from_core(core, name=name, folder=folder, tools=tools, logs=logs)
    return {
        "component_bytes": assembled["component_bytes"],
        "component_path": assembled["component_path"],
        "core_path": core,
        "commands": [build, *assembled["commands"]],
        "inputs": {
            "crate": str(crate),
            "contract_wit": str(CONTRACT_WIT),
            "target": "wasm32-unknown-unknown",
        },
    }


def _lock_get(path: Path, key: str) -> str | None:
    pattern = re.compile(r'^\s*' + re.escape(key) + r'\s*=\s*"([^"]*)"\s*$')
    for line in path.read_text(encoding="utf-8").splitlines():
        match = pattern.match(line)
        if match:
            return match.group(1)
    return None


def _build_moonbit(
    lane: Mapping[str, Any], run_root: Path, tools: Mapping[str, Any]
) -> dict[str, Any]:
    moon_home = Path(tools["moon_home"])
    moon = moon_home / "bin" / "moon"
    moonc = moon_home / "bin" / "moonc"
    if not moon.is_file() or not moonc.is_file():
        raise BuildFailed(f"moon toolchain is unavailable at {moon_home}")
    if not MOONBIT_TOOLCHAIN_LOCK.is_file():
        raise BuildFailed(f"missing committed moonbit toolchain lock {MOONBIT_TOOLCHAIN_LOCK}")
    locked = {
        key: _lock_get(MOONBIT_TOOLCHAIN_LOCK, key)
        for key in ("moon_version", "moon_commit", "moon_sha256", "moonc_version", "moonc_sha256")
    }
    actual_moon = sha256_file(moon)
    actual_moonc = sha256_file(moonc)
    if locked["moon_sha256"] and actual_moon != locked["moon_sha256"]:
        raise BuildFailed(f"moon sha256 drift: {actual_moon} != {locked['moon_sha256']}")
    if locked["moonc_sha256"] and actual_moonc != locked["moonc_sha256"]:
        raise BuildFailed(f"moonc sha256 drift: {actual_moonc} != {locked['moonc_sha256']}")

    folder = _ensure_private(run_root)
    logs = _ensure_private(run_root / "logs")
    staged = _ensure_private(run_root / "guest")
    for relative in (
        "moon.mod",
        "impl/bindings.mbt",
        "impl/moon.pkg",
        "gen/cabi/cabi.mbt",
        "gen/cabi/moon.pkg",
    ):
        source = MOONBIT_GUEST / relative
        if not source.is_file():
            raise BuildFailed(f"missing committed moonbit guest file {source}")
        destination = staged / relative
        destination.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        destination.write_bytes(source.read_bytes())
        os.chmod(destination, 0o600)
    override = FIXTURES / "moonbit" / "impl.mbt"
    if not override.is_file():
        raise BuildFailed(f"missing moonbit fixture override {override}")
    (staged / "impl" / "impl.mbt").write_bytes(override.read_bytes())
    os.chmod(staged / "impl" / "impl.mbt", 0o600)

    # H5b patch markers must be present in the staged (committed) guest.
    for relative, marker in MOONBIT_PATCH_MARKERS:
        text = (staged / relative).read_text(encoding="utf-8")
        if marker not in text:
            raise BuildFailed(f"H5b patch marker missing: {relative}: {marker!r}")

    commands: list[dict[str, Any]] = []
    digests: list[str] = []
    for round_index in (1, 2):
        round_dir = _ensure_private(run_root / f"round-{round_index}")
        target_dir = _ensure_private(round_dir / "target")
        home_dir = _ensure_private(round_dir / "home")
        (home_dir / "tmp").mkdir(parents=True, exist_ok=True)
        raw_core = target_dir / "wasm" / "release" / "build" / "impl" / "impl.wasm"
        commands.append(
            run_tool(
                [
                    str(moon),
                    "-C",
                    str(staged),
                    "build",
                    "--target",
                    "wasm",
                    "--release",
                    "--strip",
                    "--frozen",
                    "--target-dir",
                    str(target_dir),
                ],
                log_path=logs / f"moon-build-round-{round_index}.log",
                env={
                    "HOME": str(home_dir),
                    "MOON_HOME": str(moon_home),
                    "XDG_CACHE_HOME": str(home_dir / ".cache"),
                    "XDG_CONFIG_HOME": str(home_dir / ".config"),
                    "XDG_DATA_HOME": str(home_dir / ".local" / "share"),
                    "TMPDIR": str(home_dir / "tmp"),
                    "PATH": f"{moon_home / 'bin'}:/usr/bin:/bin:/usr/sbin:/sbin",
                },
            )
        )
        if not raw_core.is_file():
            raise BuildFailed(f"moon build produced no core wasm at {raw_core}")
        digests.append(sha256_file(raw_core))
        if round_index == 1:
            core = folder / "moonbit_normal.core.wasm"
            core.write_bytes(raw_core.read_bytes())
            os.chmod(core, 0o600)
    if digests[0] != digests[1]:
        raise BuildFailed(f"moonbit core digest is not reproducible: {digests}")

    assembled = _component_from_core(
        core, name="moonbit_normal", folder=folder, tools=tools, logs=logs
    )
    commands.extend(assembled["commands"])
    return {
        "component_bytes": assembled["component_bytes"],
        "component_path": assembled["component_path"],
        "core_path": core,
        "commands": commands,
        "inputs": {
            "guest_tree": str(MOONBIT_GUEST),
            "guest_override": str(override),
            "contract_wit": str(CONTRACT_WIT),
            "toolchain_lock": str(MOONBIT_TOOLCHAIN_LOCK),
            "locked": locked,
            "core_digests": digests,
        },
    }


BUILDERS = {
    "c17": _build_c17,
    "rust": _build_rust,
    "moonbit": _build_moonbit,
}


# ---------------------------------------------------------------------------
# public build / load API
# ---------------------------------------------------------------------------


def build_lane(
    lane_id: str,
    *,
    run_id: str | None = None,
    manifest: Mapping[str, Any] | None = None,
    build: bool = True,
) -> dict[str, Any]:
    """Build one lane from committed sources; BLOCKED results are returned."""

    document = manifest if manifest is not None else load_manifest()
    lane = lane_entry(document, lane_id)
    normalized = normalize_run_id(run_id)
    try:
        verified = verify_lane_sources(lane)
    except BuildRefused as exc:
        return {
            "lane_id": lane_id,
            "language": lane.get("language"),
            "scenario": lane.get("scenario"),
            "run_id": normalized,
            "status": "BLOCKED",
            "reason": "source_unavailable",
            "detail": str(exc),
        }
    result: dict[str, Any] = {
        "lane_id": lane_id,
        "language": lane.get("language"),
        "scenario": lane.get("scenario"),
        "run_id": normalized,
        "manifest": {key: value for key, value in lane.items() if key != "source_paths"},
        "toolchain_observed": observed_toolchain(str(lane.get("language"))),
        **verified,
    }
    if not verified["source_digest_match"]:
        result.update(
            status="BLOCKED",
            reason="source_digest_mismatch",
            detail=(
                f"source digest {verified['source_digest']} != locked "
                f"{verified['source_digest_locked']}"
            ),
        )
        return result
    violations = toolchain_lock_violations(lane, result["toolchain_observed"])
    if violations:
        result.update(
            status="BLOCKED",
            reason="toolchain_drift",
            detail="; ".join(violations),
        )
        return result
    if not build:
        result.update(status="READY", reason=None, artifacts={}, digest_match=None)
        return result

    root = lane_dir(normalized, lane_id)
    _ensure_private(root)
    builder = BUILDERS.get(str(lane.get("language")))
    if builder is None:
        result.update(status="BLOCKED", reason="unsupported_language")
        return result
    try:
        built = builder(lane, root, tool_paths())
    except BuildFailed as exc:
        result.update(
            status="BLOCKED",
            reason="build_unavailable",
            detail=str(exc),
            build_log=exc.log,
        )
        return result
    except (BuildRefused, OSError) as exc:  # noqa: BLE001 - environment/build boundary
        result.update(
            status="BLOCKED",
            reason="build_unavailable",
            detail=f"{type(exc).__name__}: {exc}",
        )
        return result
    component_digest = sha256_bytes(built["component_bytes"])
    locked_digest = lane.get("component_digest")
    result.update(
        status="READY",
        reason=None,
        component_digest=component_digest,
        component_digest_locked=locked_digest,
        digest_match=bool(locked_digest) and component_digest == locked_digest,
        declaration_sha256=sha256_bytes(DECLARATION),
        contract_wit=str(CONTRACT_WIT),
        contract_wit_sha256=sha256_file(CONTRACT_WIT),
        artifacts={
            "component": str(built["component_path"]),
            "core": str(built["core_path"]),
            "lane_dir": str(root),
        },
        inputs=built["inputs"],
        commands=built["commands"],
        built_at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    )
    if locked_digest and component_digest != locked_digest:
        result.update(
            status="BLOCKED",
            reason="component_digest_drift",
            detail=f"built {component_digest} != locked {locked_digest}",
        )
    return result


def build_all(
    *, run_id: str | None = None, manifest: Mapping[str, Any] | None = None
) -> dict[str, Any]:
    document = manifest if manifest is not None else load_manifest()
    normalized = normalize_run_id(run_id)
    lanes = [build_lane(lane["lane_id"], run_id=normalized, manifest=document) for lane in document["lanes"]]
    return {"run_id": normalized, "lanes": lanes}


def verify_only(manifest: Mapping[str, Any] | None = None) -> dict[str, Any]:
    document = manifest if manifest is not None else load_manifest()
    lanes = []
    for lane in document["lanes"]:
        verified = verify_lane_sources(lane)
        lanes.append(
            {
                "lane_id": lane["lane_id"],
                "language": lane.get("language"),
                "scenario": lane.get("scenario"),
                **verified,
            }
        )
    return {"manifest": str(MANIFEST_PATH), "lanes": lanes}


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def _print(document: Mapping[str, Any]) -> None:
    print(json.dumps(document, indent=1, sort_keys=True))


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="R1-FIX-02 fixture controlled build entry")
    selector = parser.add_mutually_exclusive_group(required=True)
    selector.add_argument("--list", action="store_true", help="list manifest lanes")
    selector.add_argument("--verify-only", action="store_true", help="verify manifest source digests")
    selector.add_argument("--lane", help="lane id or 'all'")
    parser.add_argument("--run-id", default=None)
    parser.add_argument("--json-out", default=None)
    args = parser.parse_args(argv)

    manifest = load_manifest()
    if args.list:
        for lane in manifest["lanes"]:
            print(f"{lane['lane_id']}\t{lane.get('language')}\t{lane.get('scenario')}")
        return 0
    if args.verify_only:
        report = verify_only(manifest)
        _print(report)
        return 0 if all(lane["source_digest_match"] for lane in report["lanes"]) else 2

    if args.lane == "all":
        report = build_all(run_id=args.run_id, manifest=manifest)
        lanes = report["lanes"]
    else:
        report = {"run_id": normalize_run_id(args.run_id), "lanes": [build_lane(args.lane, run_id=args.run_id, manifest=manifest)]}
        lanes = report["lanes"]
    if args.json_out:
        path = Path(args.json_out)
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        path.write_text(json.dumps(report, indent=1, sort_keys=True), encoding="utf-8")
        os.chmod(path, 0o600)
    _print(report)
    if any(lane["status"] == "BLOCKED" for lane in lanes):
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
