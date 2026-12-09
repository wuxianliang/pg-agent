#!/usr/bin/env python3
"""Standalone N3 liveness and recovery gate for V27."""
from __future__ import annotations

import json
import re
import socket
import sys
import tempfile
import urllib.request
import uuid
from pathlib import Path
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v24.host.journal import HostJournal, JournalCorrupt  # noqa: E402
from v27.providers.base import DispatchIdentity, GatewayDispatch  # noqa: E402
from v27.providers.fake import FakeExecutorGateway  # noqa: E402
from v27.runtime.liveness import LivenessMonitor, LivenessRejection  # noqa: E402
from v27.runtime.recovery import (  # noqa: E402
    JournalEvidence,
    RecoveryEvidenceError,
    RecoverySanitizer,
    assess_debt,
    classify_journal,
    uncertain_status_action,
)
from v27.runtime.worker import RuntimeWorker  # noqa: E402

CASES = 0


def check(condition: bool, message: str) -> None:
    global CASES
    CASES += 1
    if not condition:
        raise AssertionError(message)


def denial_code(fn) -> str | None:
    try:
        fn()
    except RecoveryEvidenceError as exc:
        return str(exc)
    except LivenessRejection as exc:
        return exc.code
    except Exception:
        return "wrong_exception"
    return None


class FakeClock:
    def __init__(self, now=0):
        self.now = now

    def __call__(self):
        return self.now


def test_liveness_monitor_vectors():
    clock = FakeClock(100)
    monitor = LivenessMonitor(clock_ms=clock, stale_after_ms=100)
    first = monitor.observe(1, "heartbeat")
    check(first.live and not first.progressing, "heartbeat must not be progress")
    check(first.last_kind == "heartbeat" and first.progress_sequence == 0, "heartbeat mutated progress fields")

    clock.now = 120
    progressed = monitor.observe(2, "progress", evidence_digest={"attempt": "a", "stage": "settled"})
    check(progressed.progressing and progressed.progress_sequence == 2, "progress evidence rejected")
    check(progressed.progress_digest is not None, "progress digest missing")

    check(denial_code(lambda: monitor.observe(2, "heartbeat")) == "stale_sequence",
          "old liveness sequence accepted")
    check(denial_code(lambda: monitor.observe(4, "heartbeat")) == "out_of_order_sequence",
          "out-of-order liveness sequence accepted")
    check(denial_code(lambda: monitor.observe(3, "progress", observed_at_ms=110, evidence_digest="x")) == "clock_regression",
          "clock-regressing pseudo-progress accepted")
    check(denial_code(lambda: monitor.observe(3, "progress")) == "invalid_signal",
          "progress without evidence accepted")
    check(denial_code(lambda: monitor.observe(True, "heartbeat")) == "invalid_signal",
          "boolean liveness sequence accepted")
    check(monitor.snapshot().last_sequence == 2, "rejected signals mutated liveness state")

    clock.now = 250
    stale = monitor.snapshot()
    check(not stale.live and not stale.progressing, "stale owner still claimed live/progressing")
    heartbeat = monitor.emit_heartbeat()
    check(heartbeat.live and not heartbeat.progressing, "heartbeat masqueraded as fresh progress")
    check(heartbeat.progress_sequence == 2 and heartbeat.last_kind == "heartbeat",
          "heartbeat advanced progress sequence")
    check(heartbeat.heartbeat_only, "heartbeat-only state not exposed")

    emitted = monitor.emit_progress({"stage": "finished"})
    check(emitted.last_sequence == 4 and emitted.progress_sequence == 4,
          "local emitter did not allocate monotonic sequence")
    print("[passed] liveness_sequence_clock_and_heartbeat_vectors")


def test_tri_state_debt_vectors(vectors):
    for row in vectors["tri_state_cases"]:
        assessment = assess_debt(row["pending_work"], row["recovery_has_more"])
        check(assessment.state == row["state"], row["id"] + " state")
        check(assessment.retain_debt is row["retain_debt"], row["id"] + " retain")
        check(assessment.pending_work == row["pending_work"], row["id"] + " pending collapsed")
        check(assessment.recovery_has_more == row["recovery_has_more"], row["id"] + " recovery collapsed")
    try:
        assess_debt(0, False)
    except RecoveryEvidenceError:
        pass
    else:
        raise AssertionError("non-bool tri-state accepted")
    print("[passed] debt_unknown_never_collapses_false")


def test_journal_classification_vectors(vectors):
    for row in vectors["crash_windows"]:
        evidence = JournalEvidence(
            tuple(row["prepared"]), tuple(row["started"]),
            tuple(row["finished"]), tuple(row["settled"]),
        )
        assessment = classify_journal(evidence)
        check(not assessment.fail_closed, row["id"] + " unexpectedly failed closed")
        check(len(assessment.effects) == 1, row["id"] + " effect count")
        effect = assessment.effects[0]
        check(effect.window == row["window"], row["id"] + " window")
        check(effect.action == row["action"], row["id"] + " action")
        check(effect.reason == row["reason"], row["id"] + " reason")
        check(effect.original_identity_required and not effect.new_effect_allowed,
              row["id"] + " identity/new-effect invariant")
        check(not effect.automatic_resend_allowed, row["id"] + " automatic resend invariant")

    for status, action in vectors["uncertain_status_actions"].items():
        check(uncertain_status_action(status) == action, "late/unknown status action " + status)
    print("[passed] crash_ack_loss_and_late_result_recovery_vectors")


def vectors_tail_expectation():
    with (HERE / "vectors" / "recovery_golden.json").open("r", encoding="utf-8") as handle:
        return json.load(handle)["journal_tail"]["partial_tail_fail_closed"] is True


def test_journal_tail_fail_closed_and_partial_append():
    digest = "0" * 64
    with tempfile.TemporaryDirectory(prefix="v27-n3-journal-") as td:
        root = Path(td)
        private = root / "private"
        private.mkdir(mode=0o700)
        private.chmod(0o700)
        path = private / "host.jsonl"
        journal = HostJournal.open(path)
        journal.append("effect_prepared", "effect-partial", digest, {"fixture": True})
        journal.close()
        committed_size = path.stat().st_size
        with path.open("ab") as handle:
            handle.write(b'{"v":1,"seq":2,"event_type":"dispatch_started"')
        reopened = HostJournal.open(path)
        try:
            check(len(reopened.records) == 1, "partial append was treated as committed")
            check(path.stat().st_size == committed_size, "partial tail was not trimmed deterministically")
            evidence = JournalEvidence.from_records(reopened.records, tail_state="partial")
            assessment = classify_journal(evidence)
            check(assessment.partial_tail and assessment.fail_closed,
                  "explicit partial tail evidence did not fail closed")
            check(not assessment.effects,
                  "partial tail evidence produced recoverable effects")
            check(vectors_tail_expectation(), "partial-tail golden expectation mismatch")
        finally:
            reopened.close()

        corrupt_dir = root / "corrupt"
        corrupt_dir.mkdir(mode=0o700)
        corrupt_path = corrupt_dir / "host.jsonl"
        journal = HostJournal.open(corrupt_path)
        journal.append("effect_prepared", "effect-corrupt", digest, {"fixture": True})
        journal.close()
        with corrupt_path.open("ab") as handle:
            handle.write(b'not-json\n')
        try:
            HostJournal.open(corrupt_path)
        except JournalCorrupt:
            pass
        else:
            raise AssertionError("corrupt journal tail did not fail closed")
        corrupt = classify_journal(JournalEvidence(tail_state="corrupt"))
        check(corrupt.fail_closed and corrupt.corrupt and not corrupt.effects,
              "corrupt evidence did not fail closed without effects")

    inconsistent = classify_journal(JournalEvidence(started=("effect-no-prepare",), finished=("effect-no-prepare",)))
    check(inconsistent.fail_closed and inconsistent.inconsistent,
          "inconsistent journal indexes did not fail closed")
    check(denial_code(lambda: JournalEvidence.from_records([
        {"event_type": "effect_prepared", "effect_id": None}
    ])) == "journal effect identity", "malformed recognized journal record was silently discarded")
    check(denial_code(lambda: JournalEvidence.from_records([None])) == "journal record",
          "non-mapping journal record was silently discarded")
    print("[passed] partial_append_and_corrupt_tail_fail_closed")


def test_recovery_sanitizer_plan_and_lazy_boundaries(vectors):
    sanitizer = RecoverySanitizer()
    candidate = {
        "effect_id": "effect-1", "kind": "model_call", "replay_policy": "auto",
        "attempt_no": 3, "fence": 7, "request": {"prompt": "redacted-out"},
        "payload": {"content": "redacted-out"},
    }
    plan = SimpleNamespace(scope_id="scope-1", candidates=(candidate,), has_more=None, unknown=False)
    view = sanitizer.sanitize_plan(plan)
    check(view.unknown and view.recovery_debt, "has_more=None was treated as empty")
    check(view.has_more is None, "has_more tri-state collapsed")
    sanitized = dict(view.candidates[0])
    check(set(sanitized) == {"effect_id", "kind", "replay_policy", "attempt_no", "fence"},
          "candidate projection was not minimal")
    check("request" not in sanitized and "payload" not in sanitized,
          "sanitizer leaked prompt/content-shaped recovery payload")

    step = SimpleNamespace(pending_work=False, recovery_has_more=False)
    assessment = sanitizer.assess(
        "scope-1", plan, step=step,
        journal_evidence=JournalEvidence(prepared=("effect-1",)),
        catalog_present=False,
    )
    check(assessment.disposition == "unknown", "unknown debt was hidden by missing config")
    check(assessment.reattach_required and not assessment.active_fabricated and not assessment.scan_performed,
          "lazy/no-scan/no-fabricated-active invariant broken")

    clear_plan = SimpleNamespace(scope_id="scope-1", candidates=(candidate,), has_more=False, unknown=False)
    configured = sanitizer.assess(
        "scope-1", clear_plan, step=step,
        journal_evidence=JournalEvidence(prepared=("effect-1",)),
        catalog_present=False,
    )
    check(configured.disposition == "config_unknown", "missing catalog did not fail closed for dispatch recovery")
    check("catalog_missing" in configured.reasons, "missing catalog reason absent")

    invariants = vectors["invariants"]
    check(invariants["lazy_reattach_only"] and not invariants["session_scan"], "lazy vector inventory")
    check(not invariants["fabricated_active"] and not invariants["automatic_resend"], "recovery safety inventory")
    print("[passed] lazy_recovery_sanitizer_minimal_tri_state_plan")


class MiniDriver:
    def __init__(self, identity):
        self.identity = identity
        self.steps = 0
        self.completed = []

    def step(self, scope_id, *, allow_dispatch=True):
        self.steps += 1
        if self.steps == 1 and allow_dispatch:
            return SimpleNamespace(
                progress=True, dispatch=lambda: SimpleNamespace(disposition="responded", wall_ms=0),
                token=object(), idle=False, pending_work=False, recovery_has_more=False,
            )
        return SimpleNamespace(
            progress=False, dispatch=None, token=None, idle=True,
            pending_work=False, recovery_has_more=False,
        )

    def captured_dispatch(self, step):
        return GatewayDispatch(self.identity, step.dispatch)

    @staticmethod
    def outcome_from_execution(result):
        return result.value

    def complete(self, scope_id, token, outcome):
        self.completed.append((scope_id, token, outcome))
        return SimpleNamespace(progress=False, pending_work=False, recovery_has_more=False)

    def close(self):
        pass


def test_worker_liveness_and_recovery_wiring():
    session_id = str(uuid.uuid4())
    run_id = str(uuid.uuid4())
    identity = DispatchIdentity(
        attempt_id="attempt-1", run_id=run_id, scope_id="scope-1", effect_id="effect-1",
        driver_epoch="epoch-1", task_id="task-1", kind="model_call", canonical_payload_digest="0" * 64,
    )
    clock = FakeClock(500)
    driver = MiniDriver(identity)
    gateway = FakeExecutorGateway()
    worker = RuntimeWorker(driver, gateway, liveness_clock=clock)
    binding = SimpleNamespace(
        session_id=session_id, current_run_id=run_id, binding_generation=1,
        run={"scope_id": "scope-1", "driving_generation": 1},
    )
    registration = worker.attach(binding)
    completed = worker.pump(binding, registration, {"tools": []})
    check(completed == 1 and gateway.send_count == 1, "mini worker fixture did not complete one dispatch")
    snapshot = worker.liveness_snapshot(binding)
    check(snapshot.progressing and snapshot.progress_sequence == 4,
          "worker did not emit prepared/dispatching/execution/settled progress")
    before = snapshot.progress_sequence
    heartbeat = worker.record_heartbeat(binding)
    check(heartbeat.last_sequence == before + 1 and heartbeat.progress_sequence == before,
          "worker heartbeat advanced progress")
    debt = worker.reconcile_debt()
    check(not any(item.get("debt_state") == "unknown" for item in debt.values()),
          "explicit clear debt was converted to unknown")
    worker.close()
    print("[passed] worker_liveness_and_recovery_wiring")


def test_static_boundaries_and_vector_inventory(vectors):
    check(vectors["format"] == "v27-recovery-n3-vectors-1", "recovery vector format")
    files = [
        ROOT / "v27" / "runtime" / "liveness.py",
        ROOT / "v27" / "runtime" / "recovery.py",
        ROOT / "v27" / "runtime" / "event_publisher.py",
        ROOT / "v27" / "runtime" / "delegation.py",
        ROOT / "v27" / "runtime" / "worker.py",
        ROOT / "v27" / "runtime" / "terminal_barrier.py",
    ]
    forbidden_sql = re.compile(r"\b(?:SELECT|INSERT|UPDATE|DELETE)\s+|\.execute\s*\(|psycopg|\bHostDB\b", re.IGNORECASE)
    forbidden_network = re.compile(r"(?m)^\s*(?:import|from)\s+(?:socket|urllib|requests)\b")
    forbidden_sleep = re.compile(r"\btime\.sleep\s*\(")
    forbidden_logging = re.compile(r"(?m)^\s*(?:import\s+logging|from\s+logging|print\s*\()")
    forbidden_secrets = re.compile(r"DEEPSEEK_API_KEY|OPENAI_API_KEY|Authorization|postgresql://|postgres://", re.IGNORECASE)
    for path in files:
        text = path.read_text(encoding="utf-8")
        check(forbidden_sql.search(text) is None, path.name + " exposes SQL/DB surface")
        check(forbidden_network.search(text) is None, path.name + " imports network")
        check(forbidden_sleep.search(text) is None, path.name + " uses time.sleep")
        check(forbidden_logging.search(text) is None, path.name + " logs or prints")
        check(forbidden_secrets.search(text) is None, path.name + " has secret/DSN literal")
    print("[passed] static_boundaries_and_recovery_vector_inventory")


def main() -> int:
    vector_path = HERE / "vectors" / "recovery_golden.json"
    vectors = json.loads(vector_path.read_text(encoding="utf-8"))
    original_create_connection = socket.create_connection
    original_urlopen = urllib.request.urlopen

    def blocked_tcp(*args, **kwargs):
        raise RuntimeError("network access blocked by N3 recovery tripwire")

    socket.create_connection = blocked_tcp
    urllib.request.urlopen = blocked_tcp
    try:
        test_static_boundaries_and_vector_inventory(vectors)
        test_liveness_monitor_vectors()
        test_tri_state_debt_vectors(vectors)
        test_journal_classification_vectors(vectors)
        test_journal_tail_fail_closed_and_partial_append()
        test_recovery_sanitizer_plan_and_lazy_boundaries(vectors)
        test_worker_liveness_and_recovery_wiring()
    finally:
        socket.create_connection = original_create_connection
        urllib.request.urlopen = original_urlopen
    print(f"[passed] v27 N3 runtime liveness and recovery; cases={CASES}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
