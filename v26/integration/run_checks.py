#!/usr/bin/env python3
"""Authoritative offline coordinator for the v26 integration observation spike.

This file is intentionally Python-standard-library-only.  It has no narrow,
layer, gate passthrough, or argument-bearing authoritative mode: the accepted
invocation is exactly ``python v26/integration/run_checks.py`` from the repo
root (normally through the plan's uv command).
"""

from __future__ import annotations

import copy
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

SCHEMA_VERSION = "v26-integration-gate-evidence-v1"
AUTHORIZATION_BOUNDARY = "offline_adapter_spike_only_not_production"
RESULT_TOKEN = "pass_offline_observation_spike_only_not_production"
HARNESS_CONFIG_SCHEMA = "v26-integration-harness-config-v1"
BATCH_RESPONSE_SCHEMA = "v26-integration-batch-response-v1"
UPSTREAM_OPEN_GAPS = [
    "W6-MISS-02",
    "W6-MISS-03",
    "W6-MISS-04",
    "W6-MISS-05",
    "W6-MISS-06",
    "W6-MISS-07",
    "W6-MISS-08",
    "W6-MISS-09",
]
INTEGRATION_OPEN_GAPS = [
    "V26-INT-MISS-01",
    "V26-INT-MISS-02",
    "V26-INT-MISS-03",
    "V26-INT-MISS-04",
    "V26-INT-MISS-05",
]
INVESTIGATION_PATH = "docs/investigations/v26-integration-seams-2026-12-07.md"
INVESTIGATION_SHA256 = "1c907e85deb5580a8e3fd8c5bcec57333c9c3fe75a9e052efe2f0eba7f83b3f1"
W6_BASELINE_COMMIT = "4d42297f9bf4d08de0f695554635291e278a38bf"
W6_BASELINE_RUN = "w6-20261206T183938Z-20241x904000"
FRESHNESS_INITIAL_OUTPUT_HEX = "4652533100000000577ec151010100006d"
NEGATIVE_CONTROL_LABEL = "negative_control_not_execution_authorization"
P18_EMPTY_OUTPUT_ZERO_CAP_TEST = "post_call_empty_output_zero_cap_retains_ok_without_suppression_or_receipt"
SYNTHETIC_SECRET = "V26_SYNTHETIC_SECRET_MARKER_9f37"

ROOT = Path(__file__).resolve().parents[2]
INTEGRATION = Path("v26/integration")
MATRIX_PATH = INTEGRATION / "vectors/matrix.json"
REGISTRY_PATH = INTEGRATION / "fixtures/registry.json"
HOST_MANIFEST = INTEGRATION / "host/Cargo.toml"
BUILD_ROOT = INTEGRATION / ".build"
LIFECYCLE_ORDER = [
    "expected_abi_bound",
    "identity_verified",
    "component_parsed",
    "core_abi_inspected",
    "fresh_precompile_completed",
    "fresh_cwasm_digest_matched",
    "supplied_cwasm_digest_matched",
    "deserialize_performed",
    "surface_validated",
    "descriptor_checked",
    "store_created",
    "instance_created",
    "step_export_bound",
    "guest_call_attempted",
]
LIFECYCLE_INDEX = {name: index for index, name in enumerate(LIFECYCLE_ORDER)}
PRE_DESERIALIZATION_STAGES = {
    "request_admission",
    "registry_resolve",
    "descriptor_read",
    "expected_abi_read",
    "expected_abi_binding",
    "component_read",
    "compile_time_admission",
    "identity_verify",
    "component_byte_parse",
    "core_abi_inspect",
}


class GateError(Exception):
    pass


class SecretScanError(GateError):
    pass


class EvidenceWriteError(GateError):
    def __init__(self, step: str, target: str, detail: str):
        super().__init__(f"evidence write failure at {step}/{target}: {detail}")
        self.step = step
        self.target = target
        self.detail = detail


def repo_path(rel: str | Path) -> Path:
    return ROOT / Path(rel)


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> tuple[str, int]:
    h = hashlib.sha256()
    total = 0
    with path.open("rb") as handle:
        while True:
            chunk = handle.read(1024 * 1024)
            if not chunk:
                break
            total += len(chunk)
            h.update(chunk)
    return h.hexdigest(), total


def canonical_json_bytes(value: Any) -> bytes:
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False) + "\n").encode("utf-8")


def canonical_json_sha256(value: Any) -> str:
    return sha256_bytes(canonical_json_bytes(value))


def text_sha256(text: str) -> str:
    return sha256_bytes(text.encode("utf-8"))


def provenance_record(
    before_state: str,
    before_path: str | None,
    before_sha256: str | None,
    after_state: str,
    after_path: str | None,
    after_sha256: str | None,
) -> dict[str, Any]:
    if not before_state or not after_state:
        raise GateError("provenance states must be nonempty")
    for label, value in (("before_sha256", before_sha256), ("after_sha256", after_sha256)):
        if value is not None and re.fullmatch(r"[0-9a-f]{64}", value) is None:
            raise GateError(f"provenance {label} is not lowercase hex sha256")
    return {
        "before_state": before_state,
        "before_path": before_path,
        "before_sha256": before_sha256,
        "after_state": after_state,
        "after_path": after_path,
        "after_sha256": after_sha256,
    }


def base_file_or_absent_state(entry: dict[str, Any], field: str) -> tuple[str, str | None, str | None]:
    rel = entry.get(field)
    if rel is None:
        return "absent", None, None
    if not isinstance(rel, str) or not rel:
        raise GateError(f"base fixture field {field} is not a nonempty path or null")
    digest, _length = sha256_file(repo_path(rel))
    return "file_bytes", rel, digest


def file_substitution_provenance(entry: dict[str, Any], field: str, after_path: str, after_sha256: str) -> dict[str, Any]:
    before_state, before_path, before_sha256 = base_file_or_absent_state(entry, field)
    return provenance_record(before_state, before_path, before_sha256, "file_bytes", after_path, after_sha256)


def absent_override_provenance(entry: dict[str, Any], field: str) -> dict[str, Any]:
    before_state, before_path, before_sha256 = base_file_or_absent_state(entry, field)
    return provenance_record(before_state, before_path, before_sha256, "absent", None, None)


def missing_file_override_provenance(entry: dict[str, Any], field: str, after_path: str) -> dict[str, Any]:
    before_state, before_path, before_sha256 = base_file_or_absent_state(entry, field)
    return provenance_record(before_state, before_path, before_sha256, "missing_file", after_path, None)


def canonical_json_provenance(before_value: Any, after_value: Any) -> dict[str, Any]:
    return provenance_record(
        "canonical_json",
        None,
        canonical_json_sha256(before_value),
        "canonical_json",
        None,
        canonical_json_sha256(after_value),
    )


def registry_mutation_provenance(entry: dict[str, Any], mutation: dict[str, Any]) -> dict[str, Any]:
    kind = mutation.get("kind")
    if kind == "duplicate_digest":
        digest_text = entry.get("artifact_digest")
        if not isinstance(digest_text, str) or re.fullmatch(r"[0-9a-f]{64}", digest_text) is None:
            raise GateError("duplicate digest provenance base artifact digest is invalid")
        digest_hash = text_sha256(digest_text)
        return provenance_record("text", None, digest_hash, "duplicate_digest", None, digest_hash)

    field = mutation.get("field") or "component_path"
    before_state, before_path, before_sha256 = base_file_or_absent_state(entry, field)
    path_text = mutation.get("path")
    if not isinstance(path_text, str) or not path_text:
        raise GateError("registry mutation provenance path text is missing")
    if kind in {"absolute_path", "parent_escape"}:
        return provenance_record(before_state, before_path, before_sha256, "path_text", path_text, text_sha256(path_text))
    if kind == "symlink_escape":
        target_rel = entry.get(field)
        if not isinstance(target_rel, str) or not target_rel:
            raise GateError("symlink escape provenance target field is not a file path")
        target_sha256, _target_length = sha256_file(repo_path(target_rel))
        return provenance_record(before_state, before_path, before_sha256, "symlink_target_file_bytes", path_text, target_sha256)
    raise GateError(f"unknown registry mutation provenance kind {kind}")


def faults_provenance(faults: dict[str, Any]) -> dict[str, Any]:
    return {
        name: provenance_record(
            "absent",
            None,
            None,
            "canonical_json",
            None,
            canonical_json_sha256({name: value}),
        )
        for name, value in faults.items()
    }


def validate_provenance(provenance: dict[str, Any], overrides: dict[str, Any] | None, faults: dict[str, Any] | None) -> None:
    if set(provenance) != {"overrides", "faults"}:
        raise GateError("provenance must contain exactly overrides and faults")
    if set(provenance["overrides"]) != set(overrides or {}):
        raise GateError("override provenance keys do not match emitted override keys")
    if set(provenance["faults"]) != set(faults or {}):
        raise GateError("fault provenance keys do not match emitted fault keys")
    for section in ("overrides", "faults"):
        for name, record in provenance[section].items():
            if set(record) != {"before_state", "before_path", "before_sha256", "after_state", "after_path", "after_sha256"}:
                raise GateError(f"provenance record {section}.{name} is not closed six-field form")


def load_json_bytes(data: bytes, context: str) -> Any:
    def pairs_hook(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        out: dict[str, Any] = {}
        for key, value in pairs:
            if key in out:
                raise GateError(f"{context}: duplicate object member {key}")
            out[key] = value
        return out

    try:
        return json.loads(data.decode("utf-8"), object_pairs_hook=pairs_hook)
    except UnicodeDecodeError as error:
        raise GateError(f"{context}: invalid UTF-8: {error}") from error
    except json.JSONDecodeError as error:
        raise GateError(f"{context}: malformed JSON: {error}") from error


def load_json_file(path: Path, context: str) -> Any:
    return load_json_bytes(path.read_bytes(), context)


SECRET_PATTERNS = [
    re.compile(rb"sk-[A-Za-z0-9_-]{16,}"),
    re.compile(rb"Bearer\s+[A-Za-z0-9._~+/=-]{12,}", re.IGNORECASE),
    re.compile(rb"Authorization\s*:\s*[^\s,\"']{8,}", re.IGNORECASE),
    re.compile(rb"postgres(?:ql)?://[^\s\"']+", re.IGNORECASE),
    re.compile(rb"PG(?:PASSWORD|HOST|USER|DATABASE|SERVICE)\s*=", re.IGNORECASE),
    re.compile(rb"(?:api[_-]?key|secret[_-]?key|access[_-]?token)\s*[:=]\s*[A-Za-z0-9._~+/=-]{12,}", re.IGNORECASE),
    re.compile(SYNTHETIC_SECRET.encode("ascii"), re.IGNORECASE),
]


def secret_scan_bytes(data: bytes, context: str) -> None:
    for pattern in SECRET_PATTERNS:
        match = pattern.search(data)
        if match:
            raise SecretScanError(f"secret-like byte pattern rejected in memory before write: {context}")


def safe_relative(rel: str | Path) -> Path:
    path = Path(rel)
    if path.is_absolute() or not str(rel):
        raise ValueError("path must be nonempty and relative")
    parts = path.parts
    if any(part in ("", ".", "..") for part in parts):
        raise ValueError("path must not contain empty/current/parent components")
    return path


def ensure_directory(path: Path) -> None:
    if path.exists():
        if not path.is_dir() or path.is_symlink():
            raise EvidenceWriteError("directory", str(path), "existing path is not a non-symlink directory")
        return
    ensure_directory(path.parent)
    try:
        path.mkdir(mode=0o700)
    except FileExistsError:
        pass
    try:
        os.chmod(path, 0o700, follow_symlinks=False)
    except NotImplementedError:
        os.chmod(path, 0o700)


def reject_symlink_components(path: Path) -> None:
    cursor = path.parent
    missing: list[Path] = []
    while not cursor.exists():
        missing.append(cursor)
        if cursor.parent == cursor:
            break
        cursor = cursor.parent
    probe = cursor
    relative_parts: list[Path] = []
    while probe != path and probe != probe.parent:
        relative_parts.append(probe)
        probe = probe.parent
    # The portable and sufficient check for this controlled writer is lstat on
    # every already-created component beneath the chosen root.  Components that
    # do not yet exist are created by ensure_directory as real directories.
    probe = path.parent
    chain: list[Path] = []
    while probe != probe.parent:
        chain.append(probe)
        probe = probe.parent
    for component in chain:
        if component.exists() or component.is_symlink():
            if component.is_symlink():
                raise EvidenceWriteError("path-validation", str(path), f"symlink parent component {component}")


class RunWriter:
    """Single-writer O_EXCL evidence writer used by both the gate and tests."""

    def __init__(self, evidence_root: Path, handoff_dir: Path | None = None, injected_faults: set[str] | None = None):
        self.evidence_root = evidence_root
        self.handoff_dir = handoff_dir
        self.injected_faults = set(injected_faults or ())
        self.observations_fd: int | None = None
        self.written: dict[str, dict[str, Any]] = {}
        self.manifest_extras: dict[str, dict[str, Any]] = {}
        self.closed = False
        if self.evidence_root.exists() or self.evidence_root.is_symlink():
            raise EvidenceWriteError("root", str(evidence_root), "evidence root already exists")
        ensure_directory(self.evidence_root.parent)
        try:
            self.evidence_root.mkdir(mode=0o700)
        except FileExistsError as error:
            raise EvidenceWriteError("root", str(evidence_root), "evidence root already exists") from error
        os.chmod(self.evidence_root, 0o700, follow_symlinks=False)
        if handoff_dir is not None:
            ensure_directory(handoff_dir)

    def _maybe_fault(self, step: str) -> None:
        if step in self.injected_faults:
            raise EvidenceWriteError(step, step, "injected writer self-test fault")

    def _target(self, rel: str | Path) -> Path:
        relative = safe_relative(rel)
        # Harness-visible fixture paths are repository-relative
        # (v26/integration/evidence/<run-id>/fixtures/...).  Writer-visible
        # evidence paths are relative to the evidence root.  Accept the former
        # only when it names this writer's exact evidence root, then strip that
        # prefix; never allow it to escape to another run or directory.
        try:
            evidence_repo_rel = self.evidence_root.relative_to(ROOT)
        except ValueError:
            evidence_repo_rel = None
        if evidence_repo_rel is not None:
            prefix = evidence_repo_rel.parts
            if relative.parts[: len(prefix)] == prefix:
                remainder = relative.parts[len(prefix) :]
                if not remainder:
                    raise EvidenceWriteError("path-validation", str(rel), "path names the evidence root itself")
                relative = Path(*remainder)
        target = self.evidence_root / relative
        try:
            target.relative_to(self.evidence_root)
        except ValueError as error:
            raise EvidenceWriteError("path-validation", str(rel), "path escapes evidence root") from error
        reject_symlink_components(target)
        ensure_directory(target.parent)
        return target

    def write_bytes(self, rel: str | Path, data: bytes, step: str) -> dict[str, Any]:
        self._maybe_fault(step)
        target = self._target(rel)
        secret_scan_bytes(data, str(target))
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
        if hasattr(os, "O_NOFOLLOW"):
            flags |= os.O_NOFOLLOW
        try:
            fd = os.open(target, flags, 0o600)
        except OSError as error:
            raise EvidenceWriteError(step, str(target), str(error)) from error
        try:
            os.fchmod(fd, 0o600)
            view = memoryview(data)
            while view:
                count = os.write(fd, view)
                view = view[count:]
            os.fsync(fd)
        except OSError as error:
            raise EvidenceWriteError(step, str(target), str(error)) from error
        finally:
            os.close(fd)
        record = {"path": str(target.relative_to(ROOT)) if target.is_relative_to(ROOT) else str(target), "sha256": sha256_bytes(data), "length_bytes": len(data), "step": step}
        self.written[str(rel)] = record
        return record

    def write_json(self, rel: str | Path, value: Any, step: str) -> dict[str, Any]:
        return self.write_bytes(rel, canonical_json_bytes(value), step)

    def record_symlink_manifest(self, rel: str | Path, link_target: str, target_sha256: str, target_length_bytes: int, step: str) -> dict[str, Any]:
        key = str(rel)
        target = self._target(rel)
        if key in self.written or key in self.manifest_extras:
            raise EvidenceWriteError(step, key, "manifest record path already exists")
        if not target.is_symlink():
            raise EvidenceWriteError(step, key, "path is not a symlink")
        if os.readlink(target) != link_target:
            raise EvidenceWriteError(step, key, "symlink target mismatch")
        if re.fullmatch(r"[0-9a-f]{64}", target_sha256) is None or type(target_length_bytes) is not int or target_length_bytes < 0:
            raise EvidenceWriteError(step, key, "symlink target hash/length is invalid")
        record = {
            "path": str(target.relative_to(ROOT)) if target.is_relative_to(ROOT) else str(target),
            "file_type": "symlink",
            "link_target": link_target,
            "target_sha256": target_sha256,
            "target_length_bytes": target_length_bytes,
            "step": step,
        }
        self.manifest_extras[key] = record
        return record

    def open_observations(self) -> None:
        self._maybe_fault("observation")
        target = self._target("observations.jsonl")
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_APPEND
        if hasattr(os, "O_NOFOLLOW"):
            flags |= os.O_NOFOLLOW
        try:
            self.observations_fd = os.open(target, flags, 0o600)
            os.fchmod(self.observations_fd, 0o600)
        except OSError as error:
            raise EvidenceWriteError("observation", str(target), str(error)) from error
        self.written["observations.jsonl"] = {"path": str(target), "sha256": None, "length_bytes": 0, "step": "observation"}

    def append_observation(self, value: Any) -> None:
        self._maybe_fault("observation")
        if self.observations_fd is None:
            raise EvidenceWriteError("observation", "observations.jsonl", "observation stream is not open")
        data = canonical_json_bytes(value)
        secret_scan_bytes(data, "observations.jsonl record")
        try:
            view = memoryview(data)
            while view:
                count = os.write(self.observations_fd, view)
                view = view[count:]
        except OSError as error:
            raise EvidenceWriteError("observation", "observations.jsonl", str(error)) from error
        record = self.written["observations.jsonl"]
        record["length_bytes"] += len(data)

    def close_observations(self) -> None:
        if self.observations_fd is not None:
            os.fsync(self.observations_fd)
            os.close(self.observations_fd)
            self.observations_fd = None
            target = self.evidence_root / "observations.jsonl"
            if target.exists():
                digest, length = sha256_file(target)
                self.written["observations.jsonl"].update({"sha256": digest, "length_bytes": length})

    def write_handoff(self, run_id: str, value: Any) -> dict[str, Any]:
        self._maybe_fault("handoff")
        if self.handoff_dir is None:
            raise EvidenceWriteError("handoff", run_id, "no handoff directory configured")
        data = canonical_json_bytes(value)
        secret_scan_bytes(data, "green handoff")
        target = self.handoff_dir / f"{run_id}.json"
        ensure_directory(target.parent)
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
        if hasattr(os, "O_NOFOLLOW"):
            flags |= os.O_NOFOLLOW
        try:
            fd = os.open(target, flags, 0o600)
            try:
                os.fchmod(fd, 0o600)
                view = memoryview(data)
                while view:
                    count = os.write(fd, view)
                    view = view[count:]
                os.fsync(fd)
            finally:
                os.close(fd)
        except OSError as error:
            raise EvidenceWriteError("handoff", str(target), str(error)) from error
        record = {"path": str(target.relative_to(ROOT)) if target.is_relative_to(ROOT) else str(target), "sha256": sha256_bytes(data), "length_bytes": len(data), "step": "handoff"}
        self.written[f"handoff/{run_id}.json"] = record
        return record

    def close(self) -> None:
        if not self.closed:
            self.close_observations()
            self.closed = True


def sanitize_environment() -> dict[str, str]:
    allowed: dict[str, str] = {}
    for key, value in os.environ.items():
        upper = key.upper()
        if any(marker in upper for marker in ("KEY", "TOKEN", "SECRET", "AUTH", "PASS", "PG")):
            continue
        allowed[key] = value
    allowed["CARGO_NET_OFFLINE"] = "true"
    allowed.setdefault("PATH", os.environ.get("PATH", "/usr/bin:/bin"))
    allowed.setdefault("HOME", os.environ.get("HOME", str(Path.home())))
    return allowed


def command_record(argv: list[str], cwd: Path, env: dict[str, str], timeout_seconds: int = 1200) -> dict[str, Any]:
    started = time.time()
    try:
        completed = subprocess.run(
            argv,
            cwd=str(cwd),
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=timeout_seconds,
            check=False,
        )
        outcome = {
            "argv": argv,
            "cwd": str(cwd),
            "exit_code": completed.returncode,
            "duration_ms": int((time.time() - started) * 1000),
            "stdout_sha256": sha256_bytes(completed.stdout),
            "stdout_length_bytes": len(completed.stdout),
            "stderr_sha256": sha256_bytes(completed.stderr),
            "stderr_length_bytes": len(completed.stderr),
            "stdout_preview": completed.stdout[:240].decode("utf-8", "replace"),
            "stderr_preview": completed.stderr[:240].decode("utf-8", "replace"),
            "stdout_bytes": completed.stdout,
            "stderr_bytes": completed.stderr,
        }
    except subprocess.TimeoutExpired as error:
        outcome = {
            "argv": argv,
            "cwd": str(cwd),
            "exit_code": None,
            "duration_ms": int((time.time() - started) * 1000),
            "timeout": True,
            "stdout_bytes": error.stdout or b"",
            "stderr_bytes": error.stderr or b"",
        }
    return outcome


def public_command_record(record: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in record.items() if key not in ("stdout_bytes", "stderr_bytes")}


def filtered_cargo_test(test_name: str, env: dict[str, str], commands: list[dict[str, Any]], command_name: str) -> tuple[list[str], dict[str, Any]]:
    argv = ["cargo", "test", "--offline", "--locked", "--manifest-path", str(HOST_MANIFEST), test_name]
    record = command_record(argv, ROOT, env, timeout_seconds=1800)
    commands.append(public_command_record(record) | {"name": command_name})
    stdout_text = record.get("stdout_bytes", b"").decode("utf-8", "replace")
    stderr_text = record.get("stderr_bytes", b"").decode("utf-8", "replace")
    output_text = stdout_text + "\n" + stderr_text
    test_name_present = test_name in output_text
    success_summary_present = re.search(r"test result: ok\. [1-9][0-9]* passed;", output_text) is not None
    failures: list[str] = []
    if record.get("exit_code") != 0:
        failures.append(f"filtered cargo test exited {record.get('exit_code')}")
    if not test_name_present:
        failures.append("filtered cargo test output does not contain the test name")
    if not success_summary_present:
        failures.append("filtered cargo test output lacks a successful Rust test summary")
    facts = public_command_record(record)
    facts.update(
        {
            "test_name": test_name,
            "stdout_text": stdout_text,
            "stderr_text": stderr_text,
            "output_text": output_text,
            "test_name_present": test_name_present,
            "rust_test_success_summary_present": success_summary_present,
            "result": "pass" if not failures else "fail",
        }
    )
    return failures, facts


def pre_deserialization_failure(stage: Any, outcome_class: Any) -> bool:
    return stage in PRE_DESERIALIZATION_STAGES or (stage == "component_decode_or_deserialize" and outcome_class != "component_deserialize_error")


def pre_guest_lifecycle_false(case: dict[str, Any]) -> list[str]:
    expected = case.get("expected") or {}
    stage = expected.get("stage")
    outcome_class = expected.get("class")
    resource = expected.get("resource")
    start: str | None = None
    if stage in {"request_admission", "registry_resolve", "descriptor_read", "expected_abi_read", "expected_abi_binding", "compile_time_admission"}:
        start = "expected_abi_bound"
    elif stage in {"component_read", "identity_verify"}:
        start = "identity_verified"
    elif stage == "component_byte_parse":
        start = "component_parsed"
    elif stage == "core_abi_inspect":
        start = "core_abi_inspected"
    elif stage == "component_decode_or_deserialize":
        if outcome_class == "component_decode_error":
            start = "fresh_precompile_completed"
        elif outcome_class == "component_deserialize_error":
            start = "surface_validated"
        elif outcome_class == "cwasm_component_binding_mismatch":
            if (case.get("override") or {}).get("kind") == "cross_cwasm_cpp20":
                start = "fresh_cwasm_digest_matched"
            else:
                start = "supplied_cwasm_digest_matched"
    elif stage == "component_surface_validate":
        start = "surface_validated"
    elif stage == "descriptor_check":
        start = "descriptor_checked"
    elif stage in {"post_preflight_compile_budget", "instantiation_time_admission"}:
        start = "store_created"
    elif stage == "store_create":
        if outcome_class == "store_configure_error":
            start = "instance_created"
        else:
            start = "store_created"
    elif stage == "instance_create":
        if resource == "instantiation_time_limit":
            start = "step_export_bound"
        else:
            start = "instance_created"
    elif stage == "step_export_bind":
        start = "step_export_bound"
    if start is None:
        raise GateError(f"no pre-guest lifecycle rule for stage {stage!r}, class {outcome_class!r}, resource {resource!r}")
    return LIFECYCLE_ORDER[LIFECYCLE_INDEX[start] :]


def validate_pre_guest_matrix_assertions(case: dict[str, Any]) -> None:
    required = pre_guest_lifecycle_false(case)
    actual = (case.get("assertions") or {}).get("lifecycle_false")
    if actual != required:
        raise GateError(f"pre-guest lifecycle_false assertions mismatch for {case.get('case_id')}")


def load_matrix() -> dict[str, Any]:
    matrix = load_json_file(repo_path(MATRIX_PATH), "vector matrix")
    if matrix.get("schema_version") != "v26-integration-vector-matrix-v1":
        raise GateError("vector matrix schema_version mismatch")
    if matrix.get("authorization_boundary") != AUTHORIZATION_BOUNDARY:
        raise GateError("vector matrix authorization boundary mismatch")
    if matrix.get("upstream_open_gaps") != UPSTREAM_OPEN_GAPS or matrix.get("integration_open_gaps") != INTEGRATION_OPEN_GAPS:
        raise GateError("vector matrix open-gap arrays drifted")
    cases = matrix.get("cases")
    if not isinstance(cases, list) or not cases:
        raise GateError("vector matrix cases missing")
    ids = [case.get("case_id") for case in cases]
    if len(ids) != len(set(ids)):
        raise GateError("duplicate vector case id")
    for case in cases:
        material = {key: value for key, value in case.items() if key != "vector_sha256"}
        if sha256_bytes(canonical_json_bytes(material)) != case.get("vector_sha256"):
            raise GateError(f"vector hash mismatch for {case.get('case_id')}")
        if case.get("execution_scope") == "primary_batch" and case.get("pre_guest"):
            validate_pre_guest_matrix_assertions(case)
    counts = matrix.get("expected_counts", {})
    primary = sum(1 for case in cases if case.get("execution_scope") == "primary_batch")
    outside = len(cases) - primary
    by_scope: dict[str, int] = {}
    for case in cases:
        scope = case.get("execution_scope")
        if not isinstance(scope, str) or not scope:
            raise GateError("vector matrix execution scope missing")
        by_scope[scope] = by_scope.get(scope, 0) + 1
    if (
        counts.get("expanded_total") != len(cases)
        or counts.get("primary_batch") != primary
        or counts.get("outside_primary_batch") != outside
        or counts.get("by_scope") != by_scope
    ):
        raise GateError("vector matrix expected count reconciliation failed")
    return matrix


def load_registry() -> dict[str, Any]:
    registry = load_json_file(repo_path(REGISTRY_PATH), "fixture registry")
    if registry.get("schema_version") != "v26-integration-offline-fixture-registry-v1":
        raise GateError("fixture registry schema mismatch")
    entries = registry.get("entries")
    if not isinstance(entries, list) or len(entries) != 17:
        raise GateError("fixture registry does not contain exactly 17 entries")
    return registry


def registry_entries(registry: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {entry["fixture_id"]: entry for entry in registry["entries"]}


def set_path(document: dict[str, Any], path: list[str], value: Any) -> None:
    cursor = document
    for part in path[:-1]:
        cursor = cursor[part]
    cursor[path[-1]] = value


def delete_path(document: dict[str, Any], path: list[str]) -> None:
    cursor = document
    for part in path[:-1]:
        cursor = cursor[part]
    cursor.pop(path[-1], None)


def input_from_constructor(constructor: dict[str, Any]) -> bytes:
    kind = constructor.get("type")
    if kind == "repeat_byte":
        byte = bytes.fromhex(constructor["byte_hex"])
        if len(byte) != 1:
            raise GateError("repeat_byte constructor byte_hex must be one byte")
        return byte * int(constructor["count"])
    raise GateError(f"unknown input constructor {kind}")


def materialize_request(case: dict[str, Any], entries: dict[str, dict[str, Any]]) -> tuple[dict[str, Any], bytes]:
    template_rel = INTEGRATION / "vectors/requests/base" / f"{case['request_template']}.json"
    request = copy.deepcopy(load_json_file(repo_path(template_rel), f"request template {case['request_template']}"))
    fixture_id = case["base_fixture_id"]
    if fixture_id in entries:
        request["artifact_digest"] = entries[fixture_id]["artifact_digest"]
    for operation in case.get("request_mutations", []):
        op = operation.get("op")
        if op == "set":
            set_path(request, operation["path"], copy.deepcopy(operation.get("value")))
        elif op == "delete":
            delete_path(request, operation["path"])
        elif op == "set_input_hex":
            request["input"] = operation["value"]
        elif op == "set_input_constructor":
            request["input"] = input_from_constructor(operation["constructor"]).hex()
        elif op == "set_input_file":
            request["input"] = repo_path(operation["path"]).read_bytes().hex()
        elif op == "serialization_limit_minus_one":
            limit = 0
            for _ in range(16):
                request["budget_context"]["serialization_bytes_limit"] = limit
                raw_length = len(canonical_json_bytes(request))
                new_limit = raw_length - 1
                if new_limit == limit:
                    break
                limit = new_limit
            else:
                raise GateError(f"serialization fixed point did not converge for {case['case_id']}")
            request["budget_context"]["serialization_bytes_limit"] = limit
        else:
            raise GateError(f"unknown request mutation op {op} in {case['case_id']}")
    raw = canonical_json_bytes(request)
    return request, raw


def semantic_output(input_bytes: bytes, marker: bytes) -> bytes:
    if not input_bytes:
        raise ValueError("semantic output is defined here only for nonempty input")
    newline_count = 0
    maximum = 0
    current = 0
    for byte in input_bytes:
        if byte == 0x0A:
            newline_count += 1
            maximum = max(maximum, current)
            current = 0
        else:
            current += 1
    if input_bytes[-1] != 0x0A:
        newline_count += 1
        maximum = max(maximum, current)
    total = len(input_bytes) - input_bytes.count(0x0A)
    transformed = bytes((byte + 1) % 256 for byte in input_bytes)
    return (
        marker
        + newline_count.to_bytes(4, "little")
        + total.to_bytes(4, "little")
        + maximum.to_bytes(4, "little")
        + transformed
    )


def response_output_bytes(response: dict[str, Any]) -> bytes | None:
    output = response.get("output")
    if not output:
        return None
    if output.get("encoding") != "hex":
        return None
    try:
        return bytes.fromhex(output.get("data", ""))
    except ValueError:
        return None


def request_input_bytes(request: dict[str, Any]) -> bytes:
    try:
        return bytes.fromhex(request.get("input", ""))
    except ValueError:
        return b""


def evaluate_common_expected(case: dict[str, Any], response: dict[str, Any]) -> list[str]:
    failures: list[str] = []
    expected = case["expected"]
    outcome = response.get("outcome", {})
    for key in ("plane", "class", "resource", "raw_guest_outcome"):
        want = expected.get(key)
        if key == "raw_guest_outcome":
            actual = response.get("raw_guest_outcome")
        else:
            actual = outcome.get(key)
        if want is not None and actual != want:
            failures.append(f"expected {key}={want!r} actual={actual!r}")
    want_stage = expected.get("stage")
    if want_stage is not None and outcome.get("stage") != want_stage:
        failures.append(f"expected stage={want_stage!r} actual={outcome.get('stage')!r}")
    assertions = case.get("assertions", {})
    stages = assertions.get("stage_one_of")
    if stages and outcome.get("stage") not in stages:
        failures.append(f"stage {outcome.get('stage')!r} not in {stages!r}")
    if response.get("schema_version") != "v26-integration-execute-step-response-v1":
        failures.append("response schema_version mismatch")
    if response.get("authorization_boundary") != AUTHORIZATION_BOUNDARY:
        failures.append("response authorization boundary mismatch")
    receipt = response.get("receipt_observation", {})
    if assertions.get("receipt_absent", True):
        if receipt.get("persistent_receipt_written") is not False or receipt.get("projection_emitted") is not False:
            failures.append("receipt/projection flags are not both false")
        if receipt.get("status") != "not_applicable_offline_observation":
            failures.append("receipt status is not not_applicable_offline_observation")
    for path_assert in assertions.get("field_errors_include", []):
        errors = outcome.get("field_errors", [])
        if not any(error.get("code") == path_assert["code"] and (path_assert.get("path") is None or error.get("path") == path_assert.get("path")) for error in errors):
            failures.append(f"missing field error {path_assert}")
    integrity = response.get("observation_integrity", {})
    for key in assertions.get("integrity_none", []):
        if integrity.get(key) is not None:
            failures.append(f"observation_integrity.{key} unexpectedly present")
    lifecycle = response.get("lifecycle", {})
    for key in assertions.get("lifecycle_true", []):
        if lifecycle.get(key) is not True:
            failures.append(f"lifecycle.{key} is not true")
    for key in assertions.get("lifecycle_false", []):
        if lifecycle.get(key) is not False:
            failures.append(f"lifecycle.{key} is not false")
    return failures


def evaluate_primary_case(case: dict[str, Any], batch_case: dict[str, Any], request: dict[str, Any], responses_by_id: dict[str, dict[str, Any]]) -> tuple[str, list[str], dict[str, Any]]:
    response = batch_case["response"]
    assertions = case.get("assertions", {})
    failures = evaluate_common_expected(case, response)
    facts: dict[str, Any] = {}
    usage = response.get("budget_observation", {}).get("usage", {})
    lifecycle = response.get("lifecycle", {})
    output_bytes = response_output_bytes(response)
    input_bytes = request_input_bytes(request)

    if "input_length" in assertions and len(input_bytes) != assertions["input_length"]:
        failures.append(f"input length {len(input_bytes)} != {assertions['input_length']}")
    if assertions.get("input_file"):
        expected_input = repo_path(assertions["input_file"]).read_bytes()
        facts["input_file_sha256"] = sha256_bytes(expected_input)
        if input_bytes != expected_input:
            failures.append(f"request input does not exactly equal {assertions['input_file']}")
    if assertions.get("guest_error_sha256"):
        guest = response.get("guest_error") or {}
        if guest.get("sha256") != assertions["guest_error_sha256"]:
            failures.append("guest error sha256 mismatch")
    if assertions.get("guest_error_preview"):
        guest = response.get("guest_error") or {}
        if guest.get("preview") != assertions["guest_error_preview"]:
            failures.append("guest error preview mismatch")
    if assertions.get("trap_variant"):
        trap = response.get("trap_observation") or {}
        if trap.get("variant") != assertions["trap_variant"]:
            failures.append(f"trap variant {trap.get('variant')!r} != {assertions['trap_variant']!r}")
    if assertions.get("trap_frame_evidence"):
        trap = response.get("trap_observation") or {}
        if not trap.get("detail_sha256") or trap.get("frame_evidence_status") not in ("exact_target_frame_indices", "missing_target_export_index", "unavailable_no_wasm_backtrace"):
            failures.append("trap frame evidence missing")
    if "canonical_realloc_entered" in assertions and lifecycle.get("canonical_realloc_entered") is not assertions["canonical_realloc_entered"]:
        failures.append("canonical_realloc_entered mismatch")
    if "step_entered" in assertions and lifecycle.get("step_entered") is not assertions["step_entered"]:
        failures.append("step_entered mismatch")
    if assertions.get("output_suppressed") and response.get("output") is not None:
        failures.append("output was not suppressed")
    if assertions.get("raw_output_hash_retained"):
        if not usage.get("output_sha256") or usage.get("output_bytes") is None:
            failures.append("raw output hash/length not retained in usage")
    if "raw_output_length" in assertions and usage.get("output_bytes") != assertions["raw_output_length"]:
        failures.append("raw output length mismatch")
    if "output_length" in assertions:
        if output_bytes is None or len(output_bytes) != assertions["output_length"]:
            failures.append("output length mismatch")
    if "output_sha256" in assertions:
        if output_bytes is None or sha256_bytes(output_bytes) != assertions["output_sha256"]:
            failures.append("output sha256 mismatch")
    if assertions.get("complete_output"):
        output = response.get("output") or {}
        if output_bytes is None or len(output.get("data", "")) != len(output_bytes) * 2:
            failures.append("output is not complete hex bytes")
    if assertions.get("freshness_initial_output_hex"):
        if output_bytes is None or output_bytes.hex() != assertions["freshness_initial_output_hex"]:
            failures.append("freshness initial output mismatch")
    if assertions.get("fuel_accounting_ok") and usage.get("fuel_accounting_status") != "ok":
        failures.append("fuel accounting status is not ok")
    if assertions.get("typed_out_of_fuel"):
        if response.get("outcome", {}).get("resource") != "fuel_limit" or response.get("outcome", {}).get("plane") != "local_budget":
            failures.append("typed out-of-fuel classification absent")
    if assertions.get("deadline_enforcement"):
        enforcement = response.get("budget_observation", {}).get("enforcement", {})
        if enforcement.get("deadline_enforcement") != assertions["deadline_enforcement"]:
            failures.append("deadline enforcement marker mismatch")
    if assertions.get("diagnostic_exemption_marker"):
        enforcement = response.get("budget_observation", {}).get("enforcement", {})
        if enforcement.get("serialization_scope") != assertions["diagnostic_exemption_marker"]:
            failures.append("serialization diagnostic exemption marker mismatch")
    if assertions.get("zero_import_budget_markers"):
        enforcement = response.get("budget_observation", {}).get("enforcement", {})
        for key in ("host_sql_time_limit", "host_sql_row_limit", "host_sql_bytes_limit", "max_nesting_depth"):
            if enforcement.get(key) != "not_applicable_zero_import":
                failures.append(f"zero-import marker {key} mismatch")
    denial_expect = assertions.get("limiter_denial")
    if denial_expect:
        denial = (response.get("budget_observation", {}).get("limiter") or {}).get("denial") or {}
        for key, want in denial_expect.items():
            if denial.get(key) != want:
                failures.append(f"limiter denial {key} {denial.get(key)!r} != {want!r}")
    for other_id in assertions.get("distinct_instance_from", []):
        other = responses_by_id.get(other_id)
        if other is None:
            failures.append(f"missing comparison case {other_id}")
            continue
        other_lifecycle = other["response"].get("lifecycle", {})
        if lifecycle.get("instance_id") is not None and lifecycle.get("instance_id") == other_lifecycle.get("instance_id"):
            failures.append(f"instance id reused from {other_id}")
        if lifecycle.get("store_id") is not None and lifecycle.get("store_id") == other_lifecycle.get("store_id"):
            failures.append(f"store id reused from {other_id}")

    comparator = assertions.get("comparator")
    if comparator:
        marker = b"CPP\0" if comparator == "semantic_cpp20_corpus" else b"C17\0"
        if comparator == "semantic_mismatch_detected":
            marker = b"C17\0"
        if input_bytes:
            expected_output = semantic_output(input_bytes, marker)
            facts["semantic_expected_sha256"] = sha256_bytes(expected_output)
            facts["semantic_expected_length"] = len(expected_output)
            if comparator == "semantic_mismatch_detected":
                if output_bytes == expected_output:
                    failures.append("comparator failed to detect intentional semantic mutation")
                elif output_bytes is None:
                    failures.append("semantic control produced no output bytes")
                else:
                    facts["semantic_mismatch_detected"] = True
            elif output_bytes != expected_output:
                failures.append("semantic exact output comparator mismatch")
        else:
            failures.append("comparator input is empty/unavailable")

    status = "pass" if not failures else "fail"
    return status, failures, facts


def evaluate_engine_accounting(batch: dict[str, Any], primary_cases: list[dict[str, Any]]) -> list[str]:
    failures: list[str] = []
    if batch.get("schema_version") != BATCH_RESPONSE_SCHEMA:
        failures.append("batch schema mismatch")
    runtime_evidence = batch.get("runtime_evidence")
    if not isinstance(runtime_evidence, dict):
        failures.append("batch runtime_evidence is missing or not an object")
        runtime_evidence = {}
    if batch.get("engine_new_count") != 1 or runtime_evidence.get("engine_new_count") != 1:
        failures.append("engine_new_count is not exactly 1")
    engine_id = runtime_evidence.get("engine_id")
    pid = runtime_evidence.get("pid")
    start_token = runtime_evidence.get("start_token")
    if not isinstance(engine_id, str) or not engine_id:
        failures.append("batch runtime_evidence.engine_id is missing or not a non-empty string")
    if type(pid) is not int:
        failures.append("batch runtime_evidence.pid is missing or not an integer")
    if not isinstance(start_token, str) or not start_token:
        failures.append("batch runtime_evidence.start_token is missing or not a non-empty string")

    batch_cases = batch.get("cases", [])
    if not isinstance(batch_cases, list):
        failures.append("batch cases is not a list")
        batch_cases = []
    responses_by_id = {case.get("case_id"): case for case in batch_cases if isinstance(case, dict)}
    for primary_case in primary_cases:
        case_id = primary_case["case_id"]
        batch_case = responses_by_id.get(case_id)
        if batch_case is None:
            failures.append(f"primary case {case_id} missing from batch response")
            continue
        response = batch_case.get("response")
        if not isinstance(response, dict):
            failures.append(f"case {case_id} response is missing or not an object")
            continue
        response_evidence = response.get("runtime_evidence")
        if not isinstance(response_evidence, dict):
            failures.append(f"case {case_id} response runtime_evidence is missing or not an object")
            continue
        expected_identity = {"engine_id": engine_id, "pid": pid, "start_token": start_token}
        for field, expected_value in expected_identity.items():
            if field not in response_evidence:
                failures.append(f"case {case_id} response runtime_evidence.{field} is missing")
            elif response_evidence[field] != expected_value:
                failures.append(f"case {case_id} response runtime_evidence.{field} differs from the batch runtime identity")

    if batch.get("case_count") != len(primary_cases) or len(batch_cases) != len(primary_cases):
        failures.append("batch case count does not reconcile with primary inventory")
    stores: set[str] = set()
    instances: set[str] = set()
    for case in batch_cases:
        response = case.get("response") if isinstance(case, dict) else None
        lifecycle = response.get("lifecycle", {}) if isinstance(response, dict) else {}
        store_id = lifecycle.get("store_id")
        instance_id = lifecycle.get("instance_id")
        if store_id is not None:
            if store_id in stores:
                failures.append(f"store id reused: {store_id}")
            stores.add(store_id)
        if instance_id is not None:
            if instance_id in instances:
                failures.append(f"instance id reused: {instance_id}")
            instances.add(instance_id)
    return failures


def evaluate_pre_guest_audit(matrix_cases: list[dict[str, Any]], responses_by_id: dict[str, dict[str, Any]]) -> list[str]:
    failures: list[str] = []
    for case in matrix_cases:
        if case.get("execution_scope") != "primary_batch" or not case.get("pre_guest"):
            continue
        case_id = case["case_id"]
        batch_case = responses_by_id.get(case_id)
        if batch_case is None:
            failures.append(f"missing pre-guest case {case_id}")
            continue
        response = batch_case.get("response")
        if not isinstance(response, dict):
            failures.append(f"{case_id} response is missing or not an object")
            continue
        outcome = response.get("outcome") if isinstance(response.get("outcome"), dict) else {}
        lifecycle = response.get("lifecycle") if isinstance(response.get("lifecycle"), dict) else {}
        receipt = response.get("receipt_observation") if isinstance(response.get("receipt_observation"), dict) else {}

        if lifecycle.get("guest_call_attempted") is not False:
            failures.append(f"{case_id} attempted guest")
        if response.get("output") is not None:
            failures.append(f"{case_id} has output")
        if response.get("guest_error") is not None:
            failures.append(f"{case_id} has manufactured guest error")
        if response.get("trap_observation") is not None:
            failures.append(f"{case_id} has manufactured trap observation")
        if response.get("raw_guest_outcome") != "not_attempted":
            failures.append(f"{case_id} raw_guest_outcome is not not_attempted")
        if receipt.get("persistent_receipt_written") is not False or receipt.get("projection_emitted") is not False:
            failures.append(f"{case_id} receipt flags nonzero")

        false_seen = False
        for flag in LIFECYCLE_ORDER:
            value = lifecycle.get(flag)
            if type(value) is not bool:
                failures.append(f"{case_id} lifecycle.{flag} is not boolean")
                continue
            if value is False:
                false_seen = True
            elif false_seen:
                failures.append(f"{case_id} lifecycle closure inversion at {flag}")

        try:
            required_false = pre_guest_lifecycle_false(case)
        except GateError as error:
            failures.append(f"{case_id} has no pre-guest lifecycle rule: {error}")
            required_false = []
        for flag in required_false:
            if lifecycle.get(flag) is not False:
                failures.append(f"{case_id} lifecycle.{flag} is not false for its outcome stage")

        expected = case.get("expected") if isinstance(case.get("expected"), dict) else {}
        pre_deserialize = pre_deserialization_failure(expected.get("stage"), expected.get("class")) or pre_deserialization_failure(outcome.get("stage"), outcome.get("class"))
        if pre_deserialize and lifecycle.get("deserialize_performed") is not False:
            failures.append(f"{case_id} deserialize_performed is not false before deserialization")
    return failures


def run_pre_guest_audit_self_checks() -> None:
    case = {
        "case_id": "PRE-GUEST-AUDIT-SELF-CHECK",
        "execution_scope": "primary_batch",
        "pre_guest": True,
        "expected": {"stage": "identity_verify", "class": "identity_digest_mismatch", "resource": None},
        "override": None,
    }
    lifecycle = {flag: False for flag in LIFECYCLE_ORDER}
    lifecycle["expected_abi_bound"] = True
    response = {
        "outcome": {"plane": "load_reject", "stage": "identity_verify", "class": "identity_digest_mismatch", "resource": None},
        "lifecycle": lifecycle,
        "output": None,
        "guest_error": None,
        "trap_observation": None,
        "raw_guest_outcome": "not_attempted",
        "receipt_observation": {"persistent_receipt_written": False, "projection_emitted": False},
    }
    batch_case = {"case_id": case["case_id"], "response": response}
    if evaluate_pre_guest_audit([case], {case["case_id"]: batch_case}):
        raise GateError("pre-guest audit positive self-check failed")

    negatives: list[tuple[str, dict[str, Any]]] = []
    bad = copy.deepcopy(response)
    bad["lifecycle"]["deserialize_performed"] = True
    negatives.append(("deserialize", bad))
    bad = copy.deepcopy(response)
    bad["raw_guest_outcome"] = "ok"
    negatives.append(("raw-outcome", bad))
    bad = copy.deepcopy(response)
    bad["guest_error"] = {"preview": "manufactured"}
    negatives.append(("guest-error", bad))
    for name, bad_response in negatives:
        bad_case = {"case_id": case["case_id"], "response": bad_response}
        if not evaluate_pre_guest_audit([case], {case["case_id"]: bad_case}):
            raise GateError(f"pre-guest audit negative self-check failed: {name}")


def evaluate_s01_source() -> tuple[bool, dict[str, Any]]:
    source = repo_path("v26/w6/host/src/runtime.rs").read_text(encoding="utf-8")
    compare = source.find("if sha256_hex(cwasm) != fresh_digest")
    deserialize = source.find("Component::deserialize")
    precompile = source.find("precompile_component")
    ordered = precompile != -1 and compare != -1 and deserialize != -1 and precompile < compare < deserialize
    return ordered, {
        "source_path": "v26/w6/host/src/runtime.rs",
        "fresh_precompile_offset": precompile,
        "supplied_fresh_compare_offset": compare,
        "deserialize_offset": deserialize,
        "ordered_compare_before_deserialize": ordered,
    }


def writer_file_hashes(root: Path) -> dict[str, dict[str, Any]]:
    result: dict[str, dict[str, Any]] = {}
    if not root.exists():
        return result
    for path in sorted(item for item in root.rglob("*") if item.is_file() and not item.is_symlink()):
        digest, length = sha256_file(path)
        result[str(path.relative_to(root))] = {"sha256": digest, "length_bytes": length}
    return result


def write_synthetic_green_run(base: Path, run_id: str) -> dict[str, Any]:
    evidence = base / "evidence" / run_id
    handoff = base / "handoff"
    writer = RunWriter(evidence, handoff)
    writer.open_observations()
    writer.append_observation({"schema_version": SCHEMA_VERSION, "case_id": "SYNTHETIC", "status": "pass"})
    writer.write_json("cases/SYNTHETIC.json", {"case_id": "SYNTHETIC", "status": "pass"}, "case")
    writer.write_json("batch-response.json", {"synthetic": True}, "batch-response")
    writer.write_json("harness-log.json", {"synthetic": True}, "harness-log")
    writer.write_json("summary.json", {"run_id": run_id, "result": "PASS_SYNTHETIC"}, "summary")
    handoff_record = writer.write_handoff(run_id, {"run_id": run_id, "status": "gate_green_pending_independent_review", "synthetic": True})
    writer.close()
    hashes = writer_file_hashes(evidence)
    handoff_path = handoff / f"{run_id}.json"
    digest, length = sha256_file(handoff_path)
    return {"run_id": run_id, "evidence_hashes": hashes, "handoff": {"sha256": digest, "length_bytes": length, "path": str(handoff_path)}, "handoff_write": handoff_record}


def run_writer_two_green(base: Path) -> tuple[bool, dict[str, Any]]:
    first = write_synthetic_green_run(base, "writer-selftest-green-a")
    second = write_synthetic_green_run(base, "writer-selftest-green-b")
    ok = first["run_id"] != second["run_id"] and first["handoff"]["sha256"] != second["handoff"]["sha256"] and first["evidence_hashes"] != second["evidence_hashes"]
    return ok, {"first": first, "second": second, "distinct_roots_and_handoffs": ok}


def synthetic_write_sequence(writer: RunWriter, run_id: str) -> None:
    writer.open_observations()
    writer.append_observation({"case_id": "SYNTHETIC", "status": "pass"})
    writer.write_json("cases/SYNTHETIC.json", {"case_id": "SYNTHETIC"}, "case")
    writer.write_json("batch-response.json", {"synthetic": True}, "batch-response")
    writer.write_json("summary.json", {"run_id": run_id}, "summary")
    writer.write_json("harness-log.json", {"synthetic": True}, "harness-log")
    writer.write_handoff(run_id, {"run_id": run_id, "synthetic": True})


def run_writer_fault(base: Path, target: str) -> tuple[bool, dict[str, Any]]:
    run_id = f"writer-selftest-fault-{target}"
    evidence = base / "evidence" / run_id
    handoff = base / "handoff"
    before: dict[str, dict[str, Any]] = {}
    error: str | None = None
    incomplete = False
    writer: RunWriter | None = None

    def handoff_state() -> tuple[bool, str | None]:
        path = handoff / f"{run_id}.json"
        if not path.exists():
            return False, None
        return True, sha256_file(path)[0]

    try:
        writer = RunWriter(evidence, handoff)
        steps: list[tuple[str, Any]] = [
            ("observation", lambda: (writer.open_observations(), writer.append_observation({"case_id": "SYNTHETIC", "status": "pass"}))),
            ("case", lambda: writer.write_json("cases/SYNTHETIC.json", {"case_id": "SYNTHETIC"}, "case")),
            ("batch-response", lambda: writer.write_json("batch-response.json", {"synthetic": True}, "batch-response")),
            ("summary", lambda: writer.write_json("summary.json", {"run_id": run_id}, "summary")),
            ("harness-log", lambda: writer.write_json("harness-log.json", {"synthetic": True}, "harness-log")),
            ("handoff", lambda: writer.write_handoff(run_id, {"run_id": run_id, "synthetic": True})),
            ("final-token", lambda: None),
        ]
        for step, action in steps:
            before = writer_file_hashes(evidence)
            handoff_before = handoff_state()
            if step == target:
                raise EvidenceWriteError(step, step, "injected writer self-test fault")
            action()
        if target not in {step for step, _ in steps}:
            raise GateError(f"unknown writer fault target {target}")
    except EvidenceWriteError as exc:
        error = str(exc)
        incomplete = True
    finally:
        if writer is not None:
            try:
                writer.close()
            except EvidenceWriteError:
                pass
    after = writer_file_hashes(evidence)
    handoff_exists, handoff_digest = handoff_state()
    preserved = before == after
    # A fault before handoff must leave no handoff.  A final-token fault is the
    # sole case where an already durable synthetic handoff may exist but remains
    # non-authoritative because final PASS was never emitted.
    handoff_ok = handoff_exists if target == "final-token" else not handoff_exists
    ok = error is not None and incomplete and preserved and handoff_ok
    return ok, {"target": target, "error": error, "incomplete": incomplete, "evidence_preserved_byte_identical": preserved, "handoff_exists": handoff_exists, "handoff_sha256": handoff_digest, "hashes": after}


def secret_payload_for_target(target: str) -> tuple[str, Any]:
    marker = SYNTHETIC_SECRET
    if target == "observation":
        return "observation", {"case_id": "SECRET", "marker": marker}
    if target == "case":
        return "case", {"case_id": "SECRET", "marker": marker}
    if target == "batch-response":
        return "batch-response", {"marker": marker}
    if target == "summary":
        return "summary", {"marker": marker}
    if target == "harness-log":
        return "harness-log", {"marker": marker}
    if target == "handoff":
        return "handoff", {"marker": marker}
    return "final-token", marker


def run_writer_secret_scan(base: Path, target: str) -> tuple[bool, dict[str, Any]]:
    run_id = f"writer-selftest-secret-{target}"
    evidence = base / "evidence" / run_id
    handoff = base / "handoff"
    writer = RunWriter(evidence, handoff)
    rejected = False
    error: str | None = None
    try:
        step, payload = secret_payload_for_target(target)
        if target == "observation":
            writer.open_observations()
            writer.append_observation(payload)
        elif target == "case":
            writer.write_json("cases/SECRET.json", payload, "case")
        elif target == "batch-response":
            writer.write_json("batch-response.json", payload, "batch-response")
        elif target == "summary":
            writer.write_json("summary.json", payload, "summary")
        elif target == "harness-log":
            writer.write_json("harness-log.json", payload, "harness-log")
        elif target == "handoff":
            writer.write_handoff(run_id, payload)
        else:
            secret_scan_bytes(str(payload).encode("utf-8"), "final-token")
            raise GateError("synthetic final-token secret was not rejected")
    except SecretScanError as exc:
        rejected = True
        error = str(exc)
    finally:
        writer.close()
    target_paths = {
        "observation": evidence / "observations.jsonl",
        "case": evidence / "cases/SECRET.json",
        "batch-response": evidence / "batch-response.json",
        "summary": evidence / "summary.json",
        "harness-log": evidence / "harness-log.json",
        "handoff": handoff / f"{run_id}.json",
    }
    path = target_paths.get(target)
    absent = True if path is None else not path.exists() or (target == "observation" and path.stat().st_size == 0)
    return rejected and absent, {"target": target, "rejected_before_write": rejected, "target_absent_or_empty": absent, "error": error}


def run_writer_self_tests(build_scratch: Path) -> dict[str, dict[str, Any]]:
    base = Path(tempfile.mkdtemp(prefix="writer-selftest-", dir=str(build_scratch)))
    (base / "evidence").mkdir(parents=True)
    try:
        results: dict[str, dict[str, Any]] = {}
        ok, details = run_writer_two_green(base)
        results["V26-INT-WR02"] = {"status": "pass" if ok else "fail", "details": details}
        targets = ["observation", "case", "batch-response", "summary", "harness-log", "handoff", "final-token"]
        for index, target in enumerate(targets, 1):
            ok, details = run_writer_fault(base, target)
            results[f"V26-INT-WR01-{index:02d}"] = {"status": "pass" if ok else "fail", "details": details}
        for index, target in enumerate(targets, 1):
            ok, details = run_writer_secret_scan(base, target)
            results[f"V26-INT-WR03-{index:02d}"] = {"status": "pass" if ok else "fail", "details": details}
        return results
    finally:
        shutil.rmtree(base, ignore_errors=True)


def clone_identity(entries: dict[str, dict[str, Any]], fixture_id: str) -> dict[str, Any]:
    return copy.deepcopy(entries[fixture_id]["consumed_coordinates"]["identity_record"])


def write_matching_identities_override(
    writer: RunWriter,
    rel: str,
    entry: dict[str, Any],
    replacement_identity: dict[str, Any],
) -> str:
    """Write a run-scoped identities JSON whose selected record exactly matches
    the harness-only registry identity override.

    Lane A intentionally rejects an override identity that disagrees with the
    selected identities document as registry tampering.  Truthful mutation
    cases therefore mutate both coordinates together inside the run-scoped
    override root; W6's original identities file is never edited.
    """
    document = copy.deepcopy(load_json_file(repo_path(entry["identities_path"]), "identities source"))
    records = document.get("records")
    if not isinstance(records, list):
        raise GateError("identities source records missing")
    fixture_id = replacement_identity["fixture_id"]
    matches = [index for index, record in enumerate(records) if record.get("fixture_id") == fixture_id]
    if len(matches) != 1:
        raise GateError(f"identities source does not contain unique record {fixture_id}")
    records[matches[0]] = copy.deepcopy(replacement_identity)
    writer.write_bytes(rel, canonical_json_bytes(document), "fixture-identities")
    return rel


def write_binary_override(writer: RunWriter, rel: str, data: bytes) -> str:
    writer.write_bytes(rel, data, "fixture-binary")
    return rel


def materialize_override(case: dict[str, Any], entries: dict[str, dict[str, Any]], writer: RunWriter, override_root: str) -> tuple[dict[str, Any] | None, dict[str, Any], dict[str, Any]]:
    spec = case.get("override")
    if not spec:
        return None, {}, {}
    kind = spec["kind"]
    fixture_id = case["base_fixture_id"]
    entry = entries[fixture_id]
    facts: dict[str, Any] = {"kind": kind}
    case_slug = case["case_id"].lower().replace("v26-int-", "")

    def fixture_rel(name: str) -> str:
        return f"{override_root}/overrides/{case_slug}/{name}"

    def finish(overrides: dict[str, Any], records: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
        validate_provenance({"overrides": records, "faults": {}}, overrides, {})
        return overrides, facts, records

    if kind == "identity_record_digest_mismatch":
        before_identity = clone_identity(entries, fixture_id)
        identity = clone_identity(entries, fixture_id)
        identity["artifact_digest"] = "0" * 64
        return finish(
            {"identity_record": identity},
            {"identity_record": canonical_json_provenance(before_identity, identity)},
        )

    if kind == "component_byte_substitution":
        # Deliberately do not update the identity component_sha256 here.  The
        # substituted bytes must disagree with the approved coordinate so W6
        # identity_verify itself rejects before byte parsing/deserialization.
        original = repo_path(entry["component_path"]).read_bytes()
        flip_at = min(32, len(original) - 1)
        mutated = bytearray(original)
        mutated[flip_at] ^= 1
        mutated_bytes = bytes(mutated)
        rel = fixture_rel("component.wasm")
        write_binary_override(writer, rel, mutated_bytes)
        mutated_sha256 = sha256_bytes(mutated_bytes)
        facts["substituted_component_sha256"] = mutated_sha256
        facts["approved_component_sha256"] = clone_identity(entries, fixture_id)["component_sha256"]
        return finish(
            {"component_path": rel},
            {"component_path": file_substitution_provenance(entry, "component_path", rel, mutated_sha256)},
        )

    if kind == "target_core_import_vector_asset":
        asset = repo_path(spec["asset"]).read_bytes()
        asset_sha256 = sha256_bytes(asset)
        rel = fixture_rel("target-core-import.component.wasm")
        write_binary_override(writer, rel, asset)
        before_identity = clone_identity(entries, fixture_id)
        identity = clone_identity(entries, fixture_id)
        identity["component_sha256"] = asset_sha256
        identities_rel = fixture_rel("identities.json")
        write_matching_identities_override(writer, identities_rel, entry, identity)
        identities_sha256 = writer.written[identities_rel]["sha256"]
        facts.update({"component_sha256": identity["component_sha256"], "vector_asset": spec["asset"], "run_scoped_copy": rel})
        overrides = {"component_path": rel, "identities_path": identities_rel, "identity_record": identity}
        records = {
            "component_path": file_substitution_provenance(entry, "component_path", rel, asset_sha256),
            "identities_path": file_substitution_provenance(entry, "identities_path", identities_rel, identities_sha256),
            "identity_record": canonical_json_provenance(before_identity, identity),
        }
        return finish(overrides, records)

    if kind == "cwasm_flip_first_byte":
        if not entry.get("cwasm_path"):
            raise GateError(f"{case['case_id']} base fixture has no cwasm")
        original = repo_path(entry["cwasm_path"]).read_bytes()
        mutated = bytes([original[0] ^ 1]) + original[1:]
        mutated_sha256 = sha256_bytes(mutated)
        rel = fixture_rel("fixture.cwasm")
        write_binary_override(writer, rel, mutated)
        return finish(
            {"cwasm_path": rel},
            {"cwasm_path": file_substitution_provenance(entry, "cwasm_path", rel, mutated_sha256)},
        )

    if kind == "cross_cwasm_cpp20":
        cpp = entries["cpp20-positive"]
        cwasm = repo_path(cpp["cwasm_path"]).read_bytes()
        cwasm_sha256 = sha256_bytes(cwasm)
        rel = fixture_rel("cpp20-positive.cwasm")
        write_binary_override(writer, rel, cwasm)
        before_identity = clone_identity(entries, fixture_id)
        identity = clone_identity(entries, fixture_id)
        identity["cwasm_digest"] = cwasm_sha256
        identities_rel = fixture_rel("identities.json")
        write_matching_identities_override(writer, identities_rel, entry, identity)
        identities_sha256 = writer.written[identities_rel]["sha256"]
        facts["declared_cwasm_digest"] = identity["cwasm_digest"]
        overrides = {"cwasm_path": rel, "identities_path": identities_rel, "identity_record": identity}
        records = {
            "cwasm_path": file_substitution_provenance(entry, "cwasm_path", rel, cwasm_sha256),
            "identities_path": file_substitution_provenance(entry, "identities_path", identities_rel, identities_sha256),
            "identity_record": canonical_json_provenance(before_identity, identity),
        }
        return finish(overrides, records)

    if kind == "cwasm_missing":
        return finish(
            {"cwasm_path": None},
            {"cwasm_path": absent_override_provenance(entry, "cwasm_path")},
        )

    if kind == "cwasm_supplied_for_null_coordinate":
        donor = entries["c17-positive"]
        cwasm = repo_path(donor["cwasm_path"]).read_bytes()
        cwasm_sha256 = sha256_bytes(cwasm)
        rel = fixture_rel("donor.cwasm")
        write_binary_override(writer, rel, cwasm)
        return finish(
            {"cwasm_path": rel},
            {"cwasm_path": file_substitution_provenance(entry, "cwasm_path", rel, cwasm_sha256)},
        )

    if kind == "expected_abi_whitespace_mutation":
        original = repo_path(entry["expected_abi_path"]).read_bytes()
        mutated = original + b"\n"
        mutated_sha256 = sha256_bytes(mutated)
        rel = fixture_rel("expected_abi.json")
        write_binary_override(writer, rel, mutated)
        return finish(
            {"expected_abi_path": rel},
            {"expected_abi_path": file_substitution_provenance(entry, "expected_abi_path", rel, mutated_sha256)},
        )

    if kind == "missing_component_file":
        rel = fixture_rel("missing-component.wasm")
        return finish(
            {"component_path": rel},
            {"component_path": missing_file_override_provenance(entry, "component_path", rel)},
        )

    if kind == "malformed_descriptor_json":
        malformed = b'{"schema_version":'
        rel = fixture_rel("descriptor.malformed.json")
        write_binary_override(writer, rel, malformed)
        return finish(
            {"descriptor_path": rel},
            {"descriptor_path": file_substitution_provenance(entry, "descriptor_path", rel, sha256_bytes(malformed))},
        )

    if kind == "registry_duplicate_digest":
        mutation = {"kind": "duplicate_digest"}
        return finish(
            {"registry_mutation": mutation},
            {"registry_mutation": registry_mutation_provenance(entry, mutation)},
        )

    if kind == "registry_absolute_path":
        mutation = {"kind": "absolute_path", "field": "component_path", "path": "/etc/passwd"}
        return finish(
            {"registry_mutation": mutation},
            {"registry_mutation": registry_mutation_provenance(entry, mutation)},
        )

    if kind == "registry_parent_escape":
        mutation = {"kind": "parent_escape", "field": "component_path", "path": "v26/integration/evidence/../escaped-component.wasm"}
        return finish(
            {"registry_mutation": mutation},
            {"registry_mutation": registry_mutation_provenance(entry, mutation)},
        )

    if kind == "registry_symlink_escape":
        link_rel = fixture_rel("component-link.wasm")
        link_path = repo_path(link_rel)
        ensure_directory(link_path.parent)
        target = repo_path(entry["component_path"])
        if link_path.exists() or link_path.is_symlink():
            raise EvidenceWriteError("fixture-symlink", link_rel, "symlink path already exists")
        os.symlink(str(target), link_path)
        target_sha256, target_length = sha256_file(target)
        writer.record_symlink_manifest(link_rel, str(target), target_sha256, target_length, "fixture-symlink")
        facts["symlink"] = {"path": link_rel, "target": str(target)}
        mutation = {"kind": "symlink_escape", "field": "component_path", "path": link_rel}
        return finish(
            {"registry_mutation": mutation},
            {"registry_mutation": registry_mutation_provenance(entry, mutation)},
        )

    raise GateError(f"unknown override kind {kind}")


def make_run_id() -> str:
    now = time.time()
    stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime(now))
    fraction = int((now - int(now)) * 1_000_000)
    return f"integration-{stamp}-{os.getpid()}x{fraction:06d}"


def protected_paths(registry: dict[str, Any]) -> list[str]:
    fixed = [
        "docs/plans/v26-integration-observation-spike-plan-2026-12-07.md",
        INVESTIGATION_PATH,
        "docs/reviews/v26-integration-final-plan-review-2026-12-07.md",
        "v26/contracts/wit/fiber.wit",
        "v26/contracts/wit/README.md",
        "v26/contracts/schema/logical-schemas-v2.md",
        "v26/contracts/schema/0002_pgagent_wasm_catalog.sql",
        "v26/designs/pgwasm-1.0-engine-2026-12-03.md",
        "v26/designs/agent-foundation-postgres-pgwasm-2026-12-03.md",
        "v26/w2/pgrx/src/runtime_config.rs",
        "v26/w6/abi/expected_abi.json",
        "v26/w6/fixtures/identities.json",
        "v26/w6/fixtures/manifest.json",
        "v26/w6/corpus/manifest.json",
        "v26/w6/corpus/inputs/C04.bin",
        "v26/w6/corpus/inputs/C17.bin",
        "v26/w6/corpus/expected/C04.c17.bin",
        "v26/w6/corpus/expected/C04.cpp20.bin",
        str(REGISTRY_PATH),
        str(MATRIX_PATH),
        "v26/integration/run_checks.py",
    ]
    for base in (INTEGRATION / "vectors", INTEGRATION / "fixtures/artifacts/freshness-c17-linear-memory"):
        root = repo_path(base)
        if root.exists():
            fixed.extend(str(path.relative_to(ROOT)) for path in sorted(root.rglob("*")) if path.is_file() and not path.is_symlink())
    for entry in registry["entries"]:
        for key in ("identities_path", "descriptor_path", "expected_abi_path", "component_path", "cwasm_path"):
            value = entry.get(key)
            if isinstance(value, str):
                fixed.append(value)
    for path in sorted(repo_path(INTEGRATION / "host").glob("src/**/*.rs")) + sorted(repo_path(INTEGRATION / "host").glob("tests/*.rs")):
        fixed.append(str(path.relative_to(ROOT)))
    fixed.extend([str(INTEGRATION / "host/Cargo.toml"), str(INTEGRATION / "host/Cargo.lock")])
    # W6 host source and the frozen corpus are consumed by the offline build
    # and comparator, so they are protected inputs too (never target artifacts).
    fixed.extend(["v26/w6/host/Cargo.toml", "v26/w6/host/Cargo.lock"])
    for pattern_root, pattern in ((Path("v26/w6/host"), "src/**/*.rs"), (Path("v26/w6/corpus"), "inputs/*"), (Path("v26/w6/corpus"), "expected/*")):
        for path in sorted(repo_path(pattern_root).glob(pattern)):
            if path.is_file() and not path.is_symlink():
                fixed.append(str(path.relative_to(ROOT)))
    unique = sorted(set(fixed))
    missing = [path for path in unique if not repo_path(path).exists()]
    if missing:
        raise GateError(f"protected input missing: {missing[:5]}")
    return unique


def hash_protected_inputs(paths: list[str]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for rel in paths:
        digest, length = sha256_file(repo_path(rel))
        result[rel] = {"sha256": digest, "length_bytes": length}
    return result


def compare_protected(before: dict[str, Any], after: dict[str, Any]) -> list[str]:
    failures = []
    for path, before_record in before.items():
        if after.get(path) != before_record:
            failures.append(f"protected input changed: {path}")
    for path in after:
        if path not in before:
            failures.append(f"protected input appeared after start: {path}")
    return failures


def evaluate_cli_control(case: dict[str, Any], result: dict[str, Any]) -> tuple[str, list[str], dict[str, Any]]:
    control = case["control"]
    expected_exit = control["expected_exit"]
    failures: list[str] = []
    if result.get("exit_code") != expected_exit:
        failures.append(f"CLI exit {result.get('exit_code')} != {expected_exit}")
    stdout = result.get("stdout_bytes", b"")
    if stdout.strip():
        failures.append("CLI produced structured/stdout bytes for a failure control")
    facts = public_command_record(result)
    return ("pass" if not failures else "fail"), failures, facts


def write_case_evidence(writer: RunWriter, case: dict[str, Any], status: str, failures: list[str], facts: dict[str, Any], request: dict[str, Any] | None, response: dict[str, Any] | None) -> None:
    record = {
        "schema_version": SCHEMA_VERSION,
        "authorization_boundary": AUTHORIZATION_BOUNDARY,
        "case_id": case["case_id"],
        "matrix_rows": case["matrix_rows"],
        "execution_scope": case["execution_scope"],
        "vector_sha256": case["vector_sha256"],
        "expected": case["expected"],
        "status": status,
        "failures": failures,
        "facts": facts,
        "request": request,
        "response": response,
        "notes": case.get("notes", ""),
    }
    writer.write_json(f"cases/{case['case_id']}.json", record, "case")
    observation = {
        "schema_version": SCHEMA_VERSION,
        "case_id": case["case_id"],
        "matrix_rows": case["matrix_rows"],
        "execution_scope": case["execution_scope"],
        "vector_sha256": case["vector_sha256"],
        "status": status,
        "failure_count": len(failures),
        "expected_plane": case["expected"].get("plane"),
        "expected_stage": case["expected"].get("stage"),
        "expected_resource": case["expected"].get("resource"),
    }
    if response is not None:
        observation["actual"] = {
            "plane": response.get("outcome", {}).get("plane"),
            "stage": response.get("outcome", {}).get("stage"),
            "class": response.get("outcome", {}).get("class"),
            "resource": response.get("outcome", {}).get("resource"),
            "raw_guest_outcome": response.get("raw_guest_outcome"),
        }
    writer.append_observation(observation)


def execute_gate() -> int:
    if len(sys.argv) != 1:
        print("run_checks.py takes no arguments", file=sys.stderr)
        return 2

    run_id = make_run_id()
    env = sanitize_environment()
    build_scratch = repo_path(BUILD_ROOT)
    ensure_directory(build_scratch)
    target_dir = Path(tempfile.mkdtemp(prefix=f"target-{run_id}-", dir=str(build_scratch)))
    env["CARGO_TARGET_DIR"] = str(target_dir)
    commands: list[dict[str, Any]] = []
    writer_control_results: dict[str, dict[str, Any]] = {}
    cli_results: dict[str, dict[str, Any]] = {}
    case_statuses: dict[str, str] = {}
    incomplete_reasons: list[str] = []

    try:
        matrix = load_matrix()
        run_pre_guest_audit_self_checks()
        registry = load_registry()
        entries = registry_entries(registry)
        protected_list = protected_paths(registry)
        protected_before = hash_protected_inputs(protected_list)
        investigation = protected_before.get(INVESTIGATION_PATH, {})
        if investigation.get("sha256") != INVESTIGATION_SHA256:
            raise GateError("pinned investigation SHA-256 mismatch")
    except Exception as error:
        shutil.rmtree(target_dir, ignore_errors=True)
        print("RESULT INCOMPLETE")
        print(f"run_id={run_id}")
        print(f"error={error}", file=sys.stderr)
        return 1

    writer: RunWriter | None = None
    try:
        cargo_test = command_record(
            ["cargo", "test", "--offline", "--locked", "--manifest-path", str(HOST_MANIFEST)],
            ROOT,
            env,
            timeout_seconds=1800,
        )
        commands.append(public_command_record(cargo_test) | {"name": "cargo-test-offline"})
        if cargo_test.get("exit_code") != 0:
            incomplete_reasons.append("cargo test failed")

        cargo_build = command_record(
            ["cargo", "build", "--offline", "--locked", "--manifest-path", str(HOST_MANIFEST), "--bin", "v26_integration_observe"],
            ROOT,
            env,
            timeout_seconds=1800,
        )
        commands.append(public_command_record(cargo_build) | {"name": "cargo-build-offline"})
        if cargo_build.get("exit_code") != 0:
            incomplete_reasons.append("cargo build failed")
        binary = target_dir / "debug/v26_integration_observe"
        if not binary.exists():
            incomplete_reasons.append("v26_integration_observe binary missing")

        writer_control_results = run_writer_self_tests(build_scratch)

        evidence_root = repo_path(INTEGRATION / "evidence" / run_id)
        handoff_dir = repo_path(INTEGRATION / "handoff")
        writer = RunWriter(evidence_root, handoff_dir)
        writer.open_observations()
        override_root = f"v26/integration/evidence/{run_id}/fixtures"

        primary_cases = [case for case in matrix["cases"] if case["execution_scope"] == "primary_batch"]
        external_cases = [case for case in matrix["cases"] if case["execution_scope"] != "primary_batch"]
        harness_cases: list[dict[str, Any]] = []
        request_objects: dict[str, dict[str, Any]] = {}
        override_facts: dict[str, dict[str, Any]] = {}

        for case in primary_cases:
            request, raw_request = materialize_request(case, entries)
            request_objects[case["case_id"]] = request
            request_rel = f"{override_root}/requests/{case['case_id']}.json"
            writer.write_bytes(request_rel, raw_request, "fixture-request")
            override, facts, override_provenance = materialize_override(case, entries, writer, override_root)
            override_facts[case["case_id"]] = facts
            harness_case: dict[str, Any] = {
                "case_id": case["case_id"],
                "request_path": request_rel,
                "base_fixture_id": case["base_fixture_id"],
                "harness_only": True,
            }
            faults = case.get("harness_faults") or {}
            if override:
                harness_case["overrides"] = override
            if faults:
                harness_case["faults"] = faults
            if override or faults:
                provenance = {
                    "overrides": override_provenance if override else {},
                    "faults": faults_provenance(faults) if faults else {},
                }
                validate_provenance(provenance, override, faults)
                harness_case["provenance"] = provenance
            harness_cases.append(harness_case)

        harness_config = {
            "schema_version": HARNESS_CONFIG_SCHEMA,
            "run_id": run_id,
            "registry_path": str(REGISTRY_PATH),
            "override_root": override_root,
            "cases": harness_cases,
        }
        writer.write_json("harness-config.json", harness_config, "harness-config")

        batch_response: dict[str, Any] | None = None
        responses_by_id: dict[str, dict[str, Any]] = {}
        if binary.exists():
            batch_run = command_record([str(binary), "batch", "--harness-config", str(repo_path(INTEGRATION / "evidence" / run_id / "harness-config.json"))], ROOT, env, timeout_seconds=1800)
            commands.append(public_command_record(batch_run) | {"name": "primary-batch"})
            if batch_run.get("exit_code") != 0:
                incomplete_reasons.append("primary batch command failed")
            else:
                batch_response = load_json_bytes(batch_run["stdout_bytes"], "batch response")
                writer.write_json("batch-response.json", batch_response, "batch-response")
                responses_by_id = {case["case_id"]: case for case in batch_response.get("cases", [])}
        if batch_response is None:
            incomplete_reasons.append("primary batch response unavailable")

        for case in primary_cases:
            batch_case = responses_by_id.get(case["case_id"])
            if batch_case is None:
                status, failures, facts, response = "fail", ["missing from batch response"], {}, None
            else:
                response = batch_case["response"]
                status, failures, facts = evaluate_primary_case(case, batch_case, request_objects[case["case_id"]], responses_by_id)
                facts["override"] = override_facts.get(case["case_id"], {})
            case_statuses[case["case_id"]] = status
            write_case_evidence(writer, case, status, failures, facts, request_objects[case["case_id"]], response)

        # CLI controls are separate one-request processes and never join ENG01.
        cli_control_cases = [case for case in external_cases if case["execution_scope"] == "cli_control"]
        if binary.exists():
            cli_fixture_dir = repo_path(override_root) / "cli"
            ensure_directory(cli_fixture_dir)
            malformed_rel = f"{override_root}/cli/malformed.json"
            invalid_utf8_rel = f"{override_root}/cli/invalid-utf8.json"
            writer.write_bytes(malformed_rel, b'{"schema_version":', "fixture-cli")
            writer.write_bytes(invalid_utf8_rel, b'\xff\xfe\x00', "fixture-cli")
            duplicate_top_rel = f"{override_root}/cli/duplicate-top.json"
            duplicate_budget_rel = f"{override_root}/cli/duplicate-budget.json"
            duplicate_capability_rel = f"{override_root}/cli/duplicate-capability.json"
            writer.write_bytes(duplicate_top_rel, b'{"schema_version":"x","schema_version":"x"}', "fixture-cli")
            writer.write_bytes(duplicate_budget_rel, b'{"budget_context":{"fuel_limit":1,"fuel_limit":1}}', "fixture-cli")
            writer.write_bytes(duplicate_capability_rel, b'{"capability_context":{"kind":"offline_empty_capability_set_v1","grants":[],"grants":[]}}', "fixture-cli")
            cli03_request_rel = f"{override_root}/cli/cli03-request.json"
            cli03_request, cli03_raw = materialize_request(primary_cases[0], entries)
            writer.write_bytes(cli03_request_rel, cli03_raw, "fixture-cli")
            cli03_config_rel = f"{override_root}/cli/cli03-harness.json"
            cli03_faults = {"runtime_initialization_failure": "CLI03 injected pre-response runtime initialization failure"}
            cli03_provenance = {"overrides": {}, "faults": faults_provenance(cli03_faults)}
            validate_provenance(cli03_provenance, None, cli03_faults)
            cli03_config = {
                "schema_version": HARNESS_CONFIG_SCHEMA,
                "run_id": run_id,
                "registry_path": str(REGISTRY_PATH),
                "override_root": override_root,
                "cases": [{"case_id": "CLI03", "request_path": cli03_request_rel, "base_fixture_id": "c17-positive", "harness_only": True, "faults": cli03_faults, "provenance": cli03_provenance}],
            }
            writer.write_json(cli03_config_rel, cli03_config, "fixture-cli")
            path_by_variant = {
                "malformed_json": malformed_rel,
                "invalid_utf8": invalid_utf8_rel,
                "unreadable_request": f"{override_root}/cli/not-present.json",
                "duplicate_top_level": duplicate_top_rel,
                "duplicate_budget_context": duplicate_budget_rel,
                "duplicate_capability_context": duplicate_capability_rel,
            }
            for case in cli_control_cases:
                control = case["control"]
                if control["type"] == "cli_input_failure":
                    argv = [str(binary), "request", "--request", path_by_variant[control["variant"]], "--registry", str(REGISTRY_PATH)]
                elif control["type"] == "cli_runtime_initialization_failure":
                    argv = [str(binary), "request", "--harness-config", cli03_config_rel, "--case-id", "CLI03"]
                elif control["type"] == "cli_raw_option":
                    argv = [str(binary), "request", "--raw"]
                else:
                    raise GateError(f"unknown CLI control {control['type']}")
                result = command_record(argv, ROOT, env, timeout_seconds=120)
                cli_results[case["case_id"]] = result
                commands.append(public_command_record(result) | {"name": case["case_id"]})

        # Evaluate and record every non-primary inventory case exactly once.
        for case in external_cases:
            status = "fail"
            failures: list[str] = []
            facts: dict[str, Any] = {}
            control = case.get("control") or {}
            ctype = control.get("type")
            if case["execution_scope"] == "cli_control":
                result = cli_results.get(case["case_id"], {})
                status, failures, facts = evaluate_cli_control(case, result)
            elif ctype == "engine_accounting":
                failures = evaluate_engine_accounting(batch_response or {}, primary_cases) if batch_response else ["batch unavailable"]
                facts = {"engine_new_count": (batch_response or {}).get("engine_new_count"), "primary_case_count": len(primary_cases)}
                status = "pass" if not failures else "fail"
            elif ctype == "pre_guest_audit":
                failures = evaluate_pre_guest_audit(matrix["cases"], responses_by_id) if batch_response else ["batch unavailable"]
                facts = {"pre_guest_case_count": sum(1 for item in matrix["cases"] if item.get("pre_guest") and item.get("execution_scope") == "primary_batch")}
                status = "pass" if not failures else "fail"
            elif ctype == "empty_output_zero_cap":
                failures, facts = filtered_cargo_test(P18_EMPTY_OUTPUT_ZERO_CAP_TEST, env, commands, case["case_id"])
                facts.update({"unit_control": True, "same_engine_batch_claim": False, "primary_batch_member": False})
                status = "pass" if not failures else "fail"
            elif ctype == "w6_supplied_fresh_byte_compare_source":
                ordered, facts = evaluate_s01_source()
                if not ordered:
                    failures.append("W6 supplied/fresh cwasm byte comparison is not ordered before deserialize")
                status = "not_applicable" if not failures else "fail"
            elif ctype == "host_known_reuse_test":
                test_name = control["test_name"]
                failures, facts = filtered_cargo_test(test_name, env, commands, case["case_id"])
                negative_control_label = control.get("negative_control_label")
                facts["negative_control_label"] = negative_control_label
                if negative_control_label != NEGATIVE_CONTROL_LABEL:
                    failures.append("known-reuse control negative-control label is missing or incorrect")
                    facts["result"] = "fail"
                status = "pass" if not failures else "fail"
            elif case["execution_scope"] == "writer_control":
                result = writer_control_results.get(case["case_id"], {})
                status = result.get("status", "fail")
                facts = result.get("details", {})
                if status != "pass":
                    failures.append("writer control failed")
            else:
                failures.append(f"unimplemented external control type {ctype}")
            case_statuses[case["case_id"]] = status
            write_case_evidence(writer, case, status, failures, facts, None, None)

        protected_after = hash_protected_inputs(protected_list)
        protected_failures = compare_protected(protected_before, protected_after)
        protected_doc = {
            "schema_version": SCHEMA_VERSION,
            "before": protected_before,
            "after": protected_after,
            "stable": not protected_failures,
            "failures": protected_failures,
        }
        writer.write_json("protected-inputs.json", protected_doc, "protected-inputs")

        failed_cases = sorted(case_id for case_id, status in case_statuses.items() if status == "fail")
        missing_cases = sorted(set(case["case_id"] for case in matrix["cases"]) - set(case_statuses))
        not_applicable = sorted(case_id for case_id, status in case_statuses.items() if status == "not_applicable")
        passed_cases = sorted(case_id for case_id, status in case_statuses.items() if status == "pass")
        green = not incomplete_reasons and not failed_cases and not missing_cases and not protected_failures

        harness_log = {
            "schema_version": SCHEMA_VERSION,
            "authorization_boundary": AUTHORIZATION_BOUNDARY,
            "run_id": run_id,
            "commands": commands,
            "cargo_target_dir": str(target_dir),
            "inventory": {
                "expanded_total": len(matrix["cases"]),
                "primary_batch": len(primary_cases),
                "outside_primary_batch": len(external_cases),
                "by_scope": matrix["expected_counts"]["by_scope"],
                "passed": len(passed_cases),
                "failed": len(failed_cases),
                "missing": len(missing_cases),
                "not_applicable": len(not_applicable),
            },
            "writer_self_test": {"disposable_root_pattern": str(build_scratch / "writer-selftest-*"), "results": writer_control_results},
            "comparator_self_test": {"case_id": "V26-INT-P17", "status": case_statuses.get("V26-INT-P17")},
            "incomplete_reasons": incomplete_reasons,
        }
        fixture_files = [
            {"path": key, **record}
            for key, record in sorted(writer.written.items())
            if key.startswith(override_root + "/")
        ]
        fixture_files.extend(
            record
            for key, record in sorted(writer.manifest_extras.items())
            if key.startswith(override_root + "/")
        )
        fixture_files.sort(key=lambda record: record["path"])
        fixture_manifest = {
            "schema_version": SCHEMA_VERSION,
            "authorization_boundary": AUTHORIZATION_BOUNDARY,
            "run_id": run_id,
            "override_root": override_root,
            "files": fixture_files,
        }
        writer.write_json("fixtures/manifest.json", fixture_manifest, "fixture-manifest")
        writer.write_json("harness-log.json", harness_log, "harness-log")

        summary = {
            "schema_version": SCHEMA_VERSION,
            "authorization_boundary": AUTHORIZATION_BOUNDARY,
            "run_id": run_id,
            "result": "PASS" if green else "INCOMPLETE",
            "result_token": RESULT_TOKEN if green else None,
            "production_authorized": False,
            "w7_created": False,
            "upstream_open_gaps": UPSTREAM_OPEN_GAPS,
            "integration_open_gaps": INTEGRATION_OPEN_GAPS,
            "source_investigation": {"path": INVESTIGATION_PATH, "sha256": INVESTIGATION_SHA256},
            "w6_baseline": {"commit": W6_BASELINE_COMMIT, "run_id": W6_BASELINE_RUN},
            "vector_matrix_sha256": sha256_file(repo_path(MATRIX_PATH))[0],
            "registry_sha256": sha256_file(repo_path(REGISTRY_PATH))[0],
            "integration_source_hashes": {
                path: record
                for path, record in sorted(protected_after.items())
                if path == "v26/integration/run_checks.py"
                or path.startswith("v26/integration/host/")
                or path.startswith("v26/integration/vectors/")
            },
            "counts": harness_log["inventory"],
            "cases": {"passed": passed_cases, "failed": failed_cases, "missing": missing_cases, "not_applicable": not_applicable},
            "not_applicable_reasons": {"V26-INT-S01": "source-only defense-in-depth inspection; no reachable dynamic case fabricated"},
            "protected_inputs_stable": not protected_failures,
            "incomplete_reasons": incomplete_reasons + protected_failures,
        }
        writer.write_json("summary.json", summary, "summary")
        writer.close()

        if not green:
            print("RESULT INCOMPLETE")
            print(f"run_id={run_id}")
            return 1

        handoff = {
            "schema_version": "v26-integration-green-handoff-v1",
            "authorization_boundary": AUTHORIZATION_BOUNDARY,
            "run_id": run_id,
            "status": "gate_green_pending_independent_review",
            "summary_sha256": sha256_file(evidence_root / "summary.json")[0],
            "upstream_open_gaps": UPSTREAM_OPEN_GAPS,
            "integration_open_gaps": INTEGRATION_OPEN_GAPS,
            "production_authorized": False,
            "w7_created": False,
        }
        writer.write_handoff(run_id, handoff)
        print("RESULT PASS")
        print(f"result_token={RESULT_TOKEN}")
        print(f"run_id={run_id}")
        return 0
    except Exception as error:
        if writer is not None:
            try:
                writer.close()
            except Exception:
                pass
        print("RESULT INCOMPLETE")
        print(f"run_id={run_id}")
        print(f"error={error}", file=sys.stderr)
        return 1
    finally:
        # Only the disposable integration-local target and writer self-test
        # scratch created for this run are removed.  Evidence is never deleted.
        shutil.rmtree(target_dir, ignore_errors=True)


def main() -> int:
    return execute_gate()


if __name__ == "__main__":
    raise SystemExit(main())
