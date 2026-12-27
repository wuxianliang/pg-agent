#!/usr/bin/env python3
"""V29 G5H-R1 R1-00: transaction feasibility audit and default duplicate dispatch repro.

This gate is the R1 *veto* step.  It does not change runtime code.  It runs
against a disposable PostgreSQL 18.4 scratch cluster with the real pinned
``pgagent_wasm`` extension and a real ``pgagent_wasm.execute_step`` call.

Default mode (``--expect=defect``) proves the current default behaviour:

* two sequential ``HarnessGateway.send`` calls for the same
  ``(effect_id, attempt, fence)`` on the default gateway (no slot hooks) invoke
  the real G5 ``execute_step`` twice and write two distinct
  ``pgagent_wasm.step_receipts`` rows with two different
  ``step_execution_id`` values;
* two independent processes racing on the same claim through a barrier both
  execute ``execute_step`` (two more receipts), and the timeline/winner is
  recorded.

It then audits the nine pre-existing primitives that the R1 T1/T2 design
depends on (A1-A9).  Every item records the command, connection login, key
counts, transaction status and, on failure, the SQLSTATE.

Exit codes:

* ``0``  defect reproduced as expected and A1-A9 all PASS;
* ``1``  counts/pattern did not match the expected defect (gate failure);
* ``2``  BLOCKED: an audited primitive is missing (A1-A9 FAIL);
* ``3``  BLOCKED: the live scratch PostgreSQL / real G5 environment is
  unavailable (never substituted with a fake executor).

On a post-R1-02 tree the historical defect is intentionally not reproducible:
the default gateway is admission-gated, so ``--expect=defect`` exits ``1`` with
an explicit ``[fixed]`` message and points at
``docs/reviews/v29-g5h-r1-00-transaction-audit.md`` for the R1-00 evidence.
``--expect=fixed`` is the gate to run after R1-02.

``--expect=fixed`` is the R1-02 fixed seam: the same duplicate dispatch is run
through the real ``SqlAttemptAdmission`` (T1) + ``G5DispatchTransaction`` (T2)
composition.  The first send is ``fresh`` and executes once in a single
transaction; the second send replays the committed outcome and never adds a
receipt.  Two processes racing on one claim produce exactly one execution.  The
A1-A9 audit runs unchanged on a still-virgin claim in both modes.

Run with:

    uv run --frozen python v29/tests/test_harness_dispatch_repro.py

Raw evidence is written under the ignored ``v29/.scratch/r1-00/`` tree.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import multiprocessing
import os
import sys
import time
import traceback
import uuid
from pathlib import Path
from typing import Any, Mapping

ROOT = Path(__file__).resolve().parents[2]
TEST_DIR = Path(__file__).resolve().parent
for path in (str(ROOT), str(TEST_DIR), str(ROOT / "v29/wasm/pgagent_wasm/resolver")):
    if path not in sys.path:
        sys.path.insert(0, path)

import v29.migrations as migrations  # noqa: E402
import cordis_b5_fixture as fx  # noqa: E402
import test_agent_loop as agent_loop  # noqa: E402
import test_g5_executor_budget as budget  # noqa: E402
import test_g5_executor_registry as registry_mod  # noqa: E402
from v29.contracts.envelope import canonical_json_bytes  # noqa: E402
from v29.runtime import harness_attempts as ha  # noqa: E402
from v29.runtime import harness_composition as hc  # noqa: E402
from v29.runtime import harness_dispatch as hd  # noqa: E402
from v29.runtime import harness_gateway as hg  # noqa: E402
from v29.runtime import harness_protocol as hp  # noqa: E402
from v29.runtime.gateway import ExecutionResult, GatewayDispatch  # noqa: E402
from v29.runtime.session import SessionAPI  # noqa: E402
from v29.runtime.worker import settlement_envelope  # noqa: E402

EVIDENCE_ROOT = ROOT / "v29" / ".scratch" / "r1-00"
C17_LANE = ROOT / "v29" / ".scratch" / "h2a-harness-guests" / "c17" / "bin"
HOST_LIBRARY_CANDIDATES = (
    budget.TARGET / "release" / "libpgagent_wasm.dylib",
    C17_LANE / "libpgagent_wasm.dylib",
    budget.PACKAGE / "Users/wxl/Projects/pgembed/src/pgembed/pginstall/lib/postgresql/pgagent_wasm.dylib",
)
OK_OUTPUT = canonical_json_bytes(
    {"status": "ok", "output": {"value": 1}, "usage": None}
)
HARNESS_RESPONSE = hp.encode_response({"v": 1, "disposition": "ok", "output": OK_OUTPUT})
DEFAULT_BUDGET = {
    "depth": 1,
    "fuel": 1_000_000,
    "input_bytes": 1_048_576,
    "memory_bytes": 1_048_576,
    "output_bytes": 1_048_576,
    "table_elements": 64,
}
TOOL_KEY = "slot:tools:main"
DIGEST_A = "a" * 64
DIGEST_B = "b" * 64
DIGEST_C = "c" * 64

BLOCKED_EXIT = 2
LIVE_UNAVAILABLE_EXIT = 3
FAILED_EXIT = 1

CASES = 0
RECORDS: list[dict[str, Any]] = []
AUDIT: dict[str, dict[str, Any]] = {}
DEFECT: dict[str, Any] = {}


# ---------------------------------------------------------------------------
# bookkeeping
# ---------------------------------------------------------------------------


def check(condition: bool, label: str) -> None:
    global CASES
    CASES += 1
    if not condition:
        raise AssertionError(label)


def note(item: str, status: str, detail: str, **extra: Any) -> None:
    entry: dict[str, Any] = {"item": item, "status": status, "detail": detail}
    entry.update(extra)
    RECORDS.append(entry)
    print(f"[{status}] {item}: {detail}")


def audit(item: str, status: str, detail: str, **extra: Any) -> None:
    AUDIT[item] = {"status": status, "detail": detail, **extra}
    note(item, status, detail, **extra)


def sqlstate(exc: BaseException) -> str | None:
    code = getattr(exc, "pgcode", None)
    return str(code) if code else None


def transaction_status(connection: Any) -> str:
    status = int(connection.info.transaction_status)
    return {
        0: "IDLE",
        1: "ACTIVE",
        2: "INTRANS",
        3: "INERROR",
        4: "UNKNOWN",
    }.get(status, f"STATUS_{status}")


def scalar(connection: Any, sql: str, params: tuple[Any, ...] = ()) -> Any:
    with connection.cursor() as cursor:
        cursor.execute(sql, params)
        row = cursor.fetchone()
    connection.commit()
    return None if row is None else row[0]


def rows(connection: Any, sql: str, params: tuple[Any, ...] = ()) -> list[tuple]:
    with connection.cursor() as cursor:
        cursor.execute(sql, params)
        value = cursor.fetchall()
    connection.commit()
    return list(value)


def read_rows(connection: Any, sql: str, params: tuple[Any, ...] = ()) -> list[tuple]:
    with connection.cursor() as cursor:
        cursor.execute(sql, params)
        value = cursor.fetchall()
    connection.rollback()
    return list(value)


def fetch_rows(connection: Any, sql: str, params: tuple[Any, ...] = ()) -> list[tuple]:
    """Read inside the caller's transaction without committing or rolling back."""
    with connection.cursor() as cursor:
        cursor.execute(sql, params)
        return list(cursor.fetchall())


def load_json_document(value: Any) -> Any:
    """Decode a jsonb column/function result whatever the driver adapter returns."""
    if isinstance(value, Mapping):
        return dict(value)
    if isinstance(value, (bytes, bytearray, memoryview)):
        return json.loads(bytes(value).decode("utf-8"))
    if isinstance(value, str):
        return json.loads(value)
    return value


def append_event(connection: Any, request: Mapping[str, Any]) -> dict[str, Any]:
    payload = canonical_json_bytes(dict(request))
    with connection.cursor() as cursor:
        cursor.execute("SELECT v29_cordis.harness_event_append(%s::bytea)", (payload,))
        raw = cursor.fetchone()[0]
    return json.loads(bytes(raw).decode("utf-8"))


def append_request(
    *,
    effect_id: str,
    attempt_id: str,
    expected_seq: int,
    event_kind: str,
    payload: Mapping[str, Any],
    binding_digest: str = DIGEST_B,
    operation: str = "append",
    historical_evidence_digest: str | None = None,
) -> dict[str, Any]:
    request: dict[str, Any] = {
        "v": 1,
        "operation": operation,
        "effect_id": effect_id,
        "harness_attempt_id": attempt_id,
        "expected_entity_seq": expected_seq,
        "event_kind": event_kind,
        "payload": dict(payload),
        "binding_digest": binding_digest,
    }
    if historical_evidence_digest is not None:
        request["historical_evidence_digest"] = historical_evidence_digest
    return request


def event_payload(
    *,
    attempt_id: str,
    effect_id: str,
    fiber_id: str,
    episode_id: str,
    attempt: int = 1,
    fence: int = 1,
    run_id: str | None = None,
    request_digest: str = DIGEST_C,
    input_digest: str = DIGEST_A,
    binding_digest: str = DIGEST_B,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "v": 1,
        "harness_attempt_id": attempt_id,
        "effect_id": effect_id,
        "request_kind": "dispatch",
        "fiber_id": fiber_id,
        "episode_id": episode_id,
        "episode_epoch": 1,
        "attempt": attempt,
        "fence": fence,
        "binding_digest": binding_digest,
        "request_digest": request_digest,
        "input_digest": input_digest,
        "build_id": "2a3f9f59-1e34-5e53-9c6c-6e2d4b7e5d31",
    }
    if run_id is not None:
        payload["run_id"] = run_id
        payload["driving_generation"] = 1
    return payload


def prepared_payload(base: Mapping[str, Any]) -> dict[str, Any]:
    payload = dict(base)
    payload.update(
        {
            "profile": "s1_wasm",
            "logical_artifact_id": "4b8f4a52-2f9a-5d4e-9c2a-5c1d7e3b6a10",
            "abi_version": hp.S1_ABI_VERSION,
            "contract_digest": DIGEST_A,
            "descriptor_digest": DIGEST_C,
            "budget_digest": DIGEST_B,
            "state_revision": 0,
        }
    )
    return payload


def dispatched_payload(base: Mapping[str, Any]) -> dict[str, Any]:
    return dict(base, execution_lane="g5")


def settled_payload(
    base: Mapping[str, Any],
    *,
    outcome: str = "succeeded",
    audit_only: bool = False,
    **extra: Any,
) -> dict[str, Any]:
    payload = dict(base)
    payload.update({"outcome": outcome, "audit_only": audit_only})
    payload.update(extra)
    if outcome == "succeeded":
        payload.setdefault("output_digest", DIGEST_A)
    return payload


def unknown_payload(base: Mapping[str, Any]) -> dict[str, Any]:
    payload = dict(base)
    payload.update(
        {
            "reason_code": "execution_uncertain",
            "debt_id": str(uuid.uuid4()),
            "debt_kind": "execution",
        }
    )
    return payload


def count_events(connection: Any, attempt_id: str) -> int:
    return int(
        scalar(
            connection,
            "SELECT count(*) FROM v29_cordis.events "
            "WHERE entity_type='harness_attempt' AND entity_id=%s",
            (attempt_id,),
        )
    )


def count_stream(connection: Any, attempt_id: str) -> int:
    return int(
        scalar(
            connection,
            "SELECT count(*) FROM v29_cordis.run_stream_entries WHERE producer_id=%s",
            (f"harness:{attempt_id}",),
        )
    )


def receipt_ids(connection: Any) -> list[str]:
    return [
        row[0]
        for row in rows(
            connection,
            "SELECT step_execution_id::text FROM pgagent_wasm.step_receipts ORDER BY step_execution_id",
        )
    ]


def effect_state(connection: Any, effect_id: str) -> dict[str, Any]:
    row = rows(
        connection,
        "SELECT status, attempt, fence, claim_owner, outcome, outcome_digest, "
        "       (settled_at IS NOT NULL) FROM v29_cordis.effects WHERE effect_id=%s::uuid",
        (effect_id,),
    )[0]
    return {
        "status": row[0],
        "attempt": int(row[1]),
        "fence": int(row[2]),
        "claim_owner": row[3],
        "outcome": row[4],
        "outcome_digest": row[5],
        "settled": bool(row[6]),
    }


# ---------------------------------------------------------------------------
# gateway instrumentation (real G5 SQL, no fake executor)
# ---------------------------------------------------------------------------


class RecordingG5Invoker(hg.G5Invoker):
    """Real ``G5Invoker`` that also keeps the parsed public document.

    ``G5Invoker.invoke`` already calls ``self._parse_public_result``; overriding
    that hook records the real ``execute_step`` response (including
    ``step_execution_id``) without replacing the SQL call.  This is evidence
    instrumentation, not a fake executor.
    """

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.calls: list[bytes] = []
        self.documents: list[dict[str, Any]] = []

    def _parse_public_result(self, raw: Any) -> dict[str, Any]:  # type: ignore[override]
        document = hg.G5Invoker._parse_public_result(raw)
        self.documents.append(document)
        return document

    def invoke(self, request_bytes: bytes) -> bytes:  # type: ignore[override]
        self.calls.append(bytes(request_bytes))
        return super().invoke(request_bytes)

    def invoke_document(self, request_bytes: bytes) -> tuple[dict[str, Any], bytes]:  # type: ignore[override]
        self.calls.append(bytes(request_bytes))
        return hg.G5Invoker.invoke_document(self, request_bytes)

    # ``G5Invoker`` binds ``__call__ = invoke`` at class creation, so a subclass
    # must rebind the alias or ``config.invoker(...)`` would bypass the counter.
    __call__ = invoke


def decode_tool_output(key: str, raw: bytes) -> Mapping[str, Any]:
    document = json.loads(raw.decode("utf-8"))
    if not isinstance(document, dict):
        raise ValueError("tool output is not an object")
    return document


def gateway_config(
    invoker: Any,
    *,
    admission: str,
    build: str,
    logical: str,
    recorder: Any = None,
    admission_port: Any = None,
    execution: Any = None,
) -> hg.HarnessGatewayConfig:
    return hg.HarnessGatewayConfig(
        budget=dict(DEFAULT_BUDGET),
        profile=hg.S1_PROFILE,
        admission_id=admission,
        build_id=build,
        logical_artifact_id=logical,
        invoker=invoker,
        output_decoder=decode_tool_output,
        attempt_recorder=recorder,
        admission=admission_port,
        execution=execution,
    )


def dispatch(claim_effect: str, *, run_id: str | None, attempt_id: str,
             fiber_id: str, episode_id: str, owner: str) -> GatewayDispatch:
    context: dict[str, Any] = {
        "attempt": 1,
        "fence": 1,
        "owner": owner,
        "episode_id": episode_id,
        "fiber_id": fiber_id,
        "effect_id": claim_effect,
        "binding_digest": DIGEST_B,
        "episode_epoch": 1,
        "harness_attempt_id": attempt_id,
    }
    if run_id is not None:
        context["run_id"] = run_id
        context["generation"] = 1
    return GatewayDispatch(
        effect_id=claim_effect,
        run_id=run_id,
        kind="tool_call",
        input={"key": TOOL_KEY, "op": "invoke", "input": b'{"n":1}'},
        context=context,
    )


# ---------------------------------------------------------------------------
# concurrency child
# ---------------------------------------------------------------------------


def _child_body(payload: dict[str, Any]) -> dict[str, Any]:
    fields = payload["cluster"]
    cluster = migrations.ScratchCluster(
        root=Path(fields["root"]),
        data_dir=Path(fields["data_dir"]),
        socket_dir=Path(fields["socket_dir"]),
        install_dir=Path(fields["install_dir"]),
        port=int(fields["port"]),
        database=fields["database"],
    )
    connection = cluster.connect(login=payload["login"])
    try:
        invoker = RecordingG5Invoker(
            connection,
            admission_id=payload["admission"],
            build_id=payload["build"],
            logical_artifact_id=payload["logical"],
            budget=dict(DEFAULT_BUDGET),
        )
        mode = payload.get("mode", "defect")
        if mode == "fixed":
            recorder = fixed_recorder(
                build=payload["build"],
                logical=payload["logical"],
            )
            admission = ha.SqlAttemptAdmission(connection)
            transaction = hd.G5DispatchTransaction(
                connection,
                recorder=recorder,
                invoker=invoker,
                output_decoder=decode_tool_output,
                output_budget=DEFAULT_BUDGET["output_bytes"],
            )
            config = gateway_config(
                invoker,
                admission=payload["admission"],
                build=payload["build"],
                logical=payload["logical"],
                recorder=recorder,
                admission_port=admission,
                execution=transaction,
            )
        else:
            config = gateway_config(
                invoker,
                admission=payload["admission"],
                build=payload["build"],
                logical=payload["logical"],
            )
        gateway = hg.HarnessGateway(config)
        owner = gateway.start(
            "r1-00-child", {"attempt": 1, "fence": 1}, {"run_id": payload["run_id"]}
        )
        item = dispatch(
            payload["effect_id"],
            run_id=payload["run_id"],
            attempt_id=payload["attempt_id"],
            fiber_id=payload["fiber_id"],
            episode_id=payload["episode_id"],
            owner=payload["claim_owner"],
        )
        payload["barrier"].wait(timeout=120)
        started = time.monotonic()
        result = gateway.send(owner, item)
        finished = time.monotonic()
        if mode != "fixed":
            connection.commit()
        committed = time.monotonic()
        reader = cluster.connect()
        try:
            step_ids = receipt_ids(reader)
        finally:
            reader.close()
        return {
            "pid": os.getpid(),
            "started": started,
            "finished": finished,
            "committed": committed,
            "invoker_calls": len(invoker.calls),
            "documents": [
                {
                    "disposition": document.get("disposition"),
                    "step_execution_id": document.get("step_execution_id"),
                }
                for document in invoker.documents
            ],
            "result": result.disposition,
            "result_settlement": result.settlement,
            "result_replayed": result.replayed,
            "result_debt": dict(result.residual_debt) if result.residual_debt else None,
            "receipts": len(step_ids),
            "step_ids": step_ids,
            "transaction_status": transaction_status(connection),
        }
    finally:
        connection.close()


def _child_entry(payload: dict[str, Any], queue: Any) -> None:
    try:
        queue.put({"ok": True, "value": _child_body(payload)})
    except BaseException as exc:  # noqa: BLE001 - child reports the failure
        queue.put(
            {
                "ok": False,
                "error": f"{type(exc).__name__}: {exc}",
                "sqlstate": sqlstate(exc),
                "traceback": traceback.format_exc(),
            }
        )


# ---------------------------------------------------------------------------
# live world
# ---------------------------------------------------------------------------


class LiveUnavailable(Exception):
    """The real scratch PostgreSQL + real G5 environment is not usable."""


class Blocked(Exception):
    """An audited primitive is missing; R1-00 must report BLOCKED."""


class LiveWorld:
    def __init__(self) -> None:
        self.cluster = None
        self.bootstrap = None
        self.loader = None
        self.runtime = None
        self.operator = None
        self.migration = None
        self.loader_login = ""
        self.runtime_login = ""
        self.runner_fiber = ""
        self.admission = ""
        self.build = ""
        self.logical = ""
        self.approval = ""
        self.host_library = ""
        self.host_library_digest = ""
        self.helper = ""
        self.component_digest = ""
        self.cwasm_digest = ""
        self.cas = ""
        self.run_id = ""
        self.episode_id = ""
        self.fiber_id = ""
        self.tool_step = None
        self.attempt_id = ""
        self.episode_epoch = 0
        self.request_bytes = b""
        self.provisioning: dict[str, Any] = {}

    def close(self) -> None:
        handles = [self.loader, self.runtime, self.operator, self.migration, self.bootstrap]
        for handle in handles:
            if handle is not None:
                try:
                    handle.close()
                except Exception:
                    pass
        if self.cluster is not None:
            try:
                self.cluster.destroy()
            except Exception:
                pass


def fixed_response_wat(payload: bytes) -> str:
    escaped = "".join(f"\\{byte:02x}" for byte in payload)
    return f"""(module
  (memory (export "cm32p2_memory") 1 1)
  (data (i32.const 1024) "{escaped}")
  (func (export "cm32p2||step") (param i32 i32) (result i32)
    (i32.store8 (i32.const 0) (i32.const 0))
    (i32.store (i32.const 4) (i32.const 1024))
    (i32.store (i32.const 8) (i32.const {len(payload)}))
    (i32.const 0))
  (func (export "cm32p2||step_post") (param i32))
  (func (export "cm32p2_realloc") (param i32 i32 i32 i32) (result i32)
    (i32.const 4096))
  (func (export "cm32p2_initialize"))
)
"""


def resolve_helper() -> Path:
    try:
        return budget.ensure_helper()
    except Exception as exc:  # noqa: BLE001 - local cargo cache may be unusable
        fallback = C17_LANE / "wp4_cwasm"
        if fallback.is_file():
            print(f"[warn] ensure_helper failed ({exc}); using {fallback}")
            return fallback
        raise LiveUnavailable(f"cwasm_helper_unavailable: {exc}") from exc


def resolve_host_library() -> Path:
    for candidate in HOST_LIBRARY_CANDIDATES:
        if candidate.is_file():
            return candidate
    try:
        return budget.ensure_library()
    except Exception as exc:  # noqa: BLE001 - offline cargo cache may be unusable
        raise LiveUnavailable(f"g5_host_library_unavailable: {exc}") from exc


def stage_host_library(cluster: Any, library: Path) -> Path:
    lib_dir = cluster.install_dir / "lib" / "postgresql"
    staged = [
        path
        for path in lib_dir.glob("pgagent_wasm.*")
        if path.suffix in {".dylib", ".so"} and path.is_file()
    ]
    if len(staged) != 1:
        raise LiveUnavailable(f"staged library count {len(staged)}")
    staged[0].write_bytes(library.read_bytes())
    os.chmod(staged[0], 0o600)
    return staged[0]


def build_world() -> LiveWorld:
    """Create the world; any failure closes the partially built cluster."""
    world = LiveWorld()
    try:
        return _build_world(world)
    except BaseException:
        world.close()
        raise


def _build_world(world: LiveWorld) -> LiveWorld:
    try:
        registry_mod.ensure_g5_executor_package()
    except Exception as exc:  # noqa: BLE001
        raise LiveUnavailable(f"g5_executor_package_unavailable: {exc}") from exc
    if not budget.toolchain_ready():
        raise LiveUnavailable("toolchain_incomplete")
    helper = resolve_helper()
    library = resolve_host_library()

    EVIDENCE_ROOT.mkdir(mode=0o700, parents=True, exist_ok=True)
    migrations.SCRATCH_ROOT = EVIDENCE_ROOT
    guest_dir = EVIDENCE_ROOT / "guests"
    budget.ensure_private(guest_dir)
    cas = EVIDENCE_ROOT / "cas"
    budget.ensure_private(cas)
    component = budget.compile_core(guest_dir, "r1-00-ok", fixed_response_wat(HARNESS_RESPONSE), True)
    cwasm = budget.precompile(helper, component, "r1-00-ok")
    cwasm_digest = budget.sha256(cwasm)
    budget.cas_put(cas, cwasm_digest, cwasm)

    cluster = migrations.ScratchCluster.create(str(uuid.uuid4()), "r1-00-audit")
    world.cluster = cluster
    world.cas = str(cas)
    world.helper = str(helper)
    world.host_library = str(library)
    world.host_library_digest = budget.sha256(library.read_bytes())
    world.component_digest = budget.sha256(component)
    world.cwasm_digest = cwasm_digest

    migrations._stage_g5_executor_extension(cluster.install_dir)
    stage_host_library(cluster, library)
    bootstrap = cluster.connect()
    world.bootstrap = bootstrap
    version, version_num = migrations._check_server_version(bootstrap)
    if version_num != 180004:
        raise LiveUnavailable(f"unexpected server version {version}")
    registry = migrations._load_step_registry(profile="g5h")
    applied = migrations._apply_registered_steps(bootstrap, registry)
    bootstrap.commit()
    if tuple(applied) != tuple(migrations.G5H_REQUIRED_VERSIONS):
        raise LiveUnavailable(f"g5h chain mismatch {applied}")
    with bootstrap.cursor() as cursor:
        cursor.execute(
            "ALTER DATABASE " + cluster.database + " SET pgagent_wasm.cas_root = %s",
            (str(cas),),
        )
    bootstrap.commit()
    bootstrap.close()
    world.bootstrap = bootstrap = cluster.connect()
    with bootstrap.cursor() as cursor:
        cursor.execute("LOAD 'pgagent_wasm'")
        cursor.execute("SELECT current_setting('pgagent_wasm.cas_root', true)")
        current = cursor.fetchone()[0]
    bootstrap.commit()
    if current != str(cas):
        raise LiveUnavailable(f"cas_root not armed: {current!r}")

    # --- roles and the T2 writer privilege probe --------------------------
    loader_handle = fx.open_login(cluster, "v29_loader_admin")
    world.loader = loader_handle.connection
    world.loader_login = loader_handle.login
    runtime_handle = fx.open_login(cluster, "v29_runtime")
    world.runtime = runtime_handle.connection
    world.runtime_login = runtime_handle.login
    operator_handle = fx.open_login(cluster, "v29_operator")
    world.operator = operator_handle.connection
    migration_login = "v29t_" + uuid.uuid4().hex[:12]
    with bootstrap.cursor() as cursor:
        cursor.execute(
            "CREATE ROLE " + migration_login + " LOGIN INHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS"
        )
        cursor.execute("GRANT v29_migration_admin TO " + migration_login)
    bootstrap.commit()
    world.migration = cluster.connect(login=migration_login)

    baseline_denial = None
    try:
        with world.runtime.cursor() as cursor:
            cursor.execute("SELECT pgagent_wasm.execute_step(%s)", (b"r1-00-baseline",))
    except Exception as exc:  # noqa: BLE001 - the denial is the evidence
        baseline_denial = sqlstate(exc)
        world.runtime.rollback()
    baseline_can_execute = bool(
        scalar(
            bootstrap,
            "SELECT has_function_privilege(%s, 'pgagent_wasm.execute_step(bytea)', 'EXECUTE')",
            (world.runtime_login,),
        )
    )
    # Minimal additive ACL amendment (no migration, no SQL file edit, no role
    # membership): the Cordis runtime login must be able to call the real G5
    # entry point so one connection can hold both authorities.  Role membership
    # is impossible: v29_cordis.role_family() rejects any membership on the
    # fixed groups and role_allowed() requires exactly one direct membership.
    with bootstrap.cursor() as cursor:
        cursor.execute("GRANT EXECUTE ON FUNCTION pgagent_wasm.execute_step(bytea) TO v29_runtime")
    bootstrap.commit()
    world.provisioning = {
        "amendment": "GRANT EXECUTE ON FUNCTION pgagent_wasm.execute_step(bytea) TO v29_runtime",
        "runtime_login": world.runtime_login,
        "baseline_execute_step_permission_denied_sqlstate": baseline_denial,
        "baseline_has_execute_step": baseline_can_execute,
        "membership_count": int(
            scalar(
                bootstrap,
                "SELECT (SELECT count(*) FROM pg_auth_members m "
                "        JOIN pg_roles r ON r.oid=m.member WHERE r.rolname=%s)",
                (world.runtime_login,),
            )
        ),
        "has_execute_step": bool(
            scalar(
                bootstrap,
                "SELECT has_function_privilege(%s, 'pgagent_wasm.execute_step(bytea)', 'EXECUTE')",
                (world.runtime_login,),
            )
        ),
        "role_family": scalar(bootstrap, "SELECT v29_cordis.role_family()"),
        "role_allowed_claim": bool(
            scalar(
                bootstrap,
                "SELECT v29_cordis.role_allowed(%s, 'claim', 'tool_call', 'claim')",
                (world.runtime_login,),
            )
        ),
        "role_allowed_success": bool(
            scalar(
                bootstrap,
                "SELECT v29_cordis.role_allowed(%s, 'success', 'tool_call', 'success')",
                (world.runtime_login,),
            )
        ),
    }
    check(baseline_denial == "42501", f"baseline execute_step denial {baseline_denial}")
    check(not baseline_can_execute, "baseline runtime login cannot execute execute_step")
    check(world.provisioning["membership_count"] == 1, "provisioned runtime login keeps one direct membership")
    check(world.provisioning["has_execute_step"], "provisioned runtime login can execute execute_step")
    check(world.provisioning["role_family"] == "v29", f"role family intact {world.provisioning['role_family']}")
    check(world.provisioning["role_allowed_claim"], "provisioned runtime login passes role_allowed claim")
    check(world.provisioning["role_allowed_success"], "provisioned runtime login passes role_allowed success")
    note(
        "A5-P",
        "PREREQUISITE",
        f"v29_runtime cannot execute execute_step ({baseline_denial}); "
        f"amendment={world.provisioning['amendment']}",
        **world.provisioning,
    )

    # --- real G5 artifact/approval/build ---------------------------------
    contract = json.loads(budget.CONTRACT_PATH.read_text(encoding="utf-8"))
    registered = budget.call_function(
        world.migration,
        "SELECT pgagent_wasm.expected_contract_register(%s)",
        budget.dumps(
            {
                "contract_document_digest": budget.sha256(budget.CONTRACT_PATH.read_bytes()),
                "contract_id": budget.CONTRACT_ID,
                "expected_surface_digest": contract["expected_surface_digest"],
                "expected_wit_source_digest": contract["expected_wit_source_digest"],
                "package": "pgagent:fiber-core",
                "parser_coordinate": budget.PARSER,
                "surface_model_version": 1,
                "v": 1,
                "version": "1.0.0",
                "world": "fiber",
            }
        ),
    )
    if registered.get("disposition") != "committed":
        raise LiveUnavailable(f"contract registration failed: {registered}")
    info = budget.inspect(component)
    surface = budget.surface_digest(component)
    admitted = budget.call_function(
        world.loader,
        "SELECT pgagent_wasm.artifact_admit(%s)",
        budget.build_envelope(component, surface_digest=surface, resolver_digest=budget.RESOLVER_DIGEST),
    )
    if admitted.get("disposition") != "committed":
        raise LiveUnavailable(f"artifact admission failed: {admitted}")
    world.admission = admitted["admission_id"]
    budget.cas_put(cas, info["artifact_digest"], component)
    world.logical = budget.logical_id("r1-00")
    approved = budget.call_function(
        world.loader,
        "SELECT v29_cordis.wasm_artifact_approve_for_execution(%s)",
        budget.execution_envelope(world.admission, component, world.logical, budget.BUILDER),
    )
    if approved.get("disposition") != "committed":
        raise LiveUnavailable(f"artifact approval failed: {approved}")
    world.approval = approved["approval_id"]
    manifest = json.loads(budget.RUNTIME_MANIFEST.read_text(encoding="utf-8"))
    with bootstrap.cursor() as cursor:
        budget.insert_artifact(
            cursor, world.logical, world.admission, info["artifact_digest"], info["artifact_digest"]
        )
        world.build = budget.insert_build(
            cursor,
            "r1-00-ok",
            world.logical,
            manifest["engine_fingerprint"],
            manifest["compiler_options_digest"],
            cwasm_digest,
        )
        budget.insert_attestation(
            cursor, "r1-00-ok", world.build, world.logical, cwasm_digest, world.approval, budget.BUILDER
        )
    bootstrap.commit()

    # Engine fingerprint warm-up: a mismatch means the host library does not
    # belong to the pinned runtime manifest.  This is a live-environment
    # problem, never a reason to substitute a fake executor.
    warm_invoker = hg.G5Invoker(
        bootstrap,
        admission_id=world.admission,
        build_id=world.build,
        logical_artifact_id=world.logical,
        budget=dict(DEFAULT_BUDGET),
    )
    warm = budget.call_function(
        bootstrap,
        "SELECT pgagent_wasm._execute_step_native(%s)",
        warm_invoker.build_envelope(b"r1-00-warmup"),
    )
    if warm.get("reason_code") == "engine_fingerprint_mismatch":
        raise LiveUnavailable(
            f"engine_fingerprint_mismatch for {world.host_library} "
            f"(sha256 {world.host_library_digest}); stage a manifest-matching library"
        )
    if warm.get("disposition") != "ok":
        raise LiveUnavailable(f"G5 warm-up failed: {warm}")
    world.provisioning["warmup_step_execution_id"] = warm.get("step_execution_id")

    # --- a real G2 run with a real claimed tool_call ----------------------
    _install_g2_world(world)
    _claim_tool_call(world)
    return world


def _install_g2_world(world: LiveWorld) -> None:
    loader = world.loader
    bootstrap = world.bootstrap
    root = fx.install_root(
        loader,
        payload=_unique_root_payload("r1-00 root"),
        request_key="r1-00/root/" + uuid.uuid4().hex,
        label="r1-00 root install",
    )
    check(root.response.get("disposition") == "committed", f"root install {root.response}")
    activated = fx.activate(loader, bootstrap, root.payload["fiber_id"], max_steps=96, label="r1-00 root activation")
    owner = activated.owner
    model = fx.install_owned(
        loader,
        bootstrap,
        owner,
        provides=[
            {
                "key": "slot:model:main",
                "descriptor": {"capability": "model_call"},
                "contract_version": "r1-00-model-v1",
            }
        ],
        label="r1-00 model provider",
    )
    fx.activate(loader, bootstrap, model.payload["fiber_id"], max_steps=96, label="r1-00 model activation")
    tools = fx.install_owned(
        loader,
        bootstrap,
        owner,
        provides=[
            {
                "key": TOOL_KEY,
                "descriptor": {"capability": "tool_call"},
                "contract_version": "r1-00-tools-v1",
            }
        ],
        label="r1-00 tool provider",
    )
    fx.activate(loader, bootstrap, tools.payload["fiber_id"], max_steps=96, label="r1-00 tool activation")
    runner = fx.install_owned(
        loader,
        bootstrap,
        owner,
        requires=["slot:model:main", TOOL_KEY],
        label="r1-00 runner",
    )
    runner_owner = fx.activate(
        loader, bootstrap, runner.payload["fiber_id"], max_steps=96, label="r1-00 runner activation"
    ).owner
    with bootstrap.cursor() as cursor:
        cursor.execute(
            "INSERT INTO v29_cordis.compensation_policies "
            "(compensation_policy_id, policy_version, template, template_canonical_bytes, "
            " unknown_safe, approval_required, created_by) "
            "VALUES (%s, 'r1-00', '{}'::jsonb, convert_to('{}', 'UTF8'), true, false, 'r1-00-audit')",
            ("0" * 64,),
        )
    bootstrap.commit()
    world.runner_fiber = runner_owner.fiber_id


def _unique_root_payload(label: str) -> dict[str, Any]:
    payload = json.loads(json.dumps(fx.ROOT_INSTALL_PAYLOAD))
    suffix = uuid.uuid4().hex[:12]
    payload["install_id"] = str(uuid.uuid4())
    payload["fiber_id"] = str(uuid.uuid4())
    payload["identity"] = f"r1-00-{label.replace(' ', '-')}-{suffix}"
    return payload


def _start_run(world: LiveWorld) -> str:
    api = SessionAPI(agent_loop.SqlSessionPort(world.runtime))
    started = api.start(
        principal=world.runtime_login,
        client_session_key="r1-00-client-" + uuid.uuid4().hex,
        request_key="r1-00-start-" + uuid.uuid4().hex,
        input={"text": "r1-00"},
        budget={"steps": 8},
        catalog={"owner_fiber_id": world.runner_fiber},
    )
    if not started.get("ok") or started.get("disposition") != "committed":
        raise LiveUnavailable(f"session start failed: {started}")
    return str(started["run_id"])


def _claim_tool_call(world: LiveWorld) -> None:
    from v29.runtime.cordis_sql_driver import CordisSqlDriver
    from v29.runtime.gateway import FakeProviderGateway

    world.run_id = _start_run(world)
    run_id = world.run_id
    with world.bootstrap.cursor() as cursor:
        cursor.execute(
            """
            INSERT INTO v29_cordis.run_stream_state
              (run_id, principal_id, session_id, binding_generation, closed)
            VALUES (%s, %s, %s, 1, false)
            """,
            (run_id, world.runtime_login, str(uuid.uuid4())),
        )
    world.bootstrap.commit()
    driver = CordisSqlDriver(world.runtime, world.runtime, lease_ms=300_000, claim_owner="gc08-worker")
    model_step = driver.step(run_id)
    check(model_step is not None and model_step.kind == "model_call", "run starts with a model claim")
    gateway = FakeProviderGateway(
        model_handler={
            "text": "use tool",
            "tool_calls": [{"call_id": "r1-00-call", "key": TOOL_KEY, "args": {"n": 1}}],
            "interaction": None,
            "final": False,
            "usage": None,
        },
        tool_handlers={TOOL_KEY: {"status": "ok", "output": {"value": 1}, "usage": None}},
    )
    owner = gateway.start(run_id, {"run_id": run_id}, {"run_id": run_id})
    item = GatewayDispatch(
        effect_id=model_step.effect_id,
        run_id=run_id,
        kind=model_step.kind,
        input=dict(model_step.input),
        context=dict(model_step.context),
    )
    result = gateway.send(owner, item)
    outcome = settlement_envelope(model_step, result)
    receipt = driver.settle(run_id, model_step.effect_id, model_step.token, outcome)
    if receipt.get("disposition") not in {"committed", "replay"}:
        raise LiveUnavailable(f"model settlement failed: {receipt}")
    driver.refresh(run_id)
    tool_step = driver.step(run_id)
    if tool_step is None or tool_step.kind != "tool_call":
        raise LiveUnavailable("frozen run did not emit a claimed tool_call")
    world.tool_step = tool_step
    effect = effect_state(world.bootstrap, tool_step.effect_id)
    world.fiber_id = str(tool_step.input.get("fiber_id") or "")
    if not world.fiber_id:
        world.fiber_id = str(
            scalar(
                world.bootstrap,
                "SELECT fiber_id::text FROM v29_cordis.effects WHERE effect_id=%s::uuid",
                (tool_step.effect_id,),
            )
        )
    world.episode_id = str(
        scalar(
            world.bootstrap,
            "SELECT episode_id::text FROM v29_cordis.effects WHERE effect_id=%s::uuid",
            (tool_step.effect_id,),
        )
    )
    check(effect["status"] == "claimed", f"tool effect claimed {effect}")
    check(effect["attempt"] == 1 and effect["fence"] == 1, "tool effect attempt/fence")
    world.episode_epoch = int(
        scalar(
            world.bootstrap,
            "SELECT epoch FROM v29_cordis.episodes WHERE episode_id=%s::uuid",
            (world.episode_id,),
        )
    )
    check(world.episode_epoch >= 1, f"episode epoch {world.episode_epoch}")


def fixture_effect(world: LiveWorld, *, with_run: bool = True) -> tuple[str, str]:
    """Create a claimed tool_call effect for event-layer fixtures."""
    effect_id = str(uuid.uuid4())
    with world.bootstrap.cursor() as cursor:
        cursor.execute(
            """
            INSERT INTO v29_cordis.effects
              (effect_id, fiber_id, episode_id, run_id, kind, status, input, input_digest,
               request_actor, claim_owner, attempt, fence, lease_until)
            VALUES (%s::uuid, %s::uuid, %s::uuid, %s::uuid, 'tool_call', 'claimed',
                    '{}'::jsonb, %s, %s, %s, 1, 1, clock_timestamp() + interval '1 hour')
            """,
            (
                effect_id,
                world.fiber_id,
                world.episode_id,
                world.run_id if with_run else None,
                DIGEST_A,
                "gc08-worker",
                "gc08-worker",
            ),
        )
    world.bootstrap.commit()
    return effect_id, str(uuid.uuid4())


# ---------------------------------------------------------------------------
# defect repro
# ---------------------------------------------------------------------------


def sequential_defect(world: LiveWorld, expect: str) -> None:
    effect_id = world.tool_step.effect_id
    attempt_id = hg._derive_attempt_id(effect_id, 1, 1)
    world.attempt_id = attempt_id
    invoker = RecordingG5Invoker(
        world.runtime,
        admission_id=world.admission,
        build_id=world.build,
        logical_artifact_id=world.logical,
        budget=dict(DEFAULT_BUDGET),
    )
    gateway = hg.HarnessGateway(
        gateway_config(invoker, admission=world.admission, build=world.build, logical=world.logical)
    )
    check(gateway.config.slot_lookup is None and gateway.config.slot_store is None, "default gateway has no slot hooks")
    check(gateway.config.replay_result is None, "default gateway has no replay hook")
    owner = gateway.start("r1-00-seq", {"attempt": 1, "fence": 1}, {"run_id": world.run_id})
    item = dispatch(
        effect_id,
        run_id=world.run_id,
        attempt_id=attempt_id,
        fiber_id=world.fiber_id,
        episode_id=world.episode_id,
        owner=str(world.tool_step.token["owner"]),
    )
    before = len(receipt_ids(world.bootstrap))
    first = gateway.send(owner, item)
    world.runtime.commit()
    after_first = receipt_ids(world.bootstrap)
    second = gateway.send(owner, item)
    world.runtime.commit()
    after_second = receipt_ids(world.bootstrap)
    world.request_bytes = invoker.calls[0] if invoker.calls else b""
    if expect == "defect" and len(invoker.calls) == 0 and first.disposition == "send_uncertain":
        # R1-02 made the default path admission-gated.  The historical defect is
        # intentionally not reproducible on this tree; the R1-00 evidence stays
        # in docs/reviews/v29-g5h-r1-00-transaction-audit.md.
        DEFECT["sequential"] = {
            "effect_id": effect_id,
            "attempt_id": attempt_id,
            "not_reproducible": True,
            "reason": first.residual_debt,
            "first": {"disposition": first.disposition, "settlement": first.settlement},
            "second": {"disposition": second.disposition, "settlement": second.settlement},
            "invoker_calls": len(invoker.calls),
            "receipts_before": before,
            "receipts_after_first": len(after_first),
            "receipts_after_second": len(after_second),
            "expected": expect,
        }
        return
    if expect == "defect":
        check(first.disposition == "responded_ok", f"first send {first.disposition}/{first.error}")
        check(second.disposition == "responded_ok", f"second send {second.disposition}/{second.error}")
    check(len(invoker.calls) == 2, f"sequential invoker calls {len(invoker.calls)}")
    check(len(invoker.documents) == 2, f"sequential documented calls {len(invoker.documents)}")
    step_ids = [document.get("step_execution_id") for document in invoker.documents]
    check(all(isinstance(step_id, str) for step_id in step_ids), f"missing step ids {step_ids}")
    check(step_ids[0] != step_ids[1], f"sequential step ids equal {step_ids}")
    check(len(after_first) == before + 1, f"first send receipts {len(after_first)} vs {before}")
    check(len(after_second) == before + 2, f"second send receipts {len(after_second)} vs {before}")
    check(set(step_ids) <= set(after_second), f"documented step ids not in receipts {step_ids}")
    check(first.disposition == "responded_ok", f"first disposition {first.disposition}")
    check(second.disposition == "responded_ok", f"second disposition {second.disposition}")
    DEFECT["sequential"] = {
        "effect_id": effect_id,
        "attempt_id": attempt_id,
        "invoker_calls": len(invoker.calls),
        "documents": [
            {
                "disposition": document.get("disposition"),
                "step_execution_id": document.get("step_execution_id"),
            }
            for document in invoker.documents
        ],
        "receipts_before": before,
        "receipts_after_first": len(after_first),
        "receipts_after_second": len(after_second),
        "step_ids_distinct": step_ids[0] != step_ids[1],
        "request_bytes_sha256": hashlib.sha256(world.request_bytes).hexdigest(),
        "output_roundtrip": canonical_json_bytes(json.loads(OK_OUTPUT)) == OK_OUTPUT,
        "expected": expect,
    }


def concurrency_defect(world: LiveWorld) -> None:
    effect_id = world.tool_step.effect_id
    attempt_id = world.attempt_id
    cluster_fields = {
        "root": str(world.cluster.root),
        "data_dir": str(world.cluster.data_dir),
        "socket_dir": str(world.cluster.socket_dir),
        "install_dir": str(world.cluster.install_dir),
        "port": int(world.cluster.port),
        "database": world.cluster.database,
    }
    before = len(receipt_ids(world.bootstrap))
    barrier = multiprocessing.Barrier(2)
    queue: Any = multiprocessing.Queue()
    payload = {
        "cluster": cluster_fields,
        "login": world.runtime_login,
        "admission": world.admission,
        "build": world.build,
        "logical": world.logical,
        "effect_id": effect_id,
        "attempt_id": attempt_id,
        "run_id": world.run_id,
        "fiber_id": world.fiber_id,
        "episode_id": world.episode_id,
        "claim_owner": str(world.tool_step.token["owner"]),
        "barrier": barrier,
    }
    processes = [
        multiprocessing.Process(target=_child_entry, args=(dict(payload), queue), name=f"r1-00-child-{index}")
        for index in range(2)
    ]
    for process in processes:
        process.start()
    results = []
    for _ in processes:
        results.append(queue.get(timeout=240))
    for process in processes:
        process.join(timeout=60)
    after = len(receipt_ids(world.bootstrap))
    check(all(result.get("ok") for result in results), f"concurrency child failure {results}")
    values = [result["value"] for result in results]
    calls = sum(value["invoker_calls"] for value in values)
    step_ids = [document["step_execution_id"] for value in values for document in value["documents"]]
    check(calls == 2, f"concurrent execute calls {calls}")
    check(len(step_ids) == 2 and step_ids[0] != step_ids[1], f"concurrent step ids {step_ids}")
    check(after == before + 2, f"concurrent receipts {after} vs {before}")
    ordered = sorted(values, key=lambda value: value["committed"])
    winner = ordered[0]
    DEFECT["concurrent"] = {
        "processes": [
            {
                "pid": value["pid"],
                "invoker_calls": value["invoker_calls"],
                "documents": value["documents"],
                "result": value["result"],
                "receipts_seen_after_commit": value["receipts"],
                "transaction_status": value["transaction_status"],
                "started": value["started"],
                "finished": value["finished"],
                "committed": value["committed"],
                "execute_ms": round((value["finished"] - value["started"]) * 1000.0, 3),
            }
            for value in values
        ],
        "total_execute_calls": calls,
        "receipts_before": before,
        "receipts_after": after,
        "barrier_time_span_ms": round(
            (max(value["started"] for value in values) - min(value["started"] for value in values)) * 1000.0,
            3,
        ),
        "winner_pid": winner["pid"],
        "winner_rule": "earliest commit; each child also reports the receipts visible right after its own commit",
    }


# ---------------------------------------------------------------------------
# fixed mode: admission + one transaction
# ---------------------------------------------------------------------------


def claim_fixture_run(world: LiveWorld) -> dict[str, Any]:
    """Drive a second real run to a claimed tool_call without touching the audit one."""

    saved = (
        world.run_id,
        world.tool_step,
        world.fiber_id,
        world.episode_id,
        world.episode_epoch,
    )
    try:
        _claim_tool_call(world)
        step = world.tool_step
        if step is None:
            raise LiveUnavailable("fixed fixture run produced no claimed tool_call")
        return {
            "run_id": world.run_id,
            "tool_step": step,
            "fiber_id": world.fiber_id,
            "episode_id": world.episode_id,
            "episode_epoch": world.episode_epoch,
        }
    finally:
        (
            world.run_id,
            world.tool_step,
            world.fiber_id,
            world.episode_id,
            world.episode_epoch,
        ) = saved


def fixed_recorder(*, build: str, logical: str) -> hc.HarnessAttemptRecorder:
    return hc.HarnessAttemptRecorder(
        contract_digest=DIGEST_A,
        descriptor_digest=DIGEST_B,
        budget_digest=DIGEST_C,
        state_revision=0,
        profile=hg.S1_PROFILE,
        logical_artifact_id=logical,
        build_id=build,
        abi_version=hp.S1_ABI_VERSION,
        execution_lane="g5",
    )


def _dispatch_claim(
    world: LiveWorld,
    effect_id: str,
    *,
    attempt_id: str,
    owner: str,
) -> dict[str, Any]:
    return {
        "attempt": 1,
        "fence": 1,
        "owner": owner,
        "episode_id": world.episode_id,
        "fiber_id": world.fiber_id,
        "effect_id": effect_id,
        "binding_digest": DIGEST_B,
        "episode_epoch": world.episode_epoch,
        "run_id": world.run_id,
        "generation": 1,
        "harness_attempt_id": attempt_id,
    }


def world_request_bytes(world: LiveWorld) -> bytes:
    """Canonical request bytes for the real run tool_call (audit fixture)."""

    effect_id = world.tool_step.effect_id
    attempt_id = ha.derive_attempt_id(effect_id, 1, 1)
    claim = _dispatch_claim(
        world, effect_id, attempt_id=attempt_id,
        owner=str(world.tool_step.token["owner"]),
    )
    item = dispatch(
        effect_id,
        run_id=world.run_id,
        attempt_id=attempt_id,
        fiber_id=world.fiber_id,
        episode_id=world.episode_id,
        owner=str(world.tool_step.token["owner"]),
    )
    gateway = hg.HarnessGateway(
        gateway_config(
            lambda raw: raw,
            admission=world.admission,
            build=world.build,
            logical=world.logical,
        )
    )
    parsed = gateway._extract_claim(item)
    check(parsed is not None, "audit request claim parses")
    check(parsed["harness_attempt_id"] == attempt_id, "audit request attempt id")
    request = gateway._build_request(parsed, item)
    check(request is not None, "audit request builds")
    return hp.encode_request(request)


def sequential_fixed(world: LiveWorld) -> None:
    """Same seam, fixed mode: fresh executes once, the repeat never re-executes."""

    fixture = claim_fixture_run(world)
    effect_id = fixture["tool_step"].effect_id
    attempt_id = ha.derive_attempt_id(effect_id, 1, 1)
    claim_owner = str(fixture["tool_step"].token["owner"])
    writer = world.cluster.connect(login=world.runtime_login)
    try:
        recorder = fixed_recorder(build=world.build, logical=world.logical)
        admission = ha.SqlAttemptAdmission(writer)
        invoker = RecordingG5Invoker(
            writer,
            admission_id=world.admission,
            build_id=world.build,
            logical_artifact_id=world.logical,
            budget=dict(DEFAULT_BUDGET),
        )
        transaction = hd.G5DispatchTransaction(
            writer,
            recorder=recorder,
            invoker=invoker,
            output_decoder=decode_tool_output,
            output_budget=DEFAULT_BUDGET["output_bytes"],
        )
        check(transaction.connection is writer, "T2 holds the one writer connection")
        gateway = hg.HarnessGateway(
            gateway_config(
                invoker,
                admission=world.admission,
                build=world.build,
                logical=world.logical,
                recorder=recorder,
                admission_port=admission,
                execution=transaction,
            )
        )
        owner = gateway.start(
            "r1-02-seq-fixed", {"attempt": 1, "fence": 1}, {"run_id": world.run_id}
        )
        item = dispatch(
            effect_id,
            run_id=fixture["run_id"],
            attempt_id=attempt_id,
            fiber_id=fixture["fiber_id"],
            episode_id=fixture["episode_id"],
            owner=claim_owner,
        )
        before = len(receipt_ids(world.bootstrap))
        first = gateway.send(owner, item)
        after_first = receipt_ids(world.bootstrap)
        second = gateway.send(owner, item)
        after_second = receipt_ids(world.bootstrap)
        world.request_bytes = invoker.calls[0] if invoker.calls else b""
        state = effect_state(world.bootstrap, effect_id)
        events = count_events(world.bootstrap, attempt_id)
        step_ids = [
            document.get("step_execution_id") for document in invoker.documents
        ]
        check(
            first.disposition == "responded_ok",
            f"fixed first send {first.disposition}/{first.error} "
            f"debt={dict(first.residual_debt or {})} stages={transaction.stages} "
            f"failure={transaction.last_failure}",
        )
        check(first.settlement == "withheld", "fixed first send is withheld (T2 settled it)")
        check(len(invoker.calls) == 1, f"fixed sequential invoker calls {len(invoker.calls)}")
        check(transaction.execute_calls == 1, "fixed T2 execute counter is one")
        check(transaction.commits == 1, "fixed T2 commits exactly once")
        check(len(after_first) == before + 1, f"fixed receipts {len(after_first)} vs {before}")
        check(len(after_second) == before + 1, "fixed second send adds no receipt")
        check(second.settlement == "withheld", "fixed second send is withheld")
        check(second.replayed is True, "fixed second send replays committed facts")
        check(state["status"] == "succeeded" and state["settled"], f"fixed effect {state}")
        check(events == 3, f"fixed attempt events {events}")
        check(len(step_ids) == 1 and isinstance(step_ids[0], str), f"fixed step ids {step_ids}")
        DEFECT["fixed_sequential"] = {
            "effect_id": effect_id,
            "attempt_id": attempt_id,
            "invoker_calls": len(invoker.calls),
            "execute_calls": transaction.execute_calls,
            "commits": transaction.commits,
            "rollbacks": transaction.rollbacks,
            "first": {
                "disposition": first.disposition,
                "settlement": first.settlement,
                "replayed": first.replayed,
            },
            "second": {
                "disposition": second.disposition,
                "settlement": second.settlement,
                "replayed": second.replayed,
                "debt": dict(second.residual_debt) if second.residual_debt else None,
            },
            "receipts_before": before,
            "receipts_after_first": len(after_first),
            "receipts_after_second": len(after_second),
            "events": events,
            "effect_status": state["status"],
            "step_ids": step_ids,
            "request_bytes_sha256": hashlib.sha256(world.request_bytes).hexdigest(),
            "expected": "fixed",
        }
    finally:
        writer.close()


def concurrency_fixed(world: LiveWorld) -> None:
    fixture = claim_fixture_run(world)
    effect_id = fixture["tool_step"].effect_id
    attempt_id = ha.derive_attempt_id(effect_id, 1, 1)
    cluster_fields = {
        "root": str(world.cluster.root),
        "data_dir": str(world.cluster.data_dir),
        "socket_dir": str(world.cluster.socket_dir),
        "install_dir": str(world.cluster.install_dir),
        "port": int(world.cluster.port),
        "database": world.cluster.database,
    }
    before = len(receipt_ids(world.bootstrap))
    barrier = multiprocessing.Barrier(2)
    queue: Any = multiprocessing.Queue()
    payload = {
        "cluster": cluster_fields,
        "login": world.runtime_login,
        "admission": world.admission,
        "build": world.build,
        "logical": world.logical,
        "effect_id": effect_id,
        "attempt_id": attempt_id,
        "run_id": fixture["run_id"],
        "fiber_id": fixture["fiber_id"],
        "episode_id": fixture["episode_id"],
        "claim_owner": str(fixture["tool_step"].token["owner"]),
        "barrier": barrier,
        "mode": "fixed",
    }
    processes = [
        multiprocessing.Process(
            target=_child_entry, args=(dict(payload), queue), name=f"r1-02-child-{index}",
        )
        for index in range(2)
    ]
    for process in processes:
        process.start()
    results = []
    for _ in processes:
        results.append(queue.get(timeout=240))
    for process in processes:
        process.join(timeout=60)
    after = len(receipt_ids(world.bootstrap))
    check(all(result.get("ok") for result in results), f"fixed concurrency child failure {results}")
    values = [result["value"] for result in results]
    calls = sum(value["invoker_calls"] for value in values)
    step_ids = [
        document["step_execution_id"] for value in values for document in value["documents"]
    ]
    check(calls == 1, f"fixed concurrent execute calls {calls}")
    check(len(step_ids) == 1, f"fixed concurrent step ids {step_ids}")
    check(after == before + 1, f"fixed concurrent receipts {after} vs {before}")
    check(
        all(value["result_settlement"] == "withheld" for value in values),
        "fixed concurrent results are all withheld",
    )
    check(
        sum(1 for value in values if value["result"] == "responded_ok") >= 1,
        "fixed concurrent winner reports the committed result",
    )
    ordered = sorted(values, key=lambda value: value["committed"])
    winner = ordered[0]
    DEFECT["fixed_concurrent"] = {
        "processes": [
            {
                "pid": value["pid"],
                "invoker_calls": value["invoker_calls"],
                "documents": value["documents"],
                "result": value["result"],
                "result_settlement": value["result_settlement"],
                "result_replayed": value["result_replayed"],
                "result_debt": value["result_debt"],
                "receipts_seen_after_commit": value["receipts"],
                "transaction_status": value["transaction_status"],
                "started": value["started"],
                "finished": value["finished"],
                "committed": value["committed"],
            }
            for value in values
        ],
        "total_execute_calls": calls,
        "receipts_before": before,
        "receipts_after": after,
        "barrier_time_span_ms": round(
            (max(value["started"] for value in values)
             - min(value["started"] for value in values)) * 1000.0,
            3,
        ),
        "winner_pid": winner["pid"],
        "winner_rule": "earliest commit; exactly one process executed",
    }


# ---------------------------------------------------------------------------
# A1-A9
# ---------------------------------------------------------------------------


def audit_a1(world: LiveWorld) -> None:
    effect_id, attempt_id = fixture_effect(world)
    base = event_payload(
        attempt_id=attempt_id,
        effect_id=effect_id,
        fiber_id=world.fiber_id,
        episode_id=world.episode_id,
        run_id=world.run_id,
    )
    request = append_request(
        effect_id=effect_id,
        attempt_id=attempt_id,
        expected_seq=0,
        event_kind="harness.prepared",
        payload=prepared_payload(base),
    )
    try:
        response = append_event(world.runtime, request)
        world.runtime.commit()
    except Exception as exc:  # noqa: BLE001
        world.runtime.rollback()
        audit(
            "A1",
            "FAIL",
            f"harness_event_append(prepared) raised {type(exc).__name__}",
            sqlstate=sqlstate(exc),
            login=world.runtime_login,
            transaction_status=transaction_status(world.runtime),
        )
        return
    events = count_events(world.bootstrap, attempt_id)
    stream = count_stream(world.bootstrap, attempt_id)
    ok = (
        response.get("disposition") == "committed"
        and events == 1
        and stream == 1
        and transaction_status(world.runtime) == "IDLE"
    )
    audit(
        "A1",
        "PASS" if ok else "FAIL",
        f"disposition={response.get('disposition')} events={events} stream={stream}",
        login=world.runtime_login,
        transaction_status=transaction_status(world.runtime),
        entity_seq=response.get("entity_seq"),
        global_seq=response.get("global_seq"),
        events=events,
        stream_entries=stream,
        effect_id=effect_id,
        attempt_id=attempt_id,
    )
    A1_FIXTURE[0] = (effect_id, attempt_id)


A1_FIXTURE: list[tuple[str, str]] = [("", "")]


def audit_a2(world: LiveWorld) -> None:
    effect_id, attempt_id = A1_FIXTURE[0]
    if not attempt_id:
        audit("A2", "FAIL", "A1 fixture missing")
        return
    base = event_payload(
        attempt_id=attempt_id,
        effect_id=effect_id,
        fiber_id=world.fiber_id,
        episode_id=world.episode_id,
        run_id=world.run_id,
    )
    replay = append_event(
        world.runtime,
        append_request(
            effect_id=effect_id,
            attempt_id=attempt_id,
            expected_seq=0,
            event_kind="harness.prepared",
            payload=prepared_payload(base),
        ),
    )
    world.runtime.commit()
    changed = prepared_payload(base)
    changed["request_digest"] = "d" * 64
    conflict = append_event(
        world.runtime,
        append_request(
            effect_id=effect_id,
            attempt_id=attempt_id,
            expected_seq=0,
            event_kind="harness.prepared",
            payload=changed,
        ),
    )
    world.runtime.commit()
    events = count_events(world.bootstrap, attempt_id)
    ok = (
        replay.get("disposition") == "replay"
        and replay.get("entity_seq") == 1
        and conflict.get("disposition") == "conflict"
        and events == 1
    )
    audit(
        "A2",
        "PASS" if ok else "FAIL",
        f"replay={replay.get('disposition')}/{replay.get('reason')} "
        f"conflict={conflict.get('disposition')}/{conflict.get('reason')} events={events}",
        login=world.runtime_login,
        transaction_status=transaction_status(world.runtime),
        events=events,
        replay=replay,
        conflict=conflict,
    )


def audit_a3(world: LiveWorld) -> None:
    cases = {
        "prepared_only": ("harness.prepared",),
        "dispatched_only": ("harness.prepared", "harness.dispatched"),
        "settled": ("harness.prepared", "harness.dispatched", "harness.settled"),
        "unknown": ("harness.prepared", "harness.dispatched", "harness.unknown"),
    }
    observed: dict[str, Any] = {}
    ok = True
    for name, kinds in cases.items():
        effect_id, attempt_id = fixture_effect(world)
        base = event_payload(
            attempt_id=attempt_id,
            effect_id=effect_id,
            fiber_id=world.fiber_id,
            episode_id=world.episode_id,
            run_id=world.run_id,
        )
        seq = 0
        for kind in kinds:
            if kind == "harness.prepared":
                payload = prepared_payload(base)
            elif kind == "harness.dispatched":
                payload = dispatched_payload(base)
            elif kind == "harness.settled":
                payload = settled_payload(base, output_digest=DIGEST_A)
            else:
                payload = unknown_payload(base)
            response = append_event(
                world.runtime,
                append_request(
                    effect_id=effect_id,
                    attempt_id=attempt_id,
                    expected_seq=seq,
                    event_kind=kind,
                    payload=payload,
                ),
            )
            world.runtime.commit()
            if response.get("disposition") != "committed":
                ok = False
                observed[name] = {"error": response, "kind": kind}
                break
            seq += 1
        if name in observed and "error" in observed[name]:
            continue
        fold_raw = scalar(
            world.bootstrap,
            "SELECT v29_cordis.harness_attempt_fold(%s::uuid)",
            (attempt_id,),
        )
        fold = load_json_document(fold_raw)
        observed[name] = {
            "fold": {key: fold.get(key) for key in ("operation", "execution_state", "outcome", "cleanup_result", "last_entity_seq")},
            "events": count_events(world.bootstrap, attempt_id),
        }
    expected = {
        "prepared_only": ("prepared", None),
        "dispatched_only": ("dispatched", None),
        "settled": ("completed", "succeeded"),
        "unknown": ("unknown", "unknown"),
    }
    for name, (state, outcome) in expected.items():
        entry = observed.get(name, {})
        fold = entry.get("fold", {})
        if fold.get("execution_state") != state or fold.get("outcome") != outcome:
            ok = False
    audit(
        "A3",
        "PASS" if ok else "FAIL",
        "; ".join(
            f"{name}={entry.get('fold', {}).get('execution_state')}/{entry.get('fold', {}).get('outcome')}"
            for name, entry in observed.items()
        ),
        login=world.runtime_login,
        observed=observed,
    )


def audit_a4(world: LiveWorld) -> None:
    invoker = RecordingG5Invoker(
        world.runtime,
        admission_id=world.admission,
        build_id=world.build,
        logical_artifact_id=world.logical,
        budget=dict(DEFAULT_BUDGET),
    )
    before = len(receipt_ids(world.bootstrap))
    statuses: dict[str, str] = {}
    visible_inside = None
    try:
        invoker.invoke(b"r1-00-a4-rollback")
        statuses["after_execute"] = transaction_status(world.runtime)
        visible_inside = len(receipt_ids(world.bootstrap))
        world.runtime.rollback()
        statuses["after_rollback"] = transaction_status(world.runtime)
    except Exception as exc:  # noqa: BLE001
        world.runtime.rollback()
        audit(
            "A4",
            "FAIL",
            f"execute_step raised {type(exc).__name__}",
            sqlstate=sqlstate(exc),
            login=world.runtime_login,
            transaction_status=transaction_status(world.runtime),
        )
        return
    after = len(receipt_ids(world.bootstrap))
    ok = (
        before == after
        and visible_inside == before
        and statuses.get("after_execute") == "INTRANS"
        and statuses.get("after_rollback") == "IDLE"
        and len(invoker.documents) == 1
    )
    audit(
        "A4",
        "PASS" if ok else "FAIL",
        f"receipts {before}->{after} (uncommitted visible={visible_inside}) "
        f"tx {statuses.get('after_execute')}->{statuses.get('after_rollback')}",
        login=world.runtime_login,
        receipts_before=before,
        receipts_after=after,
        uncommitted_visible=visible_inside,
        transaction_status=statuses,
        step_execution_id=invoker.documents[0].get("step_execution_id") if invoker.documents else None,
    )


def _cas_request(
    world: LiveWorld,
    *,
    expected_revision: int,
    state_bytes: bytes,
    binding_digest: str = DIGEST_B,
) -> dict[str, Any]:
    digest = hashlib.sha256(b"v29.harness.state.v1\x00" + state_bytes).hexdigest()
    return {
        "v": 1,
        "operation": "compare_and_set",
        "episode_id": world.episode_id,
        "fiber_id": world.fiber_id,
        "episode_epoch": world.episode_epoch,
        "snapshot_binding_digest": binding_digest,
        "expected_revision": expected_revision,
        "state_bytes": base64.b64encode(state_bytes).decode("ascii"),
        "state_digest": digest,
    }


def cas_call(connection: Any, request: Mapping[str, Any]) -> dict[str, Any]:
    payload = canonical_json_bytes(dict(request))
    with connection.cursor() as cursor:
        cursor.execute("SELECT v29_cordis.harness_episode_snapshot_cas(%s::bytea)", (payload,))
        raw = cursor.fetchone()[0]
    return json.loads(bytes(raw).decode("utf-8"))


def snapshot_state(connection: Any, episode_id: str) -> dict[str, Any]:
    rows_ = read_rows(
        connection,
        "SELECT revision, state_digest, octet_length(state_bytes) FROM v29_cordis.episode_snapshots "
        "WHERE episode_id=%s::uuid",
        (episode_id,),
    )
    if not rows_:
        return {"exists": False}
    return {"exists": True, "revision": int(rows_[0][0]), "state_digest": rows_[0][1], "bytes": int(rows_[0][2])}


def audit_a7(world: LiveWorld) -> None:
    # 1) a successful CAS in the writer's own transaction commits.
    first = cas_call(world.runtime, _cas_request(world, expected_revision=0, state_bytes=b'{"step":1}'))
    world.runtime.commit()
    after_first = snapshot_state(world.bootstrap, world.episode_id)
    # 2) a conflicting CAS inside a transaction that also appended an event must
    #    roll the whole transaction back.
    effect_id, attempt_id = fixture_effect(world)
    base = event_payload(
        attempt_id=attempt_id,
        effect_id=effect_id,
        fiber_id=world.fiber_id,
        episode_id=world.episode_id,
        run_id=world.run_id,
    )
    appended = append_event(
        world.runtime,
        append_request(
            effect_id=effect_id,
            attempt_id=attempt_id,
            expected_seq=0,
            event_kind="harness.prepared",
            payload=prepared_payload(base),
        ),
    )
    conflicting = cas_call(world.runtime, _cas_request(world, expected_revision=0, state_bytes=b'{"step":2}'))
    rolled_back = False
    if conflicting.get("disposition") == "conflict":
        world.runtime.rollback()
        rolled_back = True
    else:
        world.runtime.rollback()
    after_conflict = snapshot_state(world.bootstrap, world.episode_id)
    events = count_events(world.bootstrap, attempt_id)
    stream = count_stream(world.bootstrap, attempt_id)
    ok = (
        first.get("disposition") == "ok"
        and first.get("revision") == 1
        and after_first.get("revision") == 1
        and appended.get("disposition") == "committed"
        and conflicting.get("disposition") == "conflict"
        and conflicting.get("reason") == "revision_conflict"
        and rolled_back
        and after_conflict.get("revision") == 1
        and events == 0
        and stream == 0
    )
    audit(
        "A7",
        "PASS" if ok else "FAIL",
        f"first={first.get('disposition')}/rev{first.get('revision')} "
        f"conflict={conflicting.get('disposition')}/{conflicting.get('reason')} "
        f"snapshot_rev={after_conflict.get('revision')} events={events} stream={stream}",
        login=world.runtime_login,
        transaction_status=transaction_status(world.runtime),
        first=first,
        conflicting=conflicting,
        snapshot_after_first=after_first,
        snapshot_after_conflict=after_conflict,
        events_after_rollback=events,
        stream_after_rollback=stream,
    )


def t1_prepare(world: LiveWorld) -> dict[str, Any]:
    """T1: write the unique prepared event and commit it before T2."""
    base = event_payload(
        attempt_id=world.attempt_id,
        effect_id=world.tool_step.effect_id,
        fiber_id=world.fiber_id,
        episode_id=world.episode_id,
        run_id=world.run_id,
        request_digest=hp.request_digest(world.request_bytes),
        input_digest=hp.input_digest(hp.decode_request(world.request_bytes)["call"]["input"]),
    )
    response = append_event(
        world.runtime,
        append_request(
            effect_id=world.tool_step.effect_id,
            attempt_id=world.attempt_id,
            expected_seq=0,
            event_kind="harness.prepared",
            payload=prepared_payload(base),
        ),
    )
    world.runtime.commit()
    check(response.get("disposition") == "committed", f"T1 prepared {response}")
    return response


def t2_attempt(world: LiveWorld, *, fail_stage: str | None = None, cas_revision: int = 0) -> dict[str, Any]:
    """One T2 transaction on the writer connection.

    ``fail_stage`` injects an exception after the named stage and rolls back;
    ``None`` runs the full A5 transaction and commits exactly once.
    """
    effect_id = world.tool_step.effect_id
    attempt_id = world.attempt_id
    base = event_payload(
        attempt_id=attempt_id,
        effect_id=effect_id,
        fiber_id=world.fiber_id,
        episode_id=world.episode_id,
        run_id=world.run_id,
        request_digest=hp.request_digest(world.request_bytes),
        input_digest=hp.input_digest(hp.decode_request(world.request_bytes)["call"]["input"]),
    )
    result: dict[str, Any] = {"fail_stage": fail_stage, "stages": [], "commits": 0, "rolled_back": False}
    invoker = RecordingG5Invoker(
        world.runtime,
        admission_id=world.admission,
        build_id=world.build,
        logical_artifact_id=world.logical,
        budget=dict(DEFAULT_BUDGET),
    )
    try:
        dispatched = append_event(
            world.runtime,
            append_request(
                effect_id=effect_id,
                attempt_id=attempt_id,
                expected_seq=1,
                event_kind="harness.dispatched",
                payload=dispatched_payload(base),
            ),
        )
        result["stages"].append(("dispatched", dispatched.get("disposition")))
        if dispatched.get("disposition") != "committed":
            raise Blocked(f"dispatched append {dispatched}")
        if fail_stage == "dispatched":
            raise RuntimeError("injected_after_dispatched")

        # Re-validate the claim in the same transaction (no commit/rollback).
        claim_row = fetch_rows(
            world.runtime,
            "SELECT status, attempt, fence, claim_owner FROM v29_cordis.effects WHERE effect_id=%s::uuid",
            (effect_id,),
        )[0]
        claim = {
            "status": claim_row[0],
            "attempt": int(claim_row[1]),
            "fence": int(claim_row[2]),
            "claim_owner": claim_row[3],
        }
        result["claim"] = claim
        if claim["status"] != "claimed" or claim["attempt"] != 1 or claim["fence"] != 1:
            raise Blocked(f"claim changed inside T2: {claim}")

        output = invoker.invoke(world.request_bytes)
        result["stages"].append(("execute_step", "ok"))
        if fail_stage == "execute":
            raise RuntimeError("injected_after_execute")
        response_bytes = output
        response = hp.decode_response(response_bytes, kind="dispatch", output_budget=DEFAULT_BUDGET["output_bytes"])
        if response.get("disposition") != "ok":
            raise Blocked(f"G5 response not ok: {response}")
        value = decode_tool_output(TOOL_KEY, response["output"])
        execution = ExecutionResult("responded_ok", value=dict(value), cleanup="complete")
        result["response_digest"] = hp.response_digest(response_bytes)
        result["output_digest"] = hp.output_digest(response["output"])
        result["step_execution_id"] = invoker.documents[-1].get("step_execution_id")

        cas = cas_call(world.runtime, _cas_request(world, expected_revision=cas_revision, state_bytes=b'{"step":2}'))
        result["cas"] = cas
        if fail_stage == "cas":
            if cas.get("disposition") != "conflict":
                raise RuntimeError(f"expected CAS conflict, got {cas}")
            raise RuntimeError("injected_cas_conflict")
        if cas.get("disposition") != "ok":
            raise Blocked(f"episode CAS {cas}")
        result["stages"].append(("cas", cas.get("disposition")))

        envelope = settlement_envelope(world.tool_step, execution)
        envelope_bytes = canonical_json_bytes(envelope)
        with world.runtime.cursor() as cursor:
            cursor.execute(
                "SELECT v29_cordis.advance_v2(%s::uuid, %s::bytea)",
                (effect_id, envelope_bytes),
            )
            settle_response = json.loads(bytes(cursor.fetchone()[0]).decode("utf-8"))
        result["settlement"] = settle_response
        if settle_response.get("disposition") != "committed":
            raise Blocked(f"advance_v2 settlement {settle_response}")
        result["stages"].append(("advance_v2", settle_response.get("disposition")))
        if fail_stage == "advance":
            raise RuntimeError("injected_after_advance")

        outcome_digest = fetch_rows(
            world.runtime,
            "SELECT outcome_digest FROM v29_cordis.effects WHERE effect_id=%s::uuid",
            (effect_id,),
        )[0][0]
        settled = append_event(
            world.runtime,
            append_request(
                effect_id=effect_id,
                attempt_id=attempt_id,
                expected_seq=2,
                event_kind="harness.settled",
                payload=settled_payload(
                    base,
                    outcome="succeeded",
                    step_execution_id=result["step_execution_id"],
                    response_digest=result["response_digest"],
                    output_digest=result["output_digest"],
                    receipt_digest=outcome_digest,
                ),
            ),
        )
        result["terminal"] = settled
        if settled.get("disposition") != "committed":
            raise Blocked(f"terminal append {settled}")
        result["stages"].append(("settled", settled.get("disposition")))
        if fail_stage == "terminal":
            raise RuntimeError("injected_after_terminal")

        world.runtime.commit()
        result["commits"] = 1
    except BaseException as exc:  # noqa: BLE001 - every T2 failure rolls back
        world.runtime.rollback()
        result["rolled_back"] = True
        result["error"] = f"{type(exc).__name__}: {exc}"
        result["sqlstate"] = sqlstate(exc)
    return result


def audit_a6(world: LiveWorld) -> None:
    before_events = count_events(world.bootstrap, world.attempt_id)
    before_stream = count_stream(world.bootstrap, world.attempt_id)
    before_receipts = len(receipt_ids(world.bootstrap))
    cases: dict[str, Any] = {}
    ok = True
    for stage in ("dispatched", "execute", "cas", "advance", "terminal"):
        revision = 0 if stage == "cas" else 1
        outcome = t2_attempt(world, fail_stage=stage, cas_revision=revision)
        state = effect_state(world.bootstrap, world.tool_step.effect_id)
        events = count_events(world.bootstrap, world.attempt_id)
        stream = count_stream(world.bootstrap, world.attempt_id)
        receipts = len(receipt_ids(world.bootstrap))
        cases[stage] = {
            "error": outcome.get("error"),
            "sqlstate": outcome.get("sqlstate"),
            "stages": outcome.get("stages"),
            "rolled_back": outcome.get("rolled_back"),
            "events": events,
            "stream": stream,
            "receipts": receipts,
            "effect_status": state["status"],
            "transaction_status": transaction_status(world.runtime),
        }
        if (
            not outcome.get("rolled_back")
            or events != before_events
            or stream != before_stream
            or receipts != before_receipts
            or state["status"] != "claimed"
        ):
            ok = False
    audit(
        "A6",
        "PASS" if ok else "FAIL",
        f"stages={len(cases)} residual_events=0 residual_stream=0 residual_receipts=0 prepared_kept="
        f"{before_events}",
        login=world.runtime_login,
        cases=cases,
        prepared_events=before_events,
        prepared_stream=before_stream,
    )


def audit_a5(world: LiveWorld) -> None:
    receipts_before = len(receipt_ids(world.bootstrap))
    events_before = count_events(world.bootstrap, world.attempt_id)
    stream_before = count_stream(world.bootstrap, world.attempt_id)
    outcome = t2_attempt(world, fail_stage=None, cas_revision=1)
    state = effect_state(world.bootstrap, world.tool_step.effect_id)
    receipts = receipt_ids(world.bootstrap)
    events = count_events(world.bootstrap, world.attempt_id)
    stream = count_stream(world.bootstrap, world.attempt_id)
    kinds = [
        row[0]
        for row in rows(
            world.bootstrap,
            "SELECT event_kind FROM v29_cordis.events WHERE entity_type='harness_attempt' "
            "AND entity_id=%s ORDER BY entity_seq",
            (world.attempt_id,),
        )
    ]
    seqs = [
        int(row[0])
        for row in rows(
            world.bootstrap,
            "SELECT entity_seq FROM v29_cordis.events WHERE entity_type='harness_attempt' "
            "AND entity_id=%s ORDER BY entity_seq",
            (world.attempt_id,),
        )
    ]
    producer_next = read_rows(
        world.bootstrap,
        "SELECT next_seq FROM v29_cordis.run_stream_producers WHERE producer_id=%s",
        (f"harness:{world.attempt_id}",),
    )
    ok = (
        outcome.get("commits") == 1
        and not outcome.get("rolled_back")
        and state["status"] == "succeeded"
        and state["settled"]
        and state["outcome_digest"] is not None
        and len(receipts) == receipts_before + 1
        and events == events_before + 2
        and stream == stream_before + 2
        and seqs == [1, 2, 3]
        and kinds == ["harness.prepared", "harness.dispatched", "harness.settled"]
        and producer_next
        and int(producer_next[0][0]) == 4
    )
    audit(
        "A5",
        "PASS" if ok else "FAIL",
        f"commits={outcome.get('commits')} effect={state['status']} receipts+={len(receipts) - receipts_before} "
        f"events+={events - events_before} stream+={stream - stream_before} seq={seqs}",
        login=world.runtime_login,
        transaction_status=transaction_status(world.runtime),
        stages=outcome.get("stages"),
        commit_count=outcome.get("commits"),
        settlement=outcome.get("settlement"),
        effect=state,
        receipts=len(receipts),
        events=events,
        stream=stream,
        event_kinds=kinds,
        entity_seqs=seqs,
        producer_next_seq=None if not producer_next else int(producer_next[0][0]),
        step_execution_id=outcome.get("step_execution_id"),
        output_digest=outcome.get("output_digest"),
        response_digest=outcome.get("response_digest"),
        error=outcome.get("error"),
        sqlstate=outcome.get("sqlstate"),
    )



def audit_a9(world: LiveWorld) -> None:
    if AUDIT.get("A5", {}).get("status") != "PASS":
        audit("A9", "FAIL", "A5 did not commit a terminal effect; replay binding unavailable")
        return
    effect_id = world.tool_step.effect_id
    readable = read_rows(
        world.runtime,
        "SELECT status, outcome, outcome_digest FROM v29_cordis.effects WHERE effect_id=%s::uuid",
        (effect_id,),
    )
    if not readable:
        audit("A9", "FAIL", "v29_runtime cannot read effects.outcome")
        return
    status, outcome, outcome_digest = readable[0]
    terminal = read_rows(
        world.bootstrap,
        "SELECT payload FROM v29_cordis.events WHERE entity_type='harness_attempt' "
        "AND entity_id=%s AND event_kind='harness.settled' ORDER BY entity_seq DESC LIMIT 1",
        (world.attempt_id,),
    )
    if not terminal:
        audit("A9", "FAIL", "terminal settled event missing")
        return
    terminal_payload = load_json_document(terminal[0][0])
    result_mapping = (outcome or {}).get("body", {}).get("result")
    recomputed_digest = None
    canonical_roundtrip = None
    if isinstance(result_mapping, Mapping):
        encoded = canonical_json_bytes(dict(result_mapping))
        canonical_roundtrip = encoded == OK_OUTPUT
        recomputed_digest = hp.output_digest(encoded)
    recomputed_outcome_digest = (
        hashlib.sha256(canonical_json_bytes(dict(outcome))).hexdigest() if isinstance(outcome, Mapping) else None
    )
    terminal_digest = terminal_payload.get("output_digest")
    ok = (
        status == "succeeded"
        and isinstance(result_mapping, Mapping)
        and result_mapping.get("output") == {"value": 1}
        and canonical_roundtrip is True
        and recomputed_digest == terminal_digest
        and recomputed_outcome_digest == outcome_digest
    )
    audit(
        "A9",
        "PASS" if ok else "FAIL",
        f"readable={status} canonical_roundtrip={canonical_roundtrip} "
        f"output_digest_match={recomputed_digest == terminal_digest} "
        f"outcome_digest_match={recomputed_outcome_digest == outcome_digest}",
        login=world.runtime_login,
        effect_status=status,
        outcome_body_result=result_mapping,
        terminal_output_digest=terminal_digest,
        recomputed_output_digest=recomputed_digest,
        effect_outcome_digest=outcome_digest,
        recomputed_outcome_digest=recomputed_outcome_digest,
        note=(
            "effects.outcome carries the settlement envelope; for the frozen S1 tool "
            "contract (canonical JSON object output) body.result re-encodes to the exact "
            "guest output bytes, so output_digest binds. Raw output bytes are not stored "
            "in effects.outcome; a non-canonical guest output would need replay_unavailable."
        ),
    )


def audit_a8(world: LiveWorld) -> None:
    # Nested acquisition in one transaction is evidenced by A5/A6; repeat the
    # nesting explicitly and record the lock-wait serialization across two
    # connections (55P03 on timeout is a wait, never 40P01 self-deadlock).
    effect_id, attempt_id = fixture_effect(world)
    base = event_payload(
        attempt_id=attempt_id,
        effect_id=effect_id,
        fiber_id=world.fiber_id,
        episode_id=world.episode_id,
        run_id=world.run_id,
    )
    t0 = time.monotonic()
    nested_dispatched = append_event(
        world.runtime,
        append_request(
            effect_id=effect_id,
            attempt_id=attempt_id,
            expected_seq=0,
            event_kind="harness.prepared",
            payload=prepared_payload(base),
        ),
    )
    prepared_ms = (time.monotonic() - t0) * 1000.0
    t1 = time.monotonic()
    # The same xact lock is taken again by harness_event_append for the next
    # event in the same transaction; a self-deadlock would surface as 40P01.
    second = append_event(
        world.runtime,
        append_request(
            effect_id=effect_id,
            attempt_id=attempt_id,
            expected_seq=1,
            event_kind="harness.dispatched",
            payload=dispatched_payload(base),
        ),
    )
    dispatched_ms = (time.monotonic() - t1) * 1000.0
    world.runtime.commit()

    # Two-connection probe: holder takes (24,1) for its transaction; the waiter
    # must block (lock_timeout -> 55P03), and must proceed after the holder
    # rolls back.
    holder_effect, holder_attempt = fixture_effect(world)
    holder_base = event_payload(
        attempt_id=holder_attempt,
        effect_id=holder_effect,
        fiber_id=world.fiber_id,
        episode_id=world.episode_id,
        run_id=world.run_id,
    )
    waiter = world.cluster.connect(login=world.runtime_login)
    blocked_sqlstate = None
    try:
        with world.runtime.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_xact_lock(24,1)")
        with waiter.cursor() as cursor:
            cursor.execute("SET LOCAL lock_timeout = '750ms'")
            try:
                cursor.execute(
                    "SELECT v29_cordis.harness_event_append(%s::bytea)",
                    (
                        canonical_json_bytes(
                            append_request(
                                effect_id=holder_effect,
                                attempt_id=holder_attempt,
                                expected_seq=0,
                                event_kind="harness.prepared",
                                payload=prepared_payload(holder_base),
                            )
                        ),
                    ),
                )
                blocked_sqlstate = "not_blocked"
            except Exception as exc:  # noqa: BLE001 - the block is the evidence
                blocked_sqlstate = sqlstate(exc)
        world.runtime.rollback()
        wait_state = transaction_status(waiter)
        waiter.rollback()
        retried = append_event(
            waiter,
            append_request(
                effect_id=holder_effect,
                attempt_id=holder_attempt,
                expected_seq=0,
                event_kind="harness.prepared",
                payload=prepared_payload(holder_base),
            ),
        )
        waiter.commit()
    finally:
        waiter.close()
    ok = (
        nested_dispatched.get("disposition") == "committed"
        and second.get("disposition") == "committed"
        and blocked_sqlstate == "55P03"
        and retried.get("disposition") == "committed"
    )
    audit(
        "A8",
        "PASS" if ok else "FAIL",
        f"nested={nested_dispatched.get('disposition')},{second.get('disposition')} "
        f"waiter={blocked_sqlstate} retry={retried.get('disposition')}",
        login=world.runtime_login,
        nested_prepared_ms=round(prepared_ms, 3),
        nested_dispatched_ms=round(dispatched_ms, 3),
        waiter_sqlstate=blocked_sqlstate,
        waiter_transaction_status=wait_state,
        retry_disposition=retried.get("disposition"),
        deadlock_sqlstate="40P01 never observed",
    )


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------


def write_evidence(expect: str, status: str, exit_code: int, extra: Mapping[str, Any] | None = None) -> Path:
    stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    folder = EVIDENCE_ROOT / f"run-{stamp}-{uuid.uuid4().hex[:8]}"
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    document = {
        "schema": "v29-g5h-r1-00-evidence-v1",
        "generated_at": stamp,
        "expect": expect,
        "status": status,
        "exit_code": exit_code,
        "cases": CASES,
        "defect": DEFECT,
        "audit": AUDIT,
        "records": RECORDS,
        "extra": dict(extra or {}),
    }
    (folder / "evidence.json").write_text(json.dumps(document, indent=2, default=str), encoding="utf-8")
    os.chmod(folder / "evidence.json", 0o600)
    lines = [f"status={status} expect={expect} exit={exit_code} cases={CASES}"]
    for item in sorted(AUDIT):
        lines.append(f"{item} {AUDIT[item]['status']} {AUDIT[item]['detail']}")
    if "sequential" in DEFECT:
        seq = DEFECT["sequential"]
        if seq.get("not_reproducible"):
            lines.append(
                "defect.sequential not_reproducible reason=%s first=%s second=%s "
                "invoker_calls=%s receipts=%s->%s"
                % (
                    seq.get("reason"),
                    seq["first"]["disposition"],
                    seq["second"]["disposition"],
                    seq["invoker_calls"],
                    seq["receipts_after_first"],
                    seq["receipts_after_second"],
                )
            )
        else:
            lines.append(
                "defect.sequential invoker_calls=%s receipts=%s->%s steps=%s"
                % (
                    seq["invoker_calls"],
                    seq["receipts_after_first"],
                    seq["receipts_after_second"],
                    [doc.get("step_execution_id") for doc in seq["documents"]],
                )
            )
    if "concurrent" in DEFECT:
        conc = DEFECT["concurrent"]
        lines.append(
            "defect.concurrent execute_calls=%s receipts=%s->%s winner_pid=%s"
            % (conc["total_execute_calls"], conc["receipts_before"], conc["receipts_after"], conc["winner_pid"])
        )
    if "fixed_sequential" in DEFECT:
        fixed = DEFECT["fixed_sequential"]
        lines.append(
            "fixed.sequential invoker_calls=%s execute_calls=%s commits=%s "
            "receipts=%s->%s events=%s effect=%s"
            % (
                fixed["invoker_calls"],
                fixed["execute_calls"],
                fixed["commits"],
                fixed["receipts_after_first"],
                fixed["receipts_after_second"],
                fixed["events"],
                fixed["effect_status"],
            )
        )
    if "fixed_concurrent" in DEFECT:
        conc = DEFECT["fixed_concurrent"]
        lines.append(
            "fixed.concurrent execute_calls=%s receipts=%s->%s winner_pid=%s"
            % (conc["total_execute_calls"], conc["receipts_before"],
               conc["receipts_after"], conc["winner_pid"])
        )
    (folder / "summary.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    os.chmod(folder / "summary.txt", 0o600)
    return folder


def run(expect: str) -> int:
    global CASES
    CASES = 0
    world: LiveWorld | None = None
    exit_code = 0
    status = "PASS"
    blocked_reason: dict[str, Any] = {}
    try:
        try:
            world = build_world()
        except LiveUnavailable as exc:
            print(f"[BLOCKED] live environment unavailable: {exc}", file=sys.stderr)
            blocked_reason = {"blocked": str(exc)}
            status = "BLOCKED"
            exit_code = LIVE_UNAVAILABLE_EXIT
            return exit_code
        note(
            "LIVE",
            "PASS",
            f"cluster={world.cluster.database} login={world.runtime_login} "
            f"build={world.build} receipts={len(receipt_ids(world.bootstrap))}",
            host_library=world.host_library,
            host_library_digest=world.host_library_digest,
            component_digest=world.component_digest,
            cwasm_digest=world.cwasm_digest,
            server="18.4",
        )
        if expect == "fixed":
            sequential_fixed(world)
            concurrency_fixed(world)
            world.attempt_id = ha.derive_attempt_id(world.tool_step.effect_id, 1, 1)
            world.request_bytes = world_request_bytes(world)
            if DEFECT["fixed_sequential"]["invoker_calls"] != 1:
                print(
                    f"[FAILED] fixed sequential invoker calls "
                    f"{DEFECT['fixed_sequential']['invoker_calls']} != 1",
                    file=sys.stderr,
                )
                status = "FAILED"
                exit_code = FAILED_EXIT
            if DEFECT["fixed_concurrent"]["total_execute_calls"] != 1:
                print(
                    f"[FAILED] fixed concurrent execute count "
                    f"{DEFECT['fixed_concurrent']['total_execute_calls']} != 1",
                    file=sys.stderr,
                )
                status = "FAILED"
                exit_code = FAILED_EXIT
        else:
            sequential_defect(world, expect)
            if DEFECT["sequential"].get("not_reproducible"):
                print(
                    "[fixed] default HarnessGateway is admission-gated; the historical "
                    "duplicate-execution defect is not reproducible on this tree",
                    file=sys.stderr,
                )
                print(
                    "[fixed] historical R1-00 evidence: "
                    "docs/reviews/v29-g5h-r1-00-transaction-audit.md",
                    file=sys.stderr,
                )
                status = "FAILED"
                exit_code = FAILED_EXIT
            elif DEFECT["sequential"]["invoker_calls"] != 2:
                print(
                    f"[FAILED] sequential defect count "
                    f"{DEFECT['sequential']['invoker_calls']} != 2",
                    file=sys.stderr,
                )
                status = "FAILED"
                exit_code = FAILED_EXIT
            if not DEFECT["sequential"].get("not_reproducible"):
                concurrency_defect(world)
                if DEFECT["concurrent"]["total_execute_calls"] != 2:
                    print(
                        f"[FAILED] concurrent execute count "
                        f"{DEFECT['concurrent']['total_execute_calls']} != 2",
                        file=sys.stderr,
                    )
                    status = "FAILED"
                    exit_code = FAILED_EXIT
        if exit_code == 0:
            t1_prepare(world)
            audit_a1(world)
            audit_a2(world)
            audit_a3(world)
            audit_a4(world)
            audit_a7(world)
            audit_a6(world)
            audit_a5(world)
            audit_a9(world)
            audit_a8(world)
    except Blocked as exc:
        print(f"[BLOCKED] {exc}", file=sys.stderr)
        blocked_reason = {"blocked": str(exc)}
        status = "BLOCKED"
        exit_code = BLOCKED_EXIT
    except Exception as exc:  # noqa: BLE001 - gate failure keeps the evidence
        traceback.print_exc()
        print(f"[FAILED] {type(exc).__name__}: {exc}", file=sys.stderr)
        blocked_reason = {"exception": f"{type(exc).__name__}: {exc}", "sqlstate": sqlstate(exc)}
        status = "FAILED"
        exit_code = FAILED_EXIT if exit_code == 0 else exit_code
    failed = [item for item in sorted(AUDIT) if AUDIT[item]["status"] != "PASS"]
    missing_items = [
        item for item in ("A1", "A2", "A3", "A4", "A5", "A6", "A7", "A8", "A9") if item not in AUDIT
    ]
    if failed and exit_code == 0:
        print(f"[BLOCKED] audited primitives missing: {failed}", file=sys.stderr)
        blocked_reason = {"missing": failed}
        status = "BLOCKED"
        exit_code = BLOCKED_EXIT
    elif missing_items and exit_code == 0:
        print(f"[FAILED] audit items not executed: {missing_items}", file=sys.stderr)
        blocked_reason = {"not_executed": missing_items}
        status = "FAILED"
        exit_code = FAILED_EXIT
    world_meta: dict[str, Any] = {
        "cluster": None if world is None or world.cluster is None else world.cluster.database,
        "runtime_login": None if world is None else world.runtime_login,
        "host_library": None if world is None else world.host_library,
        "host_library_digest": None if world is None else world.host_library_digest,
        "component_digest": None if world is None else world.component_digest,
        "cwasm_digest": None if world is None else world.cwasm_digest,
        "provisioning": None if world is None else world.provisioning,
        "run_id": None if world is None else world.run_id,
        "episode_id": None if world is None else world.episode_id,
        "episode_epoch": None if world is None else world.episode_epoch,
        "attempt_id": None if world is None else world.attempt_id,
        "helper": None if world is None else world.helper,
        "tool_effect_id": None if world is None or world.tool_step is None else world.tool_step.effect_id,
    }
    evidence_folder = write_evidence(
        expect,
        status,
        exit_code,
        {"world": world_meta, **blocked_reason},
    )
    if world is not None:
        world.close()
    print(
        f"[{status.lower()}] v29 g5h r1-00 transaction audit; cases={CASES}; "
        f"a1-a9={ {key: AUDIT[key]['status'] for key in sorted(AUDIT)} }; evidence={evidence_folder}"
    )
    return exit_code


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="V29 G5H-R1 R1-00 transaction audit gate")
    parser.add_argument("--expect", choices=("defect", "fixed"), default="defect")
    arguments = parser.parse_args(argv)
    return run(arguments.expect)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except SystemExit:
        raise
    except BaseException as exc:  # noqa: BLE001 - top-level gate failure
        print(f"[failed] v29 g5h r1-00 audit crashed: {type(exc).__name__}: {exc}", file=sys.stderr)
        raise
