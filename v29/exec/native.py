#!/usr/bin/env python3
"""Python half of the V29 G3 native bridge.

The module loads the probe cdylib and exposes just enough API for the G3-S1 gate to
prove the callback protocol.  It imports no database driver and holds no
connection: the live PostgreSQL lifecycle is G3-S6's evidence, not this module's.
"""
from __future__ import annotations

import copy
import ctypes
import pathlib
import subprocess
import threading
from typing import Callable, Protocol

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


_BUILD_CACHE = {}


def build(with_custody: bool = True) -> subprocess.CompletedProcess:
    """Build the crate with the pinned toolchain, offline and locked.

    The custody feature gates the permit authority, so a build without it produces a
    dylib that cannot serve `PermitAuthority`. Callers that need the authority therefore
    have to say so; the default is the superset build.
    """
    if with_custody in _BUILD_CACHE and LIBRARY.is_file():
        return _BUILD_CACHE[with_custody]
    command = ["cargo", "build", "--release", "--locked", "--offline"]
    if with_custody:
        command += ["--features", "v29_custody"]
    result = subprocess.run(command, cwd=CRATE_DIR, capture_output=True, text=True, timeout=900)
    if result.returncode != 0:
        raise RuntimeError(f"cargo build failed: {result.stderr.strip()[:400]}")
    _BUILD_CACHE[with_custody] = result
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

# ---------------------------------------------------------------------------
# B3-M model action lane (default off).
#
# The owner entry `v29_owner_execute_model_v1` keeps the frozen owner custody and swaps
# only its single action slot for this callback.  The callback runs in the parent
# process, synchronously, on the caller's thread; it owns HTTP/SSE/sink work and
# nothing else.  A zero return means it wrote the canonical
# `v29-model-action-response/v1` document into `response`; any nonzero return means the
# callback could not classify its own send, so the owner records `send_uncertain` and
# never resends.
# ---------------------------------------------------------------------------

MODEL_ACTION_OK = 0
MODEL_ACTION_ERROR = 1
MODEL_ACTION_RESPONSE_TOO_LARGE = 2
MODEL_ACTION_RESPONSE_INVALID = 3
MODEL_ACTION_RESPONSE_MISSING = 4

MODEL_ACTION_REQUEST_MAX_BYTES = 64 * 1024
MODEL_ACTION_RESPONSE_MAX_BYTES = 64 * 1024
MODEL_OWNER_EXECUTE_SCHEMA = "v29-owner-execute-model/v1"
OWNER_EXECUTE_REPORT_SCHEMA = "v29-owner-execute-report/v1"

# int32 (void *ctx, const uint8_t *req, size_t req_len, uint64_t remaining_ms,
#         uint8_t *resp, size_t resp_cap, size_t *resp_len)
MODEL_ACTION_ABI = ctypes.CFUNCTYPE(
    ctypes.c_int32, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t,
    ctypes.c_uint64, ctypes.c_void_p, ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t),
)


class ModelActionCallback(Protocol):
    """Trusted, synchronous, parent-process model action (B3-M).

    `request` is the opaque canonical JSON bytes supplied by A4; `remaining_ms` is the
    validated action budget at the owner action edge.  The return value must be the
    canonical `v29-model-action-response/v1` bytes.  Raising is allowed and becomes
    `send_uncertain`, never a success.
    """

    def __call__(self, request: bytes, remaining_ms: int) -> bytes: ...

LEGACY_WIRE_SCHEMA = "v29-exec-legacy-ledger/v1"


def legacy_state_response(op: int, external_execution_id: str, state: str, generation: int) -> str:
    """Versioned positive legacy state reply validated by the Rust ABI."""
    return "|".join((
        LEGACY_WIRE_SCHEMA,
        f"op={int(op)}",
        "execution_id=" + external_execution_id.encode("utf-8").hex(),
        f"state={state}",
        f"generation={int(generation)}",
    ))


def legacy_append_response(external_execution_id: str, evidence_ref: str) -> str:
    """Versioned positive legacy append acknowledgement validated by the Rust ABI."""
    return "|".join((
        LEGACY_WIRE_SCHEMA,
        f"op={OP_APPEND_EVIDENCE}",
        "execution_id=" + external_execution_id.encode("utf-8").hex(),
        "evidence_ref=" + evidence_ref.encode("utf-8").hex(),
    ))


class LedgerTransport:
    """Serves the native owner runtime's ledger operations from Python.

    `connection` is supplied by the caller and is never committed here: the caller
    owns the transaction boundary. `txn_open` lets the idle guard answer honestly
    instead of assuming.
    """

    def __init__(self, connection, txn_open: bool | None = None) -> None:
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
            if self._txn_open is not None:
                return 0 if not self._txn_open else 1
            return 1 if self._connection.get_transaction_status() != 0 else 0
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
                status, text = self._read_state(fields[0], op)
            elif op == OP_APPEND_EVIDENCE:
                status, text = self._append_evidence(fields[0], fields[1])
            else:
                return -1
        except Exception as exc:  # noqa: BLE001 - the boundary must return a code
            self._respond(out, out_cap, f"{type(exc).__name__}: {exc}")
            return -1
        written = self._respond(out, out_cap, text)
        # The Rust contract: a non-negative return is the response length, a negative
        # one is a status. Success therefore returns the length, not zero.  If a
        # mutating SQL operation already ran but its acknowledgement cannot be
        # delivered completely, the outcome is uncertain rather than a definite refusal.
        if status == 0 and written < 0 and op in {OP_CREATE, OP_CLAIM, OP_APPEND_EVIDENCE}:
            return -3
        return written if status == 0 else status

    # -- operations ---------------------------------------------------------
    def _create(self, external_execution_id: str):
        with self._connection.cursor() as cursor:
            cursor.execute(
                "INSERT INTO v29_exec.external_obligations "
                "(obligation_id, external_execution_id, origin_execution_id, effect_id, run_id, "
                " episode_id, fiber_id, attribution_state, state, generation, "
                " compensation_policy_id, compensation_parameters) "
                "VALUES (gen_random_uuid(), %s, %s, gen_random_uuid(), gen_random_uuid(), "
                "        gen_random_uuid(), gen_random_uuid(), 'unattributed', 'planned', 1, %s, '{}'::jsonb) "
                "ON CONFLICT (external_execution_id) DO NOTHING "
                "RETURNING state, generation",
                (external_execution_id, "origin-" + external_execution_id, self.policy))
            row = cursor.fetchone()
        if row is None:
            return -2, "conflict"
        return 0, legacy_state_response(OP_CREATE, external_execution_id, row[0], int(row[1]))

    def _claim(self, external_execution_id: str, expected_generation: int):
        with self._connection.cursor() as cursor:
            cursor.execute(
                "UPDATE v29_exec.external_obligations "
                "   SET state = 'executing', generation = generation + 1, updated_at = now() "
                " WHERE external_execution_id = %s AND generation = %s AND state = 'planned' "
                "RETURNING state, generation",
                (external_execution_id, expected_generation))
            row = cursor.fetchone()
        if row is None:
            return -2, "conflict"
        return 0, legacy_state_response(OP_CLAIM, external_execution_id, row[0], int(row[1]))

    def _read_state(self, external_execution_id: str, op: int):
        with self._connection.cursor() as cursor:
            cursor.execute(
                "SELECT state, generation FROM v29_exec.external_obligations "
                " WHERE external_execution_id = %s", (external_execution_id,))
            row = cursor.fetchone()
        if row is None:
            return -1, "missing"
        return 0, legacy_state_response(op, external_execution_id, row[0], int(row[1]))

    def _append_evidence(self, execution_id: str, evidence_ref: str):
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
            if cursor.rowcount == 0:
                return -2, "conflict"
        return 0, legacy_append_response(execution_id, evidence_ref)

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
        encoded_id = external_execution_id.encode()
        code = self._lib.v29_owner_dispatch(
            self.transport.callback, encoded_id, len(encoded_id),
            expected_generation, buffer, len(buffer))
        return int(code), buffer.value.decode("utf-8", "replace")

    def is_idle(self) -> int:
        return int(self._lib.v29_owner_is_idle(self.transport.callback))

    def clock_ms(self) -> int:
        return int(self._lib.v29_owner_clock_ms(self.transport.callback))


# ---------------------------------------------------------------------------
# D-G3-01 closure: an independent PostgreSQL-backed LedgerPort.
#
# The callback wire is a versioned strict-JSON envelope.  Python owns SQL and
# exactly one short transaction per operation; Rust owns trait semantics,
# permit custody, response validation, and replay recovery.  No permit id,
# value, pointer, or permit-shaped scalar appears in either direction.
# ---------------------------------------------------------------------------

import json

from v29.exec import ledger as permit_ledger
from v29.exec import model_result as permit_model_result

OP_CLAIM_CORE = 20
OP_BOUNDARY_CORE = 21
OP_REVALIDATE = 22
OP_SETTLE = 23
OP_RECONCILE = 24
OP_REREAD_RECORD = 25
OP_REREAD_BOUNDARY = 26
OP_CREATE_OBLIGATION = 30
OP_RECORD_OUTCOME = 31
OP_CLOCK_SAMPLE = 32
OP_APPROVAL_CHECKPOINT = 33

WIRE_SCHEMA = permit_ledger.WIRE_SCHEMA
TYPED_OPS = {OP_CLAIM_CORE, OP_BOUNDARY_CORE, OP_REVALIDATE, OP_SETTLE, OP_RECONCILE,
             OP_REREAD_RECORD, OP_REREAD_BOUNDARY, OP_CREATE_OBLIGATION, OP_RECORD_OUTCOME, OP_CLOCK_SAMPLE,
             OP_APPROVAL_CHECKPOINT}
COMMIT_STATUSES = {"Committed", "Replay", "Valid", "Adopted", "Debt"}


def strict_json_loads(raw: bytes):
    if len(raw) > 1024 * 1024:
        raise ValueError("byte_limit_exceeded")
    text = raw.decode("utf-8", "strict")
    def pairs(items):
        result = {}
        for key, value in items:
            if not isinstance(key, str):
                raise ValueError("object_key_not_string")
            if key in result:
                raise ValueError("duplicate_key")
            result[key] = value
        return result
    def bad_constant(_):
        raise ValueError("non_finite_number")
    value = json.loads(text, object_pairs_hook=pairs, parse_float=bad_constant,
                       parse_constant=bad_constant)
    def walk(node, depth=1):
        if depth > 64:
            raise ValueError("depth_limit_exceeded")
        if isinstance(node, bool) or node is None or isinstance(node, str):
            return
        if isinstance(node, int):
            if abs(node) > 2**53 - 1:
                raise ValueError("unsafe_integer")
            return
        if isinstance(node, float):
            raise ValueError("float_or_exponent")
        if isinstance(node, list):
            for item in node:
                walk(item, depth + 1)
            return
        if isinstance(node, dict):
            for key, item in node.items():
                if not isinstance(key, str):
                    raise ValueError("object_key_not_string")
                walk(item, depth + 1)
            return
        raise ValueError("unsupported_json_value")
    walk(value)
    return value


def canonical_response(value) -> bytes:
    return permit_ledger.canonical_json_bytes(value)


def decimal_string(value, field: str, maximum: int = 2**63 - 1) -> str:
    if not isinstance(value, str) or not value.isdigit() or int(value) > maximum:
        raise ValueError(f"invalid_{field}")
    return value


def require_exact_object(value, keys, label: str) -> None:
    if not isinstance(value, dict) or set(value) != set(keys):
        raise ValueError(f"invalid_{label}_shape")


def validate_auth(auth) -> None:
    require_exact_object(auth, {"owner", "current_fence", "lease"}, "auth")
    if not auth["owner"] or not isinstance(auth["owner"], str):
        raise ValueError("invalid_owner")
    if not auth["current_fence"] or not isinstance(auth["current_fence"], str):
        raise ValueError("invalid_fence")
    lease = auth["lease"]
    require_exact_object(lease, {"lease_until_ms", "sample"}, "lease")
    decimal_string(lease["lease_until_ms"], "lease_until_ms")
    sample = lease["sample"]
    require_exact_object(sample, {"ledger_time_upper_bound_ms", "captured_at_mono_ms",
                                  "rtt_upper_bound_ms", "valid_until_mono_ms"}, "time_sample")
    decimal_string(sample["ledger_time_upper_bound_ms"], "ledger_time_upper_bound_ms")
    decimal_string(sample["captured_at_mono_ms"], "captured_at_mono_ms")
    decimal_string(sample["valid_until_mono_ms"], "valid_until_mono_ms")
    if sample["rtt_upper_bound_ms"] is not None:
        decimal_string(sample["rtt_upper_bound_ms"], "rtt_upper_bound_ms")


def validate_record(record) -> None:
    require_exact_object(record, {"artifact_ref", "attempt", "budget", "deadline", "execution_id",
                                  "idempotency_key", "input_bytes_sha256", "original_fence",
                                  "original_owner", "retry_policy"}, "record")
    artifact = record["artifact_ref"]
    require_exact_object(artifact, {"approval_id", "artifact_digest", "artifact_mode",
                                    "descriptor_digest", "runtime_digest"}, "artifact_ref")
    retry = record["retry_policy"]
    require_exact_object(retry, {"automatic_retry", "new_attempt", "schema_version"}, "retry_policy")
    if not isinstance(record["attempt"], int) or record["attempt"] < 1:
        raise ValueError("invalid_attempt")
    if not isinstance(record["budget"], dict) or not isinstance(record["deadline"], dict):
        raise ValueError("invalid_budget_or_deadline")


def validate_identity(identity) -> None:
    require_exact_object(identity, {"execution_id", "attempt", "original_fence", "idempotency_key"}, "identity")
    if not isinstance(identity["attempt"], int) or identity["attempt"] < 1:
        raise ValueError("invalid_attempt")


def validate_evidence(evidence) -> None:
    keys = {"artifact_digest", "attempt", "boundary_id", "cleanup_status", "current_fence",
            "execution_id", "exit_code", "idempotency_key", "ledger_time_interval", "manual_debt",
            "monotonic_ms", "observation", "original_fence", "residual_debt", "response_digest",
            "runtime_digest", "schema_version", "stderr_truncated", "signal", "ticket_digest",
            "timed_out", "wire_sha256"}
    require_exact_object(evidence, keys, "evidence")
    interval = evidence["ledger_time_interval"]
    require_exact_object(interval, {"lower_bound_ms", "upper_bound_ms"}, "ledger_time_interval")


def validate_typed_request(op: int, request) -> None:
    if not isinstance(request, dict) or request.get("schema") != WIRE_SCHEMA or request.get("op") != op:
        raise ValueError("invalid_envelope")
    validate_auth(request.get("auth", {})) if "auth" in request else None
    if op == OP_CLAIM_CORE:
        require_exact_object(request, {"schema", "op", "record", "auth", "ticket_digest",
                                       "obligation_required", "expected_obligation_generation"}, "request")
        validate_record(request["record"])
    elif op == OP_BOUNDARY_CORE:
        require_exact_object(request, {"schema", "op", "execution_id", "attempt", "ticket_digest", "owner",
                                       "fence", "boundary_write", "obligation_generation"}, "request")
        if request["obligation_generation"] is not None:
            decimal_string(request["obligation_generation"], "obligation_generation")
    elif op == OP_REVALIDATE:
        require_exact_object(request, {"schema", "op", "record", "auth", "advance_executing",
                                       "obligation_generation"}, "request")
        validate_record(request["record"])
    elif op == OP_SETTLE:
        require_exact_object(request, {"schema", "op", "identity", "auth", "outcome", "outcome_digest",
                                       "obligation_generation"}, "request")
        validate_identity(request["identity"])
    elif op == OP_RECONCILE:
        require_exact_object(request, {"schema", "op", "identity", "auth", "evidence",
                                       "obligation_generation"}, "request")
        validate_identity(request["identity"])
        if not isinstance(request["evidence"], list):
            raise ValueError("invalid_evidence_list")
        for item in request["evidence"]:
            validate_evidence(item)
    elif op in (OP_REREAD_RECORD, OP_REREAD_BOUNDARY):
        require_exact_object(request, {"schema", "op", "execution_id", "attempt"}, "request")
    elif op == OP_CREATE_OBLIGATION:
        require_exact_object(request, {"schema", "op", "envelope"}, "request")
    elif op == OP_RECORD_OUTCOME:
        keys = {"schema", "op", "evidence_id", "evidence", "outcome", "obligation_generation"}
        # The two durable-result sources are mutually exclusive: a tool result is a v25
        # process frame, a model result is a canonical model action body.  The closed set
        # admits at most one of them, and each keeps the exact same five fields.
        result_sources = [name for name in ("tool_result", "model_result") if name in request]
        if len(result_sources) > 1:
            raise ValueError("multiple_result_sources")
        if result_sources:
            keys.add(result_sources[0])
        require_exact_object(request, keys, "request")
        validate_evidence(request["evidence"])
        if result_sources:
            source = result_sources[0]
            metadata = request[source]
            require_exact_object(metadata, {"effect_id", "local_buffer_digest", "outcome", "path",
                                            "response_digest"}, source)
            for field in ("effect_id", "local_buffer_digest", "outcome", "path", "response_digest"):
                if not isinstance(metadata[field], str) or not metadata[field]:
                    raise ValueError(f"invalid_{source}_{field}")
    elif op == OP_APPROVAL_CHECKPOINT:
        require_exact_object(request, {"schema", "op", "approval_ref", "boundary_ref", "obligation_id", "run_id",
                                       "compensation_policy_id"}, "request")
        for field in ("approval_ref", "boundary_ref", "obligation_id", "run_id", "compensation_policy_id"):
            if not isinstance(request[field], str) or not request[field]:
                raise ValueError(f"invalid_{field}")
    elif op == OP_CLOCK_SAMPLE:
        require_exact_object(request, {"schema", "op"}, "request")
    else:
        raise ValueError("unknown_operation")


class PermitAuthorityTransport(LedgerTransport):
    """PostgreSQL callback implementation for the independent native LedgerPort.

    One Python-owned connection, one serialized short transaction per typed op.  The
    transport never adopts a caller-open transaction and never rolls one back: invalid
    preflight is a no-SQL refusal.  Commit acknowledgement is the only success edge.
    """

    def __init__(self, connection, txn_open: bool = False) -> None:
        super().__init__(connection, txn_open=txn_open)
        self.adapter = permit_ledger.attach_connection(permit_ledger.PermitSqlAdapter(), connection)
        self.before_commit_hook = None
        self.after_commit_hook = None
        self.ack_loss_ops = set()
        self.transactions = 0
        self.requests = []
        self.last_error = ""
        self.typed_responses = []
        self.last_transaction_isolation = ""
        # Test-only seam, same category as before_commit_hook/lose_next_ack: when set,
        # it rewrites the already-committed response payload bytes before they are
        # copied to the caller.  SQL execution and the commit decision never see it.
        self.payload_hook = None
        self._typed_lock = threading.Lock()
        self._validate_bind_connection()

    def _validate_bind_connection(self) -> None:
        if getattr(self._connection, "closed", 1) != 0:
            raise ValueError("closed_connection")
        if self._connection.autocommit is not False:
            raise ValueError("autocommit_connection")
        if self._connection.get_transaction_status() != 0:
            raise ValueError("non_idle_connection")

    def _driver_idle(self) -> bool:
        try:
            return (getattr(self._connection, "closed", 1) == 0
                    and self._connection.autocommit is False
                    and self._connection.get_transaction_status() == 0)
        except Exception:
            return False

    def _invoke(self, op, request, request_len, out, out_cap):  # noqa: C901 - transaction boundary
        op = int(op)
        if op == OP_TXN_OPEN:
            # In the permit path the guard is the real psycopg driver state.  The legacy
            # txn_open test override deliberately has no authority here.
            self.calls.append(op)
            return 0 if self._driver_idle() else 1
        if op not in TYPED_OPS:
            return super()._invoke(op, request, request_len, out, out_cap)
        if not self._typed_lock.acquire(blocking=False):
            return self._without_sql(op, out, out_cap, "Invalid", "concurrent_connection_use")
        try:
            return self._invoke_typed_serialized(op, request, request_len, out, out_cap)
        finally:
            self._typed_lock.release()

    def _invoke_typed_serialized(self, op, request, request_len, out, out_cap):  # noqa: C901
        self.calls.append(op)
        try:
            raw = ctypes.string_at(request, request_len) if request else b""
            self.requests.append(raw.decode("utf-8", "replace"))
            typed_request = strict_json_loads(raw)
            validate_typed_request(op, typed_request)
        except Exception:
            return self._without_sql(op, out, out_cap, "Invalid", "malformed_request")

        if getattr(self._connection, "closed", 1) != 0:
            return self._without_sql(op, out, out_cap, "Invalid", "closed_connection")
        if self._connection.autocommit is not False:
            return self._without_sql(op, out, out_cap, "Invalid", "autocommit_connection")
        if self._connection.get_transaction_status() != 0:
            return self._without_sql(op, out, out_cap, "Invalid", "non_idle_connection")

        commit_attempted = False
        try:
            with self._connection.cursor() as cursor:
                # psycopg opens the driver's implicit transaction before this first
                # command.  SET TRANSACTION must therefore be first and is verified
                # before any data access.
                cursor.execute("SET TRANSACTION ISOLATION LEVEL READ COMMITTED")
                if self._connection.get_transaction_status() == 0:
                    return self._rollback_then_typed(op, out, out_cap, "Unknown", "transaction_mode_unverified")
                cursor.execute("SHOW transaction_isolation")
                isolation = str(cursor.fetchone()[0]).replace("_", " ").lower()
                self.last_transaction_isolation = isolation
                if isolation != "read committed":
                    return self._rollback_then_typed(op, out, out_cap, "Unknown", "transaction_mode_unverified")
                cursor.execute("SET LOCAL lock_timeout = '250ms'")
                cursor.execute("SET LOCAL statement_timeout = '2s'")
                cursor.execute("SET LOCAL idle_in_transaction_session_timeout = '5s'")

            response = self._execute_typed(op, typed_request)
            response["op"] = op
            self.typed_responses.append((op, dict(response)))
            status = response.get("status")
            payload = canonical_response(response)
            if self.payload_hook is not None:
                payload = self.payload_hook(op, payload)
            if len(payload) + 1 > out_cap:
                if not self._rollback_verified_idle():
                    return -3
                return -1
            if status not in COMMIT_STATUSES:
                if not self._rollback_verified_idle():
                    return self._write_typed(op, out, out_cap, "Unknown", "rollback_outcome_unknown")
                ctypes.memmove(out, payload, len(payload))
                return len(payload)
            if self.before_commit_hook is not None and self.before_commit_hook(op) is False:
                if not self._rollback_verified_idle():
                    return self._write_typed(op, out, out_cap, "Unknown", "rollback_outcome_unknown")
                return self._write_typed(op, out, out_cap, "Conflict", "pre_commit_fault")

            commit_attempted = True
            try:
                self._connection.commit()
            except Exception as exc:  # noqa: BLE001 - committed vs rolled back is unknowable here
                self.last_error = f"{type(exc).__name__}: {exc}"
                return self._write_typed(op, out, out_cap, "Unknown", "commit_outcome_unknown")
            self.transactions += 1
            if not self._driver_idle():
                return self._write_typed(op, out, out_cap, "Unknown", "commit_outcome_unknown")
            if self.after_commit_hook is not None:
                self.after_commit_hook(op)
            if op in self.ack_loss_ops:
                self.ack_loss_ops.remove(op)
                return -3
            ctypes.memmove(out, payload, len(payload))
            return len(payload)
        except permit_ledger.ObligationRefusal as exc:
            if not self._rollback_verified_idle():
                return self._write_typed(op, out, out_cap, "Unknown", "rollback_outcome_unknown")
            return self._write_typed(op, out, out_cap, "Conflict", str(exc))
        except Exception as exc:  # noqa: BLE001 - classify driver failures closed
            self.last_error = f"{type(exc).__name__}: {exc}"
            if commit_attempted:
                return self._write_typed(op, out, out_cap, "Unknown", "commit_outcome_unknown")
            if not self._rollback_verified_idle():
                return self._write_typed(op, out, out_cap, "Unknown", "rollback_outcome_unknown")
            pgcode = getattr(exc, "pgcode", None)
            if pgcode == "55P03":
                return self._write_typed(op, out, out_cap, "Conflict", "boundary_in_progress")
            if pgcode == "23505":
                return self._write_typed(op, out, out_cap, "Conflict", "durable_identity_conflict")
            return self._write_typed(op, out, out_cap, "Unknown", "storage_outcome_unknown")

    def _rollback_verified_idle(self) -> bool:
        try:
            self._connection.rollback()
        except Exception:
            return False
        return self._driver_idle()

    def _rollback_then_typed(self, op, out, out_cap, status, reason):
        if not self._rollback_verified_idle():
            reason = "rollback_outcome_unknown"
        return self._write_typed(op, out, out_cap, status, reason)

    def _execute_typed(self, op: int, request):
        if op == OP_CLAIM_CORE:
            return self.adapter.claim(request)
        if op == OP_BOUNDARY_CORE:
            return self.adapter.boundary(request)
        if op == OP_REVALIDATE:
            return self.adapter.revalidate(request)
        if op == OP_SETTLE:
            return self.adapter.settle(request)
        if op == OP_RECONCILE:
            return self.adapter.reconcile(request)
        if op == OP_REREAD_RECORD:
            return self.adapter.reread_record(request)
        if op == OP_REREAD_BOUNDARY:
            return self.adapter.reread_boundary(request)
        if op == OP_CREATE_OBLIGATION:
            return self._create_obligation(request["envelope"])
        if op == OP_RECORD_OUTCOME:
            return self.adapter.record_outcome(request)
        if op == OP_CLOCK_SAMPLE:
            return self.adapter.clock_sample(request)
        if op == OP_APPROVAL_CHECKPOINT:
            return self.adapter.approval_checkpoint(request)
        raise ValueError("unknown_operation")

    def _create_obligation(self, envelope):
        if not isinstance(envelope, dict) or envelope.get("schema") != "v29-exec-seam/v1" or envelope.get("method") != "create":
            return {"schema": WIRE_SCHEMA, "status": "Invalid", "reason": "invalid_create_envelope", "facts": {}}
        with self._connection.cursor() as cursor:
            cursor.execute("SELECT v29_exec.obligation_create(%s::bytea)",
                           (permit_ledger.canonical_json_bytes(envelope),))
            raw = cursor.fetchone()[0]
            if isinstance(raw, memoryview):
                raw = raw.tobytes()
            response = json.loads(bytes(raw).decode("utf-8"))
        disposition = response.get("disposition")
        if disposition not in ("committed", "replay"):
            return {"schema": WIRE_SCHEMA, "status": "Invalid", "reason": "obligation_create_refused", "facts": {}}
        # The canonical service disposition is part of the validated contract: a replayed
        # create is honestly reported as Replay and carries no fresh action authority.
        status = "Committed" if disposition == "committed" else "Replay"
        facts = response.get("result")
        if facts is None and isinstance(response.get("obligation"), dict):
            obligation = response["obligation"]
            facts = {key: obligation.get(key) for key in ("generation", "state", "obligation_id")}
        return {"schema": WIRE_SCHEMA, "status": status, "reason": None,
                "facts": facts or {}}

    def _without_sql(self, op, out, out_cap, status, reason):
        return self._write_typed(op, out, out_cap, status, reason)

    def _write_typed(self, op, out, out_cap, status, reason, facts=None):
        payload = canonical_response({"schema": WIRE_SCHEMA, "op": int(op), "status": status, "reason": reason,
                                      "facts": facts or {}})
        if len(payload) + 1 > out_cap:
            return -1
        ctypes.memmove(out, payload, len(payload))
        return len(payload)

    def lose_next_ack(self, op: int) -> None:
        self.ack_loss_ops.add(int(op))

def u64_max_expiry() -> int:
    # Retained only so old imports fail loudly if used: a near-max expiry is not a valid authority.
    raise RuntimeError("u64_max_expiry is not a valid authorization expiry")


def make_auth(owner: str, fence: str, lease_until_ms: int = 2**62) -> dict:
    stamp = str(min(lease_until_ms, 2**63 - 1))
    return {
        "owner": owner,
        "current_fence": fence,
        "lease": {
            "lease_until_ms": stamp,
            "sample": {
                "ledger_time_upper_bound_ms": stamp,
                "captured_at_mono_ms": stamp,
                "rtt_upper_bound_ms": None,
                "valid_until_mono_ms": stamp,
            },
        },
    }


def make_record(execution_id: str, attempt: int, idempotency_key: str, owner: str, fence: str,
                byte: int = 1, unicode_text: str = "") -> dict:
    def digest(value: int) -> str:
        return __import__("hashlib").sha256(bytes([value])).hexdigest()
    artifact_digest = digest((byte + 1) % 251)
    return {
        "artifact_ref": {
            "approval_id": "approval-" + execution_id,
            "artifact_digest": artifact_digest,
            "artifact_mode": "script",
            "descriptor_digest": digest((byte + 2) % 251),
            "runtime_digest": digest((byte + 3) % 251),
        },
        "attempt": attempt,
        "budget": {"max_units": 1, "label": unicode_text} if unicode_text else {"max_units": 1},
        "deadline": {"action_deadline_ms": 250},
        "execution_id": execution_id,
        "idempotency_key": idempotency_key,
        "input_bytes_sha256": digest((byte + 4) % 251),
        "original_fence": fence,
        "original_owner": owner,
        "retry_policy": {
            "automatic_retry": "forbidden",
            "new_attempt": "requires_new_policy_commit",
            "schema_version": "v25-retry-policy-v1",
        },
    }


def _json_bytes(value) -> bytes:
    return permit_ledger.canonical_json_bytes(value)


class NativeOwnerSession:
    """Thread-confined Python driver for the real native LedgerPort session."""

    def __init__(self, transport: PermitAuthorityTransport, owner_route: bool = False,
                 expected_obligation_generation: int = 0) -> None:
        build(with_custody=True)
        self._lib = _library()
        self.transport = transport
        self._lib.v29_owner_session_create.restype = ctypes.c_void_p
        self._lib.v29_owner_session_create.argtypes = [LEDGER_CALL, ctypes.c_uint32, ctypes.c_uint64]
        self._lib.v29_owner_session_free.argtypes = [ctypes.c_void_p]
        self._handle = self._lib.v29_owner_session_create(
            transport.callback, 1 if owner_route else 0, expected_obligation_generation)
        if not self._handle:
            raise RuntimeError("v29_owner_session_create returned null")
        for name, args in {
            "v29_owner_session_claim": [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_size_t,
                                        ctypes.c_char_p, ctypes.c_size_t, ctypes.c_void_p, ctypes.c_size_t],
            "v29_owner_session_boundary": [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t],
            "v29_owner_session_revalidate": [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_size_t,
                                             ctypes.c_char_p, ctypes.c_size_t, ctypes.c_void_p, ctypes.c_size_t],
            "v29_owner_session_settle": [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_size_t,
                                         ctypes.c_char_p, ctypes.c_size_t, ctypes.c_char_p,
                                         ctypes.c_char_p, ctypes.c_void_p, ctypes.c_size_t],
            "v29_owner_session_reconcile": [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_size_t,
                                            ctypes.c_char_p, ctypes.c_size_t, ctypes.c_char_p, ctypes.c_size_t,
                                            ctypes.c_void_p, ctypes.c_size_t],
            "v29_owner_session_reread_record": [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_size_t,
                                                ctypes.c_uint32, ctypes.c_void_p, ctypes.c_size_t],
            "v29_owner_session_reread_boundary": [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_size_t,
                                                  ctypes.c_uint32, ctypes.c_void_p, ctypes.c_size_t],
        }.items():
            function = getattr(self._lib, name)
            function.restype = ctypes.c_int64
            function.argtypes = args

    def close(self) -> None:
        if getattr(self, "_handle", None):
            self._lib.v29_owner_session_free(self._handle)
            self._handle = None

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    def _read(self, code: int, buffer) -> tuple[int, dict]:
        raw = buffer.value
        try:
            body = json.loads(raw.decode("utf-8")) if raw else {}
        except Exception:
            body = {"unparsed": raw.decode("utf-8", "replace")}
        return int(code), body

    def _call(self, function_name: str, *args, capacity: int = 65536):
        buffer = ctypes.create_string_buffer(capacity)
        function = getattr(self._lib, function_name)
        code = function(self._handle, *args, buffer, len(buffer))
        return self._read(int(code), buffer)

    def claim(self, record: dict, auth: dict):
        record_bytes = _json_bytes(record)
        auth_bytes = _json_bytes(auth)
        return self._call("v29_owner_session_claim", record_bytes, len(record_bytes), auth_bytes, len(auth_bytes))

    def boundary(self):
        return self._call("v29_owner_session_boundary")

    def revalidate(self, record: dict, auth: dict):
        record_bytes = _json_bytes(record)
        auth_bytes = _json_bytes(auth)
        return self._call("v29_owner_session_revalidate", record_bytes, len(record_bytes), auth_bytes, len(auth_bytes))

    def settle(self, identity: dict, auth: dict, outcome: str, outcome_digest: str):
        identity_bytes = _json_bytes(identity)
        auth_bytes = _json_bytes(auth)
        return self._call("v29_owner_session_settle", identity_bytes, len(identity_bytes),
                          auth_bytes, len(auth_bytes), outcome.encode(), outcome_digest.encode())

    def reconcile(self, identity: dict, auth: dict, evidence: list[dict]):
        identity_bytes = _json_bytes(identity)
        auth_bytes = _json_bytes(auth)
        evidence_bytes = _json_bytes(evidence)
        return self._call("v29_owner_session_reconcile", identity_bytes, len(identity_bytes),
                          auth_bytes, len(auth_bytes), evidence_bytes, len(evidence_bytes))

    def reread_record(self, execution_id: str, attempt: int):
        return self._call("v29_owner_session_reread_record", execution_id.encode(),
                          len(execution_id), int(attempt))

    def reread_boundary(self, execution_id: str, attempt: int):
        return self._call("v29_owner_session_reread_boundary", execution_id.encode(),
                          len(execution_id), int(attempt))


class PermitAuthority:
    """Backwards-compatible construction hook; new tests use NativeOwnerSession."""

    def __init__(self, transport: PermitAuthorityTransport) -> None:
        self.transport = transport

    def round_trip(self, *_args) -> tuple[int, str]:
        raise RuntimeError("the old probe round trip was removed; use NativeOwnerSession")


def make_obligation_create_envelope(execution_id: str, policy_id: str, request_key: str | None = None,
                                    approval_ref: str | None = None) -> dict:
    """Build the full payload for the existing canonical obligation_create service."""
    import uuid as _uuid
    def uid(name: str) -> str:
        return str(_uuid.uuid5(_uuid.NAMESPACE_URL, "v29-g3:" + execution_id + ":" + name))
    envelope = {
        "schema": "v29-exec-seam/v1",
        "v": 1,
        "principal": "v29-owner",
        "request_key": request_key or (execution_id + "/create/1"),
        "method": "create",
        "payload": {
            "obligation_id": uid("obligation"),
            "external_execution_id": execution_id,
            "origin_execution_id": "origin-" + execution_id,
            "effect_id": uid("effect"),
            "run_id": uid("run"),
            "episode_id": uid("episode"),
            "fiber_id": uid("fiber"),
            "compensation_policy_id": policy_id,
            "compensation_parameters": {},
        },
    }
    if approval_ref is not None:
        envelope["payload"]["approval_ref"] = approval_ref
    return envelope


class NativeOwnerExecute:
    """Driver for the real native owner entry point.

    `trusted_roots` is local host execution context, not part of the durable process
    invocation: entries are `(canonical_root_path, required_owner_uid)` tuples. It is
    required by the native action slot whenever the internal create envelope carries
    `payload.process_invocation`; legacy callers that omit it keep the deterministic
    fixture path byte-for-byte.
    """

    def __init__(self, transport: PermitAuthorityTransport,
                 trusted_roots: list[tuple[str, int]] | None = None) -> None:
        build(with_custody=True)
        self._lib = _library()
        self.transport = transport
        self.trusted_roots = list(trusted_roots) if trusted_roots is not None else None
        self.process_invocation = None
        self.execute_context = None
        self._lib.v29_owner_execute.restype = ctypes.c_int64
        self._lib.v29_owner_execute.argtypes = [
            LEDGER_CALL, ctypes.c_char_p, ctypes.c_size_t, ctypes.c_void_p, ctypes.c_size_t]

    def recover(self, record: dict, auth: dict, evidence_dir: str, obligation_envelope: dict) -> dict:
        """Recover one durable process tool result without entering the spawn path.

        This is the production restart entry for the crash window after a child has
        produced a response but before PostgreSQL promotion/settlement is complete.
        It performs no process preparation and no external IO: the digest-addressed
        local file is the only response authority, and all PostgreSQL mutation goes
        through `ledger.recover_tool_result` in one caller-visible transaction.
        """
        from v29.exec.tool_result import GuardLocalToolResultBuffer

        execution_id = str(record.get("execution_id", "")) if isinstance(record, dict) else ""
        attempt = int(record.get("attempt", 0)) if isinstance(record, dict) else 0
        payload = obligation_envelope.get("payload") if isinstance(obligation_envelope, dict) else None
        effect_id = str(payload.get("effect_id", "")) if isinstance(payload, dict) else ""
        base = {
            "action_attempted": False,
            "effect_id": effect_id,
            "execution_id": execution_id,
            "attempt": attempt,
            "spawn_attempted": False,
        }
        if not execution_id or attempt < 1 or not effect_id \
                or not isinstance(payload, dict) or payload.get("external_execution_id") != execution_id:
            return dict(base, status="Invalid", reason="recovery_identity_invalid")

        probe_error = None
        try:
            slot = GuardLocalToolResultBuffer(evidence_dir, execution_id, attempt).inspect()
        except (OSError, ValueError) as exc:
            slot = None
            probe_error = str(exc)
        if slot is None and probe_error is None:
            return dict(base, status="NoDurableToolResult", reason="tool_result_file_missing")

        connection = self.transport._connection
        if getattr(connection, "closed", 1) != 0 or connection.autocommit is not False:
            return dict(base, status="Invalid", reason="recovery_connection_invalid")
        if connection.get_transaction_status() != 0:
            return dict(base, status="Invalid", reason="recovery_connection_non_idle")

        try:
            recovered = permit_ledger.recover_tool_result(
                connection,
                execution_id=execution_id,
                attempt=attempt,
                effect_id=effect_id,
                evidence_dir=evidence_dir,
                owner=auth.get("owner") if isinstance(auth, dict) else None,
                current_fence=auth.get("current_fence") if isinstance(auth, dict) else None,
            )
            status = str(recovered.get("status", "Unknown"))
            if status in {"Promoted", "Settled", "Replay", "Quarantined"}:
                connection.commit()
                durable = connection.get_transaction_status() == 0
            else:
                connection.rollback()
                durable = False
        except Exception as exc:  # noqa: BLE001 - recovery must fail closed, never respawn
            try:
                connection.rollback()
            except Exception:
                pass
            return dict(base, status="Unknown", reason="recovery_outcome_unknown",
                        detail=f"{type(exc).__name__}: {exc}")
        report = dict(base)
        report.update(recovered)
        report["durable"] = bool(durable)
        if probe_error is not None and "detail" not in report:
            report["detail"] = probe_error
        return report

    def execute(self, record: dict, auth: dict, evidence_dir: str, obligation_envelope: dict) -> tuple[int, dict]:
        payload = obligation_envelope.get("payload") if isinstance(obligation_envelope, dict) else None
        self.process_invocation = copy.deepcopy(payload.get("process_invocation")) if isinstance(payload, dict) else None
        self.execute_context = None
        request = {
            "schema": "v29-owner-execute/v1",
            "record": record,
            "auth": auth,
            "evidence_dir": evidence_dir,
            "obligation_envelope": obligation_envelope,
        }
        if self.trusted_roots is not None:
            self.execute_context = {
                "trusted_roots": [
                    {"owner_uid": int(owner_uid), "path": str(path)}
                    for path, owner_uid in self.trusted_roots
                ],
            }
            request["process_context"] = copy.deepcopy(self.execute_context)
        raw = _json_bytes(request)
        buffer = ctypes.create_string_buffer(65536)
        code = self._lib.v29_owner_execute(self.transport.callback, raw, len(raw), buffer, len(buffer))
        body_raw = buffer.value
        try:
            body = json.loads(body_raw.decode("utf-8")) if body_raw else {}
        except Exception:
            body = {"unparsed": body_raw.decode("utf-8", "replace")}
        return int(code), body


def validate_model_action_request(request: bytes) -> bytes:
    """Re-check the opaque A4 model request before it crosses the C boundary.

    The Rust entry performs the same closed checks; doing them here as well keeps a
    malformed request a zero-send local refusal instead of a typed owner failure.
    """
    if not isinstance(request, (bytes, bytearray, memoryview)):
        raise ValueError("model_request_not_bytes")
    raw = bytes(request)
    if not raw or len(raw) > MODEL_ACTION_REQUEST_MAX_BYTES:
        raise ValueError("malformed_model_request")
    try:
        value = strict_json_loads(raw)
    except Exception as exc:  # noqa: BLE001 - malformed input is a typed refusal
        raise ValueError("malformed_model_request") from exc
    if canonical_response(value) != raw:
        raise ValueError("model_request_not_canonical")
    return raw


class NativeOwnerModelExecute:
    """Driver for the B3-M owner entry: frozen owner custody, one model action slot.

    The frozen Python call seam is::

        owner = NativeOwnerModelExecute(transport)
        code, report = owner.execute_model(
            record=..., auth=..., evidence_dir=..., obligation_envelope=...,
            model_request=<opaque canonical JSON bytes>, callback=<ModelActionCallback>)

    This layer holds no network client, reads no environment variable, and never
    accepts or prints a credential.  `callback` owns HTTP/SSE/sink work; every exception
    it raises is converted to a nonzero C return here, so nothing crosses the C boundary
    as a silent success.  Model requests are canonical JSON of at most 64 KiB and are
    not interpreted by this layer.
    """

    def __init__(self, transport: PermitAuthorityTransport) -> None:
        build(with_custody=True)
        self._lib = _library()
        self.transport = transport
        self.callback_invocations = 0
        self.callback_error = ""
        self.response_error = ""
        self.last_request = b""
        self.last_response = b""
        self._action_callback = None
        self._lib.v29_owner_execute_model_v1.restype = ctypes.c_int64
        self._lib.v29_owner_execute_model_v1.argtypes = [
            LEDGER_CALL, MODEL_ACTION_ABI, ctypes.c_void_p, ctypes.c_char_p, ctypes.c_size_t,
            ctypes.c_void_p, ctypes.c_size_t,
        ]

    def _bind_callback(self, callback: "ModelActionCallback") -> None:
        owner = self

        def invoke(_context, request_ptr, request_len, remaining_ms,
                   response_ptr, response_cap, response_len_ptr) -> int:
            # Nothing may propagate across the C boundary: ctypes would swallow a
            # Python exception and the owner would see a silent success.
            try:
                owner.callback_invocations += 1
                raw_request = ctypes.string_at(request_ptr, request_len) if request_ptr else b""
                owner.last_request = raw_request
                result = callback(raw_request, int(remaining_ms))
                if not isinstance(result, (bytes, bytearray, memoryview)):
                    owner.response_error = "model_response_not_bytes"
                    return MODEL_ACTION_RESPONSE_INVALID
                payload = bytes(result)
                owner.last_response = payload
                if not payload:
                    owner.response_error = "model_response_empty"
                    return MODEL_ACTION_RESPONSE_MISSING
                capacity = min(int(response_cap), MODEL_ACTION_RESPONSE_MAX_BYTES)
                if len(payload) > capacity:
                    owner.response_error = "model_response_too_large"
                    return MODEL_ACTION_RESPONSE_TOO_LARGE
                try:
                    permit_model_result.validate_model_action_response_bytes(payload)
                except ValueError as exc:
                    owner.response_error = str(exc)
                    return MODEL_ACTION_RESPONSE_INVALID
                ctypes.memmove(response_ptr, payload, len(payload))
                response_len_ptr[0] = len(payload)
                return MODEL_ACTION_OK
            except BaseException as exc:  # noqa: BLE001 - the boundary must return a code
                owner.callback_error = f"{type(exc).__name__}: {exc}"
                return MODEL_ACTION_ERROR

        self._action_callback = MODEL_ACTION_ABI(invoke)

    def execute_model(self, *, record: dict, auth: dict, evidence_dir: str,
                      obligation_envelope: dict, model_request: bytes,
                      callback: "ModelActionCallback") -> tuple[int, dict]:
        """Run one owner flow whose only external action is `callback`."""
        self.callback_invocations = 0
        self.callback_error = ""
        self.response_error = ""
        self.last_request = b""
        self.last_response = b""
        def refusal(reason: str) -> tuple[int, dict]:
            return 1, {
                "action_attempted": False,
                "reason": reason,
                "schema": OWNER_EXECUTE_REPORT_SCHEMA,
                "stage": "input",
            }
        try:
            request_bytes = validate_model_action_request(model_request)
        except ValueError as exc:
            return refusal(str(exc))
        if not callable(callback):
            return refusal("model_callback_not_callable")
        request = {
            "schema": MODEL_OWNER_EXECUTE_SCHEMA,
            "record": record,
            "auth": auth,
            "evidence_dir": evidence_dir,
            "obligation_envelope": obligation_envelope,
            "model_request": request_bytes.decode("utf-8"),
        }
        try:
            raw = _json_bytes(request)
        except (TypeError, ValueError):
            return refusal("malformed_model_request")
        self._bind_callback(callback)
        buffer = ctypes.create_string_buffer(65536)
        code = self._lib.v29_owner_execute_model_v1(
            self.transport.callback, self._action_callback, None, raw, len(raw),
            buffer, len(buffer))
        body_raw = buffer.value
        try:
            body = json.loads(body_raw.decode("utf-8")) if body_raw else {}
        except Exception:
            body = {"unparsed": body_raw.decode("utf-8", "replace")}
        return int(code), body
