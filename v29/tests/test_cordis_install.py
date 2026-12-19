#!/usr/bin/env python3
"""V29 G2 slice B4.2 gate: root ``command_install`` commit/replay oracle.

The first part of this script is the B4.1 prerequisite probe: it establishes a
real one-membership loader-admin login and freezes the minimal root fixture.
B4.2 then requires the full live outcome through the single writer
``v29_cordis.advance``: Q7 validation, rollback, commit, V29 projection
readback, ordered event allocation, receipt persistence, identical replay,
same-key conflict rejection, and a populated-closure unique-root rejection.
"""
from __future__ import annotations

import base64
import contextlib
import copy
import hashlib
import json
import sys
import tempfile
import uuid
from datetime import date, datetime, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v29.contracts.envelope import canonical_digest, canonical_json_bytes, parse_canonical_json  # noqa: E402

CASES = 0

FIXED_ROLES = (
    "v29_cordis_executor",
    "v29_loader_admin",
    "v29_runtime",
    "v29_operator",
    "v29_readonly",
)

ROOT_INSTALL_PAYLOAD = {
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
ROOT_INSTALL_CANONICAL_SHA256 = "f3f8c4eb78d88a87ac3a91acc23c60f4a517fdacf0f676084e1520bfbdd79fa8"
ROOT_INSTALL_MANIFEST_SHA256 = "8aa403b26de39fbefa35b8fa9325248a0a902800fd9af51e859e35fff0d891d1"
ROOT_INSTALL_CONTRACTS_SHA256 = "44136fa355b3678a1146ad16f7e8649e94fb4fc21fe77e8310c060f61caaff8a"
ROOT_INSTALL_LOGICAL_ARTIFACT_ID = "287bee96f80c6e8b1b9ac310d34da24cb7905205937f20f532dd90a7d4a4feb4"
ROOT_INSTALL_KEYS = frozenset({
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
})
ROOT_REQUEST_KEY = "b4/root-command-install"
POPULATED_REQUEST_KEY = "b4/populated-closure-command"
EMPTY_BUSINESS_COUNTS = (0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1, 1)


def check(value: bool, detail: str) -> None:
    global CASES
    CASES += 1
    if not value:
        raise AssertionError(detail)


def _json_text(value) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _bool_text(value) -> str:
    return "true" if value else "false"


@contextlib.contextmanager
def _scratch_root_with_usable_socket(migrations):
    """Use the normal scratch root unless this checkout path cannot fit a PG socket."""
    original = migrations.SCRATCH_ROOT
    probe = original / "pg" / ("x" * 16) / "socket" / ".s.PGSQL.65535"
    if len(str(probe).encode("utf-8")) <= 103:
        yield original
        return

    short_root = Path(tempfile.mkdtemp(prefix="v29b41-", dir="/tmp"))
    migrations.SCRATCH_ROOT = short_root
    try:
        yield short_root
    finally:
        migrations.SCRATCH_ROOT = original
        for directory in (short_root / "pg", short_root):
            try:
                directory.rmdir()
            except OSError:
                pass


def _connect_as_login(cluster, login: str, migrations):
    """Ask the cluster for a login-scoped connection; psycopg2 stays in one loader."""
    return cluster.connect(login=login)


def _principal_id(login: str) -> uuid.UUID:
    return uuid.UUID(hashlib.md5(login.encode("utf-8")).hexdigest())


def _effect_id_for(principal: uuid.UUID, kind: str, request_key: str) -> uuid.UUID:
    material = f"{principal}:{kind}:{request_key}".encode("utf-8")
    return uuid.UUID(hashlib.sha256(material).hexdigest()[:32])


def _fixture_projection(payload: dict) -> dict[str, str]:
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


def _command_envelope(payload: dict, request_key: str) -> dict:
    return {
        "v": 1,
        "class": "command",
        "claim": None,
        "body": {
            "op": "admit_and_apply",
            "kind": "command_install",
            "request_key": request_key,
            "canonical_bytes": base64.b64encode(canonical_json_bytes(payload)).decode("ascii"),
            "payload": payload,
        },
    }


def _advance_cursor(cursor, effect_id: uuid.UUID | str, envelope: dict, label: str) -> tuple[bytes, dict, bytes]:
    request_bytes = canonical_json_bytes(envelope)
    cursor.execute("SELECT v29_cordis.advance(%s::uuid, %s::bytea)", (str(effect_id), request_bytes))
    raw_value = cursor.fetchone()[0]
    raw = bytes(raw_value)
    try:
        response = parse_canonical_json(raw)
    except Exception as exc:
        raise AssertionError(f"{label}: advance did not return canonical response bytes: {exc}") from exc
    check(raw == canonical_json_bytes(response), f"{label}: response canonical bytes round-trip")
    return raw, response, request_bytes


def _advance_connection(connection, effect_id: uuid.UUID | str, envelope: dict, label: str, *, commit: bool) -> tuple[bytes, dict, bytes]:
    with connection.cursor() as cursor:
        result = _advance_cursor(cursor, effect_id, envelope, label)
    if commit:
        connection.commit()
    return result


def _error_response_checks(response: dict, code: str, label: str) -> None:
    check(response.get("v") == 1, f"{label}: error response carries v=1")
    check(set(response) == {"v", "error"}, f"{label}: error response has exactly the failure envelope keys")
    check(response.get("error", {}).get("code") == code, f"{label}: expected error code {code}, got {response!r}")
    check(type(response.get("error", {}).get("detail")) is dict, f"{label}: error detail is an object")


def _expected_committed_response(effect_id: uuid.UUID) -> dict:
    return {
        "v": 1,
        "disposition": "committed",
        "effect_id": str(effect_id),
        "emitted": [],
        "revision": 0,
        "claim": None,
    }


def _check_committed_response(raw: bytes, response: dict, effect_id: uuid.UUID, label: str) -> None:
    expected = _expected_committed_response(effect_id)
    check(response == expected, f"{label}: expected exact committed response {expected!r}, got {response!r}")
    check(raw == canonical_json_bytes(expected), f"{label}: committed response bytes are the canonical expected bytes")


def _fetch_dicts(cursor, query: str, params=()) -> list[dict]:
    cursor.execute(query, params)
    columns = [description[0] for description in cursor.description]
    return [
        {column: _freeze(value) for column, value in zip(columns, row)}
        for row in cursor.fetchall()
    ]


def _freeze(value):
    if isinstance(value, memoryview):
        return bytes(value).hex()
    if isinstance(value, uuid.UUID):
        return str(value)
    if isinstance(value, (datetime, date, time)):
        return value.isoformat()
    if isinstance(value, tuple):
        return tuple(_freeze(item) for item in value)
    if isinstance(value, list):
        return [_freeze(item) for item in value]
    if isinstance(value, dict):
        return {key: _freeze(value[key]) for key in sorted(value)}
    return value


def _business_counts(connection) -> tuple[int, ...]:
    connection.rollback()
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT
                  (SELECT count(*) FROM v29_cordis.scopes),
                  (SELECT count(*) FROM v29_cordis.installs),
                  (SELECT count(*) FROM v29_cordis.fibers),
                  (SELECT count(*) FROM v29_cordis.effects),
                  (SELECT count(*) FROM v29_cordis.events),
                  (SELECT count(*) FROM v29_cordis.requests),
                  (SELECT count(*) FROM v29_cordis.episodes),
                  (SELECT count(*) FROM v29_cordis.runs),
                  (SELECT count(*) FROM v29_cordis.contributions),
                  (SELECT count(*) FROM v29_cordis.pins),
                  (SELECT count(*) FROM v29_cordis.event_allocator),
                  (SELECT coalesce(max(next_global_seq), 0) FROM v29_cordis.event_allocator)
                """
            )
            return tuple(int(value) for value in cursor.fetchone())
    finally:
        connection.rollback()


def _check_empty_business_state(connection, label: str) -> None:
    counts = _business_counts(connection)
    check(counts == EMPTY_BUSINESS_COUNTS, f"{label}: business state is not empty/unaligned; counts={counts!r}")


def _capture_snapshot(connection) -> dict:
    queries = {
        "scopes": """
            SELECT xmin::text AS row_xmin, scope_id::text, parent_scope_id::text,
                   realm_overrides, intercept, closed_at, created_at
            FROM v29_cordis.scopes ORDER BY scope_id
        """,
        "installs": """
            SELECT xmin::text AS row_xmin, install_id::text, scope_id::text,
                   owner_fiber_id::text, owner_episode_id::text, identity, version,
                   manifest, manifest_digest, contracts, contracts_digest,
                   logical_artifact_id, artifact_kind, artifact_bytes_digest,
                   build_id::text, approval_id::text, attestation_id::text,
                   state, created_at, updated_at, disposed_at
            FROM v29_cordis.installs ORDER BY install_id
        """,
        "fibers": """
            SELECT xmin::text AS row_xmin, fiber_id::text, install_id::text,
                   owner_fiber_id::text, owner_episode_id::text, scope_id::text,
                   want_on, control_seq, current_episode_id::text, retire_started_at,
                   dispose_requested_at, disposed_at, failure, created_at, updated_at
            FROM v29_cordis.fibers ORDER BY fiber_id
        """,
        "effects": """
            SELECT xmin::text AS row_xmin, effect_id::text, parent_effect_id::text,
                   ordinal, fiber_id::text, episode_id::text, run_id::text, kind,
                   status, input, input_digest, request_actor, claim_owner, attempt,
                   fence, lease_until, outcome, outcome_digest, created_at, settled_at
            FROM v29_cordis.effects ORDER BY effect_id
        """,
        "events": """
            SELECT xmin::text AS row_xmin, event_id::text, global_seq, effect_id::text,
                   entity_type, entity_id::text, entity_seq, event_kind, payload,
                   payload_digest, created_at
            FROM v29_cordis.events ORDER BY global_seq, entity_type, entity_id, entity_seq
        """,
        "requests": """
            SELECT xmin::text AS row_xmin, principal, request_key, verb,
                   encode(request_canonical_bytes, 'hex') AS request_canonical_hex,
                   request_digest, effect_id::text, response_envelope, request_state,
                   reconcile_attempts, last_reconcile_at, created_at, resolved_at
            FROM v29_cordis.requests ORDER BY principal, request_key
        """,
        "event_allocator": """
            SELECT xmin::text AS row_xmin, singleton, next_global_seq
            FROM v29_cordis.event_allocator ORDER BY singleton
        """,
    }
    connection.rollback()
    try:
        with connection.cursor() as cursor:
            snapshot = {name: _fetch_dicts(cursor, query) for name, query in queries.items()}
            snapshot["counts"] = _fetch_dicts(
                cursor,
                """
                SELECT
                  (SELECT count(*) FROM v29_cordis.episodes) AS episodes,
                  (SELECT count(*) FROM v29_cordis.runs) AS runs,
                  (SELECT count(*) FROM v29_cordis.contributions) AS contributions,
                  (SELECT count(*) FROM v29_cordis.pins) AS pins
                """,
            )[0]
            return snapshot
    finally:
        connection.rollback()


def _snapshot_diff(before: dict, after: dict) -> str:
    changed = []
    for key in sorted(set(before) | set(after)):
        if before.get(key) != after.get(key):
            changed.append(key)
    return ",".join(changed) or "none"


def _populated_closure_payload() -> dict:
    payload = copy.deepcopy(ROOT_INSTALL_PAYLOAD)
    payload.update({
        "install_id": "00000000-0000-4000-8000-0000000000c1",
        "fiber_id": "00000000-0000-4000-8000-0000000000c2",
        "scope": {
            "mode": "existing",
            "id": ROOT_INSTALL_PAYLOAD["scope"]["id"],
        },
        "identity": "b42-populated-closure-fixture",
        "artifact_digest": "c" * 64,
    })
    return payload


def check_static_fixture() -> None:
    import v29.migrations as migrations

    check(set(ROOT_INSTALL_PAYLOAD) == ROOT_INSTALL_KEYS, "root fixture carries exactly the v24 keys plus Q7 artifact_kind")
    check(len(ROOT_INSTALL_PAYLOAD) == 12, "root fixture has twelve top-level keys")
    check(ROOT_INSTALL_PAYLOAD["artifact_kind"] in {"wasm_component", "process_invoke"}, "artifact_kind is in the Q7 closed set")
    check(ROOT_INSTALL_PAYLOAD["scope"]["mode"] == "root", "fixture is a root install")
    check(ROOT_INSTALL_PAYLOAD["owner"] is None, "fixture is ownerless")
    check(ROOT_INSTALL_PAYLOAD["manifest"] == {"requires": [], "provides": [], "priority": 0, "check": {}}, "fixture uses the minimal v24 root manifest")
    check(ROOT_INSTALL_PAYLOAD["contracts"] == {}, "fixture uses the minimal v24 contracts object")
    check(ROOT_INSTALL_PAYLOAD["policy_ref"] is None and ROOT_INSTALL_PAYLOAD["overlay"] == {}, "fixture uses neutral policy and overlay values")
    check(len(canonical_json_bytes(ROOT_INSTALL_PAYLOAD)) == 478, "root fixture canonical bytes length is frozen")
    check(canonical_digest(ROOT_INSTALL_PAYLOAD) == ROOT_INSTALL_CANONICAL_SHA256, "root fixture canonical digest is frozen")
    projection = _fixture_projection(ROOT_INSTALL_PAYLOAD)
    check(projection["manifest_digest"] == ROOT_INSTALL_MANIFEST_SHA256, "root fixture manifest digest is frozen")
    check(projection["contracts_digest"] == ROOT_INSTALL_CONTRACTS_SHA256, "root fixture contracts digest is frozen")
    check(projection["logical_artifact_id"] == ROOT_INSTALL_LOGICAL_ARTIFACT_ID, "root fixture logical artifact id is frozen")

    registry = migrations._load_step_registry(profile="g2")
    step = registry.steps[7]
    manifest = migrations._load_g2_guarded_ddl_manifest()
    check(manifest["function_count"] == 174 + len(manifest.get("stub_replacements") or []),
          "guarded manifest function_count covers step 7 plus declared stub replacements")
    check(len(manifest["functions"]) == 174, "guarded manifest carries the 174 step-7 function entries")
    check(manifest["step_sha256"] == migrations._sha256_text(step.buffer), "guarded manifest digest matches the executable step buffer")
    check(type(manifest["buffer_lines"]) is int and manifest["buffer_lines"] > 0, "guarded manifest carries a positive buffer_lines count")


def _check_step7_inventory(connection, manifest: dict) -> dict[str, int]:
    expected_names = sorted(entry["name"] for entry in manifest["functions"])
    connection.rollback()
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                WITH procs AS (
                  SELECT p.oid, n.nspname||'.'||p.proname AS qualified_name, p.proname,
                         p.prosecdef, owner.rolname AS owner_name,
                         array_to_string(p.proconfig, '|') AS config_text,
                         has_function_privilege('public', p.oid::regprocedure, 'EXECUTE') AS public_execute,
                         has_function_privilege('v29_loader_admin', p.oid::regprocedure, 'EXECUTE') AS loader_execute
                  FROM pg_proc p
                  JOIN pg_namespace n ON n.oid = p.pronamespace
                  JOIN pg_roles owner ON owner.oid = p.proowner
                  WHERE n.nspname = 'v29_cordis'
                    AND n.nspname||'.'||p.proname = ANY(%s::text[])
                )
                SELECT count(*),
                       count(DISTINCT proname),
                       count(*) FILTER (WHERE owner_name <> 'v29_cordis_executor'),
                       count(*) FILTER (WHERE replace(coalesce(config_text, ''), ' ', '') <> 'search_path=pg_catalog,v29_cordis,pg_temp'),
                       count(*) FILTER (WHERE prosecdef),
                       count(*) FILTER (WHERE prosecdef AND qualified_name = 'v29_cordis.advance'),
                       count(*) FILTER (WHERE public_execute),
                       count(*) FILTER (WHERE loader_execute),
                       count(*) FILTER (WHERE loader_execute AND qualified_name = 'v29_cordis.advance')
                FROM procs
                """,
                (expected_names,),
            )
            row = cursor.fetchone()
    finally:
        connection.rollback()
    names = (
        "rows", "distinct_names", "owner_mismatches", "search_path_mismatches",
        "security_definer_rows", "security_definer_advance", "public_execute_rows",
        "loader_execute_rows", "loader_execute_advance",
    )
    inventory = {name: int(value) for name, value in zip(names, row)}
    # The inventory query is scoped to the manifest's step-7 function names; the
    # declared G1 stub replacements are asserted separately below.
    check(inventory["rows"] == 174, "live step-7 pg_proc inventory has exactly 174 rows")
    check(sorted(manifest.get("stub_replacements") or []) == ["debt_resolve"],
          "the declared G1 stub replacement set is exactly debt_resolve")
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_get_functiondef(p.oid) FROM pg_proc p "
                       "JOIN pg_namespace n ON n.oid = p.pronamespace "
                       "WHERE n.nspname='v29_cordis' AND p.proname='debt_resolve'")
        row = cursor.fetchone()
    check(row is not None, "the replaced operator entrypoint exists")
    check("v29.g1.not_implemented" not in row[0], "the operator entrypoint is no longer the G1 stub")
    check(inventory["rows"] == inventory["distinct_names"], "live step-7 pg_proc inventory has no duplicate or overloaded names")
    check(inventory["owner_mismatches"] == 0, "every live step-7 function is owned by v29_cordis_executor")
    check(inventory["search_path_mismatches"] == 0, "every live step-7 function pins the v29_cordis search path")
    check(inventory["security_definer_rows"] == 1, "exactly one step-7 function is SECURITY DEFINER")
    check(inventory["security_definer_advance"] == 1, "the sole step-7 SECURITY DEFINER function is advance")
    check(inventory["public_execute_rows"] == 0, "PUBLIC has EXECUTE on no step-7 function")
    check(inventory["loader_execute_rows"] == 1, "v29_loader_admin has exactly one step-7 EXECUTE grant")
    check(inventory["loader_execute_advance"] == 1, "the sole loader-admin EXECUTE grant is advance(uuid,bytea)")
    return inventory


def _check_login_execute_surface(login_connection, manifest: dict, measurements: dict) -> None:
    expected_names = sorted(entry["name"] for entry in manifest["functions"])
    with login_connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT count(*) FILTER (WHERE has_function_privilege(session_user, p.oid::regprocedure, 'EXECUTE')),
                   count(*) FILTER (WHERE p.proname <> 'advance' AND has_function_privilege(session_user, p.oid::regprocedure, 'EXECUTE'))
            FROM pg_proc p
            JOIN pg_namespace n ON n.oid = p.pronamespace
            WHERE n.nspname = 'v29_cordis'
              AND n.nspname||'.'||p.proname = ANY(%s::text[])
            """,
            (expected_names,),
        )
        executable_count, private_executable_count = cursor.fetchone()
    login_connection.rollback()
    check(int(executable_count) == 1, "loader-admin login can execute exactly one step-7 function")
    check(int(private_executable_count) == 0, "private step-7 helpers are not executable by the loader-admin login")
    measurements["login_step7_executable_count"] = int(executable_count)
    measurements["login_step7_private_executable_count"] = int(private_executable_count)


def _check_committed_state(connection, payload: dict, envelope: dict, response: dict, login: str, principal: uuid.UUID, effect_id: uuid.UUID, request_key: str, label: str) -> None:
    projection = _fixture_projection(payload)
    connection.rollback()
    try:
        with connection.cursor() as cursor:
            installs = _fetch_dicts(
                cursor,
                """
                SELECT install_id::text, scope_id::text, owner_fiber_id::text, owner_episode_id::text,
                       identity, version, manifest, manifest_digest, contracts, contracts_digest,
                       logical_artifact_id, artifact_kind, artifact_bytes_digest, build_id::text,
                       approval_id::text, attestation_id::text, state,
                       created_at IS NOT NULL AS created_at_present,
                       updated_at IS NOT NULL AS updated_at_present,
                       disposed_at
                FROM v29_cordis.installs ORDER BY install_id
                """,
            )
            check(len(installs) == 1, f"{label}: exactly one install row exists")
            install = installs[0]
            check(install["install_id"] == payload["install_id"], f"{label}: install_id matches the fixture")
            check(install["scope_id"] == payload["scope"]["id"], f"{label}: install is bound to the fixture scope")
            check(install["owner_fiber_id"] is None and install["owner_episode_id"] is None, f"{label}: root install owner fields are NULL")
            check(install["identity"] == payload["identity"] and install["version"] == payload["version"], f"{label}: install identity/version match")
            check(install["manifest"] == payload["manifest"], f"{label}: install manifest jsonb matches the payload")
            check(install["manifest_digest"] == projection["manifest_digest"], f"{label}: manifest_digest is independently recomputed canonical sha256")
            check(install["contracts"] == payload["contracts"], f"{label}: install contracts jsonb matches the payload")
            check(install["contracts_digest"] == projection["contracts_digest"], f"{label}: contracts_digest is independently recomputed canonical sha256")
            check(install["logical_artifact_id"] == projection["logical_artifact_id"], f"{label}: logical_artifact_id uses the frozen domain-separated sha256")
            check(install["artifact_kind"] == payload["artifact_kind"], f"{label}: artifact_kind is the submitted Q7 value")
            check(install["artifact_bytes_digest"] == payload["artifact_digest"], f"{label}: artifact_bytes_digest equals payload artifact_digest")
            check(install["build_id"] is None, f"{label}: build_id remains NULL before G5")
            check(install["approval_id"] is None and install["attestation_id"] is None, f"{label}: approval and attestation remain NULL")
            check(install["state"] == "installed", f"{label}: install state is installed")
            check(install["created_at_present"] is True and install["updated_at_present"] is True, f"{label}: install timestamps are populated")
            check(install["disposed_at"] is None, f"{label}: install is not disposed")

            scopes = _fetch_dicts(
                cursor,
                """
                SELECT scope_id::text, parent_scope_id::text, realm_overrides, intercept,
                       closed_at, created_at IS NOT NULL AS created_at_present
                FROM v29_cordis.scopes ORDER BY scope_id
                """,
            )
            check(len(scopes) == 1, f"{label}: exactly one scope row exists")
            scope = scopes[0]
            check(scope["scope_id"] == payload["scope"]["id"], f"{label}: root scope id matches the fixture")
            check(scope["parent_scope_id"] is None, f"{label}: root scope has no parent")
            check(scope["realm_overrides"] == {}, f"{label}: root scope realm_overrides is empty")
            check(scope["intercept"] == {}, f"{label}: root scope intercept defaults to empty")
            check(scope["closed_at"] is None and scope["created_at_present"] is True, f"{label}: root scope is open and timestamped")

            fibers = _fetch_dicts(
                cursor,
                """
                SELECT fiber_id::text, install_id::text, owner_fiber_id::text, owner_episode_id::text,
                       scope_id::text, want_on, control_seq, current_episode_id::text,
                       retire_started_at, dispose_requested_at, disposed_at, failure,
                       created_at IS NOT NULL AS created_at_present,
                       updated_at IS NOT NULL AS updated_at_present
                FROM v29_cordis.fibers ORDER BY fiber_id
                """,
            )
            check(len(fibers) == 1, f"{label}: exactly one fiber row exists")
            fiber = fibers[0]
            check(fiber["fiber_id"] == payload["fiber_id"], f"{label}: fiber_id matches the fixture")
            check(fiber["install_id"] == payload["install_id"], f"{label}: fiber is bound to the install")
            check(fiber["scope_id"] == payload["scope"]["id"], f"{label}: fiber is bound to the scope")
            check(fiber["owner_fiber_id"] is None and fiber["owner_episode_id"] is None, f"{label}: ownerless fiber owner fields are NULL")
            check(fiber["want_on"] is False, f"{label}: ownerless fiber starts with want_on=false")
            check(fiber["control_seq"] == 0, f"{label}: ownerless fiber starts with control_seq=0")
            check(fiber["current_episode_id"] is None, f"{label}: ownerless fiber starts without an episode")
            check(fiber["retire_started_at"] is None and fiber["dispose_requested_at"] is None and fiber["disposed_at"] is None, f"{label}: fiber lifecycle tombstones are NULL")
            check(fiber["failure"] is None, f"{label}: fiber failure is NULL")

            effects = _fetch_dicts(
                cursor,
                """
                SELECT effect_id::text, parent_effect_id::text, ordinal, fiber_id::text,
                       episode_id::text, run_id::text, kind, status, input, input_digest,
                       request_actor, claim_owner, attempt, fence,
                       lease_until IS NOT NULL AS lease_until_present,
                       outcome, outcome_digest,
                       created_at IS NOT NULL AS created_at_present,
                       settled_at IS NOT NULL AS settled_at_present
                FROM v29_cordis.effects ORDER BY effect_id
                """,
            )
            check(len(effects) == 1, f"{label}: exactly the command effect exists; no successor effect was fabricated")
            effect = effects[0]
            check(effect["effect_id"] == str(effect_id), f"{label}: command effect id matches the deterministic effect id")
            check(effect["parent_effect_id"] is None and effect["ordinal"] is None, f"{label}: command effect is a root effect")
            check(effect["fiber_id"] == payload["fiber_id"], f"{label}: command effect is bound to the new root fiber")
            check(effect["episode_id"] is None and effect["run_id"] is None, f"{label}: command effect has no episode or run binding")
            check(effect["kind"] == "command_install", f"{label}: command effect kind is command_install")
            check(effect["status"] == "succeeded", f"{label}: command effect succeeded")
            check(effect["input"] == payload, f"{label}: command effect input equals the payload")
            check(effect["input_digest"] == canonical_digest(payload), f"{label}: command effect input_digest is independently recomputed")
            check(effect["request_actor"] == login, f"{label}: command effect actor is the login role")
            check(effect["claim_owner"] is None and effect["lease_until_present"] is False, f"{label}: terminal command effect has no claim lease")
            check(effect["attempt"] == 0 and effect["fence"] == 0, f"{label}: command effect attempt/fence remain zero")
            check(effect["outcome"] == envelope, f"{label}: command effect outcome is the original command envelope without receipt_key")
            check(effect["outcome_digest"] == canonical_digest(envelope), f"{label}: command effect outcome_digest is independently recomputed")
            check(effect["created_at_present"] is True and effect["settled_at_present"] is True, f"{label}: command effect has creation and settlement timestamps")
            check(response["emitted"] == [], f"{label}: root fixture emitted successor list is empty")

            events = _fetch_dicts(
                cursor,
                """
                SELECT event_id::text, global_seq, effect_id::text, entity_type, entity_id::text,
                       entity_seq, event_kind, payload, payload_digest,
                       created_at IS NOT NULL AS created_at_present
                FROM v29_cordis.events ORDER BY global_seq
                """,
            )
            expected_event_payload = {
                "scope_id": payload["scope"]["id"],
                "scope_created": True,
                "fiber_id": payload["fiber_id"],
                "owner_fiber_id": None,
                "owner_episode_id": None,
                "child_contribution_id": None,
            }
            check(len(events) == 1, f"{label}: exactly one install_created event exists")
            event = events[0]
            check(type(uuid.UUID(event["event_id"])) is uuid.UUID, f"{label}: event id is a valid uuid")
            check(event["effect_id"] == str(effect_id), f"{label}: event is bound to the command effect")
            check(event["entity_type"] == "install", f"{label}: event entity_type is install")
            check(event["entity_id"] == payload["install_id"], f"{label}: event entity_id is the install id")
            check(event["event_kind"] == "install_created", f"{label}: event kind is install_created")
            check(event["payload"] == expected_event_payload, f"{label}: install_created payload preserves the frozen shape")
            check(event["payload_digest"] == canonical_digest(expected_event_payload), f"{label}: event payload_digest is independently recomputed")
            check(event["entity_seq"] == 1, f"{label}: first install entity_seq is one-based")
            check(event["global_seq"] == 1, f"{label}: first global_seq is allocated from the fresh singleton")
            check(event["created_at_present"] is True, f"{label}: event timestamp is populated")

            allocator = _fetch_dicts(cursor, "SELECT singleton, next_global_seq FROM v29_cordis.event_allocator")
            check(allocator == [{"singleton": True, "next_global_seq": 2}], f"{label}: event allocator advanced exactly once to next_global_seq=2")

            receipts = _fetch_dicts(
                cursor,
                """
                SELECT principal, request_key, verb,
                       encode(request_canonical_bytes, 'hex') AS request_canonical_hex,
                       request_digest, effect_id::text, response_envelope, request_state,
                       reconcile_attempts, last_reconcile_at,
                       created_at IS NOT NULL AS created_at_present,
                       resolved_at
                FROM v29_cordis.requests ORDER BY principal, request_key
                """,
            )
            check(len(receipts) == 1, f"{label}: exactly one request receipt exists")
            receipt = receipts[0]
            check(receipt["principal"] == str(principal), f"{label}: receipt principal is the md5-derived principal text")
            check(receipt["request_key"] == request_key, f"{label}: receipt key matches the command")
            check(receipt["verb"] == "command_install", f"{label}: receipt verb is command_install")
            check(receipt["request_canonical_hex"] == canonical_json_bytes(payload).hex(), f"{label}: receipt stores canonical payload bytes")
            check(receipt["request_digest"] == canonical_digest(payload), f"{label}: receipt digest is canonical payload sha256")
            check(receipt["effect_id"] == str(effect_id), f"{label}: receipt binds the deterministic effect id")
            check(receipt["response_envelope"] == response, f"{label}: stored receipt response is the first committed response")
            check(receipt["request_state"] == "committed", f"{label}: receipt state is committed")
            check(receipt["reconcile_attempts"] == 0, f"{label}: receipt reconcile attempts remain zero")
            check(receipt["last_reconcile_at"] is None and receipt["resolved_at"] is None, f"{label}: committed receipt has no reconcile or resolution timestamps")
            check(receipt["created_at_present"] is True, f"{label}: receipt timestamp is populated")

            count_row = _fetch_dicts(
                cursor,
                """
                SELECT
                  (SELECT count(*) FROM v29_cordis.episodes) AS episodes,
                  (SELECT count(*) FROM v29_cordis.runs) AS runs,
                  (SELECT count(*) FROM v29_cordis.contributions) AS contributions,
                  (SELECT count(*) FROM v29_cordis.pins) AS pins
                """,
            )[0]
            check(count_row == {"episodes": 0, "runs": 0, "contributions": 0, "pins": 0}, f"{label}: root command creates no episode/run/contribution/pin rows")
    finally:
        connection.rollback()


def _negative_payloads() -> list[tuple[str, dict]]:
    missing = copy.deepcopy(ROOT_INSTALL_PAYLOAD)
    del missing["artifact_kind"]
    null_kind = copy.deepcopy(ROOT_INSTALL_PAYLOAD)
    null_kind["artifact_kind"] = None
    unknown = copy.deepcopy(ROOT_INSTALL_PAYLOAD)
    unknown["artifact_kind"] = "host_process"
    policy = copy.deepcopy(ROOT_INSTALL_PAYLOAD)
    policy["policy_ref"] = "chat_tool"
    overlay = copy.deepcopy(ROOT_INSTALL_PAYLOAD)
    overlay["overlay"] = {"v": 1, "services": {}, "listeners": {}}
    return [
        ("missing_artifact_kind", missing),
        ("null_artifact_kind", null_kind),
        ("unknown_artifact_kind", unknown),
        ("unsupported_policy_ref", policy),
        ("unsupported_overlay", overlay),
    ]


def _check_install_commands(connection, login_connection, login: str, measurements: dict) -> None:
    payload = copy.deepcopy(ROOT_INSTALL_PAYLOAD)
    request_key = ROOT_REQUEST_KEY
    principal = _principal_id(login)
    effect_id = _effect_id_for(principal, "command_install", request_key)
    envelope = _command_envelope(payload, request_key)
    measurements["principal"] = str(principal)
    measurements["effect_id"] = str(effect_id)
    measurements["request_key"] = request_key

    check(str(principal) == str(uuid.UUID(hashlib.md5(login.encode("utf-8")).hexdigest())), "principal independently uses UUID(MD5(login))")
    check(str(effect_id) == str(uuid.UUID(hashlib.sha256(f"{principal}:command_install:{request_key}".encode("utf-8")).hexdigest()[:32])), "effect id independently uses the frozen sha256 formula")

    _check_empty_business_state(connection, "post-migration baseline")

    for label, negative_payload in _negative_payloads():
        negative_key = f"b4/negative/{label}"
        negative_effect = _effect_id_for(principal, "command_install", negative_key)
        negative_envelope = _command_envelope(negative_payload, negative_key)
        _raw, response, _request_bytes = _advance_connection(
            login_connection, negative_effect, negative_envelope, label, commit=True,
        )
        _error_response_checks(response, "invalid_args", label)
        _check_empty_business_state(connection, f"q7/policy/overlay negative {label}")

    wrong_effect = uuid.uuid4()
    _raw, response, _request_bytes = _advance_connection(
        login_connection, wrong_effect, envelope, "wrong effect id", commit=True,
    )
    _error_response_checks(response, "effect_id_conflict", "wrong effect id")
    _check_empty_business_state(connection, "wrong effect id")

    rollback_raw, rollback_response, _request_bytes = _advance_connection(
        login_connection, effect_id, envelope, "rollback probe", commit=False,
    )
    _check_committed_response(rollback_raw, rollback_response, effect_id, "rollback probe")
    login_connection.rollback()
    _check_empty_business_state(connection, "rolled-back valid install")

    committed_raw, committed_response, _request_bytes = _advance_connection(
        login_connection, effect_id, envelope, "real commit", commit=False,
    )
    _check_committed_response(committed_raw, committed_response, effect_id, "real commit")
    login_connection.commit()
    _check_committed_state(
        connection, payload, envelope, committed_response, login, principal,
        effect_id, request_key, "committed install",
    )
    snapshot_before = _capture_snapshot(connection)

    replay_raw, replay_response, _replay_request_bytes = _advance_connection(
        login_connection, effect_id, envelope, "identical replay", commit=False,
    )
    expected_replay = dict(committed_response)
    expected_replay["disposition"] = "replay"
    check(replay_response == expected_replay, f"identical replay: expected committed fields with derived replay disposition {expected_replay!r}, got {replay_response!r}")
    check(replay_raw == canonical_json_bytes(expected_replay), "identical replay: response bytes are canonical replay bytes")
    login_connection.commit()
    snapshot_after_replay = _capture_snapshot(connection)
    check(
        snapshot_after_replay == snapshot_before,
        f"identical replay changed persisted state; snapshot sections differ: {_snapshot_diff(snapshot_before, snapshot_after_replay)}",
    )

    conflict_payload = copy.deepcopy(payload)
    conflict_payload["artifact_digest"] = "b" * 64
    conflict_envelope = _command_envelope(conflict_payload, request_key)
    _conflict_raw, conflict_response, _conflict_request_bytes = _advance_connection(
        login_connection, effect_id, conflict_envelope, "same-key different-bytes", commit=True,
    )
    _error_response_checks(conflict_response, "request_conflict", "same-key different-bytes")
    snapshot_after_conflict = _capture_snapshot(connection)
    check(
        snapshot_after_conflict == snapshot_before,
        f"request_conflict changed persisted state; snapshot sections differ: {_snapshot_diff(snapshot_before, snapshot_after_conflict)}",
    )

    populated_payload = _populated_closure_payload()
    populated_effect = _effect_id_for(principal, "command_install", POPULATED_REQUEST_KEY)
    populated_envelope = _command_envelope(populated_payload, POPULATED_REQUEST_KEY)
    _populated_raw, populated_response, _populated_request_bytes = _advance_connection(
        login_connection, populated_effect, populated_envelope, "populated closure unique root", commit=True,
    )
    _error_response_checks(populated_response, "invalid_args", "populated closure unique root")
    check(
        populated_response.get("error", {}).get("detail", {}).get("reason") == "unique_root",
        f"populated closure unique root: expected detail.reason=unique_root, got {populated_response!r}",
    )
    snapshot_after_populated = _capture_snapshot(connection)
    check(
        snapshot_after_populated == snapshot_before,
        f"populated-closure rejection changed persisted state; snapshot sections differ: {_snapshot_diff(snapshot_before, snapshot_after_populated)}",
    )
    measurements["snapshot_sections"] = sorted(snapshot_before)


def check_live_prerequisites() -> dict:
    import v29.migrations as migrations

    measurements: dict[str, object] = {}
    with _scratch_root_with_usable_socket(migrations):
        with migrations.ScratchCluster.create(str(uuid.uuid4()), "b41-install-prereq") as cluster:
            connection = cluster.connect()
            login_connection = None
            try:
                version, version_num = migrations._check_server_version(connection)
                connection.rollback()
                check(version_num == 180004, "scratch server is PostgreSQL 18.4")
                measurements["postgresql_version"] = version
                measurements["postgresql_version_num"] = version_num

                registry = migrations._load_step_registry(profile="g2")
                applied = migrations._apply_registered_steps(connection, registry)
                check(applied == [1, 2, 3, 4, 5, 7], "G2 chain applies exactly 1..5+7")
                measurements["applied"] = ",".join(str(item) for item in applied)

                with connection.cursor() as cursor:
                    cursor.execute(
                        """
                        SELECT r.rolname, r.rolcanlogin, r.rolinherit, r.rolsuper,
                               r.rolcreatedb, r.rolcreaterole, r.rolreplication,
                               r.rolbypassrls,
                               (SELECT count(*) FROM pg_auth_members am WHERE am.member = r.oid)
                        FROM pg_roles r
                        WHERE r.rolname = ANY(%s)
                        ORDER BY r.rolname
                        """,
                        (list(FIXED_ROLES),),
                    )
                    rows = cursor.fetchall()
                    check(len(rows) == 5, "exactly five fixed authorization roles exist")
                    check(
                        all(
                            row[1] is False
                            and row[3] is False
                            and row[4] is False
                            and row[5] is False
                            and row[6] is False
                            and row[7] is False
                            and row[8] == 0
                            for row in rows
                        ),
                        "fixed roles are NOLOGIN, unprivileged and themselves memberless",
                    )
                    measurements["fixed_roles"] = rows

                    cursor.execute("SELECT v29_cordis.role_family()")
                    role_family = cursor.fetchone()[0]
                    measurements["role_family"] = role_family
                    check(role_family == "v29", "role_family resolves the fixed v29 role family for the real login path")

                    cursor.execute(
                        """
                        SELECT has_schema_privilege('v29_loader_admin', 'v29_cordis', 'USAGE'),
                               has_function_privilege('v29_loader_admin', 'v29_cordis.advance(uuid,bytea)', 'EXECUTE')
                        """
                    )
                    loader_schema_usage, loader_advance_execute = cursor.fetchone()
                    check(loader_schema_usage is True, "v29_loader_admin has schema USAGE from the G1 grants")
                    check(loader_advance_execute is True, "v29_loader_admin can execute advance(uuid,bytea)")
                    measurements["loader_schema_usage"] = loader_schema_usage
                    measurements["loader_advance_execute"] = loader_advance_execute

                    payload_json = _json_text(ROOT_INSTALL_PAYLOAD)
                    cursor.execute(
                        """
                        SELECT v29_cordis.scope_shape_valid(%s::jsonb),
                               v29_cordis.owner_shape_valid(%s::jsonb),
                               v29_cordis.manifest_shape_valid(%s::jsonb, %s::jsonb),
                               v29_cordis.contracts_valid(%s::jsonb),
                               v29_cordis.install_payload_valid(%s::jsonb)
                        """,
                        (
                            _json_text(ROOT_INSTALL_PAYLOAD["scope"]),
                            _json_text(ROOT_INSTALL_PAYLOAD["owner"]),
                            _json_text(ROOT_INSTALL_PAYLOAD["manifest"]),
                            _json_text(ROOT_INSTALL_PAYLOAD["contracts"]),
                            _json_text(ROOT_INSTALL_PAYLOAD["contracts"]),
                            payload_json,
                        ),
                    )
                    scope_valid, owner_valid, manifest_valid, contracts_valid, payload_valid_current = cursor.fetchone()
                    check(scope_valid is True, "root fixture scope satisfies scope_shape_valid")
                    check(owner_valid is True, "root fixture owner satisfies owner_shape_valid")
                    check(manifest_valid is True, "root fixture manifest satisfies manifest_shape_valid")
                    check(contracts_valid is True, "root fixture contracts satisfy contracts_valid")
                    check(payload_valid_current is True, "install payload validator accepts the frozen Q7 root fixture")
                    measurements["install_payload_valid_current"] = payload_valid_current

                    login = "v29c_" + uuid.uuid4().hex[:20]
                    cursor.execute(
                        migrations._STATIC_SQL(
                            "CREATE ROLE {} LOGIN INHERIT NOSUPERUSER NOCREATEDB "
                            "NOCREATEROLE NOREPLICATION NOBYPASSRLS"
                        ).format(migrations._STATIC_IDENT(login))
                    )
                    cursor.execute(migrations._STATIC_SQL("GRANT v29_loader_admin TO {}").format(migrations._STATIC_IDENT(login)))
                connection.commit()

                manifest = migrations._load_g2_guarded_ddl_manifest()
                measurements["step7_inventory"] = _check_step7_inventory(connection, manifest)

                with connection.cursor() as cursor:
                    cursor.execute(
                        """
                        SELECT rolcanlogin, rolinherit, rolsuper, rolcreatedb,
                               rolcreaterole, rolreplication, rolbypassrls
                        FROM pg_roles WHERE rolname = %s
                        """,
                        (login,),
                    )
                    login_attrs = cursor.fetchone()
                    check(login_attrs == (True, True, False, False, False, False, False), "scratch login has LOGIN+INHERIT and no privileged attributes")
                    cursor.execute(
                        """
                        SELECT count(*), coalesce(max(group_role.rolname), '')
                        FROM pg_auth_members membership
                        JOIN pg_roles login_role ON login_role.oid = membership.member
                        JOIN pg_roles group_role ON group_role.oid = membership.roleid
                        WHERE login_role.rolname = %s
                        """,
                        (login,),
                    )
                    membership_count, membership_name = cursor.fetchone()
                    check(membership_count == 1, "scratch login has exactly one membership")
                    check(membership_name == "v29_loader_admin", "the single membership is v29_loader_admin")
                    measurements["login"] = login
                    measurements["membership_count"] = membership_count
                    measurements["membership_name"] = membership_name
                connection.rollback()

                login_connection = _connect_as_login(cluster, login, migrations)
                with login_connection.cursor() as login_cursor:
                    login_cursor.execute(
                        """
                        SELECT session_user,
                               pg_has_role(session_user, 'v29_loader_admin', 'USAGE'),
                               has_schema_privilege(session_user, 'v29_cordis', 'USAGE'),
                               has_function_privilege(session_user, 'v29_cordis.advance(uuid,bytea)', 'EXECUTE')
                        """
                    )
                    session_user, has_loader_role, login_schema_usage, login_advance_execute = login_cursor.fetchone()
                    check(session_user == login, "second connection authenticates as the scratch login role")
                    check(has_loader_role is True, "pg_has_role recognizes the loader-admin membership")
                    check(login_schema_usage is True, "scratch login inherits schema USAGE")
                    check(login_advance_execute is True, "scratch login can execute advance(uuid,bytea)")
                    measurements["session_user"] = session_user
                    measurements["pg_has_role_loader_admin"] = has_loader_role
                    measurements["login_schema_usage"] = login_schema_usage
                    measurements["login_advance_execute"] = login_advance_execute
                login_connection.rollback()
                _check_login_execute_surface(login_connection, manifest, measurements)

                with connection.cursor() as cursor:
                    cursor.execute(
                        "SELECT v29_cordis.role_allowed(%s, 'command', 'command_install', 'admit_and_apply')",
                        (login,),
                    )
                    role_allowed = cursor.fetchone()[0]
                    measurements["role_allowed"] = role_allowed
                    check(role_allowed is True, "role_allowed accepts the one-membership loader-admin login")
                connection.rollback()

                _check_install_commands(connection, login_connection, login, measurements)
            finally:
                if login_connection is not None:
                    login_connection.close()
                connection.close()
    return measurements


def print_measurements(measurements: dict) -> None:
    rows = measurements["fixed_roles"]
    inherit_flags = ",".join(f"{row[0]}:{_bool_text(row[2])}" for row in rows)
    print(f"b42_prereq fixed_roles={len(rows)} rolinherit={inherit_flags}")
    print(
        "b42_prereq authorization"
        f" role_family={measurements['role_family'] if measurements['role_family'] is not None else 'null'}"
        f" role_allowed={_bool_text(measurements['role_allowed'])}"
        f" loader_schema_usage={_bool_text(measurements['loader_schema_usage'])}"
        f" loader_advance_execute={_bool_text(measurements['loader_advance_execute'])}"
        f" login_schema_usage={_bool_text(measurements['login_schema_usage'])}"
        f" login_advance_execute={_bool_text(measurements['login_advance_execute'])}"
        f" private_helpers_executable={measurements['login_step7_private_executable_count']}"
    )
    print(
        "b42_prereq login"
        f" session_user={measurements['session_user']}"
        f" memberships={measurements['membership_count']}"
        f" membership={measurements['membership_name']}"
        f" pg_has_role={_bool_text(measurements['pg_has_role_loader_admin'])}"
        f" principal={measurements['principal']}"
        f" effect_id={measurements['effect_id']}"
    )
    print(
        "b42_prereq root_fixture"
        " scope_mode=root owner=null artifact_kind=process_invoke"
        " manifest=empty contracts=empty policy_ref=null overlay=empty"
        f" canonical_sha256={ROOT_INSTALL_CANONICAL_SHA256}"
        f" logical_artifact_id={ROOT_INSTALL_LOGICAL_ARTIFACT_ID}"
        f" install_payload_valid_current={_bool_text(measurements['install_payload_valid_current'])}"
    )
    inventory = measurements["step7_inventory"]
    print(
        "b42_inventory"
        f" rows={inventory['rows']}"
        f" security_definer={inventory['security_definer_rows']}"
        f" public_execute={inventory['public_execute_rows']}"
        f" loader_execute={inventory['loader_execute_rows']}"
    )
    print(
        "b42_runtime"
        f" postgres_version_num={measurements['postgresql_version_num']}"
        f" applied={measurements['applied']}"
        f" snapshot_sections={','.join(measurements['snapshot_sections'])}"
    )


def _postgresql_runtime_present(migrations) -> bool:
    source = migrations.PGINSTALL_SOURCE
    return source.is_dir() and all((source / "bin" / name).is_file() for name in ("initdb", "postgres", "pg_ctl", "createdb"))


def main() -> int:
    import v29.migrations as migrations

    check_static_fixture()
    if not _postgresql_runtime_present(migrations):
        print("[not_run] v29 g2 root command_install commit/replay; reason=postgresql_18_unavailable; vectors_pass=0")
        return 0
    try:
        measurements = check_live_prerequisites()
    except migrations.PostgreSQLUnavailable as exc:
        detail = str(exc).splitlines()[0] if str(exc) else "unknown"
        print(f"[not_run] v29 g2 root command_install commit/replay; reason=postgresql_18_unavailable; detail={detail}; vectors_pass=0")
        return 0
    except migrations.psycopg2.Error as exc:
        sqlstate = exc.pgcode or "n/a"
        context = getattr(exc.diag, "context", None) or "n/a"
        first_line = str(exc).splitlines()[0] if str(exc) else "unknown PostgreSQL error"
        raise AssertionError(f"unexpected PostgreSQL exception sqlstate={sqlstate} context={context}: {first_line}") from exc
    print_measurements(measurements)
    print(f"[passed] v29 g2 root command_install commit/replay; cases={CASES}; vectors_pass=0")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
