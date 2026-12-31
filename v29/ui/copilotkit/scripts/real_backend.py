"""Real loopback A1 backend for the A2 BFF integration e2e.

This starts the **real** Python transports and drives them over HTTP:

* ``v29.runtime.local_control_http.ControlServer`` — ``POST /start`` +
  ``GET /snapshot?session_id=&run_id=&generation=`` with bearertoken auth;
* ``v29.runtime.local_stream_http.LocalStreamHTTP`` — A1-read ``GET /stream``
  with the same token, a separate listener and port.

What is synthetic is only what the repo has not wired yet: the agent behind
``LocalControl`` (a stub with the same three read/write methods, so the real
request validation, replay/conflict and wake logic still runs) and the
``StreamReader`` page source (synthetic committed ``model_text_chunk/v1``
entries, as allowed until the S6 sink is wired). No database, no worker, no
provider, no network beyond loopback.

Protocol on stdin (one command per line):

    commit <message_id> <text>
    seal [terminal_success|terminal_failure|terminal_cancelled] [none|pending]
    block unknown|debt
    quit

``quit`` prints one JSON line with the real server-side counters and exits.
"""

from __future__ import annotations

import json
import pathlib
import sys
import threading
from dataclasses import dataclass, field
from typing import Any

_REPO_ROOT = pathlib.Path(__file__).resolve().parents[4]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from v29.cordis.stream_reader import (
    ReadPrincipal,
    StreamChunk,
    StreamRead,
    StreamReaderError,
)
from v29.runtime.local_control import LocalControl
from v29.runtime.local_control_http import ControlServer
from v29.runtime.local_stream_http import LocalStreamHTTP, MappingAuthenticator
from v29.streams import cursor as stream_cursor

SESSION_ID = "aaaaaaaa-1111-4111-8111-aaaaaaaaaaaa"
RUN_ID = "bbbbbbbb-2222-4222-8222-bbbbbbbbbbbb"
PRINCIPAL = "local-owner"
TOKEN = "real-control-token-0123456789"


class _StubAgent:
    """The three methods ``LocalControl`` needs, with real DTO shapes."""

    def __init__(self) -> None:
        self.binding: dict[str, Any] | None = None
        self.text = ""
        self.status = "running"
        self.terminal = False

    def read_binding(self, principal: str, session_id: str) -> dict[str, Any] | None:
        if self.binding is None or session_id != SESSION_ID:
            return None
        return {
            "current_run_id": RUN_ID,
            "binding_generation": 1,
            "current_run_request_key": self.binding["request_key"],
        }

    def start(self, *, principal: str, client_session_key: str,
              request_key: str, text: str) -> dict[str, Any]:
        self.binding = {"client_session_key": client_session_key, "request_key": request_key}
        self.text = text
        return {
            "ok": True,
            "session_id": SESSION_ID,
            "run_id": RUN_ID,
            "snapshot": {"driving_generation": 1, "status": self.status},
        }

    def read_run_view(self, run_id: str) -> dict[str, Any] | None:
        if run_id != RUN_ID:
            return None
        return {
            "run_id": RUN_ID,
            "status": self.status,
            "terminal": self.terminal,
            "blocked_unknown": self.status == "blocked_unknown",
            "generation": 1,
            "remaining_steps": 8,
            "cancel_requested": False,
            "result": {"reason": self.status} if self.terminal else None,
            "effects": {
                "total": 1, "model": 1, "tool": 0, "settled": 1, "ready": 0,
                "claimed": 0, "succeeded": 1, "failed": 0, "unknown": 0, "cancelled": 0,
            },
            "steps_settled": 1,
        }


@dataclass
class _Committed:
    chunks: list[StreamChunk] = field(default_factory=list)
    high_watermark: int = 0
    sealed: bool = False
    terminal_seq: int | None = None
    run_status: str = "running"
    cleanup_status: str = "none"
    paused: str | None = None


class _SyntheticReader:
    """Serves synthetic committed entries with the real page/cursor DTO."""

    def __init__(self) -> None:
        self.state = _Committed()
        self.reads: list[str | None] = []
        self._lock = threading.Lock()

    def commit(self, message_id: str, text: str) -> StreamChunk:
        with self._lock:
            seq = self.state.high_watermark + 1
            delta = sum(1 for c in self.state.chunks if c.message_id == message_id) + 1
            chunk = StreamChunk(
                global_seq=seq,
                message_id=message_id,
                delta_index=delta,
                effect_id=f"effect-{message_id}",
                attempt=1,
                fence=1,
                text=text,
                payload_sha256="0" * 64,
                byte_length=len(text.encode("utf-8")),
                kind="model_text_chunk/v1",
            )
            self.state.chunks.append(chunk)
            self.state.high_watermark = seq
            return chunk

    def seal(self, run_status: str, cleanup: str) -> None:
        with self._lock:
            self.state.sealed = True
            self.state.run_status = run_status
            self.state.cleanup_status = cleanup
            self.state.terminal_seq = self.state.high_watermark

    def pause(self, reason: str) -> None:
        with self._lock:
            self.state.paused = reason

    def read(self, principal: ReadPrincipal, *, cursor: Any = None,
             limit: int = 50, max_bytes: int = 65536) -> StreamRead:
        self.reads.append(cursor)
        if principal.run_id != RUN_ID or principal.session_id != SESSION_ID:
            raise StreamReaderError("not_found_or_denied")
        after = 0
        if cursor is not None:
            try:
                decoded = stream_cursor.decode_cursor(cursor)
            except stream_cursor.StreamCursorError:
                raise StreamReaderError("invalid_cursor") from None
            if (
                decoded.session_id != SESSION_ID
                or decoded.run_id != RUN_ID
                or decoded.binding_generation != 1
            ):
                raise StreamReaderError("binding_mismatch")
            after = decoded.after_global_seq
        with self._lock:
            page = [c for c in self.state.chunks if c.global_seq > after][:limit]
            last = page[-1].global_seq if page else after
            paused = self.state.paused
            terminal = (
                self.state.sealed and last >= self.state.high_watermark and not page
            )
            tail = "paused" if paused is not None else "terminal" if terminal else "open"
            return StreamRead(
                principal=principal,
                from_global_seq=after + 1,
                after_global_seq=last,
                high_watermark=self.state.high_watermark,
                terminal_global_seq=self.state.terminal_seq,
                run_status=self.state.run_status,
                tail_state=tail,
                cleanup_status=self.state.cleanup_status,
                debt_summary={"delivery": 1} if paused == "debt" else {},
                chunks=tuple(page),
                has_more=last < self.state.high_watermark,
                stop_reason="debt_pending" if paused == "debt" else "blocked_unknown" if paused else None,
                watermark_proven=True,
                limit=limit,
                max_bytes=max_bytes,
            )


def main() -> int:
    reader = _SyntheticReader()
    agent = _StubAgent()
    control = LocalControl(agent, authorized_principals=[PRINCIPAL])
    control_http = ControlServer(control, {TOKEN: PRINCIPAL})
    control_http.start()

    principal = ReadPrincipal(
        principal_id=PRINCIPAL, session_id=SESSION_ID, run_id=RUN_ID, binding_generation=1
    )
    stream = LocalStreamHTTP(
        reader=reader,
        authenticator=MappingAuthenticator({TOKEN: principal}),
    ).start()

    print(json.dumps({
        "control_url": control_http.base_url,
        "stream_url": stream.base_url,
        "token": TOKEN,
        "principal": PRINCIPAL,
        "session_id": SESSION_ID,
        "run_id": RUN_ID,
        "generation": 1,
    }), flush=True)

    for line in sys.stdin:
        parts = line.strip().split(" ", 2)
        if not parts or parts[0] == "":
            continue
        command = parts[0]
        if command == "commit" and len(parts) == 3:
            reader.commit(parts[1], parts[2])
            print(json.dumps({"ok": True, "seq": reader.state.high_watermark}), flush=True)
        elif command == "seal":
            status = parts[1] if len(parts) > 1 else "terminal_success"
            cleanup = parts[2] if len(parts) > 2 else "none"
            agent.status = status
            agent.terminal = True
            reader.seal(status, cleanup)
            print(json.dumps({"ok": True, "terminal_global_seq": reader.state.terminal_seq}), flush=True)
        elif command == "block":
            reason = parts[1] if len(parts) > 1 else "debt"
            agent.status = "blocked_unknown" if reason == "unknown" else "running"
            reader.pause(reason)
            print(json.dumps({"ok": True, "paused": reason}), flush=True)
        elif command == "quit":
            print(json.dumps({
                "ok": True,
                "control": {
                    "start_calls": control.start_calls,
                    "snapshot_calls": control.snapshot_calls,
                    "drive_calls": control.drive_calls,
                    "pending_wakes": len(control.pending_wakes),
                },
                "stream": {
                    "reads": len(reader.reads),
                    "cursors": [None if c is None else "present" for c in reader.reads],
                    "stats": stream.stats(),
                },
            }), flush=True)
            stream.stop()
            control_http.stop()
            return 0
    stream.stop()
    control_http.stop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
