"""Fail-closed PostgreSQL bootstrap and migration runner for V28.

The production module is deliberately database-driver neutral.  Callers inject a
narrow psycopg2-shaped connection protocol; this module never imports a driver,
opens a connection, or accepts caller-assembled SQL.
"""
from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

SCHEMA_VERSION = 1
SCHEMA_MIGRATION_NAME = "v28-native-eos-schema-v1"
MIGRATION_LOCK_KEY = (1446139954, 1)
BOOTSTRAP_LOCK_KEY = (1446139954, 0)
SCHEMA_PATH = Path(__file__).with_name("schema.sql")
DDL_SHA256 = "16d7db31d9fb14b5af8b7df41af86f9da5f95cddec97b5870542f3002ddb6ce3"

# Catalog hashes are keyed by the PostgreSQL major of the validated scratch
# baseline.  Unsupported majors fail closed rather than projecting a subtly
# different catalog shape.
CATALOG_SHA256_BY_PG_MAJOR: dict[int, str] = {
    18: "ce18e6e78d61d991978a9adf5b69ea463025fa76fa2fe8e73e2b58a391ff2051",
}

GROUP_ROLES = (
    "v28_owner",
    "v28_read",
    "v28_agent",
    "v28_coordinator",
    "v28_admin",
    "v28_service",
)
GROUP_EDGES = (
    ("v28_agent", "v28_coordinator"),
    ("v28_coordinator", "v28_admin"),
)
V24_GROUP_ROLES = ("v24_owner", "v24_admin", "v24_service", "v24_operator")

_SECTION_NAMES = (
    "schema",
    "relations",
    "columns",
    "constraints",
    "indexes",
    "sequences",
    "triggers",
    "functions",
    "acl_objects",
    "acls",
    "roles",
    "group_edges",
    "extensions",
    "namespace_objects",
    "types",
    "policies",
    "rules",
)

_CATALOG_QUERY = """
WITH
ns AS (
  SELECT oid, nspname, nspowner, nspacl
  FROM pg_namespace WHERE nspname = 'v28'
),
r AS (
  SELECT c.* FROM pg_class c JOIN ns ON c.relnamespace = ns.oid
),
f AS (
  SELECT p.*, p.proname || '(' || pg_get_function_identity_arguments(p.oid) || ')' AS ident
  FROM pg_proc p JOIN ns ON p.pronamespace = ns.oid
),
vr AS (
  SELECT * FROM pg_roles WHERE rolname IN (
    'v28_owner','v28_read','v28_agent','v28_coordinator','v28_admin','v28_service'
  )
),
da AS (
  SELECT d.*, ns.nspname
  FROM pg_default_acl d
  LEFT JOIN ns ON ns.oid = d.defaclnamespace
  WHERE (d.defaclrole = (SELECT oid FROM vr WHERE rolname = 'v28_owner')
         AND d.defaclnamespace = 0)
     OR d.defaclnamespace = (SELECT oid FROM ns)
),
acl_source AS (
  SELECT 'schema' AS k, nspname::text AS ident,
    coalesce(nspacl, acldefault('n', nspowner)) AS acl FROM ns
  UNION ALL
  SELECT CASE WHEN relkind = 'S' THEN 'sequence' ELSE 'relation' END,
    relname::text, coalesce(relacl, acldefault(
      CASE WHEN relkind = 'S' THEN 's'::"char" ELSE 'r'::"char" END, relowner
    ))
  FROM r WHERE relkind IN ('r','p','v','m','S','f')
  UNION ALL
  SELECT 'function', ident, coalesce(proacl, acldefault('f', proowner)) FROM f
  UNION ALL
  SELECT 'column', r.relname::text || '.' || a.attname::text, a.attacl
  FROM r JOIN pg_attribute a ON a.attrelid = r.oid
  WHERE a.attnum > 0 AND NOT a.attisdropped AND a.attacl IS NOT NULL
  UNION ALL
  SELECT 'default', pg_get_userbyid(defaclrole)::text || '/' ||
    coalesce(nspname::text, '') || '/' || defaclobjtype::text, defaclacl FROM da
)
SELECT 'schema' AS section, jsonb_build_array(nspname, pg_get_userbyid(nspowner)) AS item FROM ns
UNION ALL
SELECT 'relations', jsonb_build_array(
  relname, relkind, relpersistence, pg_get_userbyid(relowner),
  relrowsecurity, relforcerowsecurity, relispartition, reloptions
) FROM r
UNION ALL
SELECT 'columns', jsonb_build_array(
  r.relname, a.attnum, a.attname, format_type(a.atttypid, a.atttypmod),
  a.attnotnull, a.attidentity, a.attgenerated, a.attisdropped,
  pg_get_expr(d.adbin, d.adrelid, false), cn.nspname, co.collname
)
FROM r JOIN pg_attribute a ON a.attrelid = r.oid
LEFT JOIN pg_attrdef d ON d.adrelid = a.attrelid AND d.adnum = a.attnum
LEFT JOIN pg_collation co ON co.oid = a.attcollation
LEFT JOIN pg_namespace cn ON cn.oid = co.collnamespace
WHERE r.relkind IN ('r','p','v','m','f') AND a.attnum > 0
UNION ALL
SELECT 'constraints', jsonb_build_array(
  r.relname, c.conname, c.contype, c.condeferrable, c.condeferred,
  c.convalidated, c.connoinherit, pg_get_constraintdef(c.oid, false)
) FROM pg_constraint c LEFT JOIN r ON c.conrelid = r.oid
WHERE c.connamespace = (SELECT oid FROM ns)
UNION ALL
SELECT 'indexes', jsonb_build_array(
  r.relname, i.relname, x.indisunique, x.indisprimary, x.indisvalid,
  x.indisready, x.indislive, pg_get_indexdef(x.indexrelid, 0, false),
  pg_get_expr(x.indpred, x.indrelid, false)
) FROM pg_index x JOIN r ON x.indrelid = r.oid JOIN pg_class i ON i.oid = x.indexrelid
UNION ALL
SELECT 'sequences', jsonb_build_array(
  relname, format_type(seqtypid, NULL), seqstart, seqincrement, seqmax,
  seqmin, seqcache, seqcycle
) FROM pg_sequence JOIN r ON seqrelid = r.oid
UNION ALL
SELECT 'triggers', jsonb_build_array(
  r.relname, t.tgname, t.tgenabled, pg_get_triggerdef(t.oid, false)
) FROM pg_trigger t JOIN r ON t.tgrelid = r.oid WHERE NOT t.tgisinternal
UNION ALL
SELECT 'functions', jsonb_build_array(
  ident, pg_get_function_result(f.oid), l.lanname, pg_get_userbyid(proowner),
  provolatile, prosecdef, proconfig, prokind,
  CASE WHEN prokind <> 'a' THEN pg_get_functiondef(f.oid) END
) FROM f JOIN pg_language l ON l.oid = f.prolang
UNION ALL
SELECT 'acl_objects', jsonb_build_array(k, ident) FROM acl_source
UNION ALL
SELECT 'acls', jsonb_build_array(
  s.k, s.ident, pg_get_userbyid(a.grantor),
  CASE WHEN a.grantee = 0 THEN 'PUBLIC' ELSE pg_get_userbyid(a.grantee)::text END,
  a.privilege_type, a.is_grantable
) FROM acl_source s CROSS JOIN LATERAL aclexplode(s.acl) a
UNION ALL
SELECT 'roles', jsonb_build_array(
  rolname, rolsuper, rolcreatedb, rolcreaterole, rolinherit, rolcanlogin,
  rolreplication, rolbypassrls, rolconnlimit, rolconfig
) FROM vr
UNION ALL
SELECT 'group_edges', jsonb_build_array(
  parent.rolname, child.rolname, m.admin_option,
  to_jsonb(m)->'inherit_option', to_jsonb(m)->'set_option'
) FROM pg_auth_members m JOIN vr parent ON parent.oid = m.roleid
JOIN vr child ON child.oid = m.member
UNION ALL
SELECT 'extensions', jsonb_build_array(extname, extversion)
FROM pg_extension WHERE extnamespace = (SELECT oid FROM ns)
UNION ALL
SELECT 'namespace_objects', jsonb_build_array(
  a.type, a.object_names, a.object_args, d.deptype
) FROM pg_depend d
CROSS JOIN LATERAL pg_identify_object_as_address(d.classid, d.objid, d.objsubid) a
WHERE d.refclassid = 'pg_namespace'::regclass
  AND d.refobjid = (SELECT oid FROM ns)
UNION ALL
SELECT 'types', jsonb_build_array(
  t.typname, t.typtype, pg_get_userbyid(t.typowner), t.typacl IS NOT NULL
) FROM pg_type t JOIN ns ON t.typnamespace = ns.oid
UNION ALL
SELECT 'policies', jsonb_build_array(
  r.relname, p.polname, p.polcmd, p.polpermissive,
  pg_get_expr(p.polqual, p.polrelid, false), pg_get_expr(p.polwithcheck, p.polrelid, false)
) FROM pg_policy p JOIN r ON p.polrelid = r.oid
UNION ALL
SELECT 'rules', jsonb_build_array(r.relname, w.rulename, pg_get_ruledef(w.oid, false))
FROM pg_rewrite w JOIN r ON w.ev_class = r.oid;
"""

_ROLE_LAYOUT_QUERY = """
SELECT rolname, rolsuper, rolcreatedb, rolcreaterole, rolinherit,
       rolcanlogin, rolreplication, rolbypassrls, rolconnlimit, rolconfig
  FROM pg_catalog.pg_roles
 WHERE rolname IN (
       'v28_owner','v28_read','v28_agent','v28_coordinator','v28_admin','v28_service'
 )
"""

_GROUP_MEMBERSHIP_QUERY = """
SELECT parent.rolname, child.rolname, m.admin_option,
       to_jsonb(m)->'inherit_option', to_jsonb(m)->'set_option'
  FROM pg_catalog.pg_auth_members AS m
  JOIN pg_catalog.pg_roles AS parent ON parent.oid = m.roleid
  JOIN pg_catalog.pg_roles AS child ON child.oid = m.member
 WHERE parent.rolname IN (
       'v28_owner','v28_read','v28_agent','v28_coordinator','v28_admin','v28_service'
 )
    OR child.rolname IN (
       'v28_owner','v28_read','v28_agent','v28_coordinator','v28_admin','v28_service'
 )
"""

_LOGIN_STATE_QUERY = """
SELECT rolname, rolsuper, rolcreatedb, rolcreaterole, rolinherit,
       rolcanlogin, rolreplication, rolbypassrls, rolconnlimit, rolconfig
  FROM pg_catalog.pg_roles
 WHERE rolname = %s
"""

_SCHEMA_OID_QUERY = "SELECT oid::bigint FROM pg_catalog.pg_namespace WHERE nspname = 'v28'"
_MIGRATION_TABLE_QUERY = "SELECT pg_catalog.to_regclass(%s)"
_MARKER_QUERY = """
SELECT version, name, ddl_sha256, catalog_sha256
  FROM v28.schema_migrations
 ORDER BY version
"""
_INSERT_MARKER = """
INSERT INTO v28.schema_migrations (version, name, ddl_sha256, catalog_sha256)
VALUES (%s, %s, %s, %s)
"""
_SERVER_MAJOR_QUERY = "SELECT current_setting('server_version_num')::integer"

_CREATE_GROUP_SQL = {
    "v28_owner": """
CREATE ROLE v28_owner NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE
  NOINHERIT NOREPLICATION NOBYPASSRLS
""",
    "v28_read": """
CREATE ROLE v28_read NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE
  INHERIT NOREPLICATION NOBYPASSRLS
""",
    "v28_agent": """
CREATE ROLE v28_agent NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE
  INHERIT NOREPLICATION NOBYPASSRLS
""",
    "v28_coordinator": """
CREATE ROLE v28_coordinator NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE
  INHERIT NOREPLICATION NOBYPASSRLS
""",
    "v28_admin": """
CREATE ROLE v28_admin NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE
  INHERIT NOREPLICATION NOBYPASSRLS
""",
    "v28_service": """
CREATE ROLE v28_service NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE
  INHERIT NOREPLICATION NOBYPASSRLS
""",
}
_GRANT_EDGE_SQL = {
    ("v28_agent", "v28_coordinator"): "GRANT v28_agent TO v28_coordinator",
    ("v28_coordinator", "v28_admin"): "GRANT v28_coordinator TO v28_admin",
}
_GRANT_DATABASE_CREATE = """
DO $v28_bootstrap$
BEGIN
  EXECUTE format('GRANT CREATE ON DATABASE %I TO v28_owner', current_database());
END
$v28_bootstrap$
"""


class CursorProtocol(Protocol):
    def execute(self, query: str, params: Any = None) -> Any: ...
    def fetchone(self) -> Any: ...
    def fetchall(self) -> list[Any]: ...
    def __enter__(self) -> "CursorProtocol": ...
    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> Any: ...


class ConnectionProtocol(Protocol):
    autocommit: bool

    def cursor(self) -> CursorProtocol: ...
    def commit(self) -> None: ...
    def rollback(self) -> None: ...
    def get_transaction_status(self) -> int: ...


class MigrationMismatch(RuntimeError):
    """The namespace, roles, marker, or catalog differs from the reviewed baseline."""

    code = "migration_mismatch"

    def __init__(self, detail: str):
        self.detail = detail
        super().__init__(f"migration_mismatch: {detail}")


@dataclass(frozen=True)
class BootstrapResult:
    created_groups: tuple[str, ...]
    repeated: bool


@dataclass(frozen=True)
class MigrationResult:
    status: str
    version: int
    ddl_sha256: str
    catalog_sha256: str
    postgres_major: int


def canonical_json_bytes(value: Any) -> bytes:
    """Canonical JSON bytes with sorted keys and no insignificant whitespace."""
    _validate_json_value(value)
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")


def _validate_json_value(value: Any) -> None:
    if value is None or isinstance(value, (bool, str)):
        return
    if type(value) is int:
        return
    if type(value) is float:
        if not math.isfinite(value):
            raise ValueError("non-finite JSON number")
        return
    if isinstance(value, (list, tuple)):
        for item in value:
            _validate_json_value(item)
        return
    if isinstance(value, dict):
        for key, item in value.items():
            if not isinstance(key, str):
                raise ValueError("canonical JSON object keys must be strings")
            _validate_json_value(item)
        return
    raise TypeError(f"unsupported canonical JSON value: {type(value).__name__}")


def _sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def schema_bytes() -> bytes:
    """Read the reviewed DDL and fail if one byte differs from the reviewed hash."""
    data = SCHEMA_PATH.read_bytes()
    digest = _sha256_hex(data)
    if digest != DDL_SHA256:
        raise MigrationMismatch("schema_sql_digest_mismatch")
    return data


def postgres_major(conn: ConnectionProtocol) -> int:
    with conn.cursor() as cur:
        cur.execute(_SERVER_MAJOR_QUERY)
        row = cur.fetchone()
    if row is None:
        raise MigrationMismatch("server_major_unavailable")
    return int(row[0]) // 10000


def catalog_hash_for_major(major: int) -> str:
    digest = CATALOG_SHA256_BY_PG_MAJOR.get(int(major))
    if not isinstance(digest, str) or not re_full_hexdigest(digest):
        raise MigrationMismatch(f"unsupported_postgresql_major:{major}")
    return digest


def re_full_hexdigest(value: str) -> bool:
    return len(value) == 64 and all(ch in "0123456789abcdef" for ch in value)


def _require_usable_connection(conn: ConnectionProtocol) -> None:
    if getattr(conn, "autocommit", True):
        raise MigrationMismatch("migration_requires_transactional_connection")
    status_fn = getattr(conn, "get_transaction_status", None)
    if status_fn is not None and status_fn() != 0:
        raise MigrationMismatch("migration_connection_not_idle")


def _role_layout(conn: ConnectionProtocol) -> dict[str, tuple[Any, ...]]:
    with conn.cursor() as cur:
        cur.execute(_ROLE_LAYOUT_QUERY)
        rows = cur.fetchall()
    return {str(row[0]): tuple(row[1:]) for row in rows}


def _membership_rows(conn: ConnectionProtocol) -> list[tuple[str, str, bool, Any, Any]]:
    with conn.cursor() as cur:
        cur.execute(_GROUP_MEMBERSHIP_QUERY)
        return [
            (str(parent), str(child), bool(admin), inherit, set_option)
            for parent, child, admin, inherit, set_option in cur.fetchall()
        ]


def _validate_group_role_attributes(conn: ConnectionProtocol) -> None:
    layout = _role_layout(conn)
    if set(layout) != set(GROUP_ROLES):
        raise MigrationMismatch("partial_or_missing_v28_group_roles")
    for role in GROUP_ROLES:
        state = layout[role]
        expected_inherit = role != "v28_owner"
        expected = (
            False,              # rolsuper
            False,              # rolcreatedb
            False,              # rolcreaterole
            expected_inherit,   # rolinherit
            False,              # rolcanlogin
            False,              # rolreplication
            False,              # rolbypassrls
            -1,                 # rolconnlimit
            None,               # rolconfig
        )
        if tuple(state) != expected:
            raise MigrationMismatch(f"v28_group_role_attributes_mismatch:{role}")


def _validate_group_edges(
    conn: ConnectionProtocol,
    *,
    postgres_major_value: int | None = None,
    allowed_login_memberships: frozenset[tuple[str, str]] = frozenset(),
) -> None:
    rows = _membership_rows(conn)
    groups = set(GROUP_ROLES)
    edge_pairs = {
        (parent, child)
        for parent, child, _admin, _inherit, _set_option in rows
        if parent in groups and child in groups
    }
    if edge_pairs != set(GROUP_EDGES):
        raise MigrationMismatch("v28_group_edge_mismatch")
    major = postgres_major(conn) if postgres_major_value is None else postgres_major_value
    for parent, child, admin, inherit, set_option in rows:
        if admin:
            raise MigrationMismatch("v28_group_edge_admin_option")
        if major >= 16 and (inherit is not True or set_option is not True):
            raise MigrationMismatch("v28_group_edge_options_mismatch")
        if parent in groups and child in groups:
            continue
        if parent in groups and (parent, child) in allowed_login_memberships:
            continue
        raise MigrationMismatch("unexpected_v28_group_membership")


def verify_login_allowlist(
    conn: ConnectionProtocol,
    allowed_memberships: dict[str, tuple[str, ...]],
    *,
    service_login: str,
) -> None:
    """Verify fixture/deployment login membership and V24 isolation by role name.

    ``allowed_memberships`` maps each v28 LOGIN role to the complete set of v28
    groups it may hold.  Group-to-group edges remain mandatory and separate.
    """
    flattened = frozenset(
        (group, login)
        for login, groups in allowed_memberships.items()
        for group in groups
    )
    if not service_login or service_login not in allowed_memberships:
        raise MigrationMismatch("service_login_missing_from_allowlist")
    if any(group == "v28_owner" for group in allowed_memberships[service_login]):
        raise MigrationMismatch("service_login_has_owner_membership")
    if any(group not in GROUP_ROLES for groups in allowed_memberships.values() for group in groups):
        raise MigrationMismatch("unlisted_login_group_in_allowlist")
    _validate_group_role_attributes(conn)
    _validate_group_edges(conn, allowed_login_memberships=flattened)

    for login, groups in allowed_memberships.items():
        if not groups:
            raise MigrationMismatch("v28_login_without_group_membership")
        with conn.cursor() as cur:
            cur.execute(_LOGIN_STATE_QUERY, (login,))
            row = cur.fetchone()
        if row is None:
            raise MigrationMismatch(f"v28_login_missing:{login}")
        state = tuple(row[1:])
        expected = (False, False, False, True, True, False, False, -1, None)
        if state != expected:
            raise MigrationMismatch(f"v28_login_attributes_mismatch:{login}")

    # The repository login must have no membership path to the V24 role groups.
    for v24_group in V24_GROUP_ROLES:
        with conn.cursor() as cur:
            cur.execute("SELECT pg_catalog.pg_has_role(%s, %s, 'USAGE')", (service_login, v24_group))
            row = cur.fetchone()
        if row is not None and bool(row[0]):
            raise MigrationMismatch(f"service_has_v24_membership:{v24_group}")

    # Defense in depth: even a direct GRANT rather than a membership path is drift.
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT count(*)::integer
              FROM pg_catalog.pg_class AS c
              JOIN pg_catalog.pg_namespace AS n ON n.oid = c.relnamespace
             WHERE n.nspname IN ('v24', 'v24_fake')
               AND (
                    pg_catalog.has_table_privilege(%s, c.oid, 'SELECT')
                 OR pg_catalog.has_table_privilege(%s, c.oid, 'INSERT')
                 OR pg_catalog.has_table_privilege(%s, c.oid, 'UPDATE')
                 OR pg_catalog.has_table_privilege(%s, c.oid, 'DELETE')
                 OR pg_catalog.has_table_privilege(%s, c.oid, 'TRUNCATE')
                 OR pg_catalog.has_table_privilege(%s, c.oid, 'TRIGGER')
               )
            """,
            (service_login,) * 6,
        )
        row = cur.fetchone()
    if row is not None and int(row[0]) != 0:
        raise MigrationMismatch("service_has_v24_object_privilege")


def bootstrap_groups(conn: ConnectionProtocol, *,
                     allowed_login_memberships: dict[str, tuple[str, ...]] | None = None,
                     service_login: str | None = None) -> BootstrapResult:
    """Create/verify groups, edges, and any declared deployment logins."""
    _require_usable_connection(conn)
    created: tuple[str, ...] = ()
    flattened = frozenset((group, login) for login, groups in
                          (allowed_login_memberships or {}).items() for group in groups)
    if allowed_login_memberships is not None and not service_login:
        raise MigrationMismatch("service_login_required_with_login_allowlist")
    try:
        with conn.cursor() as cur:
            cur.execute("SET TRANSACTION ISOLATION LEVEL READ COMMITTED")
            cur.execute("SELECT pg_catalog.pg_advisory_xact_lock(%s, %s)", BOOTSTRAP_LOCK_KEY)
        layout = _role_layout(conn)
        if not layout:
            with conn.cursor() as cur:
                for role in GROUP_ROLES:
                    cur.execute(_CREATE_GROUP_SQL[role])
                for edge in GROUP_EDGES:
                    cur.execute(_GRANT_EDGE_SQL[edge])
            created = GROUP_ROLES
        elif set(layout) != set(GROUP_ROLES):
            raise MigrationMismatch("partial_or_missing_v28_group_roles")
        _validate_group_role_attributes(conn)
        _validate_group_edges(conn, allowed_login_memberships=flattened)
        if allowed_login_memberships is not None:
            verify_login_allowlist(conn, allowed_login_memberships,
                                   service_login=service_login or "")
        with conn.cursor() as cur:
            cur.execute(_GRANT_DATABASE_CREATE)
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    return BootstrapResult(created_groups=created, repeated=not bool(created))


def _fingerprint_rows(rows: list[tuple[str, Any]]) -> str:
    sections: dict[str, list[Any]] = {name: [] for name in _SECTION_NAMES}
    for section, item in rows:
        if section not in sections:
            raise MigrationMismatch(f"unknown_catalog_section:{section}")
        sections[section].append(item)
    for items in sections.values():
        items.sort(key=canonical_json_bytes)
    payload = {"v": 1, "sections": sections}
    return _sha256_hex(canonical_json_bytes(payload))


def catalog_fingerprint(conn: ConnectionProtocol) -> str:
    """Compute the live §2.4 catalog fingerprint without consulting the marker."""
    with conn.cursor() as cur:
        cur.execute(_CATALOG_QUERY)
        rows = [(str(section), item) for section, item in cur.fetchall()]
    return _fingerprint_rows(rows)


def _read_marker_rows(conn: ConnectionProtocol) -> list[tuple[Any, ...]]:
    with conn.cursor() as cur:
        cur.execute(_SCHEMA_OID_QUERY)
        schema_row = cur.fetchone()
    if schema_row is None:
        return []
    with conn.cursor() as cur:
        cur.execute(_MIGRATION_TABLE_QUERY, ("v28.schema_migrations",))
        table_row = cur.fetchone()
    if table_row is None or table_row[0] is None:
        raise MigrationMismatch("v28_namespace_without_migration_marker")
    with conn.cursor() as cur:
        cur.execute(_MARKER_QUERY)
        return [tuple(row) for row in cur.fetchall()]


def _require_exact_marker(conn: ConnectionProtocol, catalog_hash: str) -> None:
    rows = _read_marker_rows(conn)
    expected = (SCHEMA_VERSION, SCHEMA_MIGRATION_NAME, DDL_SHA256, catalog_hash)
    if rows != [expected]:
        raise MigrationMismatch("forged_missing_or_unknown_migration_marker")


def _verify_catalog(conn: ConnectionProtocol, expected_hash: str) -> str:
    live = catalog_fingerprint(conn)
    if live != expected_hash:
        raise MigrationMismatch("catalog_fingerprint_mismatch")
    return live


def install(conn: ConnectionProtocol, *, postgres_major: int) -> MigrationResult:
    """Install or verify schema v1 in exactly one fail-closed transaction."""
    _require_usable_connection(conn)
    major = int(postgres_major)
    expected_catalog_hash = catalog_hash_for_major(major)
    ddl_text = schema_bytes().decode("utf-8")
    installed = False
    try:
        with conn.cursor() as cur:
            cur.execute("SET TRANSACTION ISOLATION LEVEL READ COMMITTED")
            cur.execute("SELECT pg_catalog.pg_advisory_xact_lock(%s, %s)", MIGRATION_LOCK_KEY)
            cur.execute("SET LOCAL ROLE v28_owner")
            cur.execute("SET LOCAL search_path = pg_catalog, pg_temp")

        with conn.cursor() as cur:
            cur.execute(_SCHEMA_OID_QUERY)
            schema_row = cur.fetchone()

        if schema_row is None:
            with conn.cursor() as cur:
                cur.execute(ddl_text)
            _verify_catalog(conn, expected_catalog_hash)
            with conn.cursor() as cur:
                cur.execute(
                    _INSERT_MARKER,
                    (SCHEMA_VERSION, SCHEMA_MIGRATION_NAME, DDL_SHA256, expected_catalog_hash),
                )
            installed = True
        else:
            _require_exact_marker(conn, expected_catalog_hash)
            _verify_catalog(conn, expected_catalog_hash)

        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    return MigrationResult(
        status="installed" if installed else "current",
        version=SCHEMA_VERSION,
        ddl_sha256=DDL_SHA256,
        catalog_sha256=expected_catalog_hash,
        postgres_major=major,
    )


def verify_baseline(conn: ConnectionProtocol, *, postgres_major: int,
                    allowed_login_memberships: dict[str, tuple[str, ...]] | None = None,
                    service_login: str | None = None) -> MigrationResult:
    """Verify the exact v1 marker/catalog and deployment login boundary."""
    _require_usable_connection(conn)
    major = int(postgres_major)
    expected_catalog_hash = catalog_hash_for_major(major)
    if _sha256_hex(schema_bytes()) != DDL_SHA256:
        raise MigrationMismatch("schema_sql_digest_mismatch")
    try:
        with conn.cursor() as cur:
            cur.execute("SET TRANSACTION ISOLATION LEVEL READ COMMITTED")
        _require_exact_marker(conn, expected_catalog_hash)
        live = _verify_catalog(conn, expected_catalog_hash)
        if allowed_login_memberships is not None or service_login is not None:
            if allowed_login_memberships is None or not service_login:
                raise MigrationMismatch("login_allowlist_and_service_login_required")
            verify_login_allowlist(conn, allowed_login_memberships, service_login=service_login)
        conn.rollback()
    except BaseException:
        conn.rollback()
        raise
    if live != expected_catalog_hash:
        raise MigrationMismatch("catalog_fingerprint_mismatch")
    return MigrationResult(
        status="verified",
        version=SCHEMA_VERSION,
        ddl_sha256=DDL_SHA256,
        catalog_sha256=live,
        postgres_major=major,
    )
