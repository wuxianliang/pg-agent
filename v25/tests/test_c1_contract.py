#!/usr/bin/env python3
"""v25 M1 C1 provider/history/pricing contract gate (S8 development).

Single-file stdlib gate.  Public phases are prepare/replay/controls/l2 and use
exit codes 0=PASS, 1=FAIL, 2=UNVERIFIED/INCOMPLETE.  Development receipts are
never candidate acceptance receipts.
"""

import argparse
import ast
import base64
import copy
import errno
import hashlib
import json
import os
import pathlib
import random
import re
import selectors
import shutil
import signal
import socket
import stat
import subprocess
import sys
import time
import tomllib

c1ref = None
C1REF_IMPORT_ERROR = None

ROOT = pathlib.Path(__file__).resolve().parents[2]
PROMPT_ROOT = ROOT / "prompt-exports"
GUARD_PATH = ROOT / "v25/gate/c1_deny_network.sb"
REFERENCE_PATH = ROOT / "v25/tests/m1_c1_reference.py"
CONTROLS_PATH = ROOT / "v25/tests/fixtures/c1_controls.json"
SCENARIOS_PATH = ROOT / "v25/gate/scenarios_m1.json"
APPLICABILITY_PATH = ROOT / "v25/vectors/v6/v5-applicability.json"
GOLDEN_PATH = ROOT / "v24/b0/golden/provider_requests_v1.json"
LOCK_PATH = ROOT / "v25/rust/Cargo.lock"
WORKSPACE_MANIFEST = ROOT / "v25/rust/Cargo.toml"
PUMP_MANIFEST = ROOT / "v25/rust/crates/pump/Cargo.toml"
TZIF_PATH = ROOT / "v25/rust/crates/pump/resources/asia_shanghai.tzif"
TZIF_META_PATH = ROOT / "v25/rust/crates/pump/resources/asia_shanghai.meta.json"
UREQ_PROBE_PATH = ROOT / "v25/rust/crates/pump/tests/c1_ureq_probe.rs"
UREQ_REVIEW_PATH = ROOT / "docs/reviews/v25-m1-c1-ureq-probe-2026-11-28.md"
CARGO_CACHE = ROOT / "prompt-exports/v25-m1-a3-coordinator-20261110-01/independent-01/batch/cargo-home"
TOOLBIN = pathlib.Path("/Users/wxl/.rustup/toolchains/1.96.0-aarch64-apple-darwin/bin")
CARGO = TOOLBIN / "cargo"
RUSTC = TOOLBIN / "rustc"
UV = pathlib.Path("/opt/homebrew/bin/uv")
TARGET_TRIPLE = "aarch64-apple-darwin"
RUSTC_VERSION_EXACT = "rustc 1.96.0 (ac68faa20 2026-05-25)"
CARGO_VERSION_EXACT = "cargo 1.96.0 (30a34c682 2026-05-25)"

REFERENCE_SHA256 = "d2c16528540018317572c111787163c9ff81b095eec36706ab7ebc6de54a96a1"
CONTROLS_SHA256 = "030acc5fb8dba0e1955b3197532e87834f034cb3521b878545f2d305dadbdf3d"
GUARD_SHA256 = "5c358b8d847211333e7ba22df82d84f796b5f30a41a2682209a949d783adbd08"
GOLDEN_SHA256 = "36ed983f0302c374fc92b3153c0c2a5dbb0fbb722665394ef5643bc51d86e921"
APPLICABILITY_SHA256 = "e497533603e1395dd50c6033e7f9e2346dd99b89c7710fd3ce6c10deca3af11d"
SCENARIOS_SHA256 = "cb902ab363f90a35b6721deb90030838357dcfc48ea9f8a74198f9d7839ceddb"
LOCK_SHA256 = "4fb7b1467879ab44c3ad32a5a67e9de61e9e92f09d3fb013e7b1c6fff496cd8f"
TZIF_SHA256 = "64ffc2e43a94435a043c040d1d3af7e92d031adc78e7737af1861baa4eeef3e6"
UREQ_PROBE_SHA256 = "38aa86cef251a224b15bf93f729c1c6fd672e8736ad69895cf59e6b442c6798f"
UREQ_REVIEW_SHA256 = "1d457209d5af27b18a57a7739db101030d7953ea4eae4cb23a8f6b491553c310"

FROZEN_FILES = ("build.json", "history.json", "interpret.json", "pricing.json", "projection.json")
FROZEN_SHA256 = {
    "build.json": "1965fd1fab696d381c37e4dd8b4803989b17de19731498164b9ae2c061c0f1f2",
    "history.json": "d8b1276daae3a94d6ffec1c56d25ad93ba6de494f5693d45419a404e82d0fe75",
    "interpret.json": "0f3c6a46d0f2b3482e2c5f2fb0f6adee6087b8a5b07079b5028a5006d2874e6c",
    "pricing.json": "8d54ef7b3c7e6c1aa1dbce5a2ba4d7573a70f2c60e9c01ddc2510c50380badf4",
    "projection.json": "92d1758df19a6691c2f4f679106e78addd461b001ff7bbd5686ace98ed9980a1",
}
FAMILY_BY_FILE = {
    "build.json": "PROVIDER-BUILD",
    "projection.json": "PROVIDER-BUILD",
    "interpret.json": "PROVIDER-INTERPRET",
    "history.json": "HISTORY-NEXT",
    "pricing.json": "PRICING",
}
EXPECTED_FROZEN_COUNT = 55
EXPECTED_CHAIN_COUNT = 2
ANCHOR_IDS = (
    "provider.success.request1",
    "provider.success.request2",
    "provider.known_error.request1",
    "provider.known_error.request2",
)
M1_TARGETS = (
    "PROVIDER-BUILD",
    "PROVIDER-INTERPRET",
    "HISTORY-NEXT",
    "PRICING",
    "SECRET-BOUNDARIES",
)
SENTINEL_ENV = "PG_AGENT_C1_SENTINEL_SECRET"
SEEDS_ENV = "PG_AGENT_C1_SEEDS"
EVIDENCE_ENV = "PG_AGENT_C1_EVIDENCE_DIR"
MIB = 1024 ** 2
GIB = 1024 ** 3
FREE_FLOOR = 4 * GIB
L2_TIME_BUDGET_S = 1800
L2_EVIDENCE_BUDGET = 512 * MIB

BASE_COMMIT = "6efa7e83dfe2c3fed3bc7ab8e1c10cd48b00218c"
BRANCH = "v25/m1-c1-2026-11-28"
WIP1_PATHS = frozenset((
    "docs/plans/v25-m1-c1-provider-history-pricing-plan-2026-11-28.md",
    "docs/reviews/v25-m1-c1-provider-history-pricing-plan-critique-2026-11-28.md",
    "docs/reviews/v25-m1-c1-ureq-probe-2026-11-28.md",
    "v25/gate/c1_deny_network.sb",
    "v25/rust/crates/pump/Cargo.toml",
    "v25/rust/crates/pump/src/lib.rs",
    "v25/rust/crates/pump/src/provider.rs",
    "v25/rust/crates/pump/src/provider/request.rs",
    "v25/rust/crates/pump/src/provider/tools.rs",
    "v25/rust/crates/pump/src/provider/transport.rs",
    "v25/rust/crates/pump/src/provider/deadline.rs",
    "v25/rust/crates/pump/src/provider/guard.rs",
    "v25/rust/crates/pump/src/provider/fake.rs",
    "v25/rust/crates/pump/src/provider/live.rs",
    "v25/rust/crates/pump/src/provider/interpret.rs",
    "v25/rust/crates/pump/src/provider/history.rs",
    "v25/rust/crates/pump/src/provider/pricing.rs",
    "v25/rust/crates/pump/src/provider/pydecimal.rs",
    "v25/rust/crates/pump/src/provider/tz.rs",
    "v25/rust/crates/pump/resources/asia_shanghai.tzif",
    "v25/rust/crates/pump/resources/asia_shanghai.meta.json",
    "v25/rust/crates/pump/tests/c1_contract_driver.rs",
    "v25/rust/crates/pump/tests/c1_ureq_probe.rs",
    "v25/tests/m1_c1_reference.py",
    "v25/tests/fixtures/c1_controls.json",
    "v25/tests/test_c1_contract.py",
))
WIP2_PATHS = frozenset(("v25/gate/c1_build_profile.json", "v25/gate/c1_identity_manifest.json"))
AUTHORIZED_PATHS = WIP1_PATHS | WIP2_PATHS


class GateError(RuntimeError):
    pass


class Unverified(GateError):
    pass


class EvidenceError(GateError):
    pass


class SecretDetected(GateError):
    pass


class ComparisonFailure(GateError):
    pass


def canonical_bytes(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"), allow_nan=False).encode("utf-8")


def canonical_line(value):
    return canonical_bytes(value) + b"\n"


def sha256(raw):
    return hashlib.sha256(raw).hexdigest()


def sha_file(path):
    return sha256(pathlib.Path(path).read_bytes())


def file_record(path):
    path = pathlib.Path(path)
    st = path.stat()
    return {"path": str(path), "size": st.st_size, "sha256": sha_file(path),
            "mode": oct(stat.S_IMODE(st.st_mode))}


def strict_json(raw, label="json"):
    def pairs(items):
        out = {}
        for key, value in items:
            if key in out:
                raise ValueError(label + ":duplicate_key")
            out[key] = value
        return out
    def constant(_):
        raise ValueError(label + ":nonfinite_constant")
    try:
        return json.loads(raw, object_pairs_hook=pairs, parse_constant=constant)
    except (json.JSONDecodeError, ValueError, TypeError) as exc:
        raise GateError(label + ":strict_json") from exc


def typed_equal(expected, actual, path="$"):
    if type(expected) is not type(actual):
        raise ComparisonFailure(path + ":type")
    if isinstance(expected, dict):
        if expected.keys() != actual.keys():
            raise ComparisonFailure(path + ":fields")
        for key in expected:
            typed_equal(expected[key], actual[key], path + "." + str(key))
    elif isinstance(expected, list):
        if len(expected) != len(actual):
            raise ComparisonFailure(path + ":length")
        for index, (left, right) in enumerate(zip(expected, actual)):
            typed_equal(left, right, path + "[" + str(index) + "]")
    elif expected != actual:
        raise ComparisonFailure(path + ":value")


def free_bytes(path):
    state = os.statvfs(path)
    return state.f_frsize * state.f_bavail


def path_is_within(path, root):
    try:
        pathlib.Path(path).relative_to(root)
        return True
    except ValueError:
        return False


def no_symlink_path(path):
    path = pathlib.Path(path)
    return not any(part.is_symlink() for part in (path, *path.parents))


def mkdir_private(path):
    path = pathlib.Path(path)
    if path.exists():
        if not path.is_dir():
            raise EvidenceError("c1_evidence_not_directory")
        os.chmod(path, 0o700)
        return
    path.mkdir(mode=0o700)
    os.chmod(path, 0o700)


def create_evidence_dir(text):
    if not os.path.isabs(text):
        raise Unverified("c1_evidence_path_not_absolute")
    path = pathlib.Path(os.path.abspath(text))
    try:
        relative = path.relative_to(PROMPT_ROOT)
    except ValueError as exc:
        raise Unverified("c1_evidence_outside_prompt_exports") from exc
    if not relative.parts or not relative.parts[0].startswith("c1"):
        raise Unverified("c1_evidence_root_not_c1_private_root")
    if path.exists() or path.is_symlink() or not path.parent.is_dir() or not no_symlink_path(path):
        raise Unverified("c1_evidence_fresh_private_path")
    if free_bytes(path.parent) < FREE_FLOOR:
        raise Unverified("c1_free_floor")
    flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0)
    parent_fd = os.open(path.parent, flags)
    try:
        try:
            os.mkdir(path.name, 0o700, dir_fd=parent_fd)
        except TypeError:
            os.mkdir(path, 0o700)
    finally:
        os.close(parent_fd)
    os.chmod(path, 0o700)
    for name in ("home", "xdg", "tmp", "scratch"):
        mkdir_private(path / name)
    return path


def sentinel_needles(sentinel):
    raw = sentinel.encode("utf-8")
    return (raw, raw.hex().encode("ascii"), raw.hex().upper().encode("ascii"), base64.b64encode(raw))


def scan_bytes(raw, sentinel):
    if not sentinel:
        return
    for needle in sentinel_needles(sentinel):
        if needle and needle in raw:
            raise SecretDetected("c1_sentinel_detected")


def scan_text(text, sentinel):
    scan_bytes(text.encode("utf-8", "replace"), sentinel)


def private_write(path, raw, sentinel=None, executable=False):
    path = pathlib.Path(path)
    if path.exists() or path.is_symlink() or not no_symlink_path(path):
        raise EvidenceError("c1_evidence_write_path")
    if sentinel is not None:
        scan_bytes(bytes(raw), sentinel)
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
    mode = 0o700 if executable else 0o600
    try:
        fd = os.open(path, flags, mode)
        with os.fdopen(fd, "wb") as stream:
            os.fchmod(stream.fileno(), mode)
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
    except OSError as exc:
        raise EvidenceError("c1_evidence_write_failed") from exc
    return file_record(path)


def write_json(path, value, sentinel=None):
    return private_write(path, canonical_line(value), sentinel=sentinel)


def write_receipt(path, record, sentinel):
    raw = canonical_line(record)
    scan_bytes(raw, sentinel)
    meta = private_write(path, raw, sentinel=None)
    reread = path.read_bytes()
    if reread != raw:
        raise EvidenceError("c1_receipt_readback_bytes")
    typed_equal(strict_json(reread, "receipt"), record)
    return meta


def tree_usage(root):
    files = logical = allocated = 0
    root = pathlib.Path(root)
    if not root.exists():
        return {"files": 0, "logical_bytes": 0, "allocated_bytes": 0}
    for item in root.rglob("*"):
        if item.is_file():
            st = item.stat()
            files += 1
            logical += st.st_size
            allocated += st.st_blocks * 512
    return {"files": files, "logical_bytes": logical, "allocated_bytes": allocated}


def validate_evidence_modes(root):
    bad = []
    for item in pathlib.Path(root).rglob("*"):
        if item.is_symlink():
            bad.append(str(item) + ":symlink")
            continue
        mode = stat.S_IMODE(item.stat().st_mode)
        if item.is_dir() and mode != 0o700:
            bad.append(str(item) + ":dir_mode_" + oct(mode))
        elif item.is_file():
            expected = 0o700 if os.access(item, os.X_OK) else 0o600
            if mode != expected:
                bad.append(str(item) + ":file_mode_" + oct(mode))
    if bad:
        raise EvidenceError("c1_evidence_mode:" + ",".join(bad[:5]))
    return {"validated": True, "entries": sum(1 for _ in pathlib.Path(root).rglob("*"))}


def scan_evidence(root, sentinel):
    files = 0
    for item in pathlib.Path(root).rglob("*"):
        if item.is_file() and not item.is_symlink():
            scan_bytes(item.read_bytes(), sentinel)
            files += 1
    return {"files_scanned": files, "sentinel_detected": False}


def group_gone(pgid, grace_s=90.0):
    deadline = time.monotonic() + grace_s
    while True:
        try:
            os.killpg(pgid, 0)
        except ProcessLookupError:
            return True
        except OSError:
            return False
        if time.monotonic() >= deadline:
            return False
        time.sleep(0.01)


def redacted_env(env):
    out = {}
    for key in sorted(env):
        if key == SENTINEL_ENV or key.upper().startswith(("DEEPSEEK", "OPENAI", "PG")):
            out[key] = "<redacted>"
        else:
            out[key] = env[key]
    return out


def run_command(label, argv, env, cwd, timeout, output_limit=4 * MIB):
    argv = [str(item) for item in argv]
    guarded = ["/usr/bin/sandbox-exec", "-f", str(GUARD_PATH), *argv]
    started = time.monotonic()
    process = subprocess.Popen(guarded, cwd=str(cwd), env=env, stdin=subprocess.DEVNULL,
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                               start_new_session=True)
    for stream in (process.stdout, process.stderr):
        os.set_blocking(stream.fileno(), False)
    selector = selectors.DefaultSelector()
    selector.register(process.stdout, selectors.EVENT_READ, "stdout")
    selector.register(process.stderr, selectors.EVENT_READ, "stderr")
    streams = {"stdout": process.stdout, "stderr": process.stderr}
    buffers = {"stdout": bytearray(), "stderr": bytearray()}
    timed_out = limited = False
    deadline = started + timeout

    def drain_until(bound):
        nonlocal limited
        while selector.get_map():
            remaining = bound - time.monotonic()
            if remaining <= 0:
                return False
            events = selector.select(min(remaining, 0.1))
            for key, _mask in events:
                name = key.data
                try:
                    block = os.read(streams[name].fileno(), 65536)
                except (BlockingIOError, OSError):
                    continue
                if not block:
                    try:
                        selector.unregister(streams[name])
                    except Exception:
                        pass
                    streams[name].close()
                    continue
                room = output_limit + 1 - len(buffers[name])
                buffers[name].extend(block[:max(0, room)])
                if len(buffers[name]) > output_limit:
                    limited = True
                    return False
        return True

    if not drain_until(deadline) and not limited:
        timed_out = True
    cleanup_expired = False
    if timed_out or limited:
        try:
            os.killpg(process.pid, signal.SIGTERM)
        except (ProcessLookupError, PermissionError):
            pass
        if not drain_until(time.monotonic() + 2):
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                pass
            cleanup_expired = not drain_until(time.monotonic() + 3)
    selector.close()
    for stream in streams.values():
        if not stream.closed:
            stream.close()
    try:
        process.wait(timeout=2)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass
        try:
            process.wait(timeout=1)
        except subprocess.TimeoutExpired:
            cleanup_expired = True
    gone = group_gone(process.pid)
    record = {"label": label, "argv": argv, "guarded": True, "guard_profile": str(GUARD_PATH),
              "guard_profile_sha256": sha_file(GUARD_PATH), "cwd": str(cwd),
              "env": redacted_env(env), "exit": process.returncode,
              "duration_s": time.monotonic() - started, "timed_out": timed_out,
              "output_limited": limited, "cleanup_deadline_expired": cleanup_expired,
              "leader_reaped": process.poll() is not None, "group_gone": gone,
              "stdout": {"size": len(buffers["stdout"]), "sha256": sha256(bytes(buffers["stdout"]))},
              "stderr": {"size": len(buffers["stderr"]), "sha256": sha256(bytes(buffers["stderr"]))}}
    return record, bytes(buffers["stdout"]), bytes(buffers["stderr"])


def require_command(record, label):
    if (record["exit"] != 0 or record["timed_out"] or record["output_limited"]
            or not record["leader_reaped"] or not record["group_gone"]
            or record["cleanup_deadline_expired"]):
        detail = {"exit": record["exit"], "timed_out": record["timed_out"],
                  "output_limited": record["output_limited"], "leader_reaped": record["leader_reaped"],
                  "group_gone": record["group_gone"], "cleanup_deadline_expired": record["cleanup_deadline_expired"]}
        raise GateError(label + ":command:" + canonical_bytes(detail).decode("utf-8"))


def base_env(evidence, sentinel=None):
    env = {
        "HOME": str(evidence / "home"),
        "XDG_CONFIG_HOME": str(evidence / "xdg"),
        "XDG_CACHE_HOME": str(evidence / "xdg"),
        "TMPDIR": str(evidence / "tmp"),
        "PATH": str(TOOLBIN) + ":/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin",
        "LANG": "C", "LC_ALL": "C",
        "UV_OFFLINE": "1", "UV_NO_SYNC": "1", "UV_NO_ENV_FILE": "1",
        "UV_CACHE_DIR": str(evidence / "scratch" / "uv-cache"),
        "PYTHONDONTWRITEBYTECODE": "1", "PYTHONINTMAXSTRDIGITS": "4300",
        "RUSTUP_AUTO_INSTALL": "0", "RUSTUP_TOOLCHAIN": "1.96.0",
    }
    if sentinel is not None:
        env[SENTINEL_ENV] = sentinel
    return env


def cargo_env(evidence, target):
    env = base_env(evidence)
    env.update({
        "CARGO_HOME": str(CARGO_CACHE), "CARGO_TARGET_DIR": str(target),
        "CARGO_BUILD_JOBS": "1", "CARGO_NET_OFFLINE": "true", "CARGO_INCREMENTAL": "0",
        "RUSTC": str(RUSTC), "RUSTDOC": str(TOOLBIN / "rustdoc"), "CC": "/usr/bin/cc",
    })
    return env


def provider_or_pg_key(key):
    upper = key.upper()
    return upper.startswith("DEEPSEEK") or upper.startswith("OPENAI") or upper.startswith("PG")


def validate_clean_env(env):
    leaks = sorted(key for key in env if key != SENTINEL_ENV and provider_or_pg_key(key))
    if leaks:
        raise GateError("c1_environment_not_stripped")


def load_json(path, label):
    return strict_json(pathlib.Path(path).read_bytes(), label)


def require_hash(path, expected, label):
    actual = sha_file(path)
    if actual != expected:
        raise GateError("c1_input_identity:" + label)


def validate_static_inputs():
    require_hash(GUARD_PATH, GUARD_SHA256, "guard")
    require_hash(REFERENCE_PATH, REFERENCE_SHA256, "reference")
    require_hash(CONTROLS_PATH, CONTROLS_SHA256, "controls")
    require_hash(GOLDEN_PATH, GOLDEN_SHA256, "golden")
    require_hash(APPLICABILITY_PATH, APPLICABILITY_SHA256, "applicability")
    require_hash(SCENARIOS_PATH, SCENARIOS_SHA256, "scenarios")
    require_hash(LOCK_PATH, LOCK_SHA256, "cargo_lock")
    require_hash(TZIF_PATH, TZIF_SHA256, "tzif")
    require_hash(UREQ_PROBE_PATH, UREQ_PROBE_SHA256, "ureq_probe")
    require_hash(UREQ_REVIEW_PATH, UREQ_REVIEW_SHA256, "ureq_review")
    for name, expected in FROZEN_SHA256.items():
        require_hash(ROOT / "v25/vectors/v5/provider" / name, expected, "frozen_" + name)
    if not (ROOT / "v25/tests/test_contracts.py").exists():
        shim = "absent"
    else:
        raise GateError("c1_test_contracts_shim_present")
    return {
        "guard_sha256": GUARD_SHA256, "reference_sha256": REFERENCE_SHA256,
        "controls_sha256": CONTROLS_SHA256, "golden_sha256": GOLDEN_SHA256,
        "applicability_sha256": APPLICABILITY_SHA256, "scenarios_sha256": SCENARIOS_SHA256,
        "cargo_lock_sha256": LOCK_SHA256, "tzif_sha256": TZIF_SHA256,
        "frozen_sha256": dict(FROZEN_SHA256), "test_contracts_shim": shim,
    }


def semantic_input_records():
    records = {}
    paths = {
        "plan": ROOT / "docs/plans/v25-m1-c1-provider-history-pricing-plan-2026-11-28.md",
        "plan_critique": ROOT / "docs/reviews/v25-m1-c1-provider-history-pricing-plan-critique-2026-11-28.md",
        "ureq_review": UREQ_REVIEW_PATH,
        "reference": REFERENCE_PATH, "controls": CONTROLS_PATH, "guard": GUARD_PATH,
        "scenarios": SCENARIOS_PATH, "applicability": APPLICABILITY_PATH, "golden": GOLDEN_PATH,
        "cargo_lock": LOCK_PATH, "workspace_manifest": WORKSPACE_MANIFEST, "pump_manifest": PUMP_MANIFEST,
        "tzif": TZIF_PATH, "tzif_meta": TZIF_META_PATH,
        "contract_driver": ROOT / "v25/rust/crates/pump/tests/c1_contract_driver.rs",
        "ureq_probe": UREQ_PROBE_PATH,
        "python_deepseek_oracle": ROOT / "v24/host/deepseek.py",
        "python_worker_oracle": ROOT / "v24/host/worker.py",
        "python_journal_oracle": ROOT / "v24/host/journal.py",
        "python_pricing_oracle": ROOT / "v15/provider/pricing.py",
        "cargo_tool": CARGO, "rustc_tool": RUSTC, "uv_tool": UV,
    }
    for name in FROZEN_FILES:
        paths["frozen_" + name] = ROOT / "v25/vectors/v5/provider" / name
    for label, path in sorted(paths.items()):
        if not pathlib.Path(path).is_file():
            raise Unverified("c1_semantic_input_missing:" + label)
        records[label] = file_record(path)
    cache_identity = validate_cargo_cache()
    records["cargo_cache_identity"] = {
        "packages": cache_identity["packages"], "crate_files": cache_identity["crate_files"],
        "inventory_sha256": cache_identity["inventory_sha256"],
        "semantic_identity_sha256": cache_identity["semantic_identity_sha256"],
        "mismatches": cache_identity["mismatches"],
        "mutable_metadata_boundary": cache_identity["mutable_metadata_boundary"],
    }
    return records


def validate_cargo_cache():
    if not CARGO_CACHE.is_dir():
        raise Unverified("C1-STOP-CARGO-CACHE:missing")
    lock = tomllib.loads(LOCK_PATH.read_text())
    rows = []
    mismatches = []
    for package in lock.get("package", []):
        checksum = package.get("checksum")
        if not checksum:
            continue
        name = package["name"]
        version = package["version"]
        matches = list((CARGO_CACHE / "registry" / "cache").glob(f"*/{name}-{version}.crate"))
        if len(matches) != 1:
            mismatches.append(name + "-" + version + ":missing")
            continue
        digest = sha_file(matches[0])
        rows.append({"crate": name, "version": version, "sha256": digest})
        if digest != checksum:
            mismatches.append(name + "-" + version + ":sha")
    crate_files = list((CARGO_CACHE / "registry" / "cache").glob("*/*.crate"))
    if mismatches or len(rows) != 125 or len(crate_files) != 125:
        raise Unverified("C1-STOP-CARGO-CACHE:" + ",".join(mismatches[:5]))
    semantic_rows = []
    mutable = {}
    mutable_names = {".global-cache", ".package-cache", ".package-cache-mutate"}
    logical = files = 0
    for item in sorted(CARGO_CACHE.rglob("*")):
        rel = item.relative_to(CARGO_CACHE).as_posix()
        if item.is_symlink():
            raise Unverified("C1-STOP-CARGO-CACHE:symlink")
        mode = stat.S_IMODE(item.stat().st_mode)
        if item.is_dir():
            row = {"path": rel, "type": "dir", "mode": oct(mode)}
        elif item.is_file():
            files += 1
            logical += item.stat().st_size
            row = {"path": rel, "type": "file", "mode": oct(mode),
                   "size": item.stat().st_size, "sha256": sha_file(item)}
        else:
            continue
        if rel in mutable_names:
            mutable[rel] = row
        else:
            semantic_rows.append(row)
    return {"packages": len(rows), "crate_files": len(crate_files),
            "inventory_sha256": sha256(canonical_bytes(rows)), "mismatches": [],
            "complete_file_count": files, "complete_logical_bytes": logical,
            "semantic_identity_sha256": sha256(canonical_bytes(semantic_rows)),
            "mutable_metadata": mutable,
            "mutable_metadata_boundary": "only exact relative paths .global-cache, .package-cache, and .package-cache-mutate may differ or appear as Cargo metadata"}


def remove_private_tree(path, evidence):
    path = pathlib.Path(path)
    evidence = pathlib.Path(evidence)
    if path == evidence or not path_is_within(path, evidence) or not path.exists():
        raise EvidenceError("c1_private_remove_path")
    shutil.rmtree(path)


def cleanup_uv_artifacts(evidence):
    evidence = pathlib.Path(evidence)
    for path in (evidence / "scratch" / "uv-cache", evidence / "xdg" / "uv"):
        if path.exists():
            remove_private_tree(path, evidence)
    for path in (evidence / "tmp").glob("uv-*.lock"):
        if path.is_file() and not path.is_symlink():
            path.unlink()


def load_frozen_vectors():
    result = {}
    for name in FROZEN_FILES:
        result[name] = load_json(ROOT / "v25/vectors/v5/provider" / name, "frozen_" + name)
    return result


def validate_controls_document(controls):
    cases = controls.get("cases", [])
    chains = controls.get("b0_chains", [])
    if len(chains) != EXPECTED_CHAIN_COUNT:
        raise GateError("c1_controls_chain_count")
    ids = [case.get("id") for case in cases] + [chain.get("id") for chain in chains]
    if len(ids) != len(set(ids)) or not all(isinstance(item, str) and item for item in ids):
        raise GateError("c1_controls_duplicate_or_bad_id")
    if sorted(chain.get("id") for chain in chains) != ["b0.known_error", "b0.success"]:
        raise GateError("c1_b0_chain_set")
    for case in cases:
        if case.get("kind") == "deadline" and case.get("input", {}).get("join_budget_ms") != 5000:
            raise GateError("c1_deadline_join_budget_outside_corpus")
    return True


def validate_scenario_binding(frozen):
    scenarios_doc = load_json(SCENARIOS_PATH, "scenarios")
    applicability = load_json(APPLICABILITY_PATH, "applicability")
    scenario_rows = [row for row in scenarios_doc.get("scenarios", [])
                     if row.get("family") == "V5-APPLICABILITY"
                     and str(row.get("id", "")).startswith("V5:provider/")]
    if len(scenario_rows) != EXPECTED_FROZEN_COUNT:
        raise GateError("C1-STOP-SCENARIO-BINDING:scenario_count")
    entries = {entry.get("path"): entry for entry in applicability.get("entries", [])}
    expected_ids = []
    detail_rows = []
    pattern = re.compile(r"^V5:provider/(build|history|interpret|pricing|projection)\.json#/cases/([0-9]+)$")
    for row in scenario_rows:
        match = pattern.match(row.get("id", ""))
        if not match:
            raise GateError("C1-STOP-SCENARIO-BINDING:scenario_id")
        filename = match.group(1) + ".json"
        index = int(match.group(2))
        source = "v25/vectors/v5/provider/" + filename
        if (row.get("source") != source or row.get("applicability") != "business" or row.get("status") != "required"
                or row.get("input_vector") != "v25/vectors/v6/v5-applicability.json"
                or row.get("lanes") != ["reference", "rust_target"] or row.get("milestones") != ["M1"]
                or row.get("expected_case_count") != 1
                or row.get("expected_postconditions") != ["no_skip", "no_undeclared_difference"]
                or row.get("required_observations") != ["exact_identity", "original_stage_reason", "all_bytes_when_applicable"]
                or row.get("seeds") != []):
            raise GateError("C1-STOP-SCENARIO-BINDING:scenario_fields")
        cases = frozen[filename].get("cases", [])
        if index >= len(cases):
            raise GateError("C1-STOP-SCENARIO-BINDING:pointer_range")
        case = cases[index]
        entry = entries.get("provider/" + filename)
        if entry is None or entry.get("sha256") != FROZEN_SHA256[filename]:
            raise GateError("C1-STOP-SCENARIO-BINDING:v6_entry")
        if entry.get("applicability", {}).get("disposition") != "as_is" or not entry.get("listed_in_index"):
            raise GateError("C1-STOP-SCENARIO-BINDING:v6_disposition")
        vcases = entry.get("cases", [])
        if index >= len(vcases):
            raise GateError("C1-STOP-SCENARIO-BINDING:v6_pointer_range")
        vcase = vcases[index]
        case_hash = sha256(canonical_bytes(case))
        if (vcase.get("source_pointer") != "/cases/" + str(index)
                or vcase.get("source_case_sha256") != case_hash
                or vcase.get("original_case_id") != case.get("id")
                or vcase.get("applicability") != "as_frozen"
                or vcase.get("replacements") != []):
            raise GateError("C1-STOP-SCENARIO-BINDING:triple_pointer")
        expected_ids.append(case["id"])
        detail_rows.append({"scenario": row["id"], "source_pointer": vcase["source_pointer"],
                            "case_id": case["id"], "source_case_sha256": case_hash})
    frozen_ids = [case["id"] for name in FROZEN_FILES for case in frozen[name]["cases"]]
    if sorted(expected_ids) != sorted(frozen_ids) or len(frozen_ids) != EXPECTED_FROZEN_COUNT:
        raise GateError("C1-STOP-SCENARIO-BINDING:expected_multiset")
    target_rows = {row.get("id"): row for row in scenarios_doc.get("scenarios", [])
                   if str(row.get("id", "")).startswith("M1-TARGET:")}
    for family in M1_TARGETS:
        row = target_rows.get("M1-TARGET:" + family)
        if row is None or row.get("family") != family or row.get("source") != "v25/tests/test_contracts.py":
            raise GateError("C1-STOP-SCENARIO-BINDING:target_rows")
    return {"scenario_rows": len(scenario_rows), "bindings": detail_rows,
            "scenario_target_binding": "unbound:test_contracts.py",
            "gap": "GAP-SCENARIO-TARGET", "executed_id_multiset_sha256": sha256(canonical_bytes(sorted(frozen_ids)))}


def frozen_expected(file_name, case):
    if file_name == "projection.json" and case.get("kind") == "byte":
        return {key: case[key] for key in ("expected_hex", "expected_length", "expected_sha256", "expected_text")}
    return case.get("expected")


def generate_universe():
    validate_static_inputs()
    frozen = load_frozen_vectors()
    controls = load_json(CONTROLS_PATH, "controls")
    validate_controls_document(controls)
    binding = validate_scenario_binding(frozen)
    entries = []
    for file_name in FROZEN_FILES:
        for index, case in enumerate(frozen[file_name]["cases"]):
            kind = case.get("kind")
            if file_name == "build.json":
                kind = "build"
            elif file_name == "history.json":
                kind = "history_next"
            elif file_name == "interpret.json":
                kind = "interpret"
            public = {"case_id": case["id"], "family": FAMILY_BY_FILE[file_name],
                      "kind": kind, "input": case.get("input")}
            if case.get("source"):
                public["source"] = case["source"]
            entries.append({"public": public, "origin": "frozen", "file": file_name,
                            "index": index, "expected": frozen_expected(file_name, case)})
    for case in controls["cases"]:
        entries.append({"public": {"case_id": case["id"], "family": case["family"],
                                   "kind": case["kind"], "input": case.get("input")},
                        "origin": "synthetic", "expect": case.get("expect")})
    for chain in controls["b0_chains"]:
        entries.append({"public": {"case_id": chain["id"], "family": chain.get("family", "FAKE-FULL-CHAIN"),
                                   "kind": "b0_chain", "input": chain},
                        "origin": "b0_chain"})
    ids = [entry["public"]["case_id"] for entry in entries]
    expected_total = EXPECTED_FROZEN_COUNT + len(controls["cases"]) + len(controls["b0_chains"])
    if len(entries) != expected_total or len(ids) != len(set(ids)):
        raise GateError("c1_universe_count_or_duplicate")
    frozen_ids = [entry["public"]["case_id"] for entry in entries if entry["origin"] == "frozen"]
    if len(frozen_ids) != EXPECTED_FROZEN_COUNT:
        raise GateError("c1_frozen_count")
    return entries, frozen, controls, binding


def reference_module():
    global c1ref, C1REF_IMPORT_ERROR
    if c1ref is not None:
        return c1ref
    try:
        import m1_c1_reference as module
    except Exception as exc:
        C1REF_IMPORT_ERROR = exc
        raise Unverified("c1_reference_import:" + type(exc).__name__) from exc
    c1ref = module
    return c1ref


def reference_output(entry, frozen):
    oracle = reference_module()
    row = entry["public"]
    kind = row["kind"]
    data = row.get("input")
    if kind == "build":
        return oracle.build_case({"input": data, "source": row.get("source", "")})
    if kind == "interpret":
        return oracle.interpret_case({"input": data})
    if kind == "history_next":
        return oracle.history_next_case({"input": data})
    if kind == "quantize":
        return oracle.decimal_quantize_case(data)
    if kind == "price":
        return oracle.price_arithmetic_case(data)
    if kind == "decimal_quantize":
        return {"value": oracle.decimal_quantize_case(data)}
    if kind == "price_arithmetic":
        return {"value": oracle.price_arithmetic_case(data)}
    if kind == "adapter_price":
        return {"value": oracle.adapter_price_case(data)}
    if kind == "deadline":
        return oracle.deadline_case(data)
    if kind == "secret":
        return oracle.secret_case(data)
    if kind == "fake_lifecycle":
        return oracle.fake_lifecycle_case(data)
    if kind == "byte":
        return oracle.projection_byte_case(data)
    if kind == "table":
        pool = oracle.projection_descriptor_pool(frozen["projection.json"]["cases"])
        return oracle.projection_table_case({"id": row["case_id"], "input": data}, pool)
    if kind == "b0_chain":
        return oracle.run_b0_chain(data)
    raise GateError("c1_unknown_kind")


def compute_reference_rows(entries, frozen):
    rows = []
    for entry in entries:
        output = reference_output(entry, frozen)
        rows.append({"case_id": entry["public"]["case_id"], "family": entry["public"]["family"],
                     "output": output})
    return rows


def rows_by_id(rows, label):
    result = {}
    for row in rows:
        cid = row.get("case_id")
        if not isinstance(cid, str) or cid in result:
            raise ComparisonFailure(label + ":duplicate_or_bad_case_id")
        result[cid] = row
    return result


def compare_driver_golden_evidence(rows, expected_ids, golden_doc, cid):
    if not isinstance(rows, list) or len(rows) != 2:
        raise ComparisonFailure(cid + ":golden_shape")
    by_id = {case["id"]: case for case in golden_doc["cases"]}
    seen = []
    for row in rows:
        if set(row) != {"case_id", "byte_length", "sha256"}:
            raise ComparisonFailure(cid + ":golden_fields")
        case = by_id.get(row["case_id"])
        if case is None or row["byte_length"] != case["expected_length"] or row["sha256"] != case["expected_sha256"]:
            raise ComparisonFailure(cid + ":golden_anchor")
        seen.append(row["case_id"])
    if sorted(seen) != sorted(expected_ids):
        raise ComparisonFailure(cid + ":golden_ids")


def compare_request_anchors(output, golden_ids, golden_doc, cid):
    by_id = {case["id"]: case for case in golden_doc["cases"]}
    for key, golden_id in zip(("request1", "request2"), golden_ids):
        prepared = output.get(key, {})
        raw_hex = prepared.get("request_bytes_hex", "")
        try:
            raw = bytes.fromhex(raw_hex)
        except ValueError as exc:
            raise ComparisonFailure(cid + ":request_hex") from exc
        case = by_id.get(golden_id)
        if case is None:
            raise ComparisonFailure(cid + ":unknown_golden_id")
        if len(raw) != case["expected_length"] or sha256(raw) != case["expected_sha256"]:
            raise ComparisonFailure(cid + ":request_anchor")
    return list(golden_ids)


def compare_universe(entries, reference_rows, rust_rows):
    reference = rows_by_id(reference_rows, "reference")
    rust = rows_by_id(rust_rows, "rust")
    expected_ids = {entry["public"]["case_id"] for entry in entries}
    missing = sorted(expected_ids - rust.keys())
    extra = sorted(rust.keys() - expected_ids)
    ref_missing = sorted(expected_ids - reference.keys())
    if missing or extra or ref_missing:
        detail = []
        if missing:
            detail.append("missing_case:" + ",".join(missing[:4]))
        if extra:
            detail.append("extra_case:" + ",".join(extra[:4]))
        if ref_missing:
            detail.append("reference_missing:" + ",".join(ref_missing[:4]))
        raise ComparisonFailure("case_set:" + ";".join(detail))
    golden_doc = load_json(GOLDEN_PATH, "golden")
    family_counts = {}
    anchor_seen = set()
    anchor_digests = set()
    compared = 0
    row_errors = []
    for entry in entries:
        cid = entry["public"]["case_id"]
        ref = reference[cid]["output"]
        actual_row = rust[cid]
        try:
            if actual_row.get("family") != entry["public"]["family"]:
                raise ComparisonFailure(cid + ":family_echo")
            actual = actual_row["output"]
            compare_actual = actual
            if entry["origin"] == "b0_chain":
                if not isinstance(actual, dict):
                    raise ComparisonFailure(cid + ":chain_output_shape")
                golden_ids = entry["public"]["input"].get("golden_case_ids")
                if not isinstance(golden_ids, list) or len(golden_ids) != 2:
                    raise ComparisonFailure(cid + ":input_golden_ids")
                if "golden" in actual:
                    compare_driver_golden_evidence(actual["golden"], golden_ids, golden_doc, cid)
                    compare_actual = {key: value for key, value in actual.items() if key != "golden"}
                response_fact_keys = {"authorization_present", "byte_length", "bytes_hex", "complete_body", "metadata",
                                      "result", "sha256", "status", "uncertainty", "wall_ms"}
                for fact_key in ("first_response_facts", "final_response_facts"):
                    facts = compare_actual.get(fact_key)
                    if not isinstance(facts, dict) or set(facts) != response_fact_keys:
                        raise ComparisonFailure(cid + ":" + fact_key + ":schema")
                anchor_ids = compare_request_anchors(compare_actual, golden_ids, golden_doc, cid)
                anchor_seen.update(anchor_ids)
                for aid in anchor_ids:
                    case = next(item for item in golden_doc["cases"] if item["id"] == aid)
                    anchor_digests.add(case["expected_sha256"])
            if entry["origin"] == "frozen":
                typed_equal(entry["expected"], ref, "$")
                typed_equal(ref, compare_actual, "$")
            else:
                typed_equal(ref, compare_actual, "$")
        except ComparisonFailure as exc:
            stage = "frozen_expected_reference" if entry["origin"] == "frozen" else "reference_rust"
            row_errors.append({"case_id": cid, "stage": stage, "detail": str(exc)})
            continue
        compared += 1
        family_counts[entry["public"]["family"]] = family_counts.get(entry["public"]["family"], 0) + 1
    if anchor_seen != set(ANCHOR_IDS) or len(anchor_digests) != 3:
        row_errors.append({"case_id": "b0", "stage": "anchors", "detail": "b0_anchor_coverage"})
    if row_errors:
        raise ComparisonFailure("case_mismatches:" + canonical_bytes(row_errors).decode("utf-8"))
    if not family_counts or any(count == 0 for count in family_counts.values()):
        raise ComparisonFailure("family_count_zero")
    return {"compared": compared, "family_counts": family_counts,
            "b0_anchor_ids": sorted(anchor_seen), "b0_unique_digests": len(anchor_digests)}


def read_driver_output(path, sentinel):
    raw = pathlib.Path(path).read_bytes()
    scan_bytes(raw, sentinel)
    rows = []
    for line in raw.splitlines():
        if not line.strip():
            continue
        row = strict_json(line, "driver_output")
        if set(row) != {"case_id", "family", "output"}:
            raise ComparisonFailure("driver_output_fields")
        rows.append(row)
    return rows, raw


def load_build_record(path):
    if path is None:
        raise Unverified("c1_build_record_missing_argument")
    path = pathlib.Path(path)
    if not path.is_file() or path.name != "build-record.json":
        raise Unverified("c1_build_record_unavailable")
    record = strict_json(path.read_bytes(), "build_record")
    if record.get("format") != "v25-c1-build-record" or record.get("acceptance") is not False:
        raise GateError("c1_build_record_shape")
    driver = pathlib.Path(record["driver"]["path"])
    if not driver.is_file() or sha_file(driver) != record["driver"]["sha256"]:
        raise Unverified("c1_driver_unavailable_or_drift")
    record["_path"] = str(path)
    return record


def write_command_streams(evidence, label, stdout, stderr, sentinel):
    scan_bytes(stdout, sentinel)
    scan_bytes(stderr, sentinel)
    out_meta = private_write(evidence / (label + ".stdout"), stdout, sentinel=None)
    err_meta = private_write(evidence / (label + ".stderr"), stderr, sentinel=None)
    return {"stdout": out_meta, "stderr": err_meta}


def execute_replay(evidence, build_record, seed, sentinel, label_prefix=None):
    started = time.monotonic()
    entries, frozen, _controls, binding = generate_universe()
    ordered = list(entries)
    random.Random(seed).shuffle(ordered)
    seed_dir = evidence / (label_prefix or f"seed{seed}")
    mkdir_private(seed_dir)
    before_inputs = {"projection_sha256": sha_file(ROOT / "v25/vectors/v5/provider/projection.json"),
                     "golden_sha256": sha_file(GOLDEN_PATH),
                     "semantic_inputs_sha256": sha256(canonical_bytes(semantic_input_records()))}
    input_path = seed_dir / "driver-input.jsonl"
    input_raw = b"".join(canonical_line(entry["public"]) for entry in ordered)
    input_meta = private_write(input_path, input_raw, sentinel=sentinel)
    reference_rows = compute_reference_rows(ordered, frozen)
    reference_raw = b"".join(canonical_line(row) for row in reference_rows)
    reference_meta = private_write(seed_dir / "reference-output.jsonl", reference_raw, sentinel=sentinel)
    output_path = seed_dir / "driver-output.jsonl"
    env = base_env(evidence, sentinel)
    validate_clean_env(env)
    driver = build_record["driver"]["path"]
    command, stdout, stderr = run_command("c1-driver-seed" + str(seed), [driver, input_path, output_path],
                                          env, evidence / "tmp", timeout=240)
    streams = write_command_streams(seed_dir, "driver", stdout, stderr, sentinel)
    require_command(command, "c1_driver")
    if not output_path.is_file():
        raise ComparisonFailure("driver_output_missing")
    mode = stat.S_IMODE(output_path.stat().st_mode)
    if mode != 0o600:
        raise EvidenceError("driver_output_mode")
    rust_rows, output_raw = read_driver_output(output_path, sentinel)
    comparison = compare_universe(ordered, reference_rows, rust_rows)
    after_inputs = {"projection_sha256": sha_file(ROOT / "v25/vectors/v5/provider/projection.json"),
                    "golden_sha256": sha_file(GOLDEN_PATH),
                    "semantic_inputs_sha256": sha256(canonical_bytes(semantic_input_records()))}
    if before_inputs != after_inputs:
        raise GateError("c1_repo_read_input_mutation")
    summary = {"seed": seed, "input_rows": len(ordered), "input_sha256": input_meta["sha256"],
               "reference_sha256": reference_meta["sha256"], "output_sha256": sha256(output_raw),
               "comparison": comparison, "scenario_target_binding": binding["scenario_target_binding"],
               "gap": binding["gap"], "reference_execution": "guarded_in_process_import:m1_c1_reference",
               "driver_repo_reads_before_after": [before_inputs, after_inputs],
               "deadline_execution_boundary": "pure deadline rows are ledger replay; separate fake_lifecycle rows execute real FakeTransport child processes; cargo lib tests are supporting evidence only",
               "b0_response_facts_boundary": ("driver chain output includes full response-facts fields and typed equality verifies them"
                                              if all(token in (ROOT / "v25/rust/crates/pump/tests/c1_contract_driver.rs").read_text()
                                                     for token in ("first_response_facts", "final_response_facts", "authorization_present"))
                                              else "driver chain output lacks full response facts and authorization-presence evidence; candidate-blocking contract gap")}
    write_json(seed_dir / "comparison-summary.json", summary, sentinel=sentinel)
    rust_map = rows_by_id(rust_rows, "rust")
    output_hashes = {cid: sha256(canonical_bytes(row["output"])) for cid, row in rust_map.items()}
    return {"seed": seed, "duration_s": time.monotonic() - started, "rows": len(ordered),
            "command": command, "streams": streams, "input": input_meta,
            "reference_output": reference_meta, "driver_output": file_record(output_path),
            "summary": summary, "output_hashes": output_hashes}


def parse_cargo_messages(raw, label):
    rows = []
    for line in raw.splitlines():
        if line.strip():
            rows.append(strict_json(line, label))
    return rows


def cargo_artifacts(raw, label):
    return [row for row in parse_cargo_messages(raw, label) if row.get("reason") == "compiler-artifact"]


def prune_target_to_driver(target, driver):
    before = tree_usage(target)
    target = pathlib.Path(target)
    driver = pathlib.Path(driver)
    if not path_is_within(driver, target) or not driver.is_file():
        raise GateError("c1_driver_outside_target")
    for item in target.rglob("*"):
        if item.is_file() or item.is_symlink():
            if item != driver:
                item.unlink()
    for item in sorted((p for p in target.rglob("*") if p.is_dir()), key=lambda p: len(p.parts), reverse=True):
        if item != driver.parent and item not in driver.parents:
            try:
                item.rmdir()
            except OSError:
                pass
        else:
            os.chmod(item, 0o700)
    os.chmod(driver, 0o700)
    os.chmod(target, 0o700)
    after = tree_usage(target)
    if after["files"] != 1:
        raise GateError("c1_target_prune_membership")
    return before, after


def cargo_command(evidence, target, label, args, timeout=900, output_limit=8 * MIB):
    command, stdout, stderr = run_command(label, [CARGO, *args], cargo_env(evidence, target),
                                          pathlib.Path("/tmp"), timeout=timeout, output_limit=output_limit)
    return command, stdout, stderr


def validate_metadata_closure(metadata, feature):
    packages = metadata.get("packages", [])
    forbidden = {"ureq", "rustls", "webpki", "rustls-webpki"}
    names = {package.get("name") for package in packages}
    pump = next((package for package in packages if package.get("name") == "pg-agent-pump"), None)
    if pump is None:
        raise GateError("c1_metadata_missing_pump")
    targets = {target.get("name"): target for target in pump.get("targets", [])}
    driver_req = targets.get("c1_contract_driver", {}).get("required-features")
    probe_req = targets.get("c1_ureq_probe", {}).get("required-features")
    if driver_req != ["gate-fake"] or probe_req != ["live-http"]:
        raise GateError("C1-STOP-TARGET-FEATURE-DRIFT:required_features")
    if feature == "gate-fake" and names & forbidden:
        raise GateError("C1-STOP-TARGET-FEATURE-DRIFT:gate_fake_dependency")
    return {"packages": len(packages), "driver_required_features": driver_req,
            "probe_required_features": probe_req, "forbidden_present": sorted(names & forbidden)}


def prepare_build(evidence):
    started = time.monotonic()
    sentinel = "prepare-no-sentinel"
    inputs = validate_static_inputs()
    entries, _frozen, _controls, binding = generate_universe()
    cache_before = validate_cargo_cache()
    cache_use = {"strategy": "direct_approved_cargo_home", "path": str(CARGO_CACHE),
                 "boundary": "Only exactly .global-cache, .package-cache, and .package-cache-mutate may differ or appear as mutable Cargo metadata; every other regular file must match path set, size, mode, and SHA-256 before/after, with all 125 locked crates explicitly validated"}
    static = static_audits()
    target = evidence / "target"
    mkdir_private(target)
    cargo_dir = evidence / "cargo"
    mkdir_private(cargo_dir)
    commands = []
    artifacts = {}

    def run_cargo(label, args, timeout=900, limit=8 * MIB):
        command, stdout, stderr = cargo_command(evidence, target, label, args, timeout, limit)
        scan_bytes(stdout, sentinel)
        scan_bytes(stderr, sentinel)
        private_write(cargo_dir / (label + ".stdout"), stdout)
        private_write(cargo_dir / (label + ".stderr"), stderr)
        require_command(command, label)
        commands.append(command)
        return stdout, stderr

    version_out, _ = run_cargo("cargo-version", ["--version"], timeout=30)
    rustc_cmd, rustc_out, rustc_err = run_command("rustc-version", [RUSTC, "--version"], base_env(evidence), pathlib.Path("/tmp"), timeout=30)
    require_command(rustc_cmd, "rustc_version")
    commands.append(rustc_cmd)
    if version_out.decode("utf-8", "replace").strip() != CARGO_VERSION_EXACT:
        raise Unverified("c1_toolchain_cargo_version")
    if rustc_out.decode("utf-8", "replace").strip() != RUSTC_VERSION_EXACT:
        raise Unverified("c1_toolchain_rustc_version")
    metadata_out, _ = run_cargo("metadata-gate-fake", ["metadata", "--manifest-path", WORKSPACE_MANIFEST,
        "--offline", "--locked", "--no-default-features", "--features", "gate-fake", "--format-version", "1"], timeout=120)
    metadata = strict_json(metadata_out, "cargo_metadata")
    artifacts["metadata_gate_fake"] = validate_metadata_closure(metadata, "gate-fake")
    tree_out, _ = run_cargo("tree-gate-fake", ["tree", "--manifest-path", WORKSPACE_MANIFEST,
        "-p", "pg-agent-pump", "--offline", "--locked", "--no-default-features", "--features", "gate-fake"], timeout=120)
    tree_text = tree_out.decode("utf-8", "replace").lower()
    if any(token in tree_text for token in ("ureq", "rustls", "webpki")):
        raise GateError("C1-STOP-TARGET-FEATURE-DRIFT:tree")
    test_out, _ = run_cargo("test-no-run-gate-fake", ["test", "--manifest-path", WORKSPACE_MANIFEST,
        "-p", "pg-agent-pump", "--test", "c1_contract_driver", "--no-run", "--no-default-features",
        "--features", "gate-fake", "--target", TARGET_TRIPLE, "--locked", "--offline", "--message-format=json"], timeout=900, limit=16 * MIB)
    arts = cargo_artifacts(test_out, "cargo_test_artifacts")
    driver_arts = [row for row in arts if row.get("target", {}).get("name") == "c1_contract_driver" and row.get("executable")]
    if len(driver_arts) != 1:
        raise GateError("c1_driver_artifact_not_unique")
    driver = pathlib.Path(driver_arts[0]["executable"])
    if not driver.is_file() or not os.access(driver, os.X_OK):
        raise GateError("c1_driver_not_executable")
    probe_arts = [row for row in arts if row.get("target", {}).get("name") == "c1_ureq_probe"]
    if probe_arts:
        raise GateError("C1-STOP-TARGET-FEATURE-DRIFT:gate_fake_probe_selected")
    live_bin_out, _ = run_cargo("check-live-http-bin", ["check", "--manifest-path", WORKSPACE_MANIFEST,
        "-p", "pg-agent-pump", "--bin", "pg-agent-pump", "--offline", "--locked", "--no-default-features",
        "--features", "live-http", "--target", TARGET_TRIPLE, "--message-format=json"], timeout=900, limit=16 * MIB)
    live_test_out, _ = run_cargo("check-live-http-tests", ["check", "--manifest-path", WORKSPACE_MANIFEST,
        "-p", "pg-agent-pump", "--offline", "--locked", "--no-default-features", "--features", "live-http",
        "--target", TARGET_TRIPLE, "--tests", "--message-format=json"], timeout=900, limit=16 * MIB)
    live_arts = cargo_artifacts(live_test_out, "cargo_live_artifacts")
    probe_count = sum(1 for row in live_arts if row.get("target", {}).get("name") == "c1_ureq_probe")
    driver_count = sum(1 for row in live_arts if row.get("target", {}).get("name") == "c1_contract_driver")
    if probe_count != 1 or driver_count != 0:
        raise GateError("C1-STOP-TARGET-FEATURE-DRIFT:live_target_selection")
    lib_out, lib_err = run_cargo("test-lib-gate-fake", ["test", "--manifest-path", WORKSPACE_MANIFEST,
        "-p", "pg-agent-pump", "--lib", "--offline", "--locked", "--no-default-features", "--features", "gate-fake",
        "--target", TARGET_TRIPLE],
        timeout=900, limit=8 * MIB)
    lib_text = (lib_out + lib_err).decode("utf-8", "replace")
    match = re.search(r"test result: ok\. (\d+) passed; (\d+) failed; (\d+) ignored", lib_text)
    if not match or tuple(int(x) for x in match.groups()) != (99, 0, 3):
        raise GateError("c1_lib_test_result")
    nm_cmd, nm_out, nm_err = run_command("driver-nm", ["/usr/bin/nm", "-gU", driver], base_env(evidence), pathlib.Path("/tmp"), timeout=30, output_limit=2 * MIB)
    require_command(nm_cmd, "driver_nm")
    otool_cmd, otool_out, otool_err = run_command("driver-otool", ["/usr/bin/otool", "-L", driver], base_env(evidence), pathlib.Path("/tmp"), timeout=30)
    require_command(otool_cmd, "driver_otool")
    commands.extend((nm_cmd, otool_cmd))
    lowered = nm_out.lower()
    driver_bytes = driver.read_bytes()
    forbidden_hits = [token for token in (b"ureq", b"rustls", b"webpki") if token in lowered or token in driver_bytes]
    if forbidden_hits:
        raise GateError("C1-STOP-TARGET-FEATURE-DRIFT:binary_closure")
    cache_after = validate_cargo_cache()
    high_water, retained = prune_target_to_driver(target, driver)
    driver_meta = file_record(driver)
    driver_source = (ROOT / "v25/rust/crates/pump/tests/c1_contract_driver.rs").read_text()
    b0_facts_emitted = all(token in driver_source for token in (
        "first_response_facts", "final_response_facts", "authorization_present", "max_tokens"))
    b0_boundary = ("driver source emits full response-facts/authorization/max_tokens fields; runtime typed equality is verified in replay"
                   if b0_facts_emitted else
                   "driver chain output lacks full response facts and authorization-presence evidence; candidate-blocking contract gap")
    semantic_keys = ("packages", "crate_files", "inventory_sha256", "semantic_identity_sha256", "mismatches")
    semantic_before = {k: cache_before[k] for k in semantic_keys}
    semantic_after = {k: cache_after[k] for k in semantic_keys}
    mutable_drift = cache_before.get("mutable_metadata") != cache_after.get("mutable_metadata")
    record = {"format": "v25-c1-build-record", "v": 1, "stage": "C1", "phase": "prepare",
              "outcome": "pass", "acceptance": False, "development": True,
              "duration_s": time.monotonic() - started, "evidence_dir": str(evidence),
              "input_identities": inputs, "scenario_binding": {"rows": binding["scenario_rows"],
              "scenario_target_binding": binding["scenario_target_binding"], "gap": binding["gap"],
              "executed_id_multiset_sha256": binding["executed_id_multiset_sha256"]},
              "static_audits": static,
              "driver": {"path": str(driver), "sha256": driver_meta["sha256"], "size": driver_meta["size"]},
              "target_closure": {"gate_fake_driver_selected": True, "gate_fake_probe_selected": False,
                                 "live_http_probe_artifacts": probe_count, "live_http_driver_artifacts": driver_count,
                                 "forbidden_in_gate_fake_dependency_closure": [],
                                 "forbidden_in_driver_binary_symbols": [],
                                 "cargo_tree_forbidden_absent": True,
                                 "plan_bare_cargo_test_tension": "bare cargo test executes the harness=false driver without argv and exits 2; this gate uses --lib plus --test c1_contract_driver --no-run and explicit driver invocation"},
              "fake_lifecycle_evidence": {"cargo_lib_test_result": {"passed": 99, "failed": 0, "ignored": 3},
                 "status": "pure deadline rows are ledger replay; separate fake_lifecycle rows execute real FakeTransport child processes; lib tests are supporting evidence only",
                 "meaning": "pure deadline rows are ledger replay; separate fake_lifecycle rows execute real FakeTransport child processes; lib tests are supporting evidence only"},
              "cargo_cache": {"home": str(CARGO_CACHE), "before": cache_before, "after": cache_after,
                              "before_after_equal": semantic_before == semantic_after,
                              "mutable_metadata_drift": mutable_drift, "use": cache_use},
              "toolchain": {"cargo": str(CARGO), "rustc": str(RUSTC), "target_triple": TARGET_TRIPLE,
                            "cargo_version": version_out.decode("utf-8", "replace").strip(),
                            "rustc_version": rustc_out.decode("utf-8", "replace").strip()},
              "commands": commands, "target_build_high_water": high_water, "target_retained": retained,
              "target_pruned_to_driver": True,
              "candidate_prerequisites": {"c1_build_profile.json": "missing_s9",
                                           "c1_identity_manifest.json": "missing_s9",
                                           "status": "development_only_not_candidate"},
              "b0_response_facts_coverage": {"source_fields_present": b0_facts_emitted, "boundary": b0_boundary},
              "boundaries": ["live-http compile/config check only; no network or provider runtime",
                              b0_boundary,
                              "deadline rows are pure ledger replay; separate fake_lifecycle rows execute real FakeTransport child processes"],
              "not_run": ["replay", "controls", "l2_candidate"]}
    if record["cargo_cache"]["before_after_equal"] is not True:
        raise GateError("C1-STOP-CARGO-CACHE:drift")
    record["evidence_modes"] = validate_evidence_modes(evidence)
    return record


def reference_ast_scan():
    tree = ast.parse(REFERENCE_PATH.read_bytes(), filename=str(REFERENCE_PATH))
    allowed = {"argparse", "datetime", "decimal", "hashlib", "json", "math", "pathlib", "re", "sys", "zoneinfo"}
    imports = []
    bad = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                root = alias.name.split(".")[0]
                imports.append(root)
                if root not in allowed:
                    bad.append(root)
        elif isinstance(node, ast.ImportFrom):
            root = (node.module or "").split(".")[0]
            imports.append(root)
            if root not in allowed or node.level:
                bad.append(root)
    if bad or any(name.startswith(("v15", "v24", "test_")) for name in imports):
        raise GateError("c1_reference_import_whitelist")
    return {"allowed": sorted(allowed), "observed": sorted(set(imports)), "sibling_gate_imports": []}


def static_audits():
    ast_scan = reference_ast_scan()
    transport = (ROOT / "v25/rust/crates/pump/src/provider/transport.rs").read_text()
    secret_match = re.search(r"pub struct Secret\(String\);", transport)
    derive_secret = re.search(r"#\[derive\(([^)]*)\)\]\s*pub struct Secret\(String\);", transport)
    derive_bad = bool(derive_secret and re.search(r"\b(Clone|Serialize)\b", derive_secret.group(1)))
    secret_ok = (bool(secret_match) and not derive_bad
                 and "impl Clone for Secret" not in transport and "Serialize for Secret" not in transport
                 and "impl std::fmt::Debug for Secret" in transport
                 and 'formatter.write_str("Secret(<redacted>)")' in transport
                 and "impl std::fmt::Display for Secret" not in transport
                 and "impl fmt::Display for Secret" not in transport)
    fake = (ROOT / "v25/rust/crates/pump/src/provider/fake.rs").read_text()
    secret_scan_ok = all(token in fake for token in ("scan_secret_boundaries", "hex_encode", "base64_encode", "PG_AGENT_C1_SENTINEL_SECRET"))
    provider_mod = (ROOT / "v25/rust/crates/pump/src/provider.rs").read_text()
    lib_rs = (ROOT / "v25/rust/crates/pump/src/lib.rs").read_text()
    cfg_ok = ('#[cfg(feature = "gate-fake")]\npub mod fake;' in provider_mod
              and '#[cfg(feature = "live-http")]\npub mod live;' in provider_mod
              and "compile_error!" in lib_rs)
    manifest_text = PUMP_MANIFEST.read_text()
    target_ok = ('name = "c1_contract_driver"' in manifest_text and 'required-features = ["gate-fake"]' in manifest_text
                 and 'name = "c1_ureq_probe"' in manifest_text and 'required-features = ["live-http"]' in manifest_text)
    if not secret_ok:
        raise GateError("c1_secret_type_scan")
    if not secret_scan_ok:
        raise GateError("c1_secret_source_scan")
    if not cfg_ok or not target_ok:
        raise GateError("c1_cfg_target_scan")
    return {"reference_ast": ast_scan, "secret_type": {"serialize_or_clone_absent": True,
            "debug_redacted": True, "display_absent": True},
            "secret_source_scan": {"raw_hex_base64": True}, "cfg": {"fake_gate_fake": True, "live_live_http": True, "features_mutually_exclusive": True},
            "targets": {"driver_required_gate_fake": True, "probe_required_live_http": True},
            "test_contracts_shim": "absent"}


def guard_canary(evidence):
    code = ("import socket,json\n"
            "s=socket.socket()\n"
            "try:\n"
            " s.settimeout(1);s.connect(('127.0.0.1',9));print(json.dumps({'result':'success'}))\n"
            "except OSError as e:\n"
            " print(json.dumps({'result':'error','errno':e.errno,'strerror':e.strerror}))\n")
    command, stdout, stderr = run_command("guard-canary", [sys.executable, "-c", code], base_env(evidence), pathlib.Path("/tmp"), timeout=15)
    require_command(command, "guard_canary")
    scan_bytes(stdout, "canary")
    row = strict_json(stdout.strip(), "guard_canary")
    if row.get("result") == "success":
        raise GateError("C1-STOP-GUARD-INEFFECTIVE")
    if row.get("errno") not in (errno.EPERM, errno.EACCES):
        raise Unverified("c1_guard_canary_inconclusive_errno_" + str(row.get("errno")))
    return {"result": "denied", "errno": row.get("errno"), "strerror": row.get("strerror"),
            "boundary": "unguarded-positive comparison is impossible inside an inherited deny-network outer sandbox; denial inside the formal guard is the positive effectiveness control",
            "command": command}


def run_reference_self_check(evidence, sentinel):
    env = base_env(evidence)
    command, stdout, stderr = run_command("reference-self-check", [UV, "run", "python", REFERENCE_PATH, "--self-check"],
                                          env, ROOT, timeout=120)
    streams = write_command_streams(evidence, "reference-self-check", stdout, stderr, sentinel)
    require_command(command, "reference_self_check")
    cleanup_uv_artifacts(evidence)
    report = strict_json(stdout.strip(), "reference_self_check")
    counts = report.get("counts", {})
    if (report.get("status") != "pass" or counts.get("frozen_total") != 55 or counts.get("frozen_passed") != 55
            or counts.get("controls_cases") != len(load_json(CONTROLS_PATH, "controls").get("cases", []))
            or counts.get("controls_executed") != counts.get("controls_cases")
            or counts.get("b0_chains_passed") != 2 or counts.get("b0_anchor_cases_passed") != 4):
        raise GateError("c1_reference_self_check")
    return {"report": report, "command": command, "streams": streams}


def poison_control(evidence, sentinel):
    env = base_env(evidence, sentinel)
    command, stdout, stderr = run_command("secret-poison-control", [sys.executable, __file__, "--internal-poison-child"],
                                          env, evidence / "tmp", timeout=15)
    if command["exit"] != 42 or b"poison_detected" not in stdout:
        raise GateError("c1_secret_poison_control_not_detected")
    scan_bytes(stdout, sentinel)
    scan_bytes(stderr, sentinel)
    return {"expected_fail_exit": 42, "raw_lower_upper_hex_base64_detected": True,
            "independent_needles": 4, "command": command}


def fake_child_write(path, rows):
    raw = b"".join(canonical_line(row) for row in rows)
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(path, flags, 0o600)
    with os.fdopen(fd, "wb") as stream:
        os.fchmod(stream.fileno(), 0o600)
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())


def mutate_fake_rows(rows, mode, sentinel):
    rows = copy.deepcopy(rows)
    by_id = {row["case_id"]: row for row in rows}
    if mode == "replay":
        return rows
    if mode == "drop_case":
        return rows[:-1]
    if mode == "extra_case":
        extra = copy.deepcopy(rows[-1])
        extra["case_id"] += ".extra"
        return rows + [extra]
    if mode == "flip_request_byte":
        target = by_id["c1.build.timeout.min_positive"]["output"]["prepared"]["request_bytes_hex"]
        replacement = "0" if target[0] != "0" else "1"
        by_id["c1.build.timeout.min_positive"]["output"]["prepared"]["request_bytes_hex"] = replacement + target[1:]
        return rows
    if mode == "negzero_to_zero":
        if by_id["quantize-01"]["output"] != "-0E-12":
            raise GateError("fake_child_negzero_source")
        by_id["quantize-01"]["output"] = "0E-12"
        return rows
    if mode == "leak_secret":
        by_id["c1.secret.full_chain_no_leak"]["output"]["error_note"] = sentinel
        return rows
    if mode == "join_fact_swap":
        row = by_id["c1.fake_lifecycle.baseline_completion"]["output"]
        row["helper_joins_present"] = ["fake-stderr", "fake-stdin"]
        return rows
    if mode == "ledger_join_fact_swap":
        row = by_id["c1.deadline.timely_completion_all_joined"]["output"]
        helper = row["helper_joins"]["resolver-1"]
        row["helper_joins"]["resolver-1"] = row["main_join"]
        row["main_join"] = helper
        return rows
    if mode == "lifecycle_debt_flip":
        row = by_id["c1.fake_lifecycle.join_timeout_residual_pipe"]["output"]
        row["join_timeout"] = False
        row["process_exit_required"] = False
        row["lifecycle_accounting"]["debt_retention_required"] = False
        row["lifecycle_accounting"]["qualification_release_allowed"] = True
        row["lifecycle_accounting"]["permit_return_allowed"] = True
        return rows
    if mode == "unknown_as_failure":
        output = by_id["provider.interpret.success"]["output"]
        if output.get("class") != "unknown":
            raise GateError("fake_child_unknown_source")
        output["class"] = "failure"
        return rows
    raise GateError("fake_child_unknown_mode")


def fake_child_main(args):
    rows = []
    for line in pathlib.Path(args.oracle_rows).read_bytes().splitlines():
        if line.strip():
            rows.append(strict_json(line, "fake_oracle_rows"))
    sentinel = os.environ.get(SENTINEL_ENV, "")
    rows = mutate_fake_rows(rows, args.fake_mode, sentinel)
    fake_child_write(args.output, rows)
    print(json.dumps({"status": "written", "mode": args.fake_mode}, sort_keys=True))
    return 0


def poison_child_main():
    sentinel = os.environ.get(SENTINEL_ENV, "")
    raw = sentinel.encode("utf-8")
    independent_needles = (raw, raw.hex().encode("ascii"), raw.hex().upper().encode("ascii"),
                           base64.b64encode(raw))
    found = 0
    for needle in independent_needles:
        try:
            scan_bytes(b"prefix" + needle + b"suffix", sentinel)
        except SecretDetected:
            found += 1
    if found == 4:
        print("poison_detected")
        return 42
    print("poison_missed")
    return 0


def harness_controls(evidence, sentinel):
    entries, frozen, _controls, _binding = generate_universe()
    ordered = list(entries)
    random.Random(0).shuffle(ordered)
    reference_rows = compute_reference_rows(ordered, frozen)
    oracle_raw = b"".join(canonical_line(row) for row in reference_rows)
    results = []
    expectations = {
        "replay": None,
        "flip_request_byte": "request_bytes_hex",
        "negzero_to_zero": "quantize-01",
        "leak_secret": "sentinel_detected",
        "drop_case": "missing_case",
        "extra_case": "extra_case",
        "join_fact_swap": "c1.fake_lifecycle.baseline_completion",
        "ledger_join_fact_swap": "c1.deadline.timely_completion_all_joined",
        "lifecycle_debt_flip": "c1.fake_lifecycle.join_timeout_residual_pipe",
        "unknown_as_failure": "provider.interpret.success",
    }
    harness_dir = evidence / "harness"
    mkdir_private(harness_dir)
    for mode, expected_token in expectations.items():
        mode_dir = harness_dir / mode
        mkdir_private(mode_dir)
        oracle = mode_dir / "oracle-rows.jsonl"
        private_write(oracle, oracle_raw, sentinel=sentinel)
        output = mode_dir / "fake-output.jsonl"
        env = base_env(evidence, sentinel)
        command, stdout, stderr = run_command("harness-" + mode, [sys.executable, __file__,
            "--internal-fake-child", "--fake-mode", mode, "--oracle-rows", oracle, "--output", output],
            env, evidence / "tmp", timeout=30)
        require_command(command, "harness_child_" + mode)
        raw = output.read_bytes()
        output_hash = sha256(raw)
        rejected = False
        reason = "accepted"
        try:
            scan_bytes(raw, sentinel)
            rust_rows, _raw = read_driver_output(output, sentinel)
            compare_universe(ordered, reference_rows, rust_rows)
        except SecretDetected:
            rejected = True
            reason = "sentinel_detected"
        except ComparisonFailure as exc:
            rejected = True
            reason = str(exc)
        if expected_token is None:
            if rejected:
                raise GateError("c1_harness_positive_rejected")
            accepted = True
        else:
            accepted = not rejected
            if not rejected or expected_token not in reason:
                raise GateError("c1_harness_negative_not_rejected:" + mode)
        quarantined = False
        if mode == "leak_secret" and output.exists():
            output.unlink()
            quarantined = True
        results.append({"mode": mode, "accepted": accepted, "rejected": rejected, "reason": reason,
                        "expected_token": expected_token, "output_sha256": output_hash,
                        "poisoned_output_quarantined_deleted": quarantined, "command": command})
    return {"positive": results[0], "negative": results[1:], "all_negative_rejected": True}


def secret_env_controls(evidence, build_record, sentinel):
    entries, frozen, _controls, _binding = generate_universe()
    secret_entries = [entry for entry in entries if entry["public"]["kind"] == "secret"]
    if len(secret_entries) != 10:
        raise GateError("c1_secret_control_count")
    secret_dir = evidence / "secret-controls"
    mkdir_private(secret_dir)
    input_path = secret_dir / "driver-input.jsonl"
    input_raw = b"".join(canonical_line(entry["public"]) for entry in secret_entries)
    private_write(input_path, input_raw, sentinel=sentinel)
    reference_rows = compute_reference_rows(secret_entries, frozen)
    reference_raw = b"".join(canonical_line(row) for row in reference_rows)
    private_write(secret_dir / "reference-output.jsonl", reference_raw, sentinel=sentinel)
    output_path = secret_dir / "driver-output.jsonl"
    command, stdout, stderr = run_command("secret-controls-driver", [build_record["driver"]["path"], input_path, output_path],
                                          base_env(evidence, sentinel), evidence / "tmp", timeout=30)
    write_command_streams(secret_dir, "driver", stdout, stderr, sentinel)
    require_command(command, "secret_controls_driver")
    rust_rows, _raw = read_driver_output(output_path, sentinel)
    reference = rows_by_id(reference_rows, "secret_reference")
    rust = rows_by_id(rust_rows, "secret_rust")
    if reference.keys() != rust.keys():
        raise ComparisonFailure("secret_control_case_set")
    classifications = {}
    for cid in sorted(reference):
        typed_equal(reference[cid]["output"], rust[cid]["output"], "$")
        output = rust[cid]["output"]
        classifications[cid] = {key: output.get(key) for key in (
            "artifact_count", "controlled_injection_present", "environment_leaks", "matches",
            "sentinel_present", "stripped_environment_keys") if key in output}
    bad_env = base_env(evidence, sentinel)
    bad_env["DEEPSEEK_API_KEY"] = "negative"
    try:
        validate_clean_env(bad_env)
    except GateError:
        negative_rejected = True
    else:
        negative_rejected = False
    if not negative_rejected:
        raise GateError("c1_environment_stripping_negative_control")
    return {"rows": len(secret_entries), "typed_equal": True, "classifications": classifications,
            "negative_control": "provider_key_in_controlled_env_rejected"}


def lifecycle_driver_controls(evidence, build_record, sentinel):
    entries, frozen, _controls, _binding = generate_universe()
    lifecycle_entries = [entry for entry in entries if entry["public"]["kind"] == "fake_lifecycle"]
    required_ids = {
        "c1.fake_lifecycle.baseline_completion",
        "c1.fake_lifecycle.delayed_completion",
        "c1.fake_lifecycle.no_completion_hang",
        "c1.fake_lifecycle.eof_no_output",
        "c1.fake_lifecycle.eof_partial_output",
        "c1.fake_lifecycle.foreign_ticket",
        "c1.fake_lifecycle.foreign_epoch",
        "c1.fake_lifecycle.join_timeout_residual_pipe",
    }
    actual_ids = {entry["public"]["case_id"] for entry in lifecycle_entries}
    if actual_ids != required_ids:
        raise GateError("c1_fake_lifecycle_case_set")
    lifecycle_dir = evidence / "fake-lifecycle-controls"
    mkdir_private(lifecycle_dir)
    input_path = lifecycle_dir / "driver-input.jsonl"
    input_raw = b"".join(canonical_line(entry["public"]) for entry in lifecycle_entries)
    private_write(input_path, input_raw, sentinel=sentinel)
    reference_rows = compute_reference_rows(lifecycle_entries, frozen)
    private_write(lifecycle_dir / "reference-output.jsonl",
                  b"".join(canonical_line(row) for row in reference_rows), sentinel=sentinel)
    output_path = lifecycle_dir / "driver-output.jsonl"
    command, stdout, stderr = run_command("fake-lifecycle-driver", [build_record["driver"]["path"], input_path, output_path],
                                          base_env(evidence, sentinel), evidence / "tmp", timeout=60)
    write_command_streams(lifecycle_dir, "driver", stdout, stderr, sentinel)
    require_command(command, "fake_lifecycle_driver")
    rust_rows, _raw = read_driver_output(output_path, sentinel)
    reference = rows_by_id(reference_rows, "fake_lifecycle_reference")
    rust = rows_by_id(rust_rows, "fake_lifecycle_rust")
    if reference.keys() != rust.keys():
        raise ComparisonFailure("fake_lifecycle_case_set")
    key_evidence = {}
    for cid in sorted(reference):
        typed_equal(reference[cid]["output"], rust[cid]["output"], "$")
        output = rust[cid]["output"]
        key_evidence[cid] = {key: output.get(key) for key in (
            "transport_result", "uncertainty", "write_evidence", "completion", "expired_at_phase",
            "foreign_facts_ignored", "handle_facts_complete", "join_timeout", "process_exit_required",
            "shutdown_present", "authorization_present")}
        key_evidence[cid]["lifecycle_accounting"] = output.get("lifecycle_accounting")
        key_evidence[cid]["response"] = output.get("response")
    return {"rows": len(lifecycle_entries), "typed_equal": True,
            "execution": "real FakeTransport child processes through send_with_clock; distinct from pure DeadlineLedger rows",
            "case_ids": sorted(actual_ids), "key_evidence": key_evidence,
            "negative_mutation_control": "harness lifecycle_debt_flip plus join_fact_swap"}


def oxcl_controls(evidence, build_record, sentinel):
    duplicate = evidence / "oxcl-probe"
    private_write(duplicate, b"first\n", sentinel=sentinel)
    try:
        private_write(duplicate, b"second\n", sentinel=sentinel)
    except EvidenceError:
        evidence_oxcl = True
    else:
        evidence_oxcl = False
    probe_dir = evidence / "driver-oxcl"
    mkdir_private(probe_dir)
    input_path = probe_dir / "input.jsonl"
    private_write(input_path, canonical_line({"case_id": "oxcl.byte", "family": "CONTROL", "kind": "byte", "input": {"x": 1}}), sentinel=sentinel)
    output_path = probe_dir / "output.jsonl"
    private_write(output_path, b"", sentinel=sentinel)
    command, stdout, stderr = run_command("driver-oxcl", [build_record["driver"]["path"], input_path, output_path],
                                          base_env(evidence, sentinel), evidence / "tmp", timeout=20)
    scan_bytes(stdout, sentinel)
    scan_bytes(stderr, sentinel)
    driver_oxcl = command["exit"] != 0 and output_path.read_bytes() == b""
    if not evidence_oxcl or not driver_oxcl:
        raise GateError("c1_oxcl_control")
    return {"evidence_write_duplicate_rejected": evidence_oxcl, "driver_output_preexisting_rejected": driver_oxcl,
            "driver_exit": command["exit"]}


def classify_v25_files():
    skip_parts = {"__pycache__", ".pgdata", ".venv", "node_modules", "target"}
    include = []
    exclude = []
    for item in (ROOT / "v25").rglob("*"):
        rel = item.relative_to(ROOT).as_posix()
        parts = set(item.relative_to(ROOT).parts)
        if item.is_symlink():
            raise GateError("c1_v25_symlink")
        if not item.is_file():
            continue
        if item.name == ".DS_Store":
            exclude.append({"path": rel, "reason": "platform noise"})
        elif parts & skip_parts:
            exclude.append({"path": rel, "reason": "generated/cache directory"})
        elif rel == "v25/gate/c1_identity_manifest.json":
            exclude.append({"path": rel, "reason": "anti-self-reference candidate manifest"})
        else:
            include.append({"path": rel, "size": item.stat().st_size, "sha256": sha_file(item)})
    include.sort(key=lambda row: row["path"])
    exclude.sort(key=lambda row: row["path"])
    return {"include": include, "exclude": exclude,
            "classification_complete": len(include) + len(exclude) > 0,
            "include_sha256": sha256(canonical_bytes(include))}


def git_text(args):
    proc = subprocess.run(["git", *args], cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          timeout=20, env={"PATH": "/usr/bin:/bin"})
    if proc.returncode != 0:
        raise GateError("c1_git_read_failed")
    return proc.stdout.decode("utf-8", "replace")


def porcelain_v25():
    proc = subprocess.run(["git", "status", "--porcelain=v1", "-z", "--untracked-files=all", "--", "v25"],
                          cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=20,
                          env={"PATH": "/usr/bin:/bin"})
    rows = []
    fields = proc.stdout.decode("utf-8", "replace").split("\0")
    for field in fields:
        if len(field) >= 4:
            rows.append({"status": field[:2], "path": field[3:]})
    return rows


def commit_rows():
    revs = git_text(["rev-list", "--reverse", BASE_COMMIT + "..HEAD"]).splitlines()
    rows = []
    for rev in [x for x in revs if x]:
        raw = git_text(["show", "--pretty=format:%P", "--raw", "--abbrev=40", "--no-renames", rev])
        lines = raw.splitlines()
        parents = lines[0].split() if lines else []
        entries = []
        for line in lines[1:]:
            if not line.startswith(":") or "\t" not in line:
                continue
            meta, path = line[1:].split("\t", 1)
            fields = meta.split()
            if len(fields) != 5:
                continue
            entries.append({"path": path, "old_mode": fields[0], "new_mode": fields[1],
                            "old_blob": fields[2], "new_blob": fields[3], "status": fields[4]})
        rows.append({"id": rev, "parents": parents, "paths": sorted(entry["path"] for entry in entries),
                     "entries": sorted(entries, key=lambda entry: entry["path"])})
    return rows



def validate_owner_signoff_text():
    text = (ROOT / "docs/plans/v25-m1-c1-provider-history-pricing-plan-2026-11-28.md").read_text()
    required = {
        "post_ureq_signoff_accepted": "POST-C1-UREQ-SIGNOFF / ACCEPTED",
        "base_commit": "6efa7e83dfe2c3fed3bc7ab8e1c10cd48b00218c",
        "branch": "v25/m1-c1-2026-11-28",
        "max_wip": "MAX_WIP=2",
        "commit_order": "ureq probe **不独立 commit，并入 WIP1**",
        "closeout_budget": "另加 1 个 closeout commit",
        "no_push": "push | 不授权",
    }
    present = {name: needle in text for name, needle in required.items()}
    return {"valid": all(present.values()), "required_text_present": present,
            "binding_type": "pinned plan appendix textual owner-authorization binding; not cryptographic signature verification"}

def source_control_state():
    head = git_text(["rev-parse", "HEAD"]).strip()
    branch = git_text(["branch", "--show-current"]).strip()
    ancestor = subprocess.run(["git", "merge-base", "--is-ancestor", BASE_COMMIT, "HEAD"], cwd=ROOT).returncode == 0
    index = git_text(["diff", "--cached", "--name-only"]).splitlines()
    private_ok = True
    try:
        validate_static_inputs()
    except GateError:
        private_ok = False
    return {"branch": branch, "head": head, "base": BASE_COMMIT, "base_is_ancestor": ancestor,
            "wip_commits": commit_rows(), "index_entries": [x for x in index if x],
            "v25_dirty": porcelain_v25(), "private_inputs_ok": private_ok,
            "owner_signoff": validate_owner_signoff_text(),
            "manifest_present": (ROOT / "v25/gate/c1_identity_manifest.json").is_file()}


def evaluate_source_control(state):
    rules = {}
    rules["R1"] = state["branch"] == BRANCH and state["base_is_ancestor"]
    wips = state["wip_commits"]
    chain_ok = bool(wips) and wips[0]["parents"] == [BASE_COMMIT]
    for before, after in zip(wips, wips[1:]):
        chain_ok = chain_ok and after["parents"] == [before["id"]]
    rules["R2"] = 1 <= len(wips) <= 2 and chain_ok and all(len(row["parents"]) == 1 for row in wips)
    authorized_chain = [BASE_COMMIT] + [row["id"] for row in wips]
    rules["R3"] = state["head"] in authorized_chain
    rules["R4"] = bool(wips) and set(wips[0]["paths"]) == WIP1_PATHS
    wip2_shape = False
    if len(wips) >= 2 and set(wips[1]["paths"]) == WIP2_PATHS:
        entries = wips[1].get("entries", [])
        blobs = [entry.get("new_blob", "") for entry in entries]
        wip2_shape = (len(entries) == len(WIP2_PATHS)
                      and {entry.get("path") for entry in entries} == WIP2_PATHS
                      and all(entry.get("status") == "A" and entry.get("old_mode") == "000000"
                              and entry.get("new_mode") == "100644"
                              and entry.get("old_blob") == "0" * 40
                              and re.fullmatch(r"[0-9a-f]{40}", entry.get("new_blob", ""))
                              and entry.get("new_blob") != "0" * 40 for entry in entries)
                      and len(set(blobs)) == len(blobs))
    rules["R5"] = wip2_shape
    union = set().union(*(set(row["paths"]) for row in wips)) if wips else set()
    rules["R6"] = union == set(WIP1_PATHS | WIP2_PATHS) if len(wips) >= 2 else False
    rules["R7"] = not state["index_entries"]
    generated_cache = lambda path: path == "v25/rust/target" or path.startswith("v25/rust/target/")
    source_dirty = [row for row in state["v25_dirty"] if not generated_cache(row["path"])]
    rules["R8"] = all(row["path"] in AUTHORIZED_PATHS for row in source_dirty)
    rules["R9"] = bool(state["private_inputs_ok"]) and bool(state.get("owner_signoff", {}).get("valid"))
    return rules


def source_control_scaffolding():
    def add_entries(paths, first_blob):
        return [{"path": path, "old_mode": "000000", "new_mode": "100644",
                 "old_blob": "0" * 40, "new_blob": first_blob + format(index, "x") + "f" * (39 - len(first_blob)),
                 "status": "A"} for index, path in enumerate(paths)]
    w2_entries = add_entries(sorted(WIP2_PATHS), "a")
    valid = {"branch": BRANCH, "head": "w2", "base": BASE_COMMIT, "base_is_ancestor": True,
             "wip_commits": [{"id": "w1", "parents": [BASE_COMMIT], "paths": sorted(WIP1_PATHS), "entries": []},
                             {"id": "w2", "parents": ["w1"], "paths": sorted(WIP2_PATHS), "entries": w2_entries}],
             "index_entries": [], "v25_dirty": [], "private_inputs_ok": True,
             "owner_signoff": {"valid": True}, "manifest_present": True}
    base_rules = evaluate_source_control(valid)
    negatives = {}
    mutations = {
        "R1": lambda s: s.update(branch="wrong"),
        "R2": lambda s: s.update(wip_commits=s["wip_commits"] + [{"id": "w3", "parents": ["w2"], "paths": []}]),
        "R3": lambda s: s.update(head="outside"),
        "R4": lambda s: s["wip_commits"][0].update(paths=[]),
        "R5": lambda s: s["wip_commits"][1]["entries"][0].update(status="M", old_mode="100644"),
        "R5_blob": lambda s: s["wip_commits"][1]["entries"][0].update(new_blob="not-a-git-blob"),
        "R6": lambda s: s["wip_commits"][1].update(paths=sorted(WIP2_PATHS) + ["extra"]),
        "R7": lambda s: s.update(index_entries=["staged"]),
        "R8": lambda s: s.update(v25_dirty=[{"path": "v25/unauthorized", "status": "??"}]),
        "R9": lambda s: s.update(private_inputs_ok=False),
        "R9_signoff_text": lambda s: s.update(owner_signoff={"valid": False}),
    }
    negative_ok = True
    for rule, mutate in mutations.items():
        state = copy.deepcopy(valid)
        mutate(state)
        result = evaluate_source_control(state)
        evaluated_rule = "R9" if rule == "R9_signoff_text" else "R5" if rule == "R5_blob" else rule
        negatives[rule] = not result[evaluated_rule]
        negative_ok = negative_ok and not result[evaluated_rule]
    actual_state = source_control_state()
    actual_rules = evaluate_source_control(actual_state)
    required_development = all(actual_rules[rule] for rule in ("R1", "R7", "R8", "R9"))
    if not required_development or not all(base_rules.values()) or not negative_ok:
        raise GateError("c1_source_control_scaffold")
    return {"synthetic_valid_rules": base_rules, "negative_controls": negatives,
            "owner_signoff_binding": actual_state["owner_signoff"],
            "actual_rules": actual_rules, "actual_candidate_ready": all(actual_rules.values()) and actual_state["manifest_present"],
            "actual_boundary": "WIP1/WIP2 candidate commits and S9 identity manifest are absent in S8 development; R2-R6 are evaluated but cannot be candidate-complete",
            "actual_state_summary": {"branch": actual_state["branch"], "head": actual_state["head"],
                "wip_commit_count": len(actual_state["wip_commits"]), "index_entries": len(actual_state["index_entries"]),
                "v25_dirty_count": len(actual_state["v25_dirty"])}}


def identity_snapshot(label):
    classification = classify_v25_files()
    inputs = validate_static_inputs()
    state = source_control_state()
    manifest_path = ROOT / "v25/gate/c1_identity_manifest.json"
    snapshot = {"label": label, "head": state["head"], "branch": state["branch"],
                "index_entries": state["index_entries"], "worktree_v25": state["v25_dirty"],
                "v25_classification_sha256": classification["include_sha256"],
                "manifest_input_bytes": inputs,
                "semantic_inputs": semantic_input_records(),
                "candidate_manifest_bytes": file_record(manifest_path) if manifest_path.is_file() else {"present": False},
                "candidate_manifest_present": state["manifest_present"]}
    material = dict(snapshot)
    material.pop("label")
    snapshot["snapshot_sha256"] = sha256(canonical_bytes(material))
    return snapshot


def controls_phase(evidence, build_record, candidate=False):
    started = time.monotonic()
    sentinel = sentinel_for(evidence, "controls")
    inputs = validate_static_inputs()
    canary = guard_canary(evidence)
    poison = poison_control(evidence, sentinel)
    reference = run_reference_self_check(evidence, sentinel)
    static = static_audits()
    entries, _frozen, _controls_doc, binding = generate_universe()
    harness = harness_controls(evidence, sentinel)
    oxcl = oxcl_controls(evidence, build_record, sentinel)
    secret_controls = secret_env_controls(evidence, build_record, sentinel)
    lifecycle_controls = lifecycle_driver_controls(evidence, build_record, sentinel)
    source_control = source_control_scaffolding()
    snap1 = identity_snapshot("controls-a")
    snap2 = identity_snapshot("controls-b")
    snapshots_equal = snap1["snapshot_sha256"] == snap2["snapshot_sha256"]
    if not snapshots_equal:
        raise GateError("C1-STOP-IDENTITY-INCOMPLETE:controls_snapshot_drift")
    if candidate and not source_control["actual_candidate_ready"]:
        raise Unverified("c1_source_control_candidate_incomplete")
    controlled_env = base_env(evidence, sentinel)
    env_control = {"controlled_sentinel_present": controlled_env.get(SENTINEL_ENV) == sentinel,
                   "provider_pg_keys_absent": not any(key != SENTINEL_ENV and provider_or_pg_key(key) for key in controlled_env),
                   "secret_control_rows": sum(1 for entry in entries if entry["public"]["kind"] == "secret"),
                   "driver_secret_rows": secret_controls}
    modes = validate_evidence_modes(evidence)
    scan = scan_evidence(evidence, sentinel)
    b0_coverage = build_record.get("b0_response_facts_coverage", {})
    b0_missing = not b0_coverage.get("source_fields_present")
    blocking_gaps = []
    if b0_missing:
        blocking_gaps.append("B0 chain output lacks full response facts and authorization-presence evidence")
    prerequisite_status = "validated_for_candidate" if candidate else "UNVERIFIED for candidate in S8"
    record = {"format": "v25-c1-controls-receipt", "v": 1, "stage": "C1", "phase": "controls",
              "outcome": "pass", "acceptance": False, "development": True,
              "duration_s": time.monotonic() - started, "input_identities": inputs,
              "guard_canary": canary, "secret_poison_control": poison,
              "reference_self_check": reference["report"]["counts"],
              "reference_execution": "self-check subprocess plus guarded in-process import for row oracle",
              "static_audits": static, "scenario_binding": {"rows": binding["scenario_rows"],
              "scenario_target_binding": binding["scenario_target_binding"], "gap": binding["gap"]},
              "harness_fake_child": harness, "oxcl": oxcl,
              "environment_stripping": env_control,
              "source_control": source_control, "identity_snapshots_equal": snapshots_equal,
              "identity_snapshot_sha256": snap1["snapshot_sha256"],
              "target_closure": build_record["target_closure"],
              "fake_lifecycle_evidence": {"status": "implemented controlled driver replay",
                  "positive": lifecycle_controls,
                  "lib_tests": build_record["fake_lifecycle_evidence"],
                  "meaning": "pure deadline rows are ledger replay; separate fake_lifecycle rows execute real FakeTransport child processes; cargo lib tests are supporting evidence only"},
              "evidence_modes": modes, "secret_scan": scan,
              "candidate_prerequisites": {"c1_build_profile.json": "present" if candidate else "missing_s9",
                                           "c1_identity_manifest.json": "present" if candidate else "missing_s9",
                                           "status": prerequisite_status},
              "candidate_blocking_gaps": blocking_gaps,
              "plan_command_tension": build_record["target_closure"]["plan_bare_cargo_test_tension"]}
    return record


def sentinel_for(evidence, phase):
    return "C1-GATE-SENTINEL-" + sha256((str(evidence) + ":" + phase).encode())[:32]


def validate_candidate_profile(path):
    if not path.is_file():
        raise Unverified("c1_candidate_prerequisite_missing:c1_build_profile.json")
    doc = load_json(path, "c1_build_profile")
    if doc.get("format") != "v25-c1-build-profile" or doc.get("v") != 1:
        raise GateError("c1_build_profile_format")
    required = {"cargo": str(CARGO), "rustc": str(RUSTC), "cargo_home": str(CARGO_CACHE),
                "target_triple": TARGET_TRIPLE, "cargo_version": CARGO_VERSION_EXACT,
                "rustc_version": RUSTC_VERSION_EXACT,
                "gate_fake_features": "gate-fake", "live_http_features": "live-http"}
    for key, value in required.items():
        if doc.get(key) != value:
            raise GateError("c1_build_profile_drift:" + key)
    if doc.get("source_file_family_mapping") != dict(FAMILY_BY_FILE):
        raise GateError("c1_build_profile_drift:source_file_family_mapping")
    signoff = doc.get("post_c1_ureq_signoff")
    if not isinstance(signoff, dict) or signoff.get("status") != "ACCEPTED":
        raise GateError("c1_build_profile_signoff")
    expected_signoff = {"probe_source_sha256": UREQ_PROBE_SHA256, "review_sha256": UREQ_REVIEW_SHA256,
                        "review_path": "docs/reviews/v25-m1-c1-ureq-probe-2026-11-28.md",
                        "boundary": "compile-only; no real network, no provider runtime, no M1 acceptance"}
    for key, value in expected_signoff.items():
        if signoff.get(key) != value:
            raise GateError("c1_build_profile_signoff:" + key)
    return doc


def validate_identity_manifest(path):
    if not path.is_file():
        raise Unverified("c1_candidate_prerequisite_missing:c1_identity_manifest.json")
    doc = load_json(path, "c1_identity_manifest")
    if doc.get("format") != "v25-c1-identity-manifest" or doc.get("v") != 1:
        raise GateError("c1_identity_manifest_format")
    current = classify_v25_files()
    include = sorted(doc.get("include", []), key=lambda row: row.get("path", ""))
    exclude = sorted(doc.get("exclude", []), key=lambda row: row.get("path", ""))
    if include != current["include"]:
        raise GateError("C1-STOP-IDENTITY-INCOMPLETE:include_drift")
    if exclude != current["exclude"]:
        raise GateError("C1-STOP-IDENTITY-INCOMPLETE:exclude_drift")
    if doc.get("semantic_inputs") != semantic_input_records():
        raise GateError("C1-STOP-IDENTITY-INCOMPLETE:semantic_input_drift")
    cache = validate_cargo_cache()
    manifest_cache = doc.get("cargo_cache")
    if not isinstance(manifest_cache, dict) or manifest_cache.get("path") != str(CARGO_CACHE):
        raise GateError("C1-STOP-IDENTITY-INCOMPLETE:cargo_cache_drift")
    semantic_keys = ("packages", "crate_files", "inventory_sha256", "semantic_identity_sha256",
                     "mismatches", "mutable_metadata_boundary")
    for key in semantic_keys:
        if manifest_cache.get(key) != cache.get(key):
            raise GateError("C1-STOP-IDENTITY-INCOMPLETE:cargo_cache_drift")
    if doc.get("scenario_target_binding") != "unbound:test_contracts.py" or doc.get("gap") != "GAP-SCENARIO-TARGET":
        raise GateError("C1-STOP-IDENTITY-INCOMPLETE:scenario_boundary")
    if doc.get("tzif_meta") != load_json(TZIF_META_PATH, "tzif_meta"):
        raise GateError("C1-STOP-TZIF-SOURCE:manifest_meta_drift")
    provenance = load_json(TZIF_META_PATH, "tzif_meta").get("archive_provenance", {})
    if (provenance.get("archive_sha256") != "c1ddd0bbd7941210bc6c8dd20a97bffd160a1fc76cb618cef404e8fee7c0f3d2"
            or provenance.get("member_sha256") != TZIF_SHA256):
        raise GateError("C1-STOP-TZIF-SOURCE:archive_provenance")
    return doc


def l2_phase(evidence):
    started = time.monotonic()
    profile = validate_candidate_profile(ROOT / "v25/gate/c1_build_profile.json")
    manifest = validate_identity_manifest(ROOT / "v25/gate/c1_identity_manifest.json")
    sentinel = sentinel_for(evidence, "l2")
    snapshots = []
    snapshots.append(identity_snapshot("before_seed0"))
    build_record = prepare_build(evidence)
    write_json(evidence / "build-record.json", build_record, sentinel=sentinel)
    controls_record = controls_phase(evidence, build_record, candidate=True)
    if controls_record["candidate_blocking_gaps"]:
        raise GateError("c1_candidate_blocking_gap")
    seed_results = []
    for index, seed in enumerate((0, 25)):
        result = execute_replay(evidence, build_record, seed, sentinel)
        seed_results.append(result)
        snapshots.append(identity_snapshot("after_seed" + str(seed)))
        if index == 0:
            snapshots.append(identity_snapshot("before_seed25"))
    if len(set(row["snapshot_sha256"] for row in snapshots)) != 1:
        raise GateError("C1-STOP-IDENTITY-INCOMPLETE:snapshot_drift")
    if seed_results[0]["output_hashes"] != seed_results[1]["output_hashes"]:
        raise ComparisonFailure("seed_order_invariance")
    scan_evidence(evidence, sentinel)
    validate_evidence_modes(evidence)
    family_counts = seed_results[0]["summary"]["comparison"]["family_counts"]
    acceptance = all(count > 0 for count in family_counts.values()) and len(seed_results) == 2
    if not acceptance:
        raise GateError("c1_acceptance_guard")
    duration = time.monotonic() - started
    base_usage = tree_usage(evidence)
    retained_target = build_record["target_retained"]["logical_bytes"]
    high_water_target = build_record["target_build_high_water"]["logical_bytes"]
    record = {"format": "v25-c1-receipt", "v": 1, "stage": "C1", "phase": "l2",
            "outcome": "pass", "acceptance": True, "duration_s": duration,
            "evidence_bytes": base_usage, "evidence_peak_bound_bytes": 0,
            "receipt_projected_bytes": 0,
            "seeds": [0, 25], "seed_results": seed_results,
            "controls": controls_record,
            "identity_snapshots": snapshots, "build_profile_sha256": sha_file(ROOT / "v25/gate/c1_build_profile.json"),
            "identity_manifest_sha256": sha_file(ROOT / "v25/gate/c1_identity_manifest.json"),
            "scenario_target_binding": "unbound:test_contracts.py", "gap": "GAP-SCENARIO-TARGET",
            "live_http_boundary": "compile/config/target-selection only; no real provider, no network, no PostgreSQL",
            "tzif_boundary": "host-derived carrier deviation recorded; pinned carrier/meta bytes are semantic inputs",
            "synthetic_oracle": "reference_only"}
    for _ in range(4):
        receipt_bytes = len(canonical_line(record))
        final_usage = dict(base_usage)
        final_usage["files"] += 1
        final_usage["logical_bytes"] += receipt_bytes
        final_usage["allocated_bytes"] += ((receipt_bytes + 511) // 512) * 512
        peak = high_water_target + max(0, final_usage["logical_bytes"] - retained_target)
        changed = (record["evidence_bytes"] != final_usage or record["receipt_projected_bytes"] != receipt_bytes
                   or record["evidence_peak_bound_bytes"] != peak)
        record["evidence_bytes"] = final_usage
        record["receipt_projected_bytes"] = receipt_bytes
        record["evidence_peak_bound_bytes"] = peak
        if not changed:
            break
    if duration > L2_TIME_BUDGET_S or record["evidence_peak_bound_bytes"] > L2_EVIDENCE_BUDGET:
        raise GateError("c1_l2_budget")
    return record


def parse_args(argv):
    parser = argparse.ArgumentParser(description="v25 M1 C1 contract gate")
    parser.add_argument("--phase", choices=("prepare", "replay", "controls", "l2"))
    parser.add_argument("--evidence-dir")
    parser.add_argument("--build-record")
    parser.add_argument("--seed", type=int, choices=(0, 25), default=None)
    parser.add_argument("--seeds")
    parser.add_argument("--internal-fake-child", action="store_true")
    parser.add_argument("--fake-mode", choices=("replay", "flip_request_byte", "negzero_to_zero", "leak_secret",
                                                "drop_case", "extra_case", "join_fact_swap", "ledger_join_fact_swap", "lifecycle_debt_flip", "unknown_as_failure"))
    parser.add_argument("--oracle-rows")
    parser.add_argument("--output")
    parser.add_argument("--internal-poison-child", action="store_true")
    return parser.parse_args(argv)


def write_failure(evidence, phase, outcome, exc):
    try:
        failure = {"format": "v25-c1-failure", "v": 1, "phase": phase, "outcome": outcome,
                   "acceptance": False, "error_type": type(exc).__name__,
                   "error": str(exc)[:800] if not isinstance(exc, SecretDetected) else "sentinel_detected"}
        scan_text(failure["error"], sentinel_for(evidence, phase))
        private_write(evidence / "failure.json", canonical_line(failure))
    except Exception:
        pass


def ensure_guarded_public(argv):
    token = str(os.getpid())
    if os.environ.get("PG_AGENT_C1_GUARD_TOKEN") == token:
        return
    env = dict(os.environ)
    env["PG_AGENT_C1_GUARD_TOKEN"] = token
    executable = pathlib.Path(__file__).resolve()
    command = ["/usr/bin/sandbox-exec", "-f", str(GUARD_PATH), sys.executable, str(executable), *argv]
    os.execvpe(command[0], command, env)


def main(argv=None):
    if argv is None:
        argv = sys.argv[1:]
    args = parse_args(argv)
    if args.internal_poison_child:
        forbidden = any((args.phase, args.evidence_dir, args.build_record, args.oracle_rows, args.output,
                         args.seed is not None, args.seeds is not None))
        if forbidden:
            print("internal_arg_rejected", file=sys.stderr)
            return 2
        return poison_child_main()
    if args.internal_fake_child:
        forbidden = any((args.phase, args.evidence_dir, args.build_record, args.seeds, args.seed is not None))
        if forbidden or not args.fake_mode or not args.oracle_rows or not args.output:
            print("internal_arg_rejected", file=sys.stderr)
            return 2
        try:
            return fake_child_main(args)
        except Exception as exc:
            print("fake_child_error:" + type(exc).__name__, file=sys.stderr)
            return 1
    if not args.phase or not args.evidence_dir:
        print("public phase and evidence-dir are required", file=sys.stderr)
        return 2
    ensure_guarded_public(argv)
    env_evidence = os.environ.get(EVIDENCE_ENV)
    if env_evidence != args.evidence_dir:
        print(json.dumps({"outcome": "unverified", "reason": "evidence_env_coupling"}), file=sys.stderr)
        return 2
    seeds_env = os.environ.get(SEEDS_ENV)
    if args.phase == "l2":
        if seeds_env != "0,25" or args.seeds != "0,25":
            print(json.dumps({"outcome": "unverified", "reason": "seeds_env_coupling"}), file=sys.stderr)
            return 2
        if args.seed is not None:
            print(json.dumps({"outcome": "unverified", "reason": "single_seed_forbidden_l2"}), file=sys.stderr)
            return 2
    elif seeds_env is not None or args.seeds is not None:
        print(json.dumps({"outcome": "unverified", "reason": "seeds_env_forbidden"}), file=sys.stderr)
        return 2
    if args.phase == "replay" and args.seed is None:
        print(json.dumps({"outcome": "unverified", "reason": "seed_required"}), file=sys.stderr)
        return 2
    if args.phase in ("prepare", "controls") and args.seed is not None:
        print(json.dumps({"outcome": "unverified", "reason": "seed_forbidden_phase"}), file=sys.stderr)
        return 2
    if args.phase in ("prepare", "l2") and args.build_record is not None:
        print(json.dumps({"outcome": "unverified", "reason": "build_record_forbidden_phase"}), file=sys.stderr)
        return 2
    if args.phase in ("replay", "controls") and args.build_record is None:
        print(json.dumps({"outcome": "unverified", "reason": "build_record_required"}), file=sys.stderr)
        return 2
    evidence = None
    started = time.monotonic()
    try:
        evidence = create_evidence_dir(args.evidence_dir)
        sentinel = sentinel_for(evidence, args.phase)
        if args.phase == "prepare":
            record = prepare_build(evidence)
            receipt_name = "build-record.json"
        elif args.phase == "replay":
            build_record = load_build_record(args.build_record)
            result = execute_replay(evidence, build_record, args.seed, sentinel)
            modes = validate_evidence_modes(evidence)
            scan = scan_evidence(evidence, sentinel)
            record = {"format": "v25-c1-replay-receipt", "v": 1, "stage": "C1", "phase": "replay",
                      "outcome": "pass", "acceptance": False, "development": True,
                      "duration_s": time.monotonic() - started, "seed": args.seed,
                      "rows": result["rows"], "comparison": result["summary"]["comparison"],
                      "input_sha256": result["input"]["sha256"], "output_sha256": result["summary"]["output_sha256"],
                      "reference_execution": result["summary"]["reference_execution"],
                      "scenario_target_binding": result["summary"]["scenario_target_binding"],
                      "gap": result["summary"]["gap"], "evidence_modes": modes, "secret_scan": scan,
                      "deadline_execution_boundary": result["summary"]["deadline_execution_boundary"],
                      "b0_response_facts_boundary": result["summary"]["b0_response_facts_boundary"],
                      "candidate_prerequisites": {"c1_build_profile.json": "missing_s9",
                                                   "c1_identity_manifest.json": "missing_s9",
                                                   "status": "UNVERIFIED for candidate in S8"}}
            receipt_name = "receipt.json"
        elif args.phase == "controls":
            record = controls_phase(evidence, load_build_record(args.build_record))
            receipt_name = "receipt.json"
        else:
            record = l2_phase(evidence)
            receipt_name = "c1_receipt.json"
        receipt_path = evidence / receipt_name
        meta = write_receipt(receipt_path, record, sentinel)
        print(json.dumps({"outcome": "pass", "phase": args.phase, "acceptance": record["acceptance"],
                          "receipt": str(receipt_path), "receipt_sha256": meta["sha256"],
                          "rows": record.get("rows", record.get("comparison", {}).get("compared")),
                          "seconds": time.monotonic() - started}, sort_keys=True))
        return 0
    except SecretDetected as exc:
        if evidence is not None:
            write_failure(evidence, args.phase, "fail", exc)
        print(json.dumps({"outcome": "fail", "exit": 1, "error": "sentinel_detected"}, sort_keys=True), file=sys.stderr)
        return 1
    except Unverified as exc:
        if evidence is not None:
            write_failure(evidence, args.phase, "unverified", exc)
        print(json.dumps({"outcome": "unverified", "exit": 2, "error": type(exc).__name__,
                          "reason": str(exc)[:800]}, sort_keys=True), file=sys.stderr)
        return 2
    except Exception as exc:
        if evidence is not None:
            write_failure(evidence, args.phase, "fail", exc)
        print(json.dumps({"outcome": "fail", "exit": 1, "error": type(exc).__name__,
                          "reason": str(exc)[:800]}, sort_keys=True), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
