"""Hosted UI attachments and rendering over the session service facade."""
from dataclasses import dataclass, field
import threading
from uuid import uuid4

from v24.ui import catalog
from v24.ui.app import UiEvent
from v24.ui.render import _record, render_effect, render_generating, render_state


@dataclass
class Attachment:
    sid: str
    session_id: str | None = None
    run_id: str | None = None
    seen: set = field(default_factory=set)
    status: str = "idle"
    revision: int = -1
    prompts: dict = field(default_factory=dict)


class SessionUiBackend:
    """No runtime or store: run control and durable writes belong to service."""
    def __init__(self, service, emit, *, mode, toolset, workspace_root,
                 skills_block, close):
        self.service = service
        self.emit_callback = emit
        self.mode, self.toolset = mode, toolset
        self.workspace_root, self.skills_block = workspace_root, skills_block
        self.states = {}
        self.owner = threading.get_ident()
        self._close = close

    @property
    def driver(self):
        return self.service.driver

    def check_thread(self):
        if threading.get_ident() != self.owner:
            raise RuntimeError("runtime_thread_mismatch")

    def send(self, st, kind, value="", interaction_id=""):
        self.emit_callback(st.sid, UiEvent(kind, value, st.run_id or "", interaction_id))

    def key(self, st, verb):
        return f"ui:{st.sid}:{verb}:{uuid4()}"

    def new(self, sid, stop):
        self.check_thread()
        self.states[sid] = st = Attachment(sid)
        self.send(st, "message", f"{self.mode.upper()} · session API · toolset={self.toolset}\n"
                  "发第一条消息即开始 run。 `/resume <run_id> [token]` · `/cancel` · `/steer <text>` · `/close`")
        self.send(st, "idle")

    def _result(self, st, result):
        if not result.get("ok"):
            self.send(st, "message", (result.get("error") or {}).get("code", "runtime_error"))
            self.send(st, "idle")
            return False
        return True

    def command(self, sid, text):
        self.check_thread()
        st = self.states.get(sid)
        if st is None:
            self.emit_callback(sid, UiEvent("message", "session_unavailable"))
            self.emit_callback(sid, UiEvent("idle"))
            return
        text = text.strip()
        if not text:
            return
        verb, _, rest = text.partition(" ")
        if verb == "/new":
            self.new(sid, None)
        elif verb == "/resume":
            self.resume(st, rest)
        elif verb == "/skills":
            self.send(st, "message", self.skills_block)
        elif verb == "/tools":
            realm = f"ui-{st.session_id}" if st.session_id else "ui"
            self.send(st, "message", "\n".join(t.key + ": " + t.description
                      for f in catalog.families(realm, self.toolset) for t in f.tools))
        elif verb == "/close":
            if st.session_id and self._result(st, self.service.close_session(st.session_id, self.key(st, "close"))):
                st.session_id = st.run_id = None
                st.status = "closed"
                self.send(st, "message", "conversation_closed")
            elif not st.session_id:
                self.send(st, "message", "conversation_closed")
        elif verb == "/cancel":
            if st.session_id:
                self._result(st, self.service.cancel({"session_id": st.session_id,
                    "expected_run_id": st.run_id, "request_key": self.key(st, "cancel")}))
                self.project(st)
        elif st.session_id is None:
            if st.status == "closed" or verb == "/steer":
                self.send(st, "message", "conversation_closed")
            else:
                result = self.service.start({"message": text, "request_key": self.key(st, "start"),
                    "workspace_root": self.workspace_root, "toolset": self.toolset}, include_resume_token=True)
                if self._result(st, result):
                    st.session_id, st.run_id = result["session_id"], result["run_id"]
                    self.send(st, "message", "run_id=" + st.run_id)
                    if result.get("resume_token"):
                        self.send(st, "message", "resume token: `" + result["resume_token"] + "`")
                    self.send(st, "step", render_generating())
                    self.project(st)
        else:
            self.project(st)
            if st.status == "waiting" and verb != "/steer":
                waiting = next(((run, interaction) for run, interaction in reversed(st.prompts)
                                if run == st.run_id), None)
                if waiting:
                    self.answer(sid, *waiting, text)
            else:
                result = self.service.steer({"session_id": st.session_id,
                    "expected_run_id": st.run_id, "message": rest if verb == "/steer" else text,
                    "request_key": self.key(st, "steer")}, require_history=True)
                if self._result(st, result):
                    st.run_id = result.get("run_id") or st.run_id
                    self.project(st)

    def answer(self, sid, run_id, interaction_id, text):
        self.check_thread()
        st = self.states[sid]
        if self.mode == "real":
            self.send(st, "message", "waiting_unsupported; use /cancel")
            return
        if not text.strip():
            return
        original = st.prompts.get((run_id, interaction_id))
        if not original or st.run_id != run_id or st.session_id != original[0]:
            self.send(st, "message", "interaction_mismatch")
            return
        result = self.service.respond_to_run(run_id, {"session_id": original[0],
            "interaction_id": interaction_id, "expected_generation": original[1],
            "response": text, "request_key": self.key(st, "respond")})
        self._result(st, result)
        self.project(st)

    def _render(self, st, run, payload=None):
        for record in render_state({"run": run}, seen=frozenset(st.seen), interaction_payload=payload):
            self.send(st, "step", record)
            st.seen.add(record.effect_id)
        changed = (st.status, st.revision) != (run.get("status"), run.get("revision"))
        st.status, st.revision = run.get("status"), run.get("revision")
        interaction = run.get("interaction") or {}
        if st.status == "waiting" and interaction:
            identity = (st.run_id, interaction["interaction_id"])
            if identity not in st.prompts:
                st.prompts[identity] = (st.session_id, run.get("driving_generation"))
                if self.mode == "real":
                    self.send(st, "message", "waiting_unsupported; use /cancel")
                else:
                    self.send(st, "ask", str((payload or {}).get("prompt", "Continue?")), identity[1])
        elif changed and st.status in ("completed", "cancelled", "failed", "blocked_unknown"):
            if st.status == "completed":
                final = (run.get("result") or {}).get("final_text")
                if isinstance(final, str):
                    self.send(st, "final", _record("final", "llm", final).output)
            self.send(st, "idle")

    def _effect(self, st, effect):
        identity = effect["effect_id"]
        if identity not in st.seen:
            record = render_effect(effect)
            if record:
                self.send(st, "step", record)
            st.seen.add(identity)

    def project(self, st):
        value = self.service.presentation(st.session_id, st.run_id)
        if value.get("error"):
            self.send(st, "message", value["error"]["code"])
            return
        try:
            for effect in value["effects"]:
                self._effect(st, effect)
            self._render(st, value["run"], value["interaction_payload"])
        except ValueError as exc:
            if str(exc) != "render_secret_detected":
                raise
            self.send(st, "message", "render_secret_detected; durable/model history retained")
            self.send(st, "idle")

    def on_state(self, session_id, run):
        for st in tuple(self.states.values()):
            if st.session_id == session_id and st.run_id == run["run_id"]:
                try:
                    payload = self.service.presentation_payload(session_id, run)
                    self._render(st, run, payload)
                except ValueError as exc:
                    if str(exc) != "render_secret_detected":
                        raise
                    self.send(st, "message", "render_secret_detected; durable/model history retained")
                    self.send(st, "idle")

    def on_effect(self, session_id, effect):
        for st in tuple(self.states.values()):
            if st.session_id == session_id and st.run_id == effect.get("run_id"):
                try:
                    self._effect(st, effect)
                except ValueError as exc:
                    if str(exc) != "render_secret_detected":
                        raise
                    self.send(st, "message", "render_secret_detected; durable/model history retained")

    def resume(self, st, text):
        self.check_thread()
        parts = text.split()
        resolved = self.service.resolve_run(parts[0], session_id=st.session_id,
                   token=parts[1] if len(parts) == 2 else None) if len(parts) in (1, 2) else None
        if not resolved or resolved.get("error"):
            self.send(st, "message", "not_found_or_denied")
            return
        if any(other is not st and other.session_id == resolved["session_id"]
               for other in self.states.values()):
            self.send(st, "message", "conversation_attached")
            return
        st.session_id, st.run_id = resolved["session_id"], parts[0]
        st.seen.clear()
        st.status, st.revision = "idle", -1
        self.project(st)
        run_id = st.run_id
        def replay(effects):
            if self.states.get(st.sid) is not st or st.run_id != run_id:
                return False
            try:
                for effect in effects:
                    self._effect(st, effect)
            except ValueError as exc:
                if str(exc) != "render_secret_detected":
                    raise
                self.send(st, "message", "render_secret_detected; durable/model history retained")
                return False
        self.service.replay_run(st.session_id, run_id, replay)
        return st.status == "waiting"

    def detach(self, sid):
        self.check_thread()
        self.states.pop(sid, None)

    def tick(self):
        self.check_thread()
        return self.driver.tick()

    def close(self):
        self.check_thread()
        self._close()
