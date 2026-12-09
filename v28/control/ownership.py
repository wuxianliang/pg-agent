"""Trusted principal resolution and Development Claim/PathClaim ownership.

This module is storage-neutral: all PostgreSQL access goes through the narrow
Repository port.  M1 deliberately has no production quiescence-proof producer.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping, Protocol

from v28.contracts import (
    ApplicationRole, ClaimState, INTERNAL_PRINCIPAL, PathSpec,
    check_principal, check_text, check_uuid,
)
from v28.domain import state_machine as sm


class AuthorizationError(ValueError):
    """Authentication/admission failure; no command receipt may be written."""

    def __init__(self, code: str = "permission_denied"):
        super().__init__(code)
        self.code = code


@dataclass(frozen=True, slots=True)
class ApplicationIdentity:
    principal: str
    role: ApplicationRole
    agents: frozenset[str]
    epic_ids: frozenset[str] = frozenset()
    may_assign_agents: bool = False

    def __post_init__(self):
        object.__setattr__(self, "principal", check_principal(self.principal))
        if not isinstance(self.role, ApplicationRole):
            object.__setattr__(self, "role", ApplicationRole(self.role))
        agents = frozenset(check_text(item, "agent") for item in self.agents)
        if not agents:
            raise ValueError("identity requires at least one authorized agent")
        object.__setattr__(self, "agents", agents)
        object.__setattr__(self, "epic_ids", frozenset(
            check_uuid(item, "epic_id") for item in self.epic_ids))

    @property
    def rank(self) -> int:
        return {ApplicationRole.AGENT: 1, ApplicationRole.COORDINATOR: 2,
                ApplicationRole.ADMIN: 3}[self.role]

    def can_access(self, epic_id: str) -> bool:
        # An empty set is a global trusted coordinator/admin registry scope.
        return not self.epic_ids or epic_id in self.epic_ids


@dataclass(frozen=True, slots=True)
class AuthenticatedContext:
    """Trusted authentication subject; never decoded from public command JSON."""

    subject: str
    agent: str

    def __post_init__(self):
        check_text(self.subject, "subject")
        check_text(self.agent, "agent")


class PrincipalRegistry(Protocol):
    def resolve(self, context: AuthenticatedContext) -> ApplicationIdentity: ...
    def resolve_agent(self, agent: str, *, epic_id: str) -> ApplicationIdentity: ...
    def may_assign(self, actor: ApplicationIdentity, target: ApplicationIdentity,
                   *, epic_id: str) -> bool: ...


class StaticPrincipalRegistry:
    """Explicit deployment mapping; ambiguity is rejected, never first-wins."""

    def __init__(self, bindings: Mapping[str, ApplicationIdentity | Mapping]):
        self._bindings: dict[str, ApplicationIdentity] = {}
        for subject, value in bindings.items():
            check_text(subject, "subject")
            identity = value if isinstance(value, ApplicationIdentity) else ApplicationIdentity(**value)
            if subject in self._bindings:
                raise AuthorizationError("invalid_args")
            self._bindings[subject] = identity
        principals = [item.principal for item in self._bindings.values()]
        if len(principals) != len(set(principals)):
            raise ValueError("ambiguous principal registry")

    def resolve(self, context: AuthenticatedContext) -> ApplicationIdentity:
        identity = self._bindings.get(context.subject)
        if identity is None or context.agent not in identity.agents:
            raise AuthorizationError("permission_denied")
        return identity

    def resolve_agent(self, agent: str, *, epic_id: str) -> ApplicationIdentity:
        matches = [identity for identity in self._bindings.values()
                   if agent in identity.agents and identity.can_access(epic_id)]
        # Exactly one principal must resolve.  Scope specificity never breaks a
        # tie: an exact-scoped and a global mapping are still ambiguous.
        if len(matches) != 1:
            raise AuthorizationError("permission_denied")
        return matches[0]

    def may_assign(self, actor: ApplicationIdentity, target: ApplicationIdentity,
                   *, epic_id: str) -> bool:
        return (actor.may_assign_agents and actor.can_access(epic_id)
                and target.can_access(epic_id)
                and actor.principal != INTERNAL_PRINCIPAL)


def authenticate(registry: PrincipalRegistry, context: AuthenticatedContext,
                 minimum_role: ApplicationRole, *, epic_id: str | None = None) -> ApplicationIdentity:
    identity = registry.resolve(context)
    if identity.rank < {ApplicationRole.AGENT: 1, ApplicationRole.COORDINATOR: 2,
                        ApplicationRole.ADMIN: 3}[minimum_role]:
        raise AuthorizationError("permission_denied")
    if epic_id is not None and not identity.can_access(epic_id):
        raise AuthorizationError("not_found_or_denied")
    return identity


def owned_path_specs(rows: list[dict]) -> tuple[PathSpec, ...]:
    return tuple(PathSpec(row["repo_id"], row["normalized_path"], row["path_kind"])
                 for row in rows)


def lock_card_and_claim(repository, card_id: str, expected_revision: int,
                        claim_id: str, expected_epoch: int, *, actor: str,
                        agent: str, now: str, require_owner: bool = True):
    """Lock in plan order and enforce exact owner/fence; return Card and Claim."""
    card = repository.card(card_id)
    if card is None:
        raise LookupError("not_found_or_denied")
    claim = repository.current_claim(card_id)
    # Retained-claim detection precedes revision classification in claim races;
    # owner operations still compare the exact claim and epoch first.
    if claim is None:
        raise OwnershipViolation("stale_epoch")
    if str(claim["claim_id"]) != claim_id or int(claim["claim_epoch"]) != expected_epoch:
        raise OwnershipViolation("stale_epoch")
    revision = sm.check_revision(expected_revision, int(card["revision"]))
    if not revision:
        raise OwnershipViolation(revision.reason_code.value, revision.retryable)
    owner = sm.claim_owner_operation_allowed(
        claim["state"], lease_expires_at=_db_time(claim["lease_expires_at"]), now=now,
        owner_matches=(str(claim["owner_principal"]) == actor
                       and claim["owner_agent"] == agent) if require_owner else True)
    if not owner:
        raise OwnershipViolation(owner.reason_code.value, owner.retryable)
    return card, claim


class OwnershipViolation(ValueError):
    def __init__(self, code: str, retryable: bool = False):
        super().__init__(code)
        self.code = code
        self.retryable = retryable
        self.disposition = ("stale" if code.startswith("stale_") or code == "evidence_stale"
                            else "rejected")


class DomainViolation(ValueError):
    def __init__(self, code: str, disposition: str = "rejected", retryable: bool = False):
        super().__init__(code)
        self.code = code
        self.disposition = disposition
        self.retryable = retryable


def _db_time(value) -> str:
    # psycopg datetime rendering is supplied by the injected driver adapter;
    # this tiny conversion avoids importing that driver in production.
    if hasattr(value, "strftime"):
        return value.strftime("%Y-%m-%dT%H:%M:%S.%fZ")
    return str(value)


def database_now(repository) -> str:
    """Database clock is the sole lease authority."""
    return repository.database_time()
