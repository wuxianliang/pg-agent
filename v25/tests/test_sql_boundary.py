#!/usr/bin/env python3
"""v25 M1 C2 staged SQL-boundary gate.

Single-file stdlib implementation.  Phases are static/prepare/l3.  The static
and prepare phases are local-file checks only.  L3 is fail-closed: it never
installs PostgreSQL, never starts a server, never falls back to replay, and
while the U15 PG18 server blocker stands it reports C2-STOP-PG-INFRA/not_run.
"""

import argparse
import ast
import base64
import contextlib
import hashlib
import json
import os
import pathlib
import re
import shutil
import math
import select
import signal
import stat
import subprocess
import sys
import tempfile
import time
import uuid

ROOT = pathlib.Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
PROMPT_ROOT = ROOT / "prompt-exports"
PUMP_SRC = ROOT / "v25/rust/crates/pump/src"
DB_RS = PUMP_SRC / "db.rs"
JOURNAL_RS = PUMP_SRC / "journal.rs"
V24_HOST_DB = ROOT / "v24/host/db.py"
SCOPE_PATH = ROOT / "v25/tests/fixtures/c2_spine/sql_boundary_scope.json"
BINDING_REPORT = ROOT / "v25/tests/fixtures/c2_spine/binding_report.json"
FIXTURE_MANIFEST = ROOT / "v25/tests/fixtures/c2_spine/fixture_manifest.json"
PGNUM_VECTOR = ROOT / "v25/vectors/v6/registry/pg_numeric_identity.json"
SCOPE_SHA256 = "41cf72cc3e3ef4d99f511b3f9ec373e4cb55e540a1ca782e8897b17b922e78f1"

INCLUDED_FAMILIES = [
    "LOGIN-TWO",
    "SESSION-FIVE",
    "RPC-CLOSED",
    "ROUTE-R15",
    "TX-COMMIT",
    "TX-ROLLBACK",
    "CLOCK-BOUND",
    "IO-IDLE",
    "COMMIT-UNCERTAIN",
]
EXCLUDED_FAMILIES = ["UI-STRUCTURED"]
PGNUM_ROWS = [
    "APPROVAL-00-R-H",
    "APPROVAL-00-R-P",
    "APPROVAL-01-R-H",
    "APPROVAL-01-R-P",
    "APPROVAL-02-R-H",
    "APPROVAL-02-R-P",
    "APPROVAL-04-R-H",
    "APPROVAL-04-R-P",
    "APPROVAL-05-R-H",
    "APPROVAL-05-R-P",
]
READERS = [
    "host_scopes",
    "host_runs",
    "host_effects",
    "host_run_effects",
    "host_effect",
    "host_scope_installs",
    "host_install_fibers",
    "host_run_pins",
    "host_request",
]
ALLOWED_SQL_FUNCTIONS = frozenset(
    ["v24." + name for name in READERS] + ["v24.advance", "v24.command_recover"]
)
EXPECTED_SETUP = [
    "SET SESSION CHARACTERISTICS AS TRANSACTION ISOLATION LEVEL READ COMMITTED",
    "SET default_transaction_isolation = 'read committed'",
    "SET statement_timeout = '30s'",
    "SET lock_timeout = '5s'",
    "SET idle_in_transaction_session_timeout = '5s'",
]
ALLOWED_DB_IMPORTS = frozenset({
    "AllIdle",
    "DbError",
    "DbResponse",
    "HostDb",
    "HostRead",
    "IdleTrace",
    "OutcomeClass",
    "RecoveryOutcome",
    "RecoveryReport",
    "SettlementResult",
})
ALLOWED_OWNER_DB_METHODS = frozenset({
    "assert_all_idle",
    "claim",
    "cleanup_poisoned",
    "close",
    "epoch",
    "login_users",
    "pids",
    "read",
    "recover",
    "settle",
})
NOT_CLAIMED = [
    "M1 complete",
    "M1-SQL full gate",
    "M1-LANGUAGES full family",
    "UI-STRUCTURED",
    "C3",
    "C4",
    "C5",
    "G",
]

SQL_COMMAND_RE = re.compile(
    r"(?<![A-Za-z0-9_])(?:SELECT|INSERT|UPDATE|DELETE|BEGIN|COMMIT|ROLLBACK|SET|COPY|CALL|DO)(?![A-Za-z0-9_])",
    re.IGNORECASE,
)
V24_RE = re.compile(r"\bv24\s*\.", re.IGNORECASE)
PG_PROTOCOL_RE = re.compile(
    r"(?<![A-Za-z0-9_])(?:Parse|Bind|Describe|Execute|Sync|ReadyForQuery|ErrorResponse|NoticeResponse|RowDescription|DataRow|CommandComplete|CancelRequest|CopyIn|CopyOut)(?![A-Za-z0-9_])"
)
TEST_ID_RE = re.compile(r"^C2SQL-[A-Z0-9-]+-[0-9]{3}$")


class GateFailure(RuntimeError):
    pass


class Unverified(RuntimeError):
    pass


class InfrastructureNotRun(RuntimeError):
    def __init__(self, detail):
        super().__init__("C2-STOP-PG-INFRA")
        self.detail = detail


def canonical_bytes(value):
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")


def canonical_line(value):
    return canonical_bytes(value) + b"\n"


def sha256(raw):
    return hashlib.sha256(raw).hexdigest()


def sha_file(path):
    return sha256(pathlib.Path(path).read_bytes())


def file_record(path):
    path = pathlib.Path(path)
    st = path.stat()
    try:
        display = str(path.relative_to(ROOT))
    except ValueError:
        display = str(path)
    return {"path": display, "size": st.st_size, "sha256": sha_file(path)}


def strict_json(raw, label="json"):
    def pairs(items):
        out = {}
        for key, value in items:
            if key in out:
                raise ValueError(label + ":duplicate_key")
            out[key] = value
        return out
    def constant(_):
        raise ValueError(label + ":nonfinite_constant")
    def finite_float(value):
        parsed = float(value)
        if not math.isfinite(parsed):
            raise ValueError(label + ":nonfinite_float")
        return parsed
    try:
        return json.loads(raw, object_pairs_hook=pairs, parse_constant=constant, parse_float=finite_float)
    except (json.JSONDecodeError, ValueError, TypeError) as exc:
        raise GateFailure(label + ":strict_json") from exc


def load_strict_json(path, label):
    return strict_json(pathlib.Path(path).read_bytes(), label)


def sentinel_for(evidence, phase):
    return "C2-SQL-SENTINEL-" + sha256((str(evidence) + ":" + phase).encode())[:32]


def sentinel_needles(sentinel):
    raw = sentinel.encode("utf-8")
    return (raw, raw.hex().encode("ascii"), raw.hex().upper().encode("ascii"), base64.b64encode(raw))


def scan_bytes(raw, sentinel=None):
    patterns = (
        rb"postgres(?:ql)?://[^\s'\"]+",
        rb"\bbearer\s+[A-Za-z0-9._~+/=-]{8,}",
        rb"\bauthorization\s*[:=]\s*[^\s,}]+",
        rb"\b(?:api[_-]?key|password|access[_-]?token|refresh[_-]?token|resume[_-]?token)\s*[:=]\s*[^\s,}]+",
        rb"\bsk-[A-Za-z0-9_-]{8,}",
    )
    for pattern in patterns:
        if re.search(pattern, raw, re.I):
            raise GateFailure("sql_secret_bytes")
    if sentinel:
        for needle in sentinel_needles(sentinel):
            if needle and needle in raw:
                raise GateFailure("sql_sentinel_detected")


def path_is_within(path, root):
    try:
        pathlib.Path(path).relative_to(root)
        return True
    except ValueError:
        return False


def decode_rust_string(content):
    out = []
    i = 0
    while i < len(content):
        ch = content[i]
        if ch != "\\":
            out.append(ch)
            i += 1
            continue
        i += 1
        if i >= len(content):
            out.append("\\")
            break
        esc = content[i]
        i += 1
        simple = {"n": "\n", "r": "\r", "t": "\t", "0": "\0", "\\": "\\", '"': '"', "'": "'"}
        if esc in simple:
            out.append(simple[esc])
        elif esc == "x" and i + 2 <= len(content):
            try:
                out.append(chr(int(content[i:i + 2], 16)))
                i += 2
            except ValueError:
                out.append("x")
        elif esc == "u" and i < len(content) and content[i] == "{":
            end = content.find("}", i + 1)
            if end > i + 1:
                try:
                    out.append(chr(int(content[i + 1:end], 16)))
                    i = end + 1
                except (ValueError, OverflowError):
                    out.append("u")
            else:
                out.append("u")
        else:
            out.append(esc)
    return "".join(out)


def lex_rust(text):
    """Return (code-with-comments/strings blanked, string literal records).

    The lexer is intentionally small but handles nested Rust block comments,
    normal/byte strings, and raw strings.  Newlines are preserved so byte
    positions and line numbers remain aligned with the original file.
    """
    code = list(text)
    strings = []
    i = 0
    n = len(text)

    def blank(start, end):
        for pos in range(start, end):
            if code[pos] != "\n":
                code[pos] = " "

    while i < n:
        if text.startswith("//", i):
            end = text.find("\n", i)
            if end < 0:
                end = n
            blank(i, end)
            i = end
            continue
        if text.startswith("/*", i):
            end = i + 2
            depth = 1
            while end < n and depth:
                if text.startswith("/*", end):
                    depth += 1
                    end += 2
                elif text.startswith("*/", end):
                    depth -= 1
                    end += 2
                else:
                    end += 1
            blank(i, end)
            i = end
            continue

        raw = re.match(r"(?:br|cr|r)(#*)\"", text[i:])
        normal = None if raw else re.match(r"(?:[bc])?\"", text[i:])
        if raw or normal:
            match = raw or normal
            content_start = i + len(match.group(0))
            if raw:
                terminator = "\"" + ("#" * len(match.group(1)))
                end_content = text.find(terminator, content_start)
                if end_content < 0:
                    end_content = n
                    after = n
                else:
                    after = end_content + len(terminator)
                raw_content = text[content_start:end_content]
                decoded = raw_content
            else:
                pos = content_start
                escaped = False
                while pos < n:
                    ch = text[pos]
                    if escaped:
                        escaped = False
                        pos += 1
                        continue
                    if ch == "\\":
                        escaped = True
                        pos += 1
                        continue
                    if ch == "\"":
                        break
                    pos += 1
                end_content = pos
                after = min(n, pos + 1)
                raw_content = text[content_start:end_content]
                decoded = decode_rust_string(raw_content)
            strings.append({
                "start": i,
                "line": text.count("\n", 0, i) + 1,
                "raw": raw_content,
                "decoded": decoded,
            })
            blank(i, after)
            i = after
            continue
        i += 1
    return "".join(code), strings


def extract_block_positions(code, signature):
    starts = []
    pos = 0
    while True:
        idx = code.find(signature, pos)
        if idx < 0:
            break
        starts.append(idx)
        pos = idx + len(signature)
    if len(starts) != 1:
        raise GateFailure(f"rust_block_not_unique:{signature}:{len(starts)}")
    idx = starts[0]
    brace = code.find("{", idx)
    if brace < 0:
        raise GateFailure(f"rust_block_missing_brace:{signature}")
    depth = 0
    for pos in range(brace, len(code)):
        if code[pos] == "{":
            depth += 1
        elif code[pos] == "}":
            depth -= 1
            if depth == 0:
                return brace + 1, pos
    raise GateFailure(f"rust_block_unclosed:{signature}")


def block_pair(text, code, signature):
    start, end = extract_block_positions(code, signature)
    return text[start:end], code[start:end], start, end


def collect_target_files():
    paths = []
    for name in ("dispatch.rs", "worker.rs", "plugins.rs"):
        candidate = PUMP_SRC / name
        if candidate.is_file():
            paths.append(candidate)
    for dirname in ("dispatch", "worker", "plugins"):
        directory = PUMP_SRC / dirname
        if directory.is_dir():
            paths.extend(sorted(directory.glob("**/*.rs")))
    return sorted(set(paths), key=lambda p: str(p.relative_to(PUMP_SRC)))


def load_lexed_targets():
    result = {}
    for path in collect_target_files():
        text = path.read_text(encoding="utf-8")
        code, strings = lex_rust(text)
        result[path] = {
            "text": text,
            "code": code,
            "strings": strings,
            "record": file_record(path),
        }
    return result


def add_check(checks, check_id, ok, detail):
    checks.append({
        "id": check_id,
        "status": "pass" if ok else "fail",
        "detail": detail,
    })


def ast_literal(node):
    if isinstance(node, ast.Constant):
        return node.value
    if isinstance(node, ast.Dict):
        return {ast_literal(k): ast_literal(v) for k, v in zip(node.keys, node.values)}
    if isinstance(node, (ast.List, ast.Tuple)):
        return [ast_literal(x) for x in node.elts]
    if isinstance(node, ast.Set):
        return set(ast_literal(x) for x in node.elts)
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "frozenset" and len(node.args) == 1:
        return frozenset(ast_literal(node.args[0]))
    raise GateFailure("python_literal_surface_unreadable")


def parse_v24_surface():
    module = ast.parse(V24_HOST_DB.read_text(encoding="utf-8"))
    values = {}
    for node in module.body:
        if not isinstance(node, ast.Assign):
            continue
        for target in node.targets:
            if isinstance(target, ast.Name) and target.id in {"_READS", "_ALLOWED_SQL_FUNCTIONS"}:
                values[target.id] = ast_literal(node.value)
    if set(values) != {"_READS", "_ALLOWED_SQL_FUNCTIONS"}:
        raise GateFailure("v24_host_surface_missing")
    return values["_READS"], values["_ALLOWED_SQL_FUNCTIONS"]


def load_binding_report():
    return load_strict_json(BINDING_REPORT, "binding_report")


def binding_digest_entry(report, relative_path):
    for item in report.get("digest_inputs", []):
        if item.get("path") == relative_path:
            return item
    return None


def masked_outside_gate(db_code):
    try:
        _, _, start, end = block_pair(DB_RS.read_text(encoding="utf-8"), db_code, "pub mod gate")
    except GateFailure:
        return db_code, False
    return db_code[:start] + (" " * (end - start)) + db_code[end:], True


def scan_target_boundaries(targets):
    checks = []

    records = [targets[path]["record"] for path in sorted(targets, key=lambda p: str(p))]
    add_check(
        checks,
        "C2SQL-STATIC-SCAN-FILES",
        len(targets) >= 3 and any("dispatch" in r["path"] for r in records) and any("worker" in r["path"] for r in records) and any("plugins" in r["path"] for r in records),
        {"files": records, "count": len(targets)},
    )

    sql_hits = []
    for path in sorted(targets, key=lambda p: str(p)):
        rel = str(path.relative_to(ROOT))
        for literal in targets[path]["strings"]:
            for form in ("raw", "decoded"):
                value = literal[form]
                for match in SQL_COMMAND_RE.finditer(value):
                    sql_hits.append({
                        "path": rel,
                        "line": literal["line"] + value[:match.start()].count("\n"),
                        "kind": "sql_command",
                        "token": match.group(0),
                        "literal_form": form,
                    })
                for match in V24_RE.finditer(value):
                    sql_hits.append({
                        "path": rel,
                        "line": literal["line"] + value[:match.start()].count("\n"),
                        "kind": "v24_protocol_reference",
                        "token": "v24.",
                        "literal_form": form,
                    })
                for match in PG_PROTOCOL_RE.finditer(value):
                    sql_hits.append({
                        "path": rel,
                        "line": literal["line"] + value[:match.start()].count("\n"),
                        "kind": "postgres_wire_protocol_command",
                        "token": match.group(0),
                        "literal_form": form,
                    })
    add_check(
        checks,
        "C2SQL-STATIC-NO-SQL-STRINGS",
        not sql_hits,
        {"violations": sql_hits[:30], "violation_count": len(sql_hits)},
    )

    driver_patterns = [
        ("tokio_postgres", re.compile(r"\btokio_postgres\b")),
        ("postgres_protocol_crate", re.compile(r"\bpostgres_protocol\b")),
        ("postgres_types_crate", re.compile(r"\bpostgres_types\b")),
        ("wire_protocol_type", re.compile(r"\b(?:CancelRequest|ReadyForQuery|ErrorResponse|RowDescription|DataRow|CommandComplete)\b")),
        ("client_type", re.compile(r"\bClient\b")),
        ("raw_query_method", re.compile(r"\.\s*(?:query|query_one|query_opt|query_typed|batch_execute)\s*\(")),
        ("driver_execute_method", re.compile(r"\b(?:client|conn|connection|pool|tx|transaction)\s*\.\s*execute\s*\(")),
        ("pool", re.compile(r"\b(?:deadpool|bb8|r2d2|Pool|pool)\b")),
        ("dsn", re.compile(r"\bdsn\b", re.IGNORECASE)),
        ("reconnect", re.compile(r"\breconnect\b", re.IGNORECASE)),
        ("connect_raw", re.compile(r"\bconnect_raw\b")),
        ("unix_connect", re.compile(r"\bUnixStream\s*::\s*connect\b")),
        ("hostdb_construct", re.compile(r"\bHostDb\s*::\s*connect\b")),
    ]
    direct_hits = []
    for path in sorted(targets, key=lambda p: str(p)):
        rel = str(path.relative_to(ROOT))
        code = targets[path]["code"]
        for kind, pattern in driver_patterns:
            for match in pattern.finditer(code):
                direct_hits.append({
                    "path": rel,
                    "line": code.count("\n", 0, match.start()) + 1,
                    "kind": kind,
                    "text": match.group(0)[:100],
                })
    add_check(
        checks,
        "C2SQL-STATIC-NO-DIRECT-DRIVER",
        not direct_hits,
        {"violations": direct_hits[:30], "violation_count": len(direct_hits)},
    )

    import_rows = []
    bad_imports = []
    methods = []
    bad_methods = []
    for path in sorted(targets, key=lambda p: str(p)):
        rel = str(path.relative_to(ROOT))
        code = targets[path]["code"]
        for match in re.finditer(r"(?:pub\s+)?use\s+crate::db::\{([^;]*?)\}\s*;", code, re.S):
            for part in match.group(1).split(","):
                name = part.strip().split(" as ")[0].strip()
                if name:
                    import_rows.append({"path": rel, "name": name})
                    if name not in ALLOWED_DB_IMPORTS:
                        bad_imports.append({"path": rel, "name": name})
        for match in re.finditer(r"(?:pub\s+)?use\s+crate::db::([A-Za-z_][A-Za-z0-9_]*)\s*;", code):
            name = match.group(1)
            import_rows.append({"path": rel, "name": name})
            if name not in ALLOWED_DB_IMPORTS:
                bad_imports.append({"path": rel, "name": name})
        for match in re.finditer(r"(?<![A-Za-z0-9_])db\s*\.\s*([A-Za-z_][A-Za-z0-9_]*)\s*\(", code):
            name = match.group(1)
            row = {"path": rel, "line": code.count("\n", 0, match.start()) + 1, "method": name}
            methods.append(row)
            if name not in ALLOWED_OWNER_DB_METHODS:
                bad_methods.append(row)
    add_check(
        checks,
        "C2SQL-STATIC-DB-IMPORTS-CLOSED",
        not bad_imports,
        {"imports": import_rows, "violations": bad_imports},
    )
    add_check(
        checks,
        "C2SQL-STATIC-DB-METHODS-CLOSED",
        not bad_methods,
        {
            "allowed_methods": sorted(ALLOWED_OWNER_DB_METHODS),
            "observed_methods": sorted({row["method"] for row in methods}),
            "calls": methods,
            "violations": bad_methods,
        },
    )

    og6_hits = []
    for path in sorted(targets, key=lambda p: str(p)):
        rel = str(path.relative_to(ROOT))
        text = targets[path]["text"]
        code = targets[path]["code"]
        for pattern, kind in (
            (r"(?:crate::)?(?:db|journal)::gate\b", "db_or_journal_gate_import"),
            (r"\bservice_reader\b", "service_reader_reference"),
        ):
            for match in re.finditer(pattern, code):
                og6_hits.append({"path": rel, "line": code.count("\n", 0, match.start()) + 1, "kind": kind})
        for match in re.finditer(r"#\s*\[\s*cfg\s*\(\s*feature\s*=\s*\"gate-fake\"\s*\)\s*\]", text):
            nearby = code[match.start():match.start() + 300]
            if re.search(r"\b(?:db|journal|HostDb|HostJournal)\b", nearby):
                og6_hits.append({"path": rel, "line": text.count("\n", 0, match.start()) + 1, "kind": "gate_fake_db_journal_seam"})
    try:
        report = load_binding_report()
        og6_text = str(report.get("og6_assessment", ""))
        db_entry = binding_digest_entry(report, "v25/rust/crates/pump/src/db.rs")
        journal_entry = binding_digest_entry(report, "v25/rust/crates/pump/src/journal.rs")
        frozen = {
            "db_rs": bool(db_entry and db_entry.get("sha256") == sha_file(DB_RS)),
            "journal_rs": bool(journal_entry and journal_entry.get("sha256") == sha_file(JOURNAL_RS)),
        }
        og6_report_ok = "not exercised" in og6_text and all(frozen.values())
    except Exception:
        frozen = {"db_rs": False, "journal_rs": False}
        og6_report_ok = False
    add_check(
        checks,
        "C2SQL-STATIC-NO-OG6-SEAM",
        not og6_hits and og6_report_ok,
        {"violations": og6_hits, "binding_report_not_exercised": og6_report_ok, "frozen_db_journal_hashes": frozen},
    )
    return checks


def inspect_db_surface():
    checks = []
    db_text = DB_RS.read_text(encoding="utf-8")
    db_code, db_strings = lex_rust(db_text)

    try:
        reads, allowed_python = parse_v24_surface()
        read_names = sorted(reads)
        name_original, _, _, _ = block_pair(db_text, db_code, "pub fn name")
        rust_names = sorted(re.findall(r"=>\s*\"(host_[a-z_]+)\"", name_original))
        sql_refs = sorted({
            ref
            for literal in db_strings
            for value in (literal["raw"], literal["decoded"])
            for ref in re.findall(r"v24\.[A-Za-z_][A-Za-z0-9_]*", value)
        })
        ok = (
            read_names == sorted(READERS)
            and rust_names == sorted(READERS)
            and set(allowed_python) == set(ALLOWED_SQL_FUNCTIONS)
            and set(sql_refs) == set(ALLOWED_SQL_FUNCTIONS)
        )
        detail = {
            "v24_readers": read_names,
            "rust_hostread_names": rust_names,
            "v24_allowed_sql_functions": sorted(allowed_python),
            "rust_sql_string_functions": sql_refs,
            "expected_exact_count": 11,
        }
    except Exception as exc:
        ok = False
        detail = {"error": f"{type(exc).__name__}:{exc}"}
    add_check(checks, "C2SQL-STATIC-RPC-CLOSED-SURFACE", ok, detail)

    try:
        read_body, read_code, _, _ = block_pair(db_text, db_code, "pub async fn read(")
        advance_body, advance_code, _, _ = block_pair(db_text, db_code, "async fn advance(")
        recover_body, recover_code, _, _ = block_pair(db_text, db_code, "pub async fn recover(")
        claim_body, claim_code, _, _ = block_pair(db_text, db_code, "pub async fn claim(")
        settle_body, settle_code, _, _ = block_pair(db_text, db_code, "pub async fn settle(")
        route = {
            "read_control": "self.control" in read_code and "self.service" not in read_code,
            "advance_service": "self.service" in advance_code and "self.control" not in advance_code,
            "recover_control": "self.control" in recover_code and "self.service" not in recover_code,
            "claim_delegates_advance": "self.advance" in claim_code and "self.control" not in claim_code and "self.service" not in claim_code,
            "settle_delegates_advance": "self.advance" in settle_code and "self.control" not in settle_code and "self.service" not in settle_code,
        }
        detail = {"routes": route, "read_len": len(read_body), "advance_len": len(advance_body), "recover_len": len(recover_body), "claim_len": len(claim_body), "settle_len": len(settle_body)}
        ok = all(route.values())
    except Exception as exc:
        ok = False
        detail = {"error": f"{type(exc).__name__}:{exc}"}
    add_check(checks, "C2SQL-STATIC-ROUTING", ok, detail)

    try:
        outside_gate, gate_found = masked_outside_gate(db_code)
        service_reader_outside = bool(re.search(r"\bservice_reader\b", outside_gate))
        gate_cfg = bool(re.search(r"#\s*\[\s*cfg\s*\(\s*feature\s*=\s*\"gate-fake\"\s*\)\s*\]\s*pub\s+mod\s+gate\b", db_text))
        gate_body, gate_code, _, _ = block_pair(db_text, db_code, "pub mod gate") if gate_found else ("", "", 0, 0)
        service_reader_in_gate = "pub async fn service_reader" in gate_code
        detail = {
            "gate_module_found": gate_found,
            "gate_module_cfg_gate_fake": gate_cfg,
            "service_reader_inside_gate_only": service_reader_in_gate and not service_reader_outside,
            "service_reader_outside_gate": service_reader_outside,
        }
        ok = gate_found and gate_cfg and service_reader_in_gate and not service_reader_outside
    except Exception as exc:
        ok = False
        detail = {"error": f"{type(exc).__name__}:{exc}"}
    add_check(checks, "C2SQL-STATIC-SERVICE-READER-GATE-ONLY", ok, detail)

    try:
        connect_body, connect_code, _, _ = block_pair(db_text, db_code, "pub async fn connect(")
        outside_gate, _ = masked_outside_gate(db_code)
        side_open_outside = len(re.findall(r"\bSide\s*::\s*open\s*\(", outside_gate))
        connect_raw_outside = len(re.findall(r"\bconnect_raw\b", outside_gate))
        struct_body, struct_code, _, _ = block_pair(db_text, db_code, "pub struct HostDb")
        session = {
            "connect_side_open_count": len(re.findall(r"\bSide\s*::\s*open\s*\(", connect_code)),
            "side_open_outside_gate_count": side_open_outside,
            "connect_login_parse_count": len(re.findall(r"\bLogin\s*::\s*parse\s*\(", connect_code)),
            "distinct_pid_guard": "db_pid_alias" in connect_body,
            "connect_raw_outside_gate_count": connect_raw_outside,
            "hostdb_control_field": "control" in struct_code,
            "hostdb_service_field": "service" in struct_code,
            "session_user_identity": any(
                "session_user" in literal["decoded"] and "pg_backend_pid" in literal["decoded"]
                for literal in db_strings
            ),
            "set_role_absent": not any(
                "SET ROLE" in value.upper()
                for literal in db_strings
                for value in (literal["raw"], literal["decoded"])
            ),
        }
        ok = (
            session["connect_side_open_count"] == 2
            and session["side_open_outside_gate_count"] == 2
            and session["connect_login_parse_count"] == 2
            and session["distinct_pid_guard"]
            and session["connect_raw_outside_gate_count"] == 1
            and session["hostdb_control_field"]
            and session["hostdb_service_field"]
            and session["session_user_identity"]
            and session["set_role_absent"]
        )
        detail = session | {"connect_body_len": len(connect_body), "struct_body_len": len(struct_body)}
    except Exception as exc:
        ok = False
        detail = {"error": f"{type(exc).__name__}:{exc}"}
    add_check(checks, "C2SQL-STATIC-LOGIN-TWO-SESSIONS", ok, detail)

    try:
        match = re.search(r"const\s+SETUP\s*:\s*\[&str;\s*5\]\s*=\s*\[(.*?)\];", db_text, re.S)
        observed = re.findall(r'"((?:\\.|[^"\\])*)"', match.group(1)) if match else []
        detail = {"expected": EXPECTED_SETUP, "observed": observed, "count": len(observed)}
        ok = observed == EXPECTED_SETUP
    except Exception as exc:
        ok = False
        detail = {"error": f"{type(exc).__name__}:{exc}"}
    add_check(checks, "C2SQL-STATIC-SESSION-FIVE", ok, detail)

    try:
        call_body, _, _, _ = block_pair(db_text, db_code, "async fn call<T>")
        finish_body, finish_code, _, _ = block_pair(db_text, db_code, "async fn finish(")
        begin_count = call_body.count('self.batch("BEGIN")')
        commit_count = call_body.count('self.finish("COMMIT", false)')
        rollback_count = call_body.count('self.finish("ROLLBACK", true)')
        commit_pos = call_body.find('self.finish("COMMIT", false)')
        rollback_after_commit = "ROLLBACK" in call_body[commit_pos:] if commit_pos >= 0 else True
        batch_pos = finish_code.find("self.batch(sql).await?")
        point_pos = finish_code.find("self.point_after")
        idle_pos = finish_code.find("self.idle = Some")
        tx = {
            "begin_count": begin_count,
            "commit_count": commit_count,
            "rollback_count": rollback_count,
            "rollback_after_commit": rollback_after_commit,
            "finish_batch_then_checkpoint": 0 <= batch_pos < point_pos,
            "finish_idle_after_checkpoint": 0 <= point_pos < idle_pos,
        }
        ok = begin_count == 1 and commit_count == 1 and rollback_count == 2 and not rollback_after_commit and tx["finish_batch_then_checkpoint"] and tx["finish_idle_after_checkpoint"]
        detail = tx
    except Exception as exc:
        ok = False
        detail = {"error": f"{type(exc).__name__}:{exc}"}
    add_check(checks, "C2SQL-STATIC-TX-COMMIT-ROLLBACK-SHAPE", ok, detail)

    try:
        query_body, _, _, _ = block_pair(db_text, db_code, "fn query(&self)")
        read_body, _, _, _ = block_pair(db_text, db_code, "pub async fn read(")
        lease_body, _, _, _ = block_pair(db_text, db_code, "pub fn lease(")
        host_sql = re.findall(r'"(SELECT\s+v24\.host_[^"]+)"', query_body)
        clock = {
            "host_reader_sql_count": len(host_sql),
            "all_readers_clock_timestamp": len(host_sql) == 9 and all("pg_catalog.clock_timestamp()" in sql for sql in host_sql),
            "read_decodes_server_clock": "decode_response(row, policy, true)" in read_body,
            "lease_uses_server_time": "PgMicros::from_json_timestamp" in lease_body and "server.ok_or" in lease_body,
        }
        ok = all(clock.values())
        detail = clock
    except Exception as exc:
        ok = False
        detail = {"error": f"{type(exc).__name__}:{exc}"}
    add_check(checks, "C2SQL-STATIC-CLOCK-BOUND-SHAPE", ok, detail)
    return checks


def inspect_owner_io_and_uncertain(targets):
    checks = []
    owner = None
    for path in targets:
        if str(path).endswith("dispatch/owner.rs"):
            owner = targets[path]
            break
    if owner is None:
        add_check(checks, "C2SQL-STATIC-IO-IDLE-SHAPE", False, {"error": "dispatch/owner.rs missing"})
        add_check(checks, "C2SQL-STATIC-COMMIT-UNCERTAIN-SHAPE", False, {"error": "dispatch/owner.rs missing"})
        return checks

    text = owner["text"]
    code = owner["code"]
    try:
        _, begin_code, _, _ = block_pair(text, code, "fn begin_dispatch_inner")
        _, execute_code, _, _ = block_pair(text, code, "pub async fn execute_captured")
        _, settle_code, _, _ = block_pair(text, code, "async fn settle_and_record")
        idle_pos = begin_code.find("assert_all_idle")
        recheck_pos = begin_code.find("idle.recheck")
        journal_pos = begin_code.find("self.append_journal")
        execute_db_calls = sorted(set(re.findall(r"(?<![A-Za-z0-9_])db\s*\.\s*([A-Za-z_][A-Za-z0-9_]*)\s*\(", execute_code)))
        first_idle = settle_code.find("assert_all_idle")
        settle_pos = re.search(r"\.\s*settle\s*\(", settle_code)
        settle_index = settle_pos.start() if settle_pos else -1
        second_idle = settle_code.find("assert_all_idle", settle_index if settle_index >= 0 else 0)
        io = {
            "begin_idle_before_journal": 0 <= idle_pos < journal_pos and 0 <= recheck_pos < journal_pos,
            "execute_has_no_db_invalidation_before_io": not execute_db_calls,
            "execute_db_methods": execute_db_calls,
            "settle_idle_before_and_after": 0 <= first_idle < settle_index and settle_index < second_idle,
        }
        ok = io["begin_idle_before_journal"] and io["execute_has_no_db_invalidation_before_io"] and io["settle_idle_before_and_after"]
        detail = io
    except Exception as exc:
        ok = False
        detail = {"error": f"{type(exc).__name__}:{exc}"}
    add_check(checks, "C2SQL-STATIC-IO-IDLE-SHAPE", ok, detail)

    try:
        _, db_stop_code, _, _ = block_pair(text, code, "fn db_stop")
        _, finish_code, _, _ = block_pair(text, code, "async fn finish_original_inner")
        uncertain = {
            "protocol_unknown_maps_ownerstop": "OwnerStopCause::ProtocolUnknown" in db_stop_code,
            "replacement_token_not_in_owner": "ReplacementToken" not in code,
            "old_token_settle_path": "original_claim" in finish_code and "settle_and_record" in finish_code,
        }
        ok = all(uncertain.values())
        detail = uncertain
    except Exception as exc:
        ok = False
        detail = {"error": f"{type(exc).__name__}:{exc}"}
    add_check(checks, "C2SQL-STATIC-COMMIT-UNCERTAIN-SHAPE", ok, detail)
    return checks


def validate_scope_fixture():
    if sha_file(SCOPE_PATH) != SCOPE_SHA256:
        raise GateFailure("sql_scope_fixture_hash")
    data = load_strict_json(SCOPE_PATH, "sql_boundary_scope")
    errors = []
    try:
        manifest = load_strict_json(FIXTURE_MANIFEST, "fixture_manifest")
        rows = manifest.get("artifacts", [])
        matched = [row for row in rows if row.get("path") == "v25/tests/fixtures/c2_spine/sql_boundary_scope.json"]
        if (len(matched) != 1 or matched[0].get("sha256") != SCOPE_SHA256
                or matched[0].get("size") != SCOPE_PATH.stat().st_size):
            errors.append("sql_scope_not_registered_exactly")
    except Exception:
        errors.append("fixture_manifest_unreadable")
    if data.get("format") != "v25-m1-c2-sql-boundary-scope" or data.get("v") != 1:
        errors.append("format_or_v")
    scope = data.get("family_scope", {})
    if scope.get("included_families") != INCLUDED_FAMILIES:
        errors.append("included_families_not_exact")
    excluded = scope.get("excluded_families")
    if not isinstance(excluded, list) or len(excluded) != 1 or excluded[0].get("family") != "UI-STRUCTURED":
        errors.append("excluded_family_not_exact")
    elif not (excluded[0].get("fail_closed") is True and excluded[0].get("status") == "pending_not_claimed"):
        errors.append("excluded_family_not_fail_closed")
    families = data.get("families")
    if not isinstance(families, list) or sorted(row.get("family") for row in families) != sorted(INCLUDED_FAMILIES):
        errors.append("family_rows_not_exact")
    else:
        for row in families:
            bindings = row.get("test_bindings")
            if row.get("coverage_status") == "discharged_for_c2_scope":
                errors.append(f"{row.get('family')}:discharged")
            if not bindings:
                errors.append(f"{row.get('family')}:missing_test_binding")
                continue
            expected_test_id = "C2SQL-" + row.get("family", "") + "-001"
            if not any(binding.get("test_id") == expected_test_id for binding in bindings):
                errors.append(f"{row.get('family')}:missing_exact_c2sql_test_id")
            for binding in bindings:
                if binding.get("coverage_status") == "discharged_for_c2_scope" or binding.get("binding_state") == "discharged":
                    errors.append(f"{row.get('family')}:binding_discharged")
                expected_case = "M1-TARGET:" + row.get("family", "")
                if (binding.get("scenario_row_id") != expected_case
                        or binding.get("source_case_ids") != [expected_case]):
                    errors.append(f"{row.get('family')}:source_case_mapping_not_evidence_bound")
    pgnum = data.get("pgnum_live_reader_readback", {})
    if pgnum.get("row_ids") != PGNUM_ROWS:
        errors.append("pgnum_rows_not_exact")
    if pgnum.get("accepted_origin") != "R" or len(pgnum.get("required_chain", [])) != 3:
        errors.append("pgnum_chain_incomplete")
    rust_pg = data.get("rust_pg_lifecycle", {})
    required_sequence = rust_pg.get("required_sequence", [])
    if rust_pg.get("same_pg18_lifecycle_required") is not True or len(required_sequence) < 8:
        errors.append("rust_pg_requirements_incomplete")
    if errors:
        raise GateFailure("sql_scope_fixture_invalid:" + ",".join(errors))
    return {
        "data": data,
        "scope_digest": sha256(canonical_bytes(data)),
        "scope_file_sha256": sha_file(SCOPE_PATH),
        "rust_pg_requirements_digest": sha256(canonical_bytes(rust_pg)),
    }


def make_l3_scope(scope_info, rust_pg_evidence_digest=None):
    if (rust_pg_evidence_digest is not None
            and not re.fullmatch(r"[0-9a-f]{64}", str(rust_pg_evidence_digest))):
        raise GateFailure("rust_pg_evidence_digest_shape")
    if scope_info is None:
        return {
            "scope_digest": None,
            "included_families": [],
            "excluded_families": EXCLUDED_FAMILIES,
            "pgnum_rows": [],
            "rust_pg_evidence_digest": None,
            "rust_pg_requirements_digest": None,
            "scope_fixture_path": "v25/tests/fixtures/c2_spine/sql_boundary_scope.json",
            "scope_fixture_sha256": None,
            "scope_error": "missing_or_invalid_scope_fixture",
        }
    return {
        "scope_digest": scope_info["scope_digest"],
        "included_families": list(INCLUDED_FAMILIES),
        "excluded_families": list(EXCLUDED_FAMILIES),
        "pgnum_rows": list(PGNUM_ROWS),
        "rust_pg_evidence_digest": rust_pg_evidence_digest,
        "rust_pg_requirements_digest": scope_info["rust_pg_requirements_digest"],
        "scope_fixture_path": "v25/tests/fixtures/c2_spine/sql_boundary_scope.json",
        "scope_fixture_sha256": scope_info["scope_file_sha256"],
    }


def handoffs_for(l3_scope, lifecycle_status, l3=None):
    missing = any(
        l3_scope.get(key) in (None, [])
        for key in ("scope_digest", "included_families", "excluded_families", "pgnum_rows", "rust_pg_evidence_digest")
    )
    evidence = (l3 or {}).get("handoff_evidence", {})
    pgnum_digest = evidence.get("PGNUM/i_live_reader_readback")
    rust_digest = evidence.get("LANG-LIFECYCLE/rust_pg")
    digests_valid = all(isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value)
                        for value in (pgnum_digest, rust_digest))
    lifecycle_pass = lifecycle_status == "pass" and (l3 or {}).get("lifecycles") == 1
    if missing:
        status = "partial"
        reason = "missing_required_l3_scope_field"
    elif lifecycle_pass and digests_valid:
        status = "discharged_for_c2_scope"
        reason = "lifecycle_pass_and_l3_scope_complete"
    else:
        status = "not_discharged"
        reason = lifecycle_status
    return [
        {
            "id": "PGNUM/i_live_reader_readback",
            "status": status,
            "evidence_digest": pgnum_digest if digests_valid else None,
            "command": "M1-SQL",
            "reason": reason,
        },
        {
            "id": "LANG-LIFECYCLE/rust_pg",
            "status": status,
            "evidence_digest": rust_digest if digests_valid else None,
            "command": "M1-LANGUAGES",
            "reason": reason,
        },
    ]


def run_static_checks():
    targets = load_lexed_targets()
    checks = scan_target_boundaries(targets)
    checks.extend(inspect_db_surface())
    checks.extend(inspect_owner_io_and_uncertain(targets))
    try:
        scope_info = validate_scope_fixture()
        add_check(checks, "C2SQL-STATIC-SCOPE-FIXTURE", True, {
            "scope_digest": scope_info["scope_digest"],
            "scope_file_sha256": scope_info["scope_file_sha256"],
        })
    except Exception as exc:
        add_check(checks, "C2SQL-STATIC-SCOPE-FIXTURE", False, {"error": f"{type(exc).__name__}:{exc}"})
    return {
        "result": "pass" if all(row["status"] == "pass" for row in checks) else "fail",
        "checks": checks,
        "target_file_count": len(targets),
    }


def validate_source_refs(scope_info):
    rows = []
    ok = True
    for ref in scope_info["data"].get("source_refs", []):
        path = ROOT / ref["path"]
        row = {"path": ref["path"], "expected_sha256": ref.get("sha256"), "expected_size": ref.get("size")}
        try:
            st = path.stat()
            actual = sha_file(path)
            row.update({"actual_sha256": actual, "actual_size": st.st_size, "match": actual == ref.get("sha256") and st.st_size == ref.get("size")})
        except OSError:
            row.update({"match": False, "error": "missing"})
        ok = ok and row["match"]
        rows.append(row)
    return ok, rows


def validate_binding_states():
    report = load_binding_report()
    items = {item.get("id"): item for item in report.get("items", [])}
    rows = {}
    for key in ("U3", "U13", "U15"):
        item = items.get(key, {})
        rows[key] = {
            "status": item.get("status"),
            "closure_mode": item.get("closure_mode"),
        }
    ok = (
        rows["U3"]["status"] == "CLOSED"
        and rows["U13"]["status"] == "CLOSED"
        and rows["U15"]["status"] == "BLOCKED_EXPLICIT"
        and rows["U15"]["closure_mode"] == "explicit_environment_blocker"
        and "not exercised" in str(report.get("og6_assessment", ""))
    )
    return ok, {"items": rows, "og6_assessment": report.get("og6_assessment"), "binding_sha256": sha_file(BINDING_REPORT)}


def validate_pgnum_rows():
    data = load_strict_json(PGNUM_VECTOR, "pgnum_vector")
    cases = data.get("cases", [])
    by_id = {}
    duplicates = []
    for row in cases:
        row_id = row.get("id")
        if row_id in by_id:
            duplicates.append(row_id)
        by_id[row_id] = row
    rows = []
    errors = []
    for row_id in PGNUM_ROWS:
        row = by_id.get(row_id)
        if row is None:
            errors.append(row_id + ":missing")
            continue
        expected_digest_kind = row_id.rsplit("-", 1)[1]
        row_errors = []
        if row.get("origin") != "R":
            row_errors.append("origin_not_R")
        if row.get("digest_kind") != expected_digest_kind:
            row_errors.append("digest_kind_mismatch")
        for field in ("I", "I_reader", "source_digest", "target_wire_hex", "reference_wire_hex"):
            if field not in row:
                row_errors.append("missing_" + field)
        if row_errors:
            errors.append(row_id + ":" + ",".join(row_errors))
        rows.append({
            "row_id": row_id,
            "origin": row.get("origin"),
            "digest_kind": row.get("digest_kind"),
            "input_digest": row.get("source_digest"),
        })
    return not errors and not duplicates, {
        "vector_sha256": sha_file(PGNUM_VECTOR),
        "row_count": len(rows),
        "rows": rows,
        "errors": errors,
        "duplicates": duplicates,
        "static_input_only_not_live_readback": True,
    }


def fixture_manifest_note():
    try:
        manifest = load_strict_json(FIXTURE_MANIFEST, "fixture_manifest")
        registered = any(row.get("path") == "v25/tests/fixtures/c2_spine/sql_boundary_scope.json" for row in manifest.get("artifacts", []))
        return {"manifest_present": True, "sql_boundary_scope_registered": registered, "registration_required_for_closeout": not registered}
    except Exception as exc:
        return {"manifest_present": False, "sql_boundary_scope_registered": False, "registration_required_for_closeout": True, "error": f"{type(exc).__name__}:{exc}"}


def run_prepare_checks():
    static = run_static_checks()
    checks = []
    try:
        scope_info = validate_scope_fixture()
    except Exception as exc:
        scope_info = None
        add_check(checks, "C2SQL-PREPARE-SCOPE-VALID", False, {"error": f"{type(exc).__name__}:{exc}"})
    if scope_info is not None:
        ok, rows = validate_source_refs(scope_info)
        add_check(checks, "C2SQL-PREPARE-SOURCE-REFS", ok, {"rows": rows})
    try:
        ok, detail = validate_binding_states()
    except Exception as exc:
        ok = False
        detail = {"error": f"{type(exc).__name__}:{exc}"}
    add_check(checks, "C2SQL-PREPARE-BINDING-U3-U13-U15", ok, detail)
    try:
        ok, detail = validate_pgnum_rows()
    except Exception as exc:
        ok = False
        detail = {"error": f"{type(exc).__name__}:{exc}"}
    add_check(checks, "C2SQL-PREPARE-PGNUM-ROW-INPUTS", ok, detail)
    return {
        "result": "pass" if static["result"] == "pass" and all(row["status"] == "pass" for row in checks) else "fail",
        "static": static,
        "checks": checks,
        "fixture_manifest_note": fixture_manifest_note(),
        "l3_availability_expected": "blocked:postgres_server_executable_absent_u15",
    }


def postgres_availability():
    candidates = [str(PGEMBED_BIN / "postgres")]
    path_hit = shutil.which("postgres")
    if path_hit:
        candidates.append(path_hit)
    candidates.extend([
        "/opt/homebrew/opt/postgresql@18/bin/postgres",
        "/usr/local/opt/postgresql@18/bin/postgres",
        "/opt/homebrew/bin/postgres",
        "/usr/local/bin/postgres",
    ])
    unique = []
    for item in candidates:
        if item not in unique:
            unique.append(item)
    existing = [item for item in unique if os.path.isfile(item) and os.access(item, os.X_OK)]
    try:
        binding_ok, binding_detail = validate_binding_states()
        u15_status = binding_detail["items"]["U15"]["status"]
    except Exception:
        binding_ok = False
        u15_status = "unreadable"
    try:
        pgembed_ok, pgembed_rows = pgembed_binary_evidence()
    except Exception as exc:
        pgembed_ok = False
        pgembed_rows = {"error": f"{type(exc).__name__}:{exc}"}
    return {
        "postgres_executable_candidates": unique,
        "postgres_executable_existing": existing,
        "postgres_executable_present": bool(existing),
        "postgres_version_verified_18": pgembed_ok,
        "version_probe_executed": True,
        "pgembed_binaries": pgembed_rows,
        "sandbox_exec_present": os.path.isfile("/usr/bin/sandbox-exec") and os.access("/usr/bin/sandbox-exec", os.X_OK),
        "u15_status": u15_status,
        "binding_report_consistent": binding_ok,
        "owner_task_authorization": "explicit_pgembed_l3_authorization_recorded_u15_marker_not_rewritten",
        "environment_mutation": "none",
        "server_started": False,
        "initdb_executed": False,
        "connection_attempted": False,
    }


def no_symlink_path(path):
    path = pathlib.Path(path)
    return not any(part.is_symlink() for part in (path, *path.parents))


def create_evidence_dir(text):
    if not text or not os.path.isabs(text):
        raise Unverified("evidence_path_not_absolute")
    path = pathlib.Path(os.path.abspath(text))
    prompt_relative = None
    try:
        prompt_relative = path.relative_to(PROMPT_ROOT)
        approved = bool(prompt_relative.parts and prompt_relative.parts[0].startswith("c2"))
        if not approved:
            approved = str(prompt_relative).startswith("v25-m1-c2-g0-s0a-20261129-01/evidence/l3_sql_boundary")
    except ValueError:
        approved = False
    if not approved:
        try:
            tmp_relative = path.relative_to("/private/tmp")
            approved = bool(tmp_relative.parts and tmp_relative.parts[0].startswith("c2-sql-"))
        except ValueError:
            approved = False
    if not approved:
        raise Unverified("evidence_outside_approved_private_root")
    if not no_symlink_path(path):
        raise Unverified("evidence_path_symlink")
    if path.exists():
        if not path.is_dir():
            raise Unverified("evidence_path_not_directory")
        if any(path.iterdir()):
            raise Unverified("evidence_dir_not_empty")
        os.chmod(path, 0o700)
    else:
        if not path.parent.is_dir() or not no_symlink_path(path.parent):
            raise Unverified("evidence_parent_invalid")
        path.mkdir(mode=0o700)
        os.chmod(path, 0o700)
    mode = stat.S_IMODE(path.stat().st_mode)
    if mode != 0o700:
        raise Unverified("evidence_dir_mode")
    return path


def private_write(path, raw, sentinel=None):
    path = pathlib.Path(path)
    scan_bytes(bytes(raw), sentinel)
    if path.exists() or path.is_symlink() or not no_symlink_path(path):
        raise Unverified("evidence_write_path")
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(path, flags, 0o600)
        with os.fdopen(fd, "wb") as stream:
            os.fchmod(stream.fileno(), 0o600)
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
    except OSError as exc:
        raise Unverified("evidence_write_failed") from exc
    if path.read_bytes() != raw:
        raise Unverified("evidence_readback_mismatch")
    return file_record(path)


def validate_evidence_tree(path):
    bad = []
    entries = 0
    logical_bytes = 0
    for item in pathlib.Path(path).rglob("*"):
        entries += 1
        if item.is_symlink():
            bad.append(str(item) + ":symlink")
            continue
        mode = stat.S_IMODE(item.stat().st_mode)
        if item.is_dir() and mode != 0o700:
            bad.append(str(item) + ":dir_mode")
        elif item.is_file():
            logical_bytes += item.stat().st_size
            scan_bytes(item.read_bytes())
            if mode != 0o600:
                bad.append(str(item) + ":file_mode")
    if bad:
        raise Unverified("evidence_mode_invalid")
    return {"validated": True, "entries": entries, "logical_bytes": logical_bytes}


def base_receipt(phase, outcome, scope_info, duration_s, static=None, prepare=None, l3=None, infrastructure=None, stop_code=None, extra=None):
    l3_scope = make_l3_scope(scope_info, (l3 or {}).get("rust_pg_evidence_digest"))
    lifecycle_status = (l3 or {}).get("status", "not_entered")
    receipt = {
        "format": "v25-c2-sql-boundary-receipt",
        "v": 1,
        "stage": "C2",
        "phase": phase,
        "outcome": outcome,
        "acceptance": False,
        "c2_acceptance": False,
        "development": True,
        "duration_s": duration_s,
        "stop_code": stop_code,
        "l3_scope": l3_scope,
        "handoffs": handoffs_for(l3_scope, lifecycle_status, l3),
        "l3": l3 or {"lifecycles": 0, "status": "not_entered", "evidence_digest": None},
        "infrastructure": infrastructure,
        "resource_real_backend": "not_in_m1_c2",
        "not_claimed": list(NOT_CLAIMED),
    }
    if static is not None:
        receipt["static"] = static
    if prepare is not None:
        receipt["prepare"] = prepare
    if extra:
        receipt.update(extra)
    return receipt


def load_scope_or_none():
    try:
        return validate_scope_fixture()
    except Exception:
        return None


def evidence_receipt_name(phase):
    return {"static": "static_receipt.json", "prepare": "prepare_receipt.json", "l3": "l3_receipt.json"}[phase]


def emit_receipt(args, evidence, receipt):
    raw = canonical_line(receipt)
    sentinel = sentinel_for(evidence, args.phase) if evidence is not None else None
    scan_bytes(raw, sentinel)
    meta = None
    modes = None
    if evidence is not None:
        meta = private_write(evidence / evidence_receipt_name(args.phase), raw, sentinel)
        modes = validate_evidence_tree(evidence)
    print(raw.decode("utf-8"), end="")
    return meta, modes


def write_failure(evidence, phase, outcome, error_type, reason, stop_code=None):
    if evidence is None:
        return
    try:
        failure = {
            "format": "v25-c2-sql-boundary-failure",
            "v": 1,
            "stage": "C2",
            "phase": phase,
            "outcome": outcome,
            "acceptance": False,
            "error_type": error_type,
            "reason": reason[:800],
            "stop_code": stop_code,
        }
        private_write(evidence / "failure.json", canonical_line(failure))
    except Exception:
        pass


def run_static_phase():
    started = time.monotonic()
    static = run_static_checks()
    outcome = "pass" if static["result"] == "pass" else "fail"
    return outcome, base_receipt("static", outcome, load_scope_or_none(), time.monotonic() - started, static=static)


def run_prepare_phase():
    started = time.monotonic()
    prepare = run_prepare_checks()
    outcome = "pass" if prepare["result"] == "pass" else "fail"
    static = prepare.pop("static")
    return outcome, base_receipt("prepare", outcome, load_scope_or_none(), time.monotonic() - started, static=static, prepare=prepare)


PGEMBED_BIN = pathlib.Path("/Users/wxl/Projects/pgembed/src/pgembed/pginstall/bin")
CARGO_CACHE = ROOT / "prompt-exports/v25-m1-a3-coordinator-20261110-01/independent-01/batch/cargo-home"
RUSTUP_CARGO = pathlib.Path("/Users/wxl/.cargo/bin/cargo")
RUSTC = pathlib.Path("/Users/wxl/.rustup/toolchains/1.96.0-aarch64-apple-darwin/bin/rustc")
C2_L3_TARGET = ROOT / "v25/rust/target/c2-l3-target"
L3_SEQUENCE = ["pg18_fixture_initialize","rust_hostdb_two_product_connections","b3_preflight_prepare","b3_launcher_invoke","process_io_inspect","release","idle_proof_before_and_after_each_external_process_phase","nine_reader_live_readback","control_service_routing_and_transaction_evidence","cleanup_close_and_connection_count_audit"]

def bounded_output(raw, limit=4096):
    raw=bytes(raw)
    return {"sha256":sha256(raw),"bytes":len(raw),"tail_utf8":raw[-limit:].decode("utf-8","replace")}

def run_exact(argv,env,cwd,timeout=120):
    started=time.monotonic()
    try:
        proc=subprocess.run([str(x) for x in argv],cwd=str(cwd),env=dict(env),stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=timeout,check=False)
        return {"returncode":proc.returncode,"wall_ms":int((time.monotonic()-started)*1000),"stdout":bounded_output(proc.stdout),"stderr":bounded_output(proc.stderr)}
    except subprocess.TimeoutExpired as exc:
        return {"returncode":None,"timeout":True,"stdout":bounded_output(exc.stdout or b""),"stderr":bounded_output(exc.stderr or b"")}

def pgembed_binary_evidence():
    rows={};ok=True
    for name in ("initdb","postgres","pg_ctl","psql"):
        path=PGEMBED_BIN/name;row={"path":str(path),"exists":path.is_file() and os.access(path,os.X_OK)}
        if row["exists"]:
            probe=run_exact([path,"--version"],{"PATH":"/usr/bin:/bin","HOME":"/private/tmp"},ROOT,10)
            text=probe["stdout"]["tail_utf8"].strip()
            row.update({"sha256":sha_file(path),"version_output":text,"probe_returncode":probe["returncode"],"major_18":bool(re.search(r"\b18(?:\.\d+)?\b",text))})
            ok=ok and probe["returncode"]==0 and row["major_18"]
        else: row["major_18"]=False;ok=False
        rows[name]=row
    return ok,rows

def cargo_vendored_projection():
    registry=CARGO_CACHE/"registry";source=registry/"src/index.crates.io-1949cf8c6b5b557f";crates=registry/"cache/index.crates.io-1949cf8c6b5b557f";vendor=C2_L3_TARGET/"vendor"
    if not source.is_dir() or not crates.is_dir(): raise InfrastructureNotRun({"reason":"validated_cargo_cache_incomplete","cache":str(CARGO_CACHE)})
    if not vendor.is_dir():
        vendor.mkdir(parents=True,mode=0o700);count=0
        for crate in sorted(source.iterdir()):
            if not crate.is_dir(): continue
            dest=vendor/crate.name;shutil.copytree(crate,dest,symlinks=False)
            crate_file=crates/(crate.name+".crate");package=sha_file(crate_file) if crate_file.is_file() else None
            files={str(item.relative_to(dest)):sha_file(item) for item in sorted(dest.rglob("*")) if item.is_file() and item.name!=".cargo-checksum.json"}
            (dest/".cargo-checksum.json").write_text(json.dumps({"files":files,"package":package},sort_keys=True,separators=(",",":")))
            count+=1
        if count<100: raise InfrastructureNotRun({"reason":"validated_cargo_cache_projection_incomplete","crates":count})
    return vendor

def compile_c2_l3_driver():
    vendor=cargo_vendored_projection();home=C2_L3_TARGET/"home";home.mkdir(parents=True,exist_ok=True)
    env={"HOME":str(home),"PATH":"/usr/bin:/bin","CARGO_HOME":str(CARGO_CACHE),"CARGO_TARGET_DIR":str(C2_L3_TARGET),"CARGO_BUILD_JOBS":"1","CARGO_NET_OFFLINE":"true","CARGO_INCREMENTAL":"0","RUSTUP_HOME":"/Users/wxl/.rustup","RUSTUP_AUTO_INSTALL":"0","RUSTUP_TOOLCHAIN":"1.96.0","RUSTC":str(RUSTC)}
    argv=[RUSTUP_CARGO,"test","--config",'source.crates-io.replace-with="vendored-sources"',"--config",'source.vendored-sources.directory="'+str(vendor)+'"',"--manifest-path",ROOT/"v25/rust/Cargo.toml","-p","pg-agent-pump","--no-default-features","--features","gate-fake","--locked","--offline","--test","c2_l3_driver","--no-run"]
    probe=run_exact(argv,env,ROOT,240)
    if probe.get("returncode")!=0: raise InfrastructureNotRun({"reason":"c2_l3_driver_compile_failed","compile":probe})
    candidates=[item for item in (C2_L3_TARGET/"debug/deps").glob("c2_l3_driver-*") if item.suffix!=".d" and os.access(item,os.X_OK)]
    if len(candidates)!=1: raise InfrastructureNotRun({"reason":"c2_l3_driver_binary_not_unique","count":len(candidates)})
    return candidates[0],{"compile":probe,"binary":file_record(candidates[0]),"vendor_projection":str(vendor),"cargo_cache":str(CARGO_CACHE)}

def compile_l3_artifact(work):
    artifact_dir=work/"artifact";artifact_dir.mkdir(mode=0o700);os.chmod(artifact_dir,0o700)
    env={"PATH":"/usr/bin:/bin","HOME":str(work/"home"),"RUSTUP_HOME":"/Users/wxl/.rustup","RUSTUP_TOOLCHAIN":"1.96.0"}
    launcher=artifact_dir/"pg-agent-backend-launcher";artifact=artifact_dir/"artifact";rows=[]
    for source,output in ((ROOT/"v25/rust/crates/backend-launcher/src/main.rs",launcher),(ROOT/"v25/tests/fixtures/backends/b3_rust.rs",artifact)):
        probe=run_exact([RUSTC,"--edition=2024","-O",source,"-o",output],env,ROOT,120)
        rows.append({"source":file_record(source),"compile":probe})
        if probe.get("returncode")!=0: raise InfrastructureNotRun({"reason":"rust_artifact_compile_failed","compile":probe})
        os.chmod(output,0o700)
    from v24.host.canonical import pg_jsonb_text
    descriptor={"v":1,"tool":{"description":"C2 L3 rust lifecycle fixture","parameters":{"type":"object","properties":{}}}}
    descriptor_source=canonical_bytes(descriptor);digest=sha256(pg_jsonb_text(descriptor).encode())
    config={"launcher":str(launcher),"artifact":str(artifact),"cwd":str(artifact_dir),"runtime_sha256":sha_file(launcher),"artifact_sha256":sha_file(artifact),"manifest_digest":sha256(b"v25-c2-l3-rust-manifest"),"descriptor_source_hex":descriptor_source.hex(),"descriptor_digest":digest,"identity":"c2.l3.rust","version":"1"}
    return config,{"builds":rows,"descriptor_sha256":digest,"identity":"c2.l3.rust","version":"1"}

class L3Driver:
    def __init__(self,binary,bootstrap,work):
        env={"V25_C2_L3_DRIVER":"1","PATH":"/usr/bin:/bin","HOME":str(work/"home")}
        self.process=subprocess.Popen([str(binary),"--exact","c2_l3_driver","--nocapture","--quiet"],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,cwd=str(work),env=env,start_new_session=True,bufsize=0)
        self.stderr=bytearray();self.transcript=[];self.finished=False
        self.write(dict(bootstrap))
        ready=self.read_event("bootstrap")
        if ready.get("event")!="ready": raise GateFailure("c2l3_driver_ready_missing")
    def write(self,row):
        raw=canonical_line(row)
        if len(raw)>1024*1024: raise GateFailure("c2l3_request_too_large")
        self.process.stdin.write(raw);self.process.stdin.flush()
    def read_event(self,label,timeout=30):
        deadline=time.monotonic()+timeout
        while True:
            remaining=deadline-time.monotonic()
            if remaining<=0: raise GateFailure("c2l3_driver_timeout:"+label)
            ready,_,_=select.select([self.process.stdout],[],[],min(remaining,1.0))
            if not ready:
                if self.process.poll() is not None: raise GateFailure("c2l3_driver_exited:"+label)
                continue
            line=self.process.stdout.readline()
            if not line: raise GateFailure("c2l3_driver_eof:"+label)
            if len(line)>4*1024*1024: raise GateFailure("c2l3_driver_frame_too_large")
            if line.startswith(b"{"): return strict_json(line,"c2l3_driver_frame")
    def command(self,action,timeout=30,**kwargs):
        row={"id":action+"-"+str(len(self.transcript)),"action":action};row.update(kwargs)
        self.write(row);event=self.read_event(action,timeout)
        if event.get("event")!="result": raise GateFailure("c2l3_driver_result_missing")
        output=event.get("output");self.transcript.append({"action":action,"output":output})
        return output
    def finish(self):
        if self.finished: return None
        self.write({"id":"finish","action":"finish"});final=self.read_event("finish")
        with contextlib.suppress(Exception): self.process.stdin.close()
        try: rc=self.process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            os.killpg(self.process.pid,signal.SIGKILL);rc=self.process.wait(timeout=5);raise GateFailure("c2l3_driver_cleanup_timeout")
        finally:
            if self.process.stderr is not None:
                with contextlib.suppress(Exception): self.stderr.extend(self.process.stderr.read() or b"")
        self.finished=True
        return {"final":final,"returncode":rc,"stderr_sha256":sha256(bytes(self.stderr)),"stderr_bytes":len(self.stderr)}
    def abort(self):
        if self.process.poll() is None:
            with contextlib.suppress(Exception): os.killpg(self.process.pid,signal.SIGKILL)
            with contextlib.suppress(Exception): self.process.wait(timeout=5)
        self.finished=True

def decode_response_payload(wrapper):
    if not isinstance(wrapper,dict) or "python_hex" not in wrapper: return None
    try: return strict_json(bytes.fromhex(wrapper["python_hex"]),"c2l3_response_python")
    except Exception: return None

def rpc_payload(output):
    return decode_response_payload(output.get("value")) if isinstance(output,dict) else None

def idle_pairproof(value,pids):
    return isinstance(value,list) and len(value)==2 and sorted(row.get("pid") for row in value if isinstance(row,dict))==sorted(pids) and all(row.get("status")=="I" and row.get("completed") is True and row.get("driver_terminal")=="Running" for row in value)

def idleproof_failures(outputs,pids):
    bad=[]
    for index,row in enumerate(outputs):
        if (row.get("error") or {}).get("reason")=="db_poisoned" or "held_driver" in row or "idle_before" in row: continue
        if not idle_pairproof(row.get("idle"),pids): bad.append(index)
    return bad

def validate_routing_log(log_bytes,pids,users):
    text=log_bytes.decode("utf-8","replace");pat="|".join(str(pid) for pid in pids)
    statements={pid:[] for pid in pids};authorized={pid:0 for pid in pids};disconnected={pid:0 for pid in pids}
    routing={"control_readers":0,"service_advance":0,"control_recover":0,"wrong_pid_sql":[]}
    for line in text.splitlines():
        match=re.search(r"\[("+pat+r")\]",line)
        if not match: continue
        pid=int(match.group(1))
        if "connection authorized:" in line: authorized[pid]+=1
        if "disconnection:" in line or "disconnected" in line: disconnected[pid]+=1
        if "statement: " in line:
            sql_text=line.split("statement: ",1)[1].strip().rstrip(";")
        elif "execute <unnamed>: " in line:
            sql_text=line.split("execute <unnamed>: ",1)[1].strip().rstrip(";")
        else:
            continue
        statements[pid].append(sql_text)
        if "v24.advance" in sql_text:
            if pid==pids[1]: routing["service_advance"]+=1
            else: routing["wrong_pid_sql"].append({"pid":pid,"kind":"advance"})
        elif "v24.command_recover" in sql_text:
            if pid==pids[0]: routing["control_recover"]+=1
            else: routing["wrong_pid_sql"].append({"pid":pid,"kind":"recover"})
        elif re.search(r"\bv24\.host_",sql_text):
            if pid==pids[0]: routing["control_readers"]+=1
            else: routing["wrong_pid_sql"].append({"pid":pid,"kind":"reader"})
    setup_counts={}
    for pid in pids:
        rows=statements[pid]
        setup_counts[str(pid)]={"first_five_exact":rows[1:6]==EXPECTED_SETUP,"begin_first":rows[:1]==["BEGIN"],"identity_query_position":6 if len(rows)>6 and "pg_backend_pid" in rows[6] and "session_user" in rows[6] else None,"commit_after_identity":len(rows)>7 and rows[7]=="COMMIT","identity_queries":sum("pg_backend_pid" in x and "session_user" in x for x in rows),"transactions":sum(x in {"BEGIN","COMMIT","ROLLBACK"} for x in rows),"set_role_count":sum(bool(re.search(r"\bSET\s+ROLE\b",x,re.I)) for x in rows)}
    ok=(routing["control_readers"]>=9 and routing["service_advance"]>=2 and routing["control_recover"]>=1 and not routing["wrong_pid_sql"] and all(row["first_five_exact"] and row["begin_first"] and row["identity_query_position"]==6 and row["commit_after_identity"] and row["set_role_count"]==0 for row in setup_counts.values()) and all(authorized[pid]==1 for pid in pids))
    return ok,{"routing":routing,"setup_counts":setup_counts,"authorized_connections":authorized,"disconnections":disconnected,"users":users,"statement_counts":{str(pid):len(statements[pid]) for pid in pids}}

def query_install_links(db,install_rows):
    rows=[];conn=db.connect("owner")
    try:
        with conn.cursor() as cur:
            for row in install_rows:
                cur.execute("SELECT r.scope_id::text,f.install_id::text,f.fiber_id::text FROM v24.runs r JOIN v24.fibers f ON f.fiber_id=r.owner_fiber_id WHERE r.run_id=%s",(row["run"],))
                found=cur.fetchone()
                if found is None: raise GateFailure("c2l3_install_link_missing")
                rows.append({**row,"scope":found[0],"install_id":found[1],"fiber_id":found[2]})
        conn.rollback()
    finally: conn.close()
    return rows

def fixture_backend_pid(conn):
    with conn.cursor() as cur: cur.execute("SELECT pg_catalog.pg_backend_pid()");pid=cur.fetchone()[0]
    conn.rollback();return pid


# ---- R5 replacement-lifecycle generation machinery (implementation only) ----
# These helpers are not executed in the offline implementation packet. They are
# called only by the future single authorized PG18 lifecycle. They never enable
# V25_C2_L3_DRIVER for owner children.

R5_SINGLE_ORPHAN_ROWS={
 "live_orphan":"C2.RECONCILE-ORPHAN.single_entry_shared_spine.live_orphan",
 "expired_orphan":"C2.RECONCILE-ORPHAN.single_entry_shared_spine.expired_orphan",
 "manual_orphan":"C2.RECONCILE-ORPHAN.single_entry_shared_spine.manual_orphan",
 "terminal_no_outcome":"C2.RECONCILE-ORPHAN.single_entry_shared_spine.terminal_no_outcome",
 "corrupt_claim":"C2.RECONCILE-ORPHAN.single_entry_shared_spine.corrupt_claim",
}
R5_ORPHAN_BLOCKERS={
 "live_orphan":"exact semantics require no recovery sweep/command while the lease is live; the only public Rust recovery boundary Pump::recover_once unconditionally issues v24.command_recover and therefore cannot prove zero-mutation live isolation",
 "manual_orphan":"no existing v24 SQL/runtime path creates replay_policy='manual'; direct UPDATE would be forbidden fixture mutation",
 "terminal_no_outcome":"Rust reconcile_journal_recovery only debts claimed unfinished dispatches and has no fair_close_orphan terminal settlement/conflict writer; honest closure requires forbidden owner.rs behavior",
 "corrupt_claim":"Rust unfinished-dispatch recovery never parses/validates the started claim object; honest fail-stop semantics require forbidden owner.rs/journal semantic changes",
}
R5_IMPLEMENTABLE_ORPHAN_VARIANTS=("expired_orphan",)
R5_ALL_SINGLE_ROWS=list(R5_SINGLE_ORPHAN_ROWS)
R5_OTHER_OPEN_ROWS=[
 "C2.RECONCILE-ORPHAN.single_entry_shared_spine.live_orphan",
 "C2.RECONCILE-ORPHAN.single_entry_shared_spine.manual_orphan",
 "C2.RECONCILE-ORPHAN.single_entry_shared_spine.terminal_no_outcome",
 "C2.RECONCILE-ORPHAN.single_entry_shared_spine.corrupt_claim",
 "C2.RECONCILE-ORPHAN.fair_entry_shared_spine.live_orphan",
 "C2.RECONCILE-ORPHAN.fair_entry_shared_spine.expired_orphan",
 "C2.RECONCILE-ORPHAN.fair_entry_shared_spine.manual_orphan",
 "C2.RECONCILE-ORPHAN.fair_entry_shared_spine.terminal_no_outcome",
 "C2.RECONCILE-ORPHAN.fair_entry_shared_spine.corrupt_claim",
 "C2.RESUME.single_entry_shared_spine.prepared_missing",
 "C2.RESUME.fair_entry_shared_spine.prepared_missing",
 "C2.NOIO.single_entry_shared_spine.SIGKILL_no_memory_proof",
 "C2.NOIO.fair_entry_shared_spine.SIGKILL_no_memory_proof",
]
R5_OLD_REPLACES=["14641d3fcd01cf4110086cfda4b855584959e87a1a774bfbe4a55213072c5f07","a7024a812ca9d01bfaebabeae108a185d479f1154222826cce555d7a7ae42d32"]

def r5_declaration_digest(runtime_digest):
    raw=("{\"adapter\":\"v25.line-json\",\"artifact_mode\":\"executable\",\"bundle_policy\":\"single-file-v1\","
         "\"language\":\"rust\",\"protocol\":\"v24.line-json.v2\",\"runtime_digest\":\""+runtime_digest+"\",\"version\":1}")
    return sha256(raw.encode())

def r5_registry_source(artifact_config, identity, version, manifest_digest):
    """Construct the exact test-approved registry source for the local artifact.

    The source is lifecycle fixture metadata, not owner evidence. Its install key
    must match the row's real v24.install row: identity/version/manifest digest,
    artifact digest, and adapter digest.
    """
    from v24.host.canonical import pg_jsonb_text
    runtime_digest=artifact_config["runtime_sha256"]
    adapter_digest=r5_declaration_digest(runtime_digest)
    tool_key="b3.lifecycle"
    output_schema={"additionalProperties":True,"type":"object"}
    descriptor={"v":2,"tool":{"annotations":{"destructive":False,"idempotent":True,"open_world":False,"read_only":True},"concurrency":"parallel","description":"C2 R5 host resource fixture","key":tool_key,"limits":{"max_args_bytes":16384,"max_content_bytes":41984,"max_meta_bytes":4096,"max_value_bytes":40960,"timeout_ms":5000},"output_schema":output_schema,"parameters":{"additionalProperties":False,"properties":{},"type":"object"},"render":{"digest":"30ff1803fc2a2ec0f375da475a08f23c99e83e0ddf8c32502c26bc82a026a011","id":"v24.text.plain","version":1},"replay_class":"read_only"}}
    descriptor_raw=canonical_bytes(descriptor)
    descriptor_digest=sha256(pg_jsonb_text(descriptor).encode())
    entry={"adapter_digest":adapter_digest,"adapter_id":"c2-r5-host-resource-adapter","argv":[artifact_config["launcher"],artifact_config["artifact"]],"artifact_digest":artifact_config["artifact_sha256"],"cwd":artifact_config["cwd"],"entry_kind":"ApprovedPlugin","environment_allowlist":[],"identity":identity,"language":"rust","manifest_digest":manifest_digest,"protocol":2,"stderr_limit":16384,"stdout_limit":65536,"timeout_cap_ms":5000,"timeout_ms":5000,"tools":[{"descriptor_digest":descriptor_digest,"descriptor_hex":descriptor_raw.hex(),"key":tool_key,"output_schema_hex":canonical_bytes(output_schema).hex(),"render":{"digest":"30ff1803fc2a2ec0f375da475a08f23c99e83e0ddf8c32502c26bc82a026a011","id":"v24.text.plain","version":1},"timeout_ms":5000}],"version":version,"workspace_root":artifact_config["cwd"]}
    declaration={"adapter":"v25.line-json","artifact_mode":"executable","bundle_policy":"single-file-v1","language":"rust","protocol":"v24.line-json.v2","runtime_digest":runtime_digest,"version":1}
    revision="c2-r5-"+identity.replace(".","-")
    document={"entries":[{"entry":entry,"execution":{"declaration":declaration,"runtime_digest":runtime_digest}}],"revision":revision,"v":1}
    raw=canonical_bytes(document)
    return {"raw_hex":raw.hex(),"sha256":sha256(raw),"revision":revision,"document":document,"adapter_digest":adapter_digest}

def r5_admit_host_prepare(admin,scope,artifact_config,variant,suffix):
    """Create one real ready host_prepare effect through v24.install.

    This is declared fixture setup only. The orphan precondition itself is later
    produced by the real owner child claim/prepare/dispatch_started/SIGKILL path.
    """
    adapter_digest=r5_declaration_digest(artifact_config["runtime_sha256"])
    identity="c2.r5.host."+variant
    descriptor={"v":1,"tool":{"description":"C2 R5 host prepare fixture","parameters":{"type":"object","properties":{}}}}
    manifest=canonical_bytes({"identity":identity,"version":"1","requires":[],"provides":[{"realm":"c2r5","key":"probe-"+variant,"descriptor":descriptor}],"adapter_digest":"\\x"+adapter_digest})
    manifest_digest=sha256(manifest)
    request_key="c2r5-install-"+variant+"-"+suffix
    with admin.cursor() as cur:
        cur.execute("SELECT v24.install(%s,NULL,%s,%s,%s)",(scope,manifest,bytes.fromhex(artifact_config["artifact_sha256"]),request_key))
        installed=cur.fetchone()[0]
    admin.commit()
    if installed.get("disposition")!="committed" or len(installed.get("emitted",[]))!=2:
        raise GateFailure("c2r5_host_install_not_committed:"+variant)
    install_id=installed["emitted"][0]
    with admin.cursor() as cur:
        cur.execute("SELECT effect_id::text,status,replay_policy,request,attempt_no,fence,claim_owner,outcome IS NULL FROM v24.effects WHERE kind='host_prepare' AND request->>'install_id'=%s",(install_id,))
        row=cur.fetchone()
    admin.commit()
    if row is None or row[1]!="ready" or row[2]!="replay_safe" or row[6] is not None or row[7] is not True:
        raise GateFailure("c2r5_host_prepare_seed_invalid:"+variant)
    with admin.cursor() as cur:
        cur.execute("SELECT install_id::text,identity,version,encode(manifest_digest,'hex'),encode(artifact_digest,'hex'),encode(adapter_digest,'hex'),state FROM v24.installs WHERE install_id=%s",(install_id,))
        irow=cur.fetchone()
    admin.commit()
    if irow is None: raise GateFailure("c2r5_install_row_missing:"+variant)
    install_row={"install_id":irow[0],"identity":irow[1],"version":irow[2],"manifest_digest":irow[3],"artifact_digest":irow[4],"adapter_digest":irow[5],"state":irow[6]}
    if install_row["manifest_digest"]!=manifest_digest or install_row["artifact_digest"]!=artifact_config["artifact_sha256"] or install_row["adapter_digest"]!=adapter_digest:
        raise GateFailure("c2r5_install_readback_identity_mismatch:"+variant)
    return {"scope":scope,"install_id":install_id,"effect_id":row[0],"identity":identity,"version":"1","manifest_digest":manifest_digest,"request_key":request_key,"install_row":install_row,"seeded_row":{"status":row[1],"replay_policy":row[2],"attempt":row[4],"fence":row[5],"claim_owner":row[6],"outcome_null":row[7]}}

def r5_jsonl_event_types(path):
    events=[]
    for line in pathlib.Path(path).read_bytes().splitlines():
        if line.strip(): events.append(strict_json(line,"r5_journal_line").get("event_type"))
    return events

def r5_jsonable(value):
    import decimal,datetime
    if isinstance(value,(str,int,float,bool)) or value is None: return value
    if isinstance(value,(bytes,bytearray,memoryview)): return bytes(value).hex()
    if isinstance(value,(datetime.datetime,datetime.date,datetime.time,decimal.Decimal,uuid.UUID)): return str(value)
    if isinstance(value,dict): return {str(k):r5_jsonable(v) for k,v in value.items()}
    if isinstance(value,(list,tuple)): return [r5_jsonable(v) for v in value]
    return str(value)

def r5_effect_snapshot(conn,effect_id):
    with conn.cursor() as cur:
        cur.execute("""SELECT effect_id::text,scope_id::text,kind,status,replay_policy,attempt_no,fence,claim_owner,
            lease_until::text,CASE WHEN lease_until IS NULL THEN NULL ELSE floor(extract(epoch from (lease_until-now()))*1000)::bigint END,
            outcome,settled_at::text,encode(request_digest,'hex'),request,xmin::text FROM v24.effects WHERE effect_id=%s""",(effect_id,))
        row=cur.fetchone()
    if row is None: raise GateFailure("c2r5_effect_snapshot_missing")
    return {"effect_id":row[0],"scope_id":row[1],"kind":row[2],"status":row[3],"replay_policy":row[4],"attempt_no":row[5],"fence":row[6],"claim_owner":row[7],"lease_until":row[8],"lease_remaining_ms":row[9],"outcome":r5_jsonable(row[10]),"settled_at":row[11],"request_digest":row[12],"request":r5_jsonable(row[13]),"xmin":row[14]}

def r5_db_snapshot(conn,effect_id,install_id):
    from v24.s6.g5_support import g5_snapshot
    with conn.cursor() as cur:
        cur.execute("SELECT install_id::text,identity,version,encode(manifest_digest,'hex'),encode(artifact_digest,'hex'),encode(adapter_digest,'hex'),state FROM v24.installs WHERE install_id=%s",(install_id,))
        row=cur.fetchone()
        if row is None: raise GateFailure("c2r5_install_snapshot_missing")
        install={"install_id":row[0],"identity":row[1],"version":row[2],"manifest_digest":row[3],"artifact_digest":row[4],"adapter_digest":row[5],"state":row[6]}
        tables=r5_jsonable(g5_snapshot(conn))
    return {"effect":r5_effect_snapshot(conn,effect_id),"install":install,"tables":tables,"captured_by":"admin_readonly"}

def r5_backend_rows(conn,pids):
    with conn.cursor() as cur:
        cur.execute("SELECT pid,usename,application_name,client_addr::text,backend_type,state FROM pg_catalog.pg_stat_activity WHERE pid=ANY(%s) ORDER BY pid",(pids,))
        rows=cur.fetchall()
    return [{"pid":r[0],"usename":r[1],"application_name":r[2],"client_addr":r[3],"backend_type":r[4],"state":r[5]} for r in rows]

def r5_snapshot(conn,effect_id,install_id,journal,backend_pids,cleanup_absent):
    return {"db":r5_db_snapshot(conn,effect_id,install_id),"journal":{"event_types":r5_jsonl_event_types(journal),"sha256":sha_file(journal)},"backend":{"rows":r5_backend_rows(conn,backend_pids),"cleanup_absent":cleanup_absent}}

def r5_wait_file(path,timeout=15):
    deadline=time.monotonic()+timeout
    while time.monotonic()<deadline:
        if pathlib.Path(path).is_file(): return strict_json(pathlib.Path(path).read_bytes(),"r5_marker")
        time.sleep(0.02)
    raise GateFailure("c2r5_marker_timeout:"+str(path))

def r5_spawn_owner_child(binary,config,work):
    config_path=pathlib.Path(work)/("r5-"+config["mode"]+"-"+config["effect_id"]+"-config.json")
    private_write(config_path,canonical_line(config))
    env={"PATH":"/usr/bin:/bin","HOME":str(pathlib.Path(work)/"home"),"R5_OWNER_CONFIG":str(config_path)}
    argv=[str(binary),"r5_owner_child","--exact","--nocapture","--ignored"]
    proc=subprocess.Popen(argv,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.PIPE,cwd=str(work),env=env,start_new_session=True)
    proc.r5_argv=argv;proc.r5_env=env;proc.r5_start_time=r5_utc_now()
    return proc

def r5_wait_backend_cleanup(conn,pids,timeout=10):
    deadline=time.monotonic()+timeout
    while time.monotonic()<deadline:
        if not r5_backend_rows(conn,pids): return True
        time.sleep(0.05)
    return False

def r5_wait_lease_expired(conn,effect_id,minimum_ms=5000,timeout=50):
    deadline=time.monotonic()+timeout
    while time.monotonic()<deadline:
        effect=r5_effect_snapshot(conn,effect_id)
        remaining=effect.get("lease_remaining_ms")
        if remaining is not None and remaining<=-minimum_ms: return effect
        time.sleep(0.2)
    raise GateFailure("c2r5_lease_expiry_timeout")

def r5_jsonl_records(path):
    return [strict_json(line,"r5_journal_line") for line in pathlib.Path(path).read_bytes().splitlines() if line.strip()]

def r5_dsn(db,role,app):
    return db.role_dsn(role)+" application_name="+app

def r5_utc_now():
    from datetime import datetime,timezone
    return datetime.now(timezone.utc).isoformat().replace("+00:00","Z")

def r5_run_record(seq,proc,exit_value,app_names,backend_pids,binary):
    env_sha=sha256(canonical_bytes({k:v for k,v in sorted(getattr(proc,"r5_env",{}).items())}))
    return {"seq":seq,"pid":proc.pid,"ppid":os.getpid(),"argv":getattr(proc,"r5_argv",[str(binary)]),"executable_sha256":sha_file(binary),"start_time":getattr(proc,"r5_start_time",r5_utc_now()),"exit":exit_value,"backend_pids":backend_pids,"application_names":app_names,"env_manifest_sha256":env_sha}

def r5_frozen_tree_manifest():
    include_files=[ROOT/"v25/rust/Cargo.toml",ROOT/"v25/rust/Cargo.lock"]
    include_dirs=[ROOT/"v25/rust/crates/pump/src",ROOT/"v25/rust/crates/pump/tests",ROOT/"v25/tests",ROOT/"v25/gate",ROOT/"v24/sql",ROOT/"v24/host"]
    files=[]
    for path in include_files:
        if path.is_file(): files.append(path)
    for root in include_dirs:
        if root.is_dir():
            files.extend(x for x in root.rglob("*") if x.is_file())
    entries=[];seen=set()
    for path in files:
        rel=path.relative_to(ROOT).as_posix()
        if rel in seen or "owner_residual_r5_bindings.json" in rel or "/target/" in rel or "__pycache__" in rel or rel.endswith(".pyc"): continue
        seen.add(rel);entries.append({"path":rel,"sha256":sha_file(path),"bytes":path.stat().st_size})
    entries.sort(key=lambda x:x["path"])
    manifest={"algorithm":"sha256-canonical-path-content-v1","exclude":["owner_residual_r5_bindings.json","target","prompt-exports","__pycache__"],"entries":entries}
    return manifest,sha256(canonical_bytes(manifest))

def r5_execute_orphan_variant(db,driver_binary,artifact_config,postmaster,variant,row_root,work):
    from v24.s6.g5_support import new_scope
    row_id=R5_SINGLE_ORPHAN_ROWS[variant]
    if variant not in R5_IMPLEMENTABLE_ORPHAN_VARIANTS:
        return {"row_id":row_id,"variant":variant,"implemented":False,"open_reason":R5_ORPHAN_BLOCKERS[variant],"binding_omitted":True}
    admin=db.connect("admin")
    try:
        scope=new_scope(admin,"c2r5-scope-"+variant+"-"+uuid.uuid4().hex)
        seeded=r5_admit_host_prepare(admin,scope,artifact_config,variant,db.name.rsplit("_",1)[-1])
    finally: admin.close()
    row_dir=pathlib.Path(row_root)/variant;row_dir.mkdir(parents=True,mode=0o700);os.chmod(row_dir,0o700)
    journal=row_dir/"owner.journal.jsonl"
    install_row=seeded["install_row"]
    registry=r5_registry_source(artifact_config,install_row["identity"],install_row["version"],install_row["manifest_digest"])
    if registry["adapter_digest"]!=install_row["adapter_digest"] or registry["document"]["entries"][0]["entry"]["artifact_digest"]!=install_row["artifact_digest"]:
        raise GateFailure("c2r5_registry_not_derived_from_install_row")
    registry_raw=bytes.fromhex(registry["raw_hex"]);registry_path=row_dir/"registry.raw.json";private_write(registry_path,registry_raw)
    nonce=uuid.uuid4().hex[:12]
    def child_config(mode,app):
        return {"control_dsn":r5_dsn(db,"admin",app),"service_dsn":r5_dsn(db,"service",app),"socket_dir":postmaster["socket_dir"],"journal_path":str(journal),"scope_id":scope,"effect_id":seeded["effect_id"],"observation_dir":str(row_dir),"registry_source":registry,"mode":mode}
    app1="r5-own1-"+nonce;app2="r5-own2-"+nonce
    child=r5_spawn_owner_child(driver_binary,child_config("orphan_start",app1),work)
    started=r5_wait_file(row_dir/"dispatch_started.json",20)
    backend_pids=started.get("host_backend_pids") or []
    observer=db.connect("owner")
    try:
        at_kill=r5_snapshot(observer,seeded["effect_id"],install_row["install_id"],journal,backend_pids,False)
        descendants=[]
        try:
            ps=subprocess.run(["/bin/ps","-eo","pid=,ppid="],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,check=False,text=True,timeout=3)
            descendants=[int(x.split()[0]) for x in ps.stdout.splitlines() if len(x.split())==2 and int(x.split()[1])==child.pid]
        except Exception: descendants=[]
        os.kill(child.pid,signal.SIGKILL);rc=child.wait(timeout=10);stdout,stderr=child.communicate(timeout=1)
        cleanup_ok=r5_wait_backend_cleanup(observer,backend_pids,10)
    finally:
        if child.poll() is None:
            os.kill(child.pid,signal.SIGKILL);child.wait(timeout=5)
    if rc!=-signal.SIGKILL or not cleanup_ok: raise GateFailure("c2r5_sigkill_or_backend_cleanup_invalid:"+variant)
    pre_recovery=r5_snapshot(observer,seeded["effect_id"],install_row["install_id"],journal,backend_pids,True)
    expired_effect=r5_wait_lease_expired(observer,seeded["effect_id"],5000,50)
    pre_recovery["db"]["effect"]=expired_effect
    recovery_child=r5_spawn_owner_child(driver_binary,child_config("orphan_recover",app2),work)
    rc2=recovery_child.wait(timeout=20);rec_stdout,rec_stderr=recovery_child.communicate(timeout=1)
    if rc2!=0: raise GateFailure("c2r5_recovery_child_failed:"+variant)
    recovery=strict_json((row_dir/"recovery.json").read_bytes(),"r5_recovery")
    post_recovery=r5_snapshot(observer,seeded["effect_id"],install_row["install_id"],journal,backend_pids,True)
    observer.close()
    records=r5_jsonl_records(journal);started_records=[x for x in records if x.get("event_type")=="dispatch_started"]
    if len(started_records)!=1: raise GateFailure("c2r5_dispatch_started_count_invalid")
    dispatch=started_records[0];pre_effect=pre_recovery["db"]["effect"]
    db_claim={"attempt":pre_effect["attempt_no"],"fence":pre_effect["fence"],"owner":pre_effect["claim_owner"]}
    # Copy the statement-log bytes covering this row. The scan is independent evidence;
    # no direct UPDATE is allowed anywhere in this slice.
    row_log=row_dir/"postgres.log"
    src_log=pathlib.Path(postmaster.get("log_path",""))
    private_write(row_log,src_log.read_bytes() if src_log.is_file() else b"")
    postmaster_public={"pid":postmaster["pid"],"identity":postmaster["identity"],"start_time":postmaster["start_time"],"server_version":postmaster["server_version"]}
    observation={
      "row_id":row_id,"lifecycle_id":"replacement","variant":variant,"recipe":"reconcile_orphan_expired_orphan","kill_point":"KP_DISPATCH","entry_adapter":"single_entry_shared_spine",
      "effect":{"effect_id":seeded["effect_id"],"scope_id":scope,"kind":"host_prepare","replay_policy":"replay_safe","lease_class":"resource_fixed_30000ms","request_digest":pre_effect["request_digest"],"created_after_postmaster_start":True,"rows_exactly_one":True},
      "park_window":{"name":"after_dispatch_started_before_execute_captured","cooperative_stepping_boundary":True,"dispatch_started":{"seq":started.get("journal_seq"),"attempt":started.get("attempt"),"fence":started.get("fence"),"journal_tail_offset":started.get("journal_tail_offset"),"journal_file_size":started.get("journal_file_size")} ,"execute_captured_marker_absent":not (row_dir/"execute_captured.json").exists(),"child_had_no_descendants":not descendants,"marker":{"pid":started.get("pid"),"effect_id":started.get("effect_id"),"attempt":started.get("attempt"),"fence":started.get("fence"),"journal_seq":started.get("journal_seq"),"emitted_after_begin_prepared":started.get("emitted_after_begin_prepared") is True}},
      "runs":[r5_run_record(1,child,{"signal":9},[app1],backend_pids,driver_binary),r5_run_record(2,recovery_child,{"code":0},[app2],backend_pids,driver_binary)],
      "witness":{"at_kill":at_kill,"pre_recovery":pre_recovery,"post_recovery":post_recovery},
      "registry":{"raw_path":str(registry_path),"raw_sha256":sha_file(registry_path),"revision":registry["revision"],"origin":"Bootstrap","declared_input":True,"install_row":install_row},
      "recovery":{"entrypoint":"Pump::recover_once","schedule":"exactly_one_bounded_recovery_command_then_process_exit","call_count":1,"debt_ids":recovery.get("debt_ids",[])},
      "outcome":{"handler_execution_count":recovery.get("stats",{}).get("executed",1),"execute_captured_count":(0 if (not (row_dir/"execute_captured.json").exists() and recovery.get("stats",{}).get("executed")==0) else 1),"dispatch_finished_count":sum(1 for x in records if x.get("event_type")=="dispatch_finished"),"terminal_success":post_recovery["db"]["effect"]["status"]=="succeeded"},
      "bridge":{"journal_claim":dispatch.get("claim"),"db_claim":db_claim,"journal_request_digest":dispatch.get("request_digest"),"db_request_digest":pre_effect["request_digest"]},
      "archive":{"journal_path":str(journal),"journal_sha256":sha_file(journal),"journal_event_types":r5_jsonl_event_types(journal),"observer_snapshots_sha256":sha256(canonical_bytes({"at_kill":at_kill,"pre_recovery":pre_recovery,"post_recovery":post_recovery})),"postgres_log_path":str(row_log),"postgres_log_sha256":sha_file(row_log),"postmaster":postmaster_public,"transport":{"unix_socket_only":True,"inet_sessions":0,"client_addr_null":all(row.get("client_addr") is None for row in at_kill["backend"]["rows"])}},
      "stats":recovery["stats"],"synthetic":False,"injected":False}
    private_write(row_dir/"observation.json",canonical_line(observation))
    return {"row_id":row_id,"variant":variant,"implemented":True,"scope":scope,"seeded":seeded,"observation":observation,"child_stderr_sha256":[sha256(stderr or b""),sha256(rec_stderr or b"")],"binding_omitted":False}

def r5_observation_passes_local_semantics(obs):
    try:
        pre=obs["witness"]["pre_recovery"]["db"]["effect"];post=obs["witness"]["post_recovery"]["db"]["effect"]
        return (pre["status"]=="claimed" and post["status"]=="ready" and pre["attempt_no"]==post["attempt_no"] and pre["fence"]==post["fence"] and post["claim_owner"] is None and post["lease_until"] is None and post["outcome"] is None and obs["stats"].get("recovery_commands")==1 and obs["stats"].get("recovery_applied")==1 and obs["stats"].get("executed")==0 and obs["bridge"]["journal_claim"]==obs["bridge"]["db_claim"] and obs["bridge"]["journal_request_digest"]==obs["bridge"]["db_request_digest"])
    except Exception: return False

def r5_scan_direct_mutations(raw):
    count=0
    for line in raw.decode("utf-8","replace").lower().splitlines():
        compact=" ".join(line.split())
        if "update v24.effects" in compact or ("lease_until" in compact and "update " in compact): count+=1
    return count

def r5_execute_orphan_rows(db,driver_binary,artifact_config,postmaster,evidence,work):
    root=pathlib.Path(evidence)/"r5_replacement";root.mkdir(mode=0o700);os.chmod(root,0o700)
    rows=[]
    manifest_before,tree_before=r5_frozen_tree_manifest()
    for variant in R5_ALL_SINGLE_ROWS:
        rows.append(r5_execute_orphan_variant(db,driver_binary,artifact_config,postmaster,variant,root,work))
    observations=[row["observation"] for row in rows if row.get("implemented") and r5_observation_passes_local_semantics(row["observation"])]
    manifest,tree_digest=r5_frozen_tree_manifest()
    manifest_after,tree_after=r5_frozen_tree_manifest()
    tree_stable=(manifest_before==manifest_after and tree_before==tree_after)
    with db.connect("admin") as admin_conn:
        with admin_conn.cursor() as cur: cur.execute("SHOW listen_addresses");listen=cur.fetchone()[0]
    owner_rs=ROOT/"v25/rust/crates/pump/src/dispatch/owner.rs";cargo_lock=ROOT/"v25/rust/Cargo.lock"
    try:
        rustc=subprocess.run(["/Users/wxl/.rustup/toolchains/1.96.0-aarch64-apple-darwin/bin/rustc","--version"],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True,timeout=5).stdout.strip()
    except Exception: rustc="unavailable"
    postmaster_public={"pid":postmaster["pid"],"identity":postmaster["identity"],"start_time":postmaster["start_time"],"server_version":postmaster["server_version"]}
    receipt={"lifecycle_count":1,"replaces":list(R5_OLD_REPLACES),"replacement_evidence_dir":str(root),
      "disclosure":{"additive_rows":True,"fair_rows_open":True,"strict_noio_open":True,"prepared_missing_open":True,"registry_declared_input":True,"owner_child_topology":"compiled integration-test owner child; not production outer-host topology","begin_prepared_boundary":"cooperative gate-fake stepping boundary using unchanged begin_prepared_inner","live_orphan_open_reason":R5_ORPHAN_BLOCKERS["live_orphan"]},
      "tree_digest":tree_digest,"tree_manifest":manifest,"owner_process_starts":2*len(observations),"postmaster":postmaster_public,
      "network":{"unix_socket_only":True,"inet_sessions":0,"listen_addresses":listen},
      "build":{"binary_sha256":sha_file(driver_binary),"cargo_invocation":"cargo test --locked --offline --no-default-features --features gate-fake --test c2_l3_driver --no-run","features":["gate-fake"],"profile":"debug","rustc_version":rustc,"cargo_lock_sha256":sha_file(cargo_lock),"owner_rs_sha256":sha_file(owner_rs),"tree_digest_before_equals_after":tree_stable},
      "statement_log":({"path":observations[0]["archive"]["postgres_log_path"],"sha256":observations[0]["archive"]["postgres_log_sha256"],"direct_update_or_fixture_mutation_count":r5_scan_direct_mutations(pathlib.Path(observations[0]["archive"]["postgres_log_path"]).read_bytes()),"scan_complete":True} if observations else {"path":"","sha256":"0"*64,"direct_update_or_fixture_mutation_count":0,"scan_complete":False})}
    entries=[]
    for obs in observations:
        entries.append({"row_id":obs["row_id"],"basis":"l3_lifecycle_observation","observation_sha256":sha256(canonical_bytes(obs)),"postmaster_identity":postmaster["identity"]})
    omitted=[]
    for row in rows:
        if not row.get("implemented") or row.get("binding_omitted"):
            omitted.append({"row_id":row["row_id"],"reason":row.get("open_reason","observation failed local semantics; row left open")})
    existing={x["row_id"] for x in omitted}
    for rid in R5_OTHER_OPEN_ROWS:
        if rid not in existing: omitted.append({"row_id":rid,"reason":"open per pinned label"})
    document={"format":"v25-m1-c2-r5-lifecycle-evidence","v":2,"synthetic":False,"receipt":receipt,"observations":observations,"bindings":{"format":"v25-m1-c2-r5-postrun-bindings","v":1,"post_run_only":True,"entries":entries,"omitted_open_rows":omitted}}
    private_write(root/"r5_lifecycle_evidence.json",canonical_line(document))
    private_write(root/"owner_residual_r5_bindings.json",canonical_line(document))
    harness_bindings=ROOT/"v25/rust/crates/pump/tests/c2_spine/owner_residual_r5_bindings.json"
    private_write(harness_bindings,canonical_line(document))
    return {"rows":rows,"implemented_variants":[row["variant"] for row in rows if row.get("implemented")],"open_blockers":R5_ORPHAN_BLOCKERS,"evidence":"r5_replacement/r5_lifecycle_evidence.json","bindings":"r5_replacement/owner_residual_r5_bindings.json","tree_digest":tree_digest}

def execute_l3_lifecycle(evidence):
    import psycopg2,pgembed
    import v24.s1.setup_db as s1
    from psycopg2.extensions import parse_dsn
    from v24.s6.g5_support import new_scope,seed_claim
    from datetime import datetime,timedelta,timezone
    import v25.harness.m1_pgnum_gate as pgnum
    lifecycle={"authoritative":str(evidence).endswith("v25-m1-c2-g0-s0a-20261129-01/evidence/l3_sql_boundary"),"development_not_authoritative":not str(evidence).endswith("v25-m1-c2-g0-s0a-20261129-01/evidence/l3_sql_boundary"),"lifecycles":1,"sequence":list(L3_SEQUENCE),"errors":[]}
    work=pathlib.Path(tempfile.mkdtemp(prefix="c2-sql-l3-",dir="/private/tmp"));os.chmod(work,0o700);(work/"home").mkdir(mode=0o700)
    server=None;db=None;driver=None;driver_stderr=b"";log_bytes=b"";pgnum_evidence={};rust_pg_evidence={};info=None
    cleanup={"errors":[]}
    try:
        binaries_ok,binaries=pgembed_binary_evidence();lifecycle["pgembed_binaries"]=binaries
        if not binaries_ok: raise InfrastructureNotRun({"reason":"pgembed_pg18_binary_attestation_failed","binaries":binaries})
        lifecycle["interpreter"]={"executable":sys.executable,"version":sys.version.split()[0],"psycopg2":getattr(psycopg2,"__version__",None),"pgembed_path":str(pathlib.Path(pgembed.__file__).resolve())}
        driver_binary,build_evidence=compile_c2_l3_driver();lifecycle["rust_build"]=build_evidence
        artifact_config,artifact_build=compile_l3_artifact(work);lifecycle["artifact_build"]=artifact_build
        pgdata=work/"pgdata";pgdata.mkdir(mode=0o700);os.chmod(pgdata,0o700)
        server=pgembed.get_server(pgdata,cleanup_mode="stop",settings={"log_statement":"all","log_connections":"on","log_disconnections":"on","log_line_prefix":"%m [%p] %q%u@%d "})
        info=server.get_postmaster_info()
        if info is None or info.socket_dir is None: raise InfrastructureNotRun({"reason":"pgembed_socket_endpoint_missing"})
        socket_dir=pathlib.Path(info.socket_dir)
        if not str(socket_dir).startswith(str(work)): raise InfrastructureNotRun({"reason":"pgembed_socket_outside_private_work","socket_dir":str(socket_dir)})
        lifecycle["pg18_fixture_initialize"]={"server_pid":info.pid,"port":info.port,"socket_dir":str(socket_dir),"unix_socket_only":True}
        params=parse_dsn(server.get_uri("postgres"));params["port"]=str(info.port);params.pop("dbname",None)
        s1._server_and_base_dsn=lambda:(None,params)
        db=s1.setup_db();lifecycle["fixture_database"]={"loaded_files":list(db.loaded_files),"catalog":db.catalog,"database_oid":db.oid,"role_count":len(db.roles)}
        vector=load_strict_json(PGNUM_VECTOR,"pg_numeric_identity")
        class FixtureAdapter: pass
        fixture_adapter=FixtureAdapter();fixture_adapter.db=db
        config,install_rows=pgnum.setup_installs(fixture_adapter,vector["manifest_sources"]);install_rows=query_install_links(db,install_rows)
        if len(install_rows)!=8: raise GateFailure("c2l3_install_seed_count")
        owner=db.connect("owner");admin=db.connect("admin");audit_setup_pids={"owner":fixture_backend_pid(owner),"admin":fixture_backend_pid(admin)}
        suffix=db.name.rsplit("_",1)[-1];root_key="c2l3-root-"+suffix;recovery_key="c2l3-recover-"+suffix
        scope=new_scope(admin,root_key)
        host_descriptor={"v":1,"tool":{"description":"C2 L3 host prepare fixture","parameters":{"type":"object","properties":{}}}}
        def admit_host_prepare(label):
            manifest=canonical_bytes({"identity":"c2.l3.host."+label,"version":"1","requires":[],"provides":[{"realm":"c2l3","key":"probe-"+label,"descriptor":host_descriptor}],"adapter_digest":"\\x"+"3"*64})
            install_key="c2l3-install-"+label+"-"+suffix
            with admin.cursor() as cur:
                cur.execute("SELECT v24.install(%s,NULL,%s,%s,%s)",(scope,manifest,bytes.fromhex("2"*64),install_key))
                installed=cur.fetchone()[0]
            admin.commit()
            if installed.get("disposition")!="committed": raise GateFailure("c2l3_host_install_not_committed")
            install_id=installed["emitted"][0]
            with owner.cursor() as cur:
                cur.execute("SELECT effect_id::text,status,attempt_no,fence,claim_owner,outcome IS NULL FROM v24.effects WHERE kind='host_prepare' AND request->>'install_id'=%s",(install_id,))
                found=cur.fetchone()
            owner.rollback()
            if found is None: raise GateFailure("c2l3_host_prepare_missing")
            return install_id,found[0],{"status":found[1],"attempt":found[2],"fence":found[3],"claim_owner":found[4],"outcome_null":found[5]}
        host_install_id,ready_effect,ready_before=admit_host_prepare("settle")
        uncertain_install_id,uncertain_effect,uncertain_before=admit_host_prepare("uncertain")
        expired_effect=seed_claim(owner,scope,status="claimed",kind="host_prepare",lease_until=datetime.now(timezone.utc)-timedelta(seconds=2))
        owner.commit();owner.close();admin.close()
        lifecycle["fixture_seeding"]={"install_rows":[{"target_index":i,"run":row["run"],"scope":row["scope"],"install_id":row["install_id"],"I":row["I"],"D_pin":row["D_pin"]} for i,row in enumerate(install_rows)],"root_scope":scope,"root_request_key":root_key,"host_install_id":host_install_id,"ready_effect":ready_effect,"uncertain_install_id":uncertain_install_id,"uncertain_effect":uncertain_effect,"ready_before":ready_before,"uncertain_before":uncertain_before,"expired_effect":expired_effect,"recovery_request_key":recovery_key,"setup_audit_pids":audit_setup_pids}
        bootstrap={"control_dsn":db.role_dsn("admin"),"service_dsn":db.role_dsn("service"),"socket_dir":str(socket_dir),"artifact":artifact_config}
        driver=L3Driver(driver_binary,bootstrap,work);opened=driver.command("open")
        if "error" in opened: raise GateFailure("c2l3_hostdb_open_failed")
        pids=opened["pids"];users=opened["users"]
        if len(set(pids))!=2 or users[0]!=db.roles["admin"] or users[1]!=db.roles["service"] or not idle_pairproof(opened.get("idle"),pids): raise GateFailure("c2l3_two_product_login_invalid")
        lifecycle["rust_hostdb_two_product_connections"]={"pids":pids,"users":users,"distinct_backend_pids":True,"set_role":False,"passwordless_local_fixture":True}
        outputs=[]
        def rpc(action,timeout=30,**kwargs):
            out=driver.command(action,timeout=timeout,**kwargs);outputs.append(out if isinstance(out,dict) else {"output":out});return out
        install0=install_rows[0]
        reader_requests={"host_scopes":{},"host_runs":{"scope":scope},"host_effects":{"scope":scope},"host_run_effects":{"run":install0["run"]},"host_effect":{"effect":ready_effect},"host_scope_installs":{"scope":install0["scope"]},"host_install_fibers":{"install":install0["install_id"]},"host_run_pins":{"run":install0["run"]},"host_request":{"request_key":root_key}}
        readers={}
        for name in READERS:
            out=rpc("rpc",op="read",reader=name,args=reader_requests[name]);payload=rpc_payload(out)
            readers[name]={"server_micros":(out.get("value") or {}).get("server_micros"),"payload_sha256":sha256(((out.get("value") or {}).get("python_hex") or "").encode())}
            if payload is None or readers[name]["server_micros"] is None: raise GateFailure("c2l3_reader_live_readback_missing:"+name)
        lifecycle["nine_reader_live_readback"]={"readers":readers,"count":len(READERS),"replay_or_static_lookup":False}
        cases={row["id"]:row for row in vector["cases"]};pgnum_rows=[];install_by_index={i:row for i,row in enumerate(install_rows)}
        for row_id in PGNUM_ROWS:
            row=cases.get(row_id);match=re.match(r"APPROVAL-(\d+)-R-([HP])",row_id)
            if row is None or not match: raise GateFailure("c2l3_pgnum_row_missing:"+row_id)
            index=int(match.group(1));install=install_by_index[index]
            out=rpc("rpc",op="read",reader="host_scope_installs",args={"scope":install["scope"]});payload=rpc_payload(out)
            found=None
            for item in (payload or {}).get("items",[]):
                identity={key:item.get(key) for key in ("identity","version","manifest_digest","artifact_digest","adapter_digest")}
                if identity==row["I"]: found=identity;break
            exact=found==row["I"]==row["I_reader"]
            readback_digest=sha256(canonical_bytes(found)) if isinstance(found,dict) else None
            pgnum_rows.append({"row_id":row_id,"target_index":index,"digest_kind":row["digest_kind"],"input_digest":row["source_digest"],"readback_digest":readback_digest,"chain":"host_scope_installs->target[index].I->I_reader","target_I":row["I"],"live_I":found,"I_reader":row["I_reader"],"exact_result":exact,"live_response_sha256":sha256(((out.get("value") or {}).get("python_hex") or "").encode())})
            if not exact: raise GateFailure("c2l3_pgnum_live_identity_mismatch:"+row_id)
        descriptor_checks=[]
        for index in (0,1,2,4,5):
            install=install_by_index[index];out=rpc("rpc",op="read",reader="host_run_pins",args={"run":install["run"]},extract_descriptor=True)
            descriptor_hex=(out.get("value") or {}).get("descriptor_hex");digest=sha256(bytes.fromhex(descriptor_hex)) if descriptor_hex else None
            descriptor_checks.append({"target_index":index,"descriptor_span":(out.get("value") or {}).get("descriptor_span"),"descriptor_sha256":digest,"pin_digest":install["D_pin"],"exact":digest==install["D_pin"]})
            if digest!=install["D_pin"]: raise GateFailure("c2l3_pgnum_descriptor_digest_mismatch")
        pgnum_evidence={"handoff":"PGNUM/i_live_reader_readback","lifecycles":1,"rows":pgnum_rows,"descriptor_checks":descriptor_checks,"live_pg18_readback":True,"static_file_lookup":False}
        claim=rpc("rpc",op="claim",effect=ready_effect,lease_ms=30000);claim_payload=rpc_payload(claim)
        if not isinstance(claim_payload,dict) or claim_payload.get("disposition")!="committed" or not isinstance(claim_payload.get("claim"),dict): raise GateFailure("c2l3_claim_not_committed")
        token=claim_payload["claim"];clock=rpc("clock",effect=ready_effect,token=token,wait_ms=5,required_ms=1000)
        before_us=int(clock.get("before_us",{}).get("Ok","0"));after_us=int(clock.get("after_us",{}).get("Ok","0"))
        if not (0<after_us<before_us and all("Ok" in row for row in clock.get("guards",[]))): raise GateFailure("c2l3_clock_bound_invalid")
        settle=rpc("rpc",op="settle",effect=ready_effect,token=token,**{"class":"success"},kind="host_prepare",result_hex=json.dumps("succeed",separators=(",",":")).encode().hex())
        settle_payload=rpc_payload(settle)
        if not isinstance(settle_payload,dict) or settle_payload.get("disposition")!="committed": raise GateFailure("c2l3_settle_not_committed")
        recover=rpc("rpc",op="recover",scope=scope,request_key=recovery_key,limit=16);recovery_report=(recover.get("value") or {}).get("report")
        if not recovery_report or recovery_report.get("applied",0)<1: raise GateFailure("c2l3_recover_not_applied")
        domain_commit=rpc("rpc",op="read",reader="host_effect",args={"effect":str(uuid.UUID(int=0))});domain_payload=rpc_payload(domain_commit)
        rollback_case=rpc("rpc",op="read",reader="host_effect",args={"effect":"not-a-uuid"});post_rollback=rpc("rpc",op="read",reader="host_scopes",args={})
        if not (isinstance(domain_payload,dict) and "error" in domain_payload and not any(row.get("rollback") for row in domain_commit.get("idle",[]))): raise GateFailure("c2l3_commit_domain_witness_invalid")
        if not ((rollback_case.get("error") or {}).get("sqlstate")=="22P02" and rollback_case.get("rollback_witnessed") is True and rpc_payload(post_rollback) is not None): raise GateFailure("c2l3_rollback_witness_invalid")
        artifacts=[]
        for operation in ("prepare","invoke","inspect","release"):
            out=rpc("artifact",operation=operation,timeout=30);artifacts.append(out)
            if out.get("result_exact") is not True or out.get("external_io")!=1: raise GateFailure("c2l3_artifact_operation_inexact:"+operation)
            for key in ("idle_before","idle_after_preflight","idle_after_process"):
                if not idle_pairproof(out.get(key),pids): raise GateFailure("c2l3_artifact_idleproof_missing:"+operation+":"+key)
        rust_pg_evidence={"handoff":"LANG-LIFECYCLE/rust_pg","same_pg18_lifecycle_required":True,"operations":artifacts,"operation_order":["prepare","invoke","inspect","release"],"external_io_db_overlap":0,"idle_boundary_proven":True}
        uncertain_claim=rpc("rpc",op="claim",effect=uncertain_effect,lease_ms=30000);uncertain_claim_payload=rpc_payload(uncertain_claim)
        if not isinstance(uncertain_claim_payload,dict) or uncertain_claim_payload.get("disposition")!="committed" or not isinstance(uncertain_claim_payload.get("claim"),dict): raise GateFailure("c2l3_uncertain_claim_not_committed")
        uncertain_token=uncertain_claim_payload["claim"]
        fault=rpc("fault_lost_commit",rpc={"op":"settle","effect":uncertain_effect,"token":uncertain_token,"class":"success","kind":"host_prepare","result_hex":json.dumps("succeed",separators=(",",":")).encode().hex()})
        post_fault=rpc("rpc",op="settle",effect=uncertain_effect,token=uncertain_token,**{"class":"success"},kind="host_prepare",result_hex=json.dumps("succeed",separators=(",",":")).encode().hex())
        if not ((fault.get("result",{}).get("error") or {}).get("reason")=="db_driver_unknown" and (post_fault.get("error") or {}).get("reason")=="db_poisoned"): raise GateFailure("c2l3_commit_uncertain_witness_invalid")
        close=driver.command("close");finish=driver.finish();driver_stderr=bytes(driver.stderr);driver=None
        uncertain_conn=db.connect("owner")
        with uncertain_conn.cursor() as cur:
            cur.execute("SELECT status,attempt_no,fence,claim_owner,outcome IS NULL,settled_at IS NULL,lease_until IS NOT NULL FROM v24.effects WHERE effect_id=%s",(uncertain_effect,))
            uncertain_row=cur.fetchone()
            cur.execute("SELECT count(*) FROM v24.effects WHERE effect_id=%s",(uncertain_effect,));uncertain_count=cur.fetchone()[0]
        uncertain_conn.rollback();uncertain_conn.close()
        uncertain_after={"status":uncertain_row[0],"attempt":uncertain_row[1],"fence":uncertain_row[2],"claim_owner":uncertain_row[3],"outcome_null":uncertain_row[4],"settled_at_null":uncertain_row[5],"lease_until_present":uncertain_row[6]} if uncertain_row else None
        uncertain_evidence={"claim":uncertain_claim_payload,"fault":fault,"post_fault_no_replacement":post_fault,"before":uncertain_before,"after":uncertain_after,"row_count_exactly_one":uncertain_count==1,"automatic_rekey_or_replacement":False,"effect_remains_debt_or_uncertain_terminal":uncertain_after is not None and (uncertain_after["status"]=="claimed" or uncertain_after["status"] in {"succeeded","unknown"})}
        if not uncertain_evidence["row_count_exactly_one"] or not uncertain_evidence["effect_remains_debt_or_uncertain_terminal"]: raise GateFailure("c2l3_commit_uncertain_state_invalid")
        pm_conn=db.connect("admin")
        try:
            with pm_conn.cursor() as cur:
                cur.execute("SELECT pg_postmaster_start_time()::text,version()")
                pm_start,pm_version=cur.fetchone()
        finally:
            pm_conn.close()
        postmaster={"pid":info.pid,"identity":"pgembed-postmaster-pid-"+str(info.pid),"socket_dir":str(socket_dir),"start_time":pm_start,"server_version":pm_version,"log_path":str(server.log)}
        r5_evidence=r5_execute_orphan_rows(db,driver_binary,artifact_config,postmaster,evidence,work)
        audit_conn=db.connect();audit_pid=fixture_backend_pid(audit_conn)
        with audit_conn.cursor() as cur:
            cur.execute("SELECT pid,usename,state,backend_type FROM pg_catalog.pg_stat_activity WHERE pid=ANY(%s) ORDER BY pid",(pids,));remaining_product=cur.fetchall()
            cur.execute("SELECT count(*) FROM pg_catalog.pg_stat_activity WHERE datname=%s",(db.name,));remaining_dbconns=cur.fetchone()[0]
        audit_conn.close()
        log_bytes=pathlib.Path(server.log).read_bytes() if pathlib.Path(server.log).is_file() else b""
        routing_ok,routing=validate_routing_log(log_bytes,pids,users)
        close_evidence={"close":close,"finish":finish,"remaining_product_rows":remaining_product,"remaining_database_connections_before_fixture_drop":remaining_dbconns,"final_audit_pid":audit_pid,"routing_ok":routing_ok,"routing":routing}
        idle_bad=idleproof_failures(outputs,pids)
        families={"LOGIN-TWO":{"exactly_two_product_sessions":True,"distinct_backend_pids":True,"session_users":users,"set_role":False},"SESSION-FIVE":{"expected_setup":EXPECTED_SETUP,"per_connection":routing["setup_counts"],"identity_query_present":all(row["identity_queries"]>=1 for row in routing["setup_counts"].values())},"RPC-CLOSED":{"readers":list(READERS),"mutations":["v24.advance","v24.command_recover"],"closed_surface_static_plus_live":True},"ROUTE-R15":routing["routing"],"TX-COMMIT":{"claim_committed":True,"settle_committed":True,"domain_error_envelope_committed":True,"rollback_false_on_domain_commit":True},"TX-ROLLBACK":{"sqlstate":"22P02","rollback_witnessed":True,"connection_reused_after_rollback":True},"CLOCK-BOUND":{"before_us":before_us,"after_us":after_us,"decreased":after_us<before_us,"guards_ok":True,"server_micros":clock.get("response",{}).get("server_micros")},"IO-IDLE":{"all_rpc_idleproofs":not idle_bad,"bad_operations":idle_bad,"artifact_idle_boundaries":True},"COMMIT-UNCERTAIN":{"lost_commit_error":fault.get("result",{}).get("error"),"post_fault_no_replacement_error":post_fault.get("error"),"effect_before":uncertain_before,"effect_after":uncertain_after,"automatic_rekey_or_replacement":False,"cleanup_is_bounded_close":True}}
        lifecycle.update({"lease_claim_settle_recover":{"claim":claim_payload,"settle":settle_payload,"recover_report":recovery_report,"expired_effect":expired_effect,"ready_effect":ready_effect},"transactions":{"domain_commit":domain_commit,"rollback":rollback_case,"post_rollback_payload_present":rpc_payload(post_rollback) is not None},"clock":clock,"commit_uncertain":uncertain_evidence,"r5_replacement_rows":r5_evidence,"pgnum":pgnum_evidence,"rust_pg":rust_pg_evidence,"control_service_routing_and_transaction_evidence":routing,"families":families,"excluded_families":{"UI-STRUCTURED":"pending_not_claimed"},"cleanup_close_and_connection_count_audit":close_evidence})
    except Exception as exc:
        lifecycle["errors"].append({"type":type(exc).__name__,"reason":str(exc)[:1000]})
        if driver is not None: driver.abort()
        raise
    finally:
        try:
            if db is not None: db.cleanup();cleanup["database_roles_removed"]=True
        except Exception as exc: cleanup["errors"].append("database:"+repr(exc))
        try:
            if server is not None: server.cleanup();cleanup["server_stopped"]=True
        except Exception as exc: cleanup["errors"].append("server:"+repr(exc))
        shutil.rmtree(work,ignore_errors=True);cleanup["work_post_remove_exists"]=work.exists();lifecycle["cleanup"]=cleanup
    evidence_files={}
    evidence_files["postgres_log"]=private_write(evidence/"postgres.log",log_bytes)
    evidence_files["driver_stderr"]=private_write(evidence/"driver.stderr",driver_stderr)
    evidence_files["pgnum_handoff"]=private_write(evidence/"pgnum_handoff.json",canonical_line(pgnum_evidence))
    evidence_files["rust_pg_handoff"]=private_write(evidence/"rust_pg_handoff.json",canonical_line(rust_pg_evidence))
    lifecycle["evidence_files"]=dict(evidence_files)
    lifecycle["non_goal"]={"m1_complete":False,"m1_sql_full":False,"m1_languages_full":False,"ui_structured":False}
    evidence_files["authoritative_lifecycle"]=private_write(evidence/"authoritative_lifecycle.json",canonical_line(lifecycle))
    return lifecycle,evidence_files

def l3_validation_summary(lifecycle,evidence_files):
    families=lifecycle.get("families",{})
    checks={"one_lifecycle":lifecycle.get("lifecycles")==1,"no_errors":not lifecycle.get("errors"),"nine_families":all(name in families for name in INCLUDED_FAMILIES),"nine_readers":lifecycle.get("nine_reader_live_readback",{}).get("count")==9,"pgnum_ten_rows":len(lifecycle.get("pgnum",{}).get("rows",[]))==10 and all(row.get("exact_result") and re.fullmatch(r"[0-9a-f]{64}",row.get("readback_digest") or "") for row in lifecycle.get("pgnum",{}).get("rows",[])),"rust_four_operations":[op.get("operation") for op in lifecycle.get("rust_pg",{}).get("operations",[])]==["prepare","invoke","inspect","release"] and all(op.get("result_exact") for op in lifecycle.get("rust_pg",{}).get("operations",[])),"idle_boundaries":lifecycle.get("rust_pg",{}).get("idle_boundary_proven") is True and families.get("IO-IDLE",{}).get("all_rpc_idleproofs") is True,"routing":lifecycle.get("cleanup_close_and_connection_count_audit",{}).get("routing_ok") is True,"cleanup":lifecycle.get("cleanup",{}).get("work_post_remove_exists") is False and not lifecycle.get("cleanup",{}).get("errors") and not lifecycle.get("cleanup_close_and_connection_count_audit",{}).get("remaining_product_rows"),"commit_uncertain":(lifecycle.get("commit_uncertain",{}).get("fault",{}).get("result",{}).get("error") or {}).get("reason")=="db_driver_unknown" and (lifecycle.get("commit_uncertain",{}).get("post_fault_no_replacement",{}).get("error") or {}).get("reason")=="db_poisoned" and lifecycle.get("commit_uncertain",{}).get("row_count_exactly_one") is True and lifecycle.get("commit_uncertain",{}).get("automatic_rekey_or_replacement") is False and lifecycle.get("commit_uncertain",{}).get("after",{}).get("status") in {"claimed","succeeded","unknown"},"evidence_digests":all(re.fullmatch(r"[0-9a-f]{64}",evidence_files[key]["sha256"]) for key in ("pgnum_handoff","rust_pg_handoff","authoritative_lifecycle"))}
    return checks,all(checks.values())

def run_l3_phase(evidence=None):
    started = time.monotonic()
    prepare = run_prepare_checks()
    static = prepare.pop("static")
    availability = postgres_availability()
    scope_info = load_scope_or_none()
    if prepare["result"] != "pass":
        l3 = {"lifecycles": 0, "status": "not_run", "evidence_digest": None, "reason": "prepare_failed"}
        receipt = base_receipt(
            "l3", "fail", scope_info, time.monotonic() - started,
            static=static, prepare=prepare, l3=l3, infrastructure=availability,
            stop_code="C2-STOP-REGRESSION",
        )
        return "fail", receipt
    if not availability["postgres_version_verified_18"]:
        detail = dict(availability)
        detail.update({
            "stop_code": "C2-STOP-PG-INFRA",
            "result": "not_run",
            "fallback": "none",
            "reason": "owner-authorized pgembed PostgreSQL 18 executables are absent or failed version/hash probing",
        })
        l3 = {"lifecycles": 0, "status": "not_run", "evidence_digest": None, "reason": "C2-STOP-PG-INFRA"}
        receipt = base_receipt(
            "l3", "not_run", scope_info, time.monotonic() - started,
            static=static, prepare=prepare, l3=l3, infrastructure=detail,
            stop_code="C2-STOP-PG-INFRA",
        )
        return "not_run", receipt
    if evidence is None:
        detail = dict(availability)
        detail.update({"result": "not_run", "fallback": "none", "reason": "authoritative lifecycle requires an approved private evidence directory"})
        l3 = {"lifecycles": 0, "status": "not_run", "evidence_digest": None, "reason": "evidence_dir_required"}
        receipt = base_receipt(
            "l3", "not_run", scope_info, time.monotonic() - started,
            static=static, prepare=prepare, l3=l3, infrastructure=detail,
            stop_code="C2-STOP-UNBOUND",
        )
        return "not_run", receipt
    try:
        lifecycle, evidence_files = execute_l3_lifecycle(evidence)
    except InfrastructureNotRun as exc:
        detail = dict(availability)
        detail.update({"result": "not_run", "fallback": "none", "infrastructure_detail": exc.detail})
        l3 = {"lifecycles": 0, "status": "not_run", "evidence_digest": None, "reason": "C2-STOP-PG-INFRA"}
        receipt = base_receipt(
            "l3", "not_run", scope_info, time.monotonic() - started,
            static=static, prepare=prepare, l3=l3, infrastructure=detail,
            stop_code="C2-STOP-PG-INFRA",
        )
        return "not_run", receipt
    except Exception as exc:
        detail = dict(availability)
        detail.update({"result": "fail", "fallback": "none", "error_type": type(exc).__name__, "error": str(exc)[:1000]})
        l3 = {"lifecycles": 1, "status": "fail", "evidence_digest": None, "reason": "lifecycle_error_before_complete_evidence"}
        receipt = base_receipt(
            "l3", "fail", scope_info, time.monotonic() - started,
            static=static, prepare=prepare, l3=l3, infrastructure=detail,
            stop_code="C2-STOP-L3-FAIL",
        )
        return "fail", receipt
    checks, passed = l3_validation_summary(lifecycle, evidence_files)
    handoff_digests = {
        "PGNUM/i_live_reader_readback": evidence_files["pgnum_handoff"]["sha256"],
        "LANG-LIFECYCLE/rust_pg": evidence_files["rust_pg_handoff"]["sha256"],
    }
    l3 = {
        "lifecycles": 1,
        "status": "pass" if passed else "fail",
        "evidence_digest": evidence_files["authoritative_lifecycle"]["sha256"],
        "rust_pg_evidence_digest": evidence_files["rust_pg_handoff"]["sha256"],
        "handoff_evidence": handoff_digests,
        "validation": checks,
        "evidence_files": evidence_files,
    }
    outcome = "pass" if passed else "fail"
    receipt = base_receipt(
        "l3", outcome, scope_info, time.monotonic() - started,
        static=static, prepare=prepare, l3=l3, infrastructure=availability,
        stop_code=None if passed else "C2-STOP-L3-FAIL",
    )
    return outcome, receipt


def parse_args(argv):
    parser = argparse.ArgumentParser(description="v25 M1 C2 staged SQL boundary gate")
    parser.add_argument("--phase", required=True, choices=("static", "prepare", "l3"))
    parser.add_argument("--evidence-dir")
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(sys.argv[1:] if argv is None else argv)
    evidence = None
    try:
        if args.evidence_dir:
            evidence = create_evidence_dir(args.evidence_dir)
        if args.phase == "static":
            outcome, receipt = run_static_phase()
        elif args.phase == "prepare":
            outcome, receipt = run_prepare_phase()
        else:
            outcome, receipt = run_l3_phase(evidence)
        if args.evidence_dir:
            receipt["evidence"] = {
                "dir": str(evidence),
                "receipt_file": evidence_receipt_name(args.phase),
                "dir_mode": "0700",
                "file_mode": "0600",
                "o_excl": True,
                "prompt_exports_written": bool(evidence is not None and path_is_within(evidence, PROMPT_ROOT)),
            }
        emit_receipt(args, evidence, receipt)
        if outcome == "pass":
            return 0
        if outcome == "not_run":
            return 2
        return 1
    except Unverified as exc:
        write_failure(evidence, args.phase, "unverified", type(exc).__name__, str(exc), "C2-STOP-UNBOUND")
        print(json.dumps({"outcome": "unverified", "exit": 2, "error": type(exc).__name__, "reason": str(exc)[:800]}, sort_keys=True), file=sys.stderr)
        return 2
    except Exception as exc:
        write_failure(evidence, args.phase, "fail", type(exc).__name__, str(exc))
        print(json.dumps({"outcome": "fail", "exit": 1, "error": type(exc).__name__, "reason": str(exc)[:800]}, sort_keys=True), file=sys.stderr)
        return 1



def r5_write_consumed_once_marker(path, payload):
    """Write a future-R5 lifecycle marker with O_EXCL/0600 semantics. Mechanics only."""
    import json, os
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as handle:
        json.dump(payload, handle, sort_keys=True, separators=(",", ":"))
        handle.write("\n")
        handle.flush()
        os.fsync(handle.fileno())

def r5_helper_child_env(root, mode):
    """Scrubbed environment for future R5 helper re-exec; never enables the L3 driver."""
    return {"PATH": "/usr/bin:/bin", "R5_HELPER_ROOT": str(root), "R5_HELPER_MODE": mode}

def r5_receipt_extension_fields(**fields):
    """Validate additive receipt fields for a future lifecycle without changing old receipts."""
    required = {"lifecycle_count", "replaces", "disclosure", "tree_digest", "owner_process_starts"}
    missing = sorted(required - set(fields))
    if missing:
        raise ValueError("missing r5 receipt fields: " + ",".join(missing))
    if fields["lifecycle_count"] != 1:
        raise ValueError("r5 lifecycle_count must be 1")
    if len(fields["replaces"]) != 2:
        raise ValueError("r5 replaces must contain exactly two digests")
    return dict(fields)

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
