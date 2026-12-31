"""V29 G8-A A1-start composition: local prefabricated agent provisioning.

This module is the trusted composition root for the offline G8-A local agent.
It provisions the frozen ``g4v2`` profile, creates the dedicated login subjects
through the repository's single loader helper, installs and activates the
root/model/tool/runner fibers exclusively through the production Cordis command
port (``v29_cordis.advance``), then starts runs through the public six-verb
Session API and drives the model/tool loop with the production
``CordisSqlDriver``.

Hard boundaries:

* It never imports a test module and never writes a ``v29_cordis``/``v29_exec``
  authority table; every mutation is a production SQL function call.
* It never opens a provider socket.  A1 is offline: the only model/tool provider
  is the socket-free :class:`v29.runtime.gateway.FakeProviderGateway`.
* It never enables the terminal barrier (``run_barrier=False``) and never
  injects an effect-lane resolver (A1 stays on the legacy offline lane).

Offline fixture strings stay free of control characters: the frozen G4
settlement body must be byte-identical in the Python and SQL canonical JSON
encoders, and those two agree on every escape except the short control-character
escapes (``\\n``, ``\\t``, ...).  A3 replaces the fake tool results with G10
native receipts, so the constraint applies to A1 fixtures only.
"""
from __future__ import annotations

import inspect
import uuid
from dataclasses import dataclass, field
from typing import Any, Mapping

from v29.contracts.envelope import canonical_json_bytes, parse_canonical_json
from v29.cordis.sql_command_port import SqlCommandPort, command_effect_id
from v29.cordis.sql_port_boundary import principal_id_for_login
from v29.runtime.cordis_sql_driver import CordisSqlDriver
from v29.runtime.gateway import FakeProviderGateway
from v29.runtime.session import SessionAPI, TERMINAL_STATUSES
from v29.runtime.sql_session_port import SqlSessionPort
from v29.runtime.worker import RuntimeWorker
import v29.migrations as migrations

#: The only A1 offline profile.  ``g4`` lacks ``advance_v2`` (migration 12) and
#: would silently fall back to the frozen v1 writer, so it is refused outright.
PROFILE = "g4v2"
REQUIRED_VERSIONS = migrations.G4V2_REQUIRED_VERSIONS

LOGIN_GROUPS = ("v29_loader_admin", "v29_runtime", "v29_operator", "v29_readonly")

MODEL_SLOT = "slot:model:main"
TOOL_READ_FILE_SLOT = "slot:tools:repo_read_file"
TOOL_CODE_STRUCTURE_SLOT = "slot:tools:repo_get_code_structure"
TOOL_SLOTS = (TOOL_READ_FILE_SLOT, TOOL_CODE_STRUCTURE_SLOT)
MODEL_CONTRACT_VERSION = "g4-model-v1"
TOOLS_CONTRACT_VERSION = "g4-tools-v1"
RUNNER_REQUIRES = (MODEL_SLOT, TOOL_SLOTS[0], TOOL_SLOTS[1])

#: Frozen §D.1 budget/catalog.  No other shape is ever sent by A1.
RUN_BUDGET: Mapping[str, int] = {"steps": 8}
WORKER_MAX_STEPS = 16
CLAIM_OWNER = "g8-local-worker"
MAX_ACTIVATION_STEPS = 64

FIXTURE_PATH = "Sources/Fixture.swift"
# The frozen G4 settlement body must be byte-identical in Python and SQL
# canonical JSON.  The two encoders disagree only on the short escapes for
# control characters (\n, \t, ...), so offline fixture text stays single-line.
FIXTURE_TEXT = (
    "// Synthetic read-only fixture for the offline G8-A agent. "
    "struct FixtureState { let identifier: String } "
    "func fixtureValue(_ state: FixtureState) -> String { state.identifier }"
)
FIXTURE_SYMBOLS = (
    {"name": "FixtureState", "kind": "struct"},
    {"name": "fixtureValue", "kind": "function"},
)
REQUEST_KEY_LIMIT = 512
CLIENT_SESSION_KEY_LIMIT = 512

# Domain codes that the frozen writer can refuse at settlement time.  A refusal
# means "this attempt was not settled"; it is never rewritten as success.
_SETTLEMENT_REFUSAL_CODES = (
    "invalid_outcome",
    "stale_claim",
    "already_terminal",
    "provider_unavailable",
    "install_not_ready",
    "dependency_unresolved",
)

_CONTROL_SEQ_SQL = "SELECT f.control_seq FROM v29_cordis.fibers f WHERE f.fiber_id = %s::uuid"

_ACTIVE_OWNER_SQL = """
SELECT f.fiber_id::text, f.current_episode_id::text, f.scope_id::text, f.want_on, e.state
FROM v29_cordis.fibers f
JOIN v29_cordis.episodes e ON e.episode_id = f.current_episode_id
WHERE f.fiber_id = %s::uuid
"""

_SUCCESSOR_SQL = """
SELECT effect_id::text, kind, ordinal, input, status
FROM v29_cordis.effects
WHERE parent_effect_id = %s::uuid AND ordinal = 0
ORDER BY effect_id
"""

_RUN_VIEW_SQL = """
SELECT status, driving_generation, remaining_steps, result, cancel_intent IS NOT NULL
FROM v29_cordis.runs WHERE run_id = %s::uuid
"""

_EFFECT_COUNTS_SQL = """
SELECT kind, status, count(*)
FROM v29_cordis.effects
WHERE run_id = %s::uuid AND kind IN ('model_call','tool_call')
GROUP BY kind, status
"""

_BINDING_SQL = """
SELECT current_run_id::text, binding_generation, current_run_request_key
FROM v29_cordis.session_bindings
WHERE principal = %s AND session_id = %s::uuid
"""

_LOGIN_SHAPE_SQL = """
SELECT r.rolcanlogin, r.rolinherit, r.rolsuper, r.rolcreatedb, r.rolcreaterole,
       r.rolreplication, r.rolbypassrls,
       (SELECT count(*) FROM pg_auth_members m WHERE m.member = r.oid)
FROM pg_roles r WHERE r.rolname = %s
"""

_SESSION_SHAPE_SQL = """
SELECT session_user::text,
       pg_has_role(session_user, %s, 'USAGE'),
       has_schema_privilege(session_user, 'v29_cordis', 'USAGE')
"""


class ProvisioningError(RuntimeError):
    """A local provisioning step did not produce the frozen shape."""


class LocalAgentError(RuntimeError):
    """A local run stopped without a trustworthy settlement."""

    def __init__(self, code: str, *, run_id: str | None = None) -> None:
        if not isinstance(code, str) or not code:
            raise ValueError("code")
        self.code = code
        self.run_id = run_id
        detail = f"local_agent:{code}"
        if run_id:
            detail = f"{detail}:{run_id}"
        super().__init__(detail)


@dataclass(frozen=True)
class LoginHandle:
    """One dedicated login subject created for the local agent."""

    login: str
    group: str
    principal: uuid.UUID


@dataclass
class ProvisionedAgent:
    """Connections and identities owned by one provisioned local agent."""

    cluster: Any
    admin: Any
    loader: LoginHandle
    runtime: LoginHandle
    operator: LoginHandle
    observer: LoginHandle
    loader_connection: Any
    session_connection: Any
    worker_connection: Any
    observer_connection: Any
    operator_connection: Any
    root_owner: Mapping[str, str]
    runner_fiber_id: str
    applied: tuple[int, ...]
    _closed: bool = field(default=False, repr=False)

    def connections(self) -> tuple[Any, ...]:
        return (
            self.admin,
            self.loader_connection,
            self.session_connection,
            self.worker_connection,
            self.observer_connection,
            self.operator_connection,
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


def _read_rows(connection: Any, sql: str, params: tuple[Any, ...] = ()) -> list[tuple[Any, ...]]:
    """Run one read-only projection and always end its transaction."""
    try:
        with connection.cursor() as cursor:
            cursor.execute(sql, params)
            rows = [] if cursor.description is None else cursor.fetchall()
    finally:
        connection.rollback()
    return [tuple(row) for row in rows]


def bootstrap_profile(connection: Any, *, profile: str = PROFILE) -> tuple[int, ...]:
    """Apply the frozen offline migration chain and prove the exact version set."""
    if profile != PROFILE:
        raise ValueError("A1 only supports the g4v2 profile")
    registry = migrations._load_step_registry(profile=profile)
    applied = tuple(migrations._apply_registered_steps(connection, registry))
    if applied and applied != REQUIRED_VERSIONS[len(REQUIRED_VERSIONS) - len(applied):]:
        raise ProvisioningError("unexpected applied migration chain")
    return applied


def create_login(admin: Any, cluster: Any, group: str) -> LoginHandle:
    """Create one dedicated login subject and prove its frozen shape.

    Roles are not authority tables: the login is created with the repository's
    static identifier helpers and receives exactly one inherited group.
    """
    if group not in LOGIN_GROUPS:
        raise ValueError("unknown login group")
    login = "v29c_" + uuid.uuid4().hex[:20]
    with admin.cursor() as cursor:
        cursor.execute(
            migrations._STATIC_SQL(
                "CREATE ROLE {} LOGIN INHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE "
                "NOREPLICATION NOBYPASSRLS"
            ).format(migrations._STATIC_IDENT(login))
        )
        cursor.execute(
            migrations._STATIC_SQL("GRANT {} TO {}").format(
                migrations._STATIC_IDENT(group), migrations._STATIC_IDENT(login)
            )
        )
    admin.commit()
    rows = _read_rows(admin, _LOGIN_SHAPE_SQL, (login,))
    if len(rows) != 1:
        raise ProvisioningError("created login is not visible")
    flags = rows[0][:7]
    if flags != (True, True, False, False, False, False, False) or int(rows[0][7]) != 1:
        raise ProvisioningError("created login attributes are not the frozen shape")
    connection = cluster.connect(login=login)
    try:
        session_rows = _read_rows(connection, _SESSION_SHAPE_SQL, (group,))
        if (len(session_rows) != 1 or session_rows[0][0] != login
                or session_rows[0][1] is not True or session_rows[0][2] is not True):
            raise ProvisioningError("login session shape is not the frozen shape")
    except BaseException:
        connection.close()
        raise
    return LoginHandle(login=login, group=group, principal=principal_id_for_login(login))


def _connect(cluster: Any, login: str) -> Any:
    return cluster.connect(login=login)


def _execute_command(port: SqlCommandPort, kind: str, payload: Mapping[str, Any],
                     request_key: str) -> dict[str, Any]:
    """Send exactly one production command and require a committed disposition."""
    request = canonical_json_bytes({
        "v": 1,
        "kind": kind,
        "request_key": request_key,
        "payload": dict(payload),
    })
    raw = port.execute(request)
    if not isinstance(raw, (bytes, bytearray)):
        raise ProvisioningError("command port returned non-canonical bytes")
    response = parse_canonical_json(bytes(raw))
    if not isinstance(response, dict):
        raise ProvisioningError("command response is not an object")
    expected = command_effect_id(port.principal_id, kind, request_key)
    if response.get("effect_id") != str(expected):
        raise ProvisioningError("command response effect identity drifted")
    if response.get("disposition") != "committed":
        raise ProvisioningError("command was not committed")
    if not isinstance(response.get("emitted"), list):
        raise ProvisioningError("command response emitted list is malformed")
    return response


def _install_payload(*, scope: Mapping[str, Any], owner: Mapping[str, str] | None,
                     identity: str, manifest: Mapping[str, Any],
                     contracts: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "install_id": str(uuid.uuid4()),
        "fiber_id": str(uuid.uuid4()),
        "scope": dict(scope),
        "owner": dict(owner) if owner is not None else None,
        "identity": identity,
        "version": "1",
        "manifest": dict(manifest),
        "artifact_digest": "a" * 64,
        "artifact_kind": "process_invoke",
        "contracts": dict(contracts),
        "policy_ref": None,
        "overlay": {},
    }


def _provided_entries(entries: tuple[tuple[str, str, str], ...]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    provides: list[dict[str, Any]] = []
    contracts: dict[str, Any] = {}
    for key, capability, contract_version in entries:
        provides.append({
            "key": key,
            "descriptor": {"capability": capability},
            "contract_version": contract_version,
        })
        contracts[capability] = {
            "contract_version": contract_version,
            "handler_digest": "a" * 64,
            "replay": {"repeat": True, "concurrent": False},
        }
    return provides, contracts


def install_root(port: SqlCommandPort) -> Mapping[str, str]:
    """Install the root fiber with the frozen root-scope shape."""
    payload = _install_payload(
        scope={"mode": "root", "id": str(uuid.uuid4()), "realm_overrides": {}},
        owner=None,
        identity=f"g8-local-root-{uuid.uuid4().hex[:12]}",
        manifest={"requires": [], "provides": [], "priority": 0, "check": {}},
        contracts={},
    )
    request_key = f"g8/local/install/root/{payload['install_id']}"
    _execute_command(port, "command_install", payload, request_key)
    return {"install_id": payload["install_id"], "fiber_id": payload["fiber_id"],
            "scope_id": payload["scope"]["id"]}


def install_owned(port: SqlCommandPort, owner: Mapping[str, str], *,
                  provides: tuple[tuple[str, str, str], ...] = (),
                  requires: tuple[str, ...] = (),
                  label: str = "owned") -> Mapping[str, str]:
    """Install one owned fiber, optionally advertising/requiring slots."""
    provided, contracts = _provided_entries(provides)
    payload = _install_payload(
        scope={"mode": "existing", "id": owner["scope_id"]},
        owner={"fiber_id": owner["fiber_id"], "episode_id": owner["episode_id"]},
        identity=f"g8-local-{label}-{uuid.uuid4().hex[:12]}",
        manifest={"requires": list(requires), "provides": provided, "priority": 0, "check": {}},
        contracts=contracts,
    )
    request_key = f"g8/local/install/{label}/{payload['install_id']}"
    _execute_command(port, "command_install", payload, request_key)
    return {"install_id": payload["install_id"], "fiber_id": payload["fiber_id"]}


def active_owner(admin: Any, fiber_id: str) -> dict[str, str]:
    """Read the authoritative active owner episode of one fiber."""
    rows = _read_rows(admin, _ACTIVE_OWNER_SQL, (str(fiber_id),))
    if len(rows) != 1:
        raise ProvisioningError("fiber has no active owner episode")
    fiber, episode, scope, want_on, state = rows[0]
    if want_on is not True or state != "active":
        raise ProvisioningError("fiber owner episode is not active")
    return {"fiber_id": str(fiber), "episode_id": str(episode), "scope_id": str(scope)}


def activate_fiber(port: SqlCommandPort, admin: Any, fiber_id: str, *, label: str,
                   max_steps: int = MAX_ACTIVATION_STEPS) -> dict[str, str]:
    """Activate one fiber through the production reconcile command chain.

    The chain is exactly the frozen one: ``on`` at the authoritative control
    generation, then every reserved ``advance`` continuation until the fiber's
    activation stops emitting successors.
    """
    rows = _read_rows(admin, _CONTROL_SEQ_SQL, (str(fiber_id),))
    if len(rows) != 1:
        raise ProvisioningError("fiber has no control generation")
    control = int(rows[0][0])
    request_key = f"g8/local/activate/{label}/{fiber_id}/{control}"
    response = _execute_command(port, "command_reconcile", {
        "fiber_id": str(fiber_id), "action": "on", "expected_control_seq": control,
    }, request_key)
    parent_effect = str(command_effect_id(port.principal_id, "command_reconcile", request_key))
    if response["effect_id"] != parent_effect:
        raise ProvisioningError("activation response identity drifted")
    steps = 1
    while True:
        successors = _read_rows(admin, _SUCCESSOR_SQL, (parent_effect,))
        if not successors:
            break
        if len(successors) != 1:
            raise ProvisioningError("activation continuation is ambiguous")
        if steps >= max_steps:
            raise ProvisioningError("activation chain exceeded its bound")
        child_effect, kind, ordinal, payload, status = successors[0]
        if kind != "command_reconcile" or int(ordinal) != 0 or status != "ready":
            raise ProvisioningError("activation continuation is not a ready reconcile")
        if not isinstance(payload, dict) or set(payload) != {
                "fiber_id", "action", "expected_control_seq"}:
            raise ProvisioningError("activation continuation payload is malformed")
        if payload["action"] != "advance" or payload["fiber_id"] != str(fiber_id):
            raise ProvisioningError("activation continuation action drifted")
        child_key = f"cordis/reconcile/{parent_effect}/0"
        expected = str(command_effect_id(port.principal_id, kind, child_key))
        if str(child_effect) != expected:
            raise ProvisioningError("activation continuation identity drifted")
        response = _execute_command(port, kind, payload, child_key)
        if response["effect_id"] != expected:
            raise ProvisioningError("activation continuation response identity drifted")
        parent_effect = expected
        steps += 1
    return active_owner(admin, fiber_id)


def provision(cluster: Any, *, profile: str = PROFILE) -> ProvisionedAgent:
    """Provision the offline A1 agent exactly in the frozen §D.1 order."""
    if profile != PROFILE:
        raise ValueError("A1 only supports the g4v2 profile")
    admin = cluster.connect()
    opened: list[Any] = [admin]
    try:
        applied = bootstrap_profile(admin, profile=profile)
        handles: dict[str, LoginHandle] = {}
        connections: dict[str, Any] = {}
        for group in LOGIN_GROUPS:
            handle = create_login(admin, cluster, group)
            handles[group] = handle
            connections[group] = _connect(cluster, handle.login)
            opened.append(connections[group])
        loader = handles["v29_loader_admin"]
        runtime = handles["v29_runtime"]
        operator = handles["v29_operator"]
        observer = handles["v29_readonly"]
        loader_connection = connections["v29_loader_admin"]
        session_connection = connections["v29_runtime"]
        operator_connection = connections["v29_operator"]
        observer_connection = connections["v29_readonly"]
        # The worker owns a second dedicated session of the same runtime login so
        # the session port and the Cordis writer never interleave transactions.
        worker_connection = _connect(cluster, runtime.login)
        opened.append(worker_connection)

        port = SqlCommandPort(loader_connection)

        root = install_root(port)
        root_owner = activate_fiber(port, admin, root["fiber_id"], label="root")

        model = install_owned(
            port, root_owner,
            provides=((MODEL_SLOT, "model_call", MODEL_CONTRACT_VERSION),),
            label="model",
        )
        activate_fiber(port, admin, model["fiber_id"], label="model")

        for slot in TOOL_SLOTS:
            tool = install_owned(
                port, root_owner,
                provides=((slot, "tool_call", TOOLS_CONTRACT_VERSION),),
                label="tool",
            )
            activate_fiber(port, admin, tool["fiber_id"], label="tool")

        runner = install_owned(port, root_owner, requires=RUNNER_REQUIRES, label="runner")
        runner_owner = activate_fiber(port, admin, runner["fiber_id"], label="runner")
    except BaseException:
        for connection in reversed(opened):
            try:
                connection.close()
            except BaseException:  # noqa: BLE001 - cleanup is best effort
                pass
        raise
    return ProvisionedAgent(
        cluster=cluster,
        admin=admin,
        loader=loader,
        runtime=runtime,
        operator=operator,
        observer=observer,
        loader_connection=loader_connection,
        session_connection=session_connection,
        worker_connection=worker_connection,
        observer_connection=observer_connection,
        operator_connection=operator_connection,
        root_owner=dict(root_owner),
        runner_fiber_id=runner_owner["fiber_id"],
        applied=applied,
    )


class FakeModelScript:
    """Deterministic two-round offline model.

    Round one asks for both pinned tool slots with distinct call ids and slot
    keys; round two is final.  The script is socket-free and keeps no prompt
    content beyond the synthetic fixed text.
    """

    def __init__(self) -> None:
        self._rounds: dict[str, int] = {}
        self.calls = 0

    def __call__(self, dispatch: Any, context: Mapping[str, Any]) -> dict[str, Any]:
        run_id = str(dispatch.run_id)
        round_no = self._rounds.get(run_id, 0)
        self._rounds[run_id] = round_no + 1
        self.calls += 1
        suffix = run_id[:8]
        if round_no == 0:
            return {
                "text": "offline fake model: requesting both repository tools",
                "tool_calls": [
                    {"call_id": f"g8-call-read-{suffix}", "key": TOOL_READ_FILE_SLOT,
                     "args": {"path": FIXTURE_PATH}},
                    {"call_id": f"g8-call-structure-{suffix}", "key": TOOL_CODE_STRUCTURE_SLOT,
                     "args": {"path": FIXTURE_PATH}},
                ],
                "interaction": None,
                "final": False,
                "usage": None,
            }
        return {
            "text": "offline fake model: final answer after both tool results",
            "tool_calls": [],
            "interaction": None,
            "final": True,
            "usage": None,
        }


def fake_tool_handlers() -> dict[str, Any]:
    """Fixed, socket-free tool results for the two pinned slots."""

    def read_file(dispatch: Any, context: Mapping[str, Any]) -> dict[str, Any]:
        return {"status": "ok",
                "output": {"path": FIXTURE_PATH, "text": FIXTURE_TEXT},
                "usage": None}

    def code_structure(dispatch: Any, context: Mapping[str, Any]) -> dict[str, Any]:
        return {"status": "ok",
                "output": {"path": FIXTURE_PATH, "symbols": list(FIXTURE_SYMBOLS)},
                "usage": None}

    return {TOOL_READ_FILE_SLOT: read_file, TOOL_CODE_STRUCTURE_SLOT: code_structure}


def build_fake_gateway(model_handler: Any = None) -> FakeProviderGateway:
    """Build the socket-free A1 provider gateway."""
    return FakeProviderGateway(
        model_handler=model_handler if model_handler is not None else FakeModelScript(),
        tool_handlers=fake_tool_handlers(),
    )


def _worker_signature() -> set[str]:
    return set(inspect.signature(RuntimeWorker.__init__).parameters)


def build_worker(driver: Any, gateway: Any) -> RuntimeWorker:
    """Build the A1 worker on the legacy offline lane.

    ``worker.py`` is owned by the integration lead.  A1 explicitly requests
    ``effect_lanes=None``/``settlement_projection=None`` when that seam exists
    and otherwise constructs the unchanged legacy worker.
    """
    parameters = _worker_signature()
    kwargs: dict[str, Any] = {"max_steps": WORKER_MAX_STEPS}
    if "settlement_projection" in parameters:
        kwargs["settlement_projection"] = None
    if "effect_lanes" in parameters:
        kwargs["effect_lanes"] = None
    worker = RuntimeWorker(driver, gateway, **kwargs)
    if getattr(worker, "harness_opt_in", False) is not False:
        raise ProvisioningError("A1 must not opt into the R2 harness lane")
    return worker


class LocalAgent:
    """The provisioned offline agent: start, drive, and read-only projections."""

    def __init__(self, provisioned: ProvisionedAgent, *, gateway: Any = None) -> None:
        self.provisioned = provisioned
        self.session_api = SessionAPI(
            SqlSessionPort(provisioned.session_connection),
            incarnation_id="g8-local-" + uuid.uuid4().hex,
        )
        self.driver = CordisSqlDriver(
            provisioned.worker_connection,
            observer=provisioned.observer_connection,
            claim_owner=CLAIM_OWNER,
        )
        self.gateway = gateway if gateway is not None else build_fake_gateway()
        self.worker = build_worker(self.driver, self.gateway)
        self.start_calls = 0
        self.drive_calls = 0

    # -- start ------------------------------------------------------------

    def start(self, *, principal: str, client_session_key: str, request_key: str,
              text: str) -> dict[str, Any]:
        """Start exactly one run with the frozen budget/catalog."""
        self.start_calls += 1
        return self.session_api.start(
            principal=principal,
            client_session_key=client_session_key,
            request_key=request_key,
            input={"text": text},
            budget=dict(RUN_BUDGET),
            catalog={"owner_fiber_id": self.provisioned.runner_fiber_id},
        )

    # -- drive ------------------------------------------------------------

    def drive(self, run_id: str, *, run_barrier: bool = False) -> dict[str, Any]:
        """Drive the legacy offline model/tool loop without a terminal barrier."""
        if run_barrier is not False:
            raise ValueError("A1 runs without the terminal barrier")
        self.drive_calls += 1
        try:
            return self.worker.drive(str(run_id), run_barrier=False)
        except Exception as exc:  # noqa: BLE001 - refusal stays explicit
            raise LocalAgentError(_classify_drive_failure(exc), run_id=str(run_id)) from exc

    # -- read-only projections (never drive/claim/start) -------------------

    def read_binding(self, principal: str, session_id: str) -> dict[str, Any] | None:
        rows = _read_rows(self.provisioned.observer_connection, _BINDING_SQL,
                          (principal, str(session_id)))
        if not rows:
            return None
        return {
            "current_run_id": str(rows[0][0]),
            "binding_generation": int(rows[0][1]),
            "current_run_request_key": None if rows[0][2] is None else str(rows[0][2]),
        }

    def read_run_view(self, run_id: str) -> dict[str, Any] | None:
        rows = _read_rows(self.provisioned.observer_connection, _RUN_VIEW_SQL, (str(run_id),))
        if not rows:
            return None
        status, generation, remaining, result, cancel_intent = rows[0]
        counts = {
            "total": 0, "model": 0, "tool": 0, "settled": 0, "ready": 0,
            "claimed": 0, "succeeded": 0, "failed": 0, "unknown": 0, "cancelled": 0,
        }
        for kind, effect_status, count in _read_rows(
                self.provisioned.observer_connection, _EFFECT_COUNTS_SQL, (str(run_id),)):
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
            "terminal": str(status) in TERMINAL_STATUSES,
            "blocked_unknown": str(status) == "blocked_unknown",
            "generation": int(generation),
            "remaining_steps": int(remaining),
            "cancel_requested": bool(cancel_intent),
            "result": None if not isinstance(reason, str) else {"reason": reason},
            "effects": counts,
            "steps_settled": int(counts["settled"]),
        }

    def close(self) -> None:
        self.provisioned.close()


def _classify_drive_failure(exc: BaseException) -> str:
    text = str(exc)
    for code in _SETTLEMENT_REFUSAL_CODES:
        if code in text:
            return code
    return "settlement_refused"


__all__ = [
    "PROFILE", "REQUIRED_VERSIONS", "LOGIN_GROUPS", "MODEL_SLOT",
    "TOOL_READ_FILE_SLOT", "TOOL_CODE_STRUCTURE_SLOT", "TOOL_SLOTS",
    "MODEL_CONTRACT_VERSION", "TOOLS_CONTRACT_VERSION", "RUNNER_REQUIRES",
    "RUN_BUDGET", "WORKER_MAX_STEPS", "CLAIM_OWNER", "FIXTURE_PATH", "FIXTURE_TEXT",
    "ProvisioningError", "LocalAgentError", "LoginHandle", "ProvisionedAgent",
    "bootstrap_profile", "create_login", "install_root", "install_owned",
    "active_owner", "activate_fiber", "provision", "FakeModelScript",
    "fake_tool_handlers", "build_fake_gateway", "build_worker", "LocalAgent",
]
