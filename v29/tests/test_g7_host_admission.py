#!/usr/bin/env python3
"""G7-2 step-27 host admission and approval gate (live, disposable PG)."""
from __future__ import annotations

import base64
import json
import os
import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "v29/wasm/pgagent_wasm/resolver"))
sys.path.insert(0, str(ROOT / "v29/tests"))

import v29.migrations as migrations  # noqa: E402
from v29.wasm.pgagent_wasm.admission import (  # noqa: E402
    HOST_CONTRACT_ID,
    HOST_PROFILE_ID,
    PARSER,
    host_admission_context_digest,
    host_admission_id,
    host_expected_wit_source_digest,
    inspect_host,
)
from v29.wasm.pgagent_wasm.approval import dumps, require_envelope  # noqa: E402
import test_g5_executor_trust_chain as g5  # noqa: E402

CRATE = ROOT / "v29/wasm/pgagent_wasm"
HOST_CONTRACT = CRATE / "contracts/pgagent-fiber-host-1.1.0-fiber/contract.json"
HOST_COMPONENT = ROOT / "v29/.scratch/g71-c17-host/build/declared.wasm"
CORE_COMPONENT = ROOT / "v29/.scratch/g6-2-rust/build/declared.wasm"
HOST_SURFACE = json.loads(HOST_CONTRACT.read_text())["expected_surface_digest"]
HOST_RESOLVER = "223f43658652b372a9e584701659704eb6bbd2aaa3da29ae6a5c33154c05aecb"
HOST_ABI = HOST_CONTRACT_ID
BUILDER = "builder.v1"
POLICY = "ab" * 32


def call(connection, sql: str, payload: bytes) -> dict:
    with connection.cursor() as cursor:
        cursor.execute(sql, (payload,))
        raw = cursor.fetchone()[0]
    connection.commit()
    if isinstance(raw, memoryview):
        raw = raw.tobytes()
    return json.loads(bytes(raw).decode())


def host_admission_envelope(component: bytes) -> bytes:
    return dumps({
        "artifact_b64": base64.b64encode(component).decode(),
        "artifact_digest": g5.sha256(component),
        "expected_contract_id": HOST_CONTRACT_ID,
        "parser_coordinate": PARSER,
        "profile_id": HOST_PROFILE_ID,
        "resolver_coordinate": PARSER,
        "resolver_digest": HOST_RESOLVER,
        "schema_id": "v29-wasm-admission-declaration-v1",
        "schema_version": 1,
        "surface_digest": HOST_SURFACE,
        "surface_model_version": 1,
        "v": 1,
    })


def main() -> int:
    if not HOST_COMPONENT.is_file():
        print(f"not_run host component missing: {HOST_COMPONENT}")
        return 2
    sql = (CRATE / "sql/schema_v6_host_admission.sql").read_text()
    assert "v29-wasm-host-admission-profile-v1" in sql
    assert "pgagent:fiber-host@1.1.0#fiber" in sql
    assert "host_section_digest" in sql and "host_admission_context_digest" in sql
    scratch = ROOT / "v29/.scratch/g7-host-admission"
    scratch.mkdir(parents=True, exist_ok=True)
    migrations.SCRATCH_ROOT = scratch
    cas = scratch / "cas"
    cas.mkdir(mode=0o700, parents=True, exist_ok=True)
    cluster = migrations.ScratchCluster.create(str(uuid.uuid4()), "g7-host-admission")
    try:
        migrations._stage_g5_executor_extension(cluster.install_dir)
        bootstrap = cluster.connect()
        with bootstrap.cursor() as cursor:
            cursor.execute("ALTER DATABASE " + cluster.database + " SET pgagent_wasm.cas_root = %s", (str(cas),))
        bootstrap.commit()
        bootstrap.close()
        bootstrap = cluster.connect()
        g5.arm(bootstrap, str(cas))
        migrations._apply_registered_steps(bootstrap, migrations._load_step_registry(profile="g7"))

        logins = {}
        with bootstrap.cursor() as cursor:
            for login, group in (("loader", "v29_loader_admin"), ("migration", "v29_migration_admin")):
                name = "v29t_" + uuid.uuid4().hex[:12]
                cursor.execute("CREATE ROLE " + name + " LOGIN INHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS")
                cursor.execute("GRANT " + group + " TO " + name)
                logins[login] = name
        bootstrap.commit()
        loader = cluster.connect(login=logins["loader"])
        migration = cluster.connect(login=logins["migration"])
        try:
            contract = json.loads(HOST_CONTRACT.read_text())
            registered = call(
                migration,
                "SELECT pgagent_wasm.expected_contract_register(%s)",
                dumps({
                    "v": 1,
                    "contract_id": HOST_CONTRACT_ID,
                    "package": "pgagent:fiber-host",
                    "version": "1.1.0",
                    "world": "fiber",
                    "expected_wit_source_digest": contract["expected_wit_source_digest"],
                    "expected_surface_digest": HOST_SURFACE,
                    "contract_document_digest": g5.sha256(HOST_CONTRACT.read_bytes()),
                    "parser_coordinate": PARSER,
                    "surface_model_version": 1,
                }),
            )
            assert registered["disposition"] == "committed", registered

            component = HOST_COMPONENT.read_bytes()
            info = inspect_host(component)
            admitted = call(loader, "SELECT pgagent_wasm.artifact_admit(%s)", host_admission_envelope(component))
            context = host_admission_context_digest()
            expected_admission = str(host_admission_id(context, info["artifact_digest"], HOST_CONTRACT_ID))
            assert admitted["disposition"] == "committed", admitted
            assert admitted["admission_id"] == expected_admission, admitted
            g5.cas_put(cas, info["artifact_digest"], component)

            logical = str(uuid.uuid5(uuid.NAMESPACE_URL, "v29-g7-host-admission-logical"))
            with bootstrap.cursor() as cursor:
                cursor.execute(
                    """
                    INSERT INTO pgagent_wasm.artifact (
                      logical_artifact_id, admission_id, artifact_digest, descriptor_bytes,
                      descriptor_digest, abi_coordinate, world, language,
                      build_policy_digest, build_policy_version, cas_digest
                    ) VALUES (%s::uuid, %s::uuid, %s, %s, %s, %s, 'fiber', 'c17', %s, 'v1', %s)
                    """,
                    (logical, expected_admission, info["artifact_digest"], b"host-descriptor",
                     g5.sha256(b"host-descriptor"), HOST_ABI, POLICY, info["artifact_digest"]),
                )
            bootstrap.commit()
            approved = call(
                loader,
                "SELECT v29_cordis.wasm_artifact_approve_for_execution(%s)",
                dumps({
                    "admission_id": expected_admission,
                    "approved_builder_identity": BUILDER,
                    "artifact_b64": base64.b64encode(component).decode(),
                    "build_policy_digest": POLICY,
                    "build_policy_version": "v1",
                    "logical_artifact_id": logical,
                    "surface_digest": HOST_SURFACE,
                    "v": 1,
                }),
            )
            assert approved["disposition"] == "committed", approved
            approval = approved["approval_id"]

            runtime = json.loads((CRATE / "runtime_manifest.json").read_text())
            cwasm = b"host-cwasm"
            cwasm_digest = g5.sha256(cwasm)
            g5.cas_put(cas, cwasm_digest, cwasm)
            build = str(uuid.uuid5(uuid.NAMESPACE_URL, "v29-g7-host-admission-build"))
            attestation = str(uuid.uuid5(uuid.NAMESPACE_URL, "v29-g7-host-admission-attestation"))
            with bootstrap.cursor() as cursor:
                cursor.execute(
                    """
                    INSERT INTO pgagent_wasm.artifact_build (
                      build_id, logical_artifact_id, engine_fingerprint,
                      compiler_options_digest, cwasm_digest, build_status, cas_digest
                    ) VALUES (%s::uuid, %s::uuid, %s, %s, %s, 'sealed', %s)
                    """,
                    (build, logical, runtime["engine_fingerprint"], runtime["compiler_options_digest"], cwasm_digest, cwasm_digest),
                )
                cursor.execute(
                    """
                    INSERT INTO pgagent_wasm.artifact_build_attestation (
                      attestation_id, build_id, logical_artifact_id, cwasm_digest,
                      approval_id, builder_identity, evidence_digest
                    ) VALUES (%s::uuid, %s::uuid, %s::uuid, %s, %s::uuid, %s, %s)
                    """,
                    (attestation, build, logical, cwasm_digest, approval, BUILDER, g5.sha256(b"host-evidence")),
                )
            bootstrap.commit()

            verified = call(
                loader,
                "SELECT pgagent_wasm.artifact_admission_verify(%s)",
                dumps({"admission_id": expected_admission, "artifact_b64": base64.b64encode(component).decode(),
                       "surface_digest": HOST_SURFACE, "v": 1}),
            )
            assert verified["verdict"] == "verified", verified
            required = call(
                bootstrap,
                "SELECT v29_cordis.wasm_artifact_approval_require(%s)",
                require_envelope(
                    expected_admission,
                    artifact_digest=info["artifact_digest"],
                    surface_digest=HOST_SURFACE,
                    admission_context_digest=context,
                    expected_contract_id=HOST_CONTRACT_ID,
                    expected_wit_source_digest=contract["expected_wit_source_digest"],
                    abi_coordinate=info["abi_coordinate"],
                    section_digests=info["section_digests"],
                ),
            )
            assert required["verdict"] == "approved" and required["approval_id"] == approval, required

            # A host component cannot be admitted through the core profile.
            core_envelope = json.loads(host_admission_envelope(component))
            core_envelope["profile_id"] = "v29-wasm-admission-profile-v1"
            core_envelope["expected_contract_id"] = "pgagent:fiber-core@1.0.0#fiber"
            refused = call(loader, "SELECT pgagent_wasm.artifact_admit(%s)", dumps(core_envelope))
            assert refused["reason_code"] in {"unsupported_profile", "imports_mismatch", "expected_contract_mismatch", "capabilities_mismatch"}, refused
            assert refused.get("rejection_id"), refused

            # Cross combinations must be closed responses, not CHECK violations.
            core_component = CORE_COMPONENT.read_bytes()
            cross = host_admission_envelope(core_component)
            cross_result = call(loader, "SELECT pgagent_wasm.artifact_admit(%s)", cross)
            assert cross_result["reason_code"] == "unsupported_profile", cross_result
            assert cross_result.get("rejection_id"), cross_result

            wrong_core = json.loads(host_admission_envelope(component))
            wrong_core["profile_id"] = "v29-wasm-admission-profile-v1"
            wrong_core_result = call(loader, "SELECT pgagent_wasm.artifact_admit(%s)", dumps(wrong_core))
            assert wrong_core_result["reason_code"] == "unsupported_profile", wrong_core_result

            unknown_contract = json.loads(host_admission_envelope(component))
            unknown_contract["expected_contract_id"] = "pgagent:unknown@9.9.9#fiber"
            unknown_result = call(loader, "SELECT pgagent_wasm.artifact_admit(%s)", dumps(unknown_contract))
            assert unknown_result["disposition"] == "refused", unknown_result
            assert unknown_result["reason_code"] == "expected_contract_mismatch", unknown_result

            print(f"[passed] v29 g7 host admission; admission={expected_admission}; approval={approval}; cleanup=pass")
            return 0
        finally:
            loader.close()
            migration.close()
            bootstrap.close()
    finally:
        cluster.destroy()


if __name__ == "__main__":
    raise SystemExit(main())
