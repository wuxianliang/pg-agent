"""M3 positive Card lifecycle transitions."""
from __future__ import annotations

from v28.contracts import EvidenceKind
from v28.control.gates import satisfaction_for_acceptance
from v28.control.ownership import DomainViolation, lock_card_and_claim
from v28.control.quiescence import evaluate_quiescence


def _event(kind, aggregate_type, aggregate_id, **payload):
    return (aggregate_type, aggregate_id, kind, payload)


def _card_result(row):
    return {"card_id": str(row["card_id"]), "epic_id": str(row["epic_id"]),
            "revision": int(row["revision"]), "status": str(row["status"])}


def _context(ex, r, card_id, identity):
    visible = r.card_snapshot(card_id)
    if visible is None or not identity.can_access(str(visible["epic_id"])):
        raise DomainViolation("not_found_or_denied")
    for repo_id in sorted({str(row["repo_id"]) for row in r.owned_paths(card_id)}):
        r.lock_repo_authority(repo_id)
    epic = r.epic(str(visible["epic_id"]))
    if epic is None or not identity.can_access(str(epic["epic_id"])):
        raise DomainViolation("not_found_or_denied")
    card = r.card(card_id)
    if card is None:
        raise DomainViolation("not_found_or_denied")
    if epic["status"] != "active":
        raise DomainViolation("epic_not_active")
    return card, epic


def _finish_claim_release(r, card_id, claim):
    r.update_claim_state(str(claim["claim_id"]), int(claim["claim_epoch"]), "released")
    r.delete_claim_path_claims(card_id, str(claim["claim_id"]), int(claim["claim_epoch"]))


def submit(ex, r, q, identity, actor, agent):
    card, epic = _context(ex, r, q.card_id, identity)
    card, claim = lock_card_and_claim(r, q.card_id, q.expected_card_revision,
        q.claim_id, q.expected_claim_epoch, actor=actor, agent=agent, now=r.database_time())
    if card["status"] not in {"claimed", "in_progress"}:
        raise DomainViolation("invalid_state")
    if not q.evidence_ids:
        raise DomainViolation("evidence_stale", "stale", True)
    rows = r.evidence_many(list(q.evidence_ids))
    if len(rows) != len(set(q.evidence_ids)):
        raise DomainViolation("evidence_stale", "stale", True)
    for row in rows:
        if (str(row["card_id"]) != q.card_id or int(row["card_revision"]) != int(card["revision"])
                or str(row["spec_revision_id"]) != str(card["spec_revision_id"])):
            raise DomainViolation("evidence_stale", "stale", True)
    if not r.update_card(q.card_id, q.expected_card_revision, "review", q.claim_id):
        raise DomainViolation("stale_revision", "stale", True)
    result = _card_result(r.card_snapshot(q.card_id))
    return result, [_event("card_submit", "card", q.card_id,
        revision=result["revision"], evidence_ids=list(q.evidence_ids))]


def reject(ex, r, q, identity, actor, agent):
    card, epic = _context(ex, r, q.card_id, identity)
    card, claim = lock_card_and_claim(r, q.card_id, q.expected_card_revision,
        q.claim_id, q.expected_claim_epoch, actor=actor, agent=agent, now=r.database_time(),
        require_owner=False)
    if card["status"] != "review":
        raise DomainViolation("invalid_state")
    r.update_card(q.card_id, q.expected_card_revision, "in_progress", q.claim_id)
    result = _card_result(r.card_snapshot(q.card_id))
    result.update({"claim_id": q.claim_id, "claim_epoch": q.expected_claim_epoch})
    return result, [_event("card_reject", "card", q.card_id,
        revision=result["revision"], reason=q.reason, claim_id=q.claim_id,
        claim_epoch=q.expected_claim_epoch)]


def release_or_accept(ex, r, q, identity, actor, agent):
    card, epic = _context(ex, r, q.card_id, identity)
    card, claim = lock_card_and_claim(r, q.card_id, q.expected_card_revision,
        q.claim_id, q.expected_claim_epoch, actor=actor, agent=agent,
        now=r.database_time(), require_owner=q.verb != "card_accept")
    if q.verb == "card_release":
        if card["status"] not in {"claimed", "in_progress"}:
            raise DomainViolation("invalid_state")
        evidence = evaluate_quiescence(r, card=card, claim=claim,
            evidence_id=q.quiescence_evidence_id, transfer_id=None,
            authority=getattr(ex, "_proof_authority", None), require_closed=False)
        _finish_claim_release(r, q.card_id, claim)
        r.update_card(q.card_id, q.expected_card_revision, "ready", None)
        revision = int(r.card_snapshot(q.card_id)["revision"])
        result = {"card_id": q.card_id, "released_claim_id": q.claim_id,
                  "claim_epoch": q.expected_claim_epoch, "card_revision": revision}
        return result, [_event("card_release", "card", q.card_id,
            revision=revision, claim_id=q.claim_id, claim_epoch=q.expected_claim_epoch,
            quiescence_evidence_id=q.quiescence_evidence_id)]
    if card["status"] != "review":
        raise DomainViolation("invalid_state")
    if not ex.workspace_preflight(q.workspace):
        raise DomainViolation("evidence_stale", "stale", True)
    if not _owned_repo(r, q.card_id, q.workspace.repo_id):
        raise DomainViolation("permission_denied")
    satisfaction_for_acceptance(r, card, q.workspace, list(q.gate_result_ids))
    evaluate_quiescence(r, card=card, claim=claim,
        evidence_id=q.quiescence_evidence_id, transfer_id=None,
        authority=getattr(ex, "_proof_authority", None), require_closed=True)
    _finish_claim_release(r, q.card_id, claim)
    r.update_card(q.card_id, q.expected_card_revision, "done", None)
    row = r.card_snapshot(q.card_id)
    result = {"card_id": q.card_id, "epic_id": str(row["epic_id"]),
              "revision": int(row["revision"]), "status": "done",
              "released_claim_id": q.claim_id, "released_claim_epoch": q.expected_claim_epoch,
              "gate_result_ids": list(q.gate_result_ids),
              "quiescence_evidence_id": q.quiescence_evidence_id}
    return result, [_event("card_accept", "card", q.card_id, revision=result["revision"],
        claim_id=q.claim_id, claim_epoch=q.expected_claim_epoch,
        gate_result_ids=list(q.gate_result_ids), quiescence_evidence_id=q.quiescence_evidence_id)]


def _owned_repo(r, card_id, repo_id):
    return any(str(row["repo_id"]) == repo_id for row in r.owned_paths(card_id))


def block(ex, r, q, identity, actor, agent):
    if not q.release_claim:
        from v28.control.commands import _card_block
        return _card_block(ex, r, q, identity, actor, agent)
    card, epic = _context(ex, r, q.card_id, identity)
    card, claim = lock_card_and_claim(r, q.card_id, q.expected_card_revision,
        q.claim_id, q.expected_claim_epoch, actor=actor, agent=agent, now=r.database_time())
    if card["status"] not in {"claimed", "in_progress", "review"}:
        raise DomainViolation("invalid_state")
    if q.quiescence_evidence_id is None:
        raise DomainViolation("quiescence_required")
    evaluate_quiescence(r, card=card, claim=claim, evidence_id=q.quiescence_evidence_id,
        transfer_id=None, authority=getattr(ex, "_proof_authority", None), require_closed=False)
    _finish_claim_release(r, q.card_id, claim)
    r.update_card(q.card_id, q.expected_card_revision, "blocked", None)
    result = _card_result(r.card_snapshot(q.card_id))
    result["claim_retained"] = False
    return result, [_event("card_block", "card", q.card_id, revision=result["revision"],
        reason=q.reason, claim_retained=False)]


def reclaim_begin(ex, r, q, identity, actor, agent):
    card, epic = _context(ex, r, q.card_id, identity)
    claim = r.current_claim(q.card_id)
    if claim is None or str(claim["claim_id"]) != q.old_claim_id or int(claim["claim_epoch"]) != q.expected_claim_epoch:
        raise DomainViolation("stale_epoch", "stale", True)
    if int(card["revision"]) != q.expected_card_revision:
        raise DomainViolation("stale_revision", "stale", True)
    if card["status"] not in {"claimed", "in_progress"} or r.open_transfer(q.card_id) is not None:
        raise DomainViolation("invalid_state")
    target = ex._registry.resolve_agent(q.new_owner_agent, epic_id=str(card["epic_id"]))
    if not ex._registry.may_assign(identity, target, epic_id=str(card["epic_id"])):
        raise DomainViolation("permission_denied")
    captured = [str(row["dispatch_id"]) for row in r.dispatches_for_claim(
        q.card_id, q.old_claim_id, q.expected_claim_epoch)]
    lease_ms = 30000 if q.lease_ms is None else q.lease_ms
    r.insert_transfer(q.transfer_id, q.card_id, q.old_claim_id, q.expected_claim_epoch,
        q.new_claim_id, target.principal, q.new_owner_agent, actor, lease_ms, captured)
    r.fence_claim_dispatches(q.card_id, q.old_claim_id, q.expected_claim_epoch)
    r.update_claim_state(q.old_claim_id, q.expected_claim_epoch, "quiescing")
    if not r.update_card(q.card_id, q.expected_card_revision, "blocked", q.old_claim_id):
        raise DomainViolation("stale_revision", "stale", True)
    revision = int(r.card_snapshot(q.card_id)["revision"])
    result = {"transfer_id": q.transfer_id, "state": "quiescing",
              "captured_dispatch_ids": captured, "card_revision": revision}
    return result, [_event("card_reclaim_begin", "card", q.card_id,
        transfer_id=q.transfer_id, old_claim_id=q.old_claim_id, new_claim_id=q.new_claim_id)]


def reclaim_finish(ex, r, q, identity, actor, agent):
    card, epic = _context(ex, r, q.card_id, identity)
    if int(card["revision"]) != q.expected_card_revision:
        raise DomainViolation("stale_revision", "stale", True)
    transfer = r.open_transfer(q.card_id)
    if transfer is None or str(transfer["transfer_id"]) != q.transfer_id:
        raise DomainViolation("not_found_or_denied")
    if int(transfer["old_claim_epoch"]) != q.expected_claim_epoch or card["status"] != "blocked":
        raise DomainViolation("stale_epoch", "stale", True)
    target = ex._registry.resolve_agent(str(transfer["new_owner_agent"]), epic_id=str(card["epic_id"]))
    if (str(target.principal) != str(transfer["new_owner_principal"])
            or not ex._registry.may_assign(identity, target, epic_id=str(card["epic_id"]))):
        raise DomainViolation("permission_denied")
    old_claim = {"claim_id": transfer["old_claim_id"], "claim_epoch": transfer["old_claim_epoch"]}
    evaluate_quiescence(r, card=card, claim=old_claim, evidence_id=q.quiescence_evidence_id,
        transfer_id=q.transfer_id, authority=getattr(ex, "_proof_authority", None), require_closed=False)
    epoch = r.next_claim_epoch(q.card_id)
    if epoch != q.expected_claim_epoch + 1:
        raise DomainViolation("stale_epoch", "stale", True)
    lease_ms = int(transfer["lease_ms"])
    # The one-live-Claim index requires releasing the old fence before inserting
    # the replacement; both writes remain in the same transaction.
    r.update_claim_state(str(transfer["old_claim_id"]), int(transfer["old_claim_epoch"]), "released")
    r.insert_claim_with_lease(str(transfer["new_claim_id"]), q.card_id,
        int(card["revision"]), str(transfer["new_owner_principal"]),
        str(transfer["new_owner_agent"]), epoch, lease_ms)
    new_claim = r.claim(str(transfer["new_claim_id"]))
    r.rebind_path_claims(q.card_id, str(transfer["old_claim_id"]), int(transfer["old_claim_epoch"]),
        str(transfer["new_claim_id"]), epoch, new_claim["lease_expires_at"])
    if not r.complete_transfer(q.transfer_id, q.quiescence_evidence_id):
        raise DomainViolation("stale_epoch", "stale", True)
    if not r.update_card(q.card_id, q.expected_card_revision, "claimed", str(transfer["new_claim_id"])):
        raise DomainViolation("stale_revision", "stale", True)
    row = r.card_snapshot(q.card_id)
    result = {"transfer_id": q.transfer_id, "state": "completed",
              "claim_id": str(transfer["new_claim_id"]), "claim_epoch": epoch,
              "lease_expires_at": new_claim["lease_expires_at"].strftime("%Y-%m-%dT%H:%M:%S.%fZ"),
              "card_revision": int(row["revision"])}
    return result, [_event("card_reclaim_finish", "card", q.card_id,
        transfer_id=q.transfer_id, claim_id=str(transfer["new_claim_id"]), claim_epoch=epoch)]


def _validate_drop_decision(r, card, decision_id, operation):
    decision = r.decision(decision_id)
    scope = {} if decision is None else decision["scope"]
    if (decision is None or str(decision["epic_id"]) != str(card["epic_id"])
            or scope.get("operation") != operation or scope.get("card_id") != str(card["card_id"])):
        raise DomainViolation("permission_denied")
    return decision


def drop_or_move(ex, r, q, identity, actor, agent):
    card, epic = _context(ex, r, q.card_id, identity)
    if int(card["revision"]) != q.expected_card_revision:
        raise DomainViolation("stale_revision", "stale", True)
    if card["status"] not in {"proposed", "ready", "blocked", "deferred"}:
        raise DomainViolation("invalid_state")
    if r.open_transfer(q.card_id) is not None:
        raise DomainViolation("invalid_state")
    _validate_drop_decision(r, card, q.decision_id, q.verb)
    claim = r.current_claim(q.card_id)
    if claim is not None:
        if q.claim_id is None or str(claim["claim_id"]) != q.claim_id or int(claim["claim_epoch"]) != q.expected_claim_epoch:
            raise DomainViolation("stale_epoch", "stale", True)
        if q.quiescence_evidence_id is None:
            raise DomainViolation("quiescence_required")
        evaluate_quiescence(r, card=card, claim=claim, evidence_id=q.quiescence_evidence_id,
            transfer_id=None, authority=getattr(ex, "_proof_authority", None), require_closed=False)
        _finish_claim_release(r, q.card_id, claim)
    elif q.claim_id is not None:
        raise DomainViolation("stale_epoch", "stale", True)
    elif r.card_has_blocking_debt(q.card_id):
        raise DomainViolation("quiescence_required")
    if q.verb == "card_drop":
        if not r.update_card(q.card_id, q.expected_card_revision, "dropped", None):
            raise DomainViolation("stale_revision", "stale", True)
        result = _card_result(r.card_snapshot(q.card_id))
        return result, [_event("card_drop", "card", q.card_id,
            revision=result["revision"], reason=q.reason, decision_id=q.decision_id)]
    target_epic = r.epic(q.target_epic_id)
    if target_epic is None or target_epic["status"] != "active":
        raise DomainViolation("epic_not_active")
    if q.target_epic_id == str(card["epic_id"]) or not identity.can_access(q.target_epic_id):
        raise DomainViolation("permission_denied")
    if int(epic["revision"]) != q.expected_source_epic_revision or int(target_epic["revision"]) != q.expected_target_epic_revision:
        raise DomainViolation("stale_revision", "stale", True)
    spec = r.spec_revision(q.target_spec_revision_id)
    if spec is None or str(spec["epic_id"]) != q.target_epic_id:
        raise DomainViolation("not_found_or_denied")
    if r.spec_approval(q.target_spec_revision_id) is None:
        raise DomainViolation("invalid_state")
    r.insert_card(q.target_card_id, q.target_epic_id, q.target_spec_revision_id,
        str(card["title"]), card["acceptance_commands"], stage=card["stage"], lane=card["lane"],
        kind=card["kind"], severity=card["severity"], priority=int(card["priority"]))
    for path in r.owned_paths(q.card_id):
        if r.conflicting_path_claim(str(path["repo_id"]), str(path["normalized_path"]), str(path["path_kind"])):
            raise DomainViolation("path_conflict", "conflict")
        r.insert_owned_path(q.target_card_id, str(path["repo_id"]), str(path["normalized_path"]), str(path["path_kind"]))
    for gate in r.required_gates(q.card_id):
        r.insert_required_gate(q.target_card_id, str(gate["gate_definition_id"]), int(gate["gate_version"]))
    r.insert_card_move(q.move_id, q.card_id, q.target_card_id, str(card["epic_id"]),
        q.target_epic_id, q.target_spec_revision_id, q.decision_id, q.reason, actor)
    if not r.update_card(q.card_id, q.expected_card_revision, "moved", None):
        raise DomainViolation("stale_revision", "stale", True)
    if not r.update_epic(str(card["epic_id"]), q.expected_source_epic_revision, epic["status"]):
        raise DomainViolation("stale_revision", "stale", True)
    if not r.update_epic(q.target_epic_id, q.expected_target_epic_revision, target_epic["status"]):
        raise DomainViolation("stale_revision", "stale", True)
    source = r.card_snapshot(q.card_id)
    target = r.card_snapshot(q.target_card_id)
    result = {"move_id": q.move_id, "source_card_id": q.card_id,
              "target_card_id": q.target_card_id, "source_revision": int(source["revision"]),
              "target_revision": int(target["revision"])}
    return result, [_event("card_move", "card", q.card_id,
        move_id=q.move_id, target_card_id=q.target_card_id, decision_id=q.decision_id),
        _event("card_move_target", "card", q.target_card_id,
        move_id=q.move_id, source_card_id=q.card_id, decision_id=q.decision_id)]
