"""V29 G2 B5.4-I inverse-completeness gate.

The scenarios follow v24/cordis/dp3/test_teardown.py, adapted to the v29
schema and the frozen B5 fixture.  Ordinary lifecycle writes go through the
single authoritative ``v29_cordis.advance`` entrypoint.  Bootstrap SQL is used
only for explicitly identified historical or abnormal fixture facts: inverse
kinds with no production registrar, child tombstones, terminal run/pin facts,
and listener uniqueness probes.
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


def _apply_next(chain: fx.ScratchChain, parent: fx.CommandResult, label: str) -> tuple[fx.Continuation, fx.CommandResult]:
    continuation = fx.advance_child(parent, chain.login_connection, chain.bootstrap)
    result = fx.apply_child(chain.login_connection, continuation, label=label)
    _check_committed(result, label)
    return continuation, result


def _close_next(chain: fx.ScratchChain, parent: fx.CommandResult, label: str) -> tuple[fx.Continuation, fx.CommandResult]:
    continuation, result = _apply_next(chain, parent, label)
    check(result.response["emitted"] == [], f"{label}: close emitted another successor")
    return continuation, result


def _contribution_rows(connection: Any, fiber_id: str, episode_id: str) -> list[dict[str, Any]]:
    return fx._read_dicts(
        connection,
        """
        SELECT contribution_id, fiber_id, episode_id, seq, kind, realm, key,
               descriptor, descriptor_digest, inverse, inverse_digest,
               contract_version, contract_digest, state, withdrawn_at, released_at,
               prev_contribution_id, created_at
        FROM v29_cordis.contributions
        WHERE fiber_id = %s::uuid AND episode_id = %s::uuid
        ORDER BY seq DESC, contribution_id
        """,
        (fiber_id, episode_id),
    )


def _immutable_projection(row: dict[str, Any]) -> dict[str, Any]:
    keys = (
        "contribution_id",
        "fiber_id",
        "episode_id",
        "seq",
        "kind",
        "realm",
        "key",
        "descriptor",
        "descriptor_digest",
        "inverse",
        "inverse_digest",
        "contract_version",
        "contract_digest",
        "prev_contribution_id",
    )
    return {key: row[key] for key in keys}


def _inverse_events(connection: Any, fiber_id: str) -> list[dict[str, Any]]:
    return fx._read_dicts(
        connection,
        """
        SELECT global_seq, effect_id, payload
        FROM v29_cordis.events
        WHERE entity_type = 'fiber' AND entity_id = %s::uuid
          AND event_kind = 'contributions_released'
        ORDER BY global_seq
        """,
        (fiber_id,),
    )


def _assert_inverse_oracle(
    connection: Any,
    fiber_id: str,
    episode_id: str,
    before_rows: list[dict[str, Any]],
    label: str,
) -> None:
    """Prove exact-once strict-desc inverse application for one closing episode."""
    check(bool(before_rows), f"{label}: oracle requires at least one published contribution")
    seqs = [int(row["seq"]) for row in before_rows]
    check(seqs == sorted(seqs, reverse=True) and len(set(seqs)) == len(seqs), f"{label}: baseline is not strict seq DESC")
    expected_ids = [row["contribution_id"] for row in before_rows]
    expected_pos = {contribution_id: index for index, contribution_id in enumerate(expected_ids)}
    seq_by_id = {row["contribution_id"]: int(row["seq"]) for row in before_rows}
    before_projection = {row["contribution_id"]: _immutable_projection(row) for row in before_rows}

    events = _inverse_events(connection, fiber_id)
    concatenated: list[str] = []
    for event_index, event in enumerate(events):
        payload = event["payload"]
        ids = list(payload["contribution_ids"])
        check(1 <= len(ids) <= 32, f"{label}: inverse batch {event_index} violates the 1..32 cap")
        check(len(set(ids)) == len(ids), f"{label}: inverse batch {event_index} duplicates an id")
        check(payload["episode_id"] == episode_id, f"{label}: inverse batch {event_index} episode mismatch")
        batch_seqs = [seq_by_id[contribution_id] for contribution_id in ids]
        check(
            batch_seqs == sorted(batch_seqs, reverse=True) and len(set(batch_seqs)) == len(batch_seqs),
            f"{label}: inverse batch {event_index} is not strict seq DESC",
        )
        batch_positions = [expected_pos[contribution_id] for contribution_id in ids]
        check(
            batch_positions == list(range(batch_positions[0], batch_positions[0] + len(batch_positions))),
            f"{label}: inverse batch {event_index} skips a seq inside the batch",
        )
        check(int(payload["seq_from"]) == batch_seqs[0], f"{label}: inverse batch {event_index} seq_from mismatch")
        check(int(payload["seq_through"]) == batch_seqs[-1], f"{label}: inverse batch {event_index} seq_through mismatch")
        concatenated.extend(ids)

    check(concatenated == expected_ids, f"{label}: concatenated inverse events do not equal the full strict DESC baseline")
    check(len(set(concatenated)) == len(concatenated), f"{label}: an inverse was applied more than once")

    after_rows = _contribution_rows(connection, fiber_id, episode_id)
    check([row["contribution_id"] for row in after_rows] == expected_ids, f"{label}: physical contribution rows changed")
    for row in after_rows:
        contribution_id = row["contribution_id"]
        check(
            _immutable_projection(row) == before_projection[contribution_id],
            f"{label}: immutable ledger fields changed for {contribution_id}",
        )
        check(row["state"] == "released", f"{label}: contribution {contribution_id} is not released")
        check(row["withdrawn_at"] is not None and row["released_at"] is not None, f"{label}: inverse timestamps missing")

    bad = _one(
        connection,
        """
        SELECT count(*) AS count
        FROM v29_cordis.contributions
        WHERE fiber_id = %s::uuid AND episode_id = %s::uuid
          AND (state <> 'released' OR withdrawn_at IS NULL OR released_at IS NULL OR released_at < withdrawn_at)
        """,
        (fiber_id, episode_id),
    )
    check(int(bad["count"]) == 0, f"{label}: released contribution state/timestamp invariant violated")
    live_pins = _one(
        connection,
        """
        SELECT count(*) AS count
        FROM v29_cordis.pins
        WHERE released_at IS NULL
          AND contribution_id IN (
            SELECT contribution_id FROM v29_cordis.contributions
            WHERE fiber_id = %s::uuid AND episode_id = %s::uuid
          )
        """,
        (fiber_id, episode_id),
    )
    check(int(live_pins["count"]) == 0, f"{label}: closing finished with a live pin")
    unreleased = _one(
        connection,
        """
        SELECT count(*) AS count
        FROM v29_cordis.contributions
        WHERE fiber_id = %s::uuid AND episode_id = %s::uuid AND released_at IS NULL
        """,
        (fiber_id, episode_id),
    )
    check(int(unreleased["count"]) == 0, f"{label}: closing finished with an unreleased contribution")
    episode = _one(
        connection,
        "SELECT state, outcome, closed_at FROM v29_cordis.episodes WHERE episode_id = %s::uuid",
        (episode_id,),
    )
    check(
        episode["state"] == "closed" and episode["closed_at"] is not None and episode["outcome"] == "ok",
        f"{label}: episode did not close with projected ok outcome",
    )
    fiber = _one(
        connection,
        "SELECT current_episode_id, want_on, failure, retire_started_at FROM v29_cordis.fibers WHERE fiber_id = %s::uuid",
        (fiber_id,),
    )
    check(fiber["current_episode_id"] is None, f"{label}: fiber current episode was not cleared")
    check(
        fiber["want_on"] is False and fiber["failure"] is None and fiber["retire_started_at"] is None,
        f"{label}: fiber terminal control shape mismatch",
    )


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
    requests = _one(connection, "SELECT count(*) AS count FROM v29_cordis.requests WHERE effect_id = %s::uuid", (continuation.effect_id,))
    events = _one(connection, "SELECT count(*) AS count FROM v29_cordis.events WHERE effect_id = %s::uuid", (continuation.effect_id,))
    children = _one(connection, "SELECT count(*) AS count FROM v29_cordis.effects WHERE parent_effect_id = %s::uuid", (continuation.effect_id,))
    check(int(requests["count"]) == 0, f"{label}: deferred/blocked request wrote a receipt")
    check(int(events["count"]) == 0, f"{label}: deferred/blocked request wrote an event")
    check(int(children["count"]) == 0, f"{label}: deferred/blocked request wrote a successor")


def _world(chain: fx.ScratchChain) -> fx.OwnerRef:
    root = fx.install_root(chain.login_connection, label="inverse root")
    activation = fx.activate(chain.login_connection, chain.bootstrap, root.payload["fiber_id"], label="inverse root activation")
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


def _install_in_db_listener_active(
    chain: fx.ScratchChain,
    owner: fx.OwnerRef,
    listener: dict[str, Any],
    label: str,
) -> tuple[fx.CommandResult, fx.OwnerRef]:
    install = fx.install_owned(
        chain.login_connection,
        chain.bootstrap,
        owner,
        listeners=[listener],
        label=f"{label} install",
    )
    fiber_id = install.payload["fiber_id"]
    first = fx.reconcile(chain.login_connection, fiber_id, "on", 0, label=f"{label} on")
    _check_committed(first, f"{label} on")
    parent = first
    saw_dispatch = False
    for _ in range(96):
        row = fx._continuation_row(chain.bootstrap, parent.effect_id, 0)
        if row is None:
            break
        if row["kind"] != "command_reconcile":
            check(row["kind"] == "dispatch", f"{label}: unexpected non-reconcile continuation {row['kind']}")
            saw_dispatch = True
            break
        continuation = fx.advance_child(parent, chain.login_connection, chain.bootstrap)
        parent = fx.apply_child(chain.login_connection, continuation, label=f"{label} continuation")
        _check_committed(parent, f"{label} continuation")
    else:
        raise AssertionError(f"{label}: activation chain did not converge")
    check(saw_dispatch, f"{label}: in_db listener activation did not emit its dispatch continuation")
    active = fx.active_owner(chain.bootstrap, fiber_id)
    dispatch = _one(
        chain.bootstrap,
        "SELECT status FROM v29_cordis.effects WHERE kind = 'dispatch' ORDER BY created_at DESC LIMIT 1",
    )
    check(dispatch is not None and dispatch["status"] == "succeeded", f"{label}: in_db dispatch is not terminal")
    return install, active


def _mutate_bootstrap(connection: Any, statements: list[tuple[str, tuple[Any, ...]]]) -> None:
    connection.rollback()
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_advisory_xact_lock(24,1)")
        for statement, params in statements:
            cursor.execute(statement, params)
    connection.commit()


def _contribution_insert(contribution_id: uuid.UUID, fiber_id: str, episode_id: str, seq: int, kind: str,
                         inverse: dict[str, Any], *, realm: str | None = None, key: str | None = None,
                         descriptor: dict[str, Any] | None = None, contract_version: str = "1") -> tuple[str, tuple[Any, ...]]:
    descriptor = {} if descriptor is None else descriptor
    return (
        """
        INSERT INTO v29_cordis.contributions(
          contribution_id, fiber_id, episode_id, seq, kind, realm, key,
          descriptor, descriptor_digest, inverse, inverse_digest,
          contract_version, contract_digest
        ) VALUES (
          %s::uuid, %s::uuid, %s::uuid, %s, %s, %s, %s,
          %s::jsonb, %s, %s::jsonb, %s, %s, %s
        )
        """,
        (
            str(contribution_id),
            fiber_id,
            episode_id,
            seq,
            kind,
            realm,
            key,
            _json_text(descriptor),
            fx.canonical_digest(descriptor),
            _json_text(inverse),
            fx.canonical_digest(inverse),
            contract_version,
            fx.canonical_digest(contract_version),
        ),
    )


def _insert_contribution(connection: Any, fiber_id: str, episode_id: str, seq: int, kind: str,
                         inverse: dict[str, Any], *, realm: str | None = None, key: str | None = None,
                         descriptor: dict[str, Any] | None = None, contract_version: str = "1") -> str:
    contribution_id = uuid.uuid4()
    statement, params = _contribution_insert(
        contribution_id,
        fiber_id,
        episode_id,
        seq,
        kind,
        inverse,
        realm=realm,
        key=key,
        descriptor=descriptor,
        contract_version=contract_version,
    )
    _mutate_bootstrap(connection, [(statement, params)])
    return str(contribution_id)


def _attempt_insert_contribution(connection: Any, fiber_id: str, episode_id: str, seq: int, kind: str,
                                 inverse: dict[str, Any], *, realm: str | None = None, key: str | None = None,
                                 descriptor: dict[str, Any] | None = None, contract_version: str = "1") -> Exception | None:
    contribution_id = uuid.uuid4()
    statement, params = _contribution_insert(
        contribution_id,
        fiber_id,
        episode_id,
        seq,
        kind,
        inverse,
        realm=realm,
        key=key,
        descriptor=descriptor,
        contract_version=contract_version,
    )
    connection.rollback()
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_xact_lock(24,1)")
            cursor.execute(statement, params)
    except Exception as exc:
        connection.rollback()
        return exc
    return None


def _pgcode(exc: BaseException) -> str | None:
    return getattr(exc, "sqlstate", None) or getattr(exc, "pgcode", None)


def _case_empty_close(chain: fx.ScratchChain, owner: fx.OwnerRef) -> None:
    install, active = _install_active(chain, owner, label="I01 empty")
    fiber_id = install.payload["fiber_id"]
    before_count = int(_one(chain.bootstrap, "SELECT count(*) AS count FROM v29_cordis.episodes WHERE fiber_id = %s::uuid", (fiber_id,))["count"])
    control = fx.enter_closing(chain.login_connection, chain.bootstrap, fiber_id, label="I01 enter closing")
    drained = fx.drain(chain.login_connection, chain.bootstrap, fiber_id, control, label="I01 drain")
    check(len(drained.steps) == 1, "I01: empty close should take exactly one P6 step")
    episode = _one(
        chain.bootstrap,
        "SELECT state, outcome, closed_at FROM v29_cordis.episodes WHERE episode_id = %s::uuid",
        (active.episode_id,),
    )
    check(episode["state"] == "closed" and episode["closed_at"] is not None, "I01: empty episode did not close")
    check(episode["outcome"] == "ok", "I01: normal retire outcome is not ok")
    fiber = _one(
        chain.bootstrap,
        "SELECT current_episode_id, retire_started_at, want_on, failure FROM v29_cordis.fibers WHERE fiber_id = %s::uuid",
        (fiber_id,),
    )
    check(fiber["current_episode_id"] is None, "I01: current episode was not cleared")
    check(fiber["retire_started_at"] is None and fiber["want_on"] is False and fiber["failure"] is None, "I01: fiber terminal fields mismatch")
    after_count = int(_one(chain.bootstrap, "SELECT count(*) AS count FROM v29_cordis.episodes WHERE fiber_id = %s::uuid", (fiber_id,))["count"])
    check(after_count == before_count, "I01: empty close began another episode")
    inverse_events = _inverse_events(chain.bootstrap, fiber_id)
    check(inverse_events == [], "I01: empty close emitted an inverse event")
    closed_events = fx._read_dicts(
        chain.bootstrap,
        "SELECT payload FROM v29_cordis.events WHERE entity_id = %s::uuid AND event_kind = 'episode_closed'",
        (fiber_id,),
    )
    check(len(closed_events) == 1, "I01: missing episode_closed event")
    check(closed_events[0]["payload"]["outcome"] == "ok" and int(closed_events[0]["payload"]["epoch"]) == 1, "I01: episode_closed payload mismatch")


def _case_inverse_release_and_replay(chain: fx.ScratchChain, owner: fx.OwnerRef) -> None:
    install, active = _install_active(chain, owner, provides=["i02-a", "i02-b"], label="I02 provider")
    fiber_id = install.payload["fiber_id"]
    before_rows = _contribution_rows(chain.bootstrap, fiber_id, active.episode_id)
    check([row["seq"] for row in before_rows] == [1, 0], "I02: service baseline is not seq 1,0")
    control = fx.enter_closing(chain.login_connection, chain.bootstrap, fiber_id, label="I02 enter closing")
    slot = fx.p6_slot(chain.login_connection, chain.bootstrap, fiber_id, control, label="I02 P6 slot")
    first = fx.apply_child(chain.login_connection, slot.continuation, label="I02 inverse")
    _check_committed(first, "I02 inverse")
    check(len(first.response["emitted"]) == 1, "I02: inverse did not emit the close continuation")
    events = _inverse_events(chain.bootstrap, fiber_id)
    check(len(events) == 1, "I02: expected exactly one inverse event before replay")
    check(events[0]["payload"]["contribution_ids"] == [row["contribution_id"] for row in before_rows], "I02: inverse order is not strict 1,0")
    check(int(events[0]["payload"]["seq_from"]) == 1 and int(events[0]["payload"]["seq_through"]) == 0, "I02: inverse seq boundary mismatch")
    released_rows = _contribution_rows(chain.bootstrap, fiber_id, active.episode_id)
    timestamps = {row["contribution_id"]: (row["withdrawn_at"], row["released_at"]) for row in released_rows}
    check(all(row["state"] == "released" for row in released_rows), "I02: inverse did not release both service rows")

    def replay() -> tuple[bytes, dict[str, Any], bytes]:
        return fx.advance(
            chain.login_connection,
            slot.continuation.effect_id,
            slot.continuation.envelope,
            commit=True,
            label="I02 inverse replay",
        )

    replay_raw, replay_response, _ = fx.assert_zero_write(chain.bootstrap, replay, label="I02 inverse replay zero-write")
    check(replay_response == first.response, "I02: reconcile replay did not return the stored receipt")
    check(replay_raw == first.raw_response, "I02: replay raw receipt differs")
    replayed_rows = _contribution_rows(chain.bootstrap, fiber_id, active.episode_id)
    replayed_timestamps = {row["contribution_id"]: (row["withdrawn_at"], row["released_at"]) for row in replayed_rows}
    check(replayed_timestamps == timestamps, "I02: replay rewrote inverse timestamps")
    check(len(_inverse_events(chain.bootstrap, fiber_id)) == 1, "I02: replay duplicated an inverse event")
    request_count = int(_one(chain.bootstrap, "SELECT count(*) AS count FROM v29_cordis.requests WHERE effect_id = %s::uuid", (slot.continuation.effect_id,))["count"])
    check(request_count == 1, "I02: inverse continuation does not have exactly one receipt")

    _close_next(chain, first, "I02 close")
    _assert_inverse_oracle(chain.bootstrap, fiber_id, active.episode_id, before_rows, "I02 oracle")


def _case_activation_pin_and_high_seq_barrier(chain: fx.ScratchChain, owner: fx.OwnerRef) -> None:
    provider_install, provider_active = _install_active(
        chain,
        owner,
        provides=["i03-low", "i03-high"],
        label="I03 provider",
    )
    provider_fiber = provider_install.payload["fiber_id"]
    consumer_install, consumer_active = _install_active(chain, owner, requires=["i03-high"], label="I03 consumer")
    consumer_fiber = consumer_install.payload["fiber_id"]
    pin = _one(
        chain.bootstrap,
        """
        SELECT p.*
        FROM v29_cordis.pins p
        JOIN v29_cordis.contributions c ON c.contribution_id = p.contribution_id
        WHERE p.consumer_fiber_id = %s::uuid AND c.key = 'i03-high'
        """,
        (consumer_fiber,),
    )
    check(pin is not None and pin["released_at"] is None, "I03: live activation pin missing")
    before_rows = _contribution_rows(chain.bootstrap, provider_fiber, provider_active.episode_id)
    check([row["seq"] for row in before_rows] == [1, 0], "I05: high/low baseline order mismatch")

    provider_control = fx.enter_closing(chain.login_connection, chain.bootstrap, provider_fiber, label="I03 provider closing")
    provider_slot = fx.p6_slot(chain.login_connection, chain.bootstrap, provider_fiber, provider_control, label="I03 provider P6")

    def blocked_provider() -> fx.CommandResult:
        return fx.apply_child(chain.login_connection, provider_slot.continuation, label="I03 provider blocked")

    deferred = fx.assert_zero_write(chain.bootstrap, blocked_provider, label="I03 provider pin barrier zero-write")
    _check_deferred(deferred, "I03 provider pin barrier")
    _assert_untouched_continuation(chain.bootstrap, provider_slot.continuation, "I03 provider pin barrier")
    barrier_rows = _contribution_rows(chain.bootstrap, provider_fiber, provider_active.episode_id)
    check(all(row["state"] == "withdrawn" and row["released_at"] is None for row in barrier_rows), "I03: barrier released a contribution")
    check(
        [row for row in barrier_rows if int(row["seq"]) == 0][0]["released_at"] is None,
        "I05: P6 skipped the pinned high seq and released the lower seq",
    )

    consumer_control = fx.enter_closing(chain.login_connection, chain.bootstrap, consumer_fiber, label="I03 consumer closing")
    consumer_slot = fx.p6_slot(chain.login_connection, chain.bootstrap, consumer_fiber, consumer_control, label="I03 consumer P6")
    consumer_release = fx.apply_child(chain.login_connection, consumer_slot.continuation, label="I03 consumer pin release")
    _check_committed(consumer_release, "I03 consumer pin release")
    pin_events = fx._read_dicts(
        chain.bootstrap,
        "SELECT payload FROM v29_cordis.events WHERE effect_id = %s::uuid AND event_kind = 'pins_released'",
        (consumer_slot.continuation.effect_id,),
    )
    check(len(pin_events) == 1, "I03: consumer pin release event missing")
    check(pin_events[0]["payload"]["activation_pin_ids"] == [pin["pin_id"]], "I03: activation pin release id mismatch")
    check(pin_events[0]["payload"]["run_pin_ids"] == [], "I03: unexpected run pin in activation release")
    _close_next(chain, consumer_release, "I03 consumer close")
    pin_after = _one(chain.bootstrap, "SELECT released_at FROM v29_cordis.pins WHERE pin_id = %s::uuid", (pin["pin_id"],))
    check(pin_after["released_at"] is not None, "I03: consumer close did not release the activation pin")

    resumed = fx.apply_child(chain.login_connection, provider_slot.continuation, label="I03 provider resumed")
    _check_committed(resumed, "I03 provider resumed")
    inverse_events = _inverse_events(chain.bootstrap, provider_fiber)
    check(len(inverse_events) == 1, "I03: provider inverse event missing")
    check(
        inverse_events[0]["payload"]["contribution_ids"] == [row["contribution_id"] for row in before_rows],
        "I05: resumed inverse order is not high then low",
    )
    _close_next(chain, resumed, "I03 provider close")
    _assert_inverse_oracle(chain.bootstrap, provider_fiber, provider_active.episode_id, before_rows, "I03/I05 oracle")


def _case_strict_32_plus_1(chain: fx.ScratchChain, owner: fx.OwnerRef) -> None:
    keys = [f"i04-desc-{index:02d}" for index in range(33)]
    install, active = _install_active(chain, owner, provides=keys, label="I04 provider")
    fiber_id = install.payload["fiber_id"]
    before_rows = _contribution_rows(chain.bootstrap, fiber_id, active.episode_id)
    check(len(before_rows) == 33, "I04: expected 33 published contributions")
    check([row["seq"] for row in before_rows] == list(range(32, -1, -1)), "I04: baseline seqs are not 32..0")
    control = fx.enter_closing(chain.login_connection, chain.bootstrap, fiber_id, label="I04 enter closing")
    slot = fx.p6_slot(chain.login_connection, chain.bootstrap, fiber_id, control, label="I04 P6 slot")
    first = fx.apply_child(chain.login_connection, slot.continuation, label="I04 first inverse batch")
    _check_committed(first, "I04 first inverse batch")
    first_events = _inverse_events(chain.bootstrap, fiber_id)
    check(len(first_events) == 1, "I04: first inverse event missing")
    first_payload = first_events[0]["payload"]
    check(first_payload["contribution_ids"] == [row["contribution_id"] for row in before_rows[:32]], "I04: first batch is not seq 32..1")
    check(int(first_payload["seq_from"]) == 32 and int(first_payload["seq_through"]) == 1, "I04: first batch boundaries mismatch")
    unreleased = fx._read_dicts(
        chain.bootstrap,
        "SELECT seq, state FROM v29_cordis.contributions WHERE fiber_id = %s::uuid AND episode_id = %s::uuid AND released_at IS NULL",
        (fiber_id, active.episode_id),
    )
    check(len(unreleased) == 1 and int(unreleased[0]["seq"]) == 0 and unreleased[0]["state"] == "withdrawn", "I04: first batch did not leave exactly seq 0")

    second_continuation, second = _apply_next(chain, first, "I04 second inverse batch")
    second_events = _inverse_events(chain.bootstrap, fiber_id)
    check(len(second_events) == 2, "I04: second inverse event missing")
    second_payload = second_events[1]["payload"]
    check(second_payload["contribution_ids"] == [before_rows[32]["contribution_id"]], "I04: second batch is not exactly seq 0")
    check(int(second_payload["seq_from"]) == 0 and int(second_payload["seq_through"]) == 0, "I04: second batch boundaries mismatch")
    check(second_continuation.effect_id != slot.continuation.effect_id, "I04: continuation identity reused")
    _close_next(chain, second, "I04 close")
    _assert_inverse_oracle(chain.bootstrap, fiber_id, active.episode_id, before_rows, "I04 oracle")


def _case_child_tombstone(chain: fx.ScratchChain, owner: fx.OwnerRef) -> None:
    parent_install, parent_active = _install_active(chain, owner, label="I06 parent")
    parent_fiber = parent_install.payload["fiber_id"]
    child_install, _child_active = _install_active(chain, parent_active, label="I06 child")
    child_fiber = child_install.payload["fiber_id"]
    before_rows = _contribution_rows(chain.bootstrap, parent_fiber, parent_active.episode_id)
    check(len(before_rows) == 1 and before_rows[0]["kind"] == "child", "I06: parent child contribution missing")
    check(before_rows[0]["descriptor"] == {"child_fiber_id": child_fiber}, "I06: child descriptor mismatch")
    check(before_rows[0]["inverse"] == {"op": "dispose_child"}, "I06: child inverse mismatch")

    control = fx.enter_closing(chain.login_connection, chain.bootstrap, parent_fiber, label="I06 parent closing")
    slot = fx.p6_slot(chain.login_connection, chain.bootstrap, parent_fiber, control, label="I06 parent P6")

    def blocked_parent() -> fx.CommandResult:
        return fx.apply_child(chain.login_connection, slot.continuation, label="I06 child-blocked parent")

    deferred = fx.assert_zero_write(chain.bootstrap, blocked_parent, label="I06 child barrier zero-write")
    _check_deferred(deferred, "I06 child barrier")
    _assert_untouched_continuation(chain.bootstrap, slot.continuation, "I06 child barrier")
    blocked_row = _contribution_rows(chain.bootstrap, parent_fiber, parent_active.episode_id)[0]
    check(blocked_row["state"] == "active" and blocked_row["released_at"] is None, "I06: child inverse ran before tombstone")

    _mutate_bootstrap(
        chain.bootstrap,
        [("UPDATE v29_cordis.fibers SET disposed_at = clock_timestamp() WHERE fiber_id = %s::uuid", (child_fiber,))],
    )
    resumed = fx.apply_child(chain.login_connection, slot.continuation, label="I06 resumed parent inverse")
    _check_committed(resumed, "I06 resumed parent inverse")
    inverse_events = _inverse_events(chain.bootstrap, parent_fiber)
    check(len(inverse_events) == 1 and inverse_events[0]["payload"]["contribution_ids"] == [before_rows[0]["contribution_id"]], "I06: child inverse event mismatch")
    child_tombstone = _one(chain.bootstrap, "SELECT disposed_at FROM v29_cordis.fibers WHERE fiber_id = %s::uuid", (child_fiber,))
    check(child_tombstone["disposed_at"] is not None, "I06: child tombstone disappeared")
    _close_next(chain, resumed, "I06 parent close")
    _assert_inverse_oracle(chain.bootstrap, parent_fiber, parent_active.episode_id, before_rows, "I06 oracle")


def _case_listener_inverse(chain: fx.ScratchChain, owner: fx.OwnerRef) -> None:
    listener = {
        "listener_id": "i07-listener",
        "event": "fiber.activated",
        "mode": "parallel",
        "priority": 0,
        "filter": None,
        "sync_reads": False,
        "contract_version": "in_db_v1",
        "exec": {"type": "in_db", "op": "const", "value": {"case": "i07"}},
    }
    install, active = _install_in_db_listener_active(chain, owner, listener, "I07 listener")
    fiber_id = install.payload["fiber_id"]
    before_rows = _contribution_rows(chain.bootstrap, fiber_id, active.episode_id)
    check(len(before_rows) == 1 and before_rows[0]["kind"] == "listener", "I07: listener contribution missing")
    row_before = before_rows[0]
    control = fx.enter_closing(chain.login_connection, chain.bootstrap, fiber_id, label="I07 listener closing")
    withdrawn = _contribution_rows(chain.bootstrap, fiber_id, active.episode_id)[0]
    check(withdrawn["state"] == "withdrawn" and withdrawn["released_at"] is None, "I07: listener was not withdrawn before inverse")
    check(withdrawn["descriptor"] == row_before["descriptor"] and withdrawn["inverse"] == row_before["inverse"], "I07: withdrawal rewrote listener ledger data")

    duplicate_error = _attempt_insert_contribution(
        chain.bootstrap,
        fiber_id,
        active.episode_id,
        1,
        "listener",
        row_before["inverse"],
        descriptor=row_before["descriptor"],
        contract_version=row_before["contract_version"],
    )
    check(duplicate_error is not None, "I07: duplicate listener address was accepted before release")
    check(_pgcode(duplicate_error) == "23505", "I07: duplicate listener before release did not fail with 23505")

    slot = fx.p6_slot(chain.login_connection, chain.bootstrap, fiber_id, control, label="I07 listener P6")
    released = fx.apply_child(chain.login_connection, slot.continuation, label="I07 listener inverse")
    _check_committed(released, "I07 listener inverse")
    inverse_events = _inverse_events(chain.bootstrap, fiber_id)
    check(len(inverse_events) == 1 and inverse_events[0]["payload"]["contribution_ids"] == [row_before["contribution_id"]], "I07: listener inverse event mismatch")
    released_row = _contribution_rows(chain.bootstrap, fiber_id, active.episode_id)[0]
    check(released_row["state"] == "released" and released_row["released_at"] is not None, "I07: listener inverse did not release")
    check(released_row["descriptor"] == row_before["descriptor"] and released_row["inverse"] == row_before["inverse"], "I07: inverse rewrote listener ledger data")

    success_error = _attempt_insert_contribution(
        chain.bootstrap,
        fiber_id,
        active.episode_id,
        1,
        "listener",
        row_before["inverse"],
        descriptor=row_before["descriptor"],
        contract_version=row_before["contract_version"],
    )
    check(success_error is None, f"I07: listener address was still occupied after release: {success_error}")
    chain.bootstrap.rollback()
    _close_next(chain, released, "I07 listener close")
    _assert_inverse_oracle(chain.bootstrap, fiber_id, active.episode_id, before_rows, "I07 oracle")


def _case_unknown_inverse(chain: fx.ScratchChain, owner: fx.OwnerRef) -> None:
    install, active = _install_active(chain, owner, provides=["i08-low-service"], label="I08 unknown host")
    fiber_id = install.payload["fiber_id"]
    inverse = {"op": "unknown", "debt": {"reason": "i08-fixture"}}
    _insert_contribution(
        chain.bootstrap,
        fiber_id,
        active.episode_id,
        1,
        "service",
        inverse,
        realm="root",
        key="i08-unknown-service",
    )
    control = fx.enter_closing(chain.login_connection, chain.bootstrap, fiber_id, label="I08 closing")
    debt = _one(
        chain.bootstrap,
        """
        SELECT * FROM v29_cordis.debts
        WHERE fiber_id = %s::uuid AND episode_id = %s::uuid AND kind = 'inverse'
        """,
        (fiber_id, active.episode_id),
    )
    check(debt is not None and debt["state"] == "open" and debt["reason_code"] == "inverse_unknown_debt", "I08: inverse/open debt projection missing")
    slot = fx.p6_slot(chain.login_connection, chain.bootstrap, fiber_id, control, label="I08 P6")
    before = fx.snapshot(chain.bootstrap)
    blocked = fx.apply_child(chain.login_connection, slot.continuation, label="I08 blocked unknown")
    check(
        blocked.response.get("v") == 1
        and blocked.response.get("error", {}).get("code") == "blocked_unknown"
        and blocked.response.get("error", {}).get("detail", {}).get("reason") == "inverse",
        f"I08: P6 did not return blocked_unknown for inverse: {blocked.response}",
    )
    check(fx.snapshot(chain.bootstrap) == before, "I08: blocked_unknown wrote persistent state")
    _assert_untouched_continuation(chain.bootstrap, slot.continuation, "I08 blocked unknown")
    contributions = fx._read_dicts(
        chain.bootstrap,
        """
        SELECT seq, kind, key, state, withdrawn_at, released_at
        FROM v29_cordis.contributions
        WHERE fiber_id = %s::uuid AND episode_id = %s::uuid
        ORDER BY seq DESC
        """,
        (fiber_id, active.episode_id),
    )
    check(len(contributions) == 2, "I08: expected high unknown plus low supported service")
    check(
        int(contributions[0]["seq"]) == 1
        and contributions[0]["key"] == "i08-unknown-service"
        and contributions[0]["state"] == "withdrawn"
        and contributions[0]["released_at"] is None,
        "I08: unknown inverse was released",
    )
    check(
        int(contributions[1]["seq"]) == 0
        and contributions[1]["key"] == "i08-low-service"
        and contributions[1]["state"] == "withdrawn"
        and contributions[1]["released_at"] is None,
        "I05/I08: high unknown seq was bypassed and the lower seq was released",
    )

    def repeat_blocked() -> fx.CommandResult:
        return fx.apply_child(chain.login_connection, slot.continuation, label="I08 repeated blocked unknown")

    repeated = fx.assert_zero_write(chain.bootstrap, repeat_blocked, label="I08 repeated blocked zero-write")
    check(repeated.response == blocked.response, "I08: repeated blocked response changed")
    debt_count = int(_one(
        chain.bootstrap,
        "SELECT count(*) AS count FROM v29_cordis.debts WHERE fiber_id = %s::uuid AND episode_id = %s::uuid AND kind = 'inverse'",
        (fiber_id, active.episode_id),
    )["count"])
    check(debt_count == 1, "I08: repeated blocked P6 duplicated inverse debt")


def _case_unsupported_inverse(chain: fx.ScratchChain, owner: fx.OwnerRef) -> None:
    cases = (
        ("cell", {"op": "restore_prev"}, "withdrawn"),
        ("reservation", {"op": "release_reservation"}, "active"),
    )
    for index, (kind, inverse, expected_state) in enumerate(cases):
        install, active = _install_active(chain, owner, label=f"I09 {kind}")
        fiber_id = install.payload["fiber_id"]
        contribution_id = _insert_contribution(chain.bootstrap, fiber_id, active.episode_id, 0, kind, inverse)
        control = fx.enter_closing(chain.login_connection, chain.bootstrap, fiber_id, label=f"I09 {kind} closing")
        slot = fx.p6_slot(chain.login_connection, chain.bootstrap, fiber_id, control, label=f"I09 {kind} P6")
        before = fx.snapshot(chain.bootstrap)
        caught: Exception | None = None
        try:
            fx.apply_child(chain.login_connection, slot.continuation, label=f"I09 {kind} unsupported")
        except Exception as exc:
            caught = exc
            chain.login_connection.rollback()
        check(caught is not None, f"I09 {kind}: unsupported inverse did not raise")
        check(_pgcode(caught) == "0A000", f"I09 {kind}: unsupported inverse SQLSTATE was {_pgcode(caught)}")
        check(fx.snapshot(chain.bootstrap) == before, f"I09 {kind}: unsupported inverse wrote before rolling back")
        _assert_untouched_continuation(chain.bootstrap, slot.continuation, f"I09 {kind} unsupported")
        contribution = _one(
            chain.bootstrap,
            "SELECT state, withdrawn_at, released_at FROM v29_cordis.contributions WHERE contribution_id = %s::uuid",
            (contribution_id,),
        )
        check(contribution["state"] == expected_state, f"I09 {kind}: unexpected withdrawal state")
        check(contribution["released_at"] is None, f"I09 {kind}: unsupported inverse was released")
        check(index in (0, 1), f"I09 {kind}: case accounting impossible")


def _case_inverse_rollback(chain: fx.ScratchChain, owner: fx.OwnerRef) -> None:
    install, active = _install_active(chain, owner, provides=["i10-a", "i10-b"], label="I10 provider")
    fiber_id = install.payload["fiber_id"]
    before_rows = _contribution_rows(chain.bootstrap, fiber_id, active.episode_id)
    control = fx.enter_closing(chain.login_connection, chain.bootstrap, fiber_id, label="I10 closing")
    slot = fx.p6_slot(chain.login_connection, chain.bootstrap, fiber_id, control, label="I10 P6")
    committed_baseline = fx.snapshot(chain.bootstrap)
    pending = fx.apply_child(chain.login_connection, slot.continuation, commit=False, label="I10 uncommitted inverse")
    _check_committed(pending, "I10 uncommitted inverse")
    chain.login_connection.rollback()
    check(fx.snapshot(chain.bootstrap) == committed_baseline, "I10: inverse rollback left committed writes")
    _assert_untouched_continuation(chain.bootstrap, slot.continuation, "I10 rollback")
    still_withdrawn = _contribution_rows(chain.bootstrap, fiber_id, active.episode_id)
    check(all(row["state"] == "withdrawn" and row["released_at"] is None for row in still_withdrawn), "I10: rollback failed to restore inverse release")

    committed = fx.apply_child(chain.login_connection, slot.continuation, label="I10 committed inverse")
    _check_committed(committed, "I10 committed inverse")
    post_inverse = fx.snapshot(chain.bootstrap)
    close_continuation = fx.advance_child(committed, chain.login_connection, chain.bootstrap)
    close_pending = fx.apply_child(chain.login_connection, close_continuation, commit=False, label="I10 uncommitted close")
    _check_committed(close_pending, "I10 uncommitted close")
    check(close_pending.response["emitted"] == [], "I10: uncommitted close emitted a successor")
    chain.login_connection.rollback()
    check(fx.snapshot(chain.bootstrap) == post_inverse, "I10: close rollback left committed writes")
    _assert_untouched_continuation(chain.bootstrap, close_continuation, "I10 close rollback")
    episode_after_rollback = _one(
        chain.bootstrap,
        "SELECT state, closed_at FROM v29_cordis.episodes WHERE episode_id = %s::uuid",
        (active.episode_id,),
    )
    fiber_after_rollback = _one(
        chain.bootstrap,
        "SELECT current_episode_id FROM v29_cordis.fibers WHERE fiber_id = %s::uuid",
        (fiber_id,),
    )
    check(episode_after_rollback["state"] == "closing" and episode_after_rollback["closed_at"] is None, "I10: close rollback did not restore the closing episode")
    check(fiber_after_rollback["current_episode_id"] == active.episode_id, "I10: close rollback did not restore current episode")

    close_committed = fx.apply_child(chain.login_connection, close_continuation, label="I10 committed close")
    _check_committed(close_committed, "I10 committed close")
    check(close_committed.response["emitted"] == [], "I10: committed close emitted a successor")
    _assert_inverse_oracle(chain.bootstrap, fiber_id, active.episode_id, before_rows, "I10 oracle")


def _insert_pin_order_fixture(
    connection: Any,
    consumer: fx.OwnerRef,
    contribution: dict[str, Any],
) -> tuple[list[uuid.UUID], uuid.UUID, dict[Any, uuid.UUID], list[uuid.UUID]]:
    epoch_row = _one(connection, "SELECT epoch FROM v29_cordis.episodes WHERE episode_id = %s::uuid", (contribution["episode_id"],))
    provider_epoch = int(epoch_row["epoch"])
    descriptor_json = _json_text(contribution["descriptor"])
    run_ids = [uuid.UUID(f"00000000-0000-4000-8000-{0x2000 + index:012x}") for index in range(29)]
    double_run = uuid.UUID("00000000-0000-4000-8000-000000003000")
    pins: dict[Any, uuid.UUID] = {}
    activation_pins: list[uuid.UUID] = []
    statements: list[tuple[str, tuple[Any, ...]]] = []

    run_sql = """
        INSERT INTO v29_cordis.runs(
          run_id, owner_fiber_id, owner_episode_id, scope_id, spawn_key,
          status, state, remaining_steps, ended_at
        ) VALUES (%s::uuid, %s::uuid, %s::uuid, %s::uuid, %s, 'terminal_success', '{}'::jsonb, 0, clock_timestamp())
    """
    pin_sql = """
        INSERT INTO v29_cordis.pins(
          pin_id, consumer_run_id, key, contribution_id,
          provider_fiber_id, provider_episode_id, provider_epoch, contract_digest, frozen_descriptor
        ) VALUES (%s::uuid, %s::uuid, %s, %s::uuid, %s::uuid, %s::uuid, %s, %s, %s::jsonb)
    """
    activation_sql = """
        INSERT INTO v29_cordis.pins(
          pin_id, consumer_fiber_id, consumer_episode_id, key, contribution_id,
          provider_fiber_id, provider_episode_id, provider_epoch, contract_digest, frozen_descriptor
        ) VALUES (%s::uuid, %s::uuid, %s::uuid, %s, %s::uuid, %s::uuid, %s::uuid, %s, %s, %s::jsonb)
    """

    def add_run(run_id: uuid.UUID, spawn_key: str) -> None:
        statements.append((run_sql, (str(run_id), consumer.fiber_id, consumer.episode_id, consumer.scope_id, spawn_key)))

    def add_run_pin(run_id: uuid.UUID, key: str) -> uuid.UUID:
        pin_id = uuid.uuid4()
        statements.append((pin_sql, (
            str(pin_id),
            str(run_id),
            key,
            contribution["contribution_id"],
            contribution["fiber_id"],
            contribution["episode_id"],
            provider_epoch,
            contribution["contract_digest"],
            descriptor_json,
        )))
        return pin_id

    for index, run_id in enumerate(run_ids):
        add_run(run_id, f"i11-order-run-{index}")
        pins[run_id] = add_run_pin(run_id, f"r{index}")
    add_run(double_run, "i11-order-double")
    for key in ("r-b", "r-a"):
        pins[(double_run, key)] = add_run_pin(double_run, key)
    for key in ("a0", "a1"):
        pin_id = uuid.uuid4()
        activation_pins.append(pin_id)
        statements.append((activation_sql, (
            str(pin_id),
            consumer.fiber_id,
            consumer.episode_id,
            key,
            contribution["contribution_id"],
            contribution["fiber_id"],
            contribution["episode_id"],
            provider_epoch,
            contribution["contract_digest"],
            descriptor_json,
        )))
    _mutate_bootstrap(connection, statements)
    return run_ids, double_run, pins, activation_pins


def _case_pin_ordering_and_combined_cap(chain: fx.ScratchChain, owner: fx.OwnerRef) -> None:
    provider_install, _provider_active = _install_active(chain, owner, provides=["i11-order-svc"], label="I11 provider")
    provider_fiber = provider_install.payload["fiber_id"]
    contribution = _one(
        chain.bootstrap,
        "SELECT * FROM v29_cordis.contributions WHERE fiber_id = %s::uuid AND kind = 'service' AND key = 'i11-order-svc'",
        (provider_fiber,),
    )
    consumer_install, consumer_active = _install_active(chain, owner, label="I11 consumer")
    consumer_fiber = consumer_install.payload["fiber_id"]
    control = fx.enter_closing(chain.login_connection, chain.bootstrap, consumer_fiber, label="I11 consumer closing")
    run_ids, double_run, pins, activation_pins = _insert_pin_order_fixture(chain.bootstrap, consumer_active, contribution)

    slot = fx.p6_slot(chain.login_connection, chain.bootstrap, consumer_fiber, control, label="I11 first P6")
    first = fx.apply_child(chain.login_connection, slot.continuation, label="I11 first pin batch")
    _check_committed(first, "I11 first pin batch")
    first_event = _one(
        chain.bootstrap,
        "SELECT payload FROM v29_cordis.events WHERE effect_id = %s::uuid AND event_kind = 'pins_released'",
        (slot.continuation.effect_id,),
    )
    check(first_event is not None, "I11: first pins_released event missing")
    first_payload = first_event["payload"]
    expected_run_order = [str(pins[run_id]) for run_id in sorted(run_ids, key=lambda value: value.hex)]
    expected_run_order.extend([str(pins[(double_run, "r-a")]), str(pins[(double_run, "r-b")])])
    check(first_payload["run_pin_ids"] == expected_run_order, "I11: run pins are not ordered by run/key")
    check(first_payload["activation_pin_ids"] == [str(activation_pins[0])], "I11: first activation pin mismatch")
    check(len(first_payload["run_pin_ids"]) + len(first_payload["activation_pin_ids"]) == 32, "I11: combined pin batch is not exactly 32")
    first_activation = _one(chain.bootstrap, "SELECT released_at FROM v29_cordis.pins WHERE pin_id = %s::uuid", (str(activation_pins[0]),))
    second_activation = _one(chain.bootstrap, "SELECT released_at FROM v29_cordis.pins WHERE pin_id = %s::uuid", (str(activation_pins[1]),))
    check(first_activation["released_at"] is not None, "I11: first activation pin was not released")
    check(second_activation["released_at"] is None, "I11: combined cap released the 33rd pin early")

    _second_continuation, second = _apply_next(chain, first, "I11 second pin batch")
    second_event = _one(
        chain.bootstrap,
        "SELECT payload FROM v29_cordis.events WHERE effect_id = %s::uuid AND event_kind = 'pins_released'",
        (_second_continuation.effect_id,),
    )
    check(second_event is not None, "I11: second pins_released event missing")
    second_payload = second_event["payload"]
    check(second_payload["run_pin_ids"] == [], "I11: second batch unexpectedly contains run pins")
    check(second_payload["activation_pin_ids"] == [str(activation_pins[1])], "I11: second activation pin mismatch")
    all_pin_ids = first_payload["run_pin_ids"] + first_payload["activation_pin_ids"] + second_payload["run_pin_ids"] + second_payload["activation_pin_ids"]
    check(len(all_pin_ids) == 33 and len(set(all_pin_ids)) == 33, "I11: pin release sequence is not exactly-once")
    _close_next(chain, second, "I11 consumer close")
    unreleased = _one(
        chain.bootstrap,
        """
        SELECT count(*) AS count
        FROM v29_cordis.pins p
        WHERE p.contribution_id = %s::uuid AND p.released_at IS NULL
        """,
        (contribution["contribution_id"],),
    )
    check(int(unreleased["count"]) == 0, "I11: fixture pins remain unreleased")
    pin_count = int(_one(chain.bootstrap, "SELECT count(*) AS count FROM v29_cordis.pins WHERE contribution_id = %s::uuid", (contribution["contribution_id"],))["count"])
    check(pin_count == 33, "I11: physical pin rows were not preserved")


def _live() -> None:
    with fx.scratch_chain("inverse") as chain:
        check(chain.postgresql_version_num == 180004, "live PostgreSQL version")
        check(chain.applied == (1, 2, 3, 4, 5, 7), "live G2 chain")
        owner = _world(chain)
        _case_empty_close(chain, owner)
        _case_inverse_release_and_replay(chain, owner)
        _case_activation_pin_and_high_seq_barrier(chain, owner)
        _case_strict_32_plus_1(chain, owner)
        _case_child_tombstone(chain, owner)
        _case_listener_inverse(chain, owner)
        _case_unknown_inverse(chain, owner)
        _case_unsupported_inverse(chain, owner)
        _case_inverse_rollback(chain, owner)
        _case_pin_ordering_and_combined_cap(chain, owner)


def main() -> int:
    global CASES
    CASES = 0
    try:
        import v29.migrations as migrations  # noqa: F401
        try:
            _live()
        except migrations.PostgreSQLUnavailable:
            print("[not_run] v29 g2 b5 inverse; reason=postgresql_unavailable; vectors_pass=0")
            return 2
    except (AssertionError, ValueError, TypeError, KeyError) as exc:
        import traceback

        traceback.print_exc()
        print(f"[failed] v29 g2 b5 inverse cases={CASES}; error={exc}")
        return 1
    print(f"[passed] v29 g2 b5 inverse; cases={CASES}; vectors_pass=0")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
