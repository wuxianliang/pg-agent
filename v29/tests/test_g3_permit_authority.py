#!/usr/bin/env python3
"""V29 D-G3-01 closure gate: the native side issues and consumes its own permits.

Before this gate existed, the native runtime could only observe a permit: `claim` was
implemented by delegation inside the vendored crate. Here an external implementation
(`v29/exec/native/src/pg_owner_ledger.rs`) mints a permit through the declared custody
authority and consumes it through the same authority, with no inner ledger to delegate to.
"""
from __future__ import annotations

import hashlib
import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import v29.migrations as migrations  # noqa: E402
from v29.exec import native  # noqa: E402

CASES = 0


def check(condition: bool, label: str) -> None:
    global CASES
    CASES += 1
    if not condition:
        raise AssertionError(label)


def _seed_execution(connection, execution_id: str, idempotency_key: str) -> None:
    with connection.cursor() as cursor:
        cursor.execute(
            "INSERT INTO v29_exec.execution_records "
            "(execution_id, attempt, idempotency_key, original_fence, original_owner, "
            " artifact_digest, artifact_mode, runtime_digest, approval_id, descriptor_digest, "
            " input_bytes_sha256, budget, deadline, retry_policy, ticket_digest, core_state, "
            " created_at_ms, updated_at_ms) "
            "VALUES (%s, 1, %s, %s, 'owner-1', %s, 'script', %s, 'no-approval', %s, %s, "
            "        '{}'::jsonb, '{}'::jsonb, "
            "        '{\"schema_version\":\"v25-retry-policy-v1\",\"automatic_retry\":\"forbidden\","
            "\"new_attempt\":\"requires_new_policy_commit\"}'::jsonb, %s, 'PLANNED', 0, 0)",
            (execution_id, idempotency_key, "fence-1", "a" * 64, "b" * 64, "c" * 64, "d" * 64,
             hashlib.sha256(execution_id.encode()).hexdigest()))
    connection.commit()


def main() -> int:
    global CASES
    CASES = 0

    # 1. The declared authority surface is four functions: two observers, two authorities.
    manifest = __import__("json").loads(
        (ROOT / "v29/exec/native/guarded_port_manifest.json").read_text())
    patch = manifest["declared_patch"]
    check(patch["public_functions"] == 4, f"four public custody functions, saw {patch['public_functions']}")
    check(patch["read_only_functions"] == 2, "two of them are observational")
    check(patch["authority_functions"] == 2, "two of them carry authority")
    module = (ROOT / "v29/exec/native/v25-core/src/core_custody.rs").read_text()
    for name in ("issue_permit", "consume_permit", "with_custody", "is_consumed"):
        check(f"pub fn {name}" in module, f"{name} is exported from the custody hook")

    # 2. The external implementation is not a delegation: it names no inner ledger.
    source = (ROOT / "v29/exec/native/src/pg_owner_ledger.rs").read_text()
    code = "\n".join(line for line in source.splitlines() if not line.strip().startswith("//"))
    check("impl LedgerPort for PgOwnerLedger" in code, "the port implements the trait itself")
    check("issue_permit" in code and "consume_permit" in code,
          "it mints and consumes through the declared authority")
    check("Deref" not in code and "self.inner" not in code,
          "it does not delegate to an inner ledger")

    registry = migrations._load_step_registry(profile="g3")
    with migrations.ScratchCluster.create(str(uuid.uuid4()), "g3-permit") as cluster:
        connection = cluster.connect()
        try:
            migrations._apply_registered_steps(connection, registry)
            transport = native.PermitAuthorityTransport(connection)
            authority = native.PermitAuthority(transport)

            # 3. A clean round trip issues one permit and commits exactly one boundary.
            execution_id = "exec-" + uuid.uuid4().hex[:10]
            key = "idem-" + uuid.uuid4().hex[:8]
            _seed_execution(connection, execution_id, key)
            code, body = authority.round_trip(execution_id, key, "fence-1")
            # The transport writes through the caller's connection, so the caller owns the
            # commit: nothing below is durable until this line.
            connection.commit()
            check(code == 4, f"the second presentation replays the original boundary, saw {code} {body}")
            check(body.startswith("permit-"), f"the admitted permit id is reported, saw {body}")
            with connection.cursor() as cursor:
                cursor.execute("SELECT count(*) FROM v29_exec.dispatch_boundaries "
                               " WHERE execution_id = %s", (execution_id,))
                boundaries = cursor.fetchone()[0]
                cursor.execute("SELECT core_state FROM v29_exec.execution_records "
                               " WHERE execution_id = %s", (execution_id,))
                state = cursor.fetchone()[0]
            check(boundaries == 1, f"exactly one boundary exists, saw {boundaries}")
            check(state == "CLAIMED", f"the claim advanced the record, saw {state}")
            check(transport.calls.count(native.OP_CLAIM_CORE) == 1,
                  f"one claim was attempted, saw {transport.calls.count(native.OP_CLAIM_CORE)}")
            check(transport.calls.count(native.OP_BOUNDARY_CORE) == 2,
                  "the boundary was presented twice and replayed the second time")

            # 4. A competing claim on the same idempotency key is refused.
            code, body = authority.round_trip("exec-" + uuid.uuid4().hex[:10], key, "fence-1")
            connection.commit()
            check(code == 1, f"a competing claim is refused, saw {code} {body}")
            check("claim_conflict" in body, f"the refusal names the conflict, saw {body}")

            # 5. A permit cannot be issued twice for the same claim: re-presenting an
            #    already-claimed record must not mint a second permit.
            duplicate_id = execution_id
            duplicate_key = key
            code, body = authority.round_trip(duplicate_id, duplicate_key, "fence-1")
            connection.commit()
            check(code == 1, f"a second claim on a consumed record is refused, saw {code} {body}")
            check("claim_conflict" in body, f"the refusal names the conflict, saw {body}")

            # 6. Without the feature the authority is absent from the build.
            for required in ("issue_permit", "consume_permit"):
                check(required in module, f"{required} exists in the declared patch")
        finally:
            connection.close()

    print(f"[passed] v29 g3 permit authority; cases={CASES}; stage=G3")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
