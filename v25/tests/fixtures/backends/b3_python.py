import json
import socket
import sys


def response(operation, tool):
    result = {
        "prepare": {"prepared": True},
        "invoke": {"value": {"text": "invoke:" + str(tool), "truncated": False, "spill_path": ""}, "meta": {}},
        "release": {"released": True},
        "inspect": {"observed": "known"},
    }[operation]
    return json.dumps({"ok": True, "v": 2, "result": result}, sort_keys=True,
                      separators=(",", ":"), ensure_ascii=False) + "\n"


def main():
    if len(sys.argv) > 2 and sys.argv[1] == "--guard-probe":
        if sys.argv[2] == "inet":
            sock = socket.socket()
            sock.settimeout(3)
            try:
                sock.connect(("127.0.0.1", int(sys.argv[3])))
            except PermissionError:
                print("inet_denied")
                return 0
            raise SystemExit(9)
        sock = socket.socket(socket.AF_UNIX)
        sock.settimeout(3)
        sock.connect(sys.argv[3])
        sock.sendall(b"ping")
        assert sock.recv(4) == b"ping"
        print("unix_allowed")
        return 0
    request = json.loads(sys.stdin.readline())
    tool = request.get("tool")
    sys.stdout.write(response(request["operation"], tool))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
