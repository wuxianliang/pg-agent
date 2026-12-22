"""GC-08 settlement projection from committed V25 facts into Cordis.

This module is a projection writer, not an executor.  It performs no external
IO, never redispatches work, and never writes authority tables directly.  All
terminal mutations go through ``v29_cordis.advance`` or the additive versioned
``v29_cordis.advance_v2`` writer.  A missing/mismatched V25 receipt chain fails
closed as ``not_run``/``refused`` rather than fabricating success.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Any, Mapping

from v29.contracts.envelope import canonical_json_bytes, parse_canonical_json

PROJECTION_REQUEST_PREFIX = "cordis/settlement-projection/v1/"
TERMINAL_EFFECT_STATUSES = frozenset({"succeeded", "failed", "unknown", "not_sent", "cancelled"})
ALIGNED_OBLIGATION_STATES = frozenset({"settled", "resolved_not_sent", "resolved"})
PROCESS_INPUT_DOMAIN = b"v25.input.v1\0"


def _process_input_digest(execution_id: str, attempt: int, tool: str, args: Any) -> str:
    frame = {
        "args": args,
        "operation": "invoke",
        "reservation": f"v25:{execution_id}:{int(attempt)}",
        "tool": tool,
        "v": 2,
    }
    return _hex_bytes(PROCESS_INPUT_DOMAIN + canonical_json_bytes(frame) + b"\n")


@dataclass(frozen=True)
class ProjectionResult:
    disposition: str
    reason: str
    effect_id: str
    execution_id: str | None = None
    receipt: Mapping[str, Any] | None = None


def _hex_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _canonical_digest(value: Any) -> str:
    return _hex_bytes(canonical_json_bytes(value))


def _json_bytes(value: Any) -> bytes | None:
    if isinstance(value, memoryview):
        return value.tobytes()
    if isinstance(value, bytes):
        return value
    if value is None:
        return None
    return bytes(value)


class SettlementProjectionWriter:
    """Project exactly one committed V25 settlement into one Cordis effect."""

    def __init__(self, driver: Any) -> None:
        self.driver = driver

    def request_key(self, effect_id: str) -> str:
        return PROJECTION_REQUEST_PREFIX + str(effect_id)

    def committed_settlement_exists(self, effect_id: str) -> bool:
        row = self._obligation_row(str(effect_id))
        if row is None:
            return False
        execution_id = str(row[0])
        with self.driver.observer.cursor() as cursor:
            cursor.execute(
                "SELECT 1 FROM v29_exec.settle_receipts WHERE execution_id=%s LIMIT 1",
                (execution_id,),
            )
            found = cursor.fetchone() is not None
        try:
            self.driver.observer.rollback()
        except Exception:
            pass
        return found

    def _obligation_row(self, effect_id: str) -> tuple[Any, ...] | None:
        with self.driver.observer.cursor() as cursor:
            cursor.execute(
                "SELECT external_execution_id, obligation_id::text, run_id::text, effect_id::text, "
                "       state, attribution_state "
                "FROM v29_exec.external_obligations WHERE effect_id=%s::uuid "
                "ORDER BY created_at LIMIT 2",
                (effect_id,),
            )
            rows = cursor.fetchall()
        try:
            self.driver.observer.rollback()
        except Exception:
            pass
        return rows[0] if len(rows) == 1 else None

    def _facts(self, effect_id: str) -> tuple[dict[str, Any] | None, str]:
        obligation = self._obligation_row(effect_id)
        if obligation is None:
            return None, "obligation_absent_or_ambiguous"
        execution_id, obligation_id, obligation_run_id, obligation_effect_id, obligation_state, attribution = obligation
        with self.driver.observer.cursor() as cursor:
            cursor.execute(
                "SELECT sr.execution_id, sr.attempt, sr.ticket_digest, sr.outcome, sr.outcome_digest, sr.fence, "
                "       sr.outcome_receipt_id, orc.outcome, orc.outcome_digest, orc.response_digest, orc.visible, "
                "       er.core_state, er.outcome, er.outcome_digest, er.ticket_digest, er.original_fence, "
                "       er.input_bytes_sha256, "
                "       eff.run_id::text, eff.kind, eff.status, eff.input_digest, eff.outcome_digest, eff.attempt, eff.fence, eff.claim_owner, eff.input "
                "FROM v29_exec.settle_receipts sr "
                "JOIN v29_exec.outcome_receipts orc ON orc.outcome_receipt_id=sr.outcome_receipt_id "
                "JOIN v29_exec.execution_records er ON er.execution_id=sr.execution_id AND er.attempt=sr.attempt "
                "JOIN v29_cordis.effects eff ON eff.effect_id=%s::uuid "
                "WHERE sr.execution_id=%s ORDER BY sr.attempt",
                (effect_id, execution_id),
            )
            rows = cursor.fetchall()
            tool_row = None
            if len(rows) == 1 and rows[0][3] in {"responded_ok", "responded_error"}:
                cursor.execute(
                    "SELECT normalized_value, exact_response_bytes, response_digest, settlement_state, effect_id::text "
                    "FROM v29_exec.tool_result_records WHERE external_execution_id=%s AND attempt=%s",
                    (execution_id, rows[0][1]),
                )
                tool_row = cursor.fetchone()
        try:
            self.driver.observer.rollback()
        except Exception:
            pass
        if len(rows) != 1:
            return None, "settle_receipt_absent_or_ambiguous"
        row = rows[0]
        facts = {
            "execution_id": str(row[0]), "attempt": int(row[1]), "ticket_digest": str(row[2]),
            "outcome": str(row[3]), "outcome_digest": str(row[4]), "fence": str(row[5]),
            "outcome_receipt": {"outcome": str(row[7]), "outcome_digest": str(row[8]),
                                "response_digest": row[9], "visible": bool(row[10])},
            "execution": {"core_state": str(row[11]), "outcome": row[12], "outcome_digest": row[13],
                          "ticket_digest": str(row[14]), "original_fence": str(row[15]),
                          "input_bytes_sha256": str(row[16])},
            "effect": {"run_id": str(row[17]), "kind": str(row[18]), "status": str(row[19]),
                       "input_digest": str(row[20]), "outcome_digest": row[21],
                       "attempt": int(row[22]), "fence": int(row[23]),
                       "claim_owner": row[24], "input": row[25]},
            "obligation": {"execution_id": str(execution_id), "obligation_id": str(obligation_id),
                           "run_id": str(obligation_run_id), "effect_id": str(obligation_effect_id),
                           "state": str(obligation_state), "attribution_state": str(attribution)},
            "tool_result": tool_row,
        }
        return facts, "ok"

    def _validate_facts(self, facts: Mapping[str, Any], run_id: str, effect_id: str,
                        token: Mapping[str, Any]) -> str | None:
        outcome = facts["outcome"]
        receipt = facts["outcome_receipt"]
        execution = facts["execution"]
        effect = facts["effect"]
        obligation = facts["obligation"]
        if obligation["effect_id"] != str(effect_id) or obligation["run_id"] != str(run_id):
            return "obligation_effect_identity_mismatch"
        if obligation["attribution_state"] not in {"adopted", "unattributed"} \
                or obligation["state"] not in ALIGNED_OBLIGATION_STATES:
            return "obligation_not_settled"
        if outcome not in {"known_not_sent", "responded_ok", "responded_error", "send_uncertain"}:
            return "outcome_unknown_shape"
        if not receipt["visible"] or receipt["outcome"] != outcome or receipt["outcome_digest"] != facts["outcome_digest"]:
            return "outcome_receipt_mismatch"
        if execution["core_state"] != "SETTLED" or execution["outcome"] != outcome or execution["outcome_digest"] != facts["outcome_digest"]:
            return "execution_not_settled_or_mismatch"
        if execution["ticket_digest"] != facts["ticket_digest"] or execution["original_fence"] != facts["fence"]:
            return "execution_identity_mismatch"
        if effect["run_id"] != str(run_id) or effect["kind"] not in {"tool_call", "model_call"}:
            return "effect_identity_mismatch"
        input_aligned = effect["input_digest"] == execution["input_bytes_sha256"]
        if not input_aligned and effect["kind"] == "tool_call" \
                and isinstance(effect.get("input"), Mapping):
            effect_input = effect["input"]
            if isinstance(effect_input.get("key"), str) and isinstance(effect_input.get("args"), Mapping):
                input_aligned = _process_input_digest(
                    str(facts["execution_id"]), int(facts["attempt"]),
                    str(effect_input["key"]), dict(effect_input["args"]),
                ) == execution["input_bytes_sha256"]
        if not input_aligned:
            return "input_digest_mismatch"
        if effect["status"] == "claimed":
            if effect["attempt"] != token.get("attempt") or effect["fence"] != token.get("fence") or effect["claim_owner"] != token.get("owner"):
                return "claim_token_mismatch"
        elif effect["status"] not in TERMINAL_EFFECT_STATUSES:
            return "effect_not_claimed_or_terminal"
        return None

    def _replayed_receipt(self, effect_id: str, envelope: Mapping[str, Any]) -> ProjectionResult | None:
        key = str(envelope.get("body", {}).get("request_key", ""))
        if not key:
            return None
        request = canonical_json_bytes(dict(envelope))
        with self.driver.observer.cursor() as cursor:
            cursor.execute(
                "SELECT response_envelope FROM v29_cordis.requests "
                "WHERE request_key=%s AND effect_id=%s::uuid AND verb='settlement_not_sent' "
                "AND request_canonical_bytes=%s::bytea",
                (key, effect_id, request),
            )
            row = cursor.fetchone()
        try:
            self.driver.observer.rollback()
        except Exception:
            pass
        if row is None or not isinstance(row[0], Mapping):
            return None
        response = dict(row[0])
        response["disposition"] = "replay"
        return ProjectionResult("replay", "exact_receipt", str(effect_id), receipt=response)

    def _response_body(self, facts: Mapping[str, Any], effect_id: str) -> tuple[dict[str, Any] | None, str | None]:
        row = facts.get("tool_result")
        outcome = facts["outcome"]
        if row is None:
            return None, "tool_result_record_absent"
        normalized, exact_bytes, response_digest, settlement_state, record_effect = row
        if str(record_effect) != effect_id or settlement_state != "settled":
            return None, "tool_result_identity_or_state_mismatch"
        payload = None
        digest = None
        if normalized is not None:
            payload = normalized
            digest = _canonical_digest(payload)
        else:
            raw = _json_bytes(exact_bytes)
            if raw is None:
                return None, "tool_result_bytes_absent"
            try:
                payload = parse_canonical_json(raw)
            except Exception:
                return None, "tool_result_bytes_noncanonical"
            digest = _hex_bytes(raw)
        if digest != response_digest or digest != facts["outcome_receipt"].get("response_digest"):
            return None, "tool_result_digest_mismatch"
        if not isinstance(payload, Mapping) or payload.get("kind") != facts["effect"]["kind"]:
            return None, "tool_result_shape_mismatch"
        body = dict(payload)
        if outcome == "responded_ok":
            if set(body) != {"kind", "result"} or not isinstance(body.get("result"), Mapping):
                return None, "success_shape_not_exact"
            return {"v": 1, "class": "success", "body": body}, None
        if outcome == "responded_error":
            if facts["effect"]["kind"] == "model_call":
                if set(body) != {"kind", "error"} or not isinstance(body.get("error"), Mapping):
                    return None, "failure_shape_not_exact"
            elif set(body) != {"kind", "result"} or not isinstance(body.get("result"), Mapping) or body["result"].get("status") != "error":
                return None, "failure_shape_not_exact"
            return {"v": 1, "class": "failure", "body": body}, None
        return None, "outcome_not_response"

    @staticmethod
    def _terminal_digest_matches(facts: Mapping[str, Any], envelope: Mapping[str, Any]) -> bool:
        expected = _canonical_digest(dict(envelope))
        return facts["effect"].get("outcome_digest") == expected

    def project_effect(self, run_id: str, effect_id: str, token: Mapping[str, Any]) -> ProjectionResult:
        run_id = str(run_id)
        effect_id = str(effect_id)
        facts, fact_status = self._facts(effect_id)
        if facts is None:
            return ProjectionResult("not_run", fact_status, effect_id)
        invalid = self._validate_facts(facts, run_id, effect_id, token)
        if invalid is not None:
            return ProjectionResult("refused", invalid, effect_id, str(facts["execution_id"]))

        outcome = facts["outcome"]
        if outcome == "send_uncertain":
            envelope = {"v": 1, "class": "unknown", "claim": dict(token),
                        "body": {"kind": facts["effect"]["kind"]}}
            if facts["effect"]["status"] == "unknown":
                if not self._terminal_digest_matches(facts, envelope):
                    return ProjectionResult("refused", "terminal_outcome_digest_mismatch", effect_id, str(facts["execution_id"]))
                return ProjectionResult("replay", "terminal_unknown", effect_id, str(facts["execution_id"]))
            if facts["effect"]["status"] != "claimed":
                return ProjectionResult("refused", "effect_terminal_without_projection_receipt", effect_id, str(facts["execution_id"]))
            _raw, response, _request = self.driver.advance(effect_id, envelope)
        elif outcome == "known_not_sent":
            envelope = {"v": 2, "class": "not_sent", "claim": dict(token),
                        "body": {"kind": facts["effect"]["kind"], "request_key": self.request_key(effect_id)}}
            replay = self._replayed_receipt(effect_id, envelope)
            if replay is not None:
                return ProjectionResult("replay", replay.reason, effect_id, str(facts["execution_id"]), replay.receipt)
            if facts["effect"]["status"] != "claimed":
                return ProjectionResult("refused", "effect_terminal_without_projection_receipt", effect_id, str(facts["execution_id"]))
            _raw, response, _request = self.driver.advance_v2(effect_id, envelope)
        else:
            body_envelope, error = self._response_body(facts, effect_id)
            if error is not None:
                return ProjectionResult("not_run", error, effect_id, str(facts["execution_id"]))
            assert body_envelope is not None
            body_envelope["claim"] = dict(token)
            envelope = body_envelope
            if facts["effect"]["status"] in {"succeeded", "failed"}:
                if not self._terminal_digest_matches(facts, envelope):
                    return ProjectionResult("refused", "terminal_outcome_digest_mismatch", effect_id, str(facts["execution_id"]))
                return ProjectionResult("replay", "terminal_response", effect_id, str(facts["execution_id"]))
            if facts["effect"]["status"] != "claimed":
                return ProjectionResult("refused", "effect_terminal_without_projection_receipt", effect_id, str(facts["execution_id"]))
            _raw, response, _request = self.driver.advance(effect_id, envelope)

        disposition = response.get("disposition")
        if disposition in {"committed", "replay"}:
            return ProjectionResult(str(disposition), "writer_receipt", effect_id, str(facts["execution_id"]), response)
        return ProjectionResult("refused", f"writer_{disposition}", effect_id, str(facts["execution_id"]), response)


__all__ = ["ProjectionResult", "SettlementProjectionWriter", "PROJECTION_REQUEST_PREFIX"]
