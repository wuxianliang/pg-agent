#!/usr/bin/env python3
"""Static M1+M2 production-boundary and exact-file inventory gate.

No database or network is opened.  The allowlist is the exact §7.1 M1 file set
plus the §7.2 M2 and §7.3 M3 additions; adding an unlisted V28 source file fails closed.
"""
from __future__ import annotations

import ast
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

M1_PATHS = frozenset({
    "v28/__init__.py",
    "v28/contracts.py",
    "v28/domain/state_machine.py",
    "v28/storage/schema.sql",
    "v28/storage/migrations.py",
    "v28/storage/repository.py",
    "v28/control/commands.py",
    "v28/control/ownership.py",
    "v28/control/eligibility.py",
    "v28/composition.py",
    "v28/tests/harness.py",
    "v28/tests/test_inventory.py",
    "v28/tests/test_contracts.py",
    "v28/tests/test_state_machine.py",
    "v28/tests/test_storage.py",
    "v28/tests/test_migrations.py",
    "v28/README.md",
    "docs/reviews/v28-conformance-matrix-2026-12-08.md",
    "docs/reviews/v28-deviation-ledger-2026-12-08.md",
})
M2_PATHS = frozenset({
    "v28/control/dispatch.py", "v28/control/recovery.py", "v28/control/quota.py",
    "v28/adapters/v27.py", "v28/tests/test_vertical_slice.py",
})
M3_PATHS = frozenset({
    "v28/control/quiescence.py", "v28/control/evidence.py", "v28/control/gates.py",
    "v28/control/lifecycle.py", "v28/control/settlement.py", "v28/control/exporting.py",
    "v28/control/export_service.py", "v28/control/internal.py",
    "v28/api/__init__.py", "v28/api/cli.py",
    "v28/tests/test_git_export.py", "v28/tests/test_cli.py",
    "docs/reviews/v28-egm-review-2026-12-08.md",
})
M1_PATHS = M1_PATHS | M2_PATHS | M3_PATHS
M1_V28_PATHS = frozenset(path for path in M1_PATHS if path.startswith("v28/"))
M1_REVIEW_PATHS = frozenset(path for path in M1_PATHS if path.startswith("docs/"))
PRODUCTION = tuple(sorted(
    path for path in (ROOT / "v28").rglob("*.py")
    if "tests" not in path.relative_to(ROOT / "v28").parts
))
STORAGE = {ROOT / "v28/storage/repository.py", ROOT / "v28/storage/migrations.py"}
DRIVER_ROOTS = {"psycopg", "psycopg2", "pg8000", "asyncpg", "psycopg_pool"}
NETWORK_ROOTS = {
    "socket", "urllib", "requests", "httpx", "aiohttp", "http", "ftplib",
    "telnetlib", "smtplib", "xmlrpc",
}
PROCESS_ROOTS = {"subprocess", "multiprocessing", "pty"}
PROCESS_CALLS = {
    "Popen", "system", "popen", "fork", "forkpty", "startfile",
    "spawnl", "spawnle", "spawnlp", "spawnlpe", "spawnv", "spawnve",
    "spawnvp", "spawnvpe", "execl", "execle", "execlp", "execlpe",
    "execv", "execve", "execvp", "execvpe",
}
FORBIDDEN_SQL_SCHEMA = re.compile(r"\b(?:v24(?:_fake)?|v27)\s*\.")
MIGRATION_STATEMENT_NAMES = {
    "_SERVER_MAJOR_QUERY", "_ROLE_LAYOUT_QUERY", "_GROUP_MEMBERSHIP_QUERY",
    "_LOGIN_STATE_QUERY", "_CATALOG_QUERY", "_SCHEMA_OID_QUERY",
    "_MIGRATION_TABLE_QUERY", "_MARKER_QUERY", "_INSERT_MARKER",
    "_GRANT_DATABASE_CREATE", "ddl_text",
}
CASES = 0


def check(condition: bool, message: str) -> None:
    global CASES
    CASES += 1
    if not condition:
        raise AssertionError(message)


def module_name(path: Path) -> str:
    return ".".join(path.relative_to(ROOT).with_suffix("").parts)


def imported_modules(tree: ast.AST) -> set[str]:
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.add(node.module)
    return names


def _v28_files() -> set[str]:
    return {
        path.relative_to(ROOT).as_posix()
        for path in (ROOT / "v28").rglob("*")
        if path.is_file()
        and "__pycache__" not in path.relative_to(ROOT / "v28").parts
        and path.suffix != ".pyc"
    }


def _check_sql_text(statement: str, label: str) -> None:
    # Quoted schema identifiers have the same authority as unquoted ones.
    check(not FORBIDDEN_SQL_SCHEMA.search(statement.replace('"', "")),
          f"{label}: V24/V27 private schema SQL")


def check_repository_sql(path: Path, tree: ast.AST) -> None:
    # Inspect fixed SQL maps as well as execute() arguments so a private schema
    # reference cannot hide in _CREATE_GROUP_SQL/_GRANT_EDGE_SQL indirection.
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            _check_sql_text(node.value, f"{path.name}:{node.lineno}")
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
            continue
        if node.func.attr != "execute" or not node.args:
            continue
        statement = node.args[0]
        label = f"{path.name}:{node.lineno}"
        if path.name == "migrations.py":
            # Bootstrap identifiers come only from the frozen role/edge maps;
            # ddl_text comes only from the digest-checked schema.sql bytes.
            allowed = (
                isinstance(statement, ast.Constant) and isinstance(statement.value, str)
            ) or (
                isinstance(statement, ast.Name) and statement.id in MIGRATION_STATEMENT_NAMES
            ) or (
                isinstance(statement, ast.Subscript)
                and isinstance(statement.value, ast.Name)
                and statement.value.id in {"_CREATE_GROUP_SQL", "_GRANT_EDGE_SQL"}
                and isinstance(statement.slice, ast.Name)
                and statement.slice.id in {"role", "edge"}
            )
            check(allowed, f"{label} untrusted SQL interpolation")
            if isinstance(statement, ast.Constant) and isinstance(statement.value, str):
                _check_sql_text(statement.value, label)
            continue
        check(isinstance(statement, ast.Constant) and isinstance(statement.value, str),
              f"{label} caller-assembled SQL")
        _check_sql_text(statement.value, label)
        params = node.args[1] if len(node.args) > 1 else None
        if params is not None:
            check(isinstance(params, (ast.Tuple, ast.Name, ast.Constant)),
                  f"{label} parameters must be a fixed tuple")
        if statement.value.lstrip().upper().startswith(("INSERT", "UPDATE", "DELETE")):
            check("%s" in statement.value, f"{label} write SQL must bind values")


def main() -> int:
    actual_v28 = _v28_files()
    check(actual_v28 == M1_V28_PATHS,
          "exact M1+M2+M3 V28 file inventory mismatch: "
          f"missing={sorted(M1_V28_PATHS - actual_v28)} "
          f"unexpected={sorted(actual_v28 - M1_V28_PATHS)}")
    for relative in sorted(M1_REVIEW_PATHS):
        check((ROOT / relative).is_file(), f"required M1 review artifact missing: {relative}")

    check(bool(PRODUCTION), "production V28 Python files are absent")
    expected_production = {
        ROOT / relative for relative in M1_V28_PATHS
        if relative.endswith(".py") and not relative.startswith("v28/tests/")
    }
    check(set(PRODUCTION) == expected_production, "exact M1+M2+M3 production Python inventory mismatch")
    check(STORAGE <= set(PRODUCTION), "narrow storage modules are absent")
    for path in PRODUCTION:
        text = path.read_text(encoding="utf-8")
        tree = ast.parse(text, filename=str(path))
        imports = imported_modules(tree)
        check(not any(name.split(".")[0] in DRIVER_ROOTS for name in imports),
              f"{path.name}: production database driver import")
        check(not any(name in {"v28.tests.harness", "v28.tests"} or name.startswith("v28.tests.")
                      for name in imports), f"{path.name}: production imports test support")
        check(not any(name.split(".")[0] in NETWORK_ROOTS for name in imports),
              f"{path.name}: direct network/provider IO import")
        check(not any(name.split(".")[0] in PROCESS_ROOTS for name in imports),
              f"{path.name}: subprocess/process IO import")
        check(not any(name == "v24" or name.startswith("v24.") for name in imports),
              f"{path.name}: direct V24 adapter/host/private import")
        check(not any(name == "v27" or (name.startswith("v27.")
                      and name != "v27.session.models") for name in imports),
              f"{path.name}: unapproved V27 adapter/provider/private import")
        check(not any(name.startswith(("loopx", "gnomon", "v26")) for name in imports),
              f"{path.name}: excluded runtime dependency")
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                check(node.func.attr not in PROCESS_CALLS,
                      f"{path.name}:{node.lineno} subprocess/process IO")
                check(node.func.attr not in {"connect", "Connection"},
                      f"{path.name}:{node.lineno} raw connection exposure")
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                check(node.func.id not in {"__import__", "eval", "exec"},
                      f"{path.name}:{node.lineno} dynamic import/code execution")
        # Only storage may contain persistence statements at all.
        if path not in STORAGE:
            for node in ast.walk(tree):
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                    executor_call = (node.func.attr in {"execute", "execute_internal"}
                                     and isinstance(node.func.value, ast.Attribute)
                                     and node.func.value.attr == "executor"
                                     and isinstance(node.func.value.value, ast.Name)
                                     and node.func.value.value.id == "self")
                    service_call = (node.func.attr == "execute"
                                    and ((isinstance(node.func.value, ast.Name)
                                          and node.func.value.id == "service")
                                         or (isinstance(node.func.value, ast.Attribute)
                                             and node.func.value.attr == "service"
                                             and isinstance(node.func.value.value, ast.Name)
                                             and node.func.value.value.id == "self")))
                    cli_call = (node.func.attr == "execute"
                                and isinstance(node.func.value, ast.Name)
                                and node.func.value.id == "cli")
                    check(executor_call or service_call or cli_call or node.func.attr not in {"execute", "executemany", "executescript"},
                          f"{path.name}:{node.lineno} SQL outside storage boundary")
        else:
            check_repository_sql(path, tree)
        check("v24.command_recover" not in text and "v24.advance" not in text,
              f"{path.name}: direct V24 execution write")
        check(not any(token in text for token in (".jsonl", "journal_path", "Journal(")),
              f"{path.name}: V28-owned journal/control file")
        # m3_fixture is a closed wire/source enum value in contracts.  The
        # forbidden boundary is a producer capability or scratch import, not
        # the declarative source discriminator itself.
        check("m3_fixture_producer" not in text and "fixture_producer" not in text,
              f"{path.name}: fixture proof producer in production")
    schema = (ROOT / "v28/storage/schema.sql").read_text(encoding="utf-8")
    _check_sql_text(schema, "schema.sql")
    check("CREATE SCHEMA v28 AUTHORIZATION v28_owner" in schema, "schema owner missing")
    check("position(chr(92) in normalized_path)" in schema, "single-backslash guard missing")
    for table in ("dispatch_intents", "dispatch_attempts", "quota_reservations", "quota_events",
                  "evidence_refs", "gate_results", "gate_result_evidence", "debt_proof_records"):
        check(f"CREATE TABLE v28.{table}" in schema, f"required storage table missing: {table}")
    print(f"[passed] V28 M1+M2+M3 exact inventory and production boundary; "
          f"files={len(M1_V28_PATHS)} production={len(PRODUCTION)} cases={CASES}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
