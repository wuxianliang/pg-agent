#!/usr/bin/env python3
"""Shared frozen fixture for the V29 G2 B5 kernel gates.

This module is deliberately test infrastructure only.  It creates real login
subjects through :mod:`v29.migrations`, constructs canonical request envelopes,
and drives all ordinary lifecycle writes through the single authoritative
``v29_cordis.advance`` entrypoint.  It never imports the database driver
directly; the migration module remains the repository's single loader.
"""
from __future__ import annotations

import argparse
import base64
import contextlib
import copy
import hashlib
import sys
import uuid
from dataclasses import dataclass
from datetime import date, datetime, time
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parent.parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v29.contracts.envelope import canonical_digest, canonical_json_bytes, parse_canonical_json

ROOT_INSTALL_PAYLOAD: dict[str, Any] = {
    "install_id": "00000000-0000-4000-8000-0000000000b4",
    "fiber_id": "00000000-0000-4000-8000-0000000000b5",
    "scope": {
        "mode": "root",
        "id": "00000000-0000-4000-8000-0000000000b3",
        "realm_overrides": {},
    },
    "owner": None,
    "identity": "b41-root-fixture",
    "version": "1",
    "manifest": {"requires": [], "provides": [], "priority": 0, "check": {}},
    "artifact_digest": "a" * 64,
    "artifact_kind": "process_invoke",
    "contracts": {},
    "policy_ref": None,
    "overlay": {},
}
ROOT_INSTALL_KEYS = frozenset(ROOT_INSTALL_PAYLOAD)
ROOT_PAYLOAD_DIGEST = "f3f8c4eb78d88a87ac3a91acc23c60f4a517fdacf0f676084e1520bfbdd79fa8"
ROOT_INSTALL_MANIFEST_SHA256 = "8aa403b26de39fbefa35b8fa9325248a0a902800fd9af51e859e35fff0d891d1"
ROOT_INSTALL_CONTRACTS_SHA256 = "44136fa355b3678a1146ad16f7e8649e94fb4fc21fe77e8310c060f61caaff8a"
ROOT_INSTALL_LOGICAL_ARTIFACT_ID = "287bee96f80c6e8b1b9ac310d34da24cb7905205937f20f532dd90a7d4a4feb4"
ROOT_REQUEST_KEY = "b4/root-command-install"
COMMAND_KINDS = frozenset({"command_install", "command_reconcile", "command_dispose"})
SETTLEMENT_CLASSES = frozenset({"success", "failure", "unknown"})
LOGIN_GROUPS = frozenset({"v29_loader_admin", "v29_runtime", "v29_operator", "v29_readonly"})
FIXED_ROLES = (
    "v29_migration_admin",
    "v29_cordis_executor",
    "v29_exec_owner",
    "v29_obligation_service",
    "v29_runtime",
    "v29_operator",
    "v29_loader_admin",
    "v29_readonly",
    "v29_wasm_extension_owner",
    "v29_wasm_executor",
    "v29_wasm_receipt_writer",
)
LOGIN_PATTERN = r"^v29c_[0-9a-f]{20}$"
SNAPSHOT_TABLES = (
    "scopes",
    "installs",
    "fibers",
    "episodes",
    "contributions",
    "pins",
    "runs",
    "effects",
    "events",
    "event_allocator",
    "requests",
    "debts",
    "debt_resolutions",
    "successor_readiness",
    "session_bindings",
    "compensation_policies",
    "operator_approvals",
    "operator_reconcile_windows",
)
SNAPSHOT_QUERIES = {
    "scopes": "SELECT xmin::text AS row_xmin, t.* FROM v29_cordis.scopes t ORDER BY t.scope_id",
    "installs": "SELECT xmin::text AS row_xmin, t.* FROM v29_cordis.installs t ORDER BY t.install_id",
    "fibers": "SELECT xmin::text AS row_xmin, t.* FROM v29_cordis.fibers t ORDER BY t.fiber_id",
    "episodes": "SELECT xmin::text AS row_xmin, t.* FROM v29_cordis.episodes t ORDER BY t.fiber_id, t.epoch, t.episode_id",
    "contributions": "SELECT xmin::text AS row_xmin, t.* FROM v29_cordis.contributions t ORDER BY t.fiber_id, t.episode_id, t.seq, t.contribution_id",
    "pins": "SELECT xmin::text AS row_xmin, t.* FROM v29_cordis.pins t ORDER BY t.pin_id",
    "runs": "SELECT xmin::text AS row_xmin, t.* FROM v29_cordis.runs t ORDER BY t.run_id",
    "effects": "SELECT xmin::text AS row_xmin, t.* FROM v29_cordis.effects t ORDER BY t.effect_id",
    "events": "SELECT xmin::text AS row_xmin, t.* FROM v29_cordis.events t ORDER BY t.global_seq",
    "event_allocator": "SELECT xmin::text AS row_xmin, t.* FROM v29_cordis.event_allocator t ORDER BY t.singleton",
    "requests": "SELECT xmin::text AS row_xmin, t.* FROM v29_cordis.requests t ORDER BY t.principal, t.request_key",
    "debts": "SELECT xmin::text AS row_xmin, t.* FROM v29_cordis.debts t ORDER BY t.debt_id",
    "debt_resolutions": "SELECT xmin::text AS row_xmin, t.* FROM v29_cordis.debt_resolutions t ORDER BY t.resolution_id",
    "successor_readiness": "SELECT xmin::text AS row_xmin, t.* FROM v29_cordis.successor_readiness t ORDER BY t.run_id, t.stage_seq, t.stage",
    "session_bindings": "SELECT xmin::text AS row_xmin, t.* FROM v29_cordis.session_bindings t ORDER BY t.session_id",
    "compensation_policies": "SELECT xmin::text AS row_xmin, t.* FROM v29_cordis.compensation_policies t ORDER BY t.compensation_policy_id",
    "operator_approvals": "SELECT xmin::text AS row_xmin, t.* FROM v29_cordis.operator_approvals t ORDER BY t.approval_ref",
    "operator_reconcile_windows": "SELECT xmin::text AS row_xmin, t.* FROM v29_cordis.operator_reconcile_windows t ORDER BY t.window_id",
}

CASES = 0


@dataclass(frozen=True)
class LoginHandle:
    login: str
    group: str
    principal: uuid.UUID
    connection: Any


@dataclass(frozen=True)
class ScratchChain:
    cluster: Any
    bootstrap: Any
    login_connection: Any
    login: str
    group: str
    principal: uuid.UUID
    registry: Any
    applied: tuple[int, ...]
    postgresql_version: str
    postgresql_version_num: int


@dataclass(frozen=True)
class CommandResult:
    kind: str
    payload: dict[str, Any]
    request_key: str
    effect_id: uuid.UUID
    envelope: dict[str, Any]
    raw_response: bytes
    response: dict[str, Any]
    request_bytes: bytes


@dataclass(frozen=True)
class Continuation:
    parent_effect_id: str
    ordinal: int
    effect_id: str
    kind: str
    request_key: str
    payload: dict[str, Any]
    envelope: dict[str, Any]


@dataclass(frozen=True)
class OwnerRef:
    fiber_id: str
    episode_id: str
    scope_id: str


@dataclass(frozen=True)
class ActivationResult:
    owner: OwnerRef
    steps: tuple[CommandResult, ...]


@dataclass(frozen=True)
class P6Slot:
    off: CommandResult
    continuation: Continuation
    control_seq: int


@dataclass(frozen=True)
class DrainResult:
    slot: P6Slot
    steps: tuple[CommandResult, ...]


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def check(condition: bool, label: str) -> None:
    global CASES
    CASES += 1
    _require(condition, label)


def _freeze(value: Any) -> Any:
    if isinstance(value, memoryview):
        return bytes(value).hex()
    if isinstance(value, bytes):
        return value.hex()
    if isinstance(value, uuid.UUID):
        return str(value)
    if isinstance(value, (datetime, date, time)):
        return value.isoformat()
    if isinstance(value, dict):
        return {str(key): _freeze(value[key]) for key in sorted(value, key=str)}
    if isinstance(value, (list, tuple)):
        return [_freeze(item) for item in value]
    return value


def _fetch_dicts(cursor: Any, query: str, params: tuple[Any, ...] | list[Any] = ()) -> list[dict[str, Any]]:
    cursor.execute(query, params)
    names = [column.name if hasattr(column, "name") else column[0] for column in cursor.description]
    rows = []
    for row in cursor.fetchall():
        rows.append({name: _freeze(value) for name, value in zip(names, row)})
    return rows


def _read_dicts(connection: Any, query: str, params: tuple[Any, ...] | list[Any] = ()) -> list[dict[str, Any]]:
    connection.rollback()
    try:
        with connection.cursor() as cursor:
            rows = _fetch_dicts(cursor, query, params)
    finally:
        connection.rollback()
    return rows


def principal_id(login: str) -> uuid.UUID:
    return uuid.UUID(hashlib.md5(login.encode("utf-8")).hexdigest())


def effect_id_for(principal: uuid.UUID, kind: str, request_key: str) -> uuid.UUID:
    material = f"{principal}:{kind}:{request_key}".encode("utf-8")
    return uuid.UUID(hashlib.sha256(material).hexdigest()[:32])


def successor_request_key(parent_effect_id: uuid.UUID | str, ordinal: int) -> str:
    return f"cordis/reconcile/{parent_effect_id}/{ordinal}"


def command(kind: str, payload: dict[str, Any], request_key: str) -> dict[str, Any]:
    if kind not in COMMAND_KINDS:
        raise ValueError(f"unsupported command kind: {kind}")
    if not isinstance(payload, dict):
        raise TypeError("command payload must be an object")
    if not isinstance(request_key, str) or not request_key or len(request_key) > 512:
        raise ValueError("request_key must be non-empty text of at most 512 characters")
    canonical = canonical_json_bytes(payload)
    return {
        "v": 1,
        "class": "command",
        "claim": None,
        "body": {
            "op": "admit_and_apply",
            "kind": kind,
            "request_key": request_key,
            "canonical_bytes": base64.b64encode(canonical).decode("ascii"),
            "payload": copy.deepcopy(payload),
        },
    }


def claim(lease_ms: int) -> dict[str, Any]:
    if not isinstance(lease_ms, int) or lease_ms < 1 or lease_ms > 300000:
        raise ValueError("lease_ms must be an integer in [1, 300000]")
    return {
        "v": 1,
        "class": "claim",
        "claim": None,
        "body": {"lease_ms": lease_ms},
    }


def settlement(class_name: str, body: dict[str, Any], claim_token: dict[str, Any]) -> dict[str, Any]:
    if class_name not in SETTLEMENT_CLASSES:
        raise ValueError(f"unsupported settlement class: {class_name}")
    if not isinstance(body, dict):
        raise TypeError("settlement body must be an object")
    if not isinstance(claim_token, dict) or sorted(claim_token) != ["attempt", "fence", "owner"]:
        raise ValueError("claim_token must be the exact {owner, attempt, fence} object returned by a claim response")
    owner = claim_token["owner"]
    attempt = claim_token["attempt"]
    fence = claim_token["fence"]
    if not isinstance(owner, str) or not 1 <= len(owner) <= 63:
        raise ValueError("claim owner must be text of length 1..63")
    if (
        not isinstance(attempt, int)
        or isinstance(attempt, bool)
        or not isinstance(fence, int)
        or isinstance(fence, bool)
        or not 0 <= attempt <= 9223372036854775807
        or not 0 <= fence <= 9223372036854775807
    ):
        raise ValueError("claim attempt/fence must be non-negative bigint integers")
    return {
        "v": 1,
        "class": class_name,
        "claim": copy.deepcopy(claim_token),
        "body": copy.deepcopy(body),
    }


def success(body: dict[str, Any], claim_token: dict[str, Any]) -> dict[str, Any]:
    return settlement("success", body, claim_token)


def failure(body: dict[str, Any], claim_token: dict[str, Any]) -> dict[str, Any]:
    return settlement("failure", body, claim_token)


def unknown(body: dict[str, Any], claim_token: dict[str, Any]) -> dict[str, Any]:
    return settlement("unknown", body, claim_token)


def advance(
    connection: Any,
    effect_id: uuid.UUID | str,
    envelope: dict[str, Any],
    *,
    commit: bool = True,
    label: str = "advance",
) -> tuple[bytes, dict[str, Any], bytes]:
    request_bytes = canonical_json_bytes(envelope)
    with connection.cursor() as cursor:
        cursor.execute("SELECT v29_cordis.advance(%s::uuid, %s::bytea)", (str(effect_id), request_bytes))
        row = cursor.fetchone()
    _require(row is not None, f"{label}: advance returned no row")
    raw_value = row[0]
    if isinstance(raw_value, memoryview):
        raw = bytes(raw_value)
    elif isinstance(raw_value, bytes):
        raw = raw_value
    else:
        raw = bytes(raw_value)
    response = parse_canonical_json(raw)
    _require(raw == canonical_json_bytes(response), f"{label}: response is not canonical JSON")
    if commit:
        connection.commit()
    return raw, response, request_bytes


def _session_user(connection: Any) -> str:
    with connection.cursor() as cursor:
        cursor.execute("SELECT session_user")
        row = cursor.fetchone()
    _require(row is not None and isinstance(row[0], str), "could not determine session_user")
    return row[0]


def _advance_command(
    connection: Any,
    kind: str,
    payload: dict[str, Any],
    request_key: str,
    *,
    commit: bool = True,
    label: str = "command",
) -> CommandResult:
    envelope = command(kind, payload, request_key)
    actor = _session_user(connection)
    effect = effect_id_for(principal_id(actor), kind, request_key)
    raw, response, request_bytes = advance(connection, effect, envelope, commit=commit, label=label)
    return CommandResult(
        kind=kind,
        payload=copy.deepcopy(payload),
        request_key=request_key,
        effect_id=effect,
        envelope=envelope,
        raw_response=raw,
        response=response,
        request_bytes=request_bytes,
    )


def open_login(cluster: Any, group: str) -> LoginHandle:
    import v29.migrations as migrations

    if group not in LOGIN_GROUPS:
        raise ValueError(f"group must be one of {sorted(LOGIN_GROUPS)}")
    login = "v29c_" + uuid.uuid4().hex[:20]
    bootstrap = cluster.connect()
    try:
        with bootstrap.cursor() as cursor:
            cursor.execute(
                migrations._STATIC_SQL(
                    "CREATE ROLE {} LOGIN INHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS"
                ).format(migrations._STATIC_IDENT(login))
            )
            cursor.execute(
                migrations._STATIC_SQL("GRANT {} TO {}").format(
                    migrations._STATIC_IDENT(group), migrations._STATIC_IDENT(login)
                )
            )
        bootstrap.commit()
        rows = _read_dicts(
            bootstrap,
            """
            SELECT r.rolcanlogin, r.rolinherit, r.rolsuper, r.rolcreatedb, r.rolcreaterole,
                   r.rolreplication, r.rolbypassrls,
                   (SELECT count(*) FROM pg_auth_members m WHERE m.member = r.oid) AS membership_count,
                   v29_cordis.role_allowed(%s, 'command', 'command_install', 'admit_and_apply') AS install_allowed
            FROM pg_roles r WHERE r.rolname = %s
            """,
            (login, login),
        )
    finally:
        bootstrap.close()
    _require(len(rows) == 1, f"{login}: created login role is missing")
    shape = rows[0]
    _require(
        shape["rolcanlogin"] is True
        and shape["rolinherit"] is True
        and shape["rolsuper"] is False
        and shape["rolcreatedb"] is False
        and shape["rolcreaterole"] is False
        and shape["rolreplication"] is False
        and shape["rolbypassrls"] is False,
        f"{login}: login attributes do not match the frozen shape",
    )
    _require(int(shape["membership_count"]) == 1, f"{login}: login must have exactly one direct membership")
    _require(shape["install_allowed"] is (group != "v29_readonly"), f"{login}: role_allowed admission shape mismatch")

    connection = cluster.connect(login=login)
    try:
        rows = _read_dicts(
            connection,
            """
            SELECT session_user, pg_has_role(session_user, %s, 'USAGE') AS has_group,
                   has_schema_privilege(session_user, 'v29_cordis', 'USAGE') AS has_schema_usage,
                   has_function_privilege(session_user, 'v29_cordis.advance(uuid,bytea)', 'EXECUTE') AS has_advance
            """,
            (group,),
        )
    except Exception:
        connection.close()
        raise
    shape = rows[0]
    _require(shape["session_user"] == login, f"{login}: session_user mismatch")
    _require(shape["has_group"] is True, f"{login}: missing inherited group usage")
    _require(shape["has_schema_usage"] is True, f"{login}: missing v29_cordis schema usage")
    if group == "v29_loader_admin":
        _require(shape["has_advance"] is True, f"{login}: loader login cannot execute advance")
    return LoginHandle(login=login, group=group, principal=principal_id(login), connection=connection)


@contextlib.contextmanager
def scratch_chain(label: str):
    import v29.migrations as migrations

    cluster = migrations.ScratchCluster.create(str(uuid.uuid4()), f"b5-{label}")
    bootstrap = None
    login_connection = None
    try:
        bootstrap = cluster.connect()
        version, version_num = migrations._check_server_version(bootstrap)
        bootstrap.rollback()
        registry = migrations._load_step_registry(profile="g2")
        applied = migrations._apply_registered_steps(bootstrap, registry)
        bootstrap.rollback()
        _require(tuple(applied) == migrations.G2_REQUIRED_VERSIONS, f"unexpected G2 applied chain {applied}")
        handle = open_login(cluster, "v29_loader_admin")
        login_connection = handle.connection
        chain = ScratchChain(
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
        yield chain
    finally:
        if login_connection is not None:
            login_connection.close()
        if bootstrap is not None:
            bootstrap.close()
        cluster.destroy()
        _require(
            migrations._cleanup_proof_ok(cluster.cleanup_proof),
            f"scratch cleanup proof is incomplete: {cluster.cleanup_proof}",
        )


def install_root(
    connection: Any,
    *,
    payload: dict[str, Any] | None = None,
    request_key: str = ROOT_REQUEST_KEY,
    commit: bool = True,
    label: str = "install root",
) -> CommandResult:
    return _advance_command(
        connection,
        "command_install",
        copy.deepcopy(payload if payload is not None else ROOT_INSTALL_PAYLOAD),
        request_key,
        commit=commit,
        label=label,
    )


def reconcile(
    connection: Any,
    fiber_id: uuid.UUID | str,
    action: str,
    expected_control_seq: int,
    *,
    request_key: str | None = None,
    commit: bool = True,
    label: str = "reconcile",
) -> CommandResult:
    if action not in {"on", "off", "retry", "ensure"}:
        raise ValueError("fixture reconcile accepts only ordinary on/off/retry/ensure actions")
    if request_key is None:
        request_key = f"b5/reconcile/{uuid.uuid4().hex}"
    payload = {
        "fiber_id": str(fiber_id),
        "action": action,
        "expected_control_seq": expected_control_seq,
    }
    return _advance_command(
        connection,
        "command_reconcile",
        payload,
        request_key,
        commit=commit,
        label=label,
    )


def dispose(
    connection: Any,
    install_id: uuid.UUID | str,
    *,
    request_key: str | None = None,
    commit: bool = True,
    label: str = "dispose",
) -> CommandResult:
    if request_key is None:
        request_key = f"b5/dispose/{uuid.uuid4().hex}"
    return _advance_command(
        connection,
        "command_dispose",
        {"install_id": str(install_id)},
        request_key,
        commit=commit,
        label=label,
    )


def _effect_row(observer: Any, effect_id: uuid.UUID | str) -> dict[str, Any]:
    rows = _read_dicts(
        observer,
        "SELECT * FROM v29_cordis.effects WHERE effect_id = %s::uuid",
        (str(effect_id),),
    )
    _require(len(rows) == 1, f"effect {effect_id}: expected exactly one row")
    return rows[0]


def _fiber_row(observer: Any, fiber_id: uuid.UUID | str) -> dict[str, Any]:
    rows = _read_dicts(observer, "SELECT * FROM v29_cordis.fibers WHERE fiber_id = %s::uuid", (str(fiber_id),))
    _require(len(rows) == 1, f"fiber {fiber_id}: expected exactly one row")
    return rows[0]


def _fiber_control_seq(observer: Any, fiber_id: uuid.UUID | str) -> int:
    return int(_fiber_row(observer, fiber_id)["control_seq"])


def active_owner(observer: Any, fiber_id: uuid.UUID | str) -> OwnerRef:
    rows = _read_dicts(
        observer,
        """
        SELECT f.fiber_id::text AS fiber_id, f.current_episode_id::text AS episode_id,
               f.scope_id::text AS scope_id, f.want_on, e.state
        FROM v29_cordis.fibers f
        JOIN v29_cordis.episodes e ON e.episode_id = f.current_episode_id
        WHERE f.fiber_id = %s::uuid
        """,
        (str(fiber_id),),
    )
    _require(len(rows) == 1, f"fiber {fiber_id}: no active owner episode")
    row = rows[0]
    _require(row["want_on"] is True and row["state"] == "active", f"fiber {fiber_id}: owner episode is not active")
    return OwnerRef(fiber_id=row["fiber_id"], episode_id=row["episode_id"], scope_id=row["scope_id"])


def _continuation_row(observer: Any, parent_effect_id: uuid.UUID | str, ordinal: int) -> dict[str, Any] | None:
    rows = _read_dicts(
        observer,
        """
        SELECT effect_id::text AS effect_id, parent_effect_id::text AS parent_effect_id,
               ordinal, kind, input, status, request_actor, attempt, fence, outcome,
               settled_at, claim_owner, lease_until
        FROM v29_cordis.effects
        WHERE parent_effect_id = %s::uuid AND ordinal = %s
        ORDER BY effect_id
        """,
        (str(parent_effect_id), ordinal),
    )
    _require(len(rows) <= 1, f"parent {parent_effect_id}: duplicate continuation rows at ordinal {ordinal}")
    return rows[0] if rows else None


def advance_child(
    parent_result: CommandResult,
    connection: Any,
    observer: Any,
    *,
    ordinal: int = 0,
    expected_kind: str = "command_reconcile",
) -> Continuation:
    if not isinstance(ordinal, int) or ordinal < 0 or ordinal > 15:
        raise ValueError("ordinal must be an integer in [0, 15]")
    parent_effect_id = str(parent_result.effect_id)
    emitted = parent_result.response.get("emitted")
    _require(isinstance(emitted, list), f"parent {parent_effect_id}: response has no emitted effect list")
    row = _continuation_row(observer, parent_effect_id, ordinal)
    _require(row is not None, f"parent {parent_effect_id}: no continuation row at ordinal {ordinal}")
    _require(row["parent_effect_id"] == parent_effect_id, f"parent {parent_effect_id}: continuation parent mismatch")
    _require(row["effect_id"] in emitted, f"parent {parent_effect_id}: continuation is not in emitted ids")
    _require(row["kind"] == expected_kind, f"parent {parent_effect_id}: unexpected continuation kind {row['kind']}")
    _require(
        row["status"] == "ready"
        and row["attempt"] == 0
        and row["fence"] == 0
        and row["outcome"] is None
        and row["settled_at"] is None
        and row["claim_owner"] is None
        and row["lease_until"] is None,
        f"parent {parent_effect_id}: continuation is not an untouched ready effect",
    )
    payload = copy.deepcopy(row["input"])
    _require(
        isinstance(payload, dict)
        and sorted(payload) == ["action", "expected_control_seq", "fiber_id"]
        and payload["action"] == "advance"
        and isinstance(payload["fiber_id"], str)
        and isinstance(payload["expected_control_seq"], int),
        f"parent {parent_effect_id}: continuation payload shape is invalid",
    )
    key = successor_request_key(parent_effect_id, ordinal)
    actor = _session_user(connection)
    _require(row["request_actor"] == actor, f"parent {parent_effect_id}: continuation actor changed")
    expected_effect = effect_id_for(principal_id(actor), row["kind"], key)
    _require(
        row["effect_id"] == str(expected_effect),
        f"parent {parent_effect_id}: continuation effect id does not satisfy the reserved pairing",
    )
    envelope = command(row["kind"], payload, key)
    return Continuation(
        parent_effect_id=parent_effect_id,
        ordinal=ordinal,
        effect_id=row["effect_id"],
        kind=row["kind"],
        request_key=key,
        payload=payload,
        envelope=envelope,
    )


def apply_child(
    connection: Any,
    continuation: Continuation,
    *,
    commit: bool = True,
    label: str = "apply continuation",
) -> CommandResult:
    raw, response, request_bytes = advance(
        connection,
        continuation.effect_id,
        continuation.envelope,
        commit=commit,
        label=label,
    )
    return CommandResult(
        kind=continuation.kind,
        payload=copy.deepcopy(continuation.payload),
        request_key=continuation.request_key,
        effect_id=uuid.UUID(continuation.effect_id),
        envelope=copy.deepcopy(continuation.envelope),
        raw_response=raw,
        response=response,
        request_bytes=request_bytes,
    )


def _require_committed(result: CommandResult, label: str) -> None:
    _require(
        result.response.get("v") == 1
        and result.response.get("disposition") == "committed"
        and result.response.get("effect_id") == str(result.effect_id)
        and isinstance(result.response.get("emitted"), list)
        and result.response.get("claim") is None,
        f"{label}: command was not committed: {result.response}",
    )


def _check_child_applied(observer: Any, continuation: Continuation, result: CommandResult, label: str) -> None:
    row = _effect_row(observer, continuation.effect_id)
    _require(row["status"] == "succeeded", f"{label}: continuation effect is not succeeded")
    control = int(continuation.payload["expected_control_seq"])
    actual = _fiber_control_seq(observer, continuation.payload["fiber_id"])
    _require(actual == control, f"{label}: fiber control generation moved from {control} to {actual}")
    _require(row["effect_id"] == str(result.effect_id), f"{label}: applied effect id mismatch")


def activate(
    connection: Any,
    observer: Any,
    fiber_id: uuid.UUID | str,
    *,
    expected_control_seq: int | None = None,
    max_steps: int = 96,
    label: str = "activate",
) -> ActivationResult:
    control = _fiber_control_seq(observer, fiber_id) if expected_control_seq is None else expected_control_seq
    first = reconcile(connection, fiber_id, "on", control, label=f"{label} on")
    _require_committed(first, f"{label} on")
    steps: list[CommandResult] = [first]
    parent = first
    while _continuation_row(observer, parent.effect_id, 0) is not None:
        if len(steps) > max_steps:
            raise AssertionError(f"{label}: activation chain exceeded {max_steps} continuation steps")
        continuation = advance_child(parent, connection, observer)
        child = apply_child(connection, continuation, label=f"{label} ordinal {continuation.ordinal}")
        _require_committed(child, f"{label} continuation")
        _check_child_applied(observer, continuation, child, label)
        steps.append(child)
        parent = child
    return ActivationResult(owner=active_owner(observer, fiber_id), steps=tuple(steps))


def enter_closing(
    connection: Any,
    observer: Any,
    fiber_id: uuid.UUID | str,
    *,
    control_seq: int | None = None,
    label: str = "enter closing",
) -> int:
    control = _fiber_control_seq(observer, fiber_id) if control_seq is None else control_seq
    off = reconcile(connection, fiber_id, "off", control, label=f"{label} off")
    _require_committed(off, f"{label} off")
    _require(len(off.response["emitted"]) >= 1, f"{label}: off did not allocate a closing continuation")
    continuation = advance_child(off, connection, observer)
    applied = apply_child(connection, continuation, label=f"{label} advance")
    _require_committed(applied, f"{label} advance")
    _check_child_applied(observer, continuation, applied, label)
    fiber = _fiber_row(observer, fiber_id)
    _require(fiber["want_on"] is False, f"{label}: fiber still wants on")
    episode_rows = _read_dicts(
        observer,
        "SELECT state FROM v29_cordis.episodes WHERE episode_id = %s::uuid",
        (str(fiber["current_episode_id"]),),
    )
    _require(len(episode_rows) == 1 and episode_rows[0]["state"] == "closing", f"{label}: episode did not enter closing")
    return int(fiber["control_seq"])


def p6_slot(
    connection: Any,
    observer: Any,
    fiber_id: uuid.UUID | str,
    control_seq: int,
    *,
    label: str = "P6 slot",
) -> P6Slot:
    off = reconcile(connection, fiber_id, "off", control_seq, label=f"{label} off")
    _require_committed(off, f"{label} off")
    _require(len(off.response["emitted"]) >= 1, f"{label}: fresh off did not allocate a P6 continuation")
    current_control = _fiber_control_seq(observer, fiber_id)
    continuation = advance_child(off, connection, observer)
    _require(
        int(continuation.payload["expected_control_seq"]) == current_control,
        f"{label}: P6 continuation is not in the current control generation",
    )
    _require(continuation.effect_id == off.response["emitted"][0], f"{label}: continuation is not the first emitted P6 effect")
    return P6Slot(off=off, continuation=continuation, control_seq=current_control)


def drain(
    connection: Any,
    observer: Any,
    fiber_id: uuid.UUID | str,
    control_seq: int,
    *,
    limit: int = 8,
    label: str = "drain",
) -> DrainResult:
    slot = p6_slot(connection, observer, fiber_id, control_seq, label=f"{label} slot")
    steps: list[CommandResult] = []
    current = apply_child(connection, slot.continuation, label=f"{label} P6")
    _require_committed(current, f"{label} P6")
    _check_child_applied(observer, slot.continuation, current, label)
    steps.append(current)
    for _ in range(limit):
        if _continuation_row(observer, current.effect_id, 0) is None:
            return DrainResult(slot=slot, steps=tuple(steps))
        continuation = advance_child(current, connection, observer)
        current = apply_child(connection, continuation, label=f"{label} continuation")
        _require_committed(current, f"{label} continuation")
        _check_child_applied(observer, continuation, current, label)
        steps.append(current)
    raise AssertionError(f"{label}: drain did not finish within limit {limit}")


def _provided_entries(provides: list[Any] | tuple[Any, ...]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    contracts: dict[str, Any] = {}
    for item in provides:
        if isinstance(item, str):
            entry = {"key": item, "descriptor": {"capability": "cap"}, "contract_version": "1"}
        elif isinstance(item, dict):
            entry = copy.deepcopy(item)
        else:
            raise TypeError("provides entries must be strings or objects")
        entries.append(entry)
        capability = entry.get("descriptor", {}).get("capability") if isinstance(entry.get("descriptor"), dict) else None
        if isinstance(capability, str) and capability:
            contract = {
                "contract_version": str(entry.get("contract_version", "1")),
                "handler_digest": "a" * 64,
                "replay": {"repeat": True,
                           "concurrent": __import__("os").environ.get("V29_REPLAY_CONCURRENT") == "1"},
            }
            previous = contracts.setdefault(capability, contract)
            _require(previous == contract, f"conflicting contracts for capability {capability}")
    return entries, contracts


def install_owned(
    connection: Any,
    observer: Any,
    owner: OwnerRef | dict[str, Any] | uuid.UUID | str,
    provides: list[Any] | tuple[Any, ...] = (),
    requires: list[Any] | tuple[Any, ...] = (),
    *,
    listeners: list[Any] | tuple[Any, ...] = (),
    check: dict[str, Any] | None = None,
    scope_id: uuid.UUID | str | None = None,
    identity: str | None = None,
    artifact_digest: str = "a" * 64,
    request_key: str | None = None,
    commit: bool = True,
    label: str = "install owned",
) -> CommandResult:
    if isinstance(owner, OwnerRef):
        owner_ref = owner
    elif isinstance(owner, dict):
        owner_ref = OwnerRef(fiber_id=str(owner["fiber_id"]), episode_id=str(owner["episode_id"]), scope_id=str(owner["scope_id"]))
    else:
        owner_ref = active_owner(observer, owner)
    provided, contracts = _provided_entries(tuple(provides))
    for listener in listeners:
        if not isinstance(listener, dict):
            raise TypeError("listener entries must be objects")
        execution = listener.get("exec")
        if isinstance(execution, dict) and execution.get("type") == "host":
            contract_version = listener.get("contract_version")
            if not isinstance(contract_version, str) or not contract_version:
                raise ValueError("host listeners require a non-empty string contract_version")
            contract = {
                "contract_version": contract_version,
                "handler_digest": "a" * 64,
                "replay": {"repeat": True, "concurrent": False},
            }
            previous = contracts.setdefault("listener_call", contract)
            _require(previous == contract, "conflicting contracts for capability listener_call")
    normalized_requires: list[str] = []
    for item in requires:
        if not isinstance(item, str) or not item or len(item) > 256:
            raise ValueError("requires entries must be non-empty strings of at most 256 characters")
        normalized_requires.append(item)
    manifest: dict[str, Any] = {
        "requires": normalized_requires,
        "provides": provided,
        "priority": 0,
        "check": copy.deepcopy(check if check is not None else {}),
    }
    if listeners:
        manifest["listeners"] = copy.deepcopy(list(listeners))
    install_id = uuid.uuid4()
    fiber_id = uuid.uuid4()
    payload = {
        "install_id": str(install_id),
        "fiber_id": str(fiber_id),
        "scope": {"mode": "existing", "id": str(scope_id if scope_id is not None else owner_ref.scope_id)},
        "owner": {"fiber_id": owner_ref.fiber_id, "episode_id": owner_ref.episode_id},
        "identity": identity or f"b5-owned-{uuid.uuid4().hex[:12]}",
        "version": "1",
        "manifest": manifest,
        "artifact_digest": artifact_digest,
        "artifact_kind": "process_invoke",
        "contracts": contracts,
        "policy_ref": None,
        "overlay": {},
    }
    if request_key is None:
        request_key = f"b5/install/owned/{uuid.uuid4().hex}"
    return _advance_command(
        connection,
        "command_install",
        payload,
        request_key,
        commit=commit,
        label=label,
    )


def snapshot(connection: Any) -> dict[str, list[dict[str, Any]]]:
    import v29.migrations as migrations

    manifest = migrations._load_g2_guarded_ddl_manifest()
    fixed_roles = list(FIXED_ROLES)
    function_names = [entry["name"] for entry in manifest["functions"]]
    acl_queries: dict[str, tuple[str, tuple[Any, ...]]] = {
        "role_attributes": (
            """
            SELECT rolname, rolcanlogin, rolinherit, rolsuper, rolcreatedb, rolcreaterole,
                   rolreplication, rolbypassrls, rolconnlimit, rolvaliduntil, rolconfig
            FROM pg_roles
            WHERE rolname::text = ANY(%s::text[]) OR rolname ~ %s
            ORDER BY rolname
            """,
            (fixed_roles, LOGIN_PATTERN),
        ),
        "role_memberships": (
            """
            SELECT member.rolname::text AS member, group_role.rolname::text AS group_role,
                   grantor.rolname::text AS grantor, m.admin_option
            FROM pg_auth_members m
            JOIN pg_roles member ON member.oid = m.member
            JOIN pg_roles group_role ON group_role.oid = m.roleid
            JOIN pg_roles grantor ON grantor.oid = m.grantor
            WHERE member.rolname::text = ANY(%s::text[]) OR member.rolname ~ %s
               OR group_role.rolname::text = ANY(%s::text[])
            ORDER BY member.rolname, group_role.rolname
            """,
            (fixed_roles, LOGIN_PATTERN, fixed_roles),
        ),
        "schema_privileges": (
            """
            WITH important_roles AS (
              SELECT rolname::text AS rolname FROM pg_roles
              WHERE rolname::text = ANY(%s::text[]) OR rolname ~ %s
            ), target_schemas AS (
              SELECT n.oid, n.nspname::text AS nspname, owner.rolname::text AS owner_name,
                     n.nspacl::text AS acl
              FROM pg_namespace n JOIN pg_roles owner ON owner.oid = n.nspowner
              WHERE n.nspname = 'v29_cordis'
            ), privileges AS (
              SELECT t.oid, ir.rolname, jsonb_build_object(
                'usage', has_schema_privilege(ir.rolname, t.nspname, 'USAGE'),
                'create', has_schema_privilege(ir.rolname, t.nspname, 'CREATE')
              ) AS privileges
              FROM target_schemas t CROSS JOIN important_roles ir
            )
            SELECT t.nspname, t.owner_name, t.acl,
                   jsonb_object_agg(p.rolname, p.privileges) AS effective_privileges
            FROM target_schemas t JOIN privileges p ON p.oid = t.oid
            GROUP BY t.nspname, t.owner_name, t.acl
            ORDER BY t.nspname
            """,
            (fixed_roles, LOGIN_PATTERN),
        ),
        "table_privileges": (
            """
            WITH important_roles AS (
              SELECT rolname::text AS rolname FROM pg_roles
              WHERE rolname::text = ANY(%s::text[]) OR rolname ~ %s
            ), target_tables AS (
              SELECT c.oid, n.nspname::text AS nspname, c.relname::text AS relname,
                     owner.rolname::text AS owner_name, c.relacl::text AS acl
              FROM pg_class c
              JOIN pg_namespace n ON n.oid = c.relnamespace
              JOIN pg_roles owner ON owner.oid = c.relowner
              WHERE n.nspname = 'v29_cordis' AND c.relkind = 'r'
            ), privileges AS (
              SELECT t.oid, ir.rolname, jsonb_build_object(
                'select', has_table_privilege(ir.rolname, t.oid::regclass, 'SELECT'),
                'insert', has_table_privilege(ir.rolname, t.oid::regclass, 'INSERT'),
                'update', has_table_privilege(ir.rolname, t.oid::regclass, 'UPDATE'),
                'delete', has_table_privilege(ir.rolname, t.oid::regclass, 'DELETE')
              ) AS privileges
              FROM target_tables t CROSS JOIN important_roles ir
            )
            SELECT t.nspname, t.relname, t.owner_name, t.acl,
                   jsonb_object_agg(p.rolname, p.privileges) AS effective_privileges
            FROM target_tables t JOIN privileges p ON p.oid = t.oid
            GROUP BY t.nspname, t.relname, t.owner_name, t.acl
            ORDER BY t.nspname, t.relname
            """,
            (fixed_roles, LOGIN_PATTERN),
        ),
        "step7_function_execute": (
            """
            WITH important_roles AS (
              SELECT rolname::text AS rolname FROM pg_roles
              WHERE rolname::text = ANY(%s::text[]) OR rolname ~ %s
            ), expected AS (
              SELECT unnest(%s::text[]) AS qualified_name
            ), target_functions AS (
              SELECT p.oid, n.nspname::text AS nspname, p.proname::text AS proname,
                     owner.rolname::text AS owner_name, p.oid::regprocedure::text AS signature,
                     p.prosecdef, p.proconfig, p.proacl::text AS acl
              FROM pg_proc p
              JOIN pg_namespace n ON n.oid = p.pronamespace
              JOIN pg_roles owner ON owner.oid = p.proowner
              JOIN expected e ON e.qualified_name = n.nspname::text || '.' || p.proname::text
            ), privileges AS (
              SELECT t.oid, ir.rolname,
                     has_function_privilege(ir.rolname, t.oid::regprocedure, 'EXECUTE') AS execute_allowed
              FROM target_functions t CROSS JOIN important_roles ir
            ), execute_maps AS (
              SELECT oid, jsonb_object_agg(rolname, execute_allowed) AS execute_effective
              FROM privileges GROUP BY oid
            )
            SELECT t.nspname, t.proname, t.signature, t.owner_name, t.prosecdef, t.proconfig,
                   t.acl, em.execute_effective
            FROM target_functions t JOIN execute_maps em ON em.oid = t.oid
            ORDER BY t.nspname, t.proname, t.signature
            """,
            (fixed_roles, LOGIN_PATTERN, function_names),
        ),
    }
    connection.rollback()
    try:
        with connection.cursor() as cursor:
            data = {name: _fetch_dicts(cursor, query) for name, query in SNAPSHOT_QUERIES.items()}
            for name, (query, params) in acl_queries.items():
                data[name] = _fetch_dicts(cursor, query, params)
            return data
    finally:
        connection.rollback()


def snapshot_diff(before: dict[str, Any], after: dict[str, Any]) -> dict[str, dict[str, int]]:
    diff: dict[str, dict[str, int]] = {}
    for name in sorted(set(before) | set(after)):
        if before.get(name) != after.get(name):
            diff[name] = {
                "before_rows": len(before.get(name, [])),
                "after_rows": len(after.get(name, [])),
            }
    return diff


def assert_zero_write(observer: Any, operation: Callable[[], Any], *, label: str = "zero-write") -> Any:
    before = snapshot(observer)
    result = operation()
    after = snapshot(observer)
    diff = snapshot_diff(before, after)
    _require(not diff, f"{label}: persisted state changed in {sorted(diff)}")
    return result


def _expected_committed_response(effect_id: uuid.UUID | str) -> dict[str, Any]:
    return {
        "v": 1,
        "disposition": "committed",
        "effect_id": str(effect_id),
        "emitted": [],
        "revision": 0,
        "claim": None,
    }


def _check_static_fixture() -> None:
    check(set(ROOT_INSTALL_PAYLOAD) == ROOT_INSTALL_KEYS and len(ROOT_INSTALL_PAYLOAD) == 12, "static root payload keys")
    check(len(canonical_json_bytes(ROOT_INSTALL_PAYLOAD)) == 478, "static root canonical length")
    check(canonical_digest(ROOT_INSTALL_PAYLOAD) == ROOT_PAYLOAD_DIGEST, "static root payload digest")
    projection = artifact_projection(ROOT_INSTALL_PAYLOAD)
    check(projection["manifest_digest"] == ROOT_INSTALL_MANIFEST_SHA256, "static root manifest digest")
    check(projection["contracts_digest"] == ROOT_INSTALL_CONTRACTS_SHA256, "static root contracts digest")
    check(projection["logical_artifact_id"] == ROOT_INSTALL_LOGICAL_ARTIFACT_ID, "static root logical artifact id")
    envelope = command("command_install", ROOT_INSTALL_PAYLOAD, ROOT_REQUEST_KEY)
    check(envelope["v"] == 1 and envelope["class"] == "command" and envelope["claim"] is None, "static command header")
    body = envelope["body"]
    check(body["op"] == "admit_and_apply" and body["kind"] == "command_install", "static command operation")
    canonical = canonical_json_bytes(ROOT_INSTALL_PAYLOAD)
    check(body["canonical_bytes"] == base64.b64encode(canonical).decode("ascii"), "static canonical payload bytes")
    check(parse_canonical_json(canonical_json_bytes(envelope)) == envelope, "static command canonical roundtrip")
    lease = claim(1000)
    check(lease == {"v": 1, "class": "claim", "claim": None, "body": {"lease_ms": 1000}}, "static claim envelope")
    token = {"owner": "v29c_" + "0" * 20, "attempt": 1, "fence": 2}
    body_success = {"outcome": {"status": "succeeded"}}
    settled = success(body_success, token)
    check(settled["class"] == "success" and settled["claim"] == token and settled["body"] == body_success, "static success envelope")
    parent = uuid.UUID("11111111-1111-4111-8111-111111111111")
    check(successor_request_key(parent, 0) == f"cordis/reconcile/{parent}/0", "static continuation request key")
    principal = principal_id("v29c_" + "0" * 20)
    check(effect_id_for(principal, "command_install", ROOT_REQUEST_KEY) == uuid.UUID(
        hashlib.sha256(f"{principal}:command_install:{ROOT_REQUEST_KEY}".encode("utf-8")).hexdigest()[:32]
    ), "static effect id formula")


def artifact_projection(payload: dict[str, Any]) -> dict[str, str]:
    manifest_digest = canonical_digest(payload["manifest"])
    contracts_digest = canonical_digest(payload["contracts"])
    identity_object = {
        "artifact_kind": payload["artifact_kind"],
        "artifact_digest": payload["artifact_digest"],
        "manifest_digest": manifest_digest,
        "contracts_digest": contracts_digest,
    }
    logical_artifact_id = hashlib.sha256(
        b"v29.artifact.v1\x00" + canonical_json_bytes(identity_object)
    ).hexdigest()
    return {
        "manifest_digest": manifest_digest,
        "contracts_digest": contracts_digest,
        "logical_artifact_id": logical_artifact_id,
    }


def _check_root_projection(snapshot_rows: dict[str, list[dict[str, Any]]], result: CommandResult, login: str) -> None:
    envelope = result.envelope
    response = result.response
    payload = ROOT_INSTALL_PAYLOAD
    projection = artifact_projection(payload)
    expected_response = _expected_committed_response(result.effect_id)
    principal = principal_id(login)

    scopes = snapshot_rows["scopes"]
    check(len(scopes) == 1, "root scopes count")
    scope = scopes[0]
    check(scope["scope_id"] == payload["scope"]["id"], "root scope id")
    check(scope["parent_scope_id"] is None, "root scope parent")
    check(scope["realm_overrides"] == {} and scope["intercept"] == {}, "root scope maps")
    check(scope["closed_at"] is None and isinstance(scope["created_at"], str), "root scope lifecycle")

    installs = snapshot_rows["installs"]
    check(len(installs) == 1, "root installs count")
    install = installs[0]
    check(install["install_id"] == payload["install_id"] and install["scope_id"] == payload["scope"]["id"], "root install ids")
    check(install["owner_fiber_id"] is None and install["owner_episode_id"] is None, "root install owner")
    check(install["identity"] == payload["identity"] and install["version"] == payload["version"], "root install identity/version")
    check(install["manifest"] == payload["manifest"] and install["manifest_digest"] == projection["manifest_digest"], "root install manifest")
    check(install["contracts"] == payload["contracts"] and install["contracts_digest"] == projection["contracts_digest"], "root install contracts")
    check(install["logical_artifact_id"] == projection["logical_artifact_id"], "root install logical artifact id")
    check(install["artifact_kind"] == payload["artifact_kind"] and install["artifact_bytes_digest"] == payload["artifact_digest"], "root install artifact")
    check(install["build_id"] is None and install["approval_id"] is None and install["attestation_id"] is None, "root install deferred governance")
    check(install["state"] == "installed" and install["disposed_at"] is None, "root install state")
    check(isinstance(install["created_at"], str) and isinstance(install["updated_at"], str), "root install timestamps")
    check(install["policy_ref"] is None and install["overlay"] == {}, "root install neutral policy/overlay")

    fibers = snapshot_rows["fibers"]
    check(len(fibers) == 1, "root fibers count")
    fiber = fibers[0]
    check(fiber["fiber_id"] == payload["fiber_id"] and fiber["install_id"] == payload["install_id"] and fiber["scope_id"] == payload["scope"]["id"], "root fiber ids")
    check(fiber["owner_fiber_id"] is None and fiber["owner_episode_id"] is None, "root fiber owner")
    check(fiber["want_on"] is False and fiber["control_seq"] == 0 and fiber["current_episode_id"] is None, "root fiber initial control")
    check(fiber["retire_started_at"] is None and fiber["dispose_requested_at"] is None and fiber["disposed_at"] is None and fiber["failure"] is None, "root fiber tombstones")
    check(isinstance(fiber["created_at"], str) and isinstance(fiber["updated_at"], str), "root fiber timestamps")

    effects = snapshot_rows["effects"]
    check(len(effects) == 1, "root effects count")
    effect = effects[0]
    check(effect["effect_id"] == str(result.effect_id), "root effect id")
    check(effect["parent_effect_id"] is None and effect["ordinal"] is None, "root effect parent/ordinal")
    check(effect["fiber_id"] == payload["fiber_id"] and effect["episode_id"] is None and effect["run_id"] is None, "root effect binding")
    check(effect["kind"] == "command_install" and effect["status"] == "succeeded", "root effect kind/status")
    check(effect["input"] == payload and effect["input_digest"] == canonical_digest(payload), "root effect input")
    check(effect["request_actor"] == login, "root effect actor")
    check(effect["claim_owner"] is None and effect["lease_until"] is None, "root effect lease")
    check(effect["attempt"] == 0 and effect["fence"] == 0, "root effect attempt/fence")
    check(effect["outcome"] == envelope and effect["outcome_digest"] == canonical_digest(envelope), "root effect outcome")
    check(isinstance(effect["created_at"], str) and isinstance(effect["settled_at"], str), "root effect timestamps")

    events = snapshot_rows["events"]
    check(len(events) == 1, "root events count")
    expected_event_payload = {
        "scope_id": payload["scope"]["id"],
        "scope_created": True,
        "fiber_id": payload["fiber_id"],
        "owner_fiber_id": None,
        "owner_episode_id": None,
        "child_contribution_id": None,
    }
    event = events[0]
    check(isinstance(uuid.UUID(event["event_id"]), uuid.UUID), "root event id shape")
    check(event["effect_id"] == str(result.effect_id), "root event effect")
    check(event["entity_type"] == "install" and event["entity_id"] == payload["install_id"], "root event entity")
    check(event["event_kind"] == "install_created", "root event kind")
    check(event["payload"] == expected_event_payload and event["payload_digest"] == canonical_digest(expected_event_payload), "root event payload")
    check(event["entity_seq"] == 1 and event["global_seq"] == 1, "root event sequencing")
    check(isinstance(event["created_at"], str), "root event timestamp")

    allocator = snapshot_rows["event_allocator"]
    check(allocator == [{"row_xmin": allocator[0]["row_xmin"], "singleton": True, "next_global_seq": 2}], "root event allocator")

    requests = snapshot_rows["requests"]
    check(len(requests) == 1, "root requests count")
    request = requests[0]
    check(request["principal"] == str(principal), "root request principal")
    check(request["request_key"] == ROOT_REQUEST_KEY and request["verb"] == "command_install", "root request key/verb")
    check(request["request_canonical_bytes"] == canonical_json_bytes(payload).hex(), "root request canonical payload bytes")
    check(request["request_digest"] == canonical_digest(payload), "root request digest")
    check(request["effect_id"] == str(result.effect_id) and request["response_envelope"] == expected_response, "root request response")
    check(request["request_state"] == "committed", "root request state")
    check(request["reconcile_attempts"] == 0 and request["last_reconcile_at"] is None and request["resolved_at"] is None, "root request reconcile fields")
    check(isinstance(request["created_at"], str), "root request timestamp")

    check(snapshot_rows["episodes"] == [], "root episodes empty")
    check(snapshot_rows["contributions"] == [], "root contributions empty")
    check(snapshot_rows["pins"] == [], "root pins empty")
    check(snapshot_rows["runs"] == [], "root runs empty")
    check(snapshot_rows["debts"] == [], "root debts empty")
    check(snapshot_rows["debt_resolutions"] == [], "root debt resolutions empty")
    check(snapshot_rows["successor_readiness"] == [], "root successor readiness empty")
    check(snapshot_rows["session_bindings"] == [], "root session bindings empty")
    check(snapshot_rows["compensation_policies"] == [], "root compensation policies empty")
    check(snapshot_rows["operator_approvals"] == [], "root operator approvals empty")
    check(snapshot_rows["operator_reconcile_windows"] == [], "root operator windows empty")

    check(len(snapshot_rows["role_attributes"]) == len(FIXED_ROLES) + 1, "snapshot role attributes")
    memberships = [row for row in snapshot_rows["role_memberships"] if row["member"] == login]
    check(len(memberships) == 1 and memberships[0]["group_role"] == "v29_loader_admin", "snapshot login membership")
    check(len(snapshot_rows["schema_privileges"]) == 1, "snapshot schema privileges")
    table_names = {row["relname"] for row in snapshot_rows["table_privileges"]}
    check(set(SNAPSHOT_TABLES) == table_names, "snapshot table privileges cover every business table")
    check(len(snapshot_rows["step7_function_execute"]) == 174, "snapshot step-7 functions")
    check(response == expected_response, "root response exact")
    check(result.raw_response == canonical_json_bytes(expected_response), "root raw response exact")

def _smoke_live() -> None:
    with scratch_chain("root") as chain:
        check(chain.postgresql_version_num == 180004, "live PostgreSQL version")
        check(chain.applied == (1, 2, 3, 4, 5, 7), "live G2 chain")
        check(chain.principal == principal_id(chain.login), "live principal derivation")
        initial = snapshot(chain.bootstrap)

        rolled_back = install_root(chain.login_connection, commit=False, label="smoke rollback root")
        expected = _expected_committed_response(rolled_back.effect_id)
        check(rolled_back.response == expected, "rollback root committed response shape")
        chain.login_connection.rollback()
        check(snapshot(chain.bootstrap) == initial, "uncommitted root leaves no committed writes")

        result = install_root(chain.login_connection, commit=True, label="smoke root")
        check(result.response == expected, "committed root response")
        after = snapshot(chain.bootstrap)
        _check_root_projection(after, result, chain.login)

        def replay() -> dict[str, Any]:
            raw, replay_response, _ = advance(
                chain.login_connection,
                result.effect_id,
                result.envelope,
                commit=True,
                label="smoke replay",
            )
            replay_expected = dict(expected)
            replay_expected["disposition"] = "replay"
            check(replay_response == replay_expected, "replay response exact")
            check(raw == canonical_json_bytes(replay_expected), "replay response canonical")
            return replay_response

        replayed = assert_zero_write(chain.bootstrap, replay, label="root replay")
        check(replayed["disposition"] == "replay", "replay returned")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--smoke", choices=("root",), required=True)
    args = parser.parse_args(argv)

    global CASES
    CASES = 0
    try:
        _check_static_fixture()
        if args.smoke == "root":
            import v29.migrations as migrations

            try:
                _smoke_live()
            except migrations.PostgreSQLUnavailable as exc:
                print("[not_run] v29 g2 b5 fixture root; reason=postgresql_unavailable; vectors_pass=0")
                return 2
    except (AssertionError, ValueError, TypeError) as exc:
        print(f"[failed] cordis_b5_fixture cases={CASES}; error={exc}")
        return 1
    print(f"[passed] v29 g2 b5 fixture root; cases={CASES}; vectors_pass=0")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
