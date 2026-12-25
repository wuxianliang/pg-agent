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
    TRANSACTION_STATUS_IDLE,
    PortError,
    SqlByteaTransactionRunner,
    classify_precommit_error,
    ensure_idle_connection,
    parse_wire_bytes,
    principal_id_for_login,
    reject_sql_canonical_divergence,
    require_exact_keys,
    require_int_range,
    require_sql_body_limits,
    require_uuid_text,
    transaction_status,
    verify_command_writer,
)

COMMAND_EXECUTE_SQL = "SELECT v29_cordis.advance(%s::uuid, %s::bytea)"
COMMAND_OPERATION = "command.execute"
LOCKED_COMMAND_OPERATION = "command.locked_execute"
CORDIS_G_LOCK_ACQUIRE_SQL = "SELECT pg_advisory_xact_lock(24,1)"
CORDIS_G_LOCK_PROOF_SQL = (
    "SELECT txid_current(), EXISTS ("
    "SELECT 1 FROM pg_locks "
    "WHERE locktype='advisory' AND classid=24 AND objid=1 AND objsubid=2 "
    "AND mode='ExclusiveLock' AND granted AND pid=pg_backend_pid()"
    ")"
)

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
            or (
                set(detail) == {"reason", "key"}
                and type(detail["reason"]) is str
                and type(detail["key"]) is str
                and bool(detail["key"])
            )
        )
        if not valid_detail:
            raise PortError("invalid_reply", COMMAND_OPERATION, correlation=str(expected_effect_id))
        return value

    required = {"v", "disposition", "effect_id", "emitted", "revision", "claim"}
    if not required.issubset(set(value)) or not set(value).issubset(required | {"reason", "ready_effects"}):
        raise PortError("invalid_reply", COMMAND_OPERATION, correlation=str(expected_effect_id))
    if type(value["disposition"]) is not str or value["disposition"] not in COMMAND_DISPOSITIONS:
        raise PortError("invalid_reply", COMMAND_OPERATION, correlation=str(expected_effect_id))
    if type(value["effect_id"]) is not str or value["effect_id"] != str(expected_effect_id):
        raise PortError("invalid_reply", COMMAND_OPERATION, correlation=str(expected_effect_id))
    emitted = value["emitted"]
    if type(emitted) is not list:
        raise PortError("invalid_reply", COMMAND_OPERATION, correlation=str(expected_effect_id))
    emitted_ids = set()
    for item in emitted:
        emitted_ids.add(require_uuid_text(item, operation=COMMAND_OPERATION, error_code="invalid_reply"))
    if "ready_effects" in value:
        ready_effects = value["ready_effects"]
        if type(ready_effects) is not list:
            raise PortError("invalid_reply", COMMAND_OPERATION, correlation=str(expected_effect_id))
        ready_ids = set()
        for ready in ready_effects:
            if type(ready) is not dict or set(ready) != {"effect_id", "kind"}:
                raise PortError("invalid_reply", COMMAND_OPERATION, correlation=str(expected_effect_id))
            ready_effect_id = require_uuid_text(
                ready["effect_id"],
                operation=COMMAND_OPERATION,
                error_code="invalid_reply",
            )
            if ready["kind"] != "listener_call":
                raise PortError("invalid_reply", COMMAND_OPERATION, correlation=str(expected_effect_id))
            if ready_effect_id in ready_ids or ready_effect_id not in emitted_ids:
                raise PortError("invalid_reply", COMMAND_OPERATION, correlation=str(expected_effect_id))
            ready_ids.add(ready_effect_id)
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


class _LockedCommandExecution:
    """One internal writer transaction holding the Cordis G lock.

    The context is deliberately not a second public Command wire method.  It is
    bound to an already verified :class:`SqlCommandPort`, validates the closed
    wire before touching the connection, acquires G ``(24,1)`` on entry, and
    yields while the driver performs its own fixed revalidation SELECTs on
    ``connection``.  ``execute()`` re-proves both the original transaction ID
    and the granted exclusive advisory lock immediately before exactly one
    frozen ``advance`` call, validates the closed response before commit, and
    owns the commit.  Exiting the context without ``execute()`` is the
    driver's zero-write path and ends in rollback.  The driver must never call
    commit or rollback around this object.
    """

    def __init__(self, port: SqlCommandPort, request_canonical: bytes) -> None:
        request = parse_command_request(request_canonical)
        kind = request["kind"]
        request_key = request["request_key"]
        payload = request["payload"]
        self._effect_id = command_effect_id(port.principal_id, kind, request_key)
        envelope = build_sql_command_envelope(kind, request_key, payload)
        self._request_bytes = canonical_json_bytes(envelope)
        self._correlation = str(self._effect_id)
        self._runner = port._runner
        self._connection = self._runner._connection
        self._entered = False
        self._finished = False
        self._executed = False
        self._discarded = False
        self._lock_txid: int | None = None

    @property
    def connection(self) -> Any:
        """Connection exposed only for in-context driver revalidation SELECTs."""

        return self._connection

    @property
    def effect_id(self) -> uuid.UUID:
        return self._effect_id

    def _discard(self) -> None:
        self._discarded = True
        self._runner.discard()

    def _rollback_to_idle(self) -> bool:
        try:
            self._connection.rollback()
        except BaseException:
            self._discard()
            return False
        if transaction_status(self._connection) != TRANSACTION_STATUS_IDLE:
            self._discard()
            return False
        return True

    def _raise_precommit(self, error: PortError) -> None:
        self._entered = False
        self._finished = True
        rollback_ok = self._rollback_to_idle()
        if not rollback_ok:
            raise PortError(
                "db_failure",
                LOCKED_COMMAND_OPERATION,
                correlation=self._correlation,
                connection_usable=False,
                terminal=True,
            ) from None
        raise PortError(error.code, error.operation, correlation=error.correlation) from None

    def _prove_g_lock(self) -> int:
        with self._connection.cursor() as cursor:
            cursor.execute(CORDIS_G_LOCK_PROOF_SQL)
            row = cursor.fetchone()
            extra = cursor.fetchone()
        if (
            row is None
            or not isinstance(row, (tuple, list))
            or len(row) != 2
            or extra is not None
        ):
            raise PortError("invalid_reply", LOCKED_COMMAND_OPERATION, correlation=self._correlation)
        txid, held = row
        if type(txid) is not int or txid <= 0 or type(held) is not bool:
            raise PortError("invalid_reply", LOCKED_COMMAND_OPERATION, correlation=self._correlation)
        if not held:
            raise PortError("db_failure", LOCKED_COMMAND_OPERATION, correlation=self._correlation)
        return txid

    def __enter__(self) -> "_LockedCommandExecution":
        if self._entered or self._finished:
            raise PortError(
                "authority_unavailable",
                LOCKED_COMMAND_OPERATION,
                correlation=self._correlation,
                connection_usable=False,
                terminal=True,
            )
        ensure_idle_connection(
            self._connection,
            operation=LOCKED_COMMAND_OPERATION,
            correlation=self._correlation,
            discarded=self._discarded or self._runner.discarded,
        )
        try:
            with self._connection.cursor() as cursor:
                cursor.execute(CORDIS_G_LOCK_ACQUIRE_SQL)
            self._lock_txid = self._prove_g_lock()
        except PortError as exc:
            self._raise_precommit(exc)
        except BaseException as exc:
            self._raise_precommit(
                PortError(
                    classify_precommit_error(exc),
                    LOCKED_COMMAND_OPERATION,
                    correlation=self._correlation,
                )
            )
        self._entered = True
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> bool:
        if self._finished:
            return False
        self._entered = False
        self._finished = True
        if not self._rollback_to_idle():
            raise PortError(
                "db_failure",
                LOCKED_COMMAND_OPERATION,
                correlation=self._correlation,
                connection_usable=False,
                terminal=True,
            ) from None
        return False

    def _require_active_execution(self) -> None:
        if (
            not self._entered
            or self._finished
            or self._executed
            or self._discarded
            or self._runner.discarded
            or self._lock_txid is None
        ):
            raise PortError(
                "authority_unavailable",
                LOCKED_COMMAND_OPERATION,
                correlation=self._correlation,
                connection_usable=False,
                terminal=True,
            )

    def execute(self) -> bytes:
        """Validate and commit the one prepared command inside the locked transaction."""

        self._require_active_execution()
        self._executed = True
        try:
            txid = self._prove_g_lock()
            if txid != self._lock_txid:
                raise PortError("db_failure", LOCKED_COMMAND_OPERATION, correlation=self._correlation)
            with self._connection.cursor() as cursor:
                cursor.execute(COMMAND_EXECUTE_SQL, (str(self._effect_id), self._request_bytes))
                description = getattr(cursor, "description", None)
                if not isinstance(description, (tuple, list)) or len(description) != 1:
                    raise PortError("invalid_reply", COMMAND_OPERATION, correlation=self._correlation)
                column = description[0]
                type_code = getattr(column, "type_code", column[1] if len(column) > 1 else None)
                if type_code != 17:
                    raise PortError("invalid_reply", COMMAND_OPERATION, correlation=self._correlation)
                row = cursor.fetchone()
                if row is None or not isinstance(row, (tuple, list)) or len(row) != 1:
                    raise PortError("invalid_reply", COMMAND_OPERATION, correlation=self._correlation)
                extra = cursor.fetchone()
                if extra is not None:
                    raise PortError("invalid_reply", COMMAND_OPERATION, correlation=self._correlation)
            raw_value = row[0]
            if type(raw_value) is bytes:
                raw = raw_value
            elif isinstance(raw_value, memoryview):
                raw = raw_value.tobytes()
            else:
                raise PortError("invalid_reply", COMMAND_OPERATION, correlation=self._correlation)
            if len(raw) == 0 or len(raw) > MAX_WIRE_BYTES:
                raise PortError("invalid_reply", COMMAND_OPERATION, correlation=self._correlation)
            validate_command_response(raw, expected_effect_id=self._effect_id)
        except PortError as exc:
            self._raise_precommit(exc)
        except BaseException as exc:
            self._raise_precommit(
                PortError(
                    classify_precommit_error(exc),
                    LOCKED_COMMAND_OPERATION,
                    correlation=self._correlation,
                )
            )

        self._entered = False
        self._finished = True
        try:
            self._connection.commit()
        except BaseException:
            self._discard()
            raise PortError(
                "commit_unknown",
                LOCKED_COMMAND_OPERATION,
                correlation=self._correlation,
                connection_usable=False,
                terminal=True,
            ) from None

        if transaction_status(self._connection) != TRANSACTION_STATUS_IDLE:
            self._discard()
            raise PortError(
                "commit_unknown",
                LOCKED_COMMAND_OPERATION,
                correlation=self._correlation,
                connection_usable=False,
                terminal=True,
            ) from None
        return raw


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
