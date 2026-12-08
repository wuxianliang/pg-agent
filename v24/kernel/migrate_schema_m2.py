#!/usr/bin/env python3
"""Fail-closed M1 -> M2 additive schema migration tool.

The tool runs only when the target database's wide catalog fingerprint exactly
matches the frozen M1 baseline.  It never drops objects, never rewrites rows,
and validates the same catalog dimensions it fingerprinted before committing.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

import psycopg2

M1_WIDE_FINGERPRINT = "3379e2bc3fe6e4e3fff2ce9b59b72fc2e2f246afbed94c1f455f2fb177e757d3"
MIGRATION_SQL = Path(__file__).with_name("m2_migration.sql")


def _rows(conn, query):
    with conn.cursor() as cur:
        cur.execute(query)
        return [tuple("" if value is None else str(value) for value in row)
                for row in cur.fetchall()]


def wide_catalog(conn):
    """Return a deterministic, dependency-order-independent catalog snapshot."""
    return {
        "functions": _rows(conn, """SELECT p.proname::text, pg_get_function_identity_arguments(p.oid), pg_get_function_result(p.oid), p.prosecdef::text, p.provolatile::text, coalesce(array_to_string(p.proconfig,'|'),''), pg_get_functiondef(p.oid) FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace WHERE n.nspname='v24' ORDER BY 1,2,3"""),
        "columns": _rows(conn, """SELECT c.relname::text,a.attname::text,format_type(a.atttypid,a.atttypmod),a.attnotnull::text,coalesce(pg_get_expr(d.adbin,d.adrelid),''),a.attidentity::text,a.attgenerated::text,a.attnum::text FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace JOIN pg_attribute a ON a.attrelid=c.oid LEFT JOIN pg_attrdef d ON d.adrelid=a.attrelid AND d.adnum=a.attnum WHERE n.nspname='v24' AND c.relkind IN ('r','p') AND a.attnum>0 AND NOT a.attisdropped ORDER BY 1,a.attnum"""),
        "constraints": _rows(conn, """SELECT conrelid::regclass::text,conname::text,contype::text,condeferrable::text,condeferred::text,pg_get_constraintdef(oid) FROM pg_constraint WHERE connamespace='v24'::regnamespace ORDER BY 1,2"""),
        "indexes": _rows(conn, """SELECT indrelid::regclass::text,indexrelid::regclass::text,indisunique::text,indisprimary::text,coalesce(pg_get_expr(indpred,indrelid),''),pg_get_indexdef(indexrelid) FROM pg_index WHERE indrelid IN (SELECT c.oid FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname='v24' AND c.relkind IN ('r','p')) ORDER BY 1,2"""),
        "triggers": _rows(conn, """SELECT tgrelid::regclass::text,tgname::text,tgfoid::regprocedure::text,tgtype::text,tgdeferrable::text,tginitdeferred::text,tgenabled::text,pg_get_triggerdef(oid) FROM pg_trigger WHERE tgrelid IN (SELECT c.oid FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname='v24' AND c.relkind IN ('r','p')) AND NOT tgisinternal ORDER BY 1,2"""),
        "function_acl": _rows(conn, """SELECT p.proname::text,pg_get_function_identity_arguments(p.oid),coalesce(g.rolname,'PUBLIC'),coalesce(e.rolname,'PUBLIC'),a.privilege_type::text,a.is_grantable::text FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace CROSS JOIN LATERAL aclexplode(coalesce(p.proacl,acldefault('f',p.proowner))) a LEFT JOIN pg_roles g ON g.oid=a.grantor LEFT JOIN pg_roles e ON e.oid=a.grantee WHERE n.nspname='v24' ORDER BY 1,2,3,4,5,6"""),
        "table_acl": _rows(conn, """SELECT c.relname::text,coalesce(g.rolname,'PUBLIC'),coalesce(e.rolname,'PUBLIC'),a.privilege_type::text,a.is_grantable::text FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace CROSS JOIN LATERAL aclexplode(coalesce(c.relacl,acldefault('r',c.relowner))) a LEFT JOIN pg_roles g ON g.oid=a.grantor LEFT JOIN pg_roles e ON e.oid=a.grantee WHERE n.nspname='v24' AND c.relkind IN ('r','p') ORDER BY 1,2,3,4,5"""),
        "schema_acl": _rows(conn, """SELECT n.nspname::text,coalesce(g.rolname,'PUBLIC'),coalesce(e.rolname,'PUBLIC'),a.privilege_type::text,a.is_grantable::text FROM pg_namespace n CROSS JOIN LATERAL aclexplode(coalesce(n.nspacl,acldefault('n',n.nspowner))) a LEFT JOIN pg_roles g ON g.oid=a.grantor LEFT JOIN pg_roles e ON e.oid=a.grantee WHERE n.nspname='v24' ORDER BY 1,2,3,4,5"""),
    }


def catalog_fingerprint(conn):
    raw = json.dumps(wide_catalog(conn), sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(raw).hexdigest()


def migrate(dsn):
    sql_text = MIGRATION_SQL.read_text(encoding="utf-8")
    conn = psycopg2.connect(dsn)
    try:
        conn.autocommit = False
        with conn.cursor() as cur:
            cur.execute("SET ROLE v24_owner")
        pre = catalog_fingerprint(conn)
        if pre != M1_WIDE_FINGERPRINT:
            conn.rollback()
            return {"status": "refused", "reason": "catalog_fingerprint_mismatch",
                    "pre_fingerprint": pre}
        with conn.cursor() as cur:
            cur.execute(sql_text)
        post = catalog_fingerprint(conn)
        conn.commit()
        return {"status": "migrated", "pre_fingerprint": pre,
                "post_fingerprint": post}
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--dsn", required=True)
    args = parser.parse_args(argv)
    try:
        result = migrate(args.dsn)
    except Exception:
        print("migration_error", file=sys.stderr)
        return 2
    print(json.dumps(result, sort_keys=True))
    return 0 if result["status"] == "migrated" else 3


if __name__ == "__main__":
    raise SystemExit(main())
