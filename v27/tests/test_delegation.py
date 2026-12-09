#!/usr/bin/env python3
"""Standalone N3 process-local delegation authority gate for V27."""
from __future__ import annotations

import inspect
import socket
import sys
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v27.runtime.delegation import DelegationAuthority, DelegationDenied  # noqa: E402

CASES = 0


def check(condition: bool, message: str) -> None:
    global CASES
    CASES += 1
    if not condition:
        raise AssertionError(message)


def denial(fn) -> str | None:
    try:
        fn()
    except DelegationDenied as exc:
        return exc.code
    except Exception:
        return "wrong_exception"
    return None


class FakeClock:
    def __init__(self, now):
        self.now = now

    def __call__(self):
        return self.now


SESSION = "session-a"
RUN = "run-a"
ARGS = dict(session_id=SESSION, run_id=RUN, binding_generation=1)


def test_cold_start_fail_closed_and_no_recovery_permissions():
    authority = DelegationAuthority("incarnation-cold", clock_ms=lambda: 10)
    check(denial(lambda: authority.authorize(delegate_principal="delegate", capability="read", **ARGS)) == "grant_missing",
          "cold-start authority granted implicit permission")
    description = authority.recovery_description()
    check(description.grants == () and not description.restored,
          "recovery description carried or restored permissions")
    check(not hasattr(authority, "load") and not hasattr(authority, "restore") and not hasattr(authority, "import_grants"),
          "durable recovery import surface exists")
    check(authority.active_grants() == (), "cold authority was not empty")
    check("now_ms" not in inspect.signature(authority.authorize).parameters and
          "now_ms" not in inspect.signature(authority.authorize_grant).parameters,
          "caller-controlled authorization time bypass exists")
    print("[passed] delegation_cold_start_empty_fail_closed")


def test_grant_authorize_and_cross_session_rejection():
    clock = FakeClock(100)
    authority = DelegationAuthority("incarnation-auth", clock_ms=clock)
    grant = authority.grant(
        owner_principal="owner", delegate_principal="delegate",
        capabilities={"read", "write"}, expires_at_ms=200, **ARGS,
    )
    check(grant.grant_id.startswith("incarnation-auth:"), "grant id not process-local")
    check(authority.authorize(delegate_principal="delegate", capability="read", **ARGS) == grant,
          "valid delegated capability rejected")
    check(denial(lambda: authority.authorize(delegate_principal="other", capability="read", **ARGS)) == "grant_missing",
          "non-delegate received permission")
    check(denial(lambda: authority.authorize(delegate_principal="delegate", capability="exec", **ARGS)) == "capability_denied",
          "ungranted capability accepted")
    check(denial(lambda: authority.authorize_grant(
        grant.grant_id, delegate_principal="delegate", capability="read",
        session_id="session-b", run_id=RUN, binding_generation=1,
    )) == "session_mismatch", "cross-session grant use accepted")
    check(denial(lambda: authority.authorize(
        delegate_principal="delegate", capability="read", session_id=SESSION,
        run_id="run-b", binding_generation=1,
    )) == "run_mismatch", "cross-run grant use accepted")
    check(denial(lambda: authority.authorize(
        delegate_principal="delegate", capability="read", session_id=SESSION,
        run_id=RUN, binding_generation=2,
    )) == "binding_mismatch", "successor binding accepted old grant")
    clock.now = 200
    check(denial(lambda: authority.authorize(delegate_principal="delegate", capability="read", **ARGS)) == "grant_expired",
          "expired grant accepted at expiry boundary")
    print("[passed] delegation_exact_session_fence_capability_expiry")


def test_revocation_tombstone_and_explicit_regrant():
    authority = DelegationAuthority("incarnation-revoke", clock_ms=lambda: 10)
    grant = authority.grant(
        owner_principal="owner", delegate_principal="delegate",
        capabilities={"read"}, **ARGS,
    )
    check(denial(lambda: authority.revoke("not-owner", grant.grant_id)) == "not_grant_owner",
          "non-owner revoked grant")
    revoked = authority.revoke("owner", grant.grant_id)
    check(revoked.revoked and grant.grant_id in authority.revoked_grant_ids(), "revocation tombstone missing")
    check(denial(lambda: authority.authorize_grant(
        grant.grant_id, delegate_principal="delegate", capability="read", **ARGS,
    )) == "grant_revoked", "revoked grant still authorized")
    check(denial(lambda: authority.grant(
        owner_principal="owner", delegate_principal="delegate", capabilities={"read"},
        grant_id=grant.grant_id, **ARGS,
    )) == "invalid_grant", "caller-selected grant identity was accepted")
    check(denial(lambda: authority.authorize_grant(
        grant.grant_id, delegate_principal="delegate", capability="read", **ARGS,
    )) == "grant_revoked", "revoked grant revived in same process")
    regrant = authority.grant(
        owner_principal="owner", delegate_principal="delegate", capabilities={"read"}, **ARGS,
    )
    check(regrant.grant_id != grant.grant_id, "explicit regrant reused revoked identity")
    check(authority.authorize_grant(regrant.grant_id, delegate_principal="delegate", capability="read", **ARGS) == regrant,
          "explicit owner regrant rejected")
    print("[passed] delegation_revoked_grant_never_revives")


def test_attenuation_scope_and_parent_revocation_cascade():
    authority = DelegationAuthority("incarnation-attenuate", clock_ms=lambda: 10)
    parent = authority.grant(
        owner_principal="owner", delegate_principal="delegate",
        capabilities={"read", "write"}, expires_at_ms=100, **ARGS,
    )
    child = authority.attenuate(
        parent_grant_id=parent.grant_id, requester_principal="delegate",
        delegate_principal="child", capabilities={"read"}, expires_at_ms=80,
    )
    check(child.session_id == parent.session_id and child.run_id == parent.run_id,
          "attenuated grant escaped parent session/run scope")
    check(child.expires_at_ms == 80 and child.parent_grant_id == parent.grant_id,
          "attenuated expiry/parent linkage wrong")
    check(authority.authorize_grant(child.grant_id, delegate_principal="child", capability="read", **ARGS) == child,
          "attenuated read capability rejected")
    check(denial(lambda: authority.authorize_grant(child.grant_id, delegate_principal="child", capability="write", **ARGS)) == "capability_denied",
          "attenuated grant exceeded capability scope")
    check(denial(lambda: authority.attenuate(
        parent_grant_id=parent.grant_id, requester_principal="delegate",
        delegate_principal="child2", capabilities={"exec"},
    )) == "attenuation_invalid", "attenuation widened capabilities")
    check(denial(lambda: authority.attenuate(
        parent_grant_id=parent.grant_id, requester_principal="delegate",
        delegate_principal="child2", capabilities={"read"}, expires_at_ms=101,
    )) == "attenuation_invalid", "attenuation extended expiry")
    inherited = authority.attenuate(
        parent_grant_id=parent.grant_id, requester_principal="owner",
        delegate_principal="owner-helper", capabilities={"write"},
    )
    check(inherited.expires_at_ms == parent.expires_at_ms,
          "attenuated grant without expiry did not inherit parent expiry")
    authority.revoke("owner", parent.grant_id)
    for item in (child, inherited):
        check(denial(lambda item=item: authority.authorize_grant(
            item.grant_id, delegate_principal=item.delegate_principal, capability=item.capabilities[0], **ARGS,
        )) == "grant_revoked", "parent revocation did not cascade to attenuated grant")
    print("[passed] delegation_attenuated_scope_and_revocation_cascade")


def test_restart_empty_and_recovery_does_not_reanimate_revoked_grant():
    first = DelegationAuthority("incarnation-one", clock_ms=lambda: 10)
    grant = first.grant(owner_principal="owner", delegate_principal="delegate", capabilities={"read"}, **ARGS)
    first.revoke("owner", grant.grant_id)
    description = first.recovery_description()
    check(description.grants == () and not description.restored,
          "live recovery description exported restorable grants")

    restarted = DelegationAuthority("incarnation-two", clock_ms=lambda: 10)
    check(denial(lambda: restarted.authorize_grant(
        grant.grant_id, delegate_principal="delegate", capability="read", **ARGS,
    )) == "grant_missing", "revoked grant reanimated after restart")
    check(restarted.active_grants() == (), "restart recovery populated grants")
    regrant = restarted.grant(owner_principal="owner", delegate_principal="delegate", capabilities={"read"}, **ARGS)
    check(regrant.grant_id != grant.grant_id and restarted.authorize_grant(
        regrant.grant_id, delegate_principal="delegate", capability="read", **ARGS,
    ) == regrant, "explicit post-restart owner regrant failed")
    print("[passed] delegation_restart_empty_no_permission_recovery")


def main() -> int:
    original_create_connection = socket.create_connection
    original_urlopen = urllib.request.urlopen

    def blocked_tcp(*args, **kwargs):
        raise RuntimeError("network access blocked by N3 delegation tripwire")

    socket.create_connection = blocked_tcp
    urllib.request.urlopen = blocked_tcp
    try:
        test_cold_start_fail_closed_and_no_recovery_permissions()
        test_grant_authorize_and_cross_session_rejection()
        test_revocation_tombstone_and_explicit_regrant()
        test_attenuation_scope_and_parent_revocation_cascade()
        test_restart_empty_and_recovery_does_not_reanimate_revoked_grant()
    finally:
        socket.create_connection = original_create_connection
        urllib.request.urlopen = original_urlopen
    print(f"[passed] v27 N3 delegation authority; cases={CASES}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
