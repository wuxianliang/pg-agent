"""Durable DispatchIntent phases, permits, trusted results, and observations.

The public command transaction admits at most one invocation.  V27 I/O and the
separate internal result transaction happen only after that first commit.  M3
usage settlement, execution-domain proof, gates, and export are deliberately not
implemented here.
"""
from __future__ import annotations

import hashlib
import uuid
from dataclasses import dataclass

from v28.adapters.v27 import AdapterError, CancelFenceUnavailable
from v28.contracts import (
    AdapterOutcome, AdapterOutcomeKind, SnapshotStatus, StoredStart,
    canonical_digest, canonical_json_bytes, decode_public_request,
)
from v28.control.ownership import (
    AuthenticatedContext, AuthorizationError, DomainViolation, OwnershipViolation,
    authenticate, owned_path_specs,
)
from v28.control import quota

TERMINAL = frozenset({"completed", "failed", "cancelled"})
TERMINAL_FACTS = TERMINAL | {"blocked_unknown"}


def _event(kind, aggregate_type, aggregate_id, **extra):
    return (aggregate_type, aggregate_id, kind, extra)


def _visible_dispatch(repository, dispatch_id, identity):
    row = repository.dispatch_snapshot(dispatch_id)
    if row is None:
        raise DomainViolation("not_found_or_denied")
    card = repository.card_snapshot(str(row["card_id"]))
    if card is None or not identity.can_access(str(card["epic_id"])):
        raise DomainViolation("not_found_or_denied")
    return row


def _locked_dispatch(repository, dispatch_id, identity):
    visible = _visible_dispatch(repository, dispatch_id, identity)
    paths = owned_path_specs(repository.owned_paths(str(visible["card_id"])))
    for repo_id in sorted({path.repo_id for path in paths}):
        repository.lock_repo_authority(repo_id)
    card = repository.card(str(visible["card_id"]))
    if card is None:
        raise DomainViolation("not_found_or_denied")
    epic = repository.epic(str(card["epic_id"]))
    if epic is None or not identity.can_access(str(epic["epic_id"])):
        raise DomainViolation("not_found_or_denied")
    claim = repository.current_claim(str(card["card_id"]))
    row = repository.dispatch(dispatch_id)
    if row is None:
        raise DomainViolation("not_found_or_denied")
    return row, card, epic, claim


def _owner(row, claim, actor, agent, now, *, coordinator=False):
    if claim is None or str(claim["claim_id"]) != str(row["claim_id"]) or int(claim["claim_epoch"]) != int(row["claim_epoch"]):
        raise OwnershipViolation("stale_epoch", True)
    if not coordinator and (str(claim["owner_principal"]) != actor or claim["owner_agent"] != agent):
        raise DomainViolation("permission_denied")
    if claim["state"] != "active":
        raise OwnershipViolation("stale_epoch", True)
    expiry = claim["lease_expires_at"]
    expiry = expiry.strftime("%Y-%m-%dT%H:%M:%S.%fZ") if hasattr(expiry, "strftime") else str(expiry)
    if expiry <= now:
        raise OwnershipViolation("stale_epoch", True)


def _fence(row, expected):
    if int(row["owner_fence"]) != expected:
        raise OwnershipViolation("stale_owner_fence", True)


def _active(epic):
    if epic["status"] == "paused":
        raise DomainViolation("epic_paused")
    if epic["status"] != "active":
        raise DomainViolation("epic_not_active")


def _stored(repository, adapter, row):
    blob = repository.stored_start(str(row["dispatch_id"]))
    return adapter.load_start(row, blob)


def make_stored(service, request, actor):
    adapter = service.adapter
    config = adapter.endpoints.get(request.start.endpoint)
    if config is None:
        raise DomainViolation("config_unknown")
    try:
        principal = adapter.principal_map[actor]
    except KeyError as exc:
        raise DomainViolation("config_unknown") from exc
    client_key = "v28:" + request.dispatch_id
    from v27.session.models import derive_session_id
    session_id = derive_session_id(client_key)
    start_digest = canonical_digest({
        "principal": principal, "client_session_key": client_key,
        "input": request.start.input.to_mapping(), "budget": request.start.budget.to_mapping(),
        "request_key": request.request_key_v27, "endpoint": request.start.endpoint,
        "catalog": request.start.catalog,
    })
    stored = StoredStart(
        1, principal, client_key, session_id, request.request_key_v27,
        request.start.endpoint, request.start.input, request.start.budget,
        request.start.catalog, str(config.scope_id), config.owner_fiber_id,
        canonical_digest(request.start.catalog), start_digest,
    )
    adapter.validate_start(stored)
    return stored


def create(ex, r, q, identity, actor, agent):
    visible = r.card_snapshot(q.card_id)
    if visible is None or not identity.can_access(str(visible["epic_id"])):
        raise DomainViolation("not_found_or_denied")
    paths = owned_path_specs(r.owned_paths(q.card_id))
    for repo_id in sorted({path.repo_id for path in paths}):
        r.lock_repo_authority(repo_id)
    epic = r.epic(str(visible["epic_id"]))
    _active(epic)
    if int(epic["revision"]) != q.expected_epic_revision:
        raise DomainViolation("stale_revision", "stale", True)
    card = r.card(q.card_id)
    if r.active_intent(q.card_id) is not None:
        raise DomainViolation("dispatch_active", "conflict")
    if int(card["revision"]) != q.expected_card_revision:
        raise DomainViolation("stale_revision", "stale", True)
    if card["status"] not in {"claimed", "in_progress"}:
        raise DomainViolation("invalid_state")
    claim = r.current_claim(q.card_id)
    _owner({"claim_id": q.claim_id, "claim_epoch": q.expected_claim_epoch}, claim,
           actor, agent, r.database_time())
    if r.spec_approval(str(card["spec_revision_id"])) is None:
        raise DomainViolation("invalid_state")
    for path in paths:
        if r.conflicting_path_claim(path.repo_id, path.path, path.path_kind.value,
                                    exclude_claim_id=q.claim_id):
            raise DomainViolation("path_conflict", "conflict")
    stored = make_stored(ex.dispatch_service, q, actor)
    reservation_id = str(uuid.uuid4())
    r.defer_constraints()
    quota.reserve(r, str(card["epic_id"]), q.card_id, q.dispatch_id, reservation_id)
    raw = canonical_json_bytes(stored.to_mapping())
    if len(raw) > 1_048_576:
        raise DomainViolation("artifact_too_large", "invalid")
    digest = hashlib.sha256(raw).digest()
    r.insert_artifact(digest, "application/json", raw)
    card_revision = int(card["revision"])
    if card["status"] == "claimed":
        if not r.update_card(q.card_id, card_revision, "in_progress", q.claim_id):
            raise DomainViolation("stale_revision", "stale", True)
        card_revision += 1
    r.insert_dispatch(q.dispatch_id, q.card_id, card_revision, q.claim_id,
                      q.expected_claim_epoch, stored.request_key,
                      "v28:cancel:" + q.dispatch_id, stored.client_session_key,
                      stored.session_id, digest,
                      bytes.fromhex(canonical_digest(stored.input.to_mapping())),
                      reservation_id, actor)
    result = {"dispatch_id": q.dispatch_id, "state": "created",
              "reservation_id": reservation_id, "session_id": stored.session_id,
              "client_session_key": stored.client_session_key, "owner_fence": 1}
    return result, [
        _event("dispatch_created", "dispatch", q.dispatch_id, reservation_id=reservation_id,
               session_id=stored.session_id, card_revision=card_revision),
        _event("quota_hold", "dispatch", q.dispatch_id, reservation_id=reservation_id, amount=1),
    ]


def submit(ex, r, q, identity, actor, agent):
    row, card, epic, claim = _locked_dispatch(r, q.dispatch_id, identity)
    _fence(row, q.expected_dispatch_owner_fence)
    _active(epic)
    _owner(row, claim, actor, agent, r.database_time())
    if row["state"] != "created" or r.attempts(q.dispatch_id):
        raise DomainViolation("invalid_state")
    fence = int(row["owner_fence"]) + 1
    r.update_dispatch_fields(q.dispatch_id, int(row["owner_fence"]),
                             {"state": "submitting", "unknown_kind": None, "fence": fence})
    return ({"dispatch_id": q.dispatch_id, "state": "submitting", "owner_fence": fence},
            [_event("dispatch_submitting", "dispatch", q.dispatch_id, owner_fence=fence)])


def permit_start(ex, r, q, identity, actor, agent):
    row, card, epic, claim = _locked_dispatch(r, q.dispatch_id, identity)
    _fence(row, q.expected_dispatch_owner_fence)
    _active(epic)
    _owner(row, claim, actor, agent, r.database_time())
    if row["state"] != "submitting" or r.attempts(q.dispatch_id) or r.unresolved_attempt(q.dispatch_id):
        raise DomainViolation("invalid_state")
    stored = _stored(r, ex.dispatch_service.adapter, row)
    ex.dispatch_service.adapter.validate_start(stored)
    attempt_id, fence = str(uuid.uuid4()), int(row["owner_fence"]) + 1
    r.insert_attempt(attempt_id, q.dispatch_id, "start", fence,
                     ex.dispatch_service.adapter.incarnation_id, stored.session_id,
                     v27_request_key=stored.request_key)
    r.update_dispatch_fields(q.dispatch_id, int(row["owner_fence"]), {"fence": fence})
    return ({"dispatch_id": q.dispatch_id, "attempt_id": attempt_id,
             "session_id": stored.session_id, "owner_fence": fence},
            [_event("dispatch_start_permitted", "dispatch", q.dispatch_id,
                    attempt_id=attempt_id, owner_fence=fence)])


def permit_drive(ex, r, q, identity, actor, agent):
    row, card, epic, claim = _locked_dispatch(r, q.dispatch_id, identity)
    _fence(row, q.expected_dispatch_owner_fence)
    _active(epic)
    _owner(row, claim, actor, agent, r.database_time())
    if (row["state"] != "submitted" or row["snapshot_status"] != "running"
            or row["run_id"] is None or row["driving_generation"] is None
            or r.unresolved_attempt(q.dispatch_id)):
        raise DomainViolation("dispatch_in_flight" if r.unresolved_attempt(q.dispatch_id) else "invalid_state",
                              "conflict" if r.unresolved_attempt(q.dispatch_id) else "rejected", True)
    ex.dispatch_service.adapter.validate_worker()
    ex.dispatch_service.adapter.validate_start(_stored(r, ex.dispatch_service.adapter, row))
    attempt_id, fence = str(uuid.uuid4()), int(row["owner_fence"]) + 1
    r.insert_attempt(attempt_id, q.dispatch_id, "drive", fence,
                     ex.dispatch_service.adapter.incarnation_id, str(row["session_id"]),
                     str(row["run_id"]), int(row["binding_generation"]),
                     int(row["driving_generation"]))
    r.update_dispatch_fields(q.dispatch_id, int(row["owner_fence"]), {"fence": fence})
    return ({"dispatch_id": q.dispatch_id, "attempt_id": attempt_id,
             "session_id": str(row["session_id"]), "owner_fence": fence},
            [_event("dispatch_drive_permitted", "dispatch", q.dispatch_id,
                    attempt_id=attempt_id, owner_fence=fence)])


def _no_send(r, row):
    reservation_id = str(row["reservation_id"])
    released = quota.release_known_not_sent(r, row)
    receipt_id = quota.no_send_receipt_id(str(row["dispatch_id"]))
    r.insert_execution_receipt(receipt_id, str(row["dispatch_id"]), str(row["request_key"]),
                               str(row["session_id"]), None, None, None,
                               quota.no_send_digest(str(row["dispatch_id"]), str(row["session_id"])),
                               "known_not_sent")
    r.update_dispatch_fields(str(row["dispatch_id"]), int(row["owner_fence"]),
                             {"state": "cancelled", "unknown_kind": None,
                              "run_id": None, "binding_generation": None,
                              "driving_generation": None, "snapshot_status": None,
                              "last_cursor": None})
    return released, receipt_id


def cancel(ex, r, q, identity, actor, agent):
    row, card, epic, claim = _locked_dispatch(r, q.dispatch_id, identity)
    _fence(row, q.expected_dispatch_owner_fence)
    # Coordinators may cancel visible work; agents must be the exact owner.
    coordinator = identity.rank >= 2
    _owner(row, claim, actor, agent, r.database_time(), coordinator=coordinator)
    if row["state"] == "created" and not r.attempts(q.dispatch_id):
        fence = int(row["owner_fence"]) + 1
        r.update_dispatch_fields(q.dispatch_id, int(row["owner_fence"]),
                                 {"state": "cancelled", "unknown_kind": None, "fence": fence})
        released, receipt_id = _no_send(r, row)
        return ({"dispatch_id": q.dispatch_id, "attempt_id": None, "state": "cancelled",
                 "owner_fence": fence, "cancel_request_key": str(row["cancel_request_key"]),
                 "v27_authorized": False},
                [_event("dispatch_cancelled", "dispatch", q.dispatch_id, owner_fence=fence,
                        execution_receipt_id=receipt_id, local_no_send=True),
                 _event("quota_released", "dispatch", q.dispatch_id, amount=1,
                        reservation_id=str(row["reservation_id"]), released=released)])
    if (row["state"] not in {"submitted", "observed"}
            or row["snapshot_status"] in TERMINAL_FACTS
            or r.execution_receipt(q.dispatch_id) is not None
            or row["run_id"] is None or row["driving_generation"] is None
            or any(a["kind"] == "cancel" for a in r.attempts(q.dispatch_id))
            or r.unresolved_attempt(q.dispatch_id)):
        raise DomainViolation("invalid_state")
    attempt_id, fence = str(uuid.uuid4()), int(row["owner_fence"]) + 1
    r.insert_attempt(attempt_id, q.dispatch_id, "cancel", fence,
                     ex.dispatch_service.adapter.incarnation_id, str(row["session_id"]),
                     str(row["run_id"]), int(row["binding_generation"]),
                     int(row["driving_generation"]), str(row["cancel_request_key"]))
    r.update_dispatch_fields(q.dispatch_id, int(row["owner_fence"]), {"fence": fence})
    return ({"dispatch_id": q.dispatch_id, "attempt_id": attempt_id, "state": row["state"],
             "owner_fence": fence, "cancel_request_key": str(row["cancel_request_key"]),
             "v27_authorized": True},
            [_event("dispatch_cancel_permitted", "dispatch", q.dispatch_id,
                    attempt_id=attempt_id, owner_fence=fence)])


def _terminal_receipt(r, row, observed):
    existing = r.execution_receipt(str(row["dispatch_id"]))
    receipt_id = str(uuid.uuid5(uuid.NAMESPACE_URL,
                                "v28/execution/" + str(row["dispatch_id"]) + "/terminal"))
    digest = bytes.fromhex(observed.snapshot.snapshot_digest)
    if existing is not None:
        if (str(existing["session_id"]) != observed.session_id
                or str(existing["run_id"]) != observed.run_id
                or int(existing["binding_generation"]) != observed.binding_generation
                or bytes(existing["outcome_digest"]) != digest):
            raise DomainViolation("dispatch_unknown", "unknown", True)
        return str(existing["receipt_id"]), False
    r.insert_execution_receipt(receipt_id, str(row["dispatch_id"]), str(row["request_key"]),
                               observed.session_id, observed.run_id,
                               observed.binding_generation, None, digest,
                               observed.snapshot.status.value)
    return receipt_id, True


def _matches(row, observed, *, allow_establish=False):
    if observed.session_id != str(row["session_id"]):
        return False
    if row["run_id"] is None:
        return allow_establish
    return (observed.run_id == str(row["run_id"])
            and observed.binding_generation == int(row["binding_generation"]))


def _validate_observation(r, row, observed, *, allow_establish=False,
                          allow_incarnation_change=False):
    if observed.dispatch_id != str(row["dispatch_id"]):
        raise DomainViolation("dispatch_unknown", "unknown", True)
    if not _matches(row, observed, allow_establish=allow_establish):
        raise DomainViolation("dispatch_unknown", "unknown", True)
    receipt = r.execution_receipt(str(row["dispatch_id"]))
    if receipt is not None:
        if receipt["disposition"] == "known_not_sent":
            raise DomainViolation("dispatch_unknown", "unknown", True)
        if (str(receipt["run_id"]) != observed.run_id
                or int(receipt["binding_generation"]) != observed.binding_generation
                or receipt["disposition"] != observed.snapshot.status.value
                or bytes(receipt["outcome_digest"]).hex() != observed.snapshot.snapshot_digest):
            raise DomainViolation("dispatch_unknown", "unknown", True)
    stored_status = row["snapshot_status"]
    if stored_status in TERMINAL_FACTS and stored_status != observed.snapshot.status.value:
        raise DomainViolation("dispatch_unknown", "unknown", True)
    stored = row["last_cursor"]
    if stored is not None:
        cursor = observed.cursor
        if (cursor.after_revision < int(stored["after_revision"])
                or cursor.after_event_seq < int(stored["after_event_seq"])
                or cursor.registration_generation < int(stored["registration_generation"])
                or cursor.epoch_no < int(stored["epoch_no"])):
            raise DomainViolation("cursor_stale", "stale", True)
        if (stored["incarnation_id"] != cursor.incarnation_id
                and not allow_incarnation_change):
            raise DomainViolation("cursor_stale", "stale", True)
    if (row["driving_generation"] is not None
            and observed.snapshot.driving_generation is not None
            and observed.snapshot.driving_generation < int(row["driving_generation"])):
        raise DomainViolation("dispatch_unknown", "unknown", True)


def _record_observation(r, row, observed, *, source, attempt_id=None, evidence_id=None,
                        allow_establish=False, allow_incarnation_change=False,
                        reconcile_attempt=False):
    _validate_observation(r, row, observed, allow_establish=allow_establish,
                          allow_incarnation_change=allow_incarnation_change)
    if row["state"] == "closed":
        return quota.dispatch_record(r, row), []
    if observed.snapshot.status is SnapshotStatus.BLOCKED_UNKNOWN:
        fields = {"state": "unknown", "unknown_kind": "execution",
                  "run_id": observed.run_id, "binding_generation": observed.binding_generation,
                  "driving_generation": observed.snapshot.driving_generation,
                  "snapshot_status": "blocked_unknown", "last_cursor": observed.cursor.to_mapping()}
    else:
        terminal = observed.snapshot.status.value in TERMINAL
        fields = {"state": "observed" if terminal else "submitted", "unknown_kind": None,
                  "run_id": observed.run_id, "binding_generation": observed.binding_generation,
                  "driving_generation": observed.snapshot.driving_generation,
                  "snapshot_status": observed.snapshot.status.value,
                  "last_cursor": observed.cursor.to_mapping()}
    old_cursor = row["last_cursor"]
    unchanged = (row["state"] == fields["state"] and row["snapshot_status"] == fields["snapshot_status"]
                 and row["run_id"] == fields["run_id"]
                 and row["binding_generation"] == fields["binding_generation"]
                 and row["driving_generation"] == fields["driving_generation"]
                 and old_cursor == fields["last_cursor"])
    if not unchanged:
        r.update_dispatch_fields(str(row["dispatch_id"]), int(row["owner_fence"]), fields)
    events = []
    receipt_id = None
    if fields["state"] == "observed":
        receipt_id, inserted = _terminal_receipt(r, row, observed)
        if inserted:
            events.append(_event("dispatch_observed", "dispatch", str(row["dispatch_id"]),
                                 execution_receipt_id=receipt_id, run_id=observed.run_id,
                                 binding_generation=observed.binding_generation,
                                 terminal_digest=observed.snapshot.snapshot_digest))
    if reconcile_attempt and fields["state"] == "observed":
        if evidence_id is None or not r.operator_evidence_exists(evidence_id, str(row["card_id"])):
            raise DomainViolation("evidence_stale", "stale", True)
        attempt = r.attempt(attempt_id)
        if attempt is not None and attempt["state"] in {"permitted", "unknown"}:
            digest = hashlib.sha256(canonical_json_bytes({
                "v": 1, "attempt_id": attempt_id, "observed": observed.to_mapping(),
                "operator_evidence_id": evidence_id})).digest()
            r.resolve_attempt(attempt_id, int(attempt["owner_fence"]), "reconciled",
                              "reconciled", digest)
            events.append(_event("dispatch_attempt_reconciled", "dispatch", str(row["dispatch_id"]),
                                 attempt_id=attempt_id))
    updated = r.dispatch_snapshot(str(row["dispatch_id"]))
    return quota.dispatch_record(r, updated), events


def record_observation(verb, request, r):
    row = r.dispatch(request.dispatch_id)
    if row is None:
        raise DomainViolation("not_found_or_denied")
    _fence(row, request.expected_dispatch_owner_fence)
    unresolved = r.unresolved_attempt(request.dispatch_id)
    return _record_observation(r, row, request.observed, source=request.source,
                               attempt_id=None if unresolved is None else str(unresolved["attempt_id"]))


def record_result(verb, request, r, invocation=None):
    row = r.dispatch(request.dispatch_id)
    if row is None:
        raise DomainViolation("not_found_or_denied")
    attempt = r.attempt(request.attempt_id)
    kind = {"dispatch_start_result": "start", "dispatch_drive_result": "drive",
            "dispatch_cancel_result": "cancel"}[verb]
    if (attempt is None or str(attempt["dispatch_id"]) != request.dispatch_id
            or attempt["kind"] != kind or str(attempt["session_id"]) != str(row["session_id"])
            or int(attempt["owner_fence"]) != request.expected_dispatch_owner_fence
            or int(row["owner_fence"]) != request.expected_dispatch_owner_fence
            or (invocation is not None and str(attempt["incarnation_id"]) != invocation.incarnation_id)):
        raise OwnershipViolation("stale_owner_fence", True)
    if attempt["state"] not in {"permitted", "unknown"}:
        raise DomainViolation("invalid_state")
    outcome = request.outcome
    digest = hashlib.sha256(canonical_json_bytes(outcome.to_mapping())).digest()
    events = []
    if (outcome.kind is AdapterOutcomeKind.OBSERVED
            and outcome.observed.snapshot.status is not SnapshotStatus.BLOCKED_UNKNOWN):
        observed = outcome.observed
        if not _matches(row, observed, allow_establish=(kind == "start")):
            if kind == "cancel" and outcome.response is not None and (
                    not outcome.response.ok and outcome.response.disposition == "stale"
                    and outcome.response.error.code == "stale_generation"):
                pass
            else:
                raise DomainViolation("dispatch_unknown", "unknown", True)
        else:
            if kind == "start" and row["state"] == "submitting":
                events.append(_event("dispatch_submitted", "dispatch", request.dispatch_id,
                                     run_id=observed.run_id, binding_generation=observed.binding_generation))
            result, observation_events = _record_observation(
                r, row, observed, source="reconcile", allow_establish=(kind == "start"))
            events.extend(observation_events)
            r.resolve_attempt(request.attempt_id, request.expected_dispatch_owner_fence,
                              "recorded", "observed", digest)
            events.append(_event("dispatch_" + kind + "_result", "dispatch", request.dispatch_id,
                                 attempt_id=request.attempt_id, result_code="observed"))
            return result, events
    if outcome.kind is AdapterOutcomeKind.NOT_SENT:
        r.resolve_attempt(request.attempt_id, request.expected_dispatch_owner_fence,
                          "recorded", "not_sent", digest)
        events.append(_event("dispatch_" + kind + "_result", "dispatch", request.dispatch_id,
                             attempt_id=request.attempt_id, result_code="not_sent"))
        if kind == "start":
            released, receipt_id = _no_send(r, row)
            events.extend([
                _event("dispatch_cancelled", "dispatch", request.dispatch_id,
                       execution_receipt_id=receipt_id, definitive_no_send=True),
                _event("quota_released", "dispatch", request.dispatch_id, amount=1,
                       reservation_id=str(row["reservation_id"]), released=released),
            ])
        return quota.dispatch_record(r, r.dispatch_snapshot(request.dispatch_id)), events
    if outcome.kind is AdapterOutcomeKind.STALE_RUN_FENCE and kind == "cancel":
        r.resolve_attempt(request.attempt_id, request.expected_dispatch_owner_fence,
                          "recorded", "stale_run_fence", digest)
        events.append(_event("dispatch_cancel_result", "dispatch", request.dispatch_id,
                             attempt_id=request.attempt_id, result_code="stale_run_fence"))
        if outcome.observed is not None and _matches(row, outcome.observed):
            result, observation_events = _record_observation(r, row, outcome.observed, source="reconcile")
            events.extend(observation_events)
            return result, events
        fields = {"state": "unknown", "unknown_kind": "execution",
                  "run_id": row["run_id"], "binding_generation": row["binding_generation"],
                  "driving_generation": row["driving_generation"],
                  "snapshot_status": row["snapshot_status"], "last_cursor": row["last_cursor"]}
        r.update_dispatch_fields(request.dispatch_id, int(row["owner_fence"]), fields)
        return quota.dispatch_record(r, r.dispatch_snapshot(request.dispatch_id)), events
    # Delivery/execution/settlement uncertainty is durable and never releases quota.
    reason = outcome.reason.value if outcome.reason is not None else "execution"
    r.resolve_attempt(request.attempt_id, request.expected_dispatch_owner_fence,
                      "unknown", "uncertain", digest)
    if row["state"] not in {"closed", "cancelled"}:
        fields = {"state": "unknown", "unknown_kind": reason,
                  "run_id": row["run_id"], "binding_generation": row["binding_generation"],
                  "driving_generation": row["driving_generation"],
                  "snapshot_status": row["snapshot_status"], "last_cursor": row["last_cursor"]}
        r.update_dispatch_fields(request.dispatch_id, int(row["owner_fence"]), fields)
    events.append(_event("dispatch_" + kind + "_result", "dispatch", request.dispatch_id,
                         attempt_id=request.attempt_id, result_code="uncertain", unknown_kind=reason))
    return quota.dispatch_record(r, r.dispatch_snapshot(request.dispatch_id)), events


def internal_handler_with_executor(executor, verb, request, repository, invocation=None):
    if verb == "dispatch_record_observation":
        return record_observation(verb, request, repository)
    if verb in {"dispatch_start_result", "dispatch_drive_result", "dispatch_cancel_result"}:
        return record_result(verb, request, repository, invocation)
    from v28.control.internal import m3_internal_handler
    return m3_internal_handler(executor, verb, request, repository, invocation)


def internal_handler(verb, request, repository, invocation=None):
    if verb == "dispatch_record_observation":
        return record_observation(verb, request, repository)
    if verb in {"dispatch_start_result", "dispatch_drive_result", "dispatch_cancel_result"}:
        return record_result(verb, request, repository, invocation)
    from v28.control.internal import m3_internal_handler
    return m3_internal_handler(None, verb, request, repository, invocation)


@dataclass
class _PendingObservation:
    key: str
    observed: object
    operator_evidence_id: str | None
    allow_establish: bool
    reconcile_attempt: bool


class DispatchService:
    def __init__(self, executor, registry, adapter, connection_factory, repository_factory):
        self.executor = executor
        self.registry = registry
        self.adapter = adapter
        self.connection_factory = connection_factory
        self.repository_factory = repository_factory
        self._pending_observation = None
        executor.dispatch_service = self
        executor.dispatch_reader = self.read
        executor.internal_authority = self
        executor.internal_handler = lambda verb, request, repository, invocation=None: internal_handler_with_executor(
            executor, verb, request, repository, invocation)

    def close(self) -> None:
        self.adapter.close()

    def _load(self, dispatch_id):
        connection = self.connection_factory()
        try:
            repository = self.repository_factory(connection)
            with repository.transaction():
                row = repository.dispatch_snapshot(dispatch_id)
                blob = None if row is None else repository.stored_start(dispatch_id)
            return row, blob
        finally:
            connection.close()

    def _load_authorized(self, dispatch_id, identity):
        connection = self.connection_factory()
        try:
            repository = self.repository_factory(connection)
            with repository.transaction():
                row = _visible_dispatch(repository, dispatch_id, identity)
                blob = repository.stored_start(dispatch_id)
            return row, blob
        finally:
            connection.close()

    def _identity(self, context, minimum):
        from v28.contracts import ApplicationRole
        return authenticate(self.registry, context, minimum)

    def _error(self, verb, key, exc):
        from v28.contracts import WireEnvelope
        from v28.control.commands import CommandExecutor, ExecutionResult
        error_code = getattr(exc, "code", "unknown")
        disposition = ("stale" if error_code.startswith("stale_") else
                       "unknown" if not hasattr(exc, "code") else "rejected")
        return ExecutionResult(WireEnvelope(1, verb, key, False, disposition, None,
                                            CommandExecutor._error(error_code, getattr(exc, "retryable", True))), False)

    def preflight_create(self, verb, request, context):
        from v28.contracts import ApplicationRole
        identity = self._identity(context, ApplicationRole.AGENT)
        connection = self.connection_factory()
        try:
            repository = self.repository_factory(connection)
            with repository.transaction():
                card = repository.card_snapshot(request.card_id)
                if card is None or not identity.can_access(str(card["epic_id"])):
                    raise AuthorizationError("not_found_or_denied")
                epic = repository.epic_snapshot(str(card["epic_id"]))
                if epic["status"] == "paused":
                    raise DomainViolation("epic_paused")
                claim = repository.current_claim_snapshot(request.card_id)
                if claim is None:
                    raise DomainViolation("stale_epoch", "stale", True)
                make_stored(self, request, identity.principal)
        finally:
            connection.close()
        attestation = getattr(self.executor, "eligibility_attestation", None)
        if attestation is None or attestation.workspace_verifier is None:
            raise DomainViolation("invalid_state")
        if not attestation.workspace_verifier(request.workspace.repo_id, request.workspace.worktree_ref,
                                              request.workspace.base_commit, request.workspace.head_commit):
            raise DomainViolation("invalid_state")
        if not set(request.required_capabilities) <= set(attestation.available_capabilities):
            raise DomainViolation("invalid_state")
        if not attestation.healthy:
            raise DomainViolation("invalid_state")

    def preflight(self, verb, request, context):
        from v28.contracts import ApplicationRole
        if verb == "dispatch_create":
            return self.preflight_create(verb, request, context)
        if verb not in {"dispatch_start", "dispatch_drive", "dispatch_cancel"}:
            return
        minimum = ApplicationRole.AGENT
        identity = self._identity(context, minimum)
        row, blob = self._load_authorized(request.dispatch_id, identity)
        stored = self.adapter.load_start(row, blob)
        self.adapter.validate_start(stored)
        if verb == "dispatch_drive":
            self.adapter.validate_worker()
            connection = self.connection_factory()
            try:
                repository = self.repository_factory(connection)
                with repository.transaction():
                    if repository.unresolved_attempt(request.dispatch_id) is not None:
                        raise DomainViolation("dispatch_in_flight", "conflict", True)
            finally:
                connection.close()
            observed = self.adapter.observe(stored, request.dispatch_id, None, 0)
            if not self.adapter._matches(observed, row) or observed.snapshot.status is not SnapshotStatus.RUNNING:
                raise DomainViolation("invalid_state")
        elif verb == "dispatch_cancel" and row["state"] != "created":
            connection = self.connection_factory()
            try:
                repository = self.repository_factory(connection)
                with repository.transaction():
                    terminal = (row["snapshot_status"] in TERMINAL_FACTS
                                or repository.execution_receipt(request.dispatch_id) is not None)
            finally:
                connection.close()
            if terminal:
                raise DomainViolation("invalid_state")
            try:
                observed = self.adapter.observe(stored, request.dispatch_id, None, 0)
            except Exception as exc:
                raise CancelFenceUnavailable() from exc
            if row["driving_generation"] is None:
                raise CancelFenceUnavailable()
            if (not self.adapter._matches(observed, row)
                    or observed.snapshot.status.value in TERMINAL_FACTS):
                raise DomainViolation("invalid_state")

    def _saved_receipt(self, verb, request, context):
        from v28.contracts import MINIMUM_ROLES
        identity = authenticate(self.registry, context, MINIMUM_ROLES[verb])
        connection = self.connection_factory()
        try:
            repository = self.repository_factory(connection)
            with repository.transaction():
                return repository.command_receipt(identity.principal, request.request_key) is not None
        finally:
            connection.close()

    def execute(self, verb, value, context):
        from v28.control.commands import ExecutionResult
        if verb not in {"dispatch_create", "dispatch_submit", "dispatch_start", "dispatch_drive",
                        "dispatch_cancel", "dispatch_reconcile", "dispatch_resume"}:
            return self.executor.execute(verb, value, context)
        with self.adapter.admission:
            try:
                request = decode_public_request(verb, value)
                if self._saved_receipt(verb, request, context):
                    return self.executor.execute(verb, value, context)
                self.preflight(verb, request, context)
                if verb in {"dispatch_reconcile", "dispatch_resume"}:
                    from v28.contracts import ApplicationRole
                    identity = authenticate(self.registry, context, ApplicationRole.COORDINATOR)
                    row, blob = self._load_authorized(request.dispatch_id, identity)
                    stored = self.adapter.load_start(row, blob)
                    connection = self.connection_factory()
                    try:
                        repository = self.repository_factory(connection)
                        with repository.transaction():
                            attempts = repository.attempts(request.dispatch_id)
                            unresolved = repository.unresolved_attempt(request.dispatch_id)
                            evidence_id = getattr(request, "operator_evidence_id", None)
                            evidence_exists = (evidence_id is not None
                                and repository.operator_evidence_exists(
                                    evidence_id, str(row["card_id"])))
                    finally:
                        connection.close()
                    if row["state"] == "created" and not attempts:
                        raise DomainViolation("invalid_state")
                    if unresolved is not None:
                        if verb == "dispatch_resume" or not evidence_exists:
                            raise DomainViolation("evidence_stale", "stale", True)
                        if not self.adapter.prior_owner_stopped(stored):
                            raise DomainViolation("dispatch_unknown", "unknown", True)
                    observed = self.adapter.reattach(stored, request.dispatch_id)
                    self._pending_observation = _PendingObservation(
                        request.request_key, observed,
                        request.operator_evidence_id if verb == "dispatch_reconcile" else None,
                        allow_establish=(row["state"] == "submitting"
                                         or any(item["kind"] == "start" for item in attempts)),
                        reconcile_attempt=(unresolved is not None and evidence_exists
                                           and self.adapter.prior_owner_stopped(stored)))
                result = self.executor.execute(verb, value, context)
            except Exception as exc:
                return self._error(verb, value.get("request_key") if isinstance(value, dict) else None, exc)
            finally:
                if verb in {"dispatch_reconcile", "dispatch_resume"}:
                    self._pending_observation = None
            if result.capability is not None:
                try:
                    self._invoke(result.capability)
                except AdapterError as exc:
                    return self._error(verb, result.envelope.request_key, exc)
            return result

    def take_observation(self, request):
        pending = self._pending_observation
        if pending is None or pending.key != request.request_key:
            raise DomainViolation("dispatch_unknown", "unknown", True)
        self._pending_observation = None
        return pending

    def _invoke(self, capability):
        row, blob = self._load(capability.dispatch_id)
        stored = self.adapter.load_start(row, blob)
        if capability.kind == "start":
            outcome = self.adapter.start(stored, capability.dispatch_id)
        elif capability.kind == "drive":
            try:
                outcome = self.adapter.drive(stored, capability.dispatch_id, row)
            except Exception as exc:
                if isinstance(exc, AdapterError) and exc.code in {"config_unknown", "invalid_args"}:
                    outcome = AdapterOutcome("not_sent", None, None, None, exc.code, "pre_invocation")
                else:
                    raise
        else:
            connection = self.connection_factory()
            try:
                repository = self.repository_factory(connection)
                with repository.transaction():
                    attempt = repository.attempt(capability.attempt_id)
            finally:
                connection.close()
            try:
                outcome = self.adapter.cancel(stored, capability.dispatch_id, attempt)
            except AdapterError as exc:
                if isinstance(exc, CancelFenceUnavailable) or exc.code in {"config_unknown", "invalid_args"}:
                    outcome = AdapterOutcome("not_sent", None, None, None,
                                             "invalid_args" if isinstance(exc, CancelFenceUnavailable) else exc.code,
                                             "pre_invocation")
                else:
                    outcome = AdapterOutcome("uncertain", None, None, "execution", None, None)
        verb = "dispatch_" + capability.kind + "_result"
        key = f"v28:dispatch:{capability.dispatch_id}:{capability.kind}:result:{capability.attempt_id}"
        self.executor.execute_internal(verb, {
            "request_key": key, "dispatch_id": capability.dispatch_id,
            "attempt_id": capability.attempt_id,
            "expected_dispatch_owner_fence": capability.owner_fence,
            "outcome": outcome.to_mapping(),
        }, capability)

    def read(self, verb, request, context):
        from v28.contracts import ApplicationRole
        if verb == "dispatch_scan":
            identity = self._identity(context, ApplicationRole.COORDINATOR)
            connection = self.connection_factory()
            try:
                repository = self.repository_factory(connection)
                with repository.transaction():
                    rows = repository.scan_dispatches(
                        None if request.after is None else request.after.updated_at,
                        None if request.after is None else request.after.dispatch_id, request.limit,
                        sorted(identity.epic_ids) if identity.epic_ids else None)
                    items = []
                    for row in rows:
                        updated = row["updated_at"]
                        updated = updated.strftime("%Y-%m-%dT%H:%M:%S.%fZ") if hasattr(updated, "strftime") else str(updated)
                        items.append({"updated_at": updated, "dispatch": quota.dispatch_record(repository, row)})
                    next_cursor = None
                    if len(rows) == request.limit:
                        last = rows[-1]
                        updated = last["updated_at"]
                        updated = updated.strftime("%Y-%m-%dT%H:%M:%S.%fZ") if hasattr(updated, "strftime") else str(updated)
                        next_cursor = {"updated_at": updated, "dispatch_id": str(last["dispatch_id"])}
                    return {"items": items, "next": next_cursor}
            finally:
                connection.close()
        identity = self._identity(context, ApplicationRole.AGENT)
        row, blob = self._load_authorized(request.dispatch_id, identity)
        stored = self.adapter.load_start(row, blob)
        return self.adapter.observe(stored, request.dispatch_id, request.cursor,
                                    request.wait_timeout_ms).to_mapping()
