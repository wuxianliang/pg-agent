"""Synchronous M1 control plane over the frozen v24 public API."""
from __future__ import annotations
import argparse, json, uuid
from collections import deque
import tempfile
from pathlib import Path
import dataclasses
import hashlib
from dataclasses import dataclass, field
from typing import Callable
from v24.host.db import HostContractError, HostDB, HostDBError, is_error
from v24.host.journal import HostJournal
from v24.host.plugins import PluginDispatcher
from v24.host.worker import HostWorker
from v24.host.canonical import compact_json
from v24.host.canonical import pg_jsonb_text, descriptor_digest
from v24.host.registry import AdapterNotFound
from psycopg2 import connect
from psycopg2.extensions import parse_dsn
from psycopg2.extras import Json
from . import catalog
from .env import open_env, init_env, acquire_lock, release_lock
from .fake import ScriptedUiAdapter

DEFAULT_BUDGET = catalog.LEGACY_UI_LIMITS.run_budget()
_TERMINAL = frozenset(("completed", "failed", "cancelled", "blocked_unknown"))

_LEGACY_CONTROL_STATEMENTS = frozenset({
    "SELECT v24.scope_control('create_root',NULL,'{}',%s,%s)",
    "SELECT v24.scope_control('close',%s,NULL,NULL,%s)",
    "SELECT v24.install(%s,%s,%s,%s,%s)",
    "SELECT v24.fiber_control(%s,'on',%s,%s)",
    "SELECT v24.fiber_control(%s,'off',%s,%s)",
    "SELECT v24.dispose(%s,%s)",
    "SELECT v24.start(%s,%s,%s,%s,%s)",
    "SELECT v24.poll(%s,%s)",
    "SELECT v24.wait_check(%s,%s,%s,%s)",
    "SELECT v24.cancel(%s,%s,%s)",
    "SELECT v24.steer(%s,%s,%s,%s)",
    "SELECT v24.respond(%s,%s,%s,%s,%s)",
})

@dataclass(frozen=True)
class DriveReport:
    rounds:int; status:str; idle:bool; stalled:bool; cancelled:bool; waiting_interaction:bool; last_revision:int; final_text:str|None

@dataclass
class Discovery:
    run_id: str = ""
    cursor_at: str|None = None
    cursor_id: str|None = None
    active: dict[str,dict] = field(default_factory=dict)
    finalized: set[str] = field(default_factory=set)
    records: list[dict] = field(default_factory=list)
    refresh_queue: deque[str] = field(default_factory=deque)
    has_more: bool = False

class AgentRuntime:
    """One serialized owner of HostDB, journal, worker and registry state."""
    def __init__(self, env, *, mode="fake", adapter=None, workspace_root=None, max_rounds_per_turn=64, limits=None):
        if workspace_root is not None and Path(workspace_root).resolve() != env.workspace_root.resolve():
            raise RuntimeError("workspace_mismatch")
        self.env=env; self.mode=mode; self.adapter=adapter; self.max_rounds_per_turn=max_rounds_per_turn
        self.limits = limits or catalog.LEGACY_UI_LIMITS
        # Own raw connections through partial construction, including a
        # second-connect or journal-open failure. HostDB still owns them on
        # success and applies its unchanged session/transaction policy.
        connections = []
        self.journal = None
        try:
            for source in (env.admin_dsn, env.service_dsn):
                connections.append(connect(source) if isinstance(source, str) else source)
            self.db=HostDB(*connections)
            self.journal=HostJournal.open(env.journal_path)
            self.dispatcher=PluginDispatcher(self.db,catalog.build_registry(()))
            self.worker=HostWorker(self.db,self.journal,adapter=adapter,tool_handler=self.dispatcher.tool_handler,resource_handler=self.dispatcher.resource_handler,default_lease_ms=self.limits.worker_lease_ms)
        except BaseException:
            try:
                if self.journal is not None:
                    self.journal.close()
            finally:
                for conn in connections:
                    conn.close()
            raise
        self.caches={}; self.scopes={}; self.plugins={}; self.discoveries={}; self._active_run=None; self.seq=0

    @staticmethod
    def _legacy_typed_rpc(statement, params):
        """Map the frozen legacy spellings onto typed HostDB methods."""
        if statement == "SELECT v24.scope_control('create_root',NULL,'{}',%s,%s)":
            return "scope_control", ("create_root", None, {}, params[0], params[1])
        if statement == "SELECT v24.scope_control('close',%s,NULL,NULL,%s)":
            return "scope_control", ("close", params[0], None, None, params[1])
        if statement == "SELECT v24.install(%s,%s,%s,%s,%s)":
            return "install", params
        if statement == "SELECT v24.fiber_control(%s,'on',%s,%s)":
            return "fiber_control", (params[0], "on", params[1], params[2])
        if statement == "SELECT v24.fiber_control(%s,'off',%s,%s)":
            return "fiber_control", (params[0], "off", params[1], params[2])
        if statement == "SELECT v24.dispose(%s,%s)":
            return "dispose", params
        if statement == "SELECT v24.start(%s,%s,%s,%s,%s)":
            return "start", params
        if statement == "SELECT v24.poll(%s,%s)":
            return "poll", params
        if statement == "SELECT v24.wait_check(%s,%s,%s,%s)":
            return "wait_check", params
        if statement == "SELECT v24.cancel(%s,%s,%s)":
            return "cancel", params
        if statement == "SELECT v24.steer(%s,%s,%s,%s)":
            return "steer", (params[0], params[2], params[1], params[3])
        if statement == "SELECT v24.respond(%s,%s,%s,%s,%s)":
            return "respond", params
        return None

    def _typed_control(self, method, legacy_statement, legacy_params, *args):
        typed = getattr(self.db, method, None)
        if callable(typed):
            return typed(*args)
        return self._rpc(legacy_statement, legacy_params)

    def _rpc(self, statement, params=(), *, service=False):
        """Closed compatibility shim for legacy fixed spellings.

        Production HostDB instances are dispatched to typed methods above.  The
        raw branch exists only for DB-free test doubles and accepts no arbitrary
        SQL; the service role never accepts product commands here.
        """
        if service:
            raise HostContractError("service connection is claim/settle only")
        if statement not in _LEGACY_CONTROL_STATEMENTS:
            raise HostContractError("raw_sql_not_allowed")
        resolved = self._legacy_typed_rpc(statement, params)
        if resolved is not None:
            method, args = resolved
            typed = getattr(self.db, method, None)
            if callable(typed):
                return typed(*args)
        conn = self.db.control
        try:
            with conn.cursor() as cur:
                cur.execute(statement, params)
                value = cur.fetchone()[0]
            # SQL domain-error envelopes are ordinary RPC results and commit.
            conn.commit()
            if not self.db.idle(conn):
                raise RuntimeError("rpc_connection_not_idle")
            return value
        except Exception:
            # A database exception must never leave either HostDB connection
            # inside an aborted transaction before worker/external I/O.
            try:
                conn.rollback()
            except Exception:
                pass
            if not self.db.idle(conn):
                raise RuntimeError("rpc_connection_not_idle")
            raise

    def _refresh_registry(self):
        self.dispatcher.registry=catalog.build_registry(tuple(self.plugins.values()))

    def create_scope(self, realm):
        value=self._rpc("SELECT v24.scope_control('create_root',NULL,'{}',%s,%s)",(realm,f"{realm}-root-{uuid.uuid4().hex}"))
        if value.get("disposition")!="committed": raise RuntimeError(value)
        scope=str(value["emitted"][0]); self.scopes[scope]=realm; return scope

    def install_tools(self, scope, families):
        installed=self.caches.setdefault(scope,{})
        old_cache, old_plugins = dict(installed), dict(self.plugins)
        admitted = []
        try:
            for family in families:
                key=(scope,family.identity)
                if key in installed: continue
                plugin=catalog.build_plugin(family,self.env)
                self.plugins[key]=plugin; self._refresh_registry()
                value=self._rpc("SELECT v24.install(%s,%s,%s,%s,%s)",
                    (scope,None,compact_json(catalog.manifest(family)),bytes.fromhex(plugin.artifact_digest),f"ui-install-{uuid.uuid4().hex}"))
                if value.get("disposition") not in ("committed","replay"): raise RuntimeError("install_rejected")
                install_id=str(value["emitted"][0]); admitted.append(install_id)
                for _ in range(64):
                    self.worker.run_once(scope)
                    rows=self.db.host_scope_installs(scope,None,64).get("items",[])
                    row=next((x for x in rows if str(x.get("install_id"))==install_id),None)
                    if row and row.get("state")=="installed": break
                else: raise RuntimeError("install_not_ready")
                fibers=self.db.host_install_fibers(install_id,None,64).get("items",[])
                if len(fibers)!=1: raise RuntimeError("fiber_missing")
                fiber=fibers[0]
                value=self._rpc("SELECT v24.fiber_control(%s,'on',%s,%s)",(fiber["fiber_id"],fiber["control_seq"],f"ui-on-{uuid.uuid4().hex}"))
                if value.get("disposition") not in ("committed","deferred"): raise RuntimeError("activation_rejected")
                installed[key]=(install_id,str(fiber["fiber_id"]))
        except Exception as original:
            self.caches[scope]=old_cache
            try:
                for install_id in reversed(admitted): self._retire_install(scope,install_id)
            except Exception as cleanup:
                # Keep approvals available for host_release and expose the
                # unfinished resource IDs rather than losing cleanup state.
                self._pending_cleanup=(scope,tuple(admitted))
                raise RuntimeError("install_cleanup_incomplete") from original
            self.plugins=old_plugins; self._refresh_registry()
            raise
        return {identity: value[0] for (sc,identity),value in installed.items() if sc==scope}

    def _retire_install(self, scope, install_id):
        rows=self.db.host_scope_installs(scope,None,64)
        row=next((x for x in rows.get("items",[]) if str(x.get("install_id"))==str(install_id)),None)
        if rows.get("has_more") or row is None: raise RuntimeError("close_incomplete")
        if row.get("disposed_at") is not None: return
        fibers=self.db.host_install_fibers(install_id,None,64)
        if fibers.get("has_more") or "items" not in fibers: raise RuntimeError("close_incomplete")
        for fiber in fibers["items"]:
            if fiber.get("disposed_at") is not None or not fiber.get("want_on"): continue
            value=self._rpc("SELECT v24.fiber_control(%s,'off',%s,%s)",
                (fiber["fiber_id"],fiber["control_seq"],f"ui-off-{uuid.uuid4().hex}"))
            if value.get("disposition") not in ("committed","deferred","replay"): raise RuntimeError("close_incomplete")
        for _ in range(64):
            # Each dispose advances one bounded SQL cleanup stage; the worker
            # alone cannot release the remaining family contributions.
            value=self._rpc("SELECT v24.dispose(%s,%s)",(install_id,f"ui-dispose-{uuid.uuid4().hex}"))
            if value.get("disposition") not in ("committed","replay"): raise RuntimeError("close_incomplete")
            self.worker.run_once(scope)
            rows=self.db.host_scope_installs(scope,None,64)
            row=next((x for x in rows.get("items",[]) if str(x.get("install_id"))==str(install_id)),None)
            if rows.get("has_more") or row is None: raise RuntimeError("close_incomplete")
            if row.get("disposed_at") is not None: return
        raise RuntimeError("close_incomplete")

    def fiber_for(self, scope, identity):
        try: return self.caches[scope][(scope,identity)][1]
        except KeyError: raise RuntimeError("fiber_missing") from None

    def _families(self, scope, toolset): return catalog.families(self.scopes[scope],toolset)

    def start_run(self, scope, owner_fiber_id, messages, *, toolset="exec", budget=None, key=None):
        families=self._families(scope,toolset); requires=[{"key":k} for k in catalog.toolset_keys(toolset,families)]
        if len(requires)>16: raise RuntimeError("invalid_args")
        payload={"messages":messages,"requires":requires,"max_output_tokens":self.limits.completion_cap}
        value=self._rpc("SELECT v24.start(%s,%s,%s,%s,%s)",(scope,owner_fiber_id,Json(payload),Json(budget or self.limits.run_budget()),key or f"ui-start-{uuid.uuid4().hex}"))
        if value.get("disposition")!="committed": raise RuntimeError(value)
        emitted=tuple(str(x) for x in value["emitted"])
        self._active_run=emitted[0]
        return emitted

    def run_state(self, run_id, after_revision=0):
        return self._rpc("SELECT v24.poll(%s,%s)",(run_id,after_revision))

    def wait_check(self, run_id, registration_generation, epoch_no, after_event_seq) -> dict:
        """Read one event suffix on the owner/control connection, like poll."""
        return self._rpc("SELECT v24.wait_check(%s,%s,%s,%s)",
                         (run_id, registration_generation, epoch_no, after_event_seq))

    def run(self, run_id):
        """Run object reader shared with the session history store."""
        return self.run_state(run_id).get("run") or {}

    def discovery(self, run_id):
        return self.discoveries.setdefault(str(run_id),Discovery(run_id=str(run_id)))

    def advance(self, discovery, *, on_effect=None, max_pages=None, max_refresh=None):
        """Advance discovery, optionally bounding each owner observation phase.

        The queue persists across calls; newly discovered effects join its tail
        so a large active set cannot starve later effects or old pending work.
        Legacy callers omit caps and retain the full-scan behavior.
        """
        for cap in (max_pages, max_refresh):
            if cap is not None and (type(cap) is not int or cap < 1):
                raise ValueError("invalid_discovery_cap")
        run_id=discovery.run_id
        pages = 0
        while max_pages is None or pages < max_pages:
            pages += 1
            page=self.db.host_run_effects(run_id,discovery.cursor_at,discovery.cursor_id,64)
            if is_error(page):
                raise HostDBError(page)
            for item in page.get("items",[]):
                effect_id=str(item["effect_id"]); discovery.cursor_at=item.get("created_at"); discovery.cursor_id=effect_id
                if effect_id not in discovery.finalized and effect_id not in discovery.active:
                    discovery.active[effect_id] = item
                    discovery.refresh_queue.append(effect_id)
            discovery.has_more = bool(page.get("has_more"))
            if not discovery.has_more: break
        refresh_count = len(discovery.refresh_queue)
        if max_refresh is not None:
            refresh_count = min(refresh_count, max_refresh)
        for _ in range(refresh_count):
            effect_id = discovery.refresh_queue.popleft()
            # Keep the cursor even when a read fails, so retry cannot strand it.
            discovery.refresh_queue.append(effect_id)
            response = self.db.host_effect(effect_id)
            if is_error(response):
                raise HostDBError(response)
            current = response.get("effect")
            if not isinstance(current,dict): continue
            status=current.get("status")
            if status in ("succeeded","failed","cancelled","unknown"):
                if effect_id not in discovery.finalized:
                    discovery.finalized.add(effect_id); discovery.records.append(current)
                    if on_effect: on_effect(current)
                discovery.active.pop(effect_id,None)
                discovery.refresh_queue.pop()
            else: discovery.active[effect_id]=current
        return discovery

    def replay(self, run_id):
        d=Discovery(run_id=str(run_id)); self._active_run=str(run_id); self.advance(d); return list(d.records)

    def drive(self, scope, *, stop=None, on_effect=None, on_state=None):
        run_id=str(self._active_run); d=self.discovery(run_id); last=0
        for round_no in range(1,self.max_rounds_per_turn+1):
            if stop is not None and stop.is_set(): self.cancel(run_id,f"{scope}-cancel-{uuid.uuid4().hex}")
            stats=self.worker.run_once(scope); self.advance(d,on_effect=on_effect)
            projection=self.run_state(run_id,last); run=projection.get("run") or {}; last=int(projection.get("revision",run.get("revision",last)) or last)
            if on_state: on_state(projection)
            status=run.get("status")
            if status in _TERMINAL:
                return DriveReport(round_no,status,stats.idle,False,status=="cancelled",False,last,(run.get("result") or {}).get("final_text"))
            if status=="waiting" and run.get("interaction"):
                return DriveReport(round_no,status,False,False,False,True,last,None)
            if stats.progress==0: return DriveReport(round_no,"stalled",True,True,False,False,last,None)
        return DriveReport(self.max_rounds_per_turn,"stalled",False,True,False,False,last,None)

    def _generation(self, run_id):
        return int((self.run_state(run_id,0).get("run") or {}).get("driving_generation",0))
    def cancel(self, run_id, key, *, expected_generation=None):
        return self._rpc("SELECT v24.cancel(%s,%s,%s)",
                         (run_id,self._generation(run_id) if expected_generation is None else expected_generation,key))
    def steer(self, run_id, instruction, key, *, expected_generation=None):
        return self._rpc("SELECT v24.steer(%s,%s,%s,%s)",
                         (run_id,self._generation(run_id) if expected_generation is None else expected_generation,instruction,key))
    def respond(self, run_id, interaction_id, response, key, *, expected_generation=None):
        return self._rpc("SELECT v24.respond(%s,%s,%s,%s,%s)",
                         (run_id,interaction_id,Json(response),self._generation(run_id) if expected_generation is None else expected_generation,key))

    def rehydrate(self, scope, realm, workspace_root, toolset):
        from pathlib import Path
        if Path(workspace_root).resolve() != self.env.workspace_root.resolve() or toolset not in ("read","write","exec"):
            raise RuntimeError("catalog_changed")
        self.scopes[str(scope)]=realm
        families=self._families(str(scope),toolset); expected={f.identity:catalog.build_plugin(f,self.env) for f in families}
        rows=self.db.host_scope_installs(scope,None,64).get("items",[])
        if len(rows)!=len(expected): raise RuntimeError("catalog_changed")
        cache={}
        for row in rows:
            plugin=expected.get(row.get("identity"))
            if plugin is None or row.get("manifest_digest")!=plugin.manifest_digest or row.get("artifact_digest")!=plugin.artifact_digest or row.get("adapter_digest")!=plugin.adapter_digest or compact_json(row.get("manifest")) != compact_json(catalog.manifest(next(f for f in families if f.identity==plugin.identity))): raise RuntimeError("catalog_changed")
            fibers=self.db.host_install_fibers(row["install_id"],None,64).get("items",[])
            if len(fibers)!=1 or fibers[0].get("disposed_at") is not None or row.get("state")!="installed": raise RuntimeError("catalog_changed")
            cache[(scope,plugin.identity)]=(str(row["install_id"]),str(fibers[0]["fiber_id"])); self.plugins[(scope,plugin.identity)]=plugin
        self.caches[scope]=cache; self._refresh_registry(); return None

    def uninstall_tools(self, scope, identities):
        for identity in identities:
            value=self.caches.get(scope,{}).get((scope,identity));
            if not value: continue
            install,fiber=value; self._retire_install(scope, install)
            self.caches[scope].pop((scope,identity),None); self.plugins.pop((scope,identity),None)
        self._refresh_registry()
    def _fiber_seq(self, scope, install, fiber):
        rows=self.db.host_install_fibers(install,None,64).get("items",[])
        row=next((item for item in rows if str(item.get("fiber_id"))==str(fiber)),None)
        if row is None: raise RuntimeError("fiber_missing")
        return row["control_seq"]
    def close_scope(self, scope):
        def read_scope():
            page=self.db.host_scopes(scope,None,64)
            if (not isinstance(page,dict) or page.get("v")!=1 or "error" in page
                    or page.get("has_more") is not False or "next_cursor" not in page
                    or page["next_cursor"] is not None or not isinstance(page.get("items"),list)
                    or len(page["items"])!=1): raise RuntimeError("close_incomplete")
            row=page["items"][0]
            if not isinstance(row,dict) or str(row.get("scope_id"))!=str(scope) or "closed_at" not in row:
                raise RuntimeError("close_incomplete")
            return row
        row=read_scope()
        for (sc,identity) in list(self.caches.get(scope,{})):
            self.uninstall_tools(scope,[identity])
        value=None
        if row["closed_at"] is None:
            for _ in range(64):
                value=self._rpc("SELECT v24.scope_control('close',%s,NULL,NULL,%s)",(scope,f"ui-close-{uuid.uuid4().hex}"))
                if isinstance(value.get("error"),dict) and value["error"].get("code")=="already_terminal":
                    if read_scope()["closed_at"] is None: raise RuntimeError("close_incomplete")
                    value=None
                    break
                if ("error" in value or value.get("disposition") not in ("committed","deferred","replay")
                        or value.get("emitted")!=[]): raise RuntimeError("close_incomplete")
                if read_scope()["closed_at"] is not None: break
            else: raise RuntimeError("close_incomplete")
        self.scopes.pop(scope,None); self.caches.pop(scope,None); return value
    def close(self):
        try:self.journal.close()
        finally:self.db.close()

def principal_from_dsn(source) -> str:
    """Derive the SQL principal UUID for the control login without querying it."""
    if isinstance(source, str):
        user = parse_dsn(source).get("user")
    else:
        user = getattr(getattr(source, "info", None), "user", None)
    if not user:
        raise RuntimeError("principal_unknown")
    return str(uuid.UUID(hashlib.md5(str(user).encode("utf-8")).hexdigest()))


class UiScopeProvisioner:
    """Narrow V24 product provisioning seam consumed by the V27 UI facade.

    V27 supplies only endpoint/catalog plus an optional already-persisted scope
    hint.  This seam owns all scope/install/fiber mutations through the legacy
    product runtime; V27 never calls those SQL verbs directly.
    """

    ENDPOINT_PREFIX = "v24-ui-session:"
    TOOL_IDENTITY = "v24.ui.pi_tools"

    def __init__(self, runtime: AgentRuntime, *, mode: str, toolset: str,
                 workspace_root: str, limits):
        self.runtime = runtime
        self.mode = mode
        self.toolset = toolset
        self.workspace_root = str(Path(workspace_root).resolve())
        self.limits = limits
        self._scopes = {}

    @staticmethod
    def session_for_endpoint(endpoint: str) -> str:
        if not isinstance(endpoint, str) or not endpoint.startswith(UiScopeProvisioner.ENDPOINT_PREFIX):
            raise RuntimeError("config_unknown")
        value = endpoint[len(UiScopeProvisioner.ENDPOINT_PREFIX):]
        try:
            return str(uuid.UUID(value))
        except (TypeError, ValueError) as exc:
            raise RuntimeError("config_unknown") from exc

    def endpoint_for(self, session_id: str) -> str:
        return self.ENDPOINT_PREFIX + str(uuid.UUID(str(session_id)))

    def realm_for(self, session_id: str) -> str:
        return "ui-" + str(uuid.UUID(str(session_id)))

    def catalog_for(self, session_id: str) -> dict:
        realm = self.realm_for(session_id)
        families = catalog.families(realm, self.toolset)
        keys = catalog.toolset_keys(self.toolset, families)
        values = dataclasses.asdict(self.limits)
        values["budget_items"] = sorted(self.limits.budget_items)
        limits_digest = hashlib.sha256(json.dumps(values, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        return {
            "kind": "v24-ui-catalog",
            "mode": self.mode,
            "realm": realm,
            "toolset": self.toolset,
            "workspace_root": self.workspace_root,
            "catalog_digest": catalog.catalog_digest(families),
            "limits_digest": limits_digest,
            "completion_cap": self.limits.completion_cap,
            "tool_keys": list(keys),
        }

    def provision(self, endpoint: str, catalog_value: dict, *, scope_hint: str | None = None) -> dict:
        session_id = self.session_for_endpoint(endpoint)
        expected = self.catalog_for(session_id)
        if catalog_value != expected:
            raise RuntimeError("config_unknown")
        realm = expected["realm"]
        scope = self._scopes.get(endpoint) or scope_hint
        if scope is None:
            for candidate, existing_realm in self.runtime.scopes.items():
                if existing_realm == realm:
                    scope = candidate
                    break
        if scope is None:
            scope = self.runtime.create_scope(realm)
            self.runtime.install_tools(scope, catalog.families(realm, self.toolset))
        elif str(scope) not in self.runtime.caches:
            self.runtime.rehydrate(str(scope), realm, self.workspace_root, self.toolset)
        self._scopes[endpoint] = str(scope)
        return {
            "session_id": session_id,
            "scope_id": str(scope),
            "owner_fiber_id": self.runtime.fiber_for(scope, self.TOOL_IDENTITY),
            "realm": realm,
            "catalog": expected,
            "catalog_digest": expected["catalog_digest"],
        }


@dataclass(frozen=True)
class UiV27Composition:
    """Typed ports and provisioning seam handed to V27 composition."""

    principal: str
    provisioner: UiScopeProvisioner
    commands: object
    queries: object
    bindings: object
    driver: object


def build_v27_ui_composition(runtime: AgentRuntime, *, driver, mode: str,
                             toolset: str, workspace_root: str, limits) -> UiV27Composition:
    """Compose V24 typed ports for the V27 facade without exposing raw DB use."""
    from v24.kernel.bindings import HostSessionBindingPort
    from v24.kernel.commands import HostCommandAdapter
    from v24.kernel.queries import HostQueryAdapter

    host_queries = HostQueryAdapter(runtime.db)
    return UiV27Composition(
        principal=principal_from_dsn(runtime.env.admin_dsn),
        provisioner=UiScopeProvisioner(
            runtime, mode=mode, toolset=toolset,
            workspace_root=workspace_root, limits=limits,
        ),
        commands=HostCommandAdapter(runtime.db),
        queries=host_queries,
        bindings=HostSessionBindingPort(host_queries),
        driver=driver,
    )


def selftest():
    env=open_env(); fd=acquire_lock(env.data_dir); rt=None; fixture=None
    try:
        init_env(env)
        fixture=env.workspace_root / f"m1-selftest-{uuid.uuid4().hex}.txt"
        fixture_text="# v24 ui selftest\n"
        fixture.write_text(fixture_text,encoding="utf-8")
        adapter=ScriptedUiAdapter([{"kind":"tool","key":"read","args":{"path":fixture.name,"limit":5}},{"kind":"final","text":"done"},{"kind":"final","text":"second done"}])
        rt=AgentRuntime(env,adapter=adapter); realm=f"ui-{uuid.uuid4().hex[:8]}"; scope=rt.create_scope(realm); rt.install_tools(scope,catalog.families(realm,"exec"))
        run_id,_=rt.start_run(scope,rt.fiber_for(scope,"v24.ui.pi_tools"),[{"role":"user","content":"read README"}],toolset="exec",key=f"ui-selftest-{uuid.uuid4().hex}"); rt._active_run=run_id
        pins=rt.db.host_run_pins(run_id,None,64).get("items",[])
        initial_run=rt.run_state(run_id,0).get("run") or {}
        raw_token_samples=[]
        token_samples=[]
        def capture_state(projection):
            run=projection.get("run") or {}
            raw=run.get("remaining_tokens")
            raw_token_samples.append(raw)
            # Admission reserves are refunded at settlement.  Add outstanding
            # model reservations to measure the unspent budget, not liquidity.
            effects=rt.db.host_run_effects(run_id,None,None,64)
            assert not effects.get('has_more')
            reserved=sum(int((e.get('request',{}).get('reserve') or {}).get('tokens',0))
                         for e in effects.get('items',[]) if e.get('kind')=='model_call' and e.get('status') in ('ready','claimed'))
            token_samples.append(raw+reserved)
        capture_state({'run':initial_run})
        timeline=[]
        report=rt.drive(scope,on_effect=lambda effect: timeline.append(effect),on_state=capture_state)
        install_rows=rt.db.host_scope_installs(scope,None,64).get("items",[])
        assert len(install_rows)==1 and install_rows[0].get("state")=="installed", install_rows
        assert str(install_rows[0].get("install_id")) == rt.caches[scope][(scope,"v24.ui.pi_tools")][0], install_rows
        for row in install_rows:
            family=next(f for f in catalog.families(realm,"exec") if f.identity==row['identity'])
            plugin=catalog.build_plugin(family,env)
            assert rt.dispatcher.registry.lookup_install(row)==plugin
            raw=catalog.manifest(family)
            assert row['manifest']==raw
            for name in ('identity','version','manifest_digest','artifact_digest','adapter_digest'):
                assert row[name]==getattr(plugin,name),(name,row[name])
            assert plugin.manifest_digest==hashlib.sha256(compact_json(raw)).hexdigest()
            assert '\\x'+plugin.adapter_digest==raw['adapter_digest']
            assert row['provides']==raw['provides']
            for provided in row['provides']:
                expected=next(p for p in raw['provides'] if p['key']==provided['key'])
                assert pg_jsonb_text(provided['descriptor'])==pg_jsonb_text(expected['descriptor'])
                assert descriptor_digest(provided['descriptor'])==plugin.tool_for(provided['key']).descriptor_digest
            fibers=rt.db.host_install_fibers(row['install_id'],None,64).get('items',[])
            assert len(fibers)==1 and str(fibers[0]['install_id'])==str(row['install_id'])
            def rejects(changed):
                try: catalog.build_registry((changed,)).lookup_install(row)
                except AdapterNotFound as exc: assert exc.reason=='adapter_not_approved'
                else: raise AssertionError('negative registry accepted')
            with tempfile.TemporaryDirectory(prefix="v24-ui-artifact-") as directory:
                changed_artifact=Path(directory)/family.artifact.name
                changed_artifact.write_bytes(family.artifact.read_bytes()+b'\n')
                rejects(catalog.build_plugin(dataclasses.replace(family,artifact=changed_artifact),env))
            rejects(catalog.build_plugin(dataclasses.replace(family,realm=realm+'x'),env))
        print('[catalog] DB install/fiber/digest assertions and rebuilt artifact/realm negatives passed')
        for service in (False,True):
            conn=rt.db.service if service else rt.db.control
            for statement in ('SELECT 1/0','SELECT 1 WHERE false',
                              "SELECT jsonb_build_object('disposition','rejected')"):
                try: rt._rpc(statement,service=service)
                except HostContractError as exc: assert str(exc) in ('raw_sql_not_allowed','service connection is claim/settle only')
                else: raise AssertionError('raw RPC escape accepted')
                assert rt.db.idle(conn)
        print('[rpc] arbitrary SQL and service-role product commands fail closed; both connections IDLE')
        try:
            second=rt.start_run(scope,rt.fiber_for(scope,"v24.ui.pi_tools"),[{"role":"user","content":"second"}],toolset="exec",key=f"ui-second-{uuid.uuid4().hex}")
            rt._active_run=second[0]
            second_report=rt.drive(scope)
            second_result=f"committed run={second[0]} status={second_report.status}"
        except Exception as exc: second_result=f"failed {type(exc).__name__}:{exc}"
        tools=sorted({item.get("function",{}).get("name") for item in (adapter.calls[0].get("tools",[]) if adapter.calls else [])})
        assert token_samples and all(type(value) is int for value in token_samples), token_samples
        assert all(later <= earlier for earlier,later in zip(token_samples,token_samples[1:])), token_samples
        tokens_spent=token_samples[0]-token_samples[-1]
        print(f"[selftest] run={run_id} status={report.status} final={report.final_text!r} pins={sorted(p.get('key') for p in pins)} tools={tools} raw_remaining_tokens={raw_token_samples} unspent_tokens={token_samples} tokens_spent={tokens_spent} second_start={second_result}")
        for effect in timeline:
            print(f"[effect] id={effect.get('effect_id')} kind={effect.get('kind')} status={effect.get('status')} ordinal={effect.get('ordinal')} created_at={effect.get('created_at')}")
        tool_effects=[effect for effect in timeline if effect.get("kind")=="tool_call"]
        assert len(tool_effects)==1 and tool_effects[0].get("status")=="succeeded", tool_effects
        output=tool_effects[0]["outcome"]["body"]["result"]["output"]
        assert output["value"]=={"text":fixture_text,"truncated":False,"spill_path":""}, output
        assert output["content"]==[{"type":"text","text":fixture_text}], output
        rt.close_scope(scope)
        assert report.status=="completed" and report.final_text=="done" and {p.get("key") for p in pins}=={"read"}
        assert tools==["read"], tools
        assert tokens_spent>0, token_samples
        return 0
    finally:
        if fixture: fixture.unlink(missing_ok=True)
        if rt: rt.close()
        release_lock(fd)

def main(argv=None):
    p=argparse.ArgumentParser(); p.add_argument("--selftest",action="store_true"); a=p.parse_args(argv)
    if a.selftest:return selftest()
    p.error("use --selftest")
if __name__=="__main__": raise SystemExit(main())
