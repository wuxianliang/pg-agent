"""Trusted-root process admission for the V29 native executor.

The admission decision itself lives in Rust (`process_security.rs`): canonicalization,
ownership, mode and the replace-after-verify check all happen there. This module is
only the interpretation layer — it turns a refusal code into a typed refusal and never
falls back to a less strict mode.
"""
from __future__ import annotations

import ctypes
import os
from dataclasses import dataclass
from pathlib import Path

from v29.exec import native

ADMITTED = "admitted"


@dataclass(frozen=True)
class Admission:
    admitted: bool
    code: str
    path: str = ""

    @property
    def refused(self) -> bool:
        return not self.admitted


class TrustedRoots:
    """The set of admin-owned roots a script may be executed from."""

    def __init__(self, roots: list[tuple[str, int]]) -> None:
        self._roots = roots

    @classmethod
    def from_paths(cls, paths: list[str], owner_uid: int | None = None) -> "TrustedRoots":
        uid = os.getuid() if owner_uid is None else owner_uid
        return cls([(str(Path(path)), uid) for path in paths])

    def encoded(self) -> bytes:
        return "\n".join(f"{path}\t{uid}" for path, uid in self._roots).encode()


def admit(script: str | os.PathLike[str], roots: TrustedRoots) -> Admission:
    """Ask the native layer whether this script may be executed."""
    library = native._library()
    library.v29_process_admit.restype = ctypes.c_int64
    library.v29_process_admit.argtypes = [
        ctypes.c_char_p, ctypes.c_size_t, ctypes.c_char_p, ctypes.c_size_t,
        ctypes.c_void_p, ctypes.c_size_t]
    path = str(script).encode()
    encoded_roots = roots.encoded()
    buffer = ctypes.create_string_buffer(64)
    code = library.v29_process_admit(path, len(path), encoded_roots, len(encoded_roots),
                                     buffer, len(buffer))
    return Admission(admitted=int(code) == 0,
                     code=buffer.value.decode("utf-8", "replace") or "refused",
                     path=str(script))


def require_admitted(script: str | os.PathLike[str], roots: TrustedRoots) -> Admission:
    decision = admit(script, roots)
    if decision.refused:
        raise PermissionError(f"script refused: {decision.code} ({decision.path})")
    return decision

# ---------------------------------------------------------------------------
# GC-06 process-invocation construction helpers.
#
# These helpers only construct exact strict-JSON/digest inputs. They never spawn a
# process themselves; execution remains inside the native vendored ProcessInvokeExecutor.
# ---------------------------------------------------------------------------

import hashlib
import json

FIXED_CHILD_PATH = "/usr/bin:/bin"
DESCRIPTOR_DOMAIN = b"v25.process.descriptor.v1\0"
ARTIFACT_DOMAIN = b"v25.process.artifact.v1\0"
RUNTIME_DOMAIN = b"v25.process.runtime.v1\0"
INPUT_DOMAIN = b"v25.input.v1\0"


def canonical_json_bytes(value) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def domain_sha256(domain: bytes, payload: bytes) -> str:
    return hashlib.sha256(domain + payload).hexdigest()


def process_descriptor_digest(descriptor: dict) -> str:
    return domain_sha256(DESCRIPTOR_DOMAIN, canonical_json_bytes(descriptor))


def process_artifact_digest(artifact_bytes: bytes) -> str:
    return domain_sha256(ARTIFACT_DOMAIN, artifact_bytes)


def process_runtime_identity(argv0: str, artifact_mode: str = "script") -> dict:
    canonical_argv0 = str(Path(argv0).resolve())
    argv0_sha256 = hashlib.sha256(Path(canonical_argv0).read_bytes()).hexdigest()
    return {
        "artifact_mode": artifact_mode,
        "argv0": canonical_argv0,
        "argv0_sha256": argv0_sha256,
        "schema_version": "v25-process-runtime-identity-v1",
    }


def process_runtime_digest(argv0: str, artifact_mode: str = "script") -> str:
    return domain_sha256(RUNTIME_DOMAIN, canonical_json_bytes(process_runtime_identity(argv0, artifact_mode)))


def invoke_request_wire(descriptor: dict, reservation: str, args: dict) -> bytes:
    frame = {
        "args": args,
        "operation": "invoke",
        "reservation": reservation,
        "tool": descriptor["tool"],
        "v": 2,
    }
    return canonical_json_bytes(frame) + b"\n"


def process_input_bytes_sha256(wire: bytes) -> str:
    return domain_sha256(INPUT_DOMAIN, wire)


def make_process_descriptor(*, artifact_path: str, argv0: str, cwd: str, approval_id: str,
                            tool: str, timeout_ms: int = 350, stdout_bytes: int = 64 * 1024,
                            stderr_bytes: int = 16 * 1024, max_action_deadline_ms: int = 300,
                            cleanup_margin_ms: int = 300, env: dict | None = None,
                            args_properties: dict | None = None) -> dict:
    """Build the exact canonical v25-process-descriptor-v1 object used by tests/tools."""
    child_env = {"LANG": "C", "PATH": FIXED_CHILD_PATH, "PYTHONIOENCODING": "utf-8"}
    if env:
        child_env.update(env)
    properties = {"input": "any"}
    if args_properties:
        properties.update(args_properties)
    return {
        "approval_id": approval_id,
        "args_schema": {
            "properties": properties,
            "required": ["input"],
            "schema_version": "v25-args-schema-v1",
        },
        "artifact_mode": "script",
        "artifact_path": str(Path(artifact_path).resolve()),
        "argv0": str(Path(argv0).resolve()),
        "cwd": str(Path(cwd).resolve()),
        "env": child_env,
        "limits": {
            "cleanup_margin_ms": int(cleanup_margin_ms),
            "max_action_deadline_ms": int(max_action_deadline_ms),
            "stderr_bytes": int(stderr_bytes),
            "stdout_bytes": int(stdout_bytes),
            "timeout_ms": int(timeout_ms),
        },
        "profile": "v25-process-invoke-v1",
        "resource": {"fd_policy": "stdio_only", "process_group": "new"},
        "retry_policy": {
            "automatic_retry": "forbidden",
            "new_attempt": "requires_new_policy_commit",
            "schema_version": "v25-retry-policy-v1",
        },
        "schema_version": "v25-process-descriptor-v1",
        "tool": tool,
    }


def make_process_invocation(descriptor: dict, args: dict) -> dict:
    return json.loads(json.dumps({"args": args, "descriptor": descriptor}))


def attach_process_invocation(obligation_envelope: dict, invocation: dict) -> dict:
    envelope = json.loads(json.dumps(obligation_envelope))
    envelope["payload"]["process_invocation"] = json.loads(json.dumps(invocation))
    return envelope


def bind_process_record(record: dict, descriptor: dict, artifact_bytes: bytes, args: dict) -> dict:
    """Return a copy of `record` whose artifact/input digests bind this exact invocation."""
    bound = json.loads(json.dumps(record))
    reservation = f"v25:{record['execution_id']}:{record['attempt']}"
    wire = invoke_request_wire(descriptor, reservation, args)
    bound["artifact_ref"].update({
        "artifact_digest": process_artifact_digest(artifact_bytes),
        "artifact_mode": "script",
        "approval_id": descriptor["approval_id"],
        "descriptor_digest": process_descriptor_digest(descriptor),
        "runtime_digest": process_runtime_digest(descriptor["argv0"], "script"),
    })
    bound["input_bytes_sha256"] = process_input_bytes_sha256(wire)
    return bound


def trusted_root_entries(paths: list[str]) -> list[tuple[str, int]]:
    """Infer `(canonical_path, actual_owner_uid)` root entries for local disposable roots."""
    return [(str(Path(path).resolve()), int(Path(path).stat().st_uid)) for path in paths]


def trusted_roots_wire(roots: TrustedRoots) -> list[tuple[str, int]]:
    return list(roots._roots)
