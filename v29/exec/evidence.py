"""Local append-only evidence, driven by the native store.

Evidence is durable before anything refers to it. The duplicate rule matters: a
reference that already exists is refused, never overwritten.
"""
from __future__ import annotations

import ctypes
import os

from v29.exec import native

DUPLICATE = -2
IO_ERROR = -3


class EvidenceStore:
    def __init__(self, directory: str | os.PathLike[str]) -> None:
        library = native._library()
        library.v29_evidence_open.restype = ctypes.c_void_p
        library.v29_evidence_open.argtypes = [ctypes.c_char_p, ctypes.c_size_t]
        library.v29_evidence_append.restype = ctypes.c_int64
        library.v29_evidence_append.argtypes = [
            ctypes.c_void_p, ctypes.c_char_p, ctypes.c_size_t, ctypes.c_char_p, ctypes.c_size_t]
        library.v29_evidence_close.argtypes = [ctypes.c_void_p]
        self._library = library
        encoded = str(directory).encode()
        self._handle = library.v29_evidence_open(encoded, len(encoded))
        if not self._handle:
            raise OSError(f"cannot open evidence store at {directory}")
        self.directory = str(directory)

    def close(self) -> None:
        if self._handle:
            self._library.v29_evidence_close(self._handle)
            self._handle = None

    def __enter__(self) -> "EvidenceStore":
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def append(self, reference: str, payload: bytes) -> int:
        """Append and fsync. Returns the byte length; raises on a duplicate or IO error."""
        encoded = reference.encode()
        code = self._library.v29_evidence_append(self._handle, encoded, len(encoded),
                                                 payload, len(payload))
        if code == DUPLICATE:
            raise FileExistsError(f"evidence reference {reference} already exists")
        if code < 0:
            raise OSError(f"evidence append failed with {code}")
        return int(code)
