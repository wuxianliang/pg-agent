"""Deterministic in-process fake executor for W5 CompensationSpan probes.

The executor is deliberately not a provider, network peer, process spawn, or
real conditional execution system.  It can be invoked only with a committed
``dispatched`` control-boundary proof read back from the scratch database after
the dispatch transaction has committed.  Its counters are harness-side evidence
and are never replaced by SQL transaction-local zero counters.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import sys
from typing import Any, Mapping

REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from v26.w5.lane_a.control import rows  # noqa: E402
from v26.w5.lane_a.pq_ctypes import sql_literal  # noqa: E402

RECEIPT_SCHEMA = "w5-fake-executor-receipt-v1"
RECEIPT_OUTCOMES = frozenset(
    {"conditional_success", "conditional_rejected", "explicit_failure", "unknown", "stale_fence_rejected"}
)
SCRIPT_BEHAVIORS = RECEIPT_OUTCOMES | frozenset({"drop_receipt"})
_PROOF_TOKEN = object()


class FakeExecutorBoundaryError(RuntimeError):
    pass


def _canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)


def evidence_digest(value: Any) -> str:
    return hashlib.sha256(_canonical_json(value).encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class CommittedDispatchProof:
    """Proof object constructed only by ``read_committed_dispatch``."""

    fiber_id: str
    episode_id: str
    inverse_seq: int
    execution_id: str
    attempt: int
    idempotency_key: str
    input_hash: str
    fencing_token: int
    compensation_status: str
    outbound_digest: str
    condition_digest: str
    external_condition_id: str
    evidence_ref: str
    proof_digest: str
    proof_token: object

    def public_dict(self) -> dict[str, Any]:
        return {
            "fiber_id": self.fiber_id,
            "episode_id": self.episode_id,
            "inverse_seq": self.inverse_seq,
            "execution_id": self.execution_id,
            "attempt": self.attempt,
            "idempotency_key": self.idempotency_key,
            "input_hash": self.input_hash,
            "fencing_token": self.fencing_token,
            "compensation_status": self.compensation_status,
            "outbound_digest": self.outbound_digest,
            "condition_digest": self.condition_digest,
            "external_condition_id": self.external_condition_id,
            "evidence_ref": self.evidence_ref,
            "proof_digest": self.proof_digest,
            "evidence_origin": "runtime_committed_control_boundary",
        }


def read_committed_dispatch(auditor_conn: Any, execution_id: str, attempt: int = 1) -> CommittedDispatchProof:
    """Read exactly one committed dispatched row; raise if no dispatch exists.

    This read is deliberately outside any control transaction.  A caller cannot
    use a PLANNED/CLAIMED row, a missing outbound digest, or an uncommitted
    in-transaction assumption as authorization for fake executor invocation.
    """
    found = rows(
        auditor_conn,
        "select fiber_id,episode_id,inverse_seq,execution_id,attempt,idempotency_key,input_hash,fencing_token,"
        "compensation_status,outbound_digest,condition_digest,external_condition_id,evidence_ref "
        "from w5spike.compensation_intent where execution_id="
        + sql_literal(execution_id)
        + " and attempt="
        + sql_literal(attempt),
        "committed dispatch proof",
    )
    if len(found) != 1:
        raise FakeExecutorBoundaryError(
            f"committed dispatch proof unavailable: expected one row for {execution_id}/{attempt}, got {len(found)}"
        )
    row = found[0]
    if row["compensation_status"] != "dispatched" or not row["outbound_digest"] or len(row["outbound_digest"]) != 64:
        raise FakeExecutorBoundaryError(
            "fake executor invocation refused before committed DISPATCHED row with outbound digest exists: "
            f"status={row['compensation_status']!r} outbound_digest_len={len(row['outbound_digest'] or '')}"
        )
    public = {
        "fiber_id": row["fiber_id"],
        "episode_id": row["episode_id"],
        "inverse_seq": int(row["inverse_seq"]),
        "execution_id": row["execution_id"],
        "attempt": int(row["attempt"]),
        "idempotency_key": row["idempotency_key"],
        "input_hash": row["input_hash"],
        "fencing_token": int(row["fencing_token"]),
        "compensation_status": row["compensation_status"],
        "outbound_digest": row["outbound_digest"],
        "condition_digest": row["condition_digest"],
        "external_condition_id": row["external_condition_id"],
        "evidence_ref": row["evidence_ref"],
    }
    return CommittedDispatchProof(**public, proof_digest=evidence_digest(public), proof_token=_PROOF_TOKEN)


class FakeExecutor:
    """Deterministic scripted in-process executor with explicit counters."""

    def __init__(self, *, script_id: str, scripted_outcome: str) -> None:
        if scripted_outcome not in SCRIPT_BEHAVIORS:
            raise ValueError(f"unsupported fake executor script behavior {scripted_outcome!r}")
        if not script_id:
            raise ValueError("script_id must be nonempty")
        self.script_id = script_id
        self.scripted_outcome = scripted_outcome
        self._send_counter = 0
        self._effect_log_position = 0
        self.invocation_log: list[dict[str, Any]] = []
        self.effect_log: list[dict[str, Any]] = []

    @property
    def send_counter(self) -> int:
        return self._send_counter

    @property
    def invocation_index(self) -> int:
        return self._send_counter

    @property
    def effect_log_position(self) -> int:
        return self._effect_log_position

    def snapshot(self) -> dict[str, Any]:
        return {
            "script_id": self.script_id,
            "scripted_outcome": self.scripted_outcome,
            "send_counter": self.send_counter,
            "invocation_index": self.invocation_index,
            "effect_log_position": self.effect_log_position,
            "effect_log": list(self.effect_log),
            "invocation_log": list(self.invocation_log),
            "evidence_origin": "fake_executor_spike",
        }

    def invoke(self, proof: CommittedDispatchProof, *, crash_window: str | None = None) -> dict[str, Any] | None:
        """Invoke the deterministic script and return a receipt unless dropped.

        ``drop_receipt`` models the deterministic post-dispatch/pre-receipt
        crash input: the invocation counter advances but no terminal receipt is
        returned to the control driver.  No process is killed and no network is
        used.
        """
        if not isinstance(proof, CommittedDispatchProof) or proof.proof_token is not _PROOF_TOKEN:
            raise FakeExecutorBoundaryError("fake executor invocation requires a proof built by read_committed_dispatch")
        if proof.compensation_status != "dispatched" or len(proof.outbound_digest) != 64:
            raise FakeExecutorBoundaryError("committed dispatch proof does not contain a dispatched row/outbound digest")

        self._send_counter += 1
        invocation_index = self._send_counter
        invocation_record = {
            "invocation_index": invocation_index,
            "script_id": self.script_id,
            "scripted_outcome": self.scripted_outcome,
            "execution_id": proof.execution_id,
            "attempt": proof.attempt,
            "outbound_digest": proof.outbound_digest,
            "crash_window": crash_window,
            "evidence_origin": "fake_executor_spike",
        }
        self.invocation_log.append(invocation_record)

        effect_created = self.scripted_outcome == "conditional_success"
        if effect_created:
            self._effect_log_position += 1
            self.effect_log.append(
                {
                    "position": self._effect_log_position,
                    "kind": "fake_conditional_compensation_effect",
                    "invocation_index": invocation_index,
                    "execution_id": proof.execution_id,
                    "attempt": proof.attempt,
                    "evidence_origin": "fake_executor_spike",
                }
            )

        if self.scripted_outcome == "drop_receipt":
            return None

        receipt = {
            "schema": RECEIPT_SCHEMA,
            "receipt_id": f"fxreceipt-{proof.execution_id}-{proof.attempt}-{invocation_index}-{self.scripted_outcome}",
            "inverse_identity": {
                "fiber_id": proof.fiber_id,
                "episode_id": proof.episode_id,
                "seq": proof.inverse_seq,
            },
            "execution_identity": {
                "execution_id": proof.execution_id,
                "attempt": proof.attempt,
                "idempotency_key": proof.idempotency_key,
                "input_hash": proof.input_hash,
                "fencing_token": proof.fencing_token,
            },
            "condition_digest": proof.condition_digest,
            "external_condition_id": proof.external_condition_id,
            "scripted_outcome": self.scripted_outcome,
            "fake_invocation_index": invocation_index,
            "no_new_effect_log_position": self._effect_log_position,
            "evidence_origin": "fake_executor_spike",
            "script_id": self.script_id,
            "crash_window": crash_window,
            "outbound_digest": proof.outbound_digest,
        }
        return receipt


def counter_delta(before: Mapping[str, Any], after: Mapping[str, Any]) -> dict[str, int]:
    return {
        "send_counter_delta": int(after.get("send_counter", 0)) - int(before.get("send_counter", 0)),
        "invocation_index_delta": int(after.get("invocation_index", 0)) - int(before.get("invocation_index", 0)),
        "effect_log_delta": int(after.get("effect_log_position", 0)) - int(before.get("effect_log_position", 0)),
    }
