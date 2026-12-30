#!/usr/bin/env python3
"""V29 G7-4 restricted read-only query and query log gate.

This gate is live. It needs the real PostgreSQL 18.4 scratch cluster, the real
`pgagent_wasm` shared library built from this tree, the real host guest
artifacts and real registration/policy rows. Nothing here is a static assertion
file: every case either runs against a live backend or is reported as `not_run`
with an explicit reason.

Cases implement plan section 11 rows Q01-Q05 plus T01/T02:

    Q01  only a loader/admin role may register a query, and only a statement
         that is byte-identical to a reviewed static template is accepted.
         Arbitrary SQL, multiple statements, a writing CTE, DDL/DML and
         volatile or writer functions are all refused.
    Q02  the query runs under the declared role, the fixed search path and
         enforced RLS. An independent restricted LOGIN sees the same rows; a
         second principal never acquires the first one's grant.
    Q03  a parent and a child query the same data twice under one REPEATABLE
         READ snapshot; a concurrent committed update is invisible inside the
         tree and visible to a later root.
    Q04  rows, bytes and time are hard ceilings. One row or one byte past the
         ceiling fails; nothing truncated is ever published as a success.
    Q05  every `step_query_logs` row is attributed to the right root, parent,
         step, handle and parameter set, and every digest recomputes
         independently from the catalog and the observed bytes. A rolled back
         query leaves no fabricated success row.
    T01  READ COMMITTED is refused before the guest; a writer that needs READ
         COMMITTED raises 25000 under the tree's isolation level.
    T02  the published-replay exception of the successor-ready surface keeps
         its narrow scope.

Required environment (recorded in the delivery review):

    PGRX_PG_CONFIG_PATH=/Users/wxl/Projects/pgembed/src/pgembed/pginstall/bin/pg_config
    CLANG_NO_DEFAULT_CONFIG=1
    CARGO_NET_OFFLINE=true

Exit codes: 0 all executed cases passed, 1 a case failed, 2 not_run (no build,
no cluster, or a missing pinned input) - never reported as a pass.
"""

from __future__ import annotations

import base64
import json
import os
import random
import re
import struct
import subprocess
import threading
import time
import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import v29.migrations as migrations  # noqa: E402
import test_g5_executor_trust_chain as g5  # noqa: E402
import test_g7_capability as capability_gate  # noqa: E402
import test_g7_host_admission as host_gate  # noqa: E402
import test_g2_successor_ready as m8r  # noqa: E402
import test_g7_registry as registry  # noqa: E402
import test_reentry as reentry_gate  # noqa: E402

CRATE = ROOT / "v29/wasm/pgagent_wasm"
QUERY_GUEST_SOURCE = ROOT / "v29/tests/fixtures/g7_query_host_guest.c"
QUERY_GUEST_BUILD = ROOT / "v29/.scratch/g7-query-host/build"
HOST_WIT = CRATE / "contracts/pgagent-fiber-host-1.1.0-fiber/expected.wit"
CLANG = "/opt/homebrew/opt/llvm/bin/clang"
WASM_TOOLS = "/opt/homebrew/bin/wasm-tools"


CHECKS = 0
NOT_RUN: list[str] = []
SECTIONS = ("Q01", "Q02", "Q03", "Q04", "Q05", "T01", "T02")

# The frozen statement set. These strings are byte-identical to the native
# templates in `src/query_log.rs`; the gate compares them rather than trusting
# the native side.
TEMPLATES = {
    "scoped_rows_v1": (
        "SELECT r.row_id, r.value FROM g7_query_fixture.scoped_rows AS r "
        "WHERE r.owner_key = $1 AND r.row_id > $2 "
        "ORDER BY r.row_id"
    ),
    "scoped_divide_v1": (
        "SELECT r.row_id, (r.value / $2) FROM g7_query_fixture.scoped_rows AS r "
        "WHERE r.owner_key = $1 "
        "ORDER BY r.row_id"
    ),
    "scoped_series_v1": (
        "SELECT g.n, (g.n * 2) FROM pg_catalog.generate_series($1, $2) AS g(n) "
        "ORDER BY g.n"
    ),
    "scoped_cross_v1": (
        "SELECT a.n, b.n FROM pg_catalog.generate_series($1, $2) AS a(n), "
        "pg_catalog.generate_series($1, $2) AS b(n) "
        "ORDER BY a.n, b.n"
    ),
    "scoped_slow_v1": (
        "SELECT g.n, (SELECT count(*)::int4 FROM pg_catalog.generate_series(1, 200000)) "
        "FROM pg_catalog.generate_series($1, $2) AS g(n) "
        "ORDER BY g.n"
    ),
}

HANDLE_DIGEST_DOMAIN = "v29-g7-query-handle-v1"
QUERY_COMMITMENT_DOMAIN = "v29-g7-query-commitment-v1"
QUERY_SET_COMMITMENT_DOMAIN = "v29-g7-query-set-commitment-v1"
PARAMS_DIGEST_DOMAIN = "v29-g7-query-params-v1"
RESULT_DIGEST_DOMAIN = "v29-g7-query-result-v1"
PARAM_SCHEMA_DOMAIN = "v29-g7-query-param-schema-v1"
RESULT_SCHEMA_DOMAIN = "v29-g7-query-result-schema-v1"
FIXTURE_SCHEMA = "g7_query_fixture"
QUERY_OP = "query_rows"


def check(condition: bool, label: str) -> None:
    global CHECKS
    CHECKS += 1
    if not condition:
        raise AssertionError(label)


def not_run(section: str, reason: str) -> None:
    NOT_RUN.append(f"{section}: {reason}")
    print(f"  NOT_RUN {section}: {reason}")


def host_manifest() -> dict:
    return json.loads((CRATE / "host_runtime_manifest.json").read_text(encoding="utf-8"))


# ---------------------------------------------------------------------------
# Independent digest arithmetic. This gate never calls the native hashing code
# as its oracle; every commitment is recomputed here from catalog values and
# observed bytes.
# ---------------------------------------------------------------------------
def sha256(payload: bytes) -> str:
    import hashlib

    return hashlib.sha256(payload).hexdigest()


def domain_digest(domain: str, body) -> str:
    """SHA-256 over the domain, a newline and the raw body bytes.

    The body may be `str` or `bytes`; a payload is binary, so it is hashed as
    bytes and never through a lossy text round trip.
    """
    raw = body.encode() if isinstance(body, str) else body
    return sha256(domain.encode() + b"\n" + raw)


def param_schema_digest(template_id: str, params: int) -> str:
    return domain_digest(PARAM_SCHEMA_DOMAIN, f"{template_id}:int4:{params}")


def result_schema_digest(template_id: str, columns: int) -> str:
    return domain_digest(RESULT_SCHEMA_DOMAIN, f"{template_id}:int4:{columns}:notnull")


def handle_digest(*, query_id: str, query_version: int, template_id: str,
                  sql_digest: str, param_digest: str, result_digest: str,
                  role_name: str, max_rows: int, max_bytes: int, timeout_ms: int,
                  principal_scope: str, expires_micros: int) -> str:
    body = "\n".join([
        query_id,
        str(query_version),
        template_id,
        sql_digest,
        param_digest,
        result_digest,
        role_name,
        str(max_rows),
        str(max_bytes),
        str(timeout_ms),
        principal_scope,
        str(expires_micros),
    ])
    return domain_digest(HANDLE_DIGEST_DOMAIN, body)


def encode_params(values: list[int]) -> bytes:
    return bytes([1, len(values)]) + b"".join(struct.pack(">i", value) for value in values)


def decode_result(payload: bytes) -> list[tuple[int, int]]:
    check(len(payload) >= 5, "a result carries at least its five byte header")
    check(payload[0] == 1, "the result codec version is 1")
    rows = struct.unpack(">I", payload[1:5])[0]
    check(len(payload) == 5 + rows * 8, "the result length matches its declared row count")
    out = []
    for index in range(rows):
        offset = 5 + index * 8
        out.append(struct.unpack(">ii", payload[offset:offset + 8]))
    return out


# ---------------------------------------------------------------------------
# In-tree assertions (no cluster)
# ---------------------------------------------------------------------------
def test_query_module() -> None:
    """Q01: the query module is native, template-frozen and has no SQL parser."""
    raw = (CRATE / "src/query_log.rs").read_text(encoding="utf-8")
    # The Rust literals use line continuations; joining them yields the exact
    # statement bytes the allowlist matches against.
    source = re.sub(r"\\\n\s*", "", raw)
    for name in ("fn template_for", "fn decode_params", "fn encode_params",
                 "fn encode_result", "fn compute_handle_digest", "fn resolve"):
        check(name in source, f"the query module defines {name}")
    for template_id, sql in TEMPLATES.items():
        check(sql in source, f"the native template set carries {template_id} byte for byte")
    # An allowlist, not a keyword filter: no parser is imported and no statement
    # is assembled from guest input.
    for forbidden in ("Spi", "pg_guard", "pg_sys", "format!(\"SELECT"):
        check(forbidden not in source, f"the query module does not build SQL: {forbidden}")

    guard = (CRATE / "src/pg_guard.c").read_text(encoding="utf-8")
    check("pgaw_guard_query" in guard, "the C guard owns the query entry point")
    check("row_security" in guard and "search_path" in guard,
          "the guard enforces RLS and the fixed search path")
    check("SetUserIdAndSecContext" in guard, "the guard switches the execution identity")
    check("read_only" in guard, "the guard opens the cursor read-only")
    # The guard still never calls back into Rust.
    for forbidden in ("rust_", "extern int32_t pgaw_rust", "pgaw_callback("):
        check(forbidden not in guard, f"the guard does not call back into Rust: {forbidden}")
    for name in ("src/reentry.rs", "src/host_import.rs", "src/query_log.rs"):
        text = (CRATE / name).read_text(encoding="utf-8")
        check("PG_TRY" not in text, f"{name} contains no PG_TRY")

    reentry = (CRATE / "src/reentry.rs").read_text(encoding="utf-8")
    check("capability::authorize" in reentry, "query dispatch authorizes through the module")
    check("append_query_log" in reentry, "the query log is appended natively")
    host_import = (CRATE / "src/host_import.rs").read_text(encoding="utf-8")
    check("query_not_available" not in host_import,
          "the query import is no longer a stub")

    capability = (CRATE / "src/capability.rs").read_text(encoding="utf-8")
    check("Resolution::Query" in capability, "the capability module resolves query targets")
    check("KindMismatch" in capability, "a wrong-kind handle is a closed refusal")


def test_vectors() -> None:
    path = ROOT / "v29/wasm/vectors/g7-query.json"
    check(path.is_file(), "the query vector file exists")
    doc = json.loads(path.read_text(encoding="utf-8"))
    ids = {case["id"] for case in doc["cases"]}
    for required in SECTIONS:
        check(required in ids, f"vector set carries {required}")
    for case in doc["cases"]:
        check(case["status"] in {"executed", "not_run", "static"},
              f"case {case['id']} has a closed status")
    manifest = host_manifest()
    check(doc["abi"] == manifest["abi"], "vector abi matches the host runtime manifest")
    check(doc["ceilings"]["query_rows"] == manifest["ceilings"]["query_rows"],
          "vector row ceiling matches the host runtime manifest")
    check(doc["ceilings"]["query_bytes"] == manifest["ceilings"]["query_bytes"],
          "vector byte ceiling matches the host runtime manifest")
    check(doc["ceilings"]["query_time_ms"] == manifest["ceilings"]["query_time_ms"],
          "vector time ceiling matches the host runtime manifest")
    check(doc["handle_digest_domain"] == HANDLE_DIGEST_DOMAIN,
          "the vector binds the handle digest domain")
    check(doc["templates"] == TEMPLATES, "the vector carries every exact frozen SQL template")


# ---------------------------------------------------------------------------
# Guest fixture
# ---------------------------------------------------------------------------
def build_query_guest() -> Path:
    """Build the qualification query guest into private scratch.

    It is a fixture, not a production guest: the source lives under
    `v29/tests/fixtures` and the artifacts are written only to a scratch
    directory that is ignored by Git.
    """
    if not Path(CLANG).is_file() or not Path(WASM_TOOLS).is_file():
        raise RuntimeError("pinned clang / wasm-tools are unavailable")
    out = QUERY_GUEST_BUILD
    out.mkdir(mode=0o700, parents=True, exist_ok=True)
    core = out / "core.wasm"
    embedded = out / "embedded.wasm"
    component = out / "component.wasm"
    subprocess.run(
        [CLANG, "--target=wasm32", "-O2", "-nostdlib", "-fno-builtin",
         "-Wall", "-Wextra", "-Werror", "-Wl,--no-entry", "-Wl,--export-memory",
         "-Wl,--export=cabi_realloc", "-Wl,--export=step",
         "-Wl,--max-memory=16777216", str(QUERY_GUEST_SOURCE), "-o", str(core)],
        check=True, capture_output=True, text=True,
    )
    subprocess.run([WASM_TOOLS, "validate", str(core)], check=True, capture_output=True)
    printed = subprocess.run([WASM_TOOLS, "print", str(core)], check=True,
                             capture_output=True, text=True).stdout
    imports = sorted(line.split('"')[3] for line in printed.splitlines()
                     if line.startswith('  (import '))
    exports = sorted(line.split('"')[1] for line in printed.splitlines()
                     if line.startswith('  (export '))
    if imports != ["invoke", "query"] or exports != ["cabi_realloc", "memory", "step"]:
        raise RuntimeError(f"unexpected guest surface: imports={imports} exports={exports}")
    subprocess.run([WASM_TOOLS, "component", "embed", str(HOST_WIT), "--world", "fiber",
                    str(core), "-o", str(embedded)], check=True, capture_output=True)
    subprocess.run([WASM_TOOLS, "component", "new", str(embedded), "-o", str(component)],
                   check=True, capture_output=True)
    subprocess.run([WASM_TOOLS, "validate", str(component)], check=True, capture_output=True)

    # The admission profile requires the canonical `pgagent:component` custom
    # section, byte-identical to the one the production host builder appends.
    declaration = json.dumps(
        {
            "capabilities": ["invoke", "query"],
            "component": {"package": "pgagent:fiber-host", "version": "1.1.0", "world": "fiber"},
            "exports": ["step"],
            "imports": ["invoke", "query"],
            "profile": "v29-wasm-host-admission-profile-v1",
            "schema": "v29-wasm-admission-declaration-v1",
            "schema_version": 1,
        },
        sort_keys=True, separators=(",", ":"),
    ).encode()
    name = b"pgagent:component"

    def uleb(value: int) -> bytes:
        out = bytearray()
        while True:
            byte = value & 0x7F
            value >>= 7
            out.append(byte | 0x80 if value else byte)
            if not value:
                return bytes(out)

    name_len = uleb(len(name))
    body = name_len + name + declaration
    declared = out / "declared.wasm"
    declared.write_bytes(
        component.read_bytes() + b"\x00" + uleb(len(body)) + body
    )
    os.chmod(declared, 0o600)
    subprocess.run([WASM_TOOLS, "validate", str(declared)], check=True, capture_output=True)
    return declared


# ---------------------------------------------------------------------------
# Fixture relation, roles and registration
# ---------------------------------------------------------------------------
def provision_fixture(connection, *, owner_role: str, first_role: str,
                      second_role: str, rows: list[tuple[int, int, int]]) -> None:
    """Create the qualification relation with forced RLS and two restricted roles.

    The owner role owns the relation and never executes a query. Each restricted
    role gets its own SELECT policy keyed on `current_user`, so RLS really
    filters: the first role sees owner_key 1 and the second sees owner_key 2.
    """
    with connection.cursor() as cursor:
        cursor.execute(f"CREATE SCHEMA {FIXTURE_SCHEMA}")
        cursor.execute(
            f"CREATE TABLE {FIXTURE_SCHEMA}.scoped_rows ("
            " row_id integer PRIMARY KEY,"
            " owner_key integer NOT NULL,"
            " value integer NOT NULL)"
        )
        cursor.execute(f"ALTER TABLE {FIXTURE_SCHEMA}.scoped_rows OWNER TO {owner_role}")
        cursor.execute(f"ALTER TABLE {FIXTURE_SCHEMA}.scoped_rows ENABLE ROW LEVEL SECURITY")
        cursor.execute(f"ALTER TABLE {FIXTURE_SCHEMA}.scoped_rows FORCE ROW LEVEL SECURITY")
        for role, key in ((first_role, 1), (second_role, 2)):
            cursor.execute(
                f"CREATE POLICY scoped_rows_{role} ON {FIXTURE_SCHEMA}.scoped_rows"
                f" FOR SELECT TO {role}"
                f" USING (owner_key = (SELECT CASE WHEN current_user = '{role}'"
                f" THEN {key} ELSE -1 END))"
            )
            cursor.execute(f"GRANT USAGE ON SCHEMA {FIXTURE_SCHEMA} TO {role}")
            cursor.execute(f"GRANT SELECT ON {FIXTURE_SCHEMA}.scoped_rows TO {role}")
        for row_id, owner_key, value in rows:
            cursor.execute(
                f"INSERT INTO {FIXTURE_SCHEMA}.scoped_rows (row_id, owner_key, value)"
                " VALUES (%s, %s, %s)",
                (row_id, owner_key, value),
            )
    connection.commit()


def _role_suffix() -> str:
    """A lowercase-letter suffix. The registrar CHECK is `^v29_[a-z_]+$`, so a
    role name may not carry digits or any other punctuation."""
    return "".join(random.choice("abcdefghijklmnopqrstuvwxyz") for _ in range(12))


def query_registration_id(name: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, "v29-g7-4-query-" + name))


def callback_registration_id(name: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, "v29-g7-4-callback-" + name))


def register_query(connection, loader, *, name: str, template_id: str, role: str,
                   scope: str, max_rows: int, max_bytes: int, timeout_ms: int,
                   sql_override: str | None = None,
                   param_digest_override: str | None = None) -> dict:
    """Register one query through the loader-only step-26 entry.

    The closed envelope key set is exactly the twelve keys the step-26
    function requires; it derives `created_by` from its own session user.
    """
    sql = sql_override if sql_override is not None else TEMPLATES[template_id]
    query_id = query_registration_id(name)
    params = 2
    columns = 2
    # `created_by` is derived by the registrar from session_user; the closed
    # envelope key set is exactly the twelve keys the function requires.
    return g5.call_function(
        loader, "SELECT pgagent_wasm.host_query_register(%s)",
        registry._apply_envelope(
            v="1", query_id=query_id, query_version=1, sql_text=sql,
            sql_digest=sha256(sql.encode()),
            param_schema_digest=param_digest_override or param_schema_digest(template_id, params),
            result_schema_digest=result_schema_digest(template_id, columns),
            role_name=role, max_rows=max_rows, max_bytes=max_bytes,
            timeout_ms=timeout_ms, supersedes_query_version=None,
        ),
    )


def register_query_version(connection, loader, *, name: str, query_id: str,
                           version: int, template_id: str, role: str, scope: str,
                           max_rows: int, max_bytes: int, timeout_ms: int) -> dict:
    """Register the successor version of an existing query registration."""
    sql = TEMPLATES[template_id]
    return g5.call_function(
        loader, "SELECT pgagent_wasm.host_query_register(%s)",
        registry._apply_envelope(
            v="1", query_id=query_id, query_version=version, sql_text=sql,
            sql_digest=sha256(sql.encode()),
            param_schema_digest=param_schema_digest(template_id, 2),
            result_schema_digest=result_schema_digest(template_id, 2),
            role_name=role, max_rows=max_rows, max_bytes=max_bytes,
            timeout_ms=timeout_ms, supersedes_query_version=version - 1,
        ),
    )


def register_query_callback(connection, loader, *, name: str, query_id: str,
                            scope: str) -> str:
    """Bind a principal scope to a registered query through the callback catalog."""
    registration_id = callback_registration_id(name)
    with connection.cursor() as cursor:
        cursor.execute("SELECT (pg_catalog.now() + interval '1 hour')::text")
        expires = cursor.fetchone()[0]
        cursor.execute(
            "SELECT pgagent_wasm.host_callback_binding_digest(%s::uuid, %s, %s, %s, %s, %s, %s, %s::timestamptz)",
            (registration_id, 1, "query", query_id, QUERY_OP, "fiber", scope, expires),
        )
        binding = cursor.fetchone()[0]
    connection.commit()
    registered = g5.call_function(
        loader, "SELECT pgagent_wasm.host_callback_register(%s)",
        registry._apply_envelope(
            v="1", registration_id=registration_id, registration_version=1,
            target_kind="query", artifact_approval_id=query_id, op=QUERY_OP,
            resource="fiber", principal_scope=scope, expires_at=expires,
            registration_digest=binding, supersedes_registration_version=None,
        ),
    )
    check(registered["disposition"] == "committed", f"query callback {name}: {registered}")
    return binding


def register_invoke_callback(connection, loader, *, name: str, approval: str,
                             scope: str, op: str = "invoke") -> str:
    registration_id = str(uuid.uuid5(uuid.NAMESPACE_URL, "v29-g7-4-invoke-" + name))
    with connection.cursor() as cursor:
        cursor.execute("SELECT (pg_catalog.now() + interval '1 hour')::text")
        expires = cursor.fetchone()[0]
        cursor.execute(
            "SELECT pgagent_wasm.host_callback_binding_digest(%s::uuid, %s, %s, %s, %s, %s, %s, %s::timestamptz)",
            (registration_id, 1, "invoke", approval, op, "fiber", scope, expires),
        )
        binding = cursor.fetchone()[0]
    connection.commit()
    registered = g5.call_function(
        loader, "SELECT pgagent_wasm.host_callback_register(%s)",
        registry._apply_envelope(
            v="1", registration_id=registration_id, registration_version=1,
            target_kind="invoke", artifact_approval_id=approval, op=op,
            resource="fiber", principal_scope=scope, expires_at=expires,
            registration_digest=binding, supersedes_registration_version=None,
        ),
    )
    check(registered["disposition"] == "committed", f"invoke callback {name}: {registered}")
    return binding


def live_registrations(connection) -> list[dict]:
    """Every live callback row of both target kinds.

    The policy commitment spans the whole live set, before principal
    filtering, so adding, replacing or revoking any registration invalidates
    the policy published for the previous set. Reading it from the catalog here
    is the same enumeration the native prefetch performs.
    """
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT r.registration_id::text, r.registration_version, r.target_kind,"
            " r.artifact_approval_id, r.registration_digest, r.principal_scope,"
            " (extract(epoch FROM r.expires_at) * 1000000)::bigint"
            " FROM pgagent_wasm.host_callback_registrations AS r"
            " WHERE r.status = 'registered'"
            "   AND r.expires_at > pg_catalog.now()"
            "   AND r.registration_version = ("
            "         SELECT max(latest.registration_version)"
            "           FROM pgagent_wasm.host_callback_registrations AS latest"
            "          WHERE latest.registration_id = r.registration_id)"
            " ORDER BY r.resource, r.registration_id, r.registration_version"
        )
        rows = [
            {
                "registration_id": row[0], "registration_version": int(row[1]),
                "target_kind": row[2], "artifact_approval_id": row[3],
                "registration_digest": row[4], "principal_scope": row[5],
                "expires_micros": int(row[6]),
            }
            for row in cursor.fetchall()
        ]
    connection.commit()
    return rows


def live_callback_digests(connection) -> list[str]:
    return sorted(row["registration_digest"] for row in live_registrations(connection))


def query_commitment_line(query_id: str, query_version: int, target_kind: str,
                          handle: str) -> str:
    """One query registration's line in the policy commitment.

    It binds the **versioned** identity: the query version, the `target_kind`
    that authorizes it, and the durable handle digest of exactly that version.
    """
    body = f"{query_id}\n{query_version}\n{target_kind}\n{handle}"
    return domain_digest(QUERY_COMMITMENT_DOMAIN, body)


def registration_set_commitment(connection) -> str:
    """The whole live registration-set commitment, recomputed independently.

    With no live query registration this is the legacy G7-3 value: SHA-256 over
    the sorted callback registration digests, so the invoke-only gates are
    unchanged. As soon as one query registration is live the set is
    domain-separated and every callback digest and query line contributes.
    """
    rows = live_registrations(connection)
    # The legacy branch hashes the SORTED callback digests, exactly as G7-3 did.
    callback_digests = sorted(row["registration_digest"] for row in rows)
    query_lines = []
    for row in rows:
        if row["target_kind"] != "query":
            continue
        query_id = row["artifact_approval_id"]
        registration = registration_row(connection, query_id)
        template_id = next(
            (name for name, sql in TEMPLATES.items() if sql == registration[1]), "")
        handle = handle_digest(
            query_id=query_id, query_version=registration[0], template_id=template_id,
            sql_digest=registration[2], param_digest=registration[3],
            result_digest=registration[4], role_name=registration[5],
            max_rows=registration[6], max_bytes=registration[7], timeout_ms=registration[8],
            principal_scope=row["principal_scope"], expires_micros=row["expires_micros"],
        )
        query_lines.append(query_commitment_line(
            query_id, registration[0], row["target_kind"], handle))
    if not query_lines:
        return (sha256(callback_digests[0].encode()) if len(callback_digests) == 1
                else sha256("\n".join(callback_digests).encode()))
    lines = sorted(callback_digests + query_lines)
    return domain_digest(QUERY_SET_COMMITMENT_DOMAIN, "\n".join(lines))


def publish_policy(connection, loader, *, name: str, commitment: str | None = None) -> str:
    """Publish a qualification policy bound to the live registration set.

    `commitment` overrides the value only to prove that a drifted commitment is
    refused; every positive case binds the real catalog commitment.
    """
    callback_set = commitment if commitment is not None else registration_set_commitment(connection)
    policy_id = str(uuid.uuid5(uuid.NAMESPACE_URL, "v29-g7-4-policy-" + name))
    published = g5.call_function(
        loader, "SELECT pgagent_wasm.host_import_policy_publish(%s)",
        registry._policy_envelope(
            policy_id,
            host_runtime_manifest_digest=host_manifest()["manifest_digest"],
            resolver_manifest_digest=host_gate.HOST_RESOLVER,
            native_build_digest=reentry_gate._native_build_identity(),
            callback_set_digest=callback_set,
            qualification_cluster_nonce="g7-4-live-" + name,
        ),
    )
    check(published["disposition"] == "committed", f"policy publish {name}: {published}")
    return policy_id


def root_payload(host: dict, policy_id: str, request: bytes) -> bytes:
    payload = {
        "v": 1,
        "policy_id": policy_id,
        "admission_id": host["admission"],
        "logical_artifact_id": host["logical"],
        "build_id": host["build"],
        "input_b64": base64.b64encode(request).decode(),
        "budget": {
            "depth": 1,
            "fuel": 1_000_000_000,
            "input_bytes": 1048576,
            "memory_bytes": 16777216,
            "output_bytes": 1048576,
            "table_elements": 1024,
        },
    }
    payload.update(host["identity"])
    return registry._apply_envelope(**payload)


def output_of(document: dict) -> bytes:
    check(document.get("disposition") == "ok", f"not ok: {document}")
    return base64.b64decode(document["output_b64"])


def query_logs(connection) -> list[tuple]:
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT l.step_execution_id::text, l.query_seq, l.query_id::text, l.handle_digest,"
            " l.params_digest, l.result_digest, l.snapshot_digest, l.row_count, l.byte_count,"
            " l.outcome, f.root_step_execution_id::text, f.parent_step_execution_id::text,"
            " f.depth, f.backend_pid, f.snapshot_digest"
            " FROM pgagent_wasm.step_query_logs AS l"
            " JOIN pgagent_wasm.step_execution_links AS f"
            "   ON f.step_execution_id = l.step_execution_id"
            " ORDER BY f.depth, l.step_execution_id, l.query_seq"
        )
        rows = cursor.fetchall()
    connection.commit()
    return rows


BUSINESS_TABLES = (
    "scopes", "installs", "fibers", "episodes", "contributions", "pins",
    "runs", "effects", "events", "event_allocator", "requests", "debts",
    "debt_resolutions", "successor_readiness", "session_bindings",
    "compensation_policies", "operator_approvals", "operator_reconcile_windows",
)
HOST_TABLES = (
    "host_import_policy", "host_callback_registrations", "query_registrations",
    "step_execution_links", "step_query_logs",
)


def _snapshot(connection, schema, tables) -> dict:
    """Sorted row fingerprints detect updates too. Never close the caller's transaction."""
    snapshot = {}
    with connection.cursor() as cursor:
        for table in tables:
            cursor.execute(f"SELECT to_jsonb(t)::text FROM {schema}.{table} AS t")
            snapshot[table] = sorted(sha256(row[0].encode()) for row in cursor.fetchall())
    return snapshot


def business_snapshot(connection) -> dict:
    return _snapshot(connection, "v29_cordis", BUSINESS_TABLES)


def host_snapshot(connection) -> dict:
    return _snapshot(connection, "pgagent_wasm", HOST_TABLES)


def root_query_logs(connection, root_step_id: str) -> list[tuple]:
    """The query logs of one root tree, in per-step sequence order.

    The table accumulates rows from earlier roots, and ordering the whole table
    by depth would put a previous root's child row last, so every assertion
    here is scoped to the root under test.
    """
    return [row for row in query_logs(connection) if row[10] == root_step_id]


def registration_row(connection, query_id: str) -> tuple:
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT query_version, sql_text, sql_digest, param_schema_digest,"
            " result_schema_digest, role_name, max_rows, max_bytes, timeout_ms, status"
            " FROM pgagent_wasm.query_registrations WHERE query_id = %s::uuid"
            " ORDER BY query_version DESC LIMIT 1",
            (query_id,),
        )
        row = cursor.fetchone()
    connection.commit()
    return row


def callback_scope(connection, query_id: str) -> tuple[str, int]:
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT principal_scope, (extract(epoch FROM expires_at) * 1000000)::bigint"
            " FROM pgagent_wasm.host_callback_registrations"
            " WHERE target_kind = 'query' AND artifact_approval_id = %s"
            " ORDER BY registration_version DESC LIMIT 1",
            (query_id,),
        )
        row = cursor.fetchone()
    connection.commit()
    return row[0], int(row[1])


# ---------------------------------------------------------------------------
# Live cases
# ---------------------------------------------------------------------------
def live() -> int:
    budget, reason = reentry_gate.build_inputs()
    if budget is None or reason:
        for section in SECTIONS:
            not_run(section, reason or "native harness unavailable")
        return 2
    package = ROOT / "v29/.scratch/g7-2/package"
    binaries = sorted(package.rglob("*.dylib")) + sorted(package.rglob("*.so"))
    missing = _need_inputs()
    if not binaries or binaries[0].read_bytes() != budget.ensure_library().read_bytes():
        missing = "G7 staged library missing or different from the local native build"
    if missing:
        for section in SECTIONS:
            not_run(section, missing)
        return 2

    try:
        query_guest = build_query_guest()
    except Exception as exc:  # pragma: no cover - environment dependent
        for section in SECTIONS:
            not_run(section, f"query guest build failed: {exc}")
        return 2

    _case_entry_key()
    cluster = migrations.ScratchCluster.create(str(uuid.uuid4()), "g7-query")
    try:
        reentry_gate.stage_host_extension(cluster.install_dir)
        connection = cluster.connect()
        try:
            migrations._apply_registered_steps(connection, migrations._load_step_registry(profile="g7"))
            with connection.cursor() as cursor:
                cursor.execute("DROP EXTENSION IF EXISTS pgagent_wasm")
                # An actual extowner, demoted before qualification so that the
                # owner predicate is tested independently of rolsuper.
                cursor.execute("CREATE ROLE v29_query_installer NOLOGIN SUPERUSER")
                cursor.execute("SET LOCAL ROLE v29_query_installer")
                cursor.execute("CREATE EXTENSION pgagent_wasm VERSION '1.0.0'")
                cursor.execute("ALTER EXTENSION pgagent_wasm UPDATE TO '1.1.0'")
                cursor.execute("RESET ROLE")
                cursor.execute("ALTER ROLE v29_query_installer NOSUPERUSER NOBYPASSRLS")
                cursor.execute("CREATE ROLE v29_query_super NOLOGIN SUPERUSER")
                cursor.execute("CREATE ROLE v29_query_bypass NOLOGIN NOSUPERUSER BYPASSRLS")
            connection.commit()
            cas = ROOT / "v29/.scratch/g7-query-cas"
            cas.mkdir(mode=0o700, parents=True, exist_ok=True)
            with connection.cursor() as cursor:
                cursor.execute("ALTER DATABASE " + cluster.database + " SET pgagent_wasm.cas_root = %s", (str(cas),))
                logins = {}
                for login, group in (("loader", "v29_loader_admin"),
                                     ("migration", "v29_migration_admin"),
                                     ("plain", "v29_readonly")):
                    name = "v29t_" + uuid.uuid4().hex[:12]
                    cursor.execute("CREATE ROLE " + name
                                   + " LOGIN INHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS")
                    cursor.execute("GRANT " + group + " TO " + name)
                    logins[login] = name
            connection.commit()
            connection.close()
            connection = cluster.connect()
            loader = cluster.connect(login=logins["loader"])
            migration = cluster.connect(login=logins["migration"])
            plain = cluster.connect(login=logins["plain"])
            try:
                capability_gate._register_contracts(migration)
                g5.arm(connection, str(cas))
                scope = capability_gate._principal(connection)

                # Fixture roles: a privileged owner that never executes a query
                # and two restricted LOGIN identities used as the RLS control.
                owner_role = "v29_query_owner_" + _role_suffix()
                first_role = "v29_query_first_" + _role_suffix()
                second_role = "v29_query_second_" + _role_suffix()
                with connection.cursor() as cursor:
                    cursor.execute("CREATE ROLE " + owner_role
                                   + " NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS")
                    for role in (first_role, second_role):
                        cursor.execute("CREATE ROLE " + role
                                       + " LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS")
                connection.commit()
                provision_fixture(connection, owner_role=owner_role, first_role=first_role,
                                  second_role=second_role,
                                  rows=[(1, 1, 10), (2, 1, 20), (3, 2, 30), (4, 2, 40)])

                query_host = reentry_gate._admit_host(connection, loader, cas,
                                                      query_guest.read_bytes(),
                                                      "q4-query-host", "c17", budget)
                # Cordis permits a single root. Install the real dispute fixture
                # first, then place the host provider under its active root.
                setup = _prepare_dispute(cluster)
                with connection.cursor() as cursor:
                    cursor.execute("SELECT fiber_id, current_episode_id FROM v29_cordis.fibers "
                                   "WHERE owner_fiber_id IS NULL")
                    (root,) = cursor.fetchall()
                connection.commit()
                previous = reentry_gate._ROOT_FIBER, reentry_gate._ROOT_EPISODE
                try:
                    reentry_gate._ROOT_FIBER, reentry_gate._ROOT_EPISODE = root
                    reentry_gate._ensure_identity(connection, query_host)
                finally:
                    reentry_gate._ROOT_FIBER, reentry_gate._ROOT_EPISODE = previous
                # The nested read needs a child that holds the query import.
                # The already-approved guest serves as its own child: one
                # approved artifact, registered as a second callback target.
                child_host = query_host

                _case_mixed(connection, loader, query_host, scope, first_role, root, cas, budget)
                _case_registration(connection, loader, plain, query_host, scope,
                                   first_role, second_role)
                _case_drift(connection, loader, query_host, scope, first_role)
                _case_rls(cluster, connection, loader, query_host, scope,
                          first_role, second_role, owner_role, root, cas)
                _case_snapshot(connection, loader, query_host, child_host, scope,
                               first_role, cluster)
                _case_caps(connection, loader, query_host, scope, first_role)
                _case_log(connection, loader, query_host, child_host, scope, first_role)
                _case_interrupt(connection, loader, query_host, scope, first_role, cluster)
                _case_isolation(connection, loader, query_host, scope, first_role, setup)
                _case_attempt_binding(connection, loader, query_host, scope, first_role)
                _case_m8r()
                print("test_g7_query: all live cases passed")
                return 0
            finally:
                for handle in (loader, migration, plain):
                    handle.close()
        finally:
            connection.close()
    finally:
        cluster.destroy()


MIXED_DIRECTIONS = (
    ("c17", "g71-c17-host", "rust", "g6-2-rust"),
    ("rust", "g71-rust-host", "c17", "g62-c17"),
)


def _declared(folder):
    return ROOT / "v29/.scratch" / folder / "build/declared.wasm"


def _need_inputs() -> str:
    for _, caller, _, callee in MIXED_DIRECTIONS:
        for folder in (caller, callee):
            if not _declared(folder).is_file():
                return f"missing mixed-grant guest: {folder}"
    if not (CRATE / "resolver/target/release/pgagent_wasm_resolver").is_file():
        return "pinned admit-host resolver binary is absent (not built)"
    if not QUERY_GUEST_SOURCE.is_file():
        return f"query guest fixture source is absent: {QUERY_GUEST_SOURCE}"
    return ""


def _case_entry_key():
    # Only one version per ID is issued. Test ties on the production Rust
    # key itself, without weakening catalog constraints or duplicating its sort.
    binary = QUERY_GUEST_BUILD / "entry-order-tests"
    subprocess.run(["rustc", "+1.99.1", "--edition=2024", "--test", str(CRATE / "src/entry_order.rs"),
                    "-o", str(binary)], check=True)
    result = subprocess.run([str(binary), "--format=pretty"], text=True, capture_output=True)
    check(result.returncode == 0, f"entry order tests: {result.stdout} {result.stderr}")
    for name in ("registration_id_precedes_version_and_op", "numeric_version_precedes_op",
                 "op_breaks_equal_id_and_version"):
        check(f"test tests::{name} ... ok" in result.stdout, f"missing ordering probe {name}")
        print(f"  Q01 entry key: {name} ok")


def _case_mixed(connection, loader, query_host, scope, first_role, root, cas, budget):
    """Legacy host guests only consume entry zero, even with a live query grant."""
    golden = json.loads((ROOT / "v29/wasm/vectors/golden.json").read_text())
    case = next(c for c in golden["cases"] if c["id"] == "GOLD-DISPATCH-N-0000000000000042")
    request = base64.b64decode(case["request"]["data"])
    expected = base64.b64decode(case["response"]["data"])
    name = "mixed-query"
    registered = register_query(connection, loader, name=name, template_id="scoped_rows_v1",
                                role=first_role, scope=scope, max_rows=8, max_bytes=1024, timeout_ms=1000)
    check(registered["disposition"] == "committed", "mixed query registration")
    register_query_callback(connection, loader, name=name, query_id=query_registration_id(name), scope=scope)
    approvals = {}
    for lang, caller, child_lang, callee in MIXED_DIRECTIONS:
        label = "mixed-" + lang
        host = reentry_gate._admit_host(connection, loader, cas, _declared(caller).read_bytes(),
                                       label + "-host", lang, budget)
        saved = reentry_gate._ROOT_FIBER, reentry_gate._ROOT_EPISODE
        try:
            reentry_gate._ROOT_FIBER, reentry_gate._ROOT_EPISODE = root
            reentry_gate._ensure_identity(connection, host)
        finally:
            reentry_gate._ROOT_FIBER, reentry_gate._ROOT_EPISODE = saved
        child = reentry_gate._admit_core(connection, loader, cas, _declared(callee).read_bytes(),
                                        label + "-core", child_lang, budget)
        approvals[child_lang] = child["approval"]
        register_invoke_callback(connection, loader, name=label, approval=child["approval"], scope=scope)
        grants = sorted(live_registrations(connection), key=lambda row: row["registration_id"])
        check([g["target_kind"] for g in grants] == ["query", "invoke"]
              and all(g["principal_scope"] == scope for g in grants), f"{label}: query UUID sorts first")
        policy = publish_policy(connection, loader, name=label)
        report = reentry_gate._execute_host(connection, root_payload(query_host, policy, b"x"))
        check(output_of(report) == b"12", f"{label}: both grants issued, invoke first")
        doc = reentry_gate._execute_host(connection, root_payload(host, policy, request))
        check(doc.get("entered") == 1 and doc.get("disposition") == "ok", f"{label}: {doc}")
        check(output_of(doc) == expected, f"{label}: legacy guest returned exact core output")
        with connection.cursor() as cursor:
            cursor.execute("SELECT count(DISTINCT step_execution_id) FROM pgagent_wasm.step_execution_links "
                           "WHERE parent_step_execution_id=%s::uuid AND depth=2", (doc["step_execution_id"],))
            check(cursor.fetchone()[0] == 2, f"{label}: both core invocations ran")
        connection.commit()
        check(not root_query_logs(connection, doc["step_execution_id"]), "legacy guest issued no query")
        revoked = g5.call_function(loader, "SELECT pgagent_wasm.host_callback_revoke(%s)",
                                   registry._apply_envelope(v="1", registration_id=grants[1]["registration_id"]))
        check(revoked["disposition"] == "committed", f"{label}: revoke invoke")
        print(f"  mixed {lang}->{child_lang} UUID_order=21 wire_order=12 children=2 golden=ok")

    # Insert in reverse UUID order. Alphabetical op order also conflicts with
    # registration order. The two core targets have different approvals.
    check(approvals["c17"] != approvals["rust"], "distinct mixed invoke targets")
    register_invoke_callback(connection, loader, name="b", approval=approvals["rust"], scope=scope, op="alpha")
    register_invoke_callback(connection, loader, name="a", approval=approvals["c17"], scope=scope, op="zulu")
    grants = sorted(live_registrations(connection), key=lambda row: row["registration_id"])
    check([(g["target_kind"], g["artifact_approval_id"]) for g in grants] == [
        ("query", query_registration_id(name)), ("invoke", approvals["c17"]), ("invoke", approvals["rust"])],
        "catalog UUID order is query, C17, Rust")
    policy = publish_policy(connection, loader, name="mixed-three")
    report = reentry_gate._execute_host(connection, root_payload(query_host, policy, b"o"))
    check(output_of(report) == b"1\x04zulu1\x05alpha2\x0aquery_rows",
          "wire is ordered by kind then registration ID, not insertion, op or opaque handle")
    print("  Q01 mixed UUID_order=211 wire=1:zulu,1:alpha,2:query_rows targets=c17,rust")
    for grant in grants[1:]:
        revoked = g5.call_function(loader, "SELECT pgagent_wasm.host_callback_revoke(%s)",
                                   registry._apply_envelope(v="1", registration_id=grant["registration_id"]))
        check(revoked["disposition"] == "committed", "revoke mixed target")
    reset_query_grants(connection, loader, scope)


def _case_registration(connection, loader, plain, host, scope, first_role, second_role) -> None:
    """Q01: registration is loader-only and frozen to the reviewed statements."""
    ok = register_query(connection, loader, name="rows", template_id="scoped_rows_v1",
                        role=first_role, scope=scope, max_rows=64, max_bytes=4096,
                        timeout_ms=1000)
    check(ok["disposition"] == "committed", f"the approved statement registers: {ok}")
    check(ok["sql_digest"] == sha256(TEMPLATES["scoped_rows_v1"].encode()),
          "the registrar recomputes the SQL digest")

    # An ordinary LOGIN role may not register anything. The ACL refuses the
    # call outright, before the function body can even produce a document.
    plain_envelope = registry._apply_envelope(
        v="1", query_id=query_registration_id("plain"), query_version=1,
        sql_text=TEMPLATES["scoped_rows_v1"],
        sql_digest=sha256(TEMPLATES["scoped_rows_v1"].encode()),
        param_schema_digest=param_schema_digest("scoped_rows_v1", 2),
        result_schema_digest=result_schema_digest("scoped_rows_v1", 2),
        role_name=first_role, max_rows=8, max_bytes=1024, timeout_ms=1000,
        supersedes_query_version=None,
    )
    denied_code = None
    try:
        with plain.cursor() as cursor:
            cursor.execute("SELECT pgagent_wasm.host_query_register(%s)", (plain_envelope,))
            cursor.fetchone()
    except Exception as exc:  # raised as InsufficientPrivilege
        denied_code = getattr(exc, "pgcode", None)
    plain.rollback()
    check(denied_code == "42501",
          f"an ordinary LOGIN role cannot execute the registrar: {denied_code}")
    with plain.cursor() as cursor:
        cursor.execute("SELECT count(*) FROM pgagent_wasm.query_registrations"
                       " WHERE query_id = %s::uuid", (query_registration_id("plain"),))
        leaked = cursor.fetchone()[0]
    plain.rollback()
    check(leaked == 0, "the refused registration left no row")

    # Direct table DML is not available to the runtime roles either.
    with plain.cursor() as cursor:
        try:
            cursor.execute("INSERT INTO pgagent_wasm.query_registrations VALUES (DEFAULT)")
            denied_code = None
        except Exception as exc:
            denied_code = getattr(exc, "pgcode", None)
        plain.rollback()
    check(denied_code == "42501", "a plain role cannot write query_registrations directly")

    # Every unsafe statement shape is refused by the live native path. The
    # registrar stores reference text, so the refusal that matters is native:
    # the statement is not in the frozen template set and can never resolve.
    # These are real registrations that a root then attempts to execute.
    unsafe = {
        "arbitrary": "SELECT * FROM pgagent_wasm.query_registrations",
        "multi": TEMPLATES["scoped_rows_v1"] + "; SELECT 1",
        "writing_cte": (
            "WITH w AS (INSERT INTO g7_query_fixture.scoped_rows VALUES (99,1,1) RETURNING row_id) "
            "SELECT row_id FROM w"
        ),
        "dml": "UPDATE g7_query_fixture.scoped_rows SET value = 0",
        "ddl": "CREATE TABLE g7_query_fixture.other (x integer)",
        "volatile": "SELECT random()::int4, 1",
        "writer": "SELECT v29_cordis.g4_report_execution_debt(NULL), 1",
        "role_switch": "SET LOCAL ROLE " + second_role,
        "session_auth": "SET SESSION AUTHORIZATION " + second_role,
    }
    for label, sql in unsafe.items():
        unsafe_name = f"unsafe-{label}"
        _expect_preflight_refusal(connection, loader, host, scope, unsafe_name,
                                  first_role, "query_sql_not_allowed", sql)


def _expect_preflight_refusal(connection, loader, host, scope, name, role, reason, sql=None):
    reset_query_grants(connection, loader, scope)
    registered = register_query(connection, loader, name=name, template_id="scoped_rows_v1",
                                role=role, scope=scope, max_rows=8, max_bytes=1024,
                                timeout_ms=1000, sql_override=sql)
    check(registered["disposition"] == "committed", f"{name}: registration: {registered}")
    register_query_callback(connection, loader, name=name,
                            query_id=query_registration_id(name), scope=scope)
    policy = publish_policy(connection, loader, name=name)
    before = host_snapshot(connection)
    connection.commit()
    doc = reentry_gate._execute_host(connection, root_payload(host, policy, b"q1:0"))
    check(doc.get("disposition") == "refused" and doc.get("reason_code") == reason,
          f"{name}: expected {reason}: {doc}")
    check(doc.get("entered") == 0, f"{name}: no guest entry: {doc}")
    check(host_snapshot(connection) == before, f"{name}: no frame or log was added")
    connection.commit()
    print(f"  {name}: {reason} entered=0 frame_delta=0 log_delta=0")


def _case_drift(connection, loader, host, scope, first_role) -> None:
    """Policy drift: a successor query version invalidates the old policy.

    Two negatives are proved here. First, a commitment that omits a live
    registration is refused before any guest runs. Second, and more important,
    a **successor query version** changes the versioned commitment, so a policy
    published for the previous version no longer authorizes a root: the replaced
    body never executes and no guest is entered.
    """
    reset_query_grants(connection, loader, scope)
    name = "drift"
    query_id = query_registration_id(name)
    registered = register_query(connection, loader, name=name,
                                 template_id="scoped_rows_v1", role=first_role,
                                 scope=scope, max_rows=8, max_bytes=1024, timeout_ms=1000)
    check(registered["disposition"] == "committed", f"drift registration: {registered}")
    register_query_callback(connection, loader, name=name, query_id=query_id, scope=scope)

    # A commitment that omits the newest registration is refused. With only this
    # one live registration, omitting it leaves an empty set, so an extra
    # registration is added first to give the stale commitment real content.
    other_name = "drift-other"
    other_query = query_registration_id(other_name)
    register_query(connection, loader, name=other_name, template_id="scoped_rows_v1",
                   role=first_role, scope=scope, max_rows=8, max_bytes=1024, timeout_ms=1000)
    other_binding = register_query_callback(connection, loader, name=other_name,
                                            query_id=other_query, scope=scope)
    stale = [other_binding]
    drifted = publish_policy(connection, loader, name=name,
                             commitment=sha256("\n".join(sorted(stale)).encode()))
    document = reentry_gate._execute_host(connection, root_payload(host, drifted, b"q1:0"))
    check(document.get("reason_code") == "callback_set_mismatch",
          f"a drifted commitment is refused: {document}")
    check(document.get("entered", 0) == 0,
          "no guest is entered on the drifted-commitment path")

    # Bind a real policy to the current version, then replace the query body
    # with a successor version. The old policy must stop working.
    current = publish_policy(connection, loader, name=name + "-current")
    baseline = reentry_gate._execute_host(connection, root_payload(host, current, b"q1:0"))
    check(baseline.get("disposition") == "ok",
          f"the policy bound to the current version executes: {baseline}")

    successor = register_query_version(
        connection, loader, name=name, query_id=query_id, version=2,
        template_id="scoped_rows_v1", role=first_role, scope=scope,
        max_rows=8, max_bytes=1024, timeout_ms=1000,
    )
    check(successor["disposition"] == "committed", f"successor version: {successor}")
    check(registration_row(connection, query_id)[0] == 2,
          "the live query version is now 2")

    after = reentry_gate._execute_host(connection, root_payload(host, current, b"q1:0"))
    check(after.get("reason_code") == "callback_set_mismatch",
          f"a successor version invalidates the old policy: {after}")
    check(after.get("entered", 0) == 0,
          "no guest is entered when the query version drifted")

    # Rebinding to the successor version restores execution, which proves the
    # refusal was the commitment and not a broken policy.
    rebound = publish_policy(connection, loader, name=name + "-successor")
    restored = reentry_gate._execute_host(connection, root_payload(host, rebound, b"q1:0"))
    check(restored.get("disposition") == "ok",
          f"rebinding to the successor version restores execution: {restored}")


def _case_rls(cluster, connection, loader, host, scope, first_role, second_role, owner_role,
              root, cas) -> None:
    """Q02: the declared role, fixed search path and enforced RLS."""
    reset_query_grants(connection, loader, scope)
    with connection.cursor() as cursor:
        cursor.execute("CREATE ROLE v29_query_member NOLOGIN INHERIT NOSUPERUSER NOBYPASSRLS")
        cursor.execute(f"GRANT {owner_role} TO v29_query_member")
    connection.commit()
    for role, suffix in (("v29_query_super", "superuser"),
                         ("v29_query_bypass", "bypassrls"),
                         ("v29_query_installer", "extension_owner"),
                         ("v29_wasm_extension_owner", "extension_owner"),
                         (owner_role, "relation_owner"),
                         ("v29_query_member", "relation_owner")):
        _expect_preflight_refusal(connection, loader, host, scope, "role-" + role,
                                  role, "query_role_" + suffix)
    reset_query_grants(connection, loader, scope)
    name = "rls"
    query_id = query_registration_id(name)
    registered = register_query(connection, loader, name=name, template_id="scoped_rows_v1",
                                 role=first_role, scope=scope, max_rows=64,
                                 max_bytes=4096, timeout_ms=1000)
    check(registered["disposition"] == "committed", f"rls registration: {registered}")
    register_query_callback(connection, loader, name=name, query_id=query_id, scope=scope)
    policy = publish_policy(connection, loader, name=name)

    document = reentry_gate._execute_host(connection, root_payload(host, policy, b"q1:0"))
    rows = decode_result(output_of(document))
    check(rows == [(1, 10), (2, 20)], f"the query returns the declared role's rows: {rows}")

    # Matching WHERE alone is not RLS evidence. Ask for the other tenant's
    # existing keys under the very same grant, and require a logged success.
    _expect_hidden_rows(connection, host, policy, query_id, b"q2:0")

    # Independent control: a real restricted LOGIN sees exactly the same rows.
    first_login = _login_as(cluster, first_role)
    try:
        with first_login.cursor() as cursor:
            cursor.execute("SELECT current_user::text, session_user::text")
            control_user = cursor.fetchone()
            cursor.execute("SELECT row_id, value FROM g7_query_fixture.scoped_rows"
                           " ORDER BY row_id")
            control = [(int(a), int(b)) for a, b in cursor.fetchall()]
        first_login.commit()
    finally:
        first_login.close()
    check(control_user == (first_role, first_role), f"first control identity: {control_user}")
    check(control == rows,
          f"the independent LOGIN control agrees: {control} vs {rows}; "
          f"control identity={control_user} expected={first_role}")

    # The second principal sees a different set, so the policy really filters.
    second_login = _login_as(cluster, second_role)
    try:
        with second_login.cursor() as cursor:
            cursor.execute("SELECT current_user::text, session_user::text")
            second_user = cursor.fetchone()
            cursor.execute("SELECT row_id, value FROM g7_query_fixture.scoped_rows"
                           " ORDER BY row_id")
            other = [(int(a), int(b)) for a, b in cursor.fetchall()]
        second_login.commit()
    finally:
        second_login.close()
    check(second_user == (second_role, second_role), f"second control identity: {second_user}")
    check(other == [(3, 30), (4, 40)],
          f"the second principal sees only its own rows: {other}")
    check(not set(other) & set(rows), "the two principals' visible sets are disjoint")

    # A registration bound to another principal is not granted to this root.
    second_id = str(uuid.uuid4())
    foreign = "principal:" + second_id
    foreign_name = "rls-foreign"
    foreign_query = query_registration_id(foreign_name)
    registered = register_query(connection, loader, name=foreign_name,
                                 template_id="scoped_rows_v1", role=second_role,
                                 scope=foreign, max_rows=64, max_bytes=4096, timeout_ms=1000)
    check(registered["disposition"] == "committed", f"foreign registration: {registered}")
    register_query_callback(connection, loader, name=foreign_name,
                            query_id=foreign_query, scope=foreign)
    # Revoke this principal's own query grants, so the foreign registration is
    # the only live query target and the root holds no kind-2 handle at all.
    # A silent no-op here would turn the negative into a false pass.
    revoked_count = _revoke_own_query_callbacks(connection, loader, scope)
    check(revoked_count > 0,
          "the foreign negative actually revoked this principal's own grants")
    remaining = live_callback_digests(connection)
    check(len(remaining) == 1,
          f"only the foreign registration is still live: {len(remaining)}")
    foreign_policy = publish_policy(connection, loader, name=foreign_name)
    # Only the second principal has a grant. The first cannot acquire it.
    foreign_document = reentry_gate._execute_host(
        connection, root_payload(host, foreign_policy, b"q1:0"))
    check(foreign_document.get("disposition") == "refused",
          f"a root with no query grant cannot read: {foreign_document}")
    # The root guest still runs, but no kind-2 handle was ever issued for
    # another principal's registration, so the guest finds no query entry and
    # the root ends denied without ever reading the foreign rows.
    check(foreign_document.get("reason_code") == "guest_error",
          f"the refusal is a missing handle, not a foreign read: {foreign_document}")
    check(b"foreign" not in json.dumps(foreign_document).encode(),
          "the refusal document names no foreign principal")
    check(all(row[2] != foreign_query for row in query_logs(connection)),
          "the first principal never executed the second principal's registration")

    # Use the SAME policy and registration, now with a second authoritative
    # session binding, run, effect, pin and backend, not an edited envelope.
    second = cluster.connect()
    try:
        g5.arm(second, str(cas))
        second_host = {k: v for k, v in host.items() if k != "identity"}
        saved = reentry_gate._ROOT_FIBER, reentry_gate._ROOT_EPISODE
        try:
            reentry_gate._ROOT_FIBER, reentry_gate._ROOT_EPISODE = root
            identity = reentry_gate._ensure_identity(second, second_host, principal_id=second_id)
        finally:
            reentry_gate._ROOT_FIBER, reentry_gate._ROOT_EPISODE = saved
        check(identity["principal_id"] == second_id != host["identity"]["principal_id"]
              and identity["run_id"] != host["identity"]["run_id"], "distinct principal and run")
        own = reentry_gate._execute_host(second, root_payload(second_host, foreign_policy, b"q2:0"))
        check(own["observed_backend_pid"] == identity["backend_pid"] != document["observed_backend_pid"],
              "second native principal executes on its own backend")
        check(decode_result(output_of(own)) == other, "second native read equals its restricted LOGIN")
        logs = root_query_logs(second, own["step_execution_id"])
        check(len(logs) == 1 and logs[0][2] == foreign_query and logs[0][7] == 2,
              "the second principal actually used its own grant")
        _expect_hidden_rows(second, second_host, foreign_policy, foreign_query, b"q1:0")
        print("  Q02 native principals=2 controls=2 own_rows=2/2 crossed_rows=0/0")
    finally:
        second.close()


def _expect_hidden_rows(connection, host, policy, query_id, request):
    doc = reentry_gate._execute_host(connection, root_payload(host, policy, request))
    check(decode_result(output_of(doc)) == [], f"RLS must hide all rows for {request!r}")
    logs = root_query_logs(connection, doc["step_execution_id"])
    check(len(logs) == 1 and logs[0][2] == query_id and logs[0][7:10] == (0, 5, "ok")
          and logs[0][13] == doc["observed_backend_pid"], "crossed read really ran and logged zero rows")


def _login_as(cluster, role: str):
    """Open an independent session as the restricted role itself.

    The role is its own LOGIN identity, so `current_user` in the control
    session is the same role the native guard switches to. A member role would
    inherit the privileges but not the identity, and the RLS policy keys on
    `current_user`, so a member session would be a weaker control than the one
    the query actually runs under.

    The connection comes from the cluster helper, which is the single psycopg2
    loader this repository allows.
    """
    return cluster.connect(login=role)


def reset_query_grants(connection, loader, scope: str) -> None:
    """Leave no live query grant for this principal scope.

    The guest takes the first kind-2 entry of its wrapper, so several live
    query registrations would make which statement runs depend on registration
    order rather than on the case under test. Every case therefore starts from
    an empty grant set.
    """
    _revoke_own_query_callbacks(connection, loader, scope)
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT r.registration_digest"
            "  FROM pgagent_wasm.host_callback_registrations AS r"
            " WHERE r.target_kind = 'query' AND r.principal_scope = %s"
            "   AND r.status = 'registered'"
            "   AND r.expires_at > pg_catalog.now()"
            "   AND r.registration_version = ("
            "         SELECT max(latest.registration_version)"
            "           FROM pgagent_wasm.host_callback_registrations AS latest"
            "          WHERE latest.registration_id = r.registration_id)",
            (scope,),
        )
        own = [row[0] for row in cursor.fetchall()]
    connection.commit()
    check(own == [], f"no own query grant is still live: {own}")


def _revoke_own_query_callbacks(connection, loader, scope: str) -> int:
    """Revoke every query callback registered for this principal scope.

    Returns how many were revoked, so a caller that depends on a non-empty set
    can assert it rather than silently doing nothing.
    """
    with connection.cursor() as cursor:
        # Only the live version of each registration is revocable; an already
        # revoked registration is at its newest version and is left alone.
        cursor.execute(
            "SELECT r.registration_id::text"
            "  FROM pgagent_wasm.host_callback_registrations AS r"
            " WHERE r.target_kind = 'query' AND r.principal_scope = %s"
            "   AND r.status = 'registered'"
            "   AND r.registration_version = ("
            "         SELECT max(latest.registration_version)"
            "           FROM pgagent_wasm.host_callback_registrations AS latest"
            "          WHERE latest.registration_id = r.registration_id)",
            (scope,),
        )
        ids = [row[0] for row in cursor.fetchall()]
    connection.commit()
    for registration_id in ids:
        revoked = g5.call_function(
            loader, "SELECT pgagent_wasm.host_callback_revoke(%s)",
            registry._apply_envelope(v="1", registration_id=registration_id),
        )
        check(revoked["disposition"] == "committed",
              f"query callback revoke {registration_id}: {revoked}")
    return len(ids)


def _case_snapshot(connection, loader, host, child_host, scope, first_role, cluster) -> None:
    """Q03: parent and child read one REPEATABLE READ snapshot."""
    reset_query_grants(connection, loader, scope)
    name = "snapshot"
    query_id = query_registration_id(name)
    registered = register_query(connection, loader, name=name, template_id="scoped_rows_v1",
                                 role=first_role, scope=scope, max_rows=64,
                                 max_bytes=4096, timeout_ms=2000)
    check(registered["disposition"] == "committed", f"snapshot registration: {registered}")
    register_query_callback(connection, loader, name=name, query_id=query_id, scope=scope)
    # The child is a host guest, so it holds the query import. Its admitting
    # invoke registration uses the same (op, resource, principal scope) key as
    # the query grant, which is what lets the child inherit that grant under
    # the existing intersection rule.
    register_invoke_callback(connection, loader, name=name + "-child",
                                             approval=child_host["approval"], scope=scope,
                                             op=QUERY_OP)
    policy = publish_policy(connection, loader, name=name)

    # A concurrent session commits an update between the tree's two reads.
    holder = cluster.connect()
    try:
        document = reentry_gate._execute_host(connection, root_payload(host, policy, b"q1:0"))
        first_rows = decode_result(output_of(document))
        check(first_rows == [(1, 10), (2, 20)], f"the baseline read: {first_rows}")

        # The nested mode reads twice inside one tree; both reads must agree and
        # both must come from the tree's snapshot.
        nested = reentry_gate._execute_host(connection, root_payload(host, policy, b"n1:0"))
        check(nested.get("disposition") == "ok", f"the nested read runs: {nested}")
        payload = output_of(nested)
        check(len(payload) >= 4, "the joined reply carries its length prefix")
        parent_len = struct.unpack(">I", payload[:4])[0]
        check(len(payload) >= 4 + parent_len, "the joined reply is well formed")
        parent_part = payload[4:4 + parent_len]
        child_part = payload[4 + parent_len:]
        parent_rows = decode_result(parent_part)
        child_rows = decode_result(child_part)
        check(parent_rows == child_rows,
              f"parent and child read the same snapshot: {parent_rows} vs {child_rows}")

        logs = query_logs(connection)
        root_id = nested.get("step_execution_id")
        tree = [row for row in logs if row[10] == root_id]
        check(len(tree) == 2, f"the nested tree logged both reads: {len(tree)}")
        depths = sorted(row[12] for row in tree)
        check(depths == [1, 2], f"one root read and one child read: {depths}")
        parents = {row[11] for row in tree}
        check(parents == {None, root_id},
              f"the child read is attributed to the root: {parents}")
        snapshots = {row[6] for row in tree}
        pids = {row[13] for row in tree}
        check(len(snapshots) == 1, f"one snapshot digest for the whole tree: {snapshots}")
        check(len(pids) == 1, f"one backend for the whole tree: {pids}")

        # A real concurrent commit BETWEEN the parent's read and the child's
        # read of ONE tree.
        #
        # The ordering is deterministic, not timing-dependent. A plain SELECT
        # never blocks on a row lock, so a row lock cannot hold the tree
        # mid-flight. Instead the other backend takes an ACCESS EXCLUSIVE lock
        # on `step_query_logs`: the tree's parent read completes, its log insert
        # then blocks, and the child's read has not happened yet. The block is
        # observed in `pg_locks` before the fixture update is committed, so an
        # unobserved synchronization point is a failure, never a pass.
        # The tree MUST run on the connection whose backend pid the authoritative
        # identity is bound to; a fresh connection would be refused with
        # identity_mismatch before any read happened. The holder and the
        # observer are therefore separate connections.
        tree_connection = connection
        tree_pid = connection.get_backend_pid()
        observer = cluster.connect()
        outcome: dict = {}

        def run_tree() -> None:
            try:
                outcome["document"] = reentry_gate._execute_host(
                    tree_connection, root_payload(host, policy, b"n1:0"),
                    statement_timeout_ms=30000)
            except Exception as exc:  # recorded, never hidden
                outcome["error"] = exc

        worker = threading.Thread(target=run_tree)
        try:
            with holder.cursor() as cursor:
                cursor.execute("BEGIN")
                cursor.execute("LOCK TABLE pgagent_wasm.step_query_logs IN ACCESS EXCLUSIVE MODE")
            # The tree must already be running for the block to exist.
            worker.start()
            blocked = False
            deadline = time.monotonic() + 25.0
            while time.monotonic() < deadline:
                with observer.cursor() as cursor:
                    cursor.execute(
                        "SELECT count(*) FROM pg_locks"
                        " WHERE relation = to_regclass('pgagent_wasm.step_query_logs')"
                        "   AND NOT granted AND pid = %s", (tree_pid,))
                    waiting = cursor.fetchone()[0]
                observer.rollback()
                if waiting > 0:
                    blocked = True
                    break
                if "error" in outcome or "document" in outcome:
                    break
                time.sleep(0.05)
            check(blocked,
                  "the tree was observed blocked between its parent and child reads")

            # The commit now lands strictly between the two reads.
            with holder.cursor() as cursor:
                cursor.execute(
                    "UPDATE g7_query_fixture.scoped_rows SET value = 999 WHERE row_id = 1")
            holder.commit()
            worker.join(timeout=40)
            check(not worker.is_alive(), "the blocked tree resumed and finished")
            check("error" not in outcome, f"the tree raised: {outcome.get('error')}")
            interleaved = outcome["document"]
        finally:
            holder.rollback()
            observer.close()
            if worker.is_alive():
                worker.join(timeout=40)

        check(interleaved.get("disposition") == "ok",
              f"the tree with a concurrent commit still runs: {interleaved}")
        payload = output_of(interleaved)
        parent_len = struct.unpack(">I", payload[:4])[0]
        interleaved_parent = decode_result(payload[4:4 + parent_len])
        interleaved_child = decode_result(payload[4 + parent_len:])
        check(interleaved_parent == [(1, 10), (2, 20)],
              f"the parent read the snapshot value before the commit: {interleaved_parent}")
        check(interleaved_child == [(1, 10), (2, 20)],
              f"the child read the snapshot value after the commit: {interleaved_child}")
        check(interleaved_parent == interleaved_child,
              "both reads of the tree agree despite the concurrent commit")
        interleaved_logs = root_query_logs(connection, interleaved["step_execution_id"])
        check(len(interleaved_logs) == 2,
              f"both reads of the interleaved tree are logged: {len(interleaved_logs)}")
        check(len({row[6] for row in interleaved_logs}) == 1,
              "the interleaved tree still has one snapshot digest")

        # A later root takes a new snapshot and does see the committed update.
        after = reentry_gate._execute_host(connection, root_payload(host, policy, b"q1:0"))
        later_rows = decode_result(output_of(after))
        check(later_rows == [(1, 999), (2, 20)],
              f"a later root sees the committed update: {later_rows}")
    finally:
        holder.close()


def _case_caps(connection, loader, host, scope, first_role) -> None:
    """Q04: rows, bytes and time are hard ceilings, never truncations."""
    # Exactly at the row ceiling succeeds.
    reset_query_grants(connection, loader, scope)
    name = "rows-at-limit"
    query_id = query_registration_id(name)
    registered = register_query(connection, loader, name=name, template_id="scoped_series_v1",
                                 role=first_role, scope=scope, max_rows=4,
                                 max_bytes=4096, timeout_ms=1000)
    check(registered["disposition"] == "committed", f"row cap registration: {registered}")
    register_query_callback(connection, loader, name=name, query_id=query_id, scope=scope)
    policy = publish_policy(connection, loader, name=name)
    document = reentry_gate._execute_host(connection, root_payload(host, policy, b"q1:4"))
    rows = decode_result(output_of(document))
    check(len(rows) == 4, f"exactly the row ceiling succeeds: {rows}")

    # One row past the ceiling fails; the guest cannot turn it into a success.
    over = reentry_gate._execute_host(connection, root_payload(host, policy, b"q1:5"))
    check(over.get("disposition") == "refused",
          f"one row past the ceiling is refused, not truncated: {over}")
    check(over.get("reason_code") == "query_rows_exceeded",
          f"the row ceiling reports its own code: {over}")

    for budget, upper, reason in ((4, 0, "query_budget_exhausted"), (5, 0, None),
                                  (5, 1, "query_bytes_exceeded"), (12, 1, "query_bytes_exceeded"),
                                  (13, 1, None)):
        reset_query_grants(connection, loader, scope)
        label = f"header-{budget}-{upper}"
        result = register_query(connection, loader, name=label, template_id="scoped_series_v1",
                                role=first_role, scope=scope, max_rows=4,
                                max_bytes=budget, timeout_ms=1000)
        check(result["disposition"] == "committed", f"{label}: {result}")
        register_query_callback(connection, loader, name=label,
                                query_id=query_registration_id(label), scope=scope)
        bounded = publish_policy(connection, loader, name=label)
        doc = reentry_gate._execute_host(connection, root_payload(host, bounded, f"q1:{upper}".encode()))
        if reason:
            check(doc.get("disposition") == "refused" and doc.get("reason_code") == reason,
                  f"{label}: {doc}")
        else:
            data = output_of(doc)
            check(data == (b"\x01" + upper.to_bytes(4, "big") + struct.pack(">ii", 1, 2) * upper),
                  f"{label}: exact encoded bytes: {data!r}")
            logs = root_query_logs(connection, doc["step_execution_id"])
            check(len(logs) == 1 and logs[0][7:10] == (upper, budget, "ok")
                  and logs[0][5] == domain_digest(RESULT_DIGEST_DOMAIN, data),
                  f"{label}: observed count, bytes and digest: {logs}")

    # A byte ceiling below the complete result refuses rather than truncating.
    reset_query_grants(connection, loader, scope)
    byte_name = "bytes-tight"
    byte_query = query_registration_id(byte_name)
    registered = register_query(connection, loader, name=byte_name,
                                 template_id="scoped_series_v1", role=first_role,
                                 scope=scope, max_rows=64, max_bytes=16, timeout_ms=1000)
    check(registered["disposition"] == "committed", f"byte cap registration: {registered}")
    register_query_callback(connection, loader, name=byte_name,
                                           query_id=byte_query, scope=scope)
    byte_policy = publish_policy(connection, loader, name=byte_name)
    tight = reentry_gate._execute_host(connection, root_payload(host, byte_policy, b"q1:4"))
    check(tight.get("disposition") == "refused", f"the byte ceiling refuses: {tight}")
    check(tight.get("reason_code") == "query_bytes_exceeded",
          f"the byte ceiling reports its own code: {tight}")

    # The tree ceiling binds below the registration cap. This registration
    # allows 5000 rows, and 64x64 is exactly 4096, so it succeeds;
    # 65x65 asks for 4225, which the host manifest ceiling refuses even though
    # the registration itself would allow it.
    reset_query_grants(connection, loader, scope)
    cumulative_name = "rows-tree-ceiling"
    cumulative_query = query_registration_id(cumulative_name)
    registered = register_query(connection, loader, name=cumulative_name,
                                 template_id="scoped_cross_v1", role=first_role,
                                 scope=scope, max_rows=5000, max_bytes=1048576, timeout_ms=2000)
    check(registered["disposition"] == "committed", f"cumulative registration: {registered}")
    register_query_callback(connection, loader, name=cumulative_name,
                                                 query_id=cumulative_query, scope=scope)
    cumulative_policy = publish_policy(connection, loader, name=cumulative_name)
    at_ceiling = reentry_gate._execute_host(
        connection, root_payload(host, cumulative_policy, b"q1:64"))
    check(at_ceiling.get("disposition") == "ok",
          f"exactly the tree row ceiling succeeds: {at_ceiling}")
    at_rows = decode_result(output_of(at_ceiling))
    check(len(at_rows) == 4096, f"the read returned the whole ceiling: {len(at_rows)}")

    exhausted = reentry_gate._execute_host(
        connection, root_payload(host, cumulative_policy, b"q1:65"))
    check(exhausted.get("disposition") == "refused",
          f"the tree row ceiling binds below the registration cap: {exhausted}")
    check(exhausted.get("reason_code") == "query_rows_exceeded",
          f"the refusal names the row ceiling: {exhausted}")

    # The cumulative allowance is charged inside ONE root: the guest repeats the
    # query on the same handle until the tree refuses, and the number of
    # successes is what the remaining allowance allowed.
    reset_query_grants(connection, loader, scope)
    loop_name = "rows-loop"
    loop_query = query_registration_id(loop_name)
    registered = register_query(connection, loader, name=loop_name,
                                 template_id="scoped_series_v1", role=first_role,
                                 scope=scope, max_rows=4096, max_bytes=1048576,
                                 timeout_ms=2000)
    check(registered["disposition"] == "committed", f"loop registration: {registered}")
    register_query_callback(connection, loader, name=loop_name,
                            query_id=loop_query, scope=scope)
    loop_policy = publish_policy(connection, loader, name=loop_name)
    # Compare a successful prefix with a root extending it by one call. A
    # failed root rolls back every log, including the successful prefix.
    for size, calls in ((256, 16), (128, 32)):
        request = f"c1:{size}:{calls}".encode()
        looped = reentry_gate._execute_host(connection, root_payload(host, loop_policy, request))
        check(output_of(looped) == f"c={calls}".encode(), f"{request}: {looped}")
        logs = root_query_logs(connection, looped["step_execution_id"])
        check([row[1] for row in logs] == list(range(calls)), "one ordered log per call")
        check(all(row[7:10] == (size, 5 + size * 8, "ok") for row in logs),
              "each read returned its full requested rows and bytes")
        check(sum(row[7] for row in logs) == host_manifest()["ceilings"]["query_rows"],
              "the successful root consumed its entire row allowance")
    for request, reason in ((b"c1:256:17", "query_budget_exhausted"),
                            (b"c1:129:32", "query_rows_exceeded")):
        before = host_snapshot(connection)
        connection.commit()
        refused = reentry_gate._execute_host(connection, root_payload(host, loop_policy, request))
        check(refused.get("disposition") == "refused" and refused.get("reason_code") == reason,
              f"{request}: {refused}")
        check(host_snapshot(connection) == before, "failed loop rolled back frame and logs")
        connection.commit()
        print(f"  Q04 {request.decode()}: {reason} log_delta=0")

    # A real statement_timeout deadline: the query cannot finish in time, so it
    # is refused as a time ceiling rather than published truncated.
    reset_query_grants(connection, loader, scope)
    slow_name = "slow"
    slow_query = query_registration_id(slow_name)
    registered = register_query(connection, loader, name=slow_name,
                                 template_id="scoped_slow_v1", role=first_role,
                                 scope=scope, max_rows=4096, max_bytes=1048576,
                                 timeout_ms=1)
    check(registered["disposition"] == "committed", f"slow registration: {registered}")
    register_query_callback(connection, loader, name=slow_name,
                            query_id=slow_query, scope=scope)
    slow_policy = publish_policy(connection, loader, name=slow_name)
    # The uncorrelated aggregate can be evaluated once. The local timer must
    # preempt it even with a later outer statement deadline already armed.
    slow = reentry_gate._execute_host(connection, root_payload(host, slow_policy, b"q1:60"),
                                      statement_timeout_ms=10000)
    check(slow.get("disposition") == "refused",
          f"a query past its deadline is refused: {slow}")
    check(slow.get("reason_code") == "query_time_exceeded",
          f"the refusal names the time ceiling: {slow}")
    check(not any(row[2] == slow_query for row in query_logs(connection)),
          "the timed-out query published no log")


def _case_log(connection, loader, host, child_host, scope, first_role) -> None:
    """Q05: attribution, sequence and independently recomputed digests."""
    reset_query_grants(connection, loader, scope)
    name = "q05-log"
    query_id = query_registration_id(name)
    registered = register_query(connection, loader, name=name, template_id="scoped_rows_v1",
                                 role=first_role, scope=scope, max_rows=64,
                                 max_bytes=4096, timeout_ms=1000)
    check(registered["disposition"] == "committed", f"log registration: {registered}")
    register_query_callback(connection, loader, name=name, query_id=query_id, scope=scope)
    register_invoke_callback(connection, loader, name=name + "-child",
                                             approval=child_host["approval"], scope=scope,
                                             op=QUERY_OP)
    policy = publish_policy(connection, loader, name=name)

    document = reentry_gate._execute_host(connection, root_payload(host, policy, b"q1:0"))
    result_bytes = output_of(document)
    rows = decode_result(result_bytes)
    logs = root_query_logs(connection, document["step_execution_id"])
    check(len(logs) == 1, f"exactly one log row per query: {len(logs)}")
    row = logs[0]
    check(row[1] == 0, f"the per-step sequence starts at zero: {row[1]}")

    # The logged handle is the one this query was resolved with, so read the
    # registration the log row itself names rather than assuming the newest.
    logged_query_id = row[2]
    check(logged_query_id == query_id,
          f"the log names this case's registration: {logged_query_id} vs {query_id}")
    registration = registration_row(connection, logged_query_id)
    logged_scope, expires_micros = callback_scope(connection, logged_query_id)
    expected_handle = handle_digest(
        query_id=logged_query_id, query_version=registration[0],
        template_id="scoped_rows_v1", sql_digest=registration[2],
        param_digest=registration[3], result_digest=registration[4],
        role_name=registration[5], max_rows=registration[6], max_bytes=registration[7],
        timeout_ms=registration[8], principal_scope=logged_scope,
        expires_micros=expires_micros,
    )
    check(row[3] == expected_handle,
          f"the handle digest recomputes from the catalog: {row[3]} vs {expected_handle}")
    expected_params = domain_digest(PARAMS_DIGEST_DOMAIN, encode_params([1, 0]))
    check(row[4] == expected_params, f"the params digest recomputes: {row[4]} vs {expected_params}")
    expected_result = domain_digest(RESULT_DIGEST_DOMAIN, result_bytes)
    check(row[5] == expected_result, f"the result digest recomputes: {row[5]} vs {expected_result}")
    check(row[7] == len(rows), f"the logged row count is the observed one: {row[7]} vs {len(rows)}")
    check(row[8] == len(result_bytes),
          f"the logged byte count is the observed one: {row[8]} vs {len(result_bytes)}")
    check(row[9] == "ok", f"a successful query logs ok: {row[9]}")
    check(row[6] == row[14], "the log carries the frame's snapshot digest")
    check(row[13] == document["observed_backend_pid"], "the log's backend is the executing one")

    # A recoverable SQL error is a typed value; it never logs a success.
    reset_query_grants(connection, loader, scope)
    error_name = "q05-log-error"
    error_query = query_registration_id(error_name)
    registered = register_query(connection, loader, name=error_name,
                                 template_id="scoped_divide_v1", role=first_role,
                                 scope=scope, max_rows=64, max_bytes=4096, timeout_ms=1000)
    check(registered["disposition"] == "committed", f"error registration: {registered}")
    register_query_callback(connection, loader, name=error_name,
                                            query_id=error_query, scope=scope)
    error_policy = publish_policy(connection, loader, name=error_name)
    document = reentry_gate._execute_host(connection, root_payload(host, error_policy, b"e1:0"))
    check(document.get("disposition") == "ok",
          f"a recoverable SQL error does not end the root: {document}")
    payload = output_of(document)
    check(payload == b"query_sql_error:22012",
          f"the guest receives the SQLSTATE as a typed value: {payload!r}")
    check(b"scoped_rows" not in payload and b"SELECT" not in payload,
          "the error value leaks no private SQL")
    error_logs = root_query_logs(connection, document["step_execution_id"])
    check(len(error_logs) == 1, f"the failed query logged exactly one row: {len(error_logs)}")
    error_row = error_logs[0]
    check(error_row[9] == "error", f"the failed query logs error: {error_row[9]}")
    check(error_row[5] is None, "a failed query has no result digest")
    check(error_row[7] is None and error_row[8] is None,
          "a failed query publishes no row or byte count")

    # A failed CHILD takes its own query log with it. The parent reads and logs
    # successfully; the child reads and then fails, so the child's subtree rolls
    # back and only the parent's log row survives.
    reset_query_grants(connection, loader, scope)
    child_name = "q05-child-fail"
    child_query = query_registration_id(child_name)
    registered = register_query(connection, loader, name=child_name,
                                 template_id="scoped_rows_v1", role=first_role,
                                 scope=scope, max_rows=64, max_bytes=4096, timeout_ms=1000)
    check(registered["disposition"] == "committed", f"child-fail registration: {registered}")
    register_query_callback(connection, loader, name=child_name,
                            query_id=child_query, scope=scope)
    register_invoke_callback(connection, loader, name=child_name + "-child",
                             approval=child_host["approval"], scope=scope, op=QUERY_OP)
    child_policy = publish_policy(connection, loader, name=child_name)
    child_document = reentry_gate._execute_host(
        connection, root_payload(host, child_policy, b"k1:0"))
    check(child_document.get("disposition") == "ok",
          f"the parent survives a failed child: {child_document}")
    joined = output_of(child_document)
    parent_len = struct.unpack(">I", joined[:4])[0]
    check(decode_result(joined[4:4 + parent_len]) == rows
          and joined[4 + parent_len:] == b"host_query_then_fail",
          "child reached the post-query guest error; parent consumed the typed failure")
    with connection.cursor() as cursor:
        cursor.execute("SELECT step_execution_id::text, depth FROM pgagent_wasm.step_execution_links "
                       "WHERE root_step_execution_id=%s::uuid", (child_document["step_execution_id"],))
        check(cursor.fetchall() == [(child_document["step_execution_id"], 1)],
              "failed host child left neither its frame nor a recreated diagnostic link")
        cursor.execute("SELECT step_execution_id::text FROM pgagent_wasm.step_query_logs "
                       "WHERE query_id=%s::uuid", (child_query,))
        check(cursor.fetchall() == [(child_document["step_execution_id"],)],
              "direct query log lookup contains only the parent's read")
    connection.commit()
    print("  Q05 child post-query error: parent frames/logs=1/1 child frames/logs=0/0")
    child_logs = root_query_logs(connection, child_document["step_execution_id"])
    check(len(child_logs) == 1,
          f"only the parent's read survived the child rollback: {len(child_logs)}")
    check(child_logs[0][12] == 1, f"the surviving row is the root's: {child_logs[0][12]}")
    check(child_logs[0][9] == "ok", "the surviving parent row is a success")

    # A failed ROOT rolls back its whole business tree, so its query log is
    # gone even though the query itself succeeded inside the frame.
    reset_query_grants(connection, loader, scope)
    root_name = "q05-root-fail"
    root_query = query_registration_id(root_name)
    registered = register_query(connection, loader, name=root_name,
                                 template_id="scoped_rows_v1", role=first_role,
                                 scope=scope, max_rows=64, max_bytes=4096, timeout_ms=1000)
    check(registered["disposition"] == "committed", f"root-fail registration: {registered}")
    register_query_callback(connection, loader, name=root_name,
                            query_id=root_query, scope=scope)
    root_fail_policy = publish_policy(connection, loader, name=root_name)
    root_failed = reentry_gate._execute_host(
        connection, root_payload(host, root_fail_policy, b"f1:0"))
    check(root_failed.get("disposition") == "refused",
          f"a root that fails after reading is refused: {root_failed}")
    check(not any(row[2] == root_query for row in query_logs(connection)),
          "a failed root leaves no query log behind")

    # An OUTER abort removes every transactional fact, including the frame rows
    # and their query logs.
    reset_query_grants(connection, loader, scope)
    outer_name = "q05-outer-abort"
    outer_query = query_registration_id(outer_name)
    registered = register_query(connection, loader, name=outer_name,
                                 template_id="scoped_rows_v1", role=first_role,
                                 scope=scope, max_rows=64, max_bytes=4096, timeout_ms=1000)
    check(registered["disposition"] == "committed", f"outer-abort registration: {registered}")
    register_query_callback(connection, loader, name=outer_name,
                            query_id=outer_query, scope=scope)
    outer_policy = publish_policy(connection, loader, name=outer_name)
    logs_before = len(query_logs(connection))
    with connection.cursor() as cursor:
        cursor.execute("BEGIN ISOLATION LEVEL REPEATABLE READ")
        cursor.execute("SELECT pgagent_wasm.execute_host_step(%s)",
                       (root_payload(host, outer_policy, b"q1:0"),))
        aborted = json.loads(bytes(cursor.fetchone()[0]).decode())
    connection.rollback()
    check(aborted.get("disposition") == "ok", f"the aborted run succeeded: {aborted}")
    check(len(query_logs(connection)) == logs_before,
          "an outer rollback removed the query log")
    with connection.cursor() as cursor:
        cursor.execute("SELECT count(*) FROM pgagent_wasm.step_execution_links "
                       "WHERE root_step_execution_id = %s::uuid", (aborted["step_execution_id"],))
        check(cursor.fetchone()[0] == 0, "no frame row survived the outer rollback")

    # The backend is still healthy and the identity was restored.
    with connection.cursor() as cursor:
        cursor.execute("SELECT current_user::text, session_user::text, pg_backend_pid()")
        current_user, session_user, pid = cursor.fetchone()
    connection.commit()
    check(pid == document["observed_backend_pid"], "the same backend keeps working")
    check(session_user != first_role, "the session identity was restored")
    check(current_user == session_user,
          f"the effective identity is back to the session user: {current_user} vs {session_user}")

    # Security-context evidence after a successful query and after a recoverable
    # SQL error: RLS stayed on, the search path stayed fixed and the effective
    # identity is the caller's again.
    with connection.cursor() as cursor:
        cursor.execute("SELECT current_setting('row_security'), current_setting('search_path')")
        rls, path = cursor.fetchone()
    connection.commit()
    check(rls == "on", f"row_security is restored to on: {rls}")
    check(path == '"$user", public', f"the search path is restored: {path}")

    # A guard fault is terminal and is never confused with a recoverable SQL
    # error: the guest sees no typed SQLSTATE value and the root ends.
    reset_query_grants(connection, loader, scope)
    fault_name = "q05-fault"
    fault_query = query_registration_id(fault_name)
    registered = register_query(connection, loader, name=fault_name,
                                 template_id="scoped_rows_v1", role=first_role,
                                 scope=scope, max_rows=64, max_bytes=4096, timeout_ms=1000)
    check(registered["disposition"] == "committed", f"fault registration: {registered}")
    register_query_callback(connection, loader, name=fault_name,
                            query_id=fault_query, scope=scope)
    fault_policy = publish_policy(connection, loader, name=fault_name)
    # Keep the fault inside the outer RR transaction. Rollback restores the
    # fixture after the real C guard has rejected its int8 descriptor.
    probe = root_payload(host, fault_policy, b"q1:0")
    empty_probe = root_payload(host, fault_policy, b"q1:99")
    empty = reentry_gate._execute_host(connection, empty_probe)
    check(decode_result(output_of(empty)) == [], "int4 control for the identical zero-row request")
    with connection.cursor() as cursor:
        cursor.execute("BEGIN ISOLATION LEVEL REPEATABLE READ")
        cursor.execute("ALTER TABLE g7_query_fixture.scoped_rows ALTER COLUMN value TYPE bigint")
        before = host_snapshot(connection)
        for label, request in (("zero", empty_probe), ("nonempty", probe)):
            cursor.execute("SELECT pgagent_wasm.execute_host_step(%s)", (request,))
            fault = json.loads(bytes(cursor.fetchone()[0]))
            check(fault.get("disposition") == "refused" and fault.get("entered") == 1
                  and fault.get("reason_code") == "guard_driver_error", f"{label} descriptor fault: {fault}")
            check("query_sql_error" not in json.dumps(fault) and host_snapshot(connection) == before,
                  "driver fault is terminal, no typed payload or committed frame/log")
            print(f"  Q05 int8 rows={label} guard_driver_error entered=1 delta=0")
        cursor.execute("SELECT current_user = session_user, current_setting('search_path'), "
                       "current_setting('row_security'), pg_backend_pid()")
        check(cursor.fetchone() == (True, path, rls, pid), "driver fault restored execution context")
    connection.rollback()
    recovered = reentry_gate._execute_host(connection, probe)
    check(recovered["observed_backend_pid"] == pid and decode_result(output_of(recovered)) == rows,
          "same backend reads the restored int4 fixture after the fault")

    # A registration whose stored parameter schema does not describe the template
    # is a schema fault, not a recoverable SQL error.
    mismatched = register_query(
        connection, loader, name=fault_name + "-mismatch", template_id="scoped_rows_v1",
        role=first_role, scope=scope, max_rows=64, max_bytes=4096, timeout_ms=1000,
        param_digest_override="0" * 64,
    )
    check(mismatched["disposition"] == "committed",
          f"the mismatched registration answered: {mismatched}")
    reset_query_grants(connection, loader, scope)
    mismatched_query = query_registration_id(fault_name + "-mismatch")
    register_query_callback(connection, loader, name=fault_name + "-mismatch",
                            query_id=mismatched_query, scope=scope)
    mismatch_policy = publish_policy(connection, loader, name=fault_name + "-mismatch")
    fault_document = reentry_gate._execute_host(
        connection, root_payload(host, mismatch_policy, b"q1:0"))
    check(fault_document.get("entered") == 0, "schema digest mismatch precedes guest entry")
    check(fault_document.get("disposition") == "refused",
          f"a schema fault refuses the root: {fault_document}")
    check(fault_document.get("reason_code") == "query_schema_mismatch",
          f"the fault is classified as a schema mismatch, not a SQL error: {fault_document}")


def _blocked_query(cluster, connection, payload, relation, *, cancel=False, outer_ms=2500,
                   drift=False, lock_ms=0):
    """Prove the backend reached the targeted guard or log SPI before cancellation."""
    holder = cluster.connect()
    pid = connection.get_backend_pid()
    outcome = {}

    def execute():
        try:
            if not (drift or lock_ms):
                outcome["doc"] = reentry_gate._execute_host(connection, payload, statement_timeout_ms=outer_ms)
                return
            # Observe frame/log state before rolling back the temporary DDL.
            with connection.cursor() as cursor:
                cursor.execute("BEGIN ISOLATION LEVEL REPEATABLE READ")
                cursor.execute("SET LOCAL statement_timeout = %s", (outer_ms,))
                cursor.execute("SET LOCAL lock_timeout = %s", (lock_ms,))
                if drift:
                    cursor.execute("ALTER TABLE g7_query_fixture.scoped_rows ALTER COLUMN value TYPE bigint")
                before = host_snapshot(connection)
                cursor.execute("SELECT pgagent_wasm.execute_host_step(%s)", (payload,))
                outcome["doc"] = json.loads(bytes(cursor.fetchone()[0]))
                outcome["unchanged"] = host_snapshot(connection) == before
        except Exception as exc:
            outcome["code"] = getattr(exc, "pgcode", None)
        finally:
            connection.rollback()

    worker = threading.Thread(target=execute)
    try:
        with holder.cursor() as cursor:
            # SHARE permits other readers; only the log writer's RowExclusive
            # request should block on this relation, never a preflight SELECT.
            logging = relation == "pgagent_wasm.step_query_logs"
            mode = "SHARE" if logging else "ACCESS EXCLUSIVE"
            cursor.execute(f"LOCK TABLE {relation} IN {mode} MODE")
            worker.start()
            until = time.monotonic() + 4
            observed = False
            while worker.is_alive() and time.monotonic() < until:
                cursor.execute("SELECT EXISTS (SELECT FROM pg_locks WHERE pid=%s "
                               "AND relation=%s::regclass AND mode=%s AND NOT granted)",
                               (pid, relation, "RowExclusiveLock" if logging else "AccessShareLock"))
                if cursor.fetchone()[0]:
                    observed = True
                    break
                if outer_ms != 0:
                    time.sleep(0.01)
            check(observed, f"backend reached {relation}: {outcome}")
            if cancel:
                cursor.execute("SELECT pg_cancel_backend(%s)", (pid,))
                check(cursor.fetchone()[0], "cancel delivered to waiting backend")
            worker.join(timeout=5)
            check(not worker.is_alive(), f"timer or cancel released {relation} wait")
    finally:
        holder.rollback()
        holder.close()
        if worker.ident is not None:
            worker.join(timeout=5)
    return outcome


def _case_interrupt(connection, loader, host, scope, first_role, cluster) -> None:
    """A typed interrupt stays typed and the backend survives it.

    Exercise outer-first, local-first, explicit cancel and cancellation of
    append_query_log after restoration of the outer timer.
    """
    reset_query_grants(connection, loader, scope)
    name = "interrupt"
    query_id = query_registration_id(name)
    registered = register_query(connection, loader, name=name,
                                 template_id="scoped_rows_v1", role=first_role,
                                 scope=scope, max_rows=4096, max_bytes=1048576,
                                 timeout_ms=60000)
    check(registered["disposition"] == "committed", f"interrupt registration: {registered}")
    register_query_callback(connection, loader, name=name, query_id=query_id, scope=scope)
    policy = publish_policy(connection, loader, name=name)

    with connection.cursor() as cursor:
        cursor.execute("SELECT count(*) FROM pgagent_wasm.step_query_logs")
        logs_before = cursor.fetchone()[0]
    connection.commit()

    relation = "g7_query_fixture.scoped_rows"
    outer_payload = root_payload(host, policy, b"q1:0")
    outer = _blocked_query(cluster, connection, outer_payload, relation)
    check(outer == {"code": "57014"}, f"outer-first cancel: {outer}")
    log_table = "pgagent_wasm.step_query_logs"
    log = _blocked_query(cluster, connection, outer_payload, log_table)
    check(log == {"code": "57014"}, f"outer-first log cancellation: {log}")

    reset_query_grants(connection, loader, scope)
    name = "interrupt-earlier"
    registered = register_query(connection, loader, name=name, template_id="scoped_rows_v1",
                                role=first_role, scope=scope, max_rows=64, max_bytes=4096,
                                timeout_ms=750)
    check(registered["disposition"] == "committed", f"EARLIER registration: {registered}")
    register_query_callback(connection, loader, name=name, query_id=query_registration_id(name), scope=scope)
    policy = publish_policy(connection, loader, name=name)
    payload = root_payload(host, policy, b"q1:0")
    earlier = _blocked_query(cluster, connection, payload, relation)
    check(earlier.get("doc", {}).get("reason_code") == "query_time_exceeded",
          f"local timer interrupts blocked SPI before the outer timer: {earlier}")
    cancelled = _blocked_query(cluster, connection, payload, relation, cancel=True)
    check(cancelled == {"code": "57014"}, f"user cancel under EARLIER: {cancelled}")
    log = _blocked_query(cluster, connection, payload, log_table)
    check(log.get("doc", {}).get("reason_code") == "query_time_exceeded",
          f"the earlier local deadline bounds the log too: {log}")
    cancel_log = _blocked_query(cluster, connection, payload, log_table, cancel=True)
    check(cancel_log == {"code": "57014"}, f"user cancel during log append: {cancel_log}")
    print("  Q05 blocked read/log: outer=57014 earlier=query_time_exceeded cancel=57014")

    # The same blocked INSERT follows either a valid empty read or a terminal
    # int8 descriptor fault. A secondary failure must not relabel the latter.
    empty = root_payload(host, policy, b"q1:99")
    for lock_ms, control in ((200, "query_log_unavailable"), (0, "query_time_exceeded")):
        for drift in (False, True):
            result = _blocked_query(cluster, connection, empty, log_table, drift=drift, lock_ms=lock_ms)
            doc = result.get("doc", {})
            expected = "guard_driver_error" if drift else control
            check(doc.get("entered") == 1 and doc.get("disposition") == "refused"
                  and doc.get("reason_code") == expected, f"initial refusal vs {control}: {result}")
            if drift or lock_ms:
                check(result.get("unchanged"), "blocked log left no host delta before rollback")
        print(f"  Q05 RowExclusiveLock control={control} int8+blocked_log=guard_driver_error delta=0")
    interrupted = _blocked_query(cluster, connection, empty, log_table, drift=True, cancel=True)
    check(interrupted == {"code": "57014"}, f"real cancel overrides driver refusal: {interrupted}")
    print("  Q05 int8+blocked_log+cancel=57014")

    # Regression: no outer timer at all. The log INSERT must terminate while
    # the other transaction still holds the lock; the join is a failure-only
    # watchdog, not an SQL timeout or an early unlock.
    reset_query_grants(connection, loader, scope)
    name = "log-one-ms"
    one = register_query(connection, loader, name=name, template_id="scoped_series_v1",
                         role=first_role, scope=scope, max_rows=2, max_bytes=64, timeout_ms=1)
    check(one["disposition"] == "committed", f"1ms log registration: {one}")
    register_query_callback(connection, loader, name=name, query_id=query_registration_id(name), scope=scope)
    one_policy = publish_policy(connection, loader, name=name)
    before = host_snapshot(connection)
    connection.commit()
    blocked = _blocked_query(cluster, connection, root_payload(host, one_policy, b"q1:1"),
                             log_table, outer_ms=0)
    doc = blocked.get("doc", {})
    check(doc.get("entered") == 1 and doc.get("disposition") == "refused"
          and doc.get("reason_code") == "query_time_exceeded", f"1ms local-only log deadline: {blocked}")
    check(host_snapshot(connection) == before, "timed-out INSERT leaves no log or frame")
    connection.commit()
    print("  Q05 append RowExclusiveLock observed outer_ms=0 local_ms=1 query_time_exceeded delta=0")

    with connection.cursor() as cursor:
        cursor.execute("SELECT count(*) FROM pgagent_wasm.step_query_logs")
        logs_after = cursor.fetchone()[0]
        cursor.execute("SELECT 1")
        healthy = cursor.fetchone()[0]
        cursor.execute("SELECT current_user::text, session_user::text")
        current_user, session_user = cursor.fetchone()
    connection.commit()
    check(logs_after == logs_before,
          f"a cancelled query published no log row: {logs_after} vs {logs_before}")
    check(healthy == 1, "the backend is healthy after the cancel")
    check(current_user == session_user,
          f"the identity is restored after the cancel: {current_user} vs {session_user}")

    # The guard's own deadline is a time ceiling, not an outer cancel: with no
    # outer timeout the slow query is refused by the query's own budget.
    reset_query_grants(connection, loader, scope)
    local_name = "interrupt-local"
    local_query = query_registration_id(local_name)
    registered = register_query(connection, loader, name=local_name,
                                 template_id="scoped_slow_v1", role=first_role,
                                 scope=scope, max_rows=4096, max_bytes=1048576,
                                 timeout_ms=1)
    check(registered["disposition"] == "committed", f"local registration: {registered}")
    register_query_callback(connection, loader, name=local_name,
                            query_id=local_query, scope=scope)
    local_policy = publish_policy(connection, loader, name=local_name)
    local = reentry_gate._execute_host(connection, root_payload(host, local_policy, b"q1:60"))
    check(local.get("disposition") == "refused",
          f"the guard's own deadline refuses: {local}")
    check(local.get("reason_code") == "query_time_exceeded",
          f"the local deadline is a time ceiling, not a cancel: {local}")


def _prepare_dispute(cluster):
    bag = m8r.ConnectionBag()
    try:
        bootstrap = m8r.connect_bootstrap(cluster, bag)
        world = m8r.install_world(cluster, bootstrap, bag, "g7q-t01")
        api = m8r.SessionAPI(m8r.SqlSessionPort(world.runtime), incarnation_id="g7q-t01-incarnation")
        return m8r.competition_setup(world, api, m8r.SqlDriver(world.runtime, bootstrap),
                                     m8r.open_readonly_observer(cluster, bag))
    finally:
        bag.close_all()


def _case_isolation(connection, loader, host, scope, first_role, setup) -> None:
    """T01: READ COMMITTED is refused, and an RC writer cannot precede G7."""
    reset_query_grants(connection, loader, scope)
    name = "isolation"
    query_id = query_registration_id(name)
    registered = register_query(connection, loader, name=name, template_id="scoped_rows_v1",
                                 role=first_role, scope=scope, max_rows=64,
                                 max_bytes=4096, timeout_ms=1000)
    check(registered["disposition"] == "committed", f"isolation registration: {registered}")
    register_query_callback(connection, loader, name=name, query_id=query_id, scope=scope)
    policy = publish_policy(connection, loader, name=name)
    payload = root_payload(host, policy, b"q1:0")

    # A real READ COMMITTED transaction is refused before any guest entry.
    with connection.cursor() as cursor:
        cursor.execute("BEGIN ISOLATION LEVEL READ COMMITTED")
        cursor.execute("SELECT pgagent_wasm.execute_host_step(%s)", (payload,))
        raw = cursor.fetchone()[0]
    connection.rollback()
    document = json.loads(bytes(raw).decode())
    check(document.get("reason_code") == "transaction_isolation_required",
          f"READ COMMITTED is refused: {document}")
    check(document.get("entered") == 0, "no guest was entered on the refused path")

    # The M8-R dispute writer really runs in READ COMMITTED, and the 18 business
    # tables plus the host tables are compared before and after a G7 root in
    # that same transaction.
    with connection.cursor() as cursor:
        cursor.execute("BEGIN ISOLATION LEVEL READ COMMITTED")
        initial = business_snapshot(connection)
        writer = m8r.call_dispute(connection, setup["run_id"], setup["tool"]["effect_id"],
                                  setup["tool"]["outcome_digest"], "g7-4-t01", commit=False)
        check(writer.get("ok") is True and writer.get("disposition") == "committed",
              f"dispute succeeded in the open transaction: {writer}")
        cursor.execute("SELECT pg_current_xact_id()::text")
        xid = cursor.fetchone()[0]
        business_before = business_snapshot(connection)
        host_before = host_snapshot(connection)
        check(len(business_before) == 18 and len(host_before) == 5, "complete T01 inventory")
        check(len(business_before["debts"]) == len(initial["debts"]) + 1,
              "the writer created one visible debt before G7")
        cursor.execute("SELECT pgagent_wasm.execute_host_step(%s)", (payload,))
        after_writer = json.loads(bytes(cursor.fetchone()[0]))
        check(business_snapshot(connection) == business_before, "RC rejection changed no business row")
        check(host_snapshot(connection) == host_before, "RC rejection changed no host row")
        cursor.execute("SELECT pg_current_xact_id()::text, count(*) FROM v29_cordis.debts "
                       "WHERE debt_id = %s::uuid", (writer["debt_id"],))
        check(cursor.fetchone() == (xid, 1), "same RC transaction still sees the writer debt")
        print("  T01 same_xid=true debt_delta=1 G7_delta=0 tables=18+5 before_rollback=true")
    connection.rollback()
    check(after_writer.get("reason_code") == "transaction_isolation_required",
          f"an RC writer transaction still refuses G7: {after_writer}")
    check(after_writer.get("entered") == 0,
          "no guest was entered after the RC writer")

    # The same writer under the tree's isolation level raises 25000. The
    # isolation check precedes every state check, so no terminal run is needed.
    with connection.cursor() as cursor:
        cursor.execute("BEGIN ISOLATION LEVEL REPEATABLE READ")
        code = None
        try:
            cursor.execute(
                "SELECT v29_cordis.g4_report_execution_debt(%s::uuid, %s::uuid, %s, %s)",
                (str(uuid.uuid4()), str(uuid.uuid4()), "0" * 64, "g7-4-t01"),
            )
        except Exception as exc:  # raised as InvalidTransactionState
            code = getattr(exc, "pgcode", None)
    connection.rollback()
    check(code == "25000",
          f"the dispute writer refuses a REPEATABLE READ transaction: {code}")


def _case_attempt_binding(connection, loader, host, scope, first_role):
    """Q05: independently verify two root commitments on one effect and backend."""
    reset_query_grants(connection, loader, scope)
    name = "attempt-binding"
    query_id = query_registration_id(name)
    reg = register_query(connection, loader, name=name, template_id="scoped_rows_v1",
                         role=first_role, scope=scope, max_rows=64, max_bytes=4096, timeout_ms=1000)
    check(reg["disposition"] == "committed", "attempt binding query registered")
    register_query_callback(connection, loader, name=name, query_id=query_id, scope=scope)
    register_invoke_callback(connection, loader, name=name, approval=host["approval"], scope=scope, op=QUERY_OP)
    policy = publish_policy(connection, loader, name=name)
    original = host["identity"]
    witnesses = []
    for attempt, fence in ((1, 0), (2, 2)):
        with connection.cursor() as cursor:
            if attempt == 2:
                # Advance only the disposable effect. Do not change the pin,
                # build, principal, run, session backend or registration set.
                cursor.execute("UPDATE v29_cordis.effects SET attempt=2, fence=2 "
                               "WHERE effect_id=%s::uuid AND attempt=1 AND fence=0", (original["effect_id"],))
                check(cursor.rowcount == 1, "advanced one authoritative effect")
            cursor.execute("SELECT sb.principal, e.run_id::text, e.effect_id::text, e.attempt, e.fence, "
                           "p.pin_id::text, pg_backend_pid() FROM v29_cordis.effects e "
                           "JOIN v29_cordis.session_bindings sb ON sb.current_run_id=e.run_id "
                           "JOIN v29_cordis.pins p ON p.consumer_run_id=e.run_id "
                           "WHERE e.effect_id=%s::uuid AND p.pin_id=%s::uuid "
                           "AND sb.closed_at IS NULL AND p.released_at IS NULL",
                           (original["effect_id"], original["pin_id"]))
            (principal, run, effect, observed_attempt, observed_fence, pin, pid), = cursor.fetchall()
        connection.commit()
        check((observed_attempt, observed_fence) == (attempt, fence) and pid == original["backend_pid"],
              "authoritative attempt and fence on the original backend")
        if attempt == 2:
            stale = reentry_gate._execute_host(connection, root_payload(host, policy, b"n1:0"))
            check(stale.get("reason_code") == "identity_mismatch" and stale.get("entered") == 0,
                  f"old attempt refused before guest entry: {stale}")
        attempt_id = str(uuid.uuid5(uuid.NAMESPACE_URL, f"v29-harness-attempt:{effect}:{attempt}:{fence}"))
        identity = dict(original, attempt=attempt, fence=fence, attempt_id=attempt_id)
        payload = root_payload(dict(host, identity=identity), policy, b"n1:0")
        doc = reentry_gate._execute_host(connection, payload)
        check(doc.get("disposition") == "ok" and doc["observed_backend_pid"] == pid,
              f"nested read under verified attempt {attempt}: {doc}")
        with connection.cursor() as cursor:
            cursor.execute("SELECT frame.depth, root.step_execution_id::text, root.backend_pid, "
                           "root.context_digest, receipt.build_id::text FROM pgagent_wasm.step_query_logs q "
                           "JOIN pgagent_wasm.step_execution_links frame USING (step_execution_id) "
                           "JOIN pgagent_wasm.step_execution_links root ON root.step_execution_id=frame.root_step_execution_id "
                           "JOIN pgagent_wasm.step_receipts receipt ON receipt.step_execution_id=root.step_execution_id "
                           "WHERE root.step_execution_id=%s::uuid AND root.depth=1 AND q.query_id=%s::uuid "
                           "AND q.outcome='ok' ORDER BY frame.depth", (doc["step_execution_id"], query_id))
            evidence = cursor.fetchall()
        connection.commit()
        check([r[0] for r in evidence] == [1, 2] and evidence[0][1:] == evidence[1][1:],
              "parent and child logs resolve to the same root and receipt")
        _, step, backend, actual, build = evidence[0]
        check((backend, build) == (pid, host["build"]), "same backend and receipt build")
        fields = [policy, "principal:" + principal, str(pid), step, "1", run, effect,
                  attempt_id, str(observed_attempt), str(observed_fence), build, pin]
        check(domain_digest("v29-g7-host-execution-context-v2", "\n".join(fields)) == actual,
              "root context independently recomputed from the verified attempt")
        witnesses.append((fields, actual))
        print(f"  Q05 attempt={attempt} fence={fence} depths=1,2 context_sha256={actual}")

    # Hold the random root UUID fixed: different roots alone prove nothing.
    for (fields, actual), (other, _) in (witnesses, witnesses[::-1]):
        swapped = fields[:7] + other[7:10] + fields[10:]
        check(domain_digest("v29-g7-host-execution-context-v2", "\n".join(swapped)) != actual,
              "another attempt cannot explain this same root's evidence")


def _case_m8r() -> None:
    """T02: the M8-R published-replay exception keeps its narrow scope.

    The exception is a real property of the frozen SQL, so it is proved here
    with a real terminal run instead of a source-text assertion. On a dedicated
    disposable g4r cluster this case drives a real session -> worker -> terminal
    run, commits the five prefix stages, and then attempts the first
    `ready_for_successor` publication under REPEATABLE READ. That must raise
    SQLSTATE 25000. The same run then publishes under READ COMMITTED, and the
    already published stage replays under REPEATABLE READ, which is the narrow
    exception.
    """
    cluster = migrations.ScratchCluster.create(str(uuid.uuid4()), "g7-query-m8r")
    bag = m8r.ConnectionBag()
    try:
        bootstrap = m8r.connect_bootstrap(cluster, bag)
        m8r.run_cluster_b_catalog(m8r.ScratchRegistry(), bag, bootstrap)
        world = m8r.install_world(cluster, bootstrap, bag, "g7q-m8r")
        api = m8r.SessionAPI(m8r.SqlSessionPort(world.runtime),
                             incarnation_id="g7q-m8r-incarnation")
        driver = m8r.SqlDriver(world.runtime, world.bootstrap)
        observer = m8r.open_readonly_observer(cluster, bag)

        # A real terminal run: session start -> fake provider worker -> terminal.
        setup = m8r.competition_setup(world, api, driver, observer)
        run_id = setup["run_id"]
        run_row = setup["run_row_after_prefix"]
        check(run_row["status"] == "terminal_success" and run_row["ended"] is True,
              f"the run is really terminal: {run_row['status']}")
        check(run_row["terminal_digest"] is not None,
              "the five prefix stages are committed")
        published = m8r.bootstrap_one(
            observer,
            "SELECT count(*) AS n FROM v29_cordis.successor_readiness WHERE run_id=%s::uuid",
            (run_id,),
        )
        check(int(published["n"]) == 5,
              f"only the five prefix stages are published: {published['n']}")

        # 1. First publication under REPEATABLE READ must raise 25000. This is
        #    the leg that was previously not_run: it now uses a real run.
        runtime = world.runtime
        runtime.rollback()
        before = m8r.checked_snapshot(observer)
        code = None
        print(f"  T02 real terminal run_id={run_id} "
              f"status={run_row['status']} prefix_stages=5")
        with runtime.cursor() as cursor:
            cursor.execute("BEGIN ISOLATION LEVEL REPEATABLE READ")
            try:
                cursor.execute(
                    "SELECT v29_cordis.barrier_stage(%s::uuid, 'ready_for_successor')",
                    (run_id,),
                )
                cursor.fetchone()
            except Exception as exc:  # raised as InvalidTransactionState
                code = getattr(exc, "pgcode", None)
        runtime.rollback()
        print(f"  T02 first publication under RR -> sqlstate={code}")
        check(code == "25000",
              f"first ready publication refuses REPEATABLE READ: {code}")
        m8r.expect_no_change(before, m8r.checked_snapshot(observer),
                            "g7q_first_ready_rr_zero_write")
        still = m8r.bootstrap_one(
            observer,
            "SELECT count(*) AS n FROM v29_cordis.successor_readiness WHERE run_id=%s::uuid",
            (run_id,),
        )
        check(int(still["n"]) == 5,
              f"the refused RR publication published nothing: {still['n']}")

        # 2. The same call under READ COMMITTED commits, which is the real
        #    first publication.
        runtime.rollback()
        m8r.stage_connection(runtime)
        committed = m8r.call_barrier_stage(runtime, run_id, "ready_for_successor")
        check(committed.get("ok") is True and committed.get("disposition") == "committed",
              f"the READ COMMITTED first publication commits: {committed}")
        check(committed.get("stage") == "ready_for_successor",
              "the committed stage is ready_for_successor")
        after = m8r.bootstrap_one(
            observer,
            "SELECT count(*) AS n FROM v29_cordis.successor_readiness WHERE run_id=%s::uuid",
            (run_id,),
        )
        check(int(after["n"]) == 6, f"the first publication is persisted: {after['n']}")

        # 3. The narrow exception: an already published stage replays even under
        #    REPEATABLE READ, because the replay branch precedes the isolation
        #    check.
        runtime.rollback()
        replay_code = None
        replay = None
        with runtime.cursor() as cursor:
            cursor.execute("BEGIN ISOLATION LEVEL REPEATABLE READ")
            try:
                cursor.execute(
                    "SELECT v29_cordis.barrier_stage(%s::uuid, 'ready_for_successor')",
                    (run_id,),
                )
                replay = json.loads(bytes(cursor.fetchone()[0]).decode())
            except Exception as exc:
                replay_code = getattr(exc, "pgcode", None)
        runtime.rollback()
        print(f"  T02 replay under RR -> sqlstate={replay_code} "
              f"disposition={(replay or {}).get('disposition')}")
        check(replay_code is None,
              f"a published stage replays under REPEATABLE READ: {replay_code}")
        check(replay is not None and replay.get("disposition") == "replay",
              f"the replay returns the stored witness: {replay}")
        check(replay.get("terminal_digest") == committed.get("terminal_digest"),
              "the replay returns the committed terminal digest")

        # 4. The exception is not widened to the writer: the dispute writer
        #    still refuses REPEATABLE READ with 25000 on this real run.
        operator = world.operator
        operator.rollback()
        writer_code = None
        with operator.cursor() as cursor:
            cursor.execute("BEGIN ISOLATION LEVEL REPEATABLE READ")
            try:
                cursor.execute(
                    "SELECT v29_cordis.g4_report_execution_debt("
                    "%s::uuid, %s::uuid, %s, %s)",
                    (run_id, setup["tool"]["effect_id"],
                     setup["tool"]["outcome_digest"], "g7q-m8r-writer"),
                )
                cursor.fetchone()
            except Exception as exc:
                writer_code = getattr(exc, "pgcode", None)
        operator.rollback()
        print(f"  T02 writer under RR -> sqlstate={writer_code}")
        check(writer_code == "25000",
              f"the dispute writer still refuses REPEATABLE READ: {writer_code}")
    finally:
        bag.close_all()
        cluster.destroy()


def main() -> int:
    try:
        test_query_module()
        test_vectors()
    except AssertionError as exc:
        print(f"[failed] v29 g7 query; cases={CHECKS}; error={exc}", file=sys.stderr)
        return 1
    try:
        code = live()
    except AssertionError as exc:
        import traceback

        traceback.print_exc()
        print(f"[failed] v29 g7 query; cases={CHECKS}; error={exc}", file=sys.stderr)
        return 1
    print(f"test_g7_query: total checks={CHECKS} not_run={len(NOT_RUN)}")
    if code == 0 and NOT_RUN:
        return 2
    return code


if __name__ == "__main__":
    sys.exit(main())
