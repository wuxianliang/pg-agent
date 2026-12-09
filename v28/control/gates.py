"""M3 Gate evaluation, waiver, and acceptance freshness checks."""
from __future__ import annotations

from v28.contracts import (
    AcceptanceCommand, EvidenceKind, EvidencePair, GateInput, acceptance_commands_digest,
    canonical_json_bytes, dto_digest, sha256_bytes,
)
from v28.control.ownership import DomainViolation


def _hex(value) -> str:
    return bytes(value).hex() if isinstance(value, (bytes, bytearray, memoryview)) else str(value)


def command_digest(command: AcceptanceCommand | dict) -> str:
    if isinstance(command, AcceptanceCommand):
        body = command.to_mapping()
    else:
        body = {"argv": list(command["argv"])}
    return sha256_bytes(canonical_json_bytes(body))


def build_gate_input(r, card, gate_row, workspace, evidence_rows) -> GateInput:
    spec = r.spec_revision(str(card["spec_revision_id"]))
    definition = r.gate_definition(str(gate_row["gate_definition_id"]), int(gate_row["gate_version"]))
    commands = [AcceptanceCommand(tuple(item["argv"])) for item in card["acceptance_commands"]]
    pairs = tuple(EvidencePair(str(row["evidence_id"]), _hex(row["artifact_hash"]))
                  for row in evidence_rows)
    return GateInput(
        str(card["card_id"]), int(card["revision"]), str(card["spec_revision_id"]),
        _hex(spec["content_hash"]), workspace.repo_id, workspace.base_commit,
        workspace.head_commit, acceptance_commands_digest(commands), pairs,
        str(definition["gate_definition_id"]), int(definition["version"]),
        _hex(definition["predicate_digest"]))


def _load_evidence(r, card, ordered_ids):
    rows = []
    seen = set()
    for evidence_id in ordered_ids:
        if evidence_id in seen:
            raise DomainViolation("invalid_args", "invalid")
        seen.add(evidence_id)
        row = r.evidence(evidence_id)
        if row is None or str(row["card_id"]) != str(card["card_id"]):
            raise DomainViolation("evidence_stale", "stale", True)
        if int(row["card_revision"]) != int(card["revision"]) or str(row["spec_revision_id"]) != str(card["spec_revision_id"]):
            raise DomainViolation("evidence_stale", "stale", True)
        rows.append(row)
    return rows


def _owned_repo(r, card_id: str, repo_id: str) -> bool:
    return any(str(row["repo_id"]) == repo_id for row in r.owned_paths(card_id))


def _predicate_status(r, card, definition, workspace, evidence_rows) -> str:
    predicate = definition["predicate_spec"]
    kinds = {str(row["kind"]) for row in evidence_rows}
    for kind in predicate.get("required_evidence_kinds", []):
        if str(kind) not in kinds:
            return "pending"
    if predicate.get("require_command_success"):
        required = {command_digest(item) for item in card["acceptance_commands"]}
        verified = [
            row for row in evidence_rows
            if row["command_digest"] is not None
            and str(row["base_commit"]) == workspace.base_commit
            and str(row["head_commit"]) == workspace.head_commit
            and str(row["git_head"]) == workspace.head_commit
        ]
        if any((1 if row["exit_code"] is None else int(row["exit_code"])) != 0
               and _hex(row["command_digest"]) in required for row in verified):
            return "failed"
        successful = {
            _hex(row["command_digest"]) for row in verified
            if (1 if row["exit_code"] is None else int(row["exit_code"])) == 0
        }
        if not required <= successful:
            return "pending"
    return "passed"


def evaluate_or_waive(executor, r, q, identity, actor, agent):
    verb = q.verb
    card = r.card(q.card_id)
    if card is None or not identity.can_access(str(card["epic_id"])):
        raise DomainViolation("not_found_or_denied")
    if int(card["revision"]) != q.expected_card_revision:
        raise DomainViolation("stale_revision", "stale", True)
    gate_row = None
    for row in r.required_gates(q.card_id):
        if (str(row["gate_definition_id"]) == q.gate.gate_definition_id
                and int(row["gate_version"]) == q.gate.version):
            gate_row = row
            break
    if gate_row is None:
        raise DomainViolation("not_found_or_denied")
    if not _owned_repo(r, q.card_id, q.workspace.repo_id):
        raise DomainViolation("permission_denied")
    if not executor.workspace_preflight(q.workspace):
        raise DomainViolation("evidence_stale", "stale", True)
    definition = r.gate_definition(q.gate.gate_definition_id, q.gate.version)
    if definition is None or _hex(definition["evaluator_digest"]) != getattr(executor, "gate_evaluator_digest", ""):
        raise DomainViolation("invalid_state")
    rows = _load_evidence(r, card, q.ordered_evidence_ids)
    gate_input = build_gate_input(r, card, gate_row, q.workspace, rows)
    input_digest = dto_digest(gate_input)
    status = _predicate_status(r, card, definition, q.workspace, rows)
    waiver_id = None
    if verb == "gate_waive":
        decision = r.decision(q.waiver_decision_id)
        scope = {} if decision is None else decision["scope"]
        if (decision is None or str(decision["epic_id"]) != str(card["epic_id"])
                or scope.get("operation") != "gate_waive"
                or scope.get("card_id") != q.card_id
                or scope.get("gate_definition_id") != q.gate.gate_definition_id
                or int(scope.get("gate_version", -1)) != q.gate.version
                or scope.get("input_digest") != input_digest
                or r.decision_superseded(q.waiver_decision_id)):
            raise DomainViolation("waiver_invalid")
        status = "waived"
        waiver_id = q.waiver_decision_id
    r.insert_gate_result(q.gate_result_id, q.card_id, int(card["revision"]),
                         q.gate.gate_definition_id, q.gate.version, gate_input.to_mapping(),
                         bytes.fromhex(input_digest), status, waiver_id,
                         bytes(definition["evaluator_digest"]), list(q.ordered_evidence_ids))
    result = {"gate_result_id": q.gate_result_id, "input_digest": input_digest,
              "status": status, "evidence_ids": list(q.ordered_evidence_ids)}
    return result, [("card", q.card_id, verb, {
        "gate_result_id": q.gate_result_id, "gate_definition_id": q.gate.gate_definition_id,
        "gate_version": q.gate.version, "status": status, "input_digest": input_digest})]


def satisfaction_for_acceptance(r, card, workspace, gate_result_ids):
    """Recompute every current GateInput and require an exact non-stale result."""
    commands = [AcceptanceCommand(tuple(item["argv"])) for item in card["acceptance_commands"]]
    _ = acceptance_commands_digest(commands)
    if len(set(gate_result_ids)) != len(gate_result_ids):
        raise DomainViolation("evidence_stale", "stale", True)
    used = set()
    for required in r.required_gates(str(card["card_id"])):
        matched = None
        for result_id in gate_result_ids:
            row = r.gate_result(result_id)
            if row is None or str(row["card_id"]) != str(card["card_id"]):
                continue
            if (str(row["gate_definition_id"]) == str(required["gate_definition_id"])
                    and int(row["gate_version"]) == int(required["gate_version"])):
                matched = (result_id, row)
                break
        if matched is None:
            raise DomainViolation("gate_unsatisfied")
        result_id, row = matched
        if result_id in used or int(row["card_revision"]) != int(card["revision"]):
            raise DomainViolation("evidence_stale", "stale", True)
        used.add(result_id)
        latest = r.latest_gate_result(str(card["card_id"]), str(required["gate_definition_id"]),
                                      int(required["gate_version"]), int(card["revision"]))
        if latest is None or str(latest["gate_result_id"]) != result_id:
            raise DomainViolation("evidence_stale", "stale", True)
        definition = r.gate_definition(str(required["gate_definition_id"]), int(required["gate_version"]))
        if definition is None or _hex(row["evaluator_digest"]) != _hex(definition["evaluator_digest"]):
            raise DomainViolation("evidence_stale", "stale", True)
        links = r.gate_result_evidence(result_id)
        ordered_ids = [str(item["evidence_id"]) for item in links]
        evidence_rows = _load_evidence(r, card, ordered_ids)
        current = build_gate_input(r, card, required, workspace, evidence_rows)
        if dto_digest(current) != _hex(row["input_digest"]):
            raise DomainViolation("evidence_stale", "stale", True)
        if str(row["status"]) == "passed":
            continue
        if str(row["status"]) == "waived":
            decision = r.decision(str(row["waiver_decision_id"]))
            scope = {} if decision is None else decision["scope"]
            if (decision is not None and str(decision["epic_id"]) == str(card["epic_id"])
                    and scope.get("operation") == "gate_waive"
                    and scope.get("card_id") == str(card["card_id"])
                    and scope.get("gate_definition_id") == str(required["gate_definition_id"])
                    and int(scope.get("gate_version", -1)) == int(required["gate_version"])
                    and scope.get("input_digest") == _hex(row["input_digest"])
                    and not r.decision_superseded(str(row["waiver_decision_id"]))):
                continue
        raise DomainViolation("gate_unsatisfied")
    return list(gate_result_ids)
