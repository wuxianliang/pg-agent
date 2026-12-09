"""Process-local fail-closed delegation authority.

Grants exist only in memory for the current V27 incarnation.  There is no
durable grant ledger, no recovery import surface, and no implicit permission:
a cold process starts empty and an owner must explicitly regrant authority.
"""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from typing import Any, Callable

DELEGATION_DENIALS = frozenset({
    "invalid_grant", "grant_exists", "grant_missing", "grant_revoked",
    "not_grant_owner", "session_mismatch", "run_mismatch", "binding_mismatch",
    "capability_denied", "grant_expired", "attenuation_invalid", "stale_incarnation",
})


class DelegationDenied(PermissionError):
    def __init__(self, code: str):
        if code not in DELEGATION_DENIALS:
            raise ValueError("delegation denial code")
        self.code = code
        super().__init__(code)


def _text(value: Any, field: str) -> str:
    if not isinstance(value, str) or not value:
        raise DelegationDenied("invalid_grant")
    return value


def _capabilities(values) -> tuple[str, ...]:
    if not isinstance(values, (list, tuple, set, frozenset)):
        raise DelegationDenied("invalid_grant")
    result = tuple(sorted({_text(item, "capability") for item in values}))
    if not result:
        raise DelegationDenied("invalid_grant")
    return result


@dataclass(frozen=True)
class DelegationGrant:
    grant_id: str
    session_id: str
    run_id: str
    binding_generation: int
    owner_principal: str
    delegate_principal: str
    capabilities: tuple[str, ...]
    generation: int
    incarnation_id: str
    expires_at_ms: int | None = None
    parent_grant_id: str | None = None
    revoked: bool = False

    def __post_init__(self) -> None:
        object.__setattr__(self, "capabilities", _capabilities(self.capabilities))
        if type(self.binding_generation) is not int or self.binding_generation < 1:
            raise DelegationDenied("invalid_grant")
        if type(self.generation) is not int or self.generation < 1:
            raise DelegationDenied("invalid_grant")
        if self.expires_at_ms is not None and (type(self.expires_at_ms) is not int or self.expires_at_ms < 0):
            raise DelegationDenied("invalid_grant")
        for value in (
            self.grant_id, self.session_id, self.run_id, self.owner_principal,
            self.delegate_principal, self.incarnation_id,
        ):
            _text(value, "grant field")
        if self.owner_principal == self.delegate_principal:
            raise DelegationDenied("invalid_grant")
        if type(self.revoked) is not bool:
            raise DelegationDenied("invalid_grant")

    def has_capability(self, capability: str) -> bool:
        return capability in self.capabilities

    def to_mapping(self) -> dict[str, Any]:
        return {
            "grant_id": self.grant_id,
            "session_id": self.session_id,
            "run_id": self.run_id,
            "binding_generation": self.binding_generation,
            "owner_principal": self.owner_principal,
            "delegate_principal": self.delegate_principal,
            "capabilities": list(self.capabilities),
            "generation": self.generation,
            "incarnation_id": self.incarnation_id,
            "expires_at_ms": self.expires_at_ms,
            "parent_grant_id": self.parent_grant_id,
            "revoked": self.revoked,
        }


@dataclass(frozen=True)
class DelegationRecoveryDescription:
    incarnation_id: str
    grants: tuple[DelegationGrant, ...] = ()
    restored: bool = False

    def __post_init__(self) -> None:
        if self.grants or self.restored:
            raise DelegationDenied("invalid_grant")


class DelegationAuthority:
    """In-memory grant/revocation index for exactly one process incarnation."""

    def __init__(self, incarnation_id: str, *, clock_ms: Callable[[], int] | None = None):
        self.incarnation_id = _text(incarnation_id, "incarnation_id")
        self.clock_ms = clock_ms or (lambda: time.monotonic_ns() // 1_000_000)
        self._lock = threading.RLock()
        self._seq = 0
        self._grants: dict[str, DelegationGrant] = {}
        self._revoked_ids: set[str] = set()
        self._children: dict[str, set[str]] = {}

    def _now(self) -> int:
        value = self.clock_ms()
        if type(value) is not int or value < 0:
            raise DelegationDenied("invalid_grant")
        return value

    def grant(self, *, owner_principal: str, delegate_principal: str, session_id: str,
              run_id: str, binding_generation: int, capabilities,
              grant_id: str | None = None, expires_at_ms: int | None = None,
              parent_grant_id: str | None = None) -> DelegationGrant:
        owner = _text(owner_principal, "owner")
        delegate = _text(delegate_principal, "delegate")
        caps = _capabilities(capabilities)
        with self._lock:
            self._seq += 1
            if grant_id is not None:
                raise DelegationDenied("invalid_grant")
            assigned = f"{self.incarnation_id}:{self._seq}"
            if assigned in self._revoked_ids:
                raise DelegationDenied("grant_revoked")
            if assigned in self._grants:
                raise DelegationDenied("grant_exists")
            grant = DelegationGrant(
                grant_id=assigned,
                session_id=session_id,
                run_id=run_id,
                binding_generation=binding_generation,
                owner_principal=owner,
                delegate_principal=delegate,
                capabilities=caps,
                generation=self._seq,
                incarnation_id=self.incarnation_id,
                expires_at_ms=expires_at_ms,
                parent_grant_id=parent_grant_id,
            )
            self._grants[assigned] = grant
            if parent_grant_id is not None:
                self._children.setdefault(parent_grant_id, set()).add(assigned)
            return grant

    def _get(self, grant_id: str) -> DelegationGrant:
        grant = self._grants.get(str(grant_id))
        if grant is None:
            raise DelegationDenied("grant_missing")
        if grant.incarnation_id != self.incarnation_id:
            raise DelegationDenied("stale_incarnation")
        return grant

    def revoke(self, owner_principal: str, grant_id: str) -> DelegationGrant:
        with self._lock:
            grant = self._get(grant_id)
            if grant.owner_principal != owner_principal:
                raise DelegationDenied("not_grant_owner")
            return self._revoke_tree_locked(grant.grant_id)

    def _revoke_tree_locked(self, grant_id: str) -> DelegationGrant:
        grant = self._get(grant_id)
        revoked = DelegationGrant(**{**grant.to_mapping(), "capabilities": tuple(grant.capabilities), "revoked": True})
        self._grants[grant_id] = revoked
        self._revoked_ids.add(grant_id)
        for child_id in tuple(self._children.get(grant_id, ())):
            self._revoke_tree_locked(child_id)
        return revoked

    def _authorize_grant(self, grant: DelegationGrant, *, delegate_principal: str,
                         session_id: str, capability: str, run_id: str,
                         binding_generation: int, now_ms: int) -> DelegationGrant:
        if grant.revoked or grant.grant_id in self._revoked_ids:
            raise DelegationDenied("grant_revoked")
        if grant.delegate_principal != delegate_principal:
            raise DelegationDenied("grant_missing")
        if grant.session_id != session_id:
            raise DelegationDenied("session_mismatch")
        if grant.run_id != run_id:
            raise DelegationDenied("run_mismatch")
        if grant.binding_generation != binding_generation:
            raise DelegationDenied("binding_mismatch")
        if grant.expires_at_ms is not None and now_ms >= grant.expires_at_ms:
            raise DelegationDenied("grant_expired")
        if not grant.has_capability(capability):
            raise DelegationDenied("capability_denied")
        return grant

    def authorize_grant(self, grant_id: str, *, delegate_principal: str, session_id: str,
                        capability: str, run_id: str, binding_generation: int) -> DelegationGrant:
        with self._lock:
            grant = self._get(grant_id)
            return self._authorize_grant(
                grant, delegate_principal=delegate_principal, session_id=session_id,
                capability=capability, run_id=run_id, binding_generation=binding_generation,
                now_ms=self._now(),
            )

    def authorize(self, *, delegate_principal: str, session_id: str, capability: str,
                  run_id: str, binding_generation: int) -> DelegationGrant:
        now = self._now()
        with self._lock:
            candidates = [
                grant for grant in self._grants.values()
                if grant.delegate_principal == delegate_principal and grant.session_id == session_id
            ]
            if not candidates:
                raise DelegationDenied("grant_missing")
            last_error = None
            for grant in candidates:
                try:
                    return self._authorize_grant(
                        grant, delegate_principal=delegate_principal, session_id=session_id,
                        capability=capability, run_id=run_id,
                        binding_generation=binding_generation, now_ms=now,
                    )
                except DelegationDenied as exc:
                    last_error = exc
            raise last_error or DelegationDenied("grant_missing")

    def attenuate(self, *, parent_grant_id: str, requester_principal: str,
                  delegate_principal: str, capabilities, expires_at_ms: int | None = None) -> DelegationGrant:
        with self._lock:
            parent = self._get(parent_grant_id)
            if requester_principal not in {parent.owner_principal, parent.delegate_principal}:
                raise DelegationDenied("not_grant_owner")
            now = self._now()
            if parent.revoked or parent.grant_id in self._revoked_ids:
                raise DelegationDenied("grant_revoked")
            if parent.expires_at_ms is not None and now >= parent.expires_at_ms:
                raise DelegationDenied("grant_expired")
            caps = _capabilities(capabilities)
            if not set(caps) <= set(parent.capabilities):
                raise DelegationDenied("attenuation_invalid")
            if parent.expires_at_ms is not None:
                if expires_at_ms is None:
                    expires_at_ms = parent.expires_at_ms
                elif expires_at_ms > parent.expires_at_ms:
                    raise DelegationDenied("attenuation_invalid")
            return self.grant(
                owner_principal=parent.owner_principal,
                delegate_principal=delegate_principal,
                session_id=parent.session_id,
                run_id=parent.run_id,
                binding_generation=parent.binding_generation,
                capabilities=caps,
                expires_at_ms=expires_at_ms if expires_at_ms is not None else parent.expires_at_ms,
                parent_grant_id=parent.grant_id,
            )

    def recovery_description(self) -> DelegationRecoveryDescription:
        """A recovery description never carries or restores permissions."""
        return DelegationRecoveryDescription(self.incarnation_id, (), False)

    def active_grants(self) -> tuple[DelegationGrant, ...]:
        with self._lock:
            return tuple(grant for grant in self._grants.values() if not grant.revoked)

    def revoked_grant_ids(self) -> tuple[str, ...]:
        with self._lock:
            return tuple(sorted(self._revoked_ids))


__all__ = [
    "DELEGATION_DENIALS",
    "DelegationAuthority",
    "DelegationDenied",
    "DelegationGrant",
    "DelegationRecoveryDescription",
]
