"""V29 G8-S S6: immutable per-run R2 byte store for model text chunks.

This module owns the *exact UTF-8 text bytes* of a model-text stream (R2 in the
frozen §16.1 split).  The database only ever holds the reference --
``sha256:<hex>`` plus a byte length -- so a chunk's bytes must be durable before
an append may reference them.

Store contract
--------------

* **One chunk, one file.**  A chunk is the exact canonical UTF-8 byte string of
  one upstream ``content`` delta, hashed with SHA-256 and stored as
  ``<root>/runs/<run_id>/<sha256>.bin``.  Nothing is concatenated, retried,
  rewritten or split, and there is no global CAS address a caller could use to
  read another run's text.
* **Immutable.**  The file is created with ``O_EXCL`` and mode ``0600`` in a
  ``0700`` run directory.  An existing file is never truncated or replaced; a
  second ``put`` of the same digest verifies the existing bytes and reports a
  duplicate, and a digest collision with different bytes is refused.
* **Durable before indexed.**  ``put`` writes, then ``fsync``\\ s the file and
  its directory, and only then returns the reference the database may record.
  All file IO happens outside any database transaction.
* **Bounded.**  One chunk is at most :data:`MAX_CHUNK_BYTES` (16 KiB) and one
  run is at most :data:`MAX_RUN_BYTES` (256 KiB) of text.  The budget is
  enforced from the bytes actually present in the run directory, so it survives
  process restarts without a database index.
* **Run-authorized.**  A reader/store bound to one run only resolves that run's
  directory.  ``read`` is the :class:`v29.cordis.stream_reader.StreamPayloadSource`
  seam: it re-verifies digest, length and strict UTF-8 before returning bytes.
* **Orphans are recorded, never reclaimed.**  If bytes become durable and the
  database append is then refused or rolled back, the bytes are *orphaned*.
  :meth:`ImmutableByteStore.note_orphan` appends one private audit line; it never
  deletes the file.  Reclamation stays out of this first version.

No database driver is imported here and no SQL is issued: this module cannot
open a transaction, so it cannot hold one while waiting on IO.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

SCHEMA = "v29-immutable-byte-store/v1"
ORPHAN_SCHEMA = "v29-immutable-byte-store-orphan/v1"
R2_REF_PREFIX = "sha256:"
MAX_CHUNK_BYTES = 16 * 1024
MAX_RUN_BYTES = 256 * 1024
RUN_DIR_MODE = 0o700
FILE_MODE = 0o600

_SHA256_HEX = re.compile(r"^[0-9a-f]{64}$")
_CHUNK_SUFFIX = ".bin"


class PayloadStoreError(RuntimeError):
    """A payload store operation failed; the caller decides to freeze."""

    def __init__(self, reason: str, detail: str = "") -> None:
        self.reason = reason
        self.detail = detail
        super().__init__(reason if not detail else f"{reason}: {detail}")


class PayloadRefused(PayloadStoreError):
    """The value is outside the closed payload contract (no bytes were stored)."""

    def __init__(self, detail: str = "", *, reason: str = "payload_refused") -> None:
        super().__init__(reason, detail)


class PayloadBudgetExceeded(PayloadStoreError):
    """The chunk would exceed the per-run text budget (no file was created)."""

    def __init__(self, detail: str = "") -> None:
        super().__init__("payload_budget_exceeded", detail)


class PayloadIntegrityError(PayloadStoreError):
    """Stored or requested bytes do not match their reference (fail closed)."""

    def __init__(self, detail: str = "") -> None:
        super().__init__("payload_integrity", detail)


class PayloadUnavailable(PayloadStoreError):
    """The reference cannot be resolved for this run (missing or unreadable)."""

    def __init__(self, detail: str = "") -> None:
        super().__init__("payload_unavailable", detail)


@dataclass(frozen=True)
class StoredChunk:
    """One immutable chunk reference; ``created`` is False for a dedupe hit."""

    run_id: str
    sha256: str
    byte_length: int
    path: str
    created: bool

    @property
    def payload_ref(self) -> str:
        return R2_REF_PREFIX + self.sha256

    def as_mapping(self) -> dict[str, Any]:
        return {
            "schema": SCHEMA,
            "run_id": self.run_id,
            "payload_ref": self.payload_ref,
            "sha256": self.sha256,
            "byte_length": self.byte_length,
            "created": self.created,
        }


def canonical_text_bytes(value: Any) -> bytes:
    """Return the exact canonical UTF-8 bytes of one text chunk.

    A ``str`` is encoded as UTF-8; ``bytes``/``bytearray``/``memoryview`` must
    already be valid canonical UTF-8 (a strict decode must round-trip to the
    same bytes).  Empty values and values above :data:`MAX_CHUNK_BYTES` are
    refused so an oversized chunk can never become a silent truncation.
    """

    if isinstance(value, str):
        try:
            data = value.encode("utf-8")
        except UnicodeEncodeError as exc:
            raise PayloadRefused(f"payload text is not encodable as UTF-8: {exc.reason}") from exc
    elif isinstance(value, (bytes, bytearray, memoryview)):
        data = bytes(value)
        try:
            text = data.decode("utf-8", errors="strict")
        except UnicodeDecodeError as exc:
            raise PayloadRefused(f"payload bytes are not UTF-8: {exc.reason}") from exc
        if text.encode("utf-8") != data:
            raise PayloadRefused("payload bytes are not canonical UTF-8")
    else:
        raise PayloadRefused(f"payload must be text or bytes, got {type(value).__name__}")
    if not data:
        raise PayloadRefused("payload must not be empty")
    if len(data) > MAX_CHUNK_BYTES:
        raise PayloadRefused(f"payload byte length {len(data)} exceeds {MAX_CHUNK_BYTES}")
    return data


def payload_ref_for_digest(sha256: str) -> str:
    if not isinstance(sha256, str) or _SHA256_HEX.fullmatch(sha256) is None:
        raise PayloadRefused("payload sha256 must be 64 lowercase hex characters")
    return R2_REF_PREFIX + sha256


def parse_payload_ref(payload_ref: Any) -> str:
    """Return the digest from ``sha256:<64 hex>``; every other shape is refused."""

    if not isinstance(payload_ref, str) or not payload_ref.startswith(R2_REF_PREFIX):
        raise PayloadRefused("payload_ref must be 'sha256:<64 hex>'")
    digest = payload_ref[len(R2_REF_PREFIX):]
    if _SHA256_HEX.fullmatch(digest) is None:
        raise PayloadRefused("payload_ref digest must be 64 lowercase hex characters")
    return digest


def _canonical_run_id(run_id: Any) -> str:
    if not isinstance(run_id, str):
        raise PayloadRefused("run_id must be a UUID string")
    try:
        parsed = uuid.UUID(run_id)
    except (ValueError, AttributeError, TypeError) as exc:
        raise PayloadRefused("run_id must be a UUID string") from exc
    canonical = str(parsed)
    if canonical != run_id:
        raise PayloadRefused("run_id must be the canonical lowercase UUID text")
    return canonical


class ImmutableByteStore:
    """Run-scoped immutable R2 store rooted at one private directory.

    ``run_id`` is optional at construction so a writer can put chunks for
    several runs, but a store bound to a run refuses every other run's
    reference.  ``read`` requires a run scope: a reference is only resolvable
    inside the run that owns it.
    """

    def __init__(
        self,
        root: str | os.PathLike[str],
        *,
        run_id: str | None = None,
        max_chunk_bytes: int = MAX_CHUNK_BYTES,
        max_run_bytes: int = MAX_RUN_BYTES,
    ) -> None:
        if type(max_chunk_bytes) is not int or not 1 <= max_chunk_bytes <= MAX_CHUNK_BYTES:
            raise PayloadRefused("max_chunk_bytes must be within the frozen 16 KiB bound")
        if type(max_run_bytes) is not int or not max_chunk_bytes <= max_run_bytes <= MAX_RUN_BYTES:
            raise PayloadRefused("max_run_bytes must be within the frozen 256 KiB bound")
        self.root = Path(root)
        self.run_id = _canonical_run_id(run_id) if run_id is not None else None
        self.max_chunk_bytes = max_chunk_bytes
        self.max_run_bytes = max_run_bytes

    # -- paths -----------------------------------------------------------

    def _check_size(self, data: bytes) -> None:
        if len(data) > self.max_chunk_bytes:
            raise PayloadRefused(f"payload byte length {len(data)} exceeds {self.max_chunk_bytes}")

    def _runs_root(self) -> Path:
        return self.root / "runs"

    def _run_dir(self, run_id: str) -> Path:
        return self._runs_root() / run_id

    def _chunk_path(self, run_id: str, digest: str) -> Path:
        return self._run_dir(run_id) / (digest + _CHUNK_SUFFIX)

    def _scope(self, run_id: str | None) -> str:
        if run_id is not None:
            scoped = _canonical_run_id(run_id)
            if self.run_id is not None and scoped != self.run_id:
                raise PayloadRefused("store is bound to a different run")
            return scoped
        if self.run_id is None:
            raise PayloadRefused("a run scope is required for this operation")
        return self.run_id

    # -- durability helpers ---------------------------------------------

    @staticmethod
    def _ensure_dir(path: Path) -> None:
        path.mkdir(mode=RUN_DIR_MODE, parents=True, exist_ok=True)
        try:
            os.chmod(path, RUN_DIR_MODE)
        except OSError as exc:  # noqa: PERF203 - fail closed, never widen
            raise PayloadUnavailable(f"cannot enforce private directory mode: {exc}") from exc

    @staticmethod
    def _fsync_dir(path: Path) -> None:
        fd = os.open(path, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)

    def _verify_file(self, path: Path, digest: str, byte_length: int) -> None:
        try:
            data = path.read_bytes()
        except FileNotFoundError as exc:
            raise PayloadUnavailable("stored chunk disappeared") from exc
        except OSError as exc:
            raise PayloadUnavailable(f"stored chunk is unreadable: {exc}") from exc
        if len(data) != byte_length:
            raise PayloadIntegrityError("stored chunk length differs from its reference")
        if hashlib.sha256(data).hexdigest() != digest:
            raise PayloadIntegrityError("stored chunk digest differs from its reference")

    # -- write path ------------------------------------------------------

    def put(self, data: Any, *, run_id: str | None = None) -> StoredChunk:
        """Persist one exact chunk and return its immutable reference.

        The bytes are durable (file and directory ``fsync``) before this returns.
        Re-putting the same digest verifies the existing bytes and returns
        ``created=False``; nothing is ever overwritten.
        """

        run = self._scope(run_id)
        raw = canonical_text_bytes(data)
        self._check_size(raw)
        digest = hashlib.sha256(raw).hexdigest()
        run_dir = self._run_dir(run)
        path = self._chunk_path(run, digest)

        if path.exists():
            self._verify_file(path, digest, len(raw))
            try:
                os.chmod(path, FILE_MODE)
            except OSError as exc:
                raise PayloadUnavailable(f"cannot enforce private file mode: {exc}") from exc
            return StoredChunk(run, digest, len(raw), str(path), False)

        used = self.usage(run)
        if used + len(raw) > self.max_run_bytes:
            raise PayloadBudgetExceeded(
                f"run text budget {self.max_run_bytes} would be exceeded ({used} + {len(raw)})"
            )
        self._ensure_dir(self._runs_root())
        self._ensure_dir(run_dir)

        created = False
        try:
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, FILE_MODE)
        except FileExistsError:
            # A concurrent writer won the O_EXCL race; verify instead of replacing.
            self._verify_file(path, digest, len(raw))
            return StoredChunk(run, digest, len(raw), str(path), False)
        except OSError as exc:
            raise PayloadUnavailable(f"cannot create chunk file: {exc}") from exc
        try:
            created = True
            written = 0
            while written < len(raw):
                written += os.write(fd, raw[written:])
            os.fsync(fd)
        except OSError as exc:
            # The file was created by this call and its bytes are not durable, so
            # it is removed instead of being left to poison every later put.  A
            # *durable* file whose append later fails is an orphan and is only
            # recorded (see note_orphan); it is never reclaimed here.
            try:
                os.unlink(path)
            except OSError:
                pass
            raise PayloadUnavailable(f"cannot persist chunk bytes: {exc}") from exc
        finally:
            os.close(fd)
        try:
            os.chmod(path, FILE_MODE)
            self._fsync_dir(run_dir)
        except OSError as exc:
            raise PayloadUnavailable(f"cannot durably publish chunk bytes: {exc}") from exc
        return StoredChunk(run, digest, len(raw), str(path), created)

    # -- read path -------------------------------------------------------

    def read(self, payload_ref: str, cas_offset: int = 0, byte_length: int | None = None) -> bytes:
        """Return the exact verified bytes behind one run-scoped reference.

        This is the :class:`~v29.cordis.stream_reader.StreamPayloadSource` seam:
        digest, length and strict UTF-8 are re-verified on every read and any
        mismatch raises instead of returning partial or fabricated text.
        """

        digest = parse_payload_ref(payload_ref)
        run = self._scope(None)
        if type(cas_offset) is not int or cas_offset < 0:
            raise PayloadRefused("cas_offset must be a non-negative integer")
        if byte_length is not None and (type(byte_length) is not int or byte_length < 0):
            raise PayloadRefused("byte_length must be a non-negative integer or None")
        path = self._chunk_path(run, digest)
        try:
            data = path.read_bytes()
        except FileNotFoundError as exc:
            raise PayloadUnavailable("chunk is not present for this run") from exc
        except OSError as exc:
            raise PayloadUnavailable(f"chunk is unreadable: {exc}") from exc
        if hashlib.sha256(data).hexdigest() != digest:
            raise PayloadIntegrityError("chunk digest differs from its reference")
        if byte_length is not None and len(data) != byte_length:
            raise PayloadIntegrityError("chunk length differs from its reference")
        if cas_offset:
            data = data[cas_offset:]
            if byte_length is not None and len(data) != byte_length:
                raise PayloadIntegrityError("chunk window is out of bounds")
        try:
            data.decode("utf-8", errors="strict")
        except UnicodeDecodeError as exc:
            raise PayloadIntegrityError(f"chunk bytes are not UTF-8: {exc.reason}") from exc
        return data

    # -- accounting / orphans -------------------------------------------

    def usage(self, run_id: str | None = None) -> int:
        """Return the durable text bytes present for one run."""

        run = self._scope(run_id)
        directory = self._run_dir(run)
        try:
            entries = list(directory.iterdir())
        except FileNotFoundError:
            return 0
        except OSError as exc:
            raise PayloadUnavailable(f"run directory is unreadable: {exc}") from exc
        total = 0
        for entry in entries:
            if entry.name.endswith(_CHUNK_SUFFIX):
                try:
                    total += entry.stat().st_size
                except OSError as exc:
                    raise PayloadUnavailable(f"chunk size is unreadable: {exc}") from exc
        return total

    def refs(self, run_id: str | None = None) -> tuple[str, ...]:
        run = self._scope(run_id)
        directory = self._run_dir(run)
        try:
            names = sorted(entry.name for entry in directory.iterdir())
        except FileNotFoundError:
            return ()
        except OSError as exc:
            raise PayloadUnavailable(f"run directory is unreadable: {exc}") from exc
        return tuple(
            R2_REF_PREFIX + name[: -len(_CHUNK_SUFFIX)]
            for name in names
            if name.endswith(_CHUNK_SUFFIX) and _SHA256_HEX.fullmatch(name[: -len(_CHUNK_SUFFIX)])
        )

    def note_orphan(self, chunk: StoredChunk, *, reason: str) -> None:
        """Record durable bytes whose database append did not commit.

        The file is never removed here: reclamation needs a marker and a
        separate retention policy that this slice does not own.
        """

        if not isinstance(chunk, StoredChunk):
            raise PayloadRefused("orphan record requires a StoredChunk")
        if not isinstance(reason, str) or not reason or not reason.strip():
            raise PayloadRefused("orphan reason must be non-empty text")
        payload = {
            "schema": ORPHAN_SCHEMA,
            "event": "orphan_bytes",
            "run_id": chunk.run_id,
            "payload_ref": chunk.payload_ref,
            "byte_length": chunk.byte_length,
            "reason": reason.strip()[:120],
        }
        line = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False) + "\n"
        self._ensure_dir(self.root)
        path = self.root / "orphans.jsonl"
        try:
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, FILE_MODE)
            try:
                os.write(fd, line.encode("utf-8"))
                os.fsync(fd)
            finally:
                os.close(fd)
            os.chmod(path, FILE_MODE)
        except OSError as exc:
            raise PayloadUnavailable(f"cannot record orphan bytes: {exc}") from exc

    def orphans(self, run_id: str | None = None) -> tuple[dict[str, Any], ...]:
        run = self._scope(run_id)
        path = self.root / "orphans.jsonl"
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except FileNotFoundError:
            return ()
        except OSError as exc:
            raise PayloadUnavailable(f"orphan log is unreadable: {exc}") from exc
        records: list[dict[str, Any]] = []
        for line in lines:
            try:
                record = json.loads(line)
            except ValueError:
                continue
            if isinstance(record, dict) and record.get("run_id") == run:
                records.append(record)
        return tuple(records)


__all__ = [
    "FILE_MODE",
    "ImmutableByteStore",
    "MAX_CHUNK_BYTES",
    "MAX_RUN_BYTES",
    "ORPHAN_SCHEMA",
    "PayloadBudgetExceeded",
    "PayloadIntegrityError",
    "PayloadRefused",
    "PayloadStoreError",
    "PayloadUnavailable",
    "R2_REF_PREFIX",
    "RUN_DIR_MODE",
    "SCHEMA",
    "StoredChunk",
    "canonical_text_bytes",
    "parse_payload_ref",
    "payload_ref_for_digest",
]
