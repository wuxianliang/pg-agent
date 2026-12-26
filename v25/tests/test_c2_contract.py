#!/usr/bin/env python3
"""v25 M1 C2 shared worker spine contract gate (S10 development).

Single-file stdlib gate.  Public phases are prepare/replay/controls/l2 and use
exit codes 0=PASS, 1=FAIL, 2=UNVERIFIED/INCOMPLETE.  Development receipts are
never candidate acceptance receipts.  The Rust spine is integration evidence
only when it emits the machine-readable seed result contract consumed here;
absence of that evidence is UNVERIFIED, never success.
"""

import argparse
import base64
import difflib
import hashlib
import json
import os
import pathlib
import re
import selectors
import shutil
import signal
import stat
import subprocess
import math
import sys
import time
import tomllib

ROOT = pathlib.Path(__file__).resolve().parents[2]
PROMPT_ROOT = ROOT / "prompt-exports"
GUARD_PATH = ROOT / "v25/gate/c2_deny_network.sb"
PLAN_PATH = ROOT / "docs/plans/v25-m1-c2-shared-worker-spine-plan-2026-11-29.md"
FIXTURE_DIR = ROOT / "v25/tests/fixtures/c2_spine"
FIXTURE_MANIFEST_PATH = FIXTURE_DIR / "fixture_manifest.json"
LEDGER_PATH = FIXTURE_DIR / "obligation_ledger.json"
BINDING_REPORT_PATH = FIXTURE_DIR / "binding_report.json"
FAULT_MATRIX_PATH = FIXTURE_DIR / "fault_matrix.json"
VECTOR_SCOPE_PATH = FIXTURE_DIR / "vector_scope.json"
PHASE_SEQUENCE_PATH = FIXTURE_DIR / "phase_equivalence_sequence.json"
BOUNDARY_CASES_PATH = FIXTURE_DIR / "boundary_cases.json"
SQL_SCOPE_PATH = FIXTURE_DIR / "sql_boundary_scope.json"
DELTA_RULES_GATE_PATH = ROOT / "v25/gate/delta_rules.json"
DELTA_RULES_V5_PATH = ROOT / "v25/vectors/v5/deltas/rules.json"
APPLICABILITY_PATH = ROOT / "v25/vectors/v6/v5-applicability.json"
SCENARIOS_PATH = ROOT / "v25/gate/scenarios_m1.json"
LOCK_PATH = ROOT / "v25/rust/Cargo.lock"
WORKSPACE_MANIFEST = ROOT / "v25/rust/Cargo.toml"
PUMP_MANIFEST = ROOT / "v25/rust/crates/pump/Cargo.toml"
C2_TEST_PATH = ROOT / "v25/rust/crates/pump/tests/c2_spine.rs"
BUILD_PROFILE_PATH = ROOT / "v25/gate/c2_build_profile.json"
IDENTITY_MANIFEST_PATH = ROOT / "v25/gate/c2_identity_manifest.json"
CARGO_CACHE = ROOT / "prompt-exports/v25-m1-a3-coordinator-20261110-01/independent-01/batch/cargo-home"
RUSTUP_CARGO = pathlib.Path("/Users/wxl/.cargo/bin/cargo")
TOOLBIN = pathlib.Path("/Users/wxl/.rustup/toolchains/1.96.0-aarch64-apple-darwin/bin")
RUSTUP_HOME = pathlib.Path("/Users/wxl/.rustup")
CARGO = TOOLBIN / "cargo"
RUSTC = TOOLBIN / "rustc"
UV = pathlib.Path("/opt/homebrew/bin/uv")
TARGET_TRIPLE = "aarch64-apple-darwin"
RUSTC_VERSION_EXACT = "rustc 1.96.0 (ac68faa20 2026-05-25)"
CARGO_VERSION_EXACT = "cargo 1.96.0 (30a34c682 2026-05-25)"

BASE_COMMIT = "b267744d0f7161d5bbbc647c58552f91762cfeec"
BRANCH = "v25/m1-c2-2026-11-29"
PLAN_SHA256 = "8d00c3b7c754486bb72ef2f2a99f4999f75a84801ab7ef56804429f2df534468"
FIXTURE_MANIFEST_SHA256 = "1e47d76c627941e6112680d0abe2d00b3c570bfe65339177aee3e362e914ad3e"
GUARD_SHA256 = "0b596180428c20a5d155fb9d25cec2fb8f8af151366e0122d4136673f35dc534"
LOCK_SHA256 = "4fb7b1467879ab44c3ad32a5a67e9de61e9e92f09d3fb013e7b1c6fff496cd8f"
WORKSPACE_MANIFEST_SHA256 = "b0b3695f01871773ffd5ebcdae57fca79e54b953be6fcf482926e4750739d114"
PUMP_MANIFEST_SHA256 = "f5840ca727cda197e7ed334a37a5cc3e69b74758ad129b744bb21beecf0a5596"
APPLICABILITY_SHA256 = "e497533603e1395dd50c6033e7f9e2346dd99b89c7710fd3ce6c10deca3af11d"
DELTA_RULES_SHA256 = "6cf270ebe1c9a27c7fbb4a82c3280ed425b77b93cb0b242da1cc7e5078df8532"
CARGO_CACHE_SEMANTIC_SHA256 = "e49d9e72f76eb0302c33bf664fff3c9f60a9e5fc509e0208a5300a89daa6c97b"

FIXTURE_ARTIFACTS = {
    "v25/tests/fixtures/c2_spine/obligation_ledger.json": ("f6e1ba6a644bc991bb5c6f6e0c3ae57b4eafb66589e0ea5cbd6fe9987e921483", 3644151),
    "v25/tests/fixtures/c2_spine/binding_report.json": ("165d046b7f4119c7671598e3edc93c77e21911e758c640698538919ad41b10cc", 52961),
    "v25/tests/fixtures/c2_spine/fault_matrix.json": ("ec9fe2004b593687031a6c429a37157a67dc8b2009cd3ef027aa3abb6cae6a77", 79604),
    "v25/tests/fixtures/c2_spine/vector_scope.json": ("d82f97531f870f4f68eebb4d9f47344978db509686b0134bd966785455e1de26", 62558),
    "v25/tests/fixtures/c2_spine/phase_equivalence_sequence.json": ("22c6dc386ec6e12eecd2ff8d8d492b9939120b4089f35134828d72a19206368a", 11531),
    "v25/tests/fixtures/c2_spine/boundary_cases.json": ("29f4d6b445217cb253a9e0f9f65dbe4aa723748017a37f91b89e940069b92bcd", 69081),
    "v25/tests/fixtures/c2_spine/sql_boundary_scope.json": ("41cf72cc3e3ef4d99f511b3f9ec373e4cb55e540a1ca782e8897b17b922e78f1", 10788),
}
LEDGER_COUNTS = {"done_when": 12, "family": 23, "case": 798, "branch": 516, "function_ref": 4488}
LEDGER_ENTRY_TOTAL = 5837
DELTA_IDS = ["D-LEASE", "D-RECOVER", "D-TOKEN", "D-NOIO", "D-ERROR", "D-TOOLLEASE"]
EXPECTED_DELTA_REFS = {
    "D-LEASE": ("11955e098fd6050a3afa4114235f4eb546cd1038d0806e81c70741ff3f35b3b6", "feebea724ac8f626f55b398adc4e27ab93579679236386c4287805f88895a34a"),
    "D-RECOVER": ("5fbe1c4ccb5328dbecffd2cf4bcce57f9002d362442495c2d6428817938a2b29", "30d71b3fbf590499662c3ea8f9731089054403a380d419778f1d091303abc6b5"),
    "D-TOKEN": ("d200020a66216f56353ebaf5f95b418439763065f5e042a893677a31237211c5", "5a58e6329b01924ad26d19d00c9140e82362c20cbdf644f410d8c2cb716db57e"),
    "D-NOIO": ("b9ddfeedcdecdd6c142f76fa1904263f6a2149162154d2cbf85445cd7e7e29e5", "8be30b0fb2a718fe8c3a1e404b58df2c194a2645c32a164b909a3887844edf5b"),
    "D-ERROR": ("2591deccee8dcf55883ed2d1a91058e3725ae6eba55d171de16e6738829167af", "f3e4eaf16e0422e23f5a8259a7a4cbc21c7e5218e0a2f7c2f47dcf69dc617b65"),
    "D-TOOLLEASE": ("8e5db7822907f41cb60f7f3d2fb3203c57a38e1fb17d3db83884f8caea91a956", "2816b24eaf657f2c57227a50f7124f1ff5ed7a2031a1fd6f4fb3423620830268"),
}
FAULT_COUNTS = {"cells": 60, "failure_classes": 6, "fault_points": 10, "meaningful": 35, "na": 25, "named_scenarios": 2}
VECTOR_SCOPE_COUNTS = {"c2_consumable_business_or_control_files": 16, "delta_count": 6,
                       "integrity_only_v5_payloads": 14, "m1_target_rows": 74,
                       "total_v5_payload_files": 30, "total_v5_physical_files_including_index": 31}
PHASE_COUNTS = {"frozen_entry_rows": 3, "journal_event_template_refs": 4, "scenarios": 4, "selection_stub_modes": 2}
BOUNDARY_COUNT = 54
BOUNDARY_OPEN_COUNT = 7
BOUNDARY_OPEN_IDS = [
    "BC-OPEN-DUPLICATE-FINISH", "BC-OPEN-EMPTY-RECOVER", "BC-OPEN-NOIO-JOURNAL-BYTES",
    "BC-OPEN-PROTOCOL-UNKNOWN", "BC-OPEN-R-DISPATCH-ZERO-ELAPSED", "BC-OPEN-R-RECEIVE-ZERO-RTT",
    "BC-OPEN-TIMEOUT-NEGATIVE-NONFINITE",
]
PHASE_OPEN_IDS = ["PE-OPEN-STATS-C2-C3"]
INCLUDED_SQL_FAMILIES = ["LOGIN-TWO", "SESSION-FIVE", "RPC-CLOSED", "ROUTE-R15", "TX-COMMIT",
                         "TX-ROLLBACK", "CLOCK-BOUND", "IO-IDLE", "COMMIT-UNCERTAIN"]
EXCLUDED_SQL_FAMILIES = ["UI-STRUCTURED"]
PGNUM_ROWS = ["APPROVAL-00-R-H", "APPROVAL-00-R-P", "APPROVAL-01-R-H", "APPROVAL-01-R-P",
              "APPROVAL-02-R-H", "APPROVAL-02-R-P", "APPROVAL-04-R-H", "APPROVAL-04-R-P",
              "APPROVAL-05-R-H", "APPROVAL-05-R-P"]

SENTINEL_ENV = "PG_AGENT_C2_SENTINEL_SECRET"
SEEDS_ENV = "PG_AGENT_C2_SEEDS"
EVIDENCE_ENV = "PG_AGENT_C2_EVIDENCE_DIR"
MIB = 1024 ** 2
GIB = 1024 ** 3
FREE_FLOOR = 4 * GIB
L2_TIME_BUDGET_S = 1800
L2_EVIDENCE_BUDGET = 512 * MIB
SEEDS = (0, 25)

C2_SOURCE_ROOTS = (
    "v25/rust/crates/pump/src/dispatch.rs",
    "v25/rust/crates/pump/src/dispatch",
    "v25/rust/crates/pump/src/worker.rs",
    "v25/rust/crates/pump/src/worker",
    "v25/rust/crates/pump/src/plugins.rs",
    "v25/rust/crates/pump/src/plugins",
)
STRICT_PROTECTED_PATHS = (
    "v25/vectors/v5",
    "v25/vectors/v6",
    "v25/gate/delta_rules.json",
    "v25/rust/Cargo.toml",
    "v25/rust/Cargo.lock",
    "v25/rust/crates/pump/Cargo.toml",
    "v25/rust/crates/backend-launcher",
    "v25/rust/crates/pump/src/main.rs",
    "v25/rust/crates/pump/src/types.rs",
    "v25/rust/crates/pump/src/db.rs",
    "v25/rust/crates/pump/src/db",
    "v25/rust/crates/pump/src/journal.rs",
    "v25/rust/crates/pump/src/registry.rs",
    "v25/rust/crates/pump/src/provider.rs",
    "v25/rust/crates/pump/src/provider",
    "v25/rust/crates/pump/resources",
    "v25/tests/test_b1_contract.py",
    "v25/tests/test_b2_contract.py",
    "v25/tests/test_b3_contract.py",
    "v25/tests/test_c1_contract.py",
    "v25/gate/b1_build_profile.json",
    "v25/gate/b1_identity_manifest.json",
    "v25/gate/b2_build_profile.json",
    "v25/gate/b2_identity_manifest.json",
    "v25/gate/b3_build_profile.json",
    "v25/gate/b3_identity_manifest.json",
    "v25/gate/c1_build_profile.json",
    "v25/gate/c1_identity_manifest.json",
    "v25/gate/c1_deny_network.sb",
    "v25/harness",
)
U5_CLOCK_PATH = "v25/rust/crates/pump/src/clock.rs"
U5_SIGNOFF_FILE = "owner_u5_f5_amendment_signoff.txt"
U5_SIGNOFF_PATH = PROMPT_ROOT / "v25-m1-c2-g0-s0a-20261129-01" / U5_SIGNOFF_FILE
U5_SIGNOFF_SHA256 = "f97415a60546b684ba6f24da87b8d5e041c2da18fe542578543182e077bbea81"
U5_CLOCK_SUPERSEDED_POST_SEAM_SHA256 = "6996409547df8aa5d60ff66707c0e2d6dee92e048eb6f6ce7d5efba68db458be"
U5_CLOCK_SUPERSEDED_POST_SEAM_SIZE = 12666
U5_CLOCK_POST_AMENDMENT_SHA256 = "f96bf372171bdabec18413beed645fea683ccc54c8f34f42c7d6e8829314592f"
U5_CLOCK_POST_AMENDMENT_SIZE = 12662
U5_IMPL_NAME = "LeaseObservation"
U5_ANCHOR_METHODS = {
    "LeaseObservation::observed": "observed",
    "remaining_micros": "remaining_micros",
    "remaining_ms": "remaining_ms",
}
U5_AUTHORIZED_ANCHORS = tuple(U5_ANCHOR_METHODS)

OG8_SEAM_CANDIDATE_PATHS = (
    "v25/rust/crates/pump/src/clock.rs",
    "v25/rust/crates/pump/src/preflight.rs",
    "v25/rust/crates/pump/src/process_io.rs",
)
OG8_SEAM_ALLOWLIST = {
    "v25/rust/crates/pump/src/clock.rs": {"base_sha256": "6b883e591b8130f15aaaedb616c06c0448714831744dc026bd0daab579c3fc56", "base_size": 11996,
                     "post_seam_sha256": U5_CLOCK_POST_AMENDMENT_SHA256, "post_seam_size": U5_CLOCK_POST_AMENDMENT_SIZE},
    "v25/rust/crates/pump/src/preflight.rs": {"base_sha256": "bb481dde1eca21457804e24400f97e121e76d1e5a6f3319226d1c117025dd8e0", "base_size": 23832,
                     "post_seam_sha256": "7c5b41f7e883469d5ee2472733f18f0551978c296e03bce8d693f5cfb6bd624f", "post_seam_size": 26291},
    "v25/rust/crates/pump/src/process_io.rs": {"base_sha256": "6545976da8e4bd213dd6f9c22c6d0fb4446c6e1a9dabd022075afe6df07b9829", "base_size": 44154,
                     "post_seam_sha256": "a133304010b54c0c42df3277d8277df544ff565bfb3437da9a49e4e65d42d60a", "post_seam_size": 45092},
}
OG8_OWNER_AUTHORIZATION = {
    "route": "OG8_BEHAVIOR_PRESERVING_PREFLIGHT_EXECUTION_SPLIT",
    "owner_g2_signoff_sha256": "8931588aaed86d64aa5f6a35a20362754694bb1b1cfabde79db1bf0ae1eb7319",
    "owner_g2_signoff_size": 2245,
    "owner_g2_answer": "批准 OG-8 preflight/execution split seam",
    "og6_db_journal_seam": "confirmed_not_needed_not_used",
    "evidence_boundary": "authorization hash is pinned here so gate runtime does not depend on private prompt-exports",
}
REGRESSION_ARGV_TAIL = (
    ("fmt", ["fmt", "--manifest-path", "v25/rust/Cargo.toml", "--all", "--", "--check"]),
    ("clippy", ["clippy", "--manifest-path", "v25/rust/Cargo.toml", "--workspace", "--all-targets",
                "--no-default-features", "--features", "gate-fake", "--locked", "--offline", "--", "-D", "warnings"]),
    ("build", ["build", "--manifest-path", "v25/rust/Cargo.toml", "--workspace", "--bins",
               "--no-default-features", "--features", "gate-fake", "--locked", "--offline"]),
    ("test-gate-fake", ["test", "--manifest-path", "v25/rust/Cargo.toml", "--workspace",
                        "--no-default-features", "--features", "gate-fake", "--locked", "--offline"]),
    ("check-live-http-compile-only", ["check", "--manifest-path", "v25/rust/Cargo.toml", "-p", "pg-agent-pump",
                                      "--bin", "pg-agent-pump", "--no-default-features", "--features", "live-http",
                                      "--locked", "--offline"]),
)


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
    def finite_float(value):
        parsed = float(value)
        if not math.isfinite(parsed):
            raise ValueError(label + ":nonfinite_float")
        return parsed
    try:
        return json.loads(raw, object_pairs_hook=pairs, parse_constant=constant, parse_float=finite_float)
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


def load_json(path, label):
    return strict_json(pathlib.Path(path).read_bytes(), label)


def require_hash(path, expected, label):
    actual = sha_file(path)
    if actual != expected:
        raise GateError("c2_input_identity:" + label)
    return actual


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
            raise EvidenceError("c2_evidence_not_directory")
        os.chmod(path, 0o700)
        return
    path.mkdir(mode=0o700)
    os.chmod(path, 0o700)


def create_evidence_dir(text):
    if not os.path.isabs(text):
        raise Unverified("c2_evidence_path_not_absolute")
    path = pathlib.Path(os.path.abspath(text))
    try:
        relative = path.relative_to(PROMPT_ROOT)
    except ValueError as exc:
        raise Unverified("c2_evidence_outside_prompt_exports") from exc
    if not relative.parts or not relative.parts[0].startswith("c2"):
        raise Unverified("c2_evidence_root_not_c2_private_root")
    if path.exists() or path.is_symlink() or not path.parent.is_dir() or not no_symlink_path(path):
        raise Unverified("c2_evidence_fresh_private_path")
    if free_bytes(path.parent) < FREE_FLOOR:
        raise Unverified("c2_free_floor")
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


def sentinel_for(evidence, phase):
    return "C2-GATE-SENTINEL-" + sha256((str(evidence) + ":" + phase).encode())[:32]


def sentinel_needles(sentinel):
    raw = sentinel.encode("utf-8")
    return (raw, raw.hex().encode("ascii"), raw.hex().upper().encode("ascii"), base64.b64encode(raw))


def scan_bytes(raw, sentinel=None):
    patterns = (
        rb"postgres(?:ql)?://[^\s'\"]+",
        rb"\bbearer\s+[A-Za-z0-9._~+/=-]{8,}",
        rb"\bauthorization\s*[:=]\s*[^\s,}]+",
        rb"\b(?:api[_-]?key|password|access[_-]?token|refresh[_-]?token|resume[_-]?token)\s*[:=]\s*[^\s,}]+",
        rb"\bsk-[A-Za-z0-9_-]{8,}",
    )
    for pattern in patterns:
        if re.search(pattern, raw, re.I):
            raise SecretDetected("c2_secret_bytes")
    if sentinel:
        for needle in sentinel_needles(sentinel):
            if needle and needle in raw:
                raise SecretDetected("c2_sentinel_detected")


def scan_text(text, sentinel=None):
    scan_bytes(text.encode("utf-8", "replace"), sentinel)


def private_write(path, raw, sentinel=None, executable=False):
    path = pathlib.Path(path)
    if path.exists() or path.is_symlink() or not no_symlink_path(path):
        raise EvidenceError("c2_evidence_write_path")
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
        raise EvidenceError("c2_evidence_write_failed") from exc
    return file_record(path)


def write_json(path, value, sentinel=None):
    return private_write(path, canonical_line(value), sentinel=sentinel)


def write_receipt(path, record, sentinel):
    raw = canonical_line(record)
    scan_bytes(raw, sentinel)
    meta = private_write(path, raw, sentinel=None)
    if path.read_bytes() != raw:
        raise EvidenceError("c2_receipt_readback_bytes")
    typed_equal(strict_json(raw, "receipt"), record)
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


def enforce_evidence_modes(root):
    root = pathlib.Path(root)
    for item in sorted(root.rglob("*"), key=lambda value: len(value.parts), reverse=True):
        if item.is_symlink():
            raise EvidenceError("c2_evidence_symlink")
        if item.is_dir():
            os.chmod(item, 0o700)
        elif item.is_file():
            executable = bool(stat.S_IMODE(item.stat().st_mode) & stat.S_IXUSR)
            os.chmod(item, 0o700 if executable else 0o600)
    os.chmod(root, 0o700)


def validate_evidence_modes(root):
    bad = []
    entries = 0
    for item in pathlib.Path(root).rglob("*"):
        entries += 1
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
        raise EvidenceError("c2_evidence_mode:" + ",".join(bad[:5]))
    return {"validated": True, "entries": entries}


def scan_evidence(root, sentinel):
    files = 0
    skipped_build_files = 0
    root = pathlib.Path(root)
    for item in root.rglob("*"):
        rel_parts = item.relative_to(root).parts
        if rel_parts and rel_parts[0] == "target":
            if item.is_file():
                skipped_build_files += 1
            continue
        if item.is_file() and not item.is_symlink():
            scan_bytes(item.read_bytes(), sentinel)
            files += 1
    return {"files_scanned": files, "sentinel_detected": False, "secret_detected": False,
            "build_target_excluded_from_secret_scan": True, "skipped_build_files": skipped_build_files}


def redacted_env(env):
    out = {}
    for key in sorted(env):
        upper = key.upper()
        if key == SENTINEL_ENV or upper.startswith(("DEEPSEEK", "OPENAI", "PG")):
            out[key] = "<redacted>"
        else:
            out[key] = env[key]
    return out


def base_env(evidence, sentinel=None):
    env = {
        "HOME": str(evidence / "home"),
        "XDG_CONFIG_HOME": str(evidence / "xdg"),
        "XDG_CACHE_HOME": str(evidence / "xdg"),
        "TMPDIR": str(evidence / "tmp"),
        "PATH": str(TOOLBIN) + ":/Users/wxl/.cargo/bin:/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin",
        "LANG": "C", "LC_ALL": "C",
        "UV_OFFLINE": "1", "UV_NO_SYNC": "1", "UV_NO_ENV_FILE": "1",
        "UV_CACHE_DIR": str(evidence / "scratch" / "uv-cache"),
        "PYTHONDONTWRITEBYTECODE": "1", "PYTHONINTMAXSTRDIGITS": "4300",
        "RUSTUP_HOME": str(RUSTUP_HOME), "RUSTUP_AUTO_INSTALL": "0", "RUSTUP_TOOLCHAIN": "1.96.0",
    }
    if sentinel is not None:
        env[SENTINEL_ENV] = sentinel
    return env


def cargo_env(evidence, target, sentinel=None):
    env = base_env(evidence, sentinel)
    env.update({
        "CARGO_HOME": str(CARGO_CACHE), "CARGO_TARGET_DIR": str(target),
        "CARGO_BUILD_JOBS": "1", "CARGO_NET_OFFLINE": "true", "CARGO_INCREMENTAL": "0",
        "RUSTC": str(RUSTC), "RUSTDOC": str(TOOLBIN / "rustdoc"), "CC": "/usr/bin/cc",
    })
    return env


def env_argv(env):
    return ["/usr/bin/env", "-i", *[key + "=" + value for key, value in sorted(env.items())]]


def group_gone(pgid, grace_s=5.0):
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


def run_command(label, argv, env, cwd, timeout, output_limit=8 * MIB, use_env_i=True):
    argv = [str(item) for item in argv]
    inner = ([*env_argv(env), *argv] if use_env_i else argv)
    guarded = ["/usr/bin/sandbox-exec", "-f", str(GUARD_PATH), *inner]
    started = time.monotonic()
    process = subprocess.Popen(guarded, cwd=str(cwd), env=dict(env), stdin=subprocess.DEVNULL,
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
    record = {"label": label, "argv": argv, "guarded": True,
              "guard_profile": str(GUARD_PATH), "guard_profile_sha256": sha_file(GUARD_PATH),
              "env_i": use_env_i, "cwd": str(cwd), "env": redacted_env(env),
              "exit": process.returncode, "duration_s": time.monotonic() - started,
              "timed_out": timed_out, "output_limited": limited,
              "cleanup_deadline_expired": cleanup_expired,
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


def validate_toolchain_versions(evidence):
    rows = []
    for label, binary, expected in (("cargo", CARGO, CARGO_VERSION_EXACT), ("rustc", RUSTC, RUSTC_VERSION_EXACT)):
        record, stdout, stderr = run_command("toolchain-" + label, [binary, "--version"], base_env(evidence), ROOT,
                                             timeout=20, output_limit=4096)
        require_command(record, "c2_toolchain_" + label)
        actual = stdout.decode("utf-8", "replace").strip()
        if actual != expected or stderr:
            raise GateError("c2_toolchain_version_drift:" + label)
        rows.append({"tool": label, "binary": str(binary), "version": actual, "argv": record["argv"],
                     "exit": record["exit"], "stdout_sha256": record["stdout"]["sha256"]})
    return {"cargo_version_verified": True, "rustc_version_verified": True, "rows": rows,
            "probe_boundary": "direct pinned toolchain binaries execute only --version; no build or network operation"}


def write_command_streams(directory, label, stdout, stderr, sentinel):
    scan_bytes(stdout, sentinel)
    scan_bytes(stderr, sentinel)
    out_meta = private_write(directory / (label + ".stdout"), stdout, sentinel=None)
    err_meta = private_write(directory / (label + ".stderr"), stderr, sentinel=None)
    return {"stdout": out_meta, "stderr": err_meta}


def validate_fixture_manifest():
    require_hash(FIXTURE_MANIFEST_PATH, FIXTURE_MANIFEST_SHA256, "fixture_manifest")
    doc = load_json(FIXTURE_MANIFEST_PATH, "fixture_manifest")
    if doc.get("format") != "v25-m1-c2-spine-fixture-manifest" or doc.get("v") != 1:
        raise GateError("c2_fixture_manifest_format")
    rows = doc.get("artifacts")
    if not isinstance(rows, list) or len(rows) != 7:
        raise GateError("c2_fixture_manifest_artifacts")
    seen = set()
    for row in rows:
        if set(row) != {"path", "sha256", "size"}:
            raise GateError("c2_fixture_manifest_row_shape")
        rel = row["path"]
        if rel in seen or rel not in FIXTURE_ARTIFACTS:
            raise GateError("c2_fixture_manifest_path_set")
        seen.add(rel)
        expected_sha, expected_size = FIXTURE_ARTIFACTS[rel]
        if (row["sha256"], row["size"]) != (expected_sha, expected_size):
            raise GateError("c2_fixture_manifest_row_identity")
        path = ROOT / rel
        if not path.is_file() or sha_file(path) != expected_sha or path.stat().st_size != expected_size:
            raise GateError("c2_fixture_artifact_bytes:" + rel)
    if set(seen) != set(FIXTURE_ARTIFACTS):
        raise GateError("c2_fixture_manifest_incomplete")
    return doc


def validate_ledger():
    doc = load_json(LEDGER_PATH, "obligation_ledger")
    if doc.get("format") != "v25-m1-c2-obligation-ledger" or doc.get("v") != 1:
        raise GateError("c2_ledger_format")
    if doc.get("entry_shape") != ["id", "kind", "source_ref", "source_sha256", "test_id", "status"]:
        raise GateError("c2_ledger_entry_shape")
    entries = doc.get("entries")
    if not isinstance(entries, list) or len(entries) != LEDGER_ENTRY_TOTAL:
        raise GateError("c2_ledger_entry_count")
    counts = {key: 0 for key in LEDGER_COUNTS}
    ids = set()
    for index, entry in enumerate(entries):
        if set(entry) != {"id", "kind", "source_ref", "source_sha256", "status", "test_id"}:
            raise GateError("c2_ledger_entry_fields:" + str(index))
        if entry["id"] in ids:
            raise GateError("c2_ledger_duplicate_id")
        ids.add(entry["id"])
        if entry["kind"] not in counts:
            raise GateError("c2_ledger_kind")
        counts[entry["kind"]] += 1
        if entry["status"] != "UNBOUND" or entry["test_id"] is not None or "covered" in entry:
            raise GateError("c2_ledger_initial_unbound_semantics")
        if not isinstance(entry["source_ref"], dict) or not re.fullmatch(r"[0-9a-f]{64}", entry["source_sha256"]):
            raise GateError("c2_ledger_source_ref")
    if counts != LEDGER_COUNTS:
        raise GateError("c2_ledger_kind_counts")
    return {"format": doc["format"], "v": doc["v"], "entry_count": len(entries), "kind_counts": counts,
            "status_counts": {"UNBOUND": len(entries)}, "closure_semantics": "initial_UNBOUND_input_only_not_closure",
            "closed_counts": {"done_when": "0/12", "families": "0/23", "cases": "0/798",
                               "branches": "0/516", "refs": "0/4488"}}


def closure_count_strings(closed_counts):
    return {"done_when": str(closed_counts["done_when"]) + "/12",
            "families": str(closed_counts["family"]) + "/23",
            "cases": str(closed_counts["case"]) + "/798",
            "branches": str(closed_counts["branch"]) + "/516",
            "refs": str(closed_counts["function_ref"]) + "/4488"}


def validate_ledger_closure_document(raw, label):
    """Validate schema-v2 final closure evolution against the frozen S0b UNBOUND baseline."""
    doc = strict_json(raw, label)
    if doc.get("format") != "v25-m1-c2-obligation-ledger-closure" or doc.get("v") != 2:
        raise GateError("c2_ledger_closure_format")
    if doc.get("baseline_state") != "input_initial_UNBOUND" or doc.get("closure_state") != "final_evolution_evidence":
        raise GateError("c2_ledger_closure_state")
    baseline_sha = sha_file(LEDGER_PATH)
    if doc.get("baseline_ledger_sha256") != baseline_sha or baseline_sha != FIXTURE_ARTIFACTS[LEDGER_PATH.relative_to(ROOT).as_posix()][0]:
        raise GateError("c2_ledger_closure_baseline_hash")
    required_doc = {"format", "v", "baseline_state", "closure_state", "baseline_ledger_sha256", "candidate_hash",
                    "closure_algorithm_version", "entries", "counts", "status_counts", "non_ordinary_counts",
                    "historical_dispositions", "owner_isolation", "external_io", "l3", "seeds", "result"}
    if not required_doc <= set(doc):
        raise GateError("c2_ledger_closure_schema_v2_fields")
    baseline = load_json(LEDGER_PATH, "obligation_ledger")
    base_entries = baseline.get("entries", [])
    entries = doc.get("entries")
    if not isinstance(entries, list) or len(entries) != len(base_entries):
        raise GateError("c2_ledger_closure_entry_count")
    base_keys = {"id", "kind", "source_ref", "source_sha256", "test_id", "status"}
    required_entry = base_keys | {"covered", "closure_kind", "binding_id", "closure_evidence",
                                  "mapped_obligation_ids", "historical_disposition_ids", "proof_refs"}
    closed_counts = {key: 0 for key in LEDGER_COUNTS}
    status_counts = {"CLOSED": 0, "UNBOUND": 0}
    case_branch_ids = {entry["id"] for entry in base_entries if entry.get("kind") in ("case", "branch")}
    evidence_refs = []
    nonordinary_active = 0
    for index, (base, entry) in enumerate(zip(base_entries, entries)):
        if not isinstance(entry, dict) or not required_entry <= set(entry):
            raise GateError("c2_ledger_closure_entry_fields:" + str(index))
        for key in ("id", "kind", "source_ref", "source_sha256"):
            if entry[key] != base[key]:
                raise GateError("c2_ledger_closure_baseline_mutation:" + str(index))
        status = entry.get("status")
        if status not in ("CLOSED", "UNBOUND"):
            raise GateError("c2_ledger_closure_status:" + str(index))
        status_counts[status] += 1
        kind = entry["kind"]
        covered = entry.get("covered", False)
        closure_kind = entry.get("closure_kind")
        test_id = entry.get("test_id")
        closure_evidence = entry.get("closure_evidence")
        mapped = entry.get("mapped_obligation_ids")
        if closure_kind not in ALGEBRA_CLOSURE_KINDS:
            raise GateError("c2_ledger_closure_kind:" + entry["id"])
        if closure_kind in ALGEBRA_NON_PASS_CLOSURE_KINDS and status == "CLOSED":
            nonordinary_active += 1
        if not isinstance(entry.get("historical_disposition_ids"), list) or not isinstance(entry.get("proof_refs"), list):
            raise GateError("c2_ledger_closure_history_shape:" + entry["id"])
        if status == "UNBOUND":
            if covered is not False or test_id is not None or closure_evidence is not None or mapped is not None or closure_kind != "unbound":
                raise GateError("c2_ledger_closure_unbound_coverage:" + entry["id"])
            continue
        if covered is not True:
            raise GateError("c2_ledger_closed_without_covered:" + entry["id"])
        if closure_kind not in ("behavioral", "typestate_successor", "rollup"):
            raise GateError("c2_ledger_closure_non_pass_active:" + entry["id"])
        if kind in ("case", "branch"):
            if closure_kind not in ("behavioral", "typestate_successor") or not isinstance(test_id, str) or not test_id or closure_evidence is not None or mapped is not None:
                raise GateError("c2_ledger_case_branch_closure:" + entry["id"])
        elif kind in ("done_when", "family"):
            if test_id is not None or mapped is not None or not isinstance(closure_evidence, list) or not closure_evidence:
                raise GateError("c2_ledger_family_closure:" + entry["id"])
            if any(not isinstance(ref, str) or not ref for ref in closure_evidence):
                raise GateError("c2_ledger_family_closure_ref_shape:" + entry["id"])
            evidence_refs.extend(closure_evidence)
        elif kind == "function_ref":
            if test_id is not None or closure_evidence is not None or not isinstance(mapped, list) or not mapped:
                raise GateError("c2_ledger_function_ref_closure:" + entry["id"])
            if any(not isinstance(ref, str) or not ref for ref in mapped):
                raise GateError("c2_ledger_function_ref_mapping_shape:" + entry["id"])
            evidence_refs.extend(mapped)
        closed_counts[kind] += 1
    bad_refs = sorted({ref for ref in evidence_refs if ref not in case_branch_ids})
    if bad_refs:
        raise GateError("c2_ledger_closure_evidence_not_case_branch:" + ",".join(bad_refs[:5]))
    counts = closure_count_strings(closed_counts)
    complete = counts == {"done_when": "12/12", "families": "23/23", "cases": "798/798",
                          "branches": "516/516", "refs": "4488/4488"} and status_counts["UNBOUND"] == 0
    result = doc.get("result") if isinstance(doc.get("result"), dict) else {}
    acceptance = result.get("acceptance") is True and result.get("state") == "pass"
    if acceptance and not complete:
        raise GateError("c2_ledger_closure_acceptance_inconsistent")
    if nonordinary_active:
        raise GateError("c2_ledger_closure_nonordinary_active")
    return {"counts": counts, "closed_counts": closed_counts, "status_counts": status_counts,
            "closure_complete": complete, "entry_count": len(entries), "document": doc,
            "schema": "schema-v2 additive closure fields; baseline ids/kinds/source refs immutable; owner rulings historical only"}

def validate_ledger_closure_evidence(result_path, summary, sentinel):
    required = {"baseline_sha256", "baseline_state", "closure_file", "closure_file_sha256", "counts"}
    if not isinstance(summary, dict) or not required <= set(summary):
        raise Unverified("c2_driver_ledger_closure_summary_incomplete")
    if summary["baseline_sha256"] != sha_file(LEDGER_PATH) or summary["baseline_state"] != "input_initial_UNBOUND":
        raise GateError("c2_driver_ledger_closure_baseline")
    name = summary["closure_file"]
    if not isinstance(name, str) or pathlib.PurePosixPath(name).name != name:
        raise GateError("c2_driver_ledger_closure_file_name")
    path = result_path.parent / name
    if not path.is_file():
        raise Unverified("c2_ledger_closure_missing:" + name)
    if stat.S_IMODE(path.stat().st_mode) != 0o600:
        raise EvidenceError("c2_ledger_closure_mode")
    raw = path.read_bytes()
    scan_bytes(raw, sentinel)
    if sha256(raw) != summary["closure_file_sha256"]:
        raise GateError("c2_driver_ledger_closure_file_hash")
    closure = validate_ledger_closure_document(raw, "c2_ledger_closure")
    if summary["counts"] != closure["counts"]:
        raise GateError("c2_driver_ledger_closure_counts_not_derived")
    if "closure_complete" in summary and summary["closure_complete"] is not closure["closure_complete"]:
        raise GateError("c2_driver_ledger_closure_complete_flag")
    closure["result_file"] = file_record(path)
    return closure


def validate_reference_rows(rows, label):
    if not isinstance(rows, list) or not rows:
        raise GateError(label + ":rows")
    results = []
    for row in rows:
        if not isinstance(row, dict) or not {"path", "sha256", "size"} <= set(row):
            raise GateError(label + ":row_shape")
        path = row["path"]
        if not isinstance(path, str) or path.startswith("/") or ".." in pathlib.PurePosixPath(path).parts:
            raise GateError(label + ":row_path")
        if not re.fullmatch(r"[0-9a-f]{64}", row["sha256"]) or not isinstance(row["size"], int) or row["size"] < 0:
            raise GateError(label + ":row_identity")
        disk = ROOT / path
        item = {"path": path, "sha256": row["sha256"], "size": row["size"], "exists": disk.is_file()}
        if disk.is_file():
            item["current_sha256"] = sha_file(disk)
            item["current_size"] = disk.stat().st_size
            item["current_matches_reference"] = item["current_sha256"] == row["sha256"] and item["current_size"] == row["size"]
        else:
            item["current_matches_reference"] = False
        results.append(item)
    return results


def u5_method_span(text, method_name):
    lines = text.splitlines()
    impl_line = "impl " + U5_IMPL_NAME + " {"
    impl_start = None
    for index, line in enumerate(lines):
        if line.strip() == impl_line:
            impl_start = index
            break
    if impl_start is None:
        return None

    def end_from(start):
        depth = 0
        opened = False
        for index in range(start, len(lines)):
            opens = lines[index].count("{")
            closes = lines[index].count("}")
            depth += opens - closes
            opened = opened or bool(opens)
            if opened and depth == 0:
                return index
        return None

    impl_end = end_from(impl_start)
    if impl_end is None:
        return None
    method_pattern = re.compile(r"\bfn\s+" + re.escape(method_name) + r"\s*\(")
    method_start = None
    for index in range(impl_start + 1, impl_end):
        if method_pattern.search(lines[index]):
            method_start = index
            break
    if method_start is None:
        return None
    method_end = end_from(method_start)
    if method_end is None or method_end >= impl_end:
        return None
    return (method_start + 1, method_end + 1)


def validate_u5_amendment_doc(doc):
    amendment = doc.get("u5_signed_semantics_amendment")
    if not isinstance(amendment, dict):
        raise GateError("c2_u5_amendment_missing")
    required = {"path", "signoff", "superseded_post_seam", "post_amendment", "authorized_edits"}
    if set(amendment) != required:
        raise GateError("c2_u5_amendment_shape")
    if amendment["path"] != U5_CLOCK_PATH:
        raise GateError("c2_u5_amendment_path")
    signoff = amendment["signoff"]
    if (not isinstance(signoff, dict) or set(signoff) != {"file", "sha256"}
            or signoff["file"] != U5_SIGNOFF_FILE or signoff["sha256"] != U5_SIGNOFF_SHA256):
        raise GateError("c2_u5_amendment_signoff_pin")
    superseded = amendment["superseded_post_seam"]
    if (not isinstance(superseded, dict) or set(superseded) != {"sha256", "size", "role"}
            or superseded["sha256"] != U5_CLOCK_SUPERSEDED_POST_SEAM_SHA256
            or superseded["size"] != U5_CLOCK_SUPERSEDED_POST_SEAM_SIZE
            or superseded["role"] != "provenance_only"):
        raise GateError("c2_u5_amendment_superseded_pin")
    post = amendment["post_amendment"]
    if (not isinstance(post, dict) or set(post) != {"sha256", "size"}
            or post["sha256"] != U5_CLOCK_POST_AMENDMENT_SHA256
            or post["size"] != U5_CLOCK_POST_AMENDMENT_SIZE):
        raise GateError("c2_u5_amendment_post_pin")
    edits = amendment["authorized_edits"]
    if not isinstance(edits, list) or len(edits) != len(U5_AUTHORIZED_ANCHORS):
        raise GateError("c2_u5_amendment_edit_count")
    if [edit.get("anchor") if isinstance(edit, dict) else None for edit in edits] != list(U5_AUTHORIZED_ANCHORS):
        raise GateError("c2_u5_amendment_anchor_order")
    for edit in edits:
        if not isinstance(edit, dict) or set(edit) != {"anchor", "old_lines", "new_lines"}:
            raise GateError("c2_u5_amendment_edit_shape")
        for key in ("old_lines", "new_lines"):
            lines = edit[key]
            if (not isinstance(lines, list) or not lines
                    or any(not isinstance(line, str) or not line or "..." in line or "…" in line for line in lines)):
                raise GateError("c2_u5_amendment_edit_lines")
    return amendment


def validate_u5_signoff():
    if not U5_SIGNOFF_PATH.is_file():
        raise Unverified("c2_u5_signoff_missing")
    raw = U5_SIGNOFF_PATH.read_bytes()
    digest = sha256(raw)
    if digest != U5_SIGNOFF_SHA256:
        raise GateError("C2-STOP-U5-SIGNOFF-DRIFT")
    return {"file": U5_SIGNOFF_FILE, "path": str(U5_SIGNOFF_PATH), "sha256": digest,
            "size": len(raw), "runtime_reread": True}


def u5_clock_shape_evidence(base_text, post_text, authorized_edits):
    base_lines = base_text.splitlines()
    post_lines = post_text.splitlines()
    base_spans = {}
    post_spans = {}
    for entry in authorized_edits:
        anchor = entry["anchor"]
        method = U5_ANCHOR_METHODS[anchor]
        base_spans[anchor] = u5_method_span(base_text, method)
        post_spans[anchor] = u5_method_span(post_text, method)
    operations = []
    violations = []
    used = set()
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, base_lines, post_lines, autojunk=False).get_opcodes():
        if tag == "equal":
            continue
        deleted = base_lines[i1:i2]
        inserted = post_lines[j1:j2]
        operation = {"tag": tag, "base_start": i1 + 1, "base_end": i2,
                     "post_start": j1 + 1, "post_end": j2,
                     "deleted_lines": len(deleted), "inserted_lines": len(inserted)}
        operations.append(operation)
        if tag == "insert":
            continue
        matches = []
        for index, entry in enumerate(authorized_edits):
            if deleted != entry["old_lines"] or inserted != entry["new_lines"]:
                continue
            anchor = entry["anchor"]
            base_span = base_spans.get(anchor)
            post_span = post_spans.get(anchor)
            base_inside = base_span is not None and base_span[0] <= i1 + 1 and i2 <= base_span[1]
            post_inside = post_span is not None and post_span[0] <= j1 + 1 and j2 <= post_span[1]
            if base_inside and post_inside:
                matches.append(index)
        if len(matches) != 1:
            violations.append({"tag": tag, "base_start": i1 + 1, "post_start": j1 + 1,
                               "deleted_preview": list(deleted[:3]), "matched_entries": len(matches),
                               "reason": "no_exactly_one_authorized_edit_inside_named_function"})
        elif matches[0] in used:
            violations.append({"tag": tag, "base_start": i1 + 1, "post_start": j1 + 1,
                               "anchor": authorized_edits[matches[0]]["anchor"],
                               "reason": "authorized_edit_reused"})
        else:
            used.add(matches[0])
            operation["authorized_anchor"] = authorized_edits[matches[0]]["anchor"]
    unused = [entry["anchor"] for index, entry in enumerate(authorized_edits) if index not in used]
    ok = not violations and not unused
    return {"ok": ok, "operations": operations, "violations": violations,
            "used_anchors": [entry["anchor"] for entry in authorized_edits if entry["anchor"] not in unused],
            "unused_authorized_edits": unused,
            "boundary": "every non-insert diff opcode must be byte-exactly one owner-authorized edit inside its named LeaseObservation function; each authorized edit exactly once"}


def seam_shape_evidence(path, base_text, post_text, u5_amendment=None):
    """Mechanical additive/refactor evidence for the exact pinned OG-8 seam.

    This is necessarily conservative: inserted lines are allowed; every deleted
    or replaced base-line fragment must be one of the explicitly authorized
    behavior-preserving movement/split fragments below.  Exact base/post hashes
    remain the primary identity pins.
    """
    authorized_deletions = {
        "v25/rust/crates/pump/src/preflight.rs": [
            ("/// Consume the linear permit exactly once.  Any pre-spawn refusal is the",
             "/// caller's KnownNotSent input; no process mechanism is invoked on that path.",
             "pub async fn spawn_prepared(prepared: PreparedExecution) -> Result<ProcessCompletion> {"),
            ("    Ok(process_io::run_once(spec, process_io::CancelSignal::default()).await)",),
        ],
        "v25/rust/crates/pump/src/process_io.rs": [
            ("pub async fn run_once(spec: OwnedProcessSpec, cancel: CancelSignal) -> ProcessCompletion {",),
            ("        Err(completion) => return completion,",),
            ("    let mut owner = match ExecutionOwner::start(validated, cancel) {",
             "        Ok(owner) => owner,",
             "        Err(completion) => return completion,",
             "    };",
             "    match tokio::time::timeout_at(outer_deadline, owner.join()).await {",
             "        Ok(completion) => completion,",
             "        Err(_) => ProcessCompletion::CleanupUnverified {",
             "            reason: \"supervisor_cleanup_deadline\",",
             "            facts: None,",
             "            wall_ms: elapsed_ms(started),",
             "        },"),
        ],
    }
    base_lines = base_text.splitlines()
    post_lines = post_text.splitlines()
    operations = []
    violations = []
    allowed = set(authorized_deletions.get(path, []))
    clock_u5 = path.endswith("clock.rs") and u5_amendment is not None
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, base_lines, post_lines, autojunk=False).get_opcodes():
        if tag == "equal":
            continue
        deleted = tuple(base_lines[i1:i2])
        inserted_count = j2 - j1
        operation = {"tag": tag, "base_start": i1 + 1, "base_end": i2,
                     "post_start": j1 + 1, "post_end": j2,
                     "deleted_lines": len(deleted), "inserted_lines": inserted_count}
        operations.append(operation)
        if tag == "insert":
            continue
        if clock_u5:
            continue
        if deleted not in allowed:
            violations.append({"tag": tag, "base_start": i1 + 1, "deleted_preview": list(deleted[:3])})
    invariants = {}
    u5_shape = None
    if path.endswith("clock.rs"):
        if u5_amendment is None:
            u5_shape = {"ok": False, "reason": "missing_u5_signed_semantics_amendment"}
        else:
            u5_shape = u5_clock_shape_evidence(base_text, post_text, u5_amendment["authorized_edits"])
        invariants = {
            "lease_generation_ref_added": "pub(crate) struct LeaseGenerationRef" in post_text,
            "generation_ref_accessor_added": "pub(crate) fn generation_ref(&self) -> LeaseGenerationRef" in post_text,
            "u5_signed_semantics_exactly_authorized": u5_shape["ok"],
            "no_unauthorized_delete_or_replace": not violations and u5_shape["ok"],
        }
    elif path.endswith("preflight.rs"):
        invariants = {
            "prepared_spawn_added": "pub struct PreparedSpawn" in post_text,
            "admitted_begin_added": "pub fn begin_spawn_admitted(" in post_text,
            "original_spawn_prepared_preserved": "pub async fn spawn_prepared(prepared: PreparedExecution) -> Result<ProcessCompletion>" in post_text,
            "original_spawn_delegates_to_split": "Ok(begin_spawn_inner(prepared)?.join().await)" in post_text,
            "no_lease_arithmetic_in_preflight_seam": "allows(Admission::ToolSpawn)" not in post_text,
        }
    elif path.endswith("process_io.rs"):
        invariants = {
            "begin_once_added": "pub fn begin_once(spec: OwnedProcessSpec, cancel: CancelSignal) -> BeginOnce" in post_text,
            "join_once_added": "pub async fn join_once(begin: BeginOnce) -> ProcessCompletion" in post_text,
            "original_run_once_preserved": "pub async fn run_once(spec: OwnedProcessSpec, cancel: CancelSignal) -> ProcessCompletion" in post_text,
            "original_run_once_delegates_to_split": "join_once(begin_once(spec, cancel)).await" in post_text,
        }
    else:
        invariants = {"known_path": False}
    ok = not violations and all(invariants.values())
    mechanical_boundary = "insert-only or exact authorized movement fragments; exact hashes remain authoritative"
    if path.endswith("clock.rs"):
        mechanical_boundary = "insert-only; non-insert clock opcodes only exact U5 signed amendment; exact hashes remain authoritative"
    result = {"ok": ok, "operations": operations, "unauthorized_delete_or_replace": violations,
              "invariants": invariants, "mechanical_boundary": mechanical_boundary}
    if u5_shape is not None:
        result["u5_signed_semantics"] = u5_shape
    return result


def validate_og8_seam_allowlist():
    rows = []
    u5_amendment = None
    u5_signoff = None
    for rel in OG8_SEAM_CANDIDATE_PATHS:
        expected = OG8_SEAM_ALLOWLIST[rel]
        base_raw = git_bytes(["show", BASE_COMMIT + ":" + rel])
        head_raw = git_blob_optional("HEAD", rel)
        disk = ROOT / rel
        if not disk.is_file():
            raise GateError("C2-STOP-FROZEN-DRIFT:og8_missing:" + rel)
        post_raw = disk.read_bytes()
        base_id = {"sha256": sha256(base_raw), "size": len(base_raw)}
        post_id = {"sha256": sha256(post_raw), "size": len(post_raw)}
        if (base_id["sha256"], base_id["size"]) != (expected["base_sha256"], expected["base_size"]):
            raise GateError("C2-STOP-FROZEN-DRIFT:og8_base_identity:" + rel)
        if (post_id["sha256"], post_id["size"]) != (expected["post_seam_sha256"], expected["post_seam_size"]):
            if (rel == U5_CLOCK_PATH and post_id["sha256"] == U5_CLOCK_SUPERSEDED_POST_SEAM_SHA256
                    and post_id["size"] == U5_CLOCK_SUPERSEDED_POST_SEAM_SIZE):
                raise GateError("C2-STOP-FROZEN-DRIFT:u5_superseded_post_seam_provenance_only:" + rel)
            raise GateError("C2-STOP-FROZEN-DRIFT:og8_post_seam_identity:" + rel)
        if head_raw not in (base_raw, post_raw):
            raise GateError("C2-STOP-FROZEN-DRIFT:og8_head_not_base_or_signed_post_seam:" + rel)
        shape_input = None
        if rel == U5_CLOCK_PATH:
            if not IDENTITY_MANIFEST_PATH.is_file():
                raise Unverified("c2_u5_identity_manifest_missing")
            if u5_amendment is None:
                u5_amendment = validate_u5_amendment_doc(load_json(IDENTITY_MANIFEST_PATH, "c2_identity_manifest"))
                u5_signoff = validate_u5_signoff()
            shape_input = u5_amendment
        shape = seam_shape_evidence(rel, base_raw.decode("utf-8"), post_raw.decode("utf-8"), shape_input)
        if not shape["ok"]:
            raise GateError("C2-STOP-FROZEN-DRIFT:og8_not_additive_authorized_seam:" + rel)
        row = {"path": rel, "base": base_id, "post_seam": post_id,
               "head_state": "pre_closeout_head_is_base" if head_raw == base_raw else "post_closeout_head_is_signed_seam",
               "worktree_equals_signed_post_seam": True,
               "shape": shape, "authorization": OG8_OWNER_AUTHORIZATION}
        if rel == U5_CLOCK_PATH:
            row["u5_signed_semantics_amendment"] = {
                "signoff": u5_signoff,
                "superseded_post_seam": dict(u5_amendment["superseded_post_seam"]),
                "post_amendment": dict(u5_amendment["post_amendment"]),
                "authorized_edit_count": len(u5_amendment["authorized_edits"]),
                "superseded_hash_accepted_as_alternate": False,
            }
        rows.append(row)
    return {"authorized_paths": list(OG8_SEAM_CANDIDATE_PATHS), "rows": rows,
            "owner_signed_route": OG8_OWNER_AUTHORIZATION["route"],
            "og6_db_journal_seam": "absent_required",
            "all_other_protected_drift": "forbidden"}


def validate_binding_digest_drift(digest_rows):
    drift = sorted(row["path"] for row in digest_rows if row["exists"] and row["current_matches_reference"] is False)
    allowed = set(OG8_SEAM_CANDIDATE_PATHS)
    drift_set = set(drift)
    unexpected = sorted(drift_set - allowed)
    missing_authorized = sorted(allowed - drift_set)
    if unexpected or missing_authorized:
        raise GateError("C2-STOP-FROZEN-DRIFT:binding_digest_unauthorized_or_incomplete:" + canonical_bytes(
            {"unexpected": unexpected, "missing_authorized_post_seam": missing_authorized}).decode("utf-8"))
    return drift


def validate_binding_report():
    doc = load_json(BINDING_REPORT_PATH, "binding_report")
    if doc.get("format") != "v25-m1-c2-api-binding-report" or doc.get("v") != 1:
        raise GateError("c2_binding_format")
    if doc.get("status") != "BLOCKED_EXPLICIT_REMAINS":
        raise GateError("c2_binding_status")
    if doc.get("status_counts") != {"BLOCKED_EXPLICIT": 1, "CLOSED": 18, "UNBOUND": 0}:
        raise GateError("c2_binding_status_counts")
    items = doc.get("items")
    if not isinstance(items, list) or len(items) != 19 or {row.get("id") for row in items} != {"U" + str(i) for i in range(1, 20)}:
        raise GateError("c2_binding_items")
    evidence_missing = []
    evidence_private_missing = []
    evidence_private_total = 0
    evidence_rows = 0
    for row in items:
        if row.get("status") not in ("CLOSED", "BLOCKED_EXPLICIT", "UNBOUND"):
            raise GateError("c2_binding_item_status")
        evidence_result = validate_reference_rows(row.get("evidence_refs"), "binding_evidence_refs")
        evidence_rows += len(evidence_result)
        for ref in evidence_result:
            if ref["path"].startswith("prompt-exports/"):
                evidence_private_total += 1
            if not ref["exists"] and ref["path"].startswith("prompt-exports/"):
                evidence_private_missing.append(ref["path"])
            elif not ref["exists"]:
                evidence_missing.append(ref["path"])
    if evidence_missing:
        raise Unverified("c2_binding_evidence_ref_missing")
    if doc.get("resource_assessment") != "resource_real_backend:not_in_m1_c2 under OG-4; only gate-fake shared resource-arm interface is in scope.":
        raise GateError("c2_binding_resource_boundary")
    digest_rows = validate_reference_rows(doc.get("digest_inputs"), "binding_digest_inputs")
    drift = validate_binding_digest_drift(digest_rows)
    missing = [row["path"] for row in digest_rows if not row["exists"] and not row["path"].startswith("prompt-exports/")]
    private_missing = [row["path"] for row in digest_rows if not row["exists"] and row["path"].startswith("prompt-exports/")]
    private_total = sum(1 for row in digest_rows if row["path"].startswith("prompt-exports/")) + evidence_private_total
    if missing:
        raise Unverified("c2_binding_digest_input_missing")
    u15 = next((row for row in items if row.get("id") == "U15"), None)
    if u15 is None or u15.get("status") != "BLOCKED_EXPLICIT":
        raise GateError("c2_u15_blocker_not_explicit")
    u19 = doc.get("u19_seam_decision", {})
    if (u19.get("selected_route") != "OG8_BEHAVIOR_PRESERVING_PREFLIGHT_EXECUTION_SPLIT"
            or u19.get("og6_gate_fake_db_journal_seam_needed") is not False
            or u19.get("source_modified") is not False):
        raise GateError("c2_binding_u19_seam_boundary")
    probe = doc.get("compile_probe_summary", {})
    if (probe.get("final_result") != "pass" or probe.get("offline") is not True
            or probe.get("unsafe_wrapping") is not False):
        raise GateError("c2_binding_compile_probe_boundary")
    return {"status": doc["status"], "status_counts": doc["status_counts"], "items": len(items),
            "digest_inputs": len(digest_rows), "evidence_refs": evidence_rows,
            "private_archive_refs_not_required": private_total,
            "private_archive_refs_missing_but_not_required": len(private_missing) + len(evidence_private_missing),
            "private_archive_dependency": False,
            "digest_reference_drift": sorted(drift),
            "digest_reference_drift_disposition": "exactly_authorized_og8_post_seam_hashes_else_fail",
            "og8_owner_authorization": OG8_OWNER_AUTHORIZATION,
            "u15_status": "BLOCKED_EXPLICIT", "resource_real_backend": "not_in_m1_c2",
            "og6_no_additional_db_journal_seam_proven": doc.get("u19_seam_decision", {}).get("og6_gate_fake_db_journal_seam_needed") is False,
            "u19_selected_route": u19.get("selected_route"),
            "compile_probe": {"final_result": probe.get("final_result"), "offline": probe.get("offline"),
                               "unsafe_wrapping": probe.get("unsafe_wrapping")}}


def validate_delta_layer():
    gate_raw = DELTA_RULES_GATE_PATH.read_bytes()
    v5_raw = DELTA_RULES_V5_PATH.read_bytes()
    if gate_raw != v5_raw:
        raise GateError("c2_delta_rules_bytes")
    if sha256(gate_raw) != DELTA_RULES_SHA256:
        raise GateError("c2_delta_rules_sha256")
    rules_doc = strict_json(gate_raw, "delta_rules")
    if rules_doc.get("format") != "v25-delta-rules" or rules_doc.get("v") != 1 or rules_doc.get("closed_ids") != DELTA_IDS:
        raise GateError("c2_delta_closed_ids")
    rules = rules_doc.get("rules")
    if not isinstance(rules, list) or [row.get("id") for row in rules] != DELTA_IDS:
        raise GateError("c2_delta_rule_order")
    rows = []
    for rule in rules:
        delta_id = rule["id"]
        path = ROOT / "v25/vectors/v5/deltas" / (delta_id + ".json")
        raw = path.read_bytes()
        physical = sha256(raw)
        doc = strict_json(raw, "delta_" + delta_id)
        trace = doc.get("trace")
        observed_obj = {"format": "v25-observed-python", "v": 1, "delta_id": delta_id, "trace": trace}
        observed = sha256(canonical_bytes(observed_obj))
        expected_observed, expected_physical = EXPECTED_DELTA_REFS[delta_id]
        ref = rule.get("python_trace_ref", {})
        if observed != expected_observed or ref.get("sha256") != expected_observed:
            raise GateError("c2_delta_observed_hash:" + delta_id)
        if physical != expected_physical or physical == observed:
            raise GateError("c2_delta_physical_domain:" + delta_id)
        if ref.get("path") != "deltas/" + delta_id + ".json":
            raise GateError("c2_delta_reference_path:" + delta_id)
        for key in ("rust_spec_trace_ref", "allowed_changes", "common_prefix", "crash_alignment",
                    "db_postconditions", "invariants"):
            if key not in rule:
                raise GateError("c2_delta_rule_missing:" + delta_id + ":" + key)
        rows.append({"delta_id": delta_id, "vector_path": "v25/vectors/v5/deltas/" + delta_id + ".json",
                     "physical_file_sha256": physical, "observed_reference_sha256": observed,
                     "physical_file_sha256_is_reference_hash": False,
                     "expected_rust_present": bool(rule.get("rust_spec_trace_ref", {}).get("expected_rust")),
                     "target_behavior": "not_run_in_prepare"})
    return {"observed_reference_ok": True, "rules_bytes_equal": True, "hash_domain_ok": True,
            "rules_sha256": DELTA_RULES_SHA256, "closed_ids": list(DELTA_IDS), "deltas": rows,
            "target_behavior_ok": False, "target_behavior_status": "not_run_prepare_layer_only"}


def validate_vector_scope():
    doc = load_json(VECTOR_SCOPE_PATH, "vector_scope")
    if doc.get("format") != "v25-m1-c2-vector-scope-spec" or doc.get("v") != 1:
        raise GateError("c2_vector_scope_format")
    if doc.get("counts") != VECTOR_SCOPE_COUNTS or doc.get("closed_delta_ids") != DELTA_IDS:
        raise GateError("c2_vector_scope_counts")
    if doc.get("status") != "input_spec_only_not_coverage_evidence":
        raise GateError("c2_vector_scope_status")
    if len(doc.get("c2_consumable_files", [])) != 16 or len(doc.get("delta_observed_references", [])) != 6:
        raise GateError("c2_vector_scope_rows")
    for row in doc["delta_observed_references"]:
        delta_id = row.get("delta_id")
        if delta_id not in EXPECTED_DELTA_REFS:
            raise GateError("c2_vector_scope_delta_id")
        expected_observed, expected_physical = EXPECTED_DELTA_REFS[delta_id]
        if (row.get("observed_reference_sha256"), row.get("physical_file_sha256")) != (expected_observed, expected_physical):
            raise GateError("c2_vector_scope_delta_hash")
        if row.get("observed_hash_matches_reference") is not True or row.get("physical_file_sha256_is_reference_hash") is not False:
            raise GateError("c2_vector_scope_hash_domain")
    equality = doc.get("delta_rules_byte_equality", {})
    if (equality.get("bytes_equal"), equality.get("sha256")) != (True, DELTA_RULES_SHA256):
        raise GateError("c2_vector_scope_rules_equality")
    return {"counts": doc["counts"], "closed_delta_ids": doc["closed_delta_ids"],
            "status": doc["status"], "scenario_rows_discharged": False,
            "scenario_target_binding": "unbound:test_pump.py"}


def validate_fault_matrix():
    doc = load_json(FAULT_MATRIX_PATH, "fault_matrix")
    if doc.get("format") != "v25-m1-c2-fault-matrix-spec" or doc.get("v") != 1:
        raise GateError("c2_fault_matrix_format")
    if doc.get("counts") != FAULT_COUNTS or doc.get("status") != "input_spec_only_not_coverage_evidence":
        raise GateError("c2_fault_matrix_counts")
    if len(doc.get("cells", [])) != 60 or len(doc.get("fault_points", [])) != 10 or len(doc.get("failure_classes", [])) != 6:
        raise GateError("c2_fault_matrix_rows")
    ids = set()
    meaningful = na = 0
    for cell in doc["cells"]:
        if cell.get("id") in ids:
            raise GateError("c2_fault_matrix_duplicate")
        ids.add(cell.get("id"))
        if cell.get("applicability") == "meaningful":
            meaningful += 1
            expected = cell.get("expected")
            if not isinstance(expected, dict):
                raise GateError("c2_fault_matrix_expected")
            if expected.get("cell_resolution") == "use named_scenarios entries for exact expectations":
                required = {"binding_status", "branch_rule", "branch_selector", "branches", "cell_resolution"}
            else:
                required = {"debt_ids_shape", "dispatch_outcome_variant", "external_io", "journal_records",
                            "old_outcome_replacement_token_rpc_count", "outcome_class", "ownerstop_cause",
                            "settle_count_bound", "terminal"}
            if not required <= set(expected):
                raise GateError("c2_fault_matrix_expected_keys:" + str(cell.get("id")))
        elif cell.get("applicability") == "na":
            na += 1
            if not cell.get("na_reason"):
                raise GateError("c2_fault_matrix_na_reason")
        else:
            raise GateError("c2_fault_matrix_applicability")
    if (meaningful, na) != (35, 25):
        raise GateError("c2_fault_matrix_applicability_counts")
    return {"counts": doc["counts"], "status": doc["status"], "execution": "not_run"}


def validate_phase_sequence():
    doc = load_json(PHASE_SEQUENCE_PATH, "phase_sequence")
    if doc.get("format") != "v25-m1-c2-phase-equivalence-sequence-spec" or doc.get("v") != 1:
        raise GateError("c2_phase_format")
    if doc.get("counts") != PHASE_COUNTS or doc.get("status") != "input_spec_only_not_coverage_evidence":
        raise GateError("c2_phase_counts")
    sequence = doc.get("sequence", {})
    if len(sequence.get("scenarios", [])) != 4 or len(doc.get("open", [])) != 1:
        raise GateError("c2_phase_sequence_rows")
    return {"counts": doc["counts"], "open": doc["open"], "execution": "not_run"}


def validate_boundary_cases():
    doc = load_json(BOUNDARY_CASES_PATH, "boundary_cases")
    if doc.get("format") != "v25-m1-c2-boundary-cases-spec" or doc.get("v") != 1:
        raise GateError("c2_boundary_format")
    counts = doc.get("counts", {})
    if counts.get("cases") != BOUNDARY_COUNT or counts.get("open") != BOUNDARY_OPEN_COUNT:
        raise GateError("c2_boundary_counts")
    if len(doc.get("cases", [])) != BOUNDARY_COUNT or len(doc.get("open", [])) != BOUNDARY_OPEN_COUNT:
        raise GateError("c2_boundary_rows")
    open_ids = [row["id"] for row in doc["open"]]
    if sorted(open_ids) != sorted(BOUNDARY_OPEN_IDS):
        raise GateError("c2_boundary_open_ids")
    case_ids = set()
    for row in doc["cases"]:
        if row.get("id") in case_ids or row.get("id") in open_ids:
            raise GateError("c2_boundary_duplicate_or_open_overlap")
        case_ids.add(row.get("id"))
        source = row.get("source", {})
        source_case_sha_valid = bool(re.fullmatch(r"[0-9a-f]{64}", str(source.get("source_case_sha256"))))
        parent_case_sha_valid = bool(re.fullmatch(r"[0-9a-f]{64}", str(source.get("source_parent_case_sha256"))))
        if (row.get("binding_status") != "needs_test_binding" or not source.get("case_id")
                or not source.get("path") or not source.get("json_pointer")
                or not (source_case_sha_valid or parent_case_sha_valid)):
            raise GateError("c2_boundary_source_case_binding:" + str(row.get("id")))
    return {"counts": counts, "open_ids": open_ids, "execution": "not_run",
            "case_count": len(case_ids), "all_cases_require_explicit_driver_partition": True}


def validate_static_inputs():
    require_hash(PLAN_PATH, PLAN_SHA256, "plan")
    require_hash(GUARD_PATH, GUARD_SHA256, "guard")
    require_hash(LOCK_PATH, LOCK_SHA256, "cargo_lock")
    require_hash(WORKSPACE_MANIFEST, WORKSPACE_MANIFEST_SHA256, "workspace_manifest")
    require_hash(PUMP_MANIFEST, PUMP_MANIFEST_SHA256, "pump_manifest")
    require_hash(APPLICABILITY_PATH, APPLICABILITY_SHA256, "applicability")
    fixture = validate_fixture_manifest()
    ledger = validate_ledger()
    binding = validate_binding_report()
    delta = validate_delta_layer()
    vector_scope = validate_vector_scope()
    fault_matrix = validate_fault_matrix()
    phase = validate_phase_sequence()
    boundary = validate_boundary_cases()
    return {"fixture_manifest": {"sha256": FIXTURE_MANIFEST_SHA256, "artifacts": fixture["artifacts"]},
            "ledger": ledger, "binding_report": binding, "delta": delta, "vector_scope": vector_scope,
            "fault_matrix": fault_matrix, "phase_equivalence": phase, "boundary_cases": boundary,
            "plan_sha256": PLAN_SHA256, "guard_sha256": GUARD_SHA256,
            "cargo_lock_sha256": LOCK_SHA256, "workspace_manifest_sha256": WORKSPACE_MANIFEST_SHA256,
            "pump_manifest_sha256": PUMP_MANIFEST_SHA256, "applicability_sha256": APPLICABILITY_SHA256}


def validate_cargo_cache():
    if not CARGO_CACHE.is_dir():
        raise Unverified("C2-STOP-CARGO-CACHE:missing")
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
        raise Unverified("C2-STOP-CARGO-CACHE:" + ",".join(mismatches[:5]))
    semantic_rows = []
    mutable = {}
    mutable_names = {".global-cache", ".package-cache", ".package-cache-mutate"}
    logical = files = 0
    for item in sorted(CARGO_CACHE.rglob("*")):
        rel = item.relative_to(CARGO_CACHE).as_posix()
        if item.is_symlink():
            raise Unverified("C2-STOP-CARGO-CACHE:symlink")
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
    semantic_identity = sha256(canonical_bytes(semantic_rows))
    if semantic_identity != CARGO_CACHE_SEMANTIC_SHA256:
        raise Unverified("C2-STOP-CARGO-CACHE:semantic_drift")
    return {"packages": len(rows), "crate_files": len(crate_files),
            "inventory_sha256": sha256(canonical_bytes(rows)), "mismatches": [],
            "complete_file_count": files, "complete_logical_bytes": logical,
            "semantic_identity_sha256": semantic_identity,
            "mutable_metadata": mutable,
            "mutable_metadata_boundary": "only exact relative paths .global-cache, .package-cache, and .package-cache-mutate may differ or appear as Cargo metadata",
            "path": str(CARGO_CACHE), "offline_locked": True}


def cargo_cache_semantic_key(row):
    return {key: row[key] for key in ("packages", "crate_files", "inventory_sha256",
                                      "semantic_identity_sha256", "mismatches")}


def require_cargo_cache_unchanged(before, after, label):
    if cargo_cache_semantic_key(before) != cargo_cache_semantic_key(after):
        raise GateError("C2-STOP-CARGO-CACHE:drift:" + label)
    return {"before_after_equal": True,
            "mutable_metadata_drift": before.get("mutable_metadata") != after.get("mutable_metadata"),
            "semantic_identity_sha256": before["semantic_identity_sha256"]}


def semantic_input_records():
    paths = {
        "plan": PLAN_PATH, "guard": GUARD_PATH, "fixture_manifest": FIXTURE_MANIFEST_PATH,
        "obligation_ledger": LEDGER_PATH, "binding_report": BINDING_REPORT_PATH,
        "fault_matrix": FAULT_MATRIX_PATH, "vector_scope": VECTOR_SCOPE_PATH,
        "phase_equivalence_sequence": PHASE_SEQUENCE_PATH, "boundary_cases": BOUNDARY_CASES_PATH,
        "sql_boundary_scope": SQL_SCOPE_PATH,
        "delta_rules_gate": DELTA_RULES_GATE_PATH, "delta_rules_v5": DELTA_RULES_V5_PATH,
        "applicability": APPLICABILITY_PATH, "scenarios": SCENARIOS_PATH,
        "cargo_lock": LOCK_PATH, "workspace_manifest": WORKSPACE_MANIFEST, "pump_manifest": PUMP_MANIFEST,
        "cargo_tool": RUSTUP_CARGO, "cargo_toolchain_binary": CARGO, "rustc_tool": RUSTC, "uv_tool": UV,
    }
    for delta_id in DELTA_IDS:
        paths["delta_" + delta_id] = ROOT / "v25/vectors/v5/deltas" / (delta_id + ".json")
    records = {}
    for label, path in sorted(paths.items()):
        if not pathlib.Path(path).is_file():
            raise Unverified("c2_semantic_input_missing:" + label)
        records[label] = file_record(path)
    c2_rows = {}
    for path in static_source_paths():
        rel = path.relative_to(ROOT).as_posix()
        c2_rows[rel] = file_record(path)
    c2_rows["v25/rust/crates/pump/tests/c2_spine.rs"] = (file_record(C2_TEST_PATH) if C2_TEST_PATH.is_file()
                                                        else {"present": False})
    records["c2_rust_worktree_inputs"] = c2_rows
    for label, path in (("gate", ROOT / "v25/tests/test_c2_contract.py"),
                        ("build_profile", BUILD_PROFILE_PATH), ("identity_manifest", IDENTITY_MANIFEST_PATH)):
        if path.is_file():
            records[label] = file_record(path)
        else:
            records[label] = {"present": False}
    records["cargo_cache_identity"] = validate_cargo_cache()
    return records


def git_bytes(args, timeout=30):
    env = {"PATH": "/usr/bin:/bin", "LC_ALL": "C", "LANG": "C"}
    proc = subprocess.run(["git", *args], cwd=str(ROOT), env=env, stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout)
    if proc.returncode != 0:
        raise Unverified("c2_git_read_unavailable:" + args[0])
    return proc.stdout


def git_text(args, timeout=30):
    return git_bytes(args, timeout).decode("utf-8", "replace")


def git_blob_optional(revision, rel):
    env = {"PATH": "/usr/bin:/bin", "LC_ALL": "C", "LANG": "C"}
    proc = subprocess.run(["git", "show", revision + ":" + rel], cwd=str(ROOT), env=env,
                          stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          timeout=30)
    if proc.returncode != 0:
        return None
    return proc.stdout


def base_tree_files(path):
    output = git_text(["ls-tree", "-r", "--name-only", BASE_COMMIT, "--", path])
    return [line for line in output.splitlines() if line]


def compare_protected_path(path):
    base_files = base_tree_files(path)
    rows = []
    drift = []
    missing = []
    head_drift = []
    for rel in base_files:
        base_raw = git_bytes(["show", BASE_COMMIT + ":" + rel])
        head_raw = git_blob_optional("HEAD", rel)
        disk = ROOT / rel
        exists = disk.is_file()
        current = disk.read_bytes() if exists else b""
        row = {"path": rel, "base_sha256": sha256(base_raw), "base_size": len(base_raw),
               "head_present": head_raw is not None,
               "head_sha256": sha256(head_raw) if head_raw is not None else None,
               "head_equals_base": head_raw == base_raw,
               "worktree_equals_head": exists and head_raw is not None and current == head_raw,
               "exists_in_worktree": exists,
               "worktree_sha256": sha256(current) if exists else None,
               "worktree_size": len(current) if exists else None,
               "bytes_equal": exists and current == base_raw}
        rows.append(row)
        if head_raw != base_raw:
            head_drift.append(rel)
        if not exists:
            missing.append(rel)
        elif not row["bytes_equal"]:
            drift.append(rel)
    extra = []
    disk_path = ROOT / path
    if disk_path.is_dir():
        base_set = set(base_files)
        for item in sorted(disk_path.rglob("*")):
            if item.is_file() and ".git" not in item.parts:
                rel = item.relative_to(ROOT).as_posix()
                if rel not in base_set:
                    extra.append(rel)
    return {"input": path, "base_file_count": len(base_files), "rows_equal": len(rows) - len(drift) - len(missing),
            "missing": missing, "drift": drift, "head_drift": head_drift, "extra": extra,
            "rows_sha256": sha256(canonical_bytes(rows))}


def static_source_paths():
    paths = []
    for entry in C2_SOURCE_ROOTS:
        path = ROOT / entry
        if path.is_file():
            paths.append(path)
        elif path.is_dir():
            paths.extend(sorted(path.rglob("*.rs")))
    return sorted(set(paths))


def rust_string_literals(text):
    out = []
    for match in re.finditer(r'(?:r#*")(.*?)("#*)|(?:b?")((?:\\.|[^"\\])*)(")', text, re.S):
        out.append(match.group(1) if match.group(1) is not None else match.group(3))
    return out


def scan_c2_sources():
    paths = static_source_paths()
    missing = []
    if not C2_TEST_PATH.is_file():
        missing.append("v25/rust/crates/pump/tests/c2_spine.rs")
    required_roots = [ROOT / "v25/rust/crates/pump/src/dispatch.rs", ROOT / "v25/rust/crates/pump/src/worker.rs",
                      ROOT / "v25/rust/crates/pump/src/plugins.rs"]
    for path in required_roots:
        if not path.is_file():
            missing.append(path.relative_to(ROOT).as_posix())
    sql_hits = []
    driver_hits = []
    secret_hits = []
    file_rows = []
    sql_pattern = re.compile(r"\b(SELECT|INSERT|UPDATE|DELETE|BEGIN|COMMIT|ROLLBACK|COPY|CALL|DO|SET)\b|v24\.", re.I)
    driver_pattern = re.compile(r"tokio_postgres|postgres::|postgresql://|postgres://|\bDbConn(?:ection)?\b")
    for path in paths:
        rel = path.relative_to(ROOT).as_posix()
        raw = path.read_bytes()
        text = raw.decode("utf-8", "replace")
        file_rows.append({"path": rel, "size": len(raw), "sha256": sha256(raw)})
        for literal in rust_string_literals(text):
            if sql_pattern.search(literal):
                sql_hits.append(rel)
        for line_number, line in enumerate(text.splitlines(), 1):
            if driver_pattern.search(line):
                driver_hits.append(rel + ":" + str(line_number))
        try:
            scan_bytes(raw)
        except SecretDetected:
            secret_hits.append(rel)
    if sql_hits or driver_hits or secret_hits:
        raise GateError("c2_static_source_scan:" + canonical_bytes({
            "sql_or_protocol_string_hits": sorted(set(sql_hits)),
            "direct_driver_hits": sorted(set(driver_hits)),
            "secret_hits": sorted(set(secret_hits))}).decode("utf-8"))
    return {"files": file_rows, "file_count": len(file_rows), "missing": sorted(missing),
            "sql_or_protocol_string_hits": [], "direct_driver_hits": [], "secret_hits": [],
            "scan_rule": "string literals scanned for SQL/protocol text; source scanned for direct postgres driver tokens"}


def validate_no_false_m1_discharge():
    scenarios = load_json(SCENARIOS_PATH, "scenarios_m1")
    rows = scenarios.get("scenarios", [])
    targets = [row for row in rows if str(row.get("id", "")).startswith("M1-TARGET:")]
    delta_targets = [row for row in targets if str(row.get("id", "")).startswith("M1-TARGET:D-")]
    if len(delta_targets) != 6 or any(row.get("source") != "v25/tests/test_pump.py" for row in delta_targets):
        raise GateError("c2_scenario_target_binding")
    if (ROOT / "v25/tests/test_pump.py").exists():
        raise GateError("c2_test_pump_false_surface_present")
    vector_scope = load_json(VECTOR_SCOPE_PATH, "vector_scope")
    out = vector_scope.get("out_of_scope", {})
    if out.get("scenario_target_binding") != "unbound:test_pump.py" or out.get("m1_target_row_count") != 74:
        raise GateError("c2_vector_scope_false_discharge_boundary")
    return {"m1_target_rows": len(targets), "delta_target_rows": len(delta_targets),
            "scenario_rows_discharged": False, "scenario_target_binding": "unbound:test_pump.py",
            "test_pump_present": False, "false_discharge": False}


def candidate_tree_records():
    rows = []
    root = ROOT / "v25"
    for path in sorted(root.rglob("*")):
        if not path.is_file() or path.is_symlink():
            continue
        rel = path.relative_to(ROOT).as_posix()
        if rel.startswith("v25/rust/target/") or "__pycache__" in path.parts or path.suffix == ".pyc":
            continue
        rows.append({"path": rel, "size": path.stat().st_size, "sha256": sha_file(path)})
    return {"file_count": len(rows), "digest": sha256(canonical_bytes(rows)),
            "exclusions": ["v25/rust/target/**", "**/__pycache__/**", "*.pyc"]}


def source_control_state():
    head = git_text(["rev-parse", "HEAD"]).strip()
    branch = git_text(["branch", "--show-current"]).strip()
    index = git_bytes(["ls-files", "-s"])
    worktree = git_bytes(["status", "--porcelain=v1", "--", "v25"])
    return {"head": head, "branch": branch, "index_sha256": sha256(index),
            "worktree_v25_status_sha256": sha256(worktree),
            "worktree_v25_status_entries": len([line for line in worktree.splitlines() if line])}


def identity_snapshot(label):
    inputs = semantic_input_records()
    state = source_control_state()
    tree = candidate_tree_records()
    snapshot = {"label": label, "head": state["head"], "branch": state["branch"],
                "index_sha256": state["index_sha256"],
                "worktree_v25_status_sha256": state["worktree_v25_status_sha256"],
                "candidate_tree_digest": tree["digest"],
                "candidate_tree_file_count": tree["file_count"],
                "candidate_tree_exclusions": tree["exclusions"],
                "semantic_inputs": inputs,
                "actual_consumed_bytes_sha256": sha256(canonical_bytes(inputs))}
    material = dict(snapshot)
    material.pop("label")
    snapshot["snapshot_sha256"] = sha256(canonical_bytes(material))
    return snapshot


def prepare_build(evidence):
    started = time.monotonic()
    inputs = validate_static_inputs()
    cargo_cache = validate_cargo_cache()
    target = evidence / "target"
    mkdir_private(target)
    toolchain_probe = validate_toolchain_versions(evidence)
    record = {"format": "v25-c2-build-record", "v": 1, "stage": "C2", "phase": "prepare",
              "outcome": "pass", "acceptance": False, "development": True,
              "duration_s": time.monotonic() - started, "evidence_dir": str(evidence),
              "input_identities": inputs, "cargo_cache": cargo_cache, "toolchain_probe": toolchain_probe,
              "replay_driver_contract": {
                  "rust_test": "v25/rust/crates/pump/tests/c2_spine.rs",
                  "command": "cargo +1.96.0 test --manifest-path v25/rust/Cargo.toml -p pg-agent-pump --test c2_spine --no-default-features --features gate-fake --locked --offline -- --nocapture",
                  "seed_env": "PG_AGENT_C2_SEED", "seed_dir_env": "PG_AGENT_C2_SEED_DIR",
                  "required_output": "c2-driver-result.json",
                  "required_closure_output": "c2-ledger-closure.json",
                  "output_mode": "0600_O_EXCL_private",
                  "result_enum": ["pass", "incomplete_open"],
                  "ledger_contract": "S0b input ledger remains all-UNBOUND; sidecar closure evidence is additive closure evolution with derived counts",
                  "coverage_contract": "all 60 fault cells and all 54 boundary cases must be explicitly partitioned into executed/not_covered; BC-OPEN-* and PE-OPEN-* must be named exactly",
                  "missing_output_status": "unverified_incomplete_not_pass"},
              "l2_regression_commands": regression_command_records(),
              "resource_real_backend": "not_in_m1_c2",
              "not_run": {"replay": "not_run", "controls": "not_run", "l2": "not_run",
                           "delta_target_behavior": "not_run", "fault_matrix": "not_run",
                           "phase_equivalence": "not_run", "l3_sql_boundary": "not_run_u15_pg18_blocked"},
              "candidate_prerequisites": {"c2_build_profile.json": "present" if BUILD_PROFILE_PATH.is_file() else "missing_s10",
                                           "c2_identity_manifest.json": "present" if IDENTITY_MANIFEST_PATH.is_file() else "missing_s10",
                                           "status": "development_only_not_candidate"}}
    record["evidence_modes"] = validate_evidence_modes(evidence)
    return record


def regression_command_records():
    rows = []
    for label, tail in REGRESSION_ARGV_TAIL:
        fmt = label == "fmt"
        rows.append({"id": label, "display": "cargo +1.96.0 " + " ".join(tail),
                     "argv": [str(RUSTUP_CARGO), "+1.96.0", *tail],
                     "offline": "not_applicable_cargo_fmt_no_lockfile_or_network_flag" if fmt else True,
                     "locked": "not_applicable_cargo_fmt_no_lockfile_or_network_flag" if fmt else True,
                     "network": "denied_by_sandbox" if fmt else "denied_by_sandbox_and_cargo_offline"})
    return rows


def load_build_record(path):
    if path is None:
        raise Unverified("c2_build_record_missing_argument")
    path = pathlib.Path(path)
    if not path.is_file() or path.name != "build-record.json":
        raise Unverified("c2_build_record_unavailable")
    record = strict_json(path.read_bytes(), "build_record")
    if record.get("format") != "v25-c2-build-record" or record.get("acceptance") is not False:
        raise GateError("c2_build_record_shape")
    record["_path"] = str(path)
    return record


def controls_phase(evidence, build_record, candidate=False):
    started = time.monotonic()
    sentinel = sentinel_for(evidence, "controls")
    inputs = validate_static_inputs()
    scan = scan_c2_sources()
    if scan["missing"]:
        raise Unverified("c2_spine_source_or_driver_missing:" + ",".join(scan["missing"]))
    strict_rows = []
    strict_drift = []
    strict_missing = []
    strict_head_drift = []
    for path in STRICT_PROTECTED_PATHS:
        row = compare_protected_path(path)
        relevant_extra = [rel for rel in row["extra"]
                          if "__pycache__/" not in rel and not rel.endswith(".pyc")]
        strict_rows.append({"input": row["input"], "base_file_count": row["base_file_count"],
                            "missing": row["missing"], "drift": row["drift"],
                            "head_drift": row["head_drift"], "extra": row["extra"],
                            "relevant_extra": relevant_extra,
                            "rows_sha256": row["rows_sha256"]})
        strict_drift.extend(row["drift"])
        strict_drift.extend(relevant_extra)
        strict_missing.extend(row["missing"])
        strict_head_drift.extend(row["head_drift"])
    if strict_missing or strict_drift or strict_head_drift:
        raise GateError("C2-STOP-FROZEN-DRIFT:" + canonical_bytes({"missing": strict_missing, "drift": strict_drift,
                                                                   "head_drift": strict_head_drift}).decode("utf-8"))
    seam_authorization = validate_og8_seam_allowlist()
    seam_rows = seam_authorization["rows"]
    cargo = {"cargo_lock_sha256": require_hash(LOCK_PATH, LOCK_SHA256, "cargo_lock"),
             "workspace_manifest_sha256": require_hash(WORKSPACE_MANIFEST, WORKSPACE_MANIFEST_SHA256, "workspace_manifest"),
             "pump_manifest_sha256": require_hash(PUMP_MANIFEST, PUMP_MANIFEST_SHA256, "pump_manifest"),
             "drift": False, "new_dependencies": "not_evaluated_because_manifest_bytes_are_pinned"}
    scenario = validate_no_false_m1_discharge()
    profile_state = {"build_profile_present": BUILD_PROFILE_PATH.is_file(),
                     "identity_manifest_present": IDENTITY_MANIFEST_PATH.is_file()}
    snap1 = identity_snapshot("controls-a")
    snap2 = identity_snapshot("controls-b")
    snapshots_equal = snap1["snapshot_sha256"] == snap2["snapshot_sha256"]
    if not snapshots_equal:
        raise GateError("C2-STOP-IDENTITY-INCOMPLETE:controls_snapshot_drift")
    modes = validate_evidence_modes(evidence)
    secret_scan = scan_evidence(evidence, sentinel)
    record = {"format": "v25-c2-controls-receipt", "v": 1, "stage": "C2", "phase": "controls",
              "outcome": "pass", "acceptance": False, "development": True,
              "duration_s": time.monotonic() - started, "input_identities": inputs,
              "static_source_scan": scan, "strict_protected_paths": strict_rows,
              "og8_seam_candidate_paths": seam_rows, "og8_seam_authorization": seam_authorization,
              "cargo_manifest_lock": cargo,
              "plan_sha256": PLAN_SHA256, "fixture_manifest_sha256": FIXTURE_MANIFEST_SHA256,
              "scenario_boundary": scenario, "resource_real_backend": "not_in_m1_c2",
              "u15_s11": {"u15_status": "BLOCKED_EXPLICIT", "pg18_server": "absent_in_binding_probe",
                           "l3_sql_boundary": "not_run", "s11": "not_discharged"},
              "m1_target_rows": {"discharged": False, "status": "not_discharged",
                                  "scenario_target_binding": "unbound:test_pump.py"},
              "identity_snapshots_equal": snapshots_equal, "identity_snapshot_sha256": snap1["snapshot_sha256"],
              "candidate_prerequisites": profile_state, "evidence_modes": modes, "secret_scan": secret_scan,
              "not_run": {"replay": "not_run", "l2": "not_run", "l3": "not_run"},
              "build_record_sha256": sha_file(build_record["_path"])}
    return record


def string_id_list(value, label):
    if not isinstance(value, list) or any(not isinstance(item, str) or not item for item in value):
        raise GateError(label + ":id_list")
    if len(set(value)) != len(value):
        raise GateError(label + ":duplicate_ids")
    return list(value)


def partition_exact(all_ids, executed_ids, open_ids, label):
    all_set = set(all_ids)
    executed_set = set(executed_ids)
    open_set = set(open_ids)
    if not executed_set <= all_set or not open_set <= all_set:
        raise GateError(label + ":id_outside_scope")
    if executed_set & open_set or executed_set | open_set != all_set:
        raise GateError(label + ":not_exact_partition")
    return {"executed": sorted(executed_set), "not_covered": sorted(open_set), "complete": not open_set}


def validate_driver_result(path, seed, sentinel):
    if not path.is_file():
        raise Unverified("c2_driver_result_missing:not_executed_or_integration_contract_not_implemented")
    mode = stat.S_IMODE(path.stat().st_mode)
    if mode != 0o600:
        raise EvidenceError("c2_driver_result_mode")
    raw = path.read_bytes()
    scan_bytes(raw, sentinel)
    doc = strict_json(raw, "c2_driver_result")
    if doc.get("format") != "v25-c2-driver-result" or doc.get("v") != 1:
        raise GateError("c2_driver_result_format")
    if doc.get("seed") != seed:
        raise GateError("c2_driver_result_seed")
    if doc.get("result") not in ("pass", "incomplete_open"):
        raise GateError("c2_driver_result_result_enum")
    required = ["normalized_trace", "ledger_closure", "delta", "fault_matrix", "phase_equivalence",
                "boundary_cases", "owner_isolation", "external_io", "wall_seconds"]
    missing = [key for key in required if key not in doc]
    if missing:
        raise Unverified("c2_driver_result_incomplete:" + ",".join(missing))
    if not isinstance(doc.get("wall_seconds"), (int, float)) or not math.isfinite(doc["wall_seconds"]) or doc["wall_seconds"] < 0:
        raise GateError("c2_driver_wall_seconds")

    closure_evidence = validate_ledger_closure_evidence(path, doc.get("ledger_closure"), sentinel)

    delta = doc.get("delta", {})
    per_case = delta.get("per_case")
    if not isinstance(per_case, list) or not per_case:
        raise Unverified("c2_driver_delta_per_case_missing")
    delta_ids = []
    for row in per_case:
        if not isinstance(row, dict) or row.get("delta_id") not in DELTA_IDS:
            raise GateError("c2_driver_delta_per_case_shape")
        delta_ids.append(row["delta_id"])
    delta_ids_complete = set(delta_ids) == set(DELTA_IDS)
    target_behavior_ok = delta.get("target_behavior_ok") is True
    expected_rust_ok = delta.get("expected_rust_ok") is True
    target_digest = delta.get("target_digest")
    if (target_behavior_ok or expected_rust_ok) and not (isinstance(target_digest, str) and re.fullmatch(r"[0-9a-f]{64}", target_digest)):
        raise GateError("c2_driver_delta_target_digest")
    delta_complete = delta_ids_complete and target_behavior_ok and expected_rust_ok

    fault_spec = load_json(FAULT_MATRIX_PATH, "fault_matrix")
    all_fault_ids = [row["id"] for row in fault_spec["cells"]]
    meaningful_fault_ids = [row["id"] for row in fault_spec["cells"] if row.get("applicability") == "meaningful"]
    na_fault_ids = [row["id"] for row in fault_spec["cells"] if row.get("applicability") == "na"]
    fault = doc.get("fault_matrix", {})
    accounted_fault = string_id_list(fault.get("accounted_cell_ids"), "c2_driver_fault_accounted")
    if set(accounted_fault) != set(all_fault_ids) or len(accounted_fault) != 60:
        raise GateError("c2_driver_fault_accounting_not_all_60")
    executed_fault = string_id_list(fault.get("executed_cell_ids", []), "c2_driver_fault_executed")
    open_fault = string_id_list(fault.get("not_covered_cell_ids", []), "c2_driver_fault_open")
    fault_partition = partition_exact(meaningful_fault_ids, executed_fault, open_fault, "c2_driver_fault_meaningful")
    na_reported = string_id_list(fault.get("na_cell_ids", []), "c2_driver_fault_na")
    if set(na_reported) != set(na_fault_ids):
        raise GateError("c2_driver_fault_na_not_exact_25")
    if fault.get("executed_meaningful_cells") != len(executed_fault) or fault.get("cells_accounted") != 60:
        raise GateError("c2_driver_fault_counts_not_derived")
    fault_complete = fault_partition["complete"]

    phase_spec = load_json(PHASE_SEQUENCE_PATH, "phase_sequence")
    phase_ids = [row["id"] for row in phase_spec["sequence"]["scenarios"]]
    phase = doc.get("phase_equivalence", {})
    phase_scenarios = string_id_list(phase.get("scenario_ids", []), "c2_driver_phase_scenarios")
    if set(phase_scenarios) != set(phase_ids):
        raise GateError("c2_driver_phase_scenarios_not_exact")
    phase_open = string_id_list(phase.get("open_not_covered_ids", []), "c2_driver_phase_open")
    if not set(phase_open) <= set(PHASE_OPEN_IDS):
        raise GateError("c2_driver_phase_open_id_not_named")
    phase_complete = phase.get("result") == "pass" and not phase_open

    boundary_spec = load_json(BOUNDARY_CASES_PATH, "boundary_cases")
    all_boundary_ids = [row["id"] for row in boundary_spec["cases"]]
    boundary = doc.get("boundary_cases", {})
    accounted_boundary = string_id_list(boundary.get("accounted_case_ids", []), "c2_driver_boundary_accounted")
    if set(accounted_boundary) != set(all_boundary_ids) or len(accounted_boundary) != BOUNDARY_COUNT:
        raise GateError("c2_driver_boundary_accounting_not_all_54")
    executed_boundary = string_id_list(boundary.get("executed_case_ids", []), "c2_driver_boundary_executed")
    open_boundary_cases = string_id_list(boundary.get("not_covered_case_ids", []), "c2_driver_boundary_open_cases")
    boundary_partition = partition_exact(all_boundary_ids, executed_boundary, open_boundary_cases, "c2_driver_boundary_cases")
    if boundary.get("executed") != len(executed_boundary) or boundary.get("accounted") != BOUNDARY_COUNT:
        raise GateError("c2_driver_boundary_counts_not_derived")
    open_accounted = string_id_list(boundary.get("open_requirements_accounted_ids", []), "c2_driver_boundary_open_accounted")
    if set(open_accounted) != set(BOUNDARY_OPEN_IDS):
        raise GateError("c2_driver_boundary_open_requirements_not_exact")
    covered_open = string_id_list(boundary.get("covered_open_requirement_ids", []), "c2_driver_boundary_covered_open")
    open_not_covered = string_id_list(boundary.get("open_not_covered_ids", []), "c2_driver_boundary_open_not_covered")
    open_partition = partition_exact(BOUNDARY_OPEN_IDS, covered_open, open_not_covered, "c2_driver_boundary_open_requirements")
    boundary_complete = boundary_partition["complete"] and open_partition["complete"]

    owner = doc.get("owner_isolation", {})
    external = doc.get("external_io", {})
    owner_complete = owner.get("state") == "proven"
    external_complete = external.get("state") == "proven"
    if doc.get("scenario_rows_discharged") is not False:
        raise GateError("c2_driver_false_scenario_discharge")

    final_complete = all((closure_evidence["closure_complete"], delta_complete, fault_complete,
                          phase_complete, boundary_complete, owner_complete, external_complete))
    claimed = doc.get("result")
    if claimed == "pass" and not final_complete:
        raise GateError("c2_driver_result_overclaims_pass")
    if claimed == "incomplete_open" and final_complete:
        raise GateError("c2_driver_result_underclaims_complete_pass")
    normalized = canonical_bytes(doc["normalized_trace"])
    return {"document": doc, "normalized_digest": sha256(normalized),
            "result_file": file_record(path), "ledger_closure": closure_evidence["counts"],
            "ledger_closure_evidence": closure_evidence,
            "final_complete": final_complete,
            "coverage": {"ledger_complete": closure_evidence["closure_complete"],
                          "delta_complete": delta_complete, "fault_matrix_complete": fault_complete,
                          "phase_equivalence_complete": phase_complete, "boundary_cases_complete": boundary_complete,
                          "owner_isolation_complete": owner_complete, "external_io_complete": external_complete},
            "named_open": {"boundary": sorted(open_not_covered), "phase_equivalence": sorted(phase_open),
                            "boundary_cases_not_covered": sorted(open_boundary_cases),
                            "fault_cells_not_covered": sorted(open_fault)},
            "delta": {"per_case": per_case, "per_case_count": len(per_case),
                      "target_behavior_ok": target_behavior_ok, "expected_rust_ok": expected_rust_ok,
                      "target_digest": target_digest}}


def execute_replay(evidence, build_record, seed, sentinel, label_prefix=None):
    started = time.monotonic()
    validate_static_inputs()
    if not C2_TEST_PATH.is_file():
        raise Unverified("c2_integration_driver_missing:v25/rust/crates/pump/tests/c2_spine.rs")
    seed_dir = evidence / (label_prefix or f"seed{seed}")
    mkdir_private(seed_dir)
    driver_input = {"format": "v25-c2-driver-input", "v": 1, "seed": seed,
                    "fixture_manifest_sha256": FIXTURE_MANIFEST_SHA256,
                    "fixture_artifacts": FIXTURE_ARTIFACTS,
                    "delta_ids": DELTA_IDS,
                    "required_result_contract": {
                        "format": "v25-c2-driver-result", "v": 1, "file": "c2-driver-result.json", "mode": "0600",
                        "result_enum": ["pass", "incomplete_open"],
                        "ledger_closure_file": "c2-ledger-closure.json",
                        "ledger_closure_format": "v25-m1-c2-obligation-ledger-closure",
                        "fault_cells_accounted": 60, "boundary_cases_accounted": BOUNDARY_COUNT,
                        "named_open_ids": {"boundary": BOUNDARY_OPEN_IDS, "phase_equivalence": PHASE_OPEN_IDS},
                        "pass_means": "every final coverage flag complete; explicit open subsets require incomplete_open"
                    },
                    "scenario_rows_discharged": False,
                    "resource_real_backend": "not_in_m1_c2"}
    input_meta = write_json(seed_dir / "driver-input.json", driver_input, sentinel=sentinel)
    env = cargo_env(evidence, evidence / "target", sentinel)
    env["PG_AGENT_C2_SEED"] = str(seed)
    env["PG_AGENT_C2_SEED_DIR"] = str(seed_dir)
    cache_before = validate_cargo_cache()
    command_args = [RUSTUP_CARGO, "+1.96.0", "test", "--manifest-path", "v25/rust/Cargo.toml",
                    "-p", "pg-agent-pump", "--test", "c2_spine", "--no-default-features",
                    "--features", "gate-fake", "--locked", "--offline", "--", "--nocapture"]
    command, stdout, stderr = run_command("c2-driver-seed" + str(seed), command_args, env, ROOT,
                                          timeout=900, output_limit=16 * MIB)
    streams = write_command_streams(seed_dir, "driver", stdout, stderr, sentinel)
    require_command(command, "c2_driver")
    cache_after = validate_cargo_cache()
    cache_check = require_cargo_cache_unchanged(cache_before, cache_after, "replay")
    result_path = seed_dir / "c2-driver-result.json"
    result = validate_driver_result(result_path, seed, sentinel)
    enforce_evidence_modes(evidence)
    driver_state = result["document"]["result"]
    summary = {"seed": seed, "result": driver_state, "final_complete": result["final_complete"],
               "normalized_digest": result["normalized_digest"],
               "driver_result": result["result_file"], "ledger_closure": result["ledger_closure"],
               "ledger_closure_evidence": {key: result["ledger_closure_evidence"][key] for key in
                                            ("counts", "status_counts", "closure_complete", "entry_count", "schema")},
               "closure_acceptance": closure_acceptance_predicates(result["ledger_closure_evidence"]),
               "coverage": result["coverage"], "named_open": result["named_open"],
               "delta": result["delta"], "input": input_meta, "command": command,
               "cargo_cache": cache_check,
               "scenario_rows_discharged": False, "scenario_target_binding": "unbound:test_pump.py"}
    write_json(seed_dir / "comparison-summary.json", summary, sentinel=sentinel)
    return {"seed": seed, "result": driver_state, "final_complete": result["final_complete"],
            "wall_seconds": time.monotonic() - started,
            "evidence_bytes": tree_usage(seed_dir), "normalized_digest": result["normalized_digest"],
            "command": command, "streams": streams, "input": input_meta,
            "driver_result": result["result_file"], "summary": summary}


def validate_candidate_profile(path):
    if not path.is_file():
        raise Unverified("c2_candidate_prerequisite_missing:c2_build_profile.json")
    doc = load_json(path, "c2_build_profile")
    if doc.get("format") != "v25-c2-build-profile" or doc.get("v") != 1 or doc.get("stage") != "C2":
        raise GateError("c2_build_profile_format")
    required = {"base_commit": BASE_COMMIT, "branch": BRANCH, "cargo": str(RUSTUP_CARGO),
                "cargo_toolchain_binary": str(CARGO), "rustc": str(RUSTC),
                "cargo_home": str(CARGO_CACHE), "target_triple": TARGET_TRIPLE,
                "cargo_version": CARGO_VERSION_EXACT, "rustc_version": RUSTC_VERSION_EXACT,
                "gate_fake_features": "gate-fake", "live_http_features": "live-http",
                "guard": str(GUARD_PATH), "guard_sha256": GUARD_SHA256,
                "cargo_cache_semantic_identity_sha256": CARGO_CACHE_SEMANTIC_SHA256,
                "resource_real_backend": "not_in_m1_c2", "fixture_manifest_sha256": FIXTURE_MANIFEST_SHA256,
                "plan_sha256": PLAN_SHA256}
    for key, value in required.items():
        if doc.get(key) != value:
            raise GateError("c2_build_profile_drift:" + key)
    if doc.get("seed_policy", {}).get("seeds") != [0, 25]:
        raise GateError("c2_build_profile_seed_policy")
    env_expectations = doc.get("env_expectations", {})
    expected_env = {"RUSTUP_HOME": str(RUSTUP_HOME), "RUSTUP_TOOLCHAIN": "1.96.0",
                    "RUSTUP_AUTO_INSTALL": "0", "CARGO_NET_OFFLINE": "true"}
    for key, value in expected_env.items():
        if env_expectations.get(key) != value:
            raise GateError("c2_build_profile_env:" + key)
    commands = doc.get("regression_commands")
    expected_commands = regression_command_records()
    if not isinstance(commands, list) or len(commands) != len(expected_commands):
        raise GateError("c2_build_profile_commands")
    for actual, expected in zip(commands, expected_commands):
        for key in ("id", "display", "argv", "offline", "locked", "network"):
            if actual.get(key) != expected.get(key):
                raise GateError("c2_build_profile_commands:" + key)
    blocker = doc.get("u15_s11_blocker", {})
    if blocker.get("status") != "BLOCKED_EXPLICIT" or blocker.get("l3") != "not_run_not_discharged":
        raise GateError("c2_build_profile_u15_boundary")
    if doc.get("m1_complete") is not False or doc.get("full_m1_claim") is not False:
        raise GateError("c2_build_profile_false_m1_claim")
    return doc


def validate_identity_manifest(path):
    if not path.is_file():
        raise Unverified("c2_candidate_prerequisite_missing:c2_identity_manifest.json")
    doc = load_json(path, "c2_identity_manifest")
    if doc.get("format") != "v25-c2-identity-manifest" or doc.get("v") != 1 or doc.get("stage") != "C2":
        raise GateError("c2_identity_manifest_format")
    if doc.get("base_commit") != BASE_COMMIT or doc.get("branch") != BRANCH:
        raise GateError("c2_identity_base_branch")
    if doc.get("fixture_manifest_sha256") != FIXTURE_MANIFEST_SHA256:
        raise GateError("c2_identity_fixture_manifest")
    if doc.get("seed_policy", {}).get("seeds") != [0, 25] or doc.get("seed_policy", {}).get("identity_snapshots") != 4:
        raise GateError("c2_identity_seed_policy")
    cache = doc.get("cargo_cache", {})
    if (cache.get("path") != str(CARGO_CACHE) or cache.get("semantic_identity_sha256") != CARGO_CACHE_SEMANTIC_SHA256
            or cache.get("expected_packages") != 125 or cache.get("expected_crate_files") != 125):
        raise GateError("c2_identity_cargo_cache")
    expected_paths = set(STRICT_PROTECTED_PATHS) | set(OG8_SEAM_CANDIDATE_PATHS)
    rows = doc.get("protected_paths")
    if not isinstance(rows, list) or {row.get("path") for row in rows} != expected_paths:
        raise GateError("c2_identity_protected_paths")
    protection = {row.get("path"): row.get("protection") for row in rows}
    for path in STRICT_PROTECTED_PATHS:
        if protection.get(path) != "strict_frozen_base_bytes":
            raise GateError("c2_identity_protected_path_class")
    for path in OG8_SEAM_CANDIDATE_PATHS:
        if protection.get(path) != "og8_seam_candidate_compare_and_bind":
            raise GateError("c2_identity_protected_path_class")
    og8 = doc.get("og8_seam_allowance", {})
    base_hashes = og8.get("base_hashes", {})
    post_hashes = og8.get("post_seam_hashes", {})
    for path, expected in OG8_SEAM_ALLOWLIST.items():
        if (base_hashes.get(path) != expected["base_sha256"]
                or post_hashes.get(path) != expected["post_seam_sha256"]):
            raise GateError("c2_identity_og8_pin:" + path)
    validate_u5_amendment_doc(doc)
    artifacts = doc.get("input_artifacts")
    if not isinstance(artifacts, dict):
        raise GateError("c2_identity_input_artifacts")
    for rel, (expected_sha, expected_size) in FIXTURE_ARTIFACTS.items():
        row = artifacts.get(rel)
        if not isinstance(row, dict) or row.get("sha256") != expected_sha or row.get("size") != expected_size:
            raise GateError("c2_identity_fixture_artifact:" + rel)
    for key, path, expected in (
            ("plan", PLAN_PATH, PLAN_SHA256), ("cargo_lock", LOCK_PATH, LOCK_SHA256),
            ("workspace_manifest", WORKSPACE_MANIFEST, WORKSPACE_MANIFEST_SHA256),
            ("pump_manifest", PUMP_MANIFEST, PUMP_MANIFEST_SHA256)):
        row = artifacts.get(key)
        if not isinstance(row, dict) or row.get("sha256") != expected or row.get("path") != str(path.relative_to(ROOT)):
            raise GateError("c2_identity_input_artifact:" + key)
    for key, path in (("gate", ROOT / "v25/tests/test_c2_contract.py"),
                      ("sql_boundary_gate", ROOT / "v25/tests/test_sql_boundary.py"),
                      ("build_profile", BUILD_PROFILE_PATH), ("guard", GUARD_PATH)):
        row = artifacts.get(key)
        if (not isinstance(row, dict) or row.get("sha256") != sha_file(path)
                or row.get("size") != path.stat().st_size
                or row.get("path") != str(path.relative_to(ROOT))):
            raise GateError("c2_identity_input_artifact:" + key)
    surface = doc.get("authorized_c2_new_or_changed_surface", {})
    gate_artifacts = set(surface.get("gate_artifacts", []))
    required_gate_artifacts = {"v25/tests/test_c2_contract.py", "v25/tests/test_sql_boundary.py",
                               "v25/gate/c2_build_profile.json", "v25/gate/c2_identity_manifest.json",
                               "v25/gate/c2_deny_network.sb"}
    if not required_gate_artifacts <= gate_artifacts:
        raise GateError("c2_identity_gate_artifact_surface")
    new_rust = set(surface.get("new_rust", []))
    required_rust = {"v25/rust/crates/pump/tests/c2_fault_matrix.rs",
                     "v25/rust/crates/pump/tests/c2_owner_flow.rs",
                     "v25/rust/crates/pump/tests/c2_red_falsifiers.rs",
                     "v25/rust/crates/pump/tests/c2_spine.rs",
                     "v25/rust/crates/pump/tests/c2_spine_wire.rs",
                     "v25/rust/crates/pump/tests/c2_toollease_matrix.rs",
                     "v25/rust/crates/pump/tests/c2_vector_delta.rs",
                     "v25/rust/crates/pump/tests/c2_spine/bindings.rs",
                     "v25/rust/crates/pump/tests/c2_spine/cases_fault_matrix.rs",
                     "v25/rust/crates/pump/tests/c2_spine/cases_owner_flow.rs",
                     "v25/rust/crates/pump/tests/c2_spine/cases_red_falsifiers.rs",
                     "v25/rust/crates/pump/tests/c2_spine/cases_toollease.rs",
                     "v25/rust/crates/pump/tests/c2_spine/cases_units.rs",
                     "v25/rust/crates/pump/tests/c2_spine/cases_vector_delta.rs",
                     "v25/rust/crates/pump/tests/c2_spine/cases_wire.rs",
                     "v25/rust/crates/pump/tests/c2_spine/evidence.rs",
                     "v25/rust/crates/pump/tests/c2_spine/fake_pg.rs",
                     "v25/rust/crates/pump/tests/c2_spine/support.rs",
                     "v25/rust/crates/pump/tests/c2_spine/tool_fixture.rs"}
    if not required_rust <= new_rust:
        raise GateError("c2_identity_rust_test_surface")
    owner_note = surface.get("c2_owner_flow_integration", {})
    if owner_note.get("path") != "v25/rust/crates/pump/tests/c2_owner_flow.rs":
        raise GateError("c2_identity_owner_flow_integration_note")
    blocker = doc.get("u15_s11_blocker", {})
    if blocker.get("status") != "BLOCKED_EXPLICIT" or blocker.get("pg18_server") != "absent" or blocker.get("s11") != "not_discharged":
        raise GateError("c2_identity_u15_s11")
    if doc.get("resource_real_backend") != "not_in_m1_c2" or doc.get("full_m1_claim") is not False:
        raise GateError("c2_identity_scope_boundary")
    if doc.get("not_claimed") != ["M1 complete", "M1-SQL full gate", "M1-LANGUAGES full family", "C3", "C4", "C5", "G"]:
        raise GateError("c2_identity_not_claimed")
    return doc


def execute_regression_commands(evidence, sentinel):
    target = evidence / "target"
    mkdir_private(target)
    regression_dir = evidence / "regression"
    mkdir_private(regression_dir)
    rows = []
    cache_before = validate_cargo_cache()
    for row in regression_command_records():
        command, stdout, stderr = run_command("l2-" + row["id"], row["argv"], cargo_env(evidence, target, sentinel),
                                              ROOT, timeout=900, output_limit=16 * MIB)
        streams = write_command_streams(regression_dir, row["id"], stdout, stderr, sentinel)
        require_command(command, "c2_regression_" + row["id"])
        rows.append({"gate": row["id"], "result": "pass", "command": command, "streams": streams})
    cache_after = validate_cargo_cache()
    cache_check = require_cargo_cache_unchanged(cache_before, cache_after, "regression")
    for row in rows:
        row["cargo_cache"] = cache_check
    return rows


def prune_build_target_evidence(evidence, sentinel):
    target = evidence / "target"
    before = tree_usage(target)
    removed = False
    if target.exists():
        if target.is_symlink() or not target.is_dir() or not path_is_within(target, evidence):
            raise EvidenceError("c2_target_prune_path")
        shutil.rmtree(target)
        removed = True
    mkdir_private(target)
    record = {"format": "v25-c2-target-prune", "v": 1, "target": "target", "removed": removed,
              "before": before, "after": tree_usage(target),
              "boundary": "Cargo build artifacts are command scratch, not canonical evidence; receipt/command streams are retained"}
    meta = write_json(evidence / "target-pruned.json", record, sentinel=sentinel)
    record["receipt_file"] = meta
    return record


def receipt_seed(seed_result, before_digest, after_digest):
    return {"seed": seed_result["seed"], "result": seed_result["result"],
            "wall_seconds": seed_result["wall_seconds"], "evidence_bytes": seed_result["evidence_bytes"],
            "normalized_digest": seed_result["normalized_digest"],
            "identity_before_digest": before_digest, "identity_after_digest": after_digest}


def empty_closure():
    return {"done_when": "0/12", "families": "0/23", "cases": "0/798", "branches": "0/516", "refs": "0/4488"}


def closure_acceptance_predicates(closure_info):
    """Small machine-readable acceptance view over a validated closure document."""
    doc = closure_info.get("document") if isinstance(closure_info, dict) else None
    if not isinstance(doc, dict):
        return {"exact_denominators": False, "active_leaves_closed": False,
                "rollups_independent_predicates_proven": False, "owner_isolation_proven": False,
                "external_io_proven": False, "candidate_hash": None, "entries_sha256": None}
    counts = closure_info.get("counts", {})
    exact = counts == {"done_when": "12/12", "families": "23/23", "cases": "798/798",
                        "branches": "516/516", "refs": "4488/4488"}
    entries = doc.get("entries", [])
    active_leaves = (counts.get("cases") == "798/798" and counts.get("branches") == "516/516"
                     and all(entry.get("closure_kind") in ("behavioral", "typestate_successor")
                             for entry in entries if entry.get("kind") in ("case", "branch") and entry.get("status") == "CLOSED"))
    proof_refs_ok = True
    for entry in entries:
        if entry.get("status") != "CLOSED":
            continue
        if entry.get("kind") in ("done_when", "family") and not entry.get("proof_refs"):
            proof_refs_ok = False
        if entry.get("kind") == "function_ref" and not entry.get("mapped_obligation_ids"):
            proof_refs_ok = False
    rollups = (counts.get("done_when") == "12/12" and counts.get("families") == "23/23"
               and counts.get("refs") == "4488/4488" and proof_refs_ok)
    owner = doc.get("owner_isolation") if isinstance(doc.get("owner_isolation"), dict) else {}
    external = doc.get("external_io") if isinstance(doc.get("external_io"), dict) else {}
    return {"exact_denominators": exact,
            "active_leaves_closed": active_leaves,
            "rollups_independent_predicates_proven": rollups,
            "owner_isolation_proven": owner.get("state") == "proven",
            "external_io_proven": external.get("state") == "proven",
            "candidate_hash": doc.get("candidate_hash") if algebra_hex64(doc.get("candidate_hash")) else None,
            "canonical_closure_sha256": sha256(canonical_bytes(doc)),
            "entries_sha256": sha256(canonical_bytes(entries))}


def l2_phase(evidence, replacement_l3_receipt=None, assume_l3_receipt=None):
    started = time.monotonic()
    profile = validate_candidate_profile(BUILD_PROFILE_PATH)
    manifest = validate_identity_manifest(IDENTITY_MANIFEST_PATH)
    sentinel = sentinel_for(evidence, "l2")
    build_record = prepare_build(evidence)
    write_json(evidence / "build-record.json", build_record, sentinel=sentinel)
    controls_record = controls_phase(evidence, build_record, candidate=True)
    regression = execute_regression_commands(evidence, sentinel)
    seed_results = []
    snapshots = []
    seed_receipts = []
    for seed in SEEDS:
        before = identity_snapshot("before_seed" + str(seed))
        result = execute_replay(evidence, build_record, seed, sentinel)
        after = identity_snapshot("after_seed" + str(seed))
        snapshots.extend((before, after))
        seed_results.append(result)
        seed_receipts.append(receipt_seed(result, before["snapshot_sha256"], after["snapshot_sha256"]))
    identity_equal = len(set(row["snapshot_sha256"] for row in snapshots)) == 1
    if not identity_equal:
        raise GateError("C2-STOP-IDENTITY-INCOMPLETE:snapshot_drift")
    if seed_results[0]["normalized_digest"] != seed_results[1]["normalized_digest"]:
        raise ComparisonFailure("c2_seed_normalized_digest_drift")
    target_prune = prune_build_target_evidence(evidence, sentinel)
    enforce_evidence_modes(evidence)
    scan_evidence(evidence, sentinel)
    validate_evidence_modes(evidence)
    duration = time.monotonic() - started
    usage = tree_usage(evidence)
    ledger_closure = seed_results[0]["summary"]["ledger_closure"]
    delta_docs = [row["summary"].get("delta", {}) for row in seed_results]
    static_delta = build_record["input_identities"]["delta"]
    target_behavior_ok = all(row.get("target_behavior_ok") is True for row in delta_docs)
    expected_rust_ok = all(row.get("expected_rust_ok") is True for row in delta_docs)
    target_digests = {row.get("target_digest") for row in delta_docs}
    target_digest = next(iter(target_digests)) if len(target_digests) == 1 and target_behavior_ok else None
    coverage_complete = all(row.get("final_complete") is True for row in seed_results)
    l2_mechanics_pass = (identity_equal and len(seed_results) == 2
                         and seed_results[0]["normalized_digest"] == seed_results[1]["normalized_digest"]
                         and all(row["command"]["exit"] == 0 for row in seed_results)
                         and all(row["result"] == "pass" for row in regression))
    closure_predicates = [row["summary"].get("closure_acceptance", {}) for row in seed_results]
    exact_denominators = all(row.get("exact_denominators") is True for row in closure_predicates)
    active_leaves_closed = all(row.get("active_leaves_closed") is True for row in closure_predicates)
    rollups_independent_proven = all(row.get("rollups_independent_predicates_proven") is True for row in closure_predicates)
    owner_isolation_proven = all(row.get("owner_isolation_proven") is True for row in closure_predicates)
    external_io_proven = all(row.get("external_io_proven") is True for row in closure_predicates)
    seed_closure_hashes = [row.get("canonical_closure_sha256") for row in closure_predicates]
    seed_closures_byte_equal = (len(seed_closure_hashes) == 2 and seed_closure_hashes[0] is not None
                                 and seed_closure_hashes[0] == seed_closure_hashes[1])
    closure_candidate_hashes = [row.get("candidate_hash") for row in closure_predicates]
    development_candidate_hash = snapshots[0]["candidate_tree_digest"]
    receipt_candidate_hash = None

    l3_mode = "ordinary_offline_no_receipt"
    l3_validation = {"receipt_valid": False,
                     "handoffs": {handoff: "open" for handoff in ALGEBRA_REQUIRED_HANDOFFS},
                     "projection_pass": False, "synthetic": False,
                     "errors": ["replacement_receipt_not_supplied"]}
    l3_strict_errors = []
    receipt_input_meta = None
    if replacement_l3_receipt or assume_l3_receipt:
        projection_only = assume_l3_receipt is not None
        input_path = assume_l3_receipt if projection_only else replacement_l3_receipt
        loaded = load_replacement_l3_input(input_path, sentinel)
        if isinstance(loaded.get("receipt"), dict):
            receipt_candidate_hash = (loaded["receipt"].get("candidate", {}).get("manifest_hash")
                                      if isinstance(loaded["receipt"].get("candidate"), dict)
                                      else loaded["receipt"].get("assumed_candidate_hash"))
        catalog_info = load_recipe_row_handoff_catalog()
        validation_context = "algebra_fixture" if projection_only else "production"
        output, hard_errors, projection_valid, details = replacement_l3_validate_receipt_strict(
            loaded["receipt"], development_candidate_hash, projection_mode=projection_only,
            catalog_info=catalog_info, evidence_graph=loaded.get("evidence_graph"),
            validation_context=validation_context,
            residual_requirement_ids=loaded.get("residual_requirement_ids"),
            assume_residual_selection=projection_only,
            require_evidence_graph=not projection_only)
        l3_validation = dict(output)
        l3_validation["projection_pass"] = projection_valid
        l3_validation["hard_errors"] = hard_errors
        l3_strict_errors = details.get("strict_errors", [])
        l3_mode = "assume_projection_only" if projection_only else "replacement_authoritative_candidate"
        receipt_input_meta = file_record(input_path)
    l3_handoffs_closed = (l3_validation.get("receipt_valid") is True
                          and all(state == "discharged" for state in l3_validation.get("handoffs", {}).values())
                          and sorted(l3_validation.get("handoffs", {})) == sorted(ALGEBRA_REQUIRED_HANDOFFS)
                          and l3_mode == "replacement_authoritative_candidate")
    candidate_hashes_seen = list(closure_candidate_hashes)
    if receipt_candidate_hash is not None:
        candidate_hashes_seen.append(receipt_candidate_hash)
    same_candidate = (candidate_hashes_seen[0] is not None
                      and all(value == candidate_hashes_seen[0] for value in candidate_hashes_seen))

    final_l2_criteria_pass = (l2_mechanics_pass and coverage_complete and target_behavior_ok
                              and expected_rust_ok and target_digest is not None
                              and exact_denominators and active_leaves_closed
                              and rollups_independent_proven and owner_isolation_proven
                              and external_io_proven and same_candidate and seed_closures_byte_equal)
    no_signoff_or_prose_input = True
    acceptance_predicates = {
        "exact_denominators": exact_denominators,
        "active_leaves_closed": active_leaves_closed,
        "rollups_independent_predicates_proven": rollups_independent_proven,
        "owner_isolation_proven": owner_isolation_proven,
        "external_io_proven": external_io_proven,
        "same_candidate_across_all_evidence": same_candidate,
        "seed_closures_byte_equal": seed_closures_byte_equal,
        "both_handoffs_discharged": l3_handoffs_closed,
        "no_signoff_or_prose_input": no_signoff_or_prose_input,
    }
    acceptance = final_l2_criteria_pass and all(acceptance_predicates.values())
    outcome = "pass" if acceptance else "incomplete"
    if replacement_l3_receipt and not l3_validation.get("receipt_valid"):
        outcome = "fail"
    acceptance_blocked_by = sorted(key for key, value in acceptance_predicates.items() if value is not True)
    record = {"format": "v25-c2-receipt", "v": 1, "stage": "C2", "phase": "l2",
              "outcome": outcome, "acceptance": acceptance, "c2_acceptance": acceptance,
              "development": True, "base_commit": BASE_COMMIT,
              "candidate_tree_digest": snapshots[0]["candidate_tree_digest"],
              "candidate_identity_class": "development_tree_digest_not_frozen_candidate_manifest",
              "build_profile_digest": sha_file(BUILD_PROFILE_PATH),
              "identity_manifest_digest": sha_file(IDENTITY_MANIFEST_PATH),
              "seeds": seed_receipts,
              "l2": {"total_wall_seconds": duration, "total_evidence_bytes": usage,
                      "identity_checks_equal": identity_equal, "head_index_worktree_checked": True,
                      "l2_mechanics_pass": l2_mechanics_pass,
                      "driver_coverage_complete": coverage_complete,
                      "final_l2_criteria_pass": final_l2_criteria_pass,
                      "target_prune": target_prune,
                      "l3_handoffs_closed": l3_handoffs_closed,
                      "acceptance_predicates": acceptance_predicates,
                      "acceptance_blocked_by": acceptance_blocked_by},
              "ledger": ledger_closure,
              "delta": {"per_case": delta_docs[0].get("per_case", []),
                         "observed_reference_ok": static_delta.get("observed_reference_ok") is True,
                         "rules_bytes_equal": static_delta.get("rules_bytes_equal") is True,
                         "hash_domain_ok": static_delta.get("hash_domain_ok") is True,
                         "target_behavior_ok": target_behavior_ok, "target_digest": target_digest,
                         "expected_rust_ok": expected_rust_ok, "scenario_rows_discharged": False,
                         "scenario_target_binding": "unbound:test_pump.py"},
              "l3_scope": {"scope_digest": None, "included_families": INCLUDED_SQL_FAMILIES,
                            "excluded_families": EXCLUDED_SQL_FAMILIES, "pgnum_rows": PGNUM_ROWS,
                            "rust_pg_evidence_digest": None},
              "handoffs": [
                  {"id": "PGNUM/i_live_reader_readback",
                   "status": "discharged" if l3_validation.get("handoffs", {}).get("PGNUM/i_live_reader_readback") == "discharged" else "not_discharged",
                   "evidence_digest": receipt_input_meta["sha256"] if receipt_input_meta else None, "command": "M1-SQL"},
                  {"id": "LANG-LIFECYCLE/rust_pg",
                   "status": "discharged" if l3_validation.get("handoffs", {}).get("LANG-LIFECYCLE/rust_pg") == "discharged" else "not_discharged",
                   "evidence_digest": receipt_input_meta["sha256"] if receipt_input_meta else None, "command": "M1-LANGUAGES"}],
              "l3": {"lifecycles": 1 if l3_validation.get("receipt_valid") is True else 0,
                      "evidence_digest": receipt_input_meta["sha256"] if receipt_input_meta else None,
                      "status": l3_mode,
                      "validation": {"receipt_valid": l3_validation.get("receipt_valid") is True,
                                      "handoffs": l3_validation.get("handoffs", {}),
                                      "projection_pass": l3_validation.get("projection_pass") is True,
                                      "synthetic": l3_validation.get("synthetic") is True,
                                      "errors": l3_validation.get("errors", []),
                                      "hard_errors": l3_validation.get("hard_errors", []),
                                      "strict_errors": l3_strict_errors},
                      "projection_only_never_authoritative": l3_mode == "assume_projection_only",
                      "ordinary_offline_no_receipt": l3_mode == "ordinary_offline_no_receipt"},
              "regression": [{"gate": row["gate"], "result": row["result"]} for row in regression],
              "resource_real_backend": "not_in_m1_c2",
              "not_claimed": ["M1 complete", "M1-SQL full gate", "M1-LANGUAGES full family", "C3", "C4", "C5", "G"],
              "controls": controls_record, "build_profile": {"sha256": sha_file(BUILD_PROFILE_PATH), "path": str(BUILD_PROFILE_PATH)},
              "identity_manifest": {"sha256": sha_file(IDENTITY_MANIFEST_PATH), "path": str(IDENTITY_MANIFEST_PATH)},
              "acceptance_boundary": "development receipt always acceptance:false even when mechanics pass; owner-signed final closeout is separate"}
    for _ in range(4):
        receipt_bytes = len(canonical_line(record))
        final_usage = dict(usage)
        final_usage["files"] += 1
        final_usage["logical_bytes"] += receipt_bytes
        final_usage["allocated_bytes"] += ((receipt_bytes + 511) // 512) * 512
        changed = record["l2"]["total_evidence_bytes"] != final_usage
        record["l2"]["total_evidence_bytes"] = final_usage
        if not changed:
            break
    if duration > L2_TIME_BUDGET_S or record["l2"]["total_evidence_bytes"]["logical_bytes"] > L2_EVIDENCE_BUDGET:
        raise GateError("C2-STOP-BUDGET")
    return record


# ---------------------------------------------------------------------------
# WI-C schema-v2 PASS acceptance algebra foundation.
#
# This section is deliberately independent from the legacy v1 closure reader
# above.  It is an offline fixture evaluator: it does not start PostgreSQL,
# does not execute lifecycle code, and does not treat owner rulings or signoff
# text as evidence.  The Rust c2_spine harness implements the same rules; the
# parity runner below requires byte-identical canonical result documents.

ALGEBRA_VECTOR_DIR = ROOT / "v25/tests/fixtures/c2_algebra"
ALGEBRA_CONTRACT_DIR = ROOT / "v25/tests/fixtures/c2_contract"
ALGEBRA_FORMAT = "v25-c2-pass-algebra-result"
ALGEBRA_VECTOR_FORMAT = "v25-c2-pass-algebra-vector"
ALGEBRA_ALGORITHM_VERSION = "schema-v2-foundation-1"
ALGEBRA_KINDS = ("done_when", "family", "case", "branch", "function_ref")
ALGEBRA_LEAF_KINDS = ("case", "branch")
ALGEBRA_PASS_CLOSURE_KINDS = ("behavioral", "typestate_successor")
ALGEBRA_CLOSURE_KINDS = ALGEBRA_PASS_CLOSURE_KINDS + (
    "typestate_compile_fail_unadmitted",
    "owner_ruling",
    "relocated",
    "derived_equivalence",
    "unbound",
    "invalid",
)
ALGEBRA_NON_PASS_CLOSURE_KINDS = tuple(kind for kind in ALGEBRA_CLOSURE_KINDS if kind not in ALGEBRA_PASS_CLOSURE_KINDS)
ALGEBRA_PROOF_STATES = ("not_proven", "proven", "violated")
ALGEBRA_REQUIRED_HANDOFFS = (
    "PGNUM/i_live_reader_readback",
    "LANG-LIFECYCLE/rust_pg",
)
ALGEBRA_OLD_RECEIPT_SHA256 = "14641d3fcd01cf4110086cfda4b855584959e87a1a774bfbe4a55213072c5f07"
ALGEBRA_OLD_LIFECYCLE_SHA256 = "a7024a812ca9d01bfaebabeae108a185d479f1154222826cce555d7a7ae42d32"
ALGEBRA_HEX_RE = re.compile(r"^[0-9a-f]{64}$")
ALGEBRA_OWNER_RS_PATH = "v25/rust/crates/pump/src/dispatch/owner.rs"
ALGEBRA_CARGO_LOCK_PATH = "v25/rust/Cargo.lock"
ALGEBRA_EXTRACTION_LEDGER_SHA256 = "f6e1ba6a644bc991bb5c6f6e0c3ae57b4eafb66589e0ea5cbd6fe9987e921483"
ALGEBRA_EXTRACTION_WI_A_PORT_MATRIX_SHA256 = "688f3084c97956107ffa6dae803da1a9c80bb17ab04b01be3ff99bfea5a1a63a"
ALGEBRA_EXTRACTION_CONTRACT_SOURCE_PATH = "docs/plans/v25-m1-c2-shared-worker-spine-plan-2026-11-29.md"
ALGEBRA_EXTRACTION_CONTRACT_SOURCE_LINE = 261
ALGEBRA_BRANCH_CONSERVATIVE_STATUS = "conservative_stronger_obligation_unresolved_original_direction"
ALGEBRA_BRANCH_STRUCTURAL_STATUS = "structurally_exact_terminal_or_handler_path"
ALGEBRA_FUNCTION_OCCURRENCE_UNRESOLVED = "unresolved_whether_parent_dependency_requires_all_occurrences_or_another_exact_occurrence_rule"
ALGEBRA_ADDITIONAL_PREDICATES_UNRESOLVED = "unresolved_no_additional_machine_checkable_predicates_extractable_from_accessible_authoritative_text"
ALGEBRA_EXTRACTION_SPECS = {
    "branch_arm_obligations": {
        "consumer_format": "v25-c2-branch-arm-obligations",
        "extraction_format": "v25-c2-contract-extraction-branch-arm-obligations",
        "id_field": "obligation_id",
        "filename": "branch_arm_obligations.json",
        "sha256": "6bf589f54032ae187bb1661d206e14a3affb1cb2ec9a6b5aec9e6a52c089a970",
    },
    "function_ref_dependency_map": {
        "consumer_format": "v25-c2-function-ref-dependency-map",
        "extraction_format": "v25-c2-contract-extraction-function-ref-dependency-map",
        "id_field": "function_ref_id",
        "filename": "function_ref_dependency_map.json",
        "sha256": "70c5b5ef955fb4c2cfe346fd57b30ce447eb8175a91be483b4b8cbfe35081860",
    },
    "independent_predicates": {
        "consumer_format": "v25-c2-independent-predicate-inventory",
        "extraction_format": "v25-c2-contract-extraction-independent-predicate-inventory",
        "id_field": "parent_id",
        "filename": "independent_predicate_inventory.json",
        "sha256": "5188be0c4db8ee21f6ba31babaafd7e1924ddac1ef5af476e7b9e454bf76e4eb",
    },
}


def algebra_sha(value):
    return sha256(canonical_bytes(value))


def algebra_hex64(value):
    return isinstance(value, str) and bool(ALGEBRA_HEX_RE.fullmatch(value))


def algebra_nonempty_string(value):
    return isinstance(value, str) and bool(value)


def algebra_unique_append(items, item):
    if item not in items:
        items.append(item)


def algebra_id_has_wildcard(value):
    return any(token in value for token in ("*", "?", "[", "]"))


def algebra_validate_inventory(inventory, pinned_sha256):
    errors = []
    if not isinstance(inventory, dict):
        return None, ["inventory_not_object"]
    if inventory.get("format") not in ("v25-c2-algebra-mini-inventory", "v25-m1-c2-obligation-ledger"):
        errors.append("inventory_format")
    if inventory.get("v") != 1:
        errors.append("inventory_version")
    entries = inventory.get("entries")
    if not isinstance(entries, list) or not entries:
        errors.append("inventory_entries_missing")
        entries = []
    counts = {kind: 0 for kind in ALGEBRA_KINDS}
    index = {}
    ids = []
    for position, entry in enumerate(entries):
        if not isinstance(entry, dict):
            errors.append("inventory_entry_not_object")
            continue
        if set(entry) != {"id", "kind", "source_ref", "source_sha256", "status", "test_id"}:
            errors.append("inventory_entry_fields")
            continue
        entry_id = entry["id"]
        kind = entry["kind"]
        if not algebra_nonempty_string(entry_id) or algebra_id_has_wildcard(entry_id):
            errors.append("inventory_entry_id_invalid")
        if entry_id in index:
            errors.append("inventory_duplicate_id")
        else:
            index[entry_id] = entry
            ids.append(entry_id)
        if kind not in counts:
            errors.append("inventory_entry_kind")
        else:
            counts[kind] += 1
        if entry["status"] != "UNBOUND" or entry["test_id"] is not None:
            errors.append("inventory_entry_not_initial_unbound")
        if not isinstance(entry["source_ref"], dict) or not algebra_hex64(entry["source_sha256"]):
            errors.append("inventory_entry_source_ref")
    expected_counts = inventory.get("expected_counts")
    if expected_counts is not None:
        if not isinstance(expected_counts, dict) or any(expected_counts.get(kind) != counts[kind] for kind in ALGEBRA_KINDS):
            errors.append("inventory_expected_counts_mismatch")
    actual_sha = algebra_sha(inventory)
    if pinned_sha256 != actual_sha:
        errors.append("inventory_sha256_mismatch")
    info = {
        "document": inventory,
        "entries": entries,
        "index": index,
        "ids": ids,
        "counts": counts,
        "sha256": actual_sha,
    }
    return info, errors


def algebra_validate_candidate(candidate):
    errors = []
    if not isinstance(candidate, dict):
        return None, ["candidate_not_object"]
    required = {
        "format", "v", "tree_digest", "file_hashes", "repin_identity", "build",
        "artifacts", "schemas", "vectors", "provenance", "manifest_hash",
    }
    missing = sorted(required - set(candidate))
    if missing:
        errors.append("candidate_missing_fields")
    if candidate.get("format") != "v25-c2-candidate-manifest":
        errors.append("candidate_format")
    if candidate.get("v") != 1:
        errors.append("candidate_version")
    if not algebra_hex64(candidate.get("tree_digest")):
        errors.append("candidate_tree_digest_invalid")
    if not algebra_hex64(candidate.get("manifest_hash")):
        errors.append("candidate_manifest_hash_invalid")
    file_hashes = candidate.get("file_hashes")
    if not isinstance(file_hashes, dict) or not file_hashes:
        errors.append("candidate_file_hashes_invalid")
        file_hashes = {}
    for path, digest in file_hashes.items():
        if not algebra_nonempty_string(path) or algebra_id_has_wildcard(path) or path.startswith("/"):
            errors.append("candidate_file_path_invalid")
        if not algebra_hex64(digest):
            errors.append("candidate_file_hash_invalid")
    artifacts = candidate.get("artifacts")
    if not isinstance(artifacts, dict):
        errors.append("candidate_artifacts_invalid")
        artifacts = {}
    for key in ("owner_rs_sha256", "cargo_lock_sha256", "binary_sha256"):
        if not algebra_hex64(artifacts.get(key)):
            errors.append("candidate_artifact_hash_invalid")
    if file_hashes.get(ALGEBRA_OWNER_RS_PATH) != artifacts.get("owner_rs_sha256"):
        errors.append("candidate_owner_hash_inconsistent")
    if file_hashes.get(ALGEBRA_CARGO_LOCK_PATH) != artifacts.get("cargo_lock_sha256"):
        errors.append("candidate_lock_hash_inconsistent")
    repin = candidate.get("repin_identity")
    if not isinstance(repin, dict):
        errors.append("candidate_repin_identity_invalid")
    else:
        if not algebra_nonempty_string(repin.get("repin_id")):
            errors.append("candidate_repin_id_invalid")
        if repin.get("base_manifest_hash") is not None and not algebra_hex64(repin.get("base_manifest_hash")):
            errors.append("candidate_repin_base_invalid")
        lineage = repin.get("lineage")
        if not isinstance(lineage, list) or any(not algebra_hex64(row) for row in lineage):
            errors.append("candidate_repin_lineage_invalid")
    build = candidate.get("build")
    if not isinstance(build, dict):
        errors.append("candidate_build_invalid")
    else:
        if not algebra_nonempty_string(build.get("rustc_version")) or not algebra_nonempty_string(build.get("cargo_version")):
            errors.append("candidate_toolchain_invalid")
        if build.get("locked") is not True or build.get("offline") is not True:
            errors.append("candidate_build_not_locked_offline")
        if not algebra_nonempty_string(build.get("target_triple")) or not algebra_nonempty_string(build.get("profile")):
            errors.append("candidate_build_identity_invalid")
        if not isinstance(build.get("feature_set"), list) or any(not algebra_nonempty_string(row) for row in build.get("feature_set", [])):
            errors.append("candidate_feature_set_invalid")
    provenance = candidate.get("provenance")
    if not isinstance(provenance, dict):
        errors.append("candidate_provenance_invalid")
    else:
        if provenance.get("exported_clean_tree") is not True or provenance.get("dirty_overlay") is not False:
            errors.append("candidate_dirty_or_not_exported")
        commit_sha = provenance.get("commit_sha")
        if commit_sha is not None and not (isinstance(commit_sha, str) and re.fullmatch(r"[0-9a-f]{40}", commit_sha)):
            errors.append("candidate_commit_sha_invalid")
    for section in ("schemas", "vectors"):
        value = candidate.get(section)
        if not isinstance(value, dict):
            errors.append("candidate_" + section + "_invalid")
    if not errors:
        without_hash = dict(candidate)
        without_hash.pop("manifest_hash", None)
        computed = algebra_sha(without_hash)
        if computed != candidate.get("manifest_hash"):
            errors.append("candidate_manifest_hash_mismatch")
    return candidate, errors


def algebra_frozen_ledger_info():
    errors = []
    try:
        raw = LEDGER_PATH.read_bytes()
    except OSError:
        return {"entries": [], "index": {}}, ["frozen_ledger_missing"]
    if sha256(raw) != ALGEBRA_EXTRACTION_LEDGER_SHA256:
        errors.append("frozen_ledger_hash_mismatch")
    try:
        doc = strict_json(raw, "frozen_obligation_ledger")
    except GateError:
        return {"entries": [], "index": {}}, errors + ["frozen_ledger_invalid_json"]
    entries = doc.get("entries") if isinstance(doc, dict) else None
    if not isinstance(entries, list):
        return {"entries": [], "index": {}}, errors + ["frozen_ledger_entries_invalid"]
    index = {}
    for row in entries:
        if not isinstance(row, dict) or not algebra_nonempty_string(row.get("id")):
            errors.append("frozen_ledger_entry_invalid")
            continue
        row_id = row["id"]
        if row_id in index:
            errors.append("frozen_ledger_duplicate_id")
        else:
            index[row_id] = row
    return {"entries": entries, "index": index}, sorted(set(errors))


def algebra_extraction_source_file(rel, cache):
    if rel in cache:
        return cache[rel]
    result = None
    try:
        path = ROOT / rel
        raw = path.read_bytes()
        result = {"sha256": sha256(raw), "lines": raw.decode("utf-8").splitlines()}
    except (OSError, UnicodeDecodeError):
        result = None
    cache[rel] = result
    return result


def algebra_validate_extraction_plan_source(source, text_field, prefix, errors):
    if not isinstance(source, dict):
        errors.append(prefix + ":source_reference_invalid")
        return
    if (source.get("file") != ALGEBRA_EXTRACTION_CONTRACT_SOURCE_PATH
            or source.get("line") != ALGEBRA_EXTRACTION_CONTRACT_SOURCE_LINE):
        errors.append(prefix + ":source_reference_mismatch")
    text = source.get(text_field)
    if not algebra_nonempty_string(text) or not algebra_hex64(source.get("sha256")):
        errors.append(prefix + ":source_text_or_hash_invalid")
    elif sha256(text.encode("utf-8")) != source.get("sha256"):
        errors.append(prefix + ":source_hash_mismatch")
    try:
        lines = (ROOT / ALGEBRA_EXTRACTION_CONTRACT_SOURCE_PATH).read_text(encoding="utf-8").splitlines()
        actual = lines[ALGEBRA_EXTRACTION_CONTRACT_SOURCE_LINE - 1]
    except (OSError, UnicodeDecodeError, IndexError):
        actual = None
    if actual != text:
        errors.append(prefix + ":source_line_mismatch")


def algebra_extraction_id_set(ledger_info, kinds):
    return {row.get("id") for row in ledger_info["entries"] if row.get("kind") in kinds}


def algebra_branch_extraction_entries(doc, ledger_info):
    prefix = "branch_arm_obligations"
    errors = []
    entries = {}
    if doc.get("v") != 1:
        errors.append(prefix + ":version")
    inputs = doc.get("inputs")
    if not isinstance(inputs, dict):
        errors.append(prefix + ":inputs_invalid")
    else:
        ledger_input = inputs.get("obligation_ledger")
        if not isinstance(ledger_input, dict):
            errors.append(prefix + ":ledger_input_invalid")
        else:
            if ledger_input.get("path") != "v25/tests/fixtures/c2_spine/obligation_ledger.json":
                errors.append(prefix + ":ledger_input_path")
            if ledger_input.get("sha256") != ALGEBRA_EXTRACTION_LEDGER_SHA256:
                errors.append(prefix + ":ledger_input_hash")
        wi_a = inputs.get("wi_a_port_matrix")
        if not isinstance(wi_a, dict):
            errors.append(prefix + ":wi_a_input_invalid")
        else:
            if wi_a.get("path") != "prompt-exports/v25-m1-c2-g0-s0a-20261129-01/evidence/c2_pass_wi_a_portmap/port_matrix.json":
                errors.append(prefix + ":wi_a_input_path")
            if wi_a.get("sha256") != ALGEBRA_EXTRACTION_WI_A_PORT_MATRIX_SHA256:
                errors.append(prefix + ":wi_a_input_hash")
    rows = doc.get("rows")
    if not isinstance(rows, list):
        errors.append(prefix + ":rows_invalid")
        rows = []
    expected_ids = algebra_extraction_id_set(ledger_info, {"branch"})
    seen = set()
    direction_counts = {}
    direction_status_counts = {}
    extraction_status_counts = {}
    wi_a_open_count = 0
    source_cache = {}
    for row in rows:
        if not isinstance(row, dict):
            errors.append(prefix + ":row_invalid")
            continue
        row_id = row.get("id")
        if not algebra_nonempty_string(row_id):
            errors.append(prefix + ":id_invalid")
            continue
        if row_id in seen:
            errors.append(prefix + ":duplicate_id")
        seen.add(row_id)
        ledger_entry = ledger_info["index"].get(row_id)
        if row_id not in expected_ids or not isinstance(ledger_entry, dict):
            errors.append(prefix + ":unknown_id")
            continue
        if row.get("kind") != "branch" or ledger_entry.get("kind") != "branch":
            errors.append(prefix + ":kind_mismatch")
        if row.get("status_in_ledger") != ledger_entry.get("status"):
            errors.append(prefix + ":ledger_status_mismatch")
        ledger_ref = ledger_entry.get("source_ref") if isinstance(ledger_entry.get("source_ref"), dict) else {}
        original = ledger_ref.get("original_source") if isinstance(ledger_ref.get("original_source"), dict) else {}
        source = row.get("source")
        extraction = row.get("extraction")
        if not isinstance(source, dict):
            errors.append(prefix + ":source_invalid")
            continue
        for field in ("file", "function", "line", "function_start"):
            if source.get(field) != original.get(field):
                errors.append(prefix + ":source_reference_mismatch")
                break
        if source.get("branch_type") != ledger_ref.get("branch_type"):
            errors.append(prefix + ":branch_type_mismatch")
        inventory_hash = source.get("inventory_sha256")
        if not algebra_hex64(inventory_hash):
            errors.append(prefix + ":missing_source_hash")
        elif inventory_hash != original.get("sha256"):
            errors.append(prefix + ":source_hash_mismatch")
        if source.get("current_file_sha256") != inventory_hash:
            errors.append(prefix + ":current_source_hash_mismatch")
        snapshot = algebra_extraction_source_file(source.get("file"), source_cache) if isinstance(source.get("file"), str) else None
        if snapshot is None:
            errors.append(prefix + ":source_file_missing")
        else:
            if snapshot["sha256"] != inventory_hash:
                errors.append(prefix + ":source_file_hash_mismatch")
            line = source.get("line")
            if not isinstance(line, int) or line < 1 or line > len(snapshot["lines"]) or snapshot["lines"][line - 1] != source.get("exact_line_text"):
                errors.append(prefix + ":source_line_mismatch")
        if row.get("inventory_family_ids") != ledger_ref.get("family_ids", []):
            errors.append(prefix + ":family_ids_mismatch")
        if row.get("inventory_done_when_ids") != ledger_ref.get("done_when_ids", []):
            errors.append(prefix + ":done_when_ids_mismatch")
        if row.get("wi_a_open_row") is True:
            wi_a_open_count += 1
        elif row.get("wi_a_open_row") is not False:
            errors.append(prefix + ":wi_a_open_row_invalid")
        if not isinstance(extraction, dict):
            errors.append(prefix + ":extraction_invalid")
            continue
        status = extraction.get("status")
        extraction_status_counts[status] = extraction_status_counts.get(status, 0) + 1
        if status != "extracted_exact_source":
            errors.append(prefix + ":extraction_not_exact")
        if extraction.get("node_type") != source.get("branch_type") or extraction.get("node_line") != source.get("line"):
            errors.append(prefix + ":node_reference_mismatch")
        obligation = extraction.get("obligation_extraction")
        if not isinstance(obligation, dict):
            errors.append(prefix + ":obligation_extraction_invalid")
            continue
        arm_direction = obligation.get("arm_direction")
        arm_status = obligation.get("arm_direction_status")
        direction_counts[arm_direction] = direction_counts.get(arm_direction, 0) + 1
        direction_status_counts[arm_status] = direction_status_counts.get(arm_status, 0) + 1
        control_flow = extraction.get("exact_control_flow")
        node_type = extraction.get("node_type")
        if node_type == "If":
            if arm_direction != "both_directions" or arm_status != ALGEBRA_BRANCH_CONSERVATIVE_STATUS:
                errors.append(prefix + ":unresolved_if_direction_collapsed")
            if obligation.get("successor_predicate") is not None:
                errors.append(prefix + ":if_successor_predicate_invalid")
            if not isinstance(control_flow, dict) or not isinstance(control_flow.get("taken_edge"), dict) or not isinstance(control_flow.get("not_taken_edge"), dict):
                errors.append(prefix + ":if_control_flow_invalid")
        elif node_type in ("Return", "Raise", "ExceptHandler"):
            expected_predicate = {
                "Return": "control reaches and evaluates this exact Return statement",
                "Raise": "control reaches and evaluates this exact Raise statement",
                "ExceptHandler": "an exception matching this handler type reaches and enters this exact ExceptHandler body",
            }[node_type]
            if arm_direction != "successor_predicate" or arm_status != ALGEBRA_BRANCH_STRUCTURAL_STATUS:
                errors.append(prefix + ":successor_direction_invalid")
            if obligation.get("successor_predicate") != expected_predicate:
                errors.append(prefix + ":successor_predicate_mismatch")
            if not isinstance(control_flow, dict) or not isinstance(control_flow.get("terminal_path_edge"), dict):
                errors.append(prefix + ":terminal_control_flow_invalid")
        else:
            errors.append(prefix + ":node_type_invalid")
        extraction_without_hash = dict(extraction)
        stored_hash = extraction_without_hash.pop("source_extraction_sha256", None)
        if not algebra_hex64(stored_hash) or sha256(canonical_bytes(extraction_without_hash)) != stored_hash:
            errors.append(prefix + ":source_extraction_hash_mismatch")
        normalized = dict(row)
        normalized["obligation_id"] = row_id
        normalized["arm_direction"] = arm_direction
        normalized["arm_direction_status"] = arm_status
        normalized["successor_predicate"] = obligation.get("successor_predicate")
        normalized["behavioral_observables_status"] = obligation.get("behavioral_observables_status")
        normalized["direction_unresolved"] = arm_status == ALGEBRA_BRANCH_CONSERVATIVE_STATUS
        normalized["unresolved_reason"] = obligation.get("basis") if arm_status == ALGEBRA_BRANCH_CONSERVATIVE_STATUS else None
        normalized["source_sha256"] = inventory_hash
        entries[row_id] = normalized
    if seen != expected_ids:
        errors.append(prefix + ":ledger_id_set_mismatch")
    expected_counts = {
        "expected_branch_count": 516,
        "row_count": 516,
        "extraction_status_counts": {"extracted_exact_source": 516},
        "arm_direction_counts": {"both_directions": 247, "successor_predicate": 269},
        "arm_direction_status_counts": {ALGEBRA_BRANCH_CONSERVATIVE_STATUS: 247, ALGEBRA_BRANCH_STRUCTURAL_STATUS: 269},
        "wi_a_open_rows_present": 127,
    }
    if doc.get("counts") != expected_counts:
        errors.append(prefix + ":counts_mismatch")
    if len(rows) != 516 or direction_counts != expected_counts["arm_direction_counts"] or direction_status_counts != expected_counts["arm_direction_status_counts"] or extraction_status_counts != {"extracted_exact_source": 516} or wi_a_open_count != 127:
        errors.append(prefix + ":row_counts_mismatch")
    validation = doc.get("validation")
    if validation != {"all_rows_extracted_exact_source": True, "counts_match": True, "unresolved_rows": []}:
        errors.append(prefix + ":validation_invalid")
    return entries, errors


def algebra_function_parent_groups(ledger_info):
    grouped = {}
    for row in ledger_info["entries"]:
        if row.get("kind") != "function_ref":
            continue
        occurrence = row.get("source_ref", {}).get("occurrence", {})
        key = (occurrence.get("parent_kind"), occurrence.get("parent_id"))
        grouped.setdefault(key, []).append(row)
    groups = []
    for (parent_kind, parent_id) in sorted(grouped):
        rows = sorted(grouped[(parent_kind, parent_id)], key=lambda row: row.get("source_ref", {}).get("occurrence", {}).get("source_index"))
        groups.append({
            "parent_kind": parent_kind,
            "parent_id": parent_id,
            "occurrence_count": len(rows),
            "source_indexes": [row.get("source_ref", {}).get("occurrence", {}).get("source_index") for row in rows],
            "function_ref_ids": [row.get("id") for row in rows],
        })
    return groups


def algebra_function_extraction_entries(doc, ledger_info):
    prefix = "function_ref_dependency_map"
    errors = []
    entries = {}
    if doc.get("v") != 1:
        errors.append(prefix + ":version")
    algebra_validate_extraction_plan_source(doc.get("contract_source"), "text", prefix, errors)
    rows = doc.get("rows")
    if not isinstance(rows, list):
        errors.append(prefix + ":rows_invalid")
        rows = []
    expected_ids = algebra_extraction_id_set(ledger_info, {"function_ref"})
    seen = set()
    expected_dependency = {
        "exact_contract_requirement": "function_ref must have source_ref plus a mapping to a branch/case ID set; many-to-one mapping is allowed; it must not be disguised as a test case",
        "minimum_nonempty_mapping_required": True,
        "parent_success_concealment_forbidden": True,
        "current_any_one_closed_member_rollup_admissible": False,
        "occurrence_semantics_status": ALGEBRA_FUNCTION_OCCURRENCE_UNRESOLVED,
        "conservative_interim_dependency_rule": "every function_ref occurrence must independently have an exact source-to-successor mapping and at least one valid mapped branch/case ID; no empty set closure",
        "conservative_interim_status": "stronger_obligation_not_authoritative_original_semantics",
    }
    source_cache = {}
    for row in rows:
        if not isinstance(row, dict):
            errors.append(prefix + ":row_invalid")
            continue
        row_id = row.get("id")
        if not algebra_nonempty_string(row_id):
            errors.append(prefix + ":id_invalid")
            continue
        if row_id in seen:
            errors.append(prefix + ":duplicate_id")
        seen.add(row_id)
        ledger_entry = ledger_info["index"].get(row_id)
        if row_id not in expected_ids or not isinstance(ledger_entry, dict):
            errors.append(prefix + ":unknown_id")
            continue
        if row.get("kind") != "function_ref" or ledger_entry.get("kind") != "function_ref":
            errors.append(prefix + ":kind_mismatch")
        if row.get("status_in_ledger") != ledger_entry.get("status"):
            errors.append(prefix + ":ledger_status_mismatch")
        ledger_ref = ledger_entry.get("source_ref") if isinstance(ledger_entry.get("source_ref"), dict) else {}
        occurrence = ledger_ref.get("occurrence") if isinstance(ledger_ref.get("occurrence"), dict) else {}
        parent = row.get("parent")
        if not isinstance(parent, dict):
            errors.append(prefix + ":parent_invalid")
            continue
        parent_checks = (
            ("kind", "parent_kind"),
            ("id", "parent_id"),
            ("source_index", "source_index"),
            ("parent_archive_member", "parent_archive_member"),
            ("parent_json_pointer", "parent_json_pointer"),
        )
        for row_field, ledger_field in parent_checks:
            if parent.get(row_field) != occurrence.get(ledger_field):
                errors.append(prefix + ":parent_reference_mismatch")
                break
        original = row.get("original_source")
        if original != ledger_ref.get("original_source"):
            errors.append(prefix + ":source_reference_mismatch")
        elif not algebra_hex64(original.get("sha256")):
            errors.append(prefix + ":missing_source_hash")
        else:
            snapshot = algebra_extraction_source_file(original.get("file"), source_cache) if isinstance(original.get("file"), str) else None
            if snapshot is None or snapshot["sha256"] != original.get("sha256"):
                errors.append(prefix + ":source_file_hash_mismatch")
        dependency = row.get("dependency_extraction")
        if dependency != expected_dependency:
            errors.append(prefix + ":dependency_extraction_mismatch")
        for field in ("member_ids", "mapped_obligation_ids"):
            if field in row:
                value = row.get(field)
                if not isinstance(value, list) or not value or any(not algebra_nonempty_string(item) for item in value):
                    errors.append(prefix + ":empty_function_mapping")
        if row.get("mapping_status") == "validated_exact":
            mapped = row.get("mapped_obligation_ids", row.get("member_ids"))
            if not isinstance(mapped, list) or not mapped:
                errors.append(prefix + ":empty_function_mapping")
        normalized = dict(row)
        normalized["function_ref_id"] = row_id
        normalized["parent_kind"] = parent.get("kind")
        normalized["parent_id"] = parent.get("id")
        normalized["mapping_status"] = "unresolved_successor_mapping_absent"
        normalized["mapped_obligation_ids"] = None
        normalized["dependency_rule"] = "unresolved_occurrence_semantics"
        normalized["successor_mapping"] = None
        normalized["current_any_one_closed_member_rollup_admissible"] = False
        normalized["minimum_nonempty_mapping_required"] = True
        normalized["unresolved_reasons"] = [
            "successor_mapping_absent_from_contract_extraction",
            ALGEBRA_FUNCTION_OCCURRENCE_UNRESOLVED,
        ]
        entries[row_id] = normalized
    if seen != expected_ids:
        errors.append(prefix + ":ledger_id_set_mismatch")
    expected_counts = {
        "expected_function_ref_count": 4488,
        "row_count": 4488,
        "parent_group_count": 833,
        "parent_kind_counts": {"case": 798, "done_when": 12, "family": 23},
    }
    if doc.get("counts") != expected_counts or len(rows) != 4488:
        errors.append(prefix + ":counts_mismatch")
    if doc.get("parent_groups") != algebra_function_parent_groups(ledger_info):
        errors.append(prefix + ":parent_groups_mismatch")
    interpretation = doc.get("exact_machine_interpretation")
    if not isinstance(interpretation, dict):
        errors.append(prefix + ":interpretation_invalid")
    else:
        certain = interpretation.get("certain")
        unresolved = interpretation.get("unresolved")
        if not isinstance(certain, list) or "current any-one-closed-member rollup is not admissible" not in certain or "empty mapping cannot satisfy the exact contract requirement" not in certain:
            errors.append(prefix + ":certain_interpretation_mismatch")
        if interpretation.get("conservative_interim") != "all occurrences independently mapped; unresolved remains unresolved and must not be relabeled exact original semantics":
            errors.append(prefix + ":conservative_interpretation_mismatch")
        if not isinstance(unresolved, list) or not any("occurrence semantics" in item for item in unresolved if isinstance(item, str)):
            errors.append(prefix + ":unresolved_interpretation_missing")
    if doc.get("validation") != {"counts_match": True, "unresolved_rows": []}:
        errors.append(prefix + ":validation_invalid")
    return entries, errors


def algebra_parent_child_shape(ledger_info, parent_id, parent_kind):
    cases = []
    branches = []
    function_refs = []
    for row in ledger_info["entries"]:
        kind = row.get("kind")
        ref = row.get("source_ref") if isinstance(row.get("source_ref"), dict) else {}
        if kind == "case":
            if parent_kind == "done_when" and ref.get("done_when") == parent_id:
                cases.append(row.get("id"))
            elif parent_kind == "family" and ref.get("family") == parent_id:
                cases.append(row.get("id"))
        elif kind == "branch":
            if parent_kind == "done_when" and parent_id in ref.get("done_when_ids", []):
                branches.append(row.get("id"))
            elif parent_kind == "family" and parent_id in ref.get("family_ids", []):
                branches.append(row.get("id"))
        elif kind == "function_ref":
            occurrence = ref.get("occurrence") if isinstance(ref.get("occurrence"), dict) else {}
            if occurrence.get("parent_id") == parent_id:
                function_refs.append(row.get("id"))
    return {"cases": cases, "branches": branches, "function_refs": function_refs}


def algebra_independent_extraction_entries(doc, ledger_info):
    prefix = "independent_predicates"
    errors = []
    entries = {}
    if doc.get("v") != 1:
        errors.append(prefix + ":version")
    rows = doc.get("rows")
    if not isinstance(rows, list):
        errors.append(prefix + ":rows_invalid")
        rows = []
    expected_ids = algebra_extraction_id_set(ledger_info, {"done_when", "family"})
    seen = set()
    kind_counts = {}
    unresolved_rows = []
    for row in rows:
        if not isinstance(row, dict):
            errors.append(prefix + ":row_invalid")
            continue
        row_id = row.get("id")
        if not algebra_nonempty_string(row_id):
            errors.append(prefix + ":id_invalid")
            continue
        if row_id in seen:
            errors.append(prefix + ":duplicate_id")
        seen.add(row_id)
        ledger_entry = ledger_info["index"].get(row_id)
        if row_id not in expected_ids or not isinstance(ledger_entry, dict):
            errors.append(prefix + ":unknown_id")
            continue
        kind = row.get("kind")
        if kind not in ("done_when", "family") or ledger_entry.get("kind") != kind:
            errors.append(prefix + ":kind_mismatch")
        kind_counts[kind] = kind_counts.get(kind, 0) + 1
        if row.get("status_in_ledger") != ledger_entry.get("status"):
            errors.append(prefix + ":ledger_status_mismatch")
        if row.get("source_ref") != ledger_entry.get("source_ref"):
            errors.append(prefix + ":source_reference_mismatch")
        shape = algebra_parent_child_shape(ledger_info, row_id, kind)
        counts = {"cases": len(shape["cases"]), "branches": len(shape["branches"]), "function_refs": len(shape["function_refs"])}
        if row.get("declared_child_counts") != counts:
            errors.append(prefix + ":declared_child_counts_mismatch")
        if row.get("declared_child_ids_sha256") != sha256(canonical_bytes(shape)):
            errors.append(prefix + ":declared_child_hash_mismatch")
        expected_family_ids = ledger_entry.get("source_ref", {}).get("family_ids", []) if kind == "done_when" else [row_id]
        if row.get("declared_family_ids") != expected_family_ids:
            errors.append(prefix + ":declared_family_ids_mismatch")
        if row.get("additional_independent_predicates_status") != ALGEBRA_ADDITIONAL_PREDICATES_UNRESOLVED:
            errors.append(prefix + ":additional_predicates_status_mismatch")
        else:
            unresolved_rows.append(row_id)
        if row.get("pure_child_rollup_sufficient") is not False:
            errors.append(prefix + ":pure_child_rollup_invalid")
        predicates = row.get("extracted_independent_predicates")
        if not isinstance(predicates, list) or len(predicates) != 1 or not isinstance(predicates[0], dict):
            errors.append(prefix + ":independent_predicates_invalid")
            continue
        predicate = predicates[0]
        if predicate.get("id") != row_id + "/closure-evidence-exact-child-reference":
            errors.append(prefix + ":predicate_id_mismatch")
        if predicate.get("machine_checkable") is not True or predicate.get("result_required") is not True:
            errors.append(prefix + ":predicate_requirement_mismatch")
        if predicate.get("evidence_form_status") != "machine_target_shape_inferred_from_wi_b_schema_not_additional_original_contract_text":
            errors.append(prefix + ":predicate_evidence_form_mismatch")
        algebra_validate_extraction_plan_source(predicate.get("source"), "quote", prefix, errors)
        normalized = dict(row)
        normalized["parent_id"] = row_id
        normalized["parent_kind"] = kind
        normalized["additional_predicates_unresolved"] = True
        normalized["unresolved_reason"] = row.get("additional_independent_predicates_status")
        normalized["predicates"] = [{
            "predicate_id": predicate.get("id"),
            "proof_state": "not_proven",
            "machine_checkable": predicate.get("machine_checkable"),
            "predicate": predicate.get("predicate"),
            "source_sha256": predicate.get("source", {}).get("sha256") if isinstance(predicate.get("source"), dict) else None,
            "result_required": predicate.get("result_required"),
            "evidence_form_status": predicate.get("evidence_form_status"),
        }]
        entries[row_id] = normalized
    if seen != expected_ids:
        errors.append(prefix + ":ledger_id_set_mismatch")
    expected_counts = {"expected_parent_count": 35, "done_when_count": 12, "family_count": 23, "row_count": 35}
    if doc.get("counts") != expected_counts or len(rows) != 35 or kind_counts != {"done_when": 12, "family": 23}:
        errors.append(prefix + ":counts_mismatch")
    if doc.get("validation") != {"counts_match": True, "unresolved_rows": unresolved_rows}:
        errors.append(prefix + ":validation_invalid")
    return entries, errors


def algebra_validate_supplied_contract_entries(doc, name, spec):
    prefix = name
    errors = []
    entries = {}
    if not isinstance(doc, dict) or doc.get("format") != spec["consumer_format"] or doc.get("v") != 1:
        errors.append(prefix + ":format")
    if not isinstance(doc, dict) or doc.get("extraction_status") != "validated_exact":
        errors.append(prefix + ":not_validated_exact")
    rows = doc.get("entries") if isinstance(doc, dict) else None
    if not isinstance(rows, list):
        errors.append(prefix + ":entries_invalid")
        rows = []
    for row in rows:
        if not isinstance(row, dict) or not algebra_nonempty_string(row.get(spec["id_field"])):
            errors.append(prefix + ":entry_invalid")
            continue
        row_id = row[spec["id_field"]]
        if row_id in entries:
            errors.append(prefix + ":duplicate_entry")
        if name == "function_ref_dependency_map":
            for field in ("member_ids", "mapped_obligation_ids"):
                if field in row:
                    value = row.get(field)
                    if not isinstance(value, list) or not value or any(not algebra_nonempty_string(item) for item in value):
                        errors.append(prefix + ":empty_function_mapping")
            if row.get("mapping_status") == "validated_exact" and isinstance(row.get("successor_mapping"), dict) and row["successor_mapping"].get("status") == "validated_exact":
                mapped = row.get("mapped_obligation_ids", row.get("member_ids"))
                if not isinstance(mapped, list) or not mapped:
                    errors.append(prefix + ":empty_function_mapping")
        entries[row_id] = row
    return entries, errors


def algebra_normalize_contract_document(doc, name, artifact_sha256=None, parse_error=False):
    spec = ALGEBRA_EXTRACTION_SPECS[name]
    errors = []
    entries = {}
    extraction_envelope = False
    if parse_error or not isinstance(doc, dict):
        errors.append(name + ":parse")
    elif doc.get("format") == spec["consumer_format"]:
        entries, entry_errors = algebra_validate_supplied_contract_entries(doc, name, spec)
        errors.extend(entry_errors)
    elif doc.get("format") == spec["extraction_format"]:
        extraction_envelope = True
        if artifact_sha256 is None:
            artifact_sha256 = sha256(canonical_bytes(doc) + b"\n")
        if artifact_sha256 != spec["sha256"]:
            errors.append(name + ":artifact_hash")
        ledger_info, ledger_errors = algebra_frozen_ledger_info()
        errors.extend(name + ":" + error for error in ledger_errors)
        if name == "branch_arm_obligations":
            entries, entry_errors = algebra_branch_extraction_entries(doc, ledger_info)
        elif name == "function_ref_dependency_map":
            entries, entry_errors = algebra_function_extraction_entries(doc, ledger_info)
        else:
            entries, entry_errors = algebra_independent_extraction_entries(doc, ledger_info)
        errors.extend(entry_errors)
    else:
        errors.append(name + ":format")
    status = "validated_exact" if not errors else "invalid"
    ordered_entries = [entries[row_id] for row_id in sorted(entries)]
    normalized_document = {
        "format": spec["consumer_format"],
        "v": 1,
        "extraction_status": status,
        "entries": ordered_entries,
    }
    if extraction_envelope:
        normalized_document["source_artifact"] = {
            "format": spec["extraction_format"],
            "path": "v25/tests/fixtures/c2_contract/" + spec["filename"],
            "sha256": artifact_sha256,
        }
    return {"status": status, "entries": entries, "errors": sorted(set(errors)), "normalized_document": normalized_document}


def algebra_repo_contract_artifact(filename):
    artifact_path = ALGEBRA_CONTRACT_DIR / filename
    if not artifact_path.is_file():
        return None
    try:
        raw = artifact_path.read_bytes()
    except OSError:
        return {"document": None, "sha256": None, "parse_error": True}
    try:
        document = strict_json(raw, "algebra_contract_artifact:" + filename)
        parse_error = False
    except GateError:
        document = None
        parse_error = True
    return {"document": document, "sha256": sha256(raw), "parse_error": parse_error}


def algebra_contract_artifacts(vector):
    supplied = vector.get("contract_artifacts")
    if supplied is None:
        supplied = {}
    if not isinstance(supplied, dict):
        supplied = {}
    result = {}
    statuses = {}
    for name, spec in ALGEBRA_EXTRACTION_SPECS.items():
        doc = supplied.get(name)
        artifact_sha256 = None
        parse_error = False
        present = doc is not None
        if doc is None:
            repo_artifact = algebra_repo_contract_artifact(spec["filename"])
            if repo_artifact is not None:
                present = True
                doc = repo_artifact["document"]
                artifact_sha256 = repo_artifact["sha256"]
                parse_error = repo_artifact["parse_error"]
        if not present:
            statuses[name] = "missing"
            result[name] = {"status": "missing", "entries": {}, "errors": [], "normalized_document": None}
            continue
        artifact = algebra_normalize_contract_document(doc, name, artifact_sha256, parse_error)
        statuses[name] = artifact["status"]
        result[name] = artifact
    return result, statuses

def algebra_validate_test_outcomes(outcomes):
    errors = []
    if not isinstance(outcomes, dict):
        return None, ["test_outcomes_not_object"]
    result = {}
    for seed in ("seed0", "seed25"):
        row = outcomes.get(seed)
        if not isinstance(row, dict):
            errors.append("test_outcomes_missing_" + seed)
            continue
        run_id = row.get("run_id")
        tests = row.get("tests")
        if not algebra_nonempty_string(run_id):
            errors.append("test_outcomes_run_id_invalid_" + seed)
        if not isinstance(tests, dict):
            errors.append("test_outcomes_tests_invalid_" + seed)
            tests = {}
        clean_tests = {}
        for test_id, outcome in tests.items():
            if not algebra_nonempty_string(test_id) or not isinstance(outcome, dict):
                errors.append("test_outcome_invalid_shape")
                continue
            status = outcome.get("status")
            if status not in ("pass", "fail"):
                errors.append("test_outcome_invalid_status")
            artifact = outcome.get("artifact_sha256")
            if artifact is not None and not algebra_hex64(artifact):
                errors.append("test_outcome_invalid_artifact")
            clean_tests[test_id] = outcome
        result[seed] = {"run_id": run_id, "tests": clean_tests}
    return result, errors


def algebra_validate_mutation_witness(binding, candidate, seed_outcomes):
    reasons = []
    hard = []
    witness = binding.get("mutation_witness")
    if not isinstance(witness, dict):
        reasons.append("missing_mutation_witness")
        return reasons, hard
    required = (
        "mutation_id", "scratch_copy_hash", "mutated_site", "inversion", "command",
        "expected_result", "observed_result", "artifact_sha256",
    )
    if any(field not in witness for field in required):
        reasons.append("mutation_witness_fields_missing")
        return reasons, hard
    if not algebra_nonempty_string(witness.get("mutation_id")):
        reasons.append("mutation_id_invalid")
    if not algebra_hex64(witness.get("scratch_copy_hash")):
        reasons.append("mutation_scratch_hash_invalid")
    elif witness.get("scratch_copy_hash") == candidate.get("tree_digest"):
        hard.append("mutation_in_candidate")
    if not algebra_nonempty_string(witness.get("mutated_site")):
        reasons.append("mutation_site_invalid")
    if witness.get("inversion") is not True:
        reasons.append("mutation_not_inversion")
    if not algebra_nonempty_string(witness.get("command")):
        reasons.append("mutation_command_invalid")
    if witness.get("expected_result") != "fail":
        reasons.append("mutation_expected_not_fail")
    observed = witness.get("observed_result")
    if observed == "pass":
        reasons.append("vacuous_mutation")
    elif observed != "fail":
        reasons.append("mutation_observed_not_fail")
    if not algebra_hex64(witness.get("artifact_sha256")):
        reasons.append("mutation_artifact_hash_invalid")
    return reasons, hard


def algebra_validate_typestate(binding, seed_outcomes):
    reasons = []
    row = binding.get("typestate")
    if not isinstance(row, dict):
        return ["typestate_conditions_missing"]
    admission = row.get("original_rule_admission")
    if not isinstance(admission, dict) or admission.get("machine_extracted") is not True or admission.get("exact") is not True:
        reasons.append("typestate_original_rule_admission_missing")
    compile_fixture = row.get("compile_fail_fixture")
    if not isinstance(compile_fixture, dict) or not algebra_hex64(compile_fixture.get("sha256")):
        reasons.append("typestate_compile_fixture_unpinned")
    positive = row.get("positive_control_test_id")
    if not algebra_nonempty_string(positive):
        reasons.append("typestate_positive_control_missing")
    else:
        for seed in ("seed0", "seed25"):
            outcome = seed_outcomes.get(seed, {}).get("tests", {}).get(positive)
            if not isinstance(outcome, dict) or outcome.get("status") != "pass":
                reasons.append("typestate_positive_control_not_passing")
                break
    boundary = row.get("runtime_boundary")
    if not isinstance(boundary, dict):
        reasons.append("typestate_runtime_boundary_missing")
    elif boundary.get("reachable") is not False:
        rejection = boundary.get("rejection_test_id")
        if not algebra_nonempty_string(rejection):
            reasons.append("typestate_runtime_rejection_missing")
        else:
            for seed in ("seed0", "seed25"):
                outcome = seed_outcomes.get(seed, {}).get("tests", {}).get(rejection)
                if not isinstance(outcome, dict) or outcome.get("status") != "pass":
                    reasons.append("typestate_runtime_rejection_not_passing")
                    break
    return reasons


def algebra_validate_binding(binding, inventory_index, candidate, branch_arms, seed_outcomes):
    reasons = []
    hard = []
    seed_valid = {"seed0": True, "seed25": True}
    if not isinstance(binding, dict):
        return None, {"seed0": False, "seed25": False}, ["binding_not_object"], hard
    binding_id = binding.get("binding_id")
    obligation_id = binding.get("obligation_id")
    kind = binding.get("kind")
    if not algebra_nonempty_string(binding_id):
        reasons.append("binding_id_invalid")
    if not algebra_nonempty_string(obligation_id):
        reasons.append("obligation_id_invalid")
    elif algebra_id_has_wildcard(obligation_id) or algebra_id_has_wildcard(binding_id or ""):
        hard.append("wildcard_or_prefix_binding")
    elif obligation_id not in inventory_index:
        hard.append("unknown_obligation_id")
    elif inventory_index[obligation_id].get("kind") != kind:
        reasons.append("binding_kind_mismatch")
    if kind not in ALGEBRA_LEAF_KINDS:
        reasons.append("binding_leaf_kind_invalid")
    closure_kind = binding.get("closure_kind")
    if closure_kind not in ALGEBRA_CLOSURE_KINDS:
        reasons.append("closure_kind_unknown")
    elif closure_kind not in ALGEBRA_PASS_CLOSURE_KINDS:
        reasons.append("non_pass_closure_kind")
    candidate_hash = candidate.get("manifest_hash")
    if binding.get("candidate_hash") != candidate_hash:
        hard.append("stale_candidate")
    test_id = binding.get("test_id")
    if not algebra_nonempty_string(test_id):
        reasons.append("test_id_empty")
    required_tests = binding.get("required_test_ids")
    if not isinstance(required_tests, list) or not required_tests or any(not algebra_nonempty_string(row) for row in required_tests):
        reasons.append("required_test_ids_invalid")
        required_tests = []
    if len(set(required_tests)) != len(required_tests):
        reasons.append("required_test_ids_duplicate")
    if algebra_nonempty_string(test_id) and test_id not in required_tests:
        reasons.append("primary_test_not_required")
    run_ids = binding.get("run_ids")
    if not isinstance(run_ids, dict) or set(run_ids) != {"seed0", "seed25"}:
        reasons.append("run_ids_shape_invalid")
        run_ids = {}
    else:
        for seed in ("seed0", "seed25"):
            expected_run = seed_outcomes.get(seed, {}).get("run_id")
            if run_ids.get(seed) != expected_run:
                reasons.append("run_id_mismatch_" + seed)
                seed_valid[seed] = False
    for seed in ("seed0", "seed25"):
        tests = seed_outcomes.get(seed, {}).get("tests", {})
        for required_test in required_tests:
            outcome = tests.get(required_test)
            if outcome is None:
                reasons.append("missing_same_run_outcome")
                seed_valid[seed] = False
                break
            if outcome.get("status") != "pass":
                reasons.append("required_test_failed_" + seed)
                seed_valid[seed] = False
                break
    if kind == "case":
        public_entry = binding.get("public_entry")
        if not isinstance(public_entry, dict) or public_entry.get("kind") not in ("public_entry", "permitted_boundary"):
            reasons.append("nonpublic_trigger")
    trigger = binding.get("trigger")
    if not isinstance(trigger, dict) or trigger.get("kind") not in ("public_entry", "permitted_boundary"):
        reasons.append("nonpublic_trigger")
    observable = binding.get("observable")
    if not isinstance(observable, dict) or observable.get("discriminating") is not True:
        reasons.append("no_discriminating_observable")
    provenance = binding.get("provenance")
    if not isinstance(provenance, dict):
        reasons.append("provenance_missing")
    else:
        for field in ("producer", "produced_at_run_id", "artifact_sha256", "candidate_hash", "topology_class"):
            if field not in provenance:
                reasons.append("provenance_fields_missing")
                break
        if provenance.get("candidate_hash") != candidate_hash:
            hard.append("stale_candidate")
        if not algebra_hex64(provenance.get("artifact_sha256")):
            reasons.append("provenance_artifact_invalid")
        if provenance.get("topology_class") in ("compile_time_embedded", "postrun_compile_time_binding", "synthetic_authoritative"):
            hard.append("invalid_provenance")
    if not isinstance(binding.get("artifact_refs"), list):
        reasons.append("artifact_refs_invalid")
    if not isinstance(binding.get("original_contract_ref"), (str, dict)):
        reasons.append("original_contract_ref_invalid")
    if kind == "branch":
        rust_site = binding.get("rust_site")
        if not isinstance(rust_site, dict):
            reasons.append("rust_site_missing")
        else:
            for field in ("path", "symbol", "start_line", "end_line", "sha256"):
                if field not in rust_site:
                    reasons.append("rust_site_fields_missing")
                    break
            path = rust_site.get("path")
            if not algebra_nonempty_string(path) or candidate.get("file_hashes", {}).get(path) != rust_site.get("sha256"):
                reasons.append("rust_site_not_in_candidate")
        original_arm = binding.get("original_arm")
        if not isinstance(original_arm, dict):
            reasons.append("original_arm_missing")
        else:
            for field in ("file", "function", "line", "branch_type", "predicate_text_or_exact_semantic_paraphrase", "arm_direction", "successor_mapping_status"):
                if field not in original_arm:
                    reasons.append("original_arm_fields_missing")
                    break
            extracted = branch_arms.get("entries", {}).get(obligation_id)
            if branch_arms.get("status") != "validated_exact" or not isinstance(extracted, dict):
                reasons.append("branch_arm_extraction_missing")
            elif extracted.get("arm_direction") != original_arm.get("arm_direction"):
                reasons.append("branch_arm_direction_mismatch")
        mutation_reasons, mutation_hard = algebra_validate_mutation_witness(binding, candidate, seed_outcomes)
        reasons.extend(mutation_reasons)
        hard.extend(mutation_hard)
        if closure_kind == "typestate_successor":
            reasons.extend(algebra_validate_typestate(binding, seed_outcomes))
    if reasons or hard:
        seed_valid = {"seed0": False, "seed25": False}
    record = {
        "binding": binding,
        "binding_id": binding_id if isinstance(binding_id, str) else "<invalid>",
        "obligation_id": obligation_id if isinstance(obligation_id, str) else "<invalid>",
        "kind": kind,
        "closure_kind": closure_kind,
        "invalid_reasons": sorted(set(reasons)),
    }
    return record, seed_valid, sorted(set(reasons)), sorted(set(hard))


def algebra_validate_proof_section(value, name, candidate_hash):
    output = {
        "state": "not_proven",
        "candidate_hash": candidate_hash,
        "inventory_sha256": None,
        "entry_count": 0,
        "errors": [],
    }
    hard = []
    if not isinstance(value, dict):
        output["errors"].append("proof_document_missing")
        return output, hard
    if value.get("candidate_hash") != candidate_hash:
        hard.append("proof_candidate_mismatch")
    state = value.get("state")
    if state not in ALGEBRA_PROOF_STATES:
        hard.append("proof_state_unknown")
        state = "not_proven"
    entries = value.get("entries")
    if not isinstance(entries, list):
        entries = []
        output["errors"].append("proof_entries_invalid")
    generation_inputs = value.get("generation_inputs")
    if not isinstance(generation_inputs, list):
        generation_inputs = []
        output["errors"].append("proof_generation_inputs_invalid")
    expected_inventory_sha = algebra_sha({"entries": entries, "generation_inputs": generation_inputs})
    if value.get("inventory_sha256") != expected_inventory_sha:
        hard.append("proof_inventory_hash_mismatch")
    unmatched = value.get("scan_reconciliation", {}).get("unmatched_scan_hits", []) if isinstance(value.get("scan_reconciliation"), dict) else []
    if unmatched:
        if name == "external_io":
            hard.append("external_io_scan_hit_uninventoried")
        else:
            hard.append("owner_isolation_scan_hit_uninventoried")
    derived = "proven"
    cell_errors = []
    if not entries:
        derived = "not_proven"
        cell_errors.append("proof_inventory_empty")
    for entry in entries:
        if not isinstance(entry, dict):
            derived = "not_proven"
            cell_errors.append("proof_cell_invalid")
            continue
        entry_state = entry.get("state")
        if entry_state == "violated" or entry.get("violation_observed") is True:
            derived = "violated"
            continue
        if entry_state != "proven":
            if derived != "violated":
                derived = "not_proven"
            cell_errors.append("proof_cell_unbound")
            continue
        witness_kind = entry.get("witness_kind")
        witnesses = entry.get("witnesses")
        if witness_kind == "bare_boolean" or witnesses is False:
            if derived != "violated":
                derived = "not_proven"
            cell_errors.append("proof_cell_unbound")
        elif not algebra_nonempty_string(witness_kind) and not isinstance(witnesses, list):
            if derived != "violated":
                derived = "not_proven"
            cell_errors.append("proof_cell_witness_missing")
    if state == "violated" or derived == "violated":
        derived = "violated"
        hard.append(name + "_violated")
    elif state == "not_proven" or derived == "not_proven":
        derived = "not_proven"
    if state == "proven" and derived != "proven":
        output["errors"].extend(sorted(set(cell_errors)) or ["proof_cell_unbound"])
    elif state != derived:
        output["errors"].append("proof_state_inconsistent")
    output.update({
        "state": derived,
        "inventory_sha256": value.get("inventory_sha256"),
        "entry_count": len(entries),
    })
    output["errors"] = sorted(set(output["errors"]))
    return output, hard


def algebra_validate_graph(graph):
    if not isinstance(graph, dict):
        return {"valid": False, "error": "evidence_graph_missing"}, ["evidence_graph_missing"]
    nodes = graph.get("nodes")
    edges = graph.get("edges")
    if not isinstance(nodes, list) or not nodes or not isinstance(edges, list):
        return {"valid": False, "error": "evidence_graph_shape"}, ["evidence_graph_shape"]
    node_map = {}
    for node in nodes:
        if not isinstance(node, dict) or not algebra_nonempty_string(node.get("id")) or not algebra_nonempty_string(node.get("kind")):
            return {"valid": False, "error": "evidence_graph_node_invalid"}, ["evidence_graph_node_invalid"]
        if node["id"] in node_map:
            return {"valid": False, "error": "evidence_graph_duplicate_node"}, ["evidence_graph_duplicate_node"]
        node_map[node["id"]] = node
    adjacency = {node_id: [] for node_id in node_map}
    for edge in edges:
        if not isinstance(edge, dict) or edge.get("from") not in node_map or edge.get("to") not in node_map:
            return {"valid": False, "error": "evidence_graph_edge_unknown_node"}, ["evidence_graph_edge_unknown_node"]
        source = node_map[edge["from"]]["kind"]
        target = node_map[edge["to"]]["kind"]
        if source in ("replacement_receipt", "postrun_runtime_bindings") and target in ("frozen_candidate_manifest", "candidate_compile_time_input", "detached_permit"):
            return {"valid": False, "error": "postrun_compile_time_binding"}, ["postrun_compile_time_binding"]
        if source == "frozen_candidate_manifest" and target == "replacement_receipt":
            return {"valid": False, "error": "evidence_graph_forbidden_edge"}, ["evidence_graph_forbidden_edge"]
        adjacency[edge["from"]].append(edge["to"])
    temporary = set()
    permanent = set()
    cyclic = []
    def visit(node_id):
        if node_id in permanent:
            return
        if node_id in temporary:
            cyclic.append(node_id)
            return
        temporary.add(node_id)
        for child in adjacency.get(node_id, []):
            visit(child)
        temporary.remove(node_id)
        permanent.add(node_id)
    for node_id in sorted(node_map):
        visit(node_id)
    if cyclic:
        return {"valid": False, "error": "evidence_graph_cycle"}, ["evidence_graph_cycle"]
    return {"valid": True, "error": None}, []


def algebra_validate_l3(value, candidate_hash, projection_mode):
    handoffs = {handoff: "open" for handoff in ALGEBRA_REQUIRED_HANDOFFS}
    output = {
        "receipt_valid": False,
        "handoffs": handoffs,
        "projection_pass": False,
        "synthetic": False,
        "errors": [],
    }
    hard = []
    if not isinstance(value, dict):
        output["errors"].append("l3_input_missing")
        return output, hard, False
    receipt = value.get("receipt")
    if receipt is None:
        output["errors"].append("replacement_receipt_missing")
        return output, hard, False
    if not isinstance(receipt, dict):
        hard.append("replacement_receipt_not_object")
        output["errors"].append("replacement_receipt_not_object")
        return output, hard, False
    synthetic = receipt.get("synthetic")
    output["synthetic"] = synthetic is True
    if receipt.get("format") == "v25-c2-sql-boundary-receipt":
        output["errors"].append("historical_receipt_only")
        return output, hard, False
    if synthetic is True and not projection_mode:
        hard.append("synthetic_receipt_not_authoritative")
        output["errors"].append("synthetic_receipt_not_authoritative")
        return output, hard, False
    required_top = {
        "format", "v", "synthetic", "lifecycle_count", "candidate", "permit", "replaces",
        "postmaster", "recipes", "host_topology", "handoffs", "observations", "archive_refs",
        "network", "environment", "result",
    }
    if synthetic is True:
        required_top |= {"synthetic_id", "assumed_candidate_hash", "generated_marker"}
    if set(receipt) != required_top:
        hard.append("replacement_receipt_fields")
        output["errors"].append("replacement_receipt_fields")
    if receipt.get("format") != "v25-c2-replacement-l3-receipt" or receipt.get("v") != 2:
        hard.append("replacement_receipt_format")
    if receipt.get("lifecycle_count") != 1:
        hard.append("replacement_receipt_lifecycle_count")
    candidate = receipt.get("candidate")
    if not isinstance(candidate, dict):
        candidate = {}
        hard.append("replacement_receipt_candidate_invalid")
    receipt_candidate_hash = candidate.get("manifest_hash") or receipt.get("assumed_candidate_hash")
    candidate_matches = receipt_candidate_hash == candidate_hash
    if not candidate_matches:
        output["errors"].append("candidate_hash_mismatch")
    permit = receipt.get("permit")
    if not isinstance(permit, dict):
        permit = {}
        hard.append("replacement_receipt_permit_invalid")
    if permit.get("bound_candidate_manifest_hash") != receipt_candidate_hash:
        hard.append("replacement_receipt_permit_candidate_mismatch")
    if permit.get("detached") is not True or permit.get("created_after_manifest") is not True:
        hard.append("replacement_receipt_permit_not_detached_after_manifest")
    replaces = receipt.get("replaces")
    if not isinstance(replaces, list) or len(replaces) < 2 or replaces[0] != ALGEBRA_OLD_RECEIPT_SHA256 or replaces[1] != ALGEBRA_OLD_LIFECYCLE_SHA256:
        hard.append("wrong_replaces_chain")
    postmaster = receipt.get("postmaster")
    if not isinstance(postmaster, dict) or postmaster.get("postgresql_major") != 18 or postmaster.get("single_postmaster") is not True or postmaster.get("started_after_permit") is not True or postmaster.get("stopped_after_run") is not True or postmaster.get("one_lifecycle_evidence") is not True:
        hard.append("replacement_receipt_postmaster_invalid")
    topology = receipt.get("host_topology")
    if not isinstance(topology, dict) or topology.get("production_host_executable") is not True or topology.get("ordinary_registry_discovery") is not True or topology.get("test_child_disclosure") != "not_test_child":
        output["errors"].append("replacement_receipt_topology_not_production")
    observations = receipt.get("observations")
    if not isinstance(observations, dict):
        observations = {}
        hard.append("replacement_receipt_observations_invalid")
    for observation_id, observation in observations.items():
        if not algebra_nonempty_string(observation_id) or not isinstance(observation, dict) or not algebra_hex64(observation.get("sha256")) or observation.get("archived_before_receipt") is not True or observation.get("runtime_bound") is not True:
            hard.append("replacement_receipt_observation_invalid")
            break
    rows = receipt.get("recipes")
    if not isinstance(rows, list) or not rows:
        output["errors"].append("replacement_receipt_recipes_missing")
        rows = []
    receipt_handoffs = receipt.get("handoffs")
    if not isinstance(receipt_handoffs, list):
        receipt_handoffs = []
        output["errors"].append("replacement_receipt_handoffs_invalid")
    seen = set()
    for handoff in receipt_handoffs:
        if not isinstance(handoff, dict):
            output["errors"].append("replacement_receipt_handoff_invalid")
            continue
        handoff_id = handoff.get("handoff_id")
        if handoff_id not in ALGEBRA_REQUIRED_HANDOFFS:
            output["errors"].append("replacement_receipt_unknown_handoff")
            continue
        seen.add(handoff_id)
        if (synthetic is not True and candidate_matches and handoff.get("discharged") is True
                and handoff.get("candidate_hash") == receipt_candidate_hash
                and isinstance(handoff.get("evidence_refs"), list) and handoff.get("evidence_refs")):
            handoffs[handoff_id] = "discharged"
        else:
            handoffs[handoff_id] = "open"
    if seen != set(ALGEBRA_REQUIRED_HANDOFFS):
        output["errors"].append("missing_handoff")
    if receipt.get("provenance", {}).get("compile_time_input") is True:
        hard.append("postrun_compile_time_binding")
    valid = (
        not hard
        and candidate_matches
        and "replacement_receipt_topology_not_production" not in output["errors"]
        and "missing_handoff" not in output["errors"]
        and all(state == "discharged" for state in handoffs.values())
    )
    output["receipt_valid"] = valid if synthetic is not True else False
    output["errors"] = sorted(set(output["errors"]))
    return output, hard, synthetic is True and projection_mode and candidate_matches and not hard


def algebra_entry_leaf_closed(record, seed_valid, seed):
    if record is None:
        return False
    return record.get("closure_kind") in ALGEBRA_PASS_CLOSURE_KINDS and seed_valid.get(record["binding_id"], {}).get(seed) is True


def algebra_children_by_parent(entries):
    family_children = {}
    done_children = {}
    for entry in entries:
        kind = entry.get("kind")
        source = entry.get("source_ref", {})
        if kind == "case":
            family = source.get("family")
            done = source.get("done_when")
            if isinstance(family, str):
                family_children.setdefault(family, []).append(entry["id"])
            if isinstance(done, str):
                done_children.setdefault(done, []).append(entry["id"])
        elif kind == "branch":
            for family in source.get("family_ids", []) if isinstance(source.get("family_ids"), list) else []:
                family_children.setdefault(family, []).append(entry["id"])
            for done in source.get("done_when_ids", []) if isinstance(source.get("done_when_ids"), list) else []:
                done_children.setdefault(done, []).append(entry["id"])
    for mapping in (family_children, done_children):
        for children in mapping.values():
            children.sort()
    return family_children, done_children


def algebra_independent_predicates_proven(parent_id, artifact):
    if artifact.get("status") != "validated_exact":
        return False, [], "missing"
    row = artifact.get("entries", {}).get(parent_id)
    if not isinstance(row, dict):
        return False, [], "missing"
    predicates = row.get("predicates")
    if not isinstance(predicates, list):
        return False, [], "invalid"
    proof_refs = []
    for predicate in predicates:
        if not isinstance(predicate, dict) or not algebra_nonempty_string(predicate.get("predicate_id")):
            return False, proof_refs, "invalid"
        proof_refs.append(predicate["predicate_id"])
        if predicate.get("proof_state") != "proven":
            return False, proof_refs, "unproven"
    return True, proof_refs, "proven"


def algebra_member_closed(member_id, closed_cases, closed_branches, inventory_index):
    kind = inventory_index.get(member_id, {}).get("kind")
    if kind == "case":
        return member_id in closed_cases
    if kind == "branch":
        return member_id in closed_branches
    return False


def algebra_evaluate_seed(seed, inventory_info, binding_records, binding_seed_valid, contract_artifacts):
    entries = inventory_info["entries"]
    index = inventory_info["index"]
    by_obligation = {record["obligation_id"]: record for record in binding_records}
    closed_cases = set()
    closed_branches = set()
    leaf_details = {}
    for entry in entries:
        if entry["kind"] not in ALGEBRA_LEAF_KINDS:
            continue
        record = by_obligation.get(entry["id"])
        closed = algebra_entry_leaf_closed(record, binding_seed_valid, seed)
        if closed:
            if entry["kind"] == "case":
                closed_cases.add(entry["id"])
            else:
                closed_branches.add(entry["id"])
        leaf_details[entry["id"]] = {"closed": closed, "record": record}
    family_children, done_children = algebra_children_by_parent(entries)
    function_map = contract_artifacts["function_ref_dependency_map"]
    predicates = contract_artifacts["independent_predicates"]
    closed_function_refs = set()
    function_mapped = {}
    for entry in entries:
        if entry["kind"] != "function_ref":
            continue
        mapping = function_map.get("entries", {}).get(entry["id"]) if function_map.get("status") == "validated_exact" else None
        closed = False
        mapped = []
        if isinstance(mapping, dict) and mapping.get("mapping_status") == "validated_exact":
            successor = mapping.get("successor_mapping")
            if isinstance(successor, dict) and successor.get("status") == "validated_exact":
                parent_kind = mapping.get("parent_kind")
                parent_id = mapping.get("parent_id")
                occurrence = entry.get("source_ref", {}).get("occurrence", {})
                if parent_kind != occurrence.get("parent_kind") or parent_id != occurrence.get("parent_id"):
                    closed = False
                elif parent_kind in ("case", "branch") and mapping.get("dependency_rule") == "direct_parent":
                    closed = algebra_member_closed(parent_id, closed_cases, closed_branches, index)
                    mapped = [parent_id] if closed else []
                elif parent_kind in ("family", "done_when"):
                    member_ids = mapping.get("member_ids")
                    if isinstance(member_ids, list) and member_ids and all(isinstance(row, str) for row in member_ids):
                        member_ids = sorted(set(member_ids))
                        states = [algebra_member_closed(row, closed_cases, closed_branches, index) for row in member_ids]
                        rule = mapping.get("dependency_rule")
                        if rule == "any_member":
                            closed = any(states)
                        elif rule == "all_members":
                            closed = all(states)
                        elif rule == "exact_subset":
                            closed = all(states)
                        if closed:
                            mapped = [row for row in member_ids if algebra_member_closed(row, closed_cases, closed_branches, index)]
        if closed:
            closed_function_refs.add(entry["id"])
        function_mapped[entry["id"]] = mapped
    closed_parents = set()
    parent_details = {}
    for entry in entries:
        if entry["kind"] not in ("family", "done_when"):
            continue
        children = (family_children if entry["kind"] == "family" else done_children).get(entry["id"], [])
        children_closed = bool(children) and all(
            algebra_member_closed(child, closed_cases, closed_branches, index) for child in children
        )
        predicates_proven, proof_refs, _predicate_state = algebra_independent_predicates_proven(entry["id"], predicates)
        closed = children_closed and predicates_proven
        if closed:
            closed_parents.add(entry["id"])
        parent_details[entry["id"]] = {
            "closed": closed,
            "children": children,
            "proof_refs": proof_refs,
        }
    closed_ids = set(closed_cases) | set(closed_branches) | set(closed_function_refs) | set(closed_parents)
    return {
        "closed_cases": closed_cases,
        "closed_branches": closed_branches,
        "closed_function_refs": closed_function_refs,
        "closed_parents": closed_parents,
        "closed_ids": closed_ids,
        "leaf_details": leaf_details,
        "function_mapped": function_mapped,
        "parent_details": parent_details,
    }


def algebra_make_entries(inventory_info, evaluation, binding_records, historical_by_row):
    output = []
    binding_by_obligation = {record["obligation_id"]: record for record in binding_records}
    for base in inventory_info["entries"]:
        entry_id = base["id"]
        kind = base["kind"]
        closed = entry_id in evaluation["closed_ids"]
        record = binding_by_obligation.get(entry_id)
        closure_evidence = None
        mapped = None
        proof_refs = []
        test_id = None
        binding_id = None
        closure_kind = "unbound"
        if closed and kind in ALGEBRA_LEAF_KINDS and record is not None:
            binding = record["binding"]
            test_id = binding.get("test_id")
            binding_id = record["binding_id"]
            closure_kind = record.get("closure_kind")
            closure_evidence = [record["binding_id"]]
        elif closed and kind in ("family", "done_when"):
            detail = evaluation["parent_details"].get(entry_id, {})
            closure_evidence = list(detail.get("children", []))
            proof_refs = list(detail.get("proof_refs", []))
        elif closed and kind == "function_ref":
            mapped = list(evaluation["function_mapped"].get(entry_id, []))
        history_ids = [row["disposition_id"] for row in historical_by_row.get(entry_id, [])]
        row = {
            "id": entry_id,
            "kind": kind,
            "source_ref": base["source_ref"],
            "source_sha256": base["source_sha256"],
            "status": "CLOSED" if closed else "UNBOUND",
            "covered": closed,
            "test_id": test_id if closed and kind in ALGEBRA_LEAF_KINDS else None,
            "closure_kind": closure_kind if closed and kind in ALGEBRA_LEAF_KINDS else ("unbound" if not closed else "rollup"),
            "binding_id": binding_id if closed and kind in ALGEBRA_LEAF_KINDS else None,
            "closure_evidence": closure_evidence,
            "mapped_obligation_ids": mapped,
            "historical_disposition_ids": history_ids,
            "proof_refs": proof_refs,
        }
        output.append(row)
    return output


def algebra_seed_closure_bytes(entries):
    normalized = []
    for entry in entries:
        row = dict(entry)
        normalized.append(row)
    return canonical_bytes(normalized)


def algebra_evaluate_vector(vector):
    hard_errors = []
    vector_id = vector.get("vector_id") if isinstance(vector, dict) else None
    if not isinstance(vector, dict) or vector.get("format") != ALGEBRA_VECTOR_FORMAT or vector.get("v") != 1:
        hard_errors.append("vector_format")
    if vector.get("owner_signoff") is not None or vector.get("signoff_input") is not None:
        hard_errors.append("signoff_input_forbidden")
    candidate, candidate_errors = algebra_validate_candidate(vector.get("candidate"))
    hard_errors.extend(candidate_errors)
    candidate_hash = vector.get("candidate", {}).get("manifest_hash") if isinstance(vector.get("candidate"), dict) else None
    inventory_info, inventory_errors = algebra_validate_inventory(vector.get("inventory"), vector.get("inventory_sha256"))
    hard_errors.extend(inventory_errors)
    if inventory_info is None:
        inventory_info = {"entries": [], "index": {}, "ids": [], "counts": {kind: 0 for kind in ALGEBRA_KINDS}, "sha256": None}
    seed_outcomes, outcome_errors = algebra_validate_test_outcomes(vector.get("test_outcomes"))
    hard_errors.extend(outcome_errors)
    if seed_outcomes is None:
        seed_outcomes = {"seed0": {"run_id": None, "tests": {}}, "seed25": {"run_id": None, "tests": {}}}
    contract_artifacts, extraction_statuses = algebra_contract_artifacts(vector)
    bindings = vector.get("bindings")
    if not isinstance(bindings, list):
        bindings = []
        hard_errors.append("bindings_invalid")
    seen_obligations = set()
    duplicate_obligations = set()
    for binding in bindings:
        obligation = binding.get("obligation_id") if isinstance(binding, dict) else None
        if isinstance(obligation, str):
            if obligation in seen_obligations:
                duplicate_obligations.add(obligation)
            seen_obligations.add(obligation)
    if duplicate_obligations:
        hard_errors.append("duplicate_active_binding")
    binding_records = []
    binding_seed_valid = {}
    invalid_binding_ids = set()
    invalid_reasons = []
    non_ordinary_counts = {kind: 0 for kind in ALGEBRA_CLOSURE_KINDS}
    branch_arms = contract_artifacts["branch_arm_obligations"]
    for binding in bindings:
        record, seed_valid, reasons, binding_hard = algebra_validate_binding(
            binding, inventory_info["index"], candidate or {}, branch_arms, seed_outcomes
        )
        if record is None:
            invalid_reasons.extend(reasons)
            hard_errors.extend(binding_hard)
            continue
        if record["obligation_id"] in duplicate_obligations:
            reasons.append("duplicate_active_binding")
        closure_kind = record.get("closure_kind")
        if closure_kind in non_ordinary_counts and closure_kind not in ALGEBRA_PASS_CLOSURE_KINDS:
            non_ordinary_counts[closure_kind] += 1
        if record["obligation_id"] in duplicate_obligations:
            seed_valid = {"seed0": False, "seed25": False}
        binding_records.append(record)
        binding_seed_valid[record["binding_id"]] = seed_valid
        if reasons or binding_hard or record["obligation_id"] in duplicate_obligations:
            invalid_binding_ids.add(record["binding_id"])
            invalid_reasons.extend(reasons)
            hard_errors.extend(binding_hard)
    historical_input = vector.get("historical_dispositions")
    if not isinstance(historical_input, list):
        historical_input = []
    historical = []
    historical_by_row = {}
    for index, row in enumerate(historical_input):
        if not isinstance(row, dict):
            continue
        disposition_id = row.get("disposition_id")
        obligation_id = row.get("obligation_id")
        if not algebra_nonempty_string(disposition_id):
            disposition_id = "historical-" + str(index)
        clean = dict(row)
        clean["disposition_id"] = disposition_id
        clean["superseded_by_active_binding"] = False
        historical.append(clean)
        if isinstance(obligation_id, str):
            historical_by_row.setdefault(obligation_id, []).append(clean)
    seed_evaluations = {}
    seed_entries = {}
    seed_digests = {}
    for seed in ("seed0", "seed25"):
        evaluation = algebra_evaluate_seed(seed, inventory_info, binding_records, binding_seed_valid, contract_artifacts)
        entries = algebra_make_entries(inventory_info, evaluation, binding_records, historical_by_row)
        seed_evaluations[seed] = evaluation
        seed_entries[seed] = entries
        seed_digests[seed] = sha256(algebra_seed_closure_bytes(entries))
    final_closed_ids = seed_evaluations["seed0"]["closed_ids"] & seed_evaluations["seed25"]["closed_ids"]
    final_evaluation = dict(seed_evaluations["seed0"])
    final_evaluation["closed_ids"] = final_closed_ids
    entries = []
    for row0, row25 in zip(seed_entries["seed0"], seed_entries["seed25"]):
        row = dict(row0)
        if row["id"] not in final_closed_ids:
            row.update({
                "status": "UNBOUND",
                "covered": False,
                "test_id": None,
                "closure_kind": "unbound",
                "binding_id": None,
                "closure_evidence": None,
                "mapped_obligation_ids": None,
                "proof_refs": [],
            })
        entries.append(row)
    closed_ids_set = set(final_closed_ids)
    for disposition in historical:
        obligation_id = disposition.get("obligation_id")
        disposition["superseded_by_active_binding"] = obligation_id in closed_ids_set
    counts = {}
    for kind in ALGEBRA_KINDS:
        total = inventory_info["counts"].get(kind, 0)
        closed = sum(1 for row in entries if row["kind"] == kind and row["status"] == "CLOSED")
        counts[kind] = {"closed": closed, "total": total}
    status_counts = {
        "CLOSED": sum(1 for row in entries if row["status"] == "CLOSED"),
        "UNBOUND": sum(1 for row in entries if row["status"] == "UNBOUND"),
    }
    seeds_equal = algebra_seed_closure_bytes(seed_entries["seed0"]) == algebra_seed_closure_bytes(seed_entries["seed25"])
    proof_sections = vector.get("proof_sections") if isinstance(vector.get("proof_sections"), dict) else {}
    owner_proof, owner_proof_hard = algebra_validate_proof_section(proof_sections.get("owner_isolation"), "owner_isolation", candidate_hash)
    extio_proof, extio_proof_hard = algebra_validate_proof_section(proof_sections.get("external_io"), "external_io", candidate_hash)
    hard_errors.extend(owner_proof_hard)
    hard_errors.extend(extio_proof_hard)
    l3_input = vector.get("l3") if isinstance(vector.get("l3"), dict) else {}
    projection_mode = l3_input.get("projection") is True
    l3, l3_hard, projection_receipt_valid = algebra_validate_l3(l3_input, candidate_hash, projection_mode)
    hard_errors.extend(l3_hard)
    graph, graph_hard = algebra_validate_graph(vector.get("evidence_graph"))
    hard_errors.extend(graph_hard)
    hard_errors = sorted(set(hard_errors))
    invalid_reasons = sorted(set(invalid_reasons))
    invalid_binding_ids_sorted = sorted(invalid_binding_ids)
    open_ids = [row["id"] for row in entries if row["status"] != "CLOSED"]
    all_closed = not open_ids and bool(entries)
    structural_ids = set(historical_by_row)
    structural_ids.update(record["obligation_id"] for record in binding_records)
    structural_leaf_coverage = all(
        row["id"] in structural_ids for row in entries if row["kind"] in ALGEBRA_LEAF_KINDS
    )
    owner_historical_rows = [row for row in historical if row.get("disposition_kind") in ("owner_ruling", "owner_residual") or row.get("original_outcome") in ("covered", "reclassified", "waived", "relocated_closed", "covered_merged_spine_closed", "reclassified_typelevel_closed")]
    proof_states = {"owner_isolation": owner_proof["state"], "external_io": extio_proof["state"]}
    proofs_proven = owner_proof["state"] == "proven" and extio_proof["state"] == "proven"
    handoffs_discharged = l3["receipt_valid"] and all(state == "discharged" for state in l3["handoffs"].values())
    projection_pass = bool(
        projection_receipt_valid
        and all_closed
        and proofs_proven
        and seeds_equal
        and not hard_errors
        and not invalid_reasons
    )
    l3["projection_pass"] = projection_pass
    if hard_errors:
        result_state = "invalid_evidence"
        error_code = hard_errors[0]
    elif invalid_reasons:
        result_state = "invalid_evidence"
        error_code = invalid_reasons[0]
    elif owner_proof["state"] == "violated" or extio_proof["state"] == "violated":
        result_state = "invalid_evidence"
        error_code = "proof_violated"
    elif not all_closed:
        if structural_leaf_coverage and owner_historical_rows and status_counts["CLOSED"] == 0:
            result_state = "complete_with_owner_rulings_diagnostic_only"
            error_code = None
        else:
            result_state = "incomplete_open"
            error_code = None
    elif not proofs_proven:
        result_state = "incomplete_open"
        error_code = "proof_not_proven"
    elif not handoffs_discharged:
        result_state = "incomplete_open"
        error_code = "l3_handoffs_open"
    elif not seeds_equal:
        result_state = "incomplete_open"
        error_code = "seed_byte_drift"
    else:
        result_state = "pass"
        error_code = None
    acceptance = result_state == "pass"
    result = {
        "format": ALGEBRA_FORMAT,
        "v": 2,
        "vector_id": vector_id,
        "baseline_ledger_sha256": inventory_info.get("sha256"),
        "candidate_hash": candidate_hash,
        "closure_algorithm_version": ALGEBRA_ALGORITHM_VERSION,
        "entries": entries,
        "counts": counts,
        "status_counts": status_counts,
        "non_ordinary_counts": non_ordinary_counts,
        "historical_dispositions": historical,
        "extraction": {
            "branch_arm_obligations": extraction_statuses["branch_arm_obligations"],
            "function_ref_dependency_map": extraction_statuses["function_ref_dependency_map"],
            "independent_predicates": extraction_statuses["independent_predicates"],
        },
        "owner_isolation": owner_proof,
        "external_io": extio_proof,
        "l3": l3,
        "evidence_graph": graph,
        "seeds": {
            "seed0_closure_sha256": seed_digests["seed0"],
            "seed25_closure_sha256": seed_digests["seed25"],
            "byte_equal": seeds_equal,
        },
        "result": {
            "state": result_state,
            "acceptance": acceptance,
            "error_code": error_code,
            "open_ids": open_ids,
            "invalid_binding_ids": invalid_binding_ids_sorted,
            "rebind_required": sorted(set(historical_by_row) - closed_ids_set),
        },
    }
    return result


def algebra_expected_match(expected, result):
    if not isinstance(expected, dict):
        return ["expected_missing"]
    failures = []
    checks = (
        ("result", result["result"]["state"]),
        ("acceptance", result["result"]["acceptance"]),
        ("error_code", result["result"]["error_code"]),
        ("invalid_binding_ids", result["result"]["invalid_binding_ids"]),
    )
    for key, actual in checks:
        if key in expected and expected[key] != actual:
            failures.append(key + ":expected=" + repr(expected[key]) + ":actual=" + repr(actual))
    if "open_ids" in expected and expected["open_ids"] != result["result"]["open_ids"]:
        failures.append("open_ids_mismatch")
    if "closed_counts" in expected:
        actual_counts = {kind: row["closed"] for kind, row in result["counts"].items()}
        if expected["closed_counts"] != actual_counts:
            failures.append("closed_counts:expected=" + repr(expected["closed_counts"]) + ":actual=" + repr(actual_counts))
    if "proof_states" in expected:
        actual_states = {
            "owner_isolation": result["owner_isolation"]["state"],
            "external_io": result["external_io"]["state"],
        }
        if expected["proof_states"] != actual_states:
            failures.append("proof_states_mismatch")
    if "handoff_states" in expected and expected["handoff_states"] != result["l3"]["handoffs"]:
        failures.append("handoff_states_mismatch")
    if "projection_pass" in expected and expected["projection_pass"] != result["l3"]["projection_pass"]:
        failures.append("projection_pass_mismatch")
    return failures


def algebra_evaluate_vector_file(path):
    raw = pathlib.Path(path).read_bytes()
    vector = strict_json(raw, "algebra_vector:" + pathlib.Path(path).name)
    result = algebra_evaluate_vector(vector)
    expected_failures = algebra_expected_match(vector.get("expected"), result)
    canonical = canonical_bytes(result)
    return {
        "path": str(pathlib.Path(path)),
        "vector_id": vector.get("vector_id"),
        "result": result,
        "canonical_bytes": canonical,
        "canonical_sha256": sha256(canonical),
        "expected_failures": expected_failures,
        "pinned_sha256": vector.get("canonical_result_sha256"),
        "pin_match": vector.get("canonical_result_sha256") in (None, sha256(canonical)),
    }


def run_c2_algebra_vector_parity(fixtures_dir=None):
    """Run the offline schema-v2 golden-vector parity corpus in Python.

    Returns a machine-readable report.  This function is intentionally importable
    so verification can run without entering the PostgreSQL/lifecycle gate CLI.
    """
    root = pathlib.Path(fixtures_dir) if fixtures_dir is not None else ALGEBRA_VECTOR_DIR
    rows = []
    failures = []
    if not root.is_dir():
        raise Unverified("c2_algebra_fixture_dir_missing")
    for path in sorted(root.glob("GV-*.json")):
        evaluated = algebra_evaluate_vector_file(path)
        row = {
            "file": path.name,
            "vector_id": evaluated["vector_id"],
            "canonical_sha256": evaluated["canonical_sha256"],
            "result_state": evaluated["result"]["result"]["state"],
            "acceptance": evaluated["result"]["result"]["acceptance"],
            "error_code": evaluated["result"]["result"]["error_code"],
            "expected_failures": evaluated["expected_failures"],
            "pin_match": evaluated["pin_match"],
        }
        rows.append(row)
        if evaluated["expected_failures"] or not evaluated["pin_match"]:
            failures.append({"file": path.name, "expected_failures": evaluated["expected_failures"], "pin_match": evaluated["pin_match"]})
    report = {
        "format": "v25-c2-pass-algebra-python-parity-report",
        "v": 1,
        "vector_count": len(rows),
        "vectors": rows,
        "result": "pass" if len(rows) == 53 and not failures else "fail",
        "failures": failures,
    }
    return report


# WI-C-04 extraction-consumer anchors.  These are the canonical sha256 values of
# the normalized consumer documents produced from the exact pinned extraction
# fixtures; the Rust harness pins the same values so both consumers stay
# byte-identical by exact obligation ID.
ALGEBRA_EXTRACTION_NORMALIZED_SHA256 = {
    "branch_arm_obligations": "2d53a62597a2279e0ddeed60345d1991f61b32c0574e3638838126ea76210fa4",
    "function_ref_dependency_map": "e24dea98bd0974d54f2ecdfbe0595711518e060fbd718780f439a7c6f00c863b",
    "independent_predicates": "c27248f41b955ee719ec350bc43f8451a32cfedffa9123d46bcdc00aab5793dc",
}
ALGEBRA_EXTRACTION_ENTRY_COUNTS = {
    "branch_arm_obligations": 516,
    "function_ref_dependency_map": 4488,
    "independent_predicates": 35,
}
ALGEBRA_EXTRACTION_PROBE_EXPECTED_ERRORS = {
    "wrong_hash": "branch_arm_obligations:artifact_hash",
    "duplicate_id": "branch_arm_obligations:duplicate_id",
    "unknown_id": "branch_arm_obligations:unknown_id",
    "missing_source_hash": "branch_arm_obligations:missing_source_hash",
    "empty_function_mapping": "function_ref_dependency_map:empty_function_mapping",
    "if_direction_collapsed": "branch_arm_obligations:unresolved_if_direction_collapsed",
    "counts_mismatch": "branch_arm_obligations:counts_mismatch",
    "validation_invalid": "branch_arm_obligations:validation_invalid",
    "extraction_not_exact": "branch_arm_obligations:extraction_not_exact",
    "if_successor_predicate_present": "branch_arm_obligations:if_successor_predicate_invalid",
    "successor_direction_invalid": "branch_arm_obligations:successor_direction_invalid",
    "missing_row": "branch_arm_obligations:ledger_id_set_mismatch",
    "source_line_mismatch": "branch_arm_obligations:source_line_mismatch",
    "wi_a_open_row_invalid": "branch_arm_obligations:wi_a_open_row_invalid",
    "parent_reference_mismatch": "function_ref_dependency_map:parent_reference_mismatch",
    "dependency_extraction_mismatch": "function_ref_dependency_map:dependency_extraction_mismatch",
    "unknown_function_id": "function_ref_dependency_map:unknown_id",
    "interpretation_mismatch": "function_ref_dependency_map:certain_interpretation_mismatch",
    "declared_child_counts_mismatch": "independent_predicates:declared_child_counts_mismatch",
    "additional_predicates_status_mismatch": "independent_predicates:additional_predicates_status_mismatch",
    "pure_child_rollup_invalid": "independent_predicates:pure_child_rollup_invalid",
    "consumer_duplicate_entry": "branch_arm_obligations:duplicate_entry",
    "consumer_empty_function_mapping": "function_ref_dependency_map:empty_function_mapping",
    "consumer_not_validated_exact": "branch_arm_obligations:not_validated_exact",
}


def algebra_extraction_negative_probes():
    """Fail-closed probes over in-memory mutations of the pinned fixtures.

    The fixture files are never rewritten; every probe re-parses the exact
    pinned bytes and mutates only the fresh object graph.  Mutation probes
    pass artifact_sha256=None so the consumer re-hashes the mutated canonical
    document exactly as it would hash corrupted fixture bytes.
    """
    probes = []

    def run_probe(probe_id, name, mutate, artifact_sha256=None):
        spec = ALGEBRA_EXTRACTION_SPECS[name]
        raw = (ALGEBRA_CONTRACT_DIR / spec["filename"]).read_bytes()
        document = strict_json(raw, "extraction_probe:" + probe_id)
        if mutate is not None:
            mutate(document)
        artifact = algebra_normalize_contract_document(document, name, artifact_sha256, False)
        return {
            "probe": probe_id,
            "artifact": name,
            "status": artifact["status"],
            "errors": artifact["errors"],
            "entry_count": len(artifact["entries"]),
        }

    probes.append(run_probe("wrong_hash", "branch_arm_obligations", None, "0" * 64))

    def duplicate_first_row(document):
        rows = document["rows"]
        rows.append(dict(rows[0]))

    probes.append(run_probe("duplicate_id", "branch_arm_obligations", duplicate_first_row))

    def unknown_first_row(document):
        document["rows"][0]["id"] = "ORIGINAL:v24/host/worker.py:no_such_function:1:If"

    probes.append(run_probe("unknown_id", "branch_arm_obligations", unknown_first_row))

    def missing_source_hash(document):
        del document["rows"][0]["source"]["inventory_sha256"]

    probes.append(run_probe("missing_source_hash", "branch_arm_obligations", missing_source_hash))

    def empty_function_mapping(document):
        document["rows"][0]["member_ids"] = []

    probes.append(run_probe("empty_function_mapping", "function_ref_dependency_map", empty_function_mapping))

    def collapse_if_direction(document):
        row = next(row for row in document["rows"] if row.get("source", {}).get("branch_type") == "If")
        row["extraction"]["obligation_extraction"]["arm_direction"] = "taken_only"

    probes.append(run_probe("if_direction_collapsed", "branch_arm_obligations", collapse_if_direction))

    def corrupt_counts(document):
        document["counts"]["row_count"] = 515

    probes.append(run_probe("counts_mismatch", "branch_arm_obligations", corrupt_counts))

    def corrupt_validation(document):
        document["validation"]["counts_match"] = False

    probes.append(run_probe("validation_invalid", "branch_arm_obligations", corrupt_validation))

    def corrupt_extraction_status(document):
        document["rows"][0]["extraction"]["status"] = "guessed"

    probes.append(run_probe("extraction_not_exact", "branch_arm_obligations", corrupt_extraction_status))

    def if_successor_present(document):
        row = next(row for row in document["rows"] if row.get("source", {}).get("branch_type") == "If")
        row["extraction"]["obligation_extraction"]["successor_predicate"] = "invented successor predicate"

    probes.append(run_probe("if_successor_predicate_present", "branch_arm_obligations", if_successor_present))

    def corrupt_successor_direction(document):
        document["rows"][0]["extraction"]["obligation_extraction"]["arm_direction"] = "both_directions"

    probes.append(run_probe("successor_direction_invalid", "branch_arm_obligations", corrupt_successor_direction))

    def drop_first_row(document):
        document["rows"].pop(0)

    probes.append(run_probe("missing_row", "branch_arm_obligations", drop_first_row))

    def corrupt_line_text(document):
        document["rows"][0]["source"]["exact_line_text"] = "corrupted line text"

    probes.append(run_probe("source_line_mismatch", "branch_arm_obligations", corrupt_line_text))

    def corrupt_wi_a_open(document):
        document["rows"][0]["wi_a_open_row"] = "yes"

    probes.append(run_probe("wi_a_open_row_invalid", "branch_arm_obligations", corrupt_wi_a_open))

    def corrupt_parent_reference(document):
        document["rows"][0]["parent"]["id"] = "CORRUPTED-PARENT"

    probes.append(run_probe("parent_reference_mismatch", "function_ref_dependency_map", corrupt_parent_reference))

    def corrupt_dependency_extraction(document):
        document["rows"][0]["dependency_extraction"]["minimum_nonempty_mapping_required"] = False

    probes.append(run_probe("dependency_extraction_mismatch", "function_ref_dependency_map", corrupt_dependency_extraction))

    def unknown_function_row(document):
        document["rows"][0]["id"] = "FR/no_such_parent/0"

    probes.append(run_probe("unknown_function_id", "function_ref_dependency_map", unknown_function_row))

    def corrupt_interpretation(document):
        document["exact_machine_interpretation"]["certain"] = []

    probes.append(run_probe("interpretation_mismatch", "function_ref_dependency_map", corrupt_interpretation))

    def corrupt_child_counts(document):
        document["rows"][0]["declared_child_counts"]["cases"] = 999999

    probes.append(run_probe("declared_child_counts_mismatch", "independent_predicates", corrupt_child_counts))

    def corrupt_additional_status(document):
        document["rows"][0]["additional_independent_predicates_status"] = "resolved"

    probes.append(run_probe("additional_predicates_status_mismatch", "independent_predicates", corrupt_additional_status))

    def corrupt_pure_rollup(document):
        document["rows"][0]["pure_child_rollup_sufficient"] = True

    probes.append(run_probe("pure_child_rollup_invalid", "independent_predicates", corrupt_pure_rollup))

    def run_consumer_probe(probe_id, name, document):
        artifact = algebra_normalize_contract_document(document, name, None, False)
        return {
            "probe": probe_id,
            "artifact": name,
            "status": artifact["status"],
            "errors": artifact["errors"],
            "entry_count": len(artifact["entries"]),
        }

    branch_consumer_format = ALGEBRA_EXTRACTION_SPECS["branch_arm_obligations"]["consumer_format"]
    function_consumer_format = ALGEBRA_EXTRACTION_SPECS["function_ref_dependency_map"]["consumer_format"]

    duplicate_consumer = {
        "format": branch_consumer_format,
        "v": 1,
        "extraction_status": "validated_exact",
        "entries": [
            {"obligation_id": "X/probe", "arm_direction": "both_directions"},
            {"obligation_id": "X/probe", "arm_direction": "successor_predicate"},
        ],
    }
    probes.append(run_consumer_probe("consumer_duplicate_entry", "branch_arm_obligations", duplicate_consumer))

    empty_mapping_consumer = {
        "format": function_consumer_format,
        "v": 1,
        "extraction_status": "validated_exact",
        "entries": [
            {"function_ref_id": "FR/probe/0", "member_ids": []},
        ],
    }
    probes.append(run_consumer_probe("consumer_empty_function_mapping", "function_ref_dependency_map", empty_mapping_consumer))

    not_exact_consumer = {
        "format": branch_consumer_format,
        "v": 1,
        "extraction_status": "invalid",
        "entries": [
            {"obligation_id": "X/probe", "arm_direction": "both_directions"},
        ],
    }
    probes.append(run_consumer_probe("consumer_not_validated_exact", "branch_arm_obligations", not_exact_consumer))
    return probes


def algebra_extraction_closure_invariance():
    """Evaluate the frozen inventory with repo extraction artifacts present.

    Extraction rows preserve unresolved states, so artifact presence alone
    must not close any row: every count stays zero and all 5,837 rows remain
    UNBOUND even though all three artifacts validate exact.
    """
    ledger = strict_json(LEDGER_PATH.read_bytes(), "frozen_obligation_ledger")
    vector = {
        "format": ALGEBRA_VECTOR_FORMAT,
        "v": 1,
        "vector_id": "extraction-closure-invariance",
        "candidate": {},
        "inventory": ledger,
        "inventory_sha256": algebra_sha(ledger),
        "test_outcomes": {
            "seed0": {"run_id": "invariance-seed0", "tests": {}},
            "seed25": {"run_id": "invariance-seed25", "tests": {}},
        },
        "bindings": [],
    }
    result = algebra_evaluate_vector(vector)
    closed_counts = {kind: row["closed"] for kind, row in result["counts"].items()}
    return {
        "extraction": result["extraction"],
        "status_counts": result["status_counts"],
        "closed_counts": closed_counts,
        "unchanged": all(count == 0 for count in closed_counts.values()),
    }


def run_c2_extraction_consumer_parity():
    """Offline WI-C-04 extraction-consumer parity report.

    Importable and offline: no PostgreSQL, no network, no lifecycle.  Validates
    the three pinned raw extraction artifacts, pins the normalized consumer
    documents byte-for-byte, runs fail-closed negative probes, and checks that
    artifact presence alone never changes closure counts.
    """
    artifacts, _statuses = algebra_contract_artifacts({})
    artifact_rows = {}
    artifacts_ok = True
    for name in ALGEBRA_EXTRACTION_SPECS:
        artifact = artifacts[name]
        document = artifact["normalized_document"]
        normalized_sha256 = sha256(canonical_bytes(document)) if document is not None else None
        ok = (artifact["status"] == "validated_exact"
              and not artifact["errors"]
              and len(artifact["entries"]) == ALGEBRA_EXTRACTION_ENTRY_COUNTS[name]
              and normalized_sha256 == ALGEBRA_EXTRACTION_NORMALIZED_SHA256[name])
        artifact_rows[name] = {
            "status": artifact["status"],
            "errors": artifact["errors"],
            "entry_count": len(artifact["entries"]),
            "normalized_sha256": normalized_sha256,
            "pinned_sha256": ALGEBRA_EXTRACTION_NORMALIZED_SHA256[name],
            "pin_match": normalized_sha256 == ALGEBRA_EXTRACTION_NORMALIZED_SHA256[name],
            "ok": ok,
        }
        artifacts_ok = artifacts_ok and ok
    probes = algebra_extraction_negative_probes()
    probes_ok = True
    for probe in probes:
        expected = ALGEBRA_EXTRACTION_PROBE_EXPECTED_ERRORS[probe["probe"]]
        probe["expected_error"] = expected
        probe["fail_closed"] = probe["status"] == "invalid" and expected in probe["errors"]
        probes_ok = probes_ok and probe["fail_closed"]
    invariance = algebra_extraction_closure_invariance()
    invariance_ok = (invariance["unchanged"]
                     and invariance["status_counts"] == {"CLOSED": 0, "UNBOUND": LEDGER_ENTRY_TOTAL}
                     and all(status == "validated_exact" for status in invariance["extraction"].values()))
    return {
        "format": "v25-c2-extraction-consumer-parity-report",
        "v": 1,
        "artifacts": artifact_rows,
        "negative_probes": probes,
        "closure_invariance": invariance,
        "result": "pass" if artifacts_ok and probes_ok and invariance_ok else "fail",
    }


# ---------------------------------------------------------------------------
# WI-C-07 pre-freeze potential recipe/handoff catalog and replacement-receipt
# validation machinery.  The catalog is deliberately honest about its current
# incompleteness: WI-E proof inventories, the static lifecycle dependency map,
# the post-dual-run residual map, freeze, and owner catalog approval do not yet
# exist.  It is therefore a conservative schema/fixture catalog, never a final
# residual selection and never evidence that a lifecycle ran.

RECIPE_CATALOG_PATH = ALGEBRA_CONTRACT_DIR / "recipe_row_handoff_map.json"
RECIPE_CATALOG_FORMAT = "v25-c2-recipe-row-handoff-map"
RECEIPT_INPUT_FORMAT = "v25-c2-replacement-l3-validation-input"
LEGACY_ALGEBRA_VECTOR_CATALOG_PIN = "63b8bd59a482879ad0634d60f0a6e4998c84523f0a3b8927d7786f23cafa4cec"
R5_ROW_LABELS_PATH = ROOT / "v25/rust/crates/pump/tests/c2_spine/r5_row_labels.json"


def _recipe_source_input(path, role):
    rel = pathlib.Path(path).relative_to(ROOT).as_posix()
    return {"path": rel, "sha256": sha_file(path), "role": role}


def build_recipe_row_handoff_catalog():
    """Mechanically build the deterministic pre-freeze catalog fixture.

    Every production row below is copied or grouped from exact in-tree machine
    artifacts.  No proof-cell coverage is invented: the missing WI-E/WI-F inputs
    are explicit machine-readable prerequisites and coverage_complete is false.
    """
    sql_scope = load_json(SQL_SCOPE_PATH, "sql_boundary_scope")
    r5_doc = load_json(R5_ROW_LABELS_PATH, "r5_row_labels")
    ledger = load_json(LEDGER_PATH, "obligation_ledger")
    ledger_ids = {row.get("id") for row in ledger.get("entries", []) if isinstance(row, dict)}
    sql_sha = sha_file(SQL_SCOPE_PATH)
    r5_sha = sha_file(R5_ROW_LABELS_PATH)
    ledger_sha = sha_file(LEDGER_PATH)

    pgnum = sql_scope["pgnum_live_reader_readback"]
    rust_pg = sql_scope["rust_pg_lifecycle"]
    if pgnum.get("status") != "not_discharged" or rust_pg.get("status") != "not_discharged":
        raise GateError("recipe_catalog_handoff_status_drift")

    def handoff_rows(section):
        handoff_id = section["handoff_id"]
        rows = [{"row_id": handoff_id, "requirement_ids": ["handoff:" + handoff_id],
                 "machine_source": "handoff_id"}]
        for row_id in section.get("row_ids", []):
            rows.append({"row_id": row_id, "requirement_ids": ["handoff:" + handoff_id],
                         "machine_source": "handoff_scope_row_ids"})
        return rows

    recipes = [
        {"recipe": "pgnum_live_reader_readback", "recipe_class": "handoff",
         "handoff_id": "PGNUM/i_live_reader_readback", "lifecycle_capable": True,
         "selection_status": "potential_unapproved_not_residual_selected",
         "rows": handoff_rows(pgnum),
         "machine_derivation": {"source_path": SQL_SCOPE_PATH.relative_to(ROOT).as_posix(),
                                 "source_sha256": sql_sha,
                                 "rule": "copy exact handoff_id and row_ids from pgnum_live_reader_readback"}},
        {"recipe": "rust_pg_lifecycle", "recipe_class": "handoff",
         "handoff_id": "LANG-LIFECYCLE/rust_pg", "lifecycle_capable": True,
         "selection_status": "potential_unapproved_not_residual_selected",
         "rows": handoff_rows(rust_pg),
         "required_sequence": list(rust_pg.get("required_sequence", [])),
         "machine_derivation": {"source_path": SQL_SCOPE_PATH.relative_to(ROOT).as_posix(),
                                 "source_sha256": sql_sha,
                                 "rule": "copy exact handoff_id and required_sequence from rust_pg_lifecycle"}},
    ]

    r5_rows = r5_doc.get("rows")
    if r5_doc.get("format") != "v25-m1-c2-r5-row-labels" or not isinstance(r5_rows, list) or len(r5_rows) != 14:
        raise GateError("recipe_catalog_r5_labels_shape")
    grouped = {}
    for row in r5_rows:
        row_id = row.get("row_id")
        recipe = row.get("recipe")
        if row_id not in ledger_ids or not algebra_nonempty_string(recipe):
            raise GateError("recipe_catalog_r5_row_not_machine_traceable")
        grouped.setdefault(recipe, []).append(row)
    for recipe in sorted(grouped):
        rows = []
        for source_row in sorted(grouped[recipe], key=lambda item: item["row_id"]):
            row_id = source_row["row_id"]
            rows.append({"row_id": row_id, "requirement_ids": ["ledger:" + row_id],
                         "machine_source": "r5_row_labels_exact_row_id",
                         "variant": source_row.get("variant"),
                         "implementation_status": source_row.get("implementation_status"),
                         "kill_point": source_row.get("kill_point")})
        recipes.append({"recipe": recipe, "recipe_class": "r5_residual_row", "handoff_id": None,
                         "lifecycle_capable": True,
                         "selection_status": "potential_unapproved_not_residual_selected",
                         "rows": rows,
                         "machine_derivation": {"source_path": R5_ROW_LABELS_PATH.relative_to(ROOT).as_posix(),
                                                 "source_sha256": r5_sha,
                                                 "rule": "group the 14 exact r5 row labels by recipe without inventing rows"}})

    algebra_fixture_catalog = {
        "format": "v25-c2-algebra-fixture-recipe-catalog", "v": 1,
        "boundary": "miniature algebra vectors only; these entries are not production recipes and do not claim a lifecycle",
        "entries": [
            {"recipe": "mini-pgnum", "row_id": "PGNUM/i_live_reader_readback",
             "requirement_ids": ["handoff:PGNUM/i_live_reader_readback"]},
            {"recipe": "mini-rustpg", "row_id": "LANG-LIFECYCLE/rust_pg",
             "requirement_ids": ["handoff:LANG-LIFECYCLE/rust_pg"]},
        ],
    }
    catalog = {
        "format": RECIPE_CATALOG_FORMAT,
        "v": 1,
        "catalog_stage": "pre_freeze_conservative_schema_incomplete",
        "coverage_complete": False,
        "approval_status": "unapproved_not_final_residual_selection",
        "digest_semantics": {
            "authorized_recipe_catalog_sha256": "sha256 of the canonical JSON object, not the raw fixture file bytes",
            "canonicalization": "sorted object keys, compact UTF-8 JSON, no trailing newline",
            "reason": "the permit binds the semantic catalog document independent of fixture serialization whitespace",
        },
        "selection_rule": {
            "id": "machine_derived_residual_selection_v1",
            "permit_selection_input": "post_dual_run_residual_lifecycle_requirement_map",
            "permit_may_select_only_machine_derived_residual_requirement_ids": True,
            "unselected_entries_are_lifecycle_obligations": False,
            "unselected_entries_are_not_lifecycle_obligations": True,
            "uncertain_classification_blocks_permit": True,
            "unknown_selected_recipe": "reject",
            "extra_selected_requirement_ids": "reject",
            "proof_violation_is_not_lifecycle_residual": True,
        },
        "requirement_id_forms": [
            "ledger:<obligation_id>",
            "proof:owner_isolation:<cell_id>",
            "proof:external_io:<boundary_id>",
            "handoff:<handoff_id>",
        ],
        "source_inputs": [
            _recipe_source_input(SQL_SCOPE_PATH, "handoff_scope"),
            _recipe_source_input(R5_ROW_LABELS_PATH, "r5_row_labels"),
            _recipe_source_input(LEDGER_PATH, "frozen_ledger_identity"),
            _recipe_source_input(ALGEBRA_CONTRACT_DIR / "branch_arm_obligations.json", "branch_extraction_machine_source"),
            _recipe_source_input(ALGEBRA_CONTRACT_DIR / "function_ref_dependency_map.json", "function_ref_extraction_machine_source"),
            _recipe_source_input(ALGEBRA_CONTRACT_DIR / "independent_predicate_inventory.json", "independent_predicate_extraction_machine_source"),
        ],
        "missing_prerequisites": [
            {"id": "WI-E-01-owner-isolation-proof-inventory",
             "path": "v25/tests/fixtures/c2_proof/owner_isolation_inventory.json", "present": False,
             "blocks": ["coverage_complete", "proof:owner_isolation residual derivation"]},
            {"id": "WI-E-02-external-io-proof-inventory",
             "path": "v25/tests/fixtures/c2_proof/external_io_inventory.json", "present": False,
             "blocks": ["coverage_complete", "proof:external_io residual derivation"]},
            {"id": "WI-F-static-lifecycle-row-classification",
             "path": "v25/tests/fixtures/c2_contract/lifecycle_row_classification.json", "present": False,
             "blocks": ["coverage_complete", "typed lifecycle dependency validation"]},
            {"id": "WI-C-08-post-dual-run-residual-map", "path": None, "present": False,
             "blocks": ["machine-derived residual selection", "detached permit"],
             "reason": "candidate freeze, both raw seed archives, aggregation, and authorized output path do not exist"},
            {"id": "potential-recipe-catalog-approval", "path": None, "present": False,
             "blocks": ["frozen catalog authority"],
             "reason": "the distinct pre-freeze owner approval event has not occurred"},
        ],
        "handoffs": [
            {"handoff_id": "PGNUM/i_live_reader_readback", "requirement_id": "handoff:PGNUM/i_live_reader_readback",
             "command": "M1-SQL", "status": "not_discharged", "row_ids": list(pgnum.get("row_ids", []))},
            {"handoff_id": "LANG-LIFECYCLE/rust_pg", "requirement_id": "handoff:LANG-LIFECYCLE/rust_pg",
             "command": "M1-LANGUAGES", "status": "not_discharged", "row_ids": []},
        ],
        "recipes": recipes,
        "algebra_fixture_catalog": algebra_fixture_catalog,
        "compatibility": {
            "legacy_algebra_vector_catalog_pins": [LEGACY_ALGEBRA_VECTOR_CATALOG_PIN],
            "meaning": "pre-WI-C-07 miniature vectors carry this opaque catalog pin; accepted only in algebra-fixture compatibility mode",
        },
        "generated_by": {
            "generator": "v25/tests/test_c2_contract.py::build_recipe_row_handoff_catalog",
            "deterministic": True,
            "no timestamps": True,
        },
    }
    production_requirements = sorted({req for recipe in recipes for row in recipe["rows"] for req in row["requirement_ids"]})
    catalog["counts"] = {
        "production_recipe_count": len(recipes),
        "production_requirement_count": len(production_requirements),
        "handoff_count": 2,
        "r5_row_count": len(r5_rows),
        "pgnum_scope_row_count": len(pgnum.get("row_ids", [])),
        "algebra_fixture_recipe_count": len(algebra_fixture_catalog["entries"]),
    }
    return catalog


def recipe_catalog_sha256(catalog):
    return algebra_sha(catalog)


def recipe_fixture_catalog_sha256(catalog):
    return algebra_sha(catalog.get("algebra_fixture_catalog"))


def validate_recipe_row_handoff_catalog(catalog):
    """Validate catalog shape and exact machine traceability; return info/errors."""
    errors = []
    info = {"sha256": None, "fixture_sha256": None, "production": {}, "algebra_fixture": {},
            "coverage_complete": False, "legacy_fixture_pins": set()}
    if not isinstance(catalog, dict):
        return info, ["recipe_catalog_not_object"]
    info["sha256"] = recipe_catalog_sha256(catalog)
    info["fixture_sha256"] = recipe_fixture_catalog_sha256(catalog)
    if catalog.get("format") != RECIPE_CATALOG_FORMAT or catalog.get("v") != 1:
        errors.append("recipe_catalog_format")
    if catalog.get("coverage_complete") is not False:
        errors.append("recipe_catalog_coverage_must_remain_incomplete_before_prerequisites")
    if not catalog.get("missing_prerequisites"):
        errors.append("recipe_catalog_missing_prerequisites_absent")
    rule = catalog.get("selection_rule") if isinstance(catalog.get("selection_rule"), dict) else {}
    if (rule.get("permit_may_select_only_machine_derived_residual_requirement_ids") is not True
            or rule.get("unselected_entries_are_lifecycle_obligations") is not False
            or rule.get("unselected_entries_are_not_lifecycle_obligations") is not True
            or rule.get("unknown_selected_recipe") != "reject"):
        errors.append("recipe_catalog_selection_rule")
    handoff_ids = []
    for handoff in catalog.get("handoffs", []) if isinstance(catalog.get("handoffs"), list) else []:
        handoff_id = handoff.get("handoff_id") if isinstance(handoff, dict) else None
        if handoff_id in ALGEBRA_REQUIRED_HANDOFFS:
            handoff_ids.append(handoff_id)
    if sorted(handoff_ids) != sorted(ALGEBRA_REQUIRED_HANDOFFS):
        errors.append("recipe_catalog_handoff_set")
    recipes = catalog.get("recipes")
    if not isinstance(recipes, list) or not recipes:
        errors.append("recipe_catalog_recipes_missing")
        recipes = []
    seen = set()
    for recipe in recipes:
        if not isinstance(recipe, dict) or not algebra_nonempty_string(recipe.get("recipe")) or not isinstance(recipe.get("rows"), list):
            errors.append("recipe_catalog_recipe_invalid")
            continue
        name = recipe["recipe"]
        if name in seen:
            errors.append("recipe_catalog_duplicate_recipe")
        seen.add(name)
        row_map = {}
        for row in recipe["rows"]:
            if not isinstance(row, dict) or not algebra_nonempty_string(row.get("row_id")) or not isinstance(row.get("requirement_ids"), list) or not row["requirement_ids"]:
                errors.append("recipe_catalog_recipe_row_invalid")
                continue
            row_map[row["row_id"]] = list(row["requirement_ids"])
        info["production"][name] = {"entry": recipe, "rows": row_map}
    fixture_entries = catalog.get("algebra_fixture_catalog", {}).get("entries") if isinstance(catalog.get("algebra_fixture_catalog"), dict) else None
    if not isinstance(fixture_entries, list) or len(fixture_entries) != 2:
        errors.append("recipe_catalog_algebra_fixture_invalid")
        fixture_entries = []
    for row in fixture_entries:
        if isinstance(row, dict) and algebra_nonempty_string(row.get("recipe")):
            info["algebra_fixture"][row["recipe"]] = {"rows": {row.get("row_id"): list(row.get("requirement_ids", []))}, "entry": row}
    pins = catalog.get("compatibility", {}).get("legacy_algebra_vector_catalog_pins", []) if isinstance(catalog.get("compatibility"), dict) else []
    info["legacy_fixture_pins"] = set(row for row in pins if algebra_hex64(row))
    info["coverage_complete"] = catalog.get("coverage_complete") is True
    return info, sorted(set(errors))


def load_recipe_row_handoff_catalog(path=None):
    path = pathlib.Path(path) if path is not None else RECIPE_CATALOG_PATH
    catalog = strict_json(path.read_bytes(), "recipe_row_handoff_map")
    info, errors = validate_recipe_row_handoff_catalog(catalog)
    if errors:
        raise GateError("recipe_catalog_invalid:" + ",".join(errors))
    info["document"] = catalog
    info["path"] = path
    return info


def replacement_l3_validate_receipt_strict(receipt, candidate_hash, projection_mode=False,
                                           catalog_info=None, evidence_graph=None,
                                           validation_context="production",
                                           residual_requirement_ids=None,
                                           assume_residual_selection=False,
                                           require_evidence_graph=True):
    """Strict WI-C-07 validator layered on the pinned algebra semantics.

    The base tuple comes from algebra_validate_l3, so legacy GV-X semantics stay
    aligned.  Strict mode then enforces catalog selection, exact handoff shape,
    content-addressed references, and the replacement evidence graph.  It is
    offline machinery only; it never starts PostgreSQL or a lifecycle.
    """
    base_output, hard, projection_valid = algebra_validate_l3({"receipt": receipt}, candidate_hash, projection_mode)
    output = json.loads(canonical_bytes(base_output))
    errors = list(output.get("errors", []))
    hard = list(hard)
    strict_errors = []

    if not isinstance(receipt, dict):
        return output, sorted(set(hard)), False, {"strict_errors": ["replacement_receipt_not_object"]}
    if receipt.get("format") != "v25-c2-replacement-l3-receipt":
        return output, sorted(set(hard)), False, {"strict_errors": strict_errors}

    if catalog_info is None:
        strict_errors.append("recipe_catalog_missing")
        catalog_info = {"production": {}, "algebra_fixture": {}, "coverage_complete": False,
                            "sha256": None, "fixture_sha256": None, "legacy_fixture_pins": set()}
    permit = receipt.get("permit") if isinstance(receipt.get("permit"), dict) else {}
    permit_catalog = permit.get("authorized_recipe_catalog_sha256")
    if validation_context == "algebra_fixture":
        allowed_catalogs = {catalog_info.get("fixture_sha256")} | set(catalog_info.get("legacy_fixture_pins", set()))
        recipes = catalog_info.get("algebra_fixture", {})
    else:
        allowed_catalogs = {catalog_info.get("sha256")}
        recipes = catalog_info.get("production", {})
        if not catalog_info.get("coverage_complete"):
            strict_errors.append("recipe_catalog_coverage_incomplete")
    if permit_catalog not in allowed_catalogs:
        strict_errors.append("replacement_receipt_permit_catalog_mismatch")

    selected_requirements = []
    rows = receipt.get("recipes") if isinstance(receipt.get("recipes"), list) else []
    observation_ids = set(receipt.get("observations", {})) if isinstance(receipt.get("observations"), dict) else set()
    used_observations = set()
    for row in rows:
        if not isinstance(row, dict):
            strict_errors.append("replacement_receipt_recipe_row_invalid")
            continue
        recipe_name = row.get("recipe")
        row_id = row.get("row_id")
        recipe_entry = recipes.get(recipe_name)
        if recipe_entry is None:
            strict_errors.append("replacement_receipt_recipe_unknown")
            continue
        requirement_ids = recipe_entry.get("rows", {}).get(row_id)
        if requirement_ids is None:
            strict_errors.append("replacement_receipt_recipe_row_mismatch")
            continue
        selected_requirements.extend(requirement_ids)
        if row.get("result") != "pass" or row.get("fresh_pid_proof") is not True:
            strict_errors.append("replacement_receipt_recipe_execution_invalid")
        refs = row.get("observation_refs")
        if not isinstance(refs, list) or not refs:
            strict_errors.append("replacement_receipt_observation_ref_missing")
        else:
            for ref in refs:
                if ref not in observation_ids:
                    strict_errors.append("replacement_receipt_observation_ref_unknown")
                else:
                    used_observations.add(ref)
    if len(set(selected_requirements)) != len(selected_requirements):
        strict_errors.append("replacement_receipt_duplicate_requirement_selection")
    if validation_context != "algebra_fixture" and not assume_residual_selection:
        if residual_requirement_ids is None:
            strict_errors.append("residual_requirement_map_missing")
        else:
            residual = set(residual_requirement_ids)
            if any(req not in residual for req in selected_requirements):
                strict_errors.append("replacement_receipt_requirement_not_machine_derived_residual")

    receipt_handoffs = receipt.get("handoffs") if isinstance(receipt.get("handoffs"), list) else []
    handoff_ids = [row.get("handoff_id") if isinstance(row, dict) else None for row in receipt_handoffs]
    if len(handoff_ids) != 2 or len(set(handoff_ids)) != 2 or set(handoff_ids) != set(ALGEBRA_REQUIRED_HANDOFFS):
        strict_errors.append("replacement_receipt_handoff_set_not_exact")
    for handoff in receipt_handoffs:
        if not isinstance(handoff, dict):
            continue
        refs = handoff.get("evidence_refs")
        if not isinstance(refs, list) or not refs:
            strict_errors.append("replacement_receipt_handoff_evidence_ref_missing")
        else:
            for ref in refs:
                if ref not in observation_ids:
                    strict_errors.append("replacement_receipt_handoff_observation_ref_unknown")
                else:
                    used_observations.add(ref)
        if handoff.get("closure_rows") != [handoff.get("handoff_id")]:
            strict_errors.append("replacement_receipt_handoff_closure_row_mismatch")
        if not algebra_hex64(handoff.get("validator_digest")):
            strict_errors.append("replacement_receipt_handoff_validator_digest_invalid")
    if used_observations != observation_ids:
        strict_errors.append("replacement_receipt_observation_unreferenced")

    observations = receipt.get("observations") if isinstance(receipt.get("observations"), dict) else {}
    archive_shas = set()
    archive_refs = receipt.get("archive_refs") if isinstance(receipt.get("archive_refs"), list) else []
    for ref in archive_refs:
        if not isinstance(ref, dict) or not algebra_hex64(ref.get("sha256")) or not algebra_nonempty_string(ref.get("path")):
            strict_errors.append("replacement_receipt_archive_ref_invalid")
            continue
        archive_shas.add(ref["sha256"])
        matches = [obs_id for obs_id, obs in observations.items() if isinstance(obs, dict) and obs.get("sha256") == ref["sha256"]]
        if len(matches) != 1 or not ref["path"].endswith(matches[0] if matches else "\0"):
            strict_errors.append("replacement_receipt_archive_digest_mismatch")
    if archive_shas != {obs.get("sha256") for obs in observations.values() if isinstance(obs, dict)}:
        strict_errors.append("replacement_receipt_archive_observation_set_mismatch")

    postmaster = receipt.get("postmaster") if isinstance(receipt.get("postmaster"), dict) else {}
    if (not algebra_nonempty_string(postmaster.get("lifecycle_identity"))
            or not isinstance(postmaster.get("server_version_num"), int)
            or not 180000 <= postmaster.get("server_version_num", 0) < 190000):
        strict_errors.append("replacement_receipt_pg18_lifecycle_identity_invalid")
    network = receipt.get("network") if isinstance(receipt.get("network"), dict) else {}
    environment = receipt.get("environment") if isinstance(receipt.get("environment"), dict) else {}
    result = receipt.get("result") if isinstance(receipt.get("result"), dict) else {}
    if network.get("witnessed") is not True or environment.get("witnessed") is not True or environment.get("secret_values") != "redacted":
        strict_errors.append("replacement_receipt_witness_invalid")
    if result.get("outcome") != "pass":
        strict_errors.append("replacement_receipt_result_not_pass")

    if evidence_graph is not None:
        strict_errors.extend(replacement_l3_validate_evidence_graph(evidence_graph, receipt, candidate_hash))
    elif require_evidence_graph:
        strict_errors.append("evidence_graph_missing")

    strict_errors = sorted(set(strict_errors))
    if strict_errors:
        output["receipt_valid"] = False
        for handoff in output.get("handoffs", {}):
            output["handoffs"][handoff] = "open"
        projection_valid = False
        output["errors"] = sorted(set(output.get("errors", [])) | set(strict_errors))
        hard.extend(strict_errors)
    return output, sorted(set(hard)), projection_valid, {"strict_errors": strict_errors,
                                                            "selected_requirement_ids": sorted(set(selected_requirements))}


def _graph_role(node):
    kind = node.get("kind") if isinstance(node, dict) else None
    seed = node.get("seed") if isinstance(node, dict) else None
    if kind == "frozen_candidate_manifest":
        return "manifest"
    if kind == "raw_seed_archive":
        if seed == 0:
            return "raw0"
        if seed == 25:
            return "raw25"
        return "<invalid>"
    if kind in ("raw_seed0_archive", "seed0_raw_archive") or seed == 0:
        return "raw0"
    if kind in ("raw_seed25_archive", "seed25_raw_archive") or seed == 25:
        return "raw25"
    if kind in ("aggregate_closure_residual_map", "post_dual_run_aggregate_closure", "post_dual_run_aggregate"):
        return "aggregate"
    if kind == "detached_permit":
        return "permit"
    if kind in ("l3_run_and_archive", "lifecycle_archive"):
        return "lifecycle"
    if kind == "replacement_receipt":
        return "receipt"
    if kind == "postrun_runtime_bindings":
        return "postrun"
    if kind == "canonical_closure_output":
        return "closure"
    return kind if isinstance(kind, str) else "<invalid>"


def replacement_l3_validate_evidence_graph(graph, receipt, candidate_hash):
    """Validate the strict replacement chain without weakening legacy GV-G semantics."""
    errors = []
    base, base_hard = algebra_validate_graph(graph)
    errors.extend(base_hard)
    if not base.get("valid"):
        return sorted(set(errors))
    nodes = graph.get("nodes", [])
    edges = {(edge.get("from"), edge.get("to")) for edge in graph.get("edges", []) if isinstance(edge, dict)}
    by_id = {node["id"]: node for node in nodes}
    roles = {}
    digests = set()
    for node in nodes:
        role = _graph_role(node)
        roles.setdefault(role, []).append(node)
        digest = node.get("digest")
        if not algebra_hex64(digest):
            errors.append("evidence_graph_digest_invalid")
        else:
            digests.add(digest)
        for ref in node.get("inputs", []) if isinstance(node.get("inputs"), list) else []:
            if ref not in digests and not algebra_hex64(ref):
                errors.append("evidence_graph_unknown_hash")
    expected_counts = {"manifest": 1, "raw0": 1, "raw25": 1, "aggregate": 1, "permit": 1,
                        "lifecycle": 1, "receipt": 1, "postrun": 1, "closure": 1}
    for role, count in expected_counts.items():
        if len(roles.get(role, [])) != count:
            errors.append("evidence_graph_required_node_missing")
    if errors:
        return sorted(set(errors))

    def one(role):
        return roles[role][0]

    def has_edge(source_role, target_role):
        return (one(source_role)["id"], one(target_role)["id"]) in edges

    for source, targets in (
        ("manifest", ("raw0", "raw25")),
        ("raw0", ("aggregate",)),
        ("raw25", ("aggregate",)),
        ("aggregate", ("permit",)),
        ("permit", ("lifecycle",)),
        ("lifecycle", ("receipt", "postrun")),
        ("receipt", ("closure",)),
        ("postrun", ("closure",)),
    ):
        for target in targets:
            if not has_edge(source, target):
                errors.append("evidence_graph_required_chain_missing")
    if one("manifest").get("digest") != candidate_hash:
        errors.append("evidence_graph_candidate_mismatch")
    permit_digest = receipt.get("permit", {}).get("permit_digest") if isinstance(receipt.get("permit"), dict) else None
    if one("permit").get("digest") != permit_digest:
        errors.append("stale_permit")
    receipt_digest = algebra_sha(receipt)
    if one("receipt").get("digest") != receipt_digest:
        errors.append("evidence_graph_receipt_digest_mismatch")
    seed_digests = one("aggregate").get("seed_archive_digests")
    aggregate_inputs = set(one("aggregate").get("inputs", [])) if isinstance(one("aggregate").get("inputs"), list) else set()
    seed_bound_by_object = (isinstance(seed_digests, dict)
                            and seed_digests.get("0") == one("raw0").get("digest")
                            and seed_digests.get("25") == one("raw25").get("digest"))
    seed_bound_by_inputs = {one("raw0").get("digest"), one("raw25").get("digest")} <= aggregate_inputs
    if not seed_bound_by_object and not seed_bound_by_inputs:
        errors.append("changed_archive_digest")
    observation_digests = set()
    observations = receipt.get("observations") if isinstance(receipt.get("observations"), dict) else {}
    for obs in observations.values():
        if isinstance(obs, dict) and algebra_hex64(obs.get("sha256")):
            observation_digests.add(obs["sha256"])
    lifecycle_digests = one("lifecycle").get("observation_digests")
    lifecycle_inputs = set(one("lifecycle").get("inputs", [])) if isinstance(one("lifecycle").get("inputs"), list) else set()
    observations_bound = ((isinstance(lifecycle_digests, list) and set(lifecycle_digests) == observation_digests)
                          or observation_digests <= lifecycle_inputs)
    if not observations_bound:
        errors.append("evidence_graph_observation_binding_mismatch")
    closure_inputs = one("closure").get("input_digests")
    closure_input_set = set(closure_inputs) if isinstance(closure_inputs, list) else set()
    closure_inputs_alias = set(one("closure").get("inputs", [])) if isinstance(one("closure").get("inputs"), list) else set()
    closure_bound = ((one("receipt").get("digest") in closure_input_set and one("postrun").get("digest") in closure_input_set)
                     or (one("receipt").get("digest") in closure_inputs_alias and one("postrun").get("digest") in closure_inputs_alias))
    if not closure_bound:
        errors.append("evidence_graph_final_closure_binding_missing")
    known_content_hashes = digests | observation_digests
    for node in nodes:
        for ref in node.get("inputs", []) if isinstance(node.get("inputs"), list) else []:
            if ref not in known_content_hashes:
                errors.append("evidence_graph_unknown_hash")
    return sorted(set(errors))


def load_replacement_l3_input(path, sentinel):
    """Load a bare receipt or strict validation envelope; reject prose/signoff inputs."""
    path = pathlib.Path(path)
    if not path.is_file():
        raise Unverified("replacement_l3_receipt_missing:" + str(path))
    raw = path.read_bytes()
    scan_bytes(raw, sentinel)
    doc = strict_json(raw, "replacement_l3_input")

    def no_prose(value, needle="$"):
        if isinstance(value, dict):
            for key, child in value.items():
                lowered = str(key).lower()
                if lowered in ("owner_signoff", "signoff_input", "prose", "prose_input", "free_text_acceptance"):
                    raise GateError("replacement_l3_signoff_or_prose_input")
                no_prose(child, needle + "." + str(key))
        elif isinstance(value, list):
            for index, child in enumerate(value):
                no_prose(child, needle + "[" + str(index) + "]")
    no_prose(doc)
    if isinstance(doc, dict) and doc.get("format") == "v25-c2-replacement-l3-receipt":
        return {"receipt": doc, "evidence_graph": None, "residual_requirement_ids": None, "input_format": "bare_receipt"}
    if isinstance(doc, dict) and doc.get("format") == RECEIPT_INPUT_FORMAT and doc.get("v") == 1:
        if set(doc) - {"format", "v", "receipt", "evidence_graph", "residual_requirement_ids"}:
            raise GateError("replacement_l3_input_fields")
        ids = doc.get("residual_requirement_ids")
        if ids is not None:
            ids = string_id_list(ids, "replacement_l3_residual_requirement_ids")
        return {"receipt": doc.get("receipt"), "evidence_graph": doc.get("evidence_graph"),
                "residual_requirement_ids": ids, "input_format": "validation_envelope"}
    raise GateError("replacement_l3_input_format")


def algebra_phase(evidence):
    """Public offline algebra/extraction phase: no PostgreSQL, no lifecycle, no candidate freeze."""
    started = time.monotonic()
    sentinel = sentinel_for(evidence, "algebra")
    algebra = run_c2_algebra_vector_parity()
    extraction = run_c2_extraction_consumer_parity()
    catalog_doc = strict_json(RECIPE_CATALOG_PATH.read_bytes(), "recipe_row_handoff_map")
    catalog_info, catalog_errors = validate_recipe_row_handoff_catalog(catalog_doc)
    deterministic_catalog = catalog_doc == build_recipe_row_handoff_catalog() and not catalog_errors
    catalog_meta = write_json(evidence / "recipe-row-handoff-map-validation.json", {
        "format": "v25-c2-recipe-row-handoff-map-validation",
        "v": 1,
        "result": "pass" if deterministic_catalog else "fail",
        "coverage_complete": catalog_info.get("coverage_complete"),
        "deterministic_fixture_match": catalog_doc == build_recipe_row_handoff_catalog(),
        "errors": catalog_errors,
        "counts": catalog_doc.get("counts"),
    }, sentinel=sentinel)
    algebra_meta = write_json(evidence / "algebra-vector-parity.json", algebra, sentinel=sentinel)
    extraction_meta = write_json(evidence / "extraction-consumer-parity.json", extraction, sentinel=sentinel)
    result = "pass" if algebra.get("result") == "pass" and extraction.get("result") == "pass" and deterministic_catalog else "fail"
    modes = validate_evidence_modes(evidence)
    scan = scan_evidence(evidence, sentinel)
    return {"format": "v25-c2-algebra-receipt", "v": 1, "stage": "C2", "phase": "algebra",
            "outcome": result, "acceptance": False, "c2_acceptance": False, "development": True,
            "seconds": time.monotonic() - started,
            "algebra_vector_parity": {"result": algebra.get("result"), "vector_count": algebra.get("vector_count"),
                                      "failure_count": len(algebra.get("failures", [])), "receipt_file": algebra_meta},
            "extraction_consumer_parity": {"result": extraction.get("result"), "receipt_file": extraction_meta},
            "recipe_row_handoff_catalog": {"result": "pass" if deterministic_catalog else "fail",
                                            "coverage_complete": catalog_info.get("coverage_complete"),
                                            "approval_status": catalog_doc.get("approval_status"),
                                            "receipt_file": catalog_meta},
            "evidence_modes": modes, "secret_scan": scan,
            "backend": {"postgresql": "not_started", "lifecycle": "not_executed", "network": "denied_by_guard"},
            "not_claimed": ["M1 complete", "M1-SQL full gate", "M1-LANGUAGES full family", "C2 acceptance", "C3", "C4", "C5", "G"]}


def parse_args(argv):
    parser = argparse.ArgumentParser(description="v25 M1 C2 contract gate")
    parser.add_argument("--phase", choices=("prepare", "replay", "controls", "l2", "algebra"))
    parser.add_argument("--evidence-dir")
    parser.add_argument("--build-record")
    parser.add_argument("--seed", type=int, choices=SEEDS, default=None)
    parser.add_argument("--seeds")
    parser.add_argument("--replacement-l3-receipt")
    parser.add_argument("--assume-l3-receipt")
    return parser.parse_args(argv)


def write_failure(evidence, phase, outcome, exc):
    try:
        failure = {"format": "v25-c2-failure", "v": 1, "phase": phase, "outcome": outcome,
                   "acceptance": False, "c2_acceptance": False,
                   "error_type": type(exc).__name__,
                   "error": str(exc)[:800] if not isinstance(exc, SecretDetected) else "sentinel_detected"}
        scan_text(failure["error"], sentinel_for(evidence, phase))
        private_write(evidence / "failure.json", canonical_line(failure))
    except Exception:
        pass


def ensure_guarded_public(argv):
    token = str(os.getpid())
    if os.environ.get("PG_AGENT_C2_GUARD_TOKEN") == token:
        return
    env = dict(os.environ)
    env["PG_AGENT_C2_GUARD_TOKEN"] = token
    executable = pathlib.Path(__file__).resolve()
    command = ["/usr/bin/sandbox-exec", "-f", str(GUARD_PATH), sys.executable, str(executable), *argv]
    os.execvpe(command[0], command, env)


def main(argv=None):
    if argv is None:
        argv = sys.argv[1:]
    args = parse_args(argv)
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
    if args.replacement_l3_receipt and args.assume_l3_receipt:
        print(json.dumps({"outcome": "unverified", "reason": "replacement_and_assume_mutually_exclusive"}), file=sys.stderr)
        return 2
    if (args.replacement_l3_receipt or args.assume_l3_receipt) and args.phase != "l2":
        print(json.dumps({"outcome": "unverified", "reason": "replacement_receipt_only_l2"}), file=sys.stderr)
        return 2
    if args.phase == "algebra" and (args.seed is not None or args.seeds is not None or args.build_record is not None):
        print(json.dumps({"outcome": "unverified", "reason": "algebra_phase_inputs_forbidden"}), file=sys.stderr)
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
            record = {"format": "v25-c2-replay-receipt", "v": 1, "stage": "C2", "phase": "replay",
                      "outcome": "pass" if result["final_complete"] else "incomplete",
                      "acceptance": False, "c2_acceptance": False, "development": True,
                      "duration_s": time.monotonic() - started, "seed": args.seed,
                      "result": result["result"], "normalized_digest": result["normalized_digest"],
                      "evidence_bytes": result["evidence_bytes"], "command": result["command"],
                      "scenario_rows_discharged": False, "scenario_target_binding": "unbound:test_pump.py",
                      "resource_real_backend": "not_in_m1_c2", "evidence_modes": modes, "secret_scan": scan,
                      "not_claimed": ["M1 complete", "M1-SQL full gate", "M1-LANGUAGES full family", "C3", "C4", "C5", "G"]}
            receipt_name = "receipt.json"
        elif args.phase == "controls":
            record = controls_phase(evidence, load_build_record(args.build_record))
            receipt_name = "receipt.json"
        elif args.phase == "algebra":
            record = algebra_phase(evidence)
            receipt_name = "receipt.json"
        else:
            record = l2_phase(evidence, replacement_l3_receipt=args.replacement_l3_receipt,
                              assume_l3_receipt=args.assume_l3_receipt)
            receipt_name = "c2_receipt.json"
        receipt_path = evidence / receipt_name
        meta = write_receipt(receipt_path, record, sentinel)
        outcome = record.get("outcome", "pass")
        print(json.dumps({"outcome": outcome, "phase": args.phase, "acceptance": record["acceptance"],
                          "c2_acceptance": record.get("c2_acceptance", False),
                          "receipt": str(receipt_path), "receipt_sha256": meta["sha256"],
                          "seconds": time.monotonic() - started}, sort_keys=True))
        if outcome == "pass":
            return 0
        if outcome in ("incomplete", "not_run"):
            return 2
        return 1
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
