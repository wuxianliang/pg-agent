"""V29 G8-A controlled live entry (AGENTS.md item 6).

This is the only place in G8-A that may ever talk to the real provider.  It is a
deliberately narrow, explicitly opt-in launcher:

* no ``--real-provider-live`` -> ``not_requested``, exit 0, zero IO (no adapter, no
  database, no socket);
* flag without an inherited ``DEEPSEEK_API_KEY`` -> ``credentials_absent``, exit 2,
  zero IO;
* flag with key but without B3-M -> ``not_run: model_action_profile_unavailable``,
  exit 3; nothing is constructed and no byte leaves the process;
* flag with key and B3-M but without the A1 local composition ->
  ``not_run: live_composition_unavailable``, exit 3;
* flag with key, B3-M and the composition but without ``--smoke`` ->
  ``not_run: live_mode_unavailable``, exit 3 (the joint harness is A3-owned);
* ``--smoke --dry-run`` runs the same composition with the socket-free
  ``DryRunTransport`` (disposable scratch PostgreSQL, real V25 owner custody, real
  Cordis claim/projection/settle) and marks every evidence field ``dry_run``.  A
  dry run is never a provider smoke and must not be counted as A4 live evidence.

The early gates print a single not_run line before any adapter, database or
socket exists; a smoke refusal (for example a pre-setup preflight failure) still
stops before the provider request and keeps its redacted evidence.  None of them
falls back to a fake provider or a raw request.

The key is read only from the inherited process environment (never a CLI
argument, never a shell profile, never another provider's variable) and is held
by this module's transport only.  Child processes use
``scrubbed_child_environment()`` so the key cannot leak into the worker, the
browser, Swift, or the test harness.

Exit codes: 0 ok/not_requested, 1 controlled failure, 2 credentials absent,
3 not_run (a named prerequisite is missing), 64 invalid arguments.

The smoke chain (``run_smoke``) is the real V29 path with exactly one injected
variable, the transport:

1. disposable scratch PostgreSQL (``ScratchCluster``) + A1 ``local_agent.provision``
   (``g4v2`` profile, root/model/tools/runner fibers, four dedicated logins);
2. a ``v29_exec_owner`` login plus its committed ``owner_incarnations`` row
   (``max_action_deadline_ms=60000``, ``cleanup_margin_ms=1000``) and the frozen
   obligation compensation policy row;
3. ``CordisSqlDriver`` + ``SettlementProjectionWriter`` + ``RuntimeWorker`` with
   ``SmokeEffectLaneResolver`` (model -> ``v25_model``, tool -> refused) and the
   ``ModelOwnerGateway`` that binds the claimed effect to the V25 owner seam;
4. before the request: the owner callback proves the worker/observer/session
   connections are IDLE, the Cordis effect is claimed and the V25 obligation has a
   committed dispatch boundary; any failure there is a ``known_not_sent`` document
   (provably zero-send), never an exception;
5. one tool-free request (``action_deadline_ms=50000`` inside the owner's 60000
   cap, ``max_tokens=2048``, stream <=60 s); success requires the exact
   ``deepseek-flash`` model id, a committed/replayed projection, a terminal effect
   and exactly one settle receipt; the evidence keeps only statuses, counts and
   digests.

A missing prerequisite is reported as ``not_run`` and is never replaced by a fake
provider, a raw curl or a different model.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import sys
import tempfile
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterator, Mapping

EXIT_OK = 0
EXIT_FAILURE = 1
EXIT_CREDENTIALS_ABSENT = 2
EXIT_NOT_RUN = 3
EXIT_INVALID_ARGUMENTS = 64

LIVE_FLAG = "--real-provider-live"
SMOKE_FLAG = "--smoke"
DRY_RUN_FLAG = "--dry-run"
JOINT_FLAG = "--joint"
JOINT_CONTROL_FLAG = "--joint-control"
#: The A3 fixed prompt (G8 plan D.4): both pinned tools, then a 400-600 character
#: Chinese analysis, and no further tool call in the final answer.
REAL_JOINT_PROMPT = (
    "请各调用一次 repo_read_file 与 repo_get_code_structure（path 均为 Sources/Fixture.swift）。"
    "获得两项结果后，用中文写 400 到 600 字的分析，必须引用文件中的类型、函数和注释；"
    "最终答案不要再次调用工具。"
)
API_KEY_ENV = "DEEPSEEK_API_KEY"

#: The only permitted provider target.  The transport cannot be pointed elsewhere:
#: it takes no host, path or URL argument.
PROVIDER_ENDPOINT = "https://api.deepseek.com/chat/completions"
ENDPOINT_HOST = "api.deepseek.com"
ENDPOINT_PATH = "/chat/completions"
USER_AGENT = "pg-agent-v29-g8a/1"
SMOKE_MAX_STREAM_SECONDS = 60.0
SMOKE_READ_CHUNK_BYTES = 8192

if "https://" + ENDPOINT_HOST + ENDPOINT_PATH != PROVIDER_ENDPOINT:
    raise RuntimeError("deepseek endpoint constant drift")


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    control_path: str | None = None
    flags: list[str] = []
    index = 0
    while index < len(args):
        argument = args[index]
        if argument == JOINT_CONTROL_FLAG:
            if index + 1 >= len(args) or not args[index + 1] or args[index + 1].startswith("--"):
                print("invalid_arguments")
                return EXIT_INVALID_ARGUMENTS
            control_path = args[index + 1]
            index += 2
            continue
        if argument not in (LIVE_FLAG, SMOKE_FLAG, DRY_RUN_FLAG, JOINT_FLAG):
            print("invalid_arguments")
            return EXIT_INVALID_ARGUMENTS
        flags.append(argument)
        index += 1
    args = flags
    if control_path is not None and JOINT_FLAG not in args:
        print("invalid_arguments")
        return EXIT_INVALID_ARGUMENTS
    if LIVE_FLAG not in args:
        print("not_requested")
        return EXIT_OK
    key = inherited_api_key()
    if not key:
        print("credentials_absent")
        return EXIT_CREDENTIALS_ABSENT
    if SMOKE_FLAG in args and JOINT_FLAG in args:
        print("invalid_arguments")
        return EXIT_INVALID_ARGUMENTS
    if JOINT_FLAG in args:
        return _live_joint(key, dry_run=DRY_RUN_FLAG in args, control_path=control_path)
    if SMOKE_FLAG not in args:
        # A4 owns the single-request smoke only; the joint acceptance harness is
        # A3/integrator-owned and must not be simulated here.
        print("not_run: live_mode_unavailable")
        return EXIT_NOT_RUN
    return _live_smoke(key, dry_run=DRY_RUN_FLAG in args)


def inherited_api_key() -> str:
    """Return the inherited key or ``""``; never consults anything else."""
    value = os.environ.get(API_KEY_ENV)
    if not isinstance(value, str) or not value.strip():
        return ""
    return value


def scrubbed_child_environment() -> dict[str, str]:
    """Environment for every child process: provider/PG material is removed."""
    from v29.environment_policy import child_environment

    environment, _proof = child_environment()
    return environment


def _model_action_profile() -> Any:
    """Return the B3-M owner entry point, or ``None`` when it is not available."""
    try:
        from v29.exec.native import NativeOwnerModelExecute
    except Exception:  # noqa: BLE001 - an absent profile is a not_run, not a crash
        return None
    if not isinstance(NativeOwnerModelExecute, type):
        return None
    if not callable(getattr(NativeOwnerModelExecute, "execute_model", None)):
        return None
    return NativeOwnerModelExecute


# ---------------------------------------------------------------------------
# W1 smoke composition: real V25 owner + Cordis, transport injected
# ---------------------------------------------------------------------------

SMOKE_PROFILE = "g4v2"
SMOKE_CLAIM_OWNER = "g8-live-worker"
SMOKE_RUN_STEPS = 8
SMOKE_WORKER_MAX_STEPS = 4
#: Frozen obligation compensation policy row installed by the smoke bootstrap.
SMOKE_POLICY_ID = "0" * 64
SMOKE_ACTION_DEADLINE_MS = 50_000
SMOKE_OWNER_MAX_ACTION_DEADLINE_MS = 60_000
SMOKE_CLEANUP_MARGIN_MS = 1_000
SMOKE_TEXT = (
    "Controlled V29 G8-A smoke. Reply with one short sentence about the synthetic "
    "read-only fixture. Do not request any tool."
)
DRY_RUN_TEXT = "dry-run: synthetic reply for the offline smoke chain"
TERMINAL_EFFECT_STATUSES = frozenset(
    {"succeeded", "failed", "not_sent", "unknown", "cancelled"})
OBLIGATION_BOUNDARY_STATES = frozenset({"boundary_committed", "executing"})

_POLICY_INSERT = (
    "INSERT INTO v29_cordis.compensation_policies "
    "(compensation_policy_id, policy_version, template, template_canonical_bytes, "
    " unknown_safe, approval_required, created_by) "
    "VALUES (%s, 'g8-live', '{}'::jsonb, convert_to('{}', 'UTF8'), true, false, 'g8-live')"
)
_OWNER_INSERT = (
    "INSERT INTO v29_exec.owner_incarnations "
    "(owner_id, fence, owner_generation, activated_at_ms, admit_after_ms, "
    " max_action_deadline_ms, cleanup_margin_ms) VALUES (%s,%s,1,0,0,%s,%s)"
)
_OBLIGATION_SQL = (
    "SELECT external_execution_id, state, attribution_state "
    "FROM v29_exec.external_obligations WHERE effect_id=%s::uuid "
    "ORDER BY created_at LIMIT 2"
)
_BOUNDARY_SQL = (
    "SELECT boundary_id, fence FROM v29_exec.dispatch_boundaries "
    "WHERE execution_id=%s AND attempt=%s"
)
_EFFECT_SQL = (
    "SELECT status, outcome, attempt, fence FROM v29_cordis.effects "
    "WHERE effect_id=%s::uuid"
)
_RUN_SQL = "SELECT status FROM v29_cordis.runs WHERE run_id=%s::uuid"
_SETTLE_SQL = "SELECT count(*) FROM v29_exec.settle_receipts WHERE execution_id=%s"
_RECORD_SQL = (
    "SELECT core_state, outcome FROM v29_exec.execution_records "
    "WHERE execution_id=%s AND attempt=%s"
)


class SmokeRefusal(RuntimeError):
    """A named zero-send refusal inside the smoke composition."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class SmokeReport:
    """Redacted result of one smoke chain (never carries prompt/content/key)."""

    status: str
    reason: str | None
    dry_run: bool
    provider_model: str | None = None
    send_count: int = 0
    second_drive_send_count: int = 0
    idle_before_send: bool = False
    boundary_before_send: bool = False
    obligation_state: str | None = None
    effect_status: str | None = None
    effect_attempt: int | None = None
    effect_fence: int | None = None
    effect_ref: str | None = None
    execution_ref: str | None = None
    outcome: str | None = None
    projection: str | None = None
    settle_receipts: int = 0
    run_status: str | None = None
    run_terminal: bool = False
    text_deltas: int = 0
    evidence_dir: str | None = None
    evidence_retained: bool = False
    scratch_destroyed: bool = False

    def evidence(self) -> dict[str, Any]:
        """Public-safe evidence: statuses, counts and digests only."""
        return {
            "status": self.status,
            "reason": self.reason,
            "dry_run": self.dry_run,
            "provider_model": self.provider_model,
            "send_count": self.send_count,
            "second_drive_send_count": self.second_drive_send_count,
            "idle_before_send": self.idle_before_send,
            "boundary_before_send": self.boundary_before_send,
            "obligation_state": self.obligation_state,
            "effect_status": self.effect_status,
            "effect_attempt": self.effect_attempt,
            "effect_fence": self.effect_fence,
            "effect_ref": self.effect_ref,
            "execution_ref": self.execution_ref,
            "outcome": self.outcome,
            "projection": self.projection,
            "settle_receipts": self.settle_receipts,
            "run_status": self.run_status,
            "run_terminal": self.run_terminal,
            "text_deltas": self.text_deltas,
            "evidence_retained": self.evidence_retained,
            "scratch_destroyed": self.scratch_destroyed,
        }


class _CountingTransport:
    """Counts outbound attempts and keeps only a digest of each request body."""

    def __init__(self, inner: Any) -> None:
        self._inner = inner
        self.post_stream_calls = 0
        self.request_sha256: str | None = None
        self.deadline_seen: float | None = None

    def post_stream(self, *, body: bytes, deadline_monotonic: float) -> Any:
        self.post_stream_calls += 1
        self.request_sha256 = hashlib.sha256(bytes(body)).hexdigest()
        self.deadline_seen = float(deadline_monotonic)
        return self._inner.post_stream(body=body, deadline_monotonic=deadline_monotonic)


class _DryRunStream:
    def __init__(self, payload: bytes) -> None:
        self._payload = payload

    def __enter__(self) -> "_DryRunResponse":
        return _DryRunResponse(self._payload)

    def __exit__(self, *_exc: object) -> None:
        return None


class _DryRunResponse:
    status_code = 200

    def __init__(self, payload: bytes) -> None:
        self._payload = payload

    def iter_bytes(self) -> Iterator[bytes]:
        # Awkward pieces exercise the incremental SSE/UTF-8 path.
        step = max(1, len(self._payload) // 5)
        for start in range(0, len(self._payload), step):
            yield self._payload[start:start + step]


class DryRunTransport:
    """Socket-free transport used by ``--dry-run`` and by the offline gate.

    It returns one deterministic completion carrying the frozen provider model id,
    so every owner/Cordis/projection step runs for real; only the network byte
    exchange is simulated and every evidence line is marked ``dry_run``.
    """

    def __init__(self, text: str = DRY_RUN_TEXT) -> None:
        if not isinstance(text, str) or not text or "\n" in text:
            raise ValueError("text")
        self._text = text
        self.post_stream_calls = 0

    def post_stream(self, *, body: bytes, deadline_monotonic: float) -> _DryRunStream:
        from v29.contracts import sql_canonical
        from v29.runtime.deepseek_adapter import PROVIDER_MODEL

        self.post_stream_calls += 1
        base = {"id": "chatcmpl-dry-run", "object": "chat.completion.chunk",
                "created": 0, "model": PROVIDER_MODEL}
        frames = []
        for event in (
            dict(base, choices=[{"index": 0,
                                 "delta": {"role": "assistant", "content": self._text},
                                 "finish_reason": None}]),
            dict(base, choices=[{"index": 0, "delta": {}, "finish_reason": "stop"}]),
            dict(base, choices=[], usage={"prompt_tokens": 1, "completion_tokens": 1,
                                          "total_tokens": 2}),
        ):
            frames.append(b"data: " + sql_canonical.encode(event) + b"\n\n")
        frames.append(b"data: [DONE]\n\n")
        return _DryRunStream(b"".join(frames))


def _read_rows(connection: Any, sql: str, params: tuple[Any, ...] = ()) -> list[tuple[Any, ...]]:
    """One read-only projection that always ends its transaction."""
    try:
        with connection.cursor() as cursor:
            cursor.execute(sql, params)
            return cursor.fetchall()
    finally:
        try:
            connection.rollback()
        except Exception:  # noqa: BLE001 - a failed rollback must not hide a fact
            pass


def _install_policy(admin: Any) -> None:
    with admin.cursor() as cursor:
        cursor.execute(_POLICY_INSERT, (SMOKE_POLICY_ID,))
    admin.commit()


def _open_exec_owner(admin: Any, cluster: Any, owner_id: str, fence: str) -> tuple[str, Any]:
    """Create the ``v29_exec_owner`` login and its active incarnation."""
    from v29 import migrations

    login = "v29_g8a_owner_" + uuid.uuid4().hex[:10]
    with admin.cursor() as cursor:
        cursor.execute(
            migrations._STATIC_SQL(
                "CREATE ROLE {} LOGIN INHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE "
                "NOREPLICATION NOBYPASSRLS"
            ).format(migrations._STATIC_IDENT(login))
        )
        cursor.execute(
            migrations._STATIC_SQL("GRANT {} TO {}").format(
                migrations._STATIC_IDENT("v29_exec_owner"),
                migrations._STATIC_IDENT(login),
            )
        )
    admin.commit()
    connection = cluster.connect(login=login)
    with connection.cursor() as cursor:
        cursor.execute(_OWNER_INSERT, (owner_id, fence,
                                       SMOKE_OWNER_MAX_ACTION_DEADLINE_MS,
                                       SMOKE_CLEANUP_MARGIN_MS))
    connection.commit()
    return login, connection


def _make_evidence_dir() -> str:
    path = tempfile.mkdtemp(prefix="g8a-live-evidence-")
    os.chmod(path, 0o700)
    return path


def _model_action_profile() -> Any:
    """Return the landed B3-M owner entry point, or ``None`` when it is absent."""
    try:
        from v29.exec.native import NativeOwnerModelExecute
    except Exception:  # noqa: BLE001 - an absent profile is a not_run, not a crash
        return None
    if not isinstance(NativeOwnerModelExecute, type):
        return None
    if not callable(getattr(NativeOwnerModelExecute, "execute_model", None)):
        return None
    return NativeOwnerModelExecute


def _import_composition() -> Any:
    try:
        from v29.runtime import local_agent
    except Exception:  # noqa: BLE001 - absence is an honest not_run
        return None
    return local_agent if callable(getattr(local_agent, "provision", None)) else None


def _select_transport(key: str, dry_run: bool) -> Any:
    """The only place that may construct a credential-bound transport."""
    if dry_run:
        return DryRunTransport()
    return HttpDeepSeekTransport(key)


def _preflight(provisioned: Any, *, effect_id: str, attempt: int,
               execution_id: str, owner_fence: str) -> dict[str, Any]:
    """Read-only pre-send proof: connections IDLE, claim held, boundary committed.

    Runs inside the owner callback after claim/boundary and immediately before the
    request.  Every failure here is provably zero-send, so the callback turns it
    into a ``known_not_sent`` document instead of an exception.
    """
    for label, connection in (
        ("worker", provisioned.worker_connection),
        ("observer", provisioned.observer_connection),
        ("session", provisioned.session_connection),
    ):
        if getattr(connection, "closed", 0) not in (0, False):
            raise SmokeRefusal("connection_closed_" + label)
        if connection.get_transaction_status() != 0:
            raise SmokeRefusal("connection_not_idle_" + label)
    observer = provisioned.observer_connection
    obligations = _read_rows(observer, _OBLIGATION_SQL, (effect_id,))
    if len(obligations) != 1:
        raise SmokeRefusal("obligation_absent_or_ambiguous")
    external_id, state, _attribution = obligations[0]
    if str(external_id) != execution_id:
        raise SmokeRefusal("obligation_identity")
    if str(state) not in OBLIGATION_BOUNDARY_STATES:
        raise SmokeRefusal("obligation_" + str(state))
    boundaries = _read_rows(observer, _BOUNDARY_SQL, (execution_id, int(attempt)))
    if len(boundaries) != 1:
        raise SmokeRefusal("boundary_absent_or_ambiguous")
    boundary_id, fence = boundaries[0]
    if str(fence) != owner_fence:
        raise SmokeRefusal("boundary_fence")
    return {
        "idle": True,
        "boundary": True,
        "obligation_state": str(state),
        "boundary_ref": hashlib.sha256(str(boundary_id).encode()).hexdigest()[:16],
    }


def _build_gateway(executor: Any, holder: dict[str, Any]) -> Any:
    """``ModelOwnerGateway`` that exposes the current effect to the preflight."""
    from v29.runtime.model_owner import ModelOwnerGateway

    class _Gateway(ModelOwnerGateway):
        def send(self, owner: Any, dispatch: Any) -> Any:
            holder["effect_id"] = str(dispatch.effect_id)
            context = dispatch.context if isinstance(dispatch.context, Mapping) else {}
            holder["attempt"] = context.get("attempt")
            return super().send(owner, dispatch)

    return _Gateway(executor)


def _read_facts(observer: Any, run_id: str, effect_id: str, attempt: int,
                execution_id: str) -> dict[str, Any]:
    facts: dict[str, Any] = {"effect_id": effect_id, "execution_id": execution_id}
    effects = _read_rows(observer, _EFFECT_SQL, (effect_id,))
    if len(effects) == 1:
        status, _outcome, effect_attempt, fence = effects[0]
        facts.update({"effect_status": str(status), "attempt": int(effect_attempt),
                      "fence": int(fence)})
    runs = _read_rows(observer, _RUN_SQL, (run_id,))
    if len(runs) == 1:
        facts["run_status"] = str(runs[0][0])
    receipts = _read_rows(observer, _SETTLE_SQL, (execution_id,))
    facts["settle_receipts"] = int(receipts[0][0]) if receipts else 0
    records = _read_rows(observer, _RECORD_SQL, (execution_id, int(attempt)))
    if len(records) == 1:
        facts["core_state"] = str(records[0][0])
        facts["record_outcome"] = None if records[0][1] is None else str(records[0][1])
    return facts


def _ref(value: Any) -> str | None:
    if not isinstance(value, str) or not value:
        return None
    return hashlib.sha256(value.encode("utf-8")).hexdigest()[:16]


def _classify_smoke(facts: dict[str, Any], refusal: SmokeRefusal | None,
                    failure: str | None, sends: int) -> tuple[str, str | None]:
    if failure is not None:
        return "failed", failure
    if refusal is not None:
        return "not_run", refusal.reason
    if sends != 1 or facts.get("send_count") != 1:
        return "failed", "send_count_" + str(sends)
    if facts.get("second_drive_send_count") != sends:
        return "failed", "second_drive_resend"
    outcome = facts.get("outcome")
    if outcome != "responded_ok":
        return "failed", "outcome_" + str(outcome)
    projection = facts.get("projection")
    if projection not in {"committed", "replay"}:
        return "failed", "projection_" + str(projection)
    if facts.get("core_state") != "SETTLED":
        return "failed", "execution_" + str(facts.get("core_state"))
    if facts.get("effect_status") not in TERMINAL_EFFECT_STATUSES:
        return "failed", "effect_" + str(facts.get("effect_status"))
    if int(facts.get("settle_receipts", 0)) != 1:
        return "failed", "settle_receipts_" + str(facts.get("settle_receipts"))
    return "ok", None


def run_smoke(*, transport: Any, dry_run: bool = False, owner_factory: Any = None,
              cluster_factory: Any = None) -> SmokeReport:
    """Run the controlled single-request smoke chain for real, minus the network.

    ``transport`` is the only injected variable: the live entry passes the
    credential-bound HTTPS transport, the offline gate passes a stub.  Everything
    else — disposable scratch PostgreSQL, A1 provisioning, the V25 owner custody,
    the Cordis claim/projection and the settle receipts — is the production path.
    """
    from v29.exec import native
    from v29.runtime.cordis_sql_driver import CordisSqlDriver
    from v29.runtime.deepseek_adapter import PROVIDER_MODEL
    from v29.runtime.effect_lanes import SmokeEffectLaneResolver
    from v29.runtime.model_owner import (
        CordisEffectBindingReader,
        ModelEffectExecutor,
    )
    from v29.runtime.session import SessionAPI
    from v29.runtime.settlement_projection import SettlementProjectionWriter
    from v29.runtime.sql_session_port import SqlSessionPort
    from v29.runtime.worker import RuntimeWorker
    import v29.migrations as migrations

    owner_factory = owner_factory if owner_factory is not None else _model_action_profile()
    if owner_factory is None:
        return SmokeReport("not_run", "model_action_profile_unavailable", dry_run)
    local_agent = _import_composition()
    if local_agent is None:
        return SmokeReport("not_run", "live_composition_unavailable", dry_run)

    counted = _CountingTransport(transport)
    cluster = None
    provisioned = None
    owner_connection = None
    evidence_dir = None
    scratch_destroyed = False
    facts: dict[str, Any] = {"provider_model": PROVIDER_MODEL}
    holder: dict[str, Any] = {}
    deltas = {"count": 0}
    run_id = None
    executor = None
    refusal: SmokeRefusal | None = None
    failure: str | None = None
    try:
        create = (cluster_factory if cluster_factory is not None
                  else migrations.ScratchCluster.create)
        cluster = create(uuid.uuid4().hex, "g8a-live")
        provisioned = local_agent.provision(cluster, profile=SMOKE_PROFILE)
        _install_policy(provisioned.admin)
        owner_id = "g8a-v25-owner-" + uuid.uuid4().hex[:10]
        owner_fence = "g8a-v25-fence-" + uuid.uuid4().hex[:10]
        _login, owner_connection = _open_exec_owner(
            provisioned.admin, cluster, owner_id, owner_fence)
        evidence_dir = _make_evidence_dir()

        driver = CordisSqlDriver(
            provisioned.worker_connection,
            observer=provisioned.observer_connection,
            claim_owner=SMOKE_CLAIM_OWNER,
        )
        writer = SettlementProjectionWriter(driver)

        def preflight() -> None:
            effect_id = holder.get("effect_id")
            attempt = holder.get("attempt")
            if not isinstance(effect_id, str) or type(attempt) is not int:
                raise SmokeRefusal("effect_not_bound")
            execution_id = ModelEffectExecutor.execution_identity(effect_id, attempt)
            facts.update(_preflight(provisioned, effect_id=effect_id, attempt=attempt,
                                    execution_id=execution_id,
                                    owner_fence=owner_fence))

        executor = ModelEffectExecutor(
            transport=counted,
            owner=owner_factory(native.PermitAuthorityTransport(owner_connection)),
            binding_reader=CordisEffectBindingReader(driver),
            evidence_dir=evidence_dir,
            policy_id=SMOKE_POLICY_ID,
            owner_id=owner_id,
            owner_fence=owner_fence,
            tools_enabled=False,
            on_content=lambda _index, _text: deltas.__setitem__("count", deltas["count"] + 1),
            preflight=preflight,
            action_deadline_ms=SMOKE_ACTION_DEADLINE_MS,
            owner_max_action_deadline_ms=SMOKE_OWNER_MAX_ACTION_DEADLINE_MS,
        )
        gateway = _build_gateway(executor, holder)

        api = SessionAPI(SqlSessionPort(provisioned.session_connection),
                         incarnation_id="g8a-live-" + uuid.uuid4().hex)
        started = api.start(
            principal=provisioned.runtime.login,
            client_session_key="g8a-live-client-" + uuid.uuid4().hex,
            request_key="g8a-live-start-" + uuid.uuid4().hex,
            input={"text": SMOKE_TEXT},
            budget={"steps": SMOKE_RUN_STEPS},
            catalog={"owner_fiber_id": provisioned.runner_fiber_id},
        )
        if not started.get("ok") or started.get("disposition") not in {"committed", "replay"}:
            raise SmokeRefusal("start_refused")
        run_id = str(started["run_id"])

        worker = RuntimeWorker(
            driver, gateway, max_steps=SMOKE_WORKER_MAX_STEPS,
            effect_lanes=SmokeEffectLaneResolver(), settlement_projection=writer,
        )
        trail = worker.drive(run_id, run_barrier=False)
        first_send_count = counted.post_stream_calls
        second = RuntimeWorker(
            driver, gateway, max_steps=SMOKE_WORKER_MAX_STEPS,
            effect_lanes=SmokeEffectLaneResolver(), settlement_projection=writer,
        )
        second.drive(run_id, run_barrier=False)
        second_send_count = counted.post_stream_calls

        projection = None
        for entry in trail.get("trail", ()):  # type: ignore[union-attr]
            if isinstance(entry, Mapping) and entry.get("lane") == "v25_model":
                if entry.get("projection") is not None:
                    projection = str(entry["projection"])
        facts["projection"] = projection
        facts["send_count"] = first_send_count
        facts["second_drive_send_count"] = second_send_count
        facts["text_deltas"] = deltas["count"]
        facts["run_status"] = (str(trail.get("status"))
                               if isinstance(trail, Mapping) else None)
        facts["run_terminal"] = (bool(trail.get("terminal"))
                                 if isinstance(trail, Mapping) else False)
        outcome = executor.last_outcome
        facts["outcome"] = outcome.disposition if outcome is not None else None
        effect_id = holder.get("effect_id")
        attempt = holder.get("attempt")
        if isinstance(effect_id, str) and type(attempt) is int:
            facts.update(_read_facts(
                provisioned.observer_connection, run_id, effect_id, attempt,
                ModelEffectExecutor.execution_identity(effect_id, attempt)))
        if first_send_count == 0:
            reason = None
            if outcome is not None and outcome.reason:
                reason = str(outcome.reason)
            elif executor.last_refusal:
                reason = str(executor.last_refusal)
            raise SmokeRefusal(reason or "no_provider_attempt")
    except SmokeRefusal as exc:
        refusal = exc
    except migrations.PostgreSQLUnavailable:
        # Absent scratch PostgreSQL is an infrastructure not_run, not a failure.
        refusal = SmokeRefusal("scratch_postgresql_unavailable")
    except Exception as exc:  # noqa: BLE001 - the smoke reports, never fabricates
        failure = type(exc).__name__
    finally:
        if provisioned is not None:
            try:
                provisioned.close()
            except Exception:  # noqa: BLE001 - close is best effort
                pass
        if owner_connection is not None:
            try:
                owner_connection.close()
            except Exception:  # noqa: BLE001 - close is best effort
                pass
        if cluster is not None:
            try:
                scratch_destroyed = cluster.destroy() is True
            except Exception:  # noqa: BLE001 - cleanup is reported, never hidden
                scratch_destroyed = False

    status, reason = _classify_smoke(facts, refusal, failure, counted.post_stream_calls)
    evidence_retained = evidence_dir is not None and status != "ok"
    if status == "ok" and evidence_dir is not None:
        shutil.rmtree(evidence_dir, ignore_errors=True)
    return SmokeReport(
        status=status,
        reason=reason,
        dry_run=dry_run,
        provider_model=facts.get("provider_model"),
        send_count=int(facts.get("send_count", counted.post_stream_calls)),
        second_drive_send_count=int(facts.get("second_drive_send_count",
                                             counted.post_stream_calls)),
        idle_before_send=bool(facts.get("idle")),
        boundary_before_send=bool(facts.get("boundary")),
        obligation_state=facts.get("obligation_state"),
        effect_status=facts.get("effect_status"),
        effect_attempt=facts.get("attempt"),
        effect_fence=facts.get("fence"),
        effect_ref=_ref(facts.get("effect_id")),
        execution_ref=_ref(facts.get("execution_id")),
        outcome=facts.get("outcome"),
        projection=facts.get("projection"),
        settle_receipts=int(facts.get("settle_receipts", 0)),
        run_status=facts.get("run_status"),
        run_terminal=bool(facts.get("run_terminal")),
        text_deltas=int(facts.get("text_deltas", 0)),
        evidence_dir=evidence_dir,
        evidence_retained=evidence_retained,
        scratch_destroyed=scratch_destroyed,
    )


def smoke_evidence_line(report: SmokeReport) -> str:
    """One canonical, public-safe evidence line."""
    from v29.contracts import sql_canonical

    return sql_canonical.encode(report.evidence()).decode("utf-8")


def _live_smoke(key: str, *, dry_run: bool = False) -> int:
    profile = _model_action_profile()
    if profile is None:
        print("not_run: model_action_profile_unavailable")
        return EXIT_NOT_RUN
    if _import_composition() is None:
        print("not_run: live_composition_unavailable")
        return EXIT_NOT_RUN
    try:
        transport = _select_transport(key, dry_run)
    except Exception:  # noqa: BLE001 - a transport that cannot be built is a failure
        print("failed: transport_unavailable")
        return EXIT_FAILURE
    try:
        report = run_smoke(transport=transport, dry_run=dry_run, owner_factory=profile)
    except Exception as exc:  # noqa: BLE001 - the entry reports, never fabricates
        print("failed: " + type(exc).__name__)
        return EXIT_FAILURE
    if report.status == "ok":
        print(smoke_evidence_line(report))
        return EXIT_OK
    if report.status == "not_run":
        print("not_run: " + (report.reason or "unknown"))
        if report.evidence_dir and report.evidence_retained:
            print("evidence: " + report.evidence_dir)
        return EXIT_NOT_RUN
    print("failed: " + (report.reason or "unknown"))
    if report.evidence_dir:
        print("evidence: " + report.evidence_dir)
    return EXIT_FAILURE


def _joint_thread_id(live: Any) -> str:
    thread = getattr(live, "thread_id", None)
    if isinstance(thread, str) and thread:
        return thread
    return "v29r.%s.%s.%d" % (live.session_id, live.run_id, int(live.generation))


def _joint_cursor(live: Any, index: int) -> str:
    for name in ("cursor_after", "cursor_for_chunk"):
        method = getattr(live, name, None)
        if callable(method):
            value = method(index)
            if isinstance(value, str):
                return value
    value = getattr(live, "cursor", None)
    if isinstance(value, str):
        return value
    raise RuntimeError("joint_cursor_unavailable")


def _live_joint(key: str, *, dry_run: bool, control_path: str | None) -> int:
    """A3 joint acceptance: one real run, real native tools, UI reconnect.

    The provider transport is the only injected external boundary.  The run,
    tools, stream, receipts and latch are the A3 fixture's production-shaped
    chain.  The browser spec never starts the run: it receives the same
    session/run/generation/cursor from this parent and can only read.
    """
    import tempfile
    import threading

    from v29.runtime import g8_joint_ui

    tests_dir = str(Path(__file__).resolve().parents[1] / "tests")
    if tests_dir not in sys.path:
        sys.path.insert(0, tests_dir)
    try:
        import g8_joint_fixture as fixture
    except Exception:
        print("not_run: joint_fixture_unavailable")
        return EXIT_NOT_RUN
    opener = getattr(fixture, "open_joint_live", None)
    if not callable(opener):
        print("not_run: joint_fixture_unavailable")
        return EXIT_NOT_RUN
    if control_path is None and not dry_run:
        # The plan opens the harness control channel only by explicit opt-in.
        print("not_run: joint_control_required")
        return EXIT_NOT_RUN
    try:
        if dry_run:
            # The A3 fixture owns the offline scripted transport: it emits the
            # two tool calls and the three content deltas the joint matrix
            # asserts.  A dry run never reaches the provider either way.
            scripted = getattr(fixture, "ScriptedModelTransport", None)
            raw_transport = scripted() if callable(scripted) else _select_transport(key, dry_run)
        else:
            raw_transport = _select_transport(key, dry_run)
        transport = g8_joint_ui.CountingTransport(raw_transport, max_requests=4)
        control = None
        if not dry_run:
            from types import SimpleNamespace
            control = SimpleNamespace(mode="happy", prompt=REAL_JOINT_PROMPT)
        live = opener(transport=transport, control=control)
    except Exception as exc:  # noqa: BLE001 - a refused joint composition is a failure
        print("failed: " + type(exc).__name__)
        return EXIT_FAILURE
    temporary = None
    control = None
    bff = None
    drive_error: list[BaseException] = []
    drive_result: list[Any] = []

    def drive() -> None:
        try:
            drive_result.append(live.drive())
        except BaseException as exc:  # noqa: BLE001 - reported, never masked as success
            drive_error.append(exc)

    try:
        if control_path is None:
            temporary = tempfile.mkdtemp(prefix="g8a-joint-")
            control_path = os.path.join(temporary, "control.sock")
        status = getattr(live, "status", None)
        control = g8_joint_ui.JointControlSocket(
            control_path,
            release_chunk=lambda index: bool(live.release_chunk(index)),
            chunk_status=(status if callable(status) else (lambda: {})),
            dispose=(lambda reason: live.dispose(reason)) if callable(getattr(live, "dispose", None)) else None,
        )
        control.start()
        principal = getattr(getattr(live, "principal", None), "principal_id", None)
        bff = g8_joint_ui.start_bff(
            control_url=live.control_url, stream_url=live.stream_url,
            control_token=live.token, ui_token=uuid.uuid4().hex,
            principal=principal if isinstance(principal, str) and principal else "local-owner",
        )
        worker = threading.Thread(target=drive, name="g8a-joint-drive", daemon=True)
        worker.start()
        if not live.wait_chunk(1, timeout=60.0 if dry_run else 150.0):
            print("failed: joint_chunk_1_not_committed")
            return EXIT_FAILURE
        thread_id = _joint_thread_id(live)
        cursor = _joint_cursor(live, 1)
        evidence_path = os.path.join(os.path.dirname(control_path), "joint-ui-evidence.json")
        completed = g8_joint_ui.run_joint_spec(
            bff_url=bff.url, ui_token=bff.ui_token, thread_id=thread_id,
            cursor=cursor, run_id=str(live.run_id), session_id=str(live.session_id),
            generation=int(live.generation), control_path=control_path,
            evidence_path=evidence_path,
            extra_env=(None if dry_run else {"G8A_JOINT_REAL": "1"}),
        )
        ui_evidence: Any = None
        try:
            with open(evidence_path, "r", encoding="utf-8") as stream:
                ui_evidence = json.load(stream)
        except (OSError, ValueError):
            ui_evidence = None
        worker.join(timeout=120.0)
        if worker.is_alive():
            print("failed: joint_drive_timeout")
            return EXIT_FAILURE
        if drive_error:
            print("failed: joint_drive_" + type(drive_error[0]).__name__)
            return EXIT_FAILURE
        evidence = getattr(live, "evidence", None)
        report = evidence() if callable(evidence) else (drive_result[0] if drive_result else {})
        judgement = report.get("judgement") if isinstance(report, Mapping) else None
        observation = {
            "transport": type(raw_transport).__name__,
            "post_stream_calls": int(getattr(transport, "post_stream_calls", 0)),
            "request_digests": list(getattr(transport, "request_digests", [])),
            "provider_model": getattr(transport, "last_provider_model", None),
            "refusals": list(getattr(transport, "refusals", [])),
        }
        summary = {
            "schema": "v29-g8a-joint-live/v1",
            "dry_run": bool(dry_run),
            "spec_exit": int(completed.returncode),
            "argv": list(sys.argv),
            "spec_argv": ["node", "--test", "tests/joint.spec.ts"],
            "thread_id": thread_id,
            "run_id": str(live.run_id), "session_id": str(live.session_id),
            "generation": int(live.generation),
            "control_commands": list(control.commands),
            "transport_observation": observation,
            "ui_evidence": ui_evidence,
            "judgement": judgement,
            "report": (report if isinstance(report, Mapping) else {}),
        }
        print(json.dumps(summary, ensure_ascii=False, sort_keys=True))
        if completed.returncode != 0:
            tail = (completed.stdout or b"").decode("utf-8", "replace")[-2000:]
            print("joint_spec_output_tail: " + tail.replace("\n", " ")[:2000])
            return EXIT_FAILURE
        status = judgement.get("status") if isinstance(judgement, Mapping) else None
        if status == "pass":
            return EXIT_OK
        if status == "not_qualified":
            return EXIT_NOT_RUN
        return EXIT_FAILURE
    finally:
        if bff is not None:
            try:
                bff.stop()
            except Exception:
                pass
        if control is not None:
            try:
                control.stop()
            except Exception:
                pass
        close = getattr(live, "close", None)
        if callable(close):
            try:
                close()
            except Exception:
                pass
        if temporary is not None:
            try:
                os.rmdir(temporary)
            except OSError:
                pass


class HttpDeepSeekTransport:
    """Credential-bound HTTPS transport for the frozen endpoint.

    The constructor accepts the key and nothing else, so there is no code path
    that can select another host, another path, a proxy or an extra header.  No
    redirect is ever followed: ``http.client`` does not follow them, and a 3xx
    status is returned to the adapter, which rejects it.
    """

    def __init__(self, api_key: str, *, max_stream_seconds: float = SMOKE_MAX_STREAM_SECONDS) -> None:
        if not isinstance(api_key, str) or not api_key.strip():
            raise ValueError("api_key")
        if type(max_stream_seconds) not in (int, float) or not 0 < max_stream_seconds <= 60.0:
            raise ValueError("max_stream_seconds")
        self._api_key = api_key
        self._max_stream_seconds = float(max_stream_seconds)

    def __repr__(self) -> str:
        return "HttpDeepSeekTransport(<redacted>)"

    __str__ = __repr__

    def post_stream(self, *, body: bytes, deadline_monotonic: float) -> "_PostStream":
        if not isinstance(body, (bytes, bytearray)) or not body:
            raise ValueError("body")
        return _PostStream(self._api_key, bytes(body), float(deadline_monotonic),
                           self._max_stream_seconds)


class _PostStream:
    """One request/response pair; closing is unconditional and idempotent."""

    def __init__(self, api_key: str, body: bytes, deadline_monotonic: float,
                 max_stream_seconds: float) -> None:
        self._api_key = api_key
        self._body = body
        self._deadline = deadline_monotonic
        self._max_stream_seconds = max_stream_seconds
        self._connection: Any = None
        self._response: Any = None

    def __enter__(self) -> "_HttpStreamResponse":
        # Imported here so that mere module import performs no socket-related work.
        import http.client

        from v29.runtime.deepseek_adapter import NotSentError, ProviderStreamError

        remaining = self._deadline - time.monotonic()
        if remaining <= 0:
            raise NotSentError("deadline_before_connect")
        connection = http.client.HTTPSConnection(
            ENDPOINT_HOST, timeout=min(remaining, self._max_stream_seconds))
        try:
            connection.connect()
        except OSError:
            connection.close()
            # A failed connect provably wrote no request byte.
            raise NotSentError("connect_failed") from None
        self._connection = connection
        try:
            connection.request("POST", ENDPOINT_PATH, body=self._body, headers={
                "Authorization": "Bearer " + self._api_key,
                "Content-Type": "application/json",
                "Accept": "text/event-stream",
                "User-Agent": USER_AGENT,
            })
            self._response = connection.getresponse()
        except Exception:  # noqa: BLE001 - after a connect the outcome is unknown
            self._close()
            raise ProviderStreamError("request_write_failed") from None
        return _HttpStreamResponse(self._response)

    def __exit__(self, *_exc: object) -> None:
        self._close()

    def _close(self) -> None:
        response, connection = self._response, self._connection
        self._response = None
        self._connection = None
        for resource in (response, connection):
            if resource is None:
                continue
            try:
                resource.close()
            except Exception:  # noqa: BLE001 - close cannot change the outcome
                continue


class _HttpStreamResponse:
    """Minimal ``StreamResponse`` over an ``http.client`` response."""

    def __init__(self, response: Any) -> None:
        self.status_code = int(getattr(response, "status", 0))
        self._response = response

    def iter_bytes(self) -> Iterator[bytes]:
        read = getattr(self._response, "read1", None) or self._response.read
        while True:
            chunk = read(SMOKE_READ_CHUNK_BYTES)
            if not chunk:
                return
            yield chunk


if __name__ == "__main__":
    raise SystemExit(main())
