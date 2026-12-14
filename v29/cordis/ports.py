"""Cordis command/query/driver/session protocols and local evidence-store primitives."""
from __future__ import annotations

import errno
import hashlib
import os
import stat
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping, Protocol

from v29.contracts.envelope import canonical_json_bytes, parse_canonical_json
from v29.contracts.errors import ContractError

EVIDENCE_SCHEMA_V2 = "v25-evidence-record-v2"
EVIDENCE_FILE_NAME = "evidence.jsonl"


class ArtifactPathErrorKind(Enum):
    INVALID_PATH = "invalid_path"
    ROOT_ESCAPE = "root_escape"
    SYMLINK_REFUSED = "symlink_refused"
    NOT_REGULAR_FILE = "not_regular_file"
    RUNTIME_REPLACEMENT = "runtime_replacement"
    READ_FAILED = "read_failed"
    UNSUPPORTED_PLATFORM = "unsupported_platform"


class ArtifactPathError(Exception):
    def __init__(self, kind: ArtifactPathErrorKind, detail: str | None = None) -> None:
        super().__init__(detail or kind.value)
        self.kind = kind
        self.detail = detail


@dataclass(frozen=True)
class CheckedArtifactBuffer:
    """Immutable bytes loaded once from a checked path, plus their digest."""

    relative_path: str
    data: bytes
    sha256: str
    size: int


def _path_capabilities_available() -> bool:
    return (
        os.open in os.supports_dir_fd
        and os.stat in os.supports_dir_fd
        and hasattr(os, "O_NOFOLLOW")
    )


def _close_quietly(descriptor: int) -> None:
    try:
        os.close(descriptor)
    except OSError:
        pass


def _path_identity(metadata: os.stat_result) -> tuple[int, int]:
    return (metadata.st_dev, metadata.st_ino)


def _file_signature(metadata: os.stat_result) -> tuple[int, int, int, int, int, int, int]:
    return (
        metadata.st_dev,
        metadata.st_ino,
        metadata.st_mode,
        metadata.st_nlink,
        metadata.st_size,
        metadata.st_mtime_ns,
        metadata.st_ctime_ns,
    )


def _closed_relative_parts(relative_path: str | os.PathLike[str]) -> list[str]:
    raw = os.fspath(relative_path)
    if type(raw) is not str or raw == "" or "\x00" in raw:
        raise ArtifactPathError(ArtifactPathErrorKind.INVALID_PATH, "artifact path is not a closed relative path")
    if os.path.isabs(raw):
        raise ArtifactPathError(ArtifactPathErrorKind.ROOT_ESCAPE, "absolute artifact path escapes the checked root")
    parts = raw.split("/")
    if any(part == ".." for part in parts):
        raise ArtifactPathError(ArtifactPathErrorKind.ROOT_ESCAPE, "artifact path contains a parent traversal")
    if any(part in ("", ".") for part in parts):
        raise ArtifactPathError(ArtifactPathErrorKind.INVALID_PATH, "artifact path contains an empty or dot component")
    return parts


def _no_follow_flags(base: int, *, directory: bool) -> int:
    flags = base | os.O_NOFOLLOW
    if hasattr(os, "O_CLOEXEC"):
        flags |= os.O_CLOEXEC
    if directory and hasattr(os, "O_DIRECTORY"):
        flags |= os.O_DIRECTORY
    return flags


def _stat_error_kind(exc: OSError, *, after_precheck: bool = False) -> ArtifactPathErrorKind:
    if exc.errno == errno.ELOOP:
        return ArtifactPathErrorKind.SYMLINK_REFUSED
    if after_precheck and exc.errno in (errno.ENOENT, errno.ENOTDIR):
        return ArtifactPathErrorKind.RUNTIME_REPLACEMENT
    return ArtifactPathErrorKind.READ_FAILED


def _open_root_fd(root: str | os.PathLike[str]) -> int:
    try:
        precheck = os.stat(root, follow_symlinks=False)
    except OSError as exc:
        raise ArtifactPathError(_stat_error_kind(exc), "artifact root cannot be inspected") from exc
    if stat.S_ISLNK(precheck.st_mode):
        raise ArtifactPathError(ArtifactPathErrorKind.SYMLINK_REFUSED, "artifact root is a symlink")
    if not stat.S_ISDIR(precheck.st_mode):
        raise ArtifactPathError(ArtifactPathErrorKind.INVALID_PATH, "artifact root is not a directory")
    try:
        descriptor = os.open(root, _no_follow_flags(os.O_RDONLY, directory=True))
    except OSError as exc:
        raise ArtifactPathError(_stat_error_kind(exc, after_precheck=True), "artifact root cannot be opened") from exc
    try:
        opened = os.fstat(descriptor)
    except OSError as exc:
        _close_quietly(descriptor)
        raise ArtifactPathError(ArtifactPathErrorKind.READ_FAILED, "artifact root descriptor cannot be inspected") from exc
    if not stat.S_ISDIR(opened.st_mode) or _path_identity(opened) != _path_identity(precheck):
        _close_quietly(descriptor)
        raise ArtifactPathError(ArtifactPathErrorKind.RUNTIME_REPLACEMENT, "artifact root changed during open")
    return descriptor


def _open_directory_component(parent_fd: int, component: str) -> int:
    try:
        precheck = os.stat(component, dir_fd=parent_fd, follow_symlinks=False)
    except OSError as exc:
        raise ArtifactPathError(_stat_error_kind(exc), "artifact directory component cannot be inspected") from exc
    if stat.S_ISLNK(precheck.st_mode):
        raise ArtifactPathError(ArtifactPathErrorKind.SYMLINK_REFUSED, "artifact directory component is a symlink")
    if not stat.S_ISDIR(precheck.st_mode):
        raise ArtifactPathError(ArtifactPathErrorKind.INVALID_PATH, "artifact path component is not a directory")
    try:
        descriptor = os.open(component, _no_follow_flags(os.O_RDONLY, directory=True), dir_fd=parent_fd)
    except OSError as exc:
        raise ArtifactPathError(_stat_error_kind(exc, after_precheck=True), "artifact directory component cannot be opened") from exc
    try:
        opened = os.fstat(descriptor)
    except OSError as exc:
        _close_quietly(descriptor)
        raise ArtifactPathError(ArtifactPathErrorKind.READ_FAILED, "artifact directory descriptor cannot be inspected") from exc
    if not stat.S_ISDIR(opened.st_mode) or _path_identity(opened) != _path_identity(precheck):
        _close_quietly(descriptor)
        raise ArtifactPathError(ArtifactPathErrorKind.RUNTIME_REPLACEMENT, "artifact directory changed during open")
    return descriptor


def _current_file_signature(root_fd: int, parts: list[str]) -> tuple[int, int, int, int, int, int, int]:
    descriptors: list[int] = []
    try:
        parent_fd = root_fd
        for component in parts[:-1]:
            child_fd = _open_directory_component(parent_fd, component)
            descriptors.append(child_fd)
            parent_fd = child_fd
        try:
            metadata = os.stat(parts[-1], dir_fd=parent_fd, follow_symlinks=False)
        except OSError as exc:
            raise ArtifactPathError(ArtifactPathErrorKind.RUNTIME_REPLACEMENT, "artifact file path changed during final confirmation") from exc
        if not stat.S_ISREG(metadata.st_mode):
            raise ArtifactPathError(ArtifactPathErrorKind.RUNTIME_REPLACEMENT, "artifact file path no longer names the checked regular file")
        return _file_signature(metadata)
    finally:
        for descriptor in reversed(descriptors):
            _close_quietly(descriptor)


def _read_checked_file(
    root_fd: int,
    parent_fd: int,
    parts: list[str],
    before_final_check: Callable[[], None] | None,
) -> CheckedArtifactBuffer:
    name = parts[-1]
    try:
        precheck = os.stat(name, dir_fd=parent_fd, follow_symlinks=False)
    except OSError as exc:
        raise ArtifactPathError(_stat_error_kind(exc), "artifact file cannot be inspected") from exc
    if stat.S_ISLNK(precheck.st_mode):
        raise ArtifactPathError(ArtifactPathErrorKind.SYMLINK_REFUSED, "artifact file is a symlink")
    if not stat.S_ISREG(precheck.st_mode):
        raise ArtifactPathError(ArtifactPathErrorKind.NOT_REGULAR_FILE, "artifact file is not a regular file")
    try:
        descriptor = os.open(name, _no_follow_flags(os.O_RDONLY, directory=False), dir_fd=parent_fd)
    except OSError as exc:
        raise ArtifactPathError(_stat_error_kind(exc, after_precheck=True), "artifact file cannot be opened") from exc

    try:
        opened = os.fstat(descriptor)
        if not stat.S_ISREG(opened.st_mode) or _file_signature(opened) != _file_signature(precheck):
            raise ArtifactPathError(ArtifactPathErrorKind.RUNTIME_REPLACEMENT, "artifact file changed during open")
        chunks: list[bytes] = []
        while True:
            chunk = os.read(descriptor, 65536)
            if chunk == b"":
                break
            chunks.append(chunk)
        data = b"".join(chunks)
        if before_final_check is not None:
            before_final_check()
        after_read = os.fstat(descriptor)
        try:
            current_path = os.stat(name, dir_fd=parent_fd, follow_symlinks=False)
        except OSError as exc:
            raise ArtifactPathError(ArtifactPathErrorKind.RUNTIME_REPLACEMENT, "artifact file disappeared or was replaced while reading") from exc
        if len(data) != opened.st_size:
            raise ArtifactPathError(ArtifactPathErrorKind.RUNTIME_REPLACEMENT, "artifact file length changed while reading")
        if _file_signature(after_read) != _file_signature(opened) or _file_signature(current_path) != _file_signature(opened):
            raise ArtifactPathError(ArtifactPathErrorKind.RUNTIME_REPLACEMENT, "artifact file was replaced or mutated while reading")
        if _current_file_signature(root_fd, parts) != _file_signature(opened):
            raise ArtifactPathError(ArtifactPathErrorKind.RUNTIME_REPLACEMENT, "artifact path ancestry was replaced while reading")
        return CheckedArtifactBuffer(
            relative_path="/".join(parts),
            data=data,
            sha256=hashlib.sha256(data).hexdigest(),
            size=len(data),
        )
    finally:
        _close_quietly(descriptor)


def load_checked_artifact_bytes(
    root: str | os.PathLike[str],
    relative_path: str | os.PathLike[str],
    *,
    before_final_check: Callable[[], None] | None = None,
) -> CheckedArtifactBuffer:
    """Read a regular file exactly once beneath an fd-anchored, symlink-closed root.

    The returned object carries the bytes that were checked and hashed. Callers
    must consume ``data`` rather than reopening ``relative_path``. Directory
    descriptors anchor traversal, every path component is opened with
    ``O_NOFOLLOW``, and file/path signatures are rechecked after the single
    read so a runtime replacement fails closed. ``before_final_check`` exists
    only to deterministically interleave a real filesystem replacement in the
    conformance test; normal callers omit it.
    """

    if not _path_capabilities_available():
        raise ArtifactPathError(ArtifactPathErrorKind.UNSUPPORTED_PLATFORM, "dir_fd/O_NOFOLLOW path checking is unavailable")
    parts = _closed_relative_parts(relative_path)
    root_fd = _open_root_fd(root)
    descriptors = [root_fd]
    try:
        parent_fd = root_fd
        for component in parts[:-1]:
            child_fd = _open_directory_component(parent_fd, component)
            descriptors.append(child_fd)
            parent_fd = child_fd
        return _read_checked_file(root_fd, parent_fd, parts, before_final_check)
    finally:
        for descriptor in reversed(descriptors):
            _close_quietly(descriptor)


class EvidenceError(Enum):
    CREATE_FAILED = "create_failed"
    PERMISSION_FAILURE = "permission_failure"
    APPEND_FAILED = "append_failed"
    PARTIAL_APPEND = "partial_append"
    READ_FAILED = "read_failed"
    MALFORMED_RECORD = "malformed_record"
    APPEND_ONLY_VIOLATION = "append_only_violation"
    DIGEST_MISMATCH = "digest_mismatch"


class EvidenceStoreError(Exception):
    def __init__(self, kind: EvidenceError, detail: str | None = None) -> None:
        super().__init__(detail or kind.value)
        self.kind = kind
        self.detail = detail


@dataclass(frozen=True)
class EvidenceAppendReceipt:
    offset: int
    len: int
    sha256: str


@dataclass(frozen=True)
class EvidenceRecord:
    execution_id: str
    attempt: int
    idempotency_key: str
    original_fence: str
    current_fence: str
    ticket_digest: str
    boundary_id: str
    observation: str
    response_digest: str | None
    wire_sha256: str
    monotonic_ms: int
    ledger_time_lower_bound_ms: int | None
    ledger_time_upper_bound_ms: int
    exit_code: int | None
    signal: str | None
    timed_out: bool | None
    stderr_truncated: bool | None
    cleanup_status: str
    manual_debt: bool
    residual_debt: str | None
    artifact_digest: str
    runtime_digest: str

    def canonical_value(self) -> dict[str, Any]:
        _require_string("execution_id", self.execution_id)
        _require_int("attempt", self.attempt, minimum=0, maximum=0xFFFFFFFF)
        _require_string("idempotency_key", self.idempotency_key)
        _require_string("original_fence", self.original_fence)
        _require_string("current_fence", self.current_fence)
        _require_string("ticket_digest", self.ticket_digest)
        _require_string("boundary_id", self.boundary_id)
        _require_string("observation", self.observation)
        _require_optional_string("response_digest", self.response_digest)
        _require_string("wire_sha256", self.wire_sha256)
        _require_int("monotonic_ms", self.monotonic_ms, minimum=0)
        _require_optional_int("ledger_time_lower_bound_ms", self.ledger_time_lower_bound_ms, minimum=0)
        _require_int("ledger_time_upper_bound_ms", self.ledger_time_upper_bound_ms, minimum=0)
        _require_optional_int("exit_code", self.exit_code)
        _require_optional_string("signal", self.signal)
        _require_optional_bool("timed_out", self.timed_out)
        _require_optional_bool("stderr_truncated", self.stderr_truncated)
        _require_string("cleanup_status", self.cleanup_status)
        _require_bool("manual_debt", self.manual_debt)
        _require_optional_string("residual_debt", self.residual_debt)
        _require_string("artifact_digest", self.artifact_digest)
        _require_string("runtime_digest", self.runtime_digest)
        return {
            "artifact_digest": self.artifact_digest,
            "attempt": self.attempt,
            "boundary_id": self.boundary_id,
            "cleanup_status": self.cleanup_status,
            "current_fence": self.current_fence,
            "execution_id": self.execution_id,
            "exit_code": self.exit_code,
            "idempotency_key": self.idempotency_key,
            "ledger_time_interval": {
                "lower_bound_ms": self.ledger_time_lower_bound_ms,
                "upper_bound_ms": self.ledger_time_upper_bound_ms,
            },
            "manual_debt": self.manual_debt,
            "monotonic_ms": self.monotonic_ms,
            "observation": self.observation,
            "original_fence": self.original_fence,
            "residual_debt": self.residual_debt,
            "response_digest": self.response_digest,
            "runtime_digest": self.runtime_digest,
            "schema_version": EVIDENCE_SCHEMA_V2,
            "stderr_truncated": self.stderr_truncated,
            "signal": self.signal,
            "ticket_digest": self.ticket_digest,
            "timed_out": self.timed_out,
            "wire_sha256": self.wire_sha256,
        }

    def canonical_bytes(self) -> bytes:
        try:
            return canonical_json_bytes(self.canonical_value())
        except EvidenceStoreError:
            raise
        except ContractError as exc:
            raise EvidenceStoreError(EvidenceError.MALFORMED_RECORD, "evidence record is malformed") from exc


_EXPECTED_RECORD_KEYS = frozenset({
    "artifact_digest",
    "attempt",
    "boundary_id",
    "cleanup_status",
    "current_fence",
    "execution_id",
    "exit_code",
    "idempotency_key",
    "ledger_time_interval",
    "manual_debt",
    "monotonic_ms",
    "observation",
    "original_fence",
    "residual_debt",
    "response_digest",
    "runtime_digest",
    "schema_version",
    "stderr_truncated",
    "signal",
    "ticket_digest",
    "timed_out",
    "wire_sha256",
})

_EXPECTED_INTERVAL_KEYS = frozenset({"lower_bound_ms", "upper_bound_ms"})


def _malformed(label: str) -> EvidenceStoreError:
    return EvidenceStoreError(EvidenceError.MALFORMED_RECORD, label)


def _require_string(label: str, value: Any) -> str:
    if type(value) is not str:
        raise _malformed(label + " is not a string")
    return value


def _require_optional_string(label: str, value: Any) -> str | None:
    if value is not None and type(value) is not str:
        raise _malformed(label + " is not null or a string")
    return value


def _require_int(label: str, value: Any, *, minimum: int | None = None, maximum: int | None = None) -> int:
    if type(value) is not int:
        raise _malformed(label + " is not an integer")
    if minimum is not None and value < minimum:
        raise _malformed(label + " is below its minimum")
    if maximum is not None and value > maximum:
        raise _malformed(label + " is above its maximum")
    return value


def _require_optional_int(label: str, value: Any, *, minimum: int | None = None) -> int | None:
    if value is None:
        return None
    return _require_int(label, value, minimum=minimum)


def _require_bool(label: str, value: Any) -> bool:
    if type(value) is not bool:
        raise _malformed(label + " is not a boolean")
    return value


def _require_optional_bool(label: str, value: Any) -> bool | None:
    if value is not None and type(value) is not bool:
        raise _malformed(label + " is not null or a boolean")
    return value


def _record_from_value(value: Any) -> EvidenceRecord:
    if type(value) is not dict:
        raise _malformed("evidence record is not an object")
    if set(value) != _EXPECTED_RECORD_KEYS:
        raise _malformed("evidence record key set is not exact")
    if value["schema_version"] != EVIDENCE_SCHEMA_V2:
        raise _malformed("evidence record schema version is unsupported")
    interval = value["ledger_time_interval"]
    if type(interval) is not dict or set(interval) != _EXPECTED_INTERVAL_KEYS:
        raise _malformed("ledger_time_interval key set is not exact")
    record = EvidenceRecord(
        execution_id=value["execution_id"],
        attempt=value["attempt"],
        idempotency_key=value["idempotency_key"],
        original_fence=value["original_fence"],
        current_fence=value["current_fence"],
        ticket_digest=value["ticket_digest"],
        boundary_id=value["boundary_id"],
        observation=value["observation"],
        response_digest=value["response_digest"],
        wire_sha256=value["wire_sha256"],
        monotonic_ms=value["monotonic_ms"],
        ledger_time_lower_bound_ms=interval["lower_bound_ms"],
        ledger_time_upper_bound_ms=interval["upper_bound_ms"],
        exit_code=value["exit_code"],
        signal=value["signal"],
        timed_out=value["timed_out"],
        stderr_truncated=value["stderr_truncated"],
        cleanup_status=value["cleanup_status"],
        manual_debt=value["manual_debt"],
        residual_debt=value["residual_debt"],
        artifact_digest=value["artifact_digest"],
        runtime_digest=value["runtime_digest"],
    )
    record.canonical_bytes()
    return record


def _parse_evidence_line(line: bytes) -> EvidenceRecord:
    try:
        value = parse_canonical_json(line)
    except ContractError as exc:
        raise EvidenceStoreError(EvidenceError.MALFORMED_RECORD, "evidence JSONL record is malformed") from exc
    record = _record_from_value(value)
    if record.canonical_bytes() != line:
        raise EvidenceStoreError(EvidenceError.MALFORMED_RECORD, "evidence JSONL record is non-canonical")
    return record


class LocalEvidenceStore:
    """Append-only local JSONL evidence store with V25-compatible port semantics.

    `verify_integrity` preserves the inherited no-argument use. Its optional
    caller-supplied digest list is only a local validation input: each expected
    digest is compared with SHA-256 over the corresponding canonical JSONL line
    including its terminal LF, matching the append receipt convention. No digest
    chain or sidecar is persisted by this port.
    """

    def __init__(self, directory: Path, file_path: Path, highest_observed_len: int) -> None:
        self._directory = directory
        self._file = file_path
        self._highest_observed_len = highest_observed_len

    @classmethod
    def create(cls, directory: str | os.PathLike[str]) -> LocalEvidenceStore:
        directory_path = Path(directory)
        file_path = directory_path / EVIDENCE_FILE_NAME
        try:
            os.makedirs(directory_path, exist_ok=True)
        except OSError as exc:
            raise EvidenceStoreError(EvidenceError.CREATE_FAILED, "evidence parent directory creation failed") from exc
        try:
            os.chmod(directory_path, 0o700)
        except OSError as exc:
            raise EvidenceStoreError(EvidenceError.PERMISSION_FAILURE, "evidence parent directory mode setup failed") from exc

        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
        try:
            descriptor = os.open(file_path, flags, 0o600)
        except OSError as exc:
            raise EvidenceStoreError(EvidenceError.CREATE_FAILED, "evidence initial O_EXCL create failed") from exc
        try:
            if hasattr(os, "fchmod"):
                os.fchmod(descriptor, 0o600)
            os.fsync(descriptor)
        except OSError as exc:
            raise EvidenceStoreError(EvidenceError.CREATE_FAILED, "evidence initial file setup failed") from exc
        finally:
            try:
                os.close(descriptor)
            except OSError:
                pass
        try:
            os.chmod(file_path, 0o600)
        except OSError as exc:
            raise EvidenceStoreError(EvidenceError.PERMISSION_FAILURE, "evidence file mode setup failed") from exc

        store = cls(directory_path, file_path, 0)
        store._verify_permissions()
        return store

    @classmethod
    def open_existing(cls, directory: str | os.PathLike[str]) -> LocalEvidenceStore:
        directory_path = Path(directory)
        file_path = directory_path / EVIDENCE_FILE_NAME
        if not file_path.is_file():
            raise EvidenceStoreError(EvidenceError.READ_FAILED, "evidence file is absent or not a regular file")
        store = cls(directory_path, file_path, 0)
        store._verify_permissions()
        store._highest_observed_len = len(store._raw_bytes())
        return store

    def path(self) -> Path:
        return self._file

    def directory(self) -> Path:
        return self._directory

    def append(self, record: EvidenceRecord) -> EvidenceAppendReceipt:
        if type(record) is not EvidenceRecord:
            raise EvidenceStoreError(EvidenceError.MALFORMED_RECORD, "append input is not an EvidenceRecord")
        line = record.canonical_bytes() + b"\n"
        self._read_verified_records()
        try:
            offset = os.stat(self._file).st_size
        except OSError as exc:
            raise EvidenceStoreError(EvidenceError.APPEND_FAILED, "evidence append could not stat output file") from exc

        try:
            descriptor = os.open(self._file, os.O_WRONLY | os.O_APPEND)
        except OSError as exc:
            raise EvidenceStoreError(EvidenceError.APPEND_FAILED, "evidence append open failed") from exc

        written = 0
        failure: OSError | None = None
        try:
            while written < len(line):
                count = os.write(descriptor, line[written:])
                if count == 0:
                    raise OSError("evidence append made no progress")
                written += count
            os.fsync(descriptor)
        except OSError as exc:
            failure = exc
        try:
            os.close(descriptor)
        except OSError as exc:
            if failure is None:
                failure = exc
        if failure is not None:
            self._highest_observed_len = max(self._highest_observed_len, offset + written)
            raise EvidenceStoreError(EvidenceError.APPEND_FAILED, "evidence append failed") from failure

        end = offset + len(line)
        self._highest_observed_len = max(self._highest_observed_len, end)
        return EvidenceAppendReceipt(offset=offset, len=len(line), sha256=hashlib.sha256(line).hexdigest())

    def read_all(self) -> list[EvidenceRecord]:
        return [record for _line, record in self._read_verified_records()]

    def verify_integrity(self, expected_line_digests: Iterable[str] | None = None) -> None:
        self._read_verified_records(expected_line_digests)

    def _verify_permissions(self) -> None:
        try:
            directory_mode = stat.S_IMODE(os.stat(self._directory).st_mode)
            file_mode = stat.S_IMODE(os.stat(self._file).st_mode)
        except OSError as exc:
            raise EvidenceStoreError(EvidenceError.PERMISSION_FAILURE, "evidence permission check failed") from exc
        if directory_mode != 0o700 or file_mode != 0o600:
            raise EvidenceStoreError(EvidenceError.PERMISSION_FAILURE, "evidence permission drift detected")

    def _raw_bytes(self) -> bytes:
        try:
            with open(self._file, "rb") as handle:
                return handle.read()
        except (OSError, ValueError) as exc:
            raise EvidenceStoreError(EvidenceError.READ_FAILED, "evidence JSONL is unreadable") from exc

    def _read_verified_records(
        self,
        expected_line_digests: Iterable[str] | None = None,
    ) -> list[tuple[bytes, EvidenceRecord]]:
        data = self._raw_bytes()
        self._verify_permissions()
        if len(data) < self._highest_observed_len:
            raise EvidenceStoreError(EvidenceError.APPEND_ONLY_VIOLATION, "evidence append-only invariant violated")
        if not data:
            lines: list[bytes] = []
        else:
            if not data.endswith(b"\n"):
                raise EvidenceStoreError(EvidenceError.PARTIAL_APPEND, "evidence contains a partial append")
            lines = data.split(b"\n")[:-1]
            if any(line == b"" for line in lines):
                raise EvidenceStoreError(EvidenceError.MALFORMED_RECORD, "evidence JSONL contains an empty record")
        records = [(_line, _parse_evidence_line(_line)) for _line in lines]

        if expected_line_digests is not None:
            try:
                expected = list(expected_line_digests)
            except Exception as exc:
                raise EvidenceStoreError(EvidenceError.DIGEST_MISMATCH, "evidence expected digests are unusable") from exc
            if len(expected) != len(records):
                raise EvidenceStoreError(EvidenceError.DIGEST_MISMATCH, "evidence digest count mismatch")
            for expected_digest, (line, _record) in zip(expected, records):
                actual = hashlib.sha256(line + b"\n").hexdigest()
                if type(expected_digest) is not str or expected_digest != actual:
                    raise EvidenceStoreError(EvidenceError.DIGEST_MISMATCH, "evidence line digest mismatch")
        return records


class CordisCommandPort(Protocol):
    """Single authoritative Cordis command boundary; implementations own the transaction."""

    def execute(self, request_canonical: bytes) -> bytes:
        ...


class CordisQueryPort(Protocol):
    """Read-only Cordis query boundary; it never grants table-write authority."""

    def query(self, request_canonical: bytes) -> bytes:
        ...


class CordisDriverPort(Protocol):
    """Owner-thread prepare/finish seam for external dispatch without database custody."""

    def prepare(self, dispatch: Mapping[str, Any]) -> Any:
        ...

    def finish(self, result: Mapping[str, Any]) -> Any:
        ...


class CordisSessionCommandPort(Protocol):
    """Session-command boundary; session receipt authority remains inside Cordis."""

    def send(self, request_canonical: bytes) -> bytes:
        ...


__all__ = [
    "EVIDENCE_SCHEMA_V2",
    "EVIDENCE_FILE_NAME",
    "ArtifactPathErrorKind",
    "ArtifactPathError",
    "CheckedArtifactBuffer",
    "load_checked_artifact_bytes",
    "EvidenceError",
    "EvidenceStoreError",
    "EvidenceAppendReceipt",
    "EvidenceRecord",
    "LocalEvidenceStore",
    "CordisCommandPort",
    "CordisQueryPort",
    "CordisDriverPort",
    "CordisSessionCommandPort",
]
