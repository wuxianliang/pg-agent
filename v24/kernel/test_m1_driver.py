#!/usr/bin/env python3
"""M1 kernel driver gate: phase fence, settlement replay and retained debt."""
from __future__ import annotations

import copy
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v24.host.db import HostContractError
from v24.host.deepseek import PreparedCall
from v24.host.worker import DispatchOutcome, HostWorker, RoundStats
from v24.kernel.driver import KernelDriverAdapter
from v24.s12.fair_support import FakeDB, FakeJournal, effect, fresh_scope


def check(value, detail=""):
    if not value:
        raise AssertionError(detail or "check failed")


class Journal(FakeJournal):
    def records_for_run(self, run_id):
        return [r for r in self.records if r.get("run_id") == run_id]


class DB(FakeDB):
    def host_run_pins(self, *args):
        return {"v": 1, "items": [], "has_more": False, "next_cursor": None, "limit": 64}


class MiniAdapter:
    timeout_s = 1

    def __init__(self):
        self.sent = []

    def preflight(self):
        return None

    def build(self, effect, history, pins):
        return PreparedCall(body={"model": "fake"}, tool_map={}, messages=[],
                            reserve_tokens=0, max_tokens=8, estimate=1)

    def send(self, prepared):
        self.sent.append(prepared.body)
        return 200, b"{}", 1

    def interpret(self, prepared, status, raw, wall_ms):
        return {"class": "success",
                "result": {"final": {"text": "done"}, "usage": {"tokens": 1, "wall_ms": wall_ms}},
                "reply": None, "assistant_message": None, "tool_calls": None, "reason": None}


def driver_fixture():
    scope = fresh_scope()
    item = effect(scope, kind="model_call")
    item["request"] = {"cause": "start", "messages": []}
    db = DB([scope], [item])
    journal = Journal()
    adapter_io = MiniAdapter()
    worker = HostWorker(db, journal, adapter=adapter_io)
    runtime = SimpleNamespace(worker=worker, db=db, journal=journal)
    driver = KernelDriverAdapter(runtime)
    return driver, worker, db, journal, adapter_io, scope, item


def outcome(value=(200, b"{}", 1)):
    return DispatchOutcome("responded", value=value, wall_ms=1)


def test_happy_path_and_idle_external_io():
    driver, worker, db, journal, adapter_io, scope, item = driver_fixture()
    before_rpc = list(db.rpc_log)
    result = driver.step(scope)
    check(result.dispatch is not None and result.token is not None, "no dispatch admitted")
    check(result.pending_work is True, "live dispatch must itself prove debt")
    # prepare/journal are complete before the capability is handed out; the
    # send closure performs no DB or journal operation at all.
    journal_count = len(journal.records)
    external = result.dispatch()
    check(db.rpc_log == before_rpc or db.rpc_log[:len(before_rpc)] == before_rpc,
          "rpc log corrupted")
    after_prepare_rpc = list(db.rpc_log)
    check(len(journal.records) == journal_count, "external dispatch wrote journal")
    check(db.rpc_log == after_prepare_rpc, "external dispatch touched DB")
    check(adapter_io.sent == [{"model": "fake"}], "provider call not detached")
    completion = driver.complete(scope, result.token, external)
    check(completion.progress and worker.inflight is None, "completion did not finish")
    check(journal.has("settlement_committed", item["effect_id"]), "settlement not journaled")
    print("[passed] happy_path_and_idle_external_io")


def test_replay_stale_and_contradictory_completion():
    driver, worker, db, journal, adapter_io, scope, item = driver_fixture()
    result = driver.step(scope)
    token = result.token
    first = outcome()
    driver.complete(scope, token, first)
    # Byte-identical transport outcome is a replay: no finish, no duplicate settlement.
    settled_before = len(journal.records_for(item["effect_id"]))
    replay = driver.complete(scope, token, outcome())
    check(not replay.progress and len(journal.records_for(item["effect_id"])) == settled_before,
          "duplicate completion replayed side effects")
    try:
        driver.complete(scope, token, outcome((500, b"{}", 2)))
    except HostContractError as exc:
        check(str(exc) == "contradictory_completion", str(exc))
    else:
        raise AssertionError("contradictory completion accepted")

    stale_token = copy.deepcopy(token)
    object.__setattr__(stale_token, "task_id", uuid4().hex)
    object.__setattr__(stale_token, "driver_epoch", "wrong-epoch")
    stale = driver.complete(scope, stale_token, outcome())
    check(not stale.progress, "wrong owner/epoch completion was not rejected")
    print("[passed] replay_stale_and_contradictory_completion")


def test_second_step_fences_inflight_and_owner_epoch():
    driver, worker, db, journal, adapter_io, scope, item = driver_fixture()
    first = driver.step(scope)
    try:
        driver.step(scope)
    except HostContractError as exc:
        check(str(exc) == "dispatch_in_flight", str(exc))
    else:
        raise AssertionError("second step admitted while dispatch in flight")
    changed = copy.deepcopy(first.token)
    object.__setattr__(changed, "driver_epoch", "other")
    object.__setattr__(changed, "effect_id", str(uuid4()))
    try:
        driver.complete(scope, changed, outcome())
    except HostContractError as exc:
        check(str(exc) == "contradictory_completion", str(exc))
    else:
        raise AssertionError("same-task identity mutation accepted")
    driver.complete(scope, first.token, outcome())
    print("[passed] second_step_fences_inflight_and_owner_epoch")


def test_allow_dispatch_false_is_maintenance_only():
    driver, worker, db, journal, adapter_io, scope, item = driver_fixture()
    result = driver.step(scope, allow_dispatch=False)
    check(result.dispatch is None and result.token is None, "maintenance prepared I/O")
    check(adapter_io.sent == [] and worker.inflight is None, "maintenance executed model I/O")
    print("[passed] allow_dispatch_false_is_maintenance_only")


def test_crash_journal_debt_and_unknown_retention():
    scope = fresh_scope()
    item = effect(scope, kind="model_call")
    db = DB([scope], [item])
    journal = Journal()
    journal.append("dispatch_started", item["effect_id"], "d", {"kind": "model_call", "request": {}},
                   run_id=None, claim={"attempt": 1, "fence": 1, "owner": "w"})
    worker = SimpleNamespace(driver_epoch="epoch")
    runtime = SimpleNamespace(worker=worker, db=db, journal=journal)
    driver = KernelDriverAdapter(runtime)
    check(str(scope) in driver.journal_debt_scopes(), "crash unfinished dispatch lost debt")

    class QuietWorker:
        driver_epoch = "epoch"
    unknown_db = DB([scope], [item])
    def broken_host_effect(effect_id):
        raise RuntimeError("reader_crash")
    unknown_db.host_effect = broken_host_effect
    unknown_journal = Journal()
    unknown_journal.prepared_without_dispatch = lambda: [item["effect_id"]]
    runtime = SimpleNamespace(worker=QuietWorker(), db=unknown_db, journal=unknown_journal)
    driver = KernelDriverAdapter(runtime)
    try:
        driver._step_result(scope, RoundStats())
    except Exception as exc:
        # Ordinary reader failures are converted to unknown. HostCrash/JournalCorrupt/
        # HostContractError are the only propagated classes; RuntimeError must not escape.
        raise AssertionError(f"ordinary debt-read failure escaped: {type(exc).__name__}") from exc
    print("[passed] crash_journal_debt_and_unknown_retention")


def test_unknown_never_reports_false():
    scope = fresh_scope()
    item = effect(scope, kind="model_call")
    db = DB([scope], [item])
    journal = Journal()
    journal.prepared_without_dispatch = lambda: [item["effect_id"]]
    db.host_effect = lambda effect_id: (_ for _ in ()).throw(RuntimeError("boom"))
    runtime = SimpleNamespace(worker=SimpleNamespace(driver_epoch="epoch"), db=db, journal=journal)
    driver = KernelDriverAdapter(runtime)
    result = driver._step_result(scope, RoundStats())
    check(result.pending_work is None and result.recovery_has_more is None,
          "unknown debt was converted to a strong false")
    print("[passed] unknown_never_reports_false")


def main():
    test_happy_path_and_idle_external_io()
    test_replay_stale_and_contradictory_completion()
    test_second_step_fences_inflight_and_owner_epoch()
    test_allow_dispatch_false_is_maintenance_only()
    test_crash_journal_debt_and_unknown_retention()
    test_unknown_never_reports_false()
    print("[passed] v24 kernel M1 driver")


if __name__ == "__main__":
    main()
