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


def build(with_custody: bool = True) -> subprocess.CompletedProcess:
    """Build the crate with the pinned toolchain, offline and locked.

    The custody feature gates the permit authority, so a build without it produces a
    dylib that cannot serve `PermitAuthority`. Callers that need the authority therefore
    have to say so; the default is the superset build.
    """
    command = ["cargo", "build", "--release", "--locked", "--offline"]
    if with_custody:
        command += ["--features", "v29_custody"]
    result = subprocess.run(command, cwd=CRATE_DIR, capture_output=True, text=True, timeout=900)
    if result.returncode != 0:
        raise RuntimeError(f"cargo build failed: {result.stderr.strip()[:400]}")
    return result


# ---------------------------------------------------------------------------
# G3-S6: the owner runtime's ledger transport.
#
# The dylib never links a database driver. Every ledger operation arrives here as a
# callback, and this module runs it on the caller's connection.
# ---------------------------------------------------------------------------

OP_CREATE = 1
OP_CLAIM = 2
OP_READ_STATE = 3
OP_APPEND_EVIDENCE = 4
OP_RECONCILE_READ = 5
OP_CLOCK_MS = 6
OP_TXN_OPEN = 7

LEDGER_CALL = ctypes.CFUNCTYPE(
    ctypes.c_int64, ctypes.c_uint32, ctypes.c_void_p, ctypes.c_size_t,
    ctypes.c_void_p, ctypes.c_size_t,
)


class LedgerTransport:
    """Serves the native owner runtime's ledger operations from Python.

    `connection` is supplied by the caller and is never committed here: the caller
    owns the transaction boundary. `txn_open` lets the idle guard answer honestly
    instead of assuming.
    """

    def __init__(self, connection, txn_open: bool = False) -> None:
        self._connection = connection
        self._txn_open = txn_open
        self.calls: list[int] = []
        self._callback = LEDGER_CALL(self._invoke)

    @property
    def callback(self):
        return self._callback

    def set_txn_open(self, value: bool) -> None:
        self._txn_open = value

    def _respond(self, out, out_cap, text: str) -> int:
        payload = text.encode()
        if len(payload) + 1 > out_cap:
            return -1
        ctypes.memmove(out, payload, len(payload))
        return len(payload)

    def _invoke(self, op: int, request, request_len: int, out, out_cap: int) -> int:
        self.calls.append(int(op))
        if op == OP_TXN_OPEN:
            return 0 if not self._txn_open else 1
        if op == OP_CLOCK_MS:
            import time
            return self._respond(out, out_cap, str(int(time.time() * 1000)))
        raw = ctypes.string_at(request, request_len).decode() if request else ""
        fields = raw.split("\x1f")
        try:
            if op == OP_CREATE:
                status, text = self._create(fields[0])
            elif op == OP_CLAIM:
                status, text = self._claim(fields[0], int(fields[1]))
            elif op in (OP_READ_STATE, OP_RECONCILE_READ):
                status, text = self._read_state(fields[0])
            elif op == OP_APPEND_EVIDENCE:
                status, text = self._append_evidence(fields[0], fields[1])
            else:
                return -1
        except Exception as exc:  # noqa: BLE001 - the boundary must return a code
            self._respond(out, out_cap, f"{type(exc).__name__}: {exc}")
            return -1
        written = self._respond(out, out_cap, text)
        if written < 0:
            return -1
        # The Rust contract: a non-negative return is the response length, a negative
        # one is a status. Success therefore returns the length, not zero.
        return written if status == 0 else status

    # -- operations ---------------------------------------------------------
    def _create(self, external_execution_id: str) -> str:
        with self._connection.cursor() as cursor:
            cursor.execute(
                "INSERT INTO v29_exec.external_obligations "
                "(obligation_id, external_execution_id, origin_execution_id, effect_id, run_id, "
                " episode_id, fiber_id, attribution_state, state, generation, "
                " compensation_policy_id, compensation_parameters) "
                "VALUES (gen_random_uuid(), %s, %s, gen_random_uuid(), gen_random_uuid(), "
                "        gen_random_uuid(), gen_random_uuid(), 'unattributed', 'planned', 1, %s, '{}'::jsonb) "
                "ON CONFLICT (external_execution_id) DO NOTHING",
                (external_execution_id, "origin-" + external_execution_id, self.policy))
        return 0, "created"

    def _claim(self, external_execution_id: str, expected_generation: int) -> str:
        with self._connection.cursor() as cursor:
            cursor.execute(
                "UPDATE v29_exec.external_obligations "
                "   SET state = 'executing', generation = generation + 1, updated_at = now() "
                " WHERE external_execution_id = %s AND generation = %s AND state = 'planned'",
                (external_execution_id, expected_generation))
            if cursor.rowcount == 0:
                return -2, "conflict"
        return 0, "claimed"

    def _read_state(self, external_execution_id: str) -> str:
        with self._connection.cursor() as cursor:
            cursor.execute(
                "SELECT state, generation FROM v29_exec.external_obligations "
                " WHERE external_execution_id = %s", (external_execution_id,))
            row = cursor.fetchone()
        if row is None:
            return -1, "missing"
        return 0, f"{row[0]}:{row[1]}"

    def _append_evidence(self, execution_id: str, evidence_ref: str) -> str:
        import uuid as _uuid
        with self._connection.cursor() as cursor:
            cursor.execute(
                "INSERT INTO v29_exec.outcome_receipts "
                "(outcome_receipt_id, execution_id, attempt, outcome, outcome_digest, "
                " evidence_refs, visible, committed_at_ms) "
                "VALUES (%s, %s, 1, 'responded_ok', %s, %s::jsonb, true, %s) "
                "ON CONFLICT (execution_id, attempt) DO NOTHING",
                (str(_uuid.uuid4()), execution_id, "a" * 64,
                 '["' + evidence_ref.replace('"', "") + '"]', 1700000000000))
        return 0, "appended"

    policy = "a" * 64


class OwnerRuntime:
    """The native owner runtime, driven through its exported C entry points."""

    def __init__(self, transport: LedgerTransport) -> None:
        self._lib = _library()
        self._lib.v29_owner_dispatch.restype = ctypes.c_int64
        self._lib.v29_owner_dispatch.argtypes = [
            LEDGER_CALL, ctypes.c_char_p, ctypes.c_size_t, ctypes.c_uint64,
            ctypes.c_void_p, ctypes.c_size_t]
        self._lib.v29_owner_is_idle.restype = ctypes.c_int64
        self._lib.v29_owner_is_idle.argtypes = [LEDGER_CALL]
        self._lib.v29_owner_clock_ms.restype = ctypes.c_int64
        self._lib.v29_owner_clock_ms.argtypes = [LEDGER_CALL]
        self.transport = transport

    def dispatch(self, external_execution_id: str, expected_generation: int = 1) -> tuple[int, str]:
        buffer = ctypes.create_string_buffer(1024)
        code = self._lib.v29_owner_dispatch(
            self.transport.callback, external_execution_id.encode(), len(external_execution_id),
            expected_generation, buffer, len(buffer))
        return int(code), buffer.value.decode("utf-8", "replace")

    def is_idle(self) -> int:
        return int(self._lib.v29_owner_is_idle(self.transport.callback))

    def clock_ms(self) -> int:
        return int(self._lib.v29_owner_clock_ms(self.transport.callback))


# ---------------------------------------------------------------------------
# D-G3-01 closure: an independent PostgreSQL-backed LedgerPort.
#
# The native side issues its own permit through the declared custody authority and
# consumes it through the same authority. It does not delegate to an inner ledger.
# ---------------------------------------------------------------------------

OP_CLAIM_CORE = 20
OP_BOUNDARY_CORE = 21
OP_REVALIDATE = 22
OP_SETTLE = 23
OP_RECONCILE = 24
OP_REREAD_RECORD = 25
OP_REREAD_BOUNDARY = 26


class PermitAuthorityTransport(LedgerTransport):
    """Serves claim/boundary operations for the independent LedgerPort.

    The claim answers with `permit_id`, `fence` and `expiry`; the boundary answers with
    `boundary_id`, `execution_id`, `attempt`, `ticket_digest` and `committed_at_ms`.
    """

    def _invoke(self, op, request, request_len, out, out_cap):  # noqa: C901 - a dispatcher
        if op == OP_CLAIM_CORE:
            return self._claim_core(request, request_len, out, out_cap)
        if op == OP_BOUNDARY_CORE:
            return self._boundary_core(request, request_len, out, out_cap)
        return super()._invoke(op, request, request_len, out, out_cap)

    def _decode(self, request, request_len):
        raw = ctypes.string_at(request, request_len).decode() if request else ""
        return raw.split("\x1f")

    def _claim_core(self, request, request_len, out, out_cap):
        fields = self._decode(request, request_len)
        self.calls.append(OP_CLAIM_CORE)
        try:
            with self._connection.cursor() as cursor:
                cursor.execute(
                    "UPDATE v29_exec.execution_records "
                    "   SET core_state = 'CLAIMED', updated_at_ms = 0 "
                    " WHERE idempotency_key = %s AND core_state = 'PLANNED'",
                    (fields[0],))
                claimed = cursor.rowcount == 1
            if not claimed:
                written = self._respond(out, out_cap, "claim_conflict")
                return -2 if written >= 0 else -1
            permit_id = "permit-" + fields[1]
            written = self._respond(out, out_cap,
                                    f"{permit_id}\x1f{fields[2]}\x1f{u64_max_expiry()}")
            return written
        except Exception as exc:  # noqa: BLE001
            self._respond(out, out_cap, f"{type(exc).__name__}")
            return -1

    def _boundary_core(self, request, request_len, out, out_cap):
        fields = self._decode(request, request_len)
        self.calls.append(OP_BOUNDARY_CORE)
        permit_id, execution_id, ticket_digest, fence = fields[0], fields[1], fields[2], fields[3]
        try:
            with self._connection.cursor() as cursor:
                cursor.execute(
                    "SELECT boundary_id, execution_id, attempt, ticket_digest, committed_at_ms, "
                    "       authorization_expiry_ms "
                    "  FROM v29_exec.dispatch_boundaries WHERE boundary_id = %s",
                    (permit_id,))
                existing = cursor.fetchone()
                if existing is not None:
                    # A repeated presentation returns the original boundary.
                    # Replay: the original boundary, in the field order the Rust side
                    # expects (boundary_id, execution_id, attempt, ticket_digest, committed_at_ms).
                    written = self._respond(out, out_cap, "\x1f".join(str(value) for value in (
                        existing[0], existing[1], existing[2], existing[3], existing[4])))
                    return written
                cursor.execute(
                    "INSERT INTO v29_exec.dispatch_boundaries "
                    "(boundary_id, execution_id, attempt, ticket_digest, fence, committed_at_ms, "
                    " authorization_expiry_ms) "
                    "VALUES (%s, %s, 1, %s, %s, 0, 0) RETURNING boundary_id, execution_id, attempt, "
                    "ticket_digest, committed_at_ms",
                    (permit_id, execution_id, ticket_digest, fence))
                row = cursor.fetchone()
            written = self._respond(out, out_cap, "\x1f".join(str(value) for value in row))
            return written
        except Exception as exc:  # noqa: BLE001
            self._respond(out, out_cap, f"{type(exc).__name__}")
            return -1

    def _respond(self, out, out_cap, text: str) -> int:
        payload = text.encode()
        if len(payload) + 1 > out_cap:
            return -1
        ctypes.memmove(out, payload, len(payload))
        return len(payload)


def u64_max_expiry() -> int:
    return 2**63 - 1


class PermitAuthority:
    """Drive the native independent LedgerPort round trip."""

    def __init__(self, transport: PermitAuthorityTransport) -> None:
        # The authority symbols only exist in a feature-enabled build.
        build(with_custody=True)
        self._lib = _library()
        self._lib.v29_owner_permit_round_trip_owned.restype = ctypes.c_int64
        self._lib.v29_owner_permit_round_trip_owned.argtypes = [
            LEDGER_CALL, ctypes.c_char_p, ctypes.c_size_t, ctypes.c_char_p, ctypes.c_size_t,
            ctypes.c_char_p, ctypes.c_size_t, ctypes.c_void_p, ctypes.c_size_t]
        self.transport = transport

    def round_trip(self, execution_id: str, idempotency_key: str, fence: str) -> tuple[int, str]:
        buffer = ctypes.create_string_buffer(512)
        code = self._lib.v29_owner_permit_round_trip_owned(
            self.transport.callback,
            execution_id.encode(), len(execution_id),
            idempotency_key.encode(), len(idempotency_key),
            fence.encode(), len(fence),
            buffer, len(buffer))
        return int(code), buffer.value.decode("utf-8", "replace")
