"""Command, JSON, matrix, and protected-input helpers for the W7 gate."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import subprocess
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]


class GateError(RuntimeError):
    pass


def _no_duplicates(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key, value in pairs:
        if key in out:
            raise GateError(f"duplicate JSON member: {key}")
        out[key] = value
    return out


def load_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=_no_duplicates)
    except FileNotFoundError as exc:
        raise GateError(f"missing JSON file: {path}") from exc
    except json.JSONDecodeError as exc:
        raise GateError(f"invalid JSON in {path}: {exc}") from exc


def canonical_json_bytes(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run_command(argv: list[str], *, cwd: Path = REPO_ROOT, env: dict[str, str] | None = None, timeout: int = 600, stdin: bytes | None = None) -> dict[str, Any]:
    actual_env = os.environ.copy()
    actual_env.update({"UV_OFFLINE": "1", "UV_PYTHON_DOWNLOADS": "never", "CARGO_NET_OFFLINE": "true", "RUSTUP_AUTO_INSTALL": "0"})
    if env:
        actual_env.update(env)
    try:
        proc = subprocess.run(argv, cwd=cwd, env=actual_env, input=stdin, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout, check=False)
    except subprocess.TimeoutExpired as exc:
        raise GateError(f"command timed out after {timeout}s: {argv}") from exc
    return {
        "argv": argv,
        "cwd": str(cwd),
        "exit_code": proc.returncode,
        "stdout": proc.stdout.decode("utf-8", errors="replace"),
        "stderr": proc.stderr.decode("utf-8", errors="replace"),
    }


def require_ok(record: dict[str, Any], label: str) -> None:
    if record["exit_code"] != 0:
        raise GateError(f"{label} failed exit {record['exit_code']}: {record['stderr'][-1200:]}")


def protected_input_hashes(paths: list[Path]) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for path in paths:
        resolved = path.resolve()
        try:
            rel = resolved.relative_to(REPO_ROOT)
        except ValueError as exc:
            raise GateError(f"protected input outside repository: {path}") from exc
        out[str(rel)] = {"sha256": sha256_file(resolved), "length_bytes": resolved.stat().st_size}
    return out


def assert_protected_inputs_stable(before: dict[str, dict[str, Any]], paths: list[Path]) -> None:
    after = protected_input_hashes(paths)
    if before != after:
        raise GateError("protected inputs changed during gate")
