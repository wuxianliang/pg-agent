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
