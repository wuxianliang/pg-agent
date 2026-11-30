"""v24 cogcode tool family: catalog, ABI frames, workspace boundary."""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[2]
for item in (str(ROOT), str(ROOT / "src"), str(ROOT / "cogcode" / "src")):
    if item not in sys.path:
        sys.path.insert(0, item)

from v24.ui import catalog  # noqa: E402

PLUGIN = Path(__file__).parent / "plugins" / "cogcode_tools.py"
FAILED: list[str] = []
CHECKS = 0


def check(condition, message="check failed"):
    global CHECKS
    if not condition:
        raise AssertionError(message)
    CHECKS += 1


def equal(actual, expected, message=""):
    if actual != expected:
        raise AssertionError(f"{message}: expected {expected!r}, got {actual!r}")
    check(True)


def case(name, fn):
    try:
        fn()
    except Exception as exc:  # noqa: BLE001
        FAILED.append(name)
        print(f"[FAIL] {name}: {type(exc).__name__}: {exc}")
    else:
        print(f"[ok] {name}")


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def frame(tool, args, operation="invoke", reservation="v24:invoke:test"):
    return {"v": 2, "operation": operation, "reservation": reservation,
            "args": args, **({"tool": tool} if tool else {})}


def invoke(frame_value, workspace: Path, context: Path | None = None):
    env = {key: os.environ[key] for key in ("PATH", "HOME", "LANG", "LC_ALL")
           if key in os.environ}
    env["V24_WORKSPACE_ROOT"] = str(workspace)
    if context is not None:
        env["V24_CONTEXT_ROOT"] = str(context)
    completed = subprocess.run(
        [sys.executable, str(PLUGIN), "serve"],
        input=(json.dumps(frame_value, ensure_ascii=False) + "\n").encode(),
        capture_output=True, cwd=str(PLUGIN.parent), env=env, timeout=30,
        check=False,
    )
    line = completed.stdout.decode().strip().splitlines()[-1]
    return completed.returncode, json.loads(line)


def value_of(payload):
    return json.loads(payload["result"]["value"]["text"])


def test_catalog():
    families = catalog.families("default", "cogcode")
    identities = {family.identity for family in families}
    check("v24.ui.cogcode_tools" in identities)
    plugin = next(family for family in families
                  if family.identity == "v24.ui.cogcode_tools")
    keys = {spec.key for spec in plugin.tools}
    equal(keys, {"cogcode_skeleton", "cogcode_analyze",
                 "cogcode_patch_check"})
    equal(len(catalog._TOOLSETS["read"]), 7)
    equal(len(catalog._TOOLSETS["write"]), 10)
    equal(len(catalog._TOOLSETS["exec"]), 11)
    equal(len(catalog._TOOLSETS["cogcode"]), 6)
    with tempfile.TemporaryDirectory() as temp:
        env = SimpleNamespace(workspace_root=Path(temp),
                              spill_root=Path(temp),
                              skills_root=Path(temp))
        approved = catalog.build_plugin(plugin, env)
        equal(len(approved.tools), 3)
        for tool in approved.tools:
            equal(tool.descriptor["v"], 2)
            check(tool.key.startswith("cogcode_"))


IR = {
    "schema_version": 1,
    "skeleton_key": "smoke",
    "modules": [{
        "module": "m",
        "path": "src/m.py",
        "stub_path": "skeleton/m.pyi",
        "symbols": [{
            "symbol_key": "m:f:function",
            "kind": "function",
            "qualname": "f",
            "params": [],
            "returns": "int",
        }],
    }],
}


def test_skeleton():
    with tempfile.TemporaryDirectory() as temp:
        code, payload = invoke(frame("cogcode_skeleton", {"ir": IR}),
                               Path(temp))
        equal(code, 0)
        check(payload["ok"])
        value = value_of(payload)
        equal(value["status"], "pass")
        check("def f() -> int:" in value["stubs"]["m"])
        expected = payload["result"]["value"]
        equal(set(expected), {"text", "truncated", "spill_path"})
        equal(expected["truncated"], False)
        equal(expected["spill_path"], "")
        # Single-module projection.
        code2, payload2 = invoke(frame("cogcode_skeleton",
                                       {"ir": IR, "module": "m"}), Path(temp))
        equal(code2, 0)
        check("def f() -> int:" in value_of(payload2)["stub"])
        # Invalid IR is a stable tool error.
        code3, payload3 = invoke(frame("cogcode_skeleton", {"ir": {"x": 1}}),
                                 Path(temp))
        equal(code3, 3)
        equal(payload3["error"]["code"], "invalid_arguments")


def test_analyze():
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        (root / "src").mkdir()
        (root / "src" / "m.py").write_text(
            "from __future__ import annotations\n\n"
            "def f(x: int) -> int:\n    return x + 1\n")
        code, payload = invoke(frame("cogcode_analyze", {"paths": ["src/m.py"]}),
                               root)
        equal(code, 0)
        value = value_of(payload)
        equal(value["mode"], "cpython_only")
        equal(value["files"][0]["status"], "parsed")
        keys = {item["semantic_key"] for item in value["entities"]}
        check("src.m:f:function" in keys or "m:f:function" in keys, keys)
        check(all(item["extractor_status"] == "cpython_only"
                  for item in value["entities"]))
        # Traversal is refused.
        code2, payload2 = invoke(frame("cogcode_analyze",
                                       {"paths": ["../etc/passwd"]}), root)
        equal(code2, 3)
        equal(payload2["error"]["code"], "invalid_arguments")


def test_selection_integration():
    import json
    from cogcode.context.model import Selection, SelectionEntry
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp) / "ws"
        context = Path(temp) / "context"
        (root / "src").mkdir(parents=True)
        context.mkdir(mode=0o700)
        source = root / "src" / "m.py"
        source.write_text("def selected() -> int:\n    return 1\n")
        selection = Selection(entries=(
            SelectionEntry("src/m.py", blob_sha256=sha(source.read_bytes())),))
        (context / "selection.json").write_text(
            json.dumps(selection.to_dict(), ensure_ascii=False))
        code, payload = invoke(frame("cogcode_analyze", {}), root, context)
        equal(code, 0)
        value = value_of(payload)
        equal(value["files"][0]["path"], "src/m.py")
        check(value["context_digest"] == selection.digest)
        # Stale selection digest is refused before any patch work.
        args = {
            "patch": "--- a/src/m.py\n+++ b/src/m.py\n@@ -1 +1 @@\n"
                     "-def selected() -> int:\n+def selected() -> int:\n",
            "expected_files": [{"path": "src/m.py"}],
            "write_scope": ["src/m.py"],
            "expected_selection_digest": "0" * 64,
        }
        code, payload = invoke(frame("cogcode_patch_check", args), root, context)
        equal(code, 3)
        equal(payload["error"]["code"], "context_conflict")


def test_patch_check():
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        (root / "src").mkdir()
        before = b"x = 1\n"
        after = b"x = 2\n"
        (root / "src" / "m.py").write_bytes(before)
        patch = ("--- a/src/m.py\n+++ b/src/m.py\n@@ -1 +1 @@\n"
                 "-x = 1\n+x = 2\n")
        args = {
            "patch": patch,
            "expected_files": [{"path": "src/m.py",
                                "old_blob_sha256": sha(before),
                                "new_blob_sha256": sha(after)}],
            "write_scope": ["src/m.py"],
        }
        code, payload = invoke(frame("cogcode_patch_check", args), root)
        equal(code, 0)
        value = value_of(payload)
        equal(value["touched"], ["src/m.py"])
        equal(value["after"]["src/m.py"], sha(after))
        # The tool must never write the workspace.
        equal((root / "src" / "m.py").read_bytes(), before)
        # Stale preimage is refused.
        bad = dict(args)
        bad["expected_files"] = [{"path": "src/m.py",
                                  "old_blob_sha256": "0" * 64,
                                  "new_blob_sha256": sha(after)}]
        code2, payload2 = invoke(frame("cogcode_patch_check", bad), root)
        equal(code2, 3)
        check(payload2["error"]["code"] in ("invalid_tool_output",
                                           "invalid_arguments"))


def test_protocol():
    with tempfile.TemporaryDirectory() as temp:
        code, payload = invoke(frame(None, {},
                                     operation="prepare",
                                     reservation="v24:host_prepare:1"),
                               Path(temp))
        equal(code, 0)
        equal(payload["result"]["prepared"], True)
        code, payload = invoke(frame(None, {}, operation="release",
                                     reservation="v24:host_release:1"),
                               Path(temp))
        equal(code, 0)
        equal(payload["result"]["released"], True)
        code, payload = invoke(frame(None, {"target": "host_prepare"},
                                     operation="inspect",
                                     reservation="v24:host_prepare:1"),
                               Path(temp))
        equal(code, 0)
        equal(payload["result"]["observed"], "known")
        # Malformed frame is rejected without crashing.
        proc = subprocess.run(
            [sys.executable, str(PLUGIN), "serve"],
            input=b"not json\n", capture_output=True, check=False)
        equal(proc.returncode, 3)
        equal(json.loads(proc.stdout)["error"]["code"], "invalid_arguments")


def main() -> int:
    case("catalog", test_catalog)
    case("skeleton", test_skeleton)
    case("analyze", test_analyze)
    case("patch_check", test_patch_check)
    case("selection_integration", test_selection_integration)
    case("protocol", test_protocol)
    if FAILED:
        print(f"[failed] v24 cogcode tools; checks={CHECKS}; "
              f"failed={len(FAILED)}: {', '.join(FAILED)}")
        return 1
    print(f"[passed] v24 cogcode tools; checks={CHECKS}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
