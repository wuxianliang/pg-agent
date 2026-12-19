"""V29 G2 B5.4-P pin-freeze gate.

Proves the activation-pin criteria of the V29 G2 B5 plan with real login-driven
``advance`` commands: frozen provider fiber/episode/epoch/contract digest and
descriptor readback, rejection of forged pin/contract/epoch/frozen-descriptor
state with complete zero-write, provider withdrawal versus frozen teardown
ordering, and activation continuation replay idempotency.  Bootstrap SQL is
used only for independent readback and for the explicitly identified fault
injection required by the negative forgery cases.

Run-pin projection evidence is deliberately not claimed here: a fresh install
cannot carry ``policy_ref='chat_tool'`` through the production preflight, so no
real run command/settlement path is reachable in this milestone and the gate
does not fabricate run facts to cover it.
"""

from __future__ import annotations

import sys
import uuid
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import cordis_b5_fixture as fx  # noqa: E402

CASES = 0


def check(condition: bool, label: str) -> None:
    global CASES
    CASES += 1
    if not condition:
        raise AssertionError(label)


def _one(connection: Any, query: str, params: tuple[Any, ...] = ()) -> dict[str, Any] | None:
    rows = fx._read_dicts(connection, query, params)
    return rows[0] if rows else None


def _json_text(value: Any) -> str:
    return fx.canonical_json_bytes(value).decode("utf-8")


def _pgcode(exc: BaseException) -> str | None:
    return getattr(exc, "sqlstate", None) or getattr(exc, "pgcode", None)


def _check_committed(result: fx.CommandResult, label: str) -> None:
    response = result.response
    check(
        response.get("v") == 1
        and response.get("disposition") == "committed"
        and response.get("effect_id") == str(result.effect_id)
        and isinstance(response.get("emitted"), list)
        and response.get("revision") == 0
        and response.get("claim") is None,
        f"{label}: command was not committed: {response}",
    )


def _check_deferred(result: fx.CommandResult, label: str) -> None:
    expected = {
        "v": 1,
        "disposition": "deferred",
        "effect_id": str(result.effect_id),
        "emitted": [],
        "revision": 0,
        "claim": None,
    }
    check(result.response == expected, f"{label}: deferred response mismatch: {result.response}")


def _close_next(chain: fx.ScratchChain, parent: fx.CommandResult, label: str) -> fx.CommandResult:
    continuation = fx.advance_child(parent, chain.login_connection, chain.bootstrap)
    result = fx.apply_child(chain.login_connection, continuation, label=label)
    _check_committed(result, label)
    check(result.response["emitted"] == [], f"{label}: close emitted another successor")
    return result


def _assert_untouched_continuation(connection: Any, continuation: fx.Continuation, label: str) -> None:
    row = _one(
        connection,
        """
        SELECT status, attempt, fence, outcome, settled_at, claim_owner, lease_until
        FROM v29_cordis.effects WHERE effect_id = %s::uuid
        """,
        (continuation.effect_id,),
    )
    check(row is not None, f"{label}: continuation row missing")
    check(
        row["status"] == "ready"
        and int(row["attempt"]) == 0
        and int(row["fence"]) == 0
        and row["outcome"] is None
        and row["settled_at"] is None
        and row["claim_owner"] is None
        and row["lease_until"] is None,
        f"{label}: continuation was consumed or settled",
    )
    for table in ("requests", "events"):
        count = _one(connection, f"SELECT count(*) AS count FROM v29_cordis.{table} WHERE effect_id = %s::uuid", (continuation.effect_id,))
        check(int(count["count"]) == 0, f"{label}: deferred barrier wrote a {table} row")
    children = _one(connection, "SELECT count(*) AS count FROM v29_cordis.effects WHERE parent_effect_id = %s::uuid", (continuation.effect_id,))
    check(int(children["count"]) == 0, f"{label}: deferred barrier wrote a successor")


def _world(chain: fx.ScratchChain) -> fx.OwnerRef:
    root = fx.install_root(chain.login_connection, label="pin root")
    activation = fx.activate(chain.login_connection, chain.bootstrap, root.payload["fiber_id"], label="pin root activation")
    return activation.owner


def _install_active(
    chain: fx.ScratchChain,
    owner: fx.OwnerRef,
    *,
    provides: list[Any] | tuple[Any, ...] = (),
    requires: list[Any] | tuple[Any, ...] = (),
    label: str,
) -> tuple[fx.CommandResult, fx.OwnerRef]:
    install = fx.install_owned(
        chain.login_connection,
        chain.bootstrap,
        owner,
        provides=list(provides),
        requires=list(requires),
        label=f"{label} install",
    )
    fiber_id = install.payload["fiber_id"]
    fx.activate(chain.login_connection, chain.bootstrap, fiber_id, max_steps=128, label=label)
    return install, fx.active_owner(chain.bootstrap, fiber_id)


def _mutate_bootstrap(connection: Any, statements: list[tuple[str, tuple[Any, ...]]]) -> None:
    """Apply one labelled fixture-only fact under the fixture bootstrap lock.

    The v29 immutability guards are attached to the relations, so a fixture that
    plants an out-of-band fact has to switch trigger firing off for the session and
    restore it afterwards; otherwise the guard would refuse the fixture write.
    """
    connection.rollback()
    try:
        with connection.cursor() as cursor:
            cursor.execute("RESET ROLE")
            cursor.execute("SET session_replication_role = replica")
            cursor.execute("SELECT pg_advisory_xact_lock(24,1)")
            for statement, params in statements:
                cursor.execute(statement, params)
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        with connection.cursor() as cursor:
            cursor.execute("SET session_replication_role = DEFAULT")


def _start_activation_capture_begin(
    chain: fx.ScratchChain,
    fiber_id: str,
    label: str,
) -> tuple[fx.CommandResult, fx.Continuation, fx.CommandResult, fx.Continuation]:
    """Drive ``on`` plus the episode-begin continuation and capture both.

    The episode-begin continuation is the first continuation of a consumer
    activation; its application writes the activation pin while the episode is
    still ``reloading``.  The returned pending continuation is the next real
    activation step, which later forgery cases apply after tampering.
    """
    first = fx.reconcile(chain.login_connection, fiber_id, "on", 0, label=f"{label} on")
    _check_committed(first, f"{label} on")
    begin_continuation = fx.advance_child(first, chain.login_connection, chain.bootstrap)
    begin = fx.apply_child(chain.login_connection, begin_continuation, label=f"{label} episode begin")
    _check_committed(begin, f"{label} episode begin")
    pending = fx.advance_child(begin, chain.login_connection, chain.bootstrap)
    return first, begin_continuation, begin, pending


def _finish_activation(chain: fx.ScratchChain, parent: fx.CommandResult, fiber_id: str, label: str) -> fx.OwnerRef:
    current = parent
    for _ in range(96):
        if fx._continuation_row(chain.bootstrap, current.effect_id, 0) is None:
            return fx.active_owner(chain.bootstrap, fiber_id)
        continuation = fx.advance_child(current, chain.login_connection, chain.bootstrap)
        current = fx.apply_child(chain.login_connection, continuation, label=f"{label} continuation")
        _check_committed(current, f"{label} continuation")
    raise AssertionError(f"{label}: activation chain did not converge")


def _pin_row(chain: fx.ScratchChain, consumer_fiber: str, key: str) -> dict[str, Any] | None:
    return _one(
        chain.bootstrap,
        "SELECT * FROM v29_cordis.pins WHERE consumer_fiber_id = %s::uuid AND key = %s AND released_at IS NULL",
        (consumer_fiber, key),
    )


def _contribution(chain: fx.ScratchChain, contribution_id: str) -> dict[str, Any] | None:
    return _one(
        chain.bootstrap,
        "SELECT * FROM v29_cordis.contributions WHERE contribution_id = %s::uuid",
        (contribution_id,),
    )


def _case_freeze_readback_replay(chain: fx.ScratchChain, owner: fx.OwnerRef) -> None:
    key = "pin.freeze"
    provider_install, provider_active = _install_active(chain, owner, provides=[key], label="P01 provider")
    consumer_install = fx.install_owned(
        chain.login_connection,
        chain.bootstrap,
        owner,
        requires=[key],
        label="P01 consumer install",
    )
    consumer_fiber = consumer_install.payload["fiber_id"]
    _first, begin_continuation, begin, pending = _start_activation_capture_begin(chain, consumer_fiber, "P01 consumer")
    consumer_active = _finish_activation(chain, begin, consumer_fiber, "P01 consumer")

    pin = _pin_row(chain, consumer_fiber, key)
    check(pin is not None, "P01: live activation pin missing")
    pins_all = fx._read_dicts(
        chain.bootstrap,
        "SELECT pin_id FROM v29_cordis.pins WHERE consumer_fiber_id = %s::uuid AND key = %s",
        (consumer_fiber, key),
    )
    check(len(pins_all) == 1, "P01: expected exactly one activation pin for the consumer key")
    check(pin["consumer_episode_id"] == consumer_active.episode_id, "P01: pin consumer episode mismatch")
    check(pin["consumer_run_id"] is None, "P01: activation pin unexpectedly binds a run")
    check(pin["released_at"] is None, "P01: activation pin is not live")

    service = _contribution(chain, pin["contribution_id"])
    check(service is not None, "P02: pinned provider contribution missing")
    epoch = _one(chain.bootstrap, "SELECT epoch, state FROM v29_cordis.episodes WHERE episode_id = %s::uuid", (service["episode_id"],))
    check(pin["provider_fiber_id"] == service["fiber_id"], "P02: pin provider fiber mismatch")
    check(pin["provider_episode_id"] == service["episode_id"], "P02: pin provider episode mismatch")
    check(epoch is not None and pin["provider_epoch"] == epoch["epoch"], "P02: pin provider epoch mismatch")
    check(pin["contribution_id"] == service["contribution_id"], "P02: pin contribution mismatch")
    check(pin["contract_digest"] == service["contract_digest"], "P02: pin contract digest mismatch")
    check(pin["frozen_descriptor"] == service["descriptor"], "P02: pin frozen descriptor mismatch")
    check(epoch["state"] == "active", "P02: provider episode is not active")

    check(service["descriptor_digest"] == fx.canonical_digest(service["descriptor"]), "P03: descriptor digest recompute mismatch")
    check(service["inverse_digest"] == fx.canonical_digest(service["inverse"]), "P03: inverse digest recompute mismatch")
    check(service["contract_digest"] == fx.canonical_digest(service["contract_version"]), "P03: contract digest recompute mismatch")
    check(pin["contract_digest"] == fx.canonical_digest(service["contract_version"]), "P03: pin contract digest recompute mismatch")
    check(pin["frozen_descriptor"] == service["descriptor"], "P03: pin frozen descriptor is not the provider descriptor")

    def replay() -> tuple[bytes, dict[str, Any], bytes]:
        return fx.advance(
            chain.login_connection,
            begin_continuation.effect_id,
            begin_continuation.envelope,
            commit=True,
            label="P11 activation continuation replay",
        )

    replay_raw, replay_response, _request_bytes = fx.assert_zero_write(chain.bootstrap, replay, label="P11 replay zero-write")
    check(replay_response == begin.response, "P11: activation continuation replay did not return the stored receipt")
    check(replay_raw == begin.raw_response, "P11: replay raw receipt differs from the original")
    request_count = int(
        _one(chain.bootstrap, "SELECT count(*) AS count FROM v29_cordis.requests WHERE effect_id = %s::uuid", (begin_continuation.effect_id,))["count"]
    )
    check(request_count == 1, "P11: replayed activation continuation does not have exactly one receipt")
    pin_count = int(_one(chain.bootstrap, "SELECT count(*) AS count FROM v29_cordis.pins WHERE consumer_fiber_id = %s::uuid", (consumer_fiber,))["count"])
    check(pin_count == 1, "P11: replay created a second pin")


def _resolve_rows(chain: fx.ScratchChain, scope_id: str, key: str) -> list[dict[str, Any]]:
    return fx._read_dicts(
        chain.bootstrap,
        "SELECT * FROM v29_cordis.resolve(%s::uuid, ARRAY[%s]::text[])",
        (scope_id, key),
    )


def _assert_new_admission_refused(chain: fx.ScratchChain, owner: fx.OwnerRef, key: str, label: str) -> None:
    install = fx.install_owned(
        chain.login_connection,
        chain.bootstrap,
        owner,
        requires=[key],
        label=f"{label} late consumer install",
    )
    fiber_id = install.payload["fiber_id"]
    first = fx.reconcile(chain.login_connection, fiber_id, "on", 0, label=f"{label} late on")
    _check_committed(first, f"{label} late on")
    continuation = fx.advance_child(first, chain.login_connection, chain.bootstrap)
    refused = fx.apply_child(chain.login_connection, continuation, label=f"{label} late admission")
    error = refused.response.get("error", {})
    check(
        refused.response.get("v") == 1 and error.get("code") == "dependency_unresolved",
        f"{label}: retiring provider was admitted to a new consumer: {refused.response}",
    )
    episodes = _one(chain.bootstrap, "SELECT count(*) AS count FROM v29_cordis.episodes WHERE fiber_id = %s::uuid", (fiber_id,))
    pins = _one(chain.bootstrap, "SELECT count(*) AS count FROM v29_cordis.pins WHERE consumer_fiber_id = %s::uuid", (fiber_id,))
    check(int(episodes["count"]) == 0, f"{label}: refused admission wrote an episode")
    check(int(pins["count"]) == 0, f"{label}: refused admission wrote a pin")


def _case_withdrawn_provider_frozen_teardown(chain: fx.ScratchChain, owner: fx.OwnerRef) -> None:
    key = "pin.withdrawn"
    provider_install, provider_active = _install_active(chain, owner, provides=[key], label="P04 provider")
    provider_fiber = provider_install.payload["fiber_id"]
    consumer_install, consumer_active = _install_active(chain, owner, requires=[key], label="P04 consumer")
    consumer_fiber = consumer_install.payload["fiber_id"]
    pin = _pin_row(chain, consumer_fiber, key)
    check(pin is not None, "P04: activation pin missing before withdrawal")
    service = _contribution(chain, pin["contribution_id"])

    provider_control = fx.enter_closing(chain.login_connection, chain.bootstrap, provider_fiber, label="P04 provider closing")
    withdrawn = _contribution(chain, service["contribution_id"])
    check(
        withdrawn["state"] == "withdrawn" and withdrawn["withdrawn_at"] is not None and withdrawn["released_at"] is None,
        "P04: provider contribution is not in the withdrawn-but-unreleased state",
    )
    resolved = _resolve_rows(chain, consumer_active.scope_id, key)
    check(len(resolved) == 1 and resolved[0]["available"] is False, "P04: withdrawn provider remains visible to live resolve")
    _assert_new_admission_refused(chain, owner, key, "P04")
    retained = _one(chain.bootstrap, "SELECT released_at FROM v29_cordis.pins WHERE pin_id = %s::uuid", (pin["pin_id"],))
    check(retained["released_at"] is None, "P04: existing pin was not retained across provider withdrawal")

    provider_slot = fx.p6_slot(chain.login_connection, chain.bootstrap, provider_fiber, provider_control, label="P04 provider P6")

    def blocked_provider() -> fx.CommandResult:
        return fx.apply_child(chain.login_connection, provider_slot.continuation, label="P04 provider pin barrier")

    deferred = fx.assert_zero_write(chain.bootstrap, blocked_provider, label="P04 provider pin barrier zero-write")
    _check_deferred(deferred, "P04 provider pin barrier")
    _assert_untouched_continuation(chain.bootstrap, provider_slot.continuation, "P04 provider pin barrier")

    consumer_control = fx.enter_closing(chain.login_connection, chain.bootstrap, consumer_fiber, label="P05 consumer closing")
    resolved_before_release = _resolve_rows(chain, consumer_active.scope_id, key)
    check(
        len(resolved_before_release) == 1 and resolved_before_release[0]["available"] is False,
        "P05: live resolve unexpectedly became available during consumer teardown",
    )
    consumer_slot = fx.p6_slot(chain.login_connection, chain.bootstrap, consumer_fiber, consumer_control, label="P05 consumer P6")
    release = fx.apply_child(chain.login_connection, consumer_slot.continuation, label="P05 frozen pin release")
    _check_committed(release, "P05 frozen pin release")
    release_events = fx._read_dicts(
        chain.bootstrap,
        "SELECT global_seq, payload FROM v29_cordis.events WHERE effect_id = %s::uuid AND event_kind = 'pins_released'",
        (consumer_slot.continuation.effect_id,),
    )
    check(len(release_events) == 1, "P05: pins_released event missing")
    check(release_events[0]["payload"]["activation_pin_ids"] == [pin["pin_id"]], "P05: teardown did not release along the original frozen pin")
    check(release_events[0]["payload"]["run_pin_ids"] == [], "P05: unexpected run pin in activation teardown")
    _close_next(chain, release, "P05 consumer close")
    released_pin = _one(chain.bootstrap, "SELECT released_at FROM v29_cordis.pins WHERE pin_id = %s::uuid", (pin["pin_id"],))
    check(released_pin["released_at"] is not None, "P05: frozen pin was not released by consumer teardown")
    consumer_episode = _one(chain.bootstrap, "SELECT state, closed_at FROM v29_cordis.episodes WHERE episode_id = %s::uuid", (consumer_active.episode_id,))
    check(consumer_episode["state"] == "closed" and consumer_episode["closed_at"] is not None, "P05: consumer episode did not close")

    resumed = fx.apply_child(chain.login_connection, provider_slot.continuation, label="P05 provider inverse after pin release")
    _check_committed(resumed, "P05 provider inverse after pin release")
    inverse_events = fx._read_dicts(
        chain.bootstrap,
        "SELECT global_seq, payload FROM v29_cordis.events WHERE effect_id = %s::uuid AND event_kind = 'contributions_released'",
        (provider_slot.continuation.effect_id,),
    )
    check(len(inverse_events) == 1, "P05: provider inverse event missing")
    check(
        int(inverse_events[0]["global_seq"]) > int(release_events[0]["global_seq"]),
        "P05: provider inverse ordering did not follow the frozen pin release",
    )
    _close_next(chain, resumed, "P05 provider close")
    service_after = _contribution(chain, service["contribution_id"])
    check(
        service_after["state"] == "released" and service_after["released_at"] is not None,
        "P05: provider inverse did not complete after the frozen pin release",
    )


def _partial_consumer(
    chain: fx.ScratchChain,
    owner: fx.OwnerRef,
    key: str,
    label: str,
) -> tuple[str, fx.Continuation, dict[str, Any], dict[str, Any]]:
    install = fx.install_owned(
        chain.login_connection,
        chain.bootstrap,
        owner,
        requires=[key],
        label=f"{label} consumer install",
    )
    fiber_id = install.payload["fiber_id"]
    _first, _begin_continuation, _begin, pending = _start_activation_capture_begin(chain, fiber_id, label)
    pin = _pin_row(chain, fiber_id, key)
    check(pin is not None, f"{label}: partial activation did not write its activation pin")
    service = _contribution(chain, pin["contribution_id"])
    check(service is not None, f"{label}: pinned contribution missing")
    return fiber_id, pending, pin, service


def _attempt_apply(chain: fx.ScratchChain, continuation: fx.Continuation) -> dict[str, Any]:
    try:
        result = fx.apply_child(chain.login_connection, continuation, label="pin tamper attempt")
    except Exception as exc:
        chain.login_connection.rollback()
        sqlstate = _pgcode(exc)
        if sqlstate is None:
            raise
        return {"kind": "exception", "sqlstate": sqlstate, "message": str(exc).splitlines()[0] if str(exc) else ""}
    return {"kind": "response", "response": result.response}


def _assert_pin_rejection(attempt: dict[str, Any], label: str) -> None:
    if attempt["kind"] == "exception":
        check(
            False,
            f"{label}: expected a receipt_conflict/pin_drift rejection response, got SQLSTATE {attempt['sqlstate']} {attempt['message']!r}",
        )
        return
    response = attempt["response"]
    error = response.get("error") if isinstance(response, dict) else None
    detail = error.get("detail", {}) if isinstance(error, dict) else {}
    check(
        response.get("v") == 1
        and isinstance(error, dict)
        and error.get("code") == "receipt_conflict"
        and isinstance(detail, dict)
        and detail.get("reason") == "pin_drift",
        f"{label}: expected receipt_conflict/pin_drift rejection, got {response}",
    )


def _forgery_case(
    chain: fx.ScratchChain,
    owner: fx.OwnerRef,
    key: str,
    label: str,
    mutations: list[tuple[str, tuple[Any, ...]]],
) -> None:
    _fiber_id, pending, pin, service = _partial_consumer(chain, owner, key, label)
    resolved: list[tuple[str, tuple[Any, ...]]] = []
    for statement, params in mutations:
        resolved.append((statement, tuple(pin["pin_id"] if item == "@pin" else service["contribution_id"] if item == "@contribution" else item for item in params)))
    _mutate_bootstrap(chain.bootstrap, resolved)

    def attempt() -> dict[str, Any]:
        return _attempt_apply(chain, pending)

    result = fx.assert_zero_write(chain.bootstrap, attempt, label=f"{label} zero-write")
    _assert_pin_rejection(result, label)


def _case_pin_forgery_passing_tamper_axes(chain: fx.ScratchChain, owner: fx.OwnerRef) -> None:
    """Tamper axes the current kernel rejects before the branch divert.

    These run before the epoch/provider-descriptor axes so that everything the
    kernel can already prove is verified live; the remaining axes are asserted
    with the same strict zero-write rejection criteria afterwards.
    """
    base_key = "pin.tamper.base"
    _install_active(chain, owner, provides=[base_key], label="P07 base provider")

    forged_digest = "b" * 64
    _forgery_case(
        chain,
        owner,
        base_key,
        "P07 contract_digest tamper",
        [("UPDATE v29_cordis.pins SET contract_digest = %s WHERE pin_id = %s::uuid", (forged_digest, "@pin"))],
    )
    _forgery_case(
        chain,
        owner,
        base_key,
        "P08 frozen_descriptor tamper",
        [(
            "UPDATE v29_cordis.pins SET frozen_descriptor = %s::jsonb WHERE pin_id = %s::uuid",
            (_json_text({"capability": "forged", "path": "outside-pin"}), "@pin"),
        )],
    )

    alt_key = "pin.tamper.alternate"
    _alt_install, alt_active = _install_active(chain, owner, provides=[alt_key], label="P10 alternate provider")
    fiber_id, pending, pin, service = _partial_consumer(chain, owner, base_key, "P10")
    fk_legal = _one(
        chain.bootstrap,
        "SELECT EXISTS(SELECT 1 FROM v29_cordis.episodes e WHERE e.fiber_id = %s::uuid AND e.episode_id = %s::uuid) AS legal",
        (alt_active.fiber_id, alt_active.episode_id),
    )
    check(fk_legal["legal"] is True, "P10: alternate provider episode tuple is not FK-valid")
    _mutate_bootstrap(
        chain.bootstrap,
        [(
            "UPDATE v29_cordis.pins SET provider_fiber_id = %s::uuid, provider_episode_id = %s::uuid WHERE pin_id = %s::uuid",
            (alt_active.fiber_id, alt_active.episode_id, pin["pin_id"]),
        )],
    )
    result = fx.assert_zero_write(chain.bootstrap, lambda: _attempt_apply(chain, pending), label="P10 wrong provider episode tuple zero-write")
    _assert_pin_rejection(result, "P10 wrong provider episode tuple")


def _case_pin_forgery_branch_axes(chain: fx.ScratchChain, owner: fx.OwnerRef) -> None:
    base_key = "pin.tamper.branch"
    _install_active(chain, owner, provides=[base_key], label="P06 base provider")
    _forgery_case(
        chain,
        owner,
        base_key,
        "P06 provider_epoch tamper",
        [("UPDATE v29_cordis.pins SET provider_epoch = provider_epoch + 1 WHERE pin_id = %s::uuid", ("@pin",))],
    )

    desc_key = "pin.tamper.descriptor"
    _install_active(chain, owner, provides=[desc_key], label="P09 descriptor provider")
    fiber_id, pending, pin, service = _partial_consumer(chain, owner, desc_key, "P09")
    forged_descriptor = dict(service["descriptor"])
    forged_descriptor["capability"] = "forged_capability"
    _mutate_bootstrap(
        chain.bootstrap,
        [(
            "UPDATE v29_cordis.contributions SET descriptor = %s::jsonb WHERE contribution_id = %s::uuid",
            (_json_text(forged_descriptor), service["contribution_id"]),
        )],
    )
    result = fx.assert_zero_write(chain.bootstrap, lambda: _attempt_apply(chain, pending), label="P09 provider descriptor tamper zero-write")
    _assert_pin_rejection(result, "P09 provider descriptor tamper")


def _live() -> None:
    with fx.scratch_chain("pin") as chain:
        check(chain.postgresql_version_num == 180004, "live PostgreSQL version")
        check(chain.applied == (1, 2, 3, 4, 5, 7), "live G2 chain")
        owner = _world(chain)
        _case_freeze_readback_replay(chain, owner)
        _case_withdrawn_provider_frozen_teardown(chain, owner)
        _case_pin_forgery_passing_tamper_axes(chain, owner)
        _case_pin_forgery_branch_axes(chain, owner)


def main() -> int:
    global CASES
    CASES = 0
    try:
        import v29.migrations as migrations

        try:
            _live()
        except migrations.PostgreSQLUnavailable:
            print("[not_run] v29 g2 b5 pin; reason=postgresql_unavailable; vectors_pass=0")
            return 2
    except (AssertionError, ValueError, TypeError, KeyError) as exc:
        import traceback

        traceback.print_exc()
        print(f"[failed] v29 g2 b5 pin cases={CASES}; error={exc}")
        return 1
    print(f"[passed] v29 g2 b5 pin; cases={CASES}; vectors_pass=0")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
