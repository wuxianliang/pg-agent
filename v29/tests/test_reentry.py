#!/usr/bin/env python3
"""V29 G7-2 native reentry / PostgreSQL callback firewall gate.

This gate is live. It needs the real PostgreSQL 18.4 scratch cluster, the real
`pgagent_wasm` shared library built from this tree, and real components. It is
not a static assertion file: every case below either runs against a live
backend or is reported as `not_run` with an explicit reason.

Required environment (recorded in the delivery review):

    PGRX_PG_CONFIG_PATH=/Users/wxl/Projects/pgembed/src/pgembed/pginstall/bin/pg_config
    CLANG_NO_DEFAULT_CONFIG=1
    CARGO_NET_OFFLINE=true

Cases implement plan section 11 rows R01-R06 plus the RR and default-off guards:

    R01  C17 host caller -> Rust core callee, and Rust host caller -> C17 core
         callee, on the same backend, with the child result driving the parent
         output.
    R02  fresh Store/Instance for every child, proven by frame identity and by
         the child entry counter moving by exactly one per call.
    R03  a typed child error leaves the parent able to succeed and leaves no
         child fact behind.
    R04  a parent failure rolls back the whole tree and leaves no orphan ok
         receipt.
    R05  a recoverable PostgreSQL ERROR raised inside a callback returns as a
         typed value, and the same backend keeps working.
    R06  statement_timeout / cancel inside a callback surfaces at the outermost
         layer and the same backend keeps working afterwards.

Exit codes: 0 all executed cases passed, 1 a case failed, 2 not_run (no build,
no cluster, or a missing pinned input) - never reported as a pass.
"""

from __future__ import annotations

import base64
import json
import os
import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import v29.migrations as migrations  # noqa: E402
import test_g5_executor_trust_chain as g5  # noqa: E402
import test_g7_host_admission as host_gate  # noqa: E402
import test_g7_registry as registry  # noqa: E402
from v29.wasm.pgagent_wasm.admission import (  # noqa: E402
    host_admission_context_digest,
    host_admission_id,
    inspect_host,
)
from v29.wasm.pgagent_wasm.approval import dumps  # noqa: E402

CRATE = ROOT / "v29/wasm/pgagent_wasm"
HOST_MANIFEST = CRATE / "host_runtime_manifest.json"
HOST_ROLE = "v29_wasm_executor"
LOADER_ROLE = "v29_loader_admin"

CHECKS = 0
NOT_RUN: list[str] = []


def check(condition: bool, label: str) -> None:
    global CHECKS
    CHECKS += 1
    if not condition:
        raise AssertionError(label)


def not_run(section: str, reason: str) -> None:
    NOT_RUN.append(f"{section}: {reason}")
    print(f"  NOT_RUN {section}: {reason}")


def host_manifest() -> dict:
    return json.loads(HOST_MANIFEST.read_text(encoding="utf-8"))


# ---------------------------------------------------------------------------
# G7-2 in-tree assertions that do not need a compiler or a cluster
# ---------------------------------------------------------------------------
def test_native_generation() -> None:
    """D-1: control, SQL successor scripts and the native symbol agree."""
    control = (CRATE / "pgagent_wasm.control").read_text(encoding="utf-8")
    check("default_version = '1.1.0'" in control, "control default_version is 1.1.0")

    install = (CRATE / "sql/pgagent_wasm--1.1.0.sql").read_text(encoding="utf-8")
    upgrade = (CRATE / "sql/pgagent_wasm--1.0.0--1.1.0.sql").read_text(encoding="utf-8")
    for name, text in (("install", install), ("upgrade", upgrade)):
        check(text.count('CREATE  FUNCTION pgagent_wasm."_execute_host_step_native"') == 1,
              f"{name} script declares exactly one host native member")
        check("_execute_host_step_native_wrapper" in text, f"{name} binds the wrapper symbol")
        check("OWNER TO v29_wasm_extension_owner" in text, f"{name} keeps the extension owner")
        check("REVOKE ALL ON FUNCTION pgagent_wasm._execute_host_step_native(bytea) FROM PUBLIC" in text,
              f"{name} revokes PUBLIC")
        check("GRANT" not in text, f"{name} grants nothing")

    source = (CRATE / "src/host_import.rs").read_text(encoding="utf-8")
    check("fn _execute_host_step_native" in source, "the native symbol is implemented in the crate")
    check("#[pg_extern]" in source, "the native symbol is exported to SQL")

    # The C guard is the only PG_TRY site, and it must never call Rust.
    guard = (CRATE / "src/pg_guard.c").read_text(encoding="utf-8")
    check("PG_TRY" in guard and "PG_CATCH" in guard, "the guard owns PG_TRY/PG_CATCH")
    check("BeginInternalSubTransaction" in guard, "the guard owns the internal subtransaction")
    check("CurrentResourceOwner" in guard, "the guard restores the resource owner")
    check("MemoryContextSwitchTo" in guard, "the guard restores the memory context")
    for forbidden in ("rust_", "extern int32_t pgaw_rust", "pgaw_callback("):
        check(forbidden not in guard, f"the guard does not call back into Rust: {forbidden}")
    for name in ("src/executor.rs", "src/reentry.rs", "src/host_import.rs", "src/firewall.rs", "src/trust_chain.rs"):
        text = (CRATE / name).read_text(encoding="utf-8")
        check("PG_TRY" not in text, f"{name} contains no PG_TRY")
        check("catch_unwind" not in text, f"{name} contains no catch_unwind")

    # Core path stays intact.
    executor = (CRATE / "src/executor.rs").read_text(encoding="utf-8")
    check("Linker::<HostState>::new" in executor, "the linker is still created here")
    check("Store and Instance are dropped before any receipt." in executor,
          "the drop-before-receipt invariant is stated")
    check("import_refused" in executor, "the core import refusal is unchanged")
    check("link_host" in executor, "the host world selects the host linker")
    check("step_receipt_append" not in executor, "the executor writes no receipt directly")
    trust = (CRATE / "src/trust_chain.rs").read_text(encoding="utf-8")
    check("Linker::" not in trust, "the trust chain creates no linker")
    check("Instance::" not in trust, "the trust chain instantiates nothing")
    check("fn prepare_host" in trust, "host admission is a separate entry")
    check("fn prepare_child" in trust, "child targets resolve through the same chain")


def test_vectors() -> None:
    path = ROOT / "v29/wasm/vectors/g7-reentry.json"
    check(path.is_file(), "the reentry vector file exists")
    doc = json.loads(path.read_text(encoding="utf-8"))
    ids = {case["id"] for case in doc["cases"]}
    for required in ("R01", "R02", "R03", "R04", "R05", "R06", "B01"):
        check(required in ids, f"vector set carries {required}")
    check(doc["host_step_input"] == "v29-g7-host-step-input-v1",
          "the vector file binds the host step input wrapper")
    manifest = host_manifest()
    check(doc["host_depth"] == manifest["ceilings"]["host_depth"],
          "vector depth matches the host runtime manifest")
    check(doc["child_calls"] == manifest["ceilings"]["host_step_child_calls"],
          "vector child call cap matches the host runtime manifest")
    check(doc["abi"] == manifest["abi"], "vector abi matches the host runtime manifest")


# ---------------------------------------------------------------------------
# Live matrix
# ---------------------------------------------------------------------------
def build_inputs() -> tuple[Path | None, str]:
    """Return the scratch harness module and a not_run reason when unavailable."""
    try:
        import test_g5_executor_budget as budget  # noqa: F401
    except Exception as exc:  # pragma: no cover - environment dependent
        return None, f"live harness import failed: {exc}"
    if not budget.toolchain_ready():
        return None, "cargo 1.99.1 / wasm-tools 1.264.0 / PostgreSQL 18.4 unavailable"
    try:
        budget.ensure_library()
    except Exception as exc:
        return budget, f"native build failed: {exc}"
    return budget, ""


def stage_host_extension(install_dir: Path) -> None:
    """Stage control, library and all three extension scripts into a scratch prefix."""
    package = ROOT / "v29/.scratch/g7-2/package"
    libraries = sorted(package.rglob("*.dylib")) + sorted(package.rglob("*.so"))
    if not libraries:
        raise RuntimeError("no built pgagent_wasm library in the package directory")
    lib_dir = install_dir / "lib" / "postgresql"
    ext_dir = install_dir / "share" / "postgresql" / "extension"
    lib_dir.mkdir(parents=True, exist_ok=True)
    ext_dir.mkdir(parents=True, exist_ok=True)
    for source, name in (
        (libraries[0], libraries[0].name),
        (CRATE / "pgagent_wasm.control", "pgagent_wasm.control"),
        (CRATE / "sql/pgagent_wasm--1.0.0.sql", "pgagent_wasm--1.0.0.sql"),
        (CRATE / "sql/pgagent_wasm--1.1.0.sql", "pgagent_wasm--1.1.0.sql"),
        (CRATE / "sql/pgagent_wasm--1.0.0--1.1.0.sql", "pgagent_wasm--1.0.0--1.1.0.sql"),
    ):
        target = (lib_dir if name.endswith((".dylib", ".so")) else ext_dir) / name
        target.write_bytes(source.read_bytes())
        os.chmod(target, 0o600)


def _insert_artifact(connection, *, logical: str, admission: str, artifact_digest: str,
                     abi: str, language: str, cas_digest: str) -> None:
    descriptor = b"v29-g7-reentry-descriptor"
    with connection.cursor() as cursor:
        cursor.execute(
            """
            INSERT INTO pgagent_wasm.artifact (
              logical_artifact_id, admission_id, artifact_digest, descriptor_bytes,
              descriptor_digest, abi_coordinate, world, language,
              build_policy_digest, build_policy_version, cas_digest
            ) VALUES (%s::uuid, %s::uuid, %s, %s, %s, %s, 'fiber', %s, %s, 'v1', %s)
            """,
            (logical, admission, artifact_digest, descriptor, g5.sha256(descriptor),
             abi, language, g5.POLICY, cas_digest),
        )
    connection.commit()


def _insert_build_attestation(connection, *, name: str, logical: str, approval: str,
                              cwasm_digest: str) -> str:
    runtime = json.loads((CRATE / "runtime_manifest.json").read_text())
    build = g5.build_id(name)
    with connection.cursor() as cursor:
        g5.insert_build(cursor, name, logical, runtime["engine_fingerprint"],
                        runtime["compiler_options_digest"], cwasm_digest)
        g5.insert_attestation(cursor, name, build, logical, cwasm_digest, approval, g5.BUILDER)
    connection.commit()
    return build


def _admit_core(connection, loader, cas: Path, component: bytes, name: str, language: str, budget) -> dict:
    info = g5.inspect(component)
    admitted = g5.call_function(
        loader, "SELECT pgagent_wasm.artifact_admit(%s)",
        g5.build_envelope(component, surface_digest=g5.SURFACE, resolver_digest=g5.RESOLVER_DIGEST),
    )
    admission = str(g5.admission_id(g5.CONTEXT, info["artifact_digest"], g5.CONTRACT_ID))
    check(admitted["disposition"] in {"committed", "replay"}, f"core admission {name}: {admitted}")
    check(admitted.get("admission_id") == admission, f"core admission id {name}: {admitted}")
    g5.cas_put(cas, info["artifact_digest"], component)
    logical = g5.logical_id(name)
    _insert_artifact(connection, logical=logical, admission=admission,
                     artifact_digest=info["artifact_digest"], abi=g5.ABI,
                     language=language, cas_digest=info["artifact_digest"])
    approved = g5.call_function(
        loader, "SELECT v29_cordis.wasm_artifact_approve_for_execution(%s)",
        g5.execution_envelope(admission, component, logical, g5.BUILDER),
    )
    check(approved["disposition"] == "committed", f"core approval {name}: {approved}")
    cwasm = budget.precompile(budget.ensure_helper(), component, name)
    cwasm_digest = g5.sha256(cwasm)
    g5.cas_put(cas, cwasm_digest, cwasm)
    build = _insert_build_attestation(connection, name=name, logical=logical,
                                      approval=approved["approval_id"], cwasm_digest=cwasm_digest)
    return {"admission": admission, "logical": logical, "build": build,
            "approval": approved["approval_id"], "info": info}


def _admit_host(connection, loader, cas: Path, component: bytes, name: str, language: str, budget) -> dict:
    info = inspect_host(component)
    admitted = g5.call_function(
        loader, "SELECT pgagent_wasm.artifact_admit(%s)", host_gate.host_admission_envelope(component),
    )
    context = host_admission_context_digest()
    admission = str(host_admission_id(context, info["artifact_digest"], host_gate.HOST_CONTRACT_ID))
    check(admitted["disposition"] in {"committed", "replay"} and admitted["admission_id"] == admission,
          f"host admission {name}: {admitted}")
    g5.cas_put(cas, info["artifact_digest"], component)
    logical = str(uuid.uuid5(uuid.NAMESPACE_URL, "v29-g7-reentry-host-" + name))
    _insert_artifact(connection, logical=logical, admission=admission,
                     artifact_digest=info["artifact_digest"], abi=host_gate.HOST_ABI,
                     language=language, cas_digest=info["artifact_digest"])
    approved = g5.call_function(
        loader, "SELECT v29_cordis.wasm_artifact_approve_for_execution(%s)",
        dumps({
            "admission_id": admission,
            "approved_builder_identity": g5.BUILDER,
            "artifact_b64": base64.b64encode(component).decode(),
            "build_policy_digest": g5.POLICY,
            "build_policy_version": "v1",
            "logical_artifact_id": logical,
            "surface_digest": host_gate.HOST_SURFACE,
            "v": 1,
        }),
    )
    check(approved["disposition"] == "committed", f"host approval {name}: {approved}")
    cwasm = budget.precompile(budget.ensure_helper(), component, name)
    cwasm_digest = g5.sha256(cwasm)
    g5.cas_put(cas, cwasm_digest, cwasm)
    build = _insert_build_attestation(connection, name=name, logical=logical,
                                      approval=approved["approval_id"], cwasm_digest=cwasm_digest)
    return {"admission": admission, "logical": logical, "build": build,
            "approval": approved["approval_id"], "info": info}


def _native_build_identity() -> str:
    inputs = list(migrations.g5_executor_source_inputs())
    for relative in (
        "host_expected_contract_manifest.json",
        "host_runtime_manifest.json",
        "host_import_ddl_manifest.json",
        "src/pg_guard.c",
    ):
        inputs.append(CRATE / relative)
    inputs.sort(key=lambda path: path.relative_to(CRATE).as_posix())
    return migrations._g5_executor_digest_inputs(CRATE, tuple(inputs))


_PRINCIPAL_ID = str(uuid.uuid4())
_ROOT_FIBER = None
_ROOT_EPISODE = None


def _ensure_identity(connection, host: dict, *, principal_id: str | None = None) -> dict:
    """Create the authoritative run/effect/pin rows consumed by the native gate."""
    if "identity" in host:
        if principal_id is not None and host["identity"]["principal_id"] != principal_id:
            raise ValueError("host already bound to another principal")
        return host["identity"]
    # Multiple principals can exercise the same admitted build. Each fixture
    # provider still needs its own unique (realm, key) and matching pin key.
    service_key = host["build"] if principal_id is None else f"{host['build']}-{principal_id}"
    principal_id = _PRINCIPAL_ID if principal_id is None else principal_id
    from test_episode_snapshot import _create_episode, _create_fiber

    with connection.cursor() as cursor:
        provider_scope = uuid.uuid4()
        provider_install = uuid.uuid4()
        cursor.execute("INSERT INTO v29_cordis.scopes (scope_id) VALUES (%s)", (str(provider_scope),))
        cursor.execute("SELECT session_user::text")
        role = cursor.fetchone()[0]
        cursor.execute("SELECT attestation_id::text FROM pgagent_wasm.artifact_build_attestation WHERE build_id = %s::uuid", (host["build"],))
        attestation = cursor.fetchone()[0]
        cursor.execute(
            "INSERT INTO v29_cordis.installs (install_id, scope_id, identity, version, manifest, manifest_digest, contracts, contracts_digest, logical_artifact_id, artifact_kind, artifact_bytes_digest, build_id, approval_id, attestation_id, state) VALUES (%s,%s,%s,'1','{}'::jsonb,%s,'{}'::jsonb,%s,%s,'wasm_component',%s,%s,%s,%s,'installed')",
            (str(provider_install), str(provider_scope), "g7-host-" + host["build"], host["info"]["artifact_digest"], host["info"]["artifact_digest"], host["info"]["artifact_digest"], host["info"]["artifact_digest"], host["build"], host["approval"], attestation),
        )
        global _ROOT_FIBER, _ROOT_EPISODE
        provider_fiber = _create_fiber(
            cursor, provider_scope, provider_install,
            owner_fiber_id=_ROOT_FIBER, owner_episode_id=_ROOT_EPISODE,
        )
        provider_episode = _create_episode(cursor, provider_fiber)
        if _ROOT_FIBER is None:
            _ROOT_FIBER = provider_fiber
            _ROOT_EPISODE = provider_episode
        scope = uuid.uuid4()
        install = uuid.uuid4()
        cursor.execute("INSERT INTO v29_cordis.scopes (scope_id) VALUES (%s)", (str(scope),))
        cursor.execute(
            "INSERT INTO v29_cordis.installs (install_id, scope_id, identity, version, manifest, manifest_digest, contracts, contracts_digest, logical_artifact_id, artifact_kind, state) VALUES (%s,%s,%s,'1','{}'::jsonb,%s,'{}'::jsonb,%s,%s,'wasm_component','installed')",
            (str(install), str(scope), "g7-consumer-" + host["build"], host["info"]["artifact_digest"], host["info"]["artifact_digest"], host["info"]["artifact_digest"]),
        )
        fiber = _create_fiber(cursor, scope, install, owner_fiber_id=provider_fiber, owner_episode_id=provider_episode)
        episode = _create_episode(cursor, fiber)
        run_id = str(uuid.uuid4())
        effect_id = str(uuid.uuid4())
        pin_id = str(uuid.uuid4())
        contribution_id = str(uuid.uuid4())
        request_key = "g7-request-" + uuid.uuid4().hex
        request_digest = g5.sha256(b"g7-request:" + run_id.encode())
        contract_digest = g5.sha256(b"g7-contract:" + host["build"].encode())
        descriptor_digest = g5.sha256(b"g7-descriptor:" + host["build"].encode())
        cursor.execute(
            "INSERT INTO v29_cordis.requests (principal, request_key, verb, request_canonical_bytes, request_digest) VALUES (%s,%s,'run_start',%s,%s)",
            (principal_id, request_key, b"{}", request_digest),
        )
        cursor.execute(
            "INSERT INTO v29_cordis.runs (run_id, owner_fiber_id, owner_episode_id, scope_id, status, remaining_steps) VALUES (%s,%s,%s,%s,'running',8)",
            (run_id, str(fiber), str(episode), str(scope)),
        )
        cursor.execute(
            "INSERT INTO v29_cordis.session_bindings (session_id, principal, client_session_key, current_run_id, current_run_request_key) VALUES (%s,%s,%s,%s,%s)",
            (str(uuid.uuid4()), principal_id, "g7-client-" + uuid.uuid4().hex, run_id, request_key),
        )
        cursor.execute(
            "INSERT INTO v29_cordis.effects (effect_id, run_id, fiber_id, episode_id, kind, status, input, input_digest, request_actor, attempt, fence) VALUES (%s,%s,%s,%s,'host_io','ready','{}'::jsonb,%s,%s,1,0)",
            (effect_id, run_id, str(fiber), str(episode), request_digest, role),
        )
        cursor.execute(
            "INSERT INTO v29_cordis.contributions (contribution_id, fiber_id, episode_id, seq, kind, realm, key, descriptor, descriptor_digest, inverse, inverse_digest, contract_version, contract_digest, state) VALUES (%s,%s,%s,0,'service','g7',%s,'{}'::jsonb,%s,'{}'::jsonb,%s,'1',%s,'active')",
            (contribution_id, str(provider_fiber), str(provider_episode), service_key, descriptor_digest, request_digest, contract_digest),
        )
        cursor.execute(
            "INSERT INTO v29_cordis.pins (pin_id, consumer_run_id, key, contribution_id, provider_fiber_id, provider_episode_id, provider_epoch, contract_digest, frozen_descriptor) VALUES (%s,%s,%s,%s,%s,%s,0,%s,'{}'::jsonb)",
            (pin_id, run_id, service_key, contribution_id, str(provider_fiber), str(provider_episode), contract_digest),
        )
        cursor.execute("SELECT pg_backend_pid()")
        backend_pid = cursor.fetchone()[0]
    connection.commit()
    identity = {
        "principal_id": principal_id,
        "backend_pid": backend_pid,
        "run_id": run_id,
        "effect_id": effect_id,
        "attempt_id": str(uuid.uuid5(uuid.NAMESPACE_URL, f"v29-harness-attempt:{effect_id}:1:0")),
        "attempt": 1,
        "fence": 0,
        "fiber_id": str(fiber),
        "episode_id": str(episode),
        "epoch": 0,
        "pin_id": pin_id,
        "approval_id": host["approval"],
        "attestation_id": attestation,
        "contract_digest": contract_digest,
        "descriptor_digest": descriptor_digest,
    }
    host["identity"] = identity
    return identity


def _principal_scope(connection) -> str:
    """The principal UUID shared by the authoritative fixture registrations."""
    return "principal:" + _PRINCIPAL_ID


def _publish_host_policy(connection, loader, child_approval: str, *, salt: str = "", op: str = "invoke", native_build_digest: str | None = None, principal_scope: str | None = None) -> str:
    scope = principal_scope or _principal_scope(connection)
    registration_id = str(uuid.uuid5(uuid.NAMESPACE_URL, "v29-g7-r01-callback-" + child_approval + salt + op))
    with connection.cursor() as cursor:
        cursor.execute("SELECT (pg_catalog.now() + interval '1 hour')::text")
        expires = cursor.fetchone()[0]
        cursor.execute(
            "SELECT pgagent_wasm.host_callback_binding_digest(%s::uuid, %s, %s, %s, %s, %s, %s, %s::timestamptz)",
            (registration_id, 1, "invoke", child_approval, op, "fiber", scope, expires),
        )
        binding_digest = cursor.fetchone()[0]
    connection.commit()
    registered = g5.call_function(
        loader, "SELECT pgagent_wasm.host_callback_register(%s)",
        registry._apply_envelope(
            v="1", registration_id=registration_id, registration_version=1,
            target_kind="invoke", artifact_approval_id=child_approval, op=op,
            resource="fiber", principal_scope=scope, expires_at=expires,
            registration_digest=binding_digest, supersedes_registration_version=None,
        ),
    )
    check(registered["disposition"] == "committed", f"callback registration: {registered}")
    policy_id = str(uuid.uuid5(uuid.NAMESPACE_URL, "v29-g7-r01-policy-" + child_approval + salt + op))
    published = g5.call_function(
        loader, "SELECT pgagent_wasm.host_import_policy_publish(%s)",
        registry._policy_envelope(
            policy_id,
            host_runtime_manifest_digest=host_manifest()["manifest_digest"],
            resolver_manifest_digest=host_gate.HOST_RESOLVER,
            native_build_digest=native_build_digest or _native_build_identity(),
            callback_set_digest=g5.sha256(binding_digest.encode()),
            qualification_cluster_nonce="g7-r01-live",
        ),
    )
    check(published["disposition"] == "committed", f"host policy publish: {published}")
    return policy_id


def _revoke_callback(loader, child_approval: str, *, salt: str = "", op: str = "invoke") -> None:
    registration_id = str(uuid.uuid5(uuid.NAMESPACE_URL, "v29-g7-r01-callback-" + child_approval + salt + op))
    revoked = g5.call_function(
        loader, "SELECT pgagent_wasm.host_callback_revoke(%s)",
        registry._apply_envelope(v="1", registration_id=registration_id),
    )
    check(revoked["disposition"] == "committed", f"callback revoke: {revoked}")


def _root_payload(host: dict, policy_id: str, request: bytes) -> bytes:
    payload = {
        "v": 1,
        "policy_id": policy_id,
        "admission_id": host["admission"],
        "logical_artifact_id": host["logical"],
        "build_id": host["build"],
        "input_b64": base64.b64encode(request).decode(),
        "budget": {
            "depth": 1,
            "fuel": 1000000000,
            "input_bytes": 1048576,
            "memory_bytes": 16777216,
            "output_bytes": 1048576,
            "table_elements": 1024,
        },
    }
    payload.update(host["identity"])
    return dumps(payload)


def _execute_host(connection, payload: bytes, *, statement_timeout_ms: int | None = None) -> dict:
    with connection.cursor() as cursor:
        cursor.execute("BEGIN ISOLATION LEVEL REPEATABLE READ")
        if statement_timeout_ms is not None:
            cursor.execute("SET LOCAL statement_timeout = %s", (statement_timeout_ms,))
        cursor.execute("SELECT pgagent_wasm.execute_host_step(%s)", (payload,))
        raw = cursor.fetchone()[0]
        cursor.execute("SELECT pg_backend_pid()")
        backend_pid = cursor.fetchone()[0]
    connection.commit()
    if isinstance(raw, memoryview):
        raw = raw.tobytes()
    document = json.loads(bytes(raw).decode())
    document["observed_backend_pid"] = backend_pid
    return document


def live() -> int:
    budget, reason = build_inputs()
    if budget is None:
        for section in ("R01", "R02", "R03", "R04", "R05", "R06"):
            not_run(section, reason)
        return 2
    if reason:
        for section in ("R01", "R02", "R03", "R04", "R05", "R06"):
            not_run(section, reason)
        return 2

    manifest = host_manifest()
    resolver = CRATE / "resolver/target/release/pgagent_wasm_resolver"
    if not resolver.is_file():
        for section in ("R01", "R02", "R03", "R04", "R05", "R06"):
            not_run(section, "pinned admit-host resolver binary is absent (not built)")
        return 2

    cluster = migrations.ScratchCluster.create(str(uuid.uuid4()), "g7-reentry")
    try:
        stage_host_extension(cluster.install_dir)
        connection = cluster.connect()
        try:
            migrations._apply_registered_steps(connection, migrations._load_step_registry(profile="g7"))
            with connection.cursor() as cursor:
                cursor.execute("DROP EXTENSION IF EXISTS pgagent_wasm")
                cursor.execute("CREATE EXTENSION pgagent_wasm VERSION '1.0.0'")
                cursor.execute("ALTER EXTENSION pgagent_wasm UPDATE TO '1.1.0'")
                cursor.execute(
                    "SELECT extversion FROM pg_extension WHERE extname = 'pgagent_wasm'"
                )
                check(cursor.fetchone()[0] == "1.1.0", "the extension reaches 1.1.0")
                cursor.execute(
                    "SELECT to_regprocedure('pgagent_wasm._execute_host_step_native(bytea)')"
                )
                check(cursor.fetchone()[0] is not None, "the host native member exists")
            connection.commit()

            # G01: default closed, no policy row.
            with connection.cursor() as cursor:
                cursor.execute("SELECT pgagent_wasm.execute_host_step(%s::bytea)",
                               (b'{"policy_id":"00000000-0000-0000-0000-000000000000"}',))
                refusal = json.loads(bytes(cursor.fetchone()[0]).decode("utf-8"))
            connection.commit()
            check(refusal["reason_code"] == "host_import_disabled",
                  "no policy row keeps host import disabled")

            # Real R01: two language directions, each with its own approved
            # root/child artifacts and exactly one live callback registration.
            golden = json.loads((ROOT / "v29/wasm/vectors/golden.json").read_text())
            success_case = next(case for case in golden["cases"] if case["id"] == "GOLD-DISPATCH-N-0000000000000042")
            request = base64.b64decode(success_case["request"]["data"])
            expected_output = base64.b64decode(success_case["response"]["data"])
            cas = ROOT / "v29/.scratch/g7-reentry-cas"
            cas.mkdir(mode=0o700, parents=True, exist_ok=True)
            with connection.cursor() as cursor:
                cursor.execute("ALTER DATABASE " + cluster.database + " SET pgagent_wasm.cas_root = %s", (str(cas),))
                for login, group in (("loader", "v29_loader_admin"), ("migration", "v29_migration_admin")):
                    name = "v29t_" + uuid.uuid4().hex[:12]
                    cursor.execute("CREATE ROLE " + name + " LOGIN INHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS")
                    cursor.execute("GRANT " + group + " TO " + name)
                    if login == "loader":
                        loader_login = name
                    else:
                        migration_login = name
            connection.commit()
            connection.close()
            connection = cluster.connect()
            loader = cluster.connect(login=loader_login)
            migration = cluster.connect(login=migration_login)
            try:
                core_contract = json.loads(g5.CONTRACT_PATH.read_text())
                core_registered = g5.call_function(
                    migration, "SELECT pgagent_wasm.expected_contract_register(%s)",
                    dumps({
                        "v": 1, "contract_id": g5.CONTRACT_ID,
                        "package": "pgagent:fiber-core", "version": "1.0.0", "world": "fiber",
                        "expected_wit_source_digest": core_contract["expected_wit_source_digest"],
                        "expected_surface_digest": g5.SURFACE,
                        "contract_document_digest": g5.sha256(g5.CONTRACT_PATH.read_bytes()),
                        "parser_coordinate": g5.PARSER, "surface_model_version": 1,
                    }),
                )
                check(core_registered["disposition"] == "committed", f"core expected contract: {core_registered}")
                contract = json.loads(host_gate.HOST_CONTRACT.read_text())
                registered = g5.call_function(
                    migration, "SELECT pgagent_wasm.expected_contract_register(%s)",
                    dumps({
                        "v": 1, "contract_id": host_gate.HOST_CONTRACT_ID,
                        "package": "pgagent:fiber-host", "version": "1.1.0", "world": "fiber",
                        "expected_wit_source_digest": contract["expected_wit_source_digest"],
                        "expected_surface_digest": host_gate.HOST_SURFACE,
                        "contract_document_digest": g5.sha256(host_gate.HOST_CONTRACT.read_bytes()),
                        "parser_coordinate": g5.PARSER, "surface_model_version": 1,
                    }),
                )
                check(registered["disposition"] == "committed", f"host expected contract: {registered}")
                g5.arm(connection, str(cas))
                c17_host = (ROOT / "v29/.scratch/g71-c17-host/build/declared.wasm").read_bytes()
                rust_host = (ROOT / "v29/.scratch/g71-rust-host/build/declared.wasm").read_bytes()
                c17_core = (ROOT / "v29/.scratch/g62-c17/build/declared.wasm").read_bytes()
                rust_core = (ROOT / "v29/.scratch/g6-2-rust/build/declared.wasm").read_bytes()
                directions = [("c17_host_rust_core", c17_host, rust_core, "c17", "rust"),
                              ("rust_host_c17_core", rust_host, c17_core, "rust", "c17")]
                for name, host_component, child_component, host_language, child_language in directions:
                    host = _admit_host(connection, loader, cas, host_component, name + "-host", host_language, budget)
                    _ensure_identity(connection, host)
                    child = _admit_core(connection, loader, cas, child_component, name + "-core", child_language, budget)
                    policy_id = _publish_host_policy(connection, loader, child["approval"])
                    result = _execute_host(connection, _root_payload(host, policy_id, request))
                    check(result["disposition"] == "ok", f"R01 {name} refused: {result}")
                    check(result["entered"] == 1, f"R01 {name} entered: {result}")
                    check(result["backend_pid"] == result["observed_backend_pid"], f"R01 {name} backend identity")
                    check(base64.b64decode(result["output_b64"]) == expected_output,
                          f"R01 {name} child output drives parent output")
                    with connection.cursor() as cursor:
                        cursor.execute("SELECT coalesce(sum(fuel_consumed), 0), count(*) FROM pgagent_wasm.step_receipts WHERE build_id = %s::uuid", (host["build"],))
                        fuel, receipt_count = cursor.fetchone()
                    check(fuel > 0, f"R01 {name} fuel consumed: {fuel}")
                    check(receipt_count > 0, f"R01 {name} root build receipt binding")
                    with connection.cursor() as cursor:
                        cursor.execute("SELECT count(*) FROM pgagent_wasm.step_execution_links")
                        frames = cursor.fetchone()[0]
                    check(frames >= 2, f"R01 {name} wrote root and child frames")
                    # Keep only one registration live for the next direction.
                    _revoke_callback(loader, child["approval"])
                with connection.cursor() as cursor:
                    cursor.execute(
                        "WITH child_counts AS ("
                        " SELECT root_step_execution_id, count(*) AS children, count(distinct step_execution_id) AS distinct_children"
                        " FROM pgagent_wasm.step_execution_links WHERE depth = 2 GROUP BY root_step_execution_id)"
                        " SELECT count(*), coalesce(sum(children), 0), coalesce(sum(distinct_children), 0) FROM child_counts"
                    )
                    roots, child_frames, distinct_child_frames = cursor.fetchone()
                check(roots == 2 and child_frames == 4 and distinct_child_frames == 4,
                      "R02 proves two fresh, distinct child executions per root")
                entries_policy = _publish_host_policy(connection, loader, child["approval"], salt="-entries", op="__child_entries")
                entries_result = _execute_host(connection, _root_payload(host, entries_policy, request))
                check(base64.b64decode(entries_result["output_b64"]) == b"4", "R02 native child-entry counter is four")
                _revoke_callback(loader, child["approval"], salt="-entries", op="__child_entries")
                print("R01/R02 passed: C17->Rust and Rust->C17 same-backend child output verified")
                check(manifest["transaction_isolation"] == "repeatable read",
                      "the host runtime manifest pins repeatable read")

                # A large input must use the bounded arena allocator without
                # overwriting guest memory or producing a null-slice failure.
                large_policy = _publish_host_policy(connection, loader, child["approval"], salt="-large")
                large = _execute_host(connection, _root_payload(host, large_policy, request + b"\x00" * 8192))
                check(large["disposition"] == "ok", f"large input must return a typed result: {large}")
                check(base64.b64decode(large["output_b64"]), "large input returns a typed payload")
                with connection.cursor() as cursor:
                    cursor.execute("SELECT 1")
                    check(cursor.fetchone()[0] == 1, "backend remains healthy after large input")
                _revoke_callback(loader, child["approval"], salt="-large")

                # Consecutive odd-sized allocations must not overlap or lose
                # their old contents, and the larger arena covers both callbacks.
                alloc_policy = _publish_host_policy(connection, loader, child["approval"], salt="-alloc", op="__alloc_probe")
                alloc_result = _execute_host(connection, _root_payload(host, alloc_policy, request))
                check(alloc_result["disposition"] == "ok", f"allocator probe failed: {alloc_result}")
                check(base64.b64decode(alloc_result["output_b64"]) == b"alloc_ok", "odd allocations preserve old bytes")
                _revoke_callback(loader, child["approval"], salt="-alloc", op="__alloc_probe")

                # The policy must also bind the actual loaded native build.
                bad_policy = _publish_host_policy(connection, loader, child["approval"], salt="-native-bad", native_build_digest="00" * 32)
                bad_build = _execute_host(connection, _root_payload(host, bad_policy, request))
                check(bad_build["reason_code"] == "native_build_mismatch", f"native build mismatch must be refused: {bad_build}")
                _revoke_callback(loader, child["approval"], salt="-native-bad")

                # R03: a typed child error is returned as parent data after the
                # child subtransaction rolls back; no child success receipt exists.
                negative = json.loads((ROOT / "v29/wasm/vectors/abi-negative.json").read_text())
                error_case = next(case for case in negative["cases"] if case["id"] == "NEG-GUEST-INPUT-LEN-7-01")
                error_request = base64.b64decode(error_case["request"]["data"])
                policy_id = _publish_host_policy(connection, loader, child["approval"], salt="-r03")
                typed = _execute_host(connection, _root_payload(host, policy_id, error_request))
                check(typed["disposition"] == "ok", f"R03 parent must survive typed child error: {typed}")
                check(base64.b64decode(typed["output_b64"]), "R03 typed child error payload is present")
                with connection.cursor() as cursor:
                    cursor.execute("SELECT count(*) FROM pgagent_wasm.step_receipts WHERE build_id = %s::uuid", (child["build"],))
                    check(cursor.fetchone()[0] == 0, "R03 leaves no child success receipt")
                    cursor.execute("SELECT count(*) FROM pgagent_wasm.step_execution_links WHERE root_step_execution_id = %s::uuid AND depth = 2", (typed["step_execution_id"],))
                    check(cursor.fetchone()[0] == 2, "R03 retains only the two parent diagnostic child frames")
                _revoke_callback(loader, child["approval"], salt="-r03")
                with connection.cursor() as cursor:
                    cursor.execute("SELECT count(*) FROM pgagent_wasm.step_execution_links")
                    frames_before_write_probe = cursor.fetchone()[0]
                write_policy = _publish_host_policy(connection, loader, child["approval"], salt="-r03-write", op="__typed_error_with_write")
                write_result = _execute_host(connection, _root_payload(host, write_policy, request))
                check(write_result["disposition"] == "ok", f"R03 write probe parent must succeed: {write_result}")
                with connection.cursor() as cursor:
                    cursor.execute("SELECT count(*) FROM pgagent_wasm.step_execution_links WHERE root_step_execution_id = %s::uuid AND depth = 2", (write_result["step_execution_id"],))
                    check(cursor.fetchone()[0] == 0, "R03 business write is rolled back before parent success")
                    cursor.execute("SELECT count(*) FROM pgagent_wasm.step_execution_links")
                    check(cursor.fetchone()[0] == frames_before_write_probe + 1, "R03 write probe leaves only the root frame")
                _revoke_callback(loader, child["approval"], salt="-r03-write", op="__typed_error_with_write")
                print("R03 passed: typed child error returned as parent data")

                # R04: a child output-budget failure refuses the parent and adds
                # no successful root or child receipt.
                with connection.cursor() as cursor:
                    cursor.execute("SELECT count(*) FROM pgagent_wasm.step_receipts WHERE outcome = 'ok'")
                    receipts_before = cursor.fetchone()[0]
                    cursor.execute("SELECT count(*) FROM pgagent_wasm.step_execution_links")
                    frames_before = cursor.fetchone()[0]
                policy_id = _publish_host_policy(connection, loader, child["approval"], salt="-r04")
                failing_payload = json.loads(_root_payload(host, policy_id, request))
                failing_payload["budget"]["output_bytes"] = 1
                failed = _execute_host(connection, dumps(failing_payload))
                check(failed["disposition"] == "refused" and failed["reason_code"] == "output_too_large",
                      f"R04 output-budget failure must refuse the parent: {failed}")
                with connection.cursor() as cursor:
                    cursor.execute("SELECT count(*) FROM pgagent_wasm.step_receipts WHERE outcome <> 'ok' AND step_execution_id = %s::uuid", (failed["step_execution_id"],))
                    check(cursor.fetchone()[0] == 1, "R04 keeps exactly one failed diagnostic outside the business boundary")
                with connection.cursor() as cursor:
                    cursor.execute("SELECT count(*) FROM pgagent_wasm.step_receipts WHERE outcome = 'ok'")
                    check(cursor.fetchone()[0] == receipts_before, "R04 leaves no orphan success receipt")
                    cursor.execute("SELECT count(*) FROM pgagent_wasm.step_receipts WHERE build_id = %s::uuid", (child["build"],))
                    check(cursor.fetchone()[0] == 0, "R04 leaves no child success receipt")
                    cursor.execute("SELECT count(*) FROM pgagent_wasm.step_execution_links")
                    check(cursor.fetchone()[0] == frames_before, "R04 rolls back the whole frame tree")
                _revoke_callback(loader, child["approval"], salt="-r04")
                print("R04 passed: parent failure has no orphan success receipt")

                # A child trap is terminal even if the guest ignores the error.
                with connection.cursor() as cursor:
                    cursor.execute("SELECT count(*) FROM pgagent_wasm.step_execution_links")
                    frames_before_trap = cursor.fetchone()[0]
                policy_id = _publish_host_policy(connection, loader, child["approval"], salt="-child-trap", op="__child_trap")
                child_trap = _execute_host(connection, _root_payload(host, policy_id, request))
                check(child_trap["disposition"] == "refused", f"child trap must defeat guest Ok: {child_trap}")
                with connection.cursor() as cursor:
                    cursor.execute("SELECT count(*) FROM pgagent_wasm.step_execution_links")
                    check(cursor.fetchone()[0] == frames_before_trap, "child trap rolls back the frame tree")
                _revoke_callback(loader, child["approval"], salt="-child-trap", op="__child_trap")

                # Mandatory frame insertion must fail closed, never silently succeed.
                with connection.cursor() as cursor:
                    cursor.execute("SELECT count(*) FROM pgagent_wasm.step_execution_links")
                    frames_before_error = cursor.fetchone()[0]
                policy_id = _publish_host_policy(connection, loader, child["approval"], salt="-frame-error", op="__frame_error")
                frame_error = _execute_host(connection, _root_payload(host, policy_id, request))
                check(frame_error["disposition"] == "refused", f"frame insert failure must refuse: {frame_error}")
                with connection.cursor() as cursor:
                    cursor.execute("SELECT count(*) FROM pgagent_wasm.step_execution_links")
                    check(cursor.fetchone()[0] == frames_before_error, "frame insert failure rolls back the tree")
                _revoke_callback(loader, child["approval"], salt="-frame-error", op="__frame_error")

                # An adversarial guest ignores the Driver error and returns Ok;
                # native must_finish must still refuse and roll back the tree.
                with connection.cursor() as cursor:
                    cursor.execute("SELECT count(*) FROM pgagent_wasm.step_execution_links")
                    frames_before_driver = cursor.fetchone()[0]
                policy_id = _publish_host_policy(connection, loader, child["approval"], salt="-driver-error", op="__driver_error")
                driver_error = _execute_host(connection, _root_payload(host, policy_id, request))
                check(driver_error["disposition"] == "refused", f"Driver error must defeat guest Ok: {driver_error}")
                with connection.cursor() as cursor:
                    cursor.execute("SELECT count(*) FROM pgagent_wasm.step_execution_links")
                    check(cursor.fetchone()[0] == frames_before_driver, "Driver error rolls back the frame tree")
                _revoke_callback(loader, child["approval"], salt="-driver-error", op="__driver_error")

                # R05: a recoverable PG ERROR in a callback is a typed value,
                # and the same backend remains healthy.
                policy_id = _publish_host_policy(connection, loader, child["approval"], salt="-r05", op="__pg_error")
                recovered = _execute_host(connection, _root_payload(host, policy_id, request))
                check(recovered["disposition"] == "ok", f"R05 PG error must be a typed value: {recovered}")
                check(base64.b64decode(recovered["output_b64"]).startswith(b"pg_callback_error:22012"),
                      "R05 returns the guarded SQLSTATE")
                with connection.cursor() as cursor:
                    cursor.execute("SELECT 1")
                    check(cursor.fetchone()[0] == 1, "R05 backend remains healthy")
                _revoke_callback(loader, child["approval"], salt="-r05", op="__pg_error")
                depth_policy = _publish_host_policy(connection, loader, child["approval"], salt="-depth-r05", op="__guard_depth")
                depth_result = _execute_host(connection, _root_payload(host, depth_policy, request))
                check(base64.b64decode(depth_result["output_b64"]) == b"1", "R05 leaves only the active root guard depth")
                _revoke_callback(loader, child["approval"], salt="-depth-r05", op="__guard_depth")
                print("R05 passed: recoverable PG error became typed value")

                # R06: statement_timeout/cancel propagates only after the guest
                # tree is dropped, and the backend can run the next statement.
                policy_id = _publish_host_policy(connection, loader, child["approval"], salt="-r06", op="__pg_cancel")
                with connection.cursor() as cursor:
                    cursor.execute("SELECT count(*) FROM pgagent_wasm.step_execution_links")
                    frames_before_cancel = cursor.fetchone()[0]
                connection.commit()
                try:
                    cancelled = _execute_host(connection, _root_payload(host, policy_id, request), statement_timeout_ms=100)
                    raise AssertionError(f"R06 cancel did not propagate: {cancelled}")
                except Exception as exc:
                    check(getattr(exc, "pgcode", None) == "57014", f"R06 SQLSTATE must be 57014: {exc}")
                    connection.rollback()
                with connection.cursor() as cursor:
                    cursor.execute("SELECT count(*) FROM pgagent_wasm.step_execution_links")
                    check(cursor.fetchone()[0] == frames_before_cancel, "R06 rolls back the callback-entry frame")
                    cursor.execute("SELECT 1")
                    check(cursor.fetchone()[0] == 1, "R06 backend remains healthy after cancel")
                _revoke_callback(loader, child["approval"], salt="-r06", op="__pg_cancel")
                depth_policy = _publish_host_policy(connection, loader, child["approval"], salt="-depth-r06", op="__guard_depth")
                depth_result = _execute_host(connection, _root_payload(host, depth_policy, request))
                check(base64.b64decode(depth_result["output_b64"]) == b"1", "R06 leaves only the active root guard depth after cancel")
                _revoke_callback(loader, child["approval"], salt="-depth-r06", op="__guard_depth")
                print("R06 passed: statement timeout propagated and backend recovered")

                # A direct pre-guest ERROR must happen before root begin and
                # leave no open guard/frame state on backend reuse.
                policy_id = _publish_host_policy(connection, loader, child["approval"], salt="-pre-guest")
                with connection.cursor() as cursor:
                    cursor.execute("SELECT count(*) FROM pgagent_wasm.step_execution_links")
                    frames_before_pre_guest = cursor.fetchone()[0]
                    cursor.execute("SET pgagent_wasm.pre_guest_fault = '22012'")
                connection.commit()
                try:
                    _execute_host(connection, _root_payload(host, policy_id, request))
                    raise AssertionError("pre-guest ERROR did not propagate")
                except Exception as exc:
                    check(getattr(exc, "pgcode", None) == "22012", f"pre-guest SQLSTATE must be 22012: {exc}")
                    connection.rollback()
                with connection.cursor() as cursor:
                    cursor.execute("RESET pgagent_wasm.pre_guest_fault")
                    cursor.execute("SELECT count(*) FROM pgagent_wasm.step_execution_links")
                    check(cursor.fetchone()[0] == frames_before_pre_guest, "pre-guest ERROR leaves no frame tree")
                    cursor.execute("SELECT 1")
                    check(cursor.fetchone()[0] == 1, "backend remains healthy after pre-guest ERROR")
                _revoke_callback(loader, child["approval"], salt="-pre-guest")
                print("test_reentry: all R01-R06 live cases passed")
                return 0
            finally:
                loader.close()
                migration.close()
        finally:
            connection.close()
    finally:
        cluster.destroy()


def main() -> int:
    test_native_generation()
    test_vectors()
    print(f"test_reentry: static checks={CHECKS}")
    code = live()
    print(f"test_reentry: total checks={CHECKS} not_run={len(NOT_RUN)}")
    for item in NOT_RUN:
        print(f"  NOT_RUN {item}")
    return code


if __name__ == "__main__":
    sys.exit(main())
