#!/usr/bin/env python3
"""V29 G5 x G3/G4 live association gate.

The gate uses the existing G5 executor harness to execute a real guest through
`pgagent_wasm.execute_step` and `_execute_step_native`. It seeds only synthetic
G3/G4 association rows (`v29_cordis.effects`, `v29_cordis.runs`,
`v29_exec.execution_records`) as a test fixture. Those rows are inserted with
`session_replication_role = replica` because this gate tests the G5 read-only
association checks, not G3/G4 writers or lifecycle transitions.

It verifies:
- success for each optional association: effect_id, run_id, external_execution_id;
- wrong actor and missing-row refusal paths;
- pre-guest refusal: entered=0 and no receipt;
- G3 permit / G4 run identity do not become a second G5 authority:
  the execution envelope rejects attempt/fence/generation/principal/permit/
  idle_guard/session_id, step_receipts has no such columns, and execution does
  not write G3/G4 authority rows or v29_cordis.requests.
"""
from __future__ import annotations

import json
import os
import sys
import traceback
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import v29.migrations as migrations  # noqa: E402
import test_g5_executor_budget as budget  # noqa: E402
import test_g5_executor_firewall as firewall  # noqa: E402

SCRATCH = ROOT / "v29/.scratch/g5-executor-g3-g4-integration"
AUTHORITY_TABLES = (
    "v29_cordis.requests",
    "v29_cordis.effects",
    "v29_cordis.runs",
    "v29_exec.execution_records",
)
FORBIDDEN_RECEIPT_COLUMNS = (
    "run_id",
    "effect_id",
    "external_execution_id",
    "session_id",
    "attempt",
    "fence",
    "generation",
    "request_key",
    "execution_id",
    "principal",
    "approved_by",
)
FORBIDDEN_ENVELOPE_FIELDS = (
    "attempt",
    "fence",
    "generation",
    "request_key",
    "principal",
    "permit",
    "idle_guard",
    "session_id",
)


def use_scratch() -> None:
    """Give this gate its own scratch root; never reuse WP5/WP6 evidence."""
    os.environ["G5_WP5_SCRATCH"] = str(SCRATCH / "manual")
    os.environ["G5_WP5_TARGET"] = str(SCRATCH / "target")
    firewall.use_wp5_scratch()


def scalar(connection, sql: str, params=()):
    with connection.cursor() as cursor:
        cursor.execute(sql, params)
        row = cursor.fetchone()
    connection.commit()
    return row[0] if row else None


def table_count(connection, table: str) -> int:
    return int(scalar(connection, f"SELECT count(*) FROM {table}"))


def envelope(gate: firewall.Gate, extra: dict[str, bytes]) -> bytes:
    return budget.envelope(
        gate.admission,
        gate.logical,
        gate.echo_build,
        b"assoc",
        extra=extra,
    )


def text_fields(**fields: str) -> dict[str, bytes]:
    return {key: budget.cbor_text(value) for key, value in fields.items()}


def call_native(gate: firewall.Gate, extra: dict[str, bytes]) -> dict:
    return budget.call_function(
        gate.bootstrap,
        "SELECT pgagent_wasm._execute_step_native(%s)",
        envelope(gate, extra),
    )


def call_public(gate: firewall.Gate, extra: dict[str, bytes]) -> dict:
    return budget.call_function(
        gate.executor,
        "SELECT pgagent_wasm.execute_step(%s)",
        envelope(gate, extra),
    )


def assert_refused(gate: firewall.Gate, document: dict, reason: str, entered: int | None = 0) -> None:
    gate.check(document.get("disposition") == "refused", f"expected refused: {document}")
    gate.check(document.get("reason_code") == reason, f"expected {reason}: {document}")
    if entered is not None:
        gate.check(document.get("entered") == entered, f"expected entered {entered}: {document}")
    gate.check("output_b64" not in document, f"refusal returned output: {document}")


def assert_ok(gate: firewall.Gate, document: dict) -> None:
    gate.check(document.get("disposition") == "ok", f"expected ok: {document}")
    gate.check(budget.output_of(document) == b"assoc", f"unexpected output: {document}")
    gate.check(isinstance(document.get("step_execution_id"), str), f"missing step id: {document}")
    gate.check(gate.receipt(document["step_execution_id"])["outcome"] == "ok", "receipt outcome is not ok")


def seed_fixtures(gate: firewall.Gate) -> dict[str, str]:
    """Insert synthetic G3/G4 association rows for the executor login.

    These are test-only rows. FKs and immutable-row triggers are bypassed with
    `session_replication_role = replica`; CHECK constraints remain enforced.
    """
    namespace = uuid.NAMESPACE_URL
    executor = gate.executor_login

    def uid(kind: str, name: str) -> str:
        return str(uuid.uuid5(namespace, f"v29-g5-g3-g4-{kind}-{name}"))

    def insert_run(cursor, name: str) -> str:
        run_id = uid("run", name)
        cursor.execute(
            """
            INSERT INTO v29_cordis.runs (
              run_id, owner_fiber_id, owner_episode_id, scope_id,
              status, remaining_steps
            ) VALUES (%s::uuid, %s::uuid, %s::uuid, %s::uuid, 'running', 1)
            """,
            (
                run_id,
                uid("fiber", name),
                uid("episode", name),
                uid("scope", name),
            ),
        )
        return run_id

    def insert_effect(cursor, name: str, actor: str, run_id: str | None = None) -> str:
        effect_id = uid("effect", name)
        cursor.execute(
            """
            INSERT INTO v29_cordis.effects (
              effect_id, run_id, kind, status, input, input_digest,
              request_actor, attempt, fence
            ) VALUES (
              %s::uuid, %s::uuid, 'tool_call', 'ready', '{}'::jsonb, %s,
              %s, 0, 0
            )
            """,
            (
                effect_id,
                run_id,
                "0" * 64,
                actor,
            ),
        )
        return effect_id

    def insert_execution_record(cursor, name: str, actor: str) -> str:
        execution_id = f"g5-g3-g4-{name}-{uuid.uuid4().hex[:12]}"
        ticket_digest = budget.sha256(("g5-g3-g4-ticket-" + name).encode())
        cursor.execute(
            """
            INSERT INTO v29_exec.execution_records (
              execution_id, attempt, idempotency_key, original_fence,
              original_owner, artifact_digest, artifact_mode, runtime_digest,
              approval_id, descriptor_digest, input_bytes_sha256, budget,
              deadline, retry_policy, ticket_digest, core_state,
              created_at_ms, updated_at_ms
            ) VALUES (
              %s, 1, %s, %s, %s, %s, 'script', %s, %s, %s, %s,
              '{}'::jsonb, '{}'::jsonb, %s::jsonb, %s, 'PLANNED', 0, 0
            )
            """,
            (
                execution_id,
                "idem-" + name,
                "fence-" + name,
                actor,
                "a" * 64,
                "b" * 64,
                "approval-" + name,
                "c" * 64,
                "d" * 64,
                json.dumps(
                    {
                        "schema_version": "v25-retry-policy-v1",
                        "automatic_retry": "forbidden",
                        "new_attempt": "requires_new_policy_commit",
                    }
                ),
                ticket_digest,
            ),
        )
        return execution_id

    fixtures: dict[str, str] = {}
    with gate.bootstrap.cursor() as cursor:
        cursor.execute("SET session_replication_role = replica")
        try:
            fixtures["effect_ok"] = insert_effect(cursor, "ok-effect", executor)
            fixtures["run_ok"] = insert_run(cursor, "ok-run")
            fixtures["run_effect_ok"] = insert_effect(cursor, "ok-run-effect", executor, fixtures["run_ok"])
            fixtures["execution_ok"] = insert_execution_record(cursor, "ok-exec", executor)

            fixtures["effect_wrong"] = insert_effect(cursor, "wrong-effect", "g5_other_actor")
            fixtures["run_wrong"] = insert_run(cursor, "wrong-run")
            fixtures["run_effect_wrong"] = insert_effect(
                cursor, "wrong-run-effect", "g5_other_actor", fixtures["run_wrong"]
            )
            fixtures["execution_wrong"] = insert_execution_record(cursor, "wrong-exec", "g5_other_actor")

            fixtures["run_no_effect"] = insert_run(cursor, "no-effect-run")
            fixtures["effect_missing"] = uid("missing-effect", "missing")
            fixtures["run_missing"] = uid("missing-run", "missing")
            fixtures["execution_missing"] = "g5-g3-g4-missing-" + uuid.uuid4().hex[:12]
        finally:
            cursor.execute("SET session_replication_role = DEFAULT")
    gate.bootstrap.commit()
    return fixtures


def section_success(gate: firewall.Gate, fixtures: dict[str, str]) -> None:
    before = gate.receipt_count()
    cases = (
        ("effect_id", {"effect_id": budget.cbor_text(fixtures["effect_ok"])}),
        ("run_id", {"run_id": budget.cbor_text(fixtures["run_ok"])}),
        (
            "external_execution_id",
            {"external_execution_id": budget.cbor_text(fixtures["execution_ok"])},
        ),
        (
            "combined",
            {
                "effect_id": budget.cbor_text(fixtures["run_effect_ok"]),
                "run_id": budget.cbor_text(fixtures["run_ok"]),
                "external_execution_id": budget.cbor_text(fixtures["execution_ok"]),
            },
        ),
    )
    for label, extra in cases:
        document = call_public(gate, extra)
        assert_ok(gate, document)
        before += 1
        gate.check(gate.receipt_count() == before, f"receipt count after success {label}")
        gate.check(int(scalar(gate.bootstrap, "SELECT 1")) == 1, f"backend health after {label}")


def section_wrong_actor(gate: firewall.Gate, fixtures: dict[str, str]) -> None:
    cases = (
        ("effect_id", {"effect_id": budget.cbor_text(fixtures["effect_wrong"])}),
        ("run_id", {"run_id": budget.cbor_text(fixtures["run_wrong"])}),
        (
            "external_execution_id",
            {"external_execution_id": budget.cbor_text(fixtures["execution_wrong"])},
        ),
    )
    for label, extra in cases:
        before = gate.receipt_count()
        native_document = call_native(gate, extra)
        assert_refused(gate, native_document, "association_unverified")
        gate.check(gate.receipt_count() == before, f"native receipt on wrong actor {label}")
        public_document = call_public(gate, extra)
        assert_refused(gate, public_document, "executor_unwired", entered=None)
        gate.check(gate.receipt_count() == before, f"public receipt on wrong actor {label}")
        gate.check(int(scalar(gate.bootstrap, "SELECT 1")) == 1, f"backend health after wrong actor {label}")


def section_missing(gate: firewall.Gate, fixtures: dict[str, str]) -> None:
    cases = (
        ("effect_id", {"effect_id": budget.cbor_text(fixtures["effect_missing"])}),
        ("run_id", {"run_id": budget.cbor_text(fixtures["run_missing"])}),
        ("run_id_no_effect", {"run_id": budget.cbor_text(fixtures["run_no_effect"])}),
        (
            "external_execution_id",
            {"external_execution_id": budget.cbor_text(fixtures["execution_missing"])},
        ),
    )
    for label, extra in cases:
        before = gate.receipt_count()
        native_document = call_native(gate, extra)
        assert_refused(gate, native_document, "association_unverified")
        gate.check(gate.receipt_count() == before, f"native receipt on missing {label}")
        public_document = call_public(gate, extra)
        assert_refused(gate, public_document, "executor_unwired", entered=None)
        gate.check(gate.receipt_count() == before, f"public receipt on missing {label}")
        gate.check(int(scalar(gate.bootstrap, "SELECT 1")) == 1, f"backend health after missing {label}")


def section_authority_boundary(gate: firewall.Gate) -> None:
    with gate.bootstrap.cursor() as cursor:
        cursor.execute(
            """
            SELECT column_name
              FROM information_schema.columns
             WHERE table_schema = 'pgagent_wasm'
               AND table_name = 'step_receipts'
            """
        )
        columns = {row[0] for row in cursor.fetchall()}
    gate.bootstrap.commit()
    for column in FORBIDDEN_RECEIPT_COLUMNS:
        gate.check(column not in columns, f"step_receipts stores {column}")

    for table in (
        "v29_cordis.effects",
        "v29_cordis.runs",
        "v29_exec.execution_records",
    ):
        gate.check(
            bool(
                scalar(
                    gate.bootstrap,
                    "SELECT has_table_privilege('v29_wasm_extension_owner', %s, 'SELECT')",
                    (table,),
                )
            ),
            f"extension owner lacks SELECT on {table}",
        )
        for privilege in ("INSERT", "UPDATE", "DELETE", "TRUNCATE"):
            gate.check(
                not bool(
                    scalar(
                        gate.bootstrap,
                        "SELECT has_table_privilege('v29_wasm_extension_owner', %s, %s)",
                        (table, privilege),
                    )
                ),
                f"extension owner has {privilege} on {table}",
            )

    step_sql = (budget.CRATE / "sql" / "schema_v2_executor.sql").read_text(encoding="utf-8")
    gate.check("v29_cordis.requests" not in step_sql, "step 15 writes v29_cordis.requests")
    gate.check("idle_guard" not in step_sql.lower(), "step 15 names idle_guard")
    gate.check("permit" not in step_sql.lower(), "step 15 names permit")
    for path in (budget.CRATE / "src").glob("*.rs"):
        source = path.read_text(encoding="utf-8")
        gate.check("idle_guard" not in source.lower(), f"{path.name} names idle_guard")
        gate.check("permit" not in source.lower(), f"{path.name} names permit")

    for field in FORBIDDEN_ENVELOPE_FIELDS:
        before = gate.receipt_count()
        document = call_native(gate, text_fields(**{field: "1"}))
        assert_refused(gate, document, "malformed_envelope")
        gate.check(gate.receipt_count() == before, f"receipt on forbidden envelope field {field}")

    public_document = call_public(gate, text_fields(attempt="1"))
    assert_refused(gate, public_document, "executor_unwired", entered=None)
    gate.check(int(scalar(gate.bootstrap, "SELECT 1")) == 1, "backend health after forbidden field")

    bad_effect = call_native(gate, text_fields(effect_id="not-a-uuid"))
    assert_refused(gate, bad_effect, "malformed_envelope")
    bad_external = call_native(gate, text_fields(external_execution_id="../escape"))
    assert_refused(gate, bad_external, "malformed_envelope")


def main() -> int:
    use_scratch()
    gate: firewall.Gate | None = None
    try:
        gate = firewall.build_gate()
        fixtures = seed_fixtures(gate)
        before = {table: table_count(gate.bootstrap, table) for table in AUTHORITY_TABLES}
        section_success(gate, fixtures)
        section_wrong_actor(gate, fixtures)
        section_missing(gate, fixtures)
        section_authority_boundary(gate)
        after = {table: table_count(gate.bootstrap, table) for table in AUTHORITY_TABLES}
        for table in AUTHORITY_TABLES:
            gate.check(after[table] == before[table], f"G5 wrote {table}")
        firewall.finish(gate)
        proof = gate.cluster
        cases = gate.cases
        gate.destroy()
        gate = None
        if not migrations._cleanup_proof_ok(proof.cleanup_proof):
            raise AssertionError(f"cleanup {proof.cleanup_proof}")
        print(f"[passed] v29 g5 g3 g4 integration; cases={cases}; live=true")
        return 0
    except Exception as exc:  # noqa: BLE001
        traceback.print_exc()
        cases = 0 if gate is None else gate.cases
        print(f"[failed] v29 g5 g3 g4 integration; cases={cases}; {exc}", file=sys.stderr)
        return 1
    finally:
        if gate is not None:
            try:
                gate.destroy()
            except Exception:  # noqa: BLE001
                traceback.print_exc()


if __name__ == "__main__":
    sys.exit(main())
