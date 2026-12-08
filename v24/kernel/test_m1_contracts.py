#!/usr/bin/env python3
"""M1 kernel contract gate: transport-neutral, immutable, same-process-only."""
from __future__ import annotations

import inspect
import json
import pickle
import sys
from dataclasses import FrozenInstanceError
from pathlib import Path
from typing import get_args

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v24.host.worker import PendingDispatch
from v24.kernel.commands import HostCommandAdapter, receipt_for
from v24.kernel.contracts import (CommandReceipt, Disposition, DispatchCapability,
                                  PrincipalContext, RecoveryEffectPage, StepResult)
from v24.kernel.bindings import NoSessionBindingPort, SessionBindingUnavailable
from v24.session.models import DispatchOutcome as SessionOutcome


def check(value, detail=""):
    if not value:
        raise AssertionError(detail or "check failed")


def test_immutable_contract_values():
    response = {"disposition": "committed", "emitted": ["run"], "nested": {"x": 1}}
    receipt = receipt_for("key", response)
    check(receipt.disposition == "committed" and receipt.durable)
    response["nested"]["x"] = 99
    check(receipt.response["nested"]["x"] == 1, "receipt did not deep-copy")
    try:
        receipt.request_key = "other"
    except FrozenInstanceError:
        pass
    else:
        raise AssertionError("CommandReceipt is mutable")
    page = RecoveryEffectPage("scope", (), 16, None)
    check(page.has_more is None, "full M1 page must not certify exhaustion")
    print("[passed] immutable_contract_values")


def test_closed_dispositions():
    expected = {"committed", "replay", "deferred", "rejected", "conflict",
                "stale", "invalid", "unknown"}
    check(set(get_args(Disposition)) == expected, get_args(Disposition))
    outcomes = set()
    for disposition in ("responded", "known-not-sent", "send-uncertain"):
        outcomes.add(disposition)
        if disposition == "responded":
            SessionOutcome(value={}, disposition=disposition)
        else:
            SessionOutcome(error=RuntimeError("x"), disposition=disposition)
    check(outcomes == {"responded", "known-not-sent", "send-uncertain"})
    try:
        SessionOutcome(disposition="maybe")
    except ValueError:
        pass
    else:
        raise AssertionError("open dispatch disposition accepted")
    print("[passed] closed_dispositions")


def test_no_transport_or_sql_exposure():
    class FakeDB:
        def cancel(self, run_id, generation, key):
            return {"disposition": "committed", "emitted": []}
    adapter = HostCommandAdapter(FakeDB())
    for name in ("conn", "connection", "cursor", "service", "control"):
        check(not hasattr(adapter, name), f"adapter exposes {name}")
    public = inspect.getmembers(adapter, lambda x: not inspect.isroutine(x))
    check(not any(name in ("db", "_conn", "_cursor") for name, _ in public), public)
    receipt = adapter.submit_cancel(PrincipalContext("p"), "0" * 8 + "-0000-0000-0000-000000000000", 1, "k")
    check(receipt.disposition == "committed")
    for forbidden in ("psycopg2", "socket", "subprocess"):
        for module in ("commands", "queries", "recovery", "driver", "settlement", "bindings", "contracts"):
            source = (ROOT / "v24" / "kernel" / f"{module}.py").read_text()
            check(f"import {forbidden}" not in source and f"from {forbidden}" not in source,
                  f"{module} imports {forbidden}")
    print("[passed] no_transport_or_sql_exposure")


def test_dispatch_capability_fails_closed():
    pending = PendingDispatch(effect_id="e", run_id="r", scope_id="s", task_id="t",
                              driver_epoch="epoch", kind="model_call", token={"claim": "x"},
                              digest="d", call=lambda: None, context={})
    try:
        pickle.dumps(pending)
    except (TypeError, AttributeError, pickle.PicklingError):
        pass
    else:
        raise AssertionError("same-process dispatch capability pickled")
    try:
        json.dumps(pending)
    except TypeError:
        pass
    else:
        raise AssertionError("same-process dispatch capability JSON serialized")
    capability = DispatchCapability(scope_id="scope", effect_id="effect", run_id="run",
                                    driver_epoch=1, kind="model_call", digest="digest",
                                    token=object())
    check(capability.same_process_only is True and capability.serializable is False)
    print("[passed] dispatch_capability_fails_closed")


def test_m2_binding_placeholder_closed():
    placeholder = NoSessionBindingPort()
    try:
        placeholder.status("principal", "session")
    except SessionBindingUnavailable:
        pass
    else:
        raise AssertionError("M2 binding placeholder resolved early")
    print("[passed] m2_binding_placeholder_closed")


def main():
    test_immutable_contract_values()
    test_closed_dispositions()
    test_no_transport_or_sql_exposure()
    test_dispatch_capability_fails_closed()
    test_m2_binding_placeholder_closed()
    print("[passed] v24 kernel M1 contracts")


if __name__ == "__main__":
    main()
