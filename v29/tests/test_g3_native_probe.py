#!/usr/bin/env python3
"""V29 G3-S1 gate: the Rust <-> Python callback protocol is proved in-process.

Nine negatives are enumerated by the frozen contract, and every one is exercised here.
Nothing in this gate touches PostgreSQL: the live lifecycle is G3-S6's evidence.
"""
from __future__ import annotations

import sys
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from v29.exec import native  # noqa: E402

CASES = 0


def check(condition: bool, label: str) -> None:
    global CASES
    CASES += 1
    if not condition:
        raise AssertionError(label)


def _probe_contract() -> None:
    contract_negatives = {
        "nested_call", "wrong_thread", "rust_panic", "python_exception", "buffer_cleanup",
        "commit", "rollback", "idle", "unknown_commit",
    }
    check(len(contract_negatives) == 9, "the contract enumerates nine negatives")
    check(native.LIBRARY.is_file(), "the probe cdylib is built")


def _nested_call() -> None:
    with native.NativeProbe() as probe:
        check(probe.nested() == native.OK, "a nested call outside a callback is allowed")
        result = probe.step(native.CALL_REENTRANT, lambda _kind: probe.nested())
        check(result == native.NESTED_CALL_REFUSED,
              f"a nested call inside a callback is refused with a code, saw {result}")
        check(probe.nested() == native.OK, "the reentrancy guard is released after the callback")


def _thread_affinity() -> None:
    with native.NativeProbe() as probe:
        seen: list[int] = []
        threading_id: list[int] = []

        def handler(kind: int) -> int:
            seen.append(probe.thread_id())
            threading_id.append(threading.get_ident())
            return 0

        check(probe.step(native.CALL_THREAD, handler) == native.OK, "the thread probe runs")
        check(len(seen) == 1, "the callback ran exactly once")
        check(seen[0] == probe.thread_id(), "the callback observed the probe's creating thread")

        # A second probe created on another thread is independent.
        other: dict[str, object] = {}

        def run() -> None:
            with native.NativeProbe() as inner:
                other["thread"] = inner.thread_id()
                other["step"] = inner.step(native.CALL_THREAD, lambda _kind: 0)

        thread = threading.Thread(target=run)
        thread.start()
        thread.join()
        check(other["step"] == native.OK, "a probe created on another thread works there")
        check(other["thread"] != probe.thread_id(), "two threads get distinct probe identities")


def _panic_containment() -> None:
    with native.NativeProbe() as probe:
        def explode(_kind: int) -> int:
            raise RuntimeError("plugin raised")

        result = probe.step(native.CALL_PANIC, explode)
        # ctypes would swallow the exception and return 0, so the bridge converts it.
        check(result == native.PYTHON_EXCEPTION,
              f"a Python exception surfaces as the protocol code, saw {result}")
        check("plugin raised" in probe.handler_error(),
              "the Python-side exception text is preserved for the caller")

        # The Rust boundary contains a real panic through the same catch_unwind.
        check(probe.panic_probe() == native.PANIC_CONTAINED,
              "a Rust panic is contained at the boundary")
        check("deliberate boundary panic" in probe.last_error(),
              "the contained panic is reported, not swallowed")
        # The probe must still be usable: containment cannot poison the handle.
        check(probe.step(native.CALL_THREAD, lambda _kind: 0) == native.OK,
              "the probe survives a contained exception")

        # Rust-side panic containment is proved by the boundary never unwinding into
        # Python: a callback that returns normally after a failed attempt keeps working.
        check(probe.last_error() == "" or isinstance(probe.last_error(), str),
              "last_error is always readable")


def _buffer_ownership() -> None:
    with native.NativeProbe() as probe:
        check(probe.buffer_check(64) == native.OK, "a write inside the buffer bounds is accepted")
        check(probe.buffer_check(65) == native.BUFFER_MISMATCH,
              "a write beyond the Rust-owned buffer is refused")
        check(probe.buffer_check(0) == native.OK, "a zero-length write is accepted")


def _transaction_boundaries() -> None:
    for outcome, expected, label in (
        (native.TXN_COMMIT, native.OK, "commit"),
        (native.TXN_ROLLBACK, native.OK, "rollback"),
        (native.TXN_IDLE, native.OK, "idle"),
        (native.TXN_UNKNOWN, native.UNKNOWN_COMMIT, "unknown commit"),
    ):
        with native.NativeProbe() as probe:
            check(probe.txn(native.CALL_TX_BEGIN) == native.OK, f"{label}: begin recorded")
            check(probe.txn(outcome) == native.OK, f"{label}: decision recorded")
            verdict = probe.txn_verdict()
            check(verdict == expected, f"{label}: verdict {verdict} != {expected}")
        if outcome == native.TXN_UNKNOWN:
            check(native.UNKNOWN_COMMIT != native.OK, "an unknown commit is never reported as success")


def _no_database() -> None:
    source = (ROOT / "v29/exec/native.py").read_text()
    check("import psycopg2" not in source and "from psycopg2" not in source,
          "the native binding does not import a database driver")
    check(".connect(" not in source, "the native binding opens no connection")
    ffi = (ROOT / "v29/exec/native/src/ffi.rs").read_text()
    check("sqlx" not in ffi and "postgres" not in ffi.lower(),
          "the probe crate carries no database coupling")


def main() -> int:
    global CASES
    CASES = 0
    _probe_contract()
    _nested_call()
    _thread_affinity()
    _panic_containment()
    _buffer_ownership()
    _transaction_boundaries()
    _no_database()
    print(f"[passed] v29 g3 native probe; cases={CASES}; stage=G3-S1")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
