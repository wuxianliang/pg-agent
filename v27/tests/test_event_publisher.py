#!/usr/bin/env python3
"""Standalone N3 event publication gate for V27."""
from __future__ import annotations

import socket
import sys
import threading
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v27.runtime.event_publisher import (  # noqa: E402
    EventPublisher,
    InMemoryPublicationSink,
    PublicationDelta,
    PublicationError,
)
from v27.runtime.terminal_barrier import TerminalCommitBarrier  # noqa: E402

CASES = 0


def check(condition: bool, message: str) -> None:
    global CASES
    CASES += 1
    if not condition:
        raise AssertionError(message)


def publication_code(fn) -> str | None:
    try:
        fn()
    except PublicationError as exc:
        return exc.code
    except Exception:
        return "wrong_exception"
    return None


class ScriptedSink:
    def __init__(self, failures_before_write=0):
        self.failures_before_write = failures_before_write
        self.attempts = []
        self.writes = []

    def write(self, delta):
        self.attempts.append(delta.to_mapping())
        if self.failures_before_write:
            self.failures_before_write -= 1
            raise RuntimeError("scripted publication failure")
        self.writes.append(delta)


def delta(events, *, terminal=False, session="session-a", run="run-a", binding=1):
    return {
        "session_id": session,
        "run_id": run,
        "binding_generation": binding,
        "events": list(events),
        "terminal": terminal,
    }


def event(seq, kind="kind", payload=None, revision=0):
    return {"seq": seq, "kind": kind, "payload": payload or {}, "revision": revision}


def test_single_writer_and_stale_writer_rejection():
    sink = InMemoryPublicationSink()
    publisher = EventPublisher(sink, incarnation_id="incarnation-a")
    token = publisher.claim_writer("session-a", "run-a", "owner-a")
    same = publisher.claim_writer("session-a", "run-a", "owner-a")
    check(same == token, "same owner did not receive idempotent writer token")
    check(publication_code(lambda: publisher.claim_writer("session-a", "run-a", "owner-b")) == "writer_conflict",
          "second writer accepted for same stream")
    other = publisher.claim_writer("session-a", "run-b", "owner-b")
    check(other.stream_key == ("session-a", "run-b"), "independent stream writer rejected")

    receipt = publisher.publish_delta(token, delta([event(1)]))
    check(receipt.published_events == 1 and not receipt.replay, "first publication failed")
    publisher.release_writer(token)
    check(publication_code(lambda: publisher.publish(token)) == "stale_writer",
          "released writer token remained valid")
    replacement = publisher.claim_writer("session-a", "run-a", "owner-b")
    check(replacement.owner_id == "owner-b" and replacement.writer_seq > token.writer_seq,
          "replacement writer was not monotonically local")
    foreign = type(token)(token.stream_key, "owner-a", "other-incarnation", token.writer_seq)
    check(publication_code(lambda: publisher.publish(foreign)) == "stale_writer",
          "foreign incarnation writer accepted")
    print("[passed] publication_single_writer_fail_closed")


def test_coalesce_preserves_authoritative_order():
    sink = ScriptedSink()
    publisher = EventPublisher(sink, incarnation_id="incarnation-coalesce")
    token = publisher.claim_writer("session-a", "run-a", "owner")
    first = delta([event(1, "first"), event(2, "second")])
    publisher.stage(token, first)
    overlapping = delta([event(2, "second"), event(3, "third")])
    staged = publisher.stage(token, overlapping)
    check([item.seq for item in staged.events] == [1, 2, 3],
          "coalesced pending events are not authoritative order")
    receipt = publisher.publish(token)
    check(receipt.published_events == 3 and receipt.through_seq == 3, "coalesced publication receipt wrong")
    check(len(sink.writes) == 1, "pre-attempt coalescing produced extra writes")
    written = sink.writes[0].to_mapping()
    check([item["seq"] for item in written["events"]] == [1, 2, 3],
          "sink observed reordered or dropped authoritative events")
    check([item["kind"] for item in written["events"]] == ["first", "second", "third"],
          "coalesce lost event identity/order")

    later = delta([event(3, "third"), event(4, "fourth")])
    receipt = publisher.publish_delta(token, later)
    check([item["seq"] for item in sink.writes[-1].to_mapping()["events"]] == [4],
          "identical overlapping event was republished instead of coalesced")
    check(receipt.through_seq == 4, "overlap publication did not advance through seq")
    print("[passed] publication_coalesce_preserves_authoritative_order")


def test_order_conflict_and_exact_replay_guards():
    sink = InMemoryPublicationSink()
    publisher = EventPublisher(sink, incarnation_id="incarnation-order")
    token = publisher.claim_writer("session-a", "run-a", "owner")
    check(publication_code(lambda: PublicationDelta.from_mapping(delta([event(2), event(1)]))) == "authoritative_order_violation",
          "descending authoritative input accepted")

    check(publication_code(lambda: PublicationDelta.from_mapping({
        "session_id": "session-a", "run_id": "run-a", "binding_generation": True,
        "events": [], "terminal": False,
    })) == "invalid_publication", "boolean binding generation accepted")
    check(publication_code(lambda: PublicationDelta.from_mapping(delta(
        [event(1, "kind", {}, True)], terminal="yes"
    ))) == "invalid_publication", "coerced event/terminal scalar accepted")

    first = delta([event(1, "one"), event(2, "two")])
    receipt = publisher.publish_delta(token, first)
    check(not receipt.replay, "initial ordered publish was replay")
    replay = publisher.publish_delta(token, first)
    check(replay.replay and len(sink.batches) == 1,
          "exact post-success retry was not transient replay dedupe")
    conflicting = delta([event(2, "different")])
    check(publication_code(lambda: publisher.stage(token, conflicting)) == "conflicting_event",
          "same sequence with different payload accepted")
    regressed = delta([event(1, "different")])
    check(publication_code(lambda: publisher.stage(token, regressed)) == "conflicting_event",
          "conflicting old sequence accepted")
    missing_history = delta([event(0, "fabricated-before")])
    check(publication_code(lambda: publisher.stage(token, missing_history)) == "authoritative_order_violation",
          "regressive fabricated event accepted")
    print("[passed] publication_order_conflict_and_exact_replay_guards")


def test_failed_write_retries_identical_staged_delta():
    sink = ScriptedSink(failures_before_write=1)
    publisher = EventPublisher(sink, incarnation_id="incarnation-retry")
    terminal = {
        "session_id": "session-terminal",
        "run_id": "run-terminal",
        "binding_generation": 2,
        "terminal": True,
    }
    try:
        publisher.publish_terminal_delta(terminal)
    except RuntimeError:
        pass
    else:
        raise AssertionError("scripted terminal write failure did not propagate")
    changed = dict(terminal)
    changed["events"] = [event(1, "late")]
    check(publication_code(lambda: publisher.publish_terminal_delta(changed)) == "staged_delta_conflict",
          "post-failure rewrite of an uncertain staged delta accepted")
    receipt = publisher.publish_terminal_delta(dict(terminal))
    check(receipt.terminal and not receipt.replay, "terminal retry did not complete")
    check(len(sink.attempts) == 2 and len(sink.writes) == 1, "terminal write attempt count wrong")
    check(sink.attempts[0] == sink.attempts[1], "write failure retry did not replay identical staged delta")
    print("[passed] publication_failure_retries_identical_staged_delta")


def test_terminal_barrier_uses_single_writer_publisher():
    sink = ScriptedSink(failures_before_write=1)
    publisher = EventPublisher(sink, incarnation_id="incarnation-barrier")
    barrier = TerminalCommitBarrier()
    barrier.publisher = publisher
    teardowns = []

    def drain_check():
        return True, {}

    def recheck():
        return True

    def teardown():
        teardowns.append("teardown")
        return "complete"

    kwargs = dict(
        session_id="session-barrier", run_id="run-barrier", binding_generation=1,
        drain_check=drain_check, recheck=recheck, teardown=teardown,
    )
    first = barrier.run(**kwargs)
    check(first.state == "publication_pending" and first.publication_attempts == 1,
          "barrier did not stop at publication failure")
    second = barrier.run(**kwargs)
    check(second.state == "complete" and second.successor_allowed, "barrier retry did not complete")
    check(second.steps == ("drain", "recheck", "stage", "publish", "teardown"),
          "terminal barrier step order changed")
    check(len(teardowns) == 1, "terminal teardown was not exactly once")
    check(len(sink.attempts) == 2 and sink.attempts[0] == sink.attempts[1],
          "barrier retry did not reuse identical terminal delta")
    check(len(sink.writes) == 1 and sink.writes[0].terminal, "terminal publisher write missing")
    print("[passed] terminal_barrier_single_writer_identical_retry")


def test_teardown_exception_is_uncertain_not_complete():
    barrier = TerminalCommitBarrier()
    calls = []

    def teardown():
        calls.append("teardown")
        raise RuntimeError("uncertain teardown")

    kwargs = dict(
        session_id="session-teardown", run_id="run-teardown", binding_generation=1,
        drain_check=lambda: (True, {}), recheck=lambda: True, teardown=teardown,
    )
    first = barrier.run(**kwargs)
    check(first.state == "teardown_uncertain" and not first.successor_allowed,
          "teardown exception was not fail-closed uncertain")
    second = barrier.run(**kwargs)
    check(second.state == "teardown_uncertain" and not second.successor_allowed,
          "uncertain teardown later allowed successor")
    check(len(calls) == 1 and second.teardown_attempts == 1,
          "uncertain teardown was incorrectly retried or counted complete")
    print("[passed] terminal_barrier_teardown_exception_blocks_successor")


def test_concurrent_writer_and_staging_are_serialized():
    sink = InMemoryPublicationSink()
    publisher = EventPublisher(sink, incarnation_id="incarnation-concurrent")
    start = threading.Barrier(2)
    outcomes = []

    def claim(owner):
        start.wait()
        try:
            publisher.claim_writer("session-race", "run-race", owner)
            outcomes.append(("ok", owner))
        except PublicationError as exc:
            outcomes.append(("error", exc.code))

    threads = [threading.Thread(target=claim, args=("owner-a",)), threading.Thread(target=claim, args=("owner-b",))]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    check(sorted(outcomes) == [("error", "writer_conflict"), ("ok", "owner-a")] or
          sorted(outcomes) == [("error", "writer_conflict"), ("ok", "owner-b")],
          "concurrent conflicting writers did not produce exactly one owner")

    token = publisher.claim_writer("session-race", "run-race", "owner-a" if ("ok", "owner-a") in outcomes else "owner-b")
    stage_start = threading.Barrier(4)
    errors = []

    def stage_event(seq):
        stage_start.wait()
        try:
            publisher.stage(token, delta([event(seq, "kind-" + str(seq))], session="session-race", run="run-race"))
        except Exception as exc:
            errors.append(exc)

    stage_threads = [threading.Thread(target=stage_event, args=(seq,)) for seq in (3, 1, 2)]
    for thread in stage_threads:
        thread.start()
    stage_start.wait()
    for thread in stage_threads:
        thread.join()
    check(not errors, "same-owner concurrent staging raised " + repr(errors))
    receipt = publisher.publish(token)
    check(receipt.published_events == 3, "concurrent staged events missing")
    check([item["seq"] for item in sink.ordered_events] == [1, 2, 3],
          "concurrent staging lost authoritative order")
    print("[passed] publication_concurrent_writer_and_staging_serialized")


def test_restart_rebuild_from_query_evidence_only():
    sink = InMemoryPublicationSink()
    publisher = EventPublisher(sink, incarnation_id="incarnation-restart")
    token = publisher.claim_writer("session-restart", "run-restart", "owner")
    evidence = {
        "binding_generation": 1,
        "terminal": True,
        "events": [
            event(1, "run_started", {"digest": "a"}, 1),
            event(2, "effect_finished", {"digest": "b"}, 2),
            event(3, "run_terminal", {"digest": "c"}, 3),
        ],
        "snapshot": {"status": "completed"},
    }
    receipt = publisher.rebuild_from_query(token, evidence)
    check(receipt.published_events == 3 and receipt.terminal, "restart rebuild did not publish exact evidence")
    check([item["seq"] for item in sink.ordered_events] == [1, 2, 3],
          "restart rebuild dropped or reordered QueryPort evidence")
    check([item["kind"] for item in sink.ordered_events] == ["run_started", "effect_finished", "run_terminal"],
          "restart rebuild fabricated event kinds")
    check(evidence["events"][0]["payload"] == {"digest": "a"}, "rebuild mutated authoritative evidence")

    descending = {"events": [event(2), event(1)], "binding_generation": 1}
    token2 = publisher.claim_writer("session-restart", "run-other", "owner")
    check(publication_code(lambda: publisher.rebuild_from_query(token2, descending)) == "authoritative_order_violation",
          "out-of-order rebuild evidence accepted")
    print("[passed] publication_restart_rebuild_query_evidence_only")


def main() -> int:
    original_create_connection = socket.create_connection
    original_urlopen = urllib.request.urlopen

    def blocked_tcp(*args, **kwargs):
        raise RuntimeError("network access blocked by N3 publisher tripwire")

    socket.create_connection = blocked_tcp
    urllib.request.urlopen = blocked_tcp
    try:
        test_single_writer_and_stale_writer_rejection()
        test_coalesce_preserves_authoritative_order()
        test_order_conflict_and_exact_replay_guards()
        test_failed_write_retries_identical_staged_delta()
        test_terminal_barrier_uses_single_writer_publisher()
        test_teardown_exception_is_uncertain_not_complete()
        test_concurrent_writer_and_staging_are_serialized()
        test_restart_rebuild_from_query_evidence_only()
    finally:
        socket.create_connection = original_create_connection
        urllib.request.urlopen = original_urlopen
    print(f"[passed] v27 N3 event publisher; cases={CASES}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
