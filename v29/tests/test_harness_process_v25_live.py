#!/usr/bin/env python3
"""H4-06 live gate: harness frame through NativeOwnerExecute (disposable PG)."""
from __future__ import annotations

import base64
import hashlib
import json
import os
import sys
import tempfile
import traceback
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import v29.migrations as migrations  # noqa: E402
sys.path.insert(0, str(ROOT / "v29" / "tests"))
from test_g3_process_wire import gc06_fd_capable_python  # noqa: E402
from v29.exec import native, process  # noqa: E402
from v29.runtime.harness_process import HarnessProcessAdapter, ProcessProfileV1  # noqa: E402

CASES = 0
FAILS = 0
DIGEST = "e" * 64
POLICY = "ab" * 32

WRAPPER = r'''
import base64, json, sys
raw = sys.stdin.buffer.read()
req = json.loads(raw)
frame = base64.b64decode(req["args"]["input"]["frame_b64"])
doc = json.loads(frame)
payload = base64.b64decode(doc["input_b64"])
resp = {"v": 1, "status": "ok",
        "output_b64": base64.b64encode(payload).decode(),
        "stderr_b64": "", "exit_code": 0}
line = json.dumps(resp, sort_keys=True, separators=(",", ":"))
wrapped = {"v": 2, "ok": True,
           "result": {"value": {"frame_b64": base64.b64encode(line.encode()).decode()}}}
sys.stdout.write(json.dumps(wrapped, separators=(",", ":")) + "\n")
'''


def check(condition: bool, name: str) -> None:
    global CASES, FAILS
    CASES += 1
    if not condition:
        FAILS += 1
        print(f"FAIL {name}")


def main() -> int:
    native.build(with_custody=True)
    registry = migrations._load_step_registry(profile="g3")
    with migrations.ScratchCluster.create(str(uuid.uuid4()), "h4-v25-live") as cluster:
        boot = cluster.connect()
        try:
            migrations._apply_registered_steps(boot, registry)
            login = "v29h4_" + uuid.uuid4().hex[:8]
            with boot.cursor() as cursor:
                cursor.execute("CREATE ROLE " + login + " LOGIN INHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS")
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
        owner = "owner-h4-v25"
        fence = "fence-h4-v25"
        with conn.cursor() as cursor:
            cursor.execute(
                "INSERT INTO v29_exec.owner_incarnations "
                "(owner_id, fence, owner_generation, activated_at_ms, admit_after_ms, "
                " max_action_deadline_ms, cleanup_margin_ms) VALUES (%s,%s,1,0,0,60000,1000)",
                (owner, fence))
        conn.commit()

        with tempfile.TemporaryDirectory(prefix="h4-v25-") as base:
            root = str(Path(base, "root").resolve())
            os.mkdir(root, 0o700)
            script = Path(root, "wrapper.py")
            script.write_text(WRAPPER)
            os.chmod(script, 0o600)
            artifact_bytes = script.read_bytes()
            interpreter = gc06_fd_capable_python()
            evidence_parent = Path(root, "evidence")
            evidence_parent.mkdir(mode=0o700)

            descriptor = process.make_process_descriptor(
                artifact_path=str(script), argv0=interpreter, cwd=root,
                approval_id="h4-approval", tool="h4.invoke",
                timeout_ms=2000, max_action_deadline_ms=3000, cleanup_margin_ms=400)
            roots = process.trusted_root_entries([root, str(Path(interpreter).parent)])

            def owner_execute(frame: bytes, timeout_ms: int) -> bytes:
                execution_id = "h4-" + uuid.uuid4().hex[:10]
                args = {"input": {"frame_b64": base64.b64encode(frame).decode()}}
                invocation = process.make_process_invocation(descriptor, args)
                record = native.make_record(execution_id, 1, "idem-" + execution_id, owner, fence)
                record = process.bind_process_record(record, descriptor, artifact_bytes, args)
                envelope = native.make_obligation_create_envelope(execution_id, POLICY)
                envelope = process.attach_process_invocation(envelope, invocation)
                evidence_dir = str(evidence_parent / execution_id)
                os.mkdir(evidence_dir, 0o700)
                transport = native.PermitAuthorityTransport(conn)
                driver = native.NativeOwnerExecute(transport, trusted_roots=roots)
                code, report = driver.execute(record, native.make_auth(owner, fence), evidence_dir, envelope)
                if code != 0:
                    return json.dumps({"v": 1, "status": "timeout", "output_b64": "",
                                       "stderr_b64": "", "exit_code": None},
                                      sort_keys=True, separators=(",", ":")).encode() + b"\n"
                with conn.cursor() as cursor:
                    cursor.execute(
                        "SELECT normalized_value::text FROM v29_exec.tool_result_records "
                        "WHERE external_execution_id=%s AND attempt=1", (execution_id,))
                    row = cursor.fetchone()
                conn.rollback()
                if row is None:
                    return json.dumps({"v": 1, "status": "timeout", "output_b64": "",
                                       "stderr_b64": "", "exit_code": None},
                                      sort_keys=True, separators=(",", ":")).encode() + b"\n"
                document = json.loads(row[0])
                encoded = document["result"]["output"]["frame_b64"]
                return base64.b64decode(encoded)

            profile = ProcessProfileV1(
                artifact_path=str(script), cwd=root, argv=(interpreter, str(script)),
                timeout_ms=2000, runtime_digest=process.process_runtime_digest(interpreter),
                descriptor_digest=process.process_descriptor_digest(descriptor))
            adapter = HarnessProcessAdapter(profile, invoker=owner_execute)
            result = adapter.send("h4", b"hello-v25")
            check(result.disposition == "responded_ok", "owner->adapter ok")
            check(result.value == b"hello-v25", "payload round-trip through owner")

        conn.close()
    print(f"PASS: {CASES} cases" if not FAILS else f"FAIL: {FAILS}/{CASES}")
    return 0 if not FAILS else 1


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except SystemExit:
        raise
    except Exception:
        traceback.print_exc()
        raise SystemExit(1)
