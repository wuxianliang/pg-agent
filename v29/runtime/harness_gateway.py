"""V29 G5H H2a-02: synchronous ``HarnessGateway`` over G5.

This module is the Host-side adapter between the existing G4 ``ProviderGateway``
boundary and the G5 wasm executor.  It implements only the H2a ``tool_call``
path:

* ``HarnessGateway`` implements ``ProviderGateway`` and accepts ``tool_call``
  dispatches.  ``listener_call`` and ``model_call`` are rejected with zero
  execution, zero attempt events, and zero settlement writes.
* The trusted claim context must be present in ``GatewayDispatch.context``.
  Required fields are ``attempt``, ``fence``, ``owner``, ``episode_id``,
  ``fiber_id``, ``effect_id``, and ``binding_digest``.  Optional
  ``run_id``/``generation`` pair and optional ``harness_attempt_id`` /
  ``episode_epoch`` fields are honoured when supplied.  The current ``CordisSqlDriver`` dispatch context
  does not yet carry these fields; H2a-03 must wire them from ``DriverStep.token``
  and the claim row without changing ``worker.py``.
* A valid tool dispatch becomes a ``v29-harness-envelope-v1`` request.  Its
  ``call.key``, ``call.op``, and ``call.input`` come from ``dispatch.input``;
  its budget and frozen S1 identity come from ``HarnessGatewayConfig``.
* The injected ``invoker(request_bytes) -> response_bytes`` is called exactly
  once.  The production implementation is ``G5Invoker``, which wraps the
  request bytes as a G5 native envelope ``input`` and calls
  ``pgagent_wasm.execute_step(%s)``.
* Harness response bytes are decoded with ``harness_protocol.decode_response``.
  ``ok`` output is decoded by the injected ``output_decoder(key, bytes)`` into a
  business mapping; raw output bytes are never placed in ``ExecutionResult.value``.
* The optional ``attempt_recorder`` is invoked once after a terminal outcome
  with an in-memory record describing the attempt (including the event kinds
  ``harness.dispatched``/``harness.settled``/``harness.unknown`` that a caller
  should append through ``v29_cordis.harness_event_append``).  Recording failure
  never changes a definite success into failure; it adds
  ``residual_debt={"reason": "harness_event_append_failed"}``.
* Gateway-level duplicate dispatch protection is durable and mandatory on the
  executable path.  ``HarnessGatewayConfig`` carries two ports:

  - ``admission``: the T1 attempt-admission authority (for example
    :class:`v29.runtime.harness_attempts.SqlAttemptAdmission`).  ``send`` calls
    ``admission.admit(record, prepared_request, claim_owner=<claim token owner>)``
    after the kind/claim/pre-boundary checks and after the canonical request and
    digests are built.  Only a ``fresh`` decision may execute.
  - ``execution``: the execution port.  The production composition is
    :class:`v29.runtime.harness_dispatch.G5DispatchTransaction` (one writer
    connection, one transaction, one commit, and it owns the attempt events).
    ``SingleShotExecution`` is the minimal stateless port used by unit gates.

  If ``admission`` is ``None`` the gateway fails closed with
  ``send_uncertain``/``admission_unavailable`` and ``settlement="withheld"``;
  if ``execution`` is ``None`` it fails closed with ``dispatch_unavailable``.
  If the configured recorder cannot supply the prepared identity material the
  gateway fails closed with ``recorder_unavailable``.  In every one of those
  paths, and for every non-``fresh`` admission decision, the invoker is never
  called and the result is withheld so a caller cannot settle the attempt.
  ``withheld`` results are exactly the ones the worker guard rejects.

  ``slot_lookup``/``slot_store``/``replay_result`` are retained only as
  deprecated test hooks.  They are consulted *after* a ``fresh`` admission and
  can never authorize execution; a gateway without ``admission`` never consults
  them and never executes.  The ``G5DispatchTransaction`` port owns its own
  attempt events, so the gateway skips both the post-hoc recorder call and the
  slot hooks for it; recording through the slot hooks must not be mistaken for
  durable authority.

No listener, process, streaming, SQL writer, transaction composition, or
second authority is implemented here.  Live G5 integration belongs to the
minimal composition in :mod:`v29.runtime.harness_dispatch`.
"""
from __future__ import annotations

import base64
import binascii
import inspect
import json
import uuid
from dataclasses import dataclass, field, replace
from typing import Any, Callable, Mapping

from v29.runtime import harness_protocol as hp
from v29.runtime.gateway import (
    ExecutionResult,
    GatewayDispatch,
    ProviderCapabilities,
    ProviderOwner,
)
from v29.runtime.harness_attempts import (
    AttemptIdentity,
    AttemptIdentityError,
    FrozenTarget,
    build_attempt_record,
)

S1_PROFILE = "s1_wasm"
S3_PROFILE = "s3_process"
SUPPORTED_DISPATCH_KINDS = frozenset({"tool_call"})
LISTENER_NOT_SUPPORTED_IN_H2A = "listener_not_supported_in_h2a"
OPERATION_NOT_ALLOWED = "operation_not_allowed"
HARNESS_EVENT_APPEND_FAILED = "harness_event_append_failed"
EVENT_CONFLICT = "event_conflict"
SLOT_LOOKUP_FAILED = "slot_lookup_failed"
SLOT_STORE_FAILED = "slot_store_failed"
SLOT_REPLAY_FAILED = "slot_replay_failed"
ADMISSION_UNAVAILABLE = "admission_unavailable"
DISPATCH_UNAVAILABLE = "dispatch_unavailable"
RECORDER_UNAVAILABLE = "recorder_unavailable"
ADMISSION_ERROR = "admission_error"
REPLAY_UNAVAILABLE = "replay_unavailable"
ATTEMPT_CONFLICT = "attempt_conflict"
ATTEMPT_PENDING = "attempt_pending"
ATTEMPT_UNKNOWN = "attempt_unknown"
INTEGRITY_ERROR = "integrity_error"
STALE_CLAIM = "stale_claim"
PRE_BOUNDARY_NOT_SENT = "pre_boundary_not_sent"
DISPATCH_FAILED = "dispatch_failed"
DEFAULT_EXPECTED_ENTITY_SEQ = 1

CLAIM_CONTEXT_FIELDS = (
    "attempt",
    "fence",
    "owner",
    "episode_id",
    "fiber_id",
    "effect_id",
    "binding_digest",
)
DETERMINISTIC_EXECUTION_CODES = frozenset({
    "executor_unwired",
    "guest_trap",
    "guest_denied",
    "guest_error",
    "invalid_response",
})

G5_EXECUTE_SQL = "SELECT pgagent_wasm.execute_step(%s)"
HARNESS_EVENT_KINDS = frozenset({
    "harness.dispatched",
    "harness.settled",
    "harness.unknown",
})


def _is_bytes(value: Any) -> bool:
    return isinstance(value, (bytes, bytearray, memoryview))


def _as_bytes(value: Any) -> bytes | None:
    if isinstance(value, memoryview):
        return value.tobytes()
    if isinstance(value, (bytes, bytearray)):
        return bytes(value)
    return None


def _derive_attempt_id(effect_id: str, attempt: int, fence: int) -> str:
    """Deterministically derive the Host-owned attempt identity for a claim.

    The attempt id is not guest supplied.  It is derived only when the Host
    context did not already carry an explicit ``harness_attempt_id``.  The
    derivation is stable for the exact claim identity ``effect_id/attempt/fence``
    so recovery of the same claim recovers the same attempt identity.
    """

    name = f"v29-harness-attempt:{effect_id}:{attempt}:{fence}"
    return str(uuid.uuid5(uuid.NAMESPACE_URL, name))


# ---------------------------------------------------------------------------
# Exceptions raised by G5Invoker
# ---------------------------------------------------------------------------


class G5InvocationError(Exception):
    """Typed G5 invocation failure.

    ``deterministic`` is true only when the G5 public result proves a definite
    execution outcome.  Untyped exceptions and malformed public results stay
    non-deterministic so the gateway conservatively reports ``send_uncertain``.
    """

    def __init__(
        self,
        code: str = "internal_error",
        *,
        reason_code: str | None = None,
        outcome: str | None = None,
        entered: int | None = None,
        step_execution_id: str | None = None,
        deterministic: bool = False,
        detail: str = "",
    ) -> None:
        self.code = code
        self.reason_code = reason_code
        self.outcome = outcome
        self.entered = entered
        self.step_execution_id = step_execution_id
        self.deterministic = deterministic
        self.detail = detail
        message = code
        if reason_code:
            message = f"{code}: {reason_code}"
        if detail:
            message = f"{message} ({detail})"
        super().__init__(message)


class G5NativeRefusal(G5InvocationError):
    """Public G5 refusal (for example ``executor_unwired``).

    The public ``execute_step`` result masks native pre-guest refusal details.
    The Host preserves only the public semantics: ``executor_unwired``.
    """

    def __init__(
        self,
        *,
        reason_code: str = "executor_unwired",
        outcome: str | None = None,
        entered: int | None = None,
        step_execution_id: str | None = None,
    ) -> None:
        super().__init__(
            "executor_unwired",
            reason_code=reason_code,
            outcome=outcome,
            entered=entered,
            step_execution_id=step_execution_id,
            deterministic=True,
        )


class G5ExecutionFailure(G5InvocationError):
    """Definite G5 trap/denied evidence for an executed guest."""

    def __init__(
        self,
        code: str,
        *,
        reason_code: str | None = None,
        outcome: str | None = None,
        entered: int | None = None,
        step_execution_id: str | None = None,
    ) -> None:
        if code not in {"guest_trap", "guest_denied"}:
            raise ValueError("G5ExecutionFailure code must be guest_trap or guest_denied")
        super().__init__(
            code,
            reason_code=reason_code,
            outcome=outcome,
            entered=entered,
            step_execution_id=step_execution_id,
            deterministic=True,
        )


class G5InvalidOutput(G5InvocationError):
    """G5 reported ``ok`` but the public output bytes could not be extracted."""

    def __init__(
        self,
        *,
        reason_code: str | None = None,
        step_execution_id: str | None = None,
    ) -> None:
        super().__init__(
            "invalid_response",
            reason_code=reason_code,
            outcome="ok",
            entered=1,
            step_execution_id=step_execution_id,
            deterministic=True,
        )


class G5KnownNotSent(G5InvocationError):
    """Trusted Host pre-boundary negative evidence (never fabricated by G5)."""

    def __init__(self, *, reason_code: str | None = None) -> None:
        super().__init__("known_not_sent", reason_code=reason_code, deterministic=True)


# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class HarnessGatewayConfig:
    """Frozen Host configuration for one S1 HarnessGateway.

    ``budget`` is the six-key S1 budget from HC section 5.5.  It is used both
    for the Harness request and for the G5 native envelope; callers cannot
    widen it through ``dispatch.input``.

    ``admission`` and ``execution`` are the executable-path ports.  Both must be
    present for any execution to happen; either one missing makes the gateway
    fail closed.  The legacy slot hooks stay at the end of the positional field
    order so the pre-admission positional construction keeps working.
    """

    budget: Mapping[str, int]
    profile: str
    admission_id: str
    build_id: str
    logical_artifact_id: str
    invoker: Callable[[bytes], bytes]
    output_decoder: Callable[[str, bytes], Mapping[str, Any]]
    attempt_recorder: Callable[..., Any] | None = None
    slot_lookup: Callable[[str, int], Mapping[str, Any] | None] | None = None
    slot_store: Callable[[str, int, Mapping[str, Any]], None] | None = None
    replay_result: Callable[[Mapping[str, Any]], ExecutionResult] | None = None
    admission: Any = None
    execution: Any = None

    def __post_init__(self) -> None:
        if not isinstance(self.budget, Mapping):
            raise ValueError("budget must be a mapping")
        budget = dict(self.budget)
        hp.validate_budget(budget)
        object.__setattr__(self, "budget", budget)
        if self.profile != S1_PROFILE:
            raise ValueError("HarnessGateway only accepts the s1_wasm profile")
        for field_name in ("admission_id", "build_id", "logical_artifact_id"):
            hp.validate_uuid_text(getattr(self, field_name), label=field_name)
        if not callable(self.invoker):
            raise ValueError("invoker must be callable")
        if not callable(self.output_decoder):
            raise ValueError("output_decoder must be callable")
        if self.attempt_recorder is not None and not callable(self.attempt_recorder):
            raise ValueError("attempt_recorder must be callable")
        for field_name in ("slot_lookup", "slot_store", "replay_result"):
            value = getattr(self, field_name)
            if value is not None and not callable(value):
                raise ValueError(f"{field_name} must be callable")
        if self.admission is not None and not callable(getattr(self.admission, "admit", None)):
            raise ValueError("admission must expose a callable admit")
        if self.execution is not None and not callable(getattr(self.execution, "execute", None)):
            raise ValueError("execution must expose a callable execute")


# ---------------------------------------------------------------------------
# G5Invoker
# ---------------------------------------------------------------------------


class G5Invoker:
    """Production invoker: wrap request bytes and call ``execute_step``.

    The invoker never commits by default.  H2a-03's transaction composition
    owns the commit boundary so that the G5 receipt, Cordis settlement, and
    Harness terminal event can be composed atomically.  Passing
    ``commit=True`` is available only for explicitly standalone callers.
    """

    def __init__(
        self,
        connection: Any,
        config: Any = None,
        *positional: Any,
        admission_id: str | None = None,
        build_id: str | None = None,
        logical_artifact_id: str | None = None,
        budget: Mapping[str, int] | None = None,
        commit: bool = False,
    ) -> None:
        if connection is None:
            raise ValueError("connection is required")
        if positional:
            if (
                isinstance(config, str)
                and len(positional) == 3
                and admission_id is None
                and build_id is None
                and logical_artifact_id is None
                and budget is None
            ):
                admission_id, build_id, logical_artifact_id, budget = (
                    config, positional[0], positional[1], positional[2],
                )
                config = None
            else:
                raise TypeError("unexpected positional arguments for G5Invoker")
        if config is not None:
            if isinstance(config, Mapping):
                supplied_profile = config.get("profile")
                if supplied_profile is not None and supplied_profile != S1_PROFILE:
                    raise ValueError("G5Invoker only accepts the s1_wasm profile")
                admission_id = admission_id if admission_id is not None else config.get("admission_id")
                build_id = build_id if build_id is not None else config.get("build_id")
                logical_artifact_id = (
                    logical_artifact_id
                    if logical_artifact_id is not None
                    else config.get("logical_artifact_id")
                )
                budget = budget if budget is not None else config.get("budget")
            else:
                supplied_profile = getattr(config, "profile", None)
                if supplied_profile is not None and supplied_profile != S1_PROFILE:
                    raise ValueError("G5Invoker only accepts the s1_wasm profile")
                admission_id = (
                    admission_id if admission_id is not None else getattr(config, "admission_id", None)
                )
                build_id = build_id if build_id is not None else getattr(config, "build_id", None)
                logical_artifact_id = (
                    logical_artifact_id
                    if logical_artifact_id is not None
                    else getattr(config, "logical_artifact_id", None)
                )
                budget = budget if budget is not None else getattr(config, "budget", None)
        if admission_id is None or build_id is None or logical_artifact_id is None:
            raise ValueError("admission_id, build_id, and logical_artifact_id are required")
        if budget is None:
            raise ValueError("budget is required")
        if not isinstance(budget, Mapping):
            raise ValueError("budget must be a mapping")
        budget_copy = dict(budget)
        hp.validate_budget(budget_copy)
        hp.validate_uuid_text(admission_id, label="admission_id")
        hp.validate_uuid_text(build_id, label="build_id")
        hp.validate_uuid_text(logical_artifact_id, label="logical_artifact_id")
        if type(commit) is not bool:
            raise ValueError("commit must be a boolean")
        self.connection = connection
        self.admission_id = admission_id
        self.build_id = build_id
        self.logical_artifact_id = logical_artifact_id
        self.budget = budget_copy
        self.commit = commit
        # Every ``execute_step`` call goes through :meth:`_execute`; the counter
        # is incremented before ``cursor.execute`` so a denied/failed call is
        # still counted (R1 execute-count evidence depends on it).
        self.execute_calls = 0

    def build_envelope(self, request_bytes: bytes) -> bytes:
        if not _is_bytes(request_bytes):
            raise TypeError("request_bytes must be bytes-like")
        document = {
            "v": 1,
            "admission_id": self.admission_id,
            "budget": dict(self.budget),
            "build_id": self.build_id,
            "input": bytes(request_bytes),
            "logical_artifact_id": self.logical_artifact_id,
        }
        return hp.encode_cbor(document)

    @staticmethod
    def _parse_public_result(raw: Any) -> dict[str, Any]:
        if isinstance(raw, memoryview):
            raw = raw.tobytes()
        if isinstance(raw, (bytes, bytearray)):
            try:
                text = bytes(raw).decode("utf-8")
            except UnicodeDecodeError as exc:
                raise G5InvocationError(
                    "internal_error", reason_code="invalid_public_utf8", detail=type(exc).__name__,
                ) from exc
        elif isinstance(raw, str):
            text = raw
        else:
            raise G5InvocationError(
                "internal_error",
                reason_code="invalid_public_type",
                detail=type(raw).__name__,
            )
        try:
            document = json.loads(text)
        except (TypeError, ValueError) as exc:
            raise G5InvocationError(
                "internal_error", reason_code="invalid_public_json", detail=type(exc).__name__,
            ) from exc
        if not isinstance(document, dict):
            raise G5InvocationError("internal_error", reason_code="invalid_public_shape")
        return document

    @staticmethod
    def _extract_output(document: Mapping[str, Any]) -> bytes:
        disposition = document.get("disposition")
        step_execution_id = document.get("step_execution_id")
        if not isinstance(step_execution_id, str):
            step_execution_id = None
        if disposition == "ok":
            encoded = document.get("output_b64")
            if not isinstance(encoded, str):
                raise G5InvalidOutput(reason_code="output_missing", step_execution_id=step_execution_id)
            try:
                return base64.b64decode(encoded, validate=True)
            except (binascii.Error, ValueError) as exc:
                raise G5InvalidOutput(
                    reason_code="invalid_output_base64", step_execution_id=step_execution_id,
                ) from exc
        if disposition == "refused":
            outcome = document.get("outcome")
            reason_code = document.get("reason_code")
            if not isinstance(reason_code, str):
                reason_code = None
            entered = document.get("entered")
            if type(entered) is not int:
                entered = None
            if outcome == "trap":
                raise G5ExecutionFailure(
                    "guest_trap",
                    reason_code=reason_code,
                    outcome="trap",
                    entered=entered,
                    step_execution_id=step_execution_id,
                )
            if outcome == "denied":
                raise G5ExecutionFailure(
                    "guest_denied",
                    reason_code=reason_code,
                    outcome="denied",
                    entered=entered,
                    step_execution_id=step_execution_id,
                )
            raise G5NativeRefusal(
                reason_code=reason_code or "executor_unwired",
                outcome=outcome if isinstance(outcome, str) else None,
                entered=entered,
                step_execution_id=step_execution_id,
            )
        raise G5InvocationError(
            "internal_error",
            reason_code="unexpected_public_disposition",
            detail=repr(disposition),
        )

    def _execute(self, request_bytes: bytes) -> tuple[dict[str, Any], bytes]:
        """Call ``execute_step`` exactly once and return the parsed document.

        The public result document is returned in addition to the guest output
        bytes so a caller that needs ``step_execution_id`` (R1-02 T2) does not
        have to re-parse or re-execute.  ``execute_calls`` counts the attempt
        before the SQL call, including denied/failed calls.
        """
        envelope = self.build_envelope(request_bytes)
        self.execute_calls += 1
        with self.connection.cursor() as cursor:
            cursor.execute(G5_EXECUTE_SQL, (envelope,))
            row = cursor.fetchone()
        if row is None:
            raise G5InvocationError("internal_error", reason_code="missing_public_result")
        if self.commit:
            self.connection.commit()
        if isinstance(row, Mapping):
            raw = row.get("execute_step")
            if raw is None and len(row) == 1:
                raw = next(iter(row.values()))
        else:
            try:
                raw = row[0]
            except (TypeError, IndexError, KeyError) as exc:
                raise G5InvocationError(
                    "internal_error", reason_code="invalid_public_row", detail=type(exc).__name__,
                ) from exc
        document = self._parse_public_result(raw)
        return document, self._extract_output(document)

    def invoke_document(self, request_bytes: bytes) -> tuple[dict[str, Any], bytes]:
        """Return ``(public result document, guest output bytes)``.

        Kept separate from :meth:`invoke` so the historical ``invoke`` contract
        (guest bytes only) stays byte-for-byte compatible for existing callers.
        """

        return self._execute(request_bytes)

    def invoke(self, request_bytes: bytes) -> bytes:
        document, output = self._execute(request_bytes)
        del document
        return output

    __call__ = invoke


# ---------------------------------------------------------------------------
# Execution ports and the shared response mapping
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class AttemptExecution:
    """One execution attempt's result plus the metadata of the record path."""

    result: ExecutionResult
    response: Mapping[str, Any] | None = None
    response_bytes: bytes | None = None
    event_kinds: tuple[str, ...] = ()
    outcome: str | None = None
    executed: bool = False
    g5_reason_code: str | None = None
    g5_outcome: str | None = None
    step_execution_id: str | None = None


@dataclass(frozen=True)
class DispatchExecutionRequest:
    """Everything an execution port needs for one admitted attempt."""

    request_bytes: bytes
    request: Mapping[str, Any]
    claim: Mapping[str, Any]
    dispatch: GatewayDispatch
    output_decoder: Callable[[str, bytes], Mapping[str, Any]]
    output_budget: int
    record: Mapping[str, Any] = field(default_factory=dict)


def error_result(code: str) -> ExecutionResult:
    return ExecutionResult("responded_error", error={"code": code}, cleanup="complete")


def _response_wall_ms(response: Mapping[str, Any]) -> int:
    usage = response.get("usage")
    if isinstance(usage, Mapping):
        wall_ms = usage.get("wall_ms")
        if type(wall_ms) is int:
            return wall_ms
    return 0


def uncertain_result(reason: str, **debt: Any) -> ExecutionResult:
    payload: dict[str, Any] = {"reason": reason}
    payload.update(debt)
    return ExecutionResult("send_uncertain", cleanup="unknown", residual_debt=payload)


def map_response_bytes(
    raw_response: Any,
    *,
    call_key: str | None,
    output_decoder: Callable[[str, bytes], Mapping[str, Any]],
    output_budget: int,
) -> AttemptExecution:
    """Map one successful invoker response to an ``AttemptExecution``.

    This is the single response -> ``ExecutionResult`` mapping shared by
    ``SingleShotExecution`` and :class:`G5DispatchTransaction`; there is no
    second decoder that could disagree about a disposition or digest.
    """

    try:
        response = hp.decode_response(
            raw_response, kind="dispatch", output_budget=output_budget,
        )
    except hp.HarnessProtocolError:
        return AttemptExecution(
            result=error_result("invalid_response"),
            event_kinds=("harness.dispatched", "harness.settled"),
            outcome="failed",
            executed=True,
        )
    except Exception:  # noqa: BLE001 - malformed external bytes stay definite failure
        return AttemptExecution(
            result=error_result("invalid_response"),
            event_kinds=("harness.dispatched", "harness.settled"),
            outcome="failed",
            executed=True,
        )
    response_bytes = _as_bytes(raw_response)
    disposition = response["disposition"]
    wall_ms = _response_wall_ms(response)
    if disposition == "ok":
        try:
            decoded = output_decoder(call_key, response["output"])
            if not isinstance(decoded, Mapping):
                raise ValueError("output_decoder did not return a mapping")
            value = dict(decoded)
        except Exception:  # noqa: BLE001 - decoder failure is a protocol failure
            result = error_result("output_schema_mismatch")
            return AttemptExecution(
                result=result,
                response=response,
                response_bytes=response_bytes,
                event_kinds=("harness.dispatched", "harness.settled"),
                outcome="failed",
                executed=True,
            )
        result = ExecutionResult(
            "responded_ok", value=value, cleanup="complete", wall_ms=wall_ms,
        )
        return AttemptExecution(
            result=result,
            response=response,
            response_bytes=response_bytes,
            event_kinds=("harness.dispatched", "harness.settled"),
            outcome="succeeded",
            executed=True,
        )
    if disposition in {"error", "refused"}:
        code = response["error"]["code"]
        result = ExecutionResult(
            "responded_error", error={"code": code}, cleanup="complete", wall_ms=wall_ms,
        )
        return AttemptExecution(
            result=result,
            response=response,
            response_bytes=response_bytes,
            event_kinds=("harness.dispatched", "harness.settled"),
            outcome="failed",
            executed=True,
        )
    if disposition == "unknown":
        result = ExecutionResult(
            "send_uncertain",
            cleanup="unknown",
            residual_debt={"reason": "harness_unknown"},
            wall_ms=wall_ms,
        )
        return AttemptExecution(
            result=result,
            response=response,
            response_bytes=response_bytes,
            event_kinds=("harness.dispatched", "harness.unknown"),
            outcome="unknown",
            executed=True,
        )
    # ``decode_response`` closes the disposition set; keep a definite failure
    # for anything unexpected rather than inventing success.
    return AttemptExecution(
        result=error_result("invalid_response"),
        response=response,
        response_bytes=response_bytes,
        event_kinds=("harness.dispatched", "harness.settled"),
        outcome="failed",
        executed=True,
    )


def classify_invocation_error(exc: BaseException) -> AttemptExecution:
    """Map an invoker exception to the same dispositions the gateway defines."""

    if isinstance(exc, G5NativeRefusal):
        result = error_result("executor_unwired")
        return AttemptExecution(
            result=result,
            event_kinds=("harness.settled",),
            outcome="failed",
            executed=False,
            g5_reason_code=exc.reason_code,
            g5_outcome=exc.outcome,
            step_execution_id=exc.step_execution_id,
        )
    if isinstance(exc, G5ExecutionFailure):
        executed = bool(exc.entered) if exc.entered is not None else True
        event_kinds = (
            ("harness.dispatched", "harness.settled")
            if executed
            else ("harness.settled",)
        )
        return AttemptExecution(
            result=error_result(exc.code),
            event_kinds=event_kinds,
            outcome="failed",
            executed=executed,
            g5_reason_code=exc.reason_code,
            g5_outcome=exc.outcome,
            step_execution_id=exc.step_execution_id,
        )
    if isinstance(exc, G5InvocationError):
        if exc.deterministic and exc.code == "known_not_sent":
            return AttemptExecution(
                result=ExecutionResult("known_not_sent", cleanup="complete"),
                outcome=None,
                executed=False,
                g5_reason_code=exc.reason_code,
                step_execution_id=exc.step_execution_id,
            )
        if exc.deterministic and exc.code in DETERMINISTIC_EXECUTION_CODES:
            if exc.code == "executor_unwired":
                event_kinds: tuple[str, ...] = ("harness.settled",)
                executed = False
            else:
                event_kinds = ("harness.dispatched", "harness.settled")
                executed = True
            return AttemptExecution(
                result=error_result(exc.code),
                event_kinds=event_kinds,
                outcome="failed",
                executed=executed,
                g5_reason_code=exc.reason_code,
                g5_outcome=exc.outcome,
                step_execution_id=exc.step_execution_id,
            )
        return AttemptExecution(
            result=uncertain_result("send_exception", error_type=type(exc).__name__),
            event_kinds=("harness.unknown",),
            outcome="unknown",
            executed=False,
            g5_reason_code=exc.reason_code,
            g5_outcome=exc.outcome,
            step_execution_id=exc.step_execution_id,
        )
    return AttemptExecution(
        result=uncertain_result("send_exception", error_type=type(exc).__name__),
        event_kinds=("harness.unknown",),
        outcome="unknown",
        executed=False,
    )


class SingleShotExecution:
    """Minimal stateless execution port: one invoker call, shared mapping.

    This port does not write attempt events or settle anything; the gateway
    keeps the legacy post-hoc recorder behavior for it.  Durable single
    transaction execution is
    :class:`v29.runtime.harness_dispatch.G5DispatchTransaction`.
    """

    owns_attempt_events = False

    def __init__(self, invoker: Callable[[bytes], bytes]) -> None:
        if not callable(invoker):
            raise ValueError("invoker must be callable")
        self.invoker = invoker
        self.execute_calls = 0

    def execute(self, execution: DispatchExecutionRequest) -> AttemptExecution:
        if not isinstance(execution, DispatchExecutionRequest):
            raise TypeError("execution must be a DispatchExecutionRequest")
        self.execute_calls += 1
        try:
            raw_response = self.invoker(execution.request_bytes)
        except Exception as exc:  # noqa: BLE001 - external boundary stays conservative
            return classify_invocation_error(exc)
        call = execution.request.get("call")
        call_key = call.get("key") if isinstance(call, Mapping) else None
        return map_response_bytes(
            raw_response,
            call_key=call_key if isinstance(call_key, str) else None,
            output_decoder=execution.output_decoder,
            output_budget=execution.output_budget,
        )


# ---------------------------------------------------------------------------
# Prepared identity material (recorder as builder)
# ---------------------------------------------------------------------------


class _RecordUnavailable(Exception):
    """The configured recorder cannot supply the prepared identity material."""

    def __init__(self, reason: str, detail: str = "") -> None:
        self.reason = reason
        self.detail = detail
        super().__init__(reason if not detail else f"{reason}: {detail}")


@dataclass(frozen=True)
class AttemptTargetMaterial:
    """The frozen S1 target identity a recorder carries for prepared events."""

    contract_digest: str
    descriptor_digest: str
    budget_digest: str
    state_revision: int
    profile: str = S1_PROFILE
    build_id: str | None = None
    logical_artifact_id: str | None = None
    abi_version: str = hp.S1_ABI_VERSION
    state_digest: str | None = None
    supersedes_attempt_id: str | None = None
    pin_id: str | None = None
    execution_lane: str = "g5"
    boundary_digest: str | None = None


# ---------------------------------------------------------------------------
# HarnessGateway
# ---------------------------------------------------------------------------


class HarnessGateway:
    """Synchronous ``ProviderGateway`` adapter for S1 ``tool_call`` over G5."""

    def __init__(self, config: HarnessGatewayConfig) -> None:
        if not isinstance(config, HarnessGatewayConfig):
            raise TypeError("config must be a HarnessGatewayConfig")
        self.config = config
        self._owners: dict[str, ProviderOwner] = {}
        self._status: dict[tuple[str, str], str] = {}
        self.started: list[ProviderOwner] = []
        self.closed: list[ProviderOwner] = []

    # -- ProviderGateway lifecycle -----------------------------------------

    def capabilities(self) -> ProviderCapabilities:
        return ProviderCapabilities(
            model=False,
            tool=True,
            process=False,
            wasm=True,
            interrupt=False,
            cleanup=True,
            subscribe=False,
            status=True,
            reconcile=True,
        )

    @staticmethod
    def _profile_material(value: Mapping[str, Any], label: str) -> None:
        profile = value.get("profile")
        if profile is not None and profile != S1_PROFILE:
            raise ValueError(f"{label} profile is not the s1_wasm profile")
        harness_profile = value.get("harness_profile")
        if harness_profile is not None and harness_profile != S1_PROFILE:
            raise ValueError(f"{label} harness_profile is not the s1_wasm profile")
        abi_version = value.get("abi_version")
        if abi_version is not None and abi_version != hp.S1_ABI_VERSION:
            raise ValueError(f"{label} abi_version is not the S1 ABI")
        nested = value.get("harness")
        if isinstance(nested, Mapping):
            HarnessGateway._profile_material(nested, f"{label}.harness")

    def _validate_identity_material(self, value: Mapping[str, Any], label: str) -> None:
        for field_name in ("admission_id", "build_id", "logical_artifact_id"):
            supplied = value.get(field_name)
            if supplied is not None and supplied != getattr(self.config, field_name):
                raise ValueError(f"{label} {field_name} does not match the frozen S1 identity")
        nested = value.get("harness")
        if isinstance(nested, Mapping):
            self._validate_identity_material(nested, f"{label}.harness")

    def start(
        self,
        owner_key: str,
        fence: Mapping[str, Any],
        catalog: Mapping[str, Any],
    ) -> ProviderOwner:
        if not isinstance(owner_key, str) or not owner_key:
            raise ValueError("owner_key must be a non-empty string")
        if not isinstance(fence, Mapping):
            raise ValueError("fence must be a mapping")
        if not isinstance(catalog, Mapping):
            raise ValueError("catalog must be a mapping")
        self._profile_material(fence, "fence")
        self._profile_material(catalog, "catalog")
        self._validate_identity_material(fence, "fence")
        self._validate_identity_material(catalog, "catalog")
        owner = ProviderOwner(owner_key, dict(fence), dict(catalog))
        self._owners[owner_key] = owner
        self.started.append(owner)
        for key in [item for item in self._status if item[0] == owner_key]:
            del self._status[key]
        return owner

    def _owner_is_current(self, owner: Any) -> bool:
        key = getattr(owner, "owner_key", None)
        if not isinstance(key, str):
            return False
        return self._owners.get(key) is owner

    def _record_status(self, owner: Any, effect_id: Any, status: str) -> None:
        if status not in {"found", "known_not_sent", "pending", "unknown"}:
            return
        if not self._owner_is_current(owner):
            return
        if not isinstance(effect_id, str) or not effect_id:
            return
        self._status[(owner.owner_key, effect_id)] = status

    def cleanup(self, owner: ProviderOwner) -> Mapping[str, Any]:
        if self._owner_is_current(owner):
            return {"state": "complete", "residual_debt": None}
        return {
            "state": "unknown",
            "residual_debt": {"reason": "owner_unknown"},
        }

    def status(self, owner: ProviderOwner, dispatch_identity: str) -> str:
        if not self._owner_is_current(owner):
            return "unknown"
        if not isinstance(dispatch_identity, str):
            dispatch_identity = str(dispatch_identity)
        return self._status.get((owner.owner_key, dispatch_identity), "unknown")

    def reconcile(
        self,
        owner: ProviderOwner,
        dispatch_identity: str,
        late_evidence: Mapping[str, Any],
    ) -> ExecutionResult:
        # G5 S1 has no durable per-dispatch receipt table in this adapter and
        # H2a-02 deliberately does not invent one.  Reconciliation therefore
        # reports the conservative uncertain result and a debt; it never
        # fabricates success or failure from late evidence.
        return ExecutionResult(
            "send_uncertain",
            cleanup="unknown",
            residual_debt={"reason": "reconcile_unavailable"},
        )

    def interrupt(self, owner: ProviderOwner, request_key: str) -> Mapping[str, Any]:
        return {"accepted": False, "reason": "interrupt_not_supported"}

    def subscribe(self, owner: ProviderOwner) -> tuple[Any, ...]:
        return ()

    def close(self, owner: ProviderOwner) -> None:
        key = getattr(owner, "owner_key", None)
        if isinstance(key, str) and self._owners.get(key) is owner:
            del self._owners[key]
            for item in [item for item in self._status if item[0] == key]:
                del self._status[item]
        if not any(item is owner for item in self.closed):
            self.closed.append(owner)

    # -- send --------------------------------------------------------------

    @staticmethod
    def _error(code: str) -> ExecutionResult:
        return ExecutionResult(
            "responded_error", error={"code": code}, cleanup="complete",
            driver_decision="stop_rejected",
        )

    def _extract_claim(
        self,
        dispatch: GatewayDispatch,
        owner: ProviderOwner | None = None,
    ) -> dict[str, Any] | None:
        context = getattr(dispatch, "context", None)
        if not isinstance(context, Mapping):
            return None
        try:
            attempt = context["attempt"]
            fence = context["fence"]
            claim_owner = context["owner"]
            episode_id = context["episode_id"]
            fiber_id = context["fiber_id"]
            effect_id = context["effect_id"]
            binding_digest = context["binding_digest"]
        except KeyError:
            return None
        if type(attempt) is not int or not 1 <= attempt <= hp.UINT53_MAX:
            return None
        if type(fence) is not int or not 0 <= fence <= attempt:
            return None
        if type(claim_owner) is not str or not 1 <= len(claim_owner) <= 63:
            return None
        try:
            hp.validate_uuid_text(episode_id, label="episode_id")
            hp.validate_uuid_text(fiber_id, label="fiber_id")
            hp.validate_uuid_text(effect_id, label="effect_id", nonzero=True)
            hp.validate_digest_hex(binding_digest, label="binding_digest")
        except hp.HarnessProtocolError:
            return None
        dispatch_effect = getattr(dispatch, "effect_id", None)
        if not isinstance(dispatch_effect, str) or effect_id != dispatch_effect:
            return None
        has_run = "run_id" in context
        has_generation = "generation" in context
        if has_run != has_generation:
            return None
        run_id = None
        generation = None
        if has_run:
            try:
                hp.validate_uuid_text(context["run_id"], label="run_id")
                hp.validate_uint53(context["generation"], label="generation")
            except hp.HarnessProtocolError:
                return None
            run_id = context["run_id"]
            generation = context["generation"]
            dispatch_run = getattr(dispatch, "run_id", None)
            if not isinstance(dispatch_run, str) or run_id != dispatch_run:
                return None
        harness_attempt_id = context.get("harness_attempt_id")
        if harness_attempt_id is not None:
            try:
                hp.validate_uuid_text(harness_attempt_id, label="harness_attempt_id")
            except hp.HarnessProtocolError:
                return None
        else:
            harness_attempt_id = _derive_attempt_id(effect_id, attempt, fence)
        episode_epoch = context.get("episode_epoch")
        if episode_epoch is not None:
            if type(episode_epoch) is not int or not 1 <= episode_epoch <= hp.UINT53_MAX:
                return None
        pre_boundary_not_sent = context.get("pre_boundary_not_sent", False)
        if type(pre_boundary_not_sent) is not bool:
            return None
        expected_entity_seq = context.get("expected_entity_seq")
        if expected_entity_seq is None:
            expected_entity_seq = DEFAULT_EXPECTED_ENTITY_SEQ
        elif (
            type(expected_entity_seq) is not int
            or not 0 <= expected_entity_seq <= hp.UINT53_MAX
        ):
            return None
        owner_fence = getattr(owner, "fence", None) if owner is not None else None
        if isinstance(owner_fence, Mapping):
            if "attempt" in owner_fence and owner_fence["attempt"] != attempt:
                return None
            if "fence" in owner_fence and owner_fence["fence"] != fence:
                return None
            if run_id is not None and "run_id" in owner_fence and owner_fence["run_id"] != run_id:
                return None
        return {
            "attempt": attempt,
            "fence": fence,
            "owner": claim_owner,
            "episode_id": episode_id,
            "fiber_id": fiber_id,
            "effect_id": effect_id,
            "binding_digest": binding_digest,
            "harness_attempt_id": harness_attempt_id,
            "run_id": run_id,
            "generation": generation,
            "episode_epoch": episode_epoch,
            "pre_boundary_not_sent": pre_boundary_not_sent,
            "expected_entity_seq": expected_entity_seq,
        }

    def _build_request(
        self,
        claim: Mapping[str, Any],
        dispatch: GatewayDispatch,
    ) -> dict[str, Any] | None:
        dispatch_input = getattr(dispatch, "input", None)
        if not isinstance(dispatch_input, Mapping):
            return None
        raw_input = dispatch_input.get("input")
        if isinstance(raw_input, (bytearray, memoryview)):
            raw_input = bytes(raw_input)
        assoc: dict[str, Any] = {
            "harness_attempt_id": claim["harness_attempt_id"],
            "effect_id": claim["effect_id"],
            "episode_id": claim["episode_id"],
            "fiber_id": claim["fiber_id"],
            "attempt": claim["attempt"],
            "fence": claim["fence"],
        }
        if claim.get("run_id") is not None:
            assoc["run_id"] = claim["run_id"]
            assoc["generation"] = claim["generation"]
        return {
            "v": 1,
            "kind": "dispatch",
            "harness": {
                "logical_artifact_id": self.config.logical_artifact_id,
                "build_id": self.config.build_id,
                "abi_version": hp.S1_ABI_VERSION,
            },
            "assoc": assoc,
            "call": {
                "key": dispatch_input.get("key"),
                "op": dispatch_input.get("op"),
                "input": raw_input,
                "budget": dict(self.config.budget),
            },
            "expect": {"output_schema_version": hp.OUTPUT_SCHEMA_VERSION},
        }

    @staticmethod
    def _wall_ms(response: Mapping[str, Any]) -> int:
        return _response_wall_ms(response)

    # -- admission record --------------------------------------------------

    def _attempt_material(self) -> AttemptTargetMaterial:
        """Read the prepared identity material from the configured recorder.

        The recorder is the builder; the gateway never invents digests or a
        state revision.  A recorder that does not expose the material cannot
        support the durable executable path and fails closed.
        """

        recorder = self.config.attempt_recorder
        prepared = getattr(recorder, "_prepared", None)
        defaults = getattr(recorder, "_defaults", None)
        if not isinstance(prepared, Mapping) or not isinstance(defaults, Mapping):
            raise _RecordUnavailable(
                RECORDER_UNAVAILABLE, "recorder does not expose prepared material",
            )
        profile = defaults.get("profile") or S1_PROFILE
        if profile != S1_PROFILE:
            raise _RecordUnavailable(RECORDER_UNAVAILABLE, "profile is not s1_wasm")
        build_id = defaults.get("build_id") or self.config.build_id
        logical_artifact_id = (
            defaults.get("logical_artifact_id") or self.config.logical_artifact_id
        )
        abi_version = defaults.get("abi_version") or hp.S1_ABI_VERSION
        if build_id != self.config.build_id:
            raise _RecordUnavailable(RECORDER_UNAVAILABLE, "build_id disagrees with config")
        if logical_artifact_id != self.config.logical_artifact_id:
            raise _RecordUnavailable(
                RECORDER_UNAVAILABLE, "logical_artifact_id disagrees with config",
            )
        if abi_version != hp.S1_ABI_VERSION:
            raise _RecordUnavailable(RECORDER_UNAVAILABLE, "abi_version is not the S1 ABI")
        material: dict[str, Any] = {
            "contract_digest": prepared.get("contract_digest"),
            "descriptor_digest": prepared.get("descriptor_digest"),
            "budget_digest": prepared.get("budget_digest"),
            "state_revision": prepared.get("state_revision"),
            "profile": profile,
            "build_id": build_id,
            "logical_artifact_id": logical_artifact_id,
            "abi_version": abi_version,
            "state_digest": prepared.get("state_digest"),
            "supersedes_attempt_id": prepared.get("supersedes_attempt_id"),
            "pin_id": defaults.get("pin_id"),
            "execution_lane": defaults.get("execution_lane") or "g5",
            "boundary_digest": defaults.get("boundary_digest"),
        }
        for name in ("contract_digest", "descriptor_digest", "budget_digest"):
            value = material[name]
            if not isinstance(value, str):
                raise _RecordUnavailable(RECORDER_UNAVAILABLE, f"missing {name}")
        state_revision = material["state_revision"]
        if type(state_revision) is not int or state_revision < 0:
            raise _RecordUnavailable(RECORDER_UNAVAILABLE, "invalid state_revision")
        return AttemptTargetMaterial(**material)

    def _attempt_record(
        self,
        claim: Mapping[str, Any],
        request: Mapping[str, Any],
        request_bytes: bytes,
    ) -> dict[str, Any]:
        """Build the one pre-execution record used by T1 and T2."""

        episode_epoch = claim.get("episode_epoch")
        if episode_epoch is None:
            raise _RecordUnavailable(
                "missing_episode_epoch",
                "prepared identity requires episode_epoch >= 1",
            )
        material = self._attempt_material()
        call = request.get("call")
        call_input = call.get("input") if isinstance(call, Mapping) else None
        if not _is_bytes(call_input):
            raise _RecordUnavailable(RECORDER_UNAVAILABLE, "request input is not bytes")
        try:
            identity = AttemptIdentity(
                harness_attempt_id=claim["harness_attempt_id"],
                effect_id=claim["effect_id"],
                attempt=claim["attempt"],
                fence=claim["fence"],
                request_kind="dispatch",
                request_digest=hp.request_digest(request_bytes),
                input_digest=hp.input_digest(bytes(call_input)),
                binding_digest=claim["binding_digest"],
                fiber_id=claim["fiber_id"],
                episode_id=claim["episode_id"],
                episode_epoch=episode_epoch,
                run_id=claim.get("run_id"),
                generation=claim.get("generation"),
                target=FrozenTarget(
                    profile=material.profile,
                    build_id=material.build_id or self.config.build_id,
                    logical_artifact_id=(
                        material.logical_artifact_id or self.config.logical_artifact_id
                    ),
                    abi_version=material.abi_version,
                    contract_digest=material.contract_digest,
                    descriptor_digest=material.descriptor_digest,
                    budget_digest=material.budget_digest,
                    pin_id=material.pin_id,
                    execution_lane=material.execution_lane,
                    boundary_digest=material.boundary_digest,
                ),
            )
        except AttemptIdentityError as exc:
            raise _RecordUnavailable(exc.reason, exc.detail) from exc
        return build_attempt_record(
            identity,
            state_revision=material.state_revision,
            state_digest=material.state_digest,
            supersedes_attempt_id=material.supersedes_attempt_id,
        )

    @staticmethod
    def _recorder_failed(outcome: Any) -> bool:
        if outcome is None:
            return False
        if outcome is False:
            return True
        if isinstance(outcome, Mapping):
            if "error" in outcome and outcome.get("error") is not None:
                return True
            if "ok" in outcome and outcome.get("ok") is False:
                return True
            disposition = outcome.get("disposition")
            if disposition is not None:
                return disposition not in {"committed", "replay", "ok"}
        if isinstance(outcome, str):
            return outcome not in {"committed", "replay", "ok"}
        return False

    @staticmethod
    def _call_recorder(recorder: Callable[..., Any], record: Mapping[str, Any]) -> Any:
        try:
            signature = inspect.signature(recorder)
        except (TypeError, ValueError):
            return recorder(record)
        positional = [
            parameter
            for parameter in signature.parameters.values()
            if parameter.kind in (
                inspect.Parameter.POSITIONAL_ONLY,
                inspect.Parameter.POSITIONAL_OR_KEYWORD,
            )
        ]
        required = [parameter for parameter in positional if parameter.default is inspect.Parameter.empty]
        first_name = positional[0].name if positional else ""
        if len(required) >= 2 or (
            len(positional) >= 2 and first_name in {"event_kind", "kind", "event"}
        ):
            return recorder(record["event_kind"], record)
        return recorder(record)

    def _with_append_debt(self, result: ExecutionResult) -> ExecutionResult:
        return ExecutionResult(
            result.disposition,
            value=result.value,
            error=result.error,
            cleanup=result.cleanup,
            residual_debt={"reason": HARNESS_EVENT_APPEND_FAILED},
            wall_ms=result.wall_ms,
            settlement=result.settlement,
            replayed=result.replayed,
        )

    def _record_attempt(
        self,
        result: ExecutionResult,
        *,
        claim: Mapping[str, Any],
        request: Mapping[str, Any] | None,
        request_bytes: bytes | None,
        response: Mapping[str, Any] | None,
        response_bytes: bytes | None,
        event_kinds: tuple[str, ...],
        outcome: str | None,
        executed: bool,
        g5_reason_code: str | None = None,
        g5_outcome: str | None = None,
        step_execution_id: str | None = None,
    ) -> ExecutionResult:
        recorder = self.config.attempt_recorder
        if recorder is None or not event_kinds:
            return result
        for event_kind in event_kinds:
            if event_kind not in HARNESS_EVENT_KINDS:
                raise AssertionError(f"unexpected Harness event kind {event_kind!r}")
        request_digest = hp.request_digest(request_bytes) if request_bytes is not None else None
        input_bytes = None
        call_key = None
        call_op = None
        if isinstance(request, Mapping):
            call = request.get("call")
            if isinstance(call, Mapping):
                call_key = call.get("key")
                call_op = call.get("op")
                if _is_bytes(call.get("input")):
                    input_bytes = bytes(call["input"])
        response_digest = None
        output_digest = None
        if response is not None and response_bytes is not None:
            response_digest = hp.response_digest(response_bytes)
            if (
                outcome == "succeeded"
                and response.get("disposition") == "ok"
                and _is_bytes(response.get("output"))
            ):
                output_digest = hp.output_digest(response["output"])
        reason_code = None
        if isinstance(result.error, Mapping) and isinstance(result.error.get("code"), str):
            reason_code = result.error["code"]
        elif (
            isinstance(response, Mapping)
            and isinstance(response.get("error"), Mapping)
            and isinstance(response["error"].get("code"), str)
        ):
            reason_code = response["error"]["code"]
        elif outcome == "unknown":
            reason_code = "execution_uncertain"
        debt_kind = "execution" if "harness.unknown" in event_kinds else None
        record: dict[str, Any] = {
            "v": 1,
            "request_kind": "dispatch",
            "profile": S1_PROFILE,
            "harness_attempt_id": claim["harness_attempt_id"],
            "effect_id": claim["effect_id"],
            "fiber_id": claim["fiber_id"],
            "episode_id": claim["episode_id"],
            "attempt": claim["attempt"],
            "fence": claim["fence"],
            "owner": claim["owner"],
            "binding_digest": claim["binding_digest"],
            "logical_artifact_id": self.config.logical_artifact_id,
            "build_id": self.config.build_id,
            "abi_version": hp.S1_ABI_VERSION,
            "call_key": call_key,
            "call_op": call_op,
            "request": dict(request) if isinstance(request, Mapping) else None,
            "request_bytes": request_bytes,
            "request_digest": request_digest,
            "input_digest": hp.input_digest(input_bytes) if input_bytes is not None else None,
            "response": dict(response) if isinstance(response, Mapping) else None,
            "response_bytes": response_bytes,
            "response_digest": response_digest,
            "output_digest": output_digest,
            "execution_lane": "g5" if executed else None,
            "executed": executed,
            "event_kinds": event_kinds,
            "event_kind": event_kinds[-1],
            "outcome": outcome,
            "audit_only": False,
            "reason_code": reason_code,
            "debt_kind": debt_kind,
            "disposition": result.disposition,
            "error": dict(result.error) if isinstance(result.error, Mapping) else None,
            "residual_debt": (
                dict(result.residual_debt) if isinstance(result.residual_debt, Mapping) else None
            ),
            "g5_reason_code": g5_reason_code,
            "g5_outcome": g5_outcome,
            "step_execution_id": step_execution_id,
        }
        if claim.get("run_id") is not None:
            record["run_id"] = claim["run_id"]
            record["driving_generation"] = claim["generation"]
        if claim.get("episode_epoch") is not None:
            record["episode_epoch"] = claim["episode_epoch"]
        try:
            recorded = self._call_recorder(recorder, record)
        except Exception:  # noqa: BLE001 - recording must not change the outcome
            return self._with_append_debt(result)
        if self._recorder_failed(recorded):
            return self._with_append_debt(result)
        return result

    @staticmethod
    def _slot_failure(reason: str) -> ExecutionResult:
        return ExecutionResult(
            "send_uncertain",
            cleanup="unknown",
            residual_debt={"reason": reason},
            settlement="withheld",
            driver_decision="stop_recovery",
        )

    @staticmethod
    def _default_replay_result(record: Mapping[str, Any]) -> ExecutionResult:
        value = record.get("value") if isinstance(record, Mapping) else None
        if isinstance(value, Mapping):
            value = dict(value)
        wall_ms = record.get("wall_ms") if isinstance(record, Mapping) else 0
        if type(wall_ms) is not int or wall_ms < 0:
            wall_ms = 0
        return ExecutionResult(
            "responded_ok",
            value=value,
            cleanup="complete",
            wall_ms=wall_ms,
        )

    @staticmethod
    def _slot_record(
        request_digest: str,
        event_kind: str | None,
        result: ExecutionResult,
    ) -> dict[str, Any]:
        error = dict(result.error) if isinstance(result.error, Mapping) else None
        value = result.value
        if isinstance(value, Mapping):
            value = dict(value)
        if value is not None:
            decoded = dict(value) if isinstance(value, Mapping) else value
        elif error is not None:
            decoded = dict(error)
        else:
            decoded = None
        return {
            "request_digest": request_digest,
            "event_kind": event_kind,
            "disposition": result.disposition,
            "result": decoded,
            "value": value,
            "error": error,
            "cleanup": result.cleanup,
            "wall_ms": result.wall_ms,
        }

    def _replay_slot(
        self,
        record: Mapping[str, Any],
        owner: ProviderOwner,
        effect_id: str,
    ) -> ExecutionResult:
        replay = self.config.replay_result
        if replay is None:
            result = self._default_replay_result(record)
        else:
            try:
                result = replay(record)
            except Exception:  # noqa: BLE001 - replay conversion must fail closed
                return self._slot_failure(SLOT_REPLAY_FAILED)
        if not isinstance(result, ExecutionResult):
            return self._slot_failure(SLOT_REPLAY_FAILED)
        if result.disposition in {"responded_ok", "responded_error"}:
            self._record_status(owner, effect_id, "found")
        return result

    def _store_slot(
        self,
        claim: Mapping[str, Any],
        request_digest: str,
        event_kind: str | None,
        result: ExecutionResult,
    ) -> ExecutionResult:
        store = self.config.slot_store
        if store is None:
            return result
        record = self._slot_record(request_digest, event_kind, result)
        try:
            store(claim["harness_attempt_id"], claim["expected_entity_seq"], record)
        except Exception:  # noqa: BLE001 - slot recording must not change the outcome
            return ExecutionResult(
                result.disposition,
                value=result.value,
                error=result.error,
                cleanup=result.cleanup,
                residual_debt={"reason": SLOT_STORE_FAILED},
                wall_ms=result.wall_ms,
                settlement=result.settlement,
                replayed=result.replayed,
            )
        return result

    @staticmethod
    def _decision_value(decision: Any) -> str:
        value = getattr(decision, "value", decision)
        return value if isinstance(value, str) else ""

    @staticmethod
    def _withheld_uncertain(reason: str, **detail: Any) -> ExecutionResult:
        debt: dict[str, Any] = {"reason": reason}
        for key, value in detail.items():
            if value is not None:
                debt[key] = value
        return ExecutionResult(
            "send_uncertain",
            cleanup="unknown",
            residual_debt=debt,
            settlement="withheld",
            driver_decision="stop_recovery",
        )

    @staticmethod
    def _withheld_error(code: str) -> ExecutionResult:
        return ExecutionResult(
            "responded_error",
            error={"code": code},
            cleanup="complete",
            settlement="withheld",
            driver_decision="stop_rejected",
        )

    def _replay_committed(
        self,
        owner: ProviderOwner,
        claim: Mapping[str, Any],
    ) -> ExecutionResult:
        """Replay the already committed effect outcome; never synthesize one."""

        admission = self.config.admission
        load_terminal = getattr(admission, "read_terminal_payload", None)
        read_outcome = getattr(admission, "read_committed_outcome", None)
        if not callable(load_terminal) or not callable(read_outcome):
            return self._withheld_uncertain(
                REPLAY_UNAVAILABLE, detail="committed_reader_unavailable",
            )
        try:
            terminal = load_terminal(claim["harness_attempt_id"])
            outcome = read_outcome(
                claim["effect_id"], claim["attempt"], claim["fence"], terminal,
            )
        except Exception as exc:  # noqa: BLE001 - replay must fail closed
            return self._withheld_uncertain(
                REPLAY_UNAVAILABLE, error_type=type(exc).__name__,
            )
        if outcome is None:
            detail = getattr(admission, "rejection_detail", None)
            return self._withheld_uncertain(
                REPLAY_UNAVAILABLE, detail=detail or "committed_outcome_unavailable",
            )
        status = getattr(outcome, "effect_status", None)
        if status == "succeeded":
            value = getattr(outcome, "value", None)
            result = ExecutionResult(
                "responded_ok",
                value=dict(value) if isinstance(value, Mapping) else value,
                cleanup="complete",
                settlement="withheld",
                replayed=True,
                driver_decision="continue",
            )
        elif status == "failed":
            code = getattr(outcome, "error_code", None)
            if not isinstance(code, str) or not code:
                code = "handler_failed"
            result = ExecutionResult(
                "responded_error",
                error={"code": code},
                cleanup="complete",
                settlement="withheld",
                replayed=True,
                driver_decision="continue",
            )
        elif status == "not_sent":
            result = ExecutionResult(
                "known_not_sent", cleanup="complete", settlement="withheld", replayed=True,
                driver_decision="stop_rejected",
            )
        else:
            code = getattr(outcome, "reason_code", None)
            if not isinstance(code, str) or code not in hp.ALL_ERROR_CODES:
                code = "execution_interrupted"
            result = ExecutionResult(
                "responded_error",
                error={"code": code},
                cleanup="complete",
                settlement="withheld",
                replayed=True,
                driver_decision="continue",
            )
        self._record_status(owner, claim["effect_id"], "found")
        return result

    def _execute_fresh(
        self,
        owner: ProviderOwner,
        claim: Mapping[str, Any],
        request: Mapping[str, Any],
        request_bytes: bytes,
        record: Mapping[str, Any],
        dispatch: GatewayDispatch,
    ) -> ExecutionResult:
        execution = self.config.execution
        owns_attempt_events = bool(getattr(execution, "owns_attempt_events", False))
        request_digest = hp.request_digest(request_bytes)
        lookup = self.config.slot_lookup
        # Deprecated test hooks only: reachable only after a fresh admission and
        # never for the durable transaction port, which owns its own events.
        if not owns_attempt_events and lookup is not None:
            try:
                stored = lookup(claim["harness_attempt_id"], claim["expected_entity_seq"])
            except Exception:  # noqa: BLE001 - lookup failure must fail closed
                return self._slot_failure(SLOT_LOOKUP_FAILED)
            if stored is not None:
                if not isinstance(stored, Mapping):
                    return self._slot_failure(SLOT_LOOKUP_FAILED)
                stored_digest = stored.get("request_digest")
                if not isinstance(stored_digest, str) or not stored_digest:
                    return self._slot_failure(SLOT_LOOKUP_FAILED)
                if stored_digest == request_digest:
                    replayed = self._replay_slot(stored, owner, claim["effect_id"])
                    if replayed.disposition in {
                        "responded_ok", "responded_error", "known_not_sent",
                    }:
                        return replace(replayed, settlement="withheld", replayed=True, driver_decision="continue")
                    return replace(replayed, settlement="withheld", driver_decision="continue")
                return self._error(EVENT_CONFLICT)

        execution_request = DispatchExecutionRequest(
            request_bytes=request_bytes,
            request=request,
            claim=claim,
            dispatch=dispatch,
            output_decoder=self.config.output_decoder,
            output_budget=self.config.budget["output_bytes"],
            record=record,
        )
        try:
            attempt = execution.execute(execution_request)
        except Exception as exc:  # noqa: BLE001 - execution boundary fails closed
            return self._withheld_uncertain(
                DISPATCH_FAILED, error_type=type(exc).__name__,
            )
        if isinstance(attempt, ExecutionResult):
            attempt = AttemptExecution(result=attempt)
        if not isinstance(attempt, AttemptExecution):
            return self._withheld_uncertain(
                DISPATCH_FAILED, error_type="invalid_execution_attempt",
            )
        result = attempt.result
        if not isinstance(result, ExecutionResult):
            return self._withheld_uncertain(
                DISPATCH_FAILED, error_type="invalid_execution_result",
            )
        if not owns_attempt_events:
            result = self._record_attempt(
                result,
                claim=claim,
                request=request,
                request_bytes=request_bytes,
                response=attempt.response,
                response_bytes=attempt.response_bytes,
                event_kinds=attempt.event_kinds,
                outcome=attempt.outcome,
                executed=attempt.executed,
                g5_reason_code=attempt.g5_reason_code,
                g5_outcome=attempt.g5_outcome,
                step_execution_id=attempt.step_execution_id,
            )
            if self.config.slot_store is not None and attempt.event_kinds:
                event_kind = attempt.event_kinds[-1]
                result = self._store_slot(claim, request_digest, event_kind, result)
        if result.disposition in {"responded_ok", "responded_error"}:
            self._record_status(owner, claim["effect_id"], "found")
        elif result.disposition == "known_not_sent":
            self._record_status(owner, claim["effect_id"], "known_not_sent")
        return result

    def send(self, owner: ProviderOwner, dispatch: GatewayDispatch) -> ExecutionResult:
        kind = getattr(dispatch, "kind", None)
        if kind == "listener_call":
            return self._error(LISTENER_NOT_SUPPORTED_IN_H2A)
        if kind not in SUPPORTED_DISPATCH_KINDS:
            return self._error(OPERATION_NOT_ALLOWED)

        # Default fail closed: no admission or no execution port means no
        # invoker call and a withheld result.
        admission = self.config.admission
        if admission is None:
            return self._withheld_uncertain(ADMISSION_UNAVAILABLE)
        if self.config.execution is None:
            return self._withheld_uncertain(DISPATCH_UNAVAILABLE)

        claim = self._extract_claim(dispatch, owner)
        if claim is None:
            return self._error(STALE_CLAIM)

        if claim["pre_boundary_not_sent"]:
            result = ExecutionResult(
                "known_not_sent", cleanup="complete", settlement="withheld",
                driver_decision="stop_rejected",
            )
            self._record_status(owner, dispatch.effect_id, "known_not_sent")
            return result

        request = self._build_request(claim, dispatch)
        if request is None:
            return self._error("invalid_input")
        try:
            request_bytes = hp.encode_request(request)
        except hp.HarnessProtocolError as exc:
            return self._error(exc.code)

        recorder = self.config.attempt_recorder
        if recorder is None or not callable(getattr(recorder, "prepared_request", None)):
            return self._withheld_uncertain(RECORDER_UNAVAILABLE)
        try:
            record = self._attempt_record(claim, request, request_bytes)
            prepared_request = recorder.prepared_request(record, expected_entity_seq=0)
        except _RecordUnavailable as exc:
            return self._withheld_uncertain(exc.reason, detail=exc.detail or None)
        except Exception as exc:  # noqa: BLE001 - builder failure fails closed
            return self._withheld_uncertain(
                RECORDER_UNAVAILABLE, error_type=type(exc).__name__,
            )

        try:
            admission_result = admission.admit(
                record, prepared_request, claim_owner=claim["owner"],
            )
        except Exception as exc:  # noqa: BLE001 - admission boundary fails closed
            return self._withheld_uncertain(ADMISSION_ERROR, error_type=type(exc).__name__)

        decision = self._decision_value(getattr(admission_result, "decision", None))
        reason = getattr(admission_result, "reason", None)
        if (
            getattr(admission_result, "pre_boundary_not_sent", False) is True
            or reason == PRE_BOUNDARY_NOT_SENT
        ):
            result = ExecutionResult(
                "known_not_sent", cleanup="complete", settlement="withheld",
                driver_decision="stop_rejected",
            )
            self._record_status(owner, dispatch.effect_id, "known_not_sent")
            return result
        if decision == "fresh":
            fresh = self._execute_fresh(
                owner, claim, request, request_bytes, record, dispatch,
            )
            if fresh.driver_decision is None and fresh.settlement == "withheld":
                if fresh.disposition in {"responded_ok", "responded_error"}:
                    fresh = replace(fresh, driver_decision="continue")
                elif fresh.disposition == "known_not_sent":
                    fresh = replace(fresh, driver_decision="stop_rejected")
                else:
                    fresh = replace(fresh, driver_decision="stop_recovery")
            return fresh
        if decision == "replay":
            return self._replay_committed(owner, claim)
        if decision == "pending":
            return self._withheld_uncertain(ATTEMPT_PENDING)
        if decision == "unknown":
            return self._withheld_uncertain(ATTEMPT_UNKNOWN)
        if decision == "conflict":
            return replace(self._withheld_uncertain(ATTEMPT_CONFLICT), driver_decision="stop_rejected")
        if decision == "stale":
            return replace(self._withheld_uncertain(STALE_CLAIM), driver_decision="stop_rejected")
        if decision == "integrity_error":
            return replace(self._withheld_uncertain(INTEGRITY_ERROR), driver_decision="stop_rejected")
        if decision == "refused":
            refusal = reason if isinstance(reason, str) and reason else "invalid_request"
            if refusal in {"invalid_request", "invalid_input", "operation_not_allowed"}:
                return self._withheld_error(refusal)
            return self._withheld_uncertain(refusal)
        return self._withheld_uncertain(ADMISSION_ERROR, decision=decision or None)


__all__ = [
    "S1_PROFILE",
    "S3_PROFILE",
    "SUPPORTED_DISPATCH_KINDS",
    "LISTENER_NOT_SUPPORTED_IN_H2A",
    "OPERATION_NOT_ALLOWED",
    "HARNESS_EVENT_APPEND_FAILED",
    "EVENT_CONFLICT",
    "SLOT_LOOKUP_FAILED",
    "SLOT_STORE_FAILED",
    "SLOT_REPLAY_FAILED",
    "ADMISSION_UNAVAILABLE",
    "DISPATCH_UNAVAILABLE",
    "RECORDER_UNAVAILABLE",
    "ADMISSION_ERROR",
    "REPLAY_UNAVAILABLE",
    "ATTEMPT_CONFLICT",
    "ATTEMPT_PENDING",
    "ATTEMPT_UNKNOWN",
    "INTEGRITY_ERROR",
    "STALE_CLAIM",
    "PRE_BOUNDARY_NOT_SENT",
    "DISPATCH_FAILED",
    "DEFAULT_EXPECTED_ENTITY_SEQ",
    "CLAIM_CONTEXT_FIELDS",
    "HARNESS_EVENT_KINDS",
    "G5_EXECUTE_SQL",
    "HarnessGatewayConfig",
    "G5Invoker",
    "HarnessGateway",
    "G5InvocationError",
    "G5NativeRefusal",
    "G5ExecutionFailure",
    "G5InvalidOutput",
    "G5KnownNotSent",
    "AttemptExecution",
    "AttemptTargetMaterial",
    "DispatchExecutionRequest",
    "SingleShotExecution",
    "map_response_bytes",
    "classify_invocation_error",
    "error_result",
    "uncertain_result",
]
