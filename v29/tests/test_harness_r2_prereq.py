#!/usr/bin/env python3
"""R2-01 live gate: migration 22 stream initialization + identity reader."""
from __future__ import annotations

import json
import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "v29" / "tests"))

import v29.migrations as migrations  # noqa: E402

CASES = 0


def check(value: bool, label: str) -> None:
    global CASES
    CASES += 1
    if not value:
        raise AssertionError(label)


def _canonical(value) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


def _call(connection, sql: str, request: dict) -> dict:
    raw = request
    with connection.cursor() as cursor:
        cursor.execute(sql, (raw,))
        row = cursor.fetchone()
    value = row[0]
    if isinstance(value, memoryview):
        value = value.tobytes()
    return json.loads(bytes(value).decode())


def _stream_ensure(connection, run_id) -> dict:
    return _call(connection, "SELECT v29_cordis.run_stream_ensure(%s::bytea)", _canonical({"v": 1, "run_id": str(run_id)}))


def _identity(connection, pin_id) -> dict:
    return _call(connection, "SELECT v29_cordis.harness_identity_get(%s::bytea)", _canonical({"v": 1, "pin_id": str(pin_id)}))


def check_live() -> None:
    from test_episode_snapshot import _create_episode, _create_fiber, _create_scope_install  # noqa: E402
    from test_g5_executor_registry import ensure_g5_executor_package  # noqa: E402
    import v29.tests.cordis_b5_fixture as fx  # noqa: E402

    ensure_g5_executor_package()
    registry = migrations._load_step_registry(profile="g5h")
    with migrations.ScratchCluster.create(str(uuid.uuid4()), "g5h-r2-prereq") as cluster:
        migrations._stage_g5_executor_extension(cluster.install_dir)
        boot = cluster.connect()
        try:
            _v, version_num = migrations._check_server_version(boot)
            check(version_num >= 180000, "PostgreSQL 18")
            migrations._apply_registered_steps(boot, registry)
            boot.commit()
            with boot.cursor() as cursor:
                scope, install = _create_scope_install(cursor)
                fiber = _create_fiber(cursor, scope, install)
                episode = _create_episode(cursor, fiber)
                run_id = uuid.uuid4()
                principal = "r2-principal"
                request_key = "r2-request-" + uuid.uuid4().hex[:8]
                digest = "a" * 64
                cursor.execute(
                    "INSERT INTO v29_cordis.requests (principal, request_key, verb, request_canonical_bytes, request_digest) "
                    "VALUES (%s,%s,'run_start',%s,%s)",
                    (principal, request_key, b"{}", digest),
                )
                cursor.execute(
                    "INSERT INTO v29_cordis.runs (run_id, owner_fiber_id, owner_episode_id, scope_id, status, remaining_steps) "
                    "VALUES (%s,%s,%s,%s,'running',8)",
                    (str(run_id), str(fiber), str(episode), str(scope)),
                )
                session_id = uuid.uuid4()
                cursor.execute(
                    "INSERT INTO v29_cordis.session_bindings (session_id, principal, client_session_key, current_run_id, current_run_request_key) "
                    "VALUES (%s,%s,%s,%s,%s)",
                    (str(session_id), principal, "client-" + uuid.uuid4().hex[:8], str(run_id), request_key),
                )
            boot.commit()
            runtime = fx.open_login(cluster, "v29_runtime").connection
            first = _stream_ensure(runtime, run_id)
            check(first["disposition"] == "created" and first["closed"] is False, f"created {first}")
            replay = _stream_ensure(runtime, run_id)
            check(replay["disposition"] == "replay", f"replay {replay}")
            missing = _stream_ensure(runtime, uuid.uuid4())
            check(missing["disposition"] == "refused" and missing["reason"] == "binding_not_found", f"missing {missing}")

            with boot.cursor() as cursor:
                cursor.execute("UPDATE v29_cordis.session_bindings SET binding_generation = binding_generation + 1 WHERE session_id=%s", (str(session_id),))
            boot.commit()
            conflict = _stream_ensure(runtime, run_id)
            check(conflict["disposition"] == "refused" and conflict["reason"] == "identity_conflict", f"conflict {conflict}")

            unknown_pin = _identity(runtime, uuid.uuid4())
            check(unknown_pin["found"] is False and unknown_pin["reason"] == "pin_not_found", f"identity missing {unknown_pin}")
            bad = _identity(runtime, "not-a-uuid")
            check(bad["found"] is False and bad["reason"] == "invalid_request", f"identity invalid {bad}")
            runtime.close()
        finally:
            boot.close()
    check(migrations._cleanup_proof_ok(cluster.cleanup_proof), "R2 prereq scratch cleanup proof")


def main() -> int:
    catalog = migrations.MIGRATION_CATALOG
    check(22 in catalog and catalog[22].step_name == "0022_cordis_runtime_prerequisites", "catalog 22")
    check(22 in migrations.G5H_REQUIRED_VERSIONS, "g5h includes 22")
    check(catalog[22].depends_on == (7, 13, 16, 19, 21), "22 depends on 7,13,16,19,21")
    check(max(catalog) + 1 == 35, "unknown probe is max(catalog)+1 == 35")
    check_live()
    print(f"[passed] v29 g5h r2 prerequisites; cases={CASES}; live=true")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception:
        print(f"[failed] v29 g5h r2 prerequisites; cases={CASES}", file=sys.stderr)
        raise
