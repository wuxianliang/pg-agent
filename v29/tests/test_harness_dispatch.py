#!/usr/bin/env python3
"""V29 G5H-R1-02 gate: admission-gated gateway and one-transaction T2.

Pure-Python standalone gate.  It uses a stub writer connection and a fake
``execute_step`` document invoker; it never connects to PostgreSQL, a provider,
or the network.  Live PG/G5 evidence belongs to R1-03.

Covered here:

* the gateway's default fail-closed behavior (no admission / no execution /
  no prepared builder) with zero invoker calls and ``settlement="withheld"``;
* the admission decision switch (fresh/replay/pending/unknown/conflict/stale/
  refused/integrity_error and pre-boundary ``known_not_sent``);
* T2 single-connection/single-transaction/one-commit success;
* T2 failure mapping (precondition, dispatched append, claim change, execute
  denial, CAS unavailability/conflict, settlement, terminal append, missing
  run stream state) with rollback and no residual commit;
* F2 (``invoke_document`` exposes ``step_execution_id``) and F3
  (``receipt_digest`` binds the terminal event to ``effects.outcome_digest``);
* the worker ``settlement_envelope`` withheld guard.

Run with:

    uv run --frozen python v29/tests/test_harness_dispatch.py
"""
from __future__ import annotations

import json
import sys
from dataclasses import replace
from pathlib import Path
from typing import Any, Mapping

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v29.contracts.envelope import canonical_json_bytes  # noqa: E402
from v29.runtime import harness_attempts as ha  # noqa: E402
from v29.runtime import harness_composition as hc  # noqa: E402
from v29.runtime import harness_dispatch as hd  # noqa: E402
from v29.runtime import harness_gateway as hg  # noqa: E402
from v29.runtime import harness_protocol as hp  # noqa: E402
from v29.runtime.gateway import ExecutionResult, GatewayDispatch  # noqa: E402
from v29.runtime.worker import DriverStep, settlement_envelope  # noqa: E402

CASES = 0

ATTEMPT_ID = ha.derive_attempt_id(
    "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb", 2, 1,
)
EFFECT_ID = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"
EPISODE_ID = "cccccccc-cccc-4ccc-8ccc-cccccccccccc"
FIBER_ID = "dddddddd-dddd-4ddd-8ddd-dddddddddddd"
RUN_ID = "eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee"
ARTIFACT_ID = "ffffffff-ffff-4fff-8fff-ffffffffffff"
ADMISSION_ID = "11111111-1111-4111-8111-111111111111"
BUILD_ID = "12345678-1234-4234-8234-123456789abc"
STEP_ID = "22222222-2222-4222-8222-222222222222"
CONTRACT_DIGEST = "a" * 64
DESCRIPTOR_DIGEST = "b" * 64
BUDGET_DIGEST = "c" * 64
BINDING_DIGEST = "d" * 64
OUTCOME_DIGEST = "e" * 64
STATE_DIGEST = "f" * 64
OK_OUTPUT = b'{"status":"ok","output":{"value":1}}'
DEFAULT_BUDGET = {
    "depth": 1,
    "fuel": 1_000_000,
    "input_bytes": 1_048_576,
    "memory_bytes": 1_048_576,
    "output_bytes": 1_048_576,
    "table_elements": 64,
}


def check(condition: bool, label: str) -> None:
    global CASES
    CASES += 1
    if not condition:
        raise AssertionError(label)


def expect_raises(exc_type: type[BaseException], fn: Any, label: str) -> None:
    global CASES
    CASES += 1
    try:
        fn()
    except exc_type:
        return
    except Exception as exc:  # noqa: BLE001 - the gate reports the wrong exception type
        raise AssertionError(
            f"{label}: expected {exc_type.__name__}, got {type(exc).__name__}: {exc}"
        ) from exc
    raise AssertionError(f"{label}: expected {exc_type.__name__}, no error was raised")


def encode_ok(output: bytes = OK_OUTPUT, *, state: Mapping[str, Any] | None = None) -> bytes:
    document: dict[str, Any] = {"v": 1, "disposition": "ok", "output": output}
    if state is not None:
        document["state"] = dict(state)
    return hp.encode_response(document, kind="dispatch")


def encode_error(
    disposition: str = "error", code: str = "handler_failed",
) -> bytes:
    return hp.encode_response(
        {"v": 1, "disposition": disposition, "error": {"code": code, "detail": ""}},
        kind="dispatch",
    )


class StubInvoker:
    """Document invoker double; no SQL is issued by the fake G5 itself."""

    def __init__(self, response: bytes | None = None, *, document: Any = None,
                 error: BaseException | None = None) -> None:
        self.response = encode_ok() if response is None else response
        self.document = document
        self.error = error
        self.calls: list[bytes] = []

    def invoke_document(self, request_bytes: bytes) -> tuple[dict[str, Any], bytes]:
        self.calls.append(bytes(request_bytes))
        if self.error is not None:
            raise self.error
        if self.document is not None:
            document = dict(self.document)
        else:
            document = {"disposition": "ok", "step_execution_id": STEP_ID}
        return document, self.response

    __call__ = lambda self, request_bytes: self.invoke_document(request_bytes)[1]


class StoppedAppend(Exception):
    """Marker raised by the stub when the test asked for a failure."""


class StubCursor:
    def __init__(self, connection: "StubConnection") -> None:
        self.connection = connection
        self._row: Any = None

    def __enter__(self) -> "StubCursor":
        return self

    def __exit__(self, *exc_info: Any) -> bool:
        return False

    def execute(self, sql: str, params: Any = None) -> None:
        self.connection.transaction_status = 1
        self.connection.statements.append((sql, params))
        self._row = self.connection.handle(sql, params)

    def fetchone(self) -> Any:
        return self._row


class StubConnection:
    """One writer connection with exactly the statements T2 issues."""

    def __init__(
        self,
        *,
        claim: tuple[Any, ...] = ("claimed", 2, 1, "worker-1"),
        appends: Any = None,
        advance: Mapping[str, Any] | None = None,
        outcome_digest: str | None = OUTCOME_DIGEST,
        stream_state: bool = True,
        claim_error: BaseException | None = None,
        commit_error: BaseException | None = None,
    ) -> None:
        self.autocommit = False
        self.transaction_status = 0
        self.commits = 0
        self.rollbacks = 0
        self.cursors = 0
        self.statements: list[tuple[str, Any]] = []
        self.append_payloads: list[dict[str, Any]] = []
        self.advance_envelopes: list[dict[str, Any]] = []
        self.claim = claim
        self.claim_error = claim_error
        self.appends = list(appends) if appends is not None else None
        self.advance_response = dict(
            advance or {"disposition": "committed", "reason": None}
        )
        self.outcome_digest = outcome_digest
        self.stream_state = stream_state
        self.commit_error = commit_error

    def cursor(self) -> StubCursor:
        self.cursors += 1
        return StubCursor(self)

    def commit(self) -> None:
        if self.commit_error is not None:
            raise self.commit_error
        self.commits += 1
        self.transaction_status = 0

    def rollback(self) -> None:
        self.rollbacks += 1
        self.transaction_status = 0

    def handle(self, sql: str, params: Any = None) -> Any:
        if "run_stream_state" in sql:
            return (1,) if self.stream_state else None
        if "harness_event_append" in sql:
            payload = json.loads(bytes(params[0]).decode("utf-8"))
            self.append_payloads.append(payload)
            disposition = "committed"
            reason = None
            if self.appends:
                item = self.appends.pop(0)
                if isinstance(item, Mapping):
                    disposition = item.get("disposition", "committed")
                    reason = item.get("reason")
                else:
                    disposition = item
            return (json.dumps({
                "disposition": disposition,
                "reason": reason,
                "entity_seq": len(self.append_payloads) + 1,
                "global_seq": len(self.append_payloads) + 10,
                "event_id": None,
            }).encode("utf-8"),)
        if "outcome_digest" in sql:
            return None if self.outcome_digest is None else (self.outcome_digest,)
        if "status, attempt, fence, claim_owner" in sql:
            if self.claim_error is not None:
                raise self.claim_error
            return self.claim
        if "advance_v2" in sql:
            self.advance_envelopes.append(json.loads(bytes(params[1]).decode("utf-8")))
            return (json.dumps(self.advance_response).encode("utf-8"),)
        raise AssertionError(f"unexpected SQL: {sql}")


def budget(**overrides: Any) -> dict[str, Any]:
    value = dict(DEFAULT_BUDGET)
    value.update(overrides)
    return value


def make_target() -> ha.FrozenTarget:
    return ha.FrozenTarget(
        profile="s1_wasm",
        build_id=BUILD_ID,
        logical_artifact_id=ARTIFACT_ID,
        abi_version=hp.S1_ABI_VERSION,
        contract_digest=CONTRACT_DIGEST,
        descriptor_digest=DESCRIPTOR_DIGEST,
        budget_digest=BUDGET_DIGEST,
        execution_lane="g5",
    )


def make_request_bytes() -> bytes:
    return hp.encode_request({
        "v": 1,
        "kind": "dispatch",
        "harness": {
            "logical_artifact_id": ARTIFACT_ID,
            "build_id": BUILD_ID,
            "abi_version": hp.S1_ABI_VERSION,
        },
        "assoc": {
            "harness_attempt_id": ATTEMPT_ID,
            "effect_id": EFFECT_ID,
            "episode_id": EPISODE_ID,
            "fiber_id": FIBER_ID,
            "attempt": 2,
            "fence": 1,
            "run_id": RUN_ID,
            "generation": 1,
        },
        "call": {
            "key": "tool.echo",
            "op": "echo",
            "input": b"payload",
            "budget": budget(),
        },
        "expect": {"output_schema_version": hp.OUTPUT_SCHEMA_VERSION},
    })


REQUEST_BYTES = make_request_bytes()
REQUEST = hp.decode_request(REQUEST_BYTES)


def make_identity() -> ha.AttemptIdentity:
    return ha.AttemptIdentity(
        harness_attempt_id=ATTEMPT_ID,
        effect_id=EFFECT_ID,
        attempt=2,
        fence=1,
        request_kind="dispatch",
        request_digest=hp.request_digest(REQUEST_BYTES),
        input_digest=hp.input_digest(REQUEST["call"]["input"]),
        binding_digest=BINDING_DIGEST,
        fiber_id=FIBER_ID,
        episode_id=EPISODE_ID,
        episode_epoch=1,
        run_id=RUN_ID,
        generation=1,
        target=make_target(),
    )


def make_claim(**overrides: Any) -> dict[str, Any]:
    value = {
        "attempt": 2,
        "fence": 1,
        "owner": "worker-1",
        "episode_id": EPISODE_ID,
        "fiber_id": FIBER_ID,
        "effect_id": EFFECT_ID,
        "binding_digest": BINDING_DIGEST,
        "harness_attempt_id": ATTEMPT_ID,
        "run_id": RUN_ID,
        "generation": 1,
        "episode_epoch": 1,
        "pre_boundary_not_sent": False,
        "expected_entity_seq": 1,
    }
    value.update(overrides)
    return value


def make_record(**overrides: Any) -> dict[str, Any]:
    return ha.build_attempt_record(make_identity(), **overrides)


def make_recorder(**overrides: Any) -> hc.HarnessAttemptRecorder:
    options = {
        "contract_digest": CONTRACT_DIGEST,
        "descriptor_digest": DESCRIPTOR_DIGEST,
        "budget_digest": BUDGET_DIGEST,
        "state_revision": 0,
        "profile": "s1_wasm",
        "logical_artifact_id": ARTIFACT_ID,
        "build_id": BUILD_ID,
        "abi_version": hp.S1_ABI_VERSION,
        "execution_lane": "g5",
    }
    options.update(overrides)
    return hc.HarnessAttemptRecorder(**options)


def make_execution(
    *,
    record: Mapping[str, Any] | None = None,
    claim: Mapping[str, Any] | None = None,
    request: Mapping[str, Any] | None = None,
    request_bytes: bytes | None = None,
) -> hg.DispatchExecutionRequest:
    dispatch = GatewayDispatch(
        effect_id=EFFECT_ID,
        run_id=RUN_ID,
        kind="tool_call",
        input={"key": "tool.echo", "op": "echo", "input": b"payload"},
        context=dict(claim or make_claim()),
    )
    return hg.DispatchExecutionRequest(
        request_bytes=request_bytes or REQUEST_BYTES,
        request=dict(request or REQUEST),
        claim=dict(claim or make_claim()),
        dispatch=dispatch,
        output_decoder=lambda key, data: json.loads(data.decode("utf-8")),
        output_budget=DEFAULT_BUDGET["output_bytes"],
        record=dict(record or make_record()),
    )


def make_transaction(
    connection: StubConnection,
    invoker: StubInvoker,
    *,
    episode_cas: Any = None,
    snapshot_binding_digest: str | None = None,
) -> hd.G5DispatchTransaction:
    return hd.G5DispatchTransaction(
        connection,
        recorder=make_recorder(),
        invoker=invoker,
        output_decoder=lambda key, data: json.loads(data.decode("utf-8")),
        output_budget=DEFAULT_BUDGET["output_bytes"],
        episode_cas=episode_cas,
        snapshot_binding_digest=snapshot_binding_digest,
    )


class FakeAdmission:
    """Admission double with scripted decisions and committed replay facts."""

    def __init__(
        self,
        decisions: Any = ("fresh",),
        reason: str | None = None,
        *,
        terminal: Mapping[str, Any] | None = None,
        outcome: Any = None,
        rejection_detail: str | None = None,
        error: BaseException | None = None,
    ) -> None:
        self.decisions = list(decisions) if not isinstance(decisions, str) else [decisions]
        self.reason = reason
        self.terminal = terminal
        self.outcome = outcome
        self.rejection_detail = rejection_detail
        self.error = error
        self.calls: list[dict[str, Any]] = []

    def admit(self, record: Mapping[str, Any], prepared_request: Any, *,
              claim_owner: str | None = None) -> Any:
        self.calls.append({
            "record": record,
            "prepared_request": prepared_request,
            "claim_owner": claim_owner,
        })
        if self.error is not None:
            raise self.error
        index = min(len(self.calls) - 1, len(self.decisions) - 1)
        decision = self.decisions[index]
        return ha.AdmissionResult(
            decision=ha.AttemptDecision(decision),
            reason=self.reason,
            attempt_id=record.get("harness_attempt_id"),
            disposition="committed" if decision == "fresh" else "replay",
        )

    def read_terminal_payload(self, attempt_id: str) -> Any:
        return self.terminal

    def read_committed_outcome(self, *args: Any) -> Any:
        return self.outcome


def make_gateway(
    admission: Any,
    execution: Any,
    invoker: StubInvoker,
    *,
    recorder: Any = None,
) -> tuple[hg.HarnessGateway, Any]:
    config = hg.HarnessGatewayConfig(
        budget=budget(),
        profile="s1_wasm",
        admission_id=ADMISSION_ID,
        build_id=BUILD_ID,
        logical_artifact_id=ARTIFACT_ID,
        invoker=invoker,
        output_decoder=lambda key, data: json.loads(data.decode("utf-8")),
        attempt_recorder=recorder if recorder is not None else make_recorder(),
        admission=admission,
        execution=execution,
    )
    return hg.HarnessGateway(config), config


def make_dispatch() -> GatewayDispatch:
    return GatewayDispatch(
        effect_id=EFFECT_ID,
        run_id=RUN_ID,
        kind="tool_call",
        input={"key": "tool.echo", "op": "echo", "input": b"payload"},
        context=make_claim(),
    )


def start(gateway: hg.HarnessGateway) -> Any:
    return gateway.start(RUN_ID, {"run_id": RUN_ID}, {"run_id": RUN_ID})


# ---------------------------------------------------------------------------
# T2 single transaction
# ---------------------------------------------------------------------------


def test_t2_single_commit_success() -> None:
    connection = StubConnection()
    invoker = StubInvoker()
    transaction = make_transaction(connection, invoker)
    attempt = transaction.execute(make_execution())
    check(attempt.result.disposition == "responded_ok", "T2 success disposition")
    check(attempt.result.value == {"status": "ok", "output": {"value": 1}},
          "T2 success decoded value")
    check(attempt.result.settlement == "withheld", "T2 result is withheld (already settled)")
    check(attempt.result.replayed is False, "T2 result is not a replay")
    check(attempt.outcome == "succeeded", "T2 outcome succeeded")
    check(attempt.step_execution_id == STEP_ID, "F2 step_execution_id captured")
    check(transaction.commits == 1, "T2 commits exactly once")
    check(connection.commits == 1, "T2 connection commits exactly once")
    check(transaction.rollbacks == 0 and connection.rollbacks == 0, "T2 success rolls back nothing")
    check(transaction.execute_calls == 1 and len(invoker.calls) == 1,
          "T2 invokes execute_step exactly once")
    check(transaction.connection is connection, "T2 holds exactly one writer connection")
    check(len(connection.append_payloads) == 2, "T2 appends dispatched and terminal")
    dispatched = connection.append_payloads[0]
    terminal = connection.append_payloads[1]
    check(dispatched["event_kind"] == "harness.dispatched", "dispatched event kind")
    check(dispatched["expected_entity_seq"] == 1, "dispatched expected seq 1")
    check(dispatched["payload"]["execution_lane"] == "g5", "dispatched lane")
    check(terminal["event_kind"] == "harness.settled", "terminal event kind")
    check(terminal["expected_entity_seq"] == 2, "terminal expected seq 2")
    check(terminal["payload"]["outcome"] == "succeeded", "terminal outcome")
    check(terminal["payload"]["output_digest"] == hp.output_digest(canonical_json_bytes(json.loads(OK_OUTPUT))),
          "terminal output digest over canonical result bytes")
    check(terminal["payload"]["step_execution_id"] == STEP_ID,
          "F2 terminal carries step_execution_id")
    check(terminal["payload"]["receipt_digest"] == OUTCOME_DIGEST,
          "F3 terminal receipt_digest binds effects.outcome_digest")
    check(terminal["payload"]["response_digest"] == hp.response_digest(encode_ok()),
          "terminal response digest")
    check(terminal["payload"]["audit_only"] is False, "terminal audit_only false")
    check(len(connection.advance_envelopes) == 1, "one settlement envelope")
    envelope = connection.advance_envelopes[0]
    check(envelope["v"] == 1 and envelope["class"] == "success", "settlement envelope class")
    check(envelope["claim"] == {"attempt": 2, "fence": 1, "owner": "worker-1"},
          "settlement envelope claim token")
    check(envelope["body"]["result"] == {"status": "ok", "output": {"value": 1}},
          "settlement envelope carries the decoded result")
    kinds = [
        payload["event_kind"] for payload in connection.append_payloads
    ]
    check(kinds == ["harness.dispatched", "harness.settled"], "event order")
    check(all(sql[0].startswith("SELECT") for sql in connection.statements),
          "T2 issues SELECT-only SQL on the writer connection")


def test_t2_failure_rolls_back() -> None:
    # Precondition: autocommit-enabled connection -> zero statements.
    connection = StubConnection()
    connection.autocommit = True
    transaction = make_transaction(connection, StubInvoker())
    attempt = transaction.execute(make_execution())
    check(attempt.result.residual_debt["reason"] == hd.DISPATCH_PRECONDITION,
          "autocommit precondition reason")
    check(attempt.result.settlement == "withheld", "precondition is withheld")
    check(connection.statements == [] and connection.commits == 0,
          "precondition issues no SQL and never commits")

    # Precondition: non-idle connection -> zero statements.
    connection = StubConnection()
    connection.transaction_status = 1
    transaction = make_transaction(connection, StubInvoker())
    attempt = transaction.execute(make_execution())
    check(attempt.result.residual_debt["reason"] == hd.DISPATCH_PRECONDITION,
          "non-idle precondition reason")
    check(connection.statements == [], "non-idle precondition issues no SQL")

    # Missing run_stream_state is explicit and rolls back before any write (F4).
    connection = StubConnection(stream_state=False)
    invoker = StubInvoker()
    transaction = make_transaction(connection, invoker)
    attempt = transaction.execute(make_execution())
    check(attempt.result.residual_debt["reason"] == hd.STREAM_STATE_MISSING,
          "F4 missing run_stream_state reason")
    check(attempt.result.settlement == "withheld", "F4 result is withheld")
    check(connection.append_payloads == [], "F4 writes no attempt event")
    check(len(invoker.calls) == 0, "F4 never executes")
    check(connection.commits == 0 and connection.rollbacks == 1,
          "F4 rolls back, never commits")

    # Dispatched append refusal -> rollback, zero execute.
    connection = StubConnection(appends=[{"disposition": "refused", "reason": "invalid_transition"}])
    invoker = StubInvoker()
    transaction = make_transaction(connection, invoker)
    attempt = transaction.execute(make_execution())
    check(attempt.result.residual_debt["reason"] == hd.EVENT_APPEND_FAILED,
          "dispatched refusal reason")
    check(len(invoker.calls) == 0, "dispatched refusal never executes")
    check(connection.commits == 0 and connection.rollbacks == 1,
          "dispatched refusal rolls back")

    # Claim changed between T1 and T2 -> rollback, zero execute.
    connection = StubConnection(claim=("succeeded", 2, 1, "worker-1"))
    invoker = StubInvoker()
    transaction = make_transaction(connection, invoker)
    attempt = transaction.execute(make_execution())
    check(attempt.result.residual_debt["reason"] == hd.CLAIM_CHANGED,
          "claim change reason")
    check(len(invoker.calls) == 0, "claim change never executes")
    check(connection.commits == 0 and connection.rollbacks == 1,
          "claim change rolls back")

    # Claim owner mismatch -> rollback, zero execute.
    connection = StubConnection(claim=("claimed", 2, 1, "other-worker"))
    invoker = StubInvoker()
    transaction = make_transaction(connection, invoker)
    attempt = transaction.execute(make_execution())
    check(attempt.result.residual_debt["reason"] == hd.CLAIM_CHANGED,
          "claim owner mismatch reason")
    check(len(invoker.calls) == 0, "claim owner mismatch never executes")

    # Execute denial (SQLSTATE 42501) -> fail closed, never commit (A5-P).
    denial = RuntimeError("permission denied for function execute_step")
    denial.pgcode = "42501"
    connection = StubConnection()
    invoker = StubInvoker(error=denial)
    transaction = make_transaction(connection, invoker)
    attempt = transaction.execute(make_execution())
    check(attempt.result.residual_debt["reason"] == hd.EXECUTE_DENIED,
          "A5-P execute denial reason")
    check(attempt.result.residual_debt["sqlstate"] == "42501",
          "A5-P execute denial sqlstate")
    check(attempt.result.settlement == "withheld", "A5-P execute denial is withheld")
    check(connection.commits == 0 and connection.rollbacks == 1,
          "A5-P execute denial rolls back")
    check(len(invoker.calls) == 1, "A5-P denial still counts the single attempt")

    # Generic execute failure -> rollback.
    connection = StubConnection()
    invoker = StubInvoker(error=RuntimeError("driver boom"))
    transaction = make_transaction(connection, invoker)
    attempt = transaction.execute(make_execution())
    check(attempt.result.residual_debt["reason"] == hd.EXECUTE_FAILED,
          "execute failure reason")
    check(connection.commits == 0 and connection.rollbacks == 1,
          "execute failure rolls back")

    # Settlement refusal -> rollback after execute.
    connection = StubConnection(advance={"disposition": "refused", "reason": "stale_claim"})
    invoker = StubInvoker()
    transaction = make_transaction(connection, invoker)
    attempt = transaction.execute(make_execution())
    check(attempt.result.residual_debt["reason"] == hd.SETTLEMENT_FAILED,
          "settlement refusal reason")
    check(len(invoker.calls) == 1, "settlement refusal executed once")
    check(connection.commits == 0 and connection.rollbacks == 1,
          "settlement refusal rolls back")

    # Missing outcome digest binding -> rollback (F3).
    connection = StubConnection(outcome_digest=None)
    invoker = StubInvoker()
    transaction = make_transaction(connection, invoker)
    attempt = transaction.execute(make_execution())
    check(attempt.result.residual_debt["reason"] == hd.SETTLEMENT_FAILED,
          "missing outcome digest reason")
    check(connection.commits == 0 and connection.rollbacks == 1,
          "missing outcome digest rolls back")

    # Terminal append refusal -> rollback after settlement.
    connection = StubConnection(appends=["committed", {"disposition": "refused", "reason": "stream_sealed"}])
    invoker = StubInvoker()
    transaction = make_transaction(connection, invoker)
    attempt = transaction.execute(make_execution())
    check(attempt.result.residual_debt["reason"] == hd.EVENT_APPEND_FAILED,
          "terminal append refusal reason")
    check(connection.commits == 0 and connection.rollbacks == 1,
          "terminal append refusal rolls back")

    # Unknown commit result -> commit_unknown, no retry, connection discarded.
    connection = StubConnection(commit_error=RuntimeError("connection reset"))
    invoker = StubInvoker()
    transaction = make_transaction(connection, invoker)
    attempt = transaction.execute(make_execution())
    check(attempt.result.residual_debt["reason"] == hd.COMMIT_UNKNOWN,
          "commit unknown reason")
    check(attempt.result.settlement == "withheld", "commit unknown is withheld")
    check(connection.commits == 0, "commit unknown records no commit")
    check(transaction.commits == 0, "commit unknown T2 counter is zero")
    check(len(invoker.calls) == 1, "commit unknown is not retried")


def test_t2_known_not_sent_and_unknown() -> None:
    connection = StubConnection()
    invoker = StubInvoker(error=hg.G5KnownNotSent())
    transaction = make_transaction(connection, invoker)
    attempt = transaction.execute(make_execution())
    check(attempt.result.disposition == "known_not_sent", "known_not_sent disposition")
    check(attempt.result.settlement == "withheld", "known_not_sent T2 result is withheld")
    envelope = connection.advance_envelopes[0]
    check(envelope["v"] == 2 and envelope["class"] == "not_sent",
          "known_not_sent uses the v2 not_sent contract")
    check(envelope["body"]["kind"] == "tool_call", "not_sent body kind")
    check(envelope["body"]["request_key"].endswith(EFFECT_ID), "not_sent request key")
    terminal = connection.append_payloads[1]
    check(terminal["event_kind"] == "harness.settled", "not_sent terminal kind")
    check(terminal["payload"]["outcome"] == "not_sent", "not_sent terminal outcome")
    check(terminal["payload"]["reason_code"] == hd.NOT_SENT_REASON_CODE,
          "not_sent terminal reason")
    check("receipt_digest" not in terminal["payload"],
          "not_sent has no outcome digest to bind")
    check(not any("outcome_digest" in sql for sql, _ in connection.statements),
          "not_sent never reads a NULL outcome digest")
    check(connection.commits == 1, "not_sent commits once")

    connection = StubConnection()
    invoker = StubInvoker(response=encode_error("unknown", "outcome_unknown"))
    transaction = make_transaction(connection, invoker)
    attempt = transaction.execute(make_execution())
    check(attempt.result.disposition == "send_uncertain", "unknown disposition")
    check(attempt.outcome == "unknown", "unknown outcome")
    envelope = connection.advance_envelopes[0]
    check(envelope["class"] == "unknown", "unknown settlement class")
    terminal = connection.append_payloads[1]
    check(terminal["event_kind"] == "harness.unknown", "unknown terminal kind")
    check(terminal["payload"]["reason_code"] == hd.UNKNOWN_REASON_CODE,
          "unknown terminal reason")
    check(terminal["payload"]["debt_kind"] == "execution", "unknown debt kind")
    check(terminal["payload"]["debt_id"] != terminal["payload"]["harness_attempt_id"],
          "unknown debt id is distinct")
    check("receipt_digest" not in terminal["payload"],
          "unknown terminal carries no receipt digest")
    check(connection.commits == 1, "unknown commits once")

    connection = StubConnection()
    invoker = StubInvoker(error=hg.G5NativeRefusal(reason_code="executor_unwired"))
    transaction = make_transaction(connection, invoker)
    attempt = transaction.execute(make_execution())
    check(attempt.result.disposition == "responded_error", "native refusal disposition")
    check(attempt.result.error == {"code": "executor_unwired"}, "native refusal code")
    terminal = connection.append_payloads[1]
    check(terminal["payload"]["outcome"] == "failed", "native refusal settled failed")
    check(terminal["payload"]["reason_code"] == "executor_unwired",
          "native refusal reason")
    check(connection.commits == 1, "native refusal commits once")


def test_t2_episode_cas() -> None:
    state = {"revision": 3, "bytes": b'{"step":2}'}
    calls: list[dict[str, Any]] = []

    def cas(request: Mapping[str, Any]) -> dict[str, Any]:
        calls.append(dict(request))
        return {"disposition": "ok", "revision": 4, "state_digest": STATE_DIGEST}

    connection = StubConnection()
    invoker = StubInvoker(response=encode_ok(state=state))
    transaction = make_transaction(
        connection, invoker, episode_cas=cas, snapshot_binding_digest=BINDING_DIGEST,
    )
    attempt = transaction.execute(make_execution())
    check(attempt.result.disposition == "responded_ok", "CAS success disposition")
    check(len(calls) == 1, "CAS called once")
    request = calls[0]
    check(request["operation"] == "compare_and_set", "CAS operation")
    check(request["expected_revision"] == 3, "CAS expected revision from response state")
    check(request["episode_id"] == EPISODE_ID and request["fiber_id"] == FIBER_ID,
          "CAS episode identity")
    check(request["episode_epoch"] == 1, "CAS episode epoch")
    terminal = connection.append_payloads[1]
    check(terminal["payload"]["state_revision_after"] == 4, "terminal state revision after")
    check(terminal["payload"]["state_digest_after"] == STATE_DIGEST,
          "terminal state digest after")
    check(connection.commits == 1, "CAS success commits once")

    # Missing CAS writer for a response state -> rollback before settlement.
    connection = StubConnection()
    invoker = StubInvoker(response=encode_ok(state=state))
    transaction = make_transaction(connection, invoker)
    attempt = transaction.execute(make_execution())
    check(attempt.result.residual_debt["reason"] == hd.CAS_UNAVAILABLE,
          "missing CAS writer reason")
    check(len(invoker.calls) == 1, "missing CAS writer executed once")
    check(connection.advance_envelopes == [], "missing CAS writer does not settle")
    check(connection.commits == 0 and connection.rollbacks == 1,
          "missing CAS writer rolls back")

    # CAS conflict -> rollback.
    def conflict(request: Mapping[str, Any]) -> dict[str, Any]:
        return {"disposition": "conflict", "reason": "revision_conflict"}

    connection = StubConnection()
    invoker = StubInvoker(response=encode_ok(state=state))
    transaction = make_transaction(
        connection, invoker, episode_cas=conflict,
        snapshot_binding_digest=BINDING_DIGEST,
    )
    attempt = transaction.execute(make_execution())
    check(attempt.result.residual_debt["reason"] == hd.CAS_CONFLICT,
          "CAS conflict reason")
    check(connection.advance_envelopes == [], "CAS conflict does not settle")
    check(connection.commits == 0 and connection.rollbacks == 1,
          "CAS conflict rolls back")


# ---------------------------------------------------------------------------
# Gateway integration: fail closed and decision switch
# ---------------------------------------------------------------------------


def test_gateway_fail_closed_zero_invoker() -> None:
    invoker = StubInvoker()
    # No admission: withheld with zero invoker.
    gateway, config = make_gateway(None, None, invoker)
    check(config.admission is None and config.execution is None, "config without ports")
    result = gateway.send(start(gateway), make_dispatch())
    check(result.disposition == "send_uncertain", "no admission uncertain")
    check(result.residual_debt == {"reason": hg.ADMISSION_UNAVAILABLE},
          "no admission reason")
    check(result.settlement == "withheld", "no admission withheld")
    check(len(invoker.calls) == 0, "no admission zero invoker")

    # No execution: withheld with zero invoker.
    invoker = StubInvoker()
    gateway, _ = make_gateway(FakeAdmission(), None, invoker)
    result = gateway.send(start(gateway), make_dispatch())
    check(result.residual_debt == {"reason": hg.DISPATCH_UNAVAILABLE},
          "no execution reason")
    check(result.settlement == "withheld", "no execution withheld")
    check(len(invoker.calls) == 0, "no execution zero invoker")

    # No prepared builder: withheld with zero invoker.
    invoker = StubInvoker()
    gateway, _ = make_gateway(
        FakeAdmission(), hg.SingleShotExecution(invoker), invoker,
        recorder=lambda record: None,
    )
    result = gateway.send(start(gateway), make_dispatch())
    check(result.residual_debt == {"reason": hg.RECORDER_UNAVAILABLE},
          "no prepared builder reason")
    check(result.settlement == "withheld", "no prepared builder withheld")
    check(len(invoker.calls) == 0, "no prepared builder zero invoker")

    # Missing episode_epoch refuses before admission and never synthesizes one.
    invoker = StubInvoker()
    admission = FakeAdmission()
    gateway, _ = make_gateway(
        admission, hg.SingleShotExecution(invoker), invoker,
    )
    result = gateway.send(
        start(gateway), make_dispatch_with_context(make_claim(episode_epoch=None)),
    )
    check(result.residual_debt["reason"] == "missing_episode_epoch",
          "missing episode_epoch reason")
    check(result.settlement == "withheld", "missing episode_epoch withheld")
    check(len(invoker.calls) == 0 and len(admission.calls) == 0,
          "missing episode_epoch never admits or executes")


def make_dispatch_with_context(context: Mapping[str, Any]) -> GatewayDispatch:
    return GatewayDispatch(
        effect_id=EFFECT_ID,
        run_id=RUN_ID,
        kind="tool_call",
        input={"key": "tool.echo", "op": "echo", "input": b"payload"},
        context=dict(context),
    )


def test_gateway_decision_switch() -> None:
    connection = StubConnection()
    invoker = StubInvoker()
    transaction = make_transaction(connection, invoker)
    admission = FakeAdmission(decisions=("fresh", "pending"))
    gateway, _ = make_gateway(admission, transaction, invoker)
    owner = start(gateway)
    dispatch = make_dispatch()
    first = gateway.send(owner, dispatch)
    check(first.disposition == "responded_ok", "fresh decision executes")
    check(first.settlement == "withheld", "T2 fresh result is withheld")
    check(connection.commits == 1, "fresh decision commits the T2 transaction")
    check(len(invoker.calls) == 1, "fresh decision executes once")
    check(admission.calls[0]["claim_owner"] == "worker-1",
          "claim token owner passed to admission")
    second = gateway.send(owner, dispatch)
    check(second.disposition == "send_uncertain", "pending decision uncertain")
    check(second.residual_debt == {"reason": hg.ATTEMPT_PENDING},
          "pending decision reason")
    check(second.settlement == "withheld", "pending decision withheld")
    check(connection.commits == 1, "pending decision adds no commit")
    check(len(invoker.calls) == 1, "pending decision adds no execute")

    for decision, expected in (
        ("unknown", hg.ATTEMPT_UNKNOWN),
        ("conflict", hg.ATTEMPT_CONFLICT),
        ("stale", hg.STALE_CLAIM),
        ("integrity_error", hg.INTEGRITY_ERROR),
    ):
        invoker = StubInvoker()
        admission = FakeAdmission(decisions=(decision,))
        gateway, _ = make_gateway(
            admission, hg.SingleShotExecution(invoker), invoker,
        )
        result = gateway.send(start(gateway), make_dispatch())
        check(result.disposition == "send_uncertain", f"{decision} uncertain")
        check(result.residual_debt == {"reason": expected}, f"{decision} reason")
        check(result.settlement == "withheld", f"{decision} withheld")
        check(len(invoker.calls) == 0, f"{decision} zero invoker")

    for reason in ("invalid_request", "invalid_input", "operation_not_allowed"):
        invoker = StubInvoker()
        admission = FakeAdmission(decisions=("refused",), reason=reason)
        gateway, _ = make_gateway(
            admission, hg.SingleShotExecution(invoker), invoker,
        )
        result = gateway.send(start(gateway), make_dispatch())
        check(result.disposition == "responded_error", f"refused {reason} error")
        check(result.error == {"code": reason}, f"refused {reason} code")
        check(result.settlement == "withheld", f"refused {reason} withheld")
        check(len(invoker.calls) == 0, f"refused {reason} zero invoker")

    invoker = StubInvoker()
    admission = FakeAdmission(decisions=("refused",), reason="effect_terminal")
    gateway, _ = make_gateway(admission, hg.SingleShotExecution(invoker), invoker)
    result = gateway.send(start(gateway), make_dispatch())
    check(result.disposition == "send_uncertain", "refused effect_terminal uncertain")
    check(result.residual_debt == {"reason": "effect_terminal"},
          "refused effect_terminal reason")
    check(result.settlement == "withheld", "refused effect_terminal withheld")

    # Admission exception -> withheld admission_error.
    invoker = StubInvoker()
    admission = FakeAdmission(error=RuntimeError("admission boom"))
    gateway, _ = make_gateway(admission, hg.SingleShotExecution(invoker), invoker)
    result = gateway.send(start(gateway), make_dispatch())
    check(result.residual_debt["reason"] == hg.ADMISSION_ERROR,
          "admission exception reason")
    check(result.settlement == "withheld", "admission exception withheld")
    check(len(invoker.calls) == 0, "admission exception zero invoker")


def test_gateway_replay_paths() -> None:
    committed = ha.CommittedOutcome(
        effect_status="succeeded",
        attempt=2,
        fence=1,
        terminal_outcome="succeeded",
        value={"status": "ok", "output": {"value": 1}},
        error_code=None,
        output_digest=OUTCOME_DIGEST,
        receipt_digest=OUTCOME_DIGEST,
        outcome_digest=OUTCOME_DIGEST,
        outcome={"v": 1},
        reason_code=None,
        step_execution_id=STEP_ID,
    )
    invoker = StubInvoker()
    admission = FakeAdmission(
        decisions=("replay",), terminal={"outcome": "succeeded"}, outcome=committed,
    )
    gateway, _ = make_gateway(admission, hg.SingleShotExecution(invoker), invoker)
    result = gateway.send(start(gateway), make_dispatch())
    check(result.disposition == "responded_ok", "replay success disposition")
    check(result.replayed is True, "replay is marked")
    check(result.settlement == "withheld", "replay is withheld")
    check(result.value == {"status": "ok", "output": {"value": 1}},
          "replay value from committed outcome")
    check(len(invoker.calls) == 0, "replay zero invoker")

    failed = replace(committed, effect_status="failed", value=None,
                     error_code="handler_failed", output_digest=None)
    invoker = StubInvoker()
    admission = FakeAdmission(
        decisions=("replay",), terminal={"outcome": "failed"}, outcome=failed,
    )
    gateway, _ = make_gateway(admission, hg.SingleShotExecution(invoker), invoker)
    result = gateway.send(start(gateway), make_dispatch())
    check(result.disposition == "responded_error", "replay failed disposition")
    check(result.error == {"code": "handler_failed"}, "replay failed code")
    check(result.replayed is True and result.settlement == "withheld",
          "replay failed flags")
    check(len(invoker.calls) == 0, "replay failed zero invoker")

    not_sent = replace(committed, effect_status="not_sent", value=None)
    invoker = StubInvoker()
    admission = FakeAdmission(
        decisions=("replay",), terminal={"outcome": "not_sent"}, outcome=not_sent,
    )
    gateway, _ = make_gateway(admission, hg.SingleShotExecution(invoker), invoker)
    result = gateway.send(start(gateway), make_dispatch())
    check(result.disposition == "known_not_sent", "replay not_sent disposition")
    check(result.replayed is True and result.settlement == "withheld",
          "replay not_sent flags")
    check(len(invoker.calls) == 0, "replay not_sent zero invoker")

    # Unprovable binding -> replay_unavailable, no synthesis.
    invoker = StubInvoker()
    admission = FakeAdmission(
        decisions=("replay",), terminal=None, outcome=None,
        rejection_detail="output_digest_mismatch",
    )
    gateway, _ = make_gateway(admission, hg.SingleShotExecution(invoker), invoker)
    result = gateway.send(start(gateway), make_dispatch())
    check(result.residual_debt["reason"] == hg.REPLAY_UNAVAILABLE,
          "replay unavailable reason")
    check(result.settlement == "withheld", "replay unavailable withheld")
    check(result.value is None and result.error is None, "replay unavailable no synthesis")
    check(len(invoker.calls) == 0, "replay unavailable zero invoker")

    # Reader unavailable -> replay_unavailable.
    class NoReader:
        def admit(self, *args: Any, **kwargs: Any) -> Any:
            return ha.AdmissionResult(
                decision=ha.AttemptDecision.replay, reason=None,
                attempt_id=ATTEMPT_ID, disposition="replay",
            )

    invoker = StubInvoker()
    gateway, _ = make_gateway(NoReader(), hg.SingleShotExecution(invoker), invoker)
    result = gateway.send(start(gateway), make_dispatch())
    check(result.residual_debt["reason"] == hg.REPLAY_UNAVAILABLE,
          "missing committed reader reason")
    check(result.settlement == "withheld", "missing committed reader withheld")


def test_shared_response_mapping() -> None:
    invoker = StubInvoker()
    single = hg.SingleShotExecution(invoker)
    attempt_single = single.execute(make_execution())
    connection = StubConnection()
    transaction = make_transaction(connection, invoker)
    attempt_t2 = transaction.execute(make_execution())
    check(attempt_single.result.disposition == attempt_t2.result.disposition,
          "shared mapping disposition")
    check(attempt_single.result.value == attempt_t2.result.value, "shared mapping value")
    check(attempt_single.outcome == attempt_t2.outcome, "shared mapping outcome")
    check(attempt_single.event_kinds == attempt_t2.event_kinds,
          "shared mapping event kinds")
    check(attempt_single.result.settlement == "eligible",
          "single-shot result is settle-eligible")
    check(attempt_t2.result.settlement == "withheld",
          "T2 result is withheld because it settled in-transaction")


def test_worker_withheld_guard() -> None:
    step = DriverStep(
        effect_id=EFFECT_ID,
        token={"attempt": 2, "fence": 1, "owner": "worker-1"},
        kind="tool_call",
        input={"key": "tool.echo"},
        context={},
    )
    for disposition in ("responded_ok", "responded_error", "send_uncertain", "known_not_sent"):
        withheld = ExecutionResult(
            disposition,
            value={"status": "ok"},
            settlement="withheld",
        )
        expect_raises(ValueError, lambda r=withheld: settlement_envelope(step, r),
                      f"worker rejects withheld {disposition}")
    eligible = ExecutionResult(
        "responded_ok", value={"status": "ok", "output": {}, "usage": None},
    )
    check(settlement_envelope(step, eligible)["class"] == "success",
          "eligible success still settles")
    check(ExecutionResult("responded_ok").settlement == "eligible",
          "settlement defaults to eligible")
    check(ExecutionResult("responded_ok").replayed is False, "replayed defaults to False")
    expect_raises(ValueError,
                  lambda: ExecutionResult("responded_ok", settlement="maybe"),
                  "settlement is a closed set")
    expect_raises(ValueError,
                  lambda: ExecutionResult("responded_ok", replayed="no"),
                  "replayed is a boolean")


def test_composition_wiring() -> None:
    connection = StubConnection()
    invoker = StubInvoker()
    recorder = make_recorder()
    composition = hd.compose_harness_dispatch(
        connection=connection,
        recorder=recorder,
        output_decoder=lambda key, data: json.loads(data.decode("utf-8")),
        budget=budget(),
        admission_id=ADMISSION_ID,
        build_id=BUILD_ID,
        logical_artifact_id=ARTIFACT_ID,
        invoker=invoker,
    )
    check(isinstance(composition.gateway, hg.HarnessGateway), "composition builds a gateway")
    check(composition.config.attempt_recorder is recorder, "composition uses the recorder")
    check(composition.config.admission is composition.authority,
          "composition admission is the authority")
    check(composition.config.execution is composition.authority,
          "composition execution is the authority")
    check(composition.authority.owns_attempt_events is True,
          "authority owns attempt events")
    check(isinstance(composition.authority.admission, ha.SqlAttemptAdmission),
          "default admission is SqlAttemptAdmission")
    result = composition.gateway.send(
        start(composition.gateway), make_dispatch(),
    )
    check(result.residual_debt is not None, "stub-backed default admission fails closed")
    check(result.settlement == "withheld", "stub-backed default admission is withheld")
    check(connection.commits == 0, "stub-backed admission never commits T2")
    expect_raises(ValueError,
                  lambda: hd.compose_harness_dispatch(
                      connection=connection, recorder=object(),
                      output_decoder=json.loads,
                      budget=budget(), admission_id=ADMISSION_ID,
                      build_id=BUILD_ID, logical_artifact_id=ARTIFACT_ID,
                  ),
                  "composition requires a real recorder")
    expect_raises(ValueError,
                  lambda: hd.G5DispatchTransaction(
                      connection, recorder=make_recorder(),
                      output_decoder=json.loads, output_budget=0,
                  ),
                  "T2 requires a positive output budget")


def main() -> int:
    test_t2_single_commit_success()
    test_t2_failure_rolls_back()
    test_t2_known_not_sent_and_unknown()
    test_t2_episode_cas()
    test_gateway_fail_closed_zero_invoker()
    test_gateway_decision_switch()
    test_gateway_replay_paths()
    test_shared_response_mapping()
    test_worker_withheld_guard()
    test_composition_wiring()
    if CASES < 200:
        raise AssertionError(f"expected at least 200 cases, got {CASES}")
    print(f"PASS: {CASES} cases")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
