#!/usr/bin/env python3
"""V29 G5H-R1 R1-03: real PostgreSQL + real G5 dispatch live gate.

This gate is the R1-03 proof that the R1-01 admission layer (T1) and the R1-02
single-transaction executor (T2) behave correctly against a disposable
PostgreSQL 18.4 scratch cluster with the real pinned ``pgagent_wasm`` extension
and real ``pgagent_wasm.execute_step(bytea)`` calls.  It covers the R1-01 .. R1-18
matrix from ``docs/plans/v29-g5h-r1-dispatch-idempotency-2026-12-27.md`` section
6.  Nothing here is a fake executor: every admitted attempt runs the real G5
entry point, and every case cross-checks the *actual* ``execute_step`` call count
(:attr:`G5Invoker.execute_calls` and :attr:`G5DispatchTransaction.execute_calls`)
against committed ``pgagent_wasm.step_receipts`` rows and the
``step_execution_id`` reported by G5.

Case matrix (task-level restatement of plan section 6):

* R1-01 first dispatch: fresh, one execute, one settlement, event seq 1/2/3.
* R1-02 sequential repeat: second send replays, execute count unchanged.
* R1-03 2/8-process concurrency: exactly one fresh winner, total execute == 1,
  one receipt; barrier/winner timeline recorded.
* R1-04 same grant with a different attempt id / request_digest: conflict or
  refused, zero execution.
* R1-05 re-claimed effect with the old token: stale, zero execution.
* R1-06 missing frozen target / non-dispatch kind / non-s1: refused, zero
  execution.
* R1-07 corrupt fold / cross identity: integrity_error or refused, zero
  execution.
* R1-08 prepared-only / dispatched-only: pending / unknown, withheld, zero
  execution.
* R1-09 terminal succeeded replay: exact ``effects.outcome`` value plus
  ``output_digest`` binding, zero execution.
* R1-10 terminal failed / not_sent replay: error/status from committed facts,
  zero execution.
* R1-11 reader without ``effects`` SELECT: replay_unavailable, no synthesis.
* R1-12 event replay: no second event/stream row.
* R1-13 event conflict: no write.
* R1-14 T2 success: one commit, one receipt, one settlement, event seq 1/2/3,
  contract stream rows.
* R1-15 T2 stage failures: rollback, no receipt/settlement/terminal/stream
  residue, prepared kept, no second execute.
* R1-16 ACK loss: exception after T2 commit, retry replays, execute not
  increased.
* R1-17 crash: child process ``os._exit`` after execute and before commit;
  parent proves receipt=0/settlement=0/terminal=0/prepared=1, retry is pending
  with zero execute, and a re-claim makes a new attempt execute exactly once.
* R1-18 cross lane: the eight committed fixture lanes
  (``c17-normal``/``invalid_response``/``trap``/``denied``/``timeout``/
  ``unknown``, ``rust-normal``, ``moonbit-normal``) built from committed sources
  by the controlled build entry
  ``v29/tests/fixtures/harness_dispatch/build.py`` and locked by
  ``v29/tests/fixtures/harness_dispatch/manifest.json``.  The three normal lanes
  must be a real ``succeeded`` S1 business dispatch (canonical JSON output
  accepted by the Host decoder, exact replay) and every failure lane must be the
  real G5 authority semantics named by its manifest entry.  A lane whose build,
  digest or admission is unavailable is BLOCKED; no fake, renamed or
  scratch-only lane is ever substituted.

Write scope: this file only.  Reuses the existing
``v29/tests/test_g5_executor_budget.py`` / ``test_g5_executor_registry.py``
helpers and the pinned G5 host extension library.  Lane components come
exclusively from the committed fixture build entry above; no historical
scratch lane component is read.  The only scratch
provisioning this gate performs is the additive function ACL from the R1-00
audit (``GRANT EXECUTE ON FUNCTION pgagent_wasm.execute_step(bytea) TO
v29_runtime``) plus a scratch reader login for R1-11; no SQL file, migration,
runtime module, or binary is added or modified.

Run with:

    uv run --frozen python v29/tests/test_harness_dispatch_live.py
    uv run --frozen python v29/tests/test_harness_dispatch_live.py --case R1-01,R1-03

The default runs the complete matrix.  ``--case`` is a debugging selector only
and never changes the default.

Exit codes:

* ``0`` PASS: every case PASS;
* ``1`` FAIL: at least one case failed a live assertion;
* ``2`` BLOCKED: the live environment or a required fixture is unavailable
  (never substituted with a fake executor).

Raw evidence is written under the ignored ``v29/.scratch/r1-fix-02/<run-id>/``
tree, together with the fixture build artifacts of that run.
"""
from __future__ import annotations

import argparse
import base64
import importlib.util
import json
import multiprocessing
import os
import subprocess
import sys
import time
import traceback
import uuid
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Callable, Mapping, Sequence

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
from v29.runtime.cordis_sql_driver import CordisSqlDriver  # noqa: E402
from v29.runtime.gateway import (  # noqa: E402
    ExecutionResult,
    FakeProviderGateway,
    GatewayDispatch,
)
from v29.runtime.session import SessionAPI  # noqa: E402
from v29.runtime.worker import settlement_envelope  # noqa: E402

EVIDENCE_ROOT = ROOT / "v29" / ".scratch" / "r1-fix-02"
# R1-18 lane assets come exclusively from the committed fixture tree through its
# controlled build entry; this gate never scans a historical scratch lane tree.
FIXTURE_ROOT = ROOT / "v29" / "tests" / "fixtures" / "harness_dispatch"
FIXTURE_BUILD = FIXTURE_ROOT / "build.py"
FIXTURE_MANIFEST = FIXTURE_ROOT / "manifest.json"
EXPECTED_LANE_IDS = (
    "c17-normal",
    "c17-invalid_response",
    "c17-trap",
    "c17-denied",
    "c17-timeout",
    "c17-unknown",
    "rust-normal",
    "moonbit-normal",
)
# G5 host extension library candidates.  This is the pinned *host library*
# binary the real ``execute_step`` entry point loads; it is environment
# provisioning, never a lane component.  ``budget.ensure_library()`` cannot
# rebuild it on this host (offline cargo registry), so the local staging copy of
# the pinned G5 package is listed as a fallback.
HOST_LIBRARY_CANDIDATES = (
    budget.TARGET / "release" / "libpgagent_wasm.dylib",
    ROOT / "v29" / ".scratch" / "h2a-harness-guests" / "c17" / "bin" / "libpgagent_wasm.dylib",  # G5 host library staging copy
    budget.PACKAGE
    / "Users/wxl/Projects/pgembed/src/pgembed/pginstall/lib/postgresql/pgagent_wasm.dylib",
)
# The timeout lane cancels a spinning guest with ``statement_timeout``; G5's
# epoch ticker observes QueryCancelPending and raises SQLSTATE 57014 before any
# receipt.  200 ms is one order of magnitude below the 1e9 fuel ceiling of this
# guest, so fuel exhaustion cannot win the race.
LANE_TIMEOUT_MS = 200
FIXTURE_RUN_ID = ""

OK_OUTPUT = canonical_json_bytes({"status": "ok", "output": {"value": 1}, "usage": None})
OK_RESPONSE = hp.encode_response({"v": 1, "disposition": "ok", "output": OK_OUTPUT})
GARBAGE_RESPONSE = b"\xff"
DEFAULT_BUDGET = {
    "depth": 1,
    "fuel": 1_000_000,
    "input_bytes": 1_048_576,
    "memory_bytes": 1_048_576,
    "output_bytes": 1_048_576,
    "table_elements": 64,
}
# C17/Rust/MoonBit lane guests need more guest memory than the S1 tool budget
# (C17 uses ~2.1 MiB); the frozen ceilings still bound this budget.
LANE_BUDGET = {
    "depth": 1,
    "fuel": 1_000_000_000,
    "input_bytes": 1_048_576,
    "memory_bytes": 16_777_216,
    "output_bytes": 1_048_576,
    "table_elements": 1_024,
}
TOOL_KEY = "slot:tools:main"
DIGEST_A = "a" * 64
DIGEST_B = "b" * 64
DIGEST_C = "c" * 64
DIGEST_D = "d" * 64
DIGEST_E = "e" * 64

FAILED_EXIT = 1
BLOCKED_EXIT = 2

CASES: list[dict[str, Any]] = []
RESULTS: dict[str, dict[str, Any]] = {}
LAST: dict[str, Any] = {}
WORLD: "World | None" = None


# ---------------------------------------------------------------------------
# errors / recording
# ---------------------------------------------------------------------------


class LiveUnavailable(Exception):
    """The real scratch PostgreSQL + real G5 environment is not usable."""


class Blocked(Exception):
    """A required live fixture is missing; the case is BLOCKED, not faked."""

    def __init__(self, reason: str, metrics: Mapping[str, Any] | None = None) -> None:
        self.metrics = dict(metrics or {})
        super().__init__(reason)


def check(condition: bool, label: str) -> None:
    if not condition:
        raise AssertionError(label)


def block(reason: str) -> None:
    raise Blocked(reason)


def note(item: str, status: str, detail: str, **extra: Any) -> None:
    RESULTS.setdefault(item, {}).update(
        {"item": item, "status": status, "detail": detail, **extra}
    )
    print(f"[{status.lower()}] {item} {detail}")


# ---------------------------------------------------------------------------
# small SQL helpers
# ---------------------------------------------------------------------------


def sqlstate(exc: BaseException) -> str | None:
    code = getattr(exc, "pgcode", None)
    return str(code) if code else None


def transaction_status(connection: Any) -> str:
    status = int(connection.info.transaction_status)
    return {0: "IDLE", 1: "ACTIVE", 2: "INTRANS", 3: "INERROR", 4: "UNKNOWN"}.get(
        status, f"STATUS_{status}"
    )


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


def json_document(value: Any) -> Any:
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


def count_events(connection: Any, attempt_id: str) -> int:
    return int(
        scalar(
            connection,
            "SELECT count(*) FROM v29_cordis.events "
            "WHERE entity_type='harness_attempt' AND entity_id=%s::uuid",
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


def count_effect_events(connection: Any, effect_id: str) -> int:
    return int(
        scalar(
            connection,
            "SELECT count(*) FROM v29_cordis.events "
            "WHERE entity_type='harness_attempt' "
            "AND payload->>'effect_id'=%s",
            (str(effect_id),),
        )
    )


def event_rows(connection: Any, attempt_id: str) -> list[dict[str, Any]]:
    result = []
    for seq, kind, payload in rows(
        connection,
        "SELECT entity_seq, event_kind, payload FROM v29_cordis.events "
        "WHERE entity_type='harness_attempt' AND entity_id=%s::uuid ORDER BY entity_seq",
        (attempt_id,),
    ):
        result.append(
            {"seq": int(seq), "kind": kind, "payload": json_document(payload)}
        )
    return result


def receipt_ids(connection: Any) -> list[str]:
    return [
        row[0]
        for row in rows(
            connection,
            "SELECT step_execution_id::text FROM pgagent_wasm.step_receipts "
            "ORDER BY step_execution_id",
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
        "outcome": json_document(row[4]) if row[4] is not None else None,
        "outcome_digest": row[5],
        "settled": bool(row[6]),
    }


def stream_producer_next(connection: Any, attempt_id: str) -> int | None:
    row = rows(
        connection,
        "SELECT next_seq FROM v29_cordis.run_stream_producers WHERE producer_id=%s",
        (f"harness:{attempt_id}",),
    )
    return None if not row else int(row[0][0])


def terminal_event(connection: Any, attempt_id: str) -> dict[str, Any] | None:
    payloads = [
        row
        for row in event_rows(connection, attempt_id)
        if row["kind"] in (hc.SETTLED_EVENT, hc.UNKNOWN_EVENT)
    ]
    return payloads[-1] if payloads else None


# ---------------------------------------------------------------------------
# gateway instrumentation (real G5 SQL, no fake executor)
# ---------------------------------------------------------------------------


class RecordingInvoker(hg.G5Invoker):
    """Real ``G5Invoker`` that keeps the parsed public document.

    ``G5Invoker.invoke`` already calls ``self._parse_public_result``; overriding
    that hook records the real ``execute_step`` response (including
    ``step_execution_id``) without replacing the SQL call.  This is evidence
    instrumentation, not a fake executor.  ``execute_calls`` is the real
    counter inherited from ``G5Invoker``.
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


class RecordingAdmission:
    """Delegating admission port that records every T1 decision (evidence only)."""

    def __init__(self, inner: Any) -> None:
        self.inner = inner
        self.decisions: list[dict[str, Any]] = []

    def admit(self, *args: Any, **kwargs: Any) -> Any:
        result = self.inner.admit(*args, **kwargs)
        self.decisions.append(
            {
                "attempt_id": getattr(result, "attempt_id", None),
                "decision": str(getattr(result, "decision", None)),
                "reason": getattr(result, "reason", None),
                "disposition": getattr(result, "disposition", None),
                "entity_seq": getattr(result, "entity_seq", None),
                "pre_boundary_not_sent": getattr(result, "pre_boundary_not_sent", False),
            }
        )
        return result

    def read_terminal_payload(self, attempt_id: str) -> Any:
        return self.inner.read_terminal_payload(attempt_id)

    def read_committed_outcome(self, *args: Any, **kwargs: Any) -> Any:
        return self.inner.read_committed_outcome(*args, **kwargs)

    @property
    def rejection_detail(self) -> Any:
        return getattr(self.inner, "rejection_detail", None)


class AckLossExecution:
    """Execution port that raises after the T2 commit succeeded (ACK loss)."""

    owns_attempt_events = True

    def __init__(self, transaction: hd.G5DispatchTransaction) -> None:
        self.transaction = transaction

    def execute(self, execution: Any) -> Any:
        self.transaction.execute(execution)
        raise RuntimeError("ack_lost_after_commit")


class CrashBeforeCommitTransaction(hd.G5DispatchTransaction):
    """T2 body up to the terminal event, then ``os._exit`` before the commit."""

    def execute(self, execution: Any) -> Any:
        self._precondition()
        self._run(execution)
        os._exit(17)


class StageFailureTransaction(hd.G5DispatchTransaction):
    """T2 with a failure injected after one named stage; always rolls back."""

    def __init__(self, *args: Any, fail_stage: str | None = None, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.fail_stage = fail_stage

    def _append(self, event_kind: str, record: Mapping[str, Any], expected_seq: int) -> dict[str, Any]:
        response = super()._append(event_kind, record, expected_seq)
        if self.fail_stage == "dispatched" and event_kind == hc.DISPATCHED_EVENT:
            raise RuntimeError("injected_after_dispatched")
        if self.fail_stage == "terminal" and event_kind in (
            hc.SETTLED_EVENT,
            hc.UNKNOWN_EVENT,
        ):
            raise RuntimeError("injected_after_terminal")
        return response

    def _invoke(self, execution: Any) -> Any:
        attempt = super()._invoke(execution)
        if self.fail_stage == "execute":
            raise RuntimeError("injected_after_execute")
        if self.fail_stage == "cas":
            # No state-bearing guest fixture exists, so the CAS stage is failed
            # at the exact boundary where ``_compare_and_set`` would run.
            raise RuntimeError("injected_cas_failure")
        return attempt

    def _advance(self, effect_id: str, envelope: Mapping[str, Any]) -> dict[str, Any]:
        response = super()._advance(effect_id, envelope)
        if self.fail_stage == "advance":
            raise RuntimeError("injected_after_advance")
        return response


class CrossIdentityTransaction(hd.G5DispatchTransaction):
    """T2 that writes a dispatched payload with a different binding_digest."""

    def _append(self, event_kind: str, record: Mapping[str, Any], expected_seq: int) -> dict[str, Any]:
        if event_kind == hc.DISPATCHED_EVENT:
            record = dict(record)
            record["binding_digest"] = DIGEST_E
        return super()._append(event_kind, record, expected_seq)


class NotSentTransaction(hd.G5DispatchTransaction):
    """T2 fixture that settles ``not_sent`` through the real settlement writer.

    No real G5 lane returns ``known_not_sent`` (G5 has no such public
    disposition), so this fixture drives the *real* ``G5DispatchTransaction``
    settlement path (``advance_v2`` v2 ``not_sent`` + terminal event) without
    calling G5.  It never fakes an executor: ``execute_calls`` stays 0.
    """

    def _invoke(self, execution: Any) -> Any:
        return hg.AttemptExecution(
            result=ExecutionResult("known_not_sent", cleanup="complete"),
            executed=False,
        )


# ---------------------------------------------------------------------------
# live world
# ---------------------------------------------------------------------------


class World:
    def __init__(self) -> None:
        self.cluster: Any = None
        self.bootstrap: Any = None
        self.loader: Any = None
        self.migration: Any = None
        self.runtime: Any = None
        self.runtime_login = ""
        self.loader_login = ""
        self.migration_login = ""
        self.helper = ""
        self.host_library = ""
        self.host_library_digest = ""
        self.cas = ""
        self.scope_id = ""
        self.install_id = ""
        self.fiber_id = ""
        self.episode_id = ""
        self.run_id = ""
        self.episode_epoch = 1
        self.fixture_run_id = ""
        self.fixture_fiber_id = ""
        self.fixture_episode_id = ""
        self.runner_fiber = ""
        self.runner_episode_id = ""
        self.runner_scope_id = ""
        self.runs: list[dict[str, Any]] = []
        self.artifacts: dict[str, dict[str, Any]] = {}
        self.lanes: dict[str, dict[str, Any]] = {}
        self.provisioning: dict[str, Any] = {}
        self.cleanup_proof: dict[str, Any] = {}

    # -- connections -----------------------------------------------------

    def connect_runtime(self) -> Any:
        return self.cluster.connect(login=self.runtime_login)

    def close(self) -> None:
        if getattr(self, "_closed", False):
            return
        self._closed = True
        for handle in (self.loader, self.migration, self.runtime):
            if handle is not None:
                try:
                    handle.close()
                except Exception:  # noqa: BLE001 - closing must not mask evidence
                    pass
        if self.bootstrap is not None:
            try:
                self.bootstrap.close()
            except Exception:  # noqa: BLE001
                pass
        if self.cluster is not None:
            try:
                self.cluster.destroy()
                self.cleanup_proof = dict(self.cluster.cleanup_proof)
            except Exception:  # noqa: BLE001
                self.cleanup_proof = {"destroy_failed": True}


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
    except Exception as exc:  # noqa: BLE001 - no local cwasm helper means BLOCKED
        raise LiveUnavailable(f"cwasm_helper_unavailable: {exc}") from exc


def evidence_run_id() -> str:
    """One run id shared by the live evidence and the fixture build artifacts."""

    global FIXTURE_RUN_ID
    if not FIXTURE_RUN_ID:
        FIXTURE_RUN_ID = f"run-{time.strftime('%Y%m%dT%H%M%SZ', time.gmtime())}-{os.getpid()}"
    return FIXTURE_RUN_ID


def evidence_root() -> Path:
    return EVIDENCE_ROOT / evidence_run_id()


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


def _unique_root_payload(label: str) -> dict[str, Any]:
    payload = json.loads(json.dumps(fx.ROOT_INSTALL_PAYLOAD))
    suffix = uuid.uuid4().hex[:12]
    payload["install_id"] = str(uuid.uuid4())
    payload["fiber_id"] = str(uuid.uuid4())
    payload["identity"] = f"r1-03-{label.replace(' ', '-')}-{suffix}"
    return payload


def install_g2_world(world: World) -> None:
    """Install the minimal real G2 provider graph used to claim tool calls.

    Copied from the R1-00 audit fixture: settlement through ``advance_v2``
    requires a real run state (``run_delta``), pins/contributions and a claimed
    tool_call, so the live gate drives real runs rather than hand-built effects.
    """

    loader = world.loader
    bootstrap = world.bootstrap
    root = fx.install_root(
        loader,
        payload=_unique_root_payload("root"),
        request_key="r1-03/root/" + uuid.uuid4().hex,
        label="r1-03 root install",
    )
    if root.response.get("disposition") != "committed":
        raise LiveUnavailable(f"root install {root.response}")
    activated = fx.activate(
        loader, bootstrap, root.payload["fiber_id"], max_steps=96, label="r1-03 root activation"
    )
    owner = activated.owner
    model = fx.install_owned(
        loader,
        bootstrap,
        owner,
        provides=[
            {
                "key": "slot:model:main",
                "descriptor": {"capability": "model_call"},
                "contract_version": "r1-03-model-v1",
            }
        ],
        label="r1-03 model provider",
    )
    fx.activate(loader, bootstrap, model.payload["fiber_id"], max_steps=96, label="r1-03 model activation")
    tools = fx.install_owned(
        loader,
        bootstrap,
        owner,
        provides=[
            {
                "key": TOOL_KEY,
                "descriptor": {"capability": "tool_call"},
                "contract_version": "r1-03-tools-v1",
            }
        ],
        label="r1-03 tool provider",
    )
    fx.activate(loader, bootstrap, tools.payload["fiber_id"], max_steps=96, label="r1-03 tool activation")
    runner = fx.install_owned(
        loader,
        bootstrap,
        owner,
        requires=["slot:model:main", TOOL_KEY],
        label="r1-03 runner",
    )
    runner_owner = fx.activate(
        loader, bootstrap, runner.payload["fiber_id"], max_steps=96, label="r1-03 runner activation"
    ).owner
    with bootstrap.cursor() as cursor:
        cursor.execute(
            "INSERT INTO v29_cordis.compensation_policies "
            "(compensation_policy_id, policy_version, template, template_canonical_bytes, "
            " unknown_safe, approval_required, created_by) "
            "VALUES (%s, 'r1-03', '{}'::jsonb, convert_to('{}', 'UTF8'), true, false, 'r1-03-live')",
            ("0" * 64,),
        )
    bootstrap.commit()
    world.runner_fiber = runner_owner.fiber_id
    world.runner_episode_id = runner_owner.episode_id
    world.runner_scope_id = runner_owner.scope_id


def start_run(world: World, tag: str) -> str:
    api = SessionAPI(agent_loop.SqlSessionPort(world.runtime))
    started = api.start(
        principal=world.runtime_login,
        client_session_key=f"r1-03-client-{tag}-" + uuid.uuid4().hex,
        request_key=f"r1-03-start-{tag}-" + uuid.uuid4().hex,
        input={"text": f"r1-03 {tag}"},
        budget={"steps": 8},
        catalog={"owner_fiber_id": world.runner_fiber},
    )
    if not started.get("ok") or started.get("disposition") != "committed":
        raise LiveUnavailable(f"session start failed for {tag}: {started}")
    return str(started["run_id"])


def local_precompile(helper: Path, component: bytes, name: str, folder: Path) -> bytes:
    source = folder / f"{name}.component.wasm"
    output = folder / f"{name}.cwasm"
    source.write_bytes(component)
    os.chmod(source, 0o600)
    completed = subprocess.run(
        [str(helper), str(source), str(output)], check=False, capture_output=True
    )
    if completed.returncode != 0 or not output.is_file():
        detail = (completed.stderr or completed.stdout).decode(errors="replace")[-800:]
        raise LiveUnavailable(f"precompile {name} rc={completed.returncode} {detail}")
    os.chmod(output, 0o600)
    return output.read_bytes()


def build_world() -> World:
    world = World()
    try:
        return _build_world(world)
    except BaseException:
        world.close()
        raise


def _build_world(world: World) -> World:
    try:
        registry_mod.ensure_g5_executor_package()
    except Exception as exc:  # noqa: BLE001
        raise LiveUnavailable(f"g5_executor_package_unavailable: {exc}") from exc
    if not budget.toolchain_ready():
        raise LiveUnavailable("toolchain_incomplete")
    helper = resolve_helper()
    library = resolve_host_library()

    EVIDENCE_ROOT.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(EVIDENCE_ROOT, 0o700)
    run_root = evidence_root()
    run_root.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(run_root, 0o700)
    migrations.SCRATCH_ROOT = run_root
    guests = run_root / "guests"
    cas = run_root / "cas"
    budget.ensure_private(guests)
    budget.ensure_private(cas)

    cluster = migrations.ScratchCluster.create(str(uuid.uuid4()), "r1-fix-02-live")
    world.cluster = cluster
    world.cas = str(cas)
    world.helper = str(helper)
    world.host_library = str(library)
    world.host_library_digest = budget.sha256(library.read_bytes())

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
    applied_versions = list(applied)
    server_version = version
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

    loader_handle = fx.open_login(cluster, "v29_loader_admin")
    world.loader = loader_handle.connection
    world.loader_login = loader_handle.login
    runtime_handle = fx.open_login(cluster, "v29_runtime")
    world.runtime = runtime_handle.connection
    world.runtime_login = runtime_handle.login
    migration_login = "v29t_" + uuid.uuid4().hex[:12]
    with bootstrap.cursor() as cursor:
        cursor.execute(
            "CREATE ROLE " + migration_login
            + " LOGIN INHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS"
        )
        cursor.execute("GRANT v29_migration_admin TO " + migration_login)
    bootstrap.commit()
    world.migration_login = migration_login
    world.migration = cluster.connect(login=migration_login)

    baseline_denial = None
    try:
        with world.runtime.cursor() as cursor:
            cursor.execute("SELECT pgagent_wasm.execute_step(%s)", (b"r1-03-baseline",))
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
    # A5-P (R1-00 audit section 3): the additive scratch/deployment ACL that lets
    # the Cordis runtime login call the real G5 entry point on one connection.
    with bootstrap.cursor() as cursor:
        cursor.execute(
            "GRANT EXECUTE ON FUNCTION pgagent_wasm.execute_step(bytea) TO v29_runtime"
        )
    bootstrap.commit()
    world.provisioning = {
        "database": cluster.database,
        "migration_profile": "g5h",
        "applied_versions": applied_versions,
        "server_version": server_version,
        "amendment": "GRANT EXECUTE ON FUNCTION pgagent_wasm.execute_step(bytea) TO v29_runtime",
        "runtime_login": world.runtime_login,
        "baseline_execute_step_denied_sqlstate": baseline_denial,
        "baseline_has_execute_step": baseline_can_execute,
        "has_execute_step": bool(
            scalar(
                bootstrap,
                "SELECT has_function_privilege(%s, 'pgagent_wasm.execute_step(bytea)', 'EXECUTE')",
                (world.runtime_login,),
            )
        ),
        "membership_count": int(
            scalar(
                bootstrap,
                "SELECT (SELECT count(*) FROM pg_auth_members m "
                "        JOIN pg_roles r ON r.oid=m.member WHERE r.rolname=%s)",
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
        "role_allowed_failure": bool(
            scalar(
                bootstrap,
                "SELECT v29_cordis.role_allowed(%s, 'failure', 'tool_call', 'failure')",
                (world.runtime_login,),
            )
        ),
    }
    check(baseline_denial == "42501", f"baseline execute_step denial {baseline_denial}")
    check(not baseline_can_execute, "baseline runtime cannot execute execute_step")
    check(world.provisioning["has_execute_step"], "provisioned runtime can execute execute_step")
    check(world.provisioning["membership_count"] == 1, "runtime keeps one direct membership")
    check(world.provisioning["role_family"] == "v29", "role family intact")
    check(world.provisioning["role_allowed_claim"], "runtime role_allowed claim")
    check(world.provisioning["role_allowed_success"], "runtime role_allowed success")
    check(world.provisioning["role_allowed_failure"], "runtime role_allowed failure")

    # --- G5 contract registration ----------------------------------------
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

    world.artifacts["ok"] = build_artifact(
        world, "r1-03-ok", fixed_response_wat(OK_RESPONSE), warm=True
    )
    world.artifacts["garbage"] = build_artifact(
        world, "r1-03-garbage", fixed_response_wat(GARBAGE_RESPONSE), warm=False
    )

    # --- real G2 provider graph + fixture run ----------------------------
    install_g2_world(world)

    fixture_run = str(uuid.uuid4())
    with bootstrap.cursor() as cursor:
        cursor.execute(
            """
            INSERT INTO v29_cordis.runs
              (run_id, owner_fiber_id, owner_episode_id, scope_id, status, remaining_steps)
            VALUES (%s, %s, %s, %s, 'running', 0)
            """,
            (
                fixture_run,
                world.runner_fiber,
                world.runner_episode_id,
                world.runner_scope_id,
            ),
        )
        # F4: run-scoped attempts require this row; the terminal event's stream
        # projection would otherwise fail with stream_state_missing.
        cursor.execute(
            """
            INSERT INTO v29_cordis.run_stream_state
              (run_id, principal_id, session_id, binding_generation, closed)
            VALUES (%s, %s, %s, 1, false)
            """,
            (fixture_run, world.runtime_login, str(uuid.uuid4())),
        )
    bootstrap.commit()
    world.scope_id = world.runner_scope_id
    world.fiber_id = world.runner_fiber
    world.episode_id = world.runner_episode_id
    world.run_id = fixture_run
    world.fixture_run_id = fixture_run
    world.fixture_fiber_id = world.runner_fiber
    world.fixture_episode_id = world.runner_episode_id

    lanes = build_lane_fixtures(world, evidence_run_id())
    world.lanes = lanes
    for name, lane in lanes.items():
        if lane.get("status") == "READY":
            world.artifacts[name] = lane["artifact"]
    return world


def build_artifact(
    world: World,
    name: str,
    wat: str,
    *,
    component: bytes | None = None,
    cwasm: bytes | None = None,
    warm: bool = True,
    source: str = "wat",
    warm_budget: Mapping[str, int] | None = None,
) -> dict[str, Any]:
    bootstrap = world.bootstrap
    guests = evidence_root() / "guests"
    if component is None:
        component = budget.compile_core(guests, name, wat, True)
    info = budget.inspect(component)
    surface = budget.surface_digest(component)
    if cwasm is None:
        cwasm = local_precompile(Path(world.helper), component, name, guests)
    cwasm_digest = budget.sha256(cwasm)
    budget.cas_put(Path(world.cas), cwasm_digest, cwasm)
    admitted = budget.call_function(
        world.loader,
        "SELECT pgagent_wasm.artifact_admit(%s)",
        budget.build_envelope(
            component, surface_digest=surface, resolver_digest=budget.RESOLVER_DIGEST
        ),
    )
    if admitted.get("disposition") != "committed":
        raise LiveUnavailable(f"artifact admission failed for {name}: {admitted}")
    admission_id = admitted["admission_id"]
    logical = budget.logical_id(name)
    budget.cas_put(Path(world.cas), info["artifact_digest"], component)
    approved = budget.call_function(
        world.loader,
        "SELECT v29_cordis.wasm_artifact_approve_for_execution(%s)",
        budget.execution_envelope(admission_id, component, logical, budget.BUILDER),
    )
    if approved.get("disposition") != "committed":
        raise LiveUnavailable(f"artifact approval failed for {name}: {approved}")
    manifest = json.loads(budget.RUNTIME_MANIFEST.read_text(encoding="utf-8"))
    with bootstrap.cursor() as cursor:
        budget.insert_artifact(
            cursor, logical, admission_id, info["artifact_digest"], info["artifact_digest"]
        )
        build_id = budget.insert_build(
            cursor,
            name,
            logical,
            manifest["engine_fingerprint"],
            manifest["compiler_options_digest"],
            cwasm_digest,
        )
        budget.insert_attestation(
            cursor,
            name,
            build_id,
            logical,
            cwasm_digest,
            approved["approval_id"],
            budget.BUILDER,
        )
    bootstrap.commit()
    artifact = {
        "name": name,
        "source": source,
        "admission_id": admission_id,
        "build_id": build_id,
        "logical_id": logical,
        "approval_id": approved["approval_id"],
        "component_digest": budget.sha256(component),
        "component_bytes": len(component),
        "cwasm_digest": cwasm_digest,
        "surface_digest": surface,
        "artifact_digest": info["artifact_digest"],
    }
    if warm:
        warm_invoker = hg.G5Invoker(
            bootstrap,
            admission_id=admission_id,
            build_id=build_id,
            logical_artifact_id=logical,
            budget=dict(warm_budget or DEFAULT_BUDGET),
        )
        warm_response = budget.call_function(
            bootstrap,
            "SELECT pgagent_wasm._execute_step_native(%s)",
            warm_invoker.build_envelope(b"r1-03-warmup"),
        )
        if warm_response.get("reason_code") == "engine_fingerprint_mismatch":
            raise LiveUnavailable(
                f"engine_fingerprint_mismatch for {world.host_library}"
            )
        if warm_response.get("disposition") != "ok":
            raise LiveUnavailable(f"G5 warm-up failed for {name}: {warm_response}")
        artifact["warmup_step_execution_id"] = warm_response.get("step_execution_id")
    return artifact


def load_fixture_entry() -> Any:
    """Import the committed controlled build entry for the R1-18 lanes."""

    if not FIXTURE_BUILD.is_file():
        raise Blocked(f"fixture_build_entry_missing: {FIXTURE_BUILD.relative_to(ROOT)}")
    spec = importlib.util.spec_from_file_location("v29_r1_fix_02_fixture_build", FIXTURE_BUILD)
    if spec is None or spec.loader is None:  # pragma: no cover - defensive
        raise Blocked("fixture_build_entry_unloadable")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    # Never write bytecode into the committed fixture tree.
    previous = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        spec.loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = previous
    return module


def build_lane_fixtures(world: World, run_id: str) -> dict[str, dict[str, Any]]:
    """Build every R1-18 lane from committed sources and admit it in real G5.

    The only lane source is ``v29/tests/fixtures/harness_dispatch/build.py``
    driven by its locked ``manifest.json``: no historical scratch component is
    read, no fixture binary is committed, and a lane that cannot be built or
    admitted is BLOCKED instead of faked.
    """

    fixtures = load_fixture_entry()
    manifest = fixtures.load_manifest()
    lanes: dict[str, dict[str, Any]] = {}
    guests = evidence_root() / "guests"
    for entry in manifest["lanes"]:
        lane_id = str(entry["lane_id"])
        built = fixtures.build_lane(lane_id, run_id=run_id, manifest=manifest)
        record: dict[str, Any] = {
            "lane_id": lane_id,
            "language": entry.get("language"),
            "scenario": entry.get("scenario"),
            "status": built["status"],
            "reason": built.get("reason"),
            "detail": built.get("detail"),
            "manifest": {key: value for key, value in entry.items() if key != "source_paths"},
            "build": {
                key: value for key, value in built.items() if key not in {"commands", "manifest"}
            },
            "provenance": "committed_fixture_source+locked_manifest+controlled_build",
            "committed_asset": True,
        }
        lanes[lane_id] = record
        if built["status"] != "READY":
            continue
        if not built.get("digest_match"):
            record.update(
                status="BLOCKED",
                reason="component_digest_drift",
                detail=(
                    f"built {built.get('component_digest')} != locked "
                    f"{built.get('component_digest_locked')}"
                ),
            )
            continue
        component = Path(built["artifacts"]["component"]).read_bytes()
        record["component_path"] = built["artifacts"]["component"]
        record["component_digest"] = built["component_digest"]
        record["component_bytes"] = len(component)
        try:
            cwasm = local_precompile(
                Path(world.helper), component, f"r1fix02-{lane_id}", guests
            )
            artifact = build_artifact(
                world,
                f"r1fix02-{lane_id}",
                "",
                component=component,
                cwasm=cwasm,
                warm=entry.get("scenario") == "normal",
                source="committed_fixture",
                warm_budget=LANE_BUDGET,
            )
        except Exception as exc:  # noqa: BLE001 - an unavailable lane is BLOCKED
            record.update(
                status="BLOCKED",
                reason=f"artifact_unavailable:{type(exc).__name__}",
                detail=str(exc),
            )
            continue
        artifact["provenance"] = "committed_fixture_source+locked_manifest+controlled_build"
        artifact["committed_asset"] = True
        record["artifact"] = artifact
        record["cwasm_digest"] = artifact.get("cwasm_digest")
        record["status"] = "READY"
    return lanes


# ---------------------------------------------------------------------------
# effects / composition
# ---------------------------------------------------------------------------


def new_fixture_effect(
    world: World,
    *,
    owner: str = "r1-03-owner",
    status: str = "claimed",
    attempt: int = 1,
    fence: int = 1,
) -> dict[str, Any]:
    """Insert a claimed tool_call effect on the minimal fixture run.

    This effect is used only by cases that never reach the Cordis settlement
    writer (admission/fold/conflict/cross-identity), because settlement requires
    a real G2 run state (``run_delta``).  The fixture run still has a
    ``run_stream_state`` row, so the event projection is exercised for real.
    """

    effect_id = str(uuid.uuid4())
    with world.bootstrap.cursor() as cursor:
        cursor.execute(
            """
            INSERT INTO v29_cordis.effects
              (effect_id, fiber_id, episode_id, run_id, kind, status, input,
               input_digest, request_actor, claim_owner, attempt, fence, lease_until)
            VALUES (%s::uuid, %s::uuid, %s::uuid, %s::uuid, 'tool_call', %s,
                    '{}'::jsonb, %s, %s, %s, %s, %s,
                    CASE WHEN %s='claimed' THEN clock_timestamp() + interval '1 hour'
                         ELSE NULL END)
            """,
            (
                effect_id,
                world.fixture_fiber_id,
                world.fixture_episode_id,
                world.fixture_run_id,
                status,
                DIGEST_A,
                owner,
                owner if status == "claimed" else None,
                attempt,
                fence,
                status,
            ),
        )
    world.bootstrap.commit()
    return {
        "effect_id": effect_id,
        "attempt": attempt,
        "fence": fence,
        "owner": owner,
        "run_id": world.fixture_run_id,
        "fiber_id": world.fixture_fiber_id,
        "episode_id": world.fixture_episode_id,
        "episode_epoch": 1,
        "fixture": True,
    }


def new_tool_call(world: World, tag: str) -> dict[str, Any]:
    """Drive a fresh real G2 run to one real claimed ``tool_call`` effect."""

    run_id = start_run(world, tag)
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
    driver = CordisSqlDriver(
        world.runtime, world.runtime, lease_ms=300_000, claim_owner="gc08-worker"
    )
    model_step = driver.step(run_id)
    if model_step is None or model_step.kind != "model_call":
        raise LiveUnavailable(f"run {run_id} did not start with a model claim")
    gateway = FakeProviderGateway(
        model_handler={
            "text": "use tool",
            "tool_calls": [{"call_id": f"r1-03-call-{tag}", "key": TOOL_KEY, "args": {"n": 1}}],
            "interaction": None,
            "final": False,
            "usage": None,
        },
        tool_handlers={TOOL_KEY: {"status": "ok", "output": {"value": 1}, "usage": None}},
    )
    owner = gateway.start(run_id, {"run_id": run_id}, {"run_id": run_id})
    model_result = gateway.send(
        owner,
        GatewayDispatch(
            effect_id=model_step.effect_id,
            run_id=run_id,
            kind=model_step.kind,
            input=dict(model_step.input),
            context=dict(model_step.context),
        ),
    )
    envelope = settlement_envelope(model_step, model_result)
    receipt = driver.settle(run_id, model_step.effect_id, model_step.token, envelope)
    if receipt.get("disposition") not in {"committed", "replay"}:
        raise LiveUnavailable(f"model settlement failed: {receipt}")
    driver.refresh(run_id)
    tool_step = driver.step(run_id)
    if tool_step is None or tool_step.kind != "tool_call":
        raise LiveUnavailable(f"run {run_id} did not emit a claimed tool_call")
    effect_id = tool_step.effect_id
    fiber_id = str(
        scalar(
            world.bootstrap,
            "SELECT fiber_id::text FROM v29_cordis.effects WHERE effect_id=%s::uuid",
            (effect_id,),
        )
    )
    episode_id = str(
        scalar(
            world.bootstrap,
            "SELECT episode_id::text FROM v29_cordis.effects WHERE effect_id=%s::uuid",
            (effect_id,),
        )
    )
    episode_epoch = int(
        scalar(
            world.bootstrap,
            "SELECT epoch FROM v29_cordis.episodes WHERE episode_id=%s::uuid",
            (episode_id,),
        )
    )
    effect_state_row = effect_state(world.bootstrap, effect_id)
    if effect_state_row["status"] != "claimed":
        raise LiveUnavailable(f"tool effect is not claimed: {effect_state_row}")
    effect = {
        "effect_id": effect_id,
        "attempt": int(tool_step.token["attempt"]),
        "fence": int(tool_step.token["fence"]),
        "owner": str(tool_step.token["owner"]),
        "run_id": run_id,
        "fiber_id": fiber_id,
        "episode_id": episode_id,
        "episode_epoch": max(1, episode_epoch),
        "fixture": False,
    }
    world.runs.append({"tag": tag, "run_id": run_id, "effect_id": effect_id})
    return effect


def reclaim_effect(world: World, effect: Mapping[str, Any], *, owner: str) -> dict[str, Any]:
    """Fixture-level re-claim: attempt/fence advance, new owner, fresh lease."""

    attempt = int(effect["attempt"]) + 1
    fence = int(effect["fence"]) + 1
    with world.bootstrap.cursor() as cursor:
        cursor.execute(
            """
            UPDATE v29_cordis.effects
               SET status='claimed', attempt=%s, fence=%s, claim_owner=%s,
                   lease_until=clock_timestamp() + interval '1 hour'
             WHERE effect_id=%s::uuid
            """,
            (attempt, fence, owner, effect["effect_id"]),
        )
    world.bootstrap.commit()
    updated = dict(effect)
    updated.update({"attempt": attempt, "fence": fence, "owner": owner})
    return updated


def build_item(
    world: World,
    effect: Mapping[str, Any],
    *,
    attempt_id: str | None = None,
    input_bytes: bytes = b'{"n":1}',
    binding_digest: str = DIGEST_B,
    attempt: int | None = None,
    fence: int | None = None,
    owner: str | None = None,
) -> GatewayDispatch:
    attempt = int(effect["attempt"]) if attempt is None else attempt
    fence = int(effect["fence"]) if fence is None else fence
    owner = str(effect["owner"]) if owner is None else owner
    if attempt_id is None:
        attempt_id = ha.derive_attempt_id(str(effect["effect_id"]), attempt, fence)
    run_id = str(effect["run_id"])
    context: dict[str, Any] = {
        "attempt": attempt,
        "fence": fence,
        "owner": owner,
        "episode_id": effect["episode_id"],
        "fiber_id": effect["fiber_id"],
        "effect_id": effect["effect_id"],
        "binding_digest": binding_digest,
        "episode_epoch": int(effect["episode_epoch"]),
        "harness_attempt_id": attempt_id,
        "run_id": run_id,
        "generation": 1,
    }
    return GatewayDispatch(
        effect_id=str(effect["effect_id"]),
        run_id=run_id,
        kind="tool_call",
        input={"key": TOOL_KEY, "op": "invoke", "input": input_bytes},
        context=context,
    )


def recorder_for(
    artifact: Mapping[str, Any], budget: Mapping[str, int] | None = None
) -> hc.HarnessAttemptRecorder:
    budget_bytes = canonical_json_bytes(dict(budget or DEFAULT_BUDGET))
    return hc.HarnessAttemptRecorder(
        contract_digest=DIGEST_A,
        descriptor_digest=DIGEST_B,
        budget_digest=hp.budget_digest(budget_bytes),
        state_revision=0,
        profile=hg.S1_PROFILE,
        logical_artifact_id=artifact["logical_id"],
        build_id=artifact["build_id"],
        abi_version=hp.S1_ABI_VERSION,
        execution_lane="g5",
    )


def compose_gateway(
    connection: Any,
    artifact: Mapping[str, Any],
    *,
    tag: str,
    transaction_cls: type = hd.G5DispatchTransaction,
    transaction_kwargs: Mapping[str, Any] | None = None,
    admission_port: Any = None,
    execution_port: Any = None,
    budget: Mapping[str, int] | None = None,
) -> SimpleNamespace:
    active_budget = dict(budget or DEFAULT_BUDGET)
    recorder = recorder_for(artifact, active_budget)
    invoker = RecordingInvoker(
        connection,
        admission_id=artifact["admission_id"],
        build_id=artifact["build_id"],
        logical_artifact_id=artifact["logical_id"],
        budget=active_budget,
    )
    transaction = transaction_cls(
        connection,
        recorder=recorder,
        invoker=invoker,
        output_decoder=decode_tool_output,
        output_budget=active_budget["output_bytes"],
        **dict(transaction_kwargs or {}),
    )
    sql_admission = ha.SqlAttemptAdmission(connection)
    authority = hd.HarnessDispatchAuthority(sql_admission, transaction)
    admission = (
        admission_port(sql_admission) if callable(admission_port) else RecordingAdmission(sql_admission)
    )
    execution = execution_port(transaction) if callable(execution_port) else authority
    config = hg.HarnessGatewayConfig(
        budget=active_budget,
        profile=hg.S1_PROFILE,
        admission_id=artifact["admission_id"],
        build_id=artifact["build_id"],
        logical_artifact_id=artifact["logical_id"],
        invoker=invoker,
        output_decoder=decode_tool_output,
        attempt_recorder=recorder,
        admission=admission,
        execution=execution,
    )
    gateway = hg.HarnessGateway(config)
    owner = gateway.start(tag, {}, {"run_id": _WORLD_RUN_ID})
    return SimpleNamespace(
        connection=connection,
        artifact=artifact,
        recorder=recorder,
        invoker=invoker,
        transaction=transaction,
        sql_admission=sql_admission,
        authority=authority,
        admission=admission,
        execution=execution,
        config=config,
        gateway=gateway,
        owner=owner,
    )


_WORLD_RUN_ID = ""


def sent(comp: SimpleNamespace, item: GatewayDispatch) -> ExecutionResult:
    result = comp.gateway.send(comp.owner, item)
    LAST["send"] = {
        "decision": decision(comp),
        "disposition": result.disposition,
        "settlement": result.settlement,
        "replayed": result.replayed,
        "error": dict(result.error) if isinstance(result.error, Mapping) else None,
        "debt": dict(result.residual_debt) if isinstance(result.residual_debt, Mapping) else None,
        "value": result.value if isinstance(result.value, Mapping) else None,
        "execute_calls": comp.transaction.execute_calls,
        "invoker_calls": comp.invoker.execute_calls,
        "commits": comp.transaction.commits,
        "rollbacks": comp.transaction.rollbacks,
        "stages": list(comp.transaction.stages),
        "failure": {
            "reason": getattr(comp.transaction.last_failure, "reason", None),
            "detail": getattr(comp.transaction.last_failure, "detail", None),
            "sqlstate": getattr(comp.transaction.last_failure, "sqlstate", None),
        },
        "transaction_status": transaction_status(comp.connection),
    }
    return result


def decision(comp: SimpleNamespace) -> dict[str, Any]:
    decisions = getattr(comp.admission, "decisions", [])
    return decisions[-1] if decisions else {}


def prepare_only(comp: SimpleNamespace, item: GatewayDispatch) -> dict[str, Any]:
    """Run T1 for one dispatch and commit ``prepared`` without executing."""

    claim = comp.gateway._extract_claim(item, comp.owner)
    check(claim is not None, "prepare: claim parses")
    request = comp.gateway._build_request(claim, item)
    check(request is not None, "prepare: request builds")
    request_bytes = hp.encode_request(request)
    record = comp.gateway._attempt_record(claim, request, request_bytes)
    prepared = comp.recorder.prepared_request(record, expected_entity_seq=0)
    result = comp.sql_admission.admit(record, prepared, claim_owner=claim["owner"])
    return {
        "claim": claim,
        "record": record,
        "prepared": prepared,
        "admission": result,
    }


def settle_metrics(
    world: World,
    comp: SimpleNamespace,
    effect: Mapping[str, Any],
    result: ExecutionResult,
    *,
    receipts_before: int,
) -> dict[str, Any]:
    attempt_id = decision(comp).get("attempt_id") or ""
    events = event_rows(world.bootstrap, attempt_id) if attempt_id else []
    terminal = events[-1] if events else None
    step_ids = [
        document.get("step_execution_id")
        for document in comp.invoker.documents
        if isinstance(document, Mapping)
    ]
    return {
        "result": {
            "disposition": result.disposition,
            "settlement": result.settlement,
            "replayed": result.replayed,
            "error": dict(result.error) if isinstance(result.error, Mapping) else None,
            "debt": dict(result.residual_debt) if isinstance(result.residual_debt, Mapping) else None,
        },
        "effect": effect_state(world.bootstrap, str(effect["effect_id"])),
        "receipts_before": receipts_before,
        "receipts_after": len(receipt_ids(world.bootstrap)),
        "executed_step_ids": step_ids,
        "receipt_has_step_id": (
            bool(step_ids)
            and step_ids[0] in receipt_ids(world.bootstrap)
        ),
        "events": events,
        "event_seqs": [row["seq"] for row in events],
        "event_kinds": [row["kind"] for row in events],
        "stream": count_stream(world.bootstrap, attempt_id) if attempt_id else 0,
        "producer_next_seq": (
            stream_producer_next(world.bootstrap, attempt_id) if attempt_id else None
        ),
        "terminal": terminal,
        "commits": comp.transaction.commits,
        "rollbacks": comp.transaction.rollbacks,
        "execute_calls": comp.transaction.execute_calls,
        "invoker_calls": comp.invoker.execute_calls,
        "stages": list(comp.transaction.stages),
        "admission": decision(comp),
        "transaction_status": transaction_status(comp.connection),
    }


def assert_clean_rollback(metrics: Mapping[str, Any], *, prepared_events: int = 1) -> None:
    check(metrics["commits"] == 0, f"no commit on failure ({metrics['commits']})")
    check(metrics["rollbacks"] == 1, f"one rollback ({metrics['rollbacks']})")
    check(metrics["receipts_after"] == metrics["receipts_before"], "no receipt residue")
    check(len(metrics["events"]) == prepared_events, f"prepared kept ({len(metrics['events'])})")
    check(metrics["stream"] == prepared_events, f"no stream residue ({metrics['stream']})")
    check(metrics["effect"]["status"] == "claimed", f"effect still claimed ({metrics['effect']['status']})")


# ---------------------------------------------------------------------------
# cases: R1-01 .. R1-18
# ---------------------------------------------------------------------------


def case_r1_01(world: World) -> dict[str, Any]:
    effect = new_tool_call(world, "r1-01")
    conn = world.connect_runtime()
    try:
        comp = compose_gateway(conn, world.artifacts["ok"], tag="r1-03-r1-01")
        item = build_item(world, effect)
        receipts_before = len(receipt_ids(world.bootstrap))
        result = sent(comp, item)
        attempt_id = decision(comp)["attempt_id"]
        attempt_events = event_rows(world.bootstrap, attempt_id)
        metrics = settle_metrics(
            world, comp, effect, result, receipts_before=receipts_before
        )
        metrics["attempt_id"] = attempt_id
        check(decision(comp)["decision"] == "fresh", f"fresh decision {decision(comp)}")
        check(decision(comp)["disposition"] == "committed", "T1 prepared committed")
        check(decision(comp)["entity_seq"] == 1, "T1 prepared entity_seq 1")
        check(result.disposition == "responded_ok", f"first disposition {result.disposition}")
        check(result.settlement == "withheld", "first send withheld (T2 settled)")
        check(result.replayed is False, "first send not replayed")
        check(result.value == {"status": "ok", "output": {"value": 1}, "usage": None}, f"exact value {result.value}")
        check(comp.transaction.execute_calls == 1, "exactly one T2 execute")
        check(comp.invoker.execute_calls == 1, "exactly one execute_step")
        check(len(comp.invoker.calls) == 1, "exactly one invoker call")
        check(comp.transaction.commits == 1, "exactly one commit")
        check(comp.transaction.rollbacks == 0, "no rollback")
        check(metrics["receipts_after"] == receipts_before + 1, "one receipt")
        check(len(attempt_events) == 3, f"three events {len(attempt_events)}")
        check([row["seq"] for row in attempt_events] == [1, 2, 3], "event seq 1/2/3")
        check(
            [row["kind"] for row in attempt_events]
            == [hc.PREPARED_EVENT, hc.DISPATCHED_EVENT, hc.SETTLED_EVENT],
            f"event kinds {[row['kind'] for row in attempt_events]}",
        )
        check(metrics["effect"]["status"] == "succeeded" and metrics["effect"]["settled"], "effect succeeded/settled")
        step_id = metrics["executed_step_ids"][0]
        check(isinstance(step_id, str), "step_execution_id captured")
        check(step_id in receipt_ids(world.bootstrap), "step_execution_id matches a real receipt")
        terminal = metrics["terminal"]
        check(terminal is not None and terminal["kind"] == hc.SETTLED_EVENT, "terminal settled")
        check(terminal["payload"].get("outcome") == "succeeded", "terminal outcome succeeded")
        check(terminal["payload"].get("step_execution_id") == step_id, "terminal step id")
        metrics["decision_evidence"] = "prepared committed by this call; executed exactly once"
        return metrics
    finally:
        conn.close()


def case_r1_02(world: World) -> dict[str, Any]:
    effect = new_tool_call(world, "r1-02")
    conn = world.connect_runtime()
    try:
        comp = compose_gateway(conn, world.artifacts["ok"], tag="r1-03-r1-02")
        item = build_item(world, effect)
        receipts_before = len(receipt_ids(world.bootstrap))
        first = sent(comp, item)
        first_decision = decision(comp)
        first_receipts = len(receipt_ids(world.bootstrap))
        second = sent(comp, item)
        second_decision = decision(comp)
        metrics = settle_metrics(
            world, comp, effect, second, receipts_before=receipts_before
        )
        metrics.update(
            {
                "item_id": decision(comp).get("attempt_id") or first_decision.get("attempt_id"),
                "first": {
                    "decision": first_decision,
                    "disposition": first.disposition,
                    "settlement": first.settlement,
                    "replayed": first.replayed,
                },
                "second": {
                    "decision": second_decision,
                    "disposition": second.disposition,
                    "settlement": second.settlement,
                    "replayed": second.replayed,
                },
                "receipts_after_first": first_receipts,
            }
        )
        check(first_decision["decision"] == "fresh", "first decision fresh")
        check(first.disposition == "responded_ok", "first responded_ok")
        check(second_decision["decision"] == "replay", f"second decision replay {second_decision}")
        check(second.disposition == "responded_ok", f"second disposition {second.disposition}")
        check(second.settlement == "withheld", "second withheld")
        check(second.replayed is True, "second replayed")
        check(second.value == first.value, "second replays the exact committed value")
        check(comp.transaction.execute_calls == 1, f"execute stays 1 ({comp.transaction.execute_calls})")
        check(comp.invoker.execute_calls == 1, "one execute_step total")
        check(len(comp.invoker.calls) == 1, "one invoker call total")
        check(first_receipts == receipts_before + 1, "first write one receipt")
        check(metrics["receipts_after"] == receipts_before + 1, "repeat adds no receipt")
        check(metrics["receipt_has_step_id"], "repeat step id matches a real receipt")
        check(len(metrics["events"]) == 3, "no second event")
        check(metrics["stream"] == 3, "no second stream row")
        check(comp.transaction.commits == 1, "second send commits nothing")
        return metrics
    finally:
        conn.close()


def case_r1_03(world: World) -> dict[str, Any]:
    run = {"processes": [], "timelines": {}}
    for process_count in (2, 8):
        timeline = _concurrency_round(world, process_count)
        run["timelines"][str(process_count)] = timeline
        run["processes"].append(process_count)
    return run


def case_r1_04(world: World) -> dict[str, Any]:
    # (a) same grant, different harness_attempt_id -> refused(attempt_conflict).
    effect_a = new_fixture_effect(world)
    conn = world.connect_runtime()
    metrics: dict[str, Any] = {}
    try:
        comp = compose_gateway(conn, world.artifacts["ok"], tag="r1-03-r1-04a")
        receipts_before = len(receipt_ids(world.bootstrap))
        forged = str(uuid.uuid4())
        item = build_item(world, effect_a, attempt_id=forged)
        effect_events_before = count_effect_events(world.bootstrap, effect_a["effect_id"])
        result = sent(comp, item)
        metrics["different_attempt_id"] = {
            "forged_attempt_id": forged,
            "decision": decision(comp),
            "result": {
                "disposition": result.disposition,
                "settlement": result.settlement,
                "replayed": result.replayed,
                "debt": dict(result.residual_debt) if result.residual_debt else None,
            },
            "execute_calls": comp.transaction.execute_calls,
            "invoker_calls": comp.invoker.execute_calls,
            "events_for_forged": count_events(world.bootstrap, forged),
            "effect_events_before": effect_events_before,
            "effect_events_after": count_effect_events(
                world.bootstrap, effect_a["effect_id"]
            ),
            "receipts_after": len(receipt_ids(world.bootstrap)),
            "receipts_before": receipts_before,
        }
        check(decision(comp)["decision"] == "refused", "forged attempt id refused")
        check(decision(comp)["reason"] == ha.REASON_ATTEMPT_CONFLICT, f"reason {decision(comp)['reason']}")
        check(result.disposition == "send_uncertain", "forged attempt id withheld uncertain")
        check(result.settlement == "withheld", "forged attempt id withheld")
        check(comp.transaction.execute_calls == 0, "forged attempt id zero execute")
        check(comp.invoker.execute_calls == 0, "forged attempt id zero execute_step")
        check(count_events(world.bootstrap, forged) == 0, "forged attempt id wrote no event")
        check(
            count_effect_events(world.bootstrap, effect_a["effect_id"])
            == effect_events_before,
            "forged attempt id added no event for the effect",
        )
        check(len(receipt_ids(world.bootstrap)) == receipts_before, "forged attempt id no receipt")
    finally:
        conn.close()

    # (b) same attempt id, different request_digest -> conflict/event_conflict.
    effect_b = new_fixture_effect(world)
    conn = world.connect_runtime()
    try:
        comp = compose_gateway(conn, world.artifacts["ok"], tag="r1-03-r1-04b")
        first_item = build_item(world, effect_b)
        prepared = prepare_only(comp, first_item)
        check(str(prepared["admission"].decision) == "fresh", "prepared fixture fresh")
        attempt_id = str(prepared["admission"].attempt_id)
        receipts_before = len(receipt_ids(world.bootstrap))
        conflicting = build_item(world, effect_b, input_bytes=b'{"n":2}')
        result = sent(comp, conflicting)
        metrics["different_request_digest"] = {
            "decision": decision(comp),
            "result": {
                "disposition": result.disposition,
                "settlement": result.settlement,
                "replayed": result.replayed,
                "debt": dict(result.residual_debt) if result.residual_debt else None,
            },
            "execute_calls": comp.transaction.execute_calls,
            "events": count_events(world.bootstrap, attempt_id),
            "stream": count_stream(world.bootstrap, attempt_id),
            "receipts_after": len(receipt_ids(world.bootstrap)),
            "receipts_before": receipts_before,
        }
        check(decision(comp)["decision"] == "conflict", f"digest change conflict {decision(comp)}")
        check(decision(comp)["reason"] == ha.REASON_EVENT_CONFLICT, "event_conflict reason")
        check(result.disposition == "send_uncertain", "digest conflict withheld uncertain")
        check(result.settlement == "withheld", "digest conflict withheld")
        check(comp.transaction.execute_calls == 0, "digest conflict zero execute")
        check(comp.invoker.execute_calls == 0, "digest conflict zero execute_step")
        check(count_events(world.bootstrap, attempt_id) == 1, "only the prepared event exists")
        check(len(receipt_ids(world.bootstrap)) == receipts_before, "digest conflict no receipt")
    finally:
        conn.close()
    return metrics


def case_r1_05(world: World) -> dict[str, Any]:
    effect = new_fixture_effect(world, owner="r1-03-old-owner")
    stale_token = dict(effect)
    updated = reclaim_effect(world, effect, owner="r1-03-new-owner")
    conn = world.connect_runtime()
    try:
        comp = compose_gateway(conn, world.artifacts["ok"], tag="r1-03-r1-05")
        item = build_item(world, stale_token, owner="r1-03-old-owner")
        receipts_before = len(receipt_ids(world.bootstrap))
        effect_events_before = count_effect_events(world.bootstrap, effect["effect_id"])
        result = sent(comp, item)
        attempt_id = ha.derive_attempt_id(str(effect["effect_id"]), 1, 1)
        metrics = {
            "old_token": {"attempt": stale_token["attempt"], "fence": stale_token["fence"], "owner": stale_token["owner"]},
            "current_token": updated,
            "decision": decision(comp),
            "result": {
                "disposition": result.disposition,
                "settlement": result.settlement,
                "replayed": result.replayed,
                "debt": dict(result.residual_debt) if result.residual_debt else None,
            },
            "execute_calls": comp.transaction.execute_calls,
            "invoker_calls": comp.invoker.execute_calls,
            "events": count_events(world.bootstrap, attempt_id),
            "effect_events_before": effect_events_before,
            "effect_events_after": count_effect_events(world.bootstrap, effect["effect_id"]),
            "receipts_before": receipts_before,
            "receipts_after": len(receipt_ids(world.bootstrap)),
            "effect": effect_state(world.bootstrap, str(effect["effect_id"])),
        }
        check(decision(comp)["decision"] == "stale", f"old token stale {decision(comp)}")
        check(decision(comp)["reason"] == ha.REASON_STALE_CLAIM, "stale_claim reason")
        check(result.disposition == "send_uncertain", "stale withheld uncertain")
        check(result.settlement == "withheld", "stale withheld")
        check(comp.transaction.execute_calls == 0, "stale zero execute")
        check(comp.invoker.execute_calls == 0, "stale zero execute_step")
        check(metrics["events"] == 0, "stale wrote no event")
        check(
            metrics["effect_events_after"] == metrics["effect_events_before"],
            "stale added no event for the effect",
        )
        check(metrics["receipts_after"] == receipts_before, "stale no receipt")
        check(metrics["effect"]["status"] == "claimed", "effect still claimed by the new token")
        check(metrics["effect"]["attempt"] == updated["attempt"], "effect attempt advanced")
        return metrics
    finally:
        conn.close()


def case_r1_06(world: World) -> dict[str, Any]:
    metrics: dict[str, Any] = {"unit": {}}
    identity = _make_identity(world, effect_id=str(uuid.uuid4()))
    record = ha.build_attempt_record(identity)

    # Missing frozen target field.
    broken = {key: value for key, value in record.items() if key != "build_id"}
    try:
        ha.AttemptIdentity.from_record(broken)
        check(False, "missing build_id must raise")
    except ha.AttemptIdentityError as exc:
        metrics["unit"]["missing_target_field"] = exc.reason
        check(exc.reason == ha.REASON_MISSING_TARGET_FIELD, f"missing target reason {exc.reason}")

    # Non-s1 profile.
    try:
        ha.FrozenTarget(
            profile="s3_process",
            build_id=identity.target.build_id,
            logical_artifact_id=identity.target.logical_artifact_id,
            abi_version=identity.target.abi_version,
            contract_digest=identity.target.contract_digest,
            descriptor_digest=identity.target.descriptor_digest,
            budget_digest=identity.target.budget_digest,
        )
        check(False, "s3 profile must raise")
    except ha.AttemptIdentityError as exc:
        metrics["unit"]["non_s1_profile"] = exc.reason
        check(exc.reason == ha.REASON_PROFILE_NOT_ADMITTED, f"s3 reason {exc.reason}")

    # Non-dispatch request kind: refused before any database traffic.
    model_identity = _make_identity(world, effect_id=str(uuid.uuid4()), request_kind="observe")
    model_record = ha.build_attempt_record(model_identity)
    conn = world.connect_runtime()
    try:
        admission = ha.SqlAttemptAdmission(conn)
        refused = admission.admit(model_record, b"")
        metrics["unit"]["non_dispatch_kind"] = {
            "decision": str(refused.decision),
            "reason": refused.reason,
        }
        check(str(refused.decision) == "refused", "non-dispatch refused")
        check(refused.reason == ha.REASON_OPERATION_NOT_ALLOWED, f"non-dispatch reason {refused.reason}")
        check(not refused.may_execute, "non-dispatch may not execute")

        # Non tool_call / listener kinds are refused by the gateway itself.
        comp = compose_gateway(conn, world.artifacts["ok"], tag="r1-03-r1-06")
        effect = new_fixture_effect(world)
        listener = build_item(world, effect)
        listener = GatewayDispatch(
            effect_id=listener.effect_id,
            run_id=listener.run_id,
            kind="listener_call",
            input=dict(listener.input),
            context=dict(listener.context),
        )
        listener_result = sent(comp, listener)
        model = GatewayDispatch(
            effect_id=effect["effect_id"],
            run_id=world.run_id,
            kind="model_call",
            input={"key": TOOL_KEY, "op": "invoke", "input": b"{}"},
            context={},
        )
        model_result = sent(comp, model)
        metrics["unit"]["listener_call"] = {
            "disposition": listener_result.disposition,
            "code": (listener_result.error or {}).get("code"),
        }
        metrics["unit"]["other_kind"] = {
            "disposition": model_result.disposition,
            "code": (model_result.error or {}).get("code"),
        }
        check(listener_result.disposition == "responded_error", "listener_call refused")
        check(
            (listener_result.error or {}).get("code") == hg.LISTENER_NOT_SUPPORTED_IN_H2A,
            f"listener code {listener_result.error}",
        )
        check(model_result.disposition == "responded_error", "model_call refused")
        check(
            (model_result.error or {}).get("code") == hg.OPERATION_NOT_ALLOWED,
            f"other kind code {model_result.error}",
        )
        check(comp.invoker.execute_calls == 0, "r1-06 zero execute_step")
        check(comp.transaction.execute_calls == 0, "r1-06 zero T2 execute")
        metrics["execute_calls"] = 0
        metrics["invoker_calls"] = 0
    finally:
        conn.close()
    return metrics


def case_r1_07(world: World) -> dict[str, Any]:
    metrics: dict[str, Any] = {"unit": {}}
    for label, fold in (
        ("integrity_flag", {"integrity_error": True, "reason": "cross_identity"}),
        ("completed_without_outcome", {"execution_state": "completed", "outcome": None}),
        ("unknown_state", {"execution_state": "bogus"}),
        ("sequence_gap", {"integrity_error": True, "reason": "sequence_gap"}),
    ):
        decision_value = str(ha.classify_fold(fold))
        metrics["unit"][label] = decision_value
        check(decision_value == "integrity_error", f"{label} -> integrity_error ({decision_value})")
    refused_decision, refused_reason = ha.map_disposition("refused", "integrity_error")
    check(str(refused_decision) == "integrity_error", "refused/integrity_error mapping")
    check(refused_reason == ha.REASON_INTEGRITY_ERROR, "refused/integrity_error reason")

    # Live cross identity: the dispatched payload's binding_digest disagrees with
    # the committed prepared identity, so the append refuses with state_conflict.
    effect = new_fixture_effect(world)
    conn = world.connect_runtime()
    try:
        comp = compose_gateway(
            conn,
            world.artifacts["ok"],
            tag="r1-03-r1-07",
            transaction_cls=CrossIdentityTransaction,
        )
        item = build_item(world, effect)
        receipts_before = len(receipt_ids(world.bootstrap))
        result = sent(comp, item)
        attempt_id = str(prepare_attempt_id(comp, item))
        events = event_rows(world.bootstrap, attempt_id)
        failure = comp.transaction.last_failure
        metrics["live_cross_identity"] = {
            "decision": decision(comp),
            "result": {
                "disposition": result.disposition,
                "settlement": result.settlement,
                "debt": dict(result.residual_debt) if result.residual_debt else None,
            },
            "failure": {
                "reason": getattr(failure, "reason", None),
                "detail": getattr(failure, "detail", None),
            },
            "execute_calls": comp.transaction.execute_calls,
            "invoker_calls": comp.invoker.execute_calls,
            "commits": comp.transaction.commits,
            "rollbacks": comp.transaction.rollbacks,
            "events": len(events),
            "effect_events": count_effect_events(world.bootstrap, effect["effect_id"]),
            "stream": count_stream(world.bootstrap, attempt_id),
            "receipts_before": receipts_before,
            "receipts_after": len(receipt_ids(world.bootstrap)),
            "effect": effect_state(world.bootstrap, str(effect["effect_id"])),
        }
        check(result.disposition == "send_uncertain", "cross identity withheld uncertain")
        check(result.settlement == "withheld", "cross identity withheld")
        check(comp.transaction.execute_calls == 0, "cross identity zero execute")
        check(comp.invoker.execute_calls == 0, "cross identity zero execute_step")
        check(comp.transaction.commits == 0 and comp.transaction.rollbacks == 1, "cross identity rolled back")
        check(
            getattr(failure, "reason", None) == hd.EVENT_APPEND_FAILED,
            f"cross identity failure {getattr(failure, 'reason', None)}",
        )
        check("state_conflict" in str(getattr(failure, "detail", "")), "state_conflict detail")
        check(len(events) == 1 and events[0]["kind"] == hc.PREPARED_EVENT, "prepared kept only")
        check(
            metrics["live_cross_identity"]["effect_events"] == 1,
            "cross identity wrote only the prepared event for the effect",
        )
        check(len(receipt_ids(world.bootstrap)) == receipts_before, "cross identity no receipt")
        metrics["live_cross_identity"]["execute"] = 0
        return metrics
    finally:
        conn.close()


def prepare_attempt_id(comp: SimpleNamespace, item: GatewayDispatch) -> str:
    claim = comp.gateway._extract_claim(item, comp.owner)
    check(claim is not None, "attempt id claim parses")
    return str(claim["harness_attempt_id"])


def case_r1_08(world: World) -> dict[str, Any]:
    metrics: dict[str, Any] = {}

    # (a) prepared-only -> pending.
    effect = new_fixture_effect(world)
    conn = world.connect_runtime()
    try:
        comp = compose_gateway(conn, world.artifacts["ok"], tag="r1-03-r1-08a")
        item = build_item(world, effect)
        prepared = prepare_only(comp, item)
        attempt_id = str(prepared["admission"].attempt_id)
        receipts_before = len(receipt_ids(world.bootstrap))
        result = sent(comp, item)
        metrics["prepared_only"] = {
            "decision": decision(comp),
            "result": {
                "disposition": result.disposition,
                "settlement": result.settlement,
                "debt": dict(result.residual_debt) if result.residual_debt else None,
            },
            "fold": comp.sql_admission.refold(attempt_id),
            "execute_calls": comp.transaction.execute_calls,
            "invoker_calls": comp.invoker.execute_calls,
            "events": count_events(world.bootstrap, attempt_id),
            "receipts_before": receipts_before,
            "receipts_after": len(receipt_ids(world.bootstrap)),
            "effect": effect_state(world.bootstrap, str(effect["effect_id"])),
        }
        check(decision(comp)["decision"] == "pending", f"prepared-only pending {decision(comp)}")
        check(decision(comp)["reason"] == ha.REASON_ATTEMPT_PENDING, "attempt_pending reason")
        check(result.disposition == "send_uncertain", "prepared-only uncertain")
        check(result.settlement == "withheld", "prepared-only withheld")
        check((result.residual_debt or {}).get("reason") == hg.ATTEMPT_PENDING, "pending debt reason")
        check(comp.transaction.execute_calls == 0, "prepared-only zero execute")
        check(comp.invoker.execute_calls == 0, "prepared-only zero execute_step")
        check(count_events(world.bootstrap, attempt_id) == 1, "prepared-only one event")
        check(len(receipt_ids(world.bootstrap)) == receipts_before, "prepared-only no receipt")
    finally:
        conn.close()

    # (b) dispatched-only -> unknown.
    effect = new_fixture_effect(world)
    conn = world.connect_runtime()
    try:
        comp = compose_gateway(conn, world.artifacts["ok"], tag="r1-03-r1-08b")
        item = build_item(world, effect)
        prepared = prepare_only(comp, item)
        attempt_id = str(prepared["admission"].attempt_id)
        dispatched_record = ha.build_attempt_record(
            ha.AttemptIdentity.from_record(prepared["record"]),
            event_kinds=(hc.DISPATCHED_EVENT,),
            state_revision=0,
        )
        request = comp.recorder.request_for_event(
            hc.DISPATCHED_EVENT, dispatched_record, expected_entity_seq=1
        )
        response = append_event(conn, json.loads(request.decode("utf-8")))
        conn.commit()
        check(response.get("disposition") == "committed", f"dispatched fixture {response}")
        receipts_before = len(receipt_ids(world.bootstrap))
        result = sent(comp, item)
        metrics["dispatched_only"] = {
            "decision": decision(comp),
            "result": {
                "disposition": result.disposition,
                "settlement": result.settlement,
                "debt": dict(result.residual_debt) if result.residual_debt else None,
            },
            "fold": comp.sql_admission.refold(attempt_id),
            "execute_calls": comp.transaction.execute_calls,
            "invoker_calls": comp.invoker.execute_calls,
            "events": count_events(world.bootstrap, attempt_id),
            "receipts_before": receipts_before,
            "receipts_after": len(receipt_ids(world.bootstrap)),
            "effect": effect_state(world.bootstrap, str(effect["effect_id"])),
        }
        check(decision(comp)["decision"] == "unknown", f"dispatched-only unknown {decision(comp)}")
        check(decision(comp)["reason"] == ha.REASON_ATTEMPT_UNKNOWN, "attempt_unknown reason")
        check(result.disposition == "send_uncertain", "dispatched-only uncertain")
        check(result.settlement == "withheld", "dispatched-only withheld")
        check((result.residual_debt or {}).get("reason") == hg.ATTEMPT_UNKNOWN, "unknown debt reason")
        check(comp.transaction.execute_calls == 0, "dispatched-only zero execute")
        check(comp.invoker.execute_calls == 0, "dispatched-only zero execute_step")
        check(count_events(world.bootstrap, attempt_id) == 2, "dispatched-only two events")
        check(len(receipt_ids(world.bootstrap)) == receipts_before, "dispatched-only no receipt")
    finally:
        conn.close()
    return metrics


def case_r1_09(world: World) -> dict[str, Any]:
    effect = new_tool_call(world, "r1-09")
    conn = world.connect_runtime()
    try:
        comp = compose_gateway(conn, world.artifacts["ok"], tag="r1-03-r1-09")
        item = build_item(world, effect)
        receipts_before = len(receipt_ids(world.bootstrap))
        first = sent(comp, item)
        attempt_id = decision(comp)["attempt_id"]
        check(first.disposition == "responded_ok", "first dispatch ok")

        terminal = comp.sql_admission.read_terminal_payload(attempt_id)
        check(isinstance(terminal, Mapping), "terminal payload exists")
        committed = comp.sql_admission.read_committed_outcome(
            str(effect["effect_id"]), 1, 1, terminal
        )
        check(committed is not None, f"committed outcome readable ({comp.sql_admission.rejection_detail})")
        state = effect_state(world.bootstrap, str(effect["effect_id"]))
        exact_value = state["outcome"]["body"]["result"]
        recomputed = hp.output_digest(canonical_json_bytes(dict(exact_value)))
        receipts_after_first = len(receipt_ids(world.bootstrap))
        second = sent(comp, item)
        metrics = {
            "terminal_payload": {
                "outcome": terminal.get("outcome"),
                "output_digest": terminal.get("output_digest"),
                "receipt_digest": terminal.get("receipt_digest"),
                "step_execution_id": terminal.get("step_execution_id"),
                "reason_code": terminal.get("reason_code"),
            },
            "effects_outcome": state["outcome"],
            "effects_outcome_digest": state["outcome_digest"],
            "effects_status": state["status"],
            "committed_outcome": {
                "effect_status": committed.effect_status,
                "value": committed.value,
                "output_digest": committed.output_digest,
                "receipt_digest": committed.receipt_digest,
                "outcome_digest": committed.outcome_digest,
                "step_execution_id": committed.step_execution_id,
            },
            "recomputed_output_digest": recomputed,
            "second": {
                "decision": decision(comp),
                "disposition": second.disposition,
                "settlement": second.settlement,
                "replayed": second.replayed,
                "value": second.value,
            },
            "execute_calls": comp.transaction.execute_calls,
            "invoker_calls": comp.invoker.execute_calls,
            "receipts_before": receipts_before,
            "receipts_after_first": receipts_after_first,
            "receipts_after_second": len(receipt_ids(world.bootstrap)),
        }
        check(recomputed == terminal.get("output_digest"), "output_digest binds to effects.outcome")
        check(committed.output_digest == terminal.get("output_digest"), "committed digest binding")
        check(committed.receipt_digest == state["outcome_digest"], "receipt_digest binds effects.outcome_digest")
        check(committed.outcome_digest == state["outcome_digest"], "outcome_digest matches effects row")
        check(committed.value == exact_value, "committed value is the exact business result")
        check(decision(comp)["decision"] == "replay", "second decision replay")
        check(second.disposition == "responded_ok", f"second disposition {second.disposition}")
        check(second.replayed is True, "second replayed")
        check(second.settlement == "withheld", "replay withheld")
        check(second.value == exact_value, "replay returns the exact committed value")
        check(second.value == {"status": "ok", "output": {"value": 1}, "usage": None}, "exact expected value")
        check(comp.transaction.execute_calls == 1, "replay did not execute")
        check(comp.invoker.execute_calls == 1, "one execute_step total")
        check(len(receipt_ids(world.bootstrap)) == receipts_after_first, "replay added no receipt")
        return metrics
    finally:
        conn.close()


def case_r1_10(world: World) -> dict[str, Any]:
    metrics: dict[str, Any] = {}

    # (a) terminal failed (real G5 lane whose public output is not a Harness
    # response, so the Host maps it to invalid_response and settles failed).
    effect = new_tool_call(world, "r1-10-failed")
    conn = world.connect_runtime()
    try:
        comp = compose_gateway(conn, world.artifacts["garbage"], tag="r1-03-r1-10a")
        item = build_item(world, effect)
        receipts_before = len(receipt_ids(world.bootstrap))
        first = sent(comp, item)
        attempt_id = decision(comp)["attempt_id"]
        state = effect_state(world.bootstrap, str(effect["effect_id"]))
        terminal = comp.sql_admission.read_terminal_payload(attempt_id)
        receipts_after_first = len(receipt_ids(world.bootstrap))
        second = sent(comp, item)
        metrics["failed"] = {
            "first": {
                "disposition": first.disposition,
                "error": dict(first.error) if first.error else None,
                "settlement": first.settlement,
            },
            "terminal": {
                "outcome": (terminal or {}).get("outcome"),
                "reason_code": (terminal or {}).get("reason_code"),
            },
            "effects": {"status": state["status"], "outcome": state["outcome"]},
            "second": {
                "decision": decision(comp),
                "disposition": second.disposition,
                "error": dict(second.error) if second.error else None,
                "replayed": second.replayed,
                "settlement": second.settlement,
            },
            "execute_calls": comp.transaction.execute_calls,
            "invoker_calls": comp.invoker.execute_calls,
            "receipts": {
                "before": receipts_before,
                "after_first": receipts_after_first,
                "after_second": len(receipt_ids(world.bootstrap)),
            },
        }
        check(first.disposition == "responded_error", f"failed lane disposition {first.disposition}")
        check((first.error or {}).get("code") == "invalid_response", f"failed lane code {first.error}")
        check(first.settlement == "withheld", "failed lane withheld")
        check(state["status"] == "failed", f"effect failed ({state['status']})")
        check((terminal or {}).get("outcome") == "failed", "terminal outcome failed")
        check((terminal or {}).get("reason_code") == "invalid_response", "terminal reason invalid_response")
        check(receipts_after_first == receipts_before + 1, "failed lane one receipt")
        failed_step_ids = [
            document.get("step_execution_id")
            for document in comp.invoker.documents
            if isinstance(document, Mapping)
        ]
        metrics["failed"]["executed_step_ids"] = failed_step_ids
        check(
            bool(failed_step_ids)
            and failed_step_ids[0] in receipt_ids(world.bootstrap),
            "failed lane step id matches a receipt",
        )
        check(decision(comp)["decision"] == "replay", "failed replay decision")
        check(second.disposition == "responded_error", f"failed replay disposition {second.disposition}")
        check((second.error or {}).get("code") == "invalid_response", "failed replay code from committed facts")
        check(second.replayed is True and second.settlement == "withheld", "failed replay withheld")
        check(comp.transaction.execute_calls == 1, "failed replay did not execute")
        check(comp.invoker.execute_calls == 1, "failed lane one execute_step")
        check(len(receipt_ids(world.bootstrap)) == receipts_after_first, "failed replay no receipt")
    finally:
        conn.close()

    # (b) terminal not_sent: no real G5 lane produces known_not_sent, so the
    # committed not_sent facts are written through the real T2 settlement path
    # (advance_v2 v2 not_sent + terminal) without calling G5.
    effect = new_tool_call(world, "r1-10-notsent")
    conn = world.connect_runtime()
    try:
        comp = compose_gateway(
            conn,
            world.artifacts["ok"],
            tag="r1-03-r1-10b",
            transaction_cls=NotSentTransaction,
        )
        item = build_item(world, effect)
        receipts_before = len(receipt_ids(world.bootstrap))
        result = sent(comp, item)
        attempt_id = decision(comp)["attempt_id"]
        state = effect_state(world.bootstrap, str(effect["effect_id"]))
        terminal = comp.sql_admission.read_terminal_payload(attempt_id)
        receipts_after_first = len(receipt_ids(world.bootstrap))
        second = sent(comp, item)
        metrics["not_sent"] = {
            "first": {
                "disposition": result.disposition,
                "settlement": result.settlement,
            },
            "terminal": {
                "outcome": (terminal or {}).get("outcome"),
                "reason_code": (terminal or {}).get("reason_code"),
            },
            "effects": {"status": state["status"], "outcome": state["outcome"]},
            "second": {
                "decision": decision(comp),
                "disposition": second.disposition,
                "replayed": second.replayed,
                "settlement": second.settlement,
            },
            "execute_calls": comp.transaction.execute_calls,
            "invoker_calls": comp.invoker.execute_calls,
            "commits": comp.transaction.commits,
            "events": len(event_rows(world.bootstrap, attempt_id)),
            "receipts": {
                "before": receipts_before,
                "after_first": receipts_after_first,
                "after_second": len(receipt_ids(world.bootstrap)),
            },
            "provenance": "fixture_terminal_not_sent_via_real_T2_settlement",
        }
        check(result.disposition == "known_not_sent", f"not_sent disposition {result.disposition}")
        check(result.settlement == "withheld", "not_sent fixture withheld")
        check(comp.transaction.execute_calls == 0, "not_sent fixture zero G5 execute")
        check(comp.invoker.execute_calls == 0, "not_sent fixture zero execute_step")
        check(comp.transaction.commits == 1, "not_sent fixture one commit")
        check(state["status"] == "not_sent", f"effect not_sent ({state['status']})")
        check(state["outcome"] is None, "not_sent effect outcome NULL")
        check((terminal or {}).get("outcome") == "not_sent", "terminal outcome not_sent")
        check((terminal or {}).get("reason_code") == "execution_interrupted", "terminal reason")
        check(decision(comp)["decision"] == "replay", "not_sent replay decision")
        check(second.disposition == "known_not_sent", f"not_sent replay disposition {second.disposition}")
        check(second.replayed is True and second.settlement == "withheld", "not_sent replay withheld")
        check(comp.transaction.execute_calls == 0, "not_sent replay zero execute")
        check(len(receipt_ids(world.bootstrap)) == receipts_before, "not_sent no receipt")
    finally:
        conn.close()
    return metrics


def case_r1_11(world: World) -> dict[str, Any]:
    # Create a committed succeeded attempt to replay.
    effect = new_tool_call(world, "r1-11")
    conn = world.connect_runtime()
    attempt_id = ""
    try:
        comp = compose_gateway(conn, world.artifacts["ok"], tag="r1-03-r1-11")
        item = build_item(world, effect)
        result = sent(comp, item)
        check(result.disposition == "responded_ok", "r1-11 setup dispatch ok")
        attempt_id = decision(comp)["attempt_id"]
        terminal = comp.sql_admission.read_terminal_payload(attempt_id)
        check(isinstance(terminal, Mapping), "r1-11 terminal exists")
        receipts_before = len(receipt_ids(world.bootstrap))
    finally:
        conn.close()

    reader_login = "v29c_" + uuid.uuid4().hex[:20]
    with world.bootstrap.cursor() as cursor:
        cursor.execute(
            "CREATE ROLE " + reader_login
            + " LOGIN INHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS"
        )
        cursor.execute("GRANT USAGE ON SCHEMA v29_cordis TO " + reader_login)
        cursor.execute("GRANT SELECT ON v29_cordis.events TO " + reader_login)
    world.bootstrap.commit()
    reader = world.cluster.connect(login=reader_login)
    try:
        restricted = ha.SqlAttemptAdmission(reader)
        terminal = restricted.read_terminal_payload(attempt_id)
        check(isinstance(terminal, Mapping), "restricted reader can read events")
        committed = restricted.read_committed_outcome(
            str(effect["effect_id"]), 1, 1, terminal
        )
        metrics: dict[str, Any] = {
            "reader_login": reader_login,
            "effects_select": bool(
                scalar(
                    world.bootstrap,
                    "SELECT has_table_privilege(%s, 'v29_cordis.effects', 'SELECT')",
                    (reader_login,),
                )
            ),
            "events_select": bool(
                scalar(
                    world.bootstrap,
                    "SELECT has_table_privilege(%s, 'v29_cordis.events', 'SELECT')",
                    (reader_login,),
                )
            ),
            "committed_outcome": None if committed is None else committed.effect_status,
            "rejection_reason": restricted.rejection_reason,
            "rejection_detail": restricted.rejection_detail,
            "read_only_path_execute_calls": 0,
            "receipts_before": receipts_before,
        }
        check(metrics["effects_select"] is False, "reader cannot SELECT effects")
        check(metrics["events_select"] is True, "reader can SELECT events")
        check(committed is None, "no synthesized outcome")
        check(restricted.rejection_reason == ha.REASON_REPLAY_UNAVAILABLE, f"replay_unavailable {restricted.rejection_reason}")
        check(restricted.rejection_detail is not None, "rejection detail recorded")
    finally:
        reader.close()

    # Gateway path: the T1 decision replays but the committed-outcome reader is
    # unavailable, so the send is withheld as replay_unavailable with zero execute.
    conn = world.connect_runtime()
    reader = world.cluster.connect(login=reader_login)
    try:
        restricted = ha.SqlAttemptAdmission(reader)
        item = build_item(world, effect)
        comp = compose_gateway(
            conn,
            world.artifacts["ok"],
            tag="r1-03-r1-11b",
            admission_port=lambda inner: RestrictedReplayPort(inner, restricted),
        )
        result = sent(comp, item)
        metrics["gateway"] = {
            "decision": decision(comp),
            "disposition": result.disposition,
            "settlement": result.settlement,
            "debt": dict(result.residual_debt) if result.residual_debt else None,
            "execute_calls": comp.transaction.execute_calls,
            "invoker_calls": comp.invoker.execute_calls,
            "receipts_after": len(receipt_ids(world.bootstrap)),
        }
        check(decision(comp)["decision"] == "replay", f"gateway replay decision {decision(comp)}")
        check(result.disposition == "send_uncertain", f"replay_unavailable disposition {result.disposition}")
        check(result.settlement == "withheld", "replay_unavailable withheld")
        check((result.residual_debt or {}).get("reason") == hg.REPLAY_UNAVAILABLE, "replay_unavailable reason")
        check(comp.transaction.execute_calls == 0, "replay_unavailable zero execute")
        check(comp.invoker.execute_calls == 0, "replay_unavailable zero execute_step")
        check(len(receipt_ids(world.bootstrap)) == receipts_before, "replay_unavailable no receipt")
    finally:
        reader.close()
        conn.close()
    return metrics


class RestrictedReplayPort:
    def __init__(self, real_admission: Any, restricted_reader: Any) -> None:
        self.real_admission = real_admission
        self.restricted_reader = restricted_reader
        self.decisions: list[dict[str, Any]] = []

    def admit(self, *args: Any, **kwargs: Any) -> Any:
        result = self.real_admission.admit(*args, **kwargs)
        self.decisions.append(
            {
                "attempt_id": getattr(result, "attempt_id", None),
                "decision": str(getattr(result, "decision", None)),
                "reason": getattr(result, "reason", None),
                "disposition": getattr(result, "disposition", None),
                "entity_seq": getattr(result, "entity_seq", None),
            }
        )
        return result

    def read_terminal_payload(self, attempt_id: str) -> Any:
        return self.restricted_reader.read_terminal_payload(attempt_id)

    def read_committed_outcome(self, *args: Any, **kwargs: Any) -> Any:
        return self.restricted_reader.read_committed_outcome(*args, **kwargs)

    @property
    def rejection_detail(self) -> Any:
        return getattr(self.restricted_reader, "rejection_detail", None)


def case_r1_12(world: World) -> dict[str, Any]:
    effect = new_fixture_effect(world)
    conn = world.connect_runtime()
    try:
        comp = compose_gateway(conn, world.artifacts["ok"], tag="r1-03-r1-12")
        item = build_item(world, effect)
        prepared = prepare_only(comp, item)
        attempt_id = str(prepared["admission"].attempt_id)
        events_before = count_events(world.bootstrap, attempt_id)
        stream_before = count_stream(world.bootstrap, attempt_id)
        replay = comp.sql_admission.admit(
            prepared["record"], prepared["prepared"], claim_owner=prepared["claim"]["owner"]
        )
        metrics = {
            "decision": str(replay.decision),
            "disposition": replay.disposition,
            "reason": replay.reason,
            "events_before": events_before,
            "events_after": count_events(world.bootstrap, attempt_id),
            "stream_before": stream_before,
            "stream_after": count_stream(world.bootstrap, attempt_id),
            "fold": comp.sql_admission.refold(attempt_id),
        }
        check(str(replay.decision) == "pending", f"event replay classifies pending {replay.decision}")
        check(replay.disposition == "replay", f"append replay disposition {replay.disposition}")
        check(metrics["events_after"] == events_before == 1, "no second event")
        check(metrics["stream_after"] == stream_before == 1, "no second stream row")
        return metrics
    finally:
        conn.close()


def case_r1_13(world: World) -> dict[str, Any]:
    effect = new_fixture_effect(world)
    conn = world.connect_runtime()
    try:
        comp = compose_gateway(conn, world.artifacts["ok"], tag="r1-03-r1-13")
        item = build_item(world, effect)
        prepared = prepare_only(comp, item)
        attempt_id = str(prepared["admission"].attempt_id)
        events_before = count_events(world.bootstrap, attempt_id)
        stream_before = count_stream(world.bootstrap, attempt_id)
        mutated = dict(prepared["record"])
        mutated["request_digest"] = DIGEST_D
        mutated["input_digest"] = DIGEST_E
        mutated_prepared = comp.recorder.prepared_request(mutated, expected_entity_seq=0)
        conflict = comp.sql_admission.admit(
            mutated, mutated_prepared, claim_owner=prepared["claim"]["owner"]
        )
        metrics = {
            "decision": str(conflict.decision),
            "disposition": conflict.disposition,
            "reason": conflict.reason,
            "events_before": events_before,
            "events_after": count_events(world.bootstrap, attempt_id),
            "stream_before": stream_before,
            "stream_after": count_stream(world.bootstrap, attempt_id),
            "fold": comp.sql_admission.refold(attempt_id),
        }
        check(str(conflict.decision) == "conflict", f"conflict decision {conflict.decision}")
        check(conflict.disposition == "conflict", f"conflict disposition {conflict.disposition}")
        check(conflict.reason == ha.REASON_EVENT_CONFLICT, f"event_conflict reason {conflict.reason}")
        check(metrics["events_after"] == events_before == 1, "conflict wrote no event")
        check(metrics["stream_after"] == stream_before == 1, "conflict wrote no stream row")
        return metrics
    finally:
        conn.close()


def case_r1_14(world: World) -> dict[str, Any]:
    effect = new_tool_call(world, "r1-14")
    conn = world.connect_runtime()
    try:
        comp = compose_gateway(conn, world.artifacts["ok"], tag="r1-03-r1-14")
        item = build_item(world, effect)
        receipts_before = len(receipt_ids(world.bootstrap))
        result = sent(comp, item)
        metrics = settle_metrics(world, comp, effect, result, receipts_before=receipts_before)
        attempt_id = decision(comp)["attempt_id"]
        metrics.update(
            {
                "attempt_id": attempt_id,
                "stages": list(comp.transaction.stages),
                "step_execution_id": metrics["executed_step_ids"][0],
                "receipt_rows": len(receipt_ids(world.bootstrap)) - receipts_before,
                "advance_evidence": {
                    "stages": list(comp.transaction.stages),
                    "settled": metrics["effect"]["settled"],
                },
            }
        )
        check(result.disposition == "responded_ok", "T2 success disposition")
        check(result.settlement == "withheld", "T2 success withheld")
        check(comp.transaction.commits == 1, "T2 one commit")
        check(comp.transaction.rollbacks == 0, "T2 no rollback")
        check(comp.transaction.execute_calls == 1, "T2 one execute")
        check(comp.invoker.execute_calls == 1, "one execute_step")
        check(
            comp.transaction.stages == ["dispatched", "claim", "execute", "advance", "terminal"],
            f"T2 stages {comp.transaction.stages}",
        )
        check(metrics["event_seqs"] == [1, 2, 3], f"event seq {metrics['event_seqs']}")
        check(
            metrics["event_kinds"]
            == [hc.PREPARED_EVENT, hc.DISPATCHED_EVENT, hc.SETTLED_EVENT],
            f"event kinds {metrics['event_kinds']}",
        )
        check(metrics["stream"] == 3, f"three stream entries {metrics['stream']}")
        check(metrics["producer_next_seq"] == 4, f"producer next_seq 4 {metrics['producer_next_seq']}")
        check(metrics["effect"]["status"] == "succeeded" and metrics["effect"]["settled"], "effect settled")
        check(metrics["receipt_rows"] == 1, "exactly one receipt")
        terminal = metrics["terminal"]
        check(
            terminal["payload"].get("receipt_digest") == metrics["effect"]["outcome_digest"],
            "terminal receipt_digest == effects.outcome_digest",
        )
        check(
            terminal["payload"].get("step_execution_id") == metrics["step_execution_id"],
            "terminal step id matches G5",
        )
        check(metrics["step_execution_id"] in receipt_ids(world.bootstrap), "receipt cross-check")
        return metrics
    finally:
        conn.close()


def case_r1_15(world: World) -> dict[str, Any]:
    stages = {
        "dispatched": "after the dispatched event",
        "execute": "after execute_step",
        "cas": "at the CAS stage boundary (no state-bearing guest fixture)",
        "advance": "after advance_v2",
        "terminal": "after the terminal event",
    }
    metrics: dict[str, Any] = {}
    for stage, label in stages.items():
        # Settlement stages need a real run state (advance_v2 -> run_delta); the
        # pre-settlement stages only need a claimed effect and a stream state row.
        if stage in {"advance", "terminal"}:
            effect = new_tool_call(world, f"r1-15-{stage}")
        else:
            effect = new_fixture_effect(world)
        conn = world.connect_runtime()
        try:
            comp = compose_gateway(
                conn,
                world.artifacts["ok"],
                tag=f"r1-03-r1-15-{stage}",
                transaction_cls=StageFailureTransaction,
                transaction_kwargs={"fail_stage": stage},
            )
            item = build_item(world, effect)
            receipts_before = len(receipt_ids(world.bootstrap))
            result = sent(comp, item)
            attempt_id = str(decision(comp)["attempt_id"])
            failure = comp.transaction.last_failure
            observed = settle_metrics(
                world, comp, effect, result, receipts_before=receipts_before
            )
            observed["failure"] = {
                "reason": getattr(failure, "reason", None),
                "detail": getattr(failure, "detail", None),
                "sqlstate": getattr(failure, "sqlstate", None),
            }
            observed["label"] = label
            metrics[stage] = observed
            check(result.disposition == "send_uncertain", f"{stage}: withheld uncertain")
            check(result.settlement == "withheld", f"{stage}: withheld")
            assert_clean_rollback(observed)
            # The dispatched-event failure precedes the G5 call; every later
            # stage has already executed exactly once.
            expected_execute = 0 if stage == "dispatched" else 1
            observed["expected_execute_calls"] = expected_execute
            check(
                comp.transaction.execute_calls == expected_execute,
                f"{stage}: execute calls {comp.transaction.execute_calls} != {expected_execute}",
            )
            check(
                comp.invoker.execute_calls == expected_execute,
                f"{stage}: execute_step {comp.invoker.execute_calls} != {expected_execute}",
            )
            check(observed["stream"] == 1, f"{stage}: prepared stream only")
            check(
                observed["events"][0]["kind"] == hc.PREPARED_EVENT,
                f"{stage}: prepared event kept",
            )
            # A retry must be pending with zero further execution.
            retry = sent(comp, item)
            retry_decision = decision(comp)
            observed["retry"] = {
                "decision": retry_decision,
                "disposition": retry.disposition,
                "execute_calls": comp.transaction.execute_calls,
                "invoker_calls": comp.invoker.execute_calls,
            }
            check(retry_decision["decision"] == "pending", f"{stage}: retry pending {retry_decision}")
            check(
                comp.transaction.execute_calls == expected_execute,
                f"{stage}: retry did not execute",
            )
            check(
                comp.invoker.execute_calls == expected_execute,
                f"{stage}: retry did not call execute_step",
            )
        finally:
            conn.close()
    return metrics


def case_r1_16(world: World) -> dict[str, Any]:
    effect = new_tool_call(world, "r1-16")
    conn = world.connect_runtime()
    try:
        comp = compose_gateway(
            conn,
            world.artifacts["ok"],
            tag="r1-03-r1-16",
            execution_port=AckLossExecution,
        )
        item = build_item(world, effect)
        receipts_before = len(receipt_ids(world.bootstrap))
        lost = sent(comp, item)
        attempt_id = str(decision(comp)["attempt_id"])
        metrics = {
            "lost": {
                "disposition": lost.disposition,
                "settlement": lost.settlement,
                "debt": dict(lost.residual_debt) if lost.residual_debt else None,
                "decision": decision(comp),
            },
            "transaction": {
                "commits": comp.transaction.commits,
                "rollbacks": comp.transaction.rollbacks,
                "execute_calls": comp.transaction.execute_calls,
                "stages": list(comp.transaction.stages),
            },
            "receipts_before": receipts_before,
            "receipts_after_ack_loss": len(receipt_ids(world.bootstrap)),
            "executed_step_ids": [
                document.get("step_execution_id")
                for document in comp.invoker.documents
                if isinstance(document, Mapping)
            ],
            "events_after_ack_loss": count_events(world.bootstrap, attempt_id),
            "effect_after_ack_loss": effect_state(world.bootstrap, str(effect["effect_id"])),
        }
        check(lost.disposition == "send_uncertain", f"ACK loss disposition {lost.disposition}")
        check(lost.settlement == "withheld", "ACK loss withheld")
        check(comp.transaction.commits == 1, "ACK loss commit happened exactly once")
        check(comp.transaction.execute_calls == 1, "ACK loss one execute")
        check(comp.invoker.execute_calls == 1, "ACK loss one execute_step")
        check(
            metrics["receipts_after_ack_loss"] == receipts_before + 1,
            "ACK loss committed one receipt",
        )
        check(metrics["events_after_ack_loss"] == 3, "ACK loss committed three events")
        check(
            bool(metrics["executed_step_ids"])
            and metrics["executed_step_ids"][0] in receipt_ids(world.bootstrap),
            "ACK loss step id matches the committed receipt",
        )
        check(metrics["effect_after_ack_loss"]["status"] == "succeeded", "ACK loss effect committed")
    finally:
        conn.close()

    conn = world.connect_runtime()
    try:
        retry_comp = compose_gateway(conn, world.artifacts["ok"], tag="r1-03-r1-16-retry")
        item = build_item(world, effect)
        retry = sent(retry_comp, item)
        metrics["retry"] = {
            "decision": decision(retry_comp),
            "disposition": retry.disposition,
            "replayed": retry.replayed,
            "settlement": retry.settlement,
            "value": retry.value,
            "execute_calls": retry_comp.transaction.execute_calls,
            "invoker_calls": retry_comp.invoker.execute_calls,
            "receipts_after": len(receipt_ids(world.bootstrap)),
        }
        check(decision(retry_comp)["decision"] == "replay", "retry decision replay")
        check(retry.disposition == "responded_ok", f"retry disposition {retry.disposition}")
        check(retry.replayed is True, "retry replayed")
        check(retry.settlement == "withheld", "retry withheld")
        check(retry.value == {"status": "ok", "output": {"value": 1}, "usage": None}, "retry exact value")
        check(retry_comp.transaction.execute_calls == 0, "retry zero execute")
        check(retry_comp.invoker.execute_calls == 0, "retry zero execute_step")
        check(
            metrics["retry"]["receipts_after"] == metrics["receipts_after_ack_loss"],
            "retry added no receipt",
        )
        return metrics
    finally:
        conn.close()


def case_r1_17(world: World) -> dict[str, Any]:
    effect = new_tool_call(world, "r1-17")
    item = build_item(world, effect)
    attempt_id = str(item.context["harness_attempt_id"])
    conn = world.connect_runtime()
    try:
        comp = compose_gateway(conn, world.artifacts["ok"], tag="r1-03-r1-17-prepare")
        prepared = prepare_only(comp, item)
        check(str(prepared["admission"].decision) == "fresh", "crash T1 prepared fresh")
        check(prepared["admission"].entity_seq == 1, "crash prepared entity seq 1")
    finally:
        conn.close()
    receipts_before = len(receipt_ids(world.bootstrap))
    crash_file = evidence_root() / f"crash-{int(time.time())}-{os.getpid()}.json"
    payload = {
        "cluster": cluster_fields(world),
        "login": world.runtime_login,
        "artifact": world.artifacts["ok"],
        "effect": effect,
        "run_id": effect["run_id"],
        "fiber_id": effect["fiber_id"],
        "episode_id": effect["episode_id"],
        "episode_epoch": effect["episode_epoch"],
        "attempt_id": attempt_id,
        "crash_file": str(crash_file),
    }
    process = multiprocessing.Process(
        target=_crash_child_entry,
        args=(payload,),
        name="r1-03-crash-child",
    )
    process.start()
    process.join(timeout=240)
    if process.is_alive():
        process.terminate()
        process.join(timeout=30)
        raise LiveUnavailable("crash child did not exit")
    crash_detail = None
    if crash_file.is_file():
        crash_detail = json.loads(crash_file.read_text(encoding="utf-8"))
    metrics: dict[str, Any] = {
        "child_exitcode": process.exitcode,
        "child_detail": crash_detail,
        "attempt_id": attempt_id,
        "receipts_before": receipts_before,
        "receipts_after_crash": len(receipt_ids(world.bootstrap)),
        "events_after_crash": count_events(world.bootstrap, attempt_id),
        "stream_after_crash": count_stream(world.bootstrap, attempt_id),
        "effect_after_crash": effect_state(world.bootstrap, str(effect["effect_id"])),
    }
    check(process.exitcode == 17, f"crash child exit code {process.exitcode} ({crash_detail})")
    check(metrics["receipts_after_crash"] == receipts_before, "crash left no committed receipt")
    check(metrics["events_after_crash"] == 1, "crash left only the committed prepared event")
    check(metrics["stream_after_crash"] == 1, "crash left only the prepared stream row")
    check(metrics["effect_after_crash"]["status"] == "claimed", "crash left the effect claimed")
    check(metrics["effect_after_crash"]["settled"] is False, "crash left no settlement")
    check(metrics["effect_after_crash"]["outcome"] is None, "crash left no outcome")

    # Retry: pending, zero execution.
    conn = world.connect_runtime()
    try:
        retry_comp = compose_gateway(conn, world.artifacts["ok"], tag="r1-03-r1-17-retry")
        retry = sent(retry_comp, item)
        metrics["retry"] = {
            "decision": decision(retry_comp),
            "disposition": retry.disposition,
            "settlement": retry.settlement,
            "execute_calls": retry_comp.transaction.execute_calls,
            "invoker_calls": retry_comp.invoker.execute_calls,
        }
        check(decision(retry_comp)["decision"] == "pending", f"crash retry pending {decision(retry_comp)}")
        check(retry.disposition == "send_uncertain", "crash retry uncertain")
        check(retry.settlement == "withheld", "crash retry withheld")
        check(retry_comp.transaction.execute_calls == 0, "crash retry zero execute")
        check(retry_comp.invoker.execute_calls == 0, "crash retry zero execute_step")
        check(len(receipt_ids(world.bootstrap)) == receipts_before, "crash retry no receipt")
    finally:
        conn.close()

    # Re-claim: new attempt (attempt=2/fence=2) executes exactly once.
    reclaimed = reclaim_effect(world, effect, owner="r1-03-reclaim")
    new_attempt_id = ha.derive_attempt_id(
        str(effect["effect_id"]), reclaimed["attempt"], reclaimed["fence"]
    )
    check(new_attempt_id != attempt_id, "re-claim derives a new attempt id")
    conn = world.connect_runtime()
    try:
        fresh_comp = compose_gateway(conn, world.artifacts["ok"], tag="r1-03-r1-17-reclaim")
        new_item = build_item(
            world,
            effect,
            attempt_id=new_attempt_id,
            owner=reclaimed["owner"],
            attempt=reclaimed["attempt"],
            fence=reclaimed["fence"],
        )
        result = sent(fresh_comp, new_item)
        new_events = event_rows(world.bootstrap, new_attempt_id)
        metrics["reclaim"] = {
            "token": {
                "attempt": reclaimed["attempt"],
                "fence": reclaimed["fence"],
                "owner": reclaimed["owner"],
            },
            "new_attempt_id": new_attempt_id,
            "decision": decision(fresh_comp),
            "disposition": result.disposition,
            "settlement": result.settlement,
            "execute_calls": fresh_comp.transaction.execute_calls,
            "invoker_calls": fresh_comp.invoker.execute_calls,
            "commits": fresh_comp.transaction.commits,
            "events": [row["seq"] for row in new_events],
            "event_kinds": [row["kind"] for row in new_events],
            "executed_step_ids": [
                document.get("step_execution_id")
                for document in fresh_comp.invoker.documents
                if isinstance(document, Mapping)
            ],
            "receipts_after": len(receipt_ids(world.bootstrap)),
            "effect": effect_state(world.bootstrap, str(effect["effect_id"])),
            "old_attempt_events": count_events(world.bootstrap, attempt_id),
        }
        check(decision(fresh_comp)["decision"] == "fresh", "re-claim decision fresh")
        check(result.disposition == "responded_ok", f"re-claim disposition {result.disposition}")
        check(result.settlement == "withheld", "re-claim withheld")
        check(fresh_comp.transaction.execute_calls == 1, "re-claim exactly one execute")
        check(fresh_comp.invoker.execute_calls == 1, "re-claim exactly one execute_step")
        check(fresh_comp.transaction.commits == 1, "re-claim one commit")
        check([row["seq"] for row in new_events] == [1, 2, 3], "re-claim event seq 1/2/3")
        check(
            metrics["reclaim"]["receipts_after"] == receipts_before + 1,
            "re-claim one new receipt",
        )
        check(metrics["reclaim"]["effect"]["status"] == "succeeded", "re-claim effect succeeded")
        check(
            bool(metrics["reclaim"]["executed_step_ids"])
            and metrics["reclaim"]["executed_step_ids"][0]
            in receipt_ids(world.bootstrap),
            "re-claim step id matches the new receipt",
        )
        check(
            metrics["reclaim"]["old_attempt_events"] == 1,
            "old crashed attempt keeps its prepared event",
        )
        return metrics
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# R1-18: committed cross-language dispatch fixture lanes
# ---------------------------------------------------------------------------


def set_session_statement_timeout(connection: Any, milliseconds: int) -> None:
    """Session-level ``statement_timeout`` used by the real G5 cancel lane."""

    with connection.cursor() as cursor:
        cursor.execute(f"SET statement_timeout = {int(milliseconds)}")
    connection.commit()


def lane_raw_response(comp: SimpleNamespace) -> dict[str, Any]:
    """Decode the raw bytes the real ``execute_step`` call returned for a lane.

    The Host business decoder is exercised separately; this helper inspects the
    G5 public result document and the *guest output bytes*, so a normal lane can
    prove its raw output is the canonical S1 business JSON instead of a value
    synthesized by the Host or wrapped into a success.
    """

    documents = [item for item in comp.invoker.documents if isinstance(item, Mapping)]
    if not documents:
        return {"public_documents": 0}
    document = dict(documents[0])
    record: dict[str, Any] = {
        "public_documents": len(documents),
        "disposition": document.get("disposition"),
        "step_execution_id": document.get("step_execution_id"),
        "reason_code": document.get("reason_code"),
        "g5_outcome": document.get("outcome"),
        "entered": document.get("entered"),
    }
    encoded = document.get("output_b64")
    if not isinstance(encoded, str):
        return record
    raw = base64.b64decode(encoded, validate=True)
    record["guest_output_bytes"] = len(raw)
    record["guest_output_sha256"] = budget.sha256(raw)
    try:
        response = hp.decode_response(
            raw, kind="dispatch", output_budget=LANE_BUDGET["output_bytes"]
        )
    except hp.HarnessProtocolError as exc:
        # The invalid_response lane is exactly this: the real G5 call succeeded
        # and the Host Harness decoder rejected the guest bytes.
        record["response_decode_error"] = exc.code
        return record
    record["response_disposition"] = response.get("disposition")
    response_error = response.get("error")
    if isinstance(response_error, Mapping):
        record["response_error_code"] = response_error.get("code")
        record["response_error_detail"] = response_error.get("detail")
    output = response.get("output")
    if isinstance(output, (bytes, bytearray, memoryview)):
        output_bytes = bytes(output)
        record["business_bytes"] = len(output_bytes)
        record["business_sha256"] = budget.sha256(output_bytes)
        record["business_text"] = output_bytes.decode("utf-8", "replace")
        try:
            decoded = json.loads(output_bytes.decode("utf-8"))
        except ValueError:
            decoded = None
        record["business_canonical"] = bool(
            isinstance(decoded, Mapping)
            and canonical_json_bytes(dict(decoded)) == output_bytes
        )
        record["business_output_digest"] = hp.output_digest(output_bytes)
        record["business_value"] = dict(decoded) if isinstance(decoded, Mapping) else None
    return record


def drive_lane(
    world: World,
    lane_id: str,
    lane: Mapping[str, Any],
    manifest_business: Mapping[str, Any],
) -> dict[str, Any]:
    """Drive one committed fixture lane twice and check its real semantics."""

    manifest = dict(lane["manifest"])
    artifact = lane["artifact"]
    scenario = str(manifest["scenario"])
    execution = dict(manifest["expected_execution"])
    expected_effect = str(manifest["expected_effect_status"])
    expected_terminal = dict(manifest["expected_terminal"])
    expected_duplicate = dict(manifest["expected_duplicate"])
    terminal_kind = expected_terminal.get("kind")
    business_bytes = str(manifest_business["canonical_json"]).encode("utf-8")
    business_value = json.loads(business_bytes.decode("utf-8"))
    business_output_digest = hp.output_digest(business_bytes)
    check(
        budget.sha256(business_bytes) == manifest_business["sha256"],
        f"{lane_id}: manifest business_output digest matches the locked bytes",
    )

    effect = new_tool_call(world, f"r1-18-{lane_id}")
    connection = world.connect_runtime()
    metrics: dict[str, Any] = {"lane_id": lane_id, "scenario": scenario}
    try:
        if scenario == "timeout":
            set_session_statement_timeout(connection, LANE_TIMEOUT_MS)
        comp = compose_gateway(connection, artifact, tag=f"r1-18-{lane_id}", budget=LANE_BUDGET)
        item = build_item(world, effect)
        receipts_before = receipt_ids(world.bootstrap)
        started = time.monotonic()
        first = sent(comp, item)
        elapsed_ms = round((time.monotonic() - started) * 1000.0, 1)
        first_decision = dict(decision(comp))
        if scenario == "timeout":
            set_session_statement_timeout(connection, 0)
        observed = settle_metrics(world, comp, effect, first, receipts_before=len(receipts_before))
        raw = lane_raw_response(comp)
        terminal_events = [
            row for row in observed["events"] if row["kind"] in {"harness.settled", "harness.unknown"}
        ]
        terminal = terminal_events[-1] if terminal_events else None
        step_ids = list(observed["executed_step_ids"])

        metrics.update(
            {
                "component_digest": lane.get("component_digest"),
                "language": manifest.get("language"),
                "decision": first_decision,
                "first": {
                    "disposition": first.disposition,
                    "settlement": first.settlement,
                    "replayed": first.replayed,
                    "error": dict(first.error) if isinstance(first.error, Mapping) else None,
                    "debt": dict(first.residual_debt)
                    if isinstance(first.residual_debt, Mapping)
                    else None,
                    "value": dict(first.value) if isinstance(first.value, Mapping) else None,
                    "elapsed_ms": elapsed_ms,
                },
                "execute_calls": observed["execute_calls"],
                "invoker_calls": observed["invoker_calls"],
                "commits": observed["commits"],
                "rollbacks": observed["rollbacks"],
                "receipts_before": len(receipts_before),
                "receipts_after": observed["receipts_after"],
                "receipts_delta": observed["receipts_after"] - len(receipts_before),
                "event_seqs": observed["event_seqs"],
                "event_kinds": observed["event_kinds"],
                "stream": observed["stream"],
                "producer_next_seq": observed["producer_next_seq"],
                "effect": observed["effect"],
                "terminal": None
                if terminal is None
                else {
                    "kind": terminal["kind"],
                    "outcome": terminal["payload"].get("outcome"),
                    "reason_code": terminal["payload"].get("reason_code"),
                    "output_digest": terminal["payload"].get("output_digest"),
                    "receipt_digest": terminal["payload"].get("receipt_digest"),
                    "seq": terminal["seq"],
                },
                "step_execution_id": step_ids[0] if step_ids else None,
                "step_id_in_receipts": bool(observed["receipt_has_step_id"]),
                "raw": raw,
                "stages": observed["stages"],
                "transaction_status": observed["transaction_status"],
                "failure": {
                    "reason": getattr(comp.transaction.last_failure, "reason", None),
                    "sqlstate": getattr(comp.transaction.last_failure, "sqlstate", None),
                    "detail": getattr(comp.transaction.last_failure, "detail", None),
                },
            }
        )

        # --- common: admission + exactly one real execute_step ---------------
        check(first_decision.get("decision") == "fresh", f"{lane_id}: first decision {first_decision}")
        check(
            observed["execute_calls"] == execution["execute_calls"],
            f"{lane_id}: T2 execute_calls {observed['execute_calls']} != {execution['execute_calls']}",
        )
        check(
            observed["invoker_calls"] == execution["invoker_calls"],
            f"{lane_id}: execute_step calls {observed['invoker_calls']} != {execution['invoker_calls']}",
        )
        check(
            observed["receipts_after"] - len(receipts_before) == execution["receipts_delta"],
            f"{lane_id}: receipts delta {observed['receipts_after'] - len(receipts_before)} "
            f"!= {execution['receipts_delta']}",
        )
        check(
            observed["effect"]["status"] == expected_effect,
            f"{lane_id}: effect status {observed['effect']['status']} != {expected_effect}",
        )
        check(
            observed["event_seqs"] == list(expected_terminal["event_seqs"]),
            f"{lane_id}: event seq {observed['event_seqs']} != {expected_terminal['event_seqs']}",
        )
        check(first.settlement == "withheld", f"{lane_id}: first settlement {first.settlement}")

        if terminal_kind is None:
            # The real G5 cancel lane: no terminal fact, no receipt, rollback,
            # prepared retained.  Nothing is renamed into a timeout terminal.
            check(terminal is None, f"{lane_id}: no terminal event ({terminal})")
            check(observed["commits"] == 0, f"{lane_id}: no commit on cancel")
            check(observed["rollbacks"] == 1, f"{lane_id}: one rollback ({observed['rollbacks']})")
            check(observed["stream"] == 1, f"{lane_id}: stream keeps only prepared ({observed['stream']})")
            check(observed["effect"]["status"] == "claimed", f"{lane_id}: effect stays claimed")
            check(observed["effect"]["outcome"] is None, f"{lane_id}: effect has no outcome")
            check(first.disposition == "send_uncertain", f"{lane_id}: first {first.disposition}")
            check(
                (metrics["first"]["debt"] or {}).get("reason") == "execute_failed",
                f"{lane_id}: debt reason {metrics['first']['debt']}",
            )
            check(
                metrics["failure"]["sqlstate"] == expected_terminal.get("sqlstate"),
                f"{lane_id}: sqlstate {metrics['failure']['sqlstate']} "
                f"!= {expected_terminal.get('sqlstate')}",
            )
            check(
                "canceling statement due to statement timeout" in (
                    metrics["failure"]["detail"] or ""
                ),
                f"{lane_id}: cancel detail {metrics['failure']['detail']!r}",
            )
            check(
                elapsed_ms < 5000,
                f"{lane_id}: timeout lane took {elapsed_ms} ms (statement_timeout should win)",
            )
            check(not step_ids, f"{lane_id}: no step id without a receipt {step_ids}")
            check(raw.get("public_documents") == 0, f"{lane_id}: no public document on cancel")
        else:
            check(terminal is not None, f"{lane_id}: missing terminal event")
            check(
                terminal["kind"] == expected_terminal["kind"],
                f"{lane_id}: terminal kind {terminal['kind']} != {expected_terminal['kind']}",
            )
            check(
                terminal["payload"].get("outcome") == expected_terminal["outcome"],
                f"{lane_id}: terminal outcome {terminal['payload'].get('outcome')} "
                f"!= {expected_terminal['outcome']}",
            )
            check(
                terminal["payload"].get("reason_code") == expected_terminal["reason_code"],
                f"{lane_id}: terminal reason {terminal['payload'].get('reason_code')} "
                f"!= {expected_terminal['reason_code']}",
            )
            check(observed["commits"] == 1, f"{lane_id}: one commit ({observed['commits']})")
            check(observed["rollbacks"] == 0, f"{lane_id}: no rollback on a settled lane")
            check(observed["stream"] == 3, f"{lane_id}: stream rows {observed['stream']} != 3")
            check(bool(step_ids), f"{lane_id}: missing step_execution_id")
            check(
                step_ids[0] in receipt_ids(world.bootstrap),
                f"{lane_id}: step id {step_ids[0]} missing from step_receipts",
            )

        if expected_terminal["outcome"] == "succeeded":
            # Normal lanes: the raw guest output IS the canonical S1 business
            # JSON and the Host decoder must accept it unchanged.
            check(first.disposition == "responded_ok", f"{lane_id}: {first.disposition} != responded_ok")
            check(first.error is None, f"{lane_id}: success carries error {first.error}")
            check(
                isinstance(first.value, Mapping) and dict(first.value) == business_value,
                f"{lane_id}: decoded value {first.value} != {business_value}",
            )
            check(
                metrics["raw"].get("business_text") == manifest_business["canonical_json"],
                f"{lane_id}: raw business output {metrics['raw'].get('business_text')!r} "
                f"!= {manifest_business['canonical_json']!r}",
            )
            check(metrics["raw"].get("business_canonical") is True, f"{lane_id}: raw output not canonical JSON")
            check(
                metrics["raw"].get("business_sha256") == manifest_business["sha256"],
                f"{lane_id}: raw business sha256 {metrics['raw'].get('business_sha256')} "
                f"!= {manifest_business['sha256']}",
            )
            check(
                metrics["raw"].get("business_output_digest") == business_output_digest,
                f"{lane_id}: raw output digest mismatch",
            )
            check(
                metrics["terminal"]["output_digest"] == business_output_digest,
                f"{lane_id}: terminal output_digest {metrics['terminal']['output_digest']} "
                f"!= {business_output_digest}",
            )
            check(
                metrics["terminal"]["receipt_digest"] == observed["effect"]["outcome_digest"],
                f"{lane_id}: terminal receipt_digest is not bound to effects.outcome_digest",
            )
        elif expected_terminal["outcome"] == "failed":
            check(first.disposition == "responded_error", f"{lane_id}: {first.disposition} != responded_error")
            check(
                (first.error or {}).get("code") == expected_terminal["reason_code"],
                f"{lane_id}: Host error {first.error} != {expected_terminal['reason_code']}",
            )
            check(first.value is None, f"{lane_id}: failure must not synthesize a value")
        elif terminal_kind == "harness.unknown":
            check(first.disposition == "send_uncertain", f"{lane_id}: {first.disposition} != send_uncertain")
            check(first.error is None, f"{lane_id}: uncertain result carries error {first.error}")
            check(first.value is None, f"{lane_id}: unknown must not synthesize a value")
            check(
                (metrics["first"]["debt"] or {}).get("reason") == "harness_unknown",
                f"{lane_id}: unknown debt {metrics['first']['debt']}",
            )

        # --- raw G5 public result must name the real authority branch --------
        if scenario == "denied":
            check(metrics["raw"].get("g5_outcome") == "denied", f"{lane_id}: {metrics['raw']}")
            check(metrics["raw"].get("reason_code") == "guest_error", f"{lane_id}: {metrics['raw']}")
            check(metrics["raw"].get("disposition") == "refused", f"{lane_id}: {metrics['raw']}")
        elif scenario == "trap":
            check(metrics["raw"].get("g5_outcome") == "trap", f"{lane_id}: {metrics['raw']}")
            check(metrics["raw"].get("disposition") == "refused", f"{lane_id}: {metrics['raw']}")
        elif scenario == "invalid_response":
            check(metrics["raw"].get("disposition") == "ok", f"{lane_id}: {metrics['raw']}")
            check(metrics["raw"].get("guest_output_bytes") == 1, f"{lane_id}: {metrics['raw']}")
            check(
                metrics["raw"].get("guest_output_sha256") == budget.sha256(b"\xff"),
                f"{lane_id}: {metrics['raw']}",
            )
            check(
                metrics["raw"].get("response_decode_error") in {"malformed_cbor", "invalid_response"},
                f"{lane_id}: Host decode error {metrics['raw'].get('response_decode_error')!r}",
            )
            check("business_bytes" not in metrics["raw"], f"{lane_id}: invalid response has no business output")
        elif scenario == "unknown":
            check(metrics["raw"].get("disposition") == "ok", f"{lane_id}: {metrics['raw']}")
            check(metrics["raw"].get("response_disposition") == "unknown", f"{lane_id}: {metrics['raw']}")
            check(
                metrics["raw"].get("response_error_code") == "outcome_unknown",
                f"{lane_id}: raw response error {metrics['raw'].get('response_error_code')!r}",
            )

        # --- duplicate: at most zero further execution ----------------------
        second = sent(comp, item)
        duplicate = {
            "decision": decision(comp),
            "disposition": second.disposition,
            "settlement": second.settlement,
            "replayed": second.replayed,
            "error": dict(second.error) if isinstance(second.error, Mapping) else None,
            "debt": dict(second.residual_debt) if isinstance(second.residual_debt, Mapping) else None,
            "value": dict(second.value) if isinstance(second.value, Mapping) else None,
            "execute_calls": comp.transaction.execute_calls,
            "invoker_calls": comp.invoker.execute_calls,
            "receipts_after": len(receipt_ids(world.bootstrap)),
            "effect": effect_state(world.bootstrap, str(effect["effect_id"])),
        }
        metrics["duplicate"] = duplicate
        check(
            duplicate["decision"].get("decision") == expected_duplicate["decision"],
            f"{lane_id}: duplicate decision {duplicate['decision']} != {expected_duplicate['decision']}",
        )
        check(
            second.disposition == expected_duplicate["disposition"],
            f"{lane_id}: duplicate disposition {second.disposition} != {expected_duplicate['disposition']}",
        )
        check(second.settlement == "withheld", f"{lane_id}: duplicate settlement {second.settlement}")
        check(
            bool(second.replayed) is bool(expected_duplicate["replayed"]),
            f"{lane_id}: duplicate replayed {second.replayed} != {expected_duplicate['replayed']}",
        )
        check(
            duplicate["execute_calls"] == observed["execute_calls"],
            f"{lane_id}: duplicate T2 execute {duplicate['execute_calls']} != {observed['execute_calls']}",
        )
        check(
            duplicate["invoker_calls"] == observed["invoker_calls"],
            f"{lane_id}: duplicate execute_step {duplicate['invoker_calls']} != {observed['invoker_calls']}",
        )
        check(
            duplicate["receipts_after"] == observed["receipts_after"],
            f"{lane_id}: duplicate wrote a receipt",
        )
        check(
            duplicate["effect"]["status"] == expected_effect,
            f"{lane_id}: duplicate changed the effect status {duplicate['effect']['status']}",
        )
        expected_code = expected_duplicate.get("error_code")
        if expected_code:
            check(
                (second.error or {}).get("code") == expected_code,
                f"{lane_id}: duplicate error {second.error} != {expected_code}",
            )
        expected_debt = expected_duplicate.get("debt_reason")
        if expected_debt:
            check(
                (duplicate["debt"] or {}).get("reason") == expected_debt,
                f"{lane_id}: duplicate debt {duplicate['debt']} != {expected_debt}",
            )
        if expected_terminal["outcome"] == "succeeded":
            check(second.error is None, f"{lane_id}: replay carries error {second.error}")
            check(
                isinstance(second.value, Mapping) and dict(second.value) == dict(first.value),
                f"{lane_id}: replay value {second.value} != {first.value}",
            )
            check(
                duplicate["effect"]["outcome_digest"] == observed["effect"]["outcome_digest"],
                f"{lane_id}: replay changed effects.outcome_digest",
            )
        return metrics
    finally:
        connection.close()


def case_r1_18(world: World) -> dict[str, Any]:
    """Every committed cross-language lane, its real semantics and its replay."""

    lanes = world.lanes
    manifest = load_fixture_entry().load_manifest()
    manifest_business = dict(manifest["business_output"])
    metrics: dict[str, Any] = {
        "expected_lane_ids": list(EXPECTED_LANE_IDS),
        "lane_ids": list(lanes),
        "fixture_manifest": str(FIXTURE_MANIFEST.relative_to(ROOT)),
        "fixture_build": str(FIXTURE_BUILD.relative_to(ROOT)),
        "lanes": {},
    }
    blocked: list[str] = []
    failures: list[str] = []
    normal_output_digests: dict[str, str] = {}

    if tuple(lanes) != EXPECTED_LANE_IDS:
        blocked.append(f"lane_set:{tuple(lanes)}")

    for lane_id in EXPECTED_LANE_IDS:
        lane = dict(lanes.get(lane_id) or {"status": "BLOCKED", "reason": "lane_not_discovered"})
        entry: dict[str, Any] = {
            key: value
            for key, value in lane.items()
            if key not in {"artifact", "build"}
        }
        entry["status"] = lane.get("status")
        entry["reason"] = lane.get("reason")
        entry["detail"] = lane.get("detail")
        entry["build"] = {
            key: value
            for key, value in dict(lane.get("build") or {}).items()
            if key in {"status", "source_digest", "source_digest_locked", "component_digest",
                       "component_digest_locked", "digest_match", "contract_wit_sha256"}
        }
        metrics["lanes"][lane_id] = entry
        if lane.get("status") != "READY":
            blocked.append(f"{lane_id}:{lane.get('reason')}")
            entry["status"] = "BLOCKED"
            continue
        try:
            observed = drive_lane(world, lane_id, lane, manifest_business)
        except AssertionError as exc:
            entry["status"] = "FAIL"
            entry["failed"] = str(exc)
            failures.append(f"{lane_id}: {exc}")
            continue
        entry.update(observed)
        entry["status"] = "PASS"
        if entry.get("terminal") and entry["terminal"].get("output_digest"):
            normal_output_digests[lane_id] = entry["terminal"]["output_digest"]

    metrics["normal_lane_output_digests"] = normal_output_digests
    # Cross-language parity: C17, Rust and MoonBit must commit the same canonical
    # business output digest (identical response bytes in all three fixtures).
    if len(normal_output_digests) > 1:
        unique = set(normal_output_digests.values())
        if len(unique) != 1:
            failures.append(f"normal lane output digests differ: {normal_output_digests}")
    metrics["blocked"] = blocked
    metrics["failures"] = failures
    LAST["r1_18"] = metrics
    if failures:
        check(False, "; ".join(failures)[:4000])
    if blocked:
        raise Blocked("lane coverage incomplete: " + ", ".join(blocked), metrics)
    return metrics


# ---------------------------------------------------------------------------
# multiprocessing children
# ---------------------------------------------------------------------------


def cluster_fields(world: World) -> dict[str, Any]:
    cluster = world.cluster
    return {
        "root": str(cluster.root),
        "data_dir": str(cluster.data_dir),
        "socket_dir": str(cluster.socket_dir),
        "install_dir": str(cluster.install_dir),
        "port": int(cluster.port),
        "database": cluster.database,
    }


def _cluster_from(payload: Mapping[str, Any]) -> Any:
    fields = payload["cluster"]
    return migrations.ScratchCluster(
        root=Path(fields["root"]),
        data_dir=Path(fields["data_dir"]),
        socket_dir=Path(fields["socket_dir"]),
        install_dir=Path(fields["install_dir"]),
        port=int(fields["port"]),
        database=fields["database"],
    )


def _concurrency_child(payload: dict[str, Any], queue: Any) -> None:
    try:
        cluster = _cluster_from(payload)
        connection = cluster.connect(login=payload["login"])
        try:
            comp = compose_gateway(
                connection,
                payload["artifact"],
                tag=f"r1-03-concurrent-{os.getpid()}",
            )
            item = GatewayDispatch(
                effect_id=payload["effect_id"],
                run_id=payload["run_id"],
                kind="tool_call",
                input={"key": TOOL_KEY, "op": "invoke", "input": b'{"n":1}'},
                context=dict(payload["context"]),
            )
            payload["barrier"].wait(timeout=300)
            started = time.monotonic()
            result = comp.gateway.send(comp.owner, item)
            finished = time.monotonic()
            committed = time.monotonic()
            queue.put(
                {
                    "ok": True,
                    "value": {
                        "pid": os.getpid(),
                        "started": started,
                        "finished": finished,
                        "committed": committed,
                        "decision": decision(comp),
                        "claim_parsed": comp.gateway._extract_claim(item, comp.owner) is not None,
                        "context": dict(item.context),
                        "error": dict(result.error) if isinstance(result.error, Mapping) else None,
                        "result": result.disposition,
                        "result_settlement": result.settlement,
                        "result_replayed": result.replayed,
                        "result_value": result.value if isinstance(result.value, Mapping) else None,
                        "result_debt": dict(result.residual_debt) if result.residual_debt else None,
                        "execute_calls": comp.transaction.execute_calls,
                        "invoker_calls": comp.invoker.execute_calls,
                        "invoker_calls_recorded": len(comp.invoker.calls),
                        "documents": [
                            {
                                "disposition": document.get("disposition"),
                                "step_execution_id": document.get("step_execution_id"),
                            }
                            for document in comp.invoker.documents
                        ],
                        "commits": comp.transaction.commits,
                        "stages": list(comp.transaction.stages),
                        "transaction_status": transaction_status(connection),
                    },
                }
            )
        finally:
            connection.close()
    except BaseException as exc:  # noqa: BLE001 - the child reports its failure
        try:
            queue.put(
                {
                    "ok": False,
                    "error": f"{type(exc).__name__}: {exc}",
                    "sqlstate": sqlstate(exc),
                    "traceback": traceback.format_exc(),
                }
            )
        except Exception:  # noqa: BLE001
            pass


def _crash_child_entry(payload: dict[str, Any]) -> None:
    crash_file = Path(payload["crash_file"])
    try:
        cluster = _cluster_from(payload)
        connection = cluster.connect(login=payload["login"])
        comp = compose_gateway(
            connection,
            payload["artifact"],
            tag="r1-03-crash-child",
            transaction_cls=CrashBeforeCommitTransaction,
        )
        item = GatewayDispatch(
            effect_id=payload["effect"]["effect_id"],
            run_id=payload["run_id"],
            kind="tool_call",
            input={"key": TOOL_KEY, "op": "invoke", "input": b'{"n":1}'},
            context={
                "attempt": payload["effect"]["attempt"],
                "fence": payload["effect"]["fence"],
                "owner": payload["effect"]["owner"],
                "episode_id": payload["episode_id"],
                "fiber_id": payload["fiber_id"],
                "effect_id": payload["effect"]["effect_id"],
                "binding_digest": DIGEST_B,
                "episode_epoch": payload["episode_epoch"],
                "harness_attempt_id": payload["attempt_id"],
                "run_id": payload["run_id"],
                "generation": 1,
            },
        )
        # T1 already committed in the parent, so the child replays admission if
        # it went through send().  T2 is therefore invoked directly on the same
        # admitted attempt: the transaction body runs and the process exits
        # before it can commit.
        claim = comp.gateway._extract_claim(item, comp.owner)
        if claim is None:
            raise RuntimeError("crash child claim did not parse")
        request = comp.gateway._build_request(claim, item)
        if request is None:
            raise RuntimeError("crash child request did not build")
        request_bytes = hp.encode_request(request)
        record = comp.gateway._attempt_record(claim, request, request_bytes)
        execution = hg.DispatchExecutionRequest(
            request_bytes=request_bytes,
            request=request,
            claim=claim,
            dispatch=item,
            output_decoder=decode_tool_output,
            output_budget=comp.config.budget["output_bytes"],
            record=record,
        )
        comp.transaction.execute(execution)
        crash_file.write_text(
            json.dumps({"error": "transaction_returned_before_crash"}), encoding="utf-8"
        )
        os._exit(19)
    except BaseException as exc:  # noqa: BLE001 - report and exit non-17
        try:
            crash_file.write_text(
                json.dumps(
                    {
                        "error": f"{type(exc).__name__}: {exc}",
                        "sqlstate": sqlstate(exc),
                        "traceback": traceback.format_exc(),
                    }
                ),
                encoding="utf-8",
            )
        except Exception:  # noqa: BLE001
            pass
        os._exit(18)


def _concurrency_round(world: World, process_count: int) -> dict[str, Any]:
    effect = new_tool_call(world, f"r1-03-{process_count}p")
    attempt_id = ha.derive_attempt_id(str(effect["effect_id"]), 1, 1)
    item = build_item(world, effect)
    receipts_before = len(receipt_ids(world.bootstrap))
    barrier = multiprocessing.Barrier(process_count)
    queue: Any = multiprocessing.Queue()
    payload = {
        "cluster": cluster_fields(world),
        "login": world.runtime_login,
        "artifact": world.artifacts["ok"],
        "effect_id": effect["effect_id"],
        "run_id": effect["run_id"],
        "fiber_id": effect["fiber_id"],
        "episode_id": effect["episode_id"],
        "episode_epoch": effect["episode_epoch"],
        "context": dict(item.context),
        "barrier": barrier,
    }
    processes = [
        multiprocessing.Process(
            target=_concurrency_child,
            args=(dict(payload), queue),
            name=f"r1-03-concurrent-{process_count}-{index}",
        )
        for index in range(process_count)
    ]
    for process in processes:
        process.start()
    results = []
    for _ in processes:
        results.append(queue.get(timeout=420))
    for process in processes:
        process.join(timeout=60)
    receipts_rows = receipt_ids(world.bootstrap)
    receipts_after = len(receipts_rows)
    if not all(result.get("ok") for result in results):
        failures = [result for result in results if not result.get("ok")]
        raise AssertionError(f"concurrency child failure: {failures}")
    values = [result["value"] for result in results]
    total_invoker = sum(value["invoker_calls"] for value in values)
    total_t2 = sum(value["execute_calls"] for value in values)
    executed = [value for value in values if value["invoker_calls"] == 1]
    step_ids = [
        document["step_execution_id"]
        for value in values
        for document in value["documents"]
        if document.get("step_execution_id")
    ]
    decisions = [value["decision"] for value in values]
    decision_counts: dict[str, int] = {}
    for entry in decisions:
        key = str(entry.get("decision"))
        decision_counts[key] = decision_counts.get(key, 0) + 1
    fresh_count = decision_counts.get("fresh", 0)
    ordered = sorted(values, key=lambda value: value["committed"])
    earliest_commit = ordered[0]
    winner = executed[0]
    timeline = {
        "processes": process_count,
        "decision_counts": decision_counts,
        "decisions": [
            {
                "pid": value["pid"],
                "decision": value["decision"],
                "result": value["result"],
                "replayed": value["result_replayed"],
                "debt": value["result_debt"],
                "execute_calls": value["execute_calls"],
                "invoker_calls": value["invoker_calls"],
                "started": value["started"],
                "finished": value["finished"],
                "committed": value["committed"],
                "transaction_status": value["transaction_status"],
            }
            for value in values
        ],
        "total_invoker_calls": total_invoker,
        "total_t2_execute_calls": total_t2,
        "executed_processes": len(executed),
        "step_ids": step_ids,
        "receipts_before": receipts_before,
        "receipts_after": receipts_after,
        "step_id_in_receipts": bool(step_ids) and step_ids[0] in receipts_rows,
        "barrier_time_span_ms": round(
            (max(value["started"] for value in values) - min(value["started"] for value in values))
            * 1000.0,
            3,
        ),
        "winner_pid": winner["pid"],
        "winner_decision": winner["decision"],
        "winner_execute_calls": winner["invoker_calls"],
        "earliest_commit_pid": earliest_commit["pid"],
        "earliest_commit_decision": earliest_commit["decision"],
        "winner_rule": "the unique process with execute_calls=1; earliest commit is recorded separately",
        "attempt_id": attempt_id,
        "effect": effect_state(world.bootstrap, str(effect["effect_id"])),
    }
    LAST["concurrency"] = {
        "processes": process_count,
        "decision_counts": decision_counts,
        "decisions": decisions,
        "results": [
            {
                "pid": value["pid"],
                "decision": value["decision"],
                "claim_parsed": value.get("claim_parsed"),
                "context": value.get("context"),
                "error": value.get("error"),
                "result": value["result"],
                "debt": value["result_debt"],
                "execute_calls": value["execute_calls"],
                "invoker_calls": value["invoker_calls"],
                "documents": value["documents"],
                "stages": value["stages"],
            }
            for value in values
        ],
    }
    check(fresh_count == 1, f"{process_count}p: exactly one fresh ({decision_counts})")
    check(len(executed) == 1, f"{process_count}p: exactly one executor ({len(executed)})")
    check(total_invoker == 1, f"{process_count}p: total execute_step {total_invoker}")
    check(total_t2 == 1, f"{process_count}p: total T2 execute {total_t2}")
    check(len(set(step_ids)) == 1, f"{process_count}p: one step id {step_ids}")
    check(
        bool(step_ids) and step_ids[0] in receipts_rows,
        f"{process_count}p: step id {step_ids} missing from step_receipts",
    )
    check(receipts_after == receipts_before + 1, f"{process_count}p: one receipt")
    check(
        all(value["result_settlement"] == "withheld" for value in values),
        f"{process_count}p: every result withheld",
    )
    check(
        executed[0]["result"] == "responded_ok" and executed[0]["result_replayed"] is False,
        f"{process_count}p: winner responded_ok not replayed",
    )
    for value in values:
        key = str(value["decision"].get("decision"))
        if key in {"replay"}:
            check(value["result"] == "responded_ok", f"{process_count}p: replay ok")
        elif key in {"pending", "unknown"}:
            check(value["result"] == "send_uncertain", f"{process_count}p: {key} uncertain")
        elif key == "fresh":
            check(value["result"] == "responded_ok", f"{process_count}p: fresh ok")
        else:
            check(False, f"{process_count}p: unexpected decision {key}")
    return timeline


# ---------------------------------------------------------------------------
# case registry / main
# ---------------------------------------------------------------------------


def _make_identity(
    world: World,
    *,
    effect_id: str,
    attempt: int = 1,
    fence: int = 1,
    request_kind: str = "dispatch",
) -> ha.AttemptIdentity:
    artifact = world.artifacts["ok"]
    return ha.AttemptIdentity(
        harness_attempt_id=ha.derive_attempt_id(effect_id, attempt, fence),
        effect_id=effect_id,
        attempt=attempt,
        fence=fence,
        request_kind=request_kind,
        request_digest=DIGEST_D,
        input_digest=DIGEST_E,
        binding_digest=DIGEST_B,
        fiber_id=world.fiber_id,
        episode_id=world.episode_id,
        episode_epoch=world.episode_epoch,
        run_id=world.run_id,
        generation=1,
        target=ha.FrozenTarget(
            profile="s1_wasm",
            build_id=artifact["build_id"],
            logical_artifact_id=artifact["logical_id"],
            abi_version=hp.S1_ABI_VERSION,
            contract_digest=DIGEST_A,
            descriptor_digest=DIGEST_B,
            budget_digest=DIGEST_C,
        ),
    )


def register_cases() -> None:
    CASES.extend(
        [
            {"id": "R1-01", "title": "first dispatch fresh / one execute / seq 1-2-3", "fn": case_r1_01},
            {"id": "R1-02", "title": "sequential repeat replays with no execute", "fn": case_r1_02},
            {"id": "R1-03", "title": "2/8 process concurrency: one fresh, execute total 1", "fn": case_r1_03},
            {"id": "R1-04", "title": "different attempt id/request_digest refused or conflict", "fn": case_r1_04},
            {"id": "R1-05", "title": "re-claimed effect with old token is stale", "fn": case_r1_05},
            {"id": "R1-06", "title": "missing target/non-dispatch/non-s1 refused", "fn": case_r1_06},
            {"id": "R1-07", "title": "corrupt fold / cross identity integrity_error or refused", "fn": case_r1_07},
            {"id": "R1-08", "title": "prepared-only pending / dispatched-only unknown", "fn": case_r1_08},
            {"id": "R1-09", "title": "terminal succeeded replay reads effects.outcome", "fn": case_r1_09},
            {"id": "R1-10", "title": "terminal failed/not_sent replay from committed facts", "fn": case_r1_10},
            {"id": "R1-11", "title": "no effects SELECT: replay_unavailable, no synthesis", "fn": case_r1_11},
            {"id": "R1-12", "title": "event replay writes no second event/stream row", "fn": case_r1_12},
            {"id": "R1-13", "title": "event conflict writes nothing", "fn": case_r1_13},
            {"id": "R1-14", "title": "T2 success: one commit/receipt/settlement, stream contract", "fn": case_r1_14},
            {"id": "R1-15", "title": "T2 stage failures roll back with no residue", "fn": case_r1_15},
            {"id": "R1-16", "title": "ACK loss retry replays without executing", "fn": case_r1_16},
            {"id": "R1-17", "title": "crash before commit: no residue, retry pending, re-claim runs once", "fn": case_r1_17},
            {"id": "R1-18", "title": "committed C17/Rust/MoonBit fixture lanes: real semantics + replay", "fn": case_r1_18},
        ]
    )


def selected_ids(selector: str | None) -> list[str]:
    if not selector:
        return [case["id"] for case in CASES]
    parts = [part.strip().upper() for part in selector.split(",") if part.strip()]
    chosen = []
    for part in parts:
        normalized = part if part.startswith("R1-") else f"R1-{part}"
        matches = [case["id"] for case in CASES if case["id"] == normalized]
        if not matches:
            raise SystemExit(f"unknown case selector {part!r}; known={[c['id'] for c in CASES]}")
        chosen.extend(matches)
    return chosen


def write_evidence(exit_code: int, world: World | None, argv: Sequence[str]) -> Path:
    path = evidence_root() / "evidence.json"
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    document = {
        "gate": "v29 g5h r1-fix-02 dispatch live",
        "evidence_run_id": evidence_run_id(),
        "fixture_manifest": str(FIXTURE_MANIFEST.relative_to(ROOT)),
        "fixture_build": str(FIXTURE_BUILD.relative_to(ROOT)),
        "argv": list(argv),
        "cwd": os.getcwd(),
        "command": " ".join([sys.executable, *argv]),
        "exit_code": exit_code,
        "cases": [RESULTS[case_id] for case_id in RESULTS],
        "case_count": len(RESULTS),
        "summary": summarize(RESULTS),
        "world": None
        if world is None
        else {
            "database": None if world.cluster is None else world.cluster.database,
            "runtime_login": world.runtime_login,
            "loader_login": world.loader_login,
            "migration_login": world.migration_login,
            "run_id": world.run_id,
            "fiber_id": world.fiber_id,
            "episode_id": world.episode_id,
            "scope_id": world.scope_id,
            "helper": world.helper,
            "host_library": world.host_library,
            "host_library_digest": world.host_library_digest,
            "cas": world.cas,
            "provisioning": world.provisioning,
            "artifacts": world.artifacts,
            "lanes": {
                name: {
                    key: value
                    for key, value in lane.items()
                    if key not in {"artifact", "build", "manifest"}
                }
                | {
                    "build": {
                        key: value
                        for key, value in dict(lane.get("build") or {}).items()
                        if key
                        in {
                            "status",
                            "reason",
                            "source_digest",
                            "source_digest_locked",
                            "component_digest",
                            "component_digest_locked",
                            "digest_match",
                            "contract_wit_sha256",
                            "built_at",
                            "artifacts",
                            "inputs",
                        }
                    },
                    "manifest": {
                        key: value
                        for key, value in dict(lane.get("manifest") or {}).items()
                        if key
                        in {
                            "lane_id",
                            "language",
                            "scenario",
                            "source_digest",
                            "component_digest",
                            "expected_execution",
                            "expected_effect_status",
                            "expected_terminal",
                            "expected_duplicate",
                            "g5_semantics",
                        }
                    },
                }
                for name, lane in world.lanes.items()
            },
            "cleanup_proof": world.cleanup_proof,
        },
    }
    path.write_text(json.dumps(document, indent=1, sort_keys=True), encoding="utf-8")
    os.chmod(path, 0o600)
    summary = path.parent / "summary.txt"
    lines = [f"exit={exit_code} cases={len(RESULTS)}"]
    for item in RESULTS.values():
        lines.append(f"{item['status']} {item['item']} {item['detail']}")
    summary.write_text("\n".join(lines) + "\n", encoding="utf-8")
    os.chmod(summary, 0o600)
    return path


def summarize(results: Mapping[str, Mapping[str, Any]]) -> dict[str, Any]:
    counts = {"PASS": 0, "FAIL": 0, "BLOCKED": 0}
    for item in results.values():
        counts[item["status"]] = counts.get(item["status"], 0) + 1
    return counts


def main(argv: list[str] | None = None) -> int:
    global WORLD, _WORLD_RUN_ID
    parser = argparse.ArgumentParser(
        description="V29 G5H-R1 R1-03 real PG/G5 dispatch live gate"
    )
    parser.add_argument(
        "--case",
        default=None,
        help="debugging selector only (e.g. R1-01,R1-03); default runs the full matrix",
    )
    parser.add_argument("--list", action="store_true", help="list case ids and exit")
    args = parser.parse_args(argv)
    evidence_run_id()
    register_cases()
    if args.list:
        for case in CASES:
            print(f"{case['id']}  {case['title']}")
        return 0
    chosen = selected_ids(args.case)
    exit_code = 0
    world: World | None = None
    try:
        world = build_world()
    except LiveUnavailable as exc:
        for case in CASES:
            if case["id"] in chosen:
                note(case["id"], "BLOCKED", f"live environment unavailable: {exc}")
        print(f"[blocked] live environment unavailable: {exc}")
        return write_and_exit(BLOCKED_EXIT, None, sys.argv)
    try:
        WORLD = world
        _WORLD_RUN_ID = world.run_id
        print(
            f"[world] runtime_login={world.runtime_login} run_id={world.run_id} "
            f"evidence={evidence_run_id()} artifacts={sorted(world.artifacts)} "
            f"lanes={sorted(world.lanes)}"
        )
        print(
            f"[fixtures] manifest={FIXTURE_MANIFEST.relative_to(ROOT)} "
            f"build={FIXTURE_BUILD.relative_to(ROOT)} "
            f"ready={sorted(name for name, lane in world.lanes.items() if lane.get('status') == 'READY')}"
        )
        for case in CASES:
            if case["id"] not in chosen:
                continue
            started = time.monotonic()
            LAST.clear()
            try:
                metrics = case["fn"](world) or {}
                status = "PASS"
                detail = f"live case pass ({len(metrics)} metric groups)"
            except Blocked as exc:
                metrics = dict(exc.metrics)
                metrics["blocked"] = str(exc)
                metrics["last"] = dict(LAST)
                status = "BLOCKED"
                detail = str(exc)
            except AssertionError as exc:
                metrics = {
                    "failed": str(exc),
                    "last": dict(LAST),
                    "traceback": traceback.format_exc(),
                }
                status = "FAIL"
                detail = f"assertion failed: {exc}"
            except Exception as exc:  # noqa: BLE001 - unexpected live failure is FAIL
                metrics = {
                    "failed": f"{type(exc).__name__}: {exc}",
                    "last": dict(LAST),
                    "sqlstate": sqlstate(exc),
                    "traceback": traceback.format_exc(),
                }
                status = "FAIL"
                detail = f"{type(exc).__name__}: {exc}"
            elapsed = round(time.monotonic() - started, 3)
            note(case["id"], status, f"{detail} [{elapsed}s]", metrics=metrics, seconds=elapsed)
        counts = summarize(RESULTS)
        if counts.get("FAIL"):
            exit_code = FAILED_EXIT
        elif counts.get("BLOCKED"):
            exit_code = BLOCKED_EXIT
        else:
            exit_code = 0
        print(
            f"[result] exit={exit_code} pass={counts.get('PASS', 0)} "
            f"fail={counts.get('FAIL', 0)} blocked={counts.get('BLOCKED', 0)}"
        )
    finally:
        world.close()
    return write_and_exit(exit_code, world, sys.argv)


def write_and_exit(exit_code: int, world: World | None, argv: Sequence[str]) -> int:
    try:
        path = write_evidence(exit_code, world, argv)
        print(f"[evidence] {path}")
    except Exception as exc:  # noqa: BLE001 - evidence failure must be visible
        print(f"[warn] evidence write failed: {type(exc).__name__}: {exc}")
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
