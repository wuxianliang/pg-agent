"""V28 public command executor and M1 setup/ownership transactions.

The executor owns receipt locking, post-lock replay, savepoint isolation,
unique-conflict recovery, and event/receipt atomicity.  Domain handlers use only
fixed Repository methods.  M2/M3 verbs fail closed; no external IO occurs here.
"""
from __future__ import annotations

import hashlib
import json
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Callable, Mapping

from v28.contracts import (
    ApplicationRole, CardState, ClaimState, Disposition, EpicState, ErrorCode,
    GateDefinitionCreateRequest, INTERNAL_PRINCIPAL, MAX_BLOB_BYTES,
    EvidenceKind, Workspace,
    MINIMUM_ROLES, PUBLIC_REQUEST_TYPES, READ_VERBS, WireEnvelope,
    ArtifactVerifyRequest, EvaluateDispatchRequest, INTERNAL_REQUEST_TYPES,
    canonical_json_bytes, canonical_write_bytes, canonical_write_digest, decode_bytes,
    decode_public_request, sha256_bytes, thaw_json, validate_result,
)
from v28.control.ownership import (
    AuthenticatedContext, AuthorizationError, DomainViolation, OwnershipViolation,
    authenticate, database_now, lock_card_and_claim, owned_path_specs,
)
from v28.storage.repository import Repository

BUILTIN_GATE_EVALUATOR_DIGEST = sha256_bytes(
    b'{"v":1,"evaluator":"v28-builtin-gate-v1"}')
_RETRYABLE = {
    "stale_revision", "stale_epoch", "stale_owner_fence", "stale_run_fence",
    "evidence_stale", "cursor_stale", "dispatch_in_flight",
    "cancel_fence_unavailable", "config_unknown", "session_missing", "unknown",
    "quiescence_required",
}


@dataclass(frozen=True, slots=True)
class ExecutionResult:
    envelope: WireEnvelope
    committed: bool
    capability: object | None = None


@dataclass(frozen=True, slots=True)
class InvocationCapability:
    """Same-process authority created only by an acknowledged first commit."""
    dispatch_id: str
    attempt_id: str
    kind: str
    owner_fence: int
    incarnation_id: str
    actor_principal: str = ""


class CommandExecutor:
    def __init__(self, connection_factory: Callable[[], object], registry,
                 *, repository_factory=Repository,
                 before_commit: Callable[[], None] | None = None,
                 after_commit: Callable[[], None] | None = None):
        if not callable(connection_factory):
            raise TypeError("connection_factory required")
        self._connection_factory = connection_factory
        self._registry = registry
        self._repository_factory = repository_factory
        self._before_commit = before_commit
        self._after_commit = after_commit
        self.dispatch_reader = None
        self.dispatch_writer = None
        self.internal_authority = None
        self.internal_handler = None
        self.gate_evaluator_digest = BUILTIN_GATE_EVALUATOR_DIGEST
        self.export_publisher = None
        self._proof_authority = None
        self._workspace_preflight = ContextVar(f"v28-workspace-{id(self)}", default=None)

    def execute(self, verb: str, value: Mapping, context: AuthenticatedContext) -> ExecutionResult:
        if verb not in PUBLIC_REQUEST_TYPES:
            return ExecutionResult(self._envelope(verb, None, False, "invalid", "invalid_args"), False)
        try:
            request = decode_public_request(verb, value)
        except ValueError as exc:
            code = "artifact_hash_mismatch" if "artifact_hash_mismatch" in str(exc) else "invalid_args"
            if "artifact_too_large" in str(exc):
                code = "artifact_too_large"
            return ExecutionResult(self._envelope(verb, self._key(value), False, "invalid", code), False)
        try:
            self._admit(verb, request, context)
        except AuthorizationError as exc:
            return ExecutionResult(self._envelope(verb, self._key(value), False,
                                  "rejected" if exc.code != "invalid_args" else "invalid", exc.code), False)
        if verb in READ_VERBS:
            return self._read(verb, request, context)
        token = None
        workspace = None
        if verb in {"gate_evaluate", "gate_waive", "card_accept"}:
            workspace = request.workspace
        elif verb == "evidence_attach" and request.evidence.kind in {EvidenceKind.COMMAND, EvidenceKind.TEST}:
            evidence = request.evidence
            workspace = Workspace(evidence.worktree_ref, evidence.worktree_ref,
                                  evidence.base_commit, evidence.head_commit)
        if workspace is not None:
            principal = authenticate(self._registry, context, MINIMUM_ROLES[verb]).principal
            if not self._has_visible_receipt(principal, self._key(value)):
                if not self._verify_workspace(workspace):
                    return ExecutionResult(self._envelope(verb, self._key(value), False,
                                                          "stale", "evidence_stale"), False)
                token = self._workspace_preflight.set(workspace)
        try:
            return self._write(verb, request, context)
        finally:
            if token is not None:
                self._workspace_preflight.reset(token)

    def execute_internal(self, verb: str, value: Mapping, capability: object) -> ExecutionResult:
        # No JSON field, role, or receipt UUID can manufacture this capability.
        invocation = None
        if capability is not self.internal_authority or self.internal_authority is None:
            if not isinstance(capability, InvocationCapability):
                raise AuthorizationError("permission_denied")
            invocation = capability
        if verb not in INTERNAL_REQUEST_TYPES:
            return ExecutionResult(self._envelope(verb, None, False, "invalid", "invalid_args"), False)
        try:
            request = INTERNAL_REQUEST_TYPES[verb].from_mapping(value)
        except (ValueError, TypeError):
            return ExecutionResult(self._envelope(verb, self._key(value), False, "invalid", "invalid_args"), False)
        if invocation is not None and (
                invocation.dispatch_id != request.dispatch_id
                or invocation.attempt_id != getattr(request, "attempt_id", None)
                or invocation.owner_fence != getattr(request, "expected_dispatch_owner_fence", None)):
            raise AuthorizationError("permission_denied")
        return self._write_internal(verb, request, invocation)

    def _write_internal(self, verb, request, invocation=None):
        canonical = canonical_json_bytes({"v": 1, "verb": verb, "request": {
            key: value for key, value in request.to_mapping().items() if key != "request_key"}})
        digest = hashlib.sha256(canonical).digest()
        key = request.request_key
        connection = self._connection_factory()
        try:
            repository = self._repository_factory(connection)
            with repository.transaction():
                repository.lock_receipt(INTERNAL_PRINCIPAL, key)
                saved = repository.command_receipt(INTERNAL_PRINCIPAL, key)
                if saved is not None:
                    if bytes(saved["canonical_bytes"]) != canonical:
                        return ExecutionResult(self._envelope(verb, key, False, "conflict",
                                                               "request_key_conflict"), True)
                    return ExecutionResult(self._replay(verb, key, saved), True)
                repository.savepoint()
                try:
                    if self.internal_handler is None:
                        raise DomainViolation("milestone_unavailable")
                    result, events = self.internal_handler(verb, request, repository, invocation)
                except (DomainViolation, OwnershipViolation) as exc:
                    repository.rollback_to_savepoint()
                    response = self._response(False, None, exc.code, exc.disposition, exc.retryable)
                    repository.insert_command_receipt(INTERNAL_PRINCIPAL, key, verb, canonical,
                                                       digest, exc.disposition, response)
                    return ExecutionResult(WireEnvelope(1, verb, key, False, exc.disposition, None,
                                                         self._error(exc.code, exc.retryable)), True)
                validate_result(verb, result)
                for aggregate_type, aggregate_id, event_kind, extra in events:
                    repository.lock_event_aggregate(aggregate_type, aggregate_id)
                    payload = {"actor_principal": INTERNAL_PRINCIPAL, "verb": verb,
                               "request_digest": digest.hex(), **extra}
                    if invocation is not None:
                        payload["originating_actor"] = invocation.actor_principal
                    repository.append_event(aggregate_type, aggregate_id,
                                            repository.next_event_seq(aggregate_type, aggregate_id),
                                            event_kind, payload,
                                            hashlib.sha256(canonical_json_bytes(payload)).digest())
                response = self._response(True, result, None, "committed")
                if not repository.insert_command_receipt(INTERNAL_PRINCIPAL, key, verb, canonical,
                                                         digest, "committed", response):
                    raise RuntimeError("internal receipt conflict")
                if self._before_commit is not None:
                    self._before_commit()
            return ExecutionResult(WireEnvelope(1, verb, key, True, "committed", result, None), True)
        except (DomainViolation, OwnershipViolation) as exc:
            connection.rollback()
            return ExecutionResult(self._envelope(verb, key, False, exc.disposition, exc.code), False)
        except Exception:
            connection.rollback()
            return ExecutionResult(self._envelope(verb, key, False, "unknown", "unknown"), False)
        finally:
            connection.close()

    @staticmethod
    def _key(value: Mapping) -> str | None:
        key = value.get("request_key")
        return key if isinstance(key, str) else None

    def _has_visible_receipt(self, principal: str, request_key: str) -> bool:
        """Read before external IO; `_write` still locks and rechecks the receipt."""
        connection = self._connection_factory()
        try:
            repository = self._repository_factory(connection)
            with repository.transaction():
                return repository.command_receipt(principal, request_key) is not None
        finally:
            connection.close()

    def _verify_workspace(self, workspace) -> bool:
        attestation = getattr(self, "eligibility_attestation", None)
        verifier = getattr(attestation, "workspace_verifier", None)
        if verifier is None:
            return False
        try:
            return bool(verifier(workspace.repo_id, workspace.worktree_ref,
                                 workspace.base_commit, workspace.head_commit))
        except Exception:
            return False

    def workspace_preflight(self, workspace) -> bool:
        """Consume the ContextVar fact established before opening the transaction."""
        return self._workspace_preflight.get() == workspace

    def _admit(self, verb, request, context):
        minimum = MINIMUM_ROLES[verb]
        identity = authenticate(self._registry, context, minimum)
        if verb == "card_claim" and (request.owner_agent not in identity.agents
                                    or request.owner_agent != context.agent):
            raise AuthorizationError("permission_denied")
        if not isinstance(context, AuthenticatedContext):
            raise AuthorizationError("permission_denied")
        if identity.principal == INTERNAL_PRINCIPAL:
            raise AuthorizationError("permission_denied")

    def _read(self, verb, request, context):
        from v28.control.eligibility import evaluate_from_repository
        if verb in {"dispatch_observe", "dispatch_scan"}:
            if self.dispatch_reader is None:
                return ExecutionResult(self._envelope(verb, None, False, "rejected", "milestone_unavailable"), False)
            try:
                result = self.dispatch_reader(verb, request, context)
                validate_result(verb, result)
                return ExecutionResult(WireEnvelope(1, verb, None, True, "committed", result, None), True)
            except AuthorizationError as exc:
                return ExecutionResult(self._envelope(verb, None, False, "rejected", exc.code), False)
            except Exception as exc:
                return ExecutionResult(self._envelope(verb, None, False, "rejected",
                                                       getattr(exc, "code", "unknown")), False)
        connection = self._connection_factory()
        try:
            repository = self._repository_factory(connection)
            if isinstance(request, EvaluateDispatchRequest):
                attestation = getattr(self, "eligibility_attestation", None)
                if attestation is None:
                    result = {"eligible": False, "reason_code": "invalid_state",
                              "selected_card": None,
                              "required_capabilities": list(request.required_capabilities),
                              "reservation_amount": 0, "expected_evidence": [],
                              "next_action": "none"}
                else:
                    # This helper owns its read transaction and invokes the
                    # external workspace verifier only after that transaction.
                    result = evaluate_from_repository(repository, request, context,
                                                      self._registry, attestation)
            else:
                with repository.transaction():
                    if isinstance(request, ArtifactVerifyRequest):
                        authenticate(self._registry, context, ApplicationRole.AGENT)
                        blob = repository.artifact(bytes.fromhex(request.artifact_hash))
                        authorized = blob is not None and repository.artifact_authorized(
                            bytes.fromhex(request.artifact_hash))
                        valid = bool(authorized and len(blob["content"]) == blob["size_bytes"]
                                     and sha256_bytes(bytes(blob["content"])) == request.artifact_hash
                                     and (request.expected_size_bytes is None
                                          or request.expected_size_bytes == blob["size_bytes"]))
                        result = {"artifact_hash": request.artifact_hash, "valid": valid,
                                  "size_bytes": 0 if blob is None else int(blob["size_bytes"])}
                    else:
                        raise AuthorizationError("milestone_unavailable")
            validate_result(verb, result)
            return ExecutionResult(WireEnvelope(1, verb, None, True, "committed",
                                                result, None), True)
        except AuthorizationError as exc:
            return ExecutionResult(self._envelope(verb, None, False, "rejected", exc.code), False)
        finally:
            connection.close()

    def _write(self, verb, request, context):
        canonical = canonical_write_bytes(verb, request)
        digest = hashlib.sha256(canonical).digest()
        principal = authenticate(self._registry, context, MINIMUM_ROLES[verb]).principal
        key = request.request_key
        connection = self._connection_factory()
        try:
            repository = self._repository_factory(connection)
            with repository.transaction():
                repository.lock_receipt(principal, key)
                saved = repository.command_receipt(principal, key)
                if saved is not None:
                    if bytes(saved["canonical_bytes"]) != canonical:
                        result = self._envelope(verb, key, False, "conflict", "request_key_conflict")
                        return ExecutionResult(result, True)
                    result = self._replay(verb, key, saved)
                    return ExecutionResult(result, True)
                repository.savepoint()
                try:
                    result, events = self._domain(verb, request, context, repository)
                except (DomainViolation, OwnershipViolation) as exc:
                    repository.rollback_to_savepoint()
                    response = self._response(False, None, exc.code, exc.disposition,
                                              getattr(exc, "retryable", exc.code in _RETRYABLE))
                    repository.insert_command_receipt(principal, key, verb, canonical, digest,
                                                      exc.disposition, response)
                    result = WireEnvelope(1, verb, key, False, exc.disposition, None,
                                          self._error(exc.code, getattr(exc, "retryable", exc.code in _RETRYABLE)))
                    return ExecutionResult(result, True)
                except AuthorizationError:
                    repository.rollback_to_savepoint()
                    raise
                except Exception as exc:
                    repository.rollback_to_savepoint()
                    if getattr(exc, "pgcode", None) == "23505":
                        code = self._unique_code(verb, request, repository)
                        response = self._response(False, None, code,
                                                  "conflict" if code in {"card_claimed", "path_conflict", "already_exists"} else "rejected")
                        repository.insert_command_receipt(principal, key, verb, canonical, digest,
                                                          response["disposition"], response)
                        return ExecutionResult(WireEnvelope(1, verb, key, False,
                                                            response["disposition"], None,
                                                            self._error(code, code in _RETRYABLE)), True)
                    raise
                validate_result(verb, result)
                for aggregate_type, aggregate_id, event_kind, extra in events:
                    repository.lock_event_aggregate(aggregate_type, aggregate_id)
                    payload = {"actor_principal": principal, "verb": verb,
                               "request_digest": digest.hex(), **extra}
                    repository.append_event(aggregate_type, aggregate_id,
                                            repository.next_event_seq(aggregate_type, aggregate_id),
                                            event_kind, payload,
                                            hashlib.sha256(canonical_json_bytes(payload)).digest())
                response = self._response(True, result, None, "committed")
                capability = None
                if verb in {"dispatch_start", "dispatch_drive"} or (
                        verb == "dispatch_cancel" and result.get("v27_authorized")):
                    attempt = repository.attempt(result["attempt_id"])
                    if attempt is None or str(attempt["dispatch_id"]) != result["dispatch_id"]:
                        raise RuntimeError("missing invocation attempt")
                    capability = InvocationCapability(result["dispatch_id"], result["attempt_id"],
                                                      attempt["kind"], int(attempt["owner_fence"]),
                                                      str(attempt["incarnation_id"]), principal)
                inserted = repository.insert_command_receipt(principal, key, verb, canonical,
                                                             digest, "committed", response)
                if not inserted:
                    # Bypassing only the advisory lock in a test injector forces
                    # this path.  Losing domain mutations/events are discarded.
                    repository.rollback_to_savepoint()
                    winner = repository.command_receipt(principal, key)
                    if winner is None:
                        raise RuntimeError("receipt conflict without visible winner")
                    if bytes(winner["canonical_bytes"]) != canonical:
                        return ExecutionResult(self._envelope(verb, key, False, "conflict",
                                                              "request_key_conflict"), True)
                    return ExecutionResult(self._replay(verb, key, winner), True)
                if self._before_commit is not None:
                    self._before_commit()
            if self._after_commit is not None:
                self._after_commit()
            return ExecutionResult(WireEnvelope(1, verb, key, True, "committed", result, None), True,
                                   capability)
        except AuthorizationError as exc:
            connection.rollback()
            return ExecutionResult(self._envelope(verb, key, False, "rejected", exc.code), False)
        except (DomainViolation, OwnershipViolation) as exc:
            connection.rollback()
            return ExecutionResult(self._envelope(verb, key, False, exc.disposition, exc.code), False)
        except Exception:
            connection.rollback()
            # An unacknowledged commit is never reported as success.  Replay the
            # same key to discover whether the first transaction committed.
            return ExecutionResult(self._envelope(verb, key, False, "unknown", "unknown"), False)
        finally:
            connection.close()

    def _domain(self, verb, request, context, repository):
        identity = authenticate(self._registry, context, MINIMUM_ROLES[verb])
        actor = identity.principal
        agent = request.owner_agent if verb == "card_claim" else context.agent
        handler = _HANDLERS.get(verb)
        if handler is None:
            raise DomainViolation("milestone_unavailable")
        return handler(self, repository, request, identity, actor, agent)

    def _unique_code(self, verb, request, repository):
        if verb == "card_claim":
            return "card_claimed" if repository.current_claim(request.card_id) else "already_exists"
        if verb == "card_create":
            return "already_exists"
        return "already_exists"

    @staticmethod
    def _response(ok, result, code, disposition, retryable=False):
        return {"ok": ok, "result": result, "disposition": disposition,
                "error": None if code is None else {"code": code, "retryable": retryable}}

    @staticmethod
    def _error(code, retryable=False):
        return {"code": code, "retryable": retryable}

    @staticmethod
    def _replay(verb, key, saved):
        response = saved["response"]
        if response["ok"]:
            validate_result(verb, response["result"])
        return WireEnvelope(1, verb, key, bool(response["ok"]), "replay",
                            response["result"], response["error"])

    @staticmethod
    def _envelope(verb, key, ok, disposition, code):
        return WireEnvelope(1, verb, key, ok, disposition,
                            None, None if ok else CommandExecutor._error(code, code in _RETRYABLE))


def _epic(repository, epic_id, actor_identity, *, lock=True):
    epic = repository.epic(epic_id) if lock else repository.epic_snapshot(epic_id)
    if epic is None or not actor_identity.can_access(epic_id):
        raise DomainViolation("not_found_or_denied")
    return epic


def _check_epic_revision(epic, expected):
    if int(epic["revision"]) != expected:
        raise DomainViolation("stale_revision", "stale", True)


def _check_active(epic):
    if epic["status"] == EpicState.PAUSED.value:
        raise DomainViolation("epic_paused")
    if epic["status"] != EpicState.ACTIVE.value:
        raise DomainViolation("epic_not_active")


def _epic_result(epic):
    return {"epic_id": str(epic["epic_id"]), "revision": int(epic["revision"]),
            "status": str(epic["status"])}


def _card_result(card):
    return {"card_id": str(card["card_id"]), "epic_id": str(card["epic_id"]),
            "revision": int(card["revision"]), "status": str(card["status"])}


def _claim_result(claim):
    expiry = claim["lease_expires_at"]
    expiry = expiry.strftime("%Y-%m-%dT%H:%M:%S.%fZ") if hasattr(expiry, "strftime") else str(expiry)
    return {"card_id": str(claim["card_id"]), "claim_id": str(claim["claim_id"]),
            "claim_epoch": int(claim["claim_epoch"]), "lease_expires_at": expiry,
            "card_revision": int(claim["card_revision"])}


def _event(kind, aggregate_type, aggregate_id, **extra):
    return (aggregate_type, aggregate_id, kind, extra)


def _epic_open(ex, r, q, identity, actor, agent):
    r.insert_epic(q.epic_id, q.title, thaw_json(q.scope), list(q.non_goals),
                  thaw_json(q.acceptance_policy))
    epic = r.epic(q.epic_id)
    return _epic_result(epic), [_event("epic_open", "epic", q.epic_id, epic_id=q.epic_id)]


def _epic_change(ex, r, q, identity, actor, agent):
    epic = _epic(r, q.epic_id, identity)
    _check_epic_revision(epic, q.expected_epic_revision)
    if q.verb == "epic_pause":
        target, allowed = "paused", {"active"}
    elif q.verb == "epic_resume":
        target, allowed = "active", {"paused"}
    else:
        target, allowed = q.disposition, {"active", "paused"}
        if r.epic_has_blocking_work(q.epic_id):
            raise DomainViolation("invalid_state")
    if epic["status"] not in allowed:
        raise DomainViolation("invalid_state")
    r.update_epic(q.epic_id, q.expected_epic_revision, target)
    result = _epic_result(r.epic_snapshot(q.epic_id))
    return result, [_event(q.verb, "epic", q.epic_id, epic_id=q.epic_id,
                           revision=result["revision"], status=target, reason=q.reason)]


def _spec_create(ex, r, q, identity, actor, agent):
    epic = _epic(r, q.epic_id, identity)
    _check_epic_revision(epic, q.expected_epic_revision)
    content = decode_bytes(q.brief_bytes_base64)
    if len(content) > MAX_BLOB_BYTES:
        raise DomainViolation("artifact_too_large", "invalid")
    artifact_hash = hashlib.sha256(content).digest()
    inserted = r.insert_artifact(artifact_hash, q.media_type, content)
    if not inserted:
        existing = r.artifact(artifact_hash)
        if existing["media_type"] != q.media_type or bytes(existing["content"]) != content:
            raise DomainViolation("already_exists", "conflict")
    if q.parent_revision_id is not None:
        parent = r.spec_revision(q.parent_revision_id)
        if parent is None or str(parent["epic_id"]) != q.epic_id:
            raise DomainViolation("not_found_or_denied")
    r.insert_spec_revision(q.spec_revision_id, q.epic_id, q.parent_revision_id,
                           artifact_hash, q.git_uri, q.git_commit, artifact_hash)
    r.update_epic(q.epic_id, q.expected_epic_revision, epic["status"])
    revision = int(r.epic_snapshot(q.epic_id)["revision"])
    result = {"spec_revision_id": q.spec_revision_id, "content_hash": artifact_hash.hex(),
              "artifact_hash": artifact_hash.hex(), "approved": False, "epic_revision": revision}
    return result, [_event("spec_revision_create", "epic", q.epic_id,
                           spec_revision_id=q.spec_revision_id, epic_revision=revision)]


def _spec_approve(ex, r, q, identity, actor, agent):
    epic = _epic(r, q.epic_id, identity)
    _check_epic_revision(epic, q.expected_epic_revision)
    spec = r.spec_revision(q.spec_revision_id)
    if spec is None or str(spec["epic_id"]) != q.epic_id:
        raise DomainViolation("not_found_or_denied")
    if r.spec_approval(q.spec_revision_id) is not None:
        raise DomainViolation("already_exists", "conflict")
    if q.approval_ref.artifact_hash != bytes(spec["artifact_hash"]).hex():
        raise DomainViolation("artifact_hash_mismatch")
    if epic["acceptance_policy"].get("require_review_evidence"):
        if not q.review_evidence_ids:
            raise DomainViolation("milestone_unavailable")
        if not r.evidence_exists(list(q.review_evidence_ids)):
            raise DomainViolation("evidence_stale", "stale", True)
    r.insert_spec_approval(q.spec_revision_id, q.epic_id, q.expected_epic_revision,
                           thaw_json(q.approval_ref), actor, list(q.review_evidence_ids))
    r.update_epic(q.epic_id, q.expected_epic_revision, epic["status"])
    revision = int(r.epic_snapshot(q.epic_id)["revision"])
    return ({"spec_revision_id": q.spec_revision_id, "approved": True, "epic_revision": revision},
            [_event("spec_approve", "epic", q.epic_id, spec_revision_id=q.spec_revision_id,
                    epic_revision=revision)])


def _artifact_import(ex, r, q, identity, actor, agent):
    if q.provenance.artifact_hash != q.artifact_hash:
        raise DomainViolation("artifact_hash_mismatch")
    # ApprovalRef validation has already enforced canonical git_commit syntax.
    r.lock_principal_aggregate(actor)
    content = decode_bytes(q.bytes_base64)
    digest = hashlib.sha256(content).digest()
    if digest.hex() != q.artifact_hash:
        raise DomainViolation("artifact_hash_mismatch")
    inserted = r.insert_artifact(digest, q.media_type, content)
    if not inserted:
        old = r.artifact(digest)
        if old["media_type"] != q.media_type or bytes(old["content"]) != content:
            raise DomainViolation("already_exists", "conflict")
    result = {"artifact_hash": q.artifact_hash, "size_bytes": len(content), "inserted": inserted}
    return result, [_event("artifact_import", "principal", actor,
                           artifact_hash=q.artifact_hash, purpose=q.purpose)]


def _decision_append(ex, r, q, identity, actor, agent):
    epic = _epic(r, q.epic_id, identity)
    _check_epic_revision(epic, q.expected_epic_revision)
    if q.supersedes_id is not None:
        prior = r.decision(q.supersedes_id)
        if prior is None or str(prior["epic_id"]) != q.epic_id:
            raise DomainViolation("not_found_or_denied")
    content = decode_bytes(q.content_bytes_base64)
    artifact_hash = None
    if len(content) <= MAX_BLOB_BYTES:
        candidate = hashlib.sha256(content).digest()
        inserted = r.insert_artifact(candidate, q.media_type, content)
        if inserted or (bytes(r.artifact(candidate)["content"]) == content
                        and r.artifact(candidate)["media_type"] == q.media_type):
            artifact_hash = candidate
    content_hash = hashlib.sha256(content).digest()
    r.insert_decision(q.decision_id, q.epic_id, q.supersedes_id, actor, q.reason,
                      thaw_json(q.scope), content_hash, artifact_hash)
    r.update_epic(q.epic_id, q.expected_epic_revision, epic["status"])
    revision = int(r.epic_snapshot(q.epic_id)["revision"])
    return ({"decision_id": q.decision_id, "epic_id": q.epic_id,
             "content_hash": content_hash.hex(), "epic_revision": revision},
            [_event("decision_append", "epic", q.epic_id, decision_id=q.decision_id,
                    epic_revision=revision)])


def _card_create(ex, r, q, identity, actor, agent):
    for path in sorted(q.owns_paths, key=lambda item: (item.repo_id, item.path)):
        r.lock_repo_authority(path.repo_id)
    epic = _epic(r, q.epic_id, identity)
    _check_epic_revision(epic, q.expected_epic_revision)
    _check_active(epic)
    spec = r.spec_revision(q.spec_revision_id)
    if spec is None or str(spec["epic_id"]) != q.epic_id:
        raise DomainViolation("not_found_or_denied")
    for gate in q.required_gates:
        if r.gate_definition(gate.gate_definition_id, gate.version) is None:
            raise DomainViolation("not_found_or_denied")
    r.insert_card(q.card_id, q.epic_id, q.spec_revision_id, q.title,
                  [item.to_mapping() for item in q.acceptance_commands],
                  stage=q.stage, lane=q.lane, kind=q.kind, severity=q.severity,
                  priority=q.priority)
    for path in q.owns_paths:
        r.insert_owned_path(q.card_id, path.repo_id, path.path, path.path_kind.value)
    for gate in q.required_gates:
        r.insert_required_gate(q.card_id, gate.gate_definition_id, gate.version)
    return _card_result(r.card_snapshot(q.card_id)), [
        _event("card_create", "card", q.card_id, epic_id=q.epic_id,
               spec_revision_id=q.spec_revision_id)]


def _card_ready(ex, r, q, identity, actor, agent):
    card, epic, _paths = _lock_card_context(r, q.card_id, identity)
    _check_active(epic)
    if int(card["revision"]) != q.expected_card_revision:
        raise DomainViolation("stale_revision", "stale", True)
    if card["status"] != "proposed" or r.current_claim(q.card_id) is not None:
        raise DomainViolation("invalid_state")
    if not card["acceptance_commands"] or not r.owned_paths(q.card_id):
        raise DomainViolation("card_not_ready")
    if r.spec_approval(str(card["spec_revision_id"])) is None:
        raise DomainViolation("card_not_ready")
    for gate in r.required_gates(q.card_id):
        if r.gate_definition(str(gate["gate_definition_id"]), int(gate["gate_version"])) is None:
            raise DomainViolation("card_not_ready")
    r.update_card(q.card_id, q.expected_card_revision, "ready")
    return _card_result(r.card_snapshot(q.card_id)), [
        _event("card_ready", "card", q.card_id, revision=q.expected_card_revision + 1)]


def _card_for_command(repository, card_id, identity, *, lock=True):
    card = repository.card(card_id) if lock else repository.card_snapshot(card_id)
    if card is None or not identity.can_access(str(card["epic_id"])):
        raise DomainViolation("not_found_or_denied")
    return card


def _lock_card_context(repository, card_id, identity):
    """Discover immutable paths, then lock repo → Epic → Card in plan order."""
    visible = _card_for_command(repository, card_id, identity, lock=False)
    paths = owned_path_specs(repository.owned_paths(card_id))
    for repo_id in sorted({path.repo_id for path in paths}):
        repository.lock_repo_authority(repo_id)
    epic = _epic(repository, str(visible["epic_id"]), identity)
    card = repository.card(card_id)
    return card, epic, paths


def _card_claim(ex, r, q, identity, actor, agent):
    visible = _card_for_command(r, q.card_id, identity, lock=False)
    paths = owned_path_specs(r.owned_paths(q.card_id))
    for repo_id in sorted({path.repo_id for path in paths}):
        r.lock_repo_authority(repo_id)
    epic = _epic(r, str(visible["epic_id"]), identity)
    card = r.card(q.card_id)
    current = r.current_claim(q.card_id)
    # A retained Claim wins over stale-revision classification in a race.
    if current is not None:
        raise DomainViolation("card_claimed", "conflict")
    if int(card["revision"]) != q.expected_card_revision:
        raise DomainViolation("stale_revision", "stale", True)
    if card["status"] != "ready":
        raise DomainViolation("invalid_state")
    _check_active(epic)
    if r.spec_approval(str(card["spec_revision_id"])) is None:
        raise DomainViolation("invalid_state")
    for path in sorted(paths, key=lambda item: (item.repo_id, item.path)):
        if r.conflicting_path_claim(path.repo_id, path.path, path.path_kind.value):
            raise DomainViolation("path_conflict", "conflict")
    epoch = r.next_claim_epoch(q.card_id)
    r.insert_claim_with_lease(q.claim_id, q.card_id, int(card["revision"]), actor,
                              agent, epoch, q.lease_ms)
    claim = r.claim(q.claim_id)
    for path in paths:
        r.insert_path_claim(path.repo_id, path.path, q.claim_id, q.card_id, epoch,
                            claim["lease_expires_at"])
    r.update_card(q.card_id, q.expected_card_revision, "claimed", q.claim_id)
    result = _claim_result(r.claim(q.claim_id))
    return result, [
        _event("card_claim", "card", q.card_id, claim_id=q.claim_id,
               claim_epoch=epoch, revision=q.expected_card_revision + 1),
        _event("claim_acquired", "claim", q.claim_id, card_id=q.card_id,
               claim_epoch=epoch, owner_principal=actor, owner_agent=agent),
    ]


def _card_renew(ex, r, q, identity, actor, agent):
    visible = _card_for_command(r, q.card_id, identity, lock=False)
    paths = owned_path_specs(r.owned_paths(q.card_id))
    for repo_id in sorted({path.repo_id for path in paths}):
        r.lock_repo_authority(repo_id)
    _epic(r, str(visible["epic_id"]), identity)
    card, claim = lock_card_and_claim(r, q.card_id, q.expected_card_revision,
                                      q.claim_id, q.expected_claim_epoch,
                                      actor=actor, agent=agent, now=r.database_time())
    if not r.renew_claim(q.claim_id, q.expected_claim_epoch, q.lease_ms):
        raise DomainViolation("stale_epoch", "stale", True)
    r.renew_path_claims(q.card_id, q.claim_id, q.expected_claim_epoch, q.lease_ms)
    return _claim_result(r.claim(q.claim_id)), [
        _event("card_renew", "claim", q.claim_id, claim_epoch=q.expected_claim_epoch,
               lease_ms=q.lease_ms)]


def _card_block(ex, r, q, identity, actor, agent):
    card, epic, _paths = _lock_card_context(r, q.card_id, identity)
    _check_active(epic)
    card, claim = lock_card_and_claim(r, q.card_id, q.expected_card_revision,
                                      q.claim_id, q.expected_claim_epoch,
                                      actor=actor, agent=agent, now=r.database_time())
    if card["status"] not in {"claimed", "in_progress", "review"}:
        raise DomainViolation("invalid_state")
    if q.release_claim:
        # M1 installs the shared guard but has no production proof authority.
        if r.claim_has_blocking_debt(q.card_id, q.claim_id, q.expected_claim_epoch):
            raise DomainViolation("quiescence_required")
        raise DomainViolation("quiescence_required")
    r.update_card(q.card_id, q.expected_card_revision, "blocked", q.claim_id)
    result = _card_result(r.card_snapshot(q.card_id))
    result["claim_retained"] = True
    return result, [_event("card_block", "card", q.card_id,
                           revision=q.expected_card_revision + 1, reason=q.reason,
                           claim_retained=True)]


def _card_defer(ex, r, q, identity, actor, agent):
    card, epic, _paths = _lock_card_context(r, q.card_id, identity)
    _check_active(epic)
    if int(card["revision"]) != q.expected_card_revision:
        raise DomainViolation("stale_revision", "stale", True)
    if card["status"] not in {"ready", "blocked"} or r.current_claim(q.card_id) is not None:
        raise DomainViolation("invalid_state")
    r.update_card_resume_condition(q.card_id, q.expected_card_revision, "deferred",
                                   thaw_json(q.resume_condition))
    return _card_result(r.card_snapshot(q.card_id)), [
        _event("card_defer", "card", q.card_id, revision=q.expected_card_revision + 1,
               reason=q.reason, resume_condition=thaw_json(q.resume_condition))]


def _card_resume(ex, r, q, identity, actor, agent):
    card, epic, _paths = _lock_card_context(r, q.card_id, identity)
    _check_active(epic)
    if int(card["revision"]) != q.expected_card_revision:
        raise DomainViolation("stale_revision", "stale", True)
    if card["status"] != "deferred" or r.current_claim(q.card_id) is not None:
        raise DomainViolation("invalid_state")
    condition = card["resume_condition"] or {}
    if condition.get("decision_id") is not None:
        decision = r.decision(str(condition["decision_id"]))
        scope = {} if decision is None else decision["scope"]
        if (decision is None or str(decision["epic_id"]) != str(card["epic_id"])
                or scope.get("operation") != "card_resume"
                or scope.get("card_id") != q.card_id):
            raise DomainViolation("invalid_state")
    r.update_card(q.card_id, q.expected_card_revision, "ready")
    return _card_result(r.card_snapshot(q.card_id)), [
        _event("card_resume", "card", q.card_id, revision=q.expected_card_revision + 1)]


def _milestone_unavailable(ex, r, q, identity, actor, agent):
    raise DomainViolation("milestone_unavailable")


def _unavailable_release(ex, r, q, identity, actor, agent):
    card, epic, _paths = _lock_card_context(r, q.card_id, identity)
    _check_active(epic)
    card, claim = lock_card_and_claim(r, q.card_id, q.expected_card_revision,
                                      q.claim_id, q.expected_claim_epoch,
                                      actor=actor, agent=agent, now=r.database_time(), require_owner=q.verb != "card_accept")
    if q.verb == "card_accept" and card["status"] != "review":
        raise DomainViolation("invalid_state")
    if q.verb == "card_release" and card["status"] not in {"claimed", "in_progress"}:
        raise DomainViolation("invalid_state")
    # Production M1 has neither M2 dispatch proof nor M3 fixture capability.
    # Even an empty dispatch set cannot assert execution-domain cleanup.
    raise DomainViolation("quiescence_required")


def _reclaim_finish(ex, r, q, identity, actor, agent):
    card, epic, _paths = _lock_card_context(r, q.card_id, identity)
    _check_active(epic)
    if int(card["revision"]) != q.expected_card_revision:
        raise DomainViolation("stale_revision", "stale", True)
    claim = r.current_claim(q.card_id)
    transfer = r.open_transfer(q.card_id)
    if transfer is None or str(transfer["transfer_id"]) != q.transfer_id:
        raise DomainViolation("not_found_or_denied")
    if claim is None or int(claim["claim_epoch"]) != q.expected_claim_epoch:
        raise DomainViolation("stale_epoch", "stale", True)
    if card["status"] != "blocked":
        raise DomainViolation("invalid_state")
    raise DomainViolation("quiescence_required")


def _drop_move(ex, r, q, identity, actor, agent):
    card = _card_for_command(r, q.card_id, identity, lock=False)
    _epic(r, str(card["epic_id"]), identity, lock=False)
    if int(card["revision"]) != q.expected_card_revision:
        raise DomainViolation("stale_revision", "stale", True)
    claim = r.current_claim_snapshot(q.card_id)
    if claim is not None:
        if q.claim_id is None or str(claim["claim_id"]) != q.claim_id or int(claim["claim_epoch"]) != q.expected_claim_epoch:
            raise DomainViolation("stale_epoch", "stale", True)
        raise DomainViolation("quiescence_required")
    if q.claim_id is not None:
        raise DomainViolation("stale_epoch", "stale", True)
    raise DomainViolation("milestone_unavailable")


def _gate_definition_create(ex, r, q, identity, actor, agent):
    if q.evaluator_digest != BUILTIN_GATE_EVALUATOR_DIGEST:
        raise DomainViolation("invalid_state")
    r.lock_gate_definition(q.gate_definition_id)
    previous = r.gate_previous_version(q.gate_definition_id)
    if previous != q.expected_previous_version:
        raise DomainViolation("stale_revision", "stale", True)
    # Use V28 canonical JSON (not Python's default escaping) for the digest.
    predicate_digest = sha256_bytes(canonical_json_bytes(thaw_json(q.predicate_spec)))
    r.insert_gate_definition(q.gate_definition_id, q.version, thaw_json(q.predicate_spec),
                             bytes.fromhex(predicate_digest), bytes.fromhex(q.evaluator_digest))
    return ({"gate_definition_id": q.gate_definition_id, "version": q.version,
             "predicate_digest": predicate_digest},
            [_event("gate_definition_create", "gate_definition", q.gate_definition_id,
                    version=q.version, predicate_digest=predicate_digest)])


def _dispatch_observe_write(ex, r, q, identity, actor, agent):
    from v28.control.dispatch import _locked_dispatch, _fence, _record_observation
    row, card, epic, claim = _locked_dispatch(r, q.dispatch_id, identity)
    _fence(row, q.expected_dispatch_owner_fence)
    pending = ex.dispatch_service.take_observation(q)
    attempts = r.attempts(q.dispatch_id)
    if row["state"] == "created" and not attempts:
        raise DomainViolation("invalid_state")
    unresolved = r.unresolved_attempt(q.dispatch_id)
    if unresolved is not None:
        if (not pending.reconcile_attempt or pending.operator_evidence_id is None
                or not r.operator_evidence_exists(pending.operator_evidence_id, str(row["card_id"]))
                or not ex.dispatch_service.adapter.prior_owner_stopped(
                    ex.dispatch_service.adapter.load_start(row, r.stored_start(q.dispatch_id)))):
            raise DomainViolation("evidence_stale", "stale", True)
    result, events = _record_observation(
        r, row, pending.observed, source=q.verb.removeprefix("dispatch_"),
        attempt_id=None if unresolved is None else str(unresolved["attempt_id"]),
        evidence_id=pending.operator_evidence_id,
        allow_establish=pending.allow_establish,
        allow_incarnation_change=True,
        reconcile_attempt=pending.reconcile_attempt)
    if not events:
        events = [_event(q.verb, "dispatch", q.dispatch_id, unchanged_observation=True)]
    return result, events


def _quota_set_policy(ex, r, q, identity, actor, agent):
    from v28.control.quota import set_policy
    epic = _epic(r, q.epic_id, identity)
    result = set_policy(r, epic, q.expected_epic_revision, q.expected_quota_version,
                        q.limit_units)
    return result, [_event(q.verb, "epic", q.epic_id, **result)]


def _quota_override(ex, r, q, identity, actor, agent):
    from v28.control.quota import set_policy
    epic = _epic(r, q.epic_id, identity)
    decision = r.decision(q.decision_id)
    if decision is None:
        raise DomainViolation("not_found_or_denied")
    result = set_policy(r, epic, q.expected_epic_revision, q.expected_quota_version,
                        q.limit_units, decision=decision)
    return result, [_event(q.verb, "epic", q.epic_id, decision_id=q.decision_id, **result)]


from v28.control import lifecycle as _lifecycle_control  # noqa: E402
from v28.control import gates as _gates_control  # noqa: E402
from v28.control import evidence as _evidence_control  # noqa: E402
from v28.control import settlement as _settlement_control  # noqa: E402


def _export_eos(ex, r, q, identity, actor, agent):
    epic = _epic(r, q.epic_id, identity)
    _check_epic_revision(epic, q.expected_epic_revision)
    if ex.export_publisher is None:
        raise DomainViolation("config_unknown", "rejected", True)
    ex.export_publisher.target(q.target_repo, q.target_worktree)
    projection = r.epic_projection_with_watermark(q.epic_id)
    if projection is None:
        raise DomainViolation("not_found_or_denied")
    watermark = int(projection["event_watermark"])
    latest = r.latest_export(q.epic_id)
    export_revision = 1 if latest is None else int(latest["export_revision"]) + 1
    from v28.control.exporting import deterministic_export_id, render_markdown
    digest = canonical_write_digest(q.verb, q)
    export_id = deterministic_export_id(actor, q.request_key, q.epic_id, digest)
    _body, content_hash = render_markdown(projection, watermark, export_revision, q.epic_id)
    result = {"export_id": export_id, "epic_id": q.epic_id,
              "epic_revision": q.expected_epic_revision,
              "export_revision": export_revision, "event_watermark": watermark,
              "content_hash": content_hash,
              "target_ref": f"_eos/epic-{q.epic_id}.md"}
    r.insert_export_receipt(export_id, q.epic_id, q.expected_epic_revision,
                            export_revision, watermark, bytes.fromhex(content_hash),
                            q.target_repo, q.target_worktree, projection, result)
    return result, [_event("export_eos", "epic", q.epic_id, export_id=export_id,
                           export_revision=export_revision, content_hash=content_hash)]

_HANDLERS = {
    "epic_open": _epic_open,
    "epic_pause": _epic_change, "epic_resume": _epic_change, "epic_close": _epic_change,
    "spec_revision_create": _spec_create, "spec_approve": _spec_approve,
    "artifact_import": _artifact_import, "decision_append": _decision_append,
    "card_create": _card_create, "card_ready": _card_ready,
    "card_claim": _card_claim, "card_renew": _card_renew,
    "card_submit": _lifecycle_control.submit, "card_reject": _lifecycle_control.reject,
    "card_block": _lifecycle_control.block,
    "card_defer": _card_defer, "card_resume": _card_resume,
    "card_reclaim_begin": _lifecycle_control.reclaim_begin,
    "card_reclaim_finish": _lifecycle_control.reclaim_finish,
    "card_release": _lifecycle_control.release_or_accept,
    "card_accept": _lifecycle_control.release_or_accept,
    "card_drop": _lifecycle_control.drop_or_move, "card_move": _lifecycle_control.drop_or_move,
    "gate_definition_create": _gate_definition_create,
    "gate_evaluate": _gates_control.evaluate_or_waive,
    "gate_waive": _gates_control.evaluate_or_waive,
    "evidence_attach": _evidence_control.evidence_attach,
    "dispatch_settle": _settlement_control.settle,
    "export_eos": _export_eos,
}
# M2 handlers are imported only when the command registry is populated.  They
# depend solely on the repository port and the injected public V27 adapter.
from v28.control import dispatch as _dispatch_control  # noqa: E402
from v28.control import quota as _quota_control  # noqa: E402
from v28.control import lifecycle as _lifecycle_control  # noqa: E402
from v28.control import gates as _gates_control  # noqa: E402
from v28.control import evidence as _evidence_control  # noqa: E402
from v28.control import settlement as _settlement_control  # noqa: E402

_HANDLERS.update({
    "quota_set_policy": _quota_set_policy,
    "quota_override": _quota_override,
    "dispatch_create": _dispatch_control.create,
    "dispatch_submit": _dispatch_control.submit,
    "dispatch_start": _dispatch_control.permit_start,
    "dispatch_drive": _dispatch_control.permit_drive,
    "dispatch_cancel": _dispatch_control.cancel,
    "dispatch_reconcile": _dispatch_observe_write,
    "dispatch_resume": _dispatch_observe_write,
})


def compose_command_executor(connection_factory, registry, **options):
    """Production-safe constructor: no driver, HostDB, or test imports."""
    return CommandExecutor(connection_factory, registry, **options)
