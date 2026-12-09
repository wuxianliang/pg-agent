"""Epic-serialized fixed-unit quota policy, hold, and definitive no-send release.

No quota is released by elapsed time, cancellation acknowledgment, or an
unknown execution.  Every caller already holds the Epic row lock in plan order.
"""
from __future__ import annotations

import uuid

from v28.contracts import canonical_digest
from v28.control.ownership import DomainViolation


def policy_result(row):
    return {"epic_id": str(row["epic_id"]), "version": int(row["version"]),
            "limit_units": int(row["limit_units"])}


def set_policy(repository, epic, expected_epic_revision, expected_version, limit_units,
               *, decision=None):
    if int(epic["revision"]) != expected_epic_revision:
        raise DomainViolation("stale_revision", "stale", True)
    current = repository.quota_policy(str(epic["epic_id"]))
    actual = None if current is None else int(current["version"])
    if expected_version != actual:
        raise DomainViolation("stale_revision", "stale", True)
    if decision is not None and (str(decision["epic_id"]) != str(epic["epic_id"])):
        raise DomainViolation("not_found_or_denied")
    if current is None:
        repository.insert_quota_policy(str(epic["epic_id"]), limit_units)
    elif not repository.update_quota_policy(str(epic["epic_id"]), actual, limit_units):
        raise DomainViolation("stale_revision", "stale", True)
    return policy_result(repository.quota_policy(str(epic["epic_id"])))


def reserve(repository, epic_id: str, card_id: str, dispatch_id: str,
            reservation_id: str) -> None:
    """Check-and-reserve while the Epic and policy rows are locked."""
    policy = repository.quota_policy(epic_id)
    used = repository.quota_used_units(epic_id)
    if policy is None or used + 1 > int(policy["limit_units"]):
        raise DomainViolation("quota_exceeded")
    repository.insert_reservation(reservation_id, epic_id, card_id, dispatch_id)
    effect_id = str(uuid.uuid5(uuid.NAMESPACE_URL,
                               f"v28/quota/{reservation_id}/hold"))
    repository.insert_quota_event(str(uuid.uuid4()), epic_id, reservation_id, "hold", effect_id)


def release_known_not_sent(repository, dispatch) -> bool:
    """The single atomic held→released transition; false means already final."""
    reservation_id = str(dispatch["reservation_id"])
    reservation = repository.reservation(reservation_id)
    if reservation is None:
        raise DomainViolation("not_found_or_denied")
    if not repository.release_reservation(reservation_id):
        return False
    effect_id = str(uuid.uuid5(uuid.NAMESPACE_URL,
                               f"v28/quota/{reservation_id}/release"))
    repository.insert_quota_event(str(uuid.uuid4()), str(reservation["epic_id"]),
                                  reservation_id, "release", effect_id)
    return True


def no_send_receipt_id(dispatch_id: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"v28/execution/{dispatch_id}/known_not_sent"))


def no_send_digest(dispatch_id: str, session_id: str) -> bytes:
    return bytes.fromhex(canonical_digest({
        "v": 1, "dispatch_id": dispatch_id, "session_id": session_id,
        "disposition": "known_not_sent",
    }))


def dispatch_record(repository, row: dict) -> dict:
    receipt = repository.execution_receipt(str(row["dispatch_id"]))
    reservation = repository.reservation_snapshot(str(row["reservation_id"]))
    state = str(row["state"])
    debt = "clear" if state == "cancelled" and reservation and reservation["state"] == "released" else (
        "unknown" if state == "unknown" else "pending")
    if state == "closed" and reservation and reservation["state"] in {"spent", "released"}:
        debt = "clear"
    return {
        "dispatch_id": str(row["dispatch_id"]), "state": state,
        "owner_fence": int(row["owner_fence"]),
        "run_id": None if row["run_id"] is None else str(row["run_id"]),
        "binding_generation": row["binding_generation"],
        "driving_generation": row["driving_generation"],
        "execution_receipt_id": None if receipt is None else str(receipt["receipt_id"]),
        "debt_state": debt,
    }
