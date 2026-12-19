"""V29 G2 B5.4-D debt gate.

Proves the observable Cordis debt projections for legal unknown listener
settlements, unknown-inverse close projection, replay/readback idempotence,
rollback atomicity, contribution retention, and the live dispose barrier.  The
execution debt writer is exercised through real run/claim/unknown settlements
after one explicitly labelled historical ``chat_tool`` install fixture; fresh
non-neutral policy admission is separately proven to be outside B5 authority
and is not claimed.  The gate also does not fabricate G4 successor-readiness,
operator-resolution, or delivery authorities: absent surfaces are reported as
non-claims rather than being modelled in test code.
"""

from __future__ import annotations

import hashlib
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


def _uuid_text(value: Any) -> str:
    return str(value)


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
            str(contribution_id), fiber_id, episode_id, seq, kind, realm, key,
            _json_text(descriptor), fx.canonical_digest(descriptor),
            _json_text(inverse), fx.canonical_digest(inverse),
            contract_version, fx.canonical_digest(contract_version),
        ),
    )


def _insert_contribution(connection: Any, fiber_id: str, episode_id: str, seq: int, kind: str,
                         inverse: dict[str, Any], *, realm: str | None = None, key: str | None = None,
                         descriptor: dict[str, Any] | None = None, contract_version: str = "1") -> str:
    contribution_id = uuid.uuid4()
    statement, params = _contribution_insert(
        contribution_id, fiber_id, episode_id, seq, kind, inverse,
        realm=realm, key=key, descriptor=descriptor, contract_version=contract_version,
    )
    _mutate_bootstrap(connection, [(statement, params)])
    return str(contribution_id)


def _contract(version: str = "1", *, concurrent: bool = True) -> dict[str, Any]:
    return {
        "contract_version": version,
        "handler_digest": "a" * 64,
        "replay": {"repeat": True, "concurrent": concurrent},
    }


def _install_custom(connection: Any, owner: fx.OwnerRef, *, provides: list[dict[str, Any]] | None = None,
                    requires: list[str] | None = None, contracts: dict[str, Any] | None = None,
                    policy_ref: str | None = None, identity: str, label: str) -> fx.CommandResult:
    payload = {
        "install_id": str(uuid.uuid4()),
        "fiber_id": str(uuid.uuid4()),
        "scope": {"mode": "existing", "id": owner.scope_id},
        "owner": {"fiber_id": owner.fiber_id, "episode_id": owner.episode_id},
        "identity": identity,
        "version": "1",
        "manifest": {
            "requires": list(requires or []),
            "provides": list(provides or []),
            "priority": 0,
            "check": {},
        },
        "artifact_digest": "a" * 64,
        "artifact_kind": "process_invoke",
        "contracts": dict(contracts or {}),
        "policy_ref": policy_ref,
        "overlay": {},
    }
    return fx._advance_command(
        connection,
        "command_install",
        payload,
        f"b5d/install/{uuid.uuid4().hex}",
        label=label,
    )


def _drive_activation(chain: fx.ScratchChain, fiber_id: str, expected_kind: str, label: str) -> dict[str, Any]:
    first = fx.reconcile(chain.login_connection, fiber_id, "on", fx._fiber_control_seq(chain.bootstrap, fiber_id), label=f"{label} on")
    check(first.response.get("disposition") == "committed", f"{label}: activation on did not commit: {first.response}")
    parent = first
    for _ in range(16):
        row = fx._continuation_row(chain.bootstrap, parent.effect_id, 0)
        check(row is not None, f"{label}: activation chain ended before {expected_kind}")
        if row["kind"] == expected_kind:
            return row
        check(row["kind"] == "command_reconcile", f"{label}: unexpected activation successor {row['kind']}")
        continuation = fx.advance_child(parent, chain.login_connection, chain.bootstrap)
        parent = fx.apply_child(chain.login_connection, continuation, label=f"{label} activation child")
        check(parent.response.get("disposition") == "committed", f"{label}: activation child did not commit: {parent.response}")
    raise AssertionError(f"{label}: activation chain exceeded 16 steps")


def _host_listener_fixture(chain: fx.ScratchChain, owner: fx.OwnerRef, label: str) -> tuple[fx.CommandResult, fx.OwnerRef, dict[str, Any], dict[str, Any]]:
    listener_id = f"{label.lower().replace(' ', '-')}-{uuid.uuid4().hex[:8]}"
    listener = {
        "listener_id": listener_id,
        "event": "fiber.activated",
        "mode": "parallel",
        "priority": 0,
        "filter": None,
        "exec": {"type": "host", "capability": "listener_call"},
        "sync_reads": False,
        "contract_version": "d-host-v1",
    }
    install = fx.install_owned(chain.login_connection, chain.bootstrap, owner, listeners=[listener], label=f"{label} install")
    dispatch_row = _drive_activation(chain, install.payload["fiber_id"], "dispatch", label)
    rows = fx._read_dicts(
        chain.bootstrap,
        """
        SELECT effect_id::text AS effect_id, parent_effect_id::text AS parent_effect_id,
               fiber_id::text AS fiber_id, episode_id::text AS episode_id, status, input
        FROM v29_cordis.effects
        WHERE kind='listener_call' AND parent_effect_id=%s::uuid
        ORDER BY ordinal
        """,
        (dispatch_row["effect_id"],),
    )
    check(len(rows) == 1 and rows[0]["status"] == "ready", f"{label}: host listener_call row missing or not ready")
    active = fx.active_owner(chain.bootstrap, install.payload["fiber_id"])
    return install, active, dispatch_row, rows[0]


def _replay_same(chain: fx.ScratchChain, effect_id: str, envelope: dict[str, Any], label: str) -> dict[str, Any]:
    runtime = fx.open_login(chain.cluster, "v29_runtime")
    try:
        before = fx.snapshot(chain.bootstrap)
        _raw, response, _request = fx.advance(runtime.connection, effect_id, envelope, label=f"{label} replay")
        check(response.get("disposition") == "replay", f"{label}: exact settlement reread was not replay: {response}")
        check(fx.snapshot(chain.bootstrap) == before, f"{label}: settlement replay wrote persistent state")
        return response
    finally:
        runtime.connection.close()


def _debt_rows(connection: Any, *, kind: str, fiber_id: str | None = None, episode_id: str | None = None,
               effect_id: str | None = None, run_id: str | None = None) -> list[dict[str, Any]]:
    clauses = ["kind = %s"]
    params: list[Any] = [kind]
    if fiber_id is not None:
        clauses.append("fiber_id = %s::uuid")
        params.append(fiber_id)
    if episode_id is not None:
        clauses.append("episode_id = %s::uuid")
        params.append(episode_id)
    if effect_id is not None:
        clauses.append("effect_id = %s::uuid")
        params.append(effect_id)
    if run_id is not None:
        clauses.append("run_id = %s::uuid")
        params.append(run_id)
    return fx._read_dicts(
        connection,
        "SELECT * FROM v29_cordis.debts WHERE " + " AND ".join(clauses) + " ORDER BY debt_id",
        tuple(params),
    )


def _expected_debt_id(prefix: str, object_id: str) -> str:
    return str(uuid.UUID(hashlib.md5((prefix + object_id).encode("utf-8")).hexdigest()))


def _check_open_debt(row: dict[str, Any], *, kind: str, reason: str, principal: str,
                     fiber_id: str, episode_id: str, label: str) -> None:
    check(row["kind"] == kind and row["state"] == "open", f"{label}: debt kind/state mismatch")
    check(row["reason_code"] == reason, f"{label}: debt reason mismatch")
    check(row["principal"] == principal, f"{label}: debt principal is not the original requesting login")
    check(_uuid_text(row["fiber_id"]) == fiber_id, f"{label}: debt fiber mismatch")
    check(_uuid_text(row["episode_id"]) == episode_id, f"{label}: debt episode mismatch")
    check(row["external_obligation_id"] is None, f"{label}: forged external obligation reference")
    check(row["evidence_ref"] is None, f"{label}: forged evidence reference")
    check(row["resolved_at"] is None and row["resolution_ref"] is None, f"{label}: forged resolution reference")


def _check_no_resolution_rows(connection: Any, label: str) -> None:
    row = _one(connection, "SELECT count(*) AS count FROM v29_cordis.debt_resolutions")
    check(row is not None and int(row["count"]) == 0, f"{label}: debt_resolutions changed")


def _case_dispatch_unknown(chain: fx.ScratchChain, owner: fx.OwnerRef) -> None:
    install, active, dispatch_row, listener_row = _host_listener_fixture(chain, owner, "D01 dispatch unknown")
    effect_id = listener_row["effect_id"]
    expected_id = _expected_debt_id("v29.debt.unknown_effect.v1/", effect_id)

    # Use one claimed effect for both rollback and committed settlement.  The
    # rolled-back attempt must leave the claim intact; committing the same legal
    # envelope afterwards then proves the effect write and debt write are atomic
    # without creating a second activation listener in the shared scope.
    runtime = fx.open_login(chain.cluster, "v29_runtime")
    try:
        _raw, claim_response, _request = fx.advance(runtime.connection, effect_id, fx.claim(5000), label="D01 claim")
        check(
            claim_response.get("v") == 1
            and claim_response.get("disposition") == "claimed"
            and claim_response.get("effect_id") == str(effect_id)
            and isinstance(claim_response.get("claim"), dict),
            f"D01: legal claim failed: {claim_response}",
        )
        envelope = fx.unknown({"kind": "listener_call"}, claim_response["claim"])
        before = fx.snapshot(chain.bootstrap)
        fx.advance(runtime.connection, effect_id, envelope, commit=False, label="D01 rollback unknown")
        runtime.connection.rollback()
        check(fx.snapshot(chain.bootstrap) == before, "D01 rollback: effect write/debt write were not atomic")
        check(len(_debt_rows(chain.bootstrap, kind="dispatch", effect_id=effect_id)) == 0,
              "D01 rollback: rolled-back settlement left a dispatch debt")
        row = _one(chain.bootstrap, "SELECT status, settled_at FROM v29_cordis.effects WHERE effect_id=%s::uuid", (effect_id,))
        check(row is not None and row["status"] == "claimed" and row["settled_at"] is None,
              "D01 rollback: rolled-back settlement changed effect state")

        _raw, response, _request = fx.advance(runtime.connection, effect_id, envelope, label="D01 committed unknown")
        check(
            response.get("v") == 1
            and response.get("disposition") == "committed"
            and response.get("effect_id") == str(effect_id),
            f"D01: unknown settlement did not commit after rollback: {response}",
        )
    finally:
        runtime.connection.close()

    effect = _one(chain.bootstrap, "SELECT status, outcome, settled_at FROM v29_cordis.effects WHERE effect_id=%s::uuid", (effect_id,))
    check(effect is not None and effect["status"] == "unknown", "D01: listener effect is not persistently unknown")
    check(effect["outcome"]["class"] == "unknown" and effect["settled_at"] is not None, "D01: unknown outcome not persisted")

    debts = _debt_rows(chain.bootstrap, kind="dispatch", effect_id=effect_id)
    check(len(debts) == 1, "D01: unknown listener settlement did not project exactly one dispatch/open debt")
    debt = debts[0]
    _check_open_debt(debt, kind="dispatch", reason="unknown_effect_debt", principal=chain.login,
                     fiber_id=install.payload["fiber_id"], episode_id=active.episode_id, label="D01")
    check(_uuid_text(debt["debt_id"]) == expected_id, "D01: dispatch debt id is not the deterministic effect projection")
    check(_uuid_text(debt["effect_id"]) == effect_id and debt["run_id"] is None, "D01: dispatch debt effect/run references wrong")
    _check_no_resolution_rows(chain.bootstrap, "D01")

    # Independent SQL readback and exact replay are both non-writing.
    readback = _debt_rows(chain.bootstrap, kind="dispatch", effect_id=effect_id)
    check(readback == debts, "D01: independent debt readback changed the projection")
    _replay_same(chain, effect_id, envelope, "D01")
    check(len(_debt_rows(chain.bootstrap, kind="dispatch", effect_id=effect_id)) == 1,
          "D01: replay or reread duplicated the dispatch debt")

    _assert_dispose_blocked(chain, install.payload["install_id"], "effect", "D01 dispose")
    remaining = _debt_rows(chain.bootstrap, kind="dispatch", effect_id=effect_id)
    check(len(remaining) == 1 and remaining[0]["state"] == "open",
          "D01 dispose: barrier resolved or duplicated the dispatch debt")


def _case_execution_unknown(chain: fx.ScratchChain, owner: fx.OwnerRef) -> None:
    # Non-neutral chat_tool policy admission is outside B5.  The install itself is
    # admitted through the real command path; this single bootstrap fact only
    # enables the already ported historical policy surface used by the run writer.
    model_contract = _contract("d-exec-model-v1", concurrent=True)
    run_contract = _contract("d-exec-run-v1", concurrent=True)

    # A fresh non-neutral policy install is outside B5 authority.  Prove that
    # boundary explicitly before using the labelled historical fixture below;
    # the fixture evidence must not be read as production admission evidence.
    before_reject = fx.snapshot(chain.bootstrap)
    rejected = _install_custom(
        chain.login_connection,
        owner,
        contracts={"run_start": run_contract},
        policy_ref="chat_tool",
        identity=f"b5d-exec-rejected-{uuid.uuid4().hex[:8]}",
        label="D02 rejected fresh chat_tool install",
    )
    check(
        rejected.response.get("error", {}).get("code") == "invalid_args"
        and rejected.response.get("error", {}).get("detail", {}).get("reason") == "install_policy_overlay",
        f"D02: fresh chat_tool install was not rejected at the admission boundary: {rejected.response}",
    )
    check(fx.snapshot(chain.bootstrap) == before_reject, "D02: rejected chat_tool install wrote persistent state")

    provider = _install_custom(
        chain.login_connection,
        owner,
        provides=[{"key": "d02.model", "descriptor": {"capability": "model_call"}, "contract_version": "d-exec-model-v1"}],
        contracts={"model_call": model_contract},
        identity=f"b5d-exec-provider-{uuid.uuid4().hex[:8]}",
        label="D02 provider install",
    )
    fx.activate(chain.login_connection, chain.bootstrap, provider.payload["fiber_id"], max_steps=32, label="D02 provider activation")

    runner = _install_custom(
        chain.login_connection,
        owner,
        requires=["d02.model"],
        contracts={"run_start": run_contract},
        identity=f"b5d-exec-runner-{uuid.uuid4().hex[:8]}",
        label="D02 runner install",
    )
    _mutate_bootstrap(
        chain.bootstrap,
        [("UPDATE v29_cordis.installs SET policy_ref='chat_tool' WHERE install_id=%s::uuid", (runner.payload["install_id"],))],
    )
    run_row = _drive_activation(chain, runner.payload["fiber_id"], "run_start", "D02 runner activation")
    active = fx.active_owner(chain.bootstrap, runner.payload["fiber_id"])

    runtime = fx.open_login(chain.cluster, "v29_runtime")
    try:
        _raw, claim_response, _ = fx.advance(runtime.connection, run_row["effect_id"], fx.claim(5000), label="D02 run claim")
        check(isinstance(claim_response.get("claim"), dict), f"D02: run_start claim failed: {claim_response}")
        start_body = {"v": 1, "request": {"input": "d02 execution debt probe"}, "steps": 4}
        _raw, start_response, _ = fx.advance(
            runtime.connection,
            run_row["effect_id"],
            fx.success(start_body, claim_response["claim"]),
            label="D02 run start settlement",
        )
        check(start_response.get("disposition") == "committed", f"D02: legal run_start success did not commit: {start_response}")
    finally:
        runtime.connection.close()

    model = _one(
        chain.bootstrap,
        """
        SELECT effect_id::text AS effect_id, run_id::text AS run_id, status
        FROM v29_cordis.effects
        WHERE kind='model_call' AND fiber_id=%s::uuid
        ORDER BY created_at DESC LIMIT 1
        """,
        (runner.payload["fiber_id"],),
    )
    check(model is not None and model["status"] == "ready" and model["run_id"], "D02: run successor model_call missing")
    effect_id = model["effect_id"]
    expected_id = _expected_debt_id("v29.debt.unknown_effect.v1/", effect_id)

    runtime = fx.open_login(chain.cluster, "v29_runtime")
    try:
        _raw, model_claim, _ = fx.advance(runtime.connection, effect_id, fx.claim(5000), label="D02 model claim")
        check(
            model_claim.get("disposition") == "claimed" and isinstance(model_claim.get("claim"), dict),
            f"D02: model_call claim failed: {model_claim}",
        )
        envelope = fx.unknown({"kind": "model_call"}, model_claim["claim"])
        before = fx.snapshot(chain.bootstrap)
        fx.advance(runtime.connection, effect_id, envelope, commit=False, label="D02 rollback unknown")
        runtime.connection.rollback()
        check(fx.snapshot(chain.bootstrap) == before, "D02 rollback: effect write/debt write were not atomic")
        check(len(_debt_rows(chain.bootstrap, kind="execution", effect_id=effect_id)) == 0,
              "D02 rollback: rolled-back settlement left an execution debt")
        row = _one(chain.bootstrap, "SELECT status, settled_at FROM v29_cordis.effects WHERE effect_id=%s::uuid", (effect_id,))
        check(row is not None and row["status"] == "claimed" and row["settled_at"] is None,
              "D02 rollback: rolled-back settlement changed effect state")
        _raw, response, _request = fx.advance(runtime.connection, effect_id, envelope, label="D02 committed unknown")
        check(response.get("disposition") == "committed", f"D02: unknown settlement did not commit after rollback: {response}")
    finally:
        runtime.connection.close()

    effect = _one(chain.bootstrap, "SELECT status, outcome, settled_at FROM v29_cordis.effects WHERE effect_id=%s::uuid", (effect_id,))
    check(effect is not None and effect["status"] == "unknown" and effect["outcome"]["class"] == "unknown",
          "D02: execution effect is not persistently unknown")

    debts = _debt_rows(chain.bootstrap, kind="execution", effect_id=effect_id)
    check(len(debts) == 1, "D02: unknown execution settlement did not project exactly one execution/open debt")
    debt = debts[0]
    _check_open_debt(debt, kind="execution", reason="unknown_effect_debt", principal=chain.login,
                     fiber_id=runner.payload["fiber_id"], episode_id=active.episode_id, label="D02")
    check(_uuid_text(debt["debt_id"]) == expected_id, "D02: execution debt id is not the deterministic effect projection")
    check(_uuid_text(debt["effect_id"]) == effect_id and _uuid_text(debt["run_id"]) == model["run_id"],
          "D02: execution debt effect/run references wrong")
    _check_no_resolution_rows(chain.bootstrap, "D02")
    _replay_same(chain, effect_id, envelope, "D02 execution")
    check(len(_debt_rows(chain.bootstrap, kind="execution", effect_id=effect_id)) == 1,
          "D02: replay or reread duplicated the execution debt")

    _assert_dispose_blocked(chain, runner.payload["install_id"], "effect", "D02 dispose")
    remaining = _debt_rows(chain.bootstrap, kind="execution", effect_id=effect_id)
    check(len(remaining) == 1 and remaining[0]["state"] == "open",
          "D02 dispose: barrier resolved or duplicated the execution debt")


def _install_simple_active(chain: fx.ScratchChain, owner: fx.OwnerRef, key: str, label: str) -> tuple[fx.CommandResult, fx.OwnerRef]:
    install = fx.install_owned(chain.login_connection, chain.bootstrap, owner, provides=[key], label=f"{label} install")
    active = fx.activate(chain.login_connection, chain.bootstrap, install.payload["fiber_id"], max_steps=64, label=f"{label} activation").owner
    return install, active


def _case_inverse_debt(chain: fx.ScratchChain, owner: fx.OwnerRef) -> None:
    install, active = _install_simple_active(chain, owner, "d03-low-service", "D03 inverse")
    fiber_id = install.payload["fiber_id"]
    contribution_id = _insert_contribution(
        chain.bootstrap,
        fiber_id,
        active.episode_id,
        20,
        "service",
        {"op": "unknown", "debt": {"reason": "d03-fixture"}},
        realm="root",
        key="d03-unknown-service",
    )
    expected_id = _expected_debt_id("v29.debt.inverse_unknown.v1/", contribution_id)

    control = fx._fiber_control_seq(chain.bootstrap, fiber_id)
    off = fx.reconcile(chain.login_connection, fiber_id, "off", control, label="D03 closing off")
    check(off.response.get("disposition") == "committed", "D03: closing off did not commit")
    continuation = fx.advance_child(off, chain.login_connection, chain.bootstrap)

    before = fx.snapshot(chain.bootstrap)
    fx.apply_child(chain.login_connection, continuation, commit=False, label="D03 close-start rollback")
    chain.login_connection.rollback()
    check(fx.snapshot(chain.bootstrap) == before, "D03: close-start rollback did not restore prior state")
    check(len(_debt_rows(chain.bootstrap, kind="inverse", fiber_id=fiber_id, episode_id=active.episode_id)) == 0,
          "D03: rolled-back close-start left inverse debt")

    close_result = fx.apply_child(chain.login_connection, continuation, label="D03 close-start")
    check(close_result.response.get("disposition") == "committed", "D03: close-start retry did not commit")
    debts = _debt_rows(chain.bootstrap, kind="inverse", fiber_id=fiber_id, episode_id=active.episode_id)
    check(len(debts) == 1, "D03: unknown inverse entering closing did not project exactly one inverse/open debt")
    debt = debts[0]
    _check_open_debt(debt, kind="inverse", reason="inverse_unknown_debt", principal=chain.login,
                     fiber_id=fiber_id, episode_id=active.episode_id, label="D03")
    check(_uuid_text(debt["debt_id"]) == expected_id, "D03: inverse debt id is not the deterministic contribution projection")
    check(debt["effect_id"] is None and debt["run_id"] is None, "D03: inverse debt wrongly references effect/run")
    _check_no_resolution_rows(chain.bootstrap, "D03")
    check(_debt_rows(chain.bootstrap, kind="inverse", fiber_id=fiber_id, episode_id=active.episode_id) == debts,
          "D03: independent inverse debt readback changed the projection")

    def replay_close_start() -> tuple[bytes, dict[str, Any], bytes]:
        return fx.advance(
            chain.login_connection,
            continuation.effect_id,
            continuation.envelope,
            commit=True,
            label="D03 close-start replay",
        )

    replay_raw, replay_response, _replay_request = fx.assert_zero_write(
        chain.bootstrap,
        replay_close_start,
        label="D03 close-start replay zero-write",
    )
    check(replay_response == close_result.response, "D03: close-start replay did not return the stored receipt")
    check(replay_raw == close_result.raw_response, "D03: close-start replay raw receipt differs")
    check(len(_debt_rows(chain.bootstrap, kind="inverse", fiber_id=fiber_id, episode_id=active.episode_id)) == 1,
          "D03: close-start replay duplicated inverse debt")

    slot = fx.p6_slot(chain.login_connection, chain.bootstrap, fiber_id, fx._fiber_control_seq(chain.bootstrap, fiber_id), label="D03 P6")
    p6_before = fx.snapshot(chain.bootstrap)
    blocked = fx.apply_child(chain.login_connection, slot.continuation, label="D03 blocked unknown")
    check(
        blocked.response.get("error", {}).get("code") == "blocked_unknown"
        and blocked.response.get("error", {}).get("detail", {}).get("reason") == "inverse",
        f"D03: P6 did not return the inverse blocked_unknown barrier: {blocked.response}",
    )
    check(fx.snapshot(chain.bootstrap) == p6_before, "D03: blocked_unknown wrote persistent state")

    repeated = fx.assert_zero_write(
        chain.bootstrap,
        lambda: fx.apply_child(chain.login_connection, slot.continuation, label="D03 repeated blocked unknown"),
        label="D03 repeated blocked zero-write",
    )
    check(repeated.response == blocked.response, "D03: repeated blocked response changed")
    check(len(_debt_rows(chain.bootstrap, kind="inverse", fiber_id=fiber_id, episode_id=active.episode_id)) == 1,
          "D03: repeated P6 duplicated inverse debt")

    rows = fx._read_dicts(
        chain.bootstrap,
        """
        SELECT seq, key, state, released_at
        FROM v29_cordis.contributions
        WHERE fiber_id=%s::uuid AND episode_id=%s::uuid
        ORDER BY seq DESC
        """,
        (fiber_id, active.episode_id),
    )
    check(len(rows) == 2, "D03: unexpected contribution fixture shape")
    check(rows[0]["key"] == "d03-unknown-service" and rows[0]["released_at"] is None,
          "D03: blocked_unknown released the unknown inverse contribution")
    check(rows[1]["key"] == "d03-low-service" and rows[1]["released_at"] is None,
          "D03: blocked_unknown bypassed strict ordering and released the lower contribution")
    successors = fx._read_dicts(
        chain.bootstrap,
        "SELECT count(*) AS count FROM v29_cordis.effects WHERE parent_effect_id=%s::uuid",
        (slot.continuation.effect_id,),
    )
    check(int(successors[0]["count"]) == 0, "D03: blocked_unknown produced a fake success successor")


def _assert_dispose_blocked(chain: fx.ScratchChain, install_id: str, expected_reason: str, label: str) -> None:
    first = fx.dispose(chain.login_connection, install_id, label=f"{label} first dispose")
    check(first.response.get("disposition") == "committed", f"{label}: initial dispose request did not commit: {first.response}")
    state = _one(chain.bootstrap, "SELECT state FROM v29_cordis.installs WHERE install_id=%s::uuid", (install_id,))
    check(state is not None and state["state"] == "dispose_pending", f"{label}: initial dispose request did not enter dispose_pending")

    second = fx.dispose(chain.login_connection, install_id, label=f"{label} dispose blocked")
    check(
        second.response.get("error", {}).get("code") == "blocked_unknown"
        and second.response.get("error", {}).get("detail", {}).get("reason") == expected_reason,
        f"{label}: dispose did not expose blocked_unknown/{expected_reason}: {second.response}",
    )
    before_repeat = fx.snapshot(chain.bootstrap)
    _raw, repeated, _request = fx.advance(
        chain.login_connection,
        second.effect_id,
        second.envelope,
        label=f"{label} repeated dispose blocked",
    )
    check(repeated == second.response, f"{label}: repeated dispose blocked response changed")
    check(fx.snapshot(chain.bootstrap) == before_repeat, f"{label}: repeated dispose barrier wrote persistent state")
    state = _one(chain.bootstrap, "SELECT state, disposed_at FROM v29_cordis.installs WHERE install_id=%s::uuid", (install_id,))
    check(state is not None and state["state"] == "dispose_pending" and state["disposed_at"] is None,
          f"{label}: dispose completed despite unresolved {expected_reason} debt")


def _case_inverse_dispose_block(chain: fx.ScratchChain, owner: fx.OwnerRef) -> None:
    install, active = _install_simple_active(chain, owner, "d04-low-service", "D04 dispose inverse")
    fiber_id = install.payload["fiber_id"]
    _insert_contribution(
        chain.bootstrap,
        fiber_id,
        active.episode_id,
        20,
        "service",
        {"op": "unknown"},
        realm="root",
        key="d04-unknown-service",
    )
    fx.enter_closing(chain.login_connection, chain.bootstrap, fiber_id, label="D04 closing")
    check(len(_debt_rows(chain.bootstrap, kind="inverse", fiber_id=fiber_id, episode_id=active.episode_id)) == 1,
          "D04: inverse debt precondition missing")

    _assert_dispose_blocked(chain, install.payload["install_id"], "inverse", "D04")


def _case_matrix_non_claims(chain: fx.ScratchChain) -> None:
    readiness = _one(chain.bootstrap, "SELECT count(*) AS count FROM v29_cordis.successor_readiness")
    check(readiness is not None and int(readiness["count"]) == 0,
          "D05: B5 unexpectedly contains successor_readiness authority rows")
    resolutions = _one(chain.bootstrap, "SELECT count(*) AS count FROM v29_cordis.debt_resolutions")
    check(resolutions is not None and int(resolutions["count"]) == 0,
          "D05: debt resolutions appeared without operator authority")
    forged = _one(
        chain.bootstrap,
        """
        SELECT count(*) AS count FROM v29_cordis.debts
        WHERE external_obligation_id IS NOT NULL OR evidence_ref IS NOT NULL OR resolution_ref IS NOT NULL
        """,
    )
    check(forged is not None and int(forged["count"]) == 0,
          "D05: a debt contains a forged external/receipt/evidence/resolution reference")
    host_io = _one(chain.bootstrap, "SELECT count(*) AS count FROM v29_cordis.effects WHERE kind='host_io'")
    check(host_io is not None and int(host_io["count"]) == 0,
          "D05: the unknown-inverse path invoked external host_io")
    kind_rows = fx._read_dicts(chain.bootstrap, "SELECT kind, count(*) AS count FROM v29_cordis.debts GROUP BY kind")
    check({row["kind"]: int(row["count"]) for row in kind_rows} == {"dispatch": 1, "execution": 1, "inverse": 2},
          "D05: unexpected extra or missing debt projections")
    # Design §5.7 successor readiness, generic successor creation authority, and
    # delivery-completion authority are not part of the B5 SQL surface.  This gate
    # verifies only the real P6/dispose barriers above and deliberately records no
    # live pass for absent authorities.



def _case_operator_resolution(chain: fx.ScratchChain) -> None:
    """D06: the operator debt_resolve surface closes the three parked state matrices."""
    from v29.contracts.envelope import canonical_json_bytes

    operator = fx.open_login(chain.cluster, "v29_operator")
    runtime = fx.open_login(chain.cluster, "v29_runtime")

    def request(debt_id, kind, ref):
        return canonical_json_bytes({
            "schema": "v29-cordis-command-request/v1",
            "v": 1,
            "principal": operator.login,
            "request_key": "dr-" + ref,
            "method": "debt_resolve",
            "payload": {"debt_id": str(debt_id), "resolution_kind": kind,
                        "resolution_ref": ref, "evidence_ref": "ev-" + ref},
        })

    def seed(state: str) -> str:
        with chain.bootstrap.cursor() as cursor:
            cursor.execute("SET ROLE v29_cordis_executor")
            cursor.execute(
                "INSERT INTO v29_cordis.debts (debt_id, kind, state, principal, reason_code) "
                "VALUES (gen_random_uuid(), 'inverse', %s, 'fixture', 'inverse_unknown') RETURNING debt_id",
                (state,),
            )
            debt_id = cursor.fetchone()[0]
            if state in ("accepted_unknown", "resolved"):
                cursor.execute(
                    "UPDATE v29_cordis.debts SET resolution_ref = 'seed', resolved_at = now() WHERE debt_id = %s",
                    (debt_id,),
                )
        chain.bootstrap.commit()
        return str(debt_id)

    def call(conn, debt_id, kind, ref):
        import json
        with conn.cursor() as cursor:
            cursor.execute("SELECT v29_cordis.debt_resolve(%s::bytea)", (request(debt_id, kind, ref),))
            return json.loads(bytes(cursor.fetchone()[0]).decode())

    debt = seed("open")
    first = call(operator.connection, debt, "accepted_unknown", "r1")
    operator.connection.commit()
    check(first["disposition"] == "committed", "D06: open -> accepted_unknown commits")
    check(first["result"]["state"] == "accepted_unknown", "D06: accepted_unknown state applied")
    replay = call(operator.connection, debt, "accepted_unknown", "r1")
    operator.connection.commit()
    check(replay["disposition"] == "replay", "D06: the same resolution_ref replays")
    with chain.bootstrap.cursor() as cursor:
        cursor.execute("SELECT count(*) FROM v29_cordis.debt_resolutions WHERE debt_id = %s", (debt,))
        check(cursor.fetchone()[0] == 1, "D06: replay appended no second history row")
    chain.bootstrap.rollback()
    again = call(operator.connection, debt, "resolved", "r2")
    operator.connection.commit()
    check(again["disposition"] == "committed" and again["result"]["state"] == "resolved",
          "D06: accepted_unknown -> resolved re-resolution commits")
    with chain.bootstrap.cursor() as cursor:
        cursor.execute("SELECT count(*) FROM v29_cordis.debt_resolutions WHERE debt_id = %s", (debt,))
        check(cursor.fetchone()[0] == 2, "D06: the re-resolution appended one more history row")
    chain.bootstrap.rollback()

    terminal = call(operator.connection, debt, "resolved", "r3")
    operator.connection.rollback()
    check(terminal.get("error", {}).get("code") == "already_terminal",
          "D06: a resolved debt refuses further resolution")

    reconciling = seed("reconciling")
    moved = call(operator.connection, reconciling, "resolved", "r4")
    operator.connection.commit()
    check(moved["disposition"] == "committed" and moved["result"]["state"] == "resolved",
          "D06: reconciling -> resolved commits")

    # The grant is the authorization boundary: a runtime-only login cannot even
    # call the entrypoint, so the refusal is a privilege error rather than a
    # canonical response.
    try:
        denied = call(runtime.connection, seed("open"), "resolved", "r5")
        check(denied.get("disposition") != "committed",
              "D06: a runtime-only login cannot resolve debts")
    except Exception as exc:
        check("permission denied" in str(exc).lower(),
              "D06: a runtime-only login is refused by the function grant")
    finally:
        runtime.connection.rollback()

    pending = seed("open")
    call(operator.connection, pending, "resolved", "r6")
    operator.connection.rollback()
    with chain.bootstrap.cursor() as cursor:
        cursor.execute("SELECT state FROM v29_cordis.debts WHERE debt_id = %s", (pending,))
        check(cursor.fetchone()[0] == "open", "D06: an uncommitted resolution leaves the debt open")
        cursor.execute("SELECT count(*) FROM v29_cordis.debt_resolutions WHERE debt_id = %s", (pending,))
        check(cursor.fetchone()[0] == 0, "D06: an uncommitted resolution appends no history row")
    chain.bootstrap.rollback()


def _world(chain: fx.ScratchChain) -> fx.OwnerRef:
    install = fx.install_root(chain.login_connection, label="debt root")
    activation = fx.activate(chain.login_connection, chain.bootstrap, install.payload["fiber_id"], max_steps=64, label="debt root activation")
    return activation.owner


def _live() -> None:
    with fx.scratch_chain("debt") as chain:
        check(chain.postgresql_version_num == 180004, "live PostgreSQL version")
        check(chain.applied == (1, 2, 3, 4, 5, 7), "live G2 chain")
        owner = _world(chain)
        # Host activation listeners are visible to later activations in the
        # shared scope.  Run the listener-producing dispatch case last so the
        # execution and inverse fixtures exercise their own paths in isolation.
        _case_execution_unknown(chain, owner)
        _case_inverse_debt(chain, owner)
        _case_inverse_dispose_block(chain, owner)
        _case_dispatch_unknown(chain, owner)
        _case_matrix_non_claims(chain)
        # Runs last: it legitimately creates debt resolutions, which the
        # non-claim matrix above asserts do not exist without operator authority.
        _case_operator_resolution(chain)
        print("[park] v29 g2 b5 debt execution_fresh_install_admission; reason=chat_tool_policy_rejected_by_b5_preflight")
        print("[park] v29 g2 b5 debt successor_ready_matrix; reason=no_g4_successor_readiness_authority")
        print("[park] v29 g2 b5 debt successor_creation_matrix; reason=no_g4_successor_creation_lock_authority")
        print("[park] v29 g2 b5 debt delivery_completion_matrix; reason=no_delivery_declaration_authority")
        print("[park] v29 g2 b5 debt cleanup_debt_matrix; reason=no_b5_cleanup_debt_producer")
        print("[park] v29 g2 b5 debt compensation_debt_matrix; reason=no_b5_compensation_debt_producer")
        print("[park] v29 g2 b5 debt settlement_debt_matrix; reason=no_b5_settlement_debt_producer")
        print("[park] v29 g2 b5 debt delivery_debt_matrix; reason=no_b5_delivery_debt_producer")
        print("[park] v29 g2 b5 debt external_inverse_link; reason=no_trusted_effect_observation_attempt_receipt_binding")


def main() -> int:
    global CASES
    CASES = 0
    try:
        import v29.migrations as migrations  # noqa: F401
        try:
            _live()
        except migrations.PostgreSQLUnavailable:
            print("[not_run] v29 g2 b5 debt; reason=postgresql_unavailable; vectors_pass=0")
            return 2
    except Exception as exc:
        import traceback

        traceback.print_exc()
        print(f"[failed] v29 g2 b5 debt; cases={CASES}; error={exc}")
        return 1
    print(f"[passed] v29 g2 b5 debt; cases={CASES}; vectors_pass=0")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
