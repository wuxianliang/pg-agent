"""v24 cogcode data family: catalog, ABI frames, DuckDB run isolation."""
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

PLUGIN = Path(__file__).parent / "plugins" / "cogcode_data_tools.py"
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


def frame(tool, args, operation="invoke", reservation="v24:invoke:test"):
    return {"v": 2, "operation": operation, "reservation": reservation,
            "args": args, **({"tool": tool} if tool else {})}


def invoke(frame_value, workspace: Path, spill: Path, context: Path | None = None):
    env = {key: os.environ[key] for key in ("PATH", "HOME", "LANG", "LC_ALL")
           if key in os.environ}
    env["V24_WORKSPACE_ROOT"] = str(workspace)
    env["V24_SPILL_ROOT"] = str(spill)
    if context is not None:
        env["V24_CONTEXT_ROOT"] = str(context)
    completed = subprocess.run(
        [sys.executable, str(PLUGIN), "serve"],
        input=(json.dumps(frame_value, ensure_ascii=False) + "\n").encode(),
        capture_output=True, cwd=str(PLUGIN.parent), env=env, timeout=60,
        check=False,
    )
    line = completed.stdout.decode().strip().splitlines()[-1]
    return completed.returncode, json.loads(line)


def value_of(payload):
    return json.loads(payload["result"]["value"]["text"])


def test_catalog():
    families = catalog.families("default", "cogcode_data")
    identities = {family.identity for family in families}
    check("v24.ui.cogcode_data_tools" in identities)
    plugin = next(family for family in families
                  if family.identity == "v24.ui.cogcode_data_tools")
    equal({spec.key for spec in plugin.tools},
          {"cogcode_data_register", "cogcode_data_query",
           "cogcode_data_list"})
    equal(len(catalog._TOOLSETS["cogcode_data"]), 6)
    equal(len(catalog._TOOLSETS["cogcode"]), 6)
    with tempfile.TemporaryDirectory() as temp:
        env = SimpleNamespace(workspace_root=Path(temp),
                              spill_root=Path(temp),
                              skills_root=Path(temp))
        approved = catalog.build_plugin(plugin, env)
        equal(len(approved.tools), 3)
        for tool in approved.tools:
            equal(tool.descriptor["v"], 2)
            check(tool.key.startswith("cogcode_data_"))


def test_range_roundtrip():
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        spill = root / "spill"
        spill.mkdir()
        code, payload = invoke(
            frame("cogcode_data_register",
                  {"run_id": "r1", "source": "range(5)", "view": "src"}),
            root, spill)
        equal(code, 0)
        value = value_of(payload)
        equal(value["row_count"], 5)
        equal(value["truncated"], False)
        equal(payload["result"]["value"]["truncated"], False)
        equal(payload["result"]["value"]["spill_path"], "")
        # A later process must see the same run database.
        code2, payload2 = invoke(
            frame("cogcode_data_query",
                  {"run_id": "r1", "view": "cnt",
                   "sql": "SELECT count(*) AS n FROM src"}), root, spill)
        equal(code2, 0)
        result = value_of(payload2)
        equal(result["columns"], ["n"])
        equal(result["rows"], [[5]])
        equal(result["view"], "wb.cnt")
        code3, payload3 = invoke(
            frame("cogcode_data_query",
                  {"run_id": "r1", "sql": "SELECT * FROM cnt"}), root, spill)
        equal(code3, 0)
        equal(value_of(payload3)["rows"], [[5]])
        code4, payload4 = invoke(
            frame("cogcode_data_list", {"run_id": "r1"}), root, spill)
        equal(code4, 0)
        names = {row[1] for row in value_of(payload4)["rows"]}
        check({"src", "cnt"} <= names, names)


def test_dataset_context_card():
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp) / "ws"
        spill = Path(temp) / "spill"
        context = Path(temp) / "context"
        root.mkdir()
        spill.mkdir()
        context.mkdir(mode=0o700)
        code, payload = invoke(
            frame("cogcode_data_register",
                  {"run_id": "ctx", "source": "range(5)", "view": "src"}),
            root, spill, context)
        equal(code, 0)
        cards = json.loads((context / "datasets.json").read_text())["datasets"]
        equal(len(cards), 1)
        card = cards[0]
        equal(card["view"], "src")
        equal(card["row_count"], 5)
        check(card["columns"])
        check(len(card["sample"]) == 5)
        check(len(card["digest"]) == 64)


def test_csv_ingress_and_workspace_readonly():
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        spill = root / "spill"
        spill.mkdir()
        (root / "data").mkdir()
        source = root / "data" / "sales.csv"
        source.write_text("id,amount\n1,10\n2,20\n3,30\n")
        before = source.read_bytes()
        code, payload = invoke(
            frame("cogcode_data_register",
                  {"run_id": "csv", "source": "read_csv_auto('data/sales.csv')",
                   "view": "sales"}), root, spill)
        equal(code, 0)
        equal(value_of(payload)["row_count"], 3)
        code2, payload2 = invoke(
            frame("cogcode_data_query",
                  {"run_id": "csv",
                   "sql": "SELECT sum(amount) AS total FROM sales"}),
            root, spill)
        equal(code2, 0)
        equal(value_of(payload2)["rows"], [[60]])
        equal(source.read_bytes(), before)
        # Writes and external reads are refused.
        code3, payload3 = invoke(
            frame("cogcode_data_query",
                  {"run_id": "csv", "sql": "DROP TABLE sales"}), root, spill)
        equal(code3, 3)
        equal(payload3["error"]["code"], "read_only_violation")
        code4, payload4 = invoke(
            frame("cogcode_data_query",
                  {"run_id": "csv",
                   "sql": "SELECT * FROM read_csv_auto('/etc/passwd')"}),
            root, spill)
        equal(code4, 3)
        check(payload4["error"]["code"] in ("duckdb_error", "read_only_violation"))


def test_source_guards():
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        spill = root / "spill"
        spill.mkdir()
        (root / "data").mkdir()
        (root / "data" / "ok.csv").write_text("x\n1\n")
        os.symlink(root / "data" / "ok.csv", root / "data" / "link.csv")
        cases = [
            ("select * from range(5)", "unsupported_source"),
            ("read_csv_auto('../ok.csv')", "invalid_arguments"),
            ("read_csv_auto('/etc/passwd')", "invalid_arguments"),
            ("read_csv_auto('data/link.csv')", "invalid_arguments"),
            ("read_parquet('data/ok.csv')", "invalid_arguments"),
        ]
        for source, expected in cases:
            code, payload = invoke(
                frame("cogcode_data_register",
                      {"run_id": "guard", "source": source, "view": "v"}),
                root, spill)
            equal(code, 3, source)
            equal(payload["error"]["code"], expected, source)
        code, payload = invoke(
            frame("cogcode_data_register",
                  {"run_id": "../x", "source": "range(1)", "view": "v"}),
            root, spill)
        equal(code, 3)
        equal(payload["error"]["code"], "invalid_arguments")
        code, payload = invoke(
            frame("cogcode_data_register",
                  {"run_id": "guard", "source": "range(1)",
                   "view": "bad-name"}), root, spill)
        equal(code, 3)
        equal(payload["error"]["code"], "invalid_arguments")


def test_protocol():
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        spill = root / "spill"
        spill.mkdir()
        code, payload = invoke(
            frame(None, {}, operation="prepare",
                  reservation="v24:host_prepare:1"), root, spill)
        equal(code, 0)
        equal(payload["result"]["prepared"], True)
        code, payload = invoke(
            frame(None, {}, operation="release",
                  reservation="v24:host_release:1"), root, spill)
        equal(code, 0)
        equal(payload["result"]["released"], True)
        proc = subprocess.run(
            [sys.executable, str(PLUGIN), "serve"],
            input=b"not json\n", capture_output=True, check=False)
        equal(proc.returncode, 3)
        equal(json.loads(proc.stdout)["error"]["code"], "invalid_arguments")


def main() -> int:
    for name, fn in [
        ("catalog", test_catalog),
        ("range_roundtrip", test_range_roundtrip),
        ("csv_ingress", test_csv_ingress_and_workspace_readonly),
        ("source_guards", test_source_guards),
        ("dataset_context_card", test_dataset_context_card),
        ("protocol", test_protocol),
    ]:
        case(name, fn)
    if FAILED:
        print(f"[failed] v24 cogcode data tools; checks={CHECKS}; "
              f"failed={len(FAILED)}: {', '.join(FAILED)}")
        return 1
    print(f"[passed] v24 cogcode data tools; checks={CHECKS}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
