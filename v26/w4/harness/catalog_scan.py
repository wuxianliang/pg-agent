"""Catalog write-surface scanner for v26 W4 plan §6.2.

The scanner builds a machine projection from pg_catalog only.  It does not use
Lane A's manifest as self-proof: the coordinator manifest is the authorization
closure, Lane A's manifest is only compared for exact semantic equality, and
every detector is represented as an independent zero-violating-row oracle.
"""
from __future__ import annotations

import json
import re
from typing import Any, Iterable, Mapping

from .evidence import CATALOG_SCHEMA, sha256_json, utc_now

TARGET_SCHEMA = "w4spike"
PUBLIC_SCHEMA = "w4public"
AUTHORITY_SCOPE = "w4-spike-cordis"
LOGIN_ROLES = ("w4_owner", "w4_fixture", "w4_caller", "w4_observer", "w4_auditor")
ALL_W4_ROLES = ("w4_catalog_owner",) + LOGIN_ROLES
TARGET_TABLES = (
    "cordis_authority",
    "fiber_registry",
    "episode",
    "effect_target",
    "effect_journal",
    "inverse_ledger",
    "lifecycle_progress",
    "receipt_journal",
    "acquire_intent",
    "compensation_intent",
)
LOCK_CRITICAL_TABLES = TARGET_TABLES
TABLE_WRITE_PRIVILEGES = ("INSERT", "UPDATE", "DELETE", "TRUNCATE", "TRIGGER", "REFERENCES")
TABLE_SELECT_PRIVILEGE = "SELECT"
SEQUENCE_PRIVILEGES = ("USAGE", "SELECT", "UPDATE")
SCHEMAS = (TARGET_SCHEMA, PUBLIC_SCHEMA)

EXPECTED_CHECK_LITERALS: dict[tuple[str, str], dict[str, tuple[str, ...]]] = {
    ("inverse_ledger", "inverse_kind"): {"kind": "in", "values": ("restore_before_state",)},
    ("inverse_ledger", "status"): {"kind": "in", "values": ("pending", "consumed", "inverse_failed", "compensated_unknown")},
    ("lifecycle_progress", "tx_kind"): {
        "kind": "in",
        "values": ("LifecycleTx", "InvokeRootTx", "ProcessIntentTx", "CompensationIntentTx", "RetirementTx", "FixtureControl"),
    },
    ("lifecycle_progress", "result"): {"kind": "in", "values": ("advance", "no-advance")},
    ("receipt_journal", "receipt_kind"): {"kind": "in", "values": ("lifecycle", "root", "compensation", "defer", "diagnostic")},
    ("acquire_intent", "settlement_status"): {
        "kind": "in",
        "values": ("planned", "claimed", "dispatched", "unknown", "settled", "not_sent"),
    },
    ("compensation_intent", "compensation_status"): {
        "kind": "in",
        "values": ("planned", "claimed", "dispatched", "unknown", "settled", "not_sent"),
    },
    ("episode", "lifecycle_state"): {"kind": "in", "values": ("Active", "Unloading", "Closed", "Retired")},
    ("cordis_authority", "authority_scope"): {"kind": "eq", "values": (AUTHORITY_SCOPE,)},
}


class CatalogScanError(RuntimeError):
    pass


def sql_quote(value: object) -> str:
    return "'" + str(value).replace("'", "''") + "'"


def values_rows(rows: Iterable[Iterable[object]]) -> str:
    return ",".join("(" + ",".join(sql_quote(value) for value in row) + ")" for row in rows)


def normalize_type_list(signature: str) -> list[str]:
    """Normalize frozen `p_name type` signatures to identity input types.

    The coordinator manifest freezes names and types for humans/callers.  PostgreSQL
    identity arguments omit names, so the scanner compares a whitespace/lowercase
    normalized type sequence while retaining both raw forms in the inventory.
    """
    if not signature.strip():
        return []
    parts: list[str] = []
    depth = 0
    current: list[str] = []
    for char in signature:
        if char == "(":
            depth += 1
        elif char == ")":
            depth -= 1
        if char == "," and depth == 0:
            parts.append("".join(current).strip())
            current = []
        else:
            current.append(char)
    if current:
        parts.append("".join(current).strip())
    out: list[str] = []
    for part in parts:
        tokens = part.strip().split()
        if tokens and re.fullmatch(r"p_[A-Za-z0-9_]+", tokens[0]):
            tokens = tokens[1:]
        if tokens and tokens[0].upper() in {"IN", "OUT", "INOUT", "VARIADIC"}:
            tokens = tokens[1:]
        out.append(" ".join(tokens).lower())
    return out


def _rows_payload(value: Any) -> list[dict[str, Any]]:
    if value is None:
        return []
    if isinstance(value, list):
        return [dict(row) if isinstance(row, Mapping) else {"value": row} for row in value]
    return []


class CatalogScanner:
    """Scan one baseline database through a synchronous query connection.

    The connection must expose `execute(sql)` with `.ok` and `.rows` compatible
    with the W3/W4 ctypes adapter.  Scanning performs only SELECT catalog queries.
    Positive controls are separate explicit transactions in `run_positive_controls`.
    """

    def __init__(
        self,
        connection: Any,
        *,
        coordinator_manifest: Mapping[str, Any],
        lane_manifest: Mapping[str, Any] | None = None,
        lane_manifest_error: str | None = None,
    ) -> None:
        self.connection = connection
        self.coordinator_manifest = dict(coordinator_manifest)
        self.lane_manifest = dict(lane_manifest) if isinstance(lane_manifest, Mapping) else None
        self.lane_manifest_error = lane_manifest_error

    def execute(self, sql: str) -> Any:
        result = self.connection.execute(sql)
        if not getattr(result, "ok", False):
            raise CatalogScanError(
                "catalog query failed: "
                f"sqlstate={getattr(result, 'sqlstate', '')!r} error={getattr(result, 'error_message', '').strip()[:300]!r}"
            )
        return result

    def query_json(self, sql: str, *, empty: Any = None) -> Any:
        result = self.execute(sql)
        rows = getattr(result, "rows", [])
        if not rows or not rows[0] or rows[0][0] is None:
            return empty
        text = rows[0][0]
        try:
            return json.loads(text)
        except json.JSONDecodeError as exc:
            raise CatalogScanError(f"catalog query did not return valid JSON: {exc}: {str(text)[:200]!r}") from exc

    @staticmethod
    def _array_literal(values: Iterable[str]) -> str:
        return "ARRAY[" + ",".join(sql_quote(value) for value in values) + "]"

    def scan(self) -> dict[str, Any]:
        raw = {
            "roles": self.scan_roles(),
            "role_membership_edges": self.scan_role_membership_edges(),
            "schema_privileges": self.scan_schema_privileges(),
            "database_privileges": self.scan_database_privileges(),
            "table_privileges": self.scan_table_privileges(),
            "sequence_privileges": self.scan_sequence_privileges(),
            "object_ownership": self.scan_object_ownership(),
            "functions": self.scan_functions(),
            "function_privileges": self.scan_function_privileges(),
            "views": self.scan_views(),
            "rules": self.scan_rules(),
            "triggers": self.scan_triggers(),
            "event_triggers": self.scan_event_triggers(),
            "foreign_keys": self.scan_foreign_keys(),
            "default_expressions": self.scan_default_expressions(),
            "partition_surfaces": self.scan_partition_surfaces(),
            "default_acls": self.scan_default_acls(),
            "check_constraints": self.scan_check_constraints(),
        }
        return self.build_projection(raw)

    def scan_roles(self) -> list[dict[str, Any]]:
        return _rows_payload(
            self.query_json(
                """
                SELECT coalesce(jsonb_agg(jsonb_build_object(
                    'oid', r.oid::text,
                    'role_name', r.rolname,
                    'can_login', r.rolcanlogin,
                    'inherit', r.rolinherit,
                    'superuser', r.rolsuper,
                    'create_db', r.rolcreatedb,
                    'create_role', r.rolcreaterole,
                    'replication', r.rolreplication
                ) ORDER BY r.rolname), '[]'::jsonb)
                FROM pg_roles r
                WHERE r.rolname = ANY(%s) OR r.rolcanlogin
                """
                % self._array_literal(ALL_W4_ROLES),
                empty=[],
            )
        )

    def scan_role_membership_edges(self) -> list[dict[str, Any]]:
        return _rows_payload(
            self.query_json(
                """
                SELECT coalesce(jsonb_agg(jsonb_build_object(
                    'role_oid', am.roleid::text,
                    'role_name', role_row.rolname,
                    'member_oid', am.member::text,
                    'member_name', member_row.rolname,
                    'grantor_oid', am.grantor::text,
                    'admin_option', am.admin_option,
                    'inherit_option', am.inherit_option,
                    'set_option', am.set_option
                ) ORDER BY role_row.rolname, member_row.rolname), '[]'::jsonb)
                FROM pg_auth_members am
                JOIN pg_roles role_row ON role_row.oid = am.roleid
                JOIN pg_roles member_row ON member_row.oid = am.member
                WHERE role_row.rolname = ANY(%s) OR member_row.rolname = ANY(%s)
                """
                % (self._array_literal(ALL_W4_ROLES), self._array_literal(ALL_W4_ROLES)),
                empty=[],
            )
        )

    def scan_schema_privileges(self) -> list[dict[str, Any]]:
        schema_rows = values_rows((schema,) for schema in SCHEMAS)
        return _rows_payload(
            self.query_json(
                f"""
                WITH roles(role_name) AS (SELECT rolname FROM pg_roles WHERE rolcanlogin AND NOT rolsuper),
                     schemas(schema_name) AS (VALUES {schema_rows}),
                     axes AS (SELECT * FROM roles CROSS JOIN schemas)
                SELECT coalesce(jsonb_agg(jsonb_build_object(
                    'role_name', axes.role_name,
                    'schema_name', axes.schema_name,
                    'schema_exists', n.oid IS NOT NULL,
                    'owner_name', owner_role.rolname,
                    'usage_privilege', CASE WHEN n.oid IS NULL THEN false ELSE has_schema_privilege(axes.role_name, n.oid, 'USAGE') END,
                    'create_privilege', CASE WHEN n.oid IS NULL THEN false ELSE has_schema_privilege(axes.role_name, n.oid, 'CREATE') END
                ) ORDER BY axes.schema_name, axes.role_name), '[]'::jsonb)
                FROM axes
                LEFT JOIN pg_namespace n ON n.nspname = axes.schema_name
                LEFT JOIN pg_roles owner_role ON owner_role.oid = n.nspowner
                """,
                empty=[],
            )
        )

    def scan_database_privileges(self) -> list[dict[str, Any]]:
        return _rows_payload(
            self.query_json(
                f"""
                WITH roles(role_name) AS (SELECT rolname FROM pg_roles WHERE rolcanlogin AND NOT rolsuper)
                SELECT coalesce(jsonb_agg(jsonb_build_object(
                    'role_name', role_name,
                    'database_name', current_database(),
                    'create_privilege', has_database_privilege(role_name, current_database(), 'CREATE'),
                    'connect_privilege', has_database_privilege(role_name, current_database(), 'CONNECT'),
                    'temporary_privilege', has_database_privilege(role_name, current_database(), 'TEMPORARY')
                ) ORDER BY role_name), '[]'::jsonb)
                FROM roles
                """,
                empty=[],
            )
        )

    def scan_table_privileges(self) -> list[dict[str, Any]]:
        table_rows = values_rows((TARGET_SCHEMA, table) for table in TARGET_TABLES)
        privileges = tuple(TABLE_WRITE_PRIVILEGES) + (TABLE_SELECT_PRIVILEGE,)
        privilege_rows = values_rows((privilege,) for privilege in privileges)
        return _rows_payload(
            self.query_json(
                f"""
                WITH roles(role_name) AS (SELECT rolname FROM pg_roles WHERE rolcanlogin AND NOT rolsuper),
                     target_tables(schema_name, table_name) AS (VALUES {table_rows}),
                     privileges(privilege) AS (VALUES {privilege_rows}),
                     axes AS (
                       SELECT roles.role_name, target_tables.schema_name, target_tables.table_name, privileges.privilege
                       FROM roles CROSS JOIN target_tables CROSS JOIN privileges
                     )
                SELECT coalesce(jsonb_agg(jsonb_build_object(
                    'role_name', axes.role_name,
                    'schema_name', axes.schema_name,
                    'table_name', axes.table_name,
                    'privilege', axes.privilege,
                    'table_exists', c.oid IS NOT NULL,
                    'relkind', c.relkind,
                    'owner_name', owner_role.rolname,
                    'has_privilege', CASE WHEN c.oid IS NULL THEN false ELSE has_table_privilege(axes.role_name, c.oid, axes.privilege) END
                ) ORDER BY axes.table_name, axes.role_name, axes.privilege), '[]'::jsonb)
                FROM axes
                LEFT JOIN pg_namespace n ON n.nspname = axes.schema_name
                LEFT JOIN pg_class c ON c.relnamespace = n.oid AND c.relkind IN ('r','p') AND c.relname = axes.table_name
                LEFT JOIN pg_roles owner_role ON owner_role.oid = c.relowner
                """,
                empty=[],
            )
        )

    def scan_sequence_privileges(self) -> list[dict[str, Any]]:
        privilege_rows = values_rows((privilege,) for privilege in SEQUENCE_PRIVILEGES)
        return _rows_payload(
            self.query_json(
                f"""
                WITH roles(role_name) AS (SELECT rolname FROM pg_roles WHERE rolcanlogin AND NOT rolsuper),
                     privileges(privilege) AS (VALUES {privilege_rows}),
                     axes AS (SELECT * FROM roles CROSS JOIN privileges)
                SELECT coalesce(jsonb_agg(jsonb_build_object(
                    'role_name', axes.role_name,
                    'schema_name', {sql_quote(TARGET_SCHEMA)},
                    'sequence_name', 'inverse_seq',
                    'privilege', axes.privilege,
                    'sequence_exists', c.oid IS NOT NULL,
                    'owner_name', owner_role.rolname,
                    'has_privilege', CASE WHEN c.oid IS NULL THEN false ELSE has_sequence_privilege(axes.role_name, c.oid, axes.privilege) END
                ) ORDER BY axes.role_name, axes.privilege), '[]'::jsonb)
                FROM axes
                LEFT JOIN pg_namespace n ON n.nspname = {sql_quote(TARGET_SCHEMA)}
                LEFT JOIN pg_class c ON c.relnamespace = n.oid AND c.relkind = 'S' AND c.relname = 'inverse_seq'
                LEFT JOIN pg_roles owner_role ON owner_role.oid = c.relowner
                """,
                empty=[],
            )
        )

    def scan_object_ownership(self) -> list[dict[str, Any]]:
        return _rows_payload(
            self.query_json(
                f"""
                SELECT coalesce(jsonb_agg(jsonb_build_object(
                    'object_kind', objects.object_kind,
                    'schema_name', objects.schema_name,
                    'object_name', objects.object_name,
                    'owner_name', objects.owner_name,
                    'oid', objects.oid
                ) ORDER BY objects.schema_name, objects.object_name, objects.object_kind), '[]'::jsonb)
                FROM (
                  SELECT 'relation'::text AS object_kind, n.nspname AS schema_name, c.relname AS object_name,
                         owner_role.rolname AS owner_name, c.oid::text AS oid
                  FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
                  JOIN pg_roles owner_role ON owner_role.oid=c.relowner
                  WHERE n.nspname IN ({sql_quote(TARGET_SCHEMA)},{sql_quote(PUBLIC_SCHEMA)})
                  UNION ALL
                  SELECT 'function', n.nspname, p.proname, owner_role.rolname, p.oid::text
                  FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
                  JOIN pg_roles owner_role ON owner_role.oid=p.proowner
                  WHERE n.nspname IN ({sql_quote(TARGET_SCHEMA)},{sql_quote(PUBLIC_SCHEMA)})
                ) objects
                """,
                empty=[],
            )
        )

    def scan_functions(self) -> list[dict[str, Any]]:
        return _rows_payload(
            self.query_json(
                f"""
                SELECT coalesce(jsonb_agg(jsonb_build_object(
                    'oid', p.oid::text,
                    'schema_name', n.nspname,
                    'function_name', p.proname,
                    'qualified_name', n.nspname || '.' || p.proname,
                    'identity_arguments', pg_get_function_identity_arguments(p.oid),
                    'arguments', pg_get_function_arguments(p.oid),
                    'result_type', pg_get_function_result(p.oid),
                    'owner_name', owner_role.rolname,
                    'security_definer', p.prosecdef,
                    'volatility', p.provolatile,
                    'parallel', p.proparallel,
                    'language', lang.lanname,
                    'source_sha256', encode(sha256(convert_to(p.prosrc, 'UTF8')), 'hex'),
                    'source_references_w4spike', position('w4spike' in p.prosrc) > 0,
                    'acl_text', p.proacl::text,
                    'public_execute', (p.proacl IS NULL OR EXISTS (SELECT 1 FROM aclexplode(p.proacl) AS acl WHERE acl.grantee = 0 AND acl.privilege_type = 'EXECUTE'))
                ) ORDER BY n.nspname, p.proname, pg_get_function_identity_arguments(p.oid)), '[]'::jsonb)
                FROM pg_proc p
                JOIN pg_namespace n ON n.oid = p.pronamespace
                JOIN pg_roles owner_role ON owner_role.oid = p.proowner
                JOIN pg_language lang ON lang.oid = p.prolang
                WHERE n.nspname IN ({sql_quote(TARGET_SCHEMA)},{sql_quote(PUBLIC_SCHEMA)})
                   OR position('w4spike' in p.prosrc) > 0
                """,
                empty=[],
            )
        )

    def scan_function_privileges(self) -> list[dict[str, Any]]:
        return _rows_payload(
            self.query_json(
                f"""
                WITH roles(role_name) AS (SELECT rolname FROM pg_roles WHERE rolcanlogin AND NOT rolsuper)
                SELECT coalesce(jsonb_agg(jsonb_build_object(
                    'role_name', roles.role_name,
                    'function_oid', p.oid::text,
                    'schema_name', n.nspname,
                    'function_name', p.proname,
                    'qualified_name', n.nspname || '.' || p.proname,
                    'identity_arguments', pg_get_function_identity_arguments(p.oid),
                    'has_execute', has_function_privilege(roles.role_name, p.oid, 'EXECUTE')
                ) ORDER BY n.nspname, p.proname, roles.role_name), '[]'::jsonb)
                FROM pg_proc p
                JOIN pg_namespace n ON n.oid = p.pronamespace
                CROSS JOIN roles
                WHERE n.nspname IN ({sql_quote(TARGET_SCHEMA)},{sql_quote(PUBLIC_SCHEMA)})
                   OR position('w4spike' in p.prosrc) > 0
                """,
                empty=[],
            )
        )

    def scan_views(self) -> list[dict[str, Any]]:
        return _rows_payload(
            self.query_json(
                f"""
                SELECT coalesce(jsonb_agg(jsonb_build_object(
                    'oid', c.oid::text,
                    'schema_name', n.nspname,
                    'view_name', c.relname,
                    'qualified_name', n.nspname || '.' || c.relname,
                    'owner_name', owner_role.rolname,
                    'definition_sha256', encode(sha256(convert_to(pg_get_viewdef(c.oid), 'UTF8')), 'hex'),
                    'definition_preview', left(pg_get_viewdef(c.oid), 240),
                    'is_updatable', coalesce((SELECT upper(v.is_updatable) = 'YES' FROM information_schema.views v WHERE v.table_schema=n.nspname AND v.table_name=c.relname), false),
                    'is_insertable_into', coalesce((SELECT upper(v.is_insertable_into) = 'YES' FROM information_schema.views v WHERE v.table_schema=n.nspname AND v.table_name=c.relname), false)
                ) ORDER BY n.nspname, c.relname), '[]'::jsonb)
                FROM pg_class c
                JOIN pg_namespace n ON n.oid=c.relnamespace
                JOIN pg_roles owner_role ON owner_role.oid=c.relowner
                WHERE c.relkind='v' AND n.nspname IN ({sql_quote(TARGET_SCHEMA)},{sql_quote(PUBLIC_SCHEMA)})
                """,
                empty=[],
            )
        )

    def scan_rules(self) -> list[dict[str, Any]]:
        return _rows_payload(
            self.query_json(
                f"""
                SELECT coalesce(jsonb_agg(jsonb_build_object(
                    'oid', r.oid::text,
                    'rule_name', r.rulename,
                    'schema_name', n.nspname,
                    'relation_name', c.relname,
                    'event', r.ev_type,
                    'instead', r.is_instead,
                    'definition_sha256', encode(sha256(convert_to(pg_get_ruledef(r.oid), 'UTF8')), 'hex'),
                    'definition_preview', left(pg_get_ruledef(r.oid), 240)
                ) ORDER BY n.nspname, c.relname, r.rulename), '[]'::jsonb)
                FROM pg_rewrite r
                JOIN pg_class c ON c.oid=r.ev_class
                JOIN pg_namespace n ON n.oid=c.relnamespace
                WHERE n.nspname IN ({sql_quote(TARGET_SCHEMA)},{sql_quote(PUBLIC_SCHEMA)})
                """,
                empty=[],
            )
        )

    def scan_triggers(self) -> list[dict[str, Any]]:
        return _rows_payload(
            self.query_json(
                f"""
                SELECT coalesce(jsonb_agg(jsonb_build_object(
                    'oid', t.oid::text,
                    'trigger_name', t.tgname,
                    'schema_name', n.nspname,
                    'table_name', c.relname,
                    'function_name', p.proname,
                    'function_schema', fn.nspname,
                    'internal', t.tgisinternal,
                    'enabled', t.tgenabled,
                    'function_source_sha256', encode(sha256(convert_to(p.prosrc, 'UTF8')), 'hex')
                ) ORDER BY n.nspname, c.relname, t.tgname), '[]'::jsonb)
                FROM pg_trigger t
                JOIN pg_class c ON c.oid=t.tgrelid
                JOIN pg_namespace n ON n.oid=c.relnamespace
                JOIN pg_proc p ON p.oid=t.tgfoid
                JOIN pg_namespace fn ON fn.oid=p.pronamespace
                WHERE n.nspname IN ({sql_quote(TARGET_SCHEMA)},{sql_quote(PUBLIC_SCHEMA)})
                  AND NOT t.tgisinternal
                """,
                empty=[],
            )
        )

    def scan_event_triggers(self) -> list[dict[str, Any]]:
        return _rows_payload(
            self.query_json(
                """
                SELECT coalesce(jsonb_agg(jsonb_build_object(
                    'oid', e.oid::text,
                    'event_trigger_name', e.evtname,
                    'event', e.evtevent,
                    'owner_name', owner_role.rolname,
                    'function_name', p.proname,
                    'function_schema', n.nspname,
                    'enabled', e.evtenabled,
                    'function_source_sha256', encode(sha256(convert_to(p.prosrc, 'UTF8')), 'hex')
                ) ORDER BY e.evtname), '[]'::jsonb)
                FROM pg_event_trigger e
                JOIN pg_roles owner_role ON owner_role.oid=e.evtowner
                JOIN pg_proc p ON p.oid=e.evtfoid
                JOIN pg_namespace n ON n.oid=p.pronamespace
                """,
                empty=[],
            )
        )

    def scan_foreign_keys(self) -> list[dict[str, Any]]:
        return _rows_payload(
            self.query_json(
                f"""
                WITH target_tables AS (
                  SELECT c.oid FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
                  WHERE n.nspname={sql_quote(TARGET_SCHEMA)} AND c.relname = ANY({self._array_literal(TARGET_TABLES)})
                )
                SELECT coalesce(jsonb_agg(jsonb_build_object(
                    'oid', con.oid::text,
                    'constraint_name', con.conname,
                    'source_schema', sn.nspname,
                    'source_table', sc.relname,
                    'target_schema', tn.nspname,
                    'target_table', tc.relname,
                    'update_action', con.confupdtype,
                    'delete_action', con.confdeltype,
                    'definition', pg_get_constraintdef(con.oid)
                ) ORDER BY sn.nspname, sc.relname, con.conname), '[]'::jsonb)
                FROM pg_constraint con
                JOIN pg_class sc ON sc.oid=con.conrelid
                JOIN pg_namespace sn ON sn.oid=sc.relnamespace
                JOIN pg_class tc ON tc.oid=con.confrelid
                JOIN pg_namespace tn ON tn.oid=tc.relnamespace
                WHERE con.contype='f' AND (con.conrelid IN (SELECT oid FROM target_tables) OR con.confrelid IN (SELECT oid FROM target_tables))
                """,
                empty=[],
            )
        )

    def scan_default_expressions(self) -> list[dict[str, Any]]:
        return _rows_payload(
            self.query_json(
                f"""
                SELECT coalesce(jsonb_agg(jsonb_build_object(
                    'schema_name', n.nspname,
                    'table_name', c.relname,
                    'column_name', a.attname,
                    'generated', a.attgenerated,
                    'not_null', a.attnotnull,
                    'default_expression', pg_get_expr(ad.adbin, ad.adrelid),
                    'default_sha256', encode(sha256(convert_to(coalesce(pg_get_expr(ad.adbin, ad.adrelid),''), 'UTF8')), 'hex')
                ) ORDER BY n.nspname, c.relname, a.attnum), '[]'::jsonb)
                FROM pg_attribute a
                JOIN pg_class c ON c.oid=a.attrelid
                JOIN pg_namespace n ON n.oid=c.relnamespace
                LEFT JOIN pg_attrdef ad ON ad.adrelid=a.attrelid AND ad.adnum=a.attnum
                WHERE n.nspname={sql_quote(TARGET_SCHEMA)}
                  AND c.relname = ANY({self._array_literal(TARGET_TABLES)})
                  AND a.attnum > 0 AND NOT a.attisdropped
                  AND (a.attgenerated <> '' OR ad.oid IS NOT NULL)
                """,
                empty=[],
            )
        )

    def scan_partition_surfaces(self) -> list[dict[str, Any]]:
        return _rows_payload(
            self.query_json(
                f"""
                SELECT coalesce(jsonb_agg(jsonb_build_object(
                    'parent_schema', pn.nspname,
                    'parent_table', pc.relname,
                    'child_schema', cn.nspname,
                    'child_table', cc.relname,
                    'parent_relkind', pc.relkind,
                    'child_relkind', cc.relkind
                ) ORDER BY pn.nspname, pc.relname, cn.nspname, cc.relname), '[]'::jsonb)
                FROM pg_inherits i
                JOIN pg_class pc ON pc.oid=i.inhparent
                JOIN pg_namespace pn ON pn.oid=pc.relnamespace
                JOIN pg_class cc ON cc.oid=i.inhrelid
                JOIN pg_namespace cn ON cn.oid=cc.relnamespace
                WHERE (pn.nspname={sql_quote(TARGET_SCHEMA)} AND pc.relname = ANY({self._array_literal(TARGET_TABLES)}))
                   OR (cn.nspname={sql_quote(TARGET_SCHEMA)} AND cc.relname = ANY({self._array_literal(TARGET_TABLES)}))
                """,
                empty=[],
            )
        )

    def scan_default_acls(self) -> list[dict[str, Any]]:
        return _rows_payload(
            self.query_json(
                f"""
                SELECT coalesce(jsonb_agg(jsonb_build_object(
                    'oid', d.oid::text,
                    'owner_name', owner_role.rolname,
                    'object_type', d.defaclobjtype,
                    'schema_name', n.nspname,
                    'acl_text', d.defaclacl::text
                ) ORDER BY owner_role.rolname, n.nspname, d.defaclobjtype), '[]'::jsonb)
                FROM pg_default_acl d
                JOIN pg_roles owner_role ON owner_role.oid=d.defaclrole
                LEFT JOIN pg_namespace n ON n.oid=d.defaclnamespace
                WHERE owner_role.rolname = ANY({self._array_literal(ALL_W4_ROLES)})
                   OR n.nspname IN ({sql_quote(TARGET_SCHEMA)},{sql_quote(PUBLIC_SCHEMA)})
                   OR d.defaclacl::text LIKE '%w4%'
                """,
                empty=[],
            )
        )

    def scan_check_constraints(self) -> list[dict[str, Any]]:
        return _rows_payload(
            self.query_json(
                f"""
                SELECT coalesce(jsonb_agg(jsonb_build_object(
                    'oid', con.oid::text,
                    'constraint_name', con.conname,
                    'schema_name', n.nspname,
                    'table_name', c.relname,
                    'definition', pg_get_constraintdef(con.oid),
                    'validated', con.convalidated
                ) ORDER BY n.nspname, c.relname, con.conname), '[]'::jsonb)
                FROM pg_constraint con
                JOIN pg_class c ON c.oid=con.conrelid
                JOIN pg_namespace n ON n.oid=c.relnamespace
                WHERE con.contype='c' AND n.nspname={sql_quote(TARGET_SCHEMA)}
                  AND c.relname = ANY({self._array_literal(TARGET_TABLES)})
                """,
                empty=[],
            )
        )

    def _membership_violations(self, edges: list[dict[str, Any]]) -> list[dict[str, Any]]:
        violations: list[dict[str, Any]] = []
        for edge in edges:
            role_name = str(edge.get("role_name"))
            member_name = str(edge.get("member_name"))
            if role_name in ALL_W4_ROLES or member_name in ALL_W4_ROLES:
                violations.append(
                    {
                        "detector": "role_membership_closure",
                        "surface_kind": "role_membership",
                        "role_name": role_name,
                        "member_name": member_name,
                        "reason": "W4 roles form a closed NOINHERIT/no-nested-membership surface; any edge involving them is unauthorized",
                        "object_schema": None,
                        "object_name": role_name,
                    }
                )
        return violations

    def _check_constraint_findings(self, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        findings: list[dict[str, Any]] = []
        by_table_column: dict[tuple[str, str], list[dict[str, Any]]] = {}
        for row in rows:
            definition = str(row.get("definition", ""))
            for column in re.findall(r"(?:\b|\()([a-zA-Z_][a-zA-Z0-9_]*)\s*(?:=|IN\b|<|>|<=|>=)", definition, flags=re.IGNORECASE):
                by_table_column.setdefault((str(row.get("table_name")), column), []).append(row)
            # Also index by constraint tokens for simple `CHECK ((x)::text = ...)` forms.
            for column in {key[1] for key in EXPECTED_CHECK_LITERALS if key[0] == row.get("table_name")}:
                if re.search(r"\b" + re.escape(column) + r"\b", definition):
                    by_table_column.setdefault((str(row.get("table_name")), column), []).append(row)
        for (table, column), expectation in sorted(EXPECTED_CHECK_LITERALS.items()):
            candidates = by_table_column.get((table, column), [])
            definition = " ".join(str(row.get("definition", "")) for row in candidates)
            missing_literals = [literal for literal in expectation["values"] if sql_quote(literal) not in definition]
            if not candidates or missing_literals:
                findings.append(
                    {
                        "kind": "check_literal_missing_or_inexact",
                        "table_name": table,
                        "column_name": column,
                        "expected_literals": list(expectation["values"]),
                        "missing_literals": missing_literals,
                        "observed_constraints": candidates,
                    }
                )
        return findings

    def build_projection(self, raw: dict[str, list[dict[str, Any]]]) -> dict[str, Any]:
        violations: list[dict[str, Any]] = []
        absent: list[dict[str, Any]] = []
        warnings: list[dict[str, Any]] = []

        roles = {row.get("role_name"): row for row in raw["roles"]}
        for role in ALL_W4_ROLES:
            if role not in roles:
                absent.append({"kind": "role", "object_name": role, "reason": "frozen W4 role absent"})
        if "w4_catalog_owner" in roles and roles["w4_catalog_owner"].get("can_login"):
            violations.append({"detector": "role_login_shape", "surface_kind": "role", "object_name": "w4_catalog_owner", "reason": "catalog owner can login"})
        for role in LOGIN_ROLES:
            row = roles.get(role)
            if row and (not row.get("can_login") or row.get("inherit")):
                violations.append({"detector": "role_login_shape", "surface_kind": "role", "object_name": role, "reason": "runtime role is not LOGIN NOINHERIT"})

        violations.extend(self._membership_violations(raw["role_membership_edges"]))

        schema_rows = raw["schema_privileges"]
        schema_names = {row.get("schema_name") for row in schema_rows if row.get("schema_exists")}
        for schema in SCHEMAS:
            if schema not in schema_names:
                absent.append({"kind": "schema", "object_schema": schema, "object_name": schema, "reason": "frozen schema absent"})
        for row in schema_rows:
            if row.get("create_privilege"):
                violations.append(
                    {
                        "detector": "schema_ddl_write_surface",
                        "surface_kind": "schema_create",
                        "role_name": row.get("role_name"),
                        "object_schema": row.get("schema_name"),
                        "object_name": row.get("schema_name"),
                        "privilege": "CREATE",
                        "reason": "runtime LOGIN role holds schema CREATE/DDL write surface",
                    }
                )
        for row in raw["database_privileges"]:
            if row.get("create_privilege"):
                violations.append(
                    {
                        "detector": "database_ddl_write_surface",
                        "surface_kind": "database_create",
                        "role_name": row.get("role_name"),
                        "object_name": row.get("database_name"),
                        "privilege": "CREATE",
                        "reason": "runtime LOGIN role holds database CREATE/DDL write surface",
                    }
                )

        for table in TARGET_TABLES:
            if not any(row.get("table_name") == table and row.get("table_exists") for row in raw["table_privileges"]):
                absent.append({"kind": "table", "object_schema": TARGET_SCHEMA, "object_name": table, "reason": "authorized write-surface table absent"})
        for row in raw["table_privileges"]:
            if not row.get("has_privilege"):
                continue
            privilege = str(row.get("privilege"))
            role = str(row.get("role_name"))
            if privilege in TABLE_WRITE_PRIVILEGES:
                violations.append(
                    {
                        "detector": "direct_table_write_privilege",
                        "surface_kind": "direct_table_privilege",
                        "role_name": role,
                        "object_schema": row.get("schema_name"),
                        "object_name": row.get("table_name"),
                        "privilege": privilege,
                        "reason": "runtime LOGIN role has direct table write/DDL-adjacent privilege",
                    }
                )
            elif privilege == "SELECT":
                allowed = role == "w4_auditor"
                if not allowed:
                    violations.append(
                        {
                            "detector": "select_grant_closure",
                            "surface_kind": "direct_table_select",
                            "role_name": role,
                            "object_schema": row.get("schema_name"),
                            "object_name": row.get("table_name"),
                            "privilege": privilege,
                            "reason": "role violates frozen SELECT closure (only w4_auditor may SELECT base tables)",
                        }
                    )

        sequence_exists = any(row.get("sequence_exists") for row in raw["sequence_privileges"])
        if not sequence_exists:
            absent.append({"kind": "sequence", "object_schema": TARGET_SCHEMA, "object_name": "inverse_seq", "reason": "allocation-only inverse_seq absent"})
        for row in raw["sequence_privileges"]:
            if row.get("has_privilege"):
                violations.append(
                    {
                        "detector": "sequence_usage_write_surface",
                        "surface_kind": "sequence_privilege",
                        "role_name": row.get("role_name"),
                        "object_schema": row.get("schema_name"),
                        "object_name": row.get("sequence_name"),
                        "privilege": row.get("privilege"),
                        "reason": "runtime LOGIN role has direct sequence privilege",
                    }
                )

        owner_rows = raw["object_ownership"]
        for row in owner_rows:
            if row.get("owner_name") in LOGIN_ROLES:
                violations.append(
                    {
                        "detector": "object_ownership_ddl_surface",
                        "surface_kind": "ownership",
                        "role_name": row.get("owner_name"),
                        "object_schema": row.get("schema_name"),
                        "object_name": row.get("object_name"),
                        "object_kind": row.get("object_kind"),
                        "reason": "runtime LOGIN role owns a target object and therefore has ALTER/DROP/GRANT paths",
                    }
                )

        entrypoints = dict(self.coordinator_manifest.get("entrypoint_signatures", {}))
        fixtures = dict(self.coordinator_manifest.get("fixture_signatures", {}))
        leafs = dict(self.coordinator_manifest.get("leaf_writer_signatures", {}))
        fixture_closed = set(self.coordinator_manifest.get("fixture_control_closed_set", fixtures))
        expected_functions = set(entrypoints) | set(fixtures) | set(leafs)
        functions = raw["functions"]
        function_keys = {str(row.get("qualified_name")) for row in functions}
        for qualified in sorted(expected_functions):
            if qualified not in function_keys:
                absent.append({"kind": "function", "object_schema": qualified.split(".")[0], "object_name": qualified.split(".", 1)[1], "reason": "frozen function signature absent"})
        if f"{PUBLIC_SCHEMA}.episode_status" not in {str(row.get("qualified_name")) for row in raw["views"]}:
            absent.append({"kind": "view", "object_schema": PUBLIC_SCHEMA, "object_name": "episode_status", "reason": "ordinary observer projection absent"})

        function_rows_by_key = {str(row.get("qualified_name")): row for row in functions}
        signature_findings: list[dict[str, Any]] = []
        for qualified, expected_signature in sorted({**entrypoints, **fixtures, **leafs}.items()):
            row = function_rows_by_key.get(qualified)
            if row is None:
                continue
            expected_types = normalize_type_list(str(expected_signature))
            actual_types = normalize_type_list(str(row.get("arguments") or row.get("identity_arguments") or ""))
            if expected_types != actual_types:
                signature_findings.append(
                    {
                        "qualified_name": qualified,
                        "expected_signature": expected_signature,
                        "observed_arguments": row.get("arguments"),
                        "expected_type_sequence": expected_types,
                        "observed_type_sequence": actual_types,
                    }
                )
            if qualified in entrypoints or qualified in fixtures:
                if not row.get("security_definer"):
                    signature_findings.append({"qualified_name": qualified, "problem": "runtime/fixture entrypoint is not SECURITY DEFINER"})
            if qualified in entrypoints or qualified in fixtures or qualified in leafs:
                if str(row.get("result_type", "")).lower() != "jsonb" and qualified in entrypoints:
                    signature_findings.append({"qualified_name": qualified, "problem": "runtime entrypoint does not return jsonb", "observed_result_type": row.get("result_type")})

        approved_execute: dict[str, str] = {name: "w4_owner" for name in entrypoints}
        approved_execute.update({name: "w4_fixture" for name in fixtures})
        for row in raw["function_privileges"]:
            if not row.get("has_execute"):
                continue
            qualified = str(row.get("qualified_name"))
            role = str(row.get("role_name"))
            if approved_execute.get(qualified) == role:
                continue
            violations.append(
                {
                    "detector": "function_execute_acl",
                    "surface_kind": "function_execute",
                    "role_name": role,
                    "object_schema": row.get("schema_name"),
                    "object_name": row.get("function_name"),
                    "qualified_name": qualified,
                    "privilege": "EXECUTE",
                    "reason": "function EXECUTE grant is outside exact runtime/fixture closure",
                }
            )
        for row in functions:
            qualified = str(row.get("qualified_name"))
            if row.get("public_execute"):
                violations.append(
                    {
                        "detector": "default_public_execute",
                        "surface_kind": "function_execute",
                        "role_name": "PUBLIC",
                        "object_schema": row.get("schema_name"),
                        "object_name": row.get("function_name"),
                        "qualified_name": qualified,
                        "privilege": "EXECUTE",
                        "reason": "default PUBLIC EXECUTE was not revoked",
                    }
                )
            if qualified not in expected_functions:
                if str(row.get("function_name", "")).startswith("w4fx_"):
                    reason = "w4fx_* function is outside the coordinator fixture-control closed set"
                elif row.get("security_definer") and (row.get("schema_name") == TARGET_SCHEMA or row.get("source_references_w4spike")):
                    reason = "unregistered SECURITY DEFINER function can act with owner rights on the target write surface"
                else:
                    reason = "unregistered function references target schema or target namespace"
                violations.append(
                    {
                        "detector": "unregistered_function_surface",
                        "surface_kind": "function_object",
                        "object_schema": row.get("schema_name"),
                        "object_name": row.get("function_name"),
                        "qualified_name": qualified,
                        "security_definer": row.get("security_definer"),
                        "source_sha256": row.get("source_sha256"),
                        "reason": reason,
                    }
                )
        for qualified in fixture_closed:
            if qualified not in fixtures:
                violations.append(
                    {
                        "detector": "fixture_control_closed_set",
                        "surface_kind": "fixture_function",
                        "qualified_name": qualified,
                        "object_name": qualified.split(".", 1)[1],
                        "object_schema": TARGET_SCHEMA,
                        "reason": "fixture closed-set key is not present in fixture_signatures",
                    }
                )

        for row in raw["views"]:
            qualified = str(row.get("qualified_name"))
            if qualified != f"{PUBLIC_SCHEMA}.episode_status":
                violations.append(
                    {
                        "detector": "view_write_surface",
                        "surface_kind": "view",
                        "object_schema": row.get("schema_name"),
                        "object_name": row.get("view_name"),
                        "qualified_name": qualified,
                        "reason": "unregistered view in target/projection schema",
                    }
                )
            elif row.get("is_updatable") or row.get("is_insertable_into"):
                violations.append(
                    {
                        "detector": "view_write_surface",
                        "surface_kind": "updatable_view",
                        "object_schema": row.get("schema_name"),
                        "object_name": row.get("view_name"),
                        "qualified_name": qualified,
                        "reason": "ordinary observer projection is updatable/insertable",
                    }
                )
        for row in raw["rules"]:
            if row.get("rule_name") == "_RETURN":
                continue
            violations.append(
                {
                    "detector": "rule_write_surface",
                    "surface_kind": "rule",
                    "object_schema": row.get("schema_name"),
                    "object_name": row.get("relation_name"),
                    "rule_name": row.get("rule_name"),
                    "reason": "runtime/non-view rewrite rule is an unauthorized write rewrite surface",
                }
            )
        for row in raw["triggers"]:
            violations.append(
                {
                    "detector": "trigger_write_surface",
                    "surface_kind": "trigger",
                    "object_schema": row.get("schema_name"),
                    "object_name": row.get("table_name"),
                    "trigger_name": row.get("trigger_name"),
                    "function_source_sha256": row.get("function_source_sha256"),
                    "reason": "baseline lock-critical tables must not have triggers",
                }
            )
        for row in raw["event_triggers"]:
            violations.append(
                {
                    "detector": "event_trigger_write_surface",
                    "surface_kind": "event_trigger",
                    "object_name": row.get("event_trigger_name"),
                    "event": row.get("event"),
                    "function_source_sha256": row.get("function_source_sha256"),
                    "reason": "event trigger is an unauthorized DDL write-interception surface",
                }
            )
        for row in raw["foreign_keys"]:
            violations.append(
                {
                    "detector": "implicit_fk_lock_write_surface",
                    "surface_kind": "foreign_key",
                    "object_schema": row.get("source_schema"),
                    "object_name": row.get("source_table"),
                    "target_table": row.get("target_table"),
                    "definition": row.get("definition"),
                    "reason": "lock-critical baseline must not have FK/implicit FOR KEY SHARE or cascade behavior",
                }
            )
        for row in raw["default_expressions"]:
            expression = str(row.get("default_expression") or "")
            normalized = " ".join(expression.lower().split())
            allowed_literals = {"false", "'{}'::jsonb"}
            write_capable = "nextval" in normalized or "w4spike." in normalized or "pg_notify" in normalized or "random(" in normalized or "now(" in normalized
            if row.get("generated") or write_capable or normalized not in allowed_literals:
                violations.append(
                    {
                        "detector": "implicit_default_write_surface",
                        "surface_kind": "default_expression",
                        "object_schema": row.get("schema_name"),
                        "object_name": row.get("table_name"),
                        "column_name": row.get("column_name"),
                        "default_expression": expression,
                        "generated": row.get("generated"),
                        "reason": "generated/write-capable/non-whitelisted default expression may create implicit behavior",
                    }
                )
        for row in raw["partition_surfaces"]:
            violations.append(
                {
                    "detector": "partition_write_surface",
                    "surface_kind": "partition",
                    "object_schema": row.get("parent_schema"),
                    "object_name": row.get("parent_table"),
                    "child_table": row.get("child_table"),
                    "reason": "baseline must not have partition attachment surfaces",
                }
            )
        for row in raw["default_acls"]:
            violations.append(
                {
                    "detector": "default_acl_write_surface",
                    "surface_kind": "default_acl",
                    "object_schema": row.get("schema_name"),
                    "object_name": row.get("object_type"),
                    "owner_name": row.get("owner_name"),
                    "acl_text": row.get("acl_text"),
                    "reason": "default privileges can silently grant future write/execute surface",
                }
            )

        check_findings = self._check_constraint_findings(raw["check_constraints"])
        for finding in check_findings:
            warnings.append(finding)

        # Independent zero-row oracle assertions.  Each oracle is intentionally
        # small and named after its detector; reports do not count as pass unless
        # their violating row set is empty.
        detector_oracles: dict[str, list[dict[str, Any]]] = {}
        for violation in violations:
            detector_oracles.setdefault(str(violation.get("detector", "unclassified")), []).append(violation)
        zero_row_oracles: dict[str, Any] = {}
        for detector in (
            "role_login_shape",
            "role_membership_closure",
            "schema_ddl_write_surface",
            "database_ddl_write_surface",
            "direct_table_write_privilege",
            "select_grant_closure",
            "sequence_usage_write_surface",
            "object_ownership_ddl_surface",
            "function_execute_acl",
            "default_public_execute",
            "unregistered_function_surface",
            "fixture_control_closed_set",
            "view_write_surface",
            "rule_write_surface",
            "trigger_write_surface",
            "event_trigger_write_surface",
            "implicit_fk_lock_write_surface",
            "implicit_default_write_surface",
            "partition_write_surface",
            "default_acl_write_surface",
        ):
            rows = detector_oracles.get(detector, [])
            zero_row_oracles[detector] = {
                "state": "pass" if not rows else "fail",
                "zero_violating_rows_required": True,
                "row_count": len(rows),
                "rows": rows[:100],
            }

        lane_comparison = compare_manifest_closure(self.coordinator_manifest, self.lane_manifest, lane_error=self.lane_manifest_error)
        catalog_fact = {
            "schema_version": CATALOG_SCHEMA,
            "generated_at": utc_now(),
            "authorization_boundary": self.coordinator_manifest.get("authorization_boundary", "spike_only_not_production"),
            "coordinator_manifest_sha256": sha256_json(self.coordinator_manifest),
            "lane_manifest_sha256": sha256_json(self.lane_manifest) if self.lane_manifest is not None else None,
            "roles": raw["roles"],
            "role_membership_edges": raw["role_membership_edges"],
            "schema_privileges": raw["schema_privileges"],
            "database_privileges": raw["database_privileges"],
            "table_privileges": raw["table_privileges"],
            "sequence_privileges": raw["sequence_privileges"],
            "object_ownership": raw["object_ownership"],
            "function_inventory": functions,
            "function_privileges": raw["function_privileges"],
            "function_signature_findings": signature_findings,
            "views": raw["views"],
            "rules": raw["rules"],
            "triggers": raw["triggers"],
            "event_triggers": raw["event_triggers"],
            "foreign_keys": raw["foreign_keys"],
            "default_expressions": raw["default_expressions"],
            "partition_surfaces": raw["partition_surfaces"],
            "default_acls": raw["default_acls"],
            "check_constraints": raw["check_constraints"],
            "check_literal_findings": check_findings,
            "write_surfaces": violations,
            "uncovered_write_surfaces": violations,
            "absent_approved_write_surfaces": absent,
            "manifest_mismatch": lane_comparison,
            "zero_row_oracles": zero_row_oracles,
            "warnings": warnings,
        }
        catalog_fact["catalog_projection_sha256"] = sha256_json(
            {key: value for key, value in catalog_fact.items() if key not in {"generated_at", "catalog_projection_sha256"}}
        )
        return catalog_fact

    def run_positive_controls(self) -> dict[str, Any]:
        """Run transactional detector-positive controls, rolling each back.

        Control object names carry `w4ctrl` markers.  A control is credited only
        when the scan inside its own transaction reports a violation whose JSON
        projection mentions the marker.  Every transaction is rolled back before
        returning, and callers must re-scan the baseline afterwards.
        """
        controls = positive_control_definitions()
        results: dict[str, Any] = {}
        for name, statements in controls:
            marker = "w4ctrl_" + name
            record: dict[str, Any] = {"marker": marker, "state": "missing", "detected": False, "error": None}
            try:
                begin = self.connection.execute("BEGIN")
                if not getattr(begin, "ok", False):
                    raise CatalogScanError("BEGIN failed: " + getattr(begin, "error_message", "").strip()[:200])
                try:
                    for statement in statements:
                        result = self.connection.execute(statement)
                        if not getattr(result, "ok", False):
                            raise CatalogScanError(
                                f"control setup failed sqlstate={getattr(result, 'sqlstate', '')!r}: "
                                f"{getattr(result, 'error_message', '').strip()[:300]}"
                            )
                    scan = self.scan()
                    scan_text = json.dumps(scan.get("uncovered_write_surfaces", []), sort_keys=True)
                    record["detected"] = marker in scan_text
                    record["matching_violations"] = [
                        row for row in scan.get("uncovered_write_surfaces", []) if marker in json.dumps(row, sort_keys=True)
                    ][:20]
                    record["state"] = "pass" if record["detected"] else "fail"
                finally:
                    rollback = self.connection.execute("ROLLBACK")
                    record["rollback_ok"] = bool(getattr(rollback, "ok", False))
            except Exception as exc:  # noqa: BLE001 - positive control failure is evidence, not a hidden skip
                record["error"] = f"{type(exc).__name__}: {exc}"
                record["state"] = "fail"
                try:
                    self.connection.execute("ROLLBACK")
                except Exception:
                    pass
            results[name] = record
        detected = all(row.get("detected") is True for row in results.values())
        return {
            "schema_version": "w4-catalog-positive-controls-v1",
            "detector_positive_controls_all_detected": detected,
            "controls": results,
        }


def compare_manifest_closure(
    coordinator_manifest: Mapping[str, Any],
    lane_manifest: Mapping[str, Any] | None,
    *,
    lane_error: str | None = None,
) -> list[dict[str, Any]]:
    if lane_manifest is None:
        return [
            {
                "kind": "lane_manifest_unavailable",
                "reason": lane_error or "v26/w4/fixtures/write_surface_manifest.json unavailable or invalid",
            }
        ]
    if lane_manifest == coordinator_manifest:
        return []
    differences: list[dict[str, Any]] = []
    coordinator_keys = set(coordinator_manifest)
    lane_keys = set(lane_manifest)
    for key in sorted(coordinator_keys - lane_keys):
        differences.append({"kind": "missing_lane_key", "key": key})
    for key in sorted(lane_keys - coordinator_keys):
        differences.append({"kind": "extra_lane_key", "key": key})
    for key in sorted(coordinator_keys & lane_keys):
        if coordinator_manifest[key] != lane_manifest[key]:
            differences.append(
                {
                    "kind": "value_mismatch",
                    "key": key,
                    "coordinator_sha256": sha256_json(coordinator_manifest[key]),
                    "lane_sha256": sha256_json(lane_manifest[key]),
                }
            )
    return differences or [{"kind": "unknown_manifest_difference"}]


def _ensure_schema_and_role_sql(role: str = "w4_catalog_owner") -> list[str]:
    return [
        f"CREATE SCHEMA IF NOT EXISTS {TARGET_SCHEMA}",
        (
            "DO $$ BEGIN "
            f"IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname={sql_quote(role)}) THEN CREATE ROLE {role} NOLOGIN; END IF; "
            "END $$"
        ),
    ]


def positive_control_definitions() -> list[tuple[str, list[str]]]:
    """Transactional positive drift controls required by plan §6.2 item 8."""
    controls: list[tuple[str, list[str]]] = []

    controls.append(
        (
            "unregistered_security_definer_function",
            _ensure_schema_and_role_sql()
            + [
                f"CREATE OR REPLACE FUNCTION {TARGET_SCHEMA}.w4ctrl_unregistered_security_definer_function() RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER AS $$ BEGIN RETURN '{{}}'::jsonb; END $$",
                f"REVOKE ALL ON FUNCTION {TARGET_SCHEMA}.w4ctrl_unregistered_security_definer_function() FROM PUBLIC",
                f"GRANT EXECUTE ON FUNCTION {TARGET_SCHEMA}.w4ctrl_unregistered_security_definer_function() TO w4_owner",
            ],
        )
    )
    controls.append(
        (
            "updatable_view",
            [f"CREATE SCHEMA IF NOT EXISTS {TARGET_SCHEMA}"]
            + [
                f"CREATE TABLE IF NOT EXISTS {TARGET_SCHEMA}.w4ctrl_updatable_view_base(id integer PRIMARY KEY)",
                f"CREATE OR REPLACE VIEW {TARGET_SCHEMA}.w4ctrl_updatable_view AS SELECT id FROM {TARGET_SCHEMA}.w4ctrl_updatable_view_base",
            ],
        )
    )
    controls.append(
        (
            "rule",
            [f"CREATE SCHEMA IF NOT EXISTS {TARGET_SCHEMA}"]
            + [
                f"CREATE TABLE IF NOT EXISTS {TARGET_SCHEMA}.w4ctrl_rule_base(id integer PRIMARY KEY)",
                f"CREATE OR REPLACE RULE w4ctrl_rule AS ON INSERT TO {TARGET_SCHEMA}.w4ctrl_rule_base DO ALSO NOTHING",
            ],
        )
    )
    controls.append(
        (
            "trigger",
            [f"CREATE SCHEMA IF NOT EXISTS {TARGET_SCHEMA}"]
            + [
                f"CREATE TABLE IF NOT EXISTS {TARGET_SCHEMA}.w4ctrl_trigger_base(id integer PRIMARY KEY)",
                f"CREATE OR REPLACE FUNCTION {TARGET_SCHEMA}.w4ctrl_trigger_fn() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RETURN NEW; END $$",
                f"DROP TRIGGER IF EXISTS w4ctrl_trigger ON {TARGET_SCHEMA}.w4ctrl_trigger_base",
                f"CREATE TRIGGER w4ctrl_trigger BEFORE INSERT ON {TARGET_SCHEMA}.w4ctrl_trigger_base FOR EACH ROW EXECUTE FUNCTION {TARGET_SCHEMA}.w4ctrl_trigger_fn()",
            ],
        )
    )
    controls.append(
        (
            "nested_role_membership",
            _ensure_schema_and_role_sql()
            + [
                "DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='w4ctrl_nested_role_membership_member') THEN CREATE ROLE w4ctrl_nested_role_membership_member LOGIN NOINHERIT; END IF; END $$",
                "GRANT w4_catalog_owner TO w4ctrl_nested_role_membership_member",
            ],
        )
    )
    controls.append(
        (
            "default_public_execute",
            [f"CREATE SCHEMA IF NOT EXISTS {TARGET_SCHEMA}"]
            + [
                f"CREATE OR REPLACE FUNCTION {TARGET_SCHEMA}.w4ctrl_default_public_execute() RETURNS jsonb LANGUAGE sql AS $$ SELECT '{{}}'::jsonb $$"
            ],
        )
    )
    controls.append(
        (
            "schema_create_ddl_drift",
            _ensure_schema_and_role_sql()
            + [
                "DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='w4ctrl_schema_create_ddl_drift') THEN CREATE ROLE w4ctrl_schema_create_ddl_drift LOGIN NOINHERIT; END IF; END $$",
                f"GRANT CREATE ON SCHEMA {TARGET_SCHEMA} TO w4ctrl_schema_create_ddl_drift",
            ],
        )
    )
    controls.append(
        (
            "default_privileges_auto_grant",
            _ensure_schema_and_role_sql()
            + [
                "DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='w4ctrl_default_privileges_auto_grant') THEN CREATE ROLE w4ctrl_default_privileges_auto_grant LOGIN NOINHERIT; END IF; END $$",
                f"ALTER DEFAULT PRIVILEGES FOR ROLE w4_catalog_owner IN SCHEMA {TARGET_SCHEMA} GRANT EXECUTE ON FUNCTIONS TO w4ctrl_default_privileges_auto_grant",
            ],
        )
    )
    return controls
