"""Fixed pytest runner and bounded result capture (§13.1-13.2)."""
from __future__ import annotations

import hashlib
import os
import platform
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path
from typing import Any

from ..domain.errors import CogcodeError, ErrorCode
from .junit import junit_sha256, parse_junit
from .manifest import (
    TestManifest, VerificationResultBundle, VerificationStatus,
)

__all__ = ["PytestRunner", "RunnerConfig"]

_SAFE_ENV = ("PATH", "HOME", "LANG", "LC_ALL", "TMPDIR", "TEMP", "TMP",
             "SYSTEMROOT")


class RunnerConfig:
    """Fixed runner configuration; model text never selects argv or env."""

    def __init__(self, *, timeout_s: float = 60.0,
                 max_output_bytes: int = 1_000_000,
                 python_executable: str | None = None):
        if not 0 < timeout_s <= 600:
            raise ValueError("timeout_s")
        if not 1024 <= max_output_bytes <= 16 * 1024 * 1024:
            raise ValueError("max_output_bytes")
        self.timeout_s = float(timeout_s)
        self.max_output_bytes = int(max_output_bytes)
        self.python_executable = python_executable or sys.executable

    def to_dict(self) -> dict[str, Any]:
        return {"kind": "pytest", "timeout_s": self.timeout_s,
                "max_output_bytes": self.max_output_bytes}


def _safe_environment() -> dict[str, str]:
    env = {key: os.environ[key] for key in _SAFE_ENV if key in os.environ}
    # No provider key, PG credential, proxy or user-site import path.
    env["PYTHONNOUSERSITE"] = "1"
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTEST_DISABLE_PLUGIN_AUTOLOAD"] = "1"
    return env


def _sha(data: bytes | None) -> str:
    return hashlib.sha256(data or b"").hexdigest()


class PytestRunner:
    def __init__(self, config: RunnerConfig | None = None):
        self.config = config or RunnerConfig()

    def run(self, workspace: str | Path, manifest: TestManifest, *,
            verification_run_id: str | None = None,
            snapshot_id: str | None = None,
            config_hash: str | None = None) -> VerificationResultBundle:
        root = Path(workspace)
        if not root.is_dir():
            raise CogcodeError(ErrorCode.SANDBOX_FAILURE,
                               "verification workspace unavailable",
                               path=str(workspace))
        if snapshot_id is None:
            raise CogcodeError(ErrorCode.INVALID_REQUEST,
                               "snapshot_id is required")
        run_id = (str(uuid.UUID(verification_run_id))
                  if verification_run_id else str(uuid.uuid4()))
        config_hash = config_hash or manifest.runner_config_hash
        run_key = manifest.run_key(snapshot_hash=manifest.snapshot_hash,
                                   config_hash=config_hash)
        output_dir = Path(tempfile.mkdtemp(prefix="cogcode-junit-"))
        junit_path = output_dir / "junit.xml"
        argv = [
            self.config.python_executable, "-m", "pytest", "-q", "-s",
            "-p", "no:cacheprovider",
            f"--junitxml={junit_path}",
            *manifest.test_paths,
        ]
        diagnostics: list[dict[str, Any]] = []
        status: VerificationStatus
        exit_code: int | None
        stdout = b""
        stderr = b""
        try:
            completed = subprocess.run(
                argv, cwd=str(root), env=_safe_environment(),
                stdin=subprocess.DEVNULL, capture_output=True,
                timeout=self.config.timeout_s, check=False,
            )
            stdout = completed.stdout or b""
            stderr = completed.stderr or b""
            exit_code = completed.returncode
            status = _status_for(exit_code)
        except subprocess.TimeoutExpired as exc:
            stdout = exc.stdout or b""
            stderr = exc.stderr or b""
            exit_code = None
            status = VerificationStatus.TIMEOUT
            diagnostics.append({"code": "timeout",
                                "timeout_s": self.config.timeout_s})
        finally:
            pass
        xml_bytes = b""
        if junit_path.exists():
            xml_bytes = junit_path.read_bytes()
        else:
            diagnostics.append({"code": "junit_missing"})
            if status is VerificationStatus.PASSED:
                status = VerificationStatus.RUNNER_ERROR
        cases = ()
        if xml_bytes:
            try:
                cases = parse_junit(xml_bytes, manifest.contract_map(), root)
            except CogcodeError as exc:
                diagnostics.append({"code": "junit_invalid",
                                    "reason": exc.message})
                status = VerificationStatus.RUNNER_ERROR
        truncated = (len(stdout) > self.config.max_output_bytes
                     or len(stderr) > self.config.max_output_bytes)
        bundle = VerificationResultBundle(
            verification_run_id=run_id,
            run_key=run_key,
            snapshot_id=str(uuid.UUID(str(snapshot_id))),
            snapshot_hash=manifest.snapshot_hash,
            config_hash=config_hash,
            test_manifest_sha256=manifest.test_manifest_sha256,
            runner={
                "kind": "pytest",
                "python": platform.python_version(),
                "argv": ["python", "-m", "pytest", "-q", "-s",
                         "-p", "no:cacheprovider", *manifest.test_paths],
                "timeout_s": self.config.timeout_s,
            },
            exit_code=exit_code,
            status=status,
            junit_xml_sha256=(junit_sha256(xml_bytes) if xml_bytes else None),
            stdout_sha256=_sha(stdout),
            stderr_sha256=_sha(stderr),
            cases=cases,
            environment={
                "python": platform.python_version(),
                "platform": platform.platform(),
                "dependency_lock_sha256": manifest.dependency_lock_sha256,
            },
            truncated=truncated,
            diagnostics=tuple(diagnostics),
        )
        try:
            junit_path.unlink(missing_ok=True)
        finally:
            try:
                output_dir.rmdir()
            except OSError:
                pass
        return bundle


def _status_for(exit_code: int | None) -> VerificationStatus:
    if exit_code is None:
        return VerificationStatus.TIMEOUT
    if exit_code < 0:
        return VerificationStatus.INTERRUPTED
    return {
        0: VerificationStatus.PASSED,
        1: VerificationStatus.FAILED,
        2: VerificationStatus.INTERRUPTED,
        3: VerificationStatus.RUNNER_ERROR,
        4: VerificationStatus.RUNNER_ERROR,
        5: VerificationStatus.NO_TESTS,
    }.get(exit_code, VerificationStatus.RUNNER_ERROR)
