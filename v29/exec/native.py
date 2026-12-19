#!/usr/bin/env python3
"""Python half of the V29 G3 native bridge.

The module loads the probe cdylib and exposes just enough API for the G3-S1 gate to
prove the callback protocol.  It imports no database driver and holds no
connection: the live PostgreSQL lifecycle is G3-S6's evidence, not this module's.
"""
from __future__ import annotations

import ctypes
import pathlib
import subprocess
from typing import Callable

CRATE_DIR = pathlib.Path(__file__).resolve().parent / "native"
LIBRARY = CRATE_DIR / "target/release/libv29_exec_native.dylib"

CALL_REENTRANT = 1
CALL_THREAD = 2
CALL_PANIC = 3
CALL_PY_EXCEPTION = 4
CALL_BUFFER = 5
CALL_TX_BEGIN = 6
CALL_TX_DECIDE = 7
CALL_TX_END = 8

OK = 0
NESTED_CALL_REFUSED = -1
PANIC_CONTAINED = -2
PYTHON_EXCEPTION = -3
BUFFER_MISMATCH = -4
THREAD_AFFINITY_VIOLATED = -5
UNKNOWN_COMMIT = -6

TXN_COMMIT = 1
TXN_ROLLBACK = 2
TXN_IDLE = 3
TXN_UNKNOWN = 4

CALLBACK = ctypes.CFUNCTYPE(
    ctypes.c_int64, ctypes.c_uint32, ctypes.c_void_p, ctypes.c_size_t,
    ctypes.c_void_p, ctypes.c_size_t,
)


class NativeProbe:
    """A probe handle. `step` runs one callback round-trip."""

    def __init__(self) -> None:
        self._lib = _library()
        self._handle = self._lib.v29_probe_create()
        if not self._handle:
            raise RuntimeError("v29_probe_create returned null")

    def close(self) -> None:
        if self._handle:
            self._lib.v29_probe_free(self._handle)
            self._handle = None

    def __enter__(self) -> "NativeProbe":
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def thread_id(self) -> int:
        return int(self._lib.v29_probe_thread_id(self._handle))

    def step(self, kind: int, handler: Callable[[int], int]) -> int:
        # ctypes swallows an exception raised inside a C callback and returns 0, so the
        # bridge must convert it explicitly.  Relying on the interpreter to propagate
        # would turn a plugin failure into a silent success.
        def invoke(call_kind: int) -> int:
            try:
                return int(handler(call_kind))
            except BaseException as exc:  # noqa: BLE001 - the boundary must not leak
                self._handler_error = f"{type(exc).__name__}: {exc}"
                return PYTHON_EXCEPTION

        callback = CALLBACK(lambda call_kind, _payload, _length, _out, _cap: invoke(call_kind))
        try:
            return int(self._lib.v29_probe_step(self._handle, callback, kind))
        finally:
            # The callback object must outlive the call; releasing it after the call
            # returns keeps ownership on the Rust side for the call's duration.
            del callback

    def nested(self) -> int:
        return int(self._lib.v29_probe_nested(self._handle))

    def buffer_check(self, claimed: int) -> int:
        return int(self._lib.v29_probe_buffer_check(self._handle, claimed))

    def txn(self, outcome: int) -> int:
        return int(self._lib.v29_probe_txn(self._handle, outcome))

    def panic_probe(self) -> int:
        return int(self._lib.v29_probe_panic(self._handle))

    def txn_verdict(self) -> int:
        return int(self._lib.v29_probe_txn_verdict(self._handle))

    def handler_error(self) -> str:
        """The Python-side exception text, empty when the last handler returned."""
        return getattr(self, "_handler_error", "")

    def last_error(self) -> str:
        buffer = ctypes.create_string_buffer(256)
        length = self._lib.v29_probe_last_error(self._handle, buffer, len(buffer))
        return buffer.raw[:length].decode("utf-8", "replace")


def _library() -> ctypes.CDLL:
    if not LIBRARY.is_file():
        build()
    library = ctypes.CDLL(str(LIBRARY))
    library.v29_probe_create.restype = ctypes.c_void_p
    library.v29_probe_free.argtypes = [ctypes.c_void_p]
    library.v29_probe_thread_id.argtypes = [ctypes.c_void_p]
    library.v29_probe_thread_id.restype = ctypes.c_uint64
    library.v29_probe_step.argtypes = [ctypes.c_void_p, CALLBACK, ctypes.c_uint32]
    library.v29_probe_step.restype = ctypes.c_int64
    library.v29_probe_nested.argtypes = [ctypes.c_void_p]
    library.v29_probe_nested.restype = ctypes.c_int64
    library.v29_probe_buffer_check.argtypes = [ctypes.c_void_p, ctypes.c_size_t]
    library.v29_probe_buffer_check.restype = ctypes.c_int64
    library.v29_probe_txn.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
    library.v29_probe_txn.restype = ctypes.c_int64
    library.v29_probe_txn_verdict.argtypes = [ctypes.c_void_p]
    library.v29_probe_txn_verdict.restype = ctypes.c_int64
    library.v29_probe_panic.argtypes = [ctypes.c_void_p]
    library.v29_probe_panic.restype = ctypes.c_int64
    library.v29_probe_last_error.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t]
    library.v29_probe_last_error.restype = ctypes.c_size_t
    return library


def build() -> subprocess.CompletedProcess:
    """Build the crate with the pinned toolchain, offline and locked."""
    result = subprocess.run(
        ["cargo", "build", "--release", "--locked", "--offline"],
        cwd=CRATE_DIR, capture_output=True, text=True, timeout=600,
    )
    if result.returncode != 0:
        raise RuntimeError(f"cargo build failed: {result.stderr.strip()[:400]}")
    return result
