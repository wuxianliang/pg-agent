#!/usr/bin/python3
# v25-process-invoke-v1 fixture backend. Offline only; no network/database/provider access.
import json
import os
import signal
import subprocess
import sys
import time


def write_out(data):
    if isinstance(data, str):
        data = data.encode("utf-8")
    os.write(1, data)


def write_err(data):
    if isinstance(data, str):
        data = data.encode("utf-8")
    os.write(2, data)


def frame_success(value=None, meta=None, lf=True):
    result = {"value": value}
    if meta is not None:
        result["meta"] = meta
    data = json.dumps({"v": 2, "ok": True, "result": result}, separators=(",", ":"), ensure_ascii=False)
    return data + ("\n" if lf else "")


def frame_error(message="bounded", code="typed_error", lf=True):
    data = json.dumps({"v": 2, "ok": False, "error": {"code": code, "message": message}}, separators=(",", ":"))
    return data + ("\n" if lf else "")


def nested(depth):
    value = None
    for _ in range(depth):
        value = [value]
    return value


def main():
    raw = sys.stdin.buffer.read()
    try:
        request = json.loads(raw.decode("utf-8"))
        input_value = request.get("args", {}).get("input", {})
    except Exception:
        input_value = {}
    if not isinstance(input_value, dict):
        input_value = {}
    case = input_value.get("case", "success")
    params = input_value.get("params", {})
    if not isinstance(params, dict):
        params = {}

    if case == "success":
        write_err("x" * int(params.get("stderr_bytes", 0)))
        write_out(frame_success(params.get("value"), params.get("meta", "missing") if "meta" in params else None))
        return 0
    if case == "typed_error":
        write_err("x" * int(params.get("stderr_bytes", 0)))
        write_out(frame_error())
        return 3
    if case == "meta_wall":
        write_out(frame_success(None, {"wall_ms": int(params.get("wall_ms", 1))}))
        return 0
    if case == "meta_unknown":
        write_out(frame_success(None, {"wall_ms": 1, "extra": 1}))
        return 0
    if case == "meta_nonobject":
        write_out('{"v":2,"ok":true,"result":{"value":null,"meta":1}}\n')
        return 0
    if case == "meta_negative":
        write_out(frame_success(None, {"wall_ms": -1}))
        return 0
    if case == "meta_float":
        write_out('{"v":2,"ok":true,"result":{"value":null,"meta":{"wall_ms":1.0}}}\n')
        return 0

    if case == "eof":
        return 0
    if case == "half_frame":
        write_out('{"v":2,"ok":true')
        return 0
    if case == "omit_lf":
        write_out(frame_success(None, lf=False))
        return 0
    if case == "extra_frame":
        write_out(frame_success(None) + frame_success(None))
        return 0
    if case == "extra_blank":
        write_out(frame_success(None) + "\n")
        return 0
    if case == "bad_utf8":
        write_out(b"\xff\n")
        return 0
    if case == "bom":
        write_out(b"\xef\xbb\xbf" + frame_success(None).encode("utf-8"))
        return 0
    if case == "malformed_json":
        write_out("not json\n")
        return 0
    if case == "non_object":
        write_out("[]\n")
        return 0
    if case == "wrong_v":
        write_out('{"v":3,"ok":true,"result":{"value":null}}\n')
        return 0
    if case == "ok_nonbool":
        write_out('{"v":2,"ok":"true","result":{"value":null}}\n')
        return 0
    if case == "top_mismatch":
        write_out('{"v":2,"ok":true,"result":{"value":null},"extra":1}\n')
        return 0
    if case == "duplicate_key":
        write_out('{"v":2,"v":2,"ok":true,"result":{"value":null}}\n')
        return 0
    if case == "float":
        write_out('{"v":2,"ok":true,"result":{"value":1.0}}\n')
        return 0
    if case == "unsafe_integer":
        write_out('{"v":2,"ok":true,"result":{"value":9007199254740992}}\n')
        return 0
    if case == "negative_zero":
        write_out('{"v":2,"ok":true,"result":{"value":-0}}\n')
        return 0
    if case == "nan":
        write_out('{"v":2,"ok":true,"result":{"value":NaN}}\n')
        return 0
    if case == "infinity":
        write_out('{"v":2,"ok":true,"result":{"value":Infinity}}\n')
        return 0
    if case == "lone_surrogate":
        write_out(b'{"v":2,"ok":true,"result":{"value":"\\ud800"}}\n')
        return 0
    if case == "exceed_depth":
        write_out(json.dumps({"v": 2, "ok": True, "result": {"value": nested(70)}}, separators=(",", ":")) + "\n")
        return 0
    if case == "exceed_object_keys":
        obj = {("k%d" % i): i for i in range(1025)}
        write_out(json.dumps({"v": 2, "ok": True, "result": {"value": obj}}, separators=(",", ":")) + "\n")
        return 0
    if case == "exceed_total_keys":
        arr = [{("k%d" % i): i for i in range(70)} for _ in range(70)]
        write_out(json.dumps({"v": 2, "ok": True, "result": {"value": arr}}, separators=(",", ":")) + "\n")
        return 0
    if case == "exceed_stdout":
        write_out("x" * 70000)
        return 0

    if case == "exceed_stderr":
        write_err("x" * 20000)
        write_out(frame_success(None))
        return 0
    if case == "stderr_error":
        write_err("x" * 20000)
        write_out(frame_error())
        return 3
    if case == "exit_1":
        write_out(frame_success(None))
        return 1
    if case == "exit_2":
        return 2
    if case == "signal":
        os.kill(os.getpid(), signal.SIGTERM)
        return 0
    if case == "timeout":
        time.sleep(30)
        return 0
    if case == "hold_pipe_open":
        child = """
import time
time.sleep(2)
"""
        subprocess.Popen([sys.executable, "-c", child], stdin=subprocess.DEVNULL, close_fds=False)
        write_out(frame_success(None))
        return 0
    if case == "cleanup_fail":
        child = """
import time
time.sleep(1)
"""
        subprocess.Popen(
            [sys.executable, "-c", child],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        write_out(frame_success(None))
        return 0
    if case == "survive_process_group":
        child = """
import time
time.sleep(10)
"""
        proc = subprocess.Popen(
            [sys.executable, "-c", child],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        write_out(frame_success({
            "parent_pid": os.getpid(),
            "parent_pgid": os.getpgrp(),
            "surviving_child_pid": proc.pid,
            "surviving_child_pgid": os.getpgid(proc.pid),
        }))
        return 0
    if case == "probe_ids":
        write_out(frame_success({"pgid_is_pid": os.getpid() == os.getpgrp(), "pid": os.getpid(), "pgid": os.getpgrp()}))
        return 0
    if case == "probe_fd":
        probe = int(os.environ.get("PROBE_FD", "-1"))
        exists = False
        if probe >= 0:
            try:
                os.fstat(probe)
                exists = True
            except OSError:
                exists = False
        write_out(frame_success({"inherited_probe_fd": exists}))
        return 0
    if case == "probe_env":
        forbidden = [key for key in os.environ if key.startswith("PG") or "KEY" in key or "TOKEN" in key or "SECRET" in key]
        write_out(frame_success({"forbidden_present": forbidden, "cwd": os.getcwd()}))
        return 0

    write_out(frame_error("unknown fixture case", "typed_error"))
    return 3


if __name__ == "__main__":
    sys.exit(main())
