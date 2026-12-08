"""Harness-side fake compensation send gate for W8.

This is not an executor in the production sense and never performs network,
provider, process, DuckDB, or external IO.  A send is only a monotonic local
counter transition.  The gate accepts only a proof object constructed by reading
a committed ``status='dispatched'`` row with ``outbound_digest`` through a
separate PostgreSQL connection after the dispatch transaction has committed.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from v26.w8.harness.executor import canonical_json, sha256_text
from v26.w8.harness.pq import LibpqConnection, parse_json_text, sql_literal

FAKE_EXECUTOR_API_VERSION = "w8-fake-executor-gate-v1"
_PROOF_TOKEN = object()


class FakeExecutorBoundaryError(RuntimeError):
    """Send was refused because committed DISPATCHED proof is absent/invalid."""


@dataclass(frozen=True)
class CommittedDispatchProof:
    intent_id: str
    fiber_id: str
    episode_id: str
    seq: int
    inverse_id: str
    execution_id: str
    attempt: int
    status: str
    outbound_digest: str
    spec_digest: str
    spec_json: dict[str, Any]
    observer_application_name: str
    observer_backend_pid: int
    control_application_name: str
    control_backend_pid: int
    independent_connection_check: dict[str, Any]
    proof_digest: str
    proof_token: object

    def public_dict(self) -> dict[str, Any]:
        return {
            "intent_id": self.intent_id,
            "fiber_id": self.fiber_id,
            "episode_id": self.episode_id,
            "seq": self.seq,
            "inverse_id": self.inverse_id,
            "execution_id": self.execution_id,
            "attempt": self.attempt,
            "status": self.status,
            "outbound_digest": self.outbound_digest,
            "spec_digest": self.spec_digest,
            "spec_json": self.spec_json,
            "observer_application_name": self.observer_application_name,
            "observer_backend_pid": self.observer_backend_pid,
            "control_application_name": self.control_application_name,
            "control_backend_pid": self.control_backend_pid,
            "independent_connection_check": self.independent_connection_check,
            "proof_digest": self.proof_digest,
            "evidence_origin": "runtime_committed_control_boundary",
        }


def read_committed_dispatch(
    observer_conn: LibpqConnection,
    intent_id: str,
    *,
    control_conn: LibpqConnection,
) -> CommittedDispatchProof:
    """Read committed dispatch authorization through an independent connection.

    ``control_conn`` is mandatory so the harness can prove that the observer is
    a different physical backend from the dispatch-control connection.  The
    proof fails closed unless both backend pids are known, positive, and
    distinct; this prevents a driver from treating its own uncommitted
    visibility as send authorization.
    """
    if observer_conn.closed:
        raise FakeExecutorBoundaryError("dispatch observer connection is closed")
    if control_conn.closed:
        raise FakeExecutorBoundaryError("dispatch control connection is closed")
    if observer_conn is control_conn:
        raise FakeExecutorBoundaryError("dispatch proof must use a connection separate from the control connection")
    observer_pid = observer_conn.backend_pid()
    control_pid = control_conn.backend_pid()
    if observer_pid <= 0 or control_pid <= 0:
        raise FakeExecutorBoundaryError(
            f"dispatch proof backend identity unavailable: observer_pid={observer_pid} control_pid={control_pid}"
        )
    if observer_pid == control_pid:
        raise FakeExecutorBoundaryError("dispatch proof observer and control connection share one backend")

    sql = (
        "SELECT intent_id,fiber_id,episode_id,seq,inverse_id,execution_id,attempt,status,"
        "outbound_digest,spec_digest,spec_json::text "
        "FROM w8spike.w8_compensation_intent WHERE intent_id=" + sql_literal(intent_id)
    )
    result = observer_conn.execute(sql)
    if not result.ok:
        raise FakeExecutorBoundaryError(
            "committed dispatch proof query failed: "
            f"status={result.status_name} sqlstate={result.sqlstate!r} error={' '.join(result.error_message.split())[:300]!r}"
        )
    rows = result.row_dicts()
    if len(rows) != 1:
        raise FakeExecutorBoundaryError(f"committed dispatch proof unavailable for {intent_id!r}: row_count={len(rows)}")
    row = rows[0]
    if row["status"] != "dispatched" or not row["outbound_digest"] or len(row["outbound_digest"]) != 64:
        raise FakeExecutorBoundaryError(
            "send refused before committed DISPATCHED with outbound_digest: "
            f"intent_id={intent_id!r} status={row['status']!r} outbound_digest_len={len(row['outbound_digest'] or '')}"
        )
    public = {
        "intent_id": row["intent_id"],
        "fiber_id": row["fiber_id"],
        "episode_id": row["episode_id"],
        "seq": int(row["seq"]),
        "inverse_id": row["inverse_id"],
        "execution_id": row["execution_id"],
        "attempt": int(row["attempt"]),
        "status": row["status"],
        "outbound_digest": row["outbound_digest"],
        "spec_digest": row["spec_digest"],
        "spec_json": parse_json_text(row["spec_json"]),
        "observer_application_name": observer_conn.application_name,
        "observer_backend_pid": observer_pid,
        "control_application_name": control_conn.application_name,
        "control_backend_pid": control_pid,
        "independent_connection_check": {
            "observer_is_control_object": False,
            "backend_pids_distinct": True,
            "observer_backend_pid": observer_pid,
            "control_backend_pid": control_pid,
        },
    }
    return CommittedDispatchProof(**public, proof_digest=sha256_text(canonical_json(public)), proof_token=_PROOF_TOKEN)


class FakeExecutorGate:
    """Monotonic harness-side send counter gated by committed dispatch proof."""

    def __init__(self, *, gate_id: str) -> None:
        if not gate_id:
            raise ValueError("gate_id must be nonempty")
        self.gate_id = gate_id
        self._send_counter = 0
        self.invocation_log: list[dict[str, Any]] = []

    @property
    def send_counter(self) -> int:
        return self._send_counter

    def snapshot(self) -> dict[str, Any]:
        return {
            "api_version": FAKE_EXECUTOR_API_VERSION,
            "gate_id": self.gate_id,
            "send_counter": self.send_counter,
            "invocation_count": len(self.invocation_log),
            "invocation_log": list(self.invocation_log),
            "evidence_origin": "runtime_produced_fake_executor_counter",
        }

    def send(self, proof: CommittedDispatchProof, *, crash_window: str | None = None) -> dict[str, Any]:
        if not isinstance(proof, CommittedDispatchProof) or proof.proof_token is not _PROOF_TOKEN:
            raise FakeExecutorBoundaryError("send requires a proof object constructed by read_committed_dispatch")
        if proof.status != "dispatched" or len(proof.outbound_digest) != 64:
            raise FakeExecutorBoundaryError("committed dispatch proof does not authorize send")
        self._send_counter += 1
        invocation = {
            "gate_id": self.gate_id,
            "send_index": self._send_counter,
            "intent_id": proof.intent_id,
            "inverse_id": proof.inverse_id,
            "execution_id": proof.execution_id,
            "attempt": proof.attempt,
            "seq": proof.seq,
            "outbound_digest": proof.outbound_digest,
            "proof_digest": proof.proof_digest,
            "crash_window": crash_window,
            "send_semantics": proof.spec_json.get("send_semantics"),
            "send_semantics_origin": "fixture_constructed_input",
            "counter_origin": "runtime_produced",
            "network_or_provider_io": False,
        }
        self.invocation_log.append(invocation)
        return dict(invocation)


def counter_delta(before: Mapping[str, Any], after: Mapping[str, Any]) -> dict[str, int]:
    return {
        "send_counter_delta": int(after.get("send_counter", 0)) - int(before.get("send_counter", 0)),
        "invocation_count_delta": int(after.get("invocation_count", 0)) - int(before.get("invocation_count", 0)),
    }


__all__ = [
    "CommittedDispatchProof",
    "FAKE_EXECUTOR_API_VERSION",
    "FakeExecutorBoundaryError",
    "FakeExecutorGate",
    "counter_delta",
    "read_committed_dispatch",
]
