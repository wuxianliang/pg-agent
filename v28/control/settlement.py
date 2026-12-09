"""M3 full usage settlement for observed/cancelled Dispatch intents."""
from __future__ import annotations

import uuid

from v28.control.ownership import DomainViolation


def settle(ex, r, q, identity, actor, agent):
    row = r.dispatch(q.dispatch_id)
    card = None if row is None else r.card_snapshot(str(row["card_id"]))
    if row is None or card is None or not identity.can_access(str(card["epic_id"])):
        raise DomainViolation("not_found_or_denied")
    if int(row["owner_fence"]) != q.expected_dispatch_owner_fence:
        raise DomainViolation("stale_owner_fence", "stale", True)
    if int(row["claim_epoch"]) != q.expected_claim_epoch:
        raise DomainViolation("stale_epoch", "stale", True)
    if row["state"] == "unknown":
        raise DomainViolation("dispatch_unknown", "unknown", True)
    if row["state"] not in {"observed", "cancelled", "closed"}:
        raise DomainViolation("invalid_state")
    receipt = r.execution_receipt(q.dispatch_id)
    if receipt is None:
        raise DomainViolation("dispatch_unknown", "unknown", True)
    if r.unresolved_attempt(q.dispatch_id) is not None:
        raise DomainViolation("dispatch_in_flight", "conflict")
    if q.terminal_evidence_id is not None:
        evidence = r.evidence(q.terminal_evidence_id)
        if (evidence is None or str(evidence["card_id"]) != str(row["card_id"])
                or evidence["kind"] not in {"dispatch", "snapshot"}):
            raise DomainViolation("evidence_stale", "stale", True)
    reservation = r.reservation_for_dispatch(q.dispatch_id)
    if reservation is None:
        raise DomainViolation("settlement_conflict", "conflict")
    state = str(reservation["state"])
    usage = q.usage
    if row["state"] == "closed":
        if state != usage:
            raise DomainViolation("settlement_conflict", "conflict")
        return {"dispatch_id": q.dispatch_id, "state": "closed",
                "reservation_state": state,
                "execution_receipt_id": str(receipt["receipt_id"])}, []
    if usage == "spent" and receipt["disposition"] == "known_not_sent":
        raise DomainViolation("settlement_conflict", "conflict")
    if usage == "released" and receipt["disposition"] != "known_not_sent":
        raise DomainViolation("settlement_conflict", "conflict")
    events = []
    if state == "held":
        if usage == "spent":
            if not r.spend_reservation(str(reservation["reservation_id"])):
                raise DomainViolation("settlement_conflict", "conflict")
            effect_id = str(uuid.uuid5(uuid.NAMESPACE_URL,
                f"v28/quota/{reservation['reservation_id']}/spend"))
            r.insert_quota_event(str(uuid.uuid4()), str(card["epic_id"]),
                str(reservation["reservation_id"]), "spend", effect_id)
        else:
            if not r.release_reservation(str(reservation["reservation_id"])):
                raise DomainViolation("settlement_conflict", "conflict")
            effect_id = str(uuid.uuid5(uuid.NAMESPACE_URL,
                f"v28/quota/{reservation['reservation_id']}/release"))
            r.insert_quota_event(str(uuid.uuid4()), str(card["epic_id"]),
                str(reservation["reservation_id"]), "release", effect_id)
        final = usage
    elif state in {"spent", "released"}:
        if state != usage:
            raise DomainViolation("settlement_conflict", "conflict")
        final = state
    else:
        raise DomainViolation("settlement_conflict", "conflict")
    if row["state"] == "observed":
        if not r.close_dispatch(q.dispatch_id, q.expected_dispatch_owner_fence):
            # Idempotent settlement after close is still a committed no-op; a
            # live fence mismatch was checked above.
            if r.dispatch_snapshot(q.dispatch_id)["state"] != "closed":
                raise DomainViolation("settlement_conflict", "conflict")
    elif row["state"] == "cancelled":
        r.close_cancelled_dispatch(q.dispatch_id, q.expected_dispatch_owner_fence)
    result = {"dispatch_id": q.dispatch_id, "state": "closed",
              "reservation_state": final,
              "execution_receipt_id": str(receipt["receipt_id"])}
    events.append(("dispatch", q.dispatch_id, "dispatch_settled", {
        "usage": usage, "reservation_state": final,
        "execution_receipt_id": str(receipt["receipt_id"])}))
    return result, events
