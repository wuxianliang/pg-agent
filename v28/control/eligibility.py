"""Pure dispatch eligibility projection; this module never reserves or writes."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from v28.contracts import ApplicationRole, EvaluateDispatchRequest, EvidenceKind
from v28.control.ownership import AuthenticatedContext, AuthorizationError, authenticate, owned_path_specs
from v28.domain.state_machine import EligibilityInput, evaluate_dispatch as evaluate_pure
from v28.storage.repository import Repository


@dataclass(frozen=True, slots=True)
class EligibilityAttestation:
    available_capabilities: frozenset[str]
    healthy: bool = True
    workspace_verifier: Callable[[str, str, str, str], bool] | None = None

    def __post_init__(self):
        object.__setattr__(self, "available_capabilities", frozenset(self.available_capabilities))
        if type(self.healthy) is not bool:
            raise ValueError("healthy")


def _ineligible(request: EvaluateDispatchRequest, code: str) -> dict:
    return {"eligible": False, "reason_code": code, "selected_card": None,
            "required_capabilities": list(request.required_capabilities),
            "reservation_amount": 0, "expected_evidence": [], "next_action": "none"}


def evaluate_from_repository(repository: Repository, request: EvaluateDispatchRequest,
                             context: AuthenticatedContext, registry,
                             attestation: EligibilityAttestation) -> dict:
    """Read a snapshot, close its transaction, then evaluate with host facts.

    The paused fast path performs only the joined Epic-status read.  The
    workspace verifier is external host attestation and is never called while a
    V28 database transaction is open.
    """
    identity = authenticate(registry, context, ApplicationRole.AGENT)
    epic_ref = repository.epic_status_for_card(request.card_id)
    if epic_ref is None or not identity.can_access(str(epic_ref["epic_id"])):
        raise AuthorizationError("not_found_or_denied")
    if epic_ref["status"] == "paused":
        return _ineligible(request, "epic_paused")
    if epic_ref["status"] != "active":
        return _ineligible(request, "epic_not_active")

    with repository.transaction():
        card = repository.card_snapshot(request.card_id)
        epic = repository.epic_snapshot(str(card["epic_id"]))
        claim = repository.current_claim_snapshot(request.card_id)
        if claim is not None and (str(claim["owner_principal"]) != identity.principal
                                  or claim["owner_agent"] != context.agent):
            owner_denied = True
        else:
            owner_denied = False
        paths = owned_path_specs(repository.owned_paths(request.card_id))
        path_rows = repository.path_claims(request.card_id)
        spec_approved = repository.spec_approval(str(card["spec_revision_id"])) is not None
        gate_eligible = True
        expected: set[EvidenceKind] = set()
        for binding in repository.required_gates(request.card_id):
            definition = repository.gate_definition(str(binding["gate_definition_id"]),
                                                    int(binding["gate_version"]))
            if definition is None:
                gate_eligible = False
                continue
            predicate = definition["predicate_spec"]
            expected.update(EvidenceKind(item) for item in predicate.get("required_evidence_kinds", []))
        active = repository.active_intent(request.card_id) is not None
        quota_used = repository.quota_used_units(str(card["epic_id"]))
        quota_limit = repository.quota_limit_units(str(card["epic_id"]))
        now = repository.database_time()
        if claim is None:
            paths_clear = False
        else:
            held = {(str(row["repo_id"]), row["normalized_path"]): row for row in path_rows
                    if str(row["claim_id"]) == str(claim["claim_id"])
                    and int(row["claim_epoch"]) == int(claim["claim_epoch"])
                    and _time(row["expires_at"]) > now}
            paths_clear = bool(paths) and any(path.repo_id == request.workspace.repo_id for path in paths)
            paths_clear = paths_clear and all((path.repo_id, path.path) in held for path in paths)
        snapshot = {
            "card": card, "epic": epic, "claim": claim, "owner_denied": owner_denied,
            "paths_clear": paths_clear, "spec_approved": spec_approved,
            "gate_eligible": gate_eligible, "expected": expected, "active": active,
            "quota_used": quota_used, "quota_limit": quota_limit, "now": now,
        }

    # No V28 transaction is open beyond this point.  Quota is intentionally not
    # short-circuited here: the pure predicate checks it last, after access,
    # Epic/Card/Claim, Spec/Gate, paths, workspace, capabilities, health, and
    # active-intent.  A missing policy is represented as zero available units,
    # which is safe for the predicate's nonnegative integer contract.
    if snapshot["owner_denied"]:
        return _ineligible(request, "permission_denied")
    workspace_verified = False
    if attestation.workspace_verifier is not None:
        workspace_verified = bool(attestation.workspace_verifier(
            request.workspace.repo_id, request.workspace.worktree_ref,
            request.workspace.base_commit, request.workspace.head_commit))
    card, epic, claim = snapshot["card"], snapshot["epic"], snapshot["claim"]
    value = EligibilityInput(
        card_id=request.card_id,
        expected_card_revision=int(card["revision"]), actual_card_revision=int(card["revision"]),
        epic_state=str(epic["status"]), expected_epic_revision=int(epic["revision"]),
        actual_epic_revision=int(epic["revision"]), card_state=str(card["status"]),
        claim_state=None if claim is None else str(claim["state"]),
        claim_epoch=None if claim is None else int(claim["claim_epoch"]),
        expected_claim_epoch=None if claim is None else int(claim["claim_epoch"]),
        lease_expires_at=None if claim is None else _time(claim["lease_expires_at"]),
        now=snapshot["now"], spec_approved=snapshot["spec_approved"],
        gate_eligible=snapshot["gate_eligible"], paths_clear=snapshot["paths_clear"],
        workspace_verified=workspace_verified,
        required_capabilities=request.required_capabilities,
        available_capabilities=tuple(sorted(attestation.available_capabilities)),
        healthy=attestation.healthy, active_intent=snapshot["active"],
        quota_limit_units=max(snapshot["quota_limit"], 0), quota_used_units=snapshot["quota_used"],
        required_evidence_kinds=tuple(sorted(snapshot["expected"], key=lambda item: item.value)),
    )
    return evaluate_pure(value).to_mapping()


def _time(value) -> str:
    return value.strftime("%Y-%m-%dT%H:%M:%S.%fZ") if hasattr(value, "strftime") else str(value)
