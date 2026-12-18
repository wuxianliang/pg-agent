#!/usr/bin/env python3
"""V29 G2 slice B4.1 gate: install authorization and fixture prerequisites.

This stage deliberately does not assert a committed install.  It establishes the
real loader-admin login prerequisite, measures the current authorization
surface, and freezes the minimal root-install fixture shape that later stages
will send through ``v29_cordis.advance``.
"""
from __future__ import annotations

import contextlib
import json
import sys
import tempfile
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v29.contracts.envelope import canonical_digest, canonical_json_bytes  # noqa: E402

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

    registry = migrations._load_step_registry(profile="g2")
    step = registry.steps[7]
    manifest = migrations._load_g2_guarded_ddl_manifest()
    check(manifest["function_count"] == 174, "guarded manifest function_count remains 174")
    check(len(manifest["functions"]) == 174, "guarded manifest carries 174 function entries")
    check(manifest["step_sha256"] == migrations._sha256_text(step.buffer), "guarded manifest digest matches the executable step buffer")
    check(type(manifest["buffer_lines"]) is int and manifest["buffer_lines"] > 0, "guarded manifest carries a positive buffer_lines count")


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

                    cursor.execute(
                        """
                        SELECT has_schema_privilege('v29_loader_admin', 'v29_cordis', 'USAGE'),
                               has_function_privilege('v29_loader_admin', 'v29_cordis.advance(uuid,bytea)', 'EXECUTE')
                        """
                    )
                    loader_schema_usage, loader_advance_execute = cursor.fetchone()
                    check(loader_schema_usage is True, "v29_loader_admin has schema USAGE from the G1 grants")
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
                try:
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
                        measurements["session_user"] = session_user
                        measurements["pg_has_role_loader_admin"] = has_loader_role
                        measurements["login_schema_usage"] = login_schema_usage
                        measurements["login_advance_execute"] = login_advance_execute
                finally:
                    if login_connection is not None:
                        login_connection.close()
                    login_connection = None

                with connection.cursor() as cursor:
                    cursor.execute(
                        "SELECT v29_cordis.role_allowed(%s, 'command', 'command_install', 'admit_and_apply')",
                        (login,),
                    )
                    role_allowed = cursor.fetchone()[0]
                    measurements["role_allowed"] = role_allowed
                    if role_family == "v29":
                        check(role_allowed is True, "role_allowed accepts the one-membership loader-admin login")
                    else:
                        check(role_allowed is False, "role_allowed fails closed while role_family is unavailable")
                connection.rollback()
            finally:
                if login_connection is not None:
                    login_connection.close()
                connection.close()
    return measurements


def print_measurements(measurements: dict) -> None:
    rows = measurements["fixed_roles"]
    inherit_flags = ",".join(f"{row[0]}:{_bool_text(row[2])}" for row in rows)
    print(f"b41_prereq fixed_roles={len(rows)} rolinherit={inherit_flags}")
    print(
        "b41_prereq authorization"
        f" role_family={measurements['role_family'] if measurements['role_family'] is not None else 'null'}"
        f" role_allowed={_bool_text(measurements['role_allowed'])}"
        f" loader_schema_usage={_bool_text(measurements['loader_schema_usage'])}"
        f" loader_advance_execute={_bool_text(measurements['loader_advance_execute'])}"
        f" login_schema_usage={_bool_text(measurements['login_schema_usage'])}"
        f" login_advance_execute={_bool_text(measurements['login_advance_execute'])}"
    )
    print(
        "b41_prereq login"
        f" session_user={measurements['session_user']}"
        f" memberships={measurements['membership_count']}"
        f" membership={measurements['membership_name']}"
        f" pg_has_role={_bool_text(measurements['pg_has_role_loader_admin'])}"
    )
    print(
        "b41_prereq root_fixture"
        " scope_mode=root owner=null artifact_kind=process_invoke"
        " manifest=empty contracts=empty policy_ref=null overlay=empty"
        f" canonical_sha256={ROOT_INSTALL_CANONICAL_SHA256}"
        f" install_payload_valid_current={_bool_text(measurements['install_payload_valid_current'])}"
    )
    print(
        "b41_prereq runtime"
        f" postgres_version_num={measurements['postgresql_version_num']}"
        f" applied={measurements['applied']}"
    )


def _postgresql_runtime_present(migrations) -> bool:
    source = migrations.PGINSTALL_SOURCE
    return source.is_dir() and all((source / "bin" / name).is_file() for name in ("initdb", "postgres", "pg_ctl", "createdb"))


def main() -> int:
    import v29.migrations as migrations

    check_static_fixture()
    if not _postgresql_runtime_present(migrations):
        print("[not_run] v29 g2 install prerequisites; reason=postgresql_18_unavailable; vectors_pass=0")
        return 0
    measurements = check_live_prerequisites()
    print_measurements(measurements)
    print(f"[passed] v29 g2 install prerequisites; cases={CASES}; vectors_pass=0")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
