"""Production SQL implementation of the V29 Cordis Command port.

This adapter maps the public closed wire ``{v:1,kind,request_key,payload}``
onto exactly one call to the frozen ``v29_cordis.advance(uuid,bytea)`` ABI.  It
performs lexical boundary validation locally, but leaves install/reconcile/
dispose domain authority inside the frozen SQL.
"""
from __future__ import annotations

import base64
import hashlib
import re
import uuid
from typing import Any

from v29.contracts.envelope import SAFE_INTEGER_MAX, canonical_json_bytes
from v29.cordis.sql_port_boundary import (
    MAX_WIRE_BYTES,
    PortError,
    SqlByteaTransactionRunner,
    parse_wire_bytes,
    principal_id_for_login,
    reject_sql_canonical_divergence,
    require_exact_keys,
    require_int_range,
    require_sql_body_limits,
    require_uuid_text,
    verify_command_writer,
)

COMMAND_EXECUTE_SQL = "SELECT v29_cordis.advance(%s::uuid, %s::bytea)"
COMMAND_OPERATION = "command.execute"

COMMAND_KINDS = frozenset({"command_install", "command_reconcile", "command_dispose"})
COMMAND_DISPOSITIONS = frozenset({"committed", "replay", "deferred"})
COMMAND_ERROR_CODES = frozenset(
    {
        "invalid_args",
        "unauthorized",
        "not_found_or_denied",
        "request_conflict",
        "effect_id_conflict",
        "receipt_conflict",
        "stale_generation",
        "registration_stale",
        "already_terminal",
        "owner_closing",
        "install_not_ready",
        "interaction_mismatch",
        "provider_unavailable",
        "scope_closed",
        "dependency_unresolved",
        "provide_conflict",
        "install_identity_conflict",
        "budget_exceeded",
        "invalid_outcome",
        "stale_claim",
        "cleanup_cycle",
        "retry_with_closure",
        "blocked_unknown",
        "spawn_key_conflict",
    }
)

COMMAND_REQUEST_KEYS = frozenset({"v", "kind", "request_key", "payload"})
INSTALL_NEW_KEYS = frozenset(
    {
        "install_id",
        "fiber_id",
        "scope",
        "owner",
        "identity",
        "version",
        "manifest",
        "artifact_digest",
        "artifact_kind",
        "contracts",
        "policy_ref",
        "overlay",
    }
)
INSTALL_REUSE_KEYS = frozenset({"mode", "install_id", "fiber_id", "expected_digest"})
RECONCILE_KEYS = frozenset({"fiber_id", "action", "expected_control_seq"})
DISPOSE_KEYS = frozenset({"install_id"})
RECONCILE_ACTIONS = frozenset({"on", "advance", "off", "retry", "ensure"})
ARTIFACT_KINDS = frozenset({"wasm_component", "process_invoke"})

SCOPE_EXISTING_KEYS = frozenset({"mode", "id"})
SCOPE_ROOT_KEYS = frozenset({"mode", "id", "realm_overrides"})
SCOPE_ROOT_INTERCEPT_KEYS = SCOPE_ROOT_KEYS | {"intercept"}
SCOPE_CHILD_KEYS = frozenset({"mode", "id", "parent_id", "realm_overrides"})
SCOPE_CHILD_INTERCEPT_KEYS = SCOPE_CHILD_KEYS | {"intercept"}
OWNER_KEYS = frozenset({"fiber_id", "episode_id"})

RESERVED_RECONCILE_KEY = re.compile(
    r"^cordis/reconcile/([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})/([0-9]|1[0-5])$"
)
HEX64_LOWER = re.compile(r"^[0-9a-f]{64}$")


def _invalid() -> PortError:
    return PortError("invalid_request", COMMAND_OPERATION)


def command_effect_id(principal: uuid.UUID, kind: str, request_key: str) -> uuid.UUID:
    """Frozen storage-ID derivation, byte-for-byte the SQL formula."""

    if type(principal) is not uuid.UUID:
        raise ValueError("principal must be a UUID")
    if type(kind) is not str or type(request_key) is not str:
        raise ValueError("kind and request_key must be text")
    material = f"{str(principal)}:{kind}:{request_key}".encode("utf-8")
    return uuid.UUID(hashlib.sha256(material).hexdigest()[:32])


def _validate_scope(scope: Any) -> None:
    if type(scope) is not dict or type(scope.get("mode")) is not str:
        raise _invalid()
    mode = scope["mode"]
    keys = set(scope)
    if mode == "existing":
        if keys != set(SCOPE_EXISTING_KEYS):
            raise _invalid()
        require_uuid_text(scope["id"], operation=COMMAND_OPERATION)
        return
    if mode == "root":
        if keys not in (set(SCOPE_ROOT_KEYS), set(SCOPE_ROOT_INTERCEPT_KEYS)):
            raise _invalid()
        require_uuid_text(scope["id"], operation=COMMAND_OPERATION)
        if type(scope["realm_overrides"]) is not dict:
            raise _invalid()
        if "intercept" in scope and type(scope["intercept"]) is not dict:
            raise _invalid()
        return
    if mode == "child":
        if keys not in (set(SCOPE_CHILD_KEYS), set(SCOPE_CHILD_INTERCEPT_KEYS)):
            raise _invalid()
        require_uuid_text(scope["id"], operation=COMMAND_OPERATION)
        require_uuid_text(scope["parent_id"], operation=COMMAND_OPERATION)
        if type(scope["realm_overrides"]) is not dict:
            raise _invalid()
        if "intercept" in scope and type(scope["intercept"]) is not dict:
            raise _invalid()
        return
    raise _invalid()


def _validate_install_payload(payload: dict[str, Any]) -> None:
    if "mode" in payload:
        require_exact_keys(payload, INSTALL_REUSE_KEYS, operation=COMMAND_OPERATION)
        if payload["mode"] != "reuse":
            raise _invalid()
        require_uuid_text(payload["install_id"], operation=COMMAND_OPERATION)
        require_uuid_text(payload["fiber_id"], operation=COMMAND_OPERATION)
        if type(payload["expected_digest"]) is not str or HEX64_LOWER.fullmatch(payload["expected_digest"]) is None:
            raise _invalid()
        return

    require_exact_keys(payload, INSTALL_NEW_KEYS, operation=COMMAND_OPERATION)
    require_uuid_text(payload["install_id"], operation=COMMAND_OPERATION)
    require_uuid_text(payload["fiber_id"], operation=COMMAND_OPERATION)
    _validate_scope(payload["scope"])
    owner = payload["owner"]
    if owner is not None:
        if type(owner) is not dict:
            raise _invalid()
        require_exact_keys(owner, OWNER_KEYS, operation=COMMAND_OPERATION)
        require_uuid_text(owner["fiber_id"], operation=COMMAND_OPERATION)
        require_uuid_text(owner["episode_id"], operation=COMMAND_OPERATION)
    if type(payload["identity"]) is not str or type(payload["version"]) is not str:
        raise _invalid()
    if type(payload["manifest"]) is not dict or type(payload["contracts"]) is not dict:
        raise _invalid()
    if type(payload["artifact_digest"]) is not str or HEX64_LOWER.fullmatch(payload["artifact_digest"]) is None:
        raise _invalid()
    if payload["artifact_kind"] not in ARTIFACT_KINDS:
        raise _invalid()
    if payload["policy_ref"] is not None or payload["overlay"] != {}:
        raise _invalid()


def _validate_reconcile_payload(payload: dict[str, Any], request_key: str) -> None:
    require_exact_keys(payload, RECONCILE_KEYS, operation=COMMAND_OPERATION)
    require_uuid_text(payload["fiber_id"], operation=COMMAND_OPERATION)
    action = payload["action"]
    if type(action) is not str or action not in RECONCILE_ACTIONS:
        raise _invalid()
    require_int_range(
        payload["expected_control_seq"],
        0,
        SAFE_INTEGER_MAX,
        operation=COMMAND_OPERATION,
    )
    reserved = request_key.startswith("cordis/reconcile/")
    if action == "advance":
        if not reserved or RESERVED_RECONCILE_KEY.fullmatch(request_key) is None:
            raise _invalid()
    elif reserved:
        raise _invalid()


def _validate_dispose_payload(payload: dict[str, Any]) -> None:
    require_exact_keys(payload, DISPOSE_KEYS, operation=COMMAND_OPERATION)
    require_uuid_text(payload["install_id"], operation=COMMAND_OPERATION)


def parse_command_request(request_canonical: bytes) -> dict[str, Any]:
    """Parse and locally validate the public Command wire object."""

    value = parse_wire_bytes(request_canonical, operation=COMMAND_OPERATION)
    if type(value) is not dict:
        raise _invalid()
    require_exact_keys(value, COMMAND_REQUEST_KEYS, operation=COMMAND_OPERATION)
    if type(value["v"]) is not int or value["v"] != 1:
        raise _invalid()
    kind = value["kind"]
    request_key = value["request_key"]
    payload = value["payload"]
    if type(kind) is not str or kind not in COMMAND_KINDS:
        raise _invalid()
    if type(request_key) is not str or not 1 <= len(request_key) <= 512 or not request_key.strip():
        raise _invalid()
    if type(payload) is not dict:
        raise _invalid()
    reject_sql_canonical_divergence(value, operation=COMMAND_OPERATION)
    if kind == "command_install":
        _validate_install_payload(payload)
    elif kind == "command_reconcile":
        _validate_reconcile_payload(payload, request_key)
    else:
        _validate_dispose_payload(payload)
    return value


def build_sql_command_envelope(kind: str, request_key: str, payload: dict[str, Any]) -> dict[str, Any]:
    payload_bytes = canonical_json_bytes(payload)
    body = {
        "op": "admit_and_apply",
        "kind": kind,
        "request_key": request_key,
        "canonical_bytes": base64.b64encode(payload_bytes).decode("ascii"),
        "payload": payload,
    }
    require_sql_body_limits(body, operation=COMMAND_OPERATION)
    envelope = {"v": 1, "class": "command", "claim": None, "body": body}
    if len(canonical_json_bytes(envelope)) > MAX_WIRE_BYTES:
        raise _invalid()
    return envelope


def validate_command_response(raw: bytes, *, expected_effect_id: uuid.UUID) -> dict[str, Any]:
    """Validate the frozen Command response union before transaction commit."""

    value = parse_wire_bytes(
        raw,
        operation=COMMAND_OPERATION,
        error_code="invalid_reply",
        correlation=str(expected_effect_id),
    )
    if type(value) is not dict or type(value.get("v")) is not int or value["v"] != 1:
        raise PortError("invalid_reply", COMMAND_OPERATION, correlation=str(expected_effect_id))

    if set(value) == {"v", "error"}:
        error = value["error"]
        if type(error) is not dict or set(error) != {"code", "detail"}:
            raise PortError("invalid_reply", COMMAND_OPERATION, correlation=str(expected_effect_id))
        if type(error["code"]) is not str or error["code"] not in COMMAND_ERROR_CODES:
            raise PortError("invalid_reply", COMMAND_OPERATION, correlation=str(expected_effect_id))
        detail = error["detail"]
        valid_detail = type(detail) is dict and (
            detail == {}
            or (set(detail) == {"reason"} and type(detail["reason"]) is str)
        )
        if not valid_detail:
            raise PortError("invalid_reply", COMMAND_OPERATION, correlation=str(expected_effect_id))
        return value

    required = {"v", "disposition", "effect_id", "emitted", "revision", "claim"}
    if not required.issubset(set(value)) or not set(value).issubset(required | {"reason"}):
        raise PortError("invalid_reply", COMMAND_OPERATION, correlation=str(expected_effect_id))
    if type(value["disposition"]) is not str or value["disposition"] not in COMMAND_DISPOSITIONS:
        raise PortError("invalid_reply", COMMAND_OPERATION, correlation=str(expected_effect_id))
    if type(value["effect_id"]) is not str or value["effect_id"] != str(expected_effect_id):
        raise PortError("invalid_reply", COMMAND_OPERATION, correlation=str(expected_effect_id))
    emitted = value["emitted"]
    if type(emitted) is not list:
        raise PortError("invalid_reply", COMMAND_OPERATION, correlation=str(expected_effect_id))
    for item in emitted:
        require_uuid_text(item, operation=COMMAND_OPERATION, error_code="invalid_reply")
    if type(value["revision"]) is not int or not 0 <= value["revision"] <= SAFE_INTEGER_MAX:
        raise PortError("invalid_reply", COMMAND_OPERATION, correlation=str(expected_effect_id))
    if value["claim"] is not None:
        raise PortError("invalid_reply", COMMAND_OPERATION, correlation=str(expected_effect_id))
    if "reason" in value and type(value["reason"]) is not str:
        raise PortError("invalid_reply", COMMAND_OPERATION, correlation=str(expected_effect_id))
    return value


class SqlCommandPort:
    """Dedicated-connection production implementation of ``CordisCommandPort``."""

    def __init__(self, connection: Any) -> None:
        self._identity = verify_command_writer(connection, operation=COMMAND_OPERATION)
        self._runner = SqlByteaTransactionRunner(connection, operation=COMMAND_OPERATION)

    @property
    def session_user(self) -> str:
        return self._identity.session_user

    @property
    def principal_id(self) -> uuid.UUID:
        return principal_id_for_login(self._identity.session_user)

    def execute(self, request_canonical: bytes) -> bytes:
        request = parse_command_request(request_canonical)
        kind = request["kind"]
        request_key = request["request_key"]
        payload = request["payload"]
        effect_id = command_effect_id(self.principal_id, kind, request_key)
        correlation = str(effect_id)
        envelope = build_sql_command_envelope(kind, request_key, payload)
        request_bytes = canonical_json_bytes(envelope)

        def validate(raw: bytes) -> None:
            validate_command_response(raw, expected_effect_id=effect_id)

        return self._runner.execute_bytea(
            sql=COMMAND_EXECUTE_SQL,
            params=(str(effect_id), request_bytes),
            validate_reply=validate,
            correlation=correlation,
        )


__all__ = [
    "COMMAND_EXECUTE_SQL",
    "COMMAND_OPERATION",
    "COMMAND_KINDS",
    "COMMAND_DISPOSITIONS",
    "COMMAND_ERROR_CODES",
    "COMMAND_REQUEST_KEYS",
    "INSTALL_NEW_KEYS",
    "INSTALL_REUSE_KEYS",
    "RECONCILE_KEYS",
    "DISPOSE_KEYS",
    "RESERVED_RECONCILE_KEY",
    "command_effect_id",
    "parse_command_request",
    "build_sql_command_envelope",
    "validate_command_response",
    "SqlCommandPort",
]
