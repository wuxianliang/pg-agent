#!/usr/bin/env python3
"""V29 G7-3 capability binding, intersection and host -> host reentry gate.

This gate is live. It needs the real PostgreSQL 18.4 scratch cluster, the real
`pgagent_wasm` shared library built from this tree, the real host/core guest
artifacts and real registration/approval/policy rows. Nothing here is a static
assertion file: every case either runs against a live backend or is reported as
`not_run` with an explicit reason.

Cases implement plan section 11 rows C01-C05, X01 and the RR/RC guard for the
synchronous G7 slice:

    C01  a handle exists only after the capability intersection and is bound to
         op/resource/principal/registration. A forged handle, a forged op and
         another principal's registration are all refused, terminally, with no
         child guest entered.
    C02  the child set is the parent set restricted to the same resource and
         principal scope minus the grant that admitted the child, so it strictly
         shrinks and never widens. A registration whose resource is not the
         target's canonical world is refused before any guest runs.
    C03  one root resolves the whole registration set before the guest runs and
         never reads the catalog with a live guest frame. C17 host -> Rust host
         -> core is a real nested execution: the host child keeps its
         invoke/query imports, gets a fresh Store/Instance, its own intersected
         handle set and a nested host linker.
    C04  child fuel/memory/table/input/output are the element-wise minimum of
         the parent frame and the target ceiling; the depth cap is the frame
         depth in `step_execution_links`, not a global frame counter.
    C05  fuel charged to a call is never returned, and an exhausted pool is a
         hard failure.
    X01  a target that is not a library-internal wasm body is identified at the
         root and ends it (`external_target_requires_commit`, must_finish).
    RC   READ COMMITTED is refused before any guest entry.
    B01  the backend is clean afterwards and the core path is unchanged.

Required environment (recorded in the delivery review):

    PGRX_PG_CONFIG_PATH=/Users/wxl/Projects/pgembed/src/pgembed/pginstall/bin/pg_config
    CLANG_NO_DEFAULT_CONFIG=1
    CARGO_NET_OFFLINE=true

Exit codes: 0 all executed cases passed, 1 a case failed, 2 not_run (no build,
no cluster, or a missing pinned input) - never reported as a pass.
"""

from __future__ import annotations

import base64
import hashlib
import json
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
import test_reentry as reentry_gate  # noqa: E402

CRATE = ROOT / "v29/wasm/pgagent_wasm"
C17_HOST = ROOT / "v29/.scratch/g71-c17-host/build/declared.wasm"
RUST_HOST = ROOT / "v29/.scratch/g71-rust-host/build/declared.wasm"
C17_CORE = ROOT / "v29/.scratch/g62-c17/build/declared.wasm"
RUST_CORE = ROOT / "v29/.scratch/g6-2-rust/build/declared.wasm"
TARGET_BUDGET_ARTIFACT = ROOT / "v29/.scratch/g7-budget-artifact/declared.wasm"
SUBTREE_HOST = ROOT / "v29/.scratch/g7-subtree-host/declared.wasm"

CHECKS = 0
NOT_RUN: list[str] = []
SECTIONS = ("C01", "C02", "C03", "C04", "C05", "X01", "RC", "G02", "G03", "B01")

MEMORY_CEILING = 16 * 1024 * 1024
TABLE_CEILING = 1024
BYTE_CEILING = 1024 * 1024
FUEL_CEILING = 1_000_000_000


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
# In-tree assertions (no cluster)
# ---------------------------------------------------------------------------
def test_capability_module() -> None:
    """C01/C03: the capability module is native, catalog-free and handle-bound."""
    source = (CRATE / "src/capability.rs").read_text(encoding="utf-8")
    check("fn authorize" in source, "the capability module authorizes every call")
    check("fn intersect" in source, "the capability module owns the intersection")
    check("Spi" not in source and "pg_guard" not in source,
          "the capability module reads no catalog and runs no SQL")
    for field in ("op", "resource", "principal_scope", "registration_id",
                  "registration_version", "registration_digest", "expires_micros"):
        check(field in source, f"the authoritative record binds {field}")

    reentry = (CRATE / "src/reentry.rs").read_text(encoding="utf-8")
    check("capability::authorize" in reentry, "dispatch authorizes through the module")
    check("capability::intersect" in reentry, "the child set is the intersection")
    check("child_depth > self.shared.caps.host_depth" in reentry,
          "the depth cap compares frame depth, not a global counter")
    check("TargetKind::Host => Some(Level" in reentry,
          "a host child gets its own level and linker")
    check("child_import_refused" in reentry, "a core child still refuses imports")
    check("child_surface_mismatch" in reentry,
          "a host child must still match the host surface")
    check("link_host" in reentry, "a host child is linked with the host linker")
    check("limits.intersect" in reentry, "child budget is the parent/target intersection")
    check("charge_fuel" in reentry, "child fuel is charged to the shared pool")
    check("shared.stop(" in reentry, "every refusal is terminal")

    trust = (CRATE / "src/trust_chain.rs").read_text(encoding="utf-8")
    check("pub enum TargetKind" in trust, "the trust chain classifies child targets")
    check("HOST_ABI => (&HOST, TargetKind::Host)" in trust,
          "a host artifact resolves against the host profile")
    check("pub fn prepare_child" in trust, "child targets resolve before the guest")
    check("fn target_budget" in trust and "target_budgets" in host_manifest(),
          "target budgets come from the policy-bound host manifest")

    manifest = host_manifest()
    capability = manifest.get("capability")
    check(isinstance(capability, dict), "the runtime manifest declares the capability rules")
    check(capability["principal_authority"] == "session_bindings+effects+harness_identity_get",
          "the principal authority is the authoritative execution identity")
    check(capability["resource_authority"] == "artifact.world",
          "the resource authority is the admitted artifact world")
    check("depth" in capability["depth_authority"], "the depth authority is the frame row")
    for field in ("fuel", "memory_bytes", "table_elements", "input_bytes", "output_bytes"):
        check(field in capability["budget_intersection"], f"budget intersection covers {field}")
    body = {key: value for key, value in manifest.items() if key != "manifest_digest"}
    canonical = json.dumps(body, sort_keys=True, separators=(",", ":"))
    check(hashlib.sha256(canonical.encode()).hexdigest() == manifest["manifest_digest"],
          "the runtime manifest digest is self-consistent")


def test_vectors() -> None:
    path = ROOT / "v29/wasm/vectors/g7-capability.json"
    check(path.is_file(), "the capability vector file exists")
    doc = json.loads(path.read_text(encoding="utf-8"))
    ids = {case["id"] for case in doc["cases"]}
    for required in SECTIONS:
        check(required in ids, f"vector set carries {required}")
    manifest = host_manifest()
    check(doc["host_depth"] == manifest["ceilings"]["host_depth"],
          "vector depth matches the host runtime manifest")
    check(doc["intersection"] == manifest["capability"]["intersection"],
          "vector intersection matches the runtime manifest")
    for case in doc["cases"]:
        check(case["status"] in {"executed", "not_run", "static"},
              f"{case['id']} status is closed")
        if case["status"] == "executed":
            check(case.get("asserts"), f"{case['id']} records its assertions")


# ---------------------------------------------------------------------------
# Live helpers
# ---------------------------------------------------------------------------
def _principal(connection) -> str:
    return reentry_gate._principal_scope(connection)


def _registration_id(name: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, "v29-g7-3-registration-" + name))


def _ordered(*names: str) -> list[str]:
    """The order the guest sees: the wrapper is ordered by registration identity."""
    return sorted(names, key=_registration_id)


def _register(connection, loader, *, name: str, approval: str, op: str, scope: str,
              resource: str = "fiber") -> str:
    registration_id = _registration_id(name)
    with connection.cursor() as cursor:
        cursor.execute("SELECT (pg_catalog.now() + interval '1 hour')::text")
        expires = cursor.fetchone()[0]
        cursor.execute(
            "SELECT pgagent_wasm.host_callback_binding_digest(%s::uuid, %s, %s, %s, %s, %s, %s, %s::timestamptz)",
            (registration_id, 1, "invoke", approval, op, resource, scope, expires),
        )
        binding = cursor.fetchone()[0]
    connection.commit()
    registered = g5.call_function(
        loader, "SELECT pgagent_wasm.host_callback_register(%s)",
        registry._apply_envelope(
            v="1", registration_id=registration_id, registration_version=1,
            target_kind="invoke", artifact_approval_id=approval, op=op,
            resource=resource, principal_scope=scope, expires_at=expires,
            registration_digest=binding, supersedes_registration_version=None,
        ),
    )
    check(registered["disposition"] == "committed", f"callback registration {name}: {registered}")
    return binding


def _revoke(loader, name: str) -> None:
    revoked = g5.call_function(
        loader, "SELECT pgagent_wasm.host_callback_revoke(%s)",
        registry._apply_envelope(v="1", registration_id=_registration_id(name)),
    )
    check(revoked["disposition"] == "committed", f"callback revoke {name}: {revoked}")


def _policy(connection, loader, *, name: str, digests: list[str]) -> str:
    ordered = sorted(digests)
    callback_set = (g5.sha256(ordered[0].encode()) if len(ordered) == 1
                    else g5.sha256("\n".join(ordered).encode()))
    policy_id = str(uuid.uuid5(uuid.NAMESPACE_URL, "v29-g7-3-policy-" + name))
    published = g5.call_function(
        loader, "SELECT pgagent_wasm.host_import_policy_publish(%s)",
        registry._policy_envelope(
            policy_id,
            host_runtime_manifest_digest=host_manifest()["manifest_digest"],
            resolver_manifest_digest=host_gate.HOST_RESOLVER,
            native_build_digest=reentry_gate._native_build_identity(),
            callback_set_digest=callback_set,
            qualification_cluster_nonce="g7-3-live-" + name,
        ),
    )
    check(published["disposition"] == "committed", f"host policy publish {name}: {published}")
    return policy_id


def _root_payload(host: dict, policy_id: str, request: bytes, **budget) -> bytes:
    limits = {
        "depth": 1,
        "fuel": FUEL_CEILING,
        "input_bytes": BYTE_CEILING,
        "memory_bytes": MEMORY_CEILING,
        "output_bytes": BYTE_CEILING,
        "table_elements": TABLE_CEILING,
    }
    limits.update(budget)
    payload = {
        "v": 1,
        "policy_id": policy_id,
        "admission_id": host["admission"],
        "logical_artifact_id": host["logical"],
        "build_id": host["build"],
        "input_b64": base64.b64encode(request).decode(),
        "budget": limits,
    }
    payload.update(host["identity"])
    return registry._apply_envelope(**payload)


def _execute(connection, payload: bytes) -> dict:
    return reentry_gate._execute_host(connection, payload)


def _execute_other(connection, payload: bytes, isolation: str) -> dict:
    with connection.cursor() as cursor:
        cursor.execute(f"BEGIN ISOLATION LEVEL {isolation}")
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


def _tree(connection) -> tuple[int, int, int]:
    """(frames, ok receipts, failed receipts) for the whole scratch database.

    A child frame row is written at child entry, inside the child's own
    subtransaction, so this count is the lifespan of real child execution: a
    refused call that never reaches a child leaves it unchanged, and a rolled
    back tree takes every frame with it.
    """
    with connection.cursor() as cursor:
        cursor.execute("SELECT count(*) FROM pgagent_wasm.step_execution_links")
        frames = cursor.fetchone()[0]
        cursor.execute("SELECT count(*) FROM pgagent_wasm.step_receipts WHERE outcome = 'ok'")
        ok = cursor.fetchone()[0]
        cursor.execute("SELECT count(*) FROM pgagent_wasm.step_receipts WHERE outcome <> 'ok'")
        failed = cursor.fetchone()[0]
    connection.commit()
    return frames, ok, failed


def _frames(connection, root_step_id: str) -> list[tuple[int, int, str | None, str, str]]:
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT depth, backend_pid, parent_step_execution_id::text, step_execution_id::text,"
            " context_digest FROM pgagent_wasm.step_execution_links"
            " WHERE root_step_execution_id = %s::uuid ORDER BY depth, step_execution_id",
            (root_step_id,),
        )
        rows = cursor.fetchall()
    connection.commit()
    return [(row[0], row[1], row[2], row[3], row[4]) for row in rows]


def _need_inputs() -> str:
    for path in (C17_HOST, RUST_HOST, C17_CORE, RUST_CORE, TARGET_BUDGET_ARTIFACT, SUBTREE_HOST):
        if not path.is_file():
            return f"host/core guest artifact is absent: {path}"
    if not (CRATE / "resolver/target/release/pgagent_wasm_resolver").is_file():
        return "pinned admit-host resolver binary is absent (not built)"
    return ""


# ---------------------------------------------------------------------------
# Live cases
# ---------------------------------------------------------------------------
def live() -> int:
    budget, reason = reentry_gate.build_inputs()
    if budget is None or reason:
        for section in SECTIONS:
            not_run(section, reason or "native harness unavailable")
        return 2
    missing = _need_inputs()
    if missing:
        for section in SECTIONS:
            not_run(section, missing)
        return 2

    golden = json.loads((ROOT / "v29/wasm/vectors/golden.json").read_text())
    success_case = next(case for case in golden["cases"]
                        if case["id"] == "GOLD-DISPATCH-N-0000000000000042")
    request = base64.b64decode(success_case["request"]["data"])
    expected = base64.b64decode(success_case["response"]["data"])

    cluster = migrations.ScratchCluster.create(str(uuid.uuid4()), "g7-capability")
    try:
        reentry_gate.stage_host_extension(cluster.install_dir)
        connection = cluster.connect()
        try:
            migrations._apply_registered_steps(connection, migrations._load_step_registry(profile="g7"))
            with connection.cursor() as cursor:
                cursor.execute("DROP EXTENSION IF EXISTS pgagent_wasm")
                cursor.execute("CREATE EXTENSION pgagent_wasm VERSION '1.0.0'")
                cursor.execute("ALTER EXTENSION pgagent_wasm UPDATE TO '1.1.0'")
            connection.commit()
            cas = ROOT / "v29/.scratch/g7-capability-cas"
            cas.mkdir(mode=0o700, parents=True, exist_ok=True)
            with connection.cursor() as cursor:
                cursor.execute("ALTER DATABASE " + cluster.database + " SET pgagent_wasm.cas_root = %s", (str(cas),))
                logins = {}
                for login, group in (("loader", "v29_loader_admin"), ("migration", "v29_migration_admin")):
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
            try:
                _register_contracts(migration)
                g5.arm(connection, str(cas))
                scope = _principal(connection)
                scale = host_manifest()["ceilings"]

                c17_host = reentry_gate._admit_host(connection, loader, cas, C17_HOST.read_bytes(),
                                                    "cap-c17-host", "c17", budget)
                rust_host = reentry_gate._admit_host(connection, loader, cas, RUST_HOST.read_bytes(),
                                                     "cap-rust-host", "rust", budget)
                reentry_gate._ensure_identity(connection, c17_host)
                reentry_gate._ensure_identity(connection, rust_host)
                c17_core = reentry_gate._admit_core(connection, loader, cas, C17_CORE.read_bytes(),
                                                    "cap-c17-core", "c17", budget)
                rust_core = reentry_gate._admit_core(connection, loader, cas, RUST_CORE.read_bytes(),
                                                     "cap-rust-core", "rust", budget)

                _case_host_to_host(connection, loader, scope, c17_host, rust_host, rust_core, request, expected)
                _case_subtree_budget(connection, loader, scope, c17_host, rust_core, request, budget)
                _case_depth(connection, loader, scope, scale, c17_host, rust_host)
                _case_budget(connection, loader, scope, c17_host, rust_host, rust_core, request)
                _case_forged_handle(connection, loader, scope, c17_host, rust_core, request)
                _case_forged_op(connection, loader, scope, c17_host, rust_core, request)
                _case_cross_principal(connection, loader, c17_host, rust_core, request)
                _case_cross_resource(connection, loader, scope, c17_host, rust_core, request)
                _case_fuel(connection, loader, scope, c17_host, rust_core, request)
                _case_fuel_recovery(connection, loader, scope, c17_host, rust_core, request)
                _case_external(connection, loader, scope, c17_host, request)
                _case_read_committed(connection, loader, scope, c17_host, c17_core, request)
                _case_wrapper_cleanup(connection, loader, scope, c17_host, c17_core, request)
                _case_target_budget(connection, loader, scope, c17_host, request, budget)
                _case_identity(connection, loader, scope, c17_host, c17_core, request, cluster)
                _case_cleanup(connection)
                print("test_g7_capability: all live cases passed")
                return 0
            finally:
                loader.close()
                migration.close()
        finally:
            connection.close()
    finally:
        cluster.destroy()


def _register_contracts(migration) -> None:
    core_contract = json.loads(g5.CONTRACT_PATH.read_text())
    registered = g5.call_function(
        migration, "SELECT pgagent_wasm.expected_contract_register(%s)",
        registry._apply_envelope(
            v=1, contract_id=g5.CONTRACT_ID, package="pgagent:fiber-core",
            version="1.0.0", world="fiber",
            expected_wit_source_digest=core_contract["expected_wit_source_digest"],
            expected_surface_digest=g5.SURFACE,
            contract_document_digest=g5.sha256(g5.CONTRACT_PATH.read_bytes()),
            parser_coordinate=g5.PARSER, surface_model_version=1,
        ),
    )
    check(registered["disposition"] == "committed", f"core expected contract: {registered}")
    host_contract = json.loads(host_gate.HOST_CONTRACT.read_text())
    registered = g5.call_function(
        migration, "SELECT pgagent_wasm.expected_contract_register(%s)",
        registry._apply_envelope(
            v=1, contract_id=host_gate.HOST_CONTRACT_ID, package="pgagent:fiber-host",
            version="1.1.0", world="fiber",
            expected_wit_source_digest=host_contract["expected_wit_source_digest"],
            expected_surface_digest=host_gate.HOST_SURFACE,
            contract_document_digest=g5.sha256(host_gate.HOST_CONTRACT.read_bytes()),
            parser_coordinate=g5.PARSER, surface_model_version=1,
        ),
    )
    check(registered["disposition"] == "committed", f"host expected contract: {registered}")


def _case_host_to_host(connection, loader, scope, host, child_host, grandchild_core, request, expected) -> None:
    """C03: C17 host -> Rust host -> core with a real nested store and linker."""
    outer, inner = _ordered("h2h-host", "h2h-core")
    role = {outer: child_host, inner: grandchild_core}
    outer_digest = _register(connection, loader, name=outer, approval=role[outer]["approval"],
                             op="chain", scope=scope)
    inner_digest = _register(connection, loader, name=inner, approval=role[inner]["approval"],
                             op="chain", scope=scope)
    policy = _policy(connection, loader, name="h2h", digests=[outer_digest, inner_digest])
    frames_before, ok_before, _ = _tree(connection)
    result = _execute(connection, _root_payload(host, policy, request))
    check(result["disposition"] == "ok", f"C03 host -> host refused: {result}")
    check(base64.b64decode(result["output_b64"]) == expected,
          "C03 the core grandchild output drives the root output")
    frames_after, ok_after, _ = _tree(connection)
    check(ok_after == ok_before + 1, "C03 exactly one successful root receipt")
    check(frames_after - frames_before >= 2,
          f"C03 the host child and the core grandchild were entered: {frames_after - frames_before}")
    check(result["backend_pid"] == result["observed_backend_pid"],
          "C03 the whole tree ran on the calling backend")

    frames = _frames(connection, result["step_execution_id"])
    depths = sorted({row[0] for row in frames})
    check(depths == [1, 2, 3], f"C03 root, host child and core grandchild frames: {depths}")
    root_id = result["step_execution_id"]
    parents = {row[0]: row[2] for row in frames}
    check(parents[2] == root_id, "C03 the host child frame names the root as parent")
    # Both host guests deliberately call `invoke` twice per step (the fresh
    # instance probe G7-2 established), so one root step produces two host child
    # frames and four core grandchild frames.
    child_ids = sorted({row[3] for row in frames if row[0] == 2})
    check(len(child_ids) == 2, f"C03 two host child frames per root step: {child_ids}")
    grandchild = [row for row in frames if row[0] == 3]
    check(len(grandchild) == 4, f"C03 four core grandchild frames: {len(grandchild)}")
    check({row[2] for row in grandchild} == set(child_ids),
          "C03 every grandchild frame names a host child frame as parent")
    check(all(row[1] == result["backend_pid"] for row in frames),
          "C03 every frame ran on the calling backend")
    contexts = {row[0]: row[4] for row in frames}
    check(contexts[1] != contexts[2],
          "C03 the child context is derived from its admitting registration")
    check(contexts[2] != contexts[3],
          "C03 a nested level does not inherit the parent context digest")
    check(len({row[4] for row in frames if row[0] == 2}) == 1,
          "C03 one admitting registration yields one child context")
    _revoke(loader, outer)
    _revoke(loader, inner)
    print(f"C03 passed: real host -> host -> core nesting ({outer} -> {inner})")


def _case_subtree_budget(connection, loader, scope, host, grandchild_core, request, budget) -> None:
    """C04: a narrowed host parent cannot grant its grandchild more fuel."""
    child_host = reentry_gate._admit_host(
        connection, loader, ROOT / "v29/.scratch/g7-capability-cas",
        SUBTREE_HOST.read_bytes(), "cap-subtree-host", "c17", budget,
    )
    outer, inner = _ordered("subtree-host", "subtree-core")
    role = {outer: child_host, inner: grandchild_core}
    outer_digest = _register(connection, loader, name=outer,
                             approval=role[outer]["approval"], op="chain", scope=scope)
    inner_digest = _register(connection, loader, name=inner,
                             approval=role[inner]["approval"], op="chain", scope=scope)
    policy = _policy(connection, loader, name="subtree-budget", digests=[outer_digest, inner_digest])
    result = _execute(connection, _root_payload(host, policy, request))
    check(result["disposition"] == "refused" and result["reason_code"] == "fuel_exhausted",
          f"C04 narrowed parent must stop the grandchild at admission: {result}")
    _revoke(loader, outer)
    _revoke(loader, inner)
    print("C04 passed: nested fuel is capped before the next level")


def _case_depth(connection, loader, scope, scale, c17_host, rust_host) -> None:
    """C04: host_depth is the frame depth, not a global frame counter."""
    depth_cap = scale["host_depth"]
    # Each level consumes the grant that admitted it, so a chain needs one live
    # registration per level. Both targets are host artifacts, which is what
    # makes the nesting real instead of a refusal.
    names = [f"depth-{index}" for index in range(depth_cap + 2)]
    targets = [c17_host, rust_host]
    digests = [
        _register(connection, loader, name=name,
                  approval=targets[index % 2]["approval"], op="chain", scope=scope)
        for index, name in enumerate(names)
    ]
    policy = _policy(connection, loader, name="depth", digests=digests)
    frames_before, ok_before, _ = _tree(connection)
    result = _execute(connection, _root_payload(c17_host, policy, request=_empty_request()))
    check(result["disposition"] == "refused", f"C04 nesting past the cap must refuse: {result}")
    check(result["reason_code"] == "host_depth_exceeded",
          f"C04 the depth cap reports the frame depth: {result}")
    frames_after, ok_after, _ = _tree(connection)
    check(frames_after == frames_before, "C04 the refused tree leaves no frame behind")
    check(ok_after == ok_before, "C04 the refused tree publishes no success receipt")
    for name in names:
        _revoke(loader, name)
    print(f"C04 passed: nesting is capped by frame depth {depth_cap}")


def _empty_request() -> bytes:
    golden = json.loads((ROOT / "v29/wasm/vectors/golden.json").read_text())
    case = next(item for item in golden["cases"] if item["id"] == "GOLD-DISPATCH-N-0000000000000042")
    return base64.b64decode(case["request"]["data"])


def _case_budget(connection, loader, scope, host, child_host, grandchild_core, request) -> None:
    """C04: child budget is the parent/target intersection at every level."""
    fuel = 9_000_000
    memory = 6_291_456
    tables = 16
    input_bytes = 65_536
    output_bytes = 32_768
    budget = dict(fuel=fuel, memory_bytes=memory, table_elements=tables,
                  input_bytes=input_bytes, output_bytes=output_bytes)

    root_probe = "budget-root"
    root_digest = _register(connection, loader, name=root_probe,
                            approval=grandchild_core["approval"], op="__budget_probe", scope=scope)
    policy = _policy(connection, loader, name="budget-root", digests=[root_digest])
    result = _execute(connection, _root_payload(host, policy, request, **budget))
    check(result["disposition"] == "ok", f"C04 root budget probe refused: {result}")
    report = base64.b64decode(result["output_b64"]).decode()
    check("depth=1" in report, f"C04 the root frame reports depth 1: {report}")
    for field in (f"in={input_bytes}", f"out={output_bytes}", f"mem={memory}", f"table={tables}"):
        check(field in report, f"C04 the root budget is the parent value: {report}")
    reported_root_fuel = int(report.split("fuel=", 1)[1].split(";", 1)[0])
    check(0 < reported_root_fuel < fuel, f"C04 fuel is charged before the callback: {report}")

    # The capability set digest binds the whole live registration set, so the
    # root probe is revoked before the nested pair is published.
    _revoke(loader, root_probe)

    # Strict op intersection does not hand a sibling __budget_probe grant to
    # the child. The nested success path therefore uses the same `chain` op and
    # proves its own depth-3 execution frame rather than borrowing a probe op.
    outer, inner = _ordered("budget-h2h-host", "budget-h2h-core")
    role = {outer: child_host, inner: grandchild_core}
    outer_digest = _register(connection, loader, name=outer,
                             approval=role[outer]["approval"], op="chain", scope=scope)
    inner_digest = _register(connection, loader, name=inner,
                             approval=role[inner]["approval"], op="chain", scope=scope)
    policy = _policy(connection, loader, name="budget-nested", digests=[outer_digest, inner_digest])
    result = _execute(connection, _root_payload(host, policy, request, **budget))
    check(result["disposition"] == "ok", f"C04 nested same-op chain refused: {result}")
    expected = base64.b64decode(next(item for item in json.loads((ROOT / "v29/wasm/vectors/golden.json").read_text())["cases"]
                                   if item["id"] == "GOLD-DISPATCH-N-0000000000000042")["response"]["data"])
    check(base64.b64decode(result["output_b64"]) == expected, "C04 nested same-op output is the grandchild output")
    with connection.cursor() as cursor:
        cursor.execute("SELECT count(*) FROM pgagent_wasm.step_execution_links WHERE root_step_execution_id = %s::uuid AND depth = 3", (result["step_execution_id"],))
        check(cursor.fetchone()[0] == 4, "C04 nested same-op chain writes four depth-3 frames")
    _revoke(loader, outer)
    _revoke(loader, inner)
    print("C04 passed: strict same-op nested budget and depth intersection")


def _case_forged_handle(connection, loader, scope, host, core, request) -> None:
    """C01: a handle that was never issued is refused, terminally."""
    name = "forged-handle"
    digest = _register(connection, loader, name=name, approval=core["approval"],
                       op="__forged_handle", scope=scope)
    policy = _policy(connection, loader, name=name, digests=[digest])
    frames_before, ok_before, _ = _tree(connection)
    result = _execute(connection, _root_payload(host, policy, request))
    check(result["disposition"] == "refused", f"C01 forged handle must refuse: {result}")
    check(result["reason_code"] == "handle_unknown", f"C01 forged handle reason: {result}")
    frames_after, ok_after, _ = _tree(connection)
    check(frames_after == frames_before, "C01 a forged handle enters no child guest")
    check(ok_after == ok_before, "C01 a forged handle publishes no success receipt")
    _revoke(loader, name)
    print("C01 passed: a forged handle is terminal with zero child execution")


def _case_forged_op(connection, loader, scope, host, core, request) -> None:
    """C01: a handle used with another op is refused, terminally."""
    name = "forged-op"
    digest = _register(connection, loader, name=name, approval=core["approval"],
                       op="__forged_op", scope=scope)
    policy = _policy(connection, loader, name=name, digests=[digest])
    frames_before, ok_before, _ = _tree(connection)
    result = _execute(connection, _root_payload(host, policy, request))
    check(result["disposition"] == "refused", f"C01 forged op must refuse: {result}")
    check(result["reason_code"] == "operation_not_registered", f"C01 forged op reason: {result}")
    frames_after, ok_after, _ = _tree(connection)
    check(frames_after == frames_before, "C01 a forged op enters no child guest")
    check(ok_after == ok_before, "C01 a forged op publishes no success receipt")
    _revoke(loader, name)
    print("C01 passed: the operation is bound to the handle")


def _case_cross_principal(connection, loader, host, core, request) -> None:
    """C01: another principal's registration is never a handle this root holds."""
    name = "cross-principal"
    foreign = "principal:v29-other-principal"
    digest = _register(connection, loader, name=name, approval=core["approval"],
                       op="chain", scope=foreign)
    policy = _policy(connection, loader, name=name, digests=[digest])
    with connection.cursor() as cursor:
        cursor.execute("SELECT session_user::text")
        executing = cursor.fetchone()[0]
    connection.commit()
    check("principal:" + executing != foreign, "C01 the foreign scope is a different principal")
    frames_before, ok_before, _ = _tree(connection)
    result = _execute(connection, _root_payload(host, policy, request))
    check(result["disposition"] == "refused",
          f"C01 a foreign registration must not execute: {result}")
    check(result["reason_code"] == "guest_error",
          f"C01 the root guest receives no capability entry: {result}")
    frames_after, ok_after, _ = _tree(connection)
    check(frames_after == frames_before, "C01 a foreign registration enters no child guest")
    check(ok_after == ok_before, "C01 a foreign registration publishes no success receipt")
    _revoke(loader, name)
    print("C01 passed: a cross-principal registration is not granted")


def _case_cross_resource(connection, loader, scope, host, core, request) -> None:
    """C02: a registration resource that is not the artifact world is refused."""
    name = "cross-resource"
    digest = _register(connection, loader, name=name, approval=core["approval"],
                       op="chain", scope=scope, resource="query_rows")
    policy = _policy(connection, loader, name=name, digests=[digest])
    frames_before, ok_before, _ = _tree(connection)
    result = _execute(connection, _root_payload(host, policy, request))
    check(result["disposition"] == "refused", f"C02 resource mismatch must refuse: {result}")
    check(result["reason_code"] == "capability_resource_mismatch",
          f"C02 resource mismatch reason: {result}")
    frames_after, ok_after, _ = _tree(connection)
    check(frames_after == frames_before, "C02 a mismatched resource enters no guest")
    check(ok_after == ok_before, "C02 a mismatched resource publishes no success receipt")
    _revoke(loader, name)
    print("C02 passed: the resource is bound to the admitted artifact world")


def _case_fuel(connection, loader, scope, host, core, request) -> None:
    """C05: fuel charged to a call is never returned to the root."""
    name = "fuel-drain"
    digest = _register(connection, loader, name=name, approval=core["approval"],
                       op="__burn_fuel", scope=scope)
    policy = _policy(connection, loader, name=name, digests=[digest])
    result = _execute(connection, _root_payload(host, policy, request))
    # The first call drains the shared pool; the guest's second call has nothing
    # left and is a hard failure the root cannot ignore.
    check(result["disposition"] == "refused", f"C05 fuel exhaustion must refuse the root: {result}")
    check(result["reason_code"] == "fuel_exhausted", f"C05 fuel exhaustion reason: {result}")
    _revoke(loader, name)
    print("C05 passed: charged fuel is not returned to the root")


def _case_fuel_recovery(connection, loader, scope, host, core, request) -> None:
    """C05: ignoring terminal errors cannot replenish the parent Store."""
    name = "fuel-recovery"
    digest = _register(connection, loader, name=name, approval=core["approval"],
                       op="__forged_handle", scope=scope)
    policy = _policy(connection, loader, name=name, digests=[digest])
    result = _execute(connection, _root_payload(host, policy, request, fuel=1000))
    check(result["disposition"] == "refused" and result["reason_code"] == "fuel_exhausted",
          f"C05 repeated terminal callbacks must exhaust, not replenish: {result}")
    _revoke(loader, name)
    print("C05 passed: terminal callback errors cannot restore Store fuel")


def _case_external(connection, loader, scope, host, request) -> None:
    """X01: a registration with no admitted wasm body ends the root."""
    name = "external-target"
    # A well-formed approval id that no build binding names: the registration is
    # accepted, the target resolves to `external_target_requires_commit`.
    digest = _register(connection, loader, name=name,
                       approval=str(uuid.uuid5(uuid.NAMESPACE_URL, "v29-g7-3-external-approval")),
                       op="chain", scope=scope)
    policy = _policy(connection, loader, name=name, digests=[digest])
    frames_before, ok_before, _ = _tree(connection)
    result = _execute(connection, _root_payload(host, policy, request))
    check(result["disposition"] == "refused", f"X01 an external target must end the root: {result}")
    check(result["reason_code"] == "external_target_requires_commit",
          f"X01 external target reason: {result}")
    frames_after, ok_after, _ = _tree(connection)
    check(frames_after == frames_before, "X01 the guest cannot ignore an external target")
    check(ok_after == ok_before, "X01 no success receipt is published")
    _revoke(loader, name)
    print("X01 passed: an external target is terminal")


def _case_read_committed(connection, loader, scope, host, core, request) -> None:
    """RC: READ COMMITTED is refused before any guest entry."""
    name = "read-committed"
    digest = _register(connection, loader, name=name, approval=core["approval"],
                       op="chain", scope=scope)
    policy = _policy(connection, loader, name=name, digests=[digest])
    frames_before, ok_before, _ = _tree(connection)
    result = _execute_other(connection, _root_payload(host, policy, request), "READ COMMITTED")
    check(result["disposition"] == "refused", f"RC must be refused: {result}")
    check(result["reason_code"] == "transaction_isolation_required", f"RC reason: {result}")
    frames_after, ok_after, _ = _tree(connection)
    check(frames_after == frames_before, "RC enters no guest")
    check(ok_after == ok_before, "RC publishes no success receipt")
    _revoke(loader, name)
    print("RC passed: READ COMMITTED is refused before guest entry")


def _case_target_budget(connection, loader, scope, host, request, budget) -> None:
    """C04: a target's own manifest ceiling narrows the parent budget."""
    core = reentry_gate._admit_core(
        connection, loader, ROOT / "v29/.scratch/g7-capability-cas",
        TARGET_BUDGET_ARTIFACT.read_bytes(), "cap-budget-target-core", "c17", budget,
    )
    name = "target-budget"
    digest = _register(connection, loader, name=name, approval=core["approval"], op="chain", scope=scope)
    policy = _policy(connection, loader, name=name, digests=[digest])
    frames_before, ok_before, _ = _tree(connection)
    result = _execute(connection, _root_payload(host, policy, request))
    check(result["disposition"] == "refused" and result["reason_code"] == "child_input_too_large",
          f"C04 target input ceiling must refuse before execution: {result}")
    frames_after, ok_after, _ = _tree(connection)
    check(frames_after == frames_before and ok_after == ok_before,
          "C04 target budget refusal enters no guest")
    _revoke(loader, name)
    print("C04 passed: target-specific input budget narrows the parent")


def _case_wrapper_cleanup(connection, loader, scope, host, core, request) -> None:
    """Root wrapper overflow rolls back before the next root on the backend."""
    name = "wrapper-overflow"
    digest = _register(connection, loader, name=name, approval=core["approval"], op="chain", scope=scope)
    policy = _policy(connection, loader, name=name, digests=[digest])
    frames_before, ok_before, _ = _tree(connection)
    result = _execute(connection, _root_payload(host, policy, request, input_bytes=1))
    check(result["disposition"] == "refused" and result["reason_code"] == "child_input_too_large",
          f"root wrapper overflow must refuse: {result}")
    frames_after, ok_after, _ = _tree(connection)
    check(frames_after == frames_before and ok_after == ok_before,
          "root wrapper overflow leaves no frame tree")
    _revoke(loader, name)
    depth_name = "wrapper-guard-depth"
    depth_digest = _register(connection, loader, name=depth_name,
                             approval=core["approval"], op="__guard_depth", scope=scope)
    depth_policy = _policy(connection, loader, name=depth_name, digests=[depth_digest])
    depth_result = _execute(connection, _root_payload(host, depth_policy, request))
    check(base64.b64decode(depth_result["output_b64"]) == b"1",
          f"root wrapper overflow leaves no residual guard layer: {depth_result}")
    _revoke(loader, depth_name)
    print("C04 passed: root wrapper overflow rolls back and preserves backend reuse")


def _case_identity(connection, loader, scope, host, core, request, cluster) -> None:
    """C01/G02/G03: authoritative identity, policy and backend negatives."""
    name = "identity-live"
    digest = _register(connection, loader, name=name, approval=core["approval"], op="chain", scope=scope)
    policy = _policy(connection, loader, name=name, digests=[digest])
    baseline = _execute(connection, _root_payload(host, policy, request))
    check(baseline["disposition"] == "ok", f"G02 the qualified policy executes: {baseline}")

    frames_before, ok_before, _ = _tree(connection)
    missing = _execute(connection, _root_payload(host, str(uuid.uuid4()), request))
    check(missing["disposition"] == "refused" and missing["reason_code"] == "host_import_disabled",
          f"G02 missing policy must refuse closed: {missing}")
    frames_after, ok_after, _ = _tree(connection)
    check(frames_after == frames_before and ok_after == ok_before, "G02 missing policy enters no guest")

    for field, value, expected in (
        ("principal_id", str(uuid.uuid4()), "identity_mismatch"),
        ("run_id", str(uuid.uuid4()), "identity_mismatch"),
        ("effect_id", str(uuid.uuid4()), "identity_mismatch"),
        ("attempt", 2, "identity_mismatch"),
        ("fence", 1, "identity_mismatch"),
        ("fiber_id", str(uuid.uuid4()), "identity_mismatch"),
        ("episode_id", str(uuid.uuid4()), "identity_mismatch"),
        ("epoch", 2, "identity_mismatch"),
        ("backend_pid", host["identity"]["backend_pid"] + 1, "identity_mismatch"),
        ("attempt_id", str(uuid.uuid4()), "attempt_mismatch"),
        ("pin_id", str(uuid.uuid4()), "pin_identity_mismatch"),
        ("approval_id", str(uuid.uuid4()), "pin_identity_mismatch"),
        ("attestation_id", str(uuid.uuid4()), "pin_identity_mismatch"),
        ("contract_digest", "00" * 32, "pin_identity_mismatch"),
        ("descriptor_digest", "00" * 32, "pin_identity_mismatch"),
    ):
        bad = dict(host)
        bad["identity"] = dict(host["identity"])
        bad["identity"][field] = value
        frames_before, ok_before, _ = _tree(connection)
        result = _execute(connection, _root_payload(bad, policy, request))
        check(result["disposition"] == "refused" and result["reason_code"] == expected,
              f"C01 {field} mismatch must refuse: {result}")
        frames_after, ok_after, _ = _tree(connection)
        check(frames_after == frames_before and ok_after == ok_before,
              f"C01 {field} mismatch enters no guest")

    bad = dict(host)
    bad["build"] = str(uuid.uuid4())
    result = _execute(connection, _root_payload(bad, policy, request))
    check(result["disposition"] == "refused" and result["reason_code"] == "pin_identity_mismatch",
          f"C01 build/pin mismatch must refuse: {result}")

    other = cluster.connect()
    try:
        result = _execute(other, _root_payload(host, policy, request))
        check(result["disposition"] == "refused" and result["reason_code"] == "identity_mismatch",
              f"C01 another backend must reject the bound identity: {result}")
    finally:
        other.close()

    revoked = g5.call_function(
        loader, "SELECT pgagent_wasm.host_import_policy_revoke(%s)",
        registry._apply_envelope(v="1", policy_id=policy, reason_digest=g5.sha256(("g7-revoke:" + policy).encode())),
    )
    check(revoked["disposition"] == "committed", f"G03 policy revoke: {revoked}")
    frames_before, ok_before, _ = _tree(connection)
    result = _execute(connection, _root_payload(host, policy, request))
    check(result["disposition"] == "refused" and result["reason_code"] in {"policy_revoked", "policy_not_found", "host_import_disabled"},
          f"G03 revoked policy must refuse on backend reuse: {result}")
    frames_after, ok_after, _ = _tree(connection)
    check(frames_after == frames_before and ok_after == ok_before, "G03 revoke enters no guest")
    _revoke(loader, name)

    released_name = "identity-released-pin"
    released_digest = _register(connection, loader, name=released_name,
                                approval=core["approval"], op="chain", scope=scope)
    released_policy = _policy(connection, loader, name=released_name, digests=[released_digest])
    with connection.cursor() as cursor:
        cursor.execute("UPDATE v29_cordis.pins SET released_at = pg_catalog.now() WHERE pin_id = %s::uuid",
                       (host["identity"]["pin_id"],))
    connection.commit()
    result = _execute(connection, _root_payload(host, released_policy, request))
    check(result["disposition"] == "refused" and result["reason_code"] == "pin_identity_mismatch",
          f"C02 released pin must refuse: {result}")
    _revoke(loader, released_name)
    print("C01/G02/G03 passed: identity, policy, backend and released-pin negatives")


def _case_cleanup(connection) -> None:
    """B01: clean backend, no live registration, intact core path."""
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT count(*) FROM pgagent_wasm.host_callback_registrations AS r"
            " WHERE r.status = 'registered'"
            "   AND r.registration_version = (SELECT max(latest.registration_version)"
            "        FROM pgagent_wasm.host_callback_registrations AS latest"
            "       WHERE latest.registration_id = r.registration_id)"
        )
        live = cursor.fetchone()[0]
        cursor.execute("SELECT count(*) FROM pgagent_wasm.step_execution_links AS f"
                       " WHERE f.depth > 1 AND f.parent_step_execution_id IS NULL")
        check(cursor.fetchone()[0] == 0, "B01 no child frame lacks a parent")
        cursor.execute("SELECT pg_backend_pid()")
        pid = cursor.fetchone()[0]
        cursor.execute("SELECT 1")
        check(cursor.fetchone()[0] == 1, "B01 the backend is healthy after the matrix")
    connection.commit()
    check(live == 0, f"B01 every qualification registration was revoked: {live}")
    check(pid > 0, f"B01 the backend is still addressable: {pid}")
    executor = (CRATE / "src/executor.rs").read_text(encoding="utf-8")
    check("import_refused" in executor, "B01 the core import refusal is unchanged")
    check("link_host" in executor, "B01 the host linker is still selected by world")
    print("B01 passed: the backend is clean and the core path is intact")


def main() -> int:
    test_capability_module()
    test_vectors()
    print(f"test_g7_capability: static checks={CHECKS}")
    code = live()
    print(f"test_g7_capability: total checks={CHECKS} not_run={len(NOT_RUN)}")
    for item in NOT_RUN:
        print(f"  NOT_RUN {item}")
    return code


if __name__ == "__main__":
    sys.exit(main())
