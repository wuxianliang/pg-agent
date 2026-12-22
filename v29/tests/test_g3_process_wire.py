#!/usr/bin/env python3
"""V29 G3-S7 gate (4/4): the guarded process wire.

A script is admitted, executed inside the trusted root, and its result is buffered,
promoted to durable evidence and recovered. A script outside the root never runs.
"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from v29.exec.evidence import EvidenceStore  # noqa: E402
import v29.migrations as migrations  # noqa: E402
from v29.exec import native  # noqa: E402
from v29.exec.ledger import recover_tool_result  # noqa: E402
from v29.exec import process  # noqa: E402
from v29.exec.process import TrustedRoots, admit  # noqa: E402
from v29.exec.tool_result import ToolResultBuffer  # noqa: E402

CASES = 0


def check(condition: bool, label: str) -> None:
    global CASES
    CASES += 1
    if not condition:
        raise AssertionError(label)


GC06_CHILD_SCRIPT = r"""
import json
import os
import signal
import subprocess
import sys
import time

raw = sys.stdin.buffer.read()
try:
    request = json.loads(raw.decode("utf-8"))
    input_value = request.get("args", {}).get("input", {})
except Exception:
    input_value = {}
if not isinstance(input_value, dict):
    input_value = {}
case = input_value.get("case", "success")
count_path = input_value.get("count_path")
if count_path:
    with open(count_path, "a", encoding="utf-8") as stream:
        stream.write(json.dumps({
            "keys": sorted(os.environ.keys()),
            "path": os.environ.get("PATH"),
        }, separators=(",", ":")) + "\n")

def write_out(data):
    if isinstance(data, str):
        data = data.encode("utf-8")
    os.write(1, data)

def success(value=None):
    return json.dumps({"v": 2, "ok": True, "result": {"value": value}}, separators=(",", ":")) + "\n"

def typed_error():
    return json.dumps({"v": 2, "ok": False, "error": {"code": "typed_error", "message": "bounded"}}, separators=(",", ":")) + "\n"

if case == "success":
    write_out(success({"echo": "ok"}))
elif case == "typed_error":
    write_out(typed_error())
    sys.exit(3)
elif case == "malformed":
    write_out("not json\n")
elif case == "extra_frame":
    write_out(success(None) + success(None))
elif case == "exceed_stdout":
    write_out("x" * 70000)
elif case == "exit2":
    sys.exit(2)
elif case == "timeout":
    time.sleep(30)
elif case == "signal":
    os.kill(os.getpid(), signal.SIGTERM)
elif case == "cleanup_child":
    child = subprocess.Popen(
        [sys.executable, "-c", "import time; time.sleep(30)"],
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    pid_path = input_value.get("pid_path")
    if pid_path:
        with open(pid_path, "w", encoding="utf-8") as stream:
            stream.write(str(child.pid))
    write_out(success({"child": child.pid}))
else:
    write_out("unknown case\n")
"""

POLICY = "a" * 64


def _gc06_probe_source() -> bytes:
    return b'import sys\nsys.stdin.buffer.read()\nsys.stdout.write("{\\"v\\":2,\\"ok\\":true,\\"result\\":{\\"value\\":null}}\\n")\n'


def gc06_fd_capable_python() -> str:
    wire = json.dumps({
        "args": {"input": {"case": "success"}}, "operation": "invoke",
        "reservation": "v25:probe:1", "tool": "gc06.probe", "v": 2,
    }, sort_keys=True, separators=(",", ":")).encode() + b"\n"
    for candidate in ("/opt/homebrew/bin/python3", "/usr/local/bin/python3", "/usr/bin/python3"):
        path = Path(candidate)
        if not path.exists():
            continue
        resolved = str(path.resolve())
        with tempfile.TemporaryFile() as private:
            private.write(_gc06_probe_source())
            private.flush()
            os.lseek(private.fileno(), 0, os.SEEK_SET)
            os.set_inheritable(private.fileno(), True)
            try:
                completed = subprocess.run(
                    [resolved, f"/dev/fd/{private.fileno()}"], input=wire,
                    stdout=subprocess.PIPE, stderr=subprocess.PIPE, close_fds=False, timeout=3,
                )
            except (OSError, subprocess.SubprocessError):
                continue
        if completed.returncode == 0 and completed.stdout.startswith(b'{"v":2,"ok":true'):
            return resolved
    raise AssertionError("no python3 interpreter can execute the verified private-fd script bytes")


def _read_gc06_evidence(evidence_dir: str) -> dict:
    files = sorted(path for path in Path(evidence_dir).iterdir()
                   if not path.name.startswith("tool-result-"))
    check(len(files) == 1, f"exactly one GC-06 evidence file must exist in {evidence_dir}")
    evidence = json.loads(files[0].read_text())
    check("stdout" not in evidence and "result" not in evidence and "response" not in evidence,
          "public process evidence must never carry stdout or response body material")
    return evidence


def run_gc06_native_process_lane() -> None:
    """Owner-entry proof that a real child process replaces the fixture only when invited."""
    registry = migrations._load_step_registry(profile="g3")
    native.build(with_custody=True)
    interpreter = gc06_fd_capable_python()
    with migrations.ScratchCluster.create(str(uuid.uuid4()), "g3-process-wire") as cluster:
        boot = cluster.connect()
        try:
            migrations._apply_registered_steps(boot, registry)
            login = "v29p_wire" + uuid.uuid4().hex[:8]
            with boot.cursor() as cursor:
                cursor.execute(
                    "CREATE ROLE " + login + " LOGIN INHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS")
                cursor.execute("GRANT v29_exec_owner TO " + login)
                cursor.execute(
                    "INSERT INTO v29_cordis.compensation_policies "
                    "(compensation_policy_id, policy_version, template, template_canonical_bytes, "
                    " unknown_safe, approval_required, created_by) "
                    "VALUES (%s, 'g3', '{}'::jsonb, convert_to('{}', 'UTF8'), true, false, 'seed')",
                    (POLICY,))
            boot.commit()
        finally:
            boot.close()

        conn = cluster.connect(login=login)
        owner = "owner-process-wire"
        fence = "fence-process-wire"
        with conn.cursor() as cursor:
            cursor.execute(
                "INSERT INTO v29_exec.owner_incarnations "
                "(owner_id, fence, owner_generation, activated_at_ms, admit_after_ms, "
                " max_action_deadline_ms, cleanup_margin_ms) VALUES (%s,%s,1,0,0,60000,1000)",
                (owner, fence))
        conn.commit()

        with tempfile.TemporaryDirectory(prefix="g3-gc06-") as temp_base:
            root = str(Path(temp_base, "root").resolve())
            os.mkdir(root, 0o700)
            artifact = os.path.join(root, "gc06_tool.py")
            Path(artifact).write_text(GC06_CHILD_SCRIPT)
            os.chmod(artifact, 0o600)
            artifact_bytes = Path(artifact).read_bytes()
            count_path = os.path.join(root, "spawn-count.jsonl")
            evidence_parent = os.path.join(root, "evidence")
            os.mkdir(evidence_parent, 0o700)

            descriptor = process.make_process_descriptor(
                artifact_path=artifact, argv0=interpreter, cwd=root,
                approval_id="gc06-approval", tool="gc06.invoke",
                timeout_ms=250, max_action_deadline_ms=400, cleanup_margin_ms=300)
            roots = process.trusted_root_entries([root, str(Path(interpreter).parent)])

            def count() -> int:
                if not os.path.exists(count_path):
                    return 0
                return len(Path(count_path).read_text().splitlines())

            def execute_case(case: str, *, descriptor_override=None, invocation_mutator=None,
                             record_mutator=None, trusted_roots=None, lose_op=None,
                             extra_input=None, configure_transport=None):
                execution_id = "exec-gc06-" + case.replace("_", "-") + "-" + uuid.uuid4().hex[:8]
                input_value = {"case": case, "count_path": count_path}
                if extra_input:
                    input_value.update(extra_input)
                args = {"input": input_value}
                use_descriptor = descriptor_override or descriptor
                invocation = process.make_process_invocation(use_descriptor, args)
                record = native.make_record(execution_id, 1, "idem-" + execution_id, owner, fence)
                record = process.bind_process_record(record, use_descriptor, artifact_bytes, args)
                if invocation_mutator:
                    invocation_mutator(invocation)
                if record_mutator:
                    record_mutator(record)
                envelope = native.make_obligation_create_envelope(execution_id, POLICY)
                envelope = process.attach_process_invocation(envelope, invocation)
                evidence_dir = os.path.join(evidence_parent, execution_id)
                os.mkdir(evidence_dir, 0o700)
                transport = native.PermitAuthorityTransport(conn)
                if configure_transport is not None:
                    configure_transport(transport, evidence_dir)
                if lose_op is not None:
                    transport.lose_next_ack(lose_op)
                driver = native.NativeOwnerExecute(
                    transport, trusted_roots=process.trusted_root_entries([root, str(Path(interpreter).parent)])
                    if trusted_roots is None else trusted_roots)
                code, report = driver.execute(record, native.make_auth(owner, fence), evidence_dir, envelope)
                return {
                    "args": args, "code": code, "driver": driver, "envelope": envelope,
                    "evidence_dir": evidence_dir, "execution_id": execution_id,
                    "record": record, "report": report, "transport": transport,
                }

            def repeat_and_check_no_spawn(result: dict, expected_count: int, label: str,
                                          *, durable_tool_result: bool = False) -> None:
                code, repeat = result["driver"].execute(
                    result["record"], native.make_auth(owner, fence), result["evidence_dir"], result["envelope"])
                if durable_tool_result:
                    terminal = (repeat.get("stage") == "tool_result_recovery"
                                and repeat.get("reason") == "durable_tool_result_exists")
                else:
                    terminal = (repeat.get("stage") == "claim"
                                and repeat.get("reason") == "intent_already_exists")
                check(code == 1 and terminal
                      and repeat.get("action_attempted") is False and count() == expected_count,
                      f"{label}: replay/recovery must stop before another spawn: {code} {repeat}")

            # Positive real child execution: exactly one spawn, validated response digest,
            # process metadata in evidence, and no response body outside the private report.
            before = count()
            positive = execute_case("success")
            check(positive["code"] == 0 and positive["report"].get("stage") == "settled"
                  and positive["report"].get("outcome") == "responded_ok"
                  and positive["report"].get("action_attempted") is True and count() == before + 1,
                  f"GC-06 positive must settle after exactly one real child spawn: {positive['code']} {positive['report']}")
            evidence = _read_gc06_evidence(positive["evidence_dir"])
            check(evidence["observation"] == "responded" and evidence["exit_code"] == 0
                  and evidence["cleanup_status"] == "verified_clean"
                  and isinstance(evidence.get("response_digest"), str) and len(evidence["response_digest"]) == 64
                  and evidence.get("wire_sha256"),
                  f"positive process evidence must carry classification, metadata and digests: {evidence}")
            check(native.OP_TXN_OPEN in positive["transport"].calls,
                  "the real process action remains behind the actual IDLE gate")
            with conn.cursor() as cursor:
                cursor.execute(
                    "SELECT normalized_value::text, exact_response_bytes, response_digest, local_buffer_digest, "
                    "       promoted_from_buffer, settlement_state "
                    "FROM v29_exec.tool_result_records WHERE external_execution_id=%s AND attempt=1",
                    (positive["execution_id"],))
                positive_tool_row = cursor.fetchone()
            conn.rollback()
            expected_tool_body = {"kind": "tool_call", "result": {
                "output": {"echo": "ok"}, "status": "ok", "usage": None}}
            expected_tool_bytes = json.dumps(expected_tool_body, sort_keys=True, separators=(",", ":")).encode()
            positive_files = sorted(path for path in Path(positive["evidence_dir"]).iterdir()
                                    if path.name.startswith("tool-result-"))
            check(positive_tool_row is not None
                  and json.loads(positive_tool_row[0]) == expected_tool_body
                  and positive_tool_row[1] is None
                  and positive_tool_row[2] == evidence["response_digest"]
                  and len(positive_tool_row[3]) == 64
                  and positive_tool_row[4] is True
                  and positive_tool_row[5] == "settled"
                  and len(positive_files) == 1
                  and positive_tool_row[3] in positive_files[0].name,
                  f"positive ToolResultRecord is normalized, promoted and settled with digest-bound local bytes: {positive_tool_row}")
            check(hashlib.sha256(expected_tool_bytes).hexdigest() == positive_tool_row[2],
                  "the outcome response digest authenticates the exact canonical semantic body")
            repeat_and_check_no_spawn(positive, before + 1, "positive", durable_tool_result=True)
            first_env = json.loads(Path(count_path).read_text().splitlines()[0])
            check(first_env["path"] == process.FIXED_CHILD_PATH
                  and not any(key.startswith("PG") for key in first_env["keys"]),
                  f"child environment must be exact/scrubbed with fixed PATH: {first_env}")

            # Valid typed application error is a responded error, not Unknown.
            typed = execute_case("typed_error")
            check(typed["code"] == 0 and typed["report"].get("outcome") == "responded_error",
                  f"typed application error must settle as responded_error: {typed['code']} {typed['report']}")
            typed_evidence = _read_gc06_evidence(typed["evidence_dir"])
            check(typed_evidence["exit_code"] == 3 and typed_evidence["response_digest"],
                  f"typed error evidence must bind exit 3 and the validated frame digest: {typed_evidence}")
            with conn.cursor() as cursor:
                cursor.execute(
                    "SELECT normalized_value, exact_response_bytes, response_digest, settlement_state "
                    "FROM v29_exec.tool_result_records WHERE external_execution_id=%s AND attempt=1",
                    (typed["execution_id"],))
                typed_tool_row = cursor.fetchone()
            conn.rollback()
            typed_exact = bytes(typed_tool_row[1]) if typed_tool_row is not None and typed_tool_row[1] is not None else b""
            typed_body = json.loads(typed_exact.decode()) if typed_exact else None
            check(typed_tool_row is not None and typed_tool_row[0] is None
                  and typed_body == {"kind": "tool_call", "result": {
                      "output": {"error": {"code": "typed_error", "message": "bounded"}},
                      "status": "error", "usage": None}}
                  and typed_tool_row[2] == typed_evidence["response_digest"]
                  and typed_tool_row[3] == "settled",
                  f"typed error ToolResultRecord preserves exact semantic bytes and settles: {typed_tool_row}")

            # malformed frame, extra stdout frame, cap overflow, timeout, signal, and nonzero
            # without a valid frame are all SendUncertain but never rerun.
            uncertain_cases = {
                "malformed": ("bad_or_missing_frame", 0),
                "extra_frame": ("bad_or_missing_frame", 0),
                "exceed_stdout": ("stdout_limit_exceeded", 0),
                "timeout": ("timeout", None),
                "signal": ("signal", None),
                "exit2": ("bad_or_missing_frame", 2),
            }
            for case, (observation, exit_code) in uncertain_cases.items():
                before = count()
                result = execute_case(case)
                check(result["code"] == 0 and result["report"].get("outcome") == "send_uncertain"
                      and count() == before + 1,
                      f"{case} must be a single uncertain process send: {result['code']} {result['report']}")
                item = _read_gc06_evidence(result["evidence_dir"])
                check(item["observation"] == observation and item.get("response_digest") is None
                      and item.get("exit_code") == exit_code,
                      f"{case} evidence must preserve typed uncertainty without a response digest: {item}")
                repeat_and_check_no_spawn(result, before + 1, case)

            # A same-process-group descendant is killed/reaped as cleanup; a valid response
            # remains responded_ok only because cleanup verification is clean.
            pid_path = os.path.join(root, "cleanup-child.pid")
            cleanup = execute_case("cleanup_child", extra_input={"pid_path": pid_path})
            check(cleanup["code"] == 0 and cleanup["report"].get("outcome") == "responded_ok",
                  f"cleanup-positive lane must settle after verified cleanup: {cleanup['code']} {cleanup['report']}")
            child_pid = int(Path(pid_path).read_text())
            alive = True
            for _ in range(30):
                try:
                    os.kill(child_pid, 0)
                except OSError:
                    alive = False
                    break
                time.sleep(0.05)
            check(not alive, "same-group descendant must not survive verified process cleanup")
            cleanup_evidence = _read_gc06_evidence(cleanup["evidence_dir"])
            check(cleanup_evidence["cleanup_status"] == "verified_clean" and cleanup_evidence["manual_debt"] is False,
                  f"verified cleanup must leave no manual debt: {cleanup_evidence}")

            # Lost settle ACK after a real process action is Unknown after action; recovery
            # still cannot spawn the child again.
            before = count()
            unknown = execute_case("success", lose_op=native.OP_SETTLE)
            check(unknown["code"] == 3 and unknown["report"].get("stage") == "settle"
                  and unknown["report"].get("action_attempted") is True and count() == before + 1,
                  f"lost settle ACK must be reported after exactly one process action: {unknown['code']} {unknown['report']}")
            repeat_and_check_no_spawn(unknown, before + 1, "unknown-settlement", durable_tool_result=True)

            # Crash after the child response is durable but before op31 commits: recovery
            # promotes the guard-local bytes exactly once without a second child action.
            def rollback_outcome_commit(transport, _evidence_dir):
                def hook(op):
                    if op == native.OP_RECORD_OUTCOME:
                        return False
                    return None
                transport.before_commit_hook = hook
            before = count()
            missing_op31 = execute_case("success", configure_transport=rollback_outcome_commit)
            check(missing_op31["code"] == 3 and missing_op31["report"].get("stage") == "record_outcome"
                  and missing_op31["report"].get("reason") == "outcome_handoff_unvalidated"
                  and missing_op31["report"].get("action_attempted") is True and count() == before + 1,
                  f"pre-op31 crash must happen after exactly one child action: {missing_op31['code']} {missing_op31['report']}")
            missing_files = sorted(path for path in Path(missing_op31["evidence_dir"]).iterdir()
                                   if path.name.startswith("tool-result-"))
            with conn.cursor() as cursor:
                cursor.execute("SELECT count(*) FROM v29_exec.tool_result_records WHERE external_execution_id=%s",
                               (missing_op31["execution_id"],))
                missing_tool_count = cursor.fetchone()[0]
                cursor.execute("SELECT count(*) FROM v29_exec.outcome_receipts WHERE execution_id=%s",
                               (missing_op31["execution_id"],))
                missing_outcome_count = cursor.fetchone()[0]
                cursor.execute("SELECT count(*) FROM v29_exec.evidence_index WHERE execution_id=%s",
                               (missing_op31["execution_id"],))
                missing_evidence_count = cursor.fetchone()[0]
            conn.rollback()
            check(len(missing_files) == 1 and missing_tool_count == 0
                  and missing_outcome_count == 0 and missing_evidence_count == 0,
                  "pre-op31 crash leaves the local file durable and every PostgreSQL promotion row absent")
            startup_repeat = missing_op31["driver"].execute(
                missing_op31["record"], native.make_auth(owner, fence),
                missing_op31["evidence_dir"], missing_op31["envelope"])
            check(startup_repeat[0] == 1 and startup_repeat[1].get("stage") == "tool_result_recovery"
                  and startup_repeat[1].get("reason") == "durable_tool_result_exists"
                  and count() == before + 1,
                  f"startup detection must stop before spawn/recovery mutation: {startup_repeat}")
            promoted = missing_op31["driver"].recover(
                missing_op31["record"], native.make_auth(owner, fence),
                missing_op31["evidence_dir"], missing_op31["envelope"])
            check(promoted.get("status") == "Promoted" and promoted.get("durable") is True
                  and promoted.get("spawn_attempted") is False and count() == before + 1,
                  f"production recovery promotes without rerunning: {promoted}")
            with conn.cursor() as cursor:
                cursor.execute("SELECT count(*), max(settlement_state) FROM v29_exec.tool_result_records "
                               "WHERE external_execution_id=%s AND attempt=1",
                               (missing_op31["execution_id"],))
                promote_count, promote_state = cursor.fetchone()
            conn.rollback()
            check(promote_count == 1 and promote_state == "pending",
                  "pre-op31 recovery writes exactly one pending ToolResultRecord")
            promoted_again = missing_op31["driver"].recover(
                missing_op31["record"], native.make_auth(owner, fence),
                missing_op31["evidence_dir"], missing_op31["envelope"])
            with conn.cursor() as cursor:
                cursor.execute("SELECT count(*) FROM v29_exec.tool_result_records WHERE external_execution_id=%s",
                               (missing_op31["execution_id"],))
                promote_count_again = cursor.fetchone()[0]
            conn.rollback()
            check(promoted_again.get("status") == "Replay" and promote_count_again == 1
                  and count() == before + 1,
                  f"repeated pre-op31 recovery is exact replay without a second action: {promoted_again}")

            # The same crash window with corrupted bytes is quarantine/debt, never promotion.
            before_corrupt = count()
            corrupt_op31 = execute_case("success", configure_transport=rollback_outcome_commit)
            corrupt_files = sorted(path for path in Path(corrupt_op31["evidence_dir"]).iterdir()
                                   if path.name.startswith("tool-result-"))
            check(len(corrupt_files) == 1, "corrupt pre-op31 lane starts with one durable file")
            corrupt_files[0].write_bytes(b"corrupted-before-recovery\n")
            quarantined = corrupt_op31["driver"].recover(
                corrupt_op31["record"], native.make_auth(owner, fence),
                corrupt_op31["evidence_dir"], corrupt_op31["envelope"])
            with conn.cursor() as cursor:
                cursor.execute("SELECT count(*) FROM v29_exec.v25_residual_debts WHERE execution_id=%s "
                               "AND reason_code='tool_result_local_missing_or_corrupt'",
                               (corrupt_op31["execution_id"],))
                corrupt_debt_count = cursor.fetchone()[0]
                cursor.execute("SELECT count(*) FROM v29_exec.tool_result_records WHERE external_execution_id=%s",
                               (corrupt_op31["execution_id"],))
                corrupt_tool_count = cursor.fetchone()[0]
            conn.rollback()
            check(quarantined.get("status") == "Quarantined" and corrupt_debt_count == 1
                  and corrupt_tool_count == 0 and count() == before_corrupt + 1,
                  f"corrupt recovery input becomes quarantine/debt without promotion or respawn: {quarantined}")

            # Crash after op31 commits but before settle commits: the pending row and outcome
            # receipt are already durable. Production recovery finishes ordinary settlement once.
            def rollback_settle_commit(transport, _evidence_dir):
                def hook(op):
                    if op == native.OP_SETTLE:
                        return False
                    return None
                transport.before_commit_hook = hook
            before = count()
            missing_settle = execute_case("success", configure_transport=rollback_settle_commit)
            check(missing_settle["code"] == 3 and missing_settle["report"].get("stage") == "settle"
                  and missing_settle["report"].get("reason") == "pre_commit_fault"
                  and missing_settle["report"].get("action_attempted") is True and count() == before + 1,
                  f"pre-settle crash must follow exactly one child action: {missing_settle['code']} {missing_settle['report']}")
            with conn.cursor() as cursor:
                cursor.execute("SELECT settlement_state FROM v29_exec.tool_result_records "
                               "WHERE external_execution_id=%s AND attempt=1",
                               (missing_settle["execution_id"],))
                missing_settle_tool_state = cursor.fetchone()[0]
                cursor.execute("SELECT count(*) FROM v29_exec.outcome_receipts WHERE execution_id=%s",
                               (missing_settle["execution_id"],))
                outcome_before_recovery = cursor.fetchone()[0]
                cursor.execute("SELECT count(*) FROM v29_exec.settle_receipts WHERE execution_id=%s",
                               (missing_settle["execution_id"],))
                settle_before_recovery = cursor.fetchone()[0]
                cursor.execute("SELECT core_state FROM v29_exec.execution_records WHERE execution_id=%s",
                               (missing_settle["execution_id"],))
                core_before_recovery = cursor.fetchone()[0]
            conn.rollback()
            check(missing_settle_tool_state == "pending" and outcome_before_recovery == 1
                  and settle_before_recovery == 0 and core_before_recovery == "RECEIPTED",
                  "post-op31/pre-settle crash leaves exactly the pending outcome lifecycle")
            settled_recovery = missing_settle["driver"].recover(
                missing_settle["record"], native.make_auth(owner, fence),
                missing_settle["evidence_dir"], missing_settle["envelope"])
            with conn.cursor() as cursor:
                cursor.execute("SELECT settlement_state FROM v29_exec.tool_result_records "
                               "WHERE external_execution_id=%s AND attempt=1",
                               (missing_settle["execution_id"],))
                settled_tool_state = cursor.fetchone()[0]
                cursor.execute("SELECT count(*) FROM v29_exec.settle_receipts WHERE execution_id=%s",
                               (missing_settle["execution_id"],))
                settle_after_recovery = cursor.fetchone()[0]
                cursor.execute("SELECT core_state FROM v29_exec.execution_records WHERE execution_id=%s",
                               (missing_settle["execution_id"],))
                core_after_recovery = cursor.fetchone()[0]
            conn.rollback()
            check(settled_recovery.get("status") == "Settled" and settled_tool_state == "settled"
                  and settle_after_recovery == 1 and core_after_recovery == "SETTLED"
                  and count() == before + 1,
                  f"post-op31 recovery finishes settlement without rerunning: {settled_recovery}")

            # Corruption in the committed-op31/pre-settle window is caught outside the
            # database transaction.  The execution remains receipted/pending rather than
            # becoming a false settled success; after exact bytes are restored, crash
            # recovery finishes settlement without another child spawn.
            original_exact = {}
            before = count()
            def corrupt_after_outcome_commit(transport, evidence_dir):
                def hook(op):
                    if op != native.OP_RECORD_OUTCOME:
                        return
                    files = sorted(path for path in Path(evidence_dir).iterdir()
                                   if path.name.startswith("tool-result-"))
                    check(len(files) == 1, "op31 commit must follow exactly one durable tool-result file")
                    original_exact["payload"] = files[0].read_bytes()
                    original_exact["path"] = files[0]
                    files[0].write_bytes(b"corrupted-after-op31\n")
                transport.after_commit_hook = hook
            corrupt_window = execute_case(
                "success", configure_transport=corrupt_after_outcome_commit)
            check(corrupt_window["code"] == 3
                  and corrupt_window["report"].get("stage") == "tool_result_validation"
                  and corrupt_window["report"].get("reason") == "tool_result_corrupt"
                  and corrupt_window["report"].get("action_attempted") is True
                  and count() == before + 1,
                  f"op31/settle-window corruption must fail before settled success: {corrupt_window['code']} {corrupt_window['report']}")
            with conn.cursor() as cursor:
                cursor.execute(
                    "SELECT settlement_state, effect_id::text FROM v29_exec.tool_result_records "
                    "WHERE external_execution_id=%s AND attempt=1", (corrupt_window["execution_id"],))
                corrupt_tool_row = cursor.fetchone()
                cursor.execute("SELECT count(*) FROM v29_exec.settle_receipts WHERE execution_id=%s",
                               (corrupt_window["execution_id"],))
                corrupt_settle_count = cursor.fetchone()[0]
                cursor.execute("SELECT core_state FROM v29_exec.execution_records WHERE execution_id=%s",
                               (corrupt_window["execution_id"],))
                corrupt_core_state = cursor.fetchone()[0]
            conn.rollback()
            check(corrupt_tool_row is not None and corrupt_tool_row[0] == "pending"
                  and corrupt_settle_count == 0 and corrupt_core_state == "RECEIPTED",
                  "pre-settle corruption leaves the committed outcome receipt pending, never settled")
            repeat = corrupt_window["driver"].execute(
                corrupt_window["record"], native.make_auth(owner, fence),
                corrupt_window["evidence_dir"], corrupt_window["envelope"])
            check(repeat[0] == 1 and repeat[1].get("stage") == "tool_result_recovery"
                  and repeat[1].get("reason") == "durable_tool_result_corrupt"
                  and count() == before + 1,
                  f"corrupt durable bytes must close startup recovery without respawn: {repeat}")
            original_exact["path"].write_bytes(original_exact["payload"])
            recovered_window = corrupt_window["driver"].recover(
                corrupt_window["record"], native.make_auth(owner, fence),
                corrupt_window["evidence_dir"], corrupt_window["envelope"])
            check(recovered_window["status"] == "Settled" and count() == before + 1,
                  f"exact local bytes finish post-op31 settlement without rerunning: {recovered_window}")
            with conn.cursor() as cursor:
                cursor.execute(
                    "SELECT settlement_state FROM v29_exec.tool_result_records WHERE external_execution_id=%s",
                    (corrupt_window["execution_id"],))
                recovered_state = cursor.fetchone()[0]
            conn.rollback()
            check(recovered_state == "settled", "recovery-settled ToolResultRecord is durable")

            # A non-executable runtime reaches spawn but the target never starts: typed
            # known-not-sent, local evidence only, no outcome publication, no second spawn.
            dummy = os.path.join(root, "not-a-runtime")
            Path(dummy).write_text("not executable\n")
            os.chmod(dummy, 0o600)
            dead_descriptor = process.make_process_descriptor(
                artifact_path=artifact, argv0=dummy, cwd=root,
                approval_id="gc06-approval-dead", tool="gc06.invoke",
                timeout_ms=250, max_action_deadline_ms=400, cleanup_margin_ms=300)
            before = count()
            not_started = execute_case("success", descriptor_override=dead_descriptor)
            check(not_started["code"] == 1 and not_started["report"].get("stage") == "process_action"
                  and not_started["report"].get("reason") == "spawn_not_started"
                  and not_started["report"].get("action_attempted") is False and count() == before,
                  f"spawn-not-started must fail closed with zero external IO: {not_started['code']} {not_started['report']}")
            repeat_and_check_no_spawn(not_started, before, "spawn-not-started")

            # Descriptor/args/input binding failures are preparation-time typed refusals.
            def break_args(invocation):
                invocation["args"] = {}
            bad_args = execute_case("success", invocation_mutator=break_args)
            check(bad_args["code"] == 1 and bad_args["report"].get("stage") == "process_invocation"
                  and bad_args["report"].get("reason") in {"args_schema_violation", "process_input_not_object"},
                  f"malformed args must fail before ledger/action: {bad_args['code']} {bad_args['report']}")

            def break_input_digest(record):
                record["input_bytes_sha256"] = "0" * 64
            bad_digest = execute_case("success", record_mutator=break_input_digest)
            check(bad_digest["code"] == 1 and bad_digest["report"].get("reason") == "invoke_frame_digest_mismatch",
                  f"input frame digest mismatch must fail before action: {bad_digest['code']} {bad_digest['report']}")

            def break_descriptor(invocation):
                del invocation["descriptor"]["profile"]
            malformed_descriptor = execute_case("success", invocation_mutator=break_descriptor)
            check(malformed_descriptor["code"] == 1
                  and malformed_descriptor["report"].get("reason") == "malformed_descriptor",
                  f"malformed descriptor must fail before ledger/action: {malformed_descriptor['code']} {malformed_descriptor['report']}")

            def break_descriptor_digest(record):
                record["artifact_ref"]["descriptor_digest"] = "0" * 64
            bad_descriptor_digest = execute_case("success", record_mutator=break_descriptor_digest)
            check(bad_descriptor_digest["code"] == 1
                  and bad_descriptor_digest["report"].get("reason") == "descriptor_digest_mismatch",
                  f"descriptor digest mismatch must fail before action: {bad_descriptor_digest['code']} {bad_descriptor_digest['report']}")

            no_roots = execute_case("success", trusted_roots=[])
            check(no_roots["code"] == 1 and no_roots["report"].get("reason") == "trusted_roots_missing",
                  f"process invocation without trusted roots must fail closed: {no_roots['code']} {no_roots['report']}")

            # Artifact bytes tampered after approval are verified before spawn and become
            # known-not-sent rather than executing attacker bytes.
            tampered = os.path.join(root, "tampered.py")
            Path(tampered).write_text(GC06_CHILD_SCRIPT + "\n# attacker mutation\n")
            os.chmod(tampered, 0o600)
            tampered_descriptor = dict(descriptor)
            tampered_descriptor["artifact_path"] = str(Path(tampered).resolve())
            before = count()
            tamper = execute_case("success", descriptor_override=tampered_descriptor)
            check(tamper["code"] == 1 and tamper["report"].get("stage") == "process_action"
                  and tamper["report"].get("reason") == "pre_spawn_invalid" and count() == before,
                  f"artifact digest tamper must stop before spawn: {tamper['code']} {tamper['report']}")

            # Trusted-root admission negatives: wrong owner, writable artifact, symlinked
            # artifact path, and cwd escape all fail before external IO.
            wrong_roots = [(root, os.getuid() + 1), (str(Path(interpreter).parent), int(Path(interpreter).stat().st_uid))]
            wrong_owner = execute_case("success", trusted_roots=wrong_roots)
            check(wrong_owner["code"] == 1 and wrong_owner["report"].get("stage") == "process_security"
                  and wrong_owner["report"].get("reason") == "trusted_root_invalid",
                  f"wrong trusted-root owner must fail closed: {wrong_owner['code']} {wrong_owner['report']}")

            writable = os.path.join(root, "writable-tool.py")
            Path(writable).write_bytes(artifact_bytes)
            os.chmod(writable, 0o666)
            writable_descriptor = dict(descriptor)
            writable_descriptor["artifact_path"] = str(Path(writable).resolve())
            writable_result = execute_case("success", descriptor_override=writable_descriptor)
            check(writable_result["code"] == 1 and writable_result["report"].get("reason") == "artifact_not_admitted"
                  and writable_result["report"].get("detail") == "writable_by_group_or_world",
                  f"writable artifact must fail admission: {writable_result['code']} {writable_result['report']}")

            link = os.path.join(root, "linked-tool.py")
            os.symlink(artifact, link)
            link_descriptor = dict(descriptor)
            link_descriptor["artifact_path"] = link
            link_result = execute_case("success", descriptor_override=link_descriptor)
            check(link_result["code"] == 1 and link_result["report"].get("reason") == "artifact_not_admitted"
                  and link_result["report"].get("detail") == "symlink_component",
                  f"symlinked artifact path must fail strict admission: {link_result['code']} {link_result['report']}")

            outside = str(Path(temp_base, "outside-cwd").resolve())
            os.mkdir(outside, 0o700)
            outside_descriptor = dict(descriptor)
            outside_descriptor["cwd"] = outside
            outside_result = execute_case("success", descriptor_override=outside_descriptor)
            check(outside_result["code"] == 1 and outside_result["report"].get("reason") == "cwd_not_admitted"
                  and outside_result["report"].get("detail") == "escape",
                  f"cwd outside trusted roots must fail admission: {outside_result['code']} {outside_result['report']}")

            # Shell interpreters are forbidden at preparation time even if otherwise binding.
            shell_descriptor = dict(descriptor)
            shell_descriptor["argv0"] = "/bin/sh"
            shell_result = execute_case("success", descriptor_override=shell_descriptor)
            check(shell_result["code"] == 1 and shell_result["report"].get("reason") == "shell_interpreter_forbidden",
                  f"shell interpreter must fail closed before action: {shell_result['code']} {shell_result['report']}")

        conn.close()



def main() -> int:
    global CASES
    CASES = 0
    uid = os.getuid()

    with tempfile.TemporaryDirectory(prefix="g3-wire-") as base:
        root = os.path.join(base, "root")
        os.mkdir(root, 0o700)
        outside = os.path.join(base, "outside")
        os.mkdir(outside, 0o700)

        script = os.path.join(root, "echo.sh")
        Path(script).write_text("#!/bin/sh\nprintf 'wire-ok'\n")
        os.chmod(script, 0o700)

        outside_script = os.path.join(outside, "echo.sh")
        Path(outside_script).write_text("#!/bin/sh\nprintf 'should-not-run'\n")
        os.chmod(outside_script, 0o700)

        roots = TrustedRoots.from_paths([root], uid)

        # 1. An admitted script runs and produces its result.
        check(admit(script, roots).admitted, "the script is admitted")
        completed = subprocess.run(["/bin/sh", script], capture_output=True, text=True, timeout=30)
        check(completed.returncode == 0, f"the admitted script runs, saw {completed.returncode}")
        check(completed.stdout == "wire-ok", f"the script produced its result, saw {completed.stdout!r}")

        # 2. A script outside the root is refused before anything executes.
        decision = admit(outside_script, roots)
        check(decision.refused, "a script outside the root is refused")
        check(decision.code == "escape", f"the refusal names the escape, saw {decision.code}")

        # 3. The result flows into the buffer, is promoted once and recovers.
        buffer = ToolResultBuffer()
        buffer.buffer("exec-wire", 1, completed.stdout.encode())
        with EvidenceStore(os.path.join(base, "ev")) as store:
            check(buffer.promote_to_evidence(store, "exec-wire", 1) == "promoted",
                  "the tool result is promoted to durable evidence")
            check(Path(base, "ev", "exec-wire_1").read_bytes() == b"wire-ok",
                  "the durable evidence carries the tool result")
            check(buffer.promote_to_evidence(store, "exec-wire", 1) == "already_promoted",
                  "a second promotion is refused")
        check(buffer.recover("exec-wire", 1) == b"wire-ok", "the result is recoverable after promotion")

        # 4. Recovery does not re-run the tool: the buffered payload is authoritative
        #    even when the script has since changed on disk.
        Path(script).write_text("#!/bin/sh\nprintf 'changed'\n")
        os.chmod(script, 0o700)
        check(buffer.recover("exec-wire", 1) == b"wire-ok",
              "recovery returns the buffered result, not a re-run")

        # 5. A refused script never produces a buffer entry.
        check(buffer.recover("exec-refused", 1) is None, "a refused script leaves no result")

    run_gc06_native_process_lane()

    print(f"[passed] v29 g3 process wire; cases={CASES}; stage=G3-S7")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
