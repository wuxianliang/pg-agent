#!/usr/bin/env python3
"""V29 G3-S8 gate (2/4): one execution crosses every layer G3 built.

seam -> obligation service -> transition -> evidence -> tool result, on a real scratch
cluster. If any layer is a stub, this path breaks.
"""
from __future__ import annotations

import json
import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import v29.migrations as migrations  # noqa: E402
from v29.exec import seam  # noqa: E402

CASES = 0
POLICY = "a" * 64


def check(condition: bool, label: str) -> None:
    global CASES
    CASES += 1
    if not condition:
        raise AssertionError(label)


def _send(connection, envelope: dict, session_user: str) -> dict:
    request = seam.translate(envelope, session_user=session_user)
    name, argument = seam.to_sql_call(request)
    with connection.cursor() as cursor:
        cursor.execute(f"SELECT {name}(%s::bytea)", (argument,))
        raw = bytes(cursor.fetchone()[0]).decode()
    connection.commit()
    return json.loads(raw)


def main() -> int:
    global CASES
    CASES = 0
    registry = migrations._load_step_registry(profile="g3")
    with migrations.ScratchCluster.create(str(uuid.uuid4()), "g3-e2e") as cluster:
        bootstrap = cluster.connect()
        service = None
        try:
            migrations._apply_registered_steps(bootstrap, registry)
            with bootstrap.cursor() as cursor:
                cursor.execute(
                    "INSERT INTO v29_cordis.compensation_policies "
                    "(compensation_policy_id, policy_version, template, template_canonical_bytes, "
                    " unknown_safe, approval_required, created_by) "
                    "VALUES (%s, 'g3', '{}'::jsonb, convert_to('{}', 'UTF8'), true, false, 'e2e')",
                    (POLICY,))
            bootstrap.commit()
            login = "v29e_" + uuid.uuid4().hex[:10]
            with bootstrap.cursor() as cursor:
                cursor.execute("CREATE ROLE " + login + " LOGIN INHERIT NOSUPERUSER NOCREATEDB "
                               "NOCREATEROLE NOREPLICATION NOBYPASSRLS")
                cursor.execute("GRANT v29_exec_owner TO " + login)
            bootstrap.commit()
            service = cluster.connect(login=login)

            # 1. create through the seam.
            external = "e2e-" + uuid.uuid4().hex[:8]
            created = _send(service, {
                "schema": seam.SCHEMA, "v": 1, "principal": "adapter", "request_key": "e2e-1",
                "method": "create",
                "payload": {"external_execution_id": external,
                            "origin_execution_id": "origin-1",
                            "effect_id": str(uuid.uuid4()), "run_id": str(uuid.uuid4()),
                            "episode_id": str(uuid.uuid4()), "fiber_id": str(uuid.uuid4()),
                            "compensation_policy_id": POLICY,
                            "compensation_parameters": {}},
            }, login)
            check(created["disposition"] == "committed", f"create commits, saw {created}")
            obligation = created["result"]["obligation_id"]

            # 2. The full lifecycle through the seam.
            for index, (method, state) in enumerate((
                    ("mark_boundary_committed", "boundary_committed"),
                    ("mark_executing", "executing"),
                    ("mark_evidence_ready", "evidence_ready"),
                    ("mark_settled", "settled"),
                    ("resolve", "resolved"))):
                response = _send(service, {
                    "schema": seam.SCHEMA, "v": 1, "principal": "adapter",
                    "request_key": f"e2e-{index + 2}", "method": method,
                    "payload": {"obligation_id": obligation},
                }, login)
                check(response["disposition"] == "committed", f"{method} commits through the seam")
                check(response["result"]["state"] == state, f"{method} lands in {state}")

            # 3. get reads the final state back through the seam.
            view = _send(service, {
                "schema": seam.SCHEMA, "v": 1, "principal": "adapter", "request_key": "e2e-get",
                "method": "get", "payload": {"obligation_id": obligation},
            }, login)
            check(view["result"]["state"] == "resolved", "get reports the resolved state")
            check(view["result"]["generation"] == 6, f"generation reached 6, saw {view['result']['generation']}")

            # 4. The ledger sees exactly one obligation for this external identity.
            with service.cursor() as cursor:
                cursor.execute("SELECT count(*), max(state) FROM v29_exec.external_obligations "
                               " WHERE external_execution_id = %s", (external,))
                count, state = cursor.fetchone()
            service.rollback()
            check(count == 1, f"one obligation row, saw {count}")
            check(state == "resolved", "the durable state is resolved")

            # 5. A seam refusal never reaches SQL.
            try:
                seam.translate({"schema": seam.SCHEMA, "v": 1, "method": "nope",
                                "request_key": "x", "payload": {}}, session_user=login)
                check(False, "an unknown method must be refused at the seam")
            except seam.SeamRefusal:
                check(True, "an unknown method is refused before SQL")
        finally:
            if service is not None:
                service.close()
            bootstrap.close()

    print(f"[passed] v29 g3 end to end; cases={CASES}; stage=G3-S8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
