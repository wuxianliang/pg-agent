"""Build the machine-readable V24 kernel-boundary M0 inventory.

The builder is deliberately static and read-only: it parses source text/AST,
reads file hashes, and queries Git metadata.  It opens no database, network
socket, provider connection, or runtime resource.
"""
from __future__ import annotations

import ast
import hashlib
import json
import re
import subprocess
from pathlib import Path
from typing import Any

try:
    from .contracts import InventoryDocument
except ImportError:  # direct script execution: uv run python v24/kernel/inventory.py
    import sys

    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from v24.kernel.contracts import InventoryDocument

ROOT = Path(__file__).resolve().parents[2]
FORMAT = "v24-kernel-m0-inventory-v1"

_CREATE_FUNCTION = re.compile(
    r"CREATE\s+(?:OR\s+REPLACE\s+)?FUNCTION\s+v24\.([a-z0-9_]+)\s*"
    r"\((.*?)\)\s*(.*?)(?=AS\s+[$])",
    re.IGNORECASE | re.DOTALL,
)
_GRANT_FUNCTION = re.compile(
    r"GRANT\s+EXECUTE\s+ON\s+FUNCTION\s+v24\.([a-z0-9_]+)\s*"
    r"\(([^)]*)\)\s*TO\s*([^;]+);",
    re.IGNORECASE | re.DOTALL,
)
_SQL_TYPE_STARTERS = {
    "bigint", "boolean", "bytea", "integer", "jsonb", "name", "text",
    "timestamptz", "uuid",
}
_BACKEND_ROOTS = (
    "self.backend", "backend", "service.backend", "self.service.backend",
    "self._session_backend",
)
_ACTIVE_FIELDS = {"active_binding", "active_run_id"}


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def canonical_json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _line(text: str, offset: int) -> int:
    return text.count("\n", 0, offset) + 1


def _git(root: Path, *args: str) -> str:
    return subprocess.check_output(
        ["git", *args], cwd=root, text=True, stderr=subprocess.DEVNULL,
    ).strip()


def _assignment(tree: ast.Module, name: str) -> Any:
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
            isinstance(target, ast.Name) and target.id == name for target in node.targets
        ):
            return ast.literal_eval(node.value)
    raise KeyError(name)


def _loader_orders(root: Path) -> tuple[tuple[str, ...], tuple[str, ...]]:
    tree = ast.parse((root / "v24/load.py").read_text(encoding="utf-8"))
    return tuple(_assignment(tree, "CANONICAL_ORDER")), tuple(_assignment(tree, "SQL_LOAD_ORDER"))


def _split_args(raw: str) -> list[str]:
    parts: list[str] = []
    start = 0
    depth = 0
    for index, char in enumerate(raw):
        if char in "([":
            depth += 1
        elif char in ")]":
            depth -= 1
        elif char == "," and depth == 0:
            parts.append(raw[start:index].strip())
            start = index + 1
    tail = raw[start:].strip()
    if tail:
        parts.append(tail)
    return parts


def _parameter_types(raw: str) -> list[str]:
    types: list[str] = []
    for part in _split_args(raw):
        part = re.sub(r"\s+DEFAULT\s+.*$", "", part.strip(), flags=re.IGNORECASE)
        words = part.split()
        if not words:
            continue
        if len(words) == 1 or words[0].lower() in _SQL_TYPE_STARTERS:
            type_text = " ".join(words)
        else:
            type_text = " ".join(words[1:])
        types.append(re.sub(r"\s+", " ", type_text).strip().lower())
    return types


def _surface_attributes(header: str) -> tuple[str, str]:
    security = "definer" if re.search(r"SECURITY\s+DEFINER", header, re.I) else "invoker"
    if re.search(r"\bIMMUTABLE\b", header, re.I):
        volatility = "immutable"
    elif re.search(r"\bSTABLE\b", header, re.I):
        volatility = "stable"
    else:
        volatility = "volatile"
    return security, volatility


def _sql_inventory(root: Path, load_order: tuple[str, ...]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    sql_root = root / "v24/sql"
    files = []
    definitions: dict[str, list[dict[str, Any]]] = {}
    for name in load_order:
        path = sql_root / name
        raw_bytes = path.read_bytes()
        files.append({
            "path": f"v24/sql/{name}",
            "sha256": hashlib.sha256(raw_bytes).hexdigest(),
            "bytes": len(raw_bytes),
        })
        text = raw_bytes.decode("utf-8")
        for match in _CREATE_FUNCTION.finditer(text):
            function_name = match.group(1)
            security, volatility = _surface_attributes(match.group(3))
            definitions.setdefault(function_name, []).append({
                "name": function_name,
                "signature": _parameter_types(match.group(2)),
                "security": security,
                "volatility": volatility,
                "definition_file": f"v24/sql/{name}",
                "definition_line": _line(text, match.start()),
            })

    permissions = sql_root / "50_permissions.sql"
    permission_text = permissions.read_text(encoding="utf-8")
    entrypoints = []
    for match in _GRANT_FUNCTION.finditer(permission_text):
        name = match.group(1)
        roles = [role.strip() for role in match.group(3).split(",")]
        grant_signature = _parameter_types(match.group(2))
        candidates = definitions.get(name, [])
        definition = next((row for row in candidates if row["signature"] == grant_signature), None)
        if definition is None:
            definition = {
                "signature": [], "security": "missing", "volatility": "missing",
                "definition_file": "", "definition_line": 0,
            }
        entrypoints.append({
            "name": name,
            "signature": grant_signature,
            "grant_roles": roles,
            "security": definition["security"],
            "volatility": definition["volatility"],
            "definition_file": definition["definition_file"],
            "definition_line": definition["definition_line"],
            "grant_file": "v24/sql/50_permissions.sql",
            "grant_line": _line(permission_text, match.start()),
            "definition_signature": definition["signature"],
        })
    return files, entrypoints


def _module_assignments(path: Path) -> dict[str, ast.AST]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    result = {}
    for node in tree.body:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    result[target.id] = node.value
    return result


def _literal(node: ast.AST) -> Any:
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "frozenset" and node.args:
        return frozenset(ast.literal_eval(node.args[0]))
    return ast.literal_eval(node)


def _class_methods(tree: ast.Module, class_name: str) -> dict[str, ast.FunctionDef]:
    for node in tree.body:
        if isinstance(node, ast.ClassDef) and node.name == class_name:
            return {
                child.name: child
                for child in node.body
                if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef))
            }
    raise KeyError(class_name)


def _hostdb_inventory(root: Path) -> dict[str, Any]:
    path = root / "v24/host/db.py"
    tree = ast.parse(path.read_text(encoding="utf-8"))
    assigned = _module_assignments(path)
    reads = ast.literal_eval(assigned["_READS"])
    read_args = ast.literal_eval(assigned["_READ_ARGS"])
    allowed = sorted(_literal(assigned["_ALLOWED_SQL_FUNCTIONS"]))
    methods = _class_methods(tree, "HostDB")
    write_methods = {}
    for name in ("claim", "settle", "recover"):
        sql_statements = sorted({
            node.value for node in ast.walk(methods[name])
            if isinstance(node, ast.Constant) and isinstance(node.value, str)
            and node.value.startswith("SELECT v24.")
        })
        write_methods[name] = sql_statements
    control_names = (
        "poll", "wait_check", "start", "cancel", "steer", "respond",
        "resolve_session", "session_start", "session_cancel", "session_steer",
        "session_respond", "scope_control", "install", "fiber_control", "dispose",
        "recoverable_effects",
    )
    control_methods = {}
    for name in control_names:
        control_methods[name] = sorted({
            node.value for node in ast.walk(methods[name])
            if isinstance(node, ast.Constant) and isinstance(node.value, str)
            and "v24." in node.value
        })
    read_methods = sorted(
        name for name, node in methods.items()
        if not name.startswith("_") and any(
            isinstance(child, ast.Call)
            and isinstance(child.func, ast.Attribute)
            and child.func.attr == "read"
            for child in ast.walk(node)
        )
    )
    return {
        "path": "v24/host/db.py",
        "allowed_sql_functions": allowed,
        "reads": reads,
        "read_args": read_args,
        "read_methods": read_methods,
        "write_methods": write_methods,
        "control_methods": control_methods,
    }


def _backend_matrix(root: Path) -> list[dict[str, Any]]:
    models_tree = ast.parse((root / "v24/session/models.py").read_text(encoding="utf-8"))
    backend_tree = ast.parse((root / "v24/ui/session_backend.py").read_text(encoding="utf-8"))
    driver = _class_methods(models_tree, "DriverBackend")
    session = _class_methods(models_tree, "SessionBackend")
    implementation = _class_methods(backend_tree, "AgentRuntimeBackend")
    public_implemented = {
        name for name in implementation if not name.startswith("_")
    }
    ordered = list(driver) + [name for name in session if name not in driver]
    ordered += sorted(public_implemented - set(driver) - set(session))
    rows = []
    for name in ordered:
        in_driver = name in driver
        in_session = name in session
        if in_driver and in_session:
            classification = "driver_and_session_protocol"
        elif in_driver:
            classification = "driver_protocol"
        elif in_session:
            classification = "session_protocol"
        else:
            classification = "duck_typed"
        rows.append({
            "method": name,
            "implemented": name in implementation,
            "implementation_line": implementation[name].lineno if name in implementation else None,
            "in_driver_protocol": in_driver,
            "in_session_protocol": in_session,
            "classification": classification,
        })
    return rows


def _dotted(node: ast.AST) -> str | None:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        base = _dotted(node.value)
        return None if base is None else base + "." + node.attr
    return None


def _parents(tree: ast.Module) -> dict[ast.AST, ast.AST]:
    return {
        child: node
        for node in ast.walk(tree)
        for child in ast.iter_child_nodes(node)
    }


def _enclosing(parents: dict[ast.AST, ast.AST], node: ast.AST) -> str:
    while node in parents:
        node = parents[node]
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            return node.name
    return "<module>"


def _backend_root_method(node: ast.AST) -> tuple[str, str] | None:
    dotted = _dotted(node)
    if not dotted:
        return None
    for root in _BACKEND_ROOTS:
        if dotted.startswith(root + "."):
            rest = dotted[len(root) + 1:]
            if rest and all(part.isidentifier() for part in rest.split(".")):
                return dotted, rest.split(".")[-1]
    return None


def _backend_scan_paths(root: Path) -> list[Path]:
    session = sorted(
        path for path in (root / "v24/session").glob("*.py")
        if not path.name.startswith("test_")
    )
    ui = [root / "v24/ui/app.py", root / "v24/ui/session_app.py", root / "v24/ui/control.py"]
    return session + [path for path in ui if path.is_file()]


def _backend_call_sites(root: Path) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    rows: list[dict[str, Any]] = []
    compositions: list[dict[str, Any]] = []
    for path in _backend_scan_paths(root):
        rel = str(path.relative_to(root))
        tree = ast.parse(path.read_text(encoding="utf-8"))
        parents = _parents(tree)
        dynamic: dict[str, str] = {}
        for node in ast.walk(tree):
            if isinstance(node, (ast.Assign, ast.AnnAssign)) and isinstance(node.value, ast.Call):
                value = node.value
                if _dotted(value.func) == "getattr" and len(value.args) >= 2:
                    owner = _dotted(value.args[0])
                    if owner in _BACKEND_ROOTS and isinstance(value.args[1], ast.Constant):
                        targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                        for target in targets:
                            if isinstance(target, ast.Name) and isinstance(value.args[1].value, str):
                                dynamic[target.id] = value.args[1].value
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            enclosing = _enclosing(parents, node)
            hit = _backend_root_method(node.func)
            if hit:
                rows.append({
                    "path": rel, "line": node.lineno, "enclosing": enclosing,
                    "method": hit[1], "access": "direct", "expression": hit[0],
                })
            function_name = _dotted(node.func)
            if function_name == "self._backend_call" and node.args:
                hit = _backend_root_method(node.args[0])
                if hit:
                    rows.append({
                        "path": rel, "line": node.lineno, "enclosing": enclosing,
                        "method": hit[1], "access": "_backend_call", "expression": hit[0],
                    })
                elif isinstance(node.args[0], ast.Name) and node.args[0].id in dynamic:
                    rows.append({
                        "path": rel, "line": node.lineno, "enclosing": enclosing,
                        "method": dynamic[node.args[0].id], "access": "_backend_call_dynamic",
                        "expression": node.args[0].id,
                    })
            if (isinstance(node.func, ast.Call) and _dotted(node.func.func) == "getattr"
                    and node.func.args and _dotted(node.func.args[0]) == "_BACKEND"):
                rows.append({
                    "path": rel, "line": node.lineno, "enclosing": enclosing,
                    "method": "*", "access": "dynamic_ui_dispatch",
                    "expression": "getattr(_BACKEND, method)",
                })
            if function_name in ("AgentRuntimeBackend", "Backend", "SessionUiBackend", "SessionService"):
                compositions.append({
                    "path": rel, "line": node.lineno, "enclosing": enclosing,
                    "construct": function_name,
                })
    rows.sort(key=lambda row: (row["path"], row["line"], row["method"], row["access"]))
    compositions.sort(key=lambda row: (row["path"], row["line"], row["construct"]))
    return rows, compositions


def _legacy_ui_runtime_calls(root: Path) -> list[dict[str, Any]]:
    path = root / "v24/ui/app.py"
    tree = ast.parse(path.read_text(encoding="utf-8"))
    parents = _parents(tree)
    rows = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        dotted = _dotted(node.func)
        if not dotted:
            continue
        if re.fullmatch(r"self\.rt(?:\.db|\.worker)?\.[A-Za-z_]\w*", dotted):
            rows.append({
                "path": "v24/ui/app.py", "line": node.lineno,
                "enclosing": _enclosing(parents, node), "expression": dotted,
                "method": dotted.rsplit(".", 1)[-1],
            })
    rows.sort(key=lambda row: (row["line"], row["expression"]))
    return rows


def _constant_string(node: ast.AST) -> str | None:
    return node.value if isinstance(node, ast.Constant) and isinstance(node.value, str) else None


def _active_binding_inventory(root: Path) -> dict[str, Any]:
    scan = [p for p in (root / "v24/session").glob("*.py") if not p.name.startswith("test_")]
    scan += [root / "v24/ui/app.py", root / "v24/ui/env.py",
             root / "v24/ui/session_backend.py", root / "v24/ui/session_app.py"]
    field_events: list[dict[str, Any]] = []
    flush_methods: list[dict[str, Any]] = []
    physical_writers: list[dict[str, Any]] = []
    raw_store_calls: list[dict[str, Any]] = []
    for path in sorted(set(scan)):
        if not path.is_file():
            continue
        rel = str(path.relative_to(root))
        text = path.read_text(encoding="utf-8")
        tree = ast.parse(text)
        parents = _parents(tree)
        lines = text.splitlines()

        def enclosing_at_line(line_number: int) -> str:
            candidates = [
                node for node in ast.walk(tree)
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
                and node.lineno <= line_number <= getattr(node, "end_lineno", node.lineno)
            ]
            return max(candidates, key=lambda node: node.lineno).name if candidates else "<module>"

        for node in ast.walk(tree):
            enclosing = _enclosing(parents, node)
            if isinstance(node, (ast.Assign, ast.AnnAssign, ast.AugAssign)):
                targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                for target in targets:
                    if isinstance(target, ast.Subscript) and _constant_string(target.slice) in _ACTIVE_FIELDS:
                        field_events.append({
                            "path": rel, "line": node.lineno, "enclosing": enclosing,
                            "field": _constant_string(target.slice), "operation": "assign",
                        })
            if isinstance(node, ast.Dict):
                for key in node.keys:
                    if _constant_string(key) in _ACTIVE_FIELDS:
                        field_events.append({
                            "path": rel, "line": node.lineno, "enclosing": enclosing,
                            "field": _constant_string(key), "operation": "initialize",
                        })
            if not isinstance(node, ast.Call):
                continue
            dotted = _dotted(node.func)
            if dotted and dotted.endswith(".setdefault") and node.args:
                field = _constant_string(node.args[0])
                if field in _ACTIVE_FIELDS:
                    field_events.append({
                        "path": rel, "line": node.lineno, "enclosing": enclosing,
                        "field": field, "operation": "setdefault",
                    })
            if rel == "v24/session/store.py" and dotted == "self.flush" and enclosing != "flush":
                flush_methods.append({
                    "path": rel, "line": node.lineno, "method": enclosing,
                })
            unparsed = ast.unparse(node)
            if dotted in ("atomic_json", "atomic_bytes") and (
                "sessions.json" in unparsed or (dotted == "atomic_json" and rel == "v24/session/store.py")
            ):
                physical_writers.append({
                    "path": rel, "line": node.lineno, "enclosing": enclosing,
                    "operation": "atomic_replace_sessions_json", "expression": dotted,
                })
            if dotted and ".store." in dotted:
                raw_store_calls.append({
                    "path": rel, "line": node.lineno, "enclosing": enclosing,
                    "method": dotted.rsplit(".", 1)[-1], "expression": dotted,
                })
        for number, line in enumerate(lines, 1):
            if rel == "v24/ui/env.py" and "sessions.json" in line and "unlink" in line:
                physical_writers.append({
                    "path": rel, "line": number, "enclosing": enclosing_at_line(number),
                    "operation": "delete_sessions_json_on_drop", "expression": line.strip(),
                })

    write_method_names = sorted({row["method"] for row in flush_methods})
    write_method_set = set(write_method_names) | {"flush"}
    store_write_call_sites = [
        row for row in raw_store_calls if row["method"] in write_method_set
    ]
    for rows in (field_events, flush_methods, physical_writers, store_write_call_sites):
        rows.sort(key=lambda row: (row["path"], row["line"], row.get("method") or row.get("field") or row["operation"]))
    return {
        "active_field_events": field_events,
        "store_methods_flushing_sessions_json": flush_methods,
        "write_method_names": write_method_names,
        "physical_writers": physical_writers,
        "store_write_call_sites": store_write_call_sites,
    }


def _frozen_positions(root: Path) -> list[dict[str, Any]]:
    specs = (
        ("sql_hash_map", re.compile(r"^FROZEN\s*=\s*\{")),
        ("dp4_sql_audit", re.compile(r"^def _d_ui_6_sql_audit")),
        ("d_ui_6_substitutions", re.compile(r"^D_UI_6_SUBSTITUTIONS\s*=")),
        ("d_ui_6_readmes", re.compile(r"^D_UI_6_READMES\s*=")),
        ("d_ui_6_head", re.compile(r"^D_UI_6_HEAD\s*=")),
        ("frozen_gate", re.compile(r"^def test_b6_frozen")),
        ("expected_tables", re.compile(r"^EXPECTED_TABLES\b")),
        ("expected_canonical", re.compile(r"\bexpected_canonical\s*=")),
        ("canonical_order", re.compile(r"^CANONICAL_ORDER\s*=")),
        ("sql_load_order", re.compile(r"^SQL_LOAD_ORDER\s*=")),
        ("m4_command_count", re.compile(r"len\(CHECKS\)\s*==\s*\d+")),
        ("journal_m4_hash", re.compile(r"^JOURNAL_M4_SHA256\s*=")),
        ("m4_exact_count", re.compile(r"len\(runner\.CHECKS\)\s*==\s*\d+")),
        ("source_manifest_include", re.compile(r'"include"\s*:')),
        ("env_sql_digests", re.compile(r"^def _sql_digests")),
        ("env_fingerprint", re.compile(r"^def _fingerprint")),
        ("env_expected_tables", re.compile(r"table_names\s*!=\s*EXPECTED_TABLES")),
        ("legacy_acl_execute_inventory", re.compile(r"array_agg\(proname|HOST_DEFINERS|GRANT EXECUTE ON FUNCTION")),
        ("legacy_catalog_tables", re.compile(r"EXPECTED_TABLES|ten tables|len\(rows\) == 10|SQL catalog closure")),
        ("legacy_trigger_inventory", re.compile(r"t_events_no_mut|t_session_commands_no_mut")),
    )
    paths = (
        "v24/cordis/dp4/test_closeout.py",
        "v24/cordis/dp5/test_boundaries.py",
        "v24/cordis/dp6/test_boundaries.py",
        "v24/s1/setup_db.py",
        "v24/load.py",
        "v24/ui/env.py",
        "v24/ui/run_m4_checks.py",
        "v24/ui/test_m4_checks.py",
        "v24/ui/m4_source_manifest.json",
        "v24/s1/test_g1.py",
        "v24/s1/test_ddl.py",
        "v24/s9/test_g8.py",
        "v24/s9/h_support.py",
        "v24/ui/test_ui_gate.py",
        "v24/s13/test_wiring.py",
    )
    rows = []
    for rel in paths:
        path = root / rel
        if not path.is_file():
            continue
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            for category, pattern in specs:
                if pattern.search(line):
                    rows.append({
                        "path": rel, "line": number, "category": category,
                        "excerpt": line.strip()[:160],
                    })
    rows.sort(key=lambda row: (row["path"], row["line"], row["category"]))
    return rows


def build_inventory(root: Path | str = ROOT) -> InventoryDocument:
    root = Path(root).resolve()
    canonical_order, load_order = _loader_orders(root)
    sql_files, entrypoints = _sql_inventory(root, load_order)
    head = _git(root, "rev-parse", "HEAD")
    status = _git(root, "status", "--porcelain=v1", "--untracked-files=normal")
    status_lines = status.splitlines() if status else []
    backend_rows, backend_compositions = _backend_call_sites(root)
    inventory: InventoryDocument = {
        "format": FORMAT,
        "git": {
            "head": head,
            "dirty": bool(status_lines),
            "status_entries": len(status_lines),
        },
        "sources": {
            "canonical_order": list(canonical_order),
            "sql_load_order": list(load_order),
            "canonical_order_equals_load_order": canonical_order == load_order,
            "sql_files": sql_files,
            "v24_load_py": {"path": "v24/load.py", "sha256": sha256_file(root / "v24/load.py")},
            "run_m4_checks_py": {
                "path": "v24/ui/run_m4_checks.py",
                "sha256": sha256_file(root / "v24/ui/run_m4_checks.py"),
            },
        },
        "sql_public_entrypoints": entrypoints,
        "hostdb": _hostdb_inventory(root),
        "backend_method_matrix": _backend_matrix(root),
        "backend_call_sites": backend_rows,
        "backend_composition_sites": backend_compositions,
        "legacy_ui_runtime_call_sites": _legacy_ui_runtime_calls(root),
        "sessions_json_active_binding": _active_binding_inventory(root),
        "frozen_baseline_positions": _frozen_positions(root),
    }
    return inventory


def main() -> int:
    print(json.dumps(build_inventory(), indent=2, sort_keys=True, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
