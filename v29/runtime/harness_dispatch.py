"""V29 G5H-R1-02: minimal dispatch composition and one-transaction execution.

This module is the smallest non-test composition root for the S1 Harness
``tool_call`` dispatch path.  It does not wire the production ``RuntimeWorker``
or the Cordis driver; it is the entry point an operator or a live gate uses to
build a real ``HarnessGateway`` with durable admission and real G5 execution.

T2 contract (:class:`G5DispatchTransaction`)
--------------------------------------------

``execute()`` runs on exactly the caller-provided writer connection, inside the
transaction that connection already owns, and performs:

1. precondition: connection present, ``autocommit is False``, transaction IDLE;
2. run-scoped attempts require the existing ``run_stream_state`` row; a missing
   row is an explicit ``stream_state_missing`` failure (F4), never a silent
   skip, because the terminal event's projection would otherwise fail and roll
   the whole transaction back with an opaque reason;
3. ``harness.dispatched`` append at ``expected_entity_seq=1``;
4. effect claim re-check in the same transaction (``claimed`` and the exact
   ``attempt``/``fence``/token owner);
5. exactly one real ``G5Invoker`` call (``invoke_document`` so the public
   ``step_execution_id`` is captured, F2); the call counter increments before
   the SQL call;
6. optional episode snapshot CAS when the response carries a ``state``
   document; a missing CAS writer or a CAS conflict rolls back;
7. ``v29_cordis.advance_v2`` settlement; ``known_not_sent`` uses the v=2
   ``not_sent`` contract instead of the failure mapping;
8. the terminal ``harness.settled``/``harness.unknown`` event at
   ``expected_entity_seq=2`` with ``receipt_digest = effects.outcome_digest``
   (F3, cryptographic binding to the committed authority outcome);
9. adjacent stream projection is composed by ``harness_event_append`` itself.

Then, and only then, one ``commit()``.  Any failure rolls the transaction back,
never commits, never retries, and never opens a second connection, port, or
observer: the G5 receipt, Cordis settlement, terminal event, and stream entry
are atomic or absent.  A failing fresh attempt keeps its committed ``prepared``
event, so a later caller observes ``pending`` until the claim is re-claimed.

F3 fallback: replay never synthesizes a response.  The gateway reads the
committed ``effects.outcome`` through the admission port and maps any unprovable
binding to ``replay_unavailable``/withheld.

Deployment prerequisite (A5-P)
------------------------------

T2 needs one connection to hold both the Cordis runtime authority and the G5
entry point.  In a scratch/deployment database this requires the additive
function-level ACL (not a migration, not a frozen-SQL change)::

    GRANT EXECUTE ON FUNCTION pgagent_wasm.execute_step(bytea) TO v29_runtime;

Without it ``execute_step`` raises SQLSTATE 42501; T2 fails closed with
``execute_denied`` and rolls back instead of switching connection or principal.
G5's own admission/approval/build/attestation checks are unchanged.
"""
from __future__ import annotations

import base64
import json
import uuid
from dataclasses import dataclass, replace
from typing import Any, Callable, Mapping

from v29.cordis.sql_port_boundary import (
    TRANSACTION_STATUS_IDLE,
    sqlstate_of,
    transaction_status,
)
from v29.contracts.envelope import canonical_json_bytes
from v29.runtime import harness_protocol as hp
from v29.runtime.gateway import ExecutionResult
from v29.runtime.harness_attempts import (
    AttemptIdentity,
    AttemptIdentityError,
    SqlAttemptAdmission,
    build_attempt_record,
)
from v29.runtime.harness_composition import (
    DISPATCHED_EVENT,
    SETTLED_EVENT,
    UNKNOWN_EVENT,
)
from v29.runtime.harness_gateway import (
    AttemptExecution,
    DispatchExecutionRequest,
    G5Invoker,
    G5InvocationError,
    HarnessGateway,
    HarnessGatewayConfig,
    classify_invocation_error,
    map_response_bytes,
)
from v29.runtime.settlement_projection import PROJECTION_REQUEST_PREFIX
from v29.runtime.worker import DriverStep, settlement_envelope

APPEND_SQL = "SELECT v29_cordis.harness_event_append(%s::bytea)"
EFFECT_CLAIM_SQL = (
    "SELECT status, attempt, fence, claim_owner "
    "FROM v29_cordis.effects WHERE effect_id = %s::uuid"
)
EFFECT_OUTCOME_DIGEST_SQL = (
    "SELECT outcome_digest FROM v29_cordis.effects WHERE effect_id = %s::uuid"
)
ADVANCE_V2_SQL = "SELECT v29_cordis.advance_v2(%s::uuid, %s::bytea)"
EPISODE_CAS_SQL = "SELECT v29_cordis.harness_episode_snapshot_cas(%s::bytea)"
RUN_STREAM_STATE_SQL = "SELECT 1 FROM v29_cordis.run_stream_state WHERE run_id = %s::uuid"

DISPATCH_PRECONDITION = "dispatch_precondition"
STREAM_STATE_MISSING = "stream_state_missing"
EVENT_APPEND_FAILED = "event_append_failed"
CLAIM_CHANGED = "claim_changed"
EXECUTE_DENIED = "execute_denied"
EXECUTE_FAILED = "execute_failed"
CAS_UNAVAILABLE = "cas_unavailable"
CAS_CONFLICT = "cas_conflict"
SETTLEMENT_FAILED = "settlement_failed"
COMMIT_UNKNOWN = "commit_unknown"

NOT_SENT_REASON_CODE = "execution_interrupted"
UNKNOWN_REASON_CODE = "execution_uncertain"
DEBT_ID_TEMPLATE = "v29-harness-debt:{attempt_id}:{stage}"


def _as_bytes(value: Any) -> bytes | None:
    if isinstance(value, memoryview):
        return value.tobytes()
    if isinstance(value, (bytes, bytearray)):
        return bytes(value)
    return None


def _json_row(row: Any) -> dict[str, Any]:
    if row is None:
        raise ValueError("missing_row")
    raw = row[0] if not isinstance(row, Mapping) else row
    if isinstance(raw, Mapping):
        return dict(raw)
    data = _as_bytes(raw)
    if data is None:
        if isinstance(raw, str):
            data = raw.encode("utf-8")
        else:
            raise ValueError("invalid_row")
    document = json.loads(data.decode("utf-8"))
    if not isinstance(document, Mapping):
        raise ValueError("invalid_row_shape")
    return dict(document)


class T2Failure(Exception):
    """One T2 stage failed; the caller rolls back and answers ``withheld``."""

    def __init__(self, reason: str, detail: str = "", *, sqlstate: str | None = None) -> None:
        self.reason = reason
        self.detail = detail
        self.sqlstate = sqlstate
        message = reason if not detail else f"{reason}: {detail}"
        super().__init__(message)


class _CommitUnknown(Exception):
    """The single commit result is unknown; the connection is discarded."""


class SqlEpisodeSnapshotCas:
    """Episode snapshot CAS over the T2 writer connection (same transaction)."""

    def __init__(self, connection: Any) -> None:
        if connection is None:
            raise ValueError("connection is required")
        self.connection = connection

    def __call__(self, request: Mapping[str, Any]) -> dict[str, Any]:
        payload = canonical_json_bytes(dict(request))
        with self.connection.cursor() as cursor:
            cursor.execute(EPISODE_CAS_SQL, (payload,))
            row = cursor.fetchone()
        return _json_row(row)


class G5DispatchTransaction:
    """T2: dispatched -> execute_step -> CAS -> settle -> terminal, one commit."""

    owns_attempt_events = True

    def __init__(
        self,
        connection: Any,
        *,
        recorder: Any,
        output_decoder: Callable[[str, bytes], Mapping[str, Any]],
        output_budget: int,
        invoker: Any = None,
        episode_cas: Any = None,
        snapshot_binding_digest: str | None = None,
    ) -> None:
        if connection is None:
            raise ValueError("connection is required")
        if not callable(getattr(recorder, "request_for_event", None)):
            raise ValueError("recorder must expose request_for_event")
        if not callable(output_decoder):
            raise ValueError("output_decoder must be callable")
        if type(output_budget) is not int or output_budget < 1:
            raise ValueError("output_budget must be a positive integer")
        if episode_cas is not None and not callable(episode_cas):
            raise ValueError("episode_cas must be callable")
        if snapshot_binding_digest is not None:
            hp.validate_digest_hex(snapshot_binding_digest, label="snapshot_binding_digest")
        self.connection = connection
        self.recorder = recorder
        self.invoker = invoker
        self.output_decoder = output_decoder
        self.output_budget = output_budget
        self.episode_cas = episode_cas
        self.snapshot_binding_digest = snapshot_binding_digest
        self.commits = 0
        self.rollbacks = 0
        self.execute_calls = 0
        self.stages: list[str] = []
        self.last_failure: T2Failure | None = None
        self._discarded = False

    # -- public ----------------------------------------------------------

    def execute(self, execution: DispatchExecutionRequest) -> AttemptExecution:
        if not isinstance(execution, DispatchExecutionRequest):
            raise TypeError("execution must be a DispatchExecutionRequest")
        self.stages = []
        self.last_failure = None
        try:
            self._precondition()
        except T2Failure as failure:
            return self._failed(failure)
        try:
            attempt = self._run(execution)
        except T2Failure as failure:
            self._rollback()
            return self._failed(failure)
        except Exception as exc:  # noqa: BLE001 - every other T2 failure rolls back
            self._rollback()
            return self._failed(
                T2Failure(
                    EXECUTE_FAILED,
                    f"{type(exc).__name__}: {exc}",
                    sqlstate=sqlstate_of(exc),
                )
            )
        try:
            self.connection.commit()
            self.commits += 1
        except Exception as exc:  # noqa: BLE001 - commit result is unknown
            self._discarded = True
            marker = getattr(self.connection, "mark_discarded", None)
            if callable(marker):
                marker()
            try:
                setattr(self.connection, "v29_discarded", True)
            except Exception:  # noqa: BLE001 - best effort marker
                pass
            return self._failed(
                T2Failure(
                    COMMIT_UNKNOWN,
                    f"{type(exc).__name__}: {exc}",
                    sqlstate=sqlstate_of(exc),
                )
            )
        return attempt

    # -- helpers ---------------------------------------------------------

    def _precondition(self) -> None:
        if self._discarded:
            raise T2Failure(DISPATCH_PRECONDITION, "connection_discarded")
        if getattr(self.connection, "autocommit", None) is not False:
            raise T2Failure(DISPATCH_PRECONDITION, "autocommit_required")
        if transaction_status(self.connection) != TRANSACTION_STATUS_IDLE:
            raise T2Failure(DISPATCH_PRECONDITION, "connection_not_idle")

    def _rollback(self) -> None:
        self.rollbacks += 1
        try:
            self.connection.rollback()
        except Exception:  # noqa: BLE001 - a failed rollback discards the connection
            self._discarded = True
            marker = getattr(self.connection, "mark_discarded", None)
            if callable(marker):
                marker()
            try:
                setattr(self.connection, "v29_discarded", True)
            except Exception:  # noqa: BLE001 - best effort marker
                pass

    def _failed(self, failure: T2Failure) -> AttemptExecution:
        self.last_failure = failure
        debt: dict[str, Any] = {"reason": failure.reason}
        if failure.detail:
            debt["detail"] = failure.detail
        if failure.sqlstate:
            debt["sqlstate"] = failure.sqlstate
        return AttemptExecution(
            result=ExecutionResult(
                "send_uncertain",
                cleanup="unknown",
                residual_debt=debt,
                settlement="withheld",
            ),
            executed=False,
        )

    def _run(self, execution: DispatchExecutionRequest) -> AttemptExecution:
        claim = execution.claim
        record = execution.record
        try:
            identity = AttemptIdentity.from_record(record)
        except AttemptIdentityError as exc:
            raise T2Failure(EVENT_APPEND_FAILED, f"identity:{exc.reason}") from exc
        if identity.run_id is not None and not self._run_stream_state(identity.run_id):
            raise T2Failure(
                STREAM_STATE_MISSING,
                f"run_stream_state missing for run_id={identity.run_id}",
            )
        request_state = execution.request.get("state")
        if isinstance(request_state, Mapping) and not self._cas_ready():
            raise T2Failure(
                CAS_UNAVAILABLE, "request declares state but no CAS writer is configured",
            )
        state_revision = record.get("state_revision")
        if type(state_revision) is not int or state_revision < 0:
            state_revision = 0

        # T2 owns the post-preparation event sequence: the committed prepared
        # event occupies entity seq 1 (written by T1), so the record builder
        # runs with include_prepared=False and start_entity_seq=1.  The two
        # appends below are expected_entity_seq 1 (dispatched) and 2 (terminal).
        dispatched = build_attempt_record(
            identity,
            event_kinds=(DISPATCHED_EVENT,),
            state_revision=state_revision,
        )
        self._append(DISPATCHED_EVENT, dispatched, 1)
        self.stages.append("dispatched")
        self._assert_claim(identity, claim)
        self.stages.append("claim")
        attempt = self._invoke(execution)
        self.stages.append("execute")
        cas_fields: dict[str, Any] = {}
        if isinstance(attempt.response, Mapping) and "state" in attempt.response:
            cas_fields = self._compare_and_set(identity, attempt.response["state"])
            self.stages.append("cas")
        terminal_kind, terminal_fields = self._settlement(execution, attempt, cas_fields)
        self._advance(identity.effect_id, terminal_fields.pop("_envelope"))
        self.stages.append("advance")
        terminal_options: dict[str, Any] = {}
        if terminal_kind == SETTLED_EVENT and terminal_fields.get("outcome") in {
            "succeeded", "failed",
        }:
            # F3: bind the terminal event to the committed authority outcome.
            # ``not_sent``/``cancelled`` have a NULL outcome column, and the
            # ``harness.unknown`` payload has no receipt_digest field, so only
            # the two settled outcome classes carry the binding.
            terminal_options["receipt_digest"] = self._outcome_digest(identity.effect_id)
        terminal = build_attempt_record(
            identity,
            event_kinds=(terminal_kind,),
            state_revision=state_revision,
            **terminal_options,
            **terminal_fields,
        )
        self._append(terminal_kind, terminal, 2)
        self.stages.append("terminal")
        return AttemptExecution(
            result=replace(attempt.result, settlement="withheld"),
            response=attempt.response,
            response_bytes=attempt.response_bytes,
            event_kinds=attempt.event_kinds,
            outcome=attempt.outcome,
            executed=attempt.executed,
            g5_reason_code=attempt.g5_reason_code,
            g5_outcome=attempt.g5_outcome,
            step_execution_id=attempt.step_execution_id,
        )

    def _cas_ready(self) -> bool:
        return self.episode_cas is not None and self.snapshot_binding_digest is not None

    def _run_stream_state(self, run_id: str) -> bool:
        try:
            with self.connection.cursor() as cursor:
                cursor.execute(RUN_STREAM_STATE_SQL, (run_id,))
                row = cursor.fetchone()
        except Exception as exc:  # noqa: BLE001 - the reader is a precondition
            raise T2Failure(
                STREAM_STATE_MISSING,
                f"run_stream_state read failed: {type(exc).__name__}",
                sqlstate=sqlstate_of(exc),
            ) from exc
        return row is not None

    def _append(self, event_kind: str, record: Mapping[str, Any], expected_seq: int) -> dict[str, Any]:
        try:
            payload = self.recorder.request_for_event(
                event_kind, record, expected_entity_seq=expected_seq,
            )
        except Exception as exc:  # noqa: BLE001 - an unencodable event is a T2 failure
            raise T2Failure(
                EVENT_APPEND_FAILED,
                f"{event_kind}:encode:{type(exc).__name__}:{exc}",
            ) from exc
        try:
            with self.connection.cursor() as cursor:
                cursor.execute(APPEND_SQL, (payload,))
                row = cursor.fetchone()
            response = _json_row(row)
        except Exception as exc:  # noqa: BLE001 - SQL failure rolls back
            raise T2Failure(
                EVENT_APPEND_FAILED,
                f"{event_kind}:{type(exc).__name__}:{exc}",
                sqlstate=sqlstate_of(exc),
            ) from exc
        if response.get("disposition") != "committed":
            raise T2Failure(
                EVENT_APPEND_FAILED,
                f"{event_kind}:{response.get('disposition')}:{response.get('reason')}",
            )
        return response

    def _assert_claim(self, identity: AttemptIdentity, claim: Mapping[str, Any]) -> None:
        try:
            with self.connection.cursor() as cursor:
                cursor.execute(EFFECT_CLAIM_SQL, (identity.effect_id,))
                row = cursor.fetchone()
        except Exception as exc:  # noqa: BLE001 - claim re-check failure rolls back
            raise T2Failure(
                CLAIM_CHANGED,
                f"claim_read:{type(exc).__name__}",
                sqlstate=sqlstate_of(exc),
            ) from exc
        if row is None or len(row) < 4:
            raise T2Failure(CLAIM_CHANGED, "effect_missing")
        status = row[0]
        attempt = int(row[1])
        fence = int(row[2])
        claim_owner = row[3]
        if status != "claimed":
            raise T2Failure(CLAIM_CHANGED, f"status={status}")
        if attempt != identity.attempt or fence != identity.fence:
            raise T2Failure(
                CLAIM_CHANGED, f"claim={attempt}/{fence} identity={identity.attempt}/{identity.fence}",
            )
        if claim_owner != claim["owner"]:
            raise T2Failure(CLAIM_CHANGED, "claim_owner_mismatch")

    def _invoke(self, execution: DispatchExecutionRequest) -> AttemptExecution:
        invoker = self.invoker
        if invoker is None:
            raise T2Failure(EXECUTE_FAILED, "invoker_missing")
        self.execute_calls += 1
        document: Mapping[str, Any] | None = None
        try:
            if callable(getattr(invoker, "invoke_document", None)):
                document, raw_response = invoker.invoke_document(execution.request_bytes)
            else:
                raw_response = invoker(execution.request_bytes)
        except Exception as exc:  # noqa: BLE001 - classify typed G5 results, roll back the rest
            if isinstance(exc, G5InvocationError):
                return classify_invocation_error(exc)
            state = sqlstate_of(exc)
            if state == "42501":
                raise T2Failure(
                    EXECUTE_DENIED,
                    f"{type(exc).__name__}: {exc}",
                    sqlstate=state,
                ) from exc
            raise T2Failure(
                EXECUTE_FAILED,
                f"{type(exc).__name__}: {exc}",
                sqlstate=state,
            ) from exc
        call = execution.request.get("call")
        call_key = call.get("key") if isinstance(call, Mapping) else None
        attempt = map_response_bytes(
            raw_response,
            call_key=call_key if isinstance(call_key, str) else None,
            output_decoder=self.output_decoder,
            output_budget=self.output_budget,
        )
        step_execution_id = None
        if isinstance(document, Mapping):
            candidate = document.get("step_execution_id")
            if isinstance(candidate, str):
                step_execution_id = candidate
        if step_execution_id is not None:
            attempt = replace(attempt, step_execution_id=step_execution_id)
        return attempt

    def _compare_and_set(
        self,
        identity: AttemptIdentity,
        state: Mapping[str, Any],
    ) -> dict[str, Any]:
        if not self._cas_ready():
            raise T2Failure(CAS_UNAVAILABLE, "episode_cas_not_configured")
        revision = state.get("revision")
        raw_state = _as_bytes(state.get("bytes"))
        if type(revision) is not int or revision < 0 or raw_state is None:
            raise T2Failure(CAS_UNAVAILABLE, "response_state_invalid")
        request = {
            "v": 1,
            "operation": "compare_and_set",
            "episode_id": identity.episode_id,
            "fiber_id": identity.fiber_id,
            "episode_epoch": identity.episode_epoch,
            "snapshot_binding_digest": self.snapshot_binding_digest,
            "expected_revision": revision,
            "state_bytes": base64.b64encode(raw_state).decode("ascii"),
            "state_digest": hp.state_digest(raw_state),
        }
        try:
            result = self.episode_cas(request)
        except Exception as exc:  # noqa: BLE001 - a CAS failure rolls back everything
            raise T2Failure(
                CAS_UNAVAILABLE,
                f"{type(exc).__name__}: {exc}",
                sqlstate=sqlstate_of(exc),
            ) from exc
        if not isinstance(result, Mapping):
            raise T2Failure(CAS_UNAVAILABLE, "cas_result_invalid")
        disposition = result.get("disposition")
        if disposition != "ok":
            raise T2Failure(
                CAS_CONFLICT, f"{disposition}:{result.get('reason')}",
            )
        new_revision = result.get("revision")
        new_digest = result.get("state_digest")
        if type(new_revision) is not int or not isinstance(new_digest, str):
            raise T2Failure(CAS_UNAVAILABLE, "cas_result_incomplete")
        return {
            "state_revision_after": new_revision,
            "state_digest_after": new_digest,
        }

    def _settlement(
        self,
        execution: DispatchExecutionRequest,
        attempt: AttemptExecution,
        cas_fields: Mapping[str, Any],
    ) -> tuple[str, dict[str, Any]]:
        result = attempt.result
        claim = execution.claim
        token = {
            "attempt": claim["attempt"],
            "fence": claim["fence"],
            "owner": claim["owner"],
        }
        if result.disposition == "known_not_sent":
            envelope: dict[str, Any] = {
                "v": 2,
                "class": "not_sent",
                "claim": dict(token),
                "body": {
                    "kind": execution.dispatch.kind,
                    "request_key": PROJECTION_REQUEST_PREFIX + str(claim["effect_id"]),
                },
            }
            fields: dict[str, Any] = {
                "outcome": "not_sent",
                "audit_only": False,
                "reason_code": NOT_SENT_REASON_CODE,
                "_envelope": envelope,
            }
            return SETTLED_EVENT, fields
        step = DriverStep(
            effect_id=str(claim["effect_id"]),
            token=dict(token),
            kind=str(execution.dispatch.kind),
            input=dict(execution.dispatch.input),
            context=dict(execution.dispatch.context),
        )
        envelope = settlement_envelope(step, result)
        outcome = attempt.outcome
        common: dict[str, Any] = {"_envelope": envelope}
        if isinstance(attempt.step_execution_id, str):
            common["step_execution_id"] = attempt.step_execution_id
        if attempt.response_bytes is not None:
            common["response_digest"] = hp.response_digest(attempt.response_bytes)
        if outcome == "succeeded":
            response = attempt.response if isinstance(attempt.response, Mapping) else {}
            if isinstance(result.value, Mapping):
                output = canonical_json_bytes(dict(result.value))
            else:
                output = _as_bytes(response.get("output"))
            if output is None:
                raise T2Failure(SETTLEMENT_FAILED, "success_response_without_output")
            fields = {
                "outcome": "succeeded",
                "audit_only": False,
                "output_digest": hp.output_digest(output),
                **common,
                **dict(cas_fields),
            }
            return SETTLED_EVENT, fields
        if outcome == "failed":
            code = None
            if isinstance(result.error, Mapping) and isinstance(result.error.get("code"), str):
                code = result.error["code"]
            if code is None:
                raise T2Failure(SETTLEMENT_FAILED, "failure_without_reason_code")
            fields = {
                "outcome": "failed",
                "audit_only": False,
                "reason_code": code,
                **common,
            }
            return SETTLED_EVENT, fields
        if outcome == "unknown":
            debt_id = str(
                uuid.uuid5(
                    uuid.NAMESPACE_URL,
                    DEBT_ID_TEMPLATE.format(
                        attempt_id=claim["harness_attempt_id"], stage="execution",
                    ),
                )
            )
            fields = {
                "reason_code": UNKNOWN_REASON_CODE,
                "debt_id": debt_id,
                "debt_kind": "execution",
                **common,
            }
            return UNKNOWN_EVENT, fields
        raise T2Failure(SETTLEMENT_FAILED, f"unmapped_outcome:{outcome}")

    def _advance(self, effect_id: str, envelope: Mapping[str, Any]) -> dict[str, Any]:
        payload = canonical_json_bytes(dict(envelope))
        try:
            with self.connection.cursor() as cursor:
                cursor.execute(ADVANCE_V2_SQL, (effect_id, payload))
                row = cursor.fetchone()
            response = _json_row(row)
        except Exception as exc:  # noqa: BLE001 - settlement failure rolls back
            raise T2Failure(
                SETTLEMENT_FAILED,
                f"{type(exc).__name__}: {exc}",
                sqlstate=sqlstate_of(exc),
            ) from exc
        if response.get("disposition") != "committed":
            error = response.get("error")
            code = error.get("code") if isinstance(error, Mapping) else None
            detail = (
                f"{response.get('disposition')}:{response.get('reason')}"
                if code is None
                else f"{code}:{response.get('reason')}"
            )
            raise T2Failure(SETTLEMENT_FAILED, detail)
        return response

    def _outcome_digest(self, effect_id: str) -> str:
        try:
            with self.connection.cursor() as cursor:
                cursor.execute(EFFECT_OUTCOME_DIGEST_SQL, (effect_id,))
                row = cursor.fetchone()
        except Exception as exc:  # noqa: BLE001 - missing binding rolls back
            raise T2Failure(
                SETTLEMENT_FAILED,
                f"outcome_digest_read:{type(exc).__name__}",
                sqlstate=sqlstate_of(exc),
            ) from exc
        digest = row[0] if row is not None and len(row) >= 1 else None
        if not isinstance(digest, str) or len(digest) != 64:
            raise T2Failure(SETTLEMENT_FAILED, "outcome_digest_missing")
        return digest


class HarnessDispatchAuthority:
    """One object that is both the T1 admission port and the T2 execution port."""

    owns_attempt_events = True

    def __init__(self, admission: Any, transaction: G5DispatchTransaction) -> None:
        if not callable(getattr(admission, "admit", None)):
            raise ValueError("admission must expose a callable admit")
        if not isinstance(transaction, G5DispatchTransaction):
            raise ValueError("transaction must be a G5DispatchTransaction")
        self.admission = admission
        self.transaction = transaction

    # -- admission port --------------------------------------------------

    def admit(self, *args: Any, **kwargs: Any) -> Any:
        return self.admission.admit(*args, **kwargs)

    def read_terminal_payload(self, attempt_id: str) -> Any:
        return self.admission.read_terminal_payload(attempt_id)

    def read_committed_outcome(self, *args: Any, **kwargs: Any) -> Any:
        return self.admission.read_committed_outcome(*args, **kwargs)

    @property
    def rejection_detail(self) -> Any:
        return getattr(self.admission, "rejection_detail", None)

    # -- execution port --------------------------------------------------

    def execute(self, execution: DispatchExecutionRequest) -> AttemptExecution:
        return self.transaction.execute(execution)


@dataclass(frozen=True)
class HarnessDispatchComposition:
    """The composed gateway plus the exact authorities it runs on."""

    gateway: HarnessGateway
    config: HarnessGatewayConfig
    authority: HarnessDispatchAuthority
    admission: Any
    transaction: G5DispatchTransaction


def compose_harness_dispatch(
    *,
    connection: Any,
    recorder: Any,
    output_decoder: Callable[[str, bytes], Mapping[str, Any]],
    budget: Mapping[str, int],
    admission_id: str,
    build_id: str,
    logical_artifact_id: str,
    admission: Any = None,
    invoker: Any = None,
    episode_cas: Any = None,
    snapshot_binding_digest: str | None = None,
) -> HarnessDispatchComposition:
    """Build the minimal real dispatch gateway (not wired into the worker).

    ``recorder`` must be a configured ``HarnessAttemptRecorder`` (contract,
    descriptor and budget digests plus ``state_revision``); this function never
    invents prepared identity material.  ``admission`` defaults to
    ``SqlAttemptAdmission`` on the same writer connection: T1 commits its own
    transaction and T2 then uses the same connection for its single
    transaction.  The A5-P grant documented in the module docstring is a
    deployment prerequisite, not something this function performs.
    """

    if not isinstance(budget, Mapping):
        raise ValueError("budget must be a mapping")
    budget_copy = dict(budget)
    hp.validate_budget(budget_copy)
    if not callable(getattr(recorder, "prepared_request", None)):
        raise ValueError("recorder must expose prepared_request")
    if not callable(getattr(recorder, "request_for_event", None)):
        raise ValueError("recorder must expose request_for_event")
    prepared = getattr(recorder, "_prepared", None)
    if not isinstance(prepared, Mapping):
        raise ValueError("recorder must carry prepared identity material")
    for name in ("contract_digest", "descriptor_digest", "budget_digest"):
        if not isinstance(prepared.get(name), str):
            raise ValueError(f"recorder is missing prepared {name}")
    if type(prepared.get("state_revision")) is not int:
        raise ValueError("recorder is missing prepared state_revision")
    if not callable(output_decoder):
        raise ValueError("output_decoder must be callable")
    if admission is None:
        admission = SqlAttemptAdmission(connection)
    if invoker is None:
        invoker = G5Invoker(
            connection,
            admission_id=admission_id,
            build_id=build_id,
            logical_artifact_id=logical_artifact_id,
            budget=budget_copy,
        )
    transaction = G5DispatchTransaction(
        connection,
        recorder=recorder,
        invoker=invoker,
        output_decoder=output_decoder,
        output_budget=budget_copy["output_bytes"],
        episode_cas=episode_cas,
        snapshot_binding_digest=snapshot_binding_digest,
    )
    authority = HarnessDispatchAuthority(admission, transaction)
    config = HarnessGatewayConfig(
        budget=budget_copy,
        profile="s1_wasm",
        admission_id=admission_id,
        build_id=build_id,
        logical_artifact_id=logical_artifact_id,
        invoker=invoker,
        output_decoder=output_decoder,
        attempt_recorder=recorder,
        admission=authority,
        execution=authority,
    )
    return HarnessDispatchComposition(
        gateway=HarnessGateway(config),
        config=config,
        authority=authority,
        admission=admission,
        transaction=transaction,
    )


__all__ = [
    "APPEND_SQL",
    "EFFECT_CLAIM_SQL",
    "EFFECT_OUTCOME_DIGEST_SQL",
    "ADVANCE_V2_SQL",
    "EPISODE_CAS_SQL",
    "RUN_STREAM_STATE_SQL",
    "DISPATCH_PRECONDITION",
    "STREAM_STATE_MISSING",
    "EVENT_APPEND_FAILED",
    "CLAIM_CHANGED",
    "EXECUTE_DENIED",
    "EXECUTE_FAILED",
    "CAS_UNAVAILABLE",
    "CAS_CONFLICT",
    "SETTLEMENT_FAILED",
    "COMMIT_UNKNOWN",
    "NOT_SENT_REASON_CODE",
    "UNKNOWN_REASON_CODE",
    "T2Failure",
    "SqlEpisodeSnapshotCas",
    "G5DispatchTransaction",
    "HarnessDispatchAuthority",
    "HarnessDispatchComposition",
    "compose_harness_dispatch",
]
