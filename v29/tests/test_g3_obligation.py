#!/usr/bin/env python3
"""V29 G3-S5 gate (2/4): the obligation service behaves as the frozen contract says.

Every case drives the real SQL entrypoints through a real login on a real scratch
cluster: envelope rejection, replay, CAS, the closed transition matrix, the
compensation budget, the operator wrapper's authorization and the restore writer.
"""
from __future__ import annotations

import json
import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import v29.migrations as migrations  # noqa: E402

CASES = 0
POLICY = "a" * 64


def check(condition: bool, label: str) -> None:
    global CASES
    CASES += 1
    if not condition:
        raise AssertionError(label)


def _envelope(method: str, payload: dict, key: str | None = None) -> bytes:
    return json.dumps({
        "schema": "v29-exec-seam/v1", "v": 1, "principal": "declared-ignored",
        "request_key": key or f"k-{uuid.uuid4().hex[:12]}",
        "method": method, "payload": payload,
    }, sort_keys=True).encode()


def _call(connection, method: str, payload: dict, key: str | None = None) -> dict:
    with connection.cursor() as cursor:
        cursor.execute(f"SELECT v29_exec.obligation_{method}(%s::bytea)",
                       (_envelope(method, payload, key),))
        raw = bytes(cursor.fetchone()[0]).decode()
    connection.commit()
    return json.loads(raw)


def _operator_call(connection, payload: dict) -> dict:
    body = json.dumps({"schema": "v29-exec-seam/v1", "v": 1, "principal": "x",
                       "request_key": f"op-{uuid.uuid4().hex[:8]}",
                       "method": "operator_reconcile", "payload": payload}, sort_keys=True).encode()
    with connection.cursor() as cursor:
        cursor.execute("SELECT v29_exec.operator_obligation_reconcile(%s::bytea)", (body,))
        raw = bytes(cursor.fetchone()[0]).decode()
    connection.commit()
    return json.loads(raw)


def _restore_call(connection, payload: dict) -> dict:
    body = json.dumps({"schema": "v29-exec-seam/v1", "v": 1, "method": "restore",
                       "payload": payload}, sort_keys=True).encode()
    with connection.cursor() as cursor:
        cursor.execute("SELECT v29_exec.restore_epoch_record_check(%s::bytea)", (body,))
        raw = bytes(cursor.fetchone()[0]).decode()
    connection.commit()
    return json.loads(raw)


def _seed_policy(connection) -> None:
    with connection.cursor() as cursor:
        cursor.execute(
            "INSERT INTO v29_cordis.compensation_policies "
            "(compensation_policy_id, policy_version, template, template_canonical_bytes, "
            " unknown_safe, approval_required, created_by) "
            "VALUES (%s, 'g3', '{}'::jsonb, convert_to('{}', 'UTF8'), true, false, 'seed')",
            (POLICY,))
    connection.commit()


def _create_payload() -> dict:
    return {
        "external_execution_id": "ext-" + uuid.uuid4().hex[:10],
        "origin_execution_id": "origin-" + uuid.uuid4().hex[:10],
        "effect_id": str(uuid.uuid4()), "run_id": str(uuid.uuid4()),
        "episode_id": str(uuid.uuid4()), "fiber_id": str(uuid.uuid4()),
        "compensation_policy_id": POLICY, "compensation_parameters": {},
    }


def main() -> int:
    global CASES
    CASES = 0
    registry = migrations._load_step_registry(profile="g3")
    with migrations.ScratchCluster.create(str(uuid.uuid4()), "g3-obligation") as cluster:
        bootstrap = cluster.connect()
        service = None
        try:
            migrations._apply_registered_steps(bootstrap, registry)
            _seed_policy(bootstrap)
            login = "v29s_" + uuid.uuid4().hex[:12]
            with bootstrap.cursor() as cursor:
                cursor.execute("CREATE ROLE " + login + " LOGIN INHERIT NOSUPERUSER NOCREATEDB "
                               "NOCREATEROLE NOREPLICATION NOBYPASSRLS")
                cursor.execute("GRANT v29_exec_owner TO " + login)
            bootstrap.commit()
            service = cluster.connect(login=login)

            # 1. create commits once and replays on the same key.
            payload = _create_payload()
            key = "create-" + uuid.uuid4().hex[:8]
            created = _call(service, "create", payload, key)
            check(created["disposition"] == "committed",
                  f"create commits, saw {created['disposition']} {created.get('error')}")
            check(created["result"]["state"] == "planned", "a new obligation starts planned")
            obligation = created["result"]["obligation_id"]
            replayed = _call(service, "create", payload, key)
            check(replayed["disposition"] == "replay", f"the same key replays, saw {replayed['disposition']}")
            check(replayed["result"]["obligation_id"] == obligation, "the replay carries the original id")

            conflicting = _call(service, "create", dict(payload, origin_execution_id="other"), key)
            check(conflicting["error"]["code"] == "request_conflict", "a reused key with a new payload conflicts")

            # 2. The happy path walks the matrix exactly.
            for method, expected in (("mark_boundary_committed", "boundary_committed"),
                                     ("mark_executing", "executing"),
                                     ("mark_evidence_ready", "evidence_ready"),
                                     ("mark_settled", "settled")):
                step = _call(service, method, {"obligation_id": obligation})
                check(step["disposition"] == "committed", f"{method} commits")
                check(step["result"]["state"] == expected, f"{method} lands in {expected}")

            # 3. CAS: a stale expected_version is refused and writes nothing.
            stale = _call(service, "resolve", {"obligation_id": obligation, "expected_version": 1})
            check(stale["error"]["code"] == "stale_generation", f"a stale CAS is refused, saw {stale['error']['code']}")
            resolved = _call(service, "resolve", {"obligation_id": obligation, "expected_version": 5})
            check(resolved["disposition"] == "committed", "a current CAS commits")
            check(resolved["result"]["state"] == "resolved", "resolve lands in resolved")

            # 4. An illegal transition is refused with invalid_state.
            illegal = _call(service, "mark_boundary_committed", {"obligation_id": obligation})
            check(illegal["error"]["code"] == "invalid_state", f"resolved -> boundary is illegal, saw {illegal['error']['code']}")

            # 5. get is read-only and reports the current state.
            view = _call(service, "get", {"obligation_id": obligation})
            check(view["result"]["state"] == "resolved", "get reports the committed state")
            check(view["result"]["generation"] == 6, f"get reports generation 6, saw {view['result']['generation']}")

            # 6. Envelope rejection.
            with service.cursor() as cursor:
                cursor.execute("SELECT v29_exec.obligation_get(%s::bytea)", (b'{"schema":"wrong"}',))
                bad = json.loads(bytes(cursor.fetchone()[0]).decode())
            service.commit()
            check(bad["error"]["code"] == "invalid_args", "a malformed envelope is invalid_args")

            # 7. Compensation budget: three attempts then refusal.
            comp_payload = _create_payload()
            comp = _call(service, "create", comp_payload, "comp-" + uuid.uuid4().hex[:6])
            comp_id = comp["result"]["obligation_id"]
            _call(service, "mark_boundary_committed", {"obligation_id": comp_id})
            _call(service, "mark_executing", {"obligation_id": comp_id})
            _call(service, "mark_evidence_ready", {"obligation_id": comp_id})
            _call(service, "mark_settled", {"obligation_id": comp_id})
            first = _call(service, "start_compensation", {"obligation_id": comp_id})
            check(first["disposition"] == "committed", "the first compensation is admitted")
            _call(service, "mark_compensation_not_sent", {"obligation_id": comp_id})
            _call(service, "start_compensation", {"obligation_id": comp_id})
            _call(service, "mark_compensation_not_sent", {"obligation_id": comp_id})
            _call(service, "start_compensation", {"obligation_id": comp_id})
            _call(service, "mark_compensation_not_sent", {"obligation_id": comp_id})
            exhausted = _call(service, "start_compensation", {"obligation_id": comp_id})
            check(exhausted["error"]["code"] == "policy_mismatch",
                  f"a fourth compensation is refused, saw {exhausted['error']['code']}")
            with service.cursor() as cursor:
                cursor.execute("SELECT count(*) FROM v29_exec.compensation_attempts WHERE obligation_id = %s",
                               (comp_id,))
                attempts = cursor.fetchone()[0]
            service.rollback()
            check(attempts == 3, f"exactly three attempts were recorded, saw {attempts}")

            # 8. The operator wrapper refuses a non-operator.
            denied = _operator_call(service, {"obligation_id": obligation, "evidence_ref": "ev"})
            check(denied["error"]["code"] == "permission_denied", "a non-operator cannot reconcile")

            # 9. The restore writer accepts only its six named checks.
            unknown = _restore_call(service, {"check_name": "not_a_check"})
            check(unknown["error"]["code"] == "invalid_args", "an unknown restore check is refused")
            recorded = _restore_call(service, {"check_name": "ledger_readable"})
            check(recorded["disposition"] == "committed", "a known restore check is recorded")

            # 10. The receipt table is the replay surface and holds one row per key.
            with service.cursor() as cursor:
                cursor.execute("SELECT count(*) FROM v29_exec.obligation_receipts WHERE request_key = %s", (key,))
                receipts = cursor.fetchone()[0]
            service.rollback()
            check(receipts == 1, f"one receipt per request key, saw {receipts}")
        finally:
            if service is not None:
                service.close()
            bootstrap.close()

    print(f"[passed] v29 g3 obligation; cases={CASES}; stage=G3-S5")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
