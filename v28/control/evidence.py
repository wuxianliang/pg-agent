"""M3 public Evidence attachment.

Evidence rows are append-only and revision fenced.  Command/test facts are
closed DTO facts plus deployment attestation; this module never runs commands
or talks to Git/provider/network.
"""
from __future__ import annotations

from v28.contracts import ApplicationRole, EvidenceKind, Workspace, canonical_json_bytes, sha256_bytes
from v28.control.ownership import DomainViolation
from v28.control.quiescence import validate_quiescence_payload


def _hex(value) -> str:
    return bytes(value).hex() if isinstance(value, (bytes, bytearray, memoryview)) else str(value)


def _attestation_verify(executor, repo_id: str, workspace) -> bool:
    attestation = getattr(executor, "eligibility_attestation", None)
    verifier = getattr(attestation, "workspace_verifier", None)
    if verifier is None:
        return False
    try:
        return bool(verifier(workspace.repo_id, workspace.worktree_ref,
                             workspace.base_commit, workspace.head_commit))
    except Exception:
        return False


def _validate_provenance(r, evidence, card):
    dispatch_id = evidence.producer_dispatch_id
    run_id = evidence.producer_run_id
    effect_id = evidence.producer_effect_id
    if dispatch_id is None and run_id is None and effect_id is None:
        return
    if dispatch_id is None or run_id is None:
        raise DomainViolation("evidence_stale", "stale", True)
    dispatch = r.dispatch(dispatch_id)
    receipt = r.execution_receipt(dispatch_id)
    if (dispatch is None or receipt is None or str(dispatch["card_id"]) != str(card["card_id"])
            or str(dispatch["run_id"]) != run_id or str(receipt["run_id"]) != run_id):
        raise DomainViolation("evidence_stale", "stale", True)
    if effect_id is not None:
        reservation = r.reservation_for_dispatch(dispatch_id)
        if reservation is None or not r.quota_effect_exists(str(reservation["reservation_id"]), effect_id):
            raise DomainViolation("evidence_stale", "stale", True)


def evidence_attach(executor, r, q, identity, actor, agent):
    card = r.card(q.evidence.card_id)
    if card is None or not identity.can_access(str(card["epic_id"])):
        raise DomainViolation("not_found_or_denied")
    if q.claim_id is None and identity.role is ApplicationRole.AGENT:
        raise DomainViolation("permission_denied")
    if int(card["revision"]) != q.expected_card_revision:
        raise DomainViolation("stale_revision", "stale", True)
    epic = r.epic(str(card["epic_id"]))
    if epic is None or epic["status"] != "active":
        raise DomainViolation("epic_not_active")
    if str(card["epic_id"]) != str(epic["epic_id"]):
        raise DomainViolation("not_found_or_denied")
    spec = r.spec_revision(str(card["spec_revision_id"]))
    if spec is None:
        raise DomainViolation("evidence_stale", "stale", True)
    if q.claim_id is not None:
        claim = r.current_claim(q.evidence.card_id)
        if (claim is None or str(claim["claim_id"]) != q.claim_id
                or int(claim["claim_epoch"]) != q.expected_claim_epoch
                or str(claim["owner_principal"]) != identity.principal
                or str(claim["owner_agent"]) not in identity.agents):
            raise DomainViolation("stale_epoch", "stale", True)
        if str(claim["state"]) != "active":
            raise DomainViolation("stale_epoch", "stale", True)
        if str(claim["owner_principal"]) != identity.principal:
            raise DomainViolation("permission_denied")
    evidence = q.evidence
    if evidence.kind in {EvidenceKind.COMMAND, EvidenceKind.TEST}:
        owned = r.owned_paths(str(card["card_id"]))
        if not any(str(row["repo_id"]) == evidence.worktree_ref for row in owned) and evidence.worktree_ref is None:
            raise DomainViolation("permission_denied")
        workspace = Workspace(evidence.worktree_ref, evidence.worktree_ref,
                              evidence.base_commit, evidence.head_commit)
        if not executor.workspace_preflight(workspace):
            raise DomainViolation("evidence_stale", "stale", True)
    _validate_provenance(r, evidence, card)
    artifact_hash = bytes.fromhex(evidence.artifact_hash)
    if evidence.external_uri is None:
        blob_hash = bytes.fromhex(evidence.artifact_blob_hash)
        if evidence.kind is EvidenceKind.QUIESCENCE:
            body = evidence.quiescence_payload.to_mapping()
            del body["content_hash"]
            blob = canonical_json_bytes(body)
            if sha256_bytes(blob) != evidence.quiescence_payload.content_hash:
                raise DomainViolation("evidence_stale", "stale", True)
            if evidence.artifact_hash != evidence.quiescence_payload.content_hash or sha256_bytes(blob) != evidence.artifact_hash:
                raise DomainViolation("evidence_stale", "stale", True)
            existing = r.artifact(blob_hash)
            if existing is None:
                r.insert_artifact(blob_hash, "application/json", blob)
            elif bytes(existing["bytes"]) != blob:
                raise DomainViolation("artifact_hash_mismatch")
        else:
            existing = r.artifact(blob_hash)
            if existing is None:
                raise DomainViolation("artifact_hash_mismatch")
            if _hex(existing["artifact_hash"]) != evidence.artifact_hash:
                raise DomainViolation("artifact_hash_mismatch")
    if evidence.kind is EvidenceKind.QUIESCENCE:
        payload = evidence.quiescence_payload
        if payload.card_id != str(card["card_id"]) or payload.card_revision != int(card["revision"]):
            raise DomainViolation("evidence_stale", "stale", True)
        claim = r.current_claim(str(card["card_id"]))
        # During positive reclaim the replacement Claim is current, while the
        # payload still names the old Claim/epoch being quiesced.  Exactness is
        # enforced by the shared evaluator after insertion as well.
        if payload.transfer_id is None and (claim is None or str(claim["claim_id"]) != payload.claim_id
                or int(claim["claim_epoch"]) != payload.claim_epoch):
            raise DomainViolation("stale_epoch", "stale", True)
        if payload.producer_principal != identity.principal or payload.producer_agent not in identity.agents:
            raise DomainViolation("permission_denied")
        if payload.issued_at > r.database_time():
            raise DomainViolation("evidence_stale", "stale", True)
        # Corroborate every proof row now, before the reference becomes usable.
        claim_for_eval = claim
        if payload.transfer_id is not None:
            transfer = r.transfer(payload.transfer_id)
            if transfer is None:
                raise DomainViolation("evidence_stale", "stale", True)
            claim_for_eval = {
                "claim_id": transfer["old_claim_id"],
                "claim_epoch": transfer["old_claim_epoch"],
            }
        validate_quiescence_payload(r, payload, card=card, claim=claim_for_eval,
                                    transfer_id=payload.transfer_id,
                                    authority=getattr(executor, "_proof_authority", None),
                                    require_closed=False)
    r.insert_evidence(
        evidence.evidence_id, str(card["epic_id"]), evidence.card_id, int(card["revision"]),
        str(card["spec_revision_id"]), evidence.kind.value, artifact_hash,
        None if evidence.artifact_blob_hash is None else bytes.fromhex(evidence.artifact_blob_hash),
        evidence.external_uri, identity.principal,
        sorted(identity.agents)[0], evidence.producer_dispatch_id, evidence.producer_run_id,
        evidence.producer_effect_id,
        None if evidence.command_digest is None else bytes.fromhex(evidence.command_digest),
        evidence.worktree_ref, evidence.base_commit, evidence.head_commit,
        evidence.exit_code,
        None if evidence.output_hash is None else bytes.fromhex(evidence.output_hash),
        None if evidence.quiescence_payload is None else evidence.quiescence_payload.to_mapping(),
        evidence.git_head)
    result = {"evidence_id": evidence.evidence_id, "artifact_hash": evidence.artifact_hash,
              "fresh": True}
    return result, [("card", evidence.card_id, "evidence_attached", {
        "evidence_id": evidence.evidence_id, "kind": evidence.kind.value,
        "artifact_hash": evidence.artifact_hash})]
