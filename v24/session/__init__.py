"""Deprecated v24 legacy session-control compatibility API.

SQL session bindings/commands are the control authority.  This package remains
only for explicit compatibility tests, read-only inspection, offline import,
and disposable UI-local presentation metadata; it must not gain feature
surface or act as a second mutating authority.  Keep store compatibility
imports driver-free.

Compatibility status: deprecated-control-plane.
"""
from importlib import import_module

from .store import SessionStore, StoreError
from .models import DriverBackend, DispatchOutcome, Observation, SessionBackend, StartResult, StepResult
from .locking import AlreadyRunning, acquire_lock, release_lock

__all__ = [
    "AlreadyRunning", "DriverBackend", "DispatchOutcome", "DriverState",
    "Observation", "SessionDriver", "StepResult", "TickReport", "acquire_lock",
    "release_lock", "open_session", "SessionBackend", "SessionSerialDomain",
    "SessionService", "SessionStore", "StartResult", "StoreError",
]


def __getattr__(name):
    if name in {"SessionService", "open_session"}:
        service = import_module(".service", __name__).SessionService
        value = service.open if name == "open_session" else service
    elif name in {"DriverState", "SessionDriver", "SessionSerialDomain", "TickReport"}:
        value = getattr(import_module(".driver", __name__), name)
    else:
        raise AttributeError(name)
    globals()[name] = value
    return value
