#!/usr/bin/env python3
"""V29 G3s slot/phase type-layer gate.

The static half is pure Python and never connects to PostgreSQL.  ``--live`` is
the explicit opt-in gate for the scratch PostgreSQL 18.4 vectors (M3).
"""
from __future__ import annotations

import argparse
import contextlib
import copy
import json
import sys
import uuid
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from v29.cordis import slots  # noqa: E402
import cordis_b5_fixture as fx  # noqa: E402

CASES = 0


def check(condition: bool, label: str) -> None:
    global CASES
    CASES += 1
    if not condition:
        raise AssertionError(label)


def _expect_error(code: str, operation, label: str) -> slots.SlotValidationError:
    try:
        operation()
    except slots.SlotValidationError as exc:
        check(exc.code == code, f"{label}: expected {code}, got {exc.code}: {exc}")
        return exc
    raise AssertionError(f"{label}: expected {code}, nothing was rejected")


def _manifest(*, provides: list[Any] | None = None, requires: list[Any] | None = None) -> dict[str, Any]:
    return {
        "requires": list(requires or []),
        "provides": list(provides or []),
        "priority": 0,
        "check": {},
    }


def _provide(phase: str, stack: str = "main", *, builtin: bool = False) -> dict[str, Any]:
    return slots.build_slot_provide_entry(phase, stack, builtin=builtin)


def _static_vocabulary() -> None:
    check(slots.PHASES == ("driver", "input", "context", "model", "tools", "gate", "output"), "SLOT-000: seven phases in frozen order")
    check(slots.RESERVED_PHASES == ("driver", "input", "context", "gate", "output"), "SLOT-000: reserved phases")
    check(slots.expected_slot_capability("model") == "model_call", "SLOT-000: model capability")
    check(slots.expected_slot_capability("tools") == "tool_call", "SLOT-000: tools capability")
    check(slots.expected_slot_capability("gate") is None, "SLOT-000: gate is reserved")
    check(slots.slot_key("model", "main") == "slot:model:main", "SLOT-000: key grammar")
    check(slots.parse_slot_key("slot:model:cheap") == ("model", "cheap"), "SLOT-000: parse key")
    _expect_error("invalid_stack", lambda: slots.slot_key("model", "Cheap"), "SLOT-000: uppercase stack")
    _expect_error("invalid_stack", lambda: slots.slot_key("model", "two:parts"), "SLOT-000: colon stack")
    _expect_error("invalid_stack", lambda: slots.slot_key("model", ""), "SLOT-000: empty stack")
    _expect_error("invalid_stack", lambda: slots.slot_key("model", "-bad"), "SLOT-000: leading dash")


def _slot_001_unknown_phase() -> None:
    error = _expect_error(
        "unknown_phase",
        lambda: slots.slot_key("prompt", "main"),
        "SLOT-001: prompt phase",
    )
    check("unknown phase" in str(error), "SLOT-001: message names unknown phase")
    error = _expect_error(
        "unknown_phase",
        lambda: slots.parse_slot_key("slot:prompt:main"),
        "SLOT-001: prompt in key",
    )
    check(error.code != "unknown_kind", "SLOT-001: phase error differs from kind error")
    kind_error = _expect_error(
        "unknown_kind",
        lambda: slots.validate_contribution_kind("phase"),
        "SLOT-001: unknown mechanism kind",
    )
    check(kind_error.code != error.code, "SLOT-001: unknown phase and unknown kind are distinguishable")
    _expect_error(
        "unknown_manifest_field",
        lambda: slots.validate_manifest_slot_keys({**_manifest(), "phase": "prompt"}),
        "SLOT-001: manifest cannot invent phase field",
    )


def _slot_003a_multiple_model_slots() -> None:
    manifest = _manifest(requires=["slot:model:main", "slot:model:cheap"])
    _expect_error(
        "multiple_model_slots",
        lambda: slots.validate_manifest_slot_keys(manifest),
        "SLOT-003A: two model slots in one manifest",
    )
    manifest = _manifest(requires=["slot:model:main", "slot:tools:main"])
    slots.validate_manifest_slot_keys(manifest)
    check(True, "SLOT-003A: model + tools is allowed")


def _slot_006_multi_phase_manifest() -> None:
    manifest = _manifest(
        provides=[
            _provide("model", "main"),
            _provide("tools", "main"),
        ]
    )
    slots.validate_manifest_slot_keys(manifest)
    check(manifest["provides"][0]["key"] == "slot:model:main", "SLOT-006: model provide key")
    check(manifest["provides"][1]["key"] == "slot:tools:main", "SLOT-006: tools provide key")
    check(manifest["provides"][0]["descriptor"]["capability"] == "model_call", "SLOT-006: model capability")
    check(manifest["provides"][1]["descriptor"]["capability"] == "tool_call", "SLOT-006: tools capability")
    _expect_error(
        "duplicate_provide_key",
        lambda: slots.validate_manifest_slot_keys(_manifest(provides=[_provide("model"), _provide("model")])),
        "SLOT-006: duplicate provide key",
    )


def _slot_010_forbidden_phases() -> None:
    for phase in ("workspace", "memory", "event"):
        _expect_error(
            "unknown_phase",
            lambda phase=phase: slots.slot_key(phase, "main"),
            f"SLOT-010: {phase} is not a phase",
        )
        _expect_error(
            "unknown_phase",
            lambda phase=phase: slots.validate_manifest_slot_keys(_manifest(provides=[{"key": f"slot:{phase}:main", "descriptor": {"capability": "cap"}, "contract_version": "1"}])),
            f"SLOT-010: {phase} rejected in manifest",
        )


def _slot_011a_scope_reservation() -> None:
    root = {"mode": "root", "id": "00000000-0000-4000-8000-0000000000b3", "realm_overrides": {"slot:model:main": "cheap"}}
    _expect_error(
        "slot_realm_override",
        lambda: slots.validate_scope_slot_reservation(root),
        "SLOT-011A: root slot override",
    )
    child = {
        "mode": "child",
        "id": "00000000-0000-4000-8000-0000000000c3",
        "parent_id": "00000000-0000-4000-8000-0000000000b3",
        "realm_overrides": {},
        "intercept": {
            "v": 1,
            "rules": [
                {"realm": "root", "key": "slot:tools:main", "action": "reject"},
            ],
        },
    }
    _expect_error(
        "slot_intercept",
        lambda: slots.validate_scope_slot_reservation(child),
        "SLOT-011A: child slot intercept",
    )
    clean = {"mode": "existing", "id": "00000000-0000-4000-8000-0000000000b3"}
    slots.validate_scope_slot_reservation(clean)
    check(True, "SLOT-011A: ordinary scope accepted")


def _slot_012a_manifest_shape() -> None:
    base = _manifest(provides=[_provide("model")])
    for field in ("uses", "exports", "extra"):
        manifest = copy.deepcopy(base)
        manifest[field] = []
        _expect_error(
            "unknown_manifest_field",
            lambda manifest=manifest: slots.validate_manifest_slot_keys(manifest),
            f"SLOT-012A: rejects top-level {field}",
        )
    _expect_error(
        "manifest_shape",
        lambda: slots.validate_manifest_slot_keys({"requires": [], "provides": []}),
        "SLOT-012A: missing required manifest entries",
    )


def _slot_013_014_capability_and_reserved() -> None:
    for phase in ("driver", "input", "context", "gate", "output"):
        _expect_error(
            "reserved_phase",
            lambda phase=phase: slots.build_slot_provide_entry(phase),
            f"SLOT-014: reserved phase {phase}",
        )
        _expect_error(
            "reserved_phase",
            lambda phase=phase: slots.validate_manifest_slot_keys(_manifest(provides=[{"key": f"slot:{phase}:main", "descriptor": {"capability": "cap"}, "contract_version": "1"}])),
            f"SLOT-014: reserved phase {phase} in manifest",
        )
        _expect_error(
            "reserved_phase",
            lambda phase=phase: slots.validate_manifest_slot_keys(_manifest(requires=[f"slot:{phase}:main"])),
            f"SLOT-014: reserved phase {phase} requirement",
        )
    _expect_error(
        "capability_mismatch",
        lambda: slots.build_slot_provide_entry("model", capability="tool_call"),
        "SLOT-013: model capability mismatch",
    )
    _expect_error(
        "capability_mismatch",
        lambda: slots.build_slot_provide_entry("tools", capability="model_call"),
        "SLOT-013: tools capability mismatch",
    )
    for phase, key, capability in (
        ("model", "slot:model:main", "tool_call"),
        ("tools", "slot:tools:main", "model_call"),
    ):
        manifest = {
            "requires": [],
            "provides": [
                {"key": key, "descriptor": {"capability": capability}, "contract_version": "1"}
            ],
            "priority": 0,
            "check": {},
        }
        _expect_error(
            "capability_mismatch",
            lambda manifest=manifest: slots.validate_manifest_slot_keys(manifest),
            f"SLOT-013: manifest {phase} capability mismatch",
        )


def _slot_builtin_marker() -> None:
    entry = slots.build_slot_provide_entry("model", "main", builtin=True)
    check(entry["descriptor"] == {"capability": "model_call", "builtin": True}, "SLOT-004: builtin marker")
    check("builtin" not in slots.build_slot_provide_entry("model", "main")["descriptor"], "SLOT-004: non-default has no builtin marker")
    builtin_manifest = _manifest(provides=[entry])
    slots.validate_manifest_slot_keys(builtin_manifest)
    check(True, "SLOT-004: builtin manifest accepted")
    _expect_error(
        "builtin_stack",
        lambda: slots.build_slot_provide_entry("model", "cheap", builtin=True),
        "SLOT-004: builtin default outside main",
    )
    _expect_error(
        "builtin_stack",
        lambda: slots.validate_manifest_slot_keys(
            _manifest(
                provides=[
                    {
                        "key": "slot:model:cheap",
                        "descriptor": {"capability": "model_call", "builtin": True},
                        "contract_version": "1",
                    }
                ]
            )
        ),
        "SLOT-004: manifest builtin default outside main",
    )
    _expect_error(
        "invalid_builtin",
        lambda: slots.validate_manifest_slot_keys(
            _manifest(
                provides=[
                    {
                        "key": "slot:model:main",
                        "descriptor": {"capability": "model_call", "builtin": "true"},
                        "contract_version": "1",
                    }
                ]
            )
        ),
        "SLOT-004: manifest builtin must be a boolean",
    )


STATIC_CASES = (
    _static_vocabulary,
    _slot_001_unknown_phase,
    _slot_003a_multiple_model_slots,
    _slot_006_multi_phase_manifest,
    _slot_010_forbidden_phases,
    _slot_011a_scope_reservation,
    _slot_012a_manifest_shape,
    _slot_013_014_capability_and_reserved,
    _slot_builtin_marker,
)


def _one(connection: Any, query: str, params: tuple[Any, ...] = ()) -> dict[str, Any] | None:
    rows = fx._read_dicts(connection, query, params)
    return rows[0] if rows else None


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


@contextlib.contextmanager
def _scratch_g3_chain(label: str):
    """Scratch PostgreSQL 18.4 with the G3 profile (version 8 applied)."""
    from v29 import migrations

    cluster = migrations.ScratchCluster.create(str(uuid.uuid4()), f"g3s-{label}")
    bootstrap = None
    login_connection = None
    try:
        bootstrap = cluster.connect()
        version, version_num = migrations._check_server_version(bootstrap)
        bootstrap.rollback()
        registry = migrations._load_step_registry(profile="g3")
        applied = migrations._apply_registered_steps(bootstrap, registry)
        bootstrap.rollback()
        check(tuple(applied) == migrations.G3_REQUIRED_VERSIONS, f"unexpected G3 applied chain {applied}")
        handle = fx.open_login(cluster, "v29_loader_admin")
        login_connection = handle.connection
        yield fx.ScratchChain(
            cluster=cluster,
            bootstrap=bootstrap,
            login_connection=login_connection,
            login=handle.login,
            group=handle.group,
            principal=handle.principal,
            registry=registry,
            applied=tuple(applied),
            postgresql_version=version,
            postgresql_version_num=version_num,
        )
    finally:
        if login_connection is not None:
            login_connection.close()
        if bootstrap is not None:
            bootstrap.close()
        cluster.destroy()
        check(migrations._cleanup_proof_ok(cluster.cleanup_proof), f"scratch cleanup proof is incomplete: {cluster.cleanup_proof}")


def _world(chain: fx.ScratchChain) -> fx.OwnerRef:
    root = fx.install_root(chain.login_connection, label="slots root")
    activation = fx.activate(chain.login_connection, chain.bootstrap, root.payload["fiber_id"], label="slots root activation")
    return activation.owner


def _manifest_for(
    *,
    provides: list[Any] | tuple[Any, ...] = (),
    requires: list[Any] | tuple[Any, ...] = (),
) -> dict[str, Any]:
    provided, _contracts = fx._provided_entries(tuple(provides))
    return {
        "requires": list(requires),
        "provides": provided,
        "priority": 0,
        "check": {},
    }


def _validate_slot_manifest(
    *,
    provides: list[Any] | tuple[Any, ...] = (),
    requires: list[Any] | tuple[Any, ...] = (),
) -> None:
    slots.validate_manifest_slot_keys(_manifest_for(provides=provides, requires=requires))


def _install_owned_validated(
    chain: fx.ScratchChain,
    owner: fx.OwnerRef,
    *,
    provides: list[Any] | tuple[Any, ...] = (),
    requires: list[Any] | tuple[Any, ...] = (),
    label: str,
    commit: bool = True,
) -> fx.CommandResult:
    _validate_slot_manifest(provides=provides, requires=requires)
    return fx.install_owned(
        chain.login_connection,
        chain.bootstrap,
        owner,
        provides=list(provides),
        requires=list(requires),
        commit=commit,
        label=f"{label} install",
    )


def _install_active(
    chain: fx.ScratchChain,
    owner: fx.OwnerRef,
    *,
    provides: list[Any] | tuple[Any, ...] = (),
    requires: list[Any] | tuple[Any, ...] = (),
    label: str,
) -> tuple[fx.CommandResult, fx.OwnerRef]:
    install = _install_owned_validated(
        chain,
        owner,
        provides=provides,
        requires=requires,
        label=label,
    )
    fiber_id = install.payload["fiber_id"]
    fx.activate(chain.login_connection, chain.bootstrap, fiber_id, max_steps=128, label=label)
    return install, fx.active_owner(chain.bootstrap, fiber_id)


def _close_fiber(chain: fx.ScratchChain, fiber_id: str, label: str) -> None:
    control = fx.enter_closing(chain.login_connection, chain.bootstrap, fiber_id, label=f"{label} closing")
    fx.drain(chain.login_connection, chain.bootstrap, fiber_id, control, label=f"{label} drain")


def _contributions(connection: Any, fiber_id: str) -> list[dict[str, Any]]:
    return fx._read_dicts(
        connection,
        """
        SELECT contribution_id, fiber_id, episode_id, seq, kind, realm, key, descriptor,
               descriptor_digest, contract_version, contract_digest, state,
               withdrawn_at, released_at
        FROM v29_cordis.contributions
        WHERE fiber_id = %s::uuid
        ORDER BY seq DESC, contribution_id
        """,
        (fiber_id,),
    )


def _contribution(connection: Any, fiber_id: str, key: str) -> dict[str, Any]:
    row = _one(
        connection,
        """
        SELECT contribution_id, fiber_id, episode_id, seq, kind, realm, key, descriptor,
               descriptor_digest, contract_version, contract_digest, state,
               withdrawn_at, released_at
        FROM v29_cordis.contributions
        WHERE fiber_id = %s::uuid AND key = %s
        ORDER BY created_at DESC, contribution_id DESC LIMIT 1
        """,
        (fiber_id, key),
    )
    check(row is not None, f"contribution for {key} on {fiber_id} is missing")
    return row


def _pin_for(connection: Any, consumer_fiber_id: str, key: str) -> dict[str, Any]:
    row = _one(
        connection,
        """
        SELECT pin_id, consumer_fiber_id, consumer_episode_id, consumer_run_id, key,
               contribution_id, provider_fiber_id, provider_episode_id, provider_epoch,
               contract_digest, frozen_descriptor, released_at
        FROM v29_cordis.pins
        WHERE consumer_fiber_id = %s::uuid AND key = %s AND released_at IS NULL
        """,
        (consumer_fiber_id, key),
    )
    check(row is not None, f"live activation pin for {key} is missing")
    return row


def _pin_by_id(connection: Any, pin_id: str) -> dict[str, Any]:
    row = _one(
        connection,
        """
        SELECT pin_id, consumer_fiber_id, consumer_episode_id, consumer_run_id, key,
               contribution_id, provider_fiber_id, provider_episode_id, provider_epoch,
               contract_digest, frozen_descriptor, released_at
        FROM v29_cordis.pins WHERE pin_id = %s::uuid
        """,
        (pin_id,),
    )
    check(row is not None, f"pin {pin_id} is missing")
    return row


def _episode_epoch(connection: Any, episode_id: str) -> int:
    row = _one(connection, "SELECT epoch FROM v29_cordis.episodes WHERE episode_id = %s::uuid", (episode_id,))
    check(row is not None, f"episode {episode_id} is missing")
    return int(row["epoch"])


def _pin_snapshot(pin: dict[str, Any]) -> dict[str, Any]:
    fields = (
        "pin_id",
        "consumer_fiber_id",
        "consumer_episode_id",
        "key",
        "contribution_id",
        "provider_fiber_id",
        "provider_episode_id",
        "provider_epoch",
        "contract_digest",
        "frozen_descriptor",
    )
    return {field: pin[field] for field in fields}


def _resolve_one(connection: Any, scope_id: str, key: str) -> dict[str, Any] | None:
    return _one(
        connection,
        "SELECT * FROM v29_cordis.resolve(%s::uuid, ARRAY[%s]::text[])",
        (scope_id, key),
    )


def _assert_new_admission_refused(chain: fx.ScratchChain, owner: fx.OwnerRef, key: str, label: str) -> None:
    install = _install_owned_validated(
        chain,
        owner,
        requires=[key],
        label=f"{label} late consumer",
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


def _contracts_for(provides: list[dict[str, Any]]) -> dict[str, Any]:
    contracts: dict[str, Any] = {}
    for entry in provides:
        capability = entry["descriptor"]["capability"]
        contracts[capability] = {
            "contract_version": entry["contract_version"],
            "handler_digest": "a" * 64,
            "replay": {"repeat": True, "concurrent": False},
        }
    return contracts


def _insert_scope(
    chain: fx.ScratchChain,
    parent_id: str | None,
    *,
    realm_overrides: dict[str, Any] | None = None,
    intercept: dict[str, Any] | None = None,
    closed: bool = False,
) -> str:
    scope_id = uuid.uuid4()
    with chain.bootstrap.cursor() as cursor:
        cursor.execute(
            """
            INSERT INTO v29_cordis.scopes(scope_id, parent_scope_id, realm_overrides, intercept, closed_at)
            VALUES (%s::uuid, %s::uuid, %s::jsonb, %s::jsonb, CASE WHEN %s THEN now() ELSE NULL END)
            """,
            (
                str(scope_id),
                parent_id,
                json.dumps(realm_overrides or {}),
                json.dumps(intercept or {}),
                closed,
            ),
        )
    chain.bootstrap.commit()
    return str(scope_id)


def _drive_activation(chain: fx.ScratchChain, first: fx.CommandResult, label: str, max_steps: int = 32) -> fx.CommandResult:
    parent = first
    for _ in range(max_steps):
        row = fx._continuation_row(chain.bootstrap, parent.effect_id, 0)
        if row is None:
            return parent
        continuation = fx.advance_child(parent, chain.login_connection, chain.bootstrap)
        parent = fx.apply_child(chain.login_connection, continuation, label=label)
        _check_committed(parent, label)
    raise AssertionError(f"{label}: activation chain did not converge")


def _assert_provide_conflict_failure(chain: fx.ScratchChain, fiber_id: str, key: str, label: str) -> None:
    fiber = _one(
        chain.bootstrap,
        "SELECT failure, current_episode_id FROM v29_cordis.fibers WHERE fiber_id = %s::uuid",
        (fiber_id,),
    )
    failure = fiber["failure"] if fiber else None
    check(
        isinstance(failure, dict)
        and failure.get("code") == "provide_conflict"
        and failure.get("reason") == "address_conflict"
        and failure.get("key") == key,
        f"{label}: duplicate activation did not record an address conflict: {failure}",
    )
    contributions = _contributions(chain.bootstrap, fiber_id)
    check(contributions == [], f"{label}: rejected activation wrote a contribution")


def _live_slot_006(chain: fx.ScratchChain, owner: fx.OwnerRef) -> None:
    install, _active = _install_active(
        chain,
        owner,
        provides=[_provide("model", "main", builtin=True), _provide("tools", "main")],
        label="SLOT-006 provider",
    )
    fiber_id = install.payload["fiber_id"]
    rows = _contributions(chain.bootstrap, fiber_id)
    check(len(rows) == 2, "SLOT-006: expected model and tools contributions")
    by_key = {row["key"]: row for row in rows}
    check(set(by_key) == {"slot:model:main", "slot:tools:main"}, "SLOT-006: exported slot keys")
    for key, capability in (("slot:model:main", "model_call"), ("slot:tools:main", "tool_call")):
        row = by_key[key]
        check(row["kind"] == "service", f"SLOT-006: {key} is not a service contribution")
        check(row["realm"] == "root", f"SLOT-006: {key} realm is not root")
        check(row["state"] == "active", f"SLOT-006: {key} is not active")
        check(row["descriptor"]["capability"] == capability, f"SLOT-006: {key} capability")
    check(by_key["slot:model:main"]["descriptor"].get("builtin") is True, "SLOT-006: default builtin marker")
    check("builtin" not in by_key["slot:tools:main"]["descriptor"], "SLOT-006: non-default has no builtin marker")
    projection = slots.project_slots(chain.bootstrap)
    projected_phases = {
        phase["phase"]: {stack["stack"]: stack for stack in phase["stacks"]}
        for phase in projection["phases"]
    }
    check(set(projected_phases) == {"model", "tools"}, "SLOT-006: projection did not cover both phases")
    for phase, key in (("model", "slot:model:main"), ("tools", "slot:tools:main")):
        stack = projected_phases[phase].get("main")
        check(stack is not None and stack["key"] == key, f"SLOT-006: {phase} stack projection")
        check(len(stack["contributions"]) == 1, f"SLOT-006: {phase} contribution projection")
        check(
            stack["contributions"][0]["contribution_id"] == by_key[key]["contribution_id"],
            f"SLOT-006: {phase} projected contribution id",
        )
    _close_fiber(chain, fiber_id, "SLOT-006 provider")


def _live_slot_007(chain: fx.ScratchChain, owner: fx.OwnerRef) -> None:
    key = "slot:model:main"
    provider, _provider_active = _install_active(
        chain,
        owner,
        provides=[_provide("model", "main", builtin=True)],
        label="SLOT-007 provider",
    )
    consumer, _consumer_active = _install_active(chain, owner, requires=[key], label="SLOT-007 consumer")
    provider_fiber = provider.payload["fiber_id"]
    projection = fx.assert_zero_write(
        chain.bootstrap,
        lambda: slots.project_slots(chain.bootstrap),
        label="SLOT-007 projection zero-write",
    )
    db_contributions = fx._read_dicts(
        chain.bootstrap,
        """
        SELECT contribution_id::text AS contribution_id, key, descriptor->'builtin' AS builtin,
               descriptor_digest, contract_digest, state
        FROM v29_cordis.contributions
        WHERE kind = 'service' AND left(key, 5) = 'slot:'
        ORDER BY key, created_at, contribution_id
        """,
    )
    projected: dict[str, tuple[str, str, dict[str, Any]]] = {}
    for phase in projection["phases"]:
        for stack in phase["stacks"]:
            for contribution in stack["contributions"]:
                projected[contribution["contribution_id"]] = (phase["phase"], stack["stack"], contribution)
    check(
        set(projected) == {row["contribution_id"] for row in db_contributions},
        "SLOT-007: projection contribution rows do not match contributions",
    )
    pin = _pin_for(chain.bootstrap, consumer.payload["fiber_id"], key)
    contribution_id = pin["contribution_id"]
    check(contribution_id in projected, "SLOT-007: live pin contribution is missing from the projection")
    phase_name, stack_name, projected_contribution = projected[contribution_id]
    row = next(row for row in db_contributions if row["contribution_id"] == contribution_id)
    check(phase_name == "model" and stack_name == "main", "SLOT-007: phase/stack mismatch")
    check(projected_contribution["descriptor_digest"] == row["descriptor_digest"], "SLOT-007: descriptor digest mismatch")
    check(projected_contribution["contract_digest"] == row["contract_digest"], "SLOT-007: contract digest mismatch")
    check(projected_contribution["state"] == row["state"], "SLOT-007: state mismatch")
    check(projected_contribution["builtin"] is bool(row["builtin"]), "SLOT-007: builtin mismatch")
    db_pins = fx._read_dicts(
        chain.bootstrap,
        """
        SELECT pin_id::text AS pin_id, key, consumer_fiber_id::text AS consumer_fiber_id,
               consumer_episode_id::text AS consumer_episode_id, consumer_run_id::text AS consumer_run_id,
               provider_fiber_id::text AS provider_fiber_id, provider_episode_id::text AS provider_episode_id,
               provider_epoch, contract_digest, released_at::text AS released_at
        FROM v29_cordis.pins WHERE contribution_id = %s::uuid ORDER BY pin_id::text
        """,
        (contribution_id,),
    )
    projected_pins = projected_contribution["pins"]
    check(len(projected_pins) >= 1, "SLOT-007: projection dropped the live pin")
    check([row["pin_id"] for row in db_pins] == [row["pin_id"] for row in projected_pins], "SLOT-007: pin row ids mismatch")
    for db_pin, projected_pin in zip(db_pins, projected_pins):
        for field in ("key", "consumer_fiber_id", "consumer_episode_id", "consumer_run_id", "provider_fiber_id", "provider_episode_id", "provider_epoch", "contract_digest", "released_at"):
            check(db_pin[field] == projected_pin[field], f"SLOT-007: pin field {field} mismatch")
    check(
        any(
            projected_pin["pin_id"] == pin["pin_id"] and projected_pin["released_at"] is None
            for projected_pin in projected_pins
        ),
        "SLOT-007: projection does not expose the live pin",
    )
    _close_fiber(chain, consumer.payload["fiber_id"], "SLOT-007 consumer")
    _close_fiber(chain, provider_fiber, "SLOT-007 provider")


def _live_slot_002(chain: fx.ScratchChain, owner: fx.OwnerRef) -> None:
    provider_a, _active_a = _install_active(
        chain,
        owner,
        provides=[_provide("model", "main", builtin=True)],
        label="SLOT-002 provider A",
    )
    fiber_a = provider_a.payload["fiber_id"]
    duplicate = _install_owned_validated(
        chain,
        owner,
        provides=[_provide("model", "main")],
        label="SLOT-002 provider B",
    )
    fiber_b = duplicate.payload["fiber_id"]
    first = fx.reconcile(chain.login_connection, fiber_b, "on", 0, label="SLOT-002 provider B on")
    _check_committed(first, "SLOT-002 provider B on")
    _drive_activation(chain, first, "SLOT-002 provider B activation")
    _assert_provide_conflict_failure(chain, fiber_b, "slot:model:main", "SLOT-002 duplicate activation")
    rows = fx._read_dicts(
        chain.bootstrap,
        "SELECT fiber_id FROM v29_cordis.contributions WHERE kind='service' AND realm='root' AND key='slot:model:main' AND released_at IS NULL",
    )
    check(len(rows) == 1 and rows[0]["fiber_id"] == fiber_a, "SLOT-002: duplicate activation did not leave one address owner")

    episode = _one(chain.bootstrap, "SELECT episode_id FROM v29_cordis.episodes WHERE fiber_id = %s::uuid AND closed_at IS NULL ORDER BY epoch DESC LIMIT 1", (fiber_a,))
    descriptor = {"capability": "model_call", "builtin": True}
    inverse = {"op": "delete_row"}
    duplicate_insert_id = str(uuid.uuid4())
    chain.bootstrap.rollback()
    try:
        with chain.bootstrap.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_xact_lock(24,1)")
            cursor.execute(
                """
                INSERT INTO v29_cordis.contributions(
                  contribution_id, fiber_id, episode_id, seq, kind, realm, key,
                  descriptor, descriptor_digest, inverse, inverse_digest,
                  contract_version, contract_digest
                ) VALUES (
                  %s::uuid, %s::uuid, %s::uuid, 999, 'service', 'root', 'slot:model:main',
                  %s::jsonb, %s, %s::jsonb, %s, '1', %s
                )
                """,
                (
                    duplicate_insert_id,
                    fiber_a,
                    episode["episode_id"],
                    json.dumps(descriptor),
                    fx.canonical_digest(descriptor),
                    json.dumps(inverse),
                    fx.canonical_digest(inverse),
                    fx.canonical_digest("1"),
                ),
            )
    except Exception as exc:
        chain.bootstrap.rollback()
        code = getattr(exc, "sqlstate", None) or getattr(exc, "pgcode", None)
        check(code == "23505", f"SLOT-002: existing service address index did not reject the duplicate: {code}: {exc}")
    else:
        chain.bootstrap.rollback()
        raise AssertionError("SLOT-002: duplicate service address was accepted")
    _close_fiber(chain, fiber_a, "SLOT-002 provider A")


def _live_slot_003b(chain: fx.ScratchChain, owner: fx.OwnerRef) -> None:
    provider, provider_active = _install_active(
        chain,
        owner,
        provides=[_provide("model", "main", builtin=True), _provide("model", "cheap")],
        label="SLOT-003B provider",
    )
    consumer_main, _main_active = _install_active(chain, owner, requires=["slot:model:main"], label="SLOT-003B main consumer")
    consumer_cheap, _cheap_active = _install_active(chain, owner, requires=["slot:model:cheap"], label="SLOT-003B cheap consumer")
    provider_fiber = provider.payload["fiber_id"]
    main_pin = _pin_for(chain.bootstrap, consumer_main.payload["fiber_id"], "slot:model:main")
    cheap_pin = _pin_for(chain.bootstrap, consumer_cheap.payload["fiber_id"], "slot:model:cheap")
    check(main_pin["pin_id"] != cheap_pin["pin_id"], "SLOT-003B: pins are not independent rows")
    check(main_pin["key"] == "slot:model:main" and cheap_pin["key"] == "slot:model:cheap", "SLOT-003B: pin keys")
    provider_epoch = _episode_epoch(chain.bootstrap, provider_active.episode_id)
    contributions = {row["key"]: row for row in _contributions(chain.bootstrap, provider_fiber)}
    for pin, key in ((main_pin, "slot:model:main"), (cheap_pin, "slot:model:cheap")):
        contribution = contributions[key]
        check(pin["contribution_id"] == contribution["contribution_id"], f"SLOT-003B: {key} pin contribution")
        check(pin["provider_fiber_id"] == provider_fiber, f"SLOT-003B: {key} provider fiber")
        check(pin["provider_episode_id"] == provider_active.episode_id, f"SLOT-003B: {key} provider episode")
        check(pin["provider_epoch"] == provider_epoch, f"SLOT-003B: {key} provider epoch")
        check(pin["contract_digest"] == contribution["contract_digest"], f"SLOT-003B: {key} frozen contract digest")
        check(pin["frozen_descriptor"] == contribution["descriptor"], f"SLOT-003B: {key} frozen descriptor")
    _close_fiber(chain, consumer_main.payload["fiber_id"], "SLOT-003B main consumer")
    _close_fiber(chain, consumer_cheap.payload["fiber_id"], "SLOT-003B cheap consumer")
    _close_fiber(chain, provider_fiber, "SLOT-003B provider")


def _live_slot_003c(chain: fx.ScratchChain) -> None:
    contract = {"contract_version": "1"}
    one_model = [{"capability": "model_call", "contract": contract}]
    two_models = one_model + [{"capability": "model_call", "contract": contract}]
    model_tool = one_model + [{"capability": "tool_call", "contract": contract}]
    for bindings, expected, label in (
        (one_model, True, "SLOT-003C: one model_call"),
        (two_models, False, "SLOT-003C: two model_call"),
        (model_tool, True, "SLOT-003C: model_call plus tool_call"),
    ):
        row = _one(chain.bootstrap, "SELECT v29_cordis.run_bindings_valid(%s::jsonb) AS ok", (json.dumps(bindings),))
        check(bool(row["ok"]) is expected, label)


def _live_slot_004(chain: fx.ScratchChain, owner: fx.OwnerRef) -> None:
    cheap_key = "slot:model:cheap"
    main_key = "slot:model:main"
    main_install, main_active = _install_active(
        chain,
        owner,
        provides=[_provide("model", "main", builtin=True)],
        label="SLOT-004 main provider",
    )
    cheap_install, cheap_active = _install_active(
        chain,
        owner,
        provides=[_provide("model", "cheap")],
        label="SLOT-004 cheap provider",
    )
    cheap_fiber = cheap_install.payload["fiber_id"]
    main_fiber = main_install.payload["fiber_id"]
    resolved = _resolve_one(chain.bootstrap, main_active.scope_id, cheap_key)
    check(resolved is not None and resolved["available"] is True, "SLOT-004: cheap slot was not initially resolvable")
    control = fx.enter_closing(chain.login_connection, chain.bootstrap, cheap_fiber, label="SLOT-004 cheap closing")
    withdrawn = _contribution(chain.bootstrap, cheap_fiber, cheap_key)
    check(
        withdrawn["state"] == "withdrawn"
        and withdrawn["withdrawn_at"] is not None
        and withdrawn["released_at"] is None,
        "SLOT-004: cheap contribution is not withdrawn",
    )
    resolved = _resolve_one(chain.bootstrap, main_active.scope_id, cheap_key)
    check(resolved is not None and resolved["available"] is False, "SLOT-004: withdrawn cheap slot remained resolvable")
    main_resolved = _resolve_one(chain.bootstrap, main_active.scope_id, main_key)
    check(main_resolved is not None and main_resolved["available"] is True, "SLOT-004: main slot became unavailable")
    slot = fx.p6_slot(chain.login_connection, chain.bootstrap, cheap_fiber, control, label="SLOT-004 cheap P6")
    inverse = fx.apply_child(chain.login_connection, slot.continuation, label="SLOT-004 cheap inverse")
    _check_committed(inverse, "SLOT-004 cheap inverse")
    released = _contribution(chain.bootstrap, cheap_fiber, cheap_key)
    check(released["state"] == "released" and released["released_at"] is not None, "SLOT-004: cheap contribution is not released")
    resolved = _resolve_one(chain.bootstrap, main_active.scope_id, cheap_key)
    check(resolved is not None and resolved["available"] is False, "SLOT-004: released cheap slot fell back to main/default")
    _close_next(chain, inverse, "SLOT-004 cheap close")
    _close_fiber(chain, main_fiber, "SLOT-004 main provider")


def _live_slot_005(chain: fx.ScratchChain, owner: fx.OwnerRef) -> None:
    key = "slot:model:main"
    provider_install, provider_active = _install_active(
        chain,
        owner,
        provides=[_provide("model", "main", builtin=True)],
        label="SLOT-005 provider",
    )
    consumer_install, consumer_active = _install_active(chain, owner, requires=[key], label="SLOT-005 consumer")
    provider_fiber = provider_install.payload["fiber_id"]
    consumer_fiber = consumer_install.payload["fiber_id"]
    pin = _pin_for(chain.bootstrap, consumer_fiber, key)
    captured = _pin_snapshot(pin)
    provider_contribution = _contribution(chain.bootstrap, provider_fiber, key)
    check(provider_contribution["descriptor"].get("builtin") is True, "SLOT-005: provider is not a builtin default")

    provider_control = fx.enter_closing(chain.login_connection, chain.bootstrap, provider_fiber, label="SLOT-005 provider closing")
    withdrawn = _contribution(chain.bootstrap, provider_fiber, key)
    check(
        withdrawn["state"] == "withdrawn"
        and withdrawn["withdrawn_at"] is not None
        and withdrawn["released_at"] is None,
        "SLOT-005: provider contribution is not withdrawn-but-unreleased",
    )
    resolved = _resolve_one(chain.bootstrap, consumer_active.scope_id, key)
    check(resolved is not None and resolved["available"] is False, "SLOT-005: withdrawn provider remained resolvable")
    _assert_new_admission_refused(chain, owner, key, "SLOT-005")
    retained = _pin_by_id(chain.bootstrap, pin["pin_id"])
    check(_pin_snapshot(retained) == captured, "SLOT-005: frozen pin fields changed")
    check(retained["released_at"] is None, "SLOT-005: existing pin was not retained")

    provider_slot = fx.p6_slot(chain.login_connection, chain.bootstrap, provider_fiber, provider_control, label="SLOT-005 provider P6")
    deferred = fx.assert_zero_write(
        chain.bootstrap,
        lambda: fx.apply_child(chain.login_connection, provider_slot.continuation, label="SLOT-005 pin barrier"),
        label="SLOT-005 pin barrier zero-write",
    )
    _check_deferred(deferred, "SLOT-005 provider pin barrier")
    _assert_untouched_continuation(chain.bootstrap, provider_slot.continuation, "SLOT-005 provider pin barrier")

    consumer_control = fx.enter_closing(chain.login_connection, chain.bootstrap, consumer_fiber, label="SLOT-005 consumer closing")
    consumer_slot = fx.p6_slot(chain.login_connection, chain.bootstrap, consumer_fiber, consumer_control, label="SLOT-005 consumer P6")
    release = fx.apply_child(chain.login_connection, consumer_slot.continuation, label="SLOT-005 frozen pin release")
    _check_committed(release, "SLOT-005 frozen pin release")
    release_events = fx._read_dicts(
        chain.bootstrap,
        "SELECT payload FROM v29_cordis.events WHERE effect_id = %s::uuid AND event_kind = 'pins_released'",
        (consumer_slot.continuation.effect_id,),
    )
    check(len(release_events) == 1, "SLOT-005: pins_released event missing")
    check(release_events[0]["payload"]["activation_pin_ids"] == [pin["pin_id"]], "SLOT-005: teardown did not release the original pin")
    _close_next(chain, release, "SLOT-005 consumer close")
    released_pin = _pin_by_id(chain.bootstrap, pin["pin_id"])
    check(released_pin["released_at"] is not None, "SLOT-005: frozen pin was not released")
    check(_pin_snapshot(released_pin) == captured, "SLOT-005: pin identity was re-resolved during teardown")

    resumed = fx.apply_child(chain.login_connection, provider_slot.continuation, label="SLOT-005 provider inverse")
    _check_committed(resumed, "SLOT-005 provider inverse")
    inverse_events = fx._read_dicts(
        chain.bootstrap,
        "SELECT payload FROM v29_cordis.events WHERE effect_id = %s::uuid AND event_kind = 'contributions_released'",
        (provider_slot.continuation.effect_id,),
    )
    check(len(inverse_events) == 1, "SLOT-005: provider inverse event missing")
    check(inverse_events[0]["payload"]["contribution_ids"] == [provider_contribution["contribution_id"]], "SLOT-005: inverse did not follow the original contribution")
    _close_next(chain, resumed, "SLOT-005 provider close")
    final_pin = _pin_by_id(chain.bootstrap, pin["pin_id"])
    check(_pin_snapshot(final_pin) == captured, "SLOT-005: old pin fields changed after provider inverse")


def _live_slot_008(chain: fx.ScratchChain, owner: fx.OwnerRef) -> None:
    key = "slot:tools:cheap"
    provider_install, provider_active = _install_active(
        chain,
        owner,
        provides=[_provide("tools", "cheap")],
        label="SLOT-008 provider",
    )
    consumer_install, _consumer_active = _install_active(chain, owner, requires=[key], label="SLOT-008 consumer")
    provider_fiber = provider_install.payload["fiber_id"]
    pin = _pin_for(chain.bootstrap, consumer_install.payload["fiber_id"], key)
    contribution = _contribution(chain.bootstrap, provider_fiber, key)
    check(pin["key"] == key, "SLOT-008: pin key is not the full named-stack key")
    check(pin["contribution_id"] == contribution["contribution_id"], "SLOT-008: pin contribution")
    check(pin["provider_fiber_id"] == provider_fiber, "SLOT-008: provider fiber")
    check(pin["provider_episode_id"] == provider_active.episode_id, "SLOT-008: provider episode")
    check(pin["provider_epoch"] == _episode_epoch(chain.bootstrap, provider_active.episode_id), "SLOT-008: provider epoch")
    check(pin["contract_digest"] == contribution["contract_digest"], "SLOT-008: contract digest")
    check(pin["frozen_descriptor"] == contribution["descriptor"], "SLOT-008: frozen descriptor")
    check(contribution["kind"] == "service" and contribution["realm"] == "root", "SLOT-008: slot row shape")
    check(contribution["descriptor"]["capability"] == "tool_call", "SLOT-008: tools capability")
    _close_fiber(chain, consumer_install.payload["fiber_id"], "SLOT-008 consumer")
    _close_fiber(chain, provider_fiber, "SLOT-008 provider")


def _live_slot_009(chain: fx.ScratchChain, owner: fx.OwnerRef) -> None:
    key = "slot:model:main"
    provider_install, _provider_active = _install_active(
        chain,
        owner,
        provides=[_provide("model", "main", builtin=True)],
        label="SLOT-009 default provider",
    )
    consumer_install, _consumer_active = _install_active(chain, owner, requires=[key], label="SLOT-009 consumer")
    provider_fiber = provider_install.payload["fiber_id"]
    consumer_fiber = consumer_install.payload["fiber_id"]
    old_pin = _pin_for(chain.bootstrap, consumer_fiber, key)
    old_contribution = _contribution(chain.bootstrap, provider_fiber, key)
    provider_control = fx.enter_closing(chain.login_connection, chain.bootstrap, provider_fiber, label="SLOT-009 provider closing")
    withdrawn = _contribution(chain.bootstrap, provider_fiber, key)
    check(withdrawn["state"] == "withdrawn" and withdrawn["released_at"] is None, "SLOT-009: replace did not start with withdraw/drain")
    check(_resolve_one(chain.bootstrap, provider_install.payload["scope"]["id"], key)["available"] is False, "SLOT-009: replaced key still resolves")

    replacement = _install_owned_validated(
        chain,
        owner,
        provides=[_provide("model", "main")],
        label="SLOT-009 replacement",
    )
    replacement_fiber = replacement.payload["fiber_id"]
    first = fx.reconcile(chain.login_connection, replacement_fiber, "on", 0, label="SLOT-009 replacement on")
    _check_committed(first, "SLOT-009 replacement on")
    _drive_activation(chain, first, "SLOT-009 replacement activation")
    _assert_provide_conflict_failure(chain, replacement_fiber, key, "SLOT-009 replacement before pin release")
    inverse_before = fx._read_dicts(
        chain.bootstrap,
        "SELECT global_seq FROM v29_cordis.events WHERE entity_id = %s::uuid AND event_kind = 'contributions_released'",
        (provider_fiber,),
    )
    check(inverse_before == [], "SLOT-009: inverse happened before the live pin was released")
    provider_slot = fx.p6_slot(chain.login_connection, chain.bootstrap, provider_fiber, provider_control, label="SLOT-009 provider P6")
    deferred = fx.assert_zero_write(
        chain.bootstrap,
        lambda: fx.apply_child(chain.login_connection, provider_slot.continuation, label="SLOT-009 pin barrier"),
        label="SLOT-009 pin barrier zero-write",
    )
    _check_deferred(deferred, "SLOT-009 provider pin barrier")
    _assert_untouched_continuation(chain.bootstrap, provider_slot.continuation, "SLOT-009 provider pin barrier")

    consumer_control = fx.enter_closing(chain.login_connection, chain.bootstrap, consumer_fiber, label="SLOT-009 consumer closing")
    consumer_slot = fx.p6_slot(chain.login_connection, chain.bootstrap, consumer_fiber, consumer_control, label="SLOT-009 consumer P6")
    release = fx.apply_child(chain.login_connection, consumer_slot.continuation, label="SLOT-009 pin release")
    _check_committed(release, "SLOT-009 pin release")
    _close_next(chain, release, "SLOT-009 consumer close")
    resumed = fx.apply_child(chain.login_connection, provider_slot.continuation, label="SLOT-009 provider inverse")
    _check_committed(resumed, "SLOT-009 provider inverse")
    inverse_events = fx._read_dicts(
        chain.bootstrap,
        "SELECT entity_id, payload FROM v29_cordis.events WHERE effect_id = %s::uuid AND event_kind = 'contributions_released'",
        (provider_slot.continuation.effect_id,),
    )
    check(len(inverse_events) == 1, "SLOT-009: provider inverse event missing")
    check(inverse_events[0]["entity_id"] == provider_fiber, "SLOT-009: installer/consumer took the inverse")
    check(inverse_events[0]["payload"]["contribution_ids"] == [old_contribution["contribution_id"]], "SLOT-009: inverse target")
    _close_next(chain, resumed, "SLOT-009 provider close")
    consumer_inverse = fx._read_dicts(
        chain.bootstrap,
        "SELECT global_seq FROM v29_cordis.events WHERE entity_id = %s::uuid AND event_kind = 'contributions_released'",
        (consumer_fiber,),
    )
    check(consumer_inverse == [], "SLOT-009: consumer was credited with the provider inverse")

    replacement_after, _replacement_active = _install_active(
        chain,
        owner,
        provides=[_provide("model", "main")],
        label="SLOT-009 replacement after release",
    )
    new_contribution = _contribution(chain.bootstrap, replacement_after.payload["fiber_id"], key)
    check(new_contribution["contribution_id"] != old_contribution["contribution_id"], "SLOT-009: replacement did not take the released address")
    check(new_contribution["state"] == "active", "SLOT-009: replacement is not active")
    old_pin_after = _pin_by_id(chain.bootstrap, old_pin["pin_id"])
    check(old_pin_after["contribution_id"] == old_contribution["contribution_id"], "SLOT-009: old pin was re-resolved to the replacement")
    _close_fiber(chain, replacement_after.payload["fiber_id"], "SLOT-009 replacement")


def _live_slot_009b_case(chain: fx.ScratchChain, owner: fx.OwnerRef, pinned_phase: str, label: str) -> None:
    provider, _provider_active = _install_active(
        chain,
        owner,
        provides=[_provide("model", "main", builtin=True), _provide("tools", "main")],
        label=f"{label} provider",
    )
    provider_fiber = provider.payload["fiber_id"]
    pinned_key = slots.slot_key(pinned_phase, "main")
    consumer, _consumer_active = _install_active(chain, owner, requires=[pinned_key], label=f"{label} consumer")
    consumer_fiber = consumer.payload["fiber_id"]
    pin = _pin_for(chain.bootstrap, consumer_fiber, pinned_key)
    before = _contributions(chain.bootstrap, provider_fiber)
    check([row["seq"] for row in before] == [1, 0], f"{label}: baseline seq order")
    by_key = {row["key"]: row for row in before}
    pinned = by_key[pinned_key]
    other_key = "slot:model:main" if pinned_key == "slot:tools:main" else "slot:tools:main"
    other = by_key[other_key]
    check(
        (pinned["seq"] > other["seq"]) if pinned_phase == "tools" else (pinned["seq"] < other["seq"]),
        f"{label}: pinned contribution is not on the requested seq side",
    )
    provider_control = fx.enter_closing(chain.login_connection, chain.bootstrap, provider_fiber, label=f"{label} provider closing")
    provider_slot = fx.p6_slot(chain.login_connection, chain.bootstrap, provider_fiber, provider_control, label=f"{label} provider P6")
    deferred = fx.assert_zero_write(
        chain.bootstrap,
        lambda: fx.apply_child(chain.login_connection, provider_slot.continuation, label=f"{label} pin barrier"),
        label=f"{label} pin barrier zero-write",
    )
    _check_deferred(deferred, f"{label} provider pin barrier")
    barrier_rows = _contributions(chain.bootstrap, provider_fiber)
    check(
        all(row["state"] == "withdrawn" and row["released_at"] is None for row in barrier_rows),
        f"{label}: provider episode released a contribution while pinned",
    )
    check(pinned["seq"] is not None, f"{label}: pinned contribution disappeared")
    consumer_control = fx.enter_closing(chain.login_connection, chain.bootstrap, consumer_fiber, label=f"{label} consumer closing")
    consumer_slot = fx.p6_slot(chain.login_connection, chain.bootstrap, consumer_fiber, consumer_control, label=f"{label} consumer P6")
    release = fx.apply_child(chain.login_connection, consumer_slot.continuation, label=f"{label} pin release")
    _check_committed(release, f"{label} pin release")
    _close_next(chain, release, f"{label} consumer close")
    pin_after = _pin_by_id(chain.bootstrap, pin["pin_id"])
    check(pin_after["released_at"] is not None, f"{label}: consumer close did not release the pin")
    resumed = fx.apply_child(chain.login_connection, provider_slot.continuation, label=f"{label} provider inverse")
    _check_committed(resumed, f"{label} provider inverse")
    inverse_events = fx._read_dicts(
        chain.bootstrap,
        "SELECT payload FROM v29_cordis.events WHERE effect_id = %s::uuid AND event_kind = 'contributions_released'",
        (provider_slot.continuation.effect_id,),
    )
    check(len(inverse_events) == 1, f"{label}: provider inverse event missing")
    check(
        inverse_events[0]["payload"]["contribution_ids"] == [row["contribution_id"] for row in before],
        f"{label}: inverse did not follow strict seq DESC",
    )
    _close_next(chain, resumed, f"{label} provider close")


def _live_slot_009b(chain: fx.ScratchChain, owner: fx.OwnerRef) -> None:
    _live_slot_009b_case(chain, owner, "tools", "SLOT-009B pinned-high")
    _live_slot_009b_case(chain, owner, "model", "SLOT-009B pinned-low")


def _live_slot_011b(chain: fx.ScratchChain, owner: fx.OwnerRef) -> None:
    key = "slot:model:main"
    slots.assert_live_slot_realm_root(chain.bootstrap, owner.scope_id, key)
    check(True, "SLOT-011B: clean root scope accepted")
    _expect_error(
        "slot_scope_missing",
        lambda: slots.assert_live_slot_realm_root(chain.bootstrap, str(uuid.uuid4()), key),
        "SLOT-011B: missing scope",
    )
    child = _insert_scope(chain, owner.scope_id, realm_overrides={key: "root"})
    grandchild = _insert_scope(chain, child)
    _expect_error(
        "slot_realm_override",
        lambda: slots.assert_live_slot_realm_root(chain.bootstrap, grandchild, key),
        "SLOT-011B: inherited slot override",
    )
    _expect_error(
        "slot_scope_closed",
        lambda: slots.assert_live_slot_realm_root(chain.bootstrap, _insert_scope(chain, owner.scope_id, closed=True), key),
        "SLOT-011B: closed scope",
    )
    tools_key = "slot:tools:main"
    intercept_child = _insert_scope(
        chain,
        owner.scope_id,
        intercept={
            "v": 1,
            "rules": [{"realm": "root", "key": tools_key, "action": "reject"}],
        },
    )
    intercept_grandchild = _insert_scope(chain, intercept_child)
    _expect_error(
        "slot_intercept",
        lambda: slots.assert_live_slot_realm_root(chain.bootstrap, intercept_grandchild, tools_key),
        "SLOT-011B: inherited slot intercept",
    )
    non_root_child = _insert_scope(chain, owner.scope_id, realm_overrides={key: "cheap"})
    _expect_error(
        "slot_realm_override",
        lambda: slots.assert_live_slot_realm_root(chain.bootstrap, non_root_child, key),
        "SLOT-011B: non-root effective realm",
    )
    malformed_intercepts = (
        ({"v": 1, "rules": []}, "empty rules"),
        ({"v": 1, "rules": [{"realm": "root", "key": "ordinary"}]}, "missing action"),
        (
            {
                "v": 1,
                "rules": [
                    {
                        "realm": "root",
                        "key": "ordinary",
                        "action": "replace",
                        "descriptor": {"capability": "cap"},
                        "descriptor_digest": "0" * 64,
                        "contract_version": "1",
                    }
                ],
            },
            "digest mismatch",
        ),
    )
    for malformed, label in malformed_intercepts:
        bad_scope = _insert_scope(chain, owner.scope_id, intercept=malformed)
        _expect_error(
            "slot_scope_unavailable",
            lambda bad_scope=bad_scope: slots.assert_live_slot_realm_root(chain.bootstrap, bad_scope, key),
            f"SLOT-011B: malformed intercept ({label})",
        )
    bad_override = _insert_scope(chain, owner.scope_id, realm_overrides={key: 3})
    _expect_error(
        "slot_scope_unavailable",
        lambda: slots.assert_live_slot_realm_root(chain.bootstrap, bad_override, key),
        "SLOT-011B: malformed realm override value",
    )


def _live_slot_012b(chain: fx.ScratchChain, owner: fx.OwnerRef) -> None:
    provides = [_provide("model", "main"), _provide("tools", "main")]
    contracts = _contracts_for(provides)
    legal_manifest = _manifest(provides=provides)
    negative_manifest = copy.deepcopy(legal_manifest)
    negative_manifest["uses"] = []

    def shape_ok(manifest: dict[str, Any]) -> bool:
        row = _one(
            chain.bootstrap,
            "SELECT v29_cordis.manifest_shape_valid(%s::jsonb, %s::jsonb) AS ok",
            (json.dumps(manifest), json.dumps(contracts)),
        )
        return bool(row["ok"])

    check(shape_ok(legal_manifest) is True, "SLOT-012B: frozen manifest shape rejects the legal slot manifest")
    check(shape_ok(negative_manifest) is False, "SLOT-012B: frozen manifest shape accepts uses/exports/extra")

    base = _install_owned_validated(
        chain,
        owner,
        provides=provides,
        commit=False,
        label="SLOT-012B base payload",
    )
    negative_payload = copy.deepcopy(base.payload)
    chain.login_connection.rollback()
    before_negative = fx.snapshot(chain.bootstrap)
    negative_payload["manifest"] = negative_manifest
    negative = fx._advance_command(
        chain.login_connection,
        "command_install",
        negative_payload,
        "g3s/slot-012b/negative",
        commit=False,
        label="SLOT-012B negative install",
    )
    check(
        negative.response.get("v") == 1
        and negative.response.get("error", {}).get("code") == "invalid_args",
        f"SLOT-012B: normal install entry did not reject the negative manifest: {negative.response}",
    )
    with chain.login_connection.cursor() as cursor:
        cursor.execute(
            "SELECT count(*) FROM v29_cordis.installs WHERE install_id = %s::uuid",
            (negative_payload["install_id"],),
        )
        in_transaction_count = int(cursor.fetchone()[0])
    check(in_transaction_count == 0, "SLOT-012B: rejected install left an install row in the transaction")
    chain.login_connection.rollback()
    after_negative = fx.snapshot(chain.bootstrap)
    check(before_negative == after_negative, "SLOT-012B: rejected install changed committed state")
    gone = _one(
        chain.bootstrap,
        "SELECT count(*) AS count FROM v29_cordis.installs WHERE install_id = %s::uuid",
        (negative_payload["install_id"],),
    )
    check(int(gone["count"]) == 0, "SLOT-012B: rejected install left an install row")

    positive, _active = _install_active(chain, owner, provides=provides, label="SLOT-012B legal install")
    check(positive.response.get("disposition") == "committed", "SLOT-012B: normal install entry rejected the legal slot manifest")
    _close_fiber(chain, positive.payload["fiber_id"], "SLOT-012B legal provider")


def _live_slot_014(chain: fx.ScratchChain) -> None:
    before = fx.snapshot(chain.bootstrap)
    for phase in slots.RESERVED_PHASES:
        manifest = _manifest_for(
            provides=[
                {
                    "key": slots.slot_key(phase, "main"),
                    "descriptor": {"capability": f"{phase}_call"},
                    "contract_version": "1",
                }
            ]
        )
        _expect_error(
            "reserved_phase",
            lambda manifest=manifest: slots.validate_manifest_slot_keys(manifest),
            f"SLOT-014 live host boundary: reserved phase {phase}",
        )
    for phase, capability in (("model", "tool_call"), ("tools", "model_call")):
        manifest = _manifest_for(
            provides=[
                {
                    "key": slots.slot_key(phase, "main"),
                    "descriptor": {"capability": capability},
                    "contract_version": "1",
                }
            ]
        )
        _expect_error(
            "capability_mismatch",
            lambda manifest=manifest: slots.validate_manifest_slot_keys(manifest),
            f"SLOT-013 live host boundary: {phase} with {capability}",
        )
    after = fx.snapshot(chain.bootstrap)
    check(before == after, "SLOT-014: rejected host constructions wrote database state")


def _run_live() -> int:
    global CASES
    CASES = 0
    try:
        for case in STATIC_CASES:
            case()
    except (AssertionError, ValueError, TypeError) as exc:
        print(f"[failed] v29 g3s slots live cases={CASES}; error={exc}")
        return 1
    from v29 import migrations

    try:
        with _scratch_g3_chain("slots") as chain:
            owner = _world(chain)
            _live_slot_006(chain, owner)
            _live_slot_007(chain, owner)
            _live_slot_002(chain, owner)
            _live_slot_003b(chain, owner)
            _live_slot_003c(chain)
            _live_slot_004(chain, owner)
            _live_slot_005(chain, owner)
            _live_slot_008(chain, owner)
            _live_slot_009(chain, owner)
            _live_slot_009b(chain, owner)
            _live_slot_011b(chain, owner)
            _live_slot_012b(chain, owner)
            _live_slot_014(chain)
    except migrations.PostgreSQLUnavailable:
        print(f"[not_run] v29 g3s slots live; reason=postgresql_unavailable; cases={CASES}; vectors_pass=0")
        return 2
    except (AssertionError, ValueError, TypeError) as exc:
        print(f"[failed] v29 g3s slots live cases={CASES}; error={exc}")
        return 1
    print(f"[passed] v29 g3s slots live; cases={CASES}; vectors_pass=0")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="run the scratch PostgreSQL 18.4 vectors")
    args = parser.parse_args(argv)
    if args.live:
        return _run_live()

    global CASES
    CASES = 0
    try:
        for case in STATIC_CASES:
            case()
    except (AssertionError, ValueError, TypeError) as exc:
        print(f"[failed] v29 g3s slots cases={CASES}; error={exc}")
        return 1
    print(f"[passed] v29 g3s slots static; cases={CASES}; vectors_pass=0")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
