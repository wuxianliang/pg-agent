#!/usr/bin/env python3
"""WP2a live gate: durable Harness event bindings (migration 21)."""
from __future__ import annotations

import json
import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import v29.migrations as migrations  # noqa: E402

CASES = 0
DIGEST = "a" * 64
DIGEST2 = "b" * 64


def check(value: bool, detail: str) -> None:
    global CASES
    CASES += 1
    if not value:
        raise AssertionError(detail)


def _canonical(value) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


def _call(cursor, request) -> dict:
    cursor.execute("SELECT v29_cordis.harness_bind_event(%s::bytea)", (_canonical(request),))
    row = cursor.fetchone()
    raw = row[0]
    if isinstance(raw, memoryview):
        raw = raw.tobytes()
    return json.loads(bytes(raw).decode())


def _read(cursor, seq: int) -> dict:
    cursor.execute("SELECT v29_cordis.harness_read_binding(%s)", (seq,))
    row = cursor.fetchone()
    raw = row[0]
    if isinstance(raw, memoryview):
        raw = raw.tobytes()
    return json.loads(bytes(raw).decode())


def _insert_event(cursor, seq: int, attempt, effect, fence: int, digest: str = DIGEST) -> None:
    cursor.execute(
        "INSERT INTO v29_cordis.events (event_id, global_seq, effect_id, entity_type, entity_id, "
        " entity_seq, event_kind, payload, payload_digest) VALUES (%s,%s,NULL,'harness_attempt',%s,1,"
        " 'harness.prepared', %s::jsonb, %s)",
        (str(uuid.uuid4()), seq, str(attempt),
         json.dumps({"harness_attempt_id": str(attempt), "effect_id": str(effect), "fence": fence,
                     "attempt": 1, "v": 1}, sort_keys=True), digest),
    )


def check_live() -> None:
    tests = Path(__file__).resolve().parent
    if str(tests) not in sys.path:
        sys.path.insert(0, str(tests))
    from test_g5_executor_registry import ensure_g5_executor_package  # noqa: E402

    ensure_g5_executor_package()
    registry = migrations._load_step_registry(profile="g5h")
    with migrations.ScratchCluster.create(str(uuid.uuid4()), "g5h-binding") as cluster:
        migrations._stage_g5_executor_extension(cluster.install_dir)
        connection = cluster.connect()
        try:
            _version, version_num = migrations._check_server_version(connection)
            check(version_num >= 180000, "server is PostgreSQL 18")
            migrations._apply_registered_steps(connection, registry)
            connection.commit()
            attempt = uuid.uuid4()
            effect = uuid.uuid4()
            with connection.cursor() as cursor:
                _insert_event(cursor, 101, attempt, effect, 0)
                first = _call(cursor, {"v": 1, "global_seq": 101, "harness_attempt_id": str(attempt),
                                       "effect_id": str(effect), "fence": 0, "binding_digest": DIGEST})
                check(first["disposition"] == "committed", f"first commit {first}")
                check(first["binding_digest"] == DIGEST, "first digest")
                replay = _call(cursor, {"v": 1, "global_seq": 101, "harness_attempt_id": str(attempt),
                                        "effect_id": str(effect), "fence": 0, "binding_digest": DIGEST})
                check(replay["disposition"] == "replay", f"replay {replay}")
                conflict = _call(cursor, {"v": 1, "global_seq": 101, "harness_attempt_id": str(attempt),
                                          "effect_id": str(effect), "fence": 0, "binding_digest": DIGEST2})
                check(conflict["disposition"] == "conflict", f"conflict {conflict}")
                wrong = _call(cursor, {"v": 1, "global_seq": 101, "harness_attempt_id": str(uuid.uuid4()),
                                       "effect_id": str(effect), "fence": 0, "binding_digest": DIGEST})
                check(wrong["disposition"] == "refused" and wrong["reason"] == "identity_mismatch", f"mismatch {wrong}")
                missing = _call(cursor, {"v": 1, "global_seq": 999, "harness_attempt_id": str(attempt),
                                         "effect_id": str(effect), "fence": 0, "binding_digest": DIGEST})
                check(missing["disposition"] == "refused" and missing["reason"] == "event_not_found", f"missing {missing}")
                read = _read(cursor, 101)
                check(read["found"] is True and read["binding_digest"] == DIGEST, f"read {read}")
                check(read["harness_attempt_id"] == str(attempt), "read attempt")
                none = _read(cursor, 999)
                check(none["found"] is False, f"read missing {none}")
                from v29.runtime.harness_binding import HarnessBindingReader
                reader = HarnessBindingReader(lambda seq: json.dumps(_read(cursor, seq)).encode())
                check(reader.inverse_event_binding(101, origin_effect_id=str(effect))["harness_attempt_id"] == str(attempt),
                      "runtime reader consumes the durable binding")
                bad = _call(cursor, {"v": 1, "global_seq": 101})
                check(bad["disposition"] == "refused" and bad["reason"] == "invalid_request", "invalid request")
            connection.commit()
        finally:
            connection.close()
    check(migrations._cleanup_proof_ok(cluster.cleanup_proof), "binding scratch cleanup proof")


def main() -> int:
    catalog = migrations.MIGRATION_CATALOG
    check(21 in catalog and catalog[21].step_name == "0021_cordis_harness_event_bindings", "catalog 21")
    check(21 in migrations.G5H_REQUIRED_VERSIONS, "g5h includes 21")
    check(catalog[21].depends_on == (7, 13, 18), "21 depends on 7,13,18")
    check(max(catalog) + 1 == 35, "unknown probe is max(catalog)+1 == 35")
    check_live()
    print(f"[passed] v29 g5h event binding; cases={CASES}; live=true")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception:
        print(f"[failed] v29 g5h event binding; cases={CASES}", file=sys.stderr)
        raise
