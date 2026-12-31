"""Tool-result buffering, normalization, promotion and recovery helpers.

A process response is first durable in a guard-local exact-byte file.  PostgreSQL
promotion is a separate validated step: it verifies the local digest, decodes the exact
v25 process frame, and derives the single canonical semantic tool-result body consumed
by settlement projection.  Recovery rereads those bytes; it never reruns a tool and
never treats a digest mismatch as success.
"""
from __future__ import annotations

import hashlib
import json
import os
import stat
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from v29.contracts import sql_canonical

RESPONSE_MAX_BYTES = 64 * 1024


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def canonical_json_bytes(value: Any) -> bytes:
    """Bytes of the exact SQL/Rust canonical domain used by the projection.

    The tool-result projection is compared byte-for-byte against Rust
    ``process_executor::tool_result_projection_bytes`` and its digest is stored
    as ``response_digest`` / ``tool_result_records.response_digest``.  That
    digest is owned by SQL/Rust, so this helper delegates to the frozen-domain
    codec instead of a locally invented serializer.  Control-free values are
    byte-identical to the previous ``json.dumps`` form.
    """
    return sql_canonical.encode(value)


def deterministic_tool_result_id(execution_id: str, attempt: int, effect_id: str) -> str:
    return str(uuid.uuid5(
        uuid.NAMESPACE_URL,
        f"v29-exec-tool-result:{execution_id}:{int(attempt)}:{effect_id}",
    ))


def tool_result_key_digest(execution_id: str, attempt: int) -> str:
    key = f"v29-tool-result-path\0{execution_id}\0{int(attempt)}".encode()
    return hashlib.sha256(key).hexdigest()


def tool_result_file_name(execution_id: str, attempt: int, payload_digest: str) -> str:
    return "tool-result-" + tool_result_key_digest(execution_id, attempt) + "-" + payload_digest + ".bin"


def tool_result_path(evidence_dir: str | os.PathLike[str], execution_id: str, attempt: int,
                     payload_digest: str) -> str:
    return str(Path(evidence_dir, tool_result_file_name(execution_id, attempt, payload_digest)))


@dataclass(frozen=True)
class GuardLocalToolResult:
    path: str
    digest: str
    length: int


class ToolResultExistsError(RuntimeError):
    def __init__(self, existing: GuardLocalToolResult) -> None:
        super().__init__("tool_result_already_exists")
        self.existing = existing


class GuardLocalToolResultBuffer:
    """Append-only durable slot for one execution attempt.

    The payload digest is carried in the filename, giving crash recovery a durable
    digest even when the owner crashes before PostgreSQL promotion.  The file itself
    contains only exact response bytes, is created privately with ``O_EXCL`` and mode
    0600, and is fsynced before its containing directory.  There is no overwrite path.
    """

    def __init__(self, evidence_dir: str | os.PathLike[str], execution_id: str, attempt: int) -> None:
        self.evidence_dir = str(evidence_dir)
        self.execution_id = execution_id
        self.attempt = int(attempt)
        self.prefix = "tool-result-" + tool_result_key_digest(execution_id, attempt) + "-"

    def _find_path(self) -> str | None:
        matches = sorted(
            str(path) for path in Path(self.evidence_dir).iterdir()
            if path.name.startswith(self.prefix) and path.name.endswith(".bin")
        )
        if len(matches) > 1:
            raise ValueError("tool_result_ambiguous_slot")
        return matches[0] if matches else None

    @staticmethod
    def _digest_from_path(path: str, prefix: str) -> str:
        name = Path(path).name
        digest = name[len(prefix):-len(".bin")]
        if len(digest) != 64 or any(char not in "0123456789abcdef" for char in digest):
            raise ValueError("tool_result_digest_slot_invalid")
        return digest

    def inspect(self) -> GuardLocalToolResult | None:
        path = self._find_path()
        if path is None:
            return None
        if not os.path.isfile(path) or os.path.islink(path):
            raise ValueError("tool_result_not_regular_file")
        digest = self._digest_from_path(path, self.prefix)
        payload = read_exact_response_file(path, digest)
        return GuardLocalToolResult(path, digest, len(payload))

    def write_exact_once(self, payload: bytes) -> GuardLocalToolResult:
        existing = self.inspect()
        if existing is not None:
            raise ToolResultExistsError(existing)
        digest = sha256_hex(payload)
        path = tool_result_path(self.evidence_dir, self.execution_id, self.attempt, digest)
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
        if hasattr(os, "O_NOFOLLOW"):
            flags |= os.O_NOFOLLOW
        fd = os.open(path, flags, 0o600)
        try:
            with os.fdopen(fd, "wb") as stream:
                fd = -1
                stream.write(payload)
                stream.flush()
                os.fsync(stream.fileno())
        finally:
            if fd >= 0:
                os.close(fd)
        dir_fd = os.open(self.evidence_dir, os.O_RDONLY)
        try:
            os.fsync(dir_fd)
        finally:
            os.close(dir_fd)
        result = self.inspect()
        if result is None or result.path != path or result.length != len(payload):
            raise ValueError("tool_result_write_unverified")
        return result


def _strict_json_loads(raw: bytes) -> Any:
    text = raw.decode("utf-8", "strict")

    # The Rust wire parser is depth/key bounded.  Enforce the container depth on the
    # raw frame before json.loads so deeply nested input cannot hit Python recursion
    # limits; object-key totals are checked iteratively after decoding.
    in_string = False
    escaped = False
    depth = 0
    for byte in raw:
        if in_string:
            if escaped:
                escaped = False
            elif byte == 0x5C:  # backslash
                escaped = True
            elif byte == 0x22:  # quote
                in_string = False
            continue
        if byte == 0x22:
            in_string = True
        elif byte in (ord("["), ord("{")):
            depth += 1
            if depth > 64:
                raise ValueError("json_depth_limit_exceeded")
        elif byte in (ord("]"), ord("}")):
            depth = max(0, depth - 1)

    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError("duplicate_key")
            result[key] = value
        return result

    def bad_constant(_):
        raise ValueError("non_finite_number")

    try:
        value = json.loads(text, object_pairs_hook=pairs, parse_float=bad_constant,
                           parse_constant=bad_constant)
    except RecursionError as exc:
        raise ValueError("json_depth_limit_exceeded") from exc

    total_keys = 0
    stack = [value]
    while stack:
        node = stack.pop()
        if isinstance(node, bool) or node is None or isinstance(node, str):
            continue
        if type(node) is int:
            if abs(node) > 2**53 - 1:
                raise ValueError("unsafe_integer")
            continue
        if isinstance(node, float):
            raise ValueError("float_or_exponent")
        if isinstance(node, list):
            stack.extend(node)
            continue
        if isinstance(node, dict):
            if len(node) > 1024:
                raise ValueError("json_object_key_limit_exceeded")
            total_keys += len(node)
            if total_keys > 4096:
                raise ValueError("json_total_key_limit_exceeded")
            for key, item in node.items():
                if not isinstance(key, str):
                    raise ValueError("object_key_not_string")
                stack.append(item)
            continue
        raise ValueError("unsupported_json_value")
    return value


def read_exact_response_file(path: str, expected_digest: str) -> bytes:
    """Read one local response file without following a final symlink and verify bytes."""
    flags = os.O_RDONLY
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    try:
        fd = os.open(path, flags)
    except OSError as exc:
        raise ValueError("tool_result_file_missing") from exc
    try:
        file_stat = os.fstat(fd)
        if not stat.S_ISREG(file_stat.st_mode):
            raise ValueError("tool_result_not_regular_file")
        if file_stat.st_size < 1 or file_stat.st_size > RESPONSE_MAX_BYTES:
            raise ValueError("tool_result_size_invalid")
        chunks = []
        remaining = file_stat.st_size
        while remaining:
            chunk = os.read(fd, remaining)
            if not chunk:
                raise ValueError("tool_result_short_read")
            chunks.append(chunk)
            remaining -= len(chunk)
        payload = b"".join(chunks)
    finally:
        os.close(fd)
    if sha256_hex(payload) != expected_digest:
        raise ValueError("tool_result_digest_mismatch")
    return payload


def decode_process_response_exact(payload: bytes) -> dict[str, Any]:
    """Decode an exact canonical v25 process response frame, including its final LF."""
    if not payload.endswith(b"\n") or payload[:-1].find(b"\n") != -1 or not payload[:-1]:
        raise ValueError("process_response_frame_invalid")
    frame = payload[:-1]
    value = _strict_json_loads(frame)
    if not isinstance(value, dict) or value.get("v") != 2 or not isinstance(value.get("ok"), bool):
        raise ValueError("process_response_shape_invalid")
    if value["ok"]:
        if set(value) != {"ok", "result", "v"} or not isinstance(value["result"], dict):
            raise ValueError("process_success_shape_invalid")
        result = value["result"]
        result_keys = set(result)
        if result_keys not in ({"value"}, {"meta", "value"}):
            raise ValueError("process_success_shape_invalid")
        if "meta" in result:
            meta = result["meta"]
            if not isinstance(meta, dict):
                raise ValueError("process_success_shape_invalid")
            if meta:
                wall_ms = meta.get("wall_ms") if set(meta) == {"wall_ms"} else None
                if type(wall_ms) is not int or wall_ms < 0:
                    raise ValueError("process_success_shape_invalid")
    else:
        if set(value) != {"error", "ok", "v"} or not isinstance(value["error"], dict):
            raise ValueError("process_error_shape_invalid")
        error = value["error"]
        if set(error) != {"code", "message"} or not isinstance(error["code"], str) \
                or not isinstance(error["message"], str):
            raise ValueError("process_error_shape_invalid")
        code_bytes = error["code"].encode("utf-8")
        if not 1 <= len(code_bytes) <= 64 or not code_bytes[:1].islower() \
                or not code_bytes[:1].isascii() or any(
                    byte not in b"abcdefghijklmnopqrstuvwxyz0123456789_" for byte in code_bytes[1:]):
            raise ValueError("process_error_shape_invalid")
        if len(error["message"].encode("utf-8")) > 1024:
            raise ValueError("process_error_shape_invalid")
    return value


def project_process_response(payload: bytes) -> tuple[dict[str, Any], bytes, str]:
    """Return the deterministic semantic body, its exact canonical bytes and digest."""
    frame = decode_process_response_exact(payload)
    if frame["ok"]:
        value = frame["result"]["value"]
        body = {"kind": "tool_call", "result": {
            "output": value,
            "status": "ok",
            "usage": None,
        }}
    else:
        error = frame["error"]
        body = {"kind": "tool_call", "result": {
            "output": {"error": {"code": error["code"], "message": error["message"]}},
            "status": "error",
            "usage": None,
        }}
    exact = canonical_json_bytes(body)
    return body, exact, sha256_hex(exact)


def validate_metadata(metadata: dict[str, Any], outcome: str, evidence_response_digest: str | None) -> None:
    """Validate closed metadata before any durable promotion write."""
    if not isinstance(metadata, dict) or set(metadata) != {
        "effect_id", "local_buffer_digest", "outcome", "path", "response_digest",
    }:
        raise ValueError("tool_result_metadata_shape")
    if metadata["outcome"] != outcome:
        raise ValueError("tool_result_outcome_mismatch")
    if evidence_response_digest != metadata["response_digest"]:
        raise ValueError("tool_result_response_digest_mismatch")
    for field in ("local_buffer_digest", "response_digest"):
        value = metadata[field]
        if not isinstance(value, str) or len(value) != 64 or any(char not in "0123456789abcdef" for char in value):
            raise ValueError("tool_result_digest_shape")
    try:
        uuid.UUID(str(metadata["effect_id"]))
    except (TypeError, ValueError) as exc:
        raise ValueError("tool_result_effect_id_invalid") from exc
    path = metadata["path"]
    if not isinstance(path, str) or not path.startswith("/") or "\0" in path:
        raise ValueError("tool_result_path_invalid")


def load_validated_tool_result(metadata: dict[str, Any], outcome: str,
                               evidence_response_digest: str | None,
                               execution_id: str, attempt: int) -> dict[str, Any]:
    """Read exact local bytes, verify both digests, and produce the PG projection."""
    validate_metadata(metadata, outcome, evidence_response_digest)
    expected_name = tool_result_file_name(
        execution_id, int(attempt), str(metadata["local_buffer_digest"]))
    if Path(str(metadata["path"])).name != expected_name:
        raise ValueError("tool_result_path_key_mismatch")
    payload = read_exact_response_file(str(metadata["path"]), str(metadata["local_buffer_digest"]))
    body, semantic_exact, semantic_digest = project_process_response(payload)
    if semantic_digest != metadata["response_digest"]:
        raise ValueError("tool_result_response_digest_mismatch")
    expected_outcome = "responded_ok" if body["result"]["status"] == "ok" else "responded_error"
    if expected_outcome != outcome:
        raise ValueError("tool_result_outcome_mismatch")
    return {
        "body": body,
        "effect_id": str(metadata["effect_id"]),
        "exact_response_bytes": semantic_exact,
        "local_buffer_digest": str(metadata["local_buffer_digest"]),
        "normalized_value": body if outcome == "responded_ok" else None,
        "response_digest": semantic_digest,
        "tool_result_id": deterministic_tool_result_id(
            execution_id, int(attempt), str(metadata["effect_id"])),
    }


# Legacy in-memory API retained for the original process-wire conformance lane.
@dataclass
class ToolResultBuffer:
    pending: dict[tuple[str, int], bytes] = field(default_factory=dict)
    promoted: dict[tuple[str, int], bytes] = field(default_factory=dict)

    def buffer(self, execution_id: str, attempt: int, payload: bytes) -> None:
        """Buffer a result. A second buffer for the same key keeps the first payload."""
        self.pending.setdefault((execution_id, attempt), payload)

    def promote(self, execution_id: str, attempt: int) -> str:
        """Promote a buffered result exactly once."""
        key = (execution_id, attempt)
        if key in self.promoted:
            return "already_promoted"
        payload = self.pending.get(key)
        if payload is None:
            return "buffered"
        self.promoted[key] = payload
        return "promoted"

    def recover(self, execution_id: str, attempt: int) -> bytes | None:
        key = (execution_id, attempt)
        return self.promoted.get(key) or self.pending.get(key)

    def promote_to_evidence(self, store, execution_id: str, attempt: int) -> str:
        """Promote through the durable evidence store, then mark the result visible."""
        key = (execution_id, attempt)
        payload = self.pending.get(key)
        if payload is None:
            return "buffered"
        if key in self.promoted:
            return "already_promoted"
        store.append(f"{execution_id}/{attempt}", payload)
        self.promoted[key] = payload
        return "promoted"
