"""v24 context tools: ABI, selection CAS, codemap, rendered context."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v24.ui import catalog  # noqa: E402

PLUGIN = Path(__file__).parent / "plugins" / "context_tools.py"
FAILED: list[str] = []
CHECKS = 0
PY = "def f(x: int) -> int:\n    return x + 1\n\nclass C:\n    pass\n"
JS = "function g(x) {\n  return x + 1;\n}\n"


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


def frame(tool, args, operation="invoke", reservation="v24:invoke:test"):
    return {"v": 2, "operation": operation, "reservation": reservation,
            "args": args, **({"tool": tool} if tool else {})}


def invoke(frame_value, workspace: Path, context: Path):
    env = {key: os.environ[key] for key in ("PATH", "HOME", "LANG", "LC_ALL")
           if key in os.environ}
    env["V24_WORKSPACE_ROOT"] = str(workspace)
    env["V24_CONTEXT_ROOT"] = str(context)
    completed = subprocess.run(
        [sys.executable, str(PLUGIN), "serve"],
        input=(json.dumps(frame_value, ensure_ascii=False) + "\n").encode(),
        capture_output=True, cwd=str(PLUGIN.parent), env=env, timeout=90,
        check=False,
    )
    line = completed.stdout.decode().strip().splitlines()[-1]
    return completed.returncode, json.loads(line)


def value_of(payload):
    return json.loads(payload["result"]["value"]["text"])


def _workspace(temp):
    root = Path(temp) / "ws"
    (root / "src").mkdir(parents=True)
    (root / "src" / "a.py").write_text(PY)
    (root / "src" / "b.js").write_text(JS)
    context = Path(temp) / "ctx"
    context.mkdir(mode=0o700)
    return root, context


def test_catalog():
    families = catalog.families("default", "cogcode_context")
    equal({family.identity for family in families},
          {"v24.ui.context_tools", "v24.ui.pi_tools", "v24.ui.rp_tools"})
    plugin = next(family for family in families
                  if family.identity == "v24.ui.context_tools")
    equal({spec.key for spec in plugin.tools},
          {"manage_selection", "get_code_structure", "workspace_context"})
    equal(len(catalog._TOOLSETS["cogcode_context"]), 6)
    with tempfile.TemporaryDirectory() as temp:
        env = SimpleNamespace(workspace_root=Path(temp),
                              spill_root=Path(temp),
                              skills_root=Path(temp))
        approved = catalog.build_plugin(plugin, env)
        equal(len(approved.tools), 3)
        for tool in approved.tools:
            equal(tool.descriptor["v"], 2)


def test_selection_ops():
    with tempfile.TemporaryDirectory() as temp:
        root, context = _workspace(temp)
        code, payload = invoke(frame("manage_selection", {"op": "get"}),
                               root, context)
        equal(code, 0)
        equal(value_of(payload)["entry_count"], 0)
        equal(value_of(payload)["revision"], 1)
        args = {"op": "add", "paths": ["src/a.py"], "expected_revision": 1}
        code, payload = invoke(frame("manage_selection", args), root, context)
        equal(code, 0)
        value = value_of(payload)
        equal(value["revision"], 2)
        equal(value["entry_count"], 1)
        equal(value["entries"][0]["path"], "src/a.py")
        # Stale CAS is refused and leaves the head unchanged.
        code, payload = invoke(frame("manage_selection",
                                     {"op": "add", "paths": ["src/b.js"],
                                      "expected_revision": 1}), root, context)
        equal(code, 3)
        equal(payload["error"]["code"], "context_conflict")
        equal(value_of(invoke(frame("manage_selection", {"op": "get"}),
                              root, context)[1])["entry_count"], 1)
        # Slices are validated and preview is non-mutating.
        code, payload = invoke(frame("manage_selection", {
            "op": "add",
            "slices": [{"path": "src/a.py", "lines": "1-2"}],
            "expected_revision": 2}), root, context)
        equal(code, 0)
        equal(value_of(payload)["revision"], 3)
        check(any(entry["mode"] == "slices"
                  for entry in value_of(payload)["entries"]))
        code, payload = invoke(frame("manage_selection", {
            "op": "preview", "paths": ["src/b.js"]}), root, context)
        equal(code, 0)
        equal(value_of(payload)["revision"], 4, "preview does not commit")
        equal(value_of(invoke(frame("manage_selection", {"op": "get"}),
                              root, context)[1])["revision"], 3)
        # Empty selection is a clean clear.
        code, payload = invoke(frame("manage_selection", {
            "op": "clear", "expected_revision": 3}), root, context)
        equal(code, 0)
        equal(value_of(payload)["entry_count"], 0)


def test_codemap_and_context():
    with tempfile.TemporaryDirectory() as temp:
        root, context = _workspace(temp)
        invoke(frame("manage_selection", {
            "op": "set", "paths": ["src/a.py", "src/b.js"],
            "mode": "full"}), root, context)
        code, payload = invoke(frame("get_code_structure", {}), root, context)
        equal(code, 0)
        value = value_of(payload)
        equal(value["selection_digest"], value["selection_digest"])
        symbols = value["symbols"]
        check(any(item["qualname"] == "f" and item["extractor"] == "cogcode"
                  for item in symbols), symbols)
        check(any(item["qualname"] == "g" and item["extractor"] == "sitting_duck"
                  for item in symbols), symbols)
        code, payload = invoke(frame("workspace_context", {
            "include": ["prompt", "selection", "code", "tree", "tokens"]}),
            root, context)
        equal(code, 0)
        value = value_of(payload)
        equal(value["included"], ["prompt", "selection", "code", "tree", "tokens"])
        check(len(value["context_id"]) == 64)
        check("src/a.py" in value["prompt"])
        check(value["token_estimate"] >= 1)
        # Files are only included when requested.
        code, payload = invoke(frame("workspace_context", {"include": ["files"]}),
                               root, context)
        equal(code, 0)
        check("def f" in value_of(payload)["prompt"])


def test_cognition_render():
    with tempfile.TemporaryDirectory() as temp:
        root, context = _workspace(temp)
        invoke(frame("manage_selection", {
            "op": "set", "paths": ["src/a.py"]}), root, context)
        (context / "cognition.json").write_text(json.dumps({
            "project_id": "11111111-1111-4111-8111-111111111111",
            "cards": [
                {"card_id": "active:1", "kind": "cognition_node",
                 "title": "Priority", "status": "active",
                 "summary": "blocked tasks rank lower", "token_estimate": 5,
                 "priority": 60},
                {"card_id": "fail:1", "kind": "verification_failure",
                 "title": "test_priority", "status": "fail",
                 "summary": "assertion failed", "token_estimate": 5,
                 "priority": 95},
            ],
            "source_hashes": {}}, ensure_ascii=False))
        code, payload = invoke(frame("workspace_context", {
            "include": ["prompt", "cognition", "tokens"]}), root, context)
        equal(code, 0)
        value = value_of(payload)
        equal(len(value["cognition"]), 2)
        check("test_priority" in value["prompt"])
        check("Priority" in value["prompt"])
        # A tiny budget omits cards with an explicit reason.
        code, payload = invoke(frame("workspace_context", {
            "include": ["cognition"], "max_tokens": 2}), root, context)
        equal(code, 0)
        value = value_of(payload)
        check(value["omitted"], value)


def test_data_render():
    with tempfile.TemporaryDirectory() as temp:
        root, context = _workspace(temp)
        invoke(frame("manage_selection", {"op": "set", "paths": ["src/a.py"]}),
               root, context)
        (context / "datasets.json").write_text(json.dumps({"datasets": [{
            "dataset_id": "d1", "view": "src", "source": "range(5)",
            "columns": [{"name": "i", "type": "BIGINT"}],
            "row_count": 5, "sample": [[1], [2]],
            "digest": "a" * 64}]}, ensure_ascii=False))
        code, payload = invoke(frame("workspace_context", {
            "include": ["data", "tokens"]}), root, context)
        equal(code, 0)
        value = value_of(payload)
        equal(value["data"][0]["view"], "src")
        equal(len(value["data_digest"]), 64)
        check("src" in value["prompt"])


def test_guards():
    with tempfile.TemporaryDirectory() as temp:
        root, context = _workspace(temp)
        (root / "src" / "link.py").symlink_to(root / "src" / "a.py")
        for args, code_name in (
            ({"op": "add", "paths": ["../etc/passwd"]}, "invalid_arguments"),
            ({"op": "add", "paths": ["/etc/passwd"]}, "invalid_arguments"),
            ({"op": "add", "paths": ["src/link.py"]}, "invalid_arguments"),
            ({"op": "add", "paths": ["src/a.py"],
              "unknown": True}, "invalid_arguments"),
        ):
            code, payload = invoke(frame("manage_selection", args), root, context)
            equal(code, 3, str(args))
            equal(payload["error"]["code"], code_name, str(args))
        code, payload = invoke(frame("get_code_structure", {}), root, context)
        equal(code, 3)
        equal(payload["error"]["code"], "selection_empty")


def test_protocol():
    with tempfile.TemporaryDirectory() as temp:
        root, context = _workspace(temp)
        code, payload = invoke(frame(None, {}, operation="prepare",
                                     reservation="v24:host_prepare:1"),
                               root, context)
        equal(code, 0)
        equal(payload["result"]["prepared"], True)
        code, payload = invoke(frame(None, {}, operation="release",
                                     reservation="v24:host_release:1"),
                               root, context)
        equal(code, 0)
        equal(payload["result"]["released"], True)
        proc = subprocess.run([sys.executable, str(PLUGIN), "serve"],
                              input=b"not json\n", capture_output=True,
                              check=False)
        equal(proc.returncode, 3)
        equal(json.loads(proc.stdout)["error"]["code"], "invalid_arguments")


def main() -> int:
    for name, fn in [("catalog", test_catalog),
                     ("selection_ops", test_selection_ops),
                     ("codemap_and_context", test_codemap_and_context),
                     ("cognition_render", test_cognition_render),
                     ("data_render", test_data_render),
                     ("guards", test_guards),
                     ("protocol", test_protocol)]:
        case(name, fn)
    if FAILED:
        print(f"[failed] v24 context tools; checks={CHECKS}; "
              f"failed={len(FAILED)}: {', '.join(FAILED)}")
        return 1
    print(f"[passed] v24 context tools; checks={CHECKS}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
