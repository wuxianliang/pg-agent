"""Explicit, PG-only dispatch recovery entry points (no background worker)."""
from __future__ import annotations


import uuid


def recover_from_postgres(service, dispatch_id: str, context):
    """Reattach from the persisted request blob, fresh-poll, and explicitly record.

    This never calls start or drive.  Missing bindings and unavailable execution
    proof remain debt; no local journal or process cache is consulted.
    """
    from v28.contracts import ApplicationRole
    from v28.control.ownership import authenticate
    identity = authenticate(service.registry, context, ApplicationRole.COORDINATOR)
    row, _ = service._load_authorized(dispatch_id, identity)
    value = {"request_key": "v28:resume:" + dispatch_id + ":" + str(uuid.uuid4()),
             "dispatch_id": dispatch_id,
             "expected_dispatch_owner_fence": int(row["owner_fence"])}
    return service.execute("dispatch_resume", value, context)


def reconcile_from_postgres(service, dispatch_id: str, operator_evidence_id: str, context):
    """Evidence-backed explicit recovery; unresolved attempts cannot use resume."""
    from v28.contracts import ApplicationRole
    from v28.control.ownership import authenticate
    identity = authenticate(service.registry, context, ApplicationRole.COORDINATOR)
    row, _ = service._load_authorized(dispatch_id, identity)
    value = {"request_key": "v28:reconcile:" + dispatch_id + ":" + str(uuid.uuid4()),
             "dispatch_id": dispatch_id,
             "expected_dispatch_owner_fence": int(row["owner_fence"]),
             "operator_evidence_id": operator_evidence_id}
    return service.execute("dispatch_reconcile", value, context)


def scan(service, request, context):
    return service.read("dispatch_scan", request, context)
