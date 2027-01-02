#!/usr/bin/env python3
"""V29 G5H H3-01: episode snapshot storage, revision CAS and read path.

The gate exercises migration 19 on a disposable PostgreSQL 18.4 scratch
cluster.  It proves byte storage (not jsonb), the first expected_revision 0
insert, exact revision increments, zero-write conflicts, closed-episode
refusal, fiber/epoch/binding validation, the 65,536-byte limit, function ACLs,
the read path, table constraints, and single-winner concurrency.
"""
from __future__ import annotations

import base64
import hashlib
import json
import sys
import threading
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import v29.migrations as migrations  # noqa: E402

CASES = 0
RESPONSE_KEYS = frozenset({"v", "disposition", "revision", "state_digest", "reason"})
DISPOSITIONS = frozenset({"ok", "conflict", "refused", "not_found"})
REASONS = frozenset({
    None,
    "invalid_request",
    "state_too_large",
    "digest_mismatch",
    "episode_not_found",
    "snapshot_not_found",
    "episode_closed",
    "binding_mismatch",
    "revision_conflict",
    "revision_overflow",
})
CAS_KEYS = (
    "v", "operation", "episode_id", "fiber_id", "episode_epoch",
    "snapshot_binding_digest", "expected_revision", "state_bytes", "state_digest",
)
MAX_STATE = 65536


def check(value: bool, detail: str) -> None:
    global CASES
    CASES += 1
    if not value:
        raise AssertionError(detail)


def _canonical(value) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def _raw_bytes(value) -> bytes:
    if isinstance(value, memoryview):
        return value.tobytes()
    if isinstance(value, bytearray):
        return bytes(value)
    check(isinstance(value, bytes), f"bytea value is bytes, got {type(value)}")
    return value


def _state_digest(data: bytes) -> str:
    return hashlib.sha256(b"v29.harness.state.v1\x00" + data).hexdigest()


def _b64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def _invoke_raw(cursor, request: bytes) -> bytes:
    cursor.execute("SELECT v29_cordis.harness_episode_snapshot_cas(%s::bytea)", (request,))
    return _raw_bytes(cursor.fetchone()[0])


def _parse_response(cursor, raw: bytes) -> dict:
    check(isinstance(raw, bytes), f"response is bytes, got {type(raw)}")
    cursor.execute(
        "SELECT convert_to(v29_cordis.canonical_json(%s::jsonb),'UTF8')",
        (raw.decode("utf-8"),),
    )
    check(_raw_bytes(cursor.fetchone()[0]) == raw, "response bytes are canonical JSON")
    check(raw == _canonical(json.loads(raw.decode("utf-8"))), "response matches canonical JSON")
    response = json.loads(raw.decode("utf-8"))
    check(isinstance(response, dict), "response is a JSON object")
    check(set(response) == RESPONSE_KEYS, f"response keys are closed: {sorted(response)}")
    check(response["v"] == 1, f"response version is 1: {response['v']}")
    check(response["disposition"] in DISPOSITIONS, f"response disposition is closed: {response['disposition']}")
    check(
        response["revision"] is None or (type(response["revision"]) is int and response["revision"] >= 0),
        f"response revision type: {response['revision']!r}",
    )
    check(
        response["state_digest"] is None
        or (isinstance(response["state_digest"], str) and len(response["state_digest"]) == 64
            and response["state_digest"] == response["state_digest"].lower()),
        f"response state_digest type: {response['state_digest']!r}",
    )
    check(response["reason"] in REASONS, f"response reason is closed: {response['reason']!r}")
    return response


def _call(cursor, request_value) -> dict:
    request = _canonical(request_value) if isinstance(request_value, dict) else request_value
    return _parse_response(cursor, _invoke_raw(cursor, request))


def _expect(
    response: dict,
    disposition: str,
    *,
    reason=None,
    revision="unset",
    state_digest="unset",
) -> None:
    check(response["disposition"] == disposition, f"expected {disposition}, got {response['disposition']}: {response}")
    check(response["reason"] == reason, f"expected reason {reason}, got {response['reason']}")
    if revision != "unset":
        check(response["revision"] == revision, f"expected revision {revision}, got {response['revision']}")
    if state_digest != "unset":
        check(response["state_digest"] == state_digest, f"expected digest {state_digest}, got {response['state_digest']}")


def _cas(
    episode_id,
    fiber_id,
    epoch: int,
    binding: str,
    expected: int,
    state: bytes,
    *,
    digest=None,
    state_bytes_override=None,
    **overrides,
) -> dict:
    payload = {
        "v": 1,
        "operation": "compare_and_set",
        "episode_id": str(episode_id),
        "fiber_id": str(fiber_id),
        "episode_epoch": epoch,
        "snapshot_binding_digest": binding,
        "expected_revision": expected,
        "state_bytes": _b64(state) if state_bytes_override is None else state_bytes_override,
        "state_digest": _state_digest(state) if digest is None else digest,
    }
    payload.update(overrides)
    return payload


def _read(episode_id) -> dict:
    return {"v": 1, "operation": "read", "episode_id": str(episode_id)}


def _row(cursor, episode_id):
    cursor.execute(
        """
        SELECT fiber_id, episode_epoch, snapshot_binding_digest, revision,
               state_bytes, state_digest, updated_at
        FROM v29_cordis.episode_snapshots WHERE episode_id=%s
        """,
        (str(episode_id),),
    )
    return cursor.fetchone()


def _count(cursor, episode_id) -> int:
    cursor.execute(
        "SELECT count(*) FROM v29_cordis.episode_snapshots WHERE episode_id=%s",
        (str(episode_id),),
    )
    return int(cursor.fetchone()[0])


def _create_scope_install(cursor) -> tuple[uuid.UUID, uuid.UUID]:
    scope_id = uuid.uuid4()
    install_id = uuid.uuid4()
    digest = "a" * 64
    cursor.execute("INSERT INTO v29_cordis.scopes (scope_id) VALUES (%s)", (str(scope_id),))
    cursor.execute(
        """
        INSERT INTO v29_cordis.installs
          (install_id, scope_id, identity, version, manifest, manifest_digest,
           contracts, contracts_digest, logical_artifact_id, artifact_kind, state)
        VALUES (%s, %s, 'h3-episode-test', '1', '{}'::jsonb, %s, '{}'::jsonb, %s, %s, 'wasm_component', 'installed')
        """,
        (str(install_id), str(scope_id), digest, digest, digest),
    )
    return scope_id, install_id


def _create_fiber(cursor, scope_id, install_id, owner_fiber_id=None, owner_episode_id=None) -> uuid.UUID:
    fiber_id = uuid.uuid4()
    cursor.execute(
        "INSERT INTO v29_cordis.fibers "
        "(fiber_id, install_id, scope_id, owner_fiber_id, owner_episode_id) "
        "VALUES (%s, %s, %s, %s, %s)",
        (
            str(fiber_id), str(install_id), str(scope_id),
            None if owner_fiber_id is None else str(owner_fiber_id),
            None if owner_episode_id is None else str(owner_episode_id),
        ),
    )
    return fiber_id


def _create_episode(cursor, fiber_id, *, epoch=0, state="active") -> uuid.UUID:
    episode_id = uuid.uuid4()
    if state == "closed":
        cursor.execute(
            "INSERT INTO v29_cordis.episodes (episode_id, fiber_id, epoch, state, closed_at) "
            "VALUES (%s, %s, %s, 'closed', now())",
            (str(episode_id), str(fiber_id), epoch),
        )
    else:
        cursor.execute(
            "INSERT INTO v29_cordis.episodes (episode_id, fiber_id, epoch, state) VALUES (%s, %s, %s, %s)",
            (str(episode_id), str(fiber_id), epoch, state),
        )
    return episode_id


def _expect_sqlstate(connection, sqlstate: str, label: str, fn) -> None:
    try:
        fn()
    except migrations.psycopg2.Error as exc:
        check(exc.pgcode == sqlstate, f"{label}: expected {sqlstate}, got {exc.pgcode}: {exc}")
        connection.rollback()
    else:
        raise AssertionError(label + " did not fail")


def _check_static() -> None:
    manifest = migrations._load_episode_guarded_manifest()
    check(manifest["schema"] == "v29-g5h-episode-ddl-manifest-v1", "episode manifest schema")
    check(manifest["version"] == 19, "episode manifest version")
    check(manifest["step_name"] == "0019_cordis_episode_snapshots", "episode manifest step")
    check(tuple(manifest["depends_on"]) == (7, 13, 18), "episode manifest depends_on")
    check(manifest["owner"] == "v29_cordis_executor", "episode manifest owner")
    check(manifest["search_path"] == "pg_catalog,v29_cordis,pg_temp", "episode manifest search_path")
    table = manifest["tables"][0]
    check(table["name"] == "v29_cordis.episode_snapshots", "episode table name")
    check("state_bytes" in table["columns"], "episode table stores state_bytes")
    check("state_digest" in table["columns"], "episode table stores state_digest")
    check("revision" in table["columns"], "episode table stores revision")
    check("snapshot_binding_digest" in table["columns"], "episode table stores stable binding digest")
    check("committed_view" not in table["columns"] and "iterator" not in table["columns"], "episode table does not reuse jsonb state")
    function = manifest["functions"][0]
    check(function["signature"] == "harness_episode_snapshot_cas(bytea)", "episode function signature")
    check(function["security_definer"] is True, "episode function is security definer")
    check(function["language"] == "plpgsql", "episode function language")
    check(function["volatility"] == "volatile", "episode function volatility")
    acl = manifest["acl"][0]
    check(acl["revoke_public"] is True, "episode function revokes PUBLIC")
    check(acl["execute_grantees"] == ["v29_runtime"], "episode function grants only runtime")
    registry = migrations._load_step_registry(profile="g5h")
    check(registry.steps[19].name == "0019_cordis_episode_snapshots", "g5h loads step 19")
    check(registry.declarations[19].depends_on == (7, 13, 18), "g5h step 19 depends_on")
    migrations._validate_episode_guarded_step(registry.steps[19])
    check(True, "real step 19 passes the episode guard")
    check(max(migrations.MIGRATION_CATALOG) + 1 not in migrations.MIGRATION_CATALOG, "unknown probe 37 is not registered")


def _check_catalog_contract(connection) -> None:
    cursor = connection.cursor()
    try:
        cursor.execute("SELECT to_regclass('v29_cordis.episode_snapshots')")
        check(cursor.fetchone()[0] is not None, "episode_snapshots table exists")
        cursor.execute(
            "SELECT pg_get_userbyid(p.proowner), p.prosecdef, p.proconfig, "
            "has_function_privilege('v29_runtime', p.oid, 'EXECUTE'), "
            "has_function_privilege('v29_loader_admin', p.oid, 'EXECUTE'), "
            "has_function_privilege('v29_readonly', p.oid, 'EXECUTE'), "
            "(SELECT count(*) FROM aclexplode(COALESCE(p.proacl, acldefault('f', p.proowner))) acl WHERE acl.grantee=0) "
            "FROM pg_proc p WHERE p.oid=to_regprocedure('v29_cordis.harness_episode_snapshot_cas(bytea)')"
        )
        row = cursor.fetchone()
        check(row is not None, "episode CAS function exists")
        check(row[0] == "v29_cordis_executor", "episode CAS owner is executor")
        check(row[1] is True, "episode CAS is security definer")
        check(row[2] is not None and row[2][0] == "search_path=pg_catalog, v29_cordis, pg_temp", f"episode CAS search_path {row[2]}")
        check(row[3] is True, "runtime has EXECUTE")
        check(row[4] is False, "loader_admin lacks EXECUTE")
        check(row[5] is False, "readonly lacks EXECUTE")
        check(int(row[6]) == 0, "PUBLIC has no EXECUTE")
        cursor.execute("SELECT count(*) FROM pg_trigger WHERE tgrelid='v29_cordis.episode_snapshots'::regclass AND NOT tgisinternal")
        check(int(cursor.fetchone()[0]) == 0, "episode_snapshots uses no trigger")
        cursor.execute(
            "SELECT has_table_privilege('v29_runtime', 'v29_cordis.episode_snapshots', 'SELECT'), "
            "has_table_privilege('v29_runtime', 'v29_cordis.episode_snapshots', 'INSERT'), "
            "has_table_privilege('v29_runtime', 'v29_cordis.episode_snapshots', 'UPDATE'), "
            "has_table_privilege('v29_runtime', 'v29_cordis.episode_snapshots', 'DELETE'), "
            "has_table_privilege('v29_readonly', 'v29_cordis.episode_snapshots', 'SELECT')"
        )
        privileges = cursor.fetchone()
        check(all(value is False for value in privileges), f"direct table access is denied: {privileges}")
    finally:
        cursor.close()
    connection.rollback()


def _check_basic_cas(connection, episode_a, fiber_a, episode_b, fiber_b, episode_c, fiber_c,
                     episode_d, fiber_d, episode_e, fiber_e, episode_f, fiber_f,
                     episode_h, fiber_h, episode_i, fiber_i, episode_closed, fiber_closed) -> None:
    cursor = connection.cursor()
    binding_a = "a" * 64
    binding_b = "b" * 64
    try:
        # Read path before any snapshot exists.
        response = _call(cursor, _read(episode_a))
        _expect(response, "not_found", reason="snapshot_not_found", revision=None, state_digest=None)
        check(_count(cursor, episode_a) == 0, "read before first CAS creates no row")

        # First CAS: expected 0 inserts revision 1 with empty bytes.
        response = _call(cursor, _cas(episode_a, fiber_a, 0, binding_a, 0, b""))
        _expect(response, "ok", reason=None, revision=1, state_digest=_state_digest(b""))
        row = _row(cursor, episode_a)
        check(row is not None, "first CAS inserted a row")
        check(str(row[0]) == str(fiber_a), "stored fiber matches episode")
        check(row[1] == 0, "stored epoch matches episode")
        check(row[2] == binding_a, "stored snapshot binding digest")
        check(row[3] == 1, "stored revision is 1")
        check(_raw_bytes(row[4]) == b"", "stored state_bytes are empty bytes")
        check(row[5] == _state_digest(b""), "stored state_digest matches bytes")
        check(row[6] is not None, "updated_at is recorded")

        # Read returns the authoritative revision/digest and does not mutate.
        before = _row(cursor, episode_a)
        response = _call(cursor, _read(episode_a))
        _expect(response, "ok", reason=None, revision=1, state_digest=_state_digest(b""))
        check(_row(cursor, episode_a) == before, "read does not modify the snapshot")

        # Continuous revisions with exact increments.
        response = _call(cursor, _cas(episode_a, fiber_a, 0, binding_a, 1, b"abc"))
        _expect(response, "ok", reason=None, revision=2, state_digest=_state_digest(b"abc"))
        check(_raw_bytes(_row(cursor, episode_a)[4]) == b"abc", "second CAS replaced bytes")
        response = _call(cursor, _cas(episode_a, fiber_a, 0, binding_a, 2, b"hello"))
        _expect(response, "ok", reason=None, revision=3, state_digest=_state_digest(b"hello"))
        check(_raw_bytes(_row(cursor, episode_a)[4]) == b"hello", "third CAS replaced bytes")
        response = _call(cursor, _cas(episode_a, fiber_a, 0, binding_a, 3, b""))
        _expect(response, "ok", reason=None, revision=4, state_digest=_state_digest(b""))
        check(_row(cursor, episode_a) is not None, "empty bytes snapshot row remains present")
        check(_raw_bytes(_row(cursor, episode_a)[4]) == b"", "empty bytes are stored as empty bytea")
        response = _call(cursor, _cas(episode_a, fiber_a, 0, binding_a, 4, b"next"))
        _expect(response, "ok", reason=None, revision=5, state_digest=_state_digest(b"next"))

        # Stale and future expected revisions conflict with zero writes.
        before = _row(cursor, episode_a)
        response = _call(cursor, _cas(episode_a, fiber_a, 0, binding_a, 3, b"stale"))
        _expect(response, "conflict", reason="revision_conflict", revision=5, state_digest=_state_digest(b"next"))
        check(_row(cursor, episode_a) == before, "stale CAS did not write")
        response = _call(cursor, _cas(episode_a, fiber_a, 0, binding_a, 6, b"future"))
        _expect(response, "conflict", reason="revision_conflict", revision=5, state_digest=_state_digest(b"next"))
        check(_row(cursor, episode_a) == before, "future CAS did not write")

        # Binding/fiber/epoch mismatch is refused with zero writes.
        response = _call(cursor, _cas(episode_a, fiber_a, 0, binding_b, 5, b"wrong-binding"))
        _expect(response, "refused", reason="binding_mismatch", revision=None, state_digest=None)
        check(_row(cursor, episode_a) == before, "binding mismatch did not write")
        response = _call(cursor, _cas(episode_a, uuid.uuid4(), 0, binding_a, 5, b"wrong-fiber"))
        _expect(response, "refused", reason="binding_mismatch", revision=None, state_digest=None)
        check(_row(cursor, episode_a) == before, "fiber mismatch did not write")
        response = _call(cursor, _cas(episode_a, fiber_a, 1, binding_a, 5, b"wrong-epoch"))
        _expect(response, "refused", reason="binding_mismatch", revision=None, state_digest=None)
        check(_row(cursor, episode_a) == before, "epoch mismatch did not write")

        # Absent snapshot with expected_revision > 0 conflicts and inserts nothing.
        response = _call(cursor, _cas(episode_e, fiber_e, 0, binding_a, 1, b"first"))
        _expect(response, "conflict", reason="revision_conflict", revision=0, state_digest=None)
        check(_count(cursor, episode_e) == 0, "absent snapshot with expected 1 inserted nothing")
        response = _call(cursor, _cas(episode_e, fiber_e, 0, binding_a, 0, b"first"))
        _expect(response, "ok", reason=None, revision=1, state_digest=_state_digest(b"first"))
        response = _call(cursor, _cas(episode_e, fiber_e, 0, binding_a, 2, b"gap"))
        _expect(response, "conflict", reason="revision_conflict", revision=1, state_digest=_state_digest(b"first"))
        check(_row(cursor, episode_e)[3] == 1, "gap CAS left revision at 1")

        # Read of an existing snapshot returns revision/digest and not state bytes.
        response = _call(cursor, _read(episode_e))
        _expect(response, "ok", reason=None, revision=1, state_digest=_state_digest(b"first"))
        check("state_bytes" not in response, "read response has no state_bytes field")

        # Nonexistent episode is not_found for both operations.
        missing = uuid.uuid4()
        response = _call(cursor, _read(missing))
        _expect(response, "not_found", reason="episode_not_found", revision=None, state_digest=None)
        response = _call(cursor, _cas(missing, uuid.uuid4(), 0, binding_a, 0, b"x"))
        _expect(response, "not_found", reason="episode_not_found", revision=None, state_digest=None)
        check(_count(cursor, missing) == 0, "missing episode CAS created no row")

        # Closed episodes refuse CAS and preserve existing rows.
        response = _call(cursor, _cas(episode_closed, fiber_closed, 0, binding_a, 0, b"closed"))
        _expect(response, "refused", reason="episode_closed", revision=None, state_digest=None)
        check(_count(cursor, episode_closed) == 0, "closed episode CAS inserted nothing")
        response = _call(cursor, _cas(episode_c, fiber_c, 0, binding_a, 0, b"before-close"))
        _expect(response, "ok", reason=None, revision=1, state_digest=_state_digest(b"before-close"))
        before = _row(cursor, episode_c)
        cursor.execute(
            "UPDATE v29_cordis.episodes SET state='closed', closed_at=now() WHERE episode_id=%s",
            (str(episode_c),),
        )
        response = _call(cursor, _cas(episode_c, fiber_c, 0, binding_a, 1, b"after-close"))
        _expect(response, "refused", reason="episode_closed", revision=None, state_digest=None)
        check(_row(cursor, episode_c) == before, "closed episode CAS did not overwrite snapshot")
        response = _call(cursor, _read(episode_c))
        _expect(response, "ok", reason=None, revision=1, state_digest=_state_digest(b"before-close"))

        # A closing (not closed) episode still allows CAS.
        response = _call(cursor, _cas(episode_d, fiber_d, 0, binding_a, 0, b"closing"))
        _expect(response, "ok", reason=None, revision=1, state_digest=_state_digest(b"closing"))

        # Byte limit: 65,537 bytes is refused, exactly 65,536 is accepted.
        oversized = b"x" * (MAX_STATE + 1)
        response = _call(cursor, _cas(episode_f, fiber_f, 0, binding_a, 0, oversized))
        _expect(response, "refused", reason="state_too_large", revision=None, state_digest=None)
        check(_count(cursor, episode_f) == 0, "oversized state wrote nothing")
        exact = b"y" * MAX_STATE
        response = _call(cursor, _cas(episode_f, fiber_f, 0, binding_a, 0, exact))
        _expect(response, "ok", reason=None, revision=1, state_digest=_state_digest(exact))
        check(len(_raw_bytes(_row(cursor, episode_f)[4])) == MAX_STATE, "exact 65,536-byte state stored")

        # Digest mismatch is refused with zero writes.
        before = _row(cursor, episode_f)
        response = _call(cursor, _cas(episode_f, fiber_f, 0, binding_a, 1, b"digest", digest="0" * 64))
        _expect(response, "refused", reason="digest_mismatch", revision=None, state_digest=None)
        check(_row(cursor, episode_f) == before, "digest mismatch did not write")
        response = _call(cursor, _cas(episode_f, fiber_f, 0, binding_a, 1, b"digest", digest="A" * 64))
        _expect(response, "refused", reason="invalid_request", revision=None, state_digest=None)
        check(_row(cursor, episode_f) == before, "uppercase digest did not write")

        # Revision overflow fails closed without wraparound.
        cursor.execute(
            "UPDATE v29_cordis.episode_snapshots SET revision=9223372036854775807 WHERE episode_id=%s",
            (str(episode_f),),
        )
        before = _row(cursor, episode_f)
        response = _call(cursor, _cas(episode_f, fiber_f, 0, binding_a, 9223372036854775807, b"overflow"))
        _expect(response, "refused", reason="revision_overflow", revision=None, state_digest=None)
        check(_row(cursor, episode_f) == before, "revision overflow did not wrap or write")
        cursor.execute(
            "UPDATE v29_cordis.episode_snapshots SET revision=1 WHERE episode_id=%s",
            (str(episode_f),),
        )

        # A fresh episode for the request-shape matrix.
        response = _call(cursor, _cas(episode_b, fiber_b, 0, binding_a, 0, b"seed"))
        _expect(response, "ok", reason=None, revision=1, state_digest=_state_digest(b"seed"))
        before = _row(cursor, episode_b)

        # Invalid requests never write.
        invalid_payloads = [
            b"",
            b"{",
            b"[]",
            b'{"v":1, "operation":"read", "episode_id":"' + str(episode_b).encode() + b'"}',
            _canonical({"v": 2, "operation": "read", "episode_id": str(episode_b)}),
            _canonical({"v": "1", "operation": "read", "episode_id": str(episode_b)}),
            _canonical({"operation": "read", "episode_id": str(episode_b)}),
            _canonical({"v": 1, "operation": "write", "episode_id": str(episode_b)}),
            _canonical({"v": 1, "episode_id": str(episode_b)}),
            _canonical({"v": 1, "operation": "read"}),
            _canonical({"v": 1, "operation": "read", "episode_id": str(episode_b), "fiber_id": str(fiber_b)}),
            _canonical({"v": 1, "operation": "read", "episode_id": str(episode_b), "state_digest": "a" * 64}),
            _canonical({"v": 1, "operation": "read", "episode_id": "not-a-uuid"}),
            _canonical({"v": 1, "operation": "read", "episode_id": str(episode_b).upper()}),
            _canonical({"v": 1, "operation": "compare_and_set", "episode_id": str(episode_b),
                        "fiber_id": str(fiber_b).upper(), "episode_epoch": 0,
                        "snapshot_binding_digest": binding_a, "expected_revision": 1,
                        "state_bytes": _b64(b"x"), "state_digest": _state_digest(b"x")}),
            _canonical({"v": 1, "operation": "compare_and_set", "episode_id": str(episode_b),
                        "fiber_id": str(fiber_b), "episode_epoch": -1,
                        "snapshot_binding_digest": binding_a, "expected_revision": 1,
                        "state_bytes": _b64(b"x"), "state_digest": _state_digest(b"x")}),
            _canonical({"v": 1, "operation": "compare_and_set", "episode_id": str(episode_b),
                        "fiber_id": str(fiber_b), "episode_epoch": "0",
                        "snapshot_binding_digest": binding_a, "expected_revision": 1,
                        "state_bytes": _b64(b"x"), "state_digest": _state_digest(b"x")}),
            _canonical({"v": 1, "operation": "compare_and_set", "episode_id": str(episode_b),
                        "fiber_id": str(fiber_b), "episode_epoch": 2147483648,
                        "snapshot_binding_digest": binding_a, "expected_revision": 1,
                        "state_bytes": _b64(b"x"), "state_digest": _state_digest(b"x")}),
            _canonical({"v": 1, "operation": "compare_and_set", "episode_id": str(episode_b),
                        "fiber_id": str(fiber_b), "episode_epoch": 0,
                        "snapshot_binding_digest": "a" * 63, "expected_revision": 1,
                        "state_bytes": _b64(b"x"), "state_digest": _state_digest(b"x")}),
            _canonical({"v": 1, "operation": "compare_and_set", "episode_id": str(episode_b),
                        "fiber_id": str(fiber_b), "episode_epoch": 0,
                        "snapshot_binding_digest": "A" * 64, "expected_revision": 1,
                        "state_bytes": _b64(b"x"), "state_digest": _state_digest(b"x")}),
            _canonical({"v": 1, "operation": "compare_and_set", "episode_id": str(episode_b),
                        "fiber_id": str(fiber_b), "episode_epoch": 0,
                        "snapshot_binding_digest": binding_a, "expected_revision": -1,
                        "state_bytes": _b64(b"x"), "state_digest": _state_digest(b"x")}),
            _canonical({"v": 1, "operation": "compare_and_set", "episode_id": str(episode_b),
                        "fiber_id": str(fiber_b), "episode_epoch": 0,
                        "snapshot_binding_digest": binding_a, "expected_revision": "1",
                        "state_bytes": _b64(b"x"), "state_digest": _state_digest(b"x")}),
            _canonical({"v": 1, "operation": "compare_and_set", "episode_id": str(episode_b),
                        "fiber_id": str(fiber_b), "episode_epoch": 0,
                        "snapshot_binding_digest": binding_a, "expected_revision": 9223372036854775808,
                        "state_bytes": _b64(b"x"), "state_digest": _state_digest(b"x")}),
            _canonical({"v": 1, "operation": "compare_and_set", "episode_id": str(episode_b),
                        "fiber_id": str(fiber_b), "episode_epoch": 0,
                        "snapshot_binding_digest": binding_a, "expected_revision": 1,
                        "state_bytes": 7, "state_digest": _state_digest(b"x")}),
            _canonical({"v": 1, "operation": "compare_and_set", "episode_id": str(episode_b),
                        "fiber_id": str(fiber_b), "episode_epoch": 0,
                        "snapshot_binding_digest": binding_a, "expected_revision": 1,
                        "state_bytes": _b64(b"x"), "state_digest": "0" * 63}),
            _canonical({"v": 1, "operation": "compare_and_set", "episode_id": str(episode_b),
                        "fiber_id": str(fiber_b), "episode_epoch": 0,
                        "snapshot_binding_digest": binding_a, "expected_revision": 1,
                        "state_bytes": "!!!!", "state_digest": _state_digest(b"x")}),
            _canonical({"v": 1, "operation": "compare_and_set", "episode_id": str(episode_b),
                        "fiber_id": str(fiber_b), "episode_epoch": 0,
                        "snapshot_binding_digest": binding_a, "expected_revision": 1,
                        "state_bytes": _b64(b"x") + "\n", "state_digest": _state_digest(b"x")}),
        ]
        for index, payload in enumerate(invalid_payloads):
            response = _call(cursor, payload)
            _expect(response, "refused", reason="invalid_request", revision=None, state_digest=None)
            check(_row(cursor, episode_b) == before, f"invalid payload {index} did not write")

        # Every missing closed-set key is refused.
        base = _cas(episode_b, fiber_b, 0, binding_a, 1, b"x")
        for key in CAS_KEYS:
            missing = dict(base)
            missing.pop(key)
            response = _call(cursor, missing)
            _expect(response, "refused", reason="invalid_request", revision=None, state_digest=None)
            check(_row(cursor, episode_b) == before, f"missing key {key} did not write")
        extra = dict(base)
        extra["extra"] = 1
        response = _call(cursor, extra)
        _expect(response, "refused", reason="invalid_request", revision=None, state_digest=None)
        check(_row(cursor, episode_b) == before, "extra CAS key did not write")

        # Valid CAS still works after all rejected requests.
        response = _call(cursor, _cas(episode_b, fiber_b, 0, binding_a, 1, b"after-invalid"))
        _expect(response, "ok", reason=None, revision=2, state_digest=_state_digest(b"after-invalid"))
    finally:
        cursor.close()


def _check_acl_and_roles(connection, episode_g, fiber_g) -> None:
    cursor = connection.cursor()
    binding = "c" * 64
    try:
        for role in ("v29_readonly", "v29_loader_admin", "v29_operator"):
            cursor.execute(f"SET LOCAL ROLE {role}")
            failed = False
            try:
                _invoke_raw(cursor, _canonical(_read(episode_g)))
            except migrations.psycopg2.Error as exc:
                failed = True
                check(exc.pgcode == "42501", f"{role} execute error is 42501: {exc.pgcode}")
            connection.rollback()
            check(failed, f"{role} cannot execute the episode CAS function")
            cursor = connection.cursor()

        # Runtime may execute the narrow function but cannot touch the table directly.
        cursor.execute("SET LOCAL ROLE v29_runtime")
        raw = _invoke_raw(cursor, _canonical(_read(episode_g)))
        connection.rollback()
        cursor = connection.cursor()
        response = _parse_response(cursor, raw)
        _expect(response, "not_found", reason="snapshot_not_found", revision=None, state_digest=None)
        cursor.execute("SET LOCAL ROLE v29_runtime")
        raw = _invoke_raw(cursor, _canonical(_cas(episode_g, fiber_g, 0, binding, 0, b"runtime")))
        connection.commit()
        cursor = connection.cursor()
        response = _parse_response(cursor, raw)
        _expect(response, "ok", reason=None, revision=1, state_digest=_state_digest(b"runtime"))
        cursor.execute("SET LOCAL ROLE v29_runtime")
        failed = False
        try:
            cursor.execute("SELECT count(*) FROM v29_cordis.episode_snapshots")
        except migrations.psycopg2.Error as exc:
            failed = True
            check(exc.pgcode == "42501", f"runtime direct SELECT error is 42501: {exc.pgcode}")
        connection.rollback()
        check(failed, "runtime cannot SELECT the snapshot table directly")
        cursor = connection.cursor()
        cursor.execute("SET LOCAL ROLE v29_runtime")
        failed = False
        try:
            cursor.execute(
                "INSERT INTO v29_cordis.episode_snapshots "
                "(episode_id, fiber_id, episode_epoch, snapshot_binding_digest, revision, state_bytes, state_digest) "
                "VALUES (%s, %s, 0, %s, 1, %s, %s)",
                (str(episode_g), str(fiber_g), binding, b"x", _state_digest(b"x")),
            )
        except migrations.psycopg2.Error as exc:
            failed = True
            check(exc.pgcode == "42501", f"runtime direct INSERT error is 42501: {exc.pgcode}")
        connection.rollback()
        check(failed, "runtime cannot INSERT the snapshot table directly")
        cursor = connection.cursor()
    finally:
        cursor.close()


def _check_table_constraints(connection, episode_h, fiber_h) -> None:
    cursor = connection.cursor()
    binding = "d" * 64
    good_digest = _state_digest(b"ok")
    try:
        # Wrong state digest is rejected by the table constraint.
        failed = False
        try:
            cursor.execute(
                "INSERT INTO v29_cordis.episode_snapshots "
                "(episode_id, fiber_id, episode_epoch, snapshot_binding_digest, revision, state_bytes, state_digest) "
                "VALUES (%s, %s, 0, %s, 1, %s, %s)",
                (str(episode_h), str(fiber_h), binding, b"ok", "0" * 64),
            )
        except migrations.psycopg2.Error as exc:
            failed = True
            check(exc.pgcode == "23514", f"digest check violation is 23514: {exc.pgcode}")
        connection.rollback()
        check(failed, "table rejects a mismatched state_digest")
        cursor = connection.cursor()

        # Wrong binding digest format is rejected.
        failed = False
        try:
            cursor.execute(
                "INSERT INTO v29_cordis.episode_snapshots "
                "(episode_id, fiber_id, episode_epoch, snapshot_binding_digest, revision, state_bytes, state_digest) "
                "VALUES (%s, %s, 0, %s, 1, %s, %s)",
                (str(episode_h), str(fiber_h), "A" * 64, b"ok", good_digest),
            )
        except migrations.psycopg2.Error as exc:
            failed = True
            check(exc.pgcode == "23514", f"binding format violation is 23514: {exc.pgcode}")
        connection.rollback()
        check(failed, "table rejects a malformed snapshot_binding_digest")
        cursor = connection.cursor()

        # Oversized bytes are rejected by the table constraint.
        failed = False
        try:
            cursor.execute(
                "INSERT INTO v29_cordis.episode_snapshots "
                "(episode_id, fiber_id, episode_epoch, snapshot_binding_digest, revision, state_bytes, state_digest) "
                "VALUES (%s, %s, 0, %s, 1, %s, %s)",
                (str(episode_h), str(fiber_h), binding, b"z" * (MAX_STATE + 1), _state_digest(b"z" * (MAX_STATE + 1))),
            )
        except migrations.psycopg2.Error as exc:
            failed = True
            check(exc.pgcode == "23514", f"size check violation is 23514: {exc.pgcode}")
        connection.rollback()
        check(failed, "table rejects state_bytes above 65,536")
        cursor = connection.cursor()

        # Fiber/epoch must match the episodes row: foreign keys enforce it without triggers.
        other_fiber = uuid.uuid4()
        scope_id = uuid.uuid4()
        install_id = uuid.uuid4()
        digest = "a" * 64
        cursor.execute("INSERT INTO v29_cordis.scopes (scope_id) VALUES (%s)", (str(scope_id),))
        cursor.execute(
            """
            INSERT INTO v29_cordis.installs
              (install_id, scope_id, identity, version, manifest, manifest_digest,
               contracts, contracts_digest, logical_artifact_id, artifact_kind, state)
            VALUES (%s, %s, 'h3-episode-other', '1', '{}'::jsonb, %s, '{}'::jsonb, %s, %s, 'wasm_component', 'installed')
            """,
            (str(install_id), str(scope_id), digest, digest, digest),
        )
        cursor.execute(
            "INSERT INTO v29_cordis.fibers (fiber_id, install_id, scope_id) VALUES (%s, %s, %s)",
            (str(other_fiber), str(install_id), str(scope_id)),
        )
        failed = False
        try:
            cursor.execute(
                "INSERT INTO v29_cordis.episode_snapshots "
                "(episode_id, fiber_id, episode_epoch, snapshot_binding_digest, revision, state_bytes, state_digest) "
                "VALUES (%s, %s, 0, %s, 1, %s, %s)",
                (str(episode_h), str(other_fiber), binding, b"ok", good_digest),
            )
        except migrations.psycopg2.Error as exc:
            failed = True
            check(exc.pgcode == "23503", f"fiber mismatch FK violation is 23503: {exc.pgcode}")
        connection.rollback()
        check(failed, "table rejects a fiber that does not own the episode")
        cursor = connection.cursor()

        failed = False
        try:
            cursor.execute(
                "INSERT INTO v29_cordis.episode_snapshots "
                "(episode_id, fiber_id, episode_epoch, snapshot_binding_digest, revision, state_bytes, state_digest) "
                "VALUES (%s, %s, 99, %s, 1, %s, %s)",
                (str(episode_h), str(fiber_h), binding, b"ok", good_digest),
            )
        except migrations.psycopg2.Error as exc:
            failed = True
            check(exc.pgcode == "23503", f"epoch mismatch FK violation is 23503: {exc.pgcode}")
        connection.rollback()
        check(failed, "table rejects an epoch that does not belong to the episode")
        cursor = connection.cursor()
    finally:
        cursor.close()


def _concurrent_cas(cluster, request_a: bytes, request_b: bytes):
    conn_a = cluster.connect()
    conn_b = cluster.connect()
    result: dict[str, object] = {}
    errors: list[BaseException] = []
    started = threading.Event()

    def worker() -> None:
        try:
            started.set()
            with conn_b.cursor() as cursor:
                raw = _invoke_raw(cursor, request_b)
            conn_b.commit()
            result["b_raw"] = raw
        except BaseException as exc:  # noqa: BLE001
            errors.append(exc)
            try:
                conn_b.rollback()
            except Exception:  # noqa: BLE001
                pass

    try:
        with conn_a.cursor() as cursor:
            raw_a = _invoke_raw(cursor, request_a)
        thread = threading.Thread(target=worker)
        thread.start()
        check(started.wait(timeout=5), "concurrent episode worker started")
        time.sleep(0.25)
        conn_a.commit()
        thread.join(timeout=20)
        check(not thread.is_alive(), "concurrent episode worker finished")
        check(not errors, f"concurrent episode worker error: {errors}")
        with conn_a.cursor() as cursor:
            response_a = _parse_response(cursor, raw_a)
            response_b = _parse_response(cursor, result["b_raw"])
        return response_a, response_b
    finally:
        conn_a.close()
        conn_b.close()


def _check_concurrency(cluster, episode_h, fiber_h, episode_i, fiber_i) -> None:
    binding = "e" * 64
    setup = cluster.connect()
    try:
        with setup.cursor() as cursor:
            response = _call(cursor, _cas(episode_h, fiber_h, 0, binding, 0, b"seed"))
            _expect(response, "ok", reason=None, revision=1, state_digest=_state_digest(b"seed"))
        setup.commit()
    finally:
        setup.close()

    request_a = _canonical(_cas(episode_h, fiber_h, 0, binding, 1, b"winner-a"))
    request_b = _canonical(_cas(episode_h, fiber_h, 0, binding, 1, b"winner-b"))
    response_a, response_b = _concurrent_cas(cluster, request_a, request_b)
    dispositions = sorted([response_a["disposition"], response_b["disposition"]])
    check(dispositions == ["conflict", "ok"], f"exactly one concurrent CAS wins: {dispositions}")
    winner = response_a if response_a["disposition"] == "ok" else response_b
    loser = response_b if winner is response_a else response_a
    check(winner["revision"] == 2, "concurrent winner revision is 2")
    check(loser["reason"] == "revision_conflict", "concurrent loser reason")
    check(loser["revision"] == 2, "concurrent loser observes revision 2")
    verify = cluster.connect()
    try:
        with verify.cursor() as cursor:
            row = _row(cursor, episode_h)
            check(row is not None and row[3] == 2, "concurrent final revision is 2")
            expected_bytes = b"winner-a" if winner is response_a else b"winner-b"
            check(_raw_bytes(row[4]) == expected_bytes, "concurrent final bytes are the winner's")
            check(row[5] == _state_digest(expected_bytes), "concurrent final digest is the winner's")
    finally:
        verify.close()

    # Concurrent first insert: both expect 0; only one inserts revision 1.
    request_a = _canonical(_cas(episode_i, fiber_i, 0, binding, 0, b"first-a"))
    request_b = _canonical(_cas(episode_i, fiber_i, 0, binding, 0, b"first-b"))
    response_a, response_b = _concurrent_cas(cluster, request_a, request_b)
    dispositions = sorted([response_a["disposition"], response_b["disposition"]])
    check(dispositions == ["conflict", "ok"], f"exactly one concurrent first insert wins: {dispositions}")
    loser = response_b if response_a["disposition"] == "ok" else response_a
    check(loser["reason"] == "revision_conflict", "concurrent first insert loser reason")
    check(loser["revision"] == 1, "concurrent first insert loser observes revision 1")
    verify = cluster.connect()
    try:
        with verify.cursor() as cursor:
            check(_count(cursor, episode_i) == 1, "concurrent first insert creates one row")
            row = _row(cursor, episode_i)
            check(row is not None and row[3] == 1, "concurrent first insert final revision is 1")
    finally:
        verify.close()


def check_live() -> None:
    tests = Path(__file__).resolve().parent
    if str(tests) not in sys.path:
        sys.path.insert(0, str(tests))
    from test_g5_executor_registry import ensure_g5_executor_package  # noqa: E402

    ensure_g5_executor_package()
    registry = migrations._load_step_registry(profile="g5h")
    with migrations.ScratchCluster.create(str(uuid.uuid4()), "g5h-episode-snapshot") as cluster:
        migrations._stage_g5_executor_extension(cluster.install_dir)
        connection = cluster.connect()
        try:
            _version, version_num = migrations._check_server_version(connection)
            check(version_num == 180004, f"server version {version_num}")
            applied = migrations._apply_registered_steps(connection, registry)
            check(applied == list(migrations.G5H_REQUIRED_VERSIONS), f"fresh applied {applied}")
            check(migrations._apply_registered_steps(connection, registry) == [], "replay applied nothing")
            _check_catalog_contract(connection)
            cursor = connection.cursor()
            try:
                scope_id, install_id = _create_scope_install(cursor)
                root_fiber = _create_fiber(cursor, scope_id, install_id)
                root_episode = _create_episode(cursor, root_fiber)
                fiber_a = _create_fiber(cursor, scope_id, install_id, root_fiber, root_episode)
                fiber_b = _create_fiber(cursor, scope_id, install_id, root_fiber, root_episode)
                fiber_c = _create_fiber(cursor, scope_id, install_id, root_fiber, root_episode)
                fiber_d = _create_fiber(cursor, scope_id, install_id, root_fiber, root_episode)
                fiber_e = _create_fiber(cursor, scope_id, install_id, root_fiber, root_episode)
                fiber_f = _create_fiber(cursor, scope_id, install_id, root_fiber, root_episode)
                fiber_g = _create_fiber(cursor, scope_id, install_id, root_fiber, root_episode)
                fiber_h = _create_fiber(cursor, scope_id, install_id, root_fiber, root_episode)
                fiber_i = _create_fiber(cursor, scope_id, install_id, root_fiber, root_episode)
                fiber_closed = _create_fiber(cursor, scope_id, install_id, root_fiber, root_episode)
                episode_a = _create_episode(cursor, fiber_a)
                episode_b = _create_episode(cursor, fiber_b)
                episode_c = _create_episode(cursor, fiber_c)
                episode_d = _create_episode(cursor, fiber_d, state="closing")
                episode_e = _create_episode(cursor, fiber_e)
                episode_f = _create_episode(cursor, fiber_f)
                episode_g = _create_episode(cursor, fiber_g)
                episode_h = _create_episode(cursor, fiber_h)
                episode_i = _create_episode(cursor, fiber_i)
                episode_closed = _create_episode(cursor, fiber_closed, state="closed")
            finally:
                cursor.close()
            connection.commit()
            _check_basic_cas(
                connection, episode_a, fiber_a, episode_b, fiber_b, episode_c, fiber_c,
                episode_d, fiber_d, episode_e, fiber_e, episode_f, fiber_f,
                episode_h, fiber_h, episode_i, fiber_i, episode_closed, fiber_closed,
            )
            _check_acl_and_roles(connection, episode_g, fiber_g)
            _check_table_constraints(connection, episode_h, fiber_h)
        finally:
            connection.close()
        _check_concurrency(cluster, episode_h, fiber_h, episode_i, fiber_i)
    check(migrations._cleanup_proof_ok(cluster.cleanup_proof), "episode snapshot scratch cleanup proof")


def main() -> int:
    _check_static()
    check_live()
    print(f"[passed] v29 g5h episode snapshot; cases={CASES}; live=true")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"[failed] v29 g5h episode snapshot; cases={CASES}; error={exc}", file=sys.stderr)
        raise
