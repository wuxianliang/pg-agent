"""Narrow V27 adapter over V24's typed query/binding ports."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from v24.kernel.bindings import HostSessionBindingPort
from v24.kernel.queries import HostQueryAdapter

from v27.adapters.contracts import Event
from v27.session.models import freeze_json


class QueryPortError(RuntimeError):
    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


class RegistrationStale(QueryPortError):
    def __init__(self):
        super().__init__("registration_stale")


class NotFoundOrDenied(QueryPortError):
    def __init__(self):
        super().__init__("not_found_or_denied")


@dataclass(frozen=True)
class QueryRead:
    run_id: str
    registration_generation: int
    epoch_no: int
    revision: int
    snapshot: Mapping[str, Any]
    events: tuple[Event, ...] = ()
    wake: Mapping[str, Any] | None = None
    changed: bool | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "snapshot", freeze_json(self.snapshot))
        object.__setattr__(self, "events", tuple(self.events))
        if self.wake is not None:
            object.__setattr__(self, "wake", freeze_json(self.wake))


def _error_code(response: Mapping[str, Any]) -> str | None:
    error = response.get("error") if isinstance(response, Mapping) else None
    return error.get("code") if isinstance(error, Mapping) else None


class V24SessionQueryAdapter:
    """Consume only V24 typed query and binding ports."""

    def __init__(self, bindings: HostSessionBindingPort, queries: HostQueryAdapter):
        self._bindings = bindings
        self._queries = queries

    def resolve_session(self, principal: str, session_id: str):
        return self._bindings.resolve_session(principal, session_id)

    @staticmethod
    def _convert(response: Mapping[str, Any], *, wake: bool) -> QueryRead:
        code = _error_code(response)
        if code == "not_found_or_denied":
            raise NotFoundOrDenied()
        if code == "registration_stale":
            raise RegistrationStale()
        if code is not None:
            raise QueryPortError(str(code))
        run = response.get("run")
        if not isinstance(run, Mapping):
            raise QueryPortError("malformed_query_response")
        events = []
        for item in response.get("events") or []:
            if not isinstance(item, Mapping):
                raise QueryPortError("malformed_event")
            events.append(Event(int(item["seq"]), str(item["event_kind"]), item.get("payload") or {}))
        revision = response.get("revision", run.get("revision"))
        return QueryRead(
            run_id=str(run["run_id"]),
            registration_generation=int(run["registration_generation"]),
            epoch_no=int(run["epoch_no"]),
            revision=int(revision),
            snapshot=dict(run),
            events=tuple(events),
            wake=response.get("wake") if wake else None,
            changed=response.get("changed") if "changed" in response else None,
        )

    def poll(self, run_id: str, after_revision: int = 0) -> QueryRead:
        return self._convert(self._queries.poll(run_id, after_revision), wake=False)

    def wait_check(self, run_id: str, registration_generation: int, epoch_no: int, after_event_seq: int) -> QueryRead:
        return self._convert(
            self._queries.wait_check(run_id, registration_generation, epoch_no, after_event_seq), wake=True,
        )


__all__ = [
    "NotFoundOrDenied",
    "QueryPortError",
    "QueryRead",
    "RegistrationStale",
    "V24SessionQueryAdapter",
]
