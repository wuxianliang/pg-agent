"""Shared M3 quiescence proof ingestion and release evaluation.

The evaluator never treats terminal snapshots, cancel acknowledgements, elapsed
leases, or fixture-source rows as production proof.  Only the in-process trusted
ingestion capability can append proof records; fixture recognition is enabled
only by scratch test support mutating the executor's private authority slot.
"""
from __future__ import annotations

import hashlib
from datetime import timezone
from typing import Any

from v28.contracts import (
    INTERNAL_PRINCIPAL, DebtFacts, DispatchProof, ProofOutcome, ProofSource,
    QuiescencePayload, TrustedDebtRecord, canonical_json_bytes, decode_canonical_json,
    debt_proof_digest, debt_proof_preimage, sha256_bytes, thaw_json,
)
from v28.control.ownership import DomainViolation


def _time(value) -> str:
    if hasattr(value, "astimezone") and getattr(value, "tzinfo", None) is not None:
        value = value.astimezone(timezone.utc)
    return value.strftime("%Y-%m-%dT%H:%M:%S.%fZ") if hasattr(value, "strftime") else str(value)


def _hex(value) -> str:
    return bytes(value).hex() if isinstance(value, (bytes, bytearray, memoryview)) else str(value)


def decode_debt_record(canonical_bytes: bytes) -> TrustedDebtRecord:
    try:
        wrapper = thaw_json(decode_canonical_json(canonical_bytes))
        if wrapper.get("v") != 1 or wrapper.get("kind") != "v28.debt_proof":
            raise ValueError("debt proof wrapper")
        record = TrustedDebtRecord.from_mapping(wrapper["record"])
    except (TypeError, ValueError, KeyError) as exc:
        raise DomainViolation("evidence_stale", "stale", True) from exc
    if debt_proof_preimage(record) != bytes(canonical_bytes):
        raise DomainViolation("evidence_stale", "stale", True)
    return record


def _insert_record(r, record: TrustedDebtRecord):
    preimage = debt_proof_preimage(record)
    digest_hex = sha256_bytes(preimage)
    digest = bytes.fromhex(digest_hex)
    old = r.debt_proof(digest)
    if old is not None:
        old_record = decode_debt_record(bytes(old["canonical_bytes"]))
        if (bytes(old["canonical_bytes"]) != preimage or old_record != record
                or str(old["dispatch_id"]) != record.dispatch_id
                or str(old["execution_receipt_id"]) != record.execution_receipt_id
                or str(old["source"]) != record.source.value):
            raise DomainViolation("settlement_conflict", "conflict")
        return {"proof_digest": digest_hex, "observed_at": record.observed_at}
    if not r.insert_debt_proof(digest, record.dispatch_id, record.execution_receipt_id,
                               record.producer_principal, record.producer_agent,
                               record.source.value, preimage):
        raise DomainViolation("settlement_conflict", "conflict")
    return {"proof_digest": digest_hex, "observed_at": record.observed_at}


def _receipt_for_record(r, record: TrustedDebtRecord):
    row = r.dispatch(record.dispatch_id)
    if row is None or str(row["card_id"]) != record.card_id:
        raise DomainViolation("not_found_or_denied")
    if str(row["claim_id"]) != record.claim_id or int(row["claim_epoch"]) != record.claim_epoch:
        raise DomainViolation("stale_epoch", "stale", True)
    if int(row["owner_fence"]) != record.owner_fence:
        raise DomainViolation("stale_owner_fence", "stale", True)
    receipt = r.execution_receipt(record.dispatch_id)
    if receipt is None or str(receipt["receipt_id"]) != record.execution_receipt_id:
        raise DomainViolation("evidence_stale", "stale", True)
    expected_outcome = ("known_not_sent" if record.outcome is ProofOutcome.KNOWN_NOT_SENT
                        else str(receipt["disposition"]))
    if str(receipt["disposition"]) != expected_outcome:
        raise DomainViolation("evidence_stale", "stale", True)
    if str(receipt["session_id"]) != record.session_id:
        raise DomainViolation("evidence_stale", "stale", True)
    if (None if receipt["run_id"] is None else str(receipt["run_id"])) != record.run_id:
        raise DomainViolation("evidence_stale", "stale", True)
    if (None if receipt["binding_generation"] is None else int(receipt["binding_generation"])) != record.binding_generation:
        raise DomainViolation("evidence_stale", "stale", True)
    if _hex(receipt["outcome_digest"]) != record.terminal_digest:
        raise DomainViolation("evidence_stale", "stale", True)
    if record.debt.pending_work or record.debt.recovery_has_more or record.debt.open_effect_ids or record.debt.residual_debt_ids:
        raise DomainViolation("quiescence_required")
    return row, receipt


def derive_pg_no_send(r, q) -> TrustedDebtRecord:
    card = r.card(q.card_id)
    if card is None or int(card["revision"]) != q.expected_card_revision:
        raise DomainViolation("stale_revision", "stale", True)
    claim = r.current_claim(q.card_id)
    # Released no-send claims are not current; settlement/proof may occur before release.
    if claim is None or str(claim["claim_id"]) != q.claim_id or int(claim["claim_epoch"]) != q.expected_claim_epoch:
        raise DomainViolation("stale_epoch", "stale", True)
    row = r.dispatch(q.dispatch_id)
    if row is None or str(row["card_id"]) != q.card_id:
        raise DomainViolation("not_found_or_denied")
    if int(row["owner_fence"]) != q.expected_dispatch_owner_fence:
        raise DomainViolation("stale_owner_fence", "stale", True)
    transfer_id = q.transfer_id
    if transfer_id is not None:
        transfer = r.transfer(transfer_id)
        if transfer is None or str(transfer["card_id"]) != q.card_id:
            raise DomainViolation("evidence_stale", "stale", True)
    receipt = r.execution_receipt(q.dispatch_id)
    reservation = r.reservation_for_dispatch(q.dispatch_id)
    unresolved = r.unresolved_attempt(q.dispatch_id)
    if (row["state"] != "cancelled" or row["run_id"] is not None or row["binding_generation"] is not None
            or receipt is None or receipt["disposition"] != "known_not_sent"
            or receipt["run_id"] is not None or receipt["binding_generation"] is not None
            or reservation is None or reservation["state"] != "released" or unresolved is not None):
        raise DomainViolation("quiescence_required")
    record = TrustedDebtRecord(
        1, ProofSource.V28_PG_NO_SEND, q.card_id, q.expected_card_revision,
        q.claim_id, q.expected_claim_epoch, transfer_id, q.dispatch_id,
        q.expected_dispatch_owner_fence, str(row["session_id"]), ProofOutcome.KNOWN_NOT_SENT,
        None, None, str(receipt["receipt_id"]), _hex(receipt["outcome_digest"]),
        "complete", DebtFacts(False, False, (), ()), INTERNAL_PRINCIPAL,
        "v28-service", r.database_time())
    _receipt_for_record(r, record)
    return record


def record_debt_proof(verb, request, r, authority=None):
    q = request.input
    if q.kind == "pg_no_send":
        record = derive_pg_no_send(r, q)
    else:
        record = q.record
        if authority is None or not authority.permits(record):
            raise DomainViolation("permission_denied")
        card = r.card(record.card_id)
        if card is None or int(card["revision"]) != record.card_revision:
            raise DomainViolation("stale_revision", "stale", True)
        transfer = None
        if record.transfer_id is not None:
            transfer = r.transfer(record.transfer_id)
            if transfer is None or str(transfer["card_id"]) != record.card_id:
                raise DomainViolation("evidence_stale", "stale", True)
        _dispatch_row, receipt = _receipt_for_record(r, record)
        claim = r.claim(record.claim_id)
        if claim is None or int(claim["claim_epoch"]) != record.claim_epoch:
            raise DomainViolation("stale_epoch", "stale", True)
        if (record.observed_at < _time(claim["created_at"])
                or (transfer is not None and record.observed_at < _time(transfer["created_at"]))
                or record.observed_at < _time(receipt["created_at"])
                or record.observed_at > r.database_time()):
            raise DomainViolation("evidence_stale", "stale", True)
    return _insert_record(r, record), [
        ("dispatch", record.dispatch_id, "debt_proof_record", {
            "proof_digest": debt_proof_digest(record), "source": record.source.value,
            "observed_at": record.observed_at,
        })
    ]


def source_allowed(source: str, authority=None) -> bool:
    if source == ProofSource.V28_PG_NO_SEND.value:
        return True
    return authority is not None and authority.source_allowed(source)


def _validate_dispatch_proof(r, proof: DispatchProof, card_revision: int,
                             transfer_id: str | None, authority=None):
    row = r.dispatch(proof.dispatch_id)
    if row is None:
        raise DomainViolation("evidence_stale", "stale", True)
    receipt = r.execution_receipt(proof.dispatch_id)
    if receipt is None or str(receipt["receipt_id"]) != proof.execution_receipt_id:
        raise DomainViolation("evidence_stale", "stale", True)
    if str(row["session_id"]) != proof.session_id or str(receipt["session_id"]) != proof.session_id:
        raise DomainViolation("evidence_stale", "stale", True)
    if _hex(receipt["outcome_digest"]) != proof.terminal_digest:
        raise DomainViolation("evidence_stale", "stale", True)
    if (None if receipt["run_id"] is None else str(receipt["run_id"])) != proof.run_id:
        raise DomainViolation("evidence_stale", "stale", True)
    if (None if receipt["binding_generation"] is None else int(receipt["binding_generation"])) != proof.binding_generation:
        raise DomainViolation("evidence_stale", "stale", True)
    proof_row = r.debt_proof(bytes.fromhex(proof.debt.proof_digest))
    if proof_row is None:
        raise DomainViolation("quiescence_required")
    if not source_allowed(str(proof_row["source"]), authority):
        raise DomainViolation("quiescence_required")
    record = decode_debt_record(bytes(proof_row["canonical_bytes"]))
    if (record.dispatch_id != proof.dispatch_id or record.execution_receipt_id != proof.execution_receipt_id
            or record.session_id != proof.session_id or record.outcome != proof.outcome
            or record.run_id != proof.run_id or record.binding_generation != proof.binding_generation
            or record.terminal_digest != proof.terminal_digest
            or record.card_id != str(row["card_id"]) or record.claim_id != str(row["claim_id"])
            or record.claim_epoch != int(row["claim_epoch"]) or record.owner_fence != int(row["owner_fence"])
            or record.card_revision != card_revision or record.transfer_id != transfer_id
            or str(proof_row["source"]) != record.source.value
            or debt_proof_digest(record) != proof.debt.proof_digest):
        raise DomainViolation("evidence_stale", "stale", True)
    proof_debt = proof.debt.to_mapping() if hasattr(proof.debt, "to_mapping") else dict(proof.debt)
    if record.debt.to_mapping() != {k: proof_debt[k] for k in ("pending_work", "recovery_has_more", "open_effect_ids", "residual_debt_ids")}:
        raise DomainViolation("evidence_stale", "stale", True)
    return row, receipt, record


def validate_quiescence_payload(r, payload: QuiescencePayload, *, card, claim,
                               transfer_id: str | None, authority=None,
                               require_closed: bool = False):
    """Validate payload facts before or after the EvidenceRef exists."""
    if (payload.card_id != str(card["card_id"]) or payload.card_revision != int(card["revision"])
            or payload.claim_id != str(claim["claim_id"]) or payload.claim_epoch != int(claim["claim_epoch"])
            or payload.transfer_id != transfer_id):
        raise DomainViolation("evidence_stale", "stale", True)
    if payload.issued_at > r.database_time():
        raise DomainViolation("evidence_stale", "stale", True)
    locked_claim = r.claim(str(claim["claim_id"]))
    if locked_claim is None or int(locked_claim["claim_epoch"]) != int(claim["claim_epoch"]):
        raise DomainViolation("stale_epoch", "stale", True)
    if payload.issued_at < _time(locked_claim["created_at"]):
        raise DomainViolation("evidence_stale", "stale", True)
    dispatches = r.dispatches_for_claim(str(card["card_id"]), str(claim["claim_id"]), int(claim["claim_epoch"]))
    ids = [str(row["dispatch_id"]) for row in dispatches]
    if [item.dispatch_id for item in payload.dispatches] != ids:
        raise DomainViolation("evidence_stale", "stale", True)
    open_transfer = r.open_transfer(str(card["card_id"]))
    actual_transfer = None if open_transfer is None else str(open_transfer["transfer_id"])
    if actual_transfer != transfer_id:
        raise DomainViolation("evidence_stale", "stale", True)
    if transfer_id is not None:
        captured = [str(item) for item in open_transfer["captured_dispatch_ids"]]
        if captured != ids or payload.issued_at < _time(open_transfer["created_at"]):
            raise DomainViolation("evidence_stale", "stale", True)
    for row in dispatches:
        if r.unresolved_attempt(str(row["dispatch_id"])) is not None:
            raise DomainViolation("quiescence_required")
        reservation = r.reservation_for_dispatch(str(row["dispatch_id"]))
        if reservation is None or reservation["state"] == "held":
            raise DomainViolation("quiescence_required")
        if require_closed and row["state"] != "closed":
            raise DomainViolation("quiescence_required")
        if not require_closed and row["state"] not in {"closed", "cancelled"}:
            raise DomainViolation("quiescence_required")
    for proof in payload.dispatches:
        row, _receipt, record = _validate_dispatch_proof(
            r, proof, int(card["revision"]), transfer_id, authority)
        if str(row["claim_id"]) != payload.claim_id or int(row["claim_epoch"]) != payload.claim_epoch:
            raise DomainViolation("evidence_stale", "stale", True)
        if payload.issued_at < record.observed_at:
            raise DomainViolation("evidence_stale", "stale", True)
    return locked_claim


def evaluate_quiescence(r, *, card, claim, evidence_id: str, transfer_id: str | None,
                        authority=None, require_closed: bool = False):
    """Validate current quiescence Evidence under existing domain locks.

    Returns the locked Evidence row.  Every missing/foreign/unavailable proof
    is ``quiescence_required``; contradictory or stale binding is ``evidence_stale``.
    """
    evidence = r.evidence(evidence_id)
    if evidence is None or evidence["kind"] != "quiescence":
        raise DomainViolation("quiescence_required")
    payload_mapping = evidence["quiescence_payload"]
    try:
        payload = QuiescencePayload.from_mapping(payload_mapping)
    except (TypeError, ValueError) as exc:
        raise DomainViolation("evidence_stale", "stale", True) from exc
    if (str(evidence["producer_principal"]) != payload.producer_principal
            or str(evidence["producer_agent"]) != payload.producer_agent
            or _hex(evidence["artifact_hash"]) != payload.content_hash):
        raise DomainViolation("evidence_stale", "stale", True)
    validate_quiescence_payload(r, payload, card=card, claim=claim,
                                transfer_id=transfer_id, authority=authority,
                                require_closed=require_closed)
    return evidence


def payload_for_records(*, card_id: str, card_revision: int, claim_id: str, claim_epoch: int,
                        transfer_id: str | None, records: list[TrustedDebtRecord],
                        producer_principal: str, producer_agent: str, issued_at: str) -> QuiescencePayload:
    """Test/coordinator helper for building a valid payload from trusted records."""
    dispatches = []
    for record in sorted(records, key=lambda item: item.dispatch_id):
        dispatches.append(DispatchProof(
            record.dispatch_id, record.session_id, record.outcome, record.run_id,
            record.binding_generation, record.execution_receipt_id, record.terminal_digest,
            record.cleanup, {
                "pending_work": record.debt.pending_work,
                "recovery_has_more": record.debt.recovery_has_more,
                "open_effect_ids": record.debt.open_effect_ids,
                "residual_debt_ids": record.debt.residual_debt_ids,
                "proof_digest": debt_proof_digest(record),
            }))
    body = {
        "v": 1, "card_id": card_id, "card_revision": card_revision,
        "claim_id": claim_id, "claim_epoch": claim_epoch, "transfer_id": transfer_id,
        "dispatches": [item.to_mapping() for item in dispatches],
        "producer_principal": producer_principal, "producer_agent": producer_agent,
        "issued_at": issued_at,
    }
    digest = sha256_bytes(canonical_json_bytes(body))
    return QuiescencePayload(1, card_id, card_revision, claim_id, claim_epoch,
                             transfer_id, tuple(dispatches), producer_principal,
                             producer_agent, issued_at, digest)
