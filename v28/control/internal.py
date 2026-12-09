"""Internal M3 trusted receipts."""
from __future__ import annotations

from v28.control.ownership import DomainViolation
from v28.control.quiescence import record_debt_proof


def m3_internal_handler(executor, verb, request, repository, invocation=None):
    if verb == "debt_proof_record":
        return record_debt_proof(verb, request, repository,
                                 getattr(executor, "_proof_authority", None))
    if verb == "export_eos_result":
        receipt = repository.export_receipt(request.export_id)
        if (receipt is None or str(receipt["epic_id"]) != request.epic_id
                or str(receipt["target_repo"]) != request.target_repo
                or str(receipt["target_worktree"]) != request.target_worktree
                or bytes(receipt["content_hash"]).hex() != request.content_hash):
            raise DomainViolation("evidence_stale", "stale", True)
        publisher = getattr(executor, "export_publisher", None)
        if publisher is None or not publisher.verify(
                target_repo=request.target_repo, target_worktree=request.target_worktree,
                epic_id=request.epic_id, content_hash=request.content_hash):
            raise DomainViolation("evidence_stale", "stale", True)
        result = {"export_id": request.export_id, "epic_id": request.epic_id,
                  "epic_revision": int(receipt["epic_revision"]),
                  "export_revision": int(receipt["export_revision"]),
                  "event_watermark": int(receipt["event_watermark"]),
                  "content_hash": request.content_hash,
                  "target_ref": f"_eos/epic-{request.epic_id}.md"}
        return result, [("epic", request.epic_id, "export_eos_result", {
            "export_id": request.export_id, "export_revision": int(receipt["export_revision"]),
            "content_hash": request.content_hash})]
    raise DomainViolation("milestone_unavailable")
