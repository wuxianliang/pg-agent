"""Fixed TestManifest and verification wire models (§13.1)."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any, Iterable

from ..domain.canonical import content_hash
from ..domain.errors import CogcodeError, ErrorCode
from ..domain.fourstate import FourState
from ..domain.ids import run_key as compute_run_key, validate_relative_path

__all__ = [
    "TestEntry",
    "TestManifest",
    "VerificationStatus",
    "VerificationCase",
    "VerificationResultBundle",
    "behavior_status",
]

_HEX64 = re.compile(r"^[0-9a-f]{64}$")


def _err(message: str, path: str = "$") -> CogcodeError:
    return CogcodeError(ErrorCode.INVALID_REQUEST, message, path=path)


class VerificationStatus(StrEnum):
    PASSED = "passed"
    FAILED = "failed"
    INTERRUPTED = "interrupted"
    RUNNER_ERROR = "runner_error"
    NO_TESTS = "no_tests"
    TIMEOUT = "timeout"


@dataclass(frozen=True)
class TestEntry:
    testcase_id: str
    contract_keys: tuple[str, ...] = ()
    required: bool = True
    path: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.testcase_id, str) or not self.testcase_id:
            raise _err("empty testcase_id", "$.entries.testcase_id")
        if not isinstance(self.contract_keys, (list, tuple)):
            raise _err("contract_keys must be a list", "$.entries.contract_keys")
        object.__setattr__(self, "contract_keys", tuple(self.contract_keys))
        if self.path is not None:
            try:
                validate_relative_path(self.path, path="$.entries.path")
            except ValueError as exc:
                raise _err(str(exc), "$.entries.path") from None

    def to_dict(self) -> dict[str, Any]:
        result = {"testcase_id": self.testcase_id,
                  "contract_keys": list(self.contract_keys),
                  "required": self.required}
        if self.path is not None:
            result["path"] = self.path
        return result

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "TestEntry":
        if not isinstance(raw, dict):
            raise _err("test entry must be an object", "$.entries")
        return cls(testcase_id=raw.get("testcase_id"),
                   contract_keys=tuple(raw.get("contract_keys") or ()),
                   required=bool(raw.get("required", True)),
                   path=raw.get("path"))


@dataclass(frozen=True)
class TestManifest:
    snapshot_hash: str
    test_paths: tuple[str, ...]
    entries: tuple[TestEntry, ...]
    dependency_lock_sha256: str | None
    runner_config_hash: str
    reuse_policy: str = "strict"
    schema_version: int = 1

    def __post_init__(self) -> None:
        if self.schema_version != 1:
            raise _err("unsupported schema_version", "$.schema_version")
        if not _HEX64.fullmatch(self.snapshot_hash or ""):
            raise _err("invalid snapshot_hash", "$.snapshot_hash")
        if not _HEX64.fullmatch(self.runner_config_hash or ""):
            raise _err("invalid runner_config_hash", "$.runner_config_hash")
        if self.dependency_lock_sha256 is not None and not _HEX64.fullmatch(
                self.dependency_lock_sha256):
            raise _err("invalid dependency_lock_sha256",
                       "$.dependency_lock_sha256")
        object.__setattr__(self, "test_paths", tuple(self.test_paths))
        if not self.test_paths:
            raise _err("test_paths is empty", "$.test_paths")
        for path in self.test_paths:
            try:
                validate_relative_path(path, path="$.test_paths")
            except ValueError as exc:
                raise _err(str(exc), "$.test_paths") from None
        object.__setattr__(self, "entries", tuple(self.entries))
        if not all(isinstance(item, TestEntry) for item in self.entries):
            raise _err("entries must be TestEntry objects", "$.entries")
        ids = [item.testcase_id for item in self.entries]
        if len(set(ids)) != len(ids):
            raise _err("duplicate testcase_id", "$.entries")
        if self.reuse_policy not in ("strict", "none"):
            raise _err("invalid reuse_policy", "$.reuse_policy")

    @property
    def required_testcase_ids(self) -> tuple[str, ...]:
        return tuple(sorted(item.testcase_id for item in self.entries
                            if item.required))

    @property
    def required_contract_keys(self) -> frozenset[str]:
        return frozenset(key for item in self.entries if item.required
                         for key in item.contract_keys)

    def contract_map(self) -> dict[str, tuple[str, ...]]:
        return {item.testcase_id: item.contract_keys for item in self.entries}

    def content(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "snapshot_hash": self.snapshot_hash,
            "test_paths": list(self.test_paths),
            "entries": [item.to_dict() for item in self.entries],
            "dependency_lock_sha256": self.dependency_lock_sha256,
            "runner_config_hash": self.runner_config_hash,
            "reuse_policy": self.reuse_policy,
        }

    @property
    def test_manifest_sha256(self) -> str:
        return content_hash(self.content())

    def run_key(self, *, snapshot_hash: str | None = None,
                config_hash: str | None = None) -> str:
        return compute_run_key(snapshot_hash or self.snapshot_hash,
                               "verification",
                               config_hash or self.runner_config_hash)

    def to_dict(self) -> dict[str, Any]:
        payload = self.content()
        payload["test_manifest_sha256"] = self.test_manifest_sha256
        return payload

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "TestManifest":
        if not isinstance(raw, dict):
            raise _err("manifest must be an object", "$")
        return cls(
            snapshot_hash=raw.get("snapshot_hash"),
            test_paths=tuple(raw.get("test_paths") or ()),
            entries=tuple(TestEntry.from_dict(item)
                          for item in raw.get("entries") or ()),
            dependency_lock_sha256=raw.get("dependency_lock_sha256"),
            runner_config_hash=raw.get("runner_config_hash"),
            reuse_policy=raw.get("reuse_policy", "strict"),
            schema_version=int(raw.get("schema_version", 1)),
        )


@dataclass(frozen=True)
class VerificationCase:
    testcase_id: str
    status: str
    duration_ms: float
    contract_ids: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if self.status not in ("passed", "failed", "error", "skipped"):
            raise _err("invalid case status", "$.cases.status")
        if not isinstance(self.testcase_id, str) or not self.testcase_id:
            raise _err("empty case id", "$.cases.testcase_id")
        object.__setattr__(self, "contract_ids", tuple(self.contract_ids))

    def to_dict(self) -> dict[str, Any]:
        return {"testcase_id": self.testcase_id, "status": self.status,
                "duration_ms": self.duration_ms,
                "contract_ids": list(self.contract_ids)}


@dataclass(frozen=True)
class VerificationResultBundle:
    verification_run_id: str
    run_key: str
    snapshot_id: str
    snapshot_hash: str
    config_hash: str
    test_manifest_sha256: str
    runner: dict[str, Any]
    exit_code: int | None
    status: VerificationStatus
    junit_xml_sha256: str | None
    stdout_sha256: str
    stderr_sha256: str
    cases: tuple[VerificationCase, ...]
    environment: dict[str, Any]
    truncated: bool = False
    diagnostics: tuple[dict[str, Any], ...] = ()
    schema_version: int = 1

    def content(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "verification_run_id": self.verification_run_id,
            "run_key": self.run_key,
            "snapshot_id": self.snapshot_id,
            "snapshot_hash": self.snapshot_hash,
            "config_hash": self.config_hash,
            "test_manifest_sha256": self.test_manifest_sha256,
            "runner": self.runner,
            "exit_code": self.exit_code,
            "status": self.status.value,
            "junit_xml_sha256": self.junit_xml_sha256,
            "stdout_sha256": self.stdout_sha256,
            "stderr_sha256": self.stderr_sha256,
            "cases": [item.to_dict() for item in self.cases],
            "environment": self.environment,
            "truncated": self.truncated,
            "diagnostics": list(self.diagnostics),
        }

    @property
    def bundle_sha256(self) -> str:
        return content_hash(self.content())

    def to_dict(self) -> dict[str, Any]:
        payload = self.content()
        payload["bundle_sha256"] = self.bundle_sha256
        return payload


def behavior_status(bundle: VerificationResultBundle,
                    manifest: TestManifest) -> FourState:
    if bundle.status in (VerificationStatus.RUNNER_ERROR,
                         VerificationStatus.TIMEOUT,
                         VerificationStatus.INTERRUPTED,
                         VerificationStatus.NO_TESTS):
        return FourState.UNKNOWN
    if bundle.exit_code != 0:
        return FourState.FAIL
    cases = {case.testcase_id: case for case in bundle.cases}
    required_ids = manifest.required_testcase_ids
    if any(key not in cases for key in required_ids):
        return FourState.UNKNOWN
    required = [cases[key] for key in required_ids]
    if any(case.status != "passed" for case in required):
        return FourState.FAIL
    covered = {contract for case in required for contract in case.contract_ids}
    if not manifest.required_contract_keys <= covered:
        return FourState.UNKNOWN
    return FourState.PASS
