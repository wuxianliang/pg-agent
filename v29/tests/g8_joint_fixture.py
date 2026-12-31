"""V29 G8-A A3 joint-acceptance fixture (Phase 2, always offline).

This module builds **one** joint world for the A3 qualification on the registered
``g8-local-agent`` profile (G5H closure + S1/S2 step 29 + S5 step 30 + the G8-S
stream wake step 32 + final-only step 33 + the G10 native service step 31):

* A1 provisioning order: root, a model contribution (``slot:model:main``), the
  N1 native service install contributing the two pinned tool slots, and a runner
  that requires all three;
* the real V25/B3-M model lane (``ModelOwnerGateway`` + ``ModelEffectExecutor``
  inside the native owner custody) with only the network transport injected --
  the offline gate passes a scripted SSE transport, the controlled parent passes
  the A4 ``DeepSeekTransport``;
* the real G10 native tool lane: ``NativeToolGateway`` over the N1 narrow entries
  (``native_binding_begin``/``publish_ready``/``effect_bind``/``effect_settle``/
  ``revoke``/``confirm_release``) with the real ``repoprompt-tool-host`` child
  and the synthetic read-only ``g10_workspace`` root;
* the production ``CordisSqlDriver``, ``SettlementProjectionWriter`` and
  ``RuntimeWorker`` with ``PinnedEffectLaneResolver({run_id: LanePins.joint()})``
  (``v25_model`` + ``native_tool``);
* the landed S6 sink: one non-empty upstream ``content`` delta becomes one R2
  store write (outside any transaction) and one ``append_model_text``
  transaction/commit.  Nothing splits, merges or re-sends a delta;
* ``ChunkLatchProbe`` for deterministic, event-based (never sleep) disconnect /
  reconnect handoffs through the S6 ``ChunkLatch`` hooks.

``run_joint_live`` is the entry the controlled parent imports: it provisions the
world, starts exactly one run, drives it with the injected transport, and returns
redacted evidence (counts, digests and statuses only -- never prompt, body text,
key or path material).  ``control`` is an optional duck-typed injection object:

* ``latch`` -- an S6 ``ChunkLatch`` (release delta N after the browser applied
  delta N-1);
* ``crash_after_child_frame`` -- a callable ``(executor) -> None`` installed as
  ``ExecutorHooks.after_child_frame_received`` (the real crash vector);
* ``mode`` -- ``"happy"`` (default) or ``"crash"``;
* ``prompt`` -- optional prompt override;
* ``on_ready(session)`` -- called once the run and gateway exist, before driving;
* ``before_close(session)`` -- called before the worker's terminal close;
* ``evidence()`` -- optional extra redacted facts for the caller.

A unix-socket control implements the same methods and may block inside the latch
hooks; the caller is responsible for servicing its socket on another thread.
"""
from __future__ import annotations

import hashlib
import json
import os
import tempfile
import threading
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Iterator, Mapping, Sequence

from v29.contracts import sql_canonical
from v29.cordis.sql_command_port import SqlCommandPort
from v29.cordis.stream_reader import (
    ReadPrincipal,
    SqlStreamPageSource,
    StreamRead,
    StreamReader,
)
from v29.cordis.stream_writer import ModelTextWriter
from v29.exec import native as native_exec
from v29.native import contracts as native_contracts
from v29.native import executor as native_executor
from v29.native import protocol as native_wire
from v29.native.binding import NativeQualificationPolicyV1
from v29.runtime import local_agent
from v29.runtime.cordis_sql_driver import CordisSqlDriver
from v29.runtime.deepseek_adapter import PROVIDER_MODEL
from v29.runtime.effect_lanes import LanePins, PinnedEffectLaneResolver
from v29.runtime.local_control import LocalControl
from v29.runtime.local_control_http import ControlServer
from v29.runtime.local_stream_http import LocalStreamHTTP, MappingAuthenticator
from v29.runtime.gateway import (
    ExecutionResult,
    GatewayDispatch,
    ProviderCapabilities,
    ProviderOwner,
)
from v29.runtime.model_owner import (
    CordisEffectBindingReader,
    ModelEffectExecutor,
    ModelOwnerGateway,
)
from v29.runtime.native_tool_gateway import (
    GET_CODE_STRUCTURE_SLOT,
    NATIVE_SLOTS,
    READ_FILE_SLOT,
    NativeToolGateway,
    SqlRunPlanResolver,
)
from v29.runtime.session import SessionAPI, derive_session_id
from v29.runtime.settlement_projection import SettlementProjectionWriter
from v29.runtime.sql_session_port import SqlSessionPort
from v29.streams import contracts as wire
from v29.streams.payload_store import ImmutableByteStore
from v29.streams.producer import ModelTextProducer
from v29.streams.sink import ChunkLatch, ModelTextSink
from v29.streams.subscriptions import StreamSubscriptions
import v29.migrations as migrations

REPO_ROOT = Path(__file__).resolve().parents[2]

#: The A3 profile: G5H closure + steps 29/30/31.  Step 32 stays the unknown
#: probe, so a drift is refused by the registry rather than tolerated.
PROFILE = "g8-local-agent"
REQUIRED_VERSIONS = migrations.G8_LOCAL_AGENT_REQUIRED_VERSIONS
CLAIM_OWNER = "g8-joint-worker"
RUN_BUDGET: Mapping[str, int] = {"steps": 8}
WORKER_MAX_STEPS = 8

#: Frozen composition rows (same values the controlled A4 entry commits).
POLICY_ID = "0" * 64
OWNER_MAX_ACTION_DEADLINE_MS = 60_000
ACTION_DEADLINE_MS = 50_000
CLEANUP_MARGIN_MS = 1_000

#: N0 artifact and synthetic read-only workspace (the real Swift tool host).
NATIVE_MANIFEST_PATH = REPO_ROOT / "v29" / "native" / "repoprompt_host" / "manifest.json"
NATIVE_ARTIFACT_PATH = REPO_ROOT / "v29" / "native" / "repoprompt_host" / "build" / "repoprompt-tool-host"
NATIVE_ROOT_PATH = REPO_ROOT / "v29" / "tests" / "fixtures" / "g10_workspace"
NATIVE_ROOT_BINDING = "fixture:g10_workspace"
NATIVE_TOOLS = ("read_file", "get_code_structure")

FIXTURE_PATH = "Sources/Fixture.swift"
#: Identifiers that only exist inside the real synthetic workspace, so a tool
#: result can never be reconstructed from the file name.
FIXTURE_SYMBOLS = ("HollowLantern", "quenchBaseline", "KestrelWitness")
FIXTURE_COMMENT_MARKER = "synthetic read-only workspace"

#: Upstream deltas for the final round.  Each delta becomes exactly one
#: ``append_model_text`` commit.  No C0 control character appears in any delta:
#: the joined answer also enters a SQL-canonical settlement envelope, and keeping
#: it control-free keeps the Python/SQL canonical bytes identical.
DELTAS: tuple[str, ...] = (
    "先读文件，再取结构：两项结果都来自同一个合成只读工作区。",
    "第一项工具给出完整正文与注释，第二项工具给出类型、字段和函数签名。",
    "两轮模型请求之间没有本地拼接，最终答复按上游 delta 逐块提交。",
)
FINAL_TEXT = "".join(DELTAS)

#: Fixed prompts.  Each marker selects one scripted model story and is the only
#: run-scoped input (never a tool argument, browser field or gateway reply).
PROMPT_TWO_TOOLS = (
    "joint-two-tools: 请各调用一次 repo_read_file 与 repo_get_code_structure，"
    "拿到两项结果后用中文写一段分析，不要再次调用工具。"
)
PROMPT_CRASH = "joint-crash: 请调用一次 repo_read_file；这次工具会崩溃，不要重试。"
#: The controlled real-provider prompt (G8 plan §D.4): it has no scripted marker
#: because the real model, not the frame plan, decides the tools and deltas.
REAL_PROMPT = (
    "请分析这个合成只读工作区中的 Sources/Fixture.swift。你必须先各调用一次 "
    "repo_read_file 与 repo_get_code_structure；在拿到两项结果之前不要提交最终答案。"
    "拿到两项结果后，用中文写一段 400–600 字的分析，说明文件里的类型、字段、函数和注释，"
    "最后给出结论。最终答案不要再调用任何工具。"
)
MARKER_TWO_TOOLS = "joint-two-tools"
MARKER_CRASH = "joint-crash"
MARKERS = (MARKER_TWO_TOOLS, MARKER_CRASH)

TOOL_NAME_READ = "repo_read_file"
TOOL_NAME_STRUCTURE = "repo_get_code_structure"

#: Event-based handoff budget; a timeout is a hard failure, never a sleep.
LATCH_TIMEOUT_SECONDS = 120.0
JOIN_TIMEOUT_SECONDS = 300.0

POLICY_INSERT = (
    "INSERT INTO v29_cordis.compensation_policies "
    "(compensation_policy_id, policy_version, template, template_canonical_bytes, "
    " unknown_safe, approval_required, created_by) "
    "VALUES (%s, 'g8-joint', '{}'::jsonb, convert_to('{}', 'UTF8'), true, false, 'g8-joint')"
)
OWNER_INSERT = (
    "INSERT INTO v29_exec.owner_incarnations "
    "(owner_id, fence, owner_generation, activated_at_ms, admit_after_ms, "
    " max_action_deadline_ms, cleanup_margin_ms) VALUES (%s,%s,1,0,0,%s,%s)"
)
OBLIGATION_SQL = (
    "SELECT external_execution_id, state, attribution_state "
    "FROM v29_exec.external_obligations WHERE effect_id=%s::uuid "
    "ORDER BY created_at LIMIT 2"
)
BOUNDARY_SQL = (
    "SELECT boundary_id, fence FROM v29_exec.dispatch_boundaries "
    "WHERE execution_id=%s AND attempt=%s"
)
OBLIGATION_BOUNDARY_STATES = frozenset({"boundary_committed", "executing"})


class JointFixtureError(RuntimeError):
    """The fixture world is not in the shape A3 requires."""


# ---------------------------------------------------------------------------
# provisioning (A1 order + N1 native install, g8-local-agent)
# ---------------------------------------------------------------------------


def ensure_scratch_postgresql() -> None:
    """Stage the frozen G5 executor package when the private copy is absent."""
    try:
        ready = migrations.g5_executor_package_ready(migrations.G5_EXECUTOR_PACKAGE_DIR)
    except Exception:  # noqa: BLE001 - an unreadable package is simply not ready
        ready = False
    if ready:
        return
    import sys

    here = str(Path(__file__).resolve().parent)
    if here not in sys.path:
        sys.path.insert(0, here)
    import test_g5_executor_registry  # noqa: PLC0415 - optional heavy helper

    test_g5_executor_registry.ensure_g5_executor_package()


def bootstrap_profile(admin: Any, *, profile: str = PROFILE) -> tuple[int, ...]:
    """Apply the frozen ``g8-local-agent`` chain and return the applied versions."""
    if profile != PROFILE:
        raise ValueError("the A3 joint fixture only supports the g8-local-agent profile")
    registry = migrations._load_step_registry(profile=profile)
    applied = tuple(migrations._apply_registered_steps(admin, registry))
    if applied and applied != REQUIRED_VERSIONS[len(REQUIRED_VERSIONS) - len(applied):]:
        raise JointFixtureError("unexpected applied migration chain")
    return applied


def _read_rows(connection: Any, sql: str, params: Sequence[Any] = ()) -> list[tuple[Any, ...]]:
    try:
        with connection.cursor() as cursor:
            cursor.execute(sql, tuple(params))
            rows = [] if cursor.description is None else cursor.fetchall()
    finally:
        connection.rollback()
    return [tuple(row) for row in rows]


def native_call(connection: Any, function: str, payload: Mapping[str, Any]) -> dict[str, Any]:
    """One N1 narrow entry: canonical bytes in, canonical bytes out, then commit."""
    raw = native_wire.canonical_bytes(payload)
    with connection.cursor() as cursor:
        cursor.execute(f"SELECT v29_cordis.{function}(%s::bytea)", (raw,))
        row = cursor.fetchone()
    connection.commit()
    if row is None or row[0] is None:
        raise JointFixtureError(f"{function} returned no receipt")
    response = native_wire.parse_canonical_bytes(bytes(row[0]))
    if not isinstance(response, Mapping):
        raise JointFixtureError(f"{function} returned a non-object receipt")
    return dict(response)


def install_policy(admin: Any) -> None:
    with admin.cursor() as cursor:
        cursor.execute(POLICY_INSERT, (POLICY_ID,))
    admin.commit()


def open_model_owner(cluster: Any, admin: Any, *, owner_id: str,
                     owner_fence: str) -> tuple[str, Any]:
    """Create the ``v29_exec_owner`` login and its active incarnation row."""
    login = "v29_g8a_joint_" + uuid.uuid4().hex[:10]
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
        cursor.execute(OWNER_INSERT, (owner_id, owner_fence,
                                      OWNER_MAX_ACTION_DEADLINE_MS, CLEANUP_MARGIN_MS))
    connection.commit()
    return login, connection


def evidence_dir() -> str:
    path = tempfile.mkdtemp(prefix="g8a-joint-evidence-")
    os.chmod(path, 0o700)
    return path


def _remove_tree(path: str) -> None:
    if not path:
        return
    try:
        for root, dirs, files in os.walk(path, topdown=False):
            for name in files:
                os.unlink(os.path.join(root, name))
            for name in dirs:
                os.rmdir(os.path.join(root, name))
        os.rmdir(path)
    except OSError:
        pass


def load_native_descriptor() -> native_contracts.NativeServiceDescriptorV1:
    """Load the frozen N0 descriptor from the pinned manifest."""
    manifest = json.loads(NATIVE_MANIFEST_PATH.read_text(encoding="utf-8"))
    return native_contracts.NativeServiceDescriptorV1.from_manifest(
        manifest, root_binding=NATIVE_ROOT_BINDING)


def install_native_service(loader_connection: Any, admin: Any, port: SqlCommandPort,
                           root_owner: Mapping[str, str]) -> dict[str, Any]:
    """Approve, qualify, install and activate the N1 native service."""
    descriptor = load_native_descriptor()
    if not NATIVE_ARTIFACT_PATH.is_file():
        raise JointFixtureError("the N0 Swift artifact is absent")
    digest = native_wire.sha256_file(NATIVE_ARTIFACT_PATH)
    if digest != descriptor.artifact.digest:
        raise JointFixtureError("the N0 artifact digest changed")
    approval = native_contracts.NativeServiceApprovalV1(
        approval_id=str(uuid.uuid4()),
        artifact_digest=descriptor.artifact.digest,
        artifact_size_bytes=descriptor.artifact.size_bytes,
        platform=descriptor.artifact.platform,
        signer=descriptor.artifact.signer,
        protocol_digest=descriptor.protocol.digest,
        implemented_catalog_digest=descriptor.implemented_catalog_digest,
        source_catalog_digest=descriptor.source_catalog_digest,
    )
    approved = native_call(loader_connection, "native_service_approve_v1", approval.payload())
    if approved.get("error"):
        raise JointFixtureError(f"native approval refused: {approved['error']}")
    qualification = native_call(loader_connection, "native_service_qualification_v1",
                                {"v": 1, "action": "enable"})
    if qualification.get("error"):
        raise JointFixtureError(f"native qualification refused: {qualification['error']}")
    payload = native_contracts.NativeServiceInstallPayloadV1(
        install_id=str(uuid.uuid4()),
        fiber_id=str(uuid.uuid4()),
        approval_id=approval.approval_id,
        identity="g8-joint-native",
        version="1",
        scope={"mode": "existing", "id": root_owner["scope_id"]},
        owner={"fiber_id": root_owner["fiber_id"], "episode_id": root_owner["episode_id"]},
        descriptor=descriptor,
    )
    installed = native_call(loader_connection, "install_native_v1", payload.payload())
    if installed.get("disposition") != "committed":
        raise JointFixtureError(f"native install refused: {installed}")
    native_owner = local_agent.activate_fiber(port, admin, payload.fiber_id,
                                             label="g8-joint-native")
    return {
        "descriptor": descriptor,
        "approval_id": approval.approval_id,
        "install_id": payload.install_id,
        "fiber_id": payload.fiber_id,
        "owner": native_owner,
        "qualification": qualification.get("state"),
    }


class CountingDriver(CordisSqlDriver):
    """Production driver with read-only counters for the A3 invariants."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.step_calls = 0
        self.settle_calls = 0
        self.refresh_calls = 0

    def step(self, run_id: str, *, allow_dispatch: bool = True) -> Any:
        self.step_calls += 1
        return super().step(run_id, allow_dispatch=allow_dispatch)

    def settle(self, run_id: str, effect_id: str, token: Mapping[str, Any],
               outcome: Mapping[str, Any]) -> Mapping[str, Any]:
        self.settle_calls += 1
        return super().settle(run_id, effect_id, token, outcome)

    def refresh(self, run_id: str) -> Mapping[str, Any]:
        self.refresh_calls += 1
        return super().refresh(run_id)


@dataclass
class JointWorld:
    """One joint world: connections, fibers, owner rows and the runtime seams."""

    cluster: Any
    admin: Any
    loader: local_agent.LoginHandle
    runtime: local_agent.LoginHandle
    operator: local_agent.LoginHandle
    observer: local_agent.LoginHandle
    loader_connection: Any
    session_connection: Any
    worker_connection: Any
    observer_connection: Any
    operator_connection: Any
    control_connection: Any
    text_connection: Any
    owner_connection: Any
    native_connection: Any
    root_owner: Mapping[str, str]
    runner_fiber_id: str
    descriptor: native_contracts.NativeServiceDescriptorV1
    native_install_id: str
    native_fiber_id: str
    native_owner: Mapping[str, str]
    applied: tuple[int, ...]
    owner_id: str
    owner_fence: str
    evidence_dir: str
    r2_root: str
    driver: CountingDriver
    projection: SettlementProjectionWriter
    session_api: SessionAPI
    lane_pins: LanePins
    evidence_owned: bool = True
    starts: list[str] = field(default_factory=list)
    _closed: bool = field(default=False, repr=False)

    # -- lifecycle -------------------------------------------------------

    def connections(self) -> tuple[Any, ...]:
        return (
            self.admin, self.loader_connection, self.session_connection,
            self.worker_connection, self.observer_connection,
            self.operator_connection, self.control_connection,
            self.text_connection, self.owner_connection, self.native_connection,
        )

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        for connection in self.connections():
            try:
                connection.close()
            except BaseException:  # noqa: BLE001 - close is best effort
                pass
        if self.evidence_owned:
            _remove_tree(self.evidence_dir)
        _remove_tree(self.r2_root)

    # -- start -----------------------------------------------------------

    def start(self, text: str, *, client_key: str | None = None,
              request_key: str | None = None) -> dict[str, Any]:
        client_key = client_key or "g8-joint-client-" + uuid.uuid4().hex
        request_key = request_key or "g8-joint-start-" + uuid.uuid4().hex
        started = self.session_api.start(
            principal=self.runtime.login,
            client_session_key=client_key,
            request_key=request_key,
            input={"text": text},
            budget=dict(RUN_BUDGET),
            catalog={"owner_fiber_id": self.runner_fiber_id},
        )
        if started.get("ok") is not True or started.get("disposition") not in {"committed", "replay"}:
            raise JointFixtureError(f"start refused: {started}")
        run_id = str(started["run_id"])
        self.starts.append(run_id)
        return started

    def ensure_stream(self, run_id: str) -> dict[str, Any]:
        return ensure_stream(self.control_connection, run_id)

    def lane_resolver(self) -> PinnedEffectLaneResolver:
        return PinnedEffectLaneResolver({run_id: self.lane_pins for run_id in self.starts})

    def plan_resolver(self) -> SqlRunPlanResolver:
        # The N1 native descriptor/binding tables are not readable by the runtime
        # or readonly roles; the trusted composition resolves the (untrusted)
        # plan with the scratch bootstrap and every value is re-verified inside
        # ``native_binding_begin``/``native_effect_bind`` before it is used.
        return SqlRunPlanResolver(self.admin)


def provision_joint(cluster: Any, *, evidence_dir_override: str | None = None) -> JointWorld:
    """Provision the joint world exactly in the frozen A1 + N1 order."""
    ensure_scratch_postgresql()
    migrations._stage_g5_executor_extension(cluster.install_dir)
    admin = cluster.connect()
    opened: list[Any] = [admin]
    world: JointWorld | None = None
    try:
        applied = bootstrap_profile(admin)
        handles: dict[str, local_agent.LoginHandle] = {}
        connections: dict[str, Any] = {}
        for group in local_agent.LOGIN_GROUPS:
            handle = local_agent.create_login(admin, cluster, group)
            handles[group] = handle
            connections[group] = cluster.connect(login=handle.login)
            opened.append(connections[group])
        runtime = handles["v29_runtime"]
        control_connection = cluster.connect(login=runtime.login)
        opened.append(control_connection)
        # The S6 text writer owns its own runtime session: every append commits
        # exactly one transaction on an otherwise idle connection.
        text_connection = cluster.connect(login=runtime.login)
        opened.append(text_connection)
        # The N3 gateway performs the six narrow N1 writes on its own session.
        native_connection = cluster.connect(login=runtime.login)
        opened.append(native_connection)
        # A1 keeps the session port and the Cordis writer on separate sessions of
        # the same runtime login; the fixture does the same explicitly.
        worker_connection = cluster.connect(login=runtime.login)
        opened.append(worker_connection)

        port = SqlCommandPort(connections["v29_loader_admin"])
        root = local_agent.install_root(port)
        root_owner = local_agent.activate_fiber(
            port, admin, root["fiber_id"], label="g8-joint-root")
        model = local_agent.install_owned(
            port, root_owner,
            provides=((local_agent.MODEL_SLOT, "model_call",
                       local_agent.MODEL_CONTRACT_VERSION),),
            label="g8-joint-model",
        )
        local_agent.activate_fiber(port, admin, model["fiber_id"], label="g8-joint-model")
        native = install_native_service(connections["v29_loader_admin"], admin, port,
                                        root_owner)
        runner = local_agent.install_owned(
            port, root_owner,
            requires=(local_agent.MODEL_SLOT, READ_FILE_SLOT, GET_CODE_STRUCTURE_SLOT),
            label="g8-joint-runner")
        runner_owner = local_agent.activate_fiber(
            port, admin, runner["fiber_id"], label="g8-joint-runner")

        install_policy(admin)
        owner_id = "g8a-joint-owner-" + uuid.uuid4().hex[:10]
        owner_fence = "g8a-joint-fence-" + uuid.uuid4().hex[:10]
        _owner_login, owner_connection = open_model_owner(
            cluster, admin, owner_id=owner_id, owner_fence=owner_fence)
        opened.append(owner_connection)

        driver = CountingDriver(worker_connection,
                                observer=connections["v29_readonly"],
                                claim_owner=CLAIM_OWNER)
        session_api = SessionAPI(
            SqlSessionPort(connections["v29_runtime"]),
            incarnation_id="g8-joint-" + uuid.uuid4().hex,
        )
        world = JointWorld(
            cluster=cluster,
            admin=admin,
            loader=handles["v29_loader_admin"],
            runtime=runtime,
            operator=handles["v29_operator"],
            observer=handles["v29_readonly"],
            loader_connection=connections["v29_loader_admin"],
            session_connection=connections["v29_runtime"],
            worker_connection=worker_connection,
            observer_connection=connections["v29_readonly"],
            operator_connection=connections["v29_operator"],
            control_connection=control_connection,
            text_connection=text_connection,
            owner_connection=owner_connection,
            native_connection=native_connection,
            root_owner=dict(root_owner),
            runner_fiber_id=runner_owner["fiber_id"],
            descriptor=native["descriptor"],
            native_install_id=native["install_id"],
            native_fiber_id=native["fiber_id"],
            native_owner=dict(native["owner"]),
            applied=applied,
            owner_id=owner_id,
            owner_fence=owner_fence,
            evidence_dir=(evidence_dir_override if evidence_dir_override is not None
                          else evidence_dir()),
            evidence_owned=evidence_dir_override is None,
            r2_root=tempfile.mkdtemp(prefix="g8a-joint-r2-"),
            driver=driver,
            projection=SettlementProjectionWriter(driver),
            session_api=session_api,
            lane_pins=LanePins.joint(),
        )
        os.chmod(world.r2_root, 0o700)
        return world
    except BaseException:
        if world is not None:
            world.close()
        for connection in reversed(opened):
            try:
                connection.close()
            except BaseException:  # noqa: BLE001 - cleanup is best effort
                pass
        raise


# ---------------------------------------------------------------------------
# stream helpers (S1/S2 write side, S3 read side)
# ---------------------------------------------------------------------------


def ensure_stream(connection: Any, run_id: str) -> dict[str, Any]:
    # ``run_stream_ensure`` (step 22) belongs to the older plain canonical-JSON
    # surface; only the narrow model-text append entry uses the SQL/Rust domain.
    request = json.dumps({"v": 1, "run_id": str(run_id)}, sort_keys=True,
                         separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    with connection.cursor() as cursor:
        cursor.execute("SELECT v29_cordis.run_stream_ensure(%s::bytea)", (request,))
        raw = cursor.fetchone()[0]
    connection.commit()
    if isinstance(raw, memoryview):
        raw = raw.tobytes()
    response = json.loads(bytes(raw).decode("utf-8"))
    if not isinstance(response, Mapping) or response.get("disposition") not in {"created", "replay"}:
        raise JointFixtureError(f"run_stream_ensure refused: {response}")
    if response.get("closed") is not False:
        raise JointFixtureError("fresh stream state is not open")
    return dict(response)


def stream_binding(world: JointWorld, run_id: str) -> dict[str, Any]:
    rows = _read_rows(
        world.observer_connection,
        "SELECT principal_id, session_id, binding_generation, closed, terminal_global_seq "
        "  FROM v29_cordis.run_stream_state WHERE run_id=%s::uuid",
        (str(run_id),),
    )
    if len(rows) != 1:
        raise JointFixtureError("run stream state is absent or ambiguous")
    row = rows[0]
    return {
        "principal_id": row[0],
        "session_id": str(row[1]),
        "binding_generation": int(row[2]),
        "closed": bool(row[3]),
        "terminal_global_seq": None if row[4] is None else int(row[4]),
    }


def read_principal(world: JointWorld, run_id: str) -> ReadPrincipal:
    binding = stream_binding(world, run_id)
    return ReadPrincipal(
        principal_id=binding["principal_id"],
        session_id=binding["session_id"],
        run_id=str(run_id),
        binding_generation=binding["binding_generation"],
    )


def open_reader(world: JointWorld, run_id: str) -> StreamReader:
    """A fresh, authorized reader (new page source, new payload store)."""
    cluster = world.cluster
    login = world.observer.login
    return StreamReader(
        SqlStreamPageSource(lambda: cluster.connect(login=login)),
        ImmutableByteStore(world.r2_root, run_id=str(run_id)),
    )


def read_pages(reader: StreamReader, principal: ReadPrincipal, *,
               cursor: str | None = None, limit: int = 8) -> tuple[list[StreamRead], StreamRead]:
    """Read forward by ``after_global_seq`` until the terminal tail."""
    pages: list[StreamRead] = []
    current = cursor
    while True:
        page = reader.read(principal, cursor=current, limit=limit)
        pages.append(page)
        current = page.cursor_token
        if page.paused or page.terminal:
            return pages, page
        # ``has_more`` counts readable entries; the seal marker may still sit
        # above the last entry, so keep reading until the terminal tail.
        if not page.has_more and page.after_global_seq >= page.high_watermark:
            return pages, page


def entry_facts(world: JointWorld, run_id: str) -> list[dict[str, Any]]:
    """Committed model-text entries in global order (R1 facts only)."""
    rows = _read_rows(
        world.observer_connection,
        "SELECT e.global_seq, e.producer_seq, e.payload_ref, e.payload_digest, e.byte_length,"
        "       e.stream_id, e.producer_id, ev.event_id::text, ev.event_kind, ev.effect_id::text"
        "  FROM v29_cordis.run_stream_entries e"
        "  JOIN v29_cordis.events ev ON ev.global_seq = e.global_seq"
        " WHERE e.run_id=%s::uuid ORDER BY e.global_seq",
        (str(run_id),),
    )
    return [
        {
            "global_seq": int(row[0]),
            "delta_index": int(row[1]),
            "payload_ref": str(row[2]),
            "payload_digest": str(row[3]),
            "byte_length": int(row[4]),
            "stream_id": str(row[5]),
            "producer_id": str(row[6]),
            "event_id": str(row[7]),
            "event_kind": str(row[8]),
            "effect_id": str(row[9]),
        }
        for row in rows
    ]


def run_view(world: JointWorld, run_id: str) -> dict[str, Any]:
    rows = _read_rows(
        world.observer_connection,
        "SELECT status, result, cancel_intent IS NOT NULL FROM v29_cordis.runs WHERE run_id=%s::uuid",
        (str(run_id),),
    )
    if len(rows) != 1:
        raise JointFixtureError("run row is absent")
    status, result, cancel = rows[0]
    return {"status": str(status), "result": result, "cancel_requested": bool(cancel)}


def effect_rows(world: JointWorld, run_id: str) -> list[dict[str, Any]]:
    rows = _read_rows(
        world.observer_connection,
        "SELECT effect_id::text, kind, status, input, outcome, attempt, fence, claim_owner,"
        "       outcome_digest, settled_at IS NOT NULL"
        "  FROM v29_cordis.effects WHERE run_id=%s::uuid "
        " AND kind IN ('model_call','tool_call') ORDER BY created_at, effect_id",
        (str(run_id),),
    )
    return [
        {
            "effect_id": str(row[0]),
            "kind": str(row[1]),
            "status": str(row[2]),
            "input": dict(row[3]) if isinstance(row[3], Mapping) else row[3],
            "outcome": dict(row[4]) if isinstance(row[4], Mapping) else row[4],
            "attempt": int(row[5]),
            "fence": int(row[6]),
            "claim_owner": None if row[7] is None else str(row[7]),
            "outcome_digest": None if row[8] is None else str(row[8]),
            "settled": bool(row[9]),
        }
        for row in rows
    ]


def settle_receipt_count(world: JointWorld, execution_id: str) -> int:
    rows = _read_rows(
        world.observer_connection,
        "SELECT count(*) FROM v29_exec.settle_receipts WHERE execution_id=%s",
        (execution_id,),
    )
    return int(rows[0][0]) if rows else 0


def execution_for_effect(world: JointWorld, effect_id: str, attempt: int) -> str:
    return ModelEffectExecutor.execution_identity(effect_id, attempt)


def count_rows(world: JointWorld, table: str) -> int:
    allowed = {
        "v29_cordis.events", "v29_cordis.run_stream_entries", "v29_cordis.run_stream_producers",
        "v29_cordis.runs", "v29_cordis.effects", "v29_cordis.requests", "v29_cordis.debts",
        "v29_cordis.native_settle_permits", "v29_cordis.native_effect_bindings",
        "v29_cordis.native_runtime_bindings",
    }
    if table not in allowed:
        raise ValueError("table")
    connection = (world.admin if table.startswith("v29_cordis.native_")
                  else world.observer_connection)
    rows = _read_rows(connection, f"SELECT count(*) FROM {table}")
    return int(rows[0][0]) if rows else 0


def native_bindings(world: JointWorld, run_id: str) -> list[dict[str, Any]]:
    """Runtime bindings of one run, joined to their frozen pin key.

    The N1 native tables are only readable by the scratch bootstrap, so this
    composition-side read uses the trusted admin connection (read-only).
    """
    rows = _read_rows(
        world.admin,
        "SELECT b.binding_id::text, p.key, b.state, b.cleanup_status, b.generation_id,"
        "       b.owner_epoch, b.artifact_digest"
        "  FROM v29_cordis.native_runtime_bindings b"
        "  LEFT JOIN v29_cordis.pins p ON p.pin_id = b.pin_id"
        " WHERE b.run_id=%s::uuid ORDER BY p.key, b.generation_id",
        (str(run_id),),
    )
    return [
        {
            "binding_id": str(row[0]),
            "slot": None if row[1] is None else str(row[1]),
            "state": str(row[2]),
            "cleanup_status": str(row[3]),
            "generation_id": int(row[4]),
            "owner_epoch": int(row[5]),
            "artifact_digest": str(row[6]),
        }
        for row in rows
    ]


def native_effect_bindings(world: JointWorld, run_id: str) -> list[dict[str, Any]]:
    """Effect bindings of one run with the receipt digest comparison inputs."""
    rows = _read_rows(
        world.admin,
        "SELECT b.effect_id::text, e.input->>'key', e.status, b.outcome_digest,"
        "       e.outcome_digest, b.settled_at IS NOT NULL, b.binding_id::text"
        "  FROM v29_cordis.native_effect_bindings b"
        "  JOIN v29_cordis.effects e ON e.effect_id = b.effect_id"
        " WHERE e.run_id=%s::uuid ORDER BY e.input->>'key'",
        (str(run_id),),
    )
    return [
        {
            "effect_id": str(row[0]),
            "slot": str(row[1]),
            "status": str(row[2]),
            "binding_outcome_digest": None if row[3] is None else str(row[3]),
            "effect_outcome_digest": None if row[4] is None else str(row[4]),
            "settled": bool(row[5]),
            "binding_id": str(row[6]),
        }
        for row in rows
    ]


def descriptor_state(world: JointWorld) -> dict[str, Any]:
    rows = _read_rows(
        world.admin,
        "SELECT artifact_digest, implemented_catalog_digest, effective_catalog_digest,"
        "       root_binding, jsonb_array_length(tools)"
        "  FROM v29_cordis.native_service_descriptors WHERE install_id=%s::uuid",
        (world.native_install_id,),
    )
    if len(rows) != 1:
        raise JointFixtureError("native descriptor row is absent")
    row = rows[0]
    return {
        "artifact_digest": str(row[0]),
        "implemented_catalog_digest": str(row[1]),
        "effective_catalog_digest": str(row[2]),
        "root_binding": str(row[3]),
        "tools": int(row[4]),
    }


def open_fd_count() -> int:
    """Process open-file count (macOS /dev/fd); a stable leak detector."""
    try:
        return len(os.listdir("/dev/fd"))
    except OSError:
        return -1


# ---------------------------------------------------------------------------
# scripted model transport (socket-free SSE, no delta rewriting)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class RequestRecord:
    """One outbound provider request as observed by the scripted transport."""

    marker: str
    tool_call_ids: tuple[str, ...]
    tool_messages: tuple[dict[str, Any], ...]
    user_text: str
    message_roles: tuple[str, ...]
    request_sha256: str

    @property
    def has_tool_results(self) -> bool:
        return bool(self.tool_messages)


@dataclass(frozen=True)
class _ToolCall:
    index: int
    call_id: str
    name: str
    arguments: str


def _tool_round(calls: Sequence[_ToolCall]) -> tuple[dict[str, Any], ...]:
    base = {"id": "chatcmpl-g8a-joint", "object": "chat.completion.chunk",
            "created": 0, "model": PROVIDER_MODEL}
    frames: list[dict[str, Any]] = []
    for call in calls:
        frames.append(dict(base, choices=[{"index": 0, "delta": {"tool_calls": [{
            "index": call.index,
            "id": call.call_id,
            "type": "function",
            "function": {"name": call.name, "arguments": call.arguments},
        }]}, "finish_reason": None}]))
    frames.append(dict(base, choices=[{"index": 0, "delta": {}, "finish_reason": "tool_calls"}]))
    frames.append(dict(base, choices=[], usage={"prompt_tokens": 11, "completion_tokens": 7,
                                               "total_tokens": 18}))
    return tuple(frames)


def _text_round(deltas: Sequence[str]) -> tuple[dict[str, Any], ...]:
    base = {"id": "chatcmpl-g8a-joint", "object": "chat.completion.chunk",
            "created": 0, "model": PROVIDER_MODEL}
    frames: list[dict[str, Any]] = []
    for delta in deltas:
        frames.append(dict(base, choices=[{"index": 0, "delta": {"content": delta},
                                           "finish_reason": None}]))
    frames.append(dict(base, choices=[{"index": 0, "delta": {}, "finish_reason": "stop"}]))
    frames.append(dict(base, choices=[], usage={"prompt_tokens": 21, "completion_tokens": 41,
                                               "total_tokens": 62}))
    return tuple(frames)


READ_ARGS = '{"path":"' + FIXTURE_PATH + '"}'
READ_CALL_1 = "g8a-call-read-1"
READ_CALL_2 = "g8a-call-read-2"
STRUCTURE_CALL_1 = "g8a-call-structure-1"


def script_for(marker: str) -> tuple[tuple[dict[str, Any], ...], ...]:
    """The fixed frame plan for one run marker: first tool round, then final."""
    if marker == MARKER_TWO_TOOLS:
        return (
            _tool_round((_ToolCall(0, READ_CALL_1, TOOL_NAME_READ, READ_ARGS),
                         _ToolCall(1, STRUCTURE_CALL_1, TOOL_NAME_STRUCTURE, READ_ARGS))),
            _text_round(DELTAS),
        )
    if marker == MARKER_CRASH:
        return (_tool_round((_ToolCall(0, READ_CALL_2, TOOL_NAME_READ, READ_ARGS),)),)
    raise JointFixtureError(f"unknown model marker {marker!r}")


class _StreamManager:
    def __init__(self, payload: bytes) -> None:
        self._payload = payload

    def __enter__(self) -> "_StreamResponse":
        return _StreamResponse(self._payload)

    def __exit__(self, *_exc: object) -> None:
        return None


class _StreamResponse:
    status_code = 200

    def __init__(self, payload: bytes) -> None:
        self._payload = payload

    def iter_bytes(self) -> Iterator[bytes]:
        # Split the SSE bytes so the adapter's incremental framing/UTF-8 path is
        # exercised on every round; the frame content is never rewritten.
        size = max(1, len(self._payload) // 4)
        for start in range(0, len(self._payload), size):
            yield self._payload[start:start + size]


def _marker_of(request: Mapping[str, Any]) -> str:
    messages = request.get("messages")
    if not isinstance(messages, list):
        raise JointFixtureError("request has no messages")
    for message in messages:
        if isinstance(message, Mapping) and message.get("role") == "user":
            text = message.get("content")
            if isinstance(text, str):
                for marker in MARKERS:
                    if marker in text:
                        return marker
    raise JointFixtureError("request carries no joint marker")


class ScriptedModelTransport:
    """Deterministic SSE transport: one scripted frame plan per run marker.

    The transport is the only injected variable of the V25 model lane (the same
    seam ``g8_deepseek_live --smoke --dry-run`` uses).  It performs no network IO
    and it never splits, merges or retouches a delta: each ``content`` frame
    becomes one ``on_content`` call and therefore one ``append_model_text``.
    """

    def __init__(self) -> None:
        self.requests: list[RequestRecord] = []
        self.post_stream_calls = 0
        self._rounds: dict[str, int] = {}

    def post_stream(self, *, body: bytes, deadline_monotonic: float) -> _StreamManager:
        self.post_stream_calls += 1
        raw = bytes(body)
        request = sql_canonical.decode(raw)
        if not isinstance(request, Mapping):
            raise JointFixtureError("request is not an object")
        marker = _marker_of(request)
        bundle = script_for(marker)
        index = self._rounds.get(marker, 0)
        self._rounds[marker] = index + 1
        if index >= len(bundle):
            raise JointFixtureError(f"model round {index} for {marker} was not scripted")
        self.requests.append(self._observe(marker, request,
                                           hashlib.sha256(raw).hexdigest()))
        frames = bundle[index]
        payload = b"".join(b"data: " + sql_canonical.encode(frame) + b"\n\n" for frame in frames)
        payload += b"data: [DONE]\n\n"
        return _StreamManager(payload)

    @staticmethod
    def _observe(marker: str, request: Mapping[str, Any], digest: str) -> RequestRecord:
        roles: list[str] = []
        tool_messages: list[dict[str, Any]] = []
        call_ids: list[str] = []
        user_text = ""
        for message in request["messages"]:
            if not isinstance(message, Mapping):
                continue
            role = message.get("role")
            roles.append(str(role))
            if role == "user" and not user_text:
                user_text = str(message.get("content", ""))
            if role == "tool":
                tool_messages.append(dict(message))
            if role == "assistant":
                calls = message.get("tool_calls")
                if isinstance(calls, list):
                    for call in calls:
                        if isinstance(call, Mapping) and isinstance(call.get("id"), str):
                            call_ids.append(str(call["id"]))
        return RequestRecord(
            marker=marker,
            tool_call_ids=tuple(call_ids),
            tool_messages=tuple(tool_messages),
            user_text=user_text,
            message_roles=tuple(roles),
            request_sha256=digest,
        )

    def requests_for(self, marker: str) -> tuple[RequestRecord, ...]:
        return tuple(record for record in self.requests if record.marker == marker)


# ---------------------------------------------------------------------------
# deterministic chunk latch (S6 hooks, default disabled)
# ---------------------------------------------------------------------------


class ChunkLatchProbe:
    """Event-based latch probe: no sleep, no polling, no delta rewriting.

    ``before_append`` for the armed index blocks until the test releases it,
    which is exactly "the upstream delta is already durable in R2 but its commit
    is still in flight".  ``after_commit`` records the committed ``global_seq``
    so the test can order the disconnect, the release and the reader re-entry by
    durable facts instead of wall-clock delays.
    """

    def __init__(self, gated: Sequence[int] = (2,)) -> None:
        self._condition = threading.Condition()
        self.commits: list[dict[str, Any]] = []
        self.before_waits: list[int] = []
        self.gated: set[int] = {int(index) for index in gated}
        self._gates: dict[int, threading.Event] = {}
        self._waiting: dict[int, threading.Event] = {}
        self._committed: dict[int, threading.Event] = {}

    @property
    def latch(self) -> ChunkLatch:
        return ChunkLatch(after_commit=self.after_commit, before_append=self.before_append)

    def arm(self, delta_index: int = 2) -> None:
        self.gated = {int(delta_index)}

    def release(self) -> None:
        """Release every gated delta (used by teardown to avoid a stuck drive)."""
        for index in self.gated:
            self._gates.setdefault(index, threading.Event()).set()
        for event in self._gates.values():
            event.set()

    def release_chunk(self, index: int) -> None:
        self._gates.setdefault(int(index), threading.Event()).set()

    def before_append(self, delta_index: int, text: str) -> None:
        if delta_index not in self.gated:
            return
        with self._condition:
            self.before_waits.append(delta_index)
            waiting = self._waiting.setdefault(delta_index, threading.Event())
            self._condition.notify_all()
        waiting.set()
        gate = self._gates.setdefault(delta_index, threading.Event())
        if not gate.wait(timeout=LATCH_TIMEOUT_SECONDS):
            raise JointFixtureError("chunk latch release timed out")

    def after_commit(self, delta_index: int, result: wire.AppendModelTextResult) -> None:
        with self._condition:
            self.commits.append({
                "delta_index": int(delta_index),
                "global_seq": int(result.global_seq),
                "event_id": str(result.event_id),
                "disposition": str(result.disposition),
            })
            self._committed.setdefault(delta_index, threading.Event()).set()
            self._condition.notify_all()

    # -- waits (test side) ----------------------------------------------

    def wait_until_waiting(self, delta_index: int, timeout: float = LATCH_TIMEOUT_SECONDS) -> bool:
        waiting = self._waiting.setdefault(delta_index, threading.Event())
        return waiting.wait(timeout=timeout)

    def wait_for_commit(self, delta_index: int, timeout: float = LATCH_TIMEOUT_SECONDS) -> bool:
        event = self._committed.setdefault(delta_index, threading.Event())
        return event.wait(timeout=timeout)

    def wait_for_commits(self, count: int, timeout: float = LATCH_TIMEOUT_SECONDS) -> bool:
        with self._condition:
            return self._condition.wait_for(lambda: len(self.commits) >= count, timeout=timeout)

    def commit_for(self, delta_index: int) -> dict[str, Any] | None:
        for commit in self.commits:
            if int(commit["delta_index"]) == delta_index:
                return commit
        return None


# ---------------------------------------------------------------------------
# model lane (real B3-M custody + S6 sink)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class _GatewayStep:
    effect_id: str
    token: Mapping[str, Any]
    kind: str
    input: Mapping[str, Any]
    context: Mapping[str, Any] = field(default_factory=dict)


@dataclass
class ModelEffectEvidence:
    effect_id: str
    attempt: int
    fence: int
    claim_owner: str
    input_digest: str
    request_sha256: str | None = None
    emissions: tuple[dict[str, Any], ...] = ()
    idle_before_send: bool = False
    boundary_before_send: bool = False
    obligation_state: str | None = None
    disposition: str | None = None


class JointModelLane:
    """The ``v25_model`` lane: real B3-M custody, injected transport, S6 sink."""

    def __init__(self, *, world: JointWorld, transport: Any,
                 latch: ChunkLatch | None = None) -> None:
        self.world = world
        self.transport = transport
        self.latch = latch
        self.binding_reader = CordisEffectBindingReader(world.driver)
        self.owner = native_exec.NativeOwnerModelExecute(
            native_exec.PermitAuthorityTransport(world.owner_connection))
        self.effects: list[ModelEffectEvidence] = []
        self.started: list[ProviderOwner] = []
        self.sink: ModelTextSink | None = None
        self._current: dict[str, Any] = {}

    # -- gateway surface -------------------------------------------------

    def capabilities(self) -> ProviderCapabilities:
        return ProviderCapabilities(model=True)

    def start(self, owner_key: str, fence: Mapping[str, Any],
              catalog: Mapping[str, Any]) -> ProviderOwner:
        owner = ProviderOwner(owner_key, dict(fence), dict(catalog))
        self.started.append(owner)
        return owner

    def send(self, owner: ProviderOwner, dispatch: GatewayDispatch) -> ExecutionResult:
        if dispatch.kind != "model_call":
            return ExecutionResult("responded_error", error={"code": "provider_unavailable"},
                                   settlement="withheld", driver_decision="stop_rejected")
        context = dispatch.context if isinstance(dispatch.context, Mapping) else {}
        token = {name: context.get(name) for name in ("attempt", "fence", "owner")}
        step = _GatewayStep(
            effect_id=dispatch.effect_id, token=dict(token), kind=dispatch.kind,
            input=dict(dispatch.input) if isinstance(dispatch.input, Mapping) else {},
            context=dict(context),
        )
        binding = self.binding_reader.read(step)
        producer = ModelTextProducer(
            run_id=dispatch.run_id, effect_id=dispatch.effect_id,
            claim=wire.ClaimToken(binding.attempt, binding.fence, binding.claim_owner),
        )
        store = ImmutableByteStore(self.world.r2_root, run_id=dispatch.run_id)
        sink = ModelTextSink(
            store=store, writer=ModelTextWriter(self.world.text_connection),
            producer=producer, latch=self.latch,
        )
        self.sink = sink
        record = ModelEffectEvidence(
            effect_id=dispatch.effect_id, attempt=binding.attempt, fence=binding.fence,
            claim_owner=binding.claim_owner, input_digest=binding.input_digest,
        )
        self.effects.append(record)
        self._current = {"effect_id": dispatch.effect_id, "attempt": binding.attempt,
                         "record": record}
        last_index = {"value": 0}

        def on_content(index: int, text: str) -> None:
            if type(index) is not int or index != last_index["value"] + 1:
                raise JointFixtureError("upstream delta index is not contiguous")
            last_index["value"] = index
            emission = sink.emit(index, text)
            if not emission.accepted:
                raise JointFixtureError(f"delta {index} was refused: {emission.reason}")

        executor = ModelEffectExecutor(
            transport=self.transport,
            owner=self.owner,
            binding_reader=self.binding_reader,
            evidence_dir=self.world.evidence_dir,
            policy_id=POLICY_ID,
            owner_id=self.world.owner_id,
            owner_fence=self.world.owner_fence,
            tools_enabled=True,
            on_content=on_content,
            preflight=self._preflight,
            action_deadline_ms=ACTION_DEADLINE_MS,
            owner_max_action_deadline_ms=OWNER_MAX_ACTION_DEADLINE_MS,
        )
        requests_before = int(getattr(self.transport, "post_stream_calls", 0) or 0)
        result = ModelOwnerGateway(executor).send(owner, dispatch)
        record.emissions = tuple(emission.as_mapping() for emission in sink.state().emissions)
        record.disposition = result.disposition
        calls = int(getattr(self.transport, "post_stream_calls", 0) or 0)
        records = getattr(self.transport, "requests", None)
        if calls > requests_before and isinstance(records, list) and records:
            record.request_sha256 = getattr(records[-1], "request_sha256", None)
        self._current = {}
        return result

    # -- preflight -------------------------------------------------------

    def _preflight(self) -> None:
        """Read-only proof taken inside the owner callback, before the request."""
        effect_id = self._current.get("effect_id")
        attempt = self._current.get("attempt")
        record = self._current.get("record")
        if not isinstance(effect_id, str) or type(attempt) is not int or record is None:
            raise JointFixtureError("preflight_effect_not_bound")
        for connection in (self.world.worker_connection, self.world.observer_connection,
                           self.world.session_connection):
            if getattr(connection, "closed", 0) not in (0, False):
                raise JointFixtureError("preflight_connection_closed")
            if connection.get_transaction_status() != 0:
                raise JointFixtureError("preflight_connection_not_idle")
        execution_id = ModelEffectExecutor.execution_identity(effect_id, attempt)
        obligations = _read_rows(self.world.observer_connection, OBLIGATION_SQL, (effect_id,))
        if len(obligations) != 1:
            raise JointFixtureError("preflight_obligation_absent")
        external_id, state, _attribution = obligations[0]
        if str(external_id) != execution_id:
            raise JointFixtureError("preflight_obligation_identity")
        if str(state) not in OBLIGATION_BOUNDARY_STATES:
            raise JointFixtureError("preflight_obligation_state")
        boundaries = _read_rows(self.world.observer_connection, BOUNDARY_SQL,
                                (execution_id, int(attempt)))
        if len(boundaries) != 1 or str(boundaries[0][1]) != self.world.owner_fence:
            raise JointFixtureError("preflight_boundary")
        record.idle_before_send = True
        record.boundary_before_send = True
        record.obligation_state = str(state)

    # -- remaining lifecycle ---------------------------------------------

    def interrupt(self, owner: ProviderOwner, request_key: str) -> Mapping[str, Any]:
        return {"accepted": False, "reason": "model_lane_has_no_interrupt"}

    def cleanup(self, owner: ProviderOwner) -> Mapping[str, Any]:
        return {"state": "complete", "residual_debt": None}

    def subscribe(self, owner: ProviderOwner) -> tuple[Any, ...]:
        return ()

    def status(self, owner: ProviderOwner, dispatch_identity: str) -> str:
        return "unknown"

    def reconcile(self, owner: ProviderOwner, dispatch_identity: str,
                  late_evidence: Mapping[str, Any]) -> ExecutionResult:
        return ExecutionResult("send_uncertain", cleanup="unknown",
                               residual_debt={"reason": "model_lane_no_reconcile"},
                               settlement="withheld", driver_decision="stop_recovery")

    def close(self, owner: ProviderOwner) -> None:
        return None

    # -- evidence --------------------------------------------------------

    def evidence(self) -> dict[str, Any]:
        return {
            "effect_count": len(self.effects),
            "effects": [
                {
                    "effect_ref": digest_ref(effect.effect_id),
                    "attempt": effect.attempt,
                    "fence": effect.fence,
                    "request_sha256": effect.request_sha256,
                    "emissions": [
                        {
                            "delta_index": emission["delta_index"],
                            "disposition": emission["disposition"],
                            "global_seq": emission["global_seq"],
                            "payload_ref": emission["payload_ref"],
                            "byte_length": emission["byte_length"],
                        }
                        for emission in effect.emissions
                    ],
                    "idle_before_send": effect.idle_before_send,
                    "boundary_before_send": effect.boundary_before_send,
                    "obligation_state": effect.obligation_state,
                    "disposition": effect.disposition,
                }
                for effect in self.effects
            ],
        }


# ---------------------------------------------------------------------------
# native gateway (real N3) with observation hooks
# ---------------------------------------------------------------------------


@dataclass
class JointNativeGateway(NativeToolGateway):
    """``NativeToolGateway`` plus read-only observation for the A3 evidence."""

    on_started: Callable[["JointNativeGateway"], None] | None = None
    on_closed: Callable[["JointNativeGateway"], None] | None = None
    snapshot_bindings: Callable[[str], list[dict[str, Any]]] | None = None
    started_snapshots: list[dict[str, Any]] = field(default_factory=list)
    closed_children: list[dict[str, Any]] = field(default_factory=list)

    def start(self, owner_key: str, fence: Mapping[str, Any],
              catalog: Mapping[str, Any]) -> ProviderOwner:
        owner = super().start(owner_key, fence, catalog)
        if self.snapshot_bindings is not None:
            rows = self.snapshot_bindings(str(owner_key))
            self.started_snapshots.append({
                "run_ref": digest_ref(str(owner_key)),
                "total": len(rows),
                "ready": [row["binding_id"] for row in rows if row["state"] == "ready"],
                "states": [row["state"] for row in rows],
            })
        if self.on_started is not None:
            self.on_started(self)
        return owner

    def close(self, owner: ProviderOwner) -> None:
        retained = [(slot, generation) for slot, generation
                    in self._generations.get(str(owner.owner_key), {}).items()]
        super().close(owner)
        for slot, generation in retained:
            executor = generation.executor
            stats = executor.stats if executor is not None else native_executor.ExecutorStats()
            self.closed_children.append({
                "slot": slot,
                "state": generation.state,
                "cleanup_status": generation.cleanup_status,
                "spawned": int(stats.spawn_count),
                "calls": int(stats.call_count),
                "kills": int(stats.kill_count),
                "reaps": int(stats.reap_count),
                "cleanup_confirmations": int(stats.cleanup_confirmations),
                "cleanup_unknowns": int(stats.cleanup_unknowns),
                "restarts": int(stats.restarts),
                "reaped": int(stats.reap_count) > 0,
            })
        if self.on_closed is not None:
            self.on_closed(self)


def build_native_gateway(world: JointWorld, *, transport: Any,
                         latch: ChunkLatch | None = None,
                         hooks: native_executor.ExecutorHooks | None = None,
                         on_started: Callable[[JointNativeGateway], None] | None = None,
                         on_closed: Callable[[JointNativeGateway], None] | None = None,
                         ) -> tuple[JointNativeGateway, JointModelLane]:
    """Build the N3 tool gateway with the V25 model lane as its fallback."""
    model = JointModelLane(world=world, transport=transport, latch=latch)
    gateway = JointNativeGateway(
        descriptor=world.descriptor,
        artifact_path=str(NATIVE_ARTIFACT_PATH),
        root_path=str(NATIVE_ROOT_PATH),
        connection=world.native_connection,
        plan_resolver=world.plan_resolver(),
        observer=world.observer_connection,
        fallback=model,
        policy=NativeQualificationPolicyV1(enabled=True, max_generations=1,
                                           allow_restart=False),
        hooks=hooks or native_executor.ExecutorHooks(),
        on_started=on_started,
        on_closed=on_closed,
        snapshot_bindings=lambda run_id: native_bindings(world, run_id),
    )
    return gateway, model


def drive(world: JointWorld, gateway: Any, run_id: str) -> dict[str, Any]:
    """One bounded worker drive with the pinned joint lane resolver."""
    from v29.runtime.worker import RuntimeWorker

    worker = RuntimeWorker(
        world.driver, gateway, max_steps=WORKER_MAX_STEPS,
        effect_lanes=world.lane_resolver(), settlement_projection=world.projection,
    )
    return worker.drive(str(run_id), run_barrier=False)


# ---------------------------------------------------------------------------
# run_joint_live: the controlled parent entry
# ---------------------------------------------------------------------------


BINDING_SQL = (
    "SELECT current_run_id::text, binding_generation, current_run_request_key "
    "FROM v29_cordis.session_bindings WHERE principal = %s AND session_id = %s::uuid"
)
RUN_VIEW_SQL = (
    "SELECT status, driving_generation, remaining_steps, result, cancel_intent IS NOT NULL "
    "FROM v29_cordis.runs WHERE run_id = %s::uuid"
)
EFFECT_COUNTS_SQL = (
    "SELECT kind, status, count(*) FROM v29_cordis.effects "
    "WHERE run_id = %s::uuid AND kind IN ('model_call','tool_call') GROUP BY kind, status"
)


class JointAgentSurface:
    """The A1 read/start surface :class:`LocalControl` expects, over one world.

    ``LocalControl`` owns the closed DTOs, replay classification and the wake
    hint.  This adapter only supplies the two authoritative reads and the start
    call, so the joint control HTTP server is the *real* A1 adapter rather than a
    second implementation.
    """

    def __init__(self, world: JointWorld) -> None:
        self.world = world
        self.start_calls = 0

    def read_binding(self, principal: str, session_id: str) -> dict[str, Any] | None:
        rows = _read_rows(self.world.observer_connection, BINDING_SQL,
                          (principal, str(session_id)))
        if not rows:
            return None
        return {
            "current_run_id": str(rows[0][0]),
            "binding_generation": int(rows[0][1]),
            "current_run_request_key": None if rows[0][2] is None else str(rows[0][2]),
        }

    def start(self, *, principal: str, client_session_key: str, request_key: str,
              text: str) -> dict[str, Any]:
        self.start_calls += 1
        return self.world.start(text, client_key=client_session_key,
                                request_key=request_key)

    def read_run_view(self, run_id: str) -> dict[str, Any] | None:
        rows = _read_rows(self.world.observer_connection, RUN_VIEW_SQL, (str(run_id),))
        if not rows:
            return None
        status, generation, remaining, result, cancel_intent = rows[0]
        counts = {
            "total": 0, "model": 0, "tool": 0, "settled": 0, "ready": 0,
            "claimed": 0, "succeeded": 0, "failed": 0, "unknown": 0, "cancelled": 0,
        }
        for kind, effect_status, count in _read_rows(
                self.world.observer_connection, EFFECT_COUNTS_SQL, (str(run_id),)):
            count = int(count)
            counts["total"] += count
            if kind in ("model_call", "tool_call"):
                counts["model" if kind == "model_call" else "tool"] += count
            if effect_status in counts:
                counts[str(effect_status)] += count
            if effect_status not in ("ready", "claimed"):
                counts["settled"] += count
        reason = result.get("reason") if isinstance(result, Mapping) else None
        return {
            "run_id": str(run_id),
            "status": str(status),
            "terminal": str(status) in {"terminal_success", "terminal_failure",
                                        "terminal_cancelled", "terminal_blocked"},
            "blocked_unknown": str(status) == "blocked_unknown",
            "generation": int(generation),
            "remaining_steps": int(remaining),
            "cancel_requested": bool(cancel_intent),
            "result": None if not isinstance(reason, str) else {"reason": reason},
            "effects": counts,
            "steps_settled": int(counts["settled"]),
        }


class JointLive:
    """One provisioned, started, not-yet-driven joint run plus its read surfaces.

    ``control_url`` is the real A1 ``ControlServer`` and ``stream_url`` the real
    A1-read ``LocalStreamHTTP``, both loopback with a kernel-assigned port and one
    opaque token mapped to the run's principal.  ``drive`` may run on a
    background thread while the caller orchestrates the browser: every method is
    thread-safe and event based.
    """

    def __init__(self, *, world: JointWorld, cluster: Any, gateway: JointNativeGateway,
                 model: JointModelLane, transport: Any, probe: ChunkLatchProbe,
                 principal: ReadPrincipal, session_id: str, run_id: str,
                 generation: int, thread_id: str, token: str,
                 control_server: ControlServer, stream_server: LocalStreamHTTP,
                 control: Any | None, mode: str, prompt: str) -> None:
        self.world = world
        self.cluster = cluster
        self.gateway = gateway
        self.model = model
        self.transport = transport
        self.probe = probe
        self.principal = principal
        self.session_id = session_id
        self.run_id = run_id
        self.generation = generation
        self.thread_id = thread_id
        self.token = token
        self.control_url = control_server.base_url or ""
        self.stream_url = stream_server.base_url
        self._control_server = control_server
        self._stream_server = stream_server
        self._control = control
        self.mode = mode
        self.prompt = prompt
        self._evidence: dict[str, Any] = {}
        self.cleanup: dict[str, Any] = {}
        self.outcome: dict[str, Any] = {}
        self._last_status: dict[str, Any] = {}
        self._lock = threading.Lock()
        self._drive_started = threading.Event()
        self._drive_done = threading.Event()
        self._driven = False
        self._closed = False
        self._servers_stopped = False
        self._cluster_destroyed = False
        self._fds_before = open_fd_count()

    # -- control hooks ---------------------------------------------------

    def _call(self, name: str, *args: Any) -> None:
        hook = getattr(self._control, name, None) if self._control is not None else None
        if callable(hook):
            hook(*args)

    # -- stream access ---------------------------------------------------

    def read(self, *, cursor: str | None = None,
             limit: int = 8) -> tuple[list[StreamRead], StreamRead]:
        return read_pages(open_reader(self.world, self.run_id), self.principal,
                          cursor=cursor, limit=limit)

    def entries(self) -> list[dict[str, Any]]:
        return entry_facts(self.world, self.run_id)

    def effects(self) -> list[dict[str, Any]]:
        return effect_rows(self.world, self.run_id)

    def bindings(self) -> list[dict[str, Any]]:
        return native_bindings(self.world, self.run_id)

    def counters(self) -> dict[str, int]:
        return {
            "starts": len(self.world.starts),
            "transport": int(getattr(self.transport, "post_stream_calls", 0) or 0),
            "driver_steps": self.world.driver.step_calls,
            "driver_settles": self.world.driver.settle_calls,
            "native_sends": self.gateway.stats.send_count,
            "native_spawns": self.gateway.stats.spawn_count,
        }

    def wait_chunk(self, index: int, timeout: float = LATCH_TIMEOUT_SECONDS) -> bool:
        """Wait until the S6 sink committed ``index`` (durable receipt)."""
        hook = getattr(self._control, "wait_chunk", None) if self._control is not None else None
        if callable(hook):
            return bool(hook(int(index), float(timeout)))
        return self.probe.wait_for_commit(int(index), timeout=float(timeout))

    def release_chunk(self, index: int) -> bool:
        """Release the S6 latch gate for one delta; returns True once released."""
        hook = getattr(self._control, "release_chunk", None) if self._control is not None else None
        if callable(hook):
            hook(int(index))
            return True
        self.probe.release_chunk(int(index))
        return True

    def cursor_after(self, index: int) -> str:
        """The ``v29-stream-cursor/v1`` token positioned right after ``index``."""
        reader = open_reader(self.world, self.run_id)
        pages, _last = read_pages(reader, self.principal, cursor=None, limit=1)
        for page in pages:
            for chunk in page.chunks:
                if chunk.delta_index == int(index):
                    return page.cursor_token
        raise JointFixtureError(f"delta {index} is not committed yet")

    # -- drive -----------------------------------------------------------

    def drive(self) -> dict[str, Any]:
        """Drive the one run to completion and return redacted evidence."""
        with self._lock:
            if self._driven:
                return dict(self._evidence)
            self._driven = True
            self._drive_started.set()
        try:
            self._call("on_ready", self)
            self.outcome = drive(self.world, self.gateway, self.run_id)
            self._call("on_driven", self)
            self._evidence = self._collect()
            self._call("on_finished", self, self._evidence)
            extra = getattr(self._control, "evidence", None) if self._control is not None else None
            if callable(extra):
                value = extra()
                if isinstance(value, Mapping):
                    self._evidence.setdefault("control", {}).update(dict(value))
            return dict(self._evidence)
        finally:
            self._drive_done.set()

    # -- evidence --------------------------------------------------------

    def _collect(self) -> dict[str, Any]:
        world = self.world
        run_id = self.run_id
        rows = effect_rows(world, run_id)
        tool_rows = [row for row in rows if row["kind"] == "tool_call"]
        model_rows = [row for row in rows if row["kind"] == "model_call"]
        bindings = native_bindings(world, run_id)
        effect_bindings = native_effect_bindings(world, run_id)
        entries = entry_facts(world, run_id)
        view = run_view(world, run_id)
        pages, last = read_pages(open_reader(world, run_id), self.principal,
                                 cursor=None, limit=8)
        chunks = [chunk for page in pages for chunk in page.chunks]
        model_receipts = sum(settle_receipt_count(
            world, execution_for_effect(world, row["effect_id"], row["attempt"]))
            for row in model_rows)
        projections: list[str] = []
        for row in model_rows:
            if row["status"] != "succeeded" or not isinstance(row["outcome"], Mapping):
                projections.append("not_run")
                continue
            replay = world.projection.project_effect(
                run_id, row["effect_id"], dict(row["outcome"]["claim"]))
            projections.append(str(replay.disposition))
        releases = {"confirmed": 0, "unknown": 0}
        for binding in bindings:
            if binding["state"] == "released" and binding["cleanup_status"] == "confirmed":
                releases["confirmed"] += 1
            elif binding["cleanup_status"] in {"pending", "unknown"}:
                releases["unknown"] += 1
        composite = "".join(chunk.text for chunk in chunks)
        return {
            "schema": "v29-g8-a3-joint-live/v1",
            "profile": PROFILE,
            "mode": self.mode,
            "applied_versions": list(world.applied),
            "transport": type(self.transport).__name__,
            "run_ref": digest_ref(run_id),
            "run_status": str(view["status"]),
            "terminal": bool(self.outcome.get("terminal")),
            "blocked_unknown": bool(self.outcome.get("blocked_unknown")),
            "steps": int(self.outcome.get("steps", 0)),
            "thread_id": self.thread_id,
            "generation": self.generation,
            "effects": {
                "model": len(model_rows),
                "tool": len(tool_rows),
                "succeeded": sum(1 for row in rows if row["status"] == "succeeded"),
                "unknown": sum(1 for row in rows if row["status"] == "unknown"),
                "claimed": sum(1 for row in rows if row["status"] == "claimed"),
                "ready": sum(1 for row in rows if row["status"] == "ready"),
                "tool_slots": sorted({str(row["input"].get("key")) for row in tool_rows}),
            },
            "model": {
                "effects": len(model_rows),
                "receipts": model_receipts,
                "projections": projections,
                "idle_before_send": sum(1 for item in self.model.effects if item.idle_before_send),
                "boundary_before_send": sum(1 for item in self.model.effects
                                            if item.boundary_before_send),
                "request_digests": (list(getattr(self.transport, "request_digests", []) or [])
                                    or [item.request_sha256 for item in self.model.effects]),
            },
            "transport": {
                "class": type(self.transport).__name__,
                "post_stream_calls": int(getattr(self.transport, "post_stream_calls", 0) or 0),
                "provider_model": getattr(self.transport, "last_provider_model", None),
                "refusals": list(getattr(self.transport, "refusals", []) or []),
            },
            "native": {
                "descriptor": {
                    "artifact_digest": world.descriptor.artifact.digest,
                    "implemented_catalog_digest": world.descriptor.implemented_catalog_digest,
                },
                "bindings": bindings,
                "ready_after_start": len(self.gateway.started_snapshots[0]["ready"])
                if self.gateway.started_snapshots else 0,
                "effect_bindings": effect_bindings,
                "permits": count_rows(world, "v29_cordis.native_settle_permits"),
                "releases": releases,
                "children": list(self.gateway.closed_children),
                "gateway": dict(self.gateway.summary()),
                "fds_before": self._fds_before,
                "fds_after": open_fd_count(),
            },
            "stream": {
                "entries": len(entries),
                "delta_indices": [entry["delta_index"] for entry in entries],
                "global_seq": [entry["global_seq"] for entry in entries],
                "payload_digests": [entry["payload_digest"] for entry in entries],
                "byte_lengths": [entry["byte_length"] for entry in entries],
                "composite_sha256": (hashlib.sha256(composite.encode("utf-8")).hexdigest()
                                     if chunks else None),
                "terminal": bool(last.terminal),
                "terminal_global_seq": last.terminal_global_seq,
                "high_watermark": last.high_watermark,
                "paused": bool(last.paused),
            },
            "stream_state": stream_binding(world, run_id),
            "cursor": {
                "first_committed_global_seq": entries[0]["global_seq"] if entries else None,
                "terminal_global_seq": last.terminal_global_seq,
                "pages": len(pages),
            },
            "descriptor_state": descriptor_state(world),
            "judgement": self._judgement(),
            "control": {
                "start_calls": int(getattr(self._control_server.control,
                                           "start_calls", 0)),
                "snapshot_calls": int(getattr(self._control_server.control,
                                              "snapshot_calls", 0)),
                "wakes": list(getattr(self._control_server.control,
                                      "pending_wakes", ())),
            },
        }

    def _judgement(self) -> dict[str, Any]:
        """A3 §D.4 classification of this run (pass/not_qualified/fail).

        It never rewrites the evidence: a short tool list or a single delta is
        ``not_qualified`` (a non-PASS), while a missing terminal, an invalid
        projection or a resend is ``fail``.
        """
        if self.mode == "crash":
            return {"status": "not_run", "reason": "crash_vector",
                    "checks": {"crash_vector": True}}
        world = self.world
        rows = effect_rows(world, self.run_id)
        tool_slots = {str(row["input"].get("key")) for row in rows
                      if row["kind"] == "tool_call"}
        entries = entry_facts(world, self.run_id)
        delta_indices = sorted({entry["delta_index"] for entry in entries})
        view = run_view(world, self.run_id)
        projections = []
        for row in rows:
            if row["kind"] != "model_call" or row["status"] != "succeeded" \
                    or not isinstance(row["outcome"], Mapping):
                continue
            replay = world.projection.project_effect(
                self.run_id, row["effect_id"], dict(row["outcome"]["claim"]))
            projections.append(str(replay.disposition))
        model_effects = sum(1 for row in rows if row["kind"] == "model_call")
        tool_effects = sum(1 for row in rows if row["kind"] == "tool_call")
        provider_sends = int(getattr(self.transport, "post_stream_calls", 0) or 0)
        native_sends = int(self.gateway.stats.send_count)
        checks = {
            "terminal_success": str(view["status"]) == "terminal_success",
            "two_tool_slots": tool_slots == set(NATIVE_SLOTS),
            "two_distinct_deltas": len(delta_indices) >= 2,
            "model_projections": bool(projections)
            and all(item in {"committed", "replay"} for item in projections),
            # A resend would produce more sends than claimed effects; both
            # counters are live (the transport wrapper and the N3 gateway).
            "no_resend": provider_sends <= model_effects and native_sends <= tool_effects,
            "no_driver_settle": int(self.world.driver.settle_calls) == 0,
            "provider_sends": provider_sends,
            "model_effects": model_effects,
            "native_sends": native_sends,
            "tool_effects": tool_effects,
        }
        if not (checks["terminal_success"] and checks["model_projections"]
                and checks["no_resend"] and checks["no_driver_settle"]):
            return {"status": "fail", "reason": "invariant", "checks": checks}
        if not (checks["two_tool_slots"] and checks["two_distinct_deltas"]):
            return {"status": "not_qualified",
                    "reason": "tools_or_deltas_insufficient", "checks": checks}
        return {"status": "pass", "reason": None, "checks": checks}

    # -- read-only observations -----------------------------------------

    def evidence(self) -> dict[str, Any]:
        """The redacted evidence collected by ``drive`` (empty before it runs)."""
        return dict(self._evidence)

    def status(self) -> dict[str, Any]:
        """Read-only counters for the control socket; never drives or starts."""
        if self._closed:
            return {"run_ref": digest_ref(self.run_id), "closed": True,
                    "cleanup": dict(self.cleanup)}
        view = run_view(self.world, self.run_id)
        rows = effect_rows(self.world, self.run_id)
        entries = entry_facts(self.world, self.run_id)
        tool_rows = [row for row in rows if row["kind"] == "tool_call"]
        return {
            "run_ref": digest_ref(self.run_id),
            "session_ref": digest_ref(self.session_id),
            "generation": self.generation,
            "thread_id": self.thread_id,
            "run_status": str(view["status"]),
            "terminal": str(view["status"]) in {"terminal_success", "terminal_failure",
                                                "terminal_cancelled", "terminal_blocked"},
            "blocked_unknown": str(view["status"]) == "blocked_unknown",
            "cancel_requested": bool(view["cancel_requested"]),
            "counters": self.counters(),
            "effects": {
                "model": sum(1 for row in rows if row["kind"] == "model_call"),
                "tool": len(tool_rows),
                "succeeded": sum(1 for row in rows if row["status"] == "succeeded"),
                "unknown": sum(1 for row in rows if row["status"] == "unknown"),
                "claimed": sum(1 for row in rows if row["status"] == "claimed"),
                "ready": sum(1 for row in rows if row["status"] == "ready"),
            },
            "stream": {
                "entries": len(entries),
                "delta_indices": [entry["delta_index"] for entry in entries],
                "global_seq": [entry["global_seq"] for entry in entries],
                "committed_text_sha256": hashlib.sha256(
                    b"".join(bytes.fromhex(entry["payload_digest"]) for entry in entries)
                ).hexdigest() if entries else None,
            },
            "chunks": {"gated": sorted(self.probe.gated),
                       "released": sorted(index for index in self.probe.gated
                                          if self.probe._gates.get(index) is not None
                                          and self.probe._gates[index].is_set())},  # noqa: SLF001
            "driven": bool(self._drive_started.is_set()),
            "control_start_calls": int(getattr(self._control_server.control,
                                               "start_calls", 0)),
            "control_snapshot_calls": int(getattr(self._control_server.control,
                                                  "snapshot_calls", 0)),
            "control_wakes": list(getattr(self._control_server.control,
                                          "pending_wakes", ())),
        }

    # -- teardown --------------------------------------------------------

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        # A drive blocked on a latch must be allowed to finish before the world
        # disappears; teardown never leaves a live child or an open gate.
        self.probe.release()
        if self._drive_started.is_set():
            self._drive_done.wait(timeout=JOIN_TIMEOUT_SECONDS)
        self._stop_servers()
        try:
            self.world.close()
        finally:
            try:
                self._cluster_destroyed = self.cluster.destroy() is True
            except Exception:  # noqa: BLE001 - cleanup is reported, never hidden
                self._cluster_destroyed = False
            proof = self.cluster.cleanup_proof
            self.cleanup = {
                "scratch_destroyed": bool(self._cluster_destroyed),
                "proof_ok": bool(migrations._cleanup_proof_ok(proof)),
            }
        self._evidence.setdefault("cleanup", {}).update(self.cleanup)

    def _stop_servers(self) -> None:
        if self._servers_stopped:
            return
        self._servers_stopped = True
        for server in (self._stream_server, self._control_server):
            try:
                server.stop()
            except Exception:  # noqa: BLE001 - stop is best effort
                pass


def prompt_for_mode(mode: str) -> str:
    return PROMPT_CRASH if mode == "crash" else PROMPT_TWO_TOOLS


def _control_attr(control: Any, name: str, default: Any = None) -> Any:
    return getattr(control, name, default) if control is not None else default


def _call_control(control: Any, name: str, *args: Any) -> None:
    hook = _control_attr(control, name)
    if callable(hook):
        hook(*args)


def open_joint_live(*, transport: Any, evidence_dir: str | None = None,
                    control: Any | None = None) -> JointLive:
    """Provision the joint world, install N1, start one run, serve A1 endpoints.

    Nothing is driven yet: the caller gets the two loopback URLs, the run
    identity and the cursor helpers, then calls :meth:`JointLive.drive` (usually
    on a background thread) and :meth:`JointLive.release_chunk` while the browser
    reconnects.
    """
    mode = str(_control_attr(control, "mode", "happy") or "happy")
    if mode not in {"happy", "crash"}:
        raise JointFixtureError(f"unknown joint mode {mode!r}")
    prompt = str(_control_attr(control, "prompt", prompt_for_mode(mode)))
    latch_control = _control_attr(control, "latch", None)
    crash_hook = _control_attr(control, "crash_after_child_frame", None)
    cluster = migrations.ScratchCluster.create(str(uuid.uuid4()), "g8-joint-live")
    world: JointWorld | None = None
    control_server: ControlServer | None = None
    stream_server: LocalStreamHTTP | None = None
    try:
        world = provision_joint(cluster, evidence_dir_override=evidence_dir)
        started = world.start(prompt, client_key="g8-joint-live-client",
                              request_key="g8-joint-live-start")
        run_id = str(started["run_id"])
        world.ensure_stream(run_id)
        principal = read_principal(world, run_id)
        probe = ChunkLatchProbe()
        gateway, model = build_native_gateway(
            world, transport=transport,
            latch=(latch_control if latch_control is not None else probe.latch),
            hooks=native_executor.ExecutorHooks(after_child_frame_received=crash_hook),
        )
        token = "g8-joint-" + uuid.uuid4().hex
        control_plane = LocalControl(JointAgentSurface(world),
                                     authorized_principals=(world.runtime.login,))
        control_server = ControlServer(control_plane, {token: world.runtime.login}, port=0)
        control_url = control_server.start()
        reader = StreamReader(
            SqlStreamPageSource(lambda: world.cluster.connect(login=world.observer.login)),
            ImmutableByteStore(world.r2_root, run_id=run_id),
        )
        stream_server = LocalStreamHTTP(
            reader=reader,
            authenticator=MappingAuthenticator({token: principal}),
            subscriptions=StreamSubscriptions(),
        )
        stream_server.start()
        session_id = str(started["session_id"])
        snapshot = started.get("snapshot")
        if not isinstance(snapshot, Mapping):
            raise JointFixtureError("start returned no run snapshot")
        generation = int(snapshot["driving_generation"])
        thread_id = f"v29r.{session_id}.{run_id}.{generation}"
        live = JointLive(
            world=world, cluster=cluster, gateway=gateway, model=model,
            transport=transport, probe=probe, principal=principal,
            session_id=session_id, run_id=run_id, generation=generation,
            thread_id=thread_id, token=token,
            control_server=control_server, stream_server=stream_server,
            control=control, mode=mode, prompt=prompt,
        )
        return live
    except BaseException:
        for server in (stream_server, control_server):
            if server is not None:
                try:
                    server.stop()
                except Exception:  # noqa: BLE001 - cleanup is best effort
                    pass
        if world is not None:
            world.close()
        cluster.destroy()
        raise


def run_joint_live(*, transport: Any, evidence: dict,
                   control: Any | None = None,
                   evidence_dir: str | None = None) -> dict:
    """Headless wrapper: open one joint live run, drive it, close, report.

    ``transport`` is the A4 ``DeepSeekTransport`` (scripted offline or the real
    credential-bound one).  ``evidence`` is updated in place and returned; it
    carries only statuses, counts and digests.  ``control`` may inject the S6
    latch, the real crash hook, the mode and the prompt.
    """
    evidence.setdefault("schema", "v29-g8-a3-joint-live/v1")
    evidence.setdefault("not_run", [])
    live = open_joint_live(transport=transport, evidence_dir=evidence_dir,
                           control=control)
    try:
        evidence.update(live.drive())
        extra = _control_attr(control, "evidence")
        if callable(extra):
            value = extra()
            if isinstance(value, Mapping):
                evidence.setdefault("control", {}).update(dict(value))
        return evidence
    finally:
        live.close()
        evidence["cleanup"] = dict(live.cleanup)


# ---------------------------------------------------------------------------
# small helpers used by the test
# ---------------------------------------------------------------------------


def digest_ref(effect_id: str) -> str:
    return hashlib.sha256(effect_id.encode("utf-8")).hexdigest()[:16]


def canonical_digest(value: Any) -> str:
    return sql_canonical.digest(value)


def text_sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


__all__ = [
    "PROFILE", "REQUIRED_VERSIONS", "CLAIM_OWNER", "RUN_BUDGET", "WORKER_MAX_STEPS",
    "POLICY_ID", "OWNER_MAX_ACTION_DEADLINE_MS", "ACTION_DEADLINE_MS", "CLEANUP_MARGIN_MS",
    "NATIVE_MANIFEST_PATH", "NATIVE_ARTIFACT_PATH", "NATIVE_ROOT_PATH", "NATIVE_ROOT_BINDING",
    "NATIVE_TOOLS", "NATIVE_SLOTS", "READ_FILE_SLOT", "GET_CODE_STRUCTURE_SLOT",
    "FIXTURE_PATH", "FIXTURE_SYMBOLS", "FIXTURE_COMMENT_MARKER", "DELTAS", "FINAL_TEXT",
    "PROMPT_TWO_TOOLS", "PROMPT_CRASH", "REAL_PROMPT", "MARKER_TWO_TOOLS", "MARKER_CRASH",
    "MARKERS",
    "TOOL_NAME_READ", "TOOL_NAME_STRUCTURE",
    "LATCH_TIMEOUT_SECONDS", "JOIN_TIMEOUT_SECONDS",
    "JointFixtureError", "JointWorld", "CountingDriver",
    "ensure_scratch_postgresql", "bootstrap_profile", "install_policy", "open_model_owner",
    "install_native_service", "load_native_descriptor", "provision_joint",
    "ensure_stream", "stream_binding", "read_principal", "open_reader", "read_pages",
    "entry_facts", "run_view", "effect_rows", "settle_receipt_count", "execution_for_effect",
    "count_rows", "native_bindings", "native_effect_bindings", "descriptor_state",
    "open_fd_count", "native_call", "RequestRecord", "ScriptedModelTransport",
    "ChunkLatchProbe", "ModelEffectEvidence", "JointModelLane", "JointNativeGateway",
    "build_native_gateway", "drive", "JointAgentSurface", "JointLive", "open_joint_live",
    "run_joint_live", "prompt_for_mode", "digest_ref", "canonical_digest", "text_sha256",
    "derive_session_id",
]
