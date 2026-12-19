#!/usr/bin/env python3
"""Standalone V29 G1S-03 runtime skeleton checks; no database, provider, pytest, or network I/O."""
from __future__ import annotations

import ast
import importlib
import sys
import types
from pathlib import Path

sys.dont_write_bytecode = True

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

CASES = 0

RUNTIME_MODULES = (
    "v29.runtime",
    "v29.runtime.gateway",
    "v29.runtime.session",
    "v29.runtime.worker",
)

RUNTIME_FILES = {
    "v29.runtime": "v29/runtime/__init__.py",
    "v29.runtime.gateway": "v29/runtime/gateway.py",
    "v29.runtime.session": "v29/runtime/session.py",
    "v29.runtime.worker": "v29/runtime/worker.py",
}

PSYCOPG2_MODULE_NAMES = ("psycopg2", "psycopg2.pool")

DATABASE_IMPORT_ROOTS = frozenset({
    "duckdb",
    "pgembed",
    "psycopg",
    "psycopg2",
    "sqlite3",
})

GATEWAY_FORBIDDEN_IMPORT_ROOTS = DATABASE_IMPORT_ROOTS | frozenset({
    "aiohttp",
    "anthropic",
    "asyncio",
    "asyncpg",
    "ctypes",
    "http",
    "httpx",
    "importlib",
    "litellm",
    "multiprocessing",
    "openai",
    "pg8000",
    "requests",
    "socket",
    "sqlalchemy",
    "ssl",
    "subprocess",
    "urllib",
})

PROCESS_CALL_LEAVES = frozenset({
    "Popen",
    "call",
    "check_call",
    "check_output",
    "execv",
    "execve",
    "execvp",
    "execvpe",
    "fork",
    "forkpty",
    "popen",
    "posix_spawn",
    "posix_spawnp",
    "run",
    "spawnl",
    "spawnle",
    "spawnlp",
    "spawnlpe",
    "spawnv",
    "spawnve",
    "spawnvp",
    "spawnvpe",
    "system",
})

NETWORK_CALL_LEAVES = frozenset({
    "create_connection",
    "getaddrinfo",
    "gethostbyname",
    "request",
    "socket",
    "urlopen",
})

PROVIDER_CALL_LEAVES = frozenset({
    "call_provider",
    "chat",
    "complete",
    "completion",
    "generate",
    "invoke_provider",
    "provider",
})

DATABASE_CALL_LEAVES = frozenset({
    "SimpleConnectionPool",
    "ThreadedConnectionPool",
    "connect",
    "connect_async",
})


def check(value: bool, detail: str) -> None:
    global CASES
    CASES += 1
    if not value:
        raise AssertionError(detail)


class Psycopg2ConnectionAttempt(RuntimeError):
    pass


def forbidden_connection(label: str, attempts: list[str]):
    def connect_attempt(*_args, **_kwargs):
        attempts.append(label)
        raise Psycopg2ConnectionAttempt(label)

    return connect_attempt


def fake_psycopg2_modules(attempts: list[str]) -> dict[str, types.ModuleType]:
    fake_psycopg2 = types.ModuleType("psycopg2")
    fake_psycopg2.__path__ = []
    fake_psycopg2.connect = forbidden_connection("psycopg2.connect", attempts)

    fake_pool = types.ModuleType("psycopg2.pool")
    fake_pool.SimpleConnectionPool = forbidden_connection("psycopg2.pool.SimpleConnectionPool", attempts)
    fake_pool.ThreadedConnectionPool = forbidden_connection("psycopg2.pool.ThreadedConnectionPool", attempts)
    fake_psycopg2.pool = fake_pool
    return {
        "psycopg2": fake_psycopg2,
        "psycopg2.pool": fake_pool,
    }


def check_dynamic_imports_do_not_open_psycopg2() -> None:
    attempts: list[str] = []
    fake_modules = fake_psycopg2_modules(attempts)
    missing = object()
    originals = {name: sys.modules.get(name, missing) for name in PSYCOPG2_MODULE_NAMES}
    failures: list[str] = []
    imported: list[str] = []

    for name in PSYCOPG2_MODULE_NAMES:
        sys.modules[name] = fake_modules[name]
    try:
        for module_name in RUNTIME_MODULES:
            sys.modules.pop(module_name, None)
        for module_name in RUNTIME_MODULES:
            try:
                module = importlib.import_module(module_name)
            except Psycopg2ConnectionAttempt as exc:
                failures.append(module_name + " -> " + str(exc))
            else:
                imported.append(module.__name__)
    finally:
        for name in PSYCOPG2_MODULE_NAMES:
            original = originals[name]
            if original is missing:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = original

    failure_detail = "runtime imports attempt no psycopg2 connection"
    if failures:
        failure_detail += ": " + "; ".join(failures)
    check(failures == [], failure_detail)
    check(attempts == [], "runtime imports record zero psycopg2 connection attempts")
    check(imported == list(RUNTIME_MODULES), "runtime modules import cleanly in inspection order")


def imported_roots(tree: ast.AST) -> list[str]:
    imported: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.extend(alias.name.split(".", 1)[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            module = node.module or "<relative>"
            imported.append(module.split(".", 1)[0])
    return sorted(imported)


def call_names(tree: ast.AST) -> list[str]:
    names: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            try:
                names.append(ast.unparse(node.func))
            except Exception:
                names.append("<unparseable>")
    return sorted(names)


def call_leaf_names(calls: list[str]) -> frozenset[str]:
    return frozenset(name.rsplit(".", 1)[-1] for name in calls)


def is_docstring_statement(node: ast.stmt) -> bool:
    return isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant) and type(node.value.value) is str


def is_empty_all_declaration(node: ast.stmt) -> bool:
    target = None
    value = None
    if isinstance(node, ast.AnnAssign):
        target = node.target
        value = node.value
    elif isinstance(node, ast.Assign) and len(node.targets) == 1:
        target = node.targets[0]
        value = node.value
    return (
        isinstance(target, ast.Name)
        and target.id == "__all__"
        and isinstance(value, ast.Tuple)
        and value.elts == []
    )


def check_closed_skeleton_shape(relative: str, tree: ast.AST) -> None:
    body = getattr(tree, "body", [])
    check(bool(body) and is_docstring_statement(body[0]), relative + " skeleton starts with a module docstring")
    remainder = body[1:]
    check(len(remainder) <= 1, relative + " skeleton has at most one empty __all__ declaration")
    if remainder:
        check(is_empty_all_declaration(remainder[0]), relative + " skeleton public surface is exactly empty __all__")


def check_static_inert_runtime_ast() -> None:
    for module_name, relative in RUNTIME_FILES.items():
        source = (ROOT / relative).read_text(encoding="utf-8")
        tree = ast.parse(source, filename=relative)
        imports = imported_roots(tree)
        import_set = frozenset(imports)
        calls = call_names(tree)
        leaves = call_leaf_names(calls)

        check_closed_skeleton_shape(relative, tree)
        check(not (import_set & GATEWAY_FORBIDDEN_IMPORT_ROOTS), relative + " no database/process/provider/network imports")
        check(not (leaves & PROCESS_CALL_LEAVES), relative + " no direct or aliased process-spawn call shape")
        check(not (leaves & NETWORK_CALL_LEAVES), relative + " no direct or aliased network call shape")
        check(not (leaves & PROVIDER_CALL_LEAVES), relative + " no direct or aliased provider call shape")
        check(not (leaves & DATABASE_CALL_LEAVES), relative + " no direct or aliased database connection call shape")
        check(imports == [], relative + " inert module has no imports, so forbidden aliases cannot be constructed")
        check(calls == [], relative + " inert module has no calls, so no direct or aliased side-effect invocation exists")

        if module_name == "v29.runtime.gateway":
            check(not (import_set & frozenset({"subprocess", "multiprocessing"})), "gateway static proof: process modules absent")
            check(not (import_set & frozenset({"socket", "urllib", "http", "requests", "httpx", "aiohttp", "ssl"})), "gateway static proof: network modules absent")
            check(not (import_set & frozenset({"openai", "anthropic", "litellm"})), "gateway static proof: provider modules absent")
        if module_name in {"v29.runtime", "v29.runtime.session", "v29.runtime.worker"}:
            check("psycopg2" not in import_set, module_name + " static proof: psycopg2 import absent")
            check("connect" not in leaves, module_name + " static proof: psycopg2 connect call absent")


def check_structural_runtime_ast() -> None:
    for module_name, relative in RUNTIME_FILES.items():
        source = (ROOT / relative).read_text(encoding="utf-8")
        tree = ast.parse(source, filename=relative)
        imports = imported_roots(tree)
        leaves = call_leaf_names(call_names(tree))
        check(not (frozenset(imports) & GATEWAY_FORBIDDEN_IMPORT_ROOTS), relative + " structural profile forbids database/process/provider/network imports")
        check(not (leaves & PROCESS_CALL_LEAVES), relative + " structural profile forbids process-spawn call shape")
        check(not (leaves & NETWORK_CALL_LEAVES), relative + " structural profile forbids network call shape")
        check(not (leaves & PROVIDER_CALL_LEAVES), relative + " structural profile forbids provider call shape")
        check(not (leaves & DATABASE_CALL_LEAVES), relative + " structural profile forbids database connection call shape")
        if module_name in {"v29.runtime", "v29.runtime.session", "v29.runtime.worker"}:
            check("psycopg2" not in imports, module_name + " structural proof: psycopg2 import absent")
            check("connect" not in leaves, module_name + " structural proof: psycopg2 connect call absent")


def check_cordis_port_protocols() -> None:
    relative = "v29/cordis/ports.py"
    tree = ast.parse((ROOT / relative).read_text(encoding="utf-8"), filename=relative)
    classes = {node.name: node for node in tree.body if isinstance(node, ast.ClassDef)}
    expected = {
        "CordisCommandPort": {"execute"},
        "CordisQueryPort": {"query"},
        "CordisDriverPort": {"prepare", "finish"},
        "CordisSessionCommandPort": {"send"},
    }
    check(set(expected) <= set(classes), "Cordis command/query/driver/session protocols are declared")
    for name, method_names in expected.items():
        bases = [ast.unparse(base) for base in classes[name].bases]
        check("Protocol" in bases, name + " is a typing.Protocol")
        methods = {node.name: node for node in classes[name].body if isinstance(node, ast.FunctionDef)}
        check(set(methods) == method_names, name + " has the exact pure protocol method set")
        for method in methods.values():
            check(
                len(method.body) == 1
                and isinstance(method.body[0], ast.Expr)
                and isinstance(method.body[0].value, ast.Constant)
                and method.body[0].value.value is Ellipsis,
                name + "." + method.name + " remains declaration-only",
            )
    imports = frozenset(imported_roots(tree))
    check(not (imports & (DATABASE_IMPORT_ROOTS | GATEWAY_FORBIDDEN_IMPORT_ROOTS)), "Cordis ports do not import database/network/provider/process modules")


def run_checks(profile: str = "g4") -> None:
    # G4 implements the runtime, so the historical G1 inert AST snapshot is
    # archived in check_static_inert_runtime_ast and the live structural profile
    # (no database/provider/network/process imports or connection calls) is
    # used for both the default and --profile g1-r commands.
    if profile == "g1-inert-archive":
        check_static_inert_runtime_ast()
    else:
        check_structural_runtime_ast()
    check_cordis_port_protocols()
    check_dynamic_imports_do_not_open_psycopg2()


def main() -> int:
    args = sys.argv[1:]
    if args == []:
        profile = "g4"
    elif args in (["--profile", "g1-r"], ["--profile=g1-r"]):
        profile = "g1-r"
    elif args in (["--profile", "g4"], ["--profile=g4"]):
        profile = "g4"
    elif args in (["--profile", "g1-inert-archive"], ["--profile=g1-inert-archive"]):
        profile = "g1-inert-archive"
    else:
        print("usage: python v29/tests/test_session.py [--profile g1-r|g4|g1-inert-archive]", file=sys.stderr)
        return 2
    run_checks(profile)
    print(f"[passed] v29 session {profile} checks; cases={CASES}; gateless=true; vectors_pass=0")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
